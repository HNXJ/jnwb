"""Tests for dataset-agnostic receptive-field mapping (`jnwb.rf` and `jnwb.vis.plot_rf_map`)."""
from __future__ import annotations

import math

import numpy as np
import pytest

import jnwb
from jnwb.rf import (
    RFMapResult,
    fit_rf_gaussian_2d,
    map_rf_continuous,
    map_rf_grid,
    map_rf_spikes,
    rf_overlap,
)


def _rotated_gaussian(
    x: np.ndarray,
    y: np.ndarray,
    *,
    offset: float,
    amplitude: float,
    x0: float,
    y0: float,
    sx: float,
    sy: float,
    theta: float,
) -> np.ndarray:
    dx, dy = x - x0, y - y0
    ct, st = math.cos(theta), math.sin(theta)
    xr = dx * ct + dy * st
    yr = -dx * st + dy * ct
    return offset + amplitude * np.exp(-0.5 * ((xr / sx) ** 2 + (yr / sy) ** 2))


def test_fit_rf_gaussian_2d_recovers_rotated_ellipse_and_canonicalizes():
    gx = np.linspace(-5.0, 5.0, 11)
    gy = np.linspace(-4.0, 4.0, 9)
    xx, yy = np.meshgrid(gx, gy)
    truth = _rotated_gaussian(
        xx, yy, offset=4.0, amplitude=25.0, x0=1.2, y0=-0.8, sx=2.0, sy=1.0, theta=0.6
    )
    fit = fit_rf_gaussian_2d(truth, gx, gy)
    assert fit["converged"] is True
    assert fit["center"] == pytest.approx((1.2, -0.8), abs=1e-4)
    assert fit["sigma"] == pytest.approx((2.0, 1.0), abs=1e-4)
    assert fit["angle_rad"] == pytest.approx(0.6, abs=1e-4)
    assert fit["amplitude"] == pytest.approx(25.0, abs=1e-4)
    assert fit["offset"] == pytest.approx(4.0, abs=1e-4)
    assert fit["r2"] == pytest.approx(1.0, abs=1e-8)

    # Swapping sx < sy canonicalizes so sigma_x >= sigma_y and angle shifts by pi/2
    truth_rot = _rotated_gaussian(
        xx, yy, offset=2.0, amplitude=15.0, x0=-1.0, y0=1.0, sx=0.9, sy=2.1, theta=0.2
    )
    fit_rot = fit_rf_gaussian_2d(truth_rot, gx, gy)
    assert fit_rot["converged"] is True
    assert fit_rot["sigma"][0] >= fit_rot["sigma"][1]
    assert 0.0 <= fit_rot["angle_rad"] < math.pi
    assert fit_rot["sigma"] == pytest.approx((2.1, 0.9), abs=1e-4)
    assert fit_rot["angle_rad"] == pytest.approx(0.2 + 0.5 * math.pi, abs=1e-4)


def test_fit_rf_gaussian_2d_scattered_nan_negative_and_refusals():
    rng = np.random.default_rng(11)
    gx = np.linspace(-4.0, 4.0, 9)
    gy = np.linspace(-4.0, 4.0, 9)
    xx, yy = np.meshgrid(gx, gy)
    neg = _rotated_gaussian(
        xx, yy, offset=10.0, amplitude=-8.0, x0=-0.5, y0=1.0, sx=1.5, sy=1.2, theta=0.0
    )
    neg[0, 0] = np.nan
    neg[2, 3] = np.nan
    fit_neg = fit_rf_gaussian_2d(neg, gx, gy, polarity="negative")
    assert fit_neg["converged"] is True
    assert fit_neg["amplitude"] < 0.0
    assert fit_neg["center"] == pytest.approx((-0.5, 1.0), abs=1e-3)

    # 1D scattered input
    x_pts = rng.uniform(-3.0, 3.0, 40)
    y_pts = rng.uniform(-3.0, 3.0, 40)
    z_pts = _rotated_gaussian(x_pts, y_pts, offset=1.0, amplitude=10.0, x0=0.5, y0=-0.5, sx=1.2, sy=0.8, theta=0.3)
    fit_1d = fit_rf_gaussian_2d(z_pts, x_pts, y_pts)
    assert fit_1d["converged"] is True
    assert fit_1d["fitted_map"].shape == (40,)
    assert fit_1d["center"] == pytest.approx((0.5, -0.5), abs=1e-3)

    # Too few points returns converged=False without raising
    few = fit_rf_gaussian_2d(np.array([1.0, 2.0, 3.0]), np.array([0.0, 1.0, 2.0]), np.array([0.0, 1.0, 2.0]))
    assert few["converged"] is False and np.isnan(few["r2"])

    with pytest.raises(ValueError, match=r"(?i)inf"):
        fit_rf_gaussian_2d(np.array([[np.inf, 1.0], [1.0, 1.0]]), np.array([0.0, 1.0]), np.array([0.0, 1.0]))


