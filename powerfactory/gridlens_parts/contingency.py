# ---------------------------------------------------------------------------
# Native contingency calculation and evaluation
# ---------------------------------------------------------------------------


def contingency_equipment(command):
    """[(ComOutage, [equipment])] of the contingency analysis, read with ComOutage.GetObject(line)."""
    found = []
    for outage in _contents(command, '*.ComOutage'):
        if class_name(outage) != 'ComOutage':
            continue
        elements = []
        getter = getattr(outage, 'GetObject', None)
        for line in range(MAX_CONTINGENCY_ELEMENTS if callable(getter) else 0):
            try:
                element = getter(line)
            except Exception:
                break
            if element is None:
                break
            elements.append(element)
        found.append((outage, elements))
    return found


# Equipment GridLens defines one contingency each for, in the n-1 grids: branches, transformers,
# reactors, compensation, FACTS, generators and loads (Hadi, 16 Nov 2026: everything in the grid). Not: busbars
# and terminals, whose outage would take everything connected with it.
N1_CONTINGENCY_CLASSES = ('ElmLne', 'ElmBranch', 'ElmZpu', 'ElmTr2', 'ElmTr3', 'ElmTr4', 'ElmSind', 'ElmScap',
                          'ElmShnt', 'ElmSvs', 'ElmVsc', 'ElmVscmono', 'ElmSym', 'ElmAsm', 'ElmGenstat', 'ElmPvsys',
                          'ElmLod')
N1_SWEEP_OPTION = 'iEnableTS'


def contingency_candidates(app, grids):
    """Calculation-relevant equipment of N1_CONTINGENCY_CLASSES in `grids` (empty: every grid), one per contingency.

    A line inside a branch (ElmBranch) is left out: the branch is its contingency.
    """
    found, seen = [], set()
    for kind in N1_CONTINGENCY_CLASSES:
        try:
            objects = list(app.GetCalcRelevantObjects('*.' + kind) or [])
        except Exception:
            objects = []
        for obj in objects:
            if class_name(obj) != kind or object_key(obj) in seen:
                continue
            if kind == 'ElmLne':
                try:
                    if class_name(obj.GetParent()) == 'ElmBranch':
                        continue
                except Exception:
                    pass
            if grids and element_grid_name(obj) not in grids:
                continue
            seen.add(object_key(obj))
            found.append(obj)
    return found


def contingency_targets(app, grids=None):
    """The elements GridLens defines one contingency each for, in the order found: every candidate
    (contingency_candidates) in the n-1 grids, none selected: every grid."""
    grids = contingency_grid_selection() if grids is None else tuple(grids)
    elements = list(contingency_candidates(app, grids))
    if not elements:
        raise OutageAssessmentError("no line, branch, transformer, reactor, compensation, FACTS element, generator or "
                            "load is calculation relevant in {}, so no contingency can be defined".format(
                                ', '.join(grids) if grids else 'the network'))
    return elements


def own_contingency_analyses(study_case):
    """The contingency analyses earlier runs defined and kept in the study case (OA_<stamp>_N1), oldest first."""
    return sorted((item for item in _contents(study_case, '*.' + N1_COMMAND_CLASS)
                   if class_name(item) == N1_COMMAND_CLASS and object_name(item).startswith(SNAPSHOT_PREFIX)
                   and object_name(item).endswith('_N1')), key=object_name)


def defined_elements(command):
    """The element keys of a contingency analysis in which every contingency outages exactly one element and is
    analysed; None when one does not, or when it holds no contingency."""
    keys = set()
    for outage, elements in contingency_equipment(command):
        if len(elements) != 1 or safe_attr(outage, 'outserv', 0) not in (0, False):
            return None
        keys.add(object_key(elements[0]))
    return keys or None


DEFINED_CONTINGENCIES = ('one contingency per line, branch, transformer, reactor, compensation, FACTS element, '
                         'generator and load')


def defined_contingencies(app):
    """The contingencies GridLens would define, in the shape of read_contingencies, for the network scope
    of the case manager: one per candidate of every grid, read only."""
    found = []
    for element in contingency_candidates(app, ()) if app is not None else ():
        grid = element_grid_name(element)
        found.append({'name': object_name(element), 'number': None, 'analysed': True,
                      'elements': [object_name(element)],
                      'element_items': [(object_key(element), object_name(element), class_name(element), grid)],
                      'grids': [grid or '(no grid)']})
    return {'command': DEFINED_CONTINGENCIES, 'contingencies': found, 'defined': True}


