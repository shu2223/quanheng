import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from quanheng.choice.evaluate import Draws, central_weights, evaluate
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
                        (w * math.exp(-2 * sigma), w * math.exp(2 * sigma)),
                    )
                )
    return out


def _solve_target(
    model: ChoiceModel, draws: Draws, winner: str, t: _Target
) -> tuple[float | None, str | None]:
    """Where the leader changes, and to whom; a change to None (nothing feasible) counts."""

    def lead(v: float) -> str | None:
        return leader_with_pinned(model, draws, t.name, v)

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
    model: ChoiceModel, draws: Draws, winner: str, t: _Target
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
        lead = leader_with_pinned(model, draws, t.name, score)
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
    found: list[tuple[TippingPoint, float]] = []
    for t in _targets(model):
        level: str | None = None
        and_beyond: bool | None = None
        if t.levels:
            flips_at, new_leader, level, and_beyond = _solve_level_cell(model, draws, winner, t)
        else:
            flips_at, new_leader = _solve_target(model, draws, winner, t)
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
