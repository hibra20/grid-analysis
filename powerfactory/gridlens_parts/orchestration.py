# ---------------------------------------------------------------------------
# Calculation and evaluation orchestration
# ---------------------------------------------------------------------------


def calculate_n1(app, study_case, qds, request, records, ready, logger, study_time_state, result_objects, grid='qds'):
    """Phase 1 of n-1 and, if requested, (n-1)' for every ready planning case: {case id: entry}.

    Every sweep is kept as a copy (OA_<stamp>_<case>_N1 and _N1P) and
    read in phase 2. A case that cannot be calculated gets status NOT
    EVALUATED with the reason and the others continue; a state that cannot be
    restored stops the run. Cases with the same outages and windows share one
    calculation.
    """
    prime = N1_PRIME in (request.get('assessments') or ())
    # With n-0 the n-1 study times are the QDS steps; without it (n-1 only) the caller passes the n-1 time grid.
    grid = qds_grid(qds) if grid == 'qds' else grid
    command, reason = _n1_command(app, study_case, grid, logger)
    if reason:
        logger.write("CALCULATION", "n-1 is not evaluated: {}.".format(reason), 4, "WARNING")
        return {plan['id']: {'status': 'NOT EVALUATED', 'reason': reason, 'times': 0} for plan in ready}
    equipment = contingency_equipment(command)
    filtered = excluded_contingencies(equipment)
    excluded = [outage for outage, _ in equipment
                if object_key(outage) in filtered and safe_attr(outage, 'outserv', 0) in (0, False)]
    elements_of = {object_key(outage): {object_key(element) for element in elements} for outage, elements in equipment}
    logger.write("CALCULATION", "{} with contingency analysis '{}': {} contingencies, {} set to 'Not analysed' for the "
                 "run by the {}.".format(N1_PRIME + " against n-1" if prime else N1_REFERENCE, object_name(command),
                                         len(equipment), len(excluded), n1_filter_text()), 4)
    if excluded:
        logger.detail("Not analysed for the run: {}.".format(clip_text(", ".join(
            "{} ({})".format(object_name(outage), filtered[object_key(outage)]) for outage in excluded), 600)), verbosity=LOG_DETAILED)
    entries, references, done = {}, {}, {}
    for plan in ready:
        if plan['fingerprint'] in done:
            entries[plan['id']] = done[plan['fingerprint']]
            continue
        logger.case("n-1 · Case {} · {}".format(plan['id'], plan['name']))
        started = time.monotonic()
        try:
            entry = calculate_n1_case(command, plan, request, records, grid, excluded, prime, references,
                                      (study_case, result_objects.name_for(plan['id'])), logger=logger)
        except StateRestoreError:
            raise
        except OutageAssessmentError as exc:
            entry = {'status': 'NOT EVALUATED', 'reason': str(exc), 'times': 0, 'error': exc}
        clock_errors = _restore_study_time(study_time_state, logger, "CALCULATION", 4)
        if clock_errors:
            raise OutageAssessmentError("The initial Study Case time could not be restored after the n-1 run of {}: {}.".format(
                plan['id'], "; ".join(clock_errors)))
        if entry['status'] == 'CALCULATED':
            entry['elements_of'] = elements_of
            entry['filtered_out'] = dict(filtered)
            for kind, sweep in ((N1_REFERENCE, entry['reference']), (N1_PRIME, entry['scenario'])):
                if sweep and sweep.get('applied'):
                    logger.detail("{}: {}".format(kind, sweep['applied']), verbosity=LOG_DETAILED)
                    logger.detail("{}: time sweep read back before the run: {}".format(kind, sweep.get('settings', '-')), verbosity=LOG_DETAILED)
                    logger.detail("{}: study times calculated: {}".format(kind, times_text(sweep.get('calculated_times') or ())), verbosity=LOG_DETAILED)
            if any(sweep and sweep.get('failure') for sweep in (entry['reference'], entry['scenario'])):
                logger.detail("Partial result for {} requested study time(s) in {:.1f}s.".format(
                    entry['times'], time.monotonic() - started), "WARNING")
            else:
                logger.detail("Calculated at {} study time(s) in {:.1f}s.".format(entry['times'], time.monotonic() - started))
        else:
            logger.detail("n-1 not evaluated: {}".format(entry['reason']), "WARNING")
            log_error_details(logger, entry.pop('error', None), "WARNING")
        entries[plan['id']] = done[plan['fingerprint']] = entry
    return entries


