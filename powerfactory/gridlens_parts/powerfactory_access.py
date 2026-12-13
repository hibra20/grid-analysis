# ---------------------------------------------------------------------------
# PowerFactory object access, result extraction and time-series utilities
# ---------------------------------------------------------------------------


def safe_attr(obj, name, default=None):
    try:
        value = getattr(obj, name)
        return default if value is None else value
    except Exception:
        return default



def clip_text(value, limit):
    """Shorten to `limit` characters with a visible ellipsis, nothing else."""
    text = str(value)
    if len(text) <= limit:
        return text
    return text[:max(0, limit - 1)] + '\u2026'



def object_key(obj):
    try:
        value = obj.GetFullName()
        if value:
            return str(value)
    except Exception:
        pass
    return str(safe_attr(obj, 'loc_name', 'unknown'))



def object_name(obj):
    value = safe_attr(obj, 'loc_name', '')
    return str(value) if value else object_key(obj).rsplit('\\', 1)[-1]



def object_id(obj):
    return object_name(obj)



def object_description(obj):
    value = safe_attr(obj, 'desc', '')
    if isinstance(value, (list, tuple)):
        return ' '.join((str(item) for item in value if item))
    return str(value or '')



def class_name(obj):
    try:
        return str(obj.GetClassName())
    except Exception:
        return ''



def element_grid_name(obj):
    """Name of the grid an element belongs to; '' when it has none.

    PowerFactory shows the grid as the attribute "Grid" (cpGrid). Where that is
    not readable, the ElmNet folder in the element's own path is used.
    """
    grid = safe_attr(obj, 'cpGrid')
    if grid is not None and not isinstance(grid, (str, int, float, bool)):
        name = object_name(grid)
        if name:
            return name
    for part in reversed(object_key(obj).split('\\')):
        if part.endswith('.ElmNet'):
            return part[:-len('.ElmNet')]
    return ''



# PowerFactory classes that hold equipment as a station: the nearest one in an element's path names its station.
STATION_CLASSES = ('ElmSubstat', 'ElmTrfstat', 'ElmSite')


def element_location(obj):
    """'Grid / Station' of an element for the report, 'Grid' without a station, '-' without either.

    Several elements may share a name (two substations each with a 'TR1'); the location tells them apart. The
    station is the nearest ElmSubstat, ElmTrfstat or ElmSite in the element's path, else its cpSubstat (an element
    of a variant lies in an expansion stage, not in its station).
    """
    station = ''
    for part in reversed(object_key(obj).split('\\')[:-1]):
        name, _, kind = part.rpartition('.')
        if kind in STATION_CLASSES and name:
            station = name
            break
    if not station:
        found = safe_attr(obj, 'cpSubstat')
        if found is not None and not isinstance(found, (str, int, float, bool)):
            station = object_name(found)
    parts = [part for part in (element_grid_name(obj), station) if part]
    return ' / '.join(parts) if parts else '-'


def grid_in_scope(grid_name):
    """Whether equipment of this grid is assessed: the grids chosen in Settings, else GRID_NAME_FILTER."""
    grids = current_setting('monitoring_grids')
    if grids:
        return grid_name in grids
    return not GRID_NAME_FILTER or GRID_NAME_FILTER in grid_name


def grid_scope_text():
    """How the assessed equipment is chosen, for log and report."""
    grids = current_setting('monitoring_grids')
    if grids:
        return 'elements in the grid{} {}'.format('s' if len(grids) > 1 else '', ', '.join(grids))
    if GRID_NAME_FILTER:
        return 'elements in grids named *{}*'.format(GRID_NAME_FILTER)
    return 'all elements'



def element_in_scope(obj):
    return grid_in_scope(element_grid_name(obj))



def result_category(obj, variable):
    for category in CLASS_CATEGORIES.get(class_name(obj), ()):
        if variable in VARIABLES[category]:
            return category
    return None



def finite_number(value):
    """Return a finite float, accepting decimal commas; invalid values return None."""
    if isinstance(value, (tuple, list)):
        return None
    if value is None or type(value) is bool:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        if ',' in value and '.' not in value and (value.count(',') == 1):
            value = value.replace(',', '.')
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None



def return_code(value):
    """Normalize a PowerFactory return code; None means success, invalid codes remain unknown."""
    if value is None:
        return 0.0
    if isinstance(value, (tuple, list)):
        if not value:
            return None
        value = value[0]
    if isinstance(value, (tuple, list)):
        return None
    return finite_number(value)



