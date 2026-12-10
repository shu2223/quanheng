"""Tipping points of the timing model, found exactly (design 7.4).

For one input, with all others as drawn, what waiting saves in each draw is a straight line of
that input: `a + b x`. So where every draw changes sign is known without searching, and the
number of draws that favour each way, for any value of the input, follows from sorting those
places. A search over a grid could stop at a value that is not the nearest one when the lines
slope both ways; this cannot.
"""

from typing import Any

import numpy as np
from numpy.typing import NDArray

from quanheng.timing.evaluate import Eff, TimingDraws, TimingEvaluation
from quanheng.timing.model import TimingModel
from quanheng.timing.result import TimingTippingPoint, Way

MAX_NUMBER = 1e15
# A range narrower than this share of its upper end (taken as 1 when that is smaller) leaves
# nothing to search.
NARROW = 1e-9


def _upper(model: TimingModel, target: str) -> float:
    return model.quantity(target).bounds[1]  # type: ignore[union-attr]


def _largest_amount(model: TimingModel) -> float:
    """The largest amount in the model: ratios counted as that share of the highest price."""
    price_high = model.now.price.bounds[1]
    largest = max(price_high, model.wait_cost.bounds[1])
    for target in ("drop.size", "rise.size", "plan_change.loss", "unavailable.cost"):
        q = model.quantity(target)
        if q is None:
            continue
        high = q.bounds[1]
        largest = max(largest, high * price_high if model.is_relative(target) else high)
    return largest


def search_range(model: TimingModel, target: str) -> tuple[float, float]:
    """Where a tipping point is looked for: every value in it makes the formulas mean something
    (probabilities add to at most 1, a price that drops stays above 0)."""
    two_m = min(2 * _largest_amount(model), MAX_NUMBER)
    price_low = model.now.price.bounds[0]
    if target.endswith("plan_change.probability"):
        return 0.0, 1.0
    if target in ("drop.probability", "rise.probability", "unavailable.probability"):
        others = 0.0
        for other in ("drop.probability", "rise.probability", "unavailable.probability"):
            if other != target and model.quantity(other) is not None:
                others = others + _upper(model, other)
        return 0.0, max(1 - others, _upper(model, target))
    if target == "drop.size":
        return (0.0, 1.0) if model.is_relative(target) else (0.0, price_low)
    if target == "now.price":
        floor = 0.0
        if model.drop is not None and not model.is_relative("drop.size"):
            floor = _upper(model, "drop.size")
        return floor, two_m
    if target in ("rise.size", "plan_change.loss") and model.is_relative(target):
        ratio = two_m / price_low if price_low > 0 else MAX_NUMBER
        return 0.0, min(MAX_NUMBER, max(1.0, ratio))
    return 0.0, two_m


def _slope(
    model: TimingModel, target: str, raw: dict[str, NDArray[np.float64]], e: Eff
) -> NDArray[np.float64]:
    """How much what waiting saves changes for one more unit of the input, in each draw."""
    q = e.p_plan
    keep = 1 - q
    price = e.price

    def share(name: str) -> Any:
        """The ratio, when the amount is a share of the price; else zero."""
        group = name.split(".")[0]
        return raw[name] if getattr(model, group) is not None and model.is_relative(name) else 0.0

    def factor(name: str) -> Any:
        return price if model.is_relative(name) else 1.0

    if target == "now.price":
        part = (e.p_drop * share("drop.size") - e.p_rise * share("rise.size")) + e.p_unavailable
        out = keep * part + q * share("plan_change.loss")
    elif target == "wait.cost":
        out = -1.0 + 0.0 * price
    elif target == "drop.probability":
        out = keep * e.d_drop
    elif target == "drop.size":
        out = keep * e.p_drop * factor(target)
    elif target == "rise.probability":
        out = -(keep * e.d_rise)
    elif target == "rise.size":
        out = -(keep * e.p_rise * factor(target))
    elif target == "unavailable.probability":
        out = -(keep * (e.f_unavailable - price))
    elif target == "unavailable.cost":
        out = -(keep * e.p_unavailable)
    elif target == "plan_change.probability":
        gain = (e.p_drop * e.d_drop - e.p_rise * e.d_rise) - e.p_unavailable * (
            e.f_unavailable - price
        )
        out = e.loss - gain
    else:  # plan_change.loss
        out = q * factor(target)
    n = raw["now.price"].shape[0]
    return np.broadcast_to(np.asarray(out, dtype=np.float64), (n,)).copy()


def _other(way: Way) -> Way:
    return "now" if way == "wait" else "wait"


