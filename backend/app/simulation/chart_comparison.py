"""Coincident comparisons and correlations; display reductions never define the metrics."""

from collections import defaultdict
import bisect
import json
import math
from app.simulation.chart_data import panel, rows
from app.simulation.store import outage_key


def weighted_tau(points):
    """Weighted Kendall tau-b in O(n log n), with pair-product duration weights and explicit ties."""
    ys = sorted({y for x, y, w in points})
    tree = [0.0] * (len(ys) + 1)

    def add(index, weight):
        while index < len(tree):
            tree[index] += weight
            index += index & -index

    def prefix(index):
        total = 0.0
        while index:
            total += tree[index]
            index -= index & -index
        return total

    grouped = defaultdict(list)
    by_y = defaultdict(list)
    total = sum(w for x, y, w in points)
    pairs = (total * total - sum(w * w for x, y, w in points)) / 2
    for x, y, w in points:
        grouped[x].append((y, w))
        by_y[y].append(w)
    ties_x = sum(
        (sum(w for y, w in g) ** 2 - sum(w * w for y, w in g)) / 2
        for g in grouped.values()
    )
    ties_y = sum((sum(g) ** 2 - sum(w * w for w in g)) / 2 for g in by_y.values())
    seen = numerator = 0.0
    for x in sorted(grouped):
        for y, w in grouped[x]:
            index = bisect.bisect_left(ys, y) + 1
            numerator += w * (prefix(index - 1) - (seen - prefix(index)))
        for y, w in grouped[x]:
            add(bisect.bisect_left(ys, y) + 1, w)
            seen += w
    denominator = math.sqrt(max(0, pairs - ties_x) * max(0, pairs - ties_y))
    return numerator / denominator if denominator else None


def coefficient(con, method, table="xy"):
    if method == "spearman":
        con.execute(f"""CREATE OR REPLACE TEMP VIEW ranked_xy AS WITH mx AS(SELECT x,SUM(hours) AS w FROM {table} GROUP BY x),
            my AS(SELECT y,SUM(hours) AS w FROM {table} GROUP BY y),rx AS(
            SELECT x,SUM(w) OVER(ORDER BY x)-w/2 AS rank FROM mx),ry AS(
            SELECT y,SUM(w) OVER(ORDER BY y)-w/2 AS rank FROM my)
            SELECT rx.rank AS x,ry.rank AS y,p.hours FROM {table} p JOIN rx USING(x) JOIN ry USING(y)""")
        table = "ranked_xy"
    if method == "kendall":
        return weighted_tau(
            [
                (r["x"], r["y"], r["w"])
                for r in rows(
                    con, f"SELECT x,y,SUM(hours) AS w FROM {table} GROUP BY x,y"
                )
            ]
        )
    r = rows(
        con,
        f"""WITH moments AS(SELECT SUM(hours) AS w,SUM(hours*x)/SUM(hours) AS mx,
        SUM(hours*y)/SUM(hours) AS my FROM {table}) SELECT
        SUM(hours*(x-mx)*(y-my))/NULLIF(sqrt(SUM(hours*pow(x-mx,2))*SUM(hours*pow(y-my,2))),0) AS r
        FROM {table},moments""",
    )[0]["r"]
    return r


