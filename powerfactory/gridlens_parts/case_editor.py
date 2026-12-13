# ---------------------------------------------------------------------------
# Case manager dialog (PyQt6 or PyQt5, Qt Widgets)
#
# Configuration only: the dialog reads the planned outages GridLens already
# collected and edits a configuration dictionary. It writes nothing into
# PowerFactory. Every QDS starts after the dialog is closed.
# ---------------------------------------------------------------------------
class CaseManagerUnavailable(OutageAssessmentError):
    """PyQt or Qt cannot open a window in this PowerFactory installation."""


# The first column of the outage list is a check box: ticked = in the selected case.
MARK_IN_CASE, MARK_FIXED, MARK_FREE = '\u2611 in case', 'fixed', '\u2610'
RULE_LABELS = (('not_overlap', 'must not overlap'), ('order', 'second only after the first'), ('together', 'only together'))
OUTAGE_FILTERS = ('All planned outages', 'Not in this case', 'In simulated period', 'Ignored in PowerFactory')

# Keys of the case manager: (key sequence, where, what). Delete and BackSpace
# both work, so the key labelled "delete" on any keyboard does it.
KEYBOARD_SHORTCUTS = (
    ('Delete / BackSpace', 'case list', 'delete the selected case (asks first)'),
    ('Delete / BackSpace', 'outages of the case', 'remove the selected outages from the case'),
    ('Delete / BackSpace', 'fixed background outages', 'remove the selected outages from the fixed background'),
    ('Delete / BackSpace', 'rules', 'remove the selected rules'),
    ('Space', 'case list', 'switch the Run flag of the focused case'),
    ('Space', 'available outages', 'tick or untick the focused outage'),
    ('Enter', 'available outages', 'add all selected outages to the case'),
    ('F2 / Enter', 'case list', 'rename the case in place'),
    ('Ctrl+A', 'any table', 'select every shown row'),
    ('Ctrl+N', 'window', 'new case'),
    ('Ctrl+F', 'window', 'search the available outages'),
    ('Ctrl+S', 'window', 'save configuration'),
    ('Ctrl+O', 'window', 'load saved configuration'),
    ('Ctrl+Enter', 'window', 'start calculation'),
    ('Escape', 'window', 'end an in-place edit, otherwise cancel'),
)

SETTINGS_INTRO = ('Limits and classification parameters (category A) only interpret calculated results; they never '
                  'change a load flow, a rating or the network model. Calculation parameters (category B) stay read '
                  'only until the PowerFactory contingency interface is verified. Settings are stored provisionally '
                  'in the case configuration file of this project, not yet inside the PowerFactory project.')
CONTINGENCIES_NOT_READ = 'not read'
N1_NOTE = ("Calculated with a contingency analysis (ComSimoutage) GridLens defines and keeps: one contingency "
           "per branch element of the n-1 grids. Its time sweep covers the outage windows of each case: at the QDS "
           "steps with n-0, every 'n-1 time step' of the Settings without n-0 (no quasi-dynamic simulation). Results "
           "appear in the log and in the contingency and quality sections of the reports.")
