"""Tests for jnwb.detect_cell_assemblies (Lopes-dos-Santos, Ribeiro & Tort, 2013)."""

from __future__ import annotations

import json
import math
import numpy as np
import pytest

import jnwb
from jnwb import CellAssembliesResult, detect_cell_assemblies


class _FakeDF:
    columns = ()
    iloc = None


def _sim_planted_assemblies(
    n_units: int,
    n_bins: int,
    groups: list[list[int]],
    rng: np.random.Generator,
    *,
    base_rate: float = 0.5,
    burst_rate: float = 4.0,
    burst_prob: float = 0.05,
) -> tuple[np.ndarray, np.ndarray]:
    """Simulate Poisson population with sparse non-Gaussian co-activation bursts."""
    lam = np.full((n_units, n_bins), base_rate, dtype=np.float64)
    events = np.zeros((len(groups), n_bins), dtype=bool)
    for g_idx, members in enumerate(groups):
        ev = rng.random(n_bins) < burst_prob
        events[g_idx] = ev
        for u in members:
            lam[u, ev] += burst_rate
    counts = rng.poisson(lam).astype(np.float64)
    return counts, events


class TestAnalyticalOraclesAndRecovery:
    def test_marchenko_pastur_exact_threshold_and_null_noise(self):
        """Exact MP upper edge (1 + sqrt(N/T))^2 yields 0 assemblies on independent noise."""
        rng = np.random.default_rng(2013)
        n_units, n_bins = 20, 2000
        x = rng.poisson(1.5, size=(n_units, n_bins)).astype(np.float64)
        res = detect_cell_assemblies(
            x, null_method="marchenko_pastur", n_surrogates=0, rng=42, signal_class="spikes"
        )
        expected_thresh = (1.0 + math.sqrt(n_units / n_bins)) ** 2
        assert res.eigenvalue_threshold == pytest.approx(expected_thresh, rel=1e-13)
        assert res.n_significant == 0
        assert res.n_assemblies == 0
        assert res.patterns.shape == (0, n_units)
        assert res.activations.shape == (0, n_bins)
        assert res.member_mask.shape == (0, n_units)
        assert res.eigenvalue_p_values is None
        assert res.is_degenerate is False
        assert res.converged is True

    def test_disjoint_planted_assemblies_recovered_by_ica(self):
        """3 disjoint 4-unit assemblies in 20 neurons recovered cleanly by MP + FastICA."""
        rng = np.random.default_rng(7)
        groups = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11]]
        counts, events = _sim_planted_assemblies(20, 3000, groups, rng)
        res = detect_cell_assemblies(
            counts,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="ica",
            rng=42,
            signal_class="spikes",
        )
        assert res.n_significant == 3
        assert res.n_assemblies == 3
        assert res.converged is True
        assert res.patterns.shape == (3, 20)
        assert res.activations.shape == (3, 3000)
        # Unit-norm patterns with positive largest-magnitude entry
        norms = np.linalg.norm(res.patterns, axis=1)
        assert np.allclose(norms, 1.0, atol=1e-12)
        for k in range(3):
            assert res.patterns[k, int(np.argmax(np.abs(res.patterns[k])))] > 0.0

        # Each true assembly matches a distinct recovered pattern with cosine > 0.95 & exact members
        matched = set()
        for g_idx, members in enumerate(groups):
            truth = np.zeros(20, dtype=np.float64)
            truth[members] = 1.0 / math.sqrt(len(members))
            cosines = np.abs(res.patterns @ truth)
            best_k = int(np.argmax(cosines))
            assert cosines[best_k] > 0.95
            matched.add(best_k)
            assert set(np.flatnonzero(res.member_mask[best_k]).tolist()) == set(members)
            # Activation strength spikes dramatically during planted burst bins
            on_mean = float(np.mean(res.activations[best_k, events[g_idx]]))
            off_mean = float(np.mean(res.activations[best_k, ~events[g_idx]]))
            assert on_mean > 15.0 and on_mean > off_mean + 15.0
        assert len(matched) == 3

    def test_overlapping_shared_neuron_assemblies_recovered_positively(self):
        """Forward mixing columns recover a shared neuron positively in both assemblies."""
        rng = np.random.default_rng(19)
        groups = [[0, 1, 2, 3], [3, 4, 5, 6]]  # unit 3 belongs to BOTH assemblies
        counts, _ = _sim_planted_assemblies(
            18, 4000, groups, rng, base_rate=0.4, burst_rate=5.0, burst_prob=0.05
        )
        res = detect_cell_assemblies(
            counts,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="ica",
            rng=11,
            signal_class="spikes",
        )
        assert res.n_significant == 2
        assert res.n_assemblies == 2
        assert res.converged is True
        # Unit 3 is detected as a positive member in BOTH assemblies
        assert bool(res.member_mask[0, 3]) and bool(res.member_mask[1, 3])
        assert res.patterns[0, 3] > 0.25 and res.patterns[1, 3] > 0.25

        # Match each true group to a distinct assembly
        recovered_sets = [set(np.flatnonzero(res.member_mask[k]).tolist()) for k in range(2)]
        assert set(groups[0]) in recovered_sets
        assert set(groups[1]) in recovered_sets

    def test_zero_diagonal_activation_exact_formula_and_single_neuron_guard(self):
        """R_k(t) matches explicit z^T (w w^T - diag(w^2)) z and vanishes for 1 active neuron."""
        from jnwb._assemblies import _compute_activations

        rng = np.random.default_rng(5)
        w = rng.standard_normal((2, 6))
        w /= np.linalg.norm(w, axis=1, keepdims=True)
        z = rng.standard_normal((6, 50))
        # At bin 0, only neuron 2 is nonzero -> zero-diagonal activation must be exact 0.0
        z[:, 0] = 0.0
        z[2, 0] = 7.5

        act = _compute_activations(w, z, is_3d=False, n_trials=1, n_bins=50)
        assert np.allclose(act[:, 0], 0.0, atol=1e-13)
        for k in range(2):
            proj_mat = np.outer(w[k], w[k])
            np.fill_diagonal(proj_mat, 0.0)
            ref = np.einsum("it,ij,jt->t", z, proj_mat, z)
            assert np.allclose(act[k], ref, rtol=1e-12, atol=1e-12)


