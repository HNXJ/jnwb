"""Tests for :func:`jnwb.decoder_activation_patterns` (Haufe et al., 2014)."""

from __future__ import annotations

import pickle

import numpy as np
import pytest

import jnwb


class TestDecoderActivationPatternsAccuracy:
    def test_haufe_suppressor_channel_exact_recovery(self):
        """Classic Haufe (2014) 2-channel suppressor: w=[+1, -1] recovers a=[1, 0]."""
        rng = np.random.default_rng(1)
        n = 5000
        # Build exact orthogonal s and eta so sample Cov(s, eta) == 0 exactly
        s = rng.standard_normal(n)
        s -= s.mean()
        eta = rng.standard_normal(n)
        eta -= eta.mean()
        eta -= (np.dot(eta, s) / np.dot(s, s)) * s
        # x1 = s + eta (signal + nuisance), x2 = eta (pure nuisance suppressor)
        X = np.column_stack([s + eta, eta])
        w = np.array([1.0, -1.0])

        res = jnwb.decoder_activation_patterns(X, w, signal_class="eeg")
        assert isinstance(res, jnwb.ActivationPatternsResult)
        assert res.patterns.shape == (2,)
        assert res.correlation_patterns.shape == (2,)
        assert res.n_degenerate_slices == 0

        # Exact forward activation pattern eliminates the pure-nuisance suppressor channel!
        np.testing.assert_allclose(res.patterns, [1.0, 0.0], atol=1e-12)
        assert res.correlation_patterns[0] > 0.5
        assert abs(res.correlation_patterns[1]) < 1e-12
        # Cosine between w=[1,-1] and a=[1,0] is exactly 1 / sqrt(2)
        assert float(res.weight_to_pattern_cosine) == pytest.approx(1.0 / np.sqrt(2.0), abs=1e-12)

    def test_multitarget_exact_forward_generative_matrix_and_dense_equivalence(self):
        rng = np.random.default_rng(2)
        n, p, k = 400, 12, 3
        X = rng.standard_normal((n, p)) @ rng.standard_normal((p, p))
        W = rng.standard_normal((p, k))

        res = jnwb.decoder_activation_patterns(X, W, signal_class="lfp")
        # Compare against explicit dense Sigma_X @ W @ inv(Sigma_S_hat)
        Xc = X - X.mean(axis=0, keepdims=True)
        cov_x = (Xc.T @ Xc) / (n - 1)
        s_hat = Xc @ W
        cov_s = (s_hat.T @ s_hat) / (n - 1)
        expected = cov_x @ W @ np.linalg.inv(cov_s)

        assert res.patterns.shape == (p, k)
        assert res.correlation_patterns.shape == (p, k)
        assert res.weight_to_pattern_cosine.shape == (k,)
        np.testing.assert_allclose(res.patterns, expected, rtol=1e-11, atol=1e-11)
        assert res.effective_rank.tolist() == [k]
        assert np.all(np.isfinite(res.condition_number))

    def test_time_resolved_3d_single_and_multitarget_and_standardize(self):
        rng = np.random.default_rng(3)
        n, p, t_len = 80, 6, 5
        X = rng.standard_normal((n, p, t_len))
        # Heterogeneous feature scales (1000x ratio)
        scales = np.array([1.0, 10.0, 100.0, 1000.0, 0.1, 0.01])
        X = X * scales[None, :, None]
        w_2d = rng.standard_normal((p, t_len))
        w_3d = rng.standard_normal((p, 2, t_len))

        r2 = jnwb.decoder_activation_patterns(X, w_2d, standardize=True, signal_class="spikes")
        assert r2.patterns.shape == (p, t_len)
        assert r2.correlation_patterns.shape == (p, t_len)
        assert r2.weight_to_pattern_cosine.shape == (t_len,)
        assert np.all(r2.weight_to_pattern_cosine > 0.0)

        # Standardize=True must be strictly invariant to positive per-feature rescaling!
        X_rescaled = X * np.array([5.0, 0.2, 1e-4, 1e4, 7.0, 3.0])[None, :, None]
        r2_rs = jnwb.decoder_activation_patterns(X_rescaled, w_2d, standardize=True, signal_class="spikes")
        np.testing.assert_allclose(r2_rs.patterns, r2.patterns, rtol=1e-11, atol=1e-11)
        np.testing.assert_allclose(r2_rs.correlation_patterns, r2.correlation_patterns, rtol=1e-11, atol=1e-11)

        r3 = jnwb.decoder_activation_patterns(X, w_3d, standardize=False, signal_class="lfp")
        assert r3.patterns.shape == (p, 2, t_len)
        assert r3.weight_to_pattern_cosine.shape == (2, t_len)

    def test_bootstrap_trial_and_group_uncertainty_reproducibility(self):
        rng = np.random.default_rng(4)
        n, p = 60, 5
        s = rng.standard_normal(n)
        X = np.outer(s, np.array([1.0, -0.5, 0.0, 0.0, 0.0])) + 0.3 * rng.standard_normal((n, p))
        w = np.array([1.0, -0.5, 0.1, 0.0, 0.0])
        groups = np.repeat(np.arange(6), 10)

        gen = np.random.default_rng(99)
        r1 = jnwb.decoder_activation_patterns(
            X, w, n_bootstrap=40, ci_level=0.90, groups=groups, rng=gen, signal_class="generic"
        )
        r2 = jnwb.decoder_activation_patterns(
            X, w, n_bootstrap=40, ci_level=0.90, groups=groups, rng=r1.seed_entropy, signal_class="generic"
        )
        np.testing.assert_array_equal(r1.pattern_sem, r2.pattern_sem)
        np.testing.assert_array_equal(r1.pattern_ci_low, r2.pattern_ci_low)
        np.testing.assert_array_equal(r1.pattern_ci_high, r2.pattern_ci_high)
        assert np.all(r1.pattern_sem > 0.0)
        assert np.all(r1.pattern_ci_low <= r1.pattern_ci_high)
        assert r1.params["exchangeability_scheme"] == "group_bootstrap"

        # Un-grouped trial bootstrap
        rt = jnwb.decoder_activation_patterns(X, w, n_bootstrap=30, rng=7, signal_class="generic")
        assert rt.params["exchangeability_scheme"] == "trial_bootstrap"
        assert np.all(rt.pattern_sem > 0.0)


