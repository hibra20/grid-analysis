"""Full-data weighted statistics and bounded chart geometry."""

from collections import defaultdict
import json
import math
from app.core.cache import TTLCache
from app.simulation.chart_data import GROUPS, panel, quote, rows

_COVERAGE_CACHE = TTLCache(max_entries=48, ttl_seconds=600, max_bytes=4*1024*1024)


def selected(con, q, hourly=False, limit=None):
    """The chosen observations. `limit`: keep only that many equipment items, those with the largest absolute value
    (voltage: the largest deviation from 1 p.u.), so an automatic selection stays drawable."""
    ranked = (
        " AND element IN (SELECT element FROM observations WHERE selected GROUP BY element ORDER BY "
        "MAX(ABS(value-CASE WHEN unit IN ('p.u.','pu','p.u') THEN 1 ELSE 0 END)) DESC NULLS LAST,element "
        f"LIMIT {int(limit)})"
        if limit
        else ""
    )
    con.execute(
        f"CREATE OR REPLACE TEMP VIEW chosen AS SELECT *,COALESCE({GROUPS[q.group_by]},'Unknown') AS label "
        f"FROM {'hourly' if hourly else 'observations'} WHERE selected{ranked}"
    )


def coverage(con, key=None):
    if key is None:
        return _coverage(con)
    return json.loads(_COVERAGE_CACHE.get_or_compute(key, lambda: json.dumps(_coverage(con)).encode()))


def _coverage(con):
    # Aggregate valid intervals per numeric series before attaching scenarios and names. Expanding
    # every expected series/time pair first builds a large outer join even for a small coverage result.
    # Expected counts come from the clock, so absent rows and explicit NULLs still count as missing.
    # Keep text run/scenario keys out of the raw-value join and aggregation. A shared
    # reference run is scanned once; its small per-series result can serve several owners.
    con.execute('CREATE OR REPLACE TEMP TABLE coverage_valid(run VARCHAR,sid BIGINT,hours DOUBLE)')
    for item in rows(con,'SELECT DISTINCT run FROM meta WHERE selected ORDER BY run'):
        run = quote(item['run'])
        con.execute(f'''INSERT INTO coverage_valid
            SELECT {run},r.series_id,SUM(i.hours) FROM (SELECT series_id,t,value FROM raw WHERE run={run}) r
            JOIN (SELECT * FROM clock_segments WHERE run={run}) i
                ON r.t BETWEEN i.first_t AND i.last_t AND (r.t-i.first_t)%i.step=0
            SEMI JOIN (SELECT DISTINCT sid FROM meta WHERE selected AND run={run}) m ON m.sid=r.series_id
            WHERE isfinite(r.value) GROUP BY r.series_id''')
    return rows(
        con,
        """WITH expected AS (
            SELECT run,COUNT(*) AS n,SUM(hours) AS hours FROM intervals GROUP BY run
        ) SELECT m.unit,m.metric,CAST(SUM(e.n) AS BIGINT) AS observations,
            SUM(e.hours) AS expected_element_hours,
            SUM(COALESCE(v.hours,0)) AS valid_element_hours,
            SUM(e.hours-COALESCE(v.hours,0)) AS missing_element_hours,
            COUNT(DISTINCT m.element) AS elements,COUNT(DISTINCT m.scenario) AS scenarios
        FROM meta m JOIN expected e ON e.run=m.run
        LEFT JOIN coverage_valid v ON v.run=m.run AND v.sid=m.sid
        WHERE m.selected GROUP BY m.unit,m.metric""",
    )


