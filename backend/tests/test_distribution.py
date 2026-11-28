"""Time-weighted histograms and exact cumulative duration curves on the stored values (evaluation scope applies)."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.simulation import distribution, settings
from app.simulation.grids import FULL_SCOPE
from tests import large_dataset

H = 3600.0
RANGES = dict(lo=0.0, hi=150.0, width=10.0, cum_from=50.0, cum_to=150.0, cum_step=5.0, excess_to=50.0, excess_width=5.0)


def _run(series, metric="loading", limits=None):
    """A minimal results file: run R, hourly from t=0, one series per (element, values); None is no value."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE analysis_elements (run_id TEXT, id TEXT, name TEXT, className TEXT, type TEXT, path TEXT)")
    db.execute("CREATE TABLE analysis_series (id INTEGER, run_id TEXT, metric_id TEXT, element_id TEXT)")
    db.execute("CREATE TABLE analysis_values (series_id INTEGER, t REAL, value REAL)")
    db.execute("CREATE TABLE pf_element_limits (run_id TEXT, element_id TEXT, metric_id TEXT, lower REAL, upper REAL)")
    for number, (element, values) in enumerate(series.items(), 1):
        db.execute("INSERT INTO analysis_elements VALUES ('R',?,?,'ElmLne','line',?)",
                   (element, element, "\\P\\North.ElmNet\\" + element))
        db.execute("INSERT INTO analysis_series VALUES (?,?,?,?)", (number, "R", metric, element))
        db.executemany("INSERT INTO analysis_values VALUES (?,?,?)",
                       [(number, hour * H, value) for hour, value in enumerate(values)])
        if limits:
            db.execute("INSERT INTO pf_element_limits VALUES ('R',?,?,?,?)", (element, metric, *limits))
    return db


def _views(db, metric="loading", scope=FULL_SCOPE, start=None, end=None, **ranges):
    found = distribution.axes(metric, **dict(RANGES, **ranges))
    return found, distribution.series_distribution(db, None, "R", metric, scope, start, end, found, 100.0)


def _at(entries, label):
    return [entry[0] for entry in entries].index(label)


def test_three_hundred_hours_at_110_and_one_hundred_at_120_percent():
    # 3,000 + 2,000 = 5,000 PP·h; 400 h above 100 %; the histogram holds both durations.
    db = _run({"L1": [110.0] * 300 + [120.0] * 100 + [50.0] * 100})
    found, series = _views(db)
    assert series["valued_hours"] == pytest.approx(500.0) == pytest.approx(sum(series["classes"]))
    assert series["classes"][_at(found["full"], "(100, 110]")] == pytest.approx(300.0)
    assert series["classes"][_at(found["full"], "(110, 120]")] == pytest.approx(100.0)
    assert series["cumulative"][found["cumulative"].index(100.0)] == pytest.approx(400.0)
    assert series["excess_classes"][_at(found["excess"], "(5, 10]")] == pytest.approx(300.0)
    assert series["excess_classes"][_at(found["excess"], "(15, 20]")] == pytest.approx(100.0)
    # The area under the overload curve is the overload intensity (exact here: the values lie on class edges).
    assert sum(series["excess_cumulative"]) * 5.0 == pytest.approx(5000.0)


def test_a_missing_value_adds_no_duration_and_counts_as_time_without_a_value():
    # Expected 5 h, 2 without a value: 3 h with a value, 1 h above 100 %, never 3 h.
    db = _run({"L1": [110.0, None, 50.0, None, 60.0]})
    found, series = _views(db)
    assert (series["expected_hours"], series["valued_hours"], series["missing_hours"]) == (5.0, 3.0, 2.0)
    assert series["cumulative"][found["cumulative"].index(100.0)] == 1.0


def test_classes_are_right_closed_with_an_open_first_and_last_class():
    db = _run({"L1": [0.0, 10.0, 10.5, 150.0, 151.0]})
    found, series = _views(db)
    labels = [label for label, *_rest in found["full"]]
    assert labels[0] == "≤ 0" and labels[-1] == "> 150"
    by_label = dict(zip(labels, series["classes"]))
    assert (by_label["≤ 0"], by_label["(0, 10]"], by_label["(10, 20]"], by_label["(140, 150]"], by_label["> 150"]) == (
        1.0, 1.0, 1.0, 1.0, 1.0)


