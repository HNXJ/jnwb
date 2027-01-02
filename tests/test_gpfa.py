"""Tests for :func:`jnwb.trajectory.gpfa`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from scipy.linalg import cho_factor, cho_solve
from scipy.stats import multivariate_normal

from jnwb import GPFAResult, gpfa
from jnwb._gpfa import (
    _GP_EPS,
    _build_block_chol,
    _e_step,
    _gp_kernel,
    _idx_diff_matrix,
)


def _simulate_gpfa_data(
    rng: np.random.Generator,
    *,
    n_trials: int,
    n_neurons: int,
    n_bins: int,
    bin_s: float,
    taus_s: np.ndarray,
    noise_std: float = 0.25,
    offset: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate exact Gaussian GPFA observations ``(M, p, T)`` with known latents."""
    n_lat = int(taus_s.size)
    idx_diff = _idx_diff_matrix(n_bins)
    c_true = rng.normal(scale=0.8, size=(n_neurons, n_lat))
    d_true = (
        np.zeros(n_neurons)
        if offset == 0.0
        else offset + rng.uniform(-0.3, 0.3, size=n_neurons)
    )
    x_true = np.empty((n_trials, n_lat, n_bins), dtype=np.float64)
    for k in range(n_lat):
        k_mat = _gp_kernel(idx_diff, bin_s, float(taus_s[k]))
        l_k = np.linalg.cholesky(k_mat)
        x_true[:, k, :] = rng.normal(size=(n_trials, n_bins)) @ l_k.T
    y = d_true[None, :, None] + np.einsum("pk,mkt->mpt", c_true, x_true)
    y += noise_std * rng.normal(size=(n_trials, n_neurons, n_bins))
    return y, c_true, x_true


def test_woodbury_estep_matches_dense_multivariate_normal_logpdf() -> None:
    rng = np.random.default_rng(101)
    n_trials, n_neurons, n_bins, n_lat = 4, 6, 8, 2
    bin_s = 0.025
    y = rng.normal(size=(n_trials, n_neurons, n_bins))
    d_vec = rng.normal(size=n_neurons)
    c_mat = rng.normal(size=(n_neurons, n_lat))
    r_diag = rng.uniform(0.3, 1.2, size=n_neurons)
    taus = np.array([0.04, 0.15])

    idx_diff = _idx_diff_matrix(n_bins)
    l_block = _build_block_chol(idx_diff, bin_s, taus)
    x_post, v_cov, ll_fast = _e_step(y, d_vec, c_mat, r_diag, l_block)

    dim = n_neurons * n_bins
    cov_shared = np.zeros((dim, dim), dtype=np.float64)
    for k in range(n_lat):
        k_mat = _gp_kernel(idx_diff, bin_s, float(taus[k]))
        c_outer = np.outer(c_mat[:, k], c_mat[:, k])
        cov_shared += np.kron(c_outer, k_mat)
    cov_y = cov_shared + np.kron(np.diag(r_diag), np.eye(n_bins))
    mean_y = np.repeat(d_vec, n_bins)

    ll_dense = float(
        sum(
            multivariate_normal.logpdf(y[m].reshape(-1), mean=mean_y, cov=cov_y)
            for m in range(n_trials)
        )
    )
    assert ll_fast == pytest.approx(ll_dense, rel=1e-11, abs=1e-10)

    # Low-noise cancellation-free check (F4): tiny private variance still matches dense Cholesky
    r_tiny = np.full(n_neurons, 1e-10)
    _, _, ll_tiny = _e_step(y, d_vec, c_mat, r_tiny, l_block)
    cov_tiny = cov_shared + np.kron(np.diag(r_tiny), np.eye(n_bins))
    l_tiny = np.linalg.cholesky(cov_tiny)
    log_det_tiny = 2.0 * float(np.sum(np.log(np.diag(l_tiny))))
    ll_tiny_dense = 0.0
    for m in range(n_trials):
        r_m = y[m].reshape(-1) - mean_y
        z_m = np.linalg.solve(l_tiny, r_m)
        ll_tiny_dense += -0.5 * (
            dim * math.log(2.0 * math.pi) + log_det_tiny + float(np.dot(z_m, z_m))
        )
    # Dense Cholesky of cov_shared + 1e-10 * I has cond ~ 3e10 (loses ~10 digits vs Woodbury).
    assert ll_tiny == pytest.approx(ll_tiny_dense, rel=1e-5)

    k_block = l_block @ l_block.T
    cov_xy = np.zeros((n_lat * n_bins, dim), dtype=np.float64)
    for k in range(n_lat):
        k_mat = _gp_kernel(idx_diff, bin_s, float(taus[k]))
        for j in range(n_neurons):
            cov_xy[
                k * n_bins : (k + 1) * n_bins, j * n_bins : (j + 1) * n_bins
            ] = c_mat[j, k] * k_mat
    v_dense = k_block - cov_xy @ np.linalg.solve(cov_y, cov_xy.T)
    assert v_cov == pytest.approx(v_dense, rel=1e-10, abs=1e-10)
    for m in range(n_trials):
        x_m_dense = cov_xy @ np.linalg.solve(cov_y, y[m].reshape(-1) - mean_y)
        assert x_post[m].reshape(-1) == pytest.approx(x_m_dense, rel=1e-10, abs=1e-10)


