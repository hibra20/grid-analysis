"""Redispatch views from explicit deliveries, with exact decimal accounting and paired coverage."""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import math
from app.simulation import redispatch
from app.simulation.chart_data import GROUPS, panel, rows
from app.simulation import chart_statistics


def scoped_plants(store, context):
    """Generators of the analysis inside the chart's grid, voltage and equipment scope."""
    return {
        r["element_id"]: dict(r)
        for r in store.db.execute(
            "SELECT element_id,name,grid FROM elements WHERE assessment_id=? AND class_name IN ("
            + ",".join("?" for _ in redispatch.PLANT_CLASSES)
            + ")",
            (context["analysis"], *redispatch.PLANT_CLASSES),
        )
        if context["allowed"] is None or r["element_id"] in context["allowed"]
    }


def plant_series(store, q, context):
    """Hourly delivered cost or energy of each selected plant and scenario, plus its REF counterpart.

    Values keep their supplied sign and are clipped to the time filter like every other Redispatch view.
    A missing delivery hour is a gap in the line, never a zero.
    """
    energy = q.metric == "energy"
    unit = "MWh" if energy else "EUR"
    delivery = redispatch.latest(store.db, context["analysis"])
    if not delivery:
        return [
            panel(
                "line",
                "No Redispatch delivery",
                [],
                unit,
                "UTC",
                unit,
                note="No explicit Redispatch delivery. Missing costs are not zero.",
            )
        ]
    plants = scoped_plants(store, context)
    refs = redispatch.reference_runs(store.db, context["analysis"])
    column = "energy_mwh" if energy else "cost_eur"
    metric = "energy" if energy else "cost"
    bounds, bound_values = "", []
    for name, op, bound in [("end_t", ">", q.start), ("start_t", "<=", q.end)]:
        if bound is not None:
            bounds += f" AND {name}{op}?"
            bound_values.append(bound)
    collected = []
    for scenario in context["scenarios"]:
        for side, sql, params in (
            (
                "",
                f"SELECT element_id,start_t,end_t,{column} AS v FROM redispatch_hours WHERE import_id=? AND scenario_id=?",
                (delivery["id"], scenario["id"]),
            ),
            (
                " · REF",
                f"SELECT element_id,start_t,end_t,{column} AS v FROM redispatch_reference_hours WHERE import_id=? AND run_id=?",
                (delivery["id"], refs.get(scenario["id"])),
            ),
        ):
            series = defaultdict(list)
            for r in store.db.execute(sql + bounds + " ORDER BY start_t", (*params, *bound_values)):
                if r["element_id"] not in plants:
                    continue
                a = max(r["start_t"], q.start) if q.start is not None else r["start_t"]
                b = min(r["end_t"], q.end + 1) if q.end is not None else r["end_t"]
                if b <= a:
                    continue
                series[r["element_id"]].append(
                    (a, b, Decimal(r["v"]) * Decimal(b - a) / Decimal(r["end_t"] - r["start_t"]))
                )
            collected.extend((scenario["name"] + side, element, points) for element, points in series.items())
    # Without an explicit selection only the plants with the largest absolute total are drawn.
    weight = defaultdict(Decimal)
    for _, element, points in collected:
        weight[element] += sum((abs(v) for _, _, v in points), Decimal(0))
    shown = set(q.elements) if q.elements else set(sorted(weight, key=lambda e: (-weight[e], e))[: q.top])
    found = []
    for suffix, element, points in collected:
        if element not in shown:
            continue
        label = f"{plants[element]['name']} · {suffix}"
        previous = None
        for a, b, value in points:
            if previous is not None and a > previous:
                found.append(dict(label=label, element=element, metric=metric, unit=unit, x=previous, y=None,
                                  low=None, high=None, lower_limit=None, upper_limit=None, hours=0))
            found.append(dict(label=label, element=element, metric=metric, unit=unit, x=a, y=float(value),
                              low=float(value), high=float(value), lower_limit=None, upper_limit=None,
                              hours=(b - a) / 3600))
            previous = b
    limited = not q.elements and len(weight) > len(shown)
    return [
        panel(
            "line",
            "Redispatch " + ("energy" if energy else "cost") + " per plant (UTC)",
            chart_statistics.reduce_geometry(found),
            unit,
            "UTC",
            unit,
            time_axis=True,
            full_points=len(found),
            display_points=len(found),
            plants=len(plants),
            note=f"The {len(shown)} of {len(weight)} plants with the largest absolute total are shown. Select plants to choose others."
            if limited
            else None
            if plants
            else "No generator matches the selected scope.",
        )
    ]


