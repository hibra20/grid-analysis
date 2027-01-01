"""Time-weighted distributions of the stored QDS values: histograms and exact cumulative duration curves.

Computed where the values are (SQLite or the run's Parquet file through DuckDB), never from values reduced for a
chart: one grouped query per run counts, for every class edge and threshold at once, the values beyond it. The
duration of a value is the time step of its run, so a histogram is in element-hours (hours for one element) and the
classes of a series sum to its duration with a value. A value PowerFactory did not deliver (NULL) adds nothing and is
counted as time without a value.

Classes are right-closed: (a, b] holds the values above a up to and including b; the first class holds every value
up to the lower end of the range, the last every value above its upper end. The violation range classes how far a
value lies beyond its own limit (loading above the overload limit in percentage points, voltage below and above the
band of the element in p.u.), so elements with different bands share the classes. A cumulative point is the exact
duration with a value beyond the threshold, from the values, not from the classes; the area under the overload curve
is the overload intensity.

The scope is the one of the evaluation: grids and nominal voltages left out (`grids.parse_scope`), an optional time
range and the scenarios of one analysis. Equipment a scenario switches off is not counted in that scenario. REF is
counted once per distinct REF run.
"""

import json
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from app.core.cache import TTLCache
from app.simulation import values
from app.simulation.across import (LOADING, VOLTAGE, _outage_context, _runs, _window_table, clip_windows,
                                   off_windows, resolve_analysis, scenario_index, windows_off)
from app.simulation.grids import FULL_SCOPE, grid_name, in_scope
from app.simulation.store import database_revision
from app.simulation.names import has_table

# Most classes or thresholds of one view: more cannot be read in a chart.
MAX_POINTS = 200
# The keys hold the revision of the database: an entry never outlives its data. One answer is a few KB.
_CACHE = TTLCache(max_entries=64, ttl_seconds=float('inf'))
_STEP_CACHE = TTLCache(max_entries=256, ttl_seconds=3600)


def edges(start, end, width):
    """start, start + width, ... up to end; the last edge is `end` also when the width does not divide the span."""
    if width <= 0 or end <= start:
        raise ValueError("the range needs a positive width and an end above its start")
    count = max(1, int(math.ceil((end - start) / width - 1e-9)))
    if count > MAX_POINTS:
        raise ValueError(f"{count} classes; at most {MAX_POINTS}")
    return [round(start + width * index, 9) for index in range(count)] + [end]


def classes(bounds, first=True):
    """[(label, lower, upper)]: (lower, upper] per pair of bounds, the first class up to bounds[0] (with `first`) and
    the last above bounds[-1]; None stands for an open end."""
    found = [("≤ {:g}".format(bounds[0]), None, bounds[0])] if first else []
    found += [("({:g}, {:g}]".format(lower, upper), lower, upper) for lower, upper in zip(bounds, bounds[1:])]
    return found + [("> {:g}".format(bounds[-1]), bounds[-1], None)]


def _durations(counted, total, entries, step):
    """Element-hours per class from the counts of values beyond each bound ({bound: count}) and the number of values
    `total` (every value lies beyond -inf)."""
    def beyond(bound):
        return total if bound is None else counted[bound]
    return [(beyond(lower) - beyond(upper) if upper is not None else beyond(lower)) * step
            for _label, lower, upper in entries]


def _run_step(db, run_id):
    """Time step of a run in hours: from its stored time summary when the bridge wrote one, else from the values."""
    def compute():
        row = db.execute("SELECT COUNT(*), MIN(t), MAX(t) FROM run_times WHERE run_id=?", (run_id,)).fetchone() \
            if _has_table(db, "run_times") else None
        if not row or not row[0]:
            row = values.query(db, run_id, "SELECT COUNT(DISTINCT v.t), MIN(v.t), MAX(v.t) FROM analysis_series se "
                                           "JOIN analysis_values v ON v.series_id = se.id WHERE se.run_id=?",
                               (run_id,), named=False)[0]
        count, first, last = row
        return ((last - first) / (count - 1) / 3600.0 if count and count > 1 else 0.0), count or 0, first, last
    return _STEP_CACHE.get_or_compute((values.database_of(db), database_revision(db), run_id), compute)


def _has_table(db, name):
    return has_table(db, name)


