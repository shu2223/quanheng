"""Solving a timing model: the formulas, checked against worked examples and against ways of
working them out that share no code with the engine (design 6, 7, 13)."""

import math
import random
from typing import Any

import numpy as np
import pytest
from timing_support import FLIGHT, RANGED, make, random_model, raw, tree_costs

from quanheng.errors import UnconfirmedInputError
from quanheng.sampling import quantiles
from quanheng.timing.evaluate import (
    TIE_REL_TOL,
    costs_of,
    draw,
    effective,
    evaluate,
    mean_values,
    terms_of,
)
from quanheng.timing.model import INPUT_ORDER, TimingModel
from quanheng.timing.solve import solve_timing


def exact(model: TimingModel) -> tuple[float, float]:
    """The cost of each way at the averages of the inputs."""
    now, wait = costs_of(effective(model, mean_values(model)))
    return float(now), float(wait)


# ---- worked examples ----


def test_the_worked_example_of_6_2() -> None:
    result = solve_timing(make(), samples=1_000)
    assert result.costs["now"].mean == pytest.approx(36_800)
    assert result.costs["wait"].mean == pytest.approx(37_710)
    assert result.savings.mean == pytest.approx(-910)
    assert result.verdict.winner == "now"
    assert result.verdict.level == "fixed"
    rows = {o.outcome: o for o in result.outcomes}
    assert list(rows) == ["drop", "rise", "unavailable", "unchanged", "plan_change"]
    assert rows["drop"].probability == pytest.approx(0.27)
    assert rows["rise"].probability == pytest.approx(0.36)
    assert rows["unavailable"].probability == pytest.approx(0.045)
    assert rows["unchanged"].probability == pytest.approx(0.225)
    assert rows["plan_change"].probability == pytest.approx(0.10)
    assert (rows["drop"].now, rows["drop"].wait) == (40_000, 35_000)
    assert (rows["rise"].now, rows["rise"].wait) == (40_000, 46_000)
    assert (rows["unavailable"].now, rows["unavailable"].wait) == (40_000, 60_000)
    assert (rows["unchanged"].now, rows["unchanged"].wait) == (40_000, 40_000)
    assert (rows["plan_change"].now, rows["plan_change"].wait) == (8_000, 0)
    terms = {t.term: t.value for t in result.terms}
    assert terms["drop"] == pytest.approx(1_350)
    assert terms["rise"] == pytest.approx(-2_160)
    assert terms["unavailable"] == pytest.approx(-900)
    assert terms["plan_change"] == pytest.approx(800)
    assert terms["wait_cost"] == 0


def test_the_tipping_point_of_6_2() -> None:
    result = solve_timing(make(), samples=1_000)
    point = next(p for p in result.tipping_points if p.target == "drop.probability")
    assert point.flips_at == pytest.approx(2_260 / 4_500)
    assert point.current == pytest.approx(0.3)
    assert point.new_leader == "wait"
    assert point.until is None
    assert not point.within_stated_range


def test_waiting_that_is_cheaper_in_most_afterwards_can_still_cost_more_4_1() -> None:
    model = make(
        now={"price": 40000},
        drop={"probability": 0.8, "size": 2000},
        rise=None,
        unavailable={"probability": 0.2, "cost": 70000},
        plan_change=None,
    )
    result = solve_timing(model, samples=500)
    assert result.costs["now"].mean == pytest.approx(40_000)
    assert result.costs["wait"].mean == pytest.approx(44_400)
    assert result.verdict.winner == "now"
    assert result.verdict.level == "fixed"
    assert result.verdict.std_error == 0
    assert next(w.code for w in result.warnings) == "no_uncertainty"
    shown = [o.outcome for o in result.outcomes if o.probability > 1e-9]
    assert shown == ["drop", "unavailable"]


def test_a_three_point_estimate_counts_at_its_mean_not_its_most_likely_value() -> None:
    model = make(drop={"probability": 0.5, "size": [1000, 2000, 6000]}, rise=None, unavailable=None)
    result = solve_timing(model, samples=500, analyses=False)
    rows = {o.outcome: o for o in result.outcomes}
    assert rows["drop"].wait == pytest.approx(40_000 - 3_000)
    assert {t.term: t.value for t in result.terms}["drop"] == pytest.approx(0.9 * 0.5 * 3_000)


