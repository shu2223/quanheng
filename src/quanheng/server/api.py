"""The HTTP interface under ``/api``: pure computation and local storage, no LLM."""

import contextlib
import io
import json
import math
import stat
import zipfile
from dataclasses import dataclass
from importlib import resources
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError

import quanheng
from quanheng import zh
from quanheng.allocation.draft import AllocationDraft, missing_inputs
from quanheng.allocation.explain import (
    explain_allocation_sections,
    explain_allocation_whatif_sections,
)
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.solve import solve_allocation
from quanheng.allocation.whatif import compare_allocation
from quanheng.choice.draft import DraftQuantity
from quanheng.choice.explain import explain_sections, explain_whatif_sections
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.errors import InstantiateError
from quanheng.io import validation_issues
from quanheng.llm.fill import recheck
from quanheng.problem import limits
from quanheng.problem.check import load_bytes, render_text, shorten, summary
from quanheng.problem.instantiate import MAX_OPTIONS, MIN_OPTIONS, instantiate
from quanheng.problem.kit import kit_files
from quanheng.problem.model import NumberInput, ProblemFile
from quanheng.problem.reuse import Carried, carry_over, complete, pick_previous, preview
from quanheng.problem.rules import Report
from quanheng.quantity import LlmInferred, Quoted
from quanheng.server.problems import (
    NotCompliant,
    ProblemNotFound,
    ProblemStore,
    StoredProblem,
    same_version_twins,
)
from quanheng.server.schemas import (
    AllocationSolveRequest,
    AllocationSolveResponse,
    AllocationValidateResponse,
    AllocationWhatIfRequest,
    AllocationWhatIfResponse,
    ApiError,
    CarrySource,
    Decision,
    DecisionFromProblem,
    DecisionKind,
    DecisionSummary,
    DraftBody,
    Health,
    Issue,
    NewFromProblem,
    PairwiseRequest,
    ProblemCheck,
    ProblemDetail,
    ProblemImported,
    ProblemSummary,
    RescaleRequest,
    RescaleResponse,
    SolveRequest,
    SolveResponse,
    TimingSolveRequest,
    TimingSolveResponse,
    TimingWhatIfRequest,
    TimingWhatIfResponse,
    ValidateResponse,
    WhatIfRequest,
    WhatIfResponse,
)
from quanheng.server.store import DecisionStore, Stored
from quanheng.timing.explain import explain_timing_sections, explain_timing_whatif_sections
from quanheng.timing.model import TimingModel
from quanheng.timing.solve import solve_timing
from quanheng.timing.whatif import compare_timing
from quanheng.weights import PairwiseResult, rescale_for_anchor_change, weights_from_pairwise
from quanheng.whatif import compare

# A report can run to tens of thousands of findings when one slip repeats through a long
# list. The interface gets this many, and the count of all of them.
MAX_FINDINGS = 200
KIT_FOLDER = "quanheng-problem-kit"


class Refused(Exception):
    """An error the interface reports as an `ApiError` body."""

    def __init__(self, status: int, error: ApiError) -> None:
        self.status = status
        self.error = error


def invalid(message: str, issues: list[Issue] | None = None) -> Refused:
    return Refused(400, ApiError(code="invalid", message=message, issues=issues or []))


# Each with its description written out. Left to the framework, the description is the
# standard library's phrase for the status, and that phrase depends on the Python version
# (413 and 422 were renamed in 3.13), so the interface description would differ with it.
ERRORS: dict[int | str, dict[str, Any]] = {
    status: {"model": ApiError, "description": description}
    for status, description in {
        400: "Bad Request",
        403: "Forbidden",
        404: "Not Found",
        409: "Conflict",
        413: "Content Too Large",
        422: "Unprocessable Content",
        502: "Bad Gateway",
    }.items()
}

router = APIRouter(prefix="/api", responses=ERRORS)


def _store(request: Request) -> DecisionStore:
    store: DecisionStore = request.app.state.store
    return store


def _problems(request: Request) -> ProblemStore:
    store: ProblemStore = request.app.state.problems
    return store


async def _file_bytes(request: Request) -> bytes:
    """The request body as the bytes of a problem file.

    Reading stops as soon as the body is longer than a problem file may be, so a request
    cannot make the service hold more than that in memory.
    """
    too_large = Refused(
        413,
        ApiError(
            code="too_large", message=zh.API_PROBLEM_TOO_LARGE.format(limit=f"{limits.MAX_BYTES:,}")
        ),
    )
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > limits.MAX_BYTES:
        raise too_large
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limits.MAX_BYTES:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)


