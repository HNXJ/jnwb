"""Tests for jnwb.intrinsic_timescale (Murray et al., 2014)."""

from __future__ import annotations

import json
import math
import numpy as np
import pytest

import jnwb
from jnwb import IntrinsicTimescaleResult, intrinsic_timescale
from jnwb._timescale import _fit_exponential_decay, _integrated_timescale


class _FakeDF:
    columns = ()
    iloc = None


def _sim_ar1_trials(
    n_trials: int,
    n_units: int,
    n_bins: int,
    bin_ms: float,
    tau_ms: float,
    rng: np.random.Generator,
    *,
    slow_offset_sd: float = 0.0,
) -> np.ndarray:
    """Simulate exact stationary AR(1) trials with correlation exp(-k*bin_ms/tau_ms)."""
    phi = math.exp(-bin_ms / tau_ms)
    innov_sd = math.sqrt(max(0.0, 1.0 - phi * phi))
    x = np.empty((n_trials, n_units, n_bins), dtype=np.float64)
    x[:, :, 0] = rng.standard_normal((n_trials, n_units))
    for t in range(1, n_bins):
        x[:, :, t] = phi * x[:, :, t - 1] + innov_sd * rng.standard_normal((n_trials, n_units))
    if slow_offset_sd > 0.0:
        x = x + slow_offset_sd * rng.standard_normal((n_trials, n_units, 1))
    return x


class TestAnalyticalOraclesAndInvariances:
    @pytest.mark.parametrize("tau_true", [25.0, 80.0, 250.0])
    def test_exact_noiseless_varproj_recovery(self, tau_true: float):
        """Variable projection recovers exact (tau, A, B) to < 1e-8 on noiseless curves."""
        lags_ms = np.arange(1, 21, dtype=np.float64) * 25.0
        amp_true = 0.55
        off_true = 0.08
        y = amp_true * np.exp(-lags_ms / tau_true) + off_true

        fit = _fit_exponential_decay(lags_ms, y, (5.0, 2000.0))
        assert fit["converged"] is True
        assert fit["bound_status"] is None
        assert np.isclose(fit["tau_ms"], tau_true, rtol=1e-7)
        assert np.isclose(fit["amplitude"], amp_true, rtol=1e-7)
        assert np.isclose(fit["offset"], off_true, rtol=1e-7)
        assert fit["r2"] == pytest.approx(1.0, abs=1e-12)

    def test_integrated_timescale_analytical_oracle(self):
        """Trapezoidal positive-ACF integral approaches tau for pure R(t) = exp(-t/tau)."""
        tau_true = 100.0
        lags_ms = np.arange(1, 501, dtype=np.float64) * 2.0
        acf = np.exp(-lags_ms / tau_true)
        tau_int = _integrated_timescale(lags_ms, acf)
        assert np.isclose(tau_int, tau_true, rtol=1e-2)

        # Early zero crossing interpolates exact triangle area
        lags_short = np.array([10.0, 20.0, 30.0])
        acf_short = np.array([0.5, -0.5, -0.8])
        # (0, 1) -> (10, 0.5): 7.5; (10, 0.5) -> (15, 0): 1.25 => 8.75
        assert _integrated_timescale(lags_short, acf_short) == pytest.approx(8.75, abs=1e-12)

    def test_exact_psth_invariance_across_trials(self):
        """Adding an arbitrary large non-stationary PSTH leaves across-trial ACF and tau invariant."""
        rng = np.random.default_rng(10)
        bin_ms = 25.0
        x = _sim_ar1_trials(80, 6, 20, bin_ms, tau_ms=100.0, rng=rng)
        t = np.arange(20, dtype=np.float64)
        psth = 500.0 * np.exp(-0.5 * ((t - 6.0) / 2.0) ** 2) + 20.0 * t
        x_plus_psth = x + psth[None, None, :]

        r_raw = intrinsic_timescale(x, bin_ms=bin_ms, n_bootstrap=0, signal_class="generic")
        r_psth = intrinsic_timescale(
            x_plus_psth, bin_ms=bin_ms, n_bootstrap=0, signal_class="generic"
        )
        assert r_raw.converged is True
        assert r_psth.converged is True
        assert np.allclose(r_raw.acf, r_psth.acf, rtol=1e-11, atol=1e-11)
        assert np.isclose(r_raw.tau_ms, r_psth.tau_ms, rtol=1e-10)
        assert np.allclose(r_raw.unit_acf, r_psth.unit_acf, rtol=1e-11, atol=1e-11)

    def test_independent_psth_control_has_near_zero_acf(self):
        """Pure stimulus-locked PSTH with IID trials produces near-zero across-trial ACF."""
        rng = np.random.default_rng(77)
        t = np.arange(20, dtype=np.float64)
        psth = 10.0 + 60.0 * np.exp(-0.5 * ((t - 7.0) / 2.5) ** 2)
        counts = rng.poisson(psth[None, None, :] * 0.05, size=(120, 10, 20)).astype(np.float64)
        res = intrinsic_timescale(counts, bin_ms=50.0, n_bootstrap=0, signal_class="spikes")
        assert float(np.max(np.abs(res.acf))) < 0.06


