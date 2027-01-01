"""Copy a results database of an earlier layout into a new file that stores every piece of equipment only once.

    backend/.venv/bin/python scripts/compact_database.py <results.sqlite3> <new.sqlite3>
    Windows: backend\\.venv\\Scripts\\python.exe scripts\\compact_database.py <results.sqlite3> <new.sqlite3>

The source file and its .values folder are only read and stay as they are. Every row and every value file is copied and
compared; the new file appears under its name only when everything matched. Needs free space for a second copy.
A dashboard before layout 28 cannot read the new file.
Exit code 0: done, 1: an import owns the source or the copy does not match, 2: unusable paths or not a results database.
"""

import argparse
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.analysis import metadata, schema
from app.simulation import imports, values
from app.simulation.legacy import adapt
from app.simulation.names import ORDERED, current
from app.simulation.store import LAYOUT_VERSION, ScenarioStore

# Filled by triggers or by writing the names above them.
DERIVED = set(metadata.STORED) | {'schema_migrations'}
# A table before the tables that refer to its rows; every other table follows in any order.
FIRST = ('assessments', 'analysis_runs', 'assessment_results', 'analysis_metrics', 'analysis_elements', 'analysis_series')


class CopyError(RuntimeError):
    pass


def _names(db, schema_name):
    return [name for (name,) in db.execute(
        f"SELECT name FROM {schema_name}.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]


def _copy(source, target):
    """Copy every row of `source` into the new database `target`; returns the number of rows."""
    store = ScenarioStore(str(target))
    db = store.db
    try:
        reader = sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)
        with closing(reader):
            if schema.stored_version(reader) != schema.SCHEMA_VERSION:
                raise sqlite3.DatabaseError('not a results database of this schema version')
            if schema.needs_setup(reader, LAYOUT_VERSION):
                adapt(reader)  # reads earlier table names and columns under the current ones
            reader.execute('BEGIN')  # one consistent state
            wanted = [name for name in _names(db, 'main') if name not in DERIVED] + list(metadata.LOGICAL)
            tables = [*FIRST, *sorted(set(wanted) - set(FIRST))]
            unknown = {current(name) for name in _names(reader, 'main')} - set(tables) - DERIVED
            if unknown:
                raise CopyError('the file has tables this version does not know: ' + ', '.join(sorted(unknown)))
            db.execute('PRAGMA foreign_keys=OFF')  # checked as a whole below
            total = 0
            db.execute('BEGIN')
            for table in tables:
                columns = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
                listed = ','.join(f'"{name}"' for name in columns)
                # Rows are listed in the order they were written, where a reader relies on it (names.py).
                order = ' ORDER BY rowid' if table in ORDERED else ''
                rows = reader.execute(f'SELECT {listed} FROM "{table}"{order}')
                rows.arraysize = 50_000
                count = 0
                while batch := rows.fetchmany():
                    db.executemany(f'INSERT INTO "{table}" ({listed}) VALUES({",".join("?" * len(columns))})', batch)
                    count += len(batch)
                stored = db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                if stored != count:
                    raise CopyError(f'{table}: {stored} of {count} rows copied')
                total += count
            broken = db.execute('PRAGMA foreign_key_check').fetchone()
            if broken:
                raise CopyError(f'{broken[0]} refers to a missing row of {broken[2]}')
            for table in metadata.LOGICAL:
                columns = [row[1] for row in metadata.columns(table)]
                if _digest(reader, table, columns) != _digest(db, table, columns):
                    raise CopyError(f'{table}: the copied rows differ')
            db.commit()
            metadata.update_statistics(db)
            db.commit()
            return total
    finally:
        store.close()


def _digest(db, table, columns):
    """Independent of the order of the rows."""
    result = 0
    for row in db.execute(f'SELECT {",".join(columns)} FROM "{table}"'):
        result ^= hash(tuple(row))
    return result


def _copy_values(source, target):
    folder = values.folder(source)
    files = sorted(file for file in folder.iterdir() if file.is_file() and file.suffix == '.parquet') if folder.is_dir() else []
    if files:
        values.folder(target).mkdir()
    for file in files:
        copy = values.folder(target) / file.name
        shutil.copy2(file, copy)
        if values.checksum(copy) != values.checksum(file):
            raise CopyError(f'{file.name} was not copied correctly')
    return len(files)


def compact(source, target):
    """Copy the database `source` to the new path `target`; returns (rows, value files)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with imports.serialized(source), tempfile.TemporaryDirectory(prefix='.compact-', dir=target.parent) as folder:
        partial = Path(folder) / target.name
        rows = _copy(source, partial)
        files = _copy_values(source, partial)
        if files:
            values.folder(partial).rename(values.folder(target))
        partial.rename(target)  # last: the database never names files that are not there
    return rows, files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    args = parser.parse_args(argv)
    source, target = (path.expanduser().resolve() for path in (args.source, args.target))
    if not source.is_file():
        print(f'No such file: {source}')
        return 2
    if target.exists() or values.folder(target).exists():
        print(f'The new file or its values folder exists already: {target}')
        return 2
    began = time.perf_counter()
    try:
        rows, files = compact(source, target)
    except (imports.ImportBusy, CopyError) as error:
        print(error)
        return 1
    except (sqlite3.Error, RuntimeError) as error:
        print(f'Not copied: {source} ({error})')
        return 2
    before, after = (path.stat().st_size / 1048576 for path in (source, target))
    print(f'{target}: {rows:,} rows and {files} value files copied, {before:.0f} -> {after:.0f} MB, '
          f'{time.perf_counter() - began:.0f} s. The source file is unchanged.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
