"""Tests for cross-temporal population decoding generalization (King & Dehaene, 2014)."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb
from jnwb import TemporalGeneralizationResult, temporal_generalization


def _make_sustained_code(rng: np.random.Generator, n_trials: int = 80, n_feat: int = 12, n_times: int = 10):
    """Stationary representation active across t=2..min(8, n_times) with noise elsewhere."""
    y = np.arange(n_trials) % 2
    w = rng.normal(size=n_feat)
    w /= np.linalg.norm(w)
    X = rng.normal(scale=1.0, size=(n_trials, n_feat, n_times))
    sign = np.where(y == 1, 1.0, -1.0)[:, None]
    for t in range(2, min(8, n_times)):
        X[:, :, t] += 1.6 * sign * w[None, :]
    return X, y


def _make_dynamic_chain(rng: np.random.Generator, n_trials: int = 80, n_feat: int = 16, n_times: int = 8):
    """Orthogonal time-specific codes at each time bin (diagonal-only generalization)."""
    y = np.arange(n_trials) % 2
    Q, _ = np.linalg.qr(rng.normal(size=(n_feat, n_times)))
    X = rng.normal(scale=0.8, size=(n_trials, n_feat, n_times))
    sign = np.where(y == 1, 1.0, -1.0)[:, None]
    for t in range(n_times):
        X[:, :, t] += 1.8 * sign * Q[:, t][None, :]
    return X, y


def _make_inverted_code(rng: np.random.Generator, n_trials: int = 80, n_feat: int = 12, n_times: int = 8):
    """Representation that flips sign between early (t=1..3) and late (t=5..7) epochs."""
    y = np.arange(n_trials) % 2
    w = rng.normal(size=n_feat)
    w /= np.linalg.norm(w)
    X = rng.normal(scale=0.8, size=(n_trials, n_feat, n_times))
    sign = np.where(y == 1, 1.0, -1.0)[:, None]
    for t in range(1, 4):
        X[:, :, t] += 1.8 * sign * w[None, :]
    for t in range(5, 8):
        X[:, :, t] -= 1.8 * sign * w[None, :]
    return X, y


def test_king_dehaene_sustained_stationary_regime():
    rng = np.random.default_rng(10)
    X, y = _make_sustained_code(rng)
    res = temporal_generalization(
        X, y, n_splits=5, n_surrogates=0, rng=7, signal_class="lfp"
    )
    assert isinstance(res, TemporalGeneralizationResult)
    assert res.matrix.shape == (10, 10)
    assert res.matrix_sem.shape == (10, 10)
    assert res.per_fold_matrix.shape == (5, 10, 10)
    assert res.diagonal.shape == (10,)
    assert res.chance_level == pytest.approx(0.5)
    assert res.majority_baseline_accuracy == pytest.approx(0.5)
    # Active block generalizes strongly both on and off the diagonal
    active_block = res.matrix[2:8, 2:8]
    assert np.all(active_block > 0.85), f"expected sustained block > 0.85, min={active_block.min():.3f}"
    # Baseline noise bins stay near chance
    assert np.mean(res.diagonal[:2]) < 0.65
    assert np.mean(res.diagonal[8:]) < 0.65
    np.testing.assert_allclose(res.diagonal, np.diag(res.matrix))
    np.testing.assert_allclose(res.diagonal_sem, np.diag(res.matrix_sem))


def test_king_dehaene_dynamic_chain_regime():
    rng = np.random.default_rng(11)
    X, y = _make_dynamic_chain(rng)
    res = temporal_generalization(
        X, y, n_splits=5, n_surrogates=0, rng=11, signal_class="spikes"
    )
    assert np.all(res.diagonal > 0.85), f"expected diagonal > 0.85, min={res.diagonal.min():.3f}"
    off_mask = ~np.eye(8, dtype=bool)
    off_mean = float(np.mean(res.matrix[off_mask]))
    assert 0.35 < off_mean < 0.65, f"expected off-diagonal near chance 0.5, got {off_mean:.3f}"


@pytest.mark.parametrize("scoring", ["balanced_accuracy", "roc_auc"])
def test_king_dehaene_inverted_reversal_regime(scoring: str):
    rng = np.random.default_rng(12)
    X, y = _make_inverted_code(rng)
    res = temporal_generalization(
        X, y, n_splits=5, scoring=scoring, n_surrogates=0, rng=12, signal_class="generic"
    )
    # On-epoch diagonal is strongly above chance
    assert np.mean(res.diagonal[1:4]) > 0.85
    assert np.mean(res.diagonal[5:8]) > 0.85
    # Cross-epoch blocks flip below chance (< 0.20)
    early_to_late = res.matrix[1:4, 5:8]
    late_to_early = res.matrix[5:8, 1:4]
    assert np.all(early_to_late < 0.20), f"expected < 0.20, max={early_to_late.max():.3f}"
    assert np.all(late_to_early < 0.20), f"expected < 0.20, max={late_to_early.max():.3f}"


def test_class_imbalance_balanced_accuracy_vs_accuracy():
    rng = np.random.default_rng(13)
    y = np.array([0] * 80 + [1] * 20)
    X_noise = rng.normal(size=(100, 8, 5))
    res_bal = temporal_generalization(
        X_noise, y, n_splits=5, scoring="balanced_accuracy", n_surrogates=0, rng=1, signal_class="generic"
    )
    res_acc = temporal_generalization(
        X_noise, y, n_splits=5, scoring="accuracy", n_surrogates=0, rng=1, signal_class="generic"
    )
    assert res_bal.chance_level == pytest.approx(0.5)
    assert res_bal.majority_baseline_accuracy == pytest.approx(0.8)
    assert res_acc.chance_level == pytest.approx(0.8)
    # On pure noise, balanced accuracy stays near 0.5 rather than inflating to 0.8
    assert abs(float(np.mean(res_bal.diagonal)) - 0.5) < 0.12

    # With planted signal under 80/20 imbalance, class-balanced ridge recovers strong balanced_accuracy
    X_sig = X_noise.copy()
    w = rng.normal(size=8)
    w /= np.linalg.norm(w)
    X_sig[y == 1, :, 2] += 2.5 * w[None, :]
    res_sig = temporal_generalization(
        X_sig, y, n_splits=5, scoring="balanced_accuracy", n_surrogates=0, rng=1, signal_class="generic"
    )
    assert res_sig.diagonal[2] >= 0.85


def test_multiclass_three_classes_and_roc_auc_refusal():
    rng = np.random.default_rng(14)
    y = np.array(["A"] * 30 + ["B"] * 30 + ["C"] * 30)
    X = rng.normal(scale=0.7, size=(90, 9, 6))
    means = np.eye(3, 9) * 2.5
    for ci, label in enumerate(("A", "B", "C")):
        X[y == label, :, 1:4] += means[ci][None, :, None]
    res = temporal_generalization(
        X, y, n_splits=5, scoring="balanced_accuracy", n_surrogates=0, rng=2, signal_class="generic"
    )
    assert res.chance_level == pytest.approx(1.0 / 3.0)
    assert list(res.classes) == ["A", "B", "C"]
    assert np.all(res.matrix[1:4, 1:4] > 0.80)
    assert np.mean(res.diagonal[[0, 4, 5]]) < 0.50

    with pytest.raises(ValueError, match="roc_auc.*2 classes"):
        temporal_generalization(
            X, y, n_splits=3, scoring="roc_auc", n_surrogates=0, rng=2, signal_class="generic"
        )


def test_grouped_cv_prevents_block_leakage():
    rng = np.random.default_rng(15)
    # 10 blocks, 8 trials per block; within each block all trials share the SAME label
    # AND a shared slow drift vector, with zero true label-generalizing signal across blocks!
    n_blocks = 10
    trials_per_block = 8
    n_trials = n_blocks * trials_per_block
    groups = np.repeat(np.arange(n_blocks), trials_per_block)
    block_labels = np.arange(n_blocks) % 2
    y = np.repeat(block_labels, trials_per_block)
    block_drift = rng.normal(scale=3.0, size=(n_blocks, 10))
    X = rng.normal(scale=0.5, size=(n_trials, 10, 4)) + block_drift[groups, :, None]

    # Ungrouped CV leaks block identity across train/test and yields artificially high accuracy
    res_ungrouped = temporal_generalization(
        X, y, n_splits=5, n_surrogates=0, rng=3, signal_class="lfp"
    )
    assert float(np.mean(res_ungrouped.diagonal)) > 0.85

    # Grouped CV holds out whole blocks, exposing the lack of across-block generalization
    res_grouped = temporal_generalization(
        X, y, n_splits=5, groups=groups, n_surrogates=0, rng=3, signal_class="lfp"
    )
    assert res_grouped.diagnostics["grouped_cv"] is True
    assert res_grouped.diagnostics["n_unique_groups"] == n_blocks
    assert res_grouped.params["permutation_scheme"] is None
    assert res_grouped.params["surrogate_scheme"] is None
    assert float(np.mean(res_grouped.diagonal)) < 0.70


def test_scale_invariance_and_degeneracy_zero_warnings():
    rng = np.random.default_rng(16)
    X, y = _make_sustained_code(rng, n_trials=40, n_feat=6, n_times=5)
    # Add a constant feature to verify clean handling under both standardize=True and False
    X[:, 0, :] = 1e9

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ref = temporal_generalization(
            X, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        for scale in (1e-6, 1e-160, 1e155):
            scaled = temporal_generalization(
                X * scale, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
            )
            np.testing.assert_allclose(scaled.matrix, ref.matrix, atol=1e-10, rtol=1e-10)

        # Unstandardized mode also handles constant features and extreme scales without warning
        ref_unstd = temporal_generalization(
            X, y, n_splits=4, standardize=False, n_surrogates=0, rng=5, signal_class="generic"
        )
        scaled_unstd = temporal_generalization(
            X * 1e-160, y, n_splits=4, standardize=False, n_surrogates=0, rng=5, signal_class="generic"
        )
        np.testing.assert_allclose(scaled_unstd.matrix, ref_unstd.matrix, atol=1e-10, rtol=1e-10)

        # All-constant X yields chance-level finite scores with zero warnings
        X_const = np.full((24, 4, 3), 7.5)
        y_const = np.arange(24) % 2
        res_const = temporal_generalization(
            X_const, y_const, n_splits=3, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        assert np.all(np.isfinite(res_const.matrix))
        np.testing.assert_allclose(res_const.matrix, 0.5, atol=1e-12)


def test_surrogates_phipson_smyth_fdr_and_reproducibility():
    rng = np.random.default_rng(17)
    X, y = _make_sustained_code(rng, n_trials=50, n_feat=8, n_times=6)
    res1 = temporal_generalization(
        X, y, n_splits=4, n_surrogates=19, rng=21, signal_class="lfp"
    )
    res2 = temporal_generalization(
        X, y, n_splits=4, n_surrogates=19, rng=res1.seed_entropy, signal_class="lfp"
    )
    assert res1.p_diagonal is not None
    assert res1.q_diagonal is not None
    assert res1.p_matrix is not None
    assert res1.q_matrix is not None
    assert res1.surrogate_diagonal_mean is not None
    assert res1.surrogate_diagonal_std is not None
    np.testing.assert_allclose(res1.matrix, res2.matrix)
    np.testing.assert_allclose(res1.p_matrix, res2.p_matrix)
    np.testing.assert_allclose(res1.q_matrix, res2.q_matrix)

    # Exact Phipson-Smyth 1/(19+1) = 0.05 grid
    grid = np.round(res1.p_matrix * 20.0)
    np.testing.assert_allclose(res1.p_matrix, grid / 20.0, atol=1e-12)
    assert np.all((res1.p_matrix >= 0.05) & (res1.p_matrix <= 1.0))
    # Sustained signal block t=2..5 achieves minimum p=0.05 and q<=0.08
    assert np.all(res1.p_diagonal[2:6] == pytest.approx(0.05))
    assert np.all(res1.q_diagonal[2:6] <= 0.10)

    # n_surrogates=1 gives NaN surrogate_diagonal_std (sample SD requires >= 2)
    res_one = temporal_generalization(
        X, y, n_splits=3, n_surrogates=1, rng=21, signal_class="lfp"
    )
    assert np.all(np.isnan(res_one.surrogate_diagonal_std))

    # DictAccessMixin & to_dict()
    assert res1["n_trials"] == 50
    assert res1["n_features"] == 8
    assert res1["n_times"] == 6
    d = res1.to_dict()
    assert isinstance(d["matrix"], list)
    assert isinstance(d["p_matrix"], list)
    assert d["seed_entropy"] == res1.seed_entropy


def test_within_group_permutation_surrogates():
    rng = np.random.default_rng(18)
    # 6 groups, 8 trials each, balanced classes inside every group
    groups = np.repeat(np.arange(6), 8)
    y = np.tile(np.array([0, 0, 0, 0, 1, 1, 1, 1]), 6)
    X = rng.normal(size=(48, 6, 4))
    w = rng.normal(size=6)
    X[y == 1, :, 1:3] += 2.2 * w[None, :, None]
    res = temporal_generalization(
        X, y, n_splits=3, groups=groups, n_surrogates=19,
        permutation_scheme="within_group", rng=4, signal_class="spikes",
    )
    assert res.params["permutation_scheme"] == "within_group"
    assert res.p_diagonal is not None
    assert np.all(res.p_diagonal[1:3] == pytest.approx(0.05))


def test_input_validation_errors():
    rng = np.random.default_rng(19)
    X = rng.normal(size=(20, 4, 5))
    y = np.arange(20) % 2

    with pytest.raises(ValueError, match="3-D"):
        temporal_generalization(X[:, :, 0], y, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="bool"):
        temporal_generalization(X > 0, y, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="complex"):
        temporal_generalization(X + 1j, y, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="labels"):
        temporal_generalization(X, y[:-1], n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="at least 2 distinct"):
        temporal_generalization(X, np.zeros(20, dtype=int), n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="n_splits"):
        temporal_generalization(X, y, n_splits=1, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="ridge_grid"):
        temporal_generalization(X, y, ridge_grid=[-1.0], n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="scoring"):
        temporal_generalization(X, y, scoring="f1", n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="n_surrogates"):
        temporal_generalization(X, y, n_surrogates=-1, signal_class="generic")
    with pytest.raises(ValueError, match="within_group"):
        temporal_generalization(X, y, n_surrogates=0, permutation_scheme="within_group", signal_class="generic")
    with pytest.raises(TypeError):
        temporal_generalization(X, y, signal_class="generic")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        temporal_generalization(X, y, n_surrogates=0, rng="bad", signal_class="generic")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="signal_class"):
        temporal_generalization(X, y, n_surrogates=0, signal_class="not_a_class")
    assert hasattr(jnwb, "temporal_generalization")
    assert hasattr(jnwb, "TemporalGeneralizationResult")


def test_h0_permutation_null_calibration_imbalanced_and_grouped():
    """Under H0 (X independent of y), global (imbalanced) and within_group nulls stay calibrated."""
    rng = np.random.default_rng(101)
    # 1. Imbalanced binary (75/25) across 15 independent null time bins under global permutation
    y_imb = np.array([0] * 30 + [1] * 10)
    X_null = rng.normal(size=(40, 6, 15))
    res_g = temporal_generalization(
        X_null, y_imb, n_splits=4, scoring="roc_auc", n_surrogates=39, rng=7, signal_class="generic"
    )
    assert res_g.p_diagonal is not None
    assert np.all(np.isfinite(res_g.p_diagonal))
    assert np.all(np.asarray(res_g.diagnostics["n_valid_surrogates_matrix"]) == 39)
    # Mean p under uniform H0 is ~0.5; false-positive rate at alpha=0.10 stays bounded
    assert 0.25 < float(np.mean(res_g.p_diagonal)) < 0.80
    assert float(np.mean(res_g.p_diagonal <= 0.10)) <= 0.30

    # 2. Multi-group within_group permutation under H0
    groups = np.repeat(np.arange(6), 8)
    y_grp = np.tile(np.array([0, 0, 0, 0, 1, 1, 1, 1]), 6)
    X_gnull = rng.normal(size=(48, 5, 12))
    res_wg = temporal_generalization(
        X_gnull, y_grp, n_splits=3, groups=groups, n_surrogates=39,
        permutation_scheme="within_group", rng=9, signal_class="generic",
    )
    assert res_wg.p_diagonal is not None
    assert 0.25 < float(np.mean(res_wg.p_diagonal)) < 0.80
    assert float(np.mean(res_wg.p_diagonal <= 0.10)) <= 0.30


def test_weighted_loo_press_matches_bruteforce_oracle():
    """Verify exact SVD weighted LOO PRESS formula against brute-force leave-one-out refits."""
    from jnwb._tgm import _build_balanced_targets, _scale_train_features, _select_ridge_gcv_svd

    rng = np.random.default_rng(102)
    X_tr = rng.normal(size=(18, 5))
    y_tr = np.array([0] * 12 + [1] * 6)
    X_act, _, _, _, _ = _scale_train_features(X_tr, standardize=True)
    w, Y, y_bar = _build_balanced_targets(y_tr, n_classes=2)
    w_norm = w / float(np.sum(w))
    x_bar = w_norm @ X_act
    sqrt_w = np.sqrt(w)
    Xw = (X_act - x_bar[None, :]) * sqrt_w[:, None]
    Yw = (Y - y_bar[None, :]) * sqrt_w[:, None]
    x_scale = float(np.max(np.abs(Xw)))
    X_u = Xw / x_scale
    U, s, _ = np.linalg.svd(X_u, full_matrices=False)
    s2 = s * s
    var_scale = float(np.sum(s2)) / float(X_act.shape[1])

    grid = np.array([1e-2, 0.5, 5.0, 50.0])
    # Compute brute-force weighted LOO PRESS for each alpha in grid
    X_scaled_raw = X_act / x_scale
    brute_press = []
    for alpha in grid:
        lam = float(alpha) * var_scale
        total = 0.0
        for i in range(X_tr.shape[0]):
            keep = np.arange(X_tr.shape[0]) != i
            wk = w[keep]
            wk_norm = wk / float(np.sum(wk))
            xb = wk_norm @ X_scaled_raw[keep]
            yb = wk_norm @ Y[keep]
            swk = np.sqrt(wk)
            Xk = (X_scaled_raw[keep] - xb[None, :]) * swk[:, None]
            Yk = (Y[keep] - yb[None, :]) * swk[:, None]
            beta = np.linalg.solve(Xk.T @ Xk + lam * np.eye(Xk.shape[1]), Xk.T @ Yk)
            pred_i = yb + (X_scaled_raw[i] - xb) @ beta
            total += float(w[i] * np.sum((Y[i] - pred_i) ** 2))
        brute_press.append(total)

    expected_alpha = float(grid[int(np.argmin(brute_press))])
    selected = _select_ridge_gcv_svd(U, s2, Yw, w_norm, var_scale, grid)
    assert selected == pytest.approx(expected_alpha)


def test_roc_auc_matches_sklearn_with_ties_and_matrix_sem_formula():
    from sklearn.metrics import roc_auc_score
    from jnwb._tgm import _score_predictions, _weighted_matrix_summary

    scores = np.array([[0.1], [0.5], [0.5], [-0.2], [0.9], [0.5], [-0.2], [0.8]])
    y = np.array([0, 1, 0, 0, 1, 1, 0, 1])
    assert _score_predictions(scores, y, 2, "roc_auc") == pytest.approx(
        roc_auc_score(y, scores[:, 0]), abs=1e-12
    )
    # All-tied scores give exactly 0.5
    assert _score_predictions(np.zeros((8, 1)), y, 2, "roc_auc") == pytest.approx(0.5)
    # Non-finite scores return NaN cleanly (never silently classifying as class 0)
    bad = scores.copy()
    bad[0, 0] = np.nan
    assert np.isnan(_score_predictions(bad, y, 2, "balanced_accuracy"))
    assert np.isnan(_score_predictions(bad, y, 2, "roc_auc"))

    # Exact reliability-weight SEM check on unequal fold sizes
    pf = np.array([[[0.6]], [[0.8]], [[0.9]]])
    sizes = np.array([10, 20, 30])
    mean_m, sem_m = _weighted_matrix_summary(pf, sizes)
    w = sizes / np.sum(sizes)
    mu = float(np.sum(w * pf[:, 0, 0]))
    var_w = float(np.sum(w * (pf[:, 0, 0] - mu) ** 2)) / (1.0 - float(np.sum(w * w)))
    assert mean_m[0, 0] == pytest.approx(mu, abs=1e-12)
    assert sem_m[0, 0] == pytest.approx(np.sqrt(var_w * float(np.sum(w * w))), abs=1e-12)


def test_extreme_1e308_subnormal_and_inactive_jump_zero_warnings():
    """Verify zero warnings and invariance at 1e308, 1e-307, 1e9+signal, and inactive jumps."""
    rng = np.random.default_rng(103)
    X, y = _make_sustained_code(rng, n_trials=40, n_feat=5, n_times=4)
    # Feature 0 is constant at t=0..1 and jumps to +1e308 at t=2..3
    X_jump = X.copy()
    X_jump[:, 0, :2] = -1.0
    X_jump[:, 0, 2:] = 1.0

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ref = temporal_generalization(
            X, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        # 1e308 scale (balanced +/- values where sd_unit * safe_abs would overflow without unit scaling)
        X_huge = np.clip(X, -1.0, 1.0) * 1.5e307
        res_huge_std = temporal_generalization(
            X_huge, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        res_huge_unstd = temporal_generalization(
            X_huge, y, n_splits=4, standardize=False, n_surrogates=0, rng=5, signal_class="generic"
        )
        assert np.all(np.isfinite(res_huge_std.matrix))
        assert np.all(np.isfinite(res_huge_unstd.matrix))

        # 1e-307 subnormal-adjacent scale
        res_tiny = temporal_generalization(
            X * 1e-307, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        np.testing.assert_allclose(res_tiny.matrix, ref.matrix, atol=1e-10, rtol=1e-10)

        # Large offset 1e9 + O(1) signal
        res_off = temporal_generalization(
            X + 1e9, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        np.testing.assert_allclose(res_off.matrix, ref.matrix, atol=1e-6, rtol=1e-6)

        # Inactive feature jumping from -1e308 (t_tr) to +1e308 (t_te): zero warnings, finite matrix!
        X_ext_jump = X.copy()
        X_ext_jump[:, 0, :2] = -1e308
        X_ext_jump[:, 0, 2:] = 1e308
        res_jump = temporal_generalization(
            X_ext_jump, y, n_splits=4, standardize=True, n_surrogates=0, rng=5, signal_class="generic"
        )
        assert np.all(np.isfinite(res_jump.matrix))


def test_multiclass_single_group_missing_values_unsorted_grid_and_deepcopy():
    import pandas as pd

    rng = np.random.default_rng(104)
    X = rng.normal(size=(30, 5, 4))
    # 1. Multiclass where class 2 only appears in group 0 -> outer training fold misses class 2
    y3 = np.array([2] * 6 + [0, 1] * 12)
    groups3 = np.array([0] * 6 + [1] * 6 + [2] * 6 + [3] * 6 + [4] * 6)
    with pytest.raises(ValueError, match="outer training fold holds"):
        temporal_generalization(
            X, y3, n_splits=3, groups=groups3, n_surrogates=0, rng=1, signal_class="generic"
        )

    # 2. Single-label-per-group with within_group permutation fails fast
    y_blk = np.repeat(np.array([0, 1, 0, 1, 0, 1]), 5)
    g_blk = np.repeat(np.arange(6), 5)
    with pytest.raises(ValueError, match="within_group.*single class"):
        temporal_generalization(
            X, y_blk, n_splits=3, groups=g_blk, n_surrogates=5, rng=1, signal_class="generic"
        )

    # 3. pd.NA and pd.NaT rejected in labels and groups
    y_na = np.array([0, 1] * 15, dtype=object)
    y_na[3] = pd.NA
    with pytest.raises(ValueError, match="labels.*missing"):
        temporal_generalization(X, y_na, n_splits=3, n_surrogates=0, signal_class="generic")
    g_nat = np.array([0, 1, 2] * 10, dtype=object)
    g_nat[4] = pd.NaT
    with pytest.raises(ValueError, match="groups.*missing"):
        temporal_generalization(
            X, np.arange(30) % 2, n_splits=3, groups=g_nat, n_surrogates=0, signal_class="generic"
        )

    # 4. Unsorted ridge_grid matches sorted ridge_grid & to_dict() deep-copies nested lists
    y_bin = np.arange(30) % 2
    r_sorted = temporal_generalization(
        X, y_bin, n_splits=3, ridge_grid=[0.01, 1.0, 100.0], n_surrogates=0, rng=7, signal_class="generic"
    )
    r_unsorted = temporal_generalization(
        X, y_bin, n_splits=3, ridge_grid=[100.0, 0.01, 1.0], n_surrogates=0, rng=7, signal_class="generic"
    )
    np.testing.assert_allclose(r_unsorted.matrix, r_sorted.matrix)
    d = r_sorted.to_dict()
    d["params"]["ridge_grid"].append(999.0)
    assert 999.0 not in r_sorted.params["ridge_grid"]

