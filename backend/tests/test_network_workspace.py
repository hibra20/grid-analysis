"""Cross-scenario clock/map data and explicit, auditable Redispatch hourly deliveries."""

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.simulation import network, redispatch, settings, timepoint, values
from app.simulation.store import ScenarioStore, LAYOUT_VERSION


@pytest.fixture
def store(ieee39_example, tmp_path):
    path = tmp_path / 'results.sqlite3'
    with sqlite3.connect(ieee39_example) as original, sqlite3.connect(path) as target:
        original.backup(target)
    if values.folder(ieee39_example).is_dir():
        # Raw files are immutable; these tests only add metadata and external Redispatch rows.
        values.folder(path).symlink_to(values.folder(ieee39_example), target_is_directory=True)
    opened = ScenarioStore(path)
    yield opened
    opened.close()


def context(store):
    timeline = network.timeline(store)
    first = timeline['scenarios'][0]['id']
    plant = store.db.execute("SELECT element_id FROM elements WHERE class_name='ElmSym' LIMIT 1").fetchone()[0]
    t = timeline['times'][0]
    return timeline['analysis'], first, plant, t - t % 3600


def delivery(scenario, plant, t, energy='2.5', price='80'):
    iso = lambda n: datetime.fromtimestamp(n, timezone.utc).isoformat()
    return ','.join(redispatch.FIELDS) + '\n' + ','.join((scenario, plant, iso(t), iso(t+3600), energy, price)) + '\n'


def test_heatmap_cells_keep_actual_peak_times_and_all_scenarios(store):
    result = network.timeline(store, points=12)
    assert len(result['scenarios']) == 6 and len(result['columns']) <= 12
    assert result['times'] == sorted(set(result['times']))
    for scenario in result['scenarios']:
        _row, runs = timepoint._scenario(store, scenario['id'])
        raw = timepoint.run_times(store, runs['OUTAGE'])['rows']
        for column, cell in zip(result['columns'], scenario['cells']):
            actual = [(t,r[0]) for t,r in raw.items() if column['start'] <= t <= column['end'] and r[0] is not None]
            assert cell['value'] == max(v for _t,v in actual)
            assert raw[cell['t']][0] == cell['value']


