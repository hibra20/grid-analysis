# ---------------------------------------------------------------------------
# QDS case results, reference comparison and assessment
# ---------------------------------------------------------------------------

REFERENCE_ID = 'REF'
CONVERGED = 'CONVERGED'
AXIS_MISMATCH = 'NOT EVALUATED'
CASE_FAILED = 'FAILED'
DELTA_KEYS = (('ref_min', 'delta_min', 'min'), ('ref_max', 'delta_max', 'max'), ('ref_mean', 'delta_mean', 'mean'))


def case_result(case, series, labels, plot_times, time_unit):
    by_category = {category: [] for category in VARIABLES}
    stats_by_key = {}
    item_by_key = {}
    for item in series:
        stats = dict(item.get('statistics') or statistics(item))
        for reference_key, delta_key, _ in DELTA_KEYS:
            stats[reference_key] = None
            stats[delta_key] = None
        by_category[item['category']].append((item, stats))
        stats_by_key[item['category'], item['key']] = stats
        item_by_key[item['category'], item['key']] = item
    return {
        'id': case['id'],
        'name': case['name'],
        'kind': case.get('kind', 'case'),
        'description': case.get('description', ''),
        'status': case.get('status', CONVERGED),
        'error_code': case.get('error_code'),
        'message': case.get('message', ''),
        'counters': dict(case.get('counters') or {}),
        'is_reference': 1 if case['id'] == REFERENCE_ID else 0,
        'labels': list(labels),
        'plot_times': list(plot_times),
        'hours': list(case.get('hours') or plot_times),
        'absolute': bool(case.get('absolute')),
        'time_unit': time_unit,
        'by_category': by_category,
        'stats_by_key': stats_by_key,
        'item_by_key': item_by_key,
        'plan': case.get('plan'),
        'comparison': None,
        'assessment': None,
        'provenance': case.get('provenance', 'CALCULATED'),
        'elapsed': case.get('elapsed'),
        'result_object': case.get('result_object', ''),
    }



# The status of a planning case whose n-0 QDS was not calculated because the run is n-1 only.
CASE_N0_SKIPPED = 'NOT SIMULATED'
N0_SKIPPED_TEXT = 'n-0 not calculated: n-1 only, no quasi-dynamic simulation in this run.'


def n0_skipped_case(case):
    """A planning case of a run without n-0: no QDS result; its n-1 entry is added by evaluate_n1."""
    return case_result(dict(case, status=CASE_N0_SKIPPED, error_code=0, message=N0_SKIPPED_TEXT), [], [], [], '')


def failed_case(case, message):
    """A case that produced no usable result; it stays in the report with its reason."""
    result = case_result(dict(case, status=CASE_FAILED, error_code=-1, message=message), [], [], [], '')
    return result



def find_reference(results, reference_id=REFERENCE_ID):
    for result in results:
        if result['id'] == reference_id and result['status'] == CONVERGED:
            return result
    return None



def _same_time_axis(anchor, result):
    if anchor['time_unit'] != result['time_unit']:
        return False
    if anchor['labels'] != result['labels']:
        return False
    left = anchor['plot_times']
    right = result['plot_times']
    return len(left) == len(right) and all((abs(a - b) <= 1e-09 for a, b in zip(left, right)))



def enforce_common_time_axis(results, reference_id=REFERENCE_ID):
    """Whole-period tables put cases side by side, so every case needs the reference axis."""
    ok = converged(results)
    if len(ok) < 2:
        return results
    anchor = find_reference(results, reference_id) or ok[0]
    for result in ok:
        if result is anchor or _same_time_axis(anchor, result):
            continue
        result['status'] = AXIS_MISMATCH
        result['error_code'] = -4
        result['message'] = 'Time axis differs from case {}; metrics and deltas were not evaluated.'.format(anchor['id'])
    return results



def apply_reference(results, reference_id=REFERENCE_ID):
    """Whole-period statistics of every case next to the reference: a difference of maxima, not a coincident delta."""
    for result in results:
        result['is_reference'] = 1 if result['id'] == reference_id else 0
    enforce_common_time_axis(results, reference_id)
    reference = find_reference(results, reference_id)
    if reference is None:
        return results
    for result in converged(results):
        for key, stats in result['stats_by_key'].items():
            reference_stats = reference['stats_by_key'].get(key)
            if reference_stats is None:
                continue
            for reference_key, delta_key, source in DELTA_KEYS:
                stats[reference_key] = reference_stats[source]
                stats[delta_key] = stats[source] - reference_stats[source]
    return results



def converged(results):
    return [result for result in results if result['status'] == CONVERGED]



def outage_cases(results):
    """The calculated planning cases in run order."""
    return [result for result in converged(results) if result['id'] != REFERENCE_ID]



def case_blocks(cases):
    """Cases in groups of CASE_SLOTS; always at least one (possibly empty) block."""
    return [cases[start:start + CASE_SLOTS] for start in range(0, len(cases), CASE_SLOTS)] or [[]]



def critical_keys(results, category):
    keys = set()
    for result in converged(results):
        for item, stats in result['by_category'][category]:
            if is_critical(item, stats):
                keys.add((category, item['key']))
    return keys



def evaluated_keys(results, category):
    return {item['key'] for result in converged(results) for item, _ in result['by_category'][category]}


# Each element is only ever compared with itself (same full PowerFactory path).
STATUS_NEW = 'NEW'
STATUS_WORSENED = 'WORSENED'
STATUS_PREEXISTING = 'PRE-EXISTING'
STATUS_IMPROVED = 'IMPROVED'
STATUS_RESOLVED = 'RESOLVED'
STATUS_EXCEEDED = 'EXCEEDED'
STATUS_DEENERGIZED = 'DE-ENERGISED'
STATUS_OUT_OF_SERVICE = 'OUT OF SERVICE'
STATUS_OK = 'OK'
CAUSED_STATUSES = (STATUS_NEW, STATUS_WORSENED, STATUS_EXCEEDED)
EXCEEDED_STATUSES = CAUSED_STATUSES + (STATUS_PREEXISTING, STATUS_IMPROVED)
# The status of an element is the most severe status of any of its time steps.
STATUS_PRECEDENCE = (STATUS_NEW, STATUS_WORSENED, STATUS_EXCEEDED, STATUS_DEENERGIZED, STATUS_PREEXISTING,
                     STATUS_IMPROVED, STATUS_RESOLVED, STATUS_OUT_OF_SERVICE, STATUS_OK)


def paired(results, category, case=None, windowed=False):
    """One record per element with its REF and case statistics.

    `windowed` returns the time-aligned comparison of the case inside its
    assessment rows (its outage windows and every step where it differs from
    the reference); otherwise whole-period statistics. Without a case only REF
    is read.
    """
    if windowed and case is not None and case.get('comparison') is not None:
        return list(case['comparison'].get(category, ()))
    reference = find_reference(results)
    records = {}
    for side, result in (('ref', reference), ('outage', case)):
        if result is None or result['status'] != CONVERGED:
            continue
        for item, stats in result['by_category'].get(category, ()):
            if stats is None:
                continue
            record = records.setdefault(item['key'], {'item': item, 'ref': None, 'outage': None})
            record[side] = stats
    return list(records.values())



def primary(record):
    """The case where it was calculated, otherwise REF."""
    return record['outage'] if record['outage'] is not None else record['ref']



def excess_function(item):
    """excess() of one element with its limits looked up once."""
    if item['category'] in LOADING_CATEGORIES:
        limit = loading_limit(item['category'])
        return lambda value: value - limit if value > limit else 0.0
    lower, upper = voltage_limits(item)
    return lambda value: lower - value if value < lower else value - upper if value > upper else 0.0



def excess(item, value):
    """How far a value lies beyond its limit; 0 on or inside the limit."""
    return excess_function(item)(value)



def _tolerance(item):
    return change_tolerance(item['category'])



def step_status(item, ref_value, case_value):
    """Classify one time step; both values belong to the same element at the same instant."""
    measure = excess_function(item)
    return _classify(item['category'] == 'voltage', None if ref_value is None else measure(ref_value),
                     None if case_value is None else measure(case_value), _tolerance(item))



