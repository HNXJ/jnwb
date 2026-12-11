"""Independent geometry-conditioned calibration & control suite for vFLIP-GI.

    python scripts/calibrate_vflip_gi.py [--n-cal 200] [--n-eval 200] [--n-ctrl 100] [--smoke]

All recordings are synthetic (`jnwb.testing.synth_vflip2_crossover` and matched AR(1)
single-band generators). Zero project or session data is used.

Suites:
  A. Geometry-conditioned null calibration (cal_seed=0) across (spacing_um, n_channels)
     and independent held-out evaluation (eval_seed=10000), including intermediate
     held-out geometries via log-bilinear interpolation.
  B. Single-band biological-gradient controls (superficial_gamma_only,
     deep_alphabeta_only, opposing_laminar_motif) testing log-spectral closure.
  C. Normalization-band sensitivity sweep across norm_band_hz choices.
  D. Held-out planted gain-perturbation recovery (uniform, checkerboard, random).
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
from scipy import signal  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb.laminar._vflip2 import LAYER4_THICKNESS_MM, OMEGA_CUT as VFLIP2_OMEGA_CUT  # noqa: E402
from jnwb.laminar import vflip2_from_lfp, vflip_gi_from_lfp  # noqa: E402
from jnwb.testing import synth_vflip2_crossover  # noqa: E402
from jnwb.testing.synth import VFLIP2_HIGH_BAND_HZ, VFLIP2_LOW_BAND_HZ  # noqa: E402

OUT_DIR = ROOT / "artifacts" / "benchmarks" / "calibration"
STEM = "vflip_gi_calibration"
FS = 1000.0
N_SAMPLES = 5000
CAL_SEED = 0
EVAL_SEED = 10000
CTRL_SEED = 20000
MAX_WORKERS = 11

SPACINGS_UM = (25.0, 40.0, 50.0, 100.0, 150.0, 200.0)
N_CHANNELS_GRID = (16, 24, 32, 64, 128)
INTERMEDIATE_GEOMS = ((30.0, 64), (75.0, 40), (125.0, 32))
NORM_BANDS = (
    ("default_4_150", None),
    ("8_150", (8.0, 150.0)),
    ("4_120", (4.0, 120.0)),
    ("10_100", (10.0, 100.0)),
    ("1_150", (1.0, 150.0)),
)
CUT_FLOOR = 4.0


def _finite_or_none(value):
    if isinstance(value, dict):
        return {k: _finite_or_none(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_or_none(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _is_feasible(spacing_um: float, n_channels: int) -> bool:
    return (n_channels - 1) * spacing_um >= LAYER4_THICKNESS_MM * 1000.0


def _uncond_q95(omegas: list[float | None]) -> tuple[float | None, float]:
    valid = sorted(float(w) for w in omegas if w is not None and math.isfinite(w))
    n = len(omegas)
    if n == 0 or len(valid) == 0:
        return None, 0.0
    win_rate = len(valid) / n
    all_sorted = [-np.inf] * (n - len(valid)) + valid
    pos = 0.95 * (n - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if math.isfinite(all_sorted[lo]) and math.isfinite(all_sorted[hi]):
        q95 = float(all_sorted[lo] + (pos - lo) * (all_sorted[hi] - all_sorted[lo]))
    else:
        q95 = float(valid[-1])  # <5% window rate: conservative max observed
    return q95, float(win_rate)


def _eval_null_geom(args):
    seed, spacing_um, n_channels = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(
        n_channels, N_SAMPLES, FS, z0=n_channels // 2, snr=0.0, rng=rng
    )
    r2 = vflip2_from_lfp(rec.lfp, FS, contact_spacing_um=spacing_um)
    rgi = vflip_gi_from_lfp(rec.lfp, FS, contact_spacing_um=spacing_um, omega_cut=0.0)
    return (r2.omega, rgi.omega)


def _n_windows(spacing_um: float, n_channels: int) -> tuple[int, int]:
    """Exact (minrange, n_windows) searched by vflip_gi for a geometry."""
    intdist = spacing_um / 1000.0
    step = int(math.floor(abs(0.1 / intdist) + 0.5))
    minrange = int(math.ceil(LAYER4_THICKNESS_MM / intdist))
    if step <= 0 or n_channels < minrange + 1:
        return minrange, 0
    cnt = 0
    for prox in range(1, n_channels - minrange + 2, step):
        cnt += len(range(prox + minrange, n_channels + 1, step))
    return minrange, cnt


def fit_geometry_model(cal_details: dict[str, dict]) -> tuple[list[float], float]:
    """Fit 4-parameter model strictly on cal_seed=0 cells with cal_window_rate >= 0.08."""
    xs, ys = [], []
    for row in cal_details.values():
        if row["cal_window_rate"] >= 0.08 and row["cal_q95_raw"] is not None:
            sp, nch = float(row["spacing_um"]), int(row["n_channels"])
            minrange, nw = _n_windows(sp, nch)
            if nw > 0:
                xs.append([1.0, math.log(sp), math.log(1.0 + nw), 1.0 / minrange])
                ys.append(float(row["cal_q95_raw"]))
    X = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    delta = max(0.25, float(1.645 * np.std(resid, ddof=1)))
    return [float(b) for b in beta], float(delta)


def predict_omega_cut(
    model_coeffs: tuple[list[float], float],
    spacing_um: float,
    n_channels: int,
) -> float:
    """Predict geometry-conditioned omega_cut from fitted 4-parameter model + cal offset."""
    beta, delta = model_coeffs
    minrange, nw = _n_windows(float(spacing_um), int(n_channels))
    if nw <= 0:
        return CUT_FLOOR
    val = (
        beta[0]
        + beta[1] * math.log(float(spacing_um))
        + beta[2] * math.log(1.0 + nw)
        + beta[3] / float(minrange)
        + delta
    )
    return float(max(CUT_FLOOR, math.ceil(val * 100.0) / 100.0))


def _make_single_band_lfp(seed, mode: str, z0: int, n_channels: int = 32, snr: float = 4.0) -> np.ndarray:
    """Matched AR(1) probe with single-band or opposing laminar gradients."""
    gen = np.random.default_rng(seed)
    tau_s = 0.03
    phi = float(np.exp(-1.0 / (FS * tau_s)))
    innovation_sd = float(np.sqrt(1.0 - phi * phi))
    first = gen.normal(0.0, 1.0, size=n_channels)
    innovations = gen.normal(0.0, innovation_sd, size=(n_channels, N_SAMPLES - 1))
    bg = signal.lfilter([1.0], [1.0, -phi], np.concatenate([first[:, None], innovations], axis=1), axis=-1)

    sos_low = signal.butter(4, VFLIP2_LOW_BAND_HZ, btype="bandpass", fs=FS, output="sos")
    sos_high = signal.butter(4, VFLIP2_HIGH_BAND_HZ, btype="bandpass", fs=FS, output="sos")
    src_low = signal.sosfiltfilt(sos_low, gen.normal(0.0, 1.0, size=(n_channels, N_SAMPLES)), axis=-1)
    src_high = signal.sosfiltfilt(sos_high, gen.normal(0.0, 1.0, size=(n_channels, N_SAMPLES)), axis=-1)
    src_low = src_low / src_low.std(axis=-1, keepdims=True)
    src_high = src_high / src_high.std(axis=-1, keepdims=True)

    contacts = np.arange(n_channels, dtype=float)
    grad = np.clip(0.5 + (contacts - z0) / (n_channels - 1), 0.05, 0.95)
    if mode == "opposing":
        w_l, w_h = grad, 1.0 - grad
    elif mode == "superficial_gamma_only":
        w_l, w_h = np.full(n_channels, 0.5), 1.0 - grad
    elif mode == "deep_alphabeta_only":
        w_l, w_h = grad, np.full(n_channels, 0.5)
    else:
        raise ValueError(mode)
    planted = np.sqrt(snr) * (np.sqrt(w_l)[:, None] * src_low + np.sqrt(w_h)[:, None] * src_high)
    return bg + planted


def _eval_single_band(args):
    seed, mode, z0, cut = args
    lfp = _make_single_band_lfp(seed, mode, z0)
    r2 = vflip2_from_lfp(lfp, FS, contact_spacing_um=100.0)
    rgi = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=100.0, omega_cut=cut)
    return {
        "z0": z0,
        "v2_acc": bool(r2.accepted),
        "v2_orient": r2.orientation,
        "v2_err": abs(float(r2.crossover_channel) - z0) if r2.accepted and r2.crossover_channel is not None else None,
        "gi_acc": bool(rgi.accepted),
        "gi_orient": rgi.orientation,
        "gi_err": abs(float(rgi.crossover_channel) - z0) if rgi.accepted and rgi.crossover_channel is not None else None,
    }


def _eval_norm_band(args):
    seed, z0, cut = args
    lfp = _make_single_band_lfp(seed, "opposing", z0)
    ref = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=100.0, omega_cut=cut, norm_band_hz=None)
    row = {}
    for name, nb in NORM_BANDS:
        res = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=100.0, omega_cut=cut, norm_band_hz=nb)
        row[name] = {
            "acc": bool(res.accepted),
            "orient": res.orientation,
            "cross": res.crossover_channel,
            "dz_vs_ref": (
                abs(float(res.crossover_channel) - float(ref.crossover_channel))
                if (res.accepted and ref.accepted and res.crossover_channel is not None and ref.crossover_channel is not None)
                else None
            ),
        }
    return row


def _eval_gain_recovery(args):
    seed, z0, mode, cut = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(32, N_SAMPLES, FS, z0=z0, snr=4.0, rng=rng)
    lfp = rec.lfp
    if mode == "checker":
        gains = np.where(np.arange(32) % 2 == 1, 1.5, 1.0)
        lfp = gains[:, None] * lfp
    elif mode == "random":
        gains = np.exp(rng.uniform(-np.log(2.0), np.log(2.0), size=32))
        lfp = gains[:, None] * lfp
    r2 = vflip2_from_lfp(lfp, FS, contact_spacing_um=100.0)
    rgi = vflip_gi_from_lfp(lfp, FS, contact_spacing_um=100.0, omega_cut=cut)
    return {
        "v2_acc": bool(r2.accepted),
        "gi_acc": bool(rgi.accepted),
        "v2_orient_ok": r2.orientation == "upright" if r2.accepted else False,
        "gi_orient_ok": rgi.orientation == "upright" if rgi.accepted else False,
    }


def _binom_ci95(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    z = 1.96
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def run(
    n_cal: int = 200,
    n_eval: int = 200,
    n_ctrl: int = 100,
    reuse_cal_from: pathlib.Path | None = None,
) -> dict:
    cal_ss = np.random.SeedSequence(CAL_SEED)
    eval_ss = np.random.SeedSequence(EVAL_SEED)
    ctrl_ss = np.random.SeedSequence(CTRL_SEED)

    feasible_cells = [
        (sp, nch) for sp in SPACINGS_UM for nch in N_CHANNELS_GRID if _is_feasible(sp, nch)
    ]

    # 1. Calibration pass (cal_seed=0)
    if reuse_cal_from is not None:
        prev = json.loads(reuse_cal_from.read_text(encoding="utf-8"))
        cal_details = prev["cal_details"]
    else:
        cal_tasks = []
        for sp, nch in feasible_cells:
            for k in cal_ss.spawn(n_cal):
                cal_tasks.append(((sp, nch), (k, sp, nch)))

        with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
            cal_res = list(pool.map(_eval_null_geom, [a for _, a in cal_tasks]))

        cal_grouped: dict[tuple[float, int], list[tuple]] = {}
        for (cell, _), res in zip(cal_tasks, cal_res):
            cal_grouped.setdefault(cell, []).append(res)

        cal_details = {}
        for cell in feasible_cells:
            gi_omegas = [r[1] for r in cal_grouped[cell]]
            q95, win_rate = _uncond_q95(gi_omegas)
            cal_details[f"{cell[0]:g}_{cell[1]}"] = {
                "spacing_um": cell[0],
                "n_channels": cell[1],
                "cal_window_rate": win_rate,
                "cal_q95_raw": q95,
            }

    model_coeffs = fit_geometry_model(cal_details)
    cal_table: dict[tuple[float, int], float] = {}
    for cell in feasible_cells:
        cval = predict_omega_cut(model_coeffs, cell[0], cell[1])
        cal_table[cell] = cval
        cal_details[f"{cell[0]:g}_{cell[1]}"]["calibrated_cut"] = cval

    # 2. Independent held-out evaluation pass (eval_seed=10000)
    eval_cells = list(feasible_cells) + list(INTERMEDIATE_GEOMS)
    eval_tasks = []
    for sp, nch in eval_cells:
        for k in eval_ss.spawn(n_eval):
            eval_tasks.append(((sp, nch), (k, sp, nch)))

    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        eval_res = list(pool.map(_eval_null_geom, [a for _, a in eval_tasks]))

    eval_grouped: dict[tuple[float, int], list[tuple]] = {}
    for (cell, _), res in zip(eval_tasks, eval_res):
        eval_grouped.setdefault(cell, []).append(res)

    fixed_cut_ref = cal_table[(100.0, 32)]
    heldout_eval = {}
    for cell in eval_cells:
        rows = eval_grouped[cell]
        cut_geom = predict_omega_cut(model_coeffs, cell[0], cell[1])
        k_v2 = sum(1 for w2, _ in rows if w2 is not None and w2 > VFLIP2_OMEGA_CUT)
        k_gi_fixed = sum(1 for _, wgi in rows if wgi is not None and wgi > fixed_cut_ref)
        k_gi_geom = sum(1 for _, wgi in rows if wgi is not None and wgi > cut_geom)
        ci_geom = _binom_ci95(k_gi_geom, len(rows))
        heldout_eval[f"{cell[0]:g}_{cell[1]}"] = {
            "spacing_um": cell[0],
            "n_channels": cell[1],
            "is_intermediate": cell in INTERMEDIATE_GEOMS,
            "cut_geom": round(cut_geom, 4),
            "v2_fpr": k_v2 / len(rows),
            "gi_fixed_fpr": k_gi_fixed / len(rows),
            "gi_geom_fpr": k_gi_geom / len(rows),
            "gi_geom_ci95": [round(ci_geom[0], 4), round(ci_geom[1], 4)],
        }

    # 3. Single-band controls, norm-band sensitivity, and gain recovery (ctrl_seed=20000)
    cut_100_32 = cal_table[(100.0, 32)]
    sb_tasks = []
    for mode in ("opposing", "superficial_gamma_only", "deep_alphabeta_only"):
        for idx, k in enumerate(ctrl_ss.spawn(n_ctrl)):
            z0 = 8 + (idx % 16)
            sb_tasks.append((mode, (k, mode, z0, cut_100_32)))

    nb_tasks = [(k, 8 + (idx % 16), cut_100_32) for idx, k in enumerate(ctrl_ss.spawn(n_ctrl))]

    gain_tasks = []
    for mode in ("uniform", "checker", "random"):
        for idx, k in enumerate(ctrl_ss.spawn(n_ctrl)):
            gain_tasks.append((mode, (k, 8 + (idx % 16), mode, cut_100_32)))

    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        sb_res = list(pool.map(_eval_single_band, [a for _, a in sb_tasks]))
        nb_res = list(pool.map(_eval_norm_band, nb_tasks))
        gain_res = list(pool.map(_eval_gain_recovery, [a for _, a in gain_tasks]))

    sb_summary = {}
    for mode in ("opposing", "superficial_gamma_only", "deep_alphabeta_only"):
        sub = [r for (m, _), r in zip(sb_tasks, sb_res) if m == mode]
        v2_acc = [r for r in sub if r["v2_acc"]]
        gi_acc = [r for r in sub if r["gi_acc"]]
        sb_summary[mode] = {
            "n": len(sub),
            "v2_accept_rate": len(v2_acc) / len(sub),
            "v2_upright_frac": sum(1 for r in v2_acc if r["v2_orient"] == "upright") / len(v2_acc) if v2_acc else None,
            "v2_med_err_c": float(np.median([r["v2_err"] for r in v2_acc])) if v2_acc else None,
            "gi_accept_rate": len(gi_acc) / len(sub),
            "gi_upright_frac": sum(1 for r in gi_acc if r["gi_orient"] == "upright") / len(gi_acc) if gi_acc else None,
            "gi_med_err_c": float(np.median([r["gi_err"] for r in gi_acc])) if gi_acc else None,
        }

    nb_summary = {}
    for name, _ in NORM_BANDS:
        sub = [r[name] for r in nb_res]
        ref_sub = [r["default_4_150"] for r in nb_res]
        dz = [x["dz_vs_ref"] for x in sub if x["dz_vs_ref"] is not None]
        nb_summary[name] = {
            "accept_rate": sum(1 for x in sub if x["acc"]) / len(sub),
            "accept_agree_vs_default": sum(1 for x, y in zip(sub, ref_sub) if x["acc"] == y["acc"]) / len(sub),
            "orient_agree_given_both_acc": (
                sum(1 for x, y in zip(sub, ref_sub) if x["acc"] and y["acc"] and x["orient"] == y["orient"])
                / max(1, sum(1 for x, y in zip(sub, ref_sub) if x["acc"] and y["acc"]))
            ),
            "median_dz_contacts": float(np.median(dz)) if dz else None,
            "max_dz_contacts": float(np.max(dz)) if dz else None,
        }

    gain_summary = {}
    for mode in ("uniform", "checker", "random"):
        sub = [r for (m, _), r in zip(gain_tasks, gain_res) if m == mode]
        gain_summary[mode] = {
            "v2_accept_rate": sum(1 for r in sub if r["v2_acc"]) / len(sub),
            "gi_accept_rate": sum(1 for r in sub if r["gi_acc"]) / len(sub),
        }

    return {
        "declared_version": jnwb.__version__,
        "cal_seed": CAL_SEED,
        "eval_seed": EVAL_SEED,
        "ctrl_seed": CTRL_SEED,
        "n_cal": n_cal,
        "n_eval": n_eval,
        "n_ctrl": n_ctrl,
        "model_coeffs": {"beta": model_coeffs[0], "delta": model_coeffs[1]},
        "cal_table": {f"{k[0]:g}_{k[1]}": v for k, v in cal_table.items()},
        "cal_details": cal_details,
        "heldout_eval": heldout_eval,
        "single_band_controls": sb_summary,
        "norm_band_sensitivity": nb_summary,
        "gain_recovery_snr4": gain_summary,
        "environment": {
            "jnwb": jnwb.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "python": platform.python_version(),
        },
    }


def render(data: dict) -> str:
    lines = [
        "# vFLIP-GI Geometry-Conditioned Calibration & Control Receipt",
        "",
        f"- Declared version `{data['declared_version']}` | `cal_seed={data['cal_seed']}` (`n={data['n_cal']}`) | "
        f"`eval_seed={data['eval_seed']}` (`n={data['n_eval']}`) | `ctrl_seed={data['ctrl_seed']}` (`n={data['n_ctrl']}`).",
        f"- Reference `(100 um, 32 ch)` cut: `{data['cal_table']['100_32']:.2f}`.",
        "",
        "## 1. Held-Out Null FPR (`eval_seed=10000`, `snr=0`)",
        "",
        "| Spacing (um) | N_ch | Interp | Cut_geom | vFLIP2 (@6.0) | GI (@fixed) | GI (@geom) [95% CI] |",
        "|---|---|---|---|---|---|---|",
    ]
    for key, row in data["heldout_eval"].items():
        ci = row["gi_geom_ci95"]
        lines.append(
            f"| {row['spacing_um']:g} | {row['n_channels']} | {row['is_intermediate']} | "
            f"{row['cut_geom']:.2f} | {row['v2_fpr']:.3f} | {row['gi_fixed_fpr']:.3f} | "
            f"{row['gi_geom_fpr']:.3f} [{ci[0]:.3f}, {ci[1]:.3f}] |"
        )
    lines += [
        "",
        "## 2. Single-Band Biological-Gradient Controls (`snr=4`, 100 um, 32 ch)",
        "",
        "| Generator Mode | vFLIP2 Accept | vFLIP2 Upright | vFLIP-GI Accept | vFLIP-GI Upright |",
        "|---|---|---|---|---|",
    ]
    for mode, row in data["single_band_controls"].items():
        v2u = f"{row['v2_upright_frac']:.2f}" if row["v2_upright_frac"] is not None else "-"
        giu = f"{row['gi_upright_frac']:.2f}" if row["gi_upright_frac"] is not None else "-"
        lines.append(
            f"| {mode} | {row['v2_accept_rate']:.2f} | {v2u} | {row['gi_accept_rate']:.2f} | {giu} |"
        )
    lines += [
        "",
        "## 3. Normalization-Band Sensitivity (`snr=4`, opposing motif)",
        "",
        "| Norm Band (Hz) | Accept Rate | Agree vs Default | Orient Agree | Median |Δz| (c) | Max |Δz| (c) |",
        "|---|---|---|---|---|---|",
    ]
    for name, row in data["norm_band_sensitivity"].items():
        med = f"{row['median_dz_contacts']:.1f}" if row["median_dz_contacts"] is not None else "-"
        mx = f"{row['max_dz_contacts']:.1f}" if row["max_dz_contacts"] is not None else "-"
        lines.append(
            f"| {name} | {row['accept_rate']:.2f} | {row['accept_agree_vs_default']:.2f} | "
            f"{row['orient_agree_given_both_acc']:.2f} | {med} | {mx} |"
        )
    lines += [
        "",
        "## 4. Held-Out Gain Perturbation Recovery (`snr=4`, 100 um, 32 ch)",
        "",
    ]
    for mode, row in data["gain_recovery_snr4"].items():
        lines.append(f"- `{mode}`: vFLIP2 accept `{row['v2_accept_rate']:.2f}`, vFLIP-GI accept `{row['gi_accept_rate']:.2f}`.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-cal", type=int, default=200)
    parser.add_argument("--n-eval", type=int, default=200)
    parser.add_argument("--n-ctrl", type=int, default=100)
    parser.add_argument("--out", type=pathlib.Path, default=OUT_DIR)
    parser.add_argument("--reuse-cal-from", type=pathlib.Path, default=None)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    if args.smoke:
        data = run(n_cal=10, n_eval=10, n_ctrl=10)
        max_fpr = max(r["gi_geom_fpr"] for r in data["heldout_eval"].values())
        print(
            f"smoke: {len(data['cal_table'])} cells, ref_100_32={data['cal_table']['100_32']:.2f}, "
            f"max_heldout_fpr={max_fpr:.3f} in {time.perf_counter() - t0:.1f} s"
        )
        return 0

    data = run(n_cal=args.n_cal, n_eval=args.n_eval, n_ctrl=args.n_ctrl, reuse_cal_from=args.reuse_cal_from)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{STEM}_raw.json").write_text(
        json.dumps(_finite_or_none(data), indent=2, allow_nan=False),
        encoding="utf-8",
        newline="\n",
    )
    (args.out / f"{STEM}.md").write_text(render(data), encoding="utf-8", newline="\n")
    max_fpr = max(r["gi_geom_fpr"] for r in data["heldout_eval"].values())
    print(
        f"wrote {STEM}.md and {STEM}_raw.json: {len(data['cal_table'])} cells, "
        f"ref_100_32={data['cal_table']['100_32']:.2f}, max_heldout_fpr={max_fpr:.3f} "
        f"in {time.perf_counter() - t0:.1f} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
