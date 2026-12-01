from typing import Literal

from pydantic import Field, model_validator

from quanheng._base import Model


class Thresholds(Model):
    clear: float = 0.90
    leaning: float = 0.70

    @model_validator(mode="after")
    def _check_order(self) -> "Thresholds":
        if not 0 < self.leaning <= self.clear <= 1:
            raise ValueError("thresholds require 0 < leaning <= clear <= 1")
        return self


class Meta(Model):
    seed: int
    samples: int
    engine_version: str
    numpy_version: str
    scipy_version: str
    thresholds: Thresholds


class Verdict(Model):
    level: Literal["clear", "leaning", "toss_up", "mostly_infeasible"]
    winner: str | None
    runner_up: str | None
    win_rate: float
    std_error: float


class Margin(Model):
    p5: float
    p50: float
    p95: float
    used_share: float
    bin_edges: list[float]
    counts: list[int]


class ConstraintGap(Model):
    index: int
    criterion: str
    nearest_option: str
    gap: float


class ResultWarning(Model):
    code: Literal["outside_anchors", "central_disagrees", "poor_consistency"]
    target: str | None = None


class TippingPoint(Model):
    target: str
    current: float
    flips_at: float | None
    new_leader: str | None
    within_stated_range: bool
    # The level `flips_at` is the score of, for a cell that holds a level. Left out of the
    # output when empty, so results of decisions without levels are what they always were.
    level: str | None = Field(default=None, exclude_if=lambda v: v is None)
    # With `level`: whether there are levels further from the one held, in the same
    # direction, and each of them changes the leader as well.
    and_beyond: bool | None = Field(default=None, exclude_if=lambda v: v is None)


class InfoValue(Model):
    target: str
    share: float
    leader_win_rate_low: float
    leader_win_rate_high: float


class ChoiceResult(Model):
    kind: Literal["choice_result"] = "choice_result"
    meta: Meta
    verdict: Verdict
    win_rates: dict[str, float]
    none_feasible_share: float
    feasibility: dict[str, float]
    central_scores: dict[str, float]
    contributions: dict[str, dict[str, float]]
    central_leader: str | None
    margin: Margin | None
    tipping_points: list[TippingPoint] = Field(default_factory=list)
    info_values: list[InfoValue] = Field(default_factory=list)
    constraint_gaps: list[ConstraintGap]
    warnings: list[ResultWarning]
    assumptions: list[str]
