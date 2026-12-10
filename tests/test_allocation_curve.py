"""Exact curve formula, Section 6.3 hand-worked tables, KKT, SciPy SLSQP, and invariants."""

import math
import random

import numpy as np
from allocation_support import (
    MONTHLY_NO_CHOICE,
    TWO_HOMES_CHOICE,
    make,
    scalar_kkt_holds,
    slsqp_solve,
)

from quanheng.allocation.curve import curve_params, curve_utility, solve_batch, solve_single
from quanheng.allocation.evaluate import evaluate_central

# ---- Section 5.3 formula checks ----


def test_curve_params_and_endpoints_exact() -> None:
    a, d, ln1pa, zero = curve_params(30_000.0, 90_000.0, 50_000.0)
    assert math.isclose(a, 3.0, rel_tol=1e-12)
    assert math.isclose(d, 20_000.0, rel_tol=1e-12)
    assert math.isclose(ln1pa, math.log(4.0), rel_tol=1e-12)
    assert math.isclose(zero, 10_000.0, rel_tol=1e-12)

    assert math.isclose(curve_utility(30_000.0, 30_000.0, d, ln1pa), 0.0, abs_tol=1e-15)
    assert math.isclose(curve_utility(50_000.0, 30_000.0, d, ln1pa), 0.5, abs_tol=1e-12)
    assert math.isclose(curve_utility(90_000.0, 30_000.0, d, ln1pa), 1.0, abs_tol=1e-12)


# ---- Section 6.3 Table 1: all six rows verbatim ----


def test_worked_table_1_all_rows_and_utility() -> None:
    lower = np.array([30_000.0, 0.0], dtype=np.float64)
    upper = np.array([90_000.0, 60_000.0], dtype=np.float64)
    halves = np.array([50_000.0, 20_000.0], dtype=np.float64)
    a, d, ln1pa, _zero = curve_params(lower, upper, halves)
    assert np.allclose(a, [3.0, 3.0])
    assert np.allclose(d, [20_000.0, 20_000.0])

    weights = np.array([0.6, 0.4], dtype=np.float64)
    c = weights / ln1pa

    # Row 1: R = 100,000 -> food=76,000, fun=24,000, utility=0.7442
    amt, feas, surp, _wl = solve_single(100_000.0, lower, upper, c, d)
    assert feas and math.isclose(surp, 0.0, abs_tol=1e-9)
    assert np.allclose(amt, [76_000.0, 24_000.0], atol=1e-7)
    u100 = float(
        0.6 * math.log((76_000 - 30_000) / 20_000 + 1) / math.log(4)
        + 0.4 * math.log(24_000 / 20_000 + 1) / math.log(4)
    )
    assert math.isclose(u100, 0.7442, abs_tol=1e-4)

    # Row 2: R = 60,000 -> food=52,000, fun=8,000
    amt, feas, surp, _wl = solve_single(60_000.0, lower, upper, c, d)
    assert feas and math.isclose(surp, 0.0, abs_tol=1e-9)
    assert np.allclose(amt, [52_000.0, 8_000.0], atol=1e-7)

    # Row 3: R = 40,000 -> food=40,000, fun=0
    amt, feas, surp, _wl = solve_single(40_000.0, lower, upper, c, d)
    assert feas and math.isclose(surp, 0.0, abs_tol=1e-9)
    assert np.allclose(amt, [40_000.0, 0.0], atol=1e-7)

    # Row 4: R = 36,000 -> food=36,000, fun=0; relative marginal ratio = 0.867
    amt, feas, surp, wl = solve_single(36_000.0, lower, upper, c, d)
    assert feas and math.isclose(surp, 0.0, abs_tol=1e-9)
    assert np.allclose(amt, [36_000.0, 0.0], atol=1e-7)
    fun_marg = float(c[1] / (amt[1] - lower[1] + d[1]))
    ratio = fun_marg / wl
    assert math.isclose(ratio, (0.4 / 20_000) / (0.6 / 26_000), rel_tol=1e-9)
    assert math.isclose(ratio, 0.867, abs_tol=1e-3)

    # Row 5: R = 160,000 -> both at upper (90k, 60k), surplus = 10,000
    amt, feas, surp, _wl = solve_single(160_000.0, lower, upper, c, d)
    assert feas
    assert np.allclose(amt, [90_000.0, 60_000.0], atol=1e-7)
    assert math.isclose(surp, 10_000.0, abs_tol=1e-7)

    # Row 6: R = 29,000 -> infeasible
    amt, feas, surp, _wl = solve_single(29_000.0, lower, upper, c, d)
    assert not feas
    assert np.all(np.isnan(amt))
    assert math.isclose(surp, 0.0)


