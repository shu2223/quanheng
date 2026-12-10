"""Structured and plain-text explanations for the allocation model (design 7, 8, 9)."""

import math

from pydantic import Field

from quanheng import zh as common
from quanheng._base import Model
from quanheng.allocation import zh
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.result import (
    AllocationResult,
    AllocationThresholds,
    AllocationTippingPoint,
    AllocationWarning,
    OptionPlan,
)
from quanheng.allocation.solve import MIN_FEASIBLE_FOR_PLAN
from quanheng.allocation.whatif import AllocationWhatIfResult
from quanheng.patch import as_said
from quanheng.robustness import InfoValue
from quanheng.text import (
    Line,
    Section,
    bulleted,
    fmt_money,
    fmt_number,
    fmt_percent,
    format_numbers,
    format_quantity,
    verdict_percent,
)

MAX_TIPPING = 5
MAX_INFO = 3
MIN_INFO_SHARE = 0.01

ASSUMPTION_SENTENCES: dict[str, str] = {
    "independent_inputs": common.ASSUMPTION_INDEPENDENT,
    "log_curve": zh.ASSUMPTION_LOG_CURVE,
    "additive_utility": zh.ASSUMPTION_ADDITIVE,
    "subjective_preferences": zh.ASSUMPTION_SUBJECTIVE,
    "uniform_range": common.ASSUMPTION_UNIFORM_RANGE,
    "triangular_three_point": common.ASSUMPTION_TRIANGULAR_THREE_POINT,
    "weight_noise": common.ASSUMPTION_LINES[4],
    "fixed_categories": zh.ASSUMPTION_FIXED_CATEGORIES,
    "choice_linear_value": zh.ASSUMPTION_CHOICE_VALUE,
}


class AllocationPlanRow(Model):
    category: str
    name: str
    central: float | None
    p5: float | None
    p50: float | None
    p95: float | None
    level: str | None
    level_label: str
    position: str | None
    at_lower_share: float | None
    at_upper_share: float | None
    text: str


class AllocationMarginalLine(Model):
    category: str
    name: str
    position: str | None
    relative_marginal: float | None
    text: str


class AllocationWhyPlanSection(Model):
    title: str
    heading: str = ""
    subtitle: str = ""
    principle: str
    lines: list[AllocationMarginalLine]


class AllocationPlanSection(Model):
    option: str | None
    option_name: str | None
    title: str
    rows: list[AllocationPlanRow]
    notes: list[str]
    feasible_share: float
    central_feasible: bool
    why_plan: AllocationWhyPlanSection | None = None


class AllocationChoiceDiffLine(Model):
    term: str
    name: str
    diff: float
    text: str


class AllocationChoiceWhySection(Model):
    title: str
    heading: str = ""
    subtitle: str = ""
    lines: list[AllocationChoiceDiffLine]
    allocatable_note: str
    disagrees_note: str | None = None


class AllocationInputInfo(Model):
    target: str
    name: str
    stated: str


class AllocationExplanation(Model):
    """Every sentence the engine says about an allocation result, in display order."""

    title: str
    choice_verdict: str | None
    choice_verdict_headline: str | None = None
    choice_verdict_detail: str | None = None
    plan_verdict: str
    plan_verdict_headline: str = ""
    plan_verdict_detail: str = ""
    win_meaning: str | None
    reminder: str
    headline_plan: AllocationPlanSection | None
    shortfalls: Section | None
    why_plan: AllocationWhyPlanSection | None
    why_choice: AllocationChoiceWhySection | None
    tipping: Section | None
    choice_info: Section | None
    plan_sensitivities: Section | None
    other_plans: list[AllocationPlanSection] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: Section
    inputs: list[AllocationInputInfo] = Field(default_factory=list)
    meta: str


class AllocationWhatIfExplanation(Model):
    changes: list[str]
    before_choice: str | None
    after_choice: str | None
    choice_flipped: str | None
    before_plan: str
    after_plan: str
    plan_level_note: str
    plan_handoff: str | None
    plan_title: str | None
    plan_lines: list[str]
    warnings: list[str]


