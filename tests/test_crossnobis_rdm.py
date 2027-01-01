"""Tests for jnwb.crossnobis_rdm (Walther et al., 2016; Ledoit & Wolf, 2004)."""

from __future__ import annotations

import json
import pickle

import numpy as np
import pytest
from scipy.spatial.distance import pdist, squareform

import jnwb


def _make_balanced_dataset(
    rng: np.random.Generator,
    mus: np.ndarray,
    cov: np.ndarray,
    n_partitions: int,
    trials_per_cell: int,
):
    """Draw Gaussian trials X with exact condition means ``mus`` (N, P) and noise ``cov`` (P, P)."""
    n_conds, n_feat = mus.shape
    chol = np.linalg.cholesky(cov)
    rows = []
    conds = []
    parts = []
    for m in range(n_partitions):
        for c in range(n_conds):
            noise = rng.standard_normal((trials_per_cell, n_feat)) @ chol.T
            rows.append(mus[c][None, :] + noise)
            conds.extend([f"c{c}"] * trials_per_cell)
            parts.extend([m] * trials_per_cell)
    return np.vstack(rows), np.array(conds), np.array(parts)


class TestCrossnobisOracles:
    def test_exact_unbiased_zero_mean_under_null_vs_positive_euclidean_bias(self):
        """Under identical condition means (mu_a == mu_b), E[crossnobis] == 0 whereas Euclidean > 0."""
        rng = np.random.default_rng(42)
        n_conds, n_feat = 4, 8
        mus = np.zeros((n_conds, n_feat), dtype=np.float64)
        idx = np.arange(n_feat)
        cov = 0.7 ** np.abs(idx[:, None] - idx[None, :])

        cross_vals = []
        euc_vals = []
        for _ in range(120):
            X, conds, parts = _make_balanced_dataset(rng, mus, cov, n_partitions=4, trials_per_cell=5)
            res = jnwb.crossnobis_rdm(X, conds, parts, shrinkage="ledoit_wolf")
            cross_vals.append(res.rdm)
            c_means = np.vstack([X[conds == f"c{c}"].mean(axis=0) for c in range(n_conds)])
            euc_vals.append((pdist(c_means, metric="sqeuclidean")) / n_feat)

        cross_arr = np.vstack(cross_vals)
        euc_arr = np.vstack(euc_vals)
        mean_cross = float(np.mean(cross_arr))
        se_cross = float(np.std(cross_arr.mean(axis=1), ddof=1) / np.sqrt(120))
        assert abs(mean_cross) < 3.0 * se_cross
        assert abs(mean_cross) < 0.03
        assert np.mean(cross_arr < 0.0) > 0.35
        assert float(np.mean(euc_arr)) > 0.08

    def test_exact_analytical_mahalanobis_recovery_and_whitening_modes(self):
        """With large trial counts and heterogeneous correlated noise, crossnobis recovers exact (da^T Sigma^-1 da)/P."""
        rng = np.random.default_rng(101)
        n_feat = 4
        cov = np.array(
            [
                [25.0, 2.0, 0.0, 0.0],
                [2.0, 0.25, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.6],
                [0.0, 0.0, 0.6, 1.0],
            ],
            dtype=np.float64,
        )
        cov_inv = np.linalg.inv(cov)
        mus = np.array(
            [
                [0.0, 0.0, 0.0, 0.0],
                [2.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, -1.0],
            ],
            dtype=np.float64,
        )
        X, conds, parts = _make_balanced_dataset(rng, mus, cov, n_partitions=4, trials_per_cell=120)
        res = jnwb.crossnobis_rdm(X, conds, parts, shrinkage="ledoit_wolf", normalize_by_features=True)
        res_unnorm = jnwb.crossnobis_rdm(X, conds, parts, shrinkage="ledoit_wolf", normalize_by_features=False)
        np.testing.assert_allclose(res_unnorm.rdm, res.rdm * n_feat, rtol=1e-12, atol=1e-12)

        i_idx, j_idx = np.triu_indices(4, k=1)
        true_d2 = np.array(
            [((mus[i] - mus[j]) @ cov_inv @ (mus[i] - mus[j])) / n_feat for i, j in zip(i_idx, j_idx)],
            dtype=np.float64,
        )
        np.testing.assert_allclose(res.rdm, true_d2, rtol=0.12, atol=0.05)
        assert res.n_conditions == 4
        assert res.n_partitions == 4
        assert res.n_features == 4
        assert res.residual_dof == 4 * 4 * 120 - 16
        assert 0.0 <= res.shrinkage_intensity < 0.05
        assert res.effective_rank == 4
        assert res.condition_number > 5.0
        assert res.per_partition_pair_rdms.shape == (6, 6)
        np.testing.assert_allclose(res.rdm_matrix, squareform(res.rdm), atol=1e-14)
        np.testing.assert_array_equal(np.diag(res.rdm_matrix), 0.0)

        # Verify fixed shrinkage=0.0 matches explicit sample covariance inversion exactly
        res_0 = jnwb.crossnobis_rdm(X, conds, parts, shrinkage=0.0, normalize_by_features=False)
        assert res_0.shrinkage_intensity == 0.0
        B = np.zeros((4, 4, n_feat))
        E_list = []
        for m in range(4):
            for c in range(4):
                sub = X[(parts == m) & (conds == f"c{c}")]
                B[m, c] = sub.mean(axis=0)
                E_list.append(sub - B[m, c])
        E = np.vstack(E_list)
        S = (E.T @ E) / (X.shape[0] - 16)
        S_inv = np.linalg.inv(S)
        pair_rdms = []
        for m1 in range(4):
            for m2 in range(m1 + 1, 4):
                d_vec = [
                    float((B[m1, i] - B[m1, j]) @ S_inv @ (B[m2, i] - B[m2, j]))
                    for i, j in zip(i_idx, j_idx)
                ]
                pair_rdms.append(d_vec)
        expected = np.mean(pair_rdms, axis=0)
        np.testing.assert_allclose(res_0.rdm, expected, rtol=1e-11, atol=1e-11)

    def test_exact_unbalanced_cells_lambda_oracle_and_minimal_n2_m2_p1(self):
        """Independent exact oracle for unbalanced cell sizes (k in {1, 2, 3, 5}) and N=2, M=2, P=1."""
        rng = np.random.default_rng(131)
        # Unbalanced 2 partitions x 3 conditions with cell counts: p0=(1, 2, 3), p1=(2, 5, 1) -> dof = 8
        counts = {(0, 0): 1, (0, 1): 2, (0, 2): 3, (1, 0): 2, (1, 1): 5, (1, 2): 1}
        rows, conds, parts, k_list = [], [], [], []
        for (m, c), k in counts.items():
            rows.append(rng.normal(loc=float(c), scale=1.0, size=(k, 3)))
            conds.extend([c] * k)
            parts.extend([m] * k)
            k_list.extend([k] * k)
        X = np.vstack(rows)
        conds_arr = np.array(conds)
        parts_arr = np.array(parts)
        k_arr = np.array(k_list, dtype=np.float64)

        res = jnwb.crossnobis_rdm(X, conds_arr, parts_arr, shrinkage="ledoit_wolf")
        assert res.residual_dof == X.shape[0] - 6

        # Independent recomputation of correlation-standardized lambda oracle
        E = np.zeros_like(X)
        for m in (0, 1):
            for c in (0, 1, 2):
                mask = (parts_arr == m) & (conds_arr == c)
                E[mask] = X[mask] - X[mask].mean(axis=0, keepdims=True)
        dof = X.shape[0] - 6
        sd = np.sqrt(np.sum(E ** 2, axis=0) / dof)
        Z = E / sd[None, :]
        R = (Z.T @ Z) / dof
        off = R.copy()
        np.fill_diagonal(off, 0.0)
        d2 = float(np.sum(off ** 2))
        b2_sum = 0.0
        for t in range(X.shape[0]):
            if k_arr[t] >= 2:
                w = k_arr[t] / (k_arr[t] - 1.0)
                for i in range(3):
                    for j in range(3):
                        if i != j:
                            b2_sum += w * (Z[t, i] * Z[t, j]) ** 2
        exp_lam = float(np.clip(min(max(0.0, (b2_sum - dof * d2) / (dof ** 2)), d2) / d2, 0.0, 1.0))
        assert res.shrinkage_intensity == pytest.approx(exp_lam, abs=1e-13)

        # Minimal N=2, M=2, P=1 with dof=4
        X1 = np.array([[0.0], [0.4], [2.0], [2.4], [0.2], [-0.2], [1.8], [2.2]])
        c1 = [0, 0, 1, 1, 0, 0, 1, 1]
        p1 = [0, 0, 0, 0, 1, 1, 1, 1]
        r1 = jnwb.crossnobis_rdm(X1, c1, p1, shrinkage="ledoit_wolf")
        assert r1.n_conditions == 2 and r1.n_partitions == 2 and r1.n_features == 1
        assert r1.residual_dof == 4 and r1.shrinkage_intensity == 1.0
        # Cell means: p0=(0.2, 2.2) diff=-2.0; p1=(0.0, 2.0) diff=-2.0; residuals=+-0.2 -> var=8*0.04/4=0.08
        assert r1.rdm[0] == pytest.approx(4.0 / 0.08, rel=1e-12)

    def test_shrinkage_none_and_dead_channel_padding_invariance(self):
        """shrinkage='none' works with dof=0; dead constant channels drop cleanly without diluting distance."""
        B0 = np.array([[0.0, 0.0], [2.0, 0.0], [0.0, 3.0]])
        B1 = np.array([[0.2, -0.1], [2.1, 0.3], [-0.2, 2.8]])
        X = np.vstack([B0, B1])
        conds = ["A", "B", "C", "A", "B", "C"]
        parts = ["p0", "p0", "p0", "p1", "p1", "p1"]

        res_none = jnwb.crossnobis_rdm(X, conds, parts, shrinkage="none", normalize_by_features=True)
        assert res_none.residual_dof == 0
        assert np.isnan(res_none.shrinkage_intensity)
        assert res_none.condition_number == 1.0
        exp_none = np.array(
            [
                np.dot(B0[0] - B0[1], B1[0] - B1[1]) / 2.0,
                np.dot(B0[0] - B0[2], B1[0] - B1[2]) / 2.0,
                np.dot(B0[1] - B0[2], B1[1] - B1[2]) / 2.0,
            ]
        )
        np.testing.assert_allclose(res_none.rdm, exp_none, atol=1e-12)

        with pytest.raises(ValueError, match="residual degree of freedom"):
            jnwb.crossnobis_rdm(X, conds, parts, shrinkage="ledoit_wolf")
        with pytest.raises(ValueError, match="residual degree of freedom"):
            jnwb.crossnobis_rdm(X, conds, parts, shrinkage="diagonal")

        # Padding with constant dead channels (0.3 everywhere) must leave normalized RDM identical!
        rng = np.random.default_rng(77)
        X2, c2, p2 = _make_balanced_dataset(
            rng,
            np.array([[0.0, 0.0], [1.0, 2.0], [0.0, 3.0]]),
            np.array([[4.0, 0.3], [0.3, 0.25]]),
            n_partitions=3,
            trials_per_cell=10,
        )
        X2_pad = np.hstack([X2, np.full((X2.shape[0], 4), 0.3, dtype=np.float64)])
        for mode in ("ledoit_wolf", "diagonal"):
            r_clean = jnwb.crossnobis_rdm(X2, c2, p2, shrinkage=mode, normalize_by_features=True)
            r_pad = jnwb.crossnobis_rdm(X2_pad, c2, p2, shrinkage=mode, normalize_by_features=True)
            assert r_pad.effective_rank == 2
            np.testing.assert_allclose(r_pad.rdm, r_clean.rdm, rtol=1e-12, atol=1e-12)

    def test_trial_and_partition_order_invariance_and_high_dim_p_gt_dof(self):
        """Result is invariant to trial shuffling, partition relabeling, and handles P > dof."""
        rng = np.random.default_rng(91)
        n_feat = 40
        mus = rng.normal(0.0, 0.5, size=(4, n_feat))
        cov = np.eye(n_feat)
        X, conds, parts = _make_balanced_dataset(rng, mus, cov, n_partitions=3, trials_per_cell=3)
        assert X.shape[0] - 12 == 24 < n_feat

        ref = jnwb.crossnobis_rdm(X, conds, parts, shrinkage="ledoit_wolf")
        assert ref.effective_rank == n_feat
        assert 0.0 < ref.shrinkage_intensity <= 1.0
        assert np.all(np.isfinite(ref.rdm))

        perm = rng.permutation(X.shape[0])
        rev_parts = np.array([f"run_{2 - p}" for p in parts[perm]])
        res_p = jnwb.crossnobis_rdm(X[perm], conds[perm], rev_parts, shrinkage="ledoit_wolf")
        np.testing.assert_allclose(res_p.rdm, ref.rdm, rtol=1e-12, atol=1e-12)
        assert res_p.shrinkage_intensity == pytest.approx(ref.shrinkage_intensity, abs=1e-13)


