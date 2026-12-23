"""Unit tests for jnwb.onset_fitting -- causal PSTH smoothing + causality-bounded exponential
onset-latency fit. They include the synthetic self-tests the module once ran under
`if __name__ == "__main__"`, converted to pytest so they run under the standard suite.
"""
from __future__ import annotations

import numpy as np
import pytest

from jnwb.onset_fitting import (DEFAULT_TAU_MS, causal_exp_smooth, fit_exponential_onset,
                                onset_model)

#: The module self-test's recovery grid, (t0, tau, amplitude, baseline, n_trials), in its order.
#: The last case is a broad rise (tau 120 ms), where t0 and tau trade off most.
SELF_TEST_CASES = [
    (50.0, 20.0, 30.0, 5.0, 60),
    (150.0, 40.0, 15.0, 8.0, 40),
    (40.0, 15.0, 50.0, 3.0, 80),
    (300.0, 60.0, 10.0, 6.0, 30),
    (45.0, 120.0, 12.0, 4.0, 60),
]


@pytest.fixture(scope="module")
def self_test_fits():
    """The five fits as the removed self-test made them: one Generator(0) drawn in case order."""
    rng = np.random.default_rng(0)
    bin_ms = 5.0
    t_ms = np.arange(-100.0, 600.0, bin_ms)[:-1] + bin_ms / 2.0
    fits = []
    for t0, tau, amp, base, n_trials in SELF_TEST_CASES:
        true_rate = np.clip(onset_model(t_ms, t0, tau, amp, base), 0.0, None)
        counts = rng.poisson(true_rate * (bin_ms / 1000.0) * n_trials)
        noisy_rate = counts / (n_trials * (bin_ms / 1000.0))
        smoothed = causal_exp_smooth(noisy_rate, bin_ms, tau_ms=30.0)
        fits.append(fit_exponential_onset(t_ms, smoothed, t0_bounds_ms=(0.0, 600.0),
                                          baseline_window_ms=(-100.0, 0.0)))
    return fits


@pytest.mark.parametrize("index", range(len(SELF_TEST_CASES)),
                         ids=[f"t0={c[0]:g},tau={c[1]:g}" for c in SELF_TEST_CASES])
def test_the_self_test_grid_recovers_each_onset(self_test_fits, index):
    """Within two smoothing constants of the true onset, the self-test's own bound: the causal
    smoother delays a step by about tau, so exact recovery is not the bar."""
    fit = self_test_fits[index]
    assert abs(fit["t0"] - SELF_TEST_CASES[index][0]) < 2 * DEFAULT_TAU_MS


class TestCausalExpSmooth:
    def test_output_shape_matches_input(self):
        rate = np.random.default_rng(0).normal(10, 1, size=100)
        smoothed = causal_exp_smooth(rate, bin_ms=5.0)
        assert smoothed.shape == rate.shape

    def test_constant_input_converges_to_constant(self):
        # Edge-value-padded causal convolution preserves constant baseline across all bins,
        # eliminating startup ramp-up depression.
        rate = np.full(50, 7.0)
        smoothed = causal_exp_smooth(rate, bin_ms=5.0, tau_ms=30.0)
        assert np.allclose(smoothed, 7.0, atol=1e-12)

    def test_constant_baseline_preserved_at_startup(self):
        """Edge padding ensures constant baseline rate is preserved without startup ramp-up."""
        rate = np.full(100, 25.0)
        smoothed = causal_exp_smooth(rate, bin_ms=5.0, tau_ms=30.0)
        assert np.allclose(smoothed, 25.0, atol=1e-12)
        assert smoothed[0] == pytest.approx(25.0, abs=1e-12)

    def test_empty_rate_returns_empty(self):
        smoothed = causal_exp_smooth(np.array([]), bin_ms=5.0)
        assert smoothed.size == 0

    def test_step_response_is_causal_not_acausal(self):
        # A step at index 50 must not visibly affect the smoothed trace before index 50
        # (a causal/forward-only kernel cannot leak future information backward).
        rate = np.zeros(100)
        rate[50:] = 10.0
        smoothed = causal_exp_smooth(rate, bin_ms=5.0, tau_ms=15.0)
        assert np.allclose(smoothed[:50], 0.0, atol=1e-9)
        assert smoothed[50] > 0.0

    @pytest.mark.parametrize("tau_ms", [0, -5.0, np.nan, np.inf])
    def test_a_tau_that_is_not_finite_and_positive_is_refused_by_name(self, tau_ms):
        # tau_ms=0 divided by zero and returned ten NaN with only a RuntimeWarning.
        with pytest.raises(ValueError, match="causal_exp_smooth: tau_ms must be a finite positive"):
            causal_exp_smooth(np.ones(10), 1.0, tau_ms=tau_ms)

    @pytest.mark.parametrize("bin_ms", [0, -5.0, np.nan, np.inf])
    def test_a_bin_ms_that_is_not_finite_and_positive_is_refused_by_name(self, bin_ms):
        # bin_ms=0 raised a bare ZeroDivisionError and a negative bin_ms silently
        # returned the input unchanged.
        with pytest.raises(ValueError, match="causal_exp_smooth: bin_ms must be a finite positive"):
            causal_exp_smooth(np.ones(10), bin_ms, tau_ms=30.0)

    @pytest.mark.parametrize("shape", [(5, 2), (5, 1), (0, 3)])
    def test_a_two_dimensional_rate_is_refused_by_name(self, shape):
        assert np.ones(shape).ndim == 2, "fixture must be two-dimensional"
        with pytest.raises(ValueError, match="causal_exp_smooth: rate must be one-dimensional"):
            causal_exp_smooth(np.ones(shape), 5.0)


