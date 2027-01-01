"""Tests for jnwb.rsa_noise_ceiling (Nili et al., 2014)."""

from __future__ import annotations

import math
import pickle

import numpy as np
import pytest
from scipy.spatial.distance import squareform

import jnwb


class TestRSANoiseCeilingOracles:
    @pytest.mark.parametrize("metric", ["spearman", "pearson", "kendall", "cosine"])
    def test_identical_rdms_yield_exact_unity_bounds(self, metric: str):
        rng = np.random.default_rng(11)
        base = rng.uniform(0.1, 2.5, size=15)  # N=6 conditions
        rdms = [base.copy() for _ in range(5)]

        res = jnwb.rsa_noise_ceiling(rdms, metric=metric)
        assert isinstance(res, jnwb.RSANoiseCeilingResult)
        assert res.n_rdms == 5
        assert res.n_conditions == 6
        assert res.n_pairs == 15
        assert res.metric == metric
        assert res.has_degenerate_rdm is False
        assert res.upper_bound == pytest.approx(1.0, abs=1e-12)
        assert res.lower_bound == pytest.approx(1.0, abs=1e-12)
        assert res.upper_sem == pytest.approx(0.0, abs=1e-12)
        assert res.lower_sem == pytest.approx(0.0, abs=1e-12)
        assert np.linalg.norm(res.reference_rdm) == pytest.approx(1.0, abs=1e-12)
        np.testing.assert_allclose(res.per_rdm_upper, 1.0, atol=1e-12)
        np.testing.assert_allclose(res.per_rdm_lower, 1.0, atol=1e-12)

    @pytest.mark.parametrize("metric", ["pearson", "cosine"])
    def test_pearson_and_cosine_cauchy_schwarz_exact_upper_optimality(self, metric: str):
        """upper_bound equals ||u_bar|| and beats every signed/shifted/orthogonal candidate."""
        rng = np.random.default_rng(23)
        n_rdms, n_pairs = 8, 21  # N=7 conditions
        truth = rng.uniform(0.2, 1.8, size=n_pairs)
        rdms = [truth + rng.normal(0.0, 0.35, size=n_pairs) for _ in range(n_rdms)]

        res = jnwb.rsa_noise_ceiling(rdms, metric=metric)
        assert res.lower_bound < res.upper_bound <= 1.0
        assert res.upper_sem > 0.0
        assert res.lower_sem > 0.0
        assert np.linalg.norm(res.reference_rdm) == pytest.approx(1.0, abs=1e-12)

        # Verify per_rdm_upper parity against jnwb.rdm_similarity(rdms[i], res.reference_rdm)
        for i, r in enumerate(rdms):
            sim_ref, _ = jnwb.rdm_similarity(r, res.reference_rdm, metric=metric)
            assert res.per_rdm_upper[i] == pytest.approx(sim_ref, abs=1e-12)

        # Candidate models: signed, mean-shifted, orthogonal, negative (crossnobis-like), and random
        candidates = [
            truth,
            -truth,
            truth - float(np.mean(truth)),
            truth + 10.0,
            rng.normal(0.0, 1.0, size=n_pairs),
            res.reference_rdm - np.dot(res.reference_rdm, truth) * truth / np.dot(truth, truth),
        ] + [rng.normal(0.0, 2.0, size=n_pairs) for _ in range(44)]
        for cand in candidates:
            mean_sim = float(np.mean([jnwb.rdm_similarity(r, cand, metric=metric)[0] for r in rdms]))
            assert mean_sim <= res.upper_bound + 1e-12

    def test_exact_hand_computed_spearman_and_kendall_oracles_and_ddof1_sem(self):
        """Hand-computed N=3, M=3 exact values for spearman, kendall, and ddof=1 SEMs."""
        # r1 = [0, 1, 2], r2 = [0, 1, 2], r3 = [1, 0, 2]
        # u1 = u2 = [-1, 0, 1]/sqrt(2), u3 = [0, -1, 1]/sqrt(2)
        # u_bar = [-2, -1, 3] / (3*sqrt(2)) -> strict ranks [1, 2, 3]
        # LOO(0) = LOO(1) = [-1, -1, 2] / (2*sqrt(2)) -> tied ranks [1.5, 1.5, 3]
        # LOO(2) = [-1, 0, 1] / sqrt(2) -> strict ranks [1, 2, 3]
        rdms = [np.array([0.0, 1.0, 2.0]), np.array([0.0, 1.0, 2.0]), np.array([1.0, 0.0, 2.0])]

        res_s = jnwb.rsa_noise_ceiling(rdms, metric="spearman")
        exp_s_up = np.array([1.0, 1.0, 0.5])
        exp_s_lo = np.array([math.sqrt(3.0) / 2.0, math.sqrt(3.0) / 2.0, 0.5])
        np.testing.assert_allclose(res_s.per_rdm_upper, exp_s_up, atol=1e-12)
        np.testing.assert_allclose(res_s.per_rdm_lower, exp_s_lo, atol=1e-12)
        assert res_s.upper_bound == pytest.approx(5.0 / 6.0, abs=1e-12)
        assert res_s.lower_bound == pytest.approx((math.sqrt(3.0) + 0.5) / 3.0, abs=1e-12)
        assert res_s.upper_sem == pytest.approx(1.0 / 6.0, abs=1e-12)
        assert res_s.lower_sem == pytest.approx(float(np.std(exp_s_lo, ddof=1) / math.sqrt(3.0)), abs=1e-12)
        for i, r in enumerate(rdms):
            assert res_s.per_rdm_upper[i] == pytest.approx(
                jnwb.rdm_similarity(r, res_s.reference_rdm, metric="spearman")[0], abs=1e-12
            )

        res_k = jnwb.rsa_noise_ceiling(rdms, metric="kendall")
        tau_tie = math.sqrt(2.0 / 3.0)
        exp_k_up = np.array([1.0, 1.0, 1.0 / 3.0])
        exp_k_lo = np.array([tau_tie, tau_tie, 1.0 / 3.0])
        np.testing.assert_allclose(res_k.per_rdm_upper, exp_k_up, atol=1e-12)
        np.testing.assert_allclose(res_k.per_rdm_lower, exp_k_lo, atol=1e-12)
        assert res_k.upper_bound == pytest.approx(7.0 / 9.0, abs=1e-12)
        assert res_k.lower_bound == pytest.approx((2.0 * tau_tie + 1.0 / 3.0) / 3.0, abs=1e-12)
        assert res_k.upper_sem == pytest.approx(2.0 / 9.0, abs=1e-12)
        assert res_k.lower_sem == pytest.approx(float(np.std(exp_k_lo, ddof=1) / math.sqrt(3.0)), abs=1e-12)
        for i, r in enumerate(rdms):
            assert res_k.per_rdm_upper[i] == pytest.approx(
                jnwb.rdm_similarity(r, res_k.reference_rdm, metric="kendall")[0], abs=1e-12
            )

    @pytest.mark.parametrize("metric", ["spearman", "pearson", "kendall", "cosine"])
    def test_balanced_tied_rdms_exact_permutation_invariance(self, metric: str):
        """IEEE-754 tie-shattering guard: balanced tied RDMs are strictly invariant to RDM order."""
        # 1x[0,1,2], 1x[1,0,2], 10x[0,0,1] -> exact tie in cols 0 and 1 of u_bar
        base = [np.array([0.0, 1.0, 2.0]), np.array([1.0, 0.0, 2.0])] + [
            np.array([0.0, 0.0, 1.0]) for _ in range(10)
        ]
        ref = jnwb.rsa_noise_ceiling(base, metric=metric)
        assert ref.lower_bound <= ref.upper_bound + 1e-12

        if metric == "spearman":
            assert ref.upper_bound == pytest.approx((2.0 * math.sqrt(3.0) / 2.0 + 10.0) / 12.0, abs=1e-12)
            assert ref.lower_bound == pytest.approx((2.0 * 0.5 + 10.0) / 12.0, abs=1e-12)
        elif metric == "kendall":
            assert ref.upper_bound == pytest.approx((2.0 * math.sqrt(2.0 / 3.0) + 10.0) / 12.0, abs=1e-12)
            assert ref.lower_bound == pytest.approx((2.0 / 3.0 + 10.0) / 12.0, abs=1e-12)

        rng = np.random.default_rng(109)
        for _ in range(10):
            perm = rng.permutation(len(base))
            res_p = jnwb.rsa_noise_ceiling([base[k] for k in perm], metric=metric)
            assert res_p.upper_bound == pytest.approx(ref.upper_bound, abs=1e-12)
            assert res_p.lower_bound == pytest.approx(ref.lower_bound, abs=1e-12)
            assert res_p.upper_sem == pytest.approx(ref.upper_sem, abs=1e-12)
            assert res_p.lower_sem == pytest.approx(ref.lower_sem, abs=1e-12)
            np.testing.assert_allclose(res_p.per_rdm_upper, ref.per_rdm_upper[perm], atol=1e-12)
            np.testing.assert_allclose(res_p.per_rdm_lower, ref.per_rdm_lower[perm], atol=1e-12)

    @pytest.mark.parametrize("metric", ["spearman", "kendall"])
    def test_spearman_and_kendall_noisy_ordering_and_2d_square_equivalence(self, metric: str):
        rng = np.random.default_rng(37)
        truth = rng.uniform(0.1, 2.0, size=10)  # N=5 conditions
        cond_rdms = [truth + rng.normal(0.0, 0.25, size=10) for _ in range(6)]
        sq_rdms = np.stack([squareform(v) for v in cond_rdms], axis=0)

        r_1d = jnwb.rsa_noise_ceiling(cond_rdms, metric=metric)
        r_3d = jnwb.rsa_noise_ceiling(sq_rdms, metric=metric)
        assert r_1d.n_conditions == 5
        assert r_1d.lower_bound < r_1d.upper_bound <= 1.0
        assert r_1d.upper_bound == pytest.approx(r_3d.upper_bound, abs=1e-12)
        assert r_1d.lower_bound == pytest.approx(r_3d.lower_bound, abs=1e-12)
        np.testing.assert_allclose(r_1d.per_rdm_upper, r_3d.per_rdm_upper, atol=1e-12)
        np.testing.assert_allclose(r_1d.per_rdm_lower, r_3d.per_rdm_lower, atol=1e-12)

    def test_independent_noise_rdms_lower_bound_near_zero_and_upper_matches_theory(self):
        rng = np.random.default_rng(51)
        m_rdms = 24
        rdms = rng.normal(0.0, 1.0, size=(m_rdms, 45))  # N=10 conditions
        for metric in ("pearson", "spearman", "kendall"):
            res = jnwb.rsa_noise_ceiling(rdms, metric=metric)
            assert abs(res.lower_bound) < 0.12
            assert res.upper_bound > res.lower_bound
            if metric == "pearson":
                # E[upper_bound] ~ 1/sqrt(M) ~ 0.204
                assert 0.10 < res.upper_bound < 0.35

    def test_two_rdms_non_identical_non_opposite_exact_pearson(self):
        """M=2 general case: lower = corr(r1, r2), upper = sqrt((1 + corr)/2)."""
        r1 = np.array([1.0, 2.0, 4.0, 7.0, 11.0, 16.0])
        r2 = np.array([2.0, 1.0, 5.0, 6.0, 12.0, 14.0])
        rho, _ = jnwb.rdm_similarity(r1, r2, metric="pearson")
        res = jnwb.rsa_noise_ceiling([r1, r2], metric="pearson")
        assert res.lower_bound == pytest.approx(rho, abs=1e-12)
        assert res.upper_bound == pytest.approx(math.sqrt(0.5 * (1.0 + rho)), abs=1e-12)
        assert res.lower_sem == pytest.approx(0.0, abs=1e-12)
        assert res.upper_sem == pytest.approx(0.0, abs=1e-12)


