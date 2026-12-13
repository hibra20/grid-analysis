# ---------------------------------------------------------------------------
# Planning cases and time planner
#
# A planned outage object (IntPlannedout) is one occurrence: one execution of
# a technical outage with its own window. Occurrences that switch the same
# components belong to the same technical outage (definition). A planning case
# is a set of occurrences the engineer assigns; PowerFactory applies each of
# them in its own window, so one case passes through several network states.
# Everything in this section is read-only and runs before any calculation.
# ---------------------------------------------------------------------------
# Case ids end up in ElmRes names, which PowerFactory keeps short; a dot
# would read as the class separator of a PowerFactory name.
CASE_ID_PATTERN = re.compile(r'^[A-Za-z0-9_-]{1,16}$')
RULE_KINDS = ('not_overlap', 'order', 'together')
# Allen interval relations between two half-open outage windows [start, end).
INTERVAL_RELATIONS = {
    'T01': 'first ends before second starts', 'T02': 'second ends before first starts',
    'T03': 'first ends when second starts', 'T04': 'second ends when first starts',
    'T05': 'first starts earlier, both overlap', 'T06': 'second starts earlier, both overlap',
    'T07': 'same start, first ends earlier', 'T08': 'same start, second ends earlier',
    'T09': 'first inside second', 'T10': 'second inside first',
    'T11': 'same end, first starts later', 'T12': 'same end, second starts later',
    'T13': 'identical windows'}


class OutageAssessmentCancelled(OutageAssessmentError):
    """The engineer cancelled the case manager; nothing was calculated or changed."""


def interval_relation(first, second):
    """Allen relation of two half-open windows as T01..T13."""
    a1, b1 = first
    a2, b2 = second
    if b1 < a2:
        return 'T01'
    if b2 < a1:
        return 'T02'
    if b1 == a2:
        return 'T03'
    if b2 == a1:
        return 'T04'
    if a1 == a2 and b1 == b2:
        return 'T13'
    if a1 == a2:
        return 'T07' if b1 < b2 else 'T08'
    if b1 == b2:
        return 'T11' if a1 > a2 else 'T12'
    if a1 < a2 and b1 < b2:
        return 'T05'
    if a2 < a1 and b2 < b1:
        return 'T06'
    return 'T09' if a2 < a1 else 'T10'


def windows_overlap(first, second):
    return first[0] < second[1] and second[0] < first[1]


def network_states(windows):
    """Elementary intervals (start, end, active keys) from the first start to the last end.

    `windows` maps an occurrence key to its half-open (start, end). Any number
    of occurrences works the same way: every start and end is a boundary, and
    between two boundaries the active set does not change. Intervals without
    any active occurrence are kept (the empty set), neighbours with the same
    set are merged.
    """
    known = {key: window for key, window in windows.items()
             if window[0] is not None and window[1] is not None and window[1] > window[0]}
    points = sorted({point for window in known.values() for point in window})
    states = []
    for lo, hi in zip(points, points[1:]):
        active = frozenset(key for key, (start, end) in known.items() if start <= lo < end)
        if states and states[-1][2] == active and states[-1][1] == lo:
            states[-1] = (states[-1][0], hi, active)
        else:
            states.append((lo, hi, active))
    return states


def assign_definitions(records):
    """Group occurrences that switch the same components into one technical outage."""
    groups = {}
    for record in records:
        components = tuple(record.get('component_keys') or ()) or (record['key'],)
        groups.setdefault(components, []).append(record)
    for components, members in groups.items():
        identifier = 'D' + hashlib.sha256('|'.join(components).encode('utf-8')).hexdigest()[:6]
        for record in members:
            record['definition_id'] = identifier
            record['definition_size'] = len(members)
    return records


def empty_case_config(project_key=''):
    return {'schema': CASE_CONFIG_SCHEMA, 'schema_version': CASE_CONFIG_SCHEMA_VERSION, 'revision': 0,
            'project': project_key, 'saved_at': '', 'saved_by': '', 'assessments': ['n-0'], 'background': [],
            'analysis_name': '', 'cases': [], 'rules': [], 'settings': {}, 'log_level': normalized_log_level(LOG_LEVEL)}


