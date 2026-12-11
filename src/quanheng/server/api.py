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
    ERRORS,
    decision_view,
    invalid,
    store_from,
    summary_of_decision,
    within_allocation_budget,
    within_budget,
    within_timing_budget,
)
from quanheng.server.registry import load_example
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
    unconfirmed = body.model.unconfirmed_inputs()
    result = solve_choice(
        body.model,
        samples=body.samples,
        seed=body.seed,
        allow_unconfirmed=body.provisional,
    )
    return SolveResponse(
        result=result,
        explanation=explain_sections(body.model, result),
        provisional=bool(body.provisional and unconfirmed),
        unconfirmed_targets=unconfirmed if body.provisional else [],
    )


@router.post("/whatif")
def whatif(body: WhatIfRequest) -> WhatIfResponse:
    within_budget(body.model, body.samples)
    # The comparison shows verdicts and win rates only, so the slow analyses are skipped.
    result = compare(body.model, body.ops, samples=body.samples, seed=body.seed, analyses=False)
    return WhatIfResponse(result=result, explanation=explain_whatif_sections(body.model, result))


@router.post("/timing/solve")
def timing_solve(body: TimingSolveRequest) -> TimingSolveResponse:
    within_timing_budget(body.samples)
    result = solve_timing(body.model, samples=body.samples, seed=body.seed)
    return TimingSolveResponse(
        result=result, explanation=explain_timing_sections(body.model, result)
    )


@router.post("/timing/whatif")
def timing_whatif(body: TimingWhatIfRequest) -> TimingWhatIfResponse:
    within_timing_budget(body.samples)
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
    within_allocation_budget(body.model, body.samples)
    result = solve_allocation(body.model, samples=body.samples, seed=body.seed)
    return AllocationSolveResponse(
        result=result, explanation=explain_allocation_sections(body.model, result)
    )


@router.post("/allocation/whatif")
def allocation_whatif(body: AllocationWhatIfRequest) -> AllocationWhatIfResponse:
    within_allocation_budget(body.model, body.samples)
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
    return decision_view(
        store_from(request).save(
            decision_id, body.model, expected_updated_at=body.expected_updated_at
        )
    )


@router.delete("/decisions/{decision_id}", status_code=204)
def delete_decision(request: Request, decision_id: str) -> Response:
    store_from(request).delete(decision_id)
    return Response(status_code=204)