FileBytes = Annotated[bytes, Depends(_file_bytes)]
# The body of these requests is the file itself, not JSON.
FILE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


def check_model(model: dict[str, Any]) -> list[Issue]:
    try:
        ChoiceModel.model_validate(model)
    except ValidationError as exc:
        return [Issue(loc=loc, message=msg) for loc, msg in validation_issues(exc)]
    return []


def check_timing(model: dict[str, Any]) -> list[Issue]:
    try:
        TimingModel.model_validate(model)
    except ValidationError as exc:
        return [Issue(loc=loc, message=msg) for loc, msg in validation_issues(exc)]
    return []


def check_allocation(model: dict[str, Any]) -> tuple[list[Issue], list[str]]:
    try:
        AllocationModel.model_validate(model)
    except ValidationError as exc:
        issues = [Issue(loc=loc, message=msg) for loc, msg in validation_issues(exc)]
        missing_list: list[str] = []
        with contextlib.suppress(ValidationError):
            missing_list = missing_inputs(AllocationDraft.model_validate(model))
        return issues, missing_list
    return [], []


def decision_kind(model: dict[str, Any]) -> DecisionKind:
    """What a saved file is: timing or allocation when it says so, otherwise choice."""
    kind = model.get("kind")
    if kind == "timing":
        return "timing"
    if kind == "allocation":
        return "allocation"
    return "choice"


def check_decision(model: dict[str, Any]) -> list[Issue]:
    """What is wrong with a saved decision, by the rules of its own kind."""
    kind = decision_kind(model)
    if kind == "timing":
        return check_timing(model)
    if kind == "allocation":
        issues, _ = check_allocation(model)
        return issues
    return check_model(model)


def _problem_named(model: dict[str, Any]) -> tuple[str | None, int | None]:
    """The title and version of the problem file a saved decision names, as far as it does."""
    if decision_kind(model) != "choice":  # only choices are made from problem files
        return None, None
    reference = model.get("problem")
    if not isinstance(reference, dict):
        return None, None
    title, version = reference.get("title"), reference.get("version")
    good_version = isinstance(version, int) and not isinstance(version, bool) and version >= 1
    return (title if isinstance(title, str) else None), (version if good_version else None)


def _summary_of_decision(stored: Stored) -> DecisionSummary:
    title = stored.model.get("title")
    problem_title, problem_version = _problem_named(stored.model)
    return DecisionSummary(
        id=stored.id,
        kind=decision_kind(stored.model),
        title=title if isinstance(title, str) else "",
        updated_at=stored.updated_at,
        valid=not stored.garbled and not check_decision(stored.model),
        problem_title=problem_title,
        problem_version=problem_version,
    )


def _decision(stored: Stored) -> Decision:
    issues = check_decision(stored.model)
    return Decision(
        id=stored.id,
        kind=decision_kind(stored.model),
        updated_at=stored.updated_at,
        model=stored.model,
        valid=not issues,
        issues=issues,
    )


@router.get("/health")
def health() -> Health:
    return Health(version=quanheng.__version__)


@router.post("/solve")
def solve(body: SolveRequest) -> SolveResponse:
    result = solve_choice(body.model, samples=body.samples, seed=body.seed)
    return SolveResponse(result=result, explanation=explain_sections(body.model, result))


@router.post("/whatif")
def whatif(body: WhatIfRequest) -> WhatIfResponse:
    # The comparison shows verdicts and win rates only, so the slow analyses are skipped.
    result = compare(body.model, body.ops, samples=body.samples, seed=body.seed, analyses=False)
    return WhatIfResponse(result=result, explanation=explain_whatif_sections(body.model, result))


@router.post("/timing/solve")
def timing_solve(body: TimingSolveRequest) -> TimingSolveResponse:
    result = solve_timing(body.model, samples=body.samples, seed=body.seed)
    return TimingSolveResponse(
        result=result, explanation=explain_timing_sections(body.model, result)
    )


@router.post("/timing/whatif")
def timing_whatif(body: TimingWhatIfRequest) -> TimingWhatIfResponse:
    # Like the choice model's: verdicts and shares only, so the slow analyses are skipped.
    result = compare_timing(
        body.model, body.ops, samples=body.samples, seed=body.seed, analyses=False
    )
    return TimingWhatIfResponse(
        result=result, explanation=explain_timing_whatif_sections(body.model, result)
    )


