"""Adversarial and analytical recovery tests for jnwb.filtering (SOS bandpass and notch)."""
from __future__ import annotations

import numpy as np
import pytest
from scipy import signal

import jnwb
from jnwb.filtering import bandpass_filter, causal_band_envelope, notch_filter


class TestBandpassFilter:
    def test_passband_preservation_and_stopband_attenuation(self):
        fs = 1000.0
        t = np.arange(0, 2.0, 1.0 / fs)
        x_pass = np.sin(2 * np.pi * 20.0 * t)
        x_stop = np.sin(2 * np.pi * 70.0 * t)
        sig = x_pass + x_stop
        filtered = bandpass_filter(sig, fs=fs, low_cut_hz=15.0, high_cut_hz=25.0, order=4, zero_phase=True)
        pwr_20 = np.mean(x_pass[500:-500] ** 2)
        pwr_filt = np.mean(filtered[500:-500] ** 2)
        assert pwr_filt == pytest.approx(pwr_20, rel=0.1)

    def test_zero_phase_vs_causal_delay(self):
        fs = 1000.0
        t = np.arange(0, 2.0, 1.0 / fs)
        sig = np.sin(2 * np.pi * 20.0 * t)
        y_zero = bandpass_filter(sig, fs=fs, low_cut_hz=15.0, high_cut_hz=25.0, order=4, zero_phase=True)
        y_causal = bandpass_filter(sig, fs=fs, low_cut_hz=15.0, high_cut_hz=25.0, order=4, zero_phase=False)
        corr_zero = signal.correlate(y_zero[500:1500], sig[500:1500], mode="same")
        lags = signal.correlation_lags(1000, 1000, mode="same")
        lag_zero = lags[np.argmax(corr_zero)]

        corr_causal = signal.correlate(y_causal[500:1500], sig[500:1500], mode="same")
        lag_causal = lags[np.argmax(corr_causal)]

        assert lag_zero == 0
        assert lag_causal > 0  # causal filter introduces group delay


    def test_multidimensional_axis(self):
        fs = 1000.0
        data = np.random.default_rng(0).standard_normal((4, 1000))
        f_axis1_pass = bandpass_filter(data, fs=fs, low_cut_hz=10.0, high_cut_hz=30.0, axis=-1)
        f_axis0_pass = bandpass_filter(data.T, fs=fs, low_cut_hz=10.0, high_cut_hz=30.0, axis=0)
        np.testing.assert_allclose(f_axis1_pass, f_axis0_pass.T)

    def test_nyquist_and_cutoff_tripwires(self):
        d = np.ones(1000)
        with pytest.raises(ValueError, match="strictly positive"):
            bandpass_filter(d, fs=0, low_cut=10, high_cut=20)
        with pytest.raises(ValueError, match="strictly positive"):
            bandpass_filter(d, fs=1000, low_cut=-5, high_cut=20)
        with pytest.raises(ValueError, match="Nyquist"):
            bandpass_filter(d, fs=1000, low_cut=10, high_cut=500)
        with pytest.raises(ValueError, match="strictly less"):
            bandpass_filter(d, fs=1000, low_cut=30, high_cut=20)

    def test_nan_propagation_raises(self):
        d = np.ones(1000)
        d[500] = np.nan
        with pytest.raises(ValueError, match="NaN"):
            bandpass_filter(d, fs=1000, low_cut=10, high_cut=20)

    def test_inf_is_refused_like_nan(self):
        d = np.ones(1000)
        d[500] = np.inf
        with pytest.raises(ValueError, match="finite"):
            bandpass_filter(d, fs=1000, low_cut=10, high_cut=20)

    def test_short_signal_raises(self):
        d = np.ones(10)
        with pytest.raises(ValueError, match="too short"):
            bandpass_filter(d, fs=1000, low_cut=10, high_cut=20, order=4, zero_phase=True)


class TestNotchFilter:
    def test_line_noise_notch_suppressed(self):
        fs = 1000.0
        t = np.arange(0, 3.0, 1.0 / fs)
        sig_60 = np.sin(2 * np.pi * 60.0 * t)
        sig_10 = np.sin(2 * np.pi * 10.0 * t)
        mixed = sig_60 + sig_10
        filtered = notch_filter(mixed, fs=fs, freq_hz=60.0, q=30.0, zero_phase=True)
        band10_pwr = jnwb.band_power(filtered[1000:-1000], fs=fs, freq_range_hz=(8, 12), normalize=False)
        band60_pwr = jnwb.band_power(filtered[1000:-1000], fs=fs, freq_range_hz=(59, 61), normalize=False)
        assert band60_pwr < band10_pwr * 0.01

    def test_inf_is_refused_like_nan(self):
        d = np.ones(1000)
        d[500] = np.inf
        with pytest.raises(ValueError, match="finite"):
            notch_filter(d, fs=1000.0)


@pytest.mark.parametrize("high_cut", [np.nan, np.inf, -np.inf])
def test_nonfinite_param_bandpass_high_cut(high_cut):
    d = np.ones(200)
    with pytest.raises(ValueError, match="high_cut"):
        bandpass_filter(d, fs=1000.0, low_cut=5.0, high_cut=high_cut)


@pytest.mark.parametrize("order", [np.nan, np.inf, -np.inf, 0, True])
def test_nonfinite_param_bandpass_order(order):
    d = np.ones(200)
    with pytest.raises(ValueError, match="order"):
        bandpass_filter(d, fs=1000.0, low_cut=5.0, high_cut=50.0, order=order)


