import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from quanheng.choice.evaluate import TIE_TOLERANCE, Draws, central_weights, evaluate
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import TippingPoint

GRID_POINTS = 101
BISECTION_STEPS = 40


def leader(win_rates: NDArray[np.float64], none_feasible_share: float) -> int | None:
    """The leading option's index, or None when "nothing feasible" is the largest outcome.

    Otherwise the highest win rate leads; ties go to the earlier-declared option.
    """
    if none_feasible_share > float(np.max(win_rates)):
        return None
    return int(np.argsort(-win_rates, kind="stable")[0])


def _simplex_weight_bounds(w: float, sigma: float) -> tuple[float, float]:
    if sigma == 0.0:
        return (w, w)
    lo_num = w * math.exp(-2.0 * sigma)
    hi_num = w * math.exp(2.0 * sigma)
    rest = 1.0 - w
    return (lo_num / (lo_num + rest), hi_num / (hi_num + rest))


@dataclass(frozen=True)
class _TippingContext:
    option_ids: list[str]
    criterion_ids: list[str]
    bad: NDArray[np.float64]
    good: NDArray[np.float64]
    capped: NDArray[np.bool_]
    base_val: NDArray[np.float64]  # (S, O, C)
    base_w_central: NDArray[np.float64]  # (C,)
    base_w: NDArray[np.float64]  # (S, C)
    base_scores: NDArray[np.float64]  # (S, O)
    base_feas: NDArray[np.bool_]  # (S, O)
    feas_without_crit: tuple[NDArray[np.bool_], ...]
    constraints_on_crit: tuple[tuple[tuple[str, float], ...], ...]


def _build_context(model: ChoiceModel, draws: Draws) -> _TippingContext:
    bad = np.array([c.bad for c in model.criteria], dtype=np.float64)
    good = np.array([c.good for c in model.criteria], dtype=np.float64)
    capped = np.array([c.cap_at_good for c in model.criteria], dtype=np.bool_)
    base_val = (draws.raw - bad) / (good - bad)
    base_val = np.where(capped, np.minimum(base_val, 1.0), base_val)

    base_w_central = central_weights(model)
    base_w = base_w_central * draws.weight_factor
    base_w = base_w / base_w.sum(axis=1, keepdims=True)
    base_scores = np.einsum("soc,sc->so", base_val, base_w)

    index = {c.id: j for j, c in enumerate(model.criteria)}
    n_crit = len(model.criteria)
    constraints_by_crit: list[list[tuple[str, float]]] = [[] for _ in range(n_crit)]
    crit_feas = [np.ones(draws.raw.shape[:2], dtype=np.bool_) for _ in range(n_crit)]
    for k in model.constraints:
        j = index[k.criterion]
        x = draws.raw[:, :, j]
        crit_feas[j] &= (x <= k.threshold) if k.op == "<=" else (x >= k.threshold)
        constraints_by_crit[j].append((k.op, float(k.threshold)))

    base_feas = np.ones(draws.raw.shape[:2], dtype=np.bool_)
    for mask in crit_feas:
        base_feas &= mask

    feas_without_crit: list[NDArray[np.bool_]] = []
    for j in range(n_crit):
        if not constraints_by_crit[j]:
            feas_without_crit.append(base_feas)
        else:
            other = np.ones(draws.raw.shape[:2], dtype=np.bool_)
            for m, mask in enumerate(crit_feas):
                if m != j:
                    other &= mask
            feas_without_crit.append(other)

    return _TippingContext(
        option_ids=[o.id for o in model.options],
        criterion_ids=[c.id for c in model.criteria],
        bad=bad,
        good=good,
        capped=capped,
        base_val=base_val,
        base_w_central=base_w_central,
        base_w=base_w,
        base_scores=base_scores,
        base_feas=base_feas,
        feas_without_crit=tuple(feas_without_crit),
        constraints_on_crit=tuple(tuple(items) for items in constraints_by_crit),
    )


def _leader_from_mats(
    scores: NDArray[np.float64], feasible: NDArray[np.bool_], option_ids: list[str]
) -> str | None:
    masked = np.where(feasible, scores, -np.inf)
    best = masked.max(axis=1, keepdims=True)
    scale = np.where(np.isfinite(best), np.maximum(1.0, np.abs(best)), 1.0)
    tied = feasible & (scores >= best - TIE_TOLERANCE * scale)
    count = tied.sum(axis=1, keepdims=True)
    share = np.where(tied, 1.0 / np.maximum(count, 1), 0.0).astype(np.float64)
    none_share = float((~feasible.any(axis=1)).mean())
    i = leader(share.mean(axis=0), none_share)
    return None if i is None else option_ids[i]


