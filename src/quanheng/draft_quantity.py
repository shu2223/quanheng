"""Shared draft quantity primitives for choice and allocation drafts."""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from quanheng._base import Model, Number
from quanheng.quantity import Source, UserInput, expand_shorthand


class DraftExact(Model):
    kind: Literal["exact"] = "exact"
    value: Number | None = None


class DraftRange(Model):
    kind: Literal["range"] = "range"
    low: Number | None = None
    high: Number | None = None


class DraftThreePoint(Model):
    kind: Literal["three_point"] = "three_point"
    low: Number | None = None
    mode: Number | None = None
    high: Number | None = None


class DraftQuantity(Model):
    """A quantity whose numeric slots may still be None while being filled in."""

    value: Annotated[DraftExact | DraftRange | DraftThreePoint, Field(discriminator="kind")]
    unit: str = ""
    source: Source = UserInput()
    confirmed: bool = False
    level: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _expand_shorthand(cls, data: Any) -> Any:
        return expand_shorthand(data)

    @property
    def is_filled(self) -> bool:
        v = self.value
        if isinstance(v, DraftExact):
            return v.value is not None
        if isinstance(v, DraftRange):
            return v.low is not None and v.high is not None
        return v.low is not None and v.mode is not None and v.high is not None

    def present_numbers(self) -> list[float]:
        v = self.value
        if isinstance(v, DraftExact):
            return [float(v.value)] if v.value is not None else []
        if isinstance(v, DraftRange):
            return [float(x) for x in (v.low, v.high) if x is not None]
        return [float(x) for x in (v.low, v.mode, v.high) if x is not None]
