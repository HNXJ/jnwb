"""Independent synthetic calibration and validation of ``vflip_aperiodic_gi``.

    python scripts/calibrate_vflip_aperiodic.py [--n-null 200] [--n-planted 100]

Writes ``artifacts/benchmarks/calibration/vflip_aperiodic_calibration.md`` and
``vflip_aperiodic_calibration_raw.json``.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import os
import pathlib
import platform
import sys
import time

import numpy as np
import scipy
from scipy.ndimage import gaussian_filter1d

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb.laminar import vflip_aperiodic_gi, vflip_aperiodic_gi_from_lfp, vflip_gi  # noqa: E402
from jnwb.testing import synth_ar_noise, synth_white_noise  # noqa: E402
from scripts import calibrate_xflip as _xflip_receipt  # noqa: E402

OUT_DIR = ROOT / "artifacts" / "benchmarks" / "calibration"
STEM = "vflip_aperiodic_calibration"
FS = 1000.0
N_SAMPLES = 5000


def estimator_shas() -> dict[str, str]:
    """Return AST-normalized SHA-256 digests of ``vflip_aperiodic_gi_from_lfp`` and ``vflip_gi``."""
    return {
        "vflip_aperiodic_gi_from_lfp": _xflip_receipt.estimator_sha256(vflip_aperiodic_gi_from_lfp),
        "vflip_gi": _xflip_receipt.estimator_sha256(vflip_gi),
    }


def _eval_null_family(
    family: str, n_trials: int, seed_base: int, null_method: str = "permutation"
) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    accepted_count = 0
    for i in range(n_trials):
        rng = np.random.default_rng(seed_base + i)
        if family == "white_noise":
            lfp = synth_white_noise((24, N_SAMPLES), rng=rng)
            res = vflip_aperiodic_gi_from_lfp(
                lfp, FS, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "ar_background":
            lfp = synth_ar_noise(N_SAMPLES, n_channels=24, tau_s=0.03, fs=FS, rng=rng)
            res = vflip_aperiodic_gi_from_lfp(
                lfp, FS, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "gain_and_tilt_null":
            noise = np.exp(rng.normal(0.0, 0.12, size=(24, freqs.size)))
            gains = rng.uniform(0.2, 10.0, size=24)
            exponents = np.linspace(1.0, 2.5, 24)
            psd = (gains[:, None] ** 2) * (freqs[None, :] ** (-exponents[:, None])) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "gamma_only_ramp":
            noise = np.exp(rng.normal(0.0, 0.12, size=(24, freqs.size)))
            psd = (freqs[None, :] ** -1.5) * np.exp(
                1.0 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2)
                * np.linspace(1.0, 0.0, 24)[:, None]
            ) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "beta_only_ramp":
            noise = np.exp(rng.normal(0.0, 0.12, size=(24, freqs.size)))
            psd = (freqs[None, :] ** -1.5) * np.exp(
                1.0 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2)
                * np.linspace(0.0, 1.0, 24)[:, None]
            ) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "parallel_bands":
            noise = np.exp(rng.normal(0.0, 0.12, size=(24, freqs.size)))
            ramp = np.linspace(0.0, 1.0, 24)[:, None]
            psd = (freqs[None, :] ** -1.5) * np.exp(
                1.0 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * ramp
                + 1.0 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * ramp
            ) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "neuropixels_null":
            noise = np.exp(rng.normal(0.0, 0.12, size=(128, freqs.size)))
            gains = rng.uniform(0.2, 10.0, size=128)
            exponents = np.linspace(1.0, 2.2, 128)
            psd = (gains[:, None] ** 2) * (freqs[None, :] ** (-exponents[:, None])) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=20.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "curved_knee_gradient":
            # Stress control: depth-varying Lorentzian knee (violates linear log-log background)
            noise = np.exp(rng.normal(0.0, 0.08, size=(24, freqs.size)))
            knees = np.linspace(2.0, 40.0, 24)[:, None]
            psd = (1.0 / ((knees ** 2) + (freqs[None, :] ** 2))) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "spatially_correlated_ar":
            # Stress control: strong shared common-mode AR(1) across contacts
            lfp_ar = synth_ar_noise(N_SAMPLES, n_channels=24, tau_s=0.03, fs=FS, rng=rng)
            common = rng.normal(0.0, 1.0, size=N_SAMPLES)
            lfp = lfp_ar + 2.0 * common[None, :]
            res = vflip_aperiodic_gi_from_lfp(
                lfp, FS, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        elif family == "smooth_random_profiles":
            # Stress control: independent spatially smooth random low/high profiles (no true trend)
            low_p = gaussian_filter1d(rng.normal(0.0, 1.0, size=24), sigma=2.0)[:, None]
            high_p = gaussian_filter1d(rng.normal(0.0, 1.0, size=24), sigma=2.0)[:, None]
            low_p = low_p - np.min(low_p)
            high_p = high_p - np.min(high_p)
            noise = np.exp(rng.normal(0.0, 0.08, size=(24, freqs.size)))
            psd = (freqs[None, :] ** -1.5) * np.exp(
                0.7 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_p
                + 0.7 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_p
            ) * noise
            res = vflip_aperiodic_gi(
                psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
        else:
            raise ValueError(f"unknown family {family!r}")
        if res.accepted:
            accepted_count += 1
    return {
        "family": family,
        "n_trials": n_trials,
        "accepted": accepted_count,
        "fpr": float(accepted_count / n_trials),
    }


def _eval_planted_depth(
    frac_depth: float, n_trials: int, seed_base: int, null_method: str = "permutation"
) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    c_true = frac_depth * (n_ch - 1)
    low_prof = np.clip((depth - frac_depth) / max(1e-6, 1.0 - frac_depth), 0.0, 1.0)[:, None]
    high_prof = np.clip((frac_depth - depth) / max(1e-6, frac_depth), 0.0, 1.0)[:, None]

    ap_acc = 0
    ap_errs = []
    ap_signed = []
    gi_acc = 0
    gi_errs = []
    gi_signed = []
    max_inv_diff = 0.0

    for i in range(n_trials):
        rng = np.random.default_rng(seed_base + i)
        noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
        psd = (freqs[None, :] ** -1.5) * np.exp(
            0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
            + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
        ) * noise
        res_ap = vflip_aperiodic_gi(
            psd, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
        )
        if res_ap.accepted and res_ap.crossover_contact is not None:
            ap_acc += 1
            err = res_ap.crossover_contact - c_true
            ap_errs.append(abs(err))
            ap_signed.append(err)

        if i < 20:
            gains = rng.uniform(0.2, 10.0, size=n_ch)
            deltas = rng.uniform(-1.0, 1.0, size=n_ch)
            psd_t = (gains[:, None] ** 2) * (freqs[None, :] ** (-deltas[:, None])) * psd
            res_t = vflip_aperiodic_gi(
                psd_t, freqs, contact_spacing_um=100.0, n_permutations=400, null_method=null_method, rng=seed_base + i
            )
            if res_ap.crossover_contact is not None and res_t.crossover_contact is not None:
                max_inv_diff = max(max_inv_diff, abs(res_ap.crossover_contact - res_t.crossover_contact))

        res_gi = vflip_gi(psd, freqs, contact_spacing_um=100.0)
        if res_gi.accepted and res_gi.crossover_channel is not None:
            gi_acc += 1
            err_g = float(res_gi.crossover_channel) - c_true
            gi_errs.append(abs(err_g))
            gi_signed.append(err_g)

    return {
        "frac_depth": frac_depth,
        "c_true": c_true,
        "n_trials": n_trials,
        "ap_tpr": float(ap_acc / n_trials),
        "ap_med_abs_err": float(np.median(ap_errs)) if ap_errs else float("nan"),
        "ap_mean_signed_bias": float(np.mean(ap_signed)) if ap_signed else float("nan"),
        "gi_tpr": float(gi_acc / n_trials),
        "gi_med_abs_err": float(np.median(gi_errs)) if gi_errs else float("nan"),
        "gi_mean_signed_bias": float(np.mean(gi_signed)) if gi_signed else float("nan"),
        "max_invariance_diff": float(max_inv_diff),
    }


def run_calibration(n_null: int = 200, n_planted: int = 100, out_dir: pathlib.Path = OUT_DIR) -> dict:
    t0 = time.perf_counter()
    null_families = (
        "white_noise",
        "ar_background",
        "gain_and_tilt_null",
        "gamma_only_ramp",
        "beta_only_ramp",
        "parallel_bands",
        "neuropixels_null",
        "curved_knee_gradient",
        "spatially_correlated_ar",
        "smooth_random_profiles",
    )
    planted_depths = (0.2, 0.3, 0.5, 0.7, 0.8)
    heldout_ss = np.random.SeedSequence(0x31A9E2)
    heldout_children = heldout_ss.spawn(len(null_families) + len(planted_depths))
    heldout_null_seeds = [
        int(c.generate_state(1, dtype=np.uint32)[0]) + 10_000_000
        for c in heldout_children[: len(null_families)]
    ]
    heldout_planted_seeds = [
        int(c.generate_state(1, dtype=np.uint32)[0]) + 20_000_000
        for c in heldout_children[len(null_families) :]
    ]
    phase_null_families = (
        "white_noise",
        "gain_and_tilt_null",
        "gamma_only_ramp",
        "beta_only_ramp",
        "neuropixels_null",
        "smooth_random_profiles",
    )
    phase_ss = np.random.SeedSequence(0x5A7E01)
    phase_children = phase_ss.spawn(len(phase_null_families) + len(planted_depths))
    phase_null_seeds = [
        int(c.generate_state(1, dtype=np.uint32)[0]) + 30_000_000
        for c in phase_children[: len(phase_null_families)]
    ]
    phase_planted_seeds = [
        int(c.generate_state(1, dtype=np.uint32)[0]) + 40_000_000
        for c in phase_children[len(phase_null_families) :]
    ]
    with futures.ProcessPoolExecutor(max_workers=8) as pool:
        null_futs = [
            pool.submit(_eval_null_family, fam, n_null, 100000 + idx * 1000)
            for idx, fam in enumerate(null_families)
        ]
        planted_futs = [
            pool.submit(_eval_planted_depth, d, n_planted, 200000 + idx * 1000)
            for idx, d in enumerate(planted_depths)
        ]
        ho_null_futs = [
            pool.submit(_eval_null_family, fam, n_null, heldout_null_seeds[idx])
            for idx, fam in enumerate(null_families)
        ]
        ho_planted_futs = [
            pool.submit(_eval_planted_depth, d, n_planted, heldout_planted_seeds[idx])
            for idx, d in enumerate(planted_depths)
        ]
        ph_null_futs = [
            pool.submit(_eval_null_family, fam, n_null, phase_null_seeds[idx], "phase_randomization")
            for idx, fam in enumerate(phase_null_families)
        ]
        ph_planted_futs = [
            pool.submit(_eval_planted_depth, d, n_planted, phase_planted_seeds[idx], "phase_randomization")
            for idx, d in enumerate(planted_depths)
        ]
        null_rows = [f.result() for f in null_futs]
        planted_rows = [f.result() for f in planted_futs]
        heldout_null_rows = [f.result() for f in ho_null_futs]
        heldout_planted_rows = [f.result() for f in ho_planted_futs]
        phase_rand_null_rows = [f.result() for f in ph_null_futs]
        phase_rand_planted_rows = [f.result() for f in ph_planted_futs]
    elapsed = time.perf_counter() - t0
    shas = estimator_shas()

    raw = {
        "schema_version": 2,
        "estimator_sha256": shas,
        "environment": {
            "jnwb": jnwb.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "python": platform.python_version(),
        },
        "n_null": n_null,
        "n_planted": n_planted,
        "heldout_seed_sequence": "0x31A9E2",
        "phase_rand_seed_sequence": "0x5A7E01",
        "elapsed_s": round(elapsed, 2),
        "null_rows": null_rows,
        "planted_rows": planted_rows,
        "heldout_null_rows": heldout_null_rows,
        "heldout_planted_rows": heldout_planted_rows,
        "phase_rand_null_rows": phase_rand_null_rows,
        "phase_rand_planted_rows": phase_rand_planted_rows,
    }

    lines = [
        "# vFLIP-Aperiodic-GI calibration and control receipt",
        "",
        f"Generated by `python scripts/calibrate_vflip_aperiodic.py` from estimator SHA-256 "
        f"`{shas['vflip_aperiodic_gi_from_lfp'][:16]}` (`vflip_gi`: `{shas['vflip_gi'][:16]}`; "
        f"{elapsed:.1f} s; jnwb {jnwb.__version__}, numpy {np.__version__}, scipy {scipy.__version__}, "
        f"Python {platform.python_version()}).",
        "",
        "## Null and stress controls (development / in-sample stream)",
        "",
        "| Family | Trials | Accepted | FPR |",
        "|---|---|---|---|",
    ]
    for r in null_rows:
        lines.append(f"| `{r['family']}` | {r['n_trials']} | {r['accepted']} | {r['fpr']:.3f} |")
    lines += [
        "",
        "## Planted crossover localization (development / in-sample stream: `vflip_aperiodic_gi` vs `vflip_gi`)",
        "",
        "| Depth | True contact | Aperiodic TPR | Aperiodic med err | Aperiodic signed bias | GI TPR | GI med err | GI signed bias | Max invariance diff |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in planted_rows:
        lines.append(
            f"| {r['frac_depth']:.1f} | {r['c_true']:.1f} | {r['ap_tpr']:.3f} | "
            f"{r['ap_med_abs_err']:.2f} | {r['ap_mean_signed_bias']:+.2f} | "
            f"{r['gi_tpr']:.3f} | {r['gi_med_abs_err']:.2f} | {r['gi_mean_signed_bias']:+.2f} | "
            f"{r['max_invariance_diff']:.2e} |"
        )
    lines += [
        "",
        "## Null and stress controls (disjoint held-out stream, `SeedSequence(0x31A9E2)`)",
        "",
        "| Family | Trials | Accepted | FPR |",
        "|---|---|---|---|",
    ]
    for r in heldout_null_rows:
        lines.append(f"| `{r['family']}` | {r['n_trials']} | {r['accepted']} | {r['fpr']:.3f} |")
    lines += [
        "",
        "## Planted crossover localization (disjoint held-out stream, `SeedSequence(0x31A9E2)`)",
        "",
        "| Depth | True contact | Aperiodic TPR | Aperiodic med err | Aperiodic signed bias | GI TPR | GI med err | GI signed bias | Max invariance diff |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in heldout_planted_rows:
        lines.append(
            f"| {r['frac_depth']:.1f} | {r['c_true']:.1f} | {r['ap_tpr']:.3f} | "
            f"{r['ap_med_abs_err']:.2f} | {r['ap_mean_signed_bias']:+.2f} | "
            f"{r['gi_tpr']:.3f} | {r['gi_med_abs_err']:.2f} | {r['gi_mean_signed_bias']:+.2f} | "
            f"{r['max_invariance_diff']:.2e} |"
        )
    lines += [
        "",
        "## Opt-in `null_method=\"phase_randomization\"` (unseen stream, `SeedSequence(0x5A7E01)`)",
        "",
        "| Family | Trials | Accepted | FPR |",
        "|---|---|---|---|",
    ]
    for r in phase_rand_null_rows:
        lines.append(f"| `{r['family']}` | {r['n_trials']} | {r['accepted']} | {r['fpr']:.3f} |")
    lines += [
        "",
        "| Depth | True contact | Aperiodic TPR | Aperiodic med err | Aperiodic signed bias | Max invariance diff |",
        "|---|---|---|---|---|---|",
    ]
    for r in phase_rand_planted_rows:
        lines.append(
            f"| {r['frac_depth']:.1f} | {r['c_true']:.1f} | {r['ap_tpr']:.3f} | "
            f"{r['ap_med_abs_err']:.2f} | {r['ap_mean_signed_bias']:+.2f} | "
            f"{r['max_invariance_diff']:.2e} |"
        )
    lines.append("")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{STEM}_raw.json").write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    (out_dir / f"{STEM}.md").write_text("\n".join(lines), encoding="utf-8")
    return raw


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--n-null", type=int, default=200)
    p.add_argument("--n-planted", type=int, default=100)
    p.add_argument("--out-dir", type=pathlib.Path, default=OUT_DIR)
    args = p.parse_args()
    raw = run_calibration(n_null=args.n_null, n_planted=args.n_planted, out_dir=args.out_dir)
    print(f"wrote {STEM}.md and {STEM}_raw.json in {raw['elapsed_s']} s; sha={raw['estimator_sha256']['vflip_aperiodic_gi_from_lfp'][:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
