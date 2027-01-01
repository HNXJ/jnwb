"""Tests for jnwb.trajectory_tangling (Russo et al., 2018)."""

from __future__ import annotations

import json
import math
import pickle

import numpy as np
import pytest

import jnwb


class TestTrajectoryTanglingOracles:
    def test_exact_analytical_circular_orbit_oracle_and_dt_scaling(self):
        """On a uniform circular orbit x(t) = R[cos(wt), sin(wt)], interior Q(t) = w_eff^2 * 4/(4+c)."""
        n_times = 128
        dt_s = 0.01
        # Even number of samples spanning exact full period so antipodal points exist identically
        theta = np.linspace(0.0, 2.0 * np.pi, n_times, endpoint=False)
        omega = (2.0 * np.pi) / (n_times * dt_s)
        x = np.column_stack([3.0 * np.cos(theta), 3.0 * np.sin(theta)])

        eps_frac = 0.1
        res = jnwb.trajectory_tangling(x, dt_s=dt_s, eps_fraction=eps_frac, signal_class="generic")
        assert isinstance(res, jnwb.TrajectoryTanglingResult)
        assert res.tangling.shape == (n_times,)
        assert res.is_degenerate is False
        assert res.n_conditions == 1
        assert res.n_times == n_times

        # Check interior points whose antipode is also interior (exact central-difference speed)
        w_eff = math.sin(omega * dt_s) / dt_s
        expected_q = (w_eff ** 2) * (4.0 / (4.0 + eps_frac))
        np.testing.assert_allclose(res.tangling[2:25], expected_q, rtol=1e-12, atol=1e-10)
        assert res.eps_value == pytest.approx(eps_frac * 9.0, rel=1e-12)

        # Forward differences over N+1 closed circle have identical chord speed at EVERY sample!
        theta_closed = np.linspace(0.0, 2.0 * np.pi, n_times + 1, endpoint=True)
        x_closed = np.column_stack([3.0 * np.cos(theta_closed), 3.0 * np.sin(theta_closed)])
        res_fwd = jnwb.trajectory_tangling(
            x_closed, dt_s=dt_s, eps_fraction=eps_frac, derivative="forward", signal_class="generic"
        )
        w_chord = (2.0 * math.sin(0.5 * omega * dt_s)) / dt_s
        expected_q_fwd = (w_chord ** 2) * (4.0 / (4.0 + eps_frac))
        np.testing.assert_allclose(res_fwd.tangling, expected_q_fwd, rtol=1e-12, atol=1e-10)

        # Exact s^-2 physical scaling with dt_s: halving dt_s multiplies Q by exactly 4
        res_half = jnwb.trajectory_tangling(x, dt_s=0.5 * dt_s, eps_fraction=eps_frac, signal_class="generic")
        np.testing.assert_allclose(res_half.tangling, 4.0 * res.tangling, rtol=1e-12)

    def test_tangled_figure_eight_greatly_exceeds_untangled_circle(self):
        """Self-crossing Lissajous figure-eight has ~41x higher max tangling than circular orbit."""
        n_times = 128
        dt_s = 0.01
        theta = np.linspace(0.0, 2.0 * np.pi, n_times, endpoint=False)
        circle = np.column_stack([np.cos(theta), np.sin(theta)])
        fig8 = np.column_stack([np.sin(theta), np.sin(2.0 * theta)])

        r_circ = jnwb.trajectory_tangling(circle, dt_s=dt_s, eps_fraction=0.1, signal_class="spikes")
        r_fig8 = jnwb.trajectory_tangling(fig8, dt_s=dt_s, eps_fraction=0.1, signal_class="spikes")
        # Exact crossing algebra: dv_x flips sign (4 w^2) at dx=0 with eps=0.1 -> ~41x circle
        assert r_fig8.max_tangling > 35.0 * r_circ.max_tangling
        # Peak tangling occurs right at the crossing (theta = 0 or pi -> index 0 or 64)
        peak_t = int(np.argmax(r_fig8.tangling))
        assert peak_t in (0, 63, 64, 65)

    def test_multi_condition_pooled_vs_within_condition_and_forward_derivative(self):
        """Two conditions crossing at origin with opposite velocities tangle under pooled, not within_condition."""
        t = np.linspace(-1.0, 1.0, 41)
        dt_s = 0.05
        # Condition 0 moves right (+x), condition 1 moves left (-x) through exact origin at t=0 (idx 20)
        c0 = np.column_stack([t, np.zeros_like(t)])
        c1 = np.column_stack([-t, np.zeros_like(t)])
        traj = np.stack([c0, c1], axis=0)  # (2, 41, 2)

        r_pool = jnwb.trajectory_tangling(traj, dt_s=dt_s, scope="pooled", signal_class="lfp")
        r_within = jnwb.trajectory_tangling(traj, dt_s=dt_s, scope="within_condition", signal_class="lfp")
        assert r_pool.tangling.shape == (2, 41)
        # Within each straight constant-velocity condition, dv == 0 everywhere -> Q ~ 0 (up to 1e-27 float step rounding)
        np.testing.assert_allclose(r_within.tangling, 0.0, atol=1e-24)
        # Across pooled conditions, c0(idx 20) and c1(idx 20) coincide at origin with opposite velocities!
        assert r_pool.tangling[0, 20] > 10.0
        assert r_pool.argmax_condition[0, 20] == 1
        assert r_pool.argmax_time[0, 20] == 20
        assert r_pool.argmax_condition[1, 20] == 0
        assert r_pool.argmax_time[1, 20] == 20

        # Forward derivative returns T - 1 = 40 points and matches pooled crossing
        r_fwd = jnwb.trajectory_tangling(traj, dt_s=dt_s, derivative="forward", scope="pooled", signal_class="lfp")
        assert r_fwd.tangling.shape == (2, 40)
        assert r_fwd.n_times == 40
        # Exact crossing oracle: dv = (1 - (-1)) = 2 -> dv_sq = 4.0, dx_sq = 0 -> Q = 4.0 / eps_value
        assert r_pool.tangling[0, 20] == pytest.approx(4.0 / r_pool.eps_value, rel=1e-12)
        assert r_fwd.tangling[0, 20] == pytest.approx(4.0 / r_fwd.eps_value, rel=1e-12)

    def test_pca_reduction_and_unchunked_brute_force_parity_large_m(self):
        """PCA preserves exact subspace tangling; M > 512 and T > 512 match unchunked brute-force oracle."""
        rng = np.random.default_rng(31)
        # 1) PCA invariance on an embedded 2-D circular orbit
        theta = np.linspace(0.0, 2.0 * np.pi, 96, endpoint=False)
        base_2d = np.column_stack([np.cos(theta), np.sin(theta)])
        q, _ = np.linalg.qr(rng.standard_normal((6, 2)))
        traj_6d = base_2d @ q.T
        r_full = jnwb.trajectory_tangling(traj_6d, dt_s=0.01, signal_class="generic")
        r_pca = jnwb.trajectory_tangling(traj_6d, dt_s=0.01, n_components=2, signal_class="generic")
        assert r_pca.n_components_used == 2
        np.testing.assert_allclose(r_pca.tangling, r_full.tangling, rtol=1e-11, atol=1e-11)

        # 2) Independent unchunked brute-force oracle for multi-condition M = 3 * 250 = 750 > 512
        #    (chunk boundary 512 falls strictly inside condition 2!)
        dt_s = 0.02
        eps_frac = 0.1
        traj_mc = rng.standard_normal((3, 250, 4))
        vel_mc = np.gradient(traj_mc, dt_s, axis=1)
        s_flat = traj_mc.reshape(-1, 4)
        v_flat = vel_mc.reshape(-1, 4)
        eps_ref = eps_frac * float(np.mean(np.sum((s_flat - s_flat.mean(axis=0, keepdims=True)) ** 2, axis=1)))
        dx_sq = np.sum((s_flat[:, None, :] - s_flat[None, :, :]) ** 2, axis=2)
        dv_sq = np.sum((v_flat[:, None, :] - v_flat[None, :, :]) ** 2, axis=2)
        np.fill_diagonal(dv_sq, 0.0)
        ratio = dv_sq / (dx_sq + eps_ref)
        ref_idx = np.argmax(ratio, axis=1)
        ref_q = ratio[np.arange(s_flat.shape[0]), ref_idx].reshape(3, 250)
        ref_c = (ref_idx // 250).reshape(3, 250)
        ref_t = (ref_idx % 250).reshape(3, 250)

        res_mc = jnwb.trajectory_tangling(
            traj_mc, dt_s=dt_s, eps_fraction=eps_frac, scope="pooled", signal_class="generic"
        )
        np.testing.assert_allclose(res_mc.tangling, ref_q, rtol=1e-12, atol=1e-12)
        np.testing.assert_array_equal(res_mc.argmax_condition, ref_c)
        np.testing.assert_array_equal(res_mc.argmax_time, ref_t)

        # 3) Independent unchunked brute-force oracle for scope="within_condition" with T = 600 > 512
        traj_wc = rng.standard_normal((2, 600, 3))
        vel_wc = np.gradient(traj_wc, dt_s, axis=1)
        s_all = traj_wc.reshape(-1, 3)
        eps_wc = eps_frac * float(np.mean(np.sum((s_all - s_all.mean(axis=0, keepdims=True)) ** 2, axis=1)))
        res_wc = jnwb.trajectory_tangling(
            traj_wc, dt_s=dt_s, eps_fraction=eps_frac, scope="within_condition", signal_class="generic"
        )
        for c in range(2):
            sc = traj_wc[c]
            vc = vel_wc[c]
            dx_c = np.sum((sc[:, None, :] - sc[None, :, :]) ** 2, axis=2)
            dv_c = np.sum((vc[:, None, :] - vc[None, :, :]) ** 2, axis=2)
            np.fill_diagonal(dv_c, 0.0)
            rat_c = dv_c / (dx_c + eps_wc)
            idx_c = np.argmax(rat_c, axis=1)
            q_c = rat_c[np.arange(600), idx_c]
            np.testing.assert_allclose(res_wc.tangling[c], q_c, rtol=1e-12, atol=1e-12)
            np.testing.assert_array_equal(res_wc.argmax_condition[c], c)
            np.testing.assert_array_equal(res_wc.argmax_time[c], idx_c)

    def test_separated_mean_conditions_pooled_eps_monotonicity(self):
        """Under scope='within_condition', eps_value is pooled so Q_within <= Q_pooled holds pointwise."""
        theta = np.linspace(0.0, 2.0 * np.pi, 64, endpoint=False)
        dt_s = 0.01
        c0 = np.column_stack([100.0 + np.cos(theta), np.sin(theta)])
        c1 = np.column_stack([-100.0 + np.cos(theta), np.sin(theta)])
        traj = np.stack([c0, c1], axis=0)

        r_pool = jnwb.trajectory_tangling(traj, dt_s=dt_s, scope="pooled", signal_class="generic")
        r_within = jnwb.trajectory_tangling(traj, dt_s=dt_s, scope="within_condition", signal_class="generic")
        r_single = jnwb.trajectory_tangling(c0, dt_s=dt_s, scope="pooled", signal_class="generic")

        assert r_within.eps_value == pytest.approx(r_pool.eps_value, rel=1e-12)
        assert r_within.eps_value == pytest.approx(0.1 * (100.0 ** 2 + 1.0), rel=1e-12)
        assert np.all(r_within.tangling <= r_pool.tangling + 1e-12)
        # Because eps is pooled across separated means, within-condition Q is smaller than single-condition Q
        assert r_within.max_tangling < 0.01 * r_single.max_tangling


class TestTrajectoryTanglingEdgeCasesAndScale:
    def test_extreme_scale_and_1e15_constant_column_offset_invariance(self):
        """Tangling Q is strictly invariant to uniform amplitude scaling (1e-250..1e306) and 1e15 offsets."""
        theta = np.linspace(0.0, 2.0 * np.pi, 48, endpoint=False)
        x = np.column_stack([np.sin(theta), np.sin(2.0 * theta)])
        ref = jnwb.trajectory_tangling(x, dt_s=0.02, signal_class="generic")

        for scale in (1e-250, 1e-6, 1e6, 1e250, 1e306):
            r_s = jnwb.trajectory_tangling(x * scale, dt_s=0.02, signal_class="generic")
            assert r_s.is_degenerate is False
            np.testing.assert_allclose(r_s.tangling, ref.tangling, rtol=1e-11, atol=1e-11)
            assert r_s.p90_tangling == pytest.approx(ref.p90_tangling, rel=1e-11)

        # Adding a constant 1e15 column must not degrade active columns
        x_big = np.column_stack([np.full(48, 1e15), x])
        r_big = jnwb.trajectory_tangling(x_big, dt_s=0.02, signal_class="generic")
        assert r_big.is_degenerate is False
        np.testing.assert_allclose(r_big.tangling, ref.tangling, rtol=1e-11, atol=1e-11)

    def test_constant_03_and_static_distinct_conditions(self):
        """Constant 0.3 trajectory returns is_degenerate=True; distinct static conditions yield Q == 0."""
        const_03 = np.full((2, 10, 4), 0.3, dtype=np.float64)
        r_deg = jnwb.trajectory_tangling(const_03, dt_s=0.01, signal_class="generic")
        assert r_deg.is_degenerate is True
        assert np.all(np.isnan(r_deg.tangling))
        assert np.isnan(r_deg.p90_tangling)
        assert np.all(r_deg.argmax_time == -1)

        # Distinct static conditions: state variance > 0, velocity == 0 -> exact Q == 0.0
        static = np.stack([np.zeros((10, 3)), np.ones((10, 3))], axis=0)
        r_st = jnwb.trajectory_tangling(static, dt_s=0.01, signal_class="generic")
        assert r_st.is_degenerate is False
        np.testing.assert_array_equal(r_st.tangling, 0.0)
        assert r_st.max_tangling == 0.0

        # Post-forward-slice constant 0.3 prefix + differing final bin -> evaluated states are constant!
        step_end = np.full((12, 3), 0.3, dtype=np.float64)
        step_end[-1, :] = 1.0
        r_fwd_deg = jnwb.trajectory_tangling(
            step_end, dt_s=0.01, derivative="forward", signal_class="generic"
        )
        assert r_fwd_deg.is_degenerate is True
        assert np.all(np.isnan(r_fwd_deg.tangling))
        assert np.all(r_fwd_deg.argmax_time == -1)

        r_fwd_pca_deg = jnwb.trajectory_tangling(
            step_end, dt_s=0.01, derivative="forward", n_components=2, signal_class="generic"
        )
        assert r_fwd_pca_deg.is_degenerate is True
        assert np.all(np.isnan(r_fwd_pca_deg.tangling))

    def test_extreme_dt_s_no_nan_percentiles_and_finite_recovery(self):
        """Extreme dt_s avoids inf-inf NaN percentiles and avoids premature overflow."""
        theta = np.linspace(0.0, 2.0 * np.pi, 32, endpoint=False)
        x = np.column_stack([np.cos(theta), np.sin(theta)])

        # dt_s = 1e-200 -> Q overflows to +inf; median/p90/max must be +inf without NaN or warnings
        import warnings

        with warnings.catch_warnings(record=True) as rec:
            warnings.simplefilter("always")
            r_inf = jnwb.trajectory_tangling(x, dt_s=1e-200, signal_class="generic")
        assert len(rec) == 0
        assert r_inf.is_degenerate is False
        assert np.all(np.isinf(r_inf.tangling))
        assert math.isinf(r_inf.median_tangling)
        assert math.isinf(r_inf.p90_tangling)
        assert math.isinf(r_inf.max_tangling)

        # dt_s = 1e-160 with huge eps_fraction = 1e20 -> 1/dt_s^2 overflows, but q_3d / dt_s^2 is finite!
        r_fin = jnwb.trajectory_tangling(x, dt_s=1e-160, eps_fraction=1e20, signal_class="generic")
        assert r_fin.is_degenerate is False
        assert np.all(np.isfinite(r_fin.tangling))
        assert np.all(r_fin.tangling > 0.0)
        assert math.isfinite(r_fin.p90_tangling)

        # Huge dt_s = 1e200 underflows cleanly to 0.0
        r_zero = jnwb.trajectory_tangling(x, dt_s=1e200, signal_class="generic")
        np.testing.assert_array_equal(r_zero.tangling, 0.0)
        assert r_zero.p90_tangling == 0.0

    def test_validation_dict_access_json_pickle_and_immutability(self):
        rng = np.random.default_rng(7)
        traj = rng.standard_normal((3, 12, 4))
        traj_orig = traj.copy()

        res = jnwb.trajectory_tangling(
            traj,
            dt_s=np.float32(0.01),
            eps_fraction=np.float64(0.1),
            n_components=np.int64(2),
            signal_class="spikes",
        )
        np.testing.assert_array_equal(traj, traj_orig)
        assert res["n_conditions"] == 3
        assert "p90_tangling" in res
        d = res.to_dict()
        assert isinstance(json.dumps(d), str)
        rt = pickle.loads(pickle.dumps(res))
        np.testing.assert_array_equal(rt.tangling, res.tangling)

        class _FakeDF:
            def __init__(self, arr):
                self._arr = arr
                self.columns = ["a", "b"]
                self.iloc = None

            def __array__(self, dtype=None):
                return np.asarray(self._arr, dtype=dtype)

        with pytest.raises(ValueError, match="2-D"):
            jnwb.trajectory_tangling(traj[0, :, 0], dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="2-D"):
            jnwb.trajectory_tangling(traj[None, ...], dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="n_times >= 3"):
            jnwb.trajectory_tangling(traj[:, :2, :], dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="n_conditions >= 1"):
            jnwb.trajectory_tangling(np.empty((0, 5, 2)), dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="n_features >= 1"):
            jnwb.trajectory_tangling(np.empty((2, 5, 0)), dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="bool"):
            jnwb.trajectory_tangling(traj > 0, dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="bool"):
            jnwb.trajectory_tangling([[True, 1.0], [2.0, 3.0], [4.0, 5.0]], dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.trajectory_tangling(traj + 1j, dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="2-D or 3-D"):
            jnwb.trajectory_tangling(_FakeDF(traj[0]), dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="2-D or 3-D"):
            jnwb.trajectory_tangling([np.ma.array(traj[0], mask=False)], dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="non-finite"):
            bad = traj.copy()
            bad[0, 1, 2] = np.nan
            jnwb.trajectory_tangling(bad, dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="non-finite"):
            bad_inf = traj.copy()
            bad_inf[0, 1, 2] = np.inf
            jnwb.trajectory_tangling(bad_inf, dt_s=0.01, signal_class="spikes")
        for bad_dt in (0.0, -1.0, float("nan"), float("inf"), True, 10**400):
            with pytest.raises(ValueError, match="dt_s"):
                jnwb.trajectory_tangling(traj, dt_s=bad_dt, signal_class="spikes")
        for bad_eps in (0.0, -0.1, float("nan"), float("inf"), True, 10**400):
            with pytest.raises(ValueError, match="eps_fraction"):
                jnwb.trajectory_tangling(traj, dt_s=0.01, eps_fraction=bad_eps, signal_class="spikes")
        with pytest.raises(ValueError, match="derivative"):
            jnwb.trajectory_tangling(traj, dt_s=0.01, derivative="backward", signal_class="spikes")
        with pytest.raises(ValueError, match="scope"):
            jnwb.trajectory_tangling(traj, dt_s=0.01, scope="global", signal_class="spikes")
        for bad_nc in (0, 5, True, 2.0):
            with pytest.raises(ValueError, match="n_components"):
                jnwb.trajectory_tangling(traj, dt_s=0.01, n_components=bad_nc, signal_class="spikes")
        with pytest.raises(ValueError, match="2-D or 3-D"):
            jnwb.trajectory_tangling(np.ma.array(traj, mask=False), dt_s=0.01, signal_class="spikes")
        with pytest.raises(ValueError, match="signal_class"):
            jnwb.trajectory_tangling(traj, dt_s=0.01, signal_class="spikes+lfp")
