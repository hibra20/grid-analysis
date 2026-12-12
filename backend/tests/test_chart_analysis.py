"""Regression examples for weighted plots, gap semantics and explicit Redispatch comparisons."""

import json
import math
import pytest
from app.simulation.store import ScenarioStore
from app.simulation.chart_data import ChartQuery, Source
from app.simulation.chart_analysis import calculate, CACHE
from app.simulation.chart_comparison import weighted_tau
from app.simulation.data import component_id
from app.simulation import redispatch


@pytest.fixture
def chart_store(tmp_path):
    store = ScenarioStore(str(tmp_path / "charts.sqlite3"))
    db = store.db
    db.execute(
        "INSERT INTO assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,configuration,mode,status) "
        "VALUES('a','native','P','S','1','2026-01-01','{}','{}','test','complete')"
    )
    db.execute(
        "INSERT INTO calculation_jobs(id,kind,payload,status,created_at) VALUES('a-C1','scenario','{}','completed','2026-01-01')"
    )
    db.execute(
        "INSERT INTO scenarios VALUES('a-C1','Case 1','P','S','[]','2026-01-01','a')"
    )
    for element, name, cls, grid, kv in [
        ("L", "Line", "ElmLne", "A", 110),
        ("B", "Bus", "ElmTerm", "A", 110),
        ("G", "Generator", "ElmSym", "A", 110),
    ]:
        db.execute(
            "INSERT INTO elements VALUES(?,?,?,?,?,?,?,NULL)",
            ("a", element, name, cls, f"{grid}.ElmNet/{name}", grid, kv),
        )
    for role, run, loading in [
        ("REF", "r", [50, 50, None, None, 50, 50]),
        ("OUTAGE", "o", [110, 120, None, None, 80, 130]),
    ]:
        db.execute(
            "INSERT INTO analysis_runs VALUES(?,?,?,?,?,?)",
            (run, run, "P", "S", "test", "completed"),
        )
        db.execute("INSERT INTO scenario_runs VALUES(?,?,?)", ("a-C1", run, role))
        db.execute(
            "INSERT INTO assessment_results VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                run + "-native",
                "a",
                role,
                "QDS",
                run,
                "",
                "completed",
                "",
                json.dumps({"step_seconds": 3600}),
                run,
            ),
        )
        for element, name in [("L", "Line"), ("B", "Bus"), ("G", "Generator")]:
            db.execute(
                "INSERT INTO analysis_elements VALUES(?,?,?,?,?,?)",
                (run, element, name, "ElmLne", "line", "A.ElmNet/" + name),
            )
        for metric, unit, lower, upper in [
            ("loading", "%", None, 100),
            ("voltage", "p.u.", 0.9, 1.1),
            ("active_power", "MW", None, None),
        ]:
            db.execute(
                "INSERT INTO analysis_metrics VALUES(?,?,?,?,?,?)",
                (run, metric, metric, unit, lower, upper),
            )
        for element, metric, vals in [
            ("L", "loading", loading),
            ("B", "voltage", [1, 1.12, 1.01, None, 0.85, 1]),
            ("G", "active_power", [10, 20, 30, None, 40, 50]),
        ]:
            sid = db.execute(
                "INSERT INTO analysis_series(run_id,metric_id,element_id) VALUES(?,?,?) RETURNING id",
                (run, metric, element),
            ).fetchone()[0]
            for i, v in enumerate(vals):
                if i != 3:  # A completely absent cell, distinct from an explicit null.
                    db.execute(
                        "INSERT INTO analysis_values VALUES(?,?,?)", (sid, i * 3600, v)
                    )
        for i in range(6):
            db.execute(
                "INSERT INTO run_times VALUES(?,?,?,?,?,?,?)",
                (run, i * 3600, None, 0, None, None, 0),
            )
    db.commit()
    CACHE.clear()
    yield store
    store.close()


def query(store, kind, **kwargs):
    return calculate(store, ChartQuery(kind=kind, scenarios=["a-C1"], **kwargs))