def evaluate_n1(entries, request, ready, results, logger):
    """Phase 2 of n-1: read every kept n-1 result and classify; the entry goes to result['n1']."""
    by_id = {result['id']: result for result in results}
    done = {}
    for plan in ready:
        entry = entries.get(plan['id'])
        result = by_id.get(plan['id'])
        if entry is None or result is None:
            continue
        if id(entry) not in done:
            if entry.get('status') == 'CALCULATED':
                logger.case("n-1 evaluation · Case {} · {}".format(plan['id'], plan['name']))
            try:
                done[id(entry)] = evaluate_n1_case(entry, plan, entry.get('elements_of') or {}, request.get('run_id') or '')
            except OutageAssessmentError as exc:
                done[id(entry)] = {'status': 'NOT EVALUATED', 'reason': str(exc), 'times': 0}
            evaluated = done[id(entry)]
            for line in evaluated.get('details') or ():
                logger.detail(line)
            if evaluated['status'] == 'EVALUATED':
                logger.detail("{} at {} study time(s).".format(evaluated['summary'], evaluated['times']))
            elif entry.get('status') == 'CALCULATED':
                logger.detail("n-1 not evaluated: {}".format(evaluated['reason']), "WARNING")
        result['n1'] = dict(done[id(entry)])


def evaluate_runs(runs, request, logger):
    """Phase 2 of the QDS: REF first, then every case from its kept result object, compared with REF."""
    results, by_id, reference = [], {}, None
    OFFLINE.clear()
    for run in runs:
        if run['id'] == REFERENCE_CASE_ID:
            logger.case("Evaluation · {} · {}".format(REFERENCE_CASE_ID, run.get('name', REFERENCE_NAME)))
            if run.get('failed'):
                raise OutageAssessmentError(run['failed'])
            reference = evaluate_qds(run, run.get('description', ''), None, logger)
            set_offline(reference)
            if reference.get('status') == CONVERGED:
                reference_episodes(reference)
            reference['run_note'] = run.get('run_note', '')
            results.append(reference)
            check_run_budget(results)
            continue
        if run.get('reuse_of'):
            source = by_id.get(run['reuse_of'])
            if source is not None and source['status'] == CONVERGED:
                logger.case("Evaluation · Case {} · {}".format(run['id'], run['plan']['name']))
                logger.detail("Same outages and windows as {}; its result is reused.".format(source['id']))
                results.append(_reused_result(source, run['plan'], request))
                continue
            run = dict(run, failed='the case it shares its result with ({}) could not be evaluated'.format(run['reuse_of']))
        result = evaluate_case(run, reference, logger)
        by_id[run['id']] = result
        results.append(result)
        check_run_budget(results)
    return results


# ---------------------------------------------------------------------------
# Kept-run lookup and result quality checks
# ---------------------------------------------------------------------------

RESULTS_CALCULATE = 'Calculate now'


