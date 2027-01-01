"""Read-only across-scenarios aggregation of stored loading series and LODF values.

Nothing here writes to the database or changes how results are calculated. Per
line and scenario the loading is reduced to a few numbers; classification into
severity bands happens in the frontend (frontend/src/config/loadingBands.ts).

Definitions
- scenario value: maximum OUTAGE loading inside the scenario's outage windows.
- window base:    maximum REF loading inside the same windows (like for like).
- delta:          the coincident change of largest magnitude inside the windows: max over the time steps of
                  |OUTAGE(t) - REF(t)| with its sign, in percentage points; only time steps where both runs have a
                  value count. `delta_up` is the largest coincident increase, `delta_time` the time of `delta`,
                  `delta_pairs` the number of time steps compared. None when no time step has both values.
- maxima_delta:   scenario value minus window base: the difference of two maxima that may lie at different times,
                  never a coincident change.
- base:           maximum REF loading over the full period (per line).
- hours_over:     time above each limit in the OUTAGE run, related to the whole
                  simulation period (not to the number of scenarios).
- exceedance:     for equipment beyond a limit in the windows, OUTAGE(t) against REF(t) at every time step (_side): what
                  the frontend decides the cause from, with the rules of the calculation package.
- deenergised_hours: time in the windows at which a busbar has no voltage while REF has one. A busbar without voltage
                  is a finding of its own, no undervoltage: such a time step counts in no voltage figure.
Equipment a scenario switches off is not assessed while it is off: inside the windows of its own outages, not inside
those of the other outages of the scenario. In service at none of these time steps it is flagged `outaged` and carries
no value for that scenario; otherwise it is flagged `outaged_partly`, and its figures cover the time steps at which it
carries load (the rule of the calculation package, core/compare.py).

Lazy by design: `scenario_index` is cheap (no samples are read), `scenario_cells` reduces
one scenario with a handful of grouped queries and is cached, so a very large database is
only read for the scenarios and the moments the dashboard actually asks for.
`across_scenarios` composes both for callers that want everything at once.

Analyses: every import of a PowerFactory run is one analysis (`assessments`); the dashboard evaluates the
scenarios of one analysis at a time (by default the newest), never a mix of several imports. Each scenario
takes its outage windows and equipment from its own provenance, not from the file-wide catalog that every
import replaces. Scenarios saved without an analysis form the group `UNASSIGNED`.

Equipment: branches (lines, transformers) are evaluated by loading. Busbars are
evaluated by voltage against the limits stored with the results (`buses`);
without stored limits no violation is derived.
"""

import json
import sqlite3
from datetime import datetime, timezone

from app.core.cache import TTLCache
from app.simulation import quality, values
from app.simulation.grids import FULL_SCOPE, grid_name, in_scope
from app.simulation.store import case_description, database_revision, outage_key
from app.simulation.names import has_table

LOADING = "loading"
VOLTAGE = "voltage"
DEFAULT_LIMITS = (100.0, 110.0, 120.0)
# The permissible voltage band in p.u. unless the dashboard asks for another one (frontend/src/config/assessment.ts).
DEFAULT_BAND = (0.9, 1.1)
# Below this voltage (p.u.) a busbar is de-energised: PowerFactory reports 0 or no number for it. The import stores no
# value there; files imported before that hold the number, so every voltage figure leaves it out as well.
ENERGISED_MIN_PU = 0.1
# Version of the reduced cells of a scenario (scenario_cells): cells of another version are reduced again.
CELLS_VERSION = 5
# Results of a saved scenario never change; the caches only spare repeated reads.
_CELLS_CACHE = TTLCache(max_entries=256, ttl_seconds=3600)
# Calculation states of a run, best first (run_notes / analysis_runs.status).
RUN_STATUS_ORDER = {"completed": 0, "incomplete": 1, "not_converged": 2, "failed": 3}
# The group of scenarios saved without an analysis.
UNASSIGNED = "unassigned"


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


# Every value of one metric of one run: the series of the run, each read as one contiguous range.
_VALUES = (
    " FROM analysis_series se JOIN analysis_values v ON v.series_id = se.id"
    " WHERE se.run_id=? AND se.metric_id=? AND v.value IS NOT NULL"
)


def _span_clause(span):
    """SQL bound of the values to a time range [start, end] (epoch seconds, either may be None)."""
    if not span:
        return "", []
    start, end = span
    sql, params = "", []
    if start is not None:
        sql += " AND v.t>=?"
        params.append(start)
    if end is not None:
        sql += " AND v.t<=?"
        params.append(end)
    return sql, params


def clip_windows(windows, span):
    """The outage windows inside a time range. A scenario whose windows all lie outside it keeps one window that holds
    no time step, so that nothing of it is read as an assessment of the range (no window would mean every step)."""
    if not span:
        return windows
    start, end = span
    clipped = [(max(lo, start) if start is not None else lo, min(hi, end) if end is not None else hi) for lo, hi in windows]
    clipped = [(lo, hi) for lo, hi in clipped if lo <= hi]
    if windows and not clipped:
        return [(1, 0)]
    if not windows and span:
        return [(start if start is not None else -62135596800, end if end is not None else 253402300799)]
    return clipped


def _window_expr(windows):
    """SQL condition 'v.t lies inside one of the outage windows' (always true without windows)."""
    if not windows:
        return "1", []
    parts, params = [], []
    for start, end in windows:
        parts.append("(v.t>=? AND v.t<=?)")
        params += [start, end]
    return " OR ".join(parts), params


def _window_clause(windows):
    expr, params = _window_expr(windows)
    return ("", []) if not windows else (" AND (" + expr + ")", params)


def _step_hours(n, t0, t1):
    """Time step of a series in hours, from its first and last time and the number of values."""
    return (t1 - t0) / (n - 1) / 3600 if n > 1 else 0.0


def per_unit(unit):
    return (unit or "").replace(".", "").strip().lower() == "pu"


def _energised(db, run_id):
    """SQL condition 'the busbar has a voltage' for the voltage values of a run."""
    return f" AND v.value>={ENERGISED_MIN_PU}" if per_unit(_voltage_unit(db, run_id)) else ""


def _run_step_hours(db, run_id):
    """Time step of a run in hours from its own time steps; None for a run without them. A busbar without voltage or a
    branch switched off for a while has fewer values than the run has time steps, so its own number of values says
    nothing about the time step."""
    step = quality.nominal_step([t for (t,) in db.execute("SELECT t FROM run_times WHERE run_id=? ORDER BY t", (run_id,))])
    return None if step is None else step / 3600


def _voltage_range(db, run_id, windows=None, elements=None, span=None):
    """{busbar: [lowest, highest]} inside the windows and the time range; only of `elements` when they are given."""
    clause, params = _window_clause(windows)
    bound, bound_params = _span_clause(span)
    chosen, ids = _element_clause(elements)
    rows = values.query(
        db, run_id, "SELECT se.element_id, MIN(v.value) lo, MAX(v.value) hi" + _VALUES + _energised(db, run_id) + clause + bound
        + chosen + " GROUP BY se.element_id ORDER BY se.element_id",
        (run_id, VOLTAGE, *params, *bound_params, *ids),
    )
    return {element_id: [lo, hi] for element_id, lo, hi in rows}


