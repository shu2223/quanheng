"""Tipping points and the value of information of the timing model (design 7.4, 7.5, 13)."""

import random
from typing import Any

import numpy as np
import pytest
from timing_support import FLIGHT, RANGED, make, random_model, raw

from quanheng.timing.evaluate import draw, evaluate
from quanheng.timing.model import INPUT_ORDER, TimingModel
from quanheng.timing.solve import solve_timing
from quanheng.timing.tipping import _find, search_range, tipping_points


def flips_at_value(
    model: TimingModel, draws: Any, winner: str, target: str, value: float, samples: int
) -> bool:
    """Whether pinning the input at `value` and recounting makes the other way lead."""
    points = int(evaluate(model, draws, {target: value}).wait_points.sum())
    return points < samples if winner == "wait" else points > samples


def solved(model: TimingModel, samples: int = 400, seed: int = 2) -> Any:
    return solve_timing(model, samples=samples, seed=seed)


# ---- where a tipping point is looked for ----


def test_the_search_range_of_every_input_of_the_flight_example() -> None:
    model = TimingModel.model_validate(FLIGHT)
    wanted = {
        "now.price": (8_000, 140_000),
        "wait.cost": (0, 140_000),
        "drop.probability": (0, 0.42),
        "drop.size": (0, 42_000),
        "rise.probability": (0, 0.57),
        "rise.size": (0, 140_000 / 42_000),
        "unavailable.probability": (0, 0.15),
        "unavailable.cost": (0, 140_000),
        "plan_change.probability": (0, 1),
        "plan_change.loss": (0, 140_000),
    }
    assert set(wanted) == set(INPUT_ORDER)
    for target, (low, high) in wanted.items():
        assert search_range(model, target) == pytest.approx((low, high)), target


def test_a_drop_as_a_share_is_searched_between_nothing_and_all_of_the_price() -> None:
    model = make(drop={"probability": 0.3, "size": 0.1, "relative": True})
    assert search_range(model, "drop.size") == (0, 1)
    assert search_range(model, "now.price")[0] == 0  # no drop in money to stay above


def test_a_probability_is_searched_up_to_what_the_others_leave_and_not_below_its_own_top() -> None:
    model = make(
        drop={"probability": [0.1, 0.45], "size": 5000},
        rise={"probability": 0.3, "size": 6000},
        unavailable={"probability": 0.2, "cost": 60000},
    )
    assert search_range(model, "drop.probability") == (0, 0.5)
    assert search_range(model, "rise.probability") == (0, pytest.approx(0.35))


def test_the_biggest_amount_is_capped_at_ten_to_the_fifteenth() -> None:
    model = make(
        now={"price": 1e15},
        unavailable={"probability": 0.05, "cost": 1e15},
        drop={"probability": 0.3, "size": 5000},
    )
    assert search_range(model, "wait.cost") == (0, 1e15)


# ---- the worked cases ----


def test_the_tipping_points_of_the_worked_example_come_with_every_input() -> None:
    result = solved(make())
    assert sorted(p.target for p in result.tipping_points) == sorted(INPUT_ORDER)
    assert all(p.new_leader in ("wait", None) for p in result.tipping_points)
    never = {p.target for p in result.tipping_points if p.flips_at is None}
    assert never == {"wait.cost", "unavailable.probability"}


def test_a_flip_beyond_the_search_range_is_not_reported() -> None:
    model = make(
        now={"price": 40_000},
        drop={"probability": [0.1, 0.2], "size": 1_000},
        rise={"probability": 0.5, "size": 1_500},
        unavailable=None,
        plan_change=None,
    )
    result = solved(model)
    assert result.verdict.winner == "now"
    by = {p.target: p for p in result.tipping_points}
    assert by["drop.probability"].flips_at is None  # it would take 0.75; at most 0.5 is possible
    assert by["rise.size"].flips_at is not None


def test_an_input_whose_range_is_too_narrow_to_search_is_left_alone() -> None:
    model = make(
        drop={"probability": 0.999999999999, "size": 100},
        rise=None,
        unavailable={"probability": [0, 1e-12], "cost": 60_000},
        plan_change=None,
    )
    by = {p.target: p for p in solved(model).tipping_points}
    assert by["unavailable.probability"].flips_at is None


def test_a_flip_already_at_the_average_is_said_to_be_there() -> None:
    model = make(
        now={"price": 40_000},
        wait={"cost": 0},
        drop={"probability": 0.5, "size": 26_000},
        rise=None,
        unavailable={"probability": 0.4, "cost": [40_000, 40_000.0001, 140_000]},
        plan_change=None,
    )
    result = solved(model, samples=10_000)
    assert result.verdict.winner == "wait"
    point = next(p for p in result.tipping_points if p.target == "unavailable.cost")
    assert point.flips_at == point.current
    assert point.until is None
    assert point.within_stated_range
    assert point.new_leader == "now"


