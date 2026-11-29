"""Measure complete local HTTP responses, payload bytes and parallel map requests.

The server must use an isolated database copy. This client does not change stored data.
Each case has one first request, then repeated warm requests. Cache state is not reset between cases.
"""

import argparse
import gzip
import json
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def sample(base, path):
    began = time.perf_counter()
    with urlopen(Request(base + path, headers={'Accept-Encoding': 'gzip'}), timeout=120) as response:
        body = response.read()
        elapsed = time.perf_counter() - began
        encoding = response.headers.get('Content-Encoding')
        timing = response.headers.get('Server-Timing')
    started = time.perf_counter()
    decoded = gzip.decompress(body) if encoding == 'gzip' else body
    return {'seconds': elapsed, 'wire_bytes': len(body), 'decoded_bytes': len(decoded),
                'decompress_s': time.perf_counter()-started, 'server_timing': timing}


def summarize(rows):
    ordered = sorted(row['seconds'] for row in rows)
    return {'samples': rows, 'p50_s': statistics.median(ordered),
                'p95_s': ordered[max(0, math.ceil(.95*len(ordered))-1)],
                'p99_s': ordered[max(0, math.ceil(.99*len(ordered))-1)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://127.0.0.1:8873')
    parser.add_argument('--map', required=True)
    parser.add_argument('--scenario', required=True)
    parser.add_argument('--time', required=True, type=int)
    parser.add_argument('--samples', type=int, default=20)
    parser.add_argument('--parallel', type=int, default=4)
    parser.add_argument('--conditions', default='background load and OS file cache uncontrolled')
    parser.add_argument('--server-code-sha256', default=None, help='hash of the actual server source snapshot, when known')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if not 1 <= args.samples <= 1000 or not 1 <= args.parallel <= 32:
        parser.error('samples must be 1..1000 and parallel must be 1..32')
    root = '/api/simulation/maps/' + quote(args.map, safe='')
    query = {'scenario': args.scenario, 't': args.time}
    paths = {'json_hour': root + '/values?' + urlencode({**query, 'display': 'true'})}
    paths.update({f'block_{steps}': root + '/block?' + urlencode({**query, 'steps': steps}) for steps in (1, 6, 12, 24)})
    report = {'recorded_at_utc': datetime.now(UTC).isoformat(),
                  'server_code_sha256': args.server_code_sha256, 'background_conditions': args.conditions,
                  'mode': 'local HTTP including body read; gzip decompression separate; no browser or rendering',
                  'conditions': 'server caches shared between cases; first means first in this client case, not guaranteed cold',
                  'native_equality': 'JSON map display rounds values; do not infer numerical equality or per-value speedup',
                  'map': args.map, 'scenario': args.scenario, 't': args.time, 'cases': {}}
    for name, path in paths.items():
        first = sample(args.base, path)
        warm = [sample(args.base, path) for _ in range(args.samples)]
        began = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            parallel = list(pool.map(lambda _, path=path: sample(args.base, path), range(args.samples)))
        elapsed = time.perf_counter() - began
        report['cases'][name] = {'first': first, 'warm': summarize(warm), 'parallel': summarize(parallel),
                                    'workers': args.parallel, 'parallel_wall_s': elapsed, 'requests_per_second': args.samples/elapsed}
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + '\n')
        print(name, report['cases'][name]['warm']['p50_s'], flush=True)


if __name__ == '__main__':
    main()
