"""Recorded plot choices for one equipment, without reading sample values into Python.

Only finite OUTAGE values, or delivered Redispatch hours (cost and energy of a generator), make a
scenario/metric/time selectable. REF clocks,
catalog periods and scenario outage windows do not invent selectable dates.
Clocks are exact: a regular clock is compacted, and an irregular one retains
every recorded timestamp. More than one million distinct timestamps raises an
explicit error, rather than silently dropping dates or sampling them.
"""

import json
import sys

from app.core.cache import TTLCache
from app.simulation import across, data, redispatch, values
from app.simulation.store import database_revision
from app.simulation.names import has_table

METRICS = ("loading", "voltage", "active_power", "reactive_power")
# Not part of the load flow: they come from the explicit Redispatch delivery, never from power values.
REDISPATCH_METRICS = {"cost": "EUR", "energy": "MWh"}
MAX_CLOCK_POINTS = 1_000_000
# UTC dates supported by datetime and the dashboard's ISO date controls.
_MIN_TIME, _MAX_TIME = -62135596800, 253402300799
_FINITE = "v.value BETWEEN ? AND ? AND v.t BETWEEN ? AND ?"
_BOUNDS = (-sys.float_info.max, sys.float_info.max, _MIN_TIME, _MAX_TIME)
_FROM = " FROM analysis_series se JOIN analysis_values v ON v.series_id=se.id"


class ClockTooLargeError(ValueError):
    """The exact recorded clock exceeds the supported response size."""

    def __init__(self):
        self.max_points = MAX_CLOCK_POINTS
        super().__init__(f"The recorded clock exceeds {MAX_CLOCK_POINTS:,} timestamps.")


def _payload_size(payload):
    # Include the retained Python integers/strings as well as serialized content.
    return 1024 + 8 * len(json.dumps(payload, separators=(",", ":")))


_AVAILABILITY_CACHE = TTLCache(max_entries=128, ttl_seconds=900, max_bytes=8 * 1024 * 1024,
                               size_of=_payload_size)
_CLOCK_CACHE = TTLCache(max_entries=64, ttl_seconds=900, max_bytes=32 * 1024 * 1024,
                        size_of=_payload_size)


def _run_revision(store, run):
    """Include external file replacement as well as SQLite/WAL commits in keys."""
    file = values.file_of(store.db, store.path, run)
    if file is None:
        return run, None
    st = file.stat()
    return run, str(file), st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size


def _context(store, analysis):
    analysis = across.resolve_analysis(store.db, analysis)
    scenarios = across._scenario_rows(store.db, analysis)
    return analysis, [(row, across._runs(store.db, row["id"]).get("OUTAGE")) for row in scenarios]


def _metric_summaries(store, run, element_id):
    if not run:
        return []
    units = dict(store.db.execute("SELECT id,unit FROM analysis_metrics WHERE run_id=?", (run,)))
    rows = values.query(
        store.db, run,
        "SELECT se.metric_id,COUNT(DISTINCT v.t),MIN(v.t),MAX(v.t)" + _FROM
        + " WHERE se.run_id=? AND se.element_id=? AND se.metric_id IN (?,?,?,?) AND " + _FINITE
        + " GROUP BY se.metric_id",
        (run, element_id, *METRICS, *_BOUNDS),
    )
    found = {metric: {"id": metric, "unit": units.get(metric), "count": count, "from": start, "to": end}
             for metric, count, start, end in rows}
    return [found[metric] for metric in METRICS if metric in found]


def delivery_of(db, analysis):
    """The newest Redispatch delivery of the analysis; None also for databases without these tables."""
    if not has_table(db, 'redispatch_imports'):
        return None
    return redispatch.latest(db, analysis)