def _occurrence_window(record, plan_case):
    override = (plan_case.get('overrides') or {}).get(record['key'])
    if override:
        return finite_number(override[0]), finite_number(override[1])
    return record['window']


def upgrade_case_config(config):
    """Read version 1 as independent cases, without changing the saved file.

    Formerly inherited outages become direct assignments once. The old
    parent-first order preserves duplicate handling and effective own dates.
    Dependencies and alternative groups no longer restrict any case.
    """
    if not isinstance(config, dict) or config.get('schema') != CASE_CONFIG_SCHEMA or config.get('schema_version') != 1:
        return config
    upgraded = json.loads(json.dumps(config))
    upgraded['schema_version'] = CASE_CONFIG_SCHEMA_VERSION
    cases = upgraded.get('cases', [])
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        return upgraded  # Structural validation supplies the precise error.
    for case in cases:
        for field in ('includes', 'requires'):
            if not _is_text_list(case.get(field, [])):
                raise OutageAssessmentError('Cannot upgrade case {!r}: {} must be a list of case ids.'.format(case.get('id'), field))
    # Check the ordinary fields before walking the legacy references.
    plain = dict(upgraded, cases=[{key: value for key, value in case.items() if key not in ('includes', 'requires')}
                                 for case in cases])
    plain.pop('exclusive_groups', None)
    problems = validate_case_config(plain, max_cases=None)
    if problems:
        raise OutageAssessmentError('Cannot upgrade case configuration: {}.'.format('; '.join(problems)))
    by_id = {case['id']: case for case in cases}

    def collect(case_id, trail=()):
        if case_id in trail:
            raise OutageAssessmentError('Cannot upgrade cases that include each other: {}.'.format(' -> '.join(trail + (case_id,))))
        if case_id not in by_id:
            raise OutageAssessmentError('Cannot upgrade: included case {!r} does not exist.'.format(case_id))
        part = by_id[case_id]
        yield part
        for child in part.get('includes') or ():
            yield from collect(child, trail + (case_id,))

    for original, case in zip(cases, plain['cases']):
        outages, overrides = [], dict(original.get('overrides') or {})
        for part in collect(original['id']):
            for key in part.get('outages') or ():
                if key not in outages:
                    outages.append(key)
                    # A parent's unused override must not override a child's date.
                    overrides.pop(key, None)
                    if key in (part.get('overrides') or {}):
                        overrides[key] = part['overrides'][key]
        case.update(outages=outages, overrides=overrides)
    if config.get('exclusive_groups') or any(case.get('includes') or case.get('requires') for case in cases):
        plain['migration_note'] = ('Cases are now independent. Previously shared outages were assigned directly; '
                                   'case dependencies and alternatives were removed. Review the case assignments before starting.')
    return plain


def plan_fingerprint(plan, background):
    """Identity of a calculation: the same active outages with the same windows give the same result."""
    parts = sorted('{}|{}|{}'.format(record['key'], *plan['windows'].get(record['key'], (None, None))) for record in plan['members'])
    parts += sorted('F|{}|{}|{}'.format(record['key'], *record['window']) for record in background)
    return hashlib.sha256('\n'.join(parts).encode('utf-8')).hexdigest()[:16]


def case_limit(config):
    """Most planning cases of a configuration: its 'Planning cases, at most' setting, else MAX_CASES."""
    settings = config.get('settings') if isinstance(config, dict) else None
    return setting_value('max_cases', settings if isinstance(settings, dict) else {})


def assessments_text(assessments):
    """'n-0 quasi-dynamic simulation, n-1, (n-1)'' for preview and log."""
    return ', '.join('n-0 quasi-dynamic simulation' if item == 'n-0' else item for item in assessments or ['n-0'])