def test_full_weighted_quantiles_and_exact_violation_hours(chart_store):
    result = query(chart_store, "distribution")
    row = result["panels"][0]["rows"][0]
    assert [row[k] for k in ("minimum", "q1", "median", "q3", "maximum")] == [
        80,
        80,
        110,
        120,
        130,
    ]
    assert row["hours"] == 4
    assert row["violation_hours"] == 3
    assert result["coverage"][0]["expected_element_hours"] == 6
    assert result["coverage"][0]["missing_element_hours"] == 2
    assert len(row["density"]) == 129


@pytest.mark.parametrize('metric',['loading','voltage','active_power'])
@pytest.mark.parametrize('bounds',[(None,None),(1800,5399),(999999,999999)])
def test_compact_coverage_equals_complete_outer_join(chart_store,metric,bounds):
    from app.simulation.chart_data import analytical_data, rows
    from app.simulation.chart_statistics import coverage
    q = ChartQuery(kind='calendar',metric=metric,start=bounds[0],end=bounds[1])
    with analytical_data(chart_store,q) as (con, _):
        expected = rows(con, '''SELECT unit,metric,COUNT(*) AS observations,SUM(hours) AS expected_element_hours,
            SUM(CASE WHEN value IS NOT NULL THEN hours ELSE 0 END) AS valid_element_hours,
            SUM(CASE WHEN value IS NULL THEN hours ELSE 0 END) AS missing_element_hours,
            COUNT(DISTINCT element) AS elements,COUNT(DISTINCT scenario) AS scenarios
            FROM observations WHERE selected GROUP BY unit,metric''')
        assert coverage(con) == expected


def test_geometry_keeps_each_missing_and_limit_crossing_boundary():
    from app.simulation.chart_statistics import reduce_geometry
    points = [dict(x=i,y=y,group='line',upper_limit=100,lower_limit=None)
              for i,y in enumerate([80,110,80,None,80,120,80,None,80,130,80])]
    reduced = reduce_geometry(points,limit=1)
    assert reduced == points


def test_clock_segments_preserve_clipped_weights_and_disjoint_study_gaps():
    from app.simulation.chart_data import clock_segments
    clocks=[('r',0,3600),('r',3600,7200),('r',10800,14400),('r',14400,18000)]
    segments=clock_segments(clocks,{'r':3600},1800,16200)
    expanded=[(s['run'],t,t+s['a_offset'],t+s['b_offset']) for s in segments
              for t in range(s['first_t'],s['last_t']+1,s['step'])]
    assert expanded==[('r',0,1800,3600),('r',3600,3600,7200),('r',10800,10800,14400),('r',14400,14400,16200)]


def test_histogram_duration_and_pareto_preserve_full_mass(chart_store):
    histogram = query(chart_store, "histogram")["panels"][0]
    assert sum(r["y"] for r in histogram["rows"]) == 4
    duration = query(chart_store, "duration", mode="cumulative")["panels"][0]["rows"]
    assert next(r["y"] for r in duration if r["x"] == 110) == 2
    pareto = query(chart_store, "pareto")["panels"][0]
    assert pareto["total"] == 60
    assert pareto["rows"][-1]["cumulative"] == 100


def test_null_and_missing_cells_break_episodes_and_ramps(chart_store):
    episodes = query(chart_store, "episodes")["panels"][0]
    assert episodes["total_events"] == 2
    assert sorted((r["hours"], r["intensity"]) for r in episodes["rows"]) == [
        (1, 30),
        (2, 30),
    ]
    ramps = query(chart_store, "ramp")["panels"][0]
    assert sum(r["count"] for r in ramps["rows"]) == 2  # 110→120 and 80→130 only.
    assert sum(r["y"] for r in ramps["rows"]) == 2


def test_clipped_intervals_and_local_global_scope_intersect(chart_store):
    result = query(chart_store, "histogram", start=1800, end=5399)
    assert sum(r["y"] for r in result["panels"][0]["rows"]) == 1
    empty = query(chart_store, "histogram", grid="A", global_grid="B")
    assert empty["panels"] == []
    excluded = query(chart_store, "histogram", excluded_scenarios=["a-C1"])
    assert excluded["panels"] == []