class _Words:
    def __init__(self, model: AllocationModel) -> None:
        self.model = model
        self.unit_raw = model.unit.strip()
        self.unit = f" {self.unit_raw}" if self.unit_raw else ""
        self.unit_noun = self.unit_raw or "资源"
        self.cat_names = {c.id: (c.name.strip() or c.id) for c in model.categories}
        self.opt_names = (
            {o.id: (o.name.strip() or o.id) for o in model.choice.options}
            if model.choice is not None
            else {}
        )

    def option_name(self, oid: str | None) -> str:
        if oid is None:
            return ""
        return self.opt_names.get(oid, oid)

    def category_name(self, cid: str) -> str:
        return self.cat_names.get(cid, cid)

    def money(self, x: float) -> str:
        return f"{fmt_money(x)}{self.unit}"

    def amount_value(self, target: str, x: float) -> str:
        if target.startswith("options.") and target.endswith(".value"):
            return f"{fmt_number(x)}{zh.TIPPING_UNIT_SCORE}"
        if target.startswith("weights."):
            return fmt_number(x)
        return self.money(x)

    def stated(self, target: str) -> str:
        if target.startswith("weights."):
            wid = target.split(".")[1]
            return fmt_number(self.model.weights.normalized()[wid])
        q = self.model.quantity(target)
        assert q is not None
        if target.startswith("options.") and target.endswith(".value"):
            return f"{format_quantity(q, fmt_number)}{zh.TIPPING_UNIT_SCORE}"
        return format_quantity(q, self.money)


def _plan_share_percent(p: float, th: AllocationThresholds) -> str:
    """Format a width share percentage without rounding >threshold down onto threshold."""
    shown = int(f"{p * 100:.0f}")
    for edge in (th.firm, th.rough):
        if p > edge >= shown / 100.0:
            return f"{math.ceil(p * 1000) / 10:.1f}%"
    return fmt_percent(p)


def _signed(diff: float) -> str:
    return f"+{diff:.2f}" if diff > 0 else f"−{-diff:.2f}" if diff < 0 else "0.00"


def _same_interval(p5: float | None, p95: float | None) -> bool:
    if p5 is None or p95 is None:
        return True
    return abs(p95 - p5) <= 1e-6 * max(1.0, abs(p5), abs(p95))


def _choice_verdict_line(result: AllocationResult, w: _Words) -> str | None:
    cv = result.verdict.choice
    if cv is None:
        return None
    if cv.level == "none_feasible":
        return zh.VERDICT_CHOICE_INFEASIBLE.format(
            p=fmt_percent(result.none_feasible_share),
        )
    assert cv.winner is not None
    wname = w.option_name(cv.winner)
    p_str = verdict_percent(cv.win_rate, result.meta.thresholds)
    err = f"±{1.96 * cv.std_error * 100:.1f}%"
    if cv.level == "toss_up":
        return common.VERDICT_TOSS_UP.format(winner=wname, p=p_str, err=err)
    return common.VERDICT_DECISIVE.format(
        level=common.LEVEL_NAMES[cv.level],
        winner=wname,
        p=p_str,
        err=err,
    )


def _plan_verdict_line(result: AllocationResult, w: _Words) -> str:
    v = result.verdict
    pth = result.meta.plan_thresholds
    prefix = ""
    if v.option is not None:
        prefix = zh.VERDICT_FOR_OPTION_PREFIX.format(option=w.option_name(v.option))
    if v.plan_level == "infeasible":
        if v.choice is not None and v.choice.level == "none_feasible":
            infeas = result.none_feasible_share
        else:
            sole = result.plan_for(v.option)
            infeas = max(0.0, 1.0 - sole.feasible_share)
        return zh.VERDICT_PLAN_INFEASIBLE.format(share=fmt_percent(infeas))
    cat_name = w.category_name(v.widest_category or "")
    share_str = _plan_share_percent(v.widest_share, pth)
    if v.plan_level == "firm":
        return zh.VERDICT_PLAN_FIRM.format(
            prefix=prefix,
            threshold=fmt_percent(pth.firm),
            category=cat_name,
            share=share_str,
        )
    if v.plan_level == "rough":
        return zh.VERDICT_PLAN_ROUGH.format(prefix=prefix, category=cat_name, share=share_str)
    return zh.VERDICT_PLAN_WIDE.format(prefix=prefix, category=cat_name, share=share_str)


