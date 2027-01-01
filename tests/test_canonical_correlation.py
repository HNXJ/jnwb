"""Analytical, numerical, and statistical verification for jnwb.canonical_correlation."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb
from jnwb.connectivity import CCAResult, canonical_correlation


def _make_planted_cca(
    rng: np.random.Generator,
    n_obs: int = 800,
    n_x: int = 8,
    n_y: int = 6,
    true_corrs: tuple[float, ...] = (0.85, 0.55),
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate Gaussian (X, Y) with exact population canonical correlations."""
    k = len(true_corrs)
    Qx, _ = np.linalg.qr(rng.normal(size=(n_x, n_x)))
    Qy, _ = np.linalg.qr(rng.normal(size=(n_y, n_y)))

    Zx = rng.normal(size=(n_obs, n_x))
    Zy = rng.normal(size=(n_obs, n_y))
    for j, rho in enumerate(true_corrs):
        Zy[:, j] = rho * Zx[:, j] + np.sqrt(1.0 - rho * rho) * Zy[:, j]

    X = Zx @ Qx.T
    Y = Zy @ Qy.T
    return X, Y, Qx[:, :k], Qy[:, :k]


def test_exact_analytical_canonical_correlations_and_subspace_recovery():
    rng = np.random.default_rng(101)
    true_corrs = (0.85, 0.55)
    X, Y, true_Ux, true_Uy = _make_planted_cca(
        rng, n_obs=1200, n_x=8, n_y=6, true_corrs=true_corrs
    )

    res = canonical_correlation(
        X, Y, n_components=4, ridge_x=0.0, ridge_y=0.0, n_folds=5,
        n_surrogates=0, rng=7, signal_class="generic",
    )
    assert isinstance(res, CCAResult)
    assert CCAResult.__module__ == "jnwb.connectivity"
    assert res["n_components"] == 4
    d = res.to_dict()
    assert len(d["cv_correlations"]) == 4

    # Exact population canonical correlation recovery and null trailing modes.
    assert abs(res.cv_correlations[0] - 0.85) < 0.04
    assert abs(res.cv_correlations[1] - 0.55) < 0.05
    assert res.cv_correlations[2] < 0.15
    assert res.cv_correlations[3] < 0.15
    assert np.allclose(res.train_correlations, res.regularized_correlations, atol=1e-10)

    # Exact canonical variate identity and orthonormal basis check.
    Xc = X - X.mean(axis=0, keepdims=True)
    Yc = Y - Y.mean(axis=0, keepdims=True)
    assert np.allclose(res.x_scores, Xc @ res.x_weights, atol=1e-12)
    assert np.allclose(res.y_scores, Yc @ res.y_weights, atol=1e-12)
    assert np.allclose(res.x_basis.T @ res.x_basis, np.eye(4), atol=1e-12)
    assert np.allclose(res.y_basis.T @ res.y_basis, np.eye(4), atol=1e-12)

    # Composes directly with subspace_alignment on leading canonical subspaces.
    align_x = jnwb.subspace_alignment(
        res.x_basis[:, :2], true_Ux, input_mode="basis",
        n_surrogates=0, rng=1, signal_class="generic",
    )
    align_y = jnwb.subspace_alignment(
        res.y_basis[:, :2], true_Uy, input_mode="basis",
        n_surrogates=0, rng=1, signal_class="generic",
    )
    assert align_x.mean_cos_sq > 0.90
    assert align_y.mean_cos_sq > 0.90