def result_value(elmres, row, column):
    """Read one finite result value; read errors and nonzero cell codes return None."""
    try:
        raw = elmres.GetValue(row, column)
    except Exception:
        return None
    if isinstance(raw, (tuple, list)):
        if len(raw) < 2:
            return None
        error_code = finite_number(raw[0])
        if error_code is None or error_code != 0.0:
            return None
        raw = raw[1]
    return finite_number(raw)



def normalize_time_unit(unit):
    text = str(unit or '').strip().lower().replace(' ', '')
    aliases = {
        's': 's',
        'sec': 's',
        'second': 's',
        'seconds': 's',
        'min': 'min',
        'minute': 'min',
        'minutes': 'min',
        'h': 'h',
        'hr': 'h',
        'hour': 'h',
        'hours': 'h',
        'd': 'd',
        'day': 'd',
        'days': 'd',
    }
    return aliases.get(text, text or TIME_UNIT_FALLBACK)



def time_in_hours(value, unit, row):
    numeric = finite_number(value)
    if numeric is None:
        return float(row)
    factor = {'s': 1.0 / 3600.0, 'min': 1.0 / 60.0, 'h': 1.0, 'd': 24.0}.get(normalize_time_unit(unit), 1.0)
    return numeric * factor



def format_clock(hours):
    sign = '-' if hours < 0 else ''
    total_seconds = int(round(abs(hours) * 3600.0))
    days, remainder = divmod(total_seconds, 86400)
    hour, remainder = divmod(remainder, 3600)
    minute, second = divmod(remainder, 60)
    clock = '{:02d}:{:02d}'.format(hour, minute)
    if second:
        clock += ':{:02d}'.format(second)
    if days:
        return '{}{} d {}'.format(sign, days, clock)
    return sign + clock



def is_absolute_time_axis(hours):
    """True when the axis holds absolute epoch time instead of elapsed time.

    PowerFactory 2026 reports the implicit quasi-dynamic time scale in 's'
    but fills it with absolute epoch seconds. No quasi-dynamic study spans
    the decade that separates the two interpretations.
    """
    return bool(hours) and hours[0] >= ABSOLUTE_TIME_THRESHOLD_HOURS



def format_absolute_time(hours):
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(hours * 3600.0))
    except (ValueError, OverflowError, OSError):
        return format_clock(hours)



def format_time(value, row, unit):
    if isinstance(value, (tuple, list)):
        value = value[1] if len(value) >= 2 else value[0] if value else None
    if finite_number(value) is not None:
        return format_clock(time_in_hours(value, unit, row))
    if value is not None and str(value).strip():
        return str(value)
    return 'Time step {}'.format(row)



def format_time_step(hours):
    if hours < 1.0 / 60.0:
        return '{:g} s'.format(hours * 3600.0)
    if hours < 1.0:
        return '{:g} min'.format(hours * 60.0)
    if hours < 24.0:
        return '{:g} h'.format(hours)
    return '{:g} d'.format(hours / 24.0)



def time_column(elmres, column_count, row_count):
    candidates = ('b:tnow', 't', 'time')
    inspected = []
    for column in range(column_count):
        try:
            variable = str(elmres.GetVariable(column)).lower()
        except Exception:
            continue
        inspected.append(variable)
        if variable in candidates:
            return column
    for candidate in candidates:
        try:
            column = elmres.FindColumn(candidate)
            if isinstance(column, int) and column >= 0:
                return column
        except Exception:
            pass
    scale_rows = [0] if row_count == 1 else [0, row_count - 1]
    scale_values = [result_value(elmres, row, -1) for row in scale_rows]
    if all(value is not None for value in scale_values):
        if len(scale_values) == 1 or scale_values[1] > scale_values[0]:
            return -1
    variables = ', '.join(inspected) if inspected else 'unreadable'
    raise RuntimeError(
        'ElmRes exposes neither an explicit time column (b:tnow, t or time) '
        'nor a readable implicit time scale at column -1. Inspected result '
        'variables: {}.'.format(variables))