def test_timescale_analytical_gradient_matches_finite_differences() -> None:
    rng = np.random.default_rng(7)
    n_bins, bin_s, n_trials = 15, 0.02, 10
    idx_diff = _idx_diff_matrix(n_bins)
    x = rng.normal(size=(n_trials, n_bins))
    p_k = x.T @ x + 0.3 * np.eye(n_bins)
    diag_idx = np.diag_indices(n_bins)
    m_f = float(n_trials)

    def obj_and_grad(u: float) -> tuple[float, float]:
        tau = math.exp(u)
        scaled = idx_diff * (bin_s / tau)
        ratio = scaled * scaled
        exp_term = (1.0 - _GP_EPS) * np.exp(-0.5 * ratio)
        k_mat = exp_term.copy()
        k_mat[diag_idx] += _GP_EPS
        c_fac = cho_factor(k_mat, lower=True)
        log_det = 2.0 * float(np.sum(np.log(np.diag(c_fac[0]))))
        k_inv_p = cho_solve(c_fac, p_k)
        f_val = 0.5 * (m_f * log_det + float(np.trace(k_inv_p)))
        dk_du = exp_term * ratio
        k_inv = cho_solve(c_fac, np.eye(n_bins, dtype=np.float64))
        grad_mat = m_f * k_inv - k_inv_p @ k_inv
        g_val = 0.5 * float(np.sum(grad_mat * dk_du))
        return f_val, g_val

    eps = 1e-6
    for u in (-3.0, -2.0, -1.0, 0.0):
        _, g_an = obj_and_grad(u)
        g_fd = (obj_and_grad(u + eps)[0] - obj_and_grad(u - eps)[0]) / (2.0 * eps)
        assert g_an == pytest.approx(g_fd, rel=1e-5, abs=1e-6)


def test_em_monotonicity_and_two_timescale_recovery() -> None:
    rng = np.random.default_rng(2027)
    bin_s = 0.02
    taus_true = np.array([0.04, 0.20])
    y, c_true, _ = _simulate_gpfa_data(
        rng,
        n_trials=35,
        n_neurons=10,
        n_bins=25,
        bin_s=bin_s,
        taus_s=taus_true,
        noise_std=0.2,
        offset=0.0,
    )
    res = gpfa(
        y,
        bin_s=bin_s,
        n_components=2,
        sqrt_transform=False,
        max_iter=150,
        tol=1e-7,
        rng=0,
        signal_class="generic",
    )
    assert isinstance(res, GPFAResult)
    assert res.n_components == 2
    assert res.is_degenerate is False
    assert res.latents.shape == (35, 2, 25)
    assert res.raw_latents.shape == (35, 2, 25)
    assert res.loadings.shape == (10, 2)
    assert res.orthonormal_basis.shape == (10, 2)
    assert res.orthonormal_basis.T @ res.orthonormal_basis == pytest.approx(
        np.eye(2), abs=1e-12
    )
    recon_orth = np.einsum("pk,mkt->mpt", res.orthonormal_basis, res.latents)
    recon_raw = np.einsum("pk,mkt->mpt", res.loadings, res.raw_latents)
    assert recon_orth == pytest.approx(recon_raw, rel=1e-11, abs=1e-11)

    # Descending raw column norms match canonical ordering (F8(1))
    col_norms_sq = np.sum(res.loadings * res.loadings, axis=0)
    assert col_norms_sq[0] >= col_norms_sq[1]

    # EM log-likelihood monotonicity
    hist = res.diagnostics["ll_history"]
    assert len(hist) >= 3
    diffs = np.diff(hist)
    assert np.all(diffs >= -1e-6), f"EM LL decreased: min diff = {diffs.min()}"

    # Recover two distinct timescales near 40 ms and 200 ms, aligned with raw loadings
    taus_est = np.sort(res.timescales_s)
    assert taus_est[0] == pytest.approx(0.04, rel=0.45)
    assert taus_est[1] == pytest.approx(0.20, rel=0.45)
    # Check each estimated timescale matches empirical lag-1 autocorrelation of its aligned raw_latent
    lag1 = [
        float(
            np.corrcoef(
                res.raw_latents[:, k, :-1].ravel(), res.raw_latents[:, k, 1:].ravel()
            )[0, 1]
        )
        for k in range(2)
    ]
    assert (lag1[0] > lag1[1]) == (res.timescales_s[0] > res.timescales_s[1])

    q_true, _ = np.linalg.qr(c_true)
    sv = np.linalg.svd(res.orthonormal_basis.T @ q_true, compute_uv=False)
    assert float(np.min(sv)) > 0.92


