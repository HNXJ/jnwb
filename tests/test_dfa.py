"""Tests for Detrended Fluctuation Analysis (jnwb.spectral._dfa)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

import jnwb


def _pink_noise(rng: np.random.Generator, n: int, beta: float = 1.0) -> np.ndarray:
    """Generate Gaussian 1/f^beta power-spectrum noise of length n."""
    freqs = np.fft.rfftfreq(n, d=1.0)
    spec = np.zeros_like(freqs, dtype=np.complex128)
    pos = freqs > 0
    amps = freqs[pos] ** (-0.5 * beta)
    phases = rng.uniform(0.0, 2.0 * np.pi, size=int(np.sum(pos)))
    spec[pos] = amps * np.exp(1j * phases)
    if n % 2 == 0:
        spec[-1] = abs(spec[-1])
    x = np.fft.irfft(spec, n=n)
    return (x - np.mean(x)) / np.std(x)


def test_dfa_white_pink_brownian_and_antipersistent_exponents():
    rng = np.random.default_rng(123)
    n = 8192
    white = rng.standard_normal(n)
    pink = _pink_noise(rng, n, beta=1.0)
    brown = np.cumsum(rng.standard_normal(n))
    diff_white = np.diff(rng.standard_normal(n + 1))

    res_w = jnwb.detrended_fluctuation_analysis(
        white, min_window=16, max_window=512, n_windows=12,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    res_p = jnwb.detrended_fluctuation_analysis(
        pink, min_window=16, max_window=512, n_windows=12,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    res_b = jnwb.detrended_fluctuation_analysis(
        brown, min_window=16, max_window=512, n_windows=12,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    res_d = jnwb.detrended_fluctuation_analysis(
        diff_white, min_window=16, max_window=512, n_windows=12,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )

    assert not res_w.is_degenerate
    assert 0.42 <= res_w.alpha <= 0.58
    assert 0.88 <= res_p.alpha <= 1.12
    assert 1.38 <= res_b.alpha <= 1.62
    assert res_d.alpha < 0.20
    assert res_w.r_squared > 0.98
    assert res_p.r_squared > 0.98
    assert res_b.r_squared > 0.98


def test_dfa_polynomial_detrending_orders_and_exact_polynomial_guard():
    rng = np.random.default_rng(7)
    n = 4096
    t = np.linspace(-1.0, 1.0, n)
    white = rng.standard_normal(n)
    with_linear_drift = white + 50.0 * t
    with_quad_drift = white + 5000.0 * (t ** 2)

    r1 = jnwb.detrended_fluctuation_analysis(
        with_linear_drift, order=1, min_window=16, max_window=256,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    r2 = jnwb.detrended_fluctuation_analysis(
        with_linear_drift, order=2, min_window=16, max_window=256,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    assert r1.alpha > 0.90  # DFA1 biased upward by linear trend (quadratic in profile)
    assert 0.40 <= r2.alpha <= 0.62

    rq2 = jnwb.detrended_fluctuation_analysis(
        with_quad_drift, order=2, min_window=16, max_window=256,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    rq3 = jnwb.detrended_fluctuation_analysis(
        with_quad_drift, order=3, min_window=16, max_window=256,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    assert rq2.alpha > 0.90
    assert 0.40 <= rq3.alpha <= 0.62

    # Exact linear ramp has quadratic cumulative profile -> DFA2 residual is zero.
    ramp = np.linspace(0.0, 1.0, 512)
    r_ramp = jnwb.detrended_fluctuation_analysis(
        ramp, order=2, min_window=8, max_window=64,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_ramp.is_degenerate
    assert np.isnan(r_ramp.alpha)
    assert np.all(r_ramp.fluctuation == 0.0)
    assert r_ramp.diagnostics["reason"] == "insufficient_positive_fluctuation_windows"

    # Exact quadratic has cubic cumulative profile -> DFA3 residual is zero.
    quad = t[:512] ** 2
    r_quad = jnwb.detrended_fluctuation_analysis(
        quad, order=3, min_window=8, max_window=64,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_quad.is_degenerate
    assert np.isnan(r_quad.alpha)
    assert np.all(r_quad.fluctuation == 0.0)

    # Partial degeneracy: one exact linear ramp + one white-noise trial with DFA2.
    mixed = np.vstack([ramp, white[:512]])
    r_mixed = jnwb.detrended_fluctuation_analysis(
        mixed, order=2, min_window=8, max_window=64,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    assert not r_mixed.is_degenerate
    assert np.isnan(r_mixed.per_trial_alpha[0])
    assert np.isfinite(r_mixed.per_trial_alpha[1])


def test_dfa_scale_shift_invariance_and_extreme_float64():
    rng = np.random.default_rng(11)
    x = rng.standard_normal(1024)
    base = jnwb.detrended_fluctuation_analysis(
        x, min_window=8, max_window=128, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    assert base.alpha == base.per_trial_alpha[0]

    shifted = jnwb.detrended_fluctuation_analysis(
        3.5 * x + 100.0, min_window=8, max_window=128, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    np.testing.assert_allclose(shifted.alpha, base.alpha, rtol=1e-10, atol=1e-10)
    np.testing.assert_allclose(shifted.fluctuation, 3.5 * base.fluctuation, rtol=1e-10)

    # Extreme magnitudes (1e±200) and near-overflow (±1.5e308) stay finite in alpha & r2.
    for scale in (1e-200, 1e200):
        res = jnwb.detrended_fluctuation_analysis(
            x * scale, min_window=8, max_window=128, n_windows=8,
            null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
        )
        assert not res.is_degenerate
        np.testing.assert_allclose(res.alpha, base.alpha, rtol=1e-12, atol=1e-12)
        assert res.alpha == res.per_trial_alpha[0]
        np.testing.assert_allclose(res.fluctuation, base.fluctuation * scale, rtol=1e-10)

    big = np.where(x >= 0.0, 1.5e308, -1.5e308)
    res_big = jnwb.detrended_fluctuation_analysis(
        big, min_window=8, max_window=128, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    assert not res_big.is_degenerate
    assert np.isfinite(res_big.alpha)
    assert np.isfinite(res_big.intercept)
    assert np.isfinite(res_big.r_squared)
    assert res_big.alpha == res_big.per_trial_alpha[0]
    assert np.all(np.isfinite(res_big.fluctuation) | np.isposinf(res_big.fluctuation))
    assert json.loads(json.dumps(res_big.to_dict()))["alpha"] == pytest.approx(res_big.alpha)

    # Near-ULP offset: input itself quantizes to ULP(1e8) ~ 1.49e-8; Sterbenz
    # subtract-before-divide matches the shifted copy to machine precision.
    offset = 1e8 + 1e-7 * x
    res_off = jnwb.detrended_fluctuation_analysis(
        offset, min_window=8, max_window=128, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    res_off_exact = jnwb.detrended_fluctuation_analysis(
        offset - 1e8, min_window=8, max_window=128, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    np.testing.assert_allclose(res_off.alpha, res_off_exact.alpha, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(res_off.alpha, base.alpha, atol=5e-3)

    # Mixed-scale active trials (1e13 and 1e200 ratios): per_trial_alpha stays finite.
    for big_s in (1e13, 1e200):
        ms = np.vstack([x * big_s, x])
        r_ms = jnwb.detrended_fluctuation_analysis(
            ms, min_window=8, max_window=128, n_windows=8,
            null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
        )
        assert np.all(np.isfinite(r_ms.per_trial_alpha))
        np.testing.assert_allclose(r_ms.per_trial_alpha[0], base.alpha, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(r_ms.per_trial_alpha[1], base.alpha, rtol=1e-12, atol=1e-12)

    # Huge constant trial beside small active trial.
    mc = np.vstack([np.full(x.size, 1e13), x])
    r_mc = jnwb.detrended_fluctuation_analysis(
        mc, min_window=8, max_window=128, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_mc.diagnostics["flat_trial_indices"] == [0]
    assert np.isnan(r_mc.per_trial_alpha[0])
    np.testing.assert_allclose(r_mc.per_trial_alpha[1], base.alpha, rtol=1e-12, atol=1e-12)


def test_dfa_overlap_explicit_windows_multitrial_and_flat_trials():
    rng = np.random.default_rng(19)
    trials = rng.standard_normal((5, 512))
    trials[2] = 0.3  # IEEE-754 constant trial

    r_no_ov = jnwb.detrended_fluctuation_analysis(
        trials, window_sizes=[8, 16, 32, 64, 128], overlap=0.0,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    r_ov = jnwb.detrended_fluctuation_analysis(
        trials, window_sizes=[8, 16, 32, 64, 128], overlap=0.5,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="lfp",
    )
    assert r_no_ov.n_trials == 5
    assert r_no_ov.n_active_trials == 4
    assert r_no_ov.diagnostics["flat_trial_indices"] == [2]
    assert np.isnan(r_no_ov.per_trial_alpha[2])
    assert np.all(np.isfinite(np.delete(r_no_ov.per_trial_alpha, 2)))
    assert np.all(r_ov.n_segments_per_window >= r_no_ov.n_segments_per_window)
    assert np.all(r_ov.n_segments_per_window > r_no_ov.n_segments_per_window)

    # All-flat input returns degenerate cleanly.
    r_flat = jnwb.detrended_fluctuation_analysis(
        np.full((3, 128), 0.3),
        null_method="time_shuffle", n_surrogates=5, rng=0, signal_class="lfp",
    )
    assert r_flat.is_degenerate
    assert r_flat.n_active_trials == 0
    assert np.isnan(r_flat.alpha)
    assert np.isnan(r_flat.p_value)
    assert r_flat.diagnostics["reason"] == "all_trials_flat"


def test_dfa_surrogates_and_null_calibration():
    rng = np.random.default_rng(31)
    pink = _pink_noise(rng, 2048, beta=1.0)

    r_ts = jnwb.detrended_fluctuation_analysis(
        pink, min_window=16, max_window=256, n_windows=10,
        null_method="time_shuffle", n_surrogates=49, rng=42, signal_class="lfp",
    )
    assert r_ts.p_value is not None and r_ts.p_value < 0.05
    assert r_ts.surrogate_mean is not None and 0.40 <= r_ts.surrogate_mean <= 0.60

    r_ft = jnwb.detrended_fluctuation_analysis(
        pink, min_window=16, max_window=256, n_windows=10,
        null_method="phase_randomization", n_surrogates=29, rng=42, signal_class="lfp",
    )
    assert r_ft.p_value is not None and r_ft.p_value > 0.10
    assert r_ft.surrogate_mean is not None and abs(r_ft.surrogate_mean - r_ft.alpha) < 0.15

    # Odd n_samples exercises Nyquist-free interior slice in phase_randomization.
    pink_odd = _pink_noise(np.random.default_rng(32), 511, beta=1.0)
    r_odd = jnwb.detrended_fluctuation_analysis(
        pink_odd, min_window=8, max_window=64, n_windows=8,
        null_method="phase_randomization", n_surrogates=19, rng=42, signal_class="lfp",
    )
    assert r_odd.p_value is not None and np.isfinite(r_odd.p_value)

    # n_surrogates=0 and n_surrogates=1 edge cases.
    r_zero = jnwb.detrended_fluctuation_analysis(
        pink_odd, min_window=8, max_window=64, n_windows=8,
        null_method="time_shuffle", n_surrogates=0, rng=0,
    )
    assert r_zero.p_value is None and r_zero.surrogate_mean is None
    assert r_zero.surrogate_std is None and r_zero.z_score is None
    assert r_zero.params["surrogate_scheme"] is None
    assert r_zero.params["signal_class"] is None

    r_one = jnwb.detrended_fluctuation_analysis(
        pink_odd, min_window=8, max_window=64, n_windows=8,
        null_method="time_shuffle", n_surrogates=1, rng=0, signal_class="lfp",
    )
    assert r_one.p_value is not None and np.isfinite(r_one.p_value)
    assert np.isnan(r_one.surrogate_std) and np.isnan(r_one.z_score)

    # Multi-seed white-noise FPR check under time_shuffle and phase_randomization.
    rejects_ts = 0
    rejects_ft = 0
    n_seeds = 40
    for s in range(n_seeds):
        w = np.random.default_rng(1000 + s).standard_normal(512)
        res_ts = jnwb.detrended_fluctuation_analysis(
            w, min_window=8, max_window=64, n_windows=8,
            null_method="time_shuffle", n_surrogates=29, rng=2000 + s, signal_class="generic",
        )
        assert res_ts.p_value is not None
        if res_ts.p_value <= 0.05:
            rejects_ts += 1
        if s < 20:
            res_ft = jnwb.detrended_fluctuation_analysis(
                w, min_window=8, max_window=64, n_windows=8,
                null_method="phase_randomization", n_surrogates=29, rng=3000 + s, signal_class="generic",
            )
            assert res_ft.p_value is not None
            if res_ft.p_value <= 0.05:
                rejects_ft += 1
    assert rejects_ts <= 6  # nominal ~2/40
    assert rejects_ft <= 4  # nominal ~1/20


def test_dfa_reproducibility_serialization_and_params():
    x = np.random.default_rng(5).standard_normal((2, 256))
    r1 = jnwb.detrended_fluctuation_analysis(
        x, min_window=8, max_window=64, n_windows=6,
        null_method="phase_randomization", n_surrogates=9, rng=77, signal_class="ieeg",
    )
    r2 = jnwb.detrended_fluctuation_analysis(
        x, min_window=8, max_window=64, n_windows=6,
        null_method="phase_randomization", n_surrogates=9, rng=r1.seed_entropy, signal_class="ieeg",
    )
    assert r1.seed_entropy == r1.params["surrogate_seed_entropy"]
    assert r1.params["signal_class"] == "ieeg"
    assert r1.params["surrogate_scheme"] == "phase_randomization"
    assert r1["alpha"] == r2["alpha"]
    assert r1["p_value"] == r2["p_value"]
    payload = r1.to_dict()
    roundtrip = json.loads(json.dumps(payload, allow_nan=False))
    assert roundtrip["alpha"] == pytest.approx(r1.alpha)

    # rng=None and Generator acceptance.
    r_none = jnwb.detrended_fluctuation_analysis(
        x, min_window=8, max_window=64, n_windows=6,
        null_method="time_shuffle", n_surrogates=5, rng=None, signal_class="lfp",
    )
    assert isinstance(r_none.seed_entropy, int)
    r_gen = jnwb.detrended_fluctuation_analysis(
        x, min_window=8, max_window=64, n_windows=6,
        null_method="time_shuffle", n_surrogates=5, rng=np.random.default_rng(99), signal_class="lfp",
    )
    assert isinstance(r_gen.seed_entropy, int)

    # Minimum valid length n_samples=12, order=1 with default bounds.
    r_min = jnwb.detrended_fluctuation_analysis(
        np.random.default_rng(3).standard_normal(12), order=1,
        null_method="time_shuffle", n_surrogates=0, rng=0, signal_class="generic",
    )
    assert r_min.window_sizes.size >= 2


def test_dfa_validation_errors():
    x = np.random.default_rng(0).standard_normal(200)
    with pytest.raises(TypeError):
        jnwb.detrended_fluctuation_analysis(x, n_surrogates=0)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.detrended_fluctuation_analysis(x, null_method="time_shuffle")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.detrended_fluctuation_analysis(
            x, null_method="time_shuffle", n_surrogates=0, rng=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, null_method="bad", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, order=4, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, overlap=1.0, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, overlap=True, null_method="time_shuffle", n_surrogates=0,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=[8, 16], min_window=8, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=[16, 16], null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=[2, 16], null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=[8, 120], null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            np.array([1.0, 2.0, 3.0, 4.0]), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            np.ones((2, 3, 20)), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            np.ma.array(x), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            pd.DataFrame({"a": x}), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x.astype(np.complex128), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            np.zeros(100, dtype=bool), null_method="time_shuffle", n_surrogates=0,
        )
    bad_nan = x.copy()
    bad_nan[5] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.detrended_fluctuation_analysis(
            bad_nan, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, null_method="time_shuffle", n_surrogates=0, signal_class="unknown_modality",
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=[True, 8], null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(TypeError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=[8.0, 16.0], null_method="time_shuffle", n_surrogates=0,  # type: ignore[list-item]
        )
    with pytest.raises(ValueError):
        jnwb.detrended_fluctuation_analysis(
            x, window_sizes=np.array(8), null_method="time_shuffle", n_surrogates=0,
        )
    for short_n, ord_v in ((8, 2), (10, 3)):
        with pytest.raises(ValueError):
            jnwb.detrended_fluctuation_analysis(
                np.random.default_rng(0).standard_normal(short_n),
                order=ord_v, null_method="time_shuffle", n_surrogates=0,
            )
