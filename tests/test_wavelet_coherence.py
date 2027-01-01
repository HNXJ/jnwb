"""Tests for :func:`jnwb.wavelet_coherence` (Lachaux et al., 2002; Nolte et al., 2004; Vinck et al., 2011)."""

from __future__ import annotations

import pickle
import warnings

import numpy as np
import pytest

import jnwb


def _make_lagged_pair(
    n_trials: int = 24,
    n_times: int = 1000,
    fs: float = 500.0,
    f0: float = 20.0,
    lag_rad: float = np.pi / 4.0,
    noise_sd: float = 0.05,
    seed: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate induced (random per-trial phase) coupled pair where x leads y by lag_rad."""
    rng = np.random.default_rng(seed)
    t = np.arange(n_times, dtype=np.float64) / fs
    phi_k = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
    x = np.cos(2.0 * np.pi * f0 * t[None, :] + phi_k) + noise_sd * rng.standard_normal((n_trials, n_times))
    # y(t) = x(t - tau) => phase of y is lagged by lag_rad behind x
    y = np.cos(2.0 * np.pi * f0 * t[None, :] + phi_k - lag_rad) + noise_sd * rng.standard_normal((n_trials, n_times))
    return x, y


class TestWaveletCoherenceAccuracy:
    def test_planted_lagged_coupling_sign_and_swap_symmetry(self):
        fs = 500.0
        f0 = 20.0
        lag_rad = np.pi / 3.0
        x, y = _make_lagged_pair(n_trials=24, n_times=1000, fs=fs, f0=f0, lag_rad=lag_rad, noise_sd=0.02, seed=1)
        freqs = np.array([10.0, 20.0, 40.0])

        res_xy = jnwb.wavelet_coherence(x, y, fs, freqs, n_cycles=5.0, n_surrogates=49, rng=7, signal_class="lfp")
        res_yx = jnwb.wavelet_coherence(y, x, fs, freqs, n_cycles=5.0, n_surrogates=0, signal_class="lfp")

        assert isinstance(res_xy, jnwb.WaveletCoherenceResult)
        assert res_xy.coherence.shape == (3, 1000)
        assert res_xy.n_trials == 24
        assert res_xy.n_usable_freqs == 3
        assert not res_xy.flat_signal
        assert not res_xy.all_coi_masked

        mid = res_xy.valid_mask[1]
        assert np.any(mid)
        # High coherence, positive imag coherency (x leads y), positive phase_diff ~ +pi/3, high wPLI
        assert float(np.median(res_xy.coherence[1, mid])) > 0.98
        assert float(np.median(res_xy.imag_coherency[1, mid])) > 0.80
        assert float(np.median(res_xy.wpli[1, mid])) > 0.98
        assert float(np.median(res_xy.wpli_debiased_sq[1, mid])) > 0.96
        np.testing.assert_allclose(np.median(res_xy.phase_diff[1, mid]), lag_rad, atol=0.05)

        # Significant induced coupling above trial-shuffle null
        assert res_xy.p_global_coherence <= 0.025
        assert res_xy.p_global_wpli <= 0.025
        assert float(np.median(res_xy.q_coherence[1, mid])) <= 0.05
        assert float(np.median(res_xy.q_wpli[1, mid])) <= 0.05

        # Swap symmetry: coherence and wPLI invariant; imag_coherency and phase_diff negate
        np.testing.assert_allclose(res_xy.coherence[1, mid], res_yx.coherence[1, mid], rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(res_xy.wpli[1, mid], res_yx.wpli[1, mid], rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(
            res_xy.wpli_debiased_sq[1, mid], res_yx.wpli_debiased_sq[1, mid], rtol=1e-12, atol=1e-12
        )
        np.testing.assert_allclose(res_xy.imag_coherency[1, mid], -res_yx.imag_coherency[1, mid], rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(res_xy.phase_diff[1, mid], -res_yx.phase_diff[1, mid], rtol=1e-12, atol=1e-12)

    def test_zero_lag_volume_conduction_control(self):
        fs = 500.0
        rng = np.random.default_rng(2)
        n_trials, n_times = 20, 800
        t = np.arange(n_times) / fs
        phi = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
        # Exact zero-lag mixing: y = 2.5 * x
        x = np.cos(2.0 * np.pi * 25.0 * t[None, :] + phi) + 0.2 * rng.standard_normal((n_trials, n_times))
        y = 2.5 * x
        freqs = np.array([15.0, 25.0, 40.0])

        res = jnwb.wavelet_coherence(x, y, fs, freqs, n_cycles=5.0, n_surrogates=0, signal_class="lfp")
        valid = res.valid_mask
        assert np.any(valid)
        np.testing.assert_allclose(res.coherence[valid], 1.0, atol=1e-12)
        np.testing.assert_allclose(res.imag_coherency[valid], 0.0, atol=1e-12)
        np.testing.assert_allclose(res.wpli[valid], 0.0, atol=1e-12)
        np.testing.assert_allclose(res.wpli_debiased_sq[valid], 0.0, atol=1e-12)

    def test_time_resolved_transient_coupling_window(self):
        fs = 500.0
        rng = np.random.default_rng(3)
        n_trials, n_times = 30, 1000  # 2.0 s
        t = np.arange(n_times) / fs
        env = np.exp(-0.5 * ((t - 1.0) / 0.12) ** 2)[None, :]
        phi = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
        x = 0.25 * rng.standard_normal((n_trials, n_times)) + 2.0 * env * np.cos(2.0 * np.pi * 30.0 * t[None, :] + phi)
        y = 0.25 * rng.standard_normal((n_trials, n_times)) + 2.0 * env * np.cos(
            2.0 * np.pi * 30.0 * t[None, :] + phi - np.pi / 2.0
        )
        freqs = np.array([15.0, 30.0, 60.0])

        res = jnwb.wavelet_coherence(x, y, fs, freqs, n_cycles=6.0, n_surrogates=199, rng=11, signal_class="lfp")
        on_win = res.valid_mask[1] & (res.times_s >= 0.90) & (res.times_s <= 1.10)
        off_win = res.valid_mask[1] & (res.times_s >= 0.30) & (res.times_s <= 0.50)
        assert np.any(on_win) and np.any(off_win)

        assert float(np.median(res.coherence[1, on_win])) > 0.90
        assert float(np.median(res.wpli_debiased_sq[1, on_win])) > 0.85
        assert float(np.median(res.coherence[1, off_win])) < 0.20
        assert float(np.median(res.wpli_debiased_sq[1, off_win])) < 0.20
        assert res.p_global_coherence <= 0.01
        assert res.p_global_wpli <= 0.01
        assert float(np.median(res.q_coherence[1, on_win])) <= 0.05
        assert float(np.median(res.q_wpli[1, on_win])) <= 0.05

    def test_shared_stimulus_locked_erp_negative_control(self):
        """Identical deterministic ERP + independent trial noise must NOT reject trial-shuffle null."""
        fs = 500.0
        rng = np.random.default_rng(4)
        n_trials, n_times = 32, 800
        t = np.arange(n_times) / fs
        erp_x = 2.0 * np.exp(-0.5 * ((t - 0.8) / 0.1) ** 2) * np.cos(2.0 * np.pi * 20.0 * t)
        erp_y = 2.0 * np.exp(-0.5 * ((t - 0.8) / 0.1) ** 2) * np.cos(2.0 * np.pi * 20.0 * t - np.pi / 4.0)
        x = erp_x[None, :] + 0.5 * rng.standard_normal((n_trials, n_times))
        y = erp_y[None, :] + 0.5 * rng.standard_normal((n_trials, n_times))
        freqs = np.array([20.0])

        res = jnwb.wavelet_coherence(x, y, fs, freqs, n_cycles=5.0, n_surrogates=99, rng=13, signal_class="lfp")
        peak_idx = int(np.argmin(np.abs(res.times_s - 0.8)))
        assert res.valid_mask[0, peak_idx]
        # Raw coherence IS elevated by the shared deterministic ERP, and surrogate baseline matches it
        assert res.coherence[0, peak_idx] > 0.70
        assert res.surrogate_coherence_mean[0, peak_idx] > 0.70
        assert abs(res.coherence[0, peak_idx] - res.surrogate_coherence_mean[0, peak_idx]) < 0.15
        # Trial-shuffle null is NOT rejected because there is zero trial-by-trial induced coupling
        assert res.p_global_coherence > 0.05
        assert res.p_global_wpli > 0.05

    def test_independent_noise_null_calibration_and_bias_floor(self):
        fs = 500.0
        n_trials, n_times = 20, 400
        freqs = np.array([25.0, 45.0])
        p_coh = []
        p_wpli = []
        surr_coh_means = []
        surr_deb_means = []
        for seed in range(20):
            rng = np.random.default_rng(100 + seed)
            x = rng.standard_normal((n_trials, n_times))
            y = rng.standard_normal((n_trials, n_times))
            res = jnwb.wavelet_coherence(
                x, y, fs, freqs, n_cycles=5.0, n_surrogates=39, rng=200 + seed, signal_class="lfp"
            )
            valid = res.valid_mask
            assert np.any(valid)
            p_coh.append(res.p_global_coherence)
            p_wpli.append(res.p_global_wpli)
            surr_coh_means.append(float(np.mean(res.surrogate_coherence_mean[valid])))
            surr_deb_means.append(float(np.mean(res.surrogate_wpli_debiased_sq_mean[valid])))

        # Finite-trial null coherence expectation is ~1 / n_trials = 0.05
        assert 0.035 < float(np.mean(surr_coh_means)) < 0.065
        # Debiased squared wPLI surrogate mean is centered near 0
        assert abs(float(np.mean(surr_deb_means))) < 0.02
        # Calibrated global FWER p-values across 20 independent null draws
        p_coh_arr = np.asarray(p_coh)
        p_wpli_arr = np.asarray(p_wpli)
        assert 0.25 < float(np.mean(p_coh_arr)) < 0.75
        assert 0.25 < float(np.mean(p_wpli_arr)) < 0.75
        assert float(np.mean(p_coh_arr <= 0.05)) <= 0.20
        assert float(np.mean(p_wpli_arr <= 0.05)) <= 0.20


class TestWaveletCoherenceEdgeCasesAndScale:
    def test_extreme_scale_asymmetric_dc_and_outlier_invariance(self):
        fs = 500.0
        x, y = _make_lagged_pair(n_trials=12, n_times=800, fs=fs, f0=25.0, lag_rad=np.pi / 4.0, noise_sd=0.05, seed=9)
        freqs = np.array([25.0])
        ref = jnwb.wavelet_coherence(x, y, fs, freqs, n_cycles=5.0, n_surrogates=0, signal_class="lfp")
        valid = ref.valid_mask

        for sx, sy in ((1e-250, 1e-250), (1e250, 1e250), (1e-120, 1e120)):
            got = jnwb.wavelet_coherence(x * sx, y * sy, fs, freqs, n_cycles=5.0, n_surrogates=0, signal_class="lfp")
            np.testing.assert_allclose(got.coherence[valid], ref.coherence[valid], rtol=1e-10, atol=1e-12)
            np.testing.assert_allclose(got.imag_coherency[valid], ref.imag_coherency[valid], rtol=1e-10, atol=1e-12)
            np.testing.assert_allclose(got.wpli_debiased_sq[valid], ref.wpli_debiased_sq[valid], rtol=1e-10, atol=1e-12)

        # Large DC offset subtracted cleanly per trial
        got_dc = jnwb.wavelet_coherence(x + 1e10, y - 1e10, fs, freqs, n_cycles=5.0, n_surrogates=0, signal_class="lfp")
        np.testing.assert_allclose(got_dc.coherence[valid], ref.coherence[valid], rtol=1e-4, atol=1e-4)

        # Single-sample extreme outlier at sample 0 must not silence interior COI-valid cells
        x_sp = x.copy()
        x_sp[0, 0] = 1e12
        got_sp = jnwb.wavelet_coherence(x_sp, y, fs, freqs, n_cycles=5.0, n_surrogates=0, signal_class="lfp")
        assert np.all(got_sp.valid_mask == valid)
        assert float(np.median(got_sp.coherence[valid])) > 0.90

    def test_flat_signals_and_all_coi_masked(self):
        fs = 500.0
        rng = np.random.default_rng(19)
        x = rng.standard_normal((6, 500))
        y_zero = np.zeros((6, 500))
        y_per_trial_const = np.arange(1, 7, dtype=np.float64)[:, None] * np.ones((1, 500))
        y_huge_const = np.full((6, 500), 1e308)
        freqs = np.array([20.0])

        for bad_y in (y_zero, y_per_trial_const, y_huge_const):
            res = jnwb.wavelet_coherence(x, bad_y, fs, freqs, n_surrogates=9, rng=1, signal_class="lfp")
            assert res.flat_signal is True
            assert res.n_usable_ft_cells == 0
            assert np.all(np.isnan(res.coherence))
            assert np.all(np.isnan(res.wpli_debiased_sq))
            assert np.isnan(res.p_global_coherence)

        # Very short trace with low frequency -> fully COI-masked
        short_x = rng.standard_normal((6, 40))
        short_y = rng.standard_normal((6, 40))
        res_coi = jnwb.wavelet_coherence(short_x, short_y, fs, np.array([5.0]), n_cycles=7.0, n_surrogates=9, rng=1, signal_class="lfp")
        assert res_coi.all_coi_masked is True
        assert res_coi.flat_signal is False
        assert res_coi.n_usable_ft_cells == 0
        assert np.all(np.isnan(res_coi.coherence))
        assert np.isnan(res_coi.p_global_coherence)

        # exclude_coi=False unmasks everything
        res_no_coi = jnwb.wavelet_coherence(
            short_x, short_y, fs, np.array([5.0]), n_cycles=7.0, exclude_coi=False, n_surrogates=0, signal_class="lfp"
        )
        assert res_no_coi.all_coi_masked is False
        assert np.all(res_no_coi.coi_mask)
        assert res_no_coi.n_usable_ft_cells == 40

    def test_coi_sigma_single_warning_and_n_cycles_array(self):
        fs = 500.0
        x, y = _make_lagged_pair(n_trials=6, n_times=600, fs=fs, f0=25.0, seed=21)
        freqs = np.array([15.0, 25.0])
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            res = jnwb.wavelet_coherence(
                x, y, fs, freqs, n_cycles=np.array([4.0, 6.0]), coi_sigma=1.5, n_surrogates=0, signal_class="lfp"
            )
        coi_warns = [w for w in caught if "coi_sigma" in str(w.message)]
        assert len(coi_warns) == 1
        assert res.n_usable_freqs == 2

        # 0-D ndarray n_cycles accepted
        res_0d = jnwb.wavelet_coherence(
            x, y, fs, freqs, n_cycles=np.asarray(5.0), n_surrogates=0, signal_class="lfp"
        )
        assert res_0d.n_usable_freqs == 2

    def test_min_identifiable_two_trials_and_validation(self):
        fs = 500.0
        rng = np.random.default_rng(23)
        x2 = rng.standard_normal((2, 400))
        y2 = rng.standard_normal((2, 400))
        freqs = np.array([25.0])
        res2 = jnwb.wavelet_coherence(x2, y2, fs, freqs, n_surrogates=9, rng=3, signal_class="lfp")
        assert res2.n_trials == 2
        assert res2.n_usable_ft_cells > 0
        # 2 trials -> only 2! = 2 permutations; valid finite p-value in (0, 1]
        assert 0.0 < res2.p_global_coherence <= 1.0

        with pytest.raises(ValueError, match="at least 2 trials"):
            jnwb.wavelet_coherence(x2[:1], y2[:1], fs, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="2-D"):
            jnwb.wavelet_coherence(x2[0], y2[0], fs, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="identical shapes"):
            jnwb.wavelet_coherence(x2, y2[:, :-10], fs, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="at least 4"):
            jnwb.wavelet_coherence(x2[:, :3], y2[:, :3], fs, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="boolean"):
            jnwb.wavelet_coherence(x2 > 0, y2, fs, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.wavelet_coherence(x2 + 1j, y2, fs, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="never pooled"):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, n_surrogates=0, signal_class=("spikes", "lfp"))
        with pytest.raises(TypeError):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, signal_class="lfp")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, n_surrogates=0, rng=1.5, signal_class="lfp")
        with pytest.raises(ValueError, match="n_surrogates"):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, n_surrogates=-1, signal_class="lfp")
        with pytest.raises(ValueError, match="n_surrogates"):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, n_surrogates=True, signal_class="lfp")
        with pytest.raises(ValueError, match="exclude_coi"):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, exclude_coi="yes", n_surrogates=0, signal_class="lfp")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="coi_sigma"):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, coi_sigma=-1.0, n_surrogates=0, signal_class="lfp")

        with pytest.warns(FutureWarning, match="signal_class"):
            jnwb.wavelet_coherence(x2, y2, fs, freqs, n_surrogates=0)

    def test_rng_reproducibility_dict_access_pickle_and_immutability(self):
        fs = 500.0
        x, y = _make_lagged_pair(n_trials=10, n_times=500, fs=fs, f0=25.0, seed=31)
        x_orig = x.copy()
        y_orig = y.copy()
        freqs = np.array([20.0, 30.0])

        gen = np.random.default_rng(123)
        r1 = jnwb.wavelet_coherence(x, y, fs, freqs, n_surrogates=19, rng=gen, signal_class=("eeg", "eeg"))
        r2 = jnwb.wavelet_coherence(x, y, fs, freqs, n_surrogates=19, rng=r1.seed_entropy, signal_class=("eeg", "eeg"))

        np.testing.assert_array_equal(x, x_orig)
        np.testing.assert_array_equal(y, y_orig)
        np.testing.assert_array_equal(r1.p_coherence, r2.p_coherence)
        np.testing.assert_array_equal(r1.p_wpli, r2.p_wpli)
        assert r1.p_global_coherence == r2.p_global_coherence
        assert r1.p_global_wpli == r2.p_global_wpli
        assert r1["n_trials"] == 10
        assert "coherence" in r1

        rt = pickle.loads(pickle.dumps(r1))
        np.testing.assert_array_equal(rt.coherence, r1.coherence)
        assert rt.p_global_wpli == r1.p_global_wpli

    def test_sign_matches_imaginary_coherency_and_phase_cancellation_and_k2_zero_lag(self):
        fs = 500.0
        f0 = 20.0
        x, y = _make_lagged_pair(n_trials=8, n_times=1000, fs=fs, f0=f0, lag_rad=np.pi / 4.0, noise_sd=0.02, seed=41)
        res = jnwb.wavelet_coherence(x, y, fs, np.array([f0]), n_cycles=5.0, n_surrogates=0, signal_class="lfp")
        icoh_welch = jnwb.imaginary_coherency(
            x[0], y[0], fs=fs, freq_range_hz=(15.0, 25.0), signal_class="lfp"
        )["icoh_mean"]
        valid = res.valid_mask[0]
        assert float(np.median(res.imag_coherency[0, valid])) > 0.0
        assert icoh_welch > 0.0

        # Exact 2-trial opposite-phase cancellation -> coherence == 0 and phase_diff is NaN (not 0.0)
        t = np.arange(600) / fs
        s = np.cos(2.0 * np.pi * 25.0 * t)
        x_can = np.vstack([s, s])
        y_can = np.vstack([s, -s])
        res_can = jnwb.wavelet_coherence(x_can, y_can, fs, np.array([25.0]), n_surrogates=9, rng=5, signal_class="lfp")
        vc = res_can.valid_mask[0]
        assert np.any(vc)
        np.testing.assert_allclose(res_can.coherence[0, vc], 0.0, atol=1e-12)
        assert np.all(np.isnan(res_can.phase_diff[0, vc]))

        # K=2 exact zero-lag mixing with surrogates -> wpli=0, p_global_wpli finite in (0, 1]
        res_z2 = jnwb.wavelet_coherence(x_can, x_can, fs, np.array([25.0]), n_surrogates=9, rng=5, signal_class="lfp")
        vz = res_z2.valid_mask[0]
        np.testing.assert_allclose(res_z2.wpli_debiased_sq[0, vz], 0.0, atol=1e-12)
        assert np.isfinite(res_z2.p_global_wpli) and 0.0 < res_z2.p_global_wpli <= 1.0
