"""Shared custom-chart dispatch and revision-aware bounded response cache."""

import hashlib
import json
from threading import BoundedSemaphore
from app.core.cache import TTLCache
from app.simulation import (
    chart_statistics as statistics,
    chart_comparison as comparison,
    chart_economics as economics,
)
from app.simulation.chart_data import analytical_data, finite_json, panel, rows
from app.simulation.store import database_revision

WORKERS = BoundedSemaphore(2)
CACHE = TTLCache(max_entries=48, ttl_seconds=600, max_bytes=64 * 1024 * 1024)
KINDS = {
    "timeSeries",
    "histogram",
    "distribution",
    "duration",
    "fan",
    "ridgeline",
    "ramp",
    "calendar",
    "episodes",
    "timeline",
    "exceedance",
    "correlation",
    "matrix",
    "quadrant",
    "loading",
    "voltage",
    "lodf",
    "contingency",
    "pareto",
    "waterfall",
    "costDuration",
    "frontier",
}


def calculate(store, q):
    if q.kind not in KINDS:
        raise ValueError("Unknown chart analysis.")
    key = (
        store.path,
        database_revision(store.db),
        hashlib.sha256(q.model_dump_json().encode()).hexdigest(),
    )

    def build():
        with WORKERS, analytical_data(store, q) as (con, context):
            if q.kind == "timeSeries" and q.metric in {"cost", "energy"}:
                panels = economics.plant_series(store, q, context)
            elif q.kind == "timeSeries":
                panels = statistics.time_series(con, q)
            elif q.kind in {"distribution", "ridgeline"}:
                panels = statistics.distributions(con, q, q.kind == "ridgeline")
            elif q.kind == "histogram":
                panels = statistics.histogram(con, q)
            elif q.kind == "duration":
                panels = statistics.duration(con, q)
            elif q.kind == "fan":
                panels = statistics.fan(con, q)
            elif q.kind == "ramp":
                panels = statistics.ramps(con, q)
            elif q.kind == "calendar" and q.metric in {"cost", "energy"}:
                panels = economics.economics(store, con, q, context)
            elif q.kind in {"calendar", "episodes", "timeline", "exceedance"}:
                effective = (
                    q.model_copy(update={"kind": "calendar", "mode": "default"})
                    if q.kind == "exceedance"
                    else q
                )
                panels = statistics.temporal(con, effective)
                if q.kind == "timeline":
                    events = []
                    from app.simulation import across

                    for scenario in context["scenarios"]:
                        _, outages, _, _ = across._outage_context(store, scenario)
                        for outage in outages:
                            a, b = outage.get("start"), outage.get("end")
                            if (
                                a is not None
                                and b is not None
                                and (q.start is None or b >= q.start)
                                and (q.end is None or a <= q.end)
                            ):
                                events.append(
                                    dict(
                                        element_name=outage.get("equipment_name")
                                        or outage["name"],
                                        scenario_name=scenario["name"],
                                        scenario=scenario["id"],
                                        start=max(a, q.start)
                                        if q.start is not None
                                        else a,
                                        stop=min(b + 1, q.end + 1)
                                        if q.end is not None
                                        else b + 1,
                                        side="outage",
                                        hours=(
                                            (
                                                min(b + 1, q.end + 1)
                                                if q.end is not None
                                                else b + 1
                                            )
                                            - (
                                                max(a, q.start)
                                                if q.start is not None
                                                else a
                                            )
                                        )
                                        / 3600,
                                    )
                                )
                    problems = []
                    for scenario in context["scenarios"]:
                        assessment, _, case = scenario["id"].rpartition("-")
                        for native in store.db.execute(
                            "SELECT kind,status,reason FROM assessment_results WHERE assessment_id=? AND case_id=? AND status!='completed'",
                            (assessment, case),
                        ):
                            stamps = rows(
                                con,
                                "SELECT MIN(a) AS start,MAX(b) AS stop FROM observations WHERE scenario=?",
                                (scenario["id"],),
                            )[0]
                            if stamps["start"] is not None:
                                problems.append(
                                    dict(
                                        **stamps,
                                        scenario=scenario["id"],
                                        scenario_name=scenario["name"],
                                        element_name=native["kind"],
                                        side="calculation_" + native["status"],
                                        reason=native["reason"],
                                        timing="Result status for the displayed study window; exact failure time unavailable.",
                                    )
                                )
                    if problems:
                        panels.append(
                            panel(
                                "timeline",
                                "Calculation status",
                                problems,
                                "",
                                "UTC",
                                "Result availability",
                                note="Status applies to a result set. Its exact failure time is not inferred.",
                            )
                        )
                    panels.append(
                        panel(
                            "timeline", "Planned outages", events, "h", "UTC", "Event"
                        )
                    )
                    panels.extend(
                        economics.economics(
                            store, con, q.model_copy(update={"metric": "cost"}), context
                        )
                    )
            elif q.kind in {"correlation", "matrix"}:
                panels = comparison.correlations(con, q)
            elif q.kind == "quadrant":
                panels = comparison.quadrant(con, q)
            elif q.kind in {"loading", "voltage"}:
                panels = comparison.equipment(con, q)
            elif q.kind == "lodf":
                panels = comparison.lodf(store, con, q, context)
            elif q.kind == "contingency":
                panels = comparison.contingency(store, con, q, context)
            elif q.kind == "pareto":
                panels = (
                    comparison.contingency(store, con, q, context)
                    if q.group_by == "contingency"
                    else economics.cost_pareto(store, q, context)
                    if q.metric in {"cost", "energy"}
                    else economics.pareto(con, q)
                )
            elif q.kind == "frontier":
                panels = economics.frontier(store, con, q, context)
            else:
                panels = economics.economics(store, con, q, context)
            result = finite_json(
                dict(
                    panels=panels,
                    coverage=statistics.coverage(con, context['coverage_key']),
                    analysis=context["analysis"],
                    inferred_clocks=context["inferred_clocks"],
                    weighting="Valid left-held study intervals, clipped to scope; no interpolation over gaps.",
                    source="complete_results",
                    estimated_density=q.kind in {"distribution", "ridgeline"},
                    notes=[
                        "Clock intervals without an explicit native step use the shortest recorded positive step. Disjoint study gaps do not become operating hours."
                    ]
                    if context["inferred_clocks"]
                    else [],
                )
            )
            return json.dumps(result, separators=(",", ":")).encode()

    return json.loads(CACHE.get_or_compute(key, build))
