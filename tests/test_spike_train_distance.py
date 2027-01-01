"""Tests for jnwb.spike_train_distance (Victor & Purpura, 1997; van Rossum, 2001)."""

from __future__ import annotations

import json
import math
import pickle

import numpy as np
import pytest
from scipy.integrate import quad
from scipy.spatial.distance import squareform

import jnwb


def _naive_vp_dp(a: np.ndarray, b: np.ndarray, q_hz: float) -> float:
    """Textbook O(n*m) nested-loop Victor-Purpura DP oracle."""
    a_s = np.sort(np.asarray(a, dtype=np.float64))
    b_s = np.sort(np.asarray(b, dtype=np.float64))
    n, m = a_s.size, b_s.size
    dp = np.zeros((n + 1, m + 1), dtype=np.float64)
    for i in range(n + 1):
        dp[i, 0] = float(i)
    for j in range(m + 1):
        dp[0, j] = float(j)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dp[i, j] = min(
                dp[i - 1, j] + 1.0,
                dp[i, j - 1] + 1.0,
                dp[i - 1, j - 1] + q_hz * abs(float(a_s[i - 1]) - float(b_s[j - 1])),
            )
    return float(dp[n, m])


def _naive_vr_quad(a: np.ndarray, b: np.ndarray, tau_s: float) -> float:
    """Direct continuous-time integral oracle for van Rossum (2001) distance."""
    a_s = np.sort(np.asarray(a, dtype=np.float64))
    b_s = np.sort(np.asarray(b, dtype=np.float64))
    if a_s.size == 0 and b_s.size == 0:
        return 0.0
    all_t = np.concatenate([a_s, b_s])
    t_min = float(np.min(all_t))
    t_max = float(np.max(all_t)) + 25.0 * tau_s
    breaks = np.unique(all_t).tolist()

    def _integrand(t: float) -> float:
        fa = float(np.sum(np.exp(-(t - a_s[a_s <= t]) / tau_s)))
        fb = float(np.sum(np.exp(-(t - b_s[b_s <= t]) / tau_s)))
        diff = fa - fb
        return diff * diff

    val, _ = quad(_integrand, t_min, t_max, points=breaks, epsabs=1e-12, epsrel=1e-11, limit=200)
    return math.sqrt(val / tau_s)


