"""Tests for :func:`jnwb.connectivity.cross_frequency_directionality`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from jnwb import CrossFrequencyDirectionalityResult, cross_frequency_directionality


def _simulate_pac_lag(
    rng: np.random.Generator,
    *,
    n_trials: int,
    n_times: int,
    fs: float,
    lag_s: float,
    phase_band: tuple[float, float] = (5.0, 11.0),
    carrier_hz: float = 65.0,
    noise_std: float = 0.2,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate broadband low-freq rhythm and modulated high-freq burst shifted by ``lag_s``.

    ``lag_s > 0`` means low-frequency phase LEADS high-frequency amplitude envelope
    by ``lag_s`` seconds (expected ``cfd > 0``).
    """
    t = np.arange(n_times, dtype=np.float64) / fs
    lag_samp = round(lag_s * fs)
    # Build broadband multi-component theta signal across phase_band so phase slope is defined.
    freqs = np.linspace(phase_band[0], phase_band[1], 7)
    sig_low = np.zeros((n_trials, n_times), dtype=np.float64)
    sig_high = np.zeros((n_trials, n_times), dtype=np.float64)
    for m in range(n_trials):
        phases = rng.uniform(-np.pi, np.pi, size=freqs.size)
        theta = np.sum(np.cos(2.0 * np.pi * freqs[:, None] * t[None, :] + phases[:, None]), axis=0)
        theta /= float(np.std(theta))
        env_driver = np.roll(theta, lag_samp)
        mod = 1.0 + 0.7 * np.tanh(env_driver)
        gamma = mod * np.cos(2.0 * np.pi * carrier_hz * t + rng.uniform(-np.pi, np.pi))
        sig_low[m] = theta + noise_std * rng.normal(size=n_times)
        sig_high[m] = gamma + noise_std * rng.normal(size=n_times)
    return sig_low, sig_high


def test_positive_reverse_and_zero_lag_direction_oracles() -> None:
    fs = 500.0
    n_trials, n_times = 16, 1000
    rng = np.random.default_rng(101)

    # Low-frequency phase leads high-frequency amplitude by +24 ms -> cfd > 0
    low_pos, high_pos = _simulate_pac_lag(
        rng, n_trials=n_trials, n_times=n_times, fs=fs, lag_s=0.024
    )
    r_pos = cross_frequency_directionality(
        low_pos,
        fs,
        (4.0, 12.0),
        (45.0, 85.0),
        signal_amp=high_pos,
        nperseg=250,
        n_surrogates=49,
        surrogate_method="trial_shuffle",
        rng=7,
        signal_class=("lfp", "lfp"),
    )
    assert isinstance(r_pos, CrossFrequencyDirectionalityResult)
    assert r_pos.cfd > 0.2
    assert r_pos.jackknife_z > 3.0
    assert r_pos.p_value == pytest.approx(1.0 / 50.0)
    assert np.sum(r_pos.phase_slope_per_pair) == pytest.approx(r_pos.cfd, abs=1e-12)
    assert r_pos.diagnostics["bandwidth_sufficient"] is True
    assert r_pos.diagnostics["jackknife_unit"] == "trial"

    # Reverse: high-frequency amplitude leads low-frequency phase by 24 ms -> cfd < 0
    low_neg, high_neg = _simulate_pac_lag(
        rng, n_trials=n_trials, n_times=n_times, fs=fs, lag_s=-0.024
    )
    r_neg = cross_frequency_directionality(
        low_neg,
        fs,
        (4.0, 12.0),
        (45.0, 85.0),
        signal_amp=high_neg,
        nperseg=250,
        n_surrogates=49,
        surrogate_method="trial_shuffle",
        rng=8,
        signal_class=("lfp", "lfp"),
    )
    assert r_neg.cfd < -0.2
    assert r_neg.jackknife_z < -3.0
    assert r_neg.p_value == pytest.approx(1.0 / 50.0)

    # Zero-lag PAC negative control -> cfd near 0, non-significant
    low_z, high_z = _simulate_pac_lag(
        rng, n_trials=n_trials, n_times=n_times, fs=fs, lag_s=0.0
    )
    r_zero = cross_frequency_directionality(
        low_z,
        fs,
        (4.0, 12.0),
        (45.0, 85.0),
        signal_amp=high_z,
        nperseg=250,
        n_surrogates=49,
        surrogate_method="time_shift",
        rng=9,
        signal_class=("lfp", "lfp"),
    )
    assert abs(r_zero.cfd) < 0.08
    assert r_zero.p_value is not None and r_zero.p_value > 0.05

    # Within-site CFD (signal_amp=None) recovers positive lag too
    r_self = cross_frequency_directionality(
        low_pos + high_pos,
        fs,
        (4.0, 12.0),
        (45.0, 85.0),
        nperseg=250,
        n_surrogates=0,
        signal_class="lfp",
    )
    assert r_self.cfd > 0.2
    assert r_self.params["same_site"] is True


