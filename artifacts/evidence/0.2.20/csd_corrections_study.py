"""18-14 diagnostic study: measure each evoked_csd_sink correction alone and combined.

Calls the real jnwb.evoked_csd_sink implementation with explicit legacy/corrected flags:
1. Analytical noiseless oracles (standardized strongest_z vs physical CSD magnitude).
2. Control family 1: SNR=0 null probes (white and autocorrelated LFP-like noise;
   homoscedastic and 5x edge-heteroscedastic), reporting global false acceptance for both
   strongest_contact and earliest_contact alongside edge false acceptance.
3. Control family 2: boundary linear ramp + 5x edge noise + planted interior sink, plus
   a heteroscedastic magnitude-vs-SNR separation control.
4. Control family 3: early-onset interior sink across t0 in {15, 20, 35} ms, separating
   floor-censoring rate from residual onset bias (median(onset - t0) and IQR).

Writes artifacts/evidence/0.2.20/csd_corrections_receipt.md.
"""
from __future__ import annotations

import datetime
import math
import platform
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import numpy as np
from scipy import signal

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.statistics import clopper_pearson  # noqa: E402

OUT_MD = Path(__file__).resolve().parent / "csd_corrections_receipt.md"

N_CONTACTS = 32
PITCH_UM = 100.0
FS_HZ = 1000.0
N_PROBES = 50


VARIANTS: List[Tuple[str, float, Callable[[np.ndarray, np.ndarray], Dict[str, float]]]] = [
    (
        "legacy_baseline",
        25.0,
        lambda e, t: evoked_csd_sink(
            e, t, pitch_um=PITCH_UM, edge_policy="repeat", baseline_mode="pooled", onset_earliest_ms=25.0
        ),
    ),
    (
        "C1_interior_only",
        25.0,
        lambda e, t: evoked_csd_sink(
            e, t, pitch_um=PITCH_UM, edge_policy="interior", baseline_mode="pooled", onset_earliest_ms=25.0
        ),
    ),
    (
        "C2_per_contact_sd",
        25.0,
        lambda e, t: evoked_csd_sink(
            e, t, pitch_um=PITCH_UM, edge_policy="repeat", baseline_mode="per_contact", onset_earliest_ms=25.0
        ),
    ),
    (
        "C3_onset_floor_10ms",
        10.0,
        lambda e, t: evoked_csd_sink(
            e, t, pitch_um=PITCH_UM, edge_policy="repeat", baseline_mode="pooled", onset_earliest_ms=10.0
        ),
    ),
    (
        "C1_C2_C3_default",
        10.0,
        lambda e, t: evoked_csd_sink(e, t, pitch_um=PITCH_UM),
    ),
]


def _plant_sink(
    t: np.ndarray,
    *,
    z0: int,
    t0_ms: float,
    amp: float = 1.0,
    spatial_sd_ch: float = 2.0,
    tau_rise_ms: float = 8.0,
    tau_decay_ms: float = 40.0,
    ramp_slope: float = 0.0,
) -> np.ndarray:
    """Analytical sink potential: second spatial integral of a localized negative CSD sink."""
    ch = np.arange(N_CONTACTS, dtype=float)[:, None]
    spatial = -np.exp(-0.5 * ((ch - z0) / spatial_sd_ch) ** 2)
    dt = np.maximum(0.0, t - t0_ms)[None, :]
    active = (t >= t0_ms)[None, :]
    temp = np.where(active, (1.0 - np.exp(-dt / tau_rise_ms)) * np.exp(-dt / tau_decay_ms), 0.0)
    peak = float(np.max(temp)) if np.max(temp) > 0 else 1.0
    temp = temp / peak
    erp = amp * spatial * temp
    if ramp_slope != 0.0:
        erp = erp + ramp_slope * ch * temp
    return erp


def _lowpass_noise(rng: np.random.Generator, shape: Tuple[int, int]) -> np.ndarray:
    """Temporally autocorrelated LFP-like noise (40 Hz low-pass), unit marginal SD."""
    sos = signal.butter(4, 40.0, btype="lowpass", fs=FS_HZ, output="sos")
    x = signal.sosfiltfilt(sos, rng.normal(0.0, 1.0, size=shape), axis=-1)
    sd = np.std(x, axis=-1, keepdims=True)
    return x / np.where(sd > 0, sd, 1.0)


def _ci_str(k: int, n: int) -> str:
    lo, hi = clopper_pearson(k, n)
    return f"{k}/{n} ({k / n:.2f}, [{lo:.2f}, {hi:.2f}])"