def test_a_share_of_the_price_is_the_share_of_the_price_drawn_in_the_same_draw() -> None:
    model = make(
        now={"price": [30_000, 50_000]},
        wait={"cost": 3_000},
        drop={"probability": 0.8, "size": 0.1, "relative": True},
        rise=None,
        unavailable=None,
        plan_change=None,
    )
    samples = 20_000
    result = solve_timing(model, samples=samples, analyses=False)
    # waiting is cheaper when 0.08 * price > 3000, that is for a price above 37,500
    expected = (50_000 - 37_500) / 20_000
    error = math.sqrt(expected * (1 - expected) / samples)
    assert abs(result.win_rates["wait"] - expected) < 3 * error


def test_the_flight_example_of_5_5() -> None:
    result = solve_timing(TimingModel.model_validate(FLIGHT), samples=2_000)
    assert result.costs["now"].mean == pytest.approx(38_600)
    assert result.costs["wait"].mean == pytest.approx(39_375)
    assert result.savings.mean == pytest.approx(-775)
    rows = {o.outcome: o for o in result.outcomes}
    assert rows["drop"].probability == pytest.approx(0.225)
    assert (rows["drop"].probability_low, rows["drop"].probability_high) == pytest.approx(
        (0.1275, 0.3325)
    )
    assert rows["rise"].probability == pytest.approx(0.36)
    assert (rows["rise"].probability_low, rows["rise"].probability_high) == pytest.approx(
        (0.255, 0.475)
    )
    assert (rows["unavailable"].probability_low, rows["unavailable"].probability_high) == (
        pytest.approx(0.017),
        pytest.approx(0.076),
    )
    assert rows["unchanged"].probability == pytest.approx(0.27)
    assert (rows["unchanged"].probability_low, rows["unchanged"].probability_high) == pytest.approx(
        (0.0595, 0.5035)
    )
    assert rows["rise"].wait == pytest.approx(47_250)
    assert (rows["rise"].wait_low, rows["rise"].wait_high) == pytest.approx((44_100, 50_400))
    assert rows["unavailable"].wait == pytest.approx(62_500)
    assert (rows["unavailable"].wait_low, rows["unavailable"].wait_high) == (55_000, 70_000)
    assert (rows["plan_change"].now, rows["plan_change"].now_low, rows["plan_change"].now_high) == (
        8_000,
        8_000,
        8_000,
    )
    assert result.verdict.winner == "now"
    assert result.verdict.level in ("leaning", "toss_up", "clear")
    assert 0.7 <= result.verdict.win_rate <= 0.9


# ---- the formula against a tree of everything that may happen ----


def values_of(rng: random.Random) -> dict[str, float]:
    plan = rng.choice([0.0, 0.001, 0.5, 1.0, rng.random()])
    chances = [rng.random() for _ in range(3)]
    scale = rng.choice([1.0, 1.0, 0.3, 0.01])  # the three often add up to little
    total = sum(chances)
    p_drop, p_rise, p_unavailable = (c / total * scale * rng.uniform(0.1, 1.0) for c in chances)
    price = rng.uniform(10, 1e5)
    return {
        "price": price,
        "wait_cost": rng.choice([0.0, rng.uniform(0, price * 0.2)]),
        "p_drop": p_drop,
        "d_drop": rng.uniform(0, price),
        "p_rise": p_rise,
        "d_rise": rng.uniform(0, 2 * price),
        "p_unavailable": rng.choice([p_unavailable, 1e-9]),
        "f_unavailable": rng.uniform(0.5 * price, 3 * price),
        "p_plan": plan,
        "loss": rng.uniform(0, 1.5 * price),
    }


def test_the_formula_agrees_with_the_tree_for_500_certain_models() -> None:
    rng = random.Random(3)
    for _ in range(500):
        v = values_of(rng)
        model = make(
            now={"price": v["price"]},
            wait={"cost": v["wait_cost"]},
            drop={"probability": v["p_drop"], "size": v["d_drop"]},
            rise={"probability": v["p_rise"], "size": v["d_rise"]},
            unavailable={"probability": v["p_unavailable"], "cost": v["f_unavailable"]},
            plan_change={"probability": v["p_plan"], "loss": v["loss"]},
        )
        now, wait = exact(model)
        want_now, want_wait = tree_costs(**v)
        scale = max(abs(want_now), abs(want_wait), 1.0)
        assert abs(now - want_now) <= 1e-12 * scale
        assert abs(wait - want_wait) <= 1e-12 * scale


