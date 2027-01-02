"""Tests for Gaussian-Copula MMI-PID (jnwb.connectivity._pid)."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

import jnwb


def _gaussian_mi_bits(cov: np.ndarray, idx_a: list[int], idx_b: list[int]) -> float:
    """Exact Gaussian mutual information I(A; B) in bits from covariance matrix."""
    sa = cov[np.ix_(idx_a, idx_a)]
    sb = cov[np.ix_(idx_b, idx_b)]
    sab = cov[np.ix_(idx_a + idx_b, idx_a + idx_b)]
    _, ld_a = np.linalg.slogdet(sa)
    _, ld_b = np.linalg.slogdet(sb)
    _, ld_ab = np.linalg.slogdet(sab)
    return float((ld_a + ld_b - ld_ab) / (2.0 * math.log(2.0)))


def test_pid_analytical_oracles_redundancy_unique_and_synergy():
    rng = np.random.default_rng(101)
    n = 4000

    # (a) Pure redundancy: X1 = Y + e1, X2 = Y + e2 (equal SNR)
    y = rng.standard_normal(n)
    x1 = y + 0.5 * rng.standard_normal(n)
    x2 = y + 0.5 * rng.standard_normal(n)
    cov_red = np.array([
        [1.25, 1.00, 1.00],
        [1.00, 1.25, 1.00],
        [1.00, 1.00, 1.00],
    ])
    i1_exp = _gaussian_mi_bits(cov_red, [0], [2])
    i2_exp = _gaussian_mi_bits(cov_red, [1], [2])
    i12_exp = _gaussian_mi_bits(cov_red, [0, 1], [2])
    r_red = jnwb.partial_information_decomposition(
        x1, x2, y, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert abs(r_red.mi_x1 - i1_exp) < 0.06
    assert abs(r_red.mi_x2 - i2_exp) < 0.06
    assert abs(r_red.total_mi - i12_exp) < 0.06
    assert r_red.redundancy > 0.85
    assert r_red.unique_1 < 0.06
    assert r_red.unique_2 < 0.06
    assert r_red.co_information > 0.5

    # (a2) Exact duplicate X2 == X1 tests cross-source collinearity reduction!
    r_dup = jnwb.partial_information_decomposition(
        x1, x1.copy(), y, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert not r_dup.is_degenerate
    assert r_dup.diagnostics["cross_source_collinear_dropped"] is True
    assert r_dup.diagnostics["rank_x12"] == 1
    np.testing.assert_allclose(r_dup.total_mi, r_dup.mi_x1, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r_dup.redundancy, r_dup.mi_x1, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r_dup.unique_1, 0.0, atol=1e-12)
    np.testing.assert_allclose(r_dup.unique_2, 0.0, atol=1e-12)
    np.testing.assert_allclose(r_dup.synergy, 0.0, atol=1e-12)

    # (b) Pure unique: X1 = Y + 0.5*e, X2 independent
    x2_ind = rng.standard_normal(n)
    r_uniq = jnwb.partial_information_decomposition(
        x1, x2_ind, y, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_uniq.unique_1 > 0.90
    assert abs(r_uniq.redundancy) < 0.03
    assert abs(r_uniq.unique_2) < 0.03
    assert abs(r_uniq.synergy) < 0.03

    # (c) Suppressor synergy: X1 = Y + 2*Z + 0.2*e, X2 = Z
    z = rng.standard_normal(n)
    y_s = rng.standard_normal(n)
    x1_s = y_s + 2.0 * z + 0.2 * rng.standard_normal(n)
    cov_sup = np.array([
        [5.04, 2.0, 1.0],
        [2.0,  1.0, 0.0],
        [1.0,  0.0, 1.0],
    ])
    syn_exp = _gaussian_mi_bits(cov_sup, [0, 1], [2]) - max(
        _gaussian_mi_bits(cov_sup, [0], [2]), _gaussian_mi_bits(cov_sup, [1], [2])
    )
    r_sup = jnwb.partial_information_decomposition(
        x1_s, z, y_s, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert abs(r_sup.synergy - syn_exp) < 0.15
    assert r_sup.net_synergy > 1.0
    assert r_sup.co_information < -1.0

    # (d) Symmetric anti-correlated synergy: rho(X1, X2) = -0.7, Y = X1 + X2 + 0.2*e
    cov_x = np.array([[1.0, -0.7], [-0.7, 1.0]])
    x12 = rng.multivariate_normal([0.0, 0.0], cov_x, size=n)
    y_ac = x12[:, 0] + x12[:, 1] + 0.2 * rng.standard_normal(n)
    r_ac = jnwb.partial_information_decomposition(
        x12[:, 0], x12[:, 1], y_ac, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_ac.synergy > 0.70
    assert r_ac.net_synergy > 0.50


def test_pid_identities_swap_symmetry_gcmi_parity_and_monotonic_invariance():
    rng = np.random.default_rng(7)
    n = 300
    x1 = rng.normal(size=(n, 2))
    x2 = rng.normal(size=(n, 2))
    y = (x1[:, 0] + 0.7 * x2[:, 0] + 0.5 * rng.normal(size=n))[:, None]

    r12 = jnwb.partial_information_decomposition(
        x1, x2, y, n_surrogates=0, rng=0, signal_class="lfp",
    )
    r21 = jnwb.partial_information_decomposition(
        x2, x1, y, n_surrogates=0, rng=0, signal_class="lfp",
    )

    # Exact algebraic identities
    np.testing.assert_allclose(
        r12.total_mi,
        r12.redundancy + r12.unique_1 + r12.unique_2 + r12.synergy,
        rtol=1e-12, atol=1e-12,
    )
    np.testing.assert_allclose(r12.mi_x1, r12.redundancy + r12.unique_1, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.mi_x2, r12.redundancy + r12.unique_2, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.co_information, r12.redundancy - r12.synergy, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.net_synergy, -r12.co_information, rtol=1e-12, atol=1e-12)

    # Uncorrected plug-in atoms non-negative up to floating-point rounding
    for val in (
        r12.redundancy_uncorrected,
        r12.unique_1_uncorrected,
        r12.unique_2_uncorrected,
        r12.synergy_uncorrected,
    ):
        assert val >= -1e-12

    # Swap symmetry
    np.testing.assert_allclose(r12.total_mi, r21.total_mi, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.redundancy, r21.redundancy, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.unique_1, r21.unique_2, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.unique_2, r21.unique_1, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.synergy, r21.synergy, rtol=1e-12, atol=1e-12)

    # Exact parity with gaussian_copula_mi
    g1 = jnwb.gaussian_copula_mi(x1, y, n_surrogates=0, rng=0, signal_class="lfp")
    g2 = jnwb.gaussian_copula_mi(x2, y, n_surrogates=0, rng=0, signal_class="lfp")
    g_cond = jnwb.gaussian_copula_mi(x1, y, z=x2, n_surrogates=0, rng=0, signal_class="lfp")
    np.testing.assert_allclose(r12.mi_x1, g1.mi_bits, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r12.mi_x2, g2.mi_bits, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(
        r12.co_information, g_cond.interaction_information_bits, rtol=1e-11, atol=1e-11
    )

    # Exact monotonic invariance
    r_mono = jnwb.partial_information_decomposition(
        np.exp(x1 * 0.5),
        x2 ** 3,
        np.sinh(y),
        n_surrogates=0,
        rng=0,
        signal_class="lfp",
    )
    np.testing.assert_allclose(r_mono.total_mi, r12.total_mi, rtol=1e-11, atol=1e-11)
    np.testing.assert_allclose(r_mono.redundancy, r12.redundancy, rtol=1e-11, atol=1e-11)
    np.testing.assert_allclose(r_mono.synergy, r12.synergy, rtol=1e-11, atol=1e-11)


def test_pid_discrete_target_degeneracy_and_near_deterministic():
    rng = np.random.default_rng(19)
    n = 400
    labels = np.repeat(["A", "B"], n // 2)
    sign = np.where(labels == "A", -1.0, 1.0)

    # Redundant discrete coding
    x1 = sign + 0.6 * rng.standard_normal(n)
    x2 = sign + 0.6 * rng.standard_normal(n)
    r_disc = jnwb.partial_information_decomposition(
        x1, x2, labels, y_type="discrete", n_surrogates=29, rng=42, signal_class="lfp",
    )
    assert r_disc.y_type == "discrete"
    assert r_disc.n_classes == 2
    assert r_disc.redundancy > 0.3
    assert r_disc.p_total is not None and r_disc.p_total < 0.05
    assert r_disc.p_redundancy is not None and r_disc.p_redundancy < 0.05

    # One constant source is NOT degenerate
    const = np.full(n, 0.3)
    r_one = jnwb.partial_information_decomposition(
        const, x2, labels, y_type="discrete", n_surrogates=0, rng=0, signal_class="lfp",
    )
    assert not r_one.is_degenerate
    assert r_one.mi_x1 == 0.0
    assert r_one.redundancy == 0.0
    assert r_one.unique_1 == 0.0
    assert r_one.synergy == 0.0
    np.testing.assert_allclose(r_one.unique_2, r_one.mi_x2, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(r_one.total_mi, r_one.mi_x2, rtol=1e-12, atol=1e-12)

    # Both constant sources -> degenerate
    r_deg = jnwb.partial_information_decomposition(
        const, const, labels, y_type="discrete", n_surrogates=5, rng=0, signal_class="lfp",
    )
    assert r_deg.is_degenerate
    assert r_deg.total_mi == 0.0
    assert np.isnan(r_deg.p_total)
    assert r_deg.diagnostics["reason"] == "constant_sources"

    # Near-deterministic y == [a, b] -> both marginals and joint are +inf
    a = rng.standard_normal(120)
    b = rng.standard_normal(120)
    y_pair = np.column_stack([a, b])
    r_inf = jnwb.partial_information_decomposition(
        a, b, y_pair, n_surrogates=9, rng=0, signal_class="generic",
    )
    assert r_inf.diagnostics["near_deterministic"] is True
    assert np.isposinf(r_inf.total_mi)
    assert np.isposinf(r_inf.mi_x1) and np.isposinf(r_inf.mi_x2)
    assert np.isposinf(r_inf.redundancy)
    assert np.isnan(r_inf.synergy)
    assert r_inf.p_total == pytest.approx(0.1)

    # One near-deterministic marginal: y == a -> i1 == inf, i2 finite
    r_inf1 = jnwb.partial_information_decomposition(
        a, b, a, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_inf1.diagnostics["near_deterministic"] is True
    assert np.isposinf(r_inf1.total_mi)
    assert np.isposinf(r_inf1.mi_x1)
    assert np.isfinite(r_inf1.mi_x2)
    assert np.isposinf(r_inf1.unique_1)
    assert r_inf1.unique_2 == 0.0
    assert np.isnan(r_inf1.synergy)

    # Direct unit test of _phipson_smyth_stat with finite obs and +/-inf draws.
    from jnwb.connectivity._pid import _phipson_smyth_stat

    draws_pos = np.array([np.inf, 2.0, 2.0, 2.0, 2.0])
    assert _phipson_smyth_stat(1.0, draws_pos, "two-sided") == pytest.approx(2.0 / 6.0)
    assert _phipson_smyth_stat(1.0, draws_pos, "greater") == pytest.approx(1.0)
    draws_mix = np.array([np.inf, np.inf, np.inf, np.inf, np.inf, 2.0, 2.0, 2.0, 2.0, 2.0])
    assert _phipson_smyth_stat(1.0, draws_mix, "two-sided") == pytest.approx(2.0 / 11.0)

    # Partial multivariate overlap: x1=[a, b], x2=[b, c] -> rank_x12 == 3.
    c = rng.standard_normal(120)
    r_ov = jnwb.partial_information_decomposition(
        np.column_stack([a, b]),
        np.column_stack([b, c]),
        a + c + 0.5 * rng.standard_normal(120),
        bias_correct=False,
        n_surrogates=0,
        rng=0,
    )
    assert r_ov.diagnostics["rank_x12"] == 3
    assert r_ov.diagnostics["cross_source_collinear_dropped"] is True
    assert r_ov.params["signal_class"] is None
    assert r_ov.bias_corrected is False

    # One constant source under null with negative finite-sample bias-corrected MI.
    g_neg = np.random.default_rng(1)
    x2_null = g_neg.standard_normal(40)
    y_null = g_neg.standard_normal(40)
    found_neg = False
    for s in range(20):
        gg = np.random.default_rng(100 + s)
        x2_t = gg.standard_normal(40)
        y_t = gg.standard_normal(40)
        res_c = jnwb.partial_information_decomposition(
            np.full(40, 0.3), x2_t, y_t, bias_correct=True, n_surrogates=0, rng=0, signal_class="generic",
        )
        if res_c.mi_x2 < 0.0:
            found_neg = True
            assert res_c.redundancy == 0.0
            assert res_c.unique_1 == 0.0
            assert res_c.synergy == 0.0
            assert res_c.unique_2 == res_c.mi_x2
            break
    assert found_neg
    _ = (x2_null, y_null)


def test_pid_surrogates_groups_calibration_replay_and_json():
    # Multi-seed global null FPR check
    rejects = 0
    for s in range(30):
        g = np.random.default_rng(500 + s)
        x1 = g.standard_normal(60)
        x2 = g.standard_normal(60)
        y = g.standard_normal(60)
        res = jnwb.partial_information_decomposition(
            x1, x2, y, n_surrogates=39, rng=900 + s, signal_class="generic",
        )
        assert res.p_total is not None
        if res.p_total <= 0.05:
            rejects += 1
    assert rejects <= 5  # nominal ~1.5/30

    # Grouped circular-shift surrogate + RNG replay + strict JSON round-trip
    rng = np.random.default_rng(3)
    x1 = rng.standard_normal((40, 2))
    x2 = rng.standard_normal((40, 2))
    y = x1[:, 0] + x2[:, 0] + 0.5 * rng.standard_normal(40)
    groups = np.repeat(["g0", "g1"], 20)
    r1 = jnwb.partial_information_decomposition(
        x1, x2, y, groups=groups, surrogate_method="circular_shift",
        n_surrogates=19, rng=77, signal_class="ieeg",
    )
    r2 = jnwb.partial_information_decomposition(
        x1, x2, y, groups=groups, surrogate_method="circular_shift",
        n_surrogates=19, rng=r1.seed_entropy, signal_class="ieeg",
    )
    assert r1.seed_entropy == r1.params["surrogate_seed_entropy"]
    assert r1.params["signal_class"] == "ieeg"
    assert r1["synergy"] == r2["synergy"]
    assert r1["p_total"] == r2["p_total"]
    payload = r1.to_dict()
    parsed = json.loads(json.dumps(payload, allow_nan=False))
    assert parsed["total_mi"] == pytest.approx(r1.total_mi)


def test_pid_validation_errors():
    rng = np.random.default_rng(0)
    x1 = rng.standard_normal(20)
    x2 = rng.standard_normal(20)
    y = rng.standard_normal(20)
    with pytest.raises(TypeError):
        jnwb.partial_information_decomposition(x1, x2, y)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.partial_information_decomposition(x1, x2, y, n_surrogates=0, rng=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(x1, x2, y, y_type="bad", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(x1, x2, y, bias_correct=1, n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(x1, x2, y, surrogate_method="bad", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(x1, x2[:-1], y, n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(x1, x2, y[:-1], n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(np.ma.array(x1), x2, y, n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(pd.DataFrame({"a": x1}), x2, y, n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(x1.astype(np.complex128), x2, y, n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.partial_information_decomposition(np.zeros(20, dtype=bool), x2, y, n_surrogates=0)
    # Insufficient DOF (rank_x12=4, rank_y=1, margin=1 -> need > 6)
    with pytest.raises(ValueError, match="insufficient observations"):
        jnwb.partial_information_decomposition(
            rng.standard_normal((6, 2)),
            rng.standard_normal((6, 2)),
            rng.standard_normal(6),
            n_surrogates=0,
        )
    # Trivial groups with n_surrogates > 0
    with pytest.raises(ValueError, match="stratum"):
        jnwb.partial_information_decomposition(
            x1, x2, y, groups=np.arange(20), n_surrogates=5,
        )
