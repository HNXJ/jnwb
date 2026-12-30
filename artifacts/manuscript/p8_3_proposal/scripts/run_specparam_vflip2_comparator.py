#!/usr/bin/env python3
"""External specparam (FOOOF) aperiodic subtraction + jnwb.vflip2 comparator.

Runs on the EXACT paired 24-channel null seeds (20261219 + 100*idx, n=100/family)
and planted crossover seeds (300000 + 1000*idx, n=100/depth, sigma_g in {0.0, 0.6})
matching run_p7_experiments.py and run_sequential_aperiodic_vflip2.py.

Uses /home/hamm/.cache/claude-tmp/venv-specparam (external specparam 2.x) with
exact jnwb==0.3.6 imported from /home/hamm/.cache/claude-tmp/jnwb_v036_src.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats
import specparam

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/specparam_vflip2_comparator_v036.json"


def _cp_ci(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _specparam_residual_psd(
    psd: np.ndarray, freqs: np.ndarray, peak_width_max: float = 12.0, peak_threshold: float = 2.0
) -> tuple[np.ndarray, np.ndarray, int]:
    """Fit external specparam.SpectralModel(aperiodic_mode='fixed') per contact on [4, 150] Hz."""
    fit_mask = (freqs >= 4.0) & (freqs <= 150.0)
    f_fit = freqs[fit_mask]
    res_psd = np.empty((psd.shape[0], f_fit.size), dtype=np.float64)
    n_fallback = 0
    for ch in range(psd.shape[0]):
        sm = specparam.SpectralModel(
            aperiodic_mode="fixed",
            peak_width_limits=(2.0, peak_width_max),
            max_n_peaks=6,
            min_peak_height=0.0,
            peak_threshold=peak_threshold,
            verbose=False,
        )
        sm.fit(freqs, psd[ch], [4.0, 150.0])
        ap = None
        if hasattr(sm, "results") and hasattr(sm.results, "model"):
            ap = sm.results.model.get_component("aperiodic")
        if ap is None or len(ap) != f_fit.size or not np.all(np.isfinite(ap)):
            n_fallback += 1
            res_psd[ch] = 1.0
        else:
            # Convert log10 residual to positive linear ratio PSD for vflip2
            log10_diff = np.log10(np.maximum(psd[ch, fit_mask], 1e-30)) - ap
            res_psd[ch] = np.power(10.0, np.clip(log10_diff, -20.0, 20.0))
    return res_psd, f_fit, n_fallback


def _eval_null_family(fam: str, n_null: int, seed: int, peak_width_max: float = 12.0) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    z_norm = np.linspace(0.0, 1.0, n_ch)
    rng = np.random.default_rng(seed)
    n_acc = 0
    n_fb = 0
    for _ in range(n_null):
        if fam == "white_noise":
            psd = np.exp(rng.normal(0.0, 0.12, size=(n_ch, len(freqs))))
        elif fam == "ar_background":
            psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.10, size=(n_ch, len(freqs))))
        elif fam == "gain_and_tilt_null":
            base = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
            gains = np.exp(rng.normal(0.0, 0.6, size=(n_ch, 1)))
            tilts = np.linspace(-0.4, 0.4, n_ch)[:, None]
            psd = base * gains * (freqs[None, :] ** tilts)
        elif fam == "gamma_only_ramp":
            psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
            psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(1.2 * (1.0 - z_norm))[:, None]
        elif fam == "beta_only_ramp":
            psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
            psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(1.2 * z_norm)[:, None]
        elif fam == "smooth_random_profiles":
            psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
            k = np.exp(-0.5 * ((np.arange(n_ch)[:, None] - np.arange(n_ch)[None, :]) / 4.0) ** 2)
            L = np.linalg.cholesky(k + 1e-6 * np.eye(n_ch))
            psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(L @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
            psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(L @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        else:
            raise ValueError(fam)

        res_psd, f_fit, fb = _specparam_residual_psd(psd, freqs, peak_width_max=peak_width_max)
        n_fb += fb
        n_acc += int(bool(jnwb.vflip2(res_psd, f_fit, contact_spacing_um=100.0).accepted))
    return {"family": fam, "n": n_null, "fpr": n_acc / n_null, "ci95": _cp_ci(n_acc, n_null), "n_fallback_contacts": n_fb}


def _eval_planted(frac_depth: float, n_trials: int, seed_base: int, gain_sigma: float, peak_width_max: float = 12.0) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    c_true = frac_depth * (n_ch - 1)
    low_prof = np.clip((depth - frac_depth) / max(1e-6, 1.0 - frac_depth), 0.0, 1.0)[:, None]
    high_prof = np.clip((frac_depth - depth) / max(1e-6, frac_depth), 0.0, 1.0)[:, None]
    errs = []
    rec2 = 0
    max_inv_diff = 0.0
    n_fb = 0
    for i in range(n_trials):
        rng = np.random.default_rng(seed_base + i)
        noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
        psd = (freqs[None, :] ** -1.5) * np.exp(
            0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
            + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
        ) * noise
        if gain_sigma > 0.0:
            g_rng = np.random.default_rng(seed_base + 50000 + i)
            psd = np.exp(g_rng.normal(0.0, gain_sigma, size=(n_ch, 1))) * psd
        res_psd, f_fit, fb = _specparam_residual_psd(psd, freqs, peak_width_max=peak_width_max)
        n_fb += fb
        r = jnwb.vflip2(res_psd, f_fit, contact_spacing_um=100.0)
        if r.accepted and r.crossover_channel is not None:
            e = abs(float(r.crossover_channel) - c_true)
            errs.append(e)
            if e <= 2.0:
                rec2 += 1
        if i < 10 and gain_sigma == 0.0 and r.crossover_channel is not None:
            gains = rng.uniform(0.2, 10.0, size=n_ch)
            deltas = rng.uniform(-1.0, 1.0, size=n_ch)
            psd_t = (gains[:, None] ** 2) * (freqs[None, :] ** (-deltas[:, None])) * psd
            res_t, _, _ = _specparam_residual_psd(psd_t, freqs, peak_width_max=peak_width_max)
            rt = jnwb.vflip2(res_t, f_fit, contact_spacing_um=100.0)
            if rt.crossover_channel is not None:
                max_inv_diff = max(max_inv_diff, abs(float(r.crossover_channel) - float(rt.crossover_channel)))
    return {
        "depth_frac": frac_depth,
        "gain_sigma": gain_sigma,
        "n": n_trials,
        "tpr": len(errs) / n_trials,
        "cond_medae": float(np.median(errs)) if errs else None,
        "uncond_pm2c_rate": rec2 / n_trials,
        "uncond_pm2c_ci95": _cp_ci(rec2, n_trials),
        "max_invariance_diff": float(max_inv_diff),
        "n_fallback_contacts": n_fb,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--peak-width-max", type=float, default=12.0)
    ap.add_argument("--out-json", type=Path, default=OUT_JSON)
    args = ap.parse_args()

    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()
    pw_max = float(args.peak_width_max)
    out_json = Path(args.out_json)
    families = [
        "white_noise", "ar_background", "gain_and_tilt_null",
        "gamma_only_ramp", "beta_only_ramp", "smooth_random_profiles",
    ]
    null_rows = []
    for idx, fam in enumerate(families):
        r = _eval_null_family(fam, 100, 20261219 + idx * 100, peak_width_max=pw_max)
        null_rows.append(r)
        print(f"null {fam}: fpr={r['fpr']:.2f} {r['ci95']} fb={r['n_fallback_contacts']}", flush=True)

    planted_rows = []
    for idx, d in enumerate([0.2, 0.3, 0.5, 0.7, 0.8]):
        r = _eval_planted(d, 100, 300000 + idx * 1000, 0.0, peak_width_max=pw_max)
        planted_rows.append(r)
        print(f"planted d={d} g=0.0: tpr={r['tpr']:.2f} pm2c={r['uncond_pm2c_rate']:.2f} medae={r['cond_medae']:.2f} inv={r['max_invariance_diff']:.2e}", flush=True)

    planted_rg_rows = []
    for idx in (0, 2, 4):
        d = [0.2, 0.3, 0.5, 0.7, 0.8][idx]
        r = _eval_planted(d, 100, 300000 + idx * 1000, 0.6, peak_width_max=pw_max)
        planted_rg_rows.append(r)
        print(f"planted d={d} g=0.6: tpr={r['tpr']:.2f} pm2c={r['uncond_pm2c_rate']:.2f} medae={r['cond_medae']:.2f}", flush=True)

    payload = {
        "schema": "jnwb.p8_4.specparam_vflip2_comparator.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "specparam_version": getattr(specparam, "__version__", "unknown"),
        "specparam_config": {
            "aperiodic_mode": "fixed",
            "fit_range_hz": [4.0, 150.0],
            "peak_width_limits": [2.0, pw_max],
            "max_n_peaks": 6,
            "min_peak_height": 0.0,
            "peak_threshold": 2.0,
        },
        "elapsed_s": round(time.time() - t0, 2),
        "null_rows": null_rows,
        "planted_uniform_rows": planted_rows,
        "planted_random_gain_0p6_rows": planted_rg_rows,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_json} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
