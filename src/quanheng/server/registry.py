"""Registry of decision model kinds, examples, and validation dispatch."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from typing import Any

from pydantic import ValidationError

from quanheng.allocation.model import AllocationModel
from quanheng.choice.model import ChoiceModel
from quanheng.io import validation_issue_details
from quanheng.server.schemas import DecisionKind, Issue
from quanheng.timing.model import TimingModel


def _issues_from(exc: ValidationError) -> list[Issue]:
    return [
        Issue(loc=loc, message=msg, code=code) for loc, msg, code in validation_issue_details(exc)
    ]


def check_model(model: dict[str, Any]) -> list[Issue]:
    try:
        ChoiceModel.model_validate(model)
    except ValidationError as exc:
        return _issues_from(exc)
    return []


def check_timing(model: dict[str, Any]) -> list[Issue]:
    try:
        TimingModel.model_validate(model)
    except ValidationError as exc:
        return _issues_from(exc)
    return []


def check_allocation(model: dict[str, Any]) -> list[Issue]:
    try:
        AllocationModel.model_validate(model)
    except ValidationError as exc:
        return _issues_from(exc)
    return []


@dataclass(frozen=True)
class ModelSpec:
    """Descriptor for one decision model kind."""

    kind: DecisionKind
    example_resource: str
    supports_problems: bool
    validate: Callable[[dict[str, Any]], list[Issue]]


MODEL_REGISTRY: dict[DecisionKind, ModelSpec] = {
    "choice": ModelSpec(
        kind="choice",
        example_resource="examples/rent-a-or-b.json",
        supports_problems=True,
        validate=check_model,
    ),
    "timing": ModelSpec(
        kind="timing",
        example_resource="examples/flight-now-or-wait.json",
        supports_problems=False,
        validate=check_timing,
    ),
    "allocation": ModelSpec(
        kind="allocation",
        example_resource="examples/budget-two-homes.json",
        supports_problems=False,
        validate=check_allocation,
    ),
}


def decision_kind(model: dict[str, Any]) -> DecisionKind:
    """What a saved file is: timing or allocation when it says so, otherwise choice."""
    kind = model.get("kind")
    if kind == "timing":
        return "timing"
    if kind == "allocation":
        return "allocation"
    return "choice"


def spec_for(kind: DecisionKind) -> ModelSpec:
    return MODEL_REGISTRY[kind]


def check_decision(model: dict[str, Any]) -> list[Issue]:
    """What is wrong with a saved decision, by the rules of its own kind."""
    return spec_for(decision_kind(model)).validate(model)


def load_example(kind: DecisionKind) -> dict[str, Any]:
    """Load the bundled example JSON for `kind`."""
    text = (
        resources.files("quanheng.server")
        .joinpath(spec_for(kind).example_resource)
        .read_text("utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data
