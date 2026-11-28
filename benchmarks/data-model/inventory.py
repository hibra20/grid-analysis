"""Facts for DATA-01 to DATA-08 from copies of results databases.

    backend/.venv/bin/python benchmarks/data-model/inventory.py <copy.sqlite3> [...] --work <empty folder>

The given files are opened read-only. The trial of the present asset assignment runs on a further copy under --work.
"""

import argparse
import csv
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
from app.simulation import assets  # noqa: E402
from app.simulation.gridlens_store import ASSET_TABLES  # noqa: E402

# Terminals per equipment class with a flow of its own (busbars have none).
SIDES = {'ElmLne': 2, 'ElmTr2': 2, 'ElmTr3': 3, 'ElmLod': 1, 'ElmSym': 1, 'ElmGenstat': 1, 'ElmPvsys': 1, 'ElmXnet': 1}


def facts(path, work):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        q = lambda sql, *p: db.execute(sql, p).fetchall()
        one = lambda sql, *p: db.execute(sql, p).fetchone()
        analyses = [r[0] for r in q('SELECT id FROM gl_assessments ORDER BY created_at, rowid')]
        out = {'analyses': len(analyses)}

        # DATA-01: what could link elements of different analyses.
        identity = {'rows': one('SELECT COUNT(*) FROM gl_elements')[0], 'with_mrid': one('SELECT COUNT(mrid) FROM gl_elements')[0],
                    'distinct_element_ids': one('SELECT COUNT(DISTINCT element_id) FROM gl_elements')[0],
                    'names_used_by_several_elements_of_one_analysis': one(
                        'SELECT COUNT(*) FROM (SELECT assessment_id, name FROM gl_elements GROUP BY 1, 2 HAVING COUNT(*)>1)')[0]}
        if len(analyses) > 1:
            a, b = analyses[:2]
            identity['pairs_first_two_analyses'] = {
                'a': one('SELECT COUNT(*) FROM gl_elements WHERE assessment_id=?', a)[0],
                'b': one('SELECT COUNT(*) FROM gl_elements WHERE assessment_id=?', b)[0],
                'same_element_id': one('SELECT COUNT(*) FROM gl_elements x JOIN gl_elements y ON y.element_id=x.element_id '
                                       'AND y.assessment_id=? WHERE x.assessment_id=?', b, a)[0],
                'same_id_but_other_name_class_or_kv': one(
                    'SELECT COUNT(*) FROM gl_elements x JOIN gl_elements y ON y.element_id=x.element_id AND y.assessment_id=? '
                    'WHERE x.assessment_id=? AND (x.name<>y.name OR x.class_name<>y.class_name OR x.nominal_kv IS NOT y.nominal_kv)',
                    b, a)[0]}
        out['identity'] = identity

        # DATA-03/04: recorded quantities, and the series a recording of every terminal would hold.
        out['recorded_metrics'] = q('SELECT metric_id, COUNT(*) FROM analysis_series GROUP BY 1 ORDER BY 2 DESC')
        out['variables'] = q('SELECT variable, COUNT(*) FROM gl_columns GROUP BY 1 ORDER BY 2 DESC')
        classes = dict(q('SELECT class_name, COUNT(*) FROM gl_elements WHERE assessment_id=? GROUP BY 1', analyses[0]))
        runs = one('SELECT COUNT(*) FROM pf_run_values')[0]
        rows, size = one('SELECT COALESCE(SUM(rows),0), COALESCE(SUM(bytes),0) FROM pf_run_values')
        per_run = one('SELECT COUNT(*) FROM analysis_series WHERE run_id=(SELECT run_id FROM pf_run_values LIMIT 1)')[0]
        flows = sum(classes.get(k, 0) for k in SIDES)
        sides = sum(classes.get(k, 0) * n for k, n in SIDES.items())
        out['volume'] = {'classes': classes, 'runs': runs, 'values': rows, 'bytes': size, 'bytes_per_value': size / rows if rows else None,
                         'series_per_run_now': per_run,
                         'additional_series_per_run': {'P Q I, first terminal': 3 * flows, 'P Q I, every terminal': 3 * sides,
                                                       'P Q I S, every terminal': 4 * sides}}

        # DATA-08: states present in the stored values.
        out['n1_states'] = q('SELECT state, COUNT(*) FROM gl_values GROUP BY 1')
        values = path.with_name(path.stem + '.values')
        found = [str(values / r[0]) for r in q('SELECT path FROM pf_run_values')]
        if found:
            total, missing, zero = duckdb.connect().execute(
                'SELECT COUNT(*), COUNT(*) FILTER (WHERE value IS NULL), COUNT(*) FILTER (WHERE value=0) '
                'FROM read_parquet(?)', [found]).fetchone()
            out['qds_values'] = {'values': total, 'without_value': missing, 'exactly_zero': zero}
        out['unconverged_steps'] = one('SELECT COUNT(*) FROM pf_run_times WHERE loading_max IS NULL')[0]

        # DATA-06: what is known about the structure.
        out['topology'] = {'branch_ends': one('SELECT COUNT(*) FROM gl_branch_ends')[0],
                           'columns': [r[1] for r in q('PRAGMA table_info(gl_branch_ends)')]}

        # DATA-02: do the mapping files still resolve?
        maps = []
        for file in sorted((path.parent / 'maps').glob('*.mapping.csv')):
            text = file.read_text(encoding='utf-8-sig')
            dialect = ';' if text.split('\n', 1)[0].count(';') > text.split('\n', 1)[0].count(',') else ','
            targets = [row.get('element_id', '').strip() for row in csv.DictReader(text.splitlines(), delimiter=dialect)]
            targets = [t for t in targets if t]
            entry = {'file': file.name, 'assigned_lines': len(targets), 'resolved_per_analysis': []}
            for analysis in analyses:
                known = {r[0] for r in q('SELECT element_id FROM gl_elements WHERE assessment_id=?', analysis)}
                entry['resolved_per_analysis'].append(sum(t in known for t in targets))
            maps.append(entry)
        out['maps'] = maps

    # DATA-01: what the present assignment (assets.assign) would do with the stored analyses, tried on a further copy.
    trial = work / (path.parent.name + '.trial.sqlite3')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as source, closing(sqlite3.connect(trial)) as db:
        source.backup(db)
        db.executescript(ASSET_TABLES)
        linked = db.execute('SELECT COUNT(*) FROM gl_element_assets').fetchone()[0]
        result = []
        with db:
            for analysis in analyses:
                result.append(assets.assign(db, analysis))
        out['present_assignment_trial'] = {'links_before': linked, 'per_analysis': result,
                                           'assets': db.execute('SELECT COUNT(*) FROM gl_assets').fetchone()[0]}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('databases', type=Path, nargs='+')
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=Path(__file__).parent / 'results/inventory.json')
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    report = {path.parent.name: facts(path, args.work) for path in args.databases}
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
