"""Independent synthetic calibration and validation of vFLIP-GI vs vFLIP2.

    python scripts/calibrate_vflip_gi.py [--n-null 500] [--n-planted 200] [--seed 0] [--out DIR] [--smoke]

All recordings are synthetic (``jnwb.testing.synth_vflip2_crossover``). Zero project or
session data is used. Uses disjoint ``SeedSequence`` streams for threshold calibration
(Stream A) and independent held-out evaluation (Stream B), reporting exact Clopper-Pearson
95% confidence intervals. Evaluates:
1. Geometry-conditioned null calibration across ``n_channels`` (16, 24, 32, 64) and
   ``contact_spacing_um`` (25, 50, 100, 150, 200), comparing fixed vs geometry-conditioned cuts.
2. Nuisance sensitivity (frequency resolution, colored noise tau_s, shared reference, upright).
3. Single-band biological gradients (gamma-only, beta-only), pure 1/f tilt, and broadband
   amplitude-ramp nulls.
4. Planted motif recovery, signed bias, and median/p90 absolute error across SNR (1, 2, 4, 8).
"""

from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_var] = "1"

import argparse  # noqa: E402
import concurrent.futures as futures  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import pathlib  # noqa: E402
import platform  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from typing import Optional  # noqa: E402

import numpy as np  # noqa: E402
import scipy  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb.laminar import vflip2, vflip2_from_lfp, vflip_gi, vflip_gi_from_lfp  # noqa: E402
from jnwb.laminar._vflip2 import OMEGA_CUT as VFLIP2_OMEGA_CUT  # noqa: E402
from jnwb.laminar._vflip_gi import (  # noqa: E402
    _GEOMETRY_N_CHANNELS,
    _GEOMETRY_SPACINGS_UM,
    _VFLIP_GI_GEOMETRY_CUTS,
    VFLIP_GI_OMEGA_CUT,
    _vflip_gi_omega_cut,
)
from jnwb.testing import synth_vflip2_crossover  # noqa: E402
from scripts import calibrate_xflip as _xflip_receipt  # noqa: E402

OUT_DIR = ROOT / "artifacts" / "benchmarks" / "calibration"
STEM = "vflip_gi_calibration"
FS = 1000.0
N_CONTACTS = 32
N_SAMPLES = 5000
SPACINGS_UM = _GEOMETRY_SPACINGS_UM
N_CHANNELS_GRID = _GEOMETRY_N_CHANNELS
SNRS = (1.0, 2.0, 4.0, 8.0)
MAX_WORKERS = 11
TOLERANCE_CONTACTS = 1.0


def estimator_shas() -> dict[str, str]:
    """Return SHA-256 digests of the vFLIP2 and vFLIP-GI LFP estimators."""
    return {
        "vflip2_from_lfp": _xflip_receipt.estimator_sha256(vflip2_from_lfp),
        "vflip_gi_from_lfp": _xflip_receipt.estimator_sha256(vflip_gi_from_lfp),
    }


