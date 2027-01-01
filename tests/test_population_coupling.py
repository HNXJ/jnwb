"""Tests for jnwb.population_coupling (Okun et al., 2015)."""

from __future__ import annotations

import json
import numpy as np
import pytest

import jnwb
from jnwb import PopulationCouplingResult, population_coupling


class _FakeDF:
    columns = ()
    iloc = None


def _brute_force_stpr(arr_3d: np.ndarray, loo_centered: np.ndarray, n_half: int) -> np.ndarray:
    """Reference explicit-loop stPR across lags [-n_half, n_half]."""
    n_trials, n_units, n_bins = arr_3d.shape
    out = np.full((n_units, 2 * n_half + 1), np.nan, dtype=np.float64)
    for lag_idx, k in enumerate(range(-n_half, n_half + 1)):
        for i in range(n_units):
            num = 0.0
            den = 0.0
            for m in range(n_trials):
                for t in range(n_bins):
                    u = t + k
                    if 0 <= u < n_bins:
                        x = arr_3d[m, i, t]
                        num += x * loo_centered[m, i, u]
                        den += x
            if den > 0.0:
                out[i, lag_idx] = num / den
    return out


class TestAnalyticalOraclesAndInvariances:
    def test_exact_analytical_coupling_and_rate_invariance(self):
        """Exact closed-form stPR(0) = (N-1) * a * beta_i * var(z), invariant to unit i rate."""
        bin_ms = 10.0
        dt_s = bin_ms / 1000.0
        n_bins = 200
        t = np.arange(n_bins, dtype=np.float64)
        z = np.cos(2.0 * np.pi * t / 25.0)
        assert abs(float(np.mean(z))) < 1e-14
        var_z = float(np.mean(z * z))

        # 5 background units each with rate (40 + 20 * z) Hz; 3 target units with
        # different baseline rates (5, 50, 200 Hz) and known modulation betas.
        a = 20.0
        n_bg = 5
        bg = np.tile((40.0 + a * z) * dt_s, (n_bg, 1))
        betas = [0.6, 0.0, -0.4]
        base_rates = [5.0, 50.0, 200.0]
        targets = np.vstack([r0 * (1.0 + b * z) * dt_s for r0, b in zip(base_rates, betas)])

        # Evaluate each target against the identical background separately so its
        # exact leave-one-out population rate is purely n_bg * (40 + a * z).
        for idx, (b, r0) in enumerate(zip(betas, base_rates)):
            mat = np.vstack([targets[idx : idx + 1], bg])
            res = population_coupling(mat, bin_ms=bin_ms, sigma_ms=0.0, n_surrogates=0)
            expected = n_bg * a * b * var_z
            assert np.isclose(res.coupling[0], expected, rtol=1e-12, atol=1e-12)
            assert np.isclose(res.mean_rates_hz[0], r0, rtol=1e-12)

            # Multiplicative scaling of target unit 0 leaves stPR(0) invariant.
            for scale in (1e-6, 0.01, 37.5, 1e8):
                mat_scaled = mat.copy()
                mat_scaled[0] *= scale
                res_s = population_coupling(
                    mat_scaled, bin_ms=bin_ms, sigma_ms=0.0, n_surrogates=0
                )
                assert np.isclose(res_s.coupling[0], expected, rtol=1e-12, atol=1e-12)

    def test_exact_lag_recovery_positive_and_negative(self):
        """Positive lag means population peaks after trigger unit; negative means before."""
        bin_ms = 5.0
        n_bins = 120
        act = np.zeros((4, n_bins), dtype=np.float64)
        # Background units fire at t = 30, 60, 90 bins (150, 300, 450 ms)
        for u in (1, 2, 3):
            act[u, [30, 60, 90]] = 1.0
        # Unit 0 leads background by 4 bins (+20 ms): fires at 26, 56, 86
        act[0, [26, 56, 86]] = 1.0

        res_lead = population_coupling(
            act, bin_ms=bin_ms, sigma_ms=0.0, max_lag_ms=40.0, n_surrogates=0
        )
        assert res_lead.peak_lag_ms[0] == pytest.approx(20.0, abs=1e-12)
        assert res_lead.peak_coupling[0] > res_lead.coupling[0]

        # Unit 0 lags background by 3 bins (-15 ms): fires at 33, 63, 93
        act_lag = act.copy()
        act_lag[0] = 0.0
        act_lag[0, [33, 63, 93]] = 1.0
        res_lag = population_coupling(
            act_lag, bin_ms=bin_ms, sigma_ms=0.0, max_lag_ms=40.0, n_surrogates=0
        )
        assert res_lag.peak_lag_ms[0] == pytest.approx(-15.0, abs=1e-12)
        assert res_lag.peak_coupling[0] > res_lag.coupling[0]

    def test_brute_force_stpr_parity_3d_with_smoothing(self):
        """Vectorized multi-trial lag stPR matches explicit loop reference to 1e-12."""
        from jnwb._pop_coupling import _leave_one_out_sum, _smooth_rates_normalized

        rng = np.random.default_rng(7)
        act = rng.poisson(1.5, size=(4, 5, 30)).astype(np.float64)
        bin_ms = 4.0
        sigma_ms = 8.0
        res = population_coupling(
            act, bin_ms=bin_ms, sigma_ms=sigma_ms, max_lag_ms=20.0, n_surrogates=0
        )
        rates = act / (bin_ms / 1000.0)
        sm = _smooth_rates_normalized(rates, sigma_ms, bin_ms)
        loo = _leave_one_out_sum(sm, "test")
        loo_c = loo - np.mean(loo, axis=(0, 2), keepdims=True)
        ref = _brute_force_stpr(act, loo_c, n_half=5)
        assert np.allclose(res.stpr, ref, rtol=1e-12, atol=1e-11)
        assert np.allclose(res.coupling, ref[:, 5], rtol=1e-12, atol=1e-11)

    def test_2d_equals_single_trial_3d(self):
        rng = np.random.default_rng(11)
        act2 = rng.poisson(2.0, size=(6, 80)).astype(np.float64)
        res2 = population_coupling(
            act2, bin_ms=5.0, sigma_ms=10.0, max_lag_ms=25.0, n_surrogates=49, rng=123
        )
        res3 = population_coupling(
            act2[None, :, :],
            bin_ms=5.0,
            sigma_ms=10.0,
            max_lag_ms=25.0,
            n_surrogates=49,
            rng=123,
        )
        assert res2.n_trials == 1
        assert res3.n_trials == 1
        assert np.allclose(res2.stpr, res3.stpr, rtol=1e-13, atol=1e-13)
        assert np.allclose(res2.correlation, res3.correlation, rtol=1e-13, atol=1e-13)
        assert np.allclose(res2.p_values, res3.p_values, rtol=1e-13, atol=1e-13)
        assert np.allclose(res2.q_values, res3.q_values, rtol=1e-13, atol=1e-13)