class TestScientificHierarchyAndBootstrap:
    def test_cortical_hierarchy_ordering_and_bootstrap_ci(self):
        """Three simulated areas (50, 150, 350 ms) separate cleanly with trial-bootstrap CIs."""
        rng = np.random.default_rng(2014)
        bin_ms = 25.0
        taus = [50.0, 150.0, 350.0]
        results = []
        for tau_true in taus:
            x = _sim_ar1_trials(120, 12, 24, bin_ms, tau_true, rng, slow_offset_sd=0.25)
            res = intrinsic_timescale(
                x,
                bin_ms=bin_ms,
                max_lag_ms=500.0,
                n_bootstrap=60,
                rng=42,
                signal_class="lfp",
            )
            assert res.converged is True
            assert res.bound_status is None
            assert res.r2 > 0.90
            assert res.tau_ci_low_ms < res.tau_ms < res.tau_ci_high_ms
            assert res.bootstrap_converged_fraction > 0.9
            results.append(res)

        assert results[0].tau_ms < results[1].tau_ms < results[2].tau_ms
        assert results[0].tau_ci_high_ms < results[1].tau_ci_low_ms
        assert results[1].tau_ci_high_ms < results[2].tau_ci_low_ms

    def test_continuous_1d_ar1_recovery(self):
        """1-D continuous mode recovers AR(1) timescale accurately."""
        rng = np.random.default_rng(55)
        bin_ms = 20.0
        tau_true = 120.0
        phi = math.exp(-bin_ms / tau_true)
        n = 4000
        x = np.empty(n, dtype=np.float64)
        x[0] = rng.standard_normal()
        for t in range(1, n):
            x[t] = phi * x[t - 1] + math.sqrt(1.0 - phi * phi) * rng.standard_normal()

        res = intrinsic_timescale(
            x, bin_ms=bin_ms, max_lag_ms=500.0, n_bootstrap=0, signal_class="lfp"
        )
        assert res.estimation_mode == "continuous"
        assert res.unit_acf is None
        assert res.converged is True
        assert abs(res.tau_ms - tau_true) < 25.0
        assert res.r2 > 0.95
        assert np.all(np.isnan(res.acf_sem))

    def test_min_lag_skips_short_lag_artifact(self):
        """Skipping lag 1 via min_lag_ms bypasses refractory/short-lag distortion."""
        lags_ms = np.arange(1, 16, dtype=np.float64) * 20.0
        y = 0.6 * np.exp(-lags_ms / 100.0) + 0.05
        y_art = y.copy()
        y_art[0] = -0.3  # strong lag-1 refractory dip

        fit_full = _fit_exponential_decay(lags_ms, y_art, (5.0, 1000.0))
        fit_skip = _fit_exponential_decay(lags_ms[1:], y_art[1:], (5.0, 1000.0))
        assert fit_skip["converged"] is True
        assert np.isclose(fit_skip["tau_ms"], 100.0, rtol=1e-7)
        assert fit_skip["r2"] == pytest.approx(1.0, abs=1e-12)
        assert (not fit_full["converged"]) or (fit_full["r2"] < 0.8)

        # End-to-end API check for min_lag_ms
        rng = np.random.default_rng(12)
        x = _sim_ar1_trials(60, 4, 15, 20.0, 100.0, rng)
        res = intrinsic_timescale(
            x, bin_ms=20.0, min_lag_ms=40.0, max_lag_ms=240.0, signal_class="spikes"
        )
        assert res.lags_ms[0] == pytest.approx(40.0)
        assert res.lags_ms[-1] == pytest.approx(240.0)

    def test_2d_single_unit_parity_with_3d(self):
        rng = np.random.default_rng(31)
        x2 = _sim_ar1_trials(50, 1, 16, 25.0, 90.0, rng)[:, 0, :]
        r2 = intrinsic_timescale(x2, bin_ms=25.0, n_bootstrap=15, rng=9, signal_class="generic")
        r3 = intrinsic_timescale(
            x2[:, None, :], bin_ms=25.0, n_bootstrap=15, rng=9, signal_class="generic"
        )
        assert np.allclose(r2.acf, r3.acf, rtol=1e-13, atol=1e-13)
        assert np.allclose(r2.acf_sem, r3.acf_sem, rtol=1e-13, atol=1e-13, equal_nan=True)
        assert np.isclose(r2.tau_ms, r3.tau_ms, rtol=1e-13)
        assert np.isclose(r2.tau_ci_low_ms, r3.tau_ci_low_ms, rtol=1e-13)
        assert np.isclose(r2.tau_ci_high_ms, r3.tau_ci_high_ms, rtol=1e-13)


