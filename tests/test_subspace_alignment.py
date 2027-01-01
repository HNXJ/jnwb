"""Tests for jnwb.subspace_alignment (Björck-Golub principal angles & Elsayed alignment index)."""

from __future__ import annotations

import numpy as np
import pytest

import jnwb
from jnwb import SubspaceAlignmentResult, subspace_alignment


def test_exact_principal_angles_small_angle_precision_and_orthogonality():
    """Exact Björck-Golub recovery at 0, tiny (1e-8 rad), known theta, and pi/2."""
    p = 10
    U_a = np.eye(p, 3)

    # Identical subspaces -> exact 0 angles, Grassmann=0, alignment=1
    r_same = subspace_alignment(U_a, U_a, input_mode="basis", n_surrogates=0, signal_class="generic")
    assert isinstance(r_same, SubspaceAlignmentResult)
    np.testing.assert_allclose(r_same.principal_angles_rad, np.zeros(3), atol=1e-14)
    assert r_same.grassmann_distance < 1e-14
    assert abs(r_same.alignment_index - 1.0) < 1e-14

    # Exact tiny rotation theta = 1e-8 rad (where arccos(cos(theta)) would lose precision!)
    theta_tiny = 1e-8
    U_tiny = U_a.copy()
    U_tiny[0, 0] = np.cos(theta_tiny)
    U_tiny[3, 0] = np.sin(theta_tiny)
    r_tiny = subspace_alignment(U_a, U_tiny, input_mode="basis", n_surrogates=0, signal_class="generic")
    np.testing.assert_allclose(r_tiny.principal_angles_rad, [0.0, 0.0, theta_tiny], rtol=1e-6, atol=1e-15)

    # Exact known angles (20 deg, 50 deg, 90 deg)
    thetas = np.radians([20.0, 50.0, 90.0])
    U_rot = np.zeros((p, 3))
    for i, th in enumerate(thetas):
        U_rot[i, i] = np.cos(th)
        U_rot[3 + i, i] = np.sin(th)
    r_rot = subspace_alignment(U_a, U_rot, input_mode="basis", n_surrogates=0, signal_class="generic")
    np.testing.assert_allclose(r_rot.principal_angles_rad, thetas, atol=1e-12)
    np.testing.assert_allclose(r_rot.principal_angles_deg, [20.0, 50.0, 90.0], atol=1e-10)
    np.testing.assert_allclose(r_rot.grassmann_distance, np.linalg.norm(thetas), atol=1e-12)
    np.testing.assert_allclose(r_rot.mean_cos_sq, np.mean(np.cos(thetas) ** 2), atol=1e-12)

    # Exact orthogonal subspaces -> pi/2 angles, alignment = 0
    U_orth = np.eye(p)[:, 3:6]
    r_orth = subspace_alignment(U_a, U_orth, input_mode="basis", n_surrogates=49, rng=3, signal_class="generic")
    np.testing.assert_allclose(r_orth.principal_angles_rad, np.full(3, np.pi / 2), atol=1e-12)
    assert abs(r_orth.alignment_index) < 1e-14
    assert r_orth.p_value_orthogonal is not None and r_orth.p_value_orthogonal < 0.05
    assert r_orth.p_value_aligned is not None and r_orth.p_value_aligned > 0.95


def test_data_mode_elsayed_alignment_index_and_covariance_matched_null():
    """Data mode distinguishes aligned vs orthogonal subspaces against covariance-matched null."""
    rng = np.random.default_rng(123)
    p, d = 20, 3
    Q, _ = np.linalg.qr(rng.standard_normal((p, 2 * d)))
    U1, U2 = Q[:, :d], Q[:, d : 2 * d]

    # Case 1: Strongly aligned populations sharing U1
    A = rng.standard_normal((300, d)) @ U1.T * 3.0 + rng.standard_normal((300, p)) * 0.3
    B_aligned = rng.standard_normal((300, d)) @ U1.T * 3.0 + rng.standard_normal((300, p)) * 0.3
    r_al = subspace_alignment(A, B_aligned, n_dims=d, n_surrogates=99, rng=7, signal_class="lfp")
    assert r_al.alignment_index > 0.90
    assert r_al.p_value_aligned is not None and r_al.p_value_aligned <= 0.02
    assert r_al.p_value_orthogonal is not None and r_al.p_value_orthogonal >= 0.98

    # Case 2: Strongly orthogonal populations (U1 vs U2)
    B_orth = rng.standard_normal((300, d)) @ U2.T * 3.0 + rng.standard_normal((300, p)) * 0.3
    r_or = subspace_alignment(A, B_orth, n_dims=d, n_surrogates=99, rng=7, signal_class="lfp")
    assert r_or.alignment_index < 0.08
    assert r_or.p_value_orthogonal is not None and r_or.p_value_orthogonal <= 0.02
    assert r_or.p_value_aligned is not None and r_or.p_value_aligned >= 0.98
    assert r_or.surrogate_alignment_mean is not None and r_or.surrogate_alignment_mean > r_or.alignment_index