def _leader_fast(
    ctx: _TippingContext, draws: Draws, target: str, value: float
) -> str | None:
    parts = target.split(".")
    if len(parts) == 3 and parts[0] == "scores":
        oi = ctx.option_ids.index(parts[1])
        cj = ctx.criterion_ids.index(parts[2])
        v_norm = (value - float(ctx.bad[cj])) / (float(ctx.good[cj]) - float(ctx.bad[cj]))
        if ctx.capped[cj]:
            v_norm = min(v_norm, 1.0)
        scores = ctx.base_scores.copy()
        scores[:, oi] += (v_norm - ctx.base_val[:, oi, cj]) * ctx.base_w[:, cj]
        cons = ctx.constraints_on_crit[cj]
        if not cons:
            feasible = ctx.base_feas
        else:
            ok = all((value <= th) if op == "<=" else (value >= th) for op, th in cons)
            feasible = ctx.base_feas.copy()
            if ok:
                feasible[:, oi] = ctx.feas_without_crit[cj][:, oi]
            else:
                feasible[:, oi] = False
        return _leader_from_mats(scores, feasible, ctx.option_ids)
    if len(parts) == 2 and parts[0] == "weights":
        cj = ctx.criterion_ids.index(parts[1])
        original = float(ctx.base_w_central[cj])
        weights = ctx.base_w_central * ((1.0 - value) / (1.0 - original))
        weights[cj] = value
        w = weights * draws.weight_factor
        w = w / w.sum(axis=1, keepdims=True)
        scores = np.einsum("soc,sc->so", ctx.base_val, w)
        return _leader_from_mats(scores, ctx.base_feas, ctx.option_ids)
    raise ValueError(f"unknown tipping target: {target!r}")


def leader_with_pinned(model: ChoiceModel, draws: Draws, target: str, value: float) -> str | None:
    """The leader when `target` is pinned at `value`; None means no option is feasible there."""
    option_ids = [o.id for o in model.options]
    criterion_ids = [c.id for c in model.criteria]
    parts = target.split(".")
    raw = draws.raw
    weights = central_weights(model)
    if (
        len(parts) == 3
        and parts[0] == "scores"
        and parts[1] in option_ids
        and parts[2] in criterion_ids
    ):
        raw = draws.raw.copy()
        raw[:, option_ids.index(parts[1]), criterion_ids.index(parts[2])] = value
    elif len(parts) == 2 and parts[0] == "weights" and parts[1] in criterion_ids:
        j = criterion_ids.index(parts[1])
        original = float(weights[j])
        scaled = weights * ((1.0 - value) / (1.0 - original))
        scaled[j] = value
        weights = scaled
    else:
        raise ValueError(f"unknown tipping target: {target!r}")
    outcome = evaluate(model, raw, weights, draws.weight_factor)
    i = leader(outcome.share.mean(axis=0), float(outcome.none_feasible.mean()))
    return None if i is None else option_ids[i]


@dataclass(frozen=True)
class _Target:
    name: str
    current: float
    lo: float
    hi: float
    stated: tuple[float, float]
    # For a cell that holds a level: its criterion's levels as (id, score), worst first, and
    # the position of the level it holds.
    levels: tuple[tuple[str, float], ...] = ()
    held: int = 0


