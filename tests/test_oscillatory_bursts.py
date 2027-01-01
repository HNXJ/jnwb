"""Tests for :func:`jnwb.oscillatory_bursts` (Shin et al., 2017; Lundqvist et al., 2016; Theiler et al., 1992)."""

from __future__ import annotations

import json
import warnings

import numpy as np
import pytest

import jnwb


def _make_gaussian_burst(
    t_s: np.ndarray, center_s: float, freq_hz: float, amp: float, sigma_s: float, phase: float = 0.0
) -> np.ndarray:
    env = amp * np.exp(-0.5 * ((t_s - center_s) / sigma_s) ** 2)
    return env * np.cos(2.0 * np.pi * freq_hz * (t_s - center_s) + phase)


class TestAnalyticalOraclesAndControls:
    """Analytical Gaussian tail oracle, tonic sinusoid rejection, and stationary null calibration."""

    def test_stationary_gaussian_exponential_tail_oracle(self):
        rng = np.random.default_rng(101)
        fs = 500.0
        x = rng.standard_normal((12, 2000))
        freqs = np.array([25.0, 40.0, 60.0])
        for k in (4.0, 6.0):
            res = jnwb.oscillatory_bursts(
                x, fs, freqs, n_cycles=6.0, threshold_medians=k, min_cycles=0.0,
                exclude_coi=True, n_surrogates=0, signal_class="generic",
            )
            expected = 2.0 ** (-k)
            assert res.diagnostics["expected_gaussian_crossing_fraction"] == pytest.approx(expected)
            assert res.burst_occupancy == pytest.approx(expected, rel=0.25)
            # Surrogate fields are None when n_surrogates == 0 even when n_bursts > 0
            assert res.n_bursts > 0
            assert res.p_occupancy is None
            assert res.p_rate is None
            assert res.surrogate_occupancy_mean is None
            assert res.surrogate_rate_mean is None

    def test_tonic_constant_envelope_sinusoid_and_distant_tone_controls(self):
        fs = 500.0
        t = np.arange(3000) / fs
        x = 2.5 * np.cos(2.0 * np.pi * 20.0 * t)
        freqs = np.linspace(15.0, 30.0, 7)
        res = jnwb.oscillatory_bursts(
            x, fs, freqs, n_cycles=7.0, threshold_medians=6.0, min_cycles=1.0,
            n_surrogates=9, rng=5, signal_class="lfp",
        )
        assert res.n_bursts == 0
        assert res.burst_rate_hz == 0.0
        assert res.burst_occupancy == 0.0
        assert res.burst_time_occupancy == 0.0
        assert res.p_occupancy == pytest.approx(1.0)
        assert res.p_rate == pytest.approx(1.0)
        assert np.isnan(res.median_duration_ms)
        assert np.isnan(res.median_peak_freq_hz)
        # At 20 Hz inside COI, amplitude-normalized Morlet |z|^2 == 2.5^2 == 6.25 -> norm_power == 1.0
        f20 = int(np.argmin(np.abs(freqs - 20.0)))
        assert res.median_power[f20] == pytest.approx(6.25, rel=1e-2)
        assert np.allclose(res.norm_power[f20, res.coi_mask[f20]], 1.0, atol=1e-6)

        # Distant pure high-frequency tone (200 Hz evaluated at 20 Hz) yields zero bursts (constant sidelobe)
        x_far = np.cos(2.0 * np.pi * 200.0 * t)
        res_far = jnwb.oscillatory_bursts(
            x_far, fs, np.array([20.0]), n_cycles=7.0, threshold_medians=6.0, min_cycles=1.0,
            n_surrogates=0, signal_class="lfp",
        )
        assert res_far.n_bursts == 0
        assert res_far.median_power[0] < 1e-10

    def test_stationary_colored_gaussian_null_and_odd_length_calibration(self):
        # Test BOTH even and odd n_times and check both p_occupancy and p_rate calibration.
        rng = np.random.default_rng(2027)
        fs = 400.0
        freqs = np.linspace(16.0, 32.0, 5)
        fp_occ = 0
        fp_rate = 0
        n_rep = 30
        for i in range(n_rep):
            n_t = 1201 if (i % 2 == 1) else 1200  # exercises odd & even rfft surrogate branches
            w = rng.standard_normal(n_t)
            f_fft = np.fft.rfftfreq(n_t, d=1.0 / fs)
            amp = 1.0 / np.maximum(f_fft, 1.0) ** 0.7 + 1.5 * np.exp(-0.5 * ((f_fft - 22.0) / 4.0) ** 2)
            x = np.fft.irfft(np.fft.rfft(w) * amp, n=n_t)
            res = jnwb.oscillatory_bursts(
                x, fs, freqs, n_cycles=6.0, threshold_medians=6.0, min_cycles=1.0,
                n_surrogates=39, rng=500 + i, signal_class="lfp",
            )
            assert res.diagnostics["n_valid_surrogates_occupancy"] == 39
            assert res.diagnostics["n_valid_surrogates_rate"] == 39
            if res.p_occupancy <= 0.05:
                fp_occ += 1
            if res.p_rate <= 0.05:
                fp_rate += 1
        assert fp_occ <= 5
        assert fp_rate <= 5


