"""Solving a timing model by sampling (design 6.4, 7)."""

import numpy as np
from numpy.typing import NDArray

from quanheng.robustness import (
    InfoValue,
    Thresholds,
    make_meta,
    margin_histogram,
    std_error,
    verdict_level,
)
from quanheng.timing.evaluate import (
    TIE_REL_TOL,
    corners,
    costs_of,
    draw,
    effective,
    evaluate,
    mean_values,
    outcomes_of,
    terms_of,
)
from quanheng.timing.info_value import info_values
from quanheng.timing.model import TimingModel
from quanheng.timing.result import (
    Level,
    TimingOutcome,
    TimingResult,
    TimingSavings,
    TimingSpread,
    TimingTerm,
    TimingTippingPoint,
    TimingVerdict,
    TimingWarning,
    Way,
)
from quanheng.timing.tipping import tipping_points

ASSUMPTIONS = [
    "independent_inputs",
    "uniform_range",
    "triangular_three_point",
    "expected_cost",
    "single_time_point",
    "exclusive_outcomes",
    "own_estimates",
]
NO_WAITING_COST = "no_waiting_cost"
WAITING_COST_IS_YOURS = "waiting_cost_is_yours"

# The inputs a person may well know for certain (the price, what a plan change loses) are not
# the ones the reminder about point values is for: those are about what is to come.
FUTURE_EVENTS = ("drop", "rise", "unavailable")


def assumptions(model: TimingModel) -> list[str]:
    """What this computation assumes, as codes; the explanation has the sentences."""
    cost = model.wait_cost
    none = model.wait_cost_omitted or (not cost.is_uncertain and cost.mean == 0.0)
    return [*ASSUMPTIONS, NO_WAITING_COST if none else WAITING_COST_IS_YOURS]


def _money(model: TimingModel, target: str, means: dict[str, float]) -> float | None:
    """What an input stands for in money, at the averages: a share of the price counted so."""
    if model.quantity(target) is None:
        return None
    value = means[target]
    return value * means["now.price"] if model.is_relative(target) else value


def warnings_of(
    model: TimingModel, *, fixed: bool, winner: Way | None, savings_mean: float, tolerance: float
) -> list[TimingWarning]:
    found: list[TimingWarning] = []
    if fixed:
        found.append(TimingWarning(code="no_uncertainty"))
    for target in model.inputs():
        quantity = model.quantity(target)
        group = target.split(".")[0]
        if quantity is None or quantity.is_uncertain:
            continue
        if target.endswith(".probability"):
            if quantity.mean > 0:
                found.append(TimingWarning(code="point_estimate", target=target))
        elif group in FUTURE_EVENTS:
            chance = model.quantity(f"{group}.probability")
            if chance is not None and chance.bounds[1] > 0:
                found.append(TimingWarning(code="point_estimate", target=target))
    mean_disagrees = (winner == "wait" and savings_mean < -tolerance) or (
        winner == "now" and savings_mean > tolerance
    )
    if mean_disagrees:
        found.append(TimingWarning(code="mean_disagrees"))

    means = mean_values(model)
    price = means["now.price"]
    loss = _money(model, "plan_change.loss", means)
    drop = _money(model, "drop.size", means)
    rise = _money(model, "rise.size", means)
    other_way = means.get("unavailable.cost")
    if loss is not None and loss > price:
        found.append(TimingWarning(code="loss_above_price", target="plan_change.loss"))
    if other_way is not None and other_way < price:
        found.append(TimingWarning(code="unavailable_below_price", target="unavailable.cost"))
    if loss is not None and drop is not None and loss < drop:
        found.append(TimingWarning(code="rebook_cheaper", target="plan_change.loss"))
    if rise is not None and other_way is not None and price + rise > other_way:
        found.append(TimingWarning(code="rise_above_alternative", target="rise.size"))
    return found


