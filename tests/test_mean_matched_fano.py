"""Tests for :func:`jnwb.mean_matched_fano_factor` (Churchland et al., 2010)."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.stats import norm

import jnwb
from jnwb import MeanMatchedFanoResult, mean_matched_fano_factor


def _simulate_doubly_stochastic(
    rng: np.random.Generator,
    base_rates: np.ndarray,
    n_trials: int,
    gain_var: float,
) -> np.ndarray:
    """Generate (n_units, n_trials) counts with Var = mu + gain_var * mu^2."""
    if gain_var <= 0.0:
        lam = np.broadcast_to(base_rates[:, None], (base_rates.size, n_trials))
    else:
        shape = 1.0 / gain_var
        scale = gain_var
        gains = rng.gamma(shape=shape, scale=scale, size=(base_rates.size, n_trials))
        lam = base_rates[:, None] * gains
    return rng.poisson(lam).astype(np.float64)


class TestMeanMatchedFanoMath:
    def test_stationary_poisson_recovers_unit_fano(self) -> None:
        rng = np.random.default_rng(101)
        rates = np.linspace(1.0, 20.0, 40)
        counts = np.stack([rng.poisson(rates[:, None], size=(40, 80)) for _ in range(4)], axis=2)
        res = mean_matched_fano_factor(counts, n_resamples=30, n_bins=10, rng=7, signal_class="spikes")
        assert isinstance(res, MeanMatchedFanoResult)
        assert not res.is_degenerate
        np.testing.assert_allclose(res.fano_raw, 1.0, atol=0.18)
        np.testing.assert_allclose(res.fano_matched, 1.0, atol=0.18)
        assert res["n_matched_points"] == res.n_matched_points
        assert res.get("missing_key", "fallback") == "fallback"
        assert "fano_matched" in res
        d = res.to_dict()
        assert len(d["fano_matched"]) == 4
        assert res.params["exchangeability_scheme"] == "mean_matched_subsample"
        assert res.params["surrogate_seed_entropy"] == res.seed_entropy
        assert res.matched_fraction == pytest.approx(res.n_matched_points / res.n_total_points)
        assert int(np.sum(res.common_histogram)) == res.n_matched_points
        assert res.bin_edges.size == res.common_histogram.size + 1

    def test_overdispersed_and_quenching_with_rate_jump(self) -> None:
        """Doubly stochastic pre-onset (Fano > 1.5) -> Poisson post-onset (Fano ~ 1.0)
        while mean rate doubles."""
        rng = np.random.default_rng(202)
        n_units = 120
        n_trials = 120
        base_pre = rng.uniform(2.0, 12.0, size=n_units)
        base_post = base_pre * 2.0
        pre0 = _simulate_doubly_stochastic(rng, base_pre, n_trials, gain_var=0.25)
        pre1 = _simulate_doubly_stochastic(rng, base_pre, n_trials, gain_var=0.25)
        post0 = _simulate_doubly_stochastic(rng, base_post, n_trials, gain_var=0.0)
        post1 = _simulate_doubly_stochastic(rng, base_post, n_trials, gain_var=0.0)
        counts = np.stack([pre0, pre1, post0, post1], axis=2)

        res = mean_matched_fano_factor(
            counts, n_resamples=50, n_bins=None, bin_width=1.0, rng=19, signal_class="spikes"
        )
        assert not res.is_degenerate
        assert res.raw_mean_count[2] > 1.8 * res.raw_mean_count[0]
        assert np.ptp(res.matched_mean_count) < 0.35
        assert res.fano_matched[0] > 1.8
        assert res.fano_matched[1] > 1.8
        np.testing.assert_allclose(res.fano_matched[2:], 1.0, atol=0.18)
        assert res.fano_matched_ci_high[2] < res.fano_matched_ci_low[0]

    def test_constant_overdispersion_rate_step_null_control(self) -> None:
        """With constant gain_var=0.20 (Var = mu + 0.2*mu^2), doubling firing rate
        inflates raw Fano while mean-matched Fano remains flat across the rate step."""
        rng = np.random.default_rng(309)
        n_units = 160
        n_trials = 160
        base = rng.uniform(2.0, 12.0, size=n_units)
        pre = _simulate_doubly_stochastic(rng, base, n_trials, gain_var=0.20)
        post = _simulate_doubly_stochastic(rng, base * 2.0, n_trials, gain_var=0.20)
        counts = np.stack([pre, post], axis=2)

        res = mean_matched_fano_factor(
            counts, n_resamples=80, n_bins=None, bin_width=1.0, rng=11, signal_class="spikes"
        )
        assert not res.is_degenerate
        assert res.fano_raw[1] - res.fano_raw[0] > 0.6
        assert abs(res.fano_matched[1] - res.fano_matched[0]) < 0.35
        assert abs(res.matched_mean_count[1] - res.matched_mean_count[0]) < 0.35

    def test_pure_rate_step_poisson_null_no_spurious_quenching(self) -> None:
        rng = np.random.default_rng(303)
        n_units = 100
        n_trials = 100
        base = rng.uniform(2.0, 10.0, size=n_units)
        counts = np.stack(
            [
                rng.poisson(base[:, None], size=(n_units, n_trials)),
                rng.poisson((3.0 * base)[:, None], size=(n_units, n_trials)),
            ],
            axis=2,
        )
        res = mean_matched_fano_factor(
            counts, n_resamples=40, n_bins=None, bin_width=1.0, rng=5, signal_class="spikes"
        )
        assert not res.is_degenerate
        np.testing.assert_allclose(res.fano_matched, 1.0, atol=0.2)
        assert abs(res.matched_mean_count[1] - res.matched_mean_count[0]) < 0.35

    def test_multi_condition_unequal_trials_and_4d_parity(self) -> None:
        rng = np.random.default_rng(404)
        c0 = rng.poisson(4.0, size=(20, 30, 3)).astype(np.float64)
        c1 = rng.poisson(6.0, size=(20, 45, 3)).astype(np.float64)
        res_seq = mean_matched_fano_factor([c0, c1], n_resamples=15, n_bins=8, rng=3, signal_class="spikes")
        assert res_seq.n_conditions == 2
        assert res_seq.n_total_points == 40
        assert not res_seq.is_degenerate
        np.testing.assert_allclose(res_seq.fano_matched, 1.0, atol=0.25)

        c0_eq, c1_eq = c0[:, :25, :], c1[:, :25, :]
        arr_4d = np.stack([c0_eq, c1_eq], axis=0)
        r_seq_eq = mean_matched_fano_factor(
            [c0_eq, c1_eq], n_resamples=15, n_bins=8, weighted=False, rng=3, signal_class="spikes"
        )
        r_4d = mean_matched_fano_factor(
            arr_4d, n_resamples=15, n_bins=8, weighted=False, rng=3, signal_class="spikes"
        )
        np.testing.assert_array_equal(r_seq_eq.fano_raw, r_4d.fano_raw)
        np.testing.assert_array_equal(r_seq_eq.fano_matched, r_4d.fano_matched)

    def test_weighted_vs_unweighted_exact_oracle_with_se_and_ci(self) -> None:
        # 4 trials [m-a, m+a, m-a, m+a] -> mean = m, ddof=1 var = (4/3) * a^2.
        mus = np.array([10.0, 20.0, 40.0])
        slopes_true = np.array([1.0, 1.0, 2.0])
        vars_target = slopes_true * mus
        counts_2d = np.zeros((3, 4, 1), dtype=np.float64)
        for i, (m, vt) in enumerate(zip(mus, vars_target, strict=True)):
            a = np.sqrt(3.0 * vt / 4.0)
            counts_2d[i, :, 0] = [m - a, m + a, m - a, m + a]

        r_ols = mean_matched_fano_factor(
            counts_2d, n_resamples=5, n_bins=10, weighted=False, min_matched_points=1,
            ci_level=0.90, rng=1, signal_class="spikes",
        )
        r_w = mean_matched_fano_factor(
            counts_2d, n_resamples=5, n_bins=10, weighted=True, min_matched_points=1,
            eps=0.01, ci_level=0.90, rng=1, signal_class="spikes",
        )
        z90 = float(norm.isf(0.05))
        # OLS oracle
        expected_ols = float(np.sum(mus * vars_target) / np.sum(mus ** 2))
        rss_ols = float(np.sum((vars_target - expected_ols * mus) ** 2))
        se_ols = float(np.sqrt((rss_ols / 2.0) / np.sum(mus ** 2)))
        np.testing.assert_allclose(r_ols.fano_raw[0], expected_ols, rtol=1e-12)
        np.testing.assert_allclose(r_ols.fano_raw_se[0], se_ols, rtol=1e-12)
        np.testing.assert_allclose(r_ols.fano_raw_ci_low[0], expected_ols - z90 * se_ols, rtol=1e-12)
        np.testing.assert_allclose(r_ols.fano_raw_ci_high[0], expected_ols + z90 * se_ols, rtol=1e-12)
        np.testing.assert_allclose(r_ols.raw_ratio_mean[0], float(np.mean(slopes_true)), rtol=1e-12)
        np.testing.assert_allclose(r_ols.raw_ratio_median[0], 1.0, rtol=1e-12)
        # Weighted oracle
        w = 1.0 / (mus + 0.01) ** 2
        expected_w = float(np.sum(w * mus * vars_target) / np.sum(w * mus ** 2))
        rss_w = float(np.sum(w * (vars_target - expected_w * mus) ** 2))
        se_w = float(np.sqrt((rss_w / 2.0) / np.sum(w * mus ** 2)))
        np.testing.assert_allclose(r_w.fano_raw[0], expected_w, rtol=1e-12)
        np.testing.assert_allclose(r_w.fano_raw_se[0], se_w, rtol=1e-12)
        assert r_ols.fano_raw[0] > r_w.fano_raw[0]
        # Single time bin -> g_b == pool.size, deterministic across resamples.
        np.testing.assert_allclose(r_w.fano_matched[0], expected_w, rtol=1e-12)
        np.testing.assert_allclose(r_w.fano_matched_resample_sd[0], 0.0, atol=1e-15)
        np.testing.assert_allclose(r_w.fano_matched_ci_low[0], expected_w - z90 * se_w, rtol=1e-12)
        np.testing.assert_allclose(r_w.fano_matched_ci_high[0], expected_w + z90 * se_w, rtol=1e-12)

    def test_zero_mean_units_do_not_inflate_df_or_collapse_ci(self) -> None:
        # 1 active unit + 3 silent units: n_pos == 1 -> SE/CI must be NaN, never 0.
        counts = np.zeros((4, 4, 1), dtype=np.float64)
        counts[0, :, 0] = [2.0, 8.0, 2.0, 8.0]  # mean=5.0, var=12.0 -> slope=2.4
        res = mean_matched_fano_factor(
            counts, n_resamples=3, n_bins=5, min_matched_points=1, rng=0, signal_class="spikes"
        )
        np.testing.assert_allclose(res.fano_raw[0], 2.4 * 5.0 / (5.0), rtol=1e-12)
        assert np.isnan(res.fano_raw_se[0])
        assert np.isnan(res.fano_raw_ci_low[0])
        assert np.isnan(res.fano_raw_ci_high[0])
        assert np.isnan(res.fano_matched_ci_low[0])

    def test_n_resamples_one_and_zero_bins_and_disjoint(self) -> None:
        rng = np.random.default_rng(505)
        counts = rng.poisson(5.0, size=(20, 25, 2)).astype(np.float64)
        r1 = mean_matched_fano_factor(counts, n_resamples=1, n_bins=6, rng=0, signal_class="spikes")
        assert np.all(np.isfinite(r1.fano_matched))
        assert np.all(np.isnan(r1.fano_matched_resample_sd))
        assert np.all(np.isnan(r1.fano_matched_ci_low))
        assert np.all(np.isnan(r1.fano_matched_ci_high))

        # All-zero time bin beside active bin returns NaN, never 0 or 1.
        c_z = np.zeros((10, 20, 2), dtype=np.float64)
        c_z[:, :, 1] = rng.poisson(5.0, size=(10, 20))
        res_z = mean_matched_fano_factor(c_z, n_resamples=10, n_bins=10, rng=0, signal_class="spikes")
        assert np.isnan(res_z.fano_raw[0])
        assert np.isfinite(res_z.fano_raw[1])
        assert res_z.is_degenerate
        assert res_z.diagnostics["degenerate_mean_match"] is True

        # Completely all-zero array preserves explicit bin_width
        res_allz = mean_matched_fano_factor(
            np.zeros((6, 10, 3)), n_resamples=5, n_bins=None, bin_width=0.5, rng=0, signal_class="spikes"
        )
        assert res_allz.is_degenerate
        assert np.all(np.isnan(res_allz.fano_raw))
        assert np.all(np.isnan(res_allz.fano_matched))
        np.testing.assert_array_equal(res_allz.bin_edges, np.array([0.0, 0.5]))
        assert res_allz.diagnostics["reason"] == "all_zero_counts"

        # Non-overlapping rate distributions
        disjoint = np.zeros((20, 40, 2), dtype=np.float64)
        disjoint[:, :, 0] = rng.poisson(1.0, size=(20, 40))
        disjoint[:, :, 1] = rng.poisson(50.0, size=(20, 40))
        res_dis = mean_matched_fano_factor(
            disjoint, n_resamples=10, n_bins=None, bin_width=1.0,
            min_matched_points=5, rng=0, signal_class="spikes",
        )
        assert res_dis.is_degenerate
        assert res_dis.diagnostics["reason"] == "insufficient_overlap"
        assert np.all(np.isnan(res_dis.fano_matched))
        assert np.all(np.isfinite(res_dis.fano_raw))

    def test_extreme_and_mixed_scales_exact(self) -> None:
        from jnwb._mean_matched_fano import _zero_intercept_slope

        # Direct P1-1 witnesses above sqrt(DBL_MAX) ~ 1.34e154: neither point is dropped.
        s1, _ = _zero_intercept_slope(
            np.array([1.0, 1e155]), np.array([1.0, 2e155]), weighted=True, eps=0.01
        )
        xw0 = 1.0 / 1.01
        yw0 = 1.0 / 1.01
        exp1 = (xw0 * yw0 + 1.0 * 2.0) / (xw0 * xw0 + 1.0)
        np.testing.assert_allclose(s1, exp1, rtol=1e-12)

        s2, _ = _zero_intercept_slope(
            np.array([1e154, 2e154]), np.array([1e154, 4e154]), weighted=True, eps=0.01
        )
        np.testing.assert_allclose(s2, 1.5, rtol=1e-12)

        s3, _ = _zero_intercept_slope(
            np.array([0.0, 1e155]), np.array([0.0, 1e155]), weighted=True, eps=0.01
        )
        np.testing.assert_allclose(s3, 1.0, rtol=1e-12)

        # End-to-end above sqrt(DBL_MAX) with representable variance (d=1e145 -> var=1.33e290).
        c_hi = np.zeros((2, 4, 1), dtype=np.float64)
        c_hi[0, :, 0] = [0.5, 1.5, 0.5, 1.5]
        c_hi[1, :, 0] = [1e155 - 1e145, 1e155 + 1e145, 1e155 - 1e145, 1e155 + 1e145]
        r_hi = mean_matched_fano_factor(
            c_hi, n_resamples=3, n_bins=2, min_matched_points=1, rng=0, signal_class="generic"
        )
        assert np.isfinite(r_hi.fano_raw[0])
        assert r_hi.fano_raw[0] > 1e134

        # Mixed scale: 1e170 constant row beside ordinary [0, 10] row must NOT underflow var=50 to 0.
        c_mix = np.zeros((2, 2, 1), dtype=np.float64)
        c_mix[0, :, 0] = [1e170, 1e170]
        c_mix[1, :, 0] = [0.0, 10.0]
        r_mix = mean_matched_fano_factor(
            c_mix, n_resamples=3, n_bins=2, min_matched_points=1, rng=0, signal_class="generic"
        )
        np.testing.assert_allclose(r_mix.raw_ratio_mean[0], 5.0, rtol=1e-12)

        # Mixed extreme sub-unit scale: 1e150 constant beside [1e-150, 2e-150] (var = 0.5e-300).
        c_sub = np.zeros((2, 2, 1), dtype=np.float64)
        c_sub[0, :, 0] = [1e150, 1e150]
        c_sub[1, :, 0] = [1e-150, 2e-150]
        r_sub = mean_matched_fano_factor(
            c_sub, n_resamples=3, n_bins=2, min_matched_points=1, rng=0, signal_class="generic"
        )
        np.testing.assert_allclose(r_sub.raw_ratio_mean[0], 0.5 * (0.5e-300 / 1.5e-150), rtol=1e-10)

        # Near-upper ci_level must not cancel to NaN/inf incorrectly.
        rng = np.random.default_rng(708)
        arr = rng.poisson(5.0, size=(20, 20, 2)).astype(np.float64)
        r_ci = mean_matched_fano_factor(
            arr, n_resamples=10, n_bins=5, ci_level=1.0 - 1e-16, rng=0, signal_class="spikes"
        )
        assert np.all(np.isfinite(r_ci.fano_raw_ci_high))

    def test_rng_determinism_generator_none_and_module_attribution(self) -> None:
        rng = np.random.default_rng(606)
        counts = rng.poisson(5.0, size=(30, 30, 3)).astype(np.float64)
        r1 = mean_matched_fano_factor(counts, n_resamples=20, n_bins=10, rng=123, signal_class="spikes")
        r2 = mean_matched_fano_factor(counts, n_resamples=20, n_bins=10, rng=123, signal_class="spikes")
        r3 = mean_matched_fano_factor(
            counts, n_resamples=20, n_bins=10, rng=r1.seed_entropy, signal_class="spikes"
        )
        r_gen = mean_matched_fano_factor(
            counts, n_resamples=20, n_bins=10, rng=np.random.default_rng(123), signal_class="spikes"
        )
        r_none = mean_matched_fano_factor(counts, n_resamples=20, n_bins=10, rng=None, signal_class="spikes")
        np.testing.assert_array_equal(r1.fano_matched, r2.fano_matched)
        np.testing.assert_array_equal(r1.fano_matched, r3.fano_matched)
        assert np.all(np.isfinite(r_gen.fano_matched))
        assert np.all(np.isfinite(r_none.fano_matched))
        assert mean_matched_fano_factor.__module__ == "jnwb.spiking"
        assert MeanMatchedFanoResult.__module__ == "jnwb.spiking"
        assert jnwb.mean_matched_fano_factor is mean_matched_fano_factor


class TestMeanMatchedFanoValidation:
    @pytest.mark.parametrize("bad", [
        np.ones((4, 5)),
        np.ones((4, 1, 3)),
        np.ones((0, 5, 3)),
        np.ones((4, 5, 0)),
        np.ones((0, 4, 5, 2)),
        -np.ones((4, 5, 3)),
        np.full((4, 5, 3), np.nan),
        np.full((4, 5, 3), np.inf),
        np.ones((4, 5, 3), dtype=bool),
        np.ones((4, 5, 3), dtype=np.complex128),
        np.ma.masked_array(np.ones((4, 5, 3))),
        [[np.ma.masked_array([1.0, 2.0], mask=[True, False])]],
        np.empty((2, 2, 2), dtype=object),
        "bad",
        b"bad",
        {"a": 1},
        {1, 2},
        [],
    ])
    def test_bad_counts_raise(self, bad) -> None:
        with pytest.raises(ValueError):
            mean_matched_fano_factor(bad, n_resamples=5, n_bins=10, rng=0, signal_class="spikes")

    def test_mismatched_condition_times_raises(self) -> None:
        c0 = np.ones((4, 5, 3))
        c1 = np.ones((4, 5, 4))
        with pytest.raises(ValueError, match="n_times"):
            mean_matched_fano_factor([c0, c1], n_resamples=5, n_bins=10, rng=0, signal_class="spikes")

    @pytest.mark.parametrize("kwargs", [
        {"n_resamples": 0, "n_bins": 10},
        {"n_resamples": -1, "n_bins": 10},
        {"n_resamples": 1.5, "n_bins": 10},
        {"n_resamples": True, "n_bins": 10},
        {"n_resamples": np.bool_(True), "n_bins": 10},
        {"n_resamples": 5, "n_bins": None},
        {"n_resamples": 5, "bin_width": 1.0, "n_bins": 10},
        {"n_resamples": 5, "n_bins": None, "bin_width": 0.0},
        {"n_resamples": 5, "n_bins": None, "bin_width": -1.0},
        {"n_resamples": 5, "n_bins": None, "bin_width": True},
        {"n_resamples": 5, "n_bins": None, "bin_width": float("nan")},
        {"n_resamples": 5, "n_bins": 1},
        {"n_resamples": 5, "n_bins": 10.0},
        {"n_resamples": 5, "n_bins": True},
        {"n_resamples": 5, "n_bins": 10, "weighted": 1},
        {"n_resamples": 5, "n_bins": 10, "weighted": np.bool_(True)},
        {"n_resamples": 5, "n_bins": 10, "ci_level": 1.0},
        {"n_resamples": 5, "n_bins": 10, "ci_level": 0.0},
        {"n_resamples": 5, "n_bins": 10, "ci_level": float("nan")},
        {"n_resamples": 5, "n_bins": 10, "min_matched_points": 0},
        {"n_resamples": 5, "n_bins": 10, "min_matched_points": True},
        {"n_resamples": 5, "n_bins": 10, "eps": 0.0},
        {"n_resamples": 5, "n_bins": 10, "eps": -0.1},
        {"n_resamples": 5, "n_bins": 10, "eps": True},
    ])
    def test_bad_hyperparams_raise(self, kwargs) -> None:
        arr = np.ones((4, 5, 2))
        with pytest.raises(ValueError):
            mean_matched_fano_factor(arr, rng=0, signal_class="spikes", **kwargs)

    def test_missing_required_and_bad_rng(self) -> None:
        arr = np.ones((4, 5, 2))
        with pytest.raises(TypeError):
            mean_matched_fano_factor(arr, n_bins=10, signal_class="spikes")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            mean_matched_fano_factor(arr, n_resamples=5, signal_class="spikes")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            mean_matched_fano_factor(arr, n_resamples=5, n_bins=10, rng=1.5, signal_class="spikes")  # type: ignore[arg-type]

    def test_too_many_bins_raises(self) -> None:
        arr = np.full((6, 4, 2), 1000.0, dtype=np.float64)
        with pytest.raises(ValueError, match="too many bins"):
            mean_matched_fano_factor(arr, n_resamples=3, n_bins=None, bin_width=1e-4, rng=0, signal_class="spikes")
