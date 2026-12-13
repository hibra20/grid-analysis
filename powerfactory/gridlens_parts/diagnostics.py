# ---------------------------------------------------------------------------
# Runtime errors, diagnostics and PowerFactory outage discovery
# ---------------------------------------------------------------------------

TOTAL_STEPS = 7
# Only planned outages are read. IntOutage is PowerFactory's obsolete outage
# class, which also holds demand transfers (load moved between loads); those
# switch no equipment out of service and are no outage case.
OUTAGE_CLASSES = ("IntPlannedout",)
# PowerFactory describes this ComStatsim option as "Planned Outages". Setting
# it is how planned outages are applied; IntPlannedout exposes no Apply method.
PLANNED_OUTAGE_OPTION = "iopt_maint"
OUTAGE_CONSIDERED = "CONSIDERED"
ASSESSMENT_OK = "NO LIMIT EXCEEDED"
ASSESSMENT_PREEXISTING = "NO ADDITIONAL VIOLATION"
ASSESSMENT_LOADING = "OVERLOAD"
ASSESSMENT_VOLTAGE = "VOLTAGE BAND"
ASSESSMENT_BOTH = "OVERLOAD + VOLTAGE BAND"
ASSESSMENT_SKIPPED = "NOT SIMULATED"
ASSESSMENT_NO_DATA = "NO RESULT DATA IN WINDOW"
ASSESSMENT_NOT_EVALUATED = "NOT EVALUATED"
ASSESSMENT_DEENERGIZED = "DE-ENERGISED NODES"
ASSESSMENT_INCOMPLETE = "INCOMPLETE COVERAGE"
ASSESSMENT_CAUSED = (ASSESSMENT_LOADING, ASSESSMENT_VOLTAGE, ASSESSMENT_BOTH)
ASSESSMENT_ATTENTION = (ASSESSMENT_PREEXISTING, ASSESSMENT_DEENERGIZED, ASSESSMENT_INCOMPLETE)
PLAN_READY = "READY"
PLAN_NOT_SIMULATED = "NOT SIMULATED"
PLAN_NOT_EVALUATED = "NOT EVALUATED"
LOADING_CATEGORIES = ("line", "transformer")
OUTAGE_SKIPPED = "SKIPPED"
OUTAGE_START_ATTRIBUTES = (
    "starttime", "tStart", "t_start", "date_start", "time_start")
OUTAGE_END_ATTRIBUTES = (
    "endtime", "tEnd", "t_end", "date_end", "time_end")
# PowerFactory labels IntPlannedout.components "Components"; it holds the
# equipment the outage switches. The remaining names are legacy fallbacks.
OUTAGE_EQUIPMENT_ATTRIBUTES = (
    "components", "p_target", "pTarget", "pObject", "p_object", "obj_id",
    "pDevice", "cpObject", "pElm", "p_target1", "p_target2")
# ComStatsim carries the simulated period as epoch seconds.
QDS_PERIOD_ATTRIBUTES = (("startTime", "endTime"), ("starttime", "endtime"))
# The kind of time period (calcPeriod). 0 runs stepNumber steps from the day in `date` (YYYYMMDD); startTime and
# endTime then keep the values of an earlier user-defined period (probe of 29 Oct 2026). 4 runs from startTime to
# endTime, as for ComSimoutage. Other kinds are not verified: the period is then unknown and the planned outages
# are judged against the result time axis.
QDS_PERIOD_FROM_DATE, QDS_PERIOD_USER_DEFINED = 0, 4
REFERENCE_CASE_ID = "REF"
OUTAGE_CASE_PREFIX = "OUT"
QDS_CORE_SETTINGS = (
    ("Time period", "calcPeriod"),
    ("Step size", "stepSize"),
    ("Step unit", "stepUnit"),
)
QDS_OPTION_ATTRIBUTES = (
    "iopt_asht", "iopt_at", "iopt_circ", "iopt_cont", "iopt_ctrl",
    "iopt_event", "iopt_fast", "iopt_lim", "iopt_lod", "iopt_method",
    "iopt_net", "iopt_plim", "iopt_pq", "iopt_prot", "iopt_show",
    "iopt_stamode", "iopt_tem", "iopt_time",
)


class OutageAssessmentError(RuntimeError):
    """Expected runtime error with an actionable user-facing message.

    `details` are the facts behind it (objects, values read back, what was
    found), one line each; `hint` is what the engineer can do. Both appear in
    the failure report.
    """

    def __init__(self, message='', details=(), hint=''):
        super().__init__(message)
        self.details = [str(line) for line in details or ()]
        self.hint = hint


