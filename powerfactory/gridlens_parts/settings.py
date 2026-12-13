# ---------------------------------------------------------------------------
# Settings: limits, restrictions and classification parameters
#
# Category A changes result evaluation only. Category B affects calculation
# scope or describes PowerFactory calculation settings. Settings marked
# editable=False are read only. Overrides are stored in the case configuration
# under 'settings'; native storage in the PowerFactory project is not verified.
# ---------------------------------------------------------------------------
SETTINGS_VERSION = '1.0'
# Origin of a setting: the tool's default, PowerFactory (read only) or the engineer.
SOURCE_OUTAGE_ASSESSMENT, SOURCE_POWERFACTORY, SOURCE_USER = 'default', 'PowerFactory', 'user'
CATEGORY_EVALUATION, CATEGORY_CALCULATION = 'A', 'B'
N1_LIMITS_POWERFACTORY, N1_LIMITS_GLOBAL = 'powerfactory', 'global'
N1_LIMIT_CHOICES = ((N1_LIMITS_POWERFACTORY, 'use PowerFactory limits'), (N1_LIMITS_GLOBAL, 'global assessment limit'))
ON_OFF_CHOICES = ((True, 'on'), (False, 'off'))
# The QDS period of a run (setting 'qds_period'). Planned outages: GridLens sets it for the run from the first
# planned outage of the calculated cases to one QDS step after the last, so REF and every case cover
# the same time; restored afterwards. As set: the period of the ComStatsim is used unchanged.
QDS_SPAN_OUTAGES, QDS_SPAN_CONFIGURED = 'outages', 'configured'
QDS_SPAN_CHOICES = ((QDS_SPAN_OUTAGES, 'first to last planned outage of the cases'),
                    (QDS_SPAN_CONFIGURED, 'as set in ComStatsim'))
# Upper bounds of the count settings: beyond them a run takes hours or the report gets unreadable.
COUNT_LIMITS = {'top_n': 50, 'max_plot_points': 2000, 'max_n1_times': 20000, 'max_cases': 20, 'n1_step': 1440}
# The most planning cases a run can have: the templates hold a band pair for every block up to this number.
MAX_PLANNING_CASES = COUNT_LIMITS['max_cases']
NOT_VERIFIED = 'not verified yet'
CONTINGENCY_SETTINGS_NOTE = (
    'Read only: set in the contingency analysis (ComSimoutage) of the study case; GridLens reads it '
    'and does not change it.')
# A floating-point result that lies this close to a limit is treated as on the limit: PowerFactory writes
# results in single or double precision, and 1e-9 is far below any meaningful %-point or p.u. difference.
NUMERIC_TOLERANCE = 1e-9


def _setting(key, section, label, unit, default, kind, category=CATEGORY_EVALUATION, editable=True, applies='n-0',
             source=SOURCE_OUTAGE_ASSESSMENT, note='', choices=None):
    return {'key': key, 'section': section, 'label': label, 'unit': unit, 'default': default, 'kind': kind,
            'category': category, 'editable': editable, 'applies': applies, 'source': source, 'note': note,
            'choices': choices or (N1_LIMIT_CHOICES if kind == 'choice' else None)}


def _contingency_setting(key, label):
    return _setting(key, 'Contingency analysis', label, '', None, 'text', CATEGORY_CALCULATION, False, "n-1, (n-1)'",
                    SOURCE_POWERFACTORY, CONTINGENCY_SETTINGS_NOTE)


