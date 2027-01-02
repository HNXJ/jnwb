"""Tests for temporal_response_function (jnwb._trf, jnwb.decoding)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

import jnwb


def _ar1_matrix(rng: np.random.Generator, n_trials: int, n_samples: int, n_feat: int, rho: float) -> np.ndarray:
    x = np.zeros((n_trials, n_samples, n_feat), dtype=np.float64)
    x[:, 0, :] = rng.standard_normal((n_trials, n_feat))
    scale = float(np.sqrt(1.0 - rho * rho))
    for t in range(1, n_samples):
        x[:, t, :] = rho * x[:, t - 1, :] + scale * rng.standard_normal((n_trials, n_feat))
    return x


def _convolve_forward(stim: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Convolve stim (R, T, F) with kernel (F, L, O) for lags 0..L-1."""
    n_trials, n_samples, _ = stim.shape
    _, n_lags, n_out = kernel.shape
    y = np.zeros((n_trials, n_samples, n_out), dtype=np.float64)
    for k in range(n_lags):
        if k == 0:
            y += np.einsum("rtf,fo->rto", stim, kernel[:, 0, :])
        else:
            y[:, k:, :] += np.einsum("rtf,fo->rto", stim[:, :-k, :], kernel[:, k, :])
    return y


def test_trf_forward_ar1_impulse_recovery_beats_naive_xcorr():
    rng = np.random.default_rng(101)
    fs = 100.0
    n_trials, n_samples = 16, 120
    stim = _ar1_matrix(rng, n_trials, n_samples, 1, rho=0.85)
    true_k = np.zeros((1, 11, 1), dtype=np.float64)
    true_k[0, 3, 0] = -0.6
    true_k[0, 4, 0] = 2.0
    true_k[0, 5, 0] = -0.8
    resp = _convolve_forward(stim, true_k) + 0.25 * rng.standard_normal((n_trials, n_samples, 1))

    res = jnwb.temporal_response_function(
        stim, resp, fs=fs, lag_window_s=(0.0, 0.10), direction="forward",
        alphas=np.logspace(-2, 4, 7), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=19, rng=7, signal_class="lfp",
    )
    assert not res.is_degenerate
    assert res.weights.shape == (1, 11, 1)
    assert res.lags_s.shape == (11,)
    assert res.mean_cv_r > 0.90
    assert res.mean_cv_r2 > 0.80
    assert res.p_value is not None and res.p_value <= 0.05
    assert res.output_q_values is not None and res.output_q_values[0] <= 0.05

    w_hat = res.weights[0, :, 0]
    w_true = true_k[0, :, 0]
    xc = np.array([
        float(np.corrcoef(stim[:, : n_samples - k, 0].ravel(), resp[:, k:, 0].ravel())[0, 1])
        for k in range(11)
    ])
    cos_trf = float(np.dot(w_hat, w_true) / (np.linalg.norm(w_hat) * np.linalg.norm(w_true)))
    cos_xc = float(np.dot(xc, w_true) / (np.linalg.norm(xc) * np.linalg.norm(w_true)))
    assert cos_trf > 0.98
    assert cos_trf > cos_xc + 0.25
    assert int(np.argmax(np.abs(w_hat))) == 4

    # Forward boundary cropping excludes target samples t < lag_max (0..9).
    resp_edge = resp.copy()
    resp_edge[:, :10, :] = 1e6
    res_fwd_edge = jnwb.temporal_response_function(
        stim, resp_edge, fs=fs, lag_window_s=(0.0, 0.10), direction="forward",
        alphas=np.logspace(-2, 4, 7), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=0, rng=7, signal_class="lfp",
    )
    assert res_fwd_edge.diagnostics["t_start"] == 10
    assert res_fwd_edge.diagnostics["t_stop"] == n_samples
    assert res_fwd_edge.mean_cv_r == pytest.approx(res.mean_cv_r, abs=1e-12)
    assert np.allclose(res_fwd_edge.weights, res.weights, atol=1e-12)