class TestCausalBandEnvelope:
    def test_strict_causality_bit_identical_prefix(self):
        rng = np.random.default_rng(7)
        fs = 1000.0
        x = rng.standard_normal((2, 600))
        x_future_perturbed = x.copy()
        t_cut = 300
        x_future_perturbed[:, t_cut + 1:] += 100.0 * rng.standard_normal((2, 600 - t_cut - 1))

        env1, delay1 = causal_band_envelope(x, fs=fs, band_hz=(15.0, 35.0), smooth_ms=30.0)
        env2, delay2 = causal_band_envelope(
            x_future_perturbed, fs=fs, band_hz=(15.0, 35.0), smooth_ms=30.0
        )
        assert delay1 == delay2
        assert np.array_equal(env1[:, : t_cut + 1], env2[:, : t_cut + 1])

    def test_planted_step_delay_matches_reported_group_delay(self):
        fs = 1000.0
        band_hz = (20.0, 40.0)
        f_center = 30.0
        n = 2000
        t_step = 500
        x = np.zeros(n)
        t_post = np.arange(n - t_step) / fs
        x[t_step:] = np.sin(2.0 * np.pi * f_center * t_post)

        env, delay_ms = causal_band_envelope(x, fs=fs, band_hz=band_hz, smooth_ms=50.0, order=4)
        steady = np.mean(env[1200:1800])
        assert steady > 0.1
        d_env = np.diff(env[t_step - 1 : t_step + 400])
        t_idx = np.arange(len(d_env), dtype=float)
        measured_delay_ms = (np.sum(t_idx * d_env) / np.sum(d_env)) * 1000.0 / fs
        assert abs(measured_delay_ms - delay_ms) <= 1000.0 / fs

    def test_band_selectivity_and_amplitude_linearity(self):
        fs = 1000.0
        t = np.arange(2000) / fs
        in_band = np.sin(2.0 * np.pi * 25.0 * t)
        out_band = np.sin(2.0 * np.pi * 90.0 * t)

        env_in, _ = causal_band_envelope(in_band, fs=fs, band_hz=(15.0, 35.0), smooth_ms=40.0)
        env_out, _ = causal_band_envelope(out_band, fs=fs, band_hz=(15.0, 35.0), smooth_ms=40.0)
        assert np.mean(env_in[1000:]) > 20.0 * np.mean(env_out[1000:])

        scale = 3.7
        env_scaled, _ = causal_band_envelope(
            scale * in_band, fs=fs, band_hz=(15.0, 35.0), smooth_ms=40.0
        )
        np.testing.assert_allclose(env_scaled, scale * env_in, rtol=1e-12, atol=1e-12)

    def test_arbitrary_axis_matches_transposed(self):
        rng = np.random.default_rng(11)
        x = rng.standard_normal((3, 500))
        env_last, delay_last = causal_band_envelope(
            x, fs=1000.0, band_hz=(10.0, 30.0), smooth_ms=20.0, axis=-1
        )
        env_zero, delay_zero = causal_band_envelope(
            x.T, fs=1000.0, band_hz=(10.0, 30.0), smooth_ms=20.0, axis=0
        )
        assert delay_last == delay_zero
        np.testing.assert_allclose(env_last, env_zero.T, rtol=1e-12, atol=1e-12)

    def test_validation_refusals(self):
        x = np.ones(200)
        with pytest.raises(TypeError):
            causal_band_envelope(x, fs=1000.0, band_hz=(10.0, 30.0))  # missing smooth_ms

        for bad_smooth in (0.0, -5.0, np.nan, np.inf, True):
            with pytest.raises((ValueError, TypeError)):
                causal_band_envelope(x, fs=1000.0, band_hz=(10.0, 30.0), smooth_ms=bad_smooth)

        for bad_band in ((10.0,), (10.0, 20.0, 30.0), (0.0, 20.0), (30.0, 20.0), (10.0, 500.0), (np.nan, 30.0)):
            with pytest.raises((ValueError, TypeError)):
                causal_band_envelope(x, fs=1000.0, band_hz=bad_band, smooth_ms=20.0)

        bad_x = x.copy()
        bad_x[10] = np.nan
        with pytest.raises(ValueError, match="finite"):
            causal_band_envelope(bad_x, fs=1000.0, band_hz=(10.0, 30.0), smooth_ms=20.0)

        for bad_order in (0, -2, 2.5, True):
            with pytest.raises((ValueError, TypeError)):
                causal_band_envelope(
                    x, fs=1000.0, band_hz=(10.0, 30.0), smooth_ms=20.0, order=bad_order
                )

        with pytest.raises(ValueError):
            causal_band_envelope(x, fs=1000.0, band_hz=(10.0, 30.0), smooth_ms=20.0, axis=2)


def test_bandpass_filter_rejects_float_order_and_bool_cuts():
    x = np.ones(200)
    with pytest.raises(ValueError, match="order"):
        bandpass_filter(x, fs=1000.0, low_cut_hz=10.0, high_cut_hz=30.0, order=2.5)
    with pytest.raises(ValueError, match="low_cut_hz"):
        bandpass_filter(x, fs=1000.0, low_cut_hz=True, high_cut_hz=30.0)

