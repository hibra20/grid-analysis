"""Native Multi-Source Intelligence Dashboard data and original source findings, separate from dashboard criteria."""

import json

from app.analysis import metadata
from app.simulation import sweeps, values
from app.simulation.grids import grid_name
from app.simulation.states import INVALID_OR_MISSING
from app.simulation.names import current, file_name
import re

# Version of the result contract written by the bridge (assessments.result_schema_version). 1: imports made
# before analyses, master data and import status were recorded; 2: with them.
RESULT_SCHEMA_VERSION = 5

TABLES = """
-- One analysis: one import of one PowerFactory run. status: importing, complete or failed ('unknown' for an import
-- made before the status was recorded). calculation_types: JSON list of the result kinds (QDS, n-1, (n-1)').
CREATE TABLE IF NOT EXISTS assessments (
    id TEXT PRIMARY KEY, native_run_id TEXT NOT NULL, project TEXT NOT NULL,
    study_case TEXT NOT NULL, engine_version TEXT NOT NULL, created_at TEXT NOT NULL,
    settings TEXT NOT NULL, configuration TEXT NOT NULL, mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unknown', source_system TEXT NOT NULL DEFAULT 'PowerFactory',
    calculation_types TEXT NOT NULL DEFAULT '[]', project_path TEXT NOT NULL DEFAULT '',
    study_case_path TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL DEFAULT '',
    period_start INTEGER, period_end INTEGER, result_schema_version INTEGER NOT NULL DEFAULT 1
);
-- Master data of every monitored element of an analysis. element_id is the internal key (SHA-256 of
-- "<project path>|<element path>"); mrid is the object's CIM RDF ID (cimRdfId), NULL when it has none.
CREATE TABLE IF NOT EXISTS elements (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL,
    name TEXT NOT NULL, class_name TEXT NOT NULL, path TEXT NOT NULL, grid TEXT NOT NULL,
    nominal_kv REAL, mrid TEXT,
    PRIMARY KEY(assessment_id, element_id)
);
-- The grids (areas) at the two ends of a branch: first terminal (bus1/bushv) and second (bus2/buslv). A branch
-- whose ends lie in two grids connects them; its active power is the flow between the areas (app/simulation/areas.py).
CREATE TABLE IF NOT EXISTS branch_ends (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL,
    from_grid TEXT, to_grid TEXT, PRIMARY KEY(assessment_id, element_id)
);
CREATE TABLE IF NOT EXISTS cases (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), case_id TEXT NOT NULL,
    name TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL, definition TEXT NOT NULL,
    PRIMARY KEY(assessment_id, case_id)
);
CREATE TABLE IF NOT EXISTS evaluations (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), case_id TEXT NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(assessment_id, case_id)
);
CREATE TABLE IF NOT EXISTS assessment_results (
    id TEXT PRIMARY KEY, assessment_id TEXT NOT NULL REFERENCES assessments(id),
    case_id TEXT NOT NULL, kind TEXT NOT NULL, native_name TEXT NOT NULL, native_path TEXT NOT NULL,
    status TEXT NOT NULL, reason TEXT NOT NULL, metadata TEXT NOT NULL, analysis_run_id TEXT
);
CREATE INDEX IF NOT EXISTS assessment_results_by_case ON assessment_results(assessment_id, case_id, kind);
-- Rows whose native identity could not be resolved. Never used as an identified contingency or inferred OK.
CREATE TABLE IF NOT EXISTS unresolved_rows (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), t INTEGER NOT NULL, row_index INTEGER NOT NULL,
    diagnostic TEXT NOT NULL, cells TEXT NOT NULL, PRIMARY KEY(result_id,t,row_index)
);
-- result_columns: app/analysis/metadata.py. It is a view, which no foreign key can refer to; integrity.py checks column_id.
CREATE TABLE IF NOT EXISTS contingencies (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), id TEXT NOT NULL,
    name TEXT NOT NULL, path TEXT NOT NULL, equipment TEXT NOT NULL,
    PRIMARY KEY(result_id, id)
);
CREATE TABLE IF NOT EXISTS result_times (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), t INTEGER NOT NULL,
    PRIMARY KEY(result_id, t)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS result_time_columns (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), t INTEGER NOT NULL, column_id INTEGER NOT NULL,
    PRIMARY KEY(result_id, t, column_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS result_pairs (
    result_id TEXT NOT NULL, t INTEGER NOT NULL, contingency_id TEXT NOT NULL,
    PRIMARY KEY(result_id, contingency_id, t),
    FOREIGN KEY(result_id, contingency_id) REFERENCES contingencies(result_id, id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS result_values (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), t INTEGER NOT NULL, contingency_id TEXT NOT NULL,
    column_id INTEGER NOT NULL, value REAL, code INTEGER, state TEXT NOT NULL,
    PRIMARY KEY(result_id, contingency_id, column_id, t)
) WITHOUT ROWID;
-- n-1 summaries written while a sweep is imported, so that the dashboard never scans the raw cells.
-- Per monitored column and study time: the lowest and highest value over every contingency, the contingency that
-- gave it, and how many contingencies violate the limits of the run's settings (lower / upper of n1_columns).
CREATE TABLE IF NOT EXISTS n1_hourly (
    result_id TEXT NOT NULL, column_id INTEGER NOT NULL, t INTEGER NOT NULL,
    low REAL, low_contingency TEXT, high REAL, high_contingency TEXT, violations INTEGER NOT NULL,
    PRIMARY KEY(result_id, column_id, t)
) WITHOUT ROWID;
-- Per monitored column over the whole sweep: extremes, limits used, study times with a violation.
-- severity: how far the worst value lies beyond its limit (negative: inside), for ranking.
CREATE TABLE IF NOT EXISTS n1_columns (
    result_id TEXT NOT NULL, column_id INTEGER NOT NULL, metric TEXT NOT NULL,
    low REAL, low_t INTEGER, low_contingency TEXT, high REAL, high_t INTEGER, high_contingency TEXT,
    lower REAL, upper REAL, severity REAL, violation_times INTEGER NOT NULL, violations INTEGER NOT NULL,
    PRIMARY KEY(result_id, column_id)
);
"""

