"""Independent synthetic calibration and validation of vFLIP-GI vs vFLIP2.

    python scripts/calibrate_vflip_gi.py [--n-null 200] [--n-planted 100] [--seed 0] [--out DIR] [--smoke]

All recordings are synthetic (`jnwb.testing.synth_vflip2_crossover`). Zero project or
session data is used. Evaluates:
1. Null omega distribution (`snr=0`) across contact spacings (25, 50, 100, 150, 200 um).
2. Broadband amplitude-gradient null (`snr=0` + 4x monotonic voltage ramp, no motif).
3. Planted motif recovery across SNR (1, 2, 4, 8) under uniform, checkerboard, and
   random log-uniform contact gains.
4. Inverted-orientation symmetry check (`snr=4`, reversed contact order).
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

import numpy as np  # noqa: E402
import scipy  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb.laminar._vflip2 import OMEGA_CUT as VFLIP2_OMEGA_CUT  # noqa: E402
from jnwb.laminar._vflip_gi import VFLIP_GI_OMEGA_CUT  # noqa: E402
from jnwb.laminar import vflip2_from_lfp, vflip_gi_from_lfp  # noqa: E402
from jnwb.testing import synth_vflip2_crossover  # noqa: E402
from scripts import calibrate_xflip as _xflip_receipt  # noqa: E402

OUT_DIR = ROOT / "artifacts" / "benchmarks" / "calibration"
STEM = "vflip_gi_calibration"
FS = 1000.0
N_CONTACTS = 32
N_SAMPLES = 5000
SPACINGS_UM = (25.0, 50.0, 100.0, 150.0, 200.0)
SNRS = (1.0, 2.0, 4.0, 8.0)
Z0_RANGE = (8, 23)  # inclusive
MAX_WORKERS = 11
TOLERANCE_CONTACTS = 1.0


def _finite_or_none(value):
    if isinstance(value, dict):
        return {k: _finite_or_none(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_or_none(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _summarize_omegas(omegas: list[Optional[float]], cut: float) -> dict:
    valid = sorted(float(w) for w in omegas if w is not None and math.isfinite(w))
    n_total = len(omegas)
    n_window = len(valid)
    n_acc = sum(1 for w in valid if w > cut)
    if not valid:
        return {
            "n_total": n_total,
            "n_window": 0,
            "n_accepted": 0,
            "fpr_or_tpr": 0.0,
            "median": None,
            "p90": None,
            "p95": None,
            "p99": None,
            "max": None,
        }
    arr = np.asarray(valid, dtype=float)
    # Unconditional 95th percentile over all probes (windowless probes treated as -inf)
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
        "median": float(np.median(arr)),
        "p90": float(np.percentile(arr, 90.0)),
        "p95_conditional": float(np.percentile(arr, 95.0)),
        "p95_unconditional": p95_uncond,
        "p99_conditional": float(np.percentile(arr, 99.0)),
        "max": float(arr[-1]),
    }


def _eval_null_probe(args):
    seed, spacing_um, broadband_ramp = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(
        N_CONTACTS, N_SAMPLES, FS, z0=16, snr=0.0, rng=rng
    )
    lfp = rec.lfp
    if broadband_ramp:
        t = np.linspace(-0.5, 0.5, N_CONTACTS)
        gains = np.exp(np.log(4.0) * t)  # 4x voltage ramp (16x power ramp)
        lfp = gains[:, None] * lfp
    r2 = vflip2_from_lfp(lfp, FS, contact_spacing_um=spacing_um)
    rgi = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=spacing_um)
    return {
        "v2_omega": r2.omega,
        "v2_cross": r2.crossover_channel,
        "gi_omega": rgi.omega,
        "gi_cross": rgi.crossover_channel,
    }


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
        errs = [
            abs(float(r[f"{prefix}_cross"]) - r["target_z"])
            for r in acc if r[f"{prefix}_cross"] is not None
        ]
        out[prefix] = {
            "n_total": n,
            "n_accepted": len(acc),
            "accept_rate": float(len(acc) / n),
            "n_localized_1c": len(hit),
            "recovery_rate_1c": float(len(hit) / n),
            "orient_accuracy_given_acc": float(len(orient_ok) / len(acc)) if acc else None,
            "median_abs_err_c": float(np.median(errs)) if errs else None,
        }
    return out


def run(n_null: int = 200, n_planted: int = 100, seed: int = 0) -> dict:
    root_ss = np.random.SeedSequence(seed)
    null_tasks = []
    for spacing in SPACINGS_UM:
        kids = root_ss.spawn(n_null)
        for k in kids:
            null_tasks.append((("null", spacing), (k, spacing, False)))

    ramp_kids = root_ss.spawn(n_null)
    ramp_tasks = [(("ramp", 100.0), (k, 100.0, True)) for k in ramp_kids]

    planted_tasks = []
    for snr in SNRS:
        for mode in ("uniform", "checker", "random"):
            kids = root_ss.spawn(n_planted)
            for idx, k in enumerate(kids):
                z0 = Z0_RANGE[0] + (idx % (Z0_RANGE[1] - Z0_RANGE[0] + 1))
                planted_tasks.append((("planted", snr, mode), (k, snr, z0, mode, False)))

    inv_kids = root_ss.spawn(n_planted)
    inv_tasks = [
        (("inverted", 4.0, "uniform"), (k, 4.0, Z0_RANGE[0] + (i % (Z0_RANGE[1] - Z0_RANGE[0] + 1)), "uniform", True))
        for i, k in enumerate(inv_kids)
    ]

    all_tasks = null_tasks + ramp_tasks + planted_tasks + inv_tasks
    grouped = {}
    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        fns = [
            _eval_null_probe if key[0] in ("null", "ramp") else _eval_planted_probe
            for key, _ in all_tasks
        ]
        # Submit separately by kind
        null_keys_args = [(k, a) for k, a in (null_tasks + ramp_tasks)]
        planted_keys_args = [(k, a) for k, a in (planted_tasks + inv_tasks)]
        null_res = list(pool.map(_eval_null_probe, [a for _, a in null_keys_args]))
        planted_res = list(pool.map(_eval_planted_probe, [a for _, a in planted_keys_args]))

    for (key, _), res in zip(null_keys_args, null_res):
        grouped.setdefault(key, []).append(res)
    for (key, _), res in zip(planted_keys_args, planted_res):
        grouped.setdefault(key, []).append(res)

    # Determine calibrated 95th-percentile threshold at canonical 100 um spacing
    ref_null = grouped[("null", 100.0)]
    ref_valid = sorted(float(r["gi_omega"]) for r in ref_null if r["gi_omega"] is not None)
    n_ref = len(ref_null)
    ref_sorted = [-np.inf] * (n_ref - len(ref_valid)) + ref_valid
    pos = 0.95 * (n_ref - 1)
    lo_i, hi_i = int(math.floor(pos)), int(math.ceil(pos))
    calibrated_cut_100 = float(ref_sorted[lo_i] + (pos - lo_i) * (ref_sorted[hi_i] - ref_sorted[lo_i]))
    # Round up cleanly to 2 decimal places for a conservative <= 5% FPR at 100 um
    calibrated_cut = math.ceil(calibrated_cut_100 * 100.0) / 100.0

    null_summary = {}
    for spacing in SPACINGS_UM:
        rows = grouped[("null", spacing)]
        null_summary[f"{spacing:g}"] = {
            "v2_at_6": _summarize_omegas([r["v2_omega"] for r in rows], VFLIP2_OMEGA_CUT),
            "gi_at_6": _summarize_omegas([r["gi_omega"] for r in rows], 6.0),
            "gi_at_cal": _summarize_omegas([r["gi_omega"] for r in rows], calibrated_cut),
        }

    ramp_rows = grouped[("ramp", 100.0)]
    ramp_summary = {
        "v2_at_6": _summarize_omegas([r["v2_omega"] for r in ramp_rows], VFLIP2_OMEGA_CUT),
        "gi_at_6": _summarize_omegas([r["gi_omega"] for r in ramp_rows], 6.0),
        "gi_at_cal": _summarize_omegas([r["gi_omega"] for r in ramp_rows], calibrated_cut),
    }

    planted_summary = {}
    for snr in SNRS:
        planted_summary[f"{snr:g}"] = {
            mode: _planted_summary(grouped[("planted", snr, mode)], VFLIP2_OMEGA_CUT, calibrated_cut)
            for mode in ("uniform", "checker", "random")
        }

    inv_summary = _planted_summary(grouped[("inverted", 4.0, "uniform")], VFLIP2_OMEGA_CUT, calibrated_cut)

    return {
        "declared_version": jnwb.__version__,
        "seed": seed,
        "n_null": n_null,
        "n_planted": n_planted,
        "vflip2_omega_cut": float(VFLIP2_OMEGA_CUT),
        "vflip_gi_omega_cut_module": float(VFLIP_GI_OMEGA_CUT),
        "calibrated_cut_100um_raw": calibrated_cut_100,
        "calibrated_cut_100um_rounded": calibrated_cut,
        "estimator_sha256": {
            "vflip2_from_lfp": _xflip_receipt.estimator_sha256(vflip2_from_lfp),
            "vflip_gi_from_lfp": _xflip_receipt.estimator_sha256(vflip_gi_from_lfp),
        },
        "null_by_spacing_um": null_summary,
        "broadband_ramp_null_100um": ramp_summary,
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
    cut = data["calibrated_cut_100um_rounded"]
    lines = [
        "# vFLIP-GI Synthetic Calibration & Nuisance Receipt",
        "",
        f"- Declared version: `{data['declared_version']}`, seed `{data['seed']}`, "
        f"`n_null={data['n_null']}`, `n_planted={data['n_planted']}`.",
        f"- Calibrated 100 um 95th-percentile threshold: `{data['calibrated_cut_100um_raw']:.4f}` "
        f"(rounded up to `{cut:.2f}`; module constant `{data['vflip_gi_omega_cut_module']:.2f}`).",
        "",
        "## 1. Null FPR (`snr=0`) Across Contact Spacings",
        "",
        "| Spacing (um) | vFLIP2 FPR (@6.0) | vFLIP-GI FPR (@6.0) | vFLIP-GI FPR (@cal) | vFLIP-GI p95 (uncond) |",
        "|---|---|---|---|---|",
    ]
    for sp in SPACINGS_UM:
        row = data["null_by_spacing_um"][f"{sp:g}"]
        p95 = row["gi_at_cal"]["p95_unconditional"]
        p95_s = f"{p95:.3f}" if p95 is not None else "None"
        lines.append(
            f"| {sp:g} | {row['v2_at_6']['fpr_or_tpr']:.3f} | {row['gi_at_6']['fpr_or_tpr']:.3f} | "
            f"{row['gi_at_cal']['fpr_or_tpr']:.3f} | {p95_s} |"
        )
    ramp = data["broadband_ramp_null_100um"]
    lines += [
        "",
        "## 2. Broadband 4x Voltage Ramp Null (`snr=0`, 100 um)",
        "",
        f"- vFLIP2 (@6.0): FPR `{ramp['v2_at_6']['fpr_or_tpr']:.3f}`",
        f"- vFLIP-GI (@{cut:.2f}): FPR `{ramp['gi_at_cal']['fpr_or_tpr']:.3f}`",
        "",
        "## 3. Planted Motif Recovery (`100 um`, `|z_hat - z_0| <= 1` contact)",
        "",
        "| SNR | Gain Mode | vFLIP2 Accept | vFLIP2 Recov@1c | vFLIP-GI Accept | vFLIP-GI Recov@1c |",
        "|---|---|---|---|---|---|",
    ]
    for snr in SNRS:
        for mode in ("uniform", "checker", "random"):
            cell = data["planted_recovery"][f"{snr:g}"][mode]
            lines.append(
                f"| {snr:g} | {mode} | {cell['v2']['accept_rate']:.2f} | {cell['v2']['recovery_rate_1c']:.2f} | "
                f"{cell['gi']['accept_rate']:.2f} | {cell['gi']['recovery_rate_1c']:.2f} |"
            )
    inv = data["inverted_snr4_uniform"]
    lines += [
        "",
        "## 4. Inverted Orientation Check (`snr=4`, uniform gain, 100 um)",
        "",
        f"- vFLIP2: accept `{inv['v2']['accept_rate']:.2f}`, recov@1c `{inv['v2']['recovery_rate_1c']:.2f}`, "
        f"orient acc `{inv['v2']['orient_accuracy_given_acc']}`",
        f"- vFLIP-GI: accept `{inv['gi']['accept_rate']:.2f}`, recov@1c `{inv['gi']['recovery_rate_1c']:.2f}`, "
        f"orient acc `{inv['gi']['orient_accuracy_given_acc']}`",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-null", type=int, default=200)
    parser.add_argument("--n-planted", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=pathlib.Path, default=OUT_DIR)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    if args.smoke:
        data = run(n_null=8, n_planted=8, seed=args.seed)
        print(
            f"smoke: calibrated_cut={data['calibrated_cut_100um_rounded']:.2f} "
            f"(raw={data['calibrated_cut_100um_raw']:.4f}) in {time.perf_counter() - t0:.1f} s"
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
        f"calibrated_cut={data['calibrated_cut_100um_rounded']:.2f} "
        f"(raw={data['calibrated_cut_100um_raw']:.4f}) in {time.perf_counter() - t0:.1f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
