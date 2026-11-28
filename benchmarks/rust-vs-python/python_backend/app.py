"""Experimental Python backend of the Rust-vs-Python benchmark. Not part of the product.

Same routes, parameters, SQL files and response layout as rust_backend/. Each request chooses
  impl=rows      production style: DB-API rows, plain Python loops, stdlib json (as FastAPI's JSONResponse)
  impl=columnar  vectorised: Arrow / NumPy arrays and orjson
  compute=sql    statistics in DuckDB          compute=host  statistics in Python from the raw values
  format=json | binary

Run: BENCH_DATA=.data/full .venv/bin/python -m uvicorn app:app --app-dir python_backend --port 8801
"""

import array
import bisect
import gzip
import json
import math
import os
import sqlite3
import struct
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

PROCESS_STARTED = time.perf_counter()

import duckdb  # noqa: E402
import numpy as np  # noqa: E402
import orjson  # noqa: E402
from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from fastapi.responses import Response  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('BENCH_DATA', HERE.parent / '.data' / 'full')).resolve()
MANIFEST = json.loads((DATA / 'manifest.json').read_text())
DATABASE = DATA / MANIFEST['database']
PARQUET = (DATABASE.with_name(DATABASE.stem + '.values') / MANIFEST['parquet']).as_posix().replace("'", "''")
SQL = {p.stem: p.read_text() for p in (HERE.parent / 'sql').glob('*.sql')}
METRICS = MANIFEST['metrics']
RUN, ANALYSIS, MAP = MANIFEST['run'], MANIFEST['analysis'], MANIFEST['map']
START, HOURS, COUNT = MANIFEST['start'], MANIFEST['hours'], MANIFEST['elements']
END = START + 3600 * (HOURS - 1)


def engine(preserve_order):
    """One shared DuckDB instance with the settings of both backends."""
    connection = duckdb.connect()
    connection.execute(f"SET threads={int(os.environ.get('BENCH_THREADS', os.cpu_count()))}")
    connection.execute(f"SET memory_limit='{os.environ.get('BENCH_MEMORY', '8GB')}'")
    connection.execute(f"SET parquet_metadata_cache={os.environ.get('BENCH_METADATA_CACHE', 'false')}")
    connection.execute(f'SET preserve_insertion_order={preserve_order}')
    return connection


# Two instances, chosen per query, in both backends. Queries without ORDER BY run with preserve_insertion_order=false:
# with DuckDB's default the C API used by the Rust driver collects such a result on one thread, the Python driver in
# parallel. Queries with ORDER BY keep the default: with the setting off the Rust driver returned sorted results out of
# order (found by bench/equivalence.py). BENCH_PRESERVE_ORDER=true uses the default everywhere (a measured setting).
ORDERED = engine('true')
UNORDERED = engine(os.environ.get('BENCH_PRESERVE_ORDER', 'false'))

_local = threading.local()


def sqlite():
    """One read-only SQLite connection per worker thread."""
    connection = getattr(_local, 'db', None)
    if connection is None:
        connection = _local.db = sqlite3.connect(f'file:{DATABASE}?mode=ro', uri=True, check_same_thread=False)
    return connection


class Index:
    """Map order (element id order) and the series of every element, resolved once at start."""

    def __init__(self):
        rows = sqlite().execute(
            'SELECT g.element_id, s.metric_id, s.id FROM map_element_links l '
            'JOIN gl_elements g ON g.assessment_id=? AND g.element_id=l.element_id '
            'JOIN analysis_series s ON s.run_id=? AND s.element_id=g.element_id '
            'WHERE l.map_id=? ORDER BY g.element_id', (ANALYSIS, RUN, MAP)).fetchall()
        self.position = {}
        size = max(r[2] for r in rows) + 1
        self.series_position = array.array('i', [-1]) * size
        self.series_metric = array.array('i', [-1]) * size
        metric_index = {m: i for i, m in enumerate(METRICS)}
        for element, metric, series in rows:
            at = self.position.setdefault(element, len(self.position))
            self.series_position[series] = at
            self.series_metric[series] = metric_index[metric]
        self.np_position = np.frombuffer(self.series_position, dtype=np.int32)
        self.np_metric = np.frombuffer(self.series_metric, dtype=np.int32)
        self.metric_series = [[0] * len(self.position) for _ in METRICS]
        for _element, metric, series in rows:
            self.metric_series[metric_index[metric]][self.series_position[series]] = series