class TestScientificControlsAndSurrogates:
    def test_chorister_vs_soloist_vs_anticoupled_separation(self):
        """Choristers, soloists, and anti-coupled neurons separate cleanly under circular_shift."""
        rng = np.random.default_rng(2025)
        bin_ms = 5.0
        dt_s = bin_ms / 1000.0
        n_bins = 4000
        # Smooth latent population fluctuation g(t) with realistic ~0.35 variance
        raw = rng.standard_normal(n_bins)
        k = np.exp(-0.5 * (np.arange(-12, 13) / 4.0) ** 2)
        k /= k.sum()
        g = np.convolve(raw, k, mode="same")
        g = np.clip(g / (float(np.std(g)) + 1e-12) * 0.65, -0.95, 0.95)

        # 8 choristers (beta=+0.85), 6 soloists (beta=0), 4 anti-coupled (beta=-0.75)
        betas = np.array([0.85] * 8 + [0.0] * 6 + [-0.75] * 4)
        lam = 25.0 * (1.0 + betas[:, None] * g[None, :]) * dt_s
        counts = rng.poisson(np.clip(lam, 0.0, None))

        res = population_coupling(
            counts,
            bin_ms=bin_ms,
            sigma_ms=12.0,
            n_surrogates=199,
            surrogate_method="circular_shift",
            rng=42,
        )
        chor = res.coupling[:8]
        solo = res.coupling[8:14]
        anti = res.coupling[14:]

        assert float(np.min(chor)) > float(np.max(solo))
        assert float(np.min(solo)) > float(np.max(anti))
        assert np.all(res.q_values[:8] < 0.05)
        assert np.all(res.p_positive[:8] < 0.05)
        assert np.all(res.q_values[14:] < 0.05)
        assert np.all(res.p_positive[14:] > 0.5)
        assert float(np.median(res.p_values[8:14])) > 0.1

    def test_shared_psth_negative_control_trial_shuffle_vs_circular_shift(self):
        """Shared stimulus-locked PSTH with zero noise correlation: circular_shift rejects,
        trial_shuffle absorbs evoked co-modulation into surrogate_mean and leaves excess ~ 0."""
        rng = np.random.default_rng(101)
        n_trials, n_units, n_bins = 30, 12, 80
        bin_ms = 5.0
        dt_s = bin_ms / 1000.0
        t = np.arange(n_bins, dtype=np.float64)
        psth = 10.0 + 45.0 * np.exp(-0.5 * ((t - 30.0) / 5.0) ** 2)
        counts = rng.poisson(psth[None, None, :] * dt_s, size=(n_trials, n_units, n_bins))

        res_cs = population_coupling(
            counts,
            bin_ms=bin_ms,
            sigma_ms=12.0,
            n_surrogates=199,
            surrogate_method="circular_shift",
            rng=7,
        )
        res_ts = population_coupling(
            counts,
            bin_ms=bin_ms,
            sigma_ms=12.0,
            n_surrogates=199,
            surrogate_method="trial_shuffle",
            rng=7,
        )
        assert np.all(res_cs.coupling > 5.0)
        assert int(np.sum(res_cs.q_values < 0.05)) >= 10

        # Trial shuffle absorbs the shared evoked PSTH into surrogate_mean
        assert np.allclose(res_ts.surrogate_mean, res_ts.coupling, rtol=0.25, atol=3.0)
        assert float(np.mean(np.abs(res_ts.excess_coupling))) < 0.25 * float(
            np.mean(res_ts.coupling)
        )
        assert int(np.sum(res_ts.q_values < 0.05)) <= 2

        # Now add genuine trial-to-trial gain fluctuations shared across all units
        trial_gain = rng.uniform(0.3, 1.9, size=(n_trials, 1, 1))
        counts_noise = rng.poisson(
            trial_gain * psth[None, None, :] * dt_s, size=(n_trials, n_units, n_bins)
        )
        res_ts_sig = population_coupling(
            counts_noise,
            bin_ms=bin_ms,
            sigma_ms=12.0,
            n_surrogates=199,
            surrogate_method="trial_shuffle",
            rng=7,
        )
        assert np.all(res_ts_sig.excess_coupling > 2.0)
        assert int(np.sum(res_ts_sig.q_values < 0.05)) >= 10

    def test_fixed_population_null_calibration_under_synchronous_background(self):
        """Independent target unit next to strongly synchronous background stays calibrated."""
        rng = np.random.default_rng(31415)
        bin_ms = 5.0
        dt_s = bin_ms / 1000.0
        n_bins = 400
        k = np.exp(-0.5 * (np.arange(-10, 11) / 3.0) ** 2)
        k /= k.sum()

        p_nulls = []
        for rep in range(30):
            # Strongly synchronous background (units 1..10)
            g_bg = np.convolve(rng.standard_normal(n_bins), k, mode="same")
            g_bg = g_bg / (np.max(np.abs(g_bg)) + 1e-12)
            # Independent autocorrelated rate for unit 0
            g_ind = np.convolve(rng.standard_normal(n_bins), k, mode="same")
            g_ind = g_ind / (np.max(np.abs(g_ind)) + 1e-12)

            lam = np.empty((11, n_bins), dtype=np.float64)
            lam[0] = 20.0 * (1.0 + 0.8 * g_ind) * dt_s
            lam[1:] = 20.0 * (1.0 + 0.9 * g_bg)[None, :] * dt_s
            counts = rng.poisson(np.clip(lam, 0.0, None))
            res = population_coupling(
                counts,
                bin_ms=bin_ms,
                sigma_ms=10.0,
                n_surrogates=99,
                surrogate_method="circular_shift",
                rng=rep + 1000,
            )
            p_nulls.append(float(res.p_values[0]))

        p_arr = np.asarray(p_nulls)
        fpr = float(np.mean(p_arr <= 0.05))
        assert fpr <= 0.15, f"Inflated FPR under synchronous background: {fpr:.3f}"
        assert 0.25 < float(np.mean(p_arr)) < 0.75

    def test_fft_circular_shift_matches_direct_roll(self):
        """FFT cross-correlation circular shift agrees with direct np.roll to 1e-11."""
        from jnwb._pop_coupling import _circular_shift_surrogates

        rng = np.random.default_rng(99)
        n_trials, n_units, n_bins = 3, 4, 37  # prime length
        w = rng.uniform(0.0, 1.0, size=(n_trials, n_units, n_bins))
        w /= np.sum(w, axis=(0, 2), keepdims=True)
        r = rng.standard_normal((n_trials, n_units, n_bins))
        active = np.ones(n_units, dtype=bool)

        n_surr = 12
        gen_fft = np.random.default_rng(555)
        surr_fft = _circular_shift_surrogates(w, r, active, n_surr, gen_fft)

        gen_dir = np.random.default_rng(555)
        shifts = gen_dir.integers(0, n_bins, size=(n_surr, n_trials, n_units))
        surr_dir = np.zeros((n_surr, n_units), dtype=np.float64)
        for b in range(n_surr):
            for m in range(n_trials):
                for i in range(n_units):
                    w_rot = np.roll(w[m, i], int(shifts[b, m, i]))
                    surr_dir[b, i] += float(np.dot(w_rot, r[m, i]))

        assert np.allclose(surr_fft, surr_dir, rtol=1e-11, atol=1e-11)


