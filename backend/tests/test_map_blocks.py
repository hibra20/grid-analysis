"""Native numeric transfer, historical readers and bounded time blocks."""

import math
import sqlite3
import struct
import json
from contextlib import closing

import pyarrow as pa
import pytest

from app.simulation import columnar, maps, values, settings
from app.simulation.store import ScenarioStore
from tests.test_maps import database, api  # noqa: F401
from tests.test_chart_analysis import chart_store  # noqa: F401


def decode(body):
    assert body[:4] == b'GLC1'
    size = struct.unpack_from('<I', body, 4)[0]
    header = json.loads(body[8:8+size])
    at = (8+size+7)//8*8
    result = {}
    for c in header['columns']:
        kind = {'f64':'d', 'i64':'q', 'i32':'i', 'u8':'B'}[c['type']]
        data = struct.unpack_from('<'+kind*c['length'], body, at)
        at += (c['bytes']+7)//8*8
        valid = body[at:at+c['validity_bytes']] if c['validity_bytes'] else [1]*c['length']
        result[c['name']] = [v if good else None for v,good in zip(data,valid)]
        at += (c['validity_bytes']+7)//8*8
    assert at == len(body)
    return header['meta'], result


def test_numeric_protocol_preserves_precision_null_zero_and_nonfinite_bits():
    native = [0.0, -0.0, 1.2345678901234567, None, float('inf'), float('nan')]
    body = columnar.encode({'unit':'MW'}, {'v':pa.array(native,pa.float64()), 't':pa.array([2**60+1],pa.int64())})
    meta, columns = decode(body)
    assert meta['unit'] == 'MW' and columns['t'] == [2**60+1]
    assert columns['v'][:4] == native[:4]
    assert math.copysign(1,columns['v'][1]) == -1
    assert math.isinf(columns['v'][4]) and math.isnan(columns['v'][5])
    # A slice's offsets must not expose earlier values or validity bits.
    assert decode(columnar.encode({}, {'v':pa.array(native,pa.float64()).slice(2,2)}))[1]['v'] == native[2:4]


def test_sqlite_numeric_block_is_exact_and_does_not_expand_the_selection():
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE analysis_values(series_id INTEGER,t INTEGER,value REAL)')
        db.executemany('INSERT INTO analysis_values VALUES(?,?,?)', [(1,0,0), (1,3600,None), (2,0,1.2345678901234567), (3,0,999)])
        result = values.numeric_block(db, 'legacy', [0,3600], [1,2,None])
        assert sorted(result.to_pylist(),key=lambda r:(r['series_id'],r['t'])) == [
            {'series_id':1,'t':0,'value':0.0}, {'series_id':1,'t':3600,'value':None},
            {'series_id':2,'t':0,'value':1.2345678901234567}]


def test_native_series_binary_retains_sparse_presence_and_signed_return_codes(chart_store):
    from app.simulation import gridlens_store as raw
    db = chart_store.db
    db.execute("INSERT INTO gl_results VALUES('n','a','C1','n-1','n','','completed','','{}',NULL)")
    db.execute("INSERT INTO gl_columns VALUES('n',0,'L','Line','A/Line','ElmLne','c:loading','loading','%')")
    db.execute("INSERT INTO gl_contingencies VALUES('n','c','C','c','[]')")
    for t in range(0,21600,3600):
        db.execute("INSERT INTO gl_times VALUES('n',?)",(t,))
        if t != 7200:
            db.execute("INSERT INTO gl_pairs VALUES('n',?,'c')",(t,))
        if t != 10800:
            db.execute("INSERT INTO gl_time_columns VALUES('n',?,0)",(t,))
    db.executemany("INSERT INTO gl_values VALUES('n',?,'c',0,?,?,?)",[(0,0,0,'value'),(14400,None,-9,'read_error'),(18000,None,2,'invalid')])
    expected = raw.series(db,'n',0,'c')
    meta,c = decode(raw.series_columns(db,'n',0,'c'))
    actual = [{'timestamp':t,'value':v,'code':code,'state':meta['states'][state]}
              for t,v,code,state in zip(c['t'],c['v'],c['code'],c['state'])]
    assert actual == expected
    assert c['row_present'][2] == 0 and c['column_present'][2] == 1
    assert c['row_present'][3] == 1 and c['column_present'][3] == 0
    assert c['code'] == [0,3,None,None,-9,2]