def test_map_rf_grid_spatiotemporal_sizes_groups_and_provenance():
    rng = np.random.default_rng(42)
    gx = np.linspace(-3.0, 3.0, 7)
    gy = np.linspace(-3.0, 3.0, 7)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)
    sizes = np.where((np.arange(x.size) % 2) == 0, 1.0, 2.0)
    groups = np.arange(x.size) // 49

    spatial = _rotated_gaussian(x, y, offset=2.0, amplitude=18.0, x0=1.0, y0=-1.0, sx=1.4, sy=1.0, theta=0.4)
    # 5 lags; lag 3 carries the spatial RF
    responses = rng.normal(0.0, 0.5, size=(x.size, 5))
    responses[:, 3] += spatial

    res = map_rf_grid(
        responses,
        x,
        y,
        coord_unit="deg",
        signal_class="spikes",
        n_permutations=100,
        baseline=None,
        sizes=sizes,
        groups=groups,
        rng=7,
    )
    assert isinstance(res, RFMapResult)
    assert res.peak_lag_idx == 3
    assert res.spatiotemporal_map.shape == (7, 7, 5)
    assert res.unique_sizes is not None and set(res.unique_sizes.tolist()) == {1.0, 2.0}
    assert res.significant is True
    assert res.p_value == pytest.approx(1.0 / 101.0)
    assert res.scheme == "within_group_label_permutation"
    assert res.surrogate_seed_entropy == 7
    assert res.center == pytest.approx((1.0, -1.0), abs=0.25)

    # Determinism on same seed
    res2 = map_rf_grid(
        responses, x, y, coord_unit="deg", signal_class="spikes", n_permutations=100,
        baseline=None, sizes=sizes, groups=groups, rng=7
    )
    assert res.p_value == res2.p_value
    assert res.center == res2.center

    with pytest.raises(ValueError, match="signal_class"):
        map_rf_grid(responses[:, 3], x, y, coord_unit="deg", signal_class="invalid", n_permutations=10, baseline=None)


def test_map_rf_grid_null_calibration_at_snr_zero():
    """Under SNR=0 white noise, false positive rate at alpha=0.05 stays calibrated."""
    gx = np.linspace(-2.0, 2.0, 5)
    gy = np.linspace(-2.0, 2.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)

    n_probes = 60
    rng = np.random.default_rng(1234)
    false_positives = 0
    for i in range(n_probes):
        noise = rng.normal(0.0, 1.0, size=x.size)
        res = map_rf_grid(
            noise,
            x,
            y,
            coord_unit="deg",
            signal_class="lfp",
            n_permutations=99,
            baseline=None,
            fit_gaussian=False,
            alpha=0.05,
            rng=1000 + i,
        )
        if res.significant:
            false_positives += 1
    assert false_positives / n_probes <= 0.12


