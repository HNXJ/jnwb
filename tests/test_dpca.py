"""Tests for jnwb.dpca (Kobak et al. 2016 demixed principal component analysis)."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb


def _planted_demixed_tensor(
    n_neurons: int = 24,
    n_conditions: int = 4,
    n_times: int = 30,
    noise_sd: float = 0.05,
    seed: int = 17,
):
    """Build a synthetic (N, C, T) population with orthogonal condition-only and time-only subspaces."""
    rng = np.random.default_rng(seed)
    Q, _ = np.linalg.qr(rng.normal(size=(n_neurons, 3)))
    u_cond = Q[:, 0]
    u_time = Q[:, 1]
    u_inter = Q[:, 2]

    c_vec = np.linspace(-1.5, 1.5, n_conditions)
    t_vec = np.sin(np.linspace(0.0, 2.0 * np.pi, n_times))
    inter_mat = np.outer(np.cos(np.linspace(0.0, np.pi, n_conditions)), np.cos(np.linspace(0.0, 2.0 * np.pi, n_times)))

    X = (
        2.0 * u_cond[:, None, None] * c_vec[None, :, None]
        + 1.5 * u_time[:, None, None] * t_vec[None, None, :]
        + 0.6 * u_inter[:, None, None] * inter_mat[None, :, :]
    )
    if noise_sd > 0:
        X = X + noise_sd * rng.normal(size=X.shape)
    return X, u_cond, u_time


def test_dpca_recovers_exact_anova_partition_and_demixed_axes():
    X, u_cond, u_time = _planted_demixed_tensor(noise_sd=0.0, seed=7)
    res = jnwb.dpca(
        X, n_components=2, regularization=0.0, n_surrogates=30, rng=42, signal_class="spikes",
    )
    assert isinstance(res, jnwb.DPCAResult)
    assert set(res.marginalization_variance_fraction.keys()) == {"factor_0", "factor_1", "factor_0x1"}
    # Exact orthogonal ANOVA partition sums to 1.0
    assert np.isclose(sum(res.marginalization_variance_fraction.values()), 1.0, atol=1e-10)
    # First condition component aligns with planted u_cond and is purely demixed
    cos_cond = abs(float(res.encoders["factor_0"][:, 0] @ u_cond))
    cos_time = abs(float(res.encoders["factor_1"][:, 0] @ u_time))
    assert cos_cond > 0.999
    assert cos_time > 0.999
    assert res.demixing_scores["factor_0"][0] > 0.99
    assert res.demixing_scores["factor_1"][0] > 0.99
    assert res.projections["factor_0"].shape == (2, 4, 30)
    assert res.p_values is not None and res.p_values["factor_0"] < 0.05
    assert res["marginalization_variance_fraction"] == res.marginalization_variance_fraction
    assert "encoders" in res.to_dict()


def test_dpca_custom_marginalization_grouping_and_null_calibration():
    X, _, _ = _planted_demixed_tensor(noise_sd=0.05, seed=11)
    margs = {"condition": ((0,), (0, 1)), "time": ((1,),)}
    res = jnwb.dpca(
        X, n_components=2, marginalizations=margs, n_surrogates=0, rng=0, signal_class="lfp",
    )
    assert set(res.projections.keys()) == {"condition", "time"}
    assert np.isclose(sum(res.marginalization_variance_fraction.values()), 1.0, atol=1e-10)
    assert res.p_values is None

    # Pure iid Gaussian noise should NOT show significant condition demixing
    rng = np.random.default_rng(55)
    X_noise = rng.normal(size=(20, 4, 25))
    r_null = jnwb.dpca(X_noise, n_components=2, n_surrogates=40, rng=9, signal_class="generic")
    assert r_null.p_values is not None and r_null.p_values["factor_0"] > 0.05


def test_dpca_reproducibility_scale_invariance_and_guards():
    X, _, _ = _planted_demixed_tensor(noise_sd=0.1, seed=3)
    r1 = jnwb.dpca(X, n_components=2, n_surrogates=15, rng=19, signal_class="spikes")
    r2 = jnwb.dpca(X, n_components=2, n_surrogates=15, rng=19, signal_class="spikes")
    assert np.allclose(r1.projections["factor_0"], r2.projections["factor_0"])
    assert r1.p_values == r2.p_values

    # Scale invariance down to 1e-10
    r_tiny = jnwb.dpca(X * 1e-10, n_components=2, n_surrogates=0, rng=19, signal_class="lfp")
    assert np.allclose(
        r1.explained_variance_ratio["factor_0"],
        r_tiny.explained_variance_ratio["factor_0"],
        atol=1e-6,
    )

    # Generator reproduces via seed_entropy
    g = np.random.default_rng(101)
    rg = jnwb.dpca(X, n_components=2, n_surrogates=10, rng=g, signal_class="spikes")
    rr = jnwb.dpca(X, n_components=2, n_surrogates=10, rng=rg.seed_entropy, signal_class="spikes")
    assert rg.p_values == rr.p_values

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        jnwb.dpca(X, n_components=2, n_surrogates=0, rng=0)
    assert any(issubclass(w.category, FutureWarning) and "signal_class=" in str(w.message) for w in caught)

    # Guards
    with pytest.raises(TypeError):
        jnwb.dpca(X, n_components=2, signal_class="spikes")  # missing required n_surrogates
    with pytest.raises(TypeError):
        jnwb.dpca(X, n_components=2, n_surrogates=0, rng=1.5, signal_class="spikes")
    with pytest.raises(ValueError, match="real-valued"):
        jnwb.dpca(X + 1j, n_components=2, n_surrogates=0, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.dpca(X[:, 0, :], n_components=2, n_surrogates=0, signal_class="spikes")  # 2-D rejected
    with pytest.raises(ValueError, match="partition"):
        jnwb.dpca(X, n_components=2, marginalizations={"only_one": ((0,),)}, n_surrogates=0, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.dpca(X, n_components=2, marginalizations={"bad": (0, 1)}, n_surrogates=0, signal_class="spikes")
    with pytest.raises(ValueError, match="integers"):
        jnwb.dpca(X, n_components=2, marginalizations={"bad": ((True,),)}, n_surrogates=0, signal_class="spikes")


def test_dpca_kobak_penalized_loss_optimality_and_3factor_and_nullspace_nan():
    # Defect 2 regression: exact N=2, C=3, T=2 centered ANOVA counterexample proving
    # B_phi @ [X, sqrt(lam) I] picks e2 (strictly lower Kobak penalized loss) over e1.
    c1 = np.array([1.0, -1.0, 0.0]) / np.sqrt(2.0)
    c2 = np.array([1.0, 1.0, -2.0]) / np.sqrt(12.0)
    t_vec = np.array([-1.0, 1.0])
    X = np.zeros((2, 3, 2), dtype=float)
    X[0] = c1[:, None] + np.sqrt(98.0 / 6.0) * t_vec[None, :]
    X[1] = c2[:, None]
    reg = 20.0 / 101.0  # gives lam = 10.0
    res = jnwb.dpca(X, n_components=1, regularization=reg, n_surrogates=0, rng=0, signal_class="generic")
    # Optimal encoder for factor_0 must align with e2 = [0, 1], not e1 = [1, 0].
    assert abs(res.encoders["factor_0"][1, 0]) > 0.999

    # Defect 4 regression: strictly rank-1 factor_0 with n_components=2 must yield NaN for nullspace demixing_scores[1]
    rng = np.random.default_rng(7)
    Q, _ = np.linalg.qr(rng.normal(size=(12, 2)))
    c_vec = np.linspace(-1.5, 1.5, 4)
    t_vec = np.sin(np.linspace(0.0, 2.0 * np.pi, 20, endpoint=False))
    X_r1 = 2.0 * Q[:, 0:1, None] * c_vec[None, :, None] + 1.5 * Q[:, 1:2, None] * t_vec[None, None, :]
    rp = jnwb.dpca(X_r1, n_components=2, regularization=0.0, n_surrogates=0, rng=0, signal_class="spikes")
    assert np.isnan(rp.demixing_scores["factor_0"][1])

    # Constant tensor with n_surrogates > 0 returns dict of NaN p_values (never None)
    rc = jnwb.dpca(np.ones((4, 3, 5)), n_components=2, n_surrogates=5, rng=0, signal_class="lfp")
    assert rc.p_values is not None and all(np.isnan(v) for v in rc.p_values.values())

    # 3-factor tensor (N, A, B, T): all 7 orthogonal ANOVA subsets sum to 1.0
    rng = np.random.default_rng(33)
    X3 = rng.normal(size=(8, 3, 2, 5))
    r3 = jnwb.dpca(X3, n_components=2, n_surrogates=0, rng=0, signal_class="generic")
    assert len(r3.marginalization_variance_fraction) == 7
    assert np.isclose(sum(r3.marginalization_variance_fraction.values()), 1.0, atol=1e-10)
