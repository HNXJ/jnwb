"""Tests for :func:`jnwb.multiset_cca` (Kettenring 1971; Vinod 1976; Hardoon 2004)."""

from __future__ import annotations

import json

import numpy as np
import pytest

import jnwb
from jnwb import MultisetCCAResult, canonical_correlation, multiset_cca


class TestMCCAMath:
    def test_m2_equivalence_and_exact_maxvar_normal_equations(self) -> None:
        rng = np.random.default_rng(10)
        n = 120
        z = rng.normal(size=(n, 2))
        x = z @ rng.normal(size=(2, 5)) + 0.3 * rng.normal(size=(n, 5))
        y = z @ rng.normal(size=(2, 4)) + 0.3 * rng.normal(size=(n, 4))

        r_cca = canonical_correlation(
            x, y, n_components=2, ridge_x=0.0, ridge_y=0.0, n_folds=5,
            n_surrogates=0, rng=7, signal_class="generic",
        )
        r_mcca = multiset_cca(
            [x, y], n_components=2, ridge=0.0, n_folds=5,
            n_surrogates=0, rng=7, signal_class="generic",
        )
        assert isinstance(r_mcca, MultisetCCAResult)
        assert not r_mcca.is_degenerate
        np.testing.assert_allclose(
            r_mcca.normalized_shared_variance, r_cca.regularized_correlations, atol=1e-10
        )
        np.testing.assert_allclose(
            r_mcca.train_correlations, r_cca.train_correlations, atol=1e-10
        )
        np.testing.assert_allclose(
            r_mcca.cv_correlations, r_cca.cv_correlations, atol=1e-10
        )

        # Verify exact regularized MAXVAR normal equations on M=3, ridge=0.1.
        w_view = z @ rng.normal(size=(2, 3)) + 0.4 * rng.normal(size=(n, 3))
        alpha = 0.1
        views = [x, y, w_view]
        r_reg = multiset_cca(
            views, n_components=2, ridge=alpha, n_folds=5,
            n_surrogates=0, rng=7, signal_class="generic",
        )
        G = r_reg.group_scores
        np.testing.assert_allclose(G.T @ G, np.eye(2), atol=1e-12)
        q_sum = np.zeros((n, n), dtype=np.float64)
        for m, vm in enumerate(views):
            xm = (vm - vm.mean(axis=0, keepdims=True)) / r_reg.diagnostics["view_abs_max"][m]
            lam = alpha * float(np.sum(xm * xm)) / float(xm.shape[1])
            lhs = (xm.T @ xm + lam * np.eye(xm.shape[1])) @ r_reg.view_weights[m]
            rhs = xm.T @ G
            np.testing.assert_allclose(lhs, rhs, atol=1e-11)
            q_sum += xm @ np.linalg.solve(xm.T @ xm + lam * np.eye(xm.shape[1]), xm.T)
        np.testing.assert_allclose(
            q_sum @ G, G * r_reg.eigenvalues[None, :], atol=1e-11
        )

    def test_phantom_component_suppression_duplicate_and_partial_rank(self) -> None:
        rng = np.random.default_rng(15)
        n = 60
        z = rng.normal(size=(n, 1))
        w = rng.normal(size=(n, 1))
        # (a) Duplicate rank-1 views: component 1 does not exist (both ridge=0 and ridge=0.1).
        x_r1 = z @ np.array([[1.0, 2.0, 3.0]])
        for alpha in (0.0, 0.1):
            res_dup = multiset_cca(
                [x_r1, x_r1, x_r1], n_components=2, ridge=alpha, n_folds=4,
                n_surrogates=0, rng=3, signal_class="generic",
            )
            assert np.isnan(res_dup.eigenvalues[1])
            assert np.isnan(res_dup.train_correlations[1])
            assert np.isnan(res_dup.cv_correlations[1])
            assert np.all(np.isnan(res_dup.view_loadings[0][:, 1]))

        # (b) Partial-rank subset: v0, v1 rank 2; v2 rank 1 (only z). Mode 1 must leave v2 NaN.
        v0 = np.hstack([z, w, z + w])
        v1 = np.hstack([z, w, z - w])
        v2 = np.hstack([z, 2.0 * z, -z])
        res_pr = multiset_cca(
            [v0, v1, v2], n_components=2, ridge=0.0, n_folds=4,
            n_surrogates=0, rng=3, signal_class="generic",
        )
        assert res_pr.train_pairwise_correlations[1, 0, 1] > 0.99
        assert np.isnan(res_pr.train_pairwise_correlations[1, 0, 2])
        assert np.isnan(res_pr.train_pairwise_correlations[1, 1, 2])
        assert np.isnan(res_pr.train_pairwise_correlations[1, 2, 2])

    def test_m3_and_m4_planted_shared_latent_and_loadings(self) -> None:
        rng = np.random.default_rng(21)
        n = 150
        z = rng.normal(size=(n, 2))
        mats = [rng.normal(size=(2, p)) for p in (6, 5, 7, 4)]
        views = [z @ a + 0.1 * rng.normal(size=(n, a.shape[1])) for a in mats]
        res3 = multiset_cca(
            views[:3], n_components=2, ridge=0.05, n_folds=5,
            n_surrogates=39, surrogate_method="row_shuffle", rng=3,
            signal_class=("lfp", "lfp", "lfp"),
        )
        assert res3.eigenvalues[0] > 2.7
        assert res3.normalized_shared_variance[0] > 0.85
        assert np.all(res3.cv_correlations > 0.90)
        assert res3.p_global == pytest.approx(1.0 / 40.0)
        assert np.all(res3.q_values <= 0.05)
        for m, basis in enumerate(res3.view_bases):
            assert basis.shape[1] == 2
            np.testing.assert_allclose(basis.T @ basis, np.eye(2), atol=1e-12)
            # Verify view_loadings matches direct feature-to-group_scores Pearson corr.
            xm = views[m] - views[m].mean(axis=0, keepdims=True)
            G = res3.group_scores - res3.group_scores.mean(axis=0, keepdims=True)
            xm_u = xm / np.linalg.norm(xm, axis=0, keepdims=True)
            g_u = G / np.linalg.norm(G, axis=0, keepdims=True)
            np.testing.assert_allclose(res3.view_loadings[m], xm_u.T @ g_u, atol=1e-12)
            # Check view_scores equals preprocessed view @ view_weights.
            xp = xm / res3.diagnostics["view_abs_max"][m]
            np.testing.assert_allclose(
                res3.view_scores[m], xp @ res3.view_weights[m], atol=1e-12
            )
        decoded = json.loads(json.dumps(res3.to_dict(), allow_nan=False))
        assert decoded["n_views"] == 3
        assert res3["n_obs"] == n
        assert res3.get("missing", "ok") == "ok"
        assert "cv_correlations" in res3

        res4 = multiset_cca(
            views, n_components=2, ridge=0.05, n_folds=5,
            n_surrogates=0, rng=3, signal_class="lfp",
        )
        assert res4.eigenvalues[0] > 3.6
        assert np.all(res4.cv_correlations > 0.90)

    def test_subset_coupling_pairwise_matrix_and_ordering(self) -> None:
        rng = np.random.default_rng(32)
        n = 150
        z = rng.normal(size=(n, 1))
        v0 = z @ rng.normal(size=(1, 4)) + 0.15 * rng.normal(size=(n, 4))
        v1 = z @ rng.normal(size=(1, 4)) + 0.15 * rng.normal(size=(n, 4))
        v2 = rng.normal(size=(n, 4))
        res = multiset_cca(
            [v0, v1, v2], n_components=1, ridge=0.05, n_folds=5,
            n_surrogates=19, surrogate_method="row_shuffle", rng=9, signal_class="generic",
        )
        pw = res.cv_pairwise_correlations[0]
        np.testing.assert_allclose(pw, pw.T, atol=1e-12)
        np.testing.assert_allclose(np.diag(pw), 1.0, atol=1e-12)
        assert pw[0, 1] > 0.90
        assert abs(pw[0, 2]) < 0.25
        assert abs(pw[1, 2]) < 0.25
        assert res.p_global == pytest.approx(1.0 / 20.0)

        # Permuted order [v2, v0, v1] (independent view 0) also rejects cleanly.
        res_perm = multiset_cca(
            [v2, v0, v1], n_components=1, ridge=0.05, n_folds=5,
            n_surrogates=19, surrogate_method="row_shuffle", rng=9, signal_class="generic",
        )
        assert res_perm.cv_pairwise_correlations[0, 1, 2] > 0.90
        assert abs(res_perm.cv_pairwise_correlations[0, 0, 1]) < 0.25
        assert res_perm.p_global == pytest.approx(1.0 / 20.0)

    def test_null_fpr_calibration_both_methods_and_ar1(self) -> None:
        rng = np.random.default_rng(43)
        for method in ("row_shuffle", "circular_shift"):
            reject = 0
            n_rep = 30
            for rep in range(n_rep):
                views = [rng.normal(size=(60, 3)) for _ in range(3)]
                res = multiset_cca(
                    views, n_components=2, ridge=0.1, n_folds=3,
                    n_surrogates=29, surrogate_method=method, rng=100 + rep,
                    signal_class="generic",
                )
                if res.p_global is not None and res.p_global <= 0.10:
                    reject += 1
            assert reject <= 8, f"{method}: {reject}/{n_rep} rejected at alpha=0.10"

        # Autocorrelated AR(1) null with circular_shift stays well-calibrated.
        ar_rej = 0
        for rep in range(20):
            views = []
            for _ in range(3):
                e = rng.normal(size=(120, 2))
                x = np.zeros_like(e)
                for t in range(1, e.shape[0]):
                    x[t] = 0.7 * x[t - 1] + e[t]
                views.append(x)
            res = multiset_cca(
                views, n_components=1, ridge=0.2, n_folds=4,
                n_surrogates=29, surrogate_method="circular_shift", rng=500 + rep,
                signal_class="lfp",
            )
            if res.p_global is not None and res.p_global <= 0.10:
                ar_rej += 1
        assert ar_rej <= 6, f"AR(1) circular_shift: {ar_rej}/20 rejected at alpha=0.10"

    def test_grouped_cv_n_groups_zero_surr_and_auto_ridge_and_p_gt_n(self) -> None:
        rng = np.random.default_rng(54)
        n_groups = 12
        g_size = 5
        groups = np.repeat(np.arange(n_groups), g_size)
        z = rng.normal(size=(n_groups * g_size, 1))
        views = [
            z @ rng.normal(size=(1, 4)) + 0.3 * rng.normal(size=(n_groups * g_size, 4))
            for _ in range(3)
        ]
        r0 = multiset_cca(
            views, n_components=1, ridge=None, ridge_grid=(0.01, 0.1, 1.0),
            n_folds=4, groups=groups, standardize=True, n_surrogates=0,
            rng=77, signal_class="generic",
        )
        assert r0.diagnostics["grouped"] is True
        assert r0.diagnostics["n_groups"] == n_groups
        assert r0.diagnostics["inner_cv_fallback_folds"] == 0

        r1 = multiset_cca(
            views, n_components=1, ridge=None, ridge_grid=(0.01, 0.1, 1.0),
            n_folds=4, groups=groups, standardize=True, n_surrogates=15,
            surrogate_method="row_shuffle", rng=77, signal_class="generic",
        )
        r2 = multiset_cca(
            views, n_components=1, ridge=None, ridge_grid=(0.01, 0.1, 1.0),
            n_folds=4, groups=groups, standardize=True, n_surrogates=15,
            surrogate_method="row_shuffle", rng=r1.seed_entropy, signal_class="generic",
        )
        np.testing.assert_array_equal(r1.p_values, r2.p_values)
        assert r1.params["ridge_mode"] == "inner_cv"

        # High-dimensional p > n regime works cleanly with relative ridge.
        z_hi = rng.normal(size=(36, 1))
        views_hi = [
            z_hi @ rng.normal(size=(1, 60)) + 0.3 * rng.normal(size=(36, 60))
            for _ in range(3)
        ]
        r_hi = multiset_cca(
            views_hi, n_components=2, ridge=None, ridge_grid=(0.1, 1.0, 10.0),
            n_folds=3, n_surrogates=0, rng=9, signal_class="spikes",
        )
        assert not r_hi.is_degenerate
        assert r_hi.cv_correlations[0] > 0.7

        # Inner-CV fallback when n_groups == 2 (each outer train has 1 group -> no inner split).
        g_two = np.repeat([0, 1], 10)
        r_fb = multiset_cca(
            [v[:20] for v in views], n_components=1, ridge=None,
            ridge_grid=(0.0, 0.1, 1.0), n_folds=2, groups=g_two,
            n_surrogates=0, rng=1, signal_class="generic",
        )
        assert r_fb.diagnostics["inner_cv_fallback_folds"] == 2
        assert np.all(r_fb.ridge_selected_per_fold > 0.0)

    def test_extreme_scale_dc_offset_and_degenerate_views(self) -> None:
        rng = np.random.default_rng(65)
        n = 80
        z = rng.normal(size=(n, 1))
        base = [z @ rng.normal(size=(1, 3)) + 0.2 * rng.normal(size=(n, 3)) for _ in range(3)]
        r1 = multiset_cca(
            base, n_components=1, ridge=0.1, n_folds=4,
            n_surrogates=0, rng=5, signal_class="lfp",
        )
        r_asym = multiset_cca(
            [base[0] * 1e100, base[1] * 1e-100, base[2]], n_components=1, ridge=0.1,
            n_folds=4, n_surrogates=0, rng=5, signal_class="lfp",
        )
        np.testing.assert_allclose(r_asym.cv_correlations, r1.cv_correlations, rtol=1e-10)
        np.testing.assert_allclose(r_asym.eigenvalues, r1.eigenvalues, rtol=1e-10)

        # Constant 0.3 column inside an active view is zeroed cleanly.
        v0_c = base[0].copy()
        v0_c[:, 1] = 0.3
        r_col_c = multiset_cca(
            [v0_c, base[1], base[2]], n_components=1, ridge=0.1, n_folds=4,
            standardize=True, n_surrogates=0, rng=5, signal_class="lfp",
        )
        assert not r_col_c.is_degenerate
        assert r_col_c.view_weights[0][1, 0] == 0.0

        # Huge DC offset (1e12 + 10 * signal, above 1e-12 relative floor) matches unshifted.
        r_dc = multiset_cca(
            [1e12 + 10.0 * v for v in base], n_components=1, ridge=0.1, n_folds=4,
            n_surrogates=0, rng=5, signal_class="lfp",
        )
        np.testing.assert_allclose(r_dc.cv_correlations, r1.cv_correlations, atol=1e-3)

        # Overflow-safe ±1.5e308 matches unscaled.
        r_huge = multiset_cca(
            [(v / np.max(np.abs(v))) * 1.5e308 for v in base], n_components=1, ridge=0.1,
            n_folds=4, n_surrogates=0, rng=5, signal_class="generic",
        )
        np.testing.assert_allclose(r_huge.cv_correlations, r1.cv_correlations, rtol=1e-10)

        # 1 constant 0.3 view + 2 active views remains valid with zero weight and NaN diag.
        flat = np.full((n, 3), 0.3, dtype=np.float64)
        r_one_flat = multiset_cca(
            [base[0], base[1], flat], n_components=1, ridge=0.1, n_folds=4,
            n_surrogates=0, rng=5, signal_class="lfp",
        )
        assert not r_one_flat.is_degenerate
        assert r_one_flat.diagnostics["n_active_views"] == 2
        assert np.all(r_one_flat.view_weights[2] == 0.0)
        assert np.isnan(r_one_flat.train_pairwise_correlations[0, 2, 2])
        assert r_one_flat.normalized_shared_variance[0] <= 0.5 + 1e-12

        # 2 constant views + 1 active -> is_degenerate and all-NaN surrogates.
        r_deg = multiset_cca(
            [flat, flat, base[0]], n_components=1, ridge=0.1, n_folds=4,
            n_surrogates=9, rng=5, signal_class="lfp",
        )
        assert r_deg.is_degenerate
        assert np.all(np.isnan(r_deg.cv_correlations))
        assert np.all(np.isnan(r_deg.p_values))
        assert np.isnan(r_deg.p_global)
        assert multiset_cca.__module__ == "jnwb.connectivity._mcca"
        assert MultisetCCAResult.__module__ == "jnwb.connectivity"
        assert jnwb.multiset_cca is multiset_cca