def test_map_rf_spikes_single_and_multi_unit_and_baseline_isolation():
    rng = np.random.default_rng(9)
    gx = np.linspace(-3.0, 3.0, 5)
    gy = np.linspace(-3.0, 3.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)
    onsets = np.arange(x.size, dtype=float) * 1.0 + 0.3

    # Unit 0: tuned to (-1, 1); Unit 1: tuned to (1, -1)
    rate0 = _rotated_gaussian(x, y, offset=5.0, amplitude=40.0, x0=-1.0, y0=1.0, sx=1.2, sy=1.2, theta=0.0)
    rate1 = _rotated_gaussian(x, y, offset=5.0, amplitude=40.0, x0=1.0, y0=-1.0, sx=1.2, sy=1.2, theta=0.0)

    trains = []
    for rate_vec in (rate0, rate1):
        spikes_list = []
        for idx, t0 in enumerate(onsets):
            # Baseline [-0.2, 0.0] at 5 Hz; response [0.05, 0.25] at rate_vec[idx] Hz
            n_base = rng.poisson(5.0 * 0.2)
            n_resp = rng.poisson(rate_vec[idx] * 0.2)
            spikes_list.append(rng.uniform(t0 - 0.2, t0, size=n_base))
            spikes_list.append(rng.uniform(t0 + 0.05, t0 + 0.25, size=n_resp))
        trains.append(np.sort(np.concatenate(spikes_list)))

    single = map_rf_spikes(
        trains[0],
        onsets,
        x,
        y,
        response_window_s=(0.05, 0.25),
        baseline_window_s=(-0.2, 0.0),
        coord_unit="deg",
        n_permutations=100,
        rng=5,
    )
    assert isinstance(single, RFMapResult)
    assert single.significant is True
    assert single.center == pytest.approx((-1.0, 1.0), abs=0.4)

    multi = map_rf_spikes(
        trains,
        onsets,
        x,
        y,
        response_window_s=(0.05, 0.25),
        baseline_window_s=(-0.2, 0.0),
        coord_unit="deg",
        n_permutations=100,
        rng=5,
    )
    assert isinstance(multi, list) and len(multi) == 2
    assert multi[0].center == pytest.approx((-1.0, 1.0), abs=0.4)
    assert multi[1].center == pytest.approx((1.0, -1.0), abs=0.4)


def test_map_rf_continuous_1d_2d_and_grand_average():
    rng = np.random.default_rng(21)
    fs = 200.0
    gx = np.linspace(-2.0, 2.0, 5)
    gy = np.linspace(-2.0, 2.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 3)
    y = np.repeat(yy.ravel(), 3)
    onsets = np.arange(x.size, dtype=float) * 0.5 + 0.2
    n_samples = int((onsets[-1] + 0.3) * fs)

    amp_map = _rotated_gaussian(x, y, offset=0.0, amplitude=10.0, x0=1.0, y0=0.0, sx=1.0, sy=1.0, theta=0.0)
    sig = rng.normal(0.0, 0.2, size=(2, n_samples))
    for i, t0 in enumerate(onsets):
        s0 = int(round((t0 + 0.05) * fs))
        s1 = int(round((t0 + 0.15) * fs))
        sig[:, s0:s1] += amp_map[i]

    res_list = map_rf_continuous(
        sig,
        fs,
        onsets,
        x,
        y,
        response_window_s=(0.05, 0.15),
        baseline_window_s=(-0.1, 0.0),
        coord_unit="deg",
        signal_class="lfp",
        n_permutations=50,
        summary="mean",
        rng=3,
    )
    assert isinstance(res_list, list) and len(res_list) == 2
    assert all(r.significant and r.center == pytest.approx((1.0, 0.0), abs=0.25) for r in res_list)

    grand = map_rf_continuous(
        sig,
        fs,
        onsets,
        x,
        y,
        response_window_s=(0.05, 0.15),
        baseline_window_s=(-0.1, 0.0),
        coord_unit="deg",
        signal_class="lfp",
        n_permutations=50,
        summary="rms",
        grand_average=True,
        rng=3,
    )
    assert isinstance(grand, RFMapResult) and grand.significant is True