def _is_text_list(value):
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def validate_case_config(config, max_cases=-1):
    """Structural problems of a configuration, as messages; [] when it can be used.

    `max_cases` limits the number of planning cases (None: no limit, for the
    one-case-per-outage mode that runs without the case manager).

    A configuration may come from a hand-edited file, so every field is
    checked for its type before anything reads it.
    """
    if not isinstance(config, dict):
        return ['the configuration is not an object']
    if max_cases == -1:
        max_cases = case_limit(config)
    problems = []
    if config.get('schema') != CASE_CONFIG_SCHEMA:
        problems.append('unknown schema {!r}'.format(config.get('schema')))
    if config.get('schema_version') != CASE_CONFIG_SCHEMA_VERSION:
        problems.append('schema version {!r} is not {}'.format(config.get('schema_version'), CASE_CONFIG_SCHEMA_VERSION))
    analysis_name = config.get('analysis_name', '')
    if not isinstance(analysis_name, str) or len(analysis_name.strip()) > 120:
        problems.append('calculation name must be text with at most 120 characters')
    revision = config.get('revision', 0)
    if type(revision) is not int or revision < 0:
        problems.append('revision must be a non-negative integer')
    # 'mode' is a field of earlier versions (time optimisation); it is ignored and no longer saved.
    if config.get('mode', 'conservative') not in ('conservative', 'optimized'):
        problems.append('unknown calculation mode {!r}'.format(config.get('mode')))
    assessments = config.get('assessments', ['n-0'])
    if not _is_text_list(assessments) or not assessments or set(assessments) - set(ASSESSMENTS):
        problems.append('assessments must name at least one of {}'.format(', '.join(ASSESSMENTS)))
    elif 'n-0' not in assessments and N1_REFERENCE not in assessments:
        problems.append('choose n-0 (quasi-dynamic simulation), n-1 or both')
    elif N1_PRIME in assessments and N1_REFERENCE not in assessments:
        problems.append("(n-1)' is compared with n-1, so it needs n-1")
    if config.get('log_level', LOG_STANDARD) not in LOG_LEVELS:
        problems.append('log_level must be one of {}'.format(', '.join(LOG_LEVELS)))
    if not _is_text_list(config.get('background', [])):
        problems.append('background must be a list of planned outage paths')
    problems += ['settings: ' + problem for _, problem in validate_settings(config.get('settings', {}))]
    if not isinstance(config.get('migration_note', ''), str):
        problems.append('migration_note must be text')
    if 'exclusive_groups' in config:
        problems.append('case alternatives are no longer supported; assign planned outages directly to each case')
    cases = config.get('cases', [])
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        return problems + ['cases must be a list of objects']
    if max_cases is not None and len(cases) > max_cases:
        problems.append('at most {} planning cases are allowed, the configuration has {}'.format(max_cases, len(cases)))
    seen = set()
    for number, case in enumerate(cases, 1):
        identifier = case.get('id')
        label = 'case {}'.format(identifier if isinstance(identifier, str) and identifier else '#{}'.format(number))
        if not isinstance(identifier, str) or not CASE_ID_PATTERN.match(identifier) or identifier.upper() == REFERENCE_ID:
            problems.append('{}: id {!r} is not allowed (letters, digits, _ and -, up to 16 characters, not REF)'.format(label, identifier))
        elif identifier in seen:
            problems.append('{}: id is used twice'.format(label))
        if isinstance(identifier, str):
            seen.add(identifier)
        if not isinstance(case.get('name', ''), str) or not isinstance(case.get('description', ''), str):
            problems.append('{}: name and description must be text'.format(label))
        if not isinstance(case.get('enabled', True), bool):
            problems.append('{}: enabled must be true or false'.format(label))
        if not _is_text_list(case.get('outages', [])):
            problems.append('{}: outages must be a list of texts'.format(label))
        if 'includes' in case or 'requires' in case:
            problems.append('{}: case relations are no longer supported; assign planned outages directly'.format(label))
        overrides = case.get('overrides', {})
        if not isinstance(overrides, dict):
            problems.append('{}: overrides must be an object'.format(label))
            continue
        for key, window in overrides.items():
            numbers = [finite_number(value) for value in window] if isinstance(window, list) else []
            if len(numbers) != 2 or None in numbers or numbers[1] <= numbers[0]:
                problems.append('{}: own dates of {!r} must be [start, end] in epoch seconds with end after start'.format(label, key))
    rules = config.get('rules', [])
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        problems.append('rules must be a list of objects')
    else:
        for rule in rules:
            if rule.get('kind') not in RULE_KINDS:
                problems.append('unknown rule {!r}'.format(rule.get('kind')))
            elif not all(isinstance(rule.get(side), str) and rule.get(side) for side in ('first', 'second')):
                problems.append('rule {} needs a first and a second planned outage'.format(rule['kind']))
    return problems


