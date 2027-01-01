"""Tests for wideband generalized phase and traveling-wave phase-gradient analysis."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb
from jnwb import GeneralizedPhaseResult, generalized_phase


def test_pure_sinusoid_1d_exact_phase_amplitude_and_frequency():
    fs = 1000.0
    n_t = 2000
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 12.0
    amp_true = 2.5
    phi0 = 0.4
    x = amp_true * np.cos(2.0 * np.pi * f0 * t + phi0)

    res = generalized_phase(
        x, fs, freq_range_hz=None, n_surrogates=0, rng=1, signal_class="lfp"
    )
    assert isinstance(res, GeneralizedPhaseResult)
    assert res.phase.shape == (n_t,)
    assert res.amplitude.shape == (n_t,)
    assert res.inst_freq_hz.shape == (n_t,)
    assert res.neg_freq_mask.shape == (n_t,)
    assert res.pgd is None
    assert res.mean_pgd is None
    assert res.p_value is None
    assert res.params["surrogate_scheme"] is None

    # Interior slice avoids finite-length Hilbert edge ripple
    sl = slice(200, n_t - 200)
    expected_phase = np.arctan2(
        np.sin(2.0 * np.pi * f0 * t[sl] + phi0),
        np.cos(2.0 * np.pi * f0 * t[sl] + phi0),
    )
    phase_err = np.abs(np.arctan2(np.sin(res.phase[sl] - expected_phase), np.cos(res.phase[sl] - expected_phase)))
    assert float(np.max(phase_err)) < 1e-2
    assert float(np.median(res.amplitude[sl])) == pytest.approx(amp_true, rel=1e-2)
    assert float(np.median(res.inst_freq_hz[sl])) == pytest.approx(f0, rel=1e-2)
    assert not np.any(res.neg_freq_mask[sl])


def test_negative_frequency_epoch_pchip_interpolation():
    """Superimposing a strong brief transient creates negative raw Hilbert frequency; PCHIP repairs it."""
    from scipy.signal import hilbert

    fs = 1000.0
    n_t = 2000
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 8.0
    carrier = np.cos(2.0 * np.pi * f0 * t)
    # Sub-dominant higher-frequency component (0 < a < 1) creates a genuine negative-frequency dip
    # during destructive interference: f_inst = f0 - (a/(1-a))*(f2 - f0) = 8 - (0.7/0.3)*20 = -38.7 Hz.
    burst = 0.7 * np.exp(-0.5 * ((t - 1.0) / 0.08) ** 2) * np.cos(2.0 * np.pi * 28.0 * t)
    x = carrier + burst

    raw_dtheta = np.diff(np.unwrap(np.angle(hilbert(x))))
    assert np.any(raw_dtheta[800:1200] < 0.0), "fixture must trigger a negative-frequency epoch"

    res = generalized_phase(
        x, fs, freq_range_hz=None, neg_freq_window_factor=3.0,
        n_surrogates=0, rng=2, signal_class="lfp",
    )
    assert np.any(res.neg_freq_mask[800:1200])
    assert res.diagnostics["neg_freq_fraction"] > 0.0
    # After PCHIP monotone interpolation across the dip, negative-frequency samples are repaired
    interp_idx = np.flatnonzero(res.neg_freq_mask[800:1200]) + 800
    assert np.all(res.inst_freq_hz[interp_idx[:-1]] >= -1e-9)


def test_1d_laminar_shaft_planar_traveling_wave_and_permutation_invariance():
    """Exact PGD=1.0, propagation direction (+/-1), speed, and position-order invariance on 1-D shaft."""
    fs = 1000.0
    n_t = 1200
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 10.0
    pitch_um = 100.0
    n_ch = 12
    z_um = np.arange(n_ch, dtype=np.float64) * pitch_um
    # True phase speed v = 10_000 um/s (= 0.01 m/s) -> k = 2*pi*f0 / v = 2*pi*10 / 10000 rad/um
    # Adjacent phase step k * dz = 2*pi*0.1 = 0.628 rad < pi (unaliased)
    v_true = 10_000.0
    k = 2.0 * np.pi * f0 / v_true
    X_fwd = np.cos(2.0 * np.pi * f0 * t[None, :] - k * z_um[:, None])
    X_rev = np.cos(2.0 * np.pi * f0 * t[None, :] + k * z_um[:, None])

    res_fwd = generalized_phase(
        X_fwd, fs, freq_range_hz=(5.0, 40.0), pitch_um=pitch_um,
        edge_trim_samples=150, n_surrogates=39, rng=7, signal_class="lfp",
    )
    res_rev = generalized_phase(
        X_rev, fs, freq_range_hz=(5.0, 40.0), pitch_um=pitch_um,
        edge_trim_samples=150, n_surrogates=0, rng=7, signal_class="lfp",
    )
    assert res_fwd.mean_pgd == pytest.approx(1.0, abs=1e-2)
    assert res_rev.mean_pgd == pytest.approx(1.0, abs=1e-2)
    assert float(np.median(res_fwd.direction[150:-150, 0])) == pytest.approx(1.0)
    assert float(np.median(res_rev.direction[150:-150, 0])) == pytest.approx(-1.0)
    assert res_fwd.median_speed == pytest.approx(v_true, rel=0.05)
    assert res_rev.median_speed == pytest.approx(v_true, rel=0.05)
    assert res_fwd.p_value == pytest.approx(1.0 / 40.0)
    assert res_fwd.params["position_unit"] == "um"

    # Permuting channels AND channel_positions together gives identical PGD, direction, and speed
    perm = np.random.default_rng(5).permutation(n_ch)
    res_perm = generalized_phase(
        X_fwd[perm], fs, freq_range_hz=(5.0, 40.0), channel_positions=z_um[perm],
        edge_trim_samples=150, n_surrogates=0, rng=7, signal_class="lfp",
    )
    np.testing.assert_allclose(res_perm.pgd[150:-150], res_fwd.pgd[150:-150], atol=1e-12)
    np.testing.assert_allclose(res_perm.direction[150:-150], res_fwd.direction[150:-150], atol=1e-12)
    np.testing.assert_allclose(res_perm.speed[150:-150], res_fwd.speed[150:-150], rtol=1e-12)


def test_2d_grid_planar_wave_direction_speed_and_radial_negative_control():
    """On a 4x4 grid, planar wave gives PGD=1.0, exact direction & speed; radial wave gives low PGD."""
    fs = 500.0
    n_t = 800
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 10.0
    gx, gy = np.meshgrid(np.arange(4, dtype=np.float64) * 400.0, np.arange(4, dtype=np.float64) * 400.0)
    pos = np.column_stack([gx.ravel(), gy.ravel()])  # (16, 2) in um

    # Planar wave propagating at angle theta = 37 degrees with speed 20,000 um/s
    theta_true = np.deg2rad(37.0)
    u_true = np.array([np.cos(theta_true), np.sin(theta_true)])
    v_true = 20_000.0
    k_vec = (2.0 * np.pi * f0 / v_true) * u_true
    X_planar = np.cos(2.0 * np.pi * f0 * t[None, :] - (pos @ k_vec)[:, None])

    res_p = generalized_phase(
        X_planar, fs, freq_range_hz=None, channel_positions=pos, position_unit="um",
        edge_trim_samples=100, n_surrogates=39, rng=11, signal_class="lfp",
    )
    assert res_p.mean_pgd == pytest.approx(1.0, abs=1e-3)
    mean_dir = np.mean(res_p.direction[100:-100], axis=0)
    mean_dir /= np.linalg.norm(mean_dir)
    np.testing.assert_allclose(mean_dir, u_true, atol=1e-2)
    assert res_p.median_speed == pytest.approx(v_true, rel=0.02)
    assert res_p.p_value == pytest.approx(1.0 / 40.0)
    assert res_p.diagnostics["spatial_mode"] == "nd"
    assert res_p.diagnostics["spatial_dim"] == 2

    # Radial expanding wave centered at grid center -> opposing gradients cancel -> low PGD
    center = np.mean(pos, axis=0)
    radii = np.linalg.norm(pos - center[None, :], axis=1)
    k_rad = 2.0 * np.pi * f0 / v_true
    X_rad = np.cos(2.0 * np.pi * f0 * t[None, :] - k_rad * radii[:, None])
    res_r = generalized_phase(
        X_rad, fs, freq_range_hz=None, channel_positions=pos, position_unit="um",
        edge_trim_samples=100, n_surrogates=0, rng=11, signal_class="lfp",
    )
    assert res_r.mean_pgd < 0.25


def test_negative_controls_synchronous_checkerboard_and_h0_null():
    fs = 500.0
    n_t = 600
    t = np.arange(n_t, dtype=np.float64) / fs
    n_ch = 8

    # 1. Zero-lag synchronous oscillation -> zero phase gradient -> PGD == 0, speed == NaN
    X_sync = np.tile(np.cos(2.0 * np.pi * 10.0 * t), (n_ch, 1))
    res_sync = generalized_phase(
        X_sync, fs, freq_range_hz=None, pitch_um=100.0,
        edge_trim_samples=50, n_surrogates=0, rng=3, signal_class="lfp",
    )
    assert res_sync.mean_pgd == pytest.approx(0.0, abs=1e-12)
    assert np.isnan(res_sync.median_speed)
    assert np.all(np.isnan(res_sync.direction[50:-50]))

    # 2. Alternating checkerboard phase (+0.5, -0.5, +0.5, -0.5, ...) on odd-interval shaft
    # Use 9 channels (8 intervals: +1, -1, +1, -1, +1, -1, +1, -1 -> exact sum 0!)
    alt_phi = np.where(np.arange(9) % 2 == 0, 0.0, 0.6)
    X_alt = np.cos(2.0 * np.pi * 10.0 * t[None, :] + alt_phi[:, None])
    res_alt = generalized_phase(
        X_alt, fs, freq_range_hz=None, pitch_um=100.0,
        edge_trim_samples=50, n_surrogates=0, rng=3, signal_class="lfp",
    )
    assert res_alt.mean_pgd == pytest.approx(0.0, abs=1e-2)

    # 3. Spatially independent noise (H0): spatial-shuffle p-value is not systematically small
    rng = np.random.default_rng(202)
    pvals = []
    for s in range(12):
        X_noise = rng.normal(size=(8, 400))
        r = generalized_phase(
            X_noise, fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
            edge_trim_samples=40, n_surrogates=39, rng=s, signal_class="generic",
        )
        pvals.append(r.p_value)
    assert 0.20 < float(np.mean(pvals)) < 0.85
    assert float(np.mean(np.array(pvals) <= 0.10)) <= 0.35


def test_3d_multitrial_reproducibility_scale_invariance_and_flat_zero_warnings():
    rng = np.random.default_rng(203)
    fs = 500.0
    n_t = 400
    t = np.arange(n_t, dtype=np.float64) / fs
    z = np.arange(6, dtype=np.float64) * 100.0
    wave = np.cos(2.0 * np.pi * 10.0 * t[None, :] - 0.004 * z[:, None])
    X_3d = np.stack([wave + 0.05 * rng.normal(size=wave.shape) for _ in range(3)], axis=0)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        r1 = generalized_phase(
            X_3d, fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
            edge_trim_samples=30, n_surrogates=19, rng=9, signal_class="lfp",
        )
        r2 = generalized_phase(
            X_3d, fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
            edge_trim_samples=30, n_surrogates=19, rng=r1.seed_entropy, signal_class="lfp",
        )
        assert r1.pgd.shape == (3, n_t)
        assert r1.direction.shape == (3, n_t, 1)
        assert r1.speed.shape == (3, n_t)
        assert r1.p_value == r2.p_value
        np.testing.assert_allclose(r1.phase, r2.phase)

        # Extreme signal scales (1e-160, 1e155, 1e307) preserve phase & PGD with zero warnings
        for scale in (1e-160, 1e155, 1e307):
            rs = generalized_phase(
                X_3d * scale, fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
                edge_trim_samples=30, n_surrogates=0, rng=9, signal_class="lfp",
            )
            np.testing.assert_allclose(rs.phase, r1.phase, atol=1e-10)
            np.testing.assert_allclose(rs.pgd, r1.pgd, atol=1e-10)
            np.testing.assert_allclose(rs.amplitude, r1.amplitude * scale, rtol=1e-10)

        # Extreme position scales (1e-150, 1e150) preserve PGD with zero warnings
        r_pos_huge = generalized_phase(
            X_3d[0], fs, freq_range_hz=None, channel_positions=z * 1e140,
            edge_trim_samples=30, n_surrogates=0, rng=9, signal_class="lfp",
        )
        assert np.isfinite(r_pos_huge.mean_pgd) and r_pos_huge.mean_pgd > 0.9

        # Flat all-zero trace -> finite zero phase/amp/PGD, NaN speed, zero warnings
        r_zero = generalized_phase(
            np.zeros((4, 100)), fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
            n_surrogates=0, rng=1, signal_class="lfp",
        )
        assert np.all(r_zero.phase == 0.0)
        assert r_zero.mean_pgd == 0.0
        assert np.isnan(r_zero.median_speed)

        # n_surrogates=1 yields NaN surrogate_pgd_std
        r_one = generalized_phase(
            X_3d[0], fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
            n_surrogates=1, rng=1, signal_class="lfp",
        )
        assert np.isnan(r_one.surrogate_pgd_std)

    # DictAccessMixin & deep-copy to_dict()
    assert r1["n_channels"] == 6
    d = r1.to_dict()
    d["params"]["freq_range_hz"].append(999.0)
    assert 999.0 not in r1.params["freq_range_hz"]


def test_input_validation_and_degenerate_geometry_refusals():
    rng = np.random.default_rng(204)
    X = rng.normal(size=(4, 100))

    # 2 channels on 1-D shaft would make PGD identically 1.0 (algebraically invariant!) -> refused
    with pytest.raises(ValueError, match="at least 3 channels"):
        generalized_phase(X[:2], 500.0, pitch_um=100.0, n_surrogates=0, signal_class="lfp")

    # 3 channels in 2-D (< D + 2 = 4) -> refused
    with pytest.raises(ValueError, match="at least 4 channels"):
        generalized_phase(
            X[:3], 500.0, channel_positions=np.array([[0, 0], [1, 0], [0, 1]], dtype=float),
            n_surrogates=0, signal_class="lfp",
        )

    # Collinear 2-D positions -> rank-deficient -> refused
    collinear = np.column_stack([np.arange(4, dtype=float), np.arange(4, dtype=float)])
    with pytest.raises(ValueError, match="rank-deficient"):
        generalized_phase(X, 500.0, channel_positions=collinear, n_surrogates=0, signal_class="lfp")

    # Duplicate 1-D positions -> refused
    with pytest.raises(ValueError, match="duplicate"):
        generalized_phase(X, 500.0, channel_positions=[0.0, 100.0, 100.0, 200.0], n_surrogates=0, signal_class="lfp")

    # Both channel_positions and pitch_um -> refused
    with pytest.raises(ValueError, match="not both"):
        generalized_phase(X, 500.0, channel_positions=[0, 1, 2, 3], pitch_um=100.0, n_surrogates=0, signal_class="lfp")

    # n_surrogates > 0 without positions -> refused
    with pytest.raises(ValueError, match="requires channel_positions or pitch_um"):
        generalized_phase(X, 500.0, n_surrogates=5, signal_class="lfp")

    # Invalid freq_range_hz, short trace, bool/complex, edge_trim, rng, omitted n_surrogates
    with pytest.raises(ValueError, match="freq_range_hz"):
        generalized_phase(X, 500.0, freq_range_hz=(40.0, 5.0), n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="too short"):
        generalized_phase(X[:, :12], 500.0, freq_range_hz=(5.0, 40.0), n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="bool"):
        generalized_phase(X > 0, 500.0, n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="complex"):
        generalized_phase(X + 1j, 500.0, n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="edge_trim_samples"):
        generalized_phase(X, 500.0, edge_trim_samples=50, n_surrogates=0, signal_class="lfp")
    with pytest.raises(TypeError):
        generalized_phase(X, 500.0, signal_class="lfp")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        generalized_phase(X, 500.0, n_surrogates=0, rng="bad", signal_class="lfp")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="signal_class"):
        generalized_phase(X, 500.0, n_surrogates=0, signal_class="invalid")
    assert hasattr(jnwb, "generalized_phase")
    assert hasattr(jnwb, "GeneralizedPhaseResult")


def test_right_edge_extrapolation_and_deep_dip_monotonicity():
    """Verify non-negative linear boundary extrapolation and deep-dip anchor expansion."""
    from jnwb.spectral._gp import _interpolate_trace_gp

    fs = 1000.0
    # 1. Right-edge negative dip: phase rises smoothly then dips at the final 4 samples
    theta = np.linspace(0.0, 2.0, 40)
    theta[36:] = theta[35] - np.array([0.2, 0.4, 0.6, 0.8])
    z = np.exp(1j * theta)
    ph, fr, mk, unint, n_ex = _interpolate_trace_gp(z, fs, win_fac=3.0)
    assert not unint
    assert n_ex == 4
    assert np.all(mk[36:])
    assert np.all(fr >= -1e-9), f"right-edge extrapolation reversed sign: min={fr.min()}"
    assert np.all(np.isfinite(ph))

    # 2. Deep interior dip whose drop (-1.2 rad) exceeds 3-sample recovery (+0.2 rad/step)
    theta2 = np.arange(30, dtype=np.float64) * 0.2
    theta2[10:] -= 1.4  # step drop of -1.2 at index 9->10; takes >6 steps to recover past theta2[9]
    z2 = np.exp(1j * theta2)
    ph2, fr2, mk2, unint2, _ = _interpolate_trace_gp(z2, fs, win_fac=3.0)
    assert not unint2
    assert np.any(mk2[10:16])
    assert np.all(fr2 >= -1e-9), f"deep dip expansion left negative freq: min={fr2.min()}"


def test_prime_length_non_5smooth_no_zero_pad_artifact():
    """Non-5-smooth prime length (1009) with freq_range_hz=None must have zero padding discontinuity."""
    fs = 1009.0
    n_t = 1009  # prime!
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 10.0  # exact 10 integer cycles over 1009 samples
    x = np.cos(2.0 * np.pi * f0 * t)
    res = generalized_phase(x, fs, freq_range_hz=None, n_surrogates=0, rng=1, signal_class="lfp")
    np.testing.assert_allclose(res.amplitude, 1.0, atol=1e-10)
    np.testing.assert_allclose(res.inst_freq_hz, f0, atol=1e-8)

    # Constant non-zero trace at prime length stays cleanly flat (zero Hilbert boxcar artifact)
    res_c = generalized_phase(np.full(n_t, 5.0), fs, freq_range_hz=None, n_surrogates=0, rng=1, signal_class="lfp")
    assert res_c.diagnostics["n_flat_traces"] == 1
    assert np.all(res_c.phase == 0.0)
    assert np.all(res_c.inst_freq_hz == 0.0)


def test_dead_flat_channels_beside_planar_wave_do_not_bias_pgd_or_speed():
    """Both constant non-zero (5.0) and all-zero (0.0) dead channels are masked cleanly."""
    fs = 500.0
    n_t = 600
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 10.0
    pitch_um = 100.0
    z_um = np.arange(8, dtype=np.float64) * pitch_um
    v_true = 10_000.0
    k = 2.0 * np.pi * f0 / v_true
    X = np.cos(2.0 * np.pi * f0 * t[None, :] - k * z_um[:, None])
    X_dead = X.copy()
    X_dead[2, :] = 5.0  # constant non-zero dead contact
    X_dead[5, :] = 0.0  # all-zero dead contact

    res = generalized_phase(
        X_dead, fs, freq_range_hz=(5.0, 40.0), pitch_um=pitch_um,
        edge_trim_samples=80, n_surrogates=19, rng=4, signal_class="lfp",
    )
    assert res.diagnostics["n_flat_traces"] == 2
    assert res.mean_pgd == pytest.approx(1.0, abs=1e-2)
    assert float(np.median(res.direction[80:-80, 0])) == pytest.approx(1.0)
    assert res.median_speed == pytest.approx(v_true, rel=0.05)


def test_extreme_1e308_mixed_dynamic_range_positions_edge_trim_and_sync_null():
    """Verify 1e308/1e-150/1e150/1e308 positions, mixed 1e308+1.0 range, edge trim, and sync p=1."""
    fs = 500.0
    n_t = 500
    t = np.arange(n_t, dtype=np.float64) / fs
    f0 = 10.0
    z = np.arange(6, dtype=np.float64) * 100.0
    wave = np.cos(2.0 * np.pi * f0 * t[None, :] - 0.004 * z[:, None])

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        # 1. Mixed dynamic range: channel 0 at 1e308, others at 1.0 -> per-trace scaling preserves all!
        X_mix = wave.copy()
        X_mix[0] *= 1e308
        r_mix = generalized_phase(
            X_mix, fs, freq_range_hz=(5.0, 40.0), pitch_um=100.0,
            edge_trim_samples=60, n_surrogates=0, rng=1, signal_class="lfp",
        )
        assert r_mix.diagnostics["n_flat_traces"] == 0
        assert r_mix.mean_pgd == pytest.approx(1.0, abs=1e-2)

        # 2. Extreme 1-D & 2-D positions (1e-150, 1e150, and +/-1e308) with zero warnings
        for pscale in (1e-150, 1e150):
            r_1d = generalized_phase(
                wave, fs, freq_range_hz=None, channel_positions=z * pscale,
                edge_trim_samples=40, n_surrogates=0, rng=1, signal_class="lfp",
            )
            assert r_1d.mean_pgd == pytest.approx(1.0, abs=1e-2)
        z_huge = np.array([-1.0, -0.6, -0.2, 0.2, 0.6, 1.0]) * 1e308
        r_huge_1d = generalized_phase(
            wave, fs, freq_range_hz=None, channel_positions=z_huge,
            edge_trim_samples=40, n_surrogates=0, rng=1, signal_class="lfp",
        )
        assert r_huge_1d.mean_pgd == pytest.approx(1.0, abs=1e-2)

        gx, gy = np.meshgrid(np.arange(3, dtype=float), np.arange(3, dtype=float))
        pos2d = np.column_stack([gx.ravel(), gy.ravel()])  # (9, 2)
        k2 = np.array([0.4, 0.3])
        w2 = np.cos(2.0 * np.pi * f0 * t[None, :] - (pos2d @ k2)[:, None])
        for pscale in (1e-150, 1e150, 1e308):
            r_2d = generalized_phase(
                w2, fs, freq_range_hz=None, channel_positions=(pos2d - 1.0) * pscale,
                edge_trim_samples=40, n_surrogates=0, rng=1, signal_class="lfp",
            )
            assert r_2d.mean_pgd == pytest.approx(1.0, abs=1e-2)

        # 3. Edge trimming excludes planted edge corruption from mean_pgd
        X_edge = wave.copy()
        rng = np.random.default_rng(7)
        X_edge[:, :40] = rng.normal(scale=5.0, size=(6, 40))
        X_edge[:, -40:] = rng.normal(scale=5.0, size=(6, 40))
        r_untrim = generalized_phase(
            X_edge, fs, freq_range_hz=None, pitch_um=100.0,
            edge_trim_samples=0, n_surrogates=0, rng=1, signal_class="lfp",
        )
        r_trim = generalized_phase(
            X_edge, fs, freq_range_hz=None, pitch_um=100.0,
            edge_trim_samples=80, n_surrogates=0, rng=1, signal_class="lfp",
        )
        assert r_trim.mean_pgd > r_untrim.mean_pgd + 0.05

        # 4. Synchronous wave with n_surrogates > 0 yields exact p_value == 1.0
        X_sync = np.tile(np.cos(2.0 * np.pi * f0 * t), (6, 1))
        r_sync = generalized_phase(
            X_sync, fs, freq_range_hz=None, pitch_um=100.0,
            edge_trim_samples=40, n_surrogates=19, rng=2, signal_class="lfp",
        )
        assert r_sync.mean_pgd == pytest.approx(0.0, abs=1e-12)
        assert r_sync.p_value == pytest.approx(1.0)

        # 5. Bool element inside freq_range_hz / channel_positions & pitch_um ignores position_unit=""
        r_pu = generalized_phase(
            wave, fs, freq_range_hz=None, pitch_um=100.0, position_unit="",
            n_surrogates=0, rng=1, signal_class="lfp",
        )
        assert r_pu.params["position_unit"] == "um"

    with pytest.raises(ValueError, match="bool"):
        generalized_phase(wave, fs, freq_range_hz=(True, 40.0), n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="bool"):
        generalized_phase(
            wave, fs, freq_range_hz=None, channel_positions=[True, 1.0, 2.0, 3.0, 4.0, 5.0],
            n_surrogates=0, signal_class="lfp",
        )
    with pytest.raises(ValueError, match="pitch_um"):
        generalized_phase(wave, fs, pitch_um=-10.0, n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="position_unit"):
        generalized_phase(wave, fs, channel_positions=z, position_unit="", n_surrogates=0, signal_class="lfp")

