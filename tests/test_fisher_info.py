"""Tests for :func:`jnwb.decoding.fisher_information`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from jnwb import FisherInformationResult, fisher_information


def test_exact_unbiasedness_and_analytical_se_equal_and_unequal_n() -> None:
    rng = np.random.default_rng(2027)
    p = 6
    # Correlated SPD covariance + known mean shift dmu.
    a = rng.normal(size=(p, p))
    cov = a @ a.T / p + 0.5 * np.eye(p)
    chol = np.linalg.cholesky(cov)
    dmu = rng.normal(size=p) * 0.5
    i_true = float(dmu @ np.linalg.solve(cov, dmu))

    for n0, n1 in ((25, 25), (18, 36)):
        n_rep = 300
        est_bc = np.empty(n_rep)
        est_naive = np.empty(n_rep)
        est_se = np.empty(n_rep)
        labels = np.array([0] * n0 + [1] * n1)
        for r in range(n_rep):
            x0 = rng.normal(size=(n0, p)) @ chol.T
            x1 = rng.normal(size=(n1, p)) @ chol.T + dmu[None, :]
            res = fisher_information(
                np.vstack([x0, x1]), labels, n_permutations=0, signal_class="generic"
            )
            assert isinstance(res, FisherInformationResult)
            assert res.is_bias_corrected is True
            est_bc[r] = res.fisher_info
            est_naive[r] = res.fisher_info_naive
            assert res.analytical_se is not None and res.analytical_ci is not None
            est_se[r] = res.analytical_se

        # Bias-corrected matches true Fisher info far closer than positively biased naive plug-in.
        assert abs(float(np.mean(est_bc)) - i_true) < 0.25
        assert float(np.mean(est_naive)) > i_true + 0.4
        # Analytical SE matches empirical SD within 20%.
        emp_sd = float(np.std(est_bc, ddof=1))
        assert float(np.mean(est_se)) == pytest.approx(emp_sd, rel=0.20)


def test_differential_correlations_vs_beneficial_orthogonal_and_scaling() -> None:
    rng = np.random.default_rng(101)
    p = 20
    n0 = n1 = 120
    labels = np.array([0] * n0 + [1] * n1)
    u = np.ones(p) / math.sqrt(p)
    dmu = 2.0 * u

    # 1. Information-limiting differential correlations: Sigma = I + 3.0 * u u^T.
    cov_lim = np.eye(p) + 3.0 * np.outer(u, u)
    chol_lim = np.linalg.cholesky(cov_lim)
    x_lim = np.vstack(
        [rng.normal(size=(n0, p)) @ chol_lim.T, rng.normal(size=(n1, p)) @ chol_lim.T + dmu]
    )
    r_lim = fisher_information(
        x_lim, labels, subset_sizes=[4, 8, 14, 20], n_subsets=20,
        n_permutations=49, rng=7, signal_class="spikes",
    )
    assert r_lim.fisher_info < r_lim.fisher_info_shuffled
    assert r_lim.correlation_ratio < 0.6
    assert r_lim.signal_noise_cosines[0] > 0.90
    assert r_lim.p_value is not None and r_lim.p_value == pytest.approx(0.02)
    assert r_lim.scaling_curve is not None
    assert r_lim.scaling_curve[20]["sem_fisher_info"] == 0.0
    assert r_lim.scaling_curve[20]["mean_fisher_info"] < r_lim.scaling_curve[20]["mean_shuffled"]

    # 2. Beneficial correlations orthogonal to signal (high common noise along v_perp != u).
    v_perp = np.tile([1.0, -1.0], p // 2) / math.sqrt(p)
    cov_ben = 0.2 * np.eye(p) + 5.0 * np.outer(v_perp, v_perp)
    chol_ben = np.linalg.cholesky(cov_ben)
    x_ben = np.vstack(
        [rng.normal(size=(n0, p)) @ chol_ben.T, rng.normal(size=(n1, p)) @ chol_ben.T + dmu]
    )
    r_ben = fisher_information(x_ben, labels, n_permutations=0, signal_class="spikes")
    assert r_ben.fisher_info > r_ben.fisher_info_shuffled * 1.5
    assert r_ben.correlation_ratio > 1.5
    assert r_ben.signal_noise_cosines[0] < 0.25


def test_delta_s_shrinkage_extreme_scales_degenerate_and_json() -> None:
    rng = np.random.default_rng(77)
    n0 = n1 = 30
    p = 8
    labels = np.array([0] * n0 + [1] * n1)
    x = rng.normal(size=(n0 + n1, p))
    x[n0:] += 0.4

    r1 = fisher_information(x, labels, delta_s=1.0, n_permutations=19, rng=42, signal_class="generic")
    r2 = fisher_information(x, labels, delta_s=2.0, n_permutations=19, rng=42, signal_class="generic")
    assert r2.fisher_info == pytest.approx(r1.fisher_info / 4.0, rel=1e-12)
    assert r2.fisher_info_shuffled == pytest.approx(r1.fisher_info_shuffled / 4.0, rel=1e-12)

    # Extreme scales (1e-100, 1e100, 1e308) preserve exact Fisher info invariance.
    for fac in (1e-100, 1e100):
        rs = fisher_information(x * fac, labels, n_permutations=0, signal_class="generic")
        assert rs.fisher_info == pytest.approx(r1.fisher_info, rel=1e-10)
        assert rs.fisher_info_shuffled == pytest.approx(r1.fisher_info_shuffled, rel=1e-10)
    x_308 = x / float(np.max(np.abs(x))) * 1e308
    r_308 = fisher_information(x_308, labels, n_permutations=0, signal_class="generic")
    assert r_308.fisher_info == pytest.approx(r1.fisher_info, rel=1e-10)
    assert r_308.fisher_info_shuffled == pytest.approx(r1.fisher_info_shuffled, rel=1e-10)
    np.testing.assert_allclose(r_308.signal_noise_cosines, r1.signal_noise_cosines, atol=1e-10)
    np.testing.assert_allclose(r_308.info_per_noise_mode, r1.info_per_noise_mode, rtol=1e-10)
    assert not np.any(np.isnan(r_308.noise_eigenvalues))

    # Mixed extreme per-feature scales (1e-200 beside 1e200) stay exact and active.
    x_mix = x.copy()
    x_mix[:, 0] *= 1e-200
    x_mix[:, 1] *= 1e200
    r_mix = fisher_information(x_mix, labels, n_permutations=0, signal_class="generic")
    assert r_mix.n_active_features == p
    assert r_mix.fisher_info == pytest.approx(r1.fisher_info, rel=1e-10)
    assert r_mix.fisher_info_shuffled == pytest.approx(r1.fisher_info_shuffled, rel=1e-10)

    # Multi-scale unregularized features (var 1.0 vs 1e-14) stay non-singular in corr space.
    x_ms = x.copy()
    x_ms[:, -1] *= 1e-7
    r_ms = fisher_information(x_ms, labels, n_permutations=0, signal_class="generic")
    assert r_ms.is_degenerate is False
    assert r_ms.fisher_info == pytest.approx(r1.fisher_info, rel=1e-10)

    # Singular covariance with Ledoit-Wolf lam==0.0 must flag singular_covariance (not ~1e10).
    x_sing = np.array([[0.0, 0.0], [2.0, 2.0], [1.0, 1.5], [3.0, 3.5]])
    r_sing = fisher_information(
        x_sing, np.array([0, 0, 1, 1]), shrinkage="ledoit_wolf", n_permutations=0,
        signal_class="generic",
    )
    assert r_sing.is_degenerate is True
    assert r_sing.diagnostics["reason"] == "singular_covariance"
    assert math.isnan(r_sing.fisher_info)

    # nu == 2 with shrinkage leaves shuffled estimator NaN (E[1/chi2_2] diverges).
    r_nu2 = fisher_information(
        rng.normal(size=(4, 3)), np.array([0, 0, 1, 1]), shrinkage=0.5, n_permutations=5,
        rng=3, signal_class="generic",
    )
    assert math.isnan(r_nu2.fisher_info_shuffled)
    assert math.isnan(r_nu2.correlation_ratio)
    assert r_nu2.p_value_shuffled is not None and math.isnan(r_nu2.p_value_shuffled)

    # Noiseless separating feature (0.3 vs 0.7) flags noiseless_separation instead of dropping.
    x_sep = rng.normal(size=(20, 4))
    x_sep[:10, 0] = 0.3
    x_sep[10:, 0] = 0.7
    r_sep = fisher_information(x_sep, np.repeat([0, 1], 10), n_permutations=0, signal_class="generic")
    assert r_sep.is_degenerate is True
    assert r_sep.diagnostics["reason"] == "noiseless_separation"

    # Single-class constant feature (0.3 in class 0, varying in class 1) stays clean.
    x_sc1 = x.copy()
    x_sc1[:n0, 0] = 0.3
    r_sc1 = fisher_information(x_sc1, labels, n_permutations=0, signal_class="generic")
    assert r_sc1.is_degenerate is False and math.isfinite(r_sc1.fisher_info)

    # subset_sizes accepts 1-D numpy array & n_permutations=1 / n_subsets=1 work cleanly.
    r_arr = fisher_information(
        x, labels, subset_sizes=np.array([4, 8]), n_subsets=1, n_permutations=1, rng=7,
        signal_class="generic",
    )
    assert r_arr.scaling_curve is not None and set(r_arr.scaling_curve.keys()) == {4, 8}
    assert r_arr.p_value is not None and math.isfinite(r_arr.p_value)

    # shrinkage=0.0 matches 'none'.
    r_s0 = fisher_information(x, labels, shrinkage=0.0, n_permutations=0, signal_class="generic")
    assert r_s0.is_bias_corrected is True
    assert r_s0.fisher_info == pytest.approx(r1.fisher_info, rel=1e-12)

    # High-dimensional p > N works cleanly with shrinkage="ledoit_wolf" (uncorrected).
    x_hi = rng.normal(size=(20, 40))
    y_hi = np.repeat([0, 1], 10)
    r_lw = fisher_information(
        x_hi, y_hi, shrinkage="ledoit_wolf", n_permutations=19, rng=5, signal_class="lfp"
    )
    assert r_lw.is_bias_corrected is False
    assert r_lw.analytical_se is None and r_lw.analytical_ci is None
    assert 0.0 <= r_lw.shrinkage_intensity <= 1.0
    assert math.isfinite(r_lw.fisher_info)

    # Constant input -> clean degenerate return.
    r_deg = fisher_information(
        np.full((12, 4), 0.3), np.repeat([0, 1], 6), n_permutations=5, signal_class="generic"
    )
    assert r_deg.is_degenerate is True
    assert r_deg.diagnostics["reason"] == "zero_within_class_variance"
    assert math.isnan(r_deg.fisher_info)

    # RNG entropy replay & JSON round-trip.
    rn = fisher_information(
        x, labels, subset_sizes=[4, 8], n_subsets=10, n_permutations=19, rng=None,
        signal_class="generic",
    )
    rr = fisher_information(
        x, labels, subset_sizes=[4, 8], n_subsets=10, n_permutations=19, rng=rn.seed_entropy,
        signal_class="generic",
    )
    assert rn.p_value == rr.p_value
    assert rn["fisher_info"] == rn.fisher_info
    decoded = json.loads(json.dumps(rn.to_dict()))
    assert decoded["fisher_info"] == pytest.approx(rn.fisher_info, rel=1e-12)


def test_null_fpr_and_invalid_inputs() -> None:
    # Null FPR check across 40 independent datasets.
    fp = 0
    for seed in range(40):
        g = np.random.default_rng(500 + seed)
        xn = g.normal(size=(40, 5))
        yn = np.repeat([0, 1], 20)
        res = fisher_information(xn, yn, n_permutations=49, rng=seed, signal_class="generic")
        if res.p_value is not None and res.p_value <= 0.05:
            fp += 1
    assert fp <= 6

    x = np.random.default_rng(1).normal(size=(20, 4))
    y = np.repeat([0, 1], 10)
    with pytest.raises(TypeError):
        fisher_information(x, y, signal_class="generic")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        fisher_information(x, y, n_permutations=0, rng=1.5, signal_class="generic")
    with pytest.raises(ValueError, match="non-finite"):
        xb = x.copy()
        xb[0, 0] = np.nan
        fisher_information(xb, y, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="boolean"):
        fisher_information(np.ones((10, 3), dtype=bool), np.repeat([0, 1], 5), n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="real numeric"):
        fisher_information(x + 1j, y, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="2-D"):
        fisher_information(pd.DataFrame(x), y, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="at least 2 distinct"):
        fisher_information(x, np.zeros(20), n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="exactly 2"):
        fisher_information(x, np.resize([0, 1, 2], 20), n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="at least 2 trials"):
        y_bad = np.zeros(20, dtype=int)
        y_bad[0] = 1
        fisher_information(x, y_bad, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="ledoit_wolf"):
        fisher_information(x[:6], np.repeat([0, 1], 3), n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="delta_s"):
        fisher_information(x, y, delta_s=0.0, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="underflows or overflows"):
        fisher_information(x, y, delta_s=1e-200, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="underflows or overflows"):
        fisher_information(x, y, delta_s=1e-160, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="underflows or overflows"):
        fisher_information(x, y, delta_s=1e200, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="labels"):
        fisher_information(
            x, np.ma.masked_array(y, mask=np.zeros_like(y, dtype=bool)),
            n_permutations=0, signal_class="generic",
        )
    with pytest.raises(ValueError, match="comparable"):
        fisher_information(
            x, np.array(["a", 1] * 10, dtype=object), n_permutations=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="subset_sizes"):
        fisher_information(
            np.full((12, 4), 0.3), np.repeat([0, 1], 6), subset_sizes=[], n_permutations=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError, match="shrinkage"):
        fisher_information(x, y, shrinkage=1.5, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="shrinkage"):
        fisher_information(x, y, shrinkage=True, n_permutations=0, signal_class="generic")
    with pytest.raises(ValueError, match="subset_sizes"):
        fisher_information(x, y, subset_sizes=[], n_permutations=0, signal_class="generic")