# ---- Section 6.3 Table 2: choice A vs B ----


def test_worked_table_2_two_homes() -> None:
    model = make(TWO_HOMES_CHOICE)
    centrals = {c.option: c for c in evaluate_central(model)}

    c_a = centrals["A"]
    assert c_a.feasible
    assert math.isclose(c_a.allocatable, 100_000.0)
    assert np.allclose(c_a.amounts, [76_000.0, 24_000.0], atol=1e-6)
    assert c_a.utility is not None
    assert math.isclose(c_a.utility, 0.7582, abs_tol=1e-4)
    assert math.isclose(c_a.contributions["food"], 0.45 * 0.8612, abs_tol=1e-4)
    assert math.isclose(c_a.contributions["fun"], 0.30 * 0.5688, abs_tol=1e-4)
    assert math.isclose(c_a.contributions["home"], 0.20, abs_tol=1e-9)

    c_b = centrals["B"]
    assert c_b.feasible
    assert math.isclose(c_b.allocatable, 120_000.0)
    assert np.allclose(c_b.amounts, [88_000.0, 32_000.0], atol=1e-6)
    assert c_b.utility is not None
    assert math.isclose(c_b.utility, 0.7736, abs_tol=1e-4)
    assert math.isclose(c_b.contributions["food"], 0.45 * 0.9817, abs_tol=1e-4)
    assert math.isclose(c_b.contributions["fun"], 0.30 * 0.6893, abs_tol=1e-4)
    assert math.isclose(c_b.contributions["home"], 0.125, abs_tol=1e-9)

    assert math.isclose(c_b.utility - c_a.utility, 0.0154, abs_tol=2e-4)


# ---- Properties across 250 random instances & comparison with SciPy SLSQP ----


def test_solver_kkt_slsqp_and_no_improving_transfer() -> None:
    rng = np.random.default_rng(12345)
    n_cases = 240
    k_list = rng.integers(2, 10, size=n_cases)

    for idx in range(n_cases):
        k = int(k_list[idx])
        lower = rng.uniform(0.0, 200.0, size=k)
        upper = lower + rng.uniform(10.0, 400.0, size=k)
        s = rng.uniform(0.02, 0.48, size=k)
        half = lower + s * (upper - lower)
        w = rng.uniform(0.05, 5.0, size=k)
        if idx % 25 == 0:
            # Test explicit weight = 0 on one category while others stay positive.
            w[0] = 0.0
        w = w / w.sum()
        _a, d, ln1pa, _z = curve_params(lower, upper, half)
        c = w / ln1pa

        sum_lo = float(lower.sum())
        eff_upper = np.where(c > 0.0, upper, lower)
        sum_hi = float(eff_upper.sum())
        if idx % 15 == 0:
            budget = sum_lo - rng.uniform(0.1, 20.0)
        elif idx % 15 == 1:
            budget = sum_hi + rng.uniform(0.1, 50.0)
        else:
            budget = rng.uniform(sum_lo, sum_hi)

        amt, feas, surplus, _wl = solve_single(budget, lower, upper, c, d)
        ref_amt, ref_util = slsqp_solve(budget, lower, upper, c, d)

        if ref_amt is None:
            assert not feas
            continue

        assert feas
        assert scalar_kkt_holds(amt, budget, lower, upper, c, d)
        our_util = float(np.sum(c * np.log1p(np.maximum(0.0, amt - lower) / d)))
        assert our_util >= ref_util - 1e-8
        assert math.isclose(our_util, ref_util, rel_tol=1e-7, abs_tol=1e-7)
        assert np.allclose(amt, ref_amt, rtol=5e-3, atol=5e-3)

        # No small feasible epsilon transfer between any pair can improve utility.
        eps = 1e-4 * np.min(upper - lower)
        for i in range(k):
            for j in range(k):
                if i == j or amt[i] - eps < lower[i] or amt[j] + eps > eff_upper[j]:
                    continue
                alt = amt.copy()
                alt[i] -= eps
                alt[j] += eps
                alt_util = float(np.sum(c * np.log1p((alt - lower) / d)))
                assert alt_util <= our_util + 1e-11
        if budget <= sum_hi:
            assert math.isclose(surplus, 0.0, abs_tol=1e-7)


