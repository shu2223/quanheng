"""Shared HTTP route helpers, error responses, and store/budget guards."""

from typing import Any

from fastapi import Request

from quanheng import zh
from quanheng.allocation.model import AllocationModel
from quanheng.choice.model import ChoiceModel
from quanheng.server.problems import ProblemStore
from quanheng.server.registry import check_decision, decision_kind, spec_for
from quanheng.server.schemas import ApiError, Decision, DecisionSummary, Issue
from quanheng.server.store import DecisionStore, Stored

# Samples x options x criteria one request may ask for: the draws a solve holds in memory.
MAX_CHOICE_CELL_DRAWS = 5_000_000
MAX_ALLOCATION_CELL_DRAWS = 2_000_000
MAX_TIMING_SAMPLES = 200_000


class Refused(Exception):
    """An error the interface reports as an `ApiError` body."""

    def __init__(self, status: int, error: ApiError) -> None:
        self.status = status
        self.error = error


def invalid(message: str, issues: list[Issue] | None = None) -> Refused:
    return Refused(400, ApiError(code="invalid", message=message, issues=issues or []))


def within_budget(model: ChoiceModel, samples: int) -> None:
    if samples * len(model.options) * len(model.criteria) > MAX_CHOICE_CELL_DRAWS:
        raise invalid(zh.API_SOLVE_TOO_LARGE)


def within_allocation_budget(model: AllocationModel, samples: int) -> None:
    n_options = len(model.choice.options) if model.choice is not None else 1
    n_categories = max(1, len(model.categories))
    if samples * n_options * n_categories > MAX_ALLOCATION_CELL_DRAWS:
        raise invalid(zh.API_SOLVE_TOO_LARGE)


def within_timing_budget(samples: int) -> None:
    if samples > MAX_TIMING_SAMPLES:
        raise invalid(zh.API_SOLVE_TOO_LARGE)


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
    }.items()
}


def store_from(request: Request) -> DecisionStore:
    store: DecisionStore = request.app.state.store
    return store


def problems_from(request: Request) -> ProblemStore:
    store: ProblemStore = request.app.state.problems
    return store


def problem_named(model: dict[str, Any]) -> tuple[str | None, int | None]:
    """The title and version of the problem file a saved decision names, as far as it does."""
    if not spec_for(decision_kind(model)).supports_problems:
        return None, None
    reference = model.get("problem")
    if not isinstance(reference, dict):
        return None, None
    title, version = reference.get("title"), reference.get("version")
    good_version = isinstance(version, int) and not isinstance(version, bool) and version >= 1
    return (title if isinstance(title, str) else None), (version if good_version else None)


def summary_of_decision(stored: Stored) -> DecisionSummary:
    title = stored.model.get("title")
    problem_title, problem_version = problem_named(stored.model)
    return DecisionSummary(
        id=stored.id,
        kind=decision_kind(stored.model),
        title=title if isinstance(title, str) else "",
        updated_at=stored.updated_at,
        valid=not stored.garbled and not check_decision(stored.model),
        problem_title=problem_title,
        problem_version=problem_version,
    )


def decision_view(stored: Stored) -> Decision:
    issues = check_decision(stored.model)
    return Decision(
        id=stored.id,
        kind=decision_kind(stored.model),
        updated_at=stored.updated_at,
        model=stored.model,
        valid=not issues,
        issues=issues,
    )
