"""Bounded analytical views over complete local result files.

Raw Parquet stays in place. DuckDB scans the chosen columns and spills temporary work to
a private directory. Returned plot points may be reduced; statistics use the full views.
"""

from contextlib import contextmanager
from pathlib import Path
import json
import math
import tempfile
import hashlib

from pydantic import BaseModel, ConfigDict, Field
from app.analysis import metadata
from app.simulation import across, data, grids, network, redispatch_signals, values
from app.simulation.store import database_revision


# PowerFactory classes of each equipment kind the charts and the catalog can select.
EQUIPMENT_CLASSES = {
    "line": ("ElmLne",),
    "transformer": ("ElmTr2", "ElmTr3"),
    "branch": ("ElmLne", "ElmTr2", "ElmTr3"),
    "bus": ("ElmTerm",),
    "generator": ("ElmSym", "ElmGenstat", "ElmPvsys"),
    "load": ("ElmLod", "ElmLodlv", "ElmLodmv", "ElmLodlvp"),
    "external": ("ElmXnet",),
}
EQUIPMENT_PATTERN = "^(all|line|transformer|bus|generator|load|external)$"


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component_id: str = Field(max_length=4096)
    metric: str = Field(max_length=100)


class ChartQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(max_length=40)
    mode: str = Field("default", max_length=40)
    analysis: str | None = Field(None, max_length=200)
    sources: list[Source] = Field(default_factory=list, max_length=32)
    scenarios: list[str] = Field(default_factory=list, max_length=200)
    excluded_scenarios: list[str] = Field(default_factory=list, max_length=200)
    elements: list[str] = Field(default_factory=list, max_length=30000)
    equipment: str = Field("all", pattern=EQUIPMENT_PATTERN)
    grid: str | None = Field(None, max_length=500)
    kv: float | None = None
    global_grid: str | None = Field(None, max_length=500)
    global_kv: float | None = None
    excluded_grids: list[str] = Field(default_factory=list, max_length=1000)
    excluded_kvs: list[float] = Field(default_factory=list, max_length=1000)
    start: int | None = None
    end: int | None = None
    metric: str = Field(
        "loading",
        pattern="^(loading|voltage|active_power|reactive_power|current|apparent_power|cost|energy|quality)$",
    )
    group_by: str = Field(
        "equipment",
        pattern="^(equipment|grid|voltage|scenario|state|hour|weekday|month|season|daytype|contingency|plant|day)$",
    )
    profile: str = Field("day", pattern="^(day|week|year)$")
    threshold: float | None = Field(None, allow_inf_nan=False)
    lower: float | None = Field(None, allow_inf_nan=False)
    upper: float | None = Field(None, allow_inf_nan=False)
    voltage_lower: float = Field(0.9, gt=0, lt=10)
    voltage_upper: float = Field(1.1, gt=0, lt=10)
    loading_limit: float = Field(100, gt=0, le=10000)
    criteria: list[str] = Field(
        default_factory=lambda: ["cost", "loading", "voltage"],
        min_length=2,
        max_length=4,
    )
    bins: int = Field(40, ge=5, le=200)
    bandwidth: float = Field(1, ge=0.1, le=5)
    normalization: str = Field("area", pattern="^(area|peak|hours)$")
    percentiles: list[float] = Field(
        default_factory=lambda: [5, 25, 50, 75, 95], min_length=1, max_length=9
    )
    method: str = Field("pearson", pattern="^(pearson|spearman|kendall)$")
    aggregation: str = Field("raw", pattern="^(raw|AVG|MIN|MAX|SUM|MINMAX)$")
    resolution: int = Field(3600, ge=1, le=366 * 86400)
    rolling: int = Field(0, ge=0, le=366 * 86400)
    top: int = Field(20, ge=1, le=100)
    n1_kind: str = Field("(n-1)'", pattern="^(n-1|\\(n-1\\)')$")


def rows(connection, sql, params=()):
    cursor = connection.execute(sql, params)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def register(connection, name, records, schema):
    import pyarrow as pa

    connection.register(name, pa.Table.from_pylist(records, schema=pa.schema(schema)))