def test_the_tipping_points_are_ordered_the_stated_range_first_then_nearest() -> None:
    result = solved(TimingModel.model_validate(FLIGHT), samples=500)
    points = result.tipping_points
    seen_outside = False
    seen_never = False
    last = -1.0
    for p in points:
        if p.flips_at is None:
            seen_never = True
            continue
        assert not seen_never  # the ones that never flip are last
        if not p.within_stated_range:
            if not seen_outside:
                last = -1.0
            seen_outside = True
        else:
            assert not seen_outside  # those within the stated range come first
        distance = abs(p.flips_at - p.current) / (p.search_high - p.search_low)
        assert distance >= last - 1e-12
        last = distance


# ---- where the leader changes along the input, on cases made by hand ----


def test_a_flip_that_begins_and_ends_inside_the_range() -> None:
    # Two draws favour waiting past 2, and two before 6: waiting leads on 2 to 6, no more.
    found = _find(
        np.array([2.0]),
        np.array([6.0]),
        fixed_points=0,
        n=2,
        winner="now",
        low=0.0,
        high=10.0,
        current=1.0,
    )
    assert found == (2.0, 6.0)


def test_a_flip_below_the_average_is_found_from_above() -> None:
    found = _find(
        np.array([2.0]),
        np.array([6.0]),
        fixed_points=0,
        n=2,
        winner="now",
        low=0.0,
        high=10.0,
        current=9.0,
    )
    assert found == (6.0, 2.0)


def test_a_flip_that_lasts_to_the_end_of_the_range_has_no_end() -> None:
    found = _find(
        np.array([2.0, 3.0]),
        np.array([]),
        fixed_points=0,
        n=2,
        winner="now",
        low=0.0,
        high=10.0,
        current=1.0,
    )
    assert found == (3.0, None)  # at 2 the draws are split 2:2, only past 3 does waiting lead


def test_where_the_average_already_flips_it_is_the_average() -> None:
    found = _find(
        np.array([2.0]),
        np.array([6.0]),
        fixed_points=0,
        n=2,
        winner="now",
        low=0.0,
        high=10.0,
        current=4.0,
    )
    assert found == (4.0, None)


def test_a_leader_that_never_loses_its_lead_has_nothing_to_report() -> None:
    assert (
        _find(
            np.array([]),
            np.array([]),
            fixed_points=2,
            n=1,
            winner="wait",
            low=0.0,
            high=1.0,
            current=0.5,
        )
        is None
    )


def test_a_tie_is_not_a_flip() -> None:
    # Half of the points each: the draws are split 1:1 whatever the value; nobody leads.
    assert (
        _find(
            np.array([]),
            np.array([]),
            fixed_points=2,
            n=2,
            winner="now",
            low=0.0,
            high=1.0,
            current=0.5,
        )
        is None
    )


# ---- the exact answer against recounting at the values around it ----


def check_against_recounting(model: TimingModel, samples: int = 400, seed: int = 2) -> int:
    """For every tipping point: past it the other way leads, short of it nobody does.

    Returns how many tipping points were checked."""
    draws = draw(model, samples, seed)
    result = solve_timing(model, samples=samples, seed=seed)
    winner = result.verdict.winner
    if winner is None:
        return 0
    checked = 0
    for point in result.tipping_points:
        target = point.target
        width = point.search_high - point.search_low
        if point.flips_at is None:
            continue
        direction = 1.0 if point.flips_at >= point.current else -1.0
        delta = 1e-9 * width
        if point.flips_at != point.current:
            beyond = point.flips_at + direction * delta
            inside = point.search_low <= beyond <= point.search_high
            lasts = point.until is None or abs(point.until - point.flips_at) > 3 * delta
            if inside and lasts:
                assert flips_at_value(model, draws, winner, target, beyond, samples), target
            for part in (0.2, 0.5, 0.8):
                short = point.current + part * (point.flips_at - point.current)
                assert not flips_at_value(model, draws, winner, target, short, samples), target
        else:
            assert flips_at_value(model, draws, winner, target, point.current, samples), target
        checked += 1
    return checked


def check_against_a_grid(model: TimingModel, samples: int = 300, seed: int = 8) -> None:
    """Where a grid of values sees the other way lead, the exact answer is at least as near."""
    draws = draw(model, samples, seed)
    result = solve_timing(model, samples=samples, seed=seed)
    winner = result.verdict.winner
    if winner is None:
        return
    for point in result.tipping_points:
        width = point.search_high - point.search_low
        if width <= 1e-9 * max(point.search_high, 1.0):
            continue
        grid = np.linspace(point.search_low, point.search_high, 101)
        flipping = [
            float(v)
            for v in grid
            if flips_at_value(model, draws, winner, point.target, float(v), samples)
        ]
        if flipping:
            assert point.flips_at is not None, point.target
            nearest = min(abs(v - point.current) for v in flipping)
            assert abs(point.flips_at - point.current) <= nearest + 1e-9 * width, point.target


def test_every_tipping_point_holds_when_recounted_for_random_models() -> None:
    rng = random.Random(51)
    checked = 0
    for _ in range(40):
        checked += check_against_recounting(TimingModel.model_validate(random_model(rng)))
    assert checked > 100