class RecordingError(OutageAssessmentError):
    """The kept result object records none of the assessed variables; every further run would do the same."""


# Where the run is and what it has done, for the failure report; reset at the start of every run.
RUN_CONTEXT = {}


def reset_run_context():
    RUN_CONTEXT.clear()
    RUN_CONTEXT.update(step='before step 1', case='', warnings=[], restore='not reached: nothing was changed yet',
                       kept=[], recording_checked=False, log_level=LOG_LEVEL)


reset_run_context()


def log_error_details(logger, exc, level="ERROR"):
    """The detail lines and the hint of a OutageAssessmentError below its message."""
    for line in getattr(exc, 'details', None) or ():
        logger.detail("  " + line, level)
    if getattr(exc, 'hint', ''):
        logger.detail("  What to do: " + exc.hint, level)


def _cause_chain(exc):
    chain, current, seen = [], exc, set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
    return chain


def log_failure(logger, exc):
    """The failure report: what failed, where, why, what PowerFactory holds now and what to do."""
    logger.section("FAILURE REPORT · the run stopped")

    def block(title, lines):
        lines = [line for line in lines if line not in (None, '')]
        if not lines:
            return
        logger.detail(title + ":", "ERROR")
        for line in lines:
            for part in textwrap.wrap(str(line), 104) or ['']:
                logger.detail("    " + part, "ERROR")

    chain = _cause_chain(exc)
    block("Error", ["{}: {}".format(type(exc).__name__, str(exc).strip() or "(no message)")])
    step, case = RUN_CONTEXT.get('failed_at') or (RUN_CONTEXT.get('step'), RUN_CONTEXT.get('case'))
    block("Where", [step, "case: " + case if case else ''])
    block("Caused by", ["{}: {}".format(type(cause).__name__, str(cause).strip()) for cause in chain[1:]])
    block("Details", [line for cause in chain for line in getattr(cause, 'details', None) or ()])
    frames, link = [], exc.__traceback__
    while link is not None:
        frames.append("{}() line {}".format(link.tb_frame.f_code.co_name, link.tb_lineno))
        link = link.tb_next
    block("Code location in the GridLens script (innermost last)", frames[-6:])
    block("PowerFactory state", [RUN_CONTEXT.get('restore')])
    block("Result objects kept in the study case", RUN_CONTEXT.get('kept') or ["none"])
    block("Warnings before the failure", (RUN_CONTEXT.get('warnings') or [])[-6:])
    block("What to do", [next((cause.hint for cause in chain if getattr(cause, 'hint', '')),
                              "Correct the reported condition, verify the active study case, and run GridLens again.")])


LOG_COMPACT, LOG_STANDARD, LOG_DETAILED, LOG_DIAGNOSTIC = LOG_LEVELS = ('compact', 'standard', 'detailed', 'diagnostic')
LOG_LEVEL_LABELS = {LOG_COMPACT: 'Compact', LOG_STANDARD: 'Standard', LOG_DETAILED: 'Detailed', LOG_DIAGNOSTIC: 'Diagnostic'}
LOG_LEVEL_HELP = {
    LOG_COMPACT: 'step headings, warnings and errors, the case results and the completion line',
    LOG_STANDARD: 'compact plus the settings, planning cases, QDS period, applied outages, outage checks, '
                  'time-dependent operation, quality findings and the time measurement',
    LOG_DETAILED: 'standard plus every planned outage with its window, switch states, recorded variables, grids '
                  'and the publication of each table',
    LOG_DIAGNOSTIC: 'detailed plus project paths, the complete data of every planned outage and the object interfaces',
}


def normalized_log_level(level):
    """A known log level; anything else is LOG_LEVEL of the script, and the standard level when that is unknown."""
    if level in LOG_LEVELS:
        return level
    return LOG_LEVEL if LOG_LEVEL in LOG_LEVELS else LOG_STANDARD


def set_log_level(level):
    """The level of every logger of the running run, also the one that reports a failure."""
    RUN_CONTEXT['log_level'] = normalized_log_level(level)