def _redispatch_summaries(db, delivery, scenario_id, element_id):
    if not delivery:
        return []
    count, start, end = db.execute(
        "SELECT COUNT(*),MIN(start_t),MAX(start_t) FROM redispatch_hours WHERE import_id=? AND scenario_id=? AND element_id=?",
        (delivery["id"], scenario_id, element_id),
    ).fetchone()
    if not count:
        return []
    return [{"id": metric, "unit": unit, "count": count, "from": start, "to": end}
            for metric, unit in REDISPATCH_METRICS.items()]


def availability(store, analysis, element_id):
    """{analysis, element_id, scenarios:[{id,name,metrics:[{id,unit,count,from,to}]}]}.

    Counts and ranges describe distinct timestamps with finite OUTAGE values.
    Unknown analyses/equipment and scenarios without such data yield no choices.
    This function only reads existing tables; it never upgrades a results file.
    """
    analysis, scenarios = _context(store, analysis)
    revisions = tuple(_run_revision(store, run) for run in dict.fromkeys(run for _, run in scenarios if run))
    key = (database_revision(store.db), analysis, element_id, revisions)

    def read():
        found, summaries = [], {}
        delivery = delivery_of(store.db, analysis)
        for scenario, run in scenarios:
            if run not in summaries:
                summaries[run] = _metric_summaries(store, run, element_id)
            metrics = summaries[run] + _redispatch_summaries(store.db, delivery, scenario["id"], element_id)
            if metrics:
                found.append({"id": scenario["id"], "name": scenario["name"], "metrics": metrics})
        return {"analysis": analysis, "element_id": element_id, "scenarios": found}

    return _AVAILABILITY_CACHE.get_or_compute(key, read)


def clocks(store, analysis, element_id, scenario_id, metric):
    """{analysis,element_id,scenario_id,metric,clock,count,from,to} for exact times.

    Raises ValueError for unsupported metrics, a scenario outside the selected
    analysis or an equipment/metric with no finite OUTAGE data. Raises
    ClockTooLargeError if the exact clock exceeds MAX_CLOCK_POINTS.
    """
    delivered = metric in REDISPATCH_METRICS
    if metric not in METRICS and not delivered:
        raise ValueError("Unsupported plot metric.")
    analysis, scenarios = _context(store, analysis)
    if delivered:
        if scenario_id not in {row["id"] for row, _ in scenarios}:
            raise ValueError("The scenario does not belong to the selected analysis.")
        run = None
    else:
        run = next((run for row, run in scenarios if row["id"] == scenario_id), None)
        if run is None:
            raise ValueError("The scenario has no OUTAGE run in the selected analysis.")
    key = (database_revision(store.db), analysis, element_id, scenario_id, metric,
           None if delivered else _run_revision(store, run))

    def read():
        # LIMIT bounds Python memory even for pathological clocks; no raw values
        # cross the storage abstraction or appear in the response.
        if delivered:
            delivery = delivery_of(store.db, analysis)
            rows = delivery and store.db.execute(
                "SELECT start_t FROM redispatch_hours WHERE import_id=? AND scenario_id=? AND element_id=? ORDER BY start_t LIMIT ?",
                (delivery["id"], scenario_id, element_id, MAX_CLOCK_POINTS + 1)).fetchall()
        else:
            rows = values.query(
                store.db, run, "SELECT DISTINCT v.t" + _FROM
                + " WHERE se.run_id=? AND se.element_id=? AND se.metric_id=? AND " + _FINITE
                + " ORDER BY v.t LIMIT ?",
                (run, element_id, metric, *_BOUNDS, MAX_CLOCK_POINTS + 1), named=False,
            )
        if len(rows) > MAX_CLOCK_POINTS:
            raise ClockTooLargeError()
        if not rows:
            raise ValueError("The equipment metric has no finite OUTAGE values in this scenario.")
        stamps = [row[0] for row in rows]
        return {"analysis": analysis, "element_id": element_id, "scenario_id": scenario_id,
                "metric": metric, "clock": data.compact_clock(stamps), "count": len(stamps),
                "from": stamps[0], "to": stamps[-1]}

    return _CLOCK_CACHE.get_or_compute(key, read)