def test_trf_backward_decoding_lag_recovery_and_boundary_exclusion():
    rng = np.random.default_rng(202)
    fs = 100.0
    n_trials, n_samples = 12, 100
    stim = rng.standard_normal((n_trials, n_samples, 1))
    resp = np.zeros((n_trials, n_samples, 2), dtype=np.float64)
    resp[:, 3:, 0] = 1.5 * stim[:, :-3, 0]
    resp[:, 3:, 1] = -0.8 * stim[:, :-3, 0]
    resp += 0.2 * rng.standard_normal(resp.shape)

    res = jnwb.temporal_response_function(
        stim, resp, fs=fs, lag_window_s=(0.0, 0.06), direction="backward",
        n_folds=4, standardize=True, null_method="circular_shift",
        n_surrogates=19, rng=11, signal_class="generic",
    )
    assert res.direction == "backward"
    assert res.weights.shape == (2, 7, 1)
    assert res.mean_cv_r > 0.90
    assert int(np.argmax(np.abs(res.weights[0, :, 0]))) == 3
    assert int(np.argmax(np.abs(res.weights[1, :, 0]))) == 3
    assert res.p_value is not None and res.p_value <= 0.05

    # Backward valid targets span [0, n_samples - 6), so targets t in [n_samples - 6, n_samples)
    # are excluded completely (no cross-trial wrap).
    assert res.diagnostics["t_start"] == 0
    assert res.diagnostics["t_stop"] == n_samples - 6
    stim_tail = stim.copy()
    stim_tail[:, n_samples - 6 :, :] = 1e6
    res_tail = jnwb.temporal_response_function(
        stim_tail, resp, fs=fs, lag_window_s=(0.0, 0.06), direction="backward",
        n_folds=4, standardize=True, null_method="circular_shift",
        n_surrogates=0, rng=11, signal_class="generic",
    )
    assert res_tail.mean_cv_r == pytest.approx(res.mean_cv_r, abs=1e-12)
    assert np.allclose(res_tail.weights, res.weights, atol=1e-12)