def _build_plan_section(
    model: AllocationModel,
    plan: OptionPlan,
    w: _Words,
    *,
    is_other: bool = False,
    bounds_override: dict[str, tuple[float, float]] | None = None,
) -> AllocationPlanSection:
    opt_name = w.option_name(plan.option) if plan.option is not None else None
    alloc_str = w.money(plan.central_allocatable)
    if is_other:
        assert opt_name is not None
        if not plan.enough_samples:
            title = zh.OTHER_OPTION_INFEASIBLE.format(
                option=opt_name,
                share=fmt_percent(plan.feasible_share),
                min_count=MIN_FEASIBLE_FOR_PLAN,
            )
            return AllocationPlanSection(
                option=plan.option,
                option_name=opt_name,
                title=title,
                rows=[],
                notes=[],
                feasible_share=plan.feasible_share,
                central_feasible=plan.central_feasible,
            )
        title = zh.OTHER_OPTION_TITLE.format(option=opt_name, allocatable=alloc_str)
    else:
        whom = zh.PLAN_OPTION_PREFIX.format(option=opt_name) if opt_name else ""
        title = zh.PLAN_TITLE.format(whom=whom, allocatable=alloc_str)

    rows: list[AllocationPlanRow] = []
    notes: list[str] = []
    has_uncertainty = False
    max_se = 0.0

    for cp in plan.categories:
        cname = w.category_name(cp.category)
        lvl_label = zh.PLAN_LABEL_SHORT.get(cp.level or "", "")
        central_s = fmt_money(cp.central) if cp.central is not None else "—"
        if cp.p5 is not None and cp.p95 is not None and not _same_interval(cp.p5, cp.p95):
            has_uncertainty = True
            line_text = zh.PLAN_LINE.format(
                name=cname,
                central=central_s,
                low=fmt_money(cp.p5),
                high=fmt_money(cp.p95),
                unit=w.unit,
                level=lvl_label,
            )
        else:
            line_text = zh.PLAN_LINE_EXACT.format(
                name=cname,
                central=central_s,
                unit=w.unit,
                level=lvl_label,
            )
        if cp.endpoint_se is not None and cp.endpoint_se > max_se:
            max_se = cp.endpoint_se
        rows.append(
            AllocationPlanRow(
                category=cp.category,
                name=cname,
                central=cp.central,
                p5=cp.p5,
                p50=cp.p50,
                p95=cp.p95,
                level=cp.level,
                level_label=lvl_label,
                position=cp.position,
                at_lower_share=cp.at_lower_share,
                at_upper_share=cp.at_upper_share,
                text=line_text,
            )
        )

    if not is_other and has_uncertainty:
        notes.append(zh.PLAN_WHAT_INTERVAL)
        notes.append(zh.PLAN_NO_CORNER)
    cat_map = {c.id: c for c in model.flexible()}
    for cp in plan.categories:
        cname = w.category_name(cp.category)
        flex = cat_map[cp.category]
        eff_lo, eff_hi = (
            bounds_override[cp.category]
            if bounds_override and cp.category in bounds_override
            else (flex.lower, flex.upper)
        )
        if cp.at_lower_share is not None and cp.at_lower_share >= 0.5:
            notes.append(
                zh.PLAN_PINNED_LOWER.format(
                    name=cname,
                    share=fmt_percent(cp.at_lower_share),
                    limit=w.money(eff_lo),
                )
            )
        if cp.at_upper_share is not None and cp.at_upper_share >= 0.5:
            notes.append(
                zh.PLAN_PINNED_UPPER.format(
                    name=cname,
                    share=fmt_percent(cp.at_upper_share),
                    limit=w.money(eff_hi),
                )
            )
    if plan.surplus_share > 0 and plan.surplus_p5 is not None and plan.surplus_p95 is not None:
        if _same_interval(plan.surplus_p5, plan.surplus_p95):
            notes.append(
                zh.PLAN_SURPLUS_EXACT.format(amount=fmt_money(plan.surplus_p5), unit=w.unit)
            )
        else:
            notes.append(
                zh.PLAN_SURPLUS.format(
                    share=fmt_percent(plan.surplus_share),
                    low=fmt_money(plan.surplus_p5),
                    high=fmt_money(plan.surplus_p95),
                    unit=w.unit,
                )
            )
    if has_uncertainty and max_se > 0:
        notes.append(zh.PLAN_ENDPOINT_SE.format(se=fmt_money(max_se), unit=w.unit))

    return AllocationPlanSection(
        option=plan.option,
        option_name=opt_name,
        title=title,
        rows=rows,
        notes=notes,
        feasible_share=plan.feasible_share,
        central_feasible=plan.central_feasible,
        why_plan=_why_plan_section(plan, w),
    )


