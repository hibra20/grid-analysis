"""Prepare the evaluation of every scenario again where the stored one is missing or from an earlier program version.

    backend/.venv/bin/python scripts/refresh_summaries.py <database.sqlite3>            report only, the file is not written
    backend/.venv/bin/python scripts/refresh_summaries.py <database.sqlite3> --apply    calculate and store them
    Windows: backend\\.venv\\Scripts\\python.exe scripts\\refresh_summaries.py <database.sqlite3> [--apply]

An import prepares the evaluation (table scenario_cells), so the dashboard only reads it. Without a current one the dashboard
calculates it from all values after every start (30,000 elements: 7 s per scenario). Results are not changed.
--apply takes the import lock, so it never runs beside an import.
Exit code 0: done or nothing to do, 1: an import owns the database, 2: not a results database of the current layout.
"""

import argparse
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.analysis import schema
from app.simulation import across, imports
from app.simulation.store import LAYOUT_VERSION, ScenarioStore


def outdated(db):
    """The scenarios with a REF and an OUTAGE run whose stored evaluation the dashboard cannot use."""
    return [(name, title) for name, title in db.execute('SELECT id,name FROM scenarios ORDER BY rowid').fetchall()
            if {'REF', 'OUTAGE'} <= set(across._runs(db, name)) and db.execute(
                "SELECT 1 FROM scenario_cells WHERE scenario_id=? AND lodf_stamp IS ? AND json_extract(payload,'$.cells_version')=?",
                (name, across._scenario_lodf_stamp(db, name), across.CELLS_VERSION)).fetchone() is None]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('database', type=Path)
    parser.add_argument('--apply', action='store_true', help='calculate and store them')
    args = parser.parse_args(argv)
    path = args.database.expanduser().resolve()
    try:
        if not path.is_file():
            raise sqlite3.OperationalError('no such file')
        # Read-only first: a store would create a missing file and set up an empty one.
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            if schema.stored_version(db) != schema.SCHEMA_VERSION or schema.needs_setup(db, LAYOUT_VERSION):
                raise sqlite3.DatabaseError('not of the current layout; copy it with scripts/compact_database.py first')
            db.row_factory = sqlite3.Row
            found = outdated(db)
    except (sqlite3.DatabaseError, RuntimeError) as error:
        print(f'Not usable: {path} ({error})')
        return 2
    if not found:
        print('Every evaluation is current, nothing to do.')
        return 0
    if not args.apply:
        print('\n'.join('outdated: ' + title for _name, title in found))
        print('Nothing changed. Run again with --apply to prepare them.')
        return 0
    try:
        with imports.serialized(path):
            store = ScenarioStore(str(path))
            try:
                for name, title in outdated(store.db):
                    began = time.perf_counter()
                    across.prepare_cells(store, name)
                    print(f'prepared: {title} ({time.perf_counter() - began:.1f} s)', flush=True)
            finally:
                store.close()
    except imports.ImportBusy as error:
        print(error)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