def nominal_voltage(obj):
    """Nominal voltage in kV of the element or of the terminal it connects to."""
    candidates = [obj]
    for attribute in ('bus1', 'bus2', 'bushv', 'buslv', 'busmv'):
        cubicle = safe_attr(obj, attribute)
        terminal = safe_attr(cubicle, 'cterm') if cubicle else None
        if terminal:
            candidates.append(terminal)
    for item in candidates:
        nominal = finite_number(safe_attr(item, 'uknom'))
        if nominal is not None and nominal > 0:
            return nominal
    return None



def voltage_level(obj):
    nominal = nominal_voltage(obj)
    return '{:g} kV'.format(nominal) if nominal is not None else ''



def is_dc_terminal(obj):
    """ElmTerm.systype 1 marks a DC terminal; its voltage is no AC magnitude."""
    return class_name(obj) == 'ElmTerm' and finite_number(safe_attr(obj, 'systype')) == 1.0


# An IntVec that ElmRes.GetColumnValues(vector, column) fills with a whole column in one call; without it
# every value is one GetValue call. Created in the running ComPython for the run and deleted afterwards.
COLUMN_BUFFER = None
COLUMN_BUFFER_NAME = 'OutageAssessment_column_buffer'


def open_column_buffer(app):
    """Create the IntVec for column reads in the running script; None (cell by cell) when that is not possible."""
    global COLUMN_BUFFER
    try:
        script = app.GetCurrentScript()
        vector = script.CreateObject('IntVec', COLUMN_BUFFER_NAME) if script is not None else None
    except Exception:
        vector = None
    COLUMN_BUFFER = vector if class_name(vector) == 'IntVec' else None
    return COLUMN_BUFFER


def close_column_buffer():
    global COLUMN_BUFFER
    vector, COLUMN_BUFFER = COLUMN_BUFFER, None
    if vector is not None:
        _cleanup(vector, 'Delete', 'Deleting the temporary column buffer (IntVec)')


# The parts of reading a result object, shown below READ_SERVICE in the run summary.
READ_SERVICE = 'read QDS results (ElmRes)'
READ_HEADERS = 'column headers and grids (PowerFactory calls)'
READ_COLUMNS = 'GetColumnValues (PowerFactory calls)'
READ_CELLS = 'GetValue cell by cell (PowerFactory calls, slow)'
READ_CONVERT = 'convert values (Python)'
READ_CHECK = 'check values, gaps and statistics (Python)'


def read_column(elmres, column, rows, buffer=None):
    """All `rows` values of one column: one GetColumnValues call into the IntVec, else one GetValue per cell."""
    vector = buffer if buffer is not None else COLUMN_BUFFER
    if vector is not None:
        started = time.monotonic()
        try:
            code = finite_number(elmres.GetColumnValues(vector, column))
            values = safe_attr(vector, 'V')
        except Exception:
            code, values = None, None
        RUN_STATS.part(READ_SERVICE, READ_COLUMNS, time.monotonic() - started)
        if code == 0.0 and _is_sequence(values):
            if len(values) != rows:
                raise RuntimeError('ElmRes column {} returned {} values instead of {}.'.format(column, len(values), rows))
            RUN_STATS.count('columns_bulk')
            started = time.monotonic()
            converted = [finite_number(value) for value in values]
            RUN_STATS.part(READ_SERVICE, READ_CONVERT, time.monotonic() - started)
            return converted
    RUN_STATS.count('values_cellwise', rows)
    started = time.monotonic()
    found = [result_value(elmres, row, column) for row in range(rows)]
    RUN_STATS.part(READ_SERVICE, READ_CELLS, time.monotonic() - started, rows)
    return found



def _is_sequence(value):
    return isinstance(value, (list, tuple))



