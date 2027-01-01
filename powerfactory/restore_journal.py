"""What a running calculation has changed in PowerFactory, on disk, so that it can be put back after a crash.

The calculation package puts everything back itself, also after an error or a stop. That fails only when PowerFactory
dies during a run: planned outages would stay 'Ignored' and the QDS options changed. The package tells a watcher of
every change (StateGuard.watcher); RestoreJournal writes it down, and restore_interrupted_run() reads it at the next start.
"""

import json
import os
from contextlib import contextmanager

import gridlens_runtime as engine
from outage_assessment.config import SNAPSHOT_PREFIX
from outage_assessment.pf.objects import (
    _format_setting_value, _read_setting, _same_setting, _set_scalar_attribute, delete_object)
from outage_assessment.pf.outages import _find_project_outages
from outage_assessment.pf.restore import StateGuard, StateRestoreError

# The entry of an object added to another one: this mark and the class, in the place of an attribute.
ADDED = 'added '


class RestoreJournal:
    """Changes not put back yet: every one is appended before it is made and removed once it is back.

    A line cut off by the crash is ignored. When the file cannot be written the run goes on and `failure` says why.
    """

    def __init__(self, path):
        self.path = str(path)
        self.pending = {}  # (object full name, attribute): {'original': value, 'written': [values the run writes]}
        self.failure = ''
        self._lines = 0
        try:
            with open(self.path, encoding='utf-8') as source:
                for line in source:
                    try:
                        self._apply(json.loads(line))
                    except (ValueError, KeyError, TypeError):
                        continue
                    self._lines += 1
        except FileNotFoundError:
            pass
        except OSError as exc:
            self.failure = str(exc)

    # What StateGuard tells its watcher.

    def written(self, obj, attribute, original, values):
        name = engine.object_key(obj)
        known = self.pending.get((name, attribute))
        new = [value for value in values if known is None or value not in known['written']]
        if known is None or new:
            self._append({'object': name, 'attribute': attribute,
                          'original': original if known is None else known['original'], 'written': new})

    def added(self, owner, kind, name):
        # Only names of this tool can be told from the user's own objects later.
        if name.startswith(SNAPSHOT_PREFIX):
            self.written(owner, ADDED + kind, 0, [name])

    def undone(self, change):
        if hasattr(change, 'attribute'):
            key = engine.object_key(change.obj), change.attribute
            known = self.pending.get(key)
            # An attribute can be written twice in a row; only the first value is the one from before the run.
            if known is not None and _same_setting(change.original, known['original']):
                self.discard(key)
        elif change.name.startswith(SNAPSHOT_PREFIX):
            self.discard((engine.object_key(change.owner), ADDED + change.kind), change.name)

    def discard(self, key, name=None):
        """Forget a change; of several added objects only the one called `name`."""
        known = self.pending.get(key)
        if known is None:
            return
        left = [value for value in known['written'] if name is not None and value != name]
        if name is not None and name not in known['written']:
            return
        self._append({'object': key[0], 'attribute': key[1], 'restored': True})
        if left:
            self._append({'object': key[0], 'attribute': key[1], 'original': known['original'], 'written': left})

    def _apply(self, entry):
        key = entry['object'], entry['attribute']
        if entry.get('restored'):
            self.pending.pop(key, None)
        else:
            known = self.pending.setdefault(key, {'original': entry['original'], 'written': []})
            known['written'].extend(entry['written'])

    def _append(self, entry):
        try:
            line = json.dumps(entry)
        except (TypeError, ValueError):
            return  # only plain values can be written back later
        self._apply(entry)
        try:
            if not self.pending:
                if os.path.exists(self.path):
                    os.remove(self.path)
                self._lines = 0
            elif self._lines > 1000 + 4 * len(self.pending):
                temporary = self.path + '.tmp'
                with open(temporary, 'w', encoding='utf-8') as target:
                    for (name, attribute), known in self.pending.items():
                        target.write(json.dumps(dict(known, object=name, attribute=attribute)) + '\n')
                os.replace(temporary, self.path)
                self._lines = len(self.pending)
            else:
                with open(self.path, 'a', encoding='utf-8') as target:
                    target.write(line + '\n')  # closing hands it to the system: it survives a dead PowerFactory
                self._lines += 1
        except OSError as exc:
            self.failure = str(exc)


