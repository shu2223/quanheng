"""Drawing inputs and evaluating an allocation model (design 6.1, 6.4)."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from quanheng.allocation.curve import BatchAllocation, curve_params, curve_utility, solve_batch
from quanheng.allocation.model import AllocationModel
from quanheng.errors import UnconfirmedInputError
from quanheng.robustness import MAX_SAMPLES, MIN_SAMPLES
from quanheng.sampling import from_quantiles, quantiles
from quanheng.weights import noise_factors

Array = NDArray[np.float64]
TIE_TOL = 1e-12


@dataclass(frozen=True)
class DrawnInputs:
    """Sampled values and their underlying uniform quantiles for one `(model, samples, seed)`."""

    samples: int
    seed: int
    quantiles: dict[str, Array]  # input target -> quantiles (for sensitivity / info value)
    values: dict[str, Array]  # input target -> drawn numeric values
    weight_noise: Array  # shape (N, W), multiplicative noise factors
    base_weights: Array  # shape (W,), normalized weights of `model.weighted_ids()`


@dataclass(frozen=True)
class OptionEvaluation:
    option: str | None
    allocatable: Array  # R, shape (N,)
    batch: BatchAllocation
    utilities: Array  # total utility U, shape (N,), NaN where infeasible


@dataclass(frozen=True)
class Evaluation:
    total_draws: Array
    lower_bounds: Array  # effective lower bounds per sample/category, shape (N, K)
    upper_bounds: Array  # effective upper bounds per sample/category, shape (N, K)
    options: list[OptionEvaluation]
    utilities_matrix: Array | None  # shape (N, O), NaN where infeasible
    win_shares: dict[str, float]
    none_feasible_share: float
    win_points: Array | None  # shape (N, O): 1/winners_count for winners, 0 otherwise


def _validate_samples_and_seed(samples: int, seed: int) -> None:
    if not (MIN_SAMPLES <= samples <= MAX_SAMPLES):
        raise ValueError(f"samples must be between {MIN_SAMPLES} and {MAX_SAMPLES}")
    if seed < 0:
        raise ValueError("seed must be >= 0")


def draw_inputs(model: AllocationModel, samples: int = 10_000, seed: int = 0) -> DrawnInputs:
    """Draw every uncertain quantity and weight noise factor using pinned RNG keys (6.4).

    Raises UnconfirmedInputError if any quoted or LLM-inferred value is still unconfirmed.
    """
    _validate_samples_and_seed(samples, seed)
    unconfirmed = model.unconfirmed_inputs()
    if unconfirmed:
        raise UnconfirmedInputError(unconfirmed)

    q_map: dict[str, Array] = {}
    v_map: dict[str, Array] = {}

    u_total = quantiles(seed, "total", samples)
    q_map["total"] = u_total
    v_map["total"] = from_quantiles(model.total, u_total)

    for fcat in model.fixed():
        target = f"categories.{fcat.id}.amount"
        u = quantiles(seed, f"fixed:{fcat.id}", samples)
        q_map[target] = u
        v_map[target] = from_quantiles(fcat.amount, u)

    for flex in model.flexible():
        target = f"categories.{flex.id}.half"
        u = quantiles(seed, f"half:{flex.id}", samples)
        q_map[target] = u
        v_map[target] = from_quantiles(flex.half, u)

    if model.choice is not None:
        by_opts = model.by_option()
        for opt in model.choice.options:
            for bcat in by_opts:
                target = f"options.{opt.id}.amounts.{bcat.id}"
                u = quantiles(seed, f"option:{opt.id}:{bcat.id}", samples)
                q_map[target] = u
                v_map[target] = from_quantiles(opt.amounts[bcat.id], u)
            vtarget = f"options.{opt.id}.value"
            vu = quantiles(seed, f"value:{opt.id}", samples)
            q_map[vtarget] = vu
            v_map[vtarget] = from_quantiles(opt.value, vu)

    wids = model.weighted_ids()
    base = model.weights.normalized()
    base_weights = np.array([base[wid] for wid in wids], dtype=np.float64)
    weight_noise = noise_factors(seed, wids, model.weights.sigma(), samples)
    # Record effective weight quantile streams as well if needed by callers via weights.<id>
    return DrawnInputs(
        samples=samples,
        seed=seed,
        quantiles=q_map,
        values=v_map,
        weight_noise=weight_noise,
        base_weights=base_weights,
    )


def _normalized_weights(
    model: AllocationModel,
    draws: DrawnInputs,
    weight_override: Mapping[str, float] | None,
) -> Array:
    wids = model.weighted_ids()
    if weight_override is None:
        base = draws.base_weights
    else:
        raw = np.array([weight_override[wid] for wid in wids], dtype=np.float64)
        base = raw / raw.sum()
    noised = draws.weight_noise * base[None, :]
    norm: Array = noised / noised.sum(axis=1, keepdims=True)
    return norm


def evaluate_draws(
    model: AllocationModel,
    draws: DrawnInputs,
    *,
    overrides: Mapping[str, float | Array] | None = None,
    weight_override: Mapping[str, float] | None = None,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
    chunk_size: int = 2048,
) -> Evaluation:
    """Solve and score all draws under optional overrides (used for solve, tipping, what-if)."""
    n = draws.samples
    ovr = overrides or {}
    flexibles = model.flexible()
    k = len(flexibles)

    def val(target: str) -> Array:
        if target in ovr:
            x = ovr[target]
            arr = np.asarray(x, dtype=np.float64)
            return np.full(n, float(arr), dtype=np.float64) if arr.ndim == 0 else arr
        return draws.values[target]

    total = val("total")
    fixed_sum = np.zeros(n, dtype=np.float64)
    for fcat in model.fixed():
        fixed_sum = fixed_sum + val(f"categories.{fcat.id}.amount")

    curve_lower = np.array([float(c.lower) for c in flexibles], dtype=np.float64)[None, :]
    curve_upper = np.array([float(c.upper) for c in flexibles], dtype=np.float64)[None, :]
    halves = np.column_stack([val(f"categories.{c.id}.half") for c in flexibles])
    _a, d_orig, ln1pa, zero = curve_params(curve_lower, curve_upper, halves)

    b_ovr = bounds_override or {}
    eff_lo_1d = np.array(
        [float(b_ovr[c.id][0]) if c.id in b_ovr else float(c.lower) for c in flexibles],
        dtype=np.float64,
    )
    eff_hi_1d = np.array(
        [float(b_ovr[c.id][1]) if c.id in b_ovr else float(c.upper) for c in flexibles],
        dtype=np.float64,
    )
    eff_lower = np.broadcast_to(eff_lo_1d[None, :], (n, k)).copy()
    eff_upper = np.broadcast_to(eff_hi_1d[None, :], (n, k)).copy()
    d_eff = eff_lower - zero

    weights = _normalized_weights(model, draws, weight_override)
    w_flex = weights[:, :k]
    c = w_flex / ln1pa

    options_eval: list[OptionEvaluation] = []
    if model.choice is None:
        allocatable = total - fixed_sum
        batch = solve_batch(allocatable, eff_lower, eff_upper, c, d_eff, chunk_size=chunk_size)
        u_cat = np.where(
            batch.feasible[:, None],
            curve_utility(batch.amounts, curve_lower, d_orig, ln1pa),
            np.nan,
        )
        utilities = np.where(batch.feasible, (w_flex * u_cat).sum(axis=1), np.nan)
        options_eval.append(
            OptionEvaluation(option=None, allocatable=allocatable, batch=batch, utilities=utilities)
        )
        return Evaluation(
            total_draws=total,
            lower_bounds=eff_lower,
            upper_bounds=eff_upper,
            options=options_eval,
            utilities_matrix=None,
            win_shares={},
            none_feasible_share=0.0,
            win_points=None,
        )

    by_opts = model.by_option()
    w_choice = weights[:, k]
    util_cols: list[Array] = []
    for opt in model.choice.options:
        opt_cost = np.zeros(n, dtype=np.float64)
        for bcat in by_opts:
            opt_cost = opt_cost + val(f"options.{opt.id}.amounts.{bcat.id}")
        allocatable = total - fixed_sum - opt_cost
        batch = solve_batch(allocatable, eff_lower, eff_upper, c, d_eff, chunk_size=chunk_size)
        opt_val = val(f"options.{opt.id}.value") / 10.0
        u_cat = np.where(
            batch.feasible[:, None],
            curve_utility(batch.amounts, curve_lower, d_orig, ln1pa),
            np.nan,
        )
        utilities = np.where(
            batch.feasible,
            (w_flex * u_cat).sum(axis=1) + w_choice * opt_val,
            np.nan,
        )
        options_eval.append(
            OptionEvaluation(
                option=opt.id, allocatable=allocatable, batch=batch, utilities=utilities
            )
        )
        util_cols.append(utilities)

    mat = np.column_stack(util_cols)
    feas_mat = np.column_stack([oe.batch.feasible for oe in options_eval])
    any_feas: NDArray[np.bool_] = np.asarray(feas_mat.any(axis=1), dtype=np.bool_)
    safe_mat = np.where(feas_mat, mat, -np.inf)
    row_max = np.where(any_feas, safe_mat.max(axis=1), 0.0)
    winners = feas_mat & (safe_mat >= (row_max[:, None] - TIE_TOL)) & any_feas[:, None]
    counts = winners.sum(axis=1)
    points = np.where(winners, 1.0 / np.maximum(counts[:, None], 1), 0.0)
    opt_ids = [opt.id for opt in model.choice.options]
    win_shares = {oid: float(points[:, i].mean()) for i, oid in enumerate(opt_ids)}
    none_share = float((~any_feas).mean())
    return Evaluation(
        total_draws=total,
        lower_bounds=eff_lower,
        upper_bounds=eff_upper,
        options=options_eval,
        utilities_matrix=mat,
        win_shares=win_shares,
        none_feasible_share=none_share,
        win_points=points,
    )


@dataclass(frozen=True)
class CentralOptionEvaluation:
    option: str | None
    allocatable: float
    feasible: bool
    shortfall: float
    surplus: float
    amounts: Array  # shape (K,)
    water_level: float
    utility: float | None
    contributions: dict[str, float]  # weighted_id -> utility contribution


def evaluate_central(
    model: AllocationModel,
    *,
    bounds_override: Mapping[str, tuple[float, float]] | None = None,
) -> list[CentralOptionEvaluation]:
    """Evaluate every option (or the single allocation) at every input's central value (6.7)."""
    flexibles = model.flexible()
    k = len(flexibles)
    total = float(model.total.central)
    fixed_sum = sum(float(c.amount.central) for c in model.fixed())

    curve_lo = np.array([float(c.lower) for c in flexibles], dtype=np.float64)
    curve_hi = np.array([float(c.upper) for c in flexibles], dtype=np.float64)
    halves = np.array([float(c.half.central) for c in flexibles], dtype=np.float64)
    _a, d_orig, ln1pa, zero = curve_params(curve_lo, curve_hi, halves)

    b_ovr = bounds_override or {}
    eff_lo = np.array(
        [float(b_ovr[c.id][0]) if c.id in b_ovr else float(c.lower) for c in flexibles],
        dtype=np.float64,
    )
    eff_hi = np.array(
        [float(b_ovr[c.id][1]) if c.id in b_ovr else float(c.upper) for c in flexibles],
        dtype=np.float64,
    )
    d_eff = eff_lo - zero
    need_lower = float(eff_lo.sum())

    base = model.weights.normalized()
    wids = model.weighted_ids()
    w_flex = np.array([base[cid] for cid in wids[:k]], dtype=np.float64)
    c_arr = w_flex / ln1pa

    def eval_one(
        opt_id: str | None, allocatable: float, opt_val: float | None
    ) -> CentralOptionEvaluation:
        batch = solve_batch(
            np.array([allocatable], dtype=np.float64),
            eff_lo[None, :],
            eff_hi[None, :],
            c_arr[None, :],
            d_eff[None, :],
        )
        feasible = bool(batch.feasible[0])
        surplus = float(batch.surplus[0])
        amounts = batch.amounts[0]
        wl = float(batch.water_level[0])
        if not feasible:
            return CentralOptionEvaluation(
                option=opt_id,
                allocatable=allocatable,
                feasible=False,
                shortfall=max(0.0, need_lower - allocatable),
                surplus=0.0,
                amounts=amounts,
                water_level=float("nan"),
                utility=None,
                contributions={},
            )
        u_cat = curve_utility(amounts, curve_lo, d_orig, ln1pa)
        contrib = {flexibles[j].id: float(w_flex[j] * u_cat[j]) for j in range(k)}
        u_total = sum(contrib.values())
        if opt_val is not None and model.choice is not None:
            c_part = float(base[model.choice.id] * (opt_val / 10.0))
            contrib[model.choice.id] = c_part
            u_total += c_part
        return CentralOptionEvaluation(
            option=opt_id,
            allocatable=allocatable,
            feasible=True,
            shortfall=0.0,
            surplus=surplus,
            amounts=amounts,
            water_level=wl,
            utility=float(u_total),
            contributions=contrib,
        )

    if model.choice is None:
        return [eval_one(None, total - fixed_sum, None)]

    by_opts = model.by_option()
    out: list[CentralOptionEvaluation] = []
    for opt in model.choice.options:
        opt_cost = sum(float(opt.amounts[b.id].central) for b in by_opts)
        out.append(eval_one(opt.id, total - fixed_sum - opt_cost, float(opt.value.central)))
    return out
