"""Tests for Tensor Component Analysis (jnwb._tca / jnwb.trajectory)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

import jnwb


def _planted_tensor(
    rng: np.random.Generator,
    shape: tuple[int, int, int],
    rank: int,
    *,
    nonnegative: bool,
    noise_std: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    n0, n1, n2 = shape
    if nonnegative:
        a = np.abs(rng.standard_normal((n0, rank))) + 0.1
        b = np.abs(rng.standard_normal((n1, rank))) + 0.1
        c = np.abs(rng.standard_normal((n2, rank))) + 0.1
    else:
        a = rng.standard_normal((n0, rank))
        b = rng.standard_normal((n1, rank))
        c = rng.standard_normal((n2, rank))
    a /= np.linalg.norm(a, axis=0, keepdims=True)
    b /= np.linalg.norm(b, axis=0, keepdims=True)
    c /= np.linalg.norm(c, axis=0, keepdims=True)
    w = np.linspace(3.0, 1.5, rank)
    x = np.einsum("r,ir,jr,kr->ijk", w, a, b, c)
    if noise_std > 0.0:
        x = x + noise_std * rng.standard_normal(shape)
    return x, a, b, c


def test_tca_recovers_unconstrained_and_nonnegative_planted_tensors():
    rng = np.random.default_rng(11)
    x, a_true, b_true, c_true = _planted_tensor(rng, (18, 12, 24), rank=2, nonnegative=False)
    res = jnwb.tensor_component_analysis(
        x, n_components=2, nonnegative=False, n_restarts=4, max_iter=400, tol=1e-9,
        ridge=0.0, rng=42, signal_class="lfp",
    )
    assert not res.is_degenerate
    assert res.r_squared > 0.999
    assert res.explained_energy > 0.999
    assert res.reconstruction_error < 1e-2
    assert res.mean_similarity > 0.98
    assert res.weights[0] >= res.weights[1] > 0.0
    # Match each true component to best recovered component by cosine product
    for r in range(2):
        sims = [
            abs(res.trial_factors[:, k] @ a_true[:, r])
            * abs(res.feature_factors[:, k] @ b_true[:, r])
            * abs(res.time_factors[:, k] @ c_true[:, r])
            for k in range(2)
        ]
        assert max(sims) > 0.99

    # Nonnegative HALS recovery on strictly distinct planted positive factors
    t_grid = np.linspace(0.0, 1.0, 30)
    a_nn = np.column_stack([np.r_[np.ones(10), np.full(10, 0.05)], np.r_[np.full(10, 0.05), np.ones(10)]])
    b_nn = np.column_stack([np.r_[np.ones(6), np.full(6, 0.05)], np.r_[np.full(6, 0.05), np.ones(6)]])
    c_nn = np.column_stack([np.exp(-((t_grid - 0.3) ** 2) / 0.02), np.exp(-((t_grid - 0.7) ** 2) / 0.02)])
    x_nn = np.einsum("ir,jr,kr->ijk", a_nn, b_nn, c_nn)
    res_nn = jnwb.tensor_component_analysis(
        x_nn, n_components=2, nonnegative=True, n_restarts=4, max_iter=400, tol=1e-9,
        ridge=0.0, rng=7, signal_class="spikes",
    )
    assert np.all(res_nn.trial_factors >= 0.0)
    assert np.all(res_nn.feature_factors >= 0.0)
    assert np.all(res_nn.time_factors >= 0.0)
    assert res_nn.r_squared > 0.999
    assert res_nn.mean_similarity > 0.80
    # Verify factor recovery of planted nonnegative components directly
    a_nn_u = a_nn / np.linalg.norm(a_nn, axis=0, keepdims=True)
    b_nn_u = b_nn / np.linalg.norm(b_nn, axis=0, keepdims=True)
    c_nn_u = c_nn / np.linalg.norm(c_nn, axis=0, keepdims=True)
    for r in range(2):
        sims = [
            float(res_nn.trial_factors[:, k] @ a_nn_u[:, r])
            * float(res_nn.feature_factors[:, k] @ b_nn_u[:, r])
            * float(res_nn.time_factors[:, k] @ c_nn_u[:, r])
            for k in range(2)
        ]
        assert max(sims) > 0.99


def test_tca_speckled_cv_separates_low_rank_from_noise():
    rng = np.random.default_rng(23)
    x_lr, _, _, _ = _planted_tensor(rng, (16, 10, 20), rank=2, nonnegative=False, noise_std=0.01)
    r_lr = jnwb.tensor_component_analysis(
        x_lr, n_components=2, n_restarts=2, max_iter=250, cv_fraction=0.15,
        rng=5, signal_class="lfp",
    )
    assert r_lr.cv_r2 is not None and r_lr.cv_r2 > 0.80

    x_noise = rng.standard_normal((16, 10, 20))
    r_noise = jnwb.tensor_component_analysis(
        x_noise, n_components=2, n_restarts=2, max_iter=150, cv_fraction=0.15,
        rng=5, signal_class="generic",
    )
    assert r_noise.cv_r2 is not None and r_noise.cv_r2 < 0.10


def test_tca_constant_zero_extreme_scales_replay_and_json():
    # All-zero degenerate return
    r_zero = jnwb.tensor_component_analysis(
        np.zeros((4, 3, 5)), n_components=2, cv_fraction=0.2, rng=0, signal_class="lfp",
    )
    assert r_zero.is_degenerate
    assert np.isnan(r_zero.r_squared)
    assert np.isnan(r_zero.cv_r2)
    assert r_zero.diagnostics["reason"] == "all_zero_tensor"

    # Constant nonzero tensor: explained_energy == 1.0, r_squared is NaN (ss_tot == 0)
    r_const = jnwb.tensor_component_analysis(
        np.full((5, 4, 6), 2.5), n_components=1, max_iter=100, rng=0, signal_class="lfp",
    )
    assert not r_const.is_degenerate
    assert np.isnan(r_const.r_squared)
    assert r_const.explained_energy == pytest.approx(1.0, abs=1e-6)

    # Extreme scales (1e±200 and ±1.5e308)
    rng = np.random.default_rng(31)
    x_base = rng.standard_normal((8, 5, 10))
    r_base = jnwb.tensor_component_analysis(
        x_base, n_components=2, n_restarts=2, rng=19, signal_class="generic",
    )
    for scale in (1e-200, 1e200):
        r_s = jnwb.tensor_component_analysis(
            x_base * scale, n_components=2, n_restarts=2, rng=19, signal_class="generic",
        )
        np.testing.assert_allclose(r_s.r_squared, r_base.r_squared, rtol=1e-10, atol=1e-10)
        np.testing.assert_allclose(r_s.weights, r_base.weights * scale, rtol=1e-10)

    x_big = np.where(x_base >= 0.0, 1.5e308, -1.5e308)
    r_big = jnwb.tensor_component_analysis(
        x_big, n_components=2, n_restarts=2, rng=19, signal_class="generic",
    )
    assert not r_big.is_degenerate
    assert np.isfinite(r_big.r_squared)
    assert np.isfinite(r_big.explained_energy)
    assert r_big.diagnostics["weights_overflow"] is True
    assert np.any(np.isinf(r_big.weights))

    # Unit L2 column norms
    for mat in (r_base.trial_factors, r_base.feature_factors, r_base.time_factors):
        np.testing.assert_allclose(np.linalg.norm(mat, axis=0), np.ones(2), atol=1e-12)

    # Constant 0.3 tensor, n_restarts == 1, cv_fraction == 0.0
    r_c03 = jnwb.tensor_component_analysis(
        np.full((4, 3, 5), 0.3), n_components=1, n_restarts=1, cv_fraction=0.0,
        rng=0, signal_class="generic",
    )
    assert r_c03.cv_r2 is None
    assert r_c03.mean_similarity == 1.0
    assert np.isnan(r_c03.r_squared)
    assert r_c03.explained_energy == pytest.approx(1.0, abs=1e-6)

    # Replay via seed_entropy and strict RFC-8259 JSON serialization
    r_rep = jnwb.tensor_component_analysis(
        x_base, n_components=2, n_restarts=2, rng=r_base.seed_entropy, signal_class="generic",
    )
    assert r_base["r_squared"] == r_rep["r_squared"]
    assert r_base.seed_entropy == r_base.params["surrogate_seed_entropy"]
    payload = r_base.to_dict()
    parsed = json.loads(json.dumps(payload, allow_nan=False))
    assert parsed["r_squared"] == pytest.approx(r_base.r_squared)


def test_tca_hals_nonorthogonal_unequal_weights_and_collinear_tiny_ridge():
    from jnwb._tca import _fit_single_cp

    # Partially overlapping sparse nonnegative factors with unequal weights
    # (moderate cosine overlap ~0.45-0.6 in every mode + strong separability).
    rng = np.random.default_rng(77)
    n0, n1, n2 = 20, 14, 28
    a_true = np.zeros((n0, 2), dtype=np.float64)
    a_true[0:14, 0] = np.abs(rng.standard_normal(14)) + 0.5
    a_true[6:20, 1] = np.abs(rng.standard_normal(14)) + 0.5
    b_true = np.zeros((n1, 2), dtype=np.float64)
    b_true[0:10, 0] = np.abs(rng.standard_normal(10)) + 0.5
    b_true[4:14, 1] = np.abs(rng.standard_normal(10)) + 0.5
    c_true = np.zeros((n2, 2), dtype=np.float64)
    c_true[0:20, 0] = np.abs(rng.standard_normal(20)) + 0.5
    c_true[8:28, 1] = np.abs(rng.standard_normal(20)) + 0.5
    a_true /= np.linalg.norm(a_true, axis=0, keepdims=True)
    b_true /= np.linalg.norm(b_true, axis=0, keepdims=True)
    c_true /= np.linalg.norm(c_true, axis=0, keepdims=True)
    w_true = np.array([10.0, 2.0])
    x = np.einsum("r,ir,jr,kr->ijk", w_true, a_true, b_true, c_true)

    res = jnwb.tensor_component_analysis(
        x, n_components=2, nonnegative=True, n_restarts=5, max_iter=600, tol=1e-10,
        ridge=0.0, rng=13, signal_class="spikes",
    )
    assert res.r_squared > 0.9999
    assert res.reconstruction_error < 1e-2
    assert res.weights[0] == pytest.approx(w_true[0], rel=0.02)
    assert res.weights[1] == pytest.approx(w_true[1], rel=0.02)
    for r in range(2):
        sims = [
            float(res.trial_factors[:, k] @ a_true[:, r])
            * float(res.feature_factors[:, k] @ b_true[:, r])
            * float(res.time_factors[:, k] @ c_true[:, r])
            for k in range(2)
        ]
        assert max(sims) > 0.995

    # Monotonic per-sweep objective decrease on NCP-HALS from the same initialization
    x_s = x / float(np.max(np.abs(x)))
    errs = [
        _fit_single_cp(
            x_s, 2, nonnegative=True, max_iter=mi, tol=0.0, ridge=0.0,
            gen=np.random.default_rng(123),
        )[4]
        for mi in (1, 5, 20)
    ]
    assert errs[2] < errs[1] < errs[0]

    # Collinear rank-1 tensor with tiny positive ridge below float64 ULP must not raise LinAlgError
    u = rng.standard_normal((8, 1))
    v = rng.standard_normal((6, 1))
    w = rng.standard_normal((10, 1))
    x_col = np.einsum("ir,jr,kr->ijk", u, v, w)
    r_col = jnwb.tensor_component_analysis(
        x_col, n_components=3, nonnegative=False, n_restarts=2, max_iter=50,
        ridge=1e-30, rng=4, signal_class="lfp",
    )
    assert np.isfinite(r_col.r_squared)
    assert r_col.r_squared > 0.999


def test_tca_cv_nonnegative_and_no_heldout_leakage():
    from jnwb._tca import _fit_single_cp, _tca_similarity

    # Signed triple-product similarity check:
    # rank-1 negated tensor gives -1; rank-2 orthogonal negated picks off-diagonal 0;
    # rank-2 paired flip (-a, -b, c) gives +1.
    a1 = np.array([[1.0], [0.0]])
    b1 = np.array([[1.0], [0.0]])
    c1 = np.array([[1.0], [0.0]])
    w1 = np.array([2.0])
    assert _tca_similarity((a1, b1, c1, w1), (-a1, b1, c1, w1)) == pytest.approx(-1.0)
    a = np.array([[1.0, 0.0], [0.0, 1.0]])
    b = np.array([[1.0, 0.0], [0.0, 1.0]])
    c = np.array([[1.0, 0.0], [0.0, 1.0]])
    w = np.array([2.0, 1.0])
    assert _tca_similarity((a, b, c, w), (-a, b, c, w)) == pytest.approx(0.0)
    assert _tca_similarity((a, b, c, w), (-a, -b, c, w)) == pytest.approx(1.0)

    # Nonnegative CV recovers low-rank positive tensor
    rng = np.random.default_rng(51)
    x_nn, _, _, _ = _planted_tensor(rng, (16, 10, 20), rank=2, nonnegative=True, noise_std=0.0)
    r_cv_nn = jnwb.tensor_component_analysis(
        x_nn, n_components=2, nonnegative=True, n_restarts=2, max_iter=300,
        cv_fraction=0.15, rng=9, signal_class="spikes",
    )
    assert r_cv_nn.cv_r2 is not None and r_cv_nn.cv_r2 > 0.85

    # Held-out entry outlier must not leak into CV fit via scaling or x_norm
    x_base = rng.standard_normal((8, 6, 8))
    held = np.zeros_like(x_base, dtype=bool)
    held[0, 0, 0] = True
    x_a = x_base.copy()
    x_b = x_base.copy()
    x_a[0, 0, 0] = 1e7
    x_b[0, 0, 0] = 1e9
    scale_a = float(np.max(np.abs(x_a[~held])))
    scale_b = float(np.max(np.abs(x_b[~held])))
    assert scale_a == scale_b
    obs_a = np.where(held, 0.0, x_a / scale_a)
    obs_b = np.where(held, 0.0, x_b / scale_b)
    mu_a = float(np.mean(obs_a[~held]))
    fit_a = _fit_single_cp(
        obs_a, 2, nonnegative=False, max_iter=40, tol=1e-6, ridge=1e-8,
        gen=np.random.default_rng(123), held_mask=held, mu_train=mu_a,
    )
    fit_b = _fit_single_cp(
        obs_b, 2, nonnegative=False, max_iter=40, tol=1e-6, ridge=1e-8,
        gen=np.random.default_rng(123), held_mask=held, mu_train=mu_a,
    )
    for arr_a, arr_b in zip(fit_a[:4], fit_b[:4], strict=True):
        np.testing.assert_array_equal(arr_a, arr_b)

    # Full public API: replacing one entry with 1e7 in cv mode leaves all-observed scale untouched
    r_out = jnwb.tensor_component_analysis(
        x_a, n_components=2, n_restarts=1, max_iter=40, cv_fraction=0.1,
        rng=7, signal_class="generic",
    )
    assert np.isfinite(r_out.cv_r2)

    # Also verify exact 1-ULP weights_overflow check: 1e308 * 2.0 overflows to inf
    from jnwb._tca import _compute_tca
    x_edge = np.zeros((3, 3, 3), dtype=np.float64)
    x_edge[:, :, :] = 1.5e308
    out_edge = _compute_tca(
        x_edge, n_components=1, nonnegative=True, n_restarts=1, max_iter=20,
        tol=1e-8, ridge=0.0, cv_fraction=0.0,
        gen=np.random.default_rng(0), seed_entropy=0, checked_class="generic",
    )
    assert out_edge["diagnostics"]["weights_overflow"] is True
    assert np.isinf(out_edge["weights"][0])


def test_tca_validation_errors():
    x = np.random.default_rng(0).standard_normal((5, 4, 6))
    with pytest.raises(TypeError):
        jnwb.tensor_component_analysis(x)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.tensor_component_analysis(x, n_components=2, rng=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=0)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=25)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, nonnegative=True)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, nonnegative=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, n_restarts=0)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, n_restarts=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, max_iter=0)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, tol=-1.0)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, ridge=-1.0)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, cv_fraction=-0.1)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x, n_components=2, cv_fraction=0.5)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x[:, :, 0], n_components=2)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(np.ones((1, 4, 6)), n_components=1)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(np.ma.array(x), n_components=2)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(pd.DataFrame({"a": x.ravel()}), n_components=2)
    with pytest.raises(ValueError):
        jnwb.tensor_component_analysis(x.astype(np.complex128), n_components=2)
    bad = x.copy()
    bad[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.tensor_component_analysis(bad, n_components=2)
    bad_inf = x.copy()
    bad_inf[0, 0, 0] = np.inf
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.tensor_component_analysis(bad_inf, n_components=2)
