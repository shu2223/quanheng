"""Deterministic outlier detection, market distillation, and decision instantiation."""

import math
from typing import Any, Literal

import numpy as np

from quanheng._base import Model, Number
from quanheng.choice.model import (
    AnchorOrigins,
    ByUser,
    Constraint,
    Criterion,
    Option,
)
from quanheng.errors import InstantiateError
from quanheng.market import limits, zh
from quanheng.market.model import (
    ListingsMarketPack,
    MarketListingRecord,
    PriceSeriesMarketPack,
)
from quanheng.market.transitions import pair_transitions
from quanheng.quantity import Exact, Imported, Quantity, Range, ThreePoint, UserInput
from quanheng.text import fmt_number
from quanheng.timing.model import (
    NowOption,
    PriceChange,
    TimingModel,
    Unavailable,
    WaitOption,
)

_WILSON_Z_90 = 1.6448536269514722


class MarketFilter(Model):
    criterion: str
    op: Literal["<=", ">="]
    threshold: Number


class MarketOutlierFlag(Model):
    target: str
    label: str
    reasons: list[str]


class MarketCriterionStats(Model):
    id: str
    name: str
    unit: str
    direction: Literal["lower_better", "higher_better"]
    valid_count: int
    missing_count: int
    min: float
    p10: float
    p50: float
    p90: float
    max: float
    bad: float
    good: float
    flat: bool


class MarketListingRow(Model):
    id: str
    name: str
    note: str
    values: dict[str, float | None]
    is_outlier: bool
    outlier_reasons: list[str]
    excluded: bool
    matches_filters: bool


class MarketListingsPreview(Model):
    total_count: int
    active_count: int
    matched_count: int
    outlier_count: int
    outliers: list[MarketOutlierFlag]
    stats: list[MarketCriterionStats]
    rows: list[MarketListingRow]
    warnings: list[str]


class MarketDistilledEvent(Model):
    count: int
    probability: Quantity
    size: Quantity | None = None


class MarketPricePointRow(Model):
    index: int
    observed_at: str
    group: str
    price: float | None
    available: bool
    note: str
    is_outlier: bool
    outlier_reasons: list[str]
    excluded: bool


class MarketPriceSeriesPreview(Model):
    total_count: int
    active_count: int
    available_count: int
    unavailable_count: int
    outlier_count: int
    transition_count: int
    date_start: str
    date_end: str
    latest_price: float
    min_price: float
    median_price: float
    max_price: float
    drop: MarketDistilledEvent | None
    rise: MarketDistilledEvent | None
    unavailable: MarketDistilledEvent | None
    flat_count: int
    outliers: list[MarketOutlierFlag]
    rows: list[MarketPricePointRow]
    warnings: list[str]


def _clean_num(x: float) -> float:
    if x == 0.0:
        return 0.0
    return float(f"{x:.6g}")


def _tukey_bounds(values: list[float]) -> tuple[float, float] | None:
    if len(values) < 4:
        return None
    arr = np.asarray(values, dtype=np.float64)
    q1, q3 = np.percentile(arr, [25.0, 75.0])
    iqr = float(q3 - q1)
    if iqr <= 0.0:
        return None
    return (float(q1) - 1.5 * iqr, float(q3) + 1.5 * iqr)


def _matches_filters(
    rec: MarketListingRecord,
    filters: list[MarketFilter],
    valid_cids: set[str],
) -> bool:
    for flt in filters:
        if flt.criterion not in valid_cids:
            continue
        val = rec.values.get(flt.criterion)
        if val is None:
            return False
        if flt.op == "<=" and not (val <= flt.threshold):
            return False
        if flt.op == ">=" and not (val >= flt.threshold):
            return False
    return True


