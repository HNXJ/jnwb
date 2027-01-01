"""Tests for jnwb.jpca (Churchland et al. 2012; Elsayed & Cunningham 2017 covariance-matched null)."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb


def _planted_rotational_trajectories(
    n_conditions: int = 8,
    n_times: int = 60,
    n_neurons: int = 16,
    freq_hz: float = 2.0,
    dt_s: float = 0.01,
    noise_sd: float = 0.0,
    seed: int = 5,
):
    rng = np.random.default_rng(seed)
    t = np.arange(n_times) * dt_s
    # Orthonormal embedding of 2 rotational planes (freq_hz and 2 * freq_hz) into n_neurons
    Q, _ = np.linalg.qr(rng.normal(size=(n_neurons, 4)))
    X = np.zeros((n_conditions, n_times, n_neurons), dtype=float)
    for c in range(n_conditions):
        phi1 = 2.0 * np.pi * c / n_conditions
        phi2 = 2.0 * np.pi * (2 * c) / n_conditions + 0.3
        lat = np.column_stack([
            np.cos(2.0 * np.pi * freq_hz * t + phi1),
            np.sin(2.0 * np.pi * freq_hz * t + phi1),
            0.5 * np.cos(2.0 * np.pi * (1.7 * freq_hz) * t + phi2),
            0.5 * np.sin(2.0 * np.pi * (1.7 * freq_hz) * t + phi2),
        ])
        X[c] = lat @ Q.T
    if noise_sd > 0:
        X = X + noise_sd * rng.normal(size=X.shape)
    return X


def _smooth_nonrotational_gp(
    n_conditions: int = 8,
    n_times: int = 50,
    n_neurons: int = 14,
    tau_s: float = 0.12,
    dt_s: float = 0.01,
    seed: int = 41,
):
    """Smooth Gaussian-process trajectories with NO rotational generator."""
    rng = np.random.default_rng(seed)
    t = np.arange(n_times) * dt_s
    diff = t[:, None] - t[None, :]
    K_t = np.exp(-0.5 * (diff / tau_s) ** 2) + 1e-6 * np.eye(n_times)
    L_t = np.linalg.cholesky(K_t)
    # Separable GP across conditions and neurons (zero rotational coupling)
    W = rng.normal(size=(n_conditions, n_times, n_neurons))
    X = np.einsum("ij,cjn->cin", L_t, W)
    return X


def test_jpca_recovers_exact_planted_oscillator_and_beats_covariance_null():
    dt_s = 0.01
    X = _planted_rotational_trajectories(
        n_conditions=8, n_times=60, n_neurons=16, freq_hz=2.0, dt_s=dt_s, noise_sd=0.0, seed=7,
    )
    res = jnwb.jpca(
        X, dt_s=dt_s, n_components=4, n_surrogates=60, rng=42, signal_class="spikes",
    )
    assert isinstance(res, jnwb.JPCAResult)
    # Exact midpoint skew-symmetric fit on noiseless rotational planes gives R^2 == 1.0
    assert res.r2_skew > 0.9999
    assert res.r2_unconstrained > 0.9999
    assert res.rotational_ratio > 0.9999
    assert np.allclose(res.m_skew, -res.m_skew.T, atol=1e-12)
    assert res.projections.shape == (8, 60, 4)
    # Recovers the two planted frequencies (3.4 Hz and 2.0 Hz in descending order)
    assert np.allclose(res.oscillation_freqs_hz, [3.4, 2.0], atol=1e-4)
    assert res.p_value is not None and res.p_value < 0.05
    assert res.surrogate_r2_skew_mean < res.r2_skew - 0.15
    assert isinstance(res.seed_entropy, int)
    assert res["r2_skew"] == res.r2_skew
    assert "r2_skew" in res.to_dict()


def test_jpca_covariance_null_rejects_spurious_rotation_in_smooth_gp():
    X = _smooth_nonrotational_gp(n_conditions=8, n_times=50, n_neurons=14, tau_s=0.12, dt_s=0.01, seed=21)
    res = jnwb.jpca(
        X, dt_s=0.01, n_components=6, n_surrogates=80, rng=13, signal_class="lfp",
    )
    assert res.p_value is not None
    # Smooth non-rotational GP must NOT pass the covariance-matched null as strongly rotational
    assert res.p_value > 0.05


def test_jpca_reproducible_and_validates_inputs():
    X = _planted_rotational_trajectories(n_conditions=6, n_times=40, n_neurons=10, noise_sd=0.05, seed=3)
    r1 = jnwb.jpca(X, dt_s=0.01, n_components=4, n_surrogates=30, rng=77, signal_class="spikes")
    r2 = jnwb.jpca(X, dt_s=0.01, n_components=4, n_surrogates=30, rng=77, signal_class="spikes")
    assert np.allclose(r1.m_skew, r2.m_skew)
    assert r1.r2_skew == r2.r2_skew
    assert r1.p_value == r2.p_value

    g = np.random.default_rng(55)
    rg = jnwb.jpca(X, dt_s=0.01, n_components=4, n_surrogates=20, rng=g, signal_class="spikes")
    rr = jnwb.jpca(
        X, dt_s=0.01, n_components=4, n_surrogates=20, rng=rg.seed_entropy, signal_class="spikes",
    )
    assert rg.p_value == rr.p_value

    # Single-condition 2-D input works cleanly
    r2d = jnwb.jpca(X[0], dt_s=0.01, n_components=4, n_surrogates=0, rng=0, signal_class="lfp")
    assert r2d.projections.shape == (1, 40, 4)
    assert r2d.p_value is None

    # Signal class warning when omitted
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        jnwb.jpca(X, dt_s=0.01, n_components=4, n_surrogates=0, rng=0)
    assert any(issubclass(w.category, FutureWarning) and "signal_class=" in str(w.message) for w in caught)

    # Guards
    with pytest.raises(TypeError):
        jnwb.jpca(X, dt_s=0.01, n_components=4, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.jpca(X, dt_s=0.0, n_components=4, n_surrogates=0, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.jpca(X, dt_s=0.01, n_components=3, n_surrogates=0, signal_class="spikes")  # odd n_components
    with pytest.raises(ValueError):
        jnwb.jpca(X, dt_s=0.01, n_components=4, n_surrogates=0, surrogate_method="bogus", signal_class="spikes")
    with pytest.raises(TypeError):
        jnwb.jpca(X, dt_s=0.01, n_components=4, n_surrogates=0, rng=1.5, signal_class="spikes")
    X_bad = X.copy()
    X_bad[0, 0, 0] = np.nan
    with pytest.raises(ValueError):
        jnwb.jpca(X_bad, dt_s=0.01, n_components=4, n_surrogates=0, signal_class="spikes")
    with pytest.raises(ValueError, match="real-valued"):
        jnwb.jpca(X + 1j, dt_s=0.01, n_components=4, n_surrogates=0, signal_class="spikes")
    # Defect 6a regression: n_components exceeding centered sample rank capacity refused
    X_short = np.random.default_rng(0).normal(size=(2, 3, 10))
    with pytest.raises(ValueError, match="rank capacity"):
        jnwb.jpca(X_short, dt_s=0.01, n_components=4, n_surrogates=0, signal_class="spikes")


def test_jpca_tme_invariant_to_large_shared_mean_and_extreme_scales():
    # Defect 3 regression: adding a huge shared cross-condition evoked response and unequal neuron DC
    # offsets must leave both observed jPCA and TME surrogate statistics invariant.
    dt_s = 0.01
    X = _planted_rotational_trajectories(
        n_conditions=6, n_times=40, n_neurons=12, freq_hz=2.0, dt_s=dt_s, noise_sd=0.05, seed=11,
    )
    rng = np.random.default_rng(88)
    shared_evoked = 50.0 * np.sin(np.linspace(0, np.pi, 40))[None, :, None] * rng.normal(size=(1, 1, 12))
    neuron_dc = rng.normal(loc=200.0, scale=100.0, size=(1, 1, 12))

    r_clean = jnwb.jpca(X, dt_s=dt_s, n_components=4, n_surrogates=20, rng=7, signal_class="spikes")
    r_shifted = jnwb.jpca(
        X + shared_evoked + neuron_dc, dt_s=dt_s, n_components=4, n_surrogates=20, rng=7, signal_class="spikes",
    )
    assert np.isclose(r_clean.r2_skew, r_shifted.r2_skew, atol=1e-10)
    assert np.isclose(r_clean.surrogate_r2_skew_mean, r_shifted.surrogate_r2_skew_mean, atol=1e-8)
    assert r_clean.p_value == r_shifted.p_value

    # Extreme scale stability (no overflow/underflow in TME std_tensor)
    r_huge = jnwb.jpca(X * 1e120, dt_s=dt_s, n_components=4, n_surrogates=5, rng=7, signal_class="lfp")
    r_tiny = jnwb.jpca(X * 1e-120, dt_s=dt_s, n_components=4, n_surrogates=5, rng=7, signal_class="lfp")
    assert np.isclose(r_clean.r2_skew, r_huge.r2_skew, atol=1e-8)
    assert np.isclose(r_clean.r2_skew, r_tiny.r2_skew, atol=1e-8)
    assert np.isfinite(r_huge.surrogate_r2_skew_mean) and np.isfinite(r_tiny.surrogate_r2_skew_mean)


def test_jpca_schur_extracts_rotational_block_interleaved_with_zero_blocks():
    # Defect 4 regression: real Schur with [1x1 zero, 2x2 rotation, 1x1 zero] must preserve rotation.
    from jnwb.trajectory import _extract_jpc_planes

    dt_s = 0.01
    f_true = 3.0
    omega = (2.0 / dt_s) * np.tan(np.pi * f_true * dt_s)
    M = np.zeros((4, 4), dtype=np.float64)
    # Place 2x2 rotation in indices (1, 2) flanked by zero rows/cols 0 and 3.
    M[1, 2] = -omega
    M[2, 1] = omega
    Z_pc = np.ones((2, 5, 4), dtype=np.float64)
    basis, freqs = _extract_jpc_planes(M, Z_pc, dt_s)
    assert np.allclose(basis.T @ basis, np.eye(4), atol=1e-12)
    assert np.allclose(freqs, [f_true, 0.0], atol=1e-9)
