# ---------------------------------------------------------------------------
# Network scope, calculation requests and run logging
# ---------------------------------------------------------------------------


def project_grids(app):
    """Every grid (ElmNet) of the model as (name, active), sorted by name; read only, [] when none can be read.

    Active grids come from GetCalcRelevantObjects, the others from the project's
    network data, so that every grid of the model can be chosen; equipment of
    an inactive grid is not calculated and is labelled so. The summary grid of
    a study case is no grid of the model and is left out.
    """
    found = {}
    try:
        for grid in app.GetCalcRelevantObjects('*.ElmNet') or []:
            if class_name(grid) == 'ElmNet' and object_name(grid) and not is_summary_grid(grid):
                found[object_name(grid)] = True
    except Exception as exc:
        _warn('SCOPE', "The calculation-relevant grids could not be read: {}".format(_friendly_exception(exc)))
    try:
        folder = app.GetProjectFolder('netdat') or app.GetActiveProject()
        for grid in folder.GetContents('*.ElmNet', 1) or []:
            if class_name(grid) == 'ElmNet' and object_name(grid) and not is_summary_grid(grid):
                found.setdefault(object_name(grid), False)
    except Exception as exc:
        _warn('SCOPE', "The grids of the network data folder could not be read: {}".format(_friendly_exception(exc)))
    return sorted(found.items(), key=lambda item: item[0].casefold())


def is_summary_grid(grid):
    """The "Summary Grid" every study case carries (an ElmNet stored in the IntCase); it holds no equipment."""
    try:
        return class_name(grid.GetParent()) == 'IntCase'
    except Exception:
        return False


def read_contingencies(study_case):
    """The contingencies of the study case's ComSimoutage with their equipment and grids, read only.

    None when the study case has no contingency analysis. The equipment of a
    contingency is read with ComOutage.GetObject(line), line 0, 1, ... until
    None ("interrupted components"); nothing is executed or changed.
    """
    try:
        commands = [item for item in study_case.GetContents('*.ComSimoutage') or [] if class_name(item) == 'ComSimoutage']
    except Exception:
        commands = []
    if not commands:
        return None
    command = commands[0]
    try:
        outages = [item for item in command.GetContents('*.ComOutage') or [] if class_name(item) == 'ComOutage']
    except Exception:
        outages = []
    found = []
    for outage in outages:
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
        found.append({
            'name': object_name(outage),
            'number': safe_attr(outage, 'number'),
            'analysed': safe_attr(outage, 'outserv', 0) in (0, False),
            'elements': [object_name(element) for element in elements],
            'element_items': [(object_key(element), object_name(element), class_name(element),
                                         element_grid_name(element)) for element in elements],
            'grids': sorted({element_grid_name(element) or '(no grid)' for element in elements}, key=str.casefold),
        })
    return {'command': object_name(command), 'contingencies': found}


def contingency_scope(info, contingency_grids, monitoring_grids=()):
    """Which contingencies the grid selection keeps. None or empty for the contingency grids means every grid.

    A contingency is in scope when all of its equipment lies in the selected
    grids, partly in scope when only some does, outside when none does; with
    no grid selected every contingency is in scope. The n-1 run sets the contingencies outside to 'Not analysed'.
    """
    grids = tuple(contingency_grids or ())
    scope = {'grids': grids, 'in': [], 'partly': [], 'outside': [], 'unknown': [], 'not_analysed': []}
    for contingency in (info or {}).get('contingencies') or ():
        if not contingency['analysed']:
            scope['not_analysed'].append(contingency['name'])
            continue
        if not contingency['grids']:
            scope['unknown'].append(contingency['name'])
            continue
        inside = [grid in grids for grid in contingency['grids']] if grids else [True]
        scope['in' if all(inside) else 'partly' if any(inside) else 'outside'].append(contingency['name'])
    return scope


