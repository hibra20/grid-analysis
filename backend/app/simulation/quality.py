"""Quality of a QDS run: at how many time steps the load flow converged.

The criterion is the one of the source evaluation (gridlens_runtime.read_qds): a time step at which no line or
transformer has a loading value means the load flow failed there; a branch out of operation leaves only its own
series without a value. pf_run_times already holds the highest branch loading per time (NULL when no branch has
a value), so the figure needs no scan of the raw values and works for every imported database.

Separately, steps at which single series have no valid value (de-energised parts, invalid numbers) are counted
from gl_values; they do not make the load flow unconverged but limit what the step says.
"""

LOADING = "loading"


def run_quality(db, run_id):
    """{steps, converged, not_converged, not_converged_times, steps_with_missing, step_seconds, first, last}
    for one run, or None when the run has no per-time figures (older import). `converged` and `not_converged`
    are None when the run records no branch loading, so convergence cannot be judged."""
    steps, failed, first, last = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(loading_max IS NULL), 0), MIN(t), MAX(t) FROM pf_run_times WHERE run_id=?",
        (run_id,)).fetchone()
    if not steps:
        return None
    judged = failed < steps or db.execute(
        "SELECT 1 FROM analysis_series WHERE run_id=? AND metric_id=? LIMIT 1", (run_id, LOADING)).fetchone() is not None
    times = [t for (t,) in db.execute(
        "SELECT t FROM pf_run_times WHERE run_id=? AND loading_max IS NULL ORDER BY t", (run_id,))] if judged and failed else []
    # IN (subquery) makes SQLite search gl_values by its primary key (result_id first); a JOIN let it scan the
    # whole table, which holds every n-1 cell as well (2.7 million rows: 0.2 s per run instead of 0.05 ms).
    missing = db.execute(
        "SELECT COUNT(DISTINCT t) FROM gl_values WHERE result_id IN "
        "(SELECT id FROM gl_results WHERE analysis_run_id=? AND kind='QDS') AND state='invalid_or_missing'",
        (run_id,)).fetchone()[0] if _has_table(db, "gl_values") else 0
    return {
        "run_id": run_id,
        "steps": steps,
        "converged": steps - failed if judged else None,
        "not_converged": failed if judged else None,
        "not_converged_times": times,
        "steps_with_missing": missing,
        "step_seconds": (last - first) // (steps - 1) if steps > 1 else None,
        "first": first,
        "last": last,
    }


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