# ---- Mathematical properties: monotonicity, symmetry, scaling, chunk invariance ----


def test_solver_monotonicity_symmetry_scaling_and_chunks() -> None:
    rng = np.random.default_rng(77)
    n, k = 300, 5
    lower = rng.uniform(10.0, 50.0, size=(n, k))
    upper = lower + rng.uniform(30.0, 200.0, size=(n, k))
    half = lower + rng.uniform(0.05, 0.45, size=(n, k)) * (upper - lower)
    weights = rng.dirichlet(np.ones(k), size=n)
    _a, d, ln1pa, _z = curve_params(lower, upper, half)
    c = weights / ln1pa

    sum_lo = lower.sum(axis=1)
    sum_hi = upper.sum(axis=1)
    budget = sum_lo + rng.uniform(0.05, 0.95, size=n) * (sum_hi - sum_lo)

    # Chunk-size invariance: bit-identical between chunk_size=1, 7, 2048.
    b_full = solve_batch(budget, lower, upper, c, d, chunk_size=2048)
    b_tiny = solve_batch(budget, lower, upper, c, d, chunk_size=7)
    b_one = solve_batch(budget, lower, upper, c, d, chunk_size=1)
    assert np.array_equal(b_full.amounts, b_tiny.amounts)
    assert np.array_equal(b_full.amounts, b_one.amounts)
    assert np.array_equal(b_full.feasible, b_one.feasible)
    assert np.array_equal(b_full.surplus, b_one.surplus)

    # Monotonicity in R: increasing budget never decreases any category's allocation.
    b_more = solve_batch(budget + 10.0, lower, upper, c, d)
    assert np.all(b_more.amounts >= b_full.amounts - 1e-10)

    # Monotonicity in weight: increasing category 0's weight (fixing total budget) never reduces it.
    w_boost = weights.copy()
    w_boost[:, 0] *= 1.5
    w_boost = w_boost / w_boost.sum(axis=1, keepdims=True)
    b_wboost = solve_batch(budget, lower, upper, w_boost / ln1pa, d)
    assert np.all(b_wboost.amounts[:, 0] >= b_full.amounts[:, 0] - 1e-10)

    # Scaling invariance: multiply R, lower, upper, d by alpha=3.5 -> amounts scale by 3.5.
    alpha = 3.5
    b_scaled = solve_batch(budget * alpha, lower * alpha, upper * alpha, c, d * alpha)
    assert np.allclose(b_scaled.amounts, b_full.amounts * alpha, rtol=1e-11, atol=1e-11)

    # Symmetry: identical categories get identical allocations regardless of index.
    lo_sym = np.array([10.0, 10.0, 10.0])
    hi_sym = np.array([100.0, 100.0, 100.0])
    _a, d_s, ln_s, _z = curve_params(lo_sym, hi_sym, np.array([35.0, 35.0, 35.0]))
    c_s = np.full(3, 1.0 / 3.0) / ln_s
    amt_s, _, _, _ = solve_single(150.0, lo_sym, hi_sym, c_s, d_s)
    assert np.allclose(amt_s, [50.0, 50.0, 50.0], atol=1e-9)

    # Weight=0 category always stays at lower even when extra budget exists.
    c_z = c_s.copy()
    c_z[1] = 0.0
    amt_z, feas_z, surp_z, _ = solve_single(150.0, lo_sym, hi_sym, c_z, d_s)
    assert feas_z and math.isclose(amt_z[1], 10.0, abs_tol=1e-9)
    assert math.isclose(surp_z, 0.0, abs_tol=1e-9)
    assert math.isclose(amt_z[0] + amt_z[2], 140.0, abs_tol=1e-7)

    # Non-binding upper bound invariance.
    amt_hi, _, _, _ = solve_single(80.0, lo_sym, np.array([100.0, 100.0, 100.0]), c_s, d_s)
    assert np.all(amt_hi < 99.0)
    _a2, d_big, ln_big, _ = curve_params(
        lo_sym, np.array([150.0, 150.0, 150.0]), np.array([35.0, 35.0, 35.0])
    )
    amt_wide, _, _, _ = solve_single(80.0, lo_sym, np.array([150.0, 150.0, 150.0]), c_s, d_s)
    assert np.allclose(amt_hi, amt_wide, atol=1e-9)
    assert np.all(d_big > 0) and np.all(ln_big > 0)