def test_null_fpr_calibration_both_methods_and_shared_erp_control() -> None:
    fs = 500.0
    rng = np.random.default_rng(2027)
    for method in ("time_shift", "trial_shuffle"):
        p_vals = []
        for s in range(20):
            x = rng.normal(size=(10, 600))
            y = rng.normal(size=(10, 600))
            r = cross_frequency_directionality(
                x, fs, (4.0, 12.0), (45.0, 85.0),
                signal_amp=y, nperseg=250, n_surrogates=49,
                surrogate_method=method, rng=100 + s, signal_class=("generic", "generic"),
            )
            assert r.p_value is not None
            p_vals.append(r.p_value)
        assert float(np.mean(np.asarray(p_vals) <= 0.05)) <= 0.15

    # Shared evoked ERP locked to trial onset should NOT trigger trial_shuffle
    t = np.arange(600, dtype=np.float64) / fs
    erp_low = np.exp(-0.5 * ((t - 0.4) / 0.12) ** 2) * np.sin(2.0 * np.pi * 8.0 * t)
    erp_high = (1.0 + 0.8 * np.exp(-0.5 * ((t - 0.45) / 0.12) ** 2)) * np.cos(
        2.0 * np.pi * 65.0 * t
    )
    x_erp = erp_low[None, :] + 0.4 * rng.normal(size=(16, 600))
    y_erp = erp_high[None, :] + 0.4 * rng.normal(size=(16, 600))
    r_erp = cross_frequency_directionality(
        x_erp, fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=y_erp, nperseg=250, n_surrogates=49,
        surrogate_method="trial_shuffle", rng=22, signal_class=("lfp", "lfp"),
    )
    assert r_erp.p_value is not None and r_erp.p_value > 0.05