class TestOnsetModel:
    def test_flat_before_t0(self):
        t = np.linspace(0, 100, 50)
        out = onset_model(t, t0=50.0, tau=10.0, amplitude=20.0, baseline=5.0)
        assert np.allclose(out[t < 50.0], 5.0)

    def test_approaches_baseline_plus_amplitude_for_large_t(self):
        t = np.array([1000.0])  # far past t0, many tau's out
        out = onset_model(t, t0=0.0, tau=10.0, amplitude=20.0, baseline=5.0)
        assert np.isclose(out[0], 25.0, atol=1e-6)


class TestFitExponentialOnset:
    def _synthetic_psth(self, t0_true, tau_true, amp_true, baseline_true, n_trials, seed=0):
        rng = np.random.default_rng(seed)
        bin_ms = 5.0
        t_edges = np.arange(-100.0, 600.0, bin_ms)
        t_ms = t_edges[:-1] + bin_ms / 2.0
        true_rate = np.clip(onset_model(t_ms, t0_true, tau_true, amp_true, baseline_true), 0.0, None)
        lam = true_rate * (bin_ms / 1000.0) * n_trials
        counts = rng.poisson(lam)
        noisy_rate = counts / (n_trials * (bin_ms / 1000.0))
        smoothed = causal_exp_smooth(noisy_rate, bin_ms, tau_ms=30.0)
        return t_ms, smoothed

    def test_recovers_known_onset_within_tolerance(self):
        """The tolerance is tied to this construction at this seed.

        `2 * DEFAULT_TAU_MS` is 60 ms, wider than the 50 ms onset being recovered, so a
        fit that reported onset at 0 ms or at 109 ms passed a test named for recovery.
        The error here is 3.57 ms. The bound is not a general one: over 40 seeds this
        construction has p95 20.7 ms and max 29.3 ms, so a fixed 15 ms bound would fail
        6 of them. Reseed this test and the bound has to be re-measured.
        """
        t_ms, rate = self._synthetic_psth(50.0, 20.0, 30.0, 5.0, n_trials=60, seed=0)
        fit = fit_exponential_onset(t_ms, rate, t0_bounds_ms=(0.0, 600.0), baseline_window_ms=(-100.0, 0.0))
        assert fit["converged"]
        assert abs(fit["t0"] - 50.0) < 8.0

    def test_causality_bound_clamps_pre_window_onset(self):
        # True onset before the allowed window -- fit must not report a t0 outside bounds
        # even though the data would otherwise support an earlier onset.
        t_ms, rate = self._synthetic_psth(-50.0, 20.0, 30.0, 5.0, n_trials=60, seed=1)
        fit = fit_exponential_onset(t_ms, rate, t0_bounds_ms=(0.0, 600.0), baseline_window_ms=(-100.0, -20.0))
        assert fit["t0"] >= 0.0

    def test_rejects_too_few_time_points(self):
        with pytest.raises(ValueError, match="at least 4 time points"):
            fit_exponential_onset(np.array([0.0, 1.0, 2.0]), np.array([1.0, 2.0, 3.0]))

    def test_rejects_empty_t0_bounds(self):
        t = np.linspace(0, 100, 20)
        rate = np.linspace(1.0, 2.0, 20)   # a rise, so only the bounds can be refused
        with pytest.raises(ValueError, match=r"t0 bounds are empty: \[50.0, 50.0\]"):
            fit_exponential_onset(t, rate, t0_bounds=(50.0, 50.0))

    @pytest.mark.parametrize("value", [0.0, 0.1, 1e6])
    def test_a_flat_rate_is_refused_by_name(self, value):
        """A constant rate fitted the upper t0 bound with amplitude 1e-6 and r2 NaN,
        returned as an onset."""
        t = np.arange(0.0, 200.0, 5.0)
        with pytest.raises(ValueError, match=r"fit_exponential_onset: rate is constant"):
            fit_exponential_onset(t, np.full(t.size, value))

    @pytest.mark.parametrize("t, rate", [
        (np.arange(40.0), np.arange(40.0)[:, None]),
        (np.arange(40.0)[None, :], np.arange(40.0)),
        (np.arange(40.0), np.arange(39.0)),
    ], ids=["2-D rate", "2-D t_ms", "lengths differ"])
    def test_inputs_of_another_shape_are_refused_by_name(self, t, rate):
        with pytest.raises(ValueError, match=r"t_ms and rate must be 1-D and of one length"):
            fit_exponential_onset(t, rate)

    def test_a_window_ending_before_the_default_lower_bound_names_the_default(self):
        t = np.linspace(-200.0, -10.0, 50)
        rate = np.random.default_rng(0).normal(10.0, 1.0, size=50)
        with pytest.raises(ValueError, match="default lower bound of 0 ms"):
            fit_exponential_onset(t, rate)
        fit = fit_exponential_onset(t, rate, t0_bounds_ms=(None, None))
        assert -200.0 <= fit["t0"] <= -10.0

    def test_returns_expected_keys(self):
        t_ms, rate = self._synthetic_psth(45.0, 15.0, 50.0, 3.0, n_trials=80, seed=2)
        fit = fit_exponential_onset(t_ms, rate, t0_bounds_ms=(0.0, 600.0), baseline_window_ms=(-100.0, 0.0))
        assert set(fit.keys()) == {"t0", "tau", "amplitude", "baseline", "r2", "converged", "cost", "bound_status"}
        assert fit["bound_status"] is None

    def test_a_min_amplitude_above_a_small_rise_is_fitted_at_or_above_the_floor(self):
        """The first guess is the observed rise, below the floor, and scipy refused that guess."""
        t = np.arange(-100.0, 300.0, 5.0)
        rate = onset_model(t, 0.0, 20.0, 0.5, 10.0)   # a 0.5 rise, no noise
        assert rate.max() - 10.0 < 1.0, "fixture must rise by less than the floor"
        fit = fit_exponential_onset(t, rate, t0_bounds_ms=(0.0, 200.0), baseline_window_ms=(-100.0, 0.0),
                                    min_amplitude=1.0)
        assert fit["amplitude"] >= 1.0

    @pytest.mark.parametrize("kwargs, expected", [
        ({}, {"t0": 50.61677191434483, "tau": 18.708745689080992, "amplitude": 30.249044665136744,
              "baseline": 4.849864099102125, "r2": 0.9942184425037673}),
        ({"min_amplitude": 5.0}, {"t0": 50.61677182218822, "tau": 18.708745854152,
                                  "amplitude": 30.24904467263335, "baseline": 4.849864096458302,
                                  "r2": 0.9942184425037668}),
    ], ids=["default_floor", "floor_5"])
    def test_a_call_that_worked_before_gives_the_same_fit(self, kwargs, expected):
        """Pinned on the unmodified code: a guess already inside its bounds is not moved. The
        optimizer stops at its own tolerance, so Linux and Windows BLAS agree to about 3e-9
        relative (CI, 2026-10-19); the pin holds to 1e-7."""
        rng = np.random.default_rng(0)
        t = np.arange(-100.0, 600.0, 5.0)
        rate = onset_model(t, 50.0, 20.0, 30.0, 5.0) + rng.normal(0.0, 1.0, size=t.size)
        fit = fit_exponential_onset(t, rate, t0_bounds_ms=(0.0, 600.0), baseline_window_ms=(-100.0, 0.0),
                                    **kwargs)
        for key, value in expected.items():
            np.testing.assert_allclose(fit[key], value, rtol=1e-7)


