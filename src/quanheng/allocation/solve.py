"""Solve an allocation model by sampling and aggregate verdicts, intervals, and caveats."""

import math
from collections.abc import Mapping

import numpy as np
import scipy.stats
from numpy.typing import NDArray

from quanheng.allocation.curve import curve_params
from quanheng.allocation.evaluate import (
    TIE_TOL,
    CentralOptionEvaluation,
    DrawnInputs,
    Evaluation,
    draw_inputs,
    evaluate_central,
    evaluate_draws,
)
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.result import (
    AllocationMeta,
    AllocationResult,
    AllocationThresholds,
    AllocationVerdict,
    AllocationWarning,
    CategoryPlan,
    ChoiceVerdict,
    OptionPlan,
    PlanLevel,
    Position,
)
from quanheng.robustness import Thresholds, make_meta, std_error, verdict_level
from quanheng.weights import POOR_CONSISTENCY

MIN_FEASIBLE_FOR_PLAN = 100
_RANK: dict[PlanLevel, int] = {"firm": 0, "rough": 1, "wide": 2, "infeasible": 3}

ASSUMPTIONS_BASE = [
    "independent_inputs",
    "log_curve",
    "additive_utility",
    "subjective_preferences",
    "uniform_range",
    "triangular_three_point",
    "weight_noise",
]


def _assumptions(model: AllocationModel) -> list[str]:
    codes = list(ASSUMPTIONS_BASE)
    if model.fixed():
        codes.append("fixed_categories")
    if model.choice is not None:
        codes.append("choice_linear_value")
    return codes


def _endpoint_se(sorted_vals: NDArray[np.float64], q: float) -> float:
    """Distribution-free 95% CI half-width for quantile `q` via binomial order statistics (6.6)."""
    m = len(sorted_vals)
    lo_idx = int(max(0, math.floor(float(scipy.stats.binom.ppf(0.025, m, q))) - 1))
    hi_idx = int(min(m - 1, math.ceil(float(scipy.stats.binom.ppf(0.975, m, q)))))
    return 0.5 * float(sorted_vals[hi_idx] - sorted_vals[lo_idx])


def _plan_level(width_share: float, thresholds: AllocationThresholds) -> PlanLevel:
    if width_share <= thresholds.firm + 1e-12:
        return "firm"
    if width_share <= thresholds.rough + 1e-12:
        return "rough"
    return "wide"


def _central_position_and_marginal(
    *,
    x: float,
    lower: float,
    upper: float,
    c: float,
    zero: float,
    water_level: float,
    surplus: float,
) -> tuple[Position, float | None]:
    if surplus > 0.0 or water_level == 0.0:
        return ("lower" if c == 0.0 else "upper"), None
    tol = 1e-9 * max(upper - lower, 1.0)
    if x <= lower + tol:
        pos: Position = "lower"
    elif x >= upper - tol:
        pos = "upper"
    else:
        pos = "interior"
    marginal = c / (x - zero)
    return pos, float(marginal / water_level)


def _choice_verdict(ev: Evaluation, thresholds: Thresholds, samples: int) -> ChoiceVerdict | None:
    if not ev.win_shares:
        return None
    ranked = sorted(ev.win_shares.items(), key=lambda item: (-item[1], item[0]))
    top_id, top_rate = ranked[0]
    second_id = ranked[1][0] if len(ranked) > 1 else None
    if ev.none_feasible_share > top_rate:
        return ChoiceVerdict(
            level="none_feasible",
            winner=None,
            runner_up=top_id,
            win_rate=top_rate,
            std_error=std_error(top_rate, samples),
        )
    level = verdict_level(top_rate, thresholds)
    return ChoiceVerdict(
        level=level,
        winner=top_id,
        runner_up=second_id,
        win_rate=top_rate,
        std_error=std_error(top_rate, samples),
    )