def contingency_scope_text(info, contingency_grids, monitoring_grids=()):
    """One line for preview, log and report."""
    if info is None:
        return 'no contingency analysis (ComSimoutage) in the active study case'
    scope = contingency_scope(info, contingency_grids, monitoring_grids)
    total = len(info['contingencies'])
    if info.get('defined'):
        return '{} contingencies in scope ({}), {} of {} in the network: GridLens defines {}.'.format(
            len(scope['in']), ', '.join(scope['grids']) if scope['grids'] else 'every grid', len(scope['in']), total,
            DEFINED_CONTINGENCIES)
    parts = ['{} of {} contingencies of {!r} in scope ({})'.format(
        len(scope['in']), total, info['command'], ', '.join(scope['grids']) if scope['grids'] else 'every grid')]
    for key, label in (('partly', 'partly outside'), ('outside', 'outside'), ('unknown', 'equipment not readable'),
                       ('not_analysed', 'already "Not analysed"')):
        if scope[key]:
            parts.append('{} {}'.format(len(scope[key]), label))
    return '; '.join(parts) + ". Applied to the n-1 run: the contingencies outside are 'Not analysed' for the run."


def qds_time_info(qds, period):
    """(label, value) lines of the ComStatsim time base for the Settings tab; read only, nothing is written."""
    start, end = period
    lines = [('QDS start', _format_pf_time(start) if start is not None else 'not readable'),
             ('QDS end', _format_pf_time(end) if end is not None else 'not readable')]
    if qds is not None:
        parts = []
        for label, attribute in QDS_CORE_SETTINGS:
            found, value = _read_setting(qds, attribute)
            parts.append('{} [{}] = {}'.format(label, attribute, _format_setting_value(value) if found else 'not exposed'))
        lines.append(('QDS time step', '; '.join(parts)))
    else:
        lines.append(('QDS time step', 'as set in the active ComStatsim (not passed to this window)'))
    source = qds_period_source(qds) if qds is not None else 'ComStatsim period'
    lines += [('Time definition', '{}, shown in the local time of this computer'.format(source)),
              ('Calculated period', 'the complete ComStatsim period with its time step, in every run; nothing is shortened')]
    return lines


def qds_period_text(period):
    """'2016-07-01 00:00 - 2016-08-01 00:00' for the ComStatsim period, as the case manager shows it."""
    start, end = period
    if start is None or end is None:
        return 'not readable from ComStatsim'
    return '{} - {}'.format(_format_pf_time(start), _format_pf_time(end))


def saved_log_level(app):
    """The log level saved with the cases of the active project, so that steps 1 to 3 already use it."""
    try:
        saved = load_case_config(case_config_path(object_key(app.GetActiveProject())))
    except Exception:
        saved = None
    return normalized_log_level((saved or {}).get('log_level'))


def obtain_case_request(app, records, candidates, period, logger, qds_info=None, grids=None,
                        contingencies=CONTINGENCIES_NOT_READ, kept=(), elements=()):
    """The planning cases of this run: from the case manager, the saved configuration or one per outage."""
    try:
        project_key = object_key(app.GetActiveProject())
    except Exception:
        project_key = "project"
    path = case_config_path(project_key)
    if CASE_SOURCE == "per_outage":
        return per_outage_request(records, candidates, period, project_key)
    saved = load_case_config(path)
    if CASE_SOURCE == "saved":
        if saved is None:
            raise OutageAssessmentError("CASE_SOURCE is 'saved' but there is no saved case configuration at {}. Open the case "
                                "manager once (CASE_SOURCE = 'gui') and save the cases.".format(path))
        return resolve_request(saved, records, period, "saved",
                               "saved configuration revision {} ({})".format(saved.get("revision"), path))
    if CASE_SOURCE != "gui":
        raise OutageAssessmentError("CASE_SOURCE must be 'gui', 'saved' or 'per_outage', not {!r}.".format(CASE_SOURCE))
    logger.write("CASES", "Opening the case manager. PowerFactory waits until it is closed; nothing has been "
                 "changed or calculated yet.", 3)
    try:
        config = run_case_manager(records, saved or empty_case_config(project_key), period, path, _generated_by(),
                                  qds_text=qds_period_text(period), qds_info=qds_info, grids=grids,
                                  contingencies=contingencies, kept=kept, elements=elements)
    except CaseManagerUnavailable as exc:
        if saved is not None:
            logger.write("CASES", "{} Using the saved configuration revision {} instead.".format(exc, saved.get("revision")), 3, "WARNING")
            return resolve_request(saved, records, period, "saved",
                                   "saved configuration revision {} (case manager unavailable)".format(saved.get("revision")))
        logger.write("CASES", "{} No saved configuration exists, so every planned outage in the simulated period is "
                     "calculated as its own case.".format(exc), 3, "WARNING")
        request = per_outage_request(records, candidates, period, project_key)
        request["source_text"] += " (case manager unavailable)"
        return request
    if config is None:
        raise OutageAssessmentCancelled("Cancelled in the case manager. Nothing was calculated and nothing was changed.")
    try:
        latest = load_case_config(path)
    except OutageAssessmentError:
        latest = None
    unsaved = latest is None or any(latest.get(name) != config.get(name)
                                    for name in ("cases", "background", "rules", "settings", "analysis_name")) or (
        normalized_log_level(latest.get("log_level")) != normalized_log_level(config.get("log_level")))
    config = dict(config)
    stamp = config.pop("evaluate_stamp", None)
    request = resolve_request(config, records, period, "gui", "case manager, configuration revision {}{}".format(
        config.get("revision") or 0, " with unsaved changes" if unsaved else ""))
    request["evaluate_stamp"] = stamp
    return request


