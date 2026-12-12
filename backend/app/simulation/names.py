"""Table and index names, and the files that still carry the earlier ones.

Up to layout 25 the tables were prefixed with the software that wrote them. A reader shows such a file under the
current names through views of its own connection and leaves it untouched; the first write renames its tables in one
transaction. Standard library only: the PowerFactory check script loads this file on its own.
"""

# Name in files up to layout 25 -> name.
RENAMED = {
    'gl_assessments': 'assessments', 'gl_assets': 'assets', 'gl_element_assets': 'element_assets',
    'gl_elements': 'elements', 'gl_element_terminals': 'element_terminals', 'gl_branch_ends': 'branch_ends',
    'gl_cases': 'cases', 'gl_columns': 'result_columns', 'gl_contingencies': 'contingencies',
    'gl_evaluations': 'evaluations', 'gl_n1_columns': 'n1_columns', 'gl_n1_hourly': 'n1_hourly',
    'gl_n1_pairs': 'n1_pairs', 'gl_pairs': 'result_pairs', 'gl_results': 'assessment_results',
    'gl_times': 'result_times', 'gl_time_columns': 'result_time_columns', 'gl_unresolved_rows': 'unresolved_rows',
    'gl_values': 'result_values',
    'pf_scenarios': 'scenarios', 'pf_scenario_runs': 'scenario_runs', 'pf_scenario_cells': 'scenario_cells',
    'pf_scenario_provenance': 'scenario_provenance', 'pf_run_values': 'run_values', 'pf_run_times': 'run_times',
    'pf_run_notes': 'run_notes', 'pf_element_limits': 'element_limits', 'pf_jobs': 'calculation_jobs',
    'pf_catalog': 'study_catalog', 'pf_progress': 'calculation_progress', 'pf_lodf': 'lodf',
    'pf_lodf_undefined': 'lodf_undefined', 'pf_area_flows': 'area_flows', 'pf_area_times': 'area_times',
    'rd_imports': 'redispatch_imports', 'rd_hours': 'redispatch_hours',
    'rd_reference_hours': 'redispatch_reference_hours',
}
EARLIER = {new: old for old, new in RENAMED.items()}

RENAMED_INDEXES = {
    'gl_columns_element': 'result_columns_element', 'gl_element_assets_asset': 'element_assets_asset',
    'gl_element_terminals_bus': 'element_terminals_bus', 'gl_n1_pairs_rank': 'n1_pairs_rank',
    'gl_plants_by_name': 'plants_by_name', 'gl_results_assessment': 'assessment_results_by_case',
    'pf_scenarios_analysis': 'scenarios_analysis', 'rd_hours_by_time': 'redispatch_hours_by_time',
    'rd_imports_analysis': 'redispatch_imports_analysis',
}

# Read in the order they were written (ORDER BY rowid), so their views carry the rowid along.
_ORDERED = {'assessments', 'cases', 'assessment_results', 'scenarios', 'redispatch_imports'}


def current(name):
    """The current name of a table or index, whichever one the file uses."""
    return RENAMED.get(name) or RENAMED_INDEXES.get(name) or name


def _tables(db):
    return {row[0] for row in db.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}


def file_name(db, table):
    """The name the file itself uses for `table`: the earlier one until it has been written again."""
    old = EARLIER.get(table)
    present = _tables(db)
    return old if old in present and table not in present else table


def has_table(db, name):
    """Whether `name` can be queried on this connection: a table or view of the file or of the connection."""
    query = "SELECT 1 FROM {} WHERE type IN ('table','view') AND name=?"
    return any(db.execute(query.format(catalog), (name,)).fetchone()
               for catalog in ('main.sqlite_master', 'sqlite_temp_master'))


def current_names(db):
    """Let this connection read a file with earlier table names under the current ones. The file is not changed."""
    present = _tables(db)
    for old, new in RENAMED.items():
        if old in present and new not in present:
            rowid = 'rowid AS rowid,' if new in _ORDERED else ''
            db.execute(f'CREATE TEMP VIEW IF NOT EXISTS "{new}" AS SELECT {rowid}* FROM main."{old}"')


def rename_tables(db):
    """Give a file with earlier names the current ones. Only for an explicit write; all or nothing."""
    present = _tables(db)
    pairs = [(old, new) for old, new in RENAMED.items() if old in present and new not in present]
    if not pairs:
        return
    db.execute('SAVEPOINT current_names')
    try:
        for old, new in pairs:
            db.execute(f'ALTER TABLE main."{old}" RENAME TO "{new}"')  # SQLite rewrites references and views
        indexes = db.execute("SELECT name, sql FROM main.sqlite_master WHERE type='index' AND sql IS NOT NULL").fetchall()
        for name, sql in indexes:
            if name in RENAMED_INDEXES:
                db.execute(f'DROP INDEX main."{name}"')
                db.execute(sql.replace(name, RENAMED_INDEXES[name], 1))
    except BaseException:
        db.execute('ROLLBACK TO current_names')
        raise
    finally:
        db.execute('RELEASE current_names')
