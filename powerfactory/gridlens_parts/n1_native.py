# ---------------------------------------------------------------------------
# n-1 and (n-1)' with the native contingency analysis
#
# ComSimoutage.Execute() runs the time sweep. With calcPeriod=4, startTime,
# endTime and stepSize/stepUnit define its time grid; studyTime is ignored.
# p_rescnt holds one ElmRes per study time (cnttime) with one row per
# contingency (GetObjectValue -> ComOutage) and one column per element and
# variable; GetValue code 3 means "not written, inside the recording limits".
# isPlannedOutages applies every planned outage that is not Ignored and whose
# window contains the study time, per study time; a contingency whose
# equipment such an outage already switches off has no row (NOT_APPLICABLE).
# ComOutage.outserv ("Not analysed") removes a contingency.
# ---------------------------------------------------------------------------
N1_COMMAND_CLASS = 'ComSimoutage'
# ComOutage.GetObject(line) is read for at most this many lines per contingency.
MAX_CONTINGENCY_ELEMENTS = 200
N1_PLANNED_OPTION = 'isPlannedOutages'
N1_TIMES_ATTRIBUTE, N1_IGNORE_ATTRIBUTE = 'studyTime', 'bIgnoreTime'
# The time sweep as a period: with calcPeriod 4 PowerFactory 2026 calculates from startTime to endTime (exclusive)
# in steps of stepSize/stepUnit and ignores studyTime. GridLens writes that period.
N1_PERIOD_ATTRIBUTE, N1_PERIOD_MODE = 'calcPeriod', 4
N1_RESULT_ATTRIBUTE = 'p_rescnt'
N1_VARIABLES = {'loading': ('c:loading',), 'voltage': ('m:u',)}
# Recording limits of the ComSimoutage: below loadmax, and inside vlmin..vlmax, nothing is written (code 3).
N1_RECORDING_LIMITS = {'loading': ('loadmax',), 'voltage': ('vlmin', 'vlmax')}
CODE_NOT_RECORDED = 3
STATE_NOT_RECORDED = 'not_recorded'
# ComStatsim stepUnit: 0 seconds, 1 minutes, 2 hours, 3 days.
STEP_UNIT_SECONDS = {0: 1.0, 1: 60.0, 2: 3600.0, 3: 86400.0}
# Severity of the n-1 statuses for the worst status of an element; the codes stay those of the classification.
N1_SEVERITY = ('NEW', 'WORSENED', 'FAILED', 'NOT_EVALUATED', 'NOT_COMPARABLE', 'PRE_EXISTING', 'IMPROVED',
               'RESOLVED', 'NOT_APPLICABLE', 'OK')


def qds_step(qds):
    """The ComStatsim time step in seconds, or None when it is not readable."""
    size = finite_number(safe_attr(qds, 'stepSize'))
    unit = finite_number(safe_attr(qds, 'stepUnit'))
    if size is None or unit is None or int(unit) not in STEP_UNIT_SECONDS:
        return None
    step = size * STEP_UNIT_SECONDS[int(unit)]
    return step if step > 0 else None


def qds_grid(qds):
    """(start, end, step) of the ComStatsim time grid in epoch seconds, or None when it is not readable."""
    start, end = qds_period(qds)
    step = qds_step(qds)
    return (start, end, step) if start is not None and step is not None else None


def outage_span(windows, step):
    """[the first start, one step after the last end) of `windows` on a grid of `step` seconds.

    The grid starts at local midnight of the first start. No step before the first start: no outage acts there,
    and it may fall into another network state (an expansion stage that starts with the first outage left a
    loading without a value). The step after the last end catches an effect that lasts beyond a window. None
    when there is no window, a window is not readable or the step is not known: the period then stays as set.
    """
    windows = list(windows)
    if not windows or not step or step <= 0 or any(None in window for window in windows):
        return None
    first, last = min(window[0] for window in windows), max(window[1] for window in windows)
    origin = datetime.fromtimestamp(first).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    start = origin + math.floor((first - origin) / step + 1e-9) * step
    end = origin + (math.ceil((last - origin) / step - 1e-9) + 1) * step
    return start, end