class TestNumericalEdgeCasesAndNonIdentifiability:
    def test_bound_status_lower_and_upper_censoring(self):
        lags_ms = np.arange(1, 16, dtype=np.float64) * 20.0
        y_fast = 0.8 * np.exp(-lags_ms / 5.0)
        fit_lo = _fit_exponential_decay(lags_ms, y_fast, (50.0, 500.0))
        assert fit_lo["converged"] is True
        assert fit_lo["bound_status"] == "lower"

        y_slow = 0.8 * np.exp(-lags_ms / 5000.0)
        fit_hi = _fit_exponential_decay(lags_ms, y_slow, (10.0, 100.0))
        assert fit_hi["converged"] is True
        assert fit_hi["bound_status"] == "upper"

    def test_flat_and_increasing_acf_non_identifiable(self):
        lags_ms = np.arange(1, 12, dtype=np.float64) * 20.0
        fit_flat = _fit_exponential_decay(lags_ms, np.full_like(lags_ms, 0.2), (5.0, 500.0))
        assert fit_flat["converged"] is False
        assert np.isnan(fit_flat["tau_ms"])
        assert fit_flat["bound_status"] is None

        fit_inc = _fit_exponential_decay(lags_ms, np.linspace(0.1, 0.9, lags_ms.size), (5.0, 500.0))
        assert fit_inc["converged"] is False
        assert np.isnan(fit_inc["tau_ms"])

        # Non-dyadic 0.3 constant trials across all bins -> NaN ACF, converged=False
        const_03 = np.full((10, 3, 10), 0.3, dtype=np.float64)
        res = intrinsic_timescale(const_03, bin_ms=20.0, n_bootstrap=5, signal_class="generic")
        assert res.converged is False
        assert np.all(np.isnan(res.acf))
        assert np.isnan(res.tau_ms)
        assert np.isnan(res.tau_integrated_ms)
        assert res.bootstrap_converged_fraction == 0.0
        assert np.isnan(res.tau_sem_ms)

        # Near-constant float64 dust ACF returns converged=False
        y_dust = np.array([1.0, 1.0 - 1e-16, 1.0 - 2e-16, 1.0 - 3e-16], dtype=np.float64)
        fit_dust = _fit_exponential_decay(np.array([10.0, 20.0, 30.0, 40.0]), y_dust, (1.0, 1000.0))
        assert fit_dust["converged"] is False
        assert np.isnan(fit_dust["tau_ms"])

        # 1-D constant 0.3 series -> NaN ACF and converged=False
        r_1d_03 = intrinsic_timescale(np.full(20, 0.3), bin_ms=10.0, signal_class="generic")
        assert r_1d_03.converged is False
        assert np.all(np.isnan(r_1d_03.acf))

    def test_wide_bounds_linear_decay_and_expm1_precision(self):
        """Linear decay with very wide tau_bounds_ms=(1.0, 1e20) pins cleanly at upper bound."""
        lags = np.array([10.0, 20.0, 30.0, 40.0, 50.0], dtype=np.float64)
        acf_lin = np.array([0.8, 0.7, 0.6, 0.5, 0.4], dtype=np.float64)
        fit = _fit_exponential_decay(lags, acf_lin, (1.0, 1e20))
        assert fit["converged"] is True
        assert fit["bound_status"] == "upper"
        assert fit["r2"] > 0.999999

    def test_centering_overflow_mixed_03_bin_n_trials_2_and_extreme_bin_ms(self):
        """Scale-before-center handles +-1.5e308; mixed 0.3 bin; n_trials=2; n_bootstrap=1; extreme bin_ms."""
        import warnings

        # +-1.5e308 centering does not overflow
        x_big = np.tile(np.array([[-1.5e308], [1.5e308], [1.5e308]]), (1, 10))
        x_big[0, 5:] = 1.5e308
        x_big[1, 5:] = -1.5e308
        r_big = intrinsic_timescale(x_big, bin_ms=10.0, signal_class="generic")
        assert np.all(np.isfinite(r_big.acf))

        # Mixed single 0.3 constant bin alongside varying bins
        rng = np.random.default_rng(61)
        x_mix = _sim_ar1_trials(40, 1, 12, 20.0, 80.0, rng)[:, 0, :]
        x_mix[:, 3] = 0.3
        r_mix = intrinsic_timescale(x_mix, bin_ms=20.0, signal_class="generic")
        assert r_mix.converged is True
        assert np.all(np.isfinite(r_mix.acf))

        # n_trials=2 with and without bootstrap, plus n_bootstrap=1 and 3-D n_units=1 acf_sem
        x_2t = rng.standard_normal((2, 1, 10))
        r_2t = intrinsic_timescale(x_2t, bin_ms=10.0, n_bootstrap=10, rng=2, signal_class="generic")
        assert r_2t.n_trials == 2
        assert np.isfinite(r_2t.acf_sem[0])
        assert 0.0 <= r_2t.bootstrap_converged_fraction <= 1.0

        x_ok = _sim_ar1_trials(30, 2, 12, 20.0, 80.0, rng)
        r_b1 = intrinsic_timescale(x_ok, bin_ms=20.0, n_bootstrap=1, rng=2, signal_class="generic")
        assert np.isnan(r_b1.tau_sem_ms)

        # Generator stream advance and omitted signal_class FutureWarning
        gen = np.random.default_rng(123)
        s0 = gen.bit_generator.state
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            intrinsic_timescale(x_ok, bin_ms=20.0, n_bootstrap=3, rng=gen)
        assert any(issubclass(w.category, FutureWarning) for w in caught)
        assert gen.bit_generator.state != s0

        # Internal NaN gap in acf and min_lag_ms > bin_ms / positive-to-max_lag_ms in tau_integrated_ms
        lags_g = np.array([10.0, 20.0, 30.0, 40.0])
        acf_gap = np.array([0.8, np.nan, 0.4, 0.2])
        # Integrates (0,1)->(10,0.8) = 9.0, then stops at NaN
        assert _integrated_timescale(lags_g, acf_gap) == pytest.approx(9.0, abs=1e-12)
        # Positive through max_lag_ms integrates full positive area
        assert _integrated_timescale(lags_g, np.array([0.5, 0.5, 0.5, 0.5])) == pytest.approx(
            22.5, abs=1e-12
        )

        # Extreme bin_ms (tiny 1e-300 and huge 1e307) stay finite without subnormal lo or overflow
        r_tiny = intrinsic_timescale(x_ok, bin_ms=1e-300, signal_class="generic")
        assert np.all(np.isfinite(r_tiny.acf))
        r_huge = intrinsic_timescale(x_ok, bin_ms=1e307, max_lag_ms=5e307, signal_class="generic")
        assert np.all(np.isfinite(r_huge.acf))

    @pytest.mark.parametrize("scale", [1e-200, 1e200])
    def test_extreme_scale_invariance(self, scale: float):
        rng = np.random.default_rng(17)
        x = _sim_ar1_trials(40, 3, 14, 25.0, 100.0, rng)
        r_ref = intrinsic_timescale(x, bin_ms=25.0, n_bootstrap=10, rng=4, signal_class="generic")
        r_s = intrinsic_timescale(
            x * scale, bin_ms=25.0, n_bootstrap=10, rng=4, signal_class="generic"
        )
        assert r_s.converged == r_ref.converged
        assert np.allclose(r_s.acf, r_ref.acf, rtol=1e-11, atol=1e-11)
        assert np.isclose(r_s.tau_ms, r_ref.tau_ms, rtol=1e-10)
        assert np.isclose(r_s.tau_integrated_ms, r_ref.tau_integrated_ms, rtol=1e-11)
        assert np.isclose(r_s.tau_ci_low_ms, r_ref.tau_ci_low_ms, rtol=1e-10)
        assert np.isclose(r_s.tau_ci_high_ms, r_ref.tau_ci_high_ms, rtol=1e-10)

    def test_rng_reproducibility_and_serialization(self):
        rng = np.random.default_rng(9)
        x = _sim_ar1_trials(30, 3, 12, 20.0, 80.0, rng)
        r1 = intrinsic_timescale(x, bin_ms=20.0, n_bootstrap=15, rng=None, signal_class="spikes")
        r2 = intrinsic_timescale(
            x, bin_ms=20.0, n_bootstrap=15, rng=r1.seed_entropy, signal_class="spikes"
        )
        assert isinstance(r1, IntrinsicTimescaleResult)
        assert r1["n_units"] == 3
        assert r1.params["surrogate_scheme"] == "trial_bootstrap"
        assert r1.params["surrogate_seed_entropy"] == r1.seed_entropy
        assert np.isclose(r1.tau_ci_low_ms, r2.tau_ci_low_ms)
        assert np.isclose(r1.tau_ci_high_ms, r2.tau_ci_high_ms)
        payload = json.dumps(r1.to_dict())
        assert '"estimation_mode": "across_trials"' in payload

        r0 = intrinsic_timescale(x, bin_ms=20.0, n_bootstrap=0, signal_class="spikes")
        assert r0.params["surrogate_scheme"] is None
        assert r0.tau_sem_ms is None