def test_cv_selects_true_dimensionality_and_handles_in_fold_constants() -> None:
    rng = np.random.default_rng(77)
    bin_s = 0.025
    y, _, _ = _simulate_gpfa_data(
        rng,
        n_trials=24,
        n_neurons=10,
        n_bins=16,
        bin_s=bin_s,
        taus_s=np.array([0.05, 0.16]),
        noise_std=0.25,
        offset=0.0,
    )
    res = gpfa(
        y,
        bin_s=bin_s,
        n_components=[1, 2, 3],
        sqrt_transform=False,
        n_folds=4,
        max_iter=100,
        tol=1e-6,
        rng=123,
        signal_class="generic",
    )
    assert res.cv_log_likelihood_by_dim is not None
    assert res.cv_log_likelihood_sem_by_dim is not None
    assert set(res.cv_log_likelihood_by_dim.keys()) == {1, 2, 3}
    assert all(v > 0.0 and math.isfinite(v) for v in res.cv_log_likelihood_sem_by_dim.values())
    assert res.n_components == 2
    assert res.cv_log_likelihood_by_dim[2] > res.cv_log_likelihood_by_dim[1]
    assert res.cv_log_likelihood_by_dim[2] > res.cv_log_likelihood_by_dim[3]
    assert res.params["scheme"] == "trial_kfold_cv"

    # F1 case 1: non-dyadic constant 0.3 across one training fold -> raises ValueError cleanly
    y_const03 = np.full((4, 5, 6), 0.3)
    y_const03[0, :, :] += rng.normal(scale=0.1, size=(5, 6))
    with pytest.raises(ValueError, match="non-constant across all"):
        gpfa(
            y_const03, bin_s=0.02, n_components=2, sqrt_transform=False,
            n_folds=2, max_iter=5, rng=0, signal_class="generic",
        )

    # F1 case 2: all-zero in training fold, firing in validation fold -> raises ValueError cleanly
    y_zero_tr = np.zeros((4, 5, 6))
    y_zero_tr[0, :, :] = 2.0
    with pytest.raises(ValueError, match="non-constant across all"):
        gpfa(
            y_zero_tr, bin_s=0.02, n_components=2, sqrt_transform=True,
            n_folds=2, max_iter=5, rng=0, signal_class="spikes",
        )

    # F1 case 3: single sparse neuron silent in one training fold dropped from CV safely
    y_sparse = y.copy()
    y_sparse[1:, 0, :] = 0.0
    r_sp = gpfa(
        y_sparse, bin_s=bin_s, n_components=2, sqrt_transform=False,
        n_folds=4, max_iter=15, rng=5, signal_class="generic",
    )
    assert r_sp.diagnostics["cv_neurons_dropped_in_fold"] == 1
    assert r_sp.diagnostics["cv_active_neurons"] == 9
    assert math.isfinite(r_sp.cv_log_likelihood_by_dim[2])
    # Exact CV scale invariance holds over the retained CV neuron subset
    r_sp_sc = gpfa(
        y_sparse * 100.0, bin_s=bin_s, n_components=2, sqrt_transform=False,
        n_folds=4, max_iter=15, rng=5, signal_class="generic",
    )
    assert r_sp_sc.cv_log_likelihood_by_dim[2] == pytest.approx(
        r_sp.cv_log_likelihood_by_dim[2] - float(24 * 16 * 9) * math.log(100.0),
        rel=1e-9,
        abs=1e-7,
    )

    # n_trials == n_folds leave-one-trial-out CV works cleanly
    r_loo = gpfa(
        y[:4], bin_s=bin_s, n_components=1, sqrt_transform=False,
        n_folds=4, max_iter=5, rng=1, signal_class="generic",
    )
    assert math.isfinite(r_loo.cv_log_likelihood_by_dim[1])