@router.post("/timing/validate")
def timing_validate(body: DraftBody) -> ValidateResponse:
    issues = check_timing(body.model)
    return ValidateResponse(valid=not issues, issues=issues)


@router.get("/timing/example")
def timing_example() -> dict[str, Any]:
    """The bundled timing example, as a starting point."""
    text = (
        resources.files("quanheng.server")
        .joinpath("examples/flight-now-or-wait.json")
        .read_text("utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data


@router.post("/allocation/solve")
def allocation_solve(body: AllocationSolveRequest) -> AllocationSolveResponse:
    result = solve_allocation(body.model, samples=body.samples, seed=body.seed)
    return AllocationSolveResponse(
        result=result, explanation=explain_allocation_sections(body.model, result)
    )


@router.post("/allocation/whatif")
def allocation_whatif(body: AllocationWhatIfRequest) -> AllocationWhatIfResponse:
    # Verdicts and plans only: slow sensitivity/tipping searches are skipped.
    result = compare_allocation(
        body.model, body.ops, samples=body.samples, seed=body.seed, analyses=False
    )
    return AllocationWhatIfResponse(
        result=result, explanation=explain_allocation_whatif_sections(body.model, result)
    )


@router.post("/allocation/validate")
def allocation_validate(body: DraftBody) -> AllocationValidateResponse:
    issues, missing_list = check_allocation(body.model)
    return AllocationValidateResponse(
        valid=not issues and not missing_list, issues=issues, missing=missing_list
    )


@router.get("/allocation/example")
def allocation_example() -> dict[str, Any]:
    """The bundled allocation example, as a starting point."""
    text = (
        resources.files("quanheng.server")
        .joinpath("examples/budget-two-homes.json")
        .read_text("utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data


@router.post("/weights/pairwise")
def pairwise(body: PairwiseRequest) -> PairwiseResult:
    try:
        return weights_from_pairwise(body.criteria, body.judgments)
    except ValueError as exc:
        raise invalid(str(exc)) from exc


@router.post("/weights/rescale")
def rescale(body: RescaleRequest) -> RescaleResponse:
    """New weights after one criterion's anchors move, keeping its exchange rate."""
    if body.criterion not in body.values:
        raise invalid(zh.API_RESCALE_UNKNOWN.format(criterion=body.criterion))
    if body.old.bad == body.old.good or body.new.bad == body.new.good:
        raise invalid(zh.API_RESCALE_EQUAL)
    if any(v < 0 for v in body.values.values()) or sum(body.values.values()) <= 0:
        raise invalid(zh.API_RESCALE_NEGATIVE)
    try:
        values = rescale_for_anchor_change(
            body.values,
            body.criterion,
            (body.old.bad, body.old.good),
            (body.new.bad, body.new.good),
        )
    except ValueError as exc:
        raise invalid(zh.API_RESCALE_FLIPPED) from exc
    # Two spans that differ by more than a float can say: the factor between them is no number.
    if not all(math.isfinite(value) for value in values.values()):
        raise invalid(zh.API_RESCALE_TOO_FAR)
    return RescaleResponse(values=values)


@router.post("/validate")
def validate(body: DraftBody) -> ValidateResponse:
    issues = check_model(body.model)
    return ValidateResponse(valid=not issues, issues=issues)


@router.get("/example")
def example() -> dict[str, Any]:
    """The bundled example decision, as a starting point."""
    text = (
        resources.files("quanheng.server").joinpath("examples/rent-a-or-b.json").read_text("utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data


@router.get("/decisions")
def list_decisions(request: Request) -> list[DecisionSummary]:
    return [_summary_of_decision(stored) for stored in _store(request).list_all()]


@router.post("/decisions", status_code=201)
def create_decision(request: Request, body: DraftBody) -> Decision:
    return _decision(_store(request).create(body.model))


@router.get("/decisions/{decision_id}")
def get_decision(request: Request, decision_id: str) -> Decision:
    return _decision(_store(request).get(decision_id))


@router.put("/decisions/{decision_id}")
def save_decision(request: Request, decision_id: str, body: DraftBody) -> Decision:
    return _decision(_store(request).save(decision_id, body.model))


@router.delete("/decisions/{decision_id}", status_code=204)
def delete_decision(request: Request, decision_id: str) -> Response:
    _store(request).delete(decision_id)
    return Response(status_code=204)


# ---- 问题库 ----


def _made_from(decisions: list[Stored], problem_hash: str) -> list[Stored]:
    """The saved decisions that say they were built from this problem file."""
    made: list[Stored] = []
    for stored in decisions:
        if decision_kind(stored.model) != "choice":  # a timing decision has no problem file
            continue
        reference = stored.model.get("problem")
        if isinstance(reference, dict) and reference.get("hash") == problem_hash:
            made.append(stored)
    return made


@dataclass(frozen=True)
class _Offer:
    """The decision a new decision of a problem would carry over from, ready to be used."""

    source: CarrySource
    decision: ChoiceModel
    files: list[ProblemFile]  # the problem files at hand: this one, and the one it was made from


def _offer(request: Request, decisions: list[Stored], problem: StoredProblem) -> _Offer | None:
    """What a new decision of this problem would carry over from, if there is anything.

    Never a decision whose file is mis-encoded: what is listed of it is not what it says.
    """
    readable = [stored for stored in decisions if not stored.garbled]
    picked = pick_previous(readable, problem.problem.id)
    decision = complete(picked.model) if picked is not None else None
    if picked is None or decision is None or decision.problem is None:
        return None
    files = [problem.problem]
    same = decision.problem.hash == problem.hash
    if not same:
        # What a criterion means is in the problem file only, so the file of last time has
        # to be compared with this one; it can be when it is still in the library.
        with contextlib.suppress(ProblemNotFound):
            files.append(_problems(request).get(decision.problem.hash).problem)
    source = CarrySource(
        id=picked.id,
        title=decision.title,
        updated_at=picked.updated_at,
        options=[option.name for option in decision.options],
        problem_version=decision.problem.version,
        same_file=same,
        file_at_hand=same or len(files) == 2,
        carried=preview(problem.problem, problem.hash, decision, files),
    )
    return _Offer(source=source, decision=decision, files=files)


def _summary(stored: StoredProblem, *, decisions: int, twin: bool) -> ProblemSummary:
    problem = stored.problem
    return ProblemSummary(
        hash=stored.hash,
        id=problem.id,
        version=problem.version,
        title=problem.title,
        author=problem.authoring.author,
        created=problem.authoring.created,
        # Dates are checked to be YYYY-MM-DD, so the earliest is the smallest string.
        earliest_accessed=min((source.accessed for source in problem.sources), default=None),
        imported_at=stored.imported_at,
        warnings=len(stored.warnings),
        decisions=decisions,
        same_version_other=twin,
    )


def _summary_in_library(request: Request, stored: StoredProblem) -> ProblemSummary:
    twins = same_version_twins(_problems(request).list_all())
    made = _made_from(_store(request).list_all(), stored.hash)
    return _summary(stored, decisions=len(made), twin=stored.hash in twins)


def _shown(report: Report) -> Report:
    return shorten(report, MAX_FINDINGS)


def problem_check_of(data: bytes) -> ProblemCheck:
    """Check raw bytes as a problem file and summarize without saving anything."""
    problem, report = load_bytes(data)
    return ProblemCheck(
        ok=report.ok,
        title=problem.title if problem is not None else None,
        findings=_shown(report).findings,
        total=len(report.findings),
        text=render_text(report, limit=MAX_FINDINGS),
        summary=summary(report),
    )


@router.post("/problems/check", openapi_extra=FILE_BODY)
def check_problem(data: FileBytes) -> ProblemCheck:
    """What the checker finds in the text of a problem file. Nothing is saved."""
    return problem_check_of(data)


@router.post(
    "/problems",
    status_code=201,
    openapi_extra=FILE_BODY,
    responses={200: {"model": ProblemImported}},
)
def import_problem(request: Request, response: Response, data: FileBytes) -> ProblemImported:
    """Import a problem file: 201 when it is new here, 200 when the library had it already."""
    try:
        stored, created = _problems(request).add(data)
    except NotCompliant as exc:
        shown, total = _shown(exc.report).findings, len(exc.report.findings)
        # Like the check, a refusal says when its report is cut and how long the whole is.
        message = (
            zh.API_PROBLEM_INVALID_CUT.format(total=total, shown=len(shown))
            if len(shown) < total
            else zh.API_PROBLEM_INVALID
        )
        error = ApiError(code="problem_invalid", message=message, findings=shown)
        raise Refused(400, error) from exc
    if not created:
        response.status_code = 200
    return ProblemImported(
        problem=_summary_in_library(request, stored),
        warnings=_shown(Report(findings=stored.warnings)).findings,
        already=not created,
    )


@router.get("/problems")
def list_problems(request: Request) -> list[ProblemSummary]:
    problems = _problems(request).list_all()
    twins = same_version_twins(problems)
    decisions = _store(request).list_all()
    return [
        _summary(p, decisions=len(_made_from(decisions, p.hash)), twin=p.hash in twins)
        for p in problems
    ]


@router.get("/problems/{problem_hash}")
def get_problem(request: Request, problem_hash: str) -> ProblemDetail:
    stored = _problems(request).get(problem_hash)
    decisions = _store(request).list_all()
    made = _made_from(decisions, stored.hash)
    twins = same_version_twins(_problems(request).list_all())
    offer = _offer(request, decisions, stored)
    return ProblemDetail(
        summary=_summary(stored, decisions=len(made), twin=stored.hash in twins),
        problem=stored.problem,
        warnings=_shown(Report(findings=stored.warnings)).findings,
        decisions=[_summary_of_decision(d) for d in made],
        carry_over=offer.source if offer is not None else None,
    )


@router.delete("/problems/{problem_hash}", status_code=204)
def delete_problem(request: Request, problem_hash: str) -> Response:
    """Move the file to the trash. Decisions made from it keep everything they compute with."""
    _problems(request).delete(problem_hash)
    return Response(status_code=204)


@router.post("/problems/{problem_hash}/decisions", status_code=201)
def new_from_problem(
    request: Request, problem_hash: str, body: NewFromProblem
) -> DecisionFromProblem:
    """A new decision about these candidates: the draft built from the problem file, saved.

    Its cells are empty, and every reference value and order of levels the file suggested
    waits for the user's confirmation; the engine computes nothing before that.

    With `carry_over`, what the user settled in the decision it names is brought along, as
    far as the file says exactly what that decision was made with; the answer lists it item
    by item. The decision named must be the one this problem's page offers at this moment,
    as it stood when it was offered. When it no longer is (it was saved again, deleted, or a
    newer one was finished meanwhile), nothing is made: the user agreed to carry over from
    that decision as it was named to them, not from another.
    """
    stored = _problems(request).get(problem_hash)
    if not MIN_OPTIONS <= len(body.options) <= MAX_OPTIONS:
        raise invalid(
            zh.API_OPTION_COUNT.format(low=MIN_OPTIONS, high=MAX_OPTIONS, count=len(body.options))
        )
    try:
        draft = instantiate(stored.problem, stored.hash, body.options)
    except InstantiateError as exc:
        raise invalid(str(exc)) from exc
    source: CarrySource | None = None
    carried: list[Carried] = []
    if body.carry_over is not None:
        offer = _offer(request, _store(request).list_all(), stored)
        named = (body.carry_over.id, body.carry_over.updated_at)
        if offer is None or (offer.source.id, offer.source.updated_at) != named:
            error = ApiError(code="carry_over_changed", message=zh.API_CARRY_OVER_CHANGED)
            raise Refused(409, error)
        source = offer.source
        draft, carried = carry_over(draft, offer.decision, offer.files)
    if body.filled is not None:
        try:
            checked_cells = recheck(
                body.filled.text, len(draft.options), body.filled.cells, stored.problem
            )
        except InstantiateError as exc:
            raise invalid(str(exc)) from exc
        units = {
            c.id: c.input.unit for c in stored.problem.criteria if isinstance(c.input, NumberInput)
        }
        for cell in checked_cells:
            opt_id = draft.options[cell.option].id
            cell_source = (
                Quoted(quote=cell.quote)
                if cell.source == "quoted" and cell.quote is not None
                else LlmInferred(reason=cell.reason or "")
            )
            draft.scores[opt_id][cell.criterion] = DraftQuantity.model_validate(
                {
                    "value": cell.value.model_dump(),
                    "unit": units[cell.criterion],
                    "source": cell_source.model_dump(),
                    "confirmed": False,
                    "level": None,
                }
            )
        if not draft.description and body.filled.text.strip():
            draft.description = body.filled.text
    made = _decision(_store(request).create(draft.model_dump(mode="json")))
    return DecisionFromProblem(**made.model_dump(), carried_from=source, carried=carried)


@router.get(
    "/kit",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
def kit() -> Response:
    """The authoring kit as a zip archive: what `quanheng problem kit` writes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(kit_files().items()):
            # A fixed date, so the same kit is the same archive every time.
            entry = zipfile.ZipInfo(f"{KIT_FOLDER}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            # A regular file, readable by all; and the same on every system, Windows included,
            # where the default would be an MS-DOS entry without these bits.
            entry.create_system = 3  # Unix
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, data)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{KIT_FOLDER}.zip"',
            "Cache-Control": "no-store",
        },
    )
