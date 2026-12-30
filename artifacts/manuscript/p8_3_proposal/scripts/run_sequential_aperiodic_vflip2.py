#!/usr/bin/env python3
"""Sequential per-contact aperiodic subtraction + vFLIP2 baseline on the exact
paired 24-channel null and planted crossover probes from run_p7_experiments.py.

Compares two sequential pipelines (without external `specparam`, which is not
installed in this environment):
  1. `irls_then_vflip2`: jnwb.aperiodic_excess_psd -> exp(excess) -> jnwb.vflip2
  2. `donoghue_fixed_then_vflip2`: per-contact jnwb.aperiodic_fit(mode='fixed',
     freq_range=(4, 150)) -> 10**(log10(psd) - L(f)) -> jnwb.vflip2

Writes receipt to artifacts/manuscript/p8_3_proposal/results/sequential_aperiodic_vflip2.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import jnwb  # noqa: E402

OUT = REPO / "artifacts/manuscript/p8_3_proposal/results/sequential_aperiodic_vflip2.json"


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _make_null_psd(fam: str, rng: np.random.Generator, freqs: np.ndarray, n_ch: int = 24) -> np.ndarray:
    z_norm = np.linspace(0.0, 1.0, n_ch)
    if fam == "white_noise":
        return np.exp(rng.normal(0.0, 0.12, size=(n_ch, len(freqs))))
    if fam == "ar_background":
        return np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.10, size=(n_ch, len(freqs))))
    if fam == "gain_and_tilt_null":
        base = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
        gains = np.exp(rng.normal(0.0, 0.6, size=(n_ch, 1)))
        tilts = np.linspace(-0.4, 0.4, n_ch)[:, None]
        return base * gains * (freqs[None, :] ** tilts)
    if fam == "gamma_only_ramp":
        psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
        psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(1.2 * (1.0 - z_norm))[:, None]
        return psd
    if fam == "beta_only_ramp":
        psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
        psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(1.2 * z_norm)[:, None]
        return psd
    if fam == "smooth_random_profiles":
        psd = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, len(freqs))))
        k = np.exp(-0.5 * ((np.arange(n_ch)[:, None] - np.arange(n_ch)[None, :]) / 4.0) ** 2)
        L = np.linalg.cholesky(k + 1e-6 * np.eye(n_ch))
        psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(L @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(L @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        return psd
    raise ValueError(fam)


def _irls_residual_psd(psd: np.ndarray, freqs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # Fit over [4, 150] Hz matching vflip_aperiodic_gi default domain
    mask = (freqs >= 4.0) & (freqs <= 150.0)
    f_sub = freqs[mask]
    exc, _exps, _offs = jnwb.aperiodic_excess_psd(psd[:, mask], f_sub, fit_band_hz=(4.0, 150.0))
    return np.exp(np.asarray(exc, dtype=float)), f_sub


def _donoghue_fixed_residual_psd(psd: np.ndarray, freqs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mask = (freqs >= 4.0) & (freqs <= 150.0)
    f_sub = freqs[mask]
    log_f = np.log10(f_sub)
    out = np.empty((psd.shape[0], f_sub.size), dtype=float)
    for c in range(psd.shape[0]):
        fit = jnwb.aperiodic_fit(f_sub, psd[c, mask], freq_range_hz=(4.0, 150.0), mode="fixed")
        offset = float(fit.offset)
        exponent = float(fit.exponent)
        log_ap = offset - exponent * log_f
        out[c] = np.power(10.0, np.log10(np.maximum(psd[c, mask], 1e-30)) - log_ap)
    return out, f_sub


def _eval_pair(psd: np.ndarray, freqs: np.ndarray):
    exc_irls, f_sub = _irls_residual_psd(psd, freqs)
    r_irls = jnwb.vflip2(exc_irls, f_sub, contact_spacing_um=100.0)
    exc_don, f_sub2 = _donoghue_fixed_residual_psd(psd, freqs)
    r_don = jnwb.vflip2(exc_don, f_sub2, contact_spacing_um=100.0)
    return r_irls, r_don


def main() -> int:
    t0 = time.time()
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    n_null = 100
    n_planted = 100

    # Smoke-check API shape before full loop
    _smoke = np.exp(-1.5 * np.log(freqs)[None, :] + 0.05 * np.ones((n_ch, len(freqs))))
    _ = _eval_pair(_smoke, freqs)

    families = [
        "white_noise", "ar_background", "gain_and_tilt_null",
        "gamma_only_ramp", "beta_only_ramp", "smooth_random_profiles",
    ]
    null_rows = []
    for idx, fam in enumerate(families):
        rng = np.random.default_rng(20261219 + idx * 100)
        c_irls = 0
        c_don = 0
        for _ in range(n_null):
            psd = _make_null_psd(fam, rng, freqs, n_ch=n_ch)
            r_irls, r_don = _eval_pair(psd, freqs)
            c_irls += int(bool(r_irls.accepted))
            c_don += int(bool(r_don.accepted))
        null_rows.append({
            "family": fam,
            "n": n_null,
            "irls_then_vflip2": {"fpr": c_irls / n_null, "ci95": clopper_pearson(c_irls, n_null)},
            "donoghue_fixed_then_vflip2": {"fpr": c_don / n_null, "ci95": clopper_pearson(c_don, n_null)},
        })
        print(f"NULL {fam:24s}: irls+v2={c_irls/n_null:.2f} | don_fixed+v2={c_don/n_null:.2f}", flush=True)

    def _run_planted(frac_depth: float, seed_base: int, gain_sigma: float) -> dict:
        depth = np.linspace(0.0, 1.0, n_ch)
        c_true = frac_depth * (n_ch - 1)
        low_prof = np.clip((depth - frac_depth) / max(1e-6, 1.0 - frac_depth), 0.0, 1.0)[:, None]
        high_prof = np.clip((frac_depth - depth) / max(1e-6, frac_depth), 0.0, 1.0)[:, None]
        errs = {"irls_then_vflip2": [], "donoghue_fixed_then_vflip2": []}
        signed = {"irls_then_vflip2": [], "donoghue_fixed_then_vflip2": []}
        rec2 = {"irls_then_vflip2": 0, "donoghue_fixed_then_vflip2": 0}
        max_inv = {"irls_then_vflip2": 0.0, "donoghue_fixed_then_vflip2": 0.0}
        for i in range(n_planted):
            rng = np.random.default_rng(seed_base + i)
            noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
            psd = (freqs[None, :] ** -1.5) * np.exp(
                0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
                + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
            ) * noise
            if gain_sigma > 0.0:
                g_rng = np.random.default_rng(seed_base + 50000 + i)
                psd = np.exp(g_rng.normal(0.0, gain_sigma, size=(n_ch, 1))) * psd

            r_irls, r_don = _eval_pair(psd, freqs)
            if i < 20:
                gains = rng.uniform(0.2, 10.0, size=n_ch)
                deltas = rng.uniform(-1.0, 1.0, size=n_ch)
                psd_t = (gains[:, None] ** 2) * (freqs[None, :] ** (-deltas[:, None])) * psd
                rt_irls, rt_don = _eval_pair(psd_t, freqs)
                if r_irls.crossover_channel is not None and rt_irls.crossover_channel is not None:
                    max_inv["irls_then_vflip2"] = max(
                        max_inv["irls_then_vflip2"],
                        abs(float(r_irls.crossover_channel) - float(rt_irls.crossover_channel)),
                    )
                if r_don.crossover_channel is not None and rt_don.crossover_channel is not None:
                    max_inv["donoghue_fixed_then_vflip2"] = max(
                        max_inv["donoghue_fixed_then_vflip2"],
                        abs(float(r_don.crossover_channel) - float(rt_don.crossover_channel)),
                    )

            for key, res in [("irls_then_vflip2", r_irls), ("donoghue_fixed_then_vflip2", r_don)]:
                if bool(res.accepted) and res.crossover_channel is not None:
                    e = float(res.crossover_channel) - c_true
                    errs[key].append(abs(e))
                    signed[key].append(e)
                    if abs(e) <= 2.0:
                        rec2[key] += 1

        row = {"depth_frac": frac_depth, "gain_sigma": gain_sigma, "c_true": c_true, "n": n_planted}
        for key in errs:
            row[key] = {
                "tpr": len(errs[key]) / n_planted,
                "cond_medae": float(np.median(errs[key])) if errs[key] else None,
                "signed_bias_median": float(np.median(signed[key])) if signed[key] else None,
                "uncond_pm2c_rate": rec2[key] / n_planted,
                "uncond_pm2c_ci95": clopper_pearson(rec2[key], n_planted),
                "max_invariance_diff": float(max_inv[key]),
            }
        print(
            f"PLANTED d={frac_depth:.1f} sg={gain_sigma:.1f}: "
            f"irls+v2 tpr={row['irls_then_vflip2']['tpr']:.2f} pm2={row['irls_then_vflip2']['uncond_pm2c_rate']:.2f} | "
            f"don_fixed+v2 tpr={row['donoghue_fixed_then_vflip2']['tpr']:.2f} pm2={row['donoghue_fixed_then_vflip2']['uncond_pm2c_rate']:.2f}",
            flush=True,
        )
        return row

    depths = [0.2, 0.3, 0.5, 0.7, 0.8]
    planted_uniform = [_run_planted(d, 300000 + idx * 1000, 0.0) for idx, d in enumerate(depths)]
    planted_rg = [_run_planted(depths[idx], 300000 + idx * 1000, 0.6) for idx in (0, 2, 4)]
    gain_sweep_d05 = [_run_planted(0.5, 300000 + 2 * 1000, gs) for gs in (0.0, 0.2, 0.4, 0.6)]

    git_sha = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
    payload = {
        "schema": "jnwb.p8_3.sequential_aperiodic_vflip2.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "git_sha": git_sha,
        "elapsed_s": round(time.time() - t0, 2),
        "note": "External specparam/fooof package not installed; evaluated jnwb.aperiodic_excess_psd (IRLS) and jnwb.aperiodic_fit(mode='fixed') followed by jnwb.vflip2 on exact run_p7_experiments.py paired 24-ch probes.",
        "paired_null_rows": null_rows,
        "paired_planted_uniform_rows": planted_uniform,
        "paired_planted_random_gain_rows": planted_rg,
        "paired_gain_sigma_sweep_d05": gain_sweep_d05,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"WROTE {OUT} in {payload['elapsed_s']:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
