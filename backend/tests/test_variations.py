"""Network variations: what PowerFactory says exists when, how it is kept, and which drawn objects it means."""

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'powerfactory'))

import variation_states
from app.archive import parquet
from app.simulation import cgmes_map, maps, settings, variations
from app.simulation.store import LAYOUT_VERSION, ScenarioStore
from tests import cgmes_ieee39, large_dataset
from tests.gridlens_fixture import PFObject
from tests.pf_variations import ADD, DELETE, DELTA, Stage, Varied, VariedApp, Variation
from tests.test_archive import archive, database  # noqa: F401  shared realistic archive fixtures
from tests.test_cgmes_map import drawing, saved

DAY = 86400
T1, T2, T3 = 100 * DAY, 200 * DAY, 300 * DAY


class Equipment(Varied, PFObject):
    def __init__(self, app, name):
        super().__init__(name, 'ElmLne', outserv=0, cimRdfId=['_' + name])
        self.app = app


class App(VariedApp):
    def __init__(self, *active, scenario=None):
        self.active, self.scenario, self.equipment = active, scenario, []

    def add(self, name):
        self.equipment.append(Equipment(self, name))
        return self.equipment[-1]


def network(**options):
    first, second, third = Stage('one', T1), Stage('two', T2), Stage('three', T3)
    app = App(Variation('Build', first, second), Variation('Late', third), **options)
    kept, new, temporary, old, off = (app.add(name) for name in ('kept', 'new', 'temporary', 'old', 'off'))
    first.changes = {new: (ADD, 0), temporary: (ADD, 0), old: (DELTA, 0)}
    second.changes = {temporary: (DELETE, 0), off: (DELTA, 1)}
    third.changes = {old: (DELETE, 0), off: (DELTA, 0)}
    return app


def states(app):
    return {row['name']: [(s['state'], s['start'], s['end'], s['stage']) for s in row['states']]
            for row in variation_states.read(app)[1]}


def test_each_stage_says_what_exists_and_what_is_in_service():
    assert states(network()) == {
        'new': [('not_built', None, T1, 'Build/one')],
        'temporary': [('not_built', None, T1, 'Build/one'), ('removed', T2, None, 'Build/two')],
        'old': [('removed', T3, None, 'Late/three')],
        'off': [('out_of_service', T2, T3, 'Build/two')]}


def test_the_stages_are_the_dated_ones_that_take_part():
    app = network()
    app.active[1].stages += (Stage('excluded', T2, excluded=True), Stage('undated', 0))
    assert variation_states.read(app)[0] == [
        {'t': T1, 'variation': 'Build', 'stage': 'one'}, {'t': T2, 'variation': 'Build', 'stage': 'two'},
        {'t': T3, 'variation': 'Late', 'stage': 'three'}]


def test_out_of_service_is_left_to_an_active_operation_scenario():
    assert 'off' not in states(network(scenario=PFObject('S', 'IntScenario')))


def test_two_stages_at_one_time_are_told_apart():
    first, second = Stage('a', T1), Stage('b', T1)
    app = App(Variation('V', first, second))
    first.changes, second.changes = {app.add('x'): (ADD, 0)}, {app.add('y'): (ADD, 0)}
    assert {name: rows[0][3] for name, rows in states(app).items()} == {'x': 'V/a', 'y': 'V/b'}


def test_without_an_active_variation_nothing_is_asked():
    app = App()
    app.GetCalcRelevantObjects = lambda *_a: pytest.fail('not needed')
    assert variation_states.read(app) == ([], [])


@pytest.fixture
def store(tmp_path):
    opened = ScenarioStore(tmp_path / 'v.sqlite3')
    opened.db.execute(
        'INSERT INTO assessments (id,native_run_id,project,study_case,engine_version,created_at,settings,'
        "configuration,mode) VALUES ('a','r','p','s','1','2026-01-01','{}','{}','calculated')")
    yield opened
    opened.close()


def keep(store, app, elements=()):
    with store.db:
        store.db.executemany("INSERT INTO elements VALUES('a',?,?,'ElmLne',?,'G',110,?)",
                             [(name, name, name, mrid) for name, mrid in elements])
        return variations.save(store.db, 'a', *variation_states.read(app), lambda path: 'id:' + path)


def drawn(monkeypatch, tmp_path, ids):
    """{drawn object: its states} of a map whose objects carry these mRIDs."""
    monkeypatch.setenv('OA_MAP_DIR', str(tmp_path))
    [name] = cgmes_map.save('n', {'plan': drawing(list(ids))}, ids)
    layers = maps.element_layers(maps.read(name))
    return name, dict(zip(layers, ids))


def of_map(store, name, names):
    answer = variations.for_map(store.db, name, 'a')
    return answer, {names[layer]: [tuple(s[:3]) for s in item['states']]
                    for item in answer['objects'] for layer in item['layers']}


def test_a_drawn_object_is_found_by_mrid_also_without_results(store, monkeypatch, tmp_path):
    assert keep(store, network()) == 4
    name, names = drawn(monkeypatch, tmp_path, {'A': ['new'], 'B': ['kept'], 'C': ['temporary'], 'D': ['off']})
    answer, found = of_map(store, name, names)
    assert found == {'A': [(None, T1, 'not_built')], 'C': [(None, T1, 'not_built'), (T2, None, 'removed')],
                     'D': [(T2, T3, 'out_of_service')]}
    assert answer['stages'][0] == {'t': T1, 'label': 'Build/one'}
    assert [item['name'] for item in answer['not_drawn']] == ['old'] and answer['not_drawn_total'] == 1