# Case-manager help texts describing each control's effect on the calculation.
HELP_TEXTS = {
    'description': "Double-click to write or change the description of the case: Enter or a click elsewhere "
                   "applies, Escape cancels.",
    'enabled': "Run flag: include this case in the calculation\n"
               "Ticked: the case is calculated and reported, in its own QDS run with the result object "
               "OA_<stamp>_<case>. A case with exactly the same outages and windows as another is calculated "
               "once and reported as REUSED.\n"
               "Unticked: status 'excluded'. The case stays in the configuration but is neither calculated nor "
               "reported. Other cases stay unchanged.",
    'case_limit': "At most the number of planning cases set in Settings -> Report and run (GridLens default {}). Each "
                  "case is one more QDS run over the complete period.".format(MAX_CASES),
    'New': "Creates the next case (C1, C2, ...) with the name 'Case n'. Double-click it to rename it. Key: Ctrl+N.",
    'Copy': "New independent case with the same planned outages and own dates. Changes affect only the copy.",
    'Delete': "Removes only the selected case after confirmation. Other cases and the planned outages in PowerFactory "
              "stay unchanged. Key: Delete in the case list.",
    'one_per_outage': "Replaces all cases by one case per planned outage in the simulated period (GridLens 7 "
                      "behaviour), up to the case limit of the Settings. Ignored and fixed outages get none. Asks "
                      "before replacing.",
    'add': "Assigns all selected planned outages to the selected case at once. Same as Enter. For one outage, "
           "tick its box in the first column.\n"
           "An outage already in the case or fixed is refused with the reason.",
    'fix': "Makes the selected planned outages fixed background outages: active in the reference (Rfix) and in "
           "every case. Not possible while an outage is assigned to a case, so it never acts twice.",
    'details': "What PowerFactory holds for the planned outage: object, equipment, window, priority, status and "
               "the cases that use it. Own dates per case are entered there. Same as a double-click on the row.",
    'remove': "Ends only the assignment to this case; the planned outage in PowerFactory stays unchanged. "
              "Same as the Delete key.",
    'unfix': "The selected outages are no longer fixed; the reference becomes R0 when none is left. Key: Delete.",
    'timeline': "Planning check only, no load flow and no dates: which outages of this case are active at the same "
                "time and in which order. Blue: case outage, "
                "grey: fixed background outage, shaded: several outages at the same time (normal, no problem), light band: a "
                "long empty period drawn short.",
    'rule_kind': "must not overlap: a case with both outages is refused if their windows overlap.\n"
                 "second only after the first: the second may only start after the first has ended.\n"
                 "only together: a case with one of them must contain the other, at the same time.\n"
                 "Rules apply to every case; a case that breaks one is not calculated and is reported.",
    'n0': "n-0 - quasi-dynamic simulation\nCalculates the reference and every planning case with the "
          "quasi-dynamic simulation (ComStatsim). Untick it for an n-1 analysis only: then no QDS runs, the n-1 "
          "time sweep samples the outage windows with the n-1 time step of the Settings.",
    'n1': "n-1 - reference contingency analysis\nAssesses the security of the base network without planned outages. "
          "Every defined unplanned single contingency is assessed at the chosen points in time.\n" + N1_NOTE,
    'n1_prime': "(n-1)' - contingency analysis with planned-outage scenarios\nAssesses a planned-outage scenario with "
                "the planned outages valid at each point in time and one additional unplanned contingency. The results "
                "are compared with n-1. Needs n-1.\n" + N1_NOTE,
    'planned_outages': "Planned outages from the PowerFactory Outage Management library. Their validity in time and "
                       "their switching effect are taken into account in the assigned scenarios.",
    'qds': "The time step is taken from PowerFactory. With a QDS time step of two hours, n-1 and (n-1)' are assessed "
           "at the same points in time. Every run covers the complete ComStatsim period; GridLens changes neither "
           "the period nor the time step.",
    'log': "How much the output window shows during the run; saved with the cases of this project. Warnings and "
           "errors always show.\n" + "\n".join('{}: {}.'.format(LOG_LEVEL_LABELS[level], LOG_LEVEL_HELP[level])
                                                for level in LOG_LEVELS),
    'results': "Calculate now: every case is calculated into a new kept result object OA_<stamp>_<case>, then "
               "evaluated.\nRe-evaluate a kept run: nothing is calculated and PowerFactory is not changed; the result "
               "objects of that run are read again and assessed with the current settings (limits, tolerances, grids). "
               "A case whose outages or windows changed since that run is reported as NOT EVALUATED.",
    'status_line': "Click to open the Case Manager tab: what will be calculated and every problem or warning.",
    'preview': "Shows or hides the calculation preview: which cases are calculated, with which reference, settings and "
               "planned outages. It never calculates anything.",
    'save': "Writes the configuration file of this project (cases, fixed outages, rules and settings, with revision, "
            "user and time). The project is not touched. Key: Ctrl+S.",
    'load': "Reads the saved configuration file again; unsaved changes in the window are replaced. Key: Ctrl+O.",
    'start': "Checks the configuration and the settings, closes the window and runs the selected PowerFactory "
             "calculations: the reference and one QDS run per case. The results stay in PowerFactory as result objects "
             "and are published to the GridLens report tables; the PDF report is created in PowerFactory as a separate "
             "step. Key: Ctrl+Enter.",
    'cancel': "Closes the window: nothing is calculated, saved or changed in the project. Key: Escape.",
}
# Hover texts of the Settings tab, per setting; a read-only setting adds why it is read only.
SETTING_HELP = {
    'line_warning': "From this loading GridLens marks a line as conspicuous (pie chart class, appendix). The warning "
                    "threshold does not change the physical capability of the equipment.",
    'transformer_warning': "From this loading GridLens marks a transformer as conspicuous (pie chart class, appendix). "
                           "The warning threshold does not change the physical capability of the equipment.",
    'line_limit': "Maximum n-0 loading of lines: limit for assessing the undisturbed base network. The default comes "
                  "from the existing GridLens configuration (100 %). Loading above it is a violation; exactly on it is none.",
    'transformer_limit': "Maximum n-0 loading of transformers: limit for assessing the undisturbed base network. The "
                         "default comes from the existing GridLens configuration (100 %).",
    'n1_limit_mode': "Maximum n-1 loading: limit for assessing equipment after an additional unplanned outage. n-1 and "
                     "(n-1)' must use a comparable limit definition. 'use PowerFactory limits' keeps the equipment "
                     "ratings modelled in PowerFactory; a global assessment limit only changes the assessment, never a "
                     "rating, a model parameter or the load flow.",
    'n1_limit_global': "Assessment limit for n-1 and (n-1)' when 'global assessment limit' is chosen. It is an "
                       "assessment limit only: ratings and thermal data in PowerFactory stay unchanged.",
    'voltage_min_pu': "Lower permitted voltage in p.u. of the nominal voltage, the same for every voltage level. "
                      "Voltages below it are assessed as a limit violation. GridLens proposal, to be confirmed.",
    'voltage_max_pu': "Upper permitted voltage in p.u. of the nominal voltage, the same for every voltage level. "
                      "Voltages above it are assessed as a limit violation. GridLens proposal, to be confirmed.",
    'energized_min_pu': "Below this voltage a node counts as de-energised at that time step: it is no measured value "
                        "and the node is reported as DE-ENERGISED, not as a voltage violation.",
    'loading_appendix_delta': "The appendix lists every line and transformer from the warning threshold on, and "
                              "below it every element whose loading changes by at least this much against REF.",
    'voltage_appendix_delta': "The appendix lists every node with a violation, and every node whose voltage changes "
                              "by at least this much against REF.",
    'top_n': "Number of rows of the Top-N lists (most loaded lines, strongly loaded lines by case).",
    'max_plot_points': "Time plots draw every time step up to this number; longer series are drawn on an even grid "
                       "that is the same for REF and every case. The assessment always uses every time step.",
    'run_reference': "On: GridLens calculates the reference REF (R0 or Rfix) and compares every case with it. Off: "
                     "no reference; violations cannot be split into new and pre-existing.",
    'qds_period': "First to last planned outage: GridLens sets the QDS period for the run from the start of "
                  "the first planned outage of the calculated cases to one step after the last (ComStatsim calcPeriod, "
                  "startTime, endTime) and restores it afterwards, so REF and every case cover the same time. As set "
                  "in ComStatsim: the period of the QDS is used unchanged; outages outside it are not calculated.",
    'max_cases': "Most planning cases one run may hold. Every case is one more QDS run over the complete period, "
                 "so the run time grows with each case.",
    'max_n1_times': "Study times per native n-1 sweep. Longer cases are split automatically. "
                    "Each requested study time keeps the configured time resolution and contingency selection.",
    'n1_step': "Only for a run without n-0 (n-1 only, no quasi-dynamic simulation): the n-1 time sweep "
               "samples the windows of the planned outages of the calculated cases every this many minutes, from "
               "local midnight of the first window on. With n-0 the n-1 study times are the QDS steps inside the "
               "windows and this setting is not used.",
    'post_fault_voltage': "Post-fault voltage limits per post-fault time phase. PowerFactory's post-fault phases are "
                          "not verified yet, so no separate limit can be set.",
    'loading_change_tolerance': "n-0 QDS: a loading change smaller than this (in %-points) counts as unchanged when a "
                                "case is compared with the reference at the same time step.",
    'voltage_change_tolerance': "n-0 QDS: a voltage change smaller than this (in p.u.) counts as unchanged when a case "
                                "is compared with the reference at the same time step.",
    'limit_tolerance': "n-1 / (n-1)' classification: a value counts as a violation only when it lies more than this "
                       "beyond the limit. 0 keeps the rule 'exactly on the limit is no violation'.",
    'numeric_tolerance': "Numerical comparison tolerance for rounding noise of the results; far below any meaningful "
                         "difference. It is added to every other tolerance of the classification.",
    'worsened_tolerance': "Classification tolerance: from which numerical increase an existing limit violation counts "
                          "as WORSENED instead of PRE_EXISTING.",
    'improved_tolerance': "Classification tolerance: from which numerical decrease an existing limit violation counts "
                          "as IMPROVED instead of PRE_EXISTING.",
    'margin_warning_loading': "Marks an OK result with MARGIN_REDUCED when its loading reaches at least this value and "
                              "its reserve to the limit shrank by more than the WORSENED tolerance.",
    'contingency_set': "Defines which additional unplanned equipment outages are analysed in PowerFactory.",
    'contingency_categories': "Equipment categories for which PowerFactory creates contingencies.",
    'monitored_scope': "Equipment and network areas whose results the contingency analysis monitors.",
    'calculation_method': "AC or DC load flow of the contingency analysis. GridLens prefers an AC load flow for the "
                          "final security assessment.",
    'islanding': "Takes into account whether an additional outage splits the network into electrically separate parts.",
    'unsupplied_load': "Takes into account supply interruptions, i.e. the load that can no longer be supplied after a "
                       "fault, as far as PowerFactory can determine it.",
    'load_shedding': "How load shedding after a contingency is treated.",
    'post_fault_phases': "The post-fault time phases defined in PowerFactory.",
    'remedial_actions': "The remedial actions defined in PowerFactory. They can change the calculated result.",
    'limits': "Defines from when GridLens assesses a calculated state as critical. Changing assessment limits does not "
              "change the physical network model.",
    'classification': "Compares n-1 and (n-1)' at the same point in time, for the same contingency and the same "
                      "monitored equipment. Rules version " + CLASSIFICATION_VERSION + ".",
    'calculation_parameters': "Category B: these parameters can change what PowerFactory calculates. " + CONTINGENCY_SETTINGS_NOTE,
    'restore_defaults': "Removes the user overrides and loads the valid default values of GridLens (and of PowerFactory, "
                        "once those are read).",
    'apply_settings': "Checks the entries and uses the settings for the next selected calculations.",
    'save_settings': "Checks the entries and saves the settings for later use. Provisional: they are written into the "
                     "case configuration file of this project (JSON), not yet into the PowerFactory project; the "
                     "project itself is not touched.",
    'monitoring_grids': "Report filter. Only lines, transformers and terminals in the selected grids are assessed: "
                        "their QDS results and the monitored elements of n-1 and (n-1)'. Every other element is "
                        "left out of the report. No grid selected: every grid. It never changes the calculation "
                        "(PowerFactory calculates the whole network) and applies in full when a kept run is "
                        "re-evaluated.",
    'contingency_grids': "n-1 filter for the calculation. GridLens defines one contingency for every line, "
                         "branch, transformer, reactor, compensation and FACTS element in the selected grids; a "
                         "contingency analysis already in the study case is not used. 'Every grid' defines one for "
                         "every such element of the whole model, independent of the report filter. In a re-evaluation it leaves "
                         "contingencies out of the evaluation; it cannot add ones that were not calculated.",
    'contingency_preview': "How many contingencies GridLens defines for the n-1 grids: one per line, branch, "
                           "transformer, reactor, compensation and FACTS element. Read only; nothing is created here.",
    'grid_buttons': "Selects every grid, or clears the selection so that every grid is assessed. Takes effect at once.",
    'source': "Origin of the value: GridLens (GridLens default), PowerFactory (read from the model or the calculation "
              "configuration) or user (changed by you). 'edited, not applied' means the entry differs from the applied "
              "value until you apply or save the settings.",
}


