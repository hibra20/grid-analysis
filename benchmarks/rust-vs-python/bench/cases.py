"""The measured requests. One definition for both backends: only the base address differs."""

from common import MANIFEST

N, HOURS, START = MANIFEST['elements'], MANIFEST['hours'], MANIFEST['start']
END = START + 3600 * (HOURS - 1)
DAY, MONTH = 86400, 30 * 86400
JUNE = START + 151 * DAY if HOURS >= 8760 else START
NOON = START + (180 * 24 + 12) * 3600 if HOURS >= 8760 else START + 36 * 3600

element = lambda i: f'e{i % N:06d}'
ONE = element(12345)
HUNDRED = ','.join(element(i * max(1, N // 100) + 7) for i in range(min(100, N)))


def window(seconds):
    if seconds is None or JUNE + seconds > END:
        return ''
    return f'&start={JUNE}&end={JUNE + seconds - 3600}'


# scope name -> (query, rough number of values per metric)
SCOPES = {
    '1 element, year': (f'elements={ONE}', HOURS),
    '100 elements, year': (f'elements={HUNDRED}', 100 * HOURS),
    'grid (20 %), month': ('grid=North' + window(MONTH), N // 5 * min(720, HOURS)),
    'grid (20 %), year': ('grid=North', N // 5 * HOURS),
    'all elements, 24 h': ('metric=P' + window(DAY), N * 24),
}
HOST_LIMIT = 8_000_000  # values: larger selections are computed in DuckDB only (plain Python needs > 10 GB there)


def case(group, name, paths, impls=('rows', 'columnar'), formats=('json', 'binary'), computes=('',), weight='light'):
    return {'group': group, 'name': name, 'paths': paths if isinstance(paths, list) else [paths], 'impls': impls,
            'formats': formats, 'computes': computes, 'weight': weight}


def api_cases():
    cases = []
    add = cases.append
    # series
    add(case('series', '1 metric, 1 element, year', f'/series?element={ONE}&metric=P'))
    add(case('series', '4 metrics, 1 element, year', f'/series?element={ONE}&metric=all'))
    add(case('series', '4 metrics, 1 element, 24 h', f'/series?element={ONE}&metric=all{window(DAY)}'))
    add(case('series', '4 metrics, 1 element, month', f'/series?element={ONE}&metric=all{window(MONTH)}'))
    add(case('series', '4 metrics, changing element, year',
             [f'/series?element={element(i * 997 + 3)}&metric=all' for i in range(50)]))
    # one time, all elements
    hours = [NOON + k * 3600 for k in range(24)]
    jumps = [START + ((k * 1_000_003) % HOURS) * 3600 for k in range(60)]
    add(case('hour', 'all elements, 1 metric, same hour', f'/map/hour?t={NOON}&metric=P'))
    add(case('hour', 'all elements, 4 metrics, same hour', f'/map/hour?t={NOON}&metric=all', weight='medium'))
    add(case('hour', 'all elements, 1 metric, consecutive hours', [f'/map/hour?t={t}&metric=P' for t in hours]))
    add(case('hour', 'all elements, 1 metric, random hours', [f'/map/hour?t={t}&metric=P' for t in jumps]))
    add(case('hour', 'metric switching P/Q/I/U', [f'/map/hour?t={NOON}&metric={m}' for m in 'PQIU']))
    add(case('filter', 'grid filter (20 %), 1 metric', f'/map/hour?t={NOON}&metric=P&grid=North'))
    add(case('filter', 'voltage filter (25 %), 4 metrics', f'/map/hour?t={NOON}&metric=all&kv=110'))
    add(case('filter', 'grid + voltage filter (5 %), 1 metric', f'/map/hour?t={NOON}&metric=P&grid=East&kv=220'))
    add(case('filter', 'changing grid/voltage filter and hour',
             [f'/map/hour?t={NOON + k * 3600}&metric={"PQIU"[k % 4]}&grid={MANIFEST["grids"][k % 5]}'
              f'&kv={int(MANIFEST["voltages"][(k // 2) % 4])}' for k in range(40)]))
    # blocks
    add(case('block', 'all elements, 1 metric, 24 h block', f'/map/block?t={NOON}&hours=24&metric=P', weight='medium'))
    add(case('block', 'all elements, 4 metrics, 24 h block', f'/map/block?t={NOON}&hours=24&metric=all', weight='heavy'))
    add(case('block', 'all elements, 1 metric, 168 h block', f'/map/block?t={START + 24 * 7 * 20 * 3600 if HOURS >= 8760 else START}&hours=168&metric=P', weight='heavy'))
    # map assets
    add(case('map', 'SVG drawing', '/map/svg?', impls=('rows',), formats=('json',)))
    add(case('map', 'SVG drawing, gzip', '/map/svg?gzip=1', impls=('rows',), formats=('json',), weight='medium'))
    add(case('map', 'ID mapping (all elements)', '/map/mapping?', weight='medium'))
    add(case('gzip', 'all elements, 1 metric, hour, gzip', f'/map/hour?t={NOON}&metric=P&gzip=1'))
    add(case('gzip', '4 metrics, 1 element, year, gzip', f'/series?element={ONE}&metric=all&gzip=1'))
    # statistics
    for scope, (query, size) in SCOPES.items():
        weight = 'light' if size <= 10_000 else 'medium' if size <= 1_500_000 else 'heavy'
        computes = ('sql', 'host') if size <= HOST_LIMIT else ('sql',)
        for bucket in ('day', 'month', 'year'):
            if bucket != 'day' and scope != '100 elements, year':
                continue
            add(case('aggregate', f'{bucket} aggregation · {scope}', f'/analytics/aggregate?{query}&bucket={bucket}',
                     computes=computes, formats=('json',), weight=weight))
        for kind, title in (('stats', 'min/max/mean/quartiles'), ('histogram', 'histogram'),
                            ('ecdf', 'cumulative distribution'), ('kde', 'kernel density (violin)')):
            add(case('statistics', f'{title} · {scope}', f'/analytics/{kind}?{query}', computes=computes,
                     formats=('json',), weight=weight))
        if size * 4 <= HOST_LIMIT * 4 and scope != 'all elements, 24 h':
            add(case('correlation', f'P/Q/I/U correlation · {scope}',
                     f'/analytics/correlation?{query.replace("metric=P", "")}', computes=computes, formats=('json',), weight=weight))
    add(case('statistics', 'kernel density from raw values (exact) · 1 element, year',
             f'/analytics/kde?elements={ONE}', computes=('exact',), formats=('json',), weight='medium'))
    return cases


def url(case_, path, impl, fmt, compute):
    extra = f'impl={impl}&format={fmt}' + (f'&compute={compute}' if compute else '')
    return path + ('' if path.endswith('?') else '&' if '?' in path else '?') + extra


def variants(case_):
    for impl in case_['impls']:
        for fmt in case_['formats']:
            for compute in case_['computes']:
                yield impl, fmt, compute


# The charts a dashboard asks for at the same time (concurrency scenarios).
def chart_mix():
    paths = []
    for k, grid in enumerate(MANIFEST['grids'][:4]):
        chosen = ','.join(element(k * 1009 + i * 211) for i in range(20))
        paths += [f'/series?element={element(k * 4001 + 11)}&metric=all',
                  f'/analytics/histogram?elements={chosen}',
                  f'/analytics/aggregate?elements={chosen}&bucket=day',
                  f'/analytics/kde?elements={chosen}&metric=U',
                  f'/analytics/stats?grid={grid}{window(DAY)}&metric=I',
                  f'/analytics/correlation?elements={element(k * 3001 + 5)}',
                  f'/analytics/ecdf?elements={chosen}&metric=Q',
                  f'/map/hour?t={NOON + k * 3600}&metric=P&grid={grid}']
    return paths