class TestNumericalEdgeCasesAndPrecision:
    def test_subtraction_free_loo_precision_with_outlier_unit(self):
        """A 1e16 outlier unit must not erase O(1) background units from its own LOO sum."""
        rng = np.random.default_rng(12)
        bg = rng.uniform(1.0, 5.0, size=(4, 60))
        u0_pattern = np.sum(bg, axis=0)
        act_normal = np.vstack([u0_pattern[None, :], bg])
        act_huge = act_normal.copy()
        act_huge[0] *= 1e16

        res_norm = population_coupling(act_normal, bin_ms=5.0, sigma_ms=10.0, n_surrogates=0)
        res_huge = population_coupling(act_huge, bin_ms=5.0, sigma_ms=10.0, n_surrogates=0)
        assert np.isclose(res_huge.coupling[0], res_norm.coupling[0], rtol=1e-12, atol=1e-12)
        assert np.isclose(res_huge.correlation[0], res_norm.correlation[0], rtol=1e-12)

    @pytest.mark.parametrize("scale", [1e-200, 1e200])
    def test_extreme_scale_safety(self, scale: float):
        """Inputs at 1e-200 and 1e200 preserve correlation, z-scores, and p/q values."""
        rng = np.random.default_rng(42)
        base = rng.uniform(0.1, 3.0, size=(4, 40))
        res_ref = population_coupling(
            base, bin_ms=10.0, sigma_ms=10.0, max_lag_ms=20.0, n_surrogates=19, rng=7
        )
        res_s = population_coupling(
            base * scale, bin_ms=10.0, sigma_ms=10.0, max_lag_ms=20.0, n_surrogates=19, rng=7
        )
        assert np.all(np.isfinite(res_s.coupling))
        assert np.all(np.isfinite(res_s.surrogate_std))
        assert np.all(np.isfinite(res_s.z_scores))
        assert np.allclose(res_s.coupling, res_ref.coupling * scale, rtol=1e-11)
        assert np.allclose(res_s.surrogate_mean, res_ref.surrogate_mean * scale, rtol=1e-11)
        assert np.allclose(res_s.surrogate_std, res_ref.surrogate_std * scale, rtol=1e-11)
        assert np.allclose(res_s.excess_coupling, res_ref.excess_coupling * scale, rtol=1e-11)
        assert np.allclose(res_s.z_scores, res_ref.z_scores, rtol=1e-11)
        assert np.allclose(res_s.correlation, res_ref.correlation, rtol=1e-11)
        assert np.allclose(res_s.p_values, res_ref.p_values, rtol=1e-12)
        assert np.allclose(res_s.p_positive, res_ref.p_positive, rtol=1e-12)
        assert np.allclose(res_s.q_values, res_ref.q_values, rtol=1e-12)

    def test_constant_population_non_dyadic_0_3_and_constant_unit_guards(self):
        """Non-dyadic constant LOO (0.3) and constant/identical-trial units stay exact."""
        rng = np.random.default_rng(19)
        # Case A: non-dyadic 0.3 constant LOO population
        act_03 = np.full((3, 40), 0.3, dtype=np.float64)
        act_03[0] = rng.uniform(0.1, 2.0, size=40)
        res_03 = population_coupling(
            act_03, bin_ms=1000.0, sigma_ms=12.0, max_lag_ms=2000.0, n_surrogates=29, rng=3
        )
        assert res_03.coupling[0] == 0.0
        assert np.isnan(res_03.correlation[0])
        assert np.isnan(res_03.z_scores[0])
        assert np.isnan(res_03.peak_lag_ms[0])
        assert res_03.p_values[0] == pytest.approx(1.0)
        assert res_03.p_positive[0] == pytest.approx(1.0)

        # Case B: constant unit 0 against varying background under circular_shift
        act_u0 = rng.uniform(0.5, 4.0, size=(4, 40))
        act_u0[0] = 1.0
        res_u0 = population_coupling(
            act_u0, bin_ms=5.0, sigma_ms=10.0, n_surrogates=29, rng=3
        )
        assert abs(res_u0.coupling[0]) < 1e-12
        assert np.isnan(res_u0.correlation[0])
        assert np.isnan(res_u0.z_scores[0])
        assert res_u0.p_values[0] == pytest.approx(1.0)
        assert res_u0.p_positive[0] == pytest.approx(1.0)

        # Case C: unit 0 identical across trials under trial_shuffle
        act_3d = rng.uniform(0.5, 4.0, size=(6, 4, 30))
        act_3d[:, 0, :] = np.linspace(0.5, 2.5, 30)[None, :]
        res_ts = population_coupling(
            act_3d,
            bin_ms=5.0,
            sigma_ms=10.0,
            n_surrogates=29,
            surrogate_method="trial_shuffle",
            rng=3,
        )
        assert np.isnan(res_ts.z_scores[0])
        assert res_ts.p_values[0] == pytest.approx(1.0)
        assert res_ts.p_positive[0] == pytest.approx(1.0)

    def test_extreme_sigma_bin_ms_and_overflow_guards(self):
        """Extreme finite sigma_ms, tiny sigma_ms, huge bin_ms, bin-0 outlier, and overflow."""
        import warnings

        rng = np.random.default_rng(23)
        act = rng.uniform(0.5, 3.0, size=(3, 20))

        # Infinite sigma_ms/bin_ms limit matches large finite sigma_ms uniform limit
        r_large = population_coupling(act, bin_ms=1.0, sigma_ms=1e308, n_surrogates=0)
        r_inf = population_coupling(act, bin_ms=0.1, sigma_ms=1e308, n_surrogates=0)
        assert np.allclose(r_large.coupling, 0.0, atol=1e-12)
        assert np.allclose(r_inf.coupling, 0.0, atol=1e-12)

        # Tiny sigma_ms emits no RuntimeWarning and matches unsmoothed
        r_zero = population_coupling(act, bin_ms=1.0, sigma_ms=0.0, n_surrogates=0)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            r_tiny = population_coupling(act, bin_ms=1.0, sigma_ms=1e-200, n_surrogates=0)
        assert not any(issubclass(w.category, RuntimeWarning) for w in caught)
        assert np.allclose(r_tiny.coupling, r_zero.coupling, rtol=1e-12)

        # Huge bin_ms with many bins does not overflow total_duration_s
        act_long = np.ones((2, 2000), dtype=np.float64)
        r_huge_bin = population_coupling(act_long, bin_ms=1e308, sigma_ms=0.0, n_surrogates=0)
        assert np.all(np.isfinite(r_huge_bin.mean_rates_hz))
        assert np.all(r_huge_bin.mean_rates_hz > 0.0)
        assert r_huge_bin.params["surrogate_scheme"] is None

        # Overflowing max_lag_ms and overflowing activity sums raise ValueError (not OverflowError)
        with pytest.raises(ValueError):
            population_coupling(
                act, bin_ms=1.0, max_lag_ms=1.7976931348623157e308, n_surrogates=0
            )
        with pytest.raises(ValueError):
            population_coupling(
                np.full((2, 20), 1e307), bin_ms=1000.0, sigma_ms=0.0, n_surrogates=0
            )

        # Bin-0 huge spike outlier does not corrupt quiet bins via baseline centering
        act_out = np.zeros((2, 20), dtype=np.float64)
        act_out[0, 0] = 1e15
        act_out[1, 10] = 1.0
        r_out = population_coupling(act_out, bin_ms=10.0, sigma_ms=1.0, n_surrogates=0)
        assert np.all(np.isfinite(r_out.coupling))

    def test_silent_unit_and_constant_population(self):
        rng = np.random.default_rng(8)
        act = rng.poisson(2.0, size=(4, 50)).astype(np.float64)
        act[2] = 0.0  # silent unit
        res = population_coupling(act, bin_ms=5.0, sigma_ms=10.0, max_lag_ms=10.0, n_surrogates=19)
        assert np.isnan(res.coupling[2])
        assert np.all(np.isnan(res.stpr[2]))
        assert np.isnan(res.peak_coupling[2])
        assert np.isnan(res.peak_lag_ms[2])
        assert np.isnan(res.correlation[2])
        assert np.isnan(res.p_values[2])
        assert np.isnan(res.q_values[2])
        assert np.all(np.isfinite(res.coupling[[0, 1, 3]]))
        assert np.all(np.isfinite(res.q_values[[0, 1, 3]]))

        # Constant population for unit 0: units 1, 2 are constant
        const_pop = np.ones((3, 40), dtype=np.float64) * 3.0
        const_pop[0] = rng.uniform(0.5, 4.0, size=40)
        res_c = population_coupling(const_pop, bin_ms=5.0, sigma_ms=12.0, n_surrogates=19)
        assert res_c.coupling[0] == pytest.approx(0.0, abs=1e-12)
        assert np.isnan(res_c.correlation[0])
        assert np.isnan(res_c.z_scores[0])
        assert res_c.p_values[0] == pytest.approx(1.0)

    def test_huge_sigma_and_short_recording(self):
        """Boundary-normalized smoothing stays exact on n_bins=2 and huge sigma_ms."""
        act = np.array([[1.0, 3.0], [2.0, 2.0]], dtype=np.float64)
        res = population_coupling(act, bin_ms=1.0, sigma_ms=1e6, max_lag_ms=1.0, n_surrogates=0)
        assert res.lags_ms.tolist() == [-1.0, 0.0, 1.0]
        assert res.coupling[0] == pytest.approx(0.0, abs=1e-12)
        assert np.isnan(res.correlation[0])

    def test_n_surrogates_one_and_sigma_none(self):
        rng = np.random.default_rng(5)
        act = rng.poisson(2.0, size=(3, 25)).astype(np.float64)
        res = population_coupling(act, bin_ms=10.0, sigma_ms=None, n_surrogates=1, rng=5)
        assert np.all(np.isnan(res.surrogate_std))
        assert np.all(np.isnan(res.z_scores))
        assert np.allclose(res.p_values, 1.0)
        assert np.all(np.isin(res.p_positive, [0.5, 1.0]))
        assert res.params["sigma_ms"] == 0.0

    def test_rng_reproducibility_and_serialization(self):
        rng = np.random.default_rng(3)
        act = rng.poisson(2.0, size=(4, 4, 30)).astype(np.float64)
        r1 = population_coupling(
            act, bin_ms=5.0, n_surrogates=19, surrogate_method="trial_shuffle", rng=None
        )
        r2 = population_coupling(
            act,
            bin_ms=5.0,
            n_surrogates=19,
            surrogate_method="trial_shuffle",
            rng=r1.seed_entropy,
        )
        assert isinstance(r1, PopulationCouplingResult)
        assert r1["n_units"] == 4
        assert r1.params["surrogate_scheme"] == "trial_shuffle"
        assert r1.params["surrogate_seed_entropy"] == r1.seed_entropy
        assert np.allclose(r1.p_values, r2.p_values)
        assert np.allclose(r1.surrogate_mean, r2.surrogate_mean)
        payload = json.dumps(r1.to_dict())
        assert '"surrogate_method": "trial_shuffle"' in payload


