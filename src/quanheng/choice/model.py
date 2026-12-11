"""The decision file, version 2.

Version 2 adds what a decision built from a problem file has to carry: where each reference
value and each order of levels came from and whether the user confirmed it, the levels of a
criterion that is chosen rather than measured, the level a cell holds, and a reference to the
problem file. Version 1 files are still read: they are upgraded on load, and mean what they
always meant (every reference value is the user's own).

A mark that is missing is never read as "confirmed": a version 2 file without one is invalid.
"""

import itertools
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Literal, Protocol

from pydantic import Field, StringConstraints, model_validator

from quanheng import zh
from quanheng._base import Model, Number
from quanheng.quantity import Exact, Quantity
from quanheng.weights import WeightSpec

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]

SCHEMA_VERSION: Literal[2] = 2
LEVEL_BAD, LEVEL_GOOD = 0.0, 10.0  # the scale of a criterion with levels
MIN_LEVELS, MAX_LEVELS = 2, 7
# A decision this large would need memory and time out of all proportion to a decision.
MAX_OPTIONS, MAX_CRITERIA = 50, 20

State = Literal["unconfirmed", "confirmed", "changed"]


class ByUser(Model):
    """The value is the user's own."""

    origin: Literal["user"]


class QuoteSource(Model):
    title: str
    url: str | None = None
    publisher: str = ""
    accessed: str


class BasisQuote(Model):
    text: str
    source: QuoteSource


class BasisSnapshot(Model):
    """Why the problem file suggested a value, copied so the decision stands on its own."""

    reason: str
    quotes: list[BasisQuote] = Field(default_factory=list)


class SuggestedAnchor(Model):
    """A reference value a problem file suggested; `suggested` stays after the user changes it."""

    origin: Literal["problem"]
    suggested: Number
    basis: BasisSnapshot
    state: State


class SuggestedOrder(Model):
    """An order of levels, worst first, that a problem file suggested."""

    origin: Literal["problem"]
    suggested: list[str]
    state: State


AnchorOrigin = Annotated[ByUser | SuggestedAnchor, Field(discriminator="origin")]
OrderOrigin = Annotated[ByUser | SuggestedOrder, Field(discriminator="origin")]


class AnchorOrigins(Model):
    """Where the two reference values of a number criterion came from."""

    bad: AnchorOrigin
    good: AnchorOrigin


class Level(Model):
    id: Id
    label: str
    score: float


class ProblemRef(Model):
    """The problem file a decision was built from. A reference only: the file may be gone."""

    id: str
    version: int
    hash: str
    title: str


class Dependency(Model):
    """Two criteria that are not independent. Shown with the assumptions; changes no number."""

    criteria: Annotated[list[str], Field(min_length=2, max_length=2)]
    note: str


class Option(Model):
    id: Id
    name: str
    note: str = ""


def _plain(x: float) -> str:
    return str(int(x)) if x.is_integer() else str(x)