def test_every_tipping_point_is_at_least_as_near_as_a_grid_finds_for_random_models() -> None:
    rng = random.Random(52)
    for _ in range(25):
        check_against_a_grid(TimingModel.model_validate(random_model(rng)))


def test_the_models_with_ranges_everywhere_hold_when_recounted() -> None:
    assert check_against_recounting(TimingModel.model_validate(RANGED)) >= 5
    check_against_a_grid(TimingModel.model_validate(RANGED))
    assert check_against_recounting(TimingModel.model_validate(FLIGHT)) >= 5
    check_against_a_grid(TimingModel.model_validate(FLIGHT))


def test_an_input_whose_effect_changes_sign_from_draw_to_draw_is_still_exact() -> None:
    # What a change of plan is worth to waiting is its loss less what waiting would have
    # earned: the loss is in 500-3500, what waiting earns is about 2000, so for some draws
    # more chance of a change of plan helps waiting, and for others it hurts.
    model = make(
        now={"price": 40_000},
        wait={"cost": 0},
        drop={"probability": 0.4, "size": 5_000},
        rise=None,
        unavailable=None,
        plan_change={"probability": [0.05, 0.15], "loss": [500, 3_500]},
    )
    draws = draw(model, 400, 6)
    effect = evaluate(model, draws).eff
    assert effect.loss.min() < 2_000 < effect.loss.max()
    assert check_against_recounting(model, seed=6) >= 1
    check_against_a_grid(model, seed=6)


def test_waiting_that_leads_in_every_draw_has_no_tipping_points_on_a_cost_it_loves() -> None:
    model = make(
        drop={"probability": [0.2, 0.4], "size": [1_000, 2_000]},
        rise=None,
        unavailable=None,
        plan_change=None,
        wait={"cost": 0},
    )
    result = solved(model)
    by = {p.target: p for p in result.tipping_points}
    assert by["drop.size"].flips_at is None  # at 0 the two ways tie, and a tie is no flip
    assert by["wait.cost"].new_leader == "now"
    assert by["wait.cost"].flips_at is not None


# ---- the value of information ----


def test_the_one_input_that_decides_is_the_one_that_is_worth_finding_out() -> None:
    model = make(
        now={"price": 100},
        wait={"cost": 3},
        drop={"probability": [0, 1], "size": 10},
        rise=None,
        unavailable=None,
        plan_change=None,
    )
    result = solve_timing(model, samples=5_000)
    assert [v.target for v in result.info_values] == ["drop.probability"]
    value = result.info_values[0]
    assert value.share == pytest.approx(1.0, abs=1e-6)
    assert value.leader_win_rate_low == 0
    assert value.leader_win_rate_high == 1


def test_inputs_known_for_certain_are_never_in_the_list_and_the_list_is_in_order() -> None:
    result = solved(TimingModel.model_validate(RANGED), samples=2_000)
    targets = [v.target for v in result.info_values]
    assert targets
    uncertain = {
        t for t in INPUT_ORDER if TimingModel.model_validate(RANGED).quantity(t).is_uncertain
    }  # type: ignore[union-attr]
    assert set(targets) <= uncertain
    shares = [v.share for v in result.info_values]
    assert shares == sorted(shares, reverse=True)


def test_no_list_when_the_leader_wins_in_every_draw_or_nobody_leads() -> None:
    always = make(
        drop={"probability": [0.2, 0.4], "size": [1_000, 2_000]},
        rise=None,
        unavailable=None,
        plan_change=None,
        wait={"cost": 0},
    )
    assert solved(always).info_values == []
    nobody = make(
        now={"price": 100},
        drop=None,
        rise=None,
        unavailable=None,
        wait={"cost": 0},
        plan_change={"probability": 1, "loss": 0},
    )
    assert solved(nobody).info_values == []


def test_the_tipping_points_are_only_worked_out_when_asked_for() -> None:
    model = TimingModel.model_validate(FLIGHT)
    fast = solve_timing(model, samples=300, analyses=False)
    full = solve_timing(model, samples=300)
    assert fast.tipping_points == [] and fast.info_values == []
    assert fast.verdict == full.verdict
    assert fast.outcomes == full.outcomes
    assert tipping_points  # the function is what the full solve calls


def test_a_model_written_with_raw_is_the_example() -> None:
    assert TimingModel.model_validate(raw()) == make()


def test_relative_tipping_range_caps_at_max_number_for_tiny_price() -> None:
    import math

    from quanheng.timing.tipping import MAX_NUMBER

    model = make(
        now={"price": 1e-300},
        wait={"cost": 0},
        drop=None,
        rise={"probability": 0.5, "size": 0.2, "relative": True},
        unavailable=None,
        plan_change={"probability": 0.1, "loss": 0.1, "relative": True},
    )
    for target in ("rise.size", "plan_change.loss"):
        lo, hi = search_range(model, target)
        assert math.isfinite(lo) and math.isfinite(hi) and hi <= MAX_NUMBER
    res = solve_timing(model, samples=200)
    assert res.verdict.winner is not None
