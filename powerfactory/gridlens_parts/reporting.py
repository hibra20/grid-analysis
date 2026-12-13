# ---------------------------------------------------------------------------
# Reporting core: criteria, streaming n-1
# comparison and the statistics of the main and the detail report.
#
# n-0 is the QDS of the base network, n-1 the time-sweep contingency analysis
# of the base network, (n-1)' the same sweep per planning case with its active
# planned outages. A comparison needs the same study time, contingency,
# element, criterion and post-fault phase. Voltage is two criteria: below the
# band and above it. Every statistic is computed over the complete result
# before any report selection; quality statuses never count as OK, and a
# missing or unrecorded value never becomes 0 %.
# ---------------------------------------------------------------------------
CRITERIA = ('loading', 'voltage_low', 'voltage_high')
CRITERION_QUANTITY = {'loading': 'loading', 'voltage_low': 'voltage', 'voltage_high': 'voltage'}
CRITERION_UNIT = {'loading': '%', 'voltage_low': 'p.u.', 'voltage_high': 'p.u.'}
QUANTITY_CRITERIA = {'loading': ('loading',), 'voltage': ('voltage_low', 'voltage_high')}
VIOLATION_STATUSES = ('NEW', 'WORSENED', 'PRE_EXISTING', 'IMPROVED')
# Statuses whose n-1 reference value violates the limit.
REFERENCE_VIOLATED = ('WORSENED', 'PRE_EXISTING', 'IMPROVED', 'RESOLVED')
QUALITY_STATUSES = ('FAILED', 'NOT_EVALUATED', 'NOT_APPLICABLE', 'NOT_COMPARABLE')
# Report priority: caused findings first, then quality problems, then findings already in n-1.
STATUS_PRIORITY = ('NEW', 'WORSENED', 'FAILED', 'NOT_EVALUATED', 'NOT_COMPARABLE', 'NOT_APPLICABLE', 'PRE_EXISTING',
                   'IMPROVED', 'RESOLVED', 'OK')
STATUS_RANK = {status: rank for rank, status in enumerate(STATUS_PRIORITY)}
STATE_NOT_RECORDED_CELL = 'not_recorded'
STATE_MISSING = 'missing'
POST_FAULT_PHASE = 'post-fault'
REPORT_CATEGORY = {'line': 'line', 'transformer': 'transformer', 'voltage': 'node'}


def criterion_thresholds(quantity, limit):
    """[(criterion, threshold)] of a limit definition: loading its maximum, voltage each band edge on its own."""
    if not isinstance(limit, dict):
        return []
    if quantity == 'loading':
        return [('loading', _measured(limit.get('max')))]
    return [('voltage_low', _measured(limit.get('min'))), ('voltage_high', _measured(limit.get('max')))]


def criterion_violation(criterion, value, threshold):
    """How far a value lies beyond the threshold, in the criterion's unit; negative inside, None if not computable."""
    value, threshold = _measured(value), _measured(threshold)
    if value is None or threshold is None:
        return None
    return threshold - value if criterion == 'voltage_low' else value - threshold


def _inside_recording(criterion, bounds, threshold, margin):
    """Whether a value PowerFactory did not record (inside its recording limits) is certainly no violation."""
    if not bounds or threshold is None:
        return False
    bound = bounds[-1] if criterion == 'voltage_high' else bounds[0]
    if bound is None:
        return False
    return bound >= threshold - margin if criterion == 'voltage_low' else bound <= threshold + margin