SETTINGS = (
    _setting('monitoring_grids', 'Network scope', 'Report filter: assessed equipment, grids', '', (), 'grids',
             applies="n-0, n-1, (n-1)'",
             note='evaluation only, also in a re-evaluation; no grid selected: every grid (or GRID_NAME_FILTER)'),
    _setting('contingency_grids', 'Network scope', 'n-1 filter: grids of the outaged equipment', '', None, 'grids',
             CATEGORY_CALCULATION, applies="n-1, (n-1)'", source=SOURCE_OUTAGE_ASSESSMENT,
             note='calculation: one contingency per branch element in these grids; none: every grid'),
    _setting('line_warning', 'Thermal limits', 'Warning threshold, lines', '%', LOADING_WARNING, 'limit'),
    _setting('transformer_warning', 'Thermal limits', 'Warning threshold, transformers', '%', LOADING_WARNING, 'limit'),
    _setting('line_limit', 'Thermal limits', 'Maximum loading for n-0, lines', '%', LOADING_MAX, 'limit'),
    _setting('transformer_limit', 'Thermal limits', 'Maximum loading for n-0, transformers', '%', LOADING_MAX, 'limit'),
    _setting('n1_limit_mode', 'Thermal limits', "Limits for n-1 and (n-1)'", '', N1_LIMITS_POWERFACTORY, 'choice',
             applies="n-1, (n-1)'"),
    _setting('n1_limit_global', 'Thermal limits', "Global assessment limit for n-1 and (n-1)'", '%', LOADING_MAX, 'limit',
             applies="n-1, (n-1)'", note='only used with a global assessment limit'),
    _setting('voltage_min_pu', 'Voltage limits', 'Minimum voltage, every voltage level', 'p.u.', VOLTAGE_MIN, 'pu',
             note='GridLens proposal, to be confirmed by the engineer'),
    _setting('voltage_max_pu', 'Voltage limits', 'Maximum voltage, every voltage level', 'p.u.', VOLTAGE_MAX, 'pu',
             note='GridLens proposal, to be confirmed by the engineer'),
    _setting('energized_min_pu', 'Voltage limits', 'De-energised below', 'p.u.', ENERGIZED_MIN_PU, 'pu',
             note='a node below this voltage counts as de-energised at that time step, not as a value'),
    _setting('post_fault_voltage', 'Voltage limits', 'Post-fault voltage limits', '', None, 'text', editable=False,
             applies="n-1, (n-1)'", source=SOURCE_POWERFACTORY, note=CONTINGENCY_SETTINGS_NOTE),
    _setting('loading_change_tolerance', 'Classification', 'n-0 change tolerance, loading', '%-points',
             LOADING_DELTA_TOLERANCE, 'tolerance'),
    _setting('voltage_change_tolerance', 'Classification', 'n-0 change tolerance, voltage', 'p.u.',
             VOLTAGE_DELTA_TOLERANCE, 'tolerance'),
    _setting('limit_tolerance_loading', 'Classification', 'Limit tolerance, loading', '%-points', 0.0, 'tolerance',
             applies="n-1, (n-1)'"),
    _setting('limit_tolerance_voltage', 'Classification', 'Limit tolerance, voltage', 'p.u.', 0.0, 'tolerance',
             applies="n-1, (n-1)'"),
    _setting('numeric_tolerance', 'Classification', 'Numerical comparison tolerance', 'unit of the value',
             NUMERIC_TOLERANCE, 'tolerance', applies="n-1, (n-1)'"),
    _setting('worsened_tolerance_loading', 'Classification', 'WORSENED versus PRE_EXISTING, loading', '%-points',
             LOADING_DELTA_TOLERANCE, 'tolerance', applies="n-1, (n-1)'"),
    _setting('worsened_tolerance_voltage', 'Classification', 'WORSENED versus PRE_EXISTING, voltage', 'p.u.',
             VOLTAGE_DELTA_TOLERANCE, 'tolerance', applies="n-1, (n-1)'"),
    _setting('improved_tolerance_loading', 'Classification', 'IMPROVED versus PRE_EXISTING, loading', '%-points',
             LOADING_DELTA_TOLERANCE, 'tolerance', applies="n-1, (n-1)'"),
    _setting('improved_tolerance_voltage', 'Classification', 'IMPROVED versus PRE_EXISTING, voltage', 'p.u.',
             VOLTAGE_DELTA_TOLERANCE, 'tolerance', applies="n-1, (n-1)'"),
    _setting('margin_warning_loading', 'Classification', 'Reduced margin warning from, loading', '%', LOADING_WARNING,
             'limit', applies="n-1, (n-1)'"),
    _setting('loading_appendix_delta', 'Report', 'Appendix: also list a loading change from', '%-points',
             LOADING_APPENDIX_DELTA, 'tolerance', note='lines and transformers below the warning threshold'),
    _setting('voltage_appendix_delta', 'Report', 'Appendix: also list a voltage change from', 'p.u.',
             VOLTAGE_APPENDIX_DELTA, 'tolerance', note='nodes without a violation'),
    _setting('top_n', 'Report', 'Rows of the Top-N lists', 'rows', TOP_N, 'count'),
    _setting('max_plot_points', 'Report', 'Points per time plot, at most', 'points', MAX_PLOT_POINTS, 'count',
             note='longer series are drawn on an even grid that is the same for every case'),
    _setting('run_reference', 'Run', 'Reference case (REF)', '', RUN_REFERENCE_CASE, 'choice', choices=ON_OFF_CHOICES,
             note='off: no comparison with a reference, every violation counts as found in the case'),
    _setting('qds_period', 'Run', 'QDS period', '', QDS_SPAN_OUTAGES, 'choice', applies="n-0, n-1, (n-1)'",
             choices=QDS_SPAN_CHOICES,
             note='planned outages: from the first to one QDS step after the last planned outage of the '
                  'calculated cases, written to ComStatsim for the run and restored'),
    _setting('max_cases', 'Run', 'Planning cases, at most', 'cases', MAX_CASES, 'count',
             note='every case is one more QDS run over the complete period'),
    _setting('max_n1_times', 'Run', 'n-1 study times per batch', 'study times', MAX_N1_TIMES, 'count',
             applies="n-1, (n-1)'", note='long cases are calculated in consecutive batches'),
    _setting('n1_step', 'Run', 'n-1 time step without n-0', 'min', N1_STEP_MINUTES, 'count',
             CATEGORY_CALCULATION, applies="n-1, (n-1)'",
             note='only when n-0 is not ticked: the n-1 time sweep samples the outage windows with this step; '
                  'with n-0 it uses the QDS steps'),
    _contingency_setting('contingency_set', 'Contingency set'),
    _contingency_setting('contingency_categories', 'Equipment categories with contingencies'),
    _contingency_setting('monitored_scope', 'Monitored equipment and network areas'),
    _contingency_setting('calculation_method', 'Load flow method (AC / DC)'),
    _contingency_setting('islanding', 'Islanding'),
    _contingency_setting('unsupplied_load', 'Unsupplied load'),
    _contingency_setting('load_shedding', 'Load shedding'),
    _contingency_setting('post_fault_phases', 'Post-fault time phases'),
    _contingency_setting('remedial_actions', 'Remedial actions'),
)
SETTINGS_BY_KEY = {setting['key']: setting for setting in SETTINGS}
SETTING_SECTIONS = ('Network scope', 'Thermal limits', 'Voltage limits', 'Classification', 'Report', 'Run',
                    'Contingency analysis')
