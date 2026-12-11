"""Monte Carlo properties, pinned RNG stream keys, warnings, and endpoints tests (design 13)."""

import math
import random

import numpy as np
import pytest
from allocation_support import MONTHLY_NO_CHOICE, TWO_HOMES_CHOICE, make, random_allocation, raw

from quanheng.allocation.evaluate import draw_inputs
from quanheng.allocation.solve import solve_allocation
from quanheng.errors import UnconfirmedInputError
from quanheng.sampling import from_quantiles, quantiles

# ---- Pinned RNG stream keys (design 6.4) ----


def test_rng_stream_keys_are_pinned_and_independent() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        total=[180_000, 220_000],
        categories=[
            {
                "id": "food",
                "name": "伙食",
                "kind": "flexible",
                "lower": 30000,
                "upper": 90000,
                "half": [45000, 55000],
            },
            {
                "id": "fun",
                "name": "娱乐",
                "kind": "flexible",
                "lower": 0,
                "upper": 60000,
                "half": 20000,
            },
            {"id": "ins", "name": "保险", "kind": "fixed", "amount": [7000, 9000]},
            {"id": "rent", "name": "房租", "kind": "by_option"},
        ],
        choice={
            "id": "home",
            "name": "住哪套房",
            "options": [
                {"id": "A", "name": "A", "amounts": {"rent": [95000, 105000]}, "value": [7, 9]},
                {"id": "B", "name": "B", "amounts": {"rent": 80000}, "value": 5},
            ],
        },
        weights={
            "values": {"food": 45, "fun": 30, "home": 25},
            "certainty": "high",
        },
    )
    m = make(d)
    draws = draw_inputs(m, samples=250, seed=42)

    assert np.array_equal(draws.quantiles["total"], quantiles(42, "total", 250))
    assert np.array_equal(draws.quantiles["categories.ins.amount"], quantiles(42, "fixed:ins", 250))
    assert np.array_equal(draws.quantiles["categories.food.half"], quantiles(42, "half:food", 250))
    assert np.array_equal(
        draws.quantiles["options.A.amounts.rent"], quantiles(42, "option:A:rent", 250)
    )
    assert np.array_equal(draws.quantiles["options.A.value"], quantiles(42, "value:A", 250))

    assert np.allclose(draws.values["total"], from_quantiles(m.total, quantiles(42, "total", 250)))

    # Unrelated change (option B value changed) leaves option A draws bit-identical.
    d2 = raw(d)
    d2["choice"]["options"][1]["value"] = [4, 6]
    draws2 = draw_inputs(make(d2), samples=250, seed=42)
    assert np.array_equal(draws2.values["options.A.value"], draws.values["options.A.value"])
    assert np.array_equal(draws2.values["total"], draws.values["total"])


# ---- Probability sums, closed-form win rate, tie, and dominant winner ----


def test_win_rates_probabilities_tie_and_dominant() -> None:
    d_dom = raw(
        TWO_HOMES_CHOICE,
        weights={"values": {"food": 45, "fun": 30, "home": 25}, "certainty": "fixed"},
    )
    res = solve_allocation(make(d_dom), samples=500, seed=0)
    assert math.isclose(sum(res.win_rates.values()) + res.none_feasible_share, 1.0, abs_tol=1e-12)
    assert res.verdict.choice is not None
    assert res.verdict.choice.winner == "B"
    assert res.verdict.choice.level == "clear"
    assert res.verdict.choice.win_rate == 1.0

    # 50/50 symmetry tie with exact equal options -> ~50% each
    d_tie = raw(
        TWO_HOMES_CHOICE,
        choice={
            "id": "home",
            "name": "选哪套",
            "options": [
                {"id": "A", "name": "A", "amounts": {"rent": 90000}, "value": 6},
                {"id": "B", "name": "B", "amounts": {"rent": 90000}, "value": 6},
            ],
        },
    )
    res_tie = solve_allocation(make(d_tie), samples=200, seed=0)
    assert res_tie.verdict.choice is not None
    assert math.isclose(res_tie.win_rates["A"], 0.5, abs_tol=1e-9)
    assert math.isclose(res_tie.win_rates["B"], 0.5, abs_tol=1e-9)
    assert res_tie.verdict.choice.level == "toss_up"

    # Closed-form uniform value: Option A rent=100k, value~U[4, 8]; Option B rent=100k, value=5
    # A wins iff value_A > 5 -> P(win) = 3/4 = 0.75.
    d_closed = raw(
        TWO_HOMES_CHOICE,
        weights={"values": {"food": 45, "fun": 30, "home": 25}, "certainty": "fixed"},
        choice={
            "id": "home",
            "name": "选哪套",
            "options": [
                {"id": "A", "name": "A", "amounts": {"rent": 100000}, "value": [4, 8]},
                {"id": "B", "name": "B", "amounts": {"rent": 100000}, "value": 5},
            ],
        },
    )
    res_closed = solve_allocation(make(d_closed), samples=2000, seed=7)
    se = math.sqrt(0.75 * 0.25 / 2000)
    assert abs(res_closed.win_rates["A"] - 0.75) < 3.5 * se