class TestScientificControlsAndModes:
    def test_autocorrelated_noise_control_circular_shift_vs_marchenko_pastur(self):
        """Temporally smooth independent neurons inflate MP, while circular_shift stays calibrated."""
        rng = np.random.default_rng(101)
        n_units, n_bins = 12, 500
        # Independent smooth Gaussian traces (zero cross-neuron coupling!)
        k = np.exp(-0.5 * (np.arange(-12, 13) / 4.0) ** 2)
        k /= k.sum()
        raw = rng.standard_normal((n_units, n_bins))
        smooth = np.vstack([np.convolve(raw[i], k, mode="same") for i in range(n_units)])

        res_mp = detect_cell_assemblies(
            smooth, null_method="marchenko_pastur", n_surrogates=0, rng=7, signal_class="lfp"
        )
        res_cs = detect_cell_assemblies(
            smooth,
            null_method="circular_shift",
            n_surrogates=49,
            alpha=0.05,
            rng=7,
            signal_class="lfp",
        )
        # MP assumes i.i.d. bins so temporal smoothing inflates false assemblies
        assert res_mp.n_significant >= 1
        # Circular shift preserves autocorrelation and rejects false assemblies
        assert res_cs.n_significant == 0
        assert res_cs.eigenvalue_p_values is not None
        assert res_cs.eigenvalue_p_values[0] > 0.05
        assert res_cs.eigenvalue_threshold > res_mp.eigenvalue_threshold

    def test_circular_shift_detects_planted_assembly_in_3d_trials(self):
        """3-D multi-trial input recovers planted assembly under circular_shift and matches 2-D."""
        rng = np.random.default_rng(33)
        counts_2d, _ = _sim_planted_assemblies(
            10, 600, [[0, 1, 2, 3]], rng, base_rate=0.5, burst_rate=4.5, burst_prob=0.06
        )
        counts_3d = counts_2d.reshape(10, 10, 60).transpose(1, 0, 2)  # (10 trials, 10 units, 60 bins)

        r3 = detect_cell_assemblies(
            counts_3d,
            null_method="circular_shift",
            n_surrogates=49,
            alpha=0.05,
            rng=9,
            signal_class="spikes",
        )
        assert r3.n_trials == 10
        assert r3.n_bins == 60
        assert r3.n_significant == 1
        assert r3.activations.shape == (1, 10, 60)
        assert r3.eigenvalue_p_values[0] <= 0.05
        assert set(np.flatnonzero(r3.member_mask[0]).tolist()) == {0, 1, 2, 3}

        # Verify 2-D vs single-trial 3-D exact parity under MP + PCA
        r2_mp = detect_cell_assemblies(
            counts_2d,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="pca",
            rng=9,
            signal_class="spikes",
        )
        r3_single = detect_cell_assemblies(
            counts_2d[None, :, :],
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="pca",
            rng=9,
            signal_class="spikes",
        )
        assert np.allclose(r2_mp.patterns, r3_single.patterns, rtol=1e-13, atol=1e-13)
        assert np.allclose(r2_mp.activations, r3_single.activations[:, 0, :], rtol=1e-13, atol=1e-13)

    def test_explicit_n_assemblies_override_and_pca_rotation(self):
        rng = np.random.default_rng(14)
        counts, _ = _sim_planted_assemblies(12, 800, [[0, 1, 2]], rng)
        res = detect_cell_assemblies(
            counts,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="pca",
            n_assemblies=3,
            rng=0,
            signal_class="spikes",
        )
        assert res.n_significant == 1
        assert res.n_assemblies == 3
        assert res.n_iter == 0
        assert res.converged is True
        # PCA patterns are mutually orthonormal
        gram = res.patterns @ res.patterns.T
        assert np.allclose(gram, np.eye(3), atol=1e-12)