SAME_AS_ASSESSMENT = 'every grid (no n-1 grid filter)'
# (lower, upper) pairs that must keep lower < upper; (warning, limit) pairs that must keep warning <= limit.
_ORDERED_PAIRS = (('energized_min_pu', 'voltage_min_pu'), ('voltage_min_pu', 'voltage_max_pu'))
_WARNING_PAIRS = (('line_warning', 'line_limit'), ('transformer_warning', 'transformer_limit'))


def default_settings():
    """The editable values as GridLens ships them."""
    return {setting['key']: setting['default'] for setting in SETTINGS if setting['editable']}


def parse_setting(key, text):
    """(value, None) for a valid entry of one field, or (None, message)."""
    setting = SETTINGS_BY_KEY.get(key)
    if setting is None:
        return None, 'unknown setting {!r}'.format(key)
    if not setting['editable']:
        return None, '{} is read only: {}'.format(setting['label'], setting['note'] or NOT_VERIFIED)
    if setting['kind'] == 'grids':
        return parse_grids(key, text)
    if setting['kind'] == 'elements':
        return parse_elements(key, text)
    if setting['kind'] == 'choice':
        return (text, None) if any(text == value and type(text) is type(value) for value, _ in setting['choices']) else (
            None, '{}: choose one of {}'.format(setting['label'], ', '.join(label for _, label in setting['choices'])))
    value = text if isinstance(text, (int, float)) and not isinstance(text, bool) else None
    if isinstance(text, str) and re.match(r'^\s*[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?\s*$', text):
        value = float(text.strip().replace(',', '.'))
    if value is None or not math.isfinite(float(value)):
        return None, '{}: enter a finite number in {}'.format(setting['label'], setting['unit'] or 'its unit')
    value = float(value)
    if setting['kind'] in ('limit', 'kv', 'pu') and value <= 0:
        return None, '{} must be greater than 0 {}'.format(setting['label'], setting['unit']).rstrip()
    if setting['kind'] == 'tolerance' and value < 0:
        return None, '{} must not be negative'.format(setting['label'])
    if setting['kind'] == 'count':
        if value != int(value) or not 1 <= value <= COUNT_LIMITS[key]:
            return None, '{}: enter a whole number from 1 to {}'.format(setting['label'], COUNT_LIMITS[key])
        return int(value), None
    return value, None