def create_contingency_analysis(study_case, elements, name):
    """A new contingency analysis `name` in the study case with one contingency (ComOutage) per element.

    It is kept after the run, like the QDS result objects. Every contingency
    holds one element as its interrupted component (ComOutage.SetObjs); the
    time sweep is switched on. Returns (command, contingencies, refused).
    """
    try:
        command = study_case.CreateObject(N1_COMMAND_CLASS, name)
    except Exception as exc:
        raise OutageAssessmentError("the contingency analysis '{}' could not be created: {}".format(
            name, _friendly_exception(exc))) from None
    if command is None or class_name(command) != N1_COMMAND_CLASS:
        raise OutageAssessmentError("PowerFactory did not create the contingency analysis '{}'".format(name))
    if not _set_scalar_attribute(command, N1_SWEEP_OPTION, 1):
        raise OutageAssessmentError("the time sweep [{}] of the new contingency analysis '{}' could not be switched on".format(
            N1_SWEEP_OPTION, name))
    made, refused = 0, 0
    for element in elements:
        try:
            outage = command.CreateObject('ComOutage', object_name(element))
            done = outage is not None and finite_number(outage.SetObjs([element])) == 0
        except Exception:
            done = False
        if done:
            made += 1
        else:
            refused += 1
    if not made:
        raise OutageAssessmentError("no contingency could be defined in '{}' (ComOutage.SetObjs refused all {} elements)".format(
            name, len(elements)))
    return command, made, refused


def contingencies_outside(equipment, grids):
    """The analysed contingencies none of whose equipment lies in `grids`; they are set to 'Not analysed' for the run.

    No grid selected keeps every contingency. A contingency partly in the
    grids, or without readable equipment, stays analysed.
    """
    if not grids:
        return []
    return [outage for outage, elements in equipment
            if safe_attr(outage, 'outserv', 0) in (0, False) and elements
            and not any(element_grid_name(element) in grids for element in elements)]


N1_SWEEP_ATTRIBUTES = ('iEnableTS', 'calcPeriod', 'startTime', 'endTime', 'stepSize', 'stepUnit', 'stepNumber',
                       N1_TIMES_ATTRIBUTE, N1_IGNORE_ATTRIBUTE, N1_PLANNED_OPTION)


def times_text(moments, limit=12):
    labels = [_format_pf_time(moment) for moment in sorted(moments)]
    return "{} ({}){}".format(", ".join(labels[:limit]) or "none", len(labels),
                              " and {} more".format(len(labels) - limit) if len(labels) > limit else "")


def sweep_settings_text(command):
    """The time-sweep settings of the contingency analysis as PowerFactory holds them now."""
    parts = []
    for attribute in N1_SWEEP_ATTRIBUTES:
        found, value = _read_setting(command, attribute)
        if not found:
            parts.append(attribute + " unreadable")
        elif attribute in ('startTime', 'endTime'):
            parts.append("{} = {}".format(attribute, _format_pf_time(value)))
        elif attribute == N1_TIMES_ATTRIBUTE and isinstance(value, (list, tuple)):
            parts.append("{} = {}".format(attribute, times_text(value)))
        else:
            parts.append("{} = {}".format(attribute, clip_text(_format_setting_value(value), 80)))
    return "; ".join(parts)


def step_setting(step):
    """(stepSize, stepUnit) of a step in seconds, in the largest unit that divides it."""
    for unit in sorted(STEP_UNIT_SECONDS, key=lambda key: -STEP_UNIT_SECONDS[key]):
        size = step / STEP_UNIT_SECONDS[unit]
        if size >= 1 and abs(size - round(size)) < 1e-9:
            return int(round(size)), unit
    return int(round(step)), 0


def sweep_period(times, step):
    """Every QDS step from the first to the last study time: what one sweep over a period calculates.

    Outage windows that lie apart make the period longer than the windows;
    the steps outside them are calculated but not assessed.
    """
    first, last = times[0], times[-1]
    count = int(round((last - first) / step)) + 1
    return [first + index * step for index in range(count)]


