"""Deterministic checks of pooled_laminar_contrast and resample_to_crossover_grid.

Each numeric check compares the library with an independent direct implementation written
here (scipy.stats, explicit loops, or plain enumeration). The Monte Carlo calibration and
localization runs are not in this file.
"""

from __future__ import annotations

import inspect
import itertools
import math

import numpy as np
import pytest
from scipy import stats

import jnwb
from jnwb import pooled_laminar_contrast, resample_to_crossover_grid

RTOL = 1e-12


# ---------------------------------------------------------------- direct implementations


def _direct_t(values):
    """|one-sample t| of finite values; 0 or inf when the values are all equal."""
    v = np.asarray(values, dtype=float)
    if np.all(v == v[0]):
        return 0.0 if v[0] == 0 else math.inf
    return abs(v.mean()) / (v.std(ddof=1) / math.sqrt(v.size))


def _direct_holm(p):
    """Holm step-down adjustment, by explicit loop over sorted p values."""
    p = [x for x in p if np.isfinite(x)]
    m = len(p)
    order = sorted(p)
    out_sorted = []
    running = 0.0
    for j, value in enumerate(order):
        running = max(running, min(1.0, (m - j) * value))
        out_sorted.append(running)
    lookup = {}
    for value, adj in zip(order, out_sorted):
        lookup.setdefault(value, adj)
    return [lookup[x] for x in p]


def _direct_effects(a, b):
    """Per probe, mean a minus mean b over finite trials at each bin; NaN when absent."""
    n_probes, n_bins = len(a), a[0].shape[1]
    eff = np.full((n_probes, n_bins), np.nan)
    for i in range(n_probes):
        for d in range(n_bins):
            fa = a[i][np.isfinite(a[i][:, d]), d]
            fb = b[i][np.isfinite(b[i][:, d]), d]
            if fa.size and fb.size:
                eff[i, d] = fa.mean() - fb.mean()
    return eff


def _direct_t_per_bin(units):
    """T_d for unit effects (units x bins), with NaN absent, per bin from finite values."""
    n_bins = units.shape[1]
    out = np.full(n_bins, np.nan)
    for d in range(n_bins):
        v = units[np.isfinite(units[:, d]), d]
        if v.size >= 2:
            out[d] = _direct_t(v)
    return out


def _data(n_probes, n_a, n_b, n_bins, seed, shift=0.4):
    rng = np.random.default_rng(seed)
    a, b = [], []
    for i in range(n_probes):
        a.append(rng.normal(size=(n_a, n_bins)) + shift * (i % 3 - 1))
        b.append(rng.normal(size=(n_b, n_bins)))
    return a, b


# ---------------------------------------------------------------- signature and exports


def test_rng_is_required_and_public_names_exported():
    sig = inspect.signature(pooled_laminar_contrast)
    assert sig.parameters["rng"].default is inspect.Parameter.empty
    assert list(sig.parameters) == [
        "a", "b", "probe_ids", "n_shuffles", "rng", "unit_ids", "null",
    ]
    assert sig.parameters["null"].default == "units"
    assert "pooled_laminar_contrast" in jnwb.__all__
    assert "resample_to_crossover_grid" in jnwb.__all__
    assert "PooledLaminarContrastResult" in jnwb.__all__
    assert jnwb.PooledLaminarContrastResult.__name__ == "PooledLaminarContrastResult"


def test_tie_tolerance_is_the_permutation_module_constant():
    from jnwb.laminar import _pooled
    from jnwb.permutation import _TIE_RTOL

    assert _pooled._TIE_RTOL is _TIE_RTOL


def test_unknown_null_and_bad_n_shuffles_are_refused():
    a, b = _data(2, 3, 3, 2, 0)
    with pytest.raises(ValueError, match="null"):
        pooled_laminar_contrast(a, b, [0, 1], 10, 0, null="cluster")
    with pytest.raises(ValueError, match="n_shuffles"):
        pooled_laminar_contrast(a, b, [0, 1], 0, 0)