def parse_elements(key, value):
    """An element selection: a list of distinct element keys (full PowerFactory names)."""
    if not isinstance(value, (list, tuple)) or not all(isinstance(name, str) and name.strip() for name in value):
        return None, '{}: a list of elements is needed'.format(SETTINGS_BY_KEY[key]['label'])
    names = tuple(name.strip() for name in value)
    if len(set(names)) != len(names):
        return None, '{}: an element is selected twice'.format(SETTINGS_BY_KEY[key]['label'])
    return tuple(sorted(names, key=str.casefold)), None


def parse_grids(key, value):
    """A grid selection: a list of distinct grid names; None for the contingencies means every grid (no filter)."""
    if value is None and key == 'contingency_grids':
        return None, None
    if not isinstance(value, (list, tuple)) or not all(isinstance(name, str) and name.strip() for name in value):
        return None, '{}: a list of grid names is needed'.format(SETTINGS_BY_KEY[key]['label'])
    names = tuple(name.strip() for name in value)
    if len(set(names)) != len(names):
        return None, '{}: a grid is selected twice'.format(SETTINGS_BY_KEY[key]['label'])
    return tuple(sorted(names, key=str.casefold)), None


# Settings of earlier versions that no longer exist; a saved value is ignored, not an error. The n-1 element
# filter went on 16 Nov 2026: n-1 has only the grid filter and defines a contingency for every element there.
RETIRED_SETTINGS = ('contingency_elements',)


def validate_settings(overrides):
    """(key, message) for every problem of a set of overrides; [] when they can be used."""
    if not isinstance(overrides, dict):
        return [('settings', 'settings must be an object of overrides')]
    problems = []
    values = default_settings()
    for key, value in overrides.items():
        if key in RETIRED_SETTINGS:
            continue
        parsed, problem = parse_setting(key, value)
        if problem:
            problems.append((key, problem))
        else:
            values[key] = parsed
    if problems:
        return problems
    for lower, upper in _ORDERED_PAIRS:
        if values[lower] >= values[upper]:
            problems.append((lower, '{} ({} {}) must be below {} ({} {})'.format(
                SETTINGS_BY_KEY[lower]['label'], format_limit(values[lower]), SETTINGS_BY_KEY[lower]['unit'],
                SETTINGS_BY_KEY[upper]['label'], format_limit(values[upper]), SETTINGS_BY_KEY[upper]['unit'])))
    for warning, limit in _WARNING_PAIRS:
        if values[warning] > values[limit]:
            problems.append((warning, '{} ({} %) must not exceed {} ({} %)'.format(
                SETTINGS_BY_KEY[warning]['label'], format_limit(values[warning]), SETTINGS_BY_KEY[limit]['label'],
                format_limit(values[limit]))))
    return problems


