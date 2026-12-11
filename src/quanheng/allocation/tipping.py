"""Tipping points for allocation models with a choice group (design 7.4)."""

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from quanheng.allocation.evaluate import (
    TIE_TOL,
    DrawnInputs,
    Evaluation,
    evaluate_draws,
)
from quanheng.allocation.model import MAX_S, MIN_S, AllocationModel
from quanheng.allocation.result import AllocationTippingPoint

Array = NDArray[np.float64]
GRID_POINTS = 17
BISECTION_STEPS = 20


@dataclass(frozen=True)
class _Target:
    name: str
    current: float
    lo: float
    hi: float
    stated: tuple[float, float]


@dataclass(frozen=True)
class _BaseCache:
    opt_ids: list[str]
    base_mat: Array
    base_feas: NDArray[np.bool_]
    w_choice: Array


def _leader_from_mats(mat: Array, feas_mat: NDArray[np.bool_], opt_ids: list[str]) -> str | None:
    any_feas: NDArray[np.bool_] = np.asarray(feas_mat.any(axis=1), dtype=np.bool_)
    safe_mat = np.where(feas_mat, mat, -np.inf)
    row_max = np.where(any_feas, safe_mat.max(axis=1), 0.0)
    winners = feas_mat & (safe_mat >= (row_max[:, None] - TIE_TOL)) & any_feas[:, None]
    counts = winners.sum(axis=1)
    points = np.where(winners, 1.0 / np.maximum(counts[:, None], 1), 0.0)
    win_shares = {oid: float(points[:, i].mean()) for i, oid in enumerate(opt_ids)}
    none_share = float((~any_feas).mean())
    ranked = sorted(win_shares.items(), key=lambda item: (-item[1], item[0]))
    top_id, top_rate = ranked[0]
    return None if none_share > top_rate else top_id


def _leader(ev: Evaluation) -> str | None:
    if not ev.win_shares:
        return None
    ranked = sorted(ev.win_shares.items(), key=lambda item: (-item[1], item[0]))
    top_id, top_rate = ranked[0]
    if ev.none_feasible_share > top_rate:
        return None
    return top_id


def _leader_at(
    model: AllocationModel,
    draws: DrawnInputs,
    target: str,
    value: float,
    cache: _BaseCache | None = None,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
) -> str | None:
    if target.startswith("weights."):
        wid = target.split(".")[1]
        wids = model.weighted_ids()
        idx = wids.index(wid)
        base = draws.base_weights
        w0 = float(base[idx])
        scale = (1.0 - value) / (1.0 - w0)
        w_override = {
            wids[i]: (value if i == idx else float(base[i]) * scale) for i in range(len(wids))
        }
        ev = evaluate_draws(
            model, draws, weight_override=w_override, bounds_override=bounds_override
        )
        return _leader(ev)

    if cache is not None and target.startswith("options.") and target.endswith(".value"):
        # Option utility shifts linearly with `value`, leaving optimal category allocations intact.
        oid = target.split(".")[1]
        idx = cache.opt_ids.index(oid)
        mat = cache.base_mat.copy()
        mat[:, idx] = mat[:, idx] + cache.w_choice * ((value - draws.values[target]) / 10.0)
        return _leader_from_mats(mat, cache.base_feas, cache.opt_ids)

    ev = evaluate_draws(model, draws, overrides={target: value}, bounds_override=bounds_override)
    return _leader(ev)


