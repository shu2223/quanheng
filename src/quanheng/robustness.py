"""What every kind of model shares about how sure a verdict is.

The thresholds that name a level, the metadata a result carries, the value of information,
the histogram of a margin and the two small formulas of a verdict. Nothing here knows which
kind of model it is working for, so the choice model and the timing model draw on one copy.
"""

import math
from typing import Literal

import numpy as np
import scipy
from numpy.typing import NDArray
from pydantic import model_validator

import quanheng
from quanheng._base import Model

MIN_SAMPLES, MAX_SAMPLES = 100, 1_000_000
BINS = 10
MARGIN_BINS = 20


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


class InfoValue(Model):
    target: str
    share: float
    leader_win_rate_low: float
    leader_win_rate_high: float


def make_meta(seed: int, samples: int, thresholds: Thresholds) -> Meta:
    """The metadata of a result: what it was computed with."""
    return Meta(
        seed=seed,
        samples=samples,
        engine_version=quanheng.__version__,
        numpy_version=np.__version__,
        scipy_version=scipy.__version__,
        thresholds=thresholds,
    )


def verdict_level(
    win_rate: float, thresholds: Thresholds
) -> Literal["clear", "leaning", "toss_up"]:
    """The level a share of wins names."""
    if win_rate >= thresholds.clear:
        return "clear"
    if win_rate >= thresholds.leaning:
        return "leaning"
    return "toss_up"


def std_error(win_rate: float, samples: int) -> float:
    """The sampling error of a share counted over `samples` draws."""
    return math.sqrt(win_rate * (1 - win_rate) / samples)


def info_value_one(
    target: str, y: NDArray[np.float64], u: NDArray[np.float64], total: float
) -> InfoValue:
    """How much of the variation of `y` the quantile `u` of one input explains."""
    mean = float(y.mean())
    groups = np.minimum(np.floor(u * BINS).astype(np.int64), BINS - 1)
    n = y.shape[0]
    between = 0.0
    rates: list[float | None] = []
    for g in range(BINS):
        mask = groups == g
        count = int(mask.sum())
        if count == 0:
            rates.append(None)
            continue
        group_mean = float(y[mask].mean())
        rates.append(group_mean)
        between += (count / n) * (group_mean - mean) ** 2
    low = rates[0] if rates[0] is not None else mean
    high = rates[-1] if rates[-1] is not None else mean
    return InfoValue(
        target=target,
        share=float(between / total),
        leader_win_rate_low=float(low),
        leader_win_rate_high=float(high),
    )


def margin_histogram(
    diff: NDArray[np.float64], bins: int = MARGIN_BINS
) -> tuple[NDArray[np.intp], NDArray[np.float64]]:
    """Counts and edges of the margin's histogram.

    When the leader is ahead by the same amount in every sample (two options a level apart
    on every criterion, say), the margins differ by rounding noise only: a range too narrow
    to cut into bins. They are then counted as the one value they are, in the middle of
    bins one unit wide in all, as NumPy lays out a single value. Far from zero, edges that
    close are one and the same float; there the bins are made as wide as it takes, and
    wide enough for the spacing of the floats at that size.
    """
    try:
        return np.histogram(diff, bins=bins)
    except ValueError:
        middle = float(np.median(diff))
        spacing = float(np.spacing(abs(middle)))
        half = max(0.5, abs(middle) * 1e-9, spacing * bins * 2)
        same = np.full_like(diff, middle)
        return np.histogram(same, bins=bins, range=(middle - half, middle + half))
