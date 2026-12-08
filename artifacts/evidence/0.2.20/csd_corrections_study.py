"""18-14 diagnostic study: measure each evoked_csd_sink correction alone and combined.

Read-only with respect to jnwb/: imports jnwb.evoked_csd_sink as the baseline and
evaluates three proposed corrections (C1 interior-only second difference, C2 per-contact
baseline SD, C3 onset_earliest_ms=10.0) one at a time and combined against:
1. Analytical noiseless Gaussian-sink oracles (interior z0=12, near-edge z0=3).
2. Control family 1: noise-only null probes (homoscedastic and 5x edge-heteroscedastic).
3. Control family 2: boundary linear ramp + 5x edge noise + planted interior sink.
4. Control family 3: early-onset interior sink across t0 in {15, 20, 35} ms.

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
from scipy.ndimage import gaussian_filter1d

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
SMOOTH_UM = 50.0
SINK_WINDOW_MS = (40.0, 150.0)
MIN_SINK_Z = 3.0
ONSET_Z = 3.0
ONSET_MIN_DUR_MS = 5.0
MIN_CONTACTS = 8
N_PROBES = 50


def _variant_csd_sink(
    erp: np.ndarray,
    times_ms: np.ndarray,
    *,
    interior_only: bool,
    per_contact_sd: bool,
    onset_earliest_ms: float,
) -> Dict[str, float]:
    """Diagnostic variant of evoked_csd_sink for 18-14 evaluation only."""
    e = np.asarray(erp, dtype=float)
    t = np.asarray(times_ms, dtype=float)
    n_ch, n_t = e.shape
    usable = np.ones(n_ch, dtype=bool)
    base = t < 0.0
    sub = e - np.mean(e[:, base], axis=1, keepdims=True)
    sigma_ch = SMOOTH_UM / PITCH_UM
    smoothed = gaussian_filter1d(sub, sigma=sigma_ch, axis=0, mode="nearest")

    if interior_only:
        csd = np.full_like(smoothed, np.nan)
        csd[1:-1, :] = -(smoothed[2:, :] - 2.0 * smoothed[1:-1, :] + smoothed[:-2, :]) / (PITCH_UM ** 2)
    else:
        padded = np.pad(smoothed, ((1, 1), (0, 0)), mode="edge")
        csd = -(padded[2:, :] - 2.0 * padded[1:-1, :] + padded[:-2, :]) / (PITCH_UM ** 2)

    valid_ch = np.isfinite(csd[:, 0])
    if per_contact_sd:
        sd = np.full(n_ch, np.nan)
        sd[valid_ch] = np.std(csd[valid_ch][:, base], axis=1, ddof=1)
        z = np.where((sd[:, None] > 0) & np.isfinite(sd[:, None]), csd / np.where(sd[:, None] > 0, sd[:, None], 1.0), np.nan)
    else:
        pooled_sd = float(np.std(csd[valid_ch][:, base], ddof=1))
        if not (np.isfinite(pooled_sd) and pooled_sd > 0.0):
            return {
                "strongest_contact": math.nan,
                "strongest_z": math.nan,
                "strongest_position_um": math.nan,
                "earliest_contact": math.nan,
                "earliest_onset_ms": math.nan,
                "earliest_position_um": math.nan,
            }
        z = csd / pooled_sd

    win = (t >= SINK_WINDOW_MS[0]) & (t <= SINK_WINDOW_MS[1])
    z_win = z[:, win]
    ch_min = np.nanmin(z_win, axis=1)
    ch_min = np.where(valid_ch, ch_min, np.inf)
    best_ch = int(np.argmin(ch_min))
    best_z = float(-ch_min[best_ch])
    strongest_ch = float(best_ch) if best_z >= MIN_SINK_Z else math.nan
    strongest_z = best_z if best_z >= MIN_SINK_Z else math.nan
    strongest_pos = float(best_ch * PITCH_UM) if best_z >= MIN_SINK_Z else math.nan

    dt_ms = float(np.median(np.diff(t)))
    min_run = max(1, int(math.ceil(ONSET_MIN_DUR_MS / dt_ms)))
    earliest_ms_arr = np.full(n_ch, math.nan)
    t_idx = np.flatnonzero(t >= onset_earliest_ms)
    for ch in np.flatnonzero(valid_ch):
        below = z[ch, t_idx] <= -ONSET_Z
        run = 0
        for k, flag in enumerate(below):
            run = run + 1 if flag else 0
            if run >= min_run:
                earliest_ms_arr[ch] = float(t[t_idx[k - min_run + 1]])
                break

    if np.all(np.isnan(earliest_ms_arr)):
        earliest_ch = math.nan
        earliest_onset = math.nan
        earliest_pos = math.nan
    else:
        min_t = float(np.nanmin(earliest_ms_arr))
        tied = np.flatnonzero(earliest_ms_arr == min_t)
        chosen = int(tied[int(np.argmin(ch_min[tied]))])
        earliest_ch = float(chosen)
        earliest_onset = min_t
        earliest_pos = float(chosen * PITCH_UM)

    return {
        "strongest_contact": strongest_ch,
        "strongest_z": strongest_z,
        "strongest_position_um": strongest_pos,
        "earliest_contact": earliest_ch,
        "earliest_onset_ms": earliest_onset,
        "earliest_position_um": earliest_pos,
    }


VARIANTS: List[Tuple[str, Callable[[np.ndarray, np.ndarray], Dict[str, float]]]] = [
    ("baseline", lambda e, t: evoked_csd_sink(e, t, pitch_um=PITCH_UM)),
    ("C1_interior_only", lambda e, t: _variant_csd_sink(e, t, interior_only=True, per_contact_sd=False, onset_earliest_ms=25.0)),
    ("C2_per_contact_sd", lambda e, t: _variant_csd_sink(e, t, interior_only=False, per_contact_sd=True, onset_earliest_ms=25.0)),
    ("C3_onset_floor_10ms", lambda e, t: _variant_csd_sink(e, t, interior_only=False, per_contact_sd=False, onset_earliest_ms=10.0)),
    ("C1_C2_C3_combined", lambda e, t: _variant_csd_sink(e, t, interior_only=True, per_contact_sd=True, onset_earliest_ms=10.0)),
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
    # Negative potential bump centered at z0 produces a positive second-difference peak (CSD sink).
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


def _ci_str(k: int, n: int) -> str:
    lo, hi = clopper_pearson(k, n)
    return f"{k}/{n} ({k / n:.2f}, [{lo:.2f}, {hi:.2f}])"


def run_study() -> str:
    t = np.arange(-100.0, 250.0, 1.0)
    head = subprocess.check_output(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip()
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    lines: List[str] = [
        "# 18-14 CSD Sink Corrections Diagnostic Receipt",
        "",
        f"- **Baseline commit:** `{head}` (`jnwb {jnwb.__version__}`)",
        f"- **Timestamp (UTC):** `{ts}`",
        f"- **Environment:** `Python {platform.python_version()}`, `NumPy {np.__version__}`",
        f"- **Parameters:** `N_CONTACTS={N_CONTACTS}`, `PITCH_UM={PITCH_UM}`, `FS_HZ={FS_HZ}`, `N_PROBES={N_PROBES}` per cell",
        "",
        "## 1. Analytical Noiseless Oracles (`z0=12` interior, `z0=3` near-edge; tiny baseline jitter `1e-6`)",
        "",
        "| Variant | `z0=12, t0=15` (pos um / onset ms) | `z0=12, t0=30` (pos um / onset ms) | `z0=3, t0=30` (pos um / onset ms) |",
        "|---|---|---|---|",
    ]
    oracle_rng = np.random.default_rng(18140)
    tiny = oracle_rng.normal(0.0, 1e-6, size=(N_CONTACTS, t.size))
    for name, fn in VARIANTS:
        cells = []
        for z0, t0 in ((12, 15.0), (12, 30.0), (3, 30.0)):
            res = fn(_plant_sink(t, z0=z0, t0_ms=t0) + tiny, t)
            cells.append(f"{res['strongest_position_um']:.0f} / {res['earliest_onset_ms']:.1f}")
        lines.append(f"| `{name}` | {' | '.join(cells)} |")

    lines.extend([
        "",
        "## 2. Control Family 1 — Null Probes (`snr=0`, `n=50`, `SeedSequence(18141)`)",
        "",
        "| Variant | Homoscedastic false-accept (strongest) | 5x edge-noise false-accept (strongest) | 5x edge-noise false-accept on edge (`0,1,30,31`) |",
        "|---|---|---|---|",
    ])
    for name, fn in VARIANTS:
        ss = np.random.SeedSequence(18141)
        children = ss.spawn(2 * N_PROBES)
        fa_homo = fa_het = fa_edge = 0
        for i in range(N_PROBES):
            n_h = np.random.default_rng(children[i]).normal(0.0, 1.0, size=(N_CONTACTS, t.size))
            r_h = fn(n_h, t)
            fa_homo += int(np.isfinite(r_h["strongest_contact"]))

            scale = np.ones((N_CONTACTS, 1))
            scale[:3] = 5.0
            scale[-3:] = 5.0
            n_e = scale * np.random.default_rng(children[N_PROBES + i]).normal(0.0, 1.0, size=(N_CONTACTS, t.size))
            r_e = fn(n_e, t)
            if np.isfinite(r_e["strongest_contact"]):
                fa_het += 1
                if int(r_e["strongest_contact"]) in (0, 1, 30, 31):
                    fa_edge += 1
        lines.append(f"| `{name}` | {_ci_str(fa_homo, N_PROBES)} | {_ci_str(fa_het, N_PROBES)} | {_ci_str(fa_edge, N_PROBES)} |")

    lines.extend([
        "",
        "## 3. Control Family 2 — Boundary Linear Ramp + 5x Edge Noise + Planted Interior Sink (`z0=14`, `t0=35 ms`, `n=50`, `SeedSequence(18142)`)",
        "",
        "| Variant | Recovery `<= 100 um` | False edge strongest (`0,1,30,31`) | Median `|z_hat - z0|` (um) |",
        "|---|---|---|---|",
    ])
    for name, fn in VARIANTS:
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

    lines.extend([
        "",
        "## 4. Control Family 3 — Early-Onset Interior Sink (`z0=14`, `n=50` per `t0`, `SeedSequence(18143)`)",
        "",
        "| Variant | `t0=15 ms` floor-bound | `t0=15 ms` med onset (ms) | `t0=20 ms` floor-bound | `t0=20 ms` med onset (ms) | `t0=35 ms` med onset (ms) |",
        "|---|---|---|---|---|---|",
    ])
    for name, fn in VARIANTS:
        children = np.random.SeedSequence(18143).spawn(3 * N_PROBES)
        row_cells = []
        for idx, t0 in enumerate((15.0, 20.0, 35.0)):
            sig = _plant_sink(t, z0=14, t0_ms=t0, amp=4.0)
            onsets = []
            floor_bound = 0
            floor_val = 10.0 if "10ms" in name or "combined" in name else 25.0
            for j in range(N_PROBES):
                noise = np.random.default_rng(children[idx * N_PROBES + j]).normal(0.0, 0.15, size=(N_CONTACTS, t.size))
                r = fn(sig + noise, t)
                ons = r["earliest_onset_ms"]
                if np.isfinite(ons):
                    onsets.append(ons)
                    floor_bound += int(abs(ons - floor_val) < 1e-9)
            med_ons = float(np.median(onsets)) if onsets else math.nan
            if t0 < 35.0:
                row_cells.append(_ci_str(floor_bound, N_PROBES))
                row_cells.append(f"{med_ons:.1f}")
            else:
                row_cells.append(f"{med_ons:.1f}")
        lines.append(f"| `{name}` | {' | '.join(row_cells)} |")

    lines.extend([
        "",
        "## 5. Proposed Method & Migration Policy (for Hamm's Ruling before Code)",
        "",
        "1. **Recommended method (`C1_C2_C3_combined`)**:",
        "   - **C1 (interior-only second difference)**: mask edge contacts `0` and `n_usable - 1` (`np.nan` in CSD) so repeated-end first differences cannot fabricate boundary sinks.",
        "   - **C2 (per-contact baseline SD)**: normalize each contact by its own baseline SD (`ddof=1`, guarded against zero/non-finite SD) instead of a pooled SD across contacts.",
        "   - **C3 (`onset_earliest_ms=10.0` default)**: lower the onset search floor from `25.0 ms` to `10.0 ms` (still excluding stimulus artifact around `0 ms`) so early `15–20 ms` laminar sinks are not clamped.",
        "2. **Recommended migration policy**:",
        "   - Expose keyword options (`edge_mode='interior'`, `baseline_norm='per_contact'`, `onset_earliest_ms=10.0`) or bump the defaults cleanly with a `[results change: deterministic]` `CHANGELOG.md` entry in `0.2.20` (no silent behavior change; update `docs/common_mistakes.md` & `docs/10_operation_specifications.md` and `tests/test_laminar_curation.py`).",
        "   - Alternative conservative migration: keep `0.2.19` defaults in `0.2.20` with a deprecation warning pointing to the corrected options until `0.3.0`.",
    ])

    md = "\n".join(lines) + "\n"
    OUT_MD.write_text(md, encoding="utf-8")
    return md


if __name__ == "__main__":
    print(run_study())
