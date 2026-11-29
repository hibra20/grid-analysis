"""Across-scenarios aggregation: windowed maxima, like-for-like deltas, LODF, switched-off lines."""

from pathlib import Path
import sys
from app.simulation.across import across_scenarios
from app.simulation.store import ScenarioStore

from tests.qds_fixture import create_dummy_database


def load(tmp_path):
    store = ScenarioStore(str(create_dummy_database(tmp_path / "demo.sqlite3")))
    result = across_scenarios(store)
    store.close()
    ids = {s["name"]: s["id"] for s in result["scenarios"]}
    lines = {line["name"]: line for line in result["lines"]}
    return result, ids, lines


def test_buses_are_excluded_and_every_scenario_is_listed(tmp_path):
    result, ids, lines = load(tmp_path)
    assert {line["type"] for line in lines.values()} == {"line", "transformer"}  # all branch equipment
    assert len(ids) == 8 and len(lines) == 10
    assert not any("Busbar" in name for name in lines)
    assert result["has_lodf"]


def test_scenario_value_delta_and_lodf_for_single_outage(tmp_path):
    _, ids, lines = load(tmp_path)
    cell = lines["Line North–East"]["cells"][ids["Outage Line North"]]
    assert round(cell["value"], 1) == 128.2  # 64 % base + 64 pp inside the outage window
    assert round(cell["delta"], 1) == 64.2  # like for like: REF maximum in the same window
    assert round(cell["lodf"], 2) == 0.55
    assert lines["Line North–East"]["base"] == 64.0


def test_switched_off_line_has_no_value_and_no_delta(tmp_path):
    _, ids, lines = load(tmp_path)
    cell = lines["Line North–West"]["cells"][ids["Outage Line North"]]
    assert cell["outaged"] and cell["value"] is None and cell["delta"] is None


def test_unaffected_line_has_zero_delta(tmp_path):
    _, ids, lines = load(tmp_path)
    cell = lines["Transformer North T1"]["cells"][ids["Outage Line South"]]
    assert not cell["outaged"] and abs(cell["delta"]) < 1e-9


