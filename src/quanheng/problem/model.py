"""The structure of a problem file, version 1.0: types, required fields, fixed values.

Nothing here judges content. Formats, lengths, counts and ranges are content rules with rule
ids of their own (`quanheng.problem.content`), so every finding can name the rule it breaks.
The one constraint kept here, "exactly two" for a dependency, is the type of that field.
"""

import types
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field

from quanheng._base import Model
from quanheng.problem import limits


class _Part(Model):
    # A number too large for a float is read as infinity. That is a number as far as structure
    # goes; rule P501 rejects it, so no problem file that passes the checker holds one.
    model_config = ConfigDict(allow_inf_nan=True)


class Scope(_Part):
    applies_to: list[str]
    not_for: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class Authoring(_Part):
    author: str
    created: str


class Source(_Part):
    id: str
    title: str
    url: str | None = None
    publisher: str = ""
    accessed: str


class Options(_Part):
    noun: str
    guidance: str


class Quote(_Part):
    source: str
    text: str


class Basis(_Part):
    reason: str
    quotes: list[Quote] = Field(default_factory=list)


class Anchor(_Part):
    value: float
    basis: Basis


class Typical(_Part):
    low: float
    high: float
    basis: Basis


class NumberInput(_Part):
    type: Literal["number"]
    unit: str = ""
    bad: Anchor
    good: Anchor
    typical: Typical | None = None
    usually_uncertain: bool = False


class Level(_Part):
    id: str
    label: str
    description: str = ""


class LevelsInput(_Part):
    type: Literal["levels"]
    levels: list[Level]


class Criterion(_Part):
    id: str
    name: str
    definition: str
    why: str
    how_to_get: str
    input: Annotated[NumberInput | LevelsInput, Field(discriminator="type")]


class Constraint(_Part):
    criterion: str
    op: Literal["<=", ">="]
    prompt: str
    reason: str


class Dependency(_Part):
    criteria: Annotated[
        list[str],
        Field(min_length=limits.DEPENDENCY_SIZE, max_length=limits.DEPENDENCY_SIZE),
    ]
    note: str


class Excluded(_Part):
    name: str
    reason: str


class ProblemFile(_Part):
    kind: Literal["problem"]
    spec_version: Literal["1.0"]
    model: Literal["choice"]
    id: str
    version: int
    language: Literal["zh-CN"]
    title: str
    summary: str
    scope: Scope
    authoring: Authoring
    sources: list[Source] = Field(default_factory=list)
    options: Options
    criteria: list[Criterion]
    constraints: list[Constraint] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    excluded: list[Excluded] = Field(default_factory=list)


# Every class of the structure, in the order the specification describes them.
CLASSES: tuple[type[Model], ...] = (
    ProblemFile,
    Scope,
    Authoring,
    Source,
    Options,
    Criterion,
    NumberInput,
    Anchor,
    Typical,
    Basis,
    Quote,
    LevelsInput,
    Level,
    Constraint,
    Dependency,
    Excluded,
)

ShapeKind = Literal["string", "integer", "number", "boolean", "fixed", "list", "object", "union"]
_SCALARS: dict[Any, ShapeKind] = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
}


@dataclass(frozen=True)
class Shape:
    """What a field holds, read off its annotation."""

    kind: ShapeKind
    values: tuple[str, ...] = ()  # fixed: the values allowed
    item: "Shape | None" = None  # list: what each item is
    model: type[Model] | None = None  # object: its class
    members: tuple[tuple[str, type[Model]], ...] = ()  # union: the value of `type` -> class


def shape_of(annotation: Any) -> Shape:
    origin = get_origin(annotation)
    if origin is Annotated:
        return shape_of(get_args(annotation)[0])
    if origin is Union or origin is types.UnionType:
        options = [arg for arg in get_args(annotation) if arg is not type(None)]
        if len(options) == 1:
            return shape_of(options[0])
        return Shape(
            kind="union",
            members=tuple((field_shape(option, "type").values[0], option) for option in options),
        )
    if origin is list:
        return Shape(kind="list", item=shape_of(get_args(annotation)[0]))
    if origin is Literal:
        return Shape(kind="fixed", values=tuple(get_args(annotation)))
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return Shape(kind="object", model=annotation)  # type: ignore[arg-type]
    return Shape(kind=_SCALARS[annotation])


def field_shape(cls: type[BaseModel], name: str) -> Shape:
    return shape_of(cls.model_fields[name].annotation)