def preview_listings(
    pack: ListingsMarketPack,
    *,
    excluded_ids: set[str] | None = None,
    exclude_outliers: bool = True,
    filters: list[MarketFilter] | None = None,
) -> MarketListingsPreview:
    active_filters = filters or []
    valid_cids = {c.id for c in pack.criteria}

    # 1. Detect Tukey IQR outliers per criterion across all records.
    reasons_by_id: dict[str, list[str]] = {r.id: [] for r in pack.records}
    for c in pack.criteria:
        vals = [
            float(v)
            for rec in pack.records
            if (v := rec.values.get(c.id)) is not None
        ]
        bounds = _tukey_bounds(vals)
        if bounds is None:
            continue
        lo, hi = bounds
        for rec in pack.records:
            val = rec.values.get(c.id)
            if val is not None and (val < lo or val > hi):
                reasons_by_id[rec.id].append(
                    zh.OUTLIER_REASON.format(
                        name=c.name, value=fmt_number(float(val)), unit=c.unit
                    )
                )

    outliers = [
        MarketOutlierFlag(target=rec.id, label=rec.name, reasons=reasons_by_id[rec.id])
        for rec in pack.records
        if reasons_by_id[rec.id]
    ]
    outlier_id_set = {o.target for o in outliers}

    warnings: list[str] = []
    if excluded_ids is not None:
        effective_excluded = excluded_ids & {r.id for r in pack.records}
    elif exclude_outliers:
        effective_excluded = set(outlier_id_set)
    else:
        effective_excluded = set()

    if len(pack.records) - len(effective_excluded) < limits.MIN_LISTINGS:
        effective_excluded = set()
        if outlier_id_set:
            warnings.append(zh.TOO_FEW_ACTIVE_WARN)

    active_records = [r for r in pack.records if r.id not in effective_excluded]

    # 2. Compute objective stats and market anchors from active records.
    stats: list[MarketCriterionStats] = []
    for c in pack.criteria:
        active_vals = [
            float(v)
            for rec in active_records
            if (v := rec.values.get(c.id)) is not None
        ]
        if not active_vals:
            active_vals = [
                float(v)
                for rec in pack.records
                if (v := rec.values.get(c.id)) is not None
            ]
        arr = np.asarray(active_vals, dtype=np.float64)
        vmin = _clean_num(float(np.min(arr)))
        p10 = _clean_num(float(np.percentile(arr, 10.0)))
        p50 = _clean_num(float(np.percentile(arr, 50.0)))
        p90 = _clean_num(float(np.percentile(arr, 90.0)))
        vmax = _clean_num(float(np.max(arr)))

        low, high = p10, p90
        flat = False
        if low == high:
            low, high = vmin, vmax
        if low == high:
            flat = True
            warnings.append(zh.FLAT_ANCHOR_WARN.format(name=c.name))
            if low == 0.0:
                low, high = -1.0, 1.0
            else:
                a, b = _clean_num(low * 0.9), _clean_num(low * 1.1)
                low, high = (a, b) if a < b else (b, a)

        bad, good = (high, low) if c.direction == "lower_better" else (low, high)
        stats.append(
            MarketCriterionStats(
                id=c.id,
                name=c.name,
                unit=c.unit,
                direction=c.direction,
                valid_count=len(active_vals),
                missing_count=len(active_records) - len(active_vals),
                min=vmin,
                p10=p10,
                p50=p50,
                p90=p90,
                max=vmax,
                bad=bad,
                good=good,
                flat=flat,
            )
        )

    rows: list[MarketListingRow] = []
    matched_count = 0
    for rec in pack.records:
        is_excluded = rec.id in effective_excluded
        matched = (not is_excluded) and _matches_filters(rec, active_filters, valid_cids)
        if matched:
            matched_count += 1
        rows.append(
            MarketListingRow(
                id=rec.id,
                name=rec.name,
                note=rec.note,
                values={
                    k: (float(v) if v is not None else None)
                    for k, v in rec.values.items()
                },
                is_outlier=rec.id in outlier_id_set,
                outlier_reasons=reasons_by_id[rec.id],
                excluded=is_excluded,
                matches_filters=matched,
            )
        )

    return MarketListingsPreview(
        total_count=len(pack.records),
        active_count=len(active_records),
        matched_count=matched_count,
        outlier_count=len(outliers),
        outliers=outliers,
        stats=stats,
        rows=rows,
        warnings=warnings,
    )


