"""The allocation model: how to divide a limited resource among categories (design 5–7)."""

from quanheng.allocation.draft import AllocationDraft, missing_inputs, to_model
from quanheng.allocation.explain import (
    AllocationExplanation,
    AllocationWhatIfExplanation,
    explain_allocation,
    explain_allocation_sections,
    explain_allocation_whatif,
    explain_allocation_whatif_sections,
)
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
from quanheng.allocation.whatif import AllocationWhatIfResult, compare_allocation

__all__ = [
    "AllocationChoice",
    "AllocationDraft",
    "AllocationExplanation",
    "AllocationMeta",
    "AllocationModel",
    "AllocationOption",
    "AllocationResult",
    "AllocationThresholds",
    "AllocationTippingPoint",
    "AllocationVerdict",
    "AllocationWarning",
    "AllocationWhatIfExplanation",
    "AllocationWhatIfResult",
    "ByOptionCategory",
    "CategoryPlan",
    "ChoiceVerdict",
    "FixedCategory",
    "FlexibleCategory",
    "OptionPlan",
    "PlanSensitivity",
    "compare_allocation",
    "explain_allocation",
    "explain_allocation_sections",
    "explain_allocation_whatif",
    "explain_allocation_whatif_sections",
    "missing_inputs",
    "solve_allocation",
    "to_model",
]
