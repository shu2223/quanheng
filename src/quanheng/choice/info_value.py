import numpy as np
from numpy.typing import NDArray

from quanheng.choice.evaluate import Draws, Outcome
from quanheng.choice.model import ChoiceModel
from quanheng.robustness import BINS as BINS
from quanheng.robustness import InfoValue as InfoValue
from quanheng.robustness import info_value_one as _one


def info_values(model: ChoiceModel, draws: Draws, outcome: Outcome, winner: str) -> list[InfoValue]:
    """Rank uncertain inputs by the share of the leader's win/lose variation they explain."""
    ids = [o.id for o in model.options]
    y: NDArray[np.float64] = outcome.share[:, ids.index(winner)]
    total = float(np.var(y))
    if total == 0.0:
        return []

    found: list[InfoValue] = []
    for i, o in enumerate(model.options):
        for j, c in enumerate(model.criteria):
            if model.scores[o.id][c.id].is_uncertain:
                found.append(_one(f"scores.{o.id}.{c.id}", y, draws.quantile[:, i, j], total))
    if len(model.criteria) > 1 and model.weights.sigma() > 0:
        for j, c in enumerate(model.criteria):
            found.append(_one(f"weights.{c.id}", y, draws.weight_quantile[:, j], total))
    return sorted(found, key=lambda v: -v.share)