def _log_plan(logger, request):
    logger.detail("Planning cases from: {}".format(request["source_text"]))
    logger.detail("Reference: {}".format(_reference_text(request)))
    logger.detail("Assessment: {}".format(", ".join(
        "n-0 quasi-dynamic simulation" if item == "n-0" else item for item in request.get("assessments") or ["n-0"])))
    if request.get("disabled"):
        logger.detail("Excluded from the calculation in the case manager: {}".format(", ".join(request["disabled"])))
    for warning in request.get("warnings") or ():
        logger.detail("Warning: " + warning, "WARNING")
    logger.table(("Case", "Name", "Outages", "States", "Status", "Note"), [
        (plan["id"], plan["name"], len(plan["members"]), len(plan["states"]), plan["status"],
         clip_text(plan["reason"] or "; ".join(plan["warnings"]) or "-", 90))
        for plan in request["cases"]], verbosity=LOG_COMPACT)
    for plan in request["cases"]:
        for left, right, code in plan["relations"]:
            logger.detail("{}: {} / {} -> {} ({})".format(plan["id"], left, right, code, INTERVAL_RELATIONS[code]), verbosity=LOG_DETAILED)


def _log_context(app, study_case, qds, original_result, logger):
    try:
        project = object_name(app.GetActiveProject())
    except Exception:
        project = "unknown"
    logger.detail("Project: {} | Study case: {} | ComStatsim: {}".format(
        project, object_name(study_case), object_name(qds)), verbosity=LOG_DETAILED)
    logger.detail("Result object: {} ({})".format(
        object_name(original_result), class_name(original_result) or "ElmRes"), verbosity=LOG_DETAILED)
    logger.detail("Grid scope of the script: {}".format(
        "grids whose name contains {!r}".format(GRID_NAME_FILTER)
        if GRID_NAME_FILTER else "every element (a grid selection in Settings takes precedence)"), verbosity=LOG_DETAILED)
    logger.detail("Reference case: {} | case source: {} | time base: complete ComStatsim period".format(
        "on" if setting_value('run_reference') else "off", CASE_SOURCE), verbosity=LOG_DETAILED)


def _series_overview(series):
    """Rows (category, series, highest value, element, limit violations) of one case."""
    rows = []
    for category, label, _, _ in CATEGORY_LABELS:
        items = [item for item in series if item["category"] == category]
        if not items:
            rows.append((label, "0", "-", "-", "-"))
            continue
        if category == "voltage":
            lowest = min(items, key=lambda item: item["statistics"]["min"] if item.get("statistics") else 9)
            stats = lowest.get("statistics")
            rows.append((label, str(len(items)),
                         "min {:.3f} p.u.".format(stats["min"]) if stats else "-",
                         lowest["element_name"],
                         str(sum(1 for item in items if is_critical(item, item.get("statistics"))))))
            continue
        top = max(items, key=lambda item: item["statistics"]["max"] if item.get("statistics") else -1)
        stats = top.get("statistics")
        rows.append((label, str(len(items)),
                     "max {:.1f} %".format(stats["max"]) if stats else "-",
                     top["element_name"],
                     str(sum(1 for item in items if is_critical(item, item.get("statistics"))))))
    return rows