def classify_criterion(criterion, threshold, reference, scenario, parameters=None, recording=None):
    """Classify one criterion of one element at one study time and contingency: (n-1)' against n-1.

    `reference` and `scenario` are (state, value) with state 'ok', 'failed',
    'not_applicable', 'not_recorded' (inside the recording limits) or
    'missing'. `threshold` is one value, or (reference threshold, scenario
    threshold). Decision order as in classify_comparison(): FAILED,
    NOT_APPLICABLE, NOT_COMPARABLE (thresholds differ), NOT_EVALUATED
    (threshold or value missing, unrecorded value not proven inside the
    limit), then the violation sizes. `change` is the coincident change of
    the violation (positive: worse), `delta` the coincident difference of the
    values (scenario minus reference); both only when both values are known.
    """
    parameters = parameters or classification_parameters()
    quantity = CRITERION_QUANTITY[criterion]
    tolerance, numeric = parameters[quantity], parameters['numeric']
    result = {'criterion': criterion, 'indicators': [], 'change': None, 'delta': None,
              'reference_violation': None, 'scenario_violation': None}

    def done(status):
        return dict(result, status=status, code=CLASSIFICATION_CODES[status])
    states = (reference[0], scenario[0])
    if STATE_FAILED in states:
        return done('FAILED')
    if STATE_NOT_APPLICABLE in states:
        return done('NOT_APPLICABLE')
    pair = threshold if isinstance(threshold, (tuple, list)) else (threshold, threshold)
    if _measured(pair[0]) is not None and _measured(pair[1]) is not None and abs(pair[0] - pair[1]) > numeric:
        return done('NOT_COMPARABLE')
    limit = _measured(pair[1])
    if limit is None:
        return done('NOT_EVALUATED')
    margin = tolerance['limit'] + numeric
    sizes = []
    for (state, value), bounds in zip((reference, scenario), _recording_sides(recording)):
        if state == STATE_NOT_RECORDED_CELL:
            if not _inside_recording(criterion, bounds.get(quantity), limit, margin):
                return done('NOT_EVALUATED')
            sizes.append(None)
        elif state == STATE_OK and _measured(value) is not None:
            sizes.append(criterion_violation(criterion, value, limit))
        else:
            return done('NOT_EVALUATED')
    result['reference_violation'], result['scenario_violation'] = sizes
    in_reference = sizes[0] is not None and sizes[0] > margin
    in_scenario = sizes[1] is not None and sizes[1] > margin
    if None not in sizes:
        result['change'] = sizes[1] - sizes[0]
        result['delta'] = float(scenario[1]) - float(reference[1])
    if in_scenario and not in_reference:
        return done('NEW')
    if in_scenario:
        change = result['change']
        return done('WORSENED' if change > tolerance['worsened'] + numeric else
                    'IMPROVED' if -change > tolerance['improved'] + numeric else 'PRE_EXISTING')
    if in_reference:
        return done('RESOLVED')
    if result['change'] is not None and result['change'] > tolerance['worsened'] + numeric and (
            quantity != 'loading' or float(scenario[1]) >= parameters['margin_warning_loading']):
        result['indicators'].append(INDICATOR_MARGIN_REDUCED)
    return done('OK')


def element_thresholds(meta, element):
    """{criterion: threshold} of an element from its category and nominal voltage (n1_limit)."""
    category = meta['categories'].get(element, 'line')
    quantity = 'voltage' if category == 'voltage' else 'loading'
    return dict(criterion_thresholds(quantity, n1_limit(quantity, category, meta['nominal_kv'].get(element))))