INDEX = Index()
STARTUP_MS = (time.perf_counter() - PROCESS_STARTED) * 1000
app = FastAPI()


class Timer:
    def __init__(self):
        self.started = self.last = time.perf_counter()
        self.parts = {}

    def lap(self, name):
        now = time.perf_counter()
        self.parts[name] = self.parts.get(name, 0.0) + (now - self.last) * 1000
        self.last = now

    def header(self):
        self.parts['total'] = (time.perf_counter() - self.started) * 1000
        return ', '.join(f'{k};dur={v:.3f}' for k, v in self.parts.items())


# ---------------------------------------------------------------- queries (identical SQL text in both backends)

def where(series, start, end, t=None):
    """WHERE clause for sorted series ids: a range when contiguous, a literal list when small, else a bound list."""
    low, high = series[0], series[-1]
    params = []
    if high - low + 1 == len(series):
        clause = f'series_id BETWEEN {low} AND {high}'
    elif len(series) <= 1000:
        clause = f'series_id IN ({",".join(map(str, series))})'
    else:
        clause = f"series_id BETWEEN {low} AND {high} AND series_id IN (SELECT unnest(string_split(?, ','))::BIGINT)"
        params = [','.join(map(str, series))]
    clause += f' AND t = {t}' if t is not None else f' AND t BETWEEN {start} AND {end}'
    return clause, params


def sql(name, clause, **extra):
    text = SQL[name].replace('{FILE}', PARQUET).replace('{WHERE}', clause)
    for key, value in extra.items():
        text = text.replace('{' + key + '}', str(value))
    return text


def run(text, params, columnar):
    """Rows (list of tuples) or an Arrow table."""
    cursor = (ORDERED if 'ORDER BY' in text else UNORDERED).cursor()
    try:
        if columnar:  # a relation straight to Arrow, as the product does (app/simulation/values.py)
            return cursor.sql(text, params=params).to_arrow_table()
        return cursor.execute(text, params).fetchall()
    finally:
        cursor.close()


def numpy_column(table, i):
    return table.column(i).to_numpy()


def resolve(metrics, elements=None, grid=None, kv=None):
    """Series ids (sorted) of the metrics for a list of elements or a grid / voltage-level filter, from SQLite."""
    clauses = ['s.run_id=?', 'g.assessment_id=?', f's.metric_id IN ({",".join("?" * len(metrics))})']
    params = [RUN, ANALYSIS, *metrics]
    if elements:
        clauses.append('s.element_id IN (SELECT value FROM json_each(?))')
        params.append(json.dumps(elements))
    if grid:
        clauses.append('g.grid=?')
        params.append(grid)
    if kv is not None:
        clauses.append('g.nominal_kv=?')
        params.append(kv)
    found = [r[0] for r in sqlite().execute(
        'SELECT s.id FROM analysis_series s JOIN gl_elements g ON g.element_id=s.element_id WHERE '
        + ' AND '.join(clauses) + ' ORDER BY s.id', params)]
    if not found:
        raise HTTPException(404, 'The selection holds no series.')
    return found


# ---------------------------------------------------------------- response encoding

def to_json(meta, columns, columnar):
    if columnar:
        return orjson.dumps({'meta': meta, 'columns': {n: d for n, _t, d in columns}}, option=orjson.OPT_SERIALIZE_NUMPY)
    return json.dumps({'meta': meta, 'columns': {n: d for n, _t, d in columns}}, ensure_ascii=False,
                      allow_nan=False, separators=(',', ':')).encode()


DTYPE = {'f64': '<f8', 'i32': '<i4', 'i64': '<i8'}
CODE = {'f64': 'd', 'i32': 'i', 'i64': 'q'}
NAN = float('nan')


