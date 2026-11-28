"""API measurements for benchmarks A and B (backend side).

Phases, each repeated in several rounds with alternating backend order, one server running at a time:
  startup      process start until /health answers, memory after start
  cold         first request after a restart of the server (the operating system's file cache stays warm)
  latency      one request at a time after a warm-up request
  concurrency  mixed custom charts, map hours and large blocks with several parallel connections
  settings     the same requests with one DuckDB thread and with the Parquet metadata cache (language-independent levers)

    .venv/bin/python bench/run_api.py                  # about 1-2 hours on the full dataset
    .venv/bin/python bench/run_api.py --rounds 1 --quick
"""

import argparse
import json
import os
import platform
import subprocess
import time

import psutil

import cases
from common import BACKENDS, MANIFEST, RESULTS, ROOT, base, loadgen, server

REPEATS = {'light': 34, 'medium': 5, 'heavy': 2}


def parse_timing(text):
    return {k: float(v) for k, v in (part.strip().split(';dur=') for part in text.split(',') if ';dur=' in part)}


class Output:
    def __init__(self, path):
        self.file = open(path, 'a', buffering=1)

    def write(self, **record):
        self.file.write(json.dumps(record, separators=(',', ':')) + '\n')


def measured(out, phase, backend, round_, case, variant, paths, requests, concurrency, sampler, warmup=0, **extra):
    url = base(backend)
    if warmup:
        loadgen(url, paths, warmup, 1)
    sampler.reset()
    report = loadgen(url, paths, requests, concurrency)
    usage = sampler.reading()
    samples = report['samples']
    parts = {}
    for sample in samples:
        for name, value in parse_timing(sample['timing']).items():
            parts.setdefault(name, []).append(value)
    out.write(phase=phase, backend=backend, round=round_, group=case[0], case=case[1], variant=variant,
              concurrency=concurrency, requests=len(samples), wall_ms=report['wall_ms'],
              ms=[round(s['ms'], 3) for s in samples], first_byte_ms=[round(s['first_byte_ms'], 3) for s in samples],
              bytes=[s['bytes'] for s in samples],
              server={k: [round(v, 3) for v in values] for k, values in parts.items()},
              cpu_s=usage['cpu_s'], peak_rss_mb=usage['peak_rss_mb'], **extra)


def variant_name(impl, fmt, compute):
    return '|'.join((impl, fmt, compute or '-'))