def _classify(is_voltage, in_ref, in_case, tolerance):
    """Status of one time step from the two excesses; None stands for a missing value."""
    if in_case is None:
        # A value only in REF: the case cuts the element off (or switches it off, which compare_element marks).
        return STATUS_DEENERGIZED if in_ref is not None else None
    if in_ref is None:
        return STATUS_EXCEEDED if in_case > 0 else STATUS_OK
    if in_case > 0 and in_ref == 0:
        return STATUS_NEW
    if in_case > 0:
        if in_case > in_ref + tolerance:
            return STATUS_WORSENED
        if in_case < in_ref - tolerance:
            return STATUS_IMPROVED
        return STATUS_PREEXISTING
    return STATUS_RESOLVED if in_ref > 0 else STATUS_OK



def _worst_status(statuses):
    present = set(statuses)
    return next((status for status in STATUS_PRECEDENCE if status in present), STATUS_OK)



def compare_element(item, case_values, ref_values, rows, steps, labels, out_of_service=False):
    """Time-aligned comparison of one element over `rows`.

    `case_values` or `ref_values` may be None when the element has no series
    there (a node without voltage during the whole case). The coincident delta
    max_t(case(t) - ref(t)) is what the case adds; the difference of the maxima
    is kept separately and must not be confused with it.
    """
    is_loading = item['category'] in LOADING_CATEGORIES
    measure = excess_function(item)
    tolerance = _tolerance(item)
    statuses = []
    caused_rows = []
    findings = []
    caused = violated = ref_violated = dark = 0.0
    best = None
    for row in rows:
        case_value = array_value(case_values, row) if case_values is not None else None
        ref_value = array_value(ref_values, row) if ref_values is not None else None
        if case_value is None and ref_value is None:
            continue
        in_case = None if case_value is None else measure(case_value)
        in_ref = None if ref_value is None else measure(ref_value)
        status = _classify(not is_loading, in_ref, in_case, tolerance)
        if status is None:
            continue
        statuses.append(status)
        if (in_case is not None and in_case > 0) or (status == STATUS_DEENERGIZED and not is_loading):
            findings.append((row, status, case_value, ref_value))
        weight = steps[row]
        if status in CAUSED_STATUSES:
            caused += weight
            caused_rows.append(row)
        if status == STATUS_DEENERGIZED:
            dark += weight
        if in_case is not None and in_case > 0:
            violated += weight
        if in_ref is not None and in_ref > 0:
            ref_violated += weight
        if case_value is not None and ref_value is not None:
            change = case_value - ref_value
            size = change if is_loading else abs(change)
            if best is None or size > best[0]:
                best = (size, change, labels[row])
    # Equipment the case itself switches off is no finding of the case.
    status = STATUS_OUT_OF_SERVICE if out_of_service else _worst_status(statuses)
    case_stats = row_statistics(case_values, labels, rows) if case_values is not None else None
    ref_stats = row_statistics(ref_values, labels, rows) if ref_values is not None else None
    difference = case_stats['max'] - ref_stats['max'] if case_stats and ref_stats else None
    return {'item': item, 'ref': ref_stats, 'outage': case_stats, 'status': status,
            'coincident_delta': best[1] if best else None, 'coincident_time': best[2] if best else '',
            'maxima_difference': difference, 'caused_hours': caused, 'violation_hours': violated,
            'ref_violation_hours': ref_violated, 'deenergized_hours': dark, 'out_of_service': out_of_service,
            'caused_rows': caused_rows if status != STATUS_OUT_OF_SERVICE else [],
            'episodes': [] if status == STATUS_OUT_OF_SERVICE else build_episodes(item, findings, steps)}



def _spill_rows(case_items, ref_items, inside, row_count):
    """Rows outside the outage windows where the case differs from the reference.

    In a case only its own outages differ from the reference, so a difference
    outside their windows means PowerFactory applied them elsewhere (a shifted
    window, a switching state that outlasts the outage) and is assessed too.
    """
    outside = []
    start = None
    inside_set = set(inside)
    for row in range(row_count + 1):
        free = row < row_count and row not in inside_set
        if free and start is None:
            start = row
        elif not free and start is not None:
            outside.append((start, row))
            start = None
    spill = set()
    for key, item in case_items.items():
        reference = ref_items.get(key)
        if reference is None:
            continue
        case_values, ref_values = item['values'], reference['values']
        tolerance = _tolerance(item)
        for lo, hi in outside:
            if case_values[lo:hi] == ref_values[lo:hi]:
                continue
            for row in range(lo, hi):
                left, right = case_values[row], ref_values[row]
                if (left == MISSING) != (right == MISSING) or (left != MISSING and abs(left - right) > tolerance):
                    spill.add(row)
    return sorted(spill)



def compare_case(result, reference, windows, out_of_service_keys=()):
    """Compare a case with its reference at identical instants and judge it.

    `windows` are the effective (start, end) epoch-second windows of the case's
    outages. Sets result['comparison'] and result['assessment']; a case whose
    rows cannot be put next to the reference is marked NOT EVALUATED.
    """
    hours, labels = result['hours'], result['labels']
    steps = row_steps(hours) if hours else []
    mappable = result.get('absolute') and all(start is not None or end is not None for start, end in windows)
    inside = window_rows(hours, windows) if mappable and windows else list(range(len(hours)))
    assessment = {'window_rows': len(inside), 'spill_rows': 0, 'spill_hours': 0.0, 'coverage': None,
                  'mapped': bool(mappable), 'windows': merge_intervals([w for w in windows if None not in w]),
                  'reference_id': reference['id'] if reference else None}
    if mappable:
        assessment['coverage'] = window_coverage(hours, steps, windows)
    if reference is not None and not _same_time_axis(reference, result):
        result['status'] = AXIS_MISMATCH
        result['error_code'] = -4
        result['message'] = 'Time axis differs from {}; the case was not compared.'.format(reference['id'])
        result['comparison'] = {category: [] for category in VARIABLES}
        result['assessment'] = assessment
        return result
    case_items = {key: item for key, item in result['item_by_key'].items()}
    ref_items = {key: item for key, item in reference['item_by_key'].items()} if reference else {}
    missing = [item['element_name'] for item in list(case_items.values()) + list(ref_items.values()) if 'values' not in item]
    if missing:
        raise OutageAssessmentError('the time series of {} were already released; a case can only be compared right after '
                            'its extraction'.format(', '.join(missing[:3])))
    spill = _spill_rows(case_items, ref_items, inside, len(hours)) if reference is not None and mappable and windows else []
    rows = sorted(set(inside) | set(spill))
    assessment['spill_rows'] = len(spill)
    assessment['spill_hours'] = sum(steps[row] for row in spill)
    assessment['rows'] = len(rows)
    dark = set(result.get('counters', {}).get('dark_keys') or ())
    comparison = {category: [] for category in VARIABLES}
    for (category, key) in sorted(set(case_items) | set(ref_items)):
        item = case_items.get((category, key)) or ref_items[category, key]
        case_item = case_items.get((category, key))
        if case_item is None and key not in dark:
            continue
        ref_item = ref_items.get((category, key))
        comparison[category].append(compare_element(
            item, case_item['values'] if case_item else None, ref_item['values'] if ref_item else None,
            rows, steps, labels, key in out_of_service_keys))
    caused_rows = set()
    for records in comparison.values():
        for record in records:
            caused_rows.update(record.pop('caused_rows'))
    assessment['caused_hours'] = sum(steps[row] for row in caused_rows)
    result['comparison'] = comparison
    result['assessment'] = assessment
    return result


# Loading in % below which an outaged branch counts as switched off; above it in REF it carried load.
OFF_LOADING = 0.5
OUTAGE_APPLIED, OUTAGE_EFFECT, OUTAGE_NO_EFFECT, OUTAGE_UNCHECKED = 'APPLIED', 'EFFECT SEEN', 'NO EFFECT', 'NOT CHECKABLE'