def _option_plan(
    model: AllocationModel,
    *,
    oe_index: int,
    ev: Evaluation,
    central_eval: CentralOptionEvaluation,
    central_total: float,
    plan_thresholds: AllocationThresholds,
    total_samples: int,
) -> OptionPlan:
    oe = ev.options[oe_index]
    feas_mask = oe.batch.feasible
    feas_count = int(feas_mask.sum())
    feas_share = float(feas_count / total_samples)
    enough = feas_count >= MIN_FEASIBLE_FOR_PLAN
    flexibles = model.flexible()
    k = len(flexibles)

    # Central curve parameters for position and relative marginal (6.7).
    base_weights = model.weights.normalized()
    wids = model.weighted_ids()
    curve_lo = np.array([float(cat.lower) for cat in flexibles], dtype=np.float64)
    curve_hi = np.array([float(cat.upper) for cat in flexibles], dtype=np.float64)
    halves = np.array([float(cat.half.central) for cat in flexibles], dtype=np.float64)
    _a, _d_orig, ln1pa, zero = curve_params(curve_lo, curve_hi, halves)
    c_central = np.array([base_weights[wids[j]] / ln1pa[j] for j in range(k)], dtype=np.float64)

    eff_lo_0 = ev.lower_bounds[0]
    eff_hi_0 = ev.upper_bounds[0]

    cat_plans: list[CategoryPlan] = []
    widest_cat: str | None = None
    widest_share = 0.0
    worst_rank = 0

    for j, cat in enumerate(flexibles):
        central_amt = float(central_eval.amounts[j]) if central_eval.feasible else None
        if central_eval.feasible:
            pos, rel_m = _central_position_and_marginal(
                x=float(central_eval.amounts[j]),
                lower=float(eff_lo_0[j]),
                upper=float(eff_hi_0[j]),
                c=float(c_central[j]),
                zero=float(zero[j]),
                water_level=central_eval.water_level,
                surplus=central_eval.surplus,
            )
        else:
            pos, rel_m = None, None

        p5: float | None
        p50: float | None
        p95: float | None
        wshare: float | None
        at_lo: float | None
        at_hi: float | None
        se: float | None
        lvl: PlanLevel | None
        if enough:
            vals = oe.batch.amounts[feas_mask, j]
            sorted_vals = np.sort(vals)
            p5, p50, p95 = (float(x) for x in np.percentile(vals, [5, 50, 95]))
            wshare = max(0.0, (p95 - p5) / central_total)
            lvl = _plan_level(wshare, plan_thresholds)
            lo_b = ev.lower_bounds[feas_mask, j]
            hi_b = ev.upper_bounds[feas_mask, j]
            tol_b = 1e-9 * np.maximum(hi_b - lo_b, 1.0)
            at_lo = float((vals <= lo_b + tol_b).mean())
            at_hi = float((vals >= hi_b - tol_b).mean())
            se = max(_endpoint_se(sorted_vals, 0.05), _endpoint_se(sorted_vals, 0.95))
            if widest_cat is None or wshare > widest_share:
                widest_cat, widest_share = cat.id, wshare
            if _RANK[lvl] > worst_rank:
                worst_rank = _RANK[lvl]
        else:
            p5 = p50 = p95 = wshare = at_lo = at_hi = se = None
            lvl = None

        cat_plans.append(
            CategoryPlan(
                category=cat.id,
                central=central_amt,
                p5=p5,
                p50=p50,
                p95=p95,
                width_share=wshare,
                level=lvl,
                at_lower_share=at_lo,
                at_upper_share=at_hi,
                endpoint_se=se,
                position=pos,
                relative_marginal=rel_m,
            )
        )

    sp5: float | None
    sp50: float | None
    sp95: float | None
    if enough:
        surplus_vals = oe.batch.surplus[feas_mask]
        surplus_mask = surplus_vals > 1e-12
        surplus_share = float(surplus_mask.mean())
        sp5, sp50, sp95 = (
            (float(x) for x in np.percentile(surplus_vals[surplus_mask], [5, 50, 95]))
            if surplus_mask.any()
            else (0.0, 0.0, 0.0)
        )
    else:
        surplus_share = 0.0
        sp5 = sp50 = sp95 = None

    single_infeasible = model.choice is None and (1.0 - feas_share) > 0.5
    if not enough or single_infeasible:
        overall_level: PlanLevel = "infeasible"
    else:
        overall_level = ("firm", "rough", "wide")[worst_rank]

    return OptionPlan(
        option=oe.option,
        feasible_share=feas_share,
        feasible_count=feas_count,
        enough_samples=enough,
        central_feasible=central_eval.feasible,
        central_allocatable=central_eval.allocatable,
        central_shortfall=central_eval.shortfall,
        central_surplus=central_eval.surplus,
        central_utility=central_eval.utility,
        central_contributions=central_eval.contributions,
        categories=cat_plans,
        surplus_share=surplus_share,
        surplus_p5=sp5,
        surplus_p50=sp50,
        surplus_p95=sp95,
        plan_level=overall_level,
        widest_category=widest_cat,
        widest_share=widest_share,
    )


def _central_winner(model: AllocationModel, centrals: list[CentralOptionEvaluation]) -> str | None:
    if model.choice is None:
        return None
    feas = [
        (c.option, c.utility)
        for c in centrals
        if c.feasible and c.utility is not None and c.option is not None
    ]
    if not feas:
        return None
    best_u = max(u for _, u in feas)
    top = [oid for oid, u in feas if u >= best_u - TIE_TOL]
    return top[0] if len(top) == 1 else None


