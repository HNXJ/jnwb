"""Tests for Lempel-Ziv complexity (jnwb.spectral._lzc)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb.spectral._lzc import _lz76_count


def _kaspar_schuster_ref(seq: str) -> int:
    """Reference O(n^2) exhaustive LZ76 phrase counter (Kaspar & Schuster, 1987)."""
    n = len(seq)
    if n <= 1:
        return n
    c = 1
    l_idx = 1
    i = 0
    k = 1
    k_max = 1
    while True:
        if seq[i + k - 1] == seq[l_idx + k - 1]:
            k += 1
            if l_idx + k > n:
                c += 1
                break
        else:
            if k > k_max:
                k_max = k
            i += 1
            if i == l_idx:
                c += 1
                l_idx += k_max
                if l_idx + 1 > n:
                    break
                i = 0
                k = 1
                k_max = 1
            else:
                k = 1
    return c


def test_lz76_parser_matches_kaspar_schuster_reference():
    known = [
        ("0", 1),
        ("00", 2),
        ("01", 2),
        ("0010", 3),
        ("01010101", 3),
        ("00000000", 2),
        ("11111111", 2),
        ("001001001001", 3),
    ]
    for s, expected in known:
        b = bytes(int(ch) for ch in s)
        assert _lz76_count(b) == expected
        assert _lz76_count(b) == _kaspar_schuster_ref(s)

    rng = np.random.default_rng(123)
    for n in (4, 15, 64, 150, 300):
        arr = rng.integers(0, 2, size=n, dtype=np.uint8)
        s = "".join(str(int(x)) for x in arr)
        assert _lz76_count(arr.tobytes()) == _kaspar_schuster_ref(s)


def test_lzc_ordering_white_gt_ar1_gt_periodic_and_hilbert():
    rng = np.random.default_rng(42)
    n = 1024
    white = rng.standard_normal(n)
    ar1 = np.zeros(n, dtype=np.float64)
    for t in range(1, n):
        ar1[t] = 0.9 * ar1[t - 1] + rng.standard_normal()
    t_grid = np.linspace(0.0, 20.0 * np.pi, n, endpoint=False)
    periodic = np.sin(t_grid)

    r_w = jnwb.lempel_ziv_complexity(
        white, binarize="median", null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    r_ar = jnwb.lempel_ziv_complexity(
        ar1, binarize="median", null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    r_p = jnwb.lempel_ziv_complexity(
        periodic, binarize="median", null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    assert not r_w.is_degenerate
    assert 0.85 < r_w.lzc < 1.20
    assert r_w.lzc > r_ar.lzc > r_p.lzc
    assert r_p.lzc < 0.20

    # Pure unmodulated sinusoid has constant Hilbert envelope -> minimal complexity
    r_pe = jnwb.lempel_ziv_complexity(
        periodic, binarize="hilbert_median", null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    assert r_pe.diagnostics["n_constant_envelopes"] == 1
    assert r_pe.raw_count == 2.0

    # Amplitude-modulated sinusoid has meaningful envelope variation
    am = (1.0 + 0.5 * rng.standard_normal(n).cumsum() / 20.0) * np.sin(10.0 * t_grid)
    am_const = (1.0 + 0.6 * np.sin(0.5 * t_grid)) * np.sin(10.0 * t_grid)
    r_am = jnwb.lempel_ziv_complexity(
        am, binarize="hilbert_median", null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    r_am_c = jnwb.lempel_ziv_complexity(
        am_const, binarize="hilbert_median", null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    assert r_am.lzc > r_am_c.lzc


def test_lzc_multichannel_and_surrogates():
    rng = np.random.default_rng(7)
    n_ch, n = 6, 300
    indep = rng.standard_normal((n_ch, n))
    common = rng.standard_normal(n)
    sync = np.tile(common, (n_ch, 1))

    r_ind = jnwb.lempel_ziv_complexity(
        indep, multichannel=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    r_syn = jnwb.lempel_ziv_complexity(
        sync, multichannel=True, null_method="time_shuffle", n_surrogates=0,
        signal_class="lfp",
    )
    assert r_ind.sequence_length == n_ch * n
    assert r_syn.lzc < r_ind.lzc * 0.5

    # Batched 3-D multichannel with shared-phase FT surrogate
    ar_batch = np.zeros((3, 4, 256), dtype=np.float64)
    for tr in range(3):
        base = rng.standard_normal(256)
        for t in range(1, 256):
            base[t] = 0.85 * base[t - 1] + rng.standard_normal()
        ar_batch[tr] = np.tile(base, (4, 1)) + 0.05 * rng.standard_normal((4, 256))

    r_ts = jnwb.lempel_ziv_complexity(
        ar_batch, multichannel=True, null_method="time_shuffle", n_surrogates=19,
        rng=11, signal_class="lfp",
    )
    assert r_ts.p_value is not None and r_ts.p_value <= 0.10
    assert r_ts.z_score is not None and r_ts.z_score < -2.0
    assert r_ts.diagnostics["n_valid_surrogates"] == 19

    # Shared-phase FT surrogate preserves linear coherence and power spectrum
    r_ft = jnwb.lempel_ziv_complexity(
        ar_batch, multichannel=True, null_method="phase_randomization", n_surrogates=19,
        rng=11, signal_class="lfp",
    )
    assert r_ft.p_value is not None and 0.0 < r_ft.p_value <= 1.0
    assert r_ft.seed_entropy == r_ft.params["surrogate_seed_entropy"]

    # Shared-phase FT killing test: identical channels remain synchronous under shared
    # random phases (surrogate LZc stays far below independent-channel noise).
    r_syn_ft = jnwb.lempel_ziv_complexity(
        sync, multichannel=True, null_method="phase_randomization", n_surrogates=19,
        rng=5, signal_class="lfp",
    )
    assert r_syn_ft.surrogate_mean is not None
    assert r_syn_ft.surrogate_mean < r_ind.lzc * 0.5

    # Odd n_samples with phase_randomization, partially flat multichannel trial,
    # and n_surrogates=1 (NaN surrogate_std).
    odd_mc = np.vstack([np.full(255, 2.0), rng.standard_normal((2, 255))])
    r_odd = jnwb.lempel_ziv_complexity(
        odd_mc, multichannel=True, null_method="phase_randomization", n_surrogates=5,
        rng=3, signal_class="lfp",
    )
    assert r_odd.diagnostics["n_flat_channels"] == 1
    assert r_odd.diagnostics["n_valid_surrogates"] == 5
    assert np.isfinite(r_odd.lzc)

    r_one = jnwb.lempel_ziv_complexity(
        odd_mc[1:], multichannel=True, null_method="time_shuffle", n_surrogates=1,
        rng=3, signal_class="lfp",
    )
    assert r_one.surrogate_std is not None and np.isnan(r_one.surrogate_std)
    assert r_one.z_score is not None and np.isnan(r_one.z_score)

    # hilbert_median under extreme scale and phase_randomization
    t_h = np.linspace(0.0, 20.0 * np.pi, 255, endpoint=False)
    am_h = (1.0 + 0.5 * rng.standard_normal(255).cumsum() / 15.0) * np.sin(6.0 * t_h)
    r_hb1 = jnwb.lempel_ziv_complexity(
        am_h, binarize="hilbert_median", null_method="phase_randomization",
        n_surrogates=5, rng=17, signal_class="lfp",
    )
    r_hb2 = jnwb.lempel_ziv_complexity(
        am_h * 1e200, binarize="hilbert_median", null_method="phase_randomization",
        n_surrogates=5, rng=17, signal_class="lfp",
    )
    assert r_hb1.lzc == r_hb2.lzc
    assert r_hb1.p_value == r_hb2.p_value

    # Replay reproducibility
    r_ft2 = jnwb.lempel_ziv_complexity(
        ar_batch, multichannel=True, null_method="phase_randomization", n_surrogates=19,
        rng=r_ft.seed_entropy, signal_class="lfp",
    )
    assert r_ft["lzc"] == r_ft2["lzc"]
    assert r_ft["p_value"] == r_ft2["p_value"]
    parsed = json.loads(json.dumps(r_ft.to_dict(), allow_nan=False))
    assert parsed["lzc"] == pytest.approx(r_ft.lzc)


def test_lzc_degenerate_extreme_scales_and_sterbenz():
    # All-flat 2-D input
    r_flat = jnwb.lempel_ziv_complexity(
        np.full((2, 64), 3.0), null_method="time_shuffle", n_surrogates=9,
        rng=0, signal_class="lfp",
    )
    assert r_flat.is_degenerate
    assert r_flat.n_active_trials == 0
    assert np.isnan(r_flat.lzc)
    assert np.isnan(r_flat.p_value)
    assert r_flat.diagnostics["reason"] == "all_trials_flat"

    # Mixed flat + active trial
    rng = np.random.default_rng(19)
    mixed = np.vstack([np.full(128, 5.0), rng.standard_normal(128)])
    r_mix = jnwb.lempel_ziv_complexity(
        mixed, null_method="time_shuffle", n_surrogates=0, signal_class="lfp",
    )
    assert not r_mix.is_degenerate
    assert r_mix.n_active_trials == 1
    assert np.isnan(r_mix.per_trial_lzc[0])
    assert np.isfinite(r_mix.per_trial_lzc[1])

    # Extreme scales (1e±200, ±1.5e308) and Sterbenz offset (1e8 + 1e-7)
    base = rng.standard_normal(256)
    r_base = jnwb.lempel_ziv_complexity(
        base, null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    for scale in (1e-200, 1e200):
        r_s = jnwb.lempel_ziv_complexity(
            base * scale, null_method="time_shuffle", n_surrogates=0,
            signal_class="generic",
        )
        assert r_s.lzc == r_base.lzc

    r_big = jnwb.lempel_ziv_complexity(
        np.where(base >= 0.0, 1.5e308, -1.5e308),
        null_method="time_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_big.is_degenerate
    assert np.isfinite(r_big.lzc)

    # Compare against the exact IEEE-754 quantized waveform after subtracting 1e8,
    # since float64 ULP at 1e8 (~1.5e-8) already rounds 1e-7 * base before scaling.
    x_off = 1e8 + 1e-7 * base
    r_off = jnwb.lempel_ziv_complexity(
        x_off, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    r_off_ref = jnwb.lempel_ziv_complexity(
        x_off - 1e8, null_method="time_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_off.lzc == r_off_ref.lzc


def test_lzc_validation_errors():
    x = np.random.default_rng(0).standard_normal(64)
    with pytest.raises(TypeError):
        jnwb.lempel_ziv_complexity(x)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.lempel_ziv_complexity(
            x, null_method="time_shuffle", n_surrogates=0, rng=1.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x, binarize="bad", null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x, null_method="bad", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x, null_method="time_shuffle", n_surrogates=-1)
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x, null_method="time_shuffle", n_surrogates=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x, multichannel=1, null_method="time_shuffle", n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x[:3], null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(x, multichannel=True, null_method="time_shuffle", n_surrogates=0)
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(
            np.ones((1, 32)), multichannel=True, null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(
            np.ma.array(x), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(
            pd.DataFrame({"a": x}), null_method="time_shuffle", n_surrogates=0,
        )
    with pytest.raises(ValueError):
        jnwb.lempel_ziv_complexity(
            x.astype(np.complex128), null_method="time_shuffle", n_surrogates=0,
        )
    bad = x.copy()
    bad[0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.lempel_ziv_complexity(bad, null_method="time_shuffle", n_surrogates=0)