class RunLogger:
    """Structured progress output for the PowerFactory output window.

    Every line has a severity (INFO, WARNING, ERROR) and a verbosity (LOG_LEVELS):
    a line shows when its verbosity is within the chosen level. Warnings, errors,
    section and case headings are always shown.

    Three levels keep a long run readable:

        ====================================  section: one step of the run
         STEP 4/7 · Calculation
        ====================================
        .. Case OUT01 · NE_L1 ..............  case: one QDS run
            indented lines                     details of the current block
    """

    WIDTH = 78

    def __init__(self, app, level=None):
        self.app = app
        self._level = None if level is None else normalized_log_level(level)

    @property
    def level(self):
        return self._level or normalized_log_level(RUN_CONTEXT.get('log_level', LOG_LEVEL))

    @level.setter
    def level(self, value):
        self._level = normalized_log_level(value)

    def shows(self, verbosity):
        return LOG_LEVELS.index(normalized_log_level(verbosity)) <= LOG_LEVELS.index(self.level)

    def _hidden(self, level, verbosity):
        return level not in ("WARNING", "ERROR") and not self.shows(verbosity)

    def _emit(self, line):
        printer = getattr(self.app, "PrintPlain", None)
        if callable(printer):
            try:
                printer(line)
                return
            except Exception:
                pass
        print(line, flush=True)

    def write(self, stage, message, step=None, level="INFO", verbosity=LOG_STANDARD):
        if self._hidden(level, verbosity):
            return
        position = "--/{}".format(TOTAL_STEPS)
        if step is not None:
            position = "{:02d}/{}".format(step, TOTAL_STEPS)
        if level in ("WARNING", "ERROR") and stage != "FAILED":
            _remember_warning(message)
        # Clock time, and the run time without the time the case manager window stood open.
        self._emit("[GridLens][{}][{}][{}][{} +{:.1f}s] {}".format(
            position, level, stage, datetime.now().strftime("%H:%M:%S"), RUN_STATS.run_time(), message))

    def _plain(self, text, level="INFO"):
        self._emit("[GridLens]{} {}".format(
            "" if level == "INFO" else "[" + level + "]", text))

    def section(self, title):
        self._emit("")
        self._plain("=" * self.WIDTH)
        self._plain(" " + title)
        self._plain("=" * self.WIDTH)

    def step(self, number, title):
        RUN_CONTEXT['step'] = "STEP {}/{} \u00b7 {}".format(number, TOTAL_STEPS, title)
        RUN_CONTEXT['case'] = ''
        RUN_STATS.start_step(number, title)
        self.section(RUN_CONTEXT['step'])

    def case(self, title):
        RUN_CONTEXT['case'] = title
        head = ".. " + title + " "
        self._plain(head + "." * max(3, self.WIDTH - len(head)))

    def detail(self, message, level="INFO", verbosity=LOG_STANDARD):
        if self._hidden(level, verbosity):
            return
        if level == "WARNING":
            _remember_warning(message)
        self._plain("    " + message, level)

    def table(self, header, rows, level="INFO", verbosity=LOG_STANDARD):
        """Rows of strings in aligned columns; the last column is not padded."""
        if self._hidden(level, verbosity):
            return
        lines = ([tuple(header)] if header else []) + [
            tuple(str(cell) for cell in row) for row in rows]
        if not lines:
            return
        widths = [max(len(line[i]) for line in lines) for i in range(len(lines[0]))]
        for number, line in enumerate(lines):
            self.detail("  ".join(
                cell.ljust(widths[i]) if i < len(line) - 1 else cell
                for i, cell in enumerate(line)), level)
            if header and number == 0:
                self.detail("  ".join(
                    "-" * widths[i] if i < len(line) - 1 else "-" * min(widths[i], 40)
                    for i in range(len(line))))


class WarningGroup:
    """Warnings of one kind about many objects: one line each from the detailed level on, else one line per kind."""

    def __init__(self, logger, stage, step, noun='planned outage(s)'):
        self.logger, self.stage, self.step, self.noun = logger, stage, step, noun
        self.kinds = {}

    def add(self, kind, message, name):
        if self.logger.shows(LOG_DETAILED):
            self.logger.write(self.stage, message, self.step, "WARNING")
        else:
            self.kinds.setdefault(kind, []).append(name)

    def flush(self):
        for kind, names in self.kinds.items():
            self.logger.write(self.stage, "{} {}: {}: {}.".format(
                len(names), self.noun, kind, clip_text(', '.join(names), 300)), self.step, "WARNING")
        self.kinds = {}


def _warn(stage, message):
    """A warning from a place that has no logger at hand: into the output window of the running assessment."""
    logger = RUN_CONTEXT.get('logger')
    if logger is None:
        _remember_warning(message)
    else:
        logger.write(stage, message, level='WARNING')