def _targets(model: ChoiceModel) -> list[_Target]:
    out: list[_Target] = []
    for o in model.options:
        for c in model.criteria:
            q = model.scores[o.id][c.id]
            levels: tuple[tuple[str, float], ...] = ()
            held = 0
            lo, hi = min(c.bad, c.good), max(c.bad, c.good)
            if q.level is not None and c.levels is not None:
                levels = tuple((level.id, level.score) for level in c.levels)
                held = [level.id for level in c.levels].index(q.level)
            elif c.levels is None or q.level is None:
                # What the person stated may lie outside the reference values, and so may a
                # threshold: the search must reach them, or a flip inside the range is missed.
                lo, hi = min(lo, q.bounds[0]), max(hi, q.bounds[1])
                for k in model.constraints:
                    if k.criterion != c.id:
                        continue
                    eps = max(abs(k.threshold) * 1e-6, 1e-6)
                    if k.op == "<=":
                        lo, hi = min(lo, k.threshold), max(hi, k.threshold + eps)
                    else:
                        lo, hi = min(lo, k.threshold - eps), max(hi, k.threshold)
            out.append(
                _Target(
                    f"scores.{o.id}.{c.id}",
                    q.central,
                    lo,
                    hi,
                    q.bounds,
                    levels,
                    held,
                )
            )
    if len(model.criteria) > 1:
        sigma = model.weights.sigma()
        for c, w in zip(model.criteria, central_weights(model), strict=True):
            w = float(w)
            if w < 1.0:
                out.append(
                    _Target(
                        f"weights.{c.id}",
                        w,
                        0.0,
                        1.0,
                        _simplex_weight_bounds(w, sigma),
                    )
                )
    return out


def _solve_target(
    ctx: _TippingContext, draws: Draws, winner: str, t: _Target
) -> tuple[float | None, str | None]:
    """Where the leader changes, and to whom; a change to None (nothing feasible) counts."""

    def lead(v: float) -> str | None:
        return _leader_fast(ctx, draws, t.name, v)

    at_current = lead(t.current)
    if at_current != winner:
        return t.current, at_current
    grid = np.linspace(t.lo, t.hi, GRID_POINTS)
    flipped = [float(v) for v in grid if lead(float(v)) != winner]
    if not flipped:
        return None, None
    far = min(flipped, key=lambda v: abs(v - t.current))
    good, bad = t.current, far
    for _ in range(BISECTION_STEPS):
        mid = (good + bad) / 2
        if lead(mid) == winner:
            good = mid
        else:
            bad = mid
    return (good + bad) / 2, lead(bad)


def _solve_level_cell(
    ctx: _TippingContext, draws: Draws, winner: str, t: _Target
) -> tuple[float | None, str | None, str | None, bool | None]:
    """For a cell that holds a level: the nearest level that changes the leader.

    There is nothing between two levels, so no line is searched: the cell is pinned at each
    level's score in turn. Of the levels that change the leader, the one fewest steps from
    the level held is reported; of two equally near, the worse. Returns that level's score,
    the new leader, the level's id, and whether every level beyond it (there being any)
    changes the leader too; or four times None when no level changes the leader.
    """
    flips: list[tuple[int, int, str | None]] = []  # (steps away, position, the new leader)
    for position, (_, score) in enumerate(t.levels):
        if position == t.held:
            continue
        lead = _leader_fast(ctx, draws, t.name, score)
        if lead != winner:
            flips.append((abs(position - t.held), position, lead))
    if not flips:
        return None, None, None, None
    _, position, lead = min(flips, key=lambda flip: flip[:2])
    level_id, score = t.levels[position]
    further = range(position) if position < t.held else range(position + 1, len(t.levels))
    flipped = {flip[1] for flip in flips}
    and_beyond = len(further) > 0 and all(p in flipped for p in further)
    return score, lead, level_id, and_beyond


def tipping_points(model: ChoiceModel, draws: Draws, winner: str) -> list[TippingPoint]:
    """For each input, where the leader would change (same criterion as the verdict)."""
    ctx = _build_context(model, draws)
    found: list[tuple[TippingPoint, float]] = []
    for t in _targets(model):
        level: str | None = None
        and_beyond: bool | None = None
        if t.levels:
            flips_at, new_leader, level, and_beyond = _solve_level_cell(ctx, draws, winner, t)
        else:
            flips_at, new_leader = _solve_target(ctx, draws, winner, t)
        within = flips_at is not None and t.stated[0] <= flips_at <= t.stated[1]
        distance = math.inf if flips_at is None else abs(flips_at - t.current) / (t.hi - t.lo)
        found.append(
            (
                TippingPoint(
                    target=t.name,
                    current=t.current,
                    flips_at=flips_at,
                    new_leader=new_leader,
                    within_stated_range=within,
                    level=level,
                    and_beyond=and_beyond,
                ),
                distance,
            )
        )
    found.sort(key=lambda item: (not item[0].within_stated_range, item[1]))
    return [tp for tp, _ in found]
