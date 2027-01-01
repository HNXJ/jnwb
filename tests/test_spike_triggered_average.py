"""Tests for :func:`jnwb.spike_triggered_average` (Fries et al., 2001; Schwartz et al., 2006)."""

from __future__ import annotations

import pickle

import numpy as np
import pytest

import jnwb


class TestSpikeTriggeredAverageAccuracy:
    def test_planted_sinusoid_phase_locked_sta_and_sub_sample_interpolation(self):
        fs = 1000.0
        n_times = 10_000  # 10 s
        t = np.arange(n_times, dtype=np.float64) / fs
        f0 = 20.0  # 50 ms period
        field = np.cos(2.0 * np.pi * f0 * t)
        # Spikes locked to peaks (phase 0) at fractional half-sample timestamps!
        k_peaks = np.arange(5, 195)
        spikes = k_peaks / f0  # exact peaks on grid
        spikes_half = (k_peaks + 0.01) / f0  # fractional sub-sample offset (+0.5 ms)

        res = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-20.0, 20.0), n_surrogates=0
        )
        assert isinstance(res, jnwb.SpikeTriggeredAverageResult)
        assert res.lags_ms.shape == (41,)
        assert res.lags_ms[0] == pytest.approx(-20.0)
        assert res.lags_ms[20] == pytest.approx(0.0)
        assert res.lags_ms[-1] == pytest.approx(20.0)
        assert res.n_spikes_used == spikes.size
        assert res.n_spikes_excluded_edge == 0
        assert res.flat_field is False

        # Exact cosine recovery across the whole window!
        expected = np.cos(2.0 * np.pi * f0 * (res.lags_ms / 1000.0))
        np.testing.assert_allclose(res.sta, expected, atol=1e-12)
        np.testing.assert_allclose(res.sta_sem, 0.0, atol=1e-12)
        assert res.peak_lag_ms == pytest.approx(0.0)
        assert res.peak_value == pytest.approx(1.0)
        assert res.peak_to_trough == pytest.approx(float(np.max(expected) - np.min(expected)))

        # Non-periodic phase-varying (narrowband) multi-trial oscillation: spikes locked to peaks reject circular shift
        rng = np.random.default_rng(7)
        narrow_trials = np.vstack([jnwb.bandpass_filter(rng.standard_normal(2500), fs, 15.0, 25.0) for _ in range(4)])
        peak_trials = [
            (np.where((tr[1:-1] > tr[:-2]) & (tr[1:-1] > tr[2:]) & (tr[1:-1] > 0.0))[0] + 1) / fs
            for tr in narrow_trials
        ]
        res_sig = jnwb.spike_triggered_average(
            peak_trials, narrow_trials, fs, win_ms=(-50.0, 50.0), n_surrogates=99, rng=7
        )
        assert res_sig.peak_lag_ms == pytest.approx(0.0)
        assert res_sig.p_global <= 0.02
        assert res_sig.q_values[50] <= 0.05

        # Fractional sub-sample spikes recover shifted cosine cleanly
        res_half = jnwb.spike_triggered_average(
            spikes_half, field, fs, win_ms=(-50.0, 50.0), n_surrogates=0
        )
        expected_half = np.cos(2.0 * np.pi * f0 * (res_half.lags_ms / 1000.0 + 0.01 / f0))
        np.testing.assert_allclose(res_half.sta, expected_half, atol=2e-3)

    def test_lagged_causal_deflection_baseline_and_detrend(self):
        fs = 1000.0
        n_times = 6000
        t = np.arange(n_times) / fs
        spikes = np.arange(0.5, 5.5, 0.25)  # 20 spikes
        # Plant a -3.0 deflection peaking +15 ms AFTER each spike, plus +10.0 DC offset
        field = np.full(n_times, 10.0, dtype=np.float64)
        for s in spikes:
            field += -3.0 * np.exp(-0.5 * ((t - (s + 0.015)) / 0.004) ** 2)

        res_raw = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-40.0, 40.0), n_surrogates=0
        )
        res_base = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-40.0, 40.0), baseline_ms=(-40.0, -20.0), n_surrogates=49, rng=3
        )
        res_det = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-40.0, 40.0), detrend="constant", n_surrogates=0
        )

        # Raw retains +10.0 DC offset; baseline_ms removes it cleanly
        assert res_raw.sta[0] == pytest.approx(10.0, abs=1e-4)
        assert res_base.sta[0] == pytest.approx(0.0, abs=1e-4)
        assert res_base.peak_lag_ms == pytest.approx(15.0)
        assert res_base.peak_value == pytest.approx(-3.0, abs=1e-3)
        assert res_base.peak_to_trough == pytest.approx(3.0, abs=1e-3)
        assert res_base.p_global <= 0.025
        # Detrended STA has exact zero mean across the window
        assert abs(float(np.mean(res_det.sta))) < 1e-12

    def test_shared_stimulus_locked_erp_trial_shuffle_negative_control(self):
        """Shared deterministic ERP + stimulus-locked PSTH with NO trial-by-trial coupling."""
        fs = 500.0
        rng = np.random.default_rng(11)
        n_trials, n_times = 40, 500  # 1.0 s trials
        t = np.arange(n_times) / fs
        erp = 2.5 * np.exp(-0.5 * ((t - 0.5) / 0.04) ** 2)
        field = erp[None, :] + 0.4 * rng.standard_normal((n_trials, n_times))
        # Spikes cluster around 0.48 s independently across trials (pure stimulus lock)
        spike_list = [np.sort(rng.normal(0.48, 0.015, size=5)) for _ in range(n_trials)]

        res_shift = jnwb.spike_triggered_average(
            spike_list, field, fs, win_ms=(-100.0, 100.0),
            n_surrogates=49, surrogate_method="circular_shift", rng=5,
        )
        res_tr = jnwb.spike_triggered_average(
            spike_list, field, fs, win_ms=(-100.0, 100.0),
            n_surrogates=99, surrogate_method="trial_shuffle", rng=5,
        )
        # Circular shift sees the stimulus-locked ERP and rejects total-locking null
        assert res_shift.peak_value > 1.5
        assert res_shift.p_global <= 0.025
        # Trial shuffle preserves both ERP and PSTH: surrogate_mean matches STA, does NOT falsely reject
        np.testing.assert_allclose(res_tr.surrogate_mean, res_tr.sta, atol=0.25)
        assert res_tr.p_global > 0.05

    def test_independent_null_calibration_both_methods(self):
        fs = 500.0
        p_shift = []
        p_tr = []
        for seed in range(20):
            rng = np.random.default_rng(300 + seed)
            field = rng.standard_normal((16, 400))
            spikes = [np.sort(rng.uniform(0.15, 0.65, size=8)) for _ in range(16)]
            r_s = jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-50.0, 50.0),
                n_surrogates=39, surrogate_method="circular_shift", rng=400 + seed,
            )
            r_t = jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-50.0, 50.0),
                n_surrogates=39, surrogate_method="trial_shuffle", rng=500 + seed,
            )
            p_shift.append(r_s.p_global)
            p_tr.append(r_t.p_global)

        for arr in (np.asarray(p_shift), np.asarray(p_tr)):
            assert 0.25 < float(np.mean(arr)) < 0.75
            assert float(np.mean(arr <= 0.05)) <= 0.20