def to_binary(meta, columns, columnar):
    """GLB1 | u32 header length | JSON header | padding to 8 | column buffers, each padded to 8."""
    buffers, described = [], []
    for name, kind, data in columns:
        if kind == 'str':
            raw = orjson.dumps(data) if columnar else json.dumps(data, separators=(',', ':'), ensure_ascii=False).encode()
        elif columnar:
            raw = np.ascontiguousarray(data, dtype=DTYPE[kind]).tobytes()
        else:
            if kind == 'f64' and None in data:
                data = [NAN if v is None else v for v in data]
            raw = array.array(CODE[kind], data).tobytes()
        described.append({'name': name, 'type': kind, 'length': len(data), 'bytes': len(raw)})
        buffers.append(raw)
    header = json.dumps({'meta': meta, 'columns': described}, separators=(',', ':')).encode()
    out = [b'GLB1', struct.pack('<I', len(header)), header, b'\0' * (-(8 + len(header)) % 8)]
    for raw in buffers:
        out += [raw, b'\0' * (-len(raw) % 8)]
    return b''.join(out)


def respond(timer, meta, columns, fmt, impl, zipped=False):
    columnar = impl == 'columnar'
    body = to_binary(meta, columns, columnar) if fmt == 'binary' else to_json(meta, columns, columnar)
    timer.lap('serialize')
    headers = {'Access-Control-Allow-Origin': '*', 'Timing-Allow-Origin': '*',
               'Access-Control-Expose-Headers': 'Server-Timing, X-Raw-Bytes', 'X-Raw-Bytes': str(len(body))}
    if zipped:
        body = gzip.compress(body, compresslevel=6, mtime=0)
        headers['Content-Encoding'] = 'gzip'
        timer.lap('gzip')
    headers['Server-Timing'] = timer.header()
    return Response(body, media_type='application/octet-stream' if fmt == 'binary' else 'application/json', headers=headers)


FORMAT = Query('json', pattern='^(json|binary)$')
IMPL = Query('rows', pattern='^(rows|columnar)$')
METRIC = Query('P', pattern='^(P|Q|I|U|all)$')


def wanted(metric):
    return METRICS if metric == 'all' else [metric]


def check_time(t):
    if not START <= t <= END or (t - START) % 3600:
        raise HTTPException(422, 'Not a time of this year.')


# ---------------------------------------------------------------- routes

@app.get('/health')
def health():
    return Response(json.dumps({'ready': True, 'backend': 'python', 'startup_ms': STARTUP_MS, 'pid': os.getpid(),
                                'duckdb': duckdb.__version__}), media_type='application/json',
                    headers={'Access-Control-Allow-Origin': '*'})


@app.get('/info')
def info():
    return Response(json.dumps(MANIFEST), media_type='application/json', headers={'Access-Control-Allow-Origin': '*'})


@app.get('/map/svg')
def map_svg(gzip_: int = Query(0, alias='gzip')):
    timer = Timer()
    body = sqlite().execute('SELECT svg FROM bench_maps WHERE name=?', (MAP,)).fetchone()[0]
    timer.lap('db')
    headers = {'Access-Control-Allow-Origin': '*', 'Timing-Allow-Origin': '*',
               'Access-Control-Expose-Headers': 'Server-Timing, X-Raw-Bytes', 'X-Raw-Bytes': str(len(body))}
    if gzip_:
        body = gzip.compress(body, compresslevel=6, mtime=0)
        headers['Content-Encoding'] = 'gzip'
        timer.lap('gzip')
    headers['Server-Timing'] = timer.header()
    return Response(body, media_type='image/svg+xml', headers=headers)


