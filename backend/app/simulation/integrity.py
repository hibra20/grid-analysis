"""Consistency check of a results database and its value files (D007). Reads only; nothing is repaired or removed.

    findings = check(path)          # {'errors': [...], 'warnings': [...], 'checked': [...]}

Errors mean stored results cannot be trusted or read; warnings mean something is incomplete or left over.
"""

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

from app.simulation import gridlens_store, values
from app.simulation.names import current, current_names, has_table

EXAMPLES = 5

# References the schema does not declare as foreign keys: (severity, title, tables, query of the dangling rows).
LOGICAL = (
    ('error', 'scenarios.analysis_id without analysis', ('scenarios', 'assessments'),
     'SELECT p.id, p.analysis_id FROM scenarios p WHERE p.analysis_id IS NOT NULL AND NOT EXISTS '
     '(SELECT 1 FROM assessments a WHERE a.id=p.analysis_id)'),
    ('error', 'assessment_results.analysis_run_id without run', ('assessment_results', 'analysis_runs'),
     'SELECT r.id, r.analysis_run_id FROM assessment_results r WHERE r.analysis_run_id IS NOT NULL AND NOT EXISTS '
     '(SELECT 1 FROM analysis_runs a WHERE a.id=r.analysis_run_id)'),
    ('error', 'n1_columns without column', ('n1_columns', 'result_columns'),
     'SELECT n.result_id, n.column_id FROM n1_columns n WHERE NOT EXISTS (SELECT 1 FROM result_columns c '
     'WHERE c.result_id=n.result_id AND c.column_id=n.column_id)'),
    ('error', 'n1_hourly without column', ('n1_hourly', 'result_columns'),
     'SELECT DISTINCT n.result_id, n.column_id FROM n1_hourly n WHERE NOT EXISTS (SELECT 1 FROM result_columns c '
     'WHERE c.result_id=n.result_id AND c.column_id=n.column_id)'),
    ('error', 'n1_pairs without column or contingency', ('n1_pairs', 'result_columns', 'contingencies'),
     'SELECT n.result_id, n.contingency_id, n.column_id FROM n1_pairs n WHERE NOT EXISTS (SELECT 1 FROM result_columns c '
     'WHERE c.result_id=n.result_id AND c.column_id=n.column_id) OR NOT EXISTS (SELECT 1 FROM contingencies k '
     'WHERE k.result_id=n.result_id AND k.id=n.contingency_id)'),
    ('error', 'n1_times without column or contingency', ('n1_times', 'result_columns', 'contingencies'),
     'SELECT n.result_id, n.metric, n.t FROM n1_times n WHERE (n.high_column IS NOT NULL AND NOT EXISTS (SELECT 1 FROM '
     'result_columns c WHERE c.result_id=n.result_id AND c.column_id=n.high_column)) OR (n.high_contingency IS NOT NULL AND '
     'NOT EXISTS (SELECT 1 FROM contingencies k WHERE k.result_id=n.result_id AND k.id=n.high_contingency))'),
    ('error', 'n1_columns without cells', ('n1_columns', 'result_values', 'sweep_values'),
     'SELECT DISTINCT n.result_id FROM n1_columns n WHERE NOT EXISTS (SELECT 1 FROM sweep_values s WHERE '
     's.result_id=n.result_id) AND NOT EXISTS (SELECT 1 FROM result_values v WHERE v.result_id=n.result_id)'),
    ('error', 'result_values without column', ('result_values', 'result_columns'),
     'SELECT DISTINCT v.result_id, v.column_id FROM result_values v WHERE NOT EXISTS (SELECT 1 FROM result_columns c '
     'WHERE c.result_id=v.result_id AND c.column_id=v.column_id)'),
    # QDS cells carry no contingency ('').
    ('error', 'result_values without contingency', ('result_values', 'contingencies'),
     "SELECT DISTINCT v.result_id, v.contingency_id FROM result_values v WHERE v.contingency_id<>'' AND NOT EXISTS "
     '(SELECT 1 FROM contingencies k WHERE k.result_id=v.result_id AND k.id=v.contingency_id)'),
    ('warning', 'map_element_links to an element of no analysis', ('map_element_links', 'elements'),
     'SELECT m.map_id, m.figma_id, m.element_id FROM map_element_links m WHERE NOT EXISTS '
     '(SELECT 1 FROM elements e WHERE e.element_id=m.element_id)'),
    # Analyses imported before the identity tables existed have no link at all and are not reported.
    ('warning', 'element without asset in an analysis that has asset links', ('element_assets', 'elements'),
     'SELECT e.assessment_id, e.element_id FROM elements e WHERE EXISTS (SELECT 1 FROM element_assets x '
     'WHERE x.assessment_id=e.assessment_id) AND NOT EXISTS (SELECT 1 FROM element_assets l '
     'WHERE l.assessment_id=e.assessment_id AND l.element_id=e.element_id)'),
    ('warning', 'asset that no analysis uses', ('assets', 'element_assets'),
     'SELECT a.id FROM assets a WHERE NOT EXISTS (SELECT 1 FROM element_assets l WHERE l.asset_id=a.id)'),
    ('warning', 'analysis not completely imported', ('assessments',),
     "SELECT id, status FROM assessments WHERE status NOT IN ('complete', 'unknown')"),
    ('warning', 'mRID carried by several elements of one analysis', ('elements',),
     'SELECT assessment_id, mrid, COUNT(*) FROM elements WHERE mrid IS NOT NULL GROUP BY assessment_id, mrid '
     'HAVING COUNT(*)>1'),
)