def test_trf_continuous_1d_2d_groups_replay_and_json():
    rng = np.random.default_rng(303)
    s_1d = rng.standard_normal(300)
    y_1d = np.zeros(300, dtype=np.float64)
    y_1d[2:] = 1.2 * s_1d[:-2] + 0.1 * rng.standard_normal(298)
    r_1d = jnwb.temporal_response_function(
        s_1d, y_1d, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=5,
        null_method="circular_shift", n_surrogates=9, rng=3, signal_class="lfp",
    )
    assert r_1d.n_trials == 1
    assert r_1d.mean_cv_r > 0.90
    assert r_1d.p_value is not None and r_1d.p_value <= 0.10
    assert r_1d.seed_entropy == r_1d.params["surrogate_seed_entropy"]

    # 2-D continuous (n_samples, n_features)
    s_2d = rng.standard_normal((240, 2))
    y_2d = np.zeros((240, 2), dtype=np.float64)
    y_2d[1:, 0] = 1.3 * s_2d[:-1, 0] + 0.1 * rng.standard_normal(239)
    y_2d[3:, 1] = -0.9 * s_2d[:-3, 1] + 0.1 * rng.standard_normal(237)
    r_2d = jnwb.temporal_response_function(
        s_2d, y_2d, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4,
        null_method="circular_shift", n_surrogates=9, rng=4, signal_class="lfp",
    )
    assert r_2d.n_trials == 1
    assert r_2d.weights.shape == (2, 6, 2)
    assert r_2d.mean_cv_r > 0.90

    # Replay check & strict RFC-8259 JSON on finite result
    r_rep = jnwb.temporal_response_function(
        s_1d, y_1d, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=5,
        null_method="circular_shift", n_surrogates=9, rng=r_1d.seed_entropy,
        signal_class="lfp",
    )
    assert r_1d["mean_cv_r"] == r_rep["mean_cv_r"]
    assert r_1d["p_value"] == r_rep["p_value"]
    parsed = json.loads(json.dumps(r_1d.to_dict(), allow_nan=False))
    assert parsed["mean_cv_r"] == pytest.approx(r_1d.mean_cv_r)

    # 3-D grouped CV with within-group trial_shuffle (preserving block drift)
    s_3d = rng.standard_normal((12, 50, 2))
    y_3d = np.zeros((12, 50, 2), dtype=np.float64)
    y_3d[:, 1:, 0] = s_3d[:, :-1, 0] + 0.2 * rng.standard_normal((12, 49))
    y_3d[:, 2:, 1] = s_3d[:, :-2, 1] + 0.2 * rng.standard_normal((12, 48))
    groups = np.repeat(["blk0", "blk1", "blk2", "blk3"], 3)
    r_grp = jnwb.temporal_response_function(
        s_3d, y_3d, fs=100.0, lag_window_s=(0.0, 0.04), n_folds=4, groups=groups,
        null_method="trial_shuffle", n_surrogates=9, rng=5, signal_class="generic",
    )
    assert r_grp.mean_cv_r > 0.90
    assert r_grp.diagnostics["within_group_shuffle"] is True

    # n_surrogates=0 and n_surrogates=1 contracts
    r_zero = jnwb.temporal_response_function(
        s_3d, y_3d, fs=100.0, lag_window_s=(0.0, 0.04), n_folds=4, groups=groups,
        null_method="trial_shuffle", n_surrogates=0, rng=5, signal_class="generic",
    )
    assert r_zero.p_value is None
    assert r_zero.z_score is None
    assert r_zero.output_p_values is None
    assert r_zero.output_q_values is None

    r_one = jnwb.temporal_response_function(
        s_3d, y_3d, fs=100.0, lag_window_s=(0.0, 0.04), n_folds=4, groups=groups,
        null_method="trial_shuffle", n_surrogates=1, rng=5, signal_class="generic",
    )
    assert r_one.surrogate_r_std is not None and np.isnan(r_one.surrogate_r_std)
    assert r_one.z_score is not None and np.isnan(r_one.z_score)


