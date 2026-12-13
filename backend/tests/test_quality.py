"""Result quality: converged and unconverged time steps per run, through the real import path."""

import math
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.simulation import across, quality, settings, values
from app.simulation.store import ScenarioStore
from tests import large_dataset
from tests.large_dataset import YEAR_START, Model

FAILED_HOURS = range(30, 33)  # three hours without a load-flow solution in the case run


class Diverging(Model):
    """No branch and no busbar has a value at FAILED_HOURS while the planned outage is active (OUTAGE run only).
    It records no b:noconv flag, so PowerFactory says nothing about whether these steps converged."""

    records_noconv = False

    def _failed(self, t, active):
        return bool(active) and (t - YEAR_START) // 3600 in FAILED_HOURS

    def loading(self, i, t, active=()):
        return math.nan if self._failed(t, active) else super().loading(i, t, active)

    def voltage(self, i, t, active=()):
        return math.nan if self._failed(t, active) else super().voltage(i, t, active)


def test_without_powerfactorys_flag_convergence_is_unknown_never_derived_from_the_values(tmp_path):
    path = tmp_path / 'quality.sqlite3'
    model = Diverging(20, 1, 0, 24, spacing=48)
    outage = model.outages[0]
    # The case run covers the whole period; the outage covers hours 20..44, the failed hours lie inside it.
    outage.starttime, outage.endtime = YEAR_START + 20 * 3600, YEAR_START + 45 * 3600 - 1
    large_dataset.build(path, model=model, period_hours=72, settings={'qds_period': 'configured'})
    store = ScenarioStore(path)
    try:
        figures = across.scenario_index(store)['scenarios'][0]['quality']
        ref, case = figures['REF'], figures['OUTAGE']
        assert ref['steps'] == case['steps'] == 72
        for run in (ref, case):
            assert run['converged'] is None and run['not_converged'] is None and run['not_converged_times'] == []
            assert run['convergence_source'] == 'none'
        # The steps without values are what they are: steps with missing values.
        assert ref['steps_with_missing'] == 0 and case['steps_with_missing'] == len(FAILED_HOURS)
        assert case['step_seconds'] == 3600
        assert quality.run_quality(store.db, 'no such run') is None
    finally:
        store.close()


def test_powerfactory_convergence_flag_is_the_source_when_recorded(tmp_path):
    path = tmp_path / 'flagged.sqlite3'
    large_dataset.build(path, branches=4, cases=1, contingencies=0, window=24)
    store = ScenarioStore(path)
    try:
        figures = across.scenario_index(store)['scenarios'][0]['quality']
        assert figures['REF']['convergence_source'] == figures['OUTAGE']['convergence_source'] == 'solver'
        assert figures['OUTAGE']['not_converged'] == 0
        # The flag column is a status of the run, never a series of an element.
        assert store.db.execute("SELECT COUNT(*) FROM analysis_series WHERE metric_id LIKE '%noconv%'").fetchone()[0] == 0
    finally:
        store.close()


# -- the quality strip of the dashboard head ----------------------------------------------------------

EMPTY_HOURS = range(40, 43)  # no values in the case run, and PowerFactory does not flag these steps


class Patchy(Diverging):
    """PowerFactory flags FAILED_HOURS as not converged; at EMPTY_HOURS the values are missing without a flag."""

    records_noconv = True

    def noconv_flag(self, t, active):
        return Diverging._failed(self, t, active)

    def _failed(self, t, active):
        return Diverging._failed(self, t, active) or bool(active) and (t - YEAR_START) // 3600 in EMPTY_HOURS


@pytest.fixture
def strip_of(tmp_path):
    """The store of a 72 h run with one outage in hours 20..44, built with the given model."""
    opened = []

    def build(model_class):
        model = model_class(20, 1, 0, 24, spacing=48)
        outage = model.outages[0]
        outage.starttime, outage.endtime = YEAR_START + 20 * 3600, YEAR_START + 45 * 3600 - 1
        path = tmp_path / 'strip.sqlite3'
        large_dataset.build(path, model=model, period_hours=72, settings={'qds_period': 'configured'})
        opened.append(ScenarioStore(path))
        return opened[-1]

    yield build
    for store in opened:
        store.close()


def test_the_strip_shows_every_hour_of_the_period_with_its_state(strip_of):
    strip = across.quality_timeline(strip_of(Patchy), cells=72)
    expected = ['failed' if h in FAILED_HOURS else 'missing' if h in EMPTY_HOURS else 'ok' for h in range(72)]
    assert strip['cells'] == expected
    assert strip['steps'] == {'ok': 66, 'unknown': 0, 'missing': 3, 'failed': 3}
    assert (strip['start'], strip['end']) == (YEAR_START, YEAR_START + 72 * 3600)
    assert strip['unconfirmed'] == []


@pytest.mark.parametrize('cells, expected', [
    (6, ['ok', 'ok', 'failed', 'missing', 'ok', 'ok']),
    (3, ['ok', 'failed', 'ok']),  # failed and missing in one slice: the worse one shows
])
def test_a_slice_of_the_strip_takes_the_worst_state_inside_it(strip_of, cells, expected):
    assert across.quality_timeline(strip_of(Patchy), cells=cells)['cells'] == expected