def outage_effects(result, reference, plan):
    """For every outage of a case: did it take effect in the results? [(outage name, status, reason)].

    APPLIED: inside its window a recorded component carries no load in the
    case while it does in REF. EFFECT SEEN: its components are not recorded,
    but the network differs from REF inside the window. NO EFFECT: the case
    equals REF inside the window - the outage was most likely not applied.
    NOT CHECKABLE: no REF, no absolute time axis or no result row in the window.
    """
    checks = []
    hours = result.get('hours') or []
    case_items, ref_items = result.get('item_by_key') or {}, (reference or {}).get('item_by_key') or {}
    comparable = reference is not None and _same_time_axis(reference, result)
    for record in plan['members']:
        window = plan['windows'][record['key']]
        rows = window_rows(hours, [window]) if result.get('absolute') and window != (None, None) else []
        if not comparable or not rows:
            checks.append((record['name'], OUTAGE_UNCHECKED, 'no reference on the same time axis'
                           if not comparable else 'no result row inside its window'))
            continue
        components = set(record.get('component_keys') or ())
        recorded = [(case_items[key], ref_items[key]) for key in case_items
                    if key[0] != 'voltage' and key[1] in components and key in ref_items
                    and 'values' in case_items[key] and 'values' in ref_items[key]]
        off = [name for case_item, ref_item in recorded
               if max((_magnitude(case_item['values'][row]) for row in rows), default=0.0) <= OFF_LOADING
               and max((_magnitude(ref_item['values'][row]) for row in rows), default=0.0) > OFF_LOADING
               for name in [case_item['element_name']]]
        if off:
            checks.append((record['name'], OUTAGE_APPLIED, 'without load in its window: ' + clip_text(', '.join(off), 120)))
            continue
        changed = any(
            any(case_item['values'][row] != ref_items[key]['values'][row] for row in rows)
            for key, case_item in case_items.items()
            if key in ref_items and 'values' in case_item and 'values' in ref_items[key])
        if recorded and not changed:
            checks.append((record['name'], OUTAGE_NO_EFFECT, 'its components carry the same load as in REF inside its window'))
        elif changed:
            checks.append((record['name'], OUTAGE_EFFECT, 'components not recorded; the network differs from REF inside its window'
                           if not recorded else 'the network differs from REF inside its window'))
        else:
            checks.append((record['name'], OUTAGE_NO_EFFECT, 'nothing differs from REF inside its window'))
    return checks


def outage_persistence(result, reference, plan):
    """Per outage: does it stay in effect after its window? [(name, hours, total hours, until, back)].

    Counted are the time steps from the window end on in which a recorded
    component of the outage carries no load in the case while it does in REF.
    `hours` is the unbroken stretch right after the window end, `total` every
    such step after it; `until` labels the last step of the stretch and `back`
    the first step in service again ('' when it never is). Outages without a
    recorded component or without REF on the same time axis are left out.
    """
    hours = result.get('hours') or []
    if reference is None or not hours or not result.get('absolute') or not _same_time_axis(reference, result):
        return []
    labels, steps = result.get('labels') or [], row_steps(hours)
    case_items, ref_items = result.get('item_by_key') or {}, reference.get('item_by_key') or {}
    found = []
    for record in plan['members']:
        end = plan['windows'][record['key']][1]
        components = set(record.get('component_keys') or ())
        pairs = [(case_items[key]['values'], ref_items[key]['values']) for key in case_items
                 if key[0] != 'voltage' and key[1] in components and key in ref_items
                 and 'values' in case_items[key] and 'values' in ref_items[key]]
        if end is None or not pairs:
            continue
        first = bisect.bisect_left(hours, end / 3600.0)
        off = [any(_magnitude(case[row]) <= OFF_LOADING < _magnitude(ref[row]) for case, ref in pairs)
               for row in range(first, len(hours))]
        stretch = next((index for index, value in enumerate(off) if not value), len(off))
        found.append((record['name'], sum(steps[first + index] for index in range(stretch)),
                      sum(steps[first + index] for index, value in enumerate(off) if value),
                      labels[first + stretch - 1] if stretch else '', labels[first + stretch] if stretch < len(off) else ''))
    return found


def critical_steps(result):
    """{row: element keys beyond their limit at that QDS time step} (n-0), for the time criticality of H09.

    Kept on the result before its value arrays are released; only rows with a
    critical element are stored. Loading above its limit, voltage outside its
    band, each beyond the numeric tolerance; missing values are no violation.
    """
    found = {}
    for category in ('line', 'transformer', 'voltage'):
        for item, _stats in result.get('by_category', {}).get(category, ()):
            values = item.get('values')
            if values is None:
                continue
            if category == 'voltage':
                lower, upper = voltage_limits(item)
                low, high = lower - NUMERIC_TOLERANCE, upper + NUMERIC_TOLERANCE
                rows = [row for row, value in enumerate(values) if value != MISSING and (value < low or value > high)]
            else:
                bound = loading_limit(category) + NUMERIC_TOLERANCE
                rows = [row for row, value in enumerate(values) if value > bound]
            for row in rows:
                found.setdefault(row, set()).add(item['key'])
    return found


def release_values(result):
    """Drop the full-resolution arrays of a compared case; statistics, plot points and critical steps stay."""
    if result.get('id') == REFERENCE_ID and '_qds_statistics' not in result:
        with RUN_STATS.measure("n-0 statistics of REF for the report"):
            result['_qds_statistics'] = qds_level_statistics('', result)
    if 'critical_steps' not in result and result.get('item_by_key'):
        with RUN_STATS.measure("critical time steps of each run for the report"):
            result['critical_steps'] = critical_steps(result)
    for item in result['item_by_key'].values():
        item.pop('values', None)



def _worse(item, ref, outage):
    tolerance = change_tolerance(item['category'])
    if item['category'] in LOADING_CATEGORIES:
        return outage['max'] - ref['max'] > tolerance
    lower, upper = voltage_limits(item)
    return ((outage['min'] < lower and outage['min'] < ref['min'] - tolerance)
            or (outage['max'] > upper and outage['max'] > ref['max'] + tolerance))



def _better(item, ref, outage):
    tolerance = change_tolerance(item['category'])
    if item['category'] in LOADING_CATEGORIES:
        return ref['max'] - outage['max'] > tolerance
    lower, upper = voltage_limits(item)
    return max(lower - outage['min'], outage['max'] - upper) < max(lower - ref['min'], ref['max'] - upper) - tolerance



def limit_status(record):
    """What the planning case did to this element's limit.

    A time-aligned record carries its status; whole-period records (appendix
    tables) are judged from their extremes.
    """
    if record.get('status') is not None:
        return record['status']
    item, ref, outage = record['item'], record['ref'], record['outage']
    in_ref = is_critical(item, ref)
    in_outage = is_critical(item, outage)
    if ref is None or outage is None:
        return STATUS_EXCEEDED if in_ref or in_outage else STATUS_OK
    if in_outage and not in_ref:
        return STATUS_NEW
    if in_outage:
        if _worse(item, ref, outage):
            return STATUS_WORSENED
        return STATUS_IMPROVED if _better(item, ref, outage) else STATUS_PREEXISTING
    return STATUS_RESOLVED if in_ref else STATUS_OK



def highlight(status):
    """1 marks a violation caused or worsened by the case, 2 one already in REF."""
    return 1 if status in CAUSED_STATUSES else 2 if status in (STATUS_PREEXISTING, STATUS_IMPROVED) else 0



def _by_name(record):
    return record['item']['element_name'].casefold()



def _loading_delta(record):
    """Coincident delta of a time-aligned record, else the difference of the maxima."""
    if 'coincident_delta' in record:
        return record['coincident_delta']
    if record['ref'] is None or record['outage'] is None:
        return None
    return record['outage']['max'] - record['ref']['max']



def _maxima_difference(record):
    if record.get('maxima_difference') is not None:
        return record['maxima_difference']
    if record['ref'] is None or record['outage'] is None:
        return None
    return record['outage']['max'] - record['ref']['max']



def hours_text(value):
    return '-' if value is None else '{:.2f} h'.format(value) if value < 10 else '{:.1f} h'.format(value)



def percent_text(fraction):
    """Coverage as text; '100 %' only where the verdict treats it as complete."""
    if fraction is None:
        return 'n/a'
    if fraction >= COVERAGE_COMPLETE:
        return '100 %'
    if fraction <= 0:
        return '0 %'
    return '{:.1f} %'.format(min(99.9, max(0.1, 100.0 * fraction)))



