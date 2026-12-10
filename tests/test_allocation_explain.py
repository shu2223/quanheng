"""Tests for structured and text explanations of allocation results and what-if (design 7)."""

import pytest
from allocation_support import MONTHLY_NO_CHOICE, TWO_HOMES_CHOICE, make, raw

from quanheng.allocation.explain import (
    explain_allocation,
    explain_allocation_sections,
    explain_allocation_whatif,
    explain_allocation_whatif_sections,
)
from quanheng.allocation.solve import solve_allocation
from quanheng.allocation.whatif import compare_allocation
from quanheng.patch import PatchOp


def test_explain_choice_allocation_includes_all_required_sections_and_reminder() -> None:
    d = raw(
        TWO_HOMES_CHOICE,
        total=[185_000, 215_000],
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
    res = solve_allocation(m, samples=400, seed=0)
    sec = explain_allocation_sections(m, res)
    txt = explain_allocation(m, res)

    assert sec.title == m.title
    assert sec.choice_verdict is not None
    assert sec.win_meaning is not None
    assert sec.headline_plan is not None
    assert sec.why_plan is not None
    assert sec.why_choice is not None
    assert sec.tipping is not None
    assert len(sec.other_plans) == 1
    assert "曲线和权重是你的偏好" in txt
    assert "不能每类都取下端或都取上端" in txt
    assert "再多一元的好处相等" in txt
    assert "如果选" in txt
    # Threshold safety wording check: intervals never called "保证"
    assert "保证" not in txt
    assert "客观" not in txt


def test_explain_no_choice_and_pinned_surplus_and_shortfalls() -> None:
    # 1. Surplus case
    d_surp = raw(MONTHLY_NO_CHOICE, total=[155_000, 175_000])
    m_surp = make(d_surp)
    res_surp = solve_allocation(m_surp, samples=300, seed=0)
    txt_surp = explain_allocation(m_surp, res_surp)
    sec_surp = explain_allocation_sections(m_surp, res_surp)
    assert sec_surp.choice_verdict is None
    assert sec_surp.why_choice is None
    assert sec_surp.tipping is None
    assert "还有剩" in txt_surp

    # 2. Majority infeasible shortfall mode
    d_low = raw(MONTHLY_NO_CHOICE, total=[10_000, 32_000])
    m_low = make(d_low)
    res_low = solve_allocation(m_low, samples=300, seed=0)
    sec_low = explain_allocation_sections(m_low, res_low)
    txt_low = explain_allocation(m_low, res_low)
    assert sec_low.headline_plan is None
    assert sec_low.shortfalls is not None
    assert "多数情况下不够分" in txt_low
    assert "按中心值还差多少" in txt_low


def test_explain_whatif_handoff_and_extrapolated_warning() -> None:
    m = make(
        raw(
            TWO_HOMES_CHOICE,
            total=[190_000, 210_000],
            weights={"values": {"food": 45, "fun": 30, "home": 25}, "certainty": "high"},
        )
    )
    cmp = compare_allocation(
        m,
        [
            PatchOp(target="weights.home", op="set", value=0.6),
            PatchOp(target="categories.food.lower", op="set", value=20000),
        ],
        samples=300,
        seed=0,
    )
    ex = explain_allocation_whatif_sections(m, cmp)
    txt = explain_allocation_whatif(m, cmp)
    assert len(ex.changes) == 2
    assert ex.plan_handoff is not None
    assert any("外推" in w for w in ex.warnings)
    assert "之前" in txt and "之后" in txt and "外推" in txt


def test_explain_whatif_rounds_fractional_weight_changes() -> None:
    m = make(
        raw(
            TWO_HOMES_CHOICE,
            total=[190_000, 210_000],
            weights={"values": {"food": 4, "fun": 3, "home": 2}, "certainty": "high"},
        )
    )
    cmp = compare_allocation(
        m,
        [PatchOp(target="weights.home", op="set", value=0.6)],
        samples=300,
        seed=0,
    )
    ex = explain_allocation_whatif_sections(m, cmp)
    assert len(ex.changes) == 1
    assert "0.2222" in ex.changes[0]
    assert "0.222222" not in ex.changes[0]


def test_endpoint_sampling_error_is_the_half_width_as_computed_not_scaled_again() -> None:
    from quanheng.text import fmt_money

    m = make(raw(TWO_HOMES_CHOICE))
    res = solve_allocation(m, samples=2_000, seed=0)
    sec = explain_allocation_sections(m, res)
    assert sec.headline_plan is not None
    plan = res.plan_for(res.verdict.option) if res.verdict.option is not None else res.plans[0]
    widest = max(cp.endpoint_se for cp in plan.categories if cp.endpoint_se is not None)
    assert widest > 0
    assert any(f"±{fmt_money(widest)}" in note for note in sec.headline_plan.notes)


def test_other_plans_keep_factual_notes_and_none_feasible_avoids_hard_constraint_copy() -> None:
    from quanheng.allocation import zh as alloc_zh
    from quanheng.text import fmt_money

    m = make(raw(TWO_HOMES_CHOICE))
    res = solve_allocation(m, samples=2_000, seed=0)
    sec = explain_allocation_sections(m, res)
    assert len(sec.other_plans) == 1
    other_sec = sec.other_plans[0]
    other_plan = res.plan_for(other_sec.option)
    widest = max(cp.endpoint_se for cp in other_plan.categories if cp.endpoint_se is not None)
    assert any(f"±{fmt_money(widest)}" in note for note in other_sec.notes)
    assert alloc_zh.PLAN_WHAT_INTERVAL not in other_sec.notes
    assert alloc_zh.PLAN_NO_CORNER not in other_sec.notes

    infeas_m = make(
        raw(
            TWO_HOMES_CHOICE,
            total=50_000,
        )
    )
    infeas_res = solve_allocation(infeas_m, samples=200, seed=0)
    infeas_sec = explain_allocation_sections(infeas_m, infeas_res)
    assert infeas_sec.choice_verdict is not None
    assert "硬约束" not in infeas_sec.choice_verdict


def test_explain_uses_result_plans_without_recomputing_evaluate_central(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import quanheng.allocation.evaluate as alloc_eval

    m = make(raw(TWO_HOMES_CHOICE))
    res = solve_allocation(m, samples=200, seed=0)

    def _boom(*_args: object, **_kwargs: object) -> object:
        raise AssertionError(
            "explain should reuse result.plans instead of calling evaluate_central"
        )

    monkeypatch.setattr(alloc_eval, "evaluate_central", _boom)
    sec = explain_allocation_sections(m, res)
    assert sec.why_choice is not None and len(sec.why_choice.lines) > 0
