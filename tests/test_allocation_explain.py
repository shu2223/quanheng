"""Tests for structured and text explanations of allocation results and what-if (design 7)."""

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