def _cleanup(obj, method, what):
    """Call a tidy-up method such as Delete or Release. A failure is reported (once per step and run) and never
    replaces the result or the error being handled."""
    try:
        getattr(obj, method)()
    except Exception as exc:
        reported = RUN_CONTEXT.setdefault('cleanup_reported', set())
        if what not in reported:
            reported.add(what)
            _warn('CLEANUP', "{} failed: {}".format(what, _friendly_exception(exc)))


def _remember_warning(message):
    warnings = RUN_CONTEXT.setdefault('warnings', [])
    if len(warnings) < 200:
        warnings.append(((RUN_CONTEXT.get('case') or '') + ': ' if RUN_CONTEXT.get('case') else '') + message.strip())


class RunStats:
    """Time and calls per service and the number of calculations of one run, for the summary at its end."""

    # Order of the summary; services not listed follow in the order they were first used.
    COUNT_LABELS = (
        ('qds_runs', 'QDS runs (ComStatsim.Execute)'), ('qds_steps', 'QDS time steps calculated'),
        ('reused_cases', 'cases reused without a QDS run'), ('series', 'result series read'),
        ('values', 'result values read'), ('columns_bulk', 'result columns read in one call (GetColumnValues)'),
        ('values_cellwise', 'result values read one by one (GetValue, slow)'), ('n1_created', 'contingency analyses created'),
        ('n1_sweeps', 'contingency analysis runs (ComSimoutage.Execute)'), ('n1_times', 'n-1 study times calculated'),
        ('n1_loadflows', 'contingency load flows (study time x contingency)'),
        ('n1_classified', 'n-1 results classified'), ('report_rows', 'report table rows built'))

    def __init__(self):
        self.started = time.monotonic()
        self.services = {}
        self.counts = {}
        # The time the case manager window stood open (the engineer's time) is no run time; services
        # measured meanwhile (building the window) are kept apart.
        self.waited = 0.0
        self._wait_started = None
        self.wait_services = {}
        self.steps = []
        self._step = None
        self.cases = {}
        # Parts of a service ({service: {part: [calls, seconds]}}), shown indented below it; they are inside its
        # time and do not count twice.
        self.parts = {}

    def run_time(self):
        """Seconds since the start without the time the case manager window stood open."""
        now = time.monotonic()
        waiting = self.waited + (now - self._wait_started if self._wait_started is not None else 0.0)
        return max(0.0, now - self.started - waiting)

    def wait(self):
        """with RUN_STATS.wait(): the block (the open case manager window) is not run time."""
        stats = self

        class _Wait:
            def __enter__(self):
                stats._wait_started = time.monotonic()
                return self

            def __exit__(self, *_unused):
                stats.waited += time.monotonic() - stats._wait_started
                stats._wait_started = None
                return False
        return _Wait()

    def start_step(self, number, title):
        self.finish_step()
        self._step = (number, title, self.run_time())

    def finish_step(self):
        if self._step is not None:
            number, title, began = self._step
            self.steps.append((number, title, self.run_time() - began))
            self._step = None

    def part(self, service, name, seconds, calls=1):
        """Time of one part of `service`, e.g. the PowerFactory calls while reading results."""
        entry = self.parts.setdefault(service, {}).setdefault(name, [0, 0.0])
        entry[0] += calls
        entry[1] += max(0.0, seconds)

    def part_seconds(self, service, name):
        return self.parts.get(service, {}).get(name, [0, 0.0])[1]

    def case_add(self, case_id, phase, seconds):
        """Time of one phase (calculation, reading, comparison, n-1) of one case."""
        phases = self.cases.setdefault(case_id, {})
        phases[phase] = phases.get(phase, 0.0) + max(0.0, seconds)

    def add(self, service, seconds, calls=1):
        entry = (self.wait_services if self._wait_started is not None else self.services).setdefault(service, [0, 0.0])
        entry[0] += calls
        entry[1] += max(0.0, seconds)

    def count(self, name, number=1):
        self.counts[name] = self.counts.get(name, 0) + number

    def measure(self, service):
        """with RUN_STATS.measure('...'): adds the time of the block to the service."""
        stats = self

        class _Block:
            def __enter__(self):
                self.started = time.monotonic()
                return self

            def __exit__(self, *_unused):
                stats.add(service, time.monotonic() - self.started)
                return False
        return _Block()

    CASE_PHASES = ('calculation', 'reading', 'comparison', 'n-1')

    def step_rows(self):
        total = self.run_time()
        return [("STEP {}/{} \u00b7 {}".format(number, TOTAL_STEPS, title), '{:.1f}'.format(seconds),
                 '{:.0f} %'.format(100.0 * seconds / total) if total else '-') for number, title, seconds in self.steps]

    def case_rows(self):
        return [(case_id,) + tuple('{:.1f}'.format(phases[phase]) if phase in phases else '-' for phase in self.CASE_PHASES)
                + ('{:.1f}'.format(sum(phases.values())),) for case_id, phases in self.cases.items()]

    def rows(self):
        total = self.run_time()
        def share(seconds):
            return '{:.0f} %'.format(100.0 * seconds / total) if total else '-'
        rows = []
        for service, (calls, seconds) in self.services.items():
            rows.append((service, str(calls), '{:.1f}'.format(seconds), share(seconds)))
            rows += [('  - ' + name, str(part_calls), '{:.1f}'.format(part_seconds), share(part_seconds))
                     for name, (part_calls, part_seconds) in self.parts.get(service, {}).items()]
        measured = sum(seconds for _, seconds in self.services.values())
        rows.append(('other (logging, checks, waiting)', '-', '{:.1f}'.format(max(0.0, total - measured)), '-'))
        rows.append(('total', '-', '{:.1f}'.format(total), '100 %'))
        return rows

    def count_rows(self):
        return [(label, '{:,}'.format(self.counts[key]).replace(',', ' ')) for key, label in self.COUNT_LABELS
                if self.counts.get(key)]


