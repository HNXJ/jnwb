"""Tests for jnwb.cross_validated_pca (Stringer et al., 2019)."""

from __future__ import annotations

import json
import pickle

import numpy as np
import pandas as pd
import pytest

import jnwb


def _random_orthonormal(rng: np.random.Generator, n: int, k: int) -> np.ndarray:
    q, _ = np.linalg.qr(rng.standard_normal((n, k)))
    return q[:, :k]


class TestCrossValidatedPCAOracles:
    @pytest.mark.parametrize("alpha_true", [0.8, 1.0, 1.5, 2.0])
    def test_exact_noiseless_power_law_recovery_and_participation_ratio(self, alpha_true: float):
        """On exact noiseless power-law spectra var_k = c * k^(-alpha), recover exact alpha, R^2=1, and PR."""
        rng = np.random.default_rng(17)
        n_stim, n_feat, k_rank = 64, 48, 32
        u = _random_orthonormal(rng, n_stim, k_rank)
        u = u - u.mean(axis=0, keepdims=True)
        u, _ = np.linalg.qr(u)
        v = _random_orthonormal(rng, n_feat, k_rank)
        ranks = np.arange(1, k_rank + 1, dtype=np.float64)
        true_vars = 5.0 * (ranks ** (-alpha_true))
        sing = np.sqrt(true_vars * float(n_stim - 1))
        S = (u * sing[None, :]) @ v.T

        res = jnwb.cross_validated_pca(S, S, n_components=k_rank, signal_class="spikes")
        assert isinstance(res, jnwb.CrossValidatedPCAResult)
        assert res.is_degenerate is False
        assert res.components is None
        np.testing.assert_allclose(res.shared_variance, true_vars, rtol=1e-11, atol=1e-12)
        np.testing.assert_allclose(res.total_variance, true_vars, rtol=1e-11, atol=1e-12)
        assert res.signal_variance_fraction == pytest.approx(1.0, abs=1e-12)
        assert res.power_law_exponent == pytest.approx(alpha_true, abs=1e-11)
        assert res.power_law_intercept == pytest.approx(np.log10(5.0), abs=1e-11)
        assert res.power_law_r2 == pytest.approx(1.0, abs=1e-12)
        assert res.n_fit_components == k_rank
        expected_pr = float((np.sum(true_vars) ** 2) / np.sum(true_vars ** 2))
        assert res.participation_ratio == pytest.approx(expected_pr, rel=1e-11)
        assert res.raw_participation_ratio == pytest.approx(expected_pr, rel=1e-11)

    def test_pure_independent_noise_zero_mean_vs_positive_raw_pca(self):
        """Under pure independent noise (S == 0), E[shared_variance] == 0 and E[signal_fraction] == 0."""
        rng = np.random.default_rng(42)
        fracs = []
        top_shared = []
        top_raw = []
        for _ in range(100):
            x1 = rng.standard_normal((40, 25))
            x2 = rng.standard_normal((40, 25))
            res = jnwb.cross_validated_pca(x1, x2, signal_class="generic")
            fracs.append(res.signal_variance_fraction)
            top_shared.append(res.shared_variance[0])
            top_raw.append(res.total_variance[0])

        mean_frac = float(np.mean(fracs))
        se_frac = float(np.std(fracs, ddof=1) / np.sqrt(100))
        assert abs(mean_frac) < 3.0 * se_frac
        assert abs(mean_frac) < 0.02
        assert abs(float(np.mean(top_shared))) < 0.15
        assert float(np.mean(top_raw)) > 2.5

    def test_low_rank_signal_plus_isotropic_noise_separates_true_dim_from_raw_pca(self):
        """Rank-3 signal in 30-D noise: shared_variance[3:] fluctuates around 0 while PR << raw_PR."""
        rng = np.random.default_rng(73)
        n_stim, n_feat = 120, 30
        u = _random_orthonormal(rng, n_stim, 3)
        v = _random_orthonormal(rng, n_feat, 3)
        true_sv = np.array([12.0, 8.0, 5.0])
        S = (u * np.sqrt(true_sv * (n_stim - 1))[None, :]) @ v.T
        x1 = S + rng.normal(0.0, 1.0, size=(n_stim, n_feat))
        x2 = S + rng.normal(0.0, 1.0, size=(n_stim, n_feat))

        res = jnwb.cross_validated_pca(x1, x2, signal_class="spikes")
        assert np.all(res.shared_variance[:3] > 3.5)
        assert abs(float(np.mean(res.shared_variance[3:]))) < 0.25
        assert np.mean(res.shared_variance[3:] < 0.0) > 0.25
        assert res.participation_ratio < 5.0
        assert res.raw_participation_ratio > 7.5
        assert res.raw_participation_ratio > 2.5 * res.participation_ratio

    def test_symmetrize_invariance_vs_asymmetric_components_and_fit_range(self):
        """symmetrize=True is exact-swap invariant; symmetrize=False returns orthonormal pinned V1^T."""
        rng = np.random.default_rng(29)
        S = rng.normal(size=(30, 12))
        x1 = S + 0.3 * rng.normal(size=(30, 12))
        x2 = S + 0.3 * rng.normal(size=(30, 12))

        r_ab = jnwb.cross_validated_pca(x1, x2, symmetrize=True, fit_range=(2, 10), signal_class="lfp")
        r_ba = jnwb.cross_validated_pca(x2, x1, symmetrize=True, fit_range=(2, 10), signal_class="lfp")
        np.testing.assert_allclose(r_ab.shared_variance, r_ba.shared_variance, atol=1e-13)
        np.testing.assert_allclose(r_ab.total_variance, r_ba.total_variance, atol=1e-13)
        assert r_ab.signal_variance_fraction == pytest.approx(r_ba.signal_variance_fraction, abs=1e-13)
        assert r_ab.power_law_exponent == pytest.approx(r_ba.power_law_exponent, abs=1e-12)
        assert r_ab.components is None

        r_asym = jnwb.cross_validated_pca(
            x1, x2, n_components=6, symmetrize=False, center=False, signal_class="lfp"
        )
        assert r_asym.components is not None
        assert r_asym.components.shape == (6, 12)
        np.testing.assert_allclose(r_asym.components @ r_asym.components.T, np.eye(6), atol=1e-12)
        _, _, vt1 = np.linalg.svd(x1, full_matrices=False)
        z1 = x1 @ vt1[:6].T
        z2 = x2 @ vt1[:6].T
        exp_sv = np.sum(z1 * z2, axis=0) / 30.0
        np.testing.assert_allclose(r_asym.shared_variance, exp_sv, rtol=1e-12, atol=1e-12)

        # Minimal n_stimuli=2 with center=False and fit_range < 3 points
        r_min = jnwb.cross_validated_pca(x1[:2], x2[:2], center=False, fit_range=(1, 2), signal_class="lfp")
        assert r_min.n_components == 2
        assert np.isnan(r_min.power_law_exponent)