class TestMCCAValidation:
    @pytest.mark.parametrize(
        "bad",
        [
            "bad",
            [np.ones((30, 3))],
            [np.ones((30, 3)), np.ones((25, 3))],
            [np.ones((30, 3)), np.full((30, 3), np.nan)],
            [np.ones((30, 3)), np.ones((30, 3), dtype=bool)],
            [np.ones((30, 3)), np.ones((30, 3), dtype=np.complex128)],
            [
                np.ones((30, 3)),
                np.ma.masked_array(np.ones((30, 3)), mask=np.zeros((30, 3), dtype=bool)),
            ],
            [np.ones((30, 3)), np.ones((30, 0))],
            np.ones((2, 30)),
        ],
    )
    def test_bad_views_raise(self, bad) -> None:
        with pytest.raises(ValueError):
            multiset_cca(bad, n_surrogates=0, signal_class="generic")

    def test_bad_options_and_missing_required(self) -> None:
        rng = np.random.default_rng(0)
        views = [rng.normal(size=(30, 3)) for _ in range(3)]
        with pytest.raises(TypeError):
            multiset_cca(views)  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            multiset_cca(views, n_surrogates=0, rng=1.5)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="spikes and LFP are never pooled"):
            multiset_cca(views, n_surrogates=0, signal_class=("lfp", "spikes", "lfp"))
        with pytest.raises(ValueError, match="distinct signal classes"):
            multiset_cca(views, n_surrogates=0, signal_class=("lfp", "lfp", "eeg"))
        with pytest.raises(ValueError):
            multiset_cca(views, n_components=4, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError):
            multiset_cca(views, ridge=-0.1, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError):
            multiset_cca(views, ridge=0.1, ridge_grid=(), n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError):
            multiset_cca(views, surrogate_method="bogus", n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError):
            multiset_cca(views, standardize=1, n_surrogates=0, signal_class="lfp")