def test_bandwidth_warning_scales_degenerate_1d_trim_rng_and_json() -> None:
    fs = 500.0
    rng = np.random.default_rng(55)
    low, high = _simulate_pac_lag(rng, n_trials=4, n_times=800, fs=fs, lag_s=0.02)

    # Narrow amp_band_hz (< 2 * phase_hi = 24 Hz) emits UserWarning
    with pytest.warns(UserWarning, match="narrower than"):
        r_nw = cross_frequency_directionality(
            low, fs, (4.0, 12.0), (55.0, 65.0),
            signal_amp=high, nperseg=250, n_surrogates=0, signal_class=("lfp", "lfp"),
        )
    assert r_nw.diagnostics["bandwidth_sufficient"] is False

    # Extreme scale invariance (1e-100 .. 1e100)
    r_base = cross_frequency_directionality(
        low, fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high, nperseg=250, edge_trim_samples=25,
        n_surrogates=19, rng=9, signal_class=("lfp", "lfp"),
    )
    for fac in (1e-100, 1e100):
        r_sc = cross_frequency_directionality(
            low * fac, fs, (4.0, 12.0), (45.0, 85.0),
            signal_amp=high * (1.0 / fac), nperseg=250, edge_trim_samples=25,
            n_surrogates=19, rng=9, signal_class=("lfp", "lfp"),
        )
        assert r_sc.cfd == pytest.approx(r_base.cfd, rel=1e-11, abs=1e-11)
        assert r_sc.p_value == r_base.p_value

    # 1-D single-trial uses segment jackknife + seed_entropy replay + JSON round-trip
    r_1d = cross_frequency_directionality(
        low[0], fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high[0], nperseg=200, n_surrogates=19, rng=None, signal_class=("lfp", "lfp"),
    )
    r_rep = cross_frequency_directionality(
        low[0], fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high[0], nperseg=200, n_surrogates=19,
        rng=r_1d.seed_entropy, signal_class=("lfp", "lfp"),
    )
    assert r_1d.diagnostics["jackknife_unit"] == "segment"
    assert r_1d.diagnostics["p_value_null"] == "coupling_independence"
    assert r_1d.p_value == r_rep.p_value
    assert r_1d.surrogate_mean == pytest.approx(r_rep.surrogate_mean, rel=1e-12)
    assert r_1d.surrogate_std == pytest.approx(r_rep.surrogate_std, rel=1e-12)
    assert r_1d["cfd"] == r_1d.cfd
    decoded = json.loads(json.dumps(r_1d.to_dict()))
    assert decoded["cfd"] == pytest.approx(r_1d.cfd, rel=1e-12)

    # n_surrogates == 0 -> None; n_surrogates == 1 -> NaN std/z
    r_zero_s = cross_frequency_directionality(
        low[0], fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high[0], nperseg=200, n_surrogates=0, signal_class=("lfp", "lfp"),
    )
    assert r_zero_s.p_value is None and r_zero_s.surrogate_mean is None
    assert r_zero_s.diagnostics["p_value_null"] is None
    r_one_s = cross_frequency_directionality(
        low[0], fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high[0], nperseg=200, n_surrogates=1, rng=5, signal_class=("lfp", "lfp"),
    )
    assert r_one_s.p_value in (0.5, 1.0)
    assert math.isnan(r_one_s.surrogate_std) and math.isnan(r_one_s.surrogate_z)

    # F1 regression: identical trials produce near-zero jackknife spread -> NaN, not ~1e11 z
    low_id = np.repeat(low[:1], 5, axis=0)
    high_id = np.repeat(high[:1], 5, axis=0)
    with pytest.warns(RuntimeWarning, match="round-off"):
        r_id = cross_frequency_directionality(
            low_id, fs, (4.0, 12.0), (45.0, 85.0),
            signal_amp=high_id, nperseg=250, n_surrogates=0, signal_class=("lfp", "lfp"),
        )
    assert r_id.diagnostics["jackknife_degenerate"] is True
    assert math.isnan(r_id.jackknife_se) and math.isnan(r_id.jackknife_z)

    # F2 regression: per-trial distinct non-dyadic constant offsets (0.3, 0.6) -> degenerate
    const_diff = np.vstack([np.full((2, 300), 0.3), np.full((2, 300), 0.6)])
    r_cd = cross_frequency_directionality(
        const_diff, fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=5, rng=0, signal_class="lfp"
    )
    assert r_cd.is_degenerate is True
    assert r_cd.diagnostics["degenerate_reason"] == "constant_phase_signal"
    assert math.isnan(r_cd.cfd)

    # F2 post-trim: edge-only transient trimmed away -> constant trimmed phase
    edge_only = np.full((4, 300), 0.3)
    edge_only[:, 0] = 5.0
    r_trim_c = cross_frequency_directionality(
        low[:4, :300], fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=edge_only, nperseg=250, n_surrogates=0, signal_class=("lfp", "lfp"),
    )
    assert r_trim_c.is_degenerate is False
    edge_trim = np.full((4, 300), 0.3)
    edge_trim[:, 0] = 5.0
    edge_trim[:, -1] = -5.0
    r_pt = cross_frequency_directionality(
        edge_trim, fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high[:4, :300], edge_trim_samples=10, n_surrogates=0, signal_class=("lfp", "lfp"),
    )
    assert r_pt.is_degenerate is True
    assert r_pt.diagnostics["degenerate_reason"] == "constant_trimmed_phase_signal"

    # F5: trial_shuffle with 2 <= n_trials < 7 emits RuntimeWarning
    with pytest.warns(RuntimeWarning, match="limited distinct permutations"):
        cross_frequency_directionality(
            low[:3], fs, (4.0, 12.0), (45.0, 85.0),
            signal_amp=high[:3], nperseg=250, n_surrogates=5,
            surrogate_method="trial_shuffle", rng=2, signal_class=("lfp", "lfp"),
        )

    # Constant phase or constant amp signal -> clean degenerate return
    r_const = cross_frequency_directionality(
        np.full((4, 300), 0.3), fs, (4.0, 12.0), (45.0, 85.0),
        n_surrogates=5, rng=0, signal_class="lfp",
    )
    assert r_const.is_degenerate is True
    assert r_const.diagnostics["degenerate_reason"] == "constant_phase_signal"
    assert math.isnan(r_const.cfd)
    assert math.isnan(r_const.p_value)

    # Constant amp signal -> degenerate
    r_ca = cross_frequency_directionality(
        low[:4], fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=np.full_like(high[:4], 0.3), n_surrogates=0, signal_class=("lfp", "lfp"),
    )
    assert r_ca.is_degenerate is True
    assert r_ca.diagnostics["degenerate_reason"] == "constant_amp_signal"

    # Overflow-safe scaling near float64 max (~1e308)
    r_hi = cross_frequency_directionality(
        low * 1e306, fs, (4.0, 12.0), (45.0, 85.0),
        signal_amp=high * 1e306, nperseg=250, edge_trim_samples=25,
        n_surrogates=0, signal_class=("lfp", "lfp"),
    )
    assert r_hi.cfd == pytest.approx(r_base.cfd, rel=1e-11, abs=1e-11)

    # F6: overlapping bands warn cleanly
    with pytest.warns(UserWarning, match="overlaps"):
        cross_frequency_directionality(
            low, fs, (4.0, 20.0), (15.0, 85.0),
            signal_amp=high, nperseg=250, n_surrogates=0, signal_class=("lfp", "lfp"),
        )