def n1_only_grid(plans, minutes=None):
    """(start, end, step) of the n-1 study times of a run without the QDS (n-1 only); None without a known window.

    The step is the setting 'n1_step' (minutes); the grid spans the windows of the planned outages of `plans`
    from local midnight of the first start to one step after the last end (outage_span). Nothing of the
    ComStatsim is read: the quasi-dynamic simulation and the n-1 time sweep are separate calculations.
    """
    step = (setting_value('n1_step') if minutes is None else minutes) * 60.0
    windows = [window for plan in plans for window in plan['windows'].values() if None not in window]
    span = outage_span(windows, step)
    return (span[0], span[1], step) if span is not None else None


def n1_steps_label():
    """What the n-1 study times are sampled on in this run: 'QDS steps', or 'n-1 time steps' without the QDS."""
    return RUN_CONTEXT.get('n1_steps') or 'QDS steps'


def n1_study_times(windows, grid):
    """The QDS steps that lie in at least one window [begin, end), inside the QDS period; sorted.

    A window that is not known (None) covers the whole QDS period, as for n-0.
    """
    start, end, step = grid
    times = set()
    for begin, finish in windows:
        begin = start if begin is None else max(begin, start)
        finish = end + step if finish is None else finish
        index = max(0, math.ceil((begin - start) / step - 1e-9))
        moment = start + index * step
        while moment < finish and moment <= end + 1e-6:
            times.add(moment)
            index += 1
            moment = start + index * step
    return sorted(times)


def _recording_limits(command):
    """The recording limits of the contingency analysis, None where not readable."""
    found = {}
    for quantity, attributes in N1_RECORDING_LIMITS.items():
        values = [finite_number(safe_attr(command, attribute)) for attribute in attributes]
        found[quantity] = None if any(value is None for value in values) else tuple(values)
    return found


def read_n1_results(source, in_scope=element_in_scope, recording_limits=None):
    """{study time: {(contingency key, element key, quantity): value or None}} plus the element and contingency names.

    None marks code 3, a value inside the recording limits. Only the
    variables of N1_VARIABLES of elements in scope are read. Cells that are
    neither written nor marked code 3 go into `absent` by study time; they
    remain distinguishable from unrecorded values (no artificial zero).
    """
    found = {
        'times': {},
        'elements': {},
        'contingencies': {},
        'categories': {},
        'nominal_kv': {},
        'grids': {},
        'present': {},
        'absent': {},
    }
    from_command = class_name(source) == N1_COMMAND_CLASS
    result = safe_attr(source, N1_RESULT_ATTRIBUTE) if from_command else source
    subs = [item for item in (_contents(result, '*.ElmRes') if result is not None else []) if class_name(item) == 'ElmRes']
    wanted = {variable: quantity for quantity, variables in N1_VARIABLES.items() for variable in variables}
    for sub in subs:
        moment = finite_number(safe_attr(sub, 'cnttime'))
        if moment is None or moment in found['times']:
            raise OutageAssessmentError('The n-1 result contains an invalid or duplicate study time.')
        present, values, absent = _read_n1_sub(sub, wanted, in_scope, found, keep_unrecorded=True)
        found['times'][moment] = values
        found['present'][moment] = present
        found['absent'][moment] = absent
    found['recording_limits'] = _recording_limits(source) if from_command else (recording_limits or {})
    return found


_ABSENT = object()


