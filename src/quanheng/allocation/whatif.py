"""What-if analysis for the allocation model (design 8).

Supports both numerical model edits (total, fixed amounts, option amounts/values, halves,
weights) and constraint edits on `categories.<id>.lower` / `.upper`, where the original
preference curves stay intact and extrapolated bounds trigger the `extrapolated` warning.
"""

import copy
import math
from typing import Any

from pydantic import ValidationError

from quanheng import zh as common_zh
from quanheng._base import Model
from quanheng.allocation import zh
from quanheng.allocation.curve import curve_params
from quanheng.allocation.model import AllocationModel, _half_endpoints
from quanheng.allocation.result import AllocationResult, AllocationThresholds
from quanheng.allocation.solve import solve_allocation
from quanheng.errors import PatchError
from quanheng.patch import (
    Change,
    PatchOp,
    check_factor,
    patch_arith,
    patch_quantity,
    require_changed,
)
from quanheng.problem.limits import MAX_ABS_NUMBER
from quanheng.robustness import Thresholds
from quanheng.text import fmt_number

_VALUE_ERROR_PREFIX = "Value error, "


class AllocationWhatIfResult(Model):
    changes: list[Change]
    before: AllocationResult
    after: AllocationResult
    win_rate_delta: dict[str, float]
    winner_changed: bool
    level_changed: bool
    plan_level_changed: bool


def _issues(exc: ValidationError) -> list[tuple[str, str]]:
    return [
        (".".join(str(part) for part in err["loc"]), err["msg"].removeprefix(_VALUE_ERROR_PREFIX))
        for err in exc.errors()
    ]


def _require_in_range(target: str, value: float) -> None:
    """A changed number must stay a number a decision may hold (not infinity, not too large)."""
    if not math.isfinite(value) or abs(value) > MAX_ABS_NUMBER:
        raise PatchError(zh.PATCH_INVALID_AFTER, [(target, common_zh.NUMBER_TOO_LARGE)])


def _patch_weight(data: dict[str, Any], wid: str, op: PatchOp, valid_wids: set[str]) -> Change:
    if wid not in valid_wids:
        raise PatchError(zh.PATCH_NO_SUCH_TARGET.format(target=op.target))
    check_factor(op)
    raw_values: dict[str, float] = {k: float(v) for k, v in data["weights"]["values"].items()}
    total = sum(raw_values.values())
    norm = {k: v / total for k, v in raw_values.items()}
    before_w = norm[wid]
    after_w = patch_arith(op, before_w)
    _require_in_range(op.target, after_w)
    change = require_changed(op, [before_w], [after_w])
    if not (0.0 <= after_w <= 1.0):
        raise PatchError(f"{op.target}: 权重必须在 0 到 1 之间（现在是 {fmt_number(after_w)}）")

    others_sum = 1.0 - before_w
    if others_sum <= 0.0:
        if len(norm) > 1 and after_w < 1.0:
            raise PatchError(zh.PATCH_INVALID_AFTER)
        data["weights"]["values"][wid] = after_w
    else:
        scale = (1.0 - after_w) / others_sum
        new_weights: dict[str, float] = {}
        for k, v in norm.items():
            new_weights[k] = after_w if k == wid else v * scale
        if sum(new_weights.values()) <= 0.0:
            raise PatchError(zh.PATCH_INVALID_AFTER)
        data["weights"]["values"] = new_weights
    return change


