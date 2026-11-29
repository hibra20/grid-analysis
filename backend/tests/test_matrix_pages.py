"""Optional bounded summary pages preserve the existing whole-summary numbers and default contract."""
from contextlib import closing
import sqlite3
from tests.test_maps import api, database  # noqa: F401


def scenario_of(database):
    with closing(sqlite3.connect(database)) as db:
        return db.execute('SELECT id FROM pf_scenarios LIMIT 1').fetchone()[0]


def test_summary_pages_preserve_every_element_and_native_cell(api,database):
    identifier=scenario_of(database)
    route='/api/simulation/across-scenarios/cells'
    expected=api.get(route,params={'ids':identifier}).json()['cells'][identifier]
    assert 'page' not in expected
    result={'lines':[],'buses':[]}
    offset=0;tags=[]
    while True:
        response=api.get(route,params={'ids':identifier,'full':'true','offset':offset,'limit':2})
        assert response.status_code==200,response.text
        tags.append(response.headers['etag'])
        part=response.json()['cells'][identifier]
        assert part['page']['offset']==offset
        for kind in result:
            assert len(part[kind])<=2
            result[kind].extend(part[kind])
        if part['page']['next'] is None:break
        offset=part['page']['next']
    assert len(tags)==len(set(tags))
    assert result['lines']==expected['lines']
    assert result['buses']==expected['buses']
    from app.simulation.routes import _full_cells
    assert _full_cells.info()['bytes']<=_full_cells.info()['max_bytes']


def test_complete_pages_validate_limits_and_keep_default_cache_separate(api,database):
    identifier=scenario_of(database);route='/api/simulation/across-scenarios/cells'
    for params in [{'offset':-1},{'limit':0},{'limit':1001}]:
        assert api.get(route,params={'ids':identifier,'full':'true',**params}).status_code==422
    assert api.get(route,params={'ids':[identifier,'missing-one','missing-two'],'full':'true'}).status_code==422
    full=api.get(route,params={'ids':identifier,'full':'true','limit':1})
    assert api.get(route,params={'ids':identifier},headers={'If-None-Match':full.headers['etag']}).status_code==200


def test_complete_pages_apply_the_same_time_range_to_every_summary(api,database):
    identifier=scenario_of(database);route='/api/simulation/across-scenarios/cells'
    with closing(sqlite3.connect(database)) as db:
        start=db.execute('SELECT MIN(t) FROM pf_run_times').fetchone()[0]
    params={'ids':identifier,'start':start,'end':start+3600}
    existing=api.get(route,params=params).json()['cells'][identifier]
    paged=api.get(route,params={**params,'full':'true','limit':1000}).json()['cells'][identifier]
    assert paged['lines']==existing['lines'] and paged['buses']==existing['buses']