def collect_series(elmres, counters=None):
    """Read supported in-scope series from an already loaded ElmRes.

    Keep full-resolution arrays for assessment and sampled points for plots.
    Validate the time axis and result size before extracting series. The caller
    owns Load/Release; optional counters receive extraction diagnostics.
    """
    rows = int(elmres.GetNumberOfRows())
    columns = int(elmres.GetNumberOfColumns())
    if rows <= 0:
        raise RuntimeError('ElmRes contains no result rows.')
    if columns <= 0:
        raise RuntimeError('ElmRes contains no result columns.')
    t_column = time_column(elmres, columns, rows)
    try:
        time_unit = normalize_time_unit(elmres.GetUnit(t_column))
    except Exception as exc:
        raise RuntimeError('The ElmRes time-column unit could not be read: {}'.format(exc)) from exc
    if time_unit not in {'s', 'min', 'h', 'd'}:
        raise RuntimeError('Unsupported ElmRes time-column unit: {}'.format(time_unit or TIME_UNIT_FALLBACK))
    raw_times = []
    hours = []
    for row, raw in enumerate(read_column(elmres, t_column, rows)):
        if raw is None:
            raise RuntimeError('Invalid time value in ElmRes cell ({}, {}).'.format(row, t_column))
        raw_times.append(raw)
        hours.append(time_in_hours(raw, time_unit, row))
    if any((current <= previous for previous, current in zip(hours, hours[1:]))):
        raise RuntimeError('The ElmRes time axis is not strictly increasing.')
    absolute = is_absolute_time_axis(hours)
    origin = hours[0] if absolute else None
    if absolute:
        labels = unique_time_labels(hours)
        plot_times = [value - hours[0] for value in hours]
    else:
        labels = [format_time(raw, row, time_unit) for row, raw in enumerate(raw_times)]
        plot_times = list(hours)
    chosen = {}
    out_of_scope = 0
    grids = {}
    dc_nodes = set()
    recorded = {}  # what the result object records that GridLens does not assess, for the error message
    # Without a grid selection every element is assessed, so its grid is not read at all.
    filtered = bool(current_setting('monitoring_grids') or GRID_NAME_FILTER)
    by_class, by_variable = {}, {}
    scanning = time.monotonic()
    for column in range(columns):
        try:
            obj = elmres.GetObject(column)
            variable = str(elmres.GetVariable(column))
            category = result_category(obj, variable)
        except Exception:
            continue
        if column != t_column:
            kind = class_name(obj) or 'unknown'
            by_class[kind] = by_class.get(kind, 0) + 1
            by_variable[variable] = by_variable.get(variable, 0) + 1
        if not category or variable not in VARIABLES[category]:
            if column != t_column:
                name = '{} {}'.format(class_name(obj) or 'unknown object', variable)
                recorded[name] = recorded.get(name, 0) + 1
            continue
        # Before the full path is fetched and before any value is read.
        if filtered:
            grid_name = element_grid_name(obj)
            in_scope = grid_in_scope(grid_name)
            counted = grids.setdefault(grid_name or '(no grid)', [0, in_scope])
            counted[0] += 1
            if not in_scope:
                out_of_scope += 1
                continue
        identity = object_key(obj)
        if category == 'voltage' and is_dc_terminal(obj):
            dc_nodes.add(identity)
            continue
        key = (category, identity)
        priority = VARIABLES[category].index(variable)
        if key not in chosen or priority < chosen[key][0]:
            chosen[key] = (priority, column, obj, variable)
    RUN_STATS.part(READ_SERVICE, READ_HEADERS, time.monotonic() - scanning, columns)
    if counters is not None:
        counters['columns'], counters['rows'] = columns, rows
        counters['columns_by_class'], counters['columns_by_variable'] = by_class, by_variable
        counters['out_of_scope'] = out_of_scope
        counters['grids'] = {name: tuple(value) for name, value in grids.items()}
        counters['dc_nodes'] = len(dc_nodes)
        counters['deenergized_nodes'] = 0
        counters['deenergized_steps'] = 0
        counters['dark_keys'] = set()
        counters['loading_gap_steps'] = 0
        counters['unvalued_branches'] = 0
        counters['partial_series'] = 0
    if not chosen and out_of_scope:
        raise RuntimeError(
            'No result series belongs to the assessed equipment ({}; {} series were out of scope). Grids in the '
            'result: {}. Choose one of these grids in Settings -> Network scope, or clear the selection (and '
            'GRID_NAME_FILTER) to assess every element.'.format(grid_scope_text(), out_of_scope, _grid_listing(grids)))
    series = []
    dark_series = 0
    plot_rows = sample_rows(rows)
    energized = setting_value('energized_min_pu')
    # Rows where at least one line or transformer has a loading value; a row without any means a failed load flow.
    valued = bytearray(rows)
    branches = 0
    # The Python share of the series loop: its time without the PowerFactory calls and the conversion of read_column.
    looping = time.monotonic()
    calls_before = sum(RUN_STATS.part_seconds(READ_SERVICE, name) for name in (READ_COLUMNS, READ_CELLS, READ_CONVERT))
    for (_, _), (_, column, obj, variable) in sorted(chosen.items()):
        values = []
        category = result_category(obj, variable)
        is_voltage = category == 'voltage'
        dark = missing = 0
        for row, value in enumerate(read_column(elmres, column, rows)):
            if is_voltage:
                if value is None or value < energized:
                    # A node an outage cuts off is reported as 0 or as NaN: both mean de-energised, no value.
                    value = None
                    dark += 1
            elif value is None:
                # No loading at this step: the branch is not in operation then (a time-dependent expansion or
                # switching stage) or the case cuts it off. No value, never 0; compared only where it has one.
                missing += 1
            else:
                valued[row] = 1
            values.append(value)
        if counters is not None:
            counters['deenergized_steps'] += dark
        if not is_voltage:
            if missing == len(values):
                if counters is not None:
                    counters['unvalued_branches'] += 1
                continue
            branches += 1
            if counters is not None:
                counters['loading_gap_steps'] += missing
        if dark == len(values):
            dark_series += 1
            if counters is not None:
                counters['deenergized_nodes'] += 1
                counters['dark_keys'].add(object_key(obj))
            continue
        try:
            unit = str(elmres.GetUnit(column) or '')
        except Exception:
            unit = ''
        if not unit:
            unit = 'p.u.' if category == 'voltage' else '%'
        nominal = nominal_voltage(obj)
        # Every time step stays available for the comparison with the
        # reference at the same instant; only the plot is sampled, and only
        # the plotted points are built as (label, time, value) tuples.
        array_values = value_array(values)
        gaps = row_runs(row for row, value in enumerate(values) if value is None)
        if gaps and counters is not None:
            counters['partial_series'] += 1
        series.append({
            'category': category,
            'object': obj,
            'key': object_key(obj),
            'element_id': object_id(obj),
            'element_name': object_name(obj),
            'location': element_location(obj),
            'voltage_level': voltage_level(obj),
            'nominal_kv': nominal,
            'limits': voltage_band(nominal) if category == 'voltage' else None,
            'variable_id': variable,
            'variable': 'Voltage magnitude' if category == 'voltage' else 'Loading',
            'unit': unit,
            'points': [(labels[row], plot_times[row], values[row]) for row in plot_rows],
            'statistics': array_statistics(array_values, labels),
            'values': array_values,
            'gaps': gaps,
        })
    RUN_STATS.part(READ_SERVICE, READ_CHECK, time.monotonic() - looping - (
        sum(RUN_STATS.part_seconds(READ_SERVICE, name) for name in (READ_COLUMNS, READ_CELLS, READ_CONVERT)) - calls_before))
    failed = [row for row in range(rows) if not valued[row]] if branches else []
    if failed:
        raise RuntimeError(
            'At {} time step(s) no line or transformer has a loading value (first: {}), so the load flow most likely '
            'failed there; a branch out of operation leaves only its own series without a value. Read the PowerFactory '
            'messages of the quasi-dynamic simulation.'.format(len(failed), labels[failed[0]]))
    if not series:
        raise RuntimeError(missing_series_message(recorded, dark_series))
    return (series, labels, plot_times, time_unit, absolute, origin)


