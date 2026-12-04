"""Changing one number of a model: the part of a what-if every kind of model shares.

A change sets a number, multiplies it or adds to it. What a model's targets are, and how a
changed model is checked again, is for the model's own what-if to say.
"""

from typing import Any, Literal

from pydantic import Field, model_validator

from quanheng import zh
from quanheng._base import Model
from quanheng.errors import PatchError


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


def patch_number(op: PatchOp) -> float:
    """The number of a change that is not about a level."""
    if op.value is None:
        raise PatchError(zh.PATCH_NOT_LEVEL_CELL.format(target=op.target, level=op.level))
    return op.value


def patch_arith(op: PatchOp, x: float) -> float:
    if op.op == "scale":
        return x * patch_number(op)
    if op.op == "shift":
        return x + patch_number(op)
    return patch_number(op)


def plain_number(x: float) -> str:
    """A number in full, with separators."""
    return f"{x:,.0f}" if x.is_integer() else f"{x:,}"


def as_said(numbers: list[float]) -> str:
    """What a target holds, written as the explanation writes a value."""
    if len(numbers) == 1:
        return plain_number(numbers[0])
    if len(numbers) == 2:
        return zh.RANGE_TEXT.format(low=plain_number(numbers[0]), high=plain_number(numbers[1]))
    low, mode, high = (plain_number(x) for x in numbers)
    return zh.THREE_POINT_TEXT.format(low=low, mode=mode, high=high)


def require_changed(op: PatchOp, before: list[float], after: list[float]) -> Change:
    """The change, unless it changes nothing: a comparison of a thing with itself is refused."""
    if before == after:
        raise PatchError(zh.PATCH_NO_CHANGE.format(target=op.target, now=as_said(before)))
    return Change.model_construct(target=op.target, before=before, after=after)


def quantity_numbers(value: dict[str, Any]) -> list[float]:
    kind = value["kind"]
    if kind == "exact":
        return [float(value["value"])]
    if kind == "range":
        return [float(value["low"]), float(value["high"])]
    return [float(value["low"]), float(value["mode"]), float(value["high"])]


def check_factor(op: PatchOp) -> None:
    if op.op == "scale" and not patch_number(op) > 0:
        raise PatchError(f"{op.target}: scale 的系数必须大于 0")


def patch_quantity(q: dict[str, Any], op: PatchOp) -> Change:
    check_factor(op)
    before = quantity_numbers(q["value"])
    if op.op == "set":
        q["value"] = {"kind": "exact", "value": patch_number(op)}
        q["source"] = {"type": "user_input"}
    else:
        for key in ("value", "low", "mode", "high"):
            if key in q["value"]:
                q["value"][key] = patch_arith(op, q["value"][key])
    return require_changed(op, before, quantity_numbers(q["value"]))