class ScenarioAggregate:
    """Streaming comparison of one (n-1)' scenario with n-1 and every statistic the reports need.

    add_time() takes the reference and the scenario of one study time (from
    SweepReader.read() or a synthetic source) and keeps only aggregates:
    nothing grows with time x contingency x element except the findings
    themselves. Cells inside the recording limits are counted, not stored.
    Elements the scenario's planned outages switch off are left out (they
    are no finding and no OK). Call finish() once for the statistics.
    """

    def __init__(self, run_id, scenario_id, meta, contingencies, requested_times, switched_off=(),
                 contingency_elements=None, recording=None, parameters=None, event_limit=500):
        self.run_id, self.scenario_id = run_id, scenario_id
        self.meta = meta
        self._contingencies = list(contingencies or ())
        self.requested_times = sorted(requested_times)
        self.switched_off = set(switched_off)
        self.contingency_elements = contingency_elements or {}
        self.recording = recording or {}
        self.parameters = parameters or classification_parameters()
        self.event_limit = event_limit
        self.thresholds = {}
        self.events = {status: 0 for status in STATUS_PRIORITY}
        self.element_status = {}
        self.element_extremes = {}
        self.new_elements, self.worsened_elements, self.critical_elements = set(), set(), set()
        self.critical_contingencies, self.critical_times = set(), set()
        self.max_violation, self.max_worsening = {}, {}
        self.register = {}
        self.time_rows = []
        self.quality = {}
        self.episodes, self._open = [], {}
        self._top, self.events_listed = [], 0
        self.examined_pairs = self.pairs_not_applicable = self.pairs_failed = self.pairs_missing_time = 0
        self.unreadable = 0
        # Cells of elements not in operation at their time (no REF value): left out, only counted.
        self.not_in_operation = 0
        self.times_calculated, self.contingencies_applicable = [], set()
        self._group_counts, self._group_size = None, -1

    @property
    def contingencies(self):
        """The contingencies defined: as given, else every contingency the sources have named so far."""
        return self._contingencies or list(self.meta['contingencies'])

    # --- helpers --------------------------------------------------------------------
    def _monitored(self):
        return [element for element in self.meta['elements'] if element not in self.switched_off]

    def _groups(self):
        """{(criterion, threshold): monitored elements} to count unrecorded cells without visiting elements."""
        if self._group_counts is None or self._group_size != len(self.meta['elements']):
            self._group_size = len(self.meta['elements'])
            groups = {}
            for element in self._monitored():
                for criterion, threshold in self._thresholds(element).items():
                    groups[(criterion, threshold)] = groups.get((criterion, threshold), 0) + 1
            self._group_counts = groups
        return self._group_counts

    def _thresholds(self, element):
        found = self.thresholds.get(element)
        if found is None:
            found = self.thresholds[element] = element_thresholds(self.meta, element)
        return found

    def _cells(self):
        return sum(self._groups().values())

    def _quality(self, moment, contingency, status, cause, cells):
        key = (moment, contingency, status, cause)
        self.quality[key] = self.quality.get(key, 0) + cells

    def _register(self, contingency):
        entry = self.register.get(contingency)
        if entry is None:
            entry = self.register[contingency] = {'examined': 0, 'not_applicable': 0, 'failed': 0, 'missing': 0,
                                                  'critical_times': set(), 'elements': set(), 'worst': None,
                                                  'events': {status: 0 for status in VIOLATION_STATUSES}}
        return entry

    # --- one study time -----------------------------------------------------------------
    def add_time(self, index, moment, reference, scenario):
        """One study time; `reference`/`scenario` are (contingencies, values, unreadable) or None when not calculated."""
        cells = self._cells()
        if reference is None or scenario is None:
            side = 'n-1 reference' if reference is None else "(n-1)' scenario"
            self.pairs_missing_time += len(self.contingencies)
            self.events['NOT_EVALUATED'] += len(self.contingencies) * cells
            self._quality(moment, '*', 'NOT_EVALUATED', 'study time not calculated in the ' + side,
                          len(self.contingencies) * cells)
            for contingency in self.contingencies:
                self._register(contingency)['missing'] += 1
            self._close_episodes(index)
            return
        self.times_calculated.append(moment)
        ref_present, ref_values, ref_absent = reference
        scen_present, scen_values, scen_absent = scenario
        examined = ref_present & scen_present
        for contingency in ref_present - scen_present:
            applicable = not (self.contingency_elements.get(contingency, set()) & self.switched_off)
            status = 'FAILED' if applicable else 'NOT_APPLICABLE'
            self.events[status] += cells
            if applicable:
                self.pairs_failed += 1
                self._register(contingency)['failed'] += 1
                self._quality(moment, contingency, status, 'contingency without a result row in the scenario', cells)
            else:
                self.pairs_not_applicable += 1
                self._register(contingency)['not_applicable'] += 1
                self._quality(moment, contingency, status, "the contingency's equipment is switched off by the scenario's "
                              "planned outages", cells)
        for contingency in set(self.contingencies) - ref_present - scen_present:
            self.events['FAILED'] += cells
            self.pairs_failed += 1
            self._register(contingency)['failed'] += 1
            self._quality(moment, contingency, 'FAILED', 'contingency without a result row in n-1 and (n-1)\'', cells)
        for contingency in scen_present - ref_present:
            self.events['FAILED'] += cells
            self.pairs_failed += 1
            self._register(contingency)['failed'] += 1
            self._quality(moment, contingency, 'FAILED', 'contingency without a result row in the n-1 reference', cells)
        for contingency in examined:
            self._register(contingency)['examined'] += 1
        self.contingencies_applicable |= examined
        self.examined_pairs += len(examined)
        time_elements, time_contingencies, time_caused, time_reference = set(), set(), set(), set()
        explicit_groups = {}
        unreadable = (ref_absent | scen_absent)
        keys = set(ref_values) | set(scen_values) | unreadable
        seen = set()
        for contingency, element, quantity in keys:
            if contingency not in examined or element in self.switched_off or element not in self.meta['elements']:
                continue
            for criterion in QUANTITY_CRITERIA[quantity]:
                threshold = self._thresholds(element).get(criterion)
                if (contingency, element, criterion) in seen:
                    continue
                seen.add((contingency, element, criterion))
                explicit_groups[(criterion, threshold)] = explicit_groups.get((criterion, threshold), 0) + 1
                key = (contingency, element, quantity)
                if key in unreadable:
                    if key in ref_absent and offline_at(element, moment):
                        self.not_in_operation += 1
                        continue
                    outcome = {'status': 'NOT_EVALUATED', 'change': None, 'delta': None,
                               'reference_violation': None, 'scenario_violation': None, 'indicators': []}
                    self.unreadable += 1
                    self._quality(moment, contingency, 'NOT_EVALUATED', CUT_OFF_REASON if key not in ref_absent
                                  else 'result cell not readable', 1)
                    ref_value = scen_value = None
                else:
                    ref_value, scen_value = ref_values.get(key), scen_values.get(key)
                    outcome = classify_criterion(
                        criterion, threshold,
                        (STATE_OK, ref_value) if ref_value is not None else (STATE_NOT_RECORDED_CELL, None),
                        (STATE_OK, scen_value) if scen_value is not None else (STATE_NOT_RECORDED_CELL, None),
                        self.parameters, self.recording)
                self._record(index, moment, contingency, element, criterion, threshold, ref_value, scen_value, outcome,
                             time_elements, time_contingencies, time_caused, time_reference)
        # Cells not recorded on either side: inside the recording limits, counted by threshold group.
        for (criterion, threshold), members in self._groups().items():
            implicit = members * len(examined) - explicit_groups.get((criterion, threshold), 0)
            if implicit <= 0:
                continue
            margin = self.parameters[CRITERION_QUANTITY[criterion]]['limit'] + self.parameters['numeric']
            if all(_inside_recording(criterion, bounds.get(CRITERION_QUANTITY[criterion]), threshold, margin)
                   for bounds in _recording_sides(self.recording)):
                self.events['OK'] += implicit
            else:
                self.events['NOT_EVALUATED'] += implicit
                self._quality(moment, '*', 'NOT_EVALUATED', 'values inside the recording limits do not prove the {} '
                              'limit'.format(criterion.replace('_', ' ')), implicit)
        self._close_episodes(index)
        self.time_rows.append({'time': moment, 'critical_elements': len(time_elements),
                               'critical_contingencies': len(time_contingencies), 'caused_elements': len(time_caused),
                               'reference_elements': len(time_reference), 'critical_set': time_elements,
                               'caused_set': time_caused, 'reference_set': time_reference})

    def _record(self, index, moment, contingency, element, criterion, threshold, ref_value, scen_value, outcome,
                time_elements, time_contingencies, time_caused, time_reference):
        status = outcome['status']
        if status in REFERENCE_VIOLATED:
            time_reference.add(element)
        self.events[status] += 1
        counts = self.element_status.setdefault(element, {})
        counts[(criterion, status)] = counts.get((criterion, status), 0) + 1
        for side, value in (('reference', ref_value), ('scenario', scen_value)):
            if value is None:
                continue
            size = criterion_violation(criterion, value, threshold)
            extremes = self.element_extremes.setdefault(element, {})
            current = extremes.get((criterion, side))
            if size is not None and (current is None or size > current[0]):
                extremes[(criterion, side)] = (size, value, moment, contingency)
        if status not in VIOLATION_STATUSES:
            return
        violation = outcome['scenario_violation']
        self.critical_elements.add(element)
        self.critical_contingencies.add(contingency)
        self.critical_times.add(moment)
        time_elements.add(element)
        time_contingencies.add(contingency)
        if status == 'NEW':
            self.new_elements.add(element)
            time_caused.add(element)
        elif status == 'WORSENED':
            self.worsened_elements.add(element)
            time_caused.add(element)
        register = self._register(contingency)
        register['critical_times'].add(moment)
        register['elements'].add(element)
        register['events'][status] += 1
        finding = (STATUS_RANK[status], -(violation or 0.0), element, moment)
        if register['worst'] is None or finding < register['worst'][0]:
            register['worst'] = (finding, status, element, criterion, moment, violation)
        best = self.max_violation.get(criterion)
        if violation is not None and (best is None or violation > best['violation']):
            self.max_violation[criterion] = self._key(moment, contingency, element, criterion, threshold, ref_value,
                                                      scen_value, outcome)
        change = outcome['change']
        best = self.max_worsening.get(criterion)
        if change is not None and change > 0 and (best is None or change > best['change']):
            self.max_worsening[criterion] = self._key(moment, contingency, element, criterion, threshold, ref_value,
                                                      scen_value, outcome)
        self._episode(index, moment, contingency, element, criterion, status, violation)
        self.events_listed += 1
        priority = (-STATUS_RANK[status], violation or 0.0, abs(change or 0.0))
        item = (priority, self.events_listed, (moment, contingency, element, criterion, threshold, ref_value, scen_value,
                                               status, violation, change))
        if len(self._top) < self.event_limit:
            heapq.heappush(self._top, item)
        elif item > self._top[0]:
            heapq.heapreplace(self._top, item)

    def _key(self, moment, contingency, element, criterion, threshold, ref_value, scen_value, outcome):
        """A finding with its complete comparison key, for extremes and the event register."""
        return {
            'run_id': self.run_id,
            'scenario_id': self.scenario_id,
            'time': moment,
            'contingency': contingency,
            'phase': POST_FAULT_PHASE,
            'element': element,
            'criterion': criterion,
            'unit': CRITERION_UNIT[criterion],
            'threshold': threshold,
            'reference_value': ref_value,
            'scenario_value': scen_value,
            'violation': outcome.get('scenario_violation'),
            'change': outcome.get('change'),
            'delta': outcome.get('delta'),
            'status': outcome['status'],
        }

    # --- episodes: consecutive examined study times with the same finding ---------------------
    def _episode(self, index, moment, contingency, element, criterion, status, violation):
        key = (contingency, element, criterion, status)
        episode = self._open.get(key)
        if episode is not None and episode['last_index'] == index - 1:
            episode.update(last_index=index, last=moment, points=episode['points'] + 1)
            if (violation or 0.0) > (episode['peak'] or 0.0):
                episode.update(peak=violation, peak_time=moment)
            return
        if episode is not None:
            self.episodes.append(episode)
        self._open[key] = {'scenario_id': self.scenario_id, 'contingency': contingency, 'element': element,
                           'criterion': criterion, 'phase': POST_FAULT_PHASE, 'status': status, 'first': moment,
                           'last': moment, 'last_index': index, 'points': 1, 'peak': violation, 'peak_time': moment}

    def _close_episodes(self, index):
        for key in [key for key, episode in self._open.items() if episode['last_index'] < index]:
            self.episodes.append(self._open.pop(key))

    # --- result -----------------------------------------------------------------------------
    def finish(self):
        """Every statistic of the scenario; counts of distinct elements are never sums of event counts."""
        for episode in self._open.values():
            self.episodes.append(episode)
        self._open = {}
        categories = self.meta['categories']
        grids = self.meta.get('grids', {})

        def by_category(elements):
            counted = {category: 0 for category in ('line', 'transformer', 'node')}
            for element in elements:
                counted[REPORT_CATEGORY.get(categories.get(element), 'line')] += 1
            return counted
        monitored = self._monitored()
        implicit_unassessed = set()
        for element in monitored:
            for criterion, threshold in self._thresholds(element).items():
                quantity = CRITERION_QUANTITY[criterion]
                margin = self.parameters[quantity]['limit'] + self.parameters['numeric']
                if not all(_inside_recording(criterion, bounds.get(quantity), threshold, margin)
                           for bounds in _recording_sides(self.recording)):
                    implicit_unassessed.add((element, criterion))
        scope = {}
        for element in monitored:
            kv = self.meta.get('nominal_kv', {}).get(element)
            key = (grids.get(element) or '', '{} kV'.format(format_limit(kv)) if kv else '-',
                   REPORT_CATEGORY.get(categories.get(element), 'line'))
            entry = scope.setdefault(key, {'monitored': 0, 'critical': 0, 'incomplete': 0})
            entry['monitored'] += 1
            entry['critical'] += element in self.critical_elements
            explicit = self.element_status.get(element, {})
            unknown_implicit = any(
                (element, criterion) in implicit_unassessed and self.examined_pairs > sum(
                    count for (found, _status), count in explicit.items() if found == criterion)
                for criterion in self._thresholds(element))
            entry['incomplete'] += bool(self.pairs_failed or self.pairs_missing_time or unknown_implicit or
                                       any(status in QUALITY_STATUSES for _, status in explicit))
        cells = self._cells()
        required = len(self.requested_times) * len(self.contingencies) * cells
        return {
            'run_id': self.run_id, 'scenario_id': self.scenario_id, 'level': "(n-1)'", 'meta': self.meta,
            'switched_off_keys': sorted(self.switched_off), 'contingency_elements': self.contingency_elements,
            'monitored': by_category(monitored), 'switched_off': len(self.switched_off),
            'critical': by_category(self.critical_elements), 'new_elements': by_category(self.new_elements),
            'worsened_elements': by_category(self.worsened_elements),
            'events': dict(self.events), 'critical_contingencies': len(self.critical_contingencies),
            'critical_times': len(self.critical_times), 'episodes': len(self.episodes),
            'max_violation': dict(self.max_violation), 'max_worsening': dict(self.max_worsening),
            'coverage': {
                'times_requested': len(self.requested_times),
                'times_calculated': len(self.times_calculated),
                'times_missing': sorted(set(self.requested_times) - set(self.times_calculated)),
                'contingencies_defined': len(self.contingencies),
                'contingencies_applicable': len(self.contingencies_applicable),
                'pairs_examined': self.examined_pairs,
                'not_in_operation_cells': self.not_in_operation,
                'pairs_not_applicable': self.pairs_not_applicable,
                'pairs_failed': self.pairs_failed,
                'pairs_missing_time': self.pairs_missing_time,
                'cells_required': required,
                'cells_evaluated': sum(self.events[s] for s in VIOLATION_STATUSES + ('RESOLVED', 'OK')),
                'cells_quality': {status: self.events[status] for status in QUALITY_STATUSES},
            },
            'scope': scope,
            'element_status': self.element_status, 'element_extremes': self.element_extremes,
            'implicit_unassessed': implicit_unassessed,
            'element_pairs': {'examined': self.examined_pairs, 'not_applicable': self.pairs_not_applicable,
                              'failed': self.pairs_failed, 'missing_time': self.pairs_missing_time},
            'register': self.register, 'time_criticality': self.time_rows,
            'episode_list': sorted(self.episodes, key=lambda item: (item['element'], item['contingency'], item['first'])),
            'events_top': [self._key(*item[2][:7], {'status': item[2][7], 'scenario_violation': item[2][8],
                                                    'change': item[2][9]})
                           for item in sorted(self._top, reverse=True)],
            'events_listed': self.events_listed,
            'quality': [{'time': key[0], 'contingency': key[1], 'status': key[2], 'cause': key[3], 'cells': value}
                        for key, value in sorted(self.quality.items(), key=lambda entry: (str(entry[0][0]), entry[0][1:]))],
        }