class TestVictorPurpuraOracles:
    def test_exact_analytical_boundary_oracles(self):
        """Empty trains, q=0 rate limit, single-spike shift/delete transition, duplicates, large q."""
        # Empty trains
        assert jnwb.spike_train_distance([], [], method="victor_purpura", q_hz=10.0).distance == 0.0
        assert jnwb.spike_train_distance([0.1, 0.2, 0.5], [], method="victor_purpura", q_hz=10.0).distance == 3.0
        assert jnwb.spike_train_distance([], [0.1, 0.2], method="victor_purpura", q_hz=10.0).distance == 2.0

        # q = 0 -> exact spike-count difference |N_a - N_b|
        r0 = jnwb.spike_train_distance([0.1, 0.2, 0.9], [0.5], method="victor_purpura", q_hz=0.0)
        assert r0.distance == 2.0
        assert jnwb.spike_train_distance([0.1, 0.9], [0.2, 0.3], method="victor_purpura", q_hz=0.0).distance == 0.0

        # Single spike shifted by dt: min(2, q * dt)
        dt = 0.05
        assert jnwb.spike_train_distance([0.0], [dt], method="victor_purpura", q_hz=10.0).distance == pytest.approx(
            0.5, rel=1e-14
        )
        assert jnwb.spike_train_distance([0.0], [dt], method="victor_purpura", q_hz=40.0).distance == pytest.approx(
            2.0, rel=1e-14
        )
        assert jnwb.spike_train_distance([0.0], [dt], method="victor_purpura", q_hz=100.0).distance == pytest.approx(
            2.0, rel=1e-14
        )

        # Duplicate timestamps preserved (not silently deduplicated)
        assert jnwb.spike_train_distance([0.5, 0.5], [0.5], method="victor_purpura", q_hz=50.0).distance == 1.0
        assert jnwb.spike_train_distance([0.5, 0.5], [0.5, 0.5], method="victor_purpura", q_hz=50.0).distance == 0.0

        # Large q -> n + m - 2 * n_coincident
        a = np.array([0.1, 0.3, 0.7])
        b = np.array([0.2, 0.3, 0.9, 1.1])
        assert jnwb.spike_train_distance(a, b, method="victor_purpura", q_hz=1e6).distance == pytest.approx(
            3 + 4 - 2 * 1, rel=1e-14
        )

    def test_vp_sub_ulp_shift_precision_and_metric_indiscernibles(self):
        """Subtraction-free DP preserves full float64 precision for arbitrarily small spike shifts."""
        for shift in (1e-100, 1e-17, 1e-16, 1e-10, 1e-6):
            got = jnwb.spike_train_distance([0.0], [shift], method="victor_purpura", q_hz=1.0).distance
            ref = _naive_vp_dp(np.array([0.0]), np.array([shift]), 1.0)
            assert got > 0.0
            assert got == pytest.approx(shift, rel=1e-14, abs=0.0)
            assert got == pytest.approx(ref, rel=1e-14, abs=0.0)

        # Multi-spike small shift at j = 2 and j = 100 (where cand - j would cancel to -j!)
        got2 = jnwb.spike_train_distance([0.0, 0.0], [0.0, 1e-16], method="victor_purpura", q_hz=1.0).distance
        assert got2 == pytest.approx(1e-16, rel=1e-14, abs=0.0)

        base100 = np.linspace(-10.0, 0.0, 100)
        shifted100 = base100.copy()
        shifted100[-1] = 1e-15
        got100 = jnwb.spike_train_distance(base100, shifted100, method="victor_purpura", q_hz=1.0).distance
        assert got100 == pytest.approx(1e-15, rel=1e-14, abs=0.0)

        # Extreme +-1e308 span with subnormal q_hz = 1e-323 (exact subnormal value = 2 * 2^-1074)
        q_sub = 1e-323
        got_ext = jnwb.spike_train_distance([-1e308], [1e308], method="victor_purpura", q_hz=q_sub).distance
        assert got_ext == pytest.approx((2.0 * q_sub) * 1e308, rel=1e-14, abs=0.0)

    def test_vectorized_dp_matches_textbook_nested_loop_oracle(self):
        """Row-vectorized DP matches textbook nested-loop DP to machine precision across random trains."""
        rng = np.random.default_rng(17)
        trains = [rng.uniform(0.0, 2.0, size=int(rng.integers(0, 35))) for _ in range(8)]
        q_grid = [0.0, 0.5, 5.0, 20.0, 100.0, 500.0]

        res = jnwb.spike_train_distance(trains, method="victor_purpura", q_hz=q_grid)
        assert isinstance(res, jnwb.SpikeTrainDistanceResult)
        assert res.distance is None
        assert res.distance_matrix.shape == (len(q_grid), len(trains), len(trains))
        assert res.condensed.shape == (len(q_grid), len(trains) * (len(trains) - 1) // 2)
        np.testing.assert_array_equal(res.spike_counts, [t.size for t in trains])

        for s_idx, q_val in enumerate(q_grid):
            mat = res.distance_matrix[s_idx]
            np.testing.assert_array_equal(np.diag(mat), 0.0)
            np.testing.assert_array_equal(mat, mat.T)
            np.testing.assert_allclose(squareform(mat), res.condensed[s_idx], rtol=0.0, atol=0.0)
            for i in range(len(trains)):
                for j in range(i + 1, len(trains)):
                    ref = _naive_vp_dp(trains[i], trains[j], q_val)
                    assert mat[i, j] == pytest.approx(ref, rel=1e-13, abs=1e-13)
                # Metric triangle inequality across all triples
                for j in range(len(trains)):
                    for k in range(len(trains)):
                        assert mat[i, k] <= mat[i, j] + mat[j, k] + 1e-12


class TestVanRossumOracles:
    def test_exact_analytical_and_quadrature_oracles(self):
        """Matches closed-form 1/tau normalization and direct numerical integration."""
        tau = 0.05
        # Single spike vs empty = 1/sqrt(2) under van Rossum (2001) 1/tau normalization
        r_one = jnwb.spike_train_distance([0.2], [], method="van_rossum", tau_s=tau)
        assert r_one.distance == pytest.approx(1.0 / math.sqrt(2.0), rel=1e-14)

        # Two coincident spikes vs empty = sqrt(2)
        r_dup = jnwb.spike_train_distance([0.2, 0.2], [], method="van_rossum", tau_s=tau)
        assert r_dup.distance == pytest.approx(math.sqrt(2.0), rel=1e-14)

        # Single spike shifted by dt: sqrt(1 - exp(-dt / tau))
        for dt in (0.0, 0.001, 0.05, 0.5, 5.0):
            r_s = jnwb.spike_train_distance([0.0], [dt], method="van_rossum", tau_s=tau)
            expected = math.sqrt(-math.expm1(-dt / tau))
            assert r_s.distance == pytest.approx(expected, rel=1e-13, abs=1e-15)

        # Direct continuous-time numerical quadrature parity on multi-spike ragged trains (unsorted + duplicates)
        a = np.array([0.35, 0.05, 0.12, 0.12, 0.60])
        b = np.array([0.55, 0.08, 0.35, 0.71])
        for tau_test in (0.01, 0.05, 0.25):
            got = jnwb.spike_train_distance(a, b, method="van_rossum", tau_s=tau_test).distance
            ref = _naive_vr_quad(a, b, tau_test)
            assert got == pytest.approx(ref, rel=1e-10, abs=1e-11)

        # Exact limits: tau -> 0 gives sqrt(0.5*(n + m - 2*coincident)); tau -> inf gives |n - m|/sqrt(2)
        d_small = jnwb.spike_train_distance([0.1, 0.3], [0.2, 0.3, 0.5], method="van_rossum", tau_s=1e-9).distance
        assert d_small == pytest.approx(math.sqrt(0.5 * (2 + 3 - 2)), rel=1e-12)
        d_large = jnwb.spike_train_distance([0.1, 0.3], [0.2, 0.3, 0.5], method="van_rossum", tau_s=1e9).distance
        assert d_large == pytest.approx(abs(2 - 3) / math.sqrt(2.0), rel=1e-7)

    def test_collection_triangle_inequality_and_tiny_shift_precision(self):
        """Collection mode obeys metric axioms and preserves full precision at dt/tau = 1e-100."""
        rng = np.random.default_rng(29)
        trains = [rng.uniform(0.0, 1.0, size=int(rng.integers(0, 20))) for _ in range(7)]
        taus = [0.005, 0.02, 0.1]
        res = jnwb.spike_train_distance(trains, method="van_rossum", tau_s=taus)
        assert res.distance_matrix.shape == (3, 7, 7)
        assert res.condensed.shape == (3, 21)

        for s_idx in range(len(taus)):
            mat = res.distance_matrix[s_idx]
            np.testing.assert_array_equal(np.diag(mat), 0.0)
            np.testing.assert_array_equal(mat, mat.T)
            np.testing.assert_allclose(squareform(mat), res.condensed[s_idx], rtol=0.0, atol=0.0)
            for i in range(7):
                for j in range(7):
                    for k in range(7):
                        assert mat[i, k] <= mat[i, j] + mat[j, k] + 1e-12

        # Cancellation-free sub-timescale precision: dt = 1e-100, tau = 1.0 -> sqrt(1 - exp(-1e-100)) = 1e-50
        r_tiny = jnwb.spike_train_distance([0.0], [1e-100], method="van_rossum", tau_s=1.0)
        assert r_tiny.distance == pytest.approx(1e-50, rel=1e-12)


class TestSpikeTrainDistanceInvariancesAndValidation:
    def test_time_translation_joint_scale_invariance_and_extreme_overflow_safety(self):
        """Both metrics are invariant to time shifts and simultaneous (t*s, q/s or tau*s) rescaling."""
        a = np.array([0.1, 0.23, 0.41, 0.88])
        b = np.array([0.12, 0.20, 0.55, 0.88, 1.05])

        # Unsorted + shifted invariance
        vp_ref = jnwb.spike_train_distance(a, b, method="victor_purpura", q_hz=15.0).distance
        vr_ref = jnwb.spike_train_distance(a, b, method="van_rossum", tau_s=0.04).distance
        assert jnwb.spike_train_distance(
            a[::-1] + 1e6, b[::-1] + 1e6, method="victor_purpura", q_hz=15.0
        ).distance == pytest.approx(vp_ref, rel=1e-9)
        assert jnwb.spike_train_distance(
            a[::-1] + 1e6, b[::-1] + 1e6, method="van_rossum", tau_s=0.04
        ).distance == pytest.approx(vr_ref, rel=1e-9)

        # Bit-exact symmetry even when len(a) == len(b)
        a_eq = np.array([0.1, 0.3, 0.7])
        b_eq = np.array([0.15, 0.28, 0.82])
        assert jnwb.spike_train_distance(
            a_eq, b_eq, method="victor_purpura", q_hz=12.0
        ).distance == jnwb.spike_train_distance(b_eq, a_eq, method="victor_purpura", q_hz=12.0).distance
        assert jnwb.spike_train_distance(
            a_eq, b_eq, method="van_rossum", tau_s=0.05
        ).distance == jnwb.spike_train_distance(b_eq, a_eq, method="van_rossum", tau_s=0.05).distance

        # Joint time/scale invariance across 1e-250..1e250
        for s in (1e-250, 1e-6, 1e6, 1e250):
            assert jnwb.spike_train_distance(
                a * s, b * s, method="victor_purpura", q_hz=15.0 / s
            ).distance == pytest.approx(vp_ref, rel=1e-12)
            assert jnwb.spike_train_distance(
                a * s, b * s, method="van_rossum", tau_s=0.04 * s
            ).distance == pytest.approx(vr_ref, rel=1e-12)

        # Extreme +-1e308 span must not overflow to NaN
        assert jnwb.spike_train_distance([-1e308], [1e308], method="victor_purpura", q_hz=1.0).distance == 2.0
        assert jnwb.spike_train_distance([-1e308], [1e308], method="victor_purpura", q_hz=1e-310).distance == pytest.approx(
            0.02, rel=1e-12
        )
        assert jnwb.spike_train_distance([-1e308], [1e308], method="van_rossum", tau_s=1.0).distance == pytest.approx(
            1.0, rel=1e-12
        )
        assert jnwb.spike_train_distance(
            [-1e308], [1e308], method="van_rossum", tau_s=1e308
        ).distance == pytest.approx(math.sqrt(-math.expm1(-2.0)), rel=1e-12)

    def test_2d_array_collection_single_element_scale_dict_json_pickle_and_immutability(self):
        """2-D ndarray collection, length-1 scale sequence, dict/JSON/pickle, and input immutability."""
        arr2 = np.array([[0.3, 0.1, 0.2], [0.15, 0.35, 0.25], [0.9, 0.1, 0.5]])
        arr2_orig = arr2.copy()
        res = jnwb.spike_train_distance(arr2, method="victor_purpura", q_hz=np.float32(10.0))
        np.testing.assert_array_equal(arr2, arr2_orig)
        assert res.distance_matrix.shape == (3, 3)
        assert res.condensed.shape == (3,)
        assert res["n_trains"] == 3
        assert isinstance(json.dumps(res.to_dict()), str)
        rt = pickle.loads(pickle.dumps(res))
        np.testing.assert_array_equal(rt.distance_matrix, res.distance_matrix)

        # Length-1 scale list keeps 3-D distance_matrix and 1-D pair distance; to_dict deep-copies params
        r_list = jnwb.spike_train_distance([0.1, 0.2], [0.15], method="van_rossum", tau_s=[0.05])
        assert r_list.distance.shape == (1,)
        assert r_list.distance_matrix.shape == (1, 2, 2)
        assert r_list.condensed.shape == (1, 1)
        d_list = r_list.to_dict()
        assert isinstance(json.dumps(d_list), str)
        d_list["params"]["tau_s"].append(999.0)
        assert r_list.params["tau_s"] == [0.05]

        # 2-D trains with N=0 spikes, 0-D scale ndarray, -0.0 q_hz normalization, and 1-D non-mutation
        r_empty2d = jnwb.spike_train_distance(np.empty((3, 0)), method="victor_purpura", q_hz=np.array(10.0))
        assert r_empty2d.distance_matrix.shape == (3, 3)
        np.testing.assert_array_equal(r_empty2d.distance_matrix, 0.0)
        r_neg0 = jnwb.spike_train_distance([0.1, 0.2], [0.3], method="victor_purpura", q_hz=-0.0)
        assert r_neg0.distance == 1.0
        assert math.copysign(1.0, r_neg0.params["q_hz"]) > 0.0
        unsorted_list = [0.5, 0.1, 0.3]
        unsorted_arr = np.array([0.4, 0.2, 0.6])
        jnwb.spike_train_distance(unsorted_list, unsorted_arr, method="van_rossum", tau_s=np.array(0.05))
        assert unsorted_list == [0.5, 0.1, 0.3]
        np.testing.assert_array_equal(unsorted_arr, np.array([0.4, 0.2, 0.6]))

    def test_validation_errors(self):
        """Rejects invalid method, mismatched/missing/bad scales, and malformed/non-finite trains."""
        a = np.array([0.1, 0.2, 0.3])
        b = np.array([0.15, 0.25])

        class _FakeDF:
            def __init__(self, x):
                self._x = x
                self.columns = ["t"]
                self.iloc = None

            def __array__(self, dtype=None):
                return np.asarray(self._x, dtype=dtype)

        with pytest.raises(TypeError):
            jnwb.spike_train_distance(a, b, q_hz=10.0)
        with pytest.raises(ValueError, match="method"):
            jnwb.spike_train_distance(a, b, method="isi", q_hz=10.0)
        with pytest.raises(ValueError, match="q_hz is required"):
            jnwb.spike_train_distance(a, b, method="victor_purpura")
        with pytest.raises(ValueError, match="tau_s is only valid"):
            jnwb.spike_train_distance(a, b, method="victor_purpura", q_hz=10.0, tau_s=0.05)
        with pytest.raises(ValueError, match="tau_s is required"):
            jnwb.spike_train_distance(a, b, method="van_rossum")
        with pytest.raises(ValueError, match="q_hz is only valid"):
            jnwb.spike_train_distance(a, b, method="van_rossum", q_hz=10.0, tau_s=0.05)

        for bad_q in (-1.0, float("nan"), float("inf"), True, [1.0, -0.5], [], [[1.0]], 10**400, [10**400], np.array([10**400])):
            with pytest.raises(ValueError, match="q_hz"):
                jnwb.spike_train_distance(a, b, method="victor_purpura", q_hz=bad_q)
        for bad_tau in (0.0, -0.0, -0.05, float("nan"), float("inf"), True, [0.05, 0.0], [], [[0.05]], 10**400, [10**400]):
            with pytest.raises(ValueError, match="tau_s"):
                jnwb.spike_train_distance(a, b, method="van_rossum", tau_s=bad_tau)

        with pytest.raises(ValueError, match="at least 2"):
            jnwb.spike_train_distance([a], method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="2-D"):
            jnwb.spike_train_distance(a, method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="1-D"):
            jnwb.spike_train_distance(np.zeros((2, 3)), b, method="victor_purpura", q_hz=10.0)
        for bad_bool in ([True, False], [0.1, np.bool_(True)], np.array([0.1, True], dtype=object)):
            with pytest.raises(ValueError, match="bool"):
                jnwb.spike_train_distance(bad_bool, b, method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.spike_train_distance(a + 1j, b, method="victor_purpura", q_hz=10.0)
        for bad_obj in (np.array([0.1], dtype=object), np.empty(0, dtype=object), np.array([10**400])):
            with pytest.raises(ValueError, match=r"real numeric|float64"):
                jnwb.spike_train_distance(bad_obj, b, method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="non-finite"):
            jnwb.spike_train_distance([0.1, np.nan], b, method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="non-finite"):
            jnwb.spike_train_distance(a, [0.1, np.inf], method="victor_purpura", q_hz=10.0)
        for bad_ma in (np.ma.array(a, mask=False), np.ma.array(a, mask=[True, False, False])):
            with pytest.raises(ValueError, match="1-D"):
                jnwb.spike_train_distance(bad_ma, b, method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="1-D"):
            jnwb.spike_train_distance(_FakeDF(a), b, method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="MaskedArray"):
            jnwb.spike_train_distance([np.ma.array(a, mask=False), b], method="victor_purpura", q_hz=10.0)
        with pytest.raises(ValueError, match="MaskedArray"):
            jnwb.spike_train_distance([np.ma.masked, b], method="victor_purpura", q_hz=10.0)