def test_rf_overlap_analytical_bhattacharyya_and_point():
    rf_a = {"center": (0.0, 0.0), "sigma": (1.0, 1.0), "angle_rad": 0.0, "coord_unit": "deg"}
    rf_b = {"center": (2.0, 0.0), "sigma": (1.0, 1.0), "angle_rad": 0.0, "coord_unit": "deg"}

    self_ov = rf_overlap(rf_a, rf_a)
    assert self_ov["bhattacharyya_coefficient"] == pytest.approx(1.0, abs=1e-12)
    assert self_ov["mahalanobis_distance"] == pytest.approx(0.0, abs=1e-12)

    shifted = rf_overlap(rf_a, rf_b)
    # Analytical: exp(-d^2 / (8 * sigma^2)) = exp(-4 / 8) = exp(-0.5)
    assert shifted["bhattacharyya_coefficient"] == pytest.approx(math.exp(-0.5), rel=1e-12)
    assert shifted["mahalanobis_distance"] == pytest.approx(2.0, rel=1e-12)
    assert shifted["within_n_sigma"] is True

    pt_in = rf_overlap(rf_a, (1.5, 0.0), n_sigma=2.0)
    pt_out = rf_overlap(rf_a, (3.0, 0.0), n_sigma=2.0)
    assert pt_in["within_n_sigma"] is True and pt_out["within_n_sigma"] is False

    with pytest.raises(ValueError, match="coord_unit"):
        rf_overlap(rf_a, {"center": (0.0, 0.0), "sigma": (1.0, 1.0), "angle_rad": 0.0, "coord_unit": "px"})


def test_plot_rf_map_heatmap_and_bubble():
    pytest.importorskip("plotly")
    gx = np.linspace(-3.0, 3.0, 7)
    gy = np.linspace(-3.0, 3.0, 7)
    xx, yy = np.meshgrid(gx, gy)
    x, y = np.repeat(xx.ravel(), 3), np.repeat(yy.ravel(), 3)
    resp = _rotated_gaussian(x, y, offset=1.0, amplitude=12.0, x0=0.5, y0=-0.5, sx=1.2, sy=0.8, theta=0.4)

    res_grid = jnwb.map_rf_grid(resp, x, y, coord_unit="deg", signal_class="spikes", n_permutations=0, baseline=None)
    c1 = jnwb.vis.PlotlyPublicationCanvas(rows=1, cols=1)
    jnwb.vis.plot_rf_map(c1, 0, 0, res_grid, stimulus_pos=(0.5, -0.5), title="Heatmap RF")
    trace_types_1 = [type(t).__name__ for t in c1.fig.data]
    assert "Heatmap" in trace_types_1 and trace_types_1.count("Scatter") == 6

    sizes = np.where(np.arange(x.size) % 2 == 0, 1.0, 3.0)
    res_bubble = jnwb.map_rf_grid(resp, x, y, sizes=sizes, coord_unit="deg", signal_class="lfp", n_permutations=0, baseline=None)
    c2 = jnwb.vis.PlotlyPublicationCanvas(rows=1, cols=1)
    jnwb.vis.plot_rf_map(c2, 0, 0, res_bubble, title="Bubble RF")
    trace_types_2 = [type(t).__name__ for t in c2.fig.data]
    assert "Heatmap" not in trace_types_2 and trace_types_2.count("Scatter") == 6


