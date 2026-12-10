"""The logarithmic curve of a flexible category, and the exact allocation solver (design 5.3, 6.2).

There is no iteration here. Every category's optimal amount is a piecewise-linear function of
the water-level inverse ``mu = 1 / lambda``; sorting the breakpoints where a category leaves
its lower bound or reaches its upper bound gives the exact active interval and a single linear
equation for ``mu``.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from quanheng.allocation.model import MAX_S, MIN_S

Array = NDArray[np.float64]
TIE_REL_TOL = 1e-12
DEFAULT_CHUNK_SIZE = 10_000


@dataclass(frozen=True)
class BatchAllocation:
    amounts: Array  # shape (N, K), NaN where not feasible
    feasible: NDArray[np.bool_]  # shape (N,)
    surplus: Array  # shape (N,)
    water_level: Array  # shape (N,), lambda; 0 at surplus or zero weight, NaN when infeasible


def curve_params(lower: Any, upper: Any, half: Any) -> tuple[Any, Any, Any, Any]:
    """From (lower, upper, half) to ``(a, d, ln1pa, zero)`` (5.3).

    Works for both scalars and NumPy arrays. Uses the exact same ratio ``s`` as rule 5.
    """
    span = upper - lower
    s = (half - lower) / span
    s_clipped = (
        np.clip(s, MIN_S, MAX_S) if isinstance(s, np.ndarray) else min(MAX_S, max(MIN_S, float(s)))
    )
    a = (1.0 - 2.0 * s_clipped) / (s_clipped * s_clipped)
    d = span / a
    ln1pa = np.log1p(a)
    zero = lower - d
    return a, d, ln1pa, zero


def curve_utility(amount: Any, curve_lower: Any, d: Any, ln1pa: Any) -> Any:
    """Category utility u(amount) = ln(1 + (amount - curve_lower) / d) / ln(1 + a).

    Valid for any ``amount > curve_lower - d`` (including what-if extrapolation outside the
    original ``[curve_lower, curve_upper]``).
    """
    zero = curve_lower - d
    if (
        isinstance(amount, np.ndarray)
        or isinstance(curve_lower, np.ndarray)
        or isinstance(d, np.ndarray)
    ):
        below = amount < curve_lower
        safe_above = np.where(below, 0.0, (amount - curve_lower) / d)
        safe_below = np.where(below, (amount - zero) / d, 1.0)
        return np.where(below, np.log(safe_below), np.log1p(safe_above)) / ln1pa
    if amount < curve_lower:
        return np.log((amount - zero) / d) / ln1pa
    return np.log1p((amount - curve_lower) / d) / ln1pa


def _solve_row_in_logs(
    budget: float, lower: Array, upper: Array, c: Array, d: Array
) -> tuple[Array, float]:
    """One row of the exact solution, for weights so far apart that ``d / c`` leaves a float.

    Same piecewise-linear water filling, but the breakpoints ``mu = d / c`` are kept as
    logarithms, so they can be sorted and compared however small a weight is. Returns the
    amounts and the water level ``1 / mu`` (which may then be 0.0: it is below what a float holds).
    """
    pos = c > 0.0
    span = upper - lower
    amounts = lower.copy()
    if not np.any(pos):
        return amounts, 0.0
    log_c = np.log(np.where(pos, c, 1.0))
    log_lo = np.where(pos, np.log(d) - log_c, np.inf)
    log_hi = np.where(pos, np.log(d + span) - log_c, np.inf)
    points = np.sort(np.concatenate([log_lo[pos], log_hi[pos]]))

    def total_at(log_mu: float) -> float:
        with np.errstate(over="ignore"):
            gained = np.clip(np.exp(log_c + log_mu) - d, 0.0, span)
        return float(lower.sum() + np.where(pos, gained, 0.0).sum())

    sums = np.array([total_at(float(p)) for p in points])
    idx = int(np.clip((sums <= budget).sum() - 1, 0, len(points) - 2))
    a, b = float(points[idx]), float(points[idx + 1])
    mid = 0.5 * (a + b) if b > a else a
    is_lo = ~pos | (log_lo >= mid)
    is_hi = pos & (log_hi <= mid)
    is_mid = ~is_lo & ~is_hi
    fixed = float(lower[is_lo].sum() + upper[is_hi].sum() + (lower - d)[is_mid].sum())
    if not np.any(is_mid):
        with np.errstate(over="ignore", under="ignore"):
            gained = np.where(pos, np.clip(np.exp(log_c + a) - d, 0.0, span), 0.0)
            level = float(np.exp(-a))
        return lower + gained, (level if np.isfinite(level) else 0.0)
    share = c[is_mid] / c[is_mid].max()  # only the proportions among the middle ones matter
    share = share / share.sum()
    room = budget - fixed
    amounts = lower.copy()
    amounts[is_hi] = upper[is_hi]
    amounts[is_mid] = lower[is_mid] + np.clip(share * room - d[is_mid], 0.0, span[is_mid])
    slope = float(c[is_mid].sum())
    return amounts, (slope / room if room > 0.0 else 0.0)


def _solve_chunk(
    R: Array,
    lower: Array,
    upper: Array,
    c: Array,
    d_eff: Array,
) -> BatchAllocation:
    n, k = lower.shape
    pos = c > 0.0
    eff_upper = np.where(pos, upper, lower)
    sum_lower = lower.sum(axis=1)
    sum_cap = eff_upper.sum(axis=1)

    tol_lo = TIE_REL_TOL * np.maximum(np.abs(R), sum_lower)
    tol_hi = TIE_REL_TOL * np.maximum(np.abs(R), sum_cap)

    feasible = sum_lower - tol_lo <= R
    saturated = feasible & (sum_cap - tol_hi <= R)
    at_bottom = feasible & (~saturated) & (sum_lower >= R)
    interior = feasible & (~saturated) & (~at_bottom)

    amounts = np.full((n, k), np.nan, dtype=np.float64)
    surplus = np.zeros(n, dtype=np.float64)
    water_level = np.full(n, np.nan, dtype=np.float64)

    if np.any(saturated):
        amounts[saturated] = eff_upper[saturated]
        surplus[saturated] = np.maximum(0.0, R[saturated] - sum_cap[saturated])
        water_level[saturated] = 0.0

    if np.any(at_bottom):
        amounts[at_bottom] = lower[at_bottom]
        surplus[at_bottom] = 0.0
        # Highest marginal utility at lower among positive-weight categories sets the shadow price.
        ratio = np.where(
            pos[at_bottom], c[at_bottom] / np.where(pos[at_bottom], d_eff[at_bottom], 1.0), 0.0
        )
        water_level[at_bottom] = ratio.max(axis=1)

    if np.any(interior):
        r_m = R[interior]
        lo_m = lower[interior]
        hi_m = eff_upper[interior]
        c_m = c[interior]
        d_m = d_eff[interior]
        pos_m = pos[interior]
        m = r_m.shape[0]
        span_m = hi_m - lo_m

        safe_c = np.where(pos_m, c_m, 1.0)
        with np.errstate(over="ignore"):
            mu_lo = np.where(pos_m, d_m / safe_c, np.inf)
            mu_hi = np.where(pos_m, (d_m + span_m) / safe_c, np.inf)
        # A tiny positive weight can push a breakpoint past what a float holds; such rows are
        # solved again below with the breakpoints kept as logarithms.
        overflowed = (pos_m & ~(np.isfinite(mu_lo) & np.isfinite(mu_hi))).any(axis=1)

        pts = np.sort(np.concatenate([mu_lo, mu_hi], axis=1), axis=1)  # (m, 2k)
        # Sum(pts): total allocation at each breakpoint mu.
        pts_finite = np.isfinite(pts)[:, :, None]
        pts_val = np.where(pts_finite, pts[:, :, None], 0.0)
        with np.errstate(over="ignore"):
            delta = np.where(
                pos_m[:, None, :],
                np.where(
                    pts_finite,
                    np.clip(c_m[:, None, :] * pts_val - d_m[:, None, :], 0.0, span_m[:, None, :]),
                    span_m[:, None, :],
                ),
                0.0,
            )
        sums = lo_m.sum(axis=1)[:, None] + delta.sum(axis=2)

        idx = np.clip((sums <= r_m[:, None]).sum(axis=1) - 1, 0, 2 * k - 2)
        rows = np.arange(m)
        mu_a = pts[rows, idx]
        mu_b = pts[rows, idx + 1]

        # Test midpoint of the active breakpoint interval [mu_a, mu_b] to classify every category.
        valid_interval = np.isfinite(mu_b) & (mu_b > mu_a)
        with np.errstate(over="ignore"):
            mu_mid_1d = np.where(valid_interval, 0.5 * mu_a + 0.5 * mu_b, mu_a)
        mu_mid = mu_mid_1d[:, None]
        is_lo = (~pos_m) | (mu_lo >= mu_mid)
        is_hi = pos_m & (mu_hi <= mu_mid)
        is_mid = (~is_lo) & (~is_hi)

        fixed_sum = (
            (lo_m * is_lo).sum(axis=1)
            + (hi_m * is_hi).sum(axis=1)
            + ((lo_m - d_m) * is_mid).sum(axis=1)
        )
        slope = (c_m * is_mid).sum(axis=1)
        with np.errstate(over="ignore", invalid="ignore"):
            mu = np.where(slope > 0.0, (r_m - fixed_sum) / np.where(slope > 0.0, slope, 1.0), mu_a)
        overflowed = overflowed | (~np.isfinite(mu)) | (~np.isfinite(mu_mid_1d))

        with np.errstate(over="ignore"):
            alloc = lo_m + np.where(pos_m, np.clip(c_m * mu[:, None] - d_m, 0.0, span_m), 0.0)
        level = np.where(mu > 0.0, 1.0 / mu, 0.0)
        for row in np.flatnonzero(overflowed):
            alloc[row], level[row] = _solve_row_in_logs(
                float(r_m[row]), lo_m[row], hi_m[row], c_m[row], d_m[row]
            )
        amounts[interior] = alloc
        surplus[interior] = 0.0
        water_level[interior] = level

    return BatchAllocation(
        amounts=amounts, feasible=feasible, surplus=surplus, water_level=water_level
    )


def solve_batch(
    R: Array,
    lower: Array,
    upper: Array,
    c: Array,
    d_eff: Array,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> BatchAllocation:
    """Solve all rows of ``R`` (1D) and ``(N, K)`` parameters cleanly and deterministically.

    Processing in chunks produces the exact same floating-point values for every row regardless
    of ``chunk_size``.
    """
    n, k = lower.shape
    if n == 0:
        return BatchAllocation(
            amounts=np.empty((0, k), dtype=np.float64),
            feasible=np.empty(0, dtype=bool),
            surplus=np.empty(0, dtype=np.float64),
            water_level=np.empty(0, dtype=np.float64),
        )
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if n <= chunk_size:
        return _solve_chunk(R, lower, upper, c, d_eff)

    amounts = np.empty((n, k), dtype=np.float64)
    feasible = np.empty(n, dtype=bool)
    surplus = np.empty(n, dtype=np.float64)
    water_level = np.empty(n, dtype=np.float64)
    for start in range(0, n, chunk_size):
        end = min(start + chunk_size, n)
        part = _solve_chunk(
            R[start:end], lower[start:end], upper[start:end], c[start:end], d_eff[start:end]
        )
        amounts[start:end] = part.amounts
        feasible[start:end] = part.feasible
        surplus[start:end] = part.surplus
        water_level[start:end] = part.water_level
    return BatchAllocation(
        amounts=amounts, feasible=feasible, surplus=surplus, water_level=water_level
    )


def solve_single(
    R: float,
    lower: Array,
    upper: Array,
    c: Array,
    d_eff: Array,
) -> tuple[Array, bool, float, float]:
    """Single-point convenience wrapper using the same exact solver."""
    batch = solve_batch(
        np.array([R], dtype=np.float64),
        lower[None, :],
        upper[None, :],
        c[None, :],
        d_eff[None, :],
    )
    return (
        batch.amounts[0],
        bool(batch.feasible[0]),
        float(batch.surplus[0]),
        float(batch.water_level[0]),
    )
