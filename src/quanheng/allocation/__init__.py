"""The allocation model: how to divide a limited resource among categories (design 5–7)."""

from quanheng.allocation.draft import AllocationDraft, missing_inputs, to_model
from quanheng.allocation.model import (
    AllocationChoice,
    AllocationModel,
    AllocationOption,
    ByOptionCategory,
    FixedCategory,
    FlexibleCategory,
)
from quanheng.allocation.result import (
    AllocationMeta,
    AllocationResult,
    AllocationThresholds,
    AllocationTippingPoint,
    AllocationVerdict,
    AllocationWarning,
    CategoryPlan,
    ChoiceVerdict,
    OptionPlan,
    PlanSensitivity,
)
from quanheng.allocation.solve import solve_allocation

__all__ = [
    "AllocationChoice",
    "AllocationDraft",
    "AllocationMeta",
    "AllocationModel",
    "AllocationOption",
    "AllocationResult",
    "AllocationThresholds",
    "AllocationTippingPoint",
    "AllocationVerdict",
    "AllocationWarning",
    "ByOptionCategory",
    "CategoryPlan",
    "ChoiceVerdict",
    "FixedCategory",
    "FlexibleCategory",
    "OptionPlan",
    "PlanSensitivity",
    "missing_inputs",
    "solve_allocation",
    "to_model",
]