class Criterion(Model):
    id: Id
    name: str
    unit: str = ""
    bad: Number
    good: Number
    cap_at_good: bool = False
    from_problem: str | None = None  # this criterion's id in the problem file
    anchors: AnchorOrigins | None = None  # a number criterion has these and no levels
    levels: list[Level] | None = None  # a levels criterion has these, worst first
    level_order: OrderOrigin | None = None

    @model_validator(mode="after")
    def _check_origins(self) -> "Criterion":
        if self.levels is None:
            self._check_number()
        else:
            self._check_levels(self.levels)
        return self

    def _check_number(self) -> None:
        if self.level_order is not None:
            raise ValueError(zh.LEVEL_ORDER_ON_NUMBER)
        if self.anchors is None:
            raise ValueError(zh.ANCHORS_MISSING)
        sides = (("bad", self.bad, self.anchors.bad), ("good", self.good, self.anchors.good))
        for side, value, origin in sides:
            if isinstance(origin, ByUser) or origin.state == "changed":
                continue
            if value != origin.suggested:
                raise ValueError(
                    zh.ANCHOR_NOT_SUGGESTED.format(
                        side=side,
                        value=_plain(value),
                        suggested=_plain(origin.suggested),
                        state=origin.state,
                    )
                )

    def _check_levels(self, levels: list[Level]) -> None:
        if self.anchors is not None:
            raise ValueError(zh.ANCHORS_ON_LEVELS)
        if self.level_order is None:
            raise ValueError(zh.LEVEL_ORDER_MISSING)
        if self.bad != LEVEL_BAD or self.good != LEVEL_GOOD:
            raise ValueError(zh.LEVELS_SCALE.format(bad=_plain(LEVEL_BAD), good=_plain(LEVEL_GOOD)))
        if not MIN_LEVELS <= len(levels) <= MAX_LEVELS:
            raise ValueError(
                zh.LEVELS_COUNT.format(low=MIN_LEVELS, high=MAX_LEVELS, count=len(levels))
            )
        ids = [level.id for level in levels]
        for i, level_id in enumerate(ids):
            if level_id in ids[:i]:
                raise ValueError(zh.LEVEL_ID_DUPLICATE.format(level=level_id))
        if levels[0].score != LEVEL_BAD:
            raise ValueError(
                zh.LEVEL_FIRST_SCORE.format(bad=_plain(LEVEL_BAD), value=_plain(levels[0].score))
            )
        if levels[-1].score != LEVEL_GOOD:
            raise ValueError(
                zh.LEVEL_LAST_SCORE.format(good=_plain(LEVEL_GOOD), value=_plain(levels[-1].score))
            )
        for previous, level in itertools.pairwise(levels):
            if level.score < previous.score:
                raise ValueError(
                    zh.LEVEL_SCORES_DESCEND.format(
                        level=level.id, value=_plain(level.score), previous=_plain(previous.score)
                    )
                )
        order = self.level_order
        if (
            isinstance(order, SuggestedOrder)
            and order.state != "changed"
            and ids != order.suggested
        ):
            raise ValueError(
                zh.ORDER_NOT_SUGGESTED.format(
                    value="、".join(ids), suggested="、".join(order.suggested), state=order.state
                )
            )

    def level(self, level_id: str) -> Level | None:
        return next((x for x in self.levels or [] if x.id == level_id), None)


class Constraint(Model):
    criterion: str
    op: Literal["<=", ">="]
    threshold: Number


_BY_USER: dict[str, Any] = {"origin": "user"}
_V2_TOP = ("problem", "dependencies")
_V2_CRITERION = ("from_problem", "anchors", "levels", "level_order")


def _version_2_field(data: dict[str, Any]) -> str | None:
    """Where a version 1 file holds a field that only version 2 has, if it does."""
    for key in _V2_TOP:
        if key in data:
            return key
    criteria = data.get("criteria")
    for i, criterion in enumerate(criteria if isinstance(criteria, list) else []):
        for key in _V2_CRITERION:
            if isinstance(criterion, dict) and key in criterion:
                return f"criteria.{i}.{key}"
    scores = data.get("scores")
    for option, row in (scores if isinstance(scores, dict) else {}).items():
        for criterion_id, cell in (row if isinstance(row, dict) else {}).items():
            if isinstance(cell, dict) and "level" in cell:
                return f"scores.{option}.{criterion_id}.level"
    weights = data.get("weights")
    if isinstance(weights, dict) and "set_by_user" in weights:
        return "weights.set_by_user"
    return None


def upgrade(data: Any) -> Any:
    """Turn the content of a version 1 file into version 2; anything else passes through.

    A file that does not say its version is version 1, as it always was. In version 1 every
    reference value was the user's own, so that is the mark each one gets. A version 1 file
    holding a version 2 field is refused: otherwise deleting the version number would be a
    way to make a mark that waits for confirmation disappear.
    """
    if not isinstance(data, dict):
        return data
    version = data.get("schema_version", 1)
    if isinstance(version, bool) or not isinstance(version, int):
        return data  # the field's own validation reports it
    if version > SCHEMA_VERSION:
        raise ValueError(zh.SCHEMA_TOO_NEW.format(found=version, known=SCHEMA_VERSION))
    if version != 1:
        return data
    place = _version_2_field(data)
    if place is not None:
        raise ValueError(zh.V1_HAS_V2_FIELD.format(place=place))
    upgraded = {**data, "schema_version": SCHEMA_VERSION}
    criteria = data.get("criteria")
    if isinstance(criteria, list):
        upgraded["criteria"] = [
            {**c, "anchors": {"bad": dict(_BY_USER), "good": dict(_BY_USER)}}
            if isinstance(c, dict)
            else c
            for c in criteria
        ]
    return upgraded