def _log_extraction_detail(logger, series, counters):
    logger.table(("Result series", "Count", "Extreme", "Element", "Violating"),
                 _series_overview(series))
    grids = counters.get("grids") or {}
    if grids and not getattr(logger, "grids_shown", False):
        logger.grids_shown = True
        ordered = sorted(grids.items(), key=lambda entry: (-entry[1][0], entry[0]))
        logger.detail("Grids in the result file (series per grid):", verbosity=LOG_DETAILED)
        logger.table(("Grid", "Series", "Scope"),
                     [(name, count, "assessed" if inside else "ignored")
                      for name, (count, inside) in ordered[:12]], verbosity=LOG_DETAILED)
        if len(ordered) > 12:
            logger.detail("... and {} more grid(s).".format(len(ordered) - 12), verbosity=LOG_DETAILED)
    skipped = []
    if counters.get("dc_nodes"):
        skipped.append("{} DC node(s)".format(counters["dc_nodes"]))
    if counters.get("deenergized_nodes"):
        skipped.append("{} node(s) without voltage".format(counters["deenergized_nodes"]))
    if counters.get("unvalued_branches"):
        skipped.append("{} line(s) or transformer(s) without any loading value (not in operation during the whole "
                       "period)".format(counters["unvalued_branches"]))
    if skipped:
        logger.detail("Not assessed: {}.".format(", ".join(skipped)))


def _log_operation_changes(logger, series, labels, counters, limit=40):
    """When series get or lose their values over time: equipment put into or taken out of operation."""
    rows = operation_change_rows(series, labels)
    if not rows:
        return
    logger.detail("Time-dependent operation: {} series have values only during part of the period ({} loading "
                  "step(s) without a value). Cause: expansion or switching stages; in a case also equipment it switches "
                  "off or cuts off. They are assessed only where they have a value. Changes by time:".format(
                      counters.get('partial_series', 0), counters.get('loading_gap_steps', 0)))
    logger.table(("Time", "Values from here on (into operation)", "No values from here on (out of operation)"),
                 rows[:limit])
    if len(rows) > limit:
        logger.detail("... and {} more change time(s).".format(len(rows) - limit))


def _log_results(logger, results, request):
    rows = []
    for result in results:
        if result["id"] == REFERENCE_ID:
            verdict = "BASELINE" if result["status"] == CONVERGED else result["status"]
        elif result["status"] != CONVERGED:
            verdict = result["status"]
        else:
            values = judged(results, result)
            verdict = values["assessment"] if values else ASSESSMENT_NO_DATA
        lines, transformers, nodes = _violation_counts(result) if result["status"] == CONVERGED else (0, 0, 0)
        rows.append((result["id"], result["name"], result["status"],
                     "{:.1f}s".format(result["elapsed"]) if result.get("elapsed") is not None
                     and result.get("provenance", "CALCULATED") == "CALCULATED" else "reused" if result.get("provenance", "").startswith("REUSED") else "-",
                     verdict, lines, transformers, nodes))
    logger.table(("Case", "Name", "Status", "Time", "Assessment", "Lines>100", "Trafos>100", "Nodes out"), rows, verbosity=LOG_COMPACT)
    for result in results:
        if result["status"] != CONVERGED:
            logger.detail("{}: {}".format(result["id"], result["message"]), "WARNING")
    for plan in request["cases"]:
        if plan["status"] != PLAN_READY:
            logger.detail("Not calculated '{}': {}".format(plan["name"], plan["reason"]), "WARNING")
    for record in request.get("skipped") or ():
        logger.detail("Skipped '{}': {}".format(record["name"], record.get("skip_reason", "")), "WARNING")


def _log_findings(logger, payload):
    metrics = [row for row in payload["ScriptedCaseMetrics"] if row["case_order"]]
    if metrics:
        logger.detail("Largest coincident loading increase per case (same time step as Reference):")
        logger.table(("Case", "Max line", "Coincident delta", "Difference of maxima", "Caused", "Coverage"),
                     [(row["case_name"], row["max_line_text"], row["coincident_delta_text"], row["maxima_difference_text"],
                       row["violation_hours_text"], row["coverage_text"]) for row in metrics])
    checks = [row for row in payload["ScriptedModelQuality"] if row["status"] in ("FAIL", "WARNING")]
    if checks:
        logger.detail("Model quality findings:")
        logger.table(("Status", "Check", "Details"),
                     [(row["status"], row["check_name"], clip_text(row["message"], 90)) for row in checks],
                     "WARNING" if any(row["status"] == "FAIL" for row in checks) else "INFO")


