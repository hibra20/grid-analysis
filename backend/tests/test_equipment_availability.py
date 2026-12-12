"""Plot choices come from finite recorded OUTAGE samples on either storage engine."""

import pytest

from app.simulation import equipment_availability as equipment, values
from app.simulation.store import ScenarioStore


@pytest.fixture(params=["sqlite", "parquet"])
def store(request, tmp_path):
    result = ScenarioStore(str(tmp_path / "availability.sqlite3"))
    db = result.db
    for analysis, created in [("a", "2026-01-01"), ("b", "2026-02-01")]:
        db.execute(
            "INSERT INTO assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,configuration,mode,status) "
            "VALUES(?,?,'P','S','1',?,'{}','{}','test','complete')", (analysis, analysis, created))
    for scenario, analysis in [("a-s", "a"), ("a-empty", "a"), ("b-s", "b"), ("old", None)]:
        db.execute("INSERT INTO calculation_jobs(id,kind,payload,status,created_at) VALUES(?,'scenario','{}','completed','2026-01-01')",
                   (scenario,))
        db.execute("INSERT INTO scenarios VALUES(?,?,'P','S','[]','2026-01-01',?)", (scenario, scenario, analysis))
    for run in ("ref", "out", "empty", "foreign"):
        db.execute("INSERT INTO analysis_runs VALUES(?,?,'P','S','test','completed')", (run, run))
        for element in ("L", "other"):
            db.execute("INSERT INTO analysis_elements VALUES(?,?,?,'ElmLne','line','Grid.ElmNet/Line')", (run, element, element))
        for metric, unit in [("loading", "%"), ("voltage", "p.u."), ("active_power", "MW"),
                             ("reactive_power", "Mvar"), ("current", "A")]:
            db.execute("INSERT INTO analysis_metrics VALUES(?,?,?,?,NULL,NULL)", (run, metric, metric, unit))
    for scenario, run, role in [("a-s", "ref", "REF"), ("a-s", "out", "OUTAGE"),
                                ("a-empty", "empty", "OUTAGE"), ("b-s", "foreign", "OUTAGE"),
                                ("old", "foreign", "OUTAGE")]:
        db.execute("INSERT INTO scenario_runs VALUES(?,?,?)", (scenario, run, role))
    clocks = [-62135596801, 0, 900, 1800, 2700, 3600, 4500, 6300, 253402300800]
    records = {
        "ref": [("L", "loading", [1] * 9), ("L", "voltage", [1] * 9)],
        "out": [("L", "loading", [10, 0, 2, None, float("inf"), -float("inf"), float("nan"), 4, 10]),
                ("L", "active_power", [None, 0, 10, 20, None, None, None, None, None]),
                ("L", "reactive_power", [None, None, float("inf"), float("nan"), None, None, None, None, None]),
                ("L", "current", [1] * 9), ("other", "loading", [1] * 9)],
        "empty": [("L", "loading", [None] * 9)],
        "foreign": [("L", "loading", [None, None, None, 99, None, None, None, None, None])],
    }
    for run, series in records.items():
        writer = None
        if request.param == "parquet":
            pytest.importorskip("pyarrow")
            pytest.importorskip("duckdb")
            writer = values.ValueWriter(result.path, run)
        for element, metric, samples in series:
            sid = db.execute("INSERT INTO analysis_series(run_id,metric_id,element_id) VALUES(?,?,?) RETURNING id",
                             (run, metric, element)).fetchone()[0]
            if writer:
                writer.add(sid, clocks, samples)
            else:
                db.executemany("INSERT INTO analysis_values VALUES(?,?,?)", [(sid, t, v) for t, v in zip(clocks, samples)])
        if writer:
            db.execute("INSERT INTO run_values VALUES(?,?,?,?,?,?)", (run, *writer.close(db)))
    db.commit()
    equipment._AVAILABILITY_CACHE.clear()
    equipment._CLOCK_CACHE.clear()
    yield result
    result.close()


def test_only_finite_outage_metrics_and_scenarios_are_choices(store):
    assert equipment.availability(store, "a", "L") == {
        "analysis": "a", "element_id": "L", "scenarios": [{"id": "a-s", "name": "a-s", "metrics": [
            {"id": "loading", "unit": "%", "count": 3, "from": 0, "to": 6300},
            {"id": "active_power", "unit": "MW", "count": 3, "from": 0, "to": 1800},
        ]}],
    }
    assert equipment.availability(store, "a", "missing")["scenarios"] == []
    assert equipment.availability(store, "missing", "L")["scenarios"] == []


def test_exact_irregular_gaps_and_regular_compaction_preserve_zero(store):
    assert equipment.clocks(store, "a", "L", "a-s", "loading") == {
        "analysis": "a", "element_id": "L", "scenario_id": "a-s", "metric": "loading",
        "clock": [0, 900, 6300], "count": 3, "from": 0, "to": 6300,
    }
    assert equipment.clocks(store, "a", "L", "a-s", "active_power")["clock"] == {
        "start": 0, "step": 900, "count": 3,
    }


