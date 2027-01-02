"""Tests for :func:`jnwb.connectivity.amplitude_envelope_correlation`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from jnwb import AmplitudeEnvelopeCorrelationResult, amplitude_envelope_correlation


def _modulated_band(
    rng: np.random.Generator,
    n_trials: int,
    n_samples: int,
    fs: float,
    env: np.ndarray,
    f_carrier: float = 20.0,
) -> np.ndarray:
    """Narrowband carrier with independent random phase per trial scaled by ``env``."""
    t = np.arange(n_samples, dtype=np.float64) / fs
    phases = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
    carrier = np.cos(2.0 * np.pi * f_carrier * t[None, :] + phases)
    noise = 0.05 * rng.normal(size=(n_trials, n_samples))
    return env * carrier + noise


def test_zero_lag_mixing_suppressed_by_orthogonalization() -> None:
    rng = np.random.default_rng(101)
    fs = 250.0
    n_trials, n_samples = 16, 400
    t = np.arange(n_samples, dtype=np.float64) / fs
    env = 1.0 + 0.7 * np.sin(2.0 * np.pi * 1.5 * t[None, :] + rng.uniform(0, 2 * np.pi, (n_trials, 1)))
    x = _modulated_band(rng, n_trials, n_samples, fs, env, f_carrier=20.0)

    # Noiseless exact zero-lag copy -> orth_aec must hit exact 0.0 via collinearity guard.
    r_exact = amplitude_envelope_correlation(
        np.stack([x, 2.5 * x], axis=1),
        fs=fs, band_hz=(12.0, 28.0), edge_trim_s=0.08,
        n_surrogates=0, signal_class="lfp",
    )
    assert isinstance(r_exact, AmplitudeEnvelopeCorrelationResult)
    assert r_exact.is_degenerate is False
    assert r_exact.raw_aec[0, 1] > 0.99
    assert r_exact.orth_aec[0, 1] == pytest.approx(0.0, abs=1e-12)
    assert r_exact.zero_lag_leakage[0, 1] > 0.99

    # Noisy instantaneous mixing Y = 1.2 * X + independent broadband noise.
    noise_y = 0.4 * rng.normal(size=(n_trials, n_samples))
    y_mix = 1.2 * x + noise_y
    r_mix = amplitude_envelope_correlation(
        np.stack([x, y_mix], axis=1),
        fs=fs, band_hz=(12.0, 28.0), edge_trim_s=0.08,
        n_surrogates=49, surrogate_method="trial_shuffle", rng=7, signal_class="lfp",
    )
    r_raw = amplitude_envelope_correlation(
        np.stack([x, y_mix], axis=1),
        fs=fs, band_hz=(12.0, 28.0), orthogonalize=False, edge_trim_s=0.08,
        n_surrogates=49, surrogate_method="trial_shuffle", rng=7, signal_class="lfp",
    )
    assert r_raw.p_values is not None and r_raw.p_values[0, 1] == pytest.approx(0.02)
    assert r_mix.raw_aec[0, 1] > 0.7
    assert abs(r_mix.orth_aec[0, 1]) < 0.2
    assert r_mix.zero_lag_leakage[0, 1] > 0.5
    assert r_mix.p_values is not None and r_mix.p_values[0, 1] > 0.05


def test_true_envelope_comodulation_detected_linear_and_log() -> None:
    rng = np.random.default_rng(2027)
    fs = 250.0
    n_trials, n_samples = 24, 400
    t = np.arange(n_samples, dtype=np.float64) / fs
    shared_env = 1.0 + 0.8 * np.sin(
        2.0 * np.pi * 1.5 * t[None, :] + rng.uniform(0, 2 * np.pi, (n_trials, 1))
    )
    ind_env = 1.0 + 0.8 * np.sin(
        2.0 * np.pi * 1.5 * t[None, :] + rng.uniform(0, 2 * np.pi, (n_trials, 1))
    )
    ch0 = _modulated_band(rng, n_trials, n_samples, fs, shared_env, f_carrier=20.0)
    ch1 = _modulated_band(rng, n_trials, n_samples, fs, shared_env, f_carrier=20.0)
    ch2 = _modulated_band(rng, n_trials, n_samples, fs, ind_env, f_carrier=20.0)
    data = np.stack([ch0, ch1, ch2], axis=1)

    for mode in ("linear", "log"):
        res = amplitude_envelope_correlation(
            data, fs=fs, band_hz=(12.0, 28.0), envelope_transform=mode,
            edge_trim_s=0.08, n_surrogates=99, surrogate_method="auto",
            rng=11, signal_class="eeg",
        )
        assert res.params["surrogate_scheme"] == "trial_shuffle"
        assert res.orth_aec[0, 1] > 0.5
        assert abs(res.orth_aec[0, 2]) < 0.25
        assert res.p_values is not None and res.p_values[0, 1] == pytest.approx(0.01)
        assert res.q_values is not None and res.significant is not None
        assert bool(res.significant[0, 1]) is True
        assert res.p_global == pytest.approx(0.01)

    # orthogonalize=False tests raw_aec explicitly.
    r_raw = amplitude_envelope_correlation(
        data, fs=fs, band_hz=(12.0, 28.0), orthogonalize=False,
        edge_trim_s=0.08, n_surrogates=49, rng=11, signal_class="eeg",
    )
    assert r_raw.diagnostics["statistic_tested"] == "raw_aec"
    assert r_raw.p_values is not None and r_raw.p_values[0, 1] == pytest.approx(0.02)


def test_continuous_2d_circular_shift_and_null_calibration() -> None:
    rng = np.random.default_rng(314)
    fs = 250.0
    # 2-D continuous auto-selects circular_shift.
    x_2d = rng.normal(size=(2, 1200))
    res = amplitude_envelope_correlation(
        x_2d, fs=fs, band_hz=(10.0, 25.0), edge_trim_s=0.08,
        n_surrogates=49, surrogate_method="auto", rng=5, signal_class="generic",
    )
    assert res.n_trials == 1
    assert res.params["surrogate_scheme"] == "circular_shift"
    assert res.p_values is not None and 0.0 < res.p_values[0, 1] <= 1.0

    # Empirical null false-positive rate check across 40 independent pairs (trial_shuffle & circular_shift).
    fp_shuf = 0
    fp_shift = 0
    for seed in range(40):
        g = np.random.default_rng(1000 + seed)
        d3 = g.normal(size=(12, 2, 300))
        r1 = amplitude_envelope_correlation(
            d3, fs=fs, band_hz=(10.0, 25.0), n_surrogates=49,
            surrogate_method="trial_shuffle", rng=seed, signal_class="lfp",
        )
        r2 = amplitude_envelope_correlation(
            d3[:2], fs=fs, band_hz=(10.0, 25.0), n_surrogates=49,
            surrogate_method="circular_shift", rng=seed, signal_class="lfp",
        )
        if r1.p_values is not None and r1.p_values[0, 1] <= 0.05:
            fp_shuf += 1
        if r2.p_values is not None and r2.p_values[0, 1] <= 0.05:
            fp_shift += 1
    assert fp_shuf <= 6
    assert fp_shift <= 7


def test_extreme_scales_degenerate_rng_replay_and_json() -> None:
    rng = np.random.default_rng(77)
    fs = 250.0
    data = rng.normal(size=(8, 3, 250))
    base = amplitude_envelope_correlation(
        data, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=19, rng=42, signal_class="lfp"
    )
    for fac in (1e-100, 1e100):
        scaled = amplitude_envelope_correlation(
            data * fac, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=19, rng=42, signal_class="lfp"
        )
        np.testing.assert_allclose(scaled.raw_aec, base.raw_aec, atol=1e-12)
        np.testing.assert_allclose(scaled.orth_aec, base.orth_aec, atol=1e-12)

    data_308 = data / float(np.max(np.abs(data))) * 1e308
    r_308 = amplitude_envelope_correlation(
        data_308, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, signal_class="lfp"
    )
    np.testing.assert_allclose(r_308.orth_aec, base.orth_aec, atol=1e-12)

    # Constant channels -> clean degenerate return.
    deg = amplitude_envelope_correlation(
        np.full((4, 2, 200), 0.3), fs=250.0, band_hz=(10.0, 25.0),
        n_surrogates=10, rng=1, signal_class="lfp",
    )
    assert deg.is_degenerate is True
    assert deg.diagnostics["reason"] == "insufficient_active_channels"
    assert deg.p_global is not None and math.isnan(deg.p_global)

    # One constant channel among three -> inactive channel stays NaN, active pair finite.
    mixed = data.copy()
    mixed[:, 1, :] = 0.5
    rm = amplitude_envelope_correlation(
        mixed, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=9, rng=3, signal_class="lfp"
    )
    assert rm.is_degenerate is False
    assert math.isnan(rm.orth_aec[1, 0]) and math.isfinite(rm.orth_aec[0, 2])

    # Verify auto threshold selects circular_shift for n_trials=4 (< 7).
    r_auto4 = amplitude_envelope_correlation(
        data[:4], fs=fs, band_hz=(10.0, 25.0), n_surrogates=19,
        surrogate_method="auto", rng=5, signal_class="lfp",
    )
    assert r_auto4.params["surrogate_scheme"] == "circular_shift"

    # n_active >= 3 circular_shift with large min_shift_s must NOT pile up near zero.
    d3_3ch = rng.normal(size=(2, 3, 250))
    r_3ch = amplitude_envelope_correlation(
        d3_3ch, fs=fs, band_hz=(10.0, 25.0), n_surrogates=29,
        surrogate_method="circular_shift", min_shift_s=0.45, rng=9, signal_class="lfp",
    )
    assert r_3ch.diagnostics["min_shift_samples"] == 0
    assert r_3ch.p_values is not None and np.all(np.isfinite(r_3ch.p_values[np.triu_indices(3, 1)]))

    # Full S_M sampling: n_trials=2 trial_shuffle draws identity ~50% of the time (not p=1/(B+1)).
    d_two = rng.normal(size=(2, 2, 200))
    with pytest.warns(RuntimeWarning, match="limited permutation granularity"):
        r_t2 = amplitude_envelope_correlation(
            d_two, fs=fs, band_hz=(10.0, 25.0), n_surrogates=99,
            surrogate_method="trial_shuffle", rng=2, signal_class="lfp",
        )
    assert r_t2.p_values is not None and r_t2.p_values[0, 1] >= 0.35

    # Distinct constant trials (0.3 and 0.7) must be detected as inactive without residue.
    c_distinct = np.empty((2, 2, 200), dtype=np.float64)
    c_distinct[0, :, :] = 0.3
    c_distinct[1, :, :] = 0.7
    r_cd = amplitude_envelope_correlation(
        c_distinct, fs=fs, band_hz=(10.0, 25.0), n_surrogates=0, signal_class="lfp"
    )
    assert r_cd.is_degenerate is True
    assert r_cd.diagnostics["active_channels"] == 0

    # Asymmetric per-channel extreme scales (1e-100 vs 1e100).
    d_asym = data.copy()
    d_asym[:, 0, :] *= 1e-100
    d_asym[:, 1, :] *= 1e100
    r_asym = amplitude_envelope_correlation(
        d_asym, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, signal_class="lfp"
    )
    np.testing.assert_allclose(r_asym.orth_aec, base.orth_aec, atol=1e-12)

    # Zero-amplitude samples & near-collinear residual in log mode must not blow up.
    from jnwb.connectivity._aec import _directional_orth_corr

    n_pts = 400
    t_v = np.arange(n_pts, dtype=np.float64) / fs
    env = 1.0 + 0.6 * np.sin(2.0 * np.pi * 2.5 * t_v)
    zr = env * np.exp(1j * 2.0 * np.pi * 20.0 * t_v)
    zr[:100] = 0.0
    zt = env * np.exp(1j * (2.0 * np.pi * 20.0 * t_v + 0.0)) + 1e-11 * rng.normal(size=n_pts)
    r_log_tiny = _directional_orth_corr(np.abs(zr), np.where(np.abs(zr) > 0, zr / np.where(np.abs(zr) > 0, np.abs(zr), 1.0), 0.0), zt, float(np.max(np.abs(zt))), float(np.max(np.abs(zr))), "log")
    assert math.isfinite(r_log_tiny)

    # n_surrogates=1 yields NaN z_scores and finite p_values.
    r_s1 = amplitude_envelope_correlation(
        data, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=1, rng=4, signal_class="lfp"
    )
    assert r_s1.z_scores is not None and np.all(np.isnan(r_s1.z_scores))
    assert r_s1.p_values is not None and np.isfinite(r_s1.p_values[0, 1])

    # min_shift_s=0.0 warns.
    with pytest.warns(RuntimeWarning, match="min_shift_s=0.0"):
        amplitude_envelope_correlation(
            data[0, :2], fs=250.0, band_hz=(10.0, 25.0), n_surrogates=5,
            surrogate_method="circular_shift", min_shift_s=0.0, rng=1, signal_class="lfp",
        )

    # RNG entropy replay & JSON round-trip.
    rn = amplitude_envelope_correlation(
        data, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=19, rng=None, signal_class="lfp"
    )
    rr = amplitude_envelope_correlation(
        data, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=19,
        rng=rn.seed_entropy, signal_class="lfp",
    )
    assert rn.p_values is not None and rr.p_values is not None
    np.testing.assert_allclose(rn.p_values, rr.p_values)
    assert rn["p_global"] == rn.p_global
    decoded = json.loads(json.dumps(rn.to_dict()))
    assert decoded["p_global"] == pytest.approx(rn.p_global)


def test_invalid_inputs() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=(4, 2, 200))
    with pytest.raises(ValueError, match="non-finite"):
        xb = x.copy()
        xb[0, 0, 0] = np.nan
        amplitude_envelope_correlation(
            xb, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="boolean"):
        amplitude_envelope_correlation(
            np.ones((4, 2, 100), dtype=bool), fs=250.0, band_hz=(10.0, 25.0),
            n_surrogates=0, signal_class="lfp",
        )
    with pytest.raises(ValueError, match="real numeric"):
        amplitude_envelope_correlation(
            x + 1j, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="2-D or 3-D"):
        amplitude_envelope_correlation(
            pd.DataFrame(x[0]), fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="band_hz"):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(25.0, 10.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="band_hz"):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(10.0, 125.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="envelope_transform"):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(10.0, 25.0), envelope_transform="sqrt",
            n_surrogates=0, signal_class="lfp",
        )
    with pytest.raises(ValueError, match="orthogonalize"):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(10.0, 25.0), orthogonalize=1,
            n_surrogates=0, signal_class="lfp",
        )
    with pytest.raises(ValueError, match="too short"):
        amplitude_envelope_correlation(
            x[:, :, :20], fs=250.0, band_hz=(10.0, 25.0), filter_order=4,
            n_surrogates=0, signal_class="lfp",
        )
    with pytest.raises(ValueError, match="trial_shuffle"):
        amplitude_envelope_correlation(
            x[0], fs=250.0, band_hz=(10.0, 25.0),
            n_surrogates=5, surrogate_method="trial_shuffle", signal_class="lfp",
        )
    with pytest.raises(ValueError, match="fdr_alpha"):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, fdr_alpha=1.0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="overflows"):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=1e308, n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(TypeError):
        amplitude_envelope_correlation(x, fs=250.0, band_hz=(10.0, 25.0), signal_class="lfp")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        amplitude_envelope_correlation(
            x, fs=250.0, band_hz=(10.0, 25.0), n_surrogates=0, rng=1.5, signal_class="lfp"
        )