def test_sqrt_transform_2d_constant_mixed_and_heywood_floor() -> None:
    rng = np.random.default_rng(19)
    counts = rng.poisson(3.0, size=(12, 8, 15))
    r_sqrt = gpfa(
        counts, bin_s=0.02, n_components=2, sqrt_transform=True,
        max_iter=20, rng=7, signal_class="spikes",
    )
    assert math.isfinite(r_sqrt.log_likelihood)
    assert r_sqrt.params["sqrt_transform"] is True
    assert r_sqrt.params["was_2d"] is False
    assert r_sqrt.params["scheme"] == "none"

    # sqrt_transform=False accepts negative values cleanly
    r_neg = gpfa(
        -counts.astype(float), bin_s=0.02, n_components=2, sqrt_transform=False,
        max_iter=10, rng=7, signal_class="generic",
    )
    assert math.isfinite(r_neg.log_likelihood)

    # 2-D single trial promoted to (1, p, T)
    r_2d = gpfa(
        counts[0], bin_s=0.02, n_components=2, sqrt_transform=True,
        max_iter=15, rng=7, signal_class="spikes",
    )
    assert r_2d.latents.shape == (1, 2, 15)
    assert r_2d.params["was_2d"] is True

    # All-constant 0.3 degenerate return (non-dyadic constant guard)
    r_const = gpfa(
        np.full((4, 6, 10), 0.3), bin_s=0.02, n_components=2,
        sqrt_transform=False, signal_class="generic",
    )
    assert r_const.is_degenerate is True
    assert r_const.n_components == 0
    assert r_const.diagnostics["reason"] == "all_neurons_constant"
    assert r_const.log_likelihood == 0.0

    # Mixed active + one constant neuron preserves inactive mean and reconstruction identity
    counts_mix = counts.copy()
    counts_mix[:, 3, :] = 5
    r_mix = gpfa(
        counts_mix, bin_s=0.02, n_components=2, sqrt_transform=True,
        max_iter=15, rng=5, signal_class="spikes",
    )
    assert bool(r_mix.active_mask[3]) is False
    assert r_mix.mean[3] == pytest.approx(math.sqrt(5.0), rel=1e-12)
    assert np.all(r_mix.loadings[3, :] == 0.0)
    assert r_mix.private_variances[3] == 0.0
    assert r_mix.diagnostics["inactive_neurons"] == 1
    recon_orth = np.einsum("pk,mkt->mpt", r_mix.orthonormal_basis, r_mix.latents)
    recon_raw = np.einsum("pk,mkt->mpt", r_mix.loadings, r_mix.raw_latents)
    assert recon_orth == pytest.approx(recon_raw, rel=1e-11, abs=1e-11)

    # Noiseless rank-1 data hits Heywood variance floor
    y_nl, _, _ = _simulate_gpfa_data(
        rng, n_trials=10, n_neurons=6, n_bins=12, bin_s=0.02,
        taus_s=np.array([0.08]), noise_std=0.0, offset=0.0,
    )
    r_hw = gpfa(
        y_nl, bin_s=0.02, n_components=1, sqrt_transform=False,
        max_iter=20, min_var_frac=0.05, signal_class="generic",
    )
    assert r_hw.diagnostics["heywood_floored_count"] > 0

    # F2 regression: max_tau_s == 0.5 * bin_s with n_components >= 2 stays in bounds
    r_tight = gpfa(
        counts.astype(float), bin_s=0.02, max_tau_s=0.01, n_components=2,
        sqrt_transform=False, max_iter=10, signal_class="generic",
    )
    assert np.all(r_tight.timescales_s == pytest.approx(0.01, rel=1e-12))
    hist_t = r_tight.diagnostics["ll_history"]
    assert np.all(np.diff(hist_t) >= -1e-6)

    # max_iter=1 returns cleanly with n_iter == 1
    r_one = gpfa(
        counts.astype(float), bin_s=0.02, n_components=2,
        sqrt_transform=False, max_iter=1, signal_class="generic",
    )
    assert r_one.n_iter == 1
    assert r_one.converged is False