def element_counters(statistics, element, criterion):
    """Status counters of one element and criterion, including the unrecorded OK and the quality cells of the scenario.

    Every examined (study time, contingency) pair contributes one cell per
    criterion: explicitly classified cells are counted as such, the rest of
    the examined pairs are inside the recording limits (OK when the
    recording limit proves it), and pairs without a scenario or reference row
    or study time count as their quality status for every element.
    """
    explicit = {status: count for (crit, status), count in statistics['element_status'].get(element, {}).items()
                if crit == criterion}
    pairs = statistics['element_pairs']
    counters = {status: explicit.get(status, 0) for status in STATUS_PRIORITY}
    implicit_status = 'NOT_EVALUATED' if (element, criterion) in statistics.get('implicit_unassessed', ()) else 'OK'
    counters[implicit_status] += max(0, pairs['examined'] - sum(explicit.values()))
    counters['NOT_APPLICABLE'] += pairs['not_applicable']
    counters['FAILED'] += pairs['failed']
    counters['NOT_EVALUATED'] += pairs['missing_time']
    return counters


def compare_scenario(run_id, scenario_id, reference, scenario, requested_times, switched_off=(), contingency_elements=None,
                     contingencies=None, parameters=None, event_limit=500):
    """Stream one (n-1)' scenario against the n-1 reference over the requested study times; the statistics.

    `reference` and `scenario` are SweepReader-like sources: `times`,
    `read(moment)`, `meta` and `recording_limits`. Each study time is read,
    classified and dropped before the next one is read.
    """
    meta = {name: {} for name in ('elements', 'contingencies', 'categories', 'nominal_kv', 'grids')}
    times = sorted(set(requested_times))
    aggregate = ScenarioAggregate(run_id, scenario_id, meta, contingencies, times, switched_off, contingency_elements,
                                  {'reference': reference.recording_limits, 'scenario': scenario.recording_limits},
                                  parameters, event_limit)
    ref_times, scen_times = set(reference.times), set(scenario.times)
    for index, moment in enumerate(times):
        ref_step = reference.read(moment) if moment in ref_times else None
        scen_step = scenario.read(moment) if moment in scen_times else None
        for name in meta:
            meta[name].update(reference.meta.get(name, {}))
            meta[name].update(scenario.meta.get(name, {}))
        aggregate.add_time(index, moment, ref_step, scen_step)
    return aggregate.finish()