@app.get('/map/mapping')
def map_mapping(format: str = FORMAT, impl: str = IMPL, gzip_: int = Query(0, alias='gzip')):
    """Every drawing object with its element and series ids, resolved from the database on each request."""
    timer = Timer()
    rows = sqlite().execute(
        'SELECT l.figma_id, g.element_id, g.grid, g.nominal_kv, g.class_name, p.id, q.id, i.id, u.id '
        'FROM map_element_links l JOIN gl_elements g ON g.assessment_id=? AND g.element_id=l.element_id '
        "JOIN analysis_series p ON p.run_id=? AND p.metric_id='P' AND p.element_id=g.element_id "
        "JOIN analysis_series q ON q.run_id=p.run_id AND q.metric_id='Q' AND q.element_id=g.element_id "
        "JOIN analysis_series i ON i.run_id=p.run_id AND i.metric_id='I' AND i.element_id=g.element_id "
        "JOIN analysis_series u ON u.run_id=p.run_id AND u.metric_id='U' AND u.element_id=g.element_id "
        'WHERE l.map_id=? ORDER BY g.element_id', (ANALYSIS, RUN, MAP)).fetchall()
    timer.lap('db')
    grids = sorted({r[2] for r in rows})
    classes = sorted({r[4] for r in rows})
    grid_at = {g: i for i, g in enumerate(grids)}
    class_at = {c: i for i, c in enumerate(classes)}
    columns = [('figma_id', 'str', [r[0] for r in rows]), ('element_id', 'str', [r[1] for r in rows]),
               ('grid', 'i32', [grid_at[r[2]] for r in rows]), ('kv', 'f64', [r[3] for r in rows]),
               ('class', 'i32', [class_at[r[4]] for r in rows])]
    columns += [(f's_{m}', 'i32', [r[5 + k] for r in rows]) for k, m in enumerate(METRICS)]
    if impl == 'columnar':
        columns = [(n, k, d if k == 'str' else np.array(d, dtype=DTYPE[k])) for n, k, d in columns]
    timer.lap('map')
    return respond(timer, {'grids': grids, 'classes': classes}, columns, format, impl, bool(gzip_))


def map_selection(metric, grid, kv):
    """(series ids, map positions of the selected elements or None for all)."""
    metrics = wanted(metric)
    if grid is None and kv is None:
        series = [s for m in metrics for s in INDEX.metric_series[METRICS.index(m)]]
        series.sort()
        return series, None
    series = resolve(metrics, grid=grid, kv=kv)
    first = INDEX.series_metric[series[0]]
    positions = sorted(INDEX.series_position[s] for s in series if INDEX.series_metric[s] == first)
    return series, positions


def scatter(metric, selected, hours, columnar, series, times, values):
    """Reorder query results into [hour][map order] arrays per metric (the ID mapping of a response)."""
    metrics = wanted(metric)
    size = len(INDEX.position) if selected is None else len(selected)
    if columnar:
        position = INDEX.np_position[series]
        if selected is not None:
            lookup = np.full(len(INDEX.position), -1, dtype=np.int64)
            lookup[selected] = np.arange(size)
            position = lookup[position]
        if times is not None:
            position = position + times * size
        metric_of = INDEX.np_metric[series]
        out = []
        for m in metrics:
            target = np.full(hours * size, np.nan)
            if len(metrics) == 1:
                target[position] = values
            else:
                chosen = metric_of == METRICS.index(m)
                target[position[chosen]] = values[chosen]
            out.append((m, 'f64', target))
        return out
    local = None if selected is None else {p: i for i, p in enumerate(selected)}
    targets = [None] * len(METRICS)
    for m in metrics:
        targets[METRICS.index(m)] = [None] * (hours * size)
    series_position, series_metric = INDEX.series_position, INDEX.series_metric
    if times is None:
        for sid, value in zip(series, values):
            at = series_position[sid]
            if local is not None:
                at = local[at]
            targets[series_metric[sid]][at] = value
    else:
        for sid, hour, value in zip(series, times, values):
            at = series_position[sid]
            if local is not None:
                at = local[at]
            targets[series_metric[sid]][hour * size + at] = value
    return [(m, 'f64', targets[METRICS.index(m)]) for m in metrics]


def index_column(selected, columnar):
    if selected is None:
        return []
    return [('index', 'i32', np.array(selected, dtype=np.int32) if columnar else selected)]


