"""Tests for :func:`jnwb.inter_trial_phase_coherence` (Tallon-Baudry 1996; Vinck 2010)."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest
from jnwb.spectral._itpc import (
    _accumulate_shifted_draw,
    _freq_shift_slices,
    _zar_rayleigh_p,
)

import jnwb
from jnwb import ITPCResult, inter_trial_phase_coherence


class TestITPCMath:
    def test_phase_locked_evoked_sinusoid_exact(self) -> None:
        fs = 250.0
        t = np.arange(500) / fs
        phase0 = 0.7
        amp0 = 3.0
        sig = np.broadcast_to(
            amp0 * np.cos(2.0 * np.pi * 20.0 * t + phase0), (20, t.size)
        ).copy()
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([20.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=49,
            rng=7,
            signal_class="lfp",
        )
        assert isinstance(res, ITPCResult)
        assert not res.is_degenerate
        interior = res.coi_mask[0]
        assert np.any(interior)
        np.testing.assert_allclose(res.itpc[0, interior], 1.0, atol=1e-12)
        np.testing.assert_allclose(res.itpc_unbiased_sq[0, interior], 1.0, atol=1e-12)
        np.testing.assert_allclose(res.rayleigh_z[0, interior], 20.0, rtol=1e-12)
        # Amplitude-normalized Morlet wavelet recovers |Z| = amp0 -> power = amp0^2.
        np.testing.assert_allclose(
            res.total_power[0, interior], amp0**2, rtol=1e-2
        )
        np.testing.assert_allclose(
            res.evoked_power[0, interior], res.total_power[0, interior], rtol=1e-12
        )
        np.testing.assert_allclose(res.induced_power[0, interior], 0.0, atol=1e-12)
        np.testing.assert_allclose(res.evoked_fraction[0, interior], 1.0, atol=1e-12)
        # Preferred phase follows analytic carrier phase 2*pi*f*t + phase0 modulo 2*pi.
        expected_phase = 2.0 * np.pi * 20.0 * res.times_s[interior] + phase0
        diffs = np.angle(
            np.exp(1j * (res.preferred_phase_rad[0, interior] - expected_phase))
        )
        np.testing.assert_allclose(diffs, 0.0, atol=1e-2)
        assert res.surrogate_itpc_mean is not None
        assert np.all(
            (res.surrogate_itpc_mean[0, interior] > 0.0)
            & (res.surrogate_itpc_mean[0, interior] < 0.4)
        )
        assert res.p_global == pytest.approx(1.0 / 50.0)
        assert np.all(res.q_values[0, interior] <= 0.05)
        assert res.diagnostics["n_valid_surrogates"] == 49
        assert res.diagnostics["surrogate_stat"] == "itpc"
        assert res["n_trials"] == 20
        assert res.get("nonexistent", "ok") == "ok"
        assert "itpc" in res
        d = res.to_dict()
        # JSON round-trip succeeds (COI-masked p/q/surrogate edges carry NaN).
        decoded = json.loads(json.dumps(d))
        assert len(decoded["freqs_hz"]) == 1
        assert res.params["null_method"] == "phase_randomize"
        assert res.params["surrogate_seed_entropy"] == res.seed_entropy

    def test_vinck_pairwise_cosine_and_exact_cancellation_phase_nan(self) -> None:
        fs = 250.0
        t = np.arange(400) / fs
        # Intermediate partial phase locking: verify itpc_unbiased_sq matches
        # exact all-pairs mean cosine of phases from Vinck et al. (2010).
        phases = np.array([0.0, 0.25, -0.35, 0.8, 1.1, -0.9])
        sig = np.cos(2.0 * np.pi * 20.0 * t[None, :] + phases[:, None])
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([20.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=0,
            rng=0,
            signal_class="lfp",
        )
        k = phases.size
        cos_sum = 0.0
        for i in range(k):
            for j in range(i + 1, k):
                cos_sum += math.cos(float(phases[i] - phases[j]))
        expected_ppc = (2.0 * cos_sum) / (k * (k - 1))
        mid = res.n_times // 2
        assert 0.2 < res.itpc[0, mid] < 0.9
        assert res.itpc_unbiased_sq[0, mid] == pytest.approx(expected_ppc, abs=1e-3)
        assert res.rayleigh_z[0, mid] == pytest.approx(
            k * res.itpc[0, mid] ** 2, rel=1e-12
        )

        # Opposing pair (0 and pi) cancels resultant -> preferred_phase_rad is NaN.
        opp = np.vstack(
            [np.cos(2.0 * np.pi * 20.0 * t), np.cos(2.0 * np.pi * 20.0 * t + np.pi)]
        )
        res_opp = inter_trial_phase_coherence(
            opp,
            fs,
            np.array([20.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=0,
            rng=0,
            signal_class="lfp",
        )
        interior = res_opp.coi_mask[0]
        np.testing.assert_allclose(res_opp.itpc[0, interior], 0.0, atol=1e-12)
        assert np.all(np.isnan(res_opp.preferred_phase_rad[0, interior]))

    def test_pure_induced_random_phase_sinusoid(self) -> None:
        rng = np.random.default_rng(101)
        fs = 250.0
        t = np.arange(500) / fs
        n_trials = 80
        phases = rng.uniform(-np.pi, np.pi, size=(n_trials, 1))
        sig = np.cos(2.0 * np.pi * 20.0 * t[None, :] + phases)
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([20.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=49,
            rng=3,
            signal_class="lfp",
        )
        interior = res.coi_mask[0]
        assert float(np.mean(res.itpc_unbiased_sq[0, interior])) < 0.05
        assert float(np.mean(res.evoked_fraction[0, interior])) < 0.06
        np.testing.assert_allclose(
            res.total_power[0, interior],
            res.evoked_power[0, interior] + res.induced_power[0, interior],
            rtol=1e-12,
        )
        assert res.p_global > 0.05

    def test_trial_count_unbiased_itpc_sq_across_k(self) -> None:
        """Under uniform random phase, E[ITPC^2_unbiased] ~ 0 for K = 5, 20, 80
        while raw ITPC shrinks as sqrt(pi / (4K))."""
        rng = np.random.default_rng(202)
        fs = 200.0
        t = np.arange(200) / fs
        unb_means = []
        raw_means = []
        for k in (5, 20, 80):
            vals_u = []
            vals_r = []
            for rep in range(40):
                ph = rng.uniform(-np.pi, np.pi, size=(k, 1))
                x = np.cos(2.0 * np.pi * 20.0 * t[None, :] + ph)
                res = inter_trial_phase_coherence(
                    x,
                    fs,
                    np.array([20.0]),
                    n_cycles=5.0,
                    null_method="phase_randomize",
                    n_surrogates=0,
                    rng=rep,
                    signal_class="generic",
                )
                mid = res.n_times // 2
                vals_u.append(float(res.itpc_unbiased_sq[0, mid]))
                vals_r.append(float(res.itpc[0, mid]))
            unb_means.append(float(np.mean(vals_u)))
            raw_means.append(float(np.mean(vals_r)))
        assert raw_means[0] > 2.5 * raw_means[2]
        assert all(abs(m) < 0.08 for m in unb_means)

    def test_surrogate_null_fpr_calibration_both_methods(self) -> None:
        """Under pure independent noise, rejection rate at alpha=0.10 stays calibrated."""
        rng = np.random.default_rng(909)
        fs = 250.0
        for method in ("phase_randomize", "circular_shift"):
            reject = 0
            n_rep = 30
            for rep in range(n_rep):
                x = rng.normal(size=(16, 250))
                res = inter_trial_phase_coherence(
                    x,
                    fs,
                    np.array([20.0]),
                    n_cycles=5.0,
                    null_method=method,
                    n_surrogates=39,
                    rng=1000 + rep,
                    signal_class="lfp",
                )
                if res.p_global is not None and res.p_global <= 0.10:
                    reject += 1
            # Expected ~3/30; generous upper bound avoids flakiness while catching bias.
            assert reject <= 8, f"{method}: {reject}/{n_rep} rejected at alpha=0.10"

    def test_zar_rayleigh_p_oracle_and_large_k_stability(self) -> None:
        # Exact analytical Zar/Berens formula check at known (K, r_len) points.
        cases = [(2, 1.0), (10, 0.5), (50, 0.2), (1000, 0.05)]
        for k, r_len in cases:
            r = k * r_len
            expected = math.exp(
                math.sqrt(1.0 + 4.0 * k + 4.0 * (k * k - r * r)) - (1.0 + 2.0 * k)
            )
            got = float(_zar_rayleigh_p(np.array([k]), np.array([r_len]))[0])
            assert got == pytest.approx(expected, rel=1e-12)
        # Very large K with small z = K * r_len^2 = 2.0 stays close to exp(-z).
        k_big = 10**9
        r_small = math.sqrt(2.0 / k_big)
        got_big = float(_zar_rayleigh_p(np.array([k_big]), np.array([r_small]))[0])
        assert got_big == pytest.approx(math.exp(-2.0), rel=1e-6)

    def test_small_jitter_induced_power_no_cancellation(self) -> None:
        fs = 250.0
        t = np.arange(400) / fs
        rng = np.random.default_rng(111)
        jitter = 1e-8 * rng.normal(size=(16, 1))
        sig = (1.0 + jitter) * np.cos(2.0 * np.pi * 20.0 * t[None, :])
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([20.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=0,
            rng=0,
            signal_class="lfp",
        )
        interior = res.coi_mask[0]
        expected_var = float(np.var(jitter[:, 0], ddof=0))
        med_ind = float(np.median(res.induced_power[0, interior]))
        assert med_ind == pytest.approx(expected_var, rel=0.05)

    def test_linear_power_identity_and_multichannel_and_edge_trim(self) -> None:
        rng = np.random.default_rng(303)
        fs = 250.0
        sig = rng.normal(size=(16, 3, 400))
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([10.0, 25.0, 40.0]),
            n_cycles=5.0,
            null_method="circular_shift",
            n_surrogates=29,
            edge_trim_s=0.1,
            rng=9,
            signal_class="ieeg",
        )
        assert res.itpc.shape == (3, 3, 350)
        assert res.diagnostics["edge_trim_samples_per_side"] == 25
        np.testing.assert_allclose(
            res.total_power,
            res.evoked_power + res.induced_power,
            rtol=1e-12,
            atol=1e-15,
        )
        assert np.all(res.induced_power >= 0.0)
        assert res.p_global is not None and 0.0 < res.p_global <= 1.0
        assert res.q_values is not None

    def test_cross_frequency_strong_band_does_not_mask_weak_band(self) -> None:
        fs = 250.0
        t = np.arange(500) / fs
        sig = np.broadcast_to(
            np.cos(2.0 * np.pi * 10.0 * t) + 1e13 * np.cos(2.0 * np.pi * 40.0 * t),
            (12, t.size),
        ).copy()
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([10.0, 40.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=0,
            rng=0,
            signal_class="lfp",
        )
        interior_10 = res.coi_mask[0]
        assert np.all(res.n_trials_effective[0, interior_10] == 12)
        np.testing.assert_allclose(res.itpc[0, interior_10], 1.0, atol=1e-6)

    def test_silent_and_constant_dc_and_partial_silent_trials(self) -> None:
        fs = 250.0
        zeros = np.zeros((10, 250), dtype=np.float64)
        res_z = inter_trial_phase_coherence(
            zeros,
            fs,
            np.array([15.0]),
            null_method="phase_randomize",
            n_surrogates=9,
            rng=0,
            signal_class="lfp",
        )
        assert res_z.is_degenerate
        assert np.all(np.isnan(res_z.itpc))
        assert np.all(np.isnan(res_z.itpc_unbiased_sq))
        assert np.all(res_z.total_power == 0.0)
        assert np.isnan(res_z.p_global)

        for val in (42.0, 0.3):
            const = np.full((10, 250), val, dtype=np.float64)
            res_c = inter_trial_phase_coherence(
                const,
                fs,
                np.array([15.0]),
                null_method="phase_randomize",
                n_surrogates=0,
                rng=0,
                signal_class="lfp",
            )
            assert res_c.is_degenerate
            assert np.all(np.isnan(res_c.itpc))

        # Only 1 active trial -> k_eff == 1 yields NaN everywhere.
        t = np.arange(250) / fs
        partial = np.zeros((6, 250), dtype=np.float64)
        partial[0] = np.cos(2.0 * np.pi * 15.0 * t)
        res_p = inter_trial_phase_coherence(
            partial,
            fs,
            np.array([15.0]),
            null_method="circular_shift",
            n_surrogates=15,
            rng=3,
            signal_class="lfp",
        )
        assert res_p.is_degenerate
        assert np.all(np.isnan(res_p.itpc))
        assert np.all(np.isnan(res_p.preferred_phase_rad))
        assert np.isnan(res_p.p_global)

        # Subset of 2 active + 4 silent trials under circular_shift switches to rayleigh_z.
        partial2 = np.zeros((6, 250), dtype=np.float64)
        partial2[0] = np.cos(2.0 * np.pi * 15.0 * t)
        partial2[1] = np.cos(2.0 * np.pi * 15.0 * t + 0.2)
        res_p2 = inter_trial_phase_coherence(
            partial2,
            fs,
            np.array([15.0]),
            null_method="circular_shift",
            n_surrogates=15,
            rng=4,
            signal_class="lfp",
        )
        assert not res_p2.is_degenerate
        assert res_p2.diagnostics["surrogate_stat"] == "rayleigh_z"
        assert res_p2.p_global is not None and 0.0 < res_p2.p_global <= 1.0
        fin_p = res_p2.p_values[np.isfinite(res_p2.p_values)]
        assert fin_p.size > 0 and np.all((fin_p > 0.0) & (fin_p <= 1.0))

    def test_extreme_scale_invariance_huge_dc_and_float64_overflow(self) -> None:
        rng = np.random.default_rng(404)
        fs = 250.0
        base = rng.normal(size=(12, 250))
        r1 = inter_trial_phase_coherence(
            base,
            fs,
            np.array([12.0, 24.0]),
            null_method="circular_shift",
            n_surrogates=19,
            rng=42,
            signal_class="lfp",
        )
        r_big = inter_trial_phase_coherence(
            base * 1e100,
            fs,
            np.array([12.0, 24.0]),
            null_method="circular_shift",
            n_surrogates=19,
            rng=42,
            signal_class="lfp",
        )
        r_small = inter_trial_phase_coherence(
            base * 1e-100,
            fs,
            np.array([12.0, 24.0]),
            null_method="circular_shift",
            n_surrogates=19,
            rng=42,
            signal_class="lfp",
        )
        np.testing.assert_allclose(r_big.itpc, r1.itpc, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(r_small.itpc, r1.itpc, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(
            r_big.total_power, r1.total_power * 1e200, rtol=1e-11
        )
        np.testing.assert_allclose(
            r_small.total_power, r1.total_power * 1e-200, rtol=1e-11
        )
        np.testing.assert_allclose(
            r_big.p_values, r1.p_values, rtol=1e-12, equal_nan=True
        )
        assert inter_trial_phase_coherence.__module__ == "jnwb.spectral._itpc"
        assert ITPCResult.__module__ == "jnwb.spectral"
        assert jnwb.inter_trial_phase_coherence is inter_trial_phase_coherence

        t = np.arange(400) / fs
        wave = np.broadcast_to(np.cos(2.0 * np.pi * 20.0 * t), (12, t.size)).copy()
        res_dc = inter_trial_phase_coherence(
            1e12 + wave,
            fs,
            np.array([20.0]),
            n_cycles=6.0,
            null_method="phase_randomize",
            n_surrogates=0,
            rng=0,
            signal_class="lfp",
        )
        np.testing.assert_allclose(res_dc.itpc[0, res_dc.coi_mask[0]], 1.0, atol=1e-6)

        huge = 1.5e308 * rng.uniform(-1.0, 1.0, size=(8, 250))
        res_huge = inter_trial_phase_coherence(
            huge,
            fs,
            np.array([15.0]),
            null_method="circular_shift",
            n_surrogates=9,
            rng=11,
            signal_class="generic",
        )
        assert not res_huge.is_degenerate
        assert np.all(np.isfinite(res_huge.itpc[res_huge.coi_mask]))
        assert res_huge.p_global is not None and 0.0 < res_huge.p_global <= 1.0

    def test_exclude_coi_and_shared_cross_channel_surrogates(self) -> None:
        rng = np.random.default_rng(707)
        fs = 250.0
        x2d = rng.normal(size=(12, 250))
        r_excl = inter_trial_phase_coherence(
            x2d,
            fs,
            np.array([12.0, 24.0]),
            null_method="phase_randomize",
            n_surrogates=19,
            exclude_coi=True,
            rng=21,
            signal_class="lfp",
        )
        r_incl = inter_trial_phase_coherence(
            x2d,
            fs,
            np.array([12.0, 24.0]),
            null_method="phase_randomize",
            n_surrogates=19,
            exclude_coi=False,
            rng=21,
            signal_class="lfp",
        )
        assert r_incl.diagnostics["n_valid_cells"] == r_incl.diagnostics["n_total_cells"]
        assert r_excl.diagnostics["n_valid_cells"] < r_incl.diagnostics["n_valid_cells"]
        assert np.all(np.isnan(r_excl.p_values[~r_excl.coi_mask]))
        assert np.all(np.isfinite(r_incl.p_values))
        # coi_mask retains true COI regardless of exclude_coi.
        np.testing.assert_array_equal(r_incl.coi_mask, r_excl.coi_mask)
        # Strict RFC 8259 JSON passes when exclude_coi=False leaves no NaN edges.
        json.loads(json.dumps(r_incl.to_dict(), allow_nan=False))

        # Duplicating one channel in 3-D with shared per-trial surrogates matches 2-D.
        x3d = np.stack([x2d, x2d, x2d], axis=1)
        r3d = inter_trial_phase_coherence(
            x3d,
            fs,
            np.array([12.0, 24.0]),
            null_method="phase_randomize",
            n_surrogates=19,
            exclude_coi=True,
            rng=21,
            signal_class="lfp",
        )
        assert r3d.p_global == pytest.approx(r_excl.p_global)
        np.testing.assert_allclose(
            r3d.p_values[0], r_excl.p_values, rtol=1e-12, equal_nan=True
        )
        np.testing.assert_allclose(
            r3d.p_values[1], r3d.p_values[0], rtol=1e-12, equal_nan=True
        )

    def test_circular_shift_excludes_coi_edges_and_rng_determinism(self) -> None:
        fs = 250.0
        t = np.arange(300) / fs
        rng = np.random.default_rng(505)
        x = np.cos(2.0 * np.pi * 15.0 * t[None, :]) + 0.3 * rng.normal(
            size=(20, t.size)
        )
        r1 = inter_trial_phase_coherence(
            x,
            fs,
            np.array([15.0]),
            null_method="phase_randomize",
            n_surrogates=29,
            rng=55,
            signal_class="lfp",
        )
        r2 = inter_trial_phase_coherence(
            x,
            fs,
            np.array([15.0]),
            null_method="phase_randomize",
            n_surrogates=29,
            rng=r1.seed_entropy,
            signal_class="lfp",
        )
        np.testing.assert_array_equal(r1.p_values, r2.p_values)
        assert np.all(r1.rayleigh_p[0, r1.coi_mask[0]] < 1e-6)

        # Balanced outside-COI edge transient must produce identical interior
        # circular_shift surrogates as the clean control under the same rng.
        y_clean = np.broadcast_to(np.cos(2.0 * np.pi * 15.0 * t), (12, t.size)).copy()
        y_edge = y_clean.copy()
        # Shift 4 positive-crest and 4 negative-trough samples strictly outside COI
        # (half-width ~54 samples) so the per-trial median is preserved exactly.
        y_edge[:, :4] += 100.0
        y_edge[:, 8:12] -= 100.0
        r_clean = inter_trial_phase_coherence(
            y_clean,
            fs,
            np.array([15.0]),
            n_cycles=5.0,
            null_method="circular_shift",
            n_surrogates=19,
            exclude_coi=True,
            rng=7,
            signal_class="lfp",
        )
        r_cs = inter_trial_phase_coherence(
            y_edge,
            fs,
            np.array([15.0]),
            n_cycles=5.0,
            null_method="circular_shift",
            n_surrogates=19,
            exclude_coi=True,
            rng=7,
            signal_class="lfp",
        )
        assert np.all(np.isnan(r_cs.p_values[~r_cs.coi_mask]))
        assert np.all(np.isfinite(r_cs.p_values[r_cs.coi_mask]))
        assert r_cs.diagnostics["n_valid_surrogates"] == 19
        assert r_cs.p_global == pytest.approx(r_clean.p_global)
        # End-to-end interior stays within the 4-sigma Morlet tail (< 5e-3) rather than
        # jumping from rotated +-100 edge transients.
        np.testing.assert_allclose(
            r_cs.surrogate_itpc_mean[r_cs.coi_mask],
            r_clean.surrogate_itpc_mean[r_clean.coi_mask],
            atol=5e-3,
        )

        # Direct exact witness: _accumulate_shifted_draw never mixes ~coi_mask entries.
        n_t, n_c, n_f, n_s = 6, 2, 1, 20
        u_clean = np.exp(1j * np.linspace(0.0, 2.0, n_t * n_c * n_f * n_s)).reshape(
            n_t, n_c, n_f, n_s
        )
        valid_m = np.zeros((n_c, n_f, n_s), dtype=bool)
        valid_m[:, :, 5:15] = True
        u_poison = u_clean.copy()
        u_poison[:, :, :, :5] = 1e9 + 1e9j
        u_poison[:, :, :, 15:] = -1e9 - 1e9j
        idx_slices = _freq_shift_slices(valid_m)
        shifts_frac = np.linspace(0.05, 0.95, n_t)
        out_clean = np.zeros((n_c, n_f, n_s), dtype=np.complex128)
        out_poison = np.zeros((n_c, n_f, n_s), dtype=np.complex128)
        ok_all = np.ones_like(u_clean, dtype=bool)
        _accumulate_shifted_draw(u_clean, ok_all, idx_slices, shifts_frac, out_clean, None)
        _accumulate_shifted_draw(u_poison, ok_all, idx_slices, shifts_frac, out_poison, None)
        np.testing.assert_array_equal(out_poison[valid_m], out_clean[valid_m])

    def test_single_valid_coi_sample_circular_shift_is_identity(self) -> None:
        """At n_v == 1 valid COI sample, circular_shift must yield the identity draw."""
        rng = np.random.default_rng(808)
        fs = 250.0
        # Kernel half-width at 10 Hz, n_cycles=6, fs=250 is 96 -> n_times=193 leaves idx 96.
        x = rng.normal(size=(16, 193))
        res = inter_trial_phase_coherence(
            x,
            fs,
            np.array([10.0]),
            n_cycles=6.0,
            null_method="circular_shift",
            n_surrogates=39,
            exclude_coi=True,
            rng=12,
            signal_class="lfp",
        )
        valid_idx = np.flatnonzero(res.coi_mask[0])
        assert valid_idx.tolist() == [96]
        assert res.p_values[0, 96] == pytest.approx(1.0)
        assert res.p_global == pytest.approx(1.0)
        assert res.surrogate_itpc_mean[0, 96] == pytest.approx(
            res.itpc[0, 96], rel=1e-12
        )

    def test_partial_duration_silent_trials_varying_k_draw(self) -> None:
        """2 full-length + 14 half-window phase-locked trials exercise varying k_draw."""
        fs = 250.0
        t = np.arange(500) / fs
        sig = np.zeros((16, t.size), dtype=np.float64)
        tone = np.cos(2.0 * np.pi * 20.0 * t)
        sig[:2] = tone
        sig[2:, : t.size // 2] = tone[: t.size // 2]
        res = inter_trial_phase_coherence(
            sig,
            fs,
            np.array([20.0]),
            n_cycles=5.0,
            null_method="circular_shift",
            n_surrogates=39,
            exclude_coi=True,
            rng=5,
            signal_class="lfp",
        )
        assert not res.is_degenerate
        assert res.diagnostics["surrogate_stat"] == "rayleigh_z"
        assert res.diagnostics["n_valid_surrogates"] == 39
        assert res.diagnostics["min_finite_surrogate_draws"] >= 1
        assert res.p_global is not None and res.p_global <= 0.10


class TestITPCValidation:
    @pytest.mark.parametrize(
        "bad",
        [
            np.ones(100),
            np.ones((1, 100)),
            np.ones((4, 3)),
            np.full((4, 50), np.nan),
            np.full((4, 50), np.inf),
            np.ones((4, 50), dtype=bool),
            np.ones((4, 50), dtype=np.complex128),
            np.ma.masked_array(
                np.ones((4, 50)), mask=np.eye(4, 50, dtype=bool)
            ),
            "bad",
        ],
    )
    def test_bad_data_raises(self, bad) -> None:
        with pytest.raises(ValueError):
            inter_trial_phase_coherence(
                bad,
                250.0,
                np.array([10.0]),
                null_method="phase_randomize",
                n_surrogates=0,
                signal_class="lfp",
            )

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"null_method": "bogus", "n_surrogates": 0},
            {"null_method": "phase_randomize", "n_surrogates": -1},
            {"null_method": "phase_randomize", "n_surrogates": True},
            {"null_method": "phase_randomize", "n_surrogates": 0, "edge_trim_s": -0.1},
            {"null_method": "phase_randomize", "n_surrogates": 0, "edge_trim_s": 10.0},
            {"null_method": "phase_randomize", "n_surrogates": 0, "edge_trim_s": 1e308},
            {"null_method": "phase_randomize", "n_surrogates": 0, "exclude_coi": 1},
            {"null_method": "phase_randomize", "n_surrogates": 0, "coi_sigma": 0.0},
        ],
    )
    def test_bad_options_raise(self, kwargs) -> None:
        arr = np.ones((4, 100))
        with pytest.raises(ValueError):
            inter_trial_phase_coherence(
                arr, 250.0, np.array([10.0]), signal_class="lfp", **kwargs
            )

    def test_bad_fs_freqs_cycles_and_masked_params(self) -> None:
        arr = np.ones((4, 100))
        with pytest.raises(ValueError):
            inter_trial_phase_coherence(
                arr, 0.0, np.array([10.0]),
                null_method="phase_randomize", n_surrogates=0, signal_class="lfp",
            )
        with pytest.raises(ValueError):
            inter_trial_phase_coherence(
                arr, 250.0, np.array([130.0]),
                null_method="phase_randomize", n_surrogates=0, signal_class="lfp",
            )
        with pytest.raises(ValueError):
            inter_trial_phase_coherence(
                arr, 250.0, np.array([10.0]), n_cycles=0.0,
                null_method="phase_randomize", n_surrogates=0, signal_class="lfp",
            )
        with pytest.raises(ValueError):
            inter_trial_phase_coherence(
                arr, 250.0, np.ma.masked_array([10.0, 20.0], mask=[False, True]),
                null_method="phase_randomize", n_surrogates=0, signal_class="lfp",
            )

    def test_missing_required_and_bad_rng(self) -> None:
        arr = np.ones((4, 100))
        with pytest.raises(TypeError):
            inter_trial_phase_coherence(arr, 250.0, np.array([10.0]), n_surrogates=0)  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            inter_trial_phase_coherence(
                arr, 250.0, np.array([10.0]), null_method="phase_randomize"
            )  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            inter_trial_phase_coherence(
                arr,
                250.0,
                np.array([10.0]),
                null_method="phase_randomize",
                n_surrogates=0,
                rng=1.5,  # type: ignore[arg-type]
            )