def test_several_scenarios_come_in_one_answer_like_one_by_one(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    path = create_dummy_database(tmp_path / "demo.sqlite3")
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    with TestClient(app) as client:
        ids = [s["id"] for s in client.get("/api/simulation/across-scenarios/index").json()["scenarios"]][:3]
        batch = client.get("/api/simulation/across-scenarios/cells", params={"ids": [*ids, "missing"]}).json()["cells"]
        single = [client.get(f"/api/simulation/across-scenarios/{i}/cells").json() for i in ids]
        assert client.get("/api/simulation/across-scenarios/cells").status_code == 422  # at least one id
    assert list(batch) == [*ids, "missing"] and batch["missing"] is None
    assert [batch[i] for i in ids] == single


def test_endpoint_returns_the_aggregation_read_only(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    path = create_dummy_database(tmp_path / "demo.sqlite3")
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    with TestClient(app) as client:
        body = client.get("/api/simulation/across-scenarios").json()
    assert len(body["scenarios"]) == 8 and len(body["lines"]) == 10 and body["has_lodf"]
    store = ScenarioStore(str(path))
    assert store.db.execute("SELECT COUNT(*) FROM pf_scenarios").fetchone()[0] == 8
    store.close()


def test_overload_time_relates_to_the_simulation_period_not_to_scenarios(tmp_path):
    result, ids, lines = load(tmp_path)
    assert result["period_hours"] == 168.0  # 672 steps of 15 minutes
    cell = lines["Line Central–South"]["cells"][ids["Outage Line South"]]
    assert cell["outaged"] and cell["hours_over"] is None
    cell = lines["Line North–East"]["cells"][ids["Outage Line North"]]
    over100, over110, over120 = cell["hours_over"]
    assert 0 < over120 <= over110 <= over100 < 24  # only inside the one-day outage window
    quiet = lines["Transformer North T1"]["cells"][ids["Outage Line South"]]
    assert quiet["hours_over"] == [0.0, 0.0, 0.0]


def test_busbars_carry_voltage_ranges_limits_and_hours_outside_the_band(tmp_path):
    result, ids, _ = load(tmp_path)
    buses = {bus["name"]: bus for bus in result["buses"]}
    assert set(buses) == {"Busbar North", "Busbar South", "Busbar East"}
    south = buses["Busbar South"]
    assert south["limits"] == [0.9, 1.1]
    assert result["voltage_unit"] == "p.u."
    cell = south["cells"][ids["Outage Transformer South"]]
    assert cell["out"][0] < 0.9 <= cell["ref"][0]  # band violated by the outage, REF within the band
    assert cell["hours_outside"] > 0
    calm = south["cells"][ids["Outage Line North"]]
    assert calm["hours_outside"] == 0
    east = buses["Busbar East"]["cells"][ids["Outage Line East"]]
    assert east["out"][1] > 1.1 >= east["ref"][1]  # overvoltage


def test_store_can_be_closed_from_another_thread(tmp_path):
    """FastAPI opens a request-scoped store in one worker thread and may close it in another."""
    import threading

    store = ScenarioStore(str(tmp_path / "t.sqlite3"))
    errors = []

    def close():
        try:
            store.close()
        except Exception as exc:  # pragma: no cover - the failure being tested
            errors.append(exc)

    thread = threading.Thread(target=close)
    thread.start()
    thread.join()
    assert errors == []


def test_index_reads_no_samples_and_cells_are_cached(tmp_path):
    from app.simulation import across

    store = ScenarioStore(str(create_dummy_database(tmp_path / "demo.sqlite3")))
    statements = []
    store.db.set_trace_callback(statements.append)
    index = across.scenario_index(store)
    assert len(index["scenarios"]) == 8 and index["has_lodf"]
    assert not any("analysis_values" in sql for sql in statements)  # nothing heavy for the overview
    store.db.set_trace_callback(None)

    across._CELLS_CACHE.hits = 0
    first = across.scenario_cells(store, index["scenarios"][0]["id"])
    again = across.scenario_cells(store, index["scenarios"][0]["id"])
    assert again is first and across._CELLS_CACHE.hits == 1
    assert across.scenario_cells(store, "missing") is None
    store.close()


def test_per_scenario_cells_compose_to_the_combined_payload(tmp_path):
    from app.simulation import across

    store = ScenarioStore(str(create_dummy_database(tmp_path / "demo.sqlite3")))
    index = across.scenario_index(store)
    parts = {s["id"]: across.scenario_cells(store, s["id"]) for s in index["scenarios"]}
    # Merging the parts of only the first scenarios (progressive loading) keeps their order and values.
    first_two = {k: v for k, v in list(parts.items())[:2]}
    partial = across.merge_cells(index, first_two)
    full = across.across_scenarios(store)
    assert [s["id"] for s in partial["scenarios"]] == [s["id"] for s in index["scenarios"][:2]]
    assert len(full["scenarios"]) == 8 and len(full["lines"]) == 10 and len(full["buses"]) == 3
    line = next(item for item in full["lines"] if item["name"] == "Line North–East")
    sid = next(s["id"] for s in full["scenarios"] if s["name"] == "Outage Line North")
    assert round(line["cells"][sid]["value"], 1) == 128.2 and line["base"] == 64.0
    store.close()


def test_lazy_endpoints_serve_index_and_cells(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    path = create_dummy_database(tmp_path / "demo.sqlite3")
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    with TestClient(app) as client:
        index = client.get("/api/simulation/across-scenarios/index").json()
        first = index["scenarios"][0]["id"]
        cells = client.get(f"/api/simulation/across-scenarios/{first}/cells").json()
        assert client.get("/api/simulation/across-scenarios/missing/cells").status_code == 404
    assert cells["scenario_id"] == first and len(cells["lines"]) == 10 and len(cells["buses"]) == 3
    assert "cell" in cells["lines"][0] and "ref_full" in cells["lines"][0]


def test_grid_comes_from_the_powerfactory_path():
    from app.simulation.grids import grid_name

    assert grid_name(r"\User\P.IntPrj\Network Model.IntPrjfolder\Network Data.IntPrjfolder\D7 Grid.ElmNet\L1.ElmLne") == "D7 Grid"
    assert grid_name(r"\User\P.IntPrj\D7 Grid.ElmNet\Site.ElmSite\S1.ElmSubstat\BB.ElmTerm") == "D7 Grid"
    assert grid_name("Dummy/Line North") == ""
    assert grid_name(None) == ""


def test_grid_filter_data_lists_lines_buses_components_and_profile(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    path = create_dummy_database(tmp_path / "grids.sqlite3")
    store = ScenarioStore(str(path))
    north = ("line-north", "line-northeast", "transformer-north", "bus-north")
    with store.db:
        for element_id in north:
            store.db.execute(
                "UPDATE analysis_elements SET path='\\Dummy.IntPrj\\D7 Grid.ElmNet\\' || name WHERE id=?", (element_id,)
            )
        store.db.execute(
            "UPDATE analysis_elements SET path='\\Dummy.IntPrj\\D8 Grid.ElmNet\\' || name WHERE path NOT LIKE '%.ElmNet%'"
        )
    store.close()
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    with TestClient(app) as client:
        assert client.get("/api/simulation/grids").json() == [
            {"name": "D7 Grid", "elements": 4},
            {"name": "D8 Grid", "elements": 9},
        ]
        body = client.get("/api/simulation/across-scenarios").json()
        assert {line["name"]: line["grid"] for line in body["lines"]}["Line North–East"] == "D7 Grid"
        assert {bus["name"]: bus["grid"] for bus in body["buses"]}["Busbar South"] == "D8 Grid"
        run_id = client.get("/api/simulation/facilities").json()[0]["id"]
        components = client.get(f"/api/simulation/facilities/{run_id}/components").json()
        assert {c["grid"] for c in components} == {"D7 Grid", "D8 Grid"}


def test_the_summary_prepared_by_the_script_is_read_instead_of_reducing_every_value(tmp_path, monkeypatch):
    import json

    from app.simulation import across

    store = ScenarioStore(str(create_dummy_database(tmp_path / "prepared.sqlite3")))
    ids = [row[0] for row in store.db.execute("SELECT id FROM pf_scenarios")]
    computed = {i: json.loads(json.dumps(across._with_nominal_kv(store.db, i, across._scenario_cells(store, i, across.DEFAULT_LIMITS))))
                for i in ids}
    for i in ids:
        assert across.prepare_cells(store, i)

    def no_reduction(*args):
        raise AssertionError("reduced although a prepared summary exists")

    monkeypatch.setattr(across, "_scenario_cells", no_reduction)
    assert {i: across.scenario_cells(store, i) for i in ids} == computed
    store.close()


def test_a_prepared_summary_is_not_used_after_its_lodf_was_calculated_again(tmp_path, monkeypatch):
    import json

    from app.simulation import across

    store = ScenarioStore(str(create_dummy_database(tmp_path / "stale.sqlite3")))
    row = store.db.execute("SELECT id, outages FROM pf_scenarios").fetchone()
    across.prepare_cells(store, row["id"])
    assert across._prepared_cells(store.db, row["id"], across.DEFAULT_LIMITS) is not None
    key = ",".join(sorted(json.loads(row["outages"])))
    store.save_lodf([(key, "line-ring", 0.5, None, None)])
    assert across._prepared_cells(store.db, row["id"], across.DEFAULT_LIMITS) is None
    store.close()


def test_a_scenario_calculated_again_replaces_the_earlier_runs_in_the_scenario_list(tmp_path, monkeypatch):
    """Every assessment of one results file adds a reference and its scenarios; the list offers the newest of each name."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings
    from app.simulation.store import catalog_signature
    from tests.qds_fixture import ELEMENTS, METRICS

    path = create_dummy_database(tmp_path / "again.sqlite3")
    store = ScenarioStore(str(path))
    earlier = {r[0] for r in store.db.execute(
        "SELECT run_id FROM pf_scenario_runs r JOIN pf_scenarios s ON s.id = r.scenario_id WHERE s.name = 'Outage Line North'")}
    catalog = store.catalog()
    store.enqueue("run", {"name": "Outage Line North", "outage_ids": ["outage-line"], "catalog_signature": catalog_signature(catalog)})
    job = store.claim()
    run = {"elements": ELEMENTS, "metrics": METRICS, "samples": [], "limits": []}
    store.save_scenario(job, catalog, [
        {**run, "kind": "REF", "run_id": "reference-2", "name": "Reference", "shared": True},
        {**run, "kind": "OUTAGE", "run_id": "outage-2", "name": "Outage Line North · OUTAGE"},
    ])
    store.close()
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    with TestClient(app) as client:
        offered = client.get("/api/simulation/facilities").json()
    ids = {run["id"] for run in offered}
    assert len(earlier) == 2 and not earlier & ids  # the earlier calculation of this scenario is not offered again
    assert {"reference-2", "outage-2"} <= ids
    assert len(offered) == 7 * 2 + 2  # the seven scenarios that were not calculated again keep their runs


def test_custom_limits_on_prepared_cells_match_full_reduction(tmp_path):
    from app.simulation import across

    store = ScenarioStore(create_dummy_database(tmp_path / "thresholds.sqlite3"))
    try:
        scenarios = [row[0] for row in store.db.execute("SELECT id FROM pf_scenarios")]
        for scenario in scenarios:
            across.prepare_cells(store, scenario)
            for limits in [(120.0, 100.0, 120.0), (77.5, 83.0, 110.0)]:
                assert across._prepared_cells(store.db, scenario, limits) == across._scenario_cells(store, scenario, limits)
    finally:
        store.close()


def test_cached_evaluation_tracks_wal_commits_and_response_encoding(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import across, settings

    path = create_dummy_database(tmp_path / "changes.sqlite3")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    store = ScenarioStore(path)
    try:
        scenario = store.db.execute("SELECT id FROM pf_scenarios LIMIT 1").fetchone()[0]
        across.prepare_cells(store, scenario)
        url = f"/api/simulation/across-scenarios/{scenario}/cells"
        with TestClient(app) as client:
            compressed = client.get(url, headers={"Accept-Encoding": "gzip"})
            plain = client.get(url, headers={"Accept-Encoding": "identity"})
            assert compressed.headers["content-encoding"] == "gzip"
            assert "content-encoding" not in plain.headers
            assert plain.json() == compressed.json()
            validator = {"Accept-Encoding": "gzip", "If-None-Match": compressed.headers["etag"]}
            assert client.get(url, headers=validator).status_code == 304
            missing = "/api/simulation/across-scenarios/no-such-scenario/cells"
            assert client.get(missing, headers={"If-None-Match": "*"}).status_code == 404
            with store.db:
                store.db.execute("UPDATE pf_scenario_cells SET payload=json_set(payload,'$.period_hours',9876) "
                                 "WHERE scenario_id=?", (scenario,))
            assert client.get(url, headers=validator).json()["period_hours"] == 9876
    finally:
        store.close()


def _two_runs(ref_values, out_values):
    """A minimal results file: one loading series per run, hourly from t=0."""
    import sqlite3
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE analysis_series (id INTEGER, run_id TEXT, metric_id TEXT, element_id TEXT)")
    db.execute("CREATE TABLE analysis_values (series_id INTEGER, t REAL, value REAL)")
    for series_id, (run, series) in enumerate((("REF", ref_values), ("OUT", out_values)), 1):
        db.execute("INSERT INTO analysis_series VALUES (?,?,?,?)", (series_id, run, "loading", "L1"))
        db.executemany("INSERT INTO analysis_values VALUES (?,?,?)",
                       [(series_id, 3600.0 * hour, value) for hour, value in enumerate(series)])
    return db


def test_the_change_is_coincident_not_the_difference_of_two_maxima():
    from app.simulation.across import _coincident_fields, coincident_changes
    # REF 55, 105, 60, 75, 60 and the case 60, 95, 110, 85, 65: the maxima differ by +5 pp, at the same time the
    # case is up to 50 pp higher (third hour) and up to 10 pp lower (second hour).
    db = _two_runs([55, 105, 60, 75, 60], [60, 95, 110, 85, 65])
    changes = coincident_changes(db, "REF", "OUT", [(0.0, 4 * 3600.0)])
    high, high_t, low, low_t, pairs = changes["L1"]
    assert (high, high_t, low, low_t, pairs) == (50.0, 7200.0, -10.0, 3600.0, 5)
    fields = _coincident_fields(changes["L1"])
    assert fields["delta"] == 50.0 and fields["delta_up"] == 50.0 and fields["delta_time"].startswith("1970-01-01T02")


def test_a_time_step_without_a_value_on_one_side_is_not_compared():
    from app.simulation.across import coincident_changes
    db = _two_runs([55, None, 60], [60, 120, 65])
    assert coincident_changes(db, "REF", "OUT", [(0.0, 2 * 3600.0)])["L1"][::2] == (5.0, 5.0, 2)
    assert coincident_changes(db, "REF", "OUT", []) == {}, "no window, no time step to compare"


def test_the_cell_keeps_the_difference_of_the_maxima_apart(tmp_path):
    _, ids, lines = load(tmp_path)
    cell = lines["Line North–East"]["cells"][ids["Outage Line North"]]
    assert {"delta", "delta_up", "delta_time", "delta_pairs", "maxima_delta"} <= set(cell)
    assert cell["delta_pairs"] > 0 and cell["delta"] is not None


def test_the_overload_intensity_is_the_sum_beyond_the_limit_times_the_step():
    from app.simulation.across import loading_intensity
    # 110 % for 3 h and 120 % for 1 h, hourly: 3 x 10 + 1 x 20 = 50 PP·h; inside the window [1 h, 3 h]: 10 + 10 + 20.
    db = _two_runs([110, 110, 110, 120, 50], [110, 110, 110, 120, 50])
    whole, window = loading_intensity(db, "OUT", [(3600.0, 3 * 3600.0)], 100.0)["L1"]
    assert (whole, window) == (50.0, 40.0)


def test_the_voltage_change_is_coincident():
    import sqlite3
    from app.simulation.across import _voltage_change_fields, coincident_changes
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE analysis_series (id INTEGER, run_id TEXT, metric_id TEXT, element_id TEXT)")
    db.execute("CREATE TABLE analysis_values (series_id INTEGER, t REAL, value REAL)")
    # REF lowest 0.95 at 0 h, the case lowest 0.96 at 2 h: the minima differ by +0.01, at the same time the case is
    # 0.04 lower (2 h, REF 1.00) and 0.01 higher (0 h).
    for series_id, (run, series) in enumerate((("REF", [0.95, 0.99, 1.00]), ("OUT", [0.96, 0.99, 0.96])), 1):
        db.execute("INSERT INTO analysis_series VALUES (?,?,?,?)", (series_id, run, "voltage", "B1"))
        db.executemany("INSERT INTO analysis_values VALUES (?,?,?)",
                       [(series_id, 3600.0 * hour, value) for hour, value in enumerate(series)])
    fields = _voltage_change_fields(coincident_changes(db, "REF", "OUT", [(0.0, 2 * 3600.0)], "voltage")["B1"])
    assert round(fields["delta_down"], 6) == -0.04 and fields["delta_down_time"].startswith("1970-01-01T02")
    assert round(fields["delta_up"], 6) == 0.01 and fields["delta_pairs"] == 3


def test_cells_carry_intensities_and_voltage_changes(tmp_path):
    result, ids, lines = load(tmp_path)
    cell = lines["Line North–East"]["cells"][ids["Outage Line North"]]
    assert {"intensity", "window_intensity", "ref_window_intensity"} <= set(cell)
    bus = next(iter(result["buses"]), None)
    if bus:
        assert {"delta_up", "delta_down", "delta_pairs"} <= set(next(iter(bus["cells"].values())))


def test_a_time_range_cuts_the_windows_and_the_period():
    from app.simulation.across import clip_windows
    assert clip_windows([(0, 100), (200, 300)], (50, 250)) == [(50, 100), (200, 250)]
    assert clip_windows([(0, 100)], (150, 250)) == [(1, 0)], "a window outside the range holds no time step"
    assert clip_windows([(0, 100)], None) == [(0, 100)]


def test_cells_of_a_time_range_cover_only_that_range(tmp_path):
    from app.simulation.across import scenario_cells
    store = ScenarioStore(str(create_dummy_database(tmp_path / "demo.sqlite3")))
    ids = {row["name"]: row["id"] for row in store.db.execute("SELECT id, name FROM pf_scenarios")}
    scenario = ids["Outage Line North"]
    whole = scenario_cells(store, scenario)
    first = whole["lines"][0]
    windows = whole.get("windows") or []
    start = windows[0][0] if windows else None
    assert start is not None
    # A range before every outage window: no window time step, so no scenario value, and a shorter period.
    before = scenario_cells(store, scenario, span=(start - 7200, start - 3600))
    line = next(item for item in before["lines"] if item["id"] == first["id"])
    assert line["cell"]["value"] is None or line["cell"]["outaged"]
    assert before["period_hours"] < whole["period_hours"]
    assert before["span"] == [start - 7200, start - 3600]
    store.close()