def test_regularized_cca_normal_equations_hold_exactly():
    rng = np.random.default_rng(155)
    X, Y, _, _ = _make_planted_cca(rng, n_obs=300, n_x=7, n_y=5, true_corrs=(0.8, 0.5))
    ax, ay = 0.2, 0.05
    res = canonical_correlation(
        X, Y, n_components=3, ridge_x=ax, ridge_y=ay, n_folds=5,
        n_surrogates=0, rng=4, signal_class="generic",
    )
    Xc = X - X.mean(axis=0, keepdims=True)
    Yc = Y - Y.mean(axis=0, keepdims=True)
    dof = float(X.shape[0] - 1)
    Sxx = (Xc.T @ Xc) / dof
    Syy = (Yc.T @ Yc) / dof
    Sxy = (Xc.T @ Yc) / dof
    lam_x = ax * float(np.trace(Sxx)) / float(X.shape[1])
    lam_y = ay * float(np.trace(Syy)) / float(Y.shape[1])

    A, B = res.x_weights, res.y_weights
    assert np.allclose(A.T @ (Sxx + lam_x * np.eye(7)) @ A, np.eye(3), atol=1e-11)
    assert np.allclose(B.T @ (Syy + lam_y * np.eye(5)) @ B, np.eye(3), atol=1e-11)
    assert np.allclose(A.T @ Sxy @ B, np.diag(res.regularized_correlations), atol=1e-11)
    # Regularized singular values are strictly <= unregularized sample Pearson r.
    assert np.all(res.regularized_correlations <= res.train_correlations + 1e-12)


def test_rank_deficient_view_under_positive_ridge_blocks_nullspace_leak():
    rng = np.random.default_rng(177)
    n_obs = 120
    z = rng.normal(size=(n_obs, 1))
    # Exact rank-1 X embedded in 4-D space (3 exact nullspace dimensions).
    X_rank1 = z @ np.array([[1.0, -2.0, 0.5, 3.0]])
    Y = np.column_stack([
        0.8 * z[:, 0] + 0.6 * rng.normal(size=n_obs),
        rng.normal(size=n_obs),
        rng.normal(size=n_obs),
    ])
    res = canonical_correlation(
        X_rank1, Y, n_components=2, ridge_x=0.01, ridge_y=0.01, n_folds=4,
        n_surrogates=0, rng=3, signal_class="lfp",
    )
    assert res.x_basis.shape == (4, 1)
    assert res.y_basis.shape == (3, 1)
    assert res.cv_correlations[0] > 0.65
    assert np.isnan(res.regularized_correlations[1])
    assert np.isnan(res.train_correlations[1])
    assert np.isnan(res.cv_correlations[1])
    assert np.allclose(res.x_weights[:, 1], 0.0)


def test_swap_symmetry_of_X_and_Y_raw_and_standardized():
    rng = np.random.default_rng(202)
    X, Y, _, _ = _make_planted_cca(rng, n_obs=300, n_x=7, n_y=5, true_corrs=(0.80, 0.45))

    for std_flag in (False, True):
        res_xy = canonical_correlation(
            X, Y, n_components=3, n_folds=5, standardize=std_flag,
            n_surrogates=0, rng=19, signal_class="lfp",
        )
        res_yx = canonical_correlation(
            Y, X, n_components=3, n_folds=5, standardize=std_flag,
            n_surrogates=0, rng=19, signal_class="lfp",
        )
        assert np.allclose(res_xy.cv_correlations, res_yx.cv_correlations, atol=1e-11)
        assert np.allclose(
            res_xy.cv_correlations_sem, res_yx.cv_correlations_sem, atol=1e-11
        )
        assert np.allclose(
            res_xy.train_correlations, res_yx.train_correlations, atol=1e-11
        )
        assert np.allclose(
            res_xy.regularized_correlations,
            res_yx.regularized_correlations,
            atol=1e-11,
        )
        assert np.allclose(
            res_xy.ridge_x_selected_per_fold,
            res_yx.ridge_y_selected_per_fold,
            atol=1e-12,
        )
        assert np.allclose(
            res_xy.x_basis @ res_xy.x_basis.T,
            res_yx.y_basis @ res_yx.y_basis.T,
            atol=1e-10,
        )


def test_volt_and_extreme_cross_scale_invariance():
    rng = np.random.default_rng(303)
    X, Y, _, _ = _make_planted_cca(rng, n_obs=240, n_x=6, n_y=5, true_corrs=(0.75,))

    res_base = canonical_correlation(
        X, Y, n_components=2, n_folds=4, n_surrogates=0, rng=11, signal_class="lfp",
    )
    for sx, sy in ((1e-6, 1e5), (1e-160, 1e155)):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            res_scaled = canonical_correlation(
                X * sx, Y * sy, n_components=2, n_folds=4,
                n_surrogates=0, rng=11, signal_class="lfp",
            )
        assert np.allclose(res_base.cv_correlations, res_scaled.cv_correlations, atol=1e-10)
        assert np.allclose(
            res_base.train_correlations, res_scaled.train_correlations, atol=1e-10
        )
        assert np.allclose(
            res_base.regularized_correlations,
            res_scaled.regularized_correlations,
            atol=1e-10,
        )
        assert np.allclose(
            res_base.ridge_x_selected_per_fold,
            res_scaled.ridge_x_selected_per_fold,
            atol=1e-12,
        )
        assert np.allclose(res_scaled.x_basis.T @ res_scaled.x_basis, np.eye(2), atol=1e-12)
        assert np.allclose(res_scaled.y_basis.T @ res_scaled.y_basis, np.eye(2), atol=1e-12)