def missing_series_message(recorded, dark_series=0):
    """Why a result object yields nothing to assess, and what the engineer can do about it."""
    needed = ('the loading of lines and transformers (c:loading or m:loading) and the voltage of terminals '
              '(m:u or m:u1)')
    if dark_series:
        return ('The result object has no usable result: all {} recorded terminal voltages are 0 or not a number '
                '(de-energised) and no line or transformer loading is recorded. GridLens needs {}. Check the study '
                'case and the network state of the quasi-dynamic simulation.'.format(dark_series, needed))
    ordered = sorted(recorded.items(), key=lambda entry: (-entry[1], entry[0]))
    found = ', '.join('{} ({} column{})'.format(name, count, '' if count == 1 else 's') for name, count in ordered[:8])
    if len(ordered) > 8:
        found += ' and {} more'.format(len(ordered) - 8)
    return ('The result object records none of the results GridLens assesses. GridLens needs {}. Recorded are: {}. '
            'Add these variables to the result variables of the quasi-dynamic simulation (ComStatsim, '
            '"Result Variables") or choose a study case that records them, then run GridLens again.'.format(
                needed, found or 'no result variables at all'))



def _grid_listing(grids):
    ordered = sorted(grids.items(), key=lambda entry: (-entry[1][0], entry[0]))
    return '; '.join('{!r} ({} series)'.format(name, value[0]) for name, value in ordered[:8]) or 'none'



