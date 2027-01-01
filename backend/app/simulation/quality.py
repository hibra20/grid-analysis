"""Quality of a QDS run: at how many time steps the load flow converged.

Only PowerFactory says whether a load flow converged: its per-step flag b:noconv, which the import stores as
not_converged_times. Nothing is derived from the values; a run without the flag has unknown convergence.

Separately, steps at which single series have no valid value (branches without a loading, invalid numbers) are counted
from result_values; they do not make the load flow unconverged but limit what the step says.

The expected time steps come from the study, not from the rows present: the period of the analysis (assessments)
on the regular grid of the run (the most frequent spacing of its rows). Steps missing before the first row, between
rows and after the last row are counted apart; the period end itself is not expected (whether the run writes a row
there is not known), so a missing step is certain and never an artefact of the end.
"""

import json

from app.simulation import values
from app.simulation.names import has_table

# A spacing of at least this many grid steps leaves at least one time step without a row.
GAP_FACTOR = 1.5


def nominal_step(times):
    """The grid step of a run in seconds: the most frequent spacing of consecutive rows (of equally frequent ones the
    smallest); None for fewer than two rows."""
    counts = {}
    for earlier, later in zip(times, times[1:]):
        if later > earlier:
            counts[later - earlier] = counts.get(later - earlier, 0) + 1
    if not counts:
        return None
    most = max(counts.values())
    return min(step for step, count in counts.items() if count == most)


def expected_steps(times, step, period=None):
    """(expected, missing before, missing inside, missing after, gaps) of a run's rows on its grid: expected from the
    study period [start, end) when known, else from the first to the last row; gaps [(after, before)] of the interior
    holes (epoch seconds of the rows around them)."""
    if not times or not step:
        return len(times), 0, 0, 0, []
    inside, gaps = 0, []
    for earlier, later in zip(times, times[1:]):
        if later - earlier >= GAP_FACTOR * step:
            inside += int(round((later - earlier) / step)) - 1
            gaps.append([earlier, later])
    before = after = 0
    start, end = period or (None, None)
    if start is not None and times[0] - start >= step:
        before = int(round((times[0] - start) / step))
    if end is not None and end - step - times[-1] >= step:
        after = int(round((end - step - times[-1]) / step))
    return len(times) + before + inside + after, before, inside, after, gaps


def _convergence(db, run_id):
    """(whether PowerFactory's flag was read, the time steps it marks as not converged) of one run."""
    flag, recorded = (db.execute(
        "SELECT json_extract(metadata, '$.nonconverged_flag'), json_extract(metadata, '$.not_converged_times') "
        "FROM assessment_results WHERE analysis_run_id=? AND kind='QDS' ORDER BY 1 DESC LIMIT 1",
        (run_id,)).fetchone() if _has_table(db, "assessment_results") else None) or (None, None)
    return flag, json.loads(recorded or "[]") if flag else []


def not_converged_times(db, run_id):
    return _convergence(db, run_id)[1]


def run_quality(db, run_id):
    """{steps, converged, not_converged, not_converged_times, steps_with_missing, step_seconds, first, last,
    convergence_source} for one run, or None when the run has no per-time figures (older import).

    `convergence_source` is "solver" when the import read PowerFactory's per-step flag (b:noconv), else "none":
    then `converged` and `not_converged` are None."""
    steps, first, last = db.execute("SELECT COUNT(*), MIN(t), MAX(t) FROM run_times WHERE run_id=?", (run_id,)).fetchone()
    if not steps:
        return None
    flag, times = _convergence(db, run_id)
    # IN (subquery) makes SQLite search result_values by its primary key (result_id first); a JOIN let it scan the
    # whole table, which holds every n-1 cell as well (2.7 million rows: 0.2 s per run instead of 0.05 ms).
    missing = db.execute(
        "SELECT COUNT(DISTINCT t) FROM result_values WHERE result_id IN "
        "(SELECT id FROM assessment_results WHERE analysis_run_id=? AND kind='QDS') AND state='invalid_or_missing'",
        (run_id,)).fetchone()[0] if _has_table(db, "result_values") else 0
    stamps = [t for (t,) in db.execute("SELECT t FROM run_times WHERE run_id=? ORDER BY t", (run_id,))]
    grid = nominal_step(stamps)
    period = db.execute(
        "SELECT a.period_start, a.period_end FROM assessment_results r JOIN assessments a ON a.id=r.assessment_id "
        "WHERE r.analysis_run_id=? LIMIT 1", (run_id,)).fetchone() if _has_table(db, "assessments") else None
    expected, before, inside, after, gaps = expected_steps(stamps, grid, tuple(period) if period else None)
    return {
        "convergence_source": "solver" if flag else "none",
        "run_id": run_id,
        "steps": steps,
        "converged": steps - len(times) if flag else None,
        "not_converged": len(times) if flag else None,
        "not_converged_times": times,
        "steps_with_missing": missing,
        "step_seconds": grid,
        "expected_steps": expected,
        "missing_steps": expected - steps,
        "missing_before": before,
        "missing_inside": inside,
        "missing_after": after,
        "gaps": gaps,
        "expected_from": "study period" if period and period[0] is not None else "first to last row",
        "first": first,
        "last": last,
    }


