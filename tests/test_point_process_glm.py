"""Tests for jnwb.point_process_glm (regularized Poisson GLM + deviance partitioning)."""

from __future__ import annotations

import numpy as np
import pytest

import jnwb
from jnwb import PointProcessGLMResult, point_process_glm


def _simulate_glm(
    rng: np.random.Generator,
    n_obs: int,
    beta_true: np.ndarray,
    intercept_true: float = 2.0,
    bin_s: float = 0.05,
    X: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if X is None:
        X = rng.standard_normal((n_obs, len(beta_true)))
    eta = intercept_true + X @ beta_true
    mu = bin_s * np.exp(eta)
    y = rng.poisson(mu)
    return y, X


def test_analytical_first_order_kkt_optimality_and_unstandardized_recovery():
    """Penalized gradient vanishes to machine precision and coefficients recover truth."""
    rng = np.random.default_rng(101)
    beta_true = np.array([0.8, -0.5, 0.0, 0.35], dtype=float)
    intercept_true = 2.3  # ~10 Hz baseline
    bin_s = 0.05
    # Non-unit feature scales + offsets to test standardization & unstandardization exactness
    X_raw = rng.standard_normal((2500, 4)) * np.array([3.0, 0.2, 5.0, 1.5]) + np.array([10.0, -4.0, 2.0, 0.5])
    # Center-adjusted planted beta in raw units
    beta_raw = beta_true / np.array([3.0, 0.2, 5.0, 1.5])
    intercept_raw = intercept_true - float(np.dot(np.array([10.0, -4.0, 2.0, 0.5]), beta_raw))
    y, _ = _simulate_glm(rng, 2500, beta_raw, intercept_true=intercept_raw, bin_s=bin_s, X=X_raw)

    # Unpenalized MLE (ridge=0.0): exact KKT gradient = 0
    res = point_process_glm(
        y, X_raw, bin_s=bin_s, ridge_grid=0.0, n_folds=0, standardize=True, tol=1e-11, signal_class="spikes"
    )
    assert isinstance(res, PointProcessGLMResult)
    assert res.converged is True
    assert res.best_ridge == 0.0
    assert res.cv_deviance_explained is None
    assert res.cv_bits_per_spike is None
    assert res.fold_deviance_explained is None

    # Exact KKT check: X_aug^T (mu - y) / N == 0
    mu = bin_s * res.predicted_rate_hz
    np.testing.assert_allclose(mu, bin_s * np.exp(res.intercept + X_raw @ res.coefficients), rtol=1e-12)
    X_aug = np.column_stack([np.ones(len(y)), X_raw])
    kkt = (X_aug.T @ (mu - y)) / len(y)
    assert np.max(np.abs(kkt)) < 1e-8

    # Parameter recovery in original units
    np.testing.assert_allclose(res.coefficients, beta_raw, atol=0.08)
    assert abs(res.intercept - intercept_raw) < 0.25
    assert res.train_deviance_explained > 0.35
    assert abs(res.diagnostics["effective_df"] - 5.0) < 1e-6


def test_ridge_penalized_kkt_and_effective_df_monotonicity():
    """Stronger L2 penalty shrinks standardized coefficients and lowers effective_df."""
    rng = np.random.default_rng(7)
    beta_true = np.array([0.6, -0.4, 0.3, -0.2])
    y, X = _simulate_glm(rng, 600, beta_true, bin_s=0.05)

    r_weak = point_process_glm(y, X, bin_s=0.05, ridge_grid=1e-4, n_folds=0, signal_class="spikes")
    r_strong = point_process_glm(y, X, bin_s=0.05, ridge_grid=5.0, n_folds=0, signal_class="spikes")

    assert np.linalg.norm(r_strong.standardized_coefficients) < np.linalg.norm(r_weak.standardized_coefficients)
    assert 1.0 <= r_strong.diagnostics["effective_df"] < r_weak.diagnostics["effective_df"] <= 5.0

    # Verify exact penalized KKT on standardized scale for r_strong
    X_s = (X - X.mean(axis=0)) / X.std(axis=0)
    mu = 0.05 * r_strong.predicted_rate_hz
    grad_b0 = float(np.mean(mu - y))
    grad_b = (X_s.T @ (mu - y)) / len(y) + 5.0 * r_strong.standardized_coefficients
    assert abs(grad_b0) < 1e-7
    assert np.max(np.abs(grad_b)) < 1e-7


def test_nested_cv_deviance_partitioning_separates_unique_and_shared_predictors():
    """Drop-one unique deviance isolates true causal blocks and drops pure noise to ~0."""
    rng = np.random.default_rng(2026)
    n_trials, n_bins = 40, 25
    n_obs = n_trials * n_bins
    groups = np.repeat(np.arange(n_trials), n_bins)

    # Group A (unique), Group B & C (strongly correlated shared signal), Group D (pure noise)
    z_a = rng.standard_normal((n_obs, 2))
    z_shared = rng.standard_normal((n_obs, 1))
    z_b = z_shared + 0.15 * rng.standard_normal((n_obs, 1))
    z_c = z_shared + 0.15 * rng.standard_normal((n_obs, 1))
    z_noise = rng.standard_normal((n_obs, 3))
    X = np.hstack([z_a, z_b, z_c, z_noise])

    beta = np.array([0.55, -0.45, 0.35, 0.35, 0.0, 0.0, 0.0])
    y, _ = _simulate_glm(rng, n_obs, beta, intercept_true=2.2, bin_s=0.05, X=X)

    fg = {"unique_a": [0, 1], "shared_b": [2], "shared_c": [3], "noise": [4, 5, 6]}
    res = point_process_glm(
        y, X, bin_s=0.05, feature_groups=fg, n_folds=5, groups=groups, rng=11, signal_class="spikes"
    )
    assert res.cv_deviance_explained is not None and res.cv_deviance_explained > 0.35
    assert res.cv_bits_per_spike is not None and res.cv_bits_per_spike > 0.2
    assert res.cv_deviance_explained_sem is not None and np.isfinite(res.cv_deviance_explained_sem)
    assert res.fold_deviance_explained is not None and res.fold_deviance_explained.shape == (5,)
    assert res.diagnostics["partition_basis"] == "cv"

    u = res.group_unique_deviance
    m = res.group_marginal_deviance
    assert u is not None and m is not None
    # Unique block A carries large unique deviance
    assert u["unique_a"] > 0.15
    # Correlated blocks B and C have high marginal deviance but small unique deviance
    assert m["shared_b"] > 0.15 and m["shared_c"] > 0.15
    assert u["shared_b"] < 0.05 and u["shared_c"] < 0.05
    # Pure noise contributes <= ~0 unique and marginal CV deviance
    assert u["noise"] < 0.02
    assert m["noise"] < 0.02


def test_independent_null_gives_nonpositive_cv_deviance_and_grouped_cv_prevents_leakage():
    """Pure noise has CV D^2 <= ~0; trial-constant noise leaks under random CV but not grouped CV."""
    rng = np.random.default_rng(33)
    n_trials, n_bins = 20, 40
    groups = np.repeat(np.arange(n_trials), n_bins)

    # Strong trial-to-trial firing-rate drift with unrelated trial-constant random features:
    # ungrouped CV memorizes trial identities across bins; grouped CV holds out whole trials.
    trial_rates = np.exp(3.2 + 0.8 * rng.standard_normal(n_trials))
    y = rng.poisson(0.1 * np.repeat(trial_rates, n_bins))
    X_trial = np.repeat(rng.standard_normal((n_trials, 10)), n_bins, axis=0)

    res_ungrouped = point_process_glm(
        y, X_trial, bin_s=0.1, ridge_grid=1e-4, n_folds=5, groups=None, rng=0, signal_class="spikes"
    )
    res_grouped = point_process_glm(
        y, X_trial, bin_s=0.1, ridge_grid=1e-4, n_folds=5, groups=groups, rng=0, signal_class="spikes"
    )
    assert res_ungrouped.cv_deviance_explained is not None
    assert res_grouped.cv_deviance_explained is not None
    assert res_ungrouped.cv_deviance_explained > 0.12
    assert res_grouped.cv_deviance_explained < res_ungrouped.cv_deviance_explained - 0.15
    assert res_grouped.cv_deviance_explained <= 0.05


def test_reproducibility_dict_access_all_zero_constant_col_and_full_drop():
    """Deterministic RNG, dict-like serialization, all-zero counts, constant column, full-drop group."""
    rng = np.random.default_rng(5)
    X = np.column_stack([rng.standard_normal(200), np.full(200, 7.0)])
    y, _ = _simulate_glm(rng, 200, np.array([0.5, 0.0]), bin_s=0.05, X=X)

    r1 = point_process_glm(
        y, X, bin_s=0.05, feature_groups={"all": [0, 1]}, n_folds=4, rng=99, signal_class="generic"
    )
    r2 = point_process_glm(
        y, X, bin_s=0.05, feature_groups={"all": [0, 1]}, n_folds=4, rng=r1.seed_entropy, signal_class="generic"
    )
    np.testing.assert_allclose(r1.coefficients, r2.coefficients, rtol=0, atol=0)
    assert r1.cv_deviance_explained == r2.cv_deviance_explained
    assert r1.coefficients[1] == 0.0  # constant column receives exact zero weight
    assert r1.group_unique_deviance is not None
    np.testing.assert_allclose(r1.group_unique_deviance["all"], r1.cv_deviance_explained, rtol=1e-12)
    assert r1["best_ridge"] == r1.best_ridge
    d = r1.to_dict()
    assert set(["intercept", "coefficients", "cv_deviance_explained", "group_unique_deviance"]) <= set(d)

    # All-zero counts: finite intercept, zero coefficients, NaN deviance explained
    y_zero = np.zeros(40, dtype=float)
    r0 = point_process_glm(y_zero, X[:40], bin_s=0.05, ridge_grid=0.1, n_folds=0, signal_class="spikes")
    assert r0.converged is True
    assert r0.diagnostics["all_zero_counts"] is True
    np.testing.assert_array_equal(r0.coefficients, np.zeros(2))
    assert np.isnan(r0.train_deviance_explained)


def test_non_integer_warning_and_input_validation_errors():
    """Refuses bool/complex/negative/non-finite/bad args; warns on fractional counts."""
    rng = np.random.default_rng(1)
    X = rng.standard_normal((30, 3))
    y = rng.poisson(2.0, size=30).astype(float)

    with pytest.warns(UserWarning, match="non-integer"):
        res_f = point_process_glm(y + 0.25, X, bin_s=0.05, ridge_grid=0.1, n_folds=0, signal_class="generic")
    assert res_f.diagnostics["non_integer_counts"] is True

    with pytest.raises(ValueError, match="y"):
        point_process_glm(np.array([True, False] * 15), X, bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="y"):
        point_process_glm(y + 1j, X, bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="y"):
        point_process_glm(-np.ones(30), X, bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="X"):
        point_process_glm(y, X.astype(bool), bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="X"):
        point_process_glm(y, X[:20], bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="bin_s"):
        point_process_glm(y, X, bin_s=0.0, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="multiple ridge_grid"):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=[0.01, 0.1], signal_class="spikes")
    with pytest.raises(ValueError, match="n_folds"):
        point_process_glm(y, X, bin_s=0.05, n_folds=1, signal_class="spikes")
    with pytest.raises(ValueError, match="groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=5, groups=np.zeros(30), signal_class="spikes")
    with pytest.raises(ValueError, match="groups"):
        g_nan = np.arange(30, dtype=float)
        g_nan[0] = np.nan
        point_process_glm(y, X, bin_s=0.05, n_folds=3, groups=g_nan, signal_class="spikes")
    with pytest.raises(ValueError, match="feature_groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=0.1, feature_groups={"bad": [0, 0]}, signal_class="spikes")
    with pytest.raises(ValueError, match="feature_groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=0.1, feature_groups={"bad": [9]}, signal_class="spikes")
    with pytest.raises(TypeError):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=0.1, rng=1.5, signal_class="spikes")
    with pytest.raises(ValueError):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes+lfp")

    # Top-level lazy export parity
    assert jnwb.point_process_glm is point_process_glm
    assert jnwb.PointProcessGLMResult is PointProcessGLMResult


def test_small_folds_singleton_group_and_two_group_warnings():
    """No crash on n_obs=2 or singleton outer group; explicit UserWarning on fallbacks."""
    X2 = np.array([[0.0, 1.0], [1.0, 0.0]])
    y2 = np.array([1.0, 2.0])
    with pytest.warns(UserWarning, match="fewer than 2 observations"):
        r_tiny = point_process_glm(
            y2, X2, bin_s=0.05, ridge_grid=[0.01, 0.1], n_folds=2, rng=0, signal_class="spikes"
        )
    assert r_tiny.diagnostics["inner_cv_scheme"] == "skipped_tiny_training_fold"

    rng = np.random.default_rng(19)
    X10 = rng.standard_normal((10, 2))
    y10 = rng.poisson(2.0, size=10).astype(float)
    # 2 groups where group 0 is a singleton -> outer fold with group 0 has 1 obs
    g_singleton = np.array([0] + [1] * 9)
    with pytest.warns(UserWarning):
        r_sing = point_process_glm(
            y10, X10, bin_s=0.05, ridge_grid=[0.01, 0.1], n_folds=2, groups=g_singleton, rng=0, signal_class="spikes"
        )
    assert r_sing.cv_deviance_explained is not None

    # 2 balanced groups -> single-group outer training fold warns on ungrouped inner fallback
    g_two = np.array(["a"] * 5 + ["b"] * 5)
    with pytest.warns(UserWarning, match="only 1 unique group"):
        r_two = point_process_glm(
            y10, X10, bin_s=0.05, ridge_grid=[0.01, 0.1], n_folds=2, groups=g_two, rng=0, signal_class="spikes"
        )
    assert r_two.diagnostics["inner_cv_scheme"] == "inner_kfold_single_group_fallback"


def test_extreme_bin_s_and_all_zero_training_fold_consistency():
    """log_mu clipping is unit-invariant; bin_s > 10.686 s gives exact zero gain on all-zero train fold."""
    rng = np.random.default_rng(21)
    X = rng.standard_normal((20, 2))
    # Extreme bin_s = 1e-14 and 1e14 must not crash and must shift intercept by exactly -log(bin_s)
    y = rng.poisson(2.0, size=20).astype(float)
    r_small = point_process_glm(y, X, bin_s=1e-14, ridge_grid=0.1, n_folds=0, signal_class="spikes")
    r_large = point_process_glm(y, X, bin_s=1e14, ridge_grid=0.1, n_folds=0, signal_class="spikes")
    np.testing.assert_allclose(r_small.coefficients, r_large.coefficients, rtol=1e-9, atol=1e-9)
    np.testing.assert_allclose(
        r_small.intercept - r_large.intercept, np.log(1e14) - np.log(1e-14), rtol=1e-9
    )

    # bin_s = 60.0 s (> 10.686 s) with group 0 all-zero and group 1 positive -> fold trained on group 0 has exact D^2 = 0
    y_sparse = np.array([0.0] * 10 + [1.0, 2.0, 0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 1.0])
    g = np.array([0] * 10 + [1] * 10)
    r_bigbin = point_process_glm(
        y_sparse, X, bin_s=60.0, ridge_grid=0.1, n_folds=2, groups=g, rng=0, signal_class="spikes"
    )
    assert r_bigbin.fold_deviance_explained is not None
    # One of the two folds has y_tr == 0 and y_va > 0: its model and null predictions are identical (1e-12) -> D^2 == 0
    assert np.any(np.isclose(r_bigbin.fold_deviance_explained, 0.0, atol=1e-12))

    # All-zero full dataset with bin_s = 60.0 s -> full_ll == null_ll exactly
    r_allzero = point_process_glm(np.zeros(20), X, bin_s=60.0, ridge_grid=0.1, n_folds=0, signal_class="spikes")
    np.testing.assert_allclose(r_allzero.log_likelihood, r_allzero.null_log_likelihood, rtol=0, atol=1e-12)


def test_complete_separation_max_iter_collinear_tiny_scale_and_exact_metrics():
    """Complete separation stays converged=False; collinear eff_df=rank; tiny-scale & huge-const handled; exact LL/AIC/BIC."""
    from scipy.special import gammaln

    # True Poisson complete separation (binary indicator with all-zero class) at ridge=0.0
    # with tol tighter than the log_mu floor: hits box boundary without gradient_tol convergence.
    X_sep = np.array([[0.0], [0.0], [0.0], [1.0], [1.0], [1.0]])
    y_sep = np.array([0.0, 0.0, 0.0, 5.0, 5.0, 5.0])
    r_sep = point_process_glm(
        y_sep, X_sep, bin_s=0.1, ridge_grid=0.0, n_folds=0, max_iter=50, tol=1e-14, signal_class="spikes"
    )
    assert r_sep.converged is False
    assert r_sep.diagnostics["stopping_reason"] in ("line_search_blocked", "max_iter")

    # max_iter=1 executes at most 1 iteration
    rng = np.random.default_rng(77)
    X = rng.standard_normal((100, 3))
    y, _ = _simulate_glm(rng, 100, np.array([0.7, -0.5, 0.4]), bin_s=0.05, X=X)
    r_1 = point_process_glm(y, X, bin_s=0.05, ridge_grid=0.01, n_folds=0, max_iter=1, signal_class="spikes")
    assert r_1.n_iter == 1

    # Exact LL, null_LL, AIC, BIC, train_deviance_explained, and partition_basis="train"
    r_std_false = point_process_glm(
        y, X, bin_s=0.05, ridge_grid=0.01, n_folds=0, standardize=False,
        feature_groups={"g01": [0, 1], "g12": [1, 2]}, signal_class="spikes",
    )
    mu = 0.05 * r_std_false.predicted_rate_hz
    ll_manual = float(np.sum(y * np.log(mu) - mu - gammaln(y + 1.0)))
    mu0 = np.full_like(y, np.mean(y), dtype=float)
    ll0_manual = float(np.sum(y * np.log(mu0) - mu0 - gammaln(y + 1.0)))
    np.testing.assert_allclose(r_std_false.log_likelihood, ll_manual, rtol=1e-12)
    np.testing.assert_allclose(r_std_false.null_log_likelihood, ll0_manual, rtol=1e-12)
    np.testing.assert_allclose(r_std_false.aic, 2 * 4 - 2 * ll_manual, rtol=1e-12)
    np.testing.assert_allclose(r_std_false.bic, 4 * np.log(100.0) - 2 * ll_manual, rtol=1e-12)
    assert r_std_false.diagnostics["partition_basis"] == "train"
    assert r_std_false.params["grouped"] is False

    # Collinear columns [x, 2*x] at ridge=0.0 -> effective_df == 2.0 (intercept + 1 independent direction)
    x_col = rng.standard_normal(200)
    X_col = np.column_stack([x_col, 2.0 * x_col])
    y_col, _ = _simulate_glm(rng, 200, np.array([0.5, 0.0]), bin_s=0.05, X=X_col)
    r_col = point_process_glm(y_col, X_col, bin_s=0.05, ridge_grid=0.0, n_folds=0, signal_class="spikes")
    assert abs(r_col.diagnostics["effective_df"] - 2.0) < 1e-6

    # Tiny-scale varying feature (std=1e-13) + huge constant column (1e308) -> finite intercept & nonzero tiny feature
    z_tiny = rng.standard_normal(200)
    y_tiny, _ = _simulate_glm(rng, 200, np.array([0.8]), bin_s=0.05, X=z_tiny[:, None])
    X_extreme = np.column_stack([z_tiny * 1e-13, np.full(200, 1e308)])
    r_ext = point_process_glm(y_tiny, X_extreme, bin_s=0.05, ridge_grid=1e-3, n_folds=0, signal_class="spikes")
    assert np.isfinite(r_ext.intercept)
    assert r_ext.coefficients[1] == 0.0
    assert abs(r_ext.standardized_coefficients[0]) > 0.4

    # Constant nonzero y -> NaN train_deviance_explained
    r_const_y = point_process_glm(np.full(20, 3.0), X[:20], bin_s=0.05, ridge_grid=0.1, n_folds=0, signal_class="spikes")
    assert np.isnan(r_const_y.train_deviance_explained)


def test_additional_input_guards_and_rng_modes():
    """Rejects string/object/0-D/complex/overflow inputs; advances Generator; warns on omitted signal_class."""
    rng = np.random.default_rng(5)
    X = rng.standard_normal((20, 2))
    y = rng.poisson(2.0, size=20).astype(float)

    with pytest.raises(ValueError, match="y"):
        point_process_glm(np.array(["1"] * 20), X, bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="y"):
        point_process_glm(np.full(20, 1e308), X, bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="X"):
        point_process_glm(y, np.full((20, 2), None, dtype=object), bin_s=0.05, n_folds=0, ridge_grid=0.1, signal_class="spikes")
    with pytest.raises(ValueError, match="ridge_grid"):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=np.array(0.1), signal_class="spikes")
    with pytest.raises(ValueError, match="feature_groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=0, ridge_grid=0.1, feature_groups={"a": np.array(0)}, signal_class="spikes")
    with pytest.raises(ValueError, match="groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=2, groups=np.arange(20) + 1j, signal_class="spikes")
    with pytest.raises(ValueError, match="groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=2, groups=np.array([None] * 20, dtype=object), signal_class="spikes")
    with pytest.raises(ValueError, match="groups"):
        point_process_glm(y, X, bin_s=0.05, n_folds=2, groups=np.zeros((20, 1)), signal_class="spikes")

    # Generator RNG and rng=None + omitted signal_class FutureWarning
    gen = np.random.default_rng(123)
    with pytest.warns(FutureWarning, match="signal_class"):
        r_gen = point_process_glm(y, X, bin_s=0.05, ridge_grid=0.1, n_folds=3, rng=gen)
    r_none = point_process_glm(y, X, bin_s=0.05, ridge_grid=0.1, n_folds=3, rng=None, signal_class="spikes")
    assert isinstance(r_gen.seed_entropy, int) and isinstance(r_none.seed_entropy, int)

