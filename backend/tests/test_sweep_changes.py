"""(n-1)' against n-1 per contingency and study time: the same statuses as the calculation package gives."""

import json
import random
from contextlib import closing

import pyarrow as pa
import pytest

from app.simulation import gridlens_store, sweeps
from app.simulation.store import ScenarioStore
from outage_assessment.core.criteria import STATUS_RANK, classify_criterion
from tests import earlier_cells

TIMES = [3600 * hour for hour in range(6)]
FAULTS = ['a', 'b', 'c', 'd']
BRANCHES = ['L%d' % k for k in range(12)]
# A cell is a number, None (inside the recording limits), 'failed', 'missing' (the contingency has no row), 'unreadable' or
# 'unrecorded' (the element has no column at that study time).
STATE = {'failed': 'failed', 'missing': 'missing', 'unreadable': 'missing', 'unrecorded': 'missing'}
NAME = {'NEW': 'new', 'WORSENED': 'worsened', 'PRE_EXISTING': 'pre_existing', 'IMPROVED': 'improved', 'RESOLVED': 'resolved',
        'FAILED': 'not_comparable', 'NOT_EVALUATED': 'not_comparable'}


def random_sweep(rng, failures=.05):
    failed = {(fault, t) for fault in FAULTS for t in TIMES if rng.random() < failures}
    missing = {(fault, t) for fault in FAULTS for t in TIMES if rng.random() < .05} - failed
    cells = {}
    for branch in BRANCHES:
        gone = {t for t in TIMES if rng.random() < .05}
        for fault in FAULTS:
            for t in TIMES:
                draw = rng.random()
                cells[branch, fault, t] = (
                    'missing' if (fault, t) in missing else 'unrecorded' if t in gone else 'failed' if (fault, t) in failed
                    else 'unreadable' if draw < .04 else None if draw < .3
                    else rng.choice([85.0, 99.95, 100.0, 100.05, 100.1, 100.2, 104.0, 104.05, 130.0]))
    return cells


def store_sweep(store, kind, cells, recording):
    """One n-1 result written as the import writes it."""
    db, result = store.db, 'r-' + kind
    db.execute('INSERT INTO assessment_results(id,assessment_id,case_id,kind,native_name,native_path,status,reason,metadata) '
               'VALUES(?,?,?,?,?,?,?,?,?)', (result, 'A', 'C1', kind, kind, kind, 'completed', '', json.dumps({'recording_limits': {'loading': [recording]}, 'step_seconds': 3600})))
    db.executemany('INSERT INTO result_times VALUES(?,?)', ((result, t) for t in TIMES))
    db.executemany('INSERT INTO contingencies(result_id,id,name,path,equipment) VALUES(?,?,?,?,?)', ((result, f, 'Fault ' + f, f, '[]') for f in FAULTS))
    db.executemany('INSERT INTO result_columns VALUES(?,?,?,?,?,?,?,?,?)', (
        (result, k, branch, branch, 'Net\\G.ElmNet\\' + branch, 'ElmLne', 'c:loading', 'loading', '%') for k, branch in enumerate(BRANCHES)))
    writer = sweeps.SweepWriter(store.path, result, {k: ('loading', None, 100.0) for k in range(len(BRANCHES))}, FAULTS, TIMES)
    first = BRANCHES[0]

    def rows_at(t):
        return [n for n, fault in enumerate(FAULTS) if cells[first, fault, t] != 'missing']
    all_failed = {(fault, t) for (_branch, fault, t), cell in cells.items() if cell == 'failed'}
    writer.rows([(t, rows_at(t), {n for n in rows_at(t) if (FAULTS[n], t) in all_failed}) for t in TIMES])
    for k, branch in enumerate(BRANCHES):
        parts, bad = [], []
        for t in TIMES:
            row = [(n, cells[branch, fault, t]) for n, fault in enumerate(FAULTS)]
            numbers = [(n, float('-inf') if cell is None else cell) for n, cell in row if cell is None or not isinstance(cell, str)]
            parts.append((t, pa.array([n for n, _v in numbers], pa.int32()), pa.array([v for _n, v in numbers], pa.float64())))
            bad += [(n, t, None, 'read_error') for n, cell in row if cell == 'unreadable']
        writer.cells(k, parts, bad, [t for t in TIMES if cells[branch, FAULTS[0], t] == 'unrecorded'
                                     or any(cells[branch, f, t] == 'unrecorded' for f in FAULTS)])
    writer.close(db)


def side(cell):
    return ('ok', cell) if isinstance(cell, float) else ('not_recorded', None) if cell is None else (STATE[cell], None)


def expected(before, after, recording, start=None, end=None):
    """The same from the package's own function, cell by cell."""
    found = {}
    for key in before:
        branch, fault, t = key
        values = [cell for cell in (before[key], after[key]) if isinstance(cell, float)]
        if not any(value > 100 for value in values) or (start is not None and t < start) or (end is not None and t > end):
            continue
        status = classify_criterion('loading', 100.0, side(before[key]), side(after[key]),
                                    recording={'loading': (recording,)})['status']
        found.setdefault(branch, []).append((STATUS_RANK[status], NAME[status], fault, t, before[key], after[key]))
    result = {}
    for branch, pairs in found.items():
        names = [pair[1] for pair in pairs]
        result[branch] = {'status': min(pairs, key=lambda pair: pair[0])[1], 'counts': {name: names.count(name) for name in sweeps.CHANGES}}
    return result


