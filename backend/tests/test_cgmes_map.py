"""A dropped CGMES data set becomes maps that find their results by mRID, without a mapping file."""

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.simulation import cgmes_map, maps, settings
from tests import cgmes_ieee39, ieee39, large_dataset

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import sync_network  # noqa: E402
from release_policy import admitted  # noqa: E402


@pytest.fixture(scope='module')
def database(tmp_path_factory):
    path = tmp_path_factory.mktemp('cgmes') / 'ieee39.sqlite3'
    large_dataset.build(path, window=24, model=cgmes_ieee39.model())
    return path


@pytest.fixture
def api(database, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(database))
    monkeypatch.setenv('OA_MAP_DIR', str(tmp_path / 'maps'))
    from app.main import app
    with TestClient(app, base_url='http://localhost', client=('127.0.0.1', 50000)) as client:
        yield client


def upload(api, content=None, name='IEEE39.zip'):
    return api.post('/api/simulation/cgmes/network', files=[('files', (name, content or cgmes_ieee39.archive()))])


def drawing(ids, number=0):
    """What the browser draws, reduced to what the server reads: one UUID group with data-id per object."""
    groups = ''.join('<g id="_{:08x}-0000-4000-8000-{:012x}" data-id="{}"><path d="M0 0L1 1" stroke="#000"/></g>'.format(
        number, i, key) for i, key in enumerate(ids))
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">{}</svg>'.format(groups)


def saved(api, name='IEEE39'):
    ids = upload(api).json()['ids']
    answer = api.post('/api/simulation/cgmes/maps',
                      json={'name': name, 'views': {'plan': drawing(ids)}, 'ids': ids})
    assert answer.status_code == 200, answer.text
    return answer.json()['maps']


def test_the_network_holds_every_branch_of_the_files_and_no_invented_transformer(api):
    answer = upload(api)
    assert answer.status_code == 200, answer.text
    found = answer.json()
    links = [link for link in found['network']['links'] if link['kind'] in ('Line', 'Transformer')]
    assert sorted(link['kind'] for link in links) == ['Line'] * 34 + ['Transformer'] * 12
    assert found['network']['geo'] is False and not any(link.get('added') for link in links)
    given = {identifier for ids in found['ids'].values() for identifier in ids}
    model = ieee39.Ieee39()
    assert {cgmes_ieee39.mrid(item.loc_name) for item in (*model.branches, *model.buses)} <= given


def test_a_transformer_missing_in_the_files_is_not_drawn(api):
    gone = ieee39.branch_name('trafo', *ieee39.TRANSFORMERS[-1])
    found = upload(api, cgmes_ieee39.archive(leave_out=[gone], more_lines=[(30, 38)])).json()
    assert sum(link['kind'] == 'Transformer' for link in found['network']['links']) == 11
    assert found['stations_without_transformer'] == 1
    assert not any('(added)' in asset['attributes']['name']['value'] for asset in found['network']['assets'])


def test_the_saved_map_finds_its_results_by_mrid_without_a_csv(api):
    [name] = saved(api)
    assert name == 'IEEE39 - Single Line'
    assert [item['name'] for item in api.get('/api/simulation/maps').json()['maps']] == [name]
    match = api.get(f'/api/simulation/maps/{name}/match').json()
    model = ieee39.Ieee39()
    linked = {element[1] for element in match['elements']}
    assert {branch.loc_name for branch in model.branches} <= linked
    assert match['mapping']['cgmes']['linked'] == match['counts']['matched']
    assert match['mapping']['cgmes']['ambiguous'] == 0 and match['mapping']['file']['state'] == 'absent'
    timeline = api.get('/api/simulation/network/timeline', params={'metric': 'loading'}).json()
    scenario, t = timeline['scenarios'][0], timeline['times'][0]
    values = api.get(f'/api/simulation/maps/{name}/values', params={'scenario': scenario['id'], 't': t}).json()
    shown = {element[1] for element, value in zip(match['elements'], values['v']) if value is not None}
    assert {branch.loc_name for branch in model.branches} <= shown


def test_a_busbar_of_the_drawing_stands_for_a_node_of_its_voltage_level(api):
    found = upload(api).json()
    by_id = {node['aid']: node for node in found['network']['nodes'] if node['kind'] == 'Station'}
    names = {cgmes_ieee39.mrid(ieee39.bus_name(n)): n for n in ieee39.POSITIONS}
    for station, node in by_id.items():
        assert found['ids'][station] and all(abs(ieee39.kv_of(names[i]) - node['kv']) < 1 for i in found['ids'][station])


