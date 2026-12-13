"""Measure the requests behind the three dashboard pages against a running server (loopback HTTP, gzip, JSON).

    backend/.venv/bin/python scripts/benchmark_pages.py --base-url http://127.0.0.1:8768 --out report.json

Every request runs once cold (the first call after the server started, or after the cache entry expired) and then
`--repeats` times warm. The report keeps every sample; it measures the server and transfer, not browser rendering.
"""

import argparse
import gzip
import json
import statistics
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base-url', default='http://127.0.0.1:8768')
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--out', type=Path, default=None)
    args = parser.parse_args()
    base = args.base_url.rstrip('/') + '/api/simulation/'

    def get(route, params=None):
        url = base + route + ('?' + urlencode(params, doseq=True) if params else '')
        started = time.perf_counter()
        with urlopen(Request(url, headers={'Accept-Encoding': 'gzip'}), timeout=300) as response:
            wire = response.read()
            body = gzip.decompress(wire) if response.headers.get('Content-Encoding') == 'gzip' else wire
        data = json.loads(body) if body[:1] in (b'{', b'[') else None
        return data, (time.perf_counter() - started) * 1000, len(wire)

    index, *_ = get('across-scenarios/index')
    scenarios = [s['id'] for s in index['scenarios']]
    first = scenarios[0]
    times, *_ = get(f'scenarios/{first}/times')
    t = times['critical'][0]
    sweeps, *_ = get('gridlens/sweeps')
    timeline, *_ = get('network/timeline', {'metric': 'loading', 'compact': 'true'})
    maps, *_ = get('maps')
    map_name = maps['maps'][0]['name'] if maps.get('maps') else None
    analysis = timeline['analysis']
    xgrid = json.dumps(['North'])

    def cells(**params):
        """The values of every scenario: the route takes at most 50 ids, and answers null for one it does not have."""
        ms = size = 0
        for start in range(0, len(scenarios), 50):
            data, took, wire = get('across-scenarios/cells', {'ids': scenarios[start:start + 50], **params})
            missing = [i for i, part in data['cells'].items() if part is None]
            if missing:
                raise ValueError(f'no values for {len(missing)} scenario(s): {missing[0]}')
            ms, size = ms + took, size + wire
        return None, ms, size

    requests = {
        # Evaluation page
        'evaluation: scenario index': lambda: get('across-scenarios/index'),
        'evaluation: cells of every scenario': cells,
        'evaluation: distribution': lambda: get('across-scenarios/distribution'),
        'evaluation: distribution without North': lambda: get('across-scenarios/distribution', {'xgrid': xgrid}),
        'evaluation: time course (year)': lambda: get(f'scenarios/{first}/times'),
        'evaluation: network at a time (page)': lambda: get(f'scenarios/{first}/snapshot', {'t': t, 'limit': 50}),
        'evaluation: network at a time (all rows)': lambda: get(f'scenarios/{first}/snapshot', {'t': t, 'limit': 100000}),
        'evaluation: areas': lambda: get(f'scenarios/{first}/areas'),
        'evaluation: outage management poll': lambda: get('outage-management'),
        # Charts page
        'charts: n-1 sweeps index': lambda: get('gridlens/sweeps'),
        "charts: n-1 pairs (n-1)'": lambda: get(f"scenarios/{first}/n1-pairs", {'kind': "(n-1)'", 'limit': 12}),
        # Network map page
        'map: timeline (year)': lambda: get('network/timeline', {'metric': 'loading', 'compact': 'true'}),
        'map: hour, all scenarios': lambda: get('network/at-time', {'analysis': analysis, 't': t}),
        # Global filters (grid scope, time range, resolution) on the evaluation and map pages
        'evaluation: time course without North': lambda: get(f'scenarios/{first}/times', {'xgrid': xgrid}),
        'evaluation: cells, one month': lambda: cells(start=t - 15 * 86400, end=t + 15 * 86400),
        'evaluation: redispatch comparison': lambda: get('redispatch/comparison'),
        'evaluation: redispatch comparison without North': lambda: get('redispatch/comparison', {'xgrid': xgrid}),
        'map: timeline without North': lambda: get('network/timeline', {'metric': 'loading', 'compact': 'true', 'xgrid': xgrid}),
        'map: hour without North': lambda: get('network/at-time', {'analysis': analysis, 't': t, 'xgrid': xgrid}),
    }
    if map_name:
        requests['map: values of one hour'] = lambda: get(f'maps/{map_name}/values', {'scenario': first, 't': t, 'display': 'true'})
    report = {'base_url': args.base_url, 'scenarios': len(scenarios), 'n1_sweeps': sum(len(s.get('sweeps', [])) for s in sweeps.get('scenarios', [])),
              'requests': {}}
    for name, call in requests.items():
        try:
            _data, cold, size = call()
            warm = [call()[1] for _ in range(args.repeats)]
        except Exception as exc:  # report and continue: one failing route must not hide the others
            report['requests'][name] = {'error': str(exc)[:200]}
            print(f'{name:45} ERROR {exc}')
            continue
        entry = {'cold_ms': round(cold, 1), 'warm_median_ms': round(statistics.median(warm), 1),
                 'warm_max_ms': round(max(warm), 1), 'wire_bytes': size}
        report['requests'][name] = entry
        print(f"{name:45} cold {entry['cold_ms']:8.1f} ms  warm {entry['warm_median_ms']:8.1f} ms  {size / 1e3:9.1f} kB", flush=True)
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + '\n')
        print('Report:', args.out)


if __name__ == '__main__':
    main()