# ---- Exact inputs -> no_uncertainty, firm, p5=p50=p95=central ----


def test_exact_inputs_yield_zero_width_and_no_uncertainty_warning() -> None:
    d_exact = raw(
        MONTHLY_NO_CHOICE,
        weights={"values": {"food": 60, "fun": 40}, "certainty": "fixed"},
    )
    res = solve_allocation(make(d_exact), samples=200, seed=0)
    assert res.verdict.choice is None
    assert res.verdict.plan_level == "firm"
    codes = [w.code for w in res.warnings]
    assert codes == ["no_uncertainty"]
    plan = res.plan_for(None)
    for cp in plan.categories:
        assert cp.central is not None
        assert cp.p5 == cp.p50 == cp.p95 == pytest.approx(cp.central)
        assert cp.level == "firm"


# ---- Closed-form linear total -> exact p5/p50/p95 within MC error ----


def test_linear_total_p5_p95_matches_theory() -> None:
    # Both interior over R in [60k, 110k]: food = 30k + 0.6*(R - 30k + 40k) - 20k = 16k + 0.6*R.
    # P5(R)=62,500 -> food = 53,500; P95(R)=107,500 -> food = 80,500.
    d = raw(
        MONTHLY_NO_CHOICE,
        total=[60_000, 110_000],
        weights={"values": {"food": 60, "fun": 40}, "certainty": "fixed"},
    )
    res = solve_allocation(make(d), samples=10_000, seed=0)
    food_plan = res.plan_for(None).categories[0]
    assert food_plan.p5 is not None and food_plan.p95 is not None
    assert abs(food_plan.p5 - 53_500.0) < 400.0
    assert abs(food_plan.p95 - 80_500.0) < 400.0


# ---- Reproducibility, bounds ordering, and UnconfirmedInputError ----


def test_reproducibility_seed_sensitivity_and_unconfirmed_guard() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        total=[180_000, 220_000],
        choice={
            "id": "home",
            "name": "住哪套房",
            "options": [
                {"id": "A", "name": "A", "amounts": {"rent": [95000, 105000]}, "value": [6, 9]},
                {"id": "B", "name": "B", "amounts": {"rent": 80000}, "value": 5},
            ],
        },
    )
    m = make(d)
    r1 = solve_allocation(m, samples=1000, seed=11)
    r2 = solve_allocation(m, samples=1000, seed=11)
    r3 = solve_allocation(m, samples=1000, seed=12)
    assert r1.model_dump() == r2.model_dump()
    assert r1.plan_for("A").categories[0].p5 != r3.plan_for("A").categories[0].p5

    for plan in r1.plans:
        for cp in plan.categories:
            if cp.p5 is not None and cp.p50 is not None and cp.p95 is not None:
                assert cp.p5 <= cp.p50 <= cp.p95

    d_unconf = raw(
        MONTHLY_NO_CHOICE,
        total={
            "value": {"kind": "exact", "value": 100000},
            "source": {"type": "imported", "file": "budget.csv", "location": "B1"},
            "confirmed": False,
        },
    )
    with pytest.raises(UnconfirmedInputError):
        solve_allocation(make(d_unconf), samples=100)


# ---- All 5 solve-time warning triggers and non-triggers ----