def resolve_request(config, records, period=(None, None), source='gui', source_text=''):
    """Turn a case configuration into checked planning cases.

    Each case lists only its directly assigned occurrences (each once),
    their effective windows, the network states and the
    proposed calculation windows. A case that breaks a rule gets the status
    NOT EVALUATED with the reason; nothing is combined automatically.
    """
    problems = validate_case_config(config, None if source == 'per_outage' else case_limit(config))
    if problems:
        raise OutageAssessmentError('The case configuration cannot be used: {}.'.format('; '.join(problems)))
    if follows_outages(config.get('settings') or {}):
        # The run sets the QDS period from the planned outages of its cases: none of them lies outside it.
        period = (None, None)
    by_key = {record['key']: record for record in records}
    by_name = {record['id']: record for record in records}
    lookup = lambda key: by_key.get(key) or by_name.get(key)
    background = []
    request_warnings = [config['migration_note']] if config.get('migration_note') else []
    for key in config.get('background') or ():
        record = lookup(key)
        if record is None:
            request_warnings.append('fixed outage {!r} no longer exists in the project and is left out of the reference'.format(key))
        elif record not in background:
            background.append(record)
            if record.get('originally_ignored'):
                request_warnings.append('fixed outage {} is set to Ignored in PowerFactory; GridLens applies it in the reference and every case'.format(record['name']))
    background_keys = {record['key'] for record in background}
    plans = []
    # An excluded case is neither calculated nor reported.
    disabled = [case['id'] for case in config.get('cases') or () if case.get('enabled', True) is False]
    for case in config.get('cases') or ():
        if case['id'] in disabled:
            continue
        plan = {
            'id': case['id'],
            'name': str(case.get('name') or case['id']),
            'description': str(case.get('description') or ''),
            'members': [],
            'windows': {},
            'status': PLAN_READY,
            'reason': '',
            'warnings': [],
            'states': [],
            'relations': [],
            'overridden': [],
        }
        errors = []
        for key in case.get('outages') or ():
            record = lookup(key)
            if record is None:
                errors.append('planned outage {!r} no longer exists in the project'.format(key))
                continue
            if record in plan['members']:
                continue
            plan['members'].append(record)
            plan['windows'][record['key']] = _occurrence_window(record, case)
            if (case.get('overrides') or {}).get(record['key']):
                plan['overridden'].append(record)
        if not plan['members']:
            errors.append('no planned outage is assigned')
        if plan['overridden'] and not ALLOW_OUTAGE_TIME_OVERRIDE:
            errors.append('own dates for {} are not applied: writing IntPlannedout start and end times is not verified '
                          '(ALLOW_OUTAGE_TIME_OVERRIDE is off); create a planned outage with these dates instead'.format(
                              ', '.join(record['name'] for record in plan['overridden'])))
        windows = plan['windows']
        for rule in config.get('rules') or ():
            first, second = lookup(rule.get('first')), lookup(rule.get('second'))
            if first is None or second is None:
                continue
            here = [record['key'] for record in (first, second) if record['key'] in windows]
            a, b = windows.get(first['key']), windows.get(second['key'])
            if rule['kind'] == 'together' and len(here) == 1:
                errors.append('{} and {} may only take place together'.format(first['name'], second['name']))
            if len(here) < 2 or None in (a or (None,)) + (b or (None,)):
                continue
            if rule['kind'] == 'not_overlap' and windows_overlap(a, b):
                errors.append('{} and {} must not overlap'.format(first['name'], second['name']))
            if rule['kind'] == 'order' and b[0] < a[1]:
                errors.append('{} may only start after {} has ended'.format(second['name'], first['name']))
            if rule['kind'] == 'together' and not windows_overlap(a, b):
                errors.append('{} and {} must take place at the same time'.format(first['name'], second['name']))
        members = plan['members']
        for index, left in enumerate(members):
            for right in members[index + 1:]:
                a, b = windows[left['key']], windows[right['key']]
                if None in a + b:
                    continue
                # Overlapping outages are normal planning, not a problem: only
                # their relation is recorded for the report.
                plan['relations'].append((left['name'], right['name'], interval_relation(a, b)))
        for record in members:
            window = windows[record['key']]
            if None not in window and window[1] <= window[0]:
                errors.append('the window of {} ends before it starts'.format(record['name']))
            if record['key'] in background_keys:
                plan['warnings'].append('{} is a fixed outage of the reference too; it adds nothing to this case'.format(record['name']))
            if record.get('originally_ignored'):
                plan['warnings'].append('{} is set to Ignored in PowerFactory; GridLens applies it for this case only'.format(record['name']))
            if None in window:
                plan['warnings'].append('the window of {} is not readable; the complete period is assessed'.format(record['name']))
        known = [window for window in windows.values() if None not in window]
        begin, finish = period
        if known and begin is not None and finish is not None:
            inside = [window for window in known if window[0] < finish and window[1] > begin]
            if not inside and len(known) == len(windows):
                plan['status'] = PLAN_NOT_SIMULATED
                plan['reason'] = 'No outage of this case falls into the simulated period {} to {}.'.format(
                    _format_pf_time(begin), _format_pf_time(finish))
            elif any(window[0] < begin or window[1] > finish for window in known):
                plan['warnings'].append('part of the outage time lies outside the simulated period and is not assessed')
        if errors:
            plan['status'] = PLAN_NOT_EVALUATED
            plan['reason'] = 'Not calculated: ' + '; '.join(errors) + '.'
        plan['states'] = network_states(windows)
        plan['fingerprint'] = plan_fingerprint(plan, background)
        plans.append(plan)
    return {
        'source': source,
        'source_text': source_text or source,
        'revision': config.get('revision'),
        'background': background,
        'cases': plans,
        'skipped': [],
        'records': list(records),
        'config': config,
        'warnings': request_warnings,
        'disabled': disabled,
        'assessments': list(config.get('assessments') or ['n-0']),
        'settings': dict(config.get('settings') or {}),
        'log_level': normalized_log_level(config.get('log_level')),
    }