def quantiles(
    con,
    table="chosen",
    group="label,unit,metric",
    probabilities=(0, 0.05, 0.25, 0.5, 0.75, 0.95, 1),
):
    selections = ",".join(
        f"MIN(value) FILTER(WHERE cumulative>=total*{float(p)}) AS q{i}"
        for i, p in enumerate(probabilities)
    )
    return rows(
        con,
        f"""WITH mass AS(SELECT {group},value,SUM(hours) AS w FROM {table}
        WHERE value IS NOT NULL AND hours>0 GROUP BY {group},value), ordered AS(
        SELECT *,SUM(w) OVER(PARTITION BY {group} ORDER BY value) AS cumulative,
        SUM(w) OVER(PARTITION BY {group}) AS total FROM mass)
        SELECT {group},{selections},SUM(w) AS hours,SUM(value*w)/SUM(w) AS mean FROM ordered GROUP BY {group} ORDER BY {group}""",
    )


def distributions(con, q, ridge=False):
    selected(
        con, q, q.group_by in {"hour", "weekday", "month", "season", "day", "daytype"}
    )
    all_groups = quantiles(con)
    found = [
        r
        for unit in sorted({r["unit"] for r in all_groups})
        for r in [x for x in all_groups if x["unit"] == unit][: q.top]
    ]
    if not found:
        return []
    selected_groups = ",".join(
        "(" + ",".join(quote(r[k]) for k in ("label", "unit", "metric")) + ")"
        for r in found
    )
    con.execute(
        "CREATE TEMP TABLE density_values AS SELECT * FROM chosen WHERE (label,unit,metric) IN ("
        + selected_groups
        + ")"
    )
    for s in found:
        lo, hi, q1, q3 = s["q0"], s["q6"], s["q2"], s["q4"]
        span = hi - lo or max(abs(s["mean"]) * 0.01, 0.001)
        width = span / 512
        bins = rows(
            con,
            """SELECT floor((value-?)/?) AS bin,SUM(hours) AS w,SUM(value*hours)/SUM(hours) AS x FROM density_values
            WHERE label=? AND unit=? AND metric=? AND value IS NOT NULL GROUP BY bin""",
            (lo, width, s["label"], s["unit"], s["metric"]),
        )
        stats = rows(
            con,
            """SELECT SUM(hours*hours) AS w2,SUM(hours*pow(value-?,2))/SUM(hours) AS variance,
            MIN(value) FILTER(WHERE value>=?) AS whisker_low,MAX(value) FILTER(WHERE value<=?) AS whisker_high,
            COUNT(*) FILTER(WHERE value<? OR value>?) AS outlier_count,SUM(hours) FILTER(WHERE excess>0) AS violation_hours,CASE WHEN COUNT(DISTINCT element)=1 THEN MIN(element) END AS element,CASE WHEN COUNT(DISTINCT scenario)=1 THEN MIN(scenario) END AS scenario,MIN("lower") AS lower_limit,MAX("upper") AS upper_limit
            FROM density_values WHERE label=? AND unit=? AND metric=? AND value IS NOT NULL""",
            (
                s["mean"],
                q1 - 1.5 * (q3 - q1),
                q3 + 1.5 * (q3 - q1),
                q1 - 1.5 * (q3 - q1),
                q3 + 1.5 * (q3 - q1),
                s["label"],
                s["unit"],
                s["metric"],
            ),
        )[0]
        effective = s["hours"] ** 2 / stats["w2"] if stats["w2"] else 1
        bw = max(
            math.sqrt(stats["variance"] or 0)
            * max(effective, 1) ** (-0.2)
            * q.bandwidth,
            width * 0.5,
        )
        density = []
        for i in range(129):
            x = lo - 4 * bw + (span + 8 * bw) * i / 128
            y = sum(
                b["w"] * math.exp(-0.5 * ((x - b["x"]) / bw) ** 2) for b in bins
            ) / (s["hours"] * bw * math.sqrt(2 * math.pi))
            density.append([x, y])
        s.update(
            stats,
            density=density,
            bandwidth=bw,
            normalization=q.normalization,
            minimum=lo,
            maximum=hi,
            q1=q1,
            median=s["q3"],
            q3=q3,
        )
        s["outliers"] = [
            r["value"]
            for r in rows(
                con,
                """SELECT DISTINCT value FROM density_values WHERE label=? AND unit=? AND metric=?
            AND (value<? OR value>?) ORDER BY value LIMIT 200""",
                (
                    s["label"],
                    s["unit"],
                    s["metric"],
                    q1 - 1.5 * (q3 - q1),
                    q3 + 1.5 * (q3 - q1),
                ),
            )
        ]
    return [
        panel(
            "ridgeline" if ridge else "violin",
            "Weighted distribution",
            [r for r in found if r["unit"] == unit][: q.top],
            unit,
            "Value" if ridge else "Group",
            "Group" if ridge else unit,
            total_groups=sum(r["unit"] == unit for r in all_groups),
            estimated_density=True,
        )
        for unit in sorted({r["unit"] for r in found})
    ]


