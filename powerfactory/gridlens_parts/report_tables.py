# ---------------------------------------------------------------------------
# Main and detail report tables
# ---------------------------------------------------------------------------
# Both templates read the same tables; each shows its chapters. Every count is taken from the complete
# statistics before any display limit, and both reports print the same numbers for the same run ID.
MAIN_ELEMENT_LIMITS = (('line', 20), ('transformer', 15), ('node', 20))
MAIN_EVENTS_PER_CRITERION = 10
MAIN_REFERENCE_ROWS = 10
RANKING_ROWS = 10
CRITERION_LABELS = {'loading': 'Loading', 'voltage_low': 'Voltage low', 'voltage_high': 'Voltage high'}
CATEGORY_TYPES = {'line': 'Line', 'transformer': 'Transformer', 'node': 'Node', 'voltage': 'Node'}
STATUS_LETTERS = (('NEW', 'N'), ('WORSENED', 'W'), ('PRE_EXISTING', 'P'), ('IMPROVED', 'I'), ('RESOLVED', 'R'))
LEVEL_N0 = 'n-0'


def status_text(status):
    return status.replace('_', '-')


def status_violation(status):
    """Row colour of a status: 1 red (NEW, WORSENED), 2 yellow (other violations, quality), 0 neutral."""
    if status in ('NEW', 'WORSENED'):
        return 1
    return 2 if status in ('PRE_EXISTING', 'IMPROVED') + QUALITY_STATUSES else 0


def criterion_value_text(criterion, value):
    if value is None:
        return '-'
    return '{:.1f} %'.format(value) if criterion == 'loading' else '{:.3f} p.u.'.format(value)


def criterion_limit_text(criterion, threshold):
    if threshold is None:
        return '-'
    if criterion == 'loading':
        return 'max {} %'.format(format_limit(threshold))
    return '{} {} p.u.'.format('min' if criterion == 'voltage_low' else 'max', format_limit(threshold))


def violation_amount_text(criterion, size):
    """How far a value lies beyond its limit (pp for loading, p.u. for voltage); '-' within the limit."""
    if size is None or size <= 0:
        return '-'
    return '{:.1f} pp'.format(size) if criterion == 'loading' else '{:.3f} p.u.'.format(size)


def change_amount_text(criterion, change):
    if change is None:
        return '-'
    return '{:+.1f} pp'.format(change) if criterion == 'loading' else '{:+.3f} p.u.'.format(change)


def _time_text(moment):
    return _format_pf_time(moment) or '-'


def _count_text(count, singular, plural=None):
    return '{} {}'.format(count, singular if count == 1 else plural or singular + 's')


def planning_results(results):
    """(order, result) of every planning case in run order, calculated or not: one numbering for every table."""
    return list(enumerate((result for result in results if result['id'] != REFERENCE_ID), 1))


def _n1_cases(results):
    """(order, case, n-1 entry) of every case whose n-1 was evaluated by the reporting core."""
    return [(order, case, case['n1']) for order, case in planning_results(results)
            if (case.get('n1') or {}).get('status') == 'EVALUATED' and case['n1'].get('statistics')]


def _n1_failed(results):
    """(order, case, n-1 entry) of every case whose n-1 was requested but not evaluated."""
    return [(order, case, case['n1']) for order, case in planning_results(results)
            if case.get('n1') and case['n1'].get('status') != 'EVALUATED']


def _names(entry):
    return entry['statistics'].get('meta') or {name: {} for name in ('elements', 'contingencies', 'categories', 'grids',
                                                                     'nominal_kv')}


def _element_type(meta, element):
    return CATEGORY_TYPES.get(meta['categories'].get(element), 'Element')


def _element_group(meta, element):
    category = meta['categories'].get(element)
    return REPORT_CATEGORY.get(category, 'line')


def _voltage_level_text(meta, element):
    kv = meta['nominal_kv'].get(element)
    return '{} kV'.format(format_limit(kv)) if kv else '-'


def _source_text(entry, level):
    for kind, obj in entry.get('result_objects') or ():
        if kind == level and obj is not None:
            return object_name(obj)
    return 'read at once (not kept)'


def _n0_case_statistics(result, reference):
    """n-0 figures of a QDS case against REF: critical elements per class and distinct NEW/WORSENED elements."""
    lines, transformers, nodes = _violation_counts(result)
    statuses = [record['status'] for records in (result.get('comparison') or {}).values() for record in records]
    return {'critical': {'line': lines, 'transformer': transformers, 'node': nodes},
            'new': statuses.count(STATUS_NEW), 'worsened': statuses.count(STATUS_WORSENED)}


def _case_statistics(payload, results, request):
    """H02/H06: one row per case and level with distinct elements, events, contingencies, time points and completeness."""
    table = payload['ScriptedCaseStatistics']
    reference = find_reference(results)
    if reference is not None:
        n0 = qds_level_statistics(request.get('run_id') or '', reference)
        table.append(_statistics_row(0, REFERENCE_NAME, LEVEL_N0, n0['critical'], 0, 0, None, None, None,
                                     '{} of {} QDS steps'.format(n0['times_calculated'], n0['times_calculated']), 'BASELINE'))
    for order, case in planning_results(results):
        if case['status'] != CONVERGED:
            table.append(_statistics_row(order, case['name'], LEVEL_N0, {'line': 0, 'transformer': 0, 'node': 0}, 0, 0, None, None,
                                         None, case.get('message') or 'no result', ASSESSMENT_NOT_EVALUATED))
            continue
        figures = _n0_case_statistics(case, reference)
        assessment = (judged(results, case) or {}).get('assessment') or ASSESSMENT_NO_DATA if reference is not None else 'NO REFERENCE'
        table.append(_statistics_row(order, case['name'], LEVEL_N0, figures['critical'], figures['new'], figures['worsened'],
                                     None, None, None, coverage_text_of(case), assessment))
    union = {'critical': set(), 'contingencies': set(), 'times': set(), 'monitored': set(), 'requested': set(),
             'calculated': 0}
    for order, case, entry in _n1_cases(results):
        level = entry['reference_statistics']
        union['critical'] |= level['critical_set']
        union['contingencies'] |= level['contingency_set']
        union['times'] |= level['time_set']
        union['requested'] |= set(entry.get('requested_times') or ())
        union['meta'] = _names(entry)
    if union['requested']:
        meta = union['meta']
        critical = {'line': 0, 'transformer': 0, 'node': 0}
        for element in union['critical']:
            critical[_element_group(meta, element)] += 1
        table.append(_statistics_row(0, REFERENCE_NAME, N1_REFERENCE, critical, 0, 0, None, len(union['contingencies']),
                                     len(union['times']), '{} study times in the outage windows'.format(len(union['requested'])),
                                     'BASELINE'))
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        if stats['level'] != N1_PRIME:
            continue
        coverage = stats['coverage']
        events = stats['events']
        quality = sum(events[status] for status in QUALITY_STATUSES)
        caused = events['NEW'] + events['WORSENED']
        verdict = ('NEW OR WORSENED FINDINGS' if caused else 'INCOMPLETE COVERAGE' if quality - events['NOT_APPLICABLE'] > 0
                   else 'NO ADDITIONAL VIOLATION' if events['PRE_EXISTING'] + events['IMPROVED'] else 'NO LIMIT EXCEEDED')
        row = _statistics_row(order, case['name'], N1_PRIME, stats['critical'], sum(stats['new_elements'].values()),
                              sum(stats['worsened_elements'].values()), events, stats['critical_contingencies'],
                              stats['critical_times'], _pair_coverage_text(coverage), verdict)
        row['episodes'] = stats['episodes']
        table.append(row)
    for order, case, entry in _n1_failed(results):
        table.append(_statistics_row(order, case['name'], entry.get('kind') or N1_REFERENCE, {'line': 0, 'transformer': 0, 'node': 0},
                                     0, 0, None, None, None, entry.get('reason') or 'not evaluated', ASSESSMENT_NOT_EVALUATED))


def _statistics_row(order, name, level, critical, new, worsened, events, contingencies, times, completeness, verdict):
    events = events or {}
    quality = sum(events.get(status, 0) for status in QUALITY_STATUSES)
    violation = (1 if new or worsened or events.get('NEW') or events.get('WORSENED') else
                 2 if any(critical.values()) or quality or verdict in ('INCOMPLETE COVERAGE', ASSESSMENT_NOT_EVALUATED) else 0)
    return {
        'case_order': order,
        'case_name': name,
        'level': level,
        'assessment': verdict,
        'critical_lines': critical['line'],
        'critical_transformers': critical['transformer'],
        'critical_nodes': critical['node'],
        'new_elements': new,
        'worsened_elements': worsened,
        'new_events': events.get('NEW', 0),
        'worsened_events': events.get('WORSENED', 0),
        'preexisting_events': events.get('PRE_EXISTING', 0),
        'improved_events': events.get('IMPROVED', 0),
        'resolved_events': events.get('RESOLVED', 0),
        'quality_events': quality,
        'critical_contingencies': contingencies or 0,
        'critical_times': times or 0,
        'episodes': 0,
        'events_text': '{} NEW · {} WORSENED'.format(events.get('NEW', 0), events.get('WORSENED', 0)) if events else
                        'n-0: see n-0 Case Comparison' if level == LEVEL_N0 else '-',
        'contingencies_text': '-' if contingencies is None else str(contingencies),
        'times_text': '-' if times is None else str(times),
        'completeness_text': completeness or '-',
        'violation': violation,
    }


def coverage_text_of(case):
    coverage = (case.get('assessment') or {}).get('coverage')
    return 'outage time covered: ' + percent_text(coverage) if coverage is not None else 'whole simulated period'