def loading_text(value):
    return 'n/a' if value is None else '{:.1f} %'.format(value)



def voltage_text(value):
    return 'n/a' if value is None else '{:.3f}'.format(value)



def delta_text(value):
    return '-' if value is None else '{:+.1f} pp'.format(value)



def _counted(count, singular, plural):
    return '{} {}'.format(count, singular if count == 1 else plural)



def _status_breakdown(statuses, both_cases):
    """'1 new, 2 already in REF' for the exceeded statuses."""
    if not both_cases:
        return ''
    parts = []
    for status, label in ((STATUS_NEW, 'new'), (STATUS_WORSENED, 'worsened'), (STATUS_PREEXISTING, 'already in REF'),
                          (STATUS_IMPROVED, 'improved')):
        count = statuses.count(status)
        if count:
            parts.append('{} {}'.format(count, label))
    return ': ' + ', '.join(parts) if parts else ''



def _voltage_excess(record):
    lower, upper = voltage_limits(record['item'])
    stats = primary(record)
    return max(lower - stats['min'], stats['max'] - upper)



def _primary_counters(results):
    reference = find_reference(results)
    return reference.get('counters', {}) if reference else {}



def loading_classes(category):
    """The loading classes of the pie charts: up to the warning, up to the limit, above the limit."""
    warning, limit = loading_warning(category), loading_limit(category)
    return (('up to {} %'.format(format_limit(warning)), lambda value: value <= warning),
            ('{} to {} %'.format(format_limit(warning), format_limit(limit)), lambda value: value <= limit),
            ('above {} %'.format(format_limit(limit)), lambda value: True))


CATEGORY_LABELS = (('line', 'Line loading', 'line', 'lines'), ('transformer', 'Transformer loading', 'transformer', 'transformers'), ('voltage', 'Voltage magnitude', 'node', 'nodes'))
REFERENCE_NAME = 'Reference'


def voltage_limits_text():
    lower, upper = default_voltage_limits()
    return ('Permitted voltage band: {} to {} p.u. of the nominal voltage, for every voltage level. Values on the band '
            'limit are no violation.'.format(format_limit(lower), format_limit(upper)))



def _result_name(result):
    return REFERENCE_NAME if result['id'] == REFERENCE_ID else result['name']



def _matrix_tables(payload, results, table, entries):
    """Write entries (name, REF text, {case id: text}, violation[, location]) as blocks of CASE_SLOTS cases."""
    cases = outage_cases(results)
    for block_number, block in enumerate(case_blocks(cases), 1):
        for order, entry in enumerate(entries, 1):
            name, ref_text, texts, violation = entry[:4]
            row = {
                'block': block_number,
                'row_order': order,
                'element_name': name,
                'ref_text': ref_text,
                'col_count': len(block),
                'violation': violation,
            }
            if len(entry) > 4:
                row['location_text'] = entry[4]
            for slot, case in enumerate(block, 1):
                row[case_name_field(slot)] = case['name']
                row[case_text_field(slot)] = texts.get(case['id'], 'n/a')
            payload[table].append(row)



def _stats_by_result(results, category):
    """{result id: {element key: (item, stats)}} for REF and every calculated case."""
    ok = converged(results)
    return {result['id']: {item['key']: (item, stats) for item, stats in result['by_category'][category]} for result in ok}



def _violation_flag(item, ref_stats, case_stats_list):
    flags = [highlight(limit_status({'item': item, 'ref': ref_stats, 'outage': stats})) for stats in case_stats_list]
    if not flags:
        flags = [highlight(limit_status({'item': item, 'ref': ref_stats, 'outage': None}))]
    return 1 if 1 in flags else 2 if 2 in flags else 0



def _loading_appendix(payload, results, category, table):
    by_result = _stats_by_result(results, category)
    reference = by_result.get(REFERENCE_ID, {})
    cases = outage_cases(results)
    keys = {key for entries in by_result.values() for key in entries}
    listed = []
    for key in keys:
        found = [(case_id, entries[key]) for case_id, entries in by_result.items() if key in entries]
        item = found[0][1][0]
        ref_stats = reference.get(key, (None, None))[1]
        peaks = [stats['max'] for _, (_, stats) in found]
        deltas = [stats['max'] - ref_stats['max'] for case_id, (_, stats) in found if ref_stats is not None and case_id != REFERENCE_ID]
        if max(peaks) < loading_warning(category) and not any(abs(delta) >= setting_value('loading_appendix_delta') for delta in deltas):
            continue
        case_stats = [by_result[case['id']][key][1] for case in cases if key in by_result[case['id']]]
        texts = {case['id']: loading_text(by_result[case['id']][key][1]['max']) if key in by_result[case['id']] else 'n/a' for case in cases}
        listed.append((-max(peaks), item['element_name'].casefold(), item['element_name'], loading_text(ref_stats['max'] if ref_stats else None), texts, _violation_flag(item, ref_stats, case_stats), item.get('location') or '-'))
    _matrix_tables(payload, results, table, [entry[2:] for entry in sorted(listed, key=lambda entry: entry[:2])])



def _voltage_appendix(payload, results):
    by_result = _stats_by_result(results, 'voltage')
    reference = by_result.get(REFERENCE_ID, {})
    cases = outage_cases(results)
    keys = {key for entries in by_result.values() for key in entries}
    listed = []
    for key in keys:
        found = [entries[key] for entries in by_result.values() if key in entries]
        item = found[0][0]
        ref_stats = reference.get(key, (None, None))[1]
        case_stats = [by_result[case['id']][key][1] for case in cases if key in by_result[case['id']]]
        statuses = [limit_status({'item': item, 'ref': ref_stats, 'outage': stats}) for stats in case_stats] or [limit_status({'item': item, 'ref': ref_stats, 'outage': None})]
        change = max([abs(stats['min'] - ref_stats['min']) for stats in case_stats] or [0.0]) if ref_stats is not None else 0.0
        if all(status == STATUS_OK for status in statuses) and change < setting_value('voltage_appendix_delta'):
            continue
        lower, upper = voltage_limits(item)
        excess = max(max(lower - stats['min'], stats['max'] - upper) for _, stats in found)
        # Minimum and maximum: a node can leave the band on either side.
        texts = {case['id']: _voltage_extremes_text(by_result[case['id']][key][1]) if key in by_result[case['id']] else 'n/a' for case in cases}
        listed.append((-excess, item['element_name'].casefold(), item['element_name'], _voltage_extremes_text(ref_stats), texts, _violation_flag(item, ref_stats, case_stats), item.get('location') or '-'))
    _matrix_tables(payload, results, 'ScriptedAppendixVoltage', [entry[2:] for entry in sorted(listed, key=lambda entry: entry[:2])])



def _voltage_extremes_text(stats):
    """'0.931 / 1.010': minimum and maximum of a node over the period; 'n/a' without a value."""
    return 'n/a' if stats is None else '{} / {}'.format(voltage_text(stats.get('min')), voltage_text(stats.get('max')))


def _top_lines_by_case(payload, results):
    by_result = _stats_by_result(results, 'line')
    ranked = {}
    for result_id, entries in by_result.items():
        ordered = sorted(entries.values(), key=lambda entry: (-entry[1]['max'], entry[0]['element_name'].casefold()))[:setting_value('top_n')]
        ranked[result_id] = ['{} - {}'.format(item['element_name'], loading_text(stats['max'])) for item, stats in ordered]
    cases = outage_cases(results)
    rows = []
    for rank in range(1, setting_value('top_n') + 1):
        reference = ranked.get(REFERENCE_ID, [])
        texts = {case['id']: ranked[case['id']][rank - 1] if rank <= len(ranked.get(case['id'], [])) else 'n/a' for case in cases}
        if rank > len(reference) and all(text == 'n/a' for text in texts.values()):
            break
        rows.append((str(rank), reference[rank - 1] if rank <= len(reference) else 'n/a', texts, 0))
    _matrix_tables(payload, results, 'ScriptedTopLinesByCase', rows)