class TestSpikeTriggeredAverageEdgeCasesAndScale:
    def test_extreme_scales_large_dc_and_t0_offset(self):
        fs = 500.0
        rng = np.random.default_rng(17)
        n_times = 1000
        t0_s = 100.0
        field = rng.standard_normal(n_times)
        spikes = t0_s + np.sort(rng.uniform(0.2, 1.8, size=40))

        ref = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-50.0, 50.0), t0_s=t0_s, n_surrogates=19, rng=9
        )
        for scale in (1e-250, 1e250):
            got = jnwb.spike_triggered_average(
                spikes, field * scale, fs, win_ms=(-50.0, 50.0), t0_s=t0_s, n_surrogates=19, rng=9
            )
            np.testing.assert_allclose(got.sta, ref.sta * scale, rtol=1e-11)
            np.testing.assert_allclose(got.sta_sem, ref.sta_sem * scale, rtol=1e-11)
            np.testing.assert_allclose(got.sta_z, ref.sta_z, rtol=1e-10, atol=1e-10)
            assert got.p_global == ref.p_global

        # Large DC offset with detrend="constant" matches zero-offset detrended STA
        ref_det = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-50.0, 50.0), t0_s=t0_s, detrend="constant", n_surrogates=0
        )
        got_dc = jnwb.spike_triggered_average(
            spikes, field + 1e9, fs, win_ms=(-50.0, 50.0), t0_s=t0_s, detrend="constant", n_surrogates=0
        )
        np.testing.assert_allclose(got_dc.sta, ref_det.sta, rtol=1e-5, atol=1e-5)
        np.testing.assert_allclose(got_dc.sta_sem, ref_det.sta_sem, rtol=1e-5, atol=1e-5)

    def test_edge_exclusion_zero_spikes_single_spike_and_flat_field(self):
        fs = 1000.0
        field = np.sin(2.0 * np.pi * 10.0 * np.arange(500) / fs)

        # Edge spikes excluded without zero-padding
        spikes_edge = np.array([0.01, 0.25, 0.49])
        res_one = jnwb.spike_triggered_average(
            spikes_edge, field, fs, win_ms=(-50.0, 50.0), n_surrogates=0
        )
        assert res_one.n_spikes_total == 3
        assert res_one.n_spikes_used == 1
        assert res_one.n_spikes_excluded_edge == 2
        assert np.all(np.isfinite(res_one.sta))
        assert np.all(np.isnan(res_one.sta_sem))  # N < 2 -> NaN SEM

        # Zero valid spikes -> all NaN
        res_zero = jnwb.spike_triggered_average(
            np.array([0.005, 0.495]), field, fs, win_ms=(-50.0, 50.0), n_surrogates=9, rng=1
        )
        assert res_zero.n_spikes_used == 0
        assert res_zero.n_spikes_excluded_edge == 2
        assert np.all(np.isnan(res_zero.sta))
        assert np.isnan(res_zero.p_global)

        # Flat constant field (including 1e308 without overflow!)
        for const_val in (0.0, 5.0, 1e308):
            f_flat = np.full(500, const_val, dtype=np.float64)
            r_fl = jnwb.spike_triggered_average(
                np.array([0.2, 0.25, 0.3]), f_flat, fs, win_ms=(-20.0, 20.0), n_surrogates=9, rng=2
            )
            assert r_fl.flat_field is True
            np.testing.assert_array_equal(r_fl.sta, np.full(41, const_val))
            np.testing.assert_array_equal(r_fl.sta_sem, np.zeros(41))
            assert np.isnan(r_fl.peak_lag_ms)
            assert r_fl.peak_to_trough == 0.0
            assert np.all(np.isnan(r_fl.sta_z))
            assert r_fl.p_global == 1.0
            np.testing.assert_array_equal(r_fl.p_values, np.ones(41))

    def test_validation_rng_reproducibility_dict_access_pickle_and_immutability(self):
        fs = 500.0
        rng = np.random.default_rng(29)
        field = rng.standard_normal((6, 400))
        spikes = [np.sort(rng.uniform(0.15, 0.65, size=10)) for _ in range(6)]
        field_orig = field.copy()

        gen = np.random.default_rng(77)
        r1 = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-40.0, 40.0), n_surrogates=19, rng=gen
        )
        r2 = jnwb.spike_triggered_average(
            spikes, field, fs, win_ms=(-40.0, 40.0), n_surrogates=19, rng=r1.seed_entropy
        )
        np.testing.assert_array_equal(field, field_orig)
        np.testing.assert_array_equal(r1.p_values, r2.p_values)
        assert r1.p_global == r2.p_global
        assert r1["n_trials"] == 6
        assert "sta" in r1
        d = r1.to_dict()
        assert d["n_spikes_used"] == r1.n_spikes_used

        rt = pickle.loads(pickle.dumps(r1))
        np.testing.assert_array_equal(rt.sta, r1.sta)
        assert rt.p_global == r1.p_global

        # Validation errors
        with pytest.raises(TypeError):
            jnwb.spike_triggered_average(spikes, field, fs, win_ms=(-40.0, 40.0))  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            jnwb.spike_triggered_average(spikes, field, fs, n_surrogates=0)  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            jnwb.spike_triggered_average(spikes, field, fs, win_ms=(-40.0, 40.0), n_surrogates=0, rng=1.5)
        with pytest.raises(ValueError, match="start_ms < end_ms"):
            jnwb.spike_triggered_average(spikes, field, fs, win_ms=(40.0, -40.0), n_surrogates=0)
        with pytest.raises(ValueError, match="fewer than 2 samples"):
            jnwb.spike_triggered_average(spikes, field, fs, win_ms=(-0.1, 0.1), n_surrogates=0)
        with pytest.raises(ValueError, match="cannot both"):
            jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-40.0, 40.0),
                baseline_ms=(-40.0, -10.0), detrend="constant", n_surrogates=0,
            )
        with pytest.raises(ValueError, match="selects no lag samples"):
            jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-40.0, 40.0),
                baseline_ms=(0.2, 0.8), n_surrogates=0,
            )
        with pytest.raises(ValueError, match="trial_shuffle"):
            jnwb.spike_triggered_average(
                spikes[0], field[0], fs, win_ms=(-40.0, 40.0),
                n_surrogates=9, surrogate_method="trial_shuffle",
            )
        with pytest.raises(ValueError, match="alpha"):
            jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-40.0, 40.0), n_surrogates=0, alpha=1.0
            )
        with pytest.raises(ValueError, match="detrend"):
            jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-40.0, 40.0), n_surrogates=0, detrend="linear"
            )
        with pytest.raises(ValueError, match="pair"):
            jnwb.spike_triggered_average(
                spikes, field, fs, win_ms={-40.0, 40.0}, n_surrogates=0  # type: ignore[arg-type]
            )
        with pytest.raises(ValueError, match="overflows|int64"):
            jnwb.spike_triggered_average(
                spikes, field, 1e308, win_ms=(-10000.0, 10000.0), n_surrogates=0
            )
        with pytest.raises(ValueError, match="int64"):
            jnwb.spike_triggered_average(
                spikes, field, 1e6, win_ms=(1e16, 1e16 + 10.0), n_surrogates=0
            )
        with pytest.raises(ValueError, match="must lie inside"):
            jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-40.0, 40.0),
                baseline_ms=(-100.0, -30.0), n_surrogates=0,
            )

    def test_integer_aligned_circular_shift_calibration_and_identical_trial_ties(self):
        # P1 #1 regression: integer-sample-aligned spikes on white noise must stay calibrated under circular_shift!
        fs = 500.0
        p_int = []
        for seed in range(30):
            rng = np.random.default_rng(700 + seed)
            field = rng.standard_normal((16, 400))
            # Exact integer sample timestamps (frac == 0.0)
            spikes = [np.sort(rng.integers(75, 325, size=8)) / fs for _ in range(16)]
            res = jnwb.spike_triggered_average(
                spikes, field, fs, win_ms=(-50.0, 50.0),
                n_surrogates=39, surrogate_method="circular_shift", rng=800 + seed,
            )
            p_int.append(res.p_global)
        p_int_arr = np.asarray(p_int)
        assert 0.25 < float(np.mean(p_int_arr)) < 0.75
        assert float(np.mean(p_int_arr <= 0.05)) <= 0.15

        # P1 #2 regression: noiseless identical trials under trial_shuffle must give exact p_global == 1.0!
        t = np.arange(500) / fs
        erp = 2.0 * np.exp(-0.5 * ((t - 0.5) / 0.05) ** 2) + 1e6
        ident_field = np.tile(erp, (8, 1))
        ident_spikes = [np.array([0.45, 0.50, 0.55]) for _ in range(8)]
        for kw in ({}, {"detrend": "constant"}, {"baseline_ms": (-50.0, -30.0)}):
            r_id = jnwb.spike_triggered_average(
                ident_spikes, ident_field, fs, win_ms=(-50.0, 50.0),
                n_surrogates=49, surrogate_method="trial_shuffle", rng=9, **kw,
            )
            assert r_id.p_global == 1.0
            np.testing.assert_array_equal(r_id.p_values, np.ones_like(r_id.p_values))

    def test_one_sided_windows_exact_boundaries_nsurr1_span0_and_flat_detrend(self):
        fs = 1000.0
        t = np.arange(500, dtype=np.float64) / fs
        field = np.sin(2.0 * np.pi * 10.0 * t)

        # Exact boundary float round-off snap: (0.12 - 0.1) * 1000 == 19.999999999999996 -> snapped to 20!
        res_bnd = jnwb.spike_triggered_average(
            np.array([0.12, 0.579]), field, fs, win_ms=(-20.0, 20.0), t0_s=0.1, n_surrogates=0
        )
        assert res_bnd.n_spikes_used == 2
        assert res_bnd.n_spikes_excluded_edge == 0

        # One-sided positive and negative windows
        r_pos = jnwb.spike_triggered_average(
            np.array([0.0, 0.25, 0.449, 0.45]), field, fs, win_ms=(10.0, 50.0), n_surrogates=9, rng=1
        )
        assert r_pos.n_spikes_used == 3  # 0.45 has 450 + 50 = 500 > 499 -> excluded
        assert r_pos.lags_ms[0] == pytest.approx(10.0)
        assert r_pos.lags_ms[-1] == pytest.approx(50.0)

        r_neg = jnwb.spike_triggered_average(
            np.array([0.049, 0.05, 0.499]), field, fs, win_ms=(-50.0, -10.0), n_surrogates=9, rng=2
        )
        assert r_neg.n_spikes_used == 2  # 0.049 has 49 - 50 = -1 -> excluded
        assert r_neg.lags_ms[0] == pytest.approx(-50.0)
        assert r_neg.lags_ms[-1] == pytest.approx(-10.0)

        # n_surrogates == 1 and span == 0 (single exact valid interior point)
        r_s1 = jnwb.spike_triggered_average(
            np.array([0.2, 0.3]), field, fs, win_ms=(-20.0, 20.0), n_surrogates=1, rng=3
        )
        assert r_s1.p_global == 1.0
        assert np.all(np.isnan(r_s1.sta_z))

        r_sp0 = jnwb.spike_triggered_average(
            np.array([0.02]), field[:41], fs, win_ms=(-20.0, 20.0), n_surrogates=9, rng=4
        )
        assert r_sp0.n_spikes_used == 1
        assert r_sp0.p_global == 1.0

        # Flat field with detrend="constant" and baseline_ms -> exact 0.0
        flat = np.full(500, 7.0)
        for kw in ({"detrend": "constant"}, {"baseline_ms": (-20.0, -10.0)}):
            rf = jnwb.spike_triggered_average(
                np.array([0.2, 0.3]), flat, fs, win_ms=(-20.0, 20.0), n_surrogates=5, rng=5, **kw
            )
            assert rf.flat_field is True
            np.testing.assert_array_equal(rf.sta, np.zeros(41))
            assert rf.p_global == 1.0

        # Large DC + surrogates matches zero-DC surrogates closely
        rng = np.random.default_rng(55)
        f2 = rng.standard_normal((4, 400))
        sp2 = [np.sort(rng.uniform(0.1, 0.3, size=6)) for _ in range(4)]
        r_a = jnwb.spike_triggered_average(sp2, f2, fs, win_ms=(-20.0, 20.0), detrend="constant", n_surrogates=19, rng=6)
        r_b = jnwb.spike_triggered_average(sp2, f2 + 1e9, fs, win_ms=(-20.0, 20.0), detrend="constant", n_surrogates=19, rng=6)
        np.testing.assert_allclose(r_b.sta, r_a.sta, rtol=1e-5, atol=1e-5)
        assert abs(r_b.p_global - r_a.p_global) <= 0.10