def economic_data(store, q, context):
    delivery = redispatch.latest(store.db, context["analysis"])
    if not delivery:
        return [], {
            "delivery": None,
            "note": "No explicit Redispatch delivery. Missing costs are not zero.",
        }
    plants = scoped_plants(store, context)
    refs = redispatch.reference_runs(store.db, context["analysis"])
    scenarios = {r["id"]: r["name"] for r in context["scenarios"]}
    by_scenario = []
    bounds = ""
    bound_values = []
    for column, op, bound in [("end_t", ">", q.start), ("start_t", "<=", q.end)]:
        if bound is not None:
            bounds += " AND h." + column + op + "?"
            bound_values.append(bound)
    with localcontext() as precision:
        precision.prec = 64
        for scenario, name in scenarios.items():
            groups = defaultdict(
                lambda: {
                    "cost": Decimal(0),
                    "ref": Decimal(0),
                    "energy": Decimal(0),
                    "rows": 0,
                    "paired": 0,
                    "increase": Decimal(0),
                    "decrease": Decimal(0),
                }
            )
            hours = defaultdict(
                lambda: {
                    "cost": Decimal(0),
                    "energy": Decimal(0),
                    "plants": set(),
                    "paired": 0,
                }
            )
            all_cost = all_ref = Decimal(0)
            unpaired = 0
            for r in store.db.execute(
                """SELECT h.element_id,h.start_t,h.end_t,h.cost_eur,h.energy_mwh,r.cost_eur AS ref_cost
                FROM redispatch_hours h LEFT JOIN redispatch_reference_hours r ON r.import_id=h.import_id AND r.run_id=?
                AND r.element_id=h.element_id AND r.start_t=h.start_t AND r.end_t=h.end_t
                WHERE h.import_id=? AND h.scenario_id=?"""
                + bounds,
                (refs.get(scenario), delivery["id"], scenario, *bound_values),
            ):
                plant = plants.get(r["element_id"])
                if not plant:
                    continue
                key = (
                    plant["grid"]
                    if q.group_by == "grid"
                    else datetime.fromtimestamp(r["start_t"], timezone.utc).strftime(
                        "%Y-%m-%d"
                    )
                    if q.group_by == "day"
                    else plant["name"]
                )
                group = groups[key]
                a = max(r["start_t"], q.start) if q.start is not None else r["start_t"]
                b = min(r["end_t"], q.end + 1) if q.end is not None else r["end_t"]
                duration = Decimal(b - a) / Decimal(3600)
                fraction = Decimal(b - a) / Decimal(r["end_t"] - r["start_t"])
                cost, energy = (
                    Decimal(r["cost_eur"]) * fraction,
                    Decimal(r["energy_mwh"]) * fraction,
                )
                group["rows"] += 1
                group["energy"] += abs(energy)
                if r["ref_cost"] is not None:
                    ref = Decimal(r["ref_cost"]) * fraction
                    group["paired"] += 1
                    group["increase"] += max(Decimal(0), cost - ref)
                    group["decrease"] += max(Decimal(0), ref - cost)
                    group["cost"] += cost
                    group["ref"] += ref
                    all_cost += cost
                    all_ref += ref
                else:
                    unpaired += 1
                hour = hours[r["start_t"]]
                hour["duration"] = float(duration)
                hour["start"] = a
                hour["stop"] = b
                hour["cost"] += cost
                hour["energy"] += abs(energy)
                hour["plants"].add(r["element_id"])
                hour["paired"] += r["ref_cost"] is not None
            # Reference-only rows are missing planning costs, not implicit savings.
            reference_only = 0
            for r in store.db.execute(
                """SELECT h.element_id,h.start_t FROM redispatch_reference_hours h
                LEFT JOIN redispatch_hours p ON p.import_id=h.import_id AND p.scenario_id=? AND p.element_id=h.element_id
                AND p.start_t=h.start_t AND p.end_t=h.end_t WHERE h.import_id=? AND h.run_id=? AND p.element_id IS NULL"""
                + bounds,
                (scenario, delivery["id"], refs.get(scenario), *bound_values),
            ):
                reference_only += r["element_id"] in plants
            expected_hours = 0
            if hours:
                first = q.start if q.start is not None else min(hours)
                last = q.end + 1 if q.end is not None else max(hours) + 3600
                expected_hours = max(0, (last - first) / 3600) * len(plants)
                for stamp in range(int(first) // 3600 * 3600, int(last), 3600):
                    if stamp not in hours:
                        h = hours[stamp]
                        h.update(
                            duration=(min(stamp + 3600, last) - max(stamp, first))
                            / 3600,
                            start=max(stamp, first),
                            stop=min(stamp + 3600, last),
                        )
            supplied = sum(len(h["plants"]) * h["duration"] for h in hours.values())
            complete = (
                bool(hours)
                and math.isclose(supplied, expected_hours, rel_tol=1e-12)
                and not unpaired
                and not reference_only
            )
            by_scenario.append(
                dict(
                    id=scenario,
                    name=name,
                    groups=dict(groups),
                    hours=dict(hours),
                    cost=all_cost,
                    reference=all_ref,
                    missing_pairs=unpaired + reference_only,
                    complete=complete,
                    expected_plant_hours=expected_hours,
                    supplied_plant_hours=supplied,
                )
            )
    return by_scenario, {
        "delivery": delivery,
        "plants": len(plants),
        "coverage": [
            {
                k: r[k]
                for k in (
                    "id",
                    "name",
                    "complete",
                    "missing_pairs",
                    "expected_plant_hours",
                    "supplied_plant_hours",
                )
            }
            for r in by_scenario
        ],
    }


def economics(store, con, q, context):
    results, meta = economic_data(store, q, context)
    panels = []
    if not results:
        return [panel("bars", "No Redispatch delivery", [], "EUR", **meta)]
    for result in results:
        name = result["name"]
        if q.kind == "waterfall":
            current = result["reference"]
            found = [
                dict(
                    label="REF · paired scope",
                    start=0,
                    stop=float(current),
                    y=float(current),
                    exact=str(current),
                    total=True,
                )
            ]
            for label, group in sorted(result["groups"].items()):
                if not group["paired"]:
                    continue
                delta = group["cost"] - group["ref"]
                found.append(
                    dict(
                        label=label,
                        start=float(current),
                        stop=float(current + delta),
                        y=float(delta),
                        exact=str(delta),
                        total=False,
                    )
                )
                current += delta
            found.append(
                dict(
                    label="Planning · paired scope",
                    start=0,
                    stop=float(result["cost"]),
                    y=float(result["cost"]),
                    exact=str(result["cost"]),
                    total=True,
                )
            )
            if current != result["cost"]:
                raise ValueError("Redispatch contributions do not reconcile.")
            panels.append(
                panel(
                    "waterfall",
                    name,
                    found,
                    "EUR",
                    "Contribution",
                    "Paired cost",
                    complete=result["complete"],
                    **meta,
                )
            )
        elif q.kind == "costDuration":
            found = []
            ordered = sorted(
                result["hours"].items(),
                key=lambda item: item[1]["cost"] / Decimal(str(item[1]["duration"])),
                reverse=True,
            )
            elapsed = 0
            for index, (t, hour) in enumerate(ordered):
                if len(hour["plants"]) == meta["plants"]:
                    elapsed += hour["duration"]
                    found.append(
                        dict(
                            x=elapsed,
                            y=float(hour["cost"]) / hour["duration"],
                            t=t,
                            group=name,
                        )
                    )
            positive = sum(
                max(0, r["y"]) * (r["x"] - (found[i - 1]["x"] if i else 0))
                for i, r in enumerate(found)
            )
            head = sum(
                max(0, r["y"]) * (r["x"] - (found[i - 1]["x"] if i else 0))
                for i, r in enumerate(found)
                if r["x"] <= elapsed * 0.1
            )
            panels.append(
                panel(
                    "line",
                    name,
                    chart_statistics.reduce_geometry(found),
                    "EUR/h",
                    "Complete delivery hours (ranked)",
                    "EUR/h",
                    cost_duration=True,
                    full_points=len(found),
                    positive_cost_top_decile_share=head / positive
                    if positive
                    else None,
                    incomplete_hours=len(ordered) - len(found),
                    **meta,
                )
            )
        elif q.kind == "calendar":
            days = defaultdict(lambda: {"value": Decimal(0), "hours": 0, "missing": 0})
            for t, hour in result["hours"].items():
                day = days[datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")]
                if len(hour["plants"]) != meta["plants"]:
                    day["missing"] += hour["duration"]
                else:
                    day["value"] += (
                        hour["energy"] if q.metric == "energy" else hour["cost"]
                    )
                    day["hours"] += hour["duration"]
            found = [
                dict(
                    day=day,
                    y=float(v["value"]) if v["hours"] and not v["missing"] else None,
                    label=name,
                    valid_hours=v["hours"],
                    missing_hours=v["missing"],
                )
                for day, v in sorted(days.items())
            ]
            panels.append(
                panel(
                    "calendar",
                    name,
                    found,
                    "MWh" if q.metric == "energy" else "EUR",
                    "UTC day",
                    "Amount",
                    **meta,
                )
            )
        elif q.kind == "timeline":
            events = []
            for t, h in sorted(result["hours"].items()):
                side = (
                    "redispatch"
                    if len(h["plants"]) == meta["plants"]
                    else "missing_delivery"
                )
                if (
                    events
                    and events[-1]["side"] == side
                    and events[-1]["stop"] == h["start"]
                ):
                    events[-1]["stop"] = h["stop"]
                    events[-1]["hours"] += h["duration"]
                else:
                    events.append(
                        dict(
                            start=h["start"],
                            stop=h["stop"],
                            scenario=result["id"],
                            element_name="Redispatch",
                            scenario_name=name,
                            side=side,
                            hours=h["duration"],
                            intensity=None,
                            peak=None,
                            metric="cost",
                        )
                    )
            panels.append(
                panel(
                    "timeline",
                    name,
                    events[: q.top * 10],
                    "h",
                    "UTC",
                    "Redispatch delivery",
                    total_events=len(events),
                    **meta,
                )
            )
    return panels


def pareto(con, q):
    group = GROUPS[q.group_by]
    if q.group_by == "contingency":
        raise ValueError("Contingency contributions require native n-1 results.")
    if q.mode == "events":
        chart_statistics.temporal(con, q.model_copy(update={"kind": "episodes"}))
        event_group = {
            "equipment": "element_name",
            "plant": "element_name",
            "grid": "grid",
            "voltage": "CAST(kv AS VARCHAR)||' kV'",
            "scenario": "scenario_name",
            "state": "role",
            "day": "strftime(to_timestamp(start),'%Y-%m-%d')",
        }.get(q.group_by)
        if not event_group:
            raise ValueError(
                "Event counts support equipment, grid, voltage level, scenario, state and start day grouping."
            )
        found = rows(
            con,
            f"SELECT COALESCE({event_group},'Unknown') AS label,unit,COUNT(*) AS y FROM episode_parts WHERE side IN ('upper','lower') GROUP BY label,unit ORDER BY y DESC",
        )
    else:
        column = "hours" if q.mode == "hours" else "excess*hours"
        found = rows(
            con,
            f"SELECT COALESCE({group},'Unknown') AS label,unit,SUM({column}) AS y FROM observations WHERE selected AND excess>0 GROUP BY label,unit ORDER BY y DESC",
        )
    panels = []
    for unit in sorted({r["unit"] for r in found}):
        entries = [r for r in found if r["unit"] == unit]
        total = sum(r["y"] for r in entries)
        cumulative = 0
        for item in entries:
            cumulative += item["y"]
            item["cumulative"] = 100 * cumulative / total if total else 0
        visible = entries[: q.top]
        if len(entries) > q.top:
            visible.append(
                dict(
                    label="Other equipment",
                    y=sum(r["y"] for r in entries[q.top :]),
                    cumulative=100,
                )
            )
        panels.append(
            panel(
                "pareto",
                "Additive violation contributions",
                visible,
                "Events"
                if q.mode == "events"
                else "Element-hours"
                if q.mode == "hours"
                else ("pp" if unit == "%" else unit) + "·h",
                q.group_by,
                "Contribution",
                total=total,
                concentration=entries[0]["y"] / total if total else None,
            )
        )
    return panels


def cost_pareto(store, q, context):
    results, meta = economic_data(store, q, context)
    panels = []
    for result in results:
        for sign in ("increase", "decrease") if q.metric == "cost" else ("absolute",):
            found = []
            for label, g in result["groups"].items():
                value = g["energy"] if q.metric == "energy" else g[sign]
                if value:
                    found.append(dict(label=label, y=float(value)))
            found.sort(key=lambda r: r["y"], reverse=True)
            total = sum(r["y"] for r in found)
            cumulative = 0
            for r in found:
                cumulative += r["y"]
                r["cumulative"] = 100 * cumulative / total
            visible = found[: q.top]
            if len(found) > q.top:
                visible.append(
                    dict(
                        label="Other",
                        y=sum(r["y"] for r in found[q.top :]),
                        cumulative=100,
                    )
                )
            panels.append(
                panel(
                    "pareto",
                    result["name"] + " · " + sign,
                    visible,
                    "MWh" if q.metric == "energy" else "EUR",
                    q.group_by,
                    "Additive magnitude",
                    total=total,
                    complete=result["complete"],
                    **meta,
                )
            )
    return panels


def frontier(store, con, q, context):
    results, meta = economic_data(store, q, context)
    costs = {r["id"]: r for r in results}
    found = rows(
        con,
        """SELECT scenario,scenario_name AS label,
        SUM(excess*hours) FILTER(WHERE metric='loading') AS loading,
        SUM(CASE WHEN unit IN ('p.u.','pu','p.u') THEN excess*hours WHEN unit='kV' AND kv>0 THEN excess*hours/kv END) FILTER(WHERE metric='voltage') AS voltage,
        SUM(hours) FILTER(WHERE value IS NULL) AS missing_hours,
        COUNT(*) FILTER(WHERE metric='loading' AND value IS NULL) AS missing_loading,
        COUNT(*) FILTER(WHERE metric='voltage' AND (value IS NULL OR unit NOT IN ('p.u.','pu','p.u','kV') OR (unit='kV' AND (kv IS NULL OR kv<=0)))) AS missing_voltage,
        COUNT(DISTINCT t) FILTER(WHERE excess>0) AS critical,COUNT(*) FILTER(WHERE excess>0) AS violations FROM observations WHERE selected GROUP BY scenario,scenario_name""",
    )
    for r in found:
        cost = costs.get(r["scenario"])
        r.update(
            cost=float(cost["cost"]) if cost and cost["complete"] else None,
            admissible=False
            if r["violations"]
            else None
            if r["missing_hours"] or r["loading"] is None or r["voltage"] is None
            else True,
        )
        r["comparable"] = all(
            r[k] is not None
            and not (
                r["missing_loading"]
                if k == "loading"
                else r["missing_voltage"]
                if k == "voltage"
                else r["missing_hours"]
                if k == "critical"
                else False
            )
            for k in q.criteria
        )
    scopes = rows(
        con,
        """SELECT scenario,metric,COUNT(*) AS n,MIN(a) AS first,MAX(b) AS last,SUM(hours) AS hours,
        bit_xor(hash(element,a,b)) AS fingerprint FROM observations WHERE selected GROUP BY scenario,metric""",
    )
    signatures = {
        r["scenario"]: tuple(
            sorted(
                (
                    s["metric"],
                    s["n"],
                    s["first"],
                    s["last"],
                    s["hours"],
                    s["fingerprint"],
                )
                for s in scopes
                if s["scenario"] == r["scenario"]
                and (s["metric"] in q.criteria or "critical" in q.criteria)
            )
        )
        for r in found
    }
    if len(set(signatures.values())) > 1:
        for r in found:
            r["comparable"] = False
            r["comparison_note"] = (
                "Recorded technical equipment/time scopes differ. Apply a shared subset before comparing."
            )
    for r in found:
        r["frontier"] = r["comparable"] and not any(
            other is not r
            and other["comparable"]
            and all(other[k] <= r[k] for k in q.criteria)
            and any(other[k] < r[k] for k in q.criteria)
            for other in found
        )
        r.update(
            x=r[q.criteria[0]],
            y=r[q.criteria[1]],
            z=r[q.criteria[2]] if len(q.criteria) > 2 else None,
        )
    labels = {
        "cost": "Redispatch cost (EUR)",
        "loading": "Loading intensity (pp·h)",
        "voltage": "Voltage intensity (p.u.·h)",
        "critical": "Critical study timestamps",
    }
    return [
        panel(
            "frontier",
            "Technical and economic Pareto frontier",
            found,
            "",
            labels[q.criteria[0]],
            labels[q.criteria[1]],
            criteria=q.criteria,
            **meta,
        )
    ]