def instantiate_choice_from_market(
    pack: ListingsMarketPack,
    *,
    selected_ids: list[str],
    excluded_ids: set[str] | None = None,
    exclude_outliers: bool = True,
    filters: list[MarketFilter] | None = None,
    title: str | None = None,
    carry_constraints: bool = True,
) -> dict[str, Any]:
    count = len(selected_ids)
    if not (limits.MIN_SELECT_OPTIONS <= count <= limits.MAX_SELECT_OPTIONS):
        raise InstantiateError(
            zh.SELECT_COUNT_ERR.format(
                low=limits.MIN_SELECT_OPTIONS, high=limits.MAX_SELECT_OPTIONS, count=count
            )
        )
    if len(set(selected_ids)) != count:
        raise InstantiateError(zh.SELECT_DUPLICATE_ERR)

    by_id = {rec.id: rec for rec in pack.records}
    for sid in selected_ids:
        if sid not in by_id:
            raise InstantiateError(zh.SELECT_UNKNOWN_ERR.format(id=sid))

    preview = preview_listings(
        pack,
        excluded_ids=excluded_ids,
        exclude_outliers=exclude_outliers,
        filters=filters,
    )

    options = [
        Option(id=rec.id, name=rec.name, note=rec.note).model_dump(mode="json")
        for rec in (by_id[sid] for sid in selected_ids)
    ]
    criteria = [
        Criterion(
            id=s.id,
            name=s.name,
            unit=s.unit,
            bad=s.bad,
            good=s.good,
            anchors=AnchorOrigins(bad=ByUser(origin="user"), good=ByUser(origin="user")),
        ).model_dump(mode="json")
        for s in preview.stats
    ]
    valid_cids = {c.id for c in pack.criteria}
    constraints: list[dict[str, Any]] = []
    if carry_constraints and filters:
        for flt in filters:
            if flt.criterion in valid_cids:
                constraints.append(
                    Constraint(
                        criterion=flt.criterion, op=flt.op, threshold=flt.threshold
                    ).model_dump(mode="json")
                )

    scores: dict[str, dict[str, Any]] = {}
    for sid in selected_ids:
        rec = by_id[sid]
        row: dict[str, Any] = {}
        for c in pack.criteria:
            raw_val = rec.values.get(c.id)
            if raw_val is None:
                row[c.id] = {
                    "value": {"kind": "exact", "value": None},
                    "unit": c.unit,
                    "source": {"type": "user_input"},
                    "confirmed": False,
                    "level": None,
                }
            else:
                row[c.id] = Quantity(
                    value=Exact(value=float(raw_val)),
                    unit=c.unit,
                    source=Imported(
                        file=pack.title,
                        location=zh.IMPORTED_LOCATION_RECORD.format(id=rec.id),
                    ),
                    confirmed=False,
                ).model_dump(mode="json")
        scores[sid] = row

    desc = zh.CHOICE_DESC_TEMPLATE.format(
        title=pack.title, collected_at=pack.collected_at, count=preview.active_count
    )
    if pack.source_note.strip():
        desc = f"{desc} 来源说明：{pack.source_note.strip()}"

    return {
        "kind": "choice",
        "schema_version": 2,
        "title": (title or "").strip()
        or zh.CHOICE_TITLE_DEFAULT.format(title=pack.title, count=count),
        "description": desc,
        "problem": None,
        "options": options,
        "criteria": criteria,
        "constraints": constraints,
        "dependencies": [],
        "scores": scores,
        "weights": {
            "values": {c.id: 50 for c in pack.criteria},
            "certainty": "medium",
            "set_by_user": False,
        },
    }


def _wilson_interval(k: int, n: int) -> tuple[float, float, float]:
    p = k / n
    z2 = _WILSON_Z_90 * _WILSON_Z_90
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = _WILSON_Z_90 * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n) / denom
    low = max(0.0, min(p, center - half))
    high = min(1.0, max(p, center + half))
    return low, p, high


