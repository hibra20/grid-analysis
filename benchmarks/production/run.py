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
    from app.simulation import chart_analysis, chart_comparison, chart_statistics, maps, settings
    from app.simulation.chart_data import ChartQuery, analytical_data
    from app.simulation.store import ScenarioStore
    settings.ANALYSIS_DB_PATH = str(database)
    store = ScenarioStore(str(database))
    try:
        scenario = store.db.execute('SELECT id FROM pf_scenarios ORDER BY id LIMIT 1').fetchone()[0]
        run = store.db.execute("SELECT run_id FROM pf_scenario_runs WHERE scenario_id=? AND kind='OUTAGE'", (scenario,)).fetchone()[0]
        stamps = [r[0] for r in store.db.execute('SELECT t FROM pf_run_times WHERE run_id=? ORDER BY t LIMIT 24', (run,))]
        q = ChartQuery(kind='contingency', scenarios=[scenario])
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
                elif case == 'chart':
                    result = chart_analysis.calculate(store, q)
                elif case.startswith('block_'):
                    result = maps.block(store, name, scenario, stamps[0], steps=int(case.split('_')[1]))
                    result = {'bytes': len(result[0]), 'digest': hashlib.sha256(result[0]).hexdigest()}
                else:
                    raise ValueError(case)
                elapsed, cpu_s = time.perf_counter()-start, time.process_time()-cpu
                encoded = json.dumps(result, sort_keys=True, default=str).encode()
                measurements.append(dict(seconds=elapsed, cpu_seconds=cpu_s, json_bytes=len(encoded),
                                         digest=hashlib.sha256(encoded).hexdigest()))
            except Exception as error:
                measurements.append(dict(seconds=time.perf_counter()-start, error=f'{type(error).__name__}: {str(error).splitlines()[0]}'))
                break
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(json.dumps(dict(samples=measurements, peak_rss_bytes=peak if sys.platform == 'darwin' else peak*1024)))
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
    args = parser.parse_args()
    if not (1 <= args.rounds <= 100 and 1 <= args.repeats <= 100):
        parser.error('rounds and repeats must be between 1 and 100')
    args.work.mkdir(parents=True, exist_ok=False)
    source = args.database.resolve()
    target = args.work / source.name
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as db, closing(sqlite3.connect(target)) as dest:
        db.backup(dest)
    for sibling in (source.with_name(source.stem+'.values'), source.parent / 'maps'):
        if sibling.is_dir():
            (args.work / sibling.name).symlink_to(sibling, target_is_directory=True)
    import duckdb
    import pyarrow
    report = dict(database=source.name, mode='production readers; SQLite snapshot; fresh processes and warm repeats; OS cache uncontrolled; no HTTP/browser',
                  environment=dict(platform=platform.platform(), python=sys.version, duckdb=duckdb.__version__,
                                   pyarrow=pyarrow.__version__, sqlite=sqlite3.sqlite_version, cpus=os.cpu_count()),
                  sqlite_bytes=target.stat().st_size, measurements={})
    for case in args.cases:
        runs = []
        for _ in range(args.rounds):
            try:
                done = subprocess.run([sys.executable, __file__, '--child', str(target), case, str(args.repeats)],
                                      text=True, capture_output=True, timeout=args.timeout, check=True)
                runs.append(json.loads(done.stdout.splitlines()[-1]))
            except subprocess.TimeoutExpired:
                runs.append({'timeout_seconds': args.timeout})
            except subprocess.CalledProcessError as error:
                runs.append({'process_error': error.stderr[-2000:]})
        seconds = [s['seconds'] for run in runs for s in run.get('samples', []) if 'error' not in s]
        first = [run['samples'][0]['seconds'] for run in runs if run.get('samples') and 'error' not in run['samples'][0]]
        ordered = sorted(seconds)
        report['measurements'][case] = dict(runs=runs, fresh_process_p50_s=statistics.median(first) if first else None,
                                           p50_s=statistics.median(seconds) if seconds else None,
                                           p95_s=ordered[max(0, __import__('math').ceil(len(ordered)*.95)-1)] if ordered else None,
                                           p99_s=ordered[max(0, __import__('math').ceil(len(ordered)*.99)-1)] if ordered else None)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2)+'\n')
        print(case, json.dumps({k:v for k,v in report['measurements'][case].items() if k != 'runs'}), flush=True)


if __name__ == '__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--child':
        child(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    else:
        main()