def _element_clause(elements):
    return ("", []) if elements is None else (" AND se.element_id IN " + values.IDS, [values.IdList(elements)])


def _voltage_limits(db, run_id):
    rows = db.execute(
        "SELECT element_id, lower, upper FROM element_limits WHERE run_id=? AND metric_id=?",
        (run_id, VOLTAGE),
    )
    return {row["element_id"]: [row["lower"], row["upper"]] for row in rows}


def _voltage_unit(db, run_id):
    row = db.execute("SELECT unit FROM analysis_metrics WHERE run_id=? AND id=?", (run_id, VOLTAGE)).fetchone()
    return row["unit"] if row else None


def _hours_outside(db, run_id, span=None):
    """Per busbar: hours outside the stored voltage band over the whole simulation period (or the time range)."""
    bound, bound_params = _span_clause(span)
    rows = values.query(
        db, run_id,
        "SELECT se.element_id, COUNT(*) n, MIN(v.t) t0, MAX(v.t) t1, "
        "SUM(CASE WHEN v.value < COALESCE(l.lower,-1e9) OR v.value > COALESCE(l.upper,1e9) THEN 1 ELSE 0 END) bad"
        + _VALUES.replace(" WHERE", " JOIN element_limits l"
                          " ON l.run_id=se.run_id AND l.element_id=se.element_id AND l.metric_id=se.metric_id WHERE")
        + _energised(db, run_id) + bound + " GROUP BY se.element_id ORDER BY se.element_id",
        (run_id, VOLTAGE, *bound_params),
    )
    step = _run_step_hours(db, run_id)
    # Unpacked by position: 100,000 rows read by column name cost more than the query.
    return {element_id: (bad or 0) * (_step_hours(n, t0, t1) if step is None else step) for element_id, n, t0, t1, bad in rows}


def _loading_stats(db, run_id, windows, limits, span=None):
    """One grouped pass per run: full and in-window maximum, hours above each limit, period (all within the time range
    when one is given)."""
    expr, wparams = _window_expr(windows)
    bound, bound_params = _span_clause(span)
    over = ",".join("SUM(CASE WHEN v.value>? THEN 1 ELSE 0 END)" for _ in limits)
    rows = values.query(
        db, run_id,
        "SELECT se.element_id, COUNT(*) n, MIN(v.t) t0, MAX(v.t) t1, MAX(v.value) full_max, "
        "MAX(CASE WHEN " + expr + " THEN v.value END) win_max, " + over + _VALUES + bound
        + " GROUP BY se.element_id ORDER BY se.element_id",
        (*wparams, *limits, run_id, LOADING, *bound_params),
    )
    result, run_step = {}, _run_step_hours(db, run_id)
    for element_id, n, t0, t1, full_max, win_max, *counts in rows:
        step = _step_hours(n, t0, t1)
        result[element_id] = {
            "full_max": full_max,
            "win_max": win_max,
            "hours_over": [(c or 0) * (step if run_step is None else run_step) for c in counts],
            "period": n * step,
        }
    return result


def analyses(db):
    """Every analysis of the file with its scenario count, newest first; scenarios without one form UNASSIGNED."""
    found = [
        {**dict(row), "calculation_types": json.loads(row["calculation_types"] or "[]")}
        for row in db.execute(
            "SELECT COALESCE(NULLIF(json_extract(a.configuration,'$.analysis_name'),''), "
            "a.project || ' - ' || a.native_run_id) AS name, a.id, a.native_run_id, a.project, a.study_case, "
            "a.engine_version, a.created_at, a.mode, a.status, "
            "a.source_system, a.calculation_types, a.period_start, a.period_end, "
            "(SELECT COUNT(*) FROM scenarios s WHERE s.analysis_id = a.id) AS scenarios "
            "FROM assessments a ORDER BY a.created_at DESC, a.rowid DESC"
        )
    ]
    unassigned = db.execute("SELECT COUNT(*) FROM scenarios WHERE analysis_id IS NULL").fetchone()[0]
    if unassigned:
        found.append({"id": UNASSIGNED, "native_run_id": None, "project": None, "study_case": None,
                      "engine_version": None, "created_at": None, "mode": None, "status": "unknown",
                      "source_system": "PowerFactory", "calculation_types": ["QDS"], "period_start": None,
                      "period_end": None, "scenarios": unassigned})
    return found


def default_analysis(db):
    """The newest analysis that has a scenario (it may still be importing), else UNASSIGNED, else None."""
    row = db.execute(
        "SELECT a.id FROM assessments a WHERE EXISTS (SELECT 1 FROM scenarios s WHERE s.analysis_id = a.id) "
        "ORDER BY a.created_at DESC, a.rowid DESC LIMIT 1"
    ).fetchone()
    if row is not None:
        return row[0]
    if db.execute("SELECT 1 FROM scenarios WHERE analysis_id IS NULL LIMIT 1").fetchone():
        return UNASSIGNED
    return None


def resolve_analysis(db, analysis=None):
    return default_analysis(db) if analysis is None else analysis


def _scenario_rows(db, analysis=None):
    """Scenarios of one analysis in the order they were saved (default: the newest analysis).

    UNASSIGNED keeps the earlier rule for scenarios without an analysis: the newest wins when a name was
    calculated more than once.
    """
    analysis = resolve_analysis(db, analysis)
    if analysis is None:
        return []
    if analysis != UNASSIGNED:
        return db.execute("SELECT * FROM scenarios WHERE analysis_id=? ORDER BY rowid", (analysis,)).fetchall()
    seen, rows = set(), []
    for row in db.execute("SELECT * FROM scenarios WHERE analysis_id IS NULL ORDER BY created_at DESC"):
        if row["name"] in seen:
            continue
        seen.add(row["name"])
        rows.append(row)
    rows.reverse()
    return rows


def current_run_ids(db, analysis=None):
    """Ids of the runs the dashboard offers for one analysis (default: the newest): the runs of its scenarios, plus
    its runs no scenario links to yet (a reference stored before its first scenario).
    None for a file without scenarios tables: everything is offered.
    """
    try:
        analysis = resolve_analysis(db, analysis)
        scenarios = {row["id"] for row in _scenario_rows(db, analysis)}
        linked = db.execute("SELECT scenario_id, run_id FROM scenario_runs").fetchall()
        if analysis in (None, UNASSIGNED):
            unlinked = {row["id"] for row in db.execute(
                "SELECT id FROM analysis_runs WHERE id NOT IN (SELECT run_id FROM scenario_runs) "
                "AND id NOT IN (SELECT analysis_run_id FROM assessment_results WHERE analysis_run_id IS NOT NULL)")}
        else:
            unlinked = {row["analysis_run_id"] for row in db.execute(
                "SELECT analysis_run_id FROM assessment_results WHERE assessment_id=? AND analysis_run_id IS NOT NULL "
                "AND analysis_run_id NOT IN (SELECT run_id FROM scenario_runs)", (analysis,))}
    except sqlite3.OperationalError:
        return None
    return {row["run_id"] for row in linked if row["scenario_id"] in scenarios} | unlinked