def contingency_grid_selection():
    """The grids whose equipment gets a contingency (empty: every grid). Independent of the report filter."""
    return tuple(current_setting('contingency_grids') or ())


def element_label(key):
    """The short name of an element key: the last part of its full name, without the class."""
    return key.split('\\')[-1].rsplit('.', 1)[0] if key else key


def excluded_contingencies(equipment, grids=None):
    """{contingency key: reason} of the contingencies the n-1 grid filter leaves out.

    `equipment` is [(ComOutage, [element])]. A contingency is left out when
    none of its equipment lies in the selected grids (no grid selected: every
    grid). Contingencies without readable equipment stay in.
    """
    grids = contingency_grid_selection() if grids is None else tuple(grids)
    found = {}
    for outage, items in equipment:
        if items and grids and not any(element_grid_name(item) in grids for item in items):
            found[object_key(outage)] = 'outside the n-1 grids'
    return found


def n1_filter_text():
    """The n-1 filters of the current settings, for log, report and the kept result objects."""
    grids = contingency_grid_selection()
    return "n-1 filter: grids {}".format(', '.join(grids) if grids else 'every grid')


def _n1_command(app, study_case, grid, logger):
    """(contingency analysis, reason): always one with the contingencies of the n-1 filter, defined by GridLens.

    One contingency per line, branch, transformer, reactor, compensation, FACTS
    element, generator and load in the n-1 grids. A contingency analysis already in the study case is not used:
    PowerFactory creates one, often empty, as soon as its dialog is opened, and
    its contingencies need not match the grids. A kept analysis of an earlier
    run with exactly these contingencies is used again; otherwise a new one is
    created and kept (OA_<stamp>_N1).
    """
    if grid is None:
        return None, 'the time grid of the n-1 study times is not known'
    try:
        elements = contingency_targets(app)
    except OutageAssessmentError as exc:
        return None, str(exc)
    wanted = {object_key(element) for element in elements}
    scope = ', '.join(contingency_grid_selection()) or 'every grid'
    for command in reversed(own_contingency_analyses(study_case)):
        if defined_elements(command) == wanted:
            logger.write("CALCULATION", "Using the contingency analysis '{}' of an earlier run again: it holds exactly the "
                         "{} contingencies of the n-1 filter ({} in {}).".format(
                             object_name(command), len(wanted), DEFINED_CONTINGENCIES, scope), 4)
            return command, None
    others = [object_name(item) for item in _contents(study_case, '*.' + N1_COMMAND_CLASS)
              if class_name(item) == N1_COMMAND_CLASS and not object_name(item).startswith(SNAPSHOT_PREFIX)]
    name = "{}{}_N1".format(SNAPSHOT_PREFIX, datetime.now().strftime("%y%m%d-%H%M%S"))
    try:
        with RUN_STATS.measure("n-1: define contingencies"):
            command, made, refused = create_contingency_analysis(study_case, elements, name)
    except OutageAssessmentError as exc:
        return None, str(exc)
    RUN_STATS.count("n1_created")
    logger.write("CALCULATION", "GridLens created '{}' with {} contingencies ({} in {}; no busbars){}. It "
                 "stays in the study case.{}".format(
                     name, made, DEFINED_CONTINGENCIES, scope,
                     '; {} element(s) refused'.format(refused) if refused else '',
                     " The contingency analysis {} of the study case is not used; its contingencies are left as they "
                     "are.".format(', '.join("'{}'".format(item) for item in others)) if others else ''), 4)
    return command, None


def _equipment_map(commands):
    """Contingency key -> keys of its equipment, over every given contingency analysis."""
    found = {}
    for command in commands:
        for outage, elements in contingency_equipment(command):
            found[object_key(outage)] = {object_key(element) for element in elements}
    return found