def _clamp_probabilities(
    raw: dict[str, tuple[float, float, float]],
) -> dict[str, tuple[float, float, float]]:
    """Ensure the sum of upper bounds never exceeds 1.0 (TimingModel Rule 8)."""
    if not raw:
        return {}
    cap = 1.0 - 1e-6
    total_high = sum(hi for _, _, hi in raw.values())
    adjusted: dict[str, tuple[float, float, float]] = dict(raw)
    if total_high > cap:
        excess = total_high - cap
        slack = sum(max(0.0, hi - p) for _, p, hi in raw.values())
        if slack > 1e-12:
            scale = max(0.0, (slack - excess) / slack)
            adjusted = {
                key: (lo, p, p + (hi - p) * scale)
                for key, (lo, p, hi) in raw.items()
            }
        else:
            factor = cap / total_high
            adjusted = {
                key: (min(lo, hi * factor), min(p, hi * factor), hi * factor)
                for key, (lo, p, hi) in raw.items()
            }

    rounded: dict[str, list[float]] = {}
    for key, (lo, p, hi) in adjusted.items():
        r_lo = round(lo, 4)
        r_p = round(p, 4)
        r_hi = round(hi, 4)
        r_lo = min(r_lo, r_p)
        r_hi = max(r_hi, r_p)
        rounded[key] = [r_lo, r_p, r_hi]

    # Guard against 4-decimal rounding pushing sum(high) over 1.0.
    sum_hi = sum(v[2] for v in rounded.values())
    if sum_hi > 1.0 - 1e-9:
        overflow = round(sum_hi - (1.0 - 1e-4), 4)
        for key in sorted(rounded, key=lambda k: rounded[k][2] - rounded[k][0], reverse=True):
            if overflow <= 0:
                break
            take = min(overflow, max(0.0, rounded[key][2] - rounded[key][1]))
            rounded[key][2] = round(rounded[key][2] - take, 4)
            overflow = round(overflow - take, 4)
        # If still over because point estimates summed to 1.0, trim largest high by 1e-4.
        while sum(v[2] for v in rounded.values()) > 1.0 - 1e-9:
            largest = max(rounded, key=lambda k: rounded[k][2])
            rounded[largest][2] = round(max(0.0, rounded[largest][2] - 0.0001), 4)
            rounded[largest][1] = min(rounded[largest][1], rounded[largest][2])
            rounded[largest][0] = min(rounded[largest][0], rounded[largest][1])

    return {k: (v[0], v[1], v[2]) for k, v in rounded.items()}


def _prob_quantity(
    bounds: tuple[float, float, float],
    k: int,
    n: int,
    file_title: str,
) -> Quantity:
    lo, mode, hi = bounds
    loc = zh.IMPORTED_LOCATION_PROB.format(count=n, k=k)
    src = Imported(file=file_title, location=loc)
    if lo < hi:
        if lo <= mode <= hi:
            return Quantity(
                value=ThreePoint(low=lo, mode=mode, high=hi),
                source=src,
                confirmed=False,
            )
        return Quantity(value=Range(low=lo, high=hi), source=src, confirmed=False)
    return Quantity(value=Exact(value=hi), source=src, confirmed=False)


def _size_quantity(
    diffs: list[float],
    unit: str,
    file_title: str,
    *,
    max_cap: float | None = None,
) -> Quantity:
    clipped = [min(d, max_cap) if max_cap is not None else d for d in diffs]
    clipped = [d for d in clipped if d > 0] or [max_cap if max_cap is not None else diffs[0]]
    arr = np.asarray(clipped, dtype=np.float64)
    p10 = _clean_num(float(np.percentile(arr, 10.0)))
    p50 = _clean_num(float(np.percentile(arr, 50.0)))
    p90 = _clean_num(float(np.percentile(arr, 90.0)))
    if max_cap is not None:
        p10 = min(p10, max_cap)
        p50 = min(p50, max_cap)
        p90 = min(p90, max_cap)
    src = Imported(
        file=file_title,
        location=zh.IMPORTED_LOCATION_SIZE.format(count=len(diffs)),
    )
    if p10 < p90 and p10 <= p50 <= p90:
        return Quantity(
            value=ThreePoint(low=p10, mode=p50, high=p90),
            unit=unit,
            source=src,
            confirmed=False,
        )
    return Quantity(value=Exact(value=p50), unit=unit, source=src, confirmed=False)


