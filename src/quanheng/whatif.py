import copy
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from quanheng import zh
from quanheng._base import Model
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult, Thresholds
from quanheng.choice.solve import solve_choice
from quanheng.errors import PatchError
from quanheng.io import validation_issues


class PatchOp(Model):
    """One change: a number to set, multiply by or add; or, for a cell that holds a level,
    the level to set it to."""

    target: str
    op: Literal["set", "scale", "shift"]
    value: float | None = None
    level: str | None = None

    @model_validator(mode="after")
    def _value_or_level(self) -> "PatchOp":
        if (self.value is None) == (self.level is None):
            raise ValueError(zh.PATCH_VALUE_OR_LEVEL)
        return self


class Change(Model):
    target: str
    before: list[float]
    after: list[float]
    # The levels, when the cell holds one: `before` and `after` are then their scores. Left
    # out of the output when empty, so comparisons without levels read as they always did.
    before_level: str | None = Field(default=None, exclude_if=lambda v: v is None)
    after_level: str | None = Field(default=None, exclude_if=lambda v: v is None)


class WhatIfResult(Model):
    changes: list[Change]
    before: ChoiceResult
    after: ChoiceResult
    win_rate_delta: dict[str, float]
    winner_changed: bool
    level_changed: bool


def _number(op: PatchOp) -> float:
    """The number of a change that is not about a level."""
    if op.value is None:
        raise PatchError(zh.PATCH_NOT_LEVEL_CELL.format(target=op.target, level=op.level))
    return op.value


def _arith(op: PatchOp, x: float) -> float:
    if op.op == "scale":
        return x * _number(op)
    if op.op == "shift":
        return x + _number(op)
    return _number(op)


def _plain(x: float) -> str:
    return f"{x:,.0f}" if x.is_integer() else f"{x:,}"


def _as_said(numbers: list[float]) -> str:
    """What a target holds, written as the explanation writes a value."""
    if len(numbers) == 1:
        return _plain(numbers[0])
    if len(numbers) == 2:
        return zh.RANGE_TEXT.format(low=_plain(numbers[0]), high=_plain(numbers[1]))
    low, mode, high = (_plain(x) for x in numbers)
    return zh.THREE_POINT_TEXT.format(low=low, mode=mode, high=high)


def _changed(op: PatchOp, before: list[float], after: list[float]) -> Change:
    """The change, unless it changes nothing: a comparison of a thing with itself is refused."""
    if before == after:
        raise PatchError(zh.PATCH_NO_CHANGE.format(target=op.target, now=_as_said(before)))
    return Change.model_construct(target=op.target, before=before, after=after)


def _numbers(value: dict[str, Any]) -> list[float]:
    kind = value["kind"]
    if kind == "exact":
        return [float(value["value"])]
    if kind == "range":
        return [float(value["low"]), float(value["high"])]
    return [float(value["low"]), float(value["mode"]), float(value["high"])]


def _check_factor(op: PatchOp) -> None:
    if op.op == "scale" and not _number(op) > 0:
        raise PatchError(f"{op.target}: scale 的系数必须大于 0")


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


def _patch_quantity(q: dict[str, Any], op: PatchOp) -> Change:
    _check_factor(op)
    before = _numbers(q["value"])
    if op.op == "set":
        q["value"] = {"kind": "exact", "value": _number(op)}
        q["source"] = {"type": "user_input"}
    else:
        for key in ("value", "low", "mode", "high"):
            if key in q["value"]:
                q["value"][key] = _arith(op, q["value"][key])
    return _changed(op, before, _numbers(q["value"]))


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
