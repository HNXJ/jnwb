"""Tests for kuramoto_metastability (jnwb.connectivity._kuramoto)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb.connectivity import KuramotoMetastabilityResult, kuramoto_metastability


def test_analytical_phase_identities_and_two_state_switching():
    n_ch, n_t = 6, 200

    # Identical phases -> synchrony == 1.0, metastability == 0.0.
    t = np.linspace(0.0, 2.0 * math.pi, n_t, endpoint=False)
    phi_locked = np.broadcast_to(t[np.newaxis, :], (n_ch, n_t)).copy()
    r_lock = kuramoto_metastability(
        phi_locked, input_type="phase", null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    assert isinstance(r_lock, KuramotoMetastabilityResult)
    assert not r_lock.is_degenerate
    assert r_lock.synchrony == pytest.approx(1.0, abs=1e-12)
    assert r_lock.metastability == pytest.approx(0.0, abs=1e-12)
    assert r_lock.order_parameter.shape == (1, n_t)
    assert r_lock.mean_phase.shape == (1, n_t)
    expected_phase = np.angle(np.exp(1j * t))
    np.testing.assert_allclose(r_lock.mean_phase[0], expected_phase, atol=1e-12)
    assert r_lock.params["signal_class"] == "generic"
    assert r_lock.p_synchrony is None and r_lock.p_metastability is None

    # Evenly spaced phases 2*pi*j/N -> synchrony == 0.0, metastability == 0.0.
    offsets = (2.0 * math.pi * np.arange(n_ch) / n_ch)[:, np.newaxis]
    phi_splay = offsets + t[np.newaxis, :]
    r_splay = kuramoto_metastability(
        phi_splay, input_type="phase", null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    assert r_splay.synchrony == pytest.approx(0.0, abs=1e-12)
    assert r_splay.metastability == pytest.approx(0.0, abs=1e-12)

    # Half time locked (R=1), half time splay (R=0) -> sync=0.5, meta=0.5 (ddof=0).
    phi_sw = np.concatenate([phi_locked[:, :100], phi_splay[:, :100]], axis=1)
    r_sw = kuramoto_metastability(
        phi_sw, input_type="phase", null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    assert r_sw.synchrony == pytest.approx(0.5, abs=1e-12)
    assert r_sw.metastability == pytest.approx(0.5, abs=1e-12)


def test_shanahan_chimera_and_community_metastability():
    n_t = 120
    # 2 communities of 4 channels each: static chimera (comm 0 R=1, comm 1 R=0).
    locked = np.zeros((4, n_t))
    splay = np.broadcast_to((2.0 * math.pi * np.arange(4) / 4.0)[:, np.newaxis], (4, n_t)).copy()
    phi_chim = np.concatenate([locked, splay], axis=0)
    groups = ["A", "A", "A", "A", "B", "B", "B", "B"]
    r_chim = kuramoto_metastability(
        phi_chim, input_type="phase", groups=groups, null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    assert r_chim.community_labels == ["A", "B"]
    assert r_chim.chimera_index == pytest.approx(0.25, abs=1e-12)
    assert r_chim.community_metastability == pytest.approx(0.0, abs=1e-12)

    # Alternating chimera: first half (A=1, B=0), second half (A=0, B=1).
    phi_alt = np.concatenate([
        np.concatenate([locked[:, :60], splay[:, :60]], axis=0),
        np.concatenate([splay[:, :60], locked[:, :60]], axis=0),
    ], axis=1)
    r_alt = kuramoto_metastability(
        phi_alt, input_type="phase", groups=groups, null_method="circular_shift",
        n_surrogates=29, rng=7, signal_class="generic",
    )
    assert r_alt.chimera_index == pytest.approx(0.25, abs=1e-12)
    assert r_alt.community_metastability == pytest.approx(0.25, abs=1e-12)
    assert r_alt.p_chimera is not None and 0.0 < r_alt.p_chimera <= 1.0
    assert r_alt.surrogate_summary["n_valid_chimera"] == 29

    # Brute-force check on random 3-trial, 3-community phase data.
    rng = np.random.default_rng(19)
    phi_rnd = rng.uniform(-math.pi, math.pi, size=(3, 9, 40))
    g3 = [0, 0, 0, 1, 1, 1, 2, 2, 2]
    res3 = kuramoto_metastability(
        phi_rnd, input_type="phase", groups=g3, null_method="trial_shuffle",
        n_surrogates=0, signal_class="generic",
    )
    r_bf = np.empty((3, 3, 40))
    for k in range(3):
        for c in range(3):
            sl = phi_rnd[k, 3 * c:3 * c + 3, :]
            r_bf[k, c] = np.abs(np.mean(np.exp(1j * sl), axis=0))
    assert res3.community_metastability == pytest.approx(
        float(np.mean(np.var(r_bf, axis=-1, ddof=0))), abs=1e-12
    )
    assert res3.chimera_index == pytest.approx(
        float(np.mean(np.var(r_bf, axis=1, ddof=0))), abs=1e-12
    )


def test_rayleigh_finite_n_null_reference():
    rng = np.random.default_rng(42)
    n_ch = 64
    phi = rng.uniform(-math.pi, math.pi, size=(12, n_ch, 150))
    res = kuramoto_metastability(
        phi, input_type="phase", null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    expected_sync = math.sqrt(math.pi / 4.0) / math.sqrt(n_ch)
    expected_meta = math.sqrt((1.0 - math.pi / 4.0) / n_ch)
    assert res.diagnostics["rayleigh_synchrony_ref"] == pytest.approx(expected_sync, abs=1e-12)
    assert res.diagnostics["rayleigh_metastability_ref"] == pytest.approx(expected_meta, abs=1e-12)
    assert res.synchrony == pytest.approx(expected_sync, abs=0.01)
    assert res.metastability == pytest.approx(expected_meta, abs=0.01)


def test_signal_locked_metastable_and_uncoupled_surrogates():
    fs = 250.0
    n_trials, n_ch, n_t = 6, 4, 500
    t = np.arange(n_t) / fs

    # Locked 15 Hz sinusoids with fixed phase offsets and independent additive noise.
    rng = np.random.default_rng(101)
    base_phase = 2.0 * math.pi * 15.0 * t[np.newaxis, :] + rng.uniform(0, 2 * math.pi, (n_trials, 1))
    jitter = 0.08 * rng.standard_normal((n_trials, n_ch, n_t))
    sig_locked = np.sin(base_phase[:, np.newaxis, :] + 0.05 * np.arange(n_ch)[np.newaxis, :, np.newaxis]) + jitter
    for method in ("circular_shift", "trial_shuffle", "phase_randomization"):
        r = kuramoto_metastability(
            sig_locked, fs=fs, band_hz=(10.0, 20.0), edge_trim_s=0.1,
            null_method=method, n_surrogates=39, rng=5, signal_class="lfp",
        )
        assert not r.is_degenerate
        assert r.synchrony > 0.90
        assert r.p_synchrony <= 0.05
        assert r.params["signal_class"] == "lfp"
        assert r.params["surrogate_scheme"] == method
        assert r.params["surrogate_seed_entropy"] == r.seed_entropy
    # Odd-length phase randomization and n_surrogates=1 -> z_* is NaN.
    r_odd = kuramoto_metastability(
        sig_locked[:, :, :-1], fs=fs, band_hz=(10.0, 20.0), edge_trim_s=0.1,
        null_method="phase_randomization", n_surrogates=1, rng=5, signal_class="lfp",
    )
    assert not r_odd.is_degenerate
    assert r_odd.surrogate_summary["n_valid_synchrony"] == 1
    assert math.isnan(r_odd.z_synchrony) and math.isnan(r_odd.z_metastability)

    # Metastable phase-slipping oscillators: alternating locked and shifted episodes.
    phi_drift = np.broadcast_to(base_phase[:, np.newaxis, :], (n_trials, n_ch, n_t)).copy()
    slip = np.linspace(0.0, 2.0 * math.pi, 200)
    for j in range(n_ch):
        phi_drift[:, j, 150:350] += (j / n_ch) * slip[np.newaxis, :]
    sig_meta = np.sin(phi_drift)
    r_meta = kuramoto_metastability(
        sig_meta, fs=fs, band_hz=(10.0, 20.0), edge_trim_s=0.1,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    r_pure = kuramoto_metastability(
        np.sin(np.broadcast_to(base_phase[:, np.newaxis, :], (n_trials, n_ch, n_t))),
        fs=fs, band_hz=(10.0, 20.0), edge_trim_s=0.1,
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    assert r_meta.metastability > r_pure.metastability + 0.15

    # Uncoupled independent noise across 5 seeds should not systematically reject.
    p_vals = []
    for seed in range(5):
        noise = np.random.default_rng(200 + seed).standard_normal((5, 4, 300))
        rn = kuramoto_metastability(
            noise, fs=fs, band_hz=(10.0, 25.0), edge_trim_s=0.05,
            null_method="trial_shuffle", n_surrogates=39, rng=seed, signal_class="generic",
        )
        p_vals.append(rn.p_synchrony)
    assert sum(p <= 0.05 for p in p_vals) <= 2


def test_scale_offset_modulo_invariance_and_edge_cases():
    rng = np.random.default_rng(33)
    x = rng.standard_normal((2, 4, 200))
    r_ref = kuramoto_metastability(
        x, fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=0.04,
        null_method="circular_shift", n_surrogates=5, rng=11, signal_class="lfp",
    )
    for scale, offset in ((1e-200, 0.0), (1e200, 0.0), (1.0, 1e8)):
        r_sc = kuramoto_metastability(
            x * scale + offset, fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=0.04,
            null_method="circular_shift", n_surrogates=5, rng=11, signal_class="lfp",
        )
        tol = 1e-6 if offset else 1e-12
        assert r_sc.synchrony == pytest.approx(r_ref.synchrony, abs=tol)
        assert r_sc.metastability == pytest.approx(r_ref.metastability, abs=tol)
    # Huge DC offset relative to signal amplitude: zero internal loss beyond caller quantization.
    x_huge_off = x * 1e-7 + 1e8
    r_ho = kuramoto_metastability(
        x_huge_off, fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=0.04,
        null_method="circular_shift", n_surrogates=5, rng=11, signal_class="lfp",
    )
    r_ho_ref = kuramoto_metastability(
        x_huge_off - x_huge_off[:, :, 0:1], fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=0.04,
        null_method="circular_shift", n_surrogates=5, rng=11, signal_class="lfp",
    )
    assert r_ho.synchrony == pytest.approx(r_ho_ref.synchrony, abs=1e-12)
    assert r_ho.metastability == pytest.approx(r_ho_ref.metastability, abs=1e-12)

    # Modulo-2pi phase invariance.
    phi = rng.uniform(-math.pi, math.pi, size=(3, 100))
    shifts = (2.0 * math.pi * rng.integers(-10, 10, size=(3, 100)))
    r_p1 = kuramoto_metastability(
        phi, input_type="phase", null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    r_p2 = kuramoto_metastability(
        phi + shifts, input_type="phase", null_method="circular_shift",
        n_surrogates=0, signal_class="generic",
    )
    assert r_p1.synchrony == pytest.approx(r_p2.synchrony, abs=1e-12)
    assert r_p1.metastability == pytest.approx(r_p2.metastability, abs=1e-12)

    # Constant channel excluded; <2 active channels -> degenerate; <2 multi-ch groups -> skip.
    x_mix = x[0].copy()
    x_mix[3] = 5.0
    r_mix = kuramoto_metastability(
        x_mix, fs=250.0, band_hz=(10.0, 25.0), groups=["A", "A", "B", "B"],
        null_method="circular_shift", n_surrogates=0, signal_class="lfp",
    )
    assert not r_mix.is_degenerate
    assert r_mix.n_active_channels == 3
    assert r_mix.diagnostics["inactive_channels"] == [3]
    assert r_mix.chimera_index is None
    assert r_mix.diagnostics["community_skipped_reason"] == "insufficient_multi_channel_communities"

    r_deg = kuramoto_metastability(
        np.full((3, 120), 2.5), fs=250.0, band_hz=(10.0, 25.0),
        null_method="circular_shift", n_surrogates=10, signal_class="lfp",
    )
    assert r_deg.is_degenerate and math.isnan(r_deg.synchrony)
    assert r_deg.diagnostics["reason"] == "insufficient_active_channels"

    # Extreme alternating ±1.5e308 must prescale before subtracting sample 0 (no overflow).
    t_ex = np.linspace(0.0, 8.0 * math.pi, 200)
    x_ext = np.stack([
        1.5e308 * np.sin(t_ex),
        1.5e308 * np.sin(t_ex + 0.1),
        1.5e308 * np.sin(t_ex + 0.2),
    ], axis=0)
    r_ext = kuramoto_metastability(
        x_ext, fs=250.0, band_hz=(5.0, 25.0), edge_trim_s=0.04,
        null_method="circular_shift", n_surrogates=0, signal_class="generic",
    )
    assert not r_ext.is_degenerate and r_ext.synchrony > 0.95

    # JSON round-trip & seed_entropy replay.
    r_rep = kuramoto_metastability(
        x, fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=0.04,
        null_method="circular_shift", n_surrogates=5, rng=r_ref.seed_entropy, signal_class="lfp",
    )
    assert r_rep.p_synchrony == r_ref.p_synchrony
    assert r_rep.surrogate_summary == r_ref.surrogate_summary
    payload = json.dumps(r_ref.to_dict(), allow_nan=False)
    assert json.loads(payload)["n_active_channels"] == 4


def test_validation_refusals():
    rng = np.random.default_rng(1)
    ok = rng.standard_normal((3, 120))

    bad_calls = [
        lambda: kuramoto_metastability(pd.DataFrame(ok), fs=250.0, band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(np.ma.masked_array(ok), fs=250.0, band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok.astype(bool), fs=250.0, band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok + 1j, fs=250.0, band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok[:1], fs=250.0, band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok[:, :20], fs=250.0, band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok, fs=250.0, band_hz=(25.0, 10.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok, fs=250.0, band_hz=(10.0, 130.0), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok, input_type="phase", band_hz=(10.0, 25.0), null_method="circular_shift", n_surrogates=0, signal_class="generic"),
        lambda: kuramoto_metastability(ok, input_type="phase", null_method="phase_randomization", n_surrogates=0, signal_class="generic"),
        lambda: kuramoto_metastability(ok, fs=250.0, band_hz=(10.0, 25.0), null_method="trial_shuffle", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok, fs=250.0, band_hz=(10.0, 25.0), edge_trim_s=1e308, null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
        lambda: kuramoto_metastability(ok, fs=250.0, band_hz=(10.0, 25.0), groups=pd.Series(["a", "a", "b"]), null_method="circular_shift", n_surrogates=0, signal_class="lfp"),
    ]
    for fn in bad_calls:
        with pytest.raises(ValueError):
            fn()


def test_cold_import_isolated():
    repo_root = str(Path(jnwb.__file__).resolve().parent.parent)
    code = (
        f"import sys; sys.path.insert(0, {repo_root!r}); "
        "import jnwb.connectivity._kuramoto as m; assert hasattr(m, 'kuramoto_metastability')"
    )
    res = subprocess.run(
        [sys.executable, "-I", "-c", code],
        check=False, capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stderr