def test_an_object_drawn_for_several_goes_only_when_all_known_ones_are_gone(store, monkeypatch, tmp_path):
    keep(store, network(), [('kept', '_kept')])
    name, names = drawn(monkeypatch, tmp_path, {
        'both': ['new', 'temporary'], 'with a kept one': ['kept', 'new'], 'with an unknown one': ['new', 'nowhere']})
    assert of_map(store, name, names)[1] == {
        'both': [(None, T1, 'not_built')], 'with an unknown one': [(None, T1, 'not_built')]}


def test_a_line_of_the_csv_decides_which_equipment_a_drawn_object_is(store, monkeypatch, tmp_path):
    keep(store, network(), [('plain', None)])
    name, names = drawn(monkeypatch, tmp_path, {'A': ['new']})
    (tmp_path / f'{name}.mapping.csv').write_text('figma_id,element_id\n{},plain\n'.format(next(iter(names))))
    assert of_map(store, name, names)[1] == {}


def test_a_database_without_the_tables_has_no_variations_and_stays_as_it_is(store, monkeypatch, tmp_path):
    name, _names = drawn(monkeypatch, tmp_path, {'A': ['new']})
    store.db.executescript('DROP TABLE variation_states; DROP TABLE variation_stages; PRAGMA user_version=28;')
    earlier = ScenarioStore(store.path)
    try:
        assert variations.for_map(earlier.db, name, 'a') == {
            'stages': [], 'objects': [], 'not_drawn': [], 'not_drawn_total': 0}
        earlier.ensure_current_layout()
        assert earlier.db.execute('PRAGMA user_version').fetchone()[0] == LAYOUT_VERSION
        assert earlier.db.execute("SELECT COUNT(*) FROM main.sqlite_master WHERE name LIKE 'variation_sta%'").fetchone()[0] == 2
    finally:
        earlier.close()


def test_saving_again_replaces_what_was_kept(store):
    keep(store, network())
    keep(store, network())
    assert store.db.execute('SELECT COUNT(*) FROM variation_states').fetchone()[0] == 5


def test_an_archive_from_before_the_tables_stays_valid(archive, tmp_path):  # noqa: F811
    import shutil
    copy = tmp_path / 'layout28'
    shutil.copytree(archive, copy)
    path = copy / 'manifest.json'
    path.chmod(0o600)
    manifest = json.loads(path.read_text())
    assert {'variation_stages', 'variation_states'} <= {entry['table'] for entry in manifest['files']}
    manifest['source']['layout_version'] = 28
    for entry in manifest['files'][:]:
        if entry['table'].startswith('variation_'):
            (copy / entry['path']).unlink()
            manifest['files'].remove(entry)
    path.write_text(json.dumps(manifest))
    assert parquet.verify_archive(copy) == []


@pytest.fixture(scope='module')
def varied(tmp_path_factory):
    """The IEEE 39-bus network with one line that is built, one that is decommissioned and a transformer switched off."""
    model = cgmes_ieee39.model()
    built, gone, off = model.branches[3], model.branches[5], model.branches[-1]
    first, second = Stage('one', large_dataset.YEAR_START + 50 * 3600), Stage('two', large_dataset.YEAR_START + 90 * 3600)
    first.changes, second.changes = {built: (ADD, 0)}, {gone: (DELETE, 0), off: (DELTA, 1)}
    model.variations = (Variation('Plan', first, second),)
    path = tmp_path_factory.mktemp('varied') / 'ieee39.sqlite3'
    large_dataset.build(path, window=24, model=model)
    return path, [item.loc_name for item in (built, gone, off)]


def test_import_and_cgmes_map_together_say_what_is_there_when(varied, monkeypatch, tmp_path):
    path, (built, gone, off) = varied
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setenv('OA_MAP_DIR', str(tmp_path / 'maps'))
    from app.main import app
    with TestClient(app, base_url='http://localhost', client=('127.0.0.1', 50000)) as client:
        [name] = saved(client)
        url = f'/api/simulation/maps/{name}/variations'
        answer = client.get(url)
        assert client.get(url, headers={'If-None-Match': answer.headers['etag']}).status_code == 304
        assert client.get('/api/simulation/maps/none/variations').status_code == 404
    found, start = answer.json(), large_dataset.YEAR_START
    assert found['stages'] == [{'t': start + 50 * 3600, 'label': 'Plan/one'}, {'t': start + 90 * 3600, 'label': 'Plan/two'}]
    assert {item['name']: item['states'] for item in found['objects']} == {
        built: [[None, start + 50 * 3600, 'not_built', 'Plan/one']], gone: [[start + 90 * 3600, None, 'removed', 'Plan/two']],
        off: [[start + 90 * 3600, None, 'out_of_service', 'Plan/two']]}
    assert all(len(item['layers']) == 1 for item in found['objects']) and found['not_drawn'] == []


def test_an_import_does_not_fail_over_its_variations(tmp_path, monkeypatch):
    monkeypatch.setattr(variation_states, 'read', lambda _app: 1 / 0)
    path = tmp_path / 'plain.sqlite3'
    large_dataset.build(path, branches=20, cases=1, contingencies=0, window=3)
    opened = ScenarioStore(path)
    try:
        assert opened.db.execute('SELECT status FROM assessments').fetchone()[0] == 'complete'
        assert opened.db.execute('SELECT COUNT(*) FROM variation_stages').fetchone()[0] == 0
    finally:
        opened.close()
