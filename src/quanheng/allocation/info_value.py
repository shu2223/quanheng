"""Value of information (for choice) and plan sensitivities (for allocation) (design 7.5)."""

import numpy as np
from numpy.typing import NDArray

from quanheng.allocation.evaluate import DrawnInputs, Evaluation
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.result import PlanSensitivity
from quanheng.robustness import BINS, MIN_SAMPLES, InfoValue, info_value_one
from quanheng.sampling import quantiles

Array = NDArray[np.float64]


def _uncertain_quantiles(model: AllocationModel, draws: DrawnInputs) -> list[tuple[str, Array]]:
    items: list[tuple[str, Array]] = []
    for target, q in model.numbers():
        if q.is_uncertain:
            items.append((target, draws.quantiles[target]))
    if model.weights.certainty != "fixed":
        for wid in model.weighted_ids():
            items.append((f"weights.{wid}", quantiles(draws.seed, f"weight:{wid}", draws.samples)))
    return items


def choice_info_values(
    model: AllocationModel, draws: DrawnInputs, evaluation: Evaluation, winner: str
) -> list[InfoValue]:
    """Rank uncertain inputs by how much winner variance they explain (same method as choice)."""
    if model.choice is None or evaluation.win_points is None:
        return []
    opt_ids = [o.id for o in model.choice.options]
    if winner not in opt_ids:
        return []
    y = evaluation.win_points[:, opt_ids.index(winner)]
    total = float(np.var(y))
    if total == 0.0:
        return []
    found = [
        info_value_one(target, y, u, total) for target, u in _uncertain_quantiles(model, draws)
    ]
    return sorted(found, key=lambda v: -v.share)


def plan_sensitivities(
    model: AllocationModel,
    draws: DrawnInputs,
    evaluation: Evaluation,
    option_id: str | None,
) -> list[PlanSensitivity]:
    """Rank uncertain inputs by how much allocation-plan variance they explain (design 7.5)."""
    if model.choice is not None and option_id is None:
        return []
    flexibles = model.flexible()
    oe_index = 0
    if option_id is not None:
        for i, oe in enumerate(evaluation.options):
            if oe.option == option_id:
                oe_index = i
                break
    oe = evaluation.options[oe_index]
    feas = oe.batch.feasible
    m_feas = int(feas.sum())
    if m_feas < MIN_SAMPLES:
        return []

    amounts = oe.batch.amounts[feas, :]
    cat_vars = np.var(amounts, axis=0)
    total_var = float(cat_vars.sum())
    if total_var <= 1e-18:
        return []

    cat_means = np.mean(amounts, axis=0)
    k = len(flexibles)
    results: list[PlanSensitivity] = []

    for target, u_all in _uncertain_quantiles(model, draws):
        u = u_all[feas]
        groups = np.minimum(np.floor(u * BINS).astype(np.int64), BINS - 1)
        between_by_cat = np.zeros(k, dtype=np.float64)
        bin_means: list[Array | None] = []
        for g in range(BINS):
            mask = groups == g
            cnt = int(mask.sum())
            if cnt == 0:
                bin_means.append(None)
                continue
            g_mean = np.asarray(amounts[mask].mean(axis=0), dtype=np.float64)
            bin_means.append(g_mean)
            between_by_cat = between_by_cat + (cnt / m_feas) * (g_mean - cat_means) ** 2

        top_idx = int(np.argmax(between_by_cat))
        low_mean = next((gm for gm in bin_means if gm is not None), cat_means)
        high_mean = next((gm for gm in reversed(bin_means) if gm is not None), cat_means)
        share = min(1.0, max(0.0, float(between_by_cat.sum() / total_var)))
        results.append(
            PlanSensitivity(
                target=target,
                share=share,
                top_category=flexibles[top_idx].id,
                low_amount=float(low_mean[top_idx]),
                high_amount=float(high_mean[top_idx]),
            )
        )
    return sorted(results, key=lambda s: -s.share)