# ---------------------------------------------------------------- Counting


def test_counting_noise_free_positive_shifts():
    n, k, n_bins = 6, 4, 3
    a = [np.full((4, n_bins), 1.0 if i < k else 0.0) for i in range(n)]
    b = [np.zeros((4, n_bins)) for _ in range(n)]
    res = pooled_laminar_contrast(a, b, list(range(n)), 100, 0)
    assert np.all(res.n_positive == k)
    assert np.all(res.n_negative == 0)
    assert np.all(res.n_dropped == n - k)
    assert np.all(res.n_d == n)


def test_counting_negative_and_ties_are_reported():
    a = [np.full((3, 2), 1.0), np.full((3, 2), -2.0), np.zeros((3, 2)), np.full((3, 2), 1.0)]
    b = [np.zeros((3, 2)) for _ in range(4)]
    res = pooled_laminar_contrast(a, b, ["p0", "p1", "p2", "p3"], 100, 0)
    assert np.all(res.n_positive == 2)
    assert np.all(res.n_negative == 1)
    assert np.all(res.n_dropped == 1)


# ---------------------------------------------------------------- Numerics


def test_sign_test_matches_binomtest_and_holm_matches_loop():
    rng = np.random.default_rng(3)
    n, n_bins = 8, 4
    a = [rng.normal(size=(5, n_bins)) + np.array([0.6, -0.2, 0.0, 1.0]) * (i % 2) for i in range(n)]
    b = [rng.normal(size=(5, n_bins)) for _ in range(n)]
    res = pooled_laminar_contrast(a, b, list(range(n)), 100, 0)
    eff = _direct_effects(a, b)
    raw = np.full(n_bins, np.nan)
    for d in range(n_bins):
        pos = int(np.sum(eff[:, d] > 0))
        neg = int(np.sum(eff[:, d] < 0))
        assert pos + neg >= 1
        raw[d] = stats.binomtest(pos, pos + neg, 0.5).pvalue
    assert np.allclose(res.sign_p, raw, rtol=RTOL, atol=0)
    assert np.allclose(res.sign_p_holm, _direct_holm(raw), rtol=RTOL, atol=0)


def test_units_null_p_matches_all_64_flips_at_n6():
    n, n_bins = 6, 3
    a, b = _data(n, 4, 4, n_bins, 11, shift=0.8)
    res = pooled_laminar_contrast(a, b, list(range(n)), 100, 0, null="units")
    assert res.enumerated and res.n_resamples == 64
    eff = _direct_effects(a, b)
    t_obs = _direct_t_per_bin(eff)
    t_star = []
    for bits in itertools.product([1.0, -1.0], repeat=n):
        flipped = eff * np.asarray(bits)[:, None]
        t_star.append(np.nanmax(_direct_t_per_bin(flipped)))
    t_star = np.asarray(t_star)
    expected = np.array([np.sum(t_star >= t_obs[d]) / 64 for d in range(n_bins)])
    assert np.allclose(res.magnitude_p, expected, rtol=RTOL, atol=0)
    assert np.allclose(res.magnitude_t, t_obs, rtol=RTOL, atol=0)


def test_trials_null_p_matches_all_4900_joint_splits():
    n_bins = 3
    a, b = _data(2, 4, 4, n_bins, 5, shift=0.5)
    res = pooled_laminar_contrast(a, b, [0, 1], 5000, 0, null="trials")
    assert res.enumerated and res.n_resamples == 4900
    stacked = [np.vstack([a[i], b[i]]) for i in range(2)]
    splits = list(itertools.combinations(range(8), 4))
    t_star = []
    t_obs = None
    for s0 in splits:
        for s1 in splits:
            effs = []
            for i, chosen in enumerate((s0, s1)):
                mask = np.zeros(8, dtype=bool)
                mask[list(chosen)] = True
                effs.append(stacked[i][mask].mean(axis=0) - stacked[i][~mask].mean(axis=0))
            units = np.vstack(effs)
            t = _direct_t_per_bin(units)
            if s0 == tuple(range(4)) and s1 == tuple(range(4)):
                t_obs = t
            t_star.append(np.max(t))
    t_star = np.asarray(t_star)
    assert t_obs is not None
    expected = np.array([np.sum(t_star >= t_obs[d]) / 4900 for d in range(n_bins)])
    assert np.allclose(res.magnitude_p, expected, rtol=RTOL, atol=0)
    assert np.allclose(res.magnitude_t, t_obs, rtol=RTOL, atol=0)


