"""Data failures must be complete, actionable, scoped and atomic at the real boundaries."""

import json
import sqlite3

from fastapi.testclient import TestClient
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.analysis.validation import inspect_database, validate_bundle
from app.analysis.repository import AnalysisRepository
from app.core.validation import DataValidationError, report_json
from app.simulation import settings, values
from app.simulation.store import ScenarioStore
from tests.test_analysis import bundle
from tests import large_dataset
from tests.gridlens_fixture import App


def test_bundle_collects_missing_types_units_times_and_references_before_writing(tmp_path):
    data = bundle().model_dump(mode='json')
    del data['run']['project']
    del data['samples'][0]['value']
    data['samples'][0]['loading_percent'] = '87 %'
    data['samples'][1].update(value='ninety', timestamp='yesterday', element_id='missing')
    data['metrics'][0]['unit'] = 'MW'
    repo = AnalysisRepository(str(tmp_path / 'input.sqlite3'))
    try:
        with pytest.raises(DataValidationError) as failure:
            repo.import_bundle(data)
        report = failure.value.report
        fields = {i['field'] for i in report['issues']}
        assert {'run.project', 'samples.0.value', 'samples.0.loading_percent', 'samples.1.value',
                'samples.1.timestamp', 'samples.1.element_id', 'metrics.0.unit'} <= fields
        assert report['status'] == 'invalid' and report['errors'] >= 7
        assert all(i['expected'] and i['solution'] for i in report['issues'])
        assert any('loading_percent' in i['solution'] for i in report['issues'])
        assert json.loads(report_json(report))['file'] == 'input.sqlite3'
        assert repo.runs() == []
    finally:
        repo.close()


@pytest.mark.parametrize('value', ['87.5', '87.5 %', True, float('inf'), float('nan'), -1])
def test_loading_must_be_a_finite_nonnegative_number(value):
    data = bundle().model_dump(mode='json')
    data['samples'][0]['value'] = value
    with pytest.raises(DataValidationError):
        validate_bundle(data, 'results.json')


def test_valid_numbers_and_explicit_gaps_remain_usable():
    data = bundle(values=(87, 87.5, None, 100)).model_dump(mode='json')
    parsed, report = validate_bundle(data, 'results.json', with_report=True)
    assert [s.value for s in parsed.samples] == [87, 87.5, None, 100]
    assert report['errors'] == 0 and report['status'] == 'partial' and report['warnings'] == 1


def test_native_missing_metadata_are_aggregated_before_creating_a_database(tmp_path):
    import gridlens_dashboard
    path = tmp_path / 'not-created.sqlite3'
    with pytest.raises(DataValidationError) as failure:
        gridlens_dashboard.import_results({'request': {'cases': [{}], 'records': [{}]}, 'runs': [{}]}, path)
    fields = {item['field'] for item in failure.value.report['issues']}
    assert {'request.run_id', 'request.cases.0.id', 'request.records.0.window', 'runs.0.id', 'n1_runs', 'logger'} <= fields
    assert not path.exists()


def test_the_powerfactory_start_validates_the_bundle_like_the_direct_import(tmp_path, monkeypatch):
    import gridlens_dashboard
    path = tmp_path / 'not-created.sqlite3'
    broken = {'request': {'cases': [{}], 'records': [{}]}, 'runs': [{}]}
    monkeypatch.setattr(gridlens_dashboard.engine, 'execute_outage_assessment',
                        lambda app, consumer=None: consumer(broken))
    monkeypatch.setattr(gridlens_dashboard.engine, 'reset_settings', lambda: None)
    with pytest.raises(DataValidationError) as failure:
        gridlens_dashboard.run_assessment(App(), path)
    fields = {item['field'] for item in failure.value.report['issues']}
    assert {'request.run_id', 'request.cases.0.id', 'runs.0.id', 'n1_runs', 'logger'} <= fields
    assert not path.exists()


def test_nonfinite_metadata_still_produce_an_exportable_report(native):
    path, analysis = native
    with sqlite3.connect(path) as db:
        db.execute('UPDATE assessments SET period_start=?,period_end=?,settings=? WHERE id=?',
                   (float('inf'), float('inf'), '{"loading_limit":NaN}', analysis))
    result = inspect_database(path, analysis)
    assert result['errors'] > 0
    assert any(i['field'].endswith('.settings') for i in result['issues'])
    assert json.loads(report_json(result))['status'] == 'invalid'


@pytest.fixture
def native(tmp_path):
    path = tmp_path / 'network.sqlite3'
    result = large_dataset.build(path, model=large_dataset.Model(4, 2, 2, 4, spacing=8), period_hours=24)
    return path, result['assessment_id']


def test_missing_parquet_files_are_aggregated_and_scoped_to_scenarios(native):
    path, analysis = native
    with sqlite3.connect(path) as db:
        names = [r[0] for r in db.execute('SELECT path FROM run_values')]
    assert inspect_database(path, analysis)['errors'] == 0
    for name in names[:2]:
        (values.folder(path) / name).unlink()
    report = inspect_database(path, analysis)
    absent = [i for i in report['issues'] if i['code'] == 'missing_file']
    assert len(absent) == 2
    assert all(i['scenario'] and i['model'] for i in absent)
    assert report['file'] == 'network.sqlite3' and report['status'] == 'invalid'