def _pair_coverage_text(coverage):
    required = coverage['cells_required']
    share = coverage['cells_evaluated'] / required if required else None
    return '{} of {} study times; {} of {} contingencies applicable; {} of cells evaluated'.format(
        coverage['times_calculated'], coverage['times_requested'], coverage['contingencies_applicable'],
        coverage['contingencies_defined'], percent_text(share) if share is not None else 'none')


def _coverage(payload, results):
    """H03/D01: requested against calculated study times, contingencies and cells per case and level (three axes)."""
    reference = find_reference(results)
    table = payload['ScriptedCoverage']
    steps = len(reference['labels']) if reference is not None else 0
    if reference is not None:
        table.append(_coverage_row(0, REFERENCE_NAME, LEVEL_N0, steps, steps, {}, 'whole simulated period'))
    for order, case in planning_results(results):
        if case['status'] == CONVERGED:
            table.append(_coverage_row(order, case['name'], LEVEL_N0, steps, len(case['labels']), {}, coverage_text_of(case)))
        else:
            table.append(_coverage_row(order, case['name'], LEVEL_N0, steps, 0, {},
                                       'not evaluated: ' + (case.get('message') or 'no result')))
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        table.append(_coverage_row(order, case['name'], stats['level'], None, None, stats['coverage'],
                                   _pair_coverage_text(stats['coverage'])))
    for order, case, entry in _n1_failed(results):
        table.append(_coverage_row(order, case['name'], entry.get('kind') or N1_REFERENCE, entry.get('times') or 0, 0, {},
                                   'not evaluated: ' + (entry.get('reason') or 'no reason given')))


def _coverage_row(order, name, level, requested, calculated, coverage, text):
    quality = coverage.get('cells_quality') or {}
    missing = (coverage.get('times_requested', requested or 0) - coverage.get('times_calculated', calculated or 0))
    return {
        'case_order': order,
        'case_name': name,
        'level': level,
        'times_requested': coverage.get('times_requested', requested or 0),
        'times_calculated': coverage.get('times_calculated', calculated or 0),
        'contingencies_defined': coverage.get('contingencies_defined', 0),
        'contingencies_applicable': coverage.get('contingencies_applicable', 0),
        'pairs_examined': coverage.get('pairs_examined', 0),
        'pairs_not_applicable': coverage.get('pairs_not_applicable', 0),
        'pairs_failed': coverage.get('pairs_failed', 0),
        'pairs_missing': coverage.get('pairs_missing_time', 0),
        'cells_required': coverage.get('cells_required', 0),
        'cells_evaluated': coverage.get('cells_evaluated', 0),
        'failed_cells': quality.get('FAILED', 0),
        'not_evaluated_cells': quality.get('NOT_EVALUATED', 0),
        'not_applicable_cells': quality.get('NOT_APPLICABLE', 0),
        'not_comparable_cells': quality.get('NOT_COMPARABLE', 0),
        'coverage_text': text,
        'violation': 2 if missing > 0 or text.startswith('not evaluated') or any(
            quality.get(status) for status in ('FAILED', 'NOT_EVALUATED', 'NOT_COMPARABLE')) else 0,
    }


def _scope(payload, results):
    """D01: monitored, critical and not completely evaluable elements per level, grid, voltage level and class."""
    table = payload['ScriptedScope']
    reference = find_reference(results)
    if reference is not None:
        n0 = {}
        for category in ('line', 'transformer', 'voltage'):
            for item, stats in reference['by_category'].get(category, ()):
                kv = item.get('nominal_kv') if category == 'voltage' else None
                key = (element_grid_name(item.get('object')) or '-', '{} kV'.format(format_limit(kv)) if kv else '-',
                       REPORT_CATEGORY[category])
                entry = n0.setdefault(key, [0, 0, 0])
                entry[0] += 1
                entry[1] += bool(stats is not None and is_critical(item, stats))
                entry[2] += stats is None
        for (grid, level_text, category), (monitored, critical, incomplete) in sorted(n0.items()):
            table.append({
                'case_order': 0,
                'case_name': REFERENCE_NAME,
                'level': LEVEL_N0,
                'grid_name': grid,
                'voltage_level': level_text,
                'element_class': CATEGORY_TYPES[category],
                'monitored': monitored,
                'critical': critical,
                'incomplete': incomplete,
            })
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        for (grid, level_text, category), counts in sorted(stats['scope'].items()):
            table.append({
                'case_order': order,
                'case_name': case['name'],
                'level': stats['level'],
                'grid_name': grid or '-',
                'voltage_level': level_text,
                'element_class': CATEGORY_TYPES[category],
                'monitored': counts['monitored'],
                'critical': counts['critical'],
                'incomplete': counts['incomplete'],
            })


def _outage_windows(payload, request):
    """H04/D02: every planned outage of every case with its PowerFactory object, equipment and window (Gantt rows)."""
    order = 0
    origin = None
    rows = []
    for case_order, plan in enumerate(request.get('cases') or (), 1):
        for record in plan['members']:
            start, end = plan['windows'].get(record['key'], (None, None))
            rows.append((case_order, plan, record, start, end))
            if start is not None:
                origin = start if origin is None else min(origin, start)
    for case_order, plan, record, start, end in rows:
        order += 1
        payload['ScriptedOutageWindows'].append({
            'row_order': order, 'case_order': case_order, 'case_name': plan['name'], 'outage_name': record['name'],
            'outage_path': record['key'], 'equipment_name': record.get('equipment_name') or '-',
            'start_text': _time_text(start), 'end_text': _time_text(end),
            'start_hours': (start - origin) / 3600.0 if start is not None and origin is not None else 0.0,
            'end_hours': (end - origin) / 3600.0 if end is not None and origin is not None else 0.0,
            'gantt_label': '{} · {}'.format(plan['name'], record['name']),
            # The window chart stacks an invisible bar of start_hours and a visible bar of this duration: the
            # range (Gantt) chart of PowerFactory 2026 SP1 does not draw the end column.
            'duration_hours': (end - start) / 3600.0 if None not in (start, end) and origin is not None else 0.0,
            # The tabular report prints the duration as text: a number would follow the Windows culture of the export.
            'duration_text': hours_text((end - start) / 3600.0) if None not in (start, end) else '-'})


def _element_view(results):
    """Per element and criterion: the n-1 reference extreme over every case and the (n-1)' extreme and counters per case."""
    view = {}
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        meta = _names(entry)
        prime = stats['level'] == N1_PRIME
        switched = set(stats.get('switched_off_keys') or ())
        elements = set(stats['element_extremes']) | set(stats['element_status'])
        elements |= {element for element, _criterion in stats.get('implicit_unassessed', ())}
        if stats['element_pairs']['failed'] or stats['element_pairs']['missing_time']:
            elements |= set(meta['elements']) - switched
        for element in elements:
            group = _element_group(meta, element)
            for criterion in (('loading',) if group != 'node' else ('voltage_low', 'voltage_high')):
                record = view.setdefault((element, criterion), {
                    'element': element,
                    'criterion': criterion,
                    'group': group,
                    'name': meta['elements'].get(element, element),
                    'grid': meta['grids'].get(element) or '-',
                    'voltage_level': _voltage_level_text(meta, element),
                    'threshold': element_thresholds(meta, element).get(criterion),
                    'reference': None,
                    'cases': {},
                    'statuses': set(),
                    'quality': False,
                })
                extremes = stats['element_extremes'].get(element, {})
                found = extremes.get((criterion, 'reference'))
                if found is not None and (record['reference'] is None or found[0] > record['reference'][0]):
                    record['reference'] = found
                explicit = {status: count for status, count in element_counters(stats, element, criterion).items()
                            if count and status not in ('OK', 'NOT_APPLICABLE')}
                if not prime:
                    explicit = {status: count for status, count in explicit.items() if status in QUALITY_STATUSES}
                record['statuses'] |= {status for status, count in explicit.items() if count}
                record['quality'] |= any(explicit.get(status) for status in QUALITY_STATUSES)
                if prime:
                    record['cases'][case['id']] = {'extreme': extremes.get((criterion, 'scenario')), 'counts': explicit,
                                                   'switched_off': element in switched}
        for element in switched:
            for criterion in CRITERIA:
                record = view.get((element, criterion))
                if record is not None and prime:
                    record['cases'][case['id']] = {'extreme': None, 'counts': {}, 'switched_off': True}
    # An element without a value beyond the recording limits in an examined scenario lies inside them there.
    examined = [case['id'] for _order, case, entry in _n1_cases(results)
                if entry['statistics']['level'] == N1_PRIME and entry['statistics']['coverage']['pairs_examined']]
    for record in view.values():
        for case_id in examined:
            record['cases'].setdefault(case_id, {'extreme': None, 'counts': {}, 'switched_off': False})
    return view


def _conspicuous(record):
    """An element and criterion the detail report lists: a finding, a quality problem, a reference violation or a warning."""
    if record['statuses'] - {'OK'} or record['quality']:
        return True
    sizes = [record['reference']] + [entry['extreme'] for entry in record['cases'].values()]
    if any(found is not None and found[0] > 0 for found in sizes):
        return True
    if record['criterion'] == 'loading':
        warning = loading_warning(record['group'])
        return any(found is not None and found[1] >= warning for found in sizes)
    return False


def _rank(record):
    """Main-report order: NEW/WORSENED first, then absolute violations and quality, then the rest; worst first."""
    group = 0 if record['statuses'] & {'NEW', 'WORSENED'} else 1 if (
        record['statuses'] & {'PRE_EXISTING', 'IMPROVED'} or record['quality'] or
        (record['reference'] is not None and record['reference'][0] > 0)) else 2
    sizes = [found[0] for found in [record['reference']] + [entry['extreme'] for entry in record['cases'].values()]
             if found is not None]
    return (group, -(max(sizes) if sizes else float('-inf')), record['name'].casefold())