def setting_help(key):
    """The hover text of one setting, with the reason when it is read only."""
    setting = SETTINGS_BY_KEY[key]
    family = key
    for prefix in ('limit_tolerance', 'worsened_tolerance', 'improved_tolerance'):
        if key.startswith(prefix):
            family = prefix
    text = SETTING_HELP.get(family, setting['label'])
    details = ['Applies to: {}.'.format(setting['applies'])]
    if setting['note'] and setting['note'] not in text:
        details.append(setting['note'])
    if setting['category'] == CATEGORY_CALCULATION:
        details.insert(0, 'Category B (calculation parameter).')
    return text + '\n' + ' '.join(details)


COLUMN_HELP = {
    'case_name': "Double-click a case (or press F2) to rename it in place: Enter or a click elsewhere applies, "
                 "Escape cancels. The generated case ID stays.",
    'case_status': "ready: will be calculated.\n"
                   "not calculated: reported as NOT EVALUATED or NOT SIMULATED, e.g. no planned outage assigned, "
                   "an outage missing in the project, own dates, a broken outage rule, or outside the "
                   "simulated period. The reason is under Problems and warnings.\n"
                   "excluded: the Run flag is unticked.",
    'case_count': "Number of planned outages assigned to this case.",
    'mark': "Check box: tick to add the planned outage to the selected case, untick to remove it (also Space).\n"
            "\u2611 in case: part of the selected case.\n\u2610: free.\nfixed: fixed background outage of every case, "
            "cannot be ticked.",
    'outage_status': "in simulated period: the window lies in the ComStatsim period.\n"
                     "outside simulated period: has no effect in this run.\n"
                     "Ignored in PowerFactory: set to Ignored there; GridLens applies it only for a case that "
                     "contains it.",
    'prio': "Priority of the planned outage in PowerFactory.",
}