def n1_time_batches(times, step, size):
    """Bound the native period of each sweep, including any gaps inside that period."""
    batches = []
    for moment in times:
        if not batches or round((moment - batches[-1][0]) / step) >= size:
            batches.append([])
        batches[-1].append(moment)
    return batches


def calculated_times(command):
    """The study times of the sub-results the last sweep wrote (cnttime), without loading them."""
    result = safe_attr(command, N1_RESULT_ATTRIBUTE)
    return sorted(moment for moment in (finite_number(safe_attr(sub, 'cnttime'))
                                        for sub in _contents(result, '*.ElmRes') if class_name(sub) == 'ElmRes')
                  if moment is not None) if result is not None else []


def _missing_times(wanted, found, tolerance=1.0):
    available = sorted(found)
    missing = []
    for moment in wanted:
        index = bisect.bisect_left(available, moment - tolerance)
        if index == len(available) or available[index] > moment + tolerance:
            missing.append(moment)
    return missing


def _same_times(found, wanted, tolerance=1.0):
    return len(found) == len(wanted) and all(abs(a - b) <= tolerance for a, b in zip(sorted(found), sorted(wanted)))


def run_n1_sweep(command, times, step, active_keys, records, excluded, label, keep=None):
    """Phase 1: one contingency analysis over the period of `times` with exactly `active_keys` applied.

    `times` are the QDS steps inside the outage windows, `step` the QDS step in
    seconds. Written temporarily and restored verified (StateGuard): the time
    sweep as a period (calcPeriod, step, startTime, endTime, stepNumber),
    isPlannedOutages (0 without any active outage, else 1),
    the 'Ignored' flag of every planned outage, and 'Not analysed' of the
    contingencies outside the contingency grids. With `keep` = (study case,
    name, mark) the result object is kept as a copy for phase 2; without it,
    or when the copy fails, the results are read at once, before restoring.
    A failed calculation raises OutageAssessmentError.
    """
    with StateGuard() as guard:
        if not guard.set(command, N1_PLANNED_OPTION, 1 if active_keys else 0,
                         "'Planned outages' option of the contingency analysis"):
            raise OutageAssessmentError("The 'Planned outages' option [{}] of the contingency analysis could not be set for "
                                "{}.".format(N1_PLANNED_OPTION, label))
        if active_keys:
            _isolate_outages(guard, active_keys, records, label)
        for outage in excluded:
            if not guard.set(outage, 'outserv', 1, "'Not analysed' flag of contingency '{}'".format(object_name(outage))):
                raise OutageAssessmentError("Contingency '{}' could not be set to 'Not analysed' for the contingency grid "
                                    "selection.".format(object_name(outage)))
        period = sweep_period(times, step)
        size, unit = step_setting(step)
        for attribute, value in ((N1_PERIOD_ATTRIBUTE, N1_PERIOD_MODE), ('stepUnit', unit), ('stepSize', size),
                                 ('startTime', int(round(period[0]))), ('endTime', int(round(period[-1] + step)))):
            if not guard.set(command, attribute, value, "time sweep [{}] of the contingency analysis".format(attribute)):
                found, current = _read_setting(command, attribute)
                raise OutageAssessmentError(
                    "The time sweep of the contingency analysis could not be set for {}: [{}] did not take the "
                    "value.".format(label, attribute),
                    details=["Wanted: {} = {}".format(attribute, _format_pf_time(value) if attribute.endswith('Time')
                                                      else value),
                             "Read back: {}".format(_format_setting_value(current) if found else 'unreadable'),
                             "Time-sweep settings now: " + sweep_settings_text(command)])
        if _read_setting(command, 'stepNumber')[0]:
            # Derived by PowerFactory in some versions; written where it is not, so both agree on the period.
            guard.set(command, 'stepNumber', len(period), "time sweep [stepNumber] of the contingency analysis")
        applied = applied_text(command, records, N1_PLANNED_OPTION)
        settings = sweep_settings_text(command)
        started = time.monotonic()
        try:
            code = command.Execute()
        except Exception as exc:
            RUN_STATS.add("n-1 contingency analysis (PowerFactory)", time.monotonic() - started)
            raise OutageAssessmentError("The contingency analysis for {} stopped: {}. {}".format(
                label, _friendly_exception(exc), REFUSED_HINT.split(' The result object')[0])) from None
        RUN_STATS.add("n-1 contingency analysis (PowerFactory)", time.monotonic() - started)
        RUN_STATS.count("n1_sweeps")
        if finite_number(code) != 0:
            raise OutageAssessmentError("The contingency analysis for {} ended with error code {}.".format(label, code),
                                details=["Settings before the run: " + settings, applied],
                                hint="Read the PowerFactory messages of the contingency analysis just above.")
        calculated = calculated_times(command)
        missing = _missing_times(times, calculated)
        if missing:
            raise OutageAssessmentError(
                "The contingency analysis for {} did not calculate {} of the {} study times inside the outage windows, "
                "so its results cannot be placed in the windows.".format(label, len(missing), len(times)),
                details=["Wanted ({} inside the outage windows): ".format(n1_steps_label()) + times_text(times),
                         "Missing: " + times_text(missing),
                         "Written period: {} to {} (exclusive), {} step(s)".format(
                             _format_pf_time(period[0]), _format_pf_time(period[-1] + step), len(period)),
                         "Calculated by PowerFactory (cnttime of the sub-results): " + times_text(calculated),
                         "Time-sweep settings read back before the run: " + settings,
                         "Time-sweep settings now: " + sweep_settings_text(command)],
                hint="Compare the lists: the time sweep of '{}' follows another time definition than calcPeriod {} "
                     "(startTime to endTime). Send this report.".format(object_name(command), N1_PERIOD_MODE))
        limits = _recording_limits(command)
        kept = None
        if keep is not None:
            study_case, name, mark = keep
            kept = keep_copy(study_case, safe_attr(command, N1_RESULT_ATTRIBUTE), name,
                             mark + recording_text(limits) + '; ' + n1_filter_text())
        if kept is not None:
            found = {'kept': kept, 'recording_limits': limits}
        else:
            with RUN_STATS.measure("read n-1 results"):
                found = read_n1_results(command)
    return dict(found, written_times=period, window_times=list(times), applied=applied, settings=settings,
                calculated_times=calculated)