RUN_STATS = RunStats()


def log_run_summary(logger, stats=None):
    """The time per step, case and service and the number of calculations, at the end of every run (also a failed
    one). Run time leaves out the time the case manager window stood open; that time is named apart."""
    stats = stats or RUN_STATS
    stats.finish_step()
    waited = "case manager window open {:.1f} s, not counted".format(stats.waited) if stats.waited else ""
    if not logger.shows(LOG_STANDARD):
        slowest = max(stats.steps, key=lambda entry: entry[2]) if stats.steps else None
        logger.write("SUMMARY", "Run time {:.1f} s{}{}.".format(
            stats.run_time(), " ({})".format(waited) if waited else "",
            "; longest step {} ({:.1f} s)".format(slowest[1], slowest[2]) if slowest else ""), verbosity=LOG_COMPACT)
        return
    logger.section("RUN SUMMARY · time measurement and calculations")
    logger.detail("Run time {:.1f} s{}.".format(stats.run_time(), "; " + waited if waited else ""))
    if stats.steps:
        logger.table(("Step", "Time [s]", "Share"), stats.step_rows())
    if stats.cases:
        logger.detail("")
        logger.table(("Case",) + tuple(phase.capitalize() + " [s]" for phase in stats.CASE_PHASES) + ("Total [s]",),
                     stats.case_rows())
    logger.detail("")
    logger.table(("Service", "Calls", "Time [s]", "Share"), stats.rows())
    if stats.wait_services:
        logger.detail("While the case manager window stood open (not counted): {}.".format(", ".join(
            "{} {:.1f} s".format(service, seconds) for service, (_calls, seconds) in stats.wait_services.items())),
            verbosity=LOG_DETAILED)
    counted = stats.count_rows()
    if counted:
        logger.detail("")
        logger.table(("Calculations", "Number"), counted)


def _call_without_or_with_zero(method):
    try:
        return method()
    except TypeError:
        return method(0)


def _declared_attributes(obj):
    """Name and value of every attribute the object itself declares."""
    names = []
    for getter_name in ("GetAttributes", "GetAttributeNames"):
        getter = safe_attr(obj, getter_name)
        if not callable(getter):
            continue
        try:
            returned = _call_without_or_with_zero(getter)
        except Exception:
            continue
        names = sorted({str(item).strip() for item in returned or ()
                        if str(item).strip()})
        if names:
            break
    described = []
    for name in names:
        value = safe_attr(obj, name)
        if callable(value):
            continue
        described.append("{}={}".format(
            name, clip_text(value, MAX_LABEL_LENGTH) if value is not None else ""))
    return described


def describe_object_api(obj):
    """Report which callables and parameters a PowerFactory object exposes."""
    methods = []
    parameters = []
    try:
        names = sorted(dir(obj))
    except Exception:
        names = []
    for name in names:
        if name.startswith("_"):
            continue
        member = safe_attr(obj, name)
        if member is None:
            continue
        target = methods if callable(member) else parameters
        target.append(name)
    parts = [
        "class={}".format(class_name(obj) or "unknown"),
        "methods: {}".format(", ".join(methods) or "none visible"),
        "parameters: {}".format(", ".join(parameters) or "none visible"),
    ]
    declared = _declared_attributes(obj)
    if declared:
        parts.append("declared attributes: {}".format(", ".join(declared)))
    return clip_text("; ".join(parts), MAX_DIAGNOSTIC_LENGTH)