def test_a_line_of_the_csv_wins_over_the_mrid(api):
    [name] = saved(api)
    match = api.get(f'/api/simulation/maps/{name}/match').json()
    layer, index = next(iter(match['layers'].items()))
    other = next(element[0] for i, element in enumerate(match['elements']) if i != index)
    (maps.folder() / f'{name}.mapping.csv').write_text(f'figma_id,element_id\n{layer},{other}\n')
    changed = api.get(f'/api/simulation/maps/{name}/match').json()
    assert changed['elements'][changed['layers'][layer]][0] == other


ROW = ('e', 'L', 'ElmLne', 'Grid', 'path', 110.0)


@pytest.mark.parametrize('mrids, linked, ambiguous', [
    (['_ABC'], 1, 0), (['#_abc'], 1, 0), (['urn:uuid:abc'], 1, 0), ([None], 0, 0), (['other'], 0, 0), (['abc', 'abc'], 0, 1)])
def test_only_an_mrid_that_one_element_carries_assigns(monkeypatch, tmp_path, mrids, linked, ambiguous):
    monkeypatch.setenv('OA_MAP_DIR', str(tmp_path))
    [name] = cgmes_map.save('n', {'plan': drawing(['A-1'])}, {'A-1': ['abc']})
    layers = maps.element_layers(maps.read(name))
    report, found = maps._by_mrid(name, set(layers), [(f'e{i}', *ROW[1:], m) for i, m in enumerate(mrids)])
    assert (report['linked'], len(found), report['ambiguous']) == (linked, linked, ambiguous)
    assert report['elements_without_mrid'] == mrids.count(None)


def test_a_map_from_elsewhere_is_never_replaced_and_an_own_one_is(api):
    saved(api)
    saved(api)
    (maps.folder() / 'Nord - Geokarte.svg').write_text('<svg/>')
    answer = api.post('/api/simulation/cgmes/maps', json={'name': 'Nord', 'views': {'plan': drawing(['a'])}, 'ids': {}})
    assert answer.status_code == 409 and 'nicht aus CGMES' in answer.json()['detail']
    assert (maps.folder() / 'Nord - Geokarte.svg').read_text() == '<svg/>'
    assert not (maps.folder() / 'Nord - Single Line.svg').exists()


def test_a_geographic_map_goes_when_the_new_files_have_no_coordinates(monkeypatch, tmp_path):
    monkeypatch.setenv('OA_MAP_DIR', str(tmp_path))
    both = {'geo': drawing(['a']), 'plan': drawing(['a'])}
    assert cgmes_map.save('N', both, {}) == ['N - Geokarte', 'N - Single Line']
    assert cgmes_map.save('N', {'plan': drawing(['a'])}, {}) == ['N - Single Line']
    assert sorted(file.name for file in tmp_path.iterdir()) == ['N - Single Line.cgmes.json', 'N - Single Line.svg']


@pytest.mark.parametrize('content, name', [(b'no xml', 'a.xml'), (b'PK\x03\x04broken', 'a.zip'), (b'<svg/>', 'a.xml')])
def test_other_files_are_refused_with_the_reason(api, content, name):
    answer = upload(api, content, name)
    assert answer.status_code == 422 and name in answer.json()['detail']
    assert api.get('/api/simulation/maps').json()['maps'] == []


def test_entities_in_the_xml_are_refused(api):
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">&a;</rdf:RDF>'
    assert upload(api, bomb, 'bomb.xml').status_code == 422


def test_nothing_is_imported_where_local_import_is_switched_off(api, monkeypatch):
    monkeypatch.setattr(settings, 'ALLOW_DB_SWITCH', False)
    assert upload(api).status_code == 403
    assert api.post('/api/simulation/cgmes/maps', json={'name': 'a', 'views': {}, 'ids': {}}).status_code == 403


@pytest.mark.parametrize('given, expected', [
    ('Übertragungsnetz Süd', 'Uebertragungsnetz Sued'), ('../../etc/passwd', 'etc passwd'), ('???', 'CGMES-Netz'), ('', 'CGMES-Netz')])
def test_the_map_gets_a_usable_file_name(given, expected):
    assert cgmes_map.map_name(given) == expected
    assert maps._NAME.match(expected + ' - Single Line')


def test_the_copy_of_the_generator_is_unchanged_and_shipped():
    recorded = json.loads(sync_network.MANIFEST.read_text(encoding='utf-8'))
    assert sync_network.describe(sync_network.copies()) == recorded, \
        'Never edit the copy: change GridHorizon and run scripts/sync_network.py'
    shipped = [name for name in recorded['files'] if name.startswith('backend/')]
    assert shipped and all(admitted(name) for name in shipped)
