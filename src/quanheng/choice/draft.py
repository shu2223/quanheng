"""A decision that is still being filled in.

A draft has the shape of a decision file. The only difference: the numbers of a cell and the
threshold of a constraint may be missing. Everything else is checked as in a decision, so a
draft that is filled in completely is a decision. This is the form the interface saves while
the user works, and what `quanheng.problem.instantiate` builds from a problem file.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from quanheng._base import Model
from quanheng.choice.model import (
    ChoiceModel,
    Criterion,
    Dependency,
    Option,
    ProblemRef,
    check_structure,
    upgrade,
)
from quanheng.errors import DraftIncompleteError
from quanheng.quantity import Source, UserInput, expand_shorthand
from quanheng.weights import WeightSpec


class DraftExact(Model):
    kind: Literal["exact"] = "exact"
    value: float | None = None


class DraftRange(Model):
    kind: Literal["range"] = "range"
    low: float | None = None
    high: float | None = None


class DraftThreePoint(Model):
    kind: Literal["three_point"] = "three_point"
    low: float | None = None
    mode: float | None = None
    high: float | None = None


class DraftQuantity(Model):
    """A cell whose numbers may be missing. Their order is checked once it becomes a decision."""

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


class DraftConstraint(Model):
    criterion: str
    op: Literal["<=", ">="]
    threshold: float | None = None


class _DraftCell:
    """A `DraftQuantity` as the structure check reads it.

    While the cell is not filled in, its level is not judged: nothing can disagree yet.
    """

    def __init__(self, quantity: DraftQuantity) -> None:
        self._quantity = quantity

    @property
    def level(self) -> str | None:
        return self._quantity.level if self._quantity.is_filled else None

    @property
    def is_typed_in(self) -> bool:
        return self._quantity.source.type == "user_input"

    @property
    def exact(self) -> float | None:
        value = self._quantity.value
        return value.value if isinstance(value, DraftExact) else None


class DecisionDraft(Model):
    kind: Literal["choice"] = "choice"
    schema_version: Literal[2]
    title: str
    description: str = ""
    problem: ProblemRef | None = None
    options: list[Option]
    criteria: list[Criterion]
    constraints: list[DraftConstraint] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    scores: dict[str, dict[str, DraftQuantity]]  # option id -> criterion id -> value
    weights: WeightSpec

    @model_validator(mode="before")
    @classmethod
    def _upgrade(cls, data: Any) -> Any:
        return upgrade(data)

    @model_validator(mode="after")
    def _check_structure(self) -> "DecisionDraft":
        check_structure(
            problem=self.problem,
            options=self.options,
            criteria=self.criteria,
            constraints=[k.criterion for k in self.constraints],
            dependencies=self.dependencies,
            scores={
                oid: {cid: _DraftCell(q) for cid, q in row.items()}
                for oid, row in self.scores.items()
            },
            weights=self.weights,
        )
        return self


def missing(draft: DecisionDraft) -> list[str]:
    """Where the draft still has a gap: cells in the order of the table, then thresholds."""
    gaps = [
        f"scores.{o.id}.{c.id}"
        for o in draft.options
        for c in draft.criteria
        if not draft.scores[o.id][c.id].is_filled
    ]
    gaps += [
        f"constraints.{i}.threshold"
        for i, constraint in enumerate(draft.constraints)
        if constraint.threshold is None
    ]
    return gaps


def to_model(draft: DecisionDraft) -> ChoiceModel:
    """The decision this draft has become.

    Raises `DraftIncompleteError`, naming every gap, while something is missing. A draft with
    no gap whose content is not a valid decision (a range written backwards, say) raises
    pydantic's `ValidationError`, as loading such a decision file would.
    """
    gaps = missing(draft)
    if gaps:
        raise DraftIncompleteError(gaps)
    return ChoiceModel.model_validate(draft.model_dump())
