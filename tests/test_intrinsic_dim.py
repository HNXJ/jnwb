"""Tests for :func:`jnwb.trajectory.intrinsic_dimensionality`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from jnwb import IntrinsicDimensionalityResult, intrinsic_dimensionality


def _embed_linear_subspace(
    rng: np.random.Generator, n_samples: int, d_true: int, d_amb: int = 40
) -> np.ndarray:
    z = rng.normal(size=(n_samples, d_true))
    q, _ = np.linalg.qr(rng.normal(size=(d_amb, d_true)))
    return z @ q.T


def test_linear_subspaces_recover_exact_intrinsic_and_linear_dim() -> None:
    rng = np.random.default_rng(101)
    for d_true in (2, 5, 10):
        x = _embed_linear_subspace(rng, n_samples=600, d_true=d_true, d_amb=40)
        res = intrinsic_dimensionality(
            x, k=[8, 12, 16], signal_class="generic"
        )
        assert isinstance(res, IntrinsicDimensionalityResult)
        assert res.is_degenerate is False
        assert res.k_primary == 12
        assert set(res.mle_by_k.keys()) == {8, 12, 16}
        assert res.twonn_dim == pytest.approx(d_true, rel=0.22)
        assert res.mle_dim == pytest.approx(d_true, rel=0.20)
        assert res.twonn_r2 > 0.97
        assert res.participation_ratio == pytest.approx(d_true, rel=0.20)
        assert res.nonlinearity_ratio == pytest.approx(1.0, rel=0.25)
        assert 1 <= res.effective_rank_95 <= d_true
        assert res.local_dims.shape == (600,)
        assert res.mle_dim <= res.mle_dim_arithmetic + 1e-12


def test_nonlinear_curved_manifolds_separate_intrinsic_from_linear_pr() -> None:
    rng = np.random.default_rng(2027)
    # 2-D Swiss roll embedded nonlinearly in R^20
    n = 900
    t = 1.5 * np.pi * (1.0 + 2.0 * rng.uniform(size=n))
    h = 15.0 * rng.uniform(size=n)
    roll_3d = np.column_stack([t * np.cos(t), h, t * np.sin(t)])
    q20, _ = np.linalg.qr(rng.normal(size=(20, 3)))
    x_roll = roll_3d @ q20.T

    r_roll = intrinsic_dimensionality(x_roll, k=10, signal_class="generic")
    assert r_roll.twonn_dim == pytest.approx(2.0, abs=0.4)
    assert r_roll.mle_dim == pytest.approx(2.0, abs=0.4)
    assert r_roll.twonn_r2 > 0.95

    # 1-D nonlinear multi-harmonic ring embedded in R^20 (high linear PR, d_intrinsic = 1).
    # Sample theta randomly so local neighborhoods satisfy TwoNN's Poisson assumption
    # (an exactly uniform grid makes r1 == r2 by symmetry).
    theta = rng.uniform(0.0, 2.0 * np.pi, size=500)
    ring = np.column_stack(
        [fn(m * theta) for m in range(1, 6) for fn in (np.cos, np.sin)]
    )
    q_ring, _ = np.linalg.qr(rng.normal(size=(20, ring.shape[1])))
    x_ring = ring @ q_ring.T

    r_ring = intrinsic_dimensionality(x_ring, k=8, signal_class="generic")
    assert r_ring.twonn_dim == pytest.approx(1.0, abs=0.25)
    assert r_ring.mle_dim == pytest.approx(1.0, abs=0.25)
    assert r_ring.participation_ratio > 6.0
    assert r_ring.nonlinearity_ratio > 5.0

    # Uniformly spaced rotated ring breaks exact r1 == r2 only by float64 round-off;
    # TwoNN must flag equidistant_points rather than blow up to ~1e13.
    theta_u = np.linspace(0.0, 2.0 * np.pi, 500, endpoint=False)
    ring_u = np.column_stack(
        [fn(m * theta_u) for m in range(1, 6) for fn in (np.cos, np.sin)]
    )
    r_ring_u = intrinsic_dimensionality(ring_u @ q_ring.T, k=8, signal_class="generic")
    assert math.isnan(r_ring_u.twonn_dim)
    assert r_ring_u.diagnostics["reason"] == "equidistant_points"


def test_duplicates_equidistant_simplex_constant_and_standardize() -> None:
    rng = np.random.default_rng(19)
    x = _embed_linear_subspace(rng, n_samples=120, d_true=3, d_amb=10)
    x_dup = np.vstack([x, x[:15]])
    r_dup = intrinsic_dimensionality(x_dup, k=6, signal_class="generic")
    assert r_dup.diagnostics["n_duplicates_dropped"] == 15
    assert r_dup.n_unique == 120
    assert r_dup.twonn_dim == pytest.approx(3.0, rel=0.30)

    # Regular simplex (all pairwise distances equal) -> mu == 1 -> NaN TwoNN & MLE
    r_simp = intrinsic_dimensionality(np.eye(10), k=4, signal_class="generic")
    assert math.isnan(r_simp.twonn_dim)
    assert math.isnan(r_simp.twonn_r2)
    assert math.isnan(r_simp.mle_dim)
    assert math.isnan(r_simp.mle_dim_arithmetic)
    assert np.all(np.isnan(r_simp.local_dims))
    assert r_simp.diagnostics["reason"] == "equidistant_points"

    # Constant 0.3 input -> clean degenerate return
    r_const = intrinsic_dimensionality(np.full((20, 5), 0.3), k=4, signal_class="generic")
    assert r_const.is_degenerate is True
    assert r_const.diagnostics["reason"] == "constant_input"
    assert math.isnan(r_const.twonn_dim)

    # standardize=True equalizes anisotropic feature scales
    scales = np.array([1.0, 1.0, 1.0, 1e-4, 1e-4])
    x_aniso = rng.normal(size=(300, 5)) * scales
    r_raw = intrinsic_dimensionality(x_aniso, k=10, standardize=False, signal_class="generic")
    r_std = intrinsic_dimensionality(x_aniso, k=10, standardize=True, signal_class="generic")
    assert r_raw.participation_ratio < 3.5
    assert r_std.participation_ratio > 4.2


def test_extreme_scales_offset_bootstrap_rng_and_json() -> None:
    rng = np.random.default_rng(77)
    x = _embed_linear_subspace(rng, n_samples=150, d_true=3, d_amb=12)
    r_base = intrinsic_dimensionality(
        x, k=8, n_bootstrap=20, subsample_fraction=0.75, rng=42, signal_class="generic"
    )
    assert r_base.twonn_ci is not None and r_base.mle_ci is not None
    assert r_base.twonn_ci[0] <= r_base.twonn_ci[1]
    assert r_base.mle_ci[0] <= r_base.mle_ci[1]
    assert r_base.params["scheme"] == "without_replacement_subsample"

    for fac in (1e-100, 1e100):
        r_sc = intrinsic_dimensionality(
            x * fac, k=8, n_bootstrap=20, subsample_fraction=0.75, rng=42, signal_class="generic"
        )
        assert r_sc.twonn_dim == pytest.approx(r_base.twonn_dim, rel=1e-10)
        assert r_sc.mle_dim == pytest.approx(r_base.mle_dim, rel=1e-10)
        assert r_sc.participation_ratio == pytest.approx(r_base.participation_ratio, rel=1e-10)

    # Extreme float64 scales: 1e308 centering overflow & 1e+-200 std() overflow/underflow
    x_308 = x / float(np.max(np.abs(x))) * 1e308
    r_308 = intrinsic_dimensionality(x_308, k=8, standardize=False, signal_class="generic")
    assert np.isfinite(r_308.twonn_dim)
    assert r_308.twonn_dim == pytest.approx(r_base.twonn_dim, rel=1e-10)
    assert r_308.mle_dim == pytest.approx(r_base.mle_dim, rel=1e-10)

    r_std_ref = intrinsic_dimensionality(x, k=8, standardize=True, signal_class="generic")
    for fac in (1e-200, 1e200):
        r_std_ext = intrinsic_dimensionality(
            x * fac, k=8, standardize=True, signal_class="generic"
        )
        assert r_std_ext.is_degenerate is False
        assert r_std_ext.diagnostics["active_features"] == x.shape[1]
        assert r_std_ext.twonn_dim == pytest.approx(r_std_ref.twonn_dim, rel=1e-10)
        assert r_std_ext.mle_dim == pytest.approx(r_std_ref.mle_dim, rel=1e-10)
        assert r_std_ext.participation_ratio == pytest.approx(
            r_std_ref.participation_ratio, rel=1e-10
        )

    # Near-duplicate ratio overflow: r_1 ~ 1e-310 vs r_2 ~ 1.0 must not emit fake 0.0 local_dims
    from jnwb._intrinsic_dim import _mle_for_k, _twonn_from_dists

    nn_ext = np.array([[1e-310, 1.0, 2.0, 3.0], [0.5, 1.0, 2.0, 3.0], [0.4, 1.2, 2.1, 3.2]])
    t_ext, _, t_reason = _twonn_from_dists(nn_ext, 0.0)
    assert math.isfinite(t_ext) and t_reason is None
    h_ext, a_ext, loc_ext = _mle_for_k(nn_ext, 4)
    assert math.isfinite(h_ext) and math.isfinite(a_ext)
    assert np.all(loc_ext > 0.0)

    # k=2 (catches k-2 bug), discard_fraction=0.0, and n_bootstrap=1 edge cases
    r_k2 = intrinsic_dimensionality(
        x[:40], k=2, discard_fraction=0.0, n_bootstrap=1, subsample_fraction=0.75, rng=5,
        signal_class="generic",
    )
    assert r_k2.k_primary == 2
    assert math.isfinite(r_k2.mle_dim) and r_k2.mle_dim > 0.0
    assert r_k2.twonn_ci is not None and math.isnan(r_k2.twonn_ci[0])
    assert r_k2.mle_sem is not None and math.isnan(r_k2.mle_sem)

    # Huge offset 1e15 + scaled signal stays invariant
    r_sig = intrinsic_dimensionality(x * 1e6, k=8, signal_class="generic")
    r_off = intrinsic_dimensionality(x * 1e6 + 1e15, k=8, signal_class="generic")
    assert r_off.twonn_dim == pytest.approx(r_sig.twonn_dim, rel=1e-5)
    assert r_off.mle_dim == pytest.approx(r_sig.mle_dim, rel=1e-5)

    # RNG entropy replay & JSON round-trip
    r_none = intrinsic_dimensionality(
        x, k=8, n_bootstrap=15, subsample_fraction=0.75, rng=None, signal_class="generic"
    )
    r_rep = intrinsic_dimensionality(
        x, k=8, n_bootstrap=15, subsample_fraction=0.75,
        rng=r_none.seed_entropy, signal_class="generic",
    )
    assert r_none.twonn_ci == pytest.approx(r_rep.twonn_ci, rel=1e-12)
    assert r_none["twonn_dim"] == r_none.twonn_dim
    decoded = json.loads(json.dumps(r_none.to_dict()))
    assert decoded["mle_dim"] == pytest.approx(r_none.mle_dim, rel=1e-12)


def test_invalid_inputs() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=(20, 4))

    with pytest.raises(ValueError, match="non-finite"):
        xb = x.copy()
        xb[0, 0] = np.nan
        intrinsic_dimensionality(xb, signal_class="generic")
    with pytest.raises(ValueError, match="boolean"):
        intrinsic_dimensionality(np.ones((10, 3), dtype=bool), signal_class="generic")
    with pytest.raises(ValueError, match="real numeric"):
        intrinsic_dimensionality(x + 1j, signal_class="generic")
    with pytest.raises(ValueError, match="must be a 2-D"):
        intrinsic_dimensionality(pd.DataFrame(x), signal_class="generic")
    with pytest.raises(ValueError, match="must be a 2-D"):
        intrinsic_dimensionality(
            np.ma.masked_array(x, mask=np.zeros_like(x, dtype=bool)), signal_class="generic"
        )
    with pytest.raises(ValueError, match="n_samples >= 5"):
        intrinsic_dimensionality(x[:4], signal_class="generic")
    with pytest.raises(ValueError, match="k"):
        intrinsic_dimensionality(x, k=1, signal_class="generic")
    with pytest.raises(ValueError, match="k"):
        intrinsic_dimensionality(x, k=[True, 4], signal_class="generic")
    with pytest.raises(TypeError):
        intrinsic_dimensionality(x, rng=1.5, signal_class="generic")
    with pytest.raises(ValueError, match="k sequence"):
        intrinsic_dimensionality(x, k=[], signal_class="generic")
    with pytest.raises(ValueError, match="discard_fraction"):
        intrinsic_dimensionality(x, discard_fraction=0.5, signal_class="generic")
    with pytest.raises(ValueError, match="standardize"):
        intrinsic_dimensionality(x, standardize=1, signal_class="generic")
    with pytest.raises(ValueError, match="ci_level"):
        intrinsic_dimensionality(x, ci_level=1.0, signal_class="generic")
    with pytest.raises(ValueError, match="subsample_fraction"):
        intrinsic_dimensionality(x, subsample_fraction=1.0, signal_class="generic")
    with pytest.raises(ValueError, match="unique sample"):
        intrinsic_dimensionality(x[:10], k=12, signal_class="generic")
    with pytest.raises(ValueError, match="subsample size"):
        intrinsic_dimensionality(x[:10], k=8, n_bootstrap=5, subsample_fraction=0.8, signal_class="generic")