class TestANoiseOnlyPSTH:
    """`bound_status` checks t0 alone, so a fit to a PSTH with no response usually reads
    None; what marks it is `tau` at an end of its bounds and `r2` near 0. The quickstart
    now plants a smooth exponential onset (t0=50 ms, tau=35 ms); the noise test below
    holds the pure-noise contract directly.
    """

    ONSETS = np.array([1.0, 3.0, 5.0, 7.0])
    TAU_BOUNDS = (1.0, 150.0)  # the default `tau_bounds_ms`

    def _fit(self, spike_times):
        from jnwb import raster_psth

        t_ms, rate, _ = raster_psth(spike_times, self.ONSETS, win_ms=(-100.0, 400.0), bin_ms=10.0)
        return fit_exponential_onset(t_ms, rate, t0_bounds_ms=(0.0, 250.0))

    def _tau_at_a_bound(self, fit):
        return min(abs(fit["tau"] - b) for b in self.TAU_BOUNDS) < 1e-2

    def test_the_quickstart_psth(self):
        """The page's own code blocks, run in order up to its onset fit, so the draw is the
        page's and not a retyped copy that can fall out of step with it."""
        import contextlib
        import io
        import re
        from pathlib import Path

        page = (Path(__file__).resolve().parents[1] / "docs" / "quickstart.md").read_text(
            encoding="utf-8")
        blocks = re.findall(r"```python\n(.*?)```", page, flags=re.S)
        upto = next(i for i, b in enumerate(blocks) if "fit_exponential_onset" in b)
        namespace: dict = {}
        with contextlib.redirect_stdout(io.StringIO()):
            for block in blocks[:upto + 1]:
                exec(compile(block, "docs/quickstart.md", "exec"), namespace)
        fit = namespace["onset_fit"]

        assert fit["bound_status"] is None
        assert not self._tau_at_a_bound(fit), fit["tau"]
        assert abs(fit["t0"] - 50.0) <= 25.0, fit["t0"]
        assert fit["r2"] > 0.5, fit["r2"]

    def test_noise_psths_usually_read_none_with_tau_at_a_bound_and_r2_near_zero(self):
        fits = [self._fit(np.sort(np.random.default_rng(seed).uniform(0, 10, 200)))
                for seed in range(20)]
        unflagged = [f for f in fits if f["bound_status"] is None]

        assert len(unflagged) > len(fits) / 2, f"{len(unflagged)} of {len(fits)} read None"
        assert sum(self._tau_at_a_bound(f) for f in unflagged) > len(unflagged) / 2
        assert max(f["r2"] for f in unflagged) < 0.2