def test_reproducibility_unequal_basis_dims_and_validation_guards():
    """Unequal basis dims, exact seed reproducibility, rank-deficient refusal, and argument checks."""
    U_a = np.eye(8, 2)
    U_b = np.eye(8, 4)
    r1 = subspace_alignment(U_a, U_b, input_mode="basis", n_surrogates=29, rng=11, signal_class="spikes")
    r2 = subspace_alignment(U_a, U_b, input_mode="basis", n_surrogates=29, rng=r1.seed_entropy, signal_class="spikes")
    assert r1.n_dims_a == 2 and r1.n_dims_b == 4
    assert r1.principal_angles_rad.shape == (2,)
    assert r1.p_value_aligned == r2.p_value_aligned
    assert r1["grassmann_distance"] == r1.grassmann_distance
    assert "principal_angles_deg" in r1.to_dict()

    # Refuses rank-deficient basis
    bad_basis = np.column_stack([np.ones(8), 2.0 * np.ones(8)])
    with pytest.raises(ValueError, match="rank-deficient"):
        subspace_alignment(bad_basis, U_a, input_mode="basis", n_surrogates=0, signal_class="generic")

    # Requires n_surrogates keyword-only
    with pytest.raises(TypeError):
        subspace_alignment(U_a, U_b, input_mode="basis", signal_class="generic")  # type: ignore[call-arg]

    # Refuses n_dims in basis mode, mismatched features, invalid mode, mixed signal_class
    with pytest.raises(ValueError, match="n_dims"):
        subspace_alignment(U_a, U_b, n_dims=2, input_mode="basis", n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="input_mode"):
        subspace_alignment(U_a, U_b, input_mode="auto", n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="A"):
        subspace_alignment(U_a.astype(bool), U_b, input_mode="basis", n_surrogates=0, signal_class="generic")
    with pytest.raises(TypeError):
        subspace_alignment(U_a, U_b, input_mode="basis", n_surrogates=0, rng=1.5, signal_class="generic")
    with pytest.raises(ValueError):
        subspace_alignment(U_a, U_b, input_mode="basis", n_surrogates=0, signal_class="spikes+lfp")

    assert jnwb.subspace_alignment is subspace_alignment
    assert jnwb.SubspaceAlignmentResult is SubspaceAlignmentResult


def test_volt_scale_invariance_and_constant_or_rank_deficient_data_mode():
    """Volt-scale data (1e-6 V) matches unit scale; constant / rank-<d data returns NaN, never bogus finite values."""
    rng = np.random.default_rng(505)
    p, d = 12, 3
    Q, _ = np.linalg.qr(rng.standard_normal((p, d)))
    A = rng.standard_normal((120, d)) @ Q.T * 2.5 + rng.standard_normal((120, p)) * 0.25
    B = rng.standard_normal((120, d)) @ Q.T * 2.5 + rng.standard_normal((120, p)) * 0.25

    r_unit = subspace_alignment(A, B, n_dims=d, n_surrogates=49, rng=7, signal_class="lfp")
    r_volt = subspace_alignment(A * 1e-6, B * 1e-6, n_dims=d, n_surrogates=49, rng=7, signal_class="lfp")
    assert r_volt.diagnostics["pool_rank_deficient"] is False
    np.testing.assert_allclose(r_volt.alignment_index, r_unit.alignment_index, rtol=1e-10)
    np.testing.assert_allclose(r_volt.principal_angles_rad, r_unit.principal_angles_rad, atol=1e-10)
    assert r_volt.p_value_aligned == r_unit.p_value_aligned

    # Non-zero constant float matrix (0.3) -> all alignment, angle, and p-value metrics must be NaN
    A_const = np.full_like(A, 0.3)
    r_const = subspace_alignment(A_const, B, n_dims=d, n_surrogates=19, rng=0, signal_class="lfp")
    assert r_const.diagnostics["data_rank_deficient"] is True
    assert np.isnan(r_const.alignment_index)
    assert np.isnan(r_const.alignment_a_to_b)
    assert np.isnan(r_const.grassmann_distance)
    assert np.all(np.isnan(r_const.principal_angles_rad))
    assert r_const.p_value_aligned is not None and np.isnan(r_const.p_value_aligned)

    # Rank-1 matrix with n_dims=3 -> rank-deficient -> NaN (no arbitrary nullspace vectors)
    A_rank1 = np.outer(rng.standard_normal(120), np.ones(p))
    r_r1 = subspace_alignment(A_rank1, B, n_dims=3, n_surrogates=19, rng=0, signal_class="lfp")
    assert r_r1.diagnostics["data_rank_deficient"] is True
    assert np.isnan(r_r1.alignment_index)
    assert np.all(np.isnan(r_r1.principal_angles_rad))

