"""The product's n-1 comparison on a copy of a results database, without and with the index result_columns_element.

    backend/.venv/bin/python benchmarks/data-model/comparison_index.py <database.sqlite3> --work <new folder>

The given database is only read: everything happens on a copy under --work (value files are linked, not copied). The
index is added to that copy with scripts/add_indexes.py. Measured in a new process each (no cache):

    query    the comparison query (chart_comparison.N1_COMPARISON_SQL) of every (n-1)' sweep, all rows fetched
    panels   the product's panel of the chart "contingency" (query, Python rows, DuckDB aggregation)
    chart    the whole chart request, including the data coverage that every chart adds

A measurement is stopped after --limit seconds; an error is recorded with its first line.
"""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def child(database, stage, scenarios):
    """Run in a child process: one stage, its duration and a digest of what it returned."""
    sys.path.insert(0, str(ROOT / 'backend'))
    from app.simulation import chart_comparison
    from app.simulation.chart_analysis import calculate
    from app.simulation.chart_data import ChartQuery, analytical_data
    from app.simulation.store import ScenarioStore
    store = ScenarioStore(database)
    request = ChartQuery(kind='contingency', mode='maximum', scenarios=scenarios)
    began = time.perf_counter()
    try:
        if stage == 'query':
            content, count = hashlib.sha256(), 0
            for scenario in scenarios:
                assessment, _, case = scenario.rpartition('-')
                found = dict(store.db.execute("SELECT kind, id FROM assessment_results WHERE assessment_id=? AND case_id=? "
                                              "AND kind<>'QDS'", (assessment, case)).fetchall())
                for row in store.db.execute(chart_comparison.N1_COMPARISON_SQL,
                                            (found.get('n-1'), found["(n-1)'"], 'loading')):
                    content.update(repr(tuple(row)).encode())
                    count += 1
            result = {'rows': count, 'digest': content.hexdigest()}
        else:
            if stage == 'panels':
                with analytical_data(store, request) as (con, context):
                    panels = chart_comparison.contingency(store, con, request, context)
            else:
                panels = calculate(store, request)['panels']
            ordered = [{**panel, 'rows': sorted(panel['rows'], key=repr)} for panel in panels]
            result = {'rows': sum(len(p['rows']) for p in panels),
                      'digest': hashlib.sha256(json.dumps(ordered, sort_keys=True, default=str).encode()).hexdigest()}
    except Exception as error:
        result = {'error': f'{type(error).__name__}: {str(error).splitlines()[0]}'}
    print(json.dumps({'seconds': time.perf_counter() - began, **result}))


def measure(database, stage, scenarios, limit):
    try:
        done = subprocess.run([sys.executable, __file__, '--child', str(database), stage, json.dumps(scenarios)],
                              capture_output=True, text=True, timeout=limit, check=True)
    except subprocess.TimeoutExpired:
        return {'seconds': None, 'stopped_after_s': limit}
    return json.loads(done.stdout.splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('database', type=Path)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--limit', type=int, default=120)
    parser.add_argument('--out', type=Path, default=Path(__file__).parent / 'results/comparison_index.json')
    args = parser.parse_args()
    args.work.mkdir(parents=True)
    copy = args.work / args.database.name
    with closing(sqlite3.connect(args.database.resolve().as_uri() + '?mode=ro', uri=True)) as source, \
            closing(sqlite3.connect(copy)) as target:
        source.backup(target)
    values = args.database.with_name(args.database.stem + '.values')
    if values.is_dir():
        (args.work / values.name).symlink_to(values.resolve(), target_is_directory=True)
    with closing(sqlite3.connect(copy)) as db:
        db.execute('DROP INDEX IF EXISTS result_columns_element')
        db.commit()
        scenarios = [row[0] for row in db.execute('SELECT id FROM scenarios ORDER BY id')]
    cases = [(stage, label, chosen) for stage in ('query', 'panels', 'chart')
             for label, chosen in (('one scenario', scenarios[:1]), (f'all {len(scenarios)} scenarios', scenarios))]
    report = {'database': args.database.name, 'measurements': []}
    for stage, label, chosen in cases:
        report['measurements'].append({'stage': stage, 'case': label, 'without': measure(copy, stage, chosen, args.limit)})
        print(stage, label, 'without:', report['measurements'][-1]['without'], flush=True)
    size = copy.stat().st_size
    added = subprocess.run([sys.executable, str(ROOT / 'scripts/add_indexes.py'), str(copy), '--apply'],
                           capture_output=True, text=True, check=True).stdout
    report['index'] = {'command_output': added.split(), 'file_growth_bytes': copy.stat().st_size - size}
    print(added, report['index']['file_growth_bytes'], 'bytes more', flush=True)
    for entry, (stage, label, chosen) in zip(report['measurements'], cases):
        runs = [measure(copy, stage, chosen, args.limit)]
        if runs[0].get('seconds') and 'error' not in runs[0]:
            runs += [measure(copy, stage, chosen, args.limit) for _ in range(2)]
        entry['with'] = sorted(runs, key=lambda r: r['seconds'] or float('inf'))[len(runs) // 2]
        entry['with_all_runs_s'] = [r['seconds'] for r in runs]
        print(stage, label, 'with:', entry['with'], entry['with_all_runs_s'], flush=True)
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + '\n')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--child':
        child(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))
    else:
        main()
