"""Tests for jnwb.factor_analysis (shared-vs-private Gaussian Factor Analysis)."""

from __future__ import annotations

import numpy as np
import pytest

import jnwb
from jnwb import FactorAnalysisResult, factor_analysis


def test_fa_recovers_planted_shared_subspace_private_variances_and_exact_ll():
    """EM FA recovers planted low-rank shared covariance, private variances, and exact Gaussian LL."""
    rng = np.random.default_rng(2026)
    n_obs, p, q_true = 1500, 12, 3
    Q, _ = np.linalg.qr(rng.standard_normal((p, q_true)))
    L_true = Q * np.array([2.5, 1.8, 1.2])[None, :]
    psi_true = rng.uniform(0.3, 1.5, size=p)
    # Give neuron 0 huge private noise to prove FA separates private variance from shared modes
    psi_true[0] = 6.0

    Z = rng.standard_normal((n_obs, q_true))
    E = rng.standard_normal((n_obs, p)) * np.sqrt(psi_true)[None, :]
    X = Z @ L_true.T + E + rng.uniform(-5.0, 5.0, size=p)[None, :]

    res = factor_analysis(X, n_factors=q_true, n_folds=0, rng=0, signal_class="spikes")
    assert isinstance(res, FactorAnalysisResult)
    assert res.converged is True
    assert res.n_factors == q_true
    assert res.loadings.shape == (p, q_true)
    assert res.shared_basis.shape == (p, q_true)
    assert res.scores.shape == (n_obs, q_true)
    assert res.cv_log_likelihood_by_dim is None

    # Orthonormality of shared_basis and orthogonal columns of loadings
    np.testing.assert_allclose(res.shared_basis.T @ res.shared_basis, np.eye(q_true), atol=1e-12)
    gram = res.loadings.T @ res.loadings
    np.testing.assert_allclose(gram, np.diag(res.shared_eigenvalues), atol=1e-11)

    # Exact Gaussian log-likelihood parity against dense Sigma = L L^T + diag(psi)
    X_c = X - res.mean
    Sigma = res.loadings @ res.loadings.T + np.diag(res.private_variances)
    sign, logdet = np.linalg.slogdet(Sigma)
    assert sign > 0
    S = (X_c.T @ X_c) / n_obs
    ll_dense = -0.5 * n_obs * (p * np.log(2.0 * np.pi) + logdet + np.trace(np.linalg.solve(Sigma, S)))
    np.testing.assert_allclose(res.log_likelihood, ll_dense, rtol=1e-11, atol=1e-9)

    # Shared covariance recovery & private variance separation (neuron 0 high private noise recovered!)
    np.testing.assert_allclose(res.private_variances, psi_true, rtol=0.22, atol=0.35)
    # Principal angles between recovered shared_basis and true Q should be small
    cos_vals = np.linalg.svd(res.shared_basis.T @ Q, compute_uv=False)
    assert np.min(cos_vals) > 0.92
    assert res.effective_shared_dim == q_true
    assert res.shared_variance_fraction[0] < 0.35  # high private variance neuron has low shared fraction


def test_fa_cv_selects_true_shared_dimensionality_and_zero_for_independent_noise():
    """CV log-likelihood selects planted q=2 on correlated data and q=0 on independent noise."""
    rng = np.random.default_rng(17)
    n_obs, p = 500, 10
    Q, _ = np.linalg.qr(rng.standard_normal((p, 2)))
    L_true = Q * np.array([2.2, 1.6])[None, :]
    X_corr = rng.standard_normal((n_obs, 2)) @ L_true.T + rng.standard_normal((n_obs, p)) * 0.7

    res_corr = factor_analysis(
        X_corr, n_factors=[0, 1, 2, 3, 4], n_folds=5, rng=42, signal_class="lfp"
    )
    assert res_corr.n_factors == 2
    assert res_corr.cv_log_likelihood_by_dim is not None
    assert res_corr.cv_log_likelihood_by_dim[2] > res_corr.cv_log_likelihood_by_dim[0] + 100.0
    assert res_corr.diagnostics["one_se_n_factors"] == 2

    # Independent diagonal noise -> q=0 (zero shared factors) wins CV LL
    X_indep = rng.standard_normal((n_obs, p)) * rng.uniform(0.5, 3.0, size=p)[None, :]
    res_null = factor_analysis(
        X_indep, n_factors=[0, 1, 2, 3], n_folds=5, rng=42, signal_class="generic"
    )
    assert res_null.n_factors == 0
    assert res_null.loadings.shape == (p, 0)
    assert res_null.effective_shared_dim == 0
    np.testing.assert_array_equal(res_null.shared_variances, np.zeros(p))


