"""Tests for branching_ratio MR estimator (jnwb._branching_ratio, jnwb.spiking)."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

import jnwb


def _sim_branching_process(
    rng: np.random.Generator,
    *,
    n_trials: int,
    n_bins: int,
    m_true: float,
    drive_rate: float,
    subsample_prob: float,
    burn_in: int = 200,
    trial_offsets: np.ndarray | None = None,
) -> np.ndarray:
    """Simulate a stationary Poisson branching process with binomial subsampling."""
    total_t = burn_in + n_bins
    out = np.zeros((n_trials, n_bins), dtype=np.float64)
    for r in range(n_trials):
        lam_h = drive_rate if trial_offsets is None else drive_rate + float(trial_offsets[r])
        a = int(round(lam_h / max(1.0 - m_true, 1e-3)))
        for t in range(total_t):
            a = int(rng.poisson(m_true * a + lam_h))
            if t >= burn_in:
                out[r, t - burn_in] = float(rng.binomial(a, subsample_prob))
    return out


def test_branching_ratio_subsampling_invariance_and_tau_identity():
    rng = np.random.default_rng(71)
    m_true = 0.92
    counts = _sim_branching_process(
        rng, n_trials=40, n_bins=300, m_true=m_true, drive_rate=8.0, subsample_prob=0.10
    )
    res = jnwb.branching_ratio(
        counts, bin_ms=4.0, max_lag_bins=30, fit_model="exponential",
        n_bootstrap=40, null_method="time_shuffle", n_surrogates=19, rng=11,
        signal_class="spikes",
    )
    assert not res.is_degenerate
    assert res.m_naive < 0.70
    assert abs(res.branching_ratio - m_true) < 0.04
    assert res.tau_ms == pytest.approx(-4.0 / math.log(res.branching_ratio), rel=1e-12)
    assert res.fit_r2 > 0.90
    assert res.m_ci is not None and res.m_ci[0] <= res.m_ci[1]
    assert res.tau_ms_ci is not None and res.tau_ms_ci[0] <= res.tau_ms_ci[1]
    assert res.fit_energy > 0.0
    assert res.p_value is not None and res.p_value <= 0.05
    assert res.z_score is not None and res.z_score > 3.0
    assert res.diagnostics["surrogate_statistic"] == "fit_energy"
    assert res.seed_entropy == res.params["surrogate_seed_entropy"]

    # DictAccessMixin checks
    assert "branching_ratio" in res
    assert res.get("branching_ratio") == res.branching_ratio
    assert res.get("missing_key", -1) == -1
    with pytest.raises(KeyError):
        _ = res["missing_key"]

    # min_lag_bins > 1 still computes m_naive == r_1
    res_k2 = jnwb.branching_ratio(
        counts, bin_ms=4.0, min_lag_bins=2, max_lag_bins=30, fit_model="exponential",
        null_method="time_shuffle", n_surrogates=0, signal_class="spikes",
    )
    assert res_k2.m_naive == pytest.approx(res.m_naive, abs=1e-12)

    # Single-trial correlated branching process: non-concatenated circular blocks preserve CI
    single = _sim_branching_process(
        np.random.default_rng(75), n_trials=1, n_bins=12000, m_true=0.85,
        drive_rate=10.0, subsample_prob=0.50,
    )[0]
    r_1t = jnwb.branching_ratio(
        single, bin_ms=4.0, max_lag_bins=25, fit_model="exponential",
        n_bootstrap=40, null_method="time_shuffle", n_surrogates=0, rng=9,
        signal_class="spikes",
    )
    assert r_1t.diagnostics["bootstrap_scheme"] == "circular_block"
    assert r_1t.m_ci is not None
    assert r_1t.m_ci[0] <= r_1t.branching_ratio <= r_1t.m_ci[1]
    assert r_1t.m_ci[0] <= 0.85 <= r_1t.m_ci[1]

    # Replay & strict RFC-8259 JSON on finite result
    rep = jnwb.branching_ratio(
        counts, bin_ms=4.0, max_lag_bins=30, fit_model="exponential",
        n_bootstrap=40, null_method="time_shuffle", n_surrogates=19,
        rng=res.seed_entropy, signal_class="spikes",
    )
    assert res["branching_ratio"] == rep["branching_ratio"]
    assert res["p_value"] == rep["p_value"]
    parsed = json.loads(json.dumps(res.to_dict(), allow_nan=False))
    assert parsed["branching_ratio"] == pytest.approx(res.branching_ratio)


def test_branching_ratio_exponential_offset_and_white_noise():
    rng = np.random.default_rng(72)
    offsets = np.linspace(0.0, 20.0, 40)
    counts = _sim_branching_process(
        rng, n_trials=40, n_bins=250, m_true=0.85, drive_rate=5.0,
        subsample_prob=0.50, trial_offsets=offsets,
    )
    res_off = jnwb.branching_ratio(
        counts, bin_ms=5.0, max_lag_bins=30, fit_model="exponential_offset",
        n_bootstrap=0, null_method="time_shuffle", n_surrogates=19, rng=3,
        signal_class="spikes",
    )
    assert not res_off.is_degenerate
    assert res_off.offset is not None and res_off.offset > 0.0
    assert abs(res_off.branching_ratio - 0.85) < 0.08
    assert res_off.p_value is not None and res_off.p_value <= 0.05

    # 5-seed pure trial-offset white noise null check
    n_sig = 0
    for seed in (41, 42, 43, 44, 45):
        rg = np.random.default_rng(seed)
        wn_off = rg.standard_normal((40, 250)) + offsets[:, np.newaxis]
        rw = jnwb.branching_ratio(
            wn_off, bin_ms=5.0, max_lag_bins=20, fit_model="exponential_offset",
            n_bootstrap=0, null_method="time_shuffle", n_surrogates=49, rng=seed,
            signal_class="generic",
        )
        assert not rw.is_degenerate
        if rw.p_value is not None and rw.p_value <= 0.05:
            n_sig += 1
    assert n_sig <= 1

    # White noise: negligible fitted lag-1 / energy, non-significant, non-degenerate
    wn = rng.standard_normal(1000)
    r_wn = jnwb.branching_ratio(
        wn, bin_ms=5.0, max_lag_bins=20, fit_model="exponential",
        n_bootstrap=20, null_method="time_shuffle", n_surrogates=19, rng=5,
        signal_class="generic",
    )
    assert not r_wn.is_degenerate
    assert r_wn.b * r_wn.branching_ratio < 0.15
    assert r_wn.fit_energy < 0.05
    assert r_wn.p_value is not None and r_wn.p_value > 0.05
    assert r_wn.diagnostics["bootstrap_scheme"] == "circular_block"

    # Non-positive lag slopes at k=1..3 yield exact lower-boundary m=0, fit_energy=0
    mem_less = np.tile([1.0, -1.0, 0.0, 0.0], 25)
    r_mem = jnwb.branching_ratio(
        mem_less, bin_ms=5.0, min_lag_bins=1, max_lag_bins=3, fit_model="exponential",
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_mem.is_degenerate
    assert r_mem.branching_ratio == 0.0
    assert r_mem.tau_ms == 0.0
    assert r_mem.b == 0.0
    assert r_mem.fit_energy == 0.0
    assert r_mem.bound_status == "lower"

    # n_surrogates=0 and n_surrogates=1
    r_zero = jnwb.branching_ratio(
        wn, bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_zero.p_value is None
    assert r_zero.z_score is None
    assert r_zero.surrogate_energy_mean is None
    assert r_zero.surrogate_energy_std is None

    r_one = jnwb.branching_ratio(
        wn, bin_ms=5.0, null_method="time_shuffle", n_surrogates=1,
        rng=7, signal_class="generic",
    )
    assert r_one.surrogate_energy_std is not None and np.isnan(r_one.surrogate_energy_std)
    assert r_one.z_score is not None and np.isnan(r_one.z_score)


def test_branching_ratio_large_min_lag_no_overflow_and_default_kmax():
    rng = np.random.default_rng(79)
    wn_long = rng.standard_normal(100)
    r_k45 = jnwb.branching_ratio(
        wn_long, bin_ms=5.0, min_lag_bins=45, max_lag_bins=None,
        null_method="time_shuffle", n_surrogates=19, rng=2, signal_class="generic",
    )
    assert not r_k45.is_degenerate
    assert np.array_equal(r_k45.lags_bins, np.array([45, 46, 47]))
    assert np.isfinite(r_k45.fit_energy)
    assert r_k45.p_value is not None and r_k45.p_value > 0.05


def test_branching_ratio_scale_invariance_sterbenz_and_degeneracy():
    rng = np.random.default_rng(73)
    x = np.zeros(400, dtype=np.float64)
    x[0] = rng.standard_normal()
    for t in range(1, x.size):
        x[t] = 0.85 * x[t - 1] + 0.4 * rng.standard_normal()

    r_base = jnwb.branching_ratio(
        x, bin_ms=5.0, max_lag_bins=20, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    for sc in (1e-200, 1e200):
        rs = jnwb.branching_ratio(
            x * sc, bin_ms=5.0, max_lag_bins=20, null_method="time_shuffle", n_surrogates=0,
            signal_class="generic",
        )
        assert rs.branching_ratio == pytest.approx(r_base.branching_ratio, abs=1e-12)
        assert rs.m_naive == pytest.approx(r_base.m_naive, abs=1e-12)

    r_unit = jnwb.branching_ratio(
        np.where(x >= 0.0, 1.0, -1.0), bin_ms=5.0, max_lag_bins=20,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_big = jnwb.branching_ratio(
        np.where(x >= 0.0, 1.5e308, -1.5e308), bin_ms=5.0, max_lag_bins=20,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_big.is_degenerate
    assert r_big.branching_ratio == pytest.approx(r_unit.branching_ratio, abs=1e-12)

    x_off = 1e8 + 1e-7 * x
    r_off = jnwb.branching_ratio(
        x_off, bin_ms=5.0, max_lag_bins=20, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    r_ref = jnwb.branching_ratio(
        x_off - 1e8, bin_ms=5.0, max_lag_bins=20, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_off.branching_ratio == pytest.approx(r_ref.branching_ratio, abs=1e-12)

    r_const = jnwb.branching_ratio(
        np.full((3, 40), 7.0), bin_ms=5.0, null_method="time_shuffle", n_surrogates=5,
        signal_class="spikes",
    )
    assert r_const.is_degenerate
    assert r_const.diagnostics["reason"] == "constant_activity"
    assert np.isnan(r_const.branching_ratio)
    assert r_const.p_value is None

    # <3 finite lags degeneracy: only the last entry differs -> x_k constant for all k >= 1
    deg_lags = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
    r_dl = jnwb.branching_ratio(
        deg_lags, bin_ms=5.0, min_lag_bins=1, max_lag_bins=3,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_dl.is_degenerate
    assert r_dl.diagnostics["reason"] == "insufficient_finite_lags"


def test_branching_ratio_single_trial_block_bootstrap_eligibility():
    rng = np.random.default_rng(83)
    # Default max_lag_bins=None at n_bins=100 gives k_max=25 (8*25=200 > 100): must skip bootstrap.
    s100 = rng.standard_normal(100)
    r_100 = jnwb.branching_ratio(
        s100, bin_ms=5.0, max_lag_bins=None, n_bootstrap=20,
        null_method="time_shuffle", n_surrogates=0, rng=4, signal_class="generic",
    )
    assert r_100.m_ci is None
    assert r_100.tau_ms_ci is None
    assert r_100.diagnostics["n_valid_bootstraps"] == 0
    assert r_100.diagnostics["bootstrap_skipped_reason"] == "insufficient_bins_for_block_bootstrap"

    # Boundary n_bins=199 vs 200 with max_lag_bins=25 (threshold 8 * 25 = 200).
    s199 = rng.standard_normal(199)
    r_199 = jnwb.branching_ratio(
        s199, bin_ms=5.0, max_lag_bins=25, n_bootstrap=20,
        null_method="time_shuffle", n_surrogates=0, rng=4, signal_class="generic",
    )
    assert r_199.m_ci is None
    assert r_199.tau_ms_ci is None
    assert r_199.diagnostics["n_valid_bootstraps"] == 0
    assert r_199.diagnostics["bootstrap_skipped_reason"] == "insufficient_bins_for_block_bootstrap"

    s200 = rng.standard_normal(200)
    r_200 = jnwb.branching_ratio(
        s200, bin_ms=5.0, max_lag_bins=25, n_bootstrap=20,
        null_method="time_shuffle", n_surrogates=0, rng=4, signal_class="generic",
    )
    assert r_200.m_ci is not None
    assert r_200.diagnostics["bootstrap_skipped_reason"] is None
    assert r_200.diagnostics["n_valid_bootstraps"] == 20


def test_branching_ratio_validation_errors():
    x = np.random.default_rng(0).poisson(2.0, size=40).astype(np.float64)
    with pytest.raises(TypeError):
        jnwb.branching_ratio(x, bin_ms=5.0, signal_class="spikes")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.branching_ratio(
            x, bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            rng=1.5, signal_class="spikes",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=0.0, null_method="time_shuffle", n_surrogates=0, signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=10**400, null_method="time_shuffle", n_surrogates=0, signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=5.0, null_method="phase_randomization", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=5.0, fit_model="linear", null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=5.0, ci_level=1.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=5.0, n_bootstrap=-1, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x, bin_ms=5.0, n_surrogates=-1, null_method="time_shuffle", signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x[:4], bin_ms=5.0, null_method="time_shuffle", n_surrogates=0, signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            np.array(1.0), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            np.zeros((2, 3, 10)), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            np.ma.array(x), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            pd.Series(x), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            pd.DataFrame({"a": x}), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            (x > 1).astype(bool), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    with pytest.raises(ValueError):
        jnwb.branching_ratio(
            x.astype(np.complex128), bin_ms=5.0, null_method="time_shuffle", n_surrogates=0,
            signal_class="spikes",
        )
    bad = x.copy()
    bad[0] = np.inf
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.branching_ratio(
            bad, bin_ms=5.0, null_method="time_shuffle", n_surrogates=0, signal_class="spikes",
        )