def correlations(con, q):
    con.execute("""CREATE OR REPLACE TEMP VIEW source_values AS SELECT DISTINCT run,sid,t,a,b,value,unit,metric,
        element_name,source_index FROM observations WHERE source_index>=0""")
    sources = rows(
        con,
        "SELECT DISTINCT source_index,element_name,metric,unit FROM source_values ORDER BY source_index",
    )
    if len(sources) < 2:
        return [
            panel(
                "scatter",
                "Correlation",
                [],
                "",
                "Choose at least two comparable sources",
                "",
            )
        ]
    pairs = (
        [(a, b) for a in range(len(sources)) for b in range(len(sources))]
        if q.kind == "matrix"
        else [(0, 1)]
    )
    matrix = []
    result = []
    for i, j in pairs:
        con.execute(f"""CREATE OR REPLACE TEMP VIEW xy AS SELECT x.value AS x,y.value AS y,
            (LEAST(x.b,y.b)-GREATEST(x.a,y.a))/3600.0 AS hours,x.t
            FROM source_values x JOIN source_values y ON x.t=y.t
            WHERE x.source_index={i} AND y.source_index={j} AND x.value IS NOT NULL AND y.value IS NOT NULL
            AND LEAST(x.b,y.b)>GREATEST(x.a,y.a)""")
        summary = rows(
            con,
            """SELECT COUNT(*) AS pairs,SUM(hours) AS hours,MIN(x) AS xmin,MAX(x) AS xmax,
            MIN(y) AS ymin,MAX(y) AS ymax FROM xy""",
        )[0]
        r = coefficient(con, q.method) if summary["pairs"] > 1 else None
        if q.kind == "matrix":
            matrix.append(
                dict(
                    x=sources[i]["element_name"] + " · " + sources[i]["metric"],
                    y=sources[j]["element_name"] + " · " + sources[j]["metric"],
                    value=r,
                    hours=summary["hours"],
                    pairs=summary["pairs"],
                )
            )
            continue
        regression = rows(
            con,
            """WITH mean AS(SELECT SUM(x*hours)/SUM(hours) AS mx,SUM(y*hours)/SUM(hours) AS my FROM xy),
            slope AS(SELECT mx,my,SUM(hours*(x-mx)*(y-my))/NULLIF(SUM(hours*pow(x-mx,2)),0) AS m FROM xy,mean GROUP BY mx,my)
            SELECT m AS slope,my-m*mx AS intercept FROM slope""",
        )
        if q.mode == "hexbin" and summary["pairs"]:
            result = hexagons(con, q, "xy", summary)
        else:
            result = rows(
                con,
                """SELECT *,row_number() OVER(ORDER BY t) AS n FROM xy
                QUALIFY n%?=0 ORDER BY t""",
                (max(1, math.ceil(summary["pairs"] / 5000)),),
            )
            if len(sources) > 2:
                color = {
                    r["t"]: r["value"]
                    for r in rows(
                        con, "SELECT t,value FROM source_values WHERE source_index=2"
                    )
                }
                for item in result:
                    item["z"] = color.get(item["t"])
        return [
            panel(
                "hexbin" if q.mode == "hexbin" else "scatter",
                "Coincident correlation",
                result,
                "",
                f"{sources[0]['element_name']} · {sources[0]['metric']} ({sources[0]['unit']})",
                f"{sources[1]['element_name']} · {sources[1]['metric']} ({sources[1]['unit']})",
                correlation=r,
                method=q.method,
                regression=regression[0] if regression else None,
                **summary,
            )
        ]
    return [
        panel("matrix", "Correlation matrix", matrix, "r", "Measurement", "Measurement")
    ]


def hexagons(con, q, table, summary):
    # Round axial coordinates in a normalized hexagonal lattice, then repair the
    # largest cube-coordinate error. This assigns each pair to its nearest hexagon.
    sx = (summary["xmax"] - summary["xmin"] or 1) / q.bins
    sy = (summary["ymax"] - summary["ymin"] or 1) / q.bins
    found = rows(
        con,
        f"""WITH axial AS(SELECT *,((x-{summary["xmin"]})/{sx}/sqrt(3.0)-(y-{summary["ymin"]})/{sy}/3) AS aq,
        (y-{summary["ymin"]})/{sy}*2/3 AS ar FROM {table}),cube AS(
        SELECT *,round(aq) AS rq,round(ar) AS rr,round(-aq-ar) AS rs FROM axial),fixed AS(
        SELECT *,CASE WHEN abs(rq-aq)>abs(rr-ar) AND abs(rq-aq)>abs(rs+aq+ar) THEN -rr-rs ELSE rq END AS hq,
        CASE WHEN abs(rr-ar)>=abs(rq-aq) AND abs(rr-ar)>abs(rs+aq+ar) THEN -rq-rs ELSE rr END AS hr FROM cube)
        SELECT hq,hr,SUM(hours) AS hours,COUNT(*) AS count FROM fixed GROUP BY hq,hr""",
    )
    for r in found:
        r.update(
            x=summary["xmin"] + sx * math.sqrt(3) * (r["hq"] + r["hr"] / 2),
            y=summary["ymin"] + sy * 1.5 * r["hr"],
        )
    return found