class TestCausalGaussianSmooth:
    """A past-only Gaussian kernel that reports its exact mean lag."""

    def test_an_impulse_gives_exactly_zero_before_its_bin(self):
        from jnwb.onset_fitting import causal_gaussian_smooth

        rate = np.zeros(60)
        rate[20] = 1.0
        smoothed, _ = causal_gaussian_smooth(rate, 3.0)
        assert smoothed[20] > 0.0, "fixture must respond at its impulse"
        assert np.all(smoothed[:20] == 0.0)

    def test_mean_lag_is_the_centroid_of_the_kernel_applied(self):
        from jnwb.onset_fitting import causal_gaussian_smooth

        sigma = 2.5
        j = np.arange(int(np.ceil(4 * sigma)) + 1)
        w = np.exp(-(j ** 2) / (2 * sigma ** 2))
        assert j.size > 2, "fixture kernel must have more than two taps"
        _, lag = causal_gaussian_smooth(np.ones(40), sigma)
        assert lag == pytest.approx(np.sum(j * w) / np.sum(w), rel=1e-12)

    @pytest.mark.parametrize("sigma", [1.0, 2.5, 7.5, 20.0])
    def test_mean_lag_tracks_sigma_times_root_two_over_pi(self, sigma):
        from jnwb.onset_fitting import causal_gaussian_smooth

        _, lag = causal_gaussian_smooth(np.ones(40), sigma)
        assert abs(lag - sigma * np.sqrt(2 / np.pi)) <= 0.35, lag

    @pytest.mark.parametrize("sigma", [1.0, 2.5, 7.5, 20.0])
    def test_a_step_half_rise_falls_within_one_bin_of_the_kernel_median(self, sigma):
        from jnwb.onset_fitting import causal_gaussian_smooth

        rate = np.zeros(200)
        rate[100:] = 1.0
        smoothed, _ = causal_gaussian_smooth(rate, sigma)
        j = np.arange(int(np.ceil(4 * sigma)) + 1)
        w = np.exp(-(j ** 2) / (2 * sigma ** 2))
        cdf = np.cumsum(w / w.sum())
        median = int(j[np.flatnonzero(cdf >= 0.5)[0]])
        assert smoothed[-1] > 0.99, "fixture must reach its plateau before the window ends"
        half_rise = int(np.flatnonzero(smoothed >= 0.5)[0]) - 100
        assert abs(half_rise - median) <= 1, (half_rise, median)
        assert abs(median - 0.6745 * sigma) <= 1.0, (median, sigma)

    def test_a_constant_rate_is_preserved_by_the_left_edge_padding(self):
        from jnwb.onset_fitting import causal_gaussian_smooth

        smoothed, _ = causal_gaussian_smooth(np.full(50, 7.0), 3.0)
        assert smoothed.shape == (50,)
        np.testing.assert_allclose(smoothed, 7.0, rtol=1e-12)

    @pytest.mark.parametrize("sigma", [0.0, -2.0, np.nan, np.inf])
    def test_a_sigma_that_is_not_finite_and_positive_is_refused_by_name(self, sigma):
        from jnwb.onset_fitting import causal_gaussian_smooth

        with pytest.raises(ValueError, match="causal_gaussian_smooth: sigma_bins must be a finite positive"):
            causal_gaussian_smooth(np.ones(10), sigma)

    @pytest.mark.parametrize("shape", [(5, 2), (5, 1), (0, 3)])
    def test_a_two_dimensional_rate_is_refused_by_name(self, shape):
        from jnwb.onset_fitting import causal_gaussian_smooth

        assert np.ones(shape).ndim == 2, "fixture must be two-dimensional"
        with pytest.raises(ValueError, match="causal_gaussian_smooth: rate must be one-dimensional"):
            causal_gaussian_smooth(np.ones(shape), 3.0)