def level_statistics(run_id, level, reader, requested_times=None, parameters=None):
    """Absolute statistics of one sweep on its own (the n-1 reference): critical elements, contingencies and times.

    A value counts as violated when it lies beyond its criterion's threshold
    by more than the limit tolerance; unrecorded cells are inside the
    recording limits and are no violation only when the limits prove it.
    """
    parameters = parameters or classification_parameters()
    times = sorted(set(requested_times if requested_times is not None else reader.times))
    available = set(reader.times)
    critical, contingencies, critical_times, monitored = set(), set(), set(), set()
    maximum, events, calculated = {}, 0, 0
    for moment in times:
        if moment not in available:
            continue
        calculated += 1
        present, values, _absent = reader.read(moment)
        monitored.update(reader.meta['elements'])
        for (contingency, element, quantity), value in values.items():
            if value is None:
                continue
            for criterion in QUANTITY_CRITERIA[quantity]:
                threshold = element_thresholds(reader.meta, element).get(criterion)
                size = criterion_violation(criterion, value, threshold)
                margin = parameters[CRITERION_QUANTITY[criterion]]['limit'] + parameters['numeric']
                if size is None or size <= margin:
                    continue
                events += 1
                critical.add(element)
                contingencies.add(contingency)
                critical_times.add(moment)
                best = maximum.get(criterion)
                if best is None or size > best['violation']:
                    maximum[criterion] = {'run_id': run_id, 'level': level, 'time': moment, 'contingency': contingency,
                                          'phase': POST_FAULT_PHASE, 'element': element, 'criterion': criterion,
                                          'unit': CRITERION_UNIT[criterion], 'threshold': threshold, 'value': value,
                                          'violation': size}
    categories = reader.meta['categories']

    def by_category(elements):
        counted = {category: 0 for category in ('line', 'transformer', 'node')}
        for element in elements:
            counted[REPORT_CATEGORY.get(categories.get(element), 'line')] += 1
        return counted
    return {
        'run_id': run_id,
        'level': level,
        'monitored': by_category(monitored),
        'critical': by_category(critical),
        'critical_contingencies': len(contingencies),
        'critical_times': len(critical_times),
        'violation_events': events,
        'max_violation': maximum,
        'times_requested': len(times),
        'times_calculated': calculated,
        'critical_set': critical,
        'contingency_set': contingencies,
        'time_set': critical_times,
        'monitored_set': monitored,
    }