def test_high_dimensional_p_gt_n_regularization_controls_overfitting():
    rng = np.random.default_rng(404)
    X_noise = rng.normal(size=(50, 60))
    Y_noise = rng.normal(size=(50, 55))
    res_noise = canonical_correlation(
        X_noise, Y_noise, n_components=2, n_folds=5,
        n_surrogates=0, rng=3, signal_class="generic",
    )
    assert np.all(np.isfinite(res_noise.cv_correlations))
    assert abs(res_noise.cv_correlations[0]) < 0.25

    z = rng.normal(size=(60, 1))
    wx = rng.normal(size=(1, 70))
    wy = rng.normal(size=(1, 65))
    X_sig = 2.0 * (z @ wx) + rng.normal(size=(60, 70))
    Y_sig = 2.0 * (z @ wy) + rng.normal(size=(60, 65))
    res_sig = canonical_correlation(
        X_sig, Y_sig, n_components=2, n_folds=5,
        n_surrogates=0, rng=3, signal_class="generic",
    )
    assert res_sig.cv_correlations[0] > 0.85


def test_grouped_cv_prevents_block_autocorrelation_leakage():
    rng = np.random.default_rng(505)
    n_groups = 12
    per_group = 15
    groups = np.repeat(np.arange(n_groups), per_group)
    X = np.repeat(rng.normal(size=(n_groups, 5)), per_group, axis=0) + 0.05 * rng.normal(
        size=(n_groups * per_group, 5)
    )
    Y = np.repeat(rng.normal(size=(n_groups, 5)), per_group, axis=0) + 0.05 * rng.normal(
        size=(n_groups * per_group, 5)
    )
    res_leaky = canonical_correlation(
        X, Y, n_components=1, ridge_x=0.1, ridge_y=0.1, n_folds=4,
        n_surrogates=0, rng=9, signal_class="lfp",
    )
    res_grouped = canonical_correlation(
        X, Y, n_components=1, ridge_x=0.1, ridge_y=0.1, n_folds=4,
        groups=groups, n_surrogates=0, rng=9, signal_class="lfp",
    )
    assert res_leaky.cv_correlations[0] > 0.70
    assert res_grouped.cv_correlations[0] < 0.45
    assert res_grouped.diagnostics["grouped_cv"] is True
    assert res_grouped.diagnostics["n_unique_groups"] == n_groups