def _violation_counts(result):
    lines = sum(1 for item, stats in result['by_category']['line'] if is_critical(item, stats))
    transformers = sum(1 for item, stats in result['by_category']['transformer'] if is_critical(item, stats))
    nodes = sum(1 for item, stats in result['by_category']['voltage'] if is_critical(item, stats))
    return lines, transformers, nodes



def _case_counts(payload, results):
    reference = find_reference(results)
    ordered = ([reference] if reference else []) + outage_cases(results)
    for order, result in enumerate(ordered):
        lines, transformers, nodes = _violation_counts(result)
        payload['ScriptedCaseCounts'].append({
            'case_order': order,
            'case_name': _result_name(result),
            'line_count': lines,
            'transformer_count': transformers,
            'node_count': nodes,
        })



def _pies(payload, results):
    reference = find_reference(results)
    for category, table in (('line', 'ScriptedPieLines'), ('transformer', 'ScriptedPieTransformers')):
        classes = loading_classes(category)
        counts = [0] * len(classes)
        if reference is not None:
            for _, stats in reference['by_category'][category]:
                counts[next(index for index, (_, fits) in enumerate(classes) if fits(stats['max']))] += 1
        for order, ((label, _), count) in enumerate(zip(classes, counts), 1):
            payload[table].append({'sort_order': order, 'class_label': label, 'element_count': count})



def _line_bars(payload, results):
    best = {}
    for result in converged(results):
        for item, stats in result['by_category']['line']:
            current = best.get(item['key'])
            if current is None or stats['max'] > current[1]:
                best[item['key']] = (item['element_name'], stats['max'], _result_name(result))
    for rank, (name, value, case_name) in enumerate(sorted(best.values(), key=lambda entry: (-entry[1], entry[0].casefold()))[:setting_value('top_n')], 1):
        # The bar is drawn as a stack of three series of which only the one of its loading class carries the
        # value, so its colour follows the warning threshold and the limit of the settings.
        warning, limit = loading_warning('line'), loading_limit('line')
        payload['ScriptedLineLoadingBars'].append({
            'rank': rank, 'element_name': name, 'max_value': value, 'case_name': case_name,
            'value_ok': value if value <= warning else 0.0,
            'value_warning': value if warning < value <= limit else 0.0,
            'value_over': value if value > limit else 0.0})



def _line_pairs(results, case):
    return [record for record in paired(results, 'line', case, True) if record['ref'] is not None and record['outage'] is not None]



def _case_metrics(payload, results):
    reference = find_reference(results)
    rows = []
    if reference is not None and reference['by_category']['line']:
        top = max(reference['by_category']['line'], key=lambda entry: (entry[1]['max'], -len(entry[0]['element_name'])))
        voltages = [stats for _, stats in reference['by_category']['voltage']]
        rows.append({
            'order': 0,
            'name': REFERENCE_NAME,
            'max': top[1]['max'],
            'element': top[0]['element_name'],
            'delta': None,
            'delta_element': '',
            'difference': None,
            'hours': None,
            'coverage': None,
            'voltage': voltages and (min(s['min'] for s in voltages), max(s['max'] for s in voltages)),
        })
    for order, case in enumerate(outage_cases(results), 1):
        pairs = _line_pairs(results, case)
        lines = [record for record in paired(results, 'line', case, True) if record['outage'] is not None]
        top = max(lines, key=lambda record: (record['outage']['max'], -len(_by_name(record))), default=None)
        rising = max((record for record in pairs if _loading_delta(record) is not None), key=_loading_delta, default=None)
        nodes = [record['outage'] for record in paired(results, 'voltage', case, True) if record['outage'] is not None]
        assessment = case.get('assessment') or {}
        rows.append({
            'order': order,
            'name': case['name'],
            'max': top['outage']['max'] if top else None,
            'element': top['item']['element_name'] if top else '-',
            'delta': _loading_delta(rising) if rising else None,
            'delta_element': rising['item']['element_name'] if rising else '',
            'difference': _maxima_difference(rising) if rising else None,
            'hours': assessment.get('caused_hours'),
            'coverage': assessment.get('coverage'),
            'voltage': nodes and (min(s['min'] for s in nodes), max(s['max'] for s in nodes)),
        })
    for row in rows:
        payload['ScriptedCaseMetrics'].append({
            'case_order': row['order'],
            'case_name': row['name'],
            'max_line_text': loading_text(row['max']),
            'max_line_element': row['element'],
            'coincident_delta_text': '-' if row['delta'] is None else '{} - {}'.format(delta_text(row['delta']), row['delta_element']),
            'maxima_difference_text': delta_text(row['difference']),
            'violation_hours_text': hours_text(row['hours']),
            'voltage_range_text': '{:.3f}-{:.3f} p.u.'.format(*row['voltage']) if row['voltage'] else 'n/a',
            'coverage_text': percent_text(row['coverage']) if row['order'] else 'full period',
        })
    named = [row for row in rows if row['max'] is not None]
    if named:
        top = max(named, key=lambda row: row['max'])
        pair = max((row for row in rows if row['delta'] is not None and row['delta'] > change_tolerance('line')), key=lambda row: row['delta'], default=None)
        payload['ScriptedKpis'].append({
            'highest_text': '{} · {}'.format(loading_text(top['max']), top['element']),
            'highest_caption': 'Highest observed line loading across all cases',
            'highest_violation': 1 if top['max'] > loading_limit('line') else 0,
            'delta_text': '{} · {}'.format(delta_text(pair['delta']), pair['name']) if pair else 'no increase',
            'delta_caption': 'Largest coincident loading increase compared with Reference at the same time step' if pair
            else 'No line loads more than in Reference at the same time step',
        })



def _quality(payload, check_id, check_name, status, message, affected_element='-'):
    """One row of the model quality page."""
    payload['ScriptedModelQuality'].append({'check_id': check_id, 'check_name': check_name, 'status': status,
                                            'message': message, 'affected_element': affected_element})