# Durable identity of equipment across analyses (app/simulation/assets.py), layout 24.
ASSET_TABLES = """
    -- One piece of equipment, independent of any analysis. mrid: its CIM RDF ID when one is known.
    CREATE TABLE IF NOT EXISTS assets (
        id TEXT PRIMARY KEY, mrid TEXT UNIQUE, first_assessment_id TEXT NOT NULL, created_at TEXT NOT NULL
    );
    -- Which asset an element of an analysis is, and on what evidence the two were matched.
    CREATE TABLE IF NOT EXISTS element_assets (
        assessment_id TEXT NOT NULL, element_id TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES assets(id),
        match TEXT NOT NULL CHECK(match IN ('mrid','element','new','ambiguous')),
        PRIMARY KEY(assessment_id, element_id), UNIQUE(assessment_id, asset_id),
        FOREIGN KEY(assessment_id, element_id) REFERENCES elements(assessment_id, element_id)
    );
    CREATE INDEX IF NOT EXISTS element_assets_asset ON element_assets(asset_id);
"""

# Optional native terminal facts, layout 25. A connected bus need not itself be monitored, so bus_id deliberately
# has no foreign key to elements. Missing native connections have no row; unknown bus voltage stays NULL.
ELEMENT_TERMINALS_TABLE = """
    CREATE TABLE IF NOT EXISTS element_terminals (
        assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL,
        terminal TEXT NOT NULL, bus_id TEXT NOT NULL, bus_name TEXT NOT NULL, bus_path TEXT NOT NULL,
        nominal_kv REAL,
        PRIMARY KEY(assessment_id, element_id, terminal)
    );
    CREATE INDEX IF NOT EXISTS element_terminals_bus ON element_terminals(assessment_id, bus_id);
"""

