# ---------------------------------------------------------------------------
# QDS execution, kept results and state restoration
# ---------------------------------------------------------------------------


def qds_period(qds):
    """The simulated period in epoch seconds, as ComStatsim declares it; (None, None) when it is not known."""
    kind = finite_number(safe_attr(qds, "calcPeriod"))
    if kind == QDS_PERIOD_FROM_DATE:
        return _qds_date_period(qds)
    if kind is not None and kind != QDS_PERIOD_USER_DEFINED:
        return None, None
    for start_name, end_name in QDS_PERIOD_ATTRIBUTES:
        start = finite_number(safe_attr(qds, start_name))
        end = finite_number(safe_attr(qds, end_name))
        if start is not None and end is not None and end >= start:
            return start, end
    return None, None


def _qds_date_period(qds):
    """[00:00 of `date`, + stepNumber steps) for calcPeriod 0; (None, None) when a part is not readable."""
    day = finite_number(safe_attr(qds, "date"))
    count = finite_number(safe_attr(qds, "stepNumber"))
    size = finite_number(safe_attr(qds, "stepSize"))
    unit = finite_number(safe_attr(qds, "stepUnit"))
    if day is None or not count or count < 0 or not size or size < 0 or unit is None \
            or int(unit) not in STEP_UNIT_SECONDS:
        return None, None
    digits = int(round(day))
    try:
        start = datetime(digits // 10000, digits // 100 % 100, digits % 100).timestamp()
    except (OverflowError, OSError, ValueError):
        return None, None
    return start, start + count * size * STEP_UNIT_SECONDS[int(unit)]


def qds_period_source(qds):
    """Which ComStatsim attributes define the simulated period, for the log and the case manager."""
    kind = finite_number(safe_attr(qds, "calcPeriod"))
    if kind == QDS_PERIOD_FROM_DATE:
        return "date + stepNumber x stepSize/stepUnit (calcPeriod 0)"
    if kind is None:
        return "startTime .. endTime"
    if kind == QDS_PERIOD_USER_DEFINED:
        return "startTime .. endTime (calcPeriod 4)"
    return ("calcPeriod {:g}, a kind of time period GridLens does not read; set the QDS time period to "
            "user-defined to compare the planned outages with it".format(kind))


def follow_outage_statuses(records, logger):
    """With the QDS period set from the outages, an outage outside the period of the ComStatsim is calculated too."""
    moved = [record for record in records if record.pop("outside_period", False)]
    for record in moved:
        record["status"] = OUTAGE_CONSIDERED
        record["skip_reason"] = ""
    if moved:
        logger.write("OUTAGES", "{} planned outage(s) outside the period of the ComStatsim are considered: the QDS "
                     "period of this run follows the planned outages (Settings: QDS period).".format(len(moved)), 3)


def span_grid(qds, plans):
    """The QDS time grid of a run: the outage span of `plans` with the period set from the outages, else qds_grid."""
    step = qds_step(qds)
    span = outage_span([window for plan in plans for window in plan["windows"].values()], step) \
        if follows_outages() and plans else None
    return (span[0], span[1], step) if span is not None else qds_grid(qds)


def set_qds_span(guard, qds, plans, logger):
    """Phase 1: the QDS period of every run from the planned outages of `plans`; None when it stays as set.

    Written temporarily through `guard` and restored verified: calcPeriod (4, user-defined), startTime,
    endTime and, where readable, stepNumber.
    """
    if not follows_outages() or not plans:
        return None
    step = qds_step(qds)
    span = outage_span([window for plan in plans for window in plan["windows"].values()], step)
    if span is None:
        logger.write("CALCULATION", "The QDS period stays as set in ComStatsim: {}.".format(
            "the QDS time step is not readable" if step is None else "a planned outage window is not readable"),
            4, "WARNING")
        return None
    before = "{} [{}]".format(qds_period_text(qds_period(qds)), qds_period_source(qds))
    start, end = int(round(span[0])), int(round(span[1]))
    # PowerFactory checks every single write ("End date must not be before beginning"): a new period after the old
    # end gets its end first. Restoring in reverse order then passes only valid periods too.
    old_end = finite_number(safe_attr(qds, "endTime"))
    times = (("startTime", start), ("endTime", end))
    if old_end is not None and start > old_end:
        times = times[::-1]
    for attribute, value in (("calcPeriod", QDS_PERIOD_USER_DEFINED),) + times:
        if not guard.set(qds, attribute, value, "QDS period [{}]".format(attribute)):
            found, current = _read_setting(qds, attribute)
            raise OutageAssessmentError(
                "The QDS period could not be set from the planned outages: [{}] of the ComStatsim did not take "
                "the value, so no run was started.".format(attribute),
                details=["Wanted: {} = {}".format(attribute, _format_pf_time(value) if attribute.endswith("Time") else value),
                         "Read back: {}".format(_format_setting_value(current) if found else "unreadable"),
                         "Period as set before: " + before],
                hint="Set 'QDS period' in Settings to 'as set in ComStatsim' and set the period in the QDS yourself.")
    if _read_setting(qds, "stepNumber")[0]:
        # Derived by PowerFactory in some versions; written where it is not, so both agree on the period.
        guard.set(qds, "stepNumber", int(round((end - start) / step)), "QDS period [stepNumber]")
    if qds_period(qds) != (float(start), float(end)):
        raise OutageAssessmentError("The QDS period was written but reads back as {}, so no run was started.".format(
            qds_period_text(qds_period(qds))), details=["Wanted: " + qds_period_text((start, end))])
    logger.write("CALCULATION", "QDS period for every run: {} (calcPeriod 4), from the first planned outage of "
                 "the calculated cases to one QDS step after the last; restored afterwards. As set "
                 "before: {}.".format(qds_period_text((start, end)), before), 4, verbosity=LOG_COMPACT)
    return {"span": (start, end), "before": before}


def _restore_qds_span(guard, qds, span, logger):
    errors = guard.restore()
    if span is not None and not errors:
        logger.write("RESTORE", "Restored the QDS period [calcPeriod, startTime, endTime] to {}.".format(
            span["before"]), 5, verbosity=LOG_DETAILED)
    return errors


def _restore_planned_outage_option(qds, original, logger):
    if not _set_scalar_attribute(qds, PLANNED_OUTAGE_OPTION, original):
        return ["the 'Planned Outages' option ({}) could not be restored to {}"
                .format(PLANNED_OUTAGE_OPTION, _format_setting_value(original))]
    logger.write(
        "RESTORE", "Restored the 'Planned Outages' option [{}] to {}.".format(
            PLANNED_OUTAGE_OPTION, _format_setting_value(original)), 5, verbosity=LOG_DETAILED)
    return []


class ResultStore:
    """The ElmRes of every run. They stay in the study case after the run, one per case.

    Names read OA_<yymmdd-HHMMSS>_<case id> (at most 39 characters), so the runs of one GridLens
    execution sort together and every case can be opened in PowerFactory.
    """

    def __init__(self, stamp=None, study_case=None):
        if stamp is None:
            moment = datetime.now().timestamp()
            used = set(kept_stamps(study_case)) if study_case is not None else set()
            stamp = datetime.fromtimestamp(moment).strftime('%y%m%d-%H%M%S')
            while stamp in used:
                moment += 1
                stamp = datetime.fromtimestamp(moment).strftime('%y%m%d-%H%M%S')
        self.stamp = stamp
        self.objects = []
        self.by_case = {}

    def name_for(self, case_id):
        return "{}{}_{}".format(SNAPSHOT_PREFIX, self.stamp, case_id)

    def append(self, obj, case_id=None):
        self.objects.append(obj)
        if case_id is not None:
            self.by_case[case_id] = object_name(obj)

    def __bool__(self):
        return bool(self.objects)

    def __len__(self):
        return len(self.objects)

    def __iter__(self):
        return iter(self.objects)


def _case_result_object(study_case, template, case_id, name=None):
    """The kept copy of a calculated result object, in the study case, named for its case."""
    name = name or "{}{}_{}".format(SNAPSHOT_PREFIX, datetime.now().strftime("%y%m%d-%H%M%S"), case_id)
    snapshot = None
    if template is not None:
        copier = getattr(study_case, "AddCopy", None)
        if callable(copier):
            try:
                copies = _as_objects(copier(template))
                snapshot = copies[0] if copies else None
            except Exception:
                snapshot = None
        if snapshot is None:
            copier = getattr(study_case, "CopyObject", None)
            if callable(copier):
                try:
                    copies = _as_objects(copier(template, name))
                    snapshot = copies[0] if copies else None
                except Exception:
                    snapshot = None
    if snapshot is None:
        raise OutageAssessmentError(
            "PowerFactory could not copy the result object of {} after its run, so the run cannot be kept; the "
            "next run would overwrite it.".format(case_id),
            details=["Result object to copy: {}".format(object_key(template) if template is not None else "none"),
                     "Study case: {}".format(object_key(study_case))])
    # A copy that cannot carry its name is removed again: it would be an
    # anonymous duplicate of the configured result object.
    try:
        snapshot.loc_name = name
    except Exception:
        try:
            snapshot.SetAttribute("loc_name", name)
        except Exception as exc:
            _cleanup(snapshot, 'Delete', 'Removing an unnamed copy of a result object')
            raise OutageAssessmentError(
                "PowerFactory could not name the result object of the case: {}".format(
                    _friendly_exception(exc))) from None
    if object_name(snapshot) != name:
        _cleanup(snapshot, 'Delete', 'Removing a wrongly named copy of a result object')
        raise OutageAssessmentError("PowerFactory did not retain the name of the result object of the case.")
    return snapshot


ASSESSED_VARIABLES = frozenset(variable for variables in VARIABLES.values() for variable in variables)


def monitor_definitions(elmres):
    """The variable selection of a result object: one (monitored object or class, variables) per IntMon."""
    found = []
    for monitor in _contents(elmres, '*.IntMon') if elmres is not None else []:
        target = safe_attr(monitor, 'obj_id')
        variables = safe_attr(monitor, 'vars')
        where = "{} ({})".format(object_name(target), class_name(target)) if target is not None else (
            str(safe_attr(monitor, 'classnm') or '') or object_name(monitor))
        found.append((where, ", ".join(str(item) for item in variables) if isinstance(variables, (list, tuple))
                      else "variables unreadable"))
    return found


def monitor_text(elmres, limit=6):
    found = monitor_definitions(elmres)
    if not found:
        return "no variable selection (no IntMon inside)"
    text = "; ".join("{}: {}".format(where, clip_text(variables, 80) or "none") for where, variables in found[:limit])
    return "{} variable set(s) (IntMon): {}{}".format(
        len(found), text, " and {} more".format(len(found) - limit) if len(found) > limit else "")


# The default variables of the quasi-dynamic simulation, as PowerFactory's "Add default variables" sets them:
# one class-wide variable set (IntMon) per class. GridLens adds those the result object does not select yet
# in every run (Hadi, 20 Nov 2026: "create always"), and removes them again afterwards.
ASSESSMENT_VARIABLE_SET = (('ElmLne', 'c:loading'), ('ElmTr2', 'c:loading'), ('ElmTr3', 'c:loading'), ('ElmTerm', 'm:u'))
# Active power (MW), reactive power (Mvar) and current (kA) of every branch, load, generator and external grid, so the
# results database holds them next to loading and voltage (user request 2026-11-28). Branches report their first side
# (lines: bus1, transformers: high-voltage side). Busbars have no flow of their own. Recorded, not assessed.
POWER_CURRENT_SIDES = (('ElmLne', 'bus1'), ('ElmTr2', 'bushv'), ('ElmTr3', 'bushv'), ('ElmLod', 'bus1'),
                       ('ElmSym', 'bus1'), ('ElmGenstat', 'bus1'), ('ElmPvsys', 'bus1'), ('ElmXnet', 'bus1'))
POWER_CURRENT_VARIABLES = tuple((kind, 'm:{}:{}'.format(quantity, side))
                                for kind, side in POWER_CURRENT_SIDES for quantity in ('P', 'Q', 'I'))
# The assessed variables first: when PowerFactory refuses a variable set, those are already in.
DEFAULT_VARIABLES = ASSESSMENT_VARIABLE_SET + POWER_CURRENT_VARIABLES
DEFAULT_MONITOR_PREFIX = SNAPSHOT_PREFIX + 'default_'


# ComStatsim option 'Parallel computation' (attribute iEnableParal, probe 20 Nov 2026); off by default. Outage
# Assessment switches it on for the run and puts it back with the other QDS settings in step 5.
PARALLEL_OPTION = 'iEnableParal'


def enable_parallel_computation(guard, qds, logger):
    """Switch the parallel computation of the QDS on for the run (restored through `guard`); a warning when the
    ComStatsim has no such option or does not take the value."""
    found, value = _read_setting(qds, PARALLEL_OPTION)
    if not found:
        logger.write("CALCULATION", "The ComStatsim has no option 'Parallel computation' [{}]; the QDS runs as "
                     "set.".format(PARALLEL_OPTION), 4, "WARNING")
        return False
    if finite_number(value) == 1.0:
        logger.write("CALCULATION", "Parallel computation [{}] is already on.".format(PARALLEL_OPTION), 4,
                     verbosity=LOG_DETAILED)
        return True
    if not guard.set(qds, PARALLEL_OPTION, 1, "Parallel computation [{}]".format(PARALLEL_OPTION)):
        logger.write("CALCULATION", "Parallel computation [{}] could not be switched on; the QDS runs without "
                     "it.".format(PARALLEL_OPTION), 4, "WARNING")
        return False
    logger.write("CALCULATION", "Switched parallel computation [{}] on for this run (it was {}); put back "
                 "afterwards.".format(PARALLEL_OPTION, _format_setting_value(value)), 4)
    return True


def selected_variables(result):
    """The variables the variable selection (IntMon) of a result object names; None when it cannot be read."""
    if result is None or not callable(safe_attr(result, 'GetContents')):
        return None
    selected = set()
    for monitor in _contents(result, '*.IntMon'):
        variables = safe_attr(monitor, 'vars')
        if not isinstance(variables, (list, tuple)):
            return None
        selected.update(str(variable).strip() for variable in variables)
    return selected


def class_wide_selection(result):
    """{(class, variable)} the class-wide variable sets (IntMon without an object) of a result object select; None
    when the selection cannot be read. A set for one object does not record the other objects of its class."""
    if result is None or not callable(safe_attr(result, 'GetContents')):
        return None
    pairs = set()
    for monitor in _contents(result, '*.IntMon'):
        variables = safe_attr(monitor, 'vars')
        if not isinstance(variables, (list, tuple)):
            return None
        kind = str(safe_attr(monitor, 'classnm') or '').strip()
        if kind and safe_attr(monitor, 'obj_id') is None:
            pairs.update((kind, str(variable).strip()) for variable in variables)
    return pairs


def _add_default_monitor(result, kind, variable):
    """One class-wide IntMon in `result` that records `variable` of every object of class `kind`; None if refused."""
    try:
        monitor = result.CreateObject('IntMon', '{}{}_{}'.format(DEFAULT_MONITOR_PREFIX, kind, variable.replace(':', '_')))
    except Exception:
        return None
    if class_name(monitor) != 'IntMon':
        return None
    setattr_ok = True
    try:
        monitor.classnm = kind
    except Exception:
        setattr_ok = False
    adder = safe_attr(monitor, 'AddVar')
    try:
        if callable(adder):
            adder(variable)
        else:
            monitor.vars = [variable]
    except Exception:
        setattr_ok = False
    if not setattr_ok:
        _delete_monitors([monitor])
    return monitor if setattr_ok else None


def _delete_monitors(monitors):
    """Delete the IntMon GridLens added; the names of those that could not be deleted."""
    left = []
    for monitor in monitors:
        try:
            monitor.Delete()
        except Exception:
            left.append(object_name(monitor))
    return left


def ensure_default_variables(result, logger):
    """Before the first QDS: the bound result object records every default variable. Returns the IntMon added.

    PowerFactory records into the bound result object exactly its variable selection (its IntMon objects); without
    one it records only its own status columns (b:noconv, b:number). In every run GridLens adds the default
    variables (DEFAULT_VARIABLES, one class-wide IntMon per class) the selection does not hold yet, reads the
    selection back, and restore_default_variables removes them again after the run. Nothing is added when no result
    object is bound (PowerFactory then binds its own with its default selection) or when the selection cannot be
    read; the check after the first run (check_recording) stays in place for those. When the missing variables
    cannot be added, the run goes on with a warning if the selection already records loading or voltage, and stops
    before any calculation if it records neither.
    """
    present = class_wide_selection(result)
    if present is None:
        return []
    missing = [(kind, variable) for kind, variable in DEFAULT_VARIABLES if (kind, variable) not in present]
    if not missing:
        logger.write("CALCULATION", "The result object '{}' of the quasi-dynamic simulation already records every "
                     "default variable ({}).".format(object_name(result), _pairs_text(DEFAULT_VARIABLES)), 4,
                     verbosity=LOG_DETAILED)
        return []
    added = []
    for kind, variable in missing:
        monitor = _add_default_monitor(result, kind, variable)
        if monitor is None:
            break
        added.append(monitor)
    now = class_wide_selection(result) or set()
    if len(added) == len(missing) and all(pair in now for pair in DEFAULT_VARIABLES):
        logger.write("CALCULATION", "Added the default variables the result object '{}' did not select yet, for this "
                     "run: {}{}. They are removed again afterwards.".format(
                         object_name(result), _pairs_text(missing),
                         "" if len(missing) == len(DEFAULT_VARIABLES) else "; already selected: " + _pairs_text(
                             [pair for pair in DEFAULT_VARIABLES if pair not in missing])), 4)
        return added
    if (selected_variables(result) or set()) & ASSESSED_VARIABLES:
        logger.write("CALCULATION", "Not every default variable could be added to the result object '{}' ({} missing: "
                     "{}); the run goes on with what it selects: {}.".format(
                         object_name(result), len(missing) - len(added), _pairs_text(missing[len(added):]),
                         monitor_text(result)), 4, "WARNING")
        return added
    left = _delete_monitors(added)
    raise RecordingError(
        "The result object '{}' of the quasi-dynamic simulation selects none of the variables GridLens "
        "assesses ({}), and GridLens could not add the default variables to it. No calculation was "
        "started.".format(object_name(result), ", ".join(sorted(ASSESSED_VARIABLES))),
        details=["Bound result object: " + object_key(result), "Its variable selection: " + monitor_text(result)]
        + (["Added variable sets that could not be removed: " + ", ".join(left)] if left else []),
        hint="The result object may lie where the script has no write access. Open ComStatsim > Result Variables, "
             "press 'Add default variables', then run GridLens again.")


def _pairs_text(pairs):
    """'ElmLne c:loading, ElmTerm m:u'."""
    return ", ".join("{} {}".format(kind, variable) for kind, variable in pairs)


def restore_default_variables(monitors, logger):
    """Remove the default variables ensure_default_variables added; [problem] when one stays."""
    if not monitors:
        return []
    left = _delete_monitors(monitors)
    if left:
        return ["the default variables added for the run could not be removed from the result object ({})".format(
            ", ".join(left))]
    logger.write("RESTORE", "Removed the default variables added to the QDS result object for this run.", 5,
                 verbosity=LOG_DETAILED)
    return []

def recorded_variables(elmres):
    """{variable: columns} a result object holds, or None when it cannot be loaded."""
    try:
        elmres.Load()
        counted = {}
        for column in range(int(elmres.GetNumberOfColumns())):
            variable = str(elmres.GetVariable(column))
            counted[variable] = counted.get(variable, 0) + 1
        return counted
    except Exception:
        return None


def recorded_text(counted, limit=10):
    if counted is None:
        return "not readable (Load or GetVariable failed)"
    if not counted:
        return "no column"
    ordered = sorted(counted.items(), key=lambda entry: (entry[0] not in ASSESSED_VARIABLES, -entry[1], entry[0]))
    text = ", ".join("{} x{}".format(variable, number) for variable, number in ordered[:limit])
    return "{} column(s): {}{}".format(sum(counted.values()), text,
                                       " and {} more variable(s)".format(len(ordered) - limit) if len(ordered) > limit else "")


def check_recording(snapshot, produced, qds, case_id, logger):
    """Right after the first run: does its kept result object record what GridLens assesses? Else stop at once.

    `produced` is the result object PowerFactory wrote the run into and
    `snapshot` GridLens' copy of it. Without the assessed variables every
    further run would be wasted; the error names what both record and the
    variable selection of the QDS result object.
    """
    counted = recorded_variables(snapshot)
    assessed = {variable: number for variable, number in (counted or {}).items() if variable in ASSESSED_VARIABLES}
    logger.detail("Recorded in '{}': {}.".format(object_name(snapshot), recorded_text(counted)), verbosity=LOG_DETAILED)
    if callable(getattr(snapshot, 'Release', None)):
        _cleanup(snapshot, 'Release', 'Releasing a kept result object')
    if assessed:
        return
    produced_counted = recorded_variables(produced) if produced is not None else None
    if any(variable in ASSESSED_VARIABLES for variable in produced_counted or {}):
        cause = ("PowerFactory's result object records the assessed variables, its copy does not: the copy lost them.")
        hint = "Send this report; the copy of a calculated result object is then not complete."
    else:
        cause = ("The variable selection of the quasi-dynamic simulation's result object contains none of the assessed "
                 "variables.")
        hint = ("Open ComStatsim > Result Variables and select c:loading for lines and transformers and m:u for "
                "terminals, then run GridLens again.")
    raise RecordingError(
        "{} was calculated, but its kept result object '{}' records none of the variables GridLens assesses ({}). "
        "Every further run would record the same, so GridLens stopped after the first run.".format(
            case_id, object_name(snapshot), ", ".join(sorted(ASSESSED_VARIABLES))),
        details=["Kept result object (copy made after the run): {} ({})".format(object_name(snapshot), object_key(snapshot)),
                 "Recorded in the kept result object: " + recorded_text(counted),
                 "Result object '{}' wrote the run into: {} ({})".format(object_name(qds), object_name(produced), object_key(produced)),
                 "Recorded there: " + recorded_text(produced_counted),
                 "Its variable selection: " + monitor_text(produced),
                 "Probable cause: " + cause],
        hint=hint)


def _calculate_qds(app, study_case, qds, case_id, name, original_result, logger, result_objects,
                   fingerprint='', announce=True):
    """Phase 1 for one run: the QDS as configured, then a kept copy of its result object. Returns the run.

    PowerFactory writes a QDS into its own result object of the study case
    (it creates one with its default variable selection when the bound object
    has none) and overwrites it with the next run. GridLens therefore keeps
    every run as a copy made right after it, named OA_<stamp>_<case>.
    Nothing is read here.
    """
    if announce:
        logger.case("Case {} \u00b7 {}".format(case_id, name))
    logger.write(
        "CALCULATION",
        "Starting {} with the active ComStatsim settings; only the "
        "'Planned Outages' option and the outages' 'Ignored' flags "
        "differ between the cases.".format(case_id), 4, verbosity=LOG_DETAILED)
    logger.write(
        "CALCULATION",
        "PowerFactory is calculating {}. This blocking API call may take "
        "several minutes; intermediate progress is controlled by PowerFactory."
        .format(case_id), 4)
    with RUN_STATS.measure("read switch states"):
        switches_before = switch_states(app)
    started = time.monotonic()
    try:
        returned = qds.Execute()
    except Exception as exc:
        RUN_STATS.add("QDS calculation (PowerFactory)", time.monotonic() - started)
        raise OutageAssessmentError(
            "{} calculation was interrupted or failed: {}. {}".format(
                case_id, _friendly_exception(exc), REFUSED_HINT)) from None
    elapsed = time.monotonic() - started
    RUN_STATS.add("QDS calculation (PowerFactory)", elapsed)
    RUN_STATS.case_add(case_id, "calculation", elapsed)
    RUN_STATS.count("qds_runs")
    code = return_code(returned)
    if code is None or code != 0.0:
        raise OutageAssessmentError(
            "{} calculation ended after {:.1f}s with {}. Review the "
            "PowerFactory calculation messages and QDS configuration.".format(
                case_id, elapsed,
                "an unreadable return value" if code is None
                else "error code {:g}".format(code)))
    produced = safe_attr(qds, "results")
    if produced is None:
        produced, returned = _bind_empty_result(study_case, qds, case_id, logger)
        elapsed = time.monotonic() - started
    if produced is None or class_name(produced) != "ElmRes":
        raise OutageAssessmentError(
            "{} was calculated, but ComStatsim.results names no result object afterwards.".format(case_id),
            details=["ComStatsim.results after the run: {}".format(
                "none" if produced is None else "{} ({})".format(object_name(produced), class_name(produced)))])
    logger.write(
        "CALCULATION", "{} completed successfully in {:.1f}s.".format(
            case_id, elapsed), 4, verbosity=LOG_COMPACT)
    with RUN_STATS.measure("read switch states"):
        changed = switch_changes_text(switches_before, switch_states(app))
    if changed:
        logger.detail("Switches in another state after the QDS than before it ({}): {}. PowerFactory left them so; "
                      "GridLens does not change switches.".format(len(changed), clip_text(", ".join(changed), 400)),
                      "WARNING")
    elif switches_before:
        logger.detail("Switch states after the QDS: all {} switches as before it.".format(len(switches_before)), verbosity=LOG_DETAILED)
    else:
        logger.detail("Switch states could not be read (no ElmCoup/StaSwitch with on_off).", verbosity=LOG_DETAILED)
    with RUN_STATS.measure("keep a copy of each QDS result"):
        snapshot = _case_result_object(study_case, produced, case_id, result_objects.name_for(case_id))
    result_objects.append(snapshot, case_id)
    logger.detail("PowerFactory wrote {} into '{}'; kept as '{}' ({}).".format(
        case_id, object_name(produced), object_name(snapshot), monitor_text(snapshot)), verbosity=LOG_DETAILED)
    mark_result_object(snapshot, case_id, fingerprint)
    if not RUN_CONTEXT.get('recording_checked'):
        RUN_CONTEXT['recording_checked'] = True
        check_recording(snapshot, produced, qds, case_id, logger)
    return {"id": case_id, "name": name, "snapshot": snapshot, "elapsed": elapsed,
            "result_object": object_name(snapshot)}


# Name of the result object GridLens creates when ComStatsim.results is empty and PowerFactory binds none.
EMPTY_RESULT_NAME = 'Quasi-Dynamic Simulation AC'


def _bind_empty_result(study_case, qds, case_id, logger):
    """ComStatsim.results was empty and PowerFactory bound nothing: an empty ElmRes, bound, and the run once more.

    The object stays bound after the run, as one created by hand would; the next runs use it. Returns the
    result object and the return value of the repeated run.
    """
    try:
        created = study_case.CreateObject('ElmRes', EMPTY_RESULT_NAME)
    except Exception:
        created = None
    created = _as_objects(created)[0] if _as_objects(created) else None
    if created is None or not _set_scalar_attribute(qds, 'results', created) or not _same_object(
            safe_attr(qds, 'results'), created):
        raise OutageAssessmentError("{} was calculated, but ComStatsim.results stays empty and no result object could be "
                            "created and bound in the study case.".format(case_id),
                            hint="Bind a result object to the quasi-dynamic simulation once, then run again.")
    logger.write("CALCULATION", "PowerFactory bound no result object, so GridLens created the empty result object "
                 "'{}' in the study case and bound it to ComStatsim.results (it stays bound). {} is calculated "
                 "once more into it.".format(object_name(created), case_id), 4, "WARNING")
    try:
        returned = qds.Execute()
    except Exception as exc:
        raise OutageAssessmentError("{} calculation was interrupted or failed: {}. {}".format(
            case_id, _friendly_exception(exc), REFUSED_HINT)) from None
    code = return_code(returned)
    if code is None or code != 0.0:
        raise OutageAssessmentError("{} calculation into the new result object ended with {}.".format(
            case_id, "an unreadable return value" if code is None else "error code {:g}".format(code)))
    RUN_STATS.count("qds_runs")
    return safe_attr(qds, 'results'), returned


def mark_result_object(obj, case_id, fingerprint=''):
    """Write case and fingerprint into the description of a kept result object, for a later re-evaluation."""
    try:
        obj.desc = ["GridLens {}; case {}; fingerprint {}".format(PUBLISHER_VERSION, case_id, fingerprint or '-')]
    except Exception as exc:
        _warn('RESULTS', "Case {}: the kept result object could not be marked with its fingerprint: {}".format(
            case_id, _friendly_exception(exc)))


def result_fingerprint(obj):
    """The fingerprint mark_result_object() wrote, or None."""
    match = re.search(r'fingerprint ([^\s;]+)', object_description(obj))
    return match.group(1) if match and match.group(1) != '-' else None


def counts_text(counted, limit=8):
    ordered = sorted(counted.items(), key=lambda entry: (-entry[1], entry[0]))
    return ", ".join("{} {}".format(name, number) for name, number in ordered[:limit]) + (
        " and {} more".format(len(ordered) - limit) if len(ordered) > limit else "") or "none"


def result_object_text(elmres, counters, labels, plot_times):
    """What a QDS result object holds: time steps, period, step, columns by class and by variable."""
    step = (plot_times[1] - plot_times[0]) if len(plot_times) > 1 else 0.0
    return ("Result object '{}': {} time step(s) from {} to {} (step {:g} h, span {:g} h); {} column(s) by class: {}; "
            "by variable: {}.".format(object_name(elmres), len(labels), labels[0], labels[-1], step,
                                      plot_times[-1] - plot_times[0], counters.get('columns', 0),
                                      counts_text(counters.get('columns_by_class') or {}),
                                      counts_text(counters.get('columns_by_variable') or {})))


def outage_component_lines(result, reference, plan):
    """Per outage and recorded component: time steps without load inside and outside its window, case and REF."""
    lines = []
    hours = result.get('hours') or []
    case_items, ref_items = result.get('item_by_key') or {}, (reference or {}).get('item_by_key') or {}
    for record in plan['members']:
        window = plan['windows'][record['key']]
        inside = set(window_rows(hours, [window])) if result.get('absolute') and window != (None, None) else set()
        recorded = False
        for key, item in sorted(case_items.items()):
            if key[0] == 'voltage' or key[1] not in set(record.get('component_keys') or ()) or 'values' not in item:
                continue
            recorded = True
            values = item['values']
            off = [row for row in range(len(values)) if _magnitude(values[row]) <= OFF_LOADING]
            ref_values = (ref_items.get(key) or {}).get('values')
            ref_off = sum(1 for value in ref_values if _magnitude(value) <= OFF_LOADING) if ref_values else None
            lines.append("Outage '{}', component '{}' ({}, {}): without load in {} of {} step(s) inside its window and "
                         "in {} of {} outside it; REF: {}.".format(
                             record['name'], item['element_name'], class_name(item['object']), item['variable_id'],
                             sum(1 for row in off if row in inside), len(inside),
                             sum(1 for row in off if row not in inside), len(values) - len(inside),
                             "without load in {} of {} step(s)".format(ref_off, len(ref_values))
                             if ref_values else "not recorded"))
        if not recorded:
            lines.append("Outage '{}': none of its {} component(s) is recorded as loading in the result object.".format(
                record['name'], len(record.get('component_keys') or ())))
    return lines


def evaluate_qds(run, description, plan, logger):
    """Phase 2 for one run: read and validate its kept ElmRes into a case result."""
    case_id, name, snapshot, elapsed = run["id"], run["name"], run["snapshot"], run.get("elapsed", 0.0)
    logger.write("EXTRACTION", "Reading and validating {} results from '{}'.".format(case_id, object_name(snapshot)), 6)
    try:
        reading = time.monotonic()
        snapshot.Load()
        counters = {}
        series, labels, plot_times, unit, absolute, origin = collect_series(
            snapshot, counters)
        RUN_STATS.add(READ_SERVICE, time.monotonic() - reading)
        RUN_STATS.case_add(case_id, "reading", time.monotonic() - reading)
        RUN_STATS.count("qds_steps", len(labels))
        RUN_STATS.count("series", len(series))
        RUN_STATS.count("values", len(series) * len(labels))
        if current_setting("monitoring_grids") or GRID_NAME_FILTER:
            logger.write(
                "EXTRACTION",
                "Grid scope ({}): {} series assessed, {} out of scope and "
                "not read.".format(grid_scope_text(), len(series),
                                   counters.get('out_of_scope', 0)), 6, verbosity=LOG_DETAILED)
        logger.write(
            "EXTRACTION",
            "Validated {} supported series across {} time point(s); time unit '{}'."
            .format(len(series), len(labels), unit), 6, verbosity=LOG_DETAILED)
        logger.write(
            "EXTRACTION",
            "Time axis: {} scale, unit '{}'; first {}; last {}; span {}."
            .format("absolute" if absolute else "relative",
                    unit, labels[0], labels[-1],
                    '{:g} h'.format(plot_times[-1] - plot_times[0])), 6)
        logger.detail(result_object_text(snapshot, counters, labels, plot_times), verbosity=LOG_DETAILED)
        _log_extraction_detail(logger, series, counters)
        _log_operation_changes(logger, series, labels, counters)
    except Exception as exc:
        raise OutageAssessmentError(
            "{} was calculated, but GridLens cannot use its result object {}: {}".format(
                case_id, object_name(snapshot), _friendly_exception(exc))) from None
    finally:
        _cleanup(snapshot, 'Release', 'Releasing an evaluated result object')
    case = {
        "id": case_id,
        "name": name,
        "kind": "reference" if case_id == REFERENCE_CASE_ID else "planning_case",
        "description": description,
        "status": CONVERGED,
        "error_code": 0,
        "message": "Completed in {:.1f}s.".format(elapsed) if elapsed else "Evaluated from the kept result object.",
        "counters": counters,
        "plan": plan,
        "result_object": object_name(snapshot),
        "hours": [origin + value for value in plot_times] if absolute else list(plot_times),
        "absolute": absolute,
        "elapsed": elapsed,
    }
    result = case_result(case, series, labels, plot_times, unit)
    result["window"] = ((None, None) if origin is None else
                        (origin * 3600.0, (origin + plot_times[-1]) * 3600.0))
    return result


def _log_kept_results(results_store, logger):
    """The result objects stay in PowerFactory; name each one."""
    for obj in results_store:
        logger.write("RESULTS", "Kept result object '{}' in the study case.".format(object_name(obj)), 5)
        RUN_CONTEXT.setdefault('kept', []).append(object_name(obj))


def _log_results_binding(qds, original_result, logger):
    """GridLens binds ComStatsim.results only when it was empty and PowerFactory bound nothing (_bind_empty_result).
    PowerFactory may bind its own result object during a QDS (in place of a temporary one without variable
    selection), as a run by hand does; either binding is left as it is."""
    now = safe_attr(qds, "results")
    if original_result is None and now is not None:
        logger.write("RESTORE", "ComStatsim.results was empty and is now bound to '{}'; left so for the next "
                     "runs.".format(object_name(now)), 5)
    elif not _same_object(now, original_result):
        logger.write("RESTORE", "PowerFactory bound its own result object '{}' to ComStatsim.results during the QDS "
                     "(before: '{}'), as a run by hand does; left as it is.".format(
                         object_name(now), object_name(original_result)), 5)


def _read_setting(obj, attribute):
    try:
        return True, getattr(obj, attribute)
    except Exception:
        getter = getattr(obj, "GetAttribute", None)
        if callable(getter):
            try:
                return True, getter(attribute)
            except Exception:
                pass
    return False, None


def _format_setting_value(value):
    if type(value) is bool:
        return "true" if value else "false"
    numeric = finite_number(value)
    if numeric is not None:
        return "{:g}".format(numeric)
    if class_name(value):
        return "'{}' ({})".format(object_name(value), class_name(value))
    if isinstance(value, (list, tuple)):
        return "[{}]".format(
            ", ".join(_format_setting_value(item) for item in value))
    return str(value)


def _format_study_time(date_value, time_value):
    date_number = finite_number(date_value)
    time_number = finite_number(time_value)
    if date_number is None or time_number is None:
        return "date={}, time={}".format(date_value, time_value)
    date_text = "{:08d}".format(int(date_number))
    # PowerFactory stores SetTime.cTime as HHMMSS: 230000 is 23:00:00.
    time_text = "{:06d}".format(int(time_number))
    return "{}-{}-{} {}:{}:{}".format(
        date_text[0:4], date_text[4:6], date_text[6:8],
        time_text[0:2], time_text[2:4], time_text[4:6])


def _capture_study_time(app):
    try:
        study_time = app.GetFromStudyCase("SetTime")
    except Exception as exc:
        raise OutageAssessmentError(
            "The initial Study Case date/time could not be accessed: {}. No "
            "calculation was started.".format(_friendly_exception(exc))) from None
    if study_time is None:
        raise OutageAssessmentError(
            "No SetTime object was found in the active Study Case. GridLens "
            "cannot guarantee restoration of the Study Case clock, so no "
            "calculation was started.")
    date_found, date_value = _read_setting(study_time, "cDate")
    time_found, time_value = _read_setting(study_time, "cTime")
    if not date_found or not time_found:
        raise OutageAssessmentError(
            "SetTime.cDate or SetTime.cTime is unavailable. GridLens cannot "
            "guarantee restoration of the Study Case clock, so no calculation "
            "was started.")
    return {
        "object": study_time,
        "date": date_value,
        "time": time_value,
    }


def _set_scalar_attribute(obj, attribute, value):
    try:
        setattr(obj, attribute, value)
    except Exception:
        setter = getattr(obj, "SetAttribute", None)
        if not callable(setter):
            return False
        try:
            setter(attribute, value)
        except Exception:
            return False
    found, restored = _read_setting(obj, attribute)
    if not found:
        return False
    left = finite_number(restored)
    right = finite_number(value)
    if left is not None and right is not None:
        return left == right
    return restored == value


def _restore_study_time(state, logger, stage="RESTORE", step=5):
    errors = []
    study_time = state["object"]
    if not _set_scalar_attribute(study_time, "cDate", state["date"]):
        errors.append("SetTime.cDate could not be restored and verified.")
    if not _set_scalar_attribute(study_time, "cTime", state["time"]):
        errors.append("SetTime.cTime could not be restored and verified.")
    if not errors:
        logger.write(
            stage,
            "Restored Study Case time to {}.".format(
                _format_study_time(state["date"], state["time"])), step,
            verbosity=LOG_STANDARD if stage == "RESTORE" else LOG_DETAILED)
    return errors


def _log_qds_settings(qds, result, study_time_state, logger):
    logger.write(
        "SETTINGS",
        "Active ComStatsim settings; GridLens changes only the 'Planned "
        "Outages' option and restores it:", 2)
    for label, attribute in QDS_CORE_SETTINGS:
        found, value = _read_setting(qds, attribute)
        rendered = _format_setting_value(value) if found else "<not exposed>"
        logger.write(
            "SETTINGS",
            "{} [{}] = {}".format(label, attribute, rendered), 2)
    option_names = set(QDS_OPTION_ATTRIBUTES)
    try:
        option_names.update(
            name for name in dir(qds) if name.startswith("iopt_"))
    except Exception:
        pass
    options = []
    for attribute in sorted(option_names):
        found, value = _read_setting(qds, attribute)
        if found:
            options.append("{}={}".format(
                attribute, _format_setting_value(value)))
    logger.write(
        "SETTINGS",
        "Calculation options: {}".format(
            ", ".join(options) if options else "<no exposed iopt_* attributes>"),
        2, verbosity=LOG_DETAILED)
    period_start, period_end = qds_period(qds)
    if period_start is not None:
        logger.write(
            "SETTINGS",
            "Simulated period [{}] = {} .. {}".format(
                qds_period_source(qds), _format_pf_time(period_start), _format_pf_time(period_end)), 2)
    else:
        logger.write(
            "SETTINGS",
            "Simulated period is not readable from this ComStatsim ({}); planned "
            "outages will be judged against the reference time axis.".format(qds_period_source(qds)), 2, "WARNING")
    for attribute in ("iopt_maint", "ciopt_maint", "iopt_action", "iopt_rep"):
        found, value = _read_setting(qds, attribute)
        if found:
            logger.write(
                "SETTINGS", "{} [{}] = {}".format(
                    attribute_label(qds, attribute) or "Planned outages", attribute,
                    _format_setting_value(value)), 2)
    logger.write(
        "SETTINGS",
        "Result object [results] = '{}' ({})".format(
            object_name(result), class_name(result) or "ElmRes"), 2)
    logger.write(
        "SETTINGS",
        "Initial Study Case time: {}".format(_format_study_time(
            study_time_state["date"], study_time_state["time"])), 2, verbosity=LOG_DETAILED)


# PowerFactory reports why it refused a command only in its output window; Python sees "method call failed".
REFUSED_HINT = ("PowerFactory names the cause in its own message just above this line, for example a licence that "
                "does not include the quasi-dynamic simulation or the contingency analysis. The result object of this "
                "run stays in the study case and may be empty.")


def _friendly_exception(exc):
    if exc is None:
        return "unknown error"
    messages = []
    current = exc
    seen = set()
    while current is not None and id(current) not in seen and len(messages) < 3:
        seen.add(id(current))
        text = str(current).strip()
        label = type(current).__name__
        messages.append("{}: {}".format(label, text) if text else label)
        if current.__cause__ is not None:
            current = current.__cause__
        elif not current.__suppress_context__:
            current = current.__context__
        else:
            current = None
    return " -> ".join(messages)


def _generated_by():
    try:
        value = getpass.getuser()
    except Exception:
        value = ""
    return value or os.environ.get("USERNAME") or os.environ.get("USER") or "Unknown user"


class StateRestoreError(OutageAssessmentError):
    """A setting changed by GridLens could not be put back."""


def _same_setting(current, original):
    left, right = finite_number(current), finite_number(original)
    return left == right if left is not None and right is not None else current == original


# The journal of the running assessment; None without one (the report mode of this script).
RESTORE_JOURNAL = None


class RestoreJournal:
    """What this run has changed in PowerFactory and not put back yet, on disk.

    StateGuard only knows its changes in memory: they are lost when PowerFactory dies during a run, and the outages
    would stay 'Ignored'. Every change is appended here before it is written and removed when it is put back, so the
    next run can restore it (restore_interrupted_run). A line cut off by the crash is ignored. When the file cannot
    be written the run goes on and `failure` says why.
    """

    def __init__(self, path):
        self.path = str(path)
        self.pending = {}  # (object full name, attribute): {'original': value, 'written': [values GridLens wrote]}
        self.failure = ''
        self._lines = 0
        try:
            with open(self.path, encoding='utf-8') as source:
                for line in source:
                    try:
                        self._apply(json.loads(line))
                    except (ValueError, KeyError, TypeError):
                        continue
                    self._lines += 1
        except FileNotFoundError:
            pass
        except OSError as exc:
            self.failure = str(exc)

    def note(self, obj, attribute, original, *written):
        name = object_key(obj)
        known = self.pending.get((name, attribute))
        new = [value for value in written if known is None or value not in known['written']]
        if known is None or new:
            self._append({'object': name, 'attribute': attribute,
                          'original': original if known is None else known['original'], 'written': new})

    def restored(self, obj, attribute, value):
        """`value` is back in PowerFactory: forget the change when it is the original one."""
        known = self.pending.get((object_key(obj), attribute))
        if known is not None and _same_setting(value, known['original']):
            self.discard((object_key(obj), attribute))

    def discard(self, key):
        if key in self.pending:
            self._append({'object': key[0], 'attribute': key[1], 'restored': True})

    def _apply(self, entry):
        key = entry['object'], entry['attribute']
        if entry.get('restored'):
            self.pending.pop(key, None)
        else:
            known = self.pending.setdefault(key, {'original': entry['original'], 'written': []})
            known['written'].extend(entry['written'])

    def _append(self, entry):
        try:
            line = json.dumps(entry)
        except (TypeError, ValueError):
            return  # only plain values can be written back later
        self._apply(entry)
        try:
            if not self.pending:
                if os.path.exists(self.path):
                    os.remove(self.path)
                self._lines = 0
            elif self._lines > 1000 + 4 * len(self.pending):
                temporary = self.path + '.tmp'
                with open(temporary, 'w', encoding='utf-8') as target:
                    for (name, attribute), known in self.pending.items():
                        target.write(json.dumps(dict(known, object=name, attribute=attribute)) + '\n')
                os.replace(temporary, self.path)
                self._lines = len(self.pending)
            else:
                with open(self.path, 'a', encoding='utf-8') as target:
                    target.write(line + '\n')  # closing hands it to the system: it survives a dead PowerFactory
                self._lines += 1
        except OSError as exc:
            self.failure = str(exc)


def _journal_objects(app, study_case):
    """{full name: object} of everything a run changes: planned outages, commands and contingencies."""
    found = []
    try:
        found.extend(_find_project_outages(app))
    except OutageAssessmentError:
        pass
    for command in ('ComStatsim', 'ComSimoutage'):
        try:
            found.append(app.GetFromStudyCase(command))
        except Exception:
            continue
        # The result object of the QDS carries the variable selection the run adds to.
        found.append(safe_attr(found[-1], 'results'))
    try:
        inside = list(study_case.GetContents('*', 1) or [])
    except Exception:
        inside = []
    for item in inside:
        found.append(item)
        if class_name(item) == 'ComSimoutage':
            try:
                found.extend(item.GetContents('*', 1) or [])
            except Exception:
                continue
    return {object_key(item): item for item in found if item is not None}


def restore_interrupted_run(app, study_case, journal, logger):
    """Before a run: put back what an earlier run changed and never restored (PowerFactory died during it).

    A setting is only written back while it still has a value GridLens wrote; one changed since is left alone.
    Objects that are not in the active project stay in the journal. When a value cannot be written the run stops.
    """
    if not journal.pending:
        return
    logger.write("RESTORE", "An earlier run did not restore PowerFactory ({} change(s) in {}); putting them back "
                 "first.".format(len(journal.pending), journal.path), 1, "WARNING")
    objects = _journal_objects(app, study_case)
    missing, failed = [], []
    for key in reversed(list(journal.pending)):
        (name, attribute), known = key, journal.pending[key]
        obj = objects.get(name)
        if obj is None:
            missing.append(name)
            continue
        if attribute == 'monitors':
            added = [item for item in obj.GetContents('*.IntMon') or []
                     if object_name(item).startswith(DEFAULT_MONITOR_PREFIX)]
            left = _delete_monitors(added)
            if left:
                failed.append('{}: variable selection {} could not be removed'.format(name, ', '.join(left)))
            else:
                journal.discard(key)
            continue
        found, current = _read_setting(obj, attribute)
        if found and _same_setting(current, known['original']):
            journal.discard(key)
        elif found and not any(_same_setting(current, value) for value in known['written']):
            logger.write("RESTORE", "{} [{}] was changed since that run and stays {} (before the run: {}).".format(
                name, attribute, _format_setting_value(current), _format_setting_value(known['original'])), 1, "WARNING")
            journal.discard(key)
        elif _set_scalar_attribute(obj, attribute, known['original']):
            logger.write("RESTORE", "Put {} [{}] back to {}.".format(
                name, attribute, _format_setting_value(known['original'])), 1)
            journal.discard(key)
        else:
            failed.append('{} [{}]: expected {}'.format(name, attribute, _format_setting_value(known['original'])))
    if missing:
        logger.write("RESTORE", "Not found in the active project and study case, still listed in {}: {}. Activate "
                     "the project of that run, or delete the file after checking.".format(
                         journal.path, clip_text(', '.join(sorted(set(missing))), 600)), 1, "WARNING")
    if failed:
        raise StateRestoreError("PowerFactory could not be put back after an interrupted run; nothing was calculated. "
                                "Check by hand: " + '; '.join(failed))


class StateGuard:
    """Change PowerFactory settings temporarily and always put them back.

    Every value is recorded before it is written. Leaving the block restores
    all of them in reverse order and reads each one back; a setting that cannot
    be restored raises StateRestoreError naming the expected and the found value.
    """

    def __init__(self):
        self._changes = []

    def set(self, obj, attribute, value, label):
        """Write `value`; False when it cannot be written and read back."""
        known, original = _read_setting(obj, attribute)
        if not known:
            return False
        self._changes.append((obj, attribute, original, label))
        if RESTORE_JOURNAL is not None:
            RESTORE_JOURNAL.note(obj, attribute, original, value)
        return _set_scalar_attribute(obj, attribute, value)

    def restore(self):
        errors = []
        for obj, attribute, original, label in reversed(self._changes):
            known, current = _read_setting(obj, attribute)
            if not (known and _same_setting(current, original)) and not _set_scalar_attribute(obj, attribute, original):
                known, current = _read_setting(obj, attribute)
                errors.append("{}: expected {}, read back {}".format(
                    label, _format_setting_value(original),
                    _format_setting_value(current) if known else "unreadable"))
            elif RESTORE_JOURNAL is not None:
                RESTORE_JOURNAL.restored(obj, attribute, original)
        self._changes = []
        return errors

    def __enter__(self):
        return self

    def __exit__(self, kind, failure, _unused):
        errors = self.restore()
        if errors:
            message = ("PowerFactory state restoration failed. Verify the Study Case manually: "
                       + "; ".join(errors))
            if failure is not None:
                message += ". The calculation had stopped before with: " + _friendly_exception(failure)
            raise StateRestoreError(message) from failure
        return False


def _isolate_outages(guard, active_keys, records, label):
    """Let PowerFactory apply exactly `active_keys`: every other outage gets its 'Ignored' flag (outserv) set."""
    for record in records:
        wanted = 0 if record["key"] in active_keys else 1
        if not guard.set(record["_object"], "outserv", wanted, "'Ignored' flag of outage '{}'".format(record["name"])):
            raise OutageAssessmentError(
                "The 'Ignored' flag (outserv) of outage '{}' could not be set, so {} cannot be calculated "
                "with exactly its own planned outages.".format(record["name"], label))


def _apply_overrides(guard, plan):
    """Own dates of a case; only reached when ALLOW_OUTAGE_TIME_OVERRIDE is on."""
    for record in plan.get("overridden") or ():
        start, end = plan["windows"][record["key"]]
        for attribute, value in (("starttime", start), ("endtime", end)):
            if not guard.set(record["_object"], attribute, value, "{} of outage '{}'".format(attribute, record["name"])):
                raise OutageAssessmentError("{} of outage '{}' could not be set for case {}.".format(attribute, record["name"], plan["id"]))


def applied_text(command, records, option=PLANNED_OUTAGE_OPTION):
    """What PowerFactory will apply, read back from the objects: the option and every outage not Ignored."""
    found, value = _read_setting(command, option)
    if found and finite_number(value) == 0.0:
        applied = 'none, the option is off'
    else:
        applied = ', '.join(record['name'] for record in records
                            if finite_number(safe_attr(record['_object'], 'outserv', 1)) == 0.0) or 'none'
    return "Read back before the calculation: 'Planned outages' [{}] = {}; planned outages applied: {}.".format(
        option, _format_setting_value(value) if found else 'unreadable', applied)


def _active_text(plan, background):
    names = [record["name"] for record in plan["members"]] if plan else []
    text = "active: " + (", ".join(names) or "none")
    if background:
        text += "; fixed: " + ", ".join(record["name"] for record in background)
    return text + "; every other planned outage Ignored"


def _calculate_reference(app, study_case, qds, request, records, original_result, logger,
                         result_objects, study_time_state):
    """Phase 1 for REF: R0 without planned outages, or Rfix with exactly the fixed outages."""
    background = request["background"]
    name = REFERENCE_NAME if not background else "Reference (fixed outages)"
    if not background:
        if not _set_scalar_attribute(qds, PLANNED_OUTAGE_OPTION, 0):
            raise OutageAssessmentError(
                "The 'Planned Outages' option [{}] could not be switched off, so a reference free of planned "
                "outages could not be guaranteed. No calculation was started.".format(PLANNED_OUTAGE_OPTION))
        result = _calculate_qds(app, study_case, qds, REFERENCE_CASE_ID, name, original_result, logger, result_objects,
                                reference_fingerprint(request))
        result.update(description="Network state without planned outages.", run_note="iopt_maint=0: no planned outage applied")
    else:
        if not _set_scalar_attribute(qds, PLANNED_OUTAGE_OPTION, 1):
            raise OutageAssessmentError("The 'Planned Outages' option [{}] could not be switched on for the reference with "
                                "fixed outages. No calculation was started.".format(PLANNED_OUTAGE_OPTION))
        logger.case("Case {} · {}".format(REFERENCE_CASE_ID, name))
        logger.detail("Fixed outages active in the reference and in every case: {}".format(
            ", ".join(record["name"] for record in background)))
        with StateGuard() as guard:
            _isolate_outages(guard, {record["key"] for record in background}, records, "the reference")
            logger.detail(applied_text(qds, records))
            result = _calculate_qds(app, study_case, qds, REFERENCE_CASE_ID, name, original_result, logger,
                                    result_objects, reference_fingerprint(request), announce=False)
        result.update(description="Network state with the fixed planned outages.",
                      run_note="iopt_maint=1; " + _active_text(None, background))
    clock_errors = _restore_study_time(study_time_state, logger, "CALCULATION", 4)
    if clock_errors:
        raise OutageAssessmentError("The initial Study Case time could not be restored after REF: {}. The case runs were "
                            "not started.".format("; ".join(clock_errors)))
    return result


def reference_fingerprint(request):
    """Identity of the reference, including the windows of its fixed background outages."""
    background = sorted((record['key'], tuple(record['window'])) for record in request['background'])
    if not background:
        # R0 has no time-dependent background; its existing result identity remains valid.
        return hashlib.sha1(b'').hexdigest()[:12]
    return hashlib.sha256(json.dumps(background, separators=(',', ':')).encode('utf-8')).hexdigest()[:16]


def _case_info(plan):
    return {"id": plan["id"], "name": plan["name"], "kind": "planning_case", "plan": plan,
            "description": plan.get("description") or "Planned outages: {}.".format(
                ", ".join(record["name"] for record in plan["members"]))}


def _calculate_case(app, study_case, qds, plan, request, records, original_result, logger, result_objects,
                    study_time_state):
    """Phase 1 for one planning case with all its outages: the run, or a failed run with its reason.

    A state that cannot be restored stops the whole run.
    """
    background = request["background"]
    info = _case_info(plan)
    logger.case("Case {} · {}".format(plan["id"], plan["name"]))
    logger.detail("Outages: {}".format("; ".join("{} ({})".format(
        record["name"], period_text(*(_format_pf_time(value) for value in plan["windows"][record["key"]])) or "unknown window")
        for record in plan["members"])))
    if plan.get("states"):
        logger.detail("Network states: {}".format(clip_text(states_text(plan), 300)))
    active = {record["key"] for record in plan["members"]} | {record["key"] for record in background}
    note = "iopt_maint=1; " + _active_text(plan, background)
    try:
        with StateGuard() as guard:
            _isolate_outages(guard, active, records, "case " + plan["id"])
            _apply_overrides(guard, plan)
            logger.detail(applied_text(qds, records))
            run = _calculate_qds(app, study_case, qds, plan["id"], plan["name"], original_result, logger,
                                 result_objects, plan["fingerprint"], announce=False)
        run.update(info, run_note=note)
    except (StateRestoreError, RecordingError):
        raise
    except OutageAssessmentError as exc:
        logger.write("CALCULATION", "{} could not be calculated: {}".format(plan["id"], exc), 4, "ERROR")
        log_error_details(logger, exc)
        run = dict(info, failed=str(exc), run_note=note, result_object=result_objects.by_case.get(plan["id"], ""))
    clock_errors = _restore_study_time(study_time_state, logger, "CALCULATION", 4)
    if clock_errors:
        raise OutageAssessmentError(
            "The initial Study Case time could not be restored after {}: {}. "
            "The next case was not started.".format(plan["id"], "; ".join(clock_errors)))
    return run


def evaluate_case(run, reference, logger):
    """Phase 2 for one planning case: read its kept ElmRes and compare it with REF; a failure becomes a failed case."""
    plan = run["plan"]
    info = _case_info(plan)
    logger.case("Evaluation · Case {} · {}".format(plan["id"], plan["name"]))
    if run.get("failed"):
        result = failed_case(info, run["failed"])
        result.update(result_object=run.get("result_object", ""), run_note=run.get("run_note", ""))
        return result
    try:
        result = evaluate_qds(run, info["description"], plan, logger)
        result["run_note"] = run.get("run_note", "")
        checking = time.monotonic()
        try:
            result["outage_checks"] = outage_effects(result, reference, plan)
        except Exception as exc:
            result["outage_checks"] = [(record["name"], OUTAGE_UNCHECKED, "check failed: " + _friendly_exception(exc))
                                       for record in plan["members"]]
        for name, status, reason in result["outage_checks"]:
            logger.detail("Outage '{}': {} - {}.".format(name, status, reason),
                          "WARNING" if status == OUTAGE_NO_EFFECT else "INFO")
        try:
            for line in outage_component_lines(result, reference, plan):
                logger.detail(line, verbosity=LOG_DETAILED)
        except Exception as exc:
            logger.detail("The components of the outages could not be listed: {}.".format(_friendly_exception(exc)),
                          "WARNING")
        try:
            result["outage_persistence"] = outage_persistence(result, reference, plan)
        except Exception as exc:
            result["outage_persistence"] = []
            logger.detail("Whether the outages stay in effect after their windows could not be checked: {}.".format(
                _friendly_exception(exc)), "WARNING")
        for name, stretch, total, until, back in result["outage_persistence"]:
            if stretch:
                logger.detail(
                    "Outage '{}' stays in effect after its window: its components carry no load for {:g} h from the "
                    "window end (until {}), while REF carries load; {}. The switching state of the outage persists "
                    "after its window in the QDS.".format(
                        name, stretch, until, "back in service at " + back if back else
                        "not back in service until the end of the period"), "WARNING")
            else:
                logger.detail("Outage '{}': back in service right at its window end{}.".format(
                    name, "" if not total else " ({:g} h later without load again)".format(total)), verbosity=LOG_DETAILED)
        RUN_STATS.add("check the effect of the outages", time.monotonic() - checking)
        out_of_service = {key for record in plan["members"] for key in record.get("component_keys") or ()}
        started = time.monotonic()
        try:
            with RUN_STATS.measure("compare case with REF"):
                compare_case(result, reference, [plan["windows"][record["key"]] for record in plan["members"]], out_of_service)
            RUN_STATS.case_add(plan["id"], "comparison", time.monotonic() - started)
        except Exception as exc:
            # The QDS ran and its ElmRes is kept; only this case's assessment is lost.
            raise OutageAssessmentError("{} was calculated, but its comparison with the reference failed: {}".format(
                plan["id"], _friendly_exception(exc))) from None
        finally:
            release_values(result)
        assessment = result.get("assessment") or {}
        if not assessment.get("mapped", True):
            logger.detail("The outage windows of {} cannot be placed on the time axis, so every time step of the "
                          "period is compared; this takes longer and is shown in the report.".format(plan["id"]), "WARNING")
        logger.detail("Compared with {} at {} time step(s) ({} inside the outage windows, {} outside where the case "
                      "differs) in {:.1f}s.".format(REFERENCE_ID if reference else "no reference", assessment.get("rows", 0),
                                                    assessment.get("window_rows", 0), assessment.get("spill_rows", 0),
                                                    time.monotonic() - started))
        return result
    except OutageAssessmentError as exc:
        logger.write("EXTRACTION", "{} could not be evaluated: {}".format(plan["id"], exc), 6, "ERROR")
        result = failed_case(info, str(exc))
        result.update(result_object=run.get("result_object", ""), run_note=run.get("run_note", ""))
        return result


def _reused_result(source, plan, request):
    """A case whose outages and windows equal an already calculated case: the same PowerFactory state, the same result."""
    result = dict(source)
    result.update(id=plan["id"], name=plan["name"], plan=plan, is_reference=0,
                  provenance="REUSED from {} (identical outages and windows)".format(source["id"]),
                  description=plan.get("description") or source.get("description", ""))
    result["run_note"] = "not recalculated; " + _active_text(plan, request["background"])
    result["result_object"] = "{} (shared with {})".format(source.get("result_object") or "-", source["id"])
    return result