def _has_table(db, name):
    return has_table(db, name)


# States of a slice of the study period, the better one first: a slice shows the worst state inside it.
STRIP_STATES = ("ok", "unknown", "missing", "failed")
_OK, _UNKNOWN, _MISSING, _FAILED = range(4)
# How much a time step heats its slice: without a load-flow solution nothing of it is usable.
_HEAT = (0, 0, .5, 1)


def _step_states(db, run_id):
    """(whether PowerFactory's flag was read, {time: state}) of one run; time steps without a row are missing."""
    figures = run_quality(db, run_id)
    if figures is None:
        return False, {}
    judged = figures["convergence_source"] == "solver"
    states = {t: _OK if judged else _UNKNOWN for (t,) in db.execute("SELECT t FROM run_times WHERE run_id=?", (run_id,))}
    lost, step = [], figures["step_seconds"]
    if step:
        lost += [figures["first"] - k * step for k in range(1, figures["missing_before"] + 1)]
        lost += [figures["last"] + k * step for k in range(1, figures["missing_after"] + 1)]
        lost += [t for after, before in figures["gaps"] for t in range(after + step, before - step // 2, step)]
    if _has_table(db, "result_values"):
        lost += [t for (t,) in db.execute(
            "SELECT DISTINCT t FROM result_values WHERE result_id IN "
            "(SELECT id FROM assessment_results WHERE analysis_run_id=? AND kind='QDS') AND state='invalid_or_missing'",
            (run_id,))]
    states.update(dict.fromkeys(lost, _MISSING))
    states.update(dict.fromkeys(figures["not_converged_times"], _FAILED))
    return judged, states


def timeline(db, runs_of, cells):
    """The study period in at most `cells` slices, each with the worst state of all runs at its time steps and its
    heat, and the scenarios whose convergence PowerFactory has not confirmed. `runs_of`: {scenario id: [run ids]}.

    {start, end (epoch seconds, end exclusive), cells: [state or None for a slice without time steps],
    heat: [0..1 or None, the share of the slice's time steps with problems, missing values counting half],
    steps: {state: number of time steps}, unconfirmed: [scenario ids]}."""
    flagged, worst = {}, {}
    for run_id in dict.fromkeys(run for runs in runs_of.values() for run in runs):  # the REF run is shared
        flagged[run_id], states = _step_states(db, run_id)
        for t, state in states.items():
            worst[t] = max(state, worst.get(t, _OK))
    answer = {
        "start": None, "end": None, "cells": [], "heat": [],
        "steps": {name: 0 for name in STRIP_STATES},
        "unconfirmed": [scenario for scenario, runs in runs_of.items() if not all(flagged[run] for run in runs)],
    }
    if not worst:
        return answer
    times = sorted(worst)
    start, end = times[0], times[-1] + (nominal_step(times) or 1)
    slices = [None] * min(cells, len(times))
    heat, counted = [0] * len(slices), [0] * len(slices)
    for t in times:
        at = (t - start) * len(slices) // (end - start)
        slices[at] = max(worst[t], slices[at] or _OK)
        heat[at] += _HEAT[worst[t]]
        counted[at] += 1
        answer["steps"][STRIP_STATES[worst[t]]] += 1
    answer.update(start=start, end=end, cells=[None if s is None else STRIP_STATES[s] for s in slices],
                  heat=[h / n if n else None for h, n in zip(heat, counted)])
    return answer


# A branch at or below this loading (or with no value) carries no load (OFF_LOADING of the PowerFactory runtime).
NO_LOAD = 0.5


def _component_series(db, run_id, paths):
    """(element id, metric) of the recorded figures of a QDS run for the equipment at `paths`, without voltages."""
    if not paths or not _has_table(db, "result_columns"):
        return set()
    return {(element, metric) for element, metric in db.execute(
        "SELECT DISTINCT element_id, metric FROM result_columns WHERE result_id IN "
        "(SELECT id FROM assessment_results WHERE analysis_run_id=? AND kind='QDS') AND metric<>'voltage' "
        "AND path IN (" + ",".join("?" * len(paths)) + ")", (run_id, *paths))}


def outage_findings(db, ref_run, case_run, outages):
    """Planned outages of one case that do not act as planned, from the stored values of the case and REF.

    persists: its equipment carries no load (and does in REF) right after its window, for `hours`.
    no_effect: its equipment is never off inside its window and no figure of the case differs from REF there.
    Time steps without any loading value in one of the two runs (not converged, empty) say nothing and are left out.
    Equipment that another outage of the case switches off at that time does not count as staying behind.
    """
    blind = {t for (t,) in db.execute(
        "SELECT t FROM run_times WHERE run_id IN (?,?) AND loading_max IS NULL", (ref_run, case_run))}
    times = [t for (t,) in db.execute("SELECT t FROM run_times WHERE run_id=? ORDER BY t", (case_run,))]
    step = nominal_step(times) or 0
    series = {}

    def read(run_id, element, metric):
        if (run_id, element, metric) not in series:
            series[run_id, element, metric] = dict(values.series_window(db, run_id, element, metric, None, None))
        return series[run_id, element, metric]

    found = []
    for outage in outages:
        start, end = outage.get("start"), outage.get("end")
        if start is None or end is None:
            continue
        inside = [t for t in times if start <= t < end and t not in blind]
        if not inside:
            continue
        paths = set(outage.get("equipment_paths") or ())
        pairs = [(read(case_run, *key), read(ref_run, *key)) for key in _component_series(db, case_run, sorted(paths))]

        def off(t):
            return any(abs(case.get(t) or 0) <= NO_LOAD < abs(ref.get(t) or 0) for case, ref in pairs)

        if pairs and any(off(t) for t in inside):  # it was applied; is it back in service afterwards?
            others = [(o["start"], o["end"]) for o in outages
                      if o is not outage and o.get("start") is not None and o.get("end") is not None
                      and paths & set(o.get("equipment_paths") or ())]
            lasting = 0
            for t in times:
                if t < end or t in blind:
                    continue
                if any(begin <= t < finish for begin, finish in others) or not off(t):
                    break
                lasting += step
            if lasting:
                found.append({"outage": outage.get("name"), "finding": "persists", "hours": lasting / 3600})
        elif not values.runs_differ(db, ref_run, case_run, inside[0], inside[-1] + 1):
            found.append({"outage": outage.get("name"), "finding": "no_effect", "hours": None})
    return found


def n1_quality(db, scenario_id):
    """Coverage of the n-1 and (n-1)' sweep of a scenario: study times requested, calculated, missing and left out on
    purpose, load flows calculated and without a solution (None when the import did not record it), cells that could not be read, the recording limits (cells inside them are not recorded: they are OK only where the limit
    proves it) and the status PowerFactory gave; None for a kind that was not calculated."""
    if not _has_table(db, "assessment_results"):
        return {}
    assessment, _sep, case = scenario_id.rpartition('-')
    found = {}
    for kind, status, reason, metadata in db.execute(
            "SELECT kind, status, reason, metadata FROM assessment_results WHERE assessment_id=? AND case_id=? "
            "AND kind IN ('n-1', \"(n-1)'\")", (assessment, case)):
        meta = json.loads(metadata or "{}")
        requested, calculated = meta.get("requested_times") or [], meta.get("calculated_times") or []
        found[kind] = {
            "status": status, "reason": reason, "requested": len(requested), "calculated": len(calculated),
            # Times the flow estimate left out on purpose are not missing.
            "missing": (len(meta["missing_times"]) if meta.get("missing_times") is not None
                        else max(0, len(requested) - len(calculated))),
            "left_out": len(meta.get("left_out_times") or []), "method": meta.get("method"),
            "calculated_loadflows": meta.get("calculated_loadflows"),
            "not_converged_loadflows": meta.get("not_converged_loadflows"),
            "unreadable_cells": meta.get("unreadable_cells") or 0,
            "recording_limits": meta.get("recording_limits"),
        }
    return found