def _known_objects(app, study_case):
    """{full name: object} of everything a run changes: planned outages, commands and contingencies."""
    found = []
    try:
        found.extend(_find_project_outages(app))
    except engine.OutageAssessmentError:
        pass
    for command in ('ComStatsim', 'ComSimoutage'):
        try:
            found.append(app.GetFromStudyCase(command))
        except Exception:
            continue
        # The result object of the QDS carries the variable selection the run adds to.
        found.append(engine.safe_attr(found[-1], 'results'))
    try:
        inside = list(study_case.GetContents('*', 1) or [])
    except Exception:
        inside = []
    for item in inside:
        found.append(item)
        if engine.class_name(item) == 'ComSimoutage':
            found.extend(engine._contents(item, '*'))
    return {engine.object_key(item): item for item in found if item is not None}


def restore_interrupted_run(app, study_case, journal, logger):
    """Before a run: put back what an earlier run changed and never restored (PowerFactory died during it).

    A setting is only written back while it still has a value the run wrote; one changed since is left alone. Objects
    that are not in the active project stay in the journal. When a value cannot be written the run stops.
    """
    if not journal.pending:
        return
    logger.write("RESTORE", "An earlier run did not restore PowerFactory ({} change(s) in {}); putting them back "
                 "first.".format(len(journal.pending), journal.path), 1, "WARNING")
    objects = _known_objects(app, study_case)
    missing, failed = [], []
    for key in reversed(list(journal.pending)):
        (name, attribute), known = key, journal.pending[key]
        obj = objects.get(name)
        if obj is None:
            missing.append(name)
        elif attribute.startswith(ADDED):
            left = [engine.object_name(item) for item in engine._contents(obj, '*.' + attribute[len(ADDED):])
                    if engine.object_name(item) in known['written'] and not delete_object(item)]
            if left:
                failed.append('{}: {} could not be deleted'.format(name, ', '.join(left)))
            else:
                journal.discard(key)
        else:
            found, current = _read_setting(obj, attribute)
            if found and _same_setting(current, known['original']):
                journal.discard(key)
            elif found and not any(_same_setting(current, value) for value in known['written']):
                logger.write("RESTORE", "{} [{}] was changed since that run and stays {} (before the run: {}).".format(
                    name, attribute, _format_setting_value(current), _format_setting_value(known['original'])), 1, "WARNING")
                journal.discard(key)
            elif _set_scalar_attribute(obj, attribute, known['original']):
                logger.write("RESTORE", "Put {} [{}] back to {}.".format(
                    name, attribute, _format_setting_value(known['original'])), 1)
                journal.discard(key)
            else:
                failed.append('{} [{}]: expected {}'.format(name, attribute, _format_setting_value(known['original'])))
    if missing:
        logger.write("RESTORE", "Not found in the active project and study case, still listed in {}: {}. Activate "
                     "the project of that run, or delete the file after checking.".format(
                         journal.path, ', '.join(sorted(set(missing)))), 1, "WARNING")
    if failed:
        raise StateRestoreError("PowerFactory could not be put back after an interrupted run; nothing was calculated. "
                                "Check by hand: " + '; '.join(failed))


@contextmanager
def journalled(app, path):
    """Within the block every change of the calculation is written to `path`; what an earlier run left is put back first."""
    journal, logger = RestoreJournal(path), engine.RunLogger(app)
    study_case = app.GetActiveStudyCase()
    if study_case is not None:
        restore_interrupted_run(app, study_case, journal, logger)
    if journal.failure:
        logger.write("CONTEXT", "The restore journal {} cannot be written ({}): a change made by this run can then not be "
                     "put back automatically if PowerFactory stops working.".format(journal.path, journal.failure), 1, "WARNING")
    before, StateGuard.watcher = StateGuard.watcher, journal
    try:
        yield journal
    finally:
        StateGuard.watcher = before
