"""Energy and Redispatch cost of one generator over a chosen period. None means not recorded, never zero."""

from decimal import Decimal
import math

from app.simulation import across, equipment_availability, values


def _inside(t, start, end):
    return (start is None or t >= start) and (end is None or t <= end)


def _generation(store, run, element_id, start, end):
    """Recorded active power (MW) times the step of the series."""
    if not run:
        return None
    unit = store.db.execute("SELECT unit FROM analysis_metrics WHERE run_id=? AND id='active_power'", (run,)).fetchone()
    if not unit or unit[0] != "MW":
        return None
    rows = values.query(
        store.db, run,
        "SELECT v.t,v.value FROM analysis_series se JOIN analysis_values v ON v.series_id=se.id"
        " WHERE se.run_id=? AND se.element_id=? AND se.metric_id='active_power' ORDER BY v.t",
        (run, element_id), named=False,
    )
    stamps = [row[0] for row in rows]
    # The step is taken from the whole series, so a short period or a gap does not stretch it.
    step = min((b - a for a, b in zip(stamps, stamps[1:]) if b > a), default=None)
    used = [value for t, value in rows if _inside(t, start, end) and value is not None and math.isfinite(value)]
    if step is None or not used:
        return None
    return {"mwh": round(sum(used) * step / 3600, 3), "hours": round(len(used) * step / 3600, 3)}


def _redispatch(db, delivery, scenario_id, element_id, start, end):
    """Every delivered hour the period touches, in full."""
    if not delivery:
        return None
    rows = [
        row for row in db.execute(
            "SELECT start_t,end_t,energy_mwh,cost_eur FROM redispatch_hours WHERE import_id=? AND scenario_id=? AND element_id=?",
            (delivery["id"], scenario_id, element_id))
        if (start is None or row[1] > start) and (end is None or row[0] <= end)
    ]
    if not rows:
        return None
    return {"energy_mwh": float(sum(Decimal(row[2]) for row in rows)),
            "cost_eur": float(sum(Decimal(row[3]) for row in rows)), "hours": len(rows)}


def totals(store, analysis, element_id, scenario_id, start=None, end=None):
    """{analysis,element_id,scenario_id,delivery,generation,redispatch} for the period start..end (inclusive).

    Raises ValueError for a scenario outside the selected analysis.
    """
    analysis = across.resolve_analysis(store.db, analysis)
    if scenario_id not in {row["id"] for row in across._scenario_rows(store.db, analysis)}:
        raise ValueError("The scenario does not belong to the selected analysis.")
    delivery = equipment_availability.delivery_of(store.db, analysis)
    return {
        "analysis": analysis, "element_id": element_id, "scenario_id": scenario_id, "delivery": bool(delivery),
        "generation": _generation(store, across._runs(store.db, scenario_id).get("OUTAGE"), element_id, start, end),
        "redispatch": _redispatch(store.db, delivery, scenario_id, element_id, start, end),
    }
