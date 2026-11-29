"""Measure production readers on an isolated SQLite snapshot and immutable value files.

    backend/.venv/bin/python benchmarks/production/run.py --database <file> --work <new directory> --out <report.json>

First calls use fresh processes; repeats in each process reuse application caches. The OS file cache is not cleared.
No network or browser rendering is included. Timeouts and failures remain in the raw report.
"""

import argparse
import hashlib
import json
import os
import platform
import resource
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))


def child(database, case, repeats):
    snapshot_backend = database.parent / 'backend'
    if snapshot_backend.is_dir():
        sys.path.insert(0, str(snapshot_backend))
    from app.simulation import (
        chart_analysis,
        chart_comparison,
        chart_statistics,
        maps,
        settings,
    )
    from app.simulation.chart_data import ChartQuery, analytical_data
    from app.simulation.store import ScenarioStore
    settings.ANALYSIS_DB_PATH = str(database)
    store = ScenarioStore(str(database))
    try:
        scenario = store.db.execute('SELECT id FROM pf_scenarios ORDER BY id LIMIT 1').fetchone()[0]
        run = store.db.execute("SELECT run_id FROM pf_scenario_runs WHERE scenario_id=? AND kind='OUTAGE'", (scenario,)).fetchone()[0]
        stamps = [r[0] for r in store.db.execute('SELECT t FROM pf_run_times WHERE run_id=? ORDER BY t LIMIT 24', (run,))]
        q = ChartQuery(kind='contingency', scenarios=[] if case.endswith('_all') else [scenario])
        case = case.removesuffix('_all')
        name = maps.available()[0]['name'] if maps.available() else None
        measurements = []
        for _ in range(repeats):
            start, cpu = time.perf_counter(), time.process_time()
            try:
                if case == 'map_hours':
                    if name is None:
                        raise ValueError('No map available')
                    result = [maps.values(store, name, scenario, t, display=True) for t in stamps]
                elif case == 'coverage':
                    with analytical_data(store, q) as (con, context):
                        result = chart_statistics.coverage(con)
                elif case == 'panels':
                    with analytical_data(store, q) as (con, context):
                        result = chart_comparison.contingency(store, con, q, context)
                elif case in {'chart','histogram'}:
                    if case == 'histogram':
                        q = q.model_copy(update={'kind':'histogram','group_by':'scenario'})
                    result = chart_analysis.calculate(store, q)
                elif case.startswith('block_'):
                    result = maps.block(store, name, scenario, stamps[0], steps=int(case.split('_')[1]))
                    result = {'bytes': len(result[0]), 'digest': hashlib.sha256(result[0]).hexdigest()}
                else:
                    raise ValueError(case)
                elapsed, cpu_s = time.perf_counter()-start, time.process_time()-cpu
                encoded = json.dumps(result, sort_keys=True, default=str).encode()
                measurements.append({'seconds': elapsed, 'cpu_seconds': cpu_s, 'json_bytes': len(encoded),
                                         'digest': hashlib.sha256(encoded).hexdigest()})
            except Exception as error:  # noqa: BLE001 -- retain every measured reader failure in the report
                measurements.append({'seconds': time.perf_counter()-start, 'error': f'{type(error).__name__}: {str(error).splitlines()[0]}'})
                break
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            print(json.dumps({'partial_samples': measurements, 'peak_rss_bytes': peak if sys.platform=='darwin' else peak*1024}),flush=True)
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(json.dumps({'samples': measurements, 'peak_rss_bytes': peak if sys.platform == 'darwin' else peak*1024}))
    finally:
        store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--cases', nargs='+', default=['map_hours', 'coverage', 'panels', 'chart'])
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=90)
    parser.add_argument('--backend', type=Path, default=ROOT / 'backend', help='backend source directory to snapshot')
    parser.add_argument('--index', action='store_true', help='add the comparison index to the isolated copy')
    parser.add_argument('--conditions', default='background load not controlled', help='record concurrent load and exclusions')
    args = parser.parse_args()
    if not (1 <= args.rounds <= 100 and 1 <= args.repeats <= 100):
        parser.error('rounds and repeats must be between 1 and 100')
    args.work.mkdir(parents=True, exist_ok=False)
    source = args.database.resolve()
    target = args.work / source.name
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as db, closing(sqlite3.connect(target)) as dest:
        db.backup(dest)
        if args.index:
            dest.execute('CREATE INDEX IF NOT EXISTS gl_columns_element ON gl_columns(result_id,element_id,metric,column_id)')
            dest.commit()
    shutil.copytree(args.backend / 'app', args.work / 'backend/app', ignore=shutil.ignore_patterns('__pycache__'))
    for sibling in (source.with_name(source.stem+'.values'), source.parent / 'maps'):
        if sibling.is_dir():
            (args.work / sibling.name).symlink_to(sibling, target_is_directory=True)
    import duckdb
    import pyarrow
    report = {'database': source.name, 'conditions': args.conditions,
                  'mode': 'production readers; SQLite snapshot; fresh processes and warm repeats; OS cache uncontrolled; no HTTP/browser',
                  'environment': {'platform': platform.platform(), 'python': sys.version, 'duckdb': duckdb.__version__,
                                   'pyarrow': pyarrow.__version__, 'sqlite': sqlite3.sqlite_version, 'cpus': os.cpu_count()},
                  'sqlite_bytes': target.stat().st_size, 'index_added_to_copy': args.index,
                  'code_sha256': hashlib.sha256(b''.join(p.read_bytes() for p in sorted((args.work/'backend/app').rglob('*.py')))).hexdigest(),
                  'measurements': {}}
    for case in args.cases:
        runs = []
        for _ in range(args.rounds):
            try:
                done = subprocess.run([sys.executable, __file__, '--child', str(target), case, str(args.repeats)],
                                      text=True, capture_output=True, timeout=args.timeout, check=True)
                runs.append(json.loads(done.stdout.splitlines()[-1]))
            except subprocess.TimeoutExpired as error:
                output = (error.stdout or b'').decode() if isinstance(error.stdout,bytes) else error.stdout or ''
                partial = json.loads(output.splitlines()[-1]) if output.strip() else {}
                runs.append({'timeout_seconds': args.timeout, 'samples':partial.get('partial_samples',[]),
                             'peak_rss_bytes':partial.get('peak_rss_bytes')})
            except subprocess.CalledProcessError as error:
                runs.append({'process_error': error.stderr[-2000:]})
        seconds = [s['seconds'] for run in runs for s in run.get('samples', []) if 'error' not in s]
        first = [run['samples'][0]['seconds'] for run in runs if run.get('samples') and 'error' not in run['samples'][0]]
        ordered = sorted(seconds)
        report['measurements'][case] = {'runs': runs, 'fresh_process_p50_s': statistics.median(first) if first else None,
                                           'p50_s': statistics.median(seconds) if seconds else None,
                                           'p95_s': ordered[max(0, __import__('math').ceil(len(ordered)*.95)-1)] if ordered else None,
                                           'p99_s': ordered[max(0, __import__('math').ceil(len(ordered)*.99)-1)] if ordered else None}
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2)+'\n')
        print(case, json.dumps({k:v for k,v in report['measurements'][case].items() if k != 'runs'}), flush=True)


if __name__ == '__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--child':
        child(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    else:
        main()