def _times_in(db, run_id, start, end):
    """Number of grid times of a run inside [start, end] (every time without a range)."""
    step, count, first, last = _run_step(db, run_id)
    if count == 0:
        return 0
    if start is None and end is None:
        return count
    if not step:
        return count if (start is None or first >= start) and (end is None or first <= end) else 0
    lo = first if start is None else max(first, start)
    hi = last if end is None else min(last, end)
    if hi < lo:
        return 0
    seconds = step * 3600.0
    return int(math.floor((hi - first) / seconds + 1e-9) - math.ceil((lo - first) / seconds - 1e-9)) + 1


def _count(db, run_id, metric, elements, start, end, expressions):
    """(values with a value, {expression: {bound: values with expression > bound}}) of a run over `elements`."""
    selects, params = [], []
    for expression, bounds in expressions.items():
        for bound in bounds:
            selects.append("SUM(CASE WHEN {} > ? THEN 1 ELSE 0 END)".format(expression))
            params.append(bound)
    where, extra = "", []
    if start is not None:
        where += " AND v.t>=?"
        extra.append(start)
    if end is not None:
        where += " AND v.t<=?"
        extra.append(end)
    join = (" LEFT JOIN element_limits l ON l.run_id=se.run_id AND l.element_id=se.element_id"
            " AND l.metric_id=se.metric_id") if metric == VOLTAGE else ""
    condition, chosen = elements.condition() if isinstance(elements, Elements) else (
        " AND se.element_id IN " + values.IDS, (values.IdList(elements),))
    sql = ("SELECT COUNT(*), " + ", ".join(selects) + " FROM analysis_series se JOIN analysis_values v"
           " ON v.series_id = se.id" + join + " WHERE se.run_id=? AND se.metric_id=? AND v.value IS NOT NULL"
           + condition + where)
    row = values.query(db, run_id, sql, (*params, run_id, metric, *chosen, *extra), named=False)[0]
    total, counts = row[0] or 0, iter(row[1:])
    return total, {expression: {bound: next(counts) or 0 for bound in bounds}
                   for expression, bounds in expressions.items()}


def _bin(expression, start, end, width):
    """SQL: the class of `expression` on the grid start, start + width, ... end: 0 up to start, k for
    (edge k-1, edge k], last + 1 above end, NULL without a value. A value within 1e-9 class widths above an edge counts
    to the class below it (rounding of the division)."""
    count = len(edges(start, end, width)) - 1
    return ("CASE WHEN ({e}) IS NULL THEN NULL WHEN ({e}) <= {s!r} THEN 0 WHEN ({e}) > {end!r} THEN {over} "
            "ELSE LEAST(CAST(ceil((({e}) - {s!r}) / {w!r} - 1e-9) AS INTEGER), {count}) END").format(
                e=expression, s=float(start), end=float(end), w=float(width), over=count + 1, count=count)


def _count_grouped(db, run_id, metric, elements, start, end, grids, lock=None):
    """As _count, for a run in Parquet: one GROUP BY over the classes of every grid at once (DuckDB), several times
    faster than one conditional sum per bound. `grids` [(name, expression, (start, end, width))]."""
    where, extra = "", []
    if start is not None:
        where += " AND v.t>=?"
        extra.append(start)
    if end is not None:
        where += " AND v.t<=?"
        extra.append(end)
    join = (" LEFT JOIN element_limits l ON l.run_id=se.run_id AND l.element_id=se.element_id"
            " AND l.metric_id=se.metric_id") if metric == VOLTAGE else ""
    bins = ", ".join("{} AS b{}".format(_bin(expression, *grid), index)
                     for index, (_name, expression, grid) in enumerate(grids))
    names = ", ".join("b{}".format(index) for index in range(len(grids)))
    condition, chosen = elements.condition() if isinstance(elements, Elements) else (
        " AND se.element_id IN " + values.IDS, (values.IdList(elements),))
    sql = ("SELECT " + names + ", COUNT(*) FROM (SELECT " + bins + " FROM analysis_series se JOIN analysis_values v"
           " ON v.series_id = se.id" + join + " WHERE se.run_id=? AND se.metric_id=? AND v.value IS NOT NULL"
           + condition + where + ") GROUP BY " + names)
    rows = values.query(db, run_id, sql, (run_id, metric, *chosen, *extra), lock=lock, named=False)
    total = sum(row[-1] for row in rows)
    counted = {}
    for index, (name, _expression, grid) in enumerate(grids):
        per_bin = {}
        for row in rows:
            if row[index] is not None:
                per_bin[row[index]] = per_bin.get(row[index], 0) + row[-1]
        bounds = edges(*grid)
        counted[name] = {bound: sum(count for found, count in per_bin.items() if found > k)
                         for k, bound in enumerate(bounds)}
    return total, counted


