"""The synthetic integration example of BACKEND_DATA_CONTRACT.md builds a valid database with the documented figures."""

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from app.simulation import settings

EXAMPLE = Path(__file__).resolve().parents[2] / 'examples' / 'data-contract' / 'create_database.py'


def _build(path):
    spec = importlib.util.spec_from_file_location('contract_example', EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build(path)


def test_example_database_matches_the_documented_contract(tmp_path, monkeypatch):
    path = tmp_path / 'example.sqlite3'
    report = _build(path)
    assert report['status'] == 'valid' and report['errors'] == 0 and report['warnings'] == 0
    from app.main import app

    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    with TestClient(app) as client:
        get = lambda p, **params: client.get('/api/simulation' + p, params=params)
        scenarios = get('/across-scenarios/index').json()['scenarios']
        assert [s['id'] for s in scenarios] == ['external-demo-1-C1']
        sid = scenarios[0]['id']
        times = get(f'/scenarios/{sid}/times').json()
        assert times['outage']['loading_max'] == [108.0, 110.0] and times['ref']['loading_max'] == [80.0, 82.0]
        # n-1 compares with the REF course, (n-1)' with the course of the outage case at the same hour.
        n1 = get(f'/scenarios/{sid}/n1-pairs', kind='n-1').json()['pairs']
        prime = get(f'/scenarios/{sid}/n1-pairs', kind="(n-1)'").json()['pairs']
        assert [(p['pre'], p['post']) for p in n1] == [(82.0, 118.0)]
        assert [(p['pre'], p['post']) for p in prime] == [(110.0, 130.0)]
        costs = get('/redispatch/comparison').json()['scenarios']
        assert [(r['scenario_eur'], r['ref_eur'], r['delta_eur']) for r in costs] == [('250.0', '100', '150.0')]
    # A second build never overwrites the existing file.
    try:
        _build(path)
    except ValueError:
        pass
    else:
        raise AssertionError('existing data must not be overwritten')


def test_generated_contract_files_match_the_current_schema(tmp_path):
    """Changing the schema without running scripts/export_data_contract.py would leave the contract stale."""
    root = EXAMPLE.parents[2]
    spec = importlib.util.spec_from_file_location('export_data_contract', root / 'scripts' / 'export_data_contract.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs/BACKEND_DATA_CONTRACT.md').write_text((root / 'docs/BACKEND_DATA_CONTRACT.md').read_text(encoding='utf-8'), encoding='utf-8')
    module.export(tmp_path)
    for name in ('docs/BACKEND_DATA_CONTRACT.md', 'docs/data-contract/schema.sql', 'docs/data-contract/run-bundle.schema.json',
                 'docs/data-contract/versions.json'):
        assert (tmp_path / name).read_text(encoding='utf-8') == (root / name).read_text(encoding='utf-8'), \
            f'{name} is stale: run scripts/export_data_contract.py'


def test_the_n1_states_name_the_overloaded_branches_of_both_sweeps(tmp_path, monkeypatch):
    path = tmp_path / 'example.sqlite3'
    _build(path)
    from app.main import app

    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    with TestClient(app) as client:
        get = lambda p, **params: client.get('/api/simulation' + p, params=params)
        sid = get('/across-scenarios/index').json()['scenarios'][0]['id']
        states = get(f'/scenarios/{sid}/n1-states').json()
        assert states['n-1']['available'] and states["(n-1)'"]['available']
        (n1,), (prime,) = states['n-1']['elements'].values(), states["(n-1)'"]['elements'].values()
        assert (n1['post'], prime['post']) == (118.0, 130.0)
        for entry in (n1, prime):
            assert entry['hours_over'] > 0 and entry['contingencies'] >= 1
            assert {'pre', 'nominal_kv'} <= set(entry)
        grid = n1['grid']
        excluded = get(f'/scenarios/{sid}/n1-states', xgrid=f'["{grid}"]').json()
        assert excluded['n-1']['elements'] == {}, 'a branch in an excluded grid is not counted'
