"""The value of information of the timing model (design 7.5): which inputs, made certain, would
tell most about whether the verdict stands. Done as the choice model does it, by the same
function."""

import numpy as np

from quanheng.robustness import InfoValue, info_value_one
from quanheng.timing.evaluate import TimingDraws, TimingEvaluation
from quanheng.timing.model import TimingModel
from quanheng.timing.result import Way


def info_values(
    model: TimingModel, draws: TimingDraws, evaluation: TimingEvaluation, winner: Way
) -> list[InfoValue]:
    """Rank the uncertain inputs by the share of the leader's wins and losses they explain."""
    wait_share = evaluation.wait_points / 2.0  # each draw: 1, a half or 0 of a win
    y = wait_share if winner == "wait" else 1.0 - wait_share
    total = float(np.var(y))
    if total == 0.0:
        return []
    found: list[InfoValue] = []
    for target in model.inputs():
        quantity = model.quantity(target)
        if quantity is not None and quantity.is_uncertain:
            found.append(info_value_one(target, y, draws.quantile[target], total))
    return sorted(found, key=lambda v: -v.share)