def _parse_time(text):
    """'YYYY-MM-DD HH:MM' in local time -> epoch seconds."""
    return time.mktime(datetime.strptime(text.strip(), '%Y-%m-%d %H:%M').timetuple())


def timeline_scale(windows, width, gap_share=0.12):
    """Axis of the case timeline: x(t) for the given windows, long empty gaps shortened.

    Busy periods keep their true proportions; a gap gets at most `gap_share`
    of the busy time, so FS1 in KW10 and FS2 in KW40 both stay readable. Returns
    (x, breaks): the mapping and the x ranges where the axis was shortened.
    """
    spans = merge_intervals([(start, end) for start, end in windows if start is not None and end is not None and end > start])
    if not spans or width <= 0:
        return None, []
    busy = sum(end - start for start, end in spans)
    cap = busy * gap_share
    pieces = []
    for index, (start, end) in enumerate(spans):
        pieces.append((start, end, float(end - start), False))
        if index + 1 < len(spans):
            gap = spans[index + 1][0] - end
            pieces.append((end, spans[index + 1][0], float(min(gap, cap)), gap > cap))
    scale = width / sum(weight for _, _, weight, _ in pieces)
    edges, breaks, position = [], [], 0.0
    for start, end, weight, shortened in pieces:
        edges.append((start, end, position, position + weight * scale))
        if shortened:
            breaks.append((position, position + weight * scale))
        position += weight * scale

    def x(moment):
        if moment <= edges[0][0]:
            return 0.0
        for start, end, left, right in edges:
            if moment <= end:
                return left + (moment - start) / float(end - start) * (right - left) if end > start else left
        return float(width)
    return x, breaks


def _sort_key(value):
    """Numbers by value, everything else alphabetically, numbers first."""
    number = finite_number(value) if not isinstance(value, str) or value.strip() else None
    if number is not None:
        return (0, number, '')
    return (1, 0, str(value).casefold())


def filter_rows(rows, filters):
    """The (key, cells) rows that match every filter.

    `filters` maps a column index to ('contains', text) - the cell contains
    the text, ignoring case - or ('equals', value) - the cell is exactly the
    value. Filtering never changes the rows themselves.
    """
    def matches(cells):
        for column, (mode, wanted) in filters.items():
            cell = str(cells[column])
            if mode == 'equals' and cell != str(wanted):
                return False
            if mode == 'contains' and str(wanted).casefold() not in cell.casefold():
                return False
        return True
    return [row for row in rows if matches(row[1])]


def sort_rows(rows, column, descending=False):
    """Rows sorted by one column; equal cells keep their order."""
    return sorted(rows, key=lambda row: _sort_key(row[1][column]), reverse=descending)