def _read_n1_sub(sub, wanted, in_scope, meta, keep_unrecorded=False):
    """One sub-result (one study time): (contingencies with a row, values, unreadable cells).

    `values` maps (contingency, element, quantity) to the value; with
    `keep_unrecorded` a value inside the recording limits (code 3) is kept as
    None, otherwise it is left out and stands for itself (the streaming path
    counts such cells without storing them). Cells that could not be read at
    all are returned as unreadable keys, never as values. Element and
    contingency names, categories, nominal voltages and grids go into `meta`
    the first time an object is seen.
    """
    values, present, absent = {}, set(), set()
    try:
        sub.Load()
        columns = []
        for column in range(int(sub.GetNumberOfColumns())):
            obj = sub.GetObject(column)
            quantity = wanted.get(str(sub.GetVariable(column)))
            if obj is None or quantity is None or not in_scope(obj):
                continue
            key = object_key(obj)
            if key not in meta['elements']:
                meta['elements'][key] = object_name(obj)
                meta['categories'][key] = 'voltage' if quantity == 'voltage' else (
                    CLASS_CATEGORIES.get(class_name(obj)) or ('line',))[0]
                meta.setdefault('grids', {})[key] = element_grid_name(obj)
                if quantity == 'voltage':
                    meta['nominal_kv'][key] = finite_number(safe_attr(obj, 'uknom'))
            columns.append((column, key, quantity))
        rows = int(sub.GetNumberOfRows())
        contingencies = []
        for row in range(rows):
            outage, diagnostic = contingency_row_object(sub, row)
            contingency = object_key(outage) if outage is not None else None
            if contingency is None or contingency in present:
                raise OutageAssessmentError('The n-1 result {} contains an unreadable or duplicate contingency row {}: {}.'.format(
                    object_key(sub), row, json.dumps(diagnostic, ensure_ascii=False)))
            meta['contingencies'].setdefault(contingency, object_name(outage))
            present.add(contingency)
            contingencies.append(contingency)
        for column, key, quantity in columns:
            for row, value in enumerate(_n1_column(sub, column, rows, quantity)):
                contingency = contingencies[row]
                if contingency is None:
                    continue
                if value is _ABSENT:
                    absent.add((contingency, key, quantity))
                elif value is not None or keep_unrecorded:
                    values[(contingency, key, quantity)] = value
    finally:
        _cleanup(sub, 'Release', 'Releasing a contingency sub-result')
    return present, values, absent


class SweepReader:
    """A kept n-1 result (or a contingency analysis) read one study time at a time.

    `times` are the study times of its sub-results; `read(moment)` returns
    (contingencies with a row, explicit values, unreadable cells) of that study
    time only, so a whole sweep is never held in memory. `meta` collects the
    names, categories, nominal voltages and grids of every object read.
    """

    def __init__(self, source, in_scope=element_in_scope, recording_limits=None):
        result = safe_attr(source, N1_RESULT_ATTRIBUTE) if class_name(source) == N1_COMMAND_CLASS else source
        self._subs = {}
        for item in _contents(result, '*.ElmRes') if result is not None else []:
            moment = finite_number(safe_attr(item, 'cnttime'))
            if class_name(item) != 'ElmRes':
                continue
            if moment is None or moment in self._subs:
                raise OutageAssessmentError('The n-1 result contains an invalid or duplicate study time.')
            self._subs[moment] = item
        self.times = sorted(self._subs)
        self.meta = {'elements': {}, 'contingencies': {}, 'categories': {}, 'nominal_kv': {}, 'grids': {}}
        self.recording_limits = recording_limits or {}
        self._in_scope = in_scope
        self._wanted = {variable: quantity for quantity, variables in N1_VARIABLES.items() for variable in variables}

    def read(self, moment):
        return _read_n1_sub(self._subs[moment], self._wanted, self._in_scope, self.meta)


class LoadedSweep:
    """n-1 data already read by read_n1_results/load_n1, offered like a SweepReader (times, read, meta).

    Code 3 cells (None, inside the recording limits) are left out, as the
    streaming reader leaves them out; only the study times of the data exist.
    """

    def __init__(self, data):
        self._data = data
        self.times = sorted(data['times'])
        self.meta = {name: data.get(name) or {} for name in ('elements', 'contingencies', 'categories', 'nominal_kv', 'grids')}
        self.recording_limits = data.get('recording_limits') or {}

    def read(self, moment):
        values = self._data['times'].get(moment) or {}
        present = self._data.get('present', {}).get(moment)
        if present is None:
            present = {key[0] for key in values}
        absent = set(self._data.get('absent', {}).get(moment) or ())
        return set(present), {key: value for key, value in values.items() if value is not None}, absent