def _counter_text(counts):
    parts = ['{} {}'.format(letter, counts[status]) for status, letter in STATUS_LETTERS if counts.get(status)]
    quality = sum(counts.get(status, 0) for status in QUALITY_STATUSES)
    if quality:
        parts.append('Q {}'.format(quality))
    return ' · '.join(parts)


def _extreme_text(criterion, found, with_key=False):
    if found is None:
        return 'inside recording limits'
    text = criterion_value_text(criterion, found[1])
    if with_key:
        text += '\n{} · {}'.format(_time_text(found[2]), element_label(found[3]) if found[3] else '-')
    return text


def _case_cell(record, case_id, with_key=False, counters=True):
    entry = record['cases'].get(case_id)
    if entry is None:
        return 'n/a'
    if entry['switched_off']:
        return 'switched off by the case'
    text = _extreme_text(record['criterion'], entry['extreme'], with_key)
    counted = _counter_text(entry['counts']) if counters else ''
    return text + ('\n' + counted if counted else '')


def _record_violation(record):
    if record['statuses'] & {'NEW', 'WORSENED'}:
        return 1
    return 2 if record['statuses'] & {'PRE_EXISTING', 'IMPROVED'} or record['quality'] or (
        record['reference'] is not None and record['reference'][0] > 0) else 0


def _prime_columns(results):
    return [(case['id'], case['name']) for _order, case, entry in _n1_cases(results) if entry['statistics']['level'] == N1_PRIME]


def _block_rows(payload, table, columns, entries, slots, priority=None):
    """entries (name, ref text, {column id: text}, violation) as blocks of `slots` scenario columns; any number of blocks.

    When the blocks together would exceed MAX_TABLE_ROWS, every block keeps the
    same rows: the most severe by `priority` (one sort key per entry), in their
    order; the cut is named in the model quality, the statistics stay complete.
    """
    blocks = [columns[start:start + slots] for start in range(0, len(columns), slots)] or [[]]
    room = MAX_TABLE_ROWS // len(blocks)
    if len(entries) > room:
        order = sorted(range(len(entries)), key=lambda index: priority[index]) if priority else range(len(entries))
        keep = set(list(order)[:room])
        _table_cut(payload, table, '{} of {} rows in each of the {} scenario block(s), the most severe first'.format(
            room, len(entries), len(blocks)))
        entries = [entry for index, entry in enumerate(entries) if index in keep]
    for number, block in enumerate(blocks, 1):
        for order, (name, ref_text, texts, violation) in enumerate(entries, 1):
            row = {
                'block': number,
                'row_order': order,
                'element_name': name,
                'ref_text': ref_text,
                'col_count': len(block),
                'violation': violation,
            }
            for slot, column in enumerate(block, 1):
                row[case_name_field(slot)] = column[1]
                row[case_text_field(slot)] = texts.get(column[0], 'n/a')
            payload[table].append(row)


def _table_cut(payload, table, text):
    _quality(payload, 'table_limit_' + table, 'Table limit ' + table, 'FAIL',
             'Published: {} (MAX_TABLE_ROWS {}). The register is incomplete in print; every count and statistic includes '
             'the rows left out.'.format(text, MAX_TABLE_ROWS))


def _fair_cut(payload, table, group, priority, limit=None):
    """At most `limit` (default MAX_TABLE_ROWS) rows of `table`, shared between the groups (cases): small groups keep
    everything, the others an equal share of the rest; each group keeps its most severe rows (`priority`), in their
    order."""
    rows = payload[table]
    limit = MAX_TABLE_ROWS if limit is None else max(0, limit)
    if len(rows) <= limit:
        return
    groups = {}
    for row in rows:
        groups.setdefault(group(row), []).append(row)
    remaining, kept = limit, set()
    for position, (_key, members) in enumerate(sorted(groups.items(), key=lambda item: len(item[1]))):
        take = min(len(members), remaining // (len(groups) - position))
        kept.update(id(row) for row in sorted(members, key=priority)[:take])
        remaining -= take
    _table_cut(payload, table, '{} of {} rows, shared between {} group(s), the most severe first'.format(
        len(kept), len(rows), len(groups)))
    payload[table][:] = [row for row in rows if id(row) in kept]


def _critical_elements(payload, results, view, notes):
    """H07: up to 20 lines, 15 transformers and 20 nodes, most critical first; 'shown x of y' from the full count."""
    columns = _prime_columns(results)
    tables = {'line': 'ScriptedCriticalLines', 'transformer': 'ScriptedCriticalTransformers', 'node': 'ScriptedCriticalNodes'}
    for group, limit in MAIN_ELEMENT_LIMITS:
        if group == 'node':
            records = _node_records(view)
        else:
            records = [record for record in view.values() if record['group'] == group and _conspicuous(record)]
        records.sort(key=_rank)
        notes[group] = (min(limit, len(records)), len(records))
        entries = []
        for record in records[:limit]:
            if group == 'node':
                low, high = record['low'], record['high']
                ref_text = '{} / {}'.format(_extreme_text('voltage_low', low['reference'] if low else None).split(' p.u.')[0],
                                            _extreme_text('voltage_high', high['reference'] if high else None))
                texts = {case_id: _node_cell(low, high, case_id) for case_id, _ in columns}
            else:
                ref_text = '{} ({})'.format(_extreme_text(record['criterion'], record['reference']),
                                            criterion_limit_text(record['criterion'], record['threshold']))
                texts = {case_id: _case_cell(record, case_id) for case_id, _ in columns}
            entries.append((record['name'], ref_text, texts, _record_violation(record)))
        _block_rows(payload, tables[group], columns, entries, CASE_SLOTS)


def _node_records(view):
    """Nodes with their low and high voltage records side by side (H07 shows both directions in one row)."""
    nodes = {}
    for (element, criterion), record in view.items():
        if record['group'] != 'node':
            continue
        nodes.setdefault(element, {'low': None, 'high': None})['low' if criterion == 'voltage_low' else 'high'] = record
    merged = []
    for element, pair in nodes.items():
        parts = [part for part in (pair['low'], pair['high']) if part is not None]
        if not any(_conspicuous(part) for part in parts):
            continue
        ranked = min(parts, key=_rank)
        merged.append(dict(ranked, low=pair['low'], high=pair['high'], statuses=set().union(*(p['statuses'] for p in parts)),
                           quality=any(p['quality'] for p in parts)))
    return merged


def _node_cell(low, high, case_id):
    entries = [(record, record['cases'].get(case_id)) for record in (low, high) if record is not None]
    if not any(entry for _, entry in entries):
        return 'n/a'
    if any(entry and entry['switched_off'] for _, entry in entries):
        return 'switched off by the case'
    values, counts = [], {}
    for record, entry in entries:
        if entry is None:
            continue
        values.append(_extreme_text(record['criterion'], entry['extreme']).replace(' p.u.', ''))
        for status, count in entry['counts'].items():
            counts[status] = counts.get(status, 0) + count
    counted = _counter_text(counts)
    return ' / '.join(values) + ' p.u.' * ('inside' not in ' '.join(values)) + ('\n' + counted if counted else '')


def _detail_matrices(payload, results, view):
    """D04-D06b: every conspicuous element, blocks of three scenarios, each extreme with its study time and contingency."""
    columns = _prime_columns(results)
    for table, group, criterion in (('ScriptedDetailLines', 'line', 'loading'),
                                    ('ScriptedDetailTransformers', 'transformer', 'loading'),
                                    ('ScriptedDetailVoltageLow', 'node', 'voltage_low'),
                                    ('ScriptedDetailVoltageHigh', 'node', 'voltage_high')):
        records = [record for record in view.values()
                   if record['group'] == group and record['criterion'] == criterion and _conspicuous(record)]
        records.sort(key=lambda record: (record['grid'].casefold(), record['voltage_level'], record['name'].casefold()))
        entries = []
        for record in records:
            # The name is shortened, not the second line: grid, voltage level and limit stay readable.
            name = '{}\n{}'.format(clip_text(record['name'], MAX_LABEL_LENGTH // 2), ' · '.join(part for part in (
                record['grid'], record['voltage_level'], criterion_limit_text(criterion, record['threshold'])) if part and part != '-'))
            texts = {case_id: _case_cell(record, case_id, with_key=True, counters=False) for case_id, _ in columns}
            entries.append((name, _extreme_text(criterion, record['reference'], with_key=True), texts,
                            _record_violation(record)))
        _block_rows(payload, table, columns, entries, DETAIL_SLOTS, [_rank(record) for record in records])


def _classification(payload, results, view):
    """D07: element x scenario status counters, as text in blocks of three and as full integer counters."""
    columns = _prime_columns(results)
    by_case = {case['id']: (order, case, entry) for order, case, entry in _n1_cases(results)}
    records = sorted((record for record in view.values() if _conspicuous(record)),
                     key=lambda record: (record['group'] != 'line', record['group'] != 'transformer', record['grid'].casefold(),
                                         record['name'].casefold(), record['criterion']))
    entries = []
    for record in records:
        texts = {}
        for case_id, case_name in columns:
            order, case, entry = by_case[case_id]
            cell = record['cases'].get(case_id)
            if cell is None:
                texts[case_id] = 'n/a'
                continue
            if cell['switched_off']:
                texts[case_id] = 'switched off by the case'
                continue
            counters = element_counters(entry['statistics'], record['element'], record['criterion'])
            texts[case_id] = _counter_text(counters) or 'OK only'
        entries.append((record['name'], '{} ({})'.format(CRITERION_LABELS[record['criterion']], CRITERION_UNIT[record['criterion']]),
                        texts, _record_violation(record)))
    _block_rows(payload, 'ScriptedClassificationMatrix', columns, entries, DETAIL_SLOTS, [_rank(record) for record in records])