class TestInputValidation:
    @pytest.mark.parametrize(
        "bad_activity",
        [
            "bad",
            {"a": [1, 2]},
            _FakeDF(),
            np.ma.masked_array(np.ones((4, 8)), mask=np.eye(4, 8, dtype=bool)),
            np.ones((4, 8), dtype=bool),
            np.ones((4, 8), dtype=np.complex128),
            np.ones(5),  # 1-D < 6 bins
            np.ones((1, 8)),  # n_trials < 2
            np.ones((4, 3)),  # n_bins < 4
            np.ones((4, 0, 8)),  # n_units < 1
            np.ones((2, 2, 2, 2)),  # 4-D
            np.array([[1.0, np.nan, 2.0, 3.0], [1.0, 2.0, 3.0, 4.0]]),
            np.array([[1.0, np.inf, 2.0, 3.0], [1.0, 2.0, 3.0, 4.0]]),
            [[10**400, 1, 2, 3], [1, 2, 3, 4]],
        ],
    )
    def test_invalid_activity_rejected(self, bad_activity):
        with pytest.raises(ValueError):
            intrinsic_timescale(bad_activity, bin_ms=10.0, signal_class="generic")

    def test_invalid_parameters_rejected(self):
        x2 = np.arange(32, dtype=np.float64).reshape(4, 8)
        x1 = np.arange(20, dtype=np.float64)
        with pytest.raises(TypeError):
            intrinsic_timescale(x2, signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=0.0, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=-5.0, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=True, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, max_lag_ms=20.0, signal_class="generic")  # < 3 lags
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, max_lag_ms=79.9, signal_class="generic")  # > 70 ms
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, max_lag_ms=80.0, signal_class="generic")  # > n_bins-1
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, max_lag_ms=0.0, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, min_lag_ms=0.0, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, ci_level=True, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            intrinsic_timescale(
                x2, bin_ms=1.0, max_lag_ms=1.7976931348623157e308, signal_class="generic"
            )
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, min_lag_ms=60.0, signal_class="generic")  # < 3 lags
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, tau_bounds_ms=(50.0, 50.0), signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, tau_bounds_ms=(-1.0, 50.0), signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, tau_bounds_ms=(10.0,), signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            intrinsic_timescale(x1, bin_ms=10.0, n_bootstrap=5, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, n_bootstrap=-1, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, n_bootstrap=True, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, ci_level=1.0, signal_class="generic")
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, ci_level=0.0, signal_class="generic")
        with pytest.raises(TypeError):
            intrinsic_timescale(x2, bin_ms=10.0, rng=1.5, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            intrinsic_timescale(x2, bin_ms=10.0, signal_class="bogus_modality")
        assert hasattr(jnwb, "intrinsic_timescale")
        assert hasattr(jnwb, "IntrinsicTimescaleResult")