def check_run_budget(results):
    """Cells held in memory (for the run statistics); a reused case shares its source's data and costs nothing.

    Local change (SOURCE.md): no upper limit, every result is evaluated.
    """
    cells = 0
    for result in results:
        if str(result.get('provenance', '')).startswith('REUSED'):
            continue
        rows = len(result['labels'])
        for category in result['by_category']:
            cells += rows * len(result['by_category'][category])
    return cells



def sampled_plot_points(item):
    """Every point up to MAX_PLOT_POINTS, otherwise an evenly spaced grid.

    The grid depends only on the number of points, so REF and OUTAGE on the
    same time axis are sampled at identical times. Per-series extremes are not
    added: they differ between the cases and gave the two lines different
    axes. Exact extremes remain in the statistics.
    """
    points = item['points']
    if len(points) <= setting_value('max_plot_points'):
        return points
    return [points[index] for index in sample_rows(len(points))]



def sample_rows(count):
    """Row indices of the plot: all up to MAX_PLOT_POINTS, otherwise a grid that depends only on `count`."""
    limit = setting_value('max_plot_points')
    if count <= limit:
        return list(range(count))
    return sorted({int(round(sample * (count - 1) / float(max(limit - 1, 1)))) for sample in range(limit)})



def unique_time_labels(hours):
    """Calendar labels; where a clock change repeats a local time, with the UTC offset."""
    labels = [format_absolute_time(value) for value in hours]
    if len(set(labels)) == len(labels):
        return labels
    try:
        return [time.strftime('%Y-%m-%d %H:%M %z', time.localtime(value * 3600.0)) for value in hours]
    except (ValueError, OverflowError, OSError):
        return ['{} #{}'.format(label, row) for row, label in enumerate(labels)]


# A missing value (de-energised node) inside a value array. -inf compares equal
# to itself, so two identical arrays compare equal at C speed; no measured
# value can be -inf because finite_number rejects it.
MISSING = float('-inf')


def value_array(values):
    return array('d', (MISSING if value is None else value for value in values))



def array_value(values, row):
    value = values[row]
    return None if value == MISSING else value


def _magnitude(value):
    """The absolute value of a result, 0 for a missing one: a branch without a value carries no load."""
    return 0.0 if value is None or value == MISSING else abs(value)


def row_runs(rows):
    """[(first, last)] of the runs of consecutive row numbers in `rows` (ascending)."""
    runs = []
    for row in rows:
        if runs and row == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], row)
        else:
            runs.append((row, row))
    return runs


def operation_changes(series, labels):
    """[(time label, put into operation, taken out of operation)] where a series gets or loses its values.

    A series without a value at some steps belongs to equipment that is not in operation then (a time-dependent
    expansion or switching stage; in a case also equipment the case switches off or cuts off).
    """
    found = {}
    last = len(labels) - 1
    for item in series:
        for first, end in item.get('gaps') or ():
            if first > 0:
                found.setdefault(first, ([], []))[1].append(item['element_name'])
            if end < last:
                found.setdefault(end + 1, ([], []))[0].append(item['element_name'])
    return [(labels[row], sorted(on, key=str.casefold), sorted(off, key=str.casefold))
            for row, (on, off) in sorted(found.items())]


def _names_text(names, width=140):
    if not names:
        return '-'
    text = ', '.join(names)
    return '{} elements: {}'.format(len(names), clip_text(text, width)) if len(names) > 1 and len(text) > width else text


def operation_change_rows(series, labels):
    """(time, into operation, out of operation) rows of operation_changes() for the log."""
    return [(label, _names_text(on), _names_text(off)) for label, on, off in operation_changes(series, labels)]


# Element key -> [(first, last)] epoch seconds of the REF steps without a value: the equipment is not in operation
# then (time-dependent expansion or switching stages). The n-1 comparison leaves those cells out; set per run.
OFFLINE = {}


def set_offline(reference):
    """OFFLINE from the reference result; empty without a reference on an absolute time axis."""
    OFFLINE.clear()
    if not reference or not reference.get('absolute'):
        return
    hours = reference.get('hours') or []
    for (_, key), item in (reference.get('item_by_key') or {}).items():
        if item.get('gaps'):
            OFFLINE.setdefault(key, []).extend((hours[first] * 3600.0, hours[last] * 3600.0) for first, last in item['gaps'])