def test_extreme_scales_timescales_offset_rng_and_json_roundtrip() -> None:
    rng = np.random.default_rng(55)
    y, _, _ = _simulate_gpfa_data(
        rng,
        n_trials=8,
        n_neurons=6,
        n_bins=12,
        bin_s=0.02,
        taus_s=np.array([0.06]),
        noise_std=0.3,
        offset=0.0,
    )
    r_base = gpfa(
        y, bin_s=0.02, n_components=1, sqrt_transform=False,
        max_iter=20, rng=9, signal_class="generic",
    )
    for factor in (1e-100, 1e100):
        r_sc = gpfa(
            y * factor, bin_s=0.02, n_components=1, sqrt_transform=False,
            max_iter=20, rng=9, signal_class="generic",
        )
        assert r_sc.timescales_s == pytest.approx(r_base.timescales_s, rel=1e-7)
        assert r_sc.loadings == pytest.approx(r_base.loadings * factor, rel=1e-6)
        assert r_sc.latents == pytest.approx(r_base.latents * factor, rel=1e-6)
        assert r_sc.private_variances == pytest.approx(
            r_base.private_variances * (factor * factor), rel=1e-6
        )
        assert r_sc.shared_eigenvalues == pytest.approx(
            r_base.shared_eigenvalues * (factor * factor), rel=1e-6
        )
        expected_ll = r_base.log_likelihood - float(y.size) * math.log(factor)
        assert r_sc.log_likelihood == pytest.approx(expected_ll, rel=1e-9, abs=1e-7)

    # F3 regression: extreme bin_s / max_tau_s outside float64 square range
    for dt_ext in (1e-200, 1e200):
        r_dt = gpfa(
            y, bin_s=dt_ext, max_tau_s=dt_ext * 500.0, n_components=1,
            sqrt_transform=False, max_iter=5, signal_class="generic",
        )
        assert math.isfinite(r_dt.log_likelihood)
        assert r_dt.timescales_s[0] / dt_ext == pytest.approx(
            r_base.timescales_s[0] / 0.02, rel=0.5
        )

    # Huge-offset translation invariance (1e15 + signal keeps O(1) variance)
    y_sig_small = y * 1e6 + 1e15
    r_sig = gpfa(
        y * 1e6, bin_s=0.02, n_components=1, sqrt_transform=False,
        max_iter=20, rng=9, signal_class="generic",
    )
    r_off = gpfa(
        y_sig_small, bin_s=0.02, n_components=1, sqrt_transform=False,
        max_iter=20, rng=9, signal_class="generic",
    )
    assert r_off.timescales_s == pytest.approx(r_sig.timescales_s, rel=1e-5)
    assert r_off.log_likelihood == pytest.approx(r_sig.log_likelihood, rel=1e-5)
    assert r_off.mean == pytest.approx(r_sig.mean + 1e15, rel=1e-12)

    # RNG determinism with n_folds >= 2 and seed_entropy replay
    r1 = gpfa(
        y, bin_s=0.02, n_components=1, sqrt_transform=False,
        n_folds=4, max_iter=10, rng=None, signal_class="generic",
    )
    r2 = gpfa(
        y, bin_s=0.02, n_components=1, sqrt_transform=False,
        n_folds=4, max_iter=10, rng=r1.seed_entropy, signal_class="generic",
    )
    assert r1.cv_log_likelihood_by_dim == pytest.approx(
        r2.cv_log_likelihood_by_dim, rel=1e-12
    )
    assert r1["n_components"] == r1.n_components
    decoded = json.loads(json.dumps(r1.to_dict()))
    assert decoded["log_likelihood"] == pytest.approx(r1.log_likelihood, rel=1e-12)


