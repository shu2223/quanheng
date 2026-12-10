"""The HTTP interface under ``/api``: pure computation and local decision storage, no LLM."""

import math
from typing import Any

from fastapi import APIRouter, Request, Response

import quanheng
from quanheng import zh
from quanheng.allocation.explain import (
    explain_allocation_sections,
    explain_allocation_whatif_sections,
)
from quanheng.allocation.solve import solve_allocation
from quanheng.allocation.whatif import compare_allocation
from quanheng.choice.explain import explain_sections, explain_whatif_sections
from quanheng.choice.solve import solve_choice
from quanheng.server.common import (
    ERRORS as ERRORS,
)
from quanheng.server.common import (
    MAX_CHOICE_CELL_DRAWS as MAX_CHOICE_CELL_DRAWS,
)
from quanheng.server.common import (
    Refused as Refused,
)
from quanheng.server.common import (
    decision_view,
    store_from,
    summary_of_decision,
    within_budget,
)
from quanheng.server.common import (
    invalid as invalid,
)
from quanheng.server.problem_routes import (
    MAX_FINDINGS as MAX_FINDINGS,
)
from quanheng.server.problem_routes import (
    problem_check_of as problem_check_of,
)
from quanheng.server.registry import (
    check_decision as check_decision,
)
from quanheng.server.registry import (
    decision_kind as decision_kind,
)
from quanheng.server.registry import (
    load_example,
    validate_decision,
)
from quanheng.server.schemas import (
    AllocationSolveRequest,
    AllocationSolveResponse,
    AllocationWhatIfRequest,
    AllocationWhatIfResponse,
    Decision,
    DecisionSummary,
    DraftBody,
    Health,
    PairwiseRequest,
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
from quanheng.timing.explain import explain_timing_sections, explain_timing_whatif_sections
from quanheng.timing.solve import solve_timing
from quanheng.timing.whatif import compare_timing
from quanheng.weights import PairwiseResult, rescale_for_anchor_change, weights_from_pairwise
from quanheng.whatif import compare

router = APIRouter(prefix="/api", responses=ERRORS)


@router.get("/health")
def health() -> Health:
    return Health(version=quanheng.__version__)


@router.post("/solve")
def solve(body: SolveRequest) -> SolveResponse:
    within_budget(body.model, body.samples)
    result = solve_choice(body.model, samples=body.samples, seed=body.seed)
    return SolveResponse(result=result, explanation=explain_sections(body.model, result))


@router.post("/whatif")
def whatif(body: WhatIfRequest) -> WhatIfResponse:
    within_budget(body.model, body.samples)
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


@router.get("/timing/example")
def timing_example() -> dict[str, Any]:
    """The bundled timing example, as a starting point."""
    return load_example("timing")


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


@router.get("/allocation/example")
def allocation_example() -> dict[str, Any]:
    """The bundled allocation example, as a starting point."""
    return load_example("allocation")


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
    except OverflowError as exc:
        raise invalid(zh.API_RESCALE_TOO_FAR) from exc
    except ValueError as exc:
        raise invalid(zh.API_RESCALE_FLIPPED) from exc
    # Two spans that differ by more than a float can say: the factor between them is no number.
    if not all(math.isfinite(value) for value in values.values()):
        raise invalid(zh.API_RESCALE_TOO_FAR)
    return RescaleResponse(values=values)


@router.get("/example")
def example() -> dict[str, Any]:
    """The bundled example decision, as a starting point."""
    return load_example("choice")


@router.post("/decisions/validate")
def validate_decision_route(body: DraftBody) -> ValidateResponse:
    """Validate a decision or draft of any kind using the model registry."""
    issues, missing_list = validate_decision(body.model)
    return ValidateResponse(
        valid=not issues and not missing_list,
        issues=issues,
        missing=missing_list,
    )


@router.get("/decisions")
def list_decisions(request: Request) -> list[DecisionSummary]:
    return [summary_of_decision(stored) for stored in store_from(request).list_all()]


@router.post("/decisions", status_code=201)
def create_decision(request: Request, body: DraftBody) -> Decision:
    return decision_view(store_from(request).create(body.model))


@router.get("/decisions/{decision_id}")
def get_decision(request: Request, decision_id: str) -> Decision:
    return decision_view(store_from(request).get(decision_id))


@router.put("/decisions/{decision_id}")
def save_decision(request: Request, decision_id: str, body: DraftBody) -> Decision:
    return decision_view(store_from(request).save(decision_id, body.model))


@router.delete("/decisions/{decision_id}", status_code=204)
def delete_decision(request: Request, decision_id: str) -> Response:
    store_from(request).delete(decision_id)
    return Response(status_code=204)