def qds_level_statistics(run_id, result):
    """n-0 statistics of a QDS result (REF): monitored and critical elements per class, critical time steps, extremes."""
    cached = result.get('_qds_statistics')
    if cached is not None:
        return dict(cached, run_id=run_id, max_violation={
            criterion: dict(finding, run_id=run_id) for criterion, finding in cached['max_violation'].items()})
    critical, critical_rows, maximum = set(), set(), {}
    monitored = {category: 0 for category in ('line', 'transformer', 'node')}
    labels = result.get('labels') or []
    for category in ('line', 'transformer', 'voltage'):
        for item, _stats in result['by_category'].get(category, ()):
            values = item.get('values')
            if values is None:
                continue
            monitored[REPORT_CATEGORY[category]] += 1
            if category == 'voltage':
                lower, upper = voltage_limits(item)
                checks = (('voltage_low', lower), ('voltage_high', upper))
            else:
                checks = (('loading', loading_limit(category)),)
            for criterion, threshold in checks:
                for row, value in enumerate(values):
                    if value is None or value == MISSING:
                        continue
                    size = criterion_violation(criterion, value, threshold)
                    if size is None or size <= NUMERIC_TOLERANCE:
                        continue
                    critical.add(item['key'])
                    critical_rows.add(row)
                    best = maximum.get(criterion)
                    if best is None or size > best['violation']:
                        maximum[criterion] = {
                            'run_id': run_id,
                            'level': 'n-0',
                            'time': labels[row] if row < len(labels) else row,
                            'element': item['key'],
                            'name': item['element_name'],
                            'criterion': criterion,
                            'unit': CRITERION_UNIT[criterion],
                            'threshold': threshold,
                            'value': value,
                            'violation': size,
                        }
    counted = {category: 0 for category in ('line', 'transformer', 'node')}
    for category in ('line', 'transformer', 'voltage'):
        for item, _stats in result['by_category'].get(category, ()):
            if item['key'] in critical:
                counted[REPORT_CATEGORY[category]] += 1
    return {'run_id': run_id, 'level': 'n-0', 'monitored': monitored, 'critical': counted,
            'critical_times': len(critical_rows), 'max_violation': maximum, 'times_calculated': len(labels)}