def _runs(db, scenario_id):
    return {
        r["kind"]: r["run_id"]
        for r in db.execute("SELECT run_id, kind FROM scenario_runs WHERE scenario_id=?", (scenario_id,))
    }


def _scenario_provenance(store, scenario_id):
    row = store.db.execute("SELECT payload FROM scenario_provenance WHERE scenario_id=?", (scenario_id,)).fetchone()
    return json.loads(row[0]) if row else {}


def _scenario_catalog(store, scenario_id):
    """The catalog the scenario was calculated with: its own provenance, else the file-wide catalog."""
    catalog = _scenario_provenance(store, scenario_id)
    return catalog if "outages" in catalog else (store.catalog() or {})


def _outage_context(store, row):
    outages = {o["id"]: o for o in _scenario_catalog(store, row["id"]).get("outages", [])}
    ids = json.loads(row["outages"])
    chosen = [outages[i] for i in ids if i in outages]
    windows = [(o["start"], o["end"]) for o in chosen if o.get("start") is not None and o.get("end") is not None]
    equipment = {o["equipment_name"] for o in chosen if o.get("equipment_name")}
    return ids, chosen, windows, equipment


def _equipment_keys(outage):
    """Paths of the equipment an outage switches off; its name where the file has no paths."""
    return set(outage.get("equipment_paths") or ()) or {outage.get("equipment_name") or ""} - {""}


def off_windows(outages):
    """{equipment key: [(start, end)]}: what the outages switch off, each with the windows of its own outages. An outage
    without dates counts all the time (None)."""
    found = {}
    for outage in outages:
        for key in _equipment_keys(outage):
            found.setdefault(key, []).append((outage.get("start"), outage.get("end")))
    return found


def windows_off(off, name, path):
    """The windows of off_windows in which one piece of equipment is switched off; empty when none of them names it."""
    return off.get(path) or off.get(name) or []


def is_off(off, name, path, t):
    """Whether its own planned outages switch the equipment off at t, both ends of a window included."""
    return any((start is None or start <= t) and (end is None or t <= end) for start, end in windows_off(off, name, path))


def elements_off(db, scenario_id):
    """[(element id, start, end)]: the equipment of the master data the scenario switches off, each with the windows of its
    own outages; (None, None) without dates. Empty for a scenario stored without its outages."""
    row = db.execute("SELECT s.analysis_id, s.outages, p.payload FROM scenarios s JOIN scenario_provenance p ON p.scenario_id = s.id "
                     "WHERE s.id=?", (scenario_id,)).fetchone()
    if row is None:
        return []
    ids = set(json.loads(row[1]))
    off = off_windows([outage for outage in json.loads(row[2]).get("outages", []) if outage["id"] in ids])
    return [(element, start, end) for element, name, path in db.execute(
        "SELECT element_id, name, path FROM elements WHERE assessment_id=? AND (" + values.sqlite_in("path") + " OR "
        + values.sqlite_in("name") + ")", (row[0], *[json.dumps(sorted(off))] * 2)) for start, end in windows_off(off, name, path)]


def back_in_service(outages):
    """{equipment key: [(first, last)]}: the time inside the windows of the other outages at which the equipment is not
    switched off by its own ones. Equipment that is off during all of it is left out."""
    found = {}
    for key, own in off_windows(outages).items():
        if any(start is None or end is None for start, end in own):
            continue
        rest = [(o["start"], o["end"]) for o in outages
                if o.get("start") is not None and o.get("end") is not None and key not in _equipment_keys(o)]
        for start, end in own:  # off in [start, end); dates are whole seconds
            rest = [(low, high) for first, last in rest
                    for low, high in ((first, min(last, start - 1)), (max(first, end), last)) if low <= high]
        if rest:
            found[key] = sorted(set(rest))
    return found


def _native_evaluations(db):
    """{scenario id: kinds of native results (n-1, (n-1)')} of every analysis; empty without the native tables."""
    if not has_table(db, 'assessment_results'):
        return {}
    kinds = {}
    for scenario_id, kind in db.execute(
            "SELECT DISTINCT assessment_id || '-' || case_id, kind FROM assessment_results WHERE kind IN ('n-1', \"(n-1)'\")"):
        kinds.setdefault(scenario_id, set()).add(kind)
    # A fixed order, independent of how the rows were stored (a restored archive writes them anew).
    return {scenario_id: [k for k in ("n-1", "(n-1)'") if k in found] for scenario_id, found in kinds.items()}


def scenario_index(store, analysis=None):
    """Every scenario of one analysis (default: the newest) with what they switch off and which evaluations exist.
    Reads no samples.

    A scenario without a REF and an OUTAGE run (n-1 only, no QDS) is listed as well, with `qds` false: the
    time-series views leave it out, the scenario catalogue and the n-1 views offer it.
    """
    db = store.db
    analysis = resolve_analysis(db, analysis)
    rows = _scenario_rows(db, analysis)
    catalog = _scenario_catalog(store, rows[0]["id"]) if rows else (store.catalog() or {})
    lodf_keys = {r["outage_key"] for r in db.execute("SELECT DISTINCT outage_key FROM lodf")}
    undefined = {r["outage_key"]: r["reason"] for r in db.execute("SELECT outage_key, reason FROM lodf_undefined")}
    native = _native_evaluations(db)
    scenarios = []
    for row in rows:
        runs = _runs(db, row["id"])
        qds = "REF" in runs and "OUTAGE" in runs
        ids, chosen, _windows, _equipment = _outage_context(store, row)
        off, back = off_windows(chosen), back_in_service(chosen)
        # Off during every window of the scenario; the values, which are not read here, can show more (`outaged`).
        outaged = [element_id for element_id, name, path in db.execute(
            "SELECT id, name, path FROM analysis_elements WHERE run_id=? AND ("
            + values.sqlite_in("path") + " OR " + values.sqlite_in("name") + ")",
            (runs["OUTAGE"], json.dumps(sorted(off)), json.dumps(sorted(off))))
            if windows_off(off, name, path) and not windows_off(back, name, path)] if off and "OUTAGE" in runs else []
        run_ids = [runs[kind] for kind in ("REF", "OUTAGE") if kind in runs]
        statuses = [r[0] for r in db.execute(
            "SELECT COALESCE(n.status, a.status) FROM analysis_runs a LEFT JOIN run_notes n ON n.run_id = a.id "
            "WHERE a.id IN ({})".format(",".join("?" * len(run_ids))), run_ids)] if run_ids else []
        scenarios.append(
            {
                "id": row["id"],
                "name": row["name"],
                # Free text of the case from the case manager (None: none given, or a file written before it was kept).
                "description": case_description(_scenario_provenance(store, row["id"])),
                # Which evaluations this scenario has: the QDS pair (REF and OUTAGE) and the native n-1 sweeps.
                "qds": qds,
                "evaluations": (["qds"] if qds else []) + native.get(row["id"], []),
                # The worst calculation status of its REF and OUTAGE run (None without any QDS run).
                "status": max(statuses, key=lambda status: RUN_STATUS_ORDER.get(status, len(RUN_STATUS_ORDER)))
                if statuses else None,
                "outages": [
                    {
                        "id": o["id"],
                        "name": o["name"],
                        "equipment_name": o.get("equipment_name"),
                        "start": o.get("start"),
                        "end": o.get("end"),
                    }
                    for o in chosen
                ],
                "outaged_element_ids": outaged,
                "has_lodf": outage_key(ids) in lodf_keys,
                # why there is no LODF: not defined for this outage (and the reason), or None
                "lodf_note": undefined.get(outage_key(ids)),
                # How many time steps of each run converged (see app/simulation/quality.py).
                "quality": {kind: quality.run_quality(db, runs[kind]) if kind in runs else None for kind in ("REF", "OUTAGE")},
                "n1_quality": quality.n1_quality(db, row["id"]),
            }
        )
    return {
        "analysis": analysis,
        "scenarios": scenarios,
        "period": catalog.get("period"),
        "has_lodf": any(s["has_lodf"] for s in scenarios if s["qds"]),
    }


