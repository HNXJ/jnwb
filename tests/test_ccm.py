"""Tests for convergent_cross_mapping (jnwb.connectivity._ccm)."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

import jnwb


def _coupled_logistic(
    n_steps: int, *, b_xy: float = 0.0, b_yx: float = 0.0, burn_in: int = 200
) -> tuple[np.ndarray, np.ndarray]:
    """Simulate coupled logistic maps where ``b_xy`` drives ``X -> Y`` and ``b_yx`` ``Y -> X``."""
    x = 0.4
    y = 0.2
    xs = np.empty(n_steps + burn_in, dtype=np.float64)
    ys = np.empty(n_steps + burn_in, dtype=np.float64)
    for t in range(n_steps + burn_in):
        xs[t] = x
        ys[t] = y
        x_next = x * (3.8 - 3.8 * x - b_yx * y)
        y_next = y * (3.5 - 3.5 * y - b_xy * x)
        x, y = x_next, y_next
    return xs[burn_in:], ys[burn_in:]


def _ar1_2d(rng: np.random.Generator, n_trials: int, n_samples: int, phi: float = 0.7) -> np.ndarray:
    out = np.zeros((n_trials, n_samples), dtype=np.float64)
    out[:, 0] = rng.standard_normal(n_trials)
    for t in range(1, n_samples):
        out[:, t] = phi * out[:, t - 1] + math.sqrt(1.0 - phi * phi) * rng.standard_normal(n_trials)
    return out


def test_ccm_unidirectional_coupled_logistic_map():
    x, y = _coupled_logistic(400, b_xy=0.1, b_yx=0.0)
    res = jnwb.convergent_cross_mapping(
        x, y, embed_dim=2, delay=1, library_sizes=[20, 60, 120, 240, 399],
        n_lib_samples=15, theiler_radius=1,
        null_method="phase_randomization", n_surrogates=39, rng=17,
        signal_class="generic",
    )
    assert not res.is_degenerate
    assert res.x_to_y > 0.75
    assert res.convergence_x_to_y > 0.15
    assert res.net > 0.30
    assert res.p_x_to_y is not None and res.p_x_to_y <= 0.05
    assert res.p_convergence_x_to_y is not None and res.p_convergence_x_to_y <= 0.05
    assert res.rho_x_to_y_std[-1] == 0.0
    assert res.rho_y_to_x_std[-1] == 0.0
    assert res.seed_entropy == res.params["surrogate_seed_entropy"]

    # DictAccessMixin
    assert "x_to_y" in res
    assert res.get("x_to_y") == res.x_to_y
    assert res.get("missing_key", -1) == -1
    with pytest.raises(KeyError):
        _ = res["missing_key"]

    # RNG replay & strict RFC-8259 JSON
    rep = jnwb.convergent_cross_mapping(
        x, y, embed_dim=2, delay=1, library_sizes=[20, 60, 120, 240, 399],
        n_lib_samples=15, theiler_radius=1,
        null_method="phase_randomization", n_surrogates=39, rng=res.seed_entropy,
        signal_class="generic",
    )
    assert res["x_to_y"] == rep["x_to_y"]
    assert res["p_x_to_y"] == rep["p_x_to_y"]
    parsed = json.loads(json.dumps(res.to_dict(), allow_nan=False))
    assert parsed["x_to_y"] == pytest.approx(res.x_to_y)


def test_ccm_bidirectional_coupled_logistic_map():
    x, y = _coupled_logistic(400, b_xy=0.2, b_yx=0.1)
    res = jnwb.convergent_cross_mapping(
        x, y, embed_dim=2, delay=1, library_sizes=[30, 100, 200, 399],
        n_lib_samples=10, theiler_radius=1,
        null_method="circular_shift", n_surrogates=39, rng=23,
        signal_class="generic",
    )
    assert not res.is_degenerate
    assert res.x_to_y > 0.60
    assert res.y_to_x > 0.60
    assert res.p_x_to_y is not None and res.p_x_to_y <= 0.05
    assert res.p_y_to_x is not None and res.p_y_to_x <= 0.05


def test_ccm_uncoupled_ar1_null_calibration():
    for method in ("phase_randomization", "circular_shift"):
        n_sig_xy = 0
        n_sig_yx = 0
        for seed in (101, 102, 103, 104, 105):
            rng = np.random.default_rng(seed)
            x = _ar1_2d(rng, 1, 250, phi=0.7)[0]
            y = _ar1_2d(rng, 1, 250, phi=0.7)[0]
            res = jnwb.convergent_cross_mapping(
                x, y, embed_dim=3, delay=1, n_lib_samples=6,
                null_method=method, n_surrogates=39, rng=seed,
                signal_class="lfp",
            )
            assert not res.is_degenerate
            if res.p_x_to_y is not None and res.p_x_to_y <= 0.05:
                n_sig_xy += 1
            if res.p_y_to_x is not None and res.p_y_to_x <= 0.05:
                n_sig_yx += 1
        assert n_sig_xy <= 1
        assert n_sig_yx <= 1


def test_ccm_multitrial_surrogates_and_non_straddling():
    n_trials, n_samples = 8, 60
    xs = np.empty((n_trials, n_samples), dtype=np.float64)
    ys = np.empty((n_trials, n_samples), dtype=np.float64)
    for r in range(n_trials):
        xr, yr = _coupled_logistic(n_samples, b_xy=0.15, b_yx=0.0, burn_in=200 + 17 * r)
        xs[r] = xr
        ys[r] = yr

    r_tr = jnwb.convergent_cross_mapping(
        xs, ys, embed_dim=2, delay=1, n_lib_samples=6,
        null_method="trial_shuffle", n_surrogates=19, rng=5,
        signal_class=("lfp", "lfp"),
    )
    assert not r_tr.is_degenerate
    assert r_tr.n_manifold_points == n_trials * (n_samples - 1)
    assert r_tr.x_to_y > 0.70
    assert r_tr.p_x_to_y is not None and r_tr.p_x_to_y <= 0.05

    r_ts = jnwb.convergent_cross_mapping(
        xs, ys, embed_dim=2, delay=1, n_lib_samples=6,
        null_method="time_shuffle", n_surrogates=19, rng=5,
        signal_class="generic",
    )
    assert not r_ts.is_degenerate
    assert r_ts.p_x_to_y is not None and r_ts.p_x_to_y <= 0.05

    # n_surrogates=0 and n_surrogates=1
    r_0 = jnwb.convergent_cross_mapping(
        xs[0], ys[0], embed_dim=2, delay=1, n_lib_samples=3,
        null_method="circular_shift", n_surrogates=0, signal_class="generic",
    )
    assert r_0.p_x_to_y is None and r_0.z_x_to_y is None
    assert r_0.surrogate_x_to_y_mean is None and r_0.surrogate_x_to_y_std is None

    r_1 = jnwb.convergent_cross_mapping(
        xs[0], ys[0], embed_dim=2, delay=1, n_lib_samples=3,
        null_method="circular_shift", n_surrogates=1, rng=3, signal_class="generic",
    )
    assert r_1.surrogate_x_to_y_std is not None and np.isnan(r_1.surrogate_x_to_y_std)
    assert r_1.z_x_to_y is not None and np.isnan(r_1.z_x_to_y)


def test_ccm_duplicate_ties_scale_invariance_sterbenz_and_degeneracy():
    # Periodic signal creates exact duplicate manifold states (d1 == 0.0).
    t = np.arange(120, dtype=np.float64)
    x_per = np.sin(2.0 * math.pi * t / 12.0)
    y_per = np.cos(2.0 * math.pi * t / 12.0)
    r_per = jnwb.convergent_cross_mapping(
        x_per, y_per, embed_dim=2, delay=1, n_lib_samples=4, theiler_radius=1,
        null_method="circular_shift", n_surrogates=0, signal_class="generic",
    )
    assert not r_per.is_degenerate
    assert np.isfinite(r_per.x_to_y) and r_per.x_to_y > 0.99

    x, y = _coupled_logistic(150, b_xy=0.1, b_yx=0.0)
    r_base = jnwb.convergent_cross_mapping(
        x, y, embed_dim=2, delay=1, n_lib_samples=5,
        null_method="circular_shift", n_surrogates=0, rng=9, signal_class="generic",
    )
    for sc in (1e-200, 1e200):
        rs = jnwb.convergent_cross_mapping(
            x * sc, y * sc, embed_dim=2, delay=1, n_lib_samples=5,
            null_method="circular_shift", n_surrogates=0, rng=9, signal_class="generic",
        )
        assert rs.x_to_y == pytest.approx(r_base.x_to_y, abs=1e-12)
        assert rs.y_to_x == pytest.approx(r_base.y_to_x, abs=1e-12)

    r_unit = jnwb.convergent_cross_mapping(
        np.where(x >= 0.5, 1.0, -1.0), np.where(y >= 0.5, 1.0, -1.0),
        embed_dim=2, delay=1, n_lib_samples=4,
        null_method="circular_shift", n_surrogates=0, rng=9, signal_class="generic",
    )
    r_big = jnwb.convergent_cross_mapping(
        np.where(x >= 0.5, 1.5e308, -1.5e308), np.where(y >= 0.5, 1.5e308, -1.5e308),
        embed_dim=2, delay=1, n_lib_samples=4,
        null_method="circular_shift", n_surrogates=0, rng=9, signal_class="generic",
    )
    assert r_big.x_to_y == pytest.approx(r_unit.x_to_y, abs=1e-12)

    x_off = 1e8 + 1e-7 * x
    y_off = 1e8 + 1e-7 * y
    r_off = jnwb.convergent_cross_mapping(
        x_off, y_off, embed_dim=2, delay=1, n_lib_samples=5,
        null_method="circular_shift", n_surrogates=0, rng=9, signal_class="generic",
    )
    r_ref = jnwb.convergent_cross_mapping(
        x_off - 1e8, y_off - 1e8, embed_dim=2, delay=1, n_lib_samples=5,
        null_method="circular_shift", n_surrogates=0, rng=9, signal_class="generic",
    )
    assert r_off.x_to_y == pytest.approx(r_ref.x_to_y, abs=1e-12)

    r_const = jnwb.convergent_cross_mapping(
        np.full(80, 3.0), y[:80], embed_dim=2, delay=1,
        null_method="circular_shift", n_surrogates=5, signal_class="generic",
    )
    assert r_const.is_degenerate
    assert r_const.diagnostics["reason"] == "constant_signal"
    assert np.isnan(r_const.x_to_y)
    assert r_const.p_x_to_y is None


def test_ccm_validation_errors():
    rng = np.random.default_rng(0)
    x = rng.standard_normal(60)
    y = rng.standard_normal(60)

    with pytest.raises(TypeError):
        jnwb.convergent_cross_mapping(x, y, signal_class="generic")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.convergent_cross_mapping(
            x, y, null_method="circular_shift", n_surrogates=0,
            rng=1.5, signal_class="generic",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y, null_method="circular_shift", n_surrogates=0,
            signal_class=("spikes", "lfp"),
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y, null_method="trial_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y, null_method="bad_null", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y[:-1], null_method="circular_shift", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y, embed_dim=1, null_method="circular_shift", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y, library_sizes=[20], null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x, y, library_sizes=[2, 20], null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x[:6], y[:6], embed_dim=3, null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x.astype(bool), y.astype(bool), null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            x.astype(np.complex128), y.astype(np.complex128), null_method="circular_shift",
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            pd.Series(x), pd.Series(y), null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            np.ma.array(x), y, null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    bad = x.copy()
    bad[0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.convergent_cross_mapping(
            bad, y, null_method="circular_shift", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            np.array(1.0), np.array(1.0), null_method="circular_shift", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.convergent_cross_mapping(
            np.zeros((2, 3, 20)), np.zeros((2, 3, 20)), null_method="circular_shift",
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError, match="9223372036854775808"):
        jnwb.convergent_cross_mapping(
            x, y, library_sizes=np.array([10, 2**63], dtype=np.uint64),
            null_method="circular_shift", n_surrogates=0, signal_class="generic",
        )


def test_ccm_cached_surrogate_equivalence_delay_odd_ft_and_rng():
    from jnwb.connectivity._ccm import _build_simplex_weights, _delay_embed_2d, _eval_simplex_weights
    from jnwb.spectral._rqa import _safe_scale_params

    x, y = _coupled_logistic(151, b_xy=0.1, b_yx=0.0)
    rng = np.random.default_rng(7)
    x_surr = rng.permutation(x)
    # Full-library cached-weight x_to_y on x_surr must match uncached CCM(x_surr, y).
    e_dim, tau, theiler = 2, 2, 0
    offset = (e_dim - 1) * tau
    n_pt = x.size - offset
    ys = _safe_scale_params(y)[0][np.newaxis, :]
    my = _delay_embed_2d(ys, e_dim, tau)
    xs_s = _safe_scale_params(x_surr)[0]
    t_ids = np.zeros(n_pt, dtype=np.int64)
    tm_ids = np.arange(n_pt, dtype=np.int64)
    wp = _build_simplex_weights(
        my, t_ids, tm_ids, np.arange(n_pt, dtype=np.int64), embed_dim=e_dim, theiler=theiler
    )
    cached_r = _eval_simplex_weights(xs_s[offset:], wp)
    uncached = jnwb.convergent_cross_mapping(
        x_surr, y, embed_dim=e_dim, delay=tau, theiler_radius=theiler,
        library_sizes=[n_pt - 1, n_pt], n_lib_samples=1,
        null_method="circular_shift", n_surrogates=0, signal_class="generic",
    )
    assert cached_r == pytest.approx(uncached.x_to_y, abs=1e-12)

    # Explicit 2-D trial-boundary non-straddling: perturbing trial 0 end leaves trial 1 untouched.
    rng2 = np.random.default_rng(31)
    arr2 = rng2.standard_normal((3, 20))
    m_before = _delay_embed_2d(arr2, embed_dim=3, delay=2)
    arr2_mod = arr2.copy()
    arr2_mod[0, -2:] = 999.0
    m_after = _delay_embed_2d(arr2_mod, embed_dim=3, delay=2)
    n_per = 20 - (3 - 1) * 2
    assert np.array_equal(m_before[n_per:], m_after[n_per:])

    # Odd-length phase_randomization + Generator / None rng + n_surrogates==0 flag.
    r_odd = jnwb.convergent_cross_mapping(
        x, y, embed_dim=2, delay=2, theiler_radius=0, n_lib_samples=4,
        null_method="phase_randomization", n_surrogates=19,
        rng=np.random.default_rng(11), signal_class="generic",
    )
    assert not r_odd.is_degenerate
    assert r_odd.diagnostics["cached_manifold_surrogates"] is True
    assert r_odd.p_x_to_y is not None and r_odd.p_x_to_y <= 0.10

    r_none = jnwb.convergent_cross_mapping(
        x, y, embed_dim=2, delay=2, n_lib_samples=3,
        null_method="circular_shift", n_surrogates=0, rng=None, signal_class="generic",
    )
    assert r_none.diagnostics["cached_manifold_surrogates"] is False