def _shortfall_section(
    model: AllocationModel,
    result: AllocationResult,
    w: _Words,
    bounds_override: dict[str, tuple[float, float]] | None = None,
) -> Section:
    sum_lo = sum(
        float(bounds_override[c.id][0])
        if bounds_override and c.id in bounds_override
        else float(c.lower)
        for c in model.flexible()
    )
    items: list[Line] = []
    for p in result.plans:
        prefix = f"选 {w.option_name(p.option)}：" if p.option is not None else ""
        gap = max(0.0, p.central_shortfall)
        items.append(
            Line(
                text=zh.SHORTFALL_LINE.format(
                    prefix=prefix,
                    need=w.money(sum_lo),
                    have=w.money(p.central_allocatable),
                    gap=w.money(gap),
                )
            )
        )
    return Section(title=zh.SHORTFALL_TITLE, items=items, notes=[])


def _why_plan_section(plan: OptionPlan, w: _Words) -> AllocationWhyPlanSection | None:
    if not plan.central_feasible:
        return None
    lines: list[AllocationMarginalLine] = []
    for cp in plan.categories:
        cname = w.category_name(cp.category)
        amt = w.money(cp.central or 0.0)
        if cp.position == "interior":
            text = zh.WHY_INTERIOR.format(name=cname, amount=amt)
        elif cp.position == "lower":
            if cp.relative_marginal is None:
                text = zh.WHY_AT_LOWER_ALL_FIXED.format(name=cname, amount=amt)
            else:
                text = zh.WHY_AT_LOWER.format(
                    name=cname, amount=amt, ratio=fmt_number(cp.relative_marginal)
                )
        else:
            if cp.relative_marginal is None:
                text = zh.WHY_AT_UPPER_SURPLUS.format(name=cname, amount=amt)
            else:
                text = zh.WHY_AT_UPPER.format(
                    name=cname, amount=amt, ratio=fmt_number(cp.relative_marginal)
                )
        lines.append(
            AllocationMarginalLine(
                category=cp.category,
                name=cname,
                position=cp.position,
                relative_marginal=cp.relative_marginal,
                text=text,
            )
        )
    title = (
        zh.WHY_PLAN_TITLE_FOR_OPTION.format(option=w.option_name(plan.option))
        if plan.option is not None
        else zh.WHY_PLAN_TITLE
    )
    why_heading, _, why_rest = title.partition("（")
    return AllocationWhyPlanSection(
        title=title,
        heading=why_heading,
        subtitle=why_rest.removesuffix("）") if why_rest else "",
        principle=zh.WHY_PLAN_PRINCIPLE,
        lines=lines,
    )


def _why_choice_section(
    model: AllocationModel, result: AllocationResult, w: _Words
) -> AllocationChoiceWhySection | None:
    cv = result.verdict.choice
    if model.choice is None or cv is None or cv.winner is None or cv.runner_up is None:
        return None
    plans_by_opt = {p.option: p for p in result.plans if p.option is not None}
    win_p = plans_by_opt.get(cv.winner)
    run_p = plans_by_opt.get(cv.runner_up)
    if win_p is None or run_p is None:
        return None

    win_name = w.option_name(cv.winner)
    run_name = w.option_name(cv.runner_up)

    if not (win_p.central_feasible and run_p.central_feasible):
        infeas = win_name if not win_p.central_feasible else run_name
        note = zh.WHY_CHOICE_ALLOCATABLE_ONE.format(option=infeas)
        title = zh.WHY_CHOICE_TITLE.format(winner=win_name, other=run_name)
        heading, _, rest = title.partition("（")
        return AllocationChoiceWhySection(
            title=title,
            heading=heading,
            subtitle=rest.removesuffix("）") if rest else "",
            lines=[],
            allocatable_note=note,
        )

    diffs: list[AllocationChoiceDiffLine] = []
    for wid in model.weighted_ids():
        d = float(
            win_p.central_contributions.get(wid, 0.0) - run_p.central_contributions.get(wid, 0.0)
        )
        if wid == model.choice.id:
            tname = zh.WHY_CHOICE_SELF.format(name=model.choice.name.strip() or wid)
        else:
            tname = w.category_name(wid)
        diffs.append(
            AllocationChoiceDiffLine(
                term=wid,
                name=tname,
                diff=d,
                text=f"{tname} {_signed(d)}",
            )
        )
    diffs.sort(key=lambda item: -abs(item.diff))

    disagrees_warn = next(
        (warn for warn in result.warnings if warn.code == "central_disagrees"), None
    )
    dis_note = (
        zh.CENTRAL_DISAGREES.format(
            central=w.option_name(disagrees_warn.target),
            winner=win_name,
        )
        if disagrees_warn is not None and disagrees_warn.target
        else None
    )
    title = zh.WHY_CHOICE_TITLE.format(winner=win_name, other=run_name)
    heading, _, rest = title.partition("（")
    return AllocationChoiceWhySection(
        title=title,
        heading=heading,
        subtitle=rest.removesuffix("）") if rest else "",
        lines=diffs,
        allocatable_note=zh.WHY_CHOICE_ALLOCATABLE.format(
            winner=win_name,
            win_amt=w.money(win_p.central_allocatable),
            other=run_name,
            lose_amt=w.money(run_p.central_allocatable),
        ),
        disagrees_note=dis_note,
    )