def test_map_blocks_match_native_samples_and_reuse_static_columns(database, monkeypatch):
    monkeypatch.setattr(settings,'ANALYSIS_DB_PATH',str(database))
    monkeypatch.delenv('OA_MAP_DIR',raising=False)
    store = ScenarioStore(str(database))
    try:
        scenario = store.db.execute('SELECT id FROM pf_scenarios LIMIT 1').fetchone()[0]
        run = store.db.execute("SELECT run_id FROM pf_scenario_runs WHERE kind='OUTAGE' LIMIT 1").fetchone()[0]
        stamp = store.db.execute('SELECT MIN(t) FROM pf_run_times WHERE run_id=?',(run,)).fetchone()[0]
        meta, c = decode(maps.block(store,'plant',scenario,stamp,steps=12)[0])
        matched = maps.match(store.db,'plant')
        layout = maps._layout(store,matched,run)
        source = values.numeric_block(store.db,run,c['t'],layout.series_ids).to_pylist()
        expected = {(r['t'],r['series_id']):r['value'] for r in source}
        assert c['v'] == [expected.get((t,sid)) for t in c['t'] for sid in layout.series_ids]
        assert len(c['v']) == len(c['t'])*len(layout.series_ids)
        assert len(c['q']) == len(c['v']) == len(c['planned'])
        assert meta['planned_state'] == 'planned_switching_only'
        second, cc = decode(maps.block(store,'plant',scenario,stamp,steps=12,known_layout=meta['layout'])[0])
        assert second['layout'] == meta['layout'] and 'm' not in cc
        assert cc['v'] == c['v']
        missing, cm = decode(maps.block(store,'plant',scenario,stamp+1,steps=24)[0])
        assert missing['steps'] == 1 and cm['t'] == [stamp+1]
        assert cm['v'] == [None]*len(layout.series_ids) and set(cm['q']) == {3}
        assert maps._NUMERIC_BLOCKS.info()['bytes'] <= maps._NUMERIC_BLOCKS.info()['max_bytes']
    finally:
        store.close()


def test_binary_map_route_keeps_json_and_validates_limits(api,database):
    with closing(sqlite3.connect(database)) as db:
        scenario = db.execute('SELECT id FROM pf_scenarios LIMIT 1').fetchone()[0]
        t = db.execute('SELECT MIN(t) FROM pf_run_times').fetchone()[0]
    params = {'scenario':scenario,'t':t}
    response = api.get('/api/simulation/maps/plant/block',params=params)
    assert response.status_code == 200, response.text
    assert response.headers['content-type'] == columnar.MEDIA_TYPE
    meta, c = decode(response.content)
    legacy = api.get('/api/simulation/maps/plant/values',params=params).json()
    index = c['t'].index(t)*meta['elements']
    assert [round(v,4) if v is not None else None for v in c['v'][index:index+meta['elements']]] == legacy['v']
    assert api.get('/api/simulation/maps/plant/block',params=params,headers={'If-None-Match':response.headers['etag']}).status_code == 304
    assert api.get('/api/simulation/maps/plant/block',params={**params,'steps':25}).status_code == 422
    assert api.get('/api/simulation/maps/absent/block',params=params).status_code == 404


def test_planned_mapping_reuses_masks_and_invalidates_with_revision(database, monkeypatch):
    monkeypatch.setattr(settings,'ANALYSIS_DB_PATH',str(database))
    monkeypatch.delenv('OA_MAP_DIR',raising=False)
    revision, calls = [0], []
    monkeypatch.setattr(maps,'database_revision',lambda db: ('planned-test',revision[0]))
    with closing(ScenarioStore(str(database))) as store:
        scenario = store.db.execute('SELECT id FROM pf_scenarios LIMIT 1').fetchone()[0]
        t = store.db.execute('SELECT MIN(t) FROM pf_run_times').fetchone()[0]
        element,path = store.db.execute('SELECT element_id,path FROM gl_elements LIMIT 1').fetchone()
        def context(*args):
            calls.append(1)
            paths = [path] if revision[0] == 0 else []
            return [],[dict(equipment_paths=paths,start=t,end=t)],[],set()
        monkeypatch.setattr(maps.across,'_outage_context',context)
        meta, columns = decode(maps.block(store,'plant',scenario,t,steps=12)[0])
        index = [e[0] for e in maps.match(store.db,'plant')['elements']].index(element)
        assert columns['planned'][index] == 1
        assert sum(columns['planned']) == 1  # the flag stays within its exact one-time window
        assert meta['planned_coverage'] == 'complete'
        assert decode(maps.block(store,'plant',scenario,t,steps=1)[0])[1]['planned'][index] == 1
        assert len(calls) == 1
        revision[0] += 1
        changed, columns = decode(maps.block(store,'plant',scenario,t,steps=1)[0])
        assert not any(columns['planned']) and changed['planned_coverage'] == 'partial'
        assert len(calls) == 2
        assert maps._PLAN_MASKS.info()['bytes'] <= maps._PLAN_MASKS.info()['max_bytes']


@pytest.mark.parametrize('count',[1,7,12,24])
def test_block_size_does_not_change_any_native_sample(database,monkeypatch,count):
    monkeypatch.setattr(settings,'ANALYSIS_DB_PATH',str(database))
    monkeypatch.delenv('OA_MAP_DIR',raising=False)
    store = ScenarioStore(str(database))
    try:
        scenario = store.db.execute('SELECT id FROM pf_scenarios LIMIT 1').fetchone()[0]
        t = store.db.execute('SELECT MIN(t) FROM pf_run_times').fetchone()[0]
        meta, block = decode(maps.block(store,'plant',scenario,t,steps=count)[0])
        single = decode(maps.block(store,'plant',scenario,t,steps=1)[0])[1]
        row = block['t'].index(t)*meta['elements']
        assert block['v'][row:row+meta['elements']] == single['v']
    finally:
        store.close()