class TestCrossnobisEdgeCasesAndScale:
    @pytest.mark.parametrize("shrinkage", ["ledoit_wolf", "diagonal", 0.25, 1.0])
    def test_extreme_per_feature_scale_1e308_and_huge_offset_invariance(self, shrinkage):
        """Whitened crossnobis is invariant to uniform (1e-250..1e306) and per-feature (1e-250..1e250) scaling."""
        rng = np.random.default_rng(55)
        mus = np.array([[0.0, 0.0, 0.0], [1.5, -0.5, 0.2], [-0.4, 1.2, 0.8]])
        cov = np.array([[1.0, 0.3, 0.1], [0.3, 1.5, 0.2], [0.1, 0.2, 0.8]])
        X, conds, parts = _make_balanced_dataset(rng, mus, cov, n_partitions=3, trials_per_cell=6)
        ref = jnwb.crossnobis_rdm(X, conds, parts, shrinkage=shrinkage)

        for scale in (1e-250, 1e250, 1e306):
            res_s = jnwb.crossnobis_rdm(X * scale, conds, parts, shrinkage=shrinkage)
            assert res_s.has_degenerate_noise is False
            np.testing.assert_allclose(res_s.rdm, ref.rdm, rtol=1e-11, atol=1e-11)
            if not np.isnan(ref.shrinkage_intensity):
                assert res_s.shrinkage_intensity == pytest.approx(ref.shrinkage_intensity, abs=1e-12)

        col_scales = np.array([1e-250, 1e250, 1e-120], dtype=np.float64)
        res_col = jnwb.crossnobis_rdm(X * col_scales[None, :], conds, parts, shrinkage=shrinkage)
        np.testing.assert_allclose(res_col.rdm, ref.rdm, rtol=1e-11, atol=1e-11)
        if not np.isnan(ref.shrinkage_intensity):
            assert res_col.shrinkage_intensity == pytest.approx(ref.shrinkage_intensity, abs=1e-12)

        res_off = jnwb.crossnobis_rdm(X + 1e7, conds, parts, shrinkage=shrinkage)
        np.testing.assert_allclose(res_off.rdm, ref.rdm, rtol=1e-7, atol=1e-7)

    def test_noiseless_signal_ieee_residue_and_extreme_snr_overflow_return_degenerate_nan(self):
        """Zero/rounding-residue noise on informative features or SNR overflow sets has_degenerate_noise=True."""
        rng = np.random.default_rng(17)
        conds = np.tile([0, 1], 8)
        parts = np.repeat([0, 1], 8)

        # Case 1: All features noiseless (0.3 vs 1.3)
        X_all_const = np.full((16, 4), 0.3, dtype=np.float64)
        X_all_const[conds == 1] = 1.3
        for shrinkage in ("ledoit_wolf", "diagonal", 0.5):
            res = jnwb.crossnobis_rdm(X_all_const, conds, parts, shrinkage=shrinkage)
            assert res.has_degenerate_noise is True
            assert np.all(np.isnan(res.rdm))
            assert np.all(np.isnan(res.rdm_matrix))
            assert np.all(np.isnan(res.per_partition_pair_rdms))

        # Case 2: One noisy feature + one noiseless informative feature carrying IEEE-754 5.55e-17 residue
        X_res = rng.normal(size=(16, 2))
        X_res[:, 1] = np.where(conds == 0, 0.3, 1.3)
        X_res[0, 1] = np.nextafter(0.3, 1.0)  # 1-ULP rounding residue (~5.55e-17)
        for shrinkage in ("ledoit_wolf", "diagonal"):
            res_r = jnwb.crossnobis_rdm(X_res, conds, parts, shrinkage=shrinkage)
            assert res_r.has_degenerate_noise is True
            assert np.all(np.isnan(res_r.rdm))

        # Case 3: Extreme SNR overflow (1e-200 noise on O(1) signal -> squared Mahalanobis overflows float64)
        X_ovf = rng.normal(size=(16, 2))
        X_ovf[:, 1] = np.where(conds == 0, 0.0, 1.0) + rng.normal(0.0, 1e-200, size=16)
        res_ovf = jnwb.crossnobis_rdm(X_ovf, conds, parts, shrinkage="ledoit_wolf")
        assert res_ovf.has_degenerate_noise is True
        assert np.all(np.isnan(res_ovf.rdm))

        # Unwhitened shrinkage='none' remains exact on noiseless repeats
        res_none = jnwb.crossnobis_rdm(X_all_const, conds, parts, shrinkage="none", normalize_by_features=True)
        assert res_none.has_degenerate_noise is False
        assert res_none.rdm[0] == pytest.approx(1.0, abs=1e-12)

    def test_dof_one_and_independent_sessions_compose_with_rsa_noise_ceiling(self):
        """dof == 1 sets lambda=1.0 safely; independent session crossnobis RDMs feed rsa_noise_ceiling."""
        rng = np.random.default_rng(19)
        X = rng.normal(size=(7, 5))
        conds = [0, 1, 2, 0, 1, 2, 0]
        parts = [0, 0, 0, 1, 1, 1, 0]
        res = jnwb.crossnobis_rdm(X, conds, parts, shrinkage="ledoit_wolf")
        assert res.residual_dof == 1
        assert res.shrinkage_intensity == 1.0
        assert res.effective_rank == 5
        assert np.all(np.isfinite(res.rdm))

        # Valid independent-replicate composition: 4 independent sessions -> rsa_noise_ceiling
        true_mus = rng.normal(size=(5, 6))
        session_rdms = []
        for _ in range(4):
            Xs, cs, ps = _make_balanced_dataset(rng, true_mus, np.eye(6), n_partitions=3, trials_per_cell=4)
            session_rdms.append(jnwb.crossnobis_rdm(Xs, cs, ps).rdm)
        nc = jnwb.rsa_noise_ceiling(session_rdms, metric="pearson")
        assert nc.lower_bound > 0.5 and nc.lower_bound <= nc.upper_bound <= 1.0

    def test_validation_json_numpy_scalars_dict_access_pickle_and_immutability(self):
        rng = np.random.default_rng(13)
        X = rng.standard_normal((24, 5))
        X_orig = X.copy()
        conds = np.tile(["a", "b", "c"], 8)
        parts = np.repeat([0, 1], 12)

        res = jnwb.crossnobis_rdm(X, conds, parts)
        np.testing.assert_array_equal(X, X_orig)
        assert res["n_conditions"] == 3
        assert "rdm" in res
        d = res.to_dict()
        assert d["conditions"] == ["a", "b", "c"]
        assert isinstance(json.dumps(d), str)
        rt = pickle.loads(pickle.dumps(res))
        np.testing.assert_array_equal(rt.rdm, res.rdm)

        # NumPy scalar shrinkage values serialize cleanly to JSON
        for s_val in (np.int64(0), np.float32(0.25)):
            r_np = jnwb.crossnobis_rdm(X, conds, parts, shrinkage=s_val)
            assert isinstance(r_np.params["shrinkage"], float)
            assert isinstance(json.dumps(r_np.to_dict()), str)

        with pytest.raises(ValueError, match="2-D"):
            jnwb.crossnobis_rdm(X[:, 0], conds, parts)
        with pytest.raises(ValueError, match="at least 4 trials"):
            jnwb.crossnobis_rdm(X[:3], conds[:3], parts[:3])
        with pytest.raises(ValueError, match="bool"):
            jnwb.crossnobis_rdm(X > 0, conds, parts)
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.crossnobis_rdm(X + 1j, conds, parts)
        with pytest.raises(ValueError, match="non-finite"):
            bad = X.copy()
            bad[0, 0] = np.nan
            jnwb.crossnobis_rdm(bad, conds, parts)
        with pytest.raises(ValueError, match="length 24"):
            jnwb.crossnobis_rdm(X, conds[:-1], parts)
        with pytest.raises(ValueError, match="at least 2 distinct"):
            jnwb.crossnobis_rdm(X, np.zeros(24, dtype=int), parts)
        with pytest.raises(ValueError, match="at least 2 distinct"):
            jnwb.crossnobis_rdm(X, conds, np.zeros(24, dtype=int))
        with pytest.raises(ValueError, match="missing trials"):
            p_miss = parts.copy()
            p_miss[conds == "a"] = 0
            jnwb.crossnobis_rdm(X, conds, p_miss)
        with pytest.raises(ValueError, match="shrinkage"):
            jnwb.crossnobis_rdm(X, conds, parts, shrinkage="oas")
        with pytest.raises(ValueError, match="boolean"):
            jnwb.crossnobis_rdm(X, conds, parts, shrinkage=True)
        with pytest.raises(ValueError, match="in \\[0, 1\\]"):
            jnwb.crossnobis_rdm(X, conds, parts, shrinkage=1.5)
        with pytest.raises(ValueError, match="normalize_by_features"):
            jnwb.crossnobis_rdm(X, conds, parts, normalize_by_features=1)
        with pytest.raises(ValueError, match="None"):
            c_none = list(conds)
            c_none[0] = None
            jnwb.crossnobis_rdm(X, c_none, parts)
        with pytest.raises(ValueError, match="bytes"):
            jnwb.crossnobis_rdm(X, [b"a" if i % 2 == 0 else b"b" for i in range(24)], parts)
        with pytest.raises(ValueError, match="hashable"):
            jnwb.crossnobis_rdm(X, [{"k": i % 2} for i in range(24)], parts)
        with pytest.raises(ValueError, match="mutually comparable"):
            c_mix = [0 if i % 2 == 0 else "a" for i in range(24)]
            jnwb.crossnobis_rdm(X, c_mix, parts)
        with pytest.raises(ValueError, match="2-D real numeric"):
            jnwb.crossnobis_rdm(np.ma.array(X, mask=False), conds, parts)
        with pytest.raises(ValueError, match="2-D real numeric"):
            jnwb.crossnobis_rdm([np.ma.array(row, mask=False) for row in X], conds, parts)