def _reference_findings(payload, results):
    """H05/D03: n-0 base findings from the QDS REF and n-1 reference findings, thermal and voltage kept apart."""
    rows = []
    reference = find_reference(results)
    if reference is not None:
        for category in ('line', 'transformer', 'voltage'):
            for item, stats in reference['by_category'].get(category, ()):
                if stats is None:
                    continue
                if category == 'voltage':
                    lower, upper = voltage_limits(item)
                    checks = (('voltage_low', stats['min'], lower, stats['time_min']), ('voltage_high', stats['max'], upper, stats['time_max']))
                else:
                    checks = (('loading', stats['max'], loading_limit(category), stats['time_max']),)
                for criterion, value, threshold, moment in checks:
                    size = criterion_violation(criterion, value, threshold)
                    warning = criterion == 'loading' and value >= loading_warning(category)
                    if (size is None or size <= NUMERIC_TOLERANCE) and not warning:
                        continue
                    status = 'VIOLATED' if size is not None and size > NUMERIC_TOLERANCE else 'WARNING'
                    rows.append((LEVEL_N0, criterion, size or 0.0, {
                        'level': LEVEL_N0,
                        'element_name': item['element_name'],
                        'element_type': CATEGORY_TYPES[category],
                        'grid_name': element_grid_name(item.get('object')) or '-',
                        'criterion': CRITERION_LABELS[criterion],
                        'value_text': criterion_value_text(criterion, value),
                        'limit_text': criterion_limit_text(criterion, threshold),
                        'violation_text': violation_amount_text(criterion, size),
                        'time_label': moment or '-',
                        'contingency_name': '-',
                        'status': status,
                        'source_text': reference.get('result_object') or REFERENCE_ID,
                        'violation': 2 if status == 'VIOLATED' else 0,
                    }))
    view = _element_view(results)
    sources = {}
    for _order, _case, entry in _n1_cases(results):
        sources.setdefault('n-1', _source_text(entry, N1_REFERENCE))
    for record in view.values():
        found = record['reference']
        if found is None:
            continue
        criterion = record['criterion']
        warning = criterion == 'loading' and found[1] >= loading_warning(record['group'])
        if found[0] <= NUMERIC_TOLERANCE and not warning:
            continue
        status = 'VIOLATED' if found[0] > NUMERIC_TOLERANCE else 'WARNING'
        rows.append((N1_REFERENCE, criterion, found[0], {
            'level': N1_REFERENCE,
            'element_name': record['name'],
            'element_type': CATEGORY_TYPES[record['group']],
            'grid_name': record['grid'],
            'criterion': CRITERION_LABELS[criterion],
            'value_text': criterion_value_text(criterion, found[1]),
            'limit_text': criterion_limit_text(criterion, record['threshold']),
            'violation_text': violation_amount_text(criterion, found[0]),
            'time_label': _time_text(found[2]),
            'contingency_name': element_label(found[3]) if found[3] else '-',
            'status': status,
            'source_text': sources.get('n-1', '-'),
            'violation': 2 if status == 'VIOLATED' else 0,
        }))
    rows.sort(key=lambda row: (row[0] != LEVEL_N0, CRITERIA.index(row[1]), -row[2], row[3]['element_name'].casefold()))
    ranks, order = {}, 0
    for level, criterion, _size, row in rows:
        key = (level, criterion)
        ranks[key] = ranks.get(key, 0) + 1
        if level != LEVEL_N0 and ranks[key] > MAIN_REFERENCE_ROWS:
            continue  # n-1 reference rows appear only in the main report's top list (the detail report shows n-0, D03)
        order += 1
        row.update(row_order=order, criterion_order=CRITERIA.index(criterion), main_rank=ranks[key] if ranks[key] <= MAIN_REFERENCE_ROWS else 0)
        payload['ScriptedReferenceFindings'].append(row)


def _case_status_counts(payload, results):
    """H06 chart: findings (study time x contingency x element x criterion) per scenario and status."""
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        if stats['level'] != N1_PRIME:
            continue
        events = stats['events']
        payload['ScriptedCaseStatusCounts'].append({
            'case_order': order,
            'case_name': case['name'],
            'new_count': events['NEW'],
            'worsened_count': events['WORSENED'],
            'improved_count': events['IMPROVED'],
            'resolved_count': events['RESOLVED'],
        })


def _contingency_register(payload, results):
    """D08 and the H08 ranking: per scenario and contingency, examined/applicable/failed study times and findings."""
    totals = {}
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        meta = _names(entry)
        outaged = stats.get('contingency_elements') or {}
        rows = []
        for contingency, register in stats['register'].items():
            events = sum(register['events'].values())
            if not (events or register['not_applicable'] or register['failed']):
                continue
            name = meta['contingencies'].get(contingency, element_label(contingency))
            worst = register['worst']
            worst_text = '-'
            if worst is not None:
                _finding, status, element, criterion, moment, violation = worst
                worst_text = '{} {} {} {} at {}'.format(status_text(status), meta['elements'].get(element, element),
                                                        CRITERION_LABELS[criterion].lower(),
                                                        violation_amount_text(criterion, violation), _time_text(moment))
            rows.append((-events, name.casefold(), {
                'case_order': order,
                'case_name': case['name'],
                'level': stats['level'],
                'contingency_name': name,
                'equipment_name': ', '.join(sorted(meta['elements'].get(key, element_label(key)) for key in outaged.get(contingency, ()))) or '-',
                'examined_times': register['examined'],
                'not_applicable_times': register['not_applicable'],
                'failed_times': register['failed'],
                'missing_times': register['missing'],
                'affected_elements': len(register['elements']),
                'critical_times': len(register['critical_times']),
                'new_events': register['events']['NEW'],
                'worsened_events': register['events']['WORSENED'],
                'violation_events': events,
                'worst_text': worst_text,
                'violation': 1 if register['events']['NEW'] + register['events']['WORSENED'] else 2 if events or register['failed'] else 0,
            }))
            if stats['level'] == N1_PRIME or not _prime_columns(results):
                totals[name] = totals.get(name, 0) + events
        for row_order, (_events, _name, row) in enumerate(sorted(rows, key=lambda item: item[:2]), 1):
            row['row_order'] = row_order
            payload['ScriptedContingencyRegister'].append(row)
    ranked = sorted(((count, name) for name, count in totals.items() if count), key=lambda item: (-item[0], item[1].casefold()))
    for rank, (count, name) in enumerate(ranked[:RANKING_ROWS], 1):
        payload['ScriptedContingencyRanking'].append({'rank': rank, 'contingency_name': name, 'finding_count': count})


def _contingency_events(payload, results, notes):
    """H08 top findings per criterion and the D09 selection of single findings with their complete key."""
    main = []
    listed = total = 0
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        meta = _names(entry)
        source = _source_text(entry, stats['level'] if stats['level'] == N1_PRIME else N1_REFERENCE)
        listed += len(stats['events_top'])
        total += stats['events_listed']
        for row_order, event in enumerate(stats['events_top'], 1):
            criterion = event['criterion']
            row = {
                'case_order': order,
                'case_name': case['name'],
                'row_order': row_order,
                'level': stats['level'],
                'time_label': _time_text(event['time']),
                'contingency_name': meta['contingencies'].get(event['contingency'], event['contingency']),
                'phase': event['phase'],
                'element_name': meta['elements'].get(event['element'], event['element']),
                'element_type': _element_type(meta, event['element']),
                'criterion': CRITERION_LABELS[criterion],
                'criterion_order': CRITERIA.index(criterion),
                'unit': event['unit'],
                'reference_text': criterion_value_text(criterion, event['reference_value']) if event['reference_value'] is not None else 'inside recording limits',
                'scenario_text': criterion_value_text(criterion, event['scenario_value']) if event['scenario_value'] is not None else 'inside recording limits',
                'limit_text': criterion_limit_text(criterion, event['threshold']),
                'violation_text': violation_amount_text(criterion, event['violation']),
                'change_text': change_amount_text(criterion, event['change']),
                'status': status_text(event['status']),
                'source_text': source,
                'main_rank': 0,
                'violation': status_violation(event['status']),
            }
            payload['ScriptedContingencyEvents'].append(row)
            main.append(row)
    ranks = {}
    for row in sorted(main, key=lambda row: (row['criterion_order'], STATUS_RANK[row['status'].replace('-', '_')],
                                             -(_amount(row['violation_text'])), row['case_order'], row['row_order'])):
        ranks[row['criterion_order']] = ranks.get(row['criterion_order'], 0) + 1
        if ranks[row['criterion_order']] <= MAIN_EVENTS_PER_CRITERION:
            row['main_rank'] = ranks[row['criterion_order']]
    notes['events'] = (listed, total)


def _amount(text):
    try:
        return float(text.split()[0])
    except (ValueError, IndexError):
        return 0.0


def _episodes(payload, results):
    """D10: every critical episode (consecutive examined study times with the same finding)."""
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        meta = _names(entry)
        source = _source_text(entry, N1_PRIME if stats['level'] == N1_PRIME else N1_REFERENCE)
        for row_order, episode in enumerate(stats['episode_list'], 1):
            criterion = episode['criterion']
            payload['ScriptedContingencyEpisodes'].append({
                'case_order': order,
                'case_name': case['name'],
                'row_order': row_order,
                'level': stats['level'],
                'contingency_name': meta['contingencies'].get(episode['contingency'], episode['contingency']),
                'element_name': meta['elements'].get(episode['element'], episode['element']),
                'element_type': _element_type(meta, episode['element']),
                'criterion': CRITERION_LABELS[criterion],
                'phase': episode['phase'],
                'status': status_text(episode['status']),
                'first_text': _time_text(episode['first']),
                'last_text': _time_text(episode['last']),
                'points': episode['points'],
                'peak_text': violation_amount_text(criterion, episode['peak']),
                'peak_time': _time_text(episode['peak_time']),
                'source_text': source,
                'violation': status_violation(episode['status']),
            })