def effective_settings(overrides=None):
    """Every editable value with the overrides applied; raises OutageAssessmentError for invalid overrides."""
    overrides = overrides or {}
    problems = validate_settings(overrides)
    if problems:
        raise OutageAssessmentError('The settings cannot be used: {}.'.format('; '.join(message for _, message in problems)))
    values = default_settings()
    for key, value in overrides.items():
        if key not in RETIRED_SETTINGS:
            values[key] = parse_setting(key, value)[0]
    return values


def clean_overrides(values):
    """Only the values that differ from the GridLens default; equal values are no override."""
    defaults = default_settings()
    return {key: value for key, value in values.items() if key in defaults and value != defaults[key]}


def setting_source(key, overrides=None):
    return SOURCE_USER if key in (overrides or {}) else SETTINGS_BY_KEY[key]['source']


def setting_text(key, value):
    setting = SETTINGS_BY_KEY[key]
    if setting['kind'] == 'grids':
        if value is None:
            return SAME_AS_ASSESSMENT
        return ', '.join(value) if value else 'every grid'
    if setting['kind'] == 'elements':
        return ', '.join(element_label(key) for key in value) if value else 'every element'
    if value is None:
        return NOT_VERIFIED
    if setting['kind'] == 'choice':
        return dict(setting['choices']).get(value, str(value))
    return '{} {}'.format(format_limit(value) if setting['kind'] != 'tolerance' else '{:g}'.format(value),
                          setting['unit']).strip()


def overrides_text(overrides):
    """'line limit 110 % (GridLens 100 %); ...' or 'GridLens defaults'."""
    if not overrides:
        return 'GridLens defaults, no user override'
    return '; '.join('{} = {} (GridLens default {})'.format(
        SETTINGS_BY_KEY[key]['label'], setting_text(key, value), setting_text(key, SETTINGS_BY_KEY[key]['default']))
        for key, value in sorted(overrides.items()))


def settings_snapshot(overrides=None):
    """The immutable record of the settings one run uses: values, sources, overrides and versions.

    It is built once at the start of a run, after the case manager has closed;
    later changes in the window cannot change what a published result meant.
    """
    overrides = dict(overrides or {})
    values = effective_settings(overrides)
    return {
        'settings_version': SETTINGS_VERSION,
        'classification_version': CLASSIFICATION_VERSION,
        'values': values,
        'sources': {key: setting_source(key, overrides) for key in values},
        'overrides': clean_overrides(dict((key, values[key]) for key in overrides)),
        'calculation_parameters': {setting['key']: NOT_VERIFIED if not setting['editable'] else
                                       setting_text(setting['key'], values[setting['key']])
                                       for setting in SETTINGS if setting['category'] == CATEGORY_CALCULATION},
        'storage': 'provisional: case configuration file (JSON); native PowerFactory storage not verified yet',
    }


# The settings of the running assessment; None means the GridLens defaults.
_ACTIVE_SETTINGS = None


def activate_settings(overrides=None):
    """Use these settings for the assessment that follows; returns the snapshot."""
    global _ACTIVE_SETTINGS
    snapshot = settings_snapshot(overrides)
    _ACTIVE_SETTINGS = dict(snapshot['values'])
    return snapshot


def reset_settings():
    global _ACTIVE_SETTINGS
    _ACTIVE_SETTINGS = None


def active_overrides():
    """The overrides of the active settings; {} with the GridLens defaults."""
    return clean_overrides(_ACTIVE_SETTINGS or {})