def histogram(con, q, table="chosen", ramp=False):
    if not ramp:
        selected(con, q)
    result = []
    for span in rows(
        con,
        f"SELECT unit,MIN(value) AS lo,MAX(value) AS hi FROM {table} WHERE value IS NOT NULL GROUP BY unit",
    ):
        width = (span["hi"] - span["lo"] or 1) / q.bins
        found = rows(
            con,
            f"""SELECT label,LEAST(?,CAST(floor((value-?)/?) AS INTEGER)) AS bin,SUM(hours) AS y,COUNT(*) AS count
            FROM {table} WHERE unit=? AND value IS NOT NULL GROUP BY label,bin ORDER BY label,bin""",
            (q.bins - 1, span["lo"], width, span["unit"]),
        )
        totals = {
            r["label"]: r["h"]
            for r in rows(
                con,
                f"SELECT label,SUM(hours) AS h FROM {table} WHERE unit=? AND value IS NOT NULL GROUP BY label",
                (span["unit"],),
            )
        }
        for r in found:
            r.update(
                x=span["lo"] + (r["bin"] + 0.5) * width,
                low=span["lo"] + r["bin"] * width,
                high=span["lo"] + (r["bin"] + 1) * width,
                percent=100 * r["y"] / totals[r["label"]],
                group=r["label"],
            )
        result.append(
            panel(
                "histogram",
                "Ramp rate" if ramp else "Time-weighted histogram",
                found,
                span["unit"],
                "Change per hour" if ramp else "Value",
                "Element-hours",
                width=width,
            )
        )
    return result


def duration(con, q):
    selected(con, q)
    panels = []
    for u in rows(con, "SELECT DISTINCT unit FROM chosen ORDER BY unit"):
        con.execute(
            """CREATE OR REPLACE TEMP VIEW duration_points AS WITH mass AS(
            SELECT label,value,SUM(hours) AS w FROM chosen WHERE value IS NOT NULL AND unit="""
            + quote(u["unit"])
            + """
            GROUP BY label,value) SELECT *,SUM(w) OVER(PARTITION BY label ORDER BY value DESC) AS duration,
            SUM(w) OVER(PARTITION BY label) AS total FROM mass"""
        )
        totals = rows(
            con,
            "SELECT label,MAX(total) AS hours,COUNT(*) AS n FROM duration_points GROUP BY label",
        )
        found = []
        for total in totals:
            if q.mode != "cumulative":
                highest = rows(
                    con,
                    "SELECT MAX(value) AS v FROM duration_points WHERE label=?",
                    (total["label"],),
                )[0]["v"]
                found.append(dict(x=0, y=highest, group=total["label"], hours=0))
            for r in rows(
                con,
                """SELECT *,row_number() OVER(ORDER BY value DESC) AS n FROM duration_points WHERE label=?
                QUALIFY n=1 OR n=? OR n%?=0 ORDER BY value DESC""",
                (total["label"], total["n"], max(1, math.ceil(total["n"] / 1500))),
            ):
                found.append(
                    dict(
                        x=r["value"]
                        if q.mode == "cumulative"
                        else 100 * r["duration"] / r["total"],
                        y=r["duration"] - r["w"]
                        if q.mode == "cumulative"
                        else r["value"],
                        group=r["label"],
                        hours=r["duration"],
                    )
                )
        panels.append(
            panel(
                "line",
                "Cumulative exceedance" if q.mode == "cumulative" else "Duration curve",
                found,
                u["unit"],
                "Threshold" if q.mode == "cumulative" else "Valid duration (%)",
                "Element-hours above threshold"
                if q.mode == "cumulative"
                else u["unit"],
                exact_totals=totals,
            )
        )
    return panels