def keep_copy(study_case, obj, name, mark):
    """A copy of `obj` named `name` in the study case, kept after the run; None when PowerFactory refuses it."""
    if obj is None:
        return None
    try:
        copies = _as_objects(study_case.AddCopy(obj))
        copy = copies[0] if copies else None
    except Exception:
        copy = None
    if copy is None:
        _warn('RESULTS', "PowerFactory made no copy '{}' of a result; the next calculation may overwrite it.".format(name))
        return None
    try:
        copy.loc_name = name
    except Exception:
        pass
    if object_name(copy) != name:
        _cleanup(copy, 'Delete', 'Removing a wrongly named copy of a result')
        _warn('RESULTS', "PowerFactory did not name the copy '{}' of a result, so none is kept; the next calculation "
                         "may overwrite it.".format(name))
        return None
    try:
        copy.desc = [mark]
    except Exception as exc:
        _warn('RESULTS', "The copy '{}' is kept without its mark, so a later run will not recognise it: {}".format(
            name, _friendly_exception(exc)))
    return copy


def recording_text(limits):
    values = [value for quantity in ('loading', 'voltage') for value in (limits.get(quantity) or ())]
    return '; recording ' + ','.join('{:g}'.format(value) for value in values) if len(values) == 3 else ''


def recording_limits_of(obj):
    """The recording limits a kept n-1 copy names in its description, {} when it names none."""
    match = re.search(r'recording ([0-9.eE+-]+),([0-9.eE+-]+),([0-9.eE+-]+)', object_description(obj))
    if not match:
        return {}
    loading, low, high = (float(value) for value in match.groups())
    return {'loading': (loading,), 'voltage': (low, high)}


def n1_filter_of(obj):
    """The n-1 filter a kept n-1 result was calculated with, from its description; '' when it carries none."""
    match = re.search(r'(n-1 filter: .*)$', object_description(obj))
    return match.group(1) if match else ''