def _quality_register(payload, results):
    """D11: every quality status with cause and scope, grouped per cause and contingency; cases not evaluated as a whole."""
    order = 0
    for case_order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        meta = _names(entry)
        grouped = {}
        for item in stats['quality']:
            key = (item['status'], item['cause'], item['contingency'])
            found = grouped.setdefault(key, {'times': set(), 'cells': 0})
            found['times'].add(item['time'])
            found['cells'] += item['cells']
        for (status, cause, contingency), found in sorted(grouped.items(), key=lambda entry: (STATUS_RANK[entry[0][0]], entry[0][1], entry[0][2])):
            order += 1
            times = sorted(found['times'], key=lambda value: (value is None, value))
            payload['ScriptedQualityRegister'].append({
                'row_order': order,
                'case_order': case_order,
                'case_name': case['name'],
                'level': stats['level'],
                'status': status_text(status),
                'cause': cause,
                'contingency_name': 'every contingency' if contingency == '*' else meta['contingencies'].get(contingency, contingency),
                'time_text': '{} to {} ({})'.format(_time_text(times[0]), _time_text(times[-1]), _count_text(len(times), 'study time'))
                if times else '-',
                'cells': found['cells'],
                'violation': 0 if status == 'NOT_APPLICABLE' else 2,
            })
    for case_order, case, entry in _n1_failed(results):
        order += 1
        payload['ScriptedQualityRegister'].append({
            'row_order': order,
            'case_order': case_order,
            'case_name': case['name'],
            'level': entry.get('kind') or N1_REFERENCE,
            'status': 'NOT-EVALUATED',
            'cause': entry.get('reason') or 'not evaluated',
            'contingency_name': 'every contingency',
            'time_text': 'every study time of the case',
            'cells': 0,
            'violation': 2,
        })
    for case_order, case in planning_results(results):
        if case['status'] != CONVERGED:
            order += 1
            payload['ScriptedQualityRegister'].append({
                'row_order': order, 'case_order': case_order, 'case_name': case['name'], 'level': LEVEL_N0,
                'status': 'FAILED', 'cause': case.get('message') or 'no QDS result', 'contingency_name': '-',
                'time_text': 'every time step of the case', 'cells': 0, 'violation': 2})


def _time_criticality(payload, results, notes):
    """H09: distinct critical elements per actual study time; n-1 when the contingency analysis ran, otherwise n-0.

    n-1: the n-1 reference and (n-1)' over every scenario, per scenario E =
    critical elements, C = critical contingencies, at every assessed study
    time. n-0 (no n-1 in the run): Reference and every case over the QDS time
    steps; the table lists the steps where a case changes the critical
    elements against Reference, the chart the whole period.
    """
    if _n1_cases(results):
        _n1_time_criticality(payload, results, notes)
    else:
        _n0_time_criticality(payload, results, notes)


def _n1_time_criticality(payload, results, notes):
    columns = _prime_columns(results)
    per_time = {}
    for order, case, entry in _n1_cases(results):
        stats = entry['statistics']
        prime = stats['level'] == N1_PRIME
        for row in stats['time_criticality']:
            found = per_time.setdefault(row['time'], {'reference': set(), 'scenario': set(), 'caused': set(), 'cases': {}})
            found['reference'] |= row['reference_set'] if prime else row['critical_set']
            if prime:
                found['scenario'] |= row['critical_set']
                found['caused'] |= row['caused_set']
                found['cases'][case['id']] = row
    entries = []
    for moment in sorted(per_time):
        found = per_time[moment]
        payload['ScriptedTimeCriticality'].append({
            'time_label': _time_text(moment), 'timestamp': float(moment), 'chart_title': 'Distinct critical elements per study time',
            'unit': 'elements', series_name_field(0): 'n-1 reference', series_value_field(0): float(len(found['reference'])),
            series_name_field(1): "(n-1)' all scenarios", series_value_field(1): float(len(found['scenario']))})
        texts = {}
        for case_id, _name in columns:
            row = found['cases'].get(case_id)
            texts[case_id] = ('E {} · C {}'.format(row['critical_elements'], row['critical_contingencies'])
                              if row is not None else 'not assessed')
        entries.append((_time_text(moment), str(len(found['reference'])), texts,
                        1 if found['caused'] else 2 if found['scenario'] or found['reference'] else 0))
    _block_rows(payload, 'ScriptedTimeMatrix', columns, entries, CASE_SLOTS)
    notes['times'] = len(per_time)


def _n0_time_criticality(payload, results, notes):
    reference = find_reference(results)
    cases = outage_cases(results)
    if reference is None or not reference.get('labels'):
        notes['times'] = 0
        return
    # Kept before the value arrays were released; computed here when they are still in memory.
    steps = {case['id']: case['critical_steps'] if 'critical_steps' in case else critical_steps(case)
             for case in [reference] + cases}
    labels, hours = reference['labels'], reference.get('hours') or []
    count = len(labels)

    def union(row):
        found = set()
        for case in cases:
            found |= steps[case['id']].get(row, set())
        return found
    # The chart: the whole period on the plot grid; each point the largest count since the previous point.
    previous = -1
    for row in sample_rows(count):
        bucket = range(previous + 1, row + 1)
        previous = row
        payload['ScriptedTimeCriticality'].append({
            'time_label': labels[row], 'timestamp': float(hours[row] * 3600.0 if row < len(hours) else row),
            'chart_title': 'Distinct critical elements per QDS time step (n-0)', 'unit': 'elements',
            series_name_field(0): 'Reference (n-0)', series_value_field(0): float(max(len(steps[REFERENCE_ID].get(r, ())) for r in bucket)),
            series_name_field(1): 'all cases (n-0)', series_value_field(1): float(max(len(union(r)) for r in bucket))})
    # The table: every time step where a case has other critical elements than Reference.
    columns = [(case['id'], case['name']) for case in cases]
    entries = []
    for row in range(count):
        ref = steps[REFERENCE_ID].get(row, set())
        changed = [case for case in cases if steps[case['id']].get(row, set()) != ref]
        if not changed:
            continue
        caused = any(steps[case['id']].get(row, set()) - ref for case in cases)
        texts = {case['id']: 'E {}'.format(len(steps[case['id']].get(row, ()))) for case in cases}
        entries.append((labels[row], str(len(ref)), texts, 1 if caused else 2))
    _block_rows(payload, 'ScriptedTimeMatrix', columns, entries, CASE_SLOTS)
    notes['times'] = count


def _assessment_settings(payload, request=None):
    """H10/D12: every setting of the run with its value, unit, origin and whether it is applied.

    Without n-1 in the run the n-1 filters are not used, and the read-only settings of the contingency analysis
    are one row instead of one row each.
    """
    snapshot = settings_snapshot(active_overrides())
    n1 = N1_REFERENCE in ((request or {}).get('assessments') or ())
    order = 0
    skipped = False
    for setting in SETTINGS:
        key = setting['key']
        if key not in snapshot['values']:
            if not n1:
                skipped = True
                continue
            value, origin, status = NOT_VERIFIED, setting['source'], 'not applied (' + NOT_VERIFIED + ')'
        else:
            value, origin = setting_text(key, snapshot['values'][key]), snapshot['sources'][key]
            if not n1 and 'n-0' not in setting['applies']:
                status = 'not used: n-1 not calculated'
            else:
                status = ('applied' if setting['category'] != CATEGORY_CALCULATION else 'applied to the n-1 run')
        order += 1
        payload['ScriptedAssessmentSettings'].append({
            'row_order': order, 'section': setting['section'], 'setting_key': key, 'label': setting['label'],
            'value_text': value, 'unit': setting.get('unit') or '-', 'origin': origin, 'status': status})
    if skipped:
        payload['ScriptedAssessmentSettings'].append({
            'row_order': order + 1, 'section': 'Contingency analysis', 'setting_key': 'contingency_analysis',
            'label': 'Settings of the contingency analysis', 'value_text': 'n-1 not calculated in this run', 'unit': '-',
            'origin': SOURCE_POWERFACTORY, 'status': 'not used'})


def _result_provenance(payload, results):
    """H10/D12: every result object the report rests on, with its PowerFactory path where it is known."""
    order = 0
    for result in results:
        order += 1
        payload['ScriptedResultProvenance'].append({
            'row_order': order,
            'level': LEVEL_N0,
            'case_name': _result_name(result),
            'object_name': result.get('result_object') or '-',
            'object_path': result.get('result_path') or '-',
            'content_text': '{} QDS time steps'.format(len(result.get('labels') or ())),
            'status': result['status'],
        })
    for _order, case, entry in _n1_cases(results):
        for kind, obj in entry.get('result_objects') or ():
            order += 1
            payload['ScriptedResultProvenance'].append({
                'row_order': order,
                'level': kind,
                'case_name': case['name'],
                'object_name': object_name(obj) if obj is not None else 'read at once (not kept)',
                'object_path': object_key(obj) if obj is not None else '-',
                'content_text': '{} study times requested'.format(len(entry.get('requested_times') or ())),
                'status': 'EVALUATED',
            })


# ---------------------------------------------------------------------------
# n-0 violation episodes (tabular report)
# ---------------------------------------------------------------------------
EPISODE_TYPES = {'line': 'Line', 'transformer': 'Transformer', 'voltage': 'Node'}
CRITERION_DEENERGIZED = 'de-energised'