class TestPlantedBurstRecoveryAndFilters:
    """Exact planted burst recovery, multi-trial pooling, COI exclusion, and min_cycles."""

    def test_planted_beta_bursts_1d_invariants_and_surrogate_rejection(self):
        rng = np.random.default_rng(17)
        fs = 500.0
        t = np.arange(3001) / fs  # odd length 6.002 s
        bg = 0.25 * rng.standard_normal(t.size)
        centers = [1.5, 3.0, 4.5]
        sig = bg.copy()
        for c in centers:
            sig += _make_gaussian_burst(t, c, freq_hz=22.0, amp=3.0, sigma_s=0.06)

        freqs = np.linspace(14.0, 34.0, 11)
        res = jnwb.oscillatory_bursts(
            sig, fs, freqs, n_cycles=7.0, threshold_medians=6.0, min_cycles=1.0,
            exclude_coi=True, n_surrogates=39, rng=42, signal_class="lfp",
        )
        assert res.n_bursts == 3
        assert res.norm_power.shape == (freqs.size, t.size)
        assert res.burst_mask.shape == (freqs.size, t.size)
        for ev, c in zip(res.events, centers):
            assert abs(ev["peak_time_s"] - c) < 0.03
            assert abs(ev["peak_freq_hz"] - 22.0) <= 2.0
            assert ev["onset_s"] <= ev["peak_time_s"] < ev["offset_s"]
            assert ev["duration_ms"] == pytest.approx((ev["offset_s"] - ev["onset_s"]) * 1000.0)
            assert ev["duration_cycles"] == pytest.approx(
                (ev["duration_ms"] / 1000.0) * ev["peak_freq_hz"]
            )
            assert ev["peak_power_raw"] > 1.0
            assert ev["freq_span_hz"] >= 0.0
        assert res.p_occupancy == pytest.approx(1.0 / 40.0)
        assert np.isfinite(res.p_rate)
        assert np.isfinite(res.surrogate_rate_mean)
        assert np.isfinite(res.surrogate_rate_std)
        assert res.burst_occupancy > res.surrogate_occupancy_mean
        assert res.burst_time_occupancy > 0.0
        assert res.median_duration_ms > 50.0
        assert res.median_peak_power_medians > 20.0

        # Frequent brief bursts beat BOTH occupancy and rate nulls simultaneously
        sig_freq = bg.copy()
        for c in np.linspace(0.6, 5.4, 12):
            sig_freq += _make_gaussian_burst(t, float(c), freq_hz=26.0, amp=3.0, sigma_s=0.025)
        res_freq = jnwb.oscillatory_bursts(
            sig_freq, fs, np.array([22.0, 26.0, 30.0]), n_cycles=6.0, threshold_medians=6.0,
            min_cycles=1.0, n_surrogates=39, rng=43, signal_class="lfp",
        )
        assert res_freq.p_occupancy <= 0.05
        assert res_freq.p_rate <= 0.05

    def test_multitrial_2d_pooling_and_event_ordering(self):
        rng = np.random.default_rng(29)
        fs = 500.0
        t = np.arange(2000) / fs
        trials = 0.2 * rng.standard_normal((4, t.size))
        trials[0] += _make_gaussian_burst(t, 2.0, freq_hz=20.0, amp=3.0, sigma_s=0.05)
        trials[2] += _make_gaussian_burst(t, 1.8, freq_hz=30.0, amp=3.0, sigma_s=0.04)
        trials[2] += _make_gaussian_burst(t, 2.8, freq_hz=20.0, amp=3.0, sigma_s=0.05)

        freqs = np.array([16.0, 20.0, 24.0, 30.0, 36.0])
        res = jnwb.oscillatory_bursts(
            trials, fs, freqs, n_cycles=6.0, threshold_medians=15.0, min_cycles=1.0,
            n_surrogates=0, signal_class="eeg",
        )
        assert res.n_trials == 4
        assert res.norm_power.shape == (4, freqs.size, t.size)
        assert res.n_bursts == 3
        assert [e["trial_index"] for e in res.events] == [0, 2, 2]
        assert res.events[1]["onset_s"] < res.events[2]["onset_s"]
        assert res.events[1]["peak_freq_hz"] == pytest.approx(30.0)
        assert res.events[2]["peak_freq_hz"] == pytest.approx(20.0)

    def test_coi_edge_exclusion_partial_coi_diagnostics_and_min_cycles(self):
        rng = np.random.default_rng(33)
        fs = 500.0
        t = np.arange(2000) / fs
        bg = 0.2 * rng.standard_normal(t.size)
        edge_sig = bg + _make_gaussian_burst(t, 0.08, freq_hz=20.0, amp=4.0, sigma_s=0.025)
        freqs = np.array([18.0, 20.0, 22.0])

        res_excl = jnwb.oscillatory_bursts(
            edge_sig, fs, freqs, n_cycles=7.0, threshold_medians=8.0, min_cycles=0.5,
            exclude_coi=True, n_surrogates=0, signal_class="lfp",
        )
        res_incl = jnwb.oscillatory_bursts(
            edge_sig, fs, freqs, n_cycles=7.0, threshold_medians=8.0, min_cycles=0.5,
            exclude_coi=False, n_surrogates=0, signal_class="lfp",
        )
        assert res_excl.n_bursts == 0
        assert res_incl.n_bursts >= 1
        assert np.all(res_incl.coi_mask)
        assert not np.all(res_excl.coi_mask)

        # Broadband partial COI: per-freq valid duration strictly increases with frequency
        res_wide = jnwb.oscillatory_bursts(
            bg, fs, np.array([5.0, 40.0]), n_cycles=7.0, exclude_coi=True, n_surrogates=0, signal_class="lfp"
        )
        durs = res_wide.diagnostics["valid_duration_per_freq_s"]
        assert len(durs) == 2
        assert durs[0] < durs[1]
        assert res_wide.diagnostics["valid_duration_s"] == pytest.approx(durs[1])

        # coi_sigma=sqrt(2) emits exactly ONE RuntimeWarning even with n_surrogates=5
        with warnings.catch_warnings(record=True) as rec:
            warnings.simplefilter("always")
            jnwb.oscillatory_bursts(
                bg, fs, np.array([20.0]), n_cycles=7.0, coi_sigma=float(np.sqrt(2.0)),
                n_surrogates=5, rng=1, signal_class="lfp",
            )
        coi_warns = [w for w in rec if "coi_sigma" in str(w.message)]
        assert len(coi_warns) == 1

        # min_cycles filtering: interior short burst rejected at min_cycles=8.0, kept at min_cycles=1.0
        mid_sig = bg + _make_gaussian_burst(t, 2.0, freq_hz=20.0, amp=2.5, sigma_s=0.03)
        res_short_ok = jnwb.oscillatory_bursts(
            mid_sig, fs, freqs, n_cycles=5.0, threshold_medians=6.0, min_cycles=1.0,
            n_surrogates=0, signal_class="lfp",
        )
        res_long_only = jnwb.oscillatory_bursts(
            mid_sig, fs, freqs, n_cycles=5.0, threshold_medians=6.0, min_cycles=8.0,
            n_surrogates=0, signal_class="lfp",
        )
        assert res_short_ok.n_bursts == 1
        assert res_long_only.n_bursts == 0
        assert res_long_only.diagnostics["n_raw_components_before_min_cycles"] >= 1