def _is_settled(origin: ByUser | SuggestedAnchor | SuggestedOrder | None) -> bool:
    """Whether a mark says the value is the user's own, or confirmed or changed by the user."""
    if isinstance(origin, ByUser):
        return True
    if isinstance(origin, SuggestedAnchor | SuggestedOrder):
        return origin.state in ("confirmed", "changed")
    return False


class Cell(Protocol):
    """What the structure check reads of a score cell: of a decision, or of a draft."""

    @property
    def level(self) -> str | None: ...

    @property
    def is_typed_in(self) -> bool: ...

    @property
    def exact(self) -> float | None:
        """The value when it is one known number, else None."""


def check_structure(
    *,
    problem: ProblemRef | None,
    options: Sequence[Option],
    criteria: Sequence[Criterion],
    constraints: Sequence[str],
    dependencies: Sequence[Dependency],
    scores: Mapping[str, Mapping[str, Cell]],
    weights: WeightSpec,
) -> None:
    """The rules that span fields; `constraints` is the criterion each constraint names."""
    if len(options) < 2:
        raise ValueError("options 至少需要 2 个候选")
    if len(options) > MAX_OPTIONS:
        raise ValueError(zh.TOO_MANY_OPTIONS.format(limit=MAX_OPTIONS))
    if not criteria:
        raise ValueError("criteria 至少需要 1 条准则")
    if len(criteria) > MAX_CRITERIA:
        raise ValueError(zh.TOO_MANY_CRITERIA.format(limit=MAX_CRITERIA))
    option_ids = [o.id for o in options]
    criterion_ids = [c.id for c in criteria]
    for ids, place in ((option_ids, "options"), (criterion_ids, "criteria")):
        for i, x in enumerate(ids):
            if x in ids[:i]:
                raise ValueError(f"{place} 中 id {x} 重复")
    for i, c in enumerate(criteria):
        if c.bad == c.good:
            raise ValueError(f"criteria.{i} 的 bad 和 good 不能相等")
    for oid in option_ids:
        if oid not in scores:
            raise ValueError(f"scores 缺少候选 {oid}")
    for oid in scores:
        if oid not in option_ids:
            raise ValueError(f"scores 多出候选 {oid}")
    for oid in option_ids:
        row = scores[oid]
        for cid in criterion_ids:
            if cid not in row:
                raise ValueError(f"scores.{oid} 缺少准则 {cid}")
        for cid in row:
            if cid not in criterion_ids:
                raise ValueError(f"scores.{oid} 多出准则 {cid}")
    by_id = {c.id: c for c in criteria}
    for i, criterion_id in enumerate(constraints):
        if criterion_id not in by_id:
            raise ValueError(f"constraints.{i} 引用了不存在的准则 {criterion_id}")
        if by_id[criterion_id].levels is not None:
            raise ValueError(zh.CONSTRAINT_ON_LEVELS.format(index=i, criterion=criterion_id))
    for cid in criterion_ids:
        if cid not in weights.values:
            raise ValueError(f"weights.values 缺少准则 {cid}")
    for cid in weights.values:
        if cid not in criterion_ids:
            raise ValueError(f"weights.values 多出准则 {cid}")
    for oid in option_ids:
        for c in criteria:
            _check_level_cell(f"scores.{oid}.{c.id}", c, scores[oid][c.id])
    for i, c in enumerate(criteria):
        if c.from_problem is not None and problem is None:
            raise ValueError(zh.FROM_PROBLEM_WITHOUT_PROBLEM.format(index=i))
    for i, dependency in enumerate(dependencies):
        for criterion_id in dependency.criteria:
            if criterion_id not in by_id:
                raise ValueError(zh.DEPENDENCY_UNKNOWN.format(index=i, criterion=criterion_id))
        if dependency.criteria[0] == dependency.criteria[1]:
            raise ValueError(zh.DEPENDENCY_SAME.format(index=i))