def _episode_criterion(item, status, value):
    """'loading', 'voltage low', 'voltage high' or 'de-energised' of one finding step."""
    if item['category'] in LOADING_CATEGORIES:
        return 'loading'
    if status == STATUS_DEENERGIZED or value is None:
        return CRITERION_DEENERGIZED
    lower, _upper = voltage_limits(item)
    return 'voltage low' if value < lower else 'voltage high'


def build_episodes(item, findings, steps):
    """Episodes of one element from its finding steps [(row, status, value, ref value)] in row order.

    An episode is a run of directly consecutive rows with the same criterion; a row without a finding, without a
    value or outside the assessed rows ends it. Peak: the highest value (loading, voltage high) or the lowest
    (voltage low) and the reference at that row; status: the most severe step status; hours: the steps' durations.
    """
    episodes, current = [], None
    for row, status, value, ref in findings:
        criterion = _episode_criterion(item, status, value)
        if current is None or current['criterion'] != criterion or row != current['end_row'] + 1:
            current = {'criterion': criterion, 'start_row': row, 'end_row': row, 'peak_row': row, 'peak': value,
                       'ref': ref, 'statuses': [], 'hours': 0.0}
            episodes.append(current)
        current['end_row'] = row
        current['hours'] += steps[row]
        current['statuses'].append(status)
        if value is not None and (current['peak'] is None or (
                value < current['peak'] if criterion == 'voltage low' else value > current['peak'])):
            current.update(peak=value, peak_row=row, ref=ref)
    for episode in episodes:
        episode['status'] = _worst_status(episode.pop('statuses'))
    return episodes


def reference_episodes(reference):
    """Episodes of REF over its whole period, status EXCEEDED; kept as reference['episodes'] = [(item, episode)].

    Called right after REF is evaluated, while its values are still there.
    """
    steps = row_steps(reference['hours']) if reference.get('hours') else []
    found = []
    for item in reference['item_by_key'].values():
        values = item.get('values')
        if values is None:
            continue
        measure = excess_function(item)
        findings = []
        for row in range(len(steps)):
            value = array_value(values, row)
            if value is not None and measure(value) > 0:
                findings.append((row, STATUS_EXCEEDED, value, None))
        found.extend((item, episode) for episode in build_episodes(item, findings, steps))
    reference['episodes'] = found


def _time_after(result, row, steps):
    """The time a row's step ends: the next row's label, after the last row its own time plus its step."""
    labels = result['labels']
    if row + 1 < len(labels):
        return labels[row + 1]
    moment = result['hours'][row] + steps[row]
    return format_absolute_time(moment) if result.get('absolute') else format_clock(moment)


def _episode_value_text(item, value):
    if value is None:
        return ''
    return loading_text(value) if item['category'] in LOADING_CATEGORIES else '{:.3f} p.u.'.format(value)


def _episode_delta_text(item, value, ref):
    if value is None or ref is None:
        return ''
    return delta_text(value - ref) if item['category'] in LOADING_CATEGORIES else '{:+.3f} p.u.'.format(value - ref)


def _episode_severity(item_episode):
    """(status rank, peak) of one episode: the smaller, the more severe."""
    _item, episode = item_episode
    peak = episode['peak']
    rank = STATUS_PRECEDENCE.index(episode['status']) if episode['status'] in STATUS_PRECEDENCE else len(STATUS_PRECEDENCE)
    return rank, 0.0 if peak is None else peak if episode['criterion'] == 'voltage low' else -peak


def _ordered_episodes(found):
    """Elements by their most severe episode, then name; the episodes of one element in time order."""
    by_element = {}
    for item_episode in found:
        by_element.setdefault((item_episode[0]['category'], item_episode[0]['key']), []).append(item_episode)
    elements = sorted(by_element.values(), key=lambda episodes: (min(_episode_severity(entry) for entry in episodes),
                                                                  episodes[0][0]['element_name'].casefold()))
    return [entry for episodes in elements for entry in sorted(episodes, key=lambda entry: entry[1]['start_row'])]


def _episode_row(case_order, result, item, episode, steps, is_reference):
    status = episode['status']
    return {
        'case_order': case_order, 'row_kind': 'episode', 'case_name': '',
        'element_name': item['element_name'], 'location_text': item.get('location') or '-',
        'element_type': EPISODE_TYPES.get(item['category'], item['category']), 'criterion': episode['criterion'],
        'start_text': result['labels'][episode['start_row']], 'end_text': _time_after(result, episode['end_row'], steps),
        'duration_text': hours_text(episode['hours']),
        'peak_text': _episode_value_text(item, episode['peak']) or 'no voltage',
        'peak_time': result['labels'][episode['peak_row']],
        'reference_text': '' if is_reference else _episode_value_text(item, episode['ref']),
        'delta_text': '' if is_reference else _episode_delta_text(item, episode['peak'], episode['ref']),
        'status': status,
        'violation': 2 if is_reference or status not in CAUSED_STATUSES else 1,
    }


def _n0_episodes(payload, results):
    """ScriptedEpisodes: REF, then every calculated case; a case row ('ID · name') before the episodes of each.

    Only sections with an episode are written. More than MAX_TABLE_ROWS rows are cut fairly between the sections,
    each keeping its most severe episodes; the case rows always stay.
    """
    sections = []
    reference = find_reference(results)
    if reference is not None and reference.get('episodes'):
        sections.append((reference, _ordered_episodes(reference['episodes']), True))
    for case in outage_cases(results):
        found = [(record['item'], episode) for records in (case.get('comparison') or {}).values()
                 for record in records for episode in record.get('episodes') or ()]
        if found:
            sections.append((case, _ordered_episodes(found), False))
    rows = []
    for case_order, (result, found, is_reference) in enumerate(sections, 0 if reference is not None else 1):
        steps = row_steps(result['hours']) if result.get('hours') else []
        order = 0 if is_reference else case_order
        rows.extend(dict(_episode_row(order, result, item, episode, steps, is_reference), rank=rank)
                    for rank, (item, episode) in enumerate(found))
    names = {(0 if is_reference else case_order): '{} \u00b7 {}'.format(result['id'], _result_name(result))
             for case_order, (result, _found, is_reference) in enumerate(sections, 0 if reference is not None else 1)}
    payload['ScriptedEpisodes'][:] = rows
    if len(rows) + len(names) > MAX_TABLE_ROWS:
        _fair_cut(payload, 'ScriptedEpisodes', lambda row: row['case_order'], lambda row: row['rank'],
                  limit=MAX_TABLE_ROWS - len(names))
    kept = payload['ScriptedEpisodes']
    table, seen = [], set()
    for row in kept:
        if row['case_order'] not in seen:
            seen.add(row['case_order'])
            table.append(dict({field: '' for field in row}, case_order=row['case_order'], row_kind='case',
                              case_name=names[row['case_order']], violation=0))
        table.append(row)
    for position, row in enumerate(table, 1):
        row.pop('rank', None)
        row['row_order'] = position
    payload['ScriptedEpisodes'][:] = table


# ---------------------------------------------------------------------------
# Case summary (tabular report): every fact about a case in one row
# ---------------------------------------------------------------------------
def _status_counts_text(statuses):
    """'2 new · 1 pre-existing' from the element statuses of one category; 'none' without a finding."""
    groups = (('new', (STATUS_NEW,)), ('exceeded', (STATUS_EXCEEDED,)), ('worsened', (STATUS_WORSENED,)),
              ('pre-existing', (STATUS_PREEXISTING, STATUS_IMPROVED)), ('de-energised', (STATUS_DEENERGIZED,)))
    parts = ['{} {}'.format(sum(1 for status in statuses if status in members), label)
             for label, members in groups if any(status in members for status in statuses)]
    return ' \u00b7 '.join(parts) or 'none'


def _summary_row(case_order, case_id, case_name, assessment, reason='', violation=0):
    row = {field: '' for field, _ in dict(TABLES)['ScriptedCaseSummary']}
    row.update(case_order=case_order, case_id=case_id, case_name=case_name, assessment=assessment,
               assessment_reason=reason, violation=violation)
    return row


def _voltage_range_text(low, high):
    return '-' if low is None or high is None else '{:.3f} - {:.3f} p.u.'.format(low, high)