def quadrant(con, q):
    con.execute("""CREATE TEMP TABLE quadrant_pairs AS SELECT ref AS x,value AS y,element,element_name,scenario,t,metric,unit,
        "lower" AS lower_limit,"upper" AS upper_limit,
        CASE WHEN ref_excess IS NULL OR excess IS NULL THEN 'unknown' WHEN ref_excess>0 AND excess>0 THEN 'persistent' WHEN ref_excess>0 THEN 'resolved'
        WHEN excess>0 THEN 'new' WHEN excess>ref_excess THEN 'worsening' ELSE 'within' END AS classification,
        CASE WHEN excess>ref_excess THEN 'worsening' WHEN excess<ref_excess THEN 'relief' ELSE 'unchanged' END AS change,
        pair_seconds/3600.0 AS hours FROM paired WHERE selected AND ref IS NOT NULL AND value IS NOT NULL AND pair_seconds>0""")
    panels = []
    for u in rows(con, "SELECT DISTINCT unit FROM quadrant_pairs ORDER BY unit"):
        con.execute(
            "CREATE OR REPLACE TEMP VIEW quadrant_unit AS SELECT * FROM quadrant_pairs WHERE unit="
            + "'"
            + u["unit"].replace("'", "''")
            + "'"
        )
        summary = rows(
            con,
            "SELECT COUNT(*) AS full_pairs,MIN(x) AS xmin,MAX(x) AS xmax,MIN(y) AS ymin,MAX(y) AS ymax FROM quadrant_unit",
        )[0]
        counts = {
            r["classification"]: r["hours"]
            for r in rows(
                con,
                "SELECT classification,SUM(hours) AS hours FROM quadrant_unit GROUP BY classification",
            )
        }
        if q.mode == "hexbin":
            found = hexagons(con, q, "quadrant_unit", summary)
        else:
            found = rows(
                con,
                "SELECT *,row_number() OVER(ORDER BY scenario,element,t) AS n FROM quadrant_unit QUALIFY n%?=0",
                (max(1, math.ceil(summary["full_pairs"] / 5000)),),
            )
        limits = rows(
            con, "SELECT DISTINCT lower_limit,upper_limit FROM quadrant_unit LIMIT 100"
        )
        panels.append(
            panel(
                "quadrant",
                "REF and planning at identical times",
                found,
                u["unit"],
                f"REF ({u['unit']})",
                f"Planning ({u['unit']})",
                density=q.mode == "hexbin",
                limits=limits,
                classification_hours=counts,
                **summary,
            )
        )
    return panels


def equipment(con, q):
    expression = {
        "default": "MAX(value)",
        "maximum": "MAX(value)",
        "minimum": "MIN(value)",
        "range": "MAX(value)",
        "delta": "arg_max(value-ref,abs(value-ref))",
        "relief": "CASE WHEN COUNT(value-ref)>0 THEN LEAST(0,MIN(value-ref)) END",
        "worsening": "CASE WHEN COUNT(value-ref)>0 THEN GREATEST(0,MAX(value-ref)) END",
        "reserve": 'MIN(CASE WHEN metric=\'loading\' THEN "upper"-value ELSE LEAST(value-"lower","upper"-value) END)',
        "undervoltage": 'CASE WHEN COUNT("lower"-value)>0 THEN GREATEST(0,MAX("lower"-value)) END',
        "overvoltage": 'CASE WHEN COUNT(value-"upper")>0 THEN GREATEST(0,MAX(value-"upper")) END',
    }.get(q.mode, "MAX(value)")
    found = rows(
        con,
        f"""SELECT scenario,scenario_name AS "group",element,element_name AS label,metric,unit,
        {expression} AS y,MIN(value) AS low,MAX(value) AS high,MIN("lower") AS lower_limit,MAX("upper") AS upper_limit,
        SUM(hours) FILTER(WHERE value IS NOT NULL) AS valid_hours,
        SUM(pair_seconds/3600.0) FILTER(WHERE value IS NOT NULL AND ref IS NOT NULL) AS pair_hours,
        SUM(excess*hours) AS intensity FROM paired WHERE selected GROUP BY ALL ORDER BY abs(y) DESC NULLS LAST""",
    )
    return [
        panel(
            "range" if q.mode == "range" else "bars",
            "Coincident Δ against REF"
            if q.mode in {"delta", "relief", "worsening"}
            else "Thermal reserve"
            if q.mode == "reserve" and q.kind == "loading"
            else "Voltage analysis"
            if q.kind == "voltage"
            else "Loading analysis",
            [r for r in found if r["unit"] == unit][: q.top],
            "pp"
            if q.kind == "loading"
            and q.mode in {"delta", "relief", "worsening", "reserve"}
            else unit,
            "Equipment",
            "Value",
            total_equipment=len({r["element"] for r in found}),
        )
        for unit in sorted({r["unit"] for r in found})
    ]


