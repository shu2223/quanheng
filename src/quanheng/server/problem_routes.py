"""HTTP routes for problem files and the authoring kit."""

import contextlib
import io
import stat
import zipfile
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from quanheng import zh
from quanheng.choice.model import ChoiceModel
from quanheng.errors import InstantiateError
from quanheng.llm.fill import apply_filled_to_draft
from quanheng.problem import limits
from quanheng.problem.check import load_bytes, render_text, shorten, summary
from quanheng.problem.instantiate import MAX_OPTIONS, MIN_OPTIONS, instantiate
from quanheng.problem.kit import kit_files
from quanheng.problem.model import ProblemFile
from quanheng.problem.reuse import Carried, carry_over, complete, pick_previous, preview
from quanheng.problem.rules import Report
from quanheng.server.common import (
    ERRORS,
    Refused,
    decision_view,
    invalid,
    problems_from,
    store_from,
    summary_of_decision,
)
from quanheng.server.problems import (
    NotCompliant,
    ProblemNotFound,
    StoredProblem,
    same_version_twins,
)
from quanheng.server.registry import decision_kind
from quanheng.server.schemas import (
    ApiError,
    CarrySource,
    DecisionFromProblem,
    NewFromProblem,
    ProblemCheck,
    ProblemDetail,
    ProblemImported,
    ProblemSummary,
)
from quanheng.server.store import Stored

# A report can run to tens of thousands of findings when one slip repeats through a long
# list. The interface gets this many, and the count of all of them.
MAX_FINDINGS = 200
KIT_FOLDER = "quanheng-problem-kit"

router = APIRouter(prefix="/api", responses=ERRORS)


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
            files.append(problems_from(request).get(decision.problem.hash).problem)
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
    twins = same_version_twins(problems_from(request).list_all())
    made = _made_from(store_from(request).list_all(), stored.hash)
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
        stored, created = problems_from(request).add(data)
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
    problems = problems_from(request).list_all()
    twins = same_version_twins(problems)
    decisions = store_from(request).list_all()
    return [
        _summary(p, decisions=len(_made_from(decisions, p.hash)), twin=p.hash in twins)
        for p in problems
    ]


@router.get("/problems/{problem_hash}")
def get_problem(request: Request, problem_hash: str) -> ProblemDetail:
    stored = problems_from(request).get(problem_hash)
    decisions = store_from(request).list_all()
    made = _made_from(decisions, stored.hash)
    twins = same_version_twins(problems_from(request).list_all())
    offer = _offer(request, decisions, stored)
    return ProblemDetail(
        summary=_summary(stored, decisions=len(made), twin=stored.hash in twins),
        problem=stored.problem,
        warnings=_shown(Report(findings=stored.warnings)).findings,
        decisions=[summary_of_decision(d) for d in made],
        carry_over=offer.source if offer is not None else None,
    )


@router.delete("/problems/{problem_hash}", status_code=204)
def delete_problem(request: Request, problem_hash: str) -> Response:
    """Move the file to the trash. Decisions made from it keep everything they compute with."""
    problems_from(request).delete(problem_hash)
    return Response(status_code=204)


@router.post("/problems/{problem_hash}/decisions", status_code=201)
def new_from_problem(
    request: Request, problem_hash: str, body: NewFromProblem
) -> DecisionFromProblem:
    """A new decision about these candidates: the draft built from the problem file, saved."""
    stored = problems_from(request).get(problem_hash)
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
        offer = _offer(request, store_from(request).list_all(), stored)
        named = (body.carry_over.id, body.carry_over.updated_at)
        if offer is None or (offer.source.id, offer.source.updated_at) != named:
            error = ApiError(code="carry_over_changed", message=zh.API_CARRY_OVER_CHANGED)
            raise Refused(409, error)
        source = offer.source
        draft, carried = carry_over(draft, offer.decision, offer.files)
    if body.filled is not None:
        try:
            apply_filled_to_draft(draft, stored.problem, body.filled.text, body.filled.cells)
        except InstantiateError as exc:
            raise invalid(str(exc)) from exc
    made = decision_view(store_from(request).create(draft.model_dump(mode="json")))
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