# Settings whose default is a script constant: setting_value() reads the user override, else the constant.
_SETTING_CONSTANTS = {
    'top_n': 'TOP_N',
    'max_plot_points': 'MAX_PLOT_POINTS',
    'energized_min_pu': 'ENERGIZED_MIN_PU',
    'loading_appendix_delta': 'LOADING_APPENDIX_DELTA',
    'voltage_appendix_delta': 'VOLTAGE_APPENDIX_DELTA',
    'run_reference': 'RUN_REFERENCE_CASE',
    'max_cases': 'MAX_CASES',
    'max_n1_times': 'MAX_N1_TIMES',
    'n1_step': 'N1_STEP_MINUTES',
}


def setting_value(key, overrides=None):
    """A setting of _SETTING_CONSTANTS: the override of `overrides` (default: the active settings), else the constant."""
    found = active_overrides() if overrides is None else overrides
    if key in found:
        value, problem = parse_setting(key, found[key])
        if problem is None:
            return value
    return globals()[_SETTING_CONSTANTS[key]]


def current_setting(key):
    if _ACTIVE_SETTINGS is not None and key in _ACTIVE_SETTINGS:
        return _ACTIVE_SETTINGS[key]
    return SETTINGS_BY_KEY[key]['default']


def follows_outages(overrides=None):
    """True when the run sets the QDS period from its planned outages (setting 'qds_period').

    `overrides` are the settings of a case configuration; None means the active settings.
    """
    if overrides is None:
        return current_setting('qds_period') == QDS_SPAN_OUTAGES
    value, problem = parse_setting('qds_period', overrides['qds_period']) if 'qds_period' in overrides else (None, '')
    return (value if problem is None else SETTINGS_BY_KEY['qds_period']['default']) == QDS_SPAN_OUTAGES


def loading_limit(category):
    return current_setting('transformer_limit' if category == 'transformer' else 'line_limit')


def loading_warning(category):
    return current_setting('transformer_warning' if category == 'transformer' else 'line_warning')


def default_voltage_limits():
    return current_setting('voltage_min_pu'), current_setting('voltage_max_pu')


def change_tolerance(category):
    """The n-0 change tolerance: %-points for loading, p.u. for voltage."""
    return current_setting('voltage_change_tolerance' if category == 'voltage' else 'loading_change_tolerance')


def loading_limits_text():
    line, transformer = loading_limit('line'), loading_limit('transformer')
    if line == transformer:
        return 'Violation when loading > {} %.'.format(format_limit(line))
    return 'Violation when loading > {} % (lines) or > {} % (transformers).'.format(format_limit(line), format_limit(transformer))


# ---------------------------------------------------------------------------
# Classification of n-1 against (n-1)', version CLASSIFICATION_VERSION
#
# One pure function for every scenario. It compares the n-1 reference with
# the planned-outage scenario (n-1)' for the same time step, contingency,
# monitored element, quantity, post-fault phase and limit definition. The
# n-0 QDS keeps its own statuses (step_status: PRE-EXISTING, DE-ENERGISED);
# nothing here changes them. Codes are GridLens codes, not PowerFactory values.
# ---------------------------------------------------------------------------
CLASSIFICATION_VERSION = '1.0'
CLASSIFICATION_STATUSES = (
    (0, 'OK'),
    (1, 'NEW'),
    (2, 'WORSENED'),
    (3, 'PRE_EXISTING'),
    (4, 'IMPROVED'),
    (5, 'RESOLVED'),
    (90, 'FAILED'),
    (91, 'NOT_EVALUATED'),
    (92, 'NOT_APPLICABLE'),
    (93, 'NOT_COMPARABLE'),
)
CLASSIFICATION_CODES = {status: code for code, status in CLASSIFICATION_STATUSES}
INDICATOR_MARGIN_REDUCED = 'MARGIN_REDUCED'
# What must be identical for a comparison; 'limit' is compared separately.
COMPARISON_IDENTITY = ('time', 'contingency', 'element', 'quantity', 'phase')
STATE_OK, STATE_FAILED, STATE_NOT_APPLICABLE = 'ok', 'failed', 'not_applicable'
QUANTITIES = ('loading', 'voltage')