def test_heatmap_follows_the_chosen_resolution_in_utc_buckets(store):
    day = 86400
    result = network.timeline(store, bucket_seconds=day)
    assert result['bucket_seconds'] == day and result['times'] == network.timeline(store)['times']
    assert all(c['start'] // day == c['end'] // day for c in result['columns'])
    assert [c['start'] // day for c in result['columns']] == sorted({t // day for t in result['times']})
    for scenario in result['scenarios']:
        _row, runs = timepoint._scenario(store, scenario['id'])
        raw = timepoint.run_times(store, runs['OUTAGE'])['rows']
        for column, cell in zip(result['columns'], scenario['cells']):
            actual = [r[0] for t, r in raw.items() if column['start'] <= t <= column['end'] and r[0] is not None]
            assert (cell and cell['value']) == (max(actual) if actual else None)


def test_exact_hour_asset_and_generators_are_kept_separate_from_redispatch(store):
    analysis, scenario, plant, t = context(store)
    result = network.at_time(store, analysis, t, plant)
    assert len(result['scenarios']) == 6
    assert len(result['plants']) == 6 * 9  # nine generators; the external grid is not a power plant
    assert result['delivery'] is None
    assert all(p['cost_eur'] is None and p['energy_mwh'] is None for p in result['plants'])
    assert any(p['active_power_mw'] is not None for p in result['plants'])
    own = next(s for s in result['scenarios'] if s['id'] == scenario)
    assert own['value'] == next(p['active_power_mw'] for p in result['plants'] if p['element_id'] == plant and p['scenario_id'] == scenario)
    absent = network.at_time(store, analysis, t - 1, plant)
    assert all(s['value'] is None and not s['has_time'] for s in absent['scenarios'])


@pytest.mark.parametrize('class_name,expected', [('ElmLne', {'loading', 'active_power', 'reactive_power', 'current'}), ('ElmTerm', {'voltage'}), ('ElmSym', {'active_power', 'reactive_power', 'current'})])
def test_hover_all_metrics_across_scenarios_are_exact_samples_with_units(store, class_name, expected):
    analysis, _scenario, _plant, t = context(store)
    element = store.db.execute('SELECT element_id FROM elements WHERE assessment_id=? AND class_name=? LIMIT 1', (analysis, class_name)).fetchone()[0]
    result = network.equipment_at_time(store, analysis, t, element)
    assert len(result['scenarios']) == 6
    for row in result['scenarios']:
        _scenario, runs = timepoint._scenario(store, row['id'])
        assert {m['id'] for m in row['metrics']} == expected
        for metric in row['metrics']:
            assert metric['unit'] in {'%', 'MW', 'Mvar', 'kA', 'p.u.'}
            for kind, field in [('OUTAGE', 'value'), ('REF', 'ref')]:
                raw = values.query(store.db, runs[kind], 'SELECT v.value FROM analysis_series se JOIN analysis_values v ON v.series_id=se.id WHERE se.run_id=? AND se.element_id=? AND se.metric_id=? AND v.t=?', (runs[kind], element, metric['id'], t))
                assert metric[field] == raw[0][0]
            assert metric['delta'] == pytest.approx(metric['value'] - metric['ref'])
    missing = network.equipment_at_time(store, analysis, t-1, element)
    assert all(not s['has_time'] and all(m['value'] is None and m['ref'] is None and m['delta'] is None for m in s['metrics']) for s in missing['scenarios'])


def test_hover_redispatch_is_for_selected_generator_and_hour_and_outage_state_is_separate(store):
    analysis, scenario, plant, t = context(store)
    redispatch.import_csv(store, analysis, 'hover.csv', 'planned', delivery(scenario, plant, t, '-25.5', '42.75'))
    result = network.equipment_at_time(store, analysis, t+1800, plant)
    own = next(s for s in result['scenarios'] if s['id']==scenario)
    assert not own['has_time'] and own['redispatch'] == {'energy_mwh': -25.5, 'price_eur_per_mwh': 42.75, 'cost_eur': -1090.125}
    assert all(s['redispatch'] is None for s in result['scenarios'] if s['id']!=scenario)
    line = store.db.execute("SELECT element_id FROM elements WHERE assessment_id=? AND name='Line 02 - 03'", (analysis,)).fetchone()[0]
    branch = network.equipment_at_time(store, analysis, t, line)
    assert next(s for s in branch['scenarios'] if s['id']==scenario)['outaged']
    assert all(s['redispatch'] is None for s in branch['scenarios'])
    assert network.equipment_at_time(store, analysis, t, 'unknown') is None


def test_hourly_costs_preserve_sign_zero_missing_values_and_latest_revision(store):
    analysis, scenario, plant, t = context(store)
    redispatch.import_csv(store, analysis, 'first.csv', 'planned', delivery(scenario,plant,t,'-2.5','80.125'))
    first = network.at_time(store, analysis, t+1800, plant)
    row = next(p for p in first['plants'] if p['scenario_id']==scenario and p['element_id']==plant)
    assert row['cost_eur'] == -200.3125 and row['price_eur_per_mwh'] == 80.125
    assert first['hour_start'] == t
    assert any(p['cost_eur'] is None for p in first['plants'])
    stored = store.db.execute('SELECT cost_eur FROM redispatch_hours').fetchone()[0]
    assert Decimal(stored) == Decimal('-200.3125')
    redispatch.import_csv(store, analysis, 'second.csv', 'delivered', delivery(scenario,plant,t,'0','80.125'))
    second = network.at_time(store, analysis, t, plant)
    own = next(s for s in second['scenarios'] if s['id']==scenario)
    assert own['redispatch']['cost_eur'] == 0
    assert second['delivery']['quantity_kind'] == 'delivered'
    assert store.db.execute('SELECT COUNT(*) FROM redispatch_imports').fetchone()[0] == 2
    assert network.at_time(store, analysis, t+3600, plant)['scenarios'][0]['redispatch'] is None
    heatmap = network.timeline(store, analysis, metric='redispatch')
    assert heatmap['scenarios'][0]['cells'] == [{'t': t, 'value': 0.0}]
    assert all(cell is None for s in heatmap['scenarios'][1:] for cell in s['cells'])


@pytest.mark.parametrize('problem', ['NaN', 'huge-exponent', 'duplicate', 'foreign', 'half-hour', 'no-zone'])
def test_invalid_deliveries_are_atomic_and_do_not_guess_mappings(store, problem):
    analysis, scenario, plant, t = context(store)
    text = delivery(scenario,plant,t)
    if problem == 'NaN': text = delivery(scenario,plant,t,energy='NaN')
    if problem == 'huge-exponent': text = delivery(scenario,plant,t,energy='1e999999999')
    if problem == 'duplicate': text += text.splitlines()[1] + '\n'
    if problem == 'foreign': text = delivery('other-analysis',plant,t)
    if problem == 'half-hour': text = delivery(scenario,plant,t+1800)
    if problem == 'no-zone': text = text.replace('+00:00','')
    with pytest.raises(ValueError):
        redispatch.import_csv(store,analysis,'invalid.csv','delivered',text)
    assert store.db.execute('SELECT COUNT(*) FROM redispatch_imports').fetchone()[0] == 0
    assert store.db.execute('SELECT COUNT(*) FROM redispatch_hours').fetchone()[0] == 0


def test_large_decimal_products_keep_every_supplied_digit_and_cost_only_hours_are_navigable(store):
    analysis, scenario, plant, t = context(store)
    energy, price = '999999999999.123456789', '-999999999999.987654321'
    outside = t - 10*86400
    redispatch.import_csv(store,analysis,'exact.csv','delivered',delivery(scenario,plant,outside,energy,price))
    stored = store.db.execute('SELECT cost_eur FROM redispatch_hours').fetchone()[0]
    assert stored == '-999999999999111111110000.010821521112635269'
    timeline = network.timeline(store)
    assert outside in timeline['times']
    hour = network.at_time(store,analysis,outside,plant)
    assert not any(s['has_time'] for s in hour['scenarios'])
    assert next(p for p in hour['plants'] if p['scenario_id']==scenario and p['element_id']==plant)['cost_eur'] is not None


def test_network_routes_and_network_mode_cannot_import(store, monkeypatch):
    from app.main import app
    analysis, scenario, plant, t = context(store)
    monkeypatch.setattr(settings,'ANALYSIS_DB_PATH',store.path)
    monkeypatch.setattr(settings,'ALLOW_DB_SWITCH',False)
    with TestClient(app) as client:
        assert client.get('/api/simulation/network/timeline').status_code == 200
        assert client.get('/api/simulation/network/timeline?metric=unknown').status_code == 422
        assert client.get('/api/simulation/network/timeline?start=2&end=1').status_code == 422
        assert client.get('/api/simulation/network/at-time',params={'analysis':analysis,'t':t,'element':plant}).json()['element']['element_id']==plant
        assert len(client.get('/api/simulation/network/equipment-at-time',params={'analysis':analysis,'t':t,'element':plant}).json()['scenarios'])==6
        assert client.get('/api/simulation/network/equipment-at-time',params={'analysis':analysis,'t':t,'element':'unknown'}).status_code==404
        assert client.get('/api/simulation/network/equipment-at-time',params={'analysis':'other','t':t,'element':plant}).status_code==404
        assert client.get('/api/simulation/network/equipment-at-time',params={'t':t}).status_code==422
        body={'analysis':analysis,'source':'x.csv','quantity_kind':'delivered','csv':delivery(scenario,plant,t)}
        assert client.post('/api/simulation/redispatch/import',json=body).status_code == 403
        monkeypatch.setattr(settings,'ALLOW_DB_SWITCH',True)
        assert client.post('/api/simulation/redispatch/import',json=body).status_code == 200


def test_archive_roundtrip_keeps_external_delivery_revision_and_exact_costs(store,tmp_path):
    from app.archive.parquet import export_analysis, import_analysis
    analysis, scenario, plant, t = context(store)
    costs = delivery(scenario,plant,t,'3.125','78.1234') + delivery('REF',plant,t,'-1','10').splitlines()[1] + '\n'
    redispatch.import_csv(store,analysis,'market.csv','requested',costs)
    archive=export_analysis(store.path,analysis,tmp_path/'archive')
    target=tmp_path/'restore.sqlite3'
    import_analysis(archive,target)
    restored=ScenarioStore(target)
    try:
        assert restored.db.execute('PRAGMA user_version').fetchone()[0]==LAYOUT_VERSION
        for table in ('redispatch_imports','redispatch_hours','redispatch_reference_hours'):
            assert [tuple(r) for r in restored.db.execute('SELECT * FROM '+table)]==[tuple(r) for r in store.db.execute('SELECT * FROM '+table)]
    finally:
        restored.close()


def test_legacy_database_exports_read_only_without_redispatch_tables(store,tmp_path):
    from app.archive.parquet import export_analysis, import_analysis
    analysis, _scenario, _plant, _t = context(store)
    store.db.executescript('DROP TABLE redispatch_hours; DROP TABLE redispatch_imports; PRAGMA user_version=17;')
    archive = export_analysis(store.path, analysis, tmp_path/'legacy-archive')
    assert store.db.execute('PRAGMA user_version').fetchone()[0] == 17
    assert not store.db.execute("SELECT 1 FROM sqlite_master WHERE name='redispatch_hours'").fetchone()
    target=tmp_path/'legacy-restore.sqlite3'
    import_analysis(archive,target)
    restored=ScenarioStore(target)
    try:
        assert restored.db.execute('SELECT COUNT(*) FROM redispatch_hours').fetchone()[0]==0
        assert network.timeline(restored)['analysis']==analysis
    finally:
        restored.close()


def test_cost_comparison_pairs_generator_hours_and_keeps_legacy_costs(store, monkeypatch):
    from app.main import app

    analysis, scenario, plant, t = context(store)
    refs = redispatch.reference_runs(store.db, analysis)
    ref = 'REF:' + refs[scenario]
    header, first = delivery(scenario, plant, t, '2', '10').splitlines()
    def row(owner, hour, energy, price):
        return delivery(owner, plant, hour, energy, price).splitlines()[1]

    source = '\n'.join([header, first, row(scenario, t + 3600, '1', '-3.25'),
                        row(ref, t, '3', '10'), row(ref, t + 7200, '4', '2')])
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', store.path)
    monkeypatch.setattr(settings, 'ALLOW_DB_SWITCH', True)
    params = {'analysis': analysis, 'source': 'delivery.csv', 'quantity_kind': 'planned'}
    with TestClient(app) as client:
        path = '/api/simulation/redispatch/'
        assert client.get(path + 'comparison', params={'analysis': analysis}).json()['delivery'] is None
        result = client.post(path + 'import-csv', params=params, content=source.encode())
        assert result.status_code == 200 and result.json()['rows'] == 4
        view = client.get(path + 'comparison', params={'analysis': analysis})
        by_id = {r['id']: r for r in view.json()['scenarios']}
        own = by_id[scenario]
        assert (own['scenario_eur'], own['ref_eur'], own['delta_eur']) == ('16.75', '38', '-10')
        assert (own['matched_scenario_eur'], own['matched_ref_eur']) == ('20', '30')
        assert (own['scenario_rows'], own['ref_rows'], own['matched_rows']) == (2, 2, 1)
        assert all(r['delta_eur'] is None for sid, r in by_id.items() if sid != scenario)
        # A rejected duplicate (including REF aliases) leaves the previous revision intact.
        dup = client.post(path + 'import-csv', params=params, content=(source + '\n' + row('REF', t, '0', '10')).encode())
        assert dup.status_code == 422 and 'Duplicate' in dup.text
        assert redispatch.latest(store.db, analysis)['id'] == result.json()['id']
        zero = '\n'.join([header, row(scenario, t, '0', '10'), row(ref, t, '0', '2')])
        assert client.post(path + 'import-csv', params=params, content=zero).status_code == 200
        updated = client.get(path + 'comparison', params={'analysis': analysis}, headers={'If-None-Match': view.headers['etag']})
        assert updated.status_code == 200
        assert next(r for r in updated.json()['scenarios'] if r['id'] == scenario)['delta_eur'] == '0'
        unchanged = client.get(path + 'comparison', params={'analysis': analysis}, headers={'If-None-Match': updated.headers['etag']})
        assert unchanged.status_code == 304
        # Legacy delivery with no baseline must not use the reference from the earlier revision.
        redispatch.import_csv(store, analysis, 'legacy.csv', 'planned', header + '\n' + first)
        legacy = client.get(path + 'comparison', params={'analysis': analysis}).json()
        own = next(r for r in legacy['scenarios'] if r['id'] == scenario)
        assert own['scenario_eur'] == '20' and own['ref_eur'] is None and own['delta_eur'] is None
        monkeypatch.setattr(settings, 'ALLOW_DB_SWITCH', False)
        assert client.post(path + 'import-csv', params=params, content=zero).status_code == 403


def test_reference_ids_must_identify_the_linked_run_when_scenarios_have_different_refs(store):
    analysis, first, plant, t = context(store)
    second = next(s for s in redispatch.reference_runs(store.db, analysis) if s != first)
    with store.db:
        store.db.execute("DELETE FROM scenario_runs WHERE scenario_id=? AND kind='REF'", (second,))
        # Use another scenario's outage run to represent a distinct, stored reference in this fixture.
        other = timepoint._scenario(store, first)[1]['OUTAGE']
        store.db.execute("INSERT INTO scenario_runs VALUES(?,?,'REF')", (second, other))
    with pytest.raises(ValueError, match='specific REF'):
        redispatch.import_csv(store, analysis, 'ambiguous.csv', 'planned', delivery('REF', plant, t))
    source = delivery(second, plant, t) + delivery('REF:' + other, plant, t, '1', '10').splitlines()[1]
    redispatch.import_csv(store, analysis, 'explicit.csv', 'planned', source)
    result = redispatch.comparison(store.db, [r for r, _ in network._scenarios(store, analysis)],
                                   redispatch.reference_runs(store.db, analysis), redispatch.latest(store.db, analysis))
    assert next(row for row in result if row['id'] == second)['delta_eur'] == '190.0'
    assert next(row for row in result if row['id'] == first)['ref_eur'] is None


def test_streaming_upload_accepts_a_full_year_across_six_scenarios_and_ref(store, monkeypatch):
    from app.main import app

    analysis, _, plant, first = context(store)
    owners = [s['id'] for s, _ in network._scenarios(store, analysis)]
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', store.path)
    monkeypatch.setattr(settings, 'ALLOW_DB_SWITCH', True)

    def chunks():
        yield (','.join(redispatch.FIELDS) + '\n').encode()
        for hour in range(8760):
            t = first + 3600 * hour
            utc = datetime.fromtimestamp(t, timezone.utc).isoformat()
            end = datetime.fromtimestamp(t + 3600, timezone.utc).isoformat()
            yield ''.join(f'{s},{plant},{utc},{end},1,{1 if s == "REF" else 2}\n' for s in [*owners, 'REF']).encode()

    with TestClient(app) as client:
        response = client.post('/api/simulation/redispatch/import-csv', content=chunks(),
                               params={'analysis': analysis, 'source': 'annual.csv', 'quantity_kind': 'planned'})
        assert response.status_code == 200 and response.json()['rows'] == 7 * 8760
        result = client.get('/api/simulation/redispatch/comparison', params={'analysis': analysis}).json()
        assert len(result['scenarios']) == 6
        assert all(r['delta_eur'] == '8760' and r['matched_rows'] == 8760 for r in result['scenarios'])


def test_redispatch_comparison_scope_counts_only_generators_inside_it(store, monkeypatch):
    from app.main import app

    analysis, scenario, _, t = context(store)
    plants = store.db.execute("SELECT element_id,grid,nominal_kv FROM elements WHERE assessment_id=? "
                              "AND class_name='ElmSym' ORDER BY element_id", (analysis,)).fetchall()
    inside, outside = plants[0], next(p for p in plants if p['nominal_kv'] != plants[0]['nominal_kv'] or p['grid'] != plants[0]['grid'])
    rows = [delivery(scenario, inside['element_id'], t, '1', '100'), delivery('REF', inside['element_id'], t, '1', '40'),
            delivery(scenario, outside['element_id'], t, '1', '7'), delivery('REF', outside['element_id'], t, '1', '3')]
    source = rows[0] + ''.join(r.splitlines()[1] + '\n' for r in rows[1:])
    redispatch.import_csv(store, analysis, 'scoped.csv', 'planned', source)
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', store.path)
    with TestClient(app) as client:
        path = '/api/simulation/redispatch/comparison'
        whole = client.get(path, params={'analysis': analysis}).json()
        own = next(r for r in whole['scenarios'] if r['id'] == scenario)
        assert whole['scoped'] is False and Decimal(own['delta_eur']) == Decimal(107 - 43)
        if inside['nominal_kv'] != outside['nominal_kv']:
            params = {'analysis': analysis, 'kv': inside['nominal_kv']}
        else:
            params = {'analysis': analysis, 'grid': inside['grid']}
        scoped = client.get(path, params=params).json()
        own = next(r for r in scoped['scenarios'] if r['id'] == scenario)
        # Scenario and REF are restricted alike, so the delta is that of the generator inside the scope only.
        assert scoped['scoped'] is True and Decimal(own['delta_eur']) == Decimal(60)
        assert own['scenario_rows'] == 1 and own['ref_rows'] == 1 and own['matched_rows'] == 1


def test_redispatch_comparison_follows_the_time_range_of_the_evaluation(store, monkeypatch):
    from app.main import app

    analysis, scenario, plant, t = context(store)
    rows = [delivery(scenario, plant, t, '1', '100'), delivery('REF', plant, t, '1', '40'),
            delivery(scenario, plant, t + 3600, '1', '7'), delivery('REF', plant, t + 3600, '1', '3')]
    source = rows[0] + ''.join(r.splitlines()[1] + '\n' for r in rows[1:])
    redispatch.import_csv(store, analysis, 'timed.csv', 'planned', source)
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', store.path)
    with TestClient(app) as client:
        path = '/api/simulation/redispatch/comparison'
        whole = next(r for r in client.get(path, params={'analysis': analysis}).json()['scenarios'] if r['id'] == scenario)
        assert Decimal(whole['delta_eur']) == Decimal(64) and whole['matched_rows'] == 2
        # Only the second hour lies completely inside the range; scenario and REF are cut alike.
        later = client.get(path, params={'analysis': analysis, 'start': t + 3600, 'end': t + 7200}).json()
        own = next(r for r in later['scenarios'] if r['id'] == scenario)
        assert later['start'] == t + 3600 and Decimal(own['delta_eur']) == Decimal(4)
        assert own['scenario_rows'] == 1 and own['ref_rows'] == 1 and own['matched_rows'] == 1
        # An hour cut by the range is left out, not split.
        cut = client.get(path, params={'analysis': analysis, 'start': t + 1800, 'end': t + 7200}).json()
        assert next(r for r in cut['scenarios'] if r['id'] == scenario)['scenario_rows'] == 1
        assert client.get(path, params={'analysis': analysis, 'start': t + 10, 'end': t}).status_code == 422


def test_redispatch_energy_is_split_by_direction_and_never_netted_into_a_need(store):
    analysis, scenario, plant, t = context(store)
    rows = [delivery(scenario, plant, t, '2.5', '80'), delivery(scenario, plant, t + 3600, '-2.5', '80'),
            delivery('REF', plant, t, '1', '80')]
    source = rows[0] + ''.join(r.splitlines()[1] + '\n' for r in rows[1:])
    redispatch.import_csv(store, analysis, 'energy.csv', 'planned', source)
    result = redispatch.comparison(store.db, [r for r, _ in network._scenarios(store, analysis)],
                                   redispatch.reference_runs(store.db, analysis), redispatch.latest(store.db, analysis))
    own = next(row for row in result if row['id'] == scenario)
    # An increase and an equal decrease: net 0, but 5 MWh moved; nothing is read as a net need.
    assert {key: Decimal(value) for key, value in own['scenario_energy'].items()} == {
        'up_mwh': Decimal('2.5'), 'down_mwh': Decimal('2.5'), 'net_mwh': 0, 'absolute_mwh': Decimal(5)}
    assert Decimal(own['ref_energy']['up_mwh']) == 1 and Decimal(own['ref_energy']['down_mwh']) == 0


def test_redispatch_profile_sums_per_month_exactly_with_a_running_total(store, monkeypatch):
    from app.main import app

    analysis, scenario, plant, t = context(store)
    rows = [delivery(scenario, plant, t, '1', '100'), delivery(scenario, plant, t + 3600, '-1', '30'),
            delivery('REF', plant, t, '1', '40')]
    source = rows[0] + ''.join(r.splitlines()[1] + '\n' for r in rows[1:])
    redispatch.import_csv(store, analysis, 'profile.csv', 'planned', source)
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', store.path)
    with TestClient(app) as client:
        found = client.get('/api/simulation/redispatch/profile', params={'analysis': analysis}).json()
        assert len(found['buckets']) == 1
        own = next(s for s in found['series'] if s['id'] == scenario)
        ref = next(s for s in found['series'] if s['id'] == 'REF')
        # 1 MWh x 100 + (-1 MWh) x 30 = 70 EUR; one MWh up, one down.
        assert Decimal(own['cost_eur'][0]) == 70 and Decimal(own['cumulative_eur'][0]) == 70 and own['hours'] == [2]
        assert Decimal(own['energy'][0]['up_mwh']) == 1 and Decimal(own['energy'][0]['down_mwh']) == 1
        assert Decimal(ref['cost_eur'][0]) == 40
        others = [s for s in found['series'] if s['id'] not in (scenario, 'REF')]
        assert all(s['cost_eur'] == [None] and s['cumulative_eur'] == [None] for s in others), "unknown, never 0"
        daily = client.get('/api/simulation/redispatch/profile', params={'analysis': analysis, 'resolution': 'day'})
        assert daily.status_code == 200 and len(daily.json()['buckets']) >= 1
        assert client.get('/api/simulation/redispatch/profile', params={'analysis': analysis, 'resolution': 'hour'}).status_code == 422
