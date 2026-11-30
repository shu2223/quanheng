"""The HTTP interface under ``/api``: pure computation and local storage, no LLM."""

import json
from importlib import resources
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import ValidationError

import quanheng
from quanheng import zh
from quanheng.choice.explain import explain_sections, explain_whatif_sections
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.io import validation_issues
from quanheng.server.schemas import (
    ApiError,
    Decision,
    DecisionSummary,
    DraftBody,
    Health,
    Issue,
    PairwiseRequest,
    RescaleRequest,
    RescaleResponse,
    SolveRequest,
    SolveResponse,
    ValidateResponse,
    WhatIfRequest,
    WhatIfResponse,
)
from quanheng.server.store import DecisionStore, Stored
from quanheng.weights import PairwiseResult, rescale_for_anchor_change, weights_from_pairwise
from quanheng.whatif import compare


class Problem(Exception):
    """An error the interface reports as an `ApiError` body."""

    def __init__(self, status: int, error: ApiError) -> None:
        self.status = status
        self.error = error


def invalid(message: str, issues: list[Issue] | None = None) -> Problem:
    return Problem(400, ApiError(code="invalid", message=message, issues=issues or []))


ERRORS: dict[int | str, dict[str, Any]] = {
    status: {"model": ApiError} for status in (400, 403, 404, 409, 413, 422)
}

router = APIRouter(prefix="/api", responses=ERRORS)


def _store(request: Request) -> DecisionStore:
    store: DecisionStore = request.app.state.store
    return store


def check_model(model: dict[str, Any]) -> list[Issue]:
    try:
        ChoiceModel.model_validate(model)
    except ValidationError as exc:
        return [Issue(loc=loc, message=msg) for loc, msg in validation_issues(exc)]
    return []


def _decision(stored: Stored) -> Decision:
    issues = check_model(stored.model)
    return Decision(
        id=stored.id,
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
    out: list[DecisionSummary] = []
    for stored in _store(request).list_all():
        title = stored.model.get("title")
        out.append(
            DecisionSummary(
                id=stored.id,
                title=title if isinstance(title, str) else "",
                updated_at=stored.updated_at,
                valid=not check_model(stored.model),
            )
        )
    return out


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