def _model_quality(payload, results, request=None):
    request = request or {}
    ok = converged(results)
    total_series = sum((len(r['by_category'][c]) for r in ok for c, _, _, _ in CATEGORY_LABELS))
    cases_ok = bool(results) and len(ok) == len(results) and all((any((result['by_category'][category] for category, _, _, _ in CATEGORY_LABELS)) for result in ok))
    _quality(payload, 'cases', 'Evaluated cases', 'PASS' if cases_ok else 'FAIL',
             '{} of {} calculation(s) converged; {} result series.'.format(len(ok), len(results), total_series))
    for result in results:
        if result['status'] != CONVERGED:
            _quality(payload, 'case_' + result['id'], 'Calculation ' + result['id'], 'FAIL',
                     result['message'] or 'Calculation did not converge.', result['name'])
    plans = request.get('cases') or []
    blocked = [plan for plan in plans if plan['status'] != PLAN_READY]
    if plans:
        _quality(payload, 'case_configuration', 'Planning cases', 'WARNING' if blocked else 'PASS',
                 '{} defined ({}); {} ready, {} not calculated{}.'.format(
                     _counted(len(plans), 'case', 'cases'), request.get('source_text', ''), len(plans) - len(blocked), len(blocked),
                     '; {} excluded from the calculation in the case manager'.format(len(request['disabled'])) if request.get('disabled') else ''),
                 ', '.join(plan['name'] for plan in blocked[:5]) or '-')
    for number, warning in enumerate(request.get('warnings') or (), 1):
        label = 'Planning cases' if warning == (request.get('config') or {}).get('migration_note') else 'Fixed outages'
        _quality(payload, 'request_warning_{}'.format(number), label, 'WARNING', warning)
    for plan in plans:
        for warning in plan.get('warnings', ()):
            _quality(payload, 'case_warning_' + plan['id'], 'Case ' + plan['name'], 'WARNING', warning, plan['name'])
    cases = outage_cases(results)
    partial = [case for case in cases if (case.get('assessment') or {}).get('coverage') is not None and case['assessment']['coverage'] < COVERAGE_COMPLETE]
    if cases:
        _quality(payload, 'coverage', 'Outage window coverage', 'WARNING' if partial else 'PASS',
                 '{} of {} case(s) have result rows for less than the complete outage time (window outside the simulated period or between time steps).'.format(len(partial), len(cases)) if partial
                 else 'Every outage window of every calculated case is covered by result rows.',
                 ', '.join(case['name'] for case in partial[:5]) or '-')
        spilled = [case for case in cases if (case.get('assessment') or {}).get('spill_rows')]
        _quality(payload, 'outside_window', 'Effect outside the outage windows', 'WARNING' if spilled else 'PASS',
                 '{} case(s) differ from Reference outside their outage windows; these time steps were assessed as well. Check whether PowerFactory applies the windows shifted or a switching state outlasts the outage.'.format(len(spilled)) if spilled
                 else 'No case differs from Reference outside its outage windows.',
                 ', '.join(case['name'] for case in spilled[:5]) or '-')
    for category, label, singular, plural in CATEGORY_LABELS:
        evaluated = len(evaluated_keys(results, category))
        exceeded = len(critical_keys(results, category))
        message = '{} evaluated; {} the limit in at least one case.'.format(_counted(evaluated, singular, plural), _counted(exceeded, 'exceeds', 'exceed')) if evaluated else 'No {} evaluated.'.format(singular)
        _quality(payload, 'series_' + category, label, 'PASS' if evaluated else 'WARNING', message,
                 _counted(exceeded, singular, plural) if exceeded else '-')
    counters = _primary_counters(results)
    if counters.get('dc_nodes') or counters.get('deenergized_nodes') or counters.get('deenergized_steps'):
        _quality(payload, 'voltage_data', 'Voltage data', 'INFO',
                 'Reference: {} and {} left out; {} below {} p.u. count as de-energised, not as a voltage value.'.format(
                     _counted(counters.get('dc_nodes', 0), 'DC node', 'DC nodes'),
                     _counted(counters.get('deenergized_nodes', 0), 'node without voltage', 'nodes without voltage'),
                     _counted(counters.get('deenergized_steps', 0), 'time step', 'time steps'), format_limit(setting_value('energized_min_pu'))))
    if counters.get('partial_series') or counters.get('unvalued_branches'):
        _quality(payload, 'operation_data', 'Time-dependent operation', 'INFO',
                 'Reference: {} with values only during part of the period ({} without a loading value) and {}: '
                 'equipment not in operation then (expansion or switching stages). Assessed only where it has a value, '
                 'never counted as 0; the n-1 comparison leaves those times out as well.'.format(
                     _counted(counters.get('partial_series', 0), 'series', 'series'),
                     _counted(counters.get('loading_gap_steps', 0), 'time step', 'time steps'),
                     _counted(counters.get('unvalued_branches', 0), 'line or transformer without any loading value',
                              'lines or transformers without any loading value')))
    cut_cases = [(case['name'], sum(1 for category in LOADING_CATEGORIES for record in case['comparison'].get(category, ())
                                    if record['status'] == STATUS_DEENERGIZED)) for case in cases if case.get('comparison')]
    cut_cases = [(name, count) for name, count in cut_cases if count]
    if cut_cases:
        _quality(payload, 'cut_off', 'Branches without a value only in a case', 'WARNING',
                 '; '.join('{}: {}'.format(name, _counted(count, 'line or transformer', 'lines or transformers'))
                           for name, count in cut_cases[:8]) + '. They have a value in Reference at the same time: the '
                 'case cuts them off (DE-ENERGISED); check the network state of the case.',
                 ', '.join(name for name, _ in cut_cases[:5]))
    dark_cases = [(case['name'], sum(1 for record in case['comparison']['voltage'] if record['status'] == STATUS_DEENERGIZED)) for case in cases if case.get('comparison')]
    dark_cases = [(name, count) for name, count in dark_cases if count]
    if dark_cases:
        _quality(payload, 'deenergized', 'Nodes de-energised by a case', 'WARNING',
                 '; '.join('{}: {}'.format(name, _counted(count, 'node', 'nodes')) for name, count in dark_cases[:8])
                 + '. They are reported separately and are no voltage value.')
    varying = sum((1 for r in ok for c, _, _, _ in CATEGORY_LABELS for item, _ in r['by_category'][c] if has_time_variation(item)))
    _quality(payload, 'time_variation', 'Time variation', 'PASS' if varying else 'WARNING',
             '{} of {} series change over the simulation period.'.format(varying, total_series) if varying
             else 'All {} series are constant; check QDS profiles and result recording.'.format(total_series))
    reference = find_reference(results)
    _quality(payload, 'reference_comparison', 'Reference comparison', 'PASS' if reference is not None else 'WARNING',
             'Every case is compared with Reference at the same time step; deltas compare each element with itself.' if reference is not None
             else 'No converged reference case; violations cannot be split into new and pre-existing.')
    _quality(payload, 'qds_mode', 'Calculation period', 'INFO', qds_mode_text(request))
    n1_kinds = {result['n1'].get('kind') for result in results if result.get('n1', {}).get('status') == 'EVALUATED'}
    if n1_kinds:
        _quality(payload, 'security_scope', 'Assessment scope', 'WARNING',
                 'N-0 assessment of the planned network states and {} with the contingency analysis GridLens '
                 'defines, at the {} inside the outage windows (rows n-1 below). This is no proof of n-1 security; '
                 'security of supply, protection coordination and safe isolation are not assessed.'.format(
                     "(n-1)' against n-1" if N1_PRIME in n1_kinds else 'the n-1 reference', n1_steps_label()))
    else:
        _quality(payload, 'security_scope', 'Assessment scope', 'WARNING',
                 'N-0 assessment of the planned network states. N-1 security, security of supply, protection coordination and safe isolation are not assessed.')
    _quality(payload, 'limit_loading', 'Loading limit', 'INFO', loading_limits_text())
    _quality(payload, 'limit_voltage', 'Voltage limits', 'INFO', voltage_limits_text())
    # The settings the assessment actually used, i.e. the active ones.
    snapshot = settings_snapshot(active_overrides())
    _quality(payload, 'network_scope', 'Network scope', 'INFO', 'Assessed equipment: {}. Contingencies: {}'.format(
        grid_scope_text(), (request or {}).get('contingency_scope') or 'not read in this run.'))
    _quality(payload, 'settings', 'Settings', 'INFO' if not snapshot['overrides'] else 'WARNING',
             'Settings {}, classification rules {}: {}. Stored provisionally in the case configuration file.'.format(
                 snapshot['settings_version'], snapshot['classification_version'], overrides_text(snapshot['overrides'])))
    outage_quality(payload, results)
    persistence_quality(payload, results)
    n1_quality(payload, results)


QDS_TIME_BASE_TEXT = ('Every run covers the same QDS period with the ComStatsim time step; GridLens adds no '
                      'time step and changes no time step.')


def qds_mode_text(request=None):
    """How the QDS period of the run was set, for the quality page and the evidence chapter."""
    period = (request or {}).get('qds_run_period')
    return '{} {}'.format(period, QDS_TIME_BASE_TEXT) if period else QDS_TIME_BASE_TEXT



def _key_discriminator(key):
    digest = hashlib.sha256(str(key).encode('utf-8')).hexdigest()
    return digest[:6]


COVERAGE_COMPLETE = 0.999