class TestNumericalEdgeCasesAndValidation:
    def test_silent_and_non_dyadic_03_constant_units_and_degenerate(self):
        rng = np.random.default_rng(8)
        counts, _ = _sim_planted_assemblies(8, 600, [[0, 1, 2]], rng)
        counts[5] = 0.0  # silent unit
        counts[6] = 0.3  # non-dyadic constant unit
        res = detect_cell_assemblies(
            counts, null_method="marchenko_pastur", n_surrogates=0, rng=1, signal_class="spikes"
        )
        assert res.n_active_units == 6
        assert bool(res.active_mask[5]) is False
        assert bool(res.active_mask[6]) is False
        assert np.all(res.patterns[:, 5] == 0.0)
        assert np.all(res.patterns[:, 6] == 0.0)

        # All-constant (0.3) population -> is_degenerate=True, empty arrays
        deg = detect_cell_assemblies(
            np.full((5, 30), 0.3),
            null_method="marchenko_pastur",
            n_surrogates=0,
            signal_class="generic",
        )
        assert deg.is_degenerate is True
        assert deg.n_assemblies == 0
        assert deg.n_active_units == 0
        assert deg.eigenvalues.shape == (0,)
        assert np.isnan(deg.eigenvalue_threshold)

        # Exactly 1 active unit -> is_degenerate=True, deterministic [1.0] eigenvalue
        one_act = np.full((4, 30), 0.3)
        one_act[2] = np.arange(30, dtype=np.float64)
        deg1 = detect_cell_assemblies(
            one_act,
            null_method="marchenko_pastur",
            n_surrogates=0,
            n_assemblies=1,
            signal_class="generic",
        )
        assert deg1.is_degenerate is True
        assert deg1.n_active_units == 1
        assert deg1.n_assemblies == 0
        assert deg1.eigenvalues.shape == (1,)
        assert np.array_equal(deg1.eigenvalues, np.array([1.0]))
        assert json.loads(json.dumps(deg1.to_dict()))["eigenvalues"] == [1.0]

    @pytest.mark.parametrize("scale", [1e-200, 1e200])
    def test_extreme_scale_and_centering_invariance(self, scale: float):
        rng = np.random.default_rng(21)
        counts, _ = _sim_planted_assemblies(10, 800, [[0, 1, 2], [4, 5, 6]], rng)
        r_ref = detect_cell_assemblies(
            counts, null_method="marchenko_pastur", n_surrogates=0, rng=42, signal_class="generic"
        )
        r_s = detect_cell_assemblies(
            counts * scale,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rng=42,
            signal_class="generic",
        )
        assert r_s.n_assemblies == r_ref.n_assemblies == 2
        assert np.allclose(r_s.eigenvalues, r_ref.eigenvalues, rtol=1e-11)
        assert np.allclose(r_s.patterns, r_ref.patterns, rtol=1e-10, atol=1e-10)
        assert np.allclose(r_s.activations, r_ref.activations, rtol=1e-10, atol=1e-10)

        # +-1.5e308 centering matches +-1.0 oracle exactly without overflow
        x_unit = np.full((3, 20), 1.0, dtype=np.float64)
        x_unit[:, :5] = -1.0
        x_unit[2, 10:] = -1.0
        r_unit = detect_cell_assemblies(
            x_unit, null_method="marchenko_pastur", n_surrogates=0, rng=7, signal_class="generic"
        )
        r_big = detect_cell_assemblies(
            x_unit * 1.5e308,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rng=7,
            signal_class="generic",
        )
        assert r_big.is_degenerate is False
        assert np.allclose(r_big.eigenvalues, r_unit.eigenvalues, rtol=1e-12, atol=1e-12)
        assert np.allclose(r_big.patterns, r_unit.patterns, rtol=1e-12, atol=1e-12)
        assert np.allclose(r_big.activations, r_unit.activations, rtol=1e-12, atol=1e-12)

        # Large constant offset invariance (counts + 1e4)
        r_off = detect_cell_assemblies(
            counts + 1e4,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rng=42,
            signal_class="generic",
        )
        assert r_off.n_assemblies == r_ref.n_assemblies == 2
        assert np.allclose(r_off.eigenvalues, r_ref.eigenvalues, rtol=1e-9, atol=1e-9)
        assert np.allclose(r_off.patterns, r_ref.patterns, rtol=1e-8, atol=1e-8)

    def test_public_zero_diagonal_burst_and_ica_edge_cases(self):
        rng = np.random.default_rng(77)
        # Single-assembly ICA short-circuits cleanly (k=1 -> n_iter=0, converged=True)
        counts, _ = _sim_planted_assemblies(8, 1200, [[0, 1, 2]], rng)
        counts[0, 10] = 25.0
        counts[1, 10] = 0.0
        counts[2, 10] = 0.0
        r_one = detect_cell_assemblies(
            counts,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="ica",
            rng=3,
            signal_class="spikes",
        )
        assert r_one.n_assemblies == 1
        assert r_one.converged is True
        assert r_one.n_iter == 0
        # At bin 10 (unit 0 bursts alone while assembly co-members 1,2 are silent),
        # zero-diagonal activation stays negative/suppressed unlike raw (w^T z)^2.
        z0 = (counts - counts.mean(axis=1, keepdims=True)) / counts.std(axis=1, keepdims=True)
        raw_sq = float((r_one.patterns[0] @ z0[:, 10]) ** 2)
        assert float(r_one.activations[0, 10]) < 0.25 * raw_sq

        # Non-convergence with max_iter=1 and tight tol on multi-assembly ICA
        counts2, _ = _sim_planted_assemblies(10, 1500, [[0, 1, 2], [4, 5, 6]], rng)
        r_nc = detect_cell_assemblies(
            counts2,
            null_method="marchenko_pastur",
            n_surrogates=0,
            rotation="ica",
            max_iter=1,
            tol=1e-12,
            rng=5,
            signal_class="spikes",
        )
        assert r_nc.n_assemblies == 2
        assert r_nc.converged is False
        assert r_nc.n_iter == 1

    def test_3d_circular_shift_smooth_null_and_rank_deficient_mp_warning(self):
        rng = np.random.default_rng(123)
        # 3-D smooth independent noise: circular_shift rejects false assemblies
        raw = rng.standard_normal((12, 8, 80))
        kernel = np.exp(-0.5 * (np.arange(-12, 13) / 4.0) ** 2)
        kernel /= kernel.sum()
        smooth_3d = np.apply_along_axis(lambda v: np.convolve(v, kernel, mode="same"), 2, raw)
        r_cs = detect_cell_assemblies(
            smooth_3d,
            null_method="circular_shift",
            n_surrogates=49,
            alpha=0.05,
            rng=11,
            signal_class="generic",
        )
        assert r_cs.n_significant == 0
        assert r_cs.activations.shape == (0, 12, 80)

        # Too few surrogates for alpha=0.05 (min p = 1/(15+1) = 0.0625 > 0.05) -> n_significant == 0
        planted, _ = _sim_planted_assemblies(8, 500, [[0, 1, 2]], rng)
        r_small_b = detect_cell_assemblies(
            planted,
            null_method="circular_shift",
            n_surrogates=15,
            alpha=0.05,
            rng=2,
            signal_class="spikes",
        )
        assert r_small_b.n_significant == 0
        assert float(r_small_b.eigenvalues[0]) > r_small_b.eigenvalue_threshold
        assert float(r_small_b.eigenvalue_p_values[0]) == pytest.approx(1.0 / 16.0)

        # n_active_units > n_total_bins under marchenko_pastur emits RuntimeWarning
        x_wide = rng.standard_normal((12, 6))
        with pytest.warns(RuntimeWarning, match="rank-deficient"):
            detect_cell_assemblies(
                x_wide,
                null_method="marchenko_pastur",
                n_surrogates=0,
                signal_class="generic",
            )

    def test_rng_reproducibility_and_serialization(self):
        rng = np.random.default_rng(4)
        counts, _ = _sim_planted_assemblies(10, 500, [[0, 1, 2], [5, 6, 7]], rng)
        r1 = detect_cell_assemblies(
            counts,
            null_method="circular_shift",
            n_surrogates=15,
            rng=None,
            signal_class="spikes",
        )
        r2 = detect_cell_assemblies(
            counts,
            null_method="circular_shift",
            n_surrogates=15,
            rng=r1.seed_entropy,
            signal_class="spikes",
        )
        assert isinstance(r1, CellAssembliesResult)
        assert r1["n_units"] == 10
        assert r1.params["surrogate_scheme"] == "circular_shift"
        assert r1.params["surrogate_seed_entropy"] == r1.seed_entropy
        assert np.allclose(r1.patterns, r2.patterns)
        assert np.allclose(r1.eigenvalue_p_values, r2.eigenvalue_p_values)
        payload = json.dumps(r1.to_dict())
        assert '"null_method": "circular_shift"' in payload

    @pytest.mark.parametrize(
        "bad_activity",
        [
            "bad",
            {"a": [1, 2]},
            _FakeDF(),
            np.ma.masked_array(np.ones((4, 10)), mask=np.eye(4, 10, dtype=bool)),
            np.ones((4, 10), dtype=bool),
            np.ones((4, 10), dtype=np.complex128),
            np.ones(10),  # 1-D
            np.ones((2, 2, 2, 2)),  # 4-D
            np.ones((1, 10)),  # n_units < 2
            np.ones((4, 1)),  # n_bins < 2
            np.ones((4, 2)),  # total bins < 3
            np.array([[1.0, np.nan, 2.0], [1.0, 2.0, 3.0]]),
            np.array([[1.0, np.inf, 2.0], [1.0, 2.0, 3.0]]),
            [[10**400, 1, 2], [1, 2, 3]],
        ],
    )
    def test_invalid_activity_rejected(self, bad_activity):
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                bad_activity, null_method="marchenko_pastur", n_surrogates=0, signal_class="generic"
            )

    def test_invalid_parameters_rejected(self):
        rng = np.random.default_rng(0)
        x = rng.standard_normal((5, 30))
        with pytest.raises(TypeError):
            detect_cell_assemblies(x, n_surrogates=0, signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            detect_cell_assemblies(x, null_method="marchenko_pastur", signal_class="generic")  # type: ignore[call-arg]
        with pytest.raises(ValueError):
            detect_cell_assemblies(x, null_method="bogus", n_surrogates=0, signal_class="generic")
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="marchenko_pastur", n_surrogates=5, signal_class="generic"
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="circular_shift", n_surrogates=0, signal_class="generic"
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="marchenko_pastur", n_surrogates=0, alpha=0.0, signal_class="generic"
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="marchenko_pastur", n_surrogates=0, alpha=1.0, signal_class="generic"
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x,
                null_method="marchenko_pastur",
                n_surrogates=0,
                rotation="bogus",
                signal_class="generic",
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x,
                null_method="marchenko_pastur",
                n_surrogates=0,
                n_assemblies=0,
                signal_class="generic",
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x,
                null_method="marchenko_pastur",
                n_surrogates=0,
                n_assemblies=6,
                signal_class="generic",
            )
        # Rank-deficient duplicate rows reject n_assemblies exceeding rank
        x_dup = np.vstack([x[0], x[0], x[1], x[1]])
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x_dup,
                null_method="marchenko_pastur",
                n_surrogates=0,
                n_assemblies=3,
                signal_class="generic",
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x,
                null_method="marchenko_pastur",
                n_surrogates=0,
                max_iter=0,
                signal_class="generic",
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="marchenko_pastur", n_surrogates=0, tol=0.0, signal_class="generic"
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="marchenko_pastur", n_surrogates=0, tol=1.0, signal_class="generic"
            )
        with pytest.raises(TypeError):
            detect_cell_assemblies(
                x,
                null_method="marchenko_pastur",
                n_surrogates=0,
                rng=1.5,  # type: ignore[arg-type]
                signal_class="generic",
            )
        with pytest.raises(ValueError):
            detect_cell_assemblies(
                x, null_method="marchenko_pastur", n_surrogates=0, signal_class="bogus"
            )
        assert hasattr(jnwb, "detect_cell_assemblies")
        assert hasattr(jnwb, "CellAssembliesResult")