class TestDecoderActivationPatternsEdgeCasesAndScale:
    def test_extreme_scale_invariance_and_weight_scaling_law(self):
        rng = np.random.default_rng(5)
        X = rng.standard_normal((40, 8))
        w = rng.standard_normal(8)
        ref = jnwb.decoder_activation_patterns(X, w, signal_class="lfp")

        # Scaling X by any positive alpha leaves A, correlation_patterns, and cosine invariant!
        for sx in (1e-250, 1e250):
            got = jnwb.decoder_activation_patterns(X * sx, w, signal_class="lfp")
            np.testing.assert_allclose(got.patterns, ref.patterns, rtol=1e-11, atol=1e-12)
            np.testing.assert_allclose(got.correlation_patterns, ref.correlation_patterns, rtol=1e-11, atol=1e-12)
            np.testing.assert_allclose(got.weight_to_pattern_cosine, ref.weight_to_pattern_cosine, rtol=1e-11)

        # Scaling W by positive beta scales A by 1/beta and leaves correlations/cosine invariant!
        for sw in (1e-150, 1e150):
            got = jnwb.decoder_activation_patterns(X, w * sw, signal_class="lfp")
            np.testing.assert_allclose(got.patterns, ref.patterns / sw, rtol=1e-11)
            np.testing.assert_allclose(got.correlation_patterns, ref.correlation_patterns, rtol=1e-11, atol=1e-12)
            np.testing.assert_allclose(got.weight_to_pattern_cosine, ref.weight_to_pattern_cosine, rtol=1e-11)

    def test_degenerate_nullspace_collinear_targets_and_constant_features(self):
        rng = np.random.default_rng(6)
        n = 50
        # Nullspace weight: X[:, 1] == X[:, 0], w = [1, -1] => X @ w == 0 identically!
        col = rng.standard_normal(n)
        X_dup = np.column_stack([col, col, rng.standard_normal(n)])
        w_null = np.array([1.0, -1.0, 0.0])
        r_null = jnwb.decoder_activation_patterns(X_dup, w_null, signal_class="lfp")
        assert r_null.n_degenerate_slices == 1
        assert np.all(np.isnan(r_null.patterns))
        assert np.isnan(r_null.weight_to_pattern_cosine)

        # Zero weights and constant X
        r_zw = jnwb.decoder_activation_patterns(X_dup, np.zeros(3), signal_class="lfp")
        assert r_zw.n_degenerate_slices == 1
        assert np.all(np.isnan(r_zw.patterns))

        r_cx = jnwb.decoder_activation_patterns(np.full((10, 3), 5.0), np.array([1.0, 2.0, 3.0]), signal_class="lfp")
        assert r_cx.n_degenerate_slices == 1
        assert np.all(np.isnan(r_cx.patterns))

        # Collinear 2-target weights: rank 1 out of 2 -> finite min-norm pseudoinverse, effective_rank=1, cond=inf
        W_col = np.column_stack([np.array([1.0, 0.0, 0.5]), np.array([2.0, 0.0, 1.0])])
        r_col = jnwb.decoder_activation_patterns(X_dup, W_col, signal_class="lfp")
        assert r_col.n_degenerate_slices == 0
        assert r_col.effective_rank.tolist() == [1]
        assert np.isinf(r_col.condition_number[0])
        assert np.all(np.isfinite(r_col.patterns))

        # One constant feature column: pattern for that feature is 0.0, correlation is NaN
        X_cf = np.column_stack([rng.standard_normal(n), np.full(n, 7.0), rng.standard_normal(n)])
        r_cf = jnwb.decoder_activation_patterns(X_cf, np.array([1.0, 1.0, 0.5]), standardize=True, signal_class="lfp")
        assert r_cf.patterns[1] == 0.0
        assert np.isnan(r_cf.correlation_patterns[1])
        assert np.isfinite(r_cf.correlation_patterns[0])

    def test_validation_dict_access_pickle_and_immutability(self):
        rng = np.random.default_rng(7)
        X = rng.standard_normal((20, 4))
        w = rng.standard_normal(4)
        X_orig, w_orig = X.copy(), w.copy()

        res = jnwb.decoder_activation_patterns(X, w, n_bootstrap=0, signal_class="lfp")
        np.testing.assert_array_equal(X, X_orig)
        np.testing.assert_array_equal(w, w_orig)
        assert res["n_trials"] == 20
        assert "patterns" in res
        d = res.to_dict()
        assert d["n_features"] == 4
        rt = pickle.loads(pickle.dumps(res))
        np.testing.assert_array_equal(rt.patterns, res.patterns)

        with pytest.warns(FutureWarning, match="signal_class"):
            jnwb.decoder_activation_patterns(X, w)
        with pytest.raises(TypeError):
            jnwb.decoder_activation_patterns(X, w, rng=1.5, signal_class="lfp")
        with pytest.raises(ValueError, match="at least 2 trials"):
            jnwb.decoder_activation_patterns(X[:1], w, signal_class="lfp")
        with pytest.raises(ValueError, match="match"):
            jnwb.decoder_activation_patterns(X, np.ones(5), signal_class="lfp")
        with pytest.raises(ValueError, match="boolean"):
            jnwb.decoder_activation_patterns(X > 0, w, signal_class="lfp")
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.decoder_activation_patterns(X + 1j, w, signal_class="lfp")
        with pytest.raises(ValueError, match="rcond"):
            jnwb.decoder_activation_patterns(X, w, rcond=-0.1, signal_class="lfp")
        with pytest.raises(ValueError, match="n_bootstrap"):
            jnwb.decoder_activation_patterns(X, w, n_bootstrap=-1, signal_class="lfp")
        with pytest.raises(ValueError, match="n_bootstrap"):
            jnwb.decoder_activation_patterns(X, w, n_bootstrap=True, signal_class="lfp")
        with pytest.raises(ValueError, match="ci_level"):
            jnwb.decoder_activation_patterns(X, w, ci_level=1.0, signal_class="lfp")
        with pytest.raises(ValueError, match="at least 2 distinct"):
            jnwb.decoder_activation_patterns(X, w, n_bootstrap=5, groups=np.zeros(20), signal_class="lfp")
        with pytest.raises(ValueError, match="standardize"):
            jnwb.decoder_activation_patterns(X, w, standardize="yes", signal_class="lfp")  # type: ignore[arg-type]

    def test_p1_regressions_constant_residue_extreme_cross_feature_ratios_and_dense_checks(self):
        # P1 #1 regression: unequal exact-constant matrix containing 0.3 (float64 mean residue!)
        X_const03 = np.tile(np.array([0.3, 1.0]), (10, 1))
        for std_flag in (False, True):
            rc = jnwb.decoder_activation_patterns(
                X_const03, np.array([1.0, 0.0]), standardize=std_flag, signal_class="lfp"
            )
            assert rc.n_degenerate_slices == 1
            assert np.all(np.isnan(rc.patterns))
            assert np.all(np.isnan(rc.correlation_patterns))
            assert np.isnan(rc.weight_to_pattern_cosine)

        # P1 #2 regression: >1e15 cross-feature scale ratio under standardize=True AND standardize=False
        rng = np.random.default_rng(101)
        n = 60
        f0 = rng.standard_normal(n)
        f1 = rng.standard_normal(n)
        X_base = np.column_stack([f0, f1])
        X_huge = np.column_stack([f0 * 1e10, f1 * 1e-6])  # 1e16 ratio!
        w = np.array([1.0, 1.0])
        r_base_std = jnwb.decoder_activation_patterns(X_base, w, standardize=True, signal_class="lfp")
        r_huge_std = jnwb.decoder_activation_patterns(X_huge, w, standardize=True, signal_class="lfp")
        np.testing.assert_allclose(r_huge_std.patterns, r_base_std.patterns, rtol=1e-11, atol=1e-12)
        np.testing.assert_allclose(
            r_huge_std.correlation_patterns, r_base_std.correlation_patterns, rtol=1e-11, atol=1e-12
        )

        # Raw space with huge irrelevant feature 0 weighted at exact 0.0 must NOT trigger false degeneracy!
        r_raw_zero = jnwb.decoder_activation_patterns(
            np.column_stack([f0 * 1e16, f1]), np.array([0.0, 1.0]), standardize=False, signal_class="lfp"
        )
        assert r_raw_zero.n_degenerate_slices == 0
        assert r_raw_zero.patterns[1] == pytest.approx(1.0, abs=1e-12)
        assert r_raw_zero.correlation_patterns[1] == pytest.approx(1.0, abs=1e-12)

        # Exact dense identity for standardize=True and 3-D X
        X3 = rng.standard_normal((50, 5, 3))
        W3 = rng.standard_normal((5, 2, 3))
        r3 = jnwb.decoder_activation_patterns(X3, W3, standardize=True, signal_class="lfp")
        for t_idx in range(3):
            Xt = X3[:, :, t_idx]
            Zt = (Xt - Xt.mean(axis=0, keepdims=True)) / Xt.std(axis=0, ddof=0, keepdims=True)
            Wt = W3[:, :, t_idx]
            St = Zt @ Wt
            exp_t = (Zt.T @ St) @ np.linalg.pinv(St.T @ St)
            np.testing.assert_allclose(r3.patterns[:, :, t_idx], exp_t, rtol=1e-11, atol=1e-11)

        # Exact Moore-Penrose collinear W=[w1, 2*w1] and zero-column W=[w1, 0]
        X2 = rng.standard_normal((50, 4))
        w1 = np.array([1.0, -0.5, 0.25, 0.0])
        r_single = jnwb.decoder_activation_patterns(X2, w1, signal_class="lfp")
        r_col = jnwb.decoder_activation_patterns(X2, np.column_stack([w1, 2.0 * w1]), signal_class="lfp")
        np.testing.assert_allclose(r_col.patterns[:, 0], 0.2 * r_single.patterns, rtol=1e-11)
        np.testing.assert_allclose(r_col.patterns[:, 1], 0.4 * r_single.patterns, rtol=1e-11)
        r_zcol = jnwb.decoder_activation_patterns(X2, np.column_stack([w1, np.zeros(4)]), signal_class="lfp")
        np.testing.assert_allclose(r_zcol.patterns[:, 0], r_single.patterns, rtol=1e-11)
        np.testing.assert_allclose(r_zcol.patterns[:, 1], 0.0, atol=1e-12)
        assert np.all(np.isnan(r_zcol.correlation_patterns[:, 1]))
        assert np.isnan(r_zcol.weight_to_pattern_cosine[1])

        # Invalid groups via shared _validate_tgm_groups (complex object, float32 NaN, mixed incomparable)
        for bad_g in (
            np.array([1 + 1j] + [1] * (n - 1), dtype=object),
            np.array([np.float32("nan")] + [np.float32(1.0)] * (n - 1)),
            np.array(["a", 1] * (n // 2), dtype=object),
        ):
            with pytest.raises(ValueError, match="groups"):
                jnwb.decoder_activation_patterns(X_base, w, groups=bad_g, signal_class="lfp")

        # Deepcopy immutability of to_dict()
        d = r_single.to_dict()
        d["diagnostics"]["n_valid_bootstrap_replicates"].append(999)
        assert len(r_single.diagnostics["n_valid_bootstrap_replicates"]) == 1
