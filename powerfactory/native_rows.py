"""Which contingency a row of an n-1 result belongs to, also where PowerFactory does not say it plainly.

The calculation package reads n-1 results and refuses a study time with a row it cannot assign. The dashboard keeps such a
study time: rows with one clear contingency are used, every other row is stored as it is, with what PowerFactory
returned for it.
"""

from array import array
from collections import Counter

import gridlens_runtime as engine
from outage_assessment.core.sweep_values import UNREADABLE, UNRECORDED, SweepValues
from outage_assessment.n1.results import CODE_NOT_RECORDED, _layout_of, _n1_column, _read_n1_sub


def _contingency(value):
    return engine.class_name(value) == 'ComOutage' and engine.object_key(value).strip() not in ('', 'unknown', 'None')


def contingency_row_object(result, row):
    """(contingency or None, diagnostics) of a row, not a monitored element or a guessed row number.

    ElmRes.GetObjectValue(row, col) and GetValue(row, col) select the row axis with -1; GetObj(index) resolves the
    signed index written there. Some bindings only have the form with one argument.
    """
    diagnostics = []

    def read(method):
        try:
            function = getattr(result, method)
            try:
                raw = function(row, -1)
            except TypeError:
                raw = function(row)
            if isinstance(raw, (list, tuple)) and engine._status_pair(raw)[0] == 2:
                raw = function(row)     # this binding does not take -1 as a column
        except Exception as exc:
            diagnostics.append({'method': method, 'error': str(exc)[:240]})
            return None
        code, value = engine._status_pair(raw) if isinstance(raw, (list, tuple)) else (0, raw)
        diagnostics.append({'method': method, 'code': code, 'type': type(value).__name__})
        return value if code == 0 else None

    def object_at(value):
        if engine.class_name(value) == 'ComOutage':
            if _contingency(value):
                return value
            diagnostics.append({'reason': 'Contingency object has no readable native identity'})
            return None
        index = engine.finite_number(value)
        if index is None or index != int(index):
            if value is not None:
                diagnostics.append({'class': engine.class_name(value), 'type': type(value).__name__})
            return None
        try:
            found = result.GetObj(int(index))
            code, found = engine._status_pair(found) if isinstance(found, (list, tuple)) else (0, found)
        except Exception as exc:
            diagnostics.append({'method': 'GetObj', 'index': int(index), 'error': str(exc)[:240]})
            return None
        diagnostics.append({'method': 'GetObj', 'index': int(index), 'class': engine.class_name(found)})
        return found if code == 0 and _contingency(found) else None

    for method in ('GetObjectValue', 'GetValue'):
        found = object_at(read(method))
        if found is not None:
            return found, diagnostics
    return None, diagnostics


def _plain(sub):
    """Whether the package can read this study time: the rows name their contingency themselves."""
    try:
        code, value = engine._status_pair(sub.GetObjectValue(int(sub.GetNumberOfRows()) - 1))
    except Exception:
        return False
    return code == 0 and (value is None or _contingency(value))


def _raw_cell(sub, row, column, key, quantity):
    try:
        code, value = engine._status_pair(sub.GetValue(row, column))
    except Exception:
        code, value = None, None
    number = engine.finite_number(value) if code == 0 else None
    state = ('value' if number is not None else 'not_recorded' if code == CODE_NOT_RECORDED
             else 'invalid' if code == 0 else 'read_error')
    return {'element': key, 'quantity': quantity, 'code': code, 'value': number, 'state': state}


def _tolerant(sub, wanted, in_scope, meta, layouts):
    """The rows of one study time with one clear contingency, and every other row for itself.

    The base case in row 0 and the repetition of the last contingency are no contingencies of their own.
    """
    moment = engine.finite_number(engine.safe_attr(sub, 'cnttime'))
    sub.Load()
    try:
        layout = _layout_of(sub, wanted, in_scope, meta, layouts)
        rows = int(sub.GetNumberOfRows())
        found = [contingency_row_object(sub, row) for row in range(rows)]
        keys = [None if outage is None else engine.object_key(outage) for outage, _diagnostics in found]
        cells = [_n1_column(sub, column, rows) for column, _key, _quantity in layout.columns]
        skipped = set()
        if rows > 1 and engine._status_pair(sub.GetObjectValue(0)) == (0, None):
            skipped.add(0)
            if rows > 2 and keys[-1] is not None and keys[-1] == keys[-2] and all(
                    column[-1] in (UNRECORDED, UNREADABLE, column[-2]) for column in cells):
                skipped.add(rows - 1)
        counts = Counter(keys[row] for row in range(rows) if row not in skipped)
        chosen, failed, unassigned = [], set(), []
        for row in range(rows):
            if row in skipped:
                continue
            outage, diagnostics = found[row]
            if keys[row] is not None and counts[keys[row]] == 1:
                chosen.append(row)
                meta['contingencies'].setdefault(keys[row], engine.object_name(outage))
                if layout.flag is not None and engine._status_pair(sub.GetValue(row, layout.flag)) != (0, 0):
                    failed.add(keys[row])
                continue
            if keys[row] is not None:
                diagnostics.append({'reason': 'Duplicate contingency identity', 'contingency_path': keys[row],
                                    'rows_with_identity': counts[keys[row]]})
            unassigned.append((moment, row, keys[row] is not None, diagnostics,
                               [_raw_cell(sub, row, column, key, quantity) for column, key, quantity in layout.columns]))
        contingencies = tuple(keys[row] for row in chosen)
        columns = [array('d', (column[row] for row in chosen)) for column in cells]
        for place, key in enumerate(contingencies):
            if key in failed:
                for column in columns:
                    column[place] = UNREADABLE
        if failed:
            meta.setdefault('nonconverged', {})[moment] = failed
        absent = {(contingencies[place], key, quantity) for (key, quantity), column in zip(layout.names, columns)
                  for place, value in enumerate(column) if value == UNREADABLE}
        return set(contingencies), SweepValues(contingencies, layout.names, columns), absent, unassigned
    finally:
        sub.Release()