@pytest.mark.parametrize('recording', [80.0, 100.0, 110.0])
@pytest.mark.parametrize('seed, failures', [(0, .05), (1, .05), (2, .3), (3, 0)])
def test_the_changes_equal_the_classification_of_the_package(tmp_path, seed, failures, recording):
    rng = random.Random(seed)
    before, after = random_sweep(rng, failures), random_sweep(rng, failures)
    with closing(ScenarioStore(str(tmp_path / 'sweeps.sqlite3'))) as store:
        db = store.db
        db.execute('PRAGMA foreign_keys=OFF')
        store_sweep(store, 'n-1', before, recording)
        store_sweep(store, "(n-1)'", after, recording)
        db.commit()

        def changes(**kwargs):
            return sweeps.changes(db, "r-(n-1)'", 'r-n-1', **kwargs)

        def short(found):
            return {branch: {'status': entry['status'], 'counts': entry['counts']} for branch, entry in found.items()}
        found = changes()
        assert short(found) == expected(before, after, recording)
        assert short(changes(start=TIMES[1], end=TIMES[3])) == expected(before, after, recording, TIMES[1], TIMES[3])
        for branch, entry in found.items():
            key = branch, entry['contingency'], entry['t']
            for value, cell in ((entry['before'], before[key]), (entry['after'], after[key])):
                assert value == (cell if isinstance(cell, float) else None)
        whole = changes(tolerance=10)
        assert all(entry['counts']['worsened'] <= found[branch]['counts']['worsened'] for branch, entry in whole.items())
        if not failures:
            # The same for a result imported before the cells had files of their own (it does not say what failed).
            earlier_cells.in_sqlite(db)
            assert changes() == found


@pytest.mark.parametrize('seed', range(3))
def test_equipment_the_case_switches_off_is_left_out_while_it_is_off(tmp_path, seed):
    rng = random.Random(seed)
    before, after = random_sweep(rng, 0), random_sweep(rng, 0)
    off = {'L0': (TIMES[1], TIMES[3]), 'L1': (TIMES[0], TIMES[-1] + 1), 'L2': (TIMES[0], TIMES[2])}
    for fault in FAULTS:
        for cells, branch, t, value in (
                (after, 'L0', TIMES[3], None),      # switched on one step late
                (after, 'L2', TIMES[2], 130.0),     # back in service right at the end
                (before, 'L0', TIMES[1], 140.0), (before, 'L1', TIMES[1], 140.0)):
            if cells[branch, fault, t] not in ('missing', 'unrecorded'):
                cells[branch, fault, t] = value

    def gone(key):
        branch, _fault, t = key
        start, end = off.get(branch, (1, -1))
        return start <= t < end or (t == end and not (isinstance(after[key], float) and after[key] > 0))
    with closing(ScenarioStore(str(tmp_path / 'off.sqlite3'))) as store:
        db = store.db
        db.execute('PRAGMA foreign_keys=OFF')
        store_sweep(store, 'n-1', before, 80.0)
        store_sweep(store, "(n-1)'", after, 80.0)
        outages = [{'id': branch, 'name': branch, 'equipment_name': 'x', 'equipment_paths': ['Net\\G.ElmNet\\' + branch], 'start': start, 'end': end}
                   for branch, (start, end) in off.items()]
        db.execute("INSERT INTO scenarios(id,name,project,study_case,outages,created_at,analysis_id) VALUES('A-C1','s','p','s',?,'2026-01-01','A')",
                   (json.dumps(list(off)),))
        db.execute("INSERT INTO scenario_provenance(scenario_id,payload) VALUES('A-C1',?)", (json.dumps({'outages': outages}),))
        db.executemany('INSERT INTO elements(assessment_id,element_id,name,class_name,path,grid) VALUES(?,?,?,?,?,?)', (
            ('A', branch, branch, 'ElmLne', 'Net\\G.ElmNet\\' + branch, 'G') for branch in BRANCHES))
        db.commit()
        left = expected({key: cell for key, cell in before.items() if not gone(key)}, after, 80.0)
        assert left.keys() & {'L0', 'L2'} and 'L1' not in left
        loads = {kind: {} for kind in ('n-1', "(n-1)'")}
        for kind, cells in (('n-1', before), ("(n-1)'", after)):
            for (branch, _fault, t), cell in cells.items():
                start, end = off.get(branch, (1, -1))
                if isinstance(cell, float) and cell > 100 and not start <= t < end:
                    loads[kind][branch] = max(cell, loads[kind].get(branch, 0))

        def check():
            states = gridlens_store.n1_states(db, 'A-C1')
            assert {branch: {'status': entry['status'], 'counts': entry['counts']} for branch, entry in states['changes'].items()} == left
            for kind, highest in loads.items():
                assert {branch: entry['post'] for branch, entry in states[kind]['elements'].items()} == highest
        check()
        earlier_cells.in_sqlite(db)
        check()


def test_a_scenario_without_both_sweeps_has_no_changes(tmp_path):
    with closing(ScenarioStore(str(tmp_path / 'one.sqlite3'))) as store:
        store.db.execute('PRAGMA foreign_keys=OFF')
        store_sweep(store, 'n-1', random_sweep(random.Random(1)), 80.0)
        store.db.commit()
        states = gridlens_store.n1_states(store.db, 'A-C1')
        assert states['changes'] is None and states['n-1']['available'] and not states["(n-1)'"]['available']