def _n1_column(sub, column, rows, quantity='loading'):
    """One column of an n-1 sub-result: a value, None for code 3 (inside the recording limits) or _ABSENT.

    The whole column comes in one GetColumnValues call when it holds a value
    in every row; otherwise each cell is read to tell code 3 from a missing
    value. A zero in a bulk column can be a measured zero or an unrecorded
    sparse cell; read that column cell by cell to preserve its native codes.
    """
    vector = COLUMN_BUFFER
    if vector is not None:
        try:
            code = finite_number(sub.GetColumnValues(vector, column))
            bulk = safe_attr(vector, 'V')
        except Exception:
            code, bulk = None, None
        if code == 0.0 and _is_sequence(bulk) and len(bulk) == rows:
            numbers = [finite_number(value) for value in bulk]
            if all(number is not None and number > 0.0 for number in numbers):
                RUN_STATS.count('columns_bulk')
                return numbers
    RUN_STATS.count('values_cellwise', rows)
    found = []
    for row in range(rows):
        code, value = _status_pair(sub.GetValue(row, column))
        found.append(finite_number(value) if code == 0 and finite_number(value) is not None
                     else None if code == CODE_NOT_RECORDED else _ABSENT)
    return found


def _contents(obj, pattern):
    try:
        return list(obj.GetContents(pattern) or [])
    except Exception:
        return []


def _status_pair(returned):
    """(code, value) of a PowerFactory [error, value] return, else (None, None)."""
    if isinstance(returned, (list, tuple)) and len(returned) >= 2:
        code = finite_number(returned[0])
        return (None if code is None else int(code)), returned[1]
    return None, None


def contingency_row_object(result, row):
    """Resolve the row-axis object, not a monitored equipment column or a guessed row number.

    ElmRes.GetObjectValue(row, col) and GetValue(row, col) select the axis with -1. GetObj(index)
    resolves the exact signed index written in that axis (Python Function Reference, ElmRes).
    Some bindings expose only the one-argument default-column form.
    """
    diagnostics = []

    def read(method):
        try:
            function = getattr(result, method)
            try:
                raw = function(row, -1)
            except TypeError:
                raw = function(row)
        except Exception as exc:
            diagnostics.append({'method': method, 'error': str(exc)[:240]})
            return None
        if isinstance(raw, (list, tuple)):
            code, value = _status_pair(raw)
            if code == 2:
                # Binding does not expose -1 as an explicit column: use its documented axis default.
                try:
                    raw = function(row)
                except Exception as exc:
                    diagnostics.append({'method': method, 'error': str(exc)[:240]})
                    return None
                code, value = _status_pair(raw) if isinstance(raw, (list, tuple)) else (0, raw)
        else:
            code, value = 0, raw
        diagnostics.append({'method': method, 'code': code, 'type': type(value).__name__})
        return value if code == 0 else None

    def object_at(value):
        if class_name(value) == 'ComOutage':
            if object_key(value).strip() not in ('', 'unknown', 'None'):
                return value
            diagnostics.append({'reason': 'Contingency object has no readable native identity'})
            return None
        index = finite_number(value)
        if index is None or index != int(index):
            if value is not None:
                diagnostics.append({'class': class_name(value), 'type': type(value).__name__})
            return None
        try:
            found = result.GetObj(int(index))
            if isinstance(found, (list, tuple)):
                code, found = _status_pair(found)
                if code != 0:
                    return None
            diagnostics.append({'method': 'GetObj', 'index': int(index), 'class': class_name(found)})
            if class_name(found) == 'ComOutage' and object_key(found).strip() not in ('', 'unknown', 'None'):
                return found
            return None
        except Exception as exc:
            diagnostics.append({'method': 'GetObj', 'index': int(index), 'error': str(exc)[:240]})
            return None

    for method in ('GetObjectValue', 'GetValue'):
        found = object_at(read(method))
        if found is not None:
            return found, diagnostics
    return None, diagnostics


def n1_limit(quantity, category, nominal_kv=None):
    """The limit definition of an element for the n-1 comparison."""
    if quantity == 'loading':
        return comparison_limit('loading', category)
    lower, upper = voltage_band(nominal_kv)
    return comparison_limit('voltage', minimum=lower, maximum=upper)