def register_columns(connection, name, records, schema):
    """Transfer a bounded SQLite batch without allocating a dictionary for every value."""
    import pyarrow as pa

    columns = zip(*records) if records else [[] for _ in schema]
    connection.register(name, pa.Table.from_arrays(
        [pa.array(column, type=kind) for column, (_, kind) in zip(columns, schema)],
        schema=pa.schema(schema)))


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def run_clock(store, run):
    stamps = [
        r[0]
        for r in store.db.execute(
            "SELECT t FROM run_times WHERE run_id=? ORDER BY t", (run,)
        )
    ]
    if not stamps:
        stamps = [
            r[0]
            for r in values.iter_query(
                store.db,
                run,
                "SELECT DISTINCT t FROM analysis_values ORDER BY t",
                named=False,
            )
        ]
    native = store.db.execute(
        "SELECT metadata FROM assessment_results WHERE analysis_run_id=? LIMIT 1", (run,)
    ).fetchone()
    metadata = json.loads(native[0]) if native else {}
    explicit = metadata.get("step_seconds") or metadata.get("sample_interval_seconds")
    differences = [b - a for a, b in zip(stamps, stamps[1:]) if b > a]
    step = (
        explicit
        if isinstance(explicit, (int, float)) and explicit > 0
        else min(differences, default=0)
    )
    return (
        [
            (run, t, min(stamps[i + 1], t + step) if i + 1 < len(stamps) else t + step)
            for i, t in enumerate(stamps)
        ],
        bool(explicit),
        step,
    )


def clock_segments(clocks, steps, start, finish):
    """Exact arithmetic segments of stored intervals, preserving gaps and clipped boundary weights."""
    result = []
    for run,t,stop in clocks:
        stop = int(stop)
        a,b = max(t,start),min(stop,finish)
        if b<=a:
            continue
        step = max(1,int(steps[run]))
        offsets = (a-t,b-t)
        if result and (last:=result[-1])['run']==run and last['last_t']+step==t and last['step']==step and (last['a_offset'],last['b_offset'])==offsets:
            last['last_t']=t
        else:
            result.append(dict(run=run,first_t=t,last_t=t,step=step,a_offset=offsets[0],b_offset=offsets[1],hours=(b-a)/3600.0))
    return result


GROUPS = {
    "equipment": "element_name||CASE WHEN element_name IN (SELECT element_name FROM duplicate_names) THEN ' · '||substr(md5(element),1,6) ELSE '' END",
    "plant": "element_name||CASE WHEN element_name IN (SELECT element_name FROM duplicate_names) THEN ' · '||substr(md5(element),1,6) ELSE '' END",
    "grid": "grid",
    "voltage": "CAST(kv AS VARCHAR)||' kV'",
    "scenario": "scenario_name",
    "state": "role",
    "hour": "strftime(to_timestamp(a), '%H')",
    "weekday": "strftime(to_timestamp(a), '%u')",
    "month": "strftime(to_timestamp(a), '%m')",
    "daytype": "CASE WHEN isodow(to_timestamp(a))>=6 THEN 'Weekend' ELSE 'Weekday' END",
    "season": "CASE WHEN month(to_timestamp(a)) IN (12,1,2) THEN 'Winter' WHEN month(to_timestamp(a))<6 THEN 'Spring' "
    "WHEN month(to_timestamp(a))<9 THEN 'Summer' ELSE 'Autumn' END",
    "day": "strftime(to_timestamp(a), '%Y-%m-%d')",
    "contingency": "element_name",
}