def quality_timeline(store, analysis=None, cells=60):
    """The quality strip of one analysis (default: the newest) over its REF and OUTAGE runs, see quality.timeline,
    and the planned outages that do not act as planned in them (quality.outage_findings)."""
    db = store.db
    runs_of, findings = {}, []
    for row in _scenario_rows(db, analysis):
        runs = _runs(db, row["id"])
        chosen = [runs[kind] for kind in ("REF", "OUTAGE") if kind in runs]
        if chosen:  # a scenario with only n-1 results has no load flow over time to judge
            runs_of[row["id"]] = chosen
        if len(chosen) == 2:
            findings += [{"scenario": row["id"], "name": row["name"], **finding}
                         for finding in quality.outage_findings(db, *chosen, _outage_context(store, row)[1])]
    return {**quality.timeline(db, runs_of, cells), "outage_findings": findings}


def _scenario_lodf_stamp(db, scenario_id):
    """When the LODF of this scenario's outages was calculated (None without LODF): a later LODF run of other
    outages leaves the summary of this scenario valid."""
    row = db.execute("SELECT outages FROM scenarios WHERE id=?", (scenario_id,)).fetchone()
    if row is None:
        return None
    key = outage_key(json.loads(row[0]))
    return db.execute("SELECT MAX(computed_at) FROM lodf WHERE outage_key=?", (key,)).fetchone()[0]


def _reintensify(db, scenario_id, cells, limit):
    """The intensities of prepared cells above another first limit, read from the stored values."""
    runs = _runs(db, scenario_id)
    windows = [tuple(window) for window in cells.get("windows") or []]
    out = loading_intensity(db, runs["OUTAGE"], windows, limit) if "OUTAGE" in runs else {}
    ref = loading_intensity(db, runs["REF"], windows, limit) if "REF" in runs else {}
    if "OUTAGE" in runs and "REF" in runs:
        service = service_steps(db, runs["OUTAGE"], LOADING, cells["back_in_service"])
        for run, found in ((runs["OUTAGE"], out), (runs["REF"], ref)):
            _intensity_in_service(found, _service_figures(db, run, LOADING, windows, service, limit), _run_step_hours(db, run))
    for line in cells["lines"]:
        cell = line["cell"]
        # A planned disconnection masks OUTAGE values, while its REF remains a valid comparison.
        cell["ref_window_intensity"] = ref[line["id"]][1] if line["id"] in ref else None
        if cell.get("outaged"):
            continue
        found = out.get(line["id"])
        cell["intensity"], cell["window_intensity"] = found if found else (None, None)
    cells["intensity_limit"] = limit


def _prepared_cells(db, scenario_id, limits, *, band=DEFAULT_BAND, decode=json.loads):
    """Reuse the imported evaluation while its LODF is current, including for custom loading limits."""
    row = db.execute(
        "SELECT limits,payload FROM scenario_cells WHERE scenario_id=? AND lodf_stamp IS ?",
        (scenario_id, _scenario_lodf_stamp(db, scenario_id)),
    ).fetchone()
    if row is None:
        return None
    stored, cells = json.loads(row[0]), decode(row[1])
    if cells.get("cells_version") != CELLS_VERSION:
        return None  # prepared by an earlier version, without figures of today
    if cells.get("intensity_limit") != limits[0]:
        _reintensify(db, scenario_id, cells, limits[0])
        _compare_loading(db, _runs(db, scenario_id), cells, limits[0])
    if cells["voltage_band"] != list(band):
        _compare_voltage(db, _runs(db, scenario_id), cells, band)
    if list(limits) == stored:
        return cells

    # Only hours_over depends on these thresholds. Preserve missing and switched-off
    # series, the outage-window extremes, voltage assessment and element ordering.
    active = [line for line in cells["lines"] if line["cell"]["hours_over"] is not None]
    if not active:
        return cells
    if all(limit in stored for limit in limits):
        indices = [stored.index(limit) for limit in limits]
        for line in active:
            hours = line["cell"]["hours_over"]
            line["cell"]["hours_over"] = [hours[i] for i in indices]
        return cells

    run = _runs(db, scenario_id).get("OUTAGE")
    if not run:
        return None
    counts = ",".join("SUM(CASE WHEN v.value>? THEN 1 ELSE 0 END)" for _ in limits)
    sql = "SELECT se.element_id,COUNT(*),MIN(v.t),MAX(v.t)," + counts + _VALUES + " GROUP BY se.element_id"
    by_element = {line["id"]: line["cell"] for line in active}
    for cell in by_element.values():
        cell["hours_over"] = None
    run_step = _run_step_hours(db, run)
    for element, n, start, end, *above in values.query(db, run, sql, (*limits, run, LOADING), named=False):
        cell = by_element.get(element)
        if cell is not None:
            step = _step_hours(n, start, end) if run_step is None else run_step
            cell["hours_over"] = [count * step for count in above]
    return cells


def scenario_cells(store, scenario_id, limits=DEFAULT_LIMITS, span=None, band=DEFAULT_BAND):
    """Per element the reduced values of one scenario (cached); None for an unknown scenario.

    Read from scenario_cells when the script prepared it, otherwise reduced from the stored values. With a time
    range `span` (start, end) everything is reduced within it: the outage windows are cut to it and the whole-period
    figures cover only the range; prepared cells do not apply then. `band` is the permissible voltage band in p.u.;
    voltages in kV keep the limits stored with them.
    """
    db = store.db
    key = (store.path, database_revision(store.db), scenario_id, tuple(limits), span, tuple(band))
    if span:
        return _CELLS_CACHE.get_or_compute(
            key, lambda: _with_nominal_kv(db, scenario_id, _scenario_cells(store, scenario_id, limits, span=span, band=band)))
    return _CELLS_CACHE.get_or_compute(
        key,
        lambda: _with_nominal_kv(db, scenario_id,
                                 _prepared_cells(db, scenario_id, limits, band=band)
                                 or _scenario_cells(store, scenario_id, limits, band=band)),
    )


