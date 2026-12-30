#!/usr/bin/env python3
"""J3: Controlled factorial ablation isolating aperiodic estimator
(IRLS vs specparam(2-12) vs specparam(2-40)) while holding the Berger IUT gate fixed
(phase_randomization and non-periodic AR(2) Toeplitz prototype) on exact jnwb==0.3.6.

Fresh seeds: nulls 550000 + fam_idx*1000 + s (n=100, n_perm=400),
             planted 580000 + d_idx*1000 + s (n=100, n_perm=400).
Uses /home/hamm/.cache/claude-tmp/venv-specparam/bin/python.
"""
from __future__ import annotations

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
from jnwb.laminar._vflip import _crossover_contact, _unit_range  # noqa: E402
from jnwb.laminar._vflip_aperiodic import aperiodic_excess_psd  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/specparam_iut_ablation_v036.json"
ALPHA = 0.05
N_PERM = 400


def _cp_ci(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _specparam_log_excess(psd: np.ndarray, freqs: np.ndarray, pw_max: float) -> tuple[np.ndarray, int]:
    fit_m = (freqs >= 4.0) & (freqs <= 150.0)
    exc = np.zeros_like(psd, dtype=np.float64)
    n_fb = 0
    for ch in range(psd.shape[0]):
        sm = specparam.SpectralModel(
            aperiodic_mode="fixed",
            peak_width_limits=(2.0, pw_max),
            max_n_peaks=6,
            min_peak_height=0.0,
            peak_threshold=2.0,
            verbose=False,
        )
        sm.fit(freqs, psd[ch], [4.0, 150.0])
        ap = sm.results.model.get_component("aperiodic") if hasattr(sm, "results") and hasattr(sm.results, "model") else None
        if ap is None or len(ap) != int(np.sum(fit_m)) or not np.all(np.isfinite(ap)):
            n_fb += 1
        else:
            # Natural-log residual matching jnwb.aperiodic_excess_psd units
            exc[ch, fit_m] = (np.log10(np.maximum(psd[ch, fit_m], 1e-30)) - ap) * np.log(10.0)
    return exc, n_fb


def _phase_rand_iut(excess: np.ndarray, freqs: np.ndarray, n_perm: int, seed: int) -> tuple[bool, float | None]:
    low_m = (freqs >= 8.0) & (freqs <= 30.0)
    high_m = (freqs >= 50.0) & (freqs <= 150.0)
    L = np.mean(excess[:, low_m], axis=1)
    H = np.mean(excess[:, high_m], axis=1)
    n_ch = L.size
    z = np.arange(n_ch, dtype=np.float64)
    zn = (z - z.mean()) / np.linalg.norm(z - z.mean())
    Lc, Hc = L - L.mean(), H - H.mean()
    Ln = Lc / max(float(np.linalg.norm(Lc)), 1e-12)
    Hn = Hc / max(float(np.linalg.norm(Hc)), 1e-12)
    r_low, r_high = float(Ln @ zn), float(Hn @ zn)
    gen = np.random.default_rng(seed)
    fl, fh = np.fft.rfft(Ln), np.fft.rfft(Hn)
    n_pos = fl.size - 2 if n_ch % 2 == 0 else fl.size - 1
    fl_s = np.broadcast_to(fl, (n_perm, fl.size)).copy()
    fh_s = np.broadcast_to(fh, (n_perm, fh.size)).copy()
    if n_pos > 0:
        fl_s[:, 1 : 1 + n_pos] *= np.exp(1j * gen.uniform(0.0, 2.0 * np.pi, size=(n_perm, n_pos)))
        fh_s[:, 1 : 1 + n_pos] *= np.exp(1j * gen.uniform(0.0, 2.0 * np.pi, size=(n_perm, n_pos)))
    rl_p = np.fft.irfft(fl_s, n=n_ch, axis=1) @ zn
    rh_p = np.fft.irfft(fh_s, n=n_ch, axis=1) @ zn
    p_low = float((1 + np.sum(np.abs(rl_p) >= abs(r_low) - 1e-12)) / (n_perm + 1))
    p_high = float((1 + np.sum(np.abs(rh_p) >= abs(r_high) - 1e-12)) / (n_perm + 1))
    opposing = (r_low > 0.0 and r_high < 0.0) or (r_low < 0.0 and r_high > 0.0)
    accepted = bool(opposing and max(p_low, p_high) <= ALPHA)
    cross = None
    if accepted:
        Lu, Hu = _unit_range(L), _unit_range(H)
        contrast = (Lu - Hu) if (r_low < 0.0 and r_high > 0.0) else (Hu - Lu)
        c_sup, c_deep = min(int(np.argmax(L)), int(np.argmax(H))), max(int(np.argmax(L)), int(np.argmax(H)))
        cross = _crossover_contact(contrast, c_sup, c_deep)
        if cross is None:
            cross = _crossover_contact(contrast, 0, n_ch - 1)
    return accepted, (float(cross) if cross is not None else None)


def _gen_null(fam: str, rng: np.random.Generator, freqs: np.ndarray, n_ch: int = 24) -> np.ndarray:
    z = np.linspace(0.0, 1.0, n_ch)
    k = np.exp(-0.5 * ((np.arange(n_ch)[:, None] - np.arange(n_ch)[None, :]) / 4.0) ** 2)
    L_chol = np.linalg.cholesky(k + 1e-6 * np.eye(n_ch))
    g80 = np.exp(-0.5 * ((freqs - 80.0) / 15.0) ** 2)[None, :]
    g18 = np.exp(-0.5 * ((freqs - 18.0) / 4.0) ** 2)[None, :]
    base = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, freqs.size)))
    if fam == "gain_and_tilt_null":
        gains = np.exp(rng.normal(0.0, 0.6, size=(n_ch, 1)))
        tilts = np.linspace(-0.4, 0.4, n_ch)[:, None]
        return base * gains * (freqs[None, :] ** tilts)
    if fam == "gamma_only_ramp":
        psd = base.copy()
        psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(1.2 * (1.0 - z))[:, None]
        return psd
    if fam == "beta_only_ramp":
        psd = base.copy()
        psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(1.2 * z)[:, None]
        return psd
    if fam == "smooth_both_null":
        psd = base.copy()
        psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        return psd
    if fam == "boundary_gamma_ramp_plus_smooth_beta":
        return base * np.exp(0.9 * (1.0 - z)[:, None] * g80 + (L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None] * g18)
    raise ValueError(fam)


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()
    freqs = np.arange(1.0, 151.0, 1.0)
    n_null = 100
    families = [
        "gain_and_tilt_null",
        "gamma_only_ramp",
        "beta_only_ramp",
        "smooth_both_null",
        "boundary_gamma_ramp_plus_smooth_beta",
    ]
    null_rows = []
    for f_idx, fam in enumerate(families):
        acc = {"irls_iut_phase": 0, "sp12_iut_phase": 0, "sp40_iut_phase": 0}
        fb_tot = {"sp12": 0, "sp40": 0}
        for s in range(n_null):
            seed = 550000 + f_idx * 1000 + s
            psd = _gen_null(fam, np.random.default_rng(seed), freqs)
            exc_i, _, _ = aperiodic_excess_psd(psd, freqs, fit_band_hz=(4.0, 150.0))
            exc_12, fb12 = _specparam_log_excess(psd, freqs, 12.0)
            exc_40, fb40 = _specparam_log_excess(psd, freqs, 40.0)
            fb_tot["sp12"] += fb12
            fb_tot["sp40"] += fb40
            acc["irls_iut_phase"] += int(_phase_rand_iut(exc_i, freqs, N_PERM, seed)[0])
            acc["sp12_iut_phase"] += int(_phase_rand_iut(exc_12, freqs, N_PERM, seed)[0])
            acc["sp40_iut_phase"] += int(_phase_rand_iut(exc_40, freqs, N_PERM, seed)[0])
        null_rows.append({
            "family": fam,
            "n": n_null,
            "fpr": {m: {"k": acc[m], "rate": acc[m] / n_null, "ci95": _cp_ci(acc[m], n_null)} for m in acc},
            "n_fallback_contacts": fb_tot,
        })
        print(f"null {fam:38s}: irls={acc['irls_iut_phase']/n_null:.2f} sp12={acc['sp12_iut_phase']/n_null:.2f} sp40={acc['sp40_iut_phase']/n_null:.2f}", flush=True)

    planted_rows = []
    n_pl = 100
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    for d_idx, d in enumerate([0.2, 0.5, 0.8]):
        c_true = d * (n_ch - 1)
        low_p = np.clip((depth - d) / max(1e-6, 1.0 - d), 0.0, 1.0)[:, None]
        high_p = np.clip((d - depth) / max(1e-6, d), 0.0, 1.0)[:, None]
        res_m = {m: {"errs": [], "pm2c": 0} for m in ("irls_iut_phase", "sp12_iut_phase", "sp40_iut_phase")}
        for s in range(n_pl):
            seed = 580000 + d_idx * 1000 + s
            rng = np.random.default_rng(seed)
            noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
            psd = (freqs[None, :] ** -1.5) * np.exp(
                0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_p
                + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_p
            ) * noise
            exc_i, _, _ = aperiodic_excess_psd(psd, freqs, fit_band_hz=(4.0, 150.0))
            exc_12, _ = _specparam_log_excess(psd, freqs, 12.0)
            exc_40, _ = _specparam_log_excess(psd, freqs, 40.0)
            for tag, ex in (("irls_iut_phase", exc_i), ("sp12_iut_phase", exc_12), ("sp40_iut_phase", exc_40)):
                ok, cc = _phase_rand_iut(ex, freqs, N_PERM, seed)
                if ok and cc is not None:
                    e = abs(cc - c_true)
                    res_m[tag]["errs"].append(e)
                    if e <= 2.0:
                        res_m[tag]["pm2c"] += 1
        planted_rows.append({
            "depth_frac": d,
            "n": n_pl,
            "methods": {
                m: {
                    "tpr": len(v["errs"]) / n_pl,
                    "pm2c": v["pm2c"] / n_pl,
                    "pm2c_ci95": _cp_ci(v["pm2c"], n_pl),
                    "cond_medae": float(np.median(v["errs"])) if v["errs"] else None,
                }
                for m, v in res_m.items()
            },
        })
        print(
            f"planted d={d}: irls={planted_rows[-1]['methods']['irls_iut_phase']['pm2c']:.2f} "
            f"sp12={planted_rows[-1]['methods']['sp12_iut_phase']['pm2c']:.2f} "
            f"sp40={planted_rows[-1]['methods']['sp40_iut_phase']['pm2c']:.2f}",
            flush=True,
        )

    payload = {
        "schema": "jnwb.p8_4.specparam_iut_ablation.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "specparam_version": getattr(specparam, "__version__", "unknown"),
        "alpha": ALPHA,
        "n_perm": N_PERM,
        "elapsed_s": round(time.time() - t0, 2),
        "null_rows": null_rows,
        "planted_rows": planted_rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
