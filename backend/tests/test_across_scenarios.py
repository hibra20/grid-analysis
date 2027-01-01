"""Across-scenarios aggregation: windowed maxima, like-for-like deltas, LODF, switched-off lines."""

from pathlib import Path
import sys
from app.simulation.across import across_scenarios
from app.simulation.store import ScenarioStore

from tests.qds_fixture import create_dummy_database
from tests.stored_values import add_series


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
    assert store.db.execute("SELECT COUNT(*) FROM scenarios").fetchone()[0] == 8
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
        except Exception as exc:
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
                "UPDATE equipment SET path='\\Dummy.IntPrj\\D7 Grid.ElmNet\\' || name WHERE id=?", (element_id,)
            )
        store.db.execute(
            "UPDATE equipment SET path='\\Dummy.IntPrj\\D8 Grid.ElmNet\\' || name WHERE path NOT LIKE '%.ElmNet%'"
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
    ids = [row[0] for row in store.db.execute("SELECT id FROM scenarios")]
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
    row = store.db.execute("SELECT id, outages FROM scenarios").fetchone()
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
        "SELECT run_id FROM scenario_runs r JOIN scenarios s ON s.id = r.scenario_id WHERE s.name = 'Outage Line North'")}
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
        scenarios = [row[0] for row in store.db.execute("SELECT id FROM scenarios")]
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
        scenario = store.db.execute("SELECT id FROM scenarios LIMIT 1").fetchone()[0]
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
                store.db.execute("UPDATE scenario_cells SET payload=json_set(payload,'$.period_hours',9876) "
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
    db.execute("CREATE TABLE run_times (run_id TEXT, t REAL)")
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
    db.execute("CREATE TABLE run_times (run_id TEXT, t REAL)")
    db.execute("CREATE TABLE analysis_metrics (run_id TEXT, id TEXT, unit TEXT)")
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
    ids = {row["name"]: row["id"] for row in store.db.execute("SELECT id, name FROM scenarios")}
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


HOUR = 3600


def _compared_scenario(tmp_path, loading, voltage, outages=None):
    """The cells of one scenario from hourly values: `loading` and `voltage` = {element: (REF values, OUTAGE values)}."""
    import json
    from app.simulation import across, prepared
    store = ScenarioStore(str(tmp_path / "compared.sqlite3"))
    db = store.db
    db.execute("PRAGMA foreign_keys=OFF")  # a scenario without the job that calculated it
    outages = outages or [{"id": "o", "name": "o", "equipment_name": "X", "start": 0, "end": 5 * HOUR}]
    stamps = [HOUR * k for k in range(len(next(iter({**loading, **voltage}.values()))[0]))]
    for side, run in enumerate(("REF", "OUTAGE")):
        db.execute("INSERT INTO analysis_runs VALUES(?,?,?,?,?,?)", (run, run, "p", "s", "test", "completed"))
        clock = prepared.RunTimes(len(stamps))
        for metric, category, given, metric_unit, lower, upper in (
                ("loading", "line", loading, "%", None, 100), ("voltage", "bus", voltage, "p.u.", 0.9, 1.1)):
            db.execute("INSERT INTO analysis_metrics VALUES(?,?,?,?,?,?)", (run, metric, metric, metric_unit, lower, upper))
            for name, sides in given.items():
                db.execute("INSERT INTO analysis_elements VALUES(?,?,?,?,?,?)", (run, name, name, "", category, ""))
                db.execute("INSERT INTO element_limits VALUES(?,?,?,?,?)", (run, name, metric, lower, upper))
                series = add_series(db, run, metric, name)
                db.executemany("INSERT INTO analysis_values VALUES(?,?,?)", zip([series] * len(stamps), stamps, sides[side]))
                clock.add(metric, category, sides[side], lower, upper)
        clock.store(db, run, stamps)
    db.execute("INSERT INTO scenarios(id,name,project,study_case,outages,created_at) VALUES('s','s','p','s',?,'2026-01-01')",
               (json.dumps([o["id"] for o in outages]),))
    db.execute("INSERT INTO scenario_provenance(scenario_id,payload) VALUES('s',?)", (json.dumps({"outages": outages}),))
    db.executemany("INSERT INTO scenario_runs(scenario_id,run_id,kind) VALUES('s',?,?)", [("REF", "REF"), ("OUTAGE", "OUTAGE")])
    db.commit()
    return store, across


def _cells(cells, kind):
    return {item["id"]: item["cell"] for item in cells[kind]}


def test_a_violation_is_compared_with_ref_at_every_time_step(tmp_path):
    store, across = _compared_scenario(tmp_path, {
        # REF is above the limit at another hour of the window: new at hour 1 all the same.
        "moved": ([105, 90, 90, 90], [90, 101, 90, 90]),
        "new": ([90, 90, 90, 90], [90, 104, 107, 90]),
        "worse": ([105, 90, 90, 90], [105.3, 90, 90, 90]),
        "same": ([105, 90, 90, 90], [105, 90, 90, 90]),
        "open": ([90, None, 90, 90], [90, 120, 90, 90]),
        "fine": ([90, 90, 90, 90], [100, 95, 90, 90]),
    }, {})
    try:
        cells = across.scenario_cells(store, "s")
        found = {name: cell["exceedance"] for name, cell in _cells(cells, "lines").items()}
        assert found["fine"] is None
        assert found["new"] == {"new": 7, "worse": None, "unreferenced": 0, "ref_beyond": False}
        assert found["moved"] == {"new": 1, "worse": None, "unreferenced": 0, "ref_beyond": True}
        assert round(found["worse"].pop("worse"), 9) == 0.3 and found["worse"] == {"new": None, "unreferenced": 0, "ref_beyond": True}
        assert found["same"]["worse"] == 0
        assert found["open"] == {"new": None, "worse": None, "unreferenced": 1, "ref_beyond": False}
        # Another first limit: the prepared cells are compared again, exactly as if they were reduced for it.
        with store.db:
            across.prepare_cells(store, "s")
        for limits in ((95.0, 110.0, 120.0), across.DEFAULT_LIMITS):
            assert across._prepared_cells(store.db, "s", limits) == across._scenario_cells(store, "s", limits)
    finally:
        store.close()


def test_equipment_is_assessed_while_only_another_outage_of_the_scenario_is_active(tmp_path):
    """A is off at hours 0 to 2, B at 5 to 7. A counts at B's hours and B at A's, and neither outside both windows."""
    outages = [{"id": "a", "name": "a", "equipment_name": "A", "start": 0, "end": 2 * HOUR},
               {"id": "b", "name": "b", "equipment_name": "B, C", "equipment_paths": ["B", "C"], "start": 5 * HOUR, "end": 7 * HOUR}]
    store, across = _compared_scenario(tmp_path, {
        "A": ([95, 95, 95, 95, 95, 80, 82, 84, 50], [None, 0, 0, 130, 50, 108, 85, 90, 50]),
        "B": ([50, 50, 50, 50, 50, 99, 99, 99, 50], [60, 70, 55, 50, 50, None, None, None, 50]),
        "C": ([50] * 9, [None] * 9),                    # never in service: off for the whole scenario
        "other": ([50] * 9, [60] * 9),
    }, {"bus": ([1.0] * 9, [1.0] * 9)}, outages)
    try:
        cells = across.scenario_cells(store, "s")
        found = _cells(cells, "lines")
        a, b = found["A"], found["B"]
        assert (a["outaged"], a["outaged_partly"], a["value"], a["window_base"]) == (False, True, 108, 84)
        assert (a["delta"], a["delta_pairs"], a["window_intensity"], a["ref_window_intensity"]) == (28, 3, 8, 0)
        assert a["exceedance"] == {"new": 8, "worse": None, "unreferenced": 0, "ref_beyond": False}
        assert a["hours_over"][0] == 2, "over the whole period, with the time step of the run"
        assert (b["outaged_partly"], b["value"], b["window_base"], b["delta"]) == (True, 70, 50, 20)
        assert "C" not in found or found["C"]["outaged"]
        assert not found["other"]["outaged"] and not found["other"]["outaged_partly"]
        [index] = across.scenario_index(store, across.UNASSIGNED)["scenarios"]
        assert index["outaged_element_ids"] == []
        with store.db:
            across.prepare_cells(store, "s")
        for limits in ((60.0, 110.0, 120.0), (77.5, 83.0, 110.0), across.DEFAULT_LIMITS):
            assert across._prepared_cells(store.db, "s", limits) == across._scenario_cells(store, "s", limits)
        early = _cells(across.scenario_cells(store, "s", span=(0, 3 * HOUR)), "lines")
        assert early["A"]["outaged"] and early["A"]["value"] is None and early["B"]["value"] == 70
    finally:
        store.close()


def test_which_equipment_is_off_follows_the_windows_of_its_own_outages():
    from app.simulation.across import back_in_service, is_off, off_windows
    outages = [{"equipment_name": "L1", "equipment_paths": ["N\\G1\\L1", "N\\G1\\T1"], "start": 0, "end": 100},
               {"equipment_name": "L2", "start": 50, "end": 200},
               {"equipment_name": "L3", "start": None, "end": None}]
    off = off_windows(outages)
    assert is_off(off, "T1", "N\\G1\\T1", 100) and not is_off(off, "T1", "N\\G1\\T1", 101), "every component of an outage"
    assert not is_off(off, "L1", "N\\G2\\L1", 10), "the same name in another grid is other equipment"
    assert is_off(off, "L2", "anywhere", 60) and is_off(off, "L3", None, 9999)
    assert back_in_service(outages) == {"N\\G1\\L1": [(100, 200)], "N\\G1\\T1": [(100, 200)], "L2": [(0, 49)]}
    assert back_in_service(outages[:1]) == {}, "one outage: its equipment is never assessed"


def test_each_side_of_the_voltage_band_is_compared_on_its_own(tmp_path):
    store, across = _compared_scenario(tmp_path, {}, {
        "low": ([1.0, 1.0, 1.0], [1.0, 0.88, 1.0]),
        "deeper": ([0.89, 1.0, 1.0], [0.87, 1.0, 1.0]),
        # Overvoltage beside an undervoltage in REF at the same time: the case causes it.
        "opposite": ([0.88, 1.0, 1.0], [1.12, 1.0, 1.0]),
        "fine": ([1.0, 1.0, 1.0], [0.93, 1.0, 1.0]),
    })
    try:
        found = {name: cell["exceedance"] for name, cell in _cells(across.scenario_cells(store, "s"), "buses").items()}
        assert found["fine"] is None
        assert round(found["low"]["below"]["new"], 9) == 0.02 and found["low"]["above"] is None
        assert found["low"]["below"]["ref_beyond"] is False
        assert round(found["deeper"]["below"]["worse"], 9) == 0.02 and found["deeper"]["below"]["new"] is None
        assert round(found["opposite"]["above"]["new"], 9) == 0.02 and found["opposite"]["above"]["ref_beyond"] is False
        # A narrower band set in the dashboard decides anew.
        with store.db:
            across.prepare_cells(store, "s")
        narrow = (0.95, 1.05)
        prepared = across._prepared_cells(store.db, "s", across.DEFAULT_LIMITS, band=narrow)
        assert prepared == across._scenario_cells(store, "s", across.DEFAULT_LIMITS, band=narrow)
        assert round(_cells(prepared, "buses")["fine"]["exceedance"]["below"]["new"], 9) == 0.02
    finally:
        store.close()


def test_a_busbar_without_voltage_is_no_undervoltage(tmp_path):
    ok = [1.0] * 6
    store, across = _compared_scenario(tmp_path, {}, {
        "number": (ok, [1.0, 0.0, 0.02, 1.0, 1.0, 1.0]),     # PowerFactory wrote a number (earlier imports)
        "nothing": (ok, [1.0, None, None, None, 1.0, 1.0]),  # the import stored no value
        "always": (ok, [None] * 6),
        "both": ([1.0, None, 0.0, 1.0, 1.0, 1.0], [1.0, None, 0.0, 1.0, 1.0, 1.0]),
        "X": (ok, [None] * 6),                               # switched off by the scenario itself
        "low": (ok, [0.88] * 6),
    })
    try:
        buses = _cells(across.scenario_cells(store, "s"), "buses")
        assert {name: cell["deenergised_hours"] for name, cell in buses.items()} == {
            "number": 2.0, "nothing": 3.0, "always": 6.0, "both": 0.0, "X": 0.0, "low": 0.0}
        assert buses["always"]["out"] is None and buses["number"]["out"] == [1.0, 1.0]
        assert buses["number"]["exceedance"] is None and buses["number"]["hours_outside"] == 0
        assert buses["low"]["hours_outside"] == 6.0
    finally:
        store.close()


def test_every_view_of_a_time_marks_only_the_equipment_of_the_outage_active_then(tmp_path):
    from app.simulation import timepoint
    outages = [{"id": "a", "name": "a", "equipment_name": "A", "start": 0, "end": 2 * HOUR},
               {"id": "b", "name": "b", "equipment_name": "B", "start": 5 * HOUR, "end": 7 * HOUR}]
    store, _across = _compared_scenario(tmp_path, {
        "A": ([50] * 9, [None] * 3 + [50] * 2 + [108] * 3 + [50]), "B": ([50] * 9, [120] * 3 + [50] * 2 + [None] * 3 + [50]),
    }, {}, outages)
    try:
        for hour, off, overloaded in ((1, ["A"], ["B"]), (6, ["B"], ["A"]), (4, [], [])):
            rows = timepoint.snapshot(store, "s", hour * HOUR)["rows"]
            assert [row["name"] for row in rows if row["outaged"]] == off
            assert [row["name"] for row in rows if not row["outaged"] and row["value"] > 100] == overloaded
    finally:
        store.close()
