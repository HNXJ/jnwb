"""Tests for jnwb.communication_subspace (Semedo et al. 2019 reduced-rank regression)."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb


def _planted_subspace(
    n_obs: int = 300,
    n_source: int = 12,
    n_target: int = 10,
    true_rank: int = 2,
    noise_sd: float = 0.25,
    seed: int = 123,
):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n_obs, n_source))
    U = rng.normal(size=(n_source, true_rank))
    V = rng.normal(size=(true_rank, n_target))
    B_true = U @ V
    signal = X @ B_true
    signal = signal / np.std(signal)
    Y = signal + noise_sd * rng.normal(size=(n_obs, n_target))
    return X, Y, B_true


def test_communication_subspace_recovers_planted_rank_and_high_r2():
    X, Y, _ = _planted_subspace(n_obs=320, n_source=12, n_target=10, true_rank=2, noise_sd=0.25, seed=7)
    res = jnwb.communication_subspace(
        X, Y, max_rank=6, n_folds=5, n_surrogates=40, rng=42, signal_class="spikes",
    )
    assert isinstance(res, jnwb.CommunicationSubspaceResult)
    assert res.optimal_rank == 2
    assert res.r2_by_rank.shape == (6,)
    assert res.r2_sem_by_rank.shape == (6,)
    assert res.predictive_r2 > 0.75
    assert res.r2_by_rank[1] > res.r2_by_rank[0] + 0.15
    assert res.source_basis.shape == (12, 2)
    assert res.target_basis.shape == (10, 2)
    assert np.allclose(res.source_basis.T @ res.source_basis, np.eye(2), atol=1e-10)
    assert np.allclose(res.target_basis.T @ res.target_basis, np.eye(2), atol=1e-10)
    assert res.p_value is not None and res.p_value < 0.05
    assert isinstance(res.seed_entropy, int)
    # DictAccessMixin + to_dict contract
    assert res["optimal_rank"] == res.optimal_rank
    assert "optimal_rank" in res.to_dict()


def test_communication_subspace_independent_noise_null_is_unpredictive():
    rng = np.random.default_rng(19)
    X = rng.normal(size=(200, 10))
    Y = rng.normal(size=(200, 8))
    res = jnwb.communication_subspace(
        X, Y, max_rank=5, n_folds=5, n_surrogates=40, rng=11, signal_class="lfp",
    )
    assert res.optimal_rank == 0
    assert res.peak_r2 < 0.05
    assert res.p_value is not None and res.p_value > 0.05
    assert res.source_basis.shape == (10, 0)
    assert res.target_basis.shape == (8, 0)


def test_communication_subspace_groups_prevent_leakage_across_duplicated_blocks():
    rng = np.random.default_rng(31)
    # 20 independent blocks repeated 5 times each; pure noise between X and Y across blocks.
    n_blocks, reps = 20, 5
    X_blk = rng.normal(size=(n_blocks, 8))
    Y_blk = rng.normal(size=(n_blocks, 6))
    X = np.repeat(X_blk, reps, axis=0) + 0.01 * rng.normal(size=(n_blocks * reps, 8))
    Y = np.repeat(Y_blk, reps, axis=0) + 0.01 * rng.normal(size=(n_blocks * reps, 6))
    groups = np.repeat(np.arange(n_blocks), reps)

    res_grouped = jnwb.communication_subspace(
        X, Y, max_rank=4, n_folds=5, groups=groups, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert res_grouped.peak_r2 < 0.15
    assert res_grouped.optimal_rank == 0


def test_communication_subspace_reproducible_and_rng_validation():
    X, Y, _ = _planted_subspace(n_obs=150, n_source=6, n_target=5, true_rank=2, seed=4)
    r1 = jnwb.communication_subspace(X, Y, n_folds=4, n_surrogates=20, rng=99, signal_class="spikes")
    r2 = jnwb.communication_subspace(X, Y, n_folds=4, n_surrogates=20, rng=99, signal_class="spikes")
    assert np.allclose(r1.r2_by_rank, r2.r2_by_rank)
    assert r1.p_value == r2.p_value
    assert r1.seed_entropy == r2.seed_entropy

    # Generator reproduces via recorded seed_entropy
    g = np.random.default_rng(1234)
    rg = jnwb.communication_subspace(X, Y, n_folds=4, n_surrogates=15, rng=g, signal_class="spikes")
    rr = jnwb.communication_subspace(
        X, Y, n_folds=4, n_surrogates=15, rng=rg.seed_entropy, signal_class="spikes",
    )
    assert np.allclose(rg.r2_by_rank, rr.r2_by_rank)
    assert rg.p_value == rr.p_value

    for bad_rng in (1.5, True, "42"):
        with pytest.raises(TypeError):
            jnwb.communication_subspace(X, Y, n_surrogates=0, rng=bad_rng, signal_class="spikes")

    with pytest.raises(TypeError):
        jnwb.communication_subspace(X, Y, signal_class="spikes")


def test_communication_subspace_signal_class_and_input_guards():
    X, Y, _ = _planted_subspace(n_obs=80, n_source=5, n_target=4, true_rank=1, seed=9)
    with pytest.raises(ValueError, match="never pooled"):
        jnwb.communication_subspace(X, Y, n_surrogates=0, signal_class=("spikes", "lfp"))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        jnwb.communication_subspace(X, Y, n_folds=3, n_surrogates=0)
    assert any(issubclass(w.category, FutureWarning) and "signal_class=" in str(w.message) for w in caught)

    # Shape, non-finite, bad surrogate method, constant target
    with pytest.raises(ValueError):
        jnwb.communication_subspace(X[:-1], Y, n_surrogates=0, signal_class="spikes")
    X_nan = X.copy()
    X_nan[0, 0] = np.nan
    with pytest.raises(ValueError):
        jnwb.communication_subspace(X_nan, Y, n_surrogates=0, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.communication_subspace(X, Y, n_surrogates=0, surrogate_method="bogus", signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.communication_subspace(X, Y, n_folds=1, n_surrogates=0, signal_class="spikes")

    # Constant target returns NaN R^2 rather than crashing with ZeroDivisionError
    Y_const = np.ones_like(Y)
    rc = jnwb.communication_subspace(X, Y_const, n_folds=3, n_surrogates=0, signal_class="lfp")
    assert rc.optimal_rank == 0
    assert np.all(np.isnan(rc.r2_by_rank))

    # Complex input and non-finite float groups refused
    with pytest.raises(ValueError, match="real-valued"):
        jnwb.communication_subspace(X + 1j, Y, n_surrogates=0, signal_class="lfp")
    bad_groups = np.arange(len(X), dtype=float)
    bad_groups[0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.communication_subspace(X, Y, groups=bad_groups, n_folds=3, n_surrogates=0, signal_class="lfp")


def test_communication_subspace_high_dim_p_ge_n_selects_positive_ridge_and_scale_invariance():
    # Defect 2 regression: p >= n_tr - 1 must NOT select lam=0.0 interpolating OLS.
    X, Y, _ = _planted_subspace(n_obs=50, n_source=60, n_target=6, true_rank=2, noise_sd=0.3, seed=29)
    res = jnwb.communication_subspace(X, Y, max_rank=4, n_folds=5, n_surrogates=0, rng=7, signal_class="spikes")
    assert np.all(res.ridge_selected_per_fold > 0.0)
    assert res.peak_r2 > 0.2

    # Defect 5 regression: Volt-scale inputs (~1e-9, s^2 < 1e-15) must remain scale-invariant.
    X_small, Y_small, _ = _planted_subspace(n_obs=120, n_source=8, n_target=6, true_rank=2, noise_sd=0.2, seed=5)
    r_unit = jnwb.communication_subspace(
        X_small, Y_small, max_rank=4, n_folds=4, n_surrogates=0, rng=3, signal_class="lfp",
    )
    r_tiny = jnwb.communication_subspace(
        X_small * 1e-10, Y_small * 1e-10, max_rank=4, n_folds=4, n_surrogates=0, rng=3, signal_class="lfp",
    )
    assert np.allclose(r_unit.r2_by_rank, r_tiny.r2_by_rank, atol=1e-6)
    assert r_unit.optimal_rank == r_tiny.optimal_rank == 2


def test_communication_subspace_grouped_surrogates_interleaved_and_unequal_refusal():
    # Defect 1 regression: interleaved equal-size groups stay intact in surrogates; unequal sizes refused.
    rng = np.random.default_rng(71)
    n_groups, per_group = 10, 4
    X_blk = rng.normal(size=(n_groups, 6))
    Y_blk = rng.normal(size=(n_groups, 5))
    # Interleave group labels: [0,1,...,9, 0,1,...,9, ...]
    groups = np.tile(np.arange(n_groups), per_group)
    X = X_blk[groups] + 0.02 * rng.normal(size=(len(groups), 6))
    Y = Y_blk[groups] + 0.02 * rng.normal(size=(len(groups), 5))
    res = jnwb.communication_subspace(
        X, Y, max_rank=3, n_folds=5, groups=groups, n_surrogates=15,
        surrogate_method="row_shuffle", rng=12, signal_class="generic",
    )
    assert res.p_value is not None and res.p_value > 0.05
    assert res.surrogate_peak_r2_mean is not None and res.surrogate_peak_r2_mean < 0.25

    # Unequal group sizes must raise ValueError when n_surrogates > 0
    unequal_groups = np.array([0, 0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 4])
    Xu = rng.normal(size=(len(unequal_groups), 4))
    Yu = rng.normal(size=(len(unequal_groups), 3))
    with pytest.raises(ValueError, match="equal group sizes"):
        jnwb.communication_subspace(
            Xu, Yu, n_folds=3, groups=unequal_groups, n_surrogates=5, rng=0, signal_class="generic",
        )
    # n_surrogates=0 still allows unequal group sizes cleanly
    ru = jnwb.communication_subspace(
        Xu, Yu, n_folds=3, groups=unequal_groups, n_surrogates=0, rng=0, signal_class="generic",
    )
    assert ru.p_value is None