class TestOnsetBoundStatus:
    @pytest.mark.parametrize("t0,status,expected_t0,atol", [
        pytest.param(-50.0, "lower", 0.0, 1e-3, id="test_onset_lower_bound_censored"),
        pytest.param(450.0, "upper", 400.0, 1e-3, id="test_onset_upper_bound_censored"),
        pytest.param(100.0, None, 100.0, 1e-1, id="test_onset_interior_unconstrained"),
        pytest.param(0.0, "lower", 0.0, 1e-3, id="test_onset_exactly_at_lower_bound"),
        pytest.param(400.0, "upper", 400.0, 1e-3, id="test_onset_exactly_at_upper_bound"),
        pytest.param(25.0, None, 25.0, 1e-1, id="test_onset_just_above_lower_bound"),
    ])
    def test_onset_bound_status(self, t0, status, expected_t0, atol):
        t = np.arange(-100.0, 500.0, 5.0)
        rate = onset_model(t, t0=t0, tau=30.0, amplitude=20.0, baseline=5.0)
        fit = fit_exponential_onset(t, rate, t0_bounds_ms=(0.0, 400.0))
        assert fit["converged"] is True
        if status is None:
            assert fit["bound_status"] is None
        else:
            assert fit["bound_status"] == status
        assert np.isclose(fit["t0"], expected_t0, atol=atol)

    def test_fitted_keys_and_values_preserved(self):
        t = np.arange(-100.0, 500.0, 5.0)
        rate = onset_model(t, t0=50.0, tau=25.0, amplitude=15.0, baseline=2.0)
        fit = fit_exponential_onset(t, rate, t0_bounds_ms=(0.0, 400.0))
        expected_keys = {"t0", "tau", "amplitude", "baseline", "r2", "converged", "cost", "bound_status"}
        assert set(fit.keys()) == expected_keys
        assert isinstance(fit["t0"], float)
        assert isinstance(fit["tau"], float)
        assert isinstance(fit["amplitude"], float)
        assert isinstance(fit["baseline"], float)
        assert isinstance(fit["r2"], float)
        assert isinstance(fit["converged"], bool)
        assert isinstance(fit["cost"], float)