class TestInputValidation:
    @pytest.mark.parametrize(
        "bad_activity",
        [
            "not_an_array",
            {"a": [1, 2]},
            _FakeDF(),
            np.ma.masked_array([[1.0, 2.0], [3.0, 4.0]], mask=[[True, False], [False, False]]),
            np.array([[True, False], [False, True]]),
            np.array([[1 + 1j, 2.0], [3.0, 4.0]]),
            np.array([1.0, 2.0, 3.0]),  # 1-D
            np.ones((2, 2, 2, 2)),  # 4-D
            np.ones((1, 10)),  # n_units < 2
            np.ones((3, 1)),  # n_bins < 2
            np.array([[1.0, -0.1], [2.0, 3.0]]),  # negative
            np.array([[1.0, np.nan], [2.0, 3.0]]),
            np.array([[1.0, np.inf], [2.0, 3.0]]),
            [[10**400, 1], [1, 2]],
        ],
    )
    def test_invalid_activity_rejected(self, bad_activity):
        with pytest.raises(ValueError):
            population_coupling(bad_activity, bin_ms=5.0, n_surrogates=0)

    def test_invalid_parameters_rejected(self):
        act = np.ones((3, 20), dtype=np.float64)
        with pytest.raises(TypeError):
            population_coupling(act, bin_ms=5.0)  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            population_coupling(act, n_surrogates=0)  # type: ignore[call-arg]
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=0.0, n_surrogates=0)
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=-5.0, n_surrogates=0)
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=True, n_surrogates=0)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, sigma_ms=-1.0, n_surrogates=0)
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, max_lag_ms=-1.0, n_surrogates=0)
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, max_lag_ms=100.0, n_surrogates=0)  # >= 20 bins
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, n_surrogates=-1)
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, n_surrogates=True)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, n_surrogates=0, surrogate_method="bogus")
        with pytest.raises(ValueError):
            population_coupling(act, bin_ms=5.0, n_surrogates=0, surrogate_method="trial_shuffle")
        with pytest.raises(ValueError):
            population_coupling(
                act[None, :, :], bin_ms=5.0, n_surrogates=5, surrogate_method="trial_shuffle"
            )
        with pytest.raises(TypeError):
            population_coupling(act, bin_ms=5.0, n_surrogates=0, rng=1.5)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            population_coupling(np.full((2, 10), 1e307), bin_ms=1.0, n_surrogates=0)
        assert hasattr(jnwb, "population_coupling")
        assert hasattr(jnwb, "PopulationCouplingResult")