def apply_allocation_patch(
    model: AllocationModel, ops: list[PatchOp]
) -> tuple[AllocationModel, list[Change], dict[str, tuple[float, float]] | None, list[str]]:
    """Apply `ops` in order, returning `(patched_model, changes, bounds_override, extrapolated)`."""
    data: dict[str, Any] = copy.deepcopy(model.model_dump())
    cat_index = {c.id: i for i, c in enumerate(model.categories)}
    flex_ids = {c.id for c in model.flexible()}
    fixed_ids = {c.id for c in model.fixed()}
    by_opt_ids = {c.id for c in model.by_option()}
    wids = set(model.weighted_ids())
    orig_bounds = {c.id: (float(c.lower), float(c.upper)) for c in model.flexible()}
    cur_bounds = {cid: [lo, hi] for cid, (lo, hi) in orig_bounds.items()}

    changes: list[Change] = []
    bounds_changed: set[str] = set()

    for op in ops:
        target = op.target
        if op.level is not None:
            raise PatchError(zh.PATCH_NO_LEVEL.format(target=target))

        if target == "total":
            changes.append(patch_quantity(data["total"], op))
            continue

        parts = target.split(".")
        if len(parts) == 2 and parts[0] == "weights":
            changes.append(_patch_weight(data, parts[1], op, wids))
            continue

        if len(parts) == 3 and parts[0] == "categories":
            cid, field = parts[1], parts[2]
            if field == "amount" and cid in fixed_ids:
                changes.append(patch_quantity(data["categories"][cat_index[cid]]["amount"], op))
                continue
            if field == "half" and cid in flex_ids:
                changes.append(patch_quantity(data["categories"][cat_index[cid]]["half"], op))
                continue
            if field in ("lower", "upper") and cid in flex_ids:
                check_factor(op)
                b_idx = 0 if field == "lower" else 1
                before_b = cur_bounds[cid][b_idx]
                after_b = patch_arith(op, before_b)
                _require_in_range(target, after_b)
                changes.append(require_changed(op, [before_b], [after_b]))
                cur_bounds[cid][b_idx] = after_b
                bounds_changed.add(cid)
                continue

        if model.choice is not None and parts[0] == "options":
            opt_map = {o.id: i for i, o in enumerate(model.choice.options)}
            if len(parts) == 3 and parts[2] == "value" and parts[1] in opt_map:
                changes.append(
                    patch_quantity(data["choice"]["options"][opt_map[parts[1]]]["value"], op)
                )
                continue
            if (
                len(parts) == 4
                and parts[2] == "amounts"
                and parts[1] in opt_map
                and parts[3] in by_opt_ids
            ):
                changes.append(
                    patch_quantity(
                        data["choice"]["options"][opt_map[parts[1]]]["amounts"][parts[3]], op
                    )
                )
                continue

        raise PatchError(zh.PATCH_NO_SUCH_TARGET.format(target=target))

    try:
        patched = AllocationModel.model_validate(data)
    except ValidationError as exc:
        raise PatchError(zh.PATCH_INVALID_AFTER, _issues(exc)) from exc

    # Check updated lower/upper bounds against zero-point constraints (design 8).
    extrapolated: list[str] = []
    override: dict[str, tuple[float, float]] = {}
    if bounds_changed:
        patched_flex = {c.id: c for c in patched.flexible()}
        for cid in bounds_changed:
            new_lo, new_hi = cur_bounds[cid]
            if new_lo < 0.0:
                raise PatchError(
                    zh.PATCH_INVALID_AFTER,
                    [
                        (
                            f"categories.{cid}.lower",
                            zh.BOUNDS_NEGATIVE.format(value=fmt_number(new_lo)),
                        )
                    ],
                )
            if not (new_lo < new_hi):
                raise PatchError(
                    zh.PATCH_INVALID_AFTER,
                    [
                        (
                            f"categories.{cid}.upper",
                            zh.BOUNDS_ORDER.format(
                                lower=fmt_number(new_lo), upper=fmt_number(new_hi)
                            ),
                        )
                    ],
                )
            cat = patched_flex[cid]
            max_zero = max(
                float(curve_params(cat.lower, cat.upper, float(h))[3])
                for h in _half_endpoints(cat.half)
            )
            min_safe = max_zero + 1e-12 * max(1.0, abs(float(cat.lower)), abs(max_zero))
            if new_lo <= min_safe:
                raise PatchError(
                    zh.PATCH_LOWER_BELOW_ZERO.format(
                        target=f"categories.{cid}.lower",
                        zero=fmt_number(max_zero),
                        value=fmt_number(new_lo),
                    )
                )
            orig_lo, orig_hi = orig_bounds[cid]
            if new_lo < orig_lo or new_hi > orig_hi:
                extrapolated.append(cid)
            override[cid] = (new_lo, new_hi)

    return patched, changes, (override or None), extrapolated


def compare_allocation(
    model: AllocationModel,
    ops: list[PatchOp],
    *,
    samples: int = 10_000,
    seed: int = 0,
    thresholds: Thresholds | None = None,
    plan_thresholds: AllocationThresholds | None = None,
    analyses: bool = True,
) -> AllocationWhatIfResult:
    """Solve before and after `ops` with the same seed (design 8)."""
    patched, changes, bounds_override, extrapolated = apply_allocation_patch(model, ops)
    before = solve_allocation(
        model,
        samples=samples,
        seed=seed,
        thresholds=thresholds,
        plan_thresholds=plan_thresholds,
        analyses=analyses,
    )
    after = solve_allocation(
        patched,
        samples=samples,
        seed=seed,
        thresholds=thresholds,
        plan_thresholds=plan_thresholds,
        analyses=analyses,
        bounds_override=bounds_override,
        extrapolated=extrapolated or None,
    )
    delta = {
        oid: float(after.win_rates[oid]) - float(before.win_rates[oid]) for oid in before.win_rates
    }
    b_cv = before.verdict.choice
    a_cv = after.verdict.choice
    winner_changed = b_cv is not None and a_cv is not None and b_cv.winner != a_cv.winner
    level_changed = b_cv is not None and a_cv is not None and b_cv.level != a_cv.level
    plan_level_changed = before.verdict.plan_level != after.verdict.plan_level
    return AllocationWhatIfResult(
        changes=changes,
        before=before,
        after=after,
        win_rate_delta=delta,
        winner_changed=winner_changed,
        level_changed=level_changed,
        plan_level_changed=plan_level_changed,
    )