def assess_case(results, case):
    """Judge one planning case by what it changes against Reference at the same time steps."""
    loading = [record for category in LOADING_CATEGORIES for record in paired(results, category, case, True)]
    voltage = paired(results, 'voltage', case, True)
    in_outage = [record for record in loading if record['outage'] is not None]
    nodes = [record for record in voltage if record['outage'] is not None]
    assessment = case.get('assessment') or {}
    if not in_outage and not nodes and not any(record['status'] == STATUS_DEENERGIZED for record in voltage):
        return None
    if case.get('comparison') is not None and not assessment.get('rows'):
        return None
    loading_statuses = [limit_status(record) for record in loading]
    voltage_statuses = [limit_status(record) for record in voltage]
    over = any(status in CAUSED_STATUSES for status in loading_statuses)
    band = any(status in CAUSED_STATUSES for status in voltage_statuses)
    dark = voltage_statuses.count(STATUS_DEENERGIZED)
    coverage = assessment.get('coverage')
    if over and band:
        verdict = ASSESSMENT_BOTH
    elif over:
        verdict = ASSESSMENT_LOADING
    elif band:
        verdict = ASSESSMENT_VOLTAGE
    elif dark:
        verdict = ASSESSMENT_DEENERGIZED
    elif coverage is not None and coverage < COVERAGE_COMPLETE:
        # Nothing found, but part of the outage time has no result rows:
        # that is no evidence of a secure state.
        verdict = ASSESSMENT_INCOMPLETE
    elif STATUS_PREEXISTING in loading_statuses + voltage_statuses or STATUS_IMPROVED in loading_statuses + voltage_statuses:
        verdict = ASSESSMENT_PREEXISTING
    else:
        verdict = ASSESSMENT_OK
    # Name the element the case pushes over the limit, not one that was
    # already overloaded in REF; fall back to the most loaded element.
    caused = [record for record, status in zip(loading, loading_statuses)
              if status in CAUSED_STATUSES and record['outage'] is not None]
    worst = max(caused or in_outage, key=lambda record: record['outage']['max'], default=None)
    low = min(nodes, key=lambda record: record['outage']['min'], default=None)
    high = max(nodes, key=lambda record: record['outage']['max'], default=None)
    rising = max((record for record in in_outage if _loading_delta(record) is not None), key=_loading_delta, default=None)
    return {
        'assessment': verdict,
        'violation': 1 if verdict in ASSESSMENT_CAUSED else 2 if verdict in ASSESSMENT_ATTENTION else 0,
        'max_loading': worst['outage']['max'] if worst else None,
        'max_loading_element': worst['item']['element_name'] if worst else '',
        'max_loading_location': worst['item'].get('location') or '-' if worst else '',
        'max_loading_time': worst['outage']['time_max'] if worst else '',
        'reference_max_loading': worst['ref']['max'] if worst and worst['ref'] else None,
        'delta': _loading_delta(rising) if rising else None,
        'delta_time': rising.get('coincident_time', '') if rising else '',
        'maxima_difference': _maxima_difference(rising) if rising else None,
        'delta_element': rising['item']['element_name'] if rising else '',
        'min_voltage': low['outage']['min'] if low else None,
        'max_voltage': high['outage']['max'] if high else None,
        'loading_statuses': loading_statuses,
        'voltage_statuses': voltage_statuses,
        'deenergized': dark,
        'caused_hours': assessment.get('caused_hours'),
        'coverage': coverage,
        'spill_hours': assessment.get('spill_hours') or 0.0,
        'mapped': assessment.get('mapped', True),
        'both_cases': find_reference(results) is not None,
    }



def judge_cases(results):
    """Store the verdict of every calculated case once, so log, case table and summary agree."""
    for case in outage_cases(results):
        case['judged'] = assess_case(results, case)
    return results



def judged(results, case):
    """The stored verdict of a case, or a fresh one where none is stored."""
    return case['judged'] if 'judged' in case else assess_case(results, case)



def _violation_text(statuses, singular, plural, both):
    exceeded = [status for status in statuses if status in EXCEEDED_STATUSES]
    if not exceeded:
        return 'no {}'.format(singular)
    return _counted(len(exceeded), singular, plural) + _status_breakdown(statuses, both)



def assessment_detail(values):
    """Readable sentences with the numbers behind the verdict, loading first."""
    parts = []
    both = values.get('both_cases', False)
    if values.get('max_loading') is not None:
        text = "Loading max {:.1f} % on {} at {}".format(
            values['max_loading'], values['max_loading_element'],
            values['max_loading_time'])
        if values.get('reference_max_loading') is not None:
            text += " (REF {:.1f} %)".format(values['reference_max_loading'])
        if values.get('delta') is not None and values['delta'] > change_tolerance('line'):
            text += ", largest coincident increase {:+.1f} pp on {}".format(values['delta'], values['delta_element'])
            if values.get('delta_time'):
                text += " at {}".format(values['delta_time'])
            if values.get('maxima_difference') is not None:
                text += " (difference of maxima {:+.1f} pp)".format(values['maxima_difference'])
        text += "; " + _violation_text(values.get('loading_statuses', []), 'overload', 'overloads', both)
        parts.append(text)
    if values.get('min_voltage') is not None and values.get('max_voltage') is not None:
        parts.append("Voltage {:.3f} to {:.3f} p.u.; {}".format(
            values['min_voltage'], values['max_voltage'],
            _violation_text(values.get('voltage_statuses', []), 'node outside the band', 'nodes outside the band', both)))
    if values.get('deenergized'):
        parts.append("{} de-energised by the case".format(_counted(values['deenergized'], 'node', 'nodes')))
    if values.get('caused_hours'):
        parts.append("Caused violations during {}".format(hours_text(values['caused_hours'])))
    if values.get('spill_hours'):
        parts.append("Differs from REF outside the outage windows during {}; assessed as well".format(hours_text(values['spill_hours'])))
    if values.get('coverage') is not None and values['coverage'] < COVERAGE_COMPLETE:
        parts.append("Result rows cover {} of the outage time".format(percent_text(values['coverage'])))
    if values.get('mapped') is False:
        parts.append("Outage windows could not be placed on the time axis; the complete period was assessed")
    return ". ".join(parts) + "." if parts else ""



def _reference_detail(reference):
    lines = reference['by_category']['line']
    nodes = [stats for _, stats in reference['by_category']['voltage']]
    parts = []
    if lines:
        top = max(lines, key=lambda entry: entry[1]['max'])
        parts.append('max line {:.1f} % on {}'.format(top[1]['max'], top[0]['element_name']))
    if nodes:
        parts.append('node voltage {:.3f}-{:.3f} p.u'.format(min(s['min'] for s in nodes), max(s['max'] for s in nodes)))
    return '; '.join(parts) + '.' if parts else ''



def period_text(start, end):
    """'2026-10-15 00:00 - 05:00' when both ends lie on the same day."""
    if not start and not end:
        return ''
    if start[:10] and start[:10] == end[:10] and len(end) > 11:
        return '{} - {}'.format(start, end[11:])
    return '{} - {}'.format(start, end)



def _plan_period(plan):
    texts = []
    for record in plan['members']:
        start, end = plan['windows'].get(record['key'], (None, None))
        texts.append(period_text(_format_pf_time(start), _format_pf_time(end)) or 'unknown window')
    return '; '.join(texts)



def _plan_equipment(plan):
    return '; '.join(record.get('equipment_name') or '-' for record in plan['members']) or '-'



def states_text(plan):
    """'2026-03-02 08:00 FS1 | 10:00 FS1 + FS2 | ...' for the network states of a case."""
    names = {record['key']: record['name'] for record in plan['members']}
    parts = []
    previous_day = None
    for start, _end, active in plan.get('states') or ():
        stamp = _format_pf_time(start)
        day = stamp[:10]
        label = stamp if day != previous_day else stamp[11:]
        previous_day = day
        parts.append('{} {}'.format(label, ' + '.join(sorted(names.get(key, key) for key in active)) if active
                                    else 'no case outage active'))
    return ' | '.join(parts)



def _windows_text(plan, request):
    return 'QDS: complete ComStatsim period'



def _reference_text(request):
    background = (request or {}).get('background') or []
    if not background:
        return 'R0: no planned outage'
    return 'Rfix: fixed outages ' + ', '.join(record['name'] for record in background)



