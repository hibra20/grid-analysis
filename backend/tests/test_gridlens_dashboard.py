"""Multi-Source Intelligence Dashboard GUI/calculation handoff and raw widget data, without PowerFactory."""

import copy
import importlib.util
import json
import sys
from pathlib import Path
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'powerfactory'))
sys.path.insert(0, str(ROOT / 'scripts'))

import gridlens_dashboard as bridge
import gridlens_runtime as gl
from app.simulation import gridlens_store as raw
from app.simulation import settings
from app.simulation.store import ScenarioStore
from tests.gridlens_fixture import App, ElmRes, PFObject, PlannedOutage, PERIOD_START


class Result(ElmRes):
    """A QDS result with a relative hour axis; a kept copy covers the period the ComStatsim was set to."""

    def __init__(self, rows=301, qds=None):
        super().__init__()
        self.qds = qds
        self._fill(rows)

    def _fill(self, rows):
        self.columns = ([index / 4 for index in range(rows)], [90.0] * rows, [1.0] * rows, [0.0] * rows)

    def GetNumberOfRows(self):
        return len(self.columns[0])

    def clone(self):
        kept = copy.copy(self)
        if self.qds is not None:
            step = self.qds.stepSize * gl.STEP_UNIT_SECONDS[self.qds.stepUnit]
            kept._fill(int((self.qds.endTime - self.qds.startTime) // step))
        return kept


# The planned outages of the fixture span 75 h: main.py sets the QDS period to them, 301 quarter hours.
WINDOW_END = PERIOD_START + 75 * 3600


@pytest.fixture
def native(tmp_path, monkeypatch):
    app = App([PlannedOutage('Chosen', endtime=WINDOW_END), PlannedOutage('Other', disabled=True, endtime=WINDOW_END)])
    app.qds.results = app.original_result = Result(qds=app.qds)
    app.qds.stepSize, app.qds.stepUnit = 15, 1
    monkeypatch.setattr(gl, 'CASE_SOURCE', 'gui')
    monkeypatch.setattr(gl, 'CASE_CONFIG_DIR', str(tmp_path / 'cases'))
    monkeypatch.setattr(gl, 'GRID_NAME_FILTER', '')
    for name in ('build_cases_payload', 'publish_report'):
        monkeypatch.setattr(gl, name, lambda *a, **k: pytest.fail('Report tables must never be built or published'))

    def gui(records, *_args, **_kwargs):
        config = gl.empty_case_config()
        config['cases'] = [{'id': 'C1', 'name': 'Both outages', 'outages': [record['key'] for record in records]}]
        return config
    monkeypatch.setattr(gl, 'run_case_manager', gui)
    return app, tmp_path / 'native.sqlite3'


def test_gui_and_native_qds_then_import_without_evaluation_or_report(native):
    app, path = native
    outcome = bridge.run_assessment(app, path)
    assert app.qds.execute_calls == 2
    assert app.qds.outage_options == [0, 1]
    assert set(app.qds.active_outages[1]) == {'Chosen', 'Other'}
    assert [outage.outserv for outage in app.outages] == [0, 1]
    assert app.qds.iopt_maint == 0
    assert app.study_time.cDate == 20140501 and app.study_time.cTime == 0
    assert app.report.reset_calls == 0
    assert len(app.study.copies) == 2 and all(not result.deleted for result in app.study.copies)
    store = ScenarioStore(path)
    try:
        assessment = raw.assessment(store.db, outcome['assessment_id'])
        assert assessment['engine_version'] == gl.PUBLISHER_VERSION
        assert len(assessment['results']) == 2
        assert store.db.execute('SELECT SUM(rows) FROM run_values').fetchone()[0] == 301 * 3 * 2
        assert store.db.execute('SELECT COUNT(*) FROM analysis_values').fetchone()[0] == 0  # values live in Parquet
        assert store.db.execute('SELECT COUNT(*) FROM lodf').fetchone()[0] == 0
        assert store.db.execute('SELECT COUNT(*) FROM scenario_cells').fetchone()[0] == 1
        scenario = store.overview()['scenarios'][0]
        assert {run['kind'] for run in scenario['runs']} == {'REF', 'OUTAGE'}
        for result in assessment['results']:
            assert result['native_path'].endswith('.ElmRes')
            column = raw.columns(store.db, result['id'])[0]
            points = raw.series(store.db, result['id'], column['column_id'], '')
            assert len(points) == 301
            assert points[0]['timestamp'] == PERIOD_START
    finally:
        store.close()


def test_cancel_calculates_nothing_and_does_not_import(native, monkeypatch):
    app, path = native
    monkeypatch.setattr(gl, 'run_case_manager', lambda *a, **k: None)
    with pytest.raises(gl.OutageAssessmentCancelled):
        bridge.run_assessment(app, path)
    assert app.qds.execute_calls == 0 and not path.exists()


def test_reference_failure_restores_and_leaves_no_database(native):
    app, path = native
    app.qds.failure = RuntimeError('native failure')
    with pytest.raises(gl.OutageAssessmentError, match='failed'):
        bridge.run_assessment(app, path)
    assert [outage.outserv for outage in app.outages] == [0, 1]
    assert app.qds.iopt_maint == 0 and app.study_time.cDate == 20140501
    assert not path.exists()


def die_in_the_case_run(app, path, monkeypatch):
    """Run once, then leave PowerFactory and the restore journal as they were during the case run, as if PowerFactory
    had died there: nothing of the clean-up happened."""
    journal = path.with_name(path.name + '.restore.jsonl')
    died = {}
    execute = app.qds.Execute

    def watched():
        if app.qds.iopt_maint == 1:
            died.update(journal=journal.read_bytes(), outserv=[o.outserv for o in app.outages],
                        option=app.qds.iopt_maint, monitors=list(app.original_result.monitors))
        return execute()

    monkeypatch.setattr(app.qds, 'Execute', watched)
    bridge.run_assessment(app, path)
    assert not journal.exists()  # a run that restored everything leaves no journal
    journal.write_bytes(died['journal'])
    for outage, flag in zip(app.outages, died['outserv']):
        outage.outserv = flag
    app.qds.iopt_maint = died['option']
    app.original_result.monitors = died['monitors']
    monkeypatch.setattr(gl, 'run_case_manager', lambda *a, **k: None)  # the next run changes nothing itself
    return journal


def added_monitors(app):
    return [m.loc_name for m in app.original_result.monitors if m.loc_name.startswith(gl.DEFAULT_MONITOR_PREFIX)]


def test_what_a_dead_run_left_changed_is_put_back_at_the_next_start(native, monkeypatch):
    app, path = native
    journal = die_in_the_case_run(app, path, monkeypatch)
    assert [o.outserv for o in app.outages] == [0, 0] and added_monitors(app)
    with pytest.raises(gl.OutageAssessmentCancelled):
        bridge.run_assessment(app, path)
    assert [o.outserv for o in app.outages] == [0, 1]
    assert app.qds.iopt_maint == 0
    assert added_monitors(app) == []
    assert not journal.exists()


def test_a_setting_changed_by_hand_since_the_dead_run_is_left_alone(native, monkeypatch):
    app, path = native
    journal = die_in_the_case_run(app, path, monkeypatch)
    app.qds.iopt_maint = 2
    with pytest.raises(gl.OutageAssessmentCancelled):
        bridge.run_assessment(app, path)
    assert app.qds.iopt_maint == 2
    assert [o.outserv for o in app.outages] == [0, 1]
    assert not journal.exists()


def test_a_dead_run_of_another_project_stays_in_the_journal(native, monkeypatch):
    app, path = native
    journal = die_in_the_case_run(app, path, monkeypatch)
    journal.write_text(journal.read_text().replace('Project\\\\', 'Elsewhere\\\\'))
    with pytest.raises(gl.OutageAssessmentCancelled):
        bridge.run_assessment(app, path)
    assert [o.outserv for o in app.outages] == [0, 0]  # not its own objects: nothing is guessed
    assert journal.exists()


class Sub(PFObject):
    def __init__(self, moment, faults, values):
        super().__init__('sub', 'ElmRes', cnttime=moment)
        self.faults, self.values = faults, values
        self.owner = PFObject('Line A', 'ElmLne')  # the line the QDS result records too

    def Load(self):
        pass

    def Release(self):
        pass

    def GetNumberOfRows(self):
        return len(self.faults)

    def GetNumberOfColumns(self):
        return 1

    def GetObject(self, _column):
        return self.owner

    def GetVariable(self, _column):
        return 'c:loading'

    def GetUnit(self, _column):
        return '%'

    def GetObjectValue(self, row):
        return 0, self.faults[row]

    def GetValue(self, row, _column):
        return self.values[row]


class Sweep(PFObject):
    def __init__(self, children):
        super().__init__('Kept N1', 'ElmRes')
        self.children = children

    def GetContents(self, *_args):
        return self.children

    def clone(self):
        return copy.copy(self)


def test_sparse_codes_missing_rows_read_errors_and_zero_are_distinct(native, monkeypatch):
    app, path = native
    fault = PFObject('Fault', 'ComOutage')
    fault_key = gl.object_key(fault)
    sweep = Sweep([
        Sub(PERIOD_START, [fault], [(3, 0.0)]),
        Sub(PERIOD_START + 900, [fault], [(0, 0.0)]),
        Sub(PERIOD_START + 1800, [fault], [(7, 0.0)]),
        Sub(PERIOD_START + 2700, [], []),
    ])

    def calculate(*_args):
        return {'C1': {'status': 'CALCULATED', 'kind': gl.N1_PRIME,
                       'elements_of': {fault_key: set()},
                       'reference': {'kept': sweep, 'window_times': [PERIOD_START, PERIOD_START + 3600],
                                     'recording_limits': {'loading': (80.0,)}}, 'scenario': None}}
    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['assessments'] = ['n-0', gl.N1_REFERENCE]
        return config
    monkeypatch.setattr(gl, 'run_case_manager', gui)
    monkeypatch.setattr(gl, 'calculate_n1', calculate)
    outcome = bridge.run_assessment(app, path)
    store = ScenarioStore(path)
    try:
        native_result = next(result for result in raw.assessment(store.db, outcome['assessment_id'])['results'] if result['kind'] == 'n-1')
        cid = raw.contingencies(store.db, native_result['id'])[0]['id']
        points = raw.series(store.db, native_result['id'], 0, cid)
        assert [(p['state'], p['value'], p['code']) for p in points] == [
            ('not_recorded', None, 3), ('value', 0.0, 0), ('read_error', None, 7), ('missing_row', None, None)]
        assert native_result['metadata']['missing_times'] == [PERIOD_START + 3600]
        assert native_result['status'] == 'incomplete'
        assert store.db.execute('SELECT COUNT(*) FROM result_values WHERE result_id=?', (native_result['id'],)).fetchone()[0] == 2
    finally:
        store.close()


def test_widget_api_reads_full_series_and_validates_pagination(native, monkeypatch):
    app, path = native
    outcome = bridge.run_assessment(app, path)
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    from app.main import app as webapp
    with TestClient(webapp) as client:
        assert client.get('/api/simulation/gridlens/assessments').json()['assessments'][0]['id'] == outcome['assessment_id']
        item = client.get('/api/simulation/gridlens/assessments/' + outcome['assessment_id']).json()
        result = item['results'][0]
        root = '/api/simulation/gridlens/results/' + result['id']
        column = client.get(root + '/columns').json()['columns'][0]
        first = client.get(root + '/series', params={'column_id': column['column_id'], 'limit': 200}).json()
        second = client.get(root + '/series', params={'column_id': column['column_id'], 'offset': 200}).json()
        assert len(first['points']) == 200 and len(second['points']) == 101
        assert first['points'][-1]['timestamp'] < second['points'][0]['timestamp']
        assert client.get(root + '/series', params={'column_id': 999}).status_code == 404
        assert client.get(root + '/series', params={'column_id': 1, 'limit': 99999}).status_code == 422
        assert client.get(root + '/series', params={'column_id': 1, 'start': 2, 'end': 1}).status_code == 422
        # The original dashboard contracts still serve the newly calculated QDS data.
        assert len(client.get('/api/simulation/facilities').json()) == 2
        assert len(client.get('/api/simulation/across-scenarios/index').json()['scenarios']) == 1


def test_failed_import_keeps_stored_runs_marks_missing_cases_and_keeps_native_results(native, monkeypatch):
    app, path = native
    original = bridge._read_qds
    calls = []

    def fail(*args):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError('storage failed')
        return original(*args)
    monkeypatch.setattr(bridge, '_read_qds', fail)
    saved = []
    with pytest.raises(RuntimeError, match='storage failed'):
        bridge.run_assessment(app, path, lambda *args: saved.append(args))
    store = ScenarioStore(path)
    # REF was committed before the case failed; nothing of the failed case is visible.
    assert saved == [(1, 2, 'QDS REF', 0)]
    assert store.db.execute('SELECT COUNT(*) FROM analysis_runs').fetchone()[0] == 1
    assert store.overview()['scenarios'] == []
    [assessment] = raw.assessments(store.db)
    case = store.db.execute('SELECT status, reason FROM cases WHERE assessment_id=?', (assessment['id'],)).fetchone()
    assert case['status'] == 'IMPORT FAILED' and 'storage failed' in case['reason']
    store.close()
    assert len(app.study.copies) == 2 and all(not result.deleted for result in app.study.copies)


def test_cases_are_listed_one_by_one_while_the_import_continues(native, monkeypatch):
    app, path = native
    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['cases'].append({'id': 'C2', 'name': 'Only chosen', 'outages': [config['cases'][0]['outages'][0]]})
        return config
    monkeypatch.setattr(gl, 'run_case_manager', gui)
    listed = []

    def saved(done, total, detail, scenarios):
        store = ScenarioStore(path)
        try:
            listed.append((detail, scenarios, len(store.overview()['scenarios'])))
        finally:
            store.close()
    bridge.run_assessment(app, path, saved)
    # Another connection (the dashboard) sees every case as soon as it is stored.
    assert listed == [('QDS REF', 0, 0), ('QDS C1', 1, 1), ('QDS C2', 2, 2)]


def test_starter_starts_dashboard_early_shows_it_after_the_first_case_and_never_on_cancel(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('gridlens_starter', ROOT / 'powerfactory/start_assessment.py')
    starter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(starter)
    monkeypatch.setattr(starter, 'prepare_imports', lambda: None)
    monkeypatch.setattr(starter, 'ensure_installation', lambda app: None)
    monkeypatch.setattr(starter, 'preflight', lambda database: 50.0)
    monkeypatch.setattr(gl, 'load_qt', lambda: None)
    monkeypatch.setenv('OA_DATABASE', str(tmp_path / 'starter.sqlite3'))
    monkeypatch.setitem(sys.modules, 'powerfactory', type('PF', (), {'GetApplication': staticmethod(lambda: App())}))
    import dashboard_launcher
    order = []
    monkeypatch.setattr(dashboard_launcher, 'validate_installation', lambda *a: None)
    monkeypatch.setattr(dashboard_launcher, 'start_dashboard', lambda *a, **k: order.append('start') or {'port': 8765})
    monkeypatch.setattr(dashboard_launcher, 'wait_for_dashboard',
                        lambda *a, **k: order.append('show') or {'url': 'http://127.0.0.1:8765', 'lan_urls': [], 'notes': []})
    monkeypatch.setattr(dashboard_launcher, 'stop_started_dashboard', lambda *a: order.append('stop'))

    def calculate(app, database, on_saved):
        order.append('calculate')
        on_saved(1, 3, 'QDS REF', 0)
        on_saved(2, 3, 'QDS C1', 1)
        order.append('rest of the import')
        on_saved(3, 3, 'QDS C2', 2)
        return {'cases': 2, 'assessment_id': 'run'}
    monkeypatch.setattr(starter, 'run_assessment', calculate)
    assert starter.main()['url'] == 'http://127.0.0.1:8765'
    assert order == ['start', 'calculate', 'show', 'rest of the import']
    order.clear()
    monkeypatch.setattr(starter, 'run_assessment', lambda *a: (_ for _ in ()).throw(gl.OutageAssessmentCancelled('cancelled')))
    assert starter.main() is None
    assert order == ['start', 'stop']


def test_reused_cases_keep_widget_series_and_kept_runs_do_not_recalculate(native, monkeypatch):
    app, path = native
    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['cases'].append(dict(config['cases'][0], id='C2', name='Independent copy'))
        return config
    monkeypatch.setattr(gl, 'run_case_manager', gui)
    first = bridge.run_assessment(app, path)
    assert app.qds.execute_calls == 2
    store = ScenarioStore(path)
    details = raw.assessment(store.db, first['assessment_id'])
    assert len(details['results']) == 3
    alias = next(result for result in details['results'] if result['case_id'] == 'C2')
    assert len(raw.series(store.db, alias['id'], raw.columns(store.db, alias['id'])[0]['column_id'], '')) == 301
    store.close()

    def kept(*args, **kwargs):
        records, config, period, config_path = args[:4]
        editor = gl.CaseEditor(records, gui(*args, **kwargs), period, kept=[first['native_run_id']])
        editor.set_evaluate_stamp(first['native_run_id'])
        return dict(editor.config, evaluate_stamp=first['native_run_id'])
    # The normal dialog returns a config and obtain_case_request reads the selected stamp from it.
    monkeypatch.setattr(gl, 'run_case_manager', kept)
    second = bridge.run_assessment(app, path)
    assert second['native_run_id'] == first['native_run_id']
    assert app.qds.execute_calls == 2


@pytest.mark.parametrize('n0,count,batch_size', [(True, 4, 2000), (False, 1, 2000), (True, 4, 2), (False, 2001, 2000)])
def test_native_n1_and_n1_prime_run_and_restore_before_raw_import(native, monkeypatch, n0, count, batch_size):
    app, path = native
    selected, other = app.outages
    step = 900 if n0 else 3600
    selected.starttime, selected.endtime = PERIOD_START, PERIOD_START + count * step
    switched = PFObject('Outaged line', 'ElmLne')
    selected.components = [switched]
    kept_fault = PFObject('Monitored fault', 'ComOutage', outserv=0)
    off_fault = PFObject('Already outaged fault', 'ComOutage', outserv=0)
    kept_fault.GetObject = lambda index: PFObject('Other line', 'ElmLne') if index == 0 else None
    off_fault.GetObject = lambda index: switched if index == 0 else None

    class Analysis(PFObject):
        def __init__(self):
            super().__init__('Native CA', 'ComSimoutage', isPlannedOutages=1, loadmax=80.0,
                             vlmin=0.95, vlmax=1.05, calcPeriod=4, startTime=0, endTime=1,
                             stepSize=1, stepUnit=2, stepNumber=1, iEnableTS=1)
            self.calls = []
            self.p_rescnt = Sweep([])

        def GetContents(self, pattern='*'):
            return [kept_fault, off_fault] if pattern in ('*', '*.ComOutage') else []

        def Execute(self):
            step = self.stepSize * gl.STEP_UNIT_SECONDS[self.stepUnit]
            times = list(range(self.startTime, self.endTime, int(step)))
            self.calls.append((self.isPlannedOutages, times, selected.outserv, other.outserv))
            faults = [kept_fault] if self.isPlannedOutages else [kept_fault, off_fault]
            self.p_rescnt = Sweep([Sub(t, faults, [(0, 110.0 if self.isPlannedOutages else 90.0)] * len(faults)) for t in times])
            return 0

    if not n0:
        get = app.GetFromStudyCase
        app.GetFromStudyCase = lambda name: None if name == 'ComStatsim' else get(name)
    ca = Analysis()
    monkeypatch.setattr(gl, '_n1_command', lambda *args: (ca, None))
    contents = app.study.GetContents
    app.study.GetContents = lambda pattern='*', *args: [ca] if pattern == '*.ComSimoutage' else contents(pattern, *args)

    def gui(records, *_args, **_kwargs):
        config = gl.empty_case_config()
        config['assessments'] = (['n-0'] if n0 else []) + ['n-1', "(n-1)'"]
        config['cases'] = [{'id': 'C1', 'name': 'Native sweeps', 'outages': [record['key'] for record in records if record['name'] == 'Chosen']}]
        config['settings'] = {'max_n1_times': batch_size}
        return config
    monkeypatch.setattr(gl, 'run_case_manager', gui)
    committed = []
    read_part = bridge._read_sweep_part

    def observe_commit(db, obj, result_id, *args):
        from sqlite3 import connect
        with closing(connect(path)) as reader:
            committed.append(reader.execute('SELECT COUNT(*) FROM result_times WHERE result_id=?', (result_id,)).fetchone()[0])
        return read_part(db, obj, result_id, *args)

    monkeypatch.setattr(bridge, '_read_sweep_part', observe_commit)
    outcome = bridge.run_assessment(app, path)
    expected_times = [PERIOD_START + index * step for index in range(count)]
    batches = [expected_times[index:index + batch_size] for index in range(0, count, batch_size)]
    assert app.qds.execute_calls == (2 if n0 else 0)
    assert ca.calls == [(0, batch, 0, 1) for batch in batches] + [(1, batch, 0, 1) for batch in batches]
    assert committed == list(range(0, count, batch_size)) * 2
    assert (ca.isPlannedOutages, ca.startTime, ca.endTime, ca.stepSize, ca.stepUnit, ca.stepNumber) == (1, 0, 1, 1, 2, 1)
    assert [outage.outserv for outage in app.outages] == [0, 1]
    store = ScenarioStore(path)
    details = raw.assessment(store.db, outcome['assessment_id'])
    assert {result['kind'] for result in details['results']} == ({'QDS'} if n0 else set()) | {'n-1', "(n-1)'"}
    assert len(store.overview()['scenarios']) == 1
    n1, prime = [next(result for result in details['results'] if result['kind'] == kind) for kind in ('n-1', "(n-1)'")]
    for result in (n1, prime):
        assert result['status'] == 'completed'
        assert result['metadata']['calculated_times'] == expected_times
        if count > batch_size:
            assert result['metadata']['imported_batches'] == len(batches)
    assert len(raw.contingencies(store.db, n1['id'])) == len(raw.contingencies(store.db, prime['id'])) == 2
    cid = bridge.identifier(gl.object_key(off_fault))
    assert all(point['state'] == 'missing_row' for point in raw.series(store.db, prime['id'], 0, cid))
    assert store.db.execute('SELECT COUNT(*) FROM lodf').fetchone()[0] == 0
    store.close()
    # The n-1 pairs: which contingency overloads which branch, before (the QDS of C1) and after.
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    from app.main import app as web
    with TestClient(web) as client:
        index = client.get('/api/simulation/gridlens/sweeps', params={'analysis': outcome['assessment_id']}).json()
        assert index['analysis'] == outcome['assessment_id']
        assert index['scenarios'][0]['case_id'] == 'C1'
        assert {r['kind'] for r in index['scenarios'][0]['sweeps']} == {'n-1', "(n-1)'"}
        # The scenario catalogue lists the case with or without QDS and says which evaluations it has.
        [listed] = client.get('/api/simulation/across-scenarios/index', params={'analysis': outcome['assessment_id']}).json()['scenarios']
        assert listed['id'] == outcome['assessment_id'] + '-C1'
        assert listed['qds'] is n0
        assert listed['evaluations'] == (['qds'] if n0 else []) + ['n-1', "(n-1)'"]
        if not n0:
            assert listed['status'] is None and listed['quality'] == {'REF': None, 'OUTAGE': None}
            # The time-series payload leaves it out: there are no QDS values to reduce.
            assert client.get('/api/simulation/across-scenarios', params={'analysis': outcome['assessment_id']}).json()['scenarios'] == []
        assert client.get('/api/simulation/gridlens/sweeps', params={'analysis': 'another-calculation'}).json()['scenarios'] == []
        url = '/api/simulation/scenarios/{}-C1/n1-pairs'.format(outcome['assessment_id'])
        # (n-1)': 110 % after 'Monitored fault' at every study time; before it the QDS of C1 (90 %).
        [pair] = client.get(url).json()['pairs']
        assert (pair['contingency'], pair['post'], pair['pre'], pair['limit']) == ('Monitored fault', 110.0, 90.0 if n0 else None, 100.0)
        assert pair['hours_over'] == count * step / 3600 and pair['t'] in expected_times
        # n-1 stays below the limit: no pair.
        assert client.get(url, params={'kind': 'n-1'}).json()['total_pairs'] == 0
        source = client.get('/api/simulation/gridlens/assessments/' + outcome['assessment_id']).json()
        assert source['evaluations']['C1']['status'] == 'not_evaluated'  # PowerFactory only calculates and exports
        response = client.get('/api/simulation/gridlens/results/' + prime['id'] + '/extremes')
        assert response.status_code == 200
        assert response.json()['rows'][0]['high'] == 110.0
        assert client.get('/api/simulation/gridlens/results/' + prime['id'] + '/extremes', params={'limit': 0}).status_code == 422

    if n0 and count > batch_size:
        def kept(records, config, period, *_args, **kwargs):
            chosen = gl.CaseEditor(records, gui(records), period, kept=[outcome['native_run_id']])
            chosen.set_evaluate_stamp(outcome['native_run_id'])
            return dict(chosen.config, evaluate_stamp=outcome['native_run_id'])

        monkeypatch.setattr(gl, 'run_case_manager', kept)
        reopened = bridge.run_assessment(app, path)
        assert len(ca.calls) == 2 * len(batches)
        with closing(ScenarioStore(path)) as store:
            reopened_results = raw.assessment(store.db, reopened['assessment_id'])['results']
            reopened_sweeps = [result for result in reopened_results if result['kind'] != 'QDS']
            assert len(reopened_sweeps) == 2
            assert all(result['status'] == 'completed' and result['metadata']['calculated_times'] == expected_times
                       for result in reopened_sweeps)








@pytest.mark.parametrize('form', ['pair', 'direct', 'index', 'axis_index', 'legacy', 'default_axis'])
def test_contingency_identity_supports_documented_axis_and_object_index(form):
    fault = PFObject('Fault A', 'ComOutage')

    class NativeAxis:
        def GetObjectValue(self, row, *column):
            assert row == 4
            if form == 'legacy' and column:
                raise TypeError('only one argument')
            if form == 'default_axis' and column:
                return 2, None
            if form in ('legacy', 'default_axis', 'pair'):
                return 0, fault
            if form == 'direct':
                return fault
            return (0, -7) if form == 'index' else (3, None)

        def GetValue(self, row, column):
            assert column == -1  # Never treat a monitored loading value as the row axis.
            return 0, -7

        def GetObj(self, index):
            assert index == -7  # No row-number, sign or off-by-one guesses.
            return fault

    found, _diagnostic = gl.contingency_row_object(NativeAxis(), 4)
    assert found is fault


def test_calculation_name_groups_cases_and_survives_archive(native, monkeypatch, tmp_path):
    app, path = native
    original = gl.run_case_manager
    name = 'Winterplanung – Nord'

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['analysis_name'] = name
        return config

    monkeypatch.setattr(gl, 'run_case_manager', gui)
    first = bridge.run_assessment(app, path)
    name = 'Sommerplanung – Süd'
    second = bridge.run_assessment(app, path)
    with closing(ScenarioStore(path)) as store:
        assert raw.assessment(store.db, first['assessment_id'])['name'] == 'Winterplanung – Nord'
        assert raw.assessment(store.db, second['assessment_id'])['name'] == 'Sommerplanung – Süd'
        from app.simulation import across, compare
        assert {item['name'] for item in across.analyses(store.db)} == {'Winterplanung – Nord', 'Sommerplanung – Süd'}
        assert compare._analysis(store.db, first['assessment_id'])['name'] == 'Winterplanung – Nord'
        assert raw.assessment(store.db, first['assessment_id'])['cases'][0]['case_id'] == 'C1'
    from app.archive.parquet import export_analysis, import_analysis
    archive = export_analysis(path, first['assessment_id'], tmp_path / 'archives')
    restored = tmp_path / 'named.sqlite3'
    import_analysis(archive, restored)
    with closing(ScenarioStore(restored)) as store:
        assert raw.assessment(store.db, first['assessment_id'])['name'] == 'Winterplanung – Nord'


def test_unresolved_contingency_rows_are_retained_without_inventing_identity(native, monkeypatch, tmp_path):
    app, path = native
    fault = PFObject('Known fault', 'ComOutage')
    fault_key = gl.object_key(fault)
    sweep = Sweep([Sub(PERIOD_START, [fault, None], [(0, 110.0), (0, 145.0)])])

    def calculate(*args, **kwargs):
        return {'C1': {'status': 'CALCULATED', 'kind': gl.N1_REFERENCE,
                       'elements_of': {fault_key: set()},
                       'reference': {'kept': sweep, 'window_times': [PERIOD_START]}, 'scenario': None}}

    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['analysis_name'] = 'Identity diagnostics'
        config['assessments'] = ['n-0', gl.N1_REFERENCE]
        return config

    monkeypatch.setattr(gl, 'run_case_manager', gui)
    monkeypatch.setattr(gl, 'calculate_n1', calculate)
    outcome = bridge.run_assessment(app, path)
    with closing(ScenarioStore(path)) as store:
        detail = raw.assessment(store.db, outcome['assessment_id'])
        native = next(row for row in detail['results'] if row['kind'] == 'n-1')
        assert native['status'] == 'incomplete' and native['metadata']['unresolved_rows'] == 1
        assert len(raw.contingencies(store.db, native['id'])) == 1
        [row] = store.db.execute('SELECT * FROM unresolved_rows WHERE result_id=?', (native['id'],))
        assert row['row_index'] == 1 and json.loads(row['cells'])[0]['value'] == 145.0
        assert json.loads(row['diagnostic'])
        assert store.db.execute('SELECT COUNT(*) FROM result_values WHERE result_id=?', (native['id'],)).fetchone()[0] == 1
        assert len(store.overview()['scenarios']) == 1
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    from app.main import app as web
    with TestClient(web) as client:
        body = client.get('/api/simulation/gridlens/results/' + native['id'] + '/unresolved-rows').json()
        assert body['total'] == 1 and body['rows'][0]['cells'][0]['value'] == 145.0
    from app.archive.parquet import export_analysis, import_analysis
    archive = export_analysis(path, outcome['assessment_id'], tmp_path / 'archives')
    restored = tmp_path / 'unresolved.sqlite3'
    import_analysis(archive, restored)
    with closing(ScenarioStore(restored)) as store:
        assert store.db.execute('SELECT COUNT(*) FROM unresolved_rows').fetchone()[0] == 1


def test_calculation_name_validation_accepts_older_configs_and_rejects_invalid_names():
    config = gl.empty_case_config()
    config.pop('analysis_name')
    assert not gl.validate_case_config(config)
    for value in (None, 14, 'X' * 121):
        config['analysis_name'] = value
        assert any('calculation name' in problem for problem in gl.validate_case_config(config))
    config['analysis_name'] = 'Netzplanung – Woche 42'
    assert not gl.validate_case_config(config)


def test_duplicate_contingency_rows_preserve_both_values_and_only_skip_the_colliding_time(native, monkeypatch):
    app, path = native
    repeated = PFObject('Repeated fault', 'ComOutage')
    same_identity = PFObject('Repeated fault', 'ComOutage')
    other = PFObject('Separate fault', 'ComOutage')
    later = PERIOD_START + 900
    sweep = Sweep([
        Sub(PERIOD_START, [repeated, other, same_identity], [(0, 145.0), (0, 110.0), (0, 155.0)]),
        Sub(later, [repeated, other], [(0, 120.0), (0, 112.0)]),
    ])
    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['assessments'] = ['n-0', gl.N1_REFERENCE]
        return config

    monkeypatch.setattr(gl, 'run_case_manager', gui)
    monkeypatch.setattr(gl, 'calculate_n1', lambda *args, **kwargs: {
        'C1': {'status': 'CALCULATED', 'kind': gl.N1_REFERENCE, 'scenario': None,
               'reference': {'kept': sweep, 'window_times': [PERIOD_START, later]}}})
    outcome = bridge.run_assessment(app, path)
    with closing(ScenarioStore(path)) as store:
        detail = raw.assessment(store.db, outcome['assessment_id'])
        assert detail['status'] == 'complete'
        result = next(row for row in detail['results'] if row['kind'] == 'n-1')
        assert result['status'] == 'incomplete'
        assert result['metadata']['unresolved_rows'] == result['metadata']['duplicate_contingency_rows'] == 2
        assert result['metadata']['calculated_times'] == [PERIOD_START, later]
        assert '2 rows share a contingency identity' in result['reason']
        rows = store.db.execute(
            'SELECT t,row_index,diagnostic,cells FROM unresolved_rows WHERE result_id=? ORDER BY row_index',
            (result['id'],),
        ).fetchall()
        assert [(t, index, json.loads(cells)[0]['value']) for t, index, _, cells in rows] == [
            (PERIOD_START, 0, 145.0), (PERIOD_START, 2, 155.0),
        ]
        assert all(json.loads(diagnostic)[-1]['rows_with_identity'] == 2 for _, _, diagnostic, _ in rows)
        assert all(json.loads(diagnostic)[-1]['contingency_path'] == gl.object_key(repeated)
                   for _, _, diagnostic, _ in rows)
        pairs = raw.n1_pairs(store.db, outcome['assessment_id'] + '-C1', kind='n-1')['pairs']
        assert {pair['contingency']: (pair['post'], pair['hours_over']) for pair in pairs} == {
            'Repeated fault': (120.0, 0.25), 'Separate fault': (112.0, 0.5),
        }


def test_identity_resolution_rejects_monitored_equipment_and_retains_diagnostics():
    owner = PFObject('Line A', 'ElmLne')
    axis = type('Axis', (), {'GetObjectValue': lambda *args: (0, owner),
                            'GetValue': lambda *args: (0, 90.0), 'GetObj': lambda *args: owner})()
    found, diagnostics = gl.contingency_row_object(axis, 0)
    assert found is None
    assert any(item.get('class') == 'ElmLne' for item in diagnostics)


def test_indexed_contingency_identity_is_read_by_the_import(native, monkeypatch):
    app, path = native
    fault = PFObject('Indexed fault', 'ComOutage')
    fault_key = gl.object_key(fault)

    class IndexedSub(Sub):
        def GetObjectValue(self, row, column=-1):
            return 0, -row - 1

        def GetObj(self, index):
            assert index < 0
            return self.faults[-index - 1]

    sweep = Sweep([IndexedSub(PERIOD_START, [fault], [(0, 110.0)])])
    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['analysis_name'] = 'Indexed native result'
        config['assessments'] = ['n-0', gl.N1_REFERENCE]
        return config

    monkeypatch.setattr(gl, 'run_case_manager', gui)
    monkeypatch.setattr(gl, 'calculate_n1', lambda *a, **k: {
        'C1': {'status': 'CALCULATED', 'kind': gl.N1_REFERENCE, 'elements_of': {fault_key: set()},
               'reference': {'kept': sweep, 'window_times': [PERIOD_START]}, 'scenario': None}})
    outcome = bridge.run_assessment(app, path)
    with closing(ScenarioStore(path)) as store:
        detail = raw.assessment(store.db, outcome['assessment_id'])
        result = next(row for row in detail['results'] if row['kind'] == 'n-1')
        assert result['status'] == 'completed' and result['metadata']['unresolved_rows'] == 0
        assert raw.contingencies(store.db, result['id'])[0]['path'] == fault_key


def test_case_manager_requires_name_before_starting_calculation():
    from types import SimpleNamespace
    events = []
    dialog = object.__new__(gl.CaseManagerDialog)
    dialog.analysis_name = SimpleNamespace(text=lambda: '   ', setFocus=lambda: events.append('focus'))
    dialog.finish_editing = lambda: None
    dialog.error = lambda *args: events.append('error')
    dialog.show_page = lambda *args: events.append('cases page')
    dialog._settings_ready = lambda *a: pytest.fail('Must not start calculation without its name')
    dialog.start()
    assert events == ['error', 'cases page', 'focus']


def test_n1_index_does_not_need_qds_or_read_measurement_cells(native, monkeypatch):
    import sqlite3
    app, path = native
    # A QDS-only calculation has no native n-1 choices.
    first = bridge.run_assessment(app, path)
    with closing(ScenarioStore(path)) as store:
        assert raw.sweep_index(store.db, first['assessment_id'])['scenarios'] == []
        def authorize(action, table, *args):
            return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_READ and table in ('result_values', 'analysis_values') else sqlite3.SQLITE_OK
        store.db.set_authorizer(authorize)
        assert raw.sweep_index(store.db, first['assessment_id'])['analysis'] == first['assessment_id']


def test_default_variables_and_parallel_computation_are_set_for_the_run_and_restored(native):
    """As main_qt.py: missing default variables are added to the bound result object and parallel computation is
    switched on before the QDS runs; both are put back in the restore step."""
    app, path = native
    app.qds.iEnableParal = 0
    seen = []
    execute = app.qds.Execute

    def recording_execute():
        selected = {(m.classnm, v) for m in app.original_result.monitors for v in m.vars}
        seen.append((app.qds.iEnableParal, selected))
        return execute()

    app.qds.Execute = recording_execute
    bridge.run_assessment(app, path)
    assert seen and all(parallel == 1 for parallel, _ in seen)
    assert all(set(gl.DEFAULT_VARIABLES) <= selected for _, selected in seen)
    assert app.qds.iEnableParal == 0
    # Only the variable sets the Multi-Source Intelligence Dashboard added are removed; the user's own selection stays.
    assert {(m.classnm, tuple(m.vars)) for m in app.original_result.monitors} == {
        ('ElmLne', ('c:loading',)), ('ElmTerm', ('m:u',))}


def test_power_and_current_of_branches_and_injections_are_recorded_next_to_loading_and_voltage():
    recorded = set(gl.DEFAULT_VARIABLES)
    for kind, side in (('ElmLne', 'bus1'), ('ElmTr2', 'bushv'), ('ElmLod', 'bus1'), ('ElmSym', 'bus1')):
        assert {(kind, 'm:P:' + side), (kind, 'm:Q:' + side), (kind, 'm:I:' + side)} <= recorded
    # The assessed variables come first, so a refused extra variable never costs the assessment.
    assert gl.DEFAULT_VARIABLES[:4] == gl.ASSESSMENT_VARIABLE_SET
    assert not any(kind == 'ElmTerm' and variable != 'm:u' for kind, variable in recorded)
    stored = {bridge.STANDARD_METRICS[variable] for _kind, variable in recorded}
    assert stored == {'loading', 'voltage', 'active_power', 'reactive_power', 'current'}


@pytest.mark.parametrize('value, expected', [
    (['_17086487-56ba-4979-b8de-064025a6b4da'], '_17086487-56ba-4979-b8de-064025a6b4da'),
    ('  _abc  ', '_abc'), (['', '_abc', '_abc'], '_abc'),
    ([], None), ([''], None), (None, None), (['_a', '_b'], None), (5, None),
])
def test_the_mrid_is_the_cim_rdf_id_and_never_guessed(value, expected):
    assert bridge.cim_rdf_id(PFObject('Line 1', 'ElmLne', cimRdfId=value)) == expected
    assert bridge.cim_rdf_id(PFObject('Line 1', 'ElmLne')) is None


def test_the_import_stores_the_mrid_beside_the_unchanged_element_key(native):
    app, path = native
    result = app.original_result
    owners = {id(owner): owner for owner in getattr(result, 'objects', ()) if getattr(owner, 'kind', '') == 'ElmLne'}
    lines = list(owners.values()) or [obj for obj in app.GetCalcRelevantObjects('*.ElmLne')]
    assert lines, 'the fixture has no line'
    lines[0].cimRdfId = ['_line-mrid']
    outcome = bridge.run_assessment(app, path)
    with closing(ScenarioStore(path)) as store:
        rows = dict(store.db.execute('SELECT name, mrid FROM elements WHERE assessment_id=? AND class_name=?',
                                     (outcome['assessment_id'], 'ElmLne')))
    assert rows[lines[0].loc_name] == '_line-mrid'
    assert all(mrid is None for name, mrid in rows.items() if name != lines[0].loc_name)


class UnconvergedResult(Result):
    """A QDS result whose step 4 PowerFactory flags as not converged (b:noconv) although it still holds numbers,
    and whose step 6 holds only NaN although PowerFactory does not flag it."""

    def __init__(self, rows=301, qds=None):
        super().__init__(rows, qds)
        self.variables = self.variables + ('b:noconv',)
        self.objects = self.objects + (self.time,)
        self.units = self.units + ('',)

    def _fill(self, rows):
        nan = float('nan')
        loading = [nan if row == 6 else 95.0 if row == 4 else 90.0 for row in range(rows)]
        voltage = [nan if row == 6 else 1.0 for row in range(rows)]
        flag = [1.0 if row == 4 else 0.0 for row in range(rows)]
        self.columns = ([index / 4 for index in range(rows)], loading, voltage, [0.0] * rows, flag)


def test_unconverged_steps_are_kept_on_the_axis_but_never_shown_or_evaluated(native):
    from app.simulation import quality, values
    app, path = native
    app.qds.results = app.original_result = UnconvergedResult(qds=app.qds)
    bridge.run_assessment(app, path)
    store = ScenarioStore(path)
    try:
        runs = store.db.execute("SELECT a.id, a.status, n.note FROM analysis_runs a JOIN run_notes n ON n.run_id=a.id").fetchall()
        assert len(runs) == 2 and all(status == 'not_converged' and 'did not converge' in note for _id, status, note in runs)
        for run_id, _status, _note in runs:
            times = [t for (t,) in store.db.execute('SELECT t FROM run_times WHERE run_id=? ORDER BY t', (run_id,))]
            assert len(times) == 301  # the steps stay on the time axis ...
            failed, empty = [times[4]], times[6]  # only PowerFactory's flag decides what did not converge
            rows = values.query(store.db, run_id, 'SELECT v.t, v.value FROM analysis_series s JOIN analysis_values v '
                                'ON v.series_id=s.id WHERE s.run_id=? ORDER BY v.t', (run_id,))
            assert all(value is None for t, value in rows if t == times[4])  # flagged: no value at all
            # not flagged: exactly the NaN columns (loading, voltage) have no value, the rest is kept as delivered
            assert [value for t, value in rows if t == empty].count(None) == 2
            assert all(value is not None for t, value in rows if t not in (times[4], empty))
            figures = dict(store.db.execute('SELECT t, loading_max FROM run_times WHERE run_id=?', (run_id,)))
            assert figures[times[4]] is None and figures[times[6]] is None and figures[times[5]] == 90.0
            checked = quality.run_quality(store.db, run_id)
            assert checked['not_converged'] == 1 and checked['not_converged_times'] == failed
            assert checked['convergence_source'] == 'solver'  # PowerFactory's own flag was read
            # The failed step is one state of the step; the unflagged empty step is reported as missing values.
            assert checked['steps_with_missing'] == 1
        metadata = json.loads(store.db.execute("SELECT metadata FROM assessment_results WHERE kind='QDS' LIMIT 1").fetchone()[0])
        assert metadata['nonconverged_flag'] is True and len(metadata['not_converged_times']) == 1
    finally:
        store.close()


@pytest.mark.parametrize('result, warned', [(Result, True), (UnconvergedResult, False)])
def test_results_without_the_convergence_flag_are_named_in_the_powerfactory_log(native, result, warned):
    app, path = native
    app.qds.results = app.original_result = result(qds=app.qds)
    bridge.run_assessment(app, path)
    warnings = [line for line in app.messages if 'WARNING' in line and 'b:noconv' in line]
    assert len(warnings) == (1 if warned else 0)  # one line for the whole import, not one per case
    if warned:
        assert '2 of 2 QDS results' in warnings[0]


class Refusing(PFObject):
    """An object that does not take a new value for the given attributes."""

    def __init__(self, *refused):
        super().__init__('Kept', 'ElmRes')
        self.__dict__['refused'] = refused  # set last: the base class still writes its attributes

    def __setattr__(self, name, value):
        if name in self.__dict__.get('refused', ()):
            raise RuntimeError('read only')
        super().__setattr__(name, value)


class Copying:
    def __init__(self, copy):
        self.copy = copy

    def AddCopy(self, _obj):
        return self.copy


@pytest.fixture
def pf_log(monkeypatch):
    app = App()
    monkeypatch.setattr(gl, 'RUN_CONTEXT', {})
    gl.reset_run_context()
    gl.RUN_CONTEXT['logger'] = gl.RunLogger(app)
    return lambda: [line for line in app.messages if 'WARNING' in line]


def test_a_result_that_cannot_be_kept_or_marked_is_named_in_the_log(pf_log):
    assert gl.keep_copy(Copying(None), PFObject('Sweep', 'ElmRes'), 'Kept', 'mark') is None
    assert len(pf_log()) == 1 and "no copy 'Kept'" in pf_log()[0]
    assert gl.keep_copy(Copying(Refusing('desc')), PFObject('Sweep', 'ElmRes'), 'Kept', 'mark') is not None
    assert len(pf_log()) == 2 and 'mark' in pf_log()[1]
    gl.mark_result_object(Refusing('desc'), 'C1', 'abc')
    assert len(pf_log()) == 3 and 'C1' in pf_log()[2]


def test_an_error_the_case_manager_cannot_show_still_reaches_the_log(pf_log):
    dialog = gl.CaseManagerDialog.__new__(gl.CaseManagerDialog)  # its window cannot open: no Qt
    dialog.qt = dialog.window = None
    dialog.report_error(ValueError, ValueError('broken table'), None)
    assert len(pf_log()) == 1 and 'broken table' in pf_log()[0]


def test_a_tidy_up_step_that_fails_is_named_once_per_run(pf_log, monkeypatch):
    class Stuck:
        def Delete(self):
            raise RuntimeError('object is locked')

    for _ in range(3):
        monkeypatch.setattr(gl, 'COLUMN_BUFFER', Stuck())
        gl.close_column_buffer()
    assert len(pf_log()) == 1 and 'object is locked' in pf_log()[0]


def test_grids_that_cannot_be_read_are_named_in_the_log(pf_log):
    assert gl.project_grids(object()) == []
    assert len(pf_log()) == 2 and all('grids' in line for line in pf_log())


def test_a_failed_import_that_cannot_be_marked_says_so_and_keeps_its_own_error(native, monkeypatch):
    app, path = native
    recovered = []

    def recover(*_args):
        recovered.append(True)
        if len(recovered) > 1:  # the first call is the normal one at the start of the import
            raise OSError('database is locked')

    def broken(*_args, **_kwargs):
        raise ValueError('unreadable result')
    monkeypatch.setattr(bridge.imports, 'recover', recover)
    monkeypatch.setattr(bridge, '_read_qds', broken)
    with pytest.raises(ValueError, match='unreadable result'):
        bridge.run_assessment(app, path)
    assert [line for line in app.messages if 'WARNING' in line and 'database is locked' in line]


def outage_warnings(app):
    return [line for line in app.messages if 'WARNING' in line and 'outage' in line.lower() and 'Case ' in line]


def test_a_planned_outage_that_changes_nothing_is_named_in_the_powerfactory_log(native):
    app, path = native  # the fixture's case result equals REF
    bridge.run_assessment(app, path)
    lines = outage_warnings(app)
    assert lines and all('Both outages' in line and 'has no effect' in line for line in lines)


def test_an_outage_that_stays_off_after_its_window_is_named_in_the_powerfactory_log(native, monkeypatch):
    app, path = native
    finding = {'scenario': 'x', 'name': 'Both outages', 'outage': 'Chosen', 'finding': 'persists', 'hours': 36.0}
    monkeypatch.setattr(bridge.across, 'quality_timeline', lambda *a, **k: {'outage_findings': [finding] * 25})
    bridge.run_assessment(app, path)
    lines = outage_warnings(app)
    assert "outage 'Chosen' stays in effect for 36 h after its window" in lines[0]
    assert len(lines) == 20 and any('5 more' in line for line in app.messages)  # the log stays readable


def test_an_outage_check_that_fails_never_fails_the_stored_import(native, monkeypatch):
    app, path = native

    def broken(*_args, **_kwargs):
        raise OSError('values file is locked')
    monkeypatch.setattr(bridge.across, 'quality_timeline', broken)
    outcome = bridge.run_assessment(app, path)
    assert outcome['qds_results'] == 2
    assert any('WARNING' in line and 'values file is locked' in line for line in app.messages)


def test_case_and_study_case_descriptions_reach_the_scenario_index_and_old_files_read_as_none(native, monkeypatch):
    app, path = native
    app.study.desc = ['Winter peak, reviewed 2026-11']
    original = gl.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['cases'][0]['description'] = '  Both lines out for the transformer replacement.  '
        return config

    monkeypatch.setattr(gl, 'run_case_manager', gui)
    outcome = bridge.run_assessment(app, path)
    from app.simulation import across
    with closing(ScenarioStore(path)) as store:
        index = across.scenario_index(store)
        assert index['scenarios'][0]['description'] == 'Both lines out for the transformer replacement.'
        provenance = store.overview()['scenarios'][0]['provenance']
        assert provenance['study_case_description'] == 'Winter peak, reviewed 2026-11'
        assert store.overview()['scenarios'][0]['description'] == 'Both lines out for the transformer replacement.'
        # A file written before the description was kept has neither key in its provenance: it reads as None.
        payload = json.loads(store.db.execute('SELECT payload FROM scenario_provenance').fetchone()[0])
        payload.pop('description')
        payload.pop('study_case_description')
        with store.db:
            store.db.execute('UPDATE scenario_provenance SET payload=?', (json.dumps(payload),))
        older = across.scenario_index(store, outcome['assessment_id'])
        assert older['scenarios'][0]['description'] is None


def test_scenarios_without_a_description_have_none(native):
    app, path = native
    bridge.run_assessment(app, path)
    from app.simulation import across
    with closing(ScenarioStore(path)) as store:
        index = across.scenario_index(store)
        assert index['scenarios'][0]['description'] is None
        assert 'study_case_description' not in store.overview()['scenarios'][0]['provenance']
        assert store.overview()['scenarios'][0]['description'] is None