def test_voltage_below_and_above_the_band_of_each_element():
    db = _run({"B1": [0.93, 0.93, 1.0, 1.0, 1.08]}, metric="voltage", limits=(0.95, 1.05))
    found, series = _views(db, "voltage", lo=0.85, hi=1.15, width=0.01, excess_to=0.1, excess_width=0.01)
    assert sum(series["low_classes"]) == pytest.approx(2.0) and sum(series["high_classes"]) == pytest.approx(1.0)
    assert series["low_cumulative"][0] == pytest.approx(2.0) and series["high_cumulative"][0] == pytest.approx(1.0)
    assert sum(series["classes"]) == pytest.approx(5.0)


def test_a_time_range_and_the_scope_restrict_the_counted_values():
    db = _run({"L1": [110.0, 120.0, 50.0, 130.0]})
    _found, series = _views(db, start=0.0, end=H)
    assert (series["expected_hours"], series["valued_hours"]) == (2.0, 2.0)
    _found, outside = _views(db, scope=(frozenset({"North"}), frozenset()))
    assert outside["elements"] == 0 and outside["valued_hours"] == 0.0, "an excluded grid is not counted"


def test_too_many_classes_are_refused():
    with pytest.raises(ValueError, match="at most"):
        distribution.edges(0.0, 150.0, 0.1)


def test_the_endpoint_answers_for_every_scenario_of_the_analysis(tmp_path, monkeypatch):
    path = tmp_path / "dist.sqlite3"
    large_dataset.build(path, branches=30, cases=2, contingencies=0, window=24)
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    from app.main import app
    client = TestClient(app)
    every = client.get("/api/simulation/across-scenarios/distribution").json()
    assert every["series"][0]["name"].startswith("REF") and len(every["series"]) >= 3
    for series in every["series"]:
        assert sum(series["classes"]) == pytest.approx(series["valued_hours"])
    kept = client.get("/api/simulation/across-scenarios/distribution", params={"xgrid": '["North"]'}).json()
    assert kept["series"][0]["elements"] < every["series"][0]["elements"]
    assert client.get("/api/simulation/across-scenarios/distribution", params={"width": 0.01}).status_code == 422


def test_the_change_distribution_pairs_the_same_element_at_the_same_time(tmp_path, monkeypatch):
    path = tmp_path / "change.sqlite3"
    large_dataset.build(path, branches=30, cases=2, contingencies=0, window=24)
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    from app.main import app
    client = TestClient(app)
    found = client.get("/api/simulation/across-scenarios/change-distribution").json()
    assert found["thresholds"][0] == 0.0 and found["classes"][0]["label"] == "≤ -50"
    for series in found["series"]:
        assert sum(series["classes"]) == pytest.approx(series["pair_hours"])
        assert series["pair_hours"] <= series["case_hours"] + 1e-9
        # Above 0 plus below -0 plus exactly 0 is every pair.
        assert series["worse"][0] + series["relief"][0] <= series["pair_hours"] + 1e-9
        assert series["worse"] == sorted(series["worse"], reverse=True)



def test_the_elements_behind_a_threshold_sum_to_its_curve_point(tmp_path, monkeypatch):
    path = tmp_path / "drill.sqlite3"
    large_dataset.build(path, branches=30, cases=2, contingencies=0, window=24)
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    from app.main import app
    client = TestClient(app)
    curve = client.get("/api/simulation/across-scenarios/distribution").json()
    index = curve["cumulative"].index(100.0)
    found = client.get("/api/simulation/across-scenarios/distribution/elements",
                       params={"view": "full", "lower": 100.0}).json()
    for series in curve["series"]:
        hours = sum(e["series"].get(series["id"], {}).get("hours", 0.0) for e in found["elements"])
        assert hours == pytest.approx(series["cumulative"][index]), series["name"]
    assert all(e["id"] and e["name"] for e in found["elements"])
    assert all(v["max"] > 100.0 for e in found["elements"] for v in e["series"].values())
    # One class of the histogram: (90, 100].
    bar = curve["classes"].index(next(c for c in curve["classes"] if c["label"] == "(90, 100]"))
    in_class = client.get("/api/simulation/across-scenarios/distribution/elements",
                          params={"view": "full", "lower": 90.0, "upper": 100.0}).json()
    first = curve["series"][0]
    assert sum(e["series"].get(first["id"], {}).get("hours", 0.0) for e in in_class["elements"]) == pytest.approx(
        first["classes"][bar])
    assert client.get("/api/simulation/across-scenarios/distribution/elements",
                      params={"view": "low"}).status_code == 422