def drop_contingencies(data, keys):
    """The n-1 data without the contingencies `keys`; (data, names of those actually dropped)."""
    keys = set(keys)
    present = {key[0] for values in data['times'].values() for key in values}
    present.update(key for found in (data.get('present') or {}).values() for key in found)
    present.update(key[0] for found in (data.get('absent') or {}).values() for key in found)
    dropped = sorted(data['contingencies'].get(key, key) for key in present & keys)
    if not dropped:
        return data, []
    times = {moment: {key: value for key, value in values.items() if key[0] not in keys}
             for moment, values in data['times'].items()}
    present = {moment: set(found) - keys for moment, found in (data.get('present') or {}).items()}
    absent = {moment: {key for key in found if key[0] not in keys}
              for moment, found in (data.get('absent') or {}).items()}
    contingencies = {key: value for key, value in data['contingencies'].items() if key not in keys}
    return dict(data, times=times, present=present, absent=absent, contingencies=contingencies), dropped


def load_n1(found):
    """Phase 2: the n-1 results of a sweep, read from its kept copy (or as read at once); checks the study times."""
    if 'parts' in found:
        keys = ('times', 'elements', 'contingencies', 'categories', 'nominal_kv', 'grids', 'present', 'absent')
        merged = {key: {} for key in keys}
        count = 0
        for part in found['parts']:
            data = load_n1(part)
            if merged['times'].keys() & data['times'].keys():
                raise OutageAssessmentError('The n-1 batches contain duplicate study times.')
            for key in keys:
                merged[key].update(data[key])
            count += data['calculated_count']
        missing = _missing_times(found.get('window_times') or (), merged['times'])
        if missing or found.get('failure'):
            raise OutageAssessmentError(found.get('failure') or
                                        'The n-1 batches lack {} requested study times.'.format(len(missing)))
        return dict(merged, calculated_count=count, recording_limits=found['recording_limits'])
    if 'times' in found:
        data = found
    else:
        with RUN_STATS.measure("read n-1 results"):
            data = read_n1_results(found['kept'], recording_limits=found.get('recording_limits'))
    data = dict(data, calculated_count=len(data['times']))
    wanted = found.get('window_times')
    if wanted is not None:
        missing = _missing_times(wanted, list(data['times']))
        if missing:
            raise OutageAssessmentError("the n-1 result lacks {} of the {} study times inside the outage windows".format(
                len(missing), len(wanted)), details=["Missing: " + times_text(missing),
                                                     "Held: " + times_text(data['times'])])
        # The steps between windows that lie apart were calculated with the period; only the windows are assessed.
        between = set(_missing_times(data['times'], wanted))
        data = dict(data, times={moment: values for moment, values in data['times'].items() if moment not in between})
    if not data['times']:
        raise OutageAssessmentError("the kept n-1 result holds no study time")
    RUN_STATS.count("n1_times", len(data['times']))
    RUN_STATS.count("n1_loadflows", len({(moment, key[0]) for moment, values in data['times'].items() for key in values}))
    return data


def n1_data_text(kind, found, data, qds_steps=None, reference=None):
    """What a kept n-1 result holds: study times, contingencies x equipment per time, values and code 3."""
    kept = found.get('kept')
    per_time = []
    for moment in sorted(data['times']):
        values = data['times'][moment]
        per_time.append("{} {} x {}".format(_format_pf_time(moment), len({key[0] for key in values}),
                                            len({key[1] for key in values})))
    cells = [value for values in data['times'].values() for value in values.values()]
    text = ("{} result '{}': {} study time(s) assessed ({} calculated{}); contingencies x equipment with a value per "
            "study time: {}; {} value(s), {} inside the recording limits (code 3).".format(
                kind, object_name(kept) if kept is not None else 'read at once', len(data['times']),
                data.get('calculated_count', len(data['times'])),
                ", of {} {} in the period; the others are not calculated".format(qds_steps, n1_steps_label())
                if qds_steps else "",
                clip_text("; ".join(per_time), 300) or "none", len(cells), sum(1 for value in cells if value is None)))
    if reference is not None:
        mine = {key[0] for values in data['times'].values() for key in values}
        theirs = {key[0] for values in reference['times'].values() for key in values}
        missing = sorted(reference['contingencies'].get(key, key) for key in theirs - mine)
        text += " Contingencies of n-1 missing here: {}.".format(
            clip_text(", ".join(missing), 200) + " (their equipment is switched off by the case)" if missing else "none")
    return text