def _tipping_section(
    model: AllocationModel, points: list[AllocationTippingPoint], w: _Words
) -> Section | None:
    if model.choice is None or not points:
        return None
    flips = [tp for tp in points if tp.flips_at is not None]
    shown = flips[:MAX_TIPPING]
    items: list[Line] = []
    for tp in shown:
        assert tp.flips_at is not None
        tname = model.target_name(tp.target)
        if abs(tp.flips_at - tp.current) <= 1e-9 * max(1.0, abs(tp.current)):
            text = zh.TIPPING_AT_CURRENT.format(
                name=tname,
                value=w.amount_value(tp.target, tp.flips_at),
            )
        else:
            direction = common.ABOVE if tp.flips_at > tp.current else common.BELOW
            text = zh.TIPPING_VALUE.format(
                name=tname,
                direction=direction,
                value=w.amount_value(tp.target, tp.flips_at),
                stated=w.stated(tp.target),
            )
        if tp.new_leader is None:
            text += zh.TIPPING_NO_FEASIBLE
        items.append(Line(target=tp.target, text=text))

    notes: list[str] = []
    extra = len(flips) - len(shown)
    if extra > 0:
        notes.append(zh.TIPPING_MORE.format(k=extra))
    unchanged = len(points) - len(flips)
    if not flips:
        notes.append(zh.TIPPING_NONE)
    elif unchanged > 0:
        notes.append(zh.TIPPING_REST.format(n=unchanged))
    notes.append(zh.TIPPING_SEARCH_RANGE)
    return Section(title=zh.TIPPING_TITLE, items=items, notes=notes)


def _choice_info_section(
    model: AllocationModel, result: AllocationResult, infos: list[InfoValue], w: _Words
) -> Section | None:
    cv = result.verdict.choice
    if model.choice is None or cv is None or cv.winner is None:
        return None
    kept = [v for v in infos if v.share >= MIN_INFO_SHARE][:MAX_INFO]
    if not kept:
        if not infos:
            return None
        return Section(title=zh.INFO_CHOICE_TITLE, items=[], notes=[common.INFO_NONE])
    leader_name = w.option_name(cv.winner)
    items: list[Line] = []
    for v in kept:
        tname = model.target_name(v.target)
        tmpl = zh.INFO_CHOICE_WEIGHT if v.target.startswith("weights.") else zh.INFO_CHOICE_LINE
        items.append(
            Line(
                target=v.target,
                text=tmpl.format(
                    name=tname,
                    leader=leader_name,
                    low=fmt_percent(v.leader_win_rate_low),
                    high=fmt_percent(v.leader_win_rate_high),
                ),
            )
        )
    return Section(title=zh.INFO_CHOICE_TITLE, items=items, notes=[])