def _targets(model: AllocationModel, draws: DrawnInputs) -> list[_Target]:
    found: list[_Target] = []
    flex_by_id = {c.id: c for c in model.flexible()}
    for target, q in model.numbers():
        lo_q, hi_q = q.bounds
        c = float(q.central)
        if target.startswith("options.") and target.endswith(".value"):
            s_lo, s_hi = 0.0, 10.0
        elif target.startswith("categories.") and target.endswith(".half"):
            cid = target.split(".")[1]
            cat = flex_by_id[cid]
            span = cat.upper - cat.lower
            s_lo = cat.lower + MIN_S * span
            s_hi = cat.lower + MAX_S * span
        else:
            margin = 0.5 * c if c > 0 else 0.5 * float(model.total.central)
            s_lo = max(0.0, float(lo_q) - margin)
            s_hi = float(hi_q) + margin
        found.append(
            _Target(name=target, current=c, lo=s_lo, hi=s_hi, stated=(float(lo_q), float(hi_q)))
        )

    wids = model.weighted_ids()
    sigma = model.weights.sigma()
    for i, wid in enumerate(wids):
        w = float(draws.base_weights[i])
        if w < 1.0 - 1e-12:
            if sigma == 0.0:
                lo_s, hi_s = w, w
            else:
                lo_num = w * math.exp(-2.0 * sigma)
                hi_num = w * math.exp(2.0 * sigma)
                rest = 1.0 - w
                lo_s = lo_num / (lo_num + rest)
                hi_s = hi_num / (hi_num + rest)
            found.append(
                _Target(name=f"weights.{wid}", current=w, lo=0.0, hi=1.0, stated=(lo_s, hi_s))
            )
    return found


def _solve_one(
    model: AllocationModel,
    draws: DrawnInputs,
    winner: str,
    t: _Target,
    cache: _BaseCache | None,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
) -> tuple[float | None, str | None]:
    at_cur = _leader_at(model, draws, t.name, t.current, cache, bounds_override)
    if at_cur != winner:
        return t.current, at_cur
    if t.hi <= t.lo + 1e-15:
        return None, None

    grid = sorted(
        (float(v) for v in np.linspace(t.lo, t.hi, GRID_POINTS)),
        key=lambda v: (abs(v - t.current), v),
    )
    far: float | None = None
    for v in grid:
        if _leader_at(model, draws, t.name, v, cache, bounds_override) != winner:
            far = v
            break
    if far is None:
        return None, None
    good, bad = t.current, far
    for _ in range(BISECTION_STEPS):
        mid = 0.5 * (good + bad)
        if _leader_at(model, draws, t.name, mid, cache, bounds_override) == winner:
            good = mid
        else:
            bad = mid
    return 0.5 * (good + bad), _leader_at(model, draws, t.name, bad, cache, bounds_override)


def tipping_points(
    model: AllocationModel,
    draws: DrawnInputs,
    winner: str,
    *,
    base_ev: Evaluation | None = None,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
) -> list[AllocationTippingPoint]:
    """Search single-input tipping points for the choice verdict (design 7.4)."""
    if model.choice is None or not winner:
        return []
    cache: _BaseCache | None = None
    if base_ev is not None and base_ev.utilities_matrix is not None:
        raw_w = draws.weight_noise * draws.base_weights[None, :]
        norm_w = raw_w / raw_w.sum(axis=1, keepdims=True)
        cache = _BaseCache(
            opt_ids=[o.id for o in model.choice.options],
            base_mat=base_ev.utilities_matrix,
            base_feas=np.column_stack([oe.batch.feasible for oe in base_ev.options]),
            w_choice=np.asarray(norm_w[:, -1], dtype=np.float64),
        )
    ranked: list[tuple[AllocationTippingPoint, float]] = []
    for t in _targets(model, draws):
        flips_at, new_leader = _solve_one(model, draws, winner, t, cache, bounds_override)
        within = flips_at is not None and (t.stated[0] <= flips_at <= t.stated[1])
        span = max(t.hi - t.lo, 1e-12)
        dist = math.inf if flips_at is None else abs(flips_at - t.current) / span
        ranked.append(
            (
                AllocationTippingPoint(
                    target=t.name,
                    current=t.current,
                    flips_at=flips_at,
                    new_leader=new_leader,
                    within_stated_range=within,
                    search_low=t.lo,
                    search_high=t.hi,
                ),
                dist,
            )
        )
    ranked.sort(key=lambda item: (not item[0].within_stated_range, item[1]))
    return [tp for tp, _ in ranked]