def offline_at(element, moment):
    """True when REF has no value of `element` at `moment` (epoch seconds): it is not in operation then."""
    return any(first - 1.0 <= moment <= last + 1.0 for first, last in OFFLINE.get(element, ()))



def merge_intervals(intervals):
    """Sorted, non-overlapping union of half-open (start, end) intervals."""
    merged = []
    for start, end in sorted(interval for interval in intervals if interval[1] > interval[0]):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged



def window_rows(hours, windows):
    """Rows whose time lies in at least one half-open window [start, end).

    `hours` is the absolute axis in hours, windows are epoch seconds. A side
    PowerFactory does not expose (None) is open towards that end of the axis.
    """
    rows = set()
    for start, end in windows:
        lo = 0 if start is None else bisect.bisect_left(hours, start / 3600.0)
        hi = len(hours) if end is None else bisect.bisect_left(hours, end / 3600.0)
        rows.update(range(lo, hi))
    return sorted(rows)



def row_steps(hours):
    """Duration in hours each time step stands for: up to the next step; the last repeats the one before."""
    steps = [later - earlier for earlier, later in zip(hours, hours[1:])]
    return steps + steps[-1:] if steps else [0.0]



def window_coverage(hours, steps, windows):
    """Share of the window time that result rows stand for; None for an empty or unknown window."""
    known = [(start, end) for start, end in windows if start is not None and end is not None]
    if len(known) != len(windows):
        return None
    union = merge_intervals([(start / 3600.0, end / 3600.0) for start, end in known])
    total = sum(end - start for start, end in union)
    if total <= 0:
        return None
    covered = 0.0
    for start, end in union:
        lo = bisect.bisect_left(hours, start)
        hi = bisect.bisect_left(hours, end)
        for row in range(lo, hi):
            covered += max(0.0, min(steps[row], end - hours[row]))
    return min(1.0, covered / total)



def row_statistics(values, labels, rows):
    """min, max, mean and their times over the given rows; None without a value."""
    chunk = [(labels[row], values[row]) for row in rows if values[row] != MISSING]
    if not chunk:
        return None
    minimum = min(value for _, value in chunk)
    maximum = max(value for _, value in chunk)
    return {'min': minimum, 'max': maximum, 'mean': sum(value for _, value in chunk) / len(chunk),
            'time_min': next(label for label, value in chunk if value == minimum),
            'time_max': next(label for label, value in chunk if value == maximum)}



def statistics(series):
    points = [(label, value) for label, _, value in series['points'] if value is not None]
    if not points:
        return None
    values = [value for _, value in points]
    minimum = min(values)
    maximum = max(values)
    return {
        'min': minimum,
        'max': maximum,
        'mean': sum(values) / len(values),
        'time_min': next((label for label, value in points if value == minimum)),
        'time_max': next((label for label, value in points if value == maximum)),
    }



def array_statistics(values, labels):
    """statistics() of a value array: the same numbers and first times of the extremes, at C speed."""
    present = [value for value in values if value != MISSING]
    if not present:
        return None
    minimum = min(present)
    maximum = max(present)
    return {'min': minimum, 'max': maximum, 'mean': sum(present) / len(present),
            'time_min': labels[values.index(minimum)], 'time_max': labels[values.index(maximum)]}



def format_limit(value):
    return '{:g}'.format(value)



def has_time_variation(item):
    stats = item.get('statistics')
    if stats is not None:
        spread = stats['max'] - stats['min']
    else:
        values = [value for _, _, value in item['points'] if value is not None]
        if len(values) < 2:
            return False
        spread = max(values) - min(values)
    tolerance = {'line': 0.1, 'transformer': 0.1, 'voltage': 0.001}.get(item['category'], 1e-06)
    return spread > tolerance



def empty_payload():
    return {name: [] for name, _ in TABLES}



def voltage_band(nominal_kv=None):
    """Permitted voltage in p.u. of the nominal voltage (lower, upper): one band for every voltage level."""
    return default_voltage_limits()



def voltage_limits(item):
    return item.get('limits') or default_voltage_limits()



def is_critical(item, stats):
    if stats is None:
        return False
    if item['category'] in ('line', 'transformer'):
        return stats['max'] > loading_limit(item['category'])
    if item['category'] == 'voltage':
        lower, upper = voltage_limits(item)
        return stats['min'] < lower or stats['max'] > upper
    return False
