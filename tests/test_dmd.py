"""Tests for dynamic_mode_decomposition (Schmid, 2010; Brunton et al., 2016)."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb import DMDResult, dynamic_mode_decomposition


def _simulate_two_mode_oscillator(
    n_times: int = 400,
    dt_s: float = 0.005,
    f1: float = 10.0,
    tau1: float = 0.25,
    f2: float = 25.0,
    tau2: float = 0.10,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate clean 6-channel trajectory from 2 damped conjugate modes."""
    t = np.arange(n_times, dtype=np.float64) * dt_s
    # Real orthonormal spatial patterns for mode 1 (2 cols) and mode 2 (2 cols).
    rng = np.random.default_rng(123)
    q, _ = np.linalg.qr(rng.standard_normal((6, 4)))
    g1 = -1.0 / tau1
    g2 = -1.0 / tau2
    c1 = np.exp(g1 * t) * np.cos(2.0 * math.pi * f1 * t)
    s1 = np.exp(g1 * t) * np.sin(2.0 * math.pi * f1 * t)
    c2 = 0.8 * np.exp(g2 * t) * np.cos(2.0 * math.pi * f2 * t)
    s2 = 0.8 * np.exp(g2 * t) * np.sin(2.0 * math.pi * f2 * t)
    x = np.outer(q[:, 0], c1) + np.outer(q[:, 1], s1) + np.outer(q[:, 2], c2) + np.outer(q[:, 3], s2)
    true_mode1 = (q[:, 0] - 1j * q[:, 1]) / math.sqrt(2.0)
    true_mode2 = (q[:, 2] - 1j * q[:, 3]) / math.sqrt(2.0)
    return x, true_mode1, true_mode2


