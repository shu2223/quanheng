"""Shared helpers for allocation model tests (design 6.3, 13)."""

import copy
import math
import random
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize

from quanheng.allocation.model import AllocationModel

# Worked example 1 (design 6.3, no choice, no fixed categories, exact inputs).
MONTHLY_NO_CHOICE: dict[str, Any] = {
    "kind": "allocation",
    "schema_version": 1,
    "title": "伙食和娱乐怎么分",
    "unit": "日元/月",
    "total": 100000,
    "categories": [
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
    ],
    "weights": {"values": {"food": 60, "fun": 40}},
}

# Worked example 2 (design 6.3, with choice A vs B, rent by_option).
TWO_HOMES_CHOICE: dict[str, Any] = {
    "kind": "allocation",
    "schema_version": 1,
    "title": "住哪套房、剩下的钱怎么分",
    "unit": "日元/月",
    "total": 200000,
    "categories": [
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
        {"id": "rent", "name": "房租", "kind": "by_option"},
    ],
    "choice": {
        "id": "home",
        "name": "住哪套房",
        "options": [
            {"id": "A", "name": "候选 A", "amounts": {"rent": 100000}, "value": 8},
            {"id": "B", "name": "候选 B", "amounts": {"rent": 80000}, "value": 5},
        ],
    },
    "weights": {"values": {"food": 45, "fun": 30, "home": 25}},
}