def _case_summary(payload, results, request):
    """ScriptedCaseSummary: REF first, then every planning case in its order, also those not calculated."""
    table = payload['ScriptedCaseSummary']
    reference = find_reference(results)
    if reference is not None:
        loading = [(item, stats) for category in LOADING_CATEGORIES for item, stats in reference['by_category'][category]
                   if stats.get('max') is not None]
        top = max(loading, key=lambda entry: (entry[1]['max'], entry[0]['element_name']), default=None)
        voltages = [stats for _, stats in reference['by_category']['voltage']]
        row = _summary_row(0, REFERENCE_ID, _result_name(reference), 'BASELINE')
        row.update(
            max_loading_text=loading_text(top[1]['max']) if top else '-',
            max_loading_element=top[0]['element_name'] if top else '-',
            max_loading_location=(top[0].get('location') or '-') if top else '-',
            max_loading_time=top[1].get('time_max') or '-' if top else '-',
            lines_text=_status_counts_text([STATUS_EXCEEDED for item, stats in reference['by_category']['line']
                                            if is_critical(item, stats)]),
            transformers_text=_status_counts_text([STATUS_EXCEEDED for item, stats in reference['by_category']['transformer']
                                                   if is_critical(item, stats)]),
            nodes_text=_status_counts_text([STATUS_EXCEEDED for item, stats in reference['by_category']['voltage']
                                            if is_critical(item, stats)]),
            voltage_range_text=_voltage_range_text(
                min((stats['min'] for stats in voltages if stats.get('min') is not None), default=None),
                max((stats['max'] for stats in voltages if stats.get('max') is not None), default=None)),
            coverage_text='whole period')
        table.append(row)
    by_id = {result['id']: result for result in results}
    for case_order, plan in enumerate(request.get('cases') or (), 1):
        result = by_id.get(plan['id'])
        if plan['status'] != PLAN_READY or result is None:
            table.append(_summary_row(case_order, plan['id'], plan['name'],
                                      ASSESSMENT_SKIPPED if plan['status'] == PLAN_NOT_SIMULATED else ASSESSMENT_NOT_EVALUATED,
                                      plan.get('reason') or ''))
            continue
        if result['status'] != CONVERGED:
            table.append(_summary_row(case_order, plan['id'], plan['name'],
                                      ASSESSMENT_SKIPPED if result['status'] == CASE_N0_SKIPPED else ASSESSMENT_NOT_EVALUATED,
                                      result.get('message') or ''))
            continue
        verdict = judged(results, result)
        if verdict is None:
            table.append(_summary_row(case_order, plan['id'], plan['name'], ASSESSMENT_NO_DATA,
                                      'No result rows fall inside the outage windows of this case.'))
            continue
        row = _summary_row(case_order, plan['id'], plan['name'], verdict['assessment'], violation=verdict['violation'])
        counts = {category: _status_counts_text([limit_status(record) for record in paired(results, category, result, True)])
                  for category in ('line', 'transformer', 'voltage')}
        row.update(
            max_loading_text=loading_text(verdict['max_loading']),
            max_loading_element=verdict['max_loading_element'] or '-',
            max_loading_location=verdict.get('max_loading_location') or '-',
            max_loading_time=verdict['max_loading_time'] or '-',
            # An increase within the change tolerance is no increase: '-' instead of '+0.0 pp' on some element.
            **(dict(coincident_delta_text=delta_text(verdict['delta']),
                    coincident_delta_element=verdict['delta_element'] or '-',
                    coincident_delta_time=verdict['delta_time'] or '-')
               if verdict['delta'] is not None and verdict['delta'] > change_tolerance('line') else
               dict(coincident_delta_text='-', coincident_delta_element='', coincident_delta_time='')),
            maxima_difference_text=delta_text(verdict['maxima_difference']),
            lines_text=counts['line'], transformers_text=counts['transformer'], nodes_text=counts['voltage'],
            violation_hours_text=hours_text(verdict['caused_hours'] or 0.0),
            voltage_range_text=_voltage_range_text(verdict['min_voltage'], verdict['max_voltage']),
            coverage_text=percent_text(verdict['coverage']) if verdict['coverage'] is not None else 'whole axis')
        table.append(row)


def _reporting_tables(payload, results, request):
    """Every contract 7.0 table built from the reporting core; returns the notes for ScriptedReportMeta."""
    notes = {}
    _case_statistics(payload, results, request)
    _coverage(payload, results)
    _scope(payload, results)
    _outage_windows(payload, request)
    view = _element_view(results)
    _critical_elements(payload, results, view, notes)
    _detail_matrices(payload, results, view)
    _classification(payload, results, view)
    _reference_findings(payload, results)
    _case_status_counts(payload, results)
    _contingency_register(payload, results)
    _contingency_events(payload, results, notes)
    _episodes(payload, results)
    _quality_register(payload, results)
    _time_criticality(payload, results, notes)
    _assessment_settings(payload, request)
    _result_provenance(payload, results)
    # Long registers are cut fairly between the cases, never by case order; the statistics above stay complete.
    def by_case(row):
        return row['case_order']

    def severity(row):
        return (STATUS_RANK.get(row['status'].replace('-', '_'), len(STATUS_RANK)),
                -_amount(row.get('peak_text') or row.get('violation_text') or '0'), row['row_order'])

    _fair_cut(payload, 'ScriptedContingencyEpisodes', by_case, severity)
    _fair_cut(payload, 'ScriptedContingencyEvents', by_case, lambda row: row['row_order'])
    _fair_cut(payload, 'ScriptedContingencyRegister', by_case, lambda row: row['row_order'])
    _fair_cut(payload, 'ScriptedQualityRegister', by_case, lambda row: row['row_order'])
    _fair_cut(payload, 'ScriptedReferenceFindings', lambda row: (row['level'], row['criterion']), lambda row: row['row_order'])
    return notes


def critical_note(notes):
    parts = []
    for group, singular, plural in (('line', 'line', 'lines'), ('transformer', 'transformer', 'transformers'), ('node', 'node', 'nodes')):
        shown, total = notes.get(group, (0, 0))
        parts.append('{} of {} {}'.format(shown, total, singular if total == 1 else plural))
    return ('Shown: ' + ', '.join(parts) + ' (conspicuous elements, most critical first; the counts come from the complete '
            'evaluation, the detail report lists every one).')


def events_note(notes):
    listed, total = notes.get('events', (0, 0))
    return ('Top findings per criterion across every scenario. The detail report lists {} of {} critical single findings '
            '(a prioritised selection per scenario); every count comes from the complete evaluation.'.format(listed, total))


def overall_text(payload):
    """H02: what the statistics say, without a security release."""
    rows = [row for row in payload['ScriptedCaseStatistics'] if row['level'] == N1_PRIME and row['assessment'] != ASSESSMENT_NOT_EVALUATED]
    failed = [row['case_name'] for row in payload['ScriptedCaseStatistics']
              if row['assessment'] == ASSESSMENT_NOT_EVALUATED and row['level'] != LEVEL_N0]
    failed_n0 = [row['case_name'] for row in payload['ScriptedCaseStatistics']
                 if row['assessment'] == ASSESSMENT_NOT_EVALUATED and row['level'] == LEVEL_N0]
    missing = ''
    if failed_n0:
        missing += 'The QDS of {} case(s) could not be evaluated: {}. '.format(len(failed_n0), clip_text(', '.join(failed_n0), 200))
    if failed:
        missing += 'The contingency analysis of {} case(s) was requested but could not be evaluated: {}. '.format(
            len(failed), clip_text(', '.join(failed), 200))
    if not rows:
        return (missing + ('No (n-1)\' scenario could be assessed; there is no n-1 result to rely on. ' if failed else
                           'No (n-1)\' scenario was assessed in this run; the n-0 chapters compare the planning cases with Reference. ')
                + 'This pre-assessment is no release and no proof of n-1 security.')
    caused = [row['case_name'] for row in rows if row['new_events'] or row['worsened_events']]
    incomplete = [row['case_name'] for row in rows if row['assessment'] == 'INCOMPLETE COVERAGE']
    text = '{} scenario(s) assessed against the n-1 reference. '.format(len(rows))
    text += ('NEW or WORSENED findings in: {}. '.format(clip_text(', '.join(caused), 200)) if caused
             else 'No scenario adds or worsens a violation in the assessed study times. ')
    if incomplete:
        text += 'Incomplete evaluation in: {}; their results are no clearance. '.format(clip_text(', '.join(incomplete), 200))
    return text + missing + 'This pre-assessment is no release and no proof of n-1 security.'


def empty_tables(payload):
    """',Table,Table,' of every table without rows: the templates show their empty-state notes by it."""
    return ',' + ','.join(name for name, _ in TABLES if not payload.get(name)) + ','


def n1_meta_text(results):
    """What the n-1 chapter shows, for the report; ('1' or '0', text)."""
    kinds = {case['n1'].get('kind') for case in outage_cases(results) if case.get('n1', {}).get('status') == 'EVALUATED'}
    if not kinds:
        assessed = any(case.get('n1') for _order, case in planning_results(results))
        return '0', ('n-1 was requested but could not be evaluated; see the quality register and the model quality page.'
                     if assessed else 'n-1 was not assessed in this run (tick n-1 in the case manager).')
    return '1', ("Contingency analysis with one contingency per branch element of the n-1 grids, at the {} inside "
                 "each case's outage windows. ".format(n1_steps_label())
                 + ("(n-1)' (with the case's planned outages) is classified against n-1 (without them) per study time, "
                    "contingency and element; an element counts with its worst result. " if N1_PRIME in kinds else
                    "Only the n-1 reference was calculated: its violations are shown as PRE-EXISTING. ")
                 + n1_filter_text() + '.')


def _enforce_table_limits(payload):
    for name in sorted(payload):
        if name == 'ScriptedModelQuality':
            continue
        rows = payload[name]
        limit = MAX_TABLE_ROWS
        if len(rows) <= limit:
            continue
        total = len(rows)
        del rows[limit:]
        _quality(payload, 'table_limit_' + name, 'Table limit ' + name, 'FAIL',
                 '{} rows generated, {} published. The report is incomplete; reduce the number of cases or the model scope (MAX_TABLE_ROWS).'.format(total, limit))



def coverage_statement(results, request):
    start_end = ''
    reference = find_reference(results)
    if reference is not None and reference['labels']:
        start_end = ' ({})'.format(period_text(reference['labels'][0], reference['labels'][-1]))
    return ('Statement A, effect of the planned outages: each case is compared with Reference inside its outage windows and wherever it '
            'differs from it; a case with results for less than its outage time is never reported free of violations. '
            'Statement B, absolute network state over the simulated period{}: only Reference describes it. A case that adds no '
            'violation does not prove the network permissible over the whole period.'.format(start_end))