def test_only_identical_times_are_paired_and_extreme_differences_are_distinct(
    chart_store,
):
    result = query(chart_store, "loading", mode="delta", elements=["L"])["panels"][0][
        "rows"
    ][0]
    assert result["y"] == 80  # 130(t) − 50(t), not independently sorted curves.
    assert result["pair_hours"] == 4
    quadrant = query(chart_store, "quadrant")["panels"][0]
    assert quadrant["full_pairs"] == 4
    assert {r["classification"] for r in quadrant["rows"]} == {"new", "within"}


def test_source_queries_and_constant_correlation(chart_store):
    source = Source(component_id=component_id("o", "L"), metric="L")
    result = calculate(chart_store, ChartQuery(kind="timeSeries", sources=[source]))
    assert len(result["panels"][0]["rows"]) == 6
    assert sum(r["y"] is None for r in result["panels"][0]["rows"]) == 2
    power = Source(component_id=component_id("o", "G"), metric="P")
    corr = calculate(
        chart_store, ChartQuery(kind="correlation", sources=[source, power])
    )["panels"][0]
    assert corr["pairs"] == 4
    assert corr["correlation"] is not None
    with pytest.raises(ValueError, match="Summing"):
        calculate(
            chart_store,
            ChartQuery(kind="timeSeries", sources=[source], aggregation="SUM"),
        )


def test_weighted_tau_handles_ties_and_direction():
    assert math.isclose(weighted_tau([(1, 1, 1), (2, 2, 2), (3, 3, 3)]), 1)
    assert math.isclose(weighted_tau([(1, 3, 1), (2, 2, 2), (3, 1, 3)]), -1)
    assert weighted_tau([(1, 1, 1), (1, 2, 2)]) is None
    assert math.isclose(weighted_tau([(1, 1, 1), (1, 1, 2), (2, 2, 3)]), 1)


def test_cost_waterfall_reconciles_and_missing_ref_is_not_zero(chart_store):
    csv = "scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh\n"
    csv += "REF,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,10.1,0.1\n"
    csv += "a-C1,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,20.2,0.1\n"
    csv += "a-C1,G,1970-01-01T01:00:00Z,1970-01-01T02:00:00Z,100,100\n"
    redispatch.import_csv(chart_store, "a", "test", "delivered", csv)
    result = query(chart_store, "waterfall")["panels"][0]
    assert result["complete"] is False
    assert result["rows"][0]["y"] == 1.01
    assert result["rows"][-1]["y"] == 2.02
    assert math.isclose(sum(r["y"] for r in result["rows"][1:-1]), 1.01)
    assert result["coverage"][0]["missing_pairs"] == 1


def test_frontier_never_treats_unknown_cost_as_free_or_violations_as_admissible(
    chart_store,
):
    row = query(chart_store, "frontier")["panels"][0]["rows"][0]
    assert row["cost"] is None
    assert row["frontier"] is False
    assert row["admissible"] is False


def test_kde_weight_normalization_and_time_groups(chart_store):
    store = chart_store
    # The last observed interval covers half an hour after clipping.
    result = query(store, "distribution", start=0, end=19799, group_by="scenario")[
        "panels"
    ][0]["rows"][0]
    assert result["hours"] == 3.5
    assert result["violation_hours"] == 2.5
    assert result["minimum"] == 80 and result["maximum"] == 130
    assert result["q1"] == 80 and result["median"] == 110
    calendar = query(store, "calendar", metric="voltage", mode="intensity")["panels"][0]
    assert calendar["unit"] == "p.u.·h"
    assert math.isclose(calendar["rows"][0]["y"], 0.07)
    assert query(store, "pareto", mode="events")["panels"][0]["total"] == 2