def _proves_within(quantity, bound, limit, parameters):
    """Whether a value inside the recording limits is certainly no violation of `limit`."""
    if bound is None or not isinstance(limit, dict):
        return False
    margin = parameters[quantity]['limit'] + parameters['numeric']
    if quantity == 'loading':
        return bound[0] <= limit['max'] + margin
    return bound[0] >= limit['min'] - margin and bound[1] <= limit['max'] + margin


def _recording_sides(recording):
    """Recording limits of REF and scenario; accept the shared-limit form as well."""
    recording = recording or {}
    if 'reference' in recording or 'scenario' in recording:
        return recording.get('reference') or {}, recording.get('scenario') or {}
    return recording, recording


def classify_n1(reference, scenario, parameters=None, recording=None):
    """classify_comparison() for n-1 results, where a side may hold no value because it lay inside the recording limits.

    A side with state STATE_NOT_RECORDED is no violation when the recording
    limit proves it (recording limit not above the assessment limit); then
    NEW, RESOLVED or OK follow without a delta. When the recording limit does
    not prove it, the result is NOT_EVALUATED: the value is unknown.
    """
    parameters = parameters or classification_parameters()
    reference, scenario = dict(reference or {}), dict(scenario or {})
    unrecorded = [side for side in (reference, scenario) if side.get('state') == STATE_NOT_RECORDED]
    if not unrecorded:
        return classify_comparison(reference, scenario, parameters)
    quantity, limit = scenario.get('quantity'), scenario.get('limit')
    base = {'classification_version': CLASSIFICATION_VERSION, 'indicators': [], 'delta': None,
            'identity': {field: scenario.get(field) for field in COMPARISON_IDENTITY}, 'limit': limit,
            'reference_violation': None, 'scenario_violation': None}
    probe = [dict(side, state=STATE_OK, value=0.0 if quantity == 'loading' else 1.0) if side.get('state') == STATE_NOT_RECORDED
             else side for side in (reference, scenario)]
    checked = classify_comparison(probe[0], probe[1], parameters)
    if checked['status'] in ('FAILED', 'NOT_APPLICABLE', 'NOT_COMPARABLE'):
        return checked
    limits = _recording_sides(recording)
    if any(side.get('state') == STATE_NOT_RECORDED and
           not _proves_within(quantity, bounds.get(quantity), limit, parameters)
           for side, bounds in zip((reference, scenario), limits)):
        return dict(base, status='NOT_EVALUATED', code=CLASSIFICATION_CODES['NOT_EVALUATED'],
                    reasons=['inside the recording limits of the contingency analysis, which do not prove the value '
                             'within the assessment limit'])
    sizes = []
    for side in (reference, scenario):
        if side.get('state') == STATE_NOT_RECORDED:
            sizes.append(0.0)
        else:
            size = violation_size(quantity, side.get('value'), side.get('limit'))
            if size is None:
                return dict(base, status='NOT_EVALUATED', code=CLASSIFICATION_CODES['NOT_EVALUATED'],
                            reasons=['no valid value ({!r})'.format(side.get('value'))])
            sizes.append(size)
    threshold = parameters[quantity]['limit'] + parameters['numeric']
    in_reference, in_scenario = sizes[0] > threshold, sizes[1] > threshold
    status = 'NEW' if in_scenario and not in_reference else 'RESOLVED' if in_reference and not in_scenario else (
        'PRE_EXISTING' if in_scenario else 'OK')
    return dict(base, status=status, code=CLASSIFICATION_CODES[status], reference_violation=sizes[0],
                scenario_violation=sizes[1], reasons=['a value inside the recording limits has no exact delta'])


def _n1_side(values, moment, contingency, element, quantity, limit, applicable=True, unreadable=()):
    identity = {
        'time': moment,
        'contingency': contingency,
        'element': element,
        'quantity': quantity,
        'phase': 'post-fault',
    }
    if not applicable:
        return dict(identity, state=STATE_NOT_APPLICABLE, limit=limit,
                    reason='the planned outages of the case already switch off its equipment')
    key = (contingency, element, quantity)
    if key in unreadable:
        return dict(identity, state=STATE_MISSING, limit=limit, reason='result cell not readable')
    if key not in values:
        return dict(identity, state=STATE_FAILED, limit=limit, reason='no result row for this contingency')
    if values[key] is None:
        return dict(identity, state=STATE_NOT_RECORDED, limit=limit)
    return dict(identity, state=STATE_OK, value=values[key], limit=limit)


