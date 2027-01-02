"""Tests for Permutation Entropy and Jensen-Shannon complexity (jnwb.spectral._perm_entropy)."""

from __future__ import annotations

import itertools
import json
import math

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb.spectral._perm_entropy import _lehmer_codes


def test_lehmer_codes_exact_bijection():
    for order in (2, 3, 4):
        perms = np.asarray(list(itertools.permutations(range(order))), dtype=np.int64)
        codes = _lehmer_codes(perms, order)
        assert np.array_equal(codes, np.arange(math.factorial(order), dtype=np.int64))


def test_pe_analytical_oracles_chaos_and_monotonic_invariance():
    # Strictly increasing ramp: Dirac delta -> H = 0, Q_J = 1, C_JS = 0
    ramp = np.linspace(-2.0, 5.0, 200)
    r_ramp = jnwb.permutation_entropy(
        ramp, order=4, delay=1, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert not r_ramp.is_degenerate
    assert r_ramp.entropy == pytest.approx(0.0, abs=1e-12)
    assert r_ramp.js_divergence == pytest.approx(1.0, abs=1e-12)
    assert r_ramp.statistical_complexity == pytest.approx(0.0, abs=1e-12)
    assert r_ramp.n_patterns_observed == 1
    assert r_ramp.tie_fraction == 0.0
    assert r_ramp.p_entropy is None
    assert r_ramp.z_entropy is None
    assert r_ramp.p_complexity is None
    assert r_ramp.z_complexity is None
    assert r_ramp.surrogate_entropy_mean is None
    assert r_ramp.surrogate_entropy_std is None
    assert r_ramp.surrogate_complexity_mean is None
    assert r_ramp.surrogate_complexity_std is None

    # Exact analytical oracle on a non-degenerate order=2 series:
    # [0, 2, 3, 1, 4] -> (0,2):asc, (2,3):asc, (3,1):desc, (1,4):asc -> p = [3/4, 1/4]
    seq_nd = np.array([0.0, 2.0, 3.0, 1.0, 4.0])
    r_nd = jnwb.permutation_entropy(
        seq_nd, order=2, delay=1, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    p_exp = np.array([0.75, 0.25])
    s_exp = float(-np.sum(p_exp * np.log(p_exp)))
    h_exp = s_exp / math.log(2.0)
    u2 = np.array([0.5, 0.5])
    mid = 0.5 * (p_exp + u2)
    j_exp = float(-np.sum(mid * np.log(mid))) - 0.5 * s_exp - 0.5 * math.log(2.0)
    # N=2: J_max = -0.5*((N+1)/N*ln(N+1) - 2*ln(2N) + ln(N)) = 0.75*ln(4/3)
    q0_exp = 1.0 / (0.75 * math.log(4.0 / 3.0))
    qj_exp = q0_exp * j_exp
    assert np.allclose(r_nd.pattern_probs, p_exp, atol=1e-12)
    assert r_nd.raw_entropy == pytest.approx(s_exp, abs=1e-12)
    assert r_nd.entropy == pytest.approx(h_exp, abs=1e-12)
    assert r_nd.js_divergence == pytest.approx(qj_exp, abs=1e-12)
    assert r_nd.statistical_complexity == pytest.approx(qj_exp * h_exp, abs=1e-12)

    # Boundary order=7 succeeds cleanly
    r_o7 = jnwb.permutation_entropy(
        np.random.default_rng(11).standard_normal(100), order=7, delay=1,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_o7.is_degenerate
    assert len(r_o7.pattern_probs) == math.factorial(7)
    assert np.sum(r_o7.pattern_probs) == pytest.approx(1.0, abs=1e-12)

    # IID white noise: H ~ 1, C_JS ~ 0
    rng = np.random.default_rng(7)
    white = rng.standard_normal(4000)
    r_w = jnwb.permutation_entropy(
        white, order=4, delay=1, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_w.entropy > 0.99
    assert r_w.statistical_complexity < 0.02
    assert np.sum(r_w.pattern_probs) == pytest.approx(1.0, abs=1e-12)

    # Strict monotonic transform invariance (unweighted)
    r_exp = jnwb.permutation_entropy(
        np.exp(0.3 * white[:500]), order=4, delay=1, weighted=False,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_lin = jnwb.permutation_entropy(
        white[:500], order=4, delay=1, weighted=False,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_exp.entropy == pytest.approx(r_lin.entropy, abs=1e-12)
    assert r_exp.statistical_complexity == pytest.approx(r_lin.statistical_complexity, abs=1e-12)

    # Chaotic logistic map r = 4.0 has much higher C_JS than white noise
    x = np.empty(2000, dtype=np.float64)
    x[0] = 0.137
    for t in range(1, x.size):
        x[t] = 4.0 * x[t - 1] * (1.0 - x[t - 1])
    r_log = jnwb.permutation_entropy(
        x, order=4, delay=1, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_log.statistical_complexity > r_w.statistical_complexity + 0.15


def test_pe_weighted_ties_and_surrogates():
    rng = np.random.default_rng(13)
    # Small jitter + rare rising impulses: weighted PE focuses on the rising [0, 1, 2]
    # motif (much lower H) while unweighted PE is dominated by background noise.
    sig = 0.01 * rng.standard_normal(500)
    for k in range(0, 495, 50):
        sig[k : k + 3] = [1.0, 5.0, 10.0]
    r_uw = jnwb.permutation_entropy(
        sig, order=3, delay=1, weighted=False, null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    r_w = jnwb.permutation_entropy(
        sig, order=3, delay=1, weighted=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    assert r_w.entropy < r_uw.entropy - 0.15

    # Exact tie_fraction check on repeating integer sequence [0, 0, 1, 0, 0, 1]
    tied = np.array([0.0, 0.0, 1.0, 0.0, 0.0, 1.0])
    r_tie = jnwb.permutation_entropy(
        tied, order=3, delay=1, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    # All 4 triplets contain two 0s and one 1 -> tie_fraction == 1.0
    assert r_tie.tie_fraction == pytest.approx(1.0)

    # Surrogates (time_shuffle and odd-length phase_randomization) + n_surrogates=1
    t_grid = np.linspace(0.0, 16.0 * np.pi, 255, endpoint=False)
    osc = np.sin(t_grid) + 0.1 * rng.standard_normal(255)
    r_ts = jnwb.permutation_entropy(
        osc, order=4, delay=1, null_method="time_shuffle", n_surrogates=19,
        rng=5, signal_class="lfp",
    )
    assert r_ts.p_entropy is not None and r_ts.p_entropy <= 0.10
    assert r_ts.z_entropy is not None and r_ts.z_entropy < -2.0
    assert r_ts.diagnostics["n_valid_surrogates"] == 19

    r_ft = jnwb.permutation_entropy(
        osc, order=4, delay=1, weighted=True, null_method="phase_randomization",
        n_surrogates=9, rng=5, signal_class="lfp",
    )
    assert r_ft.p_entropy is not None and 0.0 < r_ft.p_entropy <= 1.0
    assert r_ft.p_complexity is not None and 0.0 < r_ft.p_complexity <= 1.0
    assert r_ft.seed_entropy == r_ft.params["surrogate_seed_entropy"]

    r_one = jnwb.permutation_entropy(
        osc, order=4, delay=1, null_method="time_shuffle", n_surrogates=1,
        rng=5, signal_class="lfp",
    )
    assert r_one.surrogate_entropy_std is not None and np.isnan(r_one.surrogate_entropy_std)
    assert r_one.z_entropy is not None and np.isnan(r_one.z_entropy)

    # Even-length phase_randomization exercises Nyquist-preserving branch
    t_even = np.linspace(0.0, 16.0 * np.pi, 256, endpoint=False)
    osc_even = np.sin(t_even) + 0.1 * rng.standard_normal(256)
    r_ft_even = jnwb.permutation_entropy(
        osc_even, order=4, delay=1, weighted=False, null_method="phase_randomization",
        n_surrogates=9, rng=5, signal_class="lfp",
    )
    assert r_ft_even.diagnostics["n_valid_surrogates"] == 9
    assert r_ft_even.p_entropy is not None and 0.0 < r_ft_even.p_entropy <= 1.0

    # Active multi-trial 2-D and mixed flat+active 2-D trials
    tr_a = np.sin(t_even) + 0.05 * rng.standard_normal(256)
    tr_b = rng.standard_normal(256)
    r_a = jnwb.permutation_entropy(
        tr_a, order=3, delay=1, null_method="time_shuffle", n_surrogates=0, signal_class="lfp",
    )
    r_b = jnwb.permutation_entropy(
        tr_b, order=3, delay=1, null_method="time_shuffle", n_surrogates=0, signal_class="lfp",
    )
    r_2d = jnwb.permutation_entropy(
        np.stack([tr_a, tr_b], axis=0), order=3, delay=1,
        null_method="time_shuffle", n_surrogates=0, signal_class="lfp",
    )
    assert r_2d.entropy == pytest.approx(0.5 * (r_a.entropy + r_b.entropy), abs=1e-12)
    assert r_2d.statistical_complexity == pytest.approx(
        0.5 * (r_a.statistical_complexity + r_b.statistical_complexity), abs=1e-12
    )
    r_mix = jnwb.permutation_entropy(
        np.stack([np.full(256, 3.0), tr_a, tr_b], axis=0), order=3, delay=1,
        null_method="time_shuffle", n_surrogates=0, signal_class="lfp",
    )
    assert not r_mix.is_degenerate
    assert r_mix.diagnostics["flat_trial_indices"] == [0]
    assert r_mix.entropy == pytest.approx(r_2d.entropy, abs=1e-12)

    # Replay & strict RFC-8259 JSON
    r_rep = jnwb.permutation_entropy(
        osc, order=4, delay=1, weighted=True, null_method="phase_randomization",
        n_surrogates=9, rng=r_ft.seed_entropy, signal_class="lfp",
    )
    assert r_ft["entropy"] == r_rep["entropy"]
    assert r_ft["p_entropy"] == r_rep["p_entropy"]
    parsed = json.loads(json.dumps(r_ft.to_dict(), allow_nan=False))
    assert parsed["entropy"] == pytest.approx(r_ft.entropy)


def test_pe_degenerate_zero_weight_extreme_scales_and_sterbenz():
    r_flat = jnwb.permutation_entropy(
        np.full((2, 60), 4.0), null_method="time_shuffle", n_surrogates=5,
        rng=0, signal_class="lfp",
    )
    assert r_flat.is_degenerate
    assert r_flat.diagnostics["reason"] == "all_trials_flat"
    assert np.isnan(r_flat.entropy)

    # Periodic signal with period == delay yields zero variance in every weighted tuple
    for per in (np.tile([0.0, 1.0], 20), np.tile([0.0, 0.1, 1.0], 10)):
        delay_p = 2 if np.unique(per).size == 2 else 3
        r_zw = jnwb.permutation_entropy(
            per, order=3, delay=delay_p, weighted=True, null_method="time_shuffle",
            n_surrogates=0, signal_class="generic",
        )
        assert r_zw.is_degenerate
        assert r_zw.diagnostics["reason"] == "all_trials_zero_weight"
        assert r_zw.diagnostics["zero_weight_trial_indices"] == [0]

    # Extreme scales (1e±200, ±1.5e308) and Sterbenz quantized offset invariance
    rng = np.random.default_rng(23)
    base = rng.standard_normal(200)
    r_base = jnwb.permutation_entropy(
        base, order=4, delay=1, weighted=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    for scale in (1e-200, 1e200):
        r_s = jnwb.permutation_entropy(
            base * scale, order=4, delay=1, weighted=True,
            null_method="time_shuffle", n_surrogates=0, signal_class="generic",
        )
        assert r_s.entropy == pytest.approx(r_base.entropy, abs=1e-12)
        assert r_s.statistical_complexity == pytest.approx(
            r_base.statistical_complexity, abs=1e-12
        )

    r_big = jnwb.permutation_entropy(
        np.where(base >= 0.0, 1.5e308, -1.5e308),
        order=4, delay=1, weighted=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert not r_big.is_degenerate
    assert np.isfinite(r_big.entropy)

    x_off = 1e8 + 1e-7 * base
    r_off = jnwb.permutation_entropy(
        x_off, order=4, delay=1, weighted=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    r_ref = jnwb.permutation_entropy(
        x_off - 1e8, order=4, delay=1, weighted=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_off.entropy == pytest.approx(r_ref.entropy, abs=1e-12)


def test_pe_validation_errors():
    x = np.random.default_rng(0).standard_normal(40)
    with pytest.raises(TypeError):
        jnwb.permutation_entropy(x)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.permutation_entropy(
            x, null_method="time_shuffle", n_surrogates=0, rng=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, order=1, null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, order=8, null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, order=True, null_method="time_shuffle", n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, delay=0, null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, weighted=1, null_method="time_shuffle", n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, null_method="bad", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x, null_method="time_shuffle", n_surrogates=-1)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x[:4], order=4, delay=1, null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(np.ma.array(x), null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(pd.DataFrame({"a": x}), null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.permutation_entropy(x.astype(np.complex128), null_method="time_shuffle", n_surrogates=0)
    bad = x.copy()
    bad[0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.permutation_entropy(bad, null_method="time_shuffle", n_surrogates=0)