def classification_parameters(values=None):
    """The tolerances of the classification, from the given or the active settings."""
    read = (lambda key: values[key]) if values is not None else current_setting
    parameters = {quantity: {'limit': read('limit_tolerance_' + quantity), 'worsened': read('worsened_tolerance_' + quantity),
                             'improved': read('improved_tolerance_' + quantity)} for quantity in QUANTITIES}
    parameters.update(numeric=read('numeric_tolerance'), margin_warning_loading=read('margin_warning_loading'))
    return parameters


def comparison_limit(quantity, category='line', minimum=None, maximum=None, values=None):
    """The limit definition both sides of a comparison must share.

    Loading uses the n-1 limit setting: 'use PowerFactory limits' means 100 %
    of the rating PowerFactory relates the loading to (whether that is the
    post-fault rating is still to be verified); a global assessment limit is
    a value of its own. Voltage takes the band of the element.
    """
    read = (lambda key: values[key]) if values is not None else current_setting
    if quantity == 'loading':
        if read('n1_limit_mode') == N1_LIMITS_GLOBAL:
            return {'quantity': 'loading', 'max': float(read('n1_limit_global')), 'source': 'GridLens global assessment limit'}
        return {'quantity': 'loading', 'max': 100.0, 'source': 'PowerFactory rating (100 % loading)'}
    return {'quantity': 'voltage', 'min': minimum, 'max': maximum, 'source': 'voltage band of the element'}


