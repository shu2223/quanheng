"""Request and response bodies of the HTTP interface."""

from typing import Annotated, Any, Literal

from pydantic import Field

from quanheng._base import Model, Number
from quanheng.allocation.explain import AllocationExplanation, AllocationWhatIfExplanation
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.result import AllocationResult
from quanheng.allocation.whatif import AllocationWhatIfResult
from quanheng.choice.explain import ChoiceExplanation, WhatIfExplanation
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult
from quanheng.llm.explain import Segment
from quanheng.llm.fill import FoundCell, SubmittedCell
from quanheng.llm.settings import SettingsSource
from quanheng.llm.translate import Translated
from quanheng.problem import limits
from quanheng.problem.model import ProblemFile
from quanheng.problem.reuse import Carried
from quanheng.problem.rules import Finding
from quanheng.robustness import MAX_SAMPLES, MIN_SAMPLES
from quanheng.timing.explain import TimingExplanation, TimingWhatIfExplanation
from quanheng.timing.model import TimingModel
from quanheng.timing.result import TimingResult
from quanheng.timing.whatif import TimingWhatIfResult
from quanheng.weights import PairwiseJudgment
from quanheng.whatif import PatchOp, WhatIfResult

Samples = Annotated[int, Field(ge=MIN_SAMPLES, le=MAX_SAMPLES)]
Seed = Annotated[int, Field(ge=0)]
# What a saved decision is: the file's own `kind`; a file that says none is a choice.
DecisionKind = Literal["choice", "timing", "allocation"]


class Issue(Model):
    loc: str  # e.g. "scores.a.rent.value.range"; empty for whole-model problems
    message: str
    code: str = ""  # machine-readable rule/error code (e.g. "missing", "value_error", "scale")


class ApiError(Model):
    # "forbidden" | "not_found" | "too_large" | "invalid" | "unconfirmed" | "patch"
    # | "problem_invalid" | "storage" | "carry_over_changed" | "unreadable"
    # | "method_not_allowed" | "llm_not_configured" | "llm_env_managed"
    # | "llm_unreachable" | "llm_refused" | "llm_bad_answer" | "llm_output_rejected"
    code: str
    message: str
    issues: list[Issue] = Field(default_factory=list)
    # What waits for confirmation, e.g. "criteria.rent.bad" or "scores.b.rent".
    targets: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)  # why a problem file was refused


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


class TimingSolveRequest(Model):
    model: TimingModel
    samples: Samples = 10_000
    seed: Seed = 0


class TimingSolveResponse(Model):
    result: TimingResult
    explanation: TimingExplanation


class TimingWhatIfRequest(Model):
    model: TimingModel
    ops: Annotated[list[PatchOp], Field(min_length=1)]
    samples: Samples = 10_000
    seed: Seed = 0


class TimingWhatIfResponse(Model):
    result: TimingWhatIfResult
    explanation: TimingWhatIfExplanation


class AllocationSolveRequest(Model):
    model: AllocationModel
    samples: Samples = 10_000
    seed: Seed = 0


class AllocationSolveResponse(Model):
    result: AllocationResult
    explanation: AllocationExplanation


class AllocationWhatIfRequest(Model):
    model: AllocationModel
    ops: Annotated[list[PatchOp], Field(min_length=1)]
    samples: Samples = 10_000
    seed: Seed = 0


class AllocationWhatIfResponse(Model):
    result: AllocationWhatIfResult
    explanation: AllocationWhatIfExplanation


class PairwiseRequest(Model):
    criteria: list[str]
    judgments: list[PairwiseJudgment]


class Anchors(Model):
    bad: Number
    good: Number


class RescaleRequest(Model):
    values: dict[str, Number]
    criterion: str
    old: Anchors
    new: Anchors


class RescaleResponse(Model):
    values: dict[str, float]


class ValidateResponse(Model):
    valid: bool
    issues: list[Issue]
    missing: list[str] = Field(default_factory=list)


class DraftBody(Model):
    """A decision as the interface holds it: possibly unfinished, so not validated here."""

    model: dict[str, Any]


class DecisionSummary(Model):
    id: str
    kind: DecisionKind
    # What the file says, mis-encoded characters shown as U+FFFD; such a file is not valid.
    title: str
    updated_at: str  # ISO 8601, UTC
    valid: bool
    # The problem file it was made from, as the decision's own reference names it. None when
    # it names none, and each of the two when that part of the reference is not what it
    # should be (a file edited by hand may hold anything).
    problem_title: str | None
    problem_version: int | None