def test_global_filters_and_equipment_selection_never_widen_the_scope(chart_store):
    assert query(chart_store, "episodes", equipment="transformer")["panels"] == []
    assert query(chart_store, "calendar", excluded_grids=["A"])["panels"] == []
    assert query(chart_store, "calendar", excluded_kvs=[110])["panels"] == []
    assert query(chart_store, "calendar", elements=["not-stored"])["panels"] == []
    with pytest.raises(ValueError, match="lower boundary"):
        query(chart_store, "fan", voltage_lower=1.1, voltage_upper=0.9)
    with pytest.raises(ValueError, match="criterion"):
        query(chart_store, "frontier", criteria=["cost", "unknown"])


def test_hexagons_preserve_pair_duration_and_null_gaps(chart_store):
    sources = [
        Source(component_id=component_id("o", "L"), metric="L"),
        Source(component_id=component_id("o", "G"), metric="P"),
    ]
    raw = calculate(
        chart_store, ChartQuery(kind="correlation", sources=sources, method="spearman")
    )["panels"][0]
    binned = calculate(
        chart_store,
        ChartQuery(
            kind="correlation", mode="hexbin", sources=sources, method="spearman"
        ),
    )["panels"][0]
    assert sum(r["hours"] for r in binned["rows"]) == 4
    assert binned["correlation"] == raw["correlation"]
    assert binned["pairs"] == raw["pairs"] == 4
    quadrant = query(chart_store, "quadrant", mode="hexbin")["panels"][0]
    assert quadrant["density"] is True
    assert sum(r["hours"] for r in quadrant["rows"]) == 4
    assert quadrant["classification_hours"] == {"new": 3, "within": 1}


def test_shared_reference_is_not_counted_once_per_scenario(chart_store):
    db = chart_store.db
    db.execute(
        "INSERT INTO calculation_jobs(id,kind,payload,status,created_at) VALUES('a-C2','scenario','{}','completed','2026-01-01')"
    )
    db.execute(
        "INSERT INTO scenarios VALUES('a-C2','Case 2','P','S','[]','2026-01-01','a')"
    )
    db.execute("INSERT INTO scenario_runs VALUES('a-C2','r','REF')")
    db.commit()
    result = calculate(
        chart_store,
        ChartQuery(
            kind="histogram",
            sources=[Source(component_id=component_id("r", "L"), metric="L")],
        ),
    )
    assert sum(r["y"] for r in result["panels"][0]["rows"]) == 4


def test_missing_study_interval_does_not_become_a_long_episode(chart_store):
    db = chart_store.db
    db.execute("DELETE FROM run_times WHERE t IN(7200,10800)")
    db.commit()
    result = query(chart_store, "episodes")["panels"][0]
    assert result["total_events"] == 2
    assert result["total_hours"] == 3
    series = calculate(
        chart_store,
        ChartQuery(
            kind="timeSeries",
            sources=[Source(component_id=component_id("o", "L"), metric="L")],
        ),
    )
    assert any(r["y"] is None and r["x"] == 7200 for r in series["panels"][0]["rows"])


def test_frontier_selected_known_criteria_remain_independent_of_cost(chart_store):
    row = query(chart_store, "frontier", criteria=["loading", "critical"])["panels"][0][
        "rows"
    ][0]
    # Existing missing loading intervals prohibit a comparable frontier.
    assert row["comparable"] is False
    assert row["cost"] is None and row["admissible"] is False
    db = chart_store.db
    sid = db.execute(
        "SELECT id FROM analysis_series WHERE run_id='o' AND metric_id='loading'"
    ).fetchone()[0]
    db.execute(
        "UPDATE analysis_values SET value=80 WHERE series_id=? AND value IS NULL",
        (sid,),
    )
    db.execute("INSERT INTO analysis_values VALUES(?,?,?)", (sid, 10800, 80))
    # Voltage remains partly missing: it is not among the selected dominance criteria,
    # but its missingness still matters to absolute technical admissibility.
    db.commit()
    row = query(chart_store, "frontier", criteria=["loading", "critical"])["panels"][0][
        "rows"
    ][0]
    assert row["loading"] == 60 and row["critical"] == 4