def test_magnitude_t_matches_ttest_on_unequal_n_d():
    n_bins = 4
    a, b = _data(7, 5, 5, n_bins, 21, shift=0.5)
    # Knock out trials so that the number of present units differs across bins.
    a[0][:, 1] = np.nan
    a[3][:, 2] = np.nan
    b[5][:, 2] = np.nan
    a[6][:4, 3] = np.nan
    res = pooled_laminar_contrast(a, b, list(range(7)), 100, 0)
    eff = _direct_effects(a, b)
    assert len(set(res.n_d.tolist())) > 1
    for d in range(n_bins):
        v = eff[np.isfinite(eff[:, d]), d]
        assert res.n_d[d] == v.size
        expected = abs(stats.ttest_1samp(v, 0.0).statistic)
        assert res.magnitude_t[d] == pytest.approx(expected, rel=RTOL)


def test_random_resample_p_matches_direct_units():
    n, n_bins, n_shuffles, seed = 10, 3, 200, 7
    a, b = _data(n, 4, 4, n_bins, 31, shift=0.3)
    res = pooled_laminar_contrast(a, b, list(range(n)), n_shuffles, seed, null="units")
    assert not res.enumerated and res.n_resamples == n_shuffles
    eff = _direct_effects(a, b)
    t_obs = _direct_t_per_bin(eff)
    rng = np.random.default_rng(seed)
    signs = 1.0 - 2.0 * rng.integers(0, 2, size=(n_shuffles, n))
    t_star = np.array([np.nanmax(_direct_t_per_bin(eff * s[:, None])) for s in signs])
    expected = np.array([(1 + np.sum(t_star >= t_obs[d])) / (1 + n_shuffles) for d in range(n_bins)])
    assert np.allclose(res.magnitude_p, expected, rtol=RTOL, atol=0)


def test_random_resample_p_matches_direct_trials():
    n_bins, n_shuffles, seed = 3, 300, 9
    a, b = _data(2, 4, 4, n_bins, 41, shift=0.5)
    res = pooled_laminar_contrast(a, b, [0, 1], n_shuffles, seed, null="trials")
    assert not res.enumerated
    stacked = [np.vstack([a[i], b[i]]) for i in range(2)]
    t_obs = _direct_t_per_bin(np.vstack([
        stacked[0][:4].mean(0) - stacked[0][4:].mean(0),
        stacked[1][:4].mean(0) - stacked[1][4:].mean(0),
    ]))
    rng = np.random.default_rng(seed)
    t_star = []
    for _ in range(n_shuffles):
        effs = []
        for i in range(2):
            perm = rng.permutation(8)
            mask = np.zeros(8, dtype=bool)
            mask[perm[:4]] = True
            effs.append(stacked[i][mask].mean(0) - stacked[i][~mask].mean(0))
        t_star.append(np.max(_direct_t_per_bin(np.vstack(effs))))
    t_star = np.asarray(t_star)
    expected = np.array([(1 + np.sum(t_star >= t_obs[d])) / (1 + n_shuffles) for d in range(n_bins)])
    assert np.allclose(res.magnitude_p, expected, rtol=RTOL, atol=0)


# ---------------------------------------------------------------- Edge rules