def test_invalid_inputs() -> None:
    rng = np.random.default_rng(1)
    y = rng.poisson(2.0, size=(6, 5, 10)).astype(float)

    with pytest.raises(TypeError):
        gpfa(y, n_components=2)  # missing bin_s
    with pytest.raises(ValueError, match="negative"):
        y_neg = y.copy()
        y_neg[0, 0, 0] = -1.0
        gpfa(y_neg, bin_s=0.02, n_components=2, sqrt_transform=True, signal_class="spikes")
    with pytest.raises(ValueError, match="non-finite"):
        y_nan = y.copy()
        y_nan[0, 0, 0] = np.nan
        gpfa(y_nan, bin_s=0.02, n_components=2, signal_class="spikes")
    with pytest.raises(ValueError, match="boolean"):
        gpfa(np.ones((4, 4, 8), dtype=bool), bin_s=0.02, n_components=1, signal_class="generic")
    with pytest.raises(ValueError, match="real numeric"):
        gpfa(y + 1j, bin_s=0.02, n_components=1, signal_class="generic")
    with pytest.raises(ValueError, match="must be a 2-D or 3-D"):
        gpfa(pd.DataFrame(y[0]), bin_s=0.02, n_components=1, signal_class="generic")
    with pytest.raises(ValueError, match="must be a 2-D or 3-D"):
        gpfa(
            np.ma.masked_array(y, mask=np.zeros_like(y, dtype=bool)),
            bin_s=0.02,
            n_components=1,
            signal_class="generic",
        )
    with pytest.raises(ValueError, match="n_bins >= 3"):
        gpfa(y[:, :, :2], bin_s=0.02, n_components=1, signal_class="spikes")
    for bad_bin in (0.0, float("nan"), float("inf"), True):
        with pytest.raises(ValueError, match="bin_s"):
            gpfa(y, bin_s=bad_bin, n_components=1, signal_class="spikes")
    for bad_nc in ([], True, {1, 2}, "2"):
        with pytest.raises(ValueError, match="n_components"):
            gpfa(y, bin_s=0.02, n_components=bad_nc, signal_class="spikes")
    with pytest.raises(ValueError, match="multiple n_components"):
        gpfa(y, bin_s=0.02, n_components=[1, 2], n_folds=0, signal_class="spikes")
    for bad_nf in (1, -1, True):
        with pytest.raises(ValueError, match="n_folds"):
            gpfa(y, bin_s=0.02, n_components=1, n_folds=bad_nf, signal_class="spikes")
    for bad_it in (0, True):
        with pytest.raises(ValueError, match="max_iter"):
            gpfa(y, bin_s=0.02, n_components=1, max_iter=bad_it, signal_class="spikes")
    with pytest.raises(ValueError, match="tol"):
        gpfa(y, bin_s=0.02, n_components=1, tol=0.0, signal_class="spikes")
    with pytest.raises(ValueError, match="exceeds n_trials"):
        gpfa(y, bin_s=0.02, n_components=1, n_folds=10, signal_class="spikes")
    with pytest.raises(ValueError, match="exceeds active"):
        gpfa(y, bin_s=0.02, n_components=10, signal_class="spikes")
    for bad_vf in (0.0, 1.0):
        with pytest.raises(ValueError, match="min_var_frac"):
            gpfa(y, bin_s=0.02, n_components=1, min_var_frac=bad_vf, signal_class="spikes")
    for bad_mt in (0.0, 0.005):
        with pytest.raises(ValueError, match="max_tau_s"):
            gpfa(y, bin_s=0.02, n_components=1, max_tau_s=bad_mt, signal_class="spikes")
    with pytest.raises(ValueError, match="sqrt_transform"):
        gpfa(y, bin_s=0.02, n_components=1, sqrt_transform=1, signal_class="spikes")
    for bad_itau in (0.005, float("nan"), True):
        with pytest.raises(ValueError, match="init_tau_s"):
            gpfa(y, bin_s=0.02, n_components=1, init_tau_s=bad_itau, signal_class="spikes")
    with pytest.raises(ValueError, match="init_tau_s"):
        gpfa(y, bin_s=0.02, n_components=1, max_tau_s=1.0, init_tau_s=2.0, signal_class="spikes")