def _find(
    crossings_up: NDArray[np.float64],
    crossings_down: NDArray[np.float64],
    fixed_points: int,
    n: int,
    winner: Way,
    low: float,
    high: float,
    current: float,
) -> tuple[float, float | None] | None:
    """Where the leader changes, nearest the average of the input: where it begins, and where
    it ends (none when it lasts to the end of the range). None when it never changes.

    `crossings_up` are the values at which a draw turns to favour waiting as the input grows,
    `crossings_down` the values at which it turns to favour buying now; `fixed_points` is what
    the draws that do not depend on the input give to waiting, of the 2n points in all.
    """
    up = np.sort(crossings_up)
    down = np.sort(crossings_down)

    def wait_points(v: NDArray[np.float64]) -> NDArray[np.int64]:
        up_before = np.searchsorted(up, v, side="left")
        up_upto = np.searchsorted(up, v, side="right")
        down_upto = np.searchsorted(down, v, side="right")
        down_before = np.searchsorted(down, v, side="left")
        # Past its crossing a rising draw is 2 for waiting, on it 1; before a falling
        # draw's crossing it is 2, on it 1.
        total = (
            fixed_points
            + 2 * up_before
            + (up_upto - up_before)
            + 2 * (len(down) - down_upto)
            + (down_upto - down_before)
        )
        return total.astype(np.int64)

    def flips(v: NDArray[np.float64]) -> NDArray[np.bool_]:
        points = wait_points(v)
        # Waiting has fewer points than buying now when it has fewer than n of the 2n.
        return points < n if winner == "wait" else points > n

    edges = np.unique(np.concatenate([up, down]))
    edges = edges[(edges > low) & (edges < high)]
    ends = np.concatenate([[low], edges, [high]])
    middles = (ends[:-1] + ends[1:]) / 2
    usable = (middles > ends[:-1]) & (middles < ends[1:])

    # The cells, in order: a point, the stretch after it, the next point, ...
    rep: list[float] = []
    left: list[float] = []
    right: list[float] = []
    for i, point in enumerate(ends):
        rep.append(float(point))
        left.append(float(point))
        right.append(float(point))
        if i < len(middles) and usable[i]:
            rep.append(float(middles[i]))
            left.append(float(ends[i]))
            right.append(float(ends[i + 1]))
    rep_a = np.array(rep)
    state = flips(rep_a)

    here = float(flips(np.array([current]))[0])
    if here:
        return current, None

    candidates: list[tuple[float, float, float | None]] = []  # (distance, begins, ends)
    above = np.nonzero((rep_a > current) & state)[0]
    if above.size:
        i = int(above[0])
        begins = max(left[i], current)
        j = i
        while j < len(rep) and state[j]:
            j += 1
        candidates.append((begins - current, begins, None if j == len(rep) else left[j]))
    below = np.nonzero((rep_a < current) & state)[0]
    if below.size:
        i = int(below[-1])
        begins = min(right[i], current)
        j = i
        while j >= 0 and state[j]:
            j -= 1
        candidates.append((current - begins, begins, None if j < 0 else right[j]))
    if not candidates:
        return None
    candidates.sort(key=lambda c: (c[0], c[1]))  # the nearer; equally near, the smaller value
    _, begins, ends_at = candidates[0]
    return begins, ends_at


def tipping_points(
    model: TimingModel, draws: TimingDraws, evaluation: TimingEvaluation, winner: Way
) -> list[TimingTippingPoint]:
    """Every input's tipping point: the most telling first (7.4)."""
    n = int(evaluation.savings.shape[0])
    found: list[tuple[tuple[int, float, int], TimingTippingPoint]] = []
    for order, target in enumerate(model.inputs()):
        quantity = model.quantity(target)
        assert quantity is not None
        low, high = search_range(model, target)
        current = quantity.mean
        stated_low, stated_high = quantity.bounds
        point = TimingTippingPoint(
            target=target,
            current=current,
            flips_at=None,
            until=None,
            new_leader=None,
            within_stated_range=False,
            search_low=low,
            search_high=high,
        )
        spot = None
        if high - low > NARROW * max(high, 1.0):
            slope = _slope(model, target, draws.value, evaluation.eff)
            x = draws.value[target]
            line = evaluation.savings - slope * x
            moving = slope != 0
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                crossing = np.where(moving, -line / np.where(moving, slope, 1.0), 0.0)
            spot = _find(
                crossing[moving & (slope > 0)],
                crossing[moving & (slope < 0)],
                int(evaluation.wait_points[~moving].sum()),
                n,
                winner,
                low,
                high,
                min(max(current, low), high),
            )
        if spot is None:
            found.append(((2, 0.0, order), point))
            continue
        flips_at, until = spot
        point = point.model_copy(
            update={
                "flips_at": flips_at,
                "until": until,
                "new_leader": _other(winner),
                "within_stated_range": stated_low <= flips_at <= stated_high,
            }
        )
        distance = abs(flips_at - current) / (high - low)
        found.append(((0 if point.within_stated_range else 1, distance, order), point))
    found.sort(key=lambda item: item[0])
    return [p for _, p in found]
