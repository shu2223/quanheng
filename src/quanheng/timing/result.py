"""The structure of a timing result (design 7.8). Its names are used by the interface, by the
benchmark files and by those who read `--json`: they are not to be changed.

The classes of this model start with `Timing`; `Thresholds`, `Meta` and `InfoValue` are the
ones every kind of model has.
"""

from typing import Literal

from pydantic import Field

from quanheng._base import Model
from quanheng.robustness import InfoValue, Meta

Way = Literal["now", "wait"]
Level = Literal["clear", "leaning", "toss_up", "fixed"]
WARNING_CODES = Literal[
    "no_uncertainty",
    "point_estimate",
    "mean_disagrees",
    "loss_above_price",
    "unavailable_below_price",
    "rebook_cheaper",
    "rise_above_alternative",
]
OUTCOMES = Literal["drop", "rise", "unavailable", "unchanged", "plan_change"]
TERMS = Literal["drop", "rise", "unavailable", "plan_change", "wait_cost"]


class TimingVerdict(Model):
    level: Level
    winner: Way | None
    runner_up: Way | None
    win_rate: float
    std_error: float


class TimingSpread(Model):
    """`mean` is the exact value at the averages of the inputs; the others come from the draws."""

    mean: float
    p5: float
    p50: float
    p95: float


class TimingSavings(TimingSpread):
    """What waiting saves: positive means waiting is cheaper."""

    bin_edges: list[float]
    counts: list[int]


class TimingOutcome(Model):
    outcome: OUTCOMES
    probability: float
    probability_low: float
    probability_high: float
    now: float
    now_low: float
    now_high: float
    wait: float
    wait_low: float
    wait_high: float


class TimingTerm(Model):
    term: TERMS
    value: float  # positive speaks for waiting


class TimingTippingPoint(Model):
    target: str
    current: float
    flips_at: float | None
    until: float | None
    new_leader: Way | None
    within_stated_range: bool
    search_low: float
    search_high: float


class TimingWarning(Model):
    code: WARNING_CODES
    target: str | None = Field(default=None, exclude_if=lambda v: v is None)


class TimingResult(Model):
    kind: Literal["timing_result"] = "timing_result"
    meta: Meta
    verdict: TimingVerdict
    win_rates: dict[str, float]
    costs: dict[str, TimingSpread]
    savings: TimingSavings
    outcomes: list[TimingOutcome]
    terms: list[TimingTerm]
    tipping_points: list[TimingTippingPoint] = Field(default_factory=list)
    info_values: list[InfoValue] = Field(default_factory=list)
    warnings: list[TimingWarning]
    assumptions: list[str]