def lodf(store, con, q, context):
    import pyarrow as pa
    from app.simulation.chart_data import register

    con.execute(
        "CREATE TEMP TABLE lodf_metadata(scenario VARCHAR,scenario_name VARCHAR,element VARCHAR,lodf DOUBLE)"
    )
    batch = []
    total = 0
    for scenario in context["scenarios"]:
        key = outage_key(json.loads(scenario["outages"]))
        for element, value in store.db.execute(
            "SELECT element_id,lodf FROM pf_lodf WHERE outage_key=?", (key,)
        ):
            if (
                context["allowed"] is not None
                and element not in context["allowed"]
                or value is None
                or not math.isfinite(value)
            ):
                continue
            batch.append(
                dict(
                    scenario=scenario["id"],
                    scenario_name=scenario["name"],
                    element=element,
                    lodf=value,
                )
            )
            total += 1
            if len(batch) >= 16384:
                register(
                    con,
                    "lodf_batch",
                    batch,
                    [
                        ("scenario", pa.string()),
                        ("scenario_name", pa.string()),
                        ("element", pa.string()),
                        ("lodf", pa.float64()),
                    ],
                )
                con.execute("INSERT INTO lodf_metadata SELECT * FROM lodf_batch")
                batch.clear()
    if batch:
        register(
            con,
            "lodf_batch",
            batch,
            [
                ("scenario", pa.string()),
                ("scenario_name", pa.string()),
                ("element", pa.string()),
                ("lodf", pa.float64()),
            ],
        )
        con.execute("INSERT INTO lodf_metadata SELECT * FROM lodf_batch")
    rank = "abs(l.lodf)" if q.mode == "bars" else "abs(c.delta)"
    found = rows(
        con,
        f"""WITH changes AS(SELECT scenario,element,MIN(element_name) AS name,
        arg_max(value-ref,abs(value-ref)) AS delta FROM paired WHERE selected AND value IS NOT NULL AND ref IS NOT NULL GROUP BY scenario,element)
        SELECT l.lodf AS x,{"l.lodf" if q.mode == "bars" else "c.delta"} AS y,COALESCE(c.name,l.element) AS label,
        l.scenario,l.scenario_name AS "group",l.element FROM lodf_metadata l LEFT JOIN changes c USING(scenario,element)
        {"WHERE c.delta IS NOT NULL" if q.mode != "bars" else ""}
        QUALIFY row_number() OVER(PARTITION BY l.scenario ORDER BY {rank} DESC NULLS LAST,l.element)<=?""",
        (q.top,),
    )
    return [
        panel(
            "bars" if q.mode == "bars" else "scatter",
            "LODF and coincident loading change",
            found,
            "",
            "LODF",
            "LODF" if q.mode == "bars" else "Δ loading (pp)",
            total_equipment=total,
        )
    ]


# Every cell of one sweep with the value of the same element and contingency in the reference sweep. The reference
# column (rc) is found by the index gl_columns_element (gridlens_store.INDEXES).
N1_COMPARISON_SQL = """SELECT v.*,c.element_id,c.name,c.unit,ct.name AS contingency_name,n.lower,n.upper,r.value AS reference_value
    FROM gl_values v JOIN gl_columns c ON c.result_id=v.result_id AND c.column_id=v.column_id
    JOIN gl_contingencies ct ON ct.result_id=v.result_id AND ct.id=v.contingency_id
    LEFT JOIN gl_n1_columns n ON n.result_id=v.result_id AND n.column_id=v.column_id
    LEFT JOIN gl_columns rc ON rc.result_id=? AND rc.element_id=c.element_id AND rc.metric=c.metric
    LEFT JOIN gl_values r ON r.result_id=rc.result_id AND r.column_id=rc.column_id AND r.contingency_id=v.contingency_id AND r.t=v.t
    WHERE v.result_id=? AND c.metric=?"""