# Network variations (app/simulation/variations.py), layout 29. Only exceptions: equipment without a row in
# variation_states exists during the whole period. An interval holds from start_t up to, not including, end_t.
VARIATION_TABLES = """
CREATE TABLE IF NOT EXISTS variation_stages (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), t INTEGER NOT NULL,
    variation TEXT NOT NULL, stage TEXT NOT NULL,
    PRIMARY KEY(assessment_id, t, variation, stage)
);
-- state: not_built, removed or out_of_service. mrids: JSON list of every CIM RDF ID of the object, so that a map finds
-- it although it may have no result (elements holds monitored equipment only).
CREATE TABLE IF NOT EXISTS variation_states (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL, position INTEGER NOT NULL,
    name TEXT NOT NULL, class_name TEXT NOT NULL, path TEXT NOT NULL, mrids TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('not_built','removed','out_of_service')),
    start_t INTEGER, end_t INTEGER, stage TEXT NOT NULL,
    PRIMARY KEY(assessment_id, element_id, position)
);
"""


# Per contingency and overloaded branch over a whole sweep: the highest loading after the contingency, the study time
# of it and at how many study times the branch was above its limit. Written once at import (sweeps.SweepWriter), so the
# n-1 pairs chart never aggregates the raw cells per request (385,000 cells per sweep in the 30,000-element test,
# far more in a real run). Only pairs above the limit at least once are stored.
N1_PAIRS_TABLE = """
CREATE TABLE IF NOT EXISTS n1_pairs (
    result_id TEXT NOT NULL, contingency_id TEXT NOT NULL, column_id INTEGER NOT NULL,
    post REAL NOT NULL, t INTEGER NOT NULL, over_n INTEGER NOT NULL, upper REAL,
    PRIMARY KEY(result_id, contingency_id, column_id)
) WITHOUT ROWID;
-- The chart shows the strongest pairs first: read the top N in index order instead of sorting every pair.
CREATE INDEX IF NOT EXISTS n1_pairs_rank ON n1_pairs(result_id, post DESC, over_n DESC);
"""

# Indexes added after tables already existed in the field: {name: statement}. A new database gets them with its tables
# and an import creates them; an existing database gets them only on request (scripts/add_indexes.py), never by being
# opened. The layout number stays, so older program versions still open the file.
#   result_columns_element: the columns of ONE element in a result. The n-1 comparison of a whole sweep does not need it
#   (sweeps.REFERENCE_COLUMNS_SQL). In a file begun with layout 28 it is an index of result_equipment (metadata.COLUMN_INDEX).
INDEXES = {'result_columns_element': 'CREATE INDEX IF NOT EXISTS result_columns_element '
                                 'ON result_columns(result_id, element_id, metric, column_id)'}