def test_trf_scale_invariance_constant_col_intercept_sterbenz_and_nulls():
    rng = np.random.default_rng(404)
    x = rng.standard_normal((8, 60, 1))
    y = np.zeros_like(x)
    y[:, 2:, 0] = 1.0 * x[:, :-2, 0] + 0.2 * rng.standard_normal((8, 58))
    r_base = jnwb.temporal_response_function(
        x, y, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
    )
    for sc in (1e-200, 1e200):
        r_s = jnwb.temporal_response_function(
            x * sc, y * sc, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4, standardize=True,
            null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
        )
        assert r_s.mean_cv_r == pytest.approx(r_base.mean_cv_r, abs=1e-12)
        assert r_s.mean_cv_r2 == pytest.approx(r_base.mean_cv_r2, abs=1e-12)
        assert np.allclose(r_s.weights, r_base.weights, rtol=1e-10, atol=1e-12)

    # ±1.5e308 extremes stay finite in cv_r/cv_r2
    x_big = np.where(x >= 0.0, 1.5e308, -1.5e308)
    r_big = jnwb.temporal_response_function(
        x_big, y, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_big.is_degenerate
    assert np.isfinite(r_big.mean_cv_r)

    # Mixed-column multi-output Y (1e200 beside 1e-200) + constant output column == 5.0
    y_mix = np.concatenate(
        [y * 1e200, y * 1e-200, np.full_like(y, 5.0)], axis=2
    )
    r_mix = jnwb.temporal_response_function(
        x, y_mix, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_mix.cv_r[0] == pytest.approx(r_base.cv_r[0], abs=1e-12)
    assert r_mix.cv_r[1] == pytest.approx(r_base.cv_r[0], abs=1e-12)
    assert np.isnan(r_mix.cv_r[2])
    assert r_mix.intercept[2] == pytest.approx(5.0, abs=1e-12)
    assert r_mix.diagnostics["n_constant_target_cols"] == 1

    # Sterbenz offsets on x and y (cv_r and weights invariance)
    x_off = 1e8 + 1e-7 * x
    r_off = jnwb.temporal_response_function(
        x_off, y + 1e4, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_ref = jnwb.temporal_response_function(
        x_off - 1e8, y, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4, standardize=True,
        null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_off.mean_cv_r == pytest.approx(r_ref.mean_cv_r, abs=1e-12)
    assert np.allclose(r_off.weights, r_ref.weights, rtol=1e-10, atol=1e-6)

    # Degenerate constant predictor / target
    r_cp = jnwb.temporal_response_function(
        np.full_like(x, 3.0), y, fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4,
        null_method="trial_shuffle", n_surrogates=5, signal_class="generic",
    )
    assert r_cp.is_degenerate
    assert r_cp.diagnostics["reason"] == "constant_predictor"
    assert r_cp.diagnostics["n_constant_predictor_cols"] == 6
    assert np.isnan(r_cp.mean_cv_r)
    assert r_cp.p_value is None

    r_ct = jnwb.temporal_response_function(
        x, np.full_like(y, -2.0), fs=100.0, lag_window_s=(0.0, 0.05), n_folds=4,
        null_method="trial_shuffle", n_surrogates=5, signal_class="generic",
    )
    assert r_ct.is_degenerate
    assert r_ct.diagnostics["reason"] == "constant_target"
    assert r_ct.diagnostics["n_constant_target_cols"] == 1

    # Multi-seed independent AR(1) null check (5 seeds)
    n_sig = 0
    for seed in (91, 92, 93, 94, 95):
        rg = np.random.default_rng(seed)
        x_ind = _ar1_matrix(rg, 10, 100, 1, rho=0.8)
        y_ind = _ar1_matrix(rg, 10, 100, 1, rho=0.8)
        rn = jnwb.temporal_response_function(
            x_ind, y_ind, fs=100.0, lag_window_s=(0.0, 0.08), n_folds=5,
            null_method="trial_shuffle", n_surrogates=49, rng=seed, signal_class="lfp",
        )
        assert rn.p_value is not None
        if rn.p_value <= 0.05:
            n_sig += 1
    assert n_sig <= 1


def test_trf_validation_errors():
    rng = np.random.default_rng(0)
    x = rng.standard_normal((6, 40, 2))
    y = rng.standard_normal((6, 40, 2))
    with pytest.raises(TypeError):
        jnwb.temporal_response_function(x, y, fs=100.0, signal_class="generic")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.temporal_response_function(
            x, y, fs=100.0, null_method="trial_shuffle", n_surrogates=0,
            rng=1.5, signal_class="generic",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x[0], y, fs=100.0, null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x[0], y[0], fs=100.0, null_method="trial_shuffle", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=0.0, null_method="trial_shuffle", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=10**400, null_method="trial_shuffle", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=100.0, lag_window_s=(0.2, 0.1), null_method="trial_shuffle",
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=100.0, direction="sideways", null_method="trial_shuffle",
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=100.0, alphas=[0.0], null_method="trial_shuffle",
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=100.0, standardize=1, null_method="trial_shuffle",
            n_surrogates=0, signal_class="generic",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x, y, fs=100.0, groups=np.arange(6), n_folds=3,
            null_method="trial_shuffle", n_surrogates=5, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            np.ma.array(x), y, fs=100.0, null_method="trial_shuffle",
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            pd.DataFrame({"a": x[0, :, 0]}), y[0], fs=100.0,
            null_method="circular_shift", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            pd.Series(x[0, :, 0]), y[0, :, 0], fs=100.0,
            null_method="circular_shift", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.temporal_response_function(
            x.astype(np.complex128), y, fs=100.0, null_method="trial_shuffle",
            n_surrogates=0, signal_class="generic",
        )
    bad = y.copy()
    bad[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.temporal_response_function(
            x, bad, fs=100.0, null_method="trial_shuffle", n_surrogates=0,
            signal_class="generic",
        )