def test_surrogate_null_calibration_phipson_smyth_grid_and_reproducibility():
    rng = np.random.default_rng(606)
    X_sig, Y_sig, _, _ = _make_planted_cca(rng, n_obs=150, n_x=5, n_y=4, true_corrs=(0.75,))
    n_surr = 39
    res_sig = canonical_correlation(
        X_sig, Y_sig, n_components=2, ridge_x=0.05, ridge_y=0.05, n_folds=5,
        n_surrogates=n_surr, surrogate_method="circular_shift", rng=21,
        signal_class="spikes",
    )
    assert res_sig.p_values is not None
    assert res_sig.p_values.shape == (2,)
    assert res_sig.diagnostics["n_valid_surrogates_per_component"] == [n_surr, n_surr]
    # Exact Phipson-Smyth grid: p * (B + 1) is an integer in [1, B + 1].
    k_plus_1 = res_sig.p_values * (n_surr + 1)
    assert np.allclose(k_plus_1, np.round(k_plus_1), atol=1e-12)
    assert res_sig.p_values[0] == pytest.approx(1.0 / (n_surr + 1))
    assert res_sig.p_values[1] > 0.05

    res_rep = canonical_correlation(
        X_sig, Y_sig, n_components=2, ridge_x=0.05, ridge_y=0.05, n_folds=5,
        n_surrogates=n_surr, surrogate_method="circular_shift",
        rng=res_sig.seed_entropy, signal_class="spikes",
    )
    assert np.allclose(res_sig.p_values, res_rep.p_values, equal_nan=True)
    assert np.allclose(res_sig.cv_correlations, res_rep.cv_correlations)

    # Multi-seed independent noise has signed held-out CV mean near zero.
    null_means = []
    for seed in range(12):
        g = np.random.default_rng(1000 + seed)
        r = canonical_correlation(
            g.normal(size=(80, 5)), g.normal(size=(80, 4)),
            n_components=1, ridge_x=0.1, ridge_y=0.1, n_folds=4,
            n_surrogates=0, rng=seed, signal_class="spikes",
        )
        null_means.append(float(r.cv_correlations[0]))
    assert abs(float(np.mean(null_means))) < 0.08

    # Grouped row_shuffle null on pure noise is non-significant.
    groups = np.repeat(np.arange(15), 10)
    res_null = canonical_correlation(
        rng.normal(size=(150, 5)), rng.normal(size=(150, 4)),
        n_components=1, ridge_x=0.1, ridge_y=0.1, n_folds=5,
        groups=groups, n_surrogates=39, surrogate_method="row_shuffle", rng=22,
        signal_class="spikes",
    )
    assert res_null.p_values is not None and res_null.p_values[0] > 0.05


def test_standardize_and_raw_handle_inexact_constant_columns():
    rng = np.random.default_rng(707)
    z = rng.normal(size=(200, 1))
    X = np.column_stack([
        1e-4 * z[:, 0] + 1e-5 * rng.normal(size=200),
        1e3 * rng.normal(size=200),
        np.full(200, 1e9 + 0.1),  # float64-inexact constant column
    ])
    Y = np.column_stack([
        z[:, 0] + 0.1 * rng.normal(size=200),
        rng.normal(size=200),
        np.full(200, 0.1),  # float64-inexact constant column
    ])
    res_std = canonical_correlation(
        X, Y, n_components=2, ridge_x=0.01, ridge_y=0.01, n_folds=5,
        standardize=True, n_surrogates=0, rng=5, signal_class="generic",
    )
    assert res_std.cv_correlations[0] > 0.90
    assert np.allclose(res_std.x_weights[2, :], 0.0)
    assert np.allclose(res_std.y_weights[2, :], 0.0)

    # Also zeroed cleanly when standardize=False.
    X_raw = np.column_stack([z[:, 0] + 0.1 * rng.normal(size=200), np.full(200, 1e9 + 0.1)])
    Y_raw = np.column_stack([z[:, 0] + 0.1 * rng.normal(size=200), np.full(200, 0.1)])
    res_raw = canonical_correlation(
        X_raw, Y_raw, n_components=2, ridge_x=0.01, ridge_y=0.01, n_folds=5,
        standardize=False, n_surrogates=0, rng=5, signal_class="generic",
    )
    assert res_raw.cv_correlations[0] > 0.90
    assert np.allclose(res_raw.x_weights[1, :], 0.0)
    assert np.allclose(res_raw.y_weights[1, :], 0.0)
    assert np.isnan(res_raw.cv_correlations[1])


@pytest.mark.parametrize("const_val,n_obs", [(1e9, 40), (1e9 + 0.1, 41), (0.1, 30)])
def test_degenerate_constant_views_return_nan_without_crash(const_val, n_obs):
    rng = np.random.default_rng(808)
    X_const = np.full((n_obs, 4), const_val)
    Y = rng.normal(size=(n_obs, 3))
    res = canonical_correlation(
        X_const, Y, n_components=2, n_folds=4, n_surrogates=5, rng=1, signal_class="lfp",
    )
    assert np.all(np.isnan(res.cv_correlations))
    assert np.all(np.isnan(res.train_correlations))
    assert np.all(np.isnan(res.regularized_correlations))
    assert res.x_basis.shape == (4, 0)
    assert res.y_basis.shape == (3, 0)
    assert res.diagnostics["degenerate_x"] is True
    assert res.diagnostics["n_valid_surrogates_per_component"] == [0, 0]
    assert res.p_values is not None and np.all(np.isnan(res.p_values))