def _sha256(file):
    digest = hashlib.sha256()
    with open(file, 'rb') as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def check(database, *, checksums=True):
    """Every finding of one database. `checksums=False` skips reading the value files completely (large databases)."""
    path = Path(database).expanduser().resolve()
    found = {'database': str(path), 'errors': [], 'warnings': [], 'checked': []}

    def report(severity, title, examples=(), count=None):
        examples = [str(e) for e in examples]
        found[severity + 's'].append({'title': title, 'count': len(examples) if count is None else count,
                                      'examples': examples[:EXAMPLES]})

    if not path.is_file():
        report('error', 'database file missing', [path])
        return found
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            current_names(db)
            _check_sqlite(db, report, found['checked'])
            _check_values(db, path, report, found['checked'], checksums)
    except sqlite3.DatabaseError as error:
        report('error', 'database cannot be read', [error])
    return found


def _check_sqlite(db, report, checked):
    problems = [row[0] for row in db.execute('PRAGMA quick_check')]
    if problems != ['ok']:
        report('error', 'SQLite file damaged (quick_check)', problems, len(problems))
    checked.append('SQLite structure')
    broken = {}
    for table, rowid, target, _key in db.execute('PRAGMA foreign_key_check'):
        broken.setdefault((table, target), []).append(rowid)
    for (table, target), rows in sorted(broken.items()):
        report('error', f'foreign key {table} -> {target}', [f'rowid {r}' for r in rows], len(rows))
    checked.append('declared foreign keys')
    tables = {current(row[0]) for row in db.execute("SELECT name FROM main.sqlite_master WHERE type IN ('table','view')")}
    if 'result_columns' in tables:
        for name in gridlens_store.missing_indexes(db):
            report('warning', 'index missing: ' + name, ['add with scripts/add_indexes.py <database> --apply'])
        checked.append('indexes')
    for severity, title, needed, query in LOGICAL:
        if not set(needed) <= tables:
            continue
        count = db.execute(f'SELECT COUNT(*) FROM ({query})').fetchone()[0]
        if count:
            report(severity, title, [tuple(r) for r in db.execute(query + f' LIMIT {EXAMPLES}')], count)
        checked.append(title)


def _check_values(db, path, report, checked, checksums):
    if not has_table(db, 'run_values'):
        return
    folder = values.folder(path)
    listed = set()
    stored = db.execute('SELECT run_id, path, rows, bytes, sha256 FROM run_values').fetchall()
    if has_table(db, 'sweep_values'):
        stored += db.execute('SELECT result_id, path, rows, bytes, sha256 FROM sweep_values').fetchall()
    for run, name, rows, size, digest in stored:
        file = folder / name
        listed.add(name)
        listed.update(known for table in ('analysis_series', 'analysis_elements', 'element_limits')
                      for known in values.sidecar_names(name, table))
        if Path(name).name != name:
            report('error', 'value file path leaves the values folder', [f'{run}: {name}'])
        elif not file.is_file():
            report('error', 'value file missing', [f'{run}: {name}'])
        elif file.stat().st_size != size:
            report('error', 'value file has another size than recorded', [f'{name}: {file.stat().st_size} instead of {size}'])
        elif checksums and _sha256(file) != digest:
            report('error', 'value file was changed (checksum)', [name])
        else:
            try:
                import pyarrow.parquet as pq
                with pq.ParquetFile(file) as parquet:
                    if parquet.metadata.num_rows != rows:
                        report('error', 'value file has another row count than recorded',
                               [f'{name}: {parquet.metadata.num_rows} instead of {rows}'])
            except (ImportError, OSError, ValueError) as error:
                report('error', 'value file cannot be read', [f'{name}: {error}'])
    if folder.is_dir():
        left = sorted(f.name for f in folder.iterdir() if f.is_file() and f.name not in listed)
        if left:
            report('warning', 'files in the values folder that no run or n-1 result refers to', left)
    checked.append('value files' + ('' if checksums else ' (without checksums)'))
