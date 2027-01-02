"""Tests for jnwb.bicoherence and BicoherenceResult (Kim & Powers, 1979)."""

from __future__ import annotations

import json
import warnings

import numpy as np
import pytest
from scipy.stats import false_discovery_control

import jnwb
from jnwb import BicoherenceResult, bicoherence


def _circ_dist(a: float, b: float) -> float:
    return float(abs(np.angle(np.exp(1j * (a - b)))))


def _idx_of_freq(freqs: np.ndarray, target_hz: float) -> int:
    idx = int(np.argmin(np.abs(freqs - target_hz)))
    assert np.isclose(freqs[idx], target_hz, atol=1e-9)
    return idx


def _sim_qpc_triplet(
    fs: float,
    n_trials: int,
    n_times: int,
    f1: float,
    f2: float,
    psi0: float,
    seed: int,
    coupled: bool = True,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(n_times, dtype=np.float64) / fs
    phi1 = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
    phi2 = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
    if coupled:
        phi3 = phi1 + phi2 + psi0
    else:
        phi3 = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
    return (
        np.cos(2.0 * np.pi * f1 * t[None, :] + phi1)
        + np.cos(2.0 * np.pi * f2 * t[None, :] + phi2)
        + np.cos(2.0 * np.pi * (f1 + f2) * t[None, :] + phi3)
    )


class TestAnalyticalOracles:
    @pytest.mark.parametrize("psi0", [0.0, np.pi / 2.0, -np.pi / 2.0, 0.7])
    @pytest.mark.parametrize("window", ["boxcar", "hann"])
    def test_exact_qpc_triplet_recovers_b2_biphase_and_bispectrum(self, psi0: float, window: str) -> None:
        fs = 256.0
        n_times = 256
        f1, f2 = 20.0, 10.0  # f1 >= f2, f1 + f2 = 30 < 128 Hz; exact bin centers (df=1 Hz)
        data = _sim_qpc_triplet(fs, n_trials=32, n_times=n_times, f1=f1, f2=f2, psi0=psi0, seed=101, coupled=True)

        res = bicoherence(
            data,
            fs=fs,
            nperseg=n_times,
            noverlap=0,
            window=window,
            detrend="constant",
            f_max_hz=60.0,
            normalization="kim_powers",
            n_surrogates=0,
            signal_class="generic",
        )
        assert isinstance(res, BicoherenceResult)
        i1 = _idx_of_freq(res.freqs_hz, f1)
        i2 = _idx_of_freq(res.freqs_hz, f2)

        assert res.principal_mask[i1, i2]
        assert np.isclose(res.bicoherence[i1, i2], 1.0, atol=1e-12)
        assert _circ_dist(res.biphase[i1, i2], -psi0) < 1e-10
        assert np.isclose(np.abs(res.bispectrum[i1, i2]), 1.0 / 8.0, atol=1e-10)
        assert res.peak_freqs_hz == (f1, f2)
        assert np.isclose(res.max_bicoherence, 1.0, atol=1e-12)

        outside = ~res.principal_mask
        assert np.all(np.isnan(res.bicoherence[outside]))
        assert np.all(np.isnan(res.biphase[outside]))
        assert np.all(np.isnan(res.bispectrum[outside]))

    def test_qpc_surrogates_reject_null_and_match_exact_bh_fdr(self) -> None:
        fs = 128.0
        n_times = 128
        data = _sim_qpc_triplet(fs, n_trials=24, n_times=n_times, f1=16.0, f2=9.0, psi0=0.4, seed=7, coupled=True)
        res = bicoherence(
            data,
            fs=fs,
            nperseg=n_times,
            noverlap=0,
            window="boxcar",
            f_max_hz=40.0,
            n_surrogates=19,
            rng=12,
            signal_class="generic",
        )
        i1 = _idx_of_freq(res.freqs_hz, 16.0)
        i2 = _idx_of_freq(res.freqs_hz, 9.0)
        min_p = 1.0 / 20.0
        assert np.isclose(res.p_values[i1, i2], min_p)
        assert np.isclose(res.p_global, min_p)
        mask = res.principal_mask
        expected_q = false_discovery_control(res.p_values[mask], method="bh")
        np.testing.assert_allclose(res.q_values[mask], expected_q, rtol=1e-12, atol=1e-12)

        # Compact triangle where min_p * n_cells < 0.05.
        small = _sim_qpc_triplet(32.0, n_trials=24, n_times=16, f1=4.0, f2=2.0, psi0=0.4, seed=7, coupled=True)
        res_small = bicoherence(
            small,
            fs=32.0,
            nperseg=16,
            noverlap=0,
            window="boxcar",
            f_max_hz=12.0,
            n_surrogates=199,
            rng=12,
            signal_class="generic",
        )
        si1 = _idx_of_freq(res_small.freqs_hz, 4.0)
        si2 = _idx_of_freq(res_small.freqs_hz, 2.0)
        assert np.isclose(res_small.p_values[si1, si2], 1.0 / 200.0)
        assert res_small.q_values[si1, si2] < 0.05

    def test_independent_three_oscillator_null_not_rejected(self) -> None:
        fs = 128.0
        n_times = 128
        data = _sim_qpc_triplet(fs, n_trials=48, n_times=n_times, f1=16.0, f2=9.0, psi0=0.0, seed=21, coupled=False)
        res = bicoherence(
            data,
            fs=fs,
            nperseg=n_times,
            noverlap=0,
            window="boxcar",
            f_max_hz=40.0,
            n_surrogates=39,
            rng=99,
            signal_class="generic",
        )
        i1 = _idx_of_freq(res.freqs_hz, 16.0)
        i2 = _idx_of_freq(res.freqs_hz, 9.0)
        assert res.bicoherence[i1, i2] < 0.2
        assert res.p_global > 0.05

    def test_nonsinusoidal_self_harmonic_diagonals_distinguish_skew_from_sawtooth(self) -> None:
        fs = 256.0
        n_times = 256
        n_trials = 32
        f0 = 12.0
        t = np.arange(n_times, dtype=np.float64) / fs
        phi = np.random.default_rng(33).uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))

        peaked = np.cos(2.0 * np.pi * f0 * t[None, :] + phi) + 0.35 * np.cos(
            4.0 * np.pi * f0 * t[None, :] + 2.0 * phi
        )
        sawtooth = np.cos(2.0 * np.pi * f0 * t[None, :] + phi) + 0.35 * np.sin(
            4.0 * np.pi * f0 * t[None, :] + 2.0 * phi
        )

        res_p = bicoherence(
            peaked, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", f_max_hz=36.0, n_surrogates=0, signal_class="generic"
        )
        res_s = bicoherence(
            sawtooth, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", f_max_hz=36.0, n_surrogates=0, signal_class="generic"
        )

        ip = _idx_of_freq(res_p.self_harmonic_freqs_hz, f0)
        assert np.isclose(res_p.self_harmonic_bicoherence[ip], 1.0, atol=1e-12)
        assert _circ_dist(res_p.self_harmonic_biphase[ip], 0.0) < 1e-10

        is_ = _idx_of_freq(res_s.self_harmonic_freqs_hz, f0)
        assert np.isclose(res_s.self_harmonic_bicoherence[is_], 1.0, atol=1e-12)
        # sin(x) = cos(x - pi/2) -> psi0 = -pi/2 -> biphase = -psi0 = +pi/2.
        assert _circ_dist(res_s.self_harmonic_biphase[is_], np.pi / 2.0) < 1e-10

    def test_single_and_dual_uncoupled_sinusoids_suppress_roundoff_b2(self) -> None:
        fs = 128.0
        n_times = 128
        t = np.arange(n_times, dtype=np.float64) / fs
        pure_one = np.tile(np.cos(2.0 * np.pi * 10.0 * t), (8, 1))
        res_one = bicoherence(
            pure_one, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", f_max_hz=40.0, n_surrogates=0, signal_class="generic"
        )
        assert np.all(res_one.bicoherence[res_one.principal_mask] == 0.0)
        assert np.all(np.isnan(res_one.biphase[res_one.principal_mask]))
        assert res_one.max_bicoherence == 0.0
        assert all(np.isnan(v) for v in res_one.peak_freqs_hz)

        # Two oscillators with unoccupied 2*f1=22, 2*f2=10, and f1+f2=16 Hz.
        pure_two = np.tile(
            np.cos(2.0 * np.pi * 11.0 * t + 0.3) + np.cos(2.0 * np.pi * 5.0 * t + 1.1), (8, 1)
        )
        res_two = bicoherence(
            pure_two, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", f_max_hz=40.0, n_surrogates=0, signal_class="generic"
        )
        assert np.all(res_two.bicoherence[res_two.principal_mask] == 0.0)


