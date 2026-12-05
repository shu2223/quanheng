"""An allocation decision that is still being filled in (design 5.8).

Numbers in `total`, category amounts/bounds/halves, and option amounts/values may be
missing while editing. Once complete, `to_model` builds and validates the full `AllocationModel`.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from quanheng._base import Model, Number
from quanheng.allocation import zh
from quanheng.allocation.model import (
    MAX_S,
    MAX_VALUE,
    MIN_S,
    MIN_VALUE,
    AllocationModel,
    ByOptionCategory,
    Id,
    _fail,
    check_allocation_rules,
    check_allocation_version,
    half_ratio,
)
from quanheng.errors import DraftIncompleteError
from quanheng.quantity import Source, UserInput, expand_shorthand
from quanheng.text import fmt_number
from quanheng.weights import WeightSpec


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


class DraftFlexibleCategory(Model):
    kind: Literal["flexible"] = "flexible"
    id: Id
    name: str
    lower: Number | None = None
    upper: Number | None = None
    half: DraftQuantity = Field(default_factory=lambda: DraftQuantity(value=DraftExact(value=None)))


class DraftFixedCategory(Model):
    kind: Literal["fixed"] = "fixed"
    id: Id
    name: str
    amount: DraftQuantity = Field(
        default_factory=lambda: DraftQuantity(value=DraftExact(value=None))
    )


DraftCategory = Annotated[
    DraftFlexibleCategory | DraftFixedCategory | ByOptionCategory, Field(discriminator="kind")
]


class DraftAllocationOption(Model):
    id: Id
    name: str
    note: str = ""
    amounts: dict[str, DraftQuantity] = Field(default_factory=dict)
    value: DraftQuantity = Field(
        default_factory=lambda: DraftQuantity(value=DraftExact(value=None))
    )


class DraftAllocationChoice(Model):
    id: Id
    name: str
    options: list[DraftAllocationOption]


class AllocationDraft(Model):
    kind: Literal["allocation"] = "allocation"
    schema_version: Literal[1]
    title: str
    description: str = ""
    unit: str = ""
    total: DraftQuantity = Field(
        default_factory=lambda: DraftQuantity(value=DraftExact(value=None))
    )
    categories: list[DraftCategory]
    choice: DraftAllocationChoice | None = None
    weights: WeightSpec

    @model_validator(mode="before")
    @classmethod
    def _version_first(cls, data: Any) -> Any:
        return check_allocation_version(data)

    def _draft_numbers(self) -> list[tuple[tuple[str, ...], DraftQuantity]]:
        out: list[tuple[tuple[str, ...], DraftQuantity]] = [(("total",), self.total)]
        for i, cat in enumerate(self.categories):
            if isinstance(cat, DraftFixedCategory):
                out.append((("categories", str(i), "amount"), cat.amount))
            elif isinstance(cat, DraftFlexibleCategory):
                out.append((("categories", str(i), "half"), cat.half))
        if self.choice is not None:
            for oi, opt in enumerate(self.choice.options):
                for cid, amt in opt.amounts.items():
                    out.append((("choice", "options", str(oi), "amounts", cid), amt))
                out.append((("choice", "options", str(oi), "value"), opt.value))
        return out

    @model_validator(mode="after")
    def _rules(self) -> "AllocationDraft":
        check_allocation_rules(
            total=None,
            categories=self.categories,
            choice=self.choice,
            weights=self.weights,
            quantities=[],
            require_complete_half=False,
        )
        # Additional partial-number rules on whatever numbers have been filled in so far.
        for loc, q in self._draft_numbers():
            if q.level is not None:
                raise _fail(loc, zh.LEVEL_NOT_ALLOWED)
        if any(x <= 0 for x in self.total.present_numbers()):
            raise _fail(
                ("total",),
                zh.TOTAL_NOT_POSITIVE.format(
                    text=", ".join(fmt_number(x) for x in self.total.present_numbers())
                ),
            )
        for i, cat in enumerate(self.categories):
            if isinstance(cat, DraftFixedCategory) and any(
                x < 0 for x in cat.amount.present_numbers()
            ):
                raise _fail(
                    ("categories", str(i), "amount"),
                    zh.AMOUNT_NEGATIVE.format(
                        text=", ".join(fmt_number(x) for x in cat.amount.present_numbers())
                    ),
                )
            if (
                isinstance(cat, DraftFlexibleCategory)
                and cat.lower is not None
                and cat.upper is not None
                and cat.lower >= 0
                and cat.lower < cat.upper
            ):
                for x in cat.half.present_numbers():
                    s = half_ratio(float(cat.lower), float(cat.upper), float(x))
                    if not (MIN_S <= s <= MAX_S):
                        raise _fail(
                            ("categories", str(i), "half"),
                            zh.HALF_OUT_OF_RANGE.format(text=fmt_number(x)),
                        )
        if self.choice is not None:
            for oi, opt in enumerate(self.choice.options):
                for cid, amt in opt.amounts.items():
                    if any(x < 0 for x in amt.present_numbers()):
                        raise _fail(
                            ("choice", "options", str(oi), "amounts", cid),
                            zh.AMOUNT_NEGATIVE.format(
                                text=", ".join(fmt_number(x) for x in amt.present_numbers())
                            ),
                        )
                for x in opt.value.present_numbers():
                    if not (MIN_VALUE <= x <= MAX_VALUE):
                        raise _fail(
                            ("choice", "options", str(oi), "value"),
                            zh.OPTION_VALUE_RANGE.format(text=fmt_number(x)),
                        )
        return self


def missing_inputs(draft: AllocationDraft) -> list[str]:
    """Every missing input in `draft`, named by its dotted target identifier."""
    missing: list[str] = []
    if not draft.total.is_filled:
        missing.append("total")
    by_opt_ids: list[str] = []
    for cat in draft.categories:
        if isinstance(cat, DraftFlexibleCategory):
            if cat.lower is None:
                missing.append(f"categories.{cat.id}.lower")
            if cat.upper is None:
                missing.append(f"categories.{cat.id}.upper")
            if not cat.half.is_filled:
                missing.append(f"categories.{cat.id}.half")
        elif isinstance(cat, DraftFixedCategory):
            if not cat.amount.is_filled:
                missing.append(f"categories.{cat.id}.amount")
        else:
            by_opt_ids.append(cat.id)
    if draft.choice is not None:
        for opt in draft.choice.options:
            for cid in by_opt_ids:
                amt = opt.amounts.get(cid)
                if amt is None or not amt.is_filled:
                    missing.append(f"options.{opt.id}.amounts.{cid}")
            if not opt.value.is_filled:
                missing.append(f"options.{opt.id}.value")
    return missing


def to_model(draft: AllocationDraft) -> AllocationModel:
    """Turn a completed draft into an `AllocationModel`; raise DraftIncompleteError on gaps."""
    gaps = missing_inputs(draft)
    if gaps:
        raise DraftIncompleteError(gaps)
    return AllocationModel.model_validate(draft.model_dump())