def build_cases_payload(study_case, results, project_name, result_name, request, generated_by, run_mode):
    payload = empty_payload()
    request = request or {}
    enforce_common_time_axis(results)
    ok = converged(results)
    labels = ok[0]['labels'] if ok else results[0]['labels'] if results else []
    plot_times = ok[0]['plot_times'] if ok else []
    start = labels[0] if labels else ''
    end = labels[-1] if labels else ''
    time_step = ''
    if len(plot_times) >= 2:
        time_step = format_time_step(plot_times[1] - plot_times[0])
    reference = find_reference(results)
    cases = outage_cases(results)
    payload['ScriptedReportMeta'].append({
        'run_id': request.get('run_id') or '-',
        'study_name': object_name(study_case),
        'study_description': object_description(study_case),
        'model_name': project_name,
        'model_version': 'PowerFactory 2026',
        'simulation_start': start,
        'simulation_end': end,
        'simulation_time_step': time_step or 'ElmRes row interval',
        'generation_date': datetime.now().astimezone().strftime('%Y-%m-%d %H:%M'),
        'generated_by': generated_by,
        'run_mode': run_mode,
        'template_name': TEMPLATE_NAME,
        'template_version': TEMPLATE_VERSION,
        'data_contract_version': DATA_CONTRACT_VERSION,
        'result_name': result_name,
        'assessment_scope': '{} planning case(s); reference: {}; {}'.format(len(request.get('cases') or ()), reference['name'] if reference else 'none', grid_scope_text()),
        'assessment_status': 'PRE-ASSESSMENT - NOT AN OPERATIONAL RELEASE',
        'voltage_limits': voltage_limits_text(),
        'has_cases': '1' if cases else '0',
        'case_source_text': request.get('source_text') or 'not stated',
        'reference_text': _reference_text(request),
        'qds_mode_text': qds_mode_text(request),
        'coverage_statement': coverage_statement(results, request),
        'has_contingency': n1_meta_text(results)[0],
        'contingency_text': n1_meta_text(results)[1],
    })
    _case_rows(payload, results, request)
    records = request.get('records') or []
    used = {record['key'] for plan in request.get('cases') or () for record in plan['members']}
    _quality(payload, 'planned_outages', 'Planned outages', 'PASS' if used else 'WARNING',
             '{} found; {} assigned to a planning case; {} not calculated.'.format(len(records), len(used), len(records) - len(used)))
    _model_quality(payload, results, request)
    _case_metrics(payload, results)
    _pies(payload, results)
    _case_counts(payload, results)
    _line_bars(payload, results)
    _case_comparison(payload, results)
    _calculation_runs(payload, results, request)
    _top_lines_by_case(payload, results)
    _loading_appendix(payload, results, 'line', 'ScriptedAppendixLine')
    _loading_appendix(payload, results, 'transformer', 'ScriptedAppendixTransformer')
    _voltage_appendix(payload, results)
    notes = _reporting_tables(payload, results, request)
    _case_summary(payload, results, request)
    _n0_episodes(payload, results)
    meta = payload['ScriptedReportMeta'][0]
    meta.update(overall_text=overall_text(payload), critical_note=critical_note(notes), events_note=events_note(notes))
    _enforce_table_limits(payload)
    meta['empty_tables'] = empty_tables(payload)
    return payload



def coerce_value(value, kind, where, field=None):
    if value is None:
        return None
    if kind == 'string':
        return clip_text(value, text_limit(field) if field else MAX_TEXT_LENGTH)
    if type(value) is bool:
        raise ValueError(where + ': boolean is not a numeric value')
    if kind == 'integer':
        numeric = finite_number(value)
        if numeric is None or not numeric.is_integer():
            raise ValueError(where + ': invalid integer ' + repr(value))
        result = int(numeric)
        if not -2 ** 31 <= result < 2 ** 31:
            raise ValueError(where + ': integer outside 32-bit range')
        return result
    if kind == 'number':
        result = finite_number(value)
        if result is None:
            raise ValueError(where + ': invalid finite number ' + repr(value))
        return result
    raise ValueError(where + ': unsupported type ' + repr(kind))



def api_error_code(value):
    if value is None:
        return None
    if isinstance(value, (tuple, list)):
        value = value[0] if value else None
    code = finite_number(value)
    if code is None or code == 0.0:
        return None
    return code


# ---------------------------------------------------------------------------
# Report validation and PowerFactory publication
# ---------------------------------------------------------------------------


def validate_payload(payload):
    expected = {name for name, _ in TABLES}
    if set(payload) != expected:
        raise ValueError('Internal table declaration and payload do not match.')
    if set(REQUIRED_FIELDS) != expected:
        raise ValueError('Required-field declaration does not cover all tables.')
    for name, fields in TABLES:
        rows = payload[name]
        if not isinstance(rows, list):
            raise ValueError(name + ': rows must be a list')
        if name == 'ScriptedReportMeta' and len(rows) != 1:
            raise ValueError(name + ': exactly one row is required')
        field_names = {field for field, _ in fields} | set(UNPUBLISHED_FIELDS.get(name, ()))
        for index, row in enumerate(rows):
            unknown = set(row) - field_names
            if unknown:
                raise ValueError(name + ': unknown fields ' + repr(sorted(unknown)))
            required = REQUIRED_FIELDS[name]
            for field, kind in fields:
                where = '{} row {}.{}'.format(name, index, field)
                if field in row and row[field] is not None:
                    row[field] = coerce_value(row[field], kind, where, field)
                if field not in required:
                    continue
                value = row.get(field)
                if value is None:
                    raise ValueError(where + ': required field is missing')
                if kind == 'string' and (not str(value).strip()):
                    raise ValueError(where + ': required text is empty')



def _check(returned, context):
    code = api_error_code(returned)
    if code is not None:
        raise RuntimeError('{} returned error code {:g}'.format(context, code))



def publish_report(report, payload, log=None):
    started = time.monotonic()
    last_message = started

    def emit(message):
        nonlocal last_message
        if log:
            log(message)
        last_message = time.monotonic()

    def heartbeat(phase, table, completed, total, unit, rows=None):
        # Stay on the PowerFactory thread. A blocking API call must return
        # before progress can be reported; this is not a background timer.
        if not log:
            return
        now = time.monotonic()
        if now - last_message < PUBLICATION_LOG_INTERVAL_SECONDS:
            return
        row_progress = '{} / {} rows complete; '.format(*rows) if rows else ''
        emit('Publication heartbeat: {} [{}]; {}{} / {} {}; '
             '{:.1f}s since publication started.'.format(
                 table, phase, row_progress, completed, total, unit,
                 now - started))

    emit('Validating report tables before publication.')
    validate_payload(payload)
    emit('Report table validation completed in {:.1f}s.'.format(
        time.monotonic() - started))
    if report is None or class_name(report) != 'IntReport':
        raise RuntimeError('Run this ComPython as a child of an IntReport.')
    for method in ('Reset', 'CreateTable', 'CreateField', 'SetValue'):
        if not callable(getattr(report, method, None)):
            raise RuntimeError('IntReport is missing method ' + method)
    cell_counts = {
        name: sum(row.get(field) is not None
                  for row in payload[name] for field, _ in fields)
        for name, fields in TABLES
    }
    total_cells = sum(cell_counts.values())
    total_rows = sum(len(rows) for rows in payload.values())
    emit('Publishing {} validated report tables: {} rows, {} cell writes. '
         'Progress interval: {:g}s between API calls; a blocking call can '
         'delay the next message.'.format(
             len(TABLES), total_rows, total_cells,
             PUBLICATION_LOG_INTERVAL_SECONDS))
    context = 'Reset'
    try:
        emit('Resetting report database.')
        reset_started = time.monotonic()
        report.Reset()
        emit('Report database reset completed in {:.1f}s.'.format(
            time.monotonic() - reset_started))
        for table_index, (name, fields) in enumerate(TABLES, 1):
            if not name.startswith(HOST_TABLE_PREFIX):
                raise ValueError('Table lacks host prefix: ' + name)
            native_name = name[len(HOST_TABLE_PREFIX):]
            row_count = len(payload[name])
            cell_count = cell_counts[name]
            emit('Table {}/{}: {} -> {}: {} rows, {} cell writes; '
                 'creating table.'.format(
                     table_index, len(TABLES), native_name, name,
                     row_count, cell_count))
            table_started = time.monotonic()
            context = 'CreateTable({})'.format(native_name)
            _check(report.CreateTable(native_name), context)
            emit('Table {} created in {:.1f}s; creating {} fields.'.format(
                native_name, time.monotonic() - table_started, len(fields)))
            fields_started = time.monotonic()
            for field_index, (field, kind) in enumerate(fields, 1):
                context = 'CreateField({}.{})'.format(native_name, field)
                _check(report.CreateField(native_name, field, FIELD_TYPES[kind]), context)
                heartbeat('CREATE FIELDS', native_name, field_index,
                          len(fields), 'fields')
            emit('Table {} fields created in {:.1f}s; writing {} cells.'.format(
                native_name, time.monotonic() - fields_started, cell_count))
            write_started = time.monotonic()
            written = 0
            for index, row in enumerate(payload[name]):
                for field, _ in fields:
                    value = row.get(field)
                    if value is None:
                        continue
                    context = 'SetValue({}.{}, row {})'.format(native_name, field, index)
                    _check(report.SetValue(native_name, field, index, value), context)
                    written += 1
                    heartbeat('WRITE CELLS', native_name, written, cell_count,
                              'cells', rows=(index, row_count))
            write_seconds = time.monotonic() - write_started
            rate = '{:.1f} cells/s'.format(written / write_seconds) if written and write_seconds > 0 else 'n/a'
            emit('GridLens: {} -> {}: {} rows, {} cells; writes {:.1f}s '
                 '({}); table total {:.1f}s.'.format(
                     native_name, name, row_count, written, write_seconds,
                     rate, time.monotonic() - table_started))
    except Exception as exc:
        _cleanup(report, 'Reset', 'Resetting the unfinished report')
        raise RuntimeError('GridLens publication failed at ' + context) from exc
    emit('Publication finished: {} tables, {} rows, {} cells in {:.1f}s.'.format(
        len(TABLES), total_rows, total_cells, time.monotonic() - started))
    return {name: len(rows) for name, rows in payload.items()}