def raw(base: dict[str, Any] | None = None, **changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(TWO_HOMES_CHOICE if base is None else base)
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return data


def make(base: dict[str, Any] | None = None, **changes: Any) -> AllocationModel:
    return AllocationModel.model_validate(raw(base, **changes))


def _number(rng: random.Random, low: float, high: float, shape: str) -> Any:
    if shape == "exact" or high <= low * (1.0 + 1e-9):
        return float(low if high <= low else rng.uniform(low, high))
    a, b = sorted((rng.uniform(low, high), rng.uniform(low, high)))
    if b <= a * (1.0 + 1e-9):
        b = a + max(1.0, abs(a)) * 1e-4
    if shape == "range":
        return [a, b]
    mid = rng.uniform(a, b)
    return [a, mid, b]


def random_allocation(
    rng: random.Random,
    *,
    ranges: bool = True,
    with_choice: bool | None = None,
    with_fixed: bool | None = None,
) -> dict[str, Any]:
    """Generate a valid AllocationModel dict with randomly sampled dimensions."""

    def shape() -> str:
        return rng.choice(["exact", "range", "three"]) if ranges else "exact"

    n_flex = rng.randint(2, 5)
    has_choice = rng.random() < 0.55 if with_choice is None else with_choice
    has_fixed = rng.random() < 0.5 if with_fixed is None else with_fixed
    n_fixed = rng.randint(1, 2) if has_fixed else 0
    n_byopt = rng.randint(1, 2) if has_choice else 0

    categories: list[dict[str, Any]] = []
    flex_low_sum = 0.0
    flex_hi_sum = 0.0
    w_values: dict[str, float] = {}

    for i in range(n_flex):
        cid = f"flex_{i}"
        lo = round(rng.uniform(0.0, 300.0), 3)
        span = round(rng.uniform(20.0, 500.0), 3)
        hi = lo + span
        s_lo = max(0.02, rng.uniform(0.05, 0.30))
        s_hi = min(0.48, max(s_lo + 0.02, rng.uniform(s_lo, 0.45)))
        if shape() == "exact" or not ranges:
            half_val: Any = lo + span * rng.uniform(0.05, 0.45)
        else:
            half_val = _number(rng, lo + span * s_lo, lo + span * s_hi, shape())
        categories.append(
            {
                "id": cid,
                "name": f"可调{i}",
                "kind": "flexible",
                "lower": lo,
                "upper": hi,
                "half": half_val,
            }
        )
        flex_low_sum += lo
        flex_hi_sum += hi
        w_values[cid] = rng.uniform(5.0, 50.0)

    fixed_hi_sum = 0.0
    for i in range(n_fixed):
        cid = f"fix_{i}"
        amt = _number(rng, 0.0, 100.0, shape())
        amt_hi = amt[-1] if isinstance(amt, list) else float(amt)
        fixed_hi_sum += amt_hi
        categories.append({"id": cid, "name": f"固定{i}", "kind": "fixed", "amount": amt})

    byopt_ids: list[str] = []
    for i in range(n_byopt):
        cid = f"optcat_{i}"
        byopt_ids.append(cid)
        categories.append({"id": cid, "name": f"随候选{i}", "kind": "by_option"})

    opt_hi_sum = 0.0
    choice_obj: dict[str, Any] | None = None
    if has_choice:
        n_opts = rng.randint(2, 4)
        opts = []
        for k in range(n_opts):
            amts = {}
            opt_sum = 0.0
            for cid in byopt_ids:
                v = _number(rng, 10.0, 150.0, shape())
                amts[cid] = v
                opt_sum += v[-1] if isinstance(v, list) else float(v)
            opt_hi_sum = max(opt_hi_sum, opt_sum)
            opts.append(
                {
                    "id": f"opt_{k}",
                    "name": f"候选{k}",
                    "amounts": amts,
                    "value": _number(rng, 1.0, 9.0, shape()),
                }
            )
        choice_obj = {"id": "choice_grp", "name": "选哪家", "options": opts}
        w_values["choice_grp"] = rng.uniform(5.0, 40.0)

    min_needed = flex_low_sum + fixed_hi_sum + opt_hi_sum
    total_low = min_needed + rng.uniform(20.0, max(50.0, flex_hi_sum - flex_low_sum))
    total_val = _number(rng, total_low, total_low + rng.uniform(10.0, 200.0), shape())

    data: dict[str, Any] = {
        "kind": "allocation",
        "schema_version": 1,
        "title": "随机分配问题",
        "unit": "元",
        "total": total_val,
        "categories": categories,
        "weights": {"values": w_values},
    }
    if choice_obj is not None:
        data["choice"] = choice_obj
    return data


def slsqp_solve(
    R: float,
    lower: NDArray[np.float64],
    upper: NDArray[np.float64],
    c: NDArray[np.float64],
    d: NDArray[np.float64],
) -> tuple[NDArray[np.float64] | None, float]:
    """Independent convex-optimization solver using SciPy SLSQP for curve tests."""
    k = len(lower)
    eff_upper = np.where(c > 0.0, upper, lower)
    sum_lo = float(lower.sum())
    sum_hi = float(eff_upper.sum())
    if sum_lo - 1e-12 > R:
        return None, 0.0
    if sum_hi - 1e-12 <= R:
        util = float(np.sum(c * np.log1p((eff_upper - lower) / d)))
        return eff_upper.copy(), util

    target_sum = min(R, sum_hi)
    # Initial feasible point scaled linearly between lower and eff_upper.
    span = eff_upper - lower
    tot_span = float(span.sum())
    x0 = lower + span * ((target_sum - sum_lo) / tot_span) if tot_span > 0 else lower.copy()

    scale = max(float(abs(c.max())) if k else 1.0, 1.0)

    def neg_obj(x: NDArray[np.float64]) -> float:
        return -float(np.sum(c * np.log1p(np.maximum(0.0, x - lower) / d))) / scale

    def neg_jac(x: NDArray[np.float64]) -> NDArray[np.float64]:
        grad: NDArray[np.float64] = -(c / (np.maximum(0.0, x - lower) + d)) / scale
        return grad

    # Normalize equality constraint scale so SLSQP tolerance is well-conditioned.
    inv_R = 1.0 / max(target_sum, 1.0)
    res = minimize(
        neg_obj,
        x0,
        jac=neg_jac,
        method="SLSQP",
        bounds=[(float(lo), float(hi)) for lo, hi in zip(lower, eff_upper, strict=True)],
        constraints=[
            {
                "type": "eq",
                "fun": lambda x: (float(x.sum()) - target_sum) * inv_R,
                "jac": lambda _x: np.full(k, inv_R, dtype=np.float64),
            }
        ],
        options={"ftol": 1e-13, "maxiter": 600},
    )
    if not res.success:
        # Fallback retry from midpoint clamped if edge curvature slowed first step
        mid = np.minimum(eff_upper, lower + (target_sum - sum_lo) / k)
        res = minimize(
            neg_obj,
            mid,
            jac=neg_jac,
            method="SLSQP",
            bounds=[(float(lo), float(hi)) for lo, hi in zip(lower, eff_upper, strict=True)],
            constraints=[
                {
                    "type": "eq",
                    "fun": lambda x: (float(x.sum()) - target_sum) * inv_R,
                    "jac": lambda _x: np.full(k, inv_R, dtype=np.float64),
                }
            ],
            options={"ftol": 1e-13, "maxiter": 600},
        )
    sol = np.asarray(res.x, dtype=np.float64)
    util = float(np.sum(c * np.log1p(np.maximum(0.0, sol - lower) / d)))
    return sol, util


def scalar_kkt_holds(
    amounts: NDArray[np.float64],
    R: float,
    lower: NDArray[np.float64],
    upper: NDArray[np.float64],
    c: NDArray[np.float64],
    d: NDArray[np.float64],
) -> bool:
    """Verify exact KKT optimality conditions directly from definition (design 6.2)."""
    eff_upper = np.where(c > 0.0, upper, lower)
    if np.any(amounts < lower - 1e-9) or np.any(amounts > eff_upper + 1e-9):
        return False
    expected_sum = min(R, float(eff_upper.sum()))
    if abs(float(amounts.sum()) - expected_sum) > 1e-7 * max(1.0, abs(expected_sum)):
        return False
    # Only check marginal equality among positive-weight flexible categories.
    pos = c > 0.0
    if not np.any(pos):
        return True
    if float(eff_upper.sum()) - 1e-9 <= R:
        return bool(np.allclose(amounts, eff_upper, atol=1e-7))
    if float(lower.sum()) + 1e-9 >= R:
        return bool(np.allclose(amounts, lower, atol=1e-7))

    marginals = c[pos] / (amounts[pos] - lower[pos] + d[pos])
    pos_lo = lower[pos]
    pos_hi = eff_upper[pos]
    pos_x = amounts[pos]
    tol = 1e-7 * np.maximum(1.0, pos_hi - pos_lo)
    interior = (pos_x > pos_lo + tol) & (pos_x < pos_hi - tol)
    at_lo = pos_x <= pos_lo + tol
    at_hi = pos_x >= pos_hi - tol
    if np.any(interior):
        lam = float(np.mean(marginals[interior]))
        if not np.allclose(marginals[interior], lam, rtol=1e-6, atol=1e-9):
            return False
        if np.any(at_lo) and np.any(marginals[at_lo] > lam * (1.0 + 1e-6) + 1e-9):
            return False
        if np.any(at_hi) and np.any(marginals[at_hi] < lam * (1.0 - 1e-6) - 1e-9):
            return False
    elif (
        np.any(at_lo)
        and np.any(at_hi)
        and float(marginals[at_lo].max()) > float(marginals[at_hi].min()) * (1.0 + 1e-6) + 1e-9
    ):
        return False
    return bool(math.isfinite(float(amounts.sum())))