def test_bin_with_one_unit_gives_nan_and_leaves_families():
    n, n_bins = 5, 3
    a, b = _data(n, 4, 4, n_bins, 51, shift=0.5)
    for i in (0, 1, 3, 4):
        a[i][:, 1] = np.nan
    full = pooled_laminar_contrast(a, b, list(range(n)), 100, 0)
    assert full.n_d[1] == 1
    assert np.isnan(full.effect[1])
    assert np.isnan(full.magnitude_p[1]) and np.isnan(full.sign_p[1])
    assert np.isnan(full.magnitude_t[1]) and np.isnan(full.sign_p_holm[1])
    keep = [0, 2]
    reduced = pooled_laminar_contrast(
        [x[:, keep] for x in a], [x[:, keep] for x in b], list(range(n)), 100, 0
    )
    assert np.allclose(full.magnitude_p[keep], reduced.magnitude_p, rtol=RTOL, atol=0)
    assert np.allclose(full.sign_p[keep], reduced.sign_p, rtol=RTOL, atol=0)
    assert np.allclose(full.sign_p_holm[keep], reduced.sign_p_holm, rtol=RTOL, atol=0)


def test_all_zero_bin_has_t_zero_p_one_and_no_sign_p():
    n, n_bins = 5, 3
    a, b = _data(n, 4, 4, n_bins, 61, shift=0.5)
    for i in range(n):
        a[i][:, 1] = b[i][:, 1]
    res = pooled_laminar_contrast(a, b, list(range(n)), 100, 0)
    assert res.magnitude_t[1] == 0.0
    assert res.magnitude_p[1] == 1.0
    assert np.isnan(res.sign_p[1]) and np.isnan(res.sign_p_holm[1])
    assert res.n_dropped[1] == n
    # The zero bin leaves the Holm family: the other bins adjust as if it were not there.
    reduced = pooled_laminar_contrast(
        [x[:, [0, 2]] for x in a], [x[:, [0, 2]] for x in b], list(range(n)), 100, 0
    )
    # Holm at m=2 and m=3 differ only where an adjusted p is below 1.
    assert np.any(reduced.sign_p_holm < 1.0)
    assert np.allclose(res.sign_p_holm[[0, 2]], reduced.sign_p_holm, rtol=RTOL, atol=0)
    assert np.allclose(res.sign_p[[0, 2]], reduced.sign_p, rtol=RTOL, atol=0)


def test_tiny_unit_effects_do_not_underflow_into_nan_or_inf():
    # Squared deviations of 1e-200 underflow to zero. Bin 0 has effects -1e-200 and 1e-200
    # (mean 0, T 0); bins 1 and 2 have effects 1e-200 and 2e-200 (T 3, as for [1, 2]).
    a = [
        np.tile([-1e-200, 1e-200, 1e-200], (4, 1)),
        np.tile([1e-200, 2e-200, 2e-200], (4, 1)),
    ]
    b = [np.zeros((4, 3)), np.zeros((4, 3))]
    res = pooled_laminar_contrast(a, b, [0, 1], 100, 0)
    assert res.magnitude_t[0] == 0.0
    assert res.magnitude_t[1] == pytest.approx(_direct_t([1.0, 2.0]), rel=RTOL)
    assert res.magnitude_t[2] == pytest.approx(_direct_t([1.0, 2.0]), rel=RTOL)
    assert np.all(np.isfinite(res.magnitude_p))


def test_constant_nonzero_bin_alone_at_n6_has_inf_t_and_two_over_64():
    n = 6
    a = [np.full((4, 1), 0.5) for _ in range(n)]
    b = [np.zeros((4, 1)) for _ in range(n)]
    res = pooled_laminar_contrast(a, b, list(range(n)), 100, 0)
    assert res.enumerated and res.n_resamples == 64
    assert np.isinf(res.magnitude_t[0])
    assert res.magnitude_p[0] == pytest.approx(2 / 64, rel=RTOL)
    assert res.sign_p[0] == pytest.approx(2.0 ** (1 - n), rel=RTOL)
    assert res.sign_p_holm[0] == pytest.approx(2.0 ** (1 - n), rel=RTOL)


