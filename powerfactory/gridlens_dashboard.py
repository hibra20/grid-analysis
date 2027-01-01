"""Multi-Source Intelligence Dashboard calculation -> native results -> local dashboard storage.

Runs inside PowerFactory; the source Qt manager and Parquet writer need PyQt and pyarrow. All calculation,
case-manager and restoration logic belongs to the outage_assessment package beside this file (an unmodified
copy, see SOURCE.md), reached through gridlens_runtime. This adapter reads the
native results after restoration; no report table is built.

Every QDS run and every n-1 sweep is committed on its own, REF first: the
dashboard shows the first scenario while the remaining ones are still read.
"""

import hashlib
import json
import math
import uuid
from array import array
from contextlib import ExitStack
from datetime import datetime, timezone
from itertools import repeat

import gridlens_runtime as engine
import native_rows
import restore_journal
import variation_states
from app.analysis.metadata import next_series_id, update_statistics
from app.simulation import across, areas, imports, prepared, sweeps
from app.simulation import values as value_files
from app.simulation import assets, gridlens_store as raw_store, variations
from app.simulation.across import ENERGISED_MIN_PU, VOLTAGE, per_unit
from app.simulation.gridlens_store import RESULT_SCHEMA_VERSION
from app.simulation.grids import grid_name
from app.simulation.states import DE_ENERGISED, INVALID_OR_MISSING
from app.simulation.store import ScenarioStore
from outage_assessment.config import N1_METHOD_FULL
from outage_assessment.core.sweep_values import UNREADABLE, UNRECORDED, SweepValues
from outage_assessment.n1.results import N1_VARIABLES


STANDARD_METRICS = {
    'c:loading': 'loading', 'm:loading': 'loading',
    'm:u': 'voltage', 'm:u1': 'voltage',
    'm:P:bus1': 'active_power', 'm:P:bushv': 'active_power',
    'm:Q:bus1': 'reactive_power', 'm:Q:bushv': 'reactive_power',
    'm:S:bus1': 'apparent_power', 'm:S:bushv': 'apparent_power',
    'm:I:bus1': 'current', 'm:I:bushv': 'current',
}


