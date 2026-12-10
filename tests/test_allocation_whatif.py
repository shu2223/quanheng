"""Tests for allocation what-if counterfactuals, bounds extrapolation, and rejections (design 8)."""

import math

import pytest
from allocation_support import MONTHLY_NO_CHOICE, TWO_HOMES_CHOICE, make, raw

from quanheng.allocation import zh
from quanheng.allocation.whatif import apply_allocation_patch, compare_allocation
from quanheng.errors import PatchError
from quanheng.patch import PatchOp


def test_numeric_patch_total_half_fixed_and_option_values() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        categories=[
            {
                "id": "food",
                "name": "伙食",
                "kind": "flexible",
                "lower": 30000,
                "upper": 90000,
                "half": 50000,
            },
            {
                "id": "fun",
                "name": "娱乐",
                "kind": "flexible",
                "lower": 0,
                "upper": 60000,
                "half": 20000,
            },
            {"id": "ins", "name": "保险", "kind": "fixed", "amount": 8000},
            {"id": "rent", "name": "房租", "kind": "by_option"},
        ],
    )
    m = make(d)
    ops = [
        PatchOp(target="total", op="shift", value=20000),
        PatchOp(target="categories.ins.amount", op="scale", value=1.5),
        PatchOp(target="options.A.value", op="set", value=10),
        PatchOp(target="weights.home", op="set", value=0.6),
    ]
    res = compare_allocation(m, ops, samples=300, seed=0)
    assert len(res.changes) == 4
    assert res.winner_changed
    assert res.after.verdict.choice is not None and res.after.verdict.choice.winner == "A"
    # Weight rescaling preserves sum = 1 while changing remaining proportionally.
    patched, _, _, _ = apply_allocation_patch(
        m, [PatchOp(target="weights.home", op="set", value=0.5)]
    )
    nw = patched.weights.normalized()
    assert math.isclose(nw["home"], 0.5)
    assert math.isclose(nw["food"] / nw["fun"], 45.0 / 30.0)


def test_bounds_patch_keeps_curve_intact_and_marks_extrapolated() -> None:
    # Lower food bound below 30,000 (while > zero point 10,000) -> works and extrapolates.
    m = make(MONTHLY_NO_CHOICE)
    r_ok = compare_allocation(
        m,
        [PatchOp(target="categories.food.lower", op="set", value=20000)],
        samples=200,
        seed=0,
    )
    assert any(w.code == "extrapolated" and w.target == "food" for w in r_ok.after.warnings)
    # Curve stays identical: when fun outweighs food at R=35k, lowering food.lower below 30k lets
    # food drop below 30k along the extrapolated curve.
    m_tight = make(
        raw(
            MONTHLY_NO_CHOICE,
            total=35000,
            weights={"values": {"food": 20, "fun": 80}, "certainty": "fixed"},
        )
    )
    r_tight = compare_allocation(
        m_tight,
        [PatchOp(target="categories.food.lower", op="set", value=20000)],
        samples=200,
        seed=0,
    )
    food_before = r_tight.before.plan_for(None).categories[0].central
    food_after = r_tight.after.plan_for(None).categories[0].central
    assert food_before == pytest.approx(30000.0)
    assert food_after is not None and food_after < 30000.0

    # Raising upper bound above 90,000 also extrapolates and stays accepted.
    r_up = compare_allocation(
        make(raw(MONTHLY_NO_CHOICE, total=140000)),
        [PatchOp(target="categories.food.upper", op="set", value=110000)],
        samples=200,
        seed=0,
    )
    assert any(w.code == "extrapolated" and w.target == "food" for w in r_up.after.warnings)
    assert r_up.after.plan_for(None).categories[0].central is not None
    assert r_up.after.plan_for(None).categories[0].central > 90000.0


def test_bounds_below_zero_point_no_change_level_and_invalid_are_rejected() -> None:
    m = make(MONTHLY_NO_CHOICE)
    # food: lower=30k, upper=90k, half=50k -> s=1/3, a=3 -> zero = 10k!
    # New lower = 10,000 (<= zero=10k) or 8,000 must raise PatchError mentioning zero point.
    with pytest.raises(PatchError) as exc_zero:
        apply_allocation_patch(m, [PatchOp(target="categories.food.lower", op="set", value=10000)])
    assert "没有定义" in str(exc_zero.value)

    # New lower = -100 also invalid (< 0).
    with pytest.raises(PatchError):
        apply_allocation_patch(m, [PatchOp(target="categories.food.lower", op="set", value=-100)])

    # New lower >= upper rejected.
    with pytest.raises(PatchError):
        apply_allocation_patch(m, [PatchOp(target="categories.food.lower", op="set", value=95000)])

    # No-change rejected.
    with pytest.raises(PatchError):
        apply_allocation_patch(m, [PatchOp(target="total", op="set", value=100000)])

    # Level rejected.
    with pytest.raises(PatchError) as exc_lvl:
        apply_allocation_patch(m, [PatchOp(target="total", op="set", level="高")])
    assert zh.PATCH_NO_LEVEL.format(target="total") in str(exc_lvl.value)

    # Unknown target rejected.
    with pytest.raises(PatchError):
        apply_allocation_patch(m, [PatchOp(target="categories.missing.amount", op="set", value=10)])

    # Half pushed out of [0.01, 0.49] rejected by model validation.
    with pytest.raises(PatchError):
        apply_allocation_patch(m, [PatchOp(target="categories.food.half", op="set", value=70000)])


@pytest.mark.parametrize(
    "op",
    [
        PatchOp(target="categories.food.upper", op="scale", value=1e308),
        PatchOp(target="categories.food.upper", op="shift", value=1e16),
        PatchOp(target="categories.food.lower", op="shift", value=-1e308),
        PatchOp(target="weights.food", op="scale", value=1e308),
    ],
)
def test_a_patch_that_leaves_the_numbers_a_decision_may_hold_is_refused(op: PatchOp) -> None:
    m = make(MONTHLY_NO_CHOICE)
    with pytest.raises(PatchError):
        apply_allocation_patch(m, [op])
    with pytest.raises(PatchError):
        compare_allocation(m, [op], samples=200, seed=0)


def test_lower_too_close_to_zero_point_raises_patch_error() -> None:
    from quanheng.allocation.curve import curve_params

    d = raw(
        MONTHLY_NO_CHOICE,
        total=10500,
        categories=[
            {
                "id": "a",
                "name": "A",
                "kind": "flexible",
                "lower": 10000,
                "upper": 10832.986,
                "half": 10408.16,
            },
            {"id": "b", "name": "B", "kind": "flexible", "lower": 0, "upper": 5000, "half": 1000},
        ],
        weights={"values": {"a": 1, "b": 1}, "certainty": "fixed"},
    )
    m = make(d)
    zero = float(curve_params(10000.0, 10832.986, 10408.16)[3])
    with pytest.raises(PatchError):
        compare_allocation(
            m, [PatchOp(target="categories.a.lower", op="set", value=zero + 1e-15)], samples=200
        )


def test_compare_allocation_with_bounds_override_threads_into_tipping() -> None:
    d = raw(TWO_HOMES_CHOICE)
    m = make(d)
    res = compare_allocation(
        m,
        [PatchOp(target="categories.fun.lower", op="set", value=25_000)],
        samples=200,
        seed=0,
        analyses=True,
    )
    for tp in res.after.tipping_points:
        assert tp.flips_at is None or tp.flips_at != tp.current or tp.new_leader is not None
