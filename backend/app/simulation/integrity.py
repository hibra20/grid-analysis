"""Consistency check of a results database and its value files (D007). Reads only; nothing is repaired or removed.

    findings = check(path)          # {'errors': [...], 'warnings': [...], 'checked': [...]}

Errors mean stored results cannot be trusted or read; warnings mean something is incomplete or left over.
"""

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

from app.simulation import gridlens_store, values

EXAMPLES = 5

# References the schema does not declare as foreign keys: (severity, title, tables, query of the dangling rows).
LOGICAL = (
    ('error', 'pf_scenarios.analysis_id without analysis', ('pf_scenarios', 'gl_assessments'),
     'SELECT p.id, p.analysis_id FROM pf_scenarios p WHERE p.analysis_id IS NOT NULL AND NOT EXISTS '
     '(SELECT 1 FROM gl_assessments a WHERE a.id=p.analysis_id)'),
    ('error', 'gl_results.analysis_run_id without run', ('gl_results', 'analysis_runs'),
     'SELECT r.id, r.analysis_run_id FROM gl_results r WHERE r.analysis_run_id IS NOT NULL AND NOT EXISTS '
     '(SELECT 1 FROM analysis_runs a WHERE a.id=r.analysis_run_id)'),
    ('error', 'gl_n1_columns without column', ('gl_n1_columns', 'gl_columns'),
     'SELECT n.result_id, n.column_id FROM gl_n1_columns n WHERE NOT EXISTS (SELECT 1 FROM gl_columns c '
     'WHERE c.result_id=n.result_id AND c.column_id=n.column_id)'),
    ('error', 'gl_n1_hourly without column', ('gl_n1_hourly', 'gl_columns'),
     'SELECT DISTINCT n.result_id, n.column_id FROM gl_n1_hourly n WHERE NOT EXISTS (SELECT 1 FROM gl_columns c '
     'WHERE c.result_id=n.result_id AND c.column_id=n.column_id)'),
    ('error', 'gl_n1_pairs without column or contingency', ('gl_n1_pairs', 'gl_columns', 'gl_contingencies'),
     'SELECT n.result_id, n.contingency_id, n.column_id FROM gl_n1_pairs n WHERE NOT EXISTS (SELECT 1 FROM gl_columns c '
     'WHERE c.result_id=n.result_id AND c.column_id=n.column_id) OR NOT EXISTS (SELECT 1 FROM gl_contingencies k '
     'WHERE k.result_id=n.result_id AND k.id=n.contingency_id)'),
    # QDS cells carry no contingency ('').
    ('error', 'gl_values without contingency', ('gl_values', 'gl_contingencies'),
     "SELECT DISTINCT v.result_id, v.contingency_id FROM gl_values v WHERE v.contingency_id<>'' AND NOT EXISTS "
     '(SELECT 1 FROM gl_contingencies k WHERE k.result_id=v.result_id AND k.id=v.contingency_id)'),
    ('warning', 'map_element_links to an element of no analysis', ('map_element_links', 'gl_elements'),
     'SELECT m.map_id, m.figma_id, m.element_id FROM map_element_links m WHERE NOT EXISTS '
     '(SELECT 1 FROM gl_elements e WHERE e.element_id=m.element_id)'),
    # Analyses imported before the identity tables existed have no link at all and are not reported.
    ('warning', 'element without asset in an analysis that has asset links', ('gl_element_assets', 'gl_elements'),
     'SELECT e.assessment_id, e.element_id FROM gl_elements e WHERE EXISTS (SELECT 1 FROM gl_element_assets x '
     'WHERE x.assessment_id=e.assessment_id) AND NOT EXISTS (SELECT 1 FROM gl_element_assets l '
     'WHERE l.assessment_id=e.assessment_id AND l.element_id=e.element_id)'),
    ('warning', 'asset that no analysis uses', ('gl_assets', 'gl_element_assets'),
     'SELECT a.id FROM gl_assets a WHERE NOT EXISTS (SELECT 1 FROM gl_element_assets l WHERE l.asset_id=a.id)'),
    ('warning', 'analysis not completely imported', ('gl_assessments',),
     "SELECT id, status FROM gl_assessments WHERE status NOT IN ('complete', 'unknown')"),
    ('warning', 'mRID carried by several elements of one analysis', ('gl_elements',),
     'SELECT assessment_id, mrid, COUNT(*) FROM gl_elements WHERE mrid IS NOT NULL GROUP BY assessment_id, mrid '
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
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'gl_columns' in tables:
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
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='pf_run_values'").fetchone() is None:
        return
    folder = values.folder(path)
    listed = set()
    for run, name, rows, size, digest in db.execute('SELECT run_id, path, rows, bytes, sha256 FROM pf_run_values'):
        file = folder / name
        listed.add(name)
        listed.update(values.sidecar(name, table) for table in ('analysis_series', 'analysis_elements', 'pf_element_limits'))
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
            report('warning', 'files in the values folder that no run refers to', left)
    checked.append('value files' + ('' if checksums else ' (without checksums)'))
