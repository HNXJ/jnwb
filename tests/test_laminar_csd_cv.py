"""Regression tests and doc check for laminar CSD/depth alignment edge cases.

Covers three failure modes documented in ``docs/laminar_csd_alignment.md``:
1. Agranular / dysgranular profiles without a canonical granular layer-4 sink.
2. Folded sulci, bad-contact gaps, and inverted (deep-first) shaft orientations.
3. Spatial AR(1) autocorrelation leakage under random-contact vs spatial-block CV.
"""

from __future__ import annotations

import pathlib

import numpy as np
import pytest
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, KFold

from jnwb.laminar import vflip2, zflip
from jnwb.laminar_curation import evoked_csd_sink

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_agranular_flat_profile_and_null_probes_are_rejected():
    """Flat agranular PSDs are refused by vflip2, and FWER-corrected evoked_csd_sink
    rejects spurious sinks on zero-signal probes."""
    freqs = np.linspace(1.0, 150.0, 300)
    flat_psd = np.ones((24, freqs.size))
    res_vflip = vflip2(flat_psd, freqs, contact_spacing_um=100.0)
    assert not res_vflip.accepted

    rng = np.random.default_rng(12345)
    times_ms = np.linspace(-100.0, 200.0, 301)
    n_null = 20
    n_rejected_bonf = 0
    for _ in range(n_null):
        erp = rng.normal(0.0, 1.0, size=(24, times_ms.size))
        out = evoked_csd_sink(
            erp, times_ms, pitch_um=100.0, fwer_correction="bonferroni",
        )
        if np.isnan(out["strongest_contact"]):
            n_rejected_bonf += 1
    assert n_rejected_bonf >= 18

    zero_erp = np.zeros((24, times_ms.size))
    out_zero = evoked_csd_sink(
        zero_erp, times_ms, pitch_um=100.0, fwer_correction="baseline_max",
    )
    assert np.isnan(out_zero["strongest_contact"])


def test_folded_sulcus_gap_masking_and_inverted_orientation():
    """Internal unusable contacts (sulcal gap) are masked under edge_policy='interior',
    and inverted deep-first profiles report explicit negative/inverted orientation."""
    times_ms = np.linspace(-100.0, 200.0, 301)
    n_ch = 24
    erp = np.zeros((n_ch, times_ms.size))
    # Inject a sharp jump across contacts 11 -> 12 representing a folded-sulcus break.
    post = times_ms >= 50.0
    erp[:12, post] = 0.0
    erp[12:, post] = 100.0
    usable = np.ones(n_ch, dtype=bool)
    usable[11] = False

    out_interior = evoked_csd_sink(
        erp, times_ms, pitch_um=100.0, usable_mask=usable, edge_policy="interior",
        smooth_um=0.0, min_sink_z=1.0,
    )
    # No contact adjacent to the removed contact (10, 11, 12) may be selected as a sink.
    assert np.isnan(out_interior["strongest_contact"]) or out_interior["strongest_contact"] not in {10, 11, 12}

    # Inverted spectrolaminar motif: deep alpha/beta on top (low index), gamma at bottom.
    freqs = np.linspace(1.0, 150.0, 300)
    depth = np.linspace(0.0, 1.0, 24)[:, None]
    alpha_mask = (freqs >= 10.0) & (freqs <= 30.0)
    gamma_mask = (freqs >= 50.0) & (freqs <= 100.0)
    psd_upright = np.ones((24, freqs.size))
    psd_upright[:, gamma_mask] += 3.0 * (1.0 - depth)
    psd_upright[:, alpha_mask] += 3.0 * depth
    psd_inverted = psd_upright[::-1].copy()

    r_up = vflip2(psd_upright, freqs, contact_spacing_um=100.0)
    r_inv = vflip2(psd_inverted, freqs, contact_spacing_um=100.0)
    assert r_up.accepted and r_inv.accepted
    assert r_up.orientation != r_inv.orientation

    # zflip reverses tau_per_channel_s sign on a reversed broadband traveling wave.
    rng_z = np.random.default_rng(42)
    fs = 1000.0
    n_samples = 4000
    base = rng_z.normal(size=n_samples + 100)
    lag_samples = 2
    wave = np.stack([base[i * lag_samples:i * lag_samples + n_samples] for i in range(16)], axis=0)
    wave_rev = wave[::-1].copy()
    z_up = zflip(wave, fs=fs, orientation="superficial_to_deep", freq_range_hz=(15.0, 35.0), pitch_um=100.0)
    z_inv = zflip(wave_rev, fs=fs, orientation="superficial_to_deep", freq_range_hz=(15.0, 35.0), pitch_um=100.0)
    assert np.isfinite(z_up.tau_per_channel_s) and np.isfinite(z_inv.tau_per_channel_s)
    assert np.sign(z_up.tau_per_channel_s) == -np.sign(z_inv.tau_per_channel_s)


def test_ar1_spatial_autocorrelation_leakage_random_vs_block_cv():
    """Random-contact CV leaks AR(1) spatial autocorrelation along depth; contiguous
    spatial-block CV removes the inflated out-of-sample R^2."""
    rng = np.random.default_rng(20261227)
    n_contacts = 96
    n_features = 4
    rho = 0.90

    def ar1_1d(n: int, r: float) -> np.ndarray:
        eps = rng.normal(0.0, 1.0, size=n)
        x = np.empty(n, dtype=float)
        x[0] = eps[0]
        scale = np.sqrt(1.0 - r * r)
        for i in range(1, n):
            x[i] = r * x[i - 1] + scale * eps[i]
        return x

    # Independent AR(1) feature processes and an independent AR(1) target process.
    X = np.column_stack([ar1_1d(n_contacts, rho) for _ in range(n_features)])
    y = ar1_1d(n_contacts, rho)

    def cv_r2(splits) -> float:
        preds = np.empty_like(y)
        for tr, te in splits:
            model = Ridge(alpha=1.0).fit(X[tr], y[tr])
            preds[te] = model.predict(X[te])
        ss_res = float(np.sum((y - preds) ** 2))
        ss_tot = float(np.sum((y - y.mean()) ** 2))
        return 1.0 - ss_res / ss_tot

    r2_random = cv_r2(KFold(n_splits=6, shuffle=True, random_state=0).split(X))
    blocks = np.arange(n_contacts) // (n_contacts // 6)
    r2_block = cv_r2(GroupKFold(n_splits=6).split(X, y, groups=blocks))

    assert r2_random > 0.25
    assert r2_block < r2_random - 0.30


def test_laminar_csd_alignment_doc_covers_all_three_edge_cases():
    doc = ROOT / "docs" / "laminar_csd_alignment.md"
    assert doc.is_file(), f"missing {doc}"
    text = doc.read_text(encoding="utf-8").lower()
    for term in ("agranular", "dysgranular", "sulc", "ar(1)", "spatial-block"):
        assert term in text, f"docs/laminar_csd_alignment.md missing term: {term}"