def test_the_formula_agrees_with_simulating_what_happens() -> None:
    """Ten models, each with every thing that may happen, and 400,000 afterwards each."""
    rng = np.random.default_rng(5)
    for _ in range(10):
        price = float(rng.uniform(1_000, 50_000))
        v = {
            "price": price,
            "wait_cost": price * float(rng.uniform(0.05, 0.2)),
            "p_drop": float(rng.uniform(0.1, 0.3)),
            "d_drop": price * float(rng.uniform(0.2, 1.0)),
            "p_rise": float(rng.uniform(0.1, 0.3)),
            "d_rise": price * float(rng.uniform(0.2, 3.0)),
            "p_unavailable": float(rng.uniform(0.1, 0.3)),
            "f_unavailable": price * float(rng.uniform(0.2, 3.0)),
            "p_plan": float(rng.uniform(0.2, 0.5)),
            "loss": price * float(rng.uniform(0.2, 3.0)),
        }
        model = make(
            now={"price": price},
            wait={"cost": v["wait_cost"]},
            drop={"probability": v["p_drop"], "size": v["d_drop"]},
            rise={"probability": v["p_rise"], "size": v["d_rise"]},
            unavailable={"probability": v["p_unavailable"], "cost": v["f_unavailable"]},
            plan_change={"probability": v["p_plan"], "loss": v["loss"]},
        )
        now, wait = exact(model)
        n = 400_000
        plan = rng.random(n) < v["p_plan"]
        u = rng.random(n)
        after = np.where(
            u < v["p_drop"],
            price - v["d_drop"],
            np.where(
                u < v["p_drop"] + v["p_rise"],
                price + v["d_rise"],
                np.where(
                    u < v["p_drop"] + v["p_rise"] + v["p_unavailable"], v["f_unavailable"], price
                ),
            ),
        )
        paid_now = np.where(plan, v["loss"], price)
        paid_wait = np.where(plan, v["wait_cost"], v["wait_cost"] + after)
        difference = paid_now - paid_wait
        error = float(difference.std() / math.sqrt(n))
        assert abs(float(difference.mean()) - (now - wait)) <= 5 * error + 1e-9 * price


# ---- what the result says about itself ----


def test_the_table_the_breakdown_and_the_costs_agree_for_random_models() -> None:
    rng = random.Random(21)
    for _ in range(40):
        model = TimingModel.model_validate(random_model(rng))
        result = solve_timing(model, samples=300, analyses=False)
        now, wait = result.costs["now"].mean, result.costs["wait"].mean
        scale = max(abs(now), abs(wait), 1.0)
        chances = [o.probability for o in result.outcomes]
        assert sum(chances) == pytest.approx(1.0, abs=1e-12)
        assert sum(o.probability * o.now for o in result.outcomes) == pytest.approx(
            now, rel=1e-9, abs=1e-9 * scale
        )
        assert sum(o.probability * o.wait for o in result.outcomes) == pytest.approx(
            wait, rel=1e-9, abs=1e-9 * scale
        )
        parts = terms_of(effective(model, mean_values(model)))
        assert sum(float(v) for v in parts.values()) == pytest.approx(
            result.savings.mean, rel=1e-9, abs=1e-9 * scale
        )
        assert result.savings.mean == pytest.approx(now - wait)
        for o in result.outcomes:
            assert o.probability_low <= o.probability <= o.probability_high
            assert o.now_low <= o.now <= o.now_high
            assert o.wait_low <= o.wait <= o.wait_high


def test_the_value_at_the_averages_is_the_average_over_the_draws() -> None:
    rng = random.Random(33)
    for _ in range(12):
        model = TimingModel.model_validate(random_model(rng))
        evaluation = evaluate(model, draw(model, 20_000, 1))
        exact_now, exact_wait = exact(model)
        error = float(evaluation.savings.std()) / math.sqrt(20_000)
        scale = max(abs(exact_now), abs(exact_wait), 1.0)
        assert abs(float(evaluation.savings.mean()) - (exact_now - exact_wait)) <= (
            4 * error + 1e-9 * scale
        )