def _details(sub, values, failed, absent, found, moment):
    """The unit of every column seen for the first time, and what PowerFactory returned for the cells without a value of
    contingencies that converged."""
    unread = {key for key in absent if key[0] not in failed}
    if not unread and all(name in found['units'] for name in values.columns):
        return
    sub.Load()
    try:
        quantities = {'c:loading': 'loading', 'm:u': 'voltage'}
        places = {}
        for column in range(int(sub.GetNumberOfColumns())):
            quantity = quantities.get(str(sub.GetVariable(column)))
            if quantity is not None:
                places.setdefault((engine.object_key(sub.GetObject(column)), quantity), column)
        for name in values.columns:
            if name not in found['units']:
                try:
                    found['units'][name] = str(sub.GetUnit(places[name]) or '')
                except Exception:
                    found['units'][name] = ''
        if unread:
            rows = {}
            for row in range(int(sub.GetNumberOfRows())):
                outage, _diagnostics = contingency_row_object(sub, row)
                if outage is not None:
                    rows.setdefault(engine.object_key(outage), row)
            for contingency, element, quantity in unread:
                cell = _raw_cell(sub, rows[contingency], places[element, quantity], element, quantity)
                found['codes'][moment, contingency, element, quantity] = cell['code'], cell['state']
    finally:
        sub.Release()


def _compact(values, empty):
    """`values` whose columns without anything but cells inside the recording limits are one shared array.

    Both sides of a case are in memory together, and most elements stay inside the limits under every contingency.
    `empty` = {number of rows: that array}. Columns of SweepValues are never changed, so they can be shared."""
    rows = len(values.contingencies)
    shared = empty.setdefault(rows, array('d', [UNRECORDED]) * rows)
    return SweepValues(values.contingencies, values.columns, [shared if cells == shared else cells for cells in values.cells])


def read_result(kept, wanted, in_scope, recording_limits, units):
    """What the package's read_n1_results() returns for one kept result object, plus
    `unassigned` = [(study time, row, whether the contingency is a repeated one, diagnostics, cells)] and
    `codes` = {(study time, contingency, element, quantity): (code, state)} of the cells without a value.
    `units` = {(element, quantity): unit} is filled."""
    found = {name: {} for name in ('times', 'elements', 'contingencies', 'categories', 'nominal_kv', 'grids', 'present',
                                   'absent', 'uncalculated', 'nonconverged', 'codes')}
    found.update(unassigned=[], recording_limits=recording_limits or {}, units=units)
    layouts, empty = {}, {}
    for sub in engine._contents(kept, '*.ElmRes'):
        moment = engine.finite_number(engine.safe_attr(sub, 'cnttime'))
        if moment is None or moment != round(moment):
            raise engine.OutageAssessmentError('Contingency result has no exact epoch-second cnttime.')
        moment = int(moment)
        if moment in found['times']:
            raise engine.OutageAssessmentError('Contingency result contains duplicate study times.')
        sub.Load()
        read = None
        if not int(sub.GetNumberOfRows()) or _plain(sub):
            before = {name: dict(found[name]) for name in ('contingencies', 'uncalculated', 'nonconverged')}
            try:
                read = (*_read_n1_sub(sub, wanted, in_scope, found, layouts), [])
            except engine.OutageAssessmentError:
                found.update(before)
        present, values, absent, unassigned = read or _tolerant(sub, wanted, in_scope, found, layouts)
        # The package takes the study time from the sub-result, as PowerFactory writes it: a float.
        failed = {key for time, keys in found['nonconverged'].items() if time == moment for key in keys}
        _details(sub, values, failed, absent, found, moment)
        found['times'][moment], found['present'][moment], found['absent'][moment] = _compact(values, empty), present, absent
        found['unassigned'] += [(moment, *row[1:]) for row in unassigned]
    return found