def identifier(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def text_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _unit(result, column):
    try:
        return str(result.GetUnit(column) or '')
    except Exception:
        return ''


def cim_rdf_id(obj):
    """The CGMES mRID of a PowerFactory object: its CIM RDF ID (attribute cimRdfId, the one
    Application.SearchObjectsByCimId searches and ComGridtocim.AssignCimRdfIds assigns). None when the object has
    none, or several different ones; an mRID is never derived from a name or a path."""
    value = engine.safe_attr(obj, 'cimRdfId')
    values = value if isinstance(value, (list, tuple)) else [value]
    found = {text.strip() for text in values if isinstance(text, str) and text.strip()}
    return found.pop() if len(found) == 1 else None


def _category(kind):
    return ('bus' if kind == 'ElmTerm' else 'transformer' if kind in ('ElmTr2', 'ElmTr3') else 'line' if kind == 'ElmLne'
            else areas.category(kind) or 'other')


def _ends(obj):
    """Grids (areas) of the first (bus1/bushv) and second (bus2/buslv) terminal of a branch; None when unknown."""
    def grid_at(attributes):
        for attribute in attributes:
            cubicle = engine.safe_attr(obj, attribute)
            terminal = engine.safe_attr(cubicle, 'cterm') if cubicle else None
            if terminal:
                return grid_name(engine.object_key(terminal))
        return None
    return grid_at(('bus1', 'bushv')), grid_at(('bus2', 'buslv'))


class Elements:
    """What the import needs of a monitored object, read from PowerFactory once per import.

    Every kept result of one run records the same objects; name, class, grid
    scope, nominal voltage and voltage band are asked once and reused by every later QDS run and
    sweep. Without a grid selection every element is in scope and its grid is not
    read at all, as the package does. Every assessed element is written once to elements (the master data
    of the analysis), inside the transaction of the run that first records it: `flush()` writes the elements met
    since the last call in one statement.
    """

    def __init__(self, project_path, db=None, assessment_id=None):
        self.project_path = project_path
        self.db, self.assessment_id = db, assessment_id
        self.scoped = bool(engine.current_setting('monitoring_grids'))
        self._known = {}
        self._rows, self._ends = [], []

    def flush(self):
        if self.db is not None:
            self.db.executemany('INSERT OR IGNORE INTO elements VALUES(?,?,?,?,?,?,?,?)', self._rows)
            self.db.executemany('INSERT OR IGNORE INTO branch_ends VALUES(?,?,?,?)', self._ends)
        self._rows, self._ends = [], []

    def get(self, obj):
        """The facts of `obj`, or None when it is not assessed (out of scope, a DC node or an internal node
        of a station, which only repeats the voltage of its busbar)."""
        key = engine.object_key(obj)
        found = self._known.get(key)
        if found is None:
            kind = engine.class_name(obj)
            assessed = (not self.scoped or engine.element_in_scope(obj)) and not (
                kind == 'ElmTerm' and (engine.is_dc_terminal(obj) or engine.is_internal_node(obj)))
            found = self._known[key] = {
                'key': key, 'id': identifier(self.project_path + '|' + key), 'name': engine.object_name(obj),
                'class': kind, 'category': _category(kind), 'assessed': assessed, 'obj': obj,
            }
            if assessed:
                found['nominal_kv'] = engine.nominal_voltage(obj)
                found['area'] = grid_name(key)
                if found['category'] in ('line', 'transformer'):
                    found['ends'] = _ends(obj)
                # The element id (project and object path) stays the key; the mRID is recorded next to it.
                self._rows.append((self.assessment_id, found['id'], found['name'], kind, key, found['area'],
                                   found['nominal_kv'], cim_rdf_id(obj)))
                if 'ends' in found:
                    self._ends.append((self.assessment_id, found['id'], *found['ends']))
        return found if found['assessed'] else None

    def known(self, key):
        """The facts of an object that get() was asked for, by its full name."""
        return self._known[key]

    def limits(self, entry, metric):
        """(lower, upper) of the metric: the voltage band of a node, the loading limit of a branch."""
        if metric == 'voltage':
            if 'band' not in entry:
                entry['band'] = engine.voltage_band(entry.get('nominal_kv'))
            return entry['band']
        if metric == 'loading' and entry['category'] in ('line', 'transformer'):
            return None, engine.loading_limit(entry['category'])
        return None, None


def _column(db, result_id, column_id, entry, variable, unit, checked=None):
    metric = STANDARD_METRICS.get(variable, variable.replace(':', '_'))
    if checked is not None:
        from app.analysis.validation import validate_unit
        validate_unit(checked, f'result_columns[{result_id},{column_id}].unit', metric, unit, result_id, entry.get('area'))
    db.execute('INSERT OR IGNORE INTO result_columns VALUES(?,?,?,?,?,?,?,?,?)',
               (result_id, column_id, entry['id'], entry['name'], entry['key'], entry['class'], variable, metric, unit))
    return metric


def _native_result(db, assessment_id, case_id, kind, obj, status, reason='', metadata=None, analysis_run_id=None):
    result_id = uuid.uuid4().hex
    db.execute('INSERT INTO assessment_results VALUES(?,?,?,?,?,?,?,?,?,?)', (
        result_id, assessment_id, case_id, kind,
        engine.object_name(obj) if obj is not None else '',
        engine.object_key(obj) if obj is not None else '', status, reason,
        text_json(metadata or {}), analysis_run_id,
    ))
    return result_id


def _run_period(bundle):
    """(start, end) of the period every run of this assessment was calculated over, in epoch seconds.

    The package sets the QDS period of a run from the planned outages and restores it
    afterwards; the restored ComStatsim then shows the configured period, not the one the results cover.
    """
    ready = [plan for plan in bundle['request']['cases'] if plan['status'] == engine.PLAN_READY]
    if not bundle.get('n0', True):
        grid = bundle.get('n1_grid')
        return tuple(grid[:2]) if grid else (None, None)
    start, end, _step = engine.span_grid(bundle['qds'], ready)
    return start, end


def _qds_axis(result, period):
    rows, columns = int(result.GetNumberOfRows()), int(result.GetNumberOfColumns())
    if rows <= 0:
        raise engine.OutageAssessmentError('The QDS result has no rows.')
    column = engine.time_column(result, columns, rows)
    unit = engine.normalize_time_unit(result.GetUnit(column))
    if unit not in ('s', 'min', 'h', 'd'):
        raise engine.OutageAssessmentError('Unsupported QDS time unit: ' + str(unit))
    hours = []
    for row, value in enumerate(engine.read_column(result, column, rows)):
        if value is None:
            raise engine.OutageAssessmentError('The QDS time axis contains an invalid value.')
        hours.append(engine.time_in_hours(value, unit, row))
    if any(right <= left for left, right in zip(hours, hours[1:])):
        raise engine.OutageAssessmentError('The QDS time axis is not strictly increasing.')
    start, end = period
    origin = 0.0
    encoding = 'absolute'
    if not engine.is_absolute_time_axis(hours):
        if start is None or abs(hours[0]) > 1e-9:
            raise engine.OutageAssessmentError('Relative QDS time axis has no unambiguous configured origin.')
        origin, encoding = start, 'relative_to_qds_start'
    timestamps = [int(round(origin + hour * 3600)) for hour in hours]
    if len(set(timestamps)) != rows:
        raise engine.OutageAssessmentError('QDS timestamps cannot be represented uniquely in epoch seconds.')
    if start is not None and end is not None and (timestamps[0] < start - 1 or timestamps[-1] > end + 1):
        raise engine.OutageAssessmentError('QDS timestamps lie outside the period the run was calculated over.')
    return column, timestamps, encoding


def _values(result, column, rows):
    """All values of one QDS column from one GetColumnValues call.

    A column of finite numbers (the usual case) is checked as a whole; any other
    column is converted value by value as the package does (decimal commas, a
    de-energised NaN becomes None). Without an IntVec the package reads cell by cell.
    """
    vector = engine.COLUMN_BUFFER
    if vector is not None:
        try:
            code = engine.finite_number(result.GetColumnValues(vector, column))
            bulk = engine.safe_attr(vector, 'V')
        except Exception:
            code, bulk = None, None
        if code == 0.0 and isinstance(bulk, (list, tuple)) and len(bulk) == rows:
            try:
                numbers = array('d', bulk)
            except TypeError:
                numbers = None
            # The sum of finite numbers is finite unless it overflows; then the slow path decides.
            if numbers is not None and math.isfinite(sum(numbers)):
                return numbers.tolist()
            return [engine.finite_number(value) for value in bulk]
    return engine.read_column(result, column, rows)


# PowerFactory's per-step convergence flag of a QDS result (not 0: the load flow of that step did not converge).
NONCONVERGED_VARIABLE = 'b:noconv'


def _nonconverged_rows(result, column, rows):
    """Rows the result flags as not converged, as in main_qt.py read_qds: b:noconv set and not 0."""
    if column is None:
        return bytearray(rows)
    flagged = bytearray(rows)
    for row, value in enumerate(_values(result, column, rows)):
        if value is not None and value != 0:
            flagged[row] = 1
    return flagged


# Per time of a QDS run: extremes and violations (run_times), aggregated in groups of series with pyarrow.
RunTimes = prepared.RunTimes
ScenarioStats = prepared.RunStats


def _read_qds(db, assessment_id, run, bundle, catalog, elements, database, stats=None, window_sets=()):
    """One native column at a time, with every sample retained for the existing widgets.

    The values go straight into the run's Parquet file (app/simulation/values.py); SQLite gets the series, limits
    and the summaries. The file becomes visible together with the commit of the run.
    """
    obj = run.get('snapshot')
    case_id = run['id']
    analysis_id = uuid.uuid4().hex
    metadata = {'provenance': run.get('run_note') or 'CALCULATED', 'fingerprint': engine.result_fingerprint(obj)}
    result_id = _native_result(db, assessment_id, case_id, 'QDS', obj, 'completed',
                               metadata=metadata, analysis_run_id=analysis_id)
    from app.core.validation import report, issue, require_valid
    from app.analysis.validation import validate_unit
    checked = report(database, assessment_id)
    writer = None
    obj.Load()
    try:
        try:
            time_column, timestamps, encoding = _qds_axis(obj, catalog['run_period'])
        except engine.OutageAssessmentError as exc:
            issue(checked, 'QDS.timestamp', 'Eindeutige, streng steigende UTC-Zeitachse im berechneten Zeitraum', str(exc),
                  'Zeiteinheit, Zeitachse und Berechnungszeitraum des nativen ElmRes korrigieren.',
                  code='invalid_time', scenario=run.get('name') or case_id, model=catalog['project'])
            require_valid(checked)
        count = int(obj.GetNumberOfColumns())
        db.execute('INSERT INTO analysis_runs VALUES(?,?,?,?,?,?)', (
            analysis_id, run.get('name') or case_id, catalog['project'], catalog['study_case'], 'PowerFactory / Multi-Source Intelligence Dashboard', 'completed'))
        db.executemany('INSERT INTO result_times VALUES(?,?)', zip(repeat(result_id), timestamps))
        chosen = {}
        noconv_column = None
        for column in range(count):
            if column == time_column:
                continue
            owner, variable = obj.GetObject(column), str(obj.GetVariable(column))
            if variable == NONCONVERGED_VARIABLE and noconv_column is None:
                noconv_column = column
            if owner is None or variable.startswith('b:'):
                continue
            entry = elements.get(owner)
            if entry is None:
                continue
            metric = STANDARD_METRICS.get(variable, variable.replace(':', '_'))
            key = entry['key'], metric
            priority = 0 if variable in ('c:loading', 'm:u') else 1
            if key not in chosen or priority < chosen[key][0]:
                chosen[key] = priority, column, entry, variable
        elements.flush()
        if not chosen:
            raise engine.OutageAssessmentError('The QDS result has no in-scope numeric series.')
        writer = value_files.ValueWriter(database, analysis_id)
        import pyarrow.compute as pc
        pa = writer.pa
        # Steps PowerFactory flags as not converged: kept on the time axis, but every value of the step is stored as
        # missing, so no figure, verdict, chart or map uses numbers of a failed load flow (main_qt.py does the same).
        flagged = _nonconverged_rows(obj, noconv_column, len(timestamps))
        skip = pa.array([bool(x) for x in flagged], pa.bool_()) if any(flagged) else None
        no_value = pa.scalar(None, pa.float64())
        gaps = []
        per_time = RunTimes(len(timestamps))
        per_area = areas.AreaTimes(len(timestamps))
        per_scenario = ScenarioStats(timestamps, window_sets)
        # The transaction already owns SQLite's write lock. Reserve ids once, then insert metadata in batches.
        next_id = next_series_id(db)
        columns, series, limits, metrics, equipment = [], [], [], {}, {}
        ordered = list(chosen.values())
        for offset, (_priority, column, entry, variable) in enumerate(ordered):
            unit = _unit(obj, column)
            metric = STANDARD_METRICS.get(variable, variable.replace(':', '_'))
            validate_unit(checked, f'QDS.columns[{column}].unit', metric, unit, run.get('name') or case_id, catalog['project'])
            columns.append((result_id, column, entry['id'], entry['name'], entry['key'], entry['class'], variable, metric, unit))
            equipment.setdefault(entry['id'], (analysis_id, entry['id'], entry['name'], entry['class'], entry['category'], entry['key']))
            lower, upper = elements.limits(entry, metric)
            metrics.setdefault(metric, (analysis_id, metric, metric.replace('_', ' ').title(), unit, lower, upper))
            if lower is not None or upper is not None:
                limits.append((analysis_id, entry['id'], metric, lower, upper))
            series_id = next_id + offset
            series.append((series_id, analysis_id, metric, entry['id']))
        require_valid(checked)
        db.executemany('INSERT INTO result_columns VALUES(?,?,?,?,?,?,?,?,?)', columns)
        db.executemany('INSERT INTO analysis_elements VALUES(?,?,?,?,?,?)', equipment.values())
        db.executemany('INSERT INTO analysis_metrics VALUES(?,?,?,?,?,?)', metrics.values())
        db.executemany('INSERT INTO element_limits VALUES(?,?,?,?,?)', limits)
        db.executemany('INSERT INTO analysis_series VALUES(?,?,?,?)', series)
        metadata_rows = {'analysis_series': series, 'analysis_elements': equipment.values(), 'element_limits': limits}
        for row, stored, (_priority, column, entry, variable) in zip(series, columns, ordered):
            series_id, _run, metric, _element = row
            lower, upper = elements.limits(entry, metric)
            native_values = _values(obj, column, len(timestamps))
            arrow = pa.array(native_values, pa.float64())
            if skip is not None:
                arrow = pc.if_else(skip, no_value, arrow)
                if metric == areas.METRIC:
                    native_values = arrow.to_pylist()
            if metric == VOLTAGE and per_unit(stored[-1]):
                # A busbar cut off from the grid is reported as 0 or as no number: both mean de-energised, no value.
                arrow = pc.if_else(pc.less(arrow, ENERGISED_MIN_PU), no_value, arrow)
            writer.add(series_id, timestamps, arrow)
            per_time.add(metric, entry['category'], arrow, lower, upper)
            per_scenario.add(entry['id'], metric, arrow, lower, upper)
            if metric == areas.METRIC:
                per_area.add(entry['category'], entry['area'], native_values, entry.get('ends'))
            if arrow.null_count:
                gaps.append((column, metric, pc.indices_nonzero(pc.is_null(arrow))))
        # Only PowerFactory's flag says that a step did not converge; its values are one state of the step, not missing
        # cells. A step without values that PowerFactory does not flag is a step with missing values; a busbar without
        # voltage is a result of its own (de-energised) and leaves the run complete.
        not_converged = [t for t, bad in zip(timestamps, flagged) if bad]
        incomplete = False
        for column, metric, rows in gaps:
            state = DE_ENERGISED if metric == VOLTAGE else INVALID_OR_MISSING
            cells = [(result_id, timestamps[row], '', column, None, None, state)
                     for row in rows.to_pylist() if not flagged[row]]
            if cells:
                incomplete = incomplete or state == INVALID_OR_MISSING
                db.executemany('INSERT INTO result_values VALUES(?,?,?,?,?,?,?)', cells)
        per_time.store(db, analysis_id, timestamps)
        per_area.store(db, analysis_id, timestamps)
        db.execute('INSERT INTO run_values VALUES(?,?,?,?,?,?)', (analysis_id, *writer.close(db, metadata_rows)))
        metadata.update(time_encoding=encoding, time_unit='epoch_seconds_utc', rows=len(timestamps), columns=len(chosen),
                        nonconverged_flag=noconv_column is not None, not_converged_times=not_converged)
        status = 'incomplete' if incomplete or not_converged else 'completed'
        db.execute('UPDATE assessment_results SET metadata=?,status=? WHERE id=?', (text_json(metadata), status, result_id))
        run_status = 'not_converged' if not_converged else status
        db.execute('UPDATE analysis_runs SET status=? WHERE id=?', (run_status, analysis_id))
        notes = []
        if not_converged:
            notes.append('{} of {} time steps did not converge (b:noconv); their values are kept as missing and are neither '
                         'shown nor evaluated.'.format(len(not_converged), len(timestamps)))
        if incomplete:
            notes.append('One or more native QDS values are invalid or missing.')
        if notes:
            db.execute('INSERT INTO run_notes VALUES(?,?,?)', (analysis_id, run_status, ' '.join(notes)))
    except BaseException:
        if writer is not None:
            writer.abort()  # the run's transaction rolls back; its file must not stay behind
        raise
    finally:
        obj.Release()
    if stats is not None:
        stats[analysis_id] = per_scenario
    return result_id, analysis_id


def _native_sweep(found, elements, notes, units):
    """A sweep of the calculation package with its native results read, in the form load_sides() takes.

    Its repetition ('retry') and the runs added for a screening ('added') are read as well. `notes` gathers what the
    package's data has no place for: rows without a clear contingency and the codes of cells without a value.
    """
    def in_scope(obj):
        return elements.get(obj) is not None

    def part(sweep):
        if sweep.get('kept') is None:
            raise engine.OutageAssessmentError('No kept native n-1 result is available for raw import.')
        read = native_rows.read_result(sweep['kept'], engine.n1_wanted_variables(), in_scope, sweep.get('recording_limits'), units)
        notes['unassigned'] += read.pop('unassigned')
        notes['codes'].update(read.pop('codes'))
        notes['objects'].append(engine.object_name(sweep['kept']))
        for name in ('screening', 'reported'):
            if sweep.get(name) and sweep[name] not in notes[name]:
                notes[name].append(sweep[name])
        return read

    if found is None:
        return None
    # Only the study times inside the outage windows count: what PowerFactory calculated between two windows is
    # left out. Study times without a result are named in the metadata instead of refusing the whole result.
    result = {'parts': [part(sweep) for sweep in engine.sweep_parts(found)]}
    if found.get('window_times') is not None:
        result.update(window_times=[int(round(t)) for t in found['window_times']], chosen_times=True)
    for name in ('retry', 'added'):
        if found.get(name):
            result[name] = _native_sweep(found[name], elements, notes, units)
    return result


class SweepSide:
    """One side of a planning case, n-1 or (n-1)', as it is stored."""

    def __init__(self, sweep, data, notes, units, filtered):
        self.sweep, self.data, self.notes, self.units = sweep, data, notes, units
        self.times = sorted(data['times'])
        self.present = {t: set((data.get('present') or {}).get(t) or ()) - filtered for t in self.times}
        self.failed = {t: set((data.get('nonconverged') or {}).get(t) or ()) & self.present[t] for t in self.times}
        self.retried = {t: sorted(set((data.get('retried') or {}).get(t) or ()) & self.present[t]) for t in self.times}

    def columns(self):
        """{(element, quantity): None} in the order PowerFactory recorded them."""
        return dict.fromkeys(name for t in self.times for name in self._cells(t).columns)

    def _cells(self, t):
        values = self.data['times'][t]
        if isinstance(values, SweepValues):
            return values
        # Two sweeps held different contingencies of one study time; the package joins them as a dict.
        rows = tuple(sorted(self.data['present'][t]))
        columns = tuple(dict.fromkeys((element, quantity) for _contingency, element, quantity in values))
        joined = SweepValues(rows, columns, [array('d', (
            UNREADABLE if (row, *column) not in values else UNRECORDED if values[row, *column] is None
            else values[row, *column] for row in rows)) for column in columns])
        self.data['times'][t] = joined
        return joined

    def take(self, t):
        """The cells of the study time `t`, which the side then no longer holds."""
        values = self._cells(t).of_contingencies(self.present[t])
        del self.data['times'][t]
        return values

    def unreadable(self, t):
        """(contingency, element, quantity, code, state) of the cells without a value whose contingency converged."""
        for key in sorted((self.data.get('absent') or {}).get(t) or ()):
            if key[0] in self.present[t] and key[0] not in self.failed[t]:
                yield (*key, *self.notes['codes'].get((t, *key), (None, 'read_error')))


def _read_sides(entry, elements):
    """{side: SweepSide} of one planning case, with the repetitions and added runs taken in as the package does it."""
    names = [side for side in ('reference', 'scenario') if entry.get(side)]
    notes = {side: {'unassigned': [], 'codes': {}, 'objects': [], 'screening': [], 'reported': []} for side in names}
    units = {}
    native = {side: _native_sweep(entry[side], elements, notes[side], units) for side in names}
    data = engine.load_sides(native.get('reference'), native.get('scenario'))
    filtered = set(entry.get('filtered_out') or ())
    return {side: SweepSide(entry[side], found, notes[side], units, filtered)
            for side, found in zip(('reference', 'scenario'), data) if side in names}


def _store_sweep(db, assessment_id, case_id, kind, side, entry, elements):
    """One n-1 result in one transaction: its rows in SQLite and its cells in a file of their own (sweeps.py)."""
    from app.core.validation import report, require_valid
    checked = report(value_files.database_of(db), assessment_id)
    import pyarrow as pa
    import pyarrow.compute as pc
    data, sweep, notes = side.data, side.sweep, side.notes
    filtered, elements_of = entry.get('filtered_out') or {}, entry.get('elements_of') or {}
    paths = {identifier(path): path for path in {*elements_of, *(key for keys in side.present.values() for key in keys)}
             if path not in filtered}
    order = sorted(paths)
    number = {paths[name]: place for place, name in enumerate(order)}
    requested = [int(round(t)) for t in sweep.get('window_times') or ()]
    left_out = sorted(set(requested) - set(side.times))
    first = engine.sweep_parts(sweep)[0]
    metadata = {
        'requested_times': requested, 'calculated_times': side.times,
        # The flow estimate calculates some study times only: the others are left out on purpose, not missing.
        'missing_times': [] if sweep.get('chosen_times') else left_out,
        'left_out_times': left_out if sweep.get('chosen_times') else [],
        'recording_limits': sweep.get('recording_limits') or first.get('recording_limits') or {},
        'filtered_out': filtered, 'calculated_with': entry.get('calculated_with') or engine.n1_filter_text(),
        'method': entry.get('method') or N1_METHOD_FULL, 'only_critical': bool(entry.get('only_critical')),
        'screening': notes['screening'], 'reported': notes['reported'],
        'retried': {str(t): [identifier(key) for key in keys] for t, keys in side.retried.items() if keys},
        'uncalculated_times': sorted(int(t) for t in data.get('uncalculated') or {} if t in side.present),
        'native_results': notes['objects'],
        'phase': None, 'phase_source': 'not exposed by the verified native result interface', 'implicit_cell_code': 3,
    }
    if kind == engine.N1_PRIME:
        metadata['cut_off'] = sorted({identifier(key) for keys in (entry.get('cut_off') or {}).values() for key in keys})
    if sweep.get('step_seconds') is not None:
        metadata['step_seconds'] = sweep['step_seconds']
    writer = None
    try:
        with db:
            result_id = _native_result(db, assessment_id, case_id, kind, first.get('kept'), 'incomplete', metadata=metadata)
            elements.flush()
            db.executemany('INSERT INTO contingencies VALUES(?,?,?,?,?)', (
                (result_id, name, data['contingencies'].get(paths[name])
                 or paths[name].rsplit('\\', 1)[-1].removesuffix('.ComOutage'), paths[name],
                 text_json(sorted(elements_of.get(paths[name]) or ()))) for name in order))
            db.executemany('INSERT INTO result_times VALUES(?,?)', ((result_id, t) for t in side.times))
            slots, columns = {}, {}
            for slot, (key, quantity) in enumerate(side.columns()):
                element = elements.known(key)
                variable = N1_VARIABLES[quantity][0]
                metric = _column(db, result_id, slot, element, variable, side.units.get((key, quantity), ''), checked)
                limit = engine.n1_limit(quantity, element['category'], element.get('nominal_kv'))
                assessed = quantity == 'voltage' or element['category'] in ('line', 'transformer')
                slots[key, quantity] = slot
                columns[slot] = (metric, limit.get('min'), limit['max']) if assessed else (metric, None, None)
            require_valid(checked)
            writer = sweeps.SweepWriter(value_files.database_of(db), result_id, columns, order, side.times)
            writer.rows([(t, [number[key] for key in sorted(side.present[t])], {number[key] for key in side.failed[t]})
                         for t in side.times])
            parts, seen, bad = {}, {}, {}
            for t in side.times:
                values = side.take(t)
                rows = pa.array([number[key] for key in values.contingencies], pa.int32())
                for name, cells in zip(values.columns, values.cells):
                    seen.setdefault(slots[name], set()).add(t)
                    if cells.count(UNRECORDED) == len(cells):
                        continue
                    found = pa.Array.from_buffers(pa.float64(), len(cells), [None, pa.py_buffer(cells)])
                    finite = pc.is_finite(found)
                    parts.setdefault(slots[name], []).append((t, rows.filter(finite), found.filter(finite)))
                for contingency, element, quantity, code, state in side.unreadable(t):
                    if (element, quantity) in slots:
                        bad.setdefault(slots[element, quantity], []).append((number[contingency], t, code, state))
            for slot in columns:
                writer.cells(slot, parts.pop(slot, ()), bad.get(slot, ()), sorted(set(side.times) - seen[slot]))
            unresolved = duplicates = 0
            for t, row, repeated, diagnostics, cells in notes['unassigned']:
                if t not in side.present or repeated and diagnostics[-1]['contingency_path'] in filtered:
                    continue
                unresolved, duplicates = unresolved + 1, duplicates + repeated
                db.execute('INSERT INTO unresolved_rows VALUES(?,?,?,?,?)', (result_id, t, row, text_json(diagnostics), text_json(
                    [dict(column_id=slots[cell['element'], cell['quantity']], code=cell['code'], value=cell['value'],
                          state=cell['state']) for cell in cells])))
            not_converged = sum(map(len, side.failed.values()))
            metadata.update(unreadable_cells=writer.unreadable, unresolved_rows=unresolved, duplicate_contingency_rows=duplicates,
                            calculated_loadflows=sum(map(len, side.present.values())), not_converged_loadflows=not_converged)
            reasons = [text.format(count) for count, text in (
                (len(metadata['missing_times']), '{} requested study time(s) missing.'),
                (len(metadata['uncalculated_times']), '{} study time(s) without a load flow result.'),
                (not_converged, '{} contingency load flow(s) did not converge.'),
                (writer.unreadable, '{} unreadable contingency cell(s).'),
                (duplicates, '{} rows share a contingency identity at the same study time.'),
                (unresolved - duplicates, '{} contingency row(s) could not be identified.')) if count]
            if unresolved:
                reasons.append('Raw cells and diagnostics retained separately.')
            reasons += ['PowerFactory reported: ' + text for text in notes['reported']]
            if sweep.get('failure'):
                reasons.append(sweep['failure'])
            writer.close(db)
            metadata['n1_pairs'] = 1     # the overload pairs of the whole period are stored
            db.execute('UPDATE assessment_results SET metadata=?,reason=?,status=? WHERE id=?', (
                text_json(metadata), ' '.join(reasons), 'incomplete' if reasons else 'completed', result_id))
    except BaseException:
        if writer is not None:
            writer.abort()  # the transaction is rolled back; the file must not stay behind
        raise
    return result_id


def _save_scenario(db, assessment_id, plan, loaded, reused, catalog):
    """Link one planning case to its REF and OUTAGE run, so that the dashboard lists it."""
    case_id = plan['id']
    scenario_id = assessment_id + '-' + case_id
    payload = {'name': plan['name'], 'outage_ids': [identifier(r['key']) for r in plan['members']]}
    stamp = datetime.now(timezone.utc).isoformat()
    db.execute('INSERT INTO calculation_jobs(id,kind,payload,status,created_at,finished_at,message) VALUES(?,?,?,?,?,?,?)',
               (scenario_id, 'gridlens', text_json(payload), 'completed', stamp, stamp, 'Native Multi-Source Intelligence Dashboard results imported.'))
    db.execute('INSERT INTO scenarios(id,name,project,study_case,outages,created_at,analysis_id) VALUES(?,?,?,?,?,?,?)',
               (scenario_id, plan['name'], catalog['project'], catalog['study_case'], text_json(payload['outage_ids']), stamp,
                assessment_id))
    provenance = catalog['provenance']
    description = str(plan.get('description') or '').strip()
    if description:
        # The text of the case in the case manager, kept in the scenario's own provenance JSON (no schema change).
        provenance = text_json({**json.loads(provenance), 'description': description})
    db.execute('INSERT INTO scenario_provenance VALUES(?,?)', (scenario_id, provenance))
    for key, kind in ((engine.REFERENCE_CASE_ID, 'REF'), (case_id, 'OUTAGE')):
        if key in loaded:
            db.execute('INSERT INTO scenario_runs VALUES(?,?,?)', (scenario_id, loaded[key][1], kind))
    if case_id in reused and case_id in loaded:
        alias_id, source_id = uuid.uuid4().hex, loaded[case_id][0]
        db.execute('INSERT INTO assessment_results SELECT ?,assessment_id,?,kind,native_name,native_path,status,reason,metadata,analysis_run_id FROM assessment_results WHERE id=?',
                   (alias_id, case_id, source_id))
        for table, fields in (
            ('result_columns', 'column_id,element_id,name,path,class_name,variable,metric,unit'),
            ('result_times', 't'),
            ('result_values', 't,contingency_id,column_id,value,code,state'),
        ):
            db.execute('INSERT INTO ' + table + ' SELECT ?,' + fields + ' FROM ' + table + ' WHERE result_id=?',
                       (alias_id, source_id))
    return scenario_id


def _check_bundle(bundle, database):
    """Every missing or mistyped part of the bundle in one report, before anything is written."""
    from app.core.validation import describe, issue, report, require_valid
    checked = report(database)
    for field, kind in (('request', dict), ('runs', list), ('n1_runs', dict)):
        value = bundle.get(field) if isinstance(bundle, dict) else None
        if not isinstance(value, kind):
            issue(checked, field, kind.__name__, describe(value), 'Vollständiges natives Ergebnis-Bundle übergeben.', code='missing_field')
    if isinstance(bundle, dict) and isinstance(bundle.get('request'), dict):
        for field, kind in (('run_id', str), ('settings_snapshot', dict), ('records', list), ('cases', list), ('background', list)):
            value = bundle['request'].get(field)
            if not isinstance(value, kind) or (field == 'run_id' and not value):
                issue(checked, 'request.' + field, kind.__name__, describe(value), 'Fehlende oder fehlerhafte Import-Metadaten ergänzen.', code='missing_field')
        for collection, fields in (('cases', ('id', 'name', 'members', 'windows', 'fingerprint', 'states')),
                                   ('records', ('key', 'name', 'window'))):
            entries = bundle['request'].get(collection)
            for i, entry in enumerate(entries if isinstance(entries, list) else []):
                for field in fields:
                    if not isinstance(entry, dict) or field not in entry:
                        issue(checked, f'request.{collection}.{i}.{field}', 'Pflichtfeld des nativen Importvertrags', 'missing',
                              'Die vollständigen Fall- und Ausfalldefinitionen exportieren.', code='missing_field')
                if isinstance(entry, dict):
                    for field in ('id', 'key', 'name'):
                        if field in fields and field in entry and (not isinstance(entry[field], str) or not entry[field]):
                            issue(checked, f'request.{collection}.{i}.{field}', 'Nichtleerer Text', describe(entry[field]),
                                  'Kennungen und Namen als nichtleeren Text übergeben.', code='invalid_type')
        for i, run in enumerate(bundle.get('runs', []) if isinstance(bundle.get('runs'), list) else []):
            if not isinstance(run, dict) or not isinstance(run.get('id'), str) or not run['id']:
                issue(checked, f'runs.{i}.id', 'Kennung des Simulationslaufs als Text', describe(run),
                      'Die Kennung jedes Simulationslaufs ergänzen.', code='missing_field')
    for field in ('app', 'logger', 'study_case', 'qds'):
        if not isinstance(bundle, dict) or field not in bundle:
            issue(checked, field, 'Nativer Importkontext', 'missing', 'Den Import über den vorhandenen PowerFactory-Fallmanager starten.', code='missing_field')
    require_valid(checked)


OUTAGE_LINES = 20


def _log_outage_findings(store, assessment_id, logger):
    """Planned outages that did not act as planned, in the PowerFactory output window: the dashboard's own check
    (quality.outage_findings), so both say the same. A problem here never fails the stored import."""
    try:
        findings = across.quality_timeline(store, assessment_id)['outage_findings']
    except Exception as exc:
        logger.write('DASHBOARD', 'The planned outages could not be checked: ' + str(exc)[:300], 6, 'WARNING')
        return
    for found in findings[:OUTAGE_LINES]:
        what = ('stays in effect for {:g} h after its window'.format(found['hours']) if found['finding'] == 'persists'
                else 'has no effect: its equipment stays in service and no figure differs from REF')
        logger.write('DASHBOARD', "Case {}: outage '{}' {}.".format(found['name'], found['outage'], what), 6, 'WARNING')
    if len(findings) > OUTAGE_LINES:
        logger.write('DASHBOARD', '{} more outage findings are listed in the dashboard under data quality.'.format(
            len(findings) - OUTAGE_LINES), 6, 'WARNING')


def import_results(bundle, database, on_saved=None):
    _check_bundle(bundle, database)
    with imports.serialized(database):
        return _import_results(bundle, database, on_saved)


def _import_results(bundle, database, on_saved=None):
    """Store one restored native assessment, with no classification or report tables.

    The assessment and its cases come first, then every QDS run (REF first) and every n-1 sweep in a
    transaction of its own; a planning case is listed in the dashboard as soon as its run is stored.
    `on_saved(done, total, detail, scenarios)` is called after every commit. A failure keeps what is
    stored, marks the cases that were not stored and leaves the native results for a new import.
    """
    request, app, logger = bundle['request'], bundle['app'], bundle['logger']
    project = app.GetActiveProject()
    catalog = {
        'project': engine.object_name(project), 'project_path': engine.object_key(project),
        'study_case': engine.object_name(bundle['study_case']), 'study_case_path': engine.object_key(bundle['study_case']),
        'period': list(engine.qds_period(bundle['qds'])) if bundle.get('n0', True) and bundle['qds'] is not None else list(_run_period(bundle)), 'outages': [],
        'data_source': 'PowerFactory / Multi-Source Intelligence Dashboard', 'engine_version': engine.PUBLISHER_VERSION,
        'settings_snapshot': request['settings_snapshot'], 'native_run_id': request['run_id'],
    }
    # The description of the study case (IntCase.desc), only when it has one: absent keys read as "no description".
    study_description = engine.object_description(bundle['study_case']).strip()
    if study_description:
        catalog['study_case_description'] = study_description
    run_period = _run_period(bundle)
    catalog['run_period'] = list(run_period)
    for record in request['records']:
        start, end = record['window']
        catalog['outages'].append({
            'id': identifier(record['key']), 'name': record['name'], 'path': record['key'],
            'equipment_name': record.get('equipment_name') or '', 'equipment_paths': list(record.get('component_keys') or ()),
            'start': start, 'end': end, 'in_period': engine.window_overlaps_period(record['window'], tuple(catalog['period'])),
            'ignored': bool(record.get('originally_ignored')), 'priority': record.get('priority', 0),
        })
    assessment_id = uuid.uuid4().hex
    catalog['assessment_id'] = assessment_id
    catalog['provenance'] = text_json(catalog)
    plans = {plan['id']: plan for plan in request['cases']}
    runs = bundle['runs']
    reused = {run['id']: run['reuse_of'] for run in runs if run.get('reuse_of')}
    results = []
    for case_id, entry in bundle['n1_runs'].items():
        if entry.get('status') != 'CALCULATED':
            results.append((case_id, None, None))
            continue
        results.extend((case_id, side, kind) for side, kind in (('reference', engine.N1_REFERENCE), ('scenario', engine.N1_PRIME))
                      if entry.get(side))
    total = len(runs) + len(results)
    progress = {'done': 0, 'scenarios': 0}

    def saved(detail):
        progress['done'] += 1
        if on_saved is not None:
            on_saved(progress['done'], total, detail, progress['scenarios'])

    store = ScenarioStore(str(database), migrate=True)
    db = store.db
    imports.recover(db, database)
    # An import writes anyway: an older database gets the indexes of this version now.
    with db:
        raw_store.create_indexes(db)
    elements = Elements(catalog['project_path'], db, assessment_id)
    loaded, stats = {}, {}
    windows_by_run = {engine.REFERENCE_CASE_ID: []}
    sources, remaining = {}, {}
    for plan in plans.values():
        windows = prepared.scenario_windows(catalog['outages'], [identifier(r['key']) for r in plan['members']])
        windows_by_run[engine.REFERENCE_CASE_ID].append(windows)
        source = plan['id']
        while source in reused:
            source = reused[source]
        sources[plan['id']] = source
        remaining[source] = remaining.get(source, 0) + 1
        if source != engine.REFERENCE_CASE_ID:
            windows_by_run.setdefault(source, []).append(windows)
    engine.open_column_buffer(app)
    try:
        logger.write('DASHBOARD', 'Storing the results in ' + str(database) + ' ...', 6)
        with db:
            kinds = (['QDS'] if any(not run.get('failed') for run in runs) else []) + sorted(
                {kind for _case, _side, kind in results if kind})
            db.execute(
                'INSERT INTO assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,'
                'configuration,mode,status,source_system,calculation_types,project_path,study_case_path,created_by,'
                'period_start,period_end,result_schema_version) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
                    assessment_id, request['run_id'], catalog['project'], catalog['study_case'], engine.PUBLISHER_VERSION,
                    datetime.now(timezone.utc).isoformat(), text_json(request['settings_snapshot']),
                    text_json(dict(request.get('config') or {}, analysis_name=request.get('study_name') or (request.get('config') or {}).get('analysis_name', '').strip()
                                   or '{} - {}'.format(catalog['project'], request['run_id']))), 'kept' if request.get('evaluate_stamp') else 'calculated',
                    'importing', 'PowerFactory', text_json(kinds), catalog['project_path'], catalog['study_case_path'],
                    engine._generated_by(), *(None if t is None else int(t) for t in run_period), RESULT_SCHEMA_VERSION))
            db.execute('INSERT INTO study_catalog VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at',
                       (catalog['provenance'], datetime.now(timezone.utc).isoformat()))
            for plan in plans.values():
                definition = {
                    'windows': plan['windows'], 'fingerprint': plan['fingerprint'],
                    'outage_ids': [identifier(record['key']) for record in plan['members']],
                    'background_ids': [identifier(record['key']) for record in request['background']],
                    'states': [(lo, hi, sorted(keys)) for lo, hi, keys in plan['states']],
                }
                db.execute('INSERT INTO evaluations VALUES(?,?,?)',
                           (assessment_id, plan['id'], text_json({'status': 'not_evaluated', 'reason': plan['reason']})))
                db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?)',
                           (assessment_id, plan['id'], plan['name'], plan['status'], plan['reason'], text_json(definition)))
        for run in runs:
            with db:
                if run.get('reuse_of'):
                    if run['reuse_of'] not in loaded:
                        raise engine.OutageAssessmentError('The reused QDS source could not be imported.')
                    loaded[run['id']] = loaded[run['reuse_of']]
                elif run.get('failed') or run.get('snapshot') is None:
                    _native_result(db, assessment_id, run['id'], 'QDS', None, 'failed', str(run.get('failed') or 'No result'))
                    db.execute('UPDATE cases SET status=?,reason=? WHERE assessment_id=? AND case_id=?',
                               ('FAILED', str(run.get('failed') or 'No result'), assessment_id, run['id']))
                else:
                    logger.detail('Reading QDS ' + run['id'] + ': ' + engine.object_key(run['snapshot']))
                    loaded[run['id']] = _read_qds(db, assessment_id, run, bundle, catalog, elements, database, stats, windows_by_run.get(run['id'], []))
                if run['id'] in plans and run['id'] in loaded:
                    scenario_id = _save_scenario(db, assessment_id, plans[run['id']], loaded, reused, catalog)
                    # The dashboard's summary of the scenario, committed with it: the first view needs no
                    # reduction of the stored values (about 1 s per scenario on a year of hourly values).
                    across.prepare_cells(store, scenario_id, stats=stats)
                    source = sources[run['id']]
                    remaining[source] -= 1
                    if source != engine.REFERENCE_CASE_ID and not remaining[source]:
                        stats.pop(loaded[run['id']][1], None)
                    progress['scenarios'] += 1
            saved('QDS ' + run['id'])
        stored = [json.loads(text) for (text,) in db.execute(
            "SELECT metadata FROM assessment_results WHERE assessment_id=? AND kind='QDS' AND status!='failed'",
            (assessment_id,))]
        unflagged = sum(1 for entry in stored if entry.get('nonconverged_flag') is False)
        if unflagged:
            logger.write('DASHBOARD', 'PowerFactory recorded no b:noconv in {} of {} QDS results: whether those time '
                         'steps converged is unknown.'.format(unflagged, len(stored)), 6, 'WARNING')
        if not bundle.get('n0', True):
            for plan in plans.values():
                if plan['id'] not in bundle['n1_runs']:
                    continue
                with db:
                    _save_scenario(db, assessment_id, plan, loaded, reused, catalog)
                    progress['scenarios'] += 1
        sides, source = {}, None
        for case_id, side, kind in results:
            entry = bundle['n1_runs'][case_id]
            if side is None:
                with db:
                    # The DC time series only estimates; its figures are kept beside the statement that nothing was calculated.
                    estimate = {'dc_series': assessment_json(entry['dc_series'])} if entry.get('dc_series') else None
                    kind = entry.get('kind') or engine.N1_REFERENCE
                    _native_result(db, assessment_id, case_id, kind, None, 'not_calculated',
                                   entry.get('reason') or 'No native result', estimate)
            else:
                logger.detail('Reading ' + kind + ' of case ' + case_id)
                # Both sides are read together and given up when stored: a second case of the same entry reads them again.
                if source is not entry or side not in sides:
                    sides = {}
                    sides, source = _read_sides(entry, elements), entry
                _store_sweep(db, assessment_id, case_id, kind, sides.pop(side), entry, elements)
            saved(kind + ' ' + case_id)
        sides = {}
        with db:
            db.execute("UPDATE assessments SET status='complete' WHERE id=?", (assessment_id,))
        # Identity across analyses is additional: a problem here never turns a stored result into a failed import.
        try:
            with db:
                matched = assets.assign(db, assessment_id)
            logger.write('DASHBOARD', 'Equipment identity: ' + (', '.join(
                '{} by {}'.format(count, match) for match, count in sorted(matched.items())) or 'no equipment'), 6)
        except Exception as exc:
            logger.write('DASHBOARD', 'Equipment identity not assigned: ' + str(exc)[:300], 6, 'WARNING')
        # The same for the network variations: without them the map shows the same equipment at every time.
        try:
            stages, changes = variation_states.read(app)
            with db:
                count = variations.save(db, assessment_id, stages, changes,
                                        lambda key: identifier(catalog['project_path'] + '|' + key))
            if stages:
                logger.write('DASHBOARD', 'Network variations: {} stage(s), {} piece(s) of equipment come, go or are switched '
                             'off.'.format(len(stages), count), 6)
        except Exception as exc:
            logger.write('DASHBOARD', 'Network variations not stored: ' + str(exc)[:300], 6, 'WARNING')
        # Only speeds up reading: a problem here never turns a stored result into a failed import.
        try:
            with db:
                update_statistics(db)
        except Exception as exc:
            logger.write('DASHBOARD', 'Database statistics not updated: ' + str(exc)[:300], 6, 'WARNING')
        _log_outage_findings(store, assessment_id, logger)
        logger.write('DASHBOARD', 'Native results imported without report evaluation: ' + assessment_id, 6)
        return {'assessment_id': assessment_id, 'native_run_id': request['run_id'], 'database': str(database),
                'cases': len(plans), 'qds_results': len(loaded)}
    except BaseException as exc:
        from app.core.validation import DataValidationError, report_json
        diagnostic = report_json(exc.report) if isinstance(exc, DataValidationError) else 'Import stopped: ' + str(exc)[:500]
        # What is committed stays visible; the cases without a stored run say why they are missing.
        try:
            with db:
                db.executemany('UPDATE cases SET status=?,reason=? WHERE assessment_id=? AND case_id=?',
                               (('IMPORT FAILED', diagnostic, assessment_id, case_id)
                                for case_id in plans if case_id not in loaded))
                db.execute("UPDATE assessments SET status='failed' WHERE id=?", (assessment_id,))
            imports.recover(db, database)
        except Exception as marking:
            logger.write('DASHBOARD', 'The failed import could not be marked as failed in the database: '
                         + str(marking)[:300], 6, 'WARNING')
        raise
    finally:
        engine.close_column_buffer()
        store.close()


def run_assessment(app, database, on_saved=None):
    ownership = ExitStack()

    def consume(bundle):
        _check_bundle(bundle, database)
        ownership.enter_context(imports.serialized(database))
        return _import_results(bundle, database, on_saved)

    try:
        # Next to the database: what PowerFactory has changed and not put back, should it die during the run.
        with restore_journal.journalled(app, str(database) + '.restore.jsonl'):
            return engine.execute_outage_assessment(app, consume)
    finally:
        try:
            engine.reset_settings()
        finally:
            ownership.close()


def assessment_json(value):
    """Encode source statistics, including tuple-keyed counters, without losing key structure."""
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            return {'entries': [{'key': assessment_json(key), 'value': assessment_json(item)}
                                for key, item in value.items()]}
        return {key: assessment_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [assessment_json(item) for item in (sorted(value) if isinstance(value, set) else value)]
    return value