def _sensitivity_section(
    model: AllocationModel, result: AllocationResult, w: _Words
) -> Section | None:
    sens = result.plan_sensitivities
    if not sens:
        return None
    kept = [s for s in sens if s.share >= MIN_INFO_SHARE][:MAX_INFO]
    if not kept:
        return Section(title=zh.INFO_SENSITIVITY_TITLE, items=[], notes=[zh.INFO_SENSITIVITY_NONE])
    items = [
        Line(
            target=s.target,
            text=zh.INFO_SENSITIVITY_LINE.format(
                name=model.target_name(s.target),
                share=fmt_percent(s.share),
                cat=w.category_name(s.top_category),
                low=w.money(s.low_amount),
                high=w.money(s.high_amount),
            ),
        )
        for s in kept
    ]
    return Section(title=zh.INFO_SENSITIVITY_TITLE, items=items, notes=[])


def _warning_lines(
    result: AllocationResult, warnings: list[AllocationWarning], w: _Words
) -> list[str]:
    out: list[str] = []
    for warn in warnings:
        if warn.code == "no_uncertainty":
            out.append(zh.NO_UNCERTAINTY)
        elif warn.code == "central_disagrees" and result.verdict.choice is not None:
            out.append(
                zh.CENTRAL_DISAGREES.format(
                    central=w.option_name(warn.target),
                    winner=w.option_name(result.verdict.choice.winner),
                )
            )
        elif warn.code == "central_outside" and warn.target is not None:
            out.append(zh.CENTRAL_OUTSIDE.format(category=w.category_name(warn.target)))
        elif warn.code == "poor_consistency":
            out.append(zh.POOR_CONSISTENCY)
        elif warn.code == "few_samples":
            if warn.target is not None:
                out.append(
                    zh.FEW_SAMPLES.format(
                        option=w.option_name(warn.target), min_count=MIN_FEASIBLE_FOR_PLAN
                    )
                )
            else:
                out.append(zh.FEW_SAMPLES_SINGLE.format(min_count=MIN_FEASIBLE_FOR_PLAN))
        elif warn.code == "extrapolated" and warn.target is not None:
            out.append(zh.EXTRAPOLATED.format(category=w.category_name(warn.target)))
    return out


def _meta_line(result: AllocationResult) -> str:
    m = result.meta
    return common.META_LINE.format(
        samples=fmt_number(m.samples),
        seed=m.seed,
        engine=m.engine_version,
        numpy=m.numpy_version,
    )


def explain_allocation_sections(
    model: AllocationModel,
    result: AllocationResult,
    *,
    bounds_override: dict[str, tuple[float, float]] | None = None,
) -> AllocationExplanation:
    """Build structured explanation sections for the web UI and CLI renderer."""
    w = _Words(model)
    title = model.title.strip() or model.title
    cv_line = _choice_verdict_line(result, w)
    plan_line = _plan_verdict_line(result, w)
    win_meaning = (
        zh.VERDICT_CHOICE_WINNING.format(unit_noun=w.unit_noun)
        if model.choice is not None
        else None
    )

    none_feas_mode = (
        result.verdict.choice is not None and result.verdict.choice.level == "none_feasible"
    )
    single_infeas = model.choice is None and result.verdict.plan_level == "infeasible"

    headline_sec: AllocationPlanSection | None = None
    shortfalls_sec: Section | None = None
    why_plan_sec: AllocationWhyPlanSection | None = None
    other_secs: list[AllocationPlanSection] = []

    if none_feas_mode or single_infeas:
        shortfalls_sec = _shortfall_section(model, result, w, bounds_override)
    else:
        head_plan = result.plan_for(result.verdict.option)
        headline_sec = _build_plan_section(
            model, head_plan, w, is_other=False, bounds_override=bounds_override
        )
        why_plan_sec = _why_plan_section(head_plan, w)
        for p in result.plans:
            if p.option != head_plan.option:
                other_secs.append(
                    _build_plan_section(
                        model, p, w, is_other=True, bounds_override=bounds_override
                    )
                )

    assumptions = Section(
        title=common.ASSUMPTIONS_TITLE,
        items=[],
        notes=[ASSUMPTION_SENTENCES.get(k, k) for k in result.assumptions],
    )
    inputs_info = [
        AllocationInputInfo(
            target=t,
            name=model.target_name(t),
            stated=w.stated(t),
        )
        for t, _ in model.numbers()
    ]
    cv_head: str | None = None
    cv_detail: str | None = None
    if cv_line is not None:
        cv_head, _, cv_detail = cv_line.partition("\u3000")
    pv_head, _, pv_detail = plan_line.partition("\u3000")
    return AllocationExplanation(
        title=title,
        choice_verdict=cv_line,
        choice_verdict_headline=cv_head,
        choice_verdict_detail=cv_detail,
        plan_verdict=plan_line,
        plan_verdict_headline=pv_head,
        plan_verdict_detail=pv_detail,
        win_meaning=win_meaning,
        reminder=zh.REMINDER,
        headline_plan=headline_sec,
        shortfalls=shortfalls_sec,
        why_plan=why_plan_sec,
        why_choice=_why_choice_section(model, result, w),
        tipping=_tipping_section(model, result.tipping_points, w),
        choice_info=_choice_info_section(model, result, result.info_values, w),
        plan_sensitivities=_sensitivity_section(model, result, w),
        other_plans=other_secs,
        warnings=_warning_lines(result, result.warnings, w),
        assumptions=assumptions,
        inputs=inputs_info,
        meta=_meta_line(result),
    )


