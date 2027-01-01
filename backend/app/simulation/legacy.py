"""Connection-local read adapters for historical layouts. The source schema and rows stay untouched."""

from functools import lru_cache

from app.analysis import metadata
from app.simulation.names import current, current_names, file_name


@lru_cache(maxsize=1)
def _definitions():
    from app.simulation.store import ScenarioStore
    store = ScenarioStore(':memory:')
    try:
        return list(store.db.execute("SELECT name,type,sql FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'"))
    finally:
        store.close()


def adapt(db):
    """Shadow absent metadata with TEMP tables/views; raw result tables are never copied."""
    from app.simulation.store import ADDED_COLUMNS
    current_names(db)  # first, so that everything below finds the earlier tables under the current names
    actual = {current(r[0]) for r in db.execute("SELECT name FROM main.sqlite_master WHERE type IN ('table','view')")}
    earlier = metadata.begun_before(db)
    if earlier:
        actual |= set(metadata.STORED)  # not in such a file: the names below are its tables
        for name in metadata.LOGICAL:
            if name not in actual:
                db.execute(metadata.LOGICAL[name].replace('CREATE TABLE', 'CREATE TEMP TABLE', 1))
    for name, kind, sql in _definitions():
        if kind == 'table' and name not in actual:
            db.execute(sql.replace('CREATE TABLE', 'CREATE TEMP TABLE', 1))
    for table in dict.fromkeys(row[0] for row in ADDED_COLUMNS):
        source = file_name(db, table)
        present = {r[1] for r in db.execute(f'PRAGMA main.table_info("{source}")')}
        if not present:
            continue
        added = []
        for target, name, declaration in ADDED_COLUMNS:
            if target != table or name in present:
                continue
            expression = declaration.split('DEFAULT ', 1)[1] if 'DEFAULT ' in declaration else 'NULL'
            if table == 'scenarios' and name == 'analysis_id':
                expression = "(SELECT json_extract(p.payload,'$.assessment_id') FROM scenario_provenance p WHERE p.scenario_id=s.id)"
            if table == 'assessments':
                if name == 'calculation_types':
                    expression = "(SELECT json_group_array(kind) FROM (SELECT DISTINCT kind FROM assessment_results r WHERE r.assessment_id=s.id ORDER BY kind))"
                elif name == 'status':
                    expression = "CASE WHEN EXISTS(SELECT 1 FROM cases c WHERE c.assessment_id=s.id AND c.status='IMPORT FAILED') THEN 'failed' ELSE 'complete' END"
                elif name in ('project_path', 'study_case_path', 'period_start', 'period_end'):
                    field = {'period_start': 'run_period[0]', 'period_end': 'run_period[1]'}.get(name, name)
                    expression = f"(SELECT json_extract(p.payload,'$.{field}') FROM scenarios c JOIN scenario_provenance p ON p.scenario_id=c.id WHERE c.analysis_id=s.id LIMIT 1)"
            added.append(f'{expression} AS "{name}"')
        if added:
            db.execute(f'DROP VIEW IF EXISTS temp."{table}"')
            db.execute(f'CREATE TEMP VIEW "{table}" AS SELECT s.rowid AS rowid,s.*,' + ','.join(added) + f' FROM main."{source}" s')
    # TEMP views resolve the compatible metadata on this connection, including older readable public views.
    for name, kind, sql in _definitions():
        if kind == 'view' and not (name in metadata.LOGICAL and (earlier or name in actual)):
            db.execute(sql.replace('CREATE VIEW', 'CREATE TEMP VIEW', 1))


def detach(db):
    """Remove only the adapter's objects before an explicitly authorized schema write."""
    names = {name for name, _kind, _sql in _definitions()}
    for name, kind in db.execute("SELECT name,type FROM sqlite_temp_master WHERE type IN ('table','view')").fetchall():
        if name in names:
            db.execute(f'DROP {kind.upper()} "{name}"')