class TestCrossValidatedPCAEdgeCasesAndScale:
    @pytest.mark.parametrize("symmetrize", [True, False])
    def test_extreme_scale_invariance_1e_315_to_1e306_and_zero_preservation(self, symmetrize: bool):
        """Dimensionless outputs are exact from 1e-315 to 1e306; zero tail entries never become 0*inf=NaN."""
        rng = np.random.default_rng(61)
        u = _random_orthonormal(rng, 24, 6)
        v = _random_orthonormal(rng, 10, 6)
        S = (u * np.array([6.0, 4.0, 3.0, 2.0, 1.5, 1.0])[None, :]) @ v.T
        ref = jnwb.cross_validated_pca(S, S, symmetrize=symmetrize, signal_class="generic")
        assert np.all(ref.shared_variance[6:] == 0.0)

        for scale in (1e-250, 1e-6, 1e6, 1e250, 1e306):
            r_s = jnwb.cross_validated_pca(S * scale, S * scale, symmetrize=symmetrize, signal_class="generic")
            assert r_s.is_degenerate is False
            assert not np.any(np.isnan(r_s.shared_variance))
            assert not np.any(np.isnan(r_s.total_variance))
            # Exact zero tail preserved even when var_scale overflows to inf (no 0.0 * inf == NaN)
            np.testing.assert_array_equal(r_s.shared_variance[6:], 0.0)
            np.testing.assert_array_equal(r_s.total_variance[6:], 0.0)
            np.testing.assert_allclose(r_s.shared_variance_ratio, ref.shared_variance_ratio, rtol=1e-11, atol=1e-12)
            assert r_s.signal_variance_fraction == pytest.approx(ref.signal_variance_fraction, abs=1e-12)
            assert r_s.participation_ratio == pytest.approx(ref.participation_ratio, rel=1e-11)
            assert r_s.raw_participation_ratio == pytest.approx(ref.raw_participation_ratio, rel=1e-11)
            assert r_s.power_law_exponent == pytest.approx(ref.power_law_exponent, abs=1e-10)
            assert r_s.power_law_intercept == pytest.approx(
                ref.power_law_intercept + 2.0 * np.log10(scale), abs=1e-9
            )
            assert r_s.power_law_r2 == pytest.approx(ref.power_law_r2, abs=1e-11)

        # Subnormal-adjacent scale 1e-315: input itself has reduced precision (~30 bits) but must never
        # raise math domain error or produce NaN in variances/intercept
        r_sub = jnwb.cross_validated_pca(S * 1e-315, S * 1e-315, symmetrize=symmetrize, signal_class="generic")
        assert r_sub.is_degenerate is False
        assert not np.any(np.isnan(r_sub.shared_variance))
        assert np.isfinite(r_sub.power_law_intercept)
        np.testing.assert_allclose(r_sub.shared_variance_ratio[:6], ref.shared_variance_ratio[:6], rtol=1e-7)

    def test_cross_feature_constant_1e15_offset_and_one_zero_half_and_scale_ratio(self):
        """A huge constant 1e15 column never hides active columns; one-zero-half & 1e-200 ratio work cleanly."""
        rng = np.random.default_rng(103)
        S = rng.normal(size=(24, 6))
        x1 = S + 0.1 * rng.normal(size=(24, 6))
        x2 = S + 0.1 * rng.normal(size=(24, 6))
        ref = jnwb.cross_validated_pca(x1, x2, signal_class="generic")

        # Prepend a constant 1e15 column
        c_big = np.full((24, 1), 1e15, dtype=np.float64)
        r_big = jnwb.cross_validated_pca(np.hstack([c_big, x1]), np.hstack([c_big, x2]), signal_class="generic")
        assert r_big.is_degenerate is False
        np.testing.assert_allclose(r_big.shared_variance[:6], ref.shared_variance, rtol=1e-11, atol=1e-12)
        assert r_big.signal_variance_fraction == pytest.approx(ref.signal_variance_fraction, abs=1e-12)

        # One-zero-half behavior: symmetrize=True -> non-degenerate 0 shared; symmetrize=False with x1=0 -> degenerate
        z = np.zeros_like(S)
        r_z1_sym = jnwb.cross_validated_pca(z, S, symmetrize=True, signal_class="generic")
        r_z2_sym = jnwb.cross_validated_pca(S, z, symmetrize=True, signal_class="generic")
        assert r_z1_sym.is_degenerate is False and r_z2_sym.is_degenerate is False
        assert r_z1_sym.signal_variance_fraction == 0.0 and r_z2_sym.signal_variance_fraction == 0.0
        np.testing.assert_array_equal(r_z1_sym.shared_variance, 0.0)
        assert np.isnan(r_z1_sym.participation_ratio)
        assert np.isfinite(r_z1_sym.raw_participation_ratio)

        r_z1_asym = jnwb.cross_validated_pca(z, S, symmetrize=False, signal_class="generic")
        assert r_z1_asym.is_degenerate is True and r_z1_asym.components is None
        r_z2_asym = jnwb.cross_validated_pca(S, z, symmetrize=False, signal_class="generic")
        assert r_z2_asym.is_degenerate is False and r_z2_asym.components is not None
        assert r_z2_asym.signal_variance_fraction == 0.0

        # Extreme x1/x2 scale ratio (1e-200) under symmetrize=False stays non-degenerate with exact exponent/PR
        r_ratio = jnwb.cross_validated_pca(S * 1e-200, S, symmetrize=False, signal_class="generic")
        r_unit = jnwb.cross_validated_pca(S, S, symmetrize=False, signal_class="generic")
        assert r_ratio.is_degenerate is False
        assert r_ratio.participation_ratio == pytest.approx(r_unit.participation_ratio, rel=1e-11)
        assert r_ratio.power_law_exponent == pytest.approx(r_unit.power_law_exponent, abs=1e-11)

    def test_constant_03_zero_flat_spectrum_and_rank_deficient_handling(self):
        """IEEE-754 0.3 constant halves return is_degenerate=True; flat spectrum has alpha=0, r2=NaN."""
        const_03 = np.full((12, 5), 0.3, dtype=np.float64)
        r_deg = jnwb.cross_validated_pca(const_03, const_03, center=True, signal_class="generic")
        assert r_deg.is_degenerate is True
        assert np.all(r_deg.shared_variance == 0.0)
        assert np.isnan(r_deg.signal_variance_fraction)
        assert np.isnan(r_deg.power_law_exponent)

        r_zero = jnwb.cross_validated_pca(np.zeros((12, 5)), np.zeros((12, 5)), center=False, signal_class="generic")
        assert r_zero.is_degenerate is True

        # Flat positive spectrum (equal singular values) -> alpha=0.0, r2=NaN
        rng = np.random.default_rng(89)
        u4 = _random_orthonormal(rng, 20, 4)
        u4 = u4 - u4.mean(axis=0, keepdims=True)
        u4, _ = np.linalg.qr(u4)
        v4 = _random_orthonormal(rng, 6, 4)
        S_flat = (u4 * 2.0) @ v4.T
        r_flat = jnwb.cross_validated_pca(S_flat, S_flat, n_components=4, signal_class="generic")
        assert r_flat.power_law_exponent == pytest.approx(0.0, abs=1e-12)
        assert np.isnan(r_flat.power_law_r2)

        # Exact rank-2 noiseless signal in 8 features: trailing 6 null modes are exact 0.0
        u = _random_orthonormal(rng, 20, 2)
        v = _random_orthonormal(rng, 8, 2)
        S = (u * np.array([4.0, 2.0])[None, :]) @ v.T
        for sym in (True, False):
            r_r2 = jnwb.cross_validated_pca(S, S, symmetrize=sym, signal_class="generic")
            assert r_r2.is_degenerate is False
            assert r_r2.n_fit_components == 2
            assert np.isnan(r_r2.power_law_exponent)
            np.testing.assert_array_equal(r_r2.shared_variance[2:], 0.0)

    def test_validation_dict_access_json_pickle_and_immutability(self):
        rng = np.random.default_rng(5)
        x1 = rng.standard_normal((16, 6))
        x2 = x1 + 0.1 * rng.standard_normal((16, 6))
        x1_orig, x2_orig = x1.copy(), x2.copy()

        res = jnwb.cross_validated_pca(x1, x2, n_components=np.int64(5), fit_range=(np.int64(1), np.int64(5)), signal_class="spikes")
        np.testing.assert_array_equal(x1, x1_orig)
        np.testing.assert_array_equal(x2, x2_orig)
        assert res["n_stimuli"] == 16
        assert "shared_variance" in res
        d = res.to_dict()
        assert isinstance(json.dumps(d), str)
        rt = pickle.loads(pickle.dumps(res))
        np.testing.assert_array_equal(rt.shared_variance, res.shared_variance)

        with pytest.raises(ValueError, match="identical shape"):
            jnwb.cross_validated_pca(x1, x2[:-1], signal_class="spikes")
        with pytest.raises(ValueError, match="2-D"):
            jnwb.cross_validated_pca(x1[:, 0], x2[:, 0], signal_class="spikes")
        with pytest.raises(ValueError, match="n_stimuli >= 3"):
            jnwb.cross_validated_pca(x1[:2], x2[:2], center=True, signal_class="spikes")
        with pytest.raises(ValueError, match="n_features >= 2"):
            jnwb.cross_validated_pca(x1[:, :1], x2[:, :1], signal_class="spikes")
        with pytest.raises(ValueError, match="bool"):
            jnwb.cross_validated_pca(x1 > 0, x2, signal_class="spikes")
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.cross_validated_pca(x1 + 1j, x2, signal_class="spikes")
        with pytest.raises(ValueError, match="non-finite"):
            bad = x1.copy()
            bad[0, 0] = np.nan
            jnwb.cross_validated_pca(bad, x2, signal_class="spikes")
        with pytest.raises(ValueError, match="non-finite"):
            bad2 = x2.copy()
            bad2[0, 0] = np.inf
            jnwb.cross_validated_pca(x1, bad2, signal_class="spikes")
        with pytest.raises(ValueError, match="n_components"):
            jnwb.cross_validated_pca(x1, x2, n_components=7, signal_class="spikes")
        with pytest.raises(ValueError, match="n_components"):
            jnwb.cross_validated_pca(x1, x2, n_components=True, signal_class="spikes")
        with pytest.raises(ValueError, match="center"):
            jnwb.cross_validated_pca(x1, x2, center=1, signal_class="spikes")
        with pytest.raises(ValueError, match="Python bool"):
            jnwb.cross_validated_pca(x1, x2, center=np.bool_(True), signal_class="spikes")
        with pytest.raises(ValueError, match="symmetrize"):
            jnwb.cross_validated_pca(x1, x2, symmetrize=0, signal_class="spikes")
        with pytest.raises(ValueError, match="fit_range"):
            jnwb.cross_validated_pca(x1, x2, fit_range=(3, 2), signal_class="spikes")
        with pytest.raises(ValueError, match="fit_range"):
            jnwb.cross_validated_pca(x1, x2, fit_range=(1, 10), signal_class="spikes")
        with pytest.raises(ValueError, match="fit_range"):
            jnwb.cross_validated_pca(x1, x2, fit_range=pd.Series([1, 5], index=[10, 20]), signal_class="spikes")
        with pytest.raises(ValueError, match="2-D real numeric"):
            jnwb.cross_validated_pca(np.ma.array(x1, mask=False), x2, signal_class="spikes")
        with pytest.raises(ValueError, match="signal_class"):
            jnwb.cross_validated_pca(x1, x2, signal_class="spikes+lfp")