def test_2d_spatiotemporal_max_t_null_calibration_and_noiseless_lag():
    """B1 & B2: 2D max-T FWER control across lags + noiseless lag wins over noisy lags."""
    gx = np.linspace(-2.0, 2.0, 5)
    gy = np.linspace(-2.0, 2.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)

    rng = np.random.default_rng(77)
    n_probes = 80
    false_positives = 0
    for i in range(n_probes):
        noise_2d = rng.normal(0.0, 1.0, size=(x.size, 10))
        res = map_rf_grid(
            noise_2d, x, y, coord_unit="deg", signal_class="lfp",
            n_permutations=99, baseline=None, fit_gaussian=False, alpha=0.05, rng=500 + i,
        )
        assert res.lag_p_values is not None and res.lag_p_values.shape == (10,)
        if res.significant:
            false_positives += 1
    assert false_positives / n_probes <= 0.12

    # Noiseless lag 2 must beat noisy lag 0
    resp = rng.normal(0.0, 1.0, size=(x.size, 4))
    resp[:, 2] = _rotated_gaussian(x, y, offset=0.0, amplitude=5.0, x0=0.0, y0=0.0, sx=1.0, sy=1.0, theta=0.0)
    res_nl = map_rf_grid(
        resp, x, y, coord_unit="deg", signal_class="spikes",
        n_permutations=99, baseline=None, fit_gaussian=False, rng=1,
    )
    assert res_nl.peak_lag_idx == 2
    assert res_nl.significant is True


def test_volt_scale_lfp_permutation_is_scale_invariant():
    """B3: 1e-9 V^2 scale signals must not collapse permutation p-value to 1.0."""
    gx = np.linspace(-2.0, 2.0, 5)
    gy = np.linspace(-2.0, 2.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)
    sig = 1e-9 * _rotated_gaussian(x, y, offset=1.0, amplitude=10.0, x0=0.0, y0=0.0, sx=1.0, sy=1.0, theta=0.0)
    res = map_rf_grid(
        sig, x, y, coord_unit="deg", signal_class="lfp",
        n_permutations=99, baseline=None, fit_gaussian=True, rng=3,
    )
    assert res.significant is True
    assert res.p_value < 0.05


def test_45deg_square_grid_ellipse_uncertainty_and_collinear_guard():
    """B4, B6, M8, M9: 45/135 deg square-grid recovery, parameter SEs, and >=7 non-collinear guard."""
    gx = np.linspace(-4.0, 4.0, 9)
    gy = np.linspace(-4.0, 4.0, 9)
    xx, yy = np.meshgrid(gx, gy)
    rng = np.random.default_rng(19)
    for theta in (math.pi / 4.0, 3.0 * math.pi / 4.0):
        z = _rotated_gaussian(xx, yy, offset=2.0, amplitude=15.0, x0=0.0, y0=0.0, sx=2.0, sy=0.7, theta=theta)
        z_noisy = z + rng.normal(0.0, 0.3, size=z.shape)
        fit = fit_rf_gaussian_2d(z_noisy, gx, gy)
        assert fit["converged"] is True
        assert fit["sigma"][0] == pytest.approx(2.0, abs=0.25)
        assert fit["sigma"][1] == pytest.approx(0.7, abs=0.2)
        assert fit["angle_rad"] == pytest.approx(theta, abs=0.15)
        assert "center_se" in fit and all(np.isfinite(fit["center_se"]))
        assert "sigma_se" in fit and all(np.isfinite(fit["sigma_se"]))
        assert "bound_status" in fit
        assert fit["param_cov"].shape == (7, 7)

    # 6 points (<7) and 8 collinear points must return converged=False with NaN params
    fit_6 = fit_rf_gaussian_2d(np.arange(6.0), np.arange(6.0), np.array([0, 1, 0, 1, 0, 1], dtype=float))
    assert fit_6["converged"] is False and np.isnan(fit_6["amplitude"])

    col_x = np.linspace(-3.0, 3.0, 8)
    col_y = np.zeros_like(col_x)
    fit_col = fit_rf_gaussian_2d(np.exp(-0.5 * col_x ** 2), col_x, col_y)
    assert fit_col["converged"] is False and np.isnan(fit_col["amplitude"])