def _same_object(left, right):
    if left is right:
        return True
    if left is None or right is None:
        return False
    return object_key(left) == object_key(right)


def _set_attribute(obj, name, value):
    try:
        setattr(obj, name, value)
    except Exception:
        setter = getattr(obj, "SetAttribute", None)
        if not callable(setter):
            return False
        setter(name, value)
    return _same_object(safe_attr(obj, name), value)


def _as_objects(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [item for item in value if item is not None]
    return [value]


def _format_pf_time(value):
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        return value.strip()
    numeric = finite_number(value)
    if numeric is None:
        return str(value)
    if numeric > 315532800:
        # Compact local time: the report cells are narrow and the time-axis
        # labels already read this way.
        try:
            return datetime.fromtimestamp(numeric).strftime("%Y-%m-%d %H:%M")
        except (OSError, OverflowError, ValueError):
            pass
    return "{:g}".format(numeric)


def _first_attribute(obj, names):
    for name in names:
        value = safe_attr(obj, name)
        if value not in (None, "", []):
            return value
    return None


def _outage_parts(outage):
    """(actions, {key: object}) of an outage, read once: its children and the equipment that it and they name."""
    try:
        children = outage.GetContents("*", 1) or []
    except TypeError:
        try:
            children = outage.GetContents("*") or []
        except Exception:
            children = []
    except Exception:
        children = []
    actions = []
    related = {}
    for holder in [outage] + list(children):
        if holder is not outage:
            holder_class = class_name(holder)
            if holder_class.startswith(("Evt", "Sta", "Int")):
                actions.append("{} {}".format(holder_class, object_name(holder)).strip())
        for attribute in OUTAGE_EQUIPMENT_ATTRIBUTES:
            for item in _as_objects(safe_attr(holder, attribute)):
                if not isinstance(item, (str, int, float, bool)) and item is not outage:
                    related.setdefault(object_key(item), item)
    return actions, related


def _outage_details(outage, parts=None):
    """Collect display-only outage context without exposing full PF paths."""
    actions, related = parts or _outage_parts(outage)
    equipment = [(class_name(item), object_name(item)) for item in related.values()]
    equipment.sort(key=lambda entry: (entry[1].casefold(), entry[0]))
    equipment_names = ", ".join(name for _, name in equipment)
    equipment_types = ", ".join(sorted({kind for kind, _ in equipment if kind}))
    action_text = "; ".join(sorted(set(actions)))
    if not action_text:
        action_text = object_description(outage)
    start = _first_attribute(outage, OUTAGE_START_ATTRIBUTES)
    end = _first_attribute(outage, OUTAGE_END_ATTRIBUTES)
    return equipment_names, equipment_types, action_text, _format_pf_time(start), _format_pf_time(end)


def _find_project_outages(app):
    """Return unique planned outages from the operational-library folder.

    The whole active project is searched only when the outage folder yields
    none, because a recursive search of a large project is expensive.
    """
    folders = []
    getter = getattr(app, "GetProjectFolder", None)
    if callable(getter):
        for key in ("outage", "outages"):
            try:
                folders.extend(_as_objects(getter(key)))
            except Exception:
                pass
    found, queries = _outages_below(folders)
    if not found:
        try:
            project = _as_objects(app.GetActiveProject())
        except Exception:
            project = []
        more, more_queries = _outages_below(project)
        found, queries = found + more, queries + more_queries
    if queries == 0:
        raise OutageAssessmentError(
            "Planned-outage discovery could not query the operational library "
            "or active project. No calculation was started.")
    unique = {}
    for outage in found:
        if class_name(outage) in OUTAGE_CLASSES:
            unique[object_key(outage)] = outage
    return sorted(unique.values(), key=lambda item: (
        object_name(item).casefold(), class_name(item), object_key(item)))


def _outages_below(roots):
    """(outages, successful queries) of a recursive search below each root."""
    found, queries = [], 0
    for root in roots:
        for outage_class in OUTAGE_CLASSES:
            pattern = "*.{}".format(outage_class)
            try:
                values = root.GetContents(pattern, 1) or []
                queries += 1
            except TypeError:
                try:
                    values = root.GetContents(pattern) or []
                    queries += 1
                except Exception:
                    values = []
            except Exception:
                values = []
            found.extend(values)
    return found, queries


BRANCH_CLASSES = ("ElmLne", "ElmTr2", "ElmTr3", "ElmCoup")


def outage_branches(outage, parts=None):
    """Branches an outage switches off, from its components and its actions."""
    _, related = parts or _outage_parts(outage)
    return [item for item in related.values() if class_name(item) in BRANCH_CLASSES]


def outage_component_keys(outage, parts=None):
    """Keys of every object the outage or its actions name as components."""
    _, related = parts or _outage_parts(outage)
    return sorted(related)


def _outage_record(outage):
    parts = _outage_parts(outage)
    equipment, equipment_type, actions, start, end = _outage_details(outage, parts)
    _, related = parts
    branches = [item for key, item in related.items() if class_name(item) in BRANCH_CLASSES]
    return {
        "branches": branches,
        "equipment_keys": [key for key, item in related.items() if class_name(item) in BRANCH_CLASSES],
        "component_keys": sorted(related),
        "key": object_key(outage),
        "originally_ignored": finite_number(safe_attr(outage, "outserv", 0)) == 1.0,
        "id": object_name(outage),
        "name": object_name(outage),
        "source_class": class_name(outage),
        "status": "PENDING",
        "skip_reason": "",
        "equipment_name": equipment,
        "equipment_type": equipment_type,
        "switching_actions": actions,
        "start_time": start,
        "end_time": end,
        "priority": finite_number(safe_attr(outage, "priority", 0)) or 0,
        "window": outage_window(outage),
        "_object": outage,
    }


def attribute_label(obj, attribute):
    """PowerFactory's own label of an attribute (GetAttributeDescription), '' when it gives none."""
    describe = getattr(obj, "GetAttributeDescription", None)
    if not callable(describe):
        return ""
    try:
        text = describe(attribute)
    except Exception:
        return ""
    return str(text).strip() if isinstance(text, str) else ""


def data_attributes_text(obj, limit=40):
    """'name=value' of the data attributes an object shows (dir(); GetAttributes fails on data objects)."""
    try:
        names = [name for name in dir(obj) if not name.startswith("_")]
    except Exception:
        return "not readable"
    parts = []
    for name in sorted(names):
        value = safe_attr(obj, name)
        if callable(value) or value is None:
            continue
        if class_name(value):
            shown = "'{}' ({})".format(object_name(value), class_name(value))
        elif isinstance(value, (list, tuple)):
            shown = "[{}]".format(", ".join(object_name(item) if class_name(item) else clip_text(str(item), 20)
                                            for item in value[:6]) + (", ..." if len(value) > 6 else ""))
        elif name.lower().endswith("time") and finite_number(value) is not None:
            shown = _format_pf_time(value)
        else:
            shown = clip_text(str(value), 40)
        parts.append("{}={}".format(name, shown))
    return "; ".join(parts[:limit]) + (" and {} more".format(len(parts) - limit) if len(parts) > limit else "")


def outage_contents_text(outage):
    """What an outage object holds below itself (switching and other actions), with their data, one line each."""
    try:
        children = list(outage.GetContents("*") or [])
    except Exception:
        children = []
    return ["{} '{}': {}".format(class_name(child), object_name(child), data_attributes_text(child, 20))
            for child in children]


SWITCH_CLASSES = ("ElmCoup", "StaSwitch")


def switch_states(app):
    """{key: (name, on_off)} of every calculation-relevant switch; {} when they cannot be read."""
    found = {}
    for kind in SWITCH_CLASSES:
        try:
            switches = list(app.GetCalcRelevantObjects("*." + kind) or [])
        except Exception:
            switches = []
        for switch in switches:
            state = finite_number(safe_attr(switch, "on_off"))
            if state is not None:
                found[object_key(switch)] = (object_name(switch), state)
    return found


def switch_changes_text(before, after):
    """The switches whose state differs between two snapshots, e.g. "CB1 closed -> open"."""
    word = {0.0: "open", 1.0: "closed"}
    changed = ["{} {} -> {}".format(name, word.get(state, state), word.get(after[key][1], after[key][1]))
               for key, (name, state) in sorted(before.items(), key=lambda entry: entry[1][0])
               if key in after and after[key][1] != state]
    return changed


def outage_window(outage):
    """The outage's (start, end) in epoch seconds, where PowerFactory has them."""
    start = finite_number(_first_attribute(outage, OUTAGE_START_ATTRIBUTES))
    end = finite_number(_first_attribute(outage, OUTAGE_END_ATTRIBUTES))
    return start, end


def window_overlaps_period(window, period):
    """True or False when both are readable, None when the answer is unknown."""
    start, end = window
    begin, finish = period
    if begin is None or finish is None:
        return None
    if start is None and end is None:
        return None
    if start is not None and start > finish:
        return False
    if end is not None and end < begin:
        return False
    return True


def classify_planned_outages(app, logger, period=(None, None)):
    """Report which planned outages PowerFactory will apply for this period.

    GridLens never applies an outage itself. PowerFactory does that during the
    calculation once PLANNED_OUTAGE_OPTION is set, driven by each outage's own
    time window. This pass only decides what to tell the reader, and whether an
    outage run is worth starting at all.
    """
    objects = _find_project_outages(app)
    records = [_outage_record(item) for item in objects]
    names = {}
    for record in records:
        names[record["name"]] = names.get(record["name"], 0) + 1
    for record in records:
        if names[record["name"]] > 1:
            record["id"] = "{} ({})".format(
                record["name"], _key_discriminator(object_key(record["_object"])))
    logger.write(
        "OUTAGES", "Found {} planned outage object(s).".format(len(records)), 3)
    candidates = []
    # One warning line per outage from the detailed level on; below, one line per kind with the names.
    grouped = WarningGroup(logger, "OUTAGES", 3)
    for index, record in enumerate(records, 1):
        outage = record["_object"]
        prefix = "Outage {}/{} '{}': ".format(index, len(records), record["name"])
        if finite_number(safe_attr(outage, "outserv", 0)) == 1.0:
            record["status"] = OUTAGE_SKIPPED
            record["skip_reason"] = "Outage object is disabled (outserv=1)."
            grouped.add("disabled in PowerFactory (outserv=1)", prefix + record["skip_reason"], record["name"])
            continue
        window = outage_window(outage)
        overlap = window_overlaps_period(window, period)
        if overlap is False:
            record["status"] = OUTAGE_SKIPPED
            record["outside_period"] = True
            record["skip_reason"] = (
                "Outage window {} to {} lies outside the simulated period "
                "{} to {}.".format(
                    _format_pf_time(window[0]), _format_pf_time(window[1]),
                    _format_pf_time(period[0]), _format_pf_time(period[1])))
            grouped.add("window outside the simulated period {} to {}".format(
                _format_pf_time(period[0]), _format_pf_time(period[1])), prefix + record["skip_reason"], record["name"])
            continue
        record["status"] = OUTAGE_CONSIDERED
        if overlap is True:
            record["skip_reason"] = ""
            logger.write(
                "OUTAGES",
                prefix + "window {} to {} overlaps the simulated period; "
                "PowerFactory will apply it.".format(
                    _format_pf_time(window[0]), _format_pf_time(window[1])), 3, verbosity=LOG_DETAILED)
        else:
            record["skip_reason"] = (
                "The outage window could not be compared with the simulated "
                "period; PowerFactory decides whether it applies.")
            grouped.add("window not comparable with the simulated period, PowerFactory decides whether it applies",
                        prefix + record["skip_reason"], record["name"])
            logger.write("DIAGNOSTIC", prefix + describe_object_api(outage), 3, verbosity=LOG_DIAGNOSTIC)
        candidates.append(record)
    grouped.flush()
    logger.table(
        ("#", "Planned outage", "Class", "Status", "Window", "Equipment"),
        [(number, record["name"], record["source_class"], record["status"],
          period_text(record["start_time"], record["end_time"]) or "unknown",
          clip_text(record["equipment_name"] or "none listed", 60))
         for number, record in enumerate(records, 1)], verbosity=LOG_DETAILED)
    logger.detail("Where each outage object is stored (project path):", verbosity=LOG_DIAGNOSTIC)
    logger.table(
        ("#", "Planned outage", "Location"),
        [(number, record["name"], object_key(record["_object"]))
         for number, record in enumerate(records, 1)], verbosity=LOG_DIAGNOSTIC)
    logger.detail("What each outage object holds (its data and the actions below it):", verbosity=LOG_DIAGNOSTIC)
    for number, record in enumerate(records, 1):
        logger.detail("{} {}: {}".format(number, record["name"], data_attributes_text(record["_object"])), verbosity=LOG_DIAGNOSTIC)
        contents = outage_contents_text(record["_object"])
        for line in contents:
            logger.detail("    below it: " + line, verbosity=LOG_DIAGNOSTIC)
        if not contents:
            logger.detail("    below it: nothing (no own switching actions; PowerFactory isolates the components itself)", verbosity=LOG_DIAGNOSTIC)
    return records, candidates