def test_parquet_numeric_errors_and_missing_series_are_not_hidden_by_prepared_cells(native):
    path, analysis = native
    with sqlite3.connect(path) as db:
        run, name = db.execute('SELECT run_id,path FROM run_values LIMIT 1').fetchone()
        series = db.execute("SELECT id FROM analysis_series WHERE run_id=? AND metric_id='loading' LIMIT 1", (run,)).fetchone()[0]
    file = values.folder(path) / name
    file.chmod(0o600)
    table = pa.Table.from_pylist([{'series_id': series, 't': 10**15, 'value': float('inf')},
                                {'series_id': -99, 't': 100, 'value': 23.0}], schema=values.value_schema(pa))
    pq.write_table(table, file)
    with sqlite3.connect(path) as db:
        db.execute('UPDATE run_values SET rows=2,bytes=? WHERE run_id=?', (file.stat().st_size, run))
    report = inspect_database(path, analysis)
    codes = {i['code'] for i in report['issues']}
    assert {'invalid_value', 'invalid_time', 'orphan', 'missing_series'} <= codes


def test_sqlite_reports_multiple_bad_fields_and_keeps_other_analysis_usable(native, monkeypatch):
    path, analysis = native
    good = large_dataset.build(path, model=large_dataset.Model(4, 1, 1, 4), period_hours=24)['assessment_id']
    from app.main import app
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    with TestClient(app) as client:
        with sqlite3.connect(path) as db:
            db.execute("UPDATE analysis_metrics SET unit='MW' WHERE id='loading' AND run_id IN "
                       "(SELECT analysis_run_id FROM assessment_results WHERE assessment_id=?)", (analysis,))
            db.execute("UPDATE assessments SET configuration='broken JSON' WHERE id=?", (analysis,))
        report = client.get('/api/simulation/validation', params={'analysis': analysis}).json()
        assert report['errors'] > 1
        result = client.get('/api/simulation/across-scenarios/index', params={'analysis': analysis})
        assert result.status_code == 422
        assert result.json()['error_code'] == 'DATA_VALIDATION_FAILED'
        assert result.json()['details']['validation']['status'] == 'invalid'
        assert client.get('/api/simulation/validation', params={'analysis': good}).json()['errors'] == 0
        assert client.get('/api/simulation/across-scenarios/index', params={'analysis': good}).status_code == 200
        request_error = client.post('/api/simulation/database', json={'path': '', 'unexpected': True})
        assert request_error.status_code == 422 and request_error.json()['error_code'] == 'REQUEST_VALIDATION_FAILED'
        assert request_error.json()['details']['validation']['errors'] == 2


def test_sqlite_values_are_checked_without_numeric_or_time_coercion(tmp_path):
    path = tmp_path / 'sqlite-values.sqlite3'
    store = ScenarioStore(str(path))
    store.close()
    repo = AnalysisRepository(str(path))
    repo.import_bundle(bundle())
    repo.close()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE analysis_values SET value='87 %',t='yesterday' WHERE t=(SELECT MIN(t) FROM analysis_values)")
    result = inspect_database(path)
    assert result['status'] == 'invalid'
    errors = {i['code']: i for i in result['issues'] if i['severity'] == 'error'}
    assert {'invalid_value','invalid_time'} <= errors.keys()
    assert errors['invalid_value']['actual']['example']['value'] == '87 %'
    assert errors['invalid_time']['actual']['example']['value'] == 'yesterday'


def test_native_cell_errors_include_concrete_examples_for_every_category(native):
    path, analysis = native
    with sqlite3.connect(path) as db:
        result, column = db.execute("SELECT c.result_id,c.column_id FROM result_columns c JOIN assessment_results r ON r.id=c.result_id "
                                    "WHERE r.kind<>'QDS' LIMIT 1").fetchone()
        db.execute('DELETE FROM sweep_values WHERE result_id=?', (result,))  # as imported before layout 27
        db.execute('INSERT INTO result_values VALUES(?,?,?,?,?,?,?)', (result, 'yesterday', 'invalid-test', column, '87 %', 0, 'unknown_state'))
        db.execute('INSERT INTO result_values VALUES(?,?,?,?,?,?,?)', (result, 123, 'invalid-test', -1, 3.0, 0, 'value'))
    report = inspect_database(path, analysis)
    native_errors = [i for i in report['issues'] if i['code'] == 'invalid_native_data']
    assert {i['field'].rsplit('.', 1)[-1] for i in native_errors} >= {'value', 't', 'state', 'column_id'}
    assert all(i['actual']['examples'] for i in native_errors)


def test_broken_structure_is_explained_without_repairing_or_switching(tmp_path, monkeypatch):
    from app.main import app
    path = tmp_path / 'broken.sqlite3'
    store = ScenarioStore(str(path))
    store.close()
    with sqlite3.connect(path) as db:
        db.execute('ALTER TABLE analysis_runs RENAME COLUMN project TO wrong_project')
        db.execute('ALTER TABLE analysis_metrics RENAME COLUMN unit TO wrong_unit')
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    with TestClient(app) as client:
        report = client.get('/api/simulation/validation').json()
        assert {i['field'] for i in report['issues']} >= {'analysis_runs.project', 'analysis_metrics.unit'}
        ready = client.get('/api/health/ready').json()
        assert ready['status'] == 'ready' and ready['analysis'] == 'invalid'
    with sqlite3.connect(path) as db:
        assert 'wrong_unit' in {r[1] for r in db.execute('PRAGMA table_info(analysis_metrics)')}


def test_bundle_validation_api_returns_exportable_report_without_importing(tmp_path, monkeypatch):
    from app.main import app
    path = tmp_path / 'empty.sqlite3'
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    with TestClient(app) as client:
        response = client.post('/api/simulation/validation/bundle?filename=input.json', json={'loading_percent': '80%'})
        assert response.status_code == 422
        report = response.json()['details']['validation']
        assert report['file'] == 'input.json' and report['errors'] >= 5
        assert client.get('/api/simulation/facilities').json() == []
