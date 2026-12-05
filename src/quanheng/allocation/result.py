"""Structured output of solving an allocation model (design 6.5–6.7, 7)."""

from typing import Literal

from pydantic import Field, model_validator

from quanheng._base import Model
from quanheng.robustness import InfoValue, Thresholds

PlanLevel = Literal["firm", "rough", "wide", "infeasible"]
ChoiceVerdictLevel = Literal["clear", "leaning", "toss_up", "none_feasible"]
Position = Literal["lower", "interior", "upper"]
WarningCode = Literal[
    "no_uncertainty",
    "central_disagrees",
    "central_outside",
    "poor_consistency",
    "few_samples",
    "extrapolated",
]


class AllocationThresholds(Model):
    """Interval-width thresholds as a fraction of the central total (6.6)."""

    firm: float = 0.05
    rough: float = 0.15

    @model_validator(mode="after")
    def _check_order(self) -> "AllocationThresholds":
        if not 0 < self.firm < self.rough < 1:
            raise ValueError("allocation thresholds require 0 < firm < rough < 1")
        return self


class AllocationMeta(Model):
    seed: int
    samples: int
    engine_version: str
    numpy_version: str
    scipy_version: str
    thresholds: Thresholds
    plan_thresholds: AllocationThresholds
    quantiles: tuple[float, float, float] = (0.05, 0.5, 0.95)


class ChoiceVerdict(Model):
    level: ChoiceVerdictLevel
    winner: str | None
    runner_up: str | None
    win_rate: float
    std_error: float


class AllocationVerdict(Model):
    choice: ChoiceVerdict | None
    plan_level: PlanLevel
    option: str | None
    widest_category: str | None
    widest_share: float


class CategoryPlan(Model):
    category: str
    central: float | None
    p5: float | None
    p50: float | None
    p95: float | None
    width_share: float | None
    level: PlanLevel | None
    at_lower_share: float | None
    at_upper_share: float | None
    endpoint_se: float | None
    position: Position | None
    relative_marginal: float | None


class OptionPlan(Model):
    option: str | None
    feasible_share: float
    feasible_count: int
    enough_samples: bool
    central_feasible: bool
    central_allocatable: float
    central_shortfall: float
    central_surplus: float
    central_utility: float | None
    central_contributions: dict[str, float]
    categories: list[CategoryPlan]
    surplus_share: float
    surplus_p5: float | None
    surplus_p50: float | None
    surplus_p95: float | None
    plan_level: PlanLevel
    widest_category: str | None
    widest_share: float


class AllocationTippingPoint(Model):
    target: str
    current: float
    flips_at: float | None
    new_leader: str | None
    within_stated_range: bool
    search_low: float
    search_high: float


class PlanSensitivity(Model):
    target: str
    share: float
    top_category: str
    low_amount: float
    high_amount: float


class AllocationWarning(Model):
    code: WarningCode
    target: str | None = Field(default=None, exclude_if=lambda v: v is None)


class AllocationResult(Model):
    kind: Literal["allocation_result"] = "allocation_result"
    meta: AllocationMeta
    verdict: AllocationVerdict
    win_rates: dict[str, float]
    none_feasible_share: float
    plans: list[OptionPlan]
    tipping_points: list[AllocationTippingPoint] = Field(default_factory=list)
    info_values: list[InfoValue] = Field(default_factory=list)
    plan_sensitivities: list[PlanSensitivity] = Field(default_factory=list)
    warnings: list[AllocationWarning]
    assumptions: list[str]

    def plan_for(self, option: str | None) -> OptionPlan:
        for p in self.plans:
            if p.option == option:
                return p
        raise KeyError(f"no plan for option {option!r}")