class Elements(list):
    """The elements counted in a run (sorted ids) and those of the same metric left out (`excluded`): the value scan
    filters by whichever list is shorter, and not at all when nothing is left out."""

    def __init__(self, kept, excluded):
        super().__init__(kept)
        self.excluded = excluded

    def condition(self):
        """(SQL condition on se.element_id, parameters)."""
        if not self.excluded:
            return "", ()
        if len(self.excluded) < len(self):
            return " AND se.element_id NOT IN " + values.IDS, (values.IdList(self.excluded),)
        return " AND se.element_id IN " + values.IDS, (values.IdList(self),)


def _elements(db, analysis_id, run_id, metric, scope, switched_off=None):
    """Elements of a run with a series of `metric` inside the scope, without the equipment the scenario switches
    off (an Elements list)."""
    rows = db.execute(
        "SELECT DISTINCT e.id, e.name, e.path FROM analysis_elements e JOIN analysis_series se"
        " ON se.run_id=e.run_id AND se.element_id=e.id AND se.metric_id=? WHERE e.run_id=?", (metric, run_id)).fetchall()
    nominal = dict(db.execute("SELECT element_id, nominal_kv FROM elements WHERE assessment_id=?", (analysis_id,))
                   ) if _has_table(db, "elements") else {}
    kept = {row[0] for row in rows if not windows_off(switched_off or {}, row[1], row[2])
            and in_scope(grid_name(row[2]), nominal.get(row[0]), scope)}
    return Elements(sorted(kept), sorted({row[0] for row in rows} - kept))


def axes(metric, *, lo, hi, width, cum_from, cum_to, cum_step, excess_to, excess_width):
    """The classes and thresholds of every view of a metric."""
    excess = edges(0.0, excess_to, excess_width)
    found = {"full": classes(edges(lo, hi, width)), "excess": classes(excess, first=False), "excess_cumulative": excess,
             "grids": {"full": (lo, hi, width), "excess": (0.0, excess_to, excess_width)}}
    if metric == LOADING:
        found["cumulative"] = edges(cum_from, cum_to, cum_step)
        found["grids"]["cumulative"] = (cum_from, cum_to, cum_step)
    return found


def series_distribution(db, analysis_id, run_id, metric, scope, start, end, found, limit, switched_off=None, known=None,
                        lock=None):
    """The views of one run: element-hours per class and beyond each threshold, with and without a value. `known`
    (elements, step in hours, times in range) spares the SQLite lookups when they were read before; `lock` guards the
    shared SQLite connection when several runs are counted at once."""
    if known is None:
        known = (_elements(db, analysis_id, run_id, metric, scope, switched_off), _run_step(db, run_id)[0],
                 _times_in(db, run_id, start, end))
    elements, step, times = known
    expected = len(elements) * times * step
    result = {"run_id": run_id, "elements": len(elements), "step_hours": step, "expected_hours": expected,
              "valued_hours": 0.0}
    excess = found["excess_cumulative"]
    over = "v.value - {:.9g}".format(limit)
    # (name, expression, grid): the counts beyond every edge of each grid.
    grids = [("full", "v.value", found["grids"]["full"])]
    if metric == LOADING:
        grids += [("cumulative", "v.value", found["grids"]["cumulative"]), ("excess", over, found["grids"]["excess"])]
    else:
        grids += [("low", "l.lower - v.value", found["grids"]["excess"]),
                  ("high", "v.value - l.upper", found["grids"]["excess"])]
    if not elements or not step:
        total, counted = 0, {name: {bound: 0 for bound in edges(*grid)} for name, _expression, grid in grids}
    elif lock is not None or values.file_of(db, values.database_of(db), run_id) is not None:
        # A lock is only given for runs in Parquet (counted in parallel).
        total, counted = _count_grouped(db, run_id, metric, elements, start, end, grids, lock)
    else:
        bounds = {}
        for _name, expression, grid in grids:
            bounds.setdefault(expression, set()).update(edges(*grid))
        total, by_expression = _count(db, run_id, metric, elements, start, end,
                                      {expression: sorted(found) for expression, found in bounds.items()})
        counted = {name: {bound: by_expression[expression][bound] for bound in edges(*grid)}
                   for name, expression, grid in grids}
    result["valued_hours"] = total * step
    result["missing_hours"] = max(0.0, expected - result["valued_hours"])
    result["classes"] = _durations(counted["full"], total, found["full"], step)
    if metric == LOADING:
        result["cumulative"] = [counted["cumulative"][bound] * step for bound in found["cumulative"]]
        result["excess_classes"] = _durations(counted["excess"], total, found["excess"], step)
        result["excess_cumulative"] = [counted["excess"][bound] * step for bound in excess]
    else:
        for side in ("low", "high"):
            result[side + "_classes"] = _durations(counted[side], total, found["excess"], step)
            result[side + "_cumulative"] = [counted[side][bound] * step for bound in excess]
    return result