def _phase_aligned_cos(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(abs(np.vdot(a, b)) / (na * nb))


def test_exact_two_mode_damped_oscillator_recovery() -> None:
    dt_s = 0.005
    f1, tau1, f2, tau2 = 10.0, 0.25, 25.0, 0.10
    x, m1, m2 = _simulate_two_mode_oscillator(dt_s=dt_s, f1=f1, tau1=tau1, f2=f2, tau2=tau2)
    res = dynamic_mode_decomposition(
        x, dt_s, rank=4, n_delays=1, exact=True, center=False,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    assert isinstance(res, DMDResult)
    assert res.params["signal_class"] == "lfp"
    assert res.params["surrogate_seed_entropy"] == res.seed_entropy
    assert res.rank == 4
    assert res.r2 > 0.99999

    pos = np.where(res.frequencies_hz > 0.0)[0]
    assert pos.size == 2
    # Match by frequency.
    idx1 = int(pos[np.argmin(np.abs(res.frequencies_hz[pos] - f1))])
    idx2 = int(pos[np.argmin(np.abs(res.frequencies_hz[pos] - f2))])

    np.testing.assert_allclose(res.frequencies_hz[idx1], f1, atol=1e-6)
    np.testing.assert_allclose(res.frequencies_hz[idx2], f2, atol=1e-6)
    np.testing.assert_allclose(res.growth_rates_per_s[idx1], -1.0 / tau1, atol=1e-6)
    np.testing.assert_allclose(res.growth_rates_per_s[idx2], -1.0 / tau2, atol=1e-6)
    np.testing.assert_allclose(res.timescales_s[idx1], tau1, atol=1e-6)
    np.testing.assert_allclose(res.timescales_s[idx2], tau2, atol=1e-6)
    assert _phase_aligned_cos(res.modes[:, idx1], m1) > 0.9999
    assert _phase_aligned_cos(res.modes[:, idx2], m2) > 0.9999
    assert res.spectral_radius < 1.0


def test_delay_embedding_recovers_single_channel_standing_wave() -> None:
    dt_s = 0.005
    f0 = 12.0
    t = np.arange(300, dtype=np.float64) * dt_s
    x = np.cos(2.0 * math.pi * f0 * t)[None, :]  # (1, 300)

    r_nodelay = dynamic_mode_decomposition(
        x, dt_s, n_delays=1, null_method="time_shuffle", n_surrogates=0, signal_class="lfp"
    )
    assert r_nodelay.rank == 1
    assert np.all(np.abs(r_nodelay.frequencies_hz) < 1e-6)

    r_delay = dynamic_mode_decomposition(
        x, dt_s, rank=2, n_delays=4, null_method="time_shuffle", n_surrogates=0, signal_class="lfp"
    )
    assert r_delay.rank == 2
    assert r_delay.r2 > 0.99999
    assert np.max(np.abs(r_delay.frequencies_hz)) == pytest.approx(f0, abs=1e-6)

    # P0 regression: n_delays >= 2 must score the newest future target x(t + n_delays),
    # NEVER an input delay row (which would give spurious r2 == 1.0 on white noise!).
    rng = np.random.default_rng(314)
    wn = rng.standard_normal((8, 3, 60))
    r_wn = dynamic_mode_decomposition(
        wn, dt_s, rank=None, n_delays=3, n_folds=4,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    assert r_wn.r2 < 0.3
    assert r_wn.cv_r2 is not None and r_wn.cv_r2 < 0.1
    r_wn_s = dynamic_mode_decomposition(
        wn, dt_s, rank=None, n_delays=3, n_folds=0,
        null_method="circular_shift", n_surrogates=19, rng=3, signal_class="lfp",
    )
    assert r_wn_s.p_value is not None and r_wn_s.surrogate_r2_mean is not None
    assert r_wn_s.surrogate_r2_mean < 0.3


def test_multitrial_cv_and_no_boundary_straddling() -> None:
    rng = np.random.default_rng(77)
    dt_s = 0.005
    n_trials, n_ch, n_times = 12, 4, 80
    # Coupled 2-mode damped system with discontinuous random initial states per trial.
    q, _ = np.linalg.qr(rng.standard_normal((n_ch, n_ch)))
    omega = 2.0 * math.pi * 15.0 * dt_s
    lam = math.exp(-dt_s / 0.2)
    rot = np.array([[lam * math.cos(omega), -lam * math.sin(omega)],
                    [lam * math.sin(omega), lam * math.cos(omega)]])
    a_true = np.zeros((n_ch, n_ch))
    a_true[:2, :2] = rot
    a_true[2:, 2:] = 0.7 * np.eye(2)
    a_mat = q @ a_true @ q.T

    trials = np.empty((n_trials, n_ch, n_times), dtype=np.float64)
    for j in range(n_trials):
        state = rng.standard_normal(n_ch) * 5.0
        for t in range(n_times):
            trials[j, :, t] = state
            state = a_mat @ state + 0.05 * rng.standard_normal(n_ch)
        # Add huge discontinuous per-trial offset if center=False; test dynamics jump only.
        if j % 2 == 1:
            trials[j] *= -3.0

    r_cv = dynamic_mode_decomposition(
        trials, dt_s, rank=4, n_delays=1, n_folds=4,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    assert r_cv.cv_r2 is not None and r_cv.cv_r2 > 0.95
    assert np.min(np.abs(np.abs(r_cv.frequencies_hz) - 15.0)) < 0.5

    noise = rng.standard_normal((n_trials, n_ch, n_times))
    r_noise = dynamic_mode_decomposition(
        noise, dt_s, n_folds=4, null_method="circular_shift", n_surrogates=0, signal_class="lfp"
    )
    assert r_noise.cv_r2 is not None and r_noise.cv_r2 < 0.1


def test_surrogates_null_and_coupled_rejection() -> None:
    rng = np.random.default_rng(19)
    dt_s = 0.01
    n_trials, n_ch, n_times = 6, 4, 60

    # Coupled cross-channel rotational system -> circular_shift rejects.
    omega = 2.0 * math.pi * 10.0 * dt_s
    a_mat = np.array([
        [0.9 * math.cos(omega), -0.9 * math.sin(omega), 0.0, 0.0],
        [0.9 * math.sin(omega), 0.9 * math.cos(omega), 0.0, 0.0],
        [0.0, 0.5, 0.5, 0.0],
        [0.0, 0.0, 0.5, 0.5],
    ])
    coupled = np.zeros((n_trials, n_ch, n_times))
    for j in range(n_trials):
        s = rng.standard_normal(n_ch)
        for t in range(n_times):
            coupled[j, :, t] = s
            s = a_mat @ s + 0.2 * rng.standard_normal(n_ch)

    r_coupled = dynamic_mode_decomposition(
        coupled, dt_s, rank=4, n_folds=3,
        null_method="circular_shift", n_surrogates=29, rng=5, signal_class="lfp",
    )
    assert r_coupled.p_value is not None and r_coupled.p_value < 0.05

    # Uncoupled periodic AR(1) channels (no endpoint-wrap jump) -> circular_shift stays null.
    uncoupled = np.zeros((n_trials, n_ch, n_times))
    f_grid = np.fft.rfftfreq(n_times)
    h_ar = 1.0 / (1.0 - 0.7 * np.exp(-2j * math.pi * f_grid))
    for j in range(n_trials):
        for c in range(n_ch):
            uncoupled[j, c] = np.fft.irfft(
                np.fft.rfft(rng.standard_normal(n_times)) * h_ar, n=n_times
            )

    r_uncoupled = dynamic_mode_decomposition(
        uncoupled, dt_s, rank=4, n_folds=3,
        null_method="circular_shift", n_surrogates=29, rng=6, signal_class="lfp",
    )
    assert r_uncoupled.p_value is not None and r_uncoupled.p_value > 0.05

    # time_shuffle rejects AR(1) temporal structure and accepts IID noise.
    r_ts_ar = dynamic_mode_decomposition(
        uncoupled, dt_s, n_folds=3, null_method="time_shuffle", n_surrogates=29, rng=7,
        signal_class="lfp",
    )
    assert r_ts_ar.p_value is not None and r_ts_ar.p_value < 0.05

    iid = rng.standard_normal((n_trials, n_ch, n_times))
    r_ts_iid = dynamic_mode_decomposition(
        iid, dt_s, n_folds=3, null_method="time_shuffle", n_surrogates=29, rng=8,
        signal_class="generic",
    )
    assert r_ts_iid.p_value is not None and r_ts_iid.p_value > 0.05


def test_modes_ranks_scales_nilpotent_degenerate_rng_and_json() -> None:
    dt_s = 0.005
    x, _, _ = _simulate_two_mode_oscillator(n_times=160, dt_s=dt_s)
    base = dynamic_mode_decomposition(
        x, dt_s, rank=0.99, exact=True, center=False,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    r_proj = dynamic_mode_decomposition(
        x, dt_s, rank=base.rank, exact=False, center=True,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    assert r_proj.r2 > 0.999

    # Extreme scale invariance (1e-200 and 1e200) for both n_folds=0 and n_folds=3.
    for factor in (1e-200, 1e200):
        rs = dynamic_mode_decomposition(
            x * factor, dt_s, rank=4, exact=True,
            null_method="circular_shift", n_surrogates=0, signal_class="lfp",
        )
        np.testing.assert_allclose(rs.r2, base.r2, atol=1e-6)
        np.testing.assert_allclose(rs.spectral_radius, base.spectral_radius, atol=1e-6)
        np.testing.assert_allclose(rs.mode_amplitudes, base.mode_amplitudes[:4] * factor, rtol=1e-5)

    rng_cv = np.random.default_rng(42)
    x_3d = np.stack([x[:, :60] + 0.05 * rng_cv.standard_normal((6, 60)) for _ in range(6)], axis=0)
    cv_base = dynamic_mode_decomposition(
        x_3d, dt_s, rank=4, n_folds=3, center=True,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    for factor in (1e-200, 1e200):
        cv_sc = dynamic_mode_decomposition(
            x_3d * factor, dt_s, rank=4, n_folds=3, center=True,
            null_method="circular_shift", n_surrogates=0, signal_class="lfp",
        )
        assert cv_sc.cv_r2 is not None and cv_base.cv_r2 is not None
        np.testing.assert_allclose(cv_sc.cv_r2, cv_base.cv_r2, atol=1e-6)

    # P1-4 regression: 2 trials offset at +10 and -10 with alternating ripple (-1)**t (A = -1):
    # fold predictions land at -10 - 20 = -30 (residual 40 vs grand-centered target +10),
    # giving exact analytical cv_r2 = 1 - 40^2 / 10^2 = -15.0 (buggy per-fold TSS gave -3.0).
    ripple = 1e-4 * ((-1.0) ** np.arange(10))
    x_c2 = np.stack(
        [np.full((2, 10), 10.0) + ripple, np.full((2, 10), -10.0) + ripple], axis=0
    )
    r_c2 = dynamic_mode_decomposition(
        x_c2, dt_s, center=True, n_folds=2,
        null_method="circular_shift", n_surrogates=0, signal_class="generic",
    )
    assert r_c2.cv_r2 is not None
    np.testing.assert_allclose(r_c2.cv_r2, -15.0, atol=1e-3)

    # P1-2 regression: asymmetric [-1.5e308, +1.5e308] beside O(1) channel under center=True.
    arr_ext = np.zeros((2, 100), dtype=np.float64)
    arr_ext[0, :] = -1.5e308
    arr_ext[0, 0] = 1.5e308
    arr_ext[1, :] = np.sin(np.linspace(0.0, 4.0 * math.pi, 100))
    r_ext = dynamic_mode_decomposition(
        arr_ext, dt_s, center=True, null_method="circular_shift", n_surrogates=0,
        signal_class="generic",
    )
    assert np.isfinite(r_ext.r2) and np.all(np.isfinite(np.abs(r_ext.modes)))

    # 3-D asymmetric +-1.5e308 with differing fold means must NOT emit spurious cv_r2 == 1.0.
    ext_3d = np.full((3, 2, 20), -1.5e308, dtype=np.float64)
    ext_3d[0, 0, 0] = 1.5e308
    ext_3d[1, 0, :3] = 1.5e308
    ext_3d[2, 0, :5] = 1.5e308
    ext_3d[:, 1, :] = np.sin(np.linspace(0.0, 2.0 * math.pi, 20))
    r_ext_cv = dynamic_mode_decomposition(
        ext_3d, dt_s, center=True, n_folds=3,
        null_method="circular_shift", n_surrogates=0, signal_class="generic",
    )
    assert r_ext_cv.cv_r2 is not None and (math.isnan(r_ext_cv.cv_r2) or r_ext_cv.cv_r2 < 0.99)

    # Huge same-sign DC offset 1e9 + 1e-3 * x (float64 ULP ~1.2e-7) with center=True.
    r_off_ref = dynamic_mode_decomposition(
        x[:, :80], dt_s, rank=4, center=True,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    r_off = dynamic_mode_decomposition(
        1e9 + 1e-3 * x[:, :80], dt_s, rank=4, center=True,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    np.testing.assert_allclose(r_off.r2, r_off_ref.r2, atol=1e-4)

    # Mixed flat + active channels & rank int > numerical rank.
    arr_dup = np.vstack([x[:2, :40], x[:2, :40], np.full((1, 40), 0.3)])
    r_dup = dynamic_mode_decomposition(
        arr_dup, dt_s, rank=5, center=True, null_method="circular_shift", n_surrogates=0,
        signal_class="lfp",
    )
    assert r_dup.rank <= r_dup.diagnostics["numerical_rank"] < 5

    # Extreme small dt_s=1e-308: overflowing growth rate yields NaN timescale (never 0.0).
    r_dt = dynamic_mode_decomposition(
        x[:, :40], 1e-308, rank=4, null_method="circular_shift", n_surrogates=0,
        signal_class="lfp",
    )
    inf_g = np.where(~np.isfinite(r_dt.growth_rates_per_s))[0]
    assert np.all(np.isnan(r_dt.timescales_s[inf_g]))

    # Zero-eigenvalue nilpotent shift system (lambda == 0 -> finite modes, NaN growth/tau).
    shift_x = np.zeros((3, 10), dtype=np.float64)
    shift_x[0, 0] = 1.0
    shift_x[1, 1] = 1.0
    shift_x[2, 2] = 1.0
    r_nil = dynamic_mode_decomposition(
        shift_x, 0.01, exact=True, null_method="circular_shift", n_surrogates=0, signal_class="generic"
    )
    assert np.all(np.isfinite(np.abs(r_nil.modes)))
    assert r_nil.diagnostics["n_zero_eigenvalues"] >= 1
    zero_idx = np.where(np.abs(r_nil.eigenvalues) <= 1e-15)[0]
    assert np.all(np.isnan(r_nil.growth_rates_per_s[zero_idx]))
    assert np.all(np.isnan(r_nil.timescales_s[zero_idx]))

    # Constant/zero input -> is_degenerate=True.
    r_flat = dynamic_mode_decomposition(
        np.full((3, 20), 0.3), 0.01, center=True,
        null_method="circular_shift", n_surrogates=5, rng=1, signal_class="lfp",
    )
    assert r_flat.is_degenerate is True and r_flat.rank == 0 and math.isnan(r_flat.r2)
    assert r_flat.p_value is not None and math.isnan(r_flat.p_value)

    r_zero = dynamic_mode_decomposition(
        np.zeros((3, 20)), 0.01, null_method="circular_shift", n_surrogates=0, signal_class="lfp"
    )
    assert r_zero.is_degenerate is True

    # n_surrogates=1 yields NaN surrogate_r2_std and finite p_value.
    r_s1 = dynamic_mode_decomposition(
        x[:, :40], dt_s, null_method="circular_shift", n_surrogates=1, rng=2, signal_class="lfp"
    )
    assert r_s1.surrogate_r2_std is not None and math.isnan(r_s1.surrogate_r2_std)
    assert r_s1.p_value is not None and math.isfinite(r_s1.p_value)

    # RNG replay & DictAccessMixin / JSON round-trip.
    rn = dynamic_mode_decomposition(
        x[:, :40], dt_s, null_method="circular_shift", n_surrogates=7, rng=None, signal_class="lfp"
    )
    rr = dynamic_mode_decomposition(
        x[:, :40], dt_s, null_method="circular_shift", n_surrogates=7,
        rng=rn.seed_entropy, signal_class="lfp",
    )
    assert rn.p_value == rr.p_value
    assert rn["n_channels"] == 6
    encoded = json.dumps(rn.to_dict())
    decoded = json.loads(encoded)
    assert "real" in decoded["eigenvalues"] and "imag" in decoded["modes"]
    assert hasattr(jnwb, "dynamic_mode_decomposition") and hasattr(jnwb, "DMDResult")


def test_validation_errors() -> None:
    x = np.random.default_rng(0).standard_normal((3, 20))
    with pytest.raises(TypeError):
        dynamic_mode_decomposition(x, 0.01)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        dynamic_mode_decomposition(x, 0.01, null_method="circular_shift", n_surrogates=0, rng=1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        dynamic_mode_decomposition(x, "0.01", null_method="circular_shift", n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        dynamic_mode_decomposition(x, 0.01, rank="bad", null_method="circular_shift", n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="boolean"):
        dynamic_mode_decomposition(np.ones((3, 10), dtype=bool), 0.01, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="complex"):
        dynamic_mode_decomposition(x + 1j, 0.01, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="masked"):
        dynamic_mode_decomposition(np.ma.masked_array(x), 0.01, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="DataFrame"):
        dynamic_mode_decomposition(pd.DataFrame(x), 0.01, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="non-finite"):
        xb = x.copy()
        xb[0, 0] = np.nan
        dynamic_mode_decomposition(xb, 0.01, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="2-D or 3-D"):
        dynamic_mode_decomposition(x[0], 0.01, null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError, match="n_delays \\+ 2"):
        dynamic_mode_decomposition(x[:, :2], 0.01, n_delays=1, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="dt_s"):
        dynamic_mode_decomposition(x, 0.0, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="underflows"):
        dynamic_mode_decomposition(x, 1e-320, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="integer rank"):
        dynamic_mode_decomposition(x, 0.01, rank=10, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="energy fraction"):
        dynamic_mode_decomposition(x, 0.01, rank=1.5, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="n_folds"):
        dynamic_mode_decomposition(x, 0.01, n_folds=1, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="3-D"):
        dynamic_mode_decomposition(x, 0.01, n_folds=2, null_method="circular_shift", n_surrogates=0)
    with pytest.raises(ValueError, match="n_channels >= 2"):
        dynamic_mode_decomposition(x[:1], 0.01, null_method="circular_shift", n_surrogates=3)
    with pytest.raises(ValueError, match="null_method"):
        dynamic_mode_decomposition(x, 0.01, null_method="bad", n_surrogates=0)
    with pytest.raises(ValueError, match="n_surrogates"):
        dynamic_mode_decomposition(x, 0.01, null_method="circular_shift", n_surrogates=-1)
    with pytest.raises(ValueError, match="signal_class"):
        dynamic_mode_decomposition(x, 0.01, null_method="circular_shift", n_surrogates=0, signal_class="invalid")