def test_the_heat_of_a_slice_is_the_share_of_its_hours_with_problems(strip_of):
    """Its temperature: a not converged hour counts fully, an hour with missing values half."""
    store = strip_of(Patchy)
    hourly = across.quality_timeline(store, cells=72)['heat']
    assert hourly == [1 if h in FAILED_HOURS else .5 if h in EMPTY_HOURS else 0 for h in range(72)]
    assert across.quality_timeline(store, cells=1)['heat'] == [(3 + 3 * .5) / 72]


def test_without_the_flag_the_strip_is_unknown_and_the_scenario_unconfirmed(strip_of):
    store = strip_of(Diverging)
    strip = across.quality_timeline(store, cells=72)
    assert strip['cells'] == ['missing' if h in FAILED_HOURS else 'unknown' for h in range(72)]
    assert strip['unconfirmed'] == [s['id'] for s in across.scenario_index(store)['scenarios']]


def test_a_time_step_without_a_row_is_missing(strip_of):
    store = strip_of(Patchy)
    store.db.execute('DELETE FROM run_times WHERE t=?', (YEAR_START + 5 * 3600,))
    strip = across.quality_timeline(store, cells=72)
    assert strip['cells'][5] == 'missing' and strip['cells'][4] == strip['cells'][6] == 'ok'


# -- does the planned outage act in the results? ------------------------------------------------------

class Ineffective(Model):
    """The case run equals REF: the planned outage was not applied."""

    def loading(self, i, t, active=()):
        return super().loading(i, t)


class Lasting(Model):
    """The switched-off branch stays off for five hours after the window of its outage."""

    def loading(self, i, t, active=()):
        if any(i == outage.branch and outage.endtime < t <= outage.endtime + 5 * 3600 for outage in active):
            return 0.0
        return super().loading(i, t, active)


def outage_findings(store):
    scenario = across.scenario_index(store)['scenarios'][0]
    return scenario['id'], scenario['name'], across.quality_timeline(store)['outage_findings']


def test_an_outage_that_takes_effect_inside_its_window_is_no_finding(strip_of):
    assert outage_findings(strip_of(Model))[2] == []


def test_an_outage_that_changes_nothing_against_the_reference_is_a_finding(strip_of):
    scenario, name, findings = outage_findings(strip_of(Ineffective))
    assert findings == [{'scenario': scenario, 'name': name, 'outage': name, 'finding': 'no_effect', 'hours': None}]


def test_an_outage_that_stays_after_its_window_is_a_finding_with_its_hours(strip_of):
    scenario, name, findings = outage_findings(strip_of(Lasting))
    assert findings == [{'scenario': scenario, 'name': name, 'outage': name, 'finding': 'persists', 'hours': 5.0}]


def test_equipment_that_another_outage_of_the_case_switches_off_does_not_stay_behind(strip_of):
    store = strip_of(Lasting)
    scenario = across.scenario_index(store)['scenarios'][0]
    runs = dict((kind, run) for run, kind in store.db.execute(
        'SELECT run_id, kind FROM scenario_runs WHERE scenario_id=?', (scenario['id'],)))
    first = across._scenario_catalog(store, scenario['id'])['outages'][0]
    second = {**first, 'id': 'second', 'start': first['end'] + 1, 'end': first['end'] + 5 * 3600}
    assert quality.outage_findings(store.db, runs['REF'], runs['OUTAGE'], [first, second]) == []


@pytest.mark.parametrize(('other', 'differs'), [(50.0, False), (51.0, True), (None, False)])
def test_two_runs_with_their_values_in_sqlite_are_compared_too(tmp_path, other, differs):
    with closing(sqlite3.connect(tmp_path / 'old.sqlite3')) as db:
        db.executescript(
            'CREATE TABLE run_values(run_id TEXT PRIMARY KEY, path TEXT, rows INTEGER, bytes INTEGER, hash TEXT);'
            'CREATE TABLE analysis_series(id INTEGER PRIMARY KEY, run_id TEXT, metric_id TEXT, element_id TEXT);'
            'CREATE TABLE analysis_values(series_id INTEGER, t INTEGER, value REAL);')
        db.executemany('INSERT INTO analysis_series VALUES(?,?,?,?)', [(1, 'a', 'loading', 'L'), (2, 'b', 'loading', 'L')])
        db.executemany('INSERT INTO analysis_values VALUES(?,?,?)', [(1, 10, 50.0), (2, 10, other)])
        assert values.runs_differ(db, 'a', 'b', 0, 20) is differs
        assert values.runs_differ(db, 'a', 'b', 20, 30) is False


def test_the_dashboard_reads_the_strip_of_an_analysis(strip_of, monkeypatch):
    store = strip_of(Patchy)
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(store.path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    from app.main import app
    with TestClient(app) as api:
        answer = api.get('/api/simulation/across-scenarios/quality-strip')
    assert answer.status_code == 200
    body = answer.json()
    assert len(body['cells']) == 60 and body['steps']['failed'] == 3 and body['unconfirmed'] == []