def test_cost_filter_clips_integrated_delivery_and_keeps_exact_accounting(chart_store):
    csv = "scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh\n"
    csv += "REF,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,10,0.1\n"
    csv += "a-C1,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,20,0.1\n"
    redispatch.import_csv(chart_store, "a", "clipped", "delivered", csv)
    result = query(chart_store, "waterfall", start=1800, end=3599)["panels"][0]
    assert result["complete"] is True
    assert result["rows"][0]["y"] == 0.5 and result["rows"][-1]["y"] == 1
    assert result["rows"][1]["exact"] == "0.50"
    duration = query(chart_store, "costDuration", start=1800, end=3599)["panels"][0]
    assert duration["rows"][0]["x"] == 0.5 and duration["rows"][0]["y"] == 2


def test_native_contingencies_use_voltage_limits_and_exact_time_pairs(chart_store):
    db = chart_store.db
    for kind, identifier, values in [
        ("n-1", "n0", [1, 1.02]),
        ("(n-1)'", "n1", [1.15, None]),
    ]:
        db.execute(
            "INSERT INTO assessment_results VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                identifier,
                "a",
                "C1",
                kind,
                identifier,
                "",
                "completed",
                "",
                json.dumps({"step_seconds": 3600}),
                None,
            ),
        )
        db.execute(
            "INSERT INTO result_columns VALUES(?,0,'B','Bus','A/Bus','ElmTerm','u','voltage','p.u.')",
            (identifier,),
        )
        db.execute(
            "INSERT INTO contingencies VALUES(?,'c','Outage C','c','[]')",
            (identifier,),
        )
        for i, value in enumerate(values):
            db.execute("INSERT INTO result_times VALUES(?,?)", (identifier, i * 3600))
            db.execute(
                "INSERT INTO result_values VALUES(?,?,?,?,?,?,?)",
                (
                    identifier,
                    i * 3600,
                    "c",
                    0,
                    value,
                    0,
                    "value" if value is not None else "invalid",
                ),
            )
    db.commit()
    maximum = query(chart_store, "contingency", metric="voltage", mode="maximum")[
        "panels"
    ][0]
    assert maximum["unit"] == "p.u." and maximum["rows"][0]["value"] == 1.15
    assert maximum["rows"][0]["valid_observations"] == 1
    assert (
        query(chart_store, "contingency", metric="voltage", mode="duration")["panels"][
            0
        ]["rows"][0]["value"]
        is None
    )
    assert (
        query(chart_store, "contingency", metric="voltage", mode="verdict")["panels"][
            0
        ]["rows"][0]["value"]
        == 1
    )
    assert math.isclose(
        query(chart_store, "contingency", metric="voltage", mode="delta")["panels"][0][
            "rows"
        ][0]["value"],
        0.15,
    )