def test_multi_unit_fdr_and_multisize_spatial_null():
    """B5 & M7: Batch BH-FDR controls multi-unit false positives; flat size-tuned neuron stays null."""
    rng = np.random.default_rng(88)
    gx = np.linspace(-2.0, 2.0, 5)
    gy = np.linspace(-2.0, 2.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)
    sizes = np.where((np.arange(x.size) % 2) == 0, 1.0, 4.0)

    # Spatially flat, strongly size-tuned response -> spatial permutation stratified by size must NOT be significant
    flat_size = 10.0 * sizes + rng.normal(0.0, 0.5, size=x.size)
    res_sz = map_rf_grid(
        flat_size, x, y, sizes=sizes, coord_unit="deg", signal_class="spikes",
        n_permutations=99, baseline=None, fit_gaussian=False, rng=4,
    )
    assert res_sz.p_value > 0.05
    assert res_sz.location_sem is not None
    assert res_sz.sem_map is not None

    # 10 null channels + 1 tuned channel with BH-FDR
    fs = 200.0
    onsets = np.arange(x.size, dtype=float) * 0.4 + 0.2
    n_samples = int((onsets[-1] + 0.3) * fs)
    sig = rng.normal(0.0, 0.5, size=(11, n_samples))
    amp = _rotated_gaussian(x, y, offset=0.0, amplitude=5.0, x0=0.0, y0=0.0, sx=1.0, sy=1.0, theta=0.0)
    for i, t0 in enumerate(onsets):
        s0, s1 = int(round((t0 + 0.02) * fs)), int(round((t0 + 0.12) * fs))
        sig[0, s0:s1] += amp[i]
    res_fdr = map_rf_continuous(
        sig, fs, onsets, x, y,
        response_window_s=(0.02, 0.12), baseline_window_s=(-0.1, 0.0),
        coord_unit="deg", signal_class="lfp", n_permutations=299, rng=2,
    )
    assert res_fdr[0].q_value is not None and res_fdr[0].significant is True
    assert sum(1 for r in res_fdr[1:] if r.significant) == 0


def test_windows_start_s_list_spikes_coord_tol_and_overlap_point():
    """M11, M12, M13, M15: overlapping window refusal, start_s, list[float], coord_tol, point metric."""
    rng = np.random.default_rng(12)
    gx = np.linspace(-2.0, 2.0, 5)
    gy = np.linspace(-2.0, 2.0, 5)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 3)
    y = np.repeat(yy.ravel(), 3)
    # Jittered coordinates within 1e-6
    x_jit = x + rng.uniform(-5e-7, 5e-7, size=x.size)
    resp = _rotated_gaussian(x, y, offset=1.0, amplitude=8.0, x0=0.0, y0=0.0, sx=1.0, sy=1.0, theta=0.0)
    res_jit = map_rf_grid(
        resp, x_jit, y, coord_unit="deg", signal_class="spikes",
        n_permutations=19, baseline=None, coord_tol=1e-5, rng=1,
    )
    assert res_jit.grid_x.size == 5

    # Overlapping windows must be refused
    with pytest.raises(ValueError, match="overlap"):
        map_rf_spikes(
            [0.1, 0.2, 0.3], np.array([0.15]), np.array([0.0]), np.array([0.0]),
            response_window_s=(0.0, 0.2), baseline_window_s=(-0.1, 0.05),
            coord_unit="deg", n_permutations=0,
        )

    # Point target rf_overlap honors metric
    rf_a = {"center": (0.0, 0.0), "sigma": (1.0, 1.0), "angle_rad": 0.0, "coord_unit": "deg"}
    ov_m = rf_overlap(rf_a, (2.0, 0.0), metric="mahalanobis")
    assert ov_m["overlap"] == pytest.approx(2.0, rel=1e-12)
    assert ov_m["bhattacharyya_coefficient"] is None
    assert "normalized_density" in ov_m