# ---- the random streams ----


@pytest.mark.parametrize(
    "target",
    [
        "now.price",
        "wait.cost",
        "drop.probability",
        "drop.size",
        "rise.probability",
        "rise.size",
        "unavailable.probability",
        "unavailable.cost",
        "plan_change.probability",
        "plan_change.loss",
    ],
)
def test_each_input_has_its_own_stream_named_by_the_input(target: str) -> None:
    draws = draw(make(), 100, 3)
    assert np.array_equal(draws.quantile[target], quantiles(3, "timing:" + target, 100))


def test_the_streams_are_the_ones_the_first_release_had() -> None:
    assert set(INPUT_ORDER) == set(draw(make(), 100, 0).quantile)
    first = draw(make(), 100, 0).quantile["now.price"][:3]
    assert first.tolist() == pytest.approx(
        [0.465346057346, 0.838654839875, 0.6173248054], abs=1e-11
    )
    other = draw(make(), 100, 5).quantile["drop.probability"][:3]
    assert other.tolist() == pytest.approx(
        [0.239945050849, 0.031453593386, 0.034902337969], abs=1e-11
    )


def test_changing_one_input_leaves_the_draws_of_the_others_as_they_were() -> None:
    before = TimingModel.model_validate(FLIGHT)
    after = TimingModel.model_validate({**FLIGHT, "drop": {**FLIGHT["drop"], "size": 4000}})
    a, b = draw(before, 200, 9), draw(after, 200, 9)
    for target in INPUT_ORDER:
        assert np.array_equal(a.quantile[target], b.quantile[target])
        if target != "drop.size":
            assert np.array_equal(a.value[target], b.value[target])
    removed = TimingModel.model_validate({k: v for k, v in FLIGHT.items() if k != "rise"})
    c = draw(removed, 200, 9)
    assert np.array_equal(a.value["drop.probability"], c.value["drop.probability"])
    assert "rise.size" not in c.value


# ---- ties, and how a model that says the same everywhere is told ----


def test_two_costs_a_hair_apart_are_one_when_the_amounts_are_large() -> None:
    def only_a_drop(size: float) -> Any:
        return solve_timing(
            make(
                now={"price": 1_000_000},
                drop={"probability": 1, "size": size},
                rise=None,
                unavailable=None,
                plan_change=None,
            ),
            samples=200,
            analyses=False,
        )

    tied = only_a_drop(1e-7)
    assert tied.verdict.winner is None
    assert tied.win_rates == {"now": 0.5, "wait": 0.5}
    waiting = only_a_drop(1e-5)
    assert waiting.verdict.winner == "wait"
    assert waiting.verdict.level == "fixed"


def test_everything_costing_nothing_is_a_tie_and_the_shares_still_add_to_one() -> None:
    model = make(
        now={"price": 100},
        wait={"cost": 0},
        drop=None,
        rise=None,
        unavailable=None,
        plan_change={"probability": 1, "loss": 0},
    )
    result = solve_timing(model, samples=300)
    assert result.costs["now"].mean == 0
    assert result.costs["wait"].mean == 0
    assert result.verdict.winner is None
    assert result.win_rates["now"] + result.win_rates["wait"] == 1
    assert result.terms == []
    assert result.tipping_points == []
    assert result.info_values == []
    assert all(w.code != "mean_disagrees" for w in result.warnings)


def test_a_model_that_says_the_same_in_every_draw_has_no_robustness_to_report() -> None:
    result = solve_timing(make(), samples=300)
    assert result.verdict.level == "fixed"
    assert result.verdict.std_error == 0
    assert result.info_values == []  # nothing varies


def test_only_waiting_pays_when_only_a_drop_is_written() -> None:
    model = make(
        drop={"probability": [0.2, 0.4], "size": [1000, 2000]},
        rise=None,
        unavailable=None,
        plan_change=None,
        wait={"cost": 0},
    )
    result = solve_timing(model, samples=500, analyses=False)
    assert result.win_rates["wait"] == 1.0
    assert result.verdict.winner == "wait"