def preview_price_series(
    pack: PriceSeriesMarketPack,
    *,
    excluded_indices: set[int] | None = None,
    exclude_outliers: bool = True,
    max_drop_cap: float | None = None,
) -> MarketPriceSeriesPreview:
    avail_prices = [
        float(pt.price) for pt in pack.series if pt.available and pt.price is not None
    ]
    bounds = _tukey_bounds(avail_prices)
    reasons_by_idx: dict[int, list[str]] = {i: [] for i in range(len(pack.series))}
    if bounds is not None:
        lo, hi = bounds
        for i, pt in enumerate(pack.series):
            if pt.available and pt.price is not None and (pt.price < lo or pt.price > hi):
                reasons_by_idx[i].append(
                    zh.OUTLIER_REASON.format(
                        name=pack.item, value=fmt_number(float(pt.price)), unit=pack.unit
                    )
                )

    outliers = [
        MarketOutlierFlag(
            target=str(i),
            label=f"{pt.observed_at}{f'（{pt.group}）' if pt.group else ''}",
            reasons=reasons_by_idx[i],
        )
        for i, pt in enumerate(pack.series)
        if reasons_by_idx[i]
    ]
    outlier_idx_set = {int(o.target) for o in outliers}

    warnings: list[str] = []
    if excluded_indices is not None:
        effective_excluded = {i for i in excluded_indices if 0 <= i < len(pack.series)}
    elif exclude_outliers:
        effective_excluded = set(outlier_idx_set)
    else:
        effective_excluded = set()

    transitions = pair_transitions(
        pack.series, pack.horizon_days, excluded_indices=effective_excluded
    )
    active_avail_pts = [
        (i, pt)
        for i, pt in enumerate(pack.series)
        if i not in effective_excluded and pt.available and pt.price is not None
    ]
    if len(active_avail_pts) < 2 or len(transitions) < 1:
        effective_excluded = set()
        transitions = pair_transitions(pack.series, pack.horizon_days)
        active_avail_pts = [
            (i, pt)
            for i, pt in enumerate(pack.series)
            if pt.available and pt.price is not None
        ]
        if outlier_idx_set:
            warnings.append(zh.TOO_FEW_ACTIVE_WARN)

    active_pts = [pt for i, pt in enumerate(pack.series) if i not in effective_excluded]
    dates = sorted(pt.observed_at for pt in active_pts)
    date_start, date_end = dates[0], dates[-1]
    sorted_avail = sorted(active_avail_pts, key=lambda item: item[1].observed_at)
    latest_price = _clean_num(float(sorted_avail[-1][1].price or 0.0))
    prices_arr = np.asarray(
        [float(pt.price) for _, pt in sorted_avail if pt.price is not None],
        dtype=np.float64,
    )
    min_price = _clean_num(float(np.min(prices_arr)))
    median_price = _clean_num(float(np.percentile(prices_arr, 50.0)))
    max_price = _clean_num(float(np.max(prices_arr)))

    drop_diffs: list[float] = []
    rise_diffs: list[float] = []
    unavail_count = 0
    flat_count = 0
    for tr in transitions:
        if not tr.to_available or tr.to_price is None:
            unavail_count += 1
        elif tr.to_price < tr.from_price:
            drop_diffs.append(tr.from_price - tr.to_price)
        elif tr.to_price > tr.from_price:
            rise_diffs.append(tr.to_price - tr.from_price)
        else:
            flat_count += 1

    n = len(transitions)
    if n < limits.LOW_SAMPLE_TRANSITIONS:
        warnings.append(
            zh.LOW_SAMPLE_DISTILL_WARN.format(count=n, limit=limits.LOW_SAMPLE_TRANSITIONS)
        )

    raw_probs: dict[str, tuple[float, float, float]] = {}
    if drop_diffs:
        raw_probs["drop"] = _wilson_interval(len(drop_diffs), n)
    if rise_diffs:
        raw_probs["rise"] = _wilson_interval(len(rise_diffs), n)
    if unavail_count > 0:
        raw_probs["unavailable"] = _wilson_interval(unavail_count, n)
    clamped_probs = _clamp_probabilities(raw_probs)

    drop_event: MarketDistilledEvent | None = None
    if "drop" in clamped_probs:
        if max_drop_cap is not None and max(drop_diffs) > max_drop_cap:
            warnings.append(zh.DROP_CLAMPED_WARN)
        drop_event = MarketDistilledEvent(
            count=len(drop_diffs),
            probability=_prob_quantity(clamped_probs["drop"], len(drop_diffs), n, pack.title),
            size=_size_quantity(drop_diffs, pack.unit, pack.title, max_cap=max_drop_cap),
        )

    rise_event: MarketDistilledEvent | None = None
    if "rise" in clamped_probs:
        rise_event = MarketDistilledEvent(
            count=len(rise_diffs),
            probability=_prob_quantity(clamped_probs["rise"], len(rise_diffs), n, pack.title),
            size=_size_quantity(rise_diffs, pack.unit, pack.title),
        )

    unavail_event: MarketDistilledEvent | None = None
    if "unavailable" in clamped_probs:
        unavail_event = MarketDistilledEvent(
            count=unavail_count,
            probability=_prob_quantity(
                clamped_probs["unavailable"], unavail_count, n, pack.title
            ),
            size=None,
        )

    rows = [
        MarketPricePointRow(
            index=i,
            observed_at=pt.observed_at,
            group=pt.group,
            price=float(pt.price) if pt.price is not None else None,
            available=pt.available,
            note=pt.note,
            is_outlier=i in outlier_idx_set,
            outlier_reasons=reasons_by_idx[i],
            excluded=i in effective_excluded,
        )
        for i, pt in enumerate(pack.series)
    ]

    return MarketPriceSeriesPreview(
        total_count=len(pack.series),
        active_count=len(active_pts),
        available_count=len(active_avail_pts),
        unavailable_count=len(active_pts) - len(active_avail_pts),
        outlier_count=len(outliers),
        transition_count=n,
        date_start=date_start,
        date_end=date_end,
        latest_price=latest_price,
        min_price=min_price,
        median_price=median_price,
        max_price=max_price,
        drop=drop_event,
        rise=rise_event,
        unavailable=unavail_event,
        flat_count=flat_count,
        outliers=outliers,
        rows=rows,
        warnings=warnings,
    )