def _with_nominal_kv(db, scenario_id, cells, nominal_by_analysis=None):
    """The nominal voltage of every element from its analysis' master data (None when it was not stored)."""
    if cells is None:
        return None
    row = db.execute("SELECT analysis_id FROM scenarios WHERE id=?", (scenario_id,)).fetchone()
    analysis = row[0] if row else None
    if nominal_by_analysis is None:
        nominal_by_analysis = {}
    if analysis not in nominal_by_analysis:
        nominal_by_analysis[analysis] = dict(db.execute(
            "SELECT element_id, nominal_kv FROM elements WHERE assessment_id=?", (analysis,)))
    nominal = nominal_by_analysis[analysis]
    for item in cells["lines"] + cells["buses"]:
        item["nominal_kv"] = nominal.get(item["id"])
    return cells


# Above this many elements per scenario the dashboard receives the relevant ones only (relevant_cells).
FULL_LIST_LIMIT = 5000
# Kept in addition to the rule-based ones: the highest loadings, the largest changes, the largest voltage deviations.
TOP_PER_FIGURE = 500


def relevant_cells(cells, warning=80.0, band=DEFAULT_BAND, margin=0.01, top=TOP_PER_FIGURE):
    """The cells of a large scenario reduced to what any verdict or key figure of the dashboard depends on.

    Branches: switched off, at or above the warning loading in the scenario or in REF inside the window, any time
    above a limit, and the `top` highest loadings and largest changes. Busbars: outside or within `margin` of the
    band in the scenario or REF, any time outside it or without voltage, and the `top` largest deviations. A scenario with at most
    FULL_LIST_LIMIT elements is returned unchanged. `listing` says what was left out, so it is never mistaken for
    missing data.
    """
    if cells is None or len(cells["lines"]) + len(cells["buses"]) <= FULL_LIST_LIMIT:
        return cells
    lower, upper = band

    def loading_rule(item):
        cell = item["cell"]
        return (cell.get("outaged") or cell.get("outaged_partly") or (cell.get("value") or 0) >= warning or (cell.get("window_base") or 0) >= warning
                or any(hours > 0 for hours in cell.get("hours_over") or ()))  # hours above each limit

    def deviation(rng):
        return max(lower - rng[0], rng[1] - upper) if rng else float("-inf")

    def voltage_rule(item):
        cell = item["cell"]
        return (cell.get("outaged") or cell.get("outaged_partly") or (cell.get("hours_outside") or 0) > 0 or cell.get("deenergised_hours")
                or deviation(cell.get("out")) > -margin or deviation(cell.get("ref")) > -margin)

    lines, buses = cells["lines"], cells["buses"]
    keep_lines = {id(item) for item in lines if loading_rule(item)}
    keep_lines.update(id(item) for item in sorted(lines, key=lambda i: i["cell"].get("value") or float("-inf"), reverse=True)[:top])
    keep_lines.update(id(item) for item in sorted(lines, key=lambda i: abs(i["cell"].get("delta") or 0), reverse=True)[:top])
    keep_buses = {id(item) for item in buses if voltage_rule(item)}
    keep_buses.update(id(item) for item in sorted(buses, key=lambda i: deviation(i["cell"].get("out")), reverse=True)[:top])
    listed_lines = [item for item in lines if id(item) in keep_lines]
    listed_buses = [item for item in buses if id(item) in keep_buses]
    return {**cells, "lines": listed_lines, "buses": listed_buses, "listing": {
        "lines": len(lines), "buses": len(buses), "listed_lines": len(listed_lines), "listed_buses": len(listed_buses),
        "warning": warning, "band": [lower, upper], "margin": margin, "top": top,
    }}


def prepare_cells(store, scenario_id, limits=DEFAULT_LIMITS, stats=None):
    """Reduce a just-saved scenario once and store the result for the dashboard (called by the script).

    Inside the caller's open transaction the summary is committed together with the scenario, so the
    dashboard never lists the scenario without it and never reduces it a second time. `stats` maps run ids to the
    figures the bridge computed while importing those runs (app/simulation/prepared.py); a figure they do not
    hold is read from the stored values.
    """
    cells = _scenario_cells(store, scenario_id, limits, stats)
    if cells is None:
        return False
    row = (scenario_id, json.dumps(list(limits)), _scenario_lodf_stamp(store.db, scenario_id), json.dumps(cells))
    if store.db.in_transaction:
        store.db.execute("INSERT OR REPLACE INTO scenario_cells VALUES(?,?,?,?)", row)
    else:
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO scenario_cells VALUES(?,?,?,?)", row)
    return True


def _window_table(db, run_id, windows, metric=LOADING, elements=None, service=None):
    """Every value of one metric of a run inside the windows as an Arrow table (element_id, t, value); only of `elements`
    when they are given. A busbar without voltage has no value. Of equipment the scenario switches off, only the time steps
    at which it is in service (`service`, see service_steps)."""
    clause, params = _window_clause(windows)
    chosen, ids = _element_clause(elements)
    live = _energised(db, run_id) if metric == VOLTAGE else ""
    table = _value_table(db, run_id, "SELECT se.element_id AS element_id, v.t AS t, v.value AS value" + _VALUES + live + clause
                         + chosen, (run_id, metric, *params, *ids))
    if service is None:
        return table
    import pyarrow as pa
    import pyarrow.compute as pc
    mine = pc.is_in(table["element_id"], pa.array(_in_service(service), table["element_id"].type))
    return pa.concat_tables([table.filter(pc.invert(mine)),
                             table.filter(mine).join(service, keys=["element_id", "t"], join_type="left semi").select(table.column_names)])


def service_steps(db, out_run, metric, back):
    """(element_id, t) of every time step at which equipment the scenario switches off for a while is in service, as an Arrow
    table; None when there is no such equipment. `back` = {element: [[first, last]]} (back_in_service). In service means
    with a voltage, or with a loading above NO_LOAD: PowerFactory can switch it on one step after the end of its outage."""
    if not back:
        return None
    import pyarrow as pa
    table = _window_table(db, out_run, sorted({tuple(window) for windows in back.values() for window in windows}), metric, sorted(back))
    least = quality.NO_LOAD if metric == LOADING else 0.0
    rows = [row for row, (element, t, value) in enumerate(zip(*(table[name].to_pylist() for name in ("element_id", "t", "value"))))
            if abs(value) > least and any(first <= t <= last for first, last in back[element])]
    return table.take(pa.array(rows, pa.int64())).select(["element_id", "t"])


def _in_service(service):
    """The elements of service_steps."""
    return [] if service is None else service.column("element_id").unique().to_pylist()


def _service_figures(db, run_id, metric, windows, service, limit=None):
    """{element: (lowest, highest value, sum above `limit`)} of a run over the time steps of `service`; (None, None, 0) for
    an element without a value there."""
    found = dict.fromkeys(_in_service(service), (None, None, 0.0))
    if not found:
        return found
    table = _window_table(db, run_id, windows, metric, sorted(found), service)
    for element, value in zip(table["element_id"].to_pylist(), table["value"].to_pylist()):
        low, high, above = found[element]
        found[element] = (value if low is None else min(low, value), value if high is None else max(high, value),
                          above + (max(value - limit, 0.0) if limit is not None else 0.0))
    return found