def distribution(store, analysis=None, metric=LOADING, scope=FULL_SCOPE, start=None, end=None, scenarios=None,
                 limit=100.0, **ranges):
    """REF and every chosen scenario of one analysis on the same classes and thresholds (see the module text)."""
    if metric not in (LOADING, VOLTAGE):
        raise ValueError("metric must be loading or voltage")
    db = store.db
    found = axes(metric, **ranges)
    key = (store.path, database_revision(db), analysis, metric, scope, start, end,
           tuple(scenarios) if scenarios else None, limit, json.dumps(ranges, sort_keys=True))

    def compute():
        analysis_id = resolve_analysis(db, analysis)
        index = scenario_index(store, analysis)
        chosen = [s for s in index["scenarios"] if s["qds"] and (not scenarios or s["id"] in scenarios)]
        plans, references = [], {}
        for scenario in chosen:
            row = db.execute("SELECT * FROM scenarios WHERE id=?", (scenario["id"],)).fetchone()
            runs = _runs(db, scenario["id"])
            _ids, chosen_outages, _windows, _equipment = _outage_context(store, row)
            references.setdefault(runs["REF"], scenario)
            plans.append((scenario, runs, off_windows(chosen_outages)))
        # The element lists and steps come from SQLite one after the other; the value scans of the runs then run in
        # parallel (a Parquet run is scanned by DuckDB, which works outside the Python lock).
        jobs = [(run_id, metric, _elements(db, analysis_id, run_id, metric, scope), _run_step(db, run_id),
                 _times_in(db, run_id, start, end)) for run_id in references]
        jobs += [(runs["OUTAGE"], metric, _elements(db, analysis_id, runs["OUTAGE"], metric, scope, off),
                  _run_step(db, runs["OUTAGE"]), _times_in(db, runs["OUTAGE"], start, end))
                 for _scenario, runs, off in plans]
        parallel = all(values.file_of(db, values.database_of(db), job[0]) is not None for job in jobs)
        workers = min(len(jobs), max(1, (os.cpu_count() or 2) // 2)) if parallel and jobs else 1

        lock = threading.Lock() if workers > 1 else None

        def run(job):
            run_id, kind, elements, step, times = job
            return series_distribution(db, analysis_id, run_id, kind, scope, start, end, found, limit,
                                       known=(elements, step[0], times), lock=lock)
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                done = list(pool.map(run, jobs))
        else:
            done = [run(job) for job in jobs]
        ref_series = []
        for number, ((run_id, scenario), entry) in enumerate(zip(references.items(), done), 1):
            name = "REF" if len(references) == 1 else "REF {} ({})".format(number, scenario.get("name") or scenario["id"])
            ref_series.append(dict(entry, id="REF" if len(references) == 1 else "REF:" + run_id, name=name,
                                   reference=None))
        series = [dict(entry, id=scenario["id"], name=scenario.get("name") or scenario["id"], reference=runs["REF"])
                  for (scenario, runs, _off), entry in zip(plans, done[len(references):])]
        return {
            "metric": metric, "unit": "%" if metric == LOADING else "p.u.", "limit": limit if metric == LOADING else None,
            "start": start, "end": end,
            "classes": [{"label": label, "lower": lower, "upper": upper} for label, lower, upper in found["full"]],
            "excess_classes": [{"label": label, "lower": lower, "upper": upper}
                               for label, lower, upper in found["excess"]],
            "cumulative": found.get("cumulative"), "excess_cumulative": found["excess_cumulative"],
            "series": ref_series + series,
        }
    return _CACHE.get_or_compute(key, compute)



def _sorted_changes(db, ref_run, out_run, windows, metric, kept):
    """The coincident changes OUTAGE(t) - REF(t) of `kept` elements inside the windows, sorted, and the number of
    case values there (the coverage denominator)."""
    import pyarrow as pa
    import pyarrow.compute as pc
    if not windows:
        return [], 0
    allowed = pa.array(sorted(kept), pa.string())
    out = _window_table(db, out_run, windows, metric)
    out = out.filter(pc.is_in(out["element_id"], value_set=allowed))
    ref = _window_table(db, ref_run, windows, metric).rename_columns(["element_id", "t", "ref"])
    joined = out.join(ref, keys=["element_id", "t"], join_type="inner")
    changes = pc.subtract(joined["value"], joined["ref"]) if joined.num_rows else pa.array([], pa.float64())
    return sorted(changes.to_pylist()), out.num_rows


def change_distribution(store, analysis=None, metric=LOADING, scope=FULL_SCOPE, start=None, end=None, scenarios=None,
                        width=5.0, to=50.0):
    """Per scenario the distribution of the coincident change against REF inside its outage windows: element-hours per
    class of the change (negative: relief, positive: worsening; classes (a, b], open first and last class) and the
    exact durations with a worsening above q and a relief below -q at every threshold q = 0, width, ... to. Only time
    steps where REF and the case both have a value count; the coverage says how many of the case values had a pair. The
    difference of two independently sorted duration curves is never used: every pair is one element at one time."""
    import bisect
    if metric not in (LOADING, VOLTAGE):
        raise ValueError("metric must be loading or voltage")
    bounds = edges(-to, to, width)
    entries = classes(bounds)
    thresholds = edges(0.0, to, width)
    db = store.db
    key = ("change", store.path, database_revision(db), analysis, metric, scope, start, end,
           tuple(scenarios) if scenarios else None, width, to)

    def compute():
        analysis_id = resolve_analysis(db, analysis)
        index = scenario_index(store, analysis)
        chosen = [s for s in index["scenarios"] if s["qds"] and (not scenarios or s["id"] in scenarios)]
        series = []
        for scenario in chosen:
            row = db.execute("SELECT * FROM scenarios WHERE id=?", (scenario["id"],)).fetchone()
            runs = _runs(db, scenario["id"])
            _ids, chosen_outages, windows, _equipment = _outage_context(store, row)
            windows = clip_windows(windows, (start, end)) if start is not None or end is not None else windows
            kept = _elements(db, analysis_id, runs["OUTAGE"], metric, scope, off_windows(chosen_outages))
            step = _run_step(db, runs["OUTAGE"])[0]
            changes, case_values = _sorted_changes(db, runs["REF"], runs["OUTAGE"], windows, metric, kept)

            def at_most(bound):
                return bisect.bisect_right(changes, bound)
            total = len(changes)
            counts = []
            for _label, lower, upper in entries:
                high = total if upper is None else at_most(upper)
                low = 0 if lower is None else at_most(lower)
                counts.append((high - low) * step)
            series.append({
                "id": scenario["id"], "name": scenario.get("name") or scenario["id"], "step_hours": step,
                "pair_hours": total * step, "case_hours": case_values * step,
                "classes": counts,
                "worse": [(total - at_most(q)) * step for q in thresholds],
                "relief": [bisect.bisect_left(changes, -q) * step for q in thresholds],
                "windows": bool(windows),
            })
        return {"metric": metric, "unit": "pp" if metric == LOADING else "p.u.",
                "classes": [{"label": label, "lower": lower, "upper": upper} for label, lower, upper in entries],
                "thresholds": thresholds, "series": series}
    return _CACHE.get_or_compute(key, compute)



# The value a view classes, as SQL on a value v and the band l of its element (voltage).
VIEW_EXPRESSIONS = {"full": "v.value", "excess": None, "low": "l.lower - v.value", "high": "v.value - l.upper"}


def element_breakdown(store, analysis=None, metric=LOADING, view="full", lower=None, upper=None, scope=FULL_SCOPE,
                      start=None, end=None, scenarios=None, limit=100.0):
    """Which elements make up one class (lower, upper] or one threshold (lower given, upper None) of a distribution:
    per element its id, name, grid and nominal voltage and, for REF and every scenario, the hours with a value in the
    class and its highest value there. Same scope, time range and switched-off equipment as `distribution`, so the
    hours of an element sum to the bar or curve point it was opened from."""
    if metric not in (LOADING, VOLTAGE):
        raise ValueError("metric must be loading or voltage")
    if view not in VIEW_EXPRESSIONS or (metric == LOADING and view in ("low", "high")) or (
            metric == VOLTAGE and view == "excess"):
        raise ValueError("unknown view for this metric")
    if lower is not None and upper is not None and upper <= lower:
        raise ValueError("the class must end above its start")
    expression = "v.value - {:.9g}".format(limit) if view == "excess" else VIEW_EXPRESSIONS[view]
    db = store.db
    key = ("elements", store.path, database_revision(db), analysis, metric, view, lower, upper, scope, start, end,
           tuple(scenarios) if scenarios else None, limit)

    def compute():
        analysis_id = resolve_analysis(db, analysis)
        index = scenario_index(store, analysis)
        chosen = [s for s in index["scenarios"] if s["qds"] and (not scenarios or s["id"] in scenarios)]
        runs_of, references = [], {}
        for scenario in chosen:
            row = db.execute("SELECT * FROM scenarios WHERE id=?", (scenario["id"],)).fetchone()
            runs = _runs(db, scenario["id"])
            _ids, chosen_outages, _windows, _equipment = _outage_context(store, row)
            references.setdefault(runs["REF"], scenario)
            runs_of.append((scenario["id"], scenario.get("name") or scenario["id"], runs["OUTAGE"], off_windows(chosen_outages)))
        series = [("REF" if len(references) == 1 else "REF:" + run, "REF" if len(references) == 1 else
                   "REF {}".format(number), run, None) for number, run in enumerate(references, 1)] + runs_of
        nominal = dict(db.execute("SELECT element_id, nominal_kv FROM elements WHERE assessment_id=?",
                                  (analysis_id,))) if _has_table(db, "elements") else {}
        elements, listed = {}, []
        where, extra = "", []
        if lower is not None:
            where += " AND (" + expression + ") > ?"
            extra.append(lower)
        if upper is not None:
            where += " AND (" + expression + ") <= ?"
            extra.append(upper)
        if start is not None:
            where += " AND v.t>=?"
            extra.append(start)
        if end is not None:
            where += " AND v.t<=?"
            extra.append(end)
        join = (" LEFT JOIN element_limits l ON l.run_id=se.run_id AND l.element_id=se.element_id"
                " AND l.metric_id=se.metric_id") if metric == VOLTAGE else ""
        for ident, name, run_id, switched_off in series:
            kept = _elements(db, analysis_id, run_id, metric, scope, switched_off)
            step = _run_step(db, run_id)[0]
            listed.append({"id": ident, "name": name, "run_id": run_id})
            if not kept or not step:
                continue
            condition, chosen_ids = kept.condition()
            rows = values.query(
                db, run_id,
                "SELECT se.element_id, COUNT(*), MAX(v.value), MIN(v.value) FROM analysis_series se JOIN analysis_values v"
                " ON v.series_id = se.id" + join + " WHERE se.run_id=? AND se.metric_id=? AND v.value IS NOT NULL"
                + condition + where + " GROUP BY se.element_id",
                (run_id, metric, *chosen_ids, *extra), named=False)
            names = {row[0]: (row[1], row[2]) for row in db.execute(
                "SELECT id, name, path FROM analysis_elements WHERE run_id=?", (run_id,))}
            for element_id, count, highest, lowest in rows:
                entry = elements.get(element_id)
                if entry is None:
                    name_of, path = names.get(element_id, (element_id, ""))
                    entry = elements[element_id] = {"id": element_id, "name": name_of, "grid": grid_name(path),
                                                    "nominal_kv": nominal.get(element_id), "series": {}}
                entry["series"][ident] = {"hours": count * step, "max": highest, "min": lowest}
        ordered = sorted(elements.values(), key=lambda e: (-max(v["hours"] for v in e["series"].values()), e["name"]))
        return {"metric": metric, "view": view, "lower": lower, "upper": upper, "series": listed,
                "elements": ordered}
    return _CACHE.get_or_compute(key, compute)
