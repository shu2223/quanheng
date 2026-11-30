"""Request and response bodies of the HTTP interface."""

from typing import Annotated, Any

from pydantic import Field

from quanheng._base import Model
from quanheng.choice.evaluate import MAX_SAMPLES, MIN_SAMPLES
from quanheng.choice.explain import ChoiceExplanation, WhatIfExplanation
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult
from quanheng.weights import PairwiseJudgment
from quanheng.whatif import PatchOp, WhatIfResult

Samples = Annotated[int, Field(ge=MIN_SAMPLES, le=MAX_SAMPLES)]
Seed = Annotated[int, Field(ge=0)]


class Issue(Model):
    loc: str  # e.g. "scores.a.rent.value.range"; empty for whole-model problems
    message: str


class ApiError(Model):
    code: str  # "forbidden" | "not_found" | "too_large" | "invalid" | "unconfirmed" | "patch"
    message: str
    issues: list[Issue] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)  # unconfirmed inputs, e.g. "scores.b.rent"


class SolveRequest(Model):
    model: ChoiceModel
    samples: Samples = 10_000
    seed: Seed = 0


class SolveResponse(Model):
    result: ChoiceResult
    explanation: ChoiceExplanation


class WhatIfRequest(Model):
    model: ChoiceModel
    ops: Annotated[list[PatchOp], Field(min_length=1)]
    samples: Samples = 10_000
    seed: Seed = 0


class WhatIfResponse(Model):
    result: WhatIfResult
    explanation: WhatIfExplanation


class PairwiseRequest(Model):
    criteria: list[str]
    judgments: list[PairwiseJudgment]


class Anchors(Model):
    bad: float
    good: float


class RescaleRequest(Model):
    values: dict[str, float]
    criterion: str
    old: Anchors
    new: Anchors


class RescaleResponse(Model):
    values: dict[str, float]


class ValidateResponse(Model):
    valid: bool
    issues: list[Issue]


class DraftBody(Model):
    """A decision as the interface holds it: possibly unfinished, so not validated here."""

    model: dict[str, Any]


class DecisionSummary(Model):
    id: str
    title: str
    updated_at: str  # ISO 8601, UTC
    valid: bool


class Decision(Model):
    id: str
    updated_at: str
    model: dict[str, Any]
    valid: bool
    issues: list[Issue]


class Health(Model):
    version: str