def latency(out, backend, round_, sampler, quick, selection=None, phase='latency', **extra):
    for case in cases.api_cases():
        if selection and case['name'] not in selection:
            continue
        count = REPEATS[case['weight']]
        if quick:
            count = max(2, count // 5)
        for impl, fmt, compute in cases.variants(case):
            paths = [cases.url(case, p, impl, fmt, compute) for p in case['paths']]
            measured(out, phase, backend, round_, (case['group'], case['name']), variant_name(impl, fmt, compute),
                     paths, count, 1, sampler, warmup=1, **extra)


COLD = ('4 metrics, 1 element, year', 'all elements, 1 metric, same hour', 'all elements, 4 metrics, 24 h block',
        'ID mapping (all elements)', 'min/max/mean/quartiles · 100 elements, year',
        'min/max/mean/quartiles · grid (20 %), year', 'kernel density (violin) · grid (20 %), month')


def cold(out, backend, round_):
    for case in cases.api_cases():
        if case['name'] not in COLD:
            continue
        for impl, fmt, compute in cases.variants(case):
            if compute == 'host' or (fmt == 'json' and 'binary' in case['formats']):
                continue
            with server(backend) as (_info, sampler):
                measured(out, 'cold', backend, round_, (case['group'], case['name']), variant_name(impl, fmt, compute),
                         [cases.url(case, case['paths'][0], impl, fmt, compute)], 1, 1, sampler)


def concurrent_jobs(impl):
    """(name, paths, requests, concurrency levels) for one implementation level."""
    suffix = lambda paths, fmt: [p + ('&' if '?' in p else '?') + f'impl={impl}&format={fmt}' for p in paths]
    one = cases.ONE
    return [
        ('custom charts, mixed', suffix(cases.chart_mix(), 'json'), 128, (1, 4, 8, 16, 32)),
        ('map hours, 1 metric (binary)', suffix([f'/map/hour?t={cases.NOON + k * 3600}&metric=P' for k in range(48)], 'binary'),
         192, (1, 4, 8, 16, 32)),
        ('large answers: 24 h block (binary)', suffix([f'/map/block?t={cases.NOON + k * 86400}&hours=24&metric=P' for k in range(8)], 'binary'),
         32, (1, 4, 8)),
        ('small answers: statistics of 1 element', suffix([f'/analytics/stats?elements={cases.element(k * 313)}' for k in range(64)], 'json'),
         256, (1, 8, 32)),
        ('4 metrics as 4 parallel requests', suffix([f'/series?element={one}&metric={m}' for m in 'PQIU'], 'binary'), 80, (4,)),
        ('4 metrics as 1 request', suffix([f'/series?element={one}&metric=all'], 'binary'), 20, (1,)),
    ]


def concurrency(out, backend, round_, sampler, quick):
    for impl in ('rows', 'columnar'):
        for name, paths, requests, levels in concurrent_jobs(impl):
            for level in levels:
                measured(out, 'concurrency', backend, round_, ('concurrency', name), f'{impl}|-|-', paths,
                         max(level * 2, requests // 4) if quick else requests, level, sampler, warmup=min(8, len(paths)))


SETTINGS = (('DuckDB default: preserve insertion order', {'BENCH_PRESERVE_ORDER': 'true'}),
            ('1 DuckDB thread', {'BENCH_THREADS': '1'}), ('Parquet metadata cache', {'BENCH_METADATA_CACHE': 'true'}))
SETTINGS_CASES = ('4 metrics, 1 element, year', 'all elements, 1 metric, same hour', 'all elements, 1 metric, random hours',
                  'min/max/mean/quartiles · 100 elements, year', 'min/max/mean/quartiles · grid (20 %), month',
                  'kernel density (violin) · grid (20 %), year', 'P/Q/I/U correlation · 100 elements, year',
                  'all elements, 4 metrics, 24 h block')


def environment():
    versions = {'macos': platform.mac_ver()[0], 'cpu': subprocess.run(['sysctl', '-n', 'machdep.cpu.brand_string'], capture_output=True, text=True).stdout.strip() or platform.processor(),
                'cores': psutil.cpu_count(), 'memory_gb': round(psutil.virtual_memory().total / 2**30), 'python': platform.python_version()}
    rustc = ROOT / '.toolchain/cargo/bin/rustc'
    if rustc.exists():
        env = {**os.environ, 'RUSTUP_HOME': str(ROOT / '.toolchain/rustup'), 'CARGO_HOME': str(ROOT / '.toolchain/cargo')}
        versions['rustc'] = subprocess.run([str(rustc), '--version'], capture_output=True, text=True, env=env).stdout.strip()
    versions['loadavg_at_start'] = os.getloadavg()
    versions['dataset'] = MANIFEST
    versions['power'] = subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True).stdout.strip()
    return versions


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--phases', default='startup,cold,latency,concurrency,settings')
    parser.add_argument('--out', default=str(RESULTS / 'api.jsonl'))
    args = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)
    phases = args.phases.split(',')
    out = Output(args.out)
    out.write(phase='environment', **environment())
    started = time.time()
    log = lambda text: print(f'[{(time.time() - started) / 60:6.1f} min] {text}', flush=True)
    for round_ in range(1, args.rounds + 1):
        order = BACKENDS if round_ % 2 else BACKENDS[::-1]
        if 'startup' in phases:
            for attempt in range(5):
                for backend in order:
                    with server(backend) as (info, _s):
                        time.sleep(0.3)
                        out.write(phase='startup', round=round_, **{**info, 'backend': backend})
            log(f'round {round_}: startup done')
        if 'cold' in phases:
            for backend in order:
                cold(out, backend, round_)
                log(f'round {round_}: cold {backend} done')
        for backend in order:
            if 'latency' in phases:
                with server(backend) as (_i, sampler):
                    latency(out, backend, round_, sampler, args.quick)
                log(f'round {round_}: latency {backend} done')
            if 'concurrency' in phases and round_ <= 2:
                with server(backend) as (_i, sampler):
                    concurrency(out, backend, round_, sampler, args.quick)
                log(f'round {round_}: concurrency {backend} done')
        if 'concurrency' in phases and round_ <= 2:
            with server('python-4w') as (_i, sampler):
                time.sleep(8)  # the other worker processes finish their start
                concurrency(out, 'python-4w', round_, sampler, args.quick)
            log(f'round {round_}: concurrency python with 4 worker processes done')
        if 'settings' in phases and round_ <= 2:
            for label, env in SETTINGS:
                for backend in order:
                    with server(backend, env) as (_i, sampler):
                        latency(out, backend, round_, sampler, args.quick, selection=SETTINGS_CASES, phase='settings', setting=label)
                log(f'round {round_}: setting "{label}" done')
    log('finished')


if __name__ == '__main__':
    main()