def run_study() -> str:
    t = np.arange(-100.0, 250.0, 1.0)
    head = subprocess.check_output(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip()
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    lines: List[str] = [
        "# 18-14 CSD Sink Corrections Diagnostic & Closure Receipt",
        "",
        f"- **Commit:** `{head}` (`jnwb {jnwb.__version__}`)",
        f"- **Timestamp (UTC):** `{ts}`",
        f"- **Environment:** `Python {platform.python_version()}`, `NumPy {np.__version__}`",
        f"- **Parameters:** `N_CONTACTS={N_CONTACTS}`, `PITCH_UM={PITCH_UM}`, `FS_HZ={FS_HZ}`, `N_PROBES={N_PROBES}` per cell",
        "",
        "## 1. Analytical Noiseless Oracles (`z0=12` interior, `z0=3` near-edge; tiny baseline jitter `1e-6`)",
        "",
        "| Variant | `z0=12, t0=15` (pos / onset / z / phys mag) | `z0=12, t0=30` (pos / onset / z / phys mag) | `z0=3, t0=30` (pos / onset / z / phys mag) |",
        "|---|---|---|---|",
    ]
    oracle_rng = np.random.default_rng(18140)
    tiny = oracle_rng.normal(0.0, 1e-6, size=(N_CONTACTS, t.size))
    for name, _, fn in VARIANTS:
        cells = []
        for z0, t0 in ((12, 15.0), (12, 30.0), (3, 30.0)):
            res = fn(_plant_sink(t, z0=z0, t0_ms=t0) + tiny, t)
            cells.append(
                f"{res['strongest_position_um']:.0f} um / {res['earliest_onset_ms']:.1f} ms / "
                f"{res['strongest_z']:.2e} / {res['strongest_csd_magnitude']:.2e}"
            )
        lines.append(f"| `{name}` | {' | '.join(cells)} |")

    lines.extend([
        "",
        "## 2. Control Family 1 — Global & Edge False Acceptance under `SNR=0` Null (`n=50`, `SeedSequence(18141)`)",
        "",
        "| Variant | Noise | Homoscedastic `strongest` | Homoscedastic `earliest` | 5x edge `strongest` (global) | 5x edge `earliest` (global) | 5x edge `strongest` on edge (`0,1,30,31`) |",
        "|---|---|---|---|---|---|---|",
    ])
    for noise_label, noise_fn in (("white", lambda r, sh: r.normal(0.0, 1.0, size=sh)), ("40Hz_LP", _lowpass_noise)):
        for name, _, fn in VARIANTS:
            ss = np.random.SeedSequence(18141)
            children = ss.spawn(2 * N_PROBES)
            fa_homo_s = fa_homo_e = fa_het_s = fa_het_e = fa_edge = 0
            scale = np.ones((N_CONTACTS, 1))
            scale[:3] = 5.0
            scale[-3:] = 5.0
            for i in range(N_PROBES):
                n_h = noise_fn(np.random.default_rng(children[i]), (N_CONTACTS, t.size))
                r_h = fn(n_h, t)
                fa_homo_s += int(np.isfinite(r_h["strongest_contact"]))
                fa_homo_e += int(np.isfinite(r_h["earliest_contact"]))

                n_e = scale * noise_fn(np.random.default_rng(children[N_PROBES + i]), (N_CONTACTS, t.size))
                r_e = fn(n_e, t)
                fa_het_s += int(np.isfinite(r_e["strongest_contact"]))
                fa_het_e += int(np.isfinite(r_e["earliest_contact"]))
                if np.isfinite(r_e["strongest_contact"]) and int(r_e["strongest_contact"]) in (0, 1, 30, 31):
                    fa_edge += 1
            lines.append(
                f"| `{name}` | {noise_label} | {_ci_str(fa_homo_s, N_PROBES)} | {_ci_str(fa_homo_e, N_PROBES)} | "
                f"{_ci_str(fa_het_s, N_PROBES)} | {_ci_str(fa_het_e, N_PROBES)} | {_ci_str(fa_edge, N_PROBES)} |"
            )

    lines.extend([
        "",
        "*Preserved negative result:* Because `min_sink_z=3.0` and `onset_z=3.0` are unadjusted per-contact thresholds across 30–32 contacts and 110+ samples, global `SNR=0` false acceptance remains near `1.00` (`50/50`) for `strongest_contact` and high for `earliest_contact` (especially under temporally autocorrelated 40 Hz noise). `C1+C2+C3` eliminates the `5x` edge-noise bias (`42/50 -> 2-3/50`) without claiming shaft-wide FWER control.",
        "",
        "## 3. Control Family 2 — Boundary Ramp + 5x Edge Noise + Planted Interior Sink (`z0=14`, `t0=35 ms`, `n=50`, `SeedSequence(18142)`)",
        "",
        "| Variant | Recovery `<= 100 um` | False edge strongest (`0,1,30,31`) | Median `|z_hat - z0|` (um) |",
        "|---|---|---|---|",
    ])
    for name, _, fn in VARIANTS:
        children = np.random.SeedSequence(18142).spawn(N_PROBES)
        rec_ok = edge_hits = 0
        errs = []
        scale = np.ones((N_CONTACTS, 1))
        scale[:3] = 5.0
        scale[-3:] = 5.0
        sig = _plant_sink(t, z0=14, t0_ms=35.0, amp=4.0, ramp_slope=0.35)
        for ch in children:
            noise = scale * np.random.default_rng(ch).normal(0.0, 0.25, size=(N_CONTACTS, t.size))
            r = fn(sig + noise, t)
            pos = r["strongest_position_um"]
            if np.isfinite(pos):
                err = abs(pos - 1400.0)
                errs.append(err)
                rec_ok += int(err <= 100.0)
                if int(r["strongest_contact"]) in (0, 1, 30, 31):
                    edge_hits += 1
            else:
                errs.append(math.inf)
        med = float(np.median(errs)) if errs else math.nan
        lines.append(f"| `{name}` | {_ci_str(rec_ok, N_PROBES)} | {_ci_str(edge_hits, N_PROBES)} | {med:.1f} |")

    # Dedicated magnitude-vs-SNR separation control
    sep_rng = np.random.default_rng(18149)
    sep_erp = sep_rng.normal(0.0, 0.01, size=(N_CONTACTS, t.size))
    sep_erp[20, :] += sep_rng.normal(0.0, 1.0, size=t.size)
    sep_erp += _plant_sink(t, z0=10, t0_ms=45.0, amp=1.0)
    sep_erp += _plant_sink(t, z0=20, t0_ms=45.0, amp=3.0)
    sep_res = evoked_csd_sink(sep_erp, t, pitch_um=PITCH_UM)
    lines.extend([
        "",
        "### Magnitude-vs-SNR Separation Control (quiet sink at `z=10`, larger noisier sink at `z=20`)",
        "",
        f"- `strongest_contact` (highest standardized z): `{sep_res['strongest_contact']:.0f}` (`strongest_z={sep_res['strongest_z']:.2f}`, `strongest_csd_magnitude={sep_res['strongest_csd_magnitude']:.2e}`)",
        f"- `peak_csd_contact` (largest absolute physical CSD): `{sep_res['peak_csd_contact']:.0f}` (`peak_csd_magnitude={sep_res['peak_csd_magnitude']:.2e}`)",
        "",
        "## 4. Control Family 3 — Early-Onset Floor Censoring vs Residual Onset Bias (`z0=14`, `n=50` per `t0`, `SeedSequence(18143)`)",
        "",
        "| Variant | `t0` (ms) | Floor-bound rate | Residual bias all `med (IQR)` (ms) | Uncensored bias `med (IQR)` (ms) |",
        "|---|---:|---|---|---|",
    ])
    for name, floor_val, fn in VARIANTS:
        children = np.random.SeedSequence(18143).spawn(3 * N_PROBES)
        for idx, t0 in enumerate((15.0, 20.0, 35.0)):
            sig = _plant_sink(t, z0=14, t0_ms=t0, amp=4.0)
            onsets = []
            floor_bound = 0
            for j in range(N_PROBES):
                noise = np.random.default_rng(children[idx * N_PROBES + j]).normal(0.0, 0.15, size=(N_CONTACTS, t.size))
                r = fn(sig + noise, t)
                ons = r["earliest_onset_ms"]
                if np.isfinite(ons):
                    onsets.append(ons)
                    floor_bound += int(abs(ons - floor_val) < 1e-9)
            arr = np.asarray(onsets, dtype=float)
            bias = arr - t0
            uncens = bias[np.abs(arr - floor_val) >= 1e-9]
            q25, q50, q75 = np.percentile(bias, [25, 50, 75])
            if len(uncens):
                u25, u50, u75 = np.percentile(uncens, [25, 50, 75])
                u_str = f"{u50:+.1f} [{u25:+.1f}, {u75:+.1f}] (n={len(uncens)})"
            else:
                u_str = "none"
            lines.append(
                f"| `{name}` | {t0:.0f} | {_ci_str(floor_bound, N_PROBES)} | {q50:+.1f} [{q25:+.1f}, {q75:+.1f}] | {u_str} |"
            )

    lines.extend([
        "",
        "## 5. Adopted Method & Migration Policy (Option A, Ruled 2026-12-08)",
        "",
        "1. **Default (`C1+C2+C3`)**: `edge_policy='interior'`, `baseline_mode='per_contact'`, `onset_earliest_ms=10.0`.",
        "2. **Explicit legacy reproduction**: pass `edge_policy='repeat'`, `baseline_mode='pooled'`, `onset_earliest_ms=25.0`.",
        "3. **Output separation**: `strongest_z` / `strongest_csd_magnitude` report standardized peak and its physical CSD; `peak_csd_contact` / `peak_csd_magnitude` / `peak_csd_position_um` report the largest physical CSD sink independent of per-contact baseline SD.",
        "4. **Deterministic change**: documented in `CHANGELOG.md` under `[results change: deterministic]`.",
    ])

    md = "\n".join(lines) + "\n"
    OUT_MD.write_text(md, encoding="utf-8")
    return md


if __name__ == "__main__":
    print(run_study())