def _n1_reference_text(comparison):
    """Elements with a violation in the n-1 reference (PRE_EXISTING when compared with itself)."""
    violated = sum(1 for entry in comparison['elements'].values() if entry['worst']['status'] == 'PRE_EXISTING')
    return '{} element(s) with a post-fault violation'.format(violated)


def _combined_sweep(parts, times, step, failure=''):
    return {
        'parts': parts, 'kept': parts[0].get('kept'), 'window_times': times, 'step_seconds': step,
        'recording_limits': parts[0].get('recording_limits') or {}, 'failure': failure,
        'calculated_times': [moment for part in parts for moment in part.get('calculated_times', ())],
    }


def _run_n1_batches(command, batches, times, step, active, records, excluded, label, keep, logger):
    if len(batches) == 1:
        return dict(run_n1_sweep(command, times, step, active, records, excluded, label, keep), step_seconds=step)
    parts, failure = [], ''
    for index, batch in enumerate(batches, 1):
        batch_label = '{} (batch {}/{})'.format(label, index, len(batches))
        if logger is not None:
            logger.write('CALCULATION', 'Calculating {}: {}.'.format(batch_label, times_text(batch, limit=2)), 4)
        kept_batch = (keep[0], '{}_B{:05d}'.format(keep[1], index), keep[2]) if keep else None
        try:
            part = run_n1_sweep(command, batch, step, active, records, excluded, batch_label, kept_batch)
        except StateRestoreError:
            raise
        except OutageAssessmentError as exc:
            if not parts:
                raise
            failure = str(exc)
            if logger is not None:
                logger.write('CALCULATION', failure, 4, 'WARNING')
                log_error_details(logger, exc, 'WARNING')
            break
        parts.append(part)
    return _combined_sweep(parts, times, step, failure)


def _copy_n1_reference(reference, keep, mark):
    sources = reference.get('parts') or [reference]
    copies = []
    for index, part in enumerate(sources, 1):
        name = keep[1] + '_N1'
        if 'parts' in reference:
            name += '_B{:05d}'.format(index)
        source = part.get('kept')
        copy = keep_copy(keep[0], source, name, mark + recording_text(
            part.get('recording_limits') or {}) + '; ' + n1_filter_text())
        copies.append(dict(part, kept=copy if copy is not None else source))
    if 'parts' in reference:
        return dict(reference, parts=copies, kept=copies[0]['kept'])
    return copies[0]


def calculate_n1_case(command, plan, request, records, grid, excluded, prime, references, keep=None, label=None, logger=None):
    """Phase 1 for one planning case: n-1 (fixed outages only) and, when `prime`, (n-1)' (with the case's outages).

    Both use the QDS steps inside the case's outage windows. `references`
    caches the n-1 sweep per set of study times, so cases with the same times
    share one reference calculation. `keep` = (study case, name prefix, stamp
    text) keeps every sweep as a copy. Multi-batch results have numbered copies.
    """
    label = label or 'case ' + plan['id']
    times = n1_study_times([plan['windows'][record['key']] for record in plan['members']], grid)
    if not times:
        return {'status': 'NOT EVALUATED', 'reason': 'no {} lies inside the outage windows'.format(
            n1_steps_label()[:-1]), 'times': 0}
    mark = 'GridLens {}; case {} {{}}; fingerprint {}'.format(PUBLISHER_VERSION, plan['id'], plan['fingerprint'])
    step = grid[2]
    batches = n1_time_batches(times, step, setting_value('max_n1_times'))
    background = {record['key'] for record in request['background']}
    key = tuple(times)
    reference = references.get(key)
    if reference is None:
        reference = references[key] = _run_n1_batches(
            command, batches, times, step, background, records, excluded, 'the n-1 reference of ' + label,
            (keep[0], keep[1] + '_N1', mark.format('n-1')) if keep else None, logger)
    elif keep and reference.get('kept') is not None:
        reference = _copy_n1_reference(reference, keep, mark.format('n-1'))
    entry = {'status': 'CALCULATED', 'times': len(times), 'reference': reference, 'scenario': None,
             'kind': N1_PRIME if prime else N1_REFERENCE,
             'qds_steps': int(round((grid[1] - grid[0]) / grid[2])) if grid[1] is not None else None}
    if prime:
        active = background | {record['key'] for record in plan['members']}
        entry['scenario'] = _run_n1_batches(
            command, batches, times, step, active, records, excluded, "the (n-1)' scenario of " + label,
            (keep[0], keep[1] + '_N1P', mark.format("(n-1)'")) if keep else None, logger)
    return entry