def _intensity_in_service(intensity, figures, step):
    """Put the intensity of `figures` (_service_figures) in the place of the one over the whole windows."""
    for element, (_low, _high, above) in figures.items():
        if element in intensity:
            intensity[element] = intensity[element][0], above * (step or 0.0)


def _value_table(db, run_id, sql, params):
    import pyarrow as pa
    table = values.query_arrow(db, run_id, sql, params)
    if table is not None:
        return table.select(["element_id", "t", "value"])
    rows = values.query(db, run_id, sql, params, named=False)
    return pa.table({"element_id": pa.array([row[0] for row in rows], pa.string()),
                     "t": pa.array([row[1] for row in rows], pa.float64()),
                     "value": pa.array([row[2] for row in rows], pa.float64())})


def coincident_changes(db, ref_run, out_run, windows, metric=LOADING, service=None):
    """Per element the coincident change OUTAGE(t) - REF(t) of a metric (loading in pp, voltage in its unit) inside the
    outage windows, only where both runs have a value at the same time step: {element: (largest increase, its time,
    largest decrease, its time, pairs)}. Empty without windows: a scenario without a known window has no time steps to
    compare."""
    if not windows:
        return {}
    import pyarrow.compute as pc
    ref = _window_table(db, ref_run, windows, metric).rename_columns(["element_id", "t", "ref"])
    out = _window_table(db, out_run, windows, metric, service=service)
    joined = out.join(ref, keys=["element_id", "t"], join_type="inner")
    if joined.num_rows == 0:
        return {}
    joined = joined.append_column("change", pc.subtract(joined["value"], joined["ref"]))
    grouped = joined.group_by("element_id").aggregate([("change", "max"), ("change", "min"), ("change", "count")])
    # The first time step of each extreme, without a Python loop over the time steps.
    extremes = joined.join(grouped.select(["element_id", "change_max", "change_min"]), keys="element_id")
    first = {}
    for column in ("change_max", "change_min"):
        at = extremes.filter(pc.equal(extremes["change"], extremes[column])).group_by("element_id").aggregate(
            [("t", "min")])
        first[column] = dict(zip(at["element_id"].to_pylist(), at["t_min"].to_pylist()))
    return {element: (high, first["change_max"].get(element), low, first["change_min"].get(element), count)
            for element, high, low, count in zip(grouped["element_id"].to_pylist(), grouped["change_max"].to_pylist(),
                                                 grouped["change_min"].to_pylist(), grouped["change_count"].to_pylist())}


def _side(beyond, reference, value, ref, sign):
    """Expressions of one side of a limit per time step: how far a new violation lies beyond it (REF is inside it at that
    time step, or beyond the other side), by how much a violation of REF grows, and whether REF has no value."""
    import pyarrow.compute as pc
    known = pc.is_valid(ref)
    inside = pc.and_(known, pc.invert(pc.fill_null(reference, False)))
    change = pc.subtract(value, ref) if sign > 0 else pc.subtract(ref, value)
    return (pc.and_(beyond, inside), pc.if_else(pc.and_(beyond, pc.fill_null(reference, False)), change, None),
            pc.and_(beyond, pc.invert(known)))


def exceedances(db, ref_run, out_run, windows, metric, limits, service=None):
    """OUTAGE against REF at every time step in the windows at which OUTAGE is beyond a limit.

    `limits` = {element: (lower, upper)}, either may be None. {element: (below, above)}, each None without a violation of
    that side, else {"new": largest violation at a time step at which REF is not beyond that side (None: none), "worse":
    largest change away from the limit where REF is beyond it as well (None: none), "unreferenced": time steps at which
    REF has no value}. These are the statuses NEW, WORSENED and NOT COMPARABLE of the calculation package.
    """
    if not limits:
        return {}
    import pyarrow as pa
    import pyarrow.compute as pc
    ids = sorted(limits)
    out = _window_table(db, out_run, windows, metric, ids, service)
    bounds = pa.table({"element_id": pa.array(ids, pa.string()), "lower": pa.array([limits[i][0] for i in ids], pa.float64()),
                       "upper": pa.array([limits[i][1] for i in ids], pa.float64())})
    out = out.join(bounds, keys="element_id")
    out = out.filter(pc.or_(pc.fill_null(pc.less(out["value"], out["lower"]), False),
                            pc.fill_null(pc.greater(out["value"], out["upper"]), False)))
    if out.num_rows == 0:
        return {}
    ref = _window_table(db, ref_run, windows, metric, sorted(set(out["element_id"].to_pylist()))).rename_columns(["element_id", "t", "ref"])
    joined = out.join(ref, keys=["element_id", "t"], join_type="left outer").combine_chunks()
    value, base = joined["value"], joined["ref"]
    columns, wanted = {"element_id": joined["element_id"]}, []
    for name, limit, compare, sign in (("below", joined["lower"], pc.less, -1), ("above", joined["upper"], pc.greater, 1)):
        beyond = pc.fill_null(compare(value, limit), False)
        new, worse, unreferenced = _side(beyond, compare(base, limit), value, base, sign)
        size = pc.subtract(value, limit) if sign > 0 else pc.subtract(limit, value)
        columns.update({name: pc.cast(beyond, pa.int64()), name + "_new": pc.if_else(new, size, None), name + "_worse": worse,
                        name + "_open": pc.cast(unreferenced, pa.int64())})
        wanted += [(name, "sum"), (name + "_new", "max"), (name + "_worse", "max"), (name + "_open", "sum")]
    found = {}
    for row in pa.table(columns).group_by("element_id").aggregate(wanted).to_pylist():
        found[row["element_id"]] = tuple(
            {"new": row[name + "_new_max"], "worse": row[name + "_worse_max"], "unreferenced": row[name + "_open_sum"]}
            if row[name + "_sum"] else None for name in ("below", "above"))
    return found


def _compare_loading(db, runs, cells, limit):
    """The exceedance of every branch above `limit` inside the windows, compared with REF at the same time steps."""
    above = {line["id"]: line for line in cells["lines"] if (line["cell"]["value"] or 0) > limit}
    found = exceedances(db, runs["REF"], runs["OUTAGE"], cells["windows"], LOADING, {element: (None, limit) for element in above},
                        service_steps(db, runs["OUTAGE"], LOADING, cells["back_in_service"]))
    for line in cells["lines"]:
        side = found.get(line["id"], (None, None))[1]
        # `ref_beyond`: REF is above the limit at some time step of the period, so the outage worsens a known overload.
        line["cell"]["exceedance"] = None if side is None else {**side, "ref_beyond": (line["ref_full"] or 0) > limit}


