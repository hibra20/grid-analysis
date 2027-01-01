"""The comparison with REF per time step gives the status the calculation package gives the same values."""

import json
import random
from contextlib import closing

import pytest

from app.simulation import across, prepared
from app.simulation.store import ScenarioStore
from outage_assessment.core.compare import compare_element, element_status
from outage_assessment.core.series import MISSING, row_statistics
from tests.stored_values import add_series

STEPS = 12
WINDOW = range(3, 9)
LOADING = [60.0, 99.9, 100.0, 100.05, 100.1, 100.3, 104.0, 104.05, 130.0]
VOLTAGE = [0.5, 0.85, 0.8995, 0.9, 1.0, 1.1, 1.1005, 1.15, 0.0, None]
# Statuses of the package, as the dashboard decides them from the comparison (frontend outageAssessment.ts).
STATUS = {'caused': 'NEW', 'aggravated': 'WORSENED', 'unknown': 'NOT COMPARABLE', 'deenergised': 'DE-ENERGISED'}


def cause(side, tolerance):
    """causeOfExceedance of frontend/src/util/outageAssessment.ts."""
    if side['new'] is not None:
        return 'aggravated' if side['ref_beyond'] else 'caused'
    if side['worse'] is not None and side['worse'] > tolerance:
        return 'aggravated'
    return 'unknown' if side['unreferenced'] else 'preexisting'


def dashboard_status(cell, sides, tolerance):
    causes = [cause(side, tolerance) for side in sides if side]
    for name in ('caused', 'aggravated'):
        if name in causes:
            return STATUS[name]
    if cell.get('deenergised_hours'):
        return STATUS['deenergised']
    return STATUS['unknown'] if 'unknown' in causes else 'PRESENT' if causes else 'NONE'


def package_status(category, ref, out, off=None):
    item = {'category': category, 'key': 'x', 'element_name': 'x', 'nominal_kv': 110.0, 'limits': (0.9, 1.1)}
    low = [[MISSING if value is None or (category == 'voltage' and value < 0.1) else value for value in values] for values in (ref, out)]
    labels, hours = list(range(STEPS)), [1.0] * STEPS
    record = compare_element(item, low[1], low[0], list(WINDOW), hours, labels, off is not None, off_rows=off)
    whole = [row_statistics(values, labels, range(STEPS)) for values in low]
    if record['status'] == 'NEW':
        return element_status(item, 'NEW', whole[0], whole[1])
    # Already in REF, or no violation in the outage windows.
    return {'PRE-EXISTING': 'PRESENT', 'IMPROVED': 'PRESENT', 'RESOLVED': 'NONE', 'OK': 'NONE',
            'OUT OF SERVICE': 'NONE'}.get(record['status'], record['status'])


@pytest.mark.parametrize('seed', range(10))
def test_the_dashboard_judges_like_the_package(tmp_path, seed):
    rng = random.Random(seed)

    def series(values, gaps):
        base = [rng.choice(values) for _ in range(3)]
        return [None if rng.random() < gaps else rng.choice(base) for _ in range(STEPS)]

    def pair(values, gaps):
        # Outside its outage windows a case is the reference.
        ref, out = series(values, .03), series(values, gaps)
        return ref, [out[step] if step in WINDOW else ref[step] for step in range(STEPS)]
    def switched(off, late):
        # Off in its own window, often one step longer: without a value or without load.
        ref, out = pair(LOADING, .03)
        gone = [step for step in range(STEPS) if step in off or (step == max(off) + 1 and late)]
        return ref, [rng.choice([None, 0.0]) if step in gone else value for step, value in enumerate(out)]
    given = {('loading', f'L{k}'): pair(LOADING, 0) for k in range(150)}
    # Two outages one after the other; the equipment of each is in service during the other one.
    halves = {'first': set(WINDOW[:3]), 'second': set(WINDOW[3:])}
    off_at = {('loading', f'{name}{k}'): off for name, off in halves.items() for k in range(60)}
    given |= {key: switched(off, rng.random() < .5) for key, off in off_at.items()}
    given |= {('voltage', f'B{k}'): pair(VOLTAGE, .03) for k in range(150)}
    # One busbar keeps its voltage, so that no step is without any.
    given['voltage', 'steady'] = [1.0] * STEPS, [1.0] * STEPS
    stamps = [3600 * k for k in range(STEPS)]
    outages = [{'id': name, 'name': name, 'equipment_name': name, 'equipment_paths': [f'{name}{k}' for k in range(60)],
                'start': stamps[min(off)], 'end': stamps[min(max(off) + 1, WINDOW[-1])]} for name, off in halves.items()]
    with closing(ScenarioStore(str(tmp_path / 'equal.sqlite3'))) as store:
        db = store.db
        db.execute('PRAGMA foreign_keys=OFF')
        for side, run in enumerate(('REF', 'OUTAGE')):
            db.execute('INSERT INTO analysis_runs VALUES(?,?,?,?,?,?)', (run, run, 'p', 's', 'test', 'completed'))
            clock = prepared.RunTimes(STEPS)
            for metric, unit in (('loading', '%'), ('voltage', 'p.u.')):
                db.execute('INSERT INTO analysis_metrics VALUES(?,?,?,?,?,?)', (run, metric, metric, unit, None, None))
            for (metric, name), sides in given.items():
                category = 'line' if metric == 'loading' else 'bus'
                db.execute('INSERT INTO analysis_elements VALUES(?,?,?,?,?,?)', (run, name, name, '', category, name))
                number = add_series(db, run, metric, name)
                db.executemany('INSERT INTO analysis_values VALUES(?,?,?)', zip([number] * STEPS, stamps, sides[side]))
                clock.add(metric, category, sides[side], None, None)
            clock.store(db, run, stamps)
        db.execute("INSERT INTO scenarios(id,name,project,study_case,outages,created_at) VALUES('s','s','p','s',?,'2026-01-01')",
                   (json.dumps(list(halves)),))
        db.execute("INSERT INTO scenario_provenance(scenario_id,payload) VALUES('s',?)", (json.dumps({'outages': outages}),))
        db.executemany("INSERT INTO scenario_runs(scenario_id,run_id,kind) VALUES('s',?,?)", [('REF', 'REF'), ('OUTAGE', 'OUTAGE')])
        db.commit()
        cells = across.scenario_cells(store, 's')
    found = {('loading', line['id']): dashboard_status(line['cell'], [line['cell']['exceedance']], 0.1) for line in cells['lines']}
    for bus in cells['buses']:
        sides = bus['cell']['exceedance'] or {'below': None, 'above': None}
        found['voltage', bus['id']] = dashboard_status(bus['cell'], [sides['below'], sides['above']], 0.001)
    expected = {key: package_status('line' if key[0] == 'loading' else 'voltage', *sides, off_at.get(key))
                for key, sides in given.items()}
    different = {key: (found.get(key, 'NONE'), status) for key, status in expected.items() if found.get(key, 'NONE') != status}
    # One difference in the name only, both are caused by the outage: the package calls a voltage new as well when the case
    # leaves the other end of the band at a time step at which REF has no value.
    open_end = {('voltage', bus['id']) for bus in cells['buses'] if any(
        side and side['unreferenced'] and not side['ref_beyond'] for side in (bus['cell']['exceedance'] or {}).values())}
    assert {key: pair for key, pair in different.items() if not (key in open_end and pair == ('WORSENED', 'NEW'))} == {}
    assert {'NEW', 'WORSENED', 'NOT COMPARABLE', 'DE-ENERGISED', 'PRESENT', 'NONE'} <= set(expected.values())