def test_trials_null_zero_splits_give_zero_t_and_match_enumeration():
    rng = np.random.default_rng(71)
    # Column 0 holds two ones per condition in each unit, so the identity split and every
    # split with two ones per condition give a zero effect at bin 0.
    a = [np.column_stack([[1.0, 1.0, 0.0, 0.0], rng.integers(0, 2, 4).astype(float)]) for _ in range(2)]
    b = [np.column_stack([[1.0, 1.0, 0.0, 0.0], rng.integers(0, 2, 4).astype(float)]) for _ in range(2)]
    res = pooled_laminar_contrast(a, b, [0, 1], 5000, 0, null="trials")
    stacked = [np.vstack([a[i], b[i]]) for i in range(2)]
    splits = list(itertools.combinations(range(8), 4))
    zero_splits = 0
    t_obs = None
    t_star = []
    for s0 in splits:
        for s1 in splits:
            effs = []
            for i, chosen in enumerate((s0, s1)):
                mask = np.zeros(8, dtype=bool)
                mask[list(chosen)] = True
                effs.append(stacked[i][mask].mean(0) - stacked[i][~mask].mean(0))
            units = np.vstack(effs)
            t = _direct_t_per_bin(units)
            if np.all(units == 0, axis=0).any():
                zero_splits += 1
            if s0 == tuple(range(4)) and s1 == tuple(range(4)):
                t_obs = t
            t_star.append(np.max(t))
    assert zero_splits > 0
    t_star = np.asarray(t_star)
    expected = np.array([np.sum(t_star >= t_obs[d]) / 4900 for d in range(2)])
    assert np.allclose(res.magnitude_p, expected, rtol=RTOL, atol=0)


def test_nan_trial_present_under_units_absent_under_trials():
    a, b = _data(3, 4, 4, 2, 81)
    a[0][2, 1] = np.nan
    res_units = pooled_laminar_contrast(a, b, [0, 1, 2], 100, 0, null="units")
    assert res_units.n_d[1] == 3
    res_trials = pooled_laminar_contrast(a, b, [0, 1, 2], 100, 0, null="trials")
    assert res_trials.n_d[1] == 2


def test_probe_with_one_condition_all_nan_is_absent_under_both_nulls():
    a, b = _data(3, 4, 4, 2, 91)
    a[0][:, 0] = np.nan
    for null in ("units", "trials"):
        res = pooled_laminar_contrast(a, b, [0, 1, 2], 100, 0, null=null)
        assert res.n_d[0] == 2
        assert res.n_d[1] == 3
    eff = _direct_effects(a, b)
    assert int(np.sum(np.isfinite(eff[:, 0]))) == 2


# ---------------------------------------------------------------- Units with several probes


def test_unit_effect_is_mean_of_its_probes_and_counts_units():
    rng = np.random.default_rng(101)
    n_units, n_bins = 4, 3
    a, b, probe_ids, unit_ids = [], [], [], []
    for u in range(n_units):
        for p in range(2):
            a.append(rng.normal(size=(4, n_bins)) + 0.5 * u)
            b.append(rng.normal(size=(4, n_bins)))
            probe_ids.append(f"u{u}p{p}")
            unit_ids.append(f"u{u}")
    res = pooled_laminar_contrast(a, b, probe_ids, 100, 0, unit_ids=unit_ids)
    assert np.all(res.n_d == n_units)
    eff = _direct_effects(a, b)
    units = np.vstack([eff[2 * u:2 * u + 2].mean(axis=0) for u in range(n_units)])
    expected = _direct_t_per_bin(units)
    assert np.allclose(res.magnitude_t, expected, rtol=RTOL, atol=0)