def _compare_voltage(db, runs, cells, band):
    """The exceedance of every busbar outside its band inside the windows, per side of the band. The band is `band` for
    voltages in p.u., otherwise the limits stored with the results."""
    limits = {}
    for bus in cells["buses"]:
        lower, upper = band if per_unit(cells["voltage_unit"]) else bus["limits"] or (None, None)
        out = None if bus["cell"]["outaged"] else bus["cell"]["out"]
        if out and ((lower is not None and out[0] < lower) or (upper is not None and out[1] > upper)):
            limits[bus["id"]] = lower, upper
    found = exceedances(db, runs["REF"], runs["OUTAGE"], cells["windows"], VOLTAGE, limits,
                        service_steps(db, runs["OUTAGE"], VOLTAGE, cells["back_in_service"]))
    whole = _voltage_range(db, runs["REF"], elements=sorted(found), span=cells["span"]) if found else {}
    for bus in cells["buses"]:
        below, above = found.get(bus["id"], (None, None))
        if below is None and above is None:
            bus["cell"]["exceedance"] = None
            continue
        (lower, upper), ref = limits[bus["id"]], whole.get(bus["id"])
        bus["cell"]["exceedance"] = {
            "below": below and {**below, "ref_beyond": bool(ref) and ref[0] < lower},
            "above": above and {**above, "ref_beyond": bool(ref) and ref[1] > upper}}
    cells["voltage_band"] = list(band)


def deenergised_hours(db, ref_run, out_run, windows):
    """{busbar: hours in the windows without voltage in OUTAGE while REF has one}. Time steps that did not converge, or at
    which no busbar has a voltage, say nothing about a single one."""
    import pyarrow as pa
    import pyarrow.compute as pc
    clause, params = _window_clause(windows)
    live = _energised(db, out_run).replace(" AND ", " OR NOT ")
    dark = _value_table(db, out_run, "SELECT se.element_id AS element_id, v.t AS t, v.value AS value"
                        + _VALUES.replace("v.value IS NOT NULL", "(v.value IS NULL" + live + ")") + clause,
                        (out_run, VOLTAGE, *params))
    if dark.num_rows == 0:
        return {}
    blind = quality.not_converged_times(db, out_run) + [t for (t,) in db.execute(
        "SELECT t FROM run_times WHERE run_id=? AND voltage_max IS NULL", (out_run,))]
    dark = dark.filter(pc.invert(pc.is_in(dark["t"], pa.array(blind, dark["t"].type))))
    if dark.num_rows == 0:
        return {}
    ref = _window_table(db, ref_run, windows, VOLTAGE, sorted(set(dark["element_id"].to_pylist())))
    lost = dark.select(["element_id", "t"]).join(ref.select(["element_id", "t"]), keys=["element_id", "t"], join_type="left semi")
    step = _run_step_hours(db, out_run) or 0.0
    return {row["values"]: row["counts"] * step for row in pc.value_counts(lost["element_id"]).to_pylist()}


def _coincident_fields(change):
    """The cell fields of a coincident change (coincident_changes) or of none."""
    if change is None:
        return {"delta": None, "delta_up": None, "delta_time": None, "delta_pairs": 0}
    high, high_t, low, low_t, pairs = change
    larger_up = abs(high) >= abs(low)
    moment = high_t if larger_up else low_t
    return {"delta": high if larger_up else low, "delta_up": high,
            "delta_time": None if moment is None else _iso(moment), "delta_pairs": pairs}


def loading_intensity(db, run_id, windows, limit, span=None):
    """Per branch the overload intensity above `limit` in PP·h: sum of (loading - limit) over the time steps above it,
    times the time step of the series; over the whole period and inside the outage windows. A step without a value adds
    nothing (the intensity is then a lower bound: `hours_over` and the quality view name the missing steps)."""
    expr, wparams = _window_expr(windows)
    bound, bound_params = _span_clause(span)
    rows = values.query(
        db, run_id,
        "SELECT se.element_id, COUNT(*) n, MIN(v.t) t0, MAX(v.t) t1, "
        "SUM(CASE WHEN v.value>? THEN v.value-? ELSE 0 END), "
        "SUM(CASE WHEN (" + expr + ") AND v.value>? THEN v.value-? ELSE 0 END)" + _VALUES + bound + " GROUP BY se.element_id",
        (limit, limit, *wparams, limit, limit, run_id, LOADING, *bound_params), named=False)
    found, run_step = {}, _run_step_hours(db, run_id)
    for element_id, n, t0, t1, whole, window in rows:
        step = _step_hours(n, t0, t1) if run_step is None else run_step
        found[element_id] = ((whole or 0.0) * step, (window or 0.0) * step)
    return found


def _branch_rows(elements, ref, out, switched, lodf, changes=None, intensity=None):
    """Branch cells of one scenario and the simulated period; busbars are handled separately. `switched` = {element: whether it
    is in service for a part of the windows} of the equipment the scenario switches off."""
    changes = changes or {}
    out_intensity, ref_intensity = intensity or ({}, {})
    lines, period_hours = [], 0.0
    for element_id, ref_stats in ref.items():
        element = elements.get(element_id)
        if element is None or element["type"] not in ("line", "transformer"):
            continue  # busbars are assessed by voltage, everything else has no loading assessment
        outaged = switched.get(element_id) is False
        mine = out.get(element_id)
        value = mine["win_max"] if mine else None
        base = ref_stats["win_max"]
        period_hours = max(period_hours, mine["period"] if mine else 0.0)
        lines.append(
            {
                "id": element_id,
                "name": element["name"],
                "class_name": element["className"],
                "type": element["type"],
                "grid": grid_name(element["path"]),
                "ref_full": ref_stats["full_max"],
                "cell": {
                    "outaged": outaged,
                    "outaged_partly": switched.get(element_id, False),
                    "hours_over": None if outaged or not mine else mine["hours_over"],
                    "value": None if outaged else value,
                    "window_base": base,
                    "maxima_delta": None if outaged or value is None or base is None else value - base,
                    **_coincident_fields(None if outaged else changes.get(element_id)),
                    "intensity": None if outaged or element_id not in out_intensity else out_intensity[element_id][0],
                    "window_intensity": None if outaged or element_id not in out_intensity
                    else out_intensity[element_id][1],
                    "ref_window_intensity": ref_intensity[element_id][1] if element_id in ref_intensity else None,
                    "lodf": lodf.get(element_id),
                },
            }
        )
    return lines, period_hours


def _prepared(stats, run_id, figure, *args):
    """A figure the bridge computed while importing the run, or None when it has to be read from the values."""
    found = stats.get(run_id) if stats else None
    return None if found is None else getattr(found, figure)(*args)


def _voltage_change_fields(change):
    """The coincident voltage change of a busbar (coincident_changes on VOLTAGE): the largest rise and drop at the same
    time step and their times; None without a pair."""
    if change is None:
        return {"delta_up": None, "delta_up_time": None, "delta_down": None, "delta_down_time": None, "delta_pairs": 0}
    high, high_t, low, low_t, pairs = change
    return {"delta_up": high, "delta_up_time": None if high_t is None else _iso(high_t), "delta_down": low,
            "delta_down_time": None if low_t is None else _iso(low_t), "delta_pairs": pairs}