def fan(con, q):
    selected(con, q, True)
    key = {
        "day": "strftime(to_timestamp(a),'%H')",
        "week": "strftime(to_timestamp(a),'%u %H')",
        "year": "strftime(to_timestamp(a),'%m-%d')",
    }[q.profile]
    con.execute(
        f"CREATE OR REPLACE TEMP VIEW profile_values AS SELECT *,{key} AS bucket FROM chosen"
    )
    probabilities = sorted(set([0, 25, 50, 75, 100, *q.percentiles]))
    found = quantiles(
        con,
        "profile_values",
        "label,unit,metric,bucket",
        [p / 100 for p in probabilities],
    )
    limits = {
        (r["label"], r["unit"], r["bucket"]): r
        for r in rows(
            con,
            'SELECT label,unit,bucket,MIN("lower") AS lower_limit,MAX("upper") AS upper_limit FROM profile_values GROUP BY label,unit,bucket',
        )
    }
    for r in found:
        r.update(limits[(r["label"], r["unit"], r["bucket"])])
        r["bands"] = [[p, r[f"q{i}"]] for i, p in enumerate(probabilities)]
    return [
        panel(
            "fan",
            f"Typical {q.profile} profile (UTC)",
            [r for r in found if r["unit"] == unit],
            unit,
            "UTC profile interval",
            unit,
        )
        for unit in sorted({r["unit"] for r in found})
    ]