def instantiate_timing_from_market(
    pack: PriceSeriesMarketPack,
    *,
    excluded_indices: set[int] | None = None,
    exclude_outliers: bool = True,
    current_price: float | None = None,
    title: str | None = None,
    wait_name: str | None = None,
) -> dict[str, Any]:
    if current_price is not None and current_price <= 0:
        raise InstantiateError(zh.LIVE_PRICE_ERR)

    preview = preview_price_series(
        pack,
        excluded_indices=excluded_indices,
        exclude_outliers=exclude_outliers,
        max_drop_cap=current_price,
    )
    if preview.drop is None and preview.rise is None and preview.unavailable is None:
        raise InstantiateError(zh.NO_TIMING_EVENTS_ERR)

    effective_price = current_price if current_price is not None else preview.latest_price
    if (
        preview.drop is not None
        and preview.drop.size is not None
        and preview.drop.size.bounds[1] > effective_price
    ):
        preview = preview_price_series(
            pack,
            excluded_indices=excluded_indices,
            exclude_outliers=exclude_outliers,
            max_drop_cap=effective_price,
        )

    now_q = (
        Quantity(value=Exact(value=float(current_price)), unit=pack.unit, source=UserInput())
        if current_price is not None
        else Quantity(
            value=Exact(value=preview.latest_price),
            unit=pack.unit,
            source=Imported(
                file=pack.title,
                location=zh.IMPORTED_LOCATION_LATEST.format(date=preview.date_end),
            ),
            confirmed=False,
        )
    )

    drop_part = (
        PriceChange(probability=preview.drop.probability, size=preview.drop.size)
        if preview.drop is not None and preview.drop.size is not None
        else None
    )
    rise_part = (
        PriceChange(probability=preview.rise.probability, size=preview.rise.size)
        if preview.rise is not None and preview.rise.size is not None
        else None
    )
    unavail_part = None
    if preview.unavailable is not None:
        hi_cost = _clean_num(preview.max_price * 1.25)
        lo_cost = preview.max_price
        if lo_cost >= hi_cost:
            hi_cost = _clean_num(lo_cost + 1.0)
        unavail_part = Unavailable(
            probability=preview.unavailable.probability,
            cost=Quantity(
                value=Range(low=lo_cost, high=hi_cost),
                unit=pack.unit,
                source=Imported(file=pack.title, location=zh.IMPORTED_LOCATION_UNAVAIL_COST),
                confirmed=False,
            ),
        )

    desc = zh.TIMING_DESC_TEMPLATE.format(
        title=pack.title, collected_at=pack.collected_at, count=preview.transition_count
    )
    if pack.source_note.strip():
        desc = f"{desc} 来源说明：{pack.source_note.strip()}"

    model = TimingModel(
        schema_version=1,
        title=(title or "").strip() or zh.TIMING_TITLE_DEFAULT.format(item=pack.item),
        description=desc,
        unit=pack.unit,
        now=NowOption(price=now_q),
        wait=WaitOption(name=(wait_name or "").strip() or zh.WAIT_NAME_DEFAULT, cost=None),
        drop=drop_part,
        rise=rise_part,
        unavailable=unavail_part,
        plan_change=None,
    )
    return model.model_dump(mode="json")