# Why an (n-1)' cell has no value while its n-1 cell has one.
CUT_OFF_REASON = "a value in n-1 but none in (n-1)': switched off or cut off by the case's planned outages"


def compare_n1(reference, scenario, switched_off=(), contingency_elements=None, parameters=None):
    """Classify (n-1)' against n-1 for every study time, contingency, element and quantity of the reference.

    `contingency_elements` maps a contingency key to the keys of its
    equipment; a contingency missing in the scenario whose equipment lies in
    `switched_off` (the components of the case's planned outages) is
    NOT_APPLICABLE, any other missing one FAILED. Elements the case switches
    off are left out. Returns the per-element worst result and counts.
    """
    parameters = parameters or classification_parameters()
    switched_off = set(switched_off)
    contingency_elements = contingency_elements or {}
    elements = {}
    counts = {}
    not_applicable = set()
    not_in_operation = 0
    for moment, ref_values in sorted(reference['times'].items()):
        case_values = scenario['times'].get(moment)
        ref_absent = reference.get('absent', {}).get(moment) or set()
        case_absent = scenario.get('absent', {}).get(moment) or set()
        present = scenario.get('present', {}).get(moment)
        if present is None:
            present = {key[0] for key in (case_values or {})}
        for (contingency, element, quantity) in sorted(set(ref_values) | set(ref_absent)):
            if element in switched_off:
                continue
            if (contingency, element, quantity) in ref_absent and offline_at(element, moment):
                # Not in operation at this time in the base network (expansion or switching stage): no finding.
                not_in_operation += 1
                continue
            category = reference['categories'].get(element, 'line')
            limit = n1_limit(quantity, category, reference['nominal_kv'].get(element))
            ref_side = _n1_side(ref_values, moment, contingency, element, quantity, limit, unreadable=ref_absent)
            if case_values is None:
                case_side = dict(ref_side, state=STATE_FAILED, reason='the study time was not calculated')
            else:
                applicable = contingency in present or not (contingency_elements.get(contingency, set()) & switched_off)
                case_side = _n1_side(case_values, moment, contingency, element, quantity, limit, applicable, case_absent)
                if case_side['state'] == STATE_MISSING and ref_side['state'] != STATE_MISSING:
                    case_side['reason'] = CUT_OFF_REASON
            outcome = classify_n1(ref_side, case_side, parameters, {
                'reference': reference.get('recording_limits'), 'scenario': scenario.get('recording_limits')})
            counts[outcome['status']] = counts.get(outcome['status'], 0) + 1
            if outcome['status'] == 'NOT_APPLICABLE':
                not_applicable.add(reference['contingencies'].get(contingency, contingency))
            entry = elements.setdefault((element, quantity), {'element': element, 'quantity': quantity,
                                                              'name': reference['elements'].get(element, element),
                                                              'category': category, 'worst': None})
            worst = entry['worst']
            if worst is None or N1_SEVERITY.index(outcome['status']) < N1_SEVERITY.index(worst['status']) or (
                    outcome['status'] == worst['status'] and (outcome['delta'] or 0.0) > (worst['delta'] or 0.0)):
                entry['worst'] = dict(outcome, contingency_name=reference['contingencies'].get(contingency, contingency),
                                      reference_value=ref_side.get('value'), scenario_value=case_side.get('value'))
    return {'elements': elements, 'counts': counts, 'not_applicable': sorted(not_applicable, key=str.casefold),
            'not_in_operation': not_in_operation}


def n1_summary(comparison):
    """'NEW 2, WORSENED 1, OK 140' style text of the classification counts, most severe first."""
    counts = comparison['counts']
    return ', '.join('{} {}'.format(status, counts[status]) for status in N1_SEVERITY if counts.get(status)) or 'nothing compared'
