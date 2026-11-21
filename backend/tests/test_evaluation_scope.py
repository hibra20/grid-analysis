"""Excluded grids and nominal voltages leave the evaluation endpoints (the dashboard's evaluation scope)."""

import pytest
from fastapi.testclient import TestClient

from app.simulation import settings
from app.simulation.grids import FULL_SCOPE, in_scope, parse_scope
from tests import large_dataset


def test_parse_and_apply_scope():
    assert parse_scope(None, None) == FULL_SCOPE
    scope = parse_scope('["North", ""]', '[110]')
    assert scope == (frozenset({'North', ''}), frozenset({110.0}))
    assert not in_scope('North', 380, scope) and not in_scope(None, 380, scope) and not in_scope('South', 110, scope)
    assert in_scope('South', 380, scope) and in_scope('South', None, scope)
    for bad in ('North', '{"a": 1}', '[1'):
        with pytest.raises(ValueError):
            parse_scope(bad, None)


def test_snapshot_and_profile_leave_out_excluded_grids(tmp_path, monkeypatch):
    path = tmp_path / 'scope.sqlite3'
    large_dataset.build(path, branches=30, cases=1, contingencies=0, window=24)
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    from app.main import app
    client = TestClient(app)
    scenario = client.get('/api/simulation/across-scenarios/index').json()['scenarios'][0]['id']
    t = client.get(f'/api/simulation/scenarios/{scenario}/times').json()['critical'][0]
    every = client.get(f'/api/simulation/scenarios/{scenario}/snapshot', params={'t': t, 'limit': 1000}).json()
    grids = {r['grid'] for r in every['rows']}
    assert {'North', 'Central', 'South'} <= grids
    kept = client.get(f'/api/simulation/scenarios/{scenario}/snapshot',
                      params={'t': t, 'limit': 1000, 'xgrid': '["North"]'}).json()
    assert kept['rows'] and 'North' not in {r['grid'] for r in kept['rows']}
    assert kept['total'] == every['total'] - sum(1 for r in every['rows'] if r['grid'] == 'North')
    profile = client.get(f'/api/simulation/across-scenarios/{scenario}/profile', params={'xgrid': '["North", "Central"]'}).json()
    grid_of = {r['name']: r['grid'] for r in every['rows']}
    names = [series['name'] for series in profile['series']]
    assert names and {grid_of[name] for name in names} == {'South'}
    unfiltered = client.get(f'/api/simulation/across-scenarios/{scenario}/profile').json()
    assert {grid_of[series['name']] for series in unfiltered['series']} != {'South'}
    assert client.get(f'/api/simulation/scenarios/{scenario}/snapshot', params={'t': t, 'xgrid': 'North'}).status_code == 422