def test_warnings_poor_consistency_few_samples_central_disagrees_central_outside() -> None:
    # 1. poor_consistency
    d_poor = raw(
        MONTHLY_NO_CHOICE,
        weights={
            "values": {"food": 0.67, "fun": 0.33},
            "pairwise": [{"a": "food", "b": "fun", "ratio": 2.0}],
            "consistency_ratio": 0.25,
        },
    )
    r_poor = solve_allocation(make(d_poor), samples=200, seed=0)
    assert "poor_consistency" in [w.code for w in r_poor.warnings]

    # 2. few_samples (<100 feasible out of 200 -> enough_samples=False)
    d_few = raw(
        MONTHLY_NO_CHOICE, total=[10_000, 36_000]
    )  # feasible iff R >= 30k (~23% -> <100 in 200)
    r_few = solve_allocation(make(d_few), samples=200, seed=0)
    assert not r_few.plan_for(None).enough_samples
    assert r_few.verdict.plan_level == "infeasible"
    assert "few_samples" in [w.code for w in r_few.warnings]

    # 3. central_disagrees: central uses ThreePoint.mode (7.0 > 5.5 -> A wins central),
    # while P(A <= 5.5) = 5.5^2 / (7.0 * 7.1) ≈ 0.61 -> B wins most MC draws.
    d_disagree = raw(
        TWO_HOMES_CHOICE,
        total=200_000,
        weights={"values": {"food": 45, "fun": 30, "home": 25}, "certainty": "fixed"},
        choice={
            "id": "home",
            "name": "住哪套房",
            "options": [
                {"id": "A", "name": "A", "amounts": {"rent": 80000}, "value": [0, 7.0, 7.1]},
                {"id": "B", "name": "B", "amounts": {"rent": 80000}, "value": 5.5},
            ],
        },
    )
    r_disagree = solve_allocation(make(d_disagree), samples=2000, seed=0)
    assert r_disagree.verdict.choice is not None
    assert r_disagree.verdict.choice.winner == "B"
    assert any(w.code == "central_disagrees" and w.target == "A" for w in r_disagree.warnings)

    # 4. central_outside: left-skewed total [1k, 59.5k, 60k] has mean 40,167 (>= lower=40k),
    # while among feasible draws (R >= 40k) P5(R) is ~41,222 > 40,167, pushing central < P5!
    d_outside = raw(
        MONTHLY_NO_CHOICE,
        total=[1_000, 59_500, 60_000],
        weights={"values": {"food": 60, "fun": 40}, "certainty": "fixed"},
        categories=[
            {
                "id": "food",
                "name": "伙食",
                "kind": "flexible",
                "lower": 40_000,
                "upper": 90_000,
                "half": 55_000,
            },
            {
                "id": "fun",
                "name": "娱乐",
                "kind": "flexible",
                "lower": 0,
                "upper": 60_000,
                "half": 20_000,
            },
        ],
    )
    r_outside = solve_allocation(make(d_outside), samples=5000, seed=0)
    assert any(w.code == "central_outside" for w in r_outside.warnings)


# ---- Seeded random end-to-end solve fuzz ----


def test_random_models_solve_cleanly() -> None:
    rng = random.Random(999)
    for i in range(25):
        m = make(random_allocation(rng))
        res = solve_allocation(m, samples=200, seed=i)
        if m.choice is not None:
            assert math.isclose(
                sum(res.win_rates.values()) + res.none_feasible_share, 1.0, abs_tol=1e-9
            )
        else:
            assert res.win_rates == {}
        assert len(res.assumptions) > 0


def test_none_feasible_has_no_plan_sensitivities_and_no_headline_central_outside() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        total=[1_000, 59_500, 60_000],
        categories=[
            {
                "id": "food",
                "name": "伙食",
                "kind": "flexible",
                "lower": 40_000,
                "upper": 90_000,
                "half": 55_000,
            },
            {
                "id": "fun",
                "name": "娱乐",
                "kind": "flexible",
                "lower": 0,
                "upper": 60_000,
                "half": 20_000,
            },
            {"id": "insurance", "name": "保险", "kind": "fixed", "amount": 8000},
            {"id": "rent", "name": "房租", "kind": "by_option"},
        ],
        choice={
            "id": "home",
            "name": "住哪套房",
            "options": [
                {"id": "a", "name": "公寓 A", "amounts": {"rent": 50_000}, "value": 8},
                {"id": "b", "name": "公寓 B", "amounts": {"rent": 50_000}, "value": 5},
            ],
        },
    )
    res = solve_allocation(make(d), samples=400, seed=0)
    assert res.verdict.choice is not None and res.verdict.choice.level == "none_feasible"
    assert res.plan_sensitivities == []
    assert not any(w.code == "central_outside" for w in res.warnings)