class TestStationaryNoiseAndCalibration:
    def test_gaussian_white_noise_bias_scales_as_one_over_k(self) -> None:
        fs = 128.0
        nperseg = 64
        rng = np.random.default_rng(42)
        small = rng.normal(size=(16, nperseg))
        large = rng.normal(size=(128, nperseg))

        r_small = bicoherence(small, fs=fs, nperseg=nperseg, noverlap=0, f_max_hz=40.0, n_surrogates=0, signal_class="generic")
        r_large = bicoherence(large, fs=fs, nperseg=nperseg, noverlap=0, f_max_hz=40.0, n_surrogates=0, signal_class="generic")

        mean_small = float(np.nanmean(r_small.bicoherence))
        mean_large = float(np.nanmean(r_large.bicoherence))
        assert mean_small > 3.0 * mean_large
        assert abs(mean_small - 1.0 / 16.0) < 0.03
        assert abs(mean_large - 1.0 / 128.0) < 0.005

    @pytest.mark.parametrize("overlap_frac", [0.0, 0.5])
    def test_colored_ar1_noise_surrogate_fpr_calibrated(self, overlap_frac: float) -> None:
        fs = 128.0
        nperseg = 64
        noverlap = int(nperseg * overlap_frac)
        n_times = nperseg * 8
        n_reps = 24
        rejections = 0
        rng = np.random.default_rng(2027 + int(overlap_frac * 100))

        for rep in range(n_reps):
            eps = rng.normal(size=n_times)
            x = np.empty_like(eps)
            x[0] = eps[0]
            for idx in range(1, n_times):
                x[idx] = 0.7 * x[idx - 1] + eps[idx]
            res = bicoherence(
                x,
                fs=fs,
                nperseg=nperseg,
                noverlap=noverlap,
                window="hann",
                detrend="constant",
                f_max_hz=48.0,
                n_surrogates=39,
                rng=1000 + rep,
                signal_class="generic",
            )
            if res.p_global <= 0.05:
                rejections += 1

        # Binomial(24, 0.05): mean 1.2, P(X >= 5) < 0.006.
        assert rejections <= 4

    def test_odd_length_surrogates_and_single_surrogate_nan_std(self) -> None:
        fs = 125.0
        n_times = 125  # odd length: no Nyquist bin in rfft
        data = _sim_qpc_triplet(fs, n_trials=12, n_times=n_times, f1=15.0, f2=8.0, psi0=0.5, seed=55, coupled=True)
        r_odd = bicoherence(
            data, fs=fs, nperseg=n_times, noverlap=0, window="hann", f_max_hz=40.0, n_surrogates=19, rng=7, signal_class="generic"
        )
        assert np.isclose(r_odd.p_global, 1.0 / 20.0)
        assert np.all(np.isfinite(r_odd.surrogate_std[r_odd.principal_mask]))

        r_one = bicoherence(
            data, fs=fs, nperseg=n_times, noverlap=0, window="hann", f_max_hz=40.0, n_surrogates=1, rng=7, signal_class="generic"
        )
        assert np.all(np.isnan(r_one.surrogate_std[r_one.principal_mask]))