class CaseEditor:
    """Every editing step of the case manager, without a window.

    The dialog only shows this state and forwards clicks, so the editing
    rules can be tested without a window toolkit. The configuration is a private copy; it
    reaches the caller only through "Start calculation".
    """

    def __init__(self, records, config, period, qds_text='', qds_info=None, grids=None, contingencies=CONTINGENCIES_NOT_READ,
                 kept=(), elements=()):
        self.records = list(records)
        # Stamps of earlier runs whose result objects are kept in the study case (kept_stamps), newest first,
        # and the one chosen for a re-evaluation without calculation (None: calculate now).
        self.kept_stamps = list(kept or ())
        self.evaluate_stamp = None
        # Names of the active grids (None: not read) and the contingencies of the study case
        # (read_contingencies; None: there is no ComSimoutage), both read before the window opened.
        # A grid is a name or (name, active); a bare name counts as active.
        pairs = None if grids is None else [(grid, True) if isinstance(grid, str) else (grid[0], bool(grid[1])) for grid in grids]
        self.grids = None if pairs is None else [name for name, _ in pairs]
        self.inactive_grids = {name for name, active in pairs or () if not active}
        self.contingencies = contingencies
        self.by_key = {record['key']: record for record in self.records}
        # The period of the active ComStatsim; with the QDS period set from the outages none lies outside.
        self.configured_period = period
        self._qds_text = qds_text or qds_period_text(period)
        # (label, value) lines of the ComStatsim time base, shown read only.
        self.qds_info = list(qds_info or qds_time_info(None, period))
        self._checked_state = None
        self._outage_choices = None
        self.load(config)

    def load(self, config):
        """Replace the edited configuration, e.g. by the saved one."""
        self.config = json.loads(json.dumps(upgrade_case_config(config)))
        for name in ('cases', 'background', 'rules'):
            self.config.setdefault(name, [])
        self.config.setdefault('assessments', ['n-0'])
        # No time optimisation: every run covers the complete ComStatsim period,
        # so the field of earlier versions is dropped.
        self.config.pop('mode', None)
        self.config.setdefault('settings', {})

    # --- cases ---------------------------------------------------------------
    def case(self, case_id):
        return next((case for case in self.config['cases'] if case['id'] == case_id), None)

    def case_ids(self):
        return [case['id'] for case in self.config['cases']]

    def case_rows(self):
        """(id, include in calculation, name, number of planned outages) per case."""
        return [(case['id'], case.get('enabled', True), case.get('name', ''), len(case.get('outages') or ()))
                for case in self.config['cases']]

    def next_case_id(self):
        """The generated ID of the next case: the lowest free C1, C2, ...; the engineer never types one."""
        used = set(self.case_ids())
        number = 1
        while 'C{}'.format(number) in used:
            number += 1
        return 'C{}'.format(number)

    def limit_problem(self):
        """Why no further case can be created; None while fewer than the case limit exist."""
        if len(self.config['cases']) >= case_limit(self.config):
            return 'At most {} planning cases are possible. Delete or reuse a case first, or raise the limit in ' \
                   'Settings -> Report and run.'.format(case_limit(self.config))
        return None

    def case_label(self, case_id):
        """The name a person sees; the generated ID only where two cases share a name."""
        case = self.case(case_id)
        if case is None:
            return case_id or ''
        name = case.get('name') or case_id
        twins = sum(1 for other in self.config['cases'] if (other.get('name') or other['id']) == name)
        return name if twins == 1 else '{} ({})'.format(name, case_id)

    def add_case(self, name=''):
        """A new case with a generated ID; (id, None), or (None, problem) at the limit."""
        problem = self.limit_problem()
        if problem:
            return None, problem
        identifier = self.next_case_id()
        self.config['cases'].append({
            'id': identifier,
            'name': name.strip() or 'Case ' + identifier[1:],
            'description': '',
            'enabled': True,
            'outages': [],
            'overrides': {},
        })
        return identifier, None

    def rename_case(self, case_id, name):
        """Only the name changes; the ID used for result objects stays."""
        case = self.case(case_id)
        if case is not None and name.strip():
            case['name'] = name.strip()

    def set_description(self, case_id, text):
        case = self.case(case_id)
        if case is not None:
            case['description'] = text.strip()

    def set_enabled(self, case_id, enabled):
        case = self.case(case_id)
        if case is not None:
            case['enabled'] = bool(enabled)

    def copy_case(self, case_id):
        """A new independent case with the same planned outages and own dates; (id, None) or (None, problem)."""
        case = self.case(case_id)
        if case is None:
            return None, 'Select a planning case first.'
        problem = self.limit_problem()
        if problem:
            return None, problem
        identifier = self.next_case_id()
        copy = json.loads(json.dumps(case))
        copy.update(id=identifier, name=case.get('name', '') + ' (copy)')
        self.config['cases'].append(copy)
        return identifier, None

    def delete_case(self, case_id):
        """Remove only this case; other cases and PowerFactory outages stay unchanged."""
        case = self.case(case_id)
        if case is not None:
            self.config['cases'].remove(case)

    def one_case_per_outage(self):
        """One case per planned outage in the simulated period, up to the case limit; a note when outages were left out."""
        limit = case_limit(self.config)
        candidates = [record for record in self.records if self.outage_status(record) == 'in simulated period'
                      and record['key'] not in self.config['background']]
        self.config['cases'] = []
        for record in candidates[:limit]:
            identifier, _ = self.add_case(record['id'])
            self.case(identifier)['outages'] = [record['key']]
        if len(candidates) > limit:
            return 'Only the first {} of {} planned outages got a case (at most {} cases).'.format(limit, len(candidates), limit)
        return None

    # --- planned outages of a case ---------------------------------------------
    def members(self, case_id):
        case = self.case(case_id)
        return [self.by_key[key] for key in (case.get('outages') or ()) if key in self.by_key] if case else []

    def unknown_members(self, case_id):
        """Keys of the case that no longer exist in the project."""
        case = self.case(case_id)
        return [key for key in (case.get('outages') or ()) if key not in self.by_key] if case else []

    def window_text(self, case, record):
        override = (case.get('overrides') or {}).get(record['key']) if case else None
        if override:
            return _format_pf_time(override[0]) + ' *', _format_pf_time(override[1]) + ' *'
        return record.get('start_time') or '?', record.get('end_time') or '?'

    def member_rows(self, case_id):
        """(key, cells) of the case's planned outages: name, equipment, start, end, priority."""
        case = self.case(case_id)
        rows = []
        for record in self.members(case_id):
            start, end = self.window_text(case, record)
            rows.append((record['key'], (record['id'], clip_text(record.get('equipment_name') or '-', 60), start, end,
                                         int(record.get('priority') or 0))))
        return rows

    def add_outage(self, case_id, key):
        """Assign a planned outage to a case; a problem as text, else None."""
        case = self.case(case_id)
        if case is None:
            return 'Select a planning case first.'
        if key not in self.by_key:
            return 'This planned outage no longer exists in the project.'
        name = self.by_key[key]['id']
        if key in (case.get('outages') or ()):
            return '{} is already part of {}.'.format(name, self.case_label(case_id))
        if key in self.config['background']:
            return '{} is a fixed background outage and already active in every case.'.format(name)
        case.setdefault('outages', []).append(key)
        return None

    def toggle_outage(self, case_id, key):
        """The check box in the outage list: adds the outage to the case, or removes it when it is part of it.

        A problem as text (no case, fixed outage, missing outage), else None.
        """
        case = self.case(case_id)
        if case is not None and key in (case.get('outages') or ()):
            self.remove_outage(case_id, key)
            return None
        return self.add_outage(case_id, key)

    def remove_outage(self, case_id, key):
        """Remove the assignment only; the planned outage in PowerFactory stays as it is."""
        case = self.case(case_id)
        if case is not None and key in (case.get('outages') or ()):
            case['outages'].remove(key)
            (case.get('overrides') or {}).pop(key, None)

    def set_own_dates(self, case_id, key, start_text, end_text):
        """Record own dates ('YYYY-MM-DD HH:MM'); an empty start removes them. A problem as text, else None."""
        case = self.case(case_id)
        if case is None or key not in (case.get('outages') or ()):
            return 'Select a planned outage that belongs to the selected case.'
        overrides = case.setdefault('overrides', {})
        if not start_text.strip():
            overrides.pop(key, None)
            return None
        try:
            window = [_parse_time(start_text), _parse_time(end_text or '')]
        except (ValueError, OverflowError):
            return 'Use the format YYYY-MM-DD HH:MM.'
        if window[1] <= window[0]:
            return 'The end must lie after the start.'
        overrides[key] = window
        return None

    # --- fixed background outages ------------------------------------------------
    def fixed(self):
        return [self.by_key[key] for key in self.config['background'] if key in self.by_key]

    def cases_with(self, key):
        return [case['id'] for case in self.config['cases'] if key in (case.get('outages') or ())]

    def set_fixed(self, key, fixed):
        """Mark or unmark a fixed background outage; a problem as text, else None."""
        if key not in self.by_key:
            return 'This planned outage no longer exists in the project.'
        background = self.config['background']
        if not fixed:
            if key in background:
                background.remove(key)
            return None
        if key in background:
            return None
        cases = self.cases_with(key)
        if cases:
            return ('{} is assigned to {}. A fixed outage is active in every case; remove it from {} first.'.format(
                self.by_key[key]['id'], ', '.join(self.case_label(item) for item in cases), 'that case' if len(cases) == 1 else 'those cases'))
        background.append(key)
        return None

    def counts_text(self, case_id):
        count, fixed = len(self.members(case_id)), len(self.fixed())
        return '{} · {}'.format(_counted(count, 'case outage', 'case outages'),
                                _counted(fixed, 'fixed background outage', 'fixed background outages'))

    # --- available planned outages -----------------------------------------------
    def outage_status(self, record):
        begin, finish = self.period
        start, end = record['window']
        if record.get('originally_ignored'):
            return 'Ignored in PowerFactory'
        if begin is not None and start is not None and end is not None and (end <= begin or start >= finish):
            return 'outside simulated period'
        return 'in simulated period'

    def available_rows(self, case_id, search='', show=OUTAGE_FILTERS[0]):
        """(key, cells) of every planned outage matching the search: mark, name, equipment, start, end, status."""
        case = self.case(case_id)
        members = set(case.get('outages') or ()) if case else set()
        background = set(self.config['background'])
        needle = search.strip().casefold()
        rows = []
        for record in self.records:
            text = '{} {}'.format(record['id'], record.get('equipment_name') or '').casefold()
            if needle and needle not in text:
                continue
            status = self.outage_status(record)
            if show == OUTAGE_FILTERS[1] and record['key'] in members:
                continue
            if show == OUTAGE_FILTERS[2] and status != 'in simulated period':
                continue
            if show == OUTAGE_FILTERS[3] and status != 'Ignored in PowerFactory':
                continue
            mark = MARK_IN_CASE if record['key'] in members else MARK_FIXED if record['key'] in background else MARK_FREE
            rows.append((record['key'], (mark, record['id'], clip_text(record.get('equipment_name') or '-', 60),
                                         record.get('start_time') or '?', record.get('end_time') or '?', status)))
        return rows

    def details(self, key):
        """(label, value) lines about one planned outage, as read from PowerFactory."""
        record = self.by_key[key]
        return [('Planned outage', record['id']), ('PowerFactory object', key), ('Class', record.get('source_class') or '-'),
                ('Equipment', record.get('equipment_name') or '-'), ('Equipment types', record.get('equipment_type') or '-'),
                ('Switching actions', record.get('switching_actions') or '-'), ('Start', record.get('start_time') or '?'),
                ('End', record.get('end_time') or '?'), ('Priority', str(int(record.get('priority') or 0))),
                ('Status', self.outage_status(record)), ('Fixed background outage', 'yes' if key in self.config['background'] else 'no'),
                ('Used in cases', ', '.join(self.case_label(item) for item in self.cases_with(key)) or 'none')]

    # --- rules between planned outages -------------------------------------------
    def outage_choices(self):
        """(label, key) of every planned outage, sorted; the PowerFactory path is added where names repeat.

        The records do not change while the window is open, so the list is built once.
        """
        if self._outage_choices is not None:
            return self._outage_choices
        counts = {}
        for record in self.records:
            counts[record['id']] = counts.get(record['id'], 0) + 1
        choices = [(record['id'] if counts[record['id']] == 1 else '{} ({})'.format(record['id'], record['key']), record['key'])
                   for record in self.records]
        self._outage_choices = sorted(choices, key=lambda item: item[0].casefold())
        return self._outage_choices

    def rule_rows(self):
        if not self.config['rules']:
            return []
        labels = dict(RULE_LABELS)
        names = {key: label for label, key in self.outage_choices()}
        name = lambda key: names.get(key, key)
        return [(index, (name(rule['first']), labels.get(rule['kind'], rule['kind']), name(rule['second'])))
                for index, rule in enumerate(self.config['rules'])]

    def add_rule(self, kind, first, second):
        """A rule between two planned outages; a problem as text, else None."""
        if kind not in RULE_KINDS:
            return 'Choose a rule.'
        if first not in self.by_key or second not in self.by_key:
            return 'Choose two planned outages.'
        if first == second:
            return 'A rule needs two different planned outages.'
        rule = {'kind': kind, 'first': first, 'second': second}
        if rule in self.config['rules']:
            return 'This rule exists already.'
        self.config['rules'].append(rule)
        return None

    def remove_rule(self, index):
        if 0 <= index < len(self.config['rules']):
            del self.config['rules'][index]

    # --- settings ----------------------------------------------------------------
    def settings_overrides(self):
        return dict(self.config.get('settings') or {})

    @property
    def period(self):
        return (None, None) if follows_outages(self.settings_overrides()) else self.configured_period

    @property
    def qds_text(self):
        return self.period_line()

    def period_line(self, ready=()):
        """The QDS period of the run as text; with `ready` cases and the period set from the outages, their span."""
        if not follows_outages(self.settings_overrides()):
            return self._qds_text + ' (as set in the active ComStatsim)'
        windows = [window for plan in ready for window in plan['windows'].values()]
        if windows and not any(None in window for window in windows):
            span = '{} - {}'.format(_format_pf_time(min(window[0] for window in windows)),
                                    _format_pf_time(max(window[1] for window in windows)))
            return 'planned outages {}, plus one QDS step after (ComStatsim: {})'.format(span, self._qds_text)
        return 'from the first to the last planned outage of the calculated cases, plus one QDS step after ' \
               '(ComStatsim: {})'.format(self._qds_text)

    def settings_rows(self):
        """(key, label, unit, value text, source, category, editable) of every setting, in SETTINGS order."""
        overrides = self.settings_overrides()
        values = default_settings()
        values.update({key: value for key, value in overrides.items() if key in values})
        return [(setting['key'], setting['label'], setting['unit'],
                 setting_text(setting['key'], values.get(setting['key'], setting['default'])),
                 setting_source(setting['key'], overrides), setting['category'], setting['editable'])
                for setting in SETTINGS]

    def set_settings(self, values):
        """Take the edited values of the Settings tab; [(key, problem)] and nothing changes when one is invalid."""
        parsed, problems = {}, []
        try:
            current = effective_settings(self.settings_overrides())
        except OutageAssessmentError:
            current = default_settings()
        for key, value in values.items():
            number, problem = parse_setting(key, value)
            if problem:
                problems.append((key, problem))
            else:
                parsed[key] = number
        if problems:
            return problems
        overrides = clean_overrides(dict(current, **parsed))
        problems = validate_settings(overrides)
        if not problems:
            self.config['settings'] = overrides
        return problems

    def restore_default_settings(self):
        """Remove every user override; the GridLens defaults apply again."""
        self.config['settings'] = {}

    # --- network scope ---------------------------------------------------------------
    def selected_grids(self, key):
        """The grid selection of 'monitoring_grids' or 'contingency_grids'; None: as the assessed equipment."""
        value = self.settings_overrides().get(key, SETTINGS_BY_KEY[key]['default'])
        return None if value is None else tuple(value)

    def grid_choices(self):
        """The grids to choose from: every grid of the model, plus selected ones the project no longer has."""
        chosen = set(self.selected_grids('monitoring_grids')) | set(self.selected_grids('contingency_grids') or ())
        return sorted(set(self.grids or ()) | chosen, key=str.casefold)

    def set_grids(self, key, names):
        """Select grids at once (no Apply needed); None for the contingencies means 'as assessed'. A problem or None."""
        value, problem = parse_grids(key, None if names is None else list(names))
        if problem:
            return problem
        try:
            current = effective_settings(self.settings_overrides())
        except OutageAssessmentError:
            current = default_settings()
        current[key] = value
        self.config['settings'] = clean_overrides(current)
        return None

    def grid_problems(self):
        """(where, warning) for selected grids that are missing or inactive in the project."""
        if self.grids is None:
            return []
        known = set(self.grids)
        rows = []
        for key, what in (('monitoring_grids', 'assessed equipment'), ('contingency_grids', 'contingencies')):
            for name in self.selected_grids(key) or ():
                if name not in known:
                    rows.append(('network scope', 'Warning: grid {!r} of the {} no longer exists in the project; '
                                                  'it selects nothing'.format(name, what)))
                elif name in self.inactive_grids:
                    rows.append(('network scope', 'Warning: grid {!r} of the {} is not active in this study case; '
                                                  'its equipment is not calculated'.format(name, what)))
        return rows

    def contingency_preview(self):
        if self.contingencies == CONTINGENCIES_NOT_READ:
            return 'contingencies not read in this window'
        text = contingency_scope_text(self.contingencies, self.selected_grids('contingency_grids'),
                                      self.selected_grids('monitoring_grids'))
        return text

    def filter_note(self):
        """What the filters do for the chosen results: a calculation, or a re-evaluation of a kept run."""
        if not self.evaluate_stamp:
            return ('Calculate now: the report filter acts on the evaluation only; the n-1 filters decide which '
                    'contingencies PowerFactory calculates.')
        return ('Re-evaluate the kept run of {}: the report filter applies in full. The n-1 filters leave '
                'contingencies out of the evaluation; contingencies that were not calculated then cannot be added '
                'without calculating again.'.format(stamp_text(self.evaluate_stamp)))

    def monitoring_text(self):
        grids = self.selected_grids('monitoring_grids')
        if grids:
            return ', '.join(grids)
        return 'every grid' + (' named *{}*'.format(GRID_NAME_FILTER) if GRID_NAME_FILTER else '')

    # --- assessment and preview ------------------------------------------------
    def set_log_level(self, level):
        """How much the output window shows during the run; saved with the cases. A problem as text, else None."""
        if level not in LOG_LEVELS:
            return 'Choose one of the log levels: {}.'.format(', '.join(LOG_LEVEL_LABELS[item] for item in LOG_LEVELS))
        self.config['log_level'] = level
        return None

    def log_level(self):
        return normalized_log_level(self.config.get('log_level'))

    def set_assessments(self, n0, n1=False, n1_prime=False):
        """The requested assessments; a problem as text, else None."""
        if not n0 and not n1 and not n1_prime:
            return 'Select at least one assessment.'
        if not n0 and not n1:
            return 'Select n-0 (quasi-dynamic simulation), n-1 or both.'
        if n1_prime and not n1:
            return "(n-1)' is compared with n-1, so it needs n-1."
        self.config['assessments'] = (['n-0'] if n0 else []) + ([N1_REFERENCE] if n1 else []) + (
            [N1_PRIME] if n1_prime else [])
        return None

    def request(self):
        request = resolve_request(self.config, self.records, self.period, 'gui')
        request['evaluate_stamp'] = self.evaluate_stamp
        return request

    def result_choices(self):
        """(label, stamp) of the Results choice: calculate now, or re-evaluate a kept run."""
        return [(RESULTS_CALCULATE, None)] + [('Re-evaluate the kept run of ' + stamp_text(stamp), stamp)
                                              for stamp in self.kept_stamps]

    def set_evaluate_stamp(self, stamp):
        """Choose a kept run to re-evaluate (None: calculate now); a problem as text, else None."""
        if stamp is not None and stamp not in self.kept_stamps:
            return 'No kept run {} in this study case.'.format(stamp)
        self.evaluate_stamp = stamp
        return None

    def checked(self):
        """(problems, request or None) of the configuration as it is now; resolved once per change.

        Every refresh reads statuses, problems and the preview; they share one
        resolution instead of resolving the whole configuration each.
        """
        snapshot = json.dumps(self.config, sort_keys=True)
        if self._checked_state is None or self._checked_state[0] != snapshot:
            problems = validate_case_config(self.config)
            self._checked_state = (snapshot, problems, None if problems else self.request())
        return self._checked_state[1], self._checked_state[2]

    def case_statuses(self):
        """Case id -> 'ready', 'not calculated' or 'excluded', as the calculation would see it."""
        problems, request = self.checked()
        if problems:
            return {case['id']: 'excluded' if case.get('enabled', True) is False else 'not calculated'
                    for case in self.config['cases']}
        statuses = {plan['id']: 'ready' if plan['status'] == PLAN_READY else 'not calculated' for plan in request['cases']}
        statuses.update({identifier: 'excluded' for identifier in request['disabled']})
        return statuses

    def problem_rows(self):
        """(where, problem) for everything that stops or limits the calculation."""
        problems, request = self.checked()
        if problems:
            return [('configuration', problem) for problem in problems]
        rows = [(self.case_label(plan['id']), plan['reason']) for plan in request['cases'] if plan['status'] != PLAN_READY]
        rows += [(self.case_label(plan['id']), 'Warning: ' + warning) for plan in request['cases'] for warning in plan['warnings']]
        rows += [('configuration' if warning == self.config.get('migration_note') else 'fixed outages', warning)
                 for warning in request['warnings']]
        rows += self.grid_problems()
        return rows

    def fixed_rows(self):
        """(key, cells) of the fixed background outages: name, equipment, start, end, status."""
        return [(record['key'], (record['id'], clip_text(record.get('equipment_name') or '-', 60), record.get('start_time') or '?',
                                 record.get('end_time') or '?', self.outage_status(record))) for record in self.fixed()]

    def timeline(self, case_id):
        """(name, start, end, kind) of the case's and the fixed outages with readable windows, and the overlaps."""
        case = self.case(case_id)
        items = []
        for record in self.members(case_id):
            start, end = _occurrence_window(record, case)
            if start is not None and end is not None and end > start:
                items.append((record['id'], start, end, 'case'))
        for record in self.fixed():
            start, end = record['window']
            if start is not None and end is not None and end > start:
                items.append((record['id'], start, end, 'fixed'))
        windows = {index: (start, end) for index, (_, start, end, _) in enumerate(items)}
        overlaps = [(start, end) for start, end, active in network_states(windows) if len(active) > 1]
        return items, overlaps

    def calculation_preview(self):
        """Read-only plan of ready cases and their effective settings; never calculates."""
        problems, request = self.checked()
        if problems:
            return 'Fix the configuration problems below before starting.'
        def window_text(window):
            return ' to '.join(_format_pf_time(value) if value is not None else '?' for value in window)
        background = request['background']
        fixed = ', '.join(record['name'] for record in background) or 'none'
        lines = ['Results: ' + (RESULTS_CALCULATE if not self.evaluate_stamp else
                                'Re-evaluate the kept run of {} (no calculation)'.format(stamp_text(self.evaluate_stamp))),
                 'Assessment: ' + assessments_text(self.config.get('assessments')),
                 'Log: ' + LOG_LEVEL_LABELS[self.log_level()],
                 'QDS period: ' + self.qds_text,
                 'Reference: ' + (('Rfix' if background else 'R0') if setting_value('run_reference', self.settings_overrides())
                                  else 'off'),
                 'Shared background: ' + fixed,
                 'Report filter: ' + self.monitoring_text(),
                 'Contingencies: ' + self.contingency_preview(),
                 'Filters: ' + self.filter_note(),
                 'Settings: ' + overrides_text(self.settings_overrides())]
        for record in background:
            lines.append('  {}: {}'.format(record['name'], window_text(record['window'])))
        for _, (first, rule, second) in self.rule_rows():
            lines.append('Rule: {} / {} / {}'.format(first, rule, second))
        calculated = {}
        ready = [plan for plan in request['cases'] if plan['status'] == PLAN_READY]
        for plan in ready:
            source = calculated.setdefault(plan['fingerprint'], plan['id'])
            reused = source != plan['id']
            lines += ['', '{} ({})'.format(plan['name'], plan['id']),
                      '  n-0; complete QDS period; ' + ('reuse result from ' + source if reused else 'separate QDS run'),
                      '  Shared background: ' + fixed]
            if plan['description']:
                lines.append('  Description: ' + plan['description'])
            for record in plan['members']:
                lines.append('  {}: {}'.format(record['name'], window_text(plan['windows'][record['key']])))
        if not ready:
            lines += ['', 'No planning case is ready to calculate.']
        for plan in request['cases']:
            if plan['status'] != PLAN_READY:
                lines += ['', 'Not calculated: {} — {}'.format(plan['name'], plan['reason'])]
        if request['disabled']:
            lines += ['', 'Excluded (Run flag off): ' + ', '.join(self.case_label(item) for item in request['disabled'])]
        return '\n'.join(lines)

    def summary(self):
        """Short (label, value) lines of what "Start calculation" would calculate, and the problems found."""
        problems, request = self.checked()
        if problems:
            return [('QDS period', self.qds_text)], problems
        plans = request['cases']
        ready = [plan for plan in plans if plan['status'] == PLAN_READY]
        problems = ['{}: {}'.format(self.case_label(plan['id']), plan['reason']) for plan in plans if plan['status'] != PLAN_READY]
        problems += request['warnings']
        reused = len(ready) - len({plan['fingerprint'] for plan in ready})
        outages = {record['key'] for plan in plans for record in plan['members']}
        background = request['background']
        lines = [
            ('Cases selected', '{} of {}{}'.format(len(plans), len(self.config['cases']),
                                                   ': ' + ', '.join(self.case_label(plan['id']) for plan in plans) if plans else '')),
            ('Valid cases', str(len(ready))),
            ('Planned outages in cases', str(len(outages))),
            ('Fixed background outages', ', '.join(record['id'] for record in background) or 'none'),
            ('Reference', 'Rfix - with the fixed background outages' if background else 'R0 - no planned outage'),
            ('QDS period', self.period_line(ready)),
            ('Assessment', assessments_text(self.config.get('assessments'))),
            ('Assessed equipment', self.monitoring_text()),
            ('Settings', overrides_text(self.settings_overrides())),
            ('Calculation runs', '{} reference + {} case run(s){}'.format(
                1 if setting_value('run_reference', self.settings_overrides()) else 0, len(ready) - reused,
                ', {} identical case(s) reused'.format(reused) if reused else '')),
        ]
        return lines, problems
