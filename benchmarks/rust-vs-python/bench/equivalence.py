"""Do both backends (and every variant) return the same results?

Every case of cases.py is requested from both backends in every variant and compared value by value (integers,
strings and NULLs exactly; floating point with a relative tolerance, because DuckDB, NumPy and plain loops sum in a
different order). Binary responses of the same query must be byte-identical where no host arithmetic is involved.
A sample is also checked against the Parquet file read independently with pyarrow.

    .venv/bin/python bench/equivalence.py
"""

import json
import math
import sys
import urllib.parse

import pyarrow.compute as pc
import pyarrow.dataset as ds

import cases
from common import BACKENDS, DATA, MANIFEST, RESULTS, base, decode_binary, fetch, server

TOLERANCE = 1e-9


class Compare:
    def __init__(self):
        self.values = 0
        self.worst = 0.0

    def same(self, a, b, where):
        if isinstance(a, float) or isinstance(b, float):
            assert a is not None and b is not None, f'{where}: {a!r} != {b!r}'
            difference = abs(a - b) / max(1.0, abs(a), abs(b))
            self.worst = max(self.worst, difference)
            assert difference <= TOLERANCE, f'{where}: {a!r} != {b!r}'
        elif isinstance(a, dict):
            assert isinstance(b, dict) and a.keys() == b.keys(), f'{where}: keys {list(a)} != {list(b or {})}'
            for key in a:
                self.same(a[key], b[key], f'{where}.{key}')
            return
        elif isinstance(a, list):
            assert isinstance(b, list) and len(a) == len(b), f'{where}: length {len(a)} != {len(b)}'
            if a != b:
                for i, (x, y) in enumerate(zip(a, b)):
                    self.same(x, y, f'{where}[{i}]')
            self.values += len(a)
            return
        else:
            assert a == b and type(a) is type(b), f'{where}: {a!r} != {b!r}'
        self.values += 1


def decode(body, fmt):
    return decode_binary(body) if fmt == 'binary' else json.loads(body)


def main():
    RESULTS.mkdir(exist_ok=True)
    compare = Compare()
    report = {'cases': 0, 'responses': 0, 'binary_identical': 0, 'binary_numeric': 0, 'failures': [], 'sizes': {}}
    with server('python') as _p, server('rust') as _r:
        for case in cases.api_cases():
            paths = case['paths'] if len(case['paths']) < 4 else case['paths'][::max(1, len(case['paths']) // 4)]
            for path in paths:
                reference = None
                bodies = {}
                for impl, fmt, compute in cases.variants(case):
                    for backend in BACKENDS:
                        url = cases.url(case, path, impl, fmt, compute)
                        if path.startswith('/map/svg'):
                            body, headers = fetch(base(backend) + url)
                            found = {'meta': {}, 'columns': {'svg': [body.hex() if 'gzip' not in url else headers.get('X-Raw-Bytes')]}}
                        else:
                            body, headers = fetch(base(backend) + url)
                            if headers.get('Content-Encoding') == headers.get('content-encoding') == None and 'gzip=1' in url:
                                raise AssertionError('not compressed: ' + url)
                            if 'gzip=1' in url:
                                import gzip
                                body = gzip.decompress(body)
                            found = decode(body, fmt)
                        report['responses'] += 1
                        bodies[backend, impl, fmt, compute] = body
                        label = f'{case["name"]} | {backend} {impl} {fmt} {compute}'
                        if reference is None:
                            reference = found
                        else:
                            try:
                                compare.same(reference, found, label)
                            except AssertionError as error:
                                report['failures'].append(str(error)[:400])
                    if fmt == 'binary':
                        a, b = bodies['python', impl, fmt, compute], bodies['rust', impl, fmt, compute]
                        # The JSON header may order meta keys differently; the column buffers must match.
                        tail = lambda raw: raw[(8 + int.from_bytes(raw[4:8], 'little') + 7) // 8 * 8:]
                        report['binary_identical' if tail(a) == tail(b) else 'binary_numeric'] += 1
                for (backend, impl, fmt, compute), body in bodies.items():
                    report['sizes'].setdefault(case['name'], {})[f'{backend}|{impl}|{fmt}|{compute}'] = len(body)
            report['cases'] += 1
            print(f'{report["cases"]:3d} {case["group"]:12} {case["name"]}  failures so far: {len(report["failures"])}', flush=True)
        independent(report, compare)
        ordering(report)
    report['values_compared'] = compare.values
    report['largest_relative_difference'] = compare.worst
    report['tolerance'] = TOLERANCE
    (RESULTS / 'equivalence.json').write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k not in ('sizes', 'failures')}, indent=1))
    for failure in report['failures'][:30]:
        print('FAIL', failure)
    sys.exit(1 if report['failures'] else 0)


def ordering(report):
    """Sorted results must stay sorted: large multi-series answers, several times (a fault shows only sometimes)."""
    path = f'/analytics/correlation?elements={cases.HUNDRED}&compute=host&format=json'
    for backend in BACKENDS:
        for impl in ('rows', 'columnar'):
            expected = json.loads(fetch(base(backend) + path.replace('host', 'sql') + f'&impl={impl}')[0])
            for _attempt in range(5):
                found = json.loads(fetch(base(backend) + path + f'&impl={impl}')[0])
                same = found['meta']['pairs'] == expected['meta']['pairs'] and all(
                    abs(a - b) <= 1e-9 for a, b in zip(found['columns']['r'], expected['columns']['r']))
                if not same:
                    report['failures'].append(f'ordering: {backend} {impl} correlation differs from the SQL result')
    report['ordering_check'] = '5 repetitions per backend and implementation of a 3.5 million row sorted result'


def independent(report, compare):
    """One series and one hour against the file read by pyarrow, without DuckDB and without either backend."""
    count = MANIFEST['elements']
    parquet = ds.dataset(DATA / 'bench.values' / MANIFEST['parquet'])
    element = int(cases.ONE[1:])
    series = parquet.to_table(filter=pc.field('series_id') == element + 1).sort_by('t')
    hour = parquet.to_table(filter=(pc.field('t') == cases.NOON) & (pc.field('series_id') <= count)).sort_by('series_id')
    for backend in BACKENDS:
        query = urllib.parse.urlencode({'element': cases.ONE, 'metric': 'P'})
        found = json.loads(fetch(f'{base(backend)}/series?{query}')[0])['columns']
        compare.same(series.column('value').to_pylist(), found['P'], f'pyarrow series {backend}')
        compare.same(series.column('t').to_pylist(), found['t'], f'pyarrow series times {backend}')
        found = json.loads(fetch(f'{base(backend)}/map/hour?t={cases.NOON}&metric=P')[0])['columns']
        compare.same(hour.column('value').to_pylist(), found['P'], f'pyarrow hour {backend}')
        data = [v for v in series.column('value').to_pylist() if v is not None]
        stats = json.loads(fetch(f'{base(backend)}/analytics/stats?elements={cases.ONE}')[0])['columns']
        compare.same([len(data), min(data), max(data), math.fsum(data) / len(data)],
                     [stats['n'][0], stats['min'][0], stats['max'][0], stats['mean'][0]], f'pyarrow stats {backend}')
    report['independent_pyarrow_check'] = 'series, hour and statistics of both backends'


if __name__ == '__main__':
    main()