def _finite_or_none(value):
    if isinstance(value, dict):
        return {k: _finite_or_none(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_or_none(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _cp_ci(k: int, n: int) -> tuple[float, float]:
    lo, hi = jnwb.clopper_pearson(int(k), int(n))
    return float(lo), float(hi)


def _summarize_omegas(omegas: list[Optional[float]], cut: float) -> dict:
    valid = sorted(float(w) for w in omegas if w is not None and math.isfinite(w))
    n_total = len(omegas)
    n_window = len(valid)
    n_acc = sum(1 for w in valid if w > cut)
    ci_lo, ci_hi = _cp_ci(n_acc, n_total)
    if not valid:
        return {
            "n_total": n_total,
            "n_window": 0,
            "n_accepted": 0,
            "fpr_or_tpr": 0.0,
            "ci_95": [ci_lo, ci_hi],
            "median": None,
            "p90": None,
            "p95_conditional": None,
            "p95_unconditional": None,
            "p99_conditional": None,
            "max": None,
        }
    arr = np.asarray(valid, dtype=float)
    n_finite = len(valid)
    target_rank = 0.95 * (n_total - 1)
    idx_lo = int(math.floor(target_rank))
    idx_hi = int(math.ceil(target_rank))
    all_sorted = [-np.inf] * (n_total - n_finite) + valid
    if math.isfinite(all_sorted[idx_lo]) and math.isfinite(all_sorted[idx_hi]):
        frac = target_rank - idx_lo
        p95_uncond = float(all_sorted[idx_lo] + frac * (all_sorted[idx_hi] - all_sorted[idx_lo]))
    else:
        p95_uncond = None
    return {
        "n_total": n_total,
        "n_window": n_window,
        "n_accepted": n_acc,
        "fpr_or_tpr": float(n_acc / n_total),
        "ci_95": [ci_lo, ci_hi],
        "median": float(np.median(arr)),
        "p90": float(np.percentile(arr, 90.0)),
        "p95_conditional": float(np.percentile(arr, 95.0)),
        "p95_unconditional": p95_uncond,
        "p99_conditional": float(np.percentile(arr, 99.0)),
        "max": float(arr[-1]),
    }


def _unconditional_p95(omegas: list[Optional[float]]) -> Optional[float]:
    valid = sorted(float(w) for w in omegas if w is not None and math.isfinite(w))
    n_total = len(omegas)
    if not valid or n_total < 2:
        return None
    all_sorted = [-np.inf] * (n_total - len(valid)) + valid
    pos = 0.95 * (n_total - 1)
    lo_i, hi_i = int(math.floor(pos)), int(math.ceil(pos))
    if math.isfinite(all_sorted[lo_i]) and math.isfinite(all_sorted[hi_i]):
        raw = float(all_sorted[lo_i] + (pos - lo_i) * (all_sorted[hi_i] - all_sorted[lo_i]))
        return math.ceil(raw * 100.0) / 100.0
    return None


def _eval_geom_null(args):
    seed, n_ch, spacing_um, n_samples, tau_s, shared_ratio, orient = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(n_ch, n_samples, FS, z0=n_ch // 2, snr=0.0, rng=rng)
    lfp = rec.lfp
    if tau_s is not None:
        # Colored AR(1) temporal filter
        alpha = math.exp(-1.0 / (FS * tau_s))
        out = np.empty_like(lfp)
        out[:, 0] = lfp[:, 0]
        for t in range(1, lfp.shape[1]):
            out[:, t] = alpha * out[:, t - 1] + math.sqrt(1.0 - alpha * alpha) * lfp[:, t]
        lfp = out
    if shared_ratio > 0.0:
        ref = rng.normal(size=lfp.shape[1])
        lfp = lfp + shared_ratio * ref[None, :]
    r2 = vflip2_from_lfp(lfp, FS, contact_spacing_um=spacing_um, orientation=orient)
    rgi = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=spacing_um, orientation=orient)
    return {"v2_omega": r2.omega, "gi_omega": rgi.omega}


def _eval_spectral_null(args):
    seed, kind = args
    rng = np.random.default_rng(seed)
    freqs = np.arange(1.0, 151.0)
    base = 1.0 / (freqs ** 1.0)
    # Add multiplicative chi-square PSD estimation noise (5-trial Hanning ~ 10 dof)
    noise = rng.chisquare(10.0, size=(N_CONTACTS, freqs.size)) / 10.0
    psd = base[None, :] * noise
    if kind == "broadband_ramp":
        t = np.linspace(-0.5, 0.5, N_CONTACTS)
        gains = np.exp(np.log(4.0) * t)
        psd = (gains ** 2)[:, None] * psd
    elif kind == "gamma_only_ramp":
        ramp = np.linspace(1.0, 4.0, N_CONTACTS)[:, None]
        psd[:, freqs >= 60.0] *= ramp
    elif kind == "beta_only_ramp":
        ramp = np.linspace(1.0, 4.0, N_CONTACTS)[:, None]
        psd[:, (freqs >= 10.0) & (freqs <= 30.0)] *= ramp
    elif kind == "aperiodic_1f_tilt":
        chi = np.linspace(0.5, 2.0, N_CONTACTS)[:, None]
        psd = (freqs[None, :] ** (-chi)) * noise
    r2 = vflip2(psd, freqs, contact_spacing_um=100.0)
    rgi = vflip_gi(psd, freqs, contact_spacing_um=100.0)
    return {"v2_acc": bool(r2.accepted), "gi_acc": bool(rgi.accepted)}


def _eval_planted_probe(args):
    seed, snr, z0, gain_mode, flip = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(
        N_CONTACTS, N_SAMPLES, FS, z0=int(z0), snr=snr, rng=rng
    )
    lfp = rec.lfp
    target_z = float(z0)
    if flip:
        lfp = lfp[::-1].copy()
        target_z = float((N_CONTACTS - 1) - z0)
    if gain_mode == "checker":
        gains = np.where(np.arange(N_CONTACTS) % 2 == 1, 1.5, 1.0)
        lfp = gains[:, None] * lfp
    elif gain_mode == "random":
        gains = np.exp(rng.uniform(-np.log(2.0), np.log(2.0), size=N_CONTACTS))
        lfp = gains[:, None] * lfp

    r2 = vflip2_from_lfp(lfp, FS, contact_spacing_um=100.0)
    rgi = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=100.0)
    expected_orient = "inverted" if flip else "upright"
    return {
        "target_z": target_z,
        "expected_orient": expected_orient,
        "v2_omega": r2.omega,
        "v2_cross": r2.crossover_channel,
        "v2_orient": r2.orientation,
        "gi_omega": rgi.omega,
        "gi_cross": rgi.crossover_channel,
        "gi_orient": rgi.orientation,
    }


def _planted_summary(rows: list[dict], cut_v2: float, cut_gi: float) -> dict:
    n = len(rows)
    out = {}
    for prefix, cut in (("v2", cut_v2), ("gi", cut_gi)):
        acc = [r for r in rows if r[f"{prefix}_omega"] is not None and r[f"{prefix}_omega"] > cut]
        hit = [
            r for r in acc
            if r[f"{prefix}_cross"] is not None
            and abs(float(r[f"{prefix}_cross"]) - r["target_z"]) <= TOLERANCE_CONTACTS
        ]
        orient_ok = [r for r in acc if r[f"{prefix}_orient"] == r["expected_orient"]]
        signed_errs = [
            float(r[f"{prefix}_cross"]) - r["target_z"]
            for r in acc if r[f"{prefix}_cross"] is not None
        ]
        abs_errs = [abs(e) for e in signed_errs]
        out[prefix] = {
            "n_total": n,
            "n_accepted": len(acc),
            "accept_rate": float(len(acc) / n),
            "n_localized_1c": len(hit),
            "recovery_rate_1c": float(len(hit) / n),
            "recovery_ci_95": list(_cp_ci(len(hit), n)),
            "orient_accuracy_given_acc": float(len(orient_ok) / len(acc)) if acc else None,
            "signed_median_err_c": float(np.median(signed_errs)) if signed_errs else None,
            "median_abs_err_c": float(np.median(abs_errs)) if abs_errs else None,
            "p90_abs_err_c": float(np.percentile(abs_errs, 90.0)) if abs_errs else None,
        }
    return out


def run(n_null: int = 500, n_planted: int = 200, seed: int = 0) -> dict:
    root_ss = np.random.SeedSequence(seed)
    cal_ss, eval_ss = root_ss.spawn(2)

    # Stream A: Calibration stream for (n_channels, contact_spacing_um) cuts
    cal_tasks = []
    for n_ch in N_CHANNELS_GRID:
        for spacing in SPACINGS_UM:
            kids = cal_ss.spawn(n_null)
            for k in kids:
                cal_tasks.append(((n_ch, spacing), (k, n_ch, spacing, N_SAMPLES, None, 0.0, "both")))

    # Stream B: Disjoint held-out evaluation stream
    eval_geom_tasks = []
    for n_ch in N_CHANNELS_GRID:
        for spacing in SPACINGS_UM:
            kids = eval_ss.spawn(n_null)
            for k in kids:
                eval_geom_tasks.append(
                    ((n_ch, spacing), (k, n_ch, spacing, N_SAMPLES, None, 0.0, "both"))
                )

    nuisance_specs = [
        ("tau_0.1s", (32, 100.0, N_SAMPLES, 0.1, 0.0, "both")),
        ("shared_1.0", (32, 100.0, N_SAMPLES, None, 1.0, "both")),
        ("upright_only", (32, 100.0, N_SAMPLES, None, 0.0, "upright")),
        ("duration_10s", (32, 100.0, 10000, None, 0.0, "both")),
    ]
    nuisance_tasks = []
    for label, spec in nuisance_specs:
        for k in eval_ss.spawn(n_null):
            nuisance_tasks.append((label, (k, *spec)))

    spec_null_kinds = ("broadband_ramp", "gamma_only_ramp", "beta_only_ramp", "aperiodic_1f_tilt")
    spec_null_tasks = []
    for kind in spec_null_kinds:
        for k in eval_ss.spawn(n_null):
            spec_null_tasks.append((kind, (k, kind)))

    z0_range = (8, 23)
    planted_tasks = []
    for snr in SNRS:
        for mode in ("uniform", "checker", "random"):
            for idx, k in enumerate(eval_ss.spawn(n_planted)):
                z0 = z0_range[0] + (idx % (z0_range[1] - z0_range[0] + 1))
                planted_tasks.append((("planted", snr, mode), (k, snr, z0, mode, False)))

    inv_tasks = [
        (
            ("inverted", 4.0, "uniform"),
            (k, 4.0, z0_range[0] + (i % (z0_range[1] - z0_range[0] + 1)), "uniform", True),
        )
        for i, k in enumerate(eval_ss.spawn(n_planted))
    ]

    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        cal_res = list(pool.map(_eval_geom_null, [a for _, a in cal_tasks]))
        eval_geom_res = list(pool.map(_eval_geom_null, [a for _, a in eval_geom_tasks]))
        nuisance_res = list(pool.map(_eval_geom_null, [a for _, a in nuisance_tasks]))
        spec_null_res = list(pool.map(_eval_spectral_null, [a for _, a in spec_null_tasks]))
        planted_res = list(pool.map(_eval_planted_probe, [a for _, a in planted_tasks + inv_tasks]))

    cal_grouped: dict[tuple[int, float], list[dict]] = {}
    for (key, _), res in zip(cal_tasks, cal_res):
        cal_grouped.setdefault(key, []).append(res)

    calibrated_table: dict[str, float] = {}
    for n_ch in N_CHANNELS_GRID:
        for sp in SPACINGS_UM:
            p95 = _unconditional_p95([r["gi_omega"] for r in cal_grouped[(n_ch, sp)]])
            calibrated_table[f"{n_ch}x{sp:g}"] = p95 if p95 is not None else 6.00

    ref_32_100 = calibrated_table["32x100"]

    eval_grouped: dict[tuple[int, float], list[dict]] = {}
    for (key, _), res in zip(eval_geom_tasks, eval_geom_res):
        eval_grouped.setdefault(key, []).append(res)

    geom_summary = {}
    for n_ch in N_CHANNELS_GRID:
        for sp in SPACINGS_UM:
            rows = eval_grouped[(n_ch, sp)]
            mod_cut, _ = _vflip_gi_omega_cut(n_ch, sp)
            geom_summary[f"{n_ch}x{sp:g}"] = {
                "n_channels": n_ch,
                "contact_spacing_um": sp,
                "cal_stream_cut": calibrated_table[f"{n_ch}x{sp:g}"],
                "module_table_cut": mod_cut,
                "v2_at_6": _summarize_omegas([r["v2_omega"] for r in rows], VFLIP2_OMEGA_CUT),
                "gi_at_fixed_ref": _summarize_omegas([r["gi_omega"] for r in rows], ref_32_100),
                "gi_at_geom_cut": _summarize_omegas(
                    [r["gi_omega"] for r in rows], calibrated_table[f"{n_ch}x{sp:g}"]
                ),
            }

    nuis_grouped: dict[str, list[dict]] = {}
    for (label, _), res in zip(nuisance_tasks, nuisance_res):
        nuis_grouped.setdefault(label, []).append(res)
    nuisance_summary = {
        label: {
            "v2_at_6": _summarize_omegas([r["v2_omega"] for r in rows], VFLIP2_OMEGA_CUT),
            "gi_at_cal": _summarize_omegas([r["gi_omega"] for r in rows], ref_32_100),
        }
        for label, rows in nuis_grouped.items()
    }

    spec_grouped: dict[str, list[dict]] = {}
    for (kind, _), res in zip(spec_null_tasks, spec_null_res):
        spec_grouped.setdefault(kind, []).append(res)
    spectral_null_summary = {}
    for kind, rows in spec_grouped.items():
        n = len(rows)
        k_v2 = sum(1 for r in rows if r["v2_acc"])
        k_gi = sum(1 for r in rows if r["gi_acc"])
        spectral_null_summary[kind] = {
            "n_total": n,
            "v2_accepted": k_v2,
            "v2_rate": float(k_v2 / n),
            "v2_ci_95": list(_cp_ci(k_v2, n)),
            "gi_accepted": k_gi,
            "gi_rate": float(k_gi / n),
            "gi_ci_95": list(_cp_ci(k_gi, n)),
        }

    planted_grouped: dict[tuple, list[dict]] = {}
    for (key, _), res in zip(planted_tasks + inv_tasks, planted_res):
        planted_grouped.setdefault(key, []).append(res)
    planted_summary = {
        f"{snr:g}": {
            mode: _planted_summary(
                planted_grouped[("planted", snr, mode)], VFLIP2_OMEGA_CUT, ref_32_100
            )
            for mode in ("uniform", "checker", "random")
        }
        for snr in SNRS
    }
    inv_summary = _planted_summary(
        planted_grouped[("inverted", 4.0, "uniform")], VFLIP2_OMEGA_CUT, ref_32_100
    )

    return {
        "declared_version": jnwb.__version__,
        "seed": seed,
        "disjoint_streams": True,
        "n_null_per_stream": n_null,
        "n_planted": n_planted,
        "vflip2_omega_cut": float(VFLIP2_OMEGA_CUT),
        "vflip_gi_omega_cut_module": float(VFLIP_GI_OMEGA_CUT),
        "module_geometry_table": {
            f"{ch}x{sp:g}": val for (ch, sp), val in sorted(_VFLIP_GI_GEOMETRY_CUTS.items())
        },
        "calibrated_geometry_table": calibrated_table,
        "estimator_sha256": estimator_shas(),
        "geometry_eval": geom_summary,
        "nuisance_eval_32x100": nuisance_summary,
        "spectral_null_eval": spectral_null_summary,
        "planted_recovery": planted_summary,
        "inverted_snr4_uniform": inv_summary,
        "environment": {
            "jnwb": jnwb.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
    }


def render(data: dict) -> str:
    lines = [
        "# vFLIP-GI Disjoint Calibration, Geometry & Spectral-Segregation Receipt",
        "",
        f"- Declared version: `{data['declared_version']}`, root seed `{data['seed']}`, "
        f"disjoint streams (`n_cal={data['n_null_per_stream']}`, `n_eval={data['n_null_per_stream']}`, "
        f"`n_planted={data['n_planted']}`).",
        f"- Reference 32ch x 100 um cut: `{data['calibrated_geometry_table']['32x100']:.2f}` "
        f"(module constant `VFLIP_GI_OMEGA_CUT={data['vflip_gi_omega_cut_module']:.2f}`).",
        "",
        "## 1. Held-Out Null FPR (`snr=0`) Across Probe Geometries",
        "",
        "| Geometry (ch x um) | Cal Cut | vFLIP2 FPR (@6.0) | GI FPR (@fixed 32x100) | GI FPR (@geom cut) | GI Geom 95% CI |",
        "|---|---|---|---|---|---|",
    ]
    for key, row in data["geometry_eval"].items():
        v2_fpr = row["v2_at_6"]["fpr_or_tpr"]
        gi_fix = row["gi_at_fixed_ref"]["fpr_or_tpr"]
        gi_g = row["gi_at_geom_cut"]["fpr_or_tpr"]
        ci = row["gi_at_geom_cut"]["ci_95"]
        lines.append(
            f"| {key} | {row['cal_stream_cut']:.2f} | {v2_fpr:.3f} | {gi_fix:.3f} | "
            f"{gi_g:.3f} | [{ci[0]:.3f}, {ci[1]:.3f}] |"
        )
    lines += [
        "",
        "## 2. Held-Out Nuisance Sensitivity (`32ch x 100 um`, `snr=0`)",
        "",
        "| Condition | vFLIP2 FPR (@6.0) | GI FPR (@cal) | GI 95% CI |",
        "|---|---|---|---|",
    ]
    for label, row in data["nuisance_eval_32x100"].items():
        ci = row["gi_at_cal"]["ci_95"]
        lines.append(
            f"| {label} | {row['v2_at_6']['fpr_or_tpr']:.3f} | "
            f"{row['gi_at_cal']['fpr_or_tpr']:.3f} | [{ci[0]:.3f}, {ci[1]:.3f}] |"
        )
    lines += [
        "",
        "## 3. Single-Band & Aperiodic Slope Nulls (Spectral Segregation Characterization)",
        "",
        "| Null Family | vFLIP2 Accept | vFLIP2 95% CI | vFLIP-GI Accept | vFLIP-GI 95% CI |",
        "|---|---|---|---|---|",
    ]
    for kind, row in data["spectral_null_eval"].items():
        c2 = row["v2_ci_95"]
        cgi = row["gi_ci_95"]
        lines.append(
            f"| {kind} | {row['v2_rate']:.3f} | [{c2[0]:.3f}, {c2[1]:.3f}] | "
            f"{row['gi_rate']:.3f} | [{cgi[0]:.3f}, {cgi[1]:.3f}] |"
        )
    lines += [
        "",
        "## 4. Planted Motif Recovery (`32ch x 100 um`, `|z_hat - z_0| <= 1` contact)",
        "",
        "| SNR | Gain Mode | vFLIP2 Accept | vFLIP2 Recov@1c | GI Accept | GI Recov@1c | GI MedErr (c) | GI P90Err (c) | GI SignedMed (c) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for snr in SNRS:
        for mode in ("uniform", "checker", "random"):
            cell = data["planted_recovery"][f"{snr:g}"][mode]
            v2, gi = cell["v2"], cell["gi"]
            med = f"{gi['median_abs_err_c']:.1f}" if gi["median_abs_err_c"] is not None else "None"
            p90 = f"{gi['p90_abs_err_c']:.1f}" if gi["p90_abs_err_c"] is not None else "None"
            smed = f"{gi['signed_median_err_c']:+.1f}" if gi["signed_median_err_c"] is not None else "None"
            lines.append(
                f"| {snr:g} | {mode} | {v2['accept_rate']:.2f} | {v2['recovery_rate_1c']:.2f} | "
                f"{gi['accept_rate']:.2f} | {gi['recovery_rate_1c']:.2f} | {med} | {p90} | {smed} |"
            )
    inv = data["inverted_snr4_uniform"]
    lines += [
        "",
        "## 5. Inverted Orientation Check (`snr=4`, uniform gain, `32ch x 100 um`)",
        "",
        f"- vFLIP2: accept `{inv['v2']['accept_rate']:.2f}`, recov@1c `{inv['v2']['recovery_rate_1c']:.2f}`, "
        f"orient acc `{inv['v2']['orient_accuracy_given_acc']}`",
        f"- vFLIP-GI: accept `{inv['gi']['accept_rate']:.2f}`, recov@1c `{inv['gi']['recovery_rate_1c']:.2f}`, "
        f"orient acc `{inv['gi']['orient_accuracy_given_acc']}`, med_abs_err `{inv['gi']['median_abs_err_c']}`",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-null", type=int, default=500)
    parser.add_argument("--n-planted", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=pathlib.Path, default=OUT_DIR)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    if args.smoke:
        data = run(n_null=10, n_planted=10, seed=args.seed)
        print(
            f"smoke: ref_32x100={data['calibrated_geometry_table']['32x100']:.2f} "
            f"in {time.perf_counter() - t0:.1f} s"
        )
        return 0

    data = run(n_null=args.n_null, n_planted=args.n_planted, seed=args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{STEM}_raw.json").write_text(
        json.dumps(_finite_or_none(data), indent=2, allow_nan=False),
        encoding="utf-8",
        newline="\n",
    )
    (args.out / f"{STEM}.md").write_text(render(data), encoding="utf-8", newline="\n")
    print(
        f"wrote {STEM}.md and {STEM}_raw.json to {args.out}: "
        f"ref_32x100={data['calibrated_geometry_table']['32x100']:.2f} "
        f"in {time.perf_counter() - t0:.1f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
