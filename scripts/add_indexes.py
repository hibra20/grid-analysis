"""Add the indexes of this program version to an existing results database. Nothing else is changed.

    backend/.venv/bin/python scripts/add_indexes.py <database.sqlite3>            report only, the file is not written
    backend/.venv/bin/python scripts/add_indexes.py <database.sqlite3> --apply    create the missing indexes
    Windows: backend\\.venv\\Scripts\\python.exe scripts\\add_indexes.py <database.sqlite3> [--apply]

An index only speeds up reading: no result, table or layout number changes, older program versions still open the file,
and `DROP INDEX <name>` removes it again. --apply takes the import lock, so it never runs beside an import.
Exit code 0: done or nothing to do, 1: an import owns the database, 2: not a results database.
"""

import argparse
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.simulation import gridlens_store, imports
from app.simulation.names import file_name


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('database', type=Path)
    parser.add_argument('--apply', action='store_true', help='create the missing indexes')
    args = parser.parse_args(argv)
    path = args.database.expanduser().resolve()
    # Read-only first: sqlite3.connect() on its own would create a missing file.
    try:
        if not path.is_file():
            raise sqlite3.OperationalError('no such file')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name=?",
                          (file_name(db, 'result_columns'),)).fetchone() is None:
                raise sqlite3.OperationalError('result_columns is missing')
            missing = gridlens_store.missing_indexes(db)
    except sqlite3.DatabaseError as error:
        print(f'Not a results database: {path} ({error})')
        return 2
    if not missing:
        print('All indexes present, nothing to do.')
        return 0
    for name in missing:
        print('missing: ' + name)
    if not args.apply:
        print('Nothing changed. Run again with --apply to create them.')
        return 0
    try:
        with imports.serialized(path):
            began = time.perf_counter()
            with closing(sqlite3.connect(path, timeout=30)) as db:
                with db:
                    created = gridlens_store.create_indexes(db)
    except imports.ImportBusy as error:
        print(error)
        return 1
    for name in created:
        print('created: ' + name)
    print(f'{time.perf_counter() - began:.1f} s')
    return 0


if __name__ == '__main__':
    sys.exit(main())