def _bus_rows(db, runs, windows, elements, switched, unit, stats=None, span=None, service=None):
    volt_ref = _prepared(stats, runs["REF"], "voltage_range", windows)
    volt_ref = _voltage_range(db, runs["REF"], windows) if volt_ref is None else volt_ref
    volt_out = _prepared(stats, runs["OUTAGE"], "voltage_range", windows)
    volt_out = _voltage_range(db, runs["OUTAGE"], windows) if volt_out is None else volt_out
    volt_hours = _prepared(stats, runs["OUTAGE"], "hours_outside")
    volt_hours = _hours_outside(db, runs["OUTAGE"], span) if volt_hours is None else volt_hours
    band = _voltage_limits(db, runs["OUTAGE"])
    for run, ranges in ((runs["REF"], volt_ref), (runs["OUTAGE"], volt_out)):
        ranges.update({element: None if low is None else [low, high] for element, (low, high, _above) in
                       _service_figures(db, run, VOLTAGE, windows, service).items()})
    changes = coincident_changes(db, runs["REF"], runs["OUTAGE"], windows, VOLTAGE, service)
    dark = deenergised_hours(db, runs["REF"], runs["OUTAGE"], windows)
    buses = []
    # A busbar without voltage during the whole window has no range, but is listed for what it is.
    for element_id in [*volt_out, *sorted(set(dark) - set(volt_out))]:
        rng = volt_out.get(element_id)
        element = elements.get(element_id)
        if element is None:
            continue
        outaged = switched.get(element_id) is False
        buses.append(
            {
                "id": element_id,
                "name": element["name"],
                "class_name": element["className"],
                "type": element["type"],
                "grid": grid_name(element["path"]),
                "unit": unit,
                "limits": band.get(element_id),
                "cell": {
                    "outaged": outaged,
                    "outaged_partly": switched.get(element_id, False),
                    "ref": volt_ref.get(element_id),
                    "out": rng,
                    "hours_outside": volt_hours.get(element_id),
                    "deenergised_hours": 0.0 if element_id in switched else dark.get(element_id, 0.0),
                    **_voltage_change_fields(None if outaged else changes.get(element_id)),
                },
            }
        )
    return buses


def _scenario_cells(store, scenario_id, limits, stats=None, span=None, band=DEFAULT_BAND):
    db = store.db
    row = db.execute("SELECT * FROM scenarios WHERE id=?", (scenario_id,)).fetchone()
    runs = _runs(db, scenario_id) if row else {}
    if row is None or "REF" not in runs or "OUTAGE" not in runs:
        return None
    ids, chosen, windows, _equipment = _outage_context(store, row)
    off, rest = off_windows(chosen), back_in_service(chosen)
    if span:
        windows, stats = clip_windows(windows, span), None
        rest = {key: clip_windows(parts, span) for key, parts in rest.items()}
    lodf = {
        r["element_id"]: r["lodf"]
        for r in db.execute("SELECT element_id, lodf FROM lodf WHERE outage_key=?", (outage_key(ids),))
    }
    elements = {
        e["id"]: e
        for e in db.execute("SELECT id, name, className, type, path FROM analysis_elements WHERE run_id=?", (runs["OUTAGE"],))
    }
    ref = _prepared(stats, runs["REF"], "loading_stats", windows, limits)
    ref = _loading_stats(db, runs["REF"], windows, limits, span) if ref is None else ref
    out = _prepared(stats, runs["OUTAGE"], "loading_stats", windows, limits)
    out = _loading_stats(db, runs["OUTAGE"], windows, limits, span) if out is None else out
    # {element: whether its own outages leave it in service for a part of the windows, and it is}
    switched = {i: False for i, e in elements.items() if windows_off(off, e["name"], e["path"])}
    back = {i: [list(part) for part in parts] for i in switched
            if (parts := windows_off(rest, elements[i]["name"], elements[i]["path"]))}
    service = {metric: service_steps(db, runs["OUTAGE"], metric, back) for metric in (LOADING, VOLTAGE)}
    for steps in service.values():
        switched.update(dict.fromkeys(_in_service(steps), True))
    changes = coincident_changes(db, runs["REF"], runs["OUTAGE"], windows, service=service[LOADING])
    intensity = (loading_intensity(db, runs["OUTAGE"], windows, limits[0], span),
                 loading_intensity(db, runs["REF"], windows, limits[0], span))
    for run, stored, above in ((runs["OUTAGE"], out, intensity[0]), (runs["REF"], ref, intensity[1])):
        figures = _service_figures(db, run, LOADING, windows, service[LOADING], limits[0])
        _intensity_in_service(above, figures, _run_step_hours(db, run))
        for element in figures.keys() & stored.keys():
            stored[element]["win_max"] = figures[element][1]
    lines, period_hours = _branch_rows(elements, ref, out, switched, lodf, changes, intensity)
    unit = _voltage_unit(db, runs["OUTAGE"])
    cells = {
        "cells_version": CELLS_VERSION,
        "intensity_limit": limits[0],
        "windows": [list(window) for window in windows],
        "back_in_service": back,
        "scenario_id": scenario_id,
        "period_hours": period_hours,
        "voltage_unit": unit,
        "lines": lines,
        "buses": _bus_rows(db, runs, windows, elements, switched, unit, stats, span, service[VOLTAGE]),
        "span": list(span) if span else None,
    }
    _compare_loading(db, runs, cells, limits[0])
    _compare_voltage(db, runs, cells, band)
    return cells


def merge_cells(index, cells_by_scenario, limits=DEFAULT_LIMITS):
    """Assemble the combined payload from the index and the per-scenario results."""
    lines, buses, period_hours, voltage_unit = {}, {}, 0.0, None
    scenarios = [s for s in index["scenarios"] if cells_by_scenario.get(s["id"])]
    for scenario in scenarios:
        part = cells_by_scenario[scenario["id"]]
        period_hours = max(period_hours, part["period_hours"])
        voltage_unit = voltage_unit or part["voltage_unit"]
        for item in part["lines"]:
            entry = lines.setdefault(
                item["id"],
                {k: item.get(k) for k in ("id", "name", "class_name", "type", "grid", "nominal_kv")} | {"base": None, "cells": {}},
            )
            if entry["base"] is None or (item["ref_full"] is not None and item["ref_full"] > entry["base"]):
                entry["base"] = item["ref_full"]
            entry["cells"][scenario["id"]] = item["cell"]
        for item in part["buses"]:
            entry = buses.setdefault(
                item["id"],
                {k: item.get(k) for k in ("id", "name", "class_name", "type", "grid", "nominal_kv", "unit", "limits")} | {"cells": {}},
            )
            if entry["limits"] is None:
                entry["limits"] = item["limits"]
            entry["cells"][scenario["id"]] = item["cell"]
    ordered_lines = sorted(lines.values(), key=lambda line: line["name"].casefold())
    ordered_buses = sorted(buses.values(), key=lambda bus: bus["name"].casefold())
    return {
        "scenarios": scenarios,
        "lines": ordered_lines,
        "buses": ordered_buses,
        "voltage_unit": voltage_unit,
        "has_lodf": any(s["has_lodf"] for s in scenarios),
        "period_hours": period_hours,
        "period": index["period"],
        "limits": list(limits),
    }


def across_scenarios(store, limits=DEFAULT_LIMITS, analysis=None):
    """Everything at once for one analysis: the index plus the cells of every scenario."""
    index = scenario_index(store, analysis)
    cells = {s["id"]: scenario_cells(store, s["id"], limits) for s in index["scenarios"] if s["qds"]}
    return merge_cells(index, cells, limits)