def test_invalid_inputs() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=(4, 400))
    fs = 500.0

    with pytest.raises(TypeError):
        cross_frequency_directionality(x, fs, (4.0, 12.0), (45.0, 85.0))
    with pytest.raises(ValueError, match="non-finite"):
        xb = x.copy()
        xb[0, 0] = np.nan
        cross_frequency_directionality(
            xb, fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="boolean"):
        cross_frequency_directionality(
            np.ones((2, 64), dtype=bool), fs, (4.0, 12.0), (45.0, 85.0),
            n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError, match="real numeric"):
        cross_frequency_directionality(
            x + 1j, fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="must be a 1-D or 2-D"):
        cross_frequency_directionality(
            pd.DataFrame(x), fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="must be a 1-D or 2-D"):
        cross_frequency_directionality(
            np.ma.masked_array(x, mask=np.zeros_like(x, dtype=bool)),
            fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError, match="does not match"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0), signal_amp=x[:2], n_surrogates=0, signal_class=("lfp", "lfp")
        )
    with pytest.raises(ValueError, match="phase_band_hz"):
        cross_frequency_directionality(
            x, fs, (0.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="amp_band_hz"):
        cross_frequency_directionality(
            x, fs, (10.0, 16.0), (8.0, 85.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="n_trials >= 2"):
        cross_frequency_directionality(
            x[0], fs, (4.0, 12.0), (45.0, 85.0),
            n_surrogates=5, surrogate_method="trial_shuffle", signal_class="lfp",
        )
    with pytest.raises(ValueError, match="FFT bin"):
        cross_frequency_directionality(
            x, fs, (6.0, 8.0), (45.0, 85.0), nperseg=32, n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="noverlap"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0), nperseg=64, noverlap=64, n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="trimming"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0), edge_trim_samples=195, n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="surrogate_method"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0),
            n_surrogates=0, surrogate_method="invalid", signal_class="lfp",
        )
    with pytest.raises(ValueError, match="signal_class"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0), signal_amp=x,
            n_surrogates=0, signal_class=("spikes", "lfp"),
        )
    for bad_obj in ("abc", b"abc", {"a": 1}, {1, 2}, np.zeros(1), np.zeros((2, 2, 20))):
        with pytest.raises(ValueError):
            cross_frequency_directionality(
                bad_obj, fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="generic"
            )
    with pytest.raises(ValueError, match="non-finite"):
        xi = x.copy()
        xi[0, 0] = np.inf
        cross_frequency_directionality(
            xi, fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="n_times >= 16"):
        cross_frequency_directionality(
            x[:, :10], fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="filter_order"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0), filter_order=0, n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError, match="n_surrogates"):
        cross_frequency_directionality(
            x, fs, (4.0, 12.0), (45.0, 85.0), n_surrogates=-1, signal_class="lfp"
        )
    with pytest.raises(ValueError):
        cross_frequency_directionality(
            x, 0.0, (4.0, 12.0), (45.0, 85.0), n_surrogates=0, signal_class="lfp"
        )
    with pytest.raises(ValueError):
        cross_frequency_directionality(
            x[:, :16], fs, (4.0, 12.0), (45.0, 85.0), filter_order=4, n_surrogates=0, signal_class="lfp"
        )