def _case_rows(payload, results, request):
    reference = find_reference(results)
    reference_result = next((result for result in results if result['id'] == REFERENCE_ID), None)
    ref_text = _reference_text(request)
    if reference_result is not None:
        labels = reference_result['labels']
        background = request.get('background') or []
        payload['ScriptedCases'].append({
            'case_order': 0,
            'case_id': REFERENCE_ID,
            'case_name': REFERENCE_NAME,
            'is_reference': 1,
            'simulation_status': reference_result['status'],
            'period_text': period_text(labels[0], labels[-1]) if labels else '',
            'priority': 0,
            'equipment_name': 'No planned outage' if not background else 'Fixed outages: ' + ', '.join(record['name'] for record in background),
            'assessment': 'BASELINE' if reference is not None else ASSESSMENT_NO_DATA,
            'assessment_detail': _reference_detail(reference) if reference is not None else reference_result['message'],
            'violation': 0,
            'case_description': 'Comparison basis of every case.',
            'outage_names': ', '.join(record['name'] for record in background) or '-',
            'reference_text': ref_text,
            'states_text': '',
            'windows_text': 'QDS: complete ComStatsim period',
            'coverage_text': 'full period',
            'provenance_text': reference_result.get('provenance', 'CALCULATED'),
        })
    by_case = {result['id']: result for result in results}
    order = 0
    for plan in request.get('cases') or ():
        order += 1
        result = by_case.get(plan['id'])
        values = {'assessment': ASSESSMENT_SKIPPED if plan['status'] == PLAN_NOT_SIMULATED else ASSESSMENT_NOT_EVALUATED, 'violation': 0}
        detail = plan.get('reason', '')
        status = plan['status']
        coverage = '-'
        provenance = 'NOT CALCULATED'
        if plan['status'] == PLAN_READY and result is not None:
            status = result['status']
            provenance = result.get('provenance', 'CALCULATED')
            if result['status'] == CASE_N0_SKIPPED:
                values = {'assessment': ASSESSMENT_SKIPPED, 'violation': 0}
                detail = result['message']
                provenance = 'n-1 ONLY'
            elif result['status'] != CONVERGED:
                values = {'assessment': AXIS_MISMATCH if result['status'] == AXIS_MISMATCH else ASSESSMENT_NOT_EVALUATED, 'violation': 0}
                detail = result['message']
            else:
                verdict = judged(results, result)
                if verdict is None:
                    values = {'assessment': ASSESSMENT_NO_DATA, 'violation': 0}
                    detail = 'No result rows fall inside the outage windows of this case, so it was not assessed.'
                else:
                    values = verdict
                    detail = assessment_detail(verdict)
                    coverage = percent_text(verdict['coverage']) if verdict['coverage'] is not None else 'whole axis'
        payload['ScriptedCases'].append({
            'case_order': order,
            'case_id': plan['id'],
            'case_name': plan['name'],
            'is_reference': 0,
            'simulation_status': status,
            'period_text': _plan_period(plan),
            'priority': int(max([record.get('priority') or 0 for record in plan['members']] or [0])),
            'equipment_name': _plan_equipment(plan),
            'assessment': values['assessment'],
            'assessment_detail': detail,
            'violation': values.get('violation', 0),
            'case_description': plan.get('description') or '-',
            'outage_names': ', '.join(record['name'] for record in plan['members']) or '-',
            'reference_text': ref_text,
            'states_text': states_text(plan) or '-',
            'windows_text': _windows_text(plan, request),
            'coverage_text': coverage,
            'provenance_text': provenance,
        })
    for record in request.get('skipped') or ():
        order += 1
        payload['ScriptedCases'].append({
            'case_order': order,
            'case_id': 'N/A',
            'case_name': record['name'],
            'is_reference': 0,
            'simulation_status': record['status'],
            'period_text': period_text(record.get('start_time', ''), record.get('end_time', '')),
            'priority': int(record.get('priority') or 0),
            'equipment_name': record.get('equipment_name') or '-',
            'assessment': ASSESSMENT_SKIPPED,
            'assessment_detail': record.get('skip_reason', ''),
            'violation': 0,
            'case_description': '-',
            'outage_names': record['name'],
            'reference_text': ref_text,
            'states_text': '-',
            'windows_text': '-',
            'coverage_text': '-',
            'provenance_text': 'NOT CALCULATED',
        })


COMPARISON_ROWS = (
    ('New overloads', 'loading', (STATUS_NEW,)), ('Worsened overloads', 'loading', (STATUS_WORSENED,)),
    ('Pre-existing or improved overloads', 'loading', (STATUS_PREEXISTING, STATUS_IMPROVED)),
    ('Max. coincident loading increase', 'delta', None), ('New or worsened voltage violations', 'voltage', (STATUS_NEW, STATUS_WORSENED)),
    ('Nodes de-energised by the case', 'voltage', (STATUS_DEENERGIZED,)), ('Duration of caused violations', 'hours', None),
    ('Outage time covered by results', 'coverage', None), ('Assessment', 'verdict', None))


def _case_comparison(payload, results):
    """Key figures of every case side by side, REF in the first column."""
    cases = outage_cases(results)
    if not cases:
        return
    verdicts = {case['id']: judged(results, case) for case in cases}
    entries = []
    for label, kind, statuses in COMPARISON_ROWS:
        texts = {}
        caused = False
        for case in cases:
            values = verdicts[case['id']]
            if values is None:
                texts[case['id']] = 'n/a'
                continue
            if kind in ('loading', 'voltage'):
                pool = values['loading_statuses'] if kind == 'loading' else values['voltage_statuses']
                count = sum(1 for status in pool if status in statuses)
                caused = caused or (count and statuses[0] in CAUSED_STATUSES + (STATUS_DEENERGIZED,))
                texts[case['id']] = str(count)
            elif kind == 'delta':
                texts[case['id']] = delta_text(values['delta'])
            elif kind == 'hours':
                texts[case['id']] = hours_text(values['caused_hours'] or 0.0)
                caused = caused or bool(values['caused_hours'])
            elif kind == 'coverage':
                texts[case['id']] = percent_text(values['coverage']) if values['coverage'] is not None else 'whole axis'
            else:
                texts[case['id']] = values['assessment']
                caused = caused or values['violation'] == 1
        ref_text = 'BASELINE' if kind == 'verdict' else 'full period' if kind == 'coverage' else '-'
        entries.append((label, ref_text, texts, 1 if caused else 0))
    _matrix_tables(payload, results, 'ScriptedCaseComparison', entries)



def _calculation_runs(payload, results, request):
    """Evidence of every calculation: what ran, against which reference, for how long, and what was reused."""
    order = 0
    by_id = {result['id']: result for result in results}
    for result in results:
        order += 1
        labels = result['labels']
        kind = 'REFERENCE' if result['id'] == REFERENCE_ID else 'CASE'
        provenance = result.get('provenance', 'CALCULATED')
        payload['ScriptedCalculationRuns'].append({
            'run_order': order,
            'run_id': result['id'],
            'run_kind': kind if provenance == 'CALCULATED' else kind + ' (reused)',
            'case_name': _result_name(result),
            'reference_text': _reference_text(request) if kind == 'REFERENCE' else REFERENCE_ID if find_reference(results) else 'none',
            'period_text': period_text(labels[0], labels[-1]) if labels else '-',
            'time_steps': len(labels),
            'elapsed_text': '{:.1f} s'.format(result['elapsed']) if result.get('elapsed') is not None and provenance == 'CALCULATED' else '-',
            'status': result['status'],
            'provenance_text': provenance,
            'result_object': result.get('result_object') or '-',
            'result_path': result.get('result_path') or '-',
            # The reason a case failed stands in its assessment; the run note only says how the run was made.
            'note': result.get('run_note') or '-',
        })
    for plan in request.get('cases') or ():
        if plan['id'] in by_id:
            continue
        order += 1
        payload['ScriptedCalculationRuns'].append({
            'run_order': order,
            'run_id': plan['id'],
            'run_kind': 'NOT RUN',
            'case_name': plan['name'],
            'reference_text': '-',
            'period_text': '-',
            'time_steps': 0,
            'elapsed_text': '-',
            'status': plan['status'],
            'provenance_text': 'NOT CALCULATED',
            'result_object': '-',
            'result_path': '-',
            'note': '-',
        })



def n1_value_text(quantity, value):
    if value is None:
        return 'inside recording limits'
    return '{:.1f} %'.format(value) if quantity == 'loading' else '{:.3f} p.u.'.format(value)


def n1_limit_text(limit):
    if not isinstance(limit, dict):
        return '-'
    if limit.get('quantity') == 'loading':
        return 'max {} %'.format(format_limit(limit['max'])) if limit.get('max') is not None else '-'
    if limit.get('min') is None or limit.get('max') is None:
        return '-'
    return '{}-{} p.u.'.format(format_limit(limit['min']), format_limit(limit['max']))