def evaluate_n1_case(entry, plan, elements_of, run_id=''):
    """Phase 2 for one planning case: read the kept n-1 results and classify (n-1)' against n-1.

    Besides the comparison used by logs and model quality, the entry carries the
    statistics of the reporting core: 'statistics' (compare_scenario of the
    case, or of n-1 with itself when only n-1 was calculated) and
    'reference_statistics' (level_statistics of the n-1 reference), both over
    the study times inside the case's outage windows.
    """
    if entry.get('status') != 'CALCULATED':
        return entry
    reference, dropped = drop_contingencies(load_n1(entry['reference']), entry.get('filtered_out') or {})
    notes = []
    if entry.get('calculated_with'):
        notes.append("Kept n-1 result calculated with the {}; now: the {}.".format(
            entry['calculated_with'][len('n-1 filter: '):] if entry['calculated_with'].startswith('n-1 filter: ')
            else entry['calculated_with'], n1_filter_text()))
    if dropped:
        notes.append("Left out of the evaluation by the current n-1 filters: {} contingenc{} ({}). Contingencies that "
                     "were 'Not analysed' at the calculation can only be added by calculating again.".format(
                         len(dropped), 'y' if len(dropped) == 1 else 'ies', clip_text(', '.join(dropped), 300)))
    result = {'status': 'EVALUATED', 'times': len(reference['times']), 'contingencies': len(reference['contingencies']),
              'kind': entry['kind'],
              'details': notes + [n1_data_text(N1_REFERENCE, entry['reference'], reference, entry.get('qds_steps'))]}
    requested = sorted(entry['reference'].get('window_times') or reference['times'])
    reference_source = LoadedSweep(reference)
    with RUN_STATS.measure("n-1 statistics"):
        result['reference_statistics'] = level_statistics(run_id, N1_REFERENCE, reference_source, requested)
    result['requested_times'] = requested
    result['result_objects'] = [(N1_REFERENCE, entry['reference'].get('kept'))]
    if entry['kind'] != N1_PRIME or entry.get('scenario') is None:
        result.update(kind=N1_REFERENCE, comparison=compare_n1(reference, reference))
        result['summary'] = 'n-1 reference: ' + _n1_reference_text(result['comparison'])
        with RUN_STATS.measure("n-1 statistics"):
            result['statistics'] = dict(compare_scenario(run_id, plan['id'], reference_source, reference_source, requested,
                                                         contingency_elements=elements_of), level=N1_REFERENCE)
        return result
    scenario, _ = drop_contingencies(load_n1(entry['scenario']), entry.get('filtered_out') or {})
    result['details'].append(n1_data_text(N1_PRIME, entry['scenario'], scenario, entry.get('qds_steps'), reference))
    switched_off = {component for record in plan['members'] for component in record.get('component_keys') or ()}
    with RUN_STATS.measure("classify (n-1)' against n-1"):
        result['comparison'] = compare_n1(reference, scenario, switched_off, elements_of)
    RUN_STATS.count("n1_classified", sum(result['comparison']['counts'].values()))
    result['summary'] = "(n-1)' against n-1: " + n1_summary(result['comparison'])
    result['result_objects'].append((N1_PRIME, entry['scenario'].get('kept')))
    with RUN_STATS.measure("n-1 statistics"):
        result['statistics'] = compare_scenario(run_id, plan['id'], reference_source, LoadedSweep(scenario), requested,
                                                switched_off, elements_of)
    return result


def run_n1_case(command, plan, request, records, grid, excluded, elements_of, prime, references, label=None):
    """Both phases at once for one case (no kept copies): used where nothing has to be kept."""
    return evaluate_n1_case(calculate_n1_case(command, plan, request, records, grid, excluded, prime, references,
                                              label=label), plan, elements_of)