def test_trials_null_shares_one_permutation_per_unit():
    rng = np.random.default_rng(111)
    n_units, n_bins, n_shuffles, seed = 3, 2, 150, 13
    a, b, probe_ids, unit_ids = [], [], [], []
    for u in range(n_units):
        for p in range(2):
            a.append(rng.normal(size=(4, n_bins)))
            b.append(rng.normal(size=(4, n_bins)))
            probe_ids.append(f"u{u}p{p}")
            unit_ids.append(u)
    res = pooled_laminar_contrast(a, b, probe_ids, n_shuffles, seed, unit_ids=unit_ids, null="trials")
    stacked = [np.vstack([a[i], b[i]]) for i in range(len(a))]

    def unit_effects(masks):
        out = []
        for u in range(n_units):
            rows = []
            for i in (2 * u, 2 * u + 1):
                m = masks[u]
                rows.append(stacked[i][m].mean(0) - stacked[i][~m].mean(0))
            out.append(np.mean(rows, axis=0))
        return np.vstack(out)

    identity = [np.arange(8) < 4 for _ in range(n_units)]
    t_obs = _direct_t_per_bin(unit_effects(identity))
    rng = np.random.default_rng(seed)
    t_star = []
    for _ in range(n_shuffles):
        masks = []
        for _u in range(n_units):
            m = np.zeros(8, dtype=bool)
            m[rng.permutation(8)[:4]] = True
            masks.append(m)
        t_star.append(np.max(_direct_t_per_bin(unit_effects(masks))))
    t_star = np.asarray(t_star)
    expected = np.array([(1 + np.sum(t_star >= t_obs[d])) / (1 + n_shuffles) for d in range(n_bins)])
    assert np.allclose(res.magnitude_p, expected, rtol=RTOL, atol=0)


def test_unequal_trials_within_unit_refused_under_trials_only():
    a = [np.zeros((4, 2)), np.zeros((3, 2))]
    b = [np.zeros((4, 2)), np.zeros((4, 2))]
    with pytest.raises(ValueError, match="trial"):
        pooled_laminar_contrast(a, b, ["p0", "p1"], 100, 0, unit_ids=["u", "u"], null="trials")
    res = pooled_laminar_contrast(
        [np.ones((4, 2)), np.full((3, 2), 2.0)],
        b, ["p0", "p1"], 100, 0, unit_ids=["u", "u"], null="units",
    )
    assert np.all(res.n_d == 1)
    assert res.n_resamples == 0


# ---------------------------------------------------------------- resample_to_crossover_grid


def test_resample_matches_np_interp_and_masks_outside_support():
    rng = np.random.default_rng(121)
    depths = [np.arange(0.0, 1000.0, 100.0), np.arange(50.0, 1250.0, 100.0)]
    profiles = [rng.normal(size=d.size) for d in depths]
    crossovers = np.array([430.0, 610.0])
    grid = np.arange(-600.0, 601.0, 37.5)
    values, n_support = resample_to_crossover_grid(profiles, depths, crossovers, grid)
    assert values.shape == (2, grid.size)
    assert n_support.shape == (grid.size,)
    for i in range(2):
        rel = depths[i] - crossovers[i]
        inside = (grid >= rel[0]) & (grid <= rel[-1])
        assert np.all(np.isnan(values[i, ~inside]))
        assert np.allclose(
            values[i, inside], np.interp(grid[inside], rel, profiles[i]), rtol=RTOL, atol=0
        )
    direct = np.array([
        sum(1 for i in range(2) if depths[i][0] - crossovers[i] <= g <= depths[i][-1] - crossovers[i])
        for g in grid
    ])
    assert np.array_equal(n_support, direct)


def test_resample_refuses_bad_depths():
    with pytest.raises(ValueError, match="strictly increasing"):
        resample_to_crossover_grid([np.ones(3)], [np.array([0.0, 100.0, 50.0])], [0.0], [0.0])
    with pytest.raises(ValueError, match="at least two"):
        resample_to_crossover_grid([np.ones(1)], [np.array([0.0])], [0.0], [0.0])