def per_outage_config(candidates, project_key=''):
    """One case per planned outage in the simulated period."""
    config = empty_case_config(project_key)
    for number, record in enumerate(candidates, 1):
        config['cases'].append({'id': '{}{:02d}'.format(OUTAGE_CASE_PREFIX, number), 'name': record['name'],
                                'description': 'Only planned outage {} applied.'.format(record['name']),
                                'outages': [record['key']]})
    return config


def per_outage_request(records, candidates, period=(None, None), project_key=''):
    if follows_outages({}):
        # The QDS period follows the outages, so an outage outside the period of the ComStatsim is a case too.
        candidates = [record for record in records if record in candidates or record.get('outside_period')]
    request = resolve_request(per_outage_config(candidates, project_key), records, period, 'per_outage',
                              'one case per planned outage in the simulated period')
    request['skipped'] = [record for record in records if record not in candidates]
    for plan, record in zip(request['cases'], candidates):
        record['case_id'] = plan['id']
    return request


def legacy_case_config_path(project_key):
    """Where GridLens 8.0 (schema 1) keeps the cases of a project; this version only reads that file."""
    folder = CASE_CONFIG_DIR or os.path.join(os.path.expanduser('~'), CONFIG_FOLDER, 'cases')
    stem = re.sub(r'[^A-Za-z0-9_.-]+', '_', project_key.rsplit('\\', 1)[-1])[:40] or 'project'
    digest = hashlib.sha256(project_key.encode('utf-8')).hexdigest()[:8]
    return os.path.join(folder, '{}_{}.json'.format(stem, digest))


def case_config_path(project_key):
    """The file this version saves to. It has its own name, so a schema-2 file never replaces the
    schema-1 file that the delivered gridlens-powerfactory script reads for the same project."""
    stem, extension = os.path.splitext(legacy_case_config_path(project_key))
    return '{}.v{}{}'.format(stem, CASE_CONFIG_SCHEMA_VERSION, extension)


def _legacy_sibling(path):
    """The schema-1 file next to a versioned path, or None."""
    marker = '.v{}.json'.format(CASE_CONFIG_SCHEMA_VERSION)
    return path[:-len(marker)] + '.json' if path.endswith(marker) else None


def _previous_folder_paths(path):
    """The same file (and its schema-1 sibling) in the folder of the former name; none with CASE_CONFIG_DIR."""
    if CASE_CONFIG_DIR:
        return []
    earlier = os.path.join(os.path.expanduser('~'), PREVIOUS_CONFIG_FOLDER, 'cases', os.path.basename(path))
    return [earlier, _legacy_sibling(earlier)]


