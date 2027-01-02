"""Tests for Recurrence Quantification Analysis (jnwb.spectral._rqa)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb.spectral._rqa import _rqa_from_matrix


def _brute_force_rqa(
    rec: np.ndarray, off: np.ndarray, min_line: int, theiler: int
) -> tuple[float, float, float, float, float, float, float, float]:
    n = rec.shape[0]
    n_pairs = int(np.sum(off))
    n_rec = int(np.sum(rec))
    rr = n_rec / n_pairs
    if n_rec == 0:
        return rr, np.nan, np.nan, np.nan, np.nan, 0.0, np.nan, 0.0

    diags = []
    for k in range(theiler, n):
        run = 0
        for i in range(n - k):
            if rec[i, i + k]:
                run += 1
            else:
                if run >= min_line:
                    diags.append(run)
                run = 0
        if run >= min_line:
            diags.append(run)
    for k in range(theiler, n):
        run = 0
        for i in range(n - k):
            if rec[i + k, i]:
                run += 1
            else:
                if run >= min_line:
                    diags.append(run)
                run = 0
        if run >= min_line:
            diags.append(run)

    verts = []
    for j in range(n):
        run = 0
        for i in range(n):
            if rec[i, j]:
                run += 1
            else:
                if run >= min_line:
                    verts.append(run)
                run = 0
        if run >= min_line:
            verts.append(run)

    det = sum(diags) / n_rec if diags else 0.0
    lam = sum(verts) / n_rec if verts else 0.0
    lm = float(np.mean(diags)) if diags else np.nan
    lx = float(max(diags)) if diags else 0.0
    if diags:
        _, cnt = np.unique(diags, return_counts=True)
        p = cnt / np.sum(cnt)
        ent = float(-np.sum(p * np.log(p)))
    else:
        ent = np.nan
    tt = float(np.mean(verts)) if verts else np.nan
    vx = float(max(verts)) if verts else 0.0
    return rr, det, lam, tt, lm, lx, ent, vx


def test_rqa_matches_brute_force_matrix_oracle():
    rng = np.random.default_rng(7)
    n = 20
    a = rng.random((n, n)) < 0.35
    rec = a & a.T
    idx = np.arange(n)
    theiler = 2
    off = np.abs(idx[:, None] - idx[None, :]) >= theiler
    rec = rec & off
    got = _rqa_from_matrix(rec, off, min_line=2, theiler_radius=theiler)
    exp = _brute_force_rqa(rec, off, min_line=2, theiler=theiler)
    for g_val, e_val in zip(got, exp, strict=True):
        if np.isnan(e_val):
            assert np.isnan(g_val)
        else:
            assert g_val == pytest.approx(e_val, abs=1e-12)


def test_rqa_periodic_vs_white_and_laminar_steps():
    rng = np.random.default_rng(19)
    n = 180
    t_grid = np.linspace(0.0, 12.0 * np.pi, n, endpoint=False)
    sine = np.sin(t_grid)
    white = rng.standard_normal(n)
    steps = np.repeat(np.arange(9, dtype=np.float64), 20)

    r_sin = jnwb.recurrence_quantification(
        sine, embed_dim=3, delay=3, target_rr=0.10, min_line=2, theiler_radius=2,
        null_method="time_shuffle", n_surrogates=0, signal_class="lfp",
    )
    r_wht = jnwb.recurrence_quantification(
        white, embed_dim=3, delay=3, target_rr=0.10, min_line=2, theiler_radius=2,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_stp = jnwb.recurrence_quantification(
        steps, embed_dim=2, delay=1, target_rr=0.10, min_line=2, theiler_radius=1,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_sin.determinism > 0.90
    assert r_sin.determinism > r_wht.determinism + 0.5
    assert r_stp.laminarity > 0.90

    # Fixed threshold equivalence with target_rr threshold_used
    r_fix = jnwb.recurrence_quantification(
        sine, embed_dim=3, delay=3, threshold=float(r_sin.threshold_used[0]),
        min_line=2, theiler_radius=2, null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    assert r_fix.recurrence_rate == pytest.approx(r_sin.recurrence_rate, abs=1e-12)
    assert r_fix.determinism == pytest.approx(r_sin.determinism, abs=1e-12)

    # Chebyshev vs Euclidean metrics both valid and finite
    r_cheb = jnwb.recurrence_quantification(
        white, embed_dim=3, delay=2, target_rr=0.05, metric="chebyshev",
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert 0.04 <= r_cheb.recurrence_rate <= 0.06


def test_rqa_surrogates_odd_length_and_replay():
    rng = np.random.default_rng(11)
    t_grid = np.linspace(0.0, 10.0 * np.pi, 121, endpoint=False)
    sig = np.sin(t_grid) + 0.1 * rng.standard_normal(121)

    r_ts = jnwb.recurrence_quantification(
        sig, embed_dim=3, delay=2, target_rr=0.08, min_line=2, theiler_radius=2,
        null_method="time_shuffle", n_surrogates=19, rng=5, signal_class="lfp",
    )
    assert r_ts.p_determinism is not None and r_ts.p_determinism <= 0.10
    assert r_ts.z_determinism is not None and r_ts.z_determinism > 2.0
    assert r_ts.diagnostics["n_valid_surrogates"] == 19

    # Odd n_samples with phase_randomization + fixed threshold
    r_ft = jnwb.recurrence_quantification(
        sig, embed_dim=3, delay=2, threshold=0.5, min_line=2, theiler_radius=2,
        null_method="phase_randomization", n_surrogates=9, rng=5, signal_class="lfp",
    )
    assert r_ft.p_determinism is not None and 0.0 < r_ft.p_determinism <= 1.0
    assert r_ft.p_laminarity is not None and 0.0 < r_ft.p_laminarity <= 1.0
    assert r_ft.seed_entropy == r_ft.params["surrogate_seed_entropy"]

    # n_surrogates=1 -> NaN std / z_score
    r_one = jnwb.recurrence_quantification(
        sig, embed_dim=3, delay=2, target_rr=0.08,
        null_method="time_shuffle", n_surrogates=1, rng=5, signal_class="lfp",
    )
    assert r_one.surrogate_determinism_std is not None
    assert np.isnan(r_one.surrogate_determinism_std)
    assert r_one.z_determinism is not None and np.isnan(r_one.z_determinism)

    # Replay reproducibility & strict RFC-8259 JSON
    r_rep = jnwb.recurrence_quantification(
        sig, embed_dim=3, delay=2, threshold=0.5, min_line=2, theiler_radius=2,
        null_method="phase_randomization", n_surrogates=9,
        rng=r_ft.seed_entropy, signal_class="lfp",
    )
    assert r_ft["determinism"] == r_rep["determinism"]
    assert r_ft["p_determinism"] == r_rep["p_determinism"]
    parsed = json.loads(json.dumps(r_ft.to_dict(), allow_nan=False))
    assert parsed["determinism"] == pytest.approx(r_ft.determinism)


def test_rqa_degenerate_extreme_scales_and_sterbenz():
    r_flat = jnwb.recurrence_quantification(
        np.full((2, 60), 2.5), null_method="time_shuffle", n_surrogates=5,
        rng=0, signal_class="lfp",
    )
    assert r_flat.is_degenerate
    assert r_flat.n_active_trials == 0
    assert np.isnan(r_flat.determinism)
    assert np.isnan(r_flat.p_determinism)
    assert r_flat.diagnostics["reason"] == "all_trials_flat"

    rng = np.random.default_rng(29)
    base = rng.standard_normal(90)
    r_base = jnwb.recurrence_quantification(
        base, embed_dim=3, delay=1, target_rr=0.08,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    for scale in (1e-200, 1e200):
        r_s = jnwb.recurrence_quantification(
            base * scale, embed_dim=3, delay=1, target_rr=0.08,
            null_method="time_shuffle", n_surrogates=0, signal_class="generic",
        )
        assert r_s.determinism == pytest.approx(r_base.determinism, abs=1e-12)
        assert r_s.threshold_used[0] == pytest.approx(r_base.threshold_used[0] * scale, rel=1e-12)

    # Zero-recurrence with tiny fixed threshold
    r_tiny = jnwb.recurrence_quantification(
        base, embed_dim=3, delay=1, threshold=1e-12,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_tiny.recurrence_rate == 0.0
    assert np.isnan(r_tiny.determinism)
    assert r_tiny.diagnostics["n_zero_recurrence_trials"] == 1

    # ±1.5e308 overflow safety (target_rr=0.5 forces nonzero distance -> inf threshold)
    r_big = jnwb.recurrence_quantification(
        np.where(base >= 0.0, 1.5e308, -1.5e308),
        embed_dim=3, delay=1, target_rr=0.50,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_big.is_degenerate
    assert np.isfinite(r_big.determinism)
    assert r_big.diagnostics["threshold_overflow"] is True
    assert np.isinf(r_big.threshold_used[0])

    # Even-length FT phase randomization preserves Nyquist bin; fixed-threshold scaling invariance
    x_even = np.sin(np.linspace(0.0, 12.0 * np.pi, 120, endpoint=False)) + 0.1 * rng.standard_normal(120)
    r_ev1 = jnwb.recurrence_quantification(
        x_even, embed_dim=3, delay=2, threshold=0.4,
        null_method="phase_randomization", n_surrogates=9, rng=13, signal_class="lfp",
    )
    r_ev2 = jnwb.recurrence_quantification(
        x_even * 1e5, embed_dim=3, delay=2, threshold=0.4 * 1e5,
        null_method="phase_randomization", n_surrogates=9, rng=13, signal_class="lfp",
    )
    assert r_ev1.p_determinism == r_ev2.p_determinism
    assert r_ev1.determinism == pytest.approx(r_ev2.determinism, abs=1e-12)

    # Sterbenz offset quantized invariance
    x_off = 1e8 + 1e-7 * base
    r_off = jnwb.recurrence_quantification(
        x_off, embed_dim=3, delay=1, target_rr=0.08,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_ref = jnwb.recurrence_quantification(
        x_off - 1e8, embed_dim=3, delay=1, target_rr=0.08,
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_off.determinism == pytest.approx(r_ref.determinism, abs=1e-12)


def test_rqa_validation_errors():
    x = np.random.default_rng(0).standard_normal(50)
    with pytest.raises(TypeError):
        jnwb.recurrence_quantification(x)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.recurrence_quantification(
            x, null_method="time_shuffle", n_surrogates=0, rng=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, threshold=0.2, target_rr=0.05, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, threshold=0.0, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, target_rr=1.0, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, embed_dim=0, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, embed_dim=True, null_method="time_shuffle", n_surrogates=0,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, delay=0, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, min_line=1, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, theiler_radius=0, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, metric="manhattan", null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, null_method="bad", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x, null_method="time_shuffle", n_surrogates=-1,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x[:6], embed_dim=3, delay=2, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            np.ma.array(x), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            pd.DataFrame({"a": x}), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.recurrence_quantification(
            x.astype(np.complex128), null_method="time_shuffle", n_surrogates=0,
        )
    bad = x.copy()
    bad[0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.recurrence_quantification(bad, null_method="time_shuffle", n_surrogates=0)