@contextmanager
def analytical_data(store, query):
    import duckdb
    import pyarrow as pa

    if query.start is not None and query.end is not None and query.end < query.start:
        raise ValueError("The time range ends before it starts.")
    if any(not 0 <= p <= 100 for p in query.percentiles):
        raise ValueError("Percentiles must lie between 0 and 100.")
    if query.voltage_lower >= query.voltage_upper:
        raise ValueError(
            "The voltage band must have a lower boundary below its upper boundary."
        )
    if len(set(query.criteria)) != len(query.criteria):
        raise ValueError("Frontier criteria must be distinct.")
    if any(k not in {"cost", "loading", "voltage", "critical"} for k in query.criteria):
        raise ValueError("Unsupported Pareto-frontier criterion.")
    analysis = across.resolve_analysis(store.db, query.analysis)
    scenario_rows = [
        r
        for r in across._scenario_rows(store.db, analysis)
        if (not query.scenarios or r["id"] in query.scenarios)
        and r["id"] not in query.excluded_scenarios
    ]
    scope = grids.parse_scope(
        json.dumps(query.excluded_grids), json.dumps(query.excluded_kvs)
    )
    allowed = network.scoped_elements(store.db, analysis, query.grid, query.kv, scope)
    inherited = network.scoped_elements(
        store.db, analysis, query.global_grid, query.global_kv, scope
    )
    if inherited is not None:
        allowed = inherited if allowed is None else allowed.intersection(inherited)
    if query.elements:
        allowed = (
            set(query.elements)
            if allowed is None
            else allowed.intersection(query.elements)
        )
    equipment_ids = None
    if query.equipment != "all":
        classes = EQUIPMENT_CLASSES[query.equipment]
        equipment_ids = {
            r[0]
            for r in store.db.execute(
                "SELECT element_id FROM elements WHERE assessment_id=? AND class_name IN ("
                + ",".join("?" for _ in classes)
                + ")",
                (analysis, *classes),
            )
        }
        allowed = (
            equipment_ids if allowed is None else allowed.intersection(equipment_ids)
        )
    source_ids = []
    delivered = set()  # (run, element, metric) of Redispatch signals: hourly deliveries, not recorded series
    from app.analysis.repository import AnalysisRepository

    repo = AnalysisRepository(store.path)
    try:
        for source in query.sources:
            run, element = data.resolve(repo, source.component_id)
            metric = next(
                (
                    m["id"]
                    for m in repo.metrics(run)
                    if data.METRIC_CODES.get(m["id"], m["id"]) == source.metric
                    or m["id"] == source.metric
                ),
                None,
            )
            code = source.metric if source.metric in redispatch_signals.SIGNALS else redispatch_signals.METRIC_IDS.get(source.metric)
            if metric is None and code and redispatch_signals.hours(repo.db, run, element["id"], code):
                metric = redispatch_signals.SIGNALS[code][0]
                delivered.add((run, element["id"], metric))
            if metric is None:
                raise ValueError("The selected measurement is not stored.")
            source_ids.extend(
                (run, element["id"], m["id"]) for m in repo.metrics(run)
            ) if query.kind == "matrix" else source_ids.append(
                (run, element["id"], metric)
            )
    finally:
        repo.close()
    source_ids = (
        list(dict.fromkeys(source_ids)) if query.kind == "matrix" else source_ids
    )
    owners = []
    owners_by_run = {}
    for scenario in scenario_rows:
        for role, run in across._runs(store.db, scenario["id"]).items():
            if role in {"OUTAGE", "REF"}:
                owner = (run, scenario["id"], scenario["name"], role)
                owners.append(owner)
                owners_by_run.setdefault(run, []).append(owner)
    # Explicit source runs still have to belong to the chosen analysis/scenarios.
    economic_only = (
        query.kind in {"waterfall", "costDuration"}
        or query.kind != "timeline"
        and query.metric
        in {
            "cost",
            "energy",
        }
    )
    wanted_runs = set() if economic_only else {run for run, *_ in owners}
    if source_ids and any(run not in wanted_runs for run, *_ in source_ids):
        raise ValueError(
            "A selected source is outside the current calculation or scenario scope."
        )
    meta, clocks, inferred, run_steps = [], [], [], {}
    for run in sorted(wanted_runs):
        clock, explicit, step = run_clock(store, run)
        clocks.extend(clock)
        run_steps[run] = step
        if not explicit:
            inferred.append(run)
        limits = metadata.limits(store.db, run)
        for r in store.db.execute(
            "SELECT s.id,s.element_id,s.metric_id,e.name,e.path,m.unit,m.lower,m.upper,"
            "g.grid,g.nominal_kv FROM analysis_series s JOIN analysis_elements e ON e.run_id=s.run_id AND e.id=s.element_id "
            "JOIN analysis_metrics m ON m.run_id=s.run_id AND m.id=s.metric_id "
            "LEFT JOIN elements g ON g.assessment_id=? AND g.element_id=s.element_id WHERE s.run_id=?",
            (analysis, run),
        ):
            sid, element, metric, name, path, unit, lower, upper, grid, kv = r
            own = limits.get((element, metric), (None, None))
            lower, upper = (lower if own[0] is None else own[0]), (upper if own[1] is None else own[1])
            if allowed is not None and element not in allowed:
                continue
            if (
                source_ids
                and (run, element, metric) not in source_ids
                and not any(e == element and m == metric for _, e, m in source_ids)
            ):
                continue
            wanted_metrics = (
                {"loading", "voltage"}
                if query.kind in {"frontier", "timeline"}
                else {
                    query.metric
                    if query.metric not in {"quality", "cost", "energy"}
                    else "loading"
                }
            )
            if not source_ids and metric not in wanted_metrics:
                continue
            if metric == "voltage" and unit in ("p.u.", "pu", "p.u"):
                lower, upper = (
                    query.lower if query.lower is not None else query.voltage_lower,
                    query.upper if query.upper is not None else query.voltage_upper,
                )
            elif metric == "loading":
                upper = query.upper if query.upper is not None else query.loading_limit
            if query.threshold is not None:
                upper = query.threshold
            for owner_run, scenario, scenario_name, role in owners_by_run[run]:
                if owner_run == run:
                    meta.append(
                        dict(
                            run=run,
                            sid=sid,
                            element=element,
                            element_name=name,
                            metric=metric,
                            unit=unit,
                            lower=lower,
                            upper=upper,
                            grid=grid or grids.grid_name(path),
                            kv=kv,
                            scenario=scenario,
                            scenario_name=scenario_name,
                            role=role,
                            selected=(
                                (run, element, metric) in source_ids
                                and (
                                    role != "REF"
                                    or scenario
                                    == next(o[1] for o in owners if o[0] == run)
                                )
                            )
                            if source_ids
                            else role == "OUTAGE",
                            source_index=source_ids.index((run, element, metric))
                            if (run, element, metric) in source_ids
                            else -1,
                        )
                    )
    delivery_rows = []
    if delivered and not economic_only:
        names = {r[0]: (r[1], r[2], r[3], r[4]) for r in store.db.execute(
            "SELECT element_id,name,path,grid,nominal_kv FROM elements WHERE assessment_id=?", (analysis,))}
        for index, (run, element, metric) in enumerate(sorted(delivered)):
            sid = -(index + 1)
            name, path, grid, kv = names.get(element, (element, "", None, None))
            code = redispatch_signals.METRIC_IDS[metric]
            for owner_run, scenario, scenario_name, role in owners_by_run.get(run, []):
                meta.append(dict(run=run, sid=sid, element=element, element_name=name, metric=metric,
                                 unit=redispatch_signals.SIGNALS[code][1], lower=None, upper=None,
                                 grid=grid or grids.grid_name(path), kv=kv, scenario=scenario,
                                 scenario_name=scenario_name, role=role,
                                 selected=role != "REF" or scenario == next(o[1] for o in owners if o[0] == run),
                                 source_index=source_ids.index((run, element, metric))))
            delivery_rows.extend((run, sid, t, v) for t, v in redispatch_signals.hours(store.db, run, element, code))
    with tempfile.TemporaryDirectory(prefix="grid-charts-") as folder:
        con = duckdb.connect(
            config={"memory_limit": "512MB", "threads": 2, "temp_directory": folder}
        )
        try:
            con.execute("SET TimeZone='UTC'")
            register(
                con,
                "meta",
                meta,
                [
                    (k, t)
                    for k, t in (
                        ("run", pa.string()),
                        ("sid", pa.int64()),
                        ("element", pa.string()),
                        ("element_name", pa.string()),
                        ("metric", pa.string()),
                        ("unit", pa.string()),
                        ("lower", pa.float64()),
                        ("upper", pa.float64()),
                        ("grid", pa.string()),
                        ("kv", pa.float64()),
                        ("scenario", pa.string()),
                        ("scenario_name", pa.string()),
                        ("role", pa.string()),
                        ("selected", pa.bool_()),
                        ("source_index", pa.int64()),
                    )
                ],
            )
            con.execute(
                "CREATE VIEW duplicate_names AS SELECT element_name FROM meta GROUP BY element_name HAVING COUNT(DISTINCT element)>1"
            )
            register(
                con,
                "clock",
                [dict(run=r, t=t, stop=b) for r, t, b in clocks],
                [("run", pa.string()), ("t", pa.int64()), ("stop", pa.int64())],
            )
            scans = []
            identities = []
            for i, run in enumerate(sorted({r["run"] for r in meta})):
                file = values.file_of(store.db, store.path, run)
                if file:
                    if not file.resolve().is_relative_to(
                        values.folder(store.path).resolve()
                    ):
                        raise ValueError("Unsafe result file path.")
                    stat = file.stat()
                    identities.append((run, stat.st_ino, stat.st_mtime_ns, stat.st_size))
                    scans.append(
                        f"SELECT {quote(run)} AS run,series_id,t,value FROM read_parquet({quote(file)})"
                    )
                else:
                    table = f"legacy_{i}"
                    con.execute(
                        f"CREATE TABLE {table}(series_id BIGINT,t BIGINT,value DOUBLE)"
                    )
                    stream = values.iter_query(
                        store.db,
                        run,
                        "SELECT v.series_id,v.t,v.value FROM analysis_values v "
                        "JOIN analysis_series s ON s.id=v.series_id WHERE s.run_id=?",
                        (run,),
                        named=False,
                    )
                    batch = []
                    for item in stream:
                        batch.append(item)
                        if len(batch) == 16384:
                            register_columns(
                                con,
                                "batch",
                                batch,
                                [
                                    ("series_id", pa.int64()),
                                    ("t", pa.int64()),
                                    ("value", pa.float64()),
                                ],
                            )
                            con.execute(f"INSERT INTO {table} SELECT * FROM batch")
                            batch.clear()
                    if batch:
                        register_columns(
                            con,
                            "batch",
                            batch,
                            [
                                ("series_id", pa.int64()),
                                ("t", pa.int64()),
                                ("value", pa.float64()),
                            ],
                        )
                        con.execute(f"INSERT INTO {table} SELECT * FROM batch")
                    scans.append(f"SELECT {quote(run)} AS run,* FROM {table}")
            if delivery_rows:
                register(con, "delivered_signals", [dict(run=r, series_id=i, t=t, value=v) for r, i, t, v in delivery_rows],
                         [("run", pa.string()), ("series_id", pa.int64()), ("t", pa.int64()), ("value", pa.float64())])
                scans.append("SELECT run,series_id,t,value FROM delivered_signals")
            con.execute(
                "CREATE VIEW raw AS "
                + (
                    " UNION ALL ".join(scans)
                    if scans
                    else "SELECT NULL::VARCHAR run,NULL::BIGINT series_id,NULL::BIGINT t,NULL::DOUBLE value WHERE FALSE"
                )
            )
            start = query.start if query.start is not None else -62135596800
            finish = query.end + 1 if query.end is not None else 253402300799
            register(con,'clock_segments',clock_segments(clocks,run_steps,start,finish),
                     [('run',pa.string()), *[(name,pa.int64()) for name in ('first_t','last_t','step','a_offset','b_offset')],('hours',pa.float64())])
            con.execute(f"""CREATE VIEW intervals AS SELECT run,t,GREATEST(t,{start}) AS a,
                LEAST(stop,{finish}) AS b,(LEAST(stop,{finish})-GREATEST(t,{start}))/3600.0 AS hours
                FROM clock WHERE stop>{start} AND t<{finish} AND stop>t""")
            # These statistics consume finite observations only; their expected/missing hours
            # come from coverage(). Join the small series/clock dimensions to the scan, avoiding
            # a huge expected-grid outer join. Gap-sensitive views keep the complete grid.
            if query.kind in {'distribution','ridgeline','histogram','duration','fan','ramp'}:
                con.execute('''CREATE VIEW samples AS SELECT m.*,r.t,r.t+c.a_offset AS a,r.t+c.b_offset AS b,
                    CASE WHEN isfinite(r.value) THEN r.value ELSE NULL END AS value
                    FROM raw r JOIN meta m ON m.run=r.run AND m.sid=r.series_id
                    JOIN clock_segments c ON c.run=r.run AND r.t BETWEEN c.first_t AND c.last_t AND (r.t-c.first_t)%c.step=0''')
            else:
                con.execute(f"""CREATE VIEW samples AS SELECT m.*,c.t,GREATEST(c.t,{start}) AS a,
                    LEAST(c.stop,{finish}) AS b,CASE WHEN isfinite(r.value) THEN r.value ELSE NULL END AS value
                    FROM meta m JOIN clock c ON c.run=m.run
                    LEFT JOIN raw r ON m.run=r.run AND m.sid=r.series_id AND c.t=r.t
                    WHERE c.stop>{start} AND c.t<{finish} AND c.stop>c.t""")
            con.execute("""CREATE VIEW observations AS SELECT *, (b-a)/3600.0 AS hours,
                CASE WHEN value IS NULL OR ("lower" IS NULL AND "upper" IS NULL) THEN NULL ELSE
                GREATEST(COALESCE(value-"upper",0),COALESCE("lower"-value,0),0) END AS excess
                FROM samples WHERE b>a""")
            con.execute("""CREATE VIEW paired AS SELECT o.*,r.value AS ref,
                LEAST(o.b,r.b)-GREATEST(o.a,r.a) AS pair_seconds,
                r.excess AS ref_excess,r.lower AS ref_lower,r.upper AS ref_upper
                FROM observations o LEFT JOIN observations r ON r.scenario=o.scenario
                AND r.role='REF' AND r.element=o.element AND r.metric=o.metric AND r.t=o.t
                WHERE o.role='OUTAGE' """)
            # Split at UTC hour boundaries before daily/profile grouping. The value itself is never interpolated.
            con.execute("""CREATE VIEW hourly AS SELECT o.* EXCLUDE(a,b,hours),
                GREATEST(o.a,h*3600) AS a,LEAST(o.b,(h+1)*3600) AS b,
                (LEAST(o.b,(h+1)*3600)-GREATEST(o.a,h*3600))/3600.0 AS hours
                FROM observations o,range(CAST(floor(o.a/3600.0) AS BIGINT),
                CAST(ceil(o.b/3600.0) AS BIGINT)) ticks(h)""")
            yield (
                con,
                dict(
                    analysis=analysis,
                    scenarios=[dict(r) for r in scenario_rows],
                    owners=owners,
                    inferred_clocks=inferred,
                    steps=run_steps,
                    allowed=allowed,
                    equipment_ids=equipment_ids,
                    coverage_key=(store.path, database_revision(store.db),
                                  tuple(identities), start, finish,
                                  hashlib.sha256(json.dumps([(m['run'],m['sid'],m['scenario'],m['unit'],m['metric'])
                                                             for m in meta if m['selected']]).encode()).hexdigest()),
                ),
            )
        finally:
            con.close()


def panel(kind, title, found, unit="", x_label="", y_label="", **extra):
    return dict(
        kind=kind,
        title=title,
        rows=found,
        unit=unit,
        x_label=x_label,
        y_label=y_label,
        **extra,
    )


def finite_json(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: finite_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite_json(v) for v in value]
    return value
