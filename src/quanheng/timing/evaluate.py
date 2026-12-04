"""Drawing the inputs, and working out what each way costs for each draw (design 6.1, 6.3, 6.4).

Every sum of a few floats here is written out term by term, in a fixed order, and never with the
built-in `sum`: since Python 3.12 that adds floats with compensation, and the results of 3.11
and 3.13 would differ in the last digit while both are run.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from quanheng.errors import UnconfirmedInputError
from quanheng.robustness import MAX_SAMPLES, MIN_SAMPLES
from quanheng.sampling import from_quantiles, quantiles
from quanheng.timing.model import TimingModel

# Two costs are one when they differ by less than this share of the larger. Amounts vary in
# size from one problem to the next, so the tolerance is relative (6.4).
TIE_REL_TOL = 1e-12

Num = Any  # a float, or an array of them: the formulas are the same for both


@dataclass(frozen=True)
class Eff:
    """The inputs of one draw (or of the averages) as the formulas use them: amounts in money,
    what is not written as zero, the price standing in for the cost of what cannot be bought."""

    price: Num
    wait_cost: Num
    p_drop: Num
    d_drop: Num
    p_rise: Num
    d_rise: Num
    p_unavailable: Num
    f_unavailable: Num
    p_plan: Num
    loss: Num


@dataclass(frozen=True)
class TimingDraws:
    quantile: dict[str, NDArray[np.float64]]  # input -> the quantiles behind the values
    value: dict[str, NDArray[np.float64]]  # input -> the values drawn


@dataclass(frozen=True)
class TimingEvaluation:
    eff: Eff
    now: NDArray[np.float64]  # the expected cost of buying now, for each draw
    wait: NDArray[np.float64]
    savings: NDArray[np.float64]  # now minus wait: positive when waiting is cheaper
    wait_points: NDArray[np.int64]  # 2 where waiting is cheaper, 1 on a tie, 0 where it is not


def effective(model: TimingModel, raw: Mapping[str, Num]) -> Eff:
    """The formulas' inputs from the numbers of the file (raw, by input name)."""
    price = raw["now.price"]
    zero = 0.0

    def amount(target: str, group_present: bool) -> Num:
        if not group_present:
            return zero
        size = raw[target]
        return size * price if model.is_relative(target) else size

    return Eff(
        price=price,
        wait_cost=raw["wait.cost"],
        p_drop=raw["drop.probability"] if model.drop is not None else zero,
        d_drop=amount("drop.size", model.drop is not None),
        p_rise=raw["rise.probability"] if model.rise is not None else zero,
        d_rise=amount("rise.size", model.rise is not None),
        p_unavailable=raw["unavailable.probability"] if model.unavailable is not None else zero,
        f_unavailable=raw["unavailable.cost"] if model.unavailable is not None else price,
        p_plan=raw["plan_change.probability"] if model.plan_change is not None else zero,
        loss=amount("plan_change.loss", model.plan_change is not None),
    )


def costs_of(e: Eff) -> tuple[Num, Num]:
    """What buying now and waiting each cost, on average over what may happen (6.1)."""
    q = e.p_plan
    now = (1 - q) * e.price + q * e.loss
    plan_holds = (
        e.price + e.p_unavailable * (e.f_unavailable - e.price) - e.p_drop * e.d_drop
    ) + e.p_rise * e.d_rise
    wait = e.wait_cost + (1 - q) * plan_holds
    return now, wait


def terms_of(e: Eff) -> dict[str, Num]:
    """What each thing that may happen adds to what waiting saves; positive speaks for waiting."""
    q = e.p_plan
    return {
        "drop": (1 - q) * e.p_drop * e.d_drop,
        "rise": -((1 - q) * e.p_rise * e.d_rise),
        "unavailable": -((1 - q) * e.p_unavailable * (e.f_unavailable - e.price)),
        "plan_change": q * e.loss,
        "wait_cost": -e.wait_cost,
    }


def outcomes_of(model: TimingModel, e: Eff) -> list[tuple[str, Num, Num, Num]]:
    """The table of what may happen (7.2): which, how likely, what each way then pays."""
    q = e.p_plan
    keep = 1 - q
    rows: list[tuple[str, Num, Num, Num]] = []
    if model.drop is not None:
        rows.append(("drop", keep * e.p_drop, e.price, e.wait_cost + (e.price - e.d_drop)))
    if model.rise is not None:
        rows.append(("rise", keep * e.p_rise, e.price, e.wait_cost + (e.price + e.d_rise)))
    if model.unavailable is not None:
        rows.append(("unavailable", keep * e.p_unavailable, e.price, e.wait_cost + e.f_unavailable))
    others = (e.p_drop + e.p_rise) + e.p_unavailable  # first the sum, then the difference
    rows.append(("unchanged", keep * np.maximum(0.0, 1 - others), e.price, e.wait_cost + e.price))
    if model.plan_change is not None:
        rows.append(("plan_change", q, e.loss, e.wait_cost))
    return rows


def mean_values(model: TimingModel) -> dict[str, float]:
    """The average of every input: what the table, the breakdown and the costs are worked at."""
    return {t: q.mean for t, q in model.numbers()}


def corners(model: TimingModel) -> dict[str, NDArray[np.float64]]:
    """Every way of putting each input that is a range at one of its two ends.

    All the results of 7.2 are products of different inputs and sums of them, so the largest
    and the smallest of each is at one of these corners.
    """
    uncertain = [t for t, q in model.numbers() if q.is_uncertain]
    size = 2 ** len(uncertain)
    index = np.arange(size)
    out: dict[str, NDArray[np.float64]] = {}
    for t, q in model.numbers():
        if q.is_uncertain:
            bit = (index >> uncertain.index(t)) & 1
            low, high = q.bounds
            out[t] = np.where(bit == 1, high, low).astype(np.float64)
        else:
            out[t] = np.full(size, q.bounds[0], dtype=np.float64)
    return out


def draw(model: TimingModel, samples: int, seed: int) -> TimingDraws:
    unconfirmed = model.unconfirmed_inputs()
    if unconfirmed:
        raise UnconfirmedInputError(unconfirmed)
    if not MIN_SAMPLES <= samples <= MAX_SAMPLES:
        raise ValueError(f"samples must be between {MIN_SAMPLES} and {MAX_SAMPLES}")
    quantile: dict[str, NDArray[np.float64]] = {}
    value: dict[str, NDArray[np.float64]] = {}
    for target, q in model.numbers():
        u = quantiles(seed, f"timing:{target}", samples)  # the key is part of the format
        quantile[target] = u
        value[target] = from_quantiles(q, u)
    return TimingDraws(quantile=quantile, value=value)


def evaluate(
    model: TimingModel, draws: TimingDraws, pin: Mapping[str, float] | None = None
) -> TimingEvaluation:
    """What each draw makes of the two ways. With `pin`, those inputs are held at one value in
    every draw and all the others stay as they were drawn (what a tipping point is about)."""
    raw: dict[str, NDArray[np.float64]] = dict(draws.value)
    for target, value in (pin or {}).items():
        raw[target] = np.full_like(raw[target], value)
    eff = effective(model, raw)
    now, wait = costs_of(eff)
    savings = now - wait
    tolerance = TIE_REL_TOL * np.maximum(np.abs(now), np.abs(wait))
    points = np.where(savings > tolerance, 2, np.where(savings < -tolerance, 0, 1))
    return TimingEvaluation(
        eff=eff, now=now, wait=wait, savings=savings, wait_points=points.astype(np.int64)
    )