def test_only_a_rise_makes_buying_now_the_better_way() -> None:
    model = make(
        rise={"probability": [0.2, 0.4], "size": [1000, 2000]},
        drop=None,
        unavailable=None,
        plan_change=None,
    )
    result = solve_timing(model, samples=500, analyses=False)
    assert result.win_rates["now"] == 1.0


def test_a_known_answer_waiting_saves_ten_p_minus_three() -> None:
    model = make(
        now={"price": 100},
        wait={"cost": 3},
        drop={"probability": [0, 1], "size": 10},
        rise=None,
        unavailable=None,
        plan_change=None,
    )
    samples = 20_000
    result = solve_timing(model, samples=samples, analyses=False)
    error = math.sqrt(0.7 * 0.3 / samples)
    assert abs(result.win_rates["wait"] - 0.7) < 3 * error
    assert result.verdict.winner == "wait"


# ---- changing an input moves the shares the way the formula says ----


MOVES = {
    "drop.probability": 1,
    "drop.size": 1,
    "plan_change.loss": 1,
    "rise.probability": -1,
    "rise.size": -1,
    "unavailable.cost": -1,
    "wait.cost": -1,
    "unavailable.probability": -1,  # the cost of what cannot be bought is above the price
}


def wait_rate(model: TimingModel, samples: int, pin: dict[str, float]) -> float:
    draws = draw(model, samples, 4)
    return float(evaluate(model, draws, pin).wait_points.sum()) / (2 * samples)


@pytest.mark.parametrize("target", sorted(MOVES))
def test_the_share_of_waiting_moves_the_way_the_formula_says(target: str) -> None:
    from quanheng.timing.tipping import search_range

    model = TimingModel.model_validate(RANGED)
    low, high = search_range(model, target)
    rates = [wait_rate(model, 400, {target: v}) for v in np.linspace(low, high, 21)]
    steps = np.diff(rates) * MOVES[target]
    assert (steps >= 0).all()
    assert rates[0] != rates[-1] or target == "wait.cost"


# ---- the same numbers in other units, the same amounts said another way ----


def scaled(data: dict[str, Any], k: float) -> dict[str, Any]:
    def times(value: Any) -> Any:
        if isinstance(value, list):
            return [x * k for x in value]
        return value * k

    out: dict[str, Any] = {key: (dict(v) if isinstance(v, dict) else v) for key, v in data.items()}
    out["now"]["price"] = times(out["now"]["price"])
    if "cost" in out.get("wait", {}):
        out["wait"]["cost"] = times(out["wait"]["cost"])
    for group, field in (
        ("drop", "size"),
        ("rise", "size"),
        ("unavailable", "cost"),
        ("plan_change", "loss"),
    ):
        if group in out and not out[group].get("relative"):
            out[group][field] = times(out[group][field])
    return out


def test_all_amounts_times_four_change_nothing_but_the_amounts() -> None:
    model = TimingModel.model_validate(RANGED)
    big = TimingModel.model_validate(scaled(RANGED, 4))
    a = solve_timing(model, samples=500)
    b = solve_timing(big, samples=500)
    assert a.win_rates == b.win_rates
    assert a.verdict == b.verdict
    for pa, pb in zip(a.tipping_points, b.tipping_points, strict=True):
        assert pa.target == pb.target
        factor = 1.0 if pa.target.endswith(".probability") else 4.0
        if pa.flips_at is None:
            assert pb.flips_at is None
        else:
            assert pb.flips_at == pytest.approx(pa.flips_at * factor, rel=1e-9)


def test_all_amounts_times_three_change_the_shares_by_no_more_than_rounding() -> None:
    model = TimingModel.model_validate(RANGED)
    other = TimingModel.model_validate(scaled(RANGED, 3))
    a = solve_timing(model, samples=500, analyses=False)
    b = solve_timing(other, samples=500, analyses=False)
    assert a.win_rates["wait"] == pytest.approx(b.win_rates["wait"], abs=1e-3)


def test_a_drop_as_a_share_of_a_certain_price_is_the_same_drop_in_money() -> None:
    base = {**RANGED, "now": {"price": 40_000}}
    as_share = {**base, "drop": {"probability": [0.1, 0.25], "size": [0.1, 0.2], "relative": True}}
    as_money = {**base, "drop": {"probability": [0.1, 0.25], "size": [4_000, 8_000]}}
    a = solve_timing(TimingModel.model_validate(as_share), samples=500, analyses=False)
    b = solve_timing(TimingModel.model_validate(as_money), samples=500, analyses=False)
    assert a.win_rates["wait"] == pytest.approx(b.win_rates["wait"], abs=1e-3)
    assert a.costs["wait"].mean == pytest.approx(b.costs["wait"].mean)


