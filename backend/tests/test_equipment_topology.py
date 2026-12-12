"""Connections are native terminal identities, never same-grid or name guesses."""
import pytest
from app.simulation.equipment_topology import connections
from app.simulation.store import ScenarioStore


@pytest.fixture
def store(tmp_path):
    store = ScenarioStore(str(tmp_path / 'topology.sqlite3'))
    db = store.db
    for analysis in ['a', 'other']:
        db.execute("INSERT INTO assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,configuration,mode,status) VALUES(?,?,'P','S','1','2026-01-01','{}','{}','test','complete')", (analysis, analysis))
    for id, name, cls, kv in [('hv', 'HV bus', 'ElmTerm', 220), ('lv', 'LV bus', 'ElmTerm', 110),
                              ('trafo', '220/110 transformer', 'ElmTr2', 220), ('line', 'Feeder', 'ElmLne', 110),
                              ('gen', 'Generator', 'ElmSym', 110), ('unconnected', 'Another feeder', 'ElmLne', 110)]:
        db.execute('INSERT INTO elements VALUES(?,?,?,?,?,?,?,NULL)', ('a', id, name, cls, id, 'Same grid', kv))
    for element, terminal, bus, voltage in [('trafo', 'bushv', 'hv', 220), ('trafo', 'buslv', 'lv', 110),
                                            ('line', 'bus1', 'lv', 110), ('line', 'bus2', 'external', 110),
                                            ('gen', 'bus1', 'lv', 110)]:
        db.execute('INSERT INTO element_terminals VALUES(?,?,?,?,?,?,?)', ('a', element, terminal, bus, bus.upper()+' bus', bus, voltage))
    db.commit()
    yield store
    store.close()


def test_transformer_lists_native_side_voltages_busbars_and_shared_bus_neighbors(store):
    data = connections(store, 'a', 'trafo')
    assert data['available']
    assert [(t['terminal'], t['nominal_kv']) for t in data['terminals']] == [('bushv', 220), ('buslv', 110)]
    assert {e['id'] for e in data['related']} == {'hv', 'lv', 'line', 'gen'}
    assert next(e for e in data['related'] if e['id'] == 'hv')['via'][0]['terminal'] == 'bushv'
    assert next(e for e in data['related'] if e['id'] == 'line')['relation'] == 'shared_bus'
    assert 'unconnected' not in {e['id'] for e in data['related']}


def test_clicking_bus_lists_its_attached_devices_and_paginates_without_duplicates(store):
    first = connections(store, 'a', 'lv', limit=2)
    second = connections(store, 'a', 'lv', offset=first['next'], limit=2)
    assert first['total'] == 3
    assert {e['id'] for e in first['related'] + second['related']} == {'trafo', 'line', 'gen'}
    assert second['next'] is None


def test_out_of_scope_bus_is_truthful_but_cannot_be_requested_as_monitored_equipment(store):
    item = next(e for e in connections(store, 'a', 'line')['related'] if e['id'] == 'external')
    assert not item['monitored']
    assert item['name'] == 'EXTERNAL bus'
    assert item['nominal_kv'] == 110
    assert connections(store, 'other', 'trafo') is None


def test_missing_native_metadata_is_not_replaced_by_same_grid_or_svg_neighbors(store):
    data = connections(store, 'a', 'unconnected')
    assert not data['available'] and not data['related']
    store.db.execute('DROP TABLE element_terminals')
    store.db.commit()
    before = store.db.total_changes
    assert not connections(store, 'a', 'trafo')['available']
    assert store.db.total_changes == before
    assert not store.db.execute("SELECT 1 FROM sqlite_master WHERE name='element_terminals'").fetchone()
