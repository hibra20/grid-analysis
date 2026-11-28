"""Expected time steps from the study period and the n-1 coverage of a scenario."""

from app.simulation.quality import expected_steps, nominal_step

H = 3600


def test_steps_missing_before_inside_and_after_the_rows_are_counted():
    times = [2 * H, 3 * H, 6 * H, 7 * H]
    assert nominal_step(times) == H
    # Study period [0, 10 h): expected 0 h ... 9 h = 10 steps; two before, two inside (4 h, 5 h), two after (8 h, 9 h).
    expected, before, inside, after, gaps = expected_steps(times, H, (0, 10 * H))
    assert (expected, before, inside, after) == (10, 2, 2, 2)
    assert gaps == [[3 * H, 6 * H]]


def test_without_the_study_period_only_the_holes_between_rows_count():
    assert expected_steps([0, H, 3 * H], H)[:4] == (4, 0, 1, 0)
    assert expected_steps([], None)[:4] == (0, 0, 0, 0)