def test_validation_guards_and_signal_class_policy():
    rng = np.random.default_rng(909)
    X = rng.normal(size=(40, 4))
    Y = rng.normal(size=(40, 3))

    with pytest.raises(TypeError):
        canonical_correlation(X, Y, signal_class="lfp")  # type: ignore[call-arg]

    with pytest.raises(ValueError, match="spikes and LFP"):
        canonical_correlation(X, Y, n_surrogates=0, signal_class=("spikes", "lfp"))

    with pytest.warns(FutureWarning, match="signal_class"):
        canonical_correlation(X, Y, n_folds=4, n_surrogates=0, rng=0)

    with pytest.raises(ValueError, match="boolean"):
        canonical_correlation(X > 0, Y, n_surrogates=0, signal_class="generic")

    with pytest.raises(ValueError, match="complex"):
        canonical_correlation(X + 1j, Y, n_surrogates=0, signal_class="generic")

    with pytest.raises(ValueError, match="share n_obs"):
        canonical_correlation(X[:20], Y, n_surrogates=0, signal_class="generic")

    with pytest.raises(ValueError, match="n_components"):
        canonical_correlation(X, Y, n_components=4, n_surrogates=0, signal_class="generic")

    with pytest.raises(ValueError, match="ridge_x"):
        canonical_correlation(X, Y, ridge_x=-0.1, n_surrogates=0, signal_class="generic")

    with pytest.raises(ValueError, match="ridge_grid"):
        canonical_correlation(X, Y, ridge_grid=[], n_surrogates=0, signal_class="generic")

    with pytest.raises(ValueError, match="standardize"):
        canonical_correlation(
            X, Y, standardize="yes", n_surrogates=0, signal_class="generic"  # type: ignore[arg-type]
        )

    with pytest.raises(ValueError, match="surrogate_method"):
        canonical_correlation(
            X, Y, n_surrogates=0, surrogate_method="bad", signal_class="generic"
        )

    with pytest.raises(ValueError, match="2 \\* n_folds"):
        canonical_correlation(
            X[:8], Y[:8], n_folds=5, n_surrogates=0, signal_class="generic"
        )

    with pytest.raises(ValueError, match="equal group sizes"):
        bad_groups = np.array([0] * 10 + [1] * 10 + [2] * 20)
        canonical_correlation(
            X, Y, n_folds=3, groups=bad_groups, n_surrogates=5, signal_class="generic"
        )

    with pytest.raises(ValueError, match="non-finite"):
        nan_groups = np.array([0.0] * 20 + [1.0] * 19 + [np.nan])
        canonical_correlation(
            X, Y, n_folds=2, groups=nan_groups, n_surrogates=0, signal_class="generic"
        )

    with pytest.raises(ValueError, match="None"):
        obj_groups = np.array(["a"] * 20 + ["b"] * 19 + [None], dtype=object)
        canonical_correlation(
            X, Y, n_folds=2, groups=obj_groups, n_surrogates=0, signal_class="generic"
        )

    with pytest.raises(ValueError, match="complex"):
        cplx_groups = np.array([0 + 0j] * 20 + [1 + 0j] * 20)
        canonical_correlation(
            X, Y, n_folds=2, groups=cplx_groups, n_surrogates=0, signal_class="generic"
        )

    with pytest.raises(ValueError, match="min_test"):
        tiny_groups = np.arange(4)
        canonical_correlation(
            X[:4], Y[:4], n_folds=4, groups=tiny_groups,
            n_surrogates=0, signal_class="generic",
        )

    with pytest.raises(TypeError):
        canonical_correlation(
            X, Y, n_surrogates=0, rng=1.5, signal_class="generic"  # type: ignore[arg-type]
        )

    # Single fixed ridge_x + searched ridge_y exercises asymmetric ridge search path.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        res_asym = canonical_correlation(
            X, Y, n_components=2, ridge_x=0.1, ridge_y=None, n_folds=4,
            n_surrogates=0, rng=4, signal_class="generic",
        )
    assert np.allclose(res_asym.ridge_x_selected_per_fold, 0.1)