class TestRSANoiseCeilingEdgeCasesAndScale:
    @pytest.mark.parametrize("metric", ["spearman", "pearson", "kendall"])
    def test_opposite_pair_exact_cancellation(self, metric: str):
        v = np.array([0.1, 0.4, 0.9, 1.2, 1.8, 2.5], dtype=np.float64)
        res = jnwb.rsa_noise_ceiling([v, 3.0 - v], metric=metric)
        assert res.has_degenerate_rdm is False
        assert res.upper_bound == pytest.approx(0.0, abs=1e-12)
        assert res.lower_bound == pytest.approx(-1.0, abs=1e-12)
        np.testing.assert_allclose(res.reference_rdm, 0.0, atol=1e-12)

    @pytest.mark.parametrize("metric", ["spearman", "pearson", "kendall", "cosine"])
    def test_m3_leave_one_out_cancellation_zero_contamination(self, metric: str):
        """r1 = +v, r2 = -v, r3 = w -> LOO for r3 has u1 + u2 == 0 identically -> per_rdm_lower[2] == 0."""
        v = np.array([-2.0, -1.0, 0.0, 1.0, 2.0, 3.0], dtype=np.float64)
        w = np.array([1.0, 3.0, 2.0, 5.0, 4.0, 6.0], dtype=np.float64)
        r2 = -v if metric == "cosine" else (5.0 - v)
        res = jnwb.rsa_noise_ceiling([v, r2, w], metric=metric)
        assert res.has_degenerate_rdm is False
        assert res.per_rdm_lower[2] == pytest.approx(0.0, abs=1e-12)
        assert np.all(np.isfinite(res.per_rdm_upper))
        assert np.all(np.isfinite(res.per_rdm_lower))

    @pytest.mark.parametrize("metric", ["spearman", "pearson", "kendall", "cosine"])
    def test_extreme_per_rdm_scale_invariance(self, metric: str):
        rng = np.random.default_rng(71)
        base = [rng.uniform(0.1, 1.5, size=10) for _ in range(4)]
        scales = [1e-250, 1e250, 1e-120, 1e120]
        scaled = [r * s for r, s in zip(base, scales)]

        r_base = jnwb.rsa_noise_ceiling(base, metric=metric)
        r_scaled = jnwb.rsa_noise_ceiling(scaled, metric=metric)
        assert r_scaled.upper_bound == pytest.approx(r_base.upper_bound, abs=1e-12)
        assert r_scaled.lower_bound == pytest.approx(r_base.lower_bound, abs=1e-12)
        assert r_scaled.upper_sem == pytest.approx(r_base.upper_sem, abs=1e-12)
        assert r_scaled.lower_sem == pytest.approx(r_base.lower_sem, abs=1e-12)

    def test_constant_rdm_returns_nan_for_correlations_and_handles_float_residue(self):
        rng = np.random.default_rng(83)
        good = rng.uniform(0.1, 1.0, size=10)
        const_03 = np.full(10, 0.3, dtype=np.float64)

        for metric in ("spearman", "pearson", "kendall"):
            res = jnwb.rsa_noise_ceiling([good, const_03], metric=metric)
            assert res.has_degenerate_rdm is True
            assert np.isnan(res.upper_bound)
            assert np.isnan(res.lower_bound)
            assert np.isnan(res.upper_sem)
            assert np.isnan(res.lower_sem)
            assert np.all(np.isnan(res.per_rdm_upper))
            assert np.all(np.isnan(res.per_rdm_lower))
            assert np.all(np.isnan(res.reference_rdm))

        # Non-zero constant is valid under cosine; all-zero is degenerate under cosine
        r_cos = jnwb.rsa_noise_ceiling([good, const_03], metric="cosine")
        assert r_cos.has_degenerate_rdm is False
        assert np.isfinite(r_cos.upper_bound)
        r_cos_z = jnwb.rsa_noise_ceiling([good, np.zeros(10)], metric="cosine")
        assert r_cos_z.has_degenerate_rdm is True
        assert np.isnan(r_cos_z.upper_bound)
        assert np.isnan(r_cos_z.lower_bound)
        assert np.isnan(r_cos_z.upper_sem)
        assert np.isnan(r_cos_z.lower_sem)
        assert np.all(np.isnan(r_cos_z.per_rdm_upper))
        assert np.all(np.isnan(r_cos_z.per_rdm_lower))
        assert np.all(np.isnan(r_cos_z.reference_rdm))

    def test_validation_dtypes_mixed_inputs_dict_access_pickle_and_immutability(self):
        rng = np.random.default_rng(7)
        arr = np.abs(rng.standard_normal((4, 10))) + 0.1
        arr_orig = arr.copy()

        res = jnwb.rsa_noise_ceiling(arr, metric="spearman")
        np.testing.assert_array_equal(arr, arr_orig)
        assert res["n_rdms"] == 4
        assert "upper_bound" in res
        d = res.to_dict()
        assert d["n_conditions"] == 5
        assert d["metric"] == "spearman"
        rt = pickle.loads(pickle.dumps(res))
        assert rt.upper_bound == res.upper_bound
        np.testing.assert_array_equal(rt.per_rdm_lower, res.per_rdm_lower)

        # Mixed condensed + square tuple, float32, int32, N=3 minimum, negative crossnobis values
        mixed = (arr[0].astype(np.float32), squareform(arr[1]).astype(np.float64))
        r_mix = jnwb.rsa_noise_ceiling(mixed, metric="pearson")
        assert r_mix.n_conditions == 5
        r_int = jnwb.rsa_noise_ceiling(np.array([[1, 2, 4], [1, 3, 5]], dtype=np.int32), metric="pearson")
        assert r_int.n_conditions == 3
        r_neg = jnwb.rsa_noise_ceiling([np.array([-0.2, 0.1, 0.8]), np.array([-0.1, 0.2, 0.9])], metric="pearson")
        assert r_neg.upper_bound > 0.9

        with pytest.raises(ValueError, match="at least 2 RDMs"):
            jnwb.rsa_noise_ceiling([arr[0]])
        with pytest.raises(ValueError, match="at least 3 conditions"):
            jnwb.rsa_noise_ceiling([np.array([1.0]), np.array([2.0])])
        with pytest.raises(ValueError, match="0 conditions"):
            jnwb.rsa_noise_ceiling([np.zeros((0, 0)), np.zeros((0, 0))])
        with pytest.raises(ValueError, match="identical length"):
            jnwb.rsa_noise_ceiling([arr[0], np.ones(6)])
        with pytest.raises(ValueError, match="metric"):
            jnwb.rsa_noise_ceiling(arr, metric="jaccard")
        with pytest.raises(ValueError, match="bool"):
            jnwb.rsa_noise_ceiling(arr > 0)
        with pytest.raises(ValueError, match="boolean"):
            jnwb.rsa_noise_ceiling([[True, False, True], [0.1, 0.2, 0.3]])
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.rsa_noise_ceiling(arr + 1j)
        with pytest.raises(ValueError, match="non-finite"):
            bad = arr.copy()
            bad[1, 2] = np.nan
            jnwb.rsa_noise_ceiling(bad)
        with pytest.raises(ValueError, match="symmetric"):
            asym = np.zeros((4, 4))
            asym[0, 1] = 1.0
            jnwb.rsa_noise_ceiling([asym, asym])
        with pytest.raises(ValueError, match="sequence or array"):
            jnwb.rsa_noise_ceiling("not_rdms")
        with pytest.raises(ValueError, match="sequence or array"):
            jnwb.rsa_noise_ceiling({"a": arr[0], "b": arr[1]})
        with pytest.raises(ValueError, match="sequence or array"):
            jnwb.rsa_noise_ceiling(x for x in arr)
        with pytest.raises(ValueError, match="2-D"):
            jnwb.rsa_noise_ceiling(arr[0])
        with pytest.raises(ValueError, match="2-D"):
            jnwb.rsa_noise_ceiling(arr.reshape(2, 2, 2, 5))
        with pytest.raises(ValueError, match="sequence or array|regular numeric"):
            jnwb.rsa_noise_ceiling(np.ma.array(arr, mask=False))
        with pytest.raises(ValueError, match="regular numeric"):
            jnwb.rsa_noise_ceiling([arr[0], np.ma.array(arr[1], mask=False)])