def _warnings(
    model: AllocationModel,
    *,
    verdict: AllocationVerdict,
    plans: list[OptionPlan],
    centrals: list[CentralOptionEvaluation],
    extrapolated: list[str] | None,
) -> list[AllocationWarning]:
    found: list[AllocationWarning] = []
    no_unc = (
        all(not q.is_uncertain for _, q in model.numbers()) and model.weights.certainty == "fixed"
    )
    if no_unc:
        found.append(AllocationWarning(code="no_uncertainty"))

    if verdict.choice is not None and verdict.choice.winner is not None:
        cw = _central_winner(model, centrals)
        if cw is not None and cw != verdict.choice.winner:
            found.append(AllocationWarning(code="central_disagrees", target=cw))

    no_headline = verdict.choice is not None and verdict.choice.level == "none_feasible"
    headline = None if no_headline else next((p for p in plans if p.option == verdict.option), None)
    if headline is not None and headline.enough_samples and headline.central_feasible:
        for cp in headline.categories:
            assert cp.central is not None and cp.p5 is not None and cp.p95 is not None
            lo_tol = 1e-9 * max(1.0, abs(cp.p5))
            hi_tol = 1e-9 * max(1.0, abs(cp.p95))
            if cp.central < cp.p5 - lo_tol or cp.central > cp.p95 + hi_tol:
                found.append(AllocationWarning(code="central_outside", target=cp.category))

    if (
        model.weights.consistency_ratio is not None
        and model.weights.consistency_ratio > POOR_CONSISTENCY
    ):
        found.append(AllocationWarning(code="poor_consistency"))

    for plan in plans:
        if not plan.enough_samples:
            found.append(AllocationWarning(code="few_samples", target=plan.option))

    for cid in extrapolated or ():
        found.append(AllocationWarning(code="extrapolated", target=cid))
    return found


def solve_with_draws(
    model: AllocationModel,
    draws: DrawnInputs,
    *,
    thresholds: Thresholds | None = None,
    plan_thresholds: AllocationThresholds | None = None,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
    extrapolated: list[str] | None = None,
) -> tuple[AllocationResult, Evaluation]:
    """Core solve given pre-drawn inputs (reused by `whatif` to inspect evaluation)."""
    th = thresholds or Thresholds()
    pth = plan_thresholds or AllocationThresholds()
    ev = evaluate_draws(model, draws, bounds_override=bounds_override)
    centrals = evaluate_central(model, bounds_override=bounds_override)
    central_total = float(model.total.central)

    plans = [
        _option_plan(
            model,
            oe_index=i,
            ev=ev,
            central_eval=centrals[i],
            central_total=central_total,
            plan_thresholds=pth,
            total_samples=draws.samples,
        )
        for i in range(len(ev.options))
    ]

    cv = _choice_verdict(ev, th, draws.samples)
    if cv is not None and cv.winner is not None:
        head_opt: str | None = cv.winner
        head_plan = next(p for p in plans if p.option == head_opt)
        verdict = AllocationVerdict(
            choice=cv,
            plan_level=head_plan.plan_level,
            option=head_opt,
            widest_category=head_plan.widest_category,
            widest_share=head_plan.widest_share,
        )
    elif cv is not None:
        # none_feasible: no plan verdict applies; pick the highest feasible-share option or None
        verdict = AllocationVerdict(
            choice=cv,
            plan_level="infeasible",
            option=None,
            widest_category=None,
            widest_share=0.0,
        )
    else:
        sole = plans[0]
        verdict = AllocationVerdict(
            choice=None,
            plan_level=sole.plan_level,
            option=None,
            widest_category=sole.widest_category,
            widest_share=sole.widest_share,
        )

    base_meta = make_meta(draws.seed, draws.samples, th)
    meta = AllocationMeta(
        seed=base_meta.seed,
        samples=base_meta.samples,
        engine_version=base_meta.engine_version,
        numpy_version=base_meta.numpy_version,
        scipy_version=base_meta.scipy_version,
        thresholds=base_meta.thresholds,
        plan_thresholds=pth,
    )
    warnings = _warnings(
        model, verdict=verdict, plans=plans, centrals=centrals, extrapolated=extrapolated
    )

    result = AllocationResult(
        meta=meta,
        verdict=verdict,
        win_rates=ev.win_shares,
        none_feasible_share=ev.none_feasible_share,
        plans=plans,
        warnings=warnings,
        assumptions=_assumptions(model),
    )
    return result, ev


def solve_allocation(
    model: AllocationModel,
    *,
    samples: int = 10_000,
    seed: int = 0,
    thresholds: Thresholds | None = None,
    plan_thresholds: AllocationThresholds | None = None,
    analyses: bool = True,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
    extrapolated: list[str] | None = None,
) -> AllocationResult:
    """Solve an allocation decision by sampling (design 6).

    When ``analyses`` is False, tipping points, info values, and sensitivities are skipped.
    """
    draws = draw_inputs(model, samples=samples, seed=seed)
    result, ev = solve_with_draws(
        model,
        draws,
        thresholds=thresholds,
        plan_thresholds=plan_thresholds,
        bounds_override=bounds_override,
        extrapolated=extrapolated,
    )
    if not analyses:
        return result

    from quanheng.allocation.info_value import choice_info_values, plan_sensitivities
    from quanheng.allocation.tipping import tipping_points

    tips = []
    infos = []
    if result.verdict.choice is not None and result.verdict.choice.winner is not None:
        winner = result.verdict.choice.winner
        tips = tipping_points(
            model, draws, winner, base_ev=ev, bounds_override=bounds_override
        )
        infos = choice_info_values(model, draws, ev, winner)
    no_headline = (
        result.verdict.choice is not None and result.verdict.choice.level == "none_feasible"
    )
    sens = [] if no_headline else plan_sensitivities(model, draws, ev, result.verdict.option)
    return result.model_copy(
        update={
            "tipping_points": tips,
            "info_values": infos,
            "plan_sensitivities": sens,
        }
    )
