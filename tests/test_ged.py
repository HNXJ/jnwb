"""Tests for jnwb.ged and GEDResult (Cohen, 2022; Haufe et al., 2014)."""

from __future__ import annotations

import json
import warnings

import numpy as np
import pytest

import jnwb
from jnwb import GEDResult, ged


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(abs(np.dot(a, b)) / (na * nb))


def _sim_rank1_contrast(
    n_ch: int = 8,
    n_samples: int = 2000,
    seed: int = 42,
    amp: float = 3.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    a_true = np.linspace(-1.0, 1.0, n_ch)
    a_true /= np.linalg.norm(a_true)
    # Strongly correlated shared broadband background so backward W != forward pattern A.
    mixer = rng.normal(size=(n_ch, n_ch))
    noise_factor = mixer @ mixer.T + 0.5 * np.eye(n_ch)
    ref = noise_factor @ rng.normal(scale=0.5, size=(n_ch, n_samples))
    sig_bg = noise_factor @ rng.normal(scale=0.5, size=(n_ch, n_samples))
    sig = sig_bg + np.outer(a_true, rng.normal(scale=amp, size=n_samples))
    return sig, ref, a_true


class TestAnalyticalOracles:
    def test_planted_rank1_contrast_identities_and_pattern_recovery(self) -> None:
        sig, ref, a_true = _sim_rank1_contrast(n_ch=8, n_samples=4000, seed=42, amp=3.5)
        res = ged(sig, ref, n_surrogates=0, signal_class="generic")

        assert isinstance(res, GEDResult)
        assert not res.is_degenerate
        assert res.n_components == 8
        assert res.effective_rank == 8
        assert res.p_values is None
        assert np.isnan(res.surrogate_max_eigenvalue_mean)
        assert np.isnan(res.surrogate_max_eigenvalue_std)
        assert res.eigenvalues[0] > 5.0 * res.eigenvalues[1]
        assert _cosine_sim(res.patterns[:, 0], a_true) > 0.99
        assert _cosine_sim(res.patterns[:, 0], a_true) > _cosine_sim(res.filters[:, 0], a_true)

        # Independent generalized eigenvalue & Haufe biorthogonality checks.
        sc = sig - np.mean(sig, axis=1, keepdims=True)
        rc = ref - np.mean(ref, axis=1, keepdims=True)
        cs = (sc @ sc.T) / float(sc.shape[1] - 1)
        cr = (rc @ rc.T) / float(rc.shape[1] - 1)
        W = res.filters
        np.testing.assert_allclose(W.T @ cr @ W, np.eye(8), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ cs @ W, np.diag(res.eigenvalues), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ res.patterns, np.eye(8), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(res.csp_eigenvalues, res.eigenvalues / (1.0 + res.eigenvalues), rtol=1e-12)
        np.testing.assert_allclose(np.sum(res.variance_explained), 1.0, rtol=1e-12)
        np.testing.assert_allclose(np.var(res.sources_reference, axis=1, ddof=1), np.ones(8), rtol=1e-8)
        np.testing.assert_allclose(np.var(res.sources_signal, axis=1, ddof=1), res.eigenvalues, rtol=1e-8)

    def test_planted_rank2_contrast_subspace(self) -> None:
        rng = np.random.default_rng(7)
        n_ch, n_samples = 8, 5000
        a1 = np.array([1, 1, 1, 0, 0, 0, 0, 0], dtype=np.float64)
        a2 = np.array([0, 0, 0, 0, 0, 1, -1, 1], dtype=np.float64)
        a1 /= np.linalg.norm(a1)
        a2 /= np.linalg.norm(a2)
        ref = rng.normal(scale=0.5, size=(n_ch, n_samples))
        sig = (
            rng.normal(scale=0.5, size=(n_ch, n_samples))
            + np.outer(a1, rng.normal(scale=2.5, size=n_samples))
            + np.outer(a2, rng.normal(scale=2.5, size=n_samples))
        )
        res = ged(sig, ref, n_components=2, n_surrogates=0, signal_class="generic")
        assert res.eigenvalues[0] > 5.0
        assert res.eigenvalues[1] > 5.0
        assert np.sum(res.variance_explained) < 1.0
        Q, _ = np.linalg.qr(res.patterns)
        for a_vec in (a1, a2):
            assert float(np.linalg.norm(Q.T @ a_vec)) > 0.99

    @pytest.mark.parametrize("reg", [0.1, 1.0])
    def test_regularized_identities(self, reg: float) -> None:
        sig, ref, _ = _sim_rank1_contrast(n_ch=6, n_samples=1000, seed=15, amp=2.0)
        res = ged(sig, ref, n_components=3, reg=reg, n_surrogates=0, signal_class="generic")
        sc = sig - np.mean(sig, axis=1, keepdims=True)
        rc = ref - np.mean(ref, axis=1, keepdims=True)
        cs = (sc @ sc.T) / float(sc.shape[1] - 1)
        cr = (rc @ rc.T) / float(rc.shape[1] - 1)
        cr_reg = (1.0 - reg) * cr + reg * (np.trace(cr) / 6.0) * np.eye(6)
        W = res.filters
        np.testing.assert_allclose(W.T @ cr_reg @ W, np.eye(3), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ cs @ W, np.diag(res.eigenvalues), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ res.patterns, np.eye(3), rtol=1e-8, atol=1e-8)

    def test_center_false_recovers_pure_mean_shift(self) -> None:
        rng = np.random.default_rng(21)
        n_ch, n_samples = 6, 3000
        a_shift = np.array([1.0, -0.5, 0.5, -1.0, 0.25, -0.25], dtype=np.float64)
        a_shift /= np.linalg.norm(a_shift)
        ref = rng.normal(scale=0.5, size=(n_ch, n_samples))
        sig = rng.normal(scale=0.5, size=(n_ch, n_samples)) + (4.0 * a_shift)[:, np.newaxis]

        r_centered = ged(sig, ref, center=True, n_surrogates=0, signal_class="generic")
        r_uncentered = ged(sig, ref, center=False, n_surrogates=0, signal_class="generic")
        assert r_centered.eigenvalues[0] < 1.3
        assert r_uncentered.eigenvalues[0] > 30.0
        assert _cosine_sim(r_uncentered.patterns[:, 0], a_shift) > 0.99


        # Uncentered second-moment identity when center=False.
        np.testing.assert_allclose(np.mean(r_uncentered.sources_reference**2, axis=1), np.ones(6), rtol=1e-8)
        np.testing.assert_allclose(np.mean(r_uncentered.sources_signal**2, axis=1), r_uncentered.eigenvalues, rtol=1e-8)


class TestPermutationsRankAndNumericalSafety:
    @pytest.mark.parametrize("center,reg", [(True, 0.0), (True, 0.1), (False, 0.0)])
    def test_permutation_matches_bruteforce_ged(self, center: bool, reg: float) -> None:
        rng = np.random.default_rng(77)
        sig_t = rng.normal(scale=1.0, size=(4, 4, 20))
        ref_t = rng.normal(scale=1.0, size=(5, 4, 15))
        res = ged(sig_t, ref_t, n_components=2, reg=reg, center=center, n_surrogates=12, rng=19, signal_class="generic")
        # Independent brute-force replay using the exact same Generator draw sequence.
        gen = np.random.default_rng(res.seed_entropy)
        pool = [sig_t[i] for i in range(4)] + [ref_t[j] for j in range(5)]
        if center:
            sig_m = np.mean(sig_t, axis=(0, 2), keepdims=True)
            ref_m = np.mean(ref_t, axis=(0, 2), keepdims=True)
            pool = [(sig_t[i] - sig_m[0]) for i in range(4)] + [(ref_t[j] - ref_m[0]) for j in range(5)]
        null_bf = []
        for _ in range(12):
            perm = gen.permutation(9)
            s_cat = np.concatenate([pool[idx] for idx in perm[:4]], axis=1)
            r_cat = np.concatenate([pool[idx] for idx in perm[4:]], axis=1)
            r_p = ged(s_cat, r_cat, n_components=1, reg=reg, center=center, n_surrogates=0, signal_class="generic")
            null_bf.append(float(r_p.eigenvalues[0]))
        null_arr = np.asarray(null_bf)
        np.testing.assert_allclose(res.surrogate_max_eigenvalue_mean, float(np.mean(null_arr)), rtol=1e-10)
        np.testing.assert_allclose(res.surrogate_max_eigenvalue_std, float(np.std(null_arr, ddof=1)), rtol=1e-10)

    def test_permutation_cancellation_regressions(self) -> None:
        # 1) Extreme SNR ratio (1e9 amplitude -> 1e18 variance) with small trial counts.
        rng = np.random.default_rng(55)
        ref_t = rng.normal(scale=1.0, size=(3, 4, 20))
        sig_t = rng.normal(scale=1e9, size=(3, 4, 20))
        res_snr = ged(sig_t, ref_t, center=True, n_surrogates=25, rng=3, signal_class="generic")
        assert res_snr.p_values is not None
        assert np.all(np.isfinite(res_snr.p_values))
        assert np.isfinite(res_snr.surrogate_max_eigenvalue_mean)

        # 2) Large alternating per-trial DC offsets under center=True.
        dc_s = np.array([1e6, -1e6, 1e6, -1e6])[:, np.newaxis, np.newaxis]
        dc_r = np.array([-1e6, 1e6, -1e6, 1e6])[:, np.newaxis, np.newaxis]
        base_s = rng.normal(scale=1.0, size=(4, 4, 25)) + dc_s
        base_r = rng.normal(scale=1.0, size=(4, 4, 25)) + dc_r
        r_dc = ged(base_s, base_r, center=True, n_surrogates=20, rng=9, signal_class="generic")
        assert r_dc.p_values is not None
        assert np.all(np.isfinite(r_dc.p_values))
        assert np.isfinite(r_dc.surrogate_max_eigenvalue_mean)

    def test_3d_permutation_planted_rejection_and_null_calibration(self) -> None:
        rng = np.random.default_rng(101)
        n_ch = 5
        a_true = np.array([1.0, 0.5, -0.5, -1.0, 0.0], dtype=np.float64)
        a_true /= np.linalg.norm(a_true)
        # Unequal trial counts and unequal trial durations!
        ref_t = rng.normal(scale=1.0, size=(16, n_ch, 40))
        sig_t = rng.normal(scale=1.0, size=(12, n_ch, 60)) + (
            rng.normal(scale=2.5, size=(12, 1, 60)) * a_true[np.newaxis, :, np.newaxis]
        )
        r1 = ged(sig_t, ref_t, n_surrogates=99, rng=7, signal_class="generic")
        r2 = ged(sig_t, ref_t, n_surrogates=99, rng=7, signal_class="generic")
        assert r1.p_values is not None
        assert r1.p_values.shape == (n_ch,)
        assert r1.p_values[0] <= 0.02
        assert np.isfinite(r1.surrogate_max_eigenvalue_mean)
        assert np.isfinite(r1.surrogate_max_eigenvalue_std)
        np.testing.assert_array_equal(r1.p_values, r2.p_values)
        assert r1.seed_entropy == r2.seed_entropy
        assert r1.params["surrogate_seed_entropy"] == r1.seed_entropy
        assert r1.params["exchangeability_scheme"] == "trial_label"

        # Multi-seed i.i.d. null check including unequal trial counts/durations.
        fp_count = 0
        for sd in range(10):
            gr = np.random.default_rng(200 + sd)
            ns = gr.normal(scale=1.0, size=(12, n_ch, 60))
            nr = gr.normal(scale=1.0, size=(16, n_ch, 40))
            rn = ged(ns, nr, n_surrogates=49, rng=300 + sd, signal_class="generic")
            assert rn.p_values is not None
            if rn.p_values[0] < 0.05:
                fp_count += 1
        assert fp_count <= 3

        # n_surrogates=1 yields NaN SD.
        null_s = rng.normal(scale=1.0, size=(8, n_ch, 30))
        null_r = rng.normal(scale=1.0, size=(8, n_ch, 30))
        r_one = ged(null_s, null_r, n_surrogates=1, rng=5, signal_class="generic")
        assert r_one.p_values is not None
        assert np.isnan(r_one.surrogate_max_eigenvalue_std)

        # rng=None and rng=Generator both work.
        r_none = ged(null_s, null_r, n_surrogates=5, rng=None, signal_class="generic")
        r_gen = ged(null_s, null_r, n_surrogates=5, rng=np.random.default_rng(42), signal_class="generic")
        assert r_none.p_values is not None and r_gen.p_values is not None

    def test_rank1_noiseless_cs_roundoff_guard(self) -> None:
        rng = np.random.default_rng(33)
        n_ch, n_samples = 6, 1500
        a_true = np.linspace(-1.0, 1.0, n_ch)
        a_true /= np.linalg.norm(a_true)
        sig = np.outer(a_true, rng.normal(size=n_samples))
        ref = rng.normal(size=(n_ch, n_samples))
        res = ged(sig, ref, n_surrogates=0, signal_class="generic")
        assert not res.is_degenerate
        assert _cosine_sim(res.patterns[:, 0], a_true) > 0.9999
        assert res.eigenvalues[1] < 1e-12 * res.eigenvalues[0]
        assert np.all(res.patterns[:, 1:] == 0.0)

    def test_car_duplicate_channels_and_degeneracy(self) -> None:
        sig, ref, a_true = _sim_rank1_contrast(n_ch=8, n_samples=1500, seed=11, amp=3.0)
        sig_car = sig - np.mean(sig, axis=0, keepdims=True)
        ref_car = ref - np.mean(ref, axis=0, keepdims=True)
        r_car = ged(sig_car, ref_car, n_components=8, n_surrogates=0, signal_class="generic")
        assert r_car.effective_rank == 7
        assert r_car.n_components == 7
        np.testing.assert_allclose(np.sum(r_car.patterns, axis=0), np.zeros(7), atol=1e-10)

        sig_dup, ref_dup = sig.copy(), ref.copy()
        sig_dup[-1] = sig_dup[0]
        ref_dup[-1] = ref_dup[0]
        r_dup = ged(sig_dup, ref_dup, n_surrogates=0, signal_class="generic")
        assert r_dup.effective_rank == 7
        assert _cosine_sim(r_dup.patterns[:, 0], np.r_[a_true[:-1], a_true[0]]) > 0.98
        np.testing.assert_allclose(r_dup.patterns[0], r_dup.patterns[-1], rtol=1e-10, atol=1e-10)

        # Zero/constant, nonzero sub-floor (<= 1e-24), dust_floor, and nullspace-only degeneracy.
        for flat in (np.zeros((4, 50)), np.full((4, 50), 0.3)):
            r_flat_s = ged(flat, np.random.default_rng(0).normal(size=(4, 50)), n_surrogates=0, signal_class="generic")
            r_flat_r = ged(np.random.default_rng(0).normal(size=(4, 50)), flat, n_surrogates=0, signal_class="generic")
            assert r_flat_s.is_degenerate is True and r_flat_s.n_components == 0
            assert r_flat_r.is_degenerate is True and r_flat_r.n_components == 0

        # Nonzero sub-floor relative variance (1e-13 amplitude -> 1e-26 variance <= 1e-24).
        g_sub = np.random.default_rng(88).normal(size=(4, 80))
        r_sub_r = ged(g_sub, 1e-13 * g_sub, n_surrogates=0, signal_class="generic")
        r_sub_s = ged(1e-13 * g_sub, g_sub, n_surrogates=0, signal_class="generic")
        assert r_sub_r.is_degenerate is True and r_sub_s.is_degenerate is True

        # Dust-floor (1 + 1e-16 * noise) collapses to degenerate.
        dust = 1.0 + 1e-16 * np.random.default_rng(89).normal(size=(4, 80))
        assert ged(dust, g_sub, n_surrogates=0, signal_class="generic").is_degenerate is True

        # Signal strictly inside C_R nullspace (common mode vs CAR reference) -> degenerate.
        common_sig = np.tile(np.random.default_rng(90).normal(size=(1, 100)), (4, 1))
        car_ref = np.random.default_rng(91).normal(size=(4, 100))
        car_ref -= np.mean(car_ref, axis=0, keepdims=True)
        r_nullsp = ged(common_sig, car_ref, reg=0.0, n_surrogates=0, signal_class="generic")
        assert r_nullsp.is_degenerate is True

        # reg > 0 lifts effective_rank on CAR data.
        r_car_reg = ged(sig_car, ref_car, reg=0.1, n_surrogates=0, signal_class="generic")
        assert r_car_reg.effective_rank == 8
        assert not np.allclose(np.var(r_car_reg.sources_reference, axis=1, ddof=1), np.ones(8), atol=1e-3)
        np.testing.assert_allclose(np.var(r_car_reg.sources_signal, axis=1, ddof=1), r_car_reg.eigenvalues, rtol=1e-8, atol=1e-12)

        # 2-D vs 3-D parity & module attribution check.
        assert ged.__module__ == "jnwb.trajectory"
        assert GEDResult.__module__ == "jnwb.trajectory"
        sig_3d = sig.reshape(8, 2, -1).transpose(1, 0, 2)
        ref_3d = ref.reshape(8, 2, -1).transpose(1, 0, 2)
        r_2d = ged(sig, ref, n_surrogates=0, signal_class="generic")
        r_3d = ged(sig_3d, ref_3d, n_surrogates=0, signal_class="generic")
        np.testing.assert_allclose(r_2d.eigenvalues, r_3d.eigenvalues, rtol=1e-10)
        # Boundary: n_times=1, n_trials=2.
        rb = ged(np.random.default_rng(1).normal(size=(2, 3, 1)), np.random.default_rng(2).normal(size=(2, 3, 1)), n_surrogates=0, signal_class="generic")
        assert rb.sources_signal.shape[0] == 2 and rb.sources_signal.shape[2] == 1

    def test_mixed_huge_dc_constant_channel(self) -> None:
        sig, ref, a_true = _sim_rank1_contrast(n_ch=6, n_samples=1200, seed=9, amp=3.0)
        sig_m, ref_m = sig.copy(), ref.copy()
        sig_m[0] = 1e200
        ref_m[0] = -1e200
        res = ged(sig_m, ref_m, n_surrogates=0, signal_class="generic")
        assert not res.is_degenerate
        assert res.effective_rank == 5
        assert res.patterns[0, 0] == 0.0
        assert res.filters[0, 0] == 0.0
        assert _cosine_sim(res.patterns[1:, 0], a_true[1:]) > 0.98

    @pytest.mark.parametrize("scale", [1e-200, 1e200, 1.5e308, -1.5e308])
    def test_extreme_scale_invariance_without_warnings(self, scale: float) -> None:
        sig, ref, _ = _sim_rank1_contrast(n_ch=5, n_samples=600, seed=5, amp=2.5)
        joint_max = max(float(np.max(np.abs(sig))), float(np.max(np.abs(ref))))
        sig_b = sig / joint_max
        ref_b = ref / joint_max
        ref_res = ged(sig_b, ref_b, n_components=2, n_surrogates=0, signal_class="generic")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            scaled = ged(sig_b * scale, ref_b * scale, n_components=2, n_surrogates=0, signal_class="generic")
        runtime = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert not runtime, f"unexpected RuntimeWarning at scale={scale}: {[str(w.message) for w in runtime]}"

        np.testing.assert_allclose(scaled.eigenvalues, ref_res.eigenvalues, rtol=1e-10, atol=1e-12)
        assert not np.any(np.isnan(scaled.filters))
        assert not np.any(np.isnan(scaled.patterns))
        if abs(scale) in (1e-200, 1e200):
            assert np.all(np.isfinite(scaled.filters))
            assert np.all(np.isfinite(scaled.patterns))
            np.testing.assert_allclose(np.abs(scaled.filters * scale), np.abs(ref_res.filters), rtol=1e-10, atol=1e-12)
            np.testing.assert_allclose(np.abs(scaled.patterns / scale), np.abs(ref_res.patterns), rtol=1e-10, atol=1e-12)

    def test_mapping_access_and_json_roundtrip(self) -> None:
        sig, ref, _ = _sim_rank1_contrast(n_ch=4, n_samples=200, seed=3)
        res = ged(sig, ref, n_components=2, n_surrogates=0, signal_class="generic")
        assert res["n_components"] == 2
        assert "eigenvalues" in res
        assert res.get("missing_field", "fallback") == "fallback"
        with pytest.raises(KeyError):
            _ = res["missing_field"]
        decoded = json.loads(json.dumps(res.to_dict()))
        assert decoded["n_channels"] == 4
        assert decoded["n_components"] == 2
        assert jnwb.ged is ged
        assert jnwb.GEDResult is GEDResult


class TestInvalidInputs:
    def test_invalid_inputs_raise(self) -> None:
        rng = np.random.default_rng(0)
        s = rng.normal(size=(4, 50))
        r = rng.normal(size=(4, 50))
        with pytest.raises(TypeError):
            ged(s, r, signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            ged(s, r, n_surrogates=0, rng=3.14, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="boolean"):
            ged(np.zeros((4, 50), dtype=bool), r, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="boolean"):
            ged([[True, False] * 5, [False, True] * 5], r, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="real numeric"):
            ged(s + 1j * s, r, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="regular"):
            ged(np.ma.array(s), r, n_surrogates=0, signal_class="generic")
        bad = s.copy()
        bad[0, 3] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            ged(bad, r, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="2-D.*3-D"):
            ged(np.zeros(50), np.zeros(50), n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="matching ndim"):
            ged(s, np.zeros((2, 4, 50)), n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="matching n_channels"):
            ged(s, np.zeros((5, 50)), n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="at least 2 channels"):
            ged(np.zeros((1, 50)), np.zeros((1, 50)), n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="at least 2 pooled samples"):
            ged(np.zeros((4, 1)), np.zeros((4, 1)), n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="bool"):
            ged(s, r, center=1, n_surrogates=0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="n_components"):
            ged(s, r, n_components=5, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="n_components"):
            ged(s, r, n_components=2.0, n_surrogates=0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="rank_tol"):
            ged(s, r, rank_tol=0.0, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="reg"):
            ged(s, r, reg=-0.1, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="n_surrogates"):
            ged(s, r, n_surrogates=-1, signal_class="generic")
        with pytest.raises(ValueError, match="3-D"):
            ged(s, r, n_surrogates=5, signal_class="generic")
        with pytest.raises(ValueError, match="at least 2 trials"):
            ged(np.zeros((1, 4, 50)), np.zeros((2, 4, 50)), n_surrogates=5, signal_class="generic")
        with pytest.raises(ValueError):
            ged(s, r, n_surrogates=0, signal_class="not_a_class")
        with pytest.raises(ValueError, match="bool"):
            ged(s, r, center=np.bool_(True), n_surrogates=0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="n_components"):
            ged(s, r, n_components=True, n_surrogates=0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="n_surrogates"):
            ged(s, r, n_surrogates=True, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="reg"):
            ged(s, r, reg=1.5, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="rank_tol"):
            ged(s, r, rank_tol=1.0, n_surrogates=0, signal_class="generic")
        bad_ref = r.copy()
        bad_ref[0, 1] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            ged(s, bad_ref, n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="2-D.*3-D"):
            ged(np.zeros((2, 2, 2, 2)), np.zeros((2, 2, 2, 2)), n_surrogates=0, signal_class="generic")
        with pytest.warns(FutureWarning, match="signal_class"):
            ged(s, r, n_surrogates=0)