@pytest.mark.parametrize("analysis,element,scenario,metric", [
    ("a", "L", "b-s", "loading"), ("b", "L", "a-s", "loading"),
    ("a", "L", "missing", "loading"), ("a", "missing", "a-s", "loading"),
    ("a", "L", "a-s", "voltage"), ("a", "L", "a-s", "reactive_power"),
    ("a", "L", "a-s", "current"), ("a", "L", "a-empty", "loading"),
])
def test_wrong_scope_and_metrics_never_use_another_run(store, analysis, element, scenario, metric):
    with pytest.raises(ValueError):
        equipment.clocks(store, analysis, element, scenario, metric)


def test_default_and_unassigned_analysis_are_resolved_explicitly(store):
    assert equipment.availability(store, None, "L")["analysis"] == "b"
    result = equipment.clocks(store, "unassigned", "L", "old", "loading")
    assert result["clock"] == [1800] and result["count"] == 1


def test_reads_are_cached_without_writes_or_schema_upgrade(store, monkeypatch):
    def no_upgrade():
        raise AssertionError("availability attempted a schema upgrade")
    monkeypatch.setattr(store, "ensure_current_layout", no_upgrade)
    changes = store.db.total_changes
    first = equipment.availability(store, "a", "L")
    clock = equipment.clocks(store, "a", "L", "a-s", "loading")
    def no_samples(*args, **kwargs):
        raise AssertionError("cached result reread samples")
    monkeypatch.setattr(values, "query", no_samples)
    assert equipment.availability(store, "a", "L") is first
    assert equipment.clocks(store, "a", "L", "a-s", "loading") is clock
    assert store.db.total_changes == changes


def test_metadata_change_invalidates_availability_cache(store):
    first = equipment.availability(store, "a", "L")
    with store.db:
        store.db.execute("UPDATE analysis_metrics SET unit='new-unit' WHERE run_id='out' AND id='loading'")
    second = equipment.availability(store, "a", "L")
    assert second is not first
    assert second["scenarios"][0]["metrics"][0]["unit"] == "new-unit"


def test_exact_clock_limit_raises_instead_of_sampling(store, monkeypatch):
    monkeypatch.setattr(equipment, "MAX_CLOCK_POINTS", 2)
    with pytest.raises(equipment.ClockTooLargeError, match="exceeds 2") as error:
        equipment.clocks(store, "a", "L", "a-s", "loading")
    assert error.value.max_points == 2
    # Metadata still gives the real count, so a client can explain the limit.
    assert equipment.availability(store, "a", "L")["scenarios"][0]["metrics"][0]["count"] == 3


def test_replaced_parquet_invalidates_cache_and_deduplicates_recorded_stamps(store):
    if values.file_of(store.db, store.path, "out") is None:
        pytest.skip("external file replacement only applies to Parquet")
    first = equipment.clocks(store, "a", "L", "a-s", "loading")
    equipment.availability(store, "a", "L")
    sid = store.db.execute("SELECT id FROM analysis_series WHERE run_id='out' AND element_id='L' AND metric_id='loading'").fetchone()[0]
    writer = values.ValueWriter(store.path, "out")
    writer.add(sid, [900, 900, 4500], [None, 0, 9])
    writer.close()  # Replace the external file without touching the SQLite revision.
    second = equipment.clocks(store, "a", "L", "a-s", "loading")
    assert first["count"] == 3 and second["count"] == 2
    assert second["clock"] == {"start": 900, "step": 3600, "count": 2}
    assert equipment.availability(store, "a", "L")["scenarios"][0]["metrics"] == [
        {"id": "loading", "unit": "%", "count": 2, "from": 900, "to": 4500},
    ]


def test_committed_new_samples_invalidate_sqlite_clocks(tmp_path):
    result = ScenarioStore(str(tmp_path / "changing.sqlite3"))
    # Reuse the public store writer to produce a genuinely writable SQLite run.
    catalog = {"project": "P", "study_case": "S", "outages": []}
    with result.db:
        result.db.execute("INSERT INTO calculation_jobs(id,kind,payload,status,created_at) VALUES('s','scenario','{}','completed','2026-01-01')")
    result.save_scenario({"id": "s", "payload": {"name": "S", "outage_ids": []}}, catalog, [{
        "kind": "OUTAGE", "run_id": "out", "source": "test", "status": "completed",
        "elements": [("L", "Line", "ElmLne", "line", "Line")],
        "metrics": [("loading", "Loading", "%", None, None)], "samples": [("L", "loading", 0, 0)],
    }])
    try:
        first = equipment.clocks(result, "unassigned", "L", "s", "loading")
        sid = result.db.execute("SELECT id FROM analysis_series").fetchone()[0]
        with result.db:
            result.db.execute("INSERT INTO analysis_values VALUES(?,?,?)", (sid, 900, 5))
        second = equipment.clocks(result, "unassigned", "L", "s", "loading")
        assert first["count"] == 1 and second["count"] == 2
    finally:
        result.close()
