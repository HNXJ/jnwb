"""Tests for covariate and band-power trial stratification (jnwb.spectral._stratify)."""

from __future__ import annotations

import numpy as np
import pytest

import jnwb


class TestMatchTrialsByCovariates:
    def test_exact_1d_matching_and_order_independence(self):
        a = np.array([0.0, 1.0, 2.0, 10.0])
        b = np.array([2.05, 0.02, 1.01, -5.0])
        res = jnwb.match_trials_by_covariates(a, b, max_distance=0.2, standardize=False)
        assert res["n_matched"] == 3
        assert res["indices_a"].tolist() == [0, 1, 2]
        assert res["indices_b"].tolist() == [1, 2, 0]
        assert np.all(res["distances"] <= 0.2)
        assert np.all(np.abs(res["smd_after"]) < np.abs(res["smd_before"]))

        # Shuffling B must produce the exact same matched values
        perm = np.array([3, 0, 2, 1])
        res_perm = jnwb.match_trials_by_covariates(a, b[perm], max_distance=0.2, standardize=False)
        assert res_perm["n_matched"] == res["n_matched"]
        np.testing.assert_allclose(b[res["indices_b"]], b[perm][res_perm["indices_b"]])

    def test_2d_chebyshev_vs_euclidean_and_zero_matches(self):
        a = np.array([[0.0, 0.0], [1.0, 1.0]])
        b = np.array([[0.4, 0.4], [5.0, 5.0]])
        # Chebyshev distance is 0.4 <= 0.45, Euclidean is sqrt(0.32) ~ 0.566 > 0.45
        r_cheb = jnwb.match_trials_by_covariates(a, b, max_distance=0.45, standardize=False, metric="chebyshev")
        r_euc = jnwb.match_trials_by_covariates(a, b, max_distance=0.45, standardize=False, metric="euclidean")
        assert r_cheb["n_matched"] == 1
        assert r_euc["n_matched"] == 0
        assert np.all(np.isnan(r_euc["smd_after"]))

    def test_constant_feature_and_invalid_inputs(self):
        a = np.ones((4, 2))
        b = np.ones((4, 2))
        res = jnwb.match_trials_by_covariates(a, b, max_distance=0.1, standardize=True)
        assert res["n_matched"] == 4
        np.testing.assert_allclose(res["distances"], 0.0)

        with pytest.raises(ValueError, match="NaN or Inf"):
            jnwb.match_trials_by_covariates(np.array([1.0, np.nan]), np.array([1.0, 2.0]))
        with pytest.raises(ValueError, match="same number of features"):
            jnwb.match_trials_by_covariates(np.ones((3, 2)), np.ones((3, 3)))
        with pytest.raises(ValueError, match="max_distance"):
            jnwb.match_trials_by_covariates(np.ones(3), np.ones(3), max_distance=0.0)
        with pytest.raises(ValueError, match="metric"):
            jnwb.match_trials_by_covariates(np.ones(3), np.ones(3), metric="manhattan")


class TestStratifyTrialsByPower:
    def test_noisy_ieeg_condition_power_confound_collapsed(self):
        """Identical true coupling chi=0.30 with differing theta & gamma power collapses after stratification."""
        rng = np.random.default_rng(707)
        fs = 1000.0
        n_trials = 36
        t = np.arange(2000) / fs

        def _make_cond(theta_amp_mu, gamma_amp_mu):
            trials = np.empty((n_trials, t.size), dtype=float)
            for k in range(n_trials):
                th_a = max(0.05, theta_amp_mu + 0.35 * rng.normal())
                ga_a = max(0.05, gamma_amp_mu + 0.30 * rng.normal())
                phi = 2.0 * np.pi * 7.0 * t + rng.uniform(0.0, 2.0 * np.pi)
                env = ga_a * ((1.0 - 0.30) * np.cos(phi) + 1.30) / 2.0
                trials[k] = env * np.sin(2.0 * np.pi * 65.0 * t) + th_a * np.sin(phi) + 0.6 * rng.normal(size=t.size)
            return trials

        c1 = _make_cond(0.25, 0.35)
        c2 = _make_cond(0.85, 0.90)

        mi_c1_raw = jnwb.phase_amplitude_coupling(c1, fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0).mi
        mi_c2_raw = jnwb.phase_amplitude_coupling(c2, fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0).mi
        ratio_raw = mi_c2_raw / mi_c1_raw

        strat = jnwb.stratify_trials_by_power(
            c1,
            c2,
            fs=fs,
            bands_hz={"theta": (4.0, 10.0), "gamma": (45.0, 85.0)},
            max_z_distance=0.45,
        )
        assert strat["n_matched"] >= 6
        assert np.all(np.abs(strat["smd_after"]) < np.abs(strat["smd_before"]))

        mi_c1_m = jnwb.phase_amplitude_coupling(
            c1[strat["indices_a"]], fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0
        ).mi
        mi_c2_m = jnwb.phase_amplitude_coupling(
            c2[strat["indices_b"]], fs, (4.0, 10.0), (45.0, 85.0), n_surrogates=0
        ).mi
        ratio_matched = mi_c2_m / mi_c1_m
        assert ratio_raw > 1.8
        assert abs(ratio_matched - 1.0) < abs(ratio_raw - 1.0)

    def test_3d_multichannel_and_bad_inputs(self):
        rng = np.random.default_rng(11)
        a = rng.normal(size=(8, 3, 500))
        b = rng.normal(size=(8, 3, 500))
        res = jnwb.stratify_trials_by_power(a, b, fs=500.0, bands_hz=(8.0, 20.0), max_z_distance=1.5)
        assert res["power_a"].shape == (8, 3)
        assert res["diagnostics"]["n_channels"] == 3
        assert res["n_matched"] >= 1

        with pytest.raises(ValueError, match="n_channels"):
            jnwb.stratify_trials_by_power(a, rng.normal(size=(8, 2, 500)), fs=500.0, bands_hz=(8.0, 20.0))
        with pytest.raises(ValueError, match="NaN or Inf"):
            bad = a.copy()
            bad[0, 0, 0] = np.nan
            jnwb.stratify_trials_by_power(bad, b, fs=500.0, bands_hz=(8.0, 20.0))
