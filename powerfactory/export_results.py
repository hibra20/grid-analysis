"""Stores the results of a run of Outage Assessment (GridLensAssessment) in the database of this dashboard.

Outage Assessment loads this file. Its case manager asks default_database() and describe_database() where the results
would go; export() stores them once 'Export to dashboard' is chosen and the calculation has ended. The run goes on with
its own reports afterwards, so nothing it uses is reloaded, reset or closed here.
"""

import importlib.util
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _starter():
    return _load('grid_analysis_start', HERE / 'start_assessment.py')


def default_database():
    """The database this dashboard is set up with, as text."""
    scripts = str(PROJECT / 'scripts')
    if scripts not in sys.path:
        sys.path.append(scripts)
    return str(_starter().configuration()['database'])


def describe_database(path):
    """{'runs': run stamp of every stored study, 'problem': why the existing file cannot take results or ''}.

    The file is only read, and nothing is created beside it unless a server is writing to it right now.
    """
    backend = str(PROJECT / 'backend')
    if backend not in sys.path:
        sys.path.append(backend)        # schema.py takes the storage layouts from the package app
    schema = _load('grid_analysis_schema', PROJECT / 'backend' / 'app' / 'analysis' / 'schema.py')
    path = Path(path)
    waiting = path.with_name(path.name + '-wal')
    # Without unsaved pages SQLite can read the file as it is; a plain read-only connection would create -wal and -shm.
    options = '?mode=ro' if waiting.is_file() and waiting.stat().st_size else '?mode=ro&immutable=1'
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + options, uri=True, timeout=5)) as db:
            known = db.execute("SELECT 1 FROM sqlite_master WHERE name='assessments'").fetchone()
            if schema.check_version(db) is None or known is None:
                return {'runs': [], 'problem': ''}
            return {'runs': [run for run, in db.execute('SELECT native_run_id FROM assessments')], 'problem': ''}
    except (schema.OutdatedDatabaseError, sqlite3.DatabaseError) as error:
        return {'runs': [], 'problem': '{} cannot be used ({})'.format(path, str(error).rstrip('.'))}


def _how_to_open(database, chosen):
    """The command that shows the results; the dashboard opens its own database without a path."""
    windows = sys.platform == 'win32'
    command = str(PROJECT / 'scripts' / ('start-dashboard.cmd' if windows else 'start_dashboard.sh'))
    if chosen:
        command += ' {} "{}"'.format('-Database' if windows else '--db', database)
    return command


def export(native):
    """Import the native results `native` of a run (outage_assessment/runtime/dashboard.py) and return where they are."""
    starter = _starter()
    # The calculation package belongs to the run in progress: gridlens_runtime takes the one that is loaded.
    starter.prepare_imports(packages=('app',))
    chosen = native['request'].get('dashboard_database') or ''
    database = Path(chosen) if chosen else Path(starter.configuration()['database'])
    starter.preflight(database)
    from gridlens_dashboard import import_results
    outcome = import_results(native, database)
    return '{}, {} case(s). Open them with {}'.format(database, outcome['cases'], _how_to_open(database, bool(chosen)))