def test_rf_nwb_end_to_end_and_continuous_1d_start_s_and_bootstrap():
    """M11, M14, M18: synthetic NWBFile end-to-end, 1D start_s, SpikeTrainsCSR unit_ids, bootstrap CI."""
    pynwb = pytest.importorskip("pynwb")
    from datetime import datetime, timezone
    from hdmf.common import DynamicTableRegion

    rng = np.random.default_rng(101)
    nwb = pynwb.NWBFile(
        session_description="Synthetic RF session",
        identifier="synth-rf-001",
        session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    nwb.add_trial_column(name="stim_x", description="horizontal deg")
    nwb.add_trial_column(name="stim_y", description="vertical deg")

    gx = np.linspace(-2.0, 2.0, 4)
    gy = np.linspace(-2.0, 2.0, 4)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 3)
    y = np.repeat(yy.ravel(), 3)
    onsets = np.arange(x.size, dtype=float) * 0.5 + 10.2
    for i, t0 in enumerate(onsets):
        nwb.add_trial(start_time=float(t0), stop_time=float(t0 + 0.2), stim_x=float(x[i]), stim_y=float(y[i]))

    rate = _rotated_gaussian(x, y, offset=5.0, amplitude=45.0, x0=-0.5, y0=0.5, sx=1.0, sy=0.8, theta=0.2)
    spikes = []
    for i, t0 in enumerate(onsets):
        n_sp = rng.poisson(rate[i] * 0.2)
        spikes.append(rng.uniform(t0, t0 + 0.2, size=n_sp))
    nwb.add_unit(id=42, spike_times=np.sort(np.concatenate(spikes)))

    # Read back via pynwb trials + jnwb.SpikeTrainsCSR.from_nwb
    trials_df = nwb.trials.to_dataframe()
    csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)
    res_nwb = map_rf_spikes(
        csr,
        trials_df["start_time"].to_numpy(),
        trials_df["stim_x"].to_numpy(),
        trials_df["stim_y"].to_numpy(),
        response_window_s=(0.0, 0.2),
        baseline_window_s=(-0.15, 0.0),
        coord_unit="deg",
        n_permutations=49,
        n_bootstrap=10,
        rng=7,
    )
    assert isinstance(res_nwb, list) and len(res_nwb) == 1
    assert res_nwb[0].unit_id == 42
    assert res_nwb[0].response_unit == "spikes/s"
    assert res_nwb[0].significant is True
    assert res_nwb[0].center_ci is not None

    # 1D continuous signal with non-zero start_s=10.0
    fs = 200.0
    n_samples = int((onsets[-1] - 10.0 + 0.4) * fs)
    sig_1d = rng.normal(0.0, 1e-6, size=n_samples)
    amp = 1e-4 * _rotated_gaussian(x, y, offset=0.0, amplitude=1.0, x0=0.5, y0=-0.5, sx=1.0, sy=1.0, theta=0.0)
    for i, t0 in enumerate(onsets):
        s0 = int(round((t0 - 10.0 + 0.02) * fs))
        s1 = int(round((t0 - 10.0 + 0.12) * fs))
        sig_1d[s0:s1] += amp[i]
    res_1d = map_rf_continuous(
        sig_1d, fs, onsets, x, y,
        response_window_s=(0.02, 0.12), baseline_window_s=(-0.1, 0.0),
        coord_unit="deg", signal_class="lfp", summary="power",
        start_s=10.0, n_permutations=49, rng=3,
    )
    assert isinstance(res_1d, RFMapResult)
    assert res_1d.significant is True
    assert res_1d.center == pytest.approx((0.5, -0.5), abs=0.4)
    del DynamicTableRegion


def test_group_stats_accepts_2d_return_inverse_numpy1():
    from jnwb.rf import _group_stats

    values = np.array([1.0, 3.0, 10.0, 14.0])
    inv_1d = np.array([0, 0, 1, 1], dtype=np.intp)
    inv_2d = inv_1d[:, None]
    counts = np.array([2, 2], dtype=np.intp)

    m1, s1, e1 = _group_stats(values, inv_1d, counts)
    m2, s2, e2 = _group_stats(values, inv_2d, counts)
    np.testing.assert_allclose(m2, m1)
    np.testing.assert_allclose(s2, s1)
    np.testing.assert_allclose(e2, e1)