def _render_plan_block(sec: AllocationPlanSection) -> list[str]:
    lines = [sec.title]
    for row in sec.rows:
        lines.append(f"{common.INDENT}{row.text}")
    for note in sec.notes:
        lines.append(f"{common.BULLET}{note}")
    return lines


def explain_allocation(
    model: AllocationModel,
    result: AllocationResult,
    *,
    bounds_override: dict[str, tuple[float, float]] | None = None,
) -> str:
    """Render plain-text CLI explanation matching design section 9."""
    ex = explain_allocation_sections(model, result, bounds_override=bounds_override)
    blocks: list[list[str]] = []

    top = [ex.title]
    if ex.choice_verdict:
        top.append(ex.choice_verdict)
    top.append(ex.plan_verdict)
    if ex.win_meaning:
        top.append(ex.win_meaning)
    top.append(ex.reminder)
    blocks.append(top)

    if ex.headline_plan is not None:
        blocks.append(_render_plan_block(ex.headline_plan))
    if ex.shortfalls is not None:
        blocks.append(bulleted(ex.shortfalls))
    if ex.why_plan is not None:
        wp = [ex.why_plan.title, f"{common.BULLET}{ex.why_plan.principle}"]
        wp.extend(f"{common.BULLET}{line.text}" for line in ex.why_plan.lines)
        blocks.append(wp)
    if ex.why_choice is not None:
        wc = [ex.why_choice.title]
        wc.extend(f"{common.INDENT}{line.text}" for line in ex.why_choice.lines)
        wc.append(f"{common.BULLET}{ex.why_choice.allocatable_note}")
        if ex.why_choice.disagrees_note:
            wc.append(f"{common.BULLET}{ex.why_choice.disagrees_note}")
        blocks.append(wc)
    if ex.tipping is not None:
        blocks.append(bulleted(ex.tipping))
    if ex.choice_info is not None:
        blocks.append(bulleted(ex.choice_info))
    if ex.plan_sensitivities is not None:
        blocks.append(bulleted(ex.plan_sensitivities))
    for op in ex.other_plans:
        blocks.append(_render_plan_block(op))
    if ex.warnings:
        blocks.append([f"{common.BULLET}{warn}" for warn in ex.warnings])
    blocks.append(bulleted(ex.assumptions))
    blocks.append([ex.meta])

    return "\n\n".join("\n".join(b) for b in blocks)