class TestScaleInvarianceEdgeCasesAndValidation:
    """Extreme scale invariance, outlier survival, flat/short traces, serialization, and validation."""

    def test_extreme_scale_dc_and_spike_outlier_invariance(self):
        rng = np.random.default_rng(44)
        fs = 500.0
        t = np.arange(1500) / fs
        base = 0.2 * rng.standard_normal(t.size) + _make_gaussian_burst(t, 1.5, 25.0, 3.0, 0.04)
        freqs = np.array([20.0, 25.0, 30.0])

        ref = jnwb.oscillatory_bursts(
            base, fs, freqs, n_cycles=[5.0, 6.0, 7.0], threshold_medians=6.0, min_cycles=1.0,
            n_surrogates=9, rng=7, signal_class="lfp",
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            for factor, dc in ((1e-100, 0.0), (1e100, 0.0), (1e-250, 0.0), (1e250, 0.0), (1.0, 1e6)):
                scaled = base * factor + dc
                got = jnwb.oscillatory_bursts(
                    scaled, fs, freqs, n_cycles=[5.0, 6.0, 7.0], threshold_medians=6.0, min_cycles=1.0,
                    n_surrogates=9, rng=7, signal_class="lfp",
                )
                assert got.n_bursts == ref.n_bursts
                assert got.burst_rate_hz == pytest.approx(ref.burst_rate_hz, rel=1e-9)
                assert got.burst_occupancy == pytest.approx(ref.burst_occupancy, rel=1e-9)
                assert got.p_occupancy == ref.p_occupancy
                assert np.allclose(got.norm_power, ref.norm_power, rtol=1e-6, atol=1e-8, equal_nan=True)
                if factor == 1e100:
                    assert np.allclose(got.median_power, ref.median_power * 1e200, rtol=1e-6)
                elif factor == 1e250:
                    assert np.all(np.isinf(got.median_power))
                elif factor == 1e-250:
                    assert np.all(got.median_power == 0.0)

        # Single 1e15 outlier spike outside COI must not wipe in-band median_power to silent/NaN
        spiked = base.copy()
        spiked[0] = 1e15
        res_sp = jnwb.oscillatory_bursts(
            spiked, fs, freqs, n_cycles=6.0, threshold_medians=6.0, min_cycles=1.0,
            n_surrogates=0, signal_class="lfp",
        )
        assert res_sp.diagnostics["flat_signal"] is False
        assert res_sp.diagnostics["n_usable_freqs"] == 3
        assert np.all(res_sp.median_power > 0.0)

    def test_flat_short_coi_single_freq_0d_cycles_and_n_surrogates_one(self):
        fs = 500.0
        freqs = np.array([25.0])
        # All-zero, non-dyadic constant (0.1), and near-float64-max constant (1e308) must never warn or fabricate bursts
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            for flat in (np.zeros(600), np.full(599, 0.1), np.full(10, 1e308)):
                res_f = jnwb.oscillatory_bursts(
                    flat, fs, freqs, n_surrogates=5, rng=0, signal_class="lfp"
                )
                assert res_f.diagnostics["flat_signal"] is True
                assert res_f.diagnostics["all_coi_masked"] is False
                assert res_f.n_bursts == 0
                assert np.isnan(res_f.burst_rate_hz)
                assert np.isnan(res_f.burst_occupancy)
                assert np.isnan(res_f.p_occupancy)
                assert np.all(res_f.median_power == 0.0)
                assert np.all(np.isnan(res_f.norm_power))

        # Very short non-flat trace where COI masks 100% of samples: all_coi_masked=True, flat_signal=False
        rng = np.random.default_rng(51)
        res_short = jnwb.oscillatory_bursts(
            rng.standard_normal(50), fs, np.array([5.0]), n_cycles=np.array(7.0),
            exclude_coi=True, n_surrogates=5, rng=0, signal_class="lfp",
        )
        assert res_short.diagnostics["flat_signal"] is False
        assert res_short.diagnostics["all_coi_masked"] is True
        assert res_short.diagnostics["n_usable_freqs"] == 0
        assert res_short.n_bursts == 0
        assert np.isnan(res_short.burst_rate_hz)
        assert np.isnan(res_short.p_occupancy)

        # Single frequency (freq_span_hz == 0.0 for any burst) + n_surrogates=1 -> surrogate SDs are NaN
        t = np.arange(1500) / fs
        s1 = 0.2 * rng.standard_normal(t.size) + _make_gaussian_burst(t, 1.5, 30.0, 3.0, 0.04)
        res_one = jnwb.oscillatory_bursts(
            s1, fs, np.array([30.0]), n_surrogates=1, rng=3, signal_class="lfp"
        )
        assert res_one.n_bursts >= 1
        assert all(ev["freq_span_hz"] == 0.0 for ev in res_one.events)
        assert np.isnan(res_one.surrogate_occupancy_std)
        assert np.isnan(res_one.surrogate_rate_std)

        # Omitted signal_class emits FutureWarning
        with pytest.warns(FutureWarning, match="signal_class"):
            jnwb.oscillatory_bursts(s1, fs, np.array([30.0]), n_surrogates=0)

    def test_reproducibility_and_serialization(self):
        rng = np.random.default_rng(61)
        t = np.arange(1000) / 500.0
        x = 0.2 * rng.standard_normal(t.size) + _make_gaussian_burst(t, 1.0, 25.0, 3.0, 0.04)
        freqs = np.array([20.0, 25.0, 30.0])
        gen = np.random.default_rng(777)
        r1 = jnwb.oscillatory_bursts(x, 500.0, freqs, n_surrogates=9, rng=gen, signal_class="lfp")
        r2 = jnwb.oscillatory_bursts(x, 500.0, freqs, n_surrogates=9, rng=r1.seed_entropy, signal_class="lfp")
        assert r1.p_occupancy == r2.p_occupancy
        assert r1.p_rate == r2.p_rate
        assert r1.surrogate_occupancy_mean == r2.surrogate_occupancy_mean
        assert r1["burst_rate_hz"] == r1.burst_rate_hz
        d = r1.to_dict()
        json.dumps(d)
        d["params"]["threshold_medians"] = -1.0
        d["diagnostics"]["flat_signal"] = True
        if d["events"]:
            d["events"][0]["peak_freq_hz"] = -999.0
            assert r1.events[0]["peak_freq_hz"] > 0.0
        assert r1.params["threshold_medians"] == 6.0
        assert r1.diagnostics["flat_signal"] is False

    def test_input_validation(self):
        x = np.random.default_rng(0).standard_normal(500)
        freqs = np.array([20.0, 30.0])
        with pytest.raises(TypeError):
            jnwb.oscillatory_bursts(x, 500.0, freqs, signal_class="lfp")
        with pytest.raises(TypeError):
            jnwb.oscillatory_bursts(x, 500.0, freqs, n_surrogates=0, rng=1.5, signal_class="lfp")
        for bad_x in (
            np.array([1.0, np.nan, 2.0, 3.0]),
            np.array([1.0, np.inf, 2.0, 3.0]),
            np.array([1 + 1j, 2 + 0j, 3 + 0j, 4 + 0j]),
            np.array([True, False, True, False]),
            np.array(1.0),
            np.ones((2, 3, 10)),
            np.array([1.0, 2.0, 3.0]),
            np.empty((0, 10)),
            [[1.0, 2.0], [3.0]],
        ):
            with pytest.raises(ValueError, match="data"):
                jnwb.oscillatory_bursts(bad_x, 500.0, freqs, n_surrogates=0, signal_class="lfp")
        for bad_fs in (0.0, -100.0, np.nan, np.inf, True):
            with pytest.raises(ValueError, match="fs"):
                jnwb.oscillatory_bursts(x, bad_fs, freqs, n_surrogates=0, signal_class="lfp")
        for bad_f in (np.array(20.0), np.array([0.0]), np.array([30.0, 20.0]), np.array([20.0, 20.0]), np.array([250.0]), np.array([20.0, np.nan])):
            with pytest.raises(ValueError, match="freqs_hz"):
                jnwb.oscillatory_bursts(x, 500.0, bad_f, n_surrogates=0, signal_class="lfp")
        for bad_nc in (0.0, np.nan, True, [5.0], [5.0, -1.0], [5.0, 1 + 1j]):
            with pytest.raises(ValueError, match="n_cycles"):
                jnwb.oscillatory_bursts(x, 500.0, freqs, n_cycles=bad_nc, n_surrogates=0, signal_class="lfp")
        for bad_th in (1.0, 0.5, np.nan, np.inf, True):
            with pytest.raises(ValueError, match="threshold_medians"):
                jnwb.oscillatory_bursts(x, 500.0, freqs, threshold_medians=bad_th, n_surrogates=0, signal_class="lfp")
        for bad_mc in (-0.5, np.nan, np.inf, True):
            with pytest.raises(ValueError, match="min_cycles"):
                jnwb.oscillatory_bursts(x, 500.0, freqs, min_cycles=bad_mc, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="exclude_coi"):
            jnwb.oscillatory_bursts(x, 500.0, freqs, exclude_coi=1, n_surrogates=0, signal_class="lfp")
        for bad_cs in (0.0, -1.0, np.nan, True):
            with pytest.raises(ValueError, match="coi_sigma"):
                jnwb.oscillatory_bursts(x, 500.0, freqs, coi_sigma=bad_cs, n_surrogates=0, signal_class="lfp")
        for bad_ns in (-1, 1.5, True):
            with pytest.raises(ValueError, match="n_surrogates"):
                jnwb.oscillatory_bursts(x, 500.0, freqs, n_surrogates=bad_ns, signal_class="lfp")
        with pytest.raises(ValueError, match="overflows float64"):
            jnwb.oscillatory_bursts(x, 10**400, freqs, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="signal_class"):
            jnwb.oscillatory_bursts(x, 500.0, freqs, n_surrogates=0, signal_class="invalid")