def test_fa_grouped_cv_constant_feature_reproducibility_and_validation():
    """Grouped CV, constant column handling, reproducibility, dict access, and error guards."""
    rng = np.random.default_rng(9)
    n_trials, n_bins, p = 15, 20, 6
    groups = np.repeat(np.arange(n_trials), n_bins)
    X = rng.standard_normal((n_trials * n_bins, p))
    X[:, 2] = 5.0  # constant feature

    r1 = factor_analysis(X, n_factors=[0, 1, 2], n_folds=5, groups=groups, rng=7, signal_class="spikes")
    r2 = factor_analysis(X, n_factors=[0, 1, 2], n_folds=5, groups=groups, rng=r1.seed_entropy, signal_class="spikes")
    assert r1.n_factors == r2.n_factors
    np.testing.assert_allclose(r1.loadings, r2.loadings, rtol=0, atol=0)
    assert r1.diagnostics["n_constant_features"] == 1
    assert r1["n_factors"] == r1.n_factors
    assert "shared_basis" in r1.to_dict()

    with pytest.raises(ValueError, match="X"):
        factor_analysis(X.astype(bool), n_factors=1, n_folds=0, signal_class="spikes")
    with pytest.raises(ValueError, match="n_factors"):
        factor_analysis(X, n_factors=p, n_folds=0, signal_class="spikes")
    with pytest.raises(ValueError, match="n_factors"):
        factor_analysis(X, n_factors=[0, 1], n_folds=0, signal_class="spikes")
    with pytest.raises(ValueError, match="groups"):
        factor_analysis(X, n_factors=1, n_folds=5, groups=np.zeros(X.shape[0]), signal_class="spikes")
    with pytest.raises(TypeError):
        factor_analysis(X, n_factors=1, n_folds=0, rng=1.5, signal_class="spikes")
    with pytest.raises(ValueError):
        factor_analysis(X, n_factors=1, n_folds=0, signal_class="spikes+lfp")

    assert jnwb.factor_analysis is factor_analysis
    assert jnwb.FactorAnalysisResult is FactorAnalysisResult


def test_fa_volt_scale_invariance_large_offset_const_unbalanced_groups_and_edge_cases():
    """Volt-scale invariance (1e-6), huge-offset constant cols, nested unhashable groups, unbalanced 1-SE, max_iter=1."""
    rng = np.random.default_rng(404)
    n_obs, p = 300, 8
    Q, _ = np.linalg.qr(rng.standard_normal((p, 2)))
    X_unit = rng.standard_normal((n_obs, 2)) @ (Q * np.array([2.0, 1.5])[None, :]).T + rng.standard_normal((n_obs, p)) * 0.5
    # Scale to 1 uV (1e-6 V -> variance ~1e-12 V^2): shared_variance_fraction & shared_basis must match unit scale!
    X_volt = X_unit * 1e-6
    r_unit = factor_analysis(X_unit, n_factors=2, n_folds=0, rng=0, signal_class="lfp")
    r_volt = factor_analysis(X_volt, n_factors=2, n_folds=0, rng=0, signal_class="lfp")
    np.testing.assert_allclose(r_volt.shared_variance_fraction, r_unit.shared_variance_fraction, rtol=1e-4, atol=1e-4)
    cos_v = np.linalg.svd(r_volt.shared_basis.T @ r_unit.shared_basis, compute_uv=False)
    assert np.min(cos_v) > 0.9999

    # Large-offset constant column (1e14) in CV & full fit: constant col excluded from n_heywood_floored
    X_const = X_unit.copy()
    X_const[:, 0] = 1e14
    r_const = factor_analysis(X_const, n_factors=[0, 1, 2], n_folds=3, rng=0, signal_class="lfp")
    assert r_const.diagnostics["n_constant_features"] == 1
    assert r_const.diagnostics["n_heywood_floored"] == 0
    assert r_const.shared_variances[0] == 0.0

    # Unbalanced groups: one_se_n_factors <= n_factors and exact reliability-weight SEM
    unbal_g = np.concatenate([np.full(5, 0), np.full(15, 1), np.full(80, 2), np.full(100, 3), np.full(100, 4)])
    r_unbal = factor_analysis(X_unit, n_factors=[0, 1, 2, 3], n_folds=5, groups=unbal_g, rng=1, signal_class="lfp")
    assert r_unbal.diagnostics["one_se_n_factors"] <= r_unbal.n_factors
    assert r_unbal.cv_log_likelihood_sem_by_dim is not None
    assert np.isfinite(r_unbal.cv_log_likelihood_sem_by_dim[r_unbal.n_factors])

    # Singleton training fold (groups sizes [1, 9], n_folds=2) emits UserWarning cleanly (no NameError)
    g_sing = np.array([0] + [1] * 9)
    with pytest.warns(UserWarning, match="fewer than 2 observations"):
        r_sing = factor_analysis(X_unit[:10], n_factors=1, n_folds=2, groups=g_sing, rng=0, signal_class="lfp")
    assert r_sing.cv_log_likelihood_by_dim is not None

    # Nested unhashable tuple in object groups raises ValueError (not uncaught TypeError)
    bad_g = np.empty(n_obs, dtype=object)
    for i in range(n_obs):
        bad_g[i] = ([i % 5],)
    with pytest.raises(ValueError, match="unhashable"):
        factor_analysis(X_unit, n_factors=1, n_folds=3, groups=bad_g, signal_class="generic")

    # max_iter=1 and q = p - 1 edge cases
    r_1 = factor_analysis(X_unit, n_factors=p - 1, n_folds=0, max_iter=1, rng=0, signal_class="generic")
    assert r_1.n_iter == 1 and r_1.converged is False
    assert r_1.loadings.shape == (p, p - 1)

