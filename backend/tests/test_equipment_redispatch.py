"""The map's time-series window offers a generator's Redispatch cost and energy, and period totals."""

import pytest

from app.simulation import equipment_availability as equipment, equipment_totals
from app.simulation.store import ScenarioStore

HOUR = 3600


@pytest.fixture
def store(tmp_path):
    result = ScenarioStore(str(tmp_path / "redispatch.sqlite3"))
    db = result.db
    db.execute(
        "INSERT INTO assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,configuration,mode,status) "
        "VALUES('a','a','P','S','1','2026-01-01','{}','{}','test','complete')")
    db.execute("INSERT INTO calculation_jobs(id,kind,payload,status,created_at) VALUES('s','scenario','{}','completed','2026-01-01')")
    db.execute("INSERT INTO scenarios VALUES('s','s','P','S','[]','2026-01-01','a')")
    db.execute("INSERT INTO analysis_runs VALUES('out','out','P','S','test','completed')")
    db.execute("INSERT INTO scenario_runs VALUES('s','out','OUTAGE')")
    db.execute("INSERT INTO analysis_elements VALUES('out','G','G','ElmSym','plant','Grid.ElmNet/G')")
    db.execute("INSERT INTO analysis_metrics VALUES('out','active_power','active_power','MW',NULL,NULL)")
    series = db.execute("INSERT INTO analysis_series(run_id,metric_id,element_id) VALUES('out','active_power','G') RETURNING id").fetchone()[0]
    db.executemany("INSERT INTO analysis_values VALUES(?,?,?)",
                   [(series, t * HOUR, v) for t, v in enumerate([100.0, 200.0, None, 50.0])])
    db.commit()
    equipment._AVAILABILITY_CACHE.clear()
    equipment._CLOCK_CACHE.clear()
    yield result
    result.close()


def deliver(store):
    db = store.db
    db.execute("INSERT INTO redispatch_imports VALUES('d','a','test','delivered','2026-01-02',1,2)")
    db.executemany("INSERT INTO redispatch_hours VALUES('d','s','G',?,?,?,?,?)",
                   [(0, HOUR, "10", "50", "500"), (HOUR, 2 * HOUR, "-4", "50", "200.5")])
    db.commit()


def metric_ids(store):
    return [m["id"] for m in equipment.availability(store, "a", "G")["scenarios"][0]["metrics"]]


def test_cost_and_energy_are_choices_only_with_a_delivery(store):
    assert metric_ids(store) == ["active_power"]
    deliver(store)
    equipment._AVAILABILITY_CACHE.clear()
    assert metric_ids(store) == ["active_power", "cost", "energy"]
    cost = equipment.availability(store, "a", "G")["scenarios"][0]["metrics"][1]
    assert cost == {"id": "cost", "unit": "EUR", "count": 2, "from": 0, "to": HOUR}
    clock = equipment.clocks(store, "a", "G", "s", "energy")
    assert (clock["count"], clock["from"], clock["to"]) == (2, 0, HOUR)
    with pytest.raises(ValueError):
        equipment.clocks(store, "a", "other", "s", "cost")


def test_totals_add_every_recorded_step_and_delivered_hour_of_the_period(store):
    deliver(store)
    assert equipment_totals.totals(store, "a", "G", "s") == {
        "analysis": "a", "element_id": "G", "scenario_id": "s", "delivery": True,
        "generation": {"mwh": 350.0, "hours": 3.0},
        "redispatch": {"energy_mwh": 6.0, "cost_eur": 700.5, "hours": 2},
    }
    # The end of a period is the last chosen time step; that step counts in full.
    part = equipment_totals.totals(store, "a", "G", "s", HOUR, HOUR)
    assert part["generation"] == {"mwh": 200.0, "hours": 1.0}
    assert part["redispatch"] == {"energy_mwh": -4.0, "cost_eur": 200.5, "hours": 1}


def test_missing_values_are_unknown_and_never_zero(store):
    without = equipment_totals.totals(store, "a", "G", "s")
    assert (without["delivery"], without["redispatch"]) == (False, None)
    deliver(store)
    outside = equipment_totals.totals(store, "a", "G", "s", 2 * HOUR, 2 * HOUR)
    assert (outside["delivery"], outside["generation"], outside["redispatch"]) == (True, None, None)
    with pytest.raises(ValueError):
        equipment_totals.totals(store, "a", "G", "foreign")