def contingency(store, con, q, context):
    import pyarrow as pa
    from app.simulation.chart_data import register, quote

    con.execute(
        "CREATE TEMP TABLE native_cells(scenario VARCHAR,scenario_name VARCHAR,contingency VARCHAR,contingency_name VARCHAR,element VARCHAR,element_name VARCHAR,unit VARCHAR,t BIGINT,value DOUBLE,ref DOUBLE,excess DOUBLE,hours DOUBLE)"
    )
    metric = "voltage" if q.metric == "voltage" else "loading"
    schema = (
        [
            (k, pa.string())
            for k in (
                "scenario",
                "scenario_name",
                "contingency",
                "contingency_name",
                "element",
                "element_name",
                "unit",
            )
        ]
        + [("t", pa.int64())]
        + [(k, pa.float64()) for k in ("value", "ref", "excess", "hours")]
    )
    inferred = False
    for scenario in context["scenarios"]:
        assessment, _, case = scenario["id"].rpartition("-")
        result = store.db.execute(
            "SELECT id,metadata FROM gl_results WHERE assessment_id=? AND case_id=? AND kind=?",
            (assessment, case, q.n1_kind),
        ).fetchone()
        if not result:
            continue
        reference = store.db.execute(
            "SELECT id FROM gl_results WHERE assessment_id=? AND case_id=? AND kind='n-1'",
            (assessment, case),
        ).fetchone()
        stamps = [
            r[0]
            for r in store.db.execute(
                "SELECT t FROM gl_times WHERE result_id=? ORDER BY t", (result["id"],)
            )
        ]
        metadata = json.loads(result["metadata"])
        explicit = metadata.get("step_seconds") or metadata.get(
            "sample_interval_seconds"
        )
        step = (
            explicit
            if isinstance(explicit, (int, float)) and explicit > 0
            else min((b - a for a, b in zip(stamps, stamps[1:]) if b > a), default=0)
        )
        inferred = inferred or not explicit
        clock = {
            t: min(stamps[i + 1], t + step) if i + 1 < len(stamps) else t + step
            for i, t in enumerate(stamps)
        }
        batch = []
        for r in store.db.execute(
            N1_COMPARISON_SQL,
            (reference[0] if reference else None, result["id"], metric),
        ):
            if (
                context["allowed"] is not None
                and r["element_id"] not in context["allowed"]
            ):
                continue
            if q.equipment == "line" and r["element_id"] not in context.get(
                "equipment_ids", set()
            ):
                continue
            a = max(r["t"], q.start) if q.start is not None else r["t"]
            b = (
                min(clock.get(r["t"], r["t"]), q.end + 1)
                if q.end is not None
                else clock.get(r["t"], r["t"])
            )
            if q.start is not None and b <= q.start or q.end is not None and a > q.end:
                continue
            lower, upper = r["lower"], r["upper"]
            if metric == "loading":
                upper = q.loading_limit
            elif r["unit"] in ("pu", "p.u.", "p.u"):
                lower, upper = q.voltage_lower, q.voltage_upper
            value = (
                r["value"]
                if r["value"] is not None
                and math.isfinite(r["value"])
                and r["state"] == "value"
                else None
            )
            excess = (
                max(
                    0,
                    lower - value if lower is not None else 0,
                    value - upper if upper is not None else 0,
                )
                if value is not None and (lower is not None or upper is not None)
                else None
            )
            batch.append(
                dict(
                    zip(
                        [k for k, _ in schema],
                        (
                            scenario["id"],
                            scenario["name"],
                            r["contingency_id"],
                            r["contingency_name"],
                            r["element_id"],
                            r["name"],
                            r["unit"],
                            a,
                            value,
                            r["reference_value"],
                            excess,
                            (b - a) / 3600 if b > a else None,
                        ),
                    )
                )
            )
            if len(batch) >= 16384:
                register(con, "native_batch", batch, schema)
                con.execute("INSERT INTO native_cells SELECT * FROM native_batch")
                batch.clear()
        if batch:
            register(con, "native_batch", batch, schema)
            con.execute("INSERT INTO native_cells SELECT * FROM native_batch")
    expression = {
        "minimum": "MIN(value)",
        "delta": "arg_max(value-ref,abs(value-ref))",
        "duration": "CASE WHEN COUNT(hours)=COUNT(*) AND COUNT(excess)=COUNT(*) THEN SUM(CASE WHEN excess>0 THEN hours ELSE 0 END) END",
        "intensity": "CASE WHEN COUNT(hours)=COUNT(*) AND COUNT(excess)=COUNT(*) THEN SUM(excess*hours) END",
        "verdict": "CASE WHEN MAX(excess)>0 THEN 1 WHEN COUNT(excess)=COUNT(*) THEN 0 END",
    }.get(q.mode, "MAX(value)")
    con.execute(f"""CREATE TEMP TABLE native_summary AS SELECT scenario,scenario_name,contingency,contingency_name,element,element_name,unit,
        {expression} AS value,MAX(excess) AS severity,COUNT(*) AS observations,COUNT(value) AS valid_observations,
        COUNT(*)-COUNT(ref) AS missing_reference FROM native_cells GROUP BY ALL""")
    if q.kind == "pareto":
        column = (
            "COUNT(*)"
            if q.mode == "events"
            else "SUM(CASE WHEN excess>0 THEN hours ELSE 0 END)"
            if q.mode == "hours"
            else "SUM(excess*hours)"
        )
        if q.mode == "events":
            found = rows(
                con,
                """WITH ordered AS(SELECT *,lag(t+hours*3600) OVER(PARTITION BY scenario,contingency,element ORDER BY t) AS previous_end
                FROM native_cells WHERE excess>0),counts AS(SELECT *,CASE WHEN previous_end=t THEN 0 ELSE 1 END AS new_event FROM ordered)
                SELECT contingency_name AS label,unit,CASE WHEN COUNT(hours)=COUNT(*) THEN SUM(new_event) END AS y
                FROM counts GROUP BY label,unit ORDER BY y DESC""",
            )
        else:
            found = rows(
                con,
                f"SELECT contingency_name AS label,unit,{column} AS y FROM native_cells WHERE excess>0 GROUP BY label,unit ORDER BY y DESC",
            )
        found = [r for r in found if r["y"] is not None]
        panels = []
        for unit in sorted({r["unit"] for r in found}):
            entries = [r for r in found if r["unit"] == unit]
            total = sum(r["y"] or 0 for r in entries)
            cumulative = 0
            for r in entries:
                cumulative += r["y"] or 0
                r["cumulative"] = 100 * cumulative / total if total else 0
            visible = entries[: q.top]
            if len(entries) > q.top:
                visible.append(
                    dict(
                        label="Other contingencies",
                        y=sum(r["y"] or 0 for r in entries[q.top :]),
                        cumulative=100,
                    )
                )
            panels.append(
                panel(
                    "pareto",
                    "Native contingency contributions",
                    visible,
                    "Contiguous study events"
                    if q.mode == "events"
                    else "Study element-hours"
                    if q.mode == "hours"
                    else ("pp" if unit == "%" else unit) + "·study h",
                    "Contingency",
                    "Contribution",
                    total=total,
                )
            )
        return panels
    panels = []
    for u in rows(con, "SELECT DISTINCT unit FROM native_summary ORDER BY unit"):
        con.execute(
            "CREATE OR REPLACE TEMP VIEW unit_native AS SELECT * FROM native_summary WHERE unit="
            + quote(u["unit"])
        )
        full = rows(
            con,
            "SELECT COUNT(*) AS total_cells,COUNT(DISTINCT element) AS total_equipment,COUNT(DISTINCT contingency) AS total_contingencies FROM unit_native",
        )[0]
        # Rank axes only after all complete-data cell statistics have been calculated.
        found = rows(
            con,
            """WITH elements AS(SELECT element FROM unit_native GROUP BY element ORDER BY MAX(severity) DESC NULLS LAST,element LIMIT ?),
            contingencies AS(SELECT contingency FROM unit_native GROUP BY contingency ORDER BY MAX(severity) DESC NULLS LAST,contingency LIMIT ?)
            SELECT *,scenario_name||' · '||contingency_name AS x,element_name AS y FROM unit_native WHERE element IN (SELECT * FROM elements)
            AND contingency IN (SELECT * FROM contingencies) ORDER BY scenario,contingency,element""",
            (q.top, q.top),
        )
        unit = (
            "Study element-hours"
            if q.mode == "duration"
            else ("pp" if u["unit"] == "%" else u["unit"]) + "·study h"
            if q.mode == "intensity"
            else "0 = within, 1 = violation"
            if q.mode == "verdict"
            else "pp"
            if q.mode == "delta" and metric == "loading"
            else u["unit"]
        )
        panels.append(
            panel(
                "matrix",
                "Recorded contingency impacts",
                found,
                unit,
                "Contingency",
                "Equipment",
                sparse=True,
                **full,
                note="Unrecorded cells are unknown. Study hours are not actual operating hours."
                + (
                    " Duration uses the shortest recorded step where native interval metadata is absent; isolated timestamps have no known duration."
                    if inferred
                    else ""
                ),
            )
        )
    return panels