def solve_timing(
    model: TimingModel,
    *,
    samples: int = 10_000,
    seed: int = 0,
    thresholds: Thresholds | None = None,
    analyses: bool = True,
) -> TimingResult:
    """Solve by sampling.

    ``analyses=False`` skips the tipping points and the value of information, which are most
    of the cost; every other field, the verdict included, is exactly the same.
    """
    thresholds = thresholds if thresholds is not None else Thresholds()
    draws = draw(model, samples, seed)
    evaluation = evaluate(model, draws)

    # What the average of every input makes of the two ways: exact, and the same for any seed.
    means = effective(model, mean_values(model))
    now_mean, wait_mean = (float(x) for x in costs_of(means))
    savings_mean = now_mean - wait_mean
    mean_tolerance = TIE_REL_TOL * max(abs(now_mean), abs(wait_mean))

    spread = float(evaluation.savings.max() - evaluation.savings.min())
    scale = float(max(np.abs(evaluation.now).max(), np.abs(evaluation.wait).max()))
    fixed = spread <= TIE_REL_TOL * scale

    total = 2 * samples
    if fixed:
        # Every draw says the same, up to rounding: so it is said once, from the exact value.
        if abs(savings_mean) <= mean_tolerance:
            wait_points = samples
        else:
            wait_points = total if savings_mean > 0 else 0
    else:
        wait_points = int(evaluation.wait_points.sum())
    now_points = total - wait_points

    winner: Way | None = None
    if wait_points != now_points:
        winner = "wait" if wait_points > now_points else "now"
    top = 0.5 if winner is None else max(wait_points, now_points) / total
    level: Level
    if fixed:
        level = "fixed"
        error = 0.0
    else:
        level = verdict_level(top, thresholds) if winner is not None else "toss_up"
        error = std_error(top, samples)
    verdict = TimingVerdict(
        level=level,
        winner=winner,
        runner_up=None if winner is None else ("now" if winner == "wait" else "wait"),
        win_rate=top,
        std_error=error,
    )

    def spread_of(values: NDArray[np.float64], mean: float) -> TimingSpread:
        p5, p50, p95 = (float(q) for q in np.quantile(values, [0.05, 0.5, 0.95]))
        return TimingSpread(mean=mean, p5=p5, p50=p50, p95=p95)

    counts, edges = margin_histogram(evaluation.savings)
    gain = spread_of(evaluation.savings, savings_mean)
    savings = TimingSavings(
        mean=gain.mean,
        p5=gain.p5,
        p50=gain.p50,
        p95=gain.p95,
        bin_edges=[float(e) for e in edges],
        counts=[int(c) for c in counts],
    )

    at_mean = outcomes_of(model, means)
    at_corners = outcomes_of(model, effective(model, corners(model)))
    outcomes: list[TimingOutcome] = []
    for (code, p, now, wait), (_, p_c, now_c, wait_c) in zip(at_mean, at_corners, strict=True):
        values = [float(x) for x in (p, now, wait)]
        ranges = []
        for value, corner in zip(values, (p_c, now_c, wait_c), strict=True):
            arr = np.asarray(corner, dtype=np.float64)
            ranges.append((min(float(arr.min()), value), max(float(arr.max()), value)))
        outcomes.append(
            TimingOutcome(
                outcome=code,  # type: ignore[arg-type]
                probability=values[0],
                probability_low=ranges[0][0],
                probability_high=ranges[0][1],
                now=values[1],
                now_low=ranges[1][0],
                now_high=ranges[1][1],
                wait=values[2],
                wait_low=ranges[2][0],
                wait_high=ranges[2][1],
            )
        )

    terms: list[TimingTerm] = []
    tipping: list[TimingTippingPoint] = []
    info: list[InfoValue] = []
    if winner is not None:
        terms = [
            TimingTerm(term=name, value=float(value))  # type: ignore[arg-type]
            for name, value in terms_of(means).items()
            if name == "wait_cost" or getattr(model, name) is not None
        ]
        if analyses:
            tipping = tipping_points(model, draws, evaluation, winner)
            info = info_values(model, draws, evaluation, winner)

    return TimingResult(
        meta=make_meta(seed, samples, thresholds),
        verdict=verdict,
        win_rates={
            "now": now_points / total,
            "wait": wait_points / total,
        },
        costs={
            "now": spread_of(evaluation.now, now_mean),
            "wait": spread_of(evaluation.wait, wait_mean),
        },
        savings=savings,
        outcomes=outcomes,
        terms=terms,
        tipping_points=tipping,
        info_values=info,
        warnings=warnings_of(
            model,
            fixed=fixed,
            winner=winner,
            savings_mean=savings_mean,
            tolerance=mean_tolerance,
        ),
        assumptions=assumptions(model),
    )
