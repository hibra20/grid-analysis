"""Result quality: converged and unconverged time steps per run, through the real import path."""

import math

from app.simulation import across, quality
from app.simulation.store import ScenarioStore
from tests import large_dataset
from tests.large_dataset import YEAR_START, Model

FAILED_HOURS = range(30, 33)  # three hours without a load-flow solution in the case run


class Diverging(Model):
    """No branch and no busbar has a value at FAILED_HOURS while the planned outage is active (OUTAGE run only).
    It records no b:noconv flag, so only the missing loading values show the failed steps."""

    records_noconv = False

    def _failed(self, t, active):
        return bool(active) and (t - YEAR_START) // 3600 in FAILED_HOURS

    def loading(self, i, t, active=()):
        return math.nan if self._failed(t, active) else super().loading(i, t, active)

    def voltage(self, i, t, active=()):
        return math.nan if self._failed(t, active) else super().voltage(i, t, active)


def test_unconverged_steps_are_counted_per_run(tmp_path):
    path = tmp_path / 'quality.sqlite3'
    model = Diverging(20, 1, 0, 24, spacing=48)
    outage = model.outages[0]
    # The case run covers the whole period; the outage covers hours 20..44, the failed hours lie inside it.
    outage.starttime, outage.endtime = YEAR_START + 20 * 3600, YEAR_START + 45 * 3600 - 1
    large_dataset.build(path, model=model, period_hours=72, settings={'qds_period': 'configured'})
    store = ScenarioStore(path)
    try:
        figures = across.scenario_index(store)['scenarios'][0]['quality']
        ref, case = figures['REF'], figures['OUTAGE']
        assert ref['steps'] == case['steps'] == 72
        assert ref['converged'] == 72 and ref['not_converged'] == 0 and ref['not_converged_times'] == []
        assert case['not_converged'] == len(FAILED_HOURS) and case['converged'] == 72 - len(FAILED_HOURS)
        assert case['not_converged_times'] == [YEAR_START + h * 3600 for h in FAILED_HOURS]
        # A step that did not converge is one state of the step: its values are not counted as missing cells as well.
        assert case['steps_with_missing'] == 0
        assert case['step_seconds'] == 3600
        # This model records no b:noconv column: convergence is derived from the loading values only.
        assert ref['convergence_source'] == case['convergence_source'] == 'derived'
        assert quality.run_quality(store.db, 'no such run') is None
    finally:
        store.close()


def test_powerfactory_convergence_flag_is_the_source_when_recorded(tmp_path):
    path = tmp_path / 'flagged.sqlite3'
    large_dataset.build(path, branches=4, cases=1, contingencies=0, window=24)
    store = ScenarioStore(path)
    try:
        figures = across.scenario_index(store)['scenarios'][0]['quality']
        assert figures['REF']['convergence_source'] == figures['OUTAGE']['convergence_source'] == 'solver'
        assert figures['OUTAGE']['not_converged'] == 0
        # The flag column is a status of the run, never a series of an element.
        assert store.db.execute("SELECT COUNT(*) FROM analysis_series WHERE metric_id LIKE '%noconv%'").fetchone()[0] == 0
    finally:
        store.close()