def load_case_config(path):
    """The saved configuration, or None when there is none; a damaged file raises.

    Only the structure is checked here, not the number of cases: a file with
    more cases than MAX_CASES (e.g. saved by GridLens 8.0) must still open in
    the case manager, where cases can be deleted. Calculating and saving it is
    refused with the reason (resolve_request, save_case_config).
    """
    if not os.path.isfile(path):
        # Not saved by this version yet: start from an earlier file, read only (schema 1, or the folder of the
        # former name); the next save writes here.
        earlier = [candidate for candidate in [_legacy_sibling(path)] + _previous_folder_paths(path)
                   if candidate and os.path.isfile(candidate)]
        if not earlier:
            return None
        path = earlier[0]
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            config = json.load(handle)
    except (OSError, ValueError) as exc:
        raise OutageAssessmentError('The saved case configuration {} cannot be read: {}'.format(path, exc)) from None
    try:
        config = upgrade_case_config(config)
    except OutageAssessmentError as exc:
        raise OutageAssessmentError('The saved case configuration {} cannot be upgraded: {}'.format(path, exc)) from None
    problems = validate_case_config(config, max_cases=None)
    if problems:
        raise OutageAssessmentError('The saved case configuration {} is invalid: {}'.format(path, '; '.join(problems)))
    return config


def save_case_config(path, config, user=''):
    """Write the configuration with the next revision; the project itself is not touched."""
    path = os.fspath(path)
    problems = validate_case_config(config)
    if problems:
        raise OutageAssessmentError('The case configuration was not saved: {}'.format('; '.join(problems)))
    stored = dict(config, revision=int(config.get('revision') or 0) + 1,
                  saved_at=datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %z'), saved_by=user)
    # The upgrade note is a one-time hint; once saved, the cases are the reviewed ones.
    stored.pop('migration_note', None)
    stored.pop('mode', None)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder or '.',
                                         prefix=os.path.basename(path) + '.', suffix='.tmp', delete=False) as handle:
            temporary = handle.name
            json.dump(stored, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except (OSError, TypeError, ValueError) as exc:
        raise OutageAssessmentError('The case configuration {} was not saved: {}'.format(path, exc)) from exc
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.remove(temporary)
    config['revision'] = stored['revision']
    config.pop('migration_note', None)
    return stored


def preview_text(request, period=(None, None)):
    """What OK would calculate, as plain text for the case manager and the log."""
    lines = ['Reference: {}'.format(_reference_text(request)),
             'Simulated period: {} to {}'.format(_format_pf_time(period[0]) or '?', _format_pf_time(period[1]) or '?'), '']
    ready = [plan for plan in request['cases'] if plan['status'] == PLAN_READY]
    groups = {}
    for plan in ready:
        groups.setdefault(plan['fingerprint'], []).append(plan['id'])
    reference = setting_value('run_reference', request.get('settings') or {})
    runs = len(groups) + (1 if reference else 0)
    lines.append('{} case(s), {} ready; QDS runs: {} ({} reference){}.'.format(
        len(request['cases']), len(ready), runs, 1 if reference else 0,
        '; identical cases calculated once: ' + ', '.join('/'.join(ids) for ids in groups.values() if len(ids) > 1)
        if any(len(ids) > 1 for ids in groups.values()) else ''))
    for plan in request['cases']:
        lines.append('')
        lines.append('[{}] {} - {}'.format(plan['id'], plan['name'], plan['status']))
        for record in plan['members']:
            start, end = plan['windows'][record['key']]
            lines.append('   {}  {}'.format(record['name'], period_text(_format_pf_time(start), _format_pf_time(end)) or 'unknown window'))
        for left, right, code in plan['relations']:
            lines.append('   {} / {}: {} ({})'.format(left, right, code, INTERVAL_RELATIONS[code]))
        if plan['states']:
            lines.append('   network states: ' + states_text(plan))
        for warning in plan['warnings']:
            lines.append('   warning: ' + warning)
        if plan['reason']:
            lines.append('   ' + plan['reason'])
    return '\n'.join(lines)
