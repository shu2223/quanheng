"""Tipping points, choice info value, and allocation plan sensitivities tests (design 7.4, 7.5)."""

import math

import pytest
from allocation_support import MONTHLY_NO_CHOICE, TWO_HOMES_CHOICE, make, raw

from quanheng.allocation.evaluate import draw_inputs
from quanheng.allocation.solve import solve_allocation
from quanheng.allocation.tipping import _leader_at, tipping_points


def test_tipping_points_flip_around_threshold_and_respect_bounds() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        total=[190_000, 210_000],
        choice={
            "id": "home",
            "name": "住哪套房",
            "options": [
                {"id": "A", "name": "公寓 A", "amounts": {"rent": 100000}, "value": [6, 9]},
                {"id": "B", "name": "公寓 B", "amounts": {"rent": 80000}, "value": 5},
            ],
        },
    )
    m = make(d)
    draws = draw_inputs(m, samples=300, seed=0)
    res = solve_allocation(m, samples=300, seed=0)
    assert res.verdict.choice is not None
    winner = res.verdict.choice.winner
    assert winner is not None

    pts = tipping_points(m, draws, winner)
    assert len(pts) > 0
    # At least one input flips (e.g. A's value or rent or home weight).
    flips = [tp for tp in pts if tp.flips_at is not None]
    assert flips

    # Sorting puts `within_stated_range=True` ahead of False.
    within_flags = [tp.within_stated_range for tp in pts]
    assert within_flags == sorted(within_flags, reverse=True)

    for tp in flips:
        assert tp.flips_at is not None
        assert tp.search_low - 1e-9 <= tp.flips_at <= tp.search_high + 1e-9
        # Check slightly either side of the threshold moves between winner and non-winner.
        span = max(tp.search_high - tp.search_low, 1e-6)
        eps = span * 1e-3
        left = _leader_at(m, draws, tp.target, max(tp.search_low, tp.flips_at - eps))
        right = _leader_at(m, draws, tp.target, min(tp.search_high, tp.flips_at + eps))
        assert (left == winner) != (right == winner) or (
            abs(tp.flips_at - tp.current) <= 1e-6 and left != winner
        )


def test_no_choice_has_no_tipping_or_choice_info_but_has_plan_sensitivities() -> None:
    d = raw(
        MONTHLY_NO_CHOICE,
        total=[60_000, 140_000],
        weights={"values": {"food": 60, "fun": 40}, "certainty": "high"},
    )
    res = solve_allocation(make(d), samples=1000, seed=0)
    assert res.tipping_points == []
    assert res.info_values == []
    assert len(res.plan_sensitivities) > 0
    # Total uncertainty explained is in [0, 1] and total dominates variance here.
    assert res.plan_sensitivities[0].target == "total"
    assert 0.5 < res.plan_sensitivities[0].share <= 1.0
    s0 = res.plan_sensitivities[0]
    assert s0.low_amount < s0.high_amount


def test_exact_model_has_empty_info_and_sensitivities_and_analyses_false_skips() -> None:
    d_exact = raw(
        TWO_HOMES_CHOICE,
        weights={"values": {"food": 45, "fun": 30, "home": 25}, "certainty": "fixed"},
    )
    res_ex = solve_allocation(make(d_exact), samples=200, seed=0)
    assert res_ex.info_values == []
    assert res_ex.plan_sensitivities == []

    d_unc = raw(TWO_HOMES_CHOICE, total=[180_000, 220_000])
    res_skip = solve_allocation(make(d_unc), samples=200, seed=0, analyses=False)
    assert res_skip.tipping_points == []
    assert res_skip.info_values == []
    assert res_skip.plan_sensitivities == []

    res_full = solve_allocation(make(d_unc), samples=200, seed=0, analyses=True)
    assert len(res_full.tipping_points) > 0
    assert len(res_full.plan_sensitivities) > 0
    for s in res_full.plan_sensitivities:
        assert math.isfinite(s.share) and 0.0 <= s.share <= 1.0 + 1e-9
    for iv in res_full.info_values:
        assert 0.0 <= iv.share <= 1.0 + 1e-9
    assert [iv.share for iv in res_full.info_values] == pytest.approx(
        sorted((iv.share for iv in res_full.info_values), reverse=True)
    )


def test_zero_cost_by_option_has_positive_tipping_search_range() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        choice={
            "id": "home",
            "name": "住哪套房",
            "options": [
                {"id": "a", "name": "公寓 A", "amounts": {"rent": 0}, "value": 8},
                {"id": "b", "name": "公寓 B", "amounts": {"rent": 80_000}, "value": 5},
            ],
        },
    )
    res = solve_allocation(make(d), samples=200, seed=0)
    assert res.verdict.choice is not None and res.verdict.choice.winner == "a"
    tp = next(p for p in res.tipping_points if p.target == "options.a.amounts.rent")
    assert tp.search_high > 0
    assert tp.flips_at is not None and tp.new_leader == "b"


def test_allocation_weight_tipping_uses_simplex_bounds():
    from quanheng.allocation.evaluate import draw_inputs
    from quanheng.allocation.model import AllocationModel
    from quanheng.allocation.tipping import _targets

    m = AllocationModel.model_validate(
        {
            "kind": "allocation",
            "schema_version": 1,
            "title": "t",
            "total": 100,
            "categories": [
                {
                    "kind": "flexible",
                    "id": "f1",
                    "name": "F1",
                    "lower": 0,
                    "upper": 100,
                    "half": 30,
                },
                {
                    "kind": "flexible",
                    "id": "f2",
                    "name": "F2",
                    "lower": 0,
                    "upper": 100,
                    "half": 30,
                },
                {"kind": "by_option", "id": "cost", "name": "Cost"},
            ],
            "choice": {
                "id": "ch",
                "name": "Ch",
                "options": [
                    {"id": "a", "name": "A", "amounts": {"cost": 10}, "value": 8},
                    {"id": "b", "name": "B", "amounts": {"cost": 20}, "value": 5},
                ],
            },
            "weights": {"values": {"f1": 0.2, "f2": 0.2, "ch": 0.6}, "certainty": "low"},
        }
    )
    draws = draw_inputs(m, 100, 0)
    by_name = {t.name: t for t in _targets(m, draws)}
    assert by_name["weights.ch"].stated[1] == pytest.approx(0.8031, abs=0.001)