def test_center_no_choice_worked_example_through_solve_batch() -> None:
    model = make(MONTHLY_NO_CHOICE)
    centrals = evaluate_central(model)
    assert len(centrals) == 1
    c0 = centrals[0]
    assert c0.feasible
    assert np.allclose(c0.amounts, [76_000.0, 24_000.0], atol=1e-6)
    assert c0.utility is not None and math.isclose(c0.utility, 0.7442, abs_tol=1e-4)

    # Random permutation invariance of categories list order
    rng = random.Random(9)
    cats = list(MONTHLY_NO_CHOICE["categories"])
    rng.shuffle(cats)
    m_shuf = make(MONTHLY_NO_CHOICE, categories=cats)
    c_shuf = evaluate_central(m_shuf)[0]
    food_orig = c0.amounts[0]
    food_idx = [cat.id for cat in m_shuf.flexible()].index("food")
    assert math.isclose(c_shuf.amounts[food_idx], food_orig, rel_tol=1e-12)


# ---- Weights so far apart that a breakpoint ``d / c`` leaves what a float holds ----


def test_extremely_small_weight_still_receives_the_rest_of_the_budget() -> None:
    lower = np.array([10.0, 10.0])
    upper = np.array([110.0, 110.0])
    d = np.array([50.0, 50.0])
    c = np.array([1e-315, 1.0])
    # The second category is filled first; what is left goes to the first, nothing vanishes.
    amt, feas, surplus, _wl = solve_single(150.0, lower, upper, c, d)
    assert feas and surplus == 0.0
    assert math.isclose(float(amt.sum()), 150.0, rel_tol=1e-12)
    assert math.isclose(amt[1], 110.0, rel_tol=1e-12)
    assert math.isclose(amt[0], 40.0, rel_tol=1e-9)


def test_three_tiers_of_weight_fill_in_order_and_conserve_the_budget() -> None:
    lower = np.zeros(3)
    upper = np.full(3, 100.0)
    d = np.full(3, 40.0)
    c = np.array([1.0, 1e-180, 1e-315])
    for budget, expected in [(150.0, [100.0, 50.0, 0.0]), (250.0, [100.0, 100.0, 50.0])]:
        amt, feas, surplus, _wl = solve_single(budget, lower, upper, c, d)
        assert feas and surplus == 0.0
        assert math.isclose(float(amt.sum()), budget, rel_tol=1e-12)
        assert np.allclose(amt, expected, rtol=1e-9, atol=1e-9)


def test_the_logarithmic_fallback_agrees_with_the_ordinary_solver() -> None:
    from quanheng.allocation.curve import _solve_row_in_logs

    rng = np.random.default_rng(2024)
    for _ in range(200):
        k = int(rng.integers(2, 7))
        lower = rng.uniform(0.0, 100.0, size=k)
        upper = lower + rng.uniform(10.0, 300.0, size=k)
        half = lower + rng.uniform(0.02, 0.48, size=k) * (upper - lower)
        w = rng.dirichlet(np.ones(k))
        _a, d, ln1pa, _z = curve_params(lower, upper, half)
        c = w / ln1pa
        budget = float(rng.uniform(lower.sum() + 1.0, upper.sum() - 1.0))
        ordinary, _f, _s, level = solve_single(budget, lower, upper, c, d)
        in_logs, log_level = _solve_row_in_logs(budget, lower, upper, c, d)
        assert np.allclose(in_logs, ordinary, rtol=1e-9, atol=1e-9)
        assert math.isclose(log_level, level, rel_tol=1e-6)


def test_midpoint_overflow_falls_back_to_log_solver_and_conserves_budget() -> None:
    lower = np.array([0.0, 0.0])
    upper = np.array([1e15, 1e15])
    half = np.array([0.49e15, 0.49e15])
    _a, d, ln1pa, _z = curve_params(lower, upper, half)
    c = np.array([1e-293, 1.0]) / ln1pa
    amt, feas, surplus, _wl = solve_single(1.5e15, lower, upper, c, d)
    assert feas and surplus == 0.0
    assert np.all(np.isfinite(amt))
    assert math.isclose(float(amt.sum()), 1.5e15, rel_tol=1e-12)
    assert math.isclose(amt[0], 0.5e15, rel_tol=1e-12)


def test_curve_utility_near_zero_below_lower_stays_finite() -> None:
    _a, d, ln1pa, zero = curve_params(10000.0, 10832.986, 10408.16314)
    u = float(curve_utility(zero + 1e-6, 10000.0, d, ln1pa))
    assert math.isfinite(u) and u < 0.0
