"""Tests for phase-amplitude coupling (Tort et al. 2010; Canolty et al. 2006)."""

from __future__ import annotations

import numpy as np
import pytest

import jnwb


def _tort_unimodal_lfp(
    *,
    fs: float = 1000.0,
    duration_s: float = 10.0,
    fp: float = 8.0,
    fa: float = 50.0,
    chi: float = 0.3,
    a_fp: float = 1.0,
    a_fa_bar: float = 0.5,
    noise_sd: float = 0.0,
    phase_shift_rad: float = 0.0,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Synthetic LFP from Tort et al. (2010) Appendix."""
    t = np.arange(int(round(duration_s * fs))) / fs
    env = a_fa_bar * ((1.0 - chi) * np.cos(2.0 * np.pi * fp * t - phase_shift_rad) + 1.0 + chi) / 2.0
    sig = env * np.sin(2.0 * np.pi * fa * t) + a_fp * np.sin(2.0 * np.pi * fp * t)
    if noise_sd > 0.0:
        if rng is None:
            rng = np.random.default_rng(0)
        sig = sig + rng.normal(0.0, noise_sd, size=t.shape)
    return sig


def _tort_gaussian_width_envelope(
    phase: np.ndarray,
    *,
    chi: float = 0.4,
    sigma_rad: float = 0.4,
    center_rad: float = np.pi,
) -> np.ndarray:
    """Periodic Gaussian envelope with fixed min=chi and max=1.0 (Tort et al. 2010 Fig. 12)."""
    d = ((phase - center_rad + np.pi) % (2.0 * np.pi)) - np.pi
    g = np.exp(-0.5 * (d / sigma_rad) ** 2)
    g = (g - np.min(g)) / (np.max(g) - np.min(g))
    return (1.0 - chi) * g + chi


class TestModulationIndexAnalytical:
    def test_uniform_amplitude_yields_zero_mi_and_heights_ratio(self):
        n_bins = 18
        centers = (np.arange(n_bins) + 0.5) * (2.0 * np.pi / n_bins)
        phase = np.repeat(centers, 10)
        amp = np.full_like(phase, 2.5)

        res = jnwb.modulation_index(phase, amp, n_bins=n_bins)
        assert res["mi"] == pytest.approx(0.0, abs=1e-12)
        assert res["heights_ratio"] == pytest.approx(0.0, abs=1e-12)
        assert np.allclose(res["amplitude_distribution"], 1.0 / n_bins, atol=1e-12)

    def test_dirac_bin_yields_unit_mi_and_heights_ratio(self):
        n_bins = 18
        centers = (np.arange(n_bins) + 0.5) * (2.0 * np.pi / n_bins)
        phase = np.repeat(centers, 5)
        amp = np.zeros_like(phase)
        amp[2 * 5 : 3 * 5] = 4.0

        res = jnwb.modulation_index(phase, amp, n_bins=n_bins)
        assert res["mi"] == pytest.approx(1.0, abs=1e-12)
        assert res["heights_ratio"] == pytest.approx(1.0, abs=1e-12)
        assert res["preferred_phase_rad"] == pytest.approx(centers[2], abs=1e-12)

    def test_exact_kl_formula_matches_known_distribution(self):
        n_bins = 6
        centers = (np.arange(n_bins) + 0.5) * (2.0 * np.pi / n_bins)
        weights = np.array([1.0, 2.0, 4.0, 3.0, 1.5, 0.5])
        p_true = weights / weights.sum()
        expected_mi = (np.log(n_bins) + np.sum(p_true * np.log(p_true))) / np.log(n_bins)

        res = jnwb.modulation_index(centers, weights, n_bins=n_bins)
        assert res["mi"] == pytest.approx(expected_mi, rel=1e-12, abs=1e-12)
        assert res["heights_ratio"] == pytest.approx((4.0 - 0.5) / 4.0, rel=1e-12)

    def test_scale_invariance_tort_fig10(self):
        rng = np.random.default_rng(7)
        phase = rng.uniform(-np.pi, np.pi, size=3600)
        amp = 1.0 + 0.5 * np.cos(phase - 1.2)

        r1 = jnwb.modulation_index(phase, amp, n_bins=18)
        r2 = jnwb.modulation_index(phase, 7.5 * amp, n_bins=18)
        assert r1["mi"] == pytest.approx(r2["mi"], rel=1e-12, abs=1e-12)
        assert r1["heights_ratio"] == pytest.approx(r2["heights_ratio"], rel=1e-12, abs=1e-12)


class TestMeanVectorLengthAnalytical:
    def test_uniform_phase_constant_amplitude_is_zero(self):
        phase = np.linspace(0.0, 2.0 * np.pi, 3600, endpoint=False)
        amp = np.full_like(phase, 3.0)

        res = jnwb.mean_vector_length(phase, amp)
        assert res["mvl"] == pytest.approx(0.0, abs=1e-12)
        assert res["mvl_normalized"] == pytest.approx(0.0, abs=1e-12)

    def test_dirac_phase_peak_gives_unit_normalized_mvl_and_preferred_phase(self):
        theta_0 = 2.1
        phase = np.full(100, theta_0)
        amp = np.full(100, 4.2)

        res = jnwb.mean_vector_length(phase, amp)
        assert res["mvl"] == pytest.approx(4.2, rel=1e-12)
        assert res["mvl_normalized"] == pytest.approx(1.0, rel=1e-12)
        assert res["preferred_phase_rad"] == pytest.approx(theta_0, abs=1e-12)

    def test_amplitude_scaling_canolty_vs_tort_fig10(self):
        rng = np.random.default_rng(11)
        phase = rng.uniform(0.0, 2.0 * np.pi, size=4000)
        amp = 1.0 + 0.6 * np.cos(phase - 0.8)

        r1 = jnwb.mean_vector_length(phase, amp)
        r2 = jnwb.mean_vector_length(phase, 5.0 * amp)
        assert r2["mvl"] == pytest.approx(5.0 * r1["mvl"], rel=1e-12)
        assert r2["mvl_normalized"] == pytest.approx(r1["mvl_normalized"], rel=1e-12)

    def test_lag_samples_recovers_planted_shift(self):
        rng = np.random.default_rng(19)
        n = 5000
        # Phase with frequency jitter so non-zero lag decorrelates at lag 0.
        dphi = 0.25 + 0.8 * rng.normal(size=n)
        phase = np.cumsum(dphi) % (2.0 * np.pi)
        amp = np.roll(1.0 + 0.8 * np.cos(phase), 12)  # amp(t + 12) aligns with phase(t)

        r0 = jnwb.mean_vector_length(phase, amp, lag_samples=0)
        r12 = jnwb.mean_vector_length(phase, amp, lag_samples=12)
        assert r0["mvl"] < 0.05
        assert r12["mvl"] == pytest.approx(0.4, abs=0.05)


class TestTortAndCanoltyBenchmarks:
    def test_monotonicity_with_coupling_intensity_tort_fig2_fig8(self):
        fs = 1000.0
        mis, hrs, mvls = [], [], []
        for chi in (1.0, 0.7, 0.4, 0.1):
            x = _tort_unimodal_lfp(fs=fs, duration_s=12.0, fp=8.0, fa=50.0, chi=chi)
            res = jnwb.phase_amplitude_coupling(
                x, fs, (6.0, 10.0), (40.0, 60.0), n_surrogates=0
            )
            mis.append(res.mi)
            hrs.append(res.heights_ratio)
            mvls.append(res.mvl_normalized)

        assert all(mis[i] < mis[i + 1] for i in range(3))
        assert all(hrs[i] < hrs[i + 1] for i in range(3))
        assert all(mvls[i] < mvls[i + 1] for i in range(3))

    def test_modulation_width_sensitivity_tort_fig12(self):
        phase = np.linspace(0.0, 2.0 * np.pi, 36000, endpoint=False)
        amp_wide = _tort_gaussian_width_envelope(phase, chi=0.4, sigma_rad=1.2)
        amp_narrow = _tort_gaussian_width_envelope(phase, chi=0.4, sigma_rad=0.45)

        r_wide = jnwb.modulation_index(phase, amp_wide, n_bins=18)
        r_narrow = jnwb.modulation_index(phase, amp_narrow, n_bins=18)
        assert r_narrow["mi"] > r_wide["mi"]
        assert r_narrow["heights_ratio"] == pytest.approx(r_wide["heights_ratio"], abs=0.02)

    def test_symmetric_bimodal_detected_by_mi_missed_by_mvl_tort_fig13a(self):
        phase = np.linspace(0.0, 2.0 * np.pi, 36000, endpoint=False)
        amp_bimodal = 1.0 + 0.6 * np.cos(2.0 * phase)

        mi_res = jnwb.modulation_index(phase, amp_bimodal, n_bins=18)
        mvl_res = jnwb.mean_vector_length(phase, amp_bimodal)
        assert mi_res["mi"] > 0.01
        assert mvl_res["mvl_normalized"] < 1e-12

    def test_longer_epoch_reduces_mi_cv_tort_fig3(self):
        fs = 1000.0
        rng = np.random.default_rng(123)
        cv_by_len = {}
        for dur in (2.0, 10.0):
            vals = []
            for _ in range(12):
                x = _tort_unimodal_lfp(
                    fs=fs, duration_s=dur, fp=8.0, fa=50.0, chi=0.35, noise_sd=0.25, rng=rng
                )
                r = jnwb.phase_amplitude_coupling(
                    x, fs, (6.0, 10.0), (40.0, 60.0), n_surrogates=0
                )
                vals.append(r.mi)
            vals_arr = np.asarray(vals)
            cv_by_len[dur] = float(np.std(vals_arr) / np.mean(vals_arr))
        assert cv_by_len[10.0] < cv_by_len[2.0]

    def test_preferred_phase_recovery_and_lag_decay_canolty_fig2_fig3(self):
        fs = 1000.0
        rng = np.random.default_rng(31)
        t = np.arange(10000) / fs
        # Phase-jittered theta oscillation so large time lags decorrelate (Canolty Fig. 3A).
        theta_phase = 2.0 * np.pi * 8.0 * t + np.cumsum(0.05 * rng.normal(size=t.size))
        env0 = 0.5 * (0.8 * np.cos(theta_phase) + 1.2)
        envpi = 0.5 * (0.8 * np.cos(theta_phase - np.pi) + 1.2)
        carrier = np.sin(2.0 * np.pi * 50.0 * t)
        x0 = env0 * carrier + np.sin(theta_phase)
        xpi = envpi * carrier + np.sin(theta_phase)

        r0 = jnwb.phase_amplitude_coupling(
            x0, fs, (5.0, 11.0), (35.0, 65.0), method="canolty_mvl", n_surrogates=100,
            lags_s=np.array([-1.0, 0.0, 1.0]), rng=7,
        )
        rpi = jnwb.phase_amplitude_coupling(
            xpi, fs, (5.0, 11.0), (35.0, 65.0), method="canolty_mvl", n_surrogates=0,
        )
        phase_diff = abs((r0.preferred_phase_rad - rpi.preferred_phase_rad + np.pi) % (2.0 * np.pi) - np.pi)
        assert phase_diff > 2.7
        assert r0.lag_profile is not None
        assert r0.lag_profile[1] > r0.lag_profile[0]
        assert r0.lag_profile[1] > r0.lag_profile[2]
        assert r0.z_score > 3.0
        assert r0.p_value < 0.02

    def test_uncoupled_noise_is_not_significant(self):
        fs = 1000.0
        rng = np.random.default_rng(99)
        x = rng.normal(0.0, 1.0, size=10000)
        res = jnwb.phase_amplitude_coupling(
            x, fs, (6.0, 10.0), (40.0, 60.0), n_surrogates=100, rng=99
        )
        assert res.p_value > 0.05


class TestCrossSignalMultiTrialAndComodulogram:
    def test_cross_signal_and_trial_shuffle_2d(self):
        fs = 1000.0
        rng = np.random.default_rng(5)
        n_trials, n_times = 10, 2000
        t = np.arange(n_times) / fs
        sig_p = np.zeros((n_trials, n_times))
        sig_a = np.zeros((n_trials, n_times))
        for k in range(n_trials):
            phi_0 = rng.uniform(0.0, 2.0 * np.pi)
            phase_sig = np.sin(2.0 * np.pi * 8.0 * t + phi_0)
            env = 0.5 * (0.8 * np.sin(2.0 * np.pi * 8.0 * t + phi_0) + 1.2)
            sig_p[k] = phase_sig + 0.1 * rng.normal(size=n_times)
            sig_a[k] = env * np.sin(2.0 * np.pi * 55.0 * t) + 0.1 * rng.normal(size=n_times)

        res = jnwb.phase_amplitude_coupling(
            sig_p, fs, (6.0, 10.0), (45.0, 65.0),
            signal_amp=sig_a, n_surrogates=80, surrogate_method="trial_shuffle", rng=5,
        )
        assert res.surrogate_method == "trial_shuffle"
        assert res.p_value < 0.05
        assert res.z_score > 2.0

    def test_comodulogram_localizes_planted_pair(self):
        fs = 1000.0
        x = _tort_unimodal_lfp(fs=fs, duration_s=10.0, fp=8.0, fa=65.0, chi=0.15, noise_sd=0.05)
        p_freqs = np.array([4.0, 8.0, 14.0])
        a_freqs = np.array([35.0, 65.0, 95.0])

        com = jnwb.comodulogram(
            x, fs, p_freqs, a_freqs, phase_bw_hz=4.0, amp_bw_hz=20.0, n_surrogates=0
        )
        assert com["matrix"].shape == (len(a_freqs), len(p_freqs))
        peak_idx = np.unravel_index(np.argmax(com["matrix"]), com["matrix"].shape)
        assert a_freqs[peak_idx[0]] == pytest.approx(65.0)
        assert p_freqs[peak_idx[1]] == pytest.approx(8.0)


class TestPACRefusalsAndDeterminism:
    def test_nonfinite_and_invalid_inputs_refused(self):
        p = np.linspace(0.0, 2.0 * np.pi, 100)
        a = np.ones(100)
        p_bad = p.copy()
        p_bad[10] = np.nan
        with pytest.raises(ValueError, match="phase"):
            jnwb.modulation_index(p_bad, a)

        a_neg = a.copy()
        a_neg[5] = -0.1
        with pytest.raises(ValueError, match="amplitude"):
            jnwb.modulation_index(p, a_neg)

        with pytest.raises(ValueError, match="length|shape"):
            jnwb.mean_vector_length(p, np.ones(90))

        sig = np.random.default_rng(0).normal(size=2000)
        with pytest.raises(ValueError, match="phase_band_hz"):
            jnwb.phase_amplitude_coupling(sig, 1000.0, (10.0, 6.0), (40.0, 60.0), n_surrogates=0)

    def test_all_zero_amplitude_returns_nan_not_zero(self):
        p = np.linspace(0.0, 2.0 * np.pi, 360, endpoint=False)
        a = np.zeros_like(p)
        mi_res = jnwb.modulation_index(p, a, n_bins=18)
        mvl_res = jnwb.mean_vector_length(p, a)
        assert np.isnan(mi_res["mi"])
        assert np.isnan(mi_res["heights_ratio"])
        assert np.isnan(mvl_res["mvl_normalized"])

    def test_rng_determinism(self):
        fs = 1000.0
        x = _tort_unimodal_lfp(fs=fs, duration_s=4.0, fp=8.0, fa=50.0, chi=0.4, noise_sd=0.1)
        r1 = jnwb.phase_amplitude_coupling(x, fs, (6.0, 10.0), (40.0, 60.0), n_surrogates=50, rng=42)
        r2 = jnwb.phase_amplitude_coupling(x, fs, (6.0, 10.0), (40.0, 60.0), n_surrogates=50, rng=42)
        assert r1.p_value == r2.p_value
        assert r1.z_score == r2.z_score
        assert r1.surrogate_mean == r2.surrogate_mean

    def test_filter_order_trim_and_lags_edge_cases(self):
        rng = np.random.default_rng(17)
        x = rng.normal(size=2000)
        for bad_order in (True, 2.5, 0):
            with pytest.raises(ValueError, match="filter_order"):
                jnwb.phase_amplitude_coupling(
                    x, 1000.0, (6.0, 10.0), (40.0, 60.0), filter_order=bad_order, n_surrogates=0
                )
            with pytest.raises(ValueError, match="filter_order"):
                jnwb.comodulogram(
                    x, 1000.0, [6.0], [40.0], filter_order=bad_order, n_surrogates=0
                )

        short = rng.normal(size=29)
        with pytest.raises(ValueError, match="at least 2 post-trim samples"):
            jnwb.phase_amplitude_coupling(
                short, 1000.0, (6.0, 10.0), (40.0, 60.0),
                filter_order=1, edge_trim_samples=14, n_surrogates=5,
            )

        res = jnwb.phase_amplitude_coupling(
            x, 1000.0, (6.0, 10.0), (40.0, 60.0), n_surrogates=0, lags_s=[0.0, 10.0]
        )
        assert np.isfinite(res.lag_profile[0])
        assert np.isnan(res.lag_profile[1])

        with pytest.raises(ValueError, match="lags_s"):
            jnwb.phase_amplitude_coupling(
                x, 1000.0, (6.0, 10.0), (40.0, 60.0), n_surrogates=0, lags_s=[]
            )

    def test_explicit_surrogate_method_contract(self):
        rng = np.random.default_rng(23)
        x1 = rng.normal(size=2000)
        x6 = rng.normal(size=(6, 2000))
        with pytest.raises(ValueError, match="surrogate_method"):
            jnwb.phase_amplitude_coupling(
                x6, 1000.0, (6.0, 10.0), (40.0, 60.0), surrogate_method="auto", n_surrogates=5
            )
        with pytest.raises(ValueError, match="trial_shuffle"):
            jnwb.phase_amplitude_coupling(
                x1, 1000.0, (6.0, 10.0), (40.0, 60.0), surrogate_method="trial_shuffle", n_surrogates=5
            )
        r6 = jnwb.phase_amplitude_coupling(x6, 1000.0, (6.0, 10.0), (40.0, 60.0), n_surrogates=5)
        assert r6.surrogate_method == "time_shift"


class TestScientificControlsAndAnalyticalOracle:
    @pytest.mark.parametrize(
        "a0,m,phi0",
        [
            (2.0, 0.60, 0.0),
            (3.5, 0.80, 1.7),
            (1.0, 0.25, 4.2),
        ],
    )
    def test_analytical_pac_oracle_mvl_and_preferred_phase(self, a0, m, phi0):
        """Exact oracle: A(t) = A0 * (1 + m * cos(phi(t) - phi0)) on uniform phase."""
        phase = np.linspace(0.0, 2.0 * np.pi, 36000, endpoint=False)
        amp = a0 * (1.0 + m * np.cos(phase - phi0))

        res = jnwb.mean_vector_length(phase, amp)
        assert res["phase_resultant_length"] == pytest.approx(0.0, abs=1e-12)
        assert res["mvl"] == pytest.approx(a0 * m / 2.0, rel=1e-12, abs=1e-12)
        assert res["mvl_normalized"] == pytest.approx(m / 2.0, rel=1e-12, abs=1e-12)
        assert res["preferred_phase_rad"] == pytest.approx(phi0 % (2.0 * np.pi), abs=1e-12)

    @pytest.mark.parametrize("method", ("tort_mi", "canolty_mvl"))
    def test_control_independent_phase_and_amplitude_calibrated_fpr(self, method):
        """Control 1: independent band-limited signals yield calibrated null FPR."""
        fs = 1000.0
        rng = np.random.default_rng(101)
        pvals = []
        for k in range(30):
            x_p = rng.normal(size=3000)
            x_a = rng.normal(size=3000)
            r = jnwb.phase_amplitude_coupling(
                x_p, fs, (6.0, 10.0), (40.0, 60.0),
                signal_amp=x_a, method=method, n_surrogates=49, rng=k,
            )
            pvals.append(r.p_value)
        pvals_arr = np.asarray(pvals)
        fpr = float(np.mean(pvals_arr <= 0.05))
        assert fpr <= 0.17
        assert 0.25 <= float(np.mean(pvals_arr)) <= 0.75

    @pytest.mark.parametrize("method", ("tort_mi", "canolty_mvl"))
    def test_control_nonsinusoidal_waveform_generates_harmonic_apparent_pac(self, method):
        """Control 2: a single nonsinusoidal 8 Hz wave generates significant harmonic PAC."""
        fs = 1000.0
        rng = np.random.default_rng(11)
        t = np.arange(8000) / fs
        # Phase-jittered sawtooth-like single oscillator (no independent gamma oscillator).
        phi = 2.0 * np.pi * 8.0 * t + np.cumsum(0.05 * rng.normal(size=t.size))
        saw = sum((1.0 / k) * np.sin(k * phi) for k in range(1, 9))
        res = jnwb.phase_amplitude_coupling(
            saw, fs, (5.0, 11.0), (30.0, 70.0), method=method, n_surrogates=99, rng=11
        )
        assert res.p_value < 0.05
        assert res.value > 0.01

    def test_control_shared_stimulus_locked_transient_time_shift_vs_trial_shuffle(self):
        """Control 3: shared evoked transient rejects under time_shift but not trial_shuffle."""
        fs = 1000.0
        rng = np.random.default_rng(77)
        n_trials, n_times = 12, 2000
        t = np.arange(n_times) / fs
        # Identical deterministic evoked transient locked to t = 0.5 s on every trial
        # on top of random-phase ongoing theta and noise (zero trial-to-trial coupling).
        env_lo = np.exp(-0.5 * ((t - 0.5) / 0.12) ** 2)
        env_hi = np.exp(-0.5 * ((t - 0.5) / 0.015) ** 2)
        evoked = 2.0 * env_lo * np.cos(2.0 * np.pi * 8.0 * (t - 0.5)) + (
            3.0 * env_hi * np.sin(2.0 * np.pi * 55.0 * (t - 0.5))
        )
        bg_phases = rng.uniform(0.0, 2.0 * np.pi, size=(n_trials, 1))
        bg_theta = 0.6 * np.sin(2.0 * np.pi * 8.0 * t[None, :] + bg_phases)
        trials = evoked[None, :] + bg_theta + 0.15 * rng.normal(size=(n_trials, n_times))

        r_shift = jnwb.phase_amplitude_coupling(
            trials, fs, (6.0, 10.0), (40.0, 70.0),
            surrogate_method="time_shift", n_surrogates=99, rng=77,
        )
        r_shuf = jnwb.phase_amplitude_coupling(
            trials, fs, (6.0, 10.0), (40.0, 70.0),
            surrogate_method="trial_shuffle", n_surrogates=99, rng=77,
        )
        assert r_shift.p_value < 0.05
        assert r_shuf.p_value > 0.05

    def test_control_nonuniform_phase_occupancy_mvl_bias_vs_tort_mi(self):
        """Control 4: independent A and nonuniform phi bias MVL by E[A]*|E[e^{i*phi}]|."""
        rng = np.random.default_rng(55)
        n = 50000
        phase = rng.vonmises(mu=1.0, kappa=1.5, size=n)
        amp = rng.uniform(1.0, 3.0, size=n)

        mvl_res = jnwb.mean_vector_length(phase, amp)
        mi_res = jnwb.modulation_index(phase, amp, n_bins=18)
        r_phi = mvl_res["phase_resultant_length"]
        assert r_phi > 0.5
        assert mvl_res["mvl_normalized"] == pytest.approx(r_phi, abs=0.02)
        assert mvl_res["mvl"] == pytest.approx(float(np.mean(amp)) * r_phi, abs=0.04)
        assert mi_res["mi"] < 0.005

    def test_control_amplitude_sideband_bandwidth_sufficiency(self):
        """Control 5: amp_band_hz narrower than 2*fp clips sidebands and attenuates MI."""
        fs = 1000.0
        x = _tort_unimodal_lfp(fs=fs, duration_s=10.0, fp=10.0, fa=60.0, chi=0.15)
        r_narrow = jnwb.phase_amplitude_coupling(
            x, fs, (8.0, 12.0), (56.0, 64.0), n_surrogates=0
        )
        r_wide = jnwb.phase_amplitude_coupling(
            x, fs, (8.0, 12.0), (45.0, 75.0), n_surrogates=0
        )
        assert r_narrow.diagnostics["bandwidth_sufficient"] is False
        assert r_wide.diagnostics["bandwidth_sufficient"] is True
        assert r_wide.mi > 5.0 * r_narrow.mi

    def test_control_edge_artifacts_excluded_by_edge_trim_samples(self):
        """Control 6: edge discontinuities inflate PAC unless excluded via edge_trim_samples."""
        fs = 1000.0
        rng = np.random.default_rng(13)
        x = rng.normal(0.0, 0.2, size=4000)
        x[:40] += 25.0
        x[-40:] -= 25.0

        r_raw = jnwb.phase_amplitude_coupling(
            x, fs, (6.0, 10.0), (40.0, 60.0), edge_trim_samples=0, n_surrogates=0
        )
        r_trim = jnwb.phase_amplitude_coupling(
            x, fs, (6.0, 10.0), (40.0, 60.0), edge_trim_samples=300, n_surrogates=0
        )
        assert r_raw.mi > r_trim.mi

    def test_control_comodulogram_pointwise_vs_bh_fdr_multiplicity(self):
        """Control 8: comodulogram reports pointwise p_values and BH-FDR q_values >= p_values."""
        fs = 1000.0
        rng = np.random.default_rng(9)
        t = np.arange(8000) / fs
        phi = 2.0 * np.pi * 8.0 * t + np.cumsum(0.05 * rng.normal(size=t.size))
        env = 0.5 * (0.85 * np.cos(phi) + 1.15)
        x = env * np.sin(2.0 * np.pi * 65.0 * t) + np.sin(phi) + 0.1 * rng.normal(size=t.size)
        p_freqs = np.array([4.0, 8.0, 14.0])
        a_freqs = np.array([35.0, 65.0, 95.0])

        com = jnwb.comodulogram(
            x, fs, p_freqs, a_freqs, phase_bw_hz=4.0, amp_bw_hz=20.0, n_surrogates=199, rng=9
        )
        assert com["q_values"].shape == (len(a_freqs), len(p_freqs))
        assert np.all(com["q_values"] >= com["p_values"] - 1e-12)
        assert com["diagnostics"]["p_value_multiplicity"] == "pointwise"
        assert com["diagnostics"]["q_value_multiplicity"] == "bh_fdr_across_grid"
        assert com["q_values"][1, 1] < 0.05

    def test_signal_agnostic_binned_spikes_and_arbitrary_series(self):
        """PAC operates signal-agnostically on binned spike rates and arbitrary continuous series."""
        rng = np.random.default_rng(202)
        spike_times = np.sort(rng.uniform(0.0, 5.0, size=400))
        binned = jnwb.bin_spikes([spike_times], (0.0, 5.0), 5.0)[0]  # 200 Hz continuous rate
        res_spk = jnwb.phase_amplitude_coupling(
            binned, 200.0, (4.0, 10.0), (30.0, 60.0), n_surrogates=19, rng=202
        )
        assert np.isfinite(res_spk.mi)
        assert 0.0 < res_spk.p_value <= 1.0

        com_spk = jnwb.comodulogram(
            binned, 200.0, [6.0, 10.0], [35.0, 55.0], phase_bw_hz=4.0, amp_bw_hz=12.0,
            n_surrogates=9, rng=202,
        )
        assert com_spk["matrix"].shape == (2, 2)
        assert np.all(np.isfinite(com_spk["q_values"]))

    def test_modindex_m_exact_parity_1d_and_2d(self):
        """Exact parity with Tort's ModIndex.m (per-trial MeanAmp, ModDepth, MI)."""
        rng = np.random.default_rng(303)
        n_trials, n_times, n_bins = 5, 1800, 18
        phase_2d = rng.uniform(-np.pi, np.pi, size=(n_trials, n_times))
        amp_2d = 1.5 + 0.7 * np.cos(phase_2d - 0.9) + 0.1 * rng.uniform(0.0, 1.0, size=(n_trials, n_times))

        # Literal ModIndex.m reference on [-pi, pi)
        winsize = 2.0 * np.pi / n_bins
        pos = np.array([-np.pi + j * winsize for j in range(n_bins)])
        mean_amp_trials = np.zeros((n_trials, n_bins))
        for t_idx in range(n_trials):
            for j in range(n_bins):
                mask = (phase_2d[t_idx] >= pos[j]) & (phase_2d[t_idx] < pos[j] + winsize)
                mean_amp_trials[t_idx, j] = np.mean(amp_2d[t_idx, mask])
        mean_amp_ref = np.mean(mean_amp_trials, axis=0)
        mod_depth_ref = (np.max(mean_amp_ref) - np.min(mean_amp_ref)) / np.min(mean_amp_ref)
        p_ref = mean_amp_ref / np.sum(mean_amp_ref)
        mi_ref = (np.log(n_bins) + np.sum(p_ref * np.log(p_ref))) / np.log(n_bins)

        res_2d = jnwb.modulation_index(phase_2d, amp_2d, n_bins=n_bins, per_trial=True)
        assert res_2d["mi"] == pytest.approx(mi_ref, rel=1e-12, abs=1e-12)
        assert res_2d["modulation_depth"] == pytest.approx(mod_depth_ref, rel=1e-12, abs=1e-12)
        # [-pi, pi) shifted by n_bins // 2 matches [0, 2*pi)
        assert np.allclose(
            np.roll(mean_amp_ref, n_bins // 2), res_2d["mean_amplitude_per_bin"], rtol=1e-12, atol=1e-12
        )

        # per_trial=True refuses 1-D input
        with pytest.raises(ValueError, match="per_trial"):
            jnwb.modulation_index(phase_2d[0], amp_2d[0], per_trial=True)

        # PACResult exposes modulation_depth and mean_amplitude_per_bin with per_trial=True
        fs = 1000.0
        sig_2d = rng.normal(size=(4, 2000))
        pac_2d = jnwb.phase_amplitude_coupling(
            sig_2d, fs, (6.0, 10.0), (40.0, 60.0), n_surrogates=10, per_trial=True, rng=303
        )
        assert np.isfinite(pac_2d.modulation_depth)
        assert pac_2d.mean_amplitude_per_bin.shape == (18,)
        com_2d = jnwb.comodulogram(
            sig_2d, fs, [6.0, 8.0], [45.0, 55.0], n_surrogates=0, per_trial=True
        )
        assert com_2d["matrix"].shape == (2, 2)
        assert com_2d["diagnostics"]["per_trial"] is True


class TestTort2010ReplicationAndNoisyIEEGFlaws:
    """CI-pinned Tort et al. (2010) synthetic replications and noisy human iEEG flaw proofs.

    Full benchmark sweeps and quantitative iEEG critique are generated by
    ``scripts/replicate_tort2010.py``.
    """

    def test_tort2010_table1_no_noise_saturation_vs_mi(self):
        """Tort Fig. 8B: without noise, ESC saturates across coupled cases while MI tracks chi."""
        fs = 1000.0
        mis, escs = [], []
        for chi in (0.85, 0.50, 0.20):
            x = _tort_unimodal_lfp(fs=fs, duration_s=12.0, fp=10.0, fa=50.0, chi=chi, noise_sd=0.0)
            x_p = jnwb.bandpass_filter(x, fs, low_cut_hz=8.0, high_cut_hz=12.0, order=4)
            x_a = jnwb.bandpass_filter(x, fs, low_cut_hz=35.0, high_cut_hz=65.0, order=4)
            from scipy import signal as sp_sig
            phi = np.angle(sp_sig.hilbert(x_p))[500:-500]
            amp = np.abs(sp_sig.hilbert(x_a))[500:-500]
            mis.append(jnwb.modulation_index(phi, amp, n_bins=18)["mi"])
            r_c = float(np.corrcoef(np.cos(phi), amp)[0, 1])
            r_s = float(np.corrcoef(np.sin(phi), amp)[0, 1])
            escs.append(float(np.hypot(r_c, r_s)))
        assert mis[0] < mis[1] < mis[2]
        assert all(e > 0.97 for e in escs)

    def test_tort2010_fig13_symmetric_multimodal_detection(self):
        """Tort Fig. 13A: MI detects symmetric unimodal/bimodal/trimodal; MVL cancels for k>=2."""
        phase = np.linspace(0.0, 2.0 * np.pi, 36000, endpoint=False)
        for k_modes in (1, 2, 3):
            amp = 1.0 + 0.6 * np.cos(k_modes * phase)
            mi = jnwb.modulation_index(phase, amp, n_bins=18)["mi"]
            mvl = jnwb.mean_vector_length(phase, amp)["mvl_normalized"]
            assert mi > 0.01
            if k_modes >= 2:
                assert mvl < 1e-12

    def test_noisy_ieeg_theta_power_confound_inflates_mi_at_fixed_coupling(self):
        """Flaw 1: higher theta power inflates Tort MI at fixed noise and identical true chi=0.30."""
        fs = 1000.0
        rng = np.random.default_rng(401)
        t = np.arange(10000) / fs
        phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.04 * rng.normal(size=t.size))
        env = 0.6 * ((1.0 - 0.30) * np.cos(phi) + 1.30) / 2.0
        noise = 0.6 * rng.normal(size=t.size)
        sig_lo = env * np.sin(2.0 * np.pi * 65.0 * t) + 0.05 * np.sin(phi) + noise
        sig_hi = env * np.sin(2.0 * np.pi * 65.0 * t) + 1.50 * np.sin(phi) + noise

        r_lo = jnwb.phase_amplitude_coupling(sig_lo, fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0)
        r_hi = jnwb.phase_amplitude_coupling(sig_hi, fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0)
        assert r_hi.mi > 2.0 * r_lo.mi

    def test_noisy_ieeg_gamma_power_confound_inflates_mi_at_fixed_coupling(self):
        """Flaw 2: higher gamma power inflates Tort MI at fixed noise and identical chi=0.30 (Rayleigh floor)."""
        fs = 1000.0
        rng = np.random.default_rng(402)
        t = np.arange(10000) / fs
        phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.04 * rng.normal(size=t.size))
        noise = 0.6 * rng.normal(size=t.size)
        env_lo = 0.15 * ((1.0 - 0.30) * np.cos(phi) + 1.30) / 2.0
        env_hi = 1.50 * ((1.0 - 0.30) * np.cos(phi) + 1.30) / 2.0
        sig_lo = env_lo * np.sin(2.0 * np.pi * 65.0 * t) + 1.5 * np.sin(phi) + noise
        sig_hi = env_hi * np.sin(2.0 * np.pi * 65.0 * t) + 1.5 * np.sin(phi) + noise

        r_lo = jnwb.phase_amplitude_coupling(sig_lo, fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0)
        r_hi = jnwb.phase_amplitude_coupling(sig_hi, fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0)
        assert r_hi.mi > 2.0 * r_lo.mi

    def test_finite_sample_null_bias_scales_with_duration_and_bins(self):
        """Flaw 4: null MI is positively biased and rises on shorter epochs and finer phase bins."""
        fs = 1000.0
        rng = np.random.default_rng(403)
        short_mi = np.mean([
            jnwb.phase_amplitude_coupling(rng.normal(size=2000), fs, (4.0, 10.0), (45.0, 85.0), n_bins=18, n_surrogates=0).mi
            for _ in range(10)
        ])
        long_mi = np.mean([
            jnwb.phase_amplitude_coupling(rng.normal(size=20000), fs, (4.0, 10.0), (45.0, 85.0), n_bins=18, n_surrogates=0).mi
            for _ in range(10)
        ])
        coarse_mi = np.mean([
            jnwb.modulation_index(rng.uniform(0.0, 2.0 * np.pi, size=1800), rng.uniform(0.5, 1.5, size=1800), n_bins=9)["mi"]
            for _ in range(20)
        ])
        fine_mi = np.mean([
            jnwb.modulation_index(rng.uniform(0.0, 2.0 * np.pi, size=1800), rng.uniform(0.5, 1.5, size=1800), n_bins=36)["mi"]
            for _ in range(20)
        ])
        assert short_mi > 3.0 * long_mi
        assert fine_mi > 2.0 * coarse_mi

    def test_comodulogram_auto_bandwidth_recovers_high_phase_freq_without_warning(self):
        """Auto amp_bw_hz=None satisfies 2 * p_hi so 10 Hz -> 80 Hz sidebands pass unclipped."""
        import warnings

        fs = 1000.0
        x = _tort_unimodal_lfp(fs=fs, duration_s=10.0, fp=10.0, fa=80.0, chi=0.20, noise_sd=0.05)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            com = jnwb.comodulogram(x, fs, [6.0, 10.0, 14.0], [50.0, 80.0, 110.0], n_surrogates=0)
        assert not [w for w in caught if issubclass(w.category, UserWarning)]
        peak_idx = np.unravel_index(np.argmax(com["matrix"]), com["matrix"].shape)
        assert peak_idx == (1, 1)
        assert com["diagnostics"]["amp_bw_mode"] == "auto"
        assert com["diagnostics"]["bandwidth_sufficient"] is True
        assert com["diagnostics"]["amp_bw_hz"] >= 32.0

    def test_comodulogram_explicit_narrow_amp_bw_warns_and_preserves_legacy_value(self):
        """Explicit narrow amp_bw_hz keeps backward-compatible numerics while emitting UserWarning."""
        fs = 1000.0
        x = _tort_unimodal_lfp(fs=fs, duration_s=6.0, fp=7.0, fa=65.0, chi=0.25, noise_sd=0.05)
        with pytest.warns(UserWarning, match="sideband"):
            com = jnwb.comodulogram(
                x, fs, [7.0, 12.0], [65.0], phase_bw_hz=4.0, amp_bw_hz=10.0, n_surrogates=0
            )
        assert com["diagnostics"]["amp_bw_mode"] == "explicit"
        assert com["diagnostics"]["bandwidth_sufficient"] is False
        assert com["diagnostics"]["amp_bw_hz"] == pytest.approx(10.0)
        with pytest.raises(ValueError, match="amp_bw_hz"):
            jnwb.comodulogram(x, fs, [7.0], [65.0], amp_bw_hz=True, n_surrogates=0)
        import warnings
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            com_ok = jnwb.comodulogram(
                x, fs, [7.0, 12.0], [65.0], phase_bw_hz=4.0, amp_bw_hz=28.0, n_surrogates=0
            )
        assert not [w for w in caught if issubclass(w.category, UserWarning)]
        assert com_ok["diagnostics"]["bandwidth_sufficient"] is True

    def test_comodulogram_auto_bandwidth_clamps_to_open_nyquist_band_with_warning(self):
        """Auto amp_bw_hz=None clamps instead of crashing on beta-phase / low-gamma grids."""
        fs = 500.0
        rng = np.random.default_rng(404)
        x = rng.normal(size=4000)
        with pytest.warns(UserWarning, match="clamping"):
            com = jnwb.comodulogram(x, fs, [4.0, 30.0], [30.0, 80.0], phase_bw_hz=4.0, n_surrogates=0)
        assert com["matrix"].shape == (2, 2)
        assert com["diagnostics"]["amp_bw_mode"] == "auto"
        assert com["diagnostics"]["bandwidth_sufficient"] is False
        assert 0.0 < com["diagnostics"]["amp_bw_hz"] < 60.0

    def test_comodulogram_auto_floor_clamp_keeps_sufficient_bandwidth_and_accurate_warning(self):
        """When the 10 Hz default floor triggers clamping above min_req_abw, warn accurately."""
        import warnings

        fs = 500.0
        rng = np.random.default_rng(405)
        x = rng.normal(size=4000)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            com = jnwb.comodulogram(
                x, fs, [2.0], [4.5, 20.0], phase_bw_hz=1.0, amp_bw_hz=None, n_surrogates=0
            )
        user_warnings = [str(w.message) for w in caught if issubclass(w.category, UserWarning)]
        assert any("clamping" in msg and ">= required" in msg for msg in user_warnings), user_warnings
        assert not any("< required" in msg for msg in user_warnings), user_warnings
        assert com["diagnostics"]["amp_bw_mode"] == "auto"
        assert com["diagnostics"]["bandwidth_sufficient"] is True
        assert com["diagnostics"]["amp_bw_hz"] == pytest.approx(0.99 * 9.0)
        assert com["diagnostics"]["min_required_amp_bw_hz"] == pytest.approx(5.0)

    def test_constant_nonzero_dc_trace_returns_nan_not_fake_pac(self):
        """Nonzero constant DC trace must yield NaN PAC/comodulogram instead of filter-ripple MI."""
        fs = 1000.0
        for val in (3.5, 0.3):
            x = np.full(2001, val, dtype=np.float64)
            res = jnwb.phase_amplitude_coupling(
                x, fs, (4.0, 8.0), (40.0, 80.0), n_surrogates=20, rng=0
            )
            assert np.isnan(res.mi)
            assert np.isnan(res.mvl_normalized)
            assert np.isnan(res.value)
            assert np.isnan(res.z_score)
            assert np.isnan(res.p_value)
            com = jnwb.comodulogram(x, fs, [6.0, 10.0], [40.0, 80.0], n_surrogates=0)
            assert np.all(np.isnan(com["matrix"]))
            assert np.all(np.isnan(com["preferred_phase_rad"]))

        # High DC offset on a genuine coupled signal must preserve PAC numerically.
        x0 = _tort_unimodal_lfp(fs=fs, duration_s=6.0, fp=7.0, fa=65.0, chi=0.25, noise_sd=0.05)
        r0 = jnwb.phase_amplitude_coupling(x0, fs, (5.0, 9.0), (45.0, 85.0), n_surrogates=0)
        r_dc = jnwb.phase_amplitude_coupling(x0 + 1000.0, fs, (5.0, 9.0), (45.0, 85.0), n_surrogates=0)
        assert r_dc.mi == pytest.approx(r0.mi, rel=1e-9, abs=1e-12)
        assert r_dc.mvl_normalized == pytest.approx(r0.mvl_normalized, rel=1e-9, abs=1e-12)
        c0 = jnwb.comodulogram(x0, fs, [7.0, 12.0], [65.0], n_surrogates=0)
        c_dc = jnwb.comodulogram(x0 + 1000.0, fs, [7.0, 12.0], [65.0], n_surrogates=0)
        np.testing.assert_allclose(c_dc["matrix"], c0["matrix"], rtol=1e-9, atol=1e-12)