def temporal(con, q):
    if q.kind == "calendar":
        selected(con, q, True)
        expressions = {
            "maximum": "MAX(value)",
            "intensity": "SUM(excess*hours)",
            "critical": "COUNT(DISTINCT CASE WHEN excess>0 THEN element END)",
            "quality": "100*SUM(CASE WHEN value IS NOT NULL THEN hours ELSE 0 END)/SUM(hours)",
            "default": "SUM(CASE WHEN excess>0 THEN hours ELSE 0 END)",
        }
        found = rows(
            con,
            f"""SELECT scenario AS scenario_id,scenario_name AS label,unit,strftime(to_timestamp(a),'%Y-%m-%d') AS day,
            {expressions.get(q.mode, expressions["default"])} AS y,SUM(hours) AS expected_hours,
            SUM(CASE WHEN value IS NOT NULL THEN hours ELSE 0 END) AS valid_hours
            FROM chosen GROUP BY scenario,scenario_name,unit,day ORDER BY day""",
        )
        for r in found:
            if not r["valid_hours"]:
                r["y"] = None
        panels = []
        for measurement in sorted({r["unit"] for r in found}):
            unit = (
                "%"
                if q.mode == "quality"
                else "count"
                if q.mode == "critical"
                else ("pp" if measurement == "%" else measurement) + "·h"
                if q.mode == "intensity"
                else measurement
                if q.mode == "maximum"
                else "Element-hours"
            )
            panels.append(
                panel(
                    "calendar",
                    "Calendar (UTC) · " + measurement,
                    [r for r in found if r["unit"] == measurement],
                    unit,
                    "Day",
                    unit,
                )
            )
        return panels
    selected(con, q)
    con.execute("""CREATE OR REPLACE TEMP VIEW episode_parts AS WITH marked AS(
        SELECT *,CASE WHEN value IS NULL THEN 'missing' WHEN excess<=0 OR excess IS NULL THEN 'within'
        WHEN value>"upper" THEN 'upper' ELSE 'lower' END AS side FROM chosen), lagged AS(
        SELECT *,lag(b) OVER w AS previous_end,lag(side) OVER w AS previous_side FROM marked
        WINDOW w AS(PARTITION BY scenario,element,metric,role ORDER BY t)), grouped AS(
        SELECT *,SUM(CASE WHEN previous_end=a AND previous_side=side THEN 0 ELSE 1 END)
        OVER(PARTITION BY scenario,element,metric,role ORDER BY t) AS episode FROM lagged)
        SELECT scenario,scenario_name,element,element_name,grid,kv,metric,unit,role,side,episode,
        MIN(a) AS start,MAX(b) AS stop,SUM(hours) AS hours,MAX(excess) AS peak,SUM(excess*hours) AS intensity FROM grouped GROUP BY ALL""")
    panels = []
    for unit in rows(con, "SELECT DISTINCT unit FROM episode_parts ORDER BY unit"):
        where = (
            "unit=? AND (side IN ('upper','lower')"
            + (" OR side='missing'" if q.kind == "timeline" else "")
            + ")"
        )
        total = rows(
            con,
            "SELECT COUNT(*) AS total_events,SUM(intensity) AS total_intensity,SUM(hours) AS total_hours FROM episode_parts WHERE "
            + where,
            (unit["unit"],),
        )[0]
        found = rows(
            con,
            "SELECT * FROM episode_parts WHERE "
            + where
            + " ORDER BY intensity DESC NULLS LAST,scenario,element,start LIMIT ?",
            (unit["unit"], q.top * 10),
        )
        if total["total_events"]:
            peak_unit = "pp" if unit["unit"] == "%" else unit["unit"]
            panels.append(
                panel(
                    "timeline" if q.kind == "timeline" else "episodes",
                    "Events and missing results"
                    if q.kind == "timeline"
                    else "Contiguous violations",
                    found,
                    peak_unit,
                    "UTC" if q.kind == "timeline" else "Duration (h)",
                    "Events"
                    if q.kind == "timeline"
                    else "Peak violation (" + peak_unit + ")",
                    **total,
                )
            )
    return panels


def ramps(con, q):
    selected(con, q)
    con.execute("""CREATE OR REPLACE TEMP VIEW ramp_values AS WITH previous AS(
        SELECT *,lag(value) OVER w AS previous,lag(t) OVER w AS previous_t,lag(b) OVER w AS previous_end FROM chosen
        WINDOW w AS(PARTITION BY scenario,element,metric,role ORDER BY t))
        SELECT label,CASE WHEN unit='%' THEN 'pp/h' ELSE unit||'/h' END AS unit,(value-previous)*3600.0/(t-previous_t) AS value,(t-previous_t)/3600.0 AS hours
        FROM previous WHERE value IS NOT NULL AND previous IS NOT NULL AND t>previous_t AND previous_end>=a""")
    return histogram(con, q, "ramp_values", True)


def reduce_geometry(found, limit=1500):
    grouped = defaultdict(list)
    for item in found:
        grouped[item.get("group", item.get("label", ""))].append(item)
    result = []
    for group in grouped.values():
        def condition(item):
            value = item['y']
            if value is None:
                return 'missing'
            lower,upper = item.get('lower_limit'),item.get('upper_limit')
            if upper is not None and value>upper:
                return 'upper'
            if lower is not None and value<lower:
                return 'lower'
            return 'within'
        boundaries = set()
        for index in range(1,len(group)):
            if condition(group[index-1]) != condition(group[index]):
                boundaries.update((index-1,index))
        stride = max(1, math.ceil(len(group) / limit))
        for offset in range(0, len(group), stride):
            chunk = group[offset : offset + stride]
            valid = [(i, r) for i, r in enumerate(chunk) if r["y"] is not None]
            kept = {0, len(chunk) - 1}
            kept.update(i-offset for i in range(offset,offset+len(chunk)) if i in boundaries)
            if valid:
                kept.update(
                    [
                        min(valid, key=lambda p: p[1]["y"])[0],
                        max(valid, key=lambda p: p[1]["y"])[0],
                    ]
                )
            missing = next((i for i, r in enumerate(chunk) if r["y"] is None), None)
            if missing is not None:
                kept.add(missing)
            result.extend(chunk[i] for i in sorted(kept))
    return result


