#!/usr/bin/env python3
"""M1 & J3: Composite-null IUT boundary audit, true time-domain AR(1) Welch PSDs,
non-periodic AR(2) Toeplitz surrogate prototype, and Stage-2 scale check on jnwb==0.3.6.

Fresh seeds: nulls 500000 + fam_idx*1000 + s (n=200/family, n_perm=400),
             planted 600000 + idx*1000 + s (n=100/depth, n_perm=400).
Does NOT modify jnwb/ or frozen historical receipts.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import integrate, stats

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402
from jnwb.laminar._vflip import _crossover_contact, _unit_range  # noqa: E402
from jnwb.laminar._vflip_aperiodic import aperiodic_excess_psd  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/laminar_composite_null_audit_v036.json"
ALPHA = 0.05
N_PERM = 400


def _cp_ci(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _fit_ar2_yw(x: np.ndarray, eps_shrink: float = 1e-3) -> tuple[float, float, float]:
    """Fit stationary Yule-Walker AR(2) to biased (PD) lag-1/lag-2 autocorrelations."""
    n = x.size
    xc = x - np.mean(x)
    denom = float(np.dot(xc, xc))
    if denom <= 1e-24 or n < 6:
        return 0.0, 0.0, 1.0
    r1 = float(np.dot(xc[:-1], xc[1:]) / denom) * (1.0 - eps_shrink)
    r2 = float(np.dot(xc[:-2], xc[2:]) / denom) * (1.0 - eps_shrink)
    det = 1.0 - r1 * r1
    if det > 1e-6:
        a1 = r1 * (1.0 - r2) / det
        a2 = (r2 - r1 * r1) / det
        # Stationarity triangle: a2 > -1, a2 + a1 < 1, a2 - a1 < 1
        if a2 > -0.98 and (a1 + a2) < 0.98 and (a2 - a1) < 0.98:
            sig2 = max(1.0 - a1 * r1 - a2 * r2, 1e-6)
            return a1, a2, float(np.sqrt(sig2))
    # Fallback to stationary AR(1)
    a1 = float(np.clip(r1, -0.95, 0.95))
    return a1, 0.0, float(np.sqrt(max(1.0 - a1 * a1, 1e-6)))


def _draw_ar2_nonperiodic(x: np.ndarray, n_perm: int, gen: np.random.Generator, burn: int = 100) -> np.ndarray:
    """Draw n_perm genuinely non-periodic stationary AR(2) realizations of length len(x)."""
    n = x.size
    a1, a2, sig = _fit_ar2_yw(x)
    total = burn + n
    eps = gen.normal(0.0, sig, size=(n_perm, total))
    y = np.zeros((n_perm, total), dtype=np.float64)
    y[:, 0] = eps[:, 0]
    if total > 1:
        y[:, 1] = a1 * y[:, 0] + eps[:, 1]
    for t in range(2, total):
        y[:, t] = a1 * y[:, t - 1] + a2 * y[:, t - 2] + eps[:, t]
    out = y[:, burn:]
    out = out - np.mean(out, axis=1, keepdims=True)
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.maximum(norms, 1e-12)


def _eval_ar2_iut(excess: np.ndarray, freqs: np.ndarray, n_perm: int, seed: int) -> dict:
    """Prototype non-periodic AR(2) Toeplitz Berger IUT reusing precomputed aperiodic_excess_psd."""
    low_m = (freqs >= 8.0) & (freqs <= 30.0)
    high_m = (freqs >= 50.0) & (freqs <= 150.0)
    L = np.mean(excess[:, low_m], axis=1)
    H = np.mean(excess[:, high_m], axis=1)
    n_ch = L.size
    z = np.arange(n_ch, dtype=np.float64)
    zn = (z - z.mean()) / np.linalg.norm(z - z.mean())
    Lc = L - L.mean()
    Hc = H - H.mean()
    Ln = Lc / max(float(np.linalg.norm(Lc)), 1e-12)
    Hn = Hc / max(float(np.linalg.norm(Hc)), 1e-12)
    r_low = float(Ln @ zn)
    r_high = float(Hn @ zn)
    gen = np.random.default_rng(seed)
    sl = _draw_ar2_nonperiodic(Ln, n_perm, gen)
    sh = _draw_ar2_nonperiodic(Hn, n_perm, gen)
    rl_p = sl @ zn
    rh_p = sh @ zn
    eps_tie = 1e-12
    p_low = float((1 + np.sum(np.abs(rl_p) >= abs(r_low) - eps_tie)) / (n_perm + 1))
    p_high = float((1 + np.sum(np.abs(rh_p) >= abs(r_high) - eps_tie)) / (n_perm + 1))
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
    return {
        "accepted": accepted,
        "p_low": p_low,
        "p_high": p_high,
        "p_value": max(p_low, p_high) if opposing else 1.0,
        "crossover_contact": float(cross) if cross is not None else None,
    }


def _gen_null(fam: str, rng: np.random.Generator, freqs: np.ndarray, n_ch: int = 24) -> np.ndarray:
    z = np.linspace(0.0, 1.0, n_ch)
    k = np.exp(-0.5 * ((np.arange(n_ch)[:, None] - np.arange(n_ch)[None, :]) / 4.0) ** 2)
    L_chol = np.linalg.cholesky(k + 1e-6 * np.eye(n_ch))
    g80 = np.exp(-0.5 * ((freqs - 80.0) / 15.0) ** 2)[None, :]
    g18 = np.exp(-0.5 * ((freqs - 18.0) / 4.0) ** 2)[None, :]
    if fam == "true_td_ar1_welch":
        fs = 1000.0
        n_samp = 20000
        eps = rng.normal(0.0, 1.0, size=(n_ch, n_samp))
        x = np.zeros_like(eps)
        for t in range(1, n_samp):
            x[:, t] = 0.85 * x[:, t - 1] + eps[:, t]
        fp, pxx = jnwb.compute_psd(x, fs=fs, nperseg=1000, axis=-1)
        m = (fp >= 1.0) & (fp <= 150.0)
        return np.maximum(pxx[:, m], 1e-30)
    base = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, freqs.size)))
    if fam == "smooth_both_null":
        psd = base.copy()
        psd[:, (freqs >= 55.0) & (freqs <= 110.0)] *= np.exp(L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        psd[:, (freqs >= 12.0) & (freqs <= 28.0)] *= np.exp(L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None]
        return psd
    if fam == "boundary_gamma_ramp_plus_smooth_beta":
        # Worst-case IUT boundary: TRUE monotonic gamma ramp + SMOOTH null beta
        return base * np.exp(0.9 * (1.0 - z)[:, None] * g80 + (L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None] * g18)
    if fam == "boundary_beta_ramp_plus_smooth_gamma":
        # Mirror worst-case IUT boundary: TRUE monotonic beta ramp + SMOOTH null gamma
        return base * np.exp(0.9 * z[:, None] * g18 + (L_chol @ rng.normal(0.0, 0.5, size=n_ch))[:, None] * g80)
    if fam == "boundary_neg_gamma_trough_plus_white":
        return base * np.exp(-0.9 * (1.0 - z)[:, None] * g80)
    if fam == "gaussian_gamma_only_ramp":
        return base * np.exp(1.2 * (1.0 - z)[:, None] * g80)
    if fam == "gaussian_beta_only_ramp":
        return base * np.exp(1.2 * z[:, None] * g18)
    raise ValueError(fam)


def _stage2_scale_check() -> dict:
    """Verify exact numerical expectation of Stage-2 negative-tail ratio (J1)."""
    c_neg = 4.685
    k_code = 1.065

    def _ratio(mu: float) -> float:
        def wneg(r: float) -> float:
            neg = max(-r, 0.0)
            u = min(neg / c_neg, 1.0)
            return (1.0 - u * u) ** 2

        num, _ = integrate.quad(lambda r: wneg(r) * (r * r) * stats.norm.pdf(r, loc=mu, scale=1.0), -c_neg, 0.0)
        den, _ = integrate.quad(lambda r: wneg(r) * (-r) * stats.norm.pdf(r, loc=mu, scale=1.0), -c_neg, 0.0)
        return float(num / den)

    r_zero = _ratio(0.0)
    r_shift = _ratio(0.62)
    return {
        "c_neg": c_neg,
        "k_code": k_code,
        "zero_mean_N01_moment_ratio": r_zero,
        "zero_mean_consistent_k": 1.0 / r_zero,
        "zero_mean_code_estimate_sigma": k_code * r_zero,
        "shifted_mu_0p62_moment_ratio": r_shift,
        "shifted_mu_0p62_code_estimate_sigma": k_code * r_shift,
    }


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()
    freqs = np.arange(1.0, 151.0, 1.0)
    n_null = 200
    families = [
        "true_td_ar1_welch",
        "smooth_both_null",
        "boundary_gamma_ramp_plus_smooth_beta",
        "boundary_beta_ramp_plus_smooth_gamma",
        "boundary_neg_gamma_trough_plus_white",
        "gaussian_gamma_only_ramp",
        "gaussian_beta_only_ramp",
    ]
    null_results = []
    for f_idx, fam in enumerate(families):
        acc = {m: 0 for m in ("vflip2", "vflip_gi", "ap_perm", "ap_phase", "ap_ar2")}
        ql = {m: 0 for m in ("ap_perm", "ap_phase", "ap_ar2")}
        qh = {m: 0 for m in ("ap_perm", "ap_phase", "ap_ar2")}
        for s in range(n_null):
            seed = 500000 + f_idx * 1000 + s
            psd = _gen_null(fam, np.random.default_rng(seed), freqs)
            acc["vflip2"] += int(bool(jnwb.vflip2(psd, freqs, contact_spacing_um=100.0).accepted))
            acc["vflip_gi"] += int(bool(jnwb.vflip_gi(psd, freqs, contact_spacing_um=100.0).accepted))
            rp = jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=200, null_method="permutation", rng=seed)
            rf = jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=200, null_method="phase_randomization", rng=seed)
            exc, _, _ = aperiodic_excess_psd(psd, freqs, fit_band_hz=(4.0, 150.0))
            ra = _eval_ar2_iut(exc, freqs, 200, seed)
            for tag, res in (("ap_perm", rp), ("ap_phase", rf), ("ap_ar2", ra)):
                is_acc = bool(res["accepted"] if isinstance(res, dict) else res.accepted)
                pl = float(res["p_low"] if isinstance(res, dict) else res.p_low)
                ph = float(res["p_high"] if isinstance(res, dict) else res.p_high)
                acc[tag] += int(is_acc)
                ql[tag] += int(pl <= ALPHA)
                qh[tag] += int(ph <= ALPHA)
        row = {
            "family": fam,
            "n": n_null,
            "fpr": {m: {"k": acc[m], "rate": acc[m] / n_null, "ci95": _cp_ci(acc[m], n_null)} for m in acc},
            "marginal_q_low": {m: {"k": ql[m], "rate": ql[m] / n_null, "ci95": _cp_ci(ql[m], n_null)} for m in ql},
            "marginal_q_high": {m: {"k": qh[m], "rate": qh[m] / n_null, "ci95": _cp_ci(qh[m], n_null)} for m in qh},
        }
        null_results.append(row)
        print(
            f"null {fam:38s}: v2={acc['vflip2']/n_null:.3f} gi={acc['vflip_gi']/n_null:.3f} "
            f"perm={acc['ap_perm']/n_null:.3f} phase={acc['ap_phase']/n_null:.3f} ar2={acc['ap_ar2']/n_null:.3f} "
            f"(qL/qH phase={ql['ap_phase']/n_null:.2f}/{qh['ap_phase']/n_null:.2f}, ar2={ql['ap_ar2']/n_null:.2f}/{qh['ap_ar2']/n_null:.2f})",
            flush=True,
        )

    # Fresh planted crossovers (d in {0.2, 0.5, 0.8}, g in {0.0, 0.6}, n=100)
    planted_results = []
    n_pl = 100
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    for d_idx, d in enumerate([0.2, 0.5, 0.8]):
        c_true = d * (n_ch - 1)
        low_p = np.clip((depth - d) / max(1e-6, 1.0 - d), 0.0, 1.0)[:, None]
        high_p = np.clip((d - depth) / max(1e-6, d), 0.0, 1.0)[:, None]
        for gs in (0.0, 0.6):
            stats_m = {m: {"errs": [], "pm2c": 0} for m in ("ap_perm", "ap_phase", "ap_ar2")}
            for s in range(n_pl):
                seed = 600000 + d_idx * 1000 + s
                rng = np.random.default_rng(seed)
                noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
                psd = (freqs[None, :] ** -1.5) * np.exp(
                    0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_p
                    + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_p
                ) * noise
                if gs > 0.0:
                    g_rng = np.random.default_rng(seed + 50000)
                    psd = np.exp(g_rng.normal(0.0, gs, size=(n_ch, 1))) * psd
                rp = jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=N_PERM, null_method="permutation", rng=seed)
                rf = jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=N_PERM, null_method="phase_randomization", rng=seed)
                exc, _, _ = aperiodic_excess_psd(psd, freqs, fit_band_hz=(4.0, 150.0))
                ra = _eval_ar2_iut(exc, freqs, N_PERM, seed)
                for tag, res in (("ap_perm", rp), ("ap_phase", rf), ("ap_ar2", ra)):
                    is_acc = bool(res["accepted"] if isinstance(res, dict) else res.accepted)
                    cc = res["crossover_contact"] if isinstance(res, dict) else res.crossover_contact
                    if is_acc and cc is not None:
                        e = abs(float(cc) - c_true)
                        stats_m[tag]["errs"].append(e)
                        if e <= 2.0:
                            stats_m[tag]["pm2c"] += 1
            prow = {
                "depth_frac": d,
                "gain_sigma": gs,
                "n": n_pl,
                "methods": {
                    m: {
                        "tpr": len(v["errs"]) / n_pl,
                        "tpr_ci95": _cp_ci(len(v["errs"]), n_pl),
                        "pm2c": v["pm2c"] / n_pl,
                        "pm2c_ci95": _cp_ci(v["pm2c"], n_pl),
                        "cond_medae": float(np.median(v["errs"])) if v["errs"] else None,
                    }
                    for m, v in stats_m.items()
                },
            }
            planted_results.append(prow)
            print(
                f"planted d={d} g={gs}: "
                f"perm TPR={prow['methods']['ap_perm']['tpr']:.2f}/+-2c={prow['methods']['ap_perm']['pm2c']:.2f} | "
                f"phase TPR={prow['methods']['ap_phase']['tpr']:.2f}/+-2c={prow['methods']['ap_phase']['pm2c']:.2f} | "
                f"ar2 TPR={prow['methods']['ap_ar2']['tpr']:.2f}/+-2c={prow['methods']['ap_ar2']['pm2c']:.2f}",
                flush=True,
            )

    payload = {
        "schema": "jnwb.p8_4.laminar_composite_null_audit.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "alpha": ALPHA,
        "n_perm_null": 200,
        "n_perm_planted": N_PERM,
        "elapsed_s": round(time.time() - t0, 2),
        "stage2_scale_check": _stage2_scale_check(),
        "export_counts_v036": {
            "all_count": len(jnwb.__all__),
            "export_modules_count": len(jnwb._lazy_exports.EXPORT_MODULES),
            "callable_count": sum(callable(getattr(jnwb, n)) for n in jnwb.__all__),
        },
        "null_rows": null_results,
        "planted_rows": planted_results,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
