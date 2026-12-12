"""Quality of a QDS run: at how many time steps the load flow converged.

The criterion is the one of the source evaluation (gridlens_runtime.read_qds): a time step at which no line or
transformer has a loading value means the load flow failed there; a branch out of operation leaves only its own
series without a value. run_times already holds the highest branch loading per time (NULL when no branch has
a value), so the figure needs no scan of the raw values and works for every imported database.

Separately, steps at which single series have no valid value (de-energised parts, invalid numbers) are counted
from result_values; they do not make the load flow unconverged but limit what the step says.

The expected time steps come from the study, not from the rows present: the period of the analysis (assessments)
on the regular grid of the run (the most frequent spacing of its rows). Steps missing before the first row, between
rows and after the last row are counted apart; the period end itself is not expected (whether the run writes a row
there is not known), so a missing step is certain and never an artefact of the end.
"""

from app.simulation.names import has_table

LOADING = "loading"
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


def run_quality(db, run_id):
    """{steps, converged, not_converged, not_converged_times, steps_with_missing, step_seconds, first, last,
    convergence_source} for one run, or None when the run has no per-time figures (older import). `converged` and
    `not_converged` are None when the run records no branch loading, so convergence cannot be judged.

    `convergence_source` says what the figure rests on: "solver" when the import read PowerFactory's own per-step
    flag (b:noconv) as well, "derived" when only the presence of branch loading values was checked."""
    steps, failed, first, last = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(loading_max IS NULL), 0), MIN(t), MAX(t) FROM run_times WHERE run_id=?",
        (run_id,)).fetchone()
    if not steps:
        return None
    judged = failed < steps or db.execute(
        "SELECT 1 FROM analysis_series WHERE run_id=? AND metric_id=? LIMIT 1", (run_id, LOADING)).fetchone() is not None
    times = [t for (t,) in db.execute(
        "SELECT t FROM run_times WHERE run_id=? AND loading_max IS NULL ORDER BY t", (run_id,))] if judged and failed else []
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
    flag = db.execute(
        "SELECT MAX(json_extract(metadata, '$.nonconverged_flag')) FROM assessment_results WHERE analysis_run_id=? AND kind='QDS'",
        (run_id,)).fetchone()[0] if _has_table(db, "assessment_results") else None
    return {
        "convergence_source": "solver" if flag else "derived",
        "run_id": run_id,
        "steps": steps,
        "converged": steps - failed if judged else None,
        "not_converged": failed if judged else None,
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


def n1_quality(db, scenario_id):
    """Coverage of the n-1 and (n-1)' sweep of a scenario: study times requested, calculated and missing, cells that
    could not be read, the recording limits (cells inside them are not recorded: they are OK only where the limit
    proves it) and the status PowerFactory gave; None for a kind that was not calculated."""
    import json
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
            "missing": len(meta.get("missing_times") or []) or max(0, len(requested) - len(calculated)),
            "unreadable_cells": meta.get("unreadable_cells") or 0,
            "recording_limits": meta.get("recording_limits"),
        }
    return found
