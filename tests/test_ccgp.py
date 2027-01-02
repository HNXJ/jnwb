"""Tests for jnwb.ccgp and CCGPResult (Bernardi et al., 2020)."""

from __future__ import annotations

import json
import warnings

import numpy as np
import pytest

import jnwb
from jnwb import CCGPResult, ccgp


def _sim_2x2_geometry(
    mode: str,
    n_per_cond: int = 20,
    n_features: int = 12,
    sep: float = 3.0,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    conds = np.repeat(["A0", "A1", "B0", "B1"], n_per_cond)
    dich = np.repeat([0, 0, 1, 1], n_per_cond)
    X = rng.normal(scale=0.6, size=(4 * n_per_cond, n_features))

    if mode == "abstract":
        # Factorized geometry: dichotomy distributed across features 0..5, orthogonal
        # context across features 6..7 so oblique diagonal splits still generalize cleanly.
        means = {
            "A0": np.array([-sep] * 6 + [-0.6 * sep, -0.6 * sep]),
            "A1": np.array([-sep] * 6 + [0.6 * sep, 0.6 * sep]),
            "B0": np.array([sep] * 6 + [-0.6 * sep, -0.6 * sep]),
            "B1": np.array([sep] * 6 + [0.6 * sep, 0.6 * sep]),
        }
        for c, vec in means.items():
            X[conds == c, : vec.size] += vec
    elif mode == "xor":
        # Pure XOR: dichotomy separates along axis 0 only in context 0 and reverses in context 1.
        means = {
            "A0": np.array([-sep, -sep]),
            "A1": np.array([sep, sep]),
            "B0": np.array([sep, -sep]),
            "B1": np.array([-sep, sep]),
        }
        for c, vec in means.items():
            X[conds == c, :2] += vec
    else:
        raise ValueError(mode)
    return X, dich, conds


class TestAbstractionGeometryOracles:
    def test_abstract_factorized_2x2_geometry_rejects_geometric_null(self) -> None:
        X, dich, conds = _sim_2x2_geometry("abstract", n_per_cond=20, n_features=12, sep=3.0, seed=42)
        res = ccgp(X, dich, conds, null_method="geometric", n_surrogates=99, rng=7, signal_class="generic")

        assert isinstance(res, CCGPResult)
        assert not res.is_degenerate
        assert res.parallelism_exact is True
        assert res.n_conditions_side0 == 2
        assert res.n_conditions_side1 == 2
        assert res.n_splits == 4
        assert res.split_accuracies.shape == (2, 2)
        assert res.ccgp_score > 0.90
        assert res.parallelism_score > 0.85
        assert res.full_decoding_accuracy > 0.95
        assert res.p_ccgp is not None and res.p_ccgp <= 0.02
        assert res.p_parallelism is not None and res.p_parallelism <= 0.02
        assert np.isfinite(res.surrogate_ccgp_mean) and np.isfinite(res.surrogate_ccgp_std)
        assert np.isfinite(res.surrogate_parallelism_mean) and np.isfinite(res.surrogate_parallelism_std)
        assert res.params["null_method"] == "geometric"
        assert res.params["surrogate_seed_entropy"] == res.seed_entropy

    def test_analytical_rectangle_square_and_per_feature_scale_invariance(self) -> None:
        # 1) 2-D rectangle (standardize=False): strong cross-condition generalization.
        rng = np.random.default_rng(61)
        conds = np.repeat(["A0", "A1", "B0", "B1"], 10)
        dich = np.repeat([0, 0, 1, 1], 10)
        rect_means = {"A0": [-3.0, -1.0], "A1": [-3.0, 1.0], "B0": [3.0, -1.0], "B1": [3.0, 1.0]}
        X_rect = np.vstack([np.asarray(rect_means[c]) + rng.normal(scale=0.1, size=2) for c in conds])
        r_rect = ccgp(X_rect, dich, conds, null_method="geometric", n_surrogates=0, standardize=False, signal_class="generic")
        assert r_rect.ccgp_score > 0.99
        assert r_rect.parallelism_score > 0.98

        # 2) Exact noiseless 2-D square (standardize=False): diagonal splits sit exactly on the
        #    decision boundary (score == 0.0 -> tie score 0.5), giving mean CCGP == 0.75, PS == 1.0.
        sq_means = {"A0": [-3.0, -3.0], "A1": [-3.0, 3.0], "B0": [3.0, -3.0], "B1": [3.0, 3.0]}
        X_sq = np.vstack([np.asarray(sq_means[c]) for c in conds])
        r_sq = ccgp(X_sq, dich, conds, null_method="geometric", n_surrogates=0, standardize=False, signal_class="generic")
        np.testing.assert_allclose(r_sq.split_accuracies, np.array([[1.0, 0.5], [0.5, 1.0]]), atol=1e-12)
        np.testing.assert_allclose(r_sq.ccgp_score, 0.75, atol=1e-12)
        np.testing.assert_allclose(r_sq.parallelism_score, 1.0, atol=1e-12)

        # 3) Per-feature scale invariance under standardize=True across 400 decades (1e200 vs 1e-200).
        X_ab, d_ab, c_ab = _sim_2x2_geometry("abstract", n_per_cond=12, n_features=10, sep=2.5, seed=62)
        X_skew = X_ab.copy()
        X_skew[:, 0] *= 1e200
        X_skew[:, 1] *= 1e-200
        r_base = ccgp(X_ab, d_ab, c_ab, null_method="geometric", n_surrogates=29, rng=5, standardize=True, signal_class="generic")
        r_skew = ccgp(X_skew, d_ab, c_ab, null_method="geometric", n_surrogates=29, rng=5, standardize=True, signal_class="generic")
        np.testing.assert_allclose(r_skew.ccgp_score, r_base.ccgp_score, rtol=1e-10)
        np.testing.assert_allclose(r_skew.parallelism_score, r_base.parallelism_score, rtol=1e-10)
        assert r_skew.p_ccgp == r_base.p_ccgp
        assert r_skew.p_parallelism == r_base.p_parallelism

    def test_sparse_signal_geometric_null_and_numerical_stability(self) -> None:
        # Sparse signal (1 clean feature + 19 pure noise features, n_train > P): without fixing
        # re-standardization, geometric null would inflate centroid variance on feature 0!
        rng = np.random.default_rng(71)
        conds = np.repeat(["A0", "A1", "B0", "B1"], 20)
        dich = np.repeat([0, 0, 1, 1], 20)
        X_sp = rng.normal(scale=1.0, size=(80, 20))
        X_sp[:, 0] = np.repeat([-2.0, -2.0, 2.0, 2.0], 20) + rng.normal(scale=0.01, size=80)
        r_sp = ccgp(X_sp, dich, conds, null_method="geometric", n_surrogates=49, rng=7, standardize=True, signal_class="generic")
        assert r_sp.ccgp_score > 0.90
        assert r_sp.p_ccgp is not None and r_sp.p_ccgp <= 0.04

        # Training-fold 1-ULP dust feature guard under standardize=True.
        c_d = np.repeat(["A0", "A1", "B0", "B1"], 6)
        d_d = np.repeat([0, 0, 1, 1], 6)
        X_dust = rng.normal(scale=1.0, size=(24, 6))
        X_dust[:, 0] = 1.0
        X_dust[c_d == "A0", 0] = 1.0 + 1e-16
        r_dust = ccgp(X_dust, d_d, c_d, null_method="trial_label", n_surrogates=0, standardize=True, signal_class="generic")
        assert np.isfinite(r_dust.ccgp_score)

        # Tiny s[0] ~ 1e-165 and huge finite ridge=1e308 under standardize=False (no NaN / RuntimeWarning).
        X_tiny = np.zeros((16, 2), dtype=np.float64)
        c4 = np.repeat(["A0", "A1", "B0", "B1"], 4)
        d4 = np.repeat([0, 0, 1, 1], 4)
        X_tiny[c4 == "A0", 0] = 1.0
        X_tiny[c4 == "B0", 1] = 1e-165
        X_tiny[c4 == "B1", 1] = -1e-165
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            r_tiny = ccgp(X_tiny, d4, c4, null_method="trial_label", n_surrogates=0, standardize=False, signal_class="generic")
            r_big = ccgp(rng.normal(size=(16, 4)), d4, c4, null_method="trial_label", n_surrogates=0, ridge=1e308, standardize=False, signal_class="generic")
        assert not [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert np.isfinite(r_tiny.ccgp_score) and np.isfinite(r_big.ccgp_score)

    def test_xor_nonlinear_2x2_dissociation(self) -> None:
        X, dich, conds = _sim_2x2_geometry("xor", n_per_cond=20, n_features=12, sep=3.0, seed=19)
        res = ccgp(X, dich, conds, null_method="geometric", n_surrogates=99, rng=11, signal_class="generic")

        # High nonlinear/context-specific separability? Note linear full_decoding of XOR is ~0.5 on 2-D,
        # while with orthogonal 4-simplex embedding in 4-D, linear full decoding > 0.95 AND CCGP stays low!
        rng = np.random.default_rng(29)
        conds4 = np.repeat(["A0", "A1", "B0", "B1"], 20)
        dich4 = np.repeat([0, 0, 1, 1], 20)
        X4 = rng.normal(scale=0.35, size=(80, 8))
        # Orthogonal condition centroids (unstructured simplex): linearly separable in-distribution,
        # but cross-condition generalization fails (~0.0–0.5) and PS is negative (~-1/3).
        for idx, c in enumerate(["A0", "A1", "B0", "B1"]):
            X4[conds4 == c, idx] += 3.0
        r_ortho = ccgp(X4, dich4, conds4, null_method="geometric", n_surrogates=99, rng=17, signal_class="generic")
        assert r_ortho.full_decoding_accuracy > 0.95
        assert r_ortho.ccgp_score < 0.65
        assert r_ortho.parallelism_score < 0.1
        assert r_ortho.p_ccgp is not None and r_ortho.p_ccgp > 0.05
        assert r_ortho.p_parallelism is not None and r_ortho.p_parallelism > 0.05

        assert res.ccgp_score < 0.25
        assert res.parallelism_score < 0.0
        assert res.p_ccgp is not None and res.p_ccgp > 0.05
        assert res.p_parallelism is not None and res.p_parallelism > 0.05

    def test_exact_ps_boundaries_min_trials_and_1d_feature(self) -> None:
        rng = np.random.default_rng(73)
        # m0 == m1 == 3 (3! = 6 permutations, exact PS)
        c3 = np.repeat(["A0", "A1", "A2", "B0", "B1", "B2"], 5)
        d3 = np.repeat([0, 1], 15)
        X3 = rng.normal(scale=0.3, size=(30, 6))
        X3[:, 0] += np.where(d3 == 0, -2.5, 2.5)
        r3 = ccgp(X3, d3, c3, null_method="geometric", n_surrogates=19, rng=3, standardize=False, signal_class="generic")
        assert r3.parallelism_exact is True and r3.parallelism_score > 0.90
        assert r3.n_splits == 9 and r3.p_parallelism is not None

        # m0 == m1 == 7 (> 6 -> NaN PS, parallelism_exact=False)
        c7 = np.repeat([f"A{i}" for i in range(7)] + [f"B{i}" for i in range(7)], 2)
        d7 = np.repeat([0, 1], 14)
        X7 = rng.normal(size=(28, 4))
        r7 = ccgp(X7, d7, c7, null_method="geometric", n_surrogates=0, signal_class="generic")
        assert r7.parallelism_exact is False and np.isnan(r7.parallelism_score)
        assert r7.p_ccgp is None and r7.p_parallelism is None
        assert np.isnan(r7.surrogate_ccgp_mean)

        # min_c == 1 -> full_decoding_accuracy is NaN; n_features == 1 noiseless under "geometric"
        c1 = np.array(["A0", "A1", "B0", "B1"])
        d1 = np.array([0, 0, 1, 1])
        X1 = np.array([[-2.0], [-2.0], [2.0], [2.0]])
        r1 = ccgp(X1, d1, c1, null_method="geometric", n_surrogates=25, rng=1, signal_class="generic")
        assert np.isnan(r1.full_decoding_accuracy)
        assert r1.parallelism_exact is True
        assert r1.p_parallelism is not None and np.isfinite(r1.p_parallelism)

        # Exact zero-norm centroid differences in PS -> 0.0 cosine cleanly (no NaN)
        X_zero = np.zeros((16, 4))
        c4 = np.repeat(["A0", "A1", "B0", "B1"], 4)
        d4 = np.repeat([0, 0, 1, 1], 4)
        X_zero[:, 0] = np.tile([1.0, -1.0, 1.0, -1.0], 4)
        rz = ccgp(X_zero, d4, c4, null_method="trial_label", n_surrogates=0, signal_class="generic")
        assert rz.parallelism_exact is True and rz.parallelism_score == 0.0

    def test_unbalanced_trial_counts_and_unequal_dichotomy_sizes(self) -> None:
        rng = np.random.default_rng(51)
        # Unequal condition counts: m0=3, m1=2 -> 6 splits, PS unavailable.
        counts = {"A0": 15, "A1": 5, "A2": 10, "B0": 20, "B1": 6}
        conds = np.concatenate([np.repeat(k, v) for k, v in counts.items()])
        dich = np.asarray([0 if k.startswith("A") else 1 for k in conds])
        X = rng.normal(scale=0.5, size=(conds.size, 8))
        X[dich == 0, 0] -= 3.0
        X[dich == 1, 0] += 3.0

        res = ccgp(X, dich, conds, null_method="trial_label", n_surrogates=49, rng=3, signal_class="generic")
        assert res.n_conditions_side0 == 3
        assert res.n_conditions_side1 == 2
        assert res.n_splits == 6
        assert res.split_accuracies.shape == (3, 2)
        assert res.parallelism_exact is False
        assert np.isnan(res.parallelism_score)
        assert res.p_parallelism is None
        assert res.ccgp_score > 0.98
        assert res.p_ccgp is not None and res.p_ccgp <= 0.04


class TestNullsDegeneracyAndSafety:
    def test_trial_label_null_calibration_reproducibility_and_single_draw(self) -> None:
        rng = np.random.default_rng(101)
        X = rng.normal(size=(40, 6))
        conds = np.repeat(["A0", "A1", "B0", "B1"], 10)
        dich = np.repeat([0, 0, 1, 1], 10)
        r1 = ccgp(X, dich, conds, null_method="trial_label", n_surrogates=49, rng=13, signal_class="generic")
        r2 = ccgp(X, dich, conds, null_method="trial_label", n_surrogates=49, rng=13, signal_class="generic")
        assert r1.p_ccgp == r2.p_ccgp
        assert r1.p_parallelism == r2.p_parallelism
        assert r1.seed_entropy == r2.seed_entropy
        assert r1.p_ccgp is not None and r1.p_parallelism is not None

        # Multi-seed i.i.d. null false-positive rate check.
        fp_ccgp = 0
        fp_ps = 0
        for sd in range(10):
            gr = np.random.default_rng(500 + sd)
            xn = gr.normal(size=(32, 6))
            rn = ccgp(xn, np.repeat([0, 0, 1, 1], 8), np.repeat(["A0", "A1", "B0", "B1"], 8),
                      null_method="trial_label", n_surrogates=39, rng=600 + sd, signal_class="generic")
            assert rn.p_ccgp is not None and rn.p_parallelism is not None
            if rn.p_ccgp < 0.05:
                fp_ccgp += 1
            if rn.p_parallelism < 0.05:
                fp_ps += 1
        assert fp_ccgp <= 3 and fp_ps <= 3

        r_one = ccgp(X, dich, conds, null_method="trial_label", n_surrogates=1, rng=5, signal_class="generic")
        assert np.isnan(r_one.surrogate_ccgp_std)
        assert np.isnan(r_one.surrogate_parallelism_std)

    def test_degenerate_constant_mixed_scale_and_extreme_scales(self) -> None:
        conds = np.repeat(["A0", "A1", "B0", "B1"], 8)
        dich = np.repeat([0, 0, 1, 1], 8)
        for flat in (np.zeros((32, 4)), np.full((32, 4), 0.3)):
            rf = ccgp(flat, dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
            assert rf.is_degenerate is True
            assert np.isnan(rf.ccgp_score)
            assert np.isnan(rf.parallelism_score)

        X, dich2, conds2 = _sim_2x2_geometry("abstract", n_per_cond=10, n_features=10, sep=3.0, seed=9)
        X_mix = X.copy()
        X_mix[:, -1] = 1e200
        rm = ccgp(X_mix, dich2, conds2, null_method="geometric", n_surrogates=0, signal_class="generic")
        assert not rm.is_degenerate
        assert rm.ccgp_score > 0.90

        base = X / np.max(np.abs(X))
        ref = ccgp(base, dich2, conds2, null_method="geometric", n_surrogates=0, signal_class="generic")
        for scale in (1e-200, 1e200, 1.5e308, -1.5e308):
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                rs = ccgp(base * scale, dich2, conds2, null_method="geometric", n_surrogates=0, signal_class="generic")
            runtime = [w for w in caught if issubclass(w.category, RuntimeWarning)]
            assert not runtime, f"unexpected RuntimeWarning at scale={scale}: {[str(w.message) for w in runtime]}"
            np.testing.assert_allclose(rs.ccgp_score, ref.ccgp_score, rtol=1e-10)
            np.testing.assert_allclose(rs.parallelism_score, ref.parallelism_score, rtol=1e-10)

    def test_exports_mapping_access_and_json_roundtrip(self) -> None:
        assert jnwb.ccgp is ccgp
        assert jnwb.CCGPResult is CCGPResult
        assert ccgp.__module__ == "jnwb.decoding"
        assert CCGPResult.__module__ == "jnwb.decoding"
        X, dich, conds = _sim_2x2_geometry("abstract", n_per_cond=6, n_features=8, sep=2.5, seed=3)
        res = ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        assert res["n_splits"] == 4
        assert "ccgp_score" in res
        assert res.get("missing", "fb") == "fb"
        with pytest.raises(KeyError):
            _ = res["missing"]
        decoded = json.loads(json.dumps(res.to_dict()))
        assert decoded["n_trials"] == 24


class TestInvalidInputs:
    def test_invalid_inputs_raise(self) -> None:
        rng = np.random.default_rng(0)
        X = rng.normal(size=(16, 4))
        dich = np.repeat([0, 1], 8)
        conds = np.repeat(["A0", "A1", "B0", "B1"], 4)

        with pytest.raises(TypeError):
            ccgp(X, dich, conds, n_surrogates=0, signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            ccgp(X, dich, conds, null_method="trial_label", signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, rng=1.5, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="boolean"):
            ccgp(np.zeros((16, 4), dtype=bool), dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="real numeric"):
            ccgp(X + 1j * X, dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="regular"):
            ccgp(np.ma.array(X), dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        bad = X.copy()
        bad[0, 0] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            ccgp(bad, dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="2-D"):
            ccgp(np.zeros(16), dich, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="exactly 2"):
            ccgp(X, np.zeros(16), conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        conflict = conds.copy()
        conflict[0] = "B0"
        with pytest.raises(ValueError, match="spans both"):
            ccgp(X, dich, conflict, null_method="trial_label", n_surrogates=0, signal_class="generic")
        one_side = np.repeat(["A0", "A0", "B0", "B1"], 4)
        with pytest.raises(ValueError, match="at least 2 unique conditions"):
            ccgp(X, dich, one_side, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="null_method"):
            ccgp(X, dich, conds, null_method="invalid", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="n_surrogates"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=-1, signal_class="generic")
        with pytest.raises(ValueError, match="ridge"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, ridge=0.0, signal_class="generic")
        with pytest.raises(ValueError, match="bool"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, standardize=1, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="non-finite"):
            ccgp(X, [complex(float("nan"), 0.0)] * 16, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="None or bytes"):
            ccgp(X, [None] * 16, conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="unhashable"):
            ccgp(X, [{"k": i} for i in range(16)], conds, null_method="trial_label", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError, match="bool"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, standardize=np.bool_(True), signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="n_surrogates"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=True, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="ridge"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, ridge=float("nan"), signal_class="generic")
        with pytest.raises(ValueError):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0, signal_class="not_a_class")
        with pytest.warns(FutureWarning, match="signal_class"):
            ccgp(X, dich, conds, null_method="trial_label", n_surrogates=0)