@app.get('/map/hour')
def map_hour(t: int, metric: str = METRIC, grid: str | None = None, kv: float | None = None,
             format: str = FORMAT, impl: str = IMPL, gzip_: int = Query(0, alias='gzip')):
    check_time(t)
    timer = Timer()
    columnar = impl == 'columnar'
    series, selected = map_selection(metric, grid, kv)
    timer.lap('ids')
    clause, params = where(series, None, None, t=t)
    result = run(sql('hour', clause), params, columnar)
    timer.lap('db')
    if columnar:
        ids, values = numpy_column(result, 0), numpy_column(result, 1)
    else:
        ids, values = [r[0] for r in result], [r[1] for r in result]
    out = scatter(metric, selected, 1, columnar, ids, None, values)
    timer.lap('map')
    count = len(INDEX.position) if selected is None else len(selected)
    return respond(timer, {'t': t, 'count': count}, index_column(selected, columnar) + out, format, impl, bool(gzip_))


@app.get('/map/block')
def map_block(t: int, hours: int = Query(24, ge=1, le=744), metric: str = METRIC, grid: str | None = None,
              kv: float | None = None, format: str = FORMAT, impl: str = IMPL, gzip_: int = Query(0, alias='gzip')):
    """Consecutive hours from t in one response (time-block and look-ahead loading)."""
    check_time(t)
    hours = min(hours, (END - t) // 3600 + 1)
    timer = Timer()
    columnar = impl == 'columnar'
    series, selected = map_selection(metric, grid, kv)
    timer.lap('ids')
    clause, params = where(series, t, t + 3600 * (hours - 1))
    result = run(sql('block', clause), params, columnar)
    timer.lap('db')
    if columnar:
        ids, values = numpy_column(result, 0), numpy_column(result, 2)
        times = (numpy_column(result, 1) - t) // 3600
    else:
        ids, values = [r[0] for r in result], [r[2] for r in result]
        times = [(r[1] - t) // 3600 for r in result]
    out = scatter(metric, selected, hours, columnar, ids, times, values)
    timer.lap('map')
    count = len(INDEX.position) if selected is None else len(selected)
    return respond(timer, {'t': t, 'hours': hours, 'count': count}, index_column(selected, columnar) + out,
                   format, impl, bool(gzip_))


@app.get('/series')
def series_route(element: str, metric: str = METRIC, start: int = START, end: int = END,
                 format: str = FORMAT, impl: str = IMPL, gzip_: int = Query(0, alias='gzip')):
    """The time series of one element (one metric or all four) over a window."""
    timer = Timer()
    columnar = impl == 'columnar'
    ids = resolve(wanted(metric), elements=[element])
    timer.lap('ids')
    clause, params = where(ids, start, end)
    result = run(sql('series', clause), params, columnar)
    timer.lap('db')
    count = len(ids)
    if columnar:
        rows = result.num_rows // count
        times = numpy_column(result, 1)[:rows]
        all_values = numpy_column(result, 2)
        columns = [('t', 'i64', times)]
        columns += [(METRICS[INDEX.series_metric[s]], 'f64', all_values[k * rows:(k + 1) * rows]) for k, s in enumerate(ids)]
    else:
        rows = len(result) // count
        columns = [('t', 'i64', [r[1] for r in result[:rows]])]
        columns += [(METRICS[INDEX.series_metric[s]], 'f64', [r[2] for r in result[k * rows:(k + 1) * rows]])
                    for k, s in enumerate(ids)]
    timer.lap('map')
    return respond(timer, {'element': element, 'start': start, 'end': end}, columns, format, impl, bool(gzip_))


# ---------------------------------------------------------------- analytics

def month_starts(unit):
    result = []
    year = 2025
    while year <= 2028:
        for month in ([1] if unit == 'year' else range(1, 13)):
            result.append(int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp()))
        year += 1
    return result


BOUNDS = {'month': month_starts('month'), 'year': month_starts('year')}
BUCKET_SQL = {'day': 't - t % 86400',
              'month': "CAST(epoch(date_trunc('month', make_timestamp(t * 1000000))) AS BIGINT)",
              'year': "CAST(epoch(date_trunc('year', make_timestamp(t * 1000000))) AS BIGINT)"}


def host_aggregate(result, bucket, columnar):
    if columnar:
        times, values = numpy_column(result, 0), numpy_column(result, 1)
        if bucket == 'day':
            keys = times - times % 86400
        else:
            bounds = np.array(BOUNDS[bucket])
            keys = bounds[np.searchsorted(bounds, times, side='right') - 1]
        unique, inverse = np.unique(keys, return_inverse=True)
        valid = ~np.isnan(values)
        index, data = inverse[valid], values[valid]
        n = np.bincount(index, minlength=len(unique))
        total = np.bincount(index, weights=data, minlength=len(unique))
        low = np.full(len(unique), np.inf)
        high = np.full(len(unique), -np.inf)
        np.minimum.at(low, index, data)
        np.maximum.at(high, index, data)
        empty = n == 0
        with np.errstate(invalid='ignore'):
            mean = total / n
        low[empty] = np.nan
        high[empty] = np.nan
        return unique, n, low, high, mean
    bounds = None if bucket == 'day' else BOUNDS[bucket]
    groups = {}
    for t, value in result:
        key = t - t % 86400 if bounds is None else bounds[bisect.bisect_right(bounds, t) - 1]
        group = groups.get(key)
        if group is None:
            group = groups[key] = [0, math.inf, -math.inf, 0.0]
        if value is not None:
            group[0] += 1
            if value < group[1]:
                group[1] = value
            if value > group[2]:
                group[2] = value
            group[3] += value
    keys = sorted(groups)
    return (keys, [groups[k][0] for k in keys], [groups[k][1] if groups[k][0] else None for k in keys],
            [groups[k][2] if groups[k][0] else None for k in keys],
            [groups[k][3] / groups[k][0] if groups[k][0] else None for k in keys])


def quantile_sorted(data, p):
    """Linear interpolation between order statistics, the definition of DuckDB's quantile_cont."""
    at = (len(data) - 1) * p
    low = math.floor(at)
    high = math.ceil(at)
    return data[low] + (data[high] - data[low]) * (at - low)


def host_stats(result, columnar):
    if columnar:
        values = numpy_column(result, 1)
        values = values[~np.isnan(values)]
        if not len(values):
            return [0] + [None] * 6
        q = np.quantile(values, [0.25, 0.5, 0.75])
        return [len(values), float(values.min()), float(values.max()), float(values.mean()), *map(float, q)]
    data = [v for _t, v in result if v is not None]
    if not data:
        return [0] + [None] * 6
    data.sort()
    return [len(data), data[0], data[-1], math.fsum(data) / len(data),
            quantile_sorted(data, 0.25), quantile_sorted(data, 0.5), quantile_sorted(data, 0.75)]


def host_bins(result, bins, columnar):
    """(bin, count, mean x, lo, hi, variance) of the occupied bins, as sql/bins.sql returns them."""
    if columnar:
        values = numpy_column(result, 1)
        values = values[~np.isnan(values)]
        if not len(values):
            return [], [], [], None, None, None
        low, high = float(values.min()), float(values.max())
        width = (high - low) / bins if high > low else 1.0
        index = np.minimum(bins - 1, np.floor((values - low) / width).astype(np.int64))
        n = np.bincount(index, minlength=bins)
        total = np.bincount(index, weights=values, minlength=bins)
        used = np.nonzero(n)[0]
        return used, n[used], total[used] / n[used], low, high, float(values.var())
    data = [v for _t, v in result if v is not None]
    if not data:
        return [], [], [], None, None, None
    low, high = min(data), max(data)
    width = (high - low) / bins if high > low else 1.0
    counts, totals = [0] * bins, [0.0] * bins
    last = bins - 1
    floor = math.floor
    for v in data:
        i = floor((v - low) / width)
        if i > last:
            i = last
        counts[i] += 1
        totals[i] += v
    mean = math.fsum(data) / len(data)
    variance = math.fsum((v - mean) * (v - mean) for v in data) / len(data)
    used = [i for i in range(bins) if counts[i]]
    return used, [counts[i] for i in used], [totals[i] / counts[i] for i in used], low, high, variance


KDE_POINTS = 128


def density_curve(centres, weights, n, low, high, variance, bins, columnar):
    """Gaussian kernel density (Scott bandwidth) at KDE_POINTS points from binned or raw values."""
    bandwidth = math.sqrt(variance or 0.0) * n ** -0.2
    if not bandwidth > 0:
        bandwidth = (high - low) / bins if high > low else 1.0
    first = low - 3 * bandwidth
    step = (high - low + 6 * bandwidth) / (KDE_POINTS - 1)
    scale = n * bandwidth * math.sqrt(2 * math.pi)
    if columnar:
        x = first + step * np.arange(KDE_POINTS)
        density = np.empty(KDE_POINTS)
        for i in range(KDE_POINTS):
            z = (x[i] - centres) / bandwidth
            k = np.exp(-0.5 * z * z)
            density[i] = (k.sum() if weights is None else float(weights @ k)) / scale
        return bandwidth, x, density
    x = [first + step * i for i in range(KDE_POINTS)]
    exp = math.exp
    density = []
    for point in x:
        total = 0.0
        if weights is None:
            for c in centres:
                z = (point - c) / bandwidth
                total += exp(-0.5 * z * z)
        else:
            for c, w in zip(centres, weights):
                z = (point - c) / bandwidth
                total += w * exp(-0.5 * z * z)
        density.append(total / scale)
    return bandwidth, x, density


PAIRS = ('pq', 'pi', 'pu', 'qi', 'qu', 'iu')
PAIR_AT = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))