def stamp_text(stamp):
    """'261023-120000' as '2026-10-23 12:00:00'."""
    try:
        return datetime.strptime(stamp, "%y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return str(stamp)


KEPT_STAMP = re.compile(r'^' + re.escape(SNAPSHOT_PREFIX) + r'(\d{6}-\d{6})_')


def kept_stamps(study_case):
    """The stamps of earlier GridLens runs whose result objects are kept in the study case, newest first."""
    stamps = set()
    for obj in _contents(study_case, '*.ElmRes'):
        match = KEPT_STAMP.match(object_name(obj))
        if match:
            stamps.add(match.group(1))
    return sorted(stamps, reverse=True)


def _kept_n1_sweep(objects, name, times, step, fingerprint):
    obj = objects.get(name)
    if obj is not None:
        return {'kept': obj, 'recording_limits': recording_limits_of(obj), 'window_times': times,
                'step_seconds': step}
    pattern = re.compile(re.escape(name) + r'_B\d+')
    parts = [{'kept': objects[key], 'recording_limits': recording_limits_of(objects[key])}
             for key in sorted(objects) if pattern.fullmatch(key) and result_fingerprint(objects[key]) == fingerprint]
    return _combined_sweep(parts, times, step) if parts else None


def kept_runs(study_case, stamp, request, ready, logger, grid=None, n0=True):
    """Phase 1 without a calculation: the runs and n-1 entries from the result objects of an earlier run.

    Every object is found by its name OA_<stamp>_<case>; a case whose
    outages or windows changed since (another fingerprint) or whose object is
    missing is not evaluated, with the reason. A changed REF stops the run.
    """
    objects = {object_name(obj): obj for obj in _contents(study_case, '*.ElmRes')}
    prefix = "{}{}_".format(SNAPSHOT_PREFIX, stamp)
    logger.write("CALCULATION", "Re-evaluating the kept results of the run {}: no calculation, PowerFactory is not "
                 "changed.".format(stamp), 4, verbosity=LOG_COMPACT)
    runs = []
    if setting_value('run_reference') and n0:
        obj = objects.get(prefix + REFERENCE_CASE_ID)
        if obj is None:
            raise OutageAssessmentError("The run {} kept no reference result object '{}'.".format(stamp, prefix + REFERENCE_CASE_ID))
        if result_fingerprint(obj) is None:
            raise OutageAssessmentError('The kept reference has no verifiable fingerprint. Calculate again.')
        if result_fingerprint(obj) != reference_fingerprint(request):
            raise OutageAssessmentError("The fixed background outages changed since the run {}, so its reference does not fit "
                                "the cases any more. Calculate again.".format(stamp))
        runs.append({'id': REFERENCE_CASE_ID, 'name': REFERENCE_NAME, 'snapshot': obj, 'elapsed': 0.0,
                     'result_object': object_name(obj), 'description': 'Kept reference of the run {}.'.format(stamp),
                     'run_note': 'evaluated from the kept result object'})
    found_by_fingerprint = {}
    n1 = {}
    prime = N1_PRIME in (request.get('assessments') or ())
    commands = _contents(study_case, '*.' + N1_COMMAND_CLASS)
    elements_of = _equipment_map(commands)
    filtered = excluded_contingencies([pair for command in commands for pair in contingency_equipment(command)])
    for plan in ready:
        info = _case_info(plan)
        obj = objects.get(prefix + plan['id'])
        if n0 and obj is None and plan['fingerprint'] in found_by_fingerprint:
            runs.append({'id': plan['id'], 'plan': plan, 'reuse_of': found_by_fingerprint[plan['fingerprint']]})
            n1[plan['id']] = n1.get(found_by_fingerprint[plan['fingerprint']], {'status': 'NOT EVALUATED',
                                                                                'reason': 'no kept n-1 result', 'times': 0})
            continue
        if not n0:
            pass  # n-1 only: no QDS result object is read
        elif obj is None:
            runs.append(dict(info, failed="the run {} kept no result object '{}'".format(stamp, prefix + plan['id'])))
        elif result_fingerprint(obj) is None:
            runs.append(dict(info, failed='its kept result has no verifiable fingerprint; calculate again',
                             result_object=object_name(obj)))
        elif result_fingerprint(obj) != plan['fingerprint']:
            runs.append(dict(info, failed="its outages or windows changed since the run {}; calculate again".format(stamp),
                             result_object=object_name(obj)))
        else:
            found_by_fingerprint[plan['fingerprint']] = plan['id']
            runs.append(dict(info, snapshot=obj, elapsed=0.0, result_object=object_name(obj),
                             run_note='evaluated from the kept result object of the run {}'.format(stamp)))
        if N1_REFERENCE in (request.get('assessments') or ()):
            window_times = n1_study_times([plan['windows'][record['key']] for record in plan['members']],
                                          grid) if grid else None
            step = grid[2] if grid else None
            name, fingerprint = prefix + plan['id'], plan['fingerprint']
            reference = _kept_n1_sweep(objects, name + '_N1', window_times, step, fingerprint)
            scenario = _kept_n1_sweep(objects, name + '_N1P', window_times, step, fingerprint) if prime else None
            if reference is None or (prime and scenario is None):
                n1[plan['id']] = {'status': 'NOT EVALUATED', 'times': 0,
                                  'reason': "the run {} kept no {} result for this case".format(
                                      stamp, N1_REFERENCE if reference is None else N1_PRIME)}
            else:
                n1[plan['id']] = {'status': 'CALCULATED', 'times': 0, 'elements_of': elements_of,
                                  'filtered_out': filtered, 'calculated_with': n1_filter_of(reference['kept']),
                                  'kind': N1_PRIME if prime else N1_REFERENCE,
                                  'reference': reference, 'scenario': scenario}
    return runs, n1


def outage_quality(payload, results):
    """One Model Quality row per case: did each of its planned outages take effect in the results?"""
    for result in results:
        checks = result.get('outage_checks')
        if not checks:
            continue
        doubtful = [(name, status) for name, status, _ in checks if status in (OUTAGE_NO_EFFECT, OUTAGE_UNCHECKED)]
        counts = ', '.join('{} {}'.format(sum(1 for _, found, _ in checks if found == status), status)
                           for status in (OUTAGE_APPLIED, OUTAGE_EFFECT, OUTAGE_NO_EFFECT, OUTAGE_UNCHECKED)
                           if any(found == status for _, found, _ in checks))
        detail = '; '.join('{}: {}'.format(clip_text(name, 40), status) for name, status in doubtful[:3])
        _quality(payload, 'outages_' + result['id'], 'Outages applied ' + result['id'],
                 'WARNING' if doubtful else 'PASS', counts + ('. ' + detail + '.' if detail else '.'), result['id'])


def persistence_quality(payload, results):
    """One Model Quality row per case whose outages stay in effect after their windows."""
    for result in results:
        lasting = [entry for entry in result.get('outage_persistence') or () if entry[1]]
        if lasting:
            _quality(payload, 'outages_after_' + result['id'], 'Outage in effect after its window ' + result['id'],
                     'WARNING', '; '.join('{}: {:g} h after its window end{}'.format(
                         clip_text(name, 40), stretch, ', until the end of the period' if not back else '')
                         for name, stretch, _total, _until, back in lasting[:3])
                     + '. The switching state persists in the QDS; time steps after the window are assessed as '
                       'effect outside the window.', result['id'])


def n1_quality(payload, results):
    """One Model Quality row per case with an n-1 entry."""
    for result in results:
        entry = result.get('n1')
        if not entry:
            continue
        if entry['status'] != 'EVALUATED':
            _quality(payload, 'n1_' + result['id'], 'n-1 ' + result['id'], 'WARNING',
                     'Not evaluated: {}'.format(entry['reason']), result['id'])
            continue
        counts = entry['comparison']['counts']
        worst = sorted((item['worst'] for item in entry['comparison']['elements'].values()),
                       key=lambda item: N1_SEVERITY.index(item['status']))
        caused = [item for item in worst if item['status'] in ('NEW', 'WORSENED')] if entry['kind'] == N1_PRIME else []
        status = 'FAIL' if caused else 'WARNING' if any(counts.get(key) for key in ('FAILED', 'NOT_EVALUATED', 'NOT_COMPARABLE')) else 'PASS'
        detail = '; '.join('{} {} ({}, contingency {})'.format(item['status'], clip_text(_element_name(item, entry), 40),
                                                                 item['identity']['quantity'], clip_text(item['contingency_name'], 40))
                           for item in caused[:3])
        _quality(payload, 'n1_' + result['id'], 'n-1 ' + result['id'], status,
                 '{} at {} study time(s), {} contingencies.{}'.format(entry['summary'], entry['times'], entry['contingencies'],
                                                                     ' Caused: ' + detail + '.' if detail else ''), result['id'])


def _element_name(item, entry):
    element = item['identity']['element']
    return entry['comparison']['elements'].get((element, item['identity']['quantity']), {}).get('name', element)


# ---------------------------------------------------------------------------
# Application entry points
# ---------------------------------------------------------------------------


def execute_outage_assessment(app, result_consumer=None, journal=None):
    """_execute_outage_assessment with the restore journal at `journal` (a file path; None: none)."""
    global RESTORE_JOURNAL
    RESTORE_JOURNAL = RestoreJournal(journal) if journal else None
    try:
        return _execute_outage_assessment(app, result_consumer)
    finally:
        RESTORE_JOURNAL = None


def _execute_outage_assessment(app, result_consumer=None):
    """Execute one assessment in the active PowerFactory study case.

    Resolve and validate the request before calculation. Keep native results,
    restore written settings, then evaluate and publish the report tables.
    Return table row counts; a standalone run returns the built counts without
    publication. Cancellation and runtime failures propagate to the entry point.
    """
    global RUN_STATS
    RUN_STATS = RunStats()
    reset_run_context()
    set_log_level(saved_log_level(app))
    logger = RunLogger(app)
    RUN_CONTEXT['logger'] = logger
    logger.step(1, "Startup and context")
    logger.write(
        "STARTUP", "GridLens publisher {} started.".format(PUBLISHER_VERSION), 1, verbosity=LOG_COMPACT)
    script = app.GetCurrentScript()
    study_case = app.GetActiveStudyCase()
    if script is None:
        raise OutageAssessmentError("No active ComPython script was found.")
    if study_case is None:
        raise OutageAssessmentError(
            "No active study case was found. Activate a study case and retry.")
    # Calculation and publication are separate: without an IntReport above the
    # script GridLens calculates, builds and checks every report table and logs
    # the results, but publishes nothing.
    report = script.GetParent()
    if result_consumer is not None:
        report = None
        logger.write("CONTEXT", "Dashboard mode: native import and original assessment; no report publication.", 1)
    elif report is None or class_name(report) != "IntReport":
        report = None
        logger.write("CONTEXT", "This ComPython is not below an IntReport: GridLens calculates and builds the report "
                     "tables but does not publish them (standalone run). Place it below the IntReport to publish.", 1)
    if RESTORE_JOURNAL is not None:
        # Before anything is read: an outage still 'Ignored' from a dead run would otherwise count as disabled.
        restore_interrupted_run(app, study_case, RESTORE_JOURNAL, logger)
        if RESTORE_JOURNAL.failure:
            logger.write("CONTEXT", "The restore journal {} cannot be written ({}): a change made by this run can "
                         "only be put back while PowerFactory keeps running.".format(
                             RESTORE_JOURNAL.path, RESTORE_JOURNAL.failure), 1, "WARNING")
    try:
        qds = app.GetFromStudyCase("ComStatsim")
    except Exception:
        qds = None
    original_result = safe_attr(qds, "results") if qds is not None else None
    if qds is None:
        # n-0 needs the quasi-dynamic simulation; n-1 only does not (checked once the assessments are chosen).
        logger.write("CONTEXT", "No ComStatsim was found in the active study case: only n-1 can be calculated "
                     "(untick n-0 in the case manager).", 1, "WARNING")
    elif original_result is None:
        logger.write("CONTEXT", "ComStatsim.results is empty. The first run (REF) lets PowerFactory bind its own result "
                     "object; if it binds none, GridLens creates an empty one in the study case. Nothing to do.",
                     1, "WARNING")
    elif object_name(original_result).startswith(SNAPSHOT_PREFIX):
        # The QDS writes into the bound result object; a kept run would be overwritten.
        raise OutageAssessmentError(
            "ComStatsim.results is bound to '{}', a kept result object of an earlier GridLens run; the QDS would "
            "overwrite it. No calculation was started.".format(object_name(original_result)),
            details=["Bound result object: " + object_key(original_result)],
            hint="Bind ComStatsim.results to another result object, or run the quasi-dynamic simulation once by hand "
                 "so that PowerFactory binds its own, then run GridLens again.")
    option_found, original_option = _read_setting(qds, PLANNED_OUTAGE_OPTION) if qds is not None else (True, None)
    if not option_found:
        raise OutageAssessmentError(
            "The active ComStatsim does not expose the 'Planned Outages' "
            "option [{}]. GridLens cannot control whether PowerFactory applies "
            "planned outages, so no calculation was started.".format(
                PLANNED_OUTAGE_OPTION))
    study_time_state = _capture_study_time(app)
    logger.write(
        "CONTEXT",
        "Study case '{}'; QDS '{}'; result '{}'; reference flag {}."
        .format(object_name(study_case), object_name(qds),
                object_name(original_result), setting_value('run_reference')), 2)
    _log_context(app, study_case, qds, original_result, logger)
    logger.step(2, "ComStatsim settings")
    if qds is not None:
        _log_qds_settings(qds, original_result, study_time_state, logger)
    period = qds_period(qds) if qds is not None else (None, None)
    results = []
    result_objects = ResultStore(study_case=study_case)
    state_errors = []
    logger.step(3, "Planned outages and planning cases")
    with RUN_STATS.measure("read planned outages"):
        records, candidates = classify_planned_outages(app, logger, period)
    assign_definitions(records)
    # Read only, for the network scope of the case manager.
    with RUN_STATS.measure("read grids and contingencies"):
        grids = project_grids(app)
        # n-1 always defines its own contingencies from the n-1 filter (_n1_command); the preview shows those.
        contingencies = defined_contingencies(app)
        elements = []
        kept = kept_stamps(study_case)
    with RUN_STATS.wait():
        request = obtain_case_request(app, records, candidates, period, logger, qds_time_info(qds, period), grids,
                                      contingencies, kept, elements)
    # n-0 is the quasi-dynamic simulation (ComStatsim), n-1 the contingency analysis with its own time sweep
    # (ComSimoutage). Without n-0 no QDS runs: the n-1 study times then come from the outage windows.
    n0 = 'n-0' in (request.get("assessments") or ['n-0'])
    if n0 and qds is None:
        raise OutageAssessmentError(
            "No ComStatsim was found in the active study case, so n-0 (the quasi-dynamic simulation) cannot be "
            "calculated.", hint="Configure the quasi-dynamic simulation, or untick n-0 in the case manager to "
                                "calculate n-1 only.")
    if not n0:
        RUN_CONTEXT['n1_steps'] = 'n-1 time steps'
    set_log_level(request.get("log_level"))
    # The settings are fixed here, after the case manager has closed, and apply to the whole run.
    request["settings_snapshot"] = activate_settings(request.get("settings"))
    logger.write("SETTINGS", "Settings {} with classification rules {}: {}.".format(
        SETTINGS_VERSION, CLASSIFICATION_VERSION, overrides_text(request["settings_snapshot"]["overrides"])), 3)
    request["contingency_scope"] = contingency_scope_text(contingencies, current_setting("contingency_grids"),
                                                          current_setting("monitoring_grids"))
    logger.write("SETTINGS", "Report filter: {}. Contingencies: {} {}.".format(
        grid_scope_text(), request["contingency_scope"], n1_filter_text()), 3)
    if follows_outages() or not n0:
        follow_outage_statuses(records, logger)
    _log_plan(logger, request)
    ready = [plan for plan in request["cases"] if plan["status"] == PLAN_READY]
    logger.step(4, "Calculation (phase 1): every run into its kept result object")
    qds_guard = StateGuard()
    default_monitors = []
    span = None
    runs = []
    n1_runs = {}
    evaluate_stamp = request.get("evaluate_stamp")
    # The run ID of both reports: the stamp of the result objects the run keeps (or re-evaluates).
    request["run_id"] = evaluate_stamp or result_objects.stamp
    n1_grid = None if n0 else n1_only_grid(ready)
    try:
        if evaluate_stamp:
            runs, n1_runs = kept_runs(study_case, evaluate_stamp, request, ready, logger,
                                      span_grid(qds, ready) if n0 else n1_grid, n0)
        elif not n0:
            request["qds_run_period"] = ("No quasi-dynamic simulation in this run: n-0 is not ticked, n-1 only. The n-1 "
                                         "time sweep samples the outage windows every {} min.".format(
                                             setting_value('n1_step')))
            logger.write("CALCULATION", "n-0 is not ticked: no quasi-dynamic simulation (ComStatsim) runs. n-1 is "
                         "calculated with the contingency analysis alone; its time sweep samples the windows of the "
                         "planned outages every {} min ({}).".format(
                             setting_value('n1_step'), 'grid {} to {}'.format(_format_pf_time(n1_grid[0]), _format_pf_time(
                                 n1_grid[1])) if n1_grid else 'no outage window is known'), 4, verbosity=LOG_COMPACT)
            if N1_REFERENCE not in (request.get("assessments") or ()):
                logger.write("CALCULATION", "n-1 is not calculated: it is not ticked.", 4, "WARNING")
            elif not ready:
                logger.write("CALCULATION", "n-1 is not calculated: no planning case can be calculated.", 4, "WARNING")
            else:
                n1_runs = calculate_n1(app, study_case, qds, request, records, ready, logger, study_time_state,
                                       result_objects, grid=n1_grid)
        else:
            if RESTORE_JOURNAL is not None:
                if original_result is not None:
                    RESTORE_JOURNAL.note(original_result, 'monitors', 0, 1)
                RESTORE_JOURNAL.note(qds, PLANNED_OUTAGE_OPTION, original_option, 0, 1)
            default_monitors = ensure_default_variables(original_result, logger)
            enable_parallel_computation(qds_guard, qds, logger)
            span = set_qds_span(qds_guard, qds, ready, logger)
            request["qds_run_period"] = (
                "QDS period {}, set for the run from the first planned outage of the calculated cases to one QDS "
                "step after the last (as set in ComStatsim: {}).".format(qds_period_text(span["span"]), span["before"])
                if span else "QDS period as set in ComStatsim: {} [{}].".format(qds_period_text(qds_period(qds)),
                                                                                 qds_period_source(qds)))
            if setting_value('run_reference'):
                runs.append(_calculate_reference(app, study_case, qds, request, records, original_result, logger,
                                                 result_objects, study_time_state))
            if ready:
                if not _set_scalar_attribute(qds, PLANNED_OUTAGE_OPTION, 1):
                    raise OutageAssessmentError(
                        "The 'Planned Outages' option [{}] could not be switched "
                        "on, so no case run was started.".format(
                            PLANNED_OUTAGE_OPTION))
                logger.write(
                    "CALCULATION",
                    "Switched the 'Planned Outages' option [{}] on; every planning "
                    "case is calculated with exactly its own planned outages, one "
                    "after the other.".format(PLANNED_OUTAGE_OPTION), 4, verbosity=LOG_DETAILED)
                calculated = {}
                for plan in ready:
                    source = calculated.get(plan["fingerprint"])
                    if source is not None and not source.get("failed"):
                        logger.case("Case {} · {}".format(plan["id"], plan["name"]))
                        logger.detail("Same outages and windows as {}; its result is reused, no QDS run.".format(source["id"]))
                        runs.append({"id": plan["id"], "plan": plan, "reuse_of": source["id"]})
                        RUN_STATS.count("reused_cases")
                        continue
                    run = _calculate_case(app, study_case, qds, plan, request, records, original_result, logger,
                                          result_objects, study_time_state)
                    calculated.setdefault(plan["fingerprint"], run)
                    runs.append(run)
            else:
                logger.write(
                    "CALCULATION",
                    "No planning case can be calculated; the case runs were skipped.", 4, "WARNING")
            if N1_REFERENCE not in (request.get("assessments") or ()):
                logger.write("CALCULATION", "n-1 is not calculated: it is not ticked in the case manager "
                             "(Assessments: n-1, (n-1)').", 4, verbosity=LOG_DETAILED)
            elif not ready:
                logger.write("CALCULATION", "n-1 is not calculated: no planning case can be calculated.", 4, "WARNING")
            else:
                n1_runs = calculate_n1(app, study_case, qds, request, records, ready, logger, study_time_state,
                                       result_objects)
    except BaseException:
        # The restore step follows; the failure report names where the run was when it failed.
        RUN_CONTEXT['failed_at'] = (RUN_CONTEXT.get('step'), RUN_CONTEXT.get('case'))
        raise
    finally:
        logger.step(5, "Restore and clean-up")
        restoring = time.monotonic()
        logger.write("RESTORE", "Restoring the original PowerFactory state.", 5, verbosity=LOG_DETAILED)
        state_errors.extend(_restore_study_time(study_time_state, logger))
        monitor_errors = restore_default_variables(default_monitors, logger) if default_monitors else []
        state_errors.extend(monitor_errors)
        if RESTORE_JOURNAL is not None and original_result is not None and not monitor_errors:
            RESTORE_JOURNAL.discard((object_key(original_result), 'monitors'))
        if qds is not None:
            option_errors = _restore_planned_outage_option(qds, original_option, logger)
            state_errors.extend(option_errors)
            if RESTORE_JOURNAL is not None and not option_errors:
                RESTORE_JOURNAL.restored(qds, PLANNED_OUTAGE_OPTION, original_option)
            state_errors.extend(_restore_qds_span(qds_guard, qds, span, logger))
            _log_results_binding(qds, original_result, logger)
        _log_kept_results(result_objects, logger)
        RUN_CONTEXT['restore'] = ("NOT fully restored: " + "; ".join(state_errors)) if state_errors else (
            "restored and verified (Study Case time, default variables, 'Planned Outages' option, QDS period and "
            "parallel computation, every value GridLens wrote)")
        RUN_STATS.add("restore PowerFactory state", time.monotonic() - restoring)
    if state_errors:
        raise OutageAssessmentError(
            "GridLens could not fully restore PowerFactory state: {}. Stop and "
            "verify the study case manually before continuing.".format(
                "; ".join(state_errors)))
    logger.write("RESTORE", "Original PowerFactory state restored and verified.", 5, verbosity=LOG_COMPACT)
    imported = None
    if result_consumer is not None:
        imported = result_consumer({
            "app": app, "study_case": study_case, "qds": qds,
            "request": request, "runs": runs, "n1_runs": n1_runs,
            "result_objects": result_objects, "logger": logger, "span": span,
            "n0": n0, "n1_grid": n1_grid,
        })
        # Dashboard mode (user decision 2026-11-21): PowerFactory only calculates and exports the native results
        # to the database; the dashboard does every evaluation. Phase 2 below (which holds the values of every
        # case in memory, ~45 bytes per value) is not run.
        return imported
    logger.step(6, "Evaluation (phase 2): reading and comparing the kept result objects")
    if open_column_buffer(app) is None:
        logger.write("EXTRACTION", "No IntVec could be created in this ComPython, so results are read value by value "
                     "(slow). The run summary counts these reads.", 6, "WARNING")
    try:
        results = evaluate_runs(runs, request, logger)
        if not n0:
            # n-1 only: one result per calculated case without QDS data; its n-1 entry follows.
            results = [n0_skipped_case(_case_info(plan)) for plan in ready]
        if n1_runs:
            evaluate_n1(n1_runs, request, ready, results, logger)
    finally:
        close_column_buffer()
    for result in results:
        release_values(result)
    with RUN_STATS.measure("judge the cases"):
        check_run_budget(results)
        apply_reference(results)
        judge_cases(results)
    logger.step(7, "Results and report publication")
    with RUN_STATS.measure("log the results"):
        _log_results(logger, results, request)
    try:
        project = app.GetActiveProject()
    except Exception:
        project = None
    if not n0:
        run_mode = "n-1 ONLY - NO QUASI-DYNAMIC SIMULATION"
    elif ready and setting_value('run_reference'):
        run_mode = "REFERENCE + PLANNING CASES"
    elif ready:
        run_mode = "PLANNING CASES ONLY"
    elif setting_value('run_reference'):
        run_mode = "REFERENCE ONLY - NO PLANNING CASE TO CALCULATE"
    else:
        run_mode = "NO CALCULATION - NO PLANNING CASE TO CALCULATE"
    building = time.monotonic()
    payload = build_cases_payload(
        study_case, results,
        object_name(project) if project else "Active PowerFactory model",
        "{} result object(s) kept in study case '{}': {}".format(
            len(result_objects), object_name(study_case), result_objects.name_for("*"))
        if result_objects else "No calculation executed",
        request, _generated_by(), run_mode)
    validate_payload(payload)
    RUN_STATS.add("build report tables", time.monotonic() - building)
    RUN_STATS.count("report_rows", sum(len(payload.get(name) or []) for name, _ in TABLES))
    _log_findings(logger, payload)
    if report is None:
        counts = {name: len(payload.get(name) or []) for name, _ in TABLES}
        logger.write(
            "COMPLETE",
            "Standalone run finished: {} report table(s) built, none published; {} planning case(s), {} calculated "
            "case(s).".format(len(counts), len(request["cases"]), len(results)), 7, verbosity=LOG_COMPACT)
        logger.table(("Table", "Rows (built, not published)"), [(name, count) for name, count in counts.items() if count], verbosity=LOG_DETAILED)
        log_run_summary(logger)
        return counts
    logger.write(
        "REPORT", "Preparing publication of {} report tables.".format(len(TABLES)), 7, verbosity=LOG_DETAILED)
    with RUN_STATS.measure("publish report tables"):
        counts = publish_report(report, payload, log=lambda message: logger.write(
            "REPORT", message, 7, verbosity=LOG_STANDARD if message.startswith('Publication finished') else LOG_DETAILED))
    logger.write(
        "COMPLETE",
        "Report published successfully: {} table(s), {} planning case(s), "
        "{} calculated case(s). Generate the report now from the IntReport "
        "'{}' that contains this script.".format(
            len(counts), len(request["cases"]), len(results), object_name(report)), 7, verbosity=LOG_COMPACT)
    logger.table(
        ("Table", "Rows"),
        [(name, count) for name, count in counts.items() if count], verbosity=LOG_DETAILED)
    log_run_summary(logger)
    return counts


# Said when a run fails without publication: generating the report then
# fails in PowerFactory with "exit with error, see ReportsNet.log" because the
# Scripted... tables do not exist.
NO_REPORT_DATA = ("No report tables were published in this run. GridLens ends with exit code {} so that "
                  "PowerFactory does not generate the report from them; generating it by hand would fail with "
                  "'Scripted... not found' (see ReportsNet.log). Generate the report only after a run that ends "
                  "with 'Report published successfully'.")
# Exit code of the ComPython when a run ends without publication (Cancel or an
# error): not 0, so that an IntReport does not go on to render its report.
NO_REPORT_EXIT_CODE = 1


def main():
    """Connect to PowerFactory, report failures and reset the active settings."""
    try:
        import powerfactory
    except ImportError:
        print(
            "[GridLens][ERROR][STARTUP] The PowerFactory Python module is not "
            "available. Run this file from DIgSILENT PowerFactory 2026.",
            flush=True)
        return False
    app = powerfactory.GetApplication()
    if app is None:
        print(
            "[GridLens][ERROR][STARTUP] PowerFactory did not return an "
            "application object.", flush=True)
        return False
    logger = RunLogger(app)
    try:
        execute_outage_assessment(app)
        return True
    except OutageAssessmentCancelled as exc:
        logger.write("CANCELLED", "{} Report generation cancelled.".format(exc), level="INFO", verbosity=LOG_COMPACT)
        # This script can be an IntReport extension. Returning False here is
        # discarded by the top-level main() call and looks like a successful
        # extension to the host, which can then render missing or stale tables.
        # Let the cancellation reach the caller before it continues the report.
        raise
    except KeyboardInterrupt:
        logger.write(
            "ABORTED",
            "The run was cancelled. GridLens attempted to restore all state; "
            "review the RESTORE messages above before continuing.",
            level="ERROR")
    except BaseException as exc:
        logger.write(
            "FAILED",
            "{} Recommended action: correct the reported condition, verify the "
            "active study case, and run GridLens again. {}".format(
                _friendly_exception(exc), NO_REPORT_DATA.format(NO_REPORT_EXIT_CODE)), level="ERROR")
        log_failure(logger, exc)
        log_run_summary(logger)
    finally:
        # The interpreter can outlive the run; the next run starts from the defaults.
        reset_settings()
    return False


def exit_code(published):
    """0 after a published report, otherwise NO_REPORT_EXIT_CODE: Cancel or an error stops the report."""
    return 0 if published else NO_REPORT_EXIT_CODE


if __name__ == "__main__":
    code = exit_code(main())
    if code:
        # Ends the ComPython with an error code; nothing was published, so
        # the report must not be generated.
        raise SystemExit(code)