def test_custom_chart_routes_filter_catalog_before_pagination(chart_store, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", chart_store.path)
    with TestClient(app) as client:
        response = client.get(
            "/api/simulation/custom-charts/catalog",
            params={"analysis": "a", "equipment": "bus", "limit": 1},
        )
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 1
        assert response.json()["items"][0]["id"] == "B"
        excluded = client.get(
            "/api/simulation/custom-charts/catalog",
            params={"analysis": "a", "excluded_grids": '["A"]'},
        )
        assert excluded.json()["total"] == 0
        invalid = client.post(
            "/api/simulation/custom-charts", json={"kind": "histogram", "bins": 100000}
        )
        assert invalid.status_code == 422
        assert (
            client.post(
                "/api/simulation/custom-charts", json={"kind": "unsupported"}
            ).status_code
            == 422
        )
        good = client.post(
            "/api/simulation/custom-charts", json={"kind": "histogram", "analysis": "a"}
        )
        assert good.status_code == 200, good.text
        assert good.json()["source"] == "complete_results"


def test_yearly_parquet_statistics_precede_geometry_reduction(chart_store):
    from app.simulation.values import ValueWriter

    db = chart_store.db
    stamps = [i * 3600 for i in range(8760)]
    for run in ("r", "o"):
        db.execute("DELETE FROM run_times WHERE run_id=?", (run,))
        db.executemany(
            "INSERT INTO run_times VALUES(?,?,NULL,0,NULL,NULL,0)",
            [(run, t) for t in stamps],
        )
        writer = ValueWriter(chart_store.path, run)
        for r in db.execute(
            "SELECT id,metric_id FROM analysis_series WHERE run_id=?", (run,)
        ):
            vals = [
                float(40 + i % 60) if r["metric_id"] == "loading" else 1.0
                for i in range(8760)
            ]
            if run == "o" and r["metric_id"] == "loading":
                vals[8001] = 140
                vals[4000] = None
            writer.add(r["id"], stamps, vals)
        db.execute(
            "INSERT INTO run_values VALUES(?,?,?,?,?,?)", (run, *writer.close())
        )
    db.commit()
    sources = [Source(component_id=component_id("o", "L"), metric="L")]
    course = calculate(chart_store, ChartQuery(kind="timeSeries", sources=sources))[
        "panels"
    ][0]
    assert course["full_points"] == 8760
    assert len(course["rows"]) < 4000
    assert max(r["y"] or 0 for r in course["rows"]) == 140
    assert any(r["y"] is None for r in course["rows"])
    distribution = calculate(
        chart_store, ChartQuery(kind="distribution", sources=sources)
    )["panels"][0]["rows"][0]
    assert distribution["hours"] == 8759
    assert distribution["maximum"] == 140 and distribution["violation_hours"] == 1
    assert math.isclose(
        sum(
            (b[0] - a[0]) * (a[1] + b[1]) / 2
            for a, b in zip(distribution["density"], distribution["density"][1:])
        ),
        1,
        rel_tol=0.001,
    )


def test_time_aggregation_splits_intervals_and_rolling_clips_boundary_weights(
    chart_store,
):
    sources = [Source(component_id=component_id("o", "L"), metric="L")]
    result = calculate(
        chart_store,
        ChartQuery(
            kind="timeSeries", sources=sources, aggregation="AVG", resolution=5400
        ),
    )["panels"][0]["rows"]
    assert math.isclose(
        next(r["y"] for r in result if r["x"] == 0), (110 + 120 * 0.5) / 1.5
    )
    assert next(r["y"] for r in result if r["x"] == 5400) == 120
    result = calculate(
        chart_store, ChartQuery(kind="timeSeries", sources=sources, rolling=5400)
    )["panels"][0]["rows"]
    smoothed = [r for r in result if r["label"].endswith("rolling")]
    assert next(r["y"] for r in smoothed if r["x"] == 0) == 110
    assert math.isclose(
        next(r["y"] for r in smoothed if r["x"] == 3600), (110 * 0.5 + 120) / 1.5
    )
    assert next(r["y"] for r in smoothed if r["x"] == 7200) is None
    assert math.isclose(
        next(r["y"] for r in smoothed if r["x"] == 18000), (80 * 0.5 + 130) / 1.5
    )


def test_cost_pareto_separates_hourly_increases_and_savings_before_grouping(
    chart_store,
):
    csv = "scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh\n"
    for i, ref, plan in [(0, 10, 20), (1, 20, 10)]:
        for case, value in [("REF", ref), ("a-C1", plan)]:
            csv += f"{case},G,1970-01-01T0{i}:00:00Z,1970-01-01T0{i + 1}:00:00Z,{value},1\n"
    redispatch.import_csv(chart_store, "a", "signed", "delivered", csv)
    panels = query(chart_store, "pareto", metric="cost")["panels"]
    assert len(panels) == 2
    assert [p["total"] for p in panels] == [10, 10]
    waterfall = query(chart_store, "waterfall")["panels"][0]
    assert waterfall["rows"][1]["y"] == 0


def test_lodf_bars_and_relationship_share_coincident_changes(chart_store):
    db = chart_store.db
    db.execute("INSERT INTO lodf VALUES('', 'L', .25,NULL,NULL,'2026-01-01')")
    db.commit()
    bars = query(chart_store, "lodf", mode="bars")["panels"][0]["rows"][0]
    relationship = query(chart_store, "lodf")["panels"][0]["rows"][0]
    assert bars["y"] == 0.25
    assert relationship["x"] == 0.25 and relationship["y"] == 80


def test_timeline_combines_loading_voltage_and_missing_results(chart_store):
    panels = query(chart_store, "timeline")["panels"]
    technical = [p for p in panels if p["title"] == "Events and missing results"]
    assert {r["metric"] for p in technical for r in p["rows"]} == {"loading", "voltage"}
    assert any(r["side"] == "missing" for p in technical for r in p["rows"])


def test_clamped_technical_modes_do_not_turn_missing_comparisons_into_zero(chart_store):
    db = chart_store.db
    db.execute(
        "UPDATE analysis_values SET value=NULL WHERE series_id IN(SELECT id FROM analysis_series WHERE run_id='r')"
    )
    db.execute(
        "UPDATE analysis_metrics SET unit='kV',lower=NULL,upper=NULL WHERE id='voltage'"
    )
    db.commit()
    for mode in ("relief", "worsening", "delta"):
        assert (
            query(chart_store, "loading", mode=mode)["panels"][0]["rows"][0]["y"]
            is None
        )
    for mode in ("undervoltage", "overvoltage", "reserve"):
        assert (
            query(chart_store, "voltage", metric="voltage", mode=mode)["panels"][0][
                "rows"
            ][0]["y"]
            is None
        )


def test_redispatch_cost_and_energy_are_loadable_as_hourly_plant_series(chart_store):
    csv = "scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh\n"
    csv += "REF,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,10,2\n"
    csv += "a-C1,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,20,2\n"
    csv += "a-C1,G,1970-01-01T02:00:00Z,1970-01-01T03:00:00Z,-5,10\n"
    redispatch.import_csv(chart_store, "a", "series", "delivered", csv)
    cost = query(chart_store, "timeSeries", metric="cost")["panels"][0]
    plan = [r for r in cost["rows"] if r["label"] == "Generator · Case 1"]
    assert cost["unit"] == "EUR" and cost["time_axis"] is True
    assert [(r["x"], r["y"]) for r in plan] == [(0, 40.0), (3600, None), (7200, -50.0)]  # the gap stays a gap
    assert [r["y"] for r in cost["rows"] if r["label"].endswith("· REF")] == [20.0]
    energy = query(chart_store, "timeSeries", metric="energy", start=1800, end=3599)["panels"][0]
    assert [r["y"] for r in energy["rows"] if r["label"] == "Generator · Case 1"] == [10.0]  # half of 20 MWh
    assert query(chart_store, "timeSeries", metric="cost", equipment="line")["panels"][0]["rows"] == []


def test_generator_equipment_and_power_metrics_are_selectable(chart_store, monkeypatch):
    power = query(chart_store, "timeSeries", metric="active_power", equipment="generator")["panels"][0]
    assert {r["element"] for r in power["rows"]} == {"G"}
    assert not query(chart_store, "timeSeries", metric="current", equipment="generator")["panels"]
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", chart_store.path)
    with TestClient(app) as client:
        found = client.get("/api/simulation/custom-charts/catalog", params={"analysis": "a", "equipment": "generator"}).json()
        assert [(i["id"], i["type"]) for i in found["items"]] == [("G", "generator")]
        assert client.get("/api/simulation/custom-charts/catalog", params={"analysis": "a", "equipment": "load"}).json()["total"] == 0


def test_redispatch_series_without_selection_keeps_only_the_largest_plants(chart_store):
    chart_store.db.execute("INSERT INTO elements VALUES('a','G2','Small','ElmGenstat','A.ElmNet/Small','A',110,NULL)")
    chart_store.db.commit()
    csv = "scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh\n"
    csv += "a-C1,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,20,2\n"
    csv += "a-C1,G2,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,1,1\n"
    redispatch.import_csv(chart_store, "a", "top", "delivered", csv)
    top = query(chart_store, "timeSeries", metric="cost", top=1)["panels"][0]
    assert {r["element"] for r in top["rows"]} == {"G"} and "1 of 2 plants" in top["note"]
    chosen = query(chart_store, "timeSeries", metric="cost", top=1, elements=["G2"])["panels"][0]
    assert {r["element"] for r in chosen["rows"]} == {"G2"}


def test_automatic_time_series_shows_only_the_top_equipment(chart_store):
    every = query(chart_store, "timeSeries", metric="active_power")["panels"][0]
    assert {r["element"] for r in every["rows"]} == {"G"} and every["note"] is None
    chart_store.db.execute("UPDATE analysis_series SET metric_id='active_power' WHERE metric_id='loading'")
    chart_store.db.commit()
    CACHE.clear()
    top = query(chart_store, "timeSeries", metric="active_power", top=1)["panels"][0]
    assert {r["element"] for r in top["rows"]} == {"L"} and "1 of 2" in top["note"]  # L peaks at 130, G at 50
    chosen = query(chart_store, "timeSeries", metric="active_power", top=1, elements=["G"])["panels"][0]
    assert {r["element"] for r in chosen["rows"]} == {"G"} and chosen["note"] is None


def test_redispatch_hours_are_signals_of_a_generator_in_every_signal_chart(chart_store, monkeypatch):
    csv = "scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh\n"
    csv += "REF:r,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,10,2\n"
    csv += "a-C1,G,1970-01-01T00:00:00Z,1970-01-01T01:00:00Z,20,2\n"
    csv += "a-C1,G,1970-01-01T01:00:00Z,1970-01-01T02:00:00Z,-5,10\n"
    redispatch.import_csv(chart_store, "a", "signals", "delivered", csv)
    def rows(run, code, **extra):
        source = Source(component_id=component_id(run, "G"), metric=code)
        return calculate(chart_store, ChartQuery(kind="timeSeries", sources=[source], **extra))["panels"][0]
    cost = rows("o", "RC")
    assert cost["unit"] == "EUR" and [(r["x"], r["y"]) for r in cost["rows"] if r["y"] is not None] == [(0, 40.0), (3600, -50.0)]
    assert [r["y"] for r in rows("o", "RE")["rows"] if r["y"] is not None] == [20.0, -5.0]
    assert [r["y"] for r in rows("o", "RP")["rows"] if r["y"] is not None] == [2.0, 10.0]
    assert [r["y"] for r in rows("r", "RC")["rows"] if r["y"] is not None] == [20.0]  # the reference run's own delivery
    # Next to a recorded signal, in a chart that pairs identical times.
    power = Source(component_id=component_id("o", "G"), metric="P")
    pair = calculate(chart_store, ChartQuery(kind="correlation", sources=[power, Source(component_id=component_id("o", "G"), metric="RE")]))["panels"][0]
    assert pair["pairs"] == 2
    # A line has no delivery, and the signal list says so.
    with pytest.raises(ValueError, match="not stored"):
        calculate(chart_store, ChartQuery(kind="timeSeries", sources=[Source(component_id=component_id("o", "L"), metric="RC")]))
    from fastapi.testclient import TestClient
    from app.main import app
    from app.simulation import settings

    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", chart_store.path)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        types = lambda element: {t["type"]: t["unit"] for t in client.get(f"/api/simulation/components/{component_id('o', element)}/measurement-types").json()}
        assert types("G") == {"P": "MW", "RC": "EUR", "RE": "MWh", "RP": "EUR/MWh"}
        assert "RC" not in types("L")
        raw = client.get(f"/api/simulation/timeseries/raw/{component_id('o', 'G')}/RC").json()
        assert [d["value"] for d in raw["data"]] == [40.0, -50.0] and raw["unit"] == "EUR"