def host_corr(result, columnar):
    """Contemporaneous Pearson correlations from values ordered by series (metric blocks of equal length)."""
    if columnar:
        values = numpy_column(result, 2)
        wide = values.reshape(4, -1)
        wide = wide[:, ~np.isnan(wide).any(axis=0)]
        matrix = np.corrcoef(wide)
        return wide.shape[1], [float(matrix[a, b]) for a, b in PAIR_AT]
    quarter = len(result) // 4
    columns = [[r[2] for r in result[k * quarter:(k + 1) * quarter]] for k in range(4)]
    complete = [row for row in zip(*columns) if None not in row]
    n = len(complete)
    columns = list(zip(*complete))
    means = [math.fsum(c) / n for c in columns]
    deviations = [[v - m for v in c] for c, m in zip(columns, means)]
    squares = [math.fsum(d * d for d in c) for c in deviations]
    return n, [math.fsum(a * b for a, b in zip(deviations[i], deviations[j])) / math.sqrt(squares[i] * squares[j])
               for i, j in PAIR_AT]


@app.get('/analytics/{kind}')
def analytics(kind: str, metric: str = Query('P', pattern='^(P|Q|I|U)$'), elements: str | None = None,
              grid: str | None = None, kv: float | None = None, start: int = START, end: int = END,
              bucket: str = Query('day', pattern='^(day|month|year)$'), bins: int = Query(50, ge=2, le=2048),
              compute: str = Query('sql', pattern='^(sql|host|exact)$'), format: str = FORMAT, impl: str = IMPL,
              gzip_: int = Query(0, alias='gzip')):
    if kind not in ('aggregate', 'stats', 'histogram', 'ecdf', 'kde', 'correlation') or (compute == 'exact' and kind != 'kde'):
        raise HTTPException(404, 'Unknown analysis.')
    timer = Timer()
    columnar = impl == 'columnar'
    chosen = elements.split(',') if elements else None
    ids = resolve(METRICS if kind == 'correlation' else [metric], chosen, grid, kv)
    timer.lap('ids')
    clause, params = where(ids, start, end)
    meta = {'kind': kind, 'series': len(ids)}

    def column(name, kind_, data):
        if columnar and kind_ != 'str' and not isinstance(data, np.ndarray):
            data = np.array([np.nan if v is None else v for v in data], dtype=DTYPE[kind_])
        return name, kind_, data

    def table(text):
        """The result of a SQL statistic as columns (lists or arrays)."""
        result = run(text, params, columnar)
        if columnar:
            return [numpy_column(result, i) for i in range(result.num_columns)]
        return [list(c) for c in zip(*result)]

    if kind == 'aggregate':
        if compute == 'sql':
            out = table(sql('aggregate', clause, BUCKET=BUCKET_SQL[bucket])) or [[]] * 5
            timer.lap('db')
        else:
            result = run(sql('values', clause), params, columnar)
            timer.lap('db')
            out = host_aggregate(result, bucket, columnar)
            timer.lap('compute')
        columns = [column(n, k, d) for (n, k), d in zip(
            (('bucket', 'i64'), ('n', 'i64'), ('min', 'f64'), ('max', 'f64'), ('mean', 'f64')), out)]
    elif kind == 'stats':
        if compute == 'sql':
            found = run(sql('stats', clause), params, False)[0]
            timer.lap('db')
        else:
            result = run(sql('values', clause), params, columnar)
            timer.lap('db')
            found = host_stats(result, columnar)
            timer.lap('compute')
        names = ('n', 'min', 'max', 'mean', 'q25', 'median', 'q75')
        columns = [column(n, 'i64' if n == 'n' else 'f64', [v]) for n, v in zip(names, found)]
    elif kind == 'correlation':
        if compute == 'sql':
            found = run(sql('corr', clause, N=COUNT), params, False)[0]
            timer.lap('db')
            pairs, r = found[0], list(found[1:])
        else:
            result = run(sql('series', clause), params, columnar)
            timer.lap('db')
            pairs, r = host_corr(result, columnar)
            timer.lap('compute')
        meta['pairs'] = pairs
        columns = [('pair', 'str', list(PAIRS)), column('r', 'f64', r)]
    else:
        count = 200 if kind == 'ecdf' else 512 if kind == 'kde' else bins
        if compute == 'exact':
            result = run(sql('values', clause), params, columnar)
            timer.lap('db')
            if columnar:
                data = numpy_column(result, 1)
                data = data[~np.isnan(data)]
                n, low, high, variance = len(data), float(data.min()), float(data.max()), float(data.var())
            else:
                data = [v for _t, v in result if v is not None]
                n, low, high = len(data), min(data), max(data)
                mean = math.fsum(data) / n
                variance = math.fsum((v - mean) ** 2 for v in data) / n
            bandwidth, x, density = density_curve(data, None, n, low, high, variance, count, columnar)
        else:
            if compute == 'sql':
                out = table(sql('bins', clause, BINS=count))
                timer.lap('db')
                if not out or not len(out[0]):
                    raise HTTPException(404, 'No valid values.')
                used, counts, centres = out[0], out[1], out[2]
                low, high, variance = float(out[3][0]), float(out[4][0]), float(out[5][0])
            else:
                result = run(sql('values', clause), params, columnar)
                timer.lap('db')
                used, counts, centres, low, high, variance = host_bins(result, count, columnar)
                if low is None:
                    raise HTTPException(404, 'No valid values.')
                timer.lap('compute')
            n = int(sum(counts)) if not columnar else int(counts.sum())
            if kind == 'kde':
                bandwidth, x, density = density_curve(centres, counts, n, low, high, variance, count, columnar)
        if kind == 'kde':
            meta.update(n=n, bandwidth=bandwidth)
            columns = [column('x', 'f64', x), column('density', 'f64', density)]
        elif kind == 'histogram':
            meta.update(lo=low, hi=high, bins=count)
            columns = [column('bin', 'i64', used), column('count', 'i64', counts)]
        else:
            width = (high - low) / count if high > low else 1.0
            if columnar:
                edges = low + (np.asarray(used) + 1) * width
                share = np.cumsum(counts) / n
            else:
                edges = [low + (b + 1) * width for b in used]
                share, running = [], 0
                for c in counts:
                    running += c
                    share.append(running / n)
            meta.update(n=n)
            columns = [column('x', 'f64', edges), column('p', 'f64', share)]
        timer.lap('compute')
    return respond(timer, meta, columns, format, impl, bool(gzip_))
