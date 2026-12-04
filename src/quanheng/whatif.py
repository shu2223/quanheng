import copy
from typing import Any

from pydantic import ValidationError

from quanheng import zh
from quanheng._base import Model
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult, Thresholds
from quanheng.choice.solve import solve_choice
from quanheng.errors import PatchError
from quanheng.io import validation_issues
from quanheng.patch import Change as Change
from quanheng.patch import PatchOp as PatchOp
from quanheng.patch import check_factor as _check_factor
from quanheng.patch import patch_arith as _arith
from quanheng.patch import patch_quantity as _patch_quantity
from quanheng.patch import quantity_numbers as _numbers
from quanheng.patch import require_changed as _changed


class WhatIfResult(Model):
    changes: list[Change]
    before: ChoiceResult
    after: ChoiceResult
    win_rate_delta: dict[str, float]
    winner_changed: bool
    level_changed: bool


def _patch_level(q: dict[str, Any], levels: list[dict[str, Any]], op: PatchOp) -> Change:
    """Move a cell that holds a level to another level of its criterion.

    Nothing else is accepted: a level has no number to multiply or add to, and a number put
    in its place would leave the cell saying one level and scoring like another.
    """
    listed = "、".join(zh.PATCH_LEVEL_ITEM.format(id=x["id"], label=x["label"]) for x in levels)
    if op.op != "set" or op.level is None:
        raise PatchError(zh.PATCH_LEVEL_ONLY.format(target=op.target, levels=listed))
    chosen = next((x for x in levels if x["id"] == op.level), None)
    if chosen is None:
        raise PatchError(
            zh.PATCH_LEVEL_UNKNOWN.format(target=op.target, level=op.level, levels=listed)
        )
    before, before_level = _numbers(q["value"]), q["level"]
    if chosen["id"] == before_level:
        held = zh.PATCH_LEVEL_ITEM.format(id=chosen["id"], label=chosen["label"])
        raise PatchError(zh.PATCH_NO_CHANGE.format(target=op.target, now=held))
    q["value"] = {"kind": "exact", "value": chosen["score"]}
    q["level"] = chosen["id"]
    return Change.model_construct(
        target=op.target,
        before=before,
        after=_numbers(q["value"]),
        before_level=before_level,
        after_level=chosen["id"],
    )


def _patch_weight(data: dict[str, Any], criterion: str, op: PatchOp) -> Change:
    _check_factor(op)
    values: dict[str, float] = data["weights"]["values"]
    total = sum(values.values())
    norm = {k: x / total for k, x in values.items()}
    old = norm[criterion]
    if len(norm) == 1 or old == 1:
        raise PatchError(f"{op.target}: 只有这一条权重非零，无法调整")
    v = _arith(op, old)
    if not 0 <= v <= 1:
        raise PatchError(f"{op.target}: 调整后的权重 {v} 不在 0 到 1 之间")
    change = _changed(op, [old], [v])
    k = (1 - v) / (1 - old)
    data["weights"]["values"] = {c: (v if c == criterion else x * k) for c, x in norm.items()}
    return change


def _apply_one(data: dict[str, Any], op: PatchOp) -> Change:
    parts = op.target.split(".")
    head = parts[0]
    if head == "criteria":
        raise PatchError(zh.PATCH_ANCHOR)
    if head == "scores" and len(parts) == 3:
        row = data["scores"].get(parts[1])
        if row is None or parts[2] not in row:
            raise PatchError(f"目标不存在: {op.target}")
        cell = row[parts[2]]
        if cell["level"] is not None:
            criterion = next(c for c in data["criteria"] if c["id"] == parts[2])
            return _patch_level(cell, criterion["levels"], op)
        return _patch_quantity(cell, op)
    if head == "weights" and len(parts) == 2:
        if parts[1] not in data["weights"]["values"]:
            raise PatchError(f"目标不存在: {op.target}")
        return _patch_weight(data, parts[1], op)
    if head == "constraints" and len(parts) == 3 and parts[2] == "threshold":
        constraints = data["constraints"]
        index = parts[1]
        # isdigit() alone accepts characters such as "²" that int() rejects.
        if not (index.isascii() and index.isdigit()) or int(index) >= len(constraints):
            raise PatchError(f"目标不存在: {op.target}")
        _check_factor(op)
        c = constraints[int(index)]
        before = float(c["threshold"])
        c["threshold"] = _arith(op, before)
        return _changed(op, [before], [c["threshold"]])
    raise PatchError(f"不支持的目标: {op.target}")


def apply_patch(model: ChoiceModel, ops: list[PatchOp]) -> tuple[ChoiceModel, list[Change]]:
    """The model with the changes applied in order, and what each changed.

    A change that changes nothing, at the point where it is applied, is refused. The changes
    are checked as numbers only once the model they make is: what a change leaves may be no
    number a decision holds (too large, or no longer a number), and the model says where.
    """
    data = copy.deepcopy(model.model_dump())
    pending = [_apply_one(data, op) for op in ops]
    try:
        patched = ChoiceModel.model_validate(data)
    except ValidationError as exc:
        raise PatchError(zh.PATCH_INVALID, validation_issues(exc)) from exc
    return patched, [Change.model_validate(change.model_dump()) for change in pending]


def compare(
    model: ChoiceModel,
    ops: list[PatchOp],
    *,
    samples: int = 10_000,
    seed: int = 0,
    thresholds: Thresholds | None = None,
    analyses: bool = True,
) -> WhatIfResult:
    """Before and after the patch, with the same seed. See `solve_choice` for ``analyses``."""
    patched, changes = apply_patch(model, ops)
    before, after = (
        solve_choice(m, samples=samples, seed=seed, thresholds=thresholds, analyses=analyses)
        for m in (model, patched)
    )
    options = set(before.win_rates) | set(after.win_rates)
    delta = {
        o: float(after.win_rates.get(o, 0.0)) - float(before.win_rates.get(o, 0.0))
        for o in sorted(options)
    }
    return WhatIfResult(
        changes=changes,
        before=before,
        after=after,
        win_rate_delta=delta,
        winner_changed=before.verdict.winner != after.verdict.winner,
        level_changed=before.verdict.level != after.verdict.level,
    )
