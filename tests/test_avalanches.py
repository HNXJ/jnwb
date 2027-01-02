"""Tests for neuronal_avalanches (jnwb._avalanches, jnwb.spiking)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb._avalanches import _fit_tail_distribution
from jnwb.spiking import AvalancheResult, neuronal_avalanches


def _simulate_critical_gw(rng: np.random.Generator, n_trials: int, n_bins: int, m: float = 0.995) -> np.ndarray:
    """Simulate Poisson branching process with rare spontaneous initiation."""
    out = np.zeros((n_trials, n_bins), dtype=np.float64)
    for k in range(n_trials):
        a = 0
        for t in range(n_bins):
            if a == 0:
                if rng.random() < 0.03:
                    a = 1
            else:
                a = int(rng.poisson(m * a))
            out[k, t] = float(a)
    return out


def test_exact_segmentation_non_straddling_and_naive_sigma():
    # Two trials with known runs, including edge-touching runs and boundary non-straddling.
    arr = np.array([
        [2.0, 4.0, 0.0, 1.0, 0.0, 3.0],
        [5.0, 0.0, 2.0, 1.0, 2.0, 0.0],
    ])
    res = neuronal_avalanches(
        arr, threshold=0.0, min_avalanches=2, null_method="time_shuffle",
        n_surrogates=0, signal_class="spikes",
    )
    assert isinstance(res, AvalancheResult)
    assert not res.is_degenerate
    assert res.n_avalanches == 5
    np.testing.assert_allclose(res.sizes, [6.0, 1.0, 3.0, 5.0, 5.0])
    np.testing.assert_array_equal(res.durations, [2, 1, 1, 1, 3])
    assert res.diagnostics["n_edge_touching"] == 3
    assert res.diagnostics["size_domain"] == "discrete"
    # Empirical branching parameter across starts with t0+1 < n_bins:
    # (4/2, 0/1, 0/5, 1/2) -> mean = (2.0 + 0.0 + 0.0 + 0.5) / 4 = 0.625.
    assert res.branching_parameter_naive == pytest.approx(0.625, abs=1e-12)
    assert res.params["signal_class"] == "spikes"
    assert res["n_avalanches"] == 5

    # Positive threshold subtracts threshold from excess sizes.
    res_t = neuronal_avalanches(
        arr, threshold=1.0, min_avalanches=2, null_method="time_shuffle",
        n_surrogates=0, signal_class="generic",
    )
    np.testing.assert_allclose(res_t.sizes, [4.0, 2.0, 4.0, 1.0, 1.0])
    np.testing.assert_array_equal(res_t.durations, [2, 1, 1, 1, 1])

    # 1-D input promotes cleanly to n_trials == 1.
    r1d = neuronal_avalanches(
        arr[0], threshold=0.0, min_avalanches=2, null_method="time_shuffle",
        n_surrogates=0, signal_class="generic",
    )
    assert r1d.n_trials == 1 and r1d.n_avalanches == 3


def test_critical_branching_process_exponents_vuong_and_scaling():
    rng = np.random.default_rng(2027)
    gw = _simulate_critical_gw(rng, n_trials=40, n_bins=2000, m=0.995)
    # Bound durations below the GW correlation cutoff ~1/(1-m) = 200 bins.
    res = neuronal_avalanches(
        gw, threshold=0.0, duration_max=150, min_avalanches=15, null_method="time_shuffle",
        n_surrogates=39, rng=17, signal_class="spikes",
    )
    assert not res.is_degenerate
    assert res.n_avalanches > 300
    assert 1.25 <= res.size_exponent <= 1.80
    assert 1.60 <= res.duration_exponent <= 2.40
    assert res.size_llr_exp["R"] > 0.0 and res.size_llr_exp["p"] < 0.01
    assert res.duration_llr_exp["R"] > 0.0 and res.duration_llr_exp["p"] < 0.01
    assert 1.3 <= res.scaling_exponent_fit <= 2.5
    assert res.scaling_r2 > 0.85
    assert res.scaling_gap < 0.25
    assert res.p_mean_size <= 0.05
    assert res.p_mean_duration <= 0.05


def test_iid_poisson_null_control():
    rng = np.random.default_rng(77)
    p_vals = []
    for seed in range(5):
        g = np.random.default_rng(300 + seed)
        pois = g.poisson(0.5, size=(10, 400)).astype(np.float64)
        rn = neuronal_avalanches(
            pois, threshold=0.0, null_method="time_shuffle",
            n_surrogates=39, rng=seed, signal_class="spikes",
        )
        p_vals.append(rn.p_mean_size)
    assert sum(p <= 0.05 for p in p_vals) <= 2

    big = rng.poisson(0.5, size=(20, 1000)).astype(np.float64)
    rb = neuronal_avalanches(
        big, threshold=0.0, null_method="time_shuffle",
        n_surrogates=0, signal_class="spikes",
    )
    assert not (rb.size_llr_exp["R"] > 0.0 and rb.size_llr_exp["p"] < 0.01)


def test_bounded_discrete_and_continuous_tail_recovery():
    rng = np.random.default_rng(1234)
    # Bounded discrete Zipf(alpha=1.8) on [2, 200].
    grid = np.arange(2, 201, dtype=np.float64)
    pmf = grid ** (-1.8)
    pmf /= pmf.sum()
    sample = rng.choice(grid, size=2000, p=pmf)
    fit_b = _fit_tail_distribution(sample, domain="discrete", x_min=2.0, x_max=200.0, min_count=20)
    assert fit_b["exponent"] == pytest.approx(1.8, abs=0.10)
    assert fit_b["llr_exp"]["R"] > 0.0 and fit_b["llr_exp"]["p"] < 0.01

    # Continuous excess sizes (non-integer) trigger size_domain == "continuous".
    x_cont = rng.exponential(scale=1.0, size=(5, 400))
    rc = neuronal_avalanches(
        x_cont, threshold=1.2, null_method="time_shuffle",
        n_surrogates=5, rng=9, signal_class="lfp",
    )
    assert not rc.is_degenerate
    assert rc.diagnostics["size_domain"] == "continuous"
    assert math.isfinite(rc.size_exponent)
    assert rc.params["surrogate_seed_entropy"] == rc.seed_entropy


def test_degeneracy_json_replay_and_validation_refusals():
    # All-zero activity -> degenerate.
    r0 = neuronal_avalanches(
        np.zeros((2, 40)), threshold=0.0, null_method="time_shuffle",
        n_surrogates=10, rng=3, signal_class="spikes",
    )
    assert r0.is_degenerate and r0.n_avalanches == 0
    assert math.isnan(r0.size_exponent) and r0.p_mean_size is None
    assert r0.diagnostics["reason"] == "insufficient_avalanches"

    # Seed replay and JSON round-trip.
    rng = np.random.default_rng(44)
    arr = rng.poisson(0.7, size=(6, 120)).astype(np.float64)
    r1 = neuronal_avalanches(
        arr, threshold=0.0, min_avalanches=5, null_method="time_shuffle",
        n_surrogates=7, rng=21, signal_class="spikes",
    )
    r2 = neuronal_avalanches(
        arr, threshold=0.0, min_avalanches=5, null_method="time_shuffle",
        n_surrogates=7, rng=r1.seed_entropy, signal_class="spikes",
    )
    assert r1.p_mean_size == r2.p_mean_size
    assert r1.surrogate_summary == r2.surrogate_summary
    payload = json.dumps(r1.to_dict(), allow_nan=True)
    assert json.loads(payload)["n_avalanches"] == r1.n_avalanches

    # Validation refusals.
    ok = rng.poisson(0.7, size=(4, 40)).astype(np.float64)
    bad = [
        lambda: neuronal_avalanches(-ok, null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(pd.DataFrame(ok), null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(np.ma.masked_array(ok), null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok.astype(bool), null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok + 1j, null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(np.zeros((2, 2, 10)), null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok[:, :2], null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok, threshold=-1.0, null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok, size_min=10.0, size_max=5.0, null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok, duration_min=5, duration_max=5, null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok, null_method="circular_shift", n_surrogates=0, signal_class="spikes"),
        lambda: neuronal_avalanches(ok, min_avalanches=1, null_method="time_shuffle", n_surrogates=0, signal_class="spikes"),
    ]
    for fn in bad:
        with pytest.raises(ValueError):
            fn()


def test_cold_import_isolated():
    repo_root = str(Path(jnwb.__file__).resolve().parent.parent)
    code = (
        f"import sys; sys.path.insert(0, {repo_root!r}); "
        "import jnwb._avalanches as m; assert hasattr(m, '_compute_avalanches')"
    )
    res = subprocess.run(
        [sys.executable, "-I", "-c", code],
        check=False, capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stderr


def test_pass1_regressions_ks_zeta_exp_bounds_nonint_and_cumsum():
    from jnwb._avalanches import _disc_pl_ks, _disc_pl_log_sum, _fit_exp_ll

    # P0-1: exact discrete KS sup-norm == 0 on exact population match.
    k = np.arange(1, 51, dtype=np.float64)
    pmf = k ** (-1.8)
    pmf /= pmf.sum()
    counts = np.round(pmf * 100_000).astype(int)
    exact_pop = np.repeat(k, counts)
    ks_val = _disc_pl_ks(exact_pop, 1.8, 1, 50)
    assert ks_val < 1e-4

    # P1-1: bounded discrete span > 200_000 with alpha < 1 stays finite (no zeta NaN).
    lz_sub = _disc_pl_log_sum(0.5, 1, 500_000)
    assert math.isfinite(lz_sub)
    lz_one = _disc_pl_log_sum(1.0, 1, 500_000)
    assert math.isfinite(lz_one)
    # Continuous transition across alpha = 1.0 (both Taylor and exact branches).
    assert abs(_disc_pl_log_sum(1.0 - 1e-8, 1, 500_000) - lz_one) < 1e-4
    assert abs(_disc_pl_log_sum(1.0 - 1e-7, 1, 500_000) - lz_one) < 1e-4
    assert abs(_disc_pl_log_sum(1.0 + 1e-7, 1, 500_000) - lz_one) < 1e-4
    assert abs(_disc_pl_log_sum(1.0 + 1e-8, 1, 500_000) - lz_one) < 1e-4

    # P1-2: wide-range bounded continuous exponential [1.0, 1e6] with Exp(lam=1.0) recovers lam ~ 1.0.
    rng = np.random.default_rng(909)
    exp_s = 1.0 + rng.exponential(scale=1.0, size=2000)
    fit_e = _fit_tail_distribution(exp_s, domain="continuous", x_min=1.0, x_max=1e6, min_count=20)
    assert fit_e["llr_exp"]["R"] < 0.0 and fit_e["llr_exp"]["p"] < 0.01
    ll_wide = _fit_exp_ll(exp_s, domain="continuous", x_min=1.0, x_max=1e6)
    assert np.all(np.isfinite(ll_wide))
    # Pass-2 P1: ultra-wide cutoff (frac ~ 1e-16) and near-uniform (frac = 0.5 - 1e-14).
    ll_ultra = _fit_exp_ll(exp_s, domain="continuous", x_min=1.0, x_max=1e16)
    assert np.all(np.isfinite(ll_ultra))
    near_unif = np.array([1.0, 2.0 - 2e-14], dtype=np.float64)
    ll_nu = _fit_exp_ll(near_unif, domain="continuous", x_min=1.0, x_max=2.0)
    assert np.all(np.isfinite(ll_nu))
    np.testing.assert_allclose(ll_nu, 0.0, atol=1e-12)

    # P1-3: non-integer / < 1 explicit size_min/size_max on discrete domain round consistently.
    grid = np.arange(1, 31, dtype=np.float64)
    pmf_s = grid ** (-1.8)
    pmf_s /= pmf_s.sum()
    samp_d = rng.choice(grid, size=500, p=pmf_s)
    fit_ni = _fit_tail_distribution(samp_d, domain="discrete", x_min=0.5, x_max=10.6, min_count=10)
    assert fit_ni["x_min"] == 1.0 and fit_ni["x_max"] == 10.0 and math.isfinite(fit_ni["exponent"])

    # P1-5: cross-avalanche reduceat avoids cumsum cancellation after a huge event.
    huge_arr = np.array([[1e16, 0.0, 1.0, 0.0, 2.0, 0.0]])
    r_h = neuronal_avalanches(
        huge_arr, threshold=0.0, min_avalanches=2, null_method="time_shuffle",
        n_surrogates=0, signal_class="generic",
    )
    np.testing.assert_allclose(r_h.sizes, [1e16, 1.0, 2.0])

    # P2-5a: huge Python int threshold raises ValueError (not OverflowError).
    with pytest.raises(ValueError):
        neuronal_avalanches(
            np.array([1.0, 0.0, 2.0, 0.0]), threshold=10**400,
            null_method="time_shuffle", n_surrogates=0, signal_class="generic",
        )