class TestCausalExpSmoothLatency:
    def test_impulse_centroid_delay_scales_with_tau(self):
        bin_ms = 1.0
        n_pts = 1000
        impulse = np.zeros(n_pts)
        impulse[100] = 1.0

        for tau in [20.0, 40.0, 60.0]:
            smoothed = causal_exp_smooth(impulse, bin_ms=bin_ms, tau_ms=tau)
            t_axis = np.arange(n_pts) * bin_ms
            com = np.sum(t_axis * smoothed) / np.sum(smoothed)
            com_delay = com - 100.0 * bin_ms
            # Compare with exact discrete kernel centroid
            t_filter = np.arange(0, 5 * tau, bin_ms)
            h = np.exp(-t_filter / tau)
            h /= h.sum()
            expected_com = np.sum(t_filter * h)
            assert np.isclose(com_delay, expected_com, atol=1e-5)
            assert np.isclose(com_delay, tau, rtol=0.10)

    def test_step_response_50_pct_rise_scales_with_tau(self):
        bin_ms = 0.5
        n_pts = 2000
        step = np.zeros(n_pts)
        step_onset = 200
        step[step_onset:] = 1.0

        for tau in [30.0, 50.0]:
            smoothed = causal_exp_smooth(step, bin_ms=bin_ms, tau_ms=tau)
            idx_50 = np.where(smoothed >= 0.5)[0][0]
            delay_50 = (idx_50 - step_onset) * bin_ms
            expected_50 = tau * np.log(2.0)
            assert np.isclose(delay_50, expected_50, atol=bin_ms * 2)

    def test_sampling_interval_invariance(self):
        tau = 30.0
        for bin_ms in [1.0, 2.0, 5.0]:
            step = np.zeros(int(1000 / bin_ms))
            onset_idx = int(200 / bin_ms)
            step[onset_idx:] = 1.0
            smoothed = causal_exp_smooth(step, bin_ms=bin_ms, tau_ms=tau)
            idx_50 = np.where(smoothed >= 0.5)[0][0]
            delay_50 = (idx_50 - onset_idx) * bin_ms
            assert abs(delay_50 - tau * np.log(2.0)) <= bin_ms * 1.5



@pytest.mark.parametrize("tau", [0.0, -5.0])
def test_onset_model_refuses_a_time_constant_that_is_not_positive(tau):
    # tau = 0 gave NaN at t = t0 (0/0) and a step elsewhere; a negative tau grows without bound.
    t = np.arange(0.0, 50.0, 1.0)
    with pytest.raises(ValueError, match="tau"):
        onset_model(t, 10.0, tau, 1.0, 0.0)


def test_fit_exponential_onset_varproj_equality_and_rss_bound():
    rng = np.random.default_rng(123)
    t_ms = np.arange(-100.0, 400.0, 2.0)
    rate = 5.0 + 18.0 * (1.0 - np.exp(-np.maximum(0.0, t_ms - 55.0) / 35.0)) + rng.normal(0, 0.3, t_ms.size)
    res = fit_exponential_onset(t_ms, rate, t0_bounds_ms=(0.0, 350.0), tau_bounds_ms=(5.0, 150.0))
    assert res["converged"] is True
    assert abs(res["t0"] - 55.0) < 5.0
    assert abs(res["tau"] - 35.0) < 10.0
    # Narrow tau bounds exercise the fixed-tau varproj path cleanly
    res_fixed = fit_exponential_onset(t_ms, rate, t0_bounds_ms=(0.0, 350.0), tau_bounds_ms=(34.999, 35.001))
    assert res_fixed["converged"] is True
    assert abs(res_fixed["tau"] - 35.0) <= 0.001 + 1e-9


def test_fit_exponential_onset_validates_baseline_window_ms():
    t_ms = np.arange(-100.0, 300.0, 2.0)
    rate = 5.0 + 10.0 * (1.0 - np.exp(-np.maximum(0.0, t_ms - 40.0) / 30.0))
    with pytest.raises(ValueError, match="baseline_window_ms"):
        fit_exponential_onset(t_ms, rate, baseline_window_ms=(10.0, 0.0))
    with pytest.raises(ValueError, match="baseline_window_ms"):
        fit_exponential_onset(t_ms, rate, baseline_window_ms=(np.nan, 0.0))