class TestNormalizationAndInvariants:
    def test_kim_powers_vs_skewness_on_constant_and_bursty_trials(self) -> None:
        fs = 128.0
        n_times = 128
        f1, f2 = 16.0, 10.0

        const_amp = _sim_qpc_triplet(fs, n_trials=20, n_times=n_times, f1=f1, f2=f2, psi0=0.2, seed=5)
        r_kp = bicoherence(
            const_amp, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", normalization="kim_powers", n_surrogates=0, signal_class="generic"
        )
        r_sk = bicoherence(
            const_amp, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", normalization="skewness", n_surrogates=0, signal_class="generic"
        )
        i1 = _idx_of_freq(r_kp.freqs_hz, f1)
        i2 = _idx_of_freq(r_kp.freqs_hz, f2)
        assert np.isclose(r_kp.bicoherence[i1, i2], 1.0, atol=1e-12)
        assert np.isclose(r_sk.bicoherence[i1, i2], 1.0, atol=1e-12)

        bursty = const_amp.copy()
        bursty[2:] = 0.0
        rk = bicoherence(
            bursty, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", normalization="kim_powers", n_surrogates=0, signal_class="generic"
        )
        rs = bicoherence(
            bursty, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", normalization="skewness", n_surrogates=0, signal_class="generic"
        )
        assert 0.0 <= float(np.nanmin(rk.bicoherence))
        assert float(np.nanmax(rk.bicoherence)) <= 1.0
        assert rs.bicoherence[i1, i2] > 1.0

    def test_1d_and_2d_exact_parity_and_default_segmentation(self) -> None:
        fs = 128.0
        nperseg = 64
        n_trials = 6
        rng = np.random.default_rng(19)
        data_2d = rng.normal(size=(n_trials, nperseg))
        data_1d = data_2d.reshape(-1)

        r2 = bicoherence(data_2d, fs=fs, nperseg=nperseg, noverlap=0, f_max_hz=40.0, n_surrogates=0, signal_class="generic")
        r1 = bicoherence(data_1d, fs=fs, nperseg=nperseg, noverlap=0, f_max_hz=40.0, n_surrogates=0, signal_class="generic")

        assert r1.n_segments == r2.n_segments == n_trials
        np.testing.assert_allclose(r1.bicoherence, r2.bicoherence, rtol=1e-13, atol=1e-13, equal_nan=True)
        np.testing.assert_allclose(r1.biphase, r2.biphase, rtol=1e-13, atol=1e-13, equal_nan=True)
        np.testing.assert_allclose(r1.bispectrum, r2.bispectrum, rtol=1e-13, atol=1e-13, equal_nan=True)

        # Default nperseg/noverlap with remainder samples (300 samples, fs=100 -> nperseg=100, noverlap=50, 5 segs).
        rem = rng.normal(size=305)
        r_rem = bicoherence(rem, fs=100.0, n_surrogates=5, rng=11, signal_class="generic")
        assert r_rem.diagnostics["nperseg"] == 100
        assert r_rem.diagnostics["noverlap"] == 50
        assert r_rem.n_segments == 5
        # Verify Nyquist bin (50 Hz) is excluded from principal triangle while sum == f_max_hz < fs/2 is included.
        assert np.all(~r_rem.principal_mask[r_rem.freqs_hz[:, None] + r_rem.freqs_hz[None, :] >= 50.0 - 1e-9])
        r_sub = bicoherence(rem, fs=100.0, f_max_hz=30.0, n_surrogates=0, signal_class="generic")
        sum_grid = r_sub.freqs_hz[:, None] + r_sub.freqs_hz[None, :]
        assert np.any(r_sub.principal_mask & np.isclose(sum_grid, 30.0))

    @pytest.mark.parametrize("scale", [1e-200, 1e200, 1.5e308, -1.5e308])
    @pytest.mark.parametrize("psi0", [0.0, np.pi / 2.0, 0.3])
    def test_extreme_scale_invariance_and_pure_real_imag_bispectrum(self, scale: float, psi0: float) -> None:
        fs = 128.0
        nperseg = 64
        base = _sim_qpc_triplet(fs, n_trials=8, n_times=nperseg, f1=12.0, f2=8.0, psi0=psi0, seed=8)
        base = base / np.max(np.abs(base))
        ref = bicoherence(
            base, fs=fs, nperseg=nperseg, noverlap=0, window="boxcar", f_max_hz=32.0, n_surrogates=5, rng=17, signal_class="generic"
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            scaled = bicoherence(
                base * scale, fs=fs, nperseg=nperseg, noverlap=0, window="boxcar", f_max_hz=32.0, n_surrogates=5, rng=17, signal_class="generic"
            )
        runtime = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert not runtime, f"unexpected RuntimeWarning at scale={scale}, psi0={psi0}: {[str(w.message) for w in runtime]}"

        np.testing.assert_allclose(scaled.bicoherence, ref.bicoherence, rtol=1e-10, atol=0.0, equal_nan=True)
        # Bispectrum is cubic: negating the input flips B -> -B (exact pi biphase shift).
        expected_biphase = ref.biphase if scale > 0 else np.angle(-np.exp(1j * ref.biphase))
        circ_err = np.abs(np.angle(np.exp(1j * (scaled.biphase - expected_biphase))))
        assert np.all(np.isnan(scaled.biphase) == np.isnan(ref.biphase))
        assert float(np.nanmax(circ_err)) < 1e-10
        np.testing.assert_allclose(scaled.p_values, ref.p_values, rtol=1e-12, atol=0.0, equal_nan=True)
        mask = scaled.principal_mask
        assert not np.any(np.isnan(scaled.bispectrum.real[mask]))
        assert not np.any(np.isnan(scaled.bispectrum.imag[mask]))

    def test_mixed_scale_constant_or_ramp_plus_unit_qpc(self) -> None:
        fs = 128.0
        n_times = 128
        f1, f2 = 16.0, 10.0
        qpc = _sim_qpc_triplet(fs, n_trials=4, n_times=n_times, f1=f1, f2=f2, psi0=0.4, seed=13)

        mixed_const = np.vstack([np.full((2, n_times), 1e200), qpc])
        r_const = bicoherence(
            mixed_const, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", detrend="constant", f_max_hz=36.0, n_surrogates=9, rng=5, signal_class="generic"
        )
        i1 = _idx_of_freq(r_const.freqs_hz, f1)
        i2 = _idx_of_freq(r_const.freqs_hz, f2)
        assert r_const.diagnostics["flat_signal"] is False
        assert np.isclose(r_const.bicoherence[i1, i2], 1.0, atol=1e-12)
        assert np.isclose(r_const.p_global, 1.0 / 10.0)

        ramp = np.linspace(-1e16, 1e16, n_times)[None, :]
        mixed_ramp = np.vstack([ramp, qpc])
        r_qpc_lin = bicoherence(
            qpc, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", detrend="linear", f_max_hz=36.0, n_surrogates=0, signal_class="generic"
        )
        r_ramp = bicoherence(
            mixed_ramp, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", detrend="linear", f_max_hz=36.0, n_surrogates=0, signal_class="generic"
        )
        assert r_ramp.diagnostics["flat_signal"] is False
        assert np.isclose(r_ramp.bicoherence[i1, i2], r_qpc_lin.bicoherence[i1, i2], atol=1e-12)

        # Non-constant huge + tiny trials: huge dominates cleanly without NaN/warnings.
        mixed_ac = np.vstack([qpc[:2] * 1e200, qpc[2:] * 1e-200])
        r_ac = bicoherence(
            mixed_ac, fs=fs, nperseg=n_times, noverlap=0, window="boxcar", f_max_hz=36.0, n_surrogates=0, signal_class="generic"
        )
        assert r_ac.diagnostics["flat_signal"] is False
        assert np.isclose(r_ac.bicoherence[i1, i2], 1.0, atol=1e-12)

    @pytest.mark.parametrize(
        "arr,detrend",
        [
            (np.zeros(128, dtype=np.float64), "constant"),
            (np.full(128, 0.3, dtype=np.float64), "constant"),
            (np.linspace(-2.0, 5.0, 128, dtype=np.float64), "linear"),
        ],
    )
    def test_flat_constant_and_linear_ramp_guard(self, arr: np.ndarray, detrend: str) -> None:
        res = bicoherence(
            arr, fs=128.0, nperseg=32, noverlap=0, detrend=detrend, f_max_hz=40.0, n_surrogates=5, rng=3, signal_class="generic"
        )
        assert res.diagnostics["flat_signal"] is True
        mask = res.principal_mask
        assert np.all(res.bicoherence[mask] == 0.0)
        assert np.all(res.bispectrum[mask] == 0.0)
        assert np.all(np.isnan(res.biphase[mask]))
        assert np.isnan(res.max_bicoherence)
        assert np.isnan(res.p_global)
        assert np.all(np.isnan(res.p_values[mask]))
        assert res.seed_entropy is not None

    @pytest.mark.parametrize("window,nperseg", [("hann", 32), ("boxcar", 30)])
    def test_constant_with_detrend_none_suppresses_roundoff_b2(self, window: str, nperseg: int) -> None:
        arr = np.full(nperseg * 4, 0.3, dtype=np.float64)
        res = bicoherence(
            arr, fs=128.0, nperseg=nperseg, noverlap=0, window=window, detrend="none", f_max_hz=40.0, n_surrogates=0, signal_class="generic"
        )
        assert np.all(res.bicoherence[res.principal_mask] == 0.0)
        assert np.all(np.isnan(res.biphase[res.principal_mask]))

    def test_rng_determinism_stream_preservation_and_json_roundtrip(self) -> None:
        data = np.random.default_rng(1).normal(size=(6, 64))
        r_a = bicoherence(data, fs=128.0, nperseg=64, noverlap=0, f_max_hz=32.0, n_surrogates=9, rng=7, signal_class="generic")
        r_b = bicoherence(data, fs=128.0, nperseg=64, noverlap=0, f_max_hz=32.0, n_surrogates=9, rng=7, signal_class="generic")
        r_c = bicoherence(data, fs=128.0, nperseg=64, noverlap=0, f_max_hz=32.0, n_surrogates=9, rng=8, signal_class="generic")

        # Passing a Generator with n_surrogates=0 must not advance its stream.
        gen1 = np.random.default_rng(123)
        gen2 = np.random.default_rng(123)
        r_0 = bicoherence(data, fs=128.0, nperseg=64, noverlap=0, f_max_hz=32.0, n_surrogates=0, rng=gen1, signal_class="generic")
        assert gen1.random() == gen2.random()

        np.testing.assert_array_equal(r_a.p_values, r_b.p_values)
        assert r_a.seed_entropy == r_b.seed_entropy
        assert r_a.seed_entropy != r_c.seed_entropy
        assert r_0.seed_entropy is None
        assert r_0.p_values is None and r_0.q_values is None and r_0.p_global is None

        assert r_a["n_segments"] == 6
        assert r_a["normalization"] == "kim_powers"
        assert r_a.to_dict()["normalization"] == "kim_powers"
        encoded = json.dumps(r_a.to_dict())
        decoded = json.loads(encoded)
        assert "real" in decoded["bispectrum"] and "imag" in decoded["bispectrum"]
        assert decoded["n_surrogates"] == 9
        assert jnwb.bicoherence is bicoherence
        assert jnwb.BicoherenceResult is BicoherenceResult


class TestInvalidInputs:
    def test_invalid_inputs_raise(self) -> None:
        valid = np.random.default_rng(0).normal(size=(4, 64))
        with pytest.raises(TypeError):
            bicoherence(valid, fs=128.0, signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(ValueError, match="boolean"):
            bicoherence(np.zeros((4, 64), dtype=bool), fs=128.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="real numeric"):
            bicoherence(valid + 1j * valid, fs=128.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="masked"):
            bicoherence(np.ma.array(valid), fs=128.0, n_surrogates=0, signal_class="generic")
        bad_nan = valid.copy()
        bad_nan[0, 0] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            bicoherence(bad_nan, fs=128.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="1-D.*2-D"):
            bicoherence(np.zeros((2, 4, 64)), fs=128.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="at least 6"):
            bicoherence(np.zeros((4, 5)), fs=128.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="fs"):
            bicoherence(valid, fs=0.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="fs"):
            bicoherence(valid, fs=np.nan, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="nperseg"):
            bicoherence(valid, fs=128.0, nperseg=True, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="nperseg"):
            bicoherence(valid, fs=128.0, nperseg=128, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="noverlap"):
            bicoherence(valid, fs=128.0, nperseg=32, noverlap=32, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="at least 2 segments"):
            bicoherence(valid[:1], fs=128.0, nperseg=64, noverlap=0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="window"):
            bicoherence(valid, fs=128.0, window="not_a_window", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="detrend"):
            bicoherence(valid, fs=128.0, detrend="quadratic", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="f_max_hz"):
            bicoherence(valid, fs=128.0, f_max_hz=80.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="empty"):
            bicoherence(valid, fs=128.0, nperseg=64, f_max_hz=2.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="normalization"):
            bicoherence(valid, fs=128.0, normalization="bogus", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="n_surrogates"):
            bicoherence(valid, fs=128.0, n_surrogates=-1, signal_class="generic")
        with pytest.raises(ValueError, match="n_surrogates"):
            bicoherence(valid, fs=128.0, n_surrogates=1.5, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="alpha"):
            bicoherence(valid, fs=128.0, n_surrogates=0, alpha=1.0, signal_class="generic")
        with pytest.raises(TypeError):
            bicoherence(valid, fs=128.0, n_surrogates=0, rng="bad", signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            bicoherence(valid, fs=128.0, n_surrogates=0, signal_class="not_a_class")