def time_series(con, q):
    # Without chosen equipment or signals the chart shows the top N items instead of every item of the study.
    automatic = not q.elements and not q.sources
    total = rows(con, "SELECT COUNT(DISTINCT element) AS n FROM observations WHERE selected")[0]["n"] if automatic else 0
    selected(con, q, limit=q.top if automatic and total > q.top else None)
    if q.aggregation == "SUM" and any(
        r["unit"] not in {"MWh", "kWh", "Wh", "EUR", "€"}
        for r in rows(con, "SELECT DISTINCT unit FROM chosen")
    ):
        raise ValueError(
            "Summing requires already integrated additive quantities (MWh, kWh, EUR). Use weighted means for power, loading and voltage."
        )
    step = q.resolution if q.aggregation != "raw" else 1
    if q.aggregation != "raw":
        con.execute(f"""CREATE TEMP VIEW course_input AS SELECT o.* EXCLUDE(a,b,hours),
            GREATEST(o.a,k*{step}) AS a,LEAST(o.b,(k+1)*{step}) AS b,
            (LEAST(o.b,(k+1)*{step})-GREATEST(o.a,k*{step}))/3600.0 AS hours,o.hours AS original_hours,
            k*{step} AS bucket FROM chosen o,range(CAST(floor(o.a/{step}.0) AS BIGINT),CAST(ceil(o.b/{step}.0) AS BIGINT)) ticks(k)""")
    else:
        con.execute(
            "CREATE TEMP VIEW course_input AS SELECT *,hours AS original_hours,t AS bucket FROM chosen"
        )
    expression = {
        "raw": "arg_max(value,t)",
        "AVG": "SUM(value*hours)/SUM(CASE WHEN value IS NOT NULL THEN hours ELSE 0 END)",
        "MIN": "MIN(value)",
        "MAX": "MAX(value)",
        "SUM": "SUM(value*hours/original_hours)",
        "MINMAX": "MAX(value)",
    }[q.aggregation]
    name = GROUPS["equipment"]
    con.execute(f"""CREATE TEMP VIEW course_points AS SELECT ({name})||' · '||scenario_name||' · '||metric AS label,
        element,metric,unit,bucket AS x,{expression} AS y,MIN(value) AS low,MAX(value) AS high,
        MIN("lower") AS lower_limit,MAX("upper") AS upper_limit,SUM(hours) AS hours,MAX(b) AS stop
        FROM course_input GROUP BY ALL""")
    table = "course_points"
    if q.rolling:
        # Prefix integrals plus an ASOF boundary lookup give exact clipped trailing
        # interval weights without a quadratic rolling range join.
        con.execute(f"""CREATE TEMP TABLE rolling_prefix AS SELECT *,b-{q.rolling} AS window_start,
            SUM(CASE WHEN value IS NOT NULL THEN value*hours ELSE 0 END) OVER w AS integral,
            SUM(CASE WHEN value IS NOT NULL THEN hours ELSE 0 END) OVER w AS weight FROM chosen
            WINDOW w AS(PARTITION BY run,element,metric,scenario ORDER BY a ROWS UNBOUNDED PRECEDING)""")
        con.execute("""CREATE TEMP VIEW rolling_courses AS SELECT x.*,
            CASE WHEN x.value IS NULL THEN NULL ELSE
            (x.integral-COALESCE(p.integral-COALESCE(p.value,0)*p.hours+
                COALESCE(p.value,0)*GREATEST(0,LEAST(p.b,x.window_start)-p.a)/3600.0,0)) /
            NULLIF(x.weight-COALESCE(p.weight-CASE WHEN p.value IS NOT NULL THEN p.hours-
                GREATEST(0,LEAST(p.b,x.window_start)-p.a)/3600.0 ELSE 0 END,0),0) END AS smooth
            FROM rolling_prefix x ASOF LEFT JOIN rolling_prefix p ON x.run=p.run AND x.element=p.element
            AND x.metric=p.metric AND x.scenario=p.scenario AND x.window_start>=p.a""")
        con.execute(f"""CREATE TEMP VIEW combined_courses AS SELECT * FROM course_points UNION ALL
            SELECT ({name})||' · '||scenario_name||' · '||metric||' · rolling' AS label,
            element,metric,unit,t AS x,smooth AS y,smooth AS low,smooth AS high,
            "lower" AS lower_limit,"upper" AS upper_limit,hours,b AS stop FROM rolling_courses""")
        table = "combined_courses"
    # Null markers prevent a line from visually bridging a disjoint study interval.
    con.execute(f"""CREATE TEMP VIEW marked_courses AS WITH lagged AS(SELECT *,lag(stop) OVER(
        PARTITION BY label,unit ORDER BY x) AS previous_end FROM {table})
        SELECT * EXCLUDE(previous_end) FROM lagged UNION ALL
        SELECT label,element,metric,unit,previous_end AS x,NULL AS y,NULL AS low,NULL AS high,
        lower_limit,upper_limit,0 AS hours,previous_end AS stop FROM lagged WHERE previous_end<x""")
    # Each line keeps at most 750 time classes of up to four points; many lines share one point budget so the
    # response stays small (about 20,000 classes in total, never fewer than 60 per line).
    lines = rows(con, "SELECT COUNT(DISTINCT label||'|'||unit) AS n FROM marked_courses")[0]["n"] or 1
    classes = max(60, min(750, 20000 // lines))
    con.execute(f"""CREATE TEMP VIEW reduced_courses AS WITH numbered AS(SELECT *,
        row_number() OVER(PARTITION BY label,unit ORDER BY x) AS n,COUNT(*) OVER(PARTITION BY label,unit) AS total FROM marked_courses),
        bucketed AS(SELECT *,CAST(floor((n-1)/greatest(1,ceil(total/{classes}.0))) AS BIGINT) AS bin FROM numbered),ranked AS(
        SELECT *,row_number() OVER(PARTITION BY label,unit,bin ORDER BY y ASC NULLS LAST) AS low_rank,
        row_number() OVER(PARTITION BY label,unit,bin ORDER BY y DESC NULLS LAST) AS high_rank,
        row_number() OVER(PARTITION BY label,unit,bin ORDER BY CASE WHEN y IS NULL THEN 0 ELSE 1 END,n) AS missing_rank,
        MIN(n) OVER(PARTITION BY label,unit,bin) AS first_n,MAX(n) OVER(PARTITION BY label,unit,bin) AS last_n FROM bucketed)
        SELECT label,element,metric,unit,x,y,low,high,lower_limit,upper_limit,hours FROM ranked
        WHERE n=first_n OR n=last_n OR low_rank=1 OR high_rank=1 OR (missing_rank=1 AND y IS NULL) ORDER BY label,x""")
    found = rows(con, "SELECT * FROM reduced_courses")
    totals = {
        r["unit"]: r["n"]
        for r in rows(
            con, "SELECT unit,COUNT(*) AS n FROM marked_courses GROUP BY unit"
        )
    }
    return [
        panel(
            "line",
            "Time series (UTC)",
            [r for r in found if r["unit"] == unit],
            unit,
            "UTC",
            unit,
            time_axis=True,
            full_points=totals[unit],
            display_points=sum(r["unit"] == unit for r in found),
            note=f"The {q.top} of {total} equipment items with the largest absolute values are shown. Select equipment to choose others."
            if automatic and total > q.top
            else None,
        )
        for unit in sorted(totals)
    ]
