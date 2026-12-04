"""Helpers shared by the timing model's tests: the model of the design's worked example (6.2),
random valid models, and an independent way of working out what the two ways cost."""

import copy
import math
import random
from typing import Any

from quanheng.timing.model import TimingModel

# The worked example of design 6.2, all of it certain.
EXAMPLE: dict[str, Any] = {
    "kind": "timing",
    "schema_version": 1,
    "title": "机票，现在买还是等",
    "unit": "日元",
    "now": {"name": "现在买", "price": 40000},
    "wait": {"name": "等一等", "cost": 0},
    "drop": {"probability": 0.3, "size": 5000},
    "rise": {"probability": 0.4, "size": 6000},
    "unavailable": {"probability": 0.05, "cost": 60000},
    "plan_change": {"probability": 0.1, "loss": 8000},
}


def raw(**changes: Any) -> dict[str, Any]:
    """The example with parts replaced; a part set to None is left out."""
    data = copy.deepcopy(EXAMPLE)
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return data


def make(**changes: Any) -> TimingModel:
    return TimingModel.model_validate(raw(**changes))


def number(rng: random.Random, low: float, high: float, shape: str) -> Any:
    """A number as a hand-written file gives it: a value, a range or a three-point estimate."""
    if shape == "exact" or high <= low:
        return rng.uniform(low, high)
    a, b = sorted((rng.uniform(low, high), rng.uniform(low, high)))
    if b <= a:
        b = a + (high - low) * 1e-3 + 1e-9
    if shape == "range":
        return [a, b]
    return [a, rng.uniform(a, b), b]


def random_model(rng: random.Random, *, ranges: bool = True) -> dict[str, Any]:
    """A valid timing model, with every part chosen at random."""

    def shape() -> str:
        return rng.choice(["exact", "range", "three"]) if ranges else "exact"

    price_low = rng.uniform(100.0, 100_000.0)
    price_high = price_low * rng.choice([1.0, 1.0, 1.2, 2.0])
    data: dict[str, Any] = {
        "schema_version": 1,
        "title": "random",
        "now": {
            "price": [price_low, price_high] if ranges and price_high > price_low else price_low
        },
    }
    if rng.random() < 0.7:
        data["wait"] = {}
        if rng.random() < 0.7:
            data["wait"]["cost"] = number(rng, 0.0, price_low * 0.1, shape())
    present = [e for e in ("drop", "rise", "unavailable") if rng.random() < 0.7]
    if rng.random() < 0.6 or not present:
        present.append("plan_change")
    total = rng.uniform(0.2, 1.0)
    events = [e for e in present if e != "plan_change"]
    weights = [rng.random() + 0.1 for _ in events]
    for event, weight in zip(events, weights, strict=True):
        high = total * weight / sum(weights)
        chance = number(rng, high * 0.3, high, shape())
        if event == "drop":
            relative = rng.random() < 0.4
            top = 1.0 if relative else price_low
            data["drop"] = {
                "probability": chance,
                "size": number(rng, 0.0, top * rng.uniform(0.1, 1.0), shape()),
                "relative": relative,
            }
            if not relative:
                data["drop"].pop("relative")
        elif event == "rise":
            relative = rng.random() < 0.4
            top = 0.8 if relative else price_low
            data["rise"] = {
                "probability": chance,
                "size": number(rng, 0.0, top, shape()),
                "relative": relative,
            }
            if not relative:
                data["rise"].pop("relative")
        else:
            data["unavailable"] = {
                "probability": chance,
                "cost": number(rng, price_low * 0.5, price_high * 2.5, shape()),
            }
    if "plan_change" in present:
        relative = rng.random() < 0.4
        top = 1.5 if relative else price_low * 1.5
        data["plan_change"] = {
            "probability": number(rng, 0.0, 0.6, shape()),
            "loss": number(rng, 0.0, top, shape()),
            "relative": relative,
        }
        if not relative:
            data["plan_change"].pop("relative")
    return data


def tree_costs(
    *,
    price: float,
    wait_cost: float,
    p_drop: float,
    d_drop: float,
    p_rise: float,
    d_rise: float,
    p_unavailable: float,
    f_unavailable: float,
    p_plan: float,
    loss: float,
) -> tuple[float, float]:
    """What each way costs on average, summed over the leaves of the tree of what may happen.

    Written apart from the engine's formula, on purpose: it goes through every possible
    outcome and pays each of them, and adds the payments up exactly.
    """
    keep = 1 - p_plan
    rest = max(0.0, 1 - (p_drop + p_rise + p_unavailable))
    leaves = [
        (p_plan, loss, wait_cost),
        (keep * p_drop, price, wait_cost + price - d_drop),
        (keep * p_rise, price, wait_cost + price + d_rise),
        (keep * p_unavailable, price, wait_cost + f_unavailable),
        (keep * rest, price, wait_cost + price),
    ]
    now = math.fsum(p * pay_now for p, pay_now, _ in leaves)
    wait = math.fsum(p * pay_wait for p, _, pay_wait in leaves)
    return now, wait


# The model of design 5.5, with the numbers the design's text works out from it.
FLIGHT: dict[str, Any] = {
    "kind": "timing",
    "schema_version": 1,
    "title": "去大阪的机票，现在买还是等到 12 月 20 日？",
    "unit": "日元",
    "now": {"name": "现在买", "price": 42000},
    "wait": {"name": "等到 12 月 20 日", "cost": 0},
    "drop": {"probability": [0.15, 0.35], "size": [3000, 8000]},
    "rise": {"probability": [0.3, 0.5], "size": [0.05, 0.2], "relative": True},
    "unavailable": {"probability": [0.02, 0.08], "cost": [55000, 70000]},
    "plan_change": {"probability": [0.05, 0.15], "loss": 8000},
}


RANGED = {
    "schema_version": 1,
    "title": "ranges",
    "now": {"price": [40_000, 44_000]},
    "wait": {"cost": [0, 800]},
    "drop": {"probability": [0.1, 0.25], "size": [3_000, 9_000]},
    "rise": {"probability": [0.2, 0.3], "size": [1_000, 6_000]},
    "unavailable": {"probability": [0.02, 0.06], "cost": [55_000, 70_000]},
    "plan_change": {"probability": [0.05, 0.15], "loss": [5_000, 12_000]},
}
