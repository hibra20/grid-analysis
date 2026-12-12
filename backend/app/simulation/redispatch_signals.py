"""Explicit Redispatch deliveries as hourly signals of a generator, next to its recorded P, Q and I.

A delivery stays what it is: signed hourly energy (MWh), price (EUR/MWh) and cost (EUR) as supplied, one value per
complete UTC hour. A run shows the delivery of its scenario (OUTAGE run) or the reference delivery of its own run
(REF run). Hours without a delivery are missing, never zero.
"""

from app.simulation import redispatch

# code of the measurement type -> (metric id inside the charts, unit, redispatch_hours column)
SIGNALS = {
    "RE": ("redispatch_energy", "MWh", "energy_mwh"),
    "RP": ("redispatch_price", "EUR/MWh", "price_eur_per_mwh"),
    "RC": ("redispatch_cost", "EUR", "cost_eur"),
}
METRIC_IDS = {metric: code for code, (metric, _unit, _column) in SIGNALS.items()}


def _context(db, run_id, element_id):
    """(delivery, kind, scenario ids) when the element is a generator of this run's analysis with a delivery."""
    owner = db.execute("SELECT assessment_id FROM assessment_results WHERE analysis_run_id=? LIMIT 1", (run_id,)).fetchone()
    if not owner:
        return None
    plant = db.execute(
        "SELECT 1 FROM elements WHERE assessment_id=? AND element_id=? AND class_name IN ("
        + ",".join("?" for _ in redispatch.PLANT_CLASSES) + ")",
        (owner[0], element_id, *redispatch.PLANT_CLASSES),
    ).fetchone()
    delivery = redispatch.latest(db, owner[0]) if plant else None
    if not delivery:
        return None
    runs = db.execute("SELECT scenario_id,kind FROM scenario_runs WHERE run_id=?", (run_id,)).fetchall()
    kinds = {r[1] for r in runs}
    if "OUTAGE" in kinds:
        return delivery, "OUTAGE", [r[0] for r in runs if r[1] == "OUTAGE"]
    return (delivery, "REF", []) if "REF" in kinds else None


def hours(db, run_id, element_id, code):
    """[(epoch second of the hour, value)] of one signal of one generator in one run; empty without a delivery."""
    context = _context(db, run_id, element_id)
    if not context or code not in SIGNALS:
        return []
    delivery, kind, scenarios = context
    column = SIGNALS[code][2]
    if kind == "OUTAGE":
        sql = (f"SELECT start_t,{column} FROM redispatch_hours WHERE import_id=? AND element_id=? AND scenario_id IN ("
               + ",".join("?" for _ in scenarios) + ") ORDER BY start_t")
        params = (delivery["id"], element_id, *scenarios)
    else:
        sql = f"SELECT start_t,{column} FROM redispatch_reference_hours WHERE import_id=? AND element_id=? AND run_id=? ORDER BY start_t"
        params = (delivery["id"], element_id, run_id)
    return [(t, float(value)) for t, value in db.execute(sql, params)]


def available(db, run_id, element_id):
    """The measurement types of a generator that this run has hourly values for."""
    if not hours(db, run_id, element_id, "RC"):
        return []
    return [{"type": code, "unit": unit} for code, (_metric, unit, _column) in SIGNALS.items()]
