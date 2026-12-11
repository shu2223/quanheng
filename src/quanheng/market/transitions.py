"""Shared historical price-point pairing for checking and distillation."""

import itertools
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from quanheng.market.model import MarketPricePoint


@dataclass(frozen=True)
class PriceTransition:
    from_index: int
    to_index: int
    from_price: float
    to_price: float | None
    to_available: bool


def pair_transitions(
    series: list[MarketPricePoint],
    horizon_days: int | None,
    *,
    excluded_indices: set[int] | None = None,
) -> list[PriceTransition]:
    """Pair observations within each `group` sorted by `observed_at`.

    Without `horizon_days`, pairs consecutive active points (i -> i+1) where the start point is
    available. With `horizon_days`, pairs each available point at date `d` with the first active
    point in the same group at `d + horizon_days` (or closest >= target date within +3 days,
    preferring exact `d + horizon_days`).
    """
    excluded = excluded_indices or set()
    by_group: dict[str, list[tuple[int, date, MarketPricePoint]]] = defaultdict(list)
    for idx, pt in enumerate(series):
        if idx in excluded:
            continue
        by_group[pt.group].append((idx, date.fromisoformat(pt.observed_at), pt))

    transitions: list[PriceTransition] = []
    for points in by_group.values():
        points.sort(key=lambda item: item[1])
        if horizon_days is None:
            for (i1, _, p1), (i2, _, p2) in itertools.pairwise(points):
                if p1.available and p1.price is not None:
                    transitions.append(
                        PriceTransition(
                            from_index=i1,
                            to_index=i2,
                            from_price=float(p1.price),
                            to_price=float(p2.price) if p2.price is not None else None,
                            to_available=p2.available,
                        )
                    )
        else:
            for pos, (i1, d1, p1) in enumerate(points):
                if not (p1.available and p1.price is not None):
                    continue
                target_days = d1.toordinal() + horizon_days
                best: tuple[int, int, MarketPricePoint] | None = None
                for i2, d2, p2 in points[pos + 1 :]:
                    diff = d2.toordinal() - target_days
                    if diff < 0:
                        continue
                    if diff <= 3:
                        best = (diff, i2, p2)
                        break
                    break
                if best is not None:
                    _, i2, p2 = best
                    transitions.append(
                        PriceTransition(
                            from_index=i1,
                            to_index=i2,
                            from_price=float(p1.price),
                            to_price=float(p2.price) if p2.price is not None else None,
                            to_available=p2.available,
                        )
                    )
    return transitions