def explain_allocation_whatif_sections(
    model: AllocationModel, result: AllocationWhatIfResult
) -> AllocationWhatIfExplanation:
    """Build structured before/after explanation for allocation what-if."""
    w = _Words(model)

    def _side(target: str, numbers: list[float]) -> str:
        if target.startswith("weights."):
            return format_numbers(numbers, fmt_number)
        return as_said(numbers)

    changes = [
        common.WHATIF_CHANGE.format(
            target=model.target_name(c.target),
            before=_side(c.target, c.before),
            after=_side(c.target, c.after),
        )
        for c in result.changes
    ]
    bc = _choice_verdict_line(result.before, w)
    ac = _choice_verdict_line(result.after, w)
    flipped: str | None = None
    if bc is not None and ac is not None:
        flipped = common.WHATIF_FLIPPED if result.winner_changed else common.WHATIF_NOT_FLIPPED

    bp = _plan_verdict_line(result.before, w)
    ap = _plan_verdict_line(result.after, w)
    b_lvl = zh.PLAN_LEVEL_NAMES[result.before.verdict.plan_level]
    a_lvl = zh.PLAN_LEVEL_NAMES[result.after.verdict.plan_level]
    lvl_note = (
        zh.WHATIF_PLAN_LEVEL.format(before=b_lvl, after=a_lvl)
        if result.plan_level_changed
        else zh.WHATIF_PLAN_LEVEL_SAME.format(level=a_lvl)
    )

    handoff: str | None = None
    b_opt = result.before.verdict.option
    a_opt = result.after.verdict.option
    if b_opt != a_opt and b_opt is not None and a_opt is not None:
        handoff = zh.WHATIF_PLAN_HANDOFF.format(
            before=w.option_name(b_opt), after=w.option_name(a_opt)
        )

    plan_title: str | None = None
    plan_lines: list[str] = []
    b_plan = next((p for p in result.before.plans if p.option == b_opt), None)
    a_plan = next((p for p in result.after.plans if p.option == a_opt), None)
    if a_opt is not None and b_opt == a_opt:
        plan_title = zh.WHATIF_PLAN_PREFIX.format(option=w.option_name(a_opt))
    if (
        b_plan is not None
        and a_plan is not None
        and (b_plan.central_feasible or a_plan.central_feasible)
    ):
        for b_cp, a_cp in zip(b_plan.categories, a_plan.categories, strict=True):
            cname = w.category_name(a_cp.category)
            bc_s = w.money(b_cp.central) if b_cp.central is not None else "—"
            ac_s = w.money(a_cp.central) if a_cp.central is not None else "—"
            if (
                b_cp.p5 is not None
                and b_cp.p95 is not None
                and a_cp.p5 is not None
                and a_cp.p95 is not None
                and (not _same_interval(b_cp.p5, b_cp.p95) or not _same_interval(a_cp.p5, a_cp.p95))
            ):
                plan_lines.append(
                    zh.WHATIF_PLAN_LINE.format(
                        name=cname,
                        before_central=bc_s,
                        before_low=fmt_money(b_cp.p5),
                        before_high=fmt_money(b_cp.p95),
                        after_central=ac_s,
                        after_low=fmt_money(a_cp.p5),
                        after_high=fmt_money(a_cp.p95),
                    )
                )
            else:
                plan_lines.append(
                    zh.WHATIF_PLAN_EXACT.format(
                        name=cname,
                        before_central=bc_s,
                        after_central=ac_s,
                    )
                )

    extra_warns = _warning_lines(
        result.after,
        [warn for warn in result.after.warnings if warn.code == "extrapolated"],
        w,
    )
    return AllocationWhatIfExplanation(
        changes=changes,
        before_choice=bc,
        after_choice=ac,
        choice_flipped=flipped,
        before_plan=bp,
        after_plan=ap,
        plan_level_note=lvl_note,
        plan_handoff=handoff,
        plan_title=plan_title,
        plan_lines=plan_lines,
        warnings=extra_warns,
    )


def explain_allocation_whatif(model: AllocationModel, result: AllocationWhatIfResult) -> str:
    """Render plain-text CLI comparison for `quanheng whatif`."""
    ex = explain_allocation_whatif_sections(model, result)
    blocks: list[list[str]] = [ex.changes]
    verdict_block: list[str] = []
    if ex.before_choice and ex.after_choice:
        verdict_block.append(common.WHATIF_BEFORE.format(verdict=ex.before_choice))
        verdict_block.append(common.WHATIF_AFTER.format(verdict=ex.after_choice))
        if ex.choice_flipped:
            verdict_block.append(ex.choice_flipped)
    verdict_block.append(common.WHATIF_BEFORE.format(verdict=ex.before_plan))
    verdict_block.append(common.WHATIF_AFTER.format(verdict=ex.after_plan))
    verdict_block.append(ex.plan_level_note)
    blocks.append(verdict_block)

    plan_block: list[str] = []
    if ex.plan_handoff:
        plan_block.append(ex.plan_handoff)
    if ex.plan_title:
        plan_block.append(ex.plan_title)
    plan_block.extend(f"{common.INDENT}{line}" for line in ex.plan_lines)
    if plan_block:
        blocks.append(plan_block)
    if ex.warnings:
        blocks.append(ex.warnings)
    return "\n\n".join("\n".join(b) for b in blocks)