def missing_indexes(db):
    """Names of INDEXES this database does not have (its tables assumed present)."""
    present = {current(row[0]) for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    return [name for name in INDEXES if name not in present]


def create_indexes(db):
    """Create what is missing, inside the caller's transaction; returns the created names."""
    created = missing_indexes(db)
    for name in created:
        if not metadata.begun_before(db):
            db.execute(metadata.COLUMN_INDEX)
            continue
        # A file not written since its tables were renamed still has the earlier table names.
        db.execute(re.sub(r'(\bON\s+)(\w+)', lambda found: found[1] + file_name(db, found[2]), INDEXES[name]))
    return created


def decode_row(row, fields=()):
    if row is None:
        return None
    result = dict(row)
    for field in fields:
        result[field] = json.loads(result[field])
    return result


def named_assessment(result):
    if result is not None:
        result['name'] = result['configuration'].get('analysis_name') or '{} - {}'.format(result['project'], result['native_run_id'])
    return result


def assessments(db):
    return [named_assessment(decode_row(row, ('settings', 'configuration'))) for row in db.execute(
        'SELECT * FROM assessments ORDER BY created_at DESC, id DESC')]


def assessment(db, identifier, summary=False):
    result = decode_row(db.execute('SELECT * FROM assessments WHERE id=?', (identifier,)).fetchone(),
                        ('settings', 'configuration'))
    if result is not None:
        result['cases'] = [decode_row(row, ('definition',)) for row in db.execute(
            'SELECT * FROM cases WHERE assessment_id=? ORDER BY rowid', (identifier,))]
        payload = "json_remove(payload,'$.n1.statistics','$.n1.reference_statistics')" if summary else 'payload'
        result['evaluations'] = {row[0]: json.loads(row[1]) for row in db.execute(
            'SELECT case_id,' + payload + ' FROM evaluations WHERE assessment_id=?', (identifier,))}
        if summary:
            for evaluation in result['evaluations'].values():
                episodes = evaluation.get('episodes') or []
                evaluation['episodes_total'] = len(episodes)
                evaluation['episodes'] = episodes[:100]
        result['results'] = [decode_row(row, ('metadata',)) for row in db.execute(
            'SELECT * FROM assessment_results WHERE assessment_id=? ORDER BY rowid', (identifier,))]
    return named_assessment(result)


def result(db, identifier):
    return decode_row(db.execute('SELECT * FROM assessment_results WHERE id=?', (identifier,)).fetchone(), ('metadata',))


def columns(db, identifier):
    return [dict(row) for row in db.execute(
        'SELECT * FROM result_columns WHERE result_id=? ORDER BY column_id', (identifier,))]


def contingencies(db, identifier, offset=0, limit=100):
    return [decode_row(row, ('equipment',)) for row in db.execute(
        'SELECT * FROM contingencies WHERE result_id=? ORDER BY name,id LIMIT ? OFFSET ?',
        (identifier, limit, offset))]


def times(db, identifier, offset=0, limit=1000):
    return [row[0] for row in db.execute(
        'SELECT t FROM result_times WHERE result_id=? ORDER BY t LIMIT ? OFFSET ?', (identifier, limit, offset))]


def series(db, identifier, column, contingency, start=None, end=None, limit=1000, offset=0):
    """Raw sparse cells, preserving code 3 and missing time/row/column separately.

    Code 3 is implicit only when both a native row and a native column exist
    at this study time. It is never converted into a measured zero or OK.
    """
    native = result(db, identifier)
    if native['kind'] == 'QDS':
        return qds_series(db, native, column, start, end, limit, offset)
    rows = sweeps.series_rows(db, identifier, column, contingency, start, end, limit, offset)
    found = []
    for row in rows:
        if row['state'] == 'not_converged':
            state, code = 'not_converged', None
        elif row['pair_time'] is None:
            state, code = 'missing_row', None
        elif row['column_time'] is None:
            state, code = 'missing_column', None
        elif row['state'] is not None:
            state, code = row['state'], row['code']
        else:
            state, code = 'not_recorded', 3
        found.append({'timestamp': row['t'], 'value': row['value'], 'code': code, 'state': state})
    return found



def series_columns(db, identifier, column, contingency, start=None, end=None, limit=1000, offset=0):
    """Bounded numeric columns, retaining native codes and independent sparse presence flags."""
    import pyarrow as pa
    import pyarrow.compute as pc
    from app.simulation import columnar
    native = result(db, identifier)
    if native['kind'] == 'QDS':
        points = qds_series(db, native, column, start, end, limit, offset)
        stamps = pa.array([p['timestamp'] for p in points], pa.int64())
        vals = pa.array([p['value'] for p in points], pa.float64())
        codes = pa.array([p['code'] for p in points], pa.int64())
        state = pa.array([p['state'] for p in points], pa.string())
        presence = {}
    else:
        rows = sweeps.series_rows(db, identifier, column, contingency, start, end, limit, offset)
        schema = [('t',pa.int64()),('row',pa.int64()),('column',pa.int64()),('v',pa.float64()),('code',pa.int64()),('state',pa.string())]
        columns = zip(*rows) if rows else [[] for _ in schema]
        table = pa.table({name:pa.array(c,kind) for c,(name,kind) in zip(columns,schema)})
        row = pc.is_valid(table['row'])
        recorded = pc.is_valid(table['column'])
        failed = pc.fill_null(pc.equal(table['state'], 'not_converged'), False)
        state = pc.if_else(pc.invert(row), 'missing_row', pc.if_else(failed, 'not_converged', pc.if_else(pc.invert(recorded), 'missing_column',
                          pc.fill_null(table['state'], 'not_recorded'))))
        codes = pc.if_else(pc.and_(row,recorded),pc.if_else(pc.is_null(table['state']),3,table['code']),None)
        stamps, vals = table['t'],table['v']
        presence = {'row_present':pc.cast(row,pa.uint8()),'column_present':pc.cast(recorded,pa.uint8())}
    dictionary = pc.unique(state).to_pylist()
    state_ids = pc.cast(pc.index_in(state,value_set=pa.array(dictionary,pa.string())),pa.int32())
    meta = dict(kind='native_series',result_id=identifier,column_id=column,contingency_id=contingency or None,
                offset=offset,limit=limit,states=dictionary,time_unit='epoch_seconds_utc')
    return columnar.encode(meta, {'t':stamps,'v':vals,'code':codes,'state':state_ids,**presence})

def qds_series(db, native, column, start, end, limit, offset):
    condition, params = '', [native['id']]
    if start is not None:
        condition += ' AND tm.t>=?'
        params.append(start)
    if end is not None:
        condition += ' AND tm.t<?'
        params.append(end)
    rows = db.execute(
        'SELECT tm.t,(SELECT s.id FROM analysis_series s WHERE s.run_id=? AND s.element_id=c.element_id '
        'AND s.metric_id=c.metric) series,q.state,q.code FROM result_times tm '
        'JOIN result_columns c ON c.result_id=tm.result_id AND c.column_id=? '
        "LEFT JOIN result_values q ON q.result_id=tm.result_id AND q.t=tm.t AND q.column_id=c.column_id AND q.contingency_id='' "
        'WHERE tm.result_id=?' + condition + ' ORDER BY tm.t LIMIT ? OFFSET ?',
        (native['analysis_run_id'], column, *params, limit, offset)).fetchall()
    # The values of the page, from wherever the run keeps them (SQLite or its Parquet file).
    series = rows[0]['series'] if rows else None
    stored = {} if series is None else {r[0]: r[1] for r in values.query(
        db, native['analysis_run_id'],
        'SELECT t, value FROM analysis_values WHERE series_id=? AND t>=? AND t<=?', (series, rows[0]['t'], rows[-1]['t']))}
    return [{'timestamp': row['t'], 'value': stored.get(row['t']),
             'state': row['state'] or ('value' if stored.get(row['t']) is not None else INVALID_OR_MISSING),
             'code': row['code']} for row in rows]


def sweep_index(db, analysis=None):
    """Native n-1 cases of ONE analysis, independent of QDS links. Reads metadata only."""
    from app.simulation import across
    chosen = across.resolve_analysis(db, analysis)
    if chosen is None:
        latest = db.execute('SELECT id FROM assessments ORDER BY created_at DESC,rowid DESC LIMIT 1').fetchone()
        chosen = latest[0] if latest else None
    state = db.execute('SELECT status FROM assessments WHERE id=?', (chosen,)).fetchone()
    cases = {}
    for row in db.execute(
        "SELECT r.id,r.case_id,r.kind,r.status,r.reason,COALESCE(c.name,r.case_id) AS name "
        "FROM assessment_results r LEFT JOIN cases c ON c.assessment_id=r.assessment_id AND c.case_id=r.case_id "
        "WHERE r.assessment_id=? AND r.kind IN (?,?) ORDER BY r.rowid", (chosen, 'n-1', "(n-1)'")):
        item = cases.setdefault(row['case_id'], {'id': chosen + '-' + row['case_id'], 'case_id': row['case_id'],
                                                'name': row['name'], 'sweeps': []})
        item['sweeps'].append({'id': row['id'], 'kind': row['kind'], 'status': row['status'], 'reason': row['reason']})
    return {'analysis': chosen, 'status': state[0] if state else None, 'scenarios': list(cases.values())}


def n1_pairs(db, scenario_id, kind="(n-1)'", start=None, end=None, limit=100, grid=None, kv=None,
             equipment="all", element_ids=None, off=()):
    """Which contingency overloads which branch, and how strongly: per pair the highest loading after the
    contingency, the loading before it at that time, and the hours above the branch's limit, worst first.

    `grid`, `kv`, `equipment` and `element_ids` keep the pairs whose overloaded branch matches the plot filter;
    the contingency may lie anywhere, since its effect across grids is the point. Filtering happens before
    `limit`, so a chosen element cannot disappear merely because it was outside the unfiltered top N.

    `kind` "(n-1)'" is the sweep with the scenario's planned outages, "n-1" the one without (before: the QDS of the
    planning case, or REF). Reads the recorded n-1 cells (above the recording limit) and one value per pair from
    the QDS. None when the scenario has no such sweep.

    `off` = [(element id, start, end)]: equipment left out at the study times in [start, end), at which the case switches it off.
    """
    assessment, _sep, case = scenario_id.rpartition('-')
    native = db.execute("SELECT id, json_extract(metadata, '$.step_seconds'), json_extract(metadata, '$.n1_pairs') "
                        "FROM assessment_results WHERE assessment_id=? AND case_id=? AND kind=?",
                        (assessment, case, kind)).fetchone()
    if native is None:
        return None
    identifier, step_seconds, pairs_ready = native
    stamps = [r[0] for r in db.execute('SELECT t FROM result_times WHERE result_id=? ORDER BY t', (identifier,))]
    if not isinstance(step_seconds, (int, float)) or step_seconds <= 0:
        step_seconds = min((b - a for a, b in zip(stamps, stamps[1:])), default=3600)
    step = step_seconds / 3600
    stored = start is None and end is None and pairs_ready
    column_sql = ("SELECT c.column_id, c.element_id, c.name, c.path, e.nominal_kv, "
                  "CASE WHEN c.class_name IN ('ElmTr2', 'ElmTr3') THEN 'transformer' ELSE 'line' END FROM result_columns c "
                  'LEFT JOIN elements e ON e.assessment_id=? AND e.element_id=c.element_id WHERE c.result_id=?')
    chosen_ids = set(element_ids or ())
    filtered = grid is not None or kv is not None or equipment != 'all' or chosen_ids
    if stored and not filtered and not off:
        # The usual chart: every branch, the strongest N first. Counts and the top N come straight from the stored
        # pairs and their rank index; branch details only for the rows shown.
        total, contingency_count, element_count = db.execute(
            'SELECT COUNT(*), COUNT(DISTINCT contingency_id), COUNT(DISTINCT column_id) FROM n1_pairs WHERE result_id=?',
            (identifier,)).fetchone()
        shown = db.execute(
            'SELECT contingency_id, column_id, post, t, over_n, upper FROM n1_pairs WHERE result_id=? '
            'ORDER BY post DESC, over_n DESC, contingency_id, column_id LIMIT ?', (identifier, limit)).fetchall()
        wanted = sorted({r[1] for r in shown})
        columns = {r[0]: r[1:] for r in db.execute(
            column_sql + ' AND ' + values.sqlite_in('c.column_id'), (assessment, identifier, json.dumps(wanted)))} if wanted else {}
    else:
        found = (db.execute('SELECT contingency_id, column_id, post, t, over_n, upper FROM n1_pairs WHERE result_id=?',
                            (identifier,)).fetchall() if stored
                 else sweeps.overload_pairs(db, identifier, start, end))
        columns = {r[0]: r[1:] for r in db.execute(column_sql, (assessment, identifier))}
        if off:
            # Only these branches are read again, and only when they are in service at some study time.
            windows = {}
            for element, first, last in off:
                windows.setdefault(element, []).append((first, last))
            away = {column: windows[row[0]] for column, row in columns.items() if row[0] in windows}
            found = [r for r in found if r[1] not in away]
            back = [(column, *window) for column, own in away.items() for window in own if not all(
                any((a is None or a <= t) and (b is None or t < b) for a, b in own) for t in stamps)]
            if back:
                found += sweeps.overload_pairs(db, identifier, start, end, back)
        if filtered:
            found = [r for r in found if (grid is None or grid_name(columns[r[1]][2]) == grid)
                     and (kv is None or columns[r[1]][3] == kv)
                     and (equipment == 'all' or columns[r[1]][4] == equipment)
                     and (not chosen_ids or columns[r[1]][0] in chosen_ids)]
        found.sort(key=lambda r: (-r[2], -r[4], r[0], r[1]))
        shown = found[:limit]
        total, contingency_count, element_count = len(found), len({r[0] for r in found}), len({r[1] for r in found})
    names = dict(db.execute('SELECT id, name FROM contingencies WHERE result_id=?', (identifier,)).fetchall())
    prime = kind == "(n-1)'"
    pre = db.execute("SELECT analysis_run_id FROM assessment_results WHERE assessment_id=? AND case_id=? AND kind='QDS' "
                     'AND analysis_run_id IS NOT NULL', (assessment, case if prime else 'REF')).fetchone()
    before = {}
    if pre is not None and shown:
        elements = sorted({columns[r[1]][0] for r in shown})
        times = sorted({r[3] for r in shown})
        before = {(row[0], row[1]): row[2] for row in values.query(
            db, pre[0],
            'SELECT se.element_id, v.t, v.value FROM analysis_series se JOIN analysis_values v ON v.series_id=se.id '
            f"WHERE se.run_id=? AND se.metric_id='loading' AND se.element_id IN {values.IDS} AND v.t IN {values.IDS}",
            (pre[0], values.IdList(elements), values.IdList(times)))}
    pairs = []
    for contingency, column, post, t, over, upper in shown:
        element_id, name, path, nominal_kv, element_type = columns[column]
        pairs.append({
            'contingency': names.get(contingency, contingency), 'element_id': element_id, 'element': name,
            'grid': grid_name(path), 'nominal_kv': nominal_kv, 'type': element_type,
            'post': post, 't': t, 'pre': before.get((element_id, t)),
            'limit': upper if upper is not None else 100.0, 'hours_over': over * step,
        })
    return {
        'scenario_id': scenario_id, 'kind': kind, 'result_id': identifier,
        'before': 'planning case' if prime else 'REF', 'step_hours': step,
        'period': [stamps[0], stamps[-1]] if stamps else None,
        'total_pairs': total,
        'contingencies': contingency_count, 'elements': element_count,
        'pairs': pairs,
    }


# How a sweep was calculated and what is not in it, from its metadata; null when the import did not record it.
COVERAGE = ('method', 'only_critical', 'screening', 'retried', 'uncalculated_times', 'missing_times', 'left_out_times', 'cut_off',
            'not_converged_loadflows', 'calculated_loadflows', 'unreadable_cells', 'step_seconds')


def n1_course(db, scenario_id, kind="(n-1)'", metric='loading', start=None, end=None, grid=None, kv=None,
              equipment='all', element_ids=None):
    """The n-1 sweep of a scenario over its study times: the worst value with its element and contingency, how much is beyond
    a limit, and the contingencies without a load flow solution. grid, kv, equipment and element_ids choose the elements
    looked at; the contingency may lie anywhere. points is None for a result imported before the course was kept; the method
    and coverage of the sweep come with it. None when the scenario has no such sweep."""
    assessment, _sep, case = scenario_id.rpartition('-')
    native = db.execute('SELECT id, status, reason, metadata FROM assessment_results WHERE assessment_id=? AND case_id=? AND kind=?',
                        (assessment, case, kind)).fetchone()
    if native is None:
        return None
    identifier, status, reason, metadata = native
    chosen_ids, columns = set(element_ids or ()), None
    if grid is not None or kv is not None or equipment != 'all' or chosen_ids:
        columns = [number for number, element, path, class_name, nominal_kv in db.execute(
            'SELECT c.column_id, c.element_id, c.path, c.class_name, e.nominal_kv FROM result_columns c LEFT JOIN elements e '
            'ON e.assessment_id=? AND e.element_id=c.element_id WHERE c.result_id=? AND c.metric=?', (assessment, identifier, metric))
            if (grid is None or grid_name(path) == grid) and (kv is None or nominal_kv == kv)
            and (not chosen_ids or element in chosen_ids)
            and (equipment == 'all' or metric != 'loading' or (class_name in ('ElmTr2', 'ElmTr3')) == (equipment == 'transformer'))]
    metadata = json.loads(metadata or '{}')
    failed, contingencies = sweeps.not_converged(db, identifier, start=start, end=end)
    return {
        'scenario_id': scenario_id, 'kind': kind, 'result_id': identifier, 'status': status, 'reason': reason, 'metric': metric,
        'points': sweeps.course(db, identifier, metric, start, end, columns),
        'not_converged': {'total': failed, 'contingencies': contingencies},
        'coverage': {name: metadata.get(name) for name in COVERAGE},
    }


def n1_changes(db, scenario_id, scope, start=None, end=None, tolerance=sweeps.CHANGE_TOLERANCE, off=()):
    """{element: what (n-1)' changes against n-1} (sweeps.changes) of the branches in the scope, with their names; None when
    the scenario does not have both sweeps."""
    from app.simulation.grids import in_scope
    assessment, _sep, case = scenario_id.rpartition('-')
    results = dict(db.execute('SELECT kind, id FROM assessment_results WHERE assessment_id=? AND case_id=? AND kind IN (?,?)',
                              (assessment, case, 'n-1', "(n-1)'")).fetchall())
    if len(results) < 2:
        return None
    found = sweeps.changes(db, results["(n-1)'"], results['n-1'], start, end, tolerance, off)
    names = dict(db.execute('SELECT id, name FROM contingencies WHERE result_id IN (?,?)', tuple(results.values())).fetchall())
    known = {element: (name, grid_name(path), nominal_kv) for element, name, path, nominal_kv in db.execute(
        'SELECT c.element_id, c.name, c.path, e.nominal_kv FROM result_columns c LEFT JOIN elements e ON e.assessment_id=? '
        "AND e.element_id=c.element_id WHERE c.result_id IN (?,?) AND c.metric='loading'", (assessment, *results.values()))}
    listed = {}
    for element, entry in found.items():
        name, grid, nominal_kv = known[element]
        if in_scope(grid, nominal_kv, scope):
            listed[element] = {'name': name, 'grid': grid, 'nominal_kv': nominal_kv, **entry,
                               'contingency': names.get(entry['contingency'], entry['contingency'])}
    return listed


def n1_states(db, scenario_id, scope=None, start=None, end=None, tolerance=sweeps.CHANGE_TOLERANCE):
    """The critical branches of the n-1 and the (n-1)' sweep of a scenario: per kind whether it exists and, per
    overloaded branch, its name, grid, nominal voltage, the highest loading after a contingency with its limit, time,
    the loading before it at that time and the hours above the limit, and how many contingencies overload the branch.
    `changes` compares the two sweeps at the same contingency and study time (n1_changes).
    Equipment the case switches off is left out while it is off, in both sweeps.
    The scope (grids / nominal voltages left out) applies to the overloaded branch; the contingency may lie anywhere."""
    from app.simulation.across import elements_off
    from app.simulation.grids import FULL_SCOPE, in_scope
    off = elements_off(db, scenario_id)
    scope = scope or FULL_SCOPE
    found = {}
    for kind in ("n-1", "(n-1)'"):
        result = n1_pairs(db, scenario_id, kind, start, end, limit=100_000, off=off)
        if result is None:
            found[kind] = {"available": False, "elements": {}}
            continue
        elements, causes = {}, {}
        for pair in result["pairs"]:
            if not in_scope(pair["grid"], pair["nominal_kv"], scope):
                continue
            causes.setdefault(pair["element_id"], set()).add(pair["contingency"])
            entry = elements.get(pair["element_id"])
            if entry is None or pair["post"] > entry["post"]:
                elements[pair["element_id"]] = {"name": pair["element"], "grid": pair["grid"],
                                                "nominal_kv": pair["nominal_kv"],
                                                "post": pair["post"], "limit": pair["limit"],
                                                "contingency": pair["contingency"], "t": pair["t"],
                                                "pre": pair["pre"], "hours_over": pair["hours_over"]}
        for element_id, entry in elements.items():
            entry["contingencies"] = len(causes[element_id])
        found[kind] = {"available": True, "elements": elements, "contingencies": result["contingencies"]}
    found["changes"] = n1_changes(db, scenario_id, scope, start, end, tolerance, off)
    return found