# ---- any valid model, same seed, other seed ----


def test_random_valid_models_solve_without_a_crash_and_say_sensible_things() -> None:
    rng = random.Random(41)
    for _ in range(60):
        model = TimingModel.model_validate(random_model(rng))
        result = solve_timing(model, samples=300, seed=rng.randrange(1_000))
        assert 0.0 <= result.win_rates["wait"] <= 1.0
        assert result.win_rates["now"] + result.win_rates["wait"] == pytest.approx(1.0)
        assert sum(result.savings.counts) == 300
        assert len(result.savings.bin_edges) == 21


def test_a_model_whose_savings_do_not_depend_on_the_price_still_has_a_histogram() -> None:
    model = make(
        now={"price": [30_000, 50_000]},
        drop=None,
        rise=None,
        unavailable=None,
        wait={"cost": 100},
        plan_change={"probability": 0.5, "loss": 5_000},
    )
    result = solve_timing(model, samples=400, analyses=False)
    assert sum(result.savings.counts) == 400
    assert len(result.savings.counts) == 20


def test_the_same_model_and_seed_give_the_same_bytes_and_another_seed_does_not() -> None:
    model = TimingModel.model_validate(FLIGHT)
    one = solve_timing(model, samples=500, seed=3).model_dump_json()
    assert one == solve_timing(model, samples=500, seed=3).model_dump_json()
    other = solve_timing(model, samples=500, seed=4)
    assert other.savings.p50 != solve_timing(model, samples=500, seed=3).savings.p50
    assert other.costs["now"].mean == solve_timing(model, samples=500, seed=3).costs["now"].mean


def test_a_number_that_waits_for_confirmation_is_refused_by_the_engine_itself() -> None:
    imported_prob = {
        "value": {"kind": "exact", "value": 0.3},
        "source": {"type": "imported", "file": "flights.csv", "location": "C2"},
    }
    imported_price = {
        "value": {"kind": "exact", "value": 40000},
        "source": {"type": "imported", "file": "flights.csv", "location": "B2"},
    }
    model = make(drop={"probability": imported_prob, "size": 5000}, now={"price": imported_price})
    with pytest.raises(UnconfirmedInputError) as caught:
        solve_timing(model, samples=200)
    assert caught.value.targets == ["now.price", "drop.probability"]


def test_the_number_of_samples_is_between_a_hundred_and_a_million() -> None:
    with pytest.raises(ValueError):
        solve_timing(make(), samples=99)
    with pytest.raises(ValueError):
        solve_timing(make(), samples=1_000_001)
    solve_timing(make(), samples=100)


# ---- the reminders (7.6) and the assumptions (7.7) ----


def codes(result: Any) -> list[str]:
    return [w.code for w in result.warnings]


def with_ranges(**changes: Any) -> TimingModel:
    """The example with its ranges on the drop, so that it is not 'the same in every draw'."""
    base = raw(drop={"probability": [0.2, 0.4], "size": [4000, 6000]})
    base.update({k: v for k, v in changes.items() if v is not None})
    for key, value in changes.items():
        if value is None:
            base.pop(key, None)
    return TimingModel.model_validate(base)


def test_no_uncertainty_is_reported_when_every_draw_says_the_same() -> None:
    assert codes(solve_timing(make(), samples=200))[0] == "no_uncertainty"
    assert "no_uncertainty" not in codes(solve_timing(with_ranges(), samples=200))


def test_point_estimate_names_each_future_number_written_as_a_single_value() -> None:
    result = solve_timing(make(), samples=200)
    targets = [w.target for w in result.warnings if w.code == "point_estimate"]
    assert targets == [
        "drop.probability",
        "drop.size",
        "rise.probability",
        "rise.size",
        "unavailable.probability",
        "unavailable.cost",
        "plan_change.probability",
    ]  # not the price, not what waiting costs, not what a change of plan loses