def _measured(value):
    """A finite number, or None: NaN, infinity, None, booleans and texts are no measured value."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def violation_size(quantity, value, limit):
    """V_L = max(0, L - L_lim) for loading, V_U = max(0, U_min - U, U - U_max) for voltage; None if not computable."""
    value = _measured(value)
    if value is None or not isinstance(limit, dict):
        return None
    upper = _measured(limit.get('max'))
    if quantity == 'loading':
        return None if upper is None else max(0.0, value - upper)
    lower = _measured(limit.get('min'))
    if lower is None or upper is None or lower >= upper:
        return None
    return max(0.0, lower - value, value - upper)


def _reserve(quantity, value, limit):
    if quantity == 'loading':
        return limit['max'] - value
    return min(value - limit['min'], limit['max'] - value)


def classify_comparison(reference, scenario, parameters=None):
    """Classify one n-1 result against the (n-1)' result of a planned-outage scenario.

    `reference` and `scenario` are dicts with 'state' ('ok', 'failed' or
    'not_applicable'; default 'ok'), 'value', 'limit' (comparison_limit()),
    the identity fields COMPARISON_IDENTITY and an optional 'reason'.
    Returns one main status with its code, the indicators, every reason
    found, the coincident delta (scenario - reference, same time step) and
    both violation sizes.

    Decision order (CLASSIFICATION_VERSION 1.0):
    1. a failed calculation on either side       -> FAILED
    2. the contingency is not applicable          -> NOT_APPLICABLE
    3. identity or limit definition differs       -> NOT_COMPARABLE
    4. a value or the limit is missing or invalid -> NOT_EVALUATED
    5. the violation sizes V of both sides decide:
       violated when V > limit tolerance + numeric tolerance;
       NEW, RESOLVED or OK when only one or neither side is violated;
       both violated: WORSENED when V_s - V_r > worsened tolerance + numeric,
       IMPROVED when V_r - V_s > improved tolerance + numeric, else PRE_EXISTING.
    Every non-numeric finding is kept in 'reasons', so the precedence never
    hides a second cause. MARGIN_REDUCED marks an OK result whose reserve
    to the limit shrank by more than the worsened tolerance; for loading only
    from the reduced-margin warning on. It is an indicator, never a status.
    Missing values are never replaced by zero.
    """
    parameters = parameters or classification_parameters()
    reference, scenario = dict(reference or {}), dict(scenario or {})
    reasons = []
    found = set()
    for side, label in ((reference, 'n-1 reference'), (scenario, "(n-1)' scenario")):
        state = side.get('state', STATE_OK)
        if state == STATE_FAILED:
            found.add('FAILED')
            reasons.append('{}: calculation failed{}'.format(label, ': ' + side['reason'] if side.get('reason') else ''))
        elif state == STATE_NOT_APPLICABLE:
            found.add('NOT_APPLICABLE')
            reasons.append('{}: contingency not applicable{}'.format(label, ': ' + side['reason'] if side.get('reason') else ''))
        elif state == STATE_MISSING:
            found.add('NOT_EVALUATED')
            reasons.append('{}: no value{}'.format(label, ': ' + side['reason'] if side.get('reason') else ''))
        elif state != STATE_OK:
            found.add('NOT_EVALUATED')
            reasons.append('{}: unknown calculation state {!r}'.format(label, state))
    different = [field for field in COMPARISON_IDENTITY if reference.get(field) != scenario.get(field)]
    if different:
        found.add('NOT_COMPARABLE')
        reasons.append('different {}'.format(', '.join(different)))
    quantity = scenario.get('quantity')
    if quantity not in QUANTITIES:
        found.add('NOT_COMPARABLE')
        reasons.append('unknown quantity {!r}'.format(quantity))
    elif reference.get('limit') != scenario.get('limit'):
        found.add('NOT_COMPARABLE')
        reasons.append('different limit definitions')
    sizes = {}
    for side, label, name in ((reference, 'n-1 reference', 'reference'), (scenario, "(n-1)' scenario", 'scenario')):
        if side.get('state', STATE_OK) != STATE_OK:
            continue
        if _measured(side.get('value')) is None:
            found.add('NOT_EVALUATED')
            reasons.append('{}: no valid value ({!r})'.format(label, side.get('value')))
        elif quantity in QUANTITIES:
            sizes[name] = violation_size(quantity, side['value'], side.get('limit'))
            if sizes[name] is None:
                found.add('NOT_EVALUATED')
                reasons.append('{}: limit definition missing or invalid'.format(label))
    result = {'classification_version': CLASSIFICATION_VERSION, 'indicators': [], 'reasons': reasons,
              'delta': None, 'reference_violation': sizes.get('reference'), 'scenario_violation': sizes.get('scenario'),
              'identity': {field: scenario.get(field) for field in COMPARISON_IDENTITY}, 'limit': scenario.get('limit')}
    for status in ('FAILED', 'NOT_APPLICABLE', 'NOT_COMPARABLE', 'NOT_EVALUATED'):
        if status in found:
            return dict(result, status=status, code=CLASSIFICATION_CODES[status])
    tolerance = parameters[quantity]
    numeric = parameters['numeric']
    in_reference = sizes['reference'] > tolerance['limit'] + numeric
    in_scenario = sizes['scenario'] > tolerance['limit'] + numeric
    result['delta'] = float(scenario['value']) - float(reference['value'])
    change = sizes['scenario'] - sizes['reference']
    if in_scenario and not in_reference:
        status = 'NEW'
    elif in_scenario:
        status = ('WORSENED' if change > tolerance['worsened'] + numeric else
                  'IMPROVED' if -change > tolerance['improved'] + numeric else 'PRE_EXISTING')
    elif in_reference:
        status = 'RESOLVED'
    else:
        status = 'OK'
        limit = scenario['limit']
        shrink = _reserve(quantity, float(reference['value']), limit) - _reserve(quantity, float(scenario['value']), limit)
        high = quantity != 'loading' or float(scenario['value']) >= parameters['margin_warning_loading']
        if shrink > tolerance['worsened'] + numeric and high:
            result['indicators'].append(INDICATOR_MARGIN_REDUCED)
    return dict(result, status=status, code=CLASSIFICATION_CODES[status])