class Decision(Model):
    id: str
    kind: DecisionKind
    updated_at: str
    model: dict[str, Any]
    valid: bool
    issues: list[Issue]


class Health(Model):
    version: str


class ProblemCheck(Model):
    """What the checker says about a text; nothing is saved."""

    ok: bool  # no error; says nothing about whether the content is right
    title: str | None  # the problem's title, when the file complies
    findings: list[Finding]  # no more than the interface can show; `total` counts them all
    total: int
    text: str  # the report as `quanheng problem check` prints it, for pasting to an author
    # The checker's closing sentence, the last of `text`: what it makes of the file as a whole,
    # counting every finding, however many are shown.
    summary: str


class ProblemSummary(Model):
    hash: str
    id: str
    version: int
    title: str
    author: str
    created: str  # the date the file says it was written
    earliest_accessed: str | None  # the oldest date a source was looked up; None without sources
    imported_at: str  # ISO 8601, UTC
    warnings: int
    decisions: int  # how many saved decisions were made from it
    same_version_other: bool  # another problem here has this id and version, and other content


class ProblemImported(Model):
    problem: ProblemSummary
    warnings: list[Finding]
    already: bool  # this content was in the library before


class CarrySource(Model):
    """The saved decision a new one can carry over from: the last complete one of the problem."""

    id: str
    title: str
    updated_at: str  # ISO 8601, UTC
    options: list[str]  # the names of its candidates: decisions of one problem share a title
    problem_version: int  # the version of the problem file it was made from
    same_file: bool  # made from this very file, not from another file of the same `id`
    # Whether the file it was made from can be compared with this one: it is this file, or
    # it is still in the library. Otherwise nothing of a criterion can be carried over.
    file_at_hand: bool
    # What carrying over from it would do, item by item: the list a new decision made with
    # `carry_over` gives as `DecisionFromProblem.carried`, made by the same function.
    carried: list[Carried]


class ProblemDetail(Model):
    summary: ProblemSummary
    problem: ProblemFile
    warnings: list[Finding]
    decisions: list[DecisionSummary]
    carry_over: CarrySource | None  # None: no decision of this problem is filled in whole


class CarryFrom(Model):
    """The saved decision the user agreed to carry over from, as it was named to them."""

    id: str
    updated_at: str  # as `CarrySource.updated_at` gave it: the decision as it stood then


class FilledFromText(Model):
    """Candidate cell values extracted from text, submitted for server-side recheck (F7)."""

    text: Annotated[str, Field(max_length=8000)]
    cells: list[SubmittedCell]


class NewFromProblem(Model):
    options: list[str]  # the names of the candidates
    # The decision to carry over from: the one `ProblemDetail.carry_over` named when the
    # user asked for it. Left out or null, nothing is carried over.
    carry_over: CarryFrom | None = None
    filled: FilledFromText | None = None


class DecisionFromProblem(Decision):
    """A decision just made from a problem file, and what it brought from the last one."""

    carried_from: CarrySource | None  # None: carrying over was not asked for
    carried: list[Carried]  # what was carried and what was not, each with its reason


# ---- 应用内的语言模型（里程碑 1d）----


class LlmSettings(Model):
    configured: bool
    source: SettingsSource
    base_url: str
    model: str
    key_set: bool
    remembered: bool
    problem: str | None = None


class PutLlmSettings(Model):
    base_url: str
    model: str
    api_key: str | None = None
    remember: bool = False


class LlmTestOk(Model):
    ok: Literal[True] = True


class LlmExplainResponse(Model):
    paragraphs: list[list[Segment]]
    model: str


class LlmWhatIfRequest(Model):
    model: ChoiceModel
    question: Annotated[str, Field(min_length=1, max_length=300)]


class LlmWhatIfResponse(Model):
    ops: list[Translated]


class LlmProblemRequest(Model):
    text: Annotated[str, Field(min_length=1, max_length=8000)]
    previous: Annotated[str, Field(max_length=limits.MAX_BYTES)] | None = None


class LlmProblemResponse(Model):
    cannot: bool
    text: str | None = None
    check: ProblemCheck | None = None


class LlmFillRequest(Model):
    hash: str
    text: Annotated[str, Field(min_length=1, max_length=8000)]


class LlmFillResponse(Model):
    options: list[str]
    cells: list[FoundCell]