def test_point_estimate_leaves_out_what_is_a_range_or_cannot_happen() -> None:
    result = solve_timing(with_ranges(), samples=200)
    targets = [w.target for w in result.warnings if w.code == "point_estimate"]
    assert "drop.probability" not in targets and "drop.size" not in targets
    never = make(
        rise={"probability": 0, "size": 6000}, plan_change={"probability": 0, "loss": 8000}
    )
    targets = [
        w.target for w in solve_timing(never, samples=200).warnings if w.code == "point_estimate"
    ]
    assert "rise.probability" not in targets
    assert "rise.size" not in targets
    assert "plan_change.probability" not in targets


def test_mean_disagrees_when_most_draws_favour_one_way_and_the_average_the_other() -> None:
    model = make(
        now={"price": 40_000},
        wait={"cost": 0},
        drop={"probability": 0.5, "size": 26_000},
        rise=None,
        unavailable={"probability": 0.4, "cost": [40_000, 40_000.0001, 140_000]},
        plan_change=None,
    )
    result = solve_timing(model, samples=10_000, analyses=False)
    assert result.verdict.winner == "wait"
    assert result.savings.mean < 0
    assert "mean_disagrees" in codes(result)


def test_mean_disagrees_is_not_reported_when_they_agree() -> None:
    assert "mean_disagrees" not in codes(solve_timing(with_ranges(), samples=500))
    assert "mean_disagrees" not in codes(solve_timing(make(), samples=500))


@pytest.mark.parametrize(
    ("change", "code", "target"),
    [
        (
            {"plan_change": {"probability": 0.1, "loss": 40_001}},
            "loss_above_price",
            "plan_change.loss",
        ),
        (
            {"plan_change": {"probability": 0.1, "loss": 1.01, "relative": True}},
            "loss_above_price",
            "plan_change.loss",
        ),
        (
            {"unavailable": {"probability": 0.05, "cost": 39_999}},
            "unavailable_below_price",
            "unavailable.cost",
        ),
        (
            {"plan_change": {"probability": 0.1, "loss": 4_999}},
            "rebook_cheaper",
            "plan_change.loss",
        ),
        (
            {"unavailable": {"probability": 0.05, "cost": 45_999}},
            "rise_above_alternative",
            "rise.size",
        ),
    ],
)
def test_a_reminder_is_reported_when_the_numbers_call_for_it(
    change: dict[str, Any], code: str, target: str
) -> None:
    result = solve_timing(make(**change), samples=200, analyses=False)
    assert [(w.code, w.target) for w in result.warnings if w.code == code] == [(code, target)]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"plan_change": {"probability": 0.1, "loss": 40_000}}, "loss_above_price"),
        ({"plan_change": {"probability": 0.1, "loss": 1.0, "relative": True}}, "loss_above_price"),
        ({"unavailable": {"probability": 0.05, "cost": 40_000}}, "unavailable_below_price"),
        ({"plan_change": {"probability": 0.1, "loss": 5_000}}, "rebook_cheaper"),
        ({"unavailable": {"probability": 0.05, "cost": 46_000}}, "rise_above_alternative"),
        ({"plan_change": None, "unavailable": None}, "rebook_cheaper"),
        ({"drop": None}, "rebook_cheaper"),
        ({"rise": None}, "rise_above_alternative"),
    ],
)
def test_a_reminder_is_not_reported_just_short_of_it(change: dict[str, Any], code: str) -> None:
    result = solve_timing(make(**change), samples=200, analyses=False)
    assert code not in codes(result)


def test_the_assumptions_and_the_one_about_waiting() -> None:
    always = [
        "independent_inputs",
        "uniform_range",
        "triangular_three_point",
        "expected_cost",
        "single_time_point",
        "exclusive_outcomes",
        "own_estimates",
    ]
    for model in (make(), make(wait=None), make(wait={"name": "x"}), make(wait={"cost": 0})):
        assert solve_timing(model, samples=200, analyses=False).assumptions == [
            *always,
            "no_waiting_cost",
        ]
    for cost in (500, [0, 500], [0, 1, 500]):
        assert solve_timing(make(wait={"cost": cost}), samples=200, analyses=False).assumptions == [
            *always,
            "waiting_cost_is_yours",
        ]


def test_the_tolerance_is_relative() -> None:
    assert TIE_REL_TOL == 1e-12