def _check_level_cell(place: str, criterion: Criterion, cell: Cell) -> None:
    """A cell that names a level holds exactly that level's score, typed in by the user."""
    if cell.level is None:
        return
    if criterion.levels is None:
        raise ValueError(
            zh.CELL_LEVEL_NOT_LEVELS.format(place=place, level=cell.level, criterion=criterion.id)
        )
    level = criterion.level(cell.level)
    if level is None:
        raise ValueError(
            zh.CELL_LEVEL_UNKNOWN.format(place=place, level=cell.level, criterion=criterion.id)
        )
    if not cell.is_typed_in:
        raise ValueError(zh.CELL_LEVEL_SOURCE.format(place=place, level=cell.level))
    if cell.exact is None:
        raise ValueError(zh.CELL_LEVEL_NOT_EXACT.format(place=place, level=cell.level))
    if cell.exact != level.score:
        raise ValueError(
            zh.CELL_LEVEL_SCORE.format(
                place=place, level=cell.level, score=_plain(level.score), value=_plain(cell.exact)
            )
        )


class _ModelCell:
    """A `Quantity` as the structure check reads it."""

    def __init__(self, quantity: Quantity) -> None:
        self._quantity = quantity

    @property
    def level(self) -> str | None:
        return self._quantity.level

    @property
    def is_typed_in(self) -> bool:
        return self._quantity.source.type == "user_input"

    @property
    def exact(self) -> float | None:
        value = self._quantity.value
        return value.value if isinstance(value, Exact) else None


class ChoiceModel(Model):
    kind: Literal["choice"] = "choice"
    # No default: a file that leaves it out is version 1 (see `upgrade`), and code that
    # builds a model has to say which version it means.
    schema_version: Literal[2]
    title: str
    description: str = ""
    problem: ProblemRef | None = None
    options: list[Option]
    criteria: list[Criterion]
    constraints: list[Constraint] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    scores: dict[str, dict[str, Quantity]]  # option id -> criterion id -> value
    weights: WeightSpec

    @model_validator(mode="before")
    @classmethod
    def _upgrade(cls, data: Any) -> Any:
        return upgrade(data)

    @model_validator(mode="after")
    def _check_structure(self) -> "ChoiceModel":
        check_structure(
            problem=self.problem,
            options=self.options,
            criteria=self.criteria,
            constraints=[k.criterion for k in self.constraints],
            dependencies=self.dependencies,
            scores={
                oid: {cid: _ModelCell(q) for cid, q in row.items()}
                for oid, row in self.scores.items()
            },
            weights=self.weights,
        )
        return self

    def unconfirmed_inputs(self) -> list[str]:
        """What still waits for the user's confirmation; the engine computes only when empty.

        First what a problem file suggested, criterion by criterion: the reference values and
        the order of levels. Then the cells whose value was imported from an external file.

        This does not rely on the model having been validated. A mark that is not there, as
        code can leave it with `model_copy`, or a state it does not know, counts as waiting.
        """
        waiting: list[str] = []
        for c in self.criteria:
            if c.levels is None:
                marks = c.anchors
                for side in ("bad", "good"):
                    if not _is_settled(getattr(marks, side) if marks is not None else None):
                        waiting.append(f"criteria.{c.id}.{side}")
            elif not _is_settled(c.level_order):
                waiting.append(f"criteria.{c.id}.level_order")
        waiting += [
            f"scores.{o.id}.{c.id}"
            for o in self.options
            for c in self.criteria
            if self.scores[o.id][c.id].needs_confirmation
        ]
        return waiting
