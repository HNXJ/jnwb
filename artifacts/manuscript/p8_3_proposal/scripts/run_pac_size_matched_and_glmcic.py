#!/usr/bin/env python3
"""External GLM-CFC (Kramer & Eden 2013) comparator and size-matched empirical-alpha=0.05
PAC power analysis across THREE disjoint seed streams on exact jnwb==0.3.6:
  1. Calibration null stream (R=100, seeds 10000..10099) -> p_crit = q_0.05(p_null)
  2. Held-out null verification stream (R=100, seeds 30000..30099) -> nominal & calibrated FPR
  3. Power-curve stream (R=50, seeds 20000+..., aligned dChi in {0.05, 0.10, 0.20} & opposing -0.10)
     -> nominal alpha=0.05 power, size-matched (p <= p_crit) power, and ROC AUC vs held-out null.
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
from scipy import signal, stats
import statsmodels.api as sm

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/pac_size_matched_glmcic_v036.json"

FS = 1000.0
TRIAL_LEN = 2000
N_TRIALS = 40
P_BAND = (4.0, 10.0)
A_BAND = (45.0, 85.0)
SIGMA_NOISE = 0.65

# Precompute Butterworth SOS filters matching standard analytic extraction
_SOS_P = signal.butter(4, P_BAND, btype="bandpass", fs=FS, output="sos")
_SOS_A = signal.butter(4, A_BAND, btype="bandpass", fs=FS, output="sos")


def _cp_ci(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _synth_pac_drifting(
    rng: np.random.Generator, n_samples: int, fs: float, chi: float, a_fp: float, a_fa: float, sigma_noise: float
) -> np.ndarray:
    t = np.arange(n_samples) / fs
    phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.04 * rng.normal(size=n_samples))
    env = a_fa * ((1.0 - chi) * np.cos(phi) + 1.0 + chi) / 2.0
    return env * np.sin(2.0 * np.pi * 65.0 * t) + a_fp * np.sin(phi) + rng.normal(0.0, sigma_noise, size=n_samples)


def _band_log10_power(trials: np.ndarray, f_lo: float, f_hi: float) -> np.ndarray:
    freqs_p, pxx = jnwb.compute_psd(trials, fs=FS, nperseg=min(512, trials.shape[-1]), axis=-1)
    mask = (freqs_p >= f_lo) & (freqs_p <= f_hi)
    return np.log10(np.maximum(np.mean(pxx[:, mask], axis=1), 1e-30))


def _ols_cond_p(y_vec: np.ndarray, cond_vec: np.ndarray, lp_th: np.ndarray, lp_ga: np.ndarray) -> float:
    X = np.column_stack([np.ones(len(y_vec)), cond_vec, lp_th, lp_ga])
    df_ols = len(y_vec) - X.shape[1]
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ (X.T @ y_vec)
    resid = y_vec - X @ beta
    s2 = float(resid @ resid) / df_ols
    se_cond = float(np.sqrt(s2 * xtx_inv[1, 1]))
    t_stat = float(beta[1]) / max(se_cond, 1e-30)
    return float(2.0 * stats.t.sf(abs(t_stat), df=df_ols))


def _glm_cfc_trial_r(tr: np.ndarray, phase_grid: np.ndarray) -> float:
    """Kramer & Eden (2013) Gamma log-link GLM-CFC with 2-harmonic Fourier phase basis."""
    p_sig = signal.sosfiltfilt(_SOS_P, tr)
    a_sig = signal.sosfiltfilt(_SOS_A, tr)
    phi = np.angle(signal.hilbert(p_sig))[::4]
    amp = np.maximum(np.abs(signal.hilbert(a_sig))[::4], 1e-8)
    X = np.column_stack([np.ones_like(phi), np.cos(phi), np.sin(phi), np.cos(2.0 * phi), np.sin(2.0 * phi)])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            fit = sm.GLM(amp, X, family=sm.families.Gamma(link=sm.families.links.Log())).fit(maxiter=40, tol=1e-6)
            beta = fit.params
            if not np.all(np.isfinite(beta)):
                return 0.0
        except Exception:
            return 0.0
    Xg = np.column_stack([np.cos(phase_grid), np.sin(phase_grid), np.cos(2.0 * phase_grid), np.sin(2.0 * phase_grid)])
    eta_rel = np.clip(Xg @ beta[1:], -10.0, 10.0)
    return float(np.max(np.abs(np.exp(eta_rel) - 1.0)))


def _roc_auc(null_p: list[float], alt_p: list[float]) -> float:
    """AUC treating smaller p-value as stronger detection."""
    scores_null = -np.asarray(null_p, dtype=float)
    scores_alt = -np.asarray(alt_p, dtype=float)
    n0, n1 = scores_null.size, scores_alt.size
    if n0 == 0 or n1 == 0:
        return float("nan")
    u = float(stats.mannwhitneyu(scores_alt, scores_null, alternative="two-sided").statistic)
    return u / (n0 * n1)


METHODS = [
    "unm_raw_mi_mw",
    "cheb05_mw",
    "cheb05_wilc",
    "euc050_mw",
    "euc050_wilc",
    "euc025_mw",
    "euc025_wilc",
    "ols_logmi",
    "glm_cfc_unadj_mw",
    "glm_cfc_ols_log",
]


def _eval_one_seed(seed: int, chi1: float, chi2: float, phase_grid: np.ndarray) -> dict[str, float]:
    r = np.random.default_rng(seed)
    a1 = r.lognormal(mean=np.log(0.45), sigma=0.45, size=N_TRIALS)
    a2 = r.lognormal(mean=np.log(1.05), sigma=0.45, size=N_TRIALS)
    c1 = np.stack([_synth_pac_drifting(r, TRIAL_LEN, FS, chi=chi1, a_fp=float(a1[i]), a_fa=float(a1[i]), sigma_noise=SIGMA_NOISE) for i in range(N_TRIALS)])
    c2 = np.stack([_synth_pac_drifting(r, TRIAL_LEN, FS, chi=chi2, a_fp=float(a2[i]), a_fa=float(a2[i]), sigma_noise=SIGMA_NOISE) for i in range(N_TRIALS)])

    mi1 = np.array([float(jnwb.phase_amplitude_coupling(tr, fs=FS, phase_band_hz=P_BAND, amp_band_hz=A_BAND, n_surrogates=0).value) for tr in c1])
    mi2 = np.array([float(jnwb.phase_amplitude_coupling(tr, fs=FS, phase_band_hz=P_BAND, amp_band_hz=A_BAND, n_surrogates=0).value) for tr in c2])
    rg1 = np.array([_glm_cfc_trial_r(tr, phase_grid) for tr in c1])
    rg2 = np.array([_glm_cfc_trial_r(tr, phase_grid) for tr in c2])

    lp_th = np.concatenate([_band_log10_power(c1, *P_BAND), _band_log10_power(c2, *P_BAND)])
    lp_ga = np.concatenate([_band_log10_power(c1, *A_BAND), _band_log10_power(c2, *A_BAND)])
    cond = np.concatenate([np.zeros(N_TRIALS), np.ones(N_TRIALS)])

    out: dict[str, float] = {
        "unm_raw_mi_mw": float(stats.mannwhitneyu(mi1, mi2, alternative="two-sided").pvalue),
        "ols_logmi": _ols_cond_p(np.log(np.maximum(np.concatenate([mi1, mi2]), 1e-12)), cond, lp_th, lp_ga),
        "glm_cfc_unadj_mw": float(stats.mannwhitneyu(rg1, rg2, alternative="two-sided").pvalue),
        "glm_cfc_ols_log": _ols_cond_p(np.log(np.maximum(np.concatenate([rg1, rg2]), 1e-12)), cond, lp_th, lp_ga),
    }

    for tag, metric, cal in [
        ("cheb05", "chebyshev", 0.50),
        ("euc050", "euclidean", 0.50),
        ("euc025", "euclidean", 0.25),
    ]:
        st = jnwb.stratify_trials_by_power(c1, c2, fs=FS, bands_hz={"theta": P_BAND, "gamma": A_BAND}, max_z_distance=cal, metric=metric)
        ia, ib = st["indices_a"], st["indices_b"]
        if len(ia) >= 5:
            out[f"{tag}_mw"] = float(stats.mannwhitneyu(mi1[ia], mi2[ib], alternative="two-sided").pvalue)
            out[f"{tag}_wilc"] = float(stats.wilcoxon(mi1[ia], mi2[ib]).pvalue)
        else:
            out[f"{tag}_mw"] = 1.0
            out[f"{tag}_wilc"] = 1.0
    return out


def _paired_contrast(
    alt_a: np.ndarray,
    alt_b: np.ndarray,
    cal_a: np.ndarray,
    cal_b: np.ndarray,
    pcrit_a: float,
    pcrit_b: float,
    n_boot_paired: int = 10000,
    n_boot_2stage: int = 2000,
) -> dict:
    """Paired binary detection comparison on identical seeds with 2-stage calibration bootstrap."""
    det_a = (alt_a <= pcrit_a).astype(np.int64)
    det_b = (alt_b <= pcrit_b).astype(np.int64)
    n11 = int(np.sum((det_a == 1) & (det_b == 1)))
    n10 = int(np.sum((det_a == 1) & (det_b == 0)))
    n01 = int(np.sum((det_a == 0) & (det_b == 1)))
    n00 = int(np.sum((det_a == 0) & (det_b == 0)))
    n_disc = n10 + n01
    mcnemar_p = 1.0 if n_disc == 0 else float(stats.binomtest(min(n10, n01), n_disc, 0.5).pvalue)
    diff = det_a - det_b
    delta = float(np.mean(diff))

    n_pow = alt_a.size
    n_cal = cal_a.size
    rng_p = np.random.default_rng(20261230)
    idx_p = rng_p.integers(0, n_pow, size=(n_boot_paired, n_pow))
    boot_d = np.mean(diff[idx_p], axis=1)
    paired_ci = [float(np.percentile(boot_d, 2.5)), float(np.percentile(boot_d, 97.5))]

    rng_2 = np.random.default_rng(20261231)
    b2_d = np.empty(n_boot_2stage, dtype=np.float64)
    for b in range(n_boot_2stage):
        ic = rng_2.integers(0, n_cal, size=n_cal)
        ip = rng_2.integers(0, n_pow, size=n_pow)
        pca = float(np.quantile(cal_a[ic], 0.05))
        pcb = float(np.quantile(cal_b[ic], 0.05))
        b2_d[b] = float(np.mean((alt_a[ip] <= pca).astype(np.float64) - (alt_b[ip] <= pcb).astype(np.float64)))
    two_stage_ci = [float(np.percentile(b2_d, 2.5)), float(np.percentile(b2_d, 97.5))]
    return {
        "delta": delta,
        "n_11": n11,
        "n_10": n10,
        "n_01": n01,
        "n_00": n00,
        "mcnemar_exact_p": mcnemar_p,
        "paired_boot_ci95": paired_ci,
        "two_stage_cal_boot_ci95": two_stage_ci,
    }


KEY_PAIRS = [
    ("ols_logmi", "glm_cfc_ols_log"),
    ("ols_logmi", "euc025_wilc"),
    ("ols_logmi", "euc050_wilc"),
    ("glm_cfc_ols_log", "euc025_wilc"),
    ("glm_cfc_ols_log", "glm_cfc_unadj_mw"),
]


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()
    phase_grid = np.linspace(-np.pi, np.pi, 64, endpoint=False)

    print("1/3 Calibration null stream (R=100, seeds 10000..10099)...", flush=True)
    cal_p = {m: [] for m in METHODS}
    for s in range(100):
        res = _eval_one_seed(10000 + s, 0.30, 0.30, phase_grid)
        for m in METHODS:
            cal_p[m].append(res[m])
    p_crit = {m: float(np.quantile(cal_p[m], 0.05)) for m in METHODS}

    print("2/3 Held-out null stream (R=100, seeds 30000..30099)...", flush=True)
    ho_p = {m: [] for m in METHODS}
    for s in range(100):
        res = _eval_one_seed(30000 + s, 0.30, 0.30, phase_grid)
        for m in METHODS:
            ho_p[m].append(res[m])

    null_summary = {}
    for m in METHODS:
        arr_c = np.asarray(cal_p[m])
        arr_h = np.asarray(ho_p[m])
        k_c_nom = int(np.sum(arr_c < 0.05))
        k_h_nom = int(np.sum(arr_h < 0.05))
        k_h_cal = int(np.sum(arr_h <= p_crit[m]))
        null_summary[m] = {
            "p_crit_alpha05": p_crit[m],
            "cal_nominal_fpr": {"rate": k_c_nom / 100, "ci95": _cp_ci(k_c_nom, 100)},
            "heldout_nominal_fpr": {"rate": k_h_nom / 100, "ci95": _cp_ci(k_h_nom, 100)},
            "heldout_calibrated_fpr": {"rate": k_h_cal / 100, "ci95": _cp_ci(k_h_cal, 100)},
        }
        print(f"  {m:18s}: cal_nom={k_c_nom:3d}% | ho_nom={k_h_nom:3d}% | ho_cal={k_h_cal:3d}% | p_crit={p_crit[m]:.4g}", flush=True)

    print("3/3 Power-curve stream (R=50 per regime, seeds 20000+...)...", flush=True)
    power_rows = []
    power_p_by_regime: dict[str, dict[str, list[float]]] = {}
    for label, chi1, chi2 in [
        ("aligned_0.05", 0.50, 0.45),
        ("aligned_0.10", 0.50, 0.40),
        ("aligned_0.20", 0.60, 0.40),
        ("opposing_0.10", 0.40, 0.50),
    ]:
        alt_p = {m: [] for m in METHODS}
        n_pow = 50
        for s in range(n_pow):
            seed = 20000 + int(abs(chi1 - chi2) * 1000) + (500 if chi2 > chi1 else 0) + s
            res = _eval_one_seed(seed, chi1, chi2, phase_grid)
            for m in METHODS:
                alt_p[m].append(res[m])
        power_p_by_regime[label] = {m: list(alt_p[m]) for m in METHODS}
        mrow = {}
        for m in METHODS:
            arr = np.asarray(alt_p[m])
            k_nom = int(np.sum(arr < 0.05))
            k_cal = int(np.sum(arr <= p_crit[m]))
            mrow[m] = {
                "nominal_power": {"rate": k_nom / n_pow, "ci95": _cp_ci(k_nom, n_pow)},
                "size_matched_power": {"rate": k_cal / n_pow, "ci95": _cp_ci(k_cal, n_pow)},
                "roc_auc_vs_heldout_null": _roc_auc(ho_p[m], alt_p[m]),
            }
        paired_contrasts = {}
        for ma, mb in KEY_PAIRS:
            pc = _paired_contrast(
                np.asarray(alt_p[ma]),
                np.asarray(alt_p[mb]),
                np.asarray(cal_p[ma]),
                np.asarray(cal_p[mb]),
                p_crit[ma],
                p_crit[mb],
            )
            paired_contrasts[f"{ma}__vs__{mb}"] = pc
        power_rows.append({
            "regime": label,
            "chi_1": chi1,
            "chi_2": chi2,
            "n_seeds": n_pow,
            "methods": mrow,
            "paired_contrasts": paired_contrasts,
        })
        print(
            f"  {label:14s} size-matched: "
            f"euc25_w={mrow['euc025_wilc']['size_matched_power']['rate']:.2f} "
            f"euc50_w={mrow['euc050_wilc']['size_matched_power']['rate']:.2f} "
            f"ols={mrow['ols_logmi']['size_matched_power']['rate']:.2f} "
            f"glm_adj={mrow['glm_cfc_ols_log']['size_matched_power']['rate']:.2f} "
            f"glm_unadj={mrow['glm_cfc_unadj_mw']['size_matched_power']['rate']:.2f}",
            flush=True,
        )

    payload = {
        "schema": "jnwb.p8_4.pac_size_matched_glmcic.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "elapsed_s": round(time.time() - t0, 2),
        "design": {
            "fs_hz": FS,
            "trial_len_samples": TRIAL_LEN,
            "n_trials_per_cond": N_TRIALS,
            "phase_band_hz": list(P_BAND),
            "amp_band_hz": list(A_BAND),
            "sigma_noise": SIGMA_NOISE,
            "cal_null_seeds": "10000..10099 (R=100)",
            "heldout_null_seeds": "30000..30099 (R=100)",
            "power_seeds": "20000+1000*|dChi|+(500 if opposing)+s (R=50)",
            "glm_cfc_spec": "Kramer & Eden (2013) Gamma log-link GLM, 2-harmonic Fourier phase basis, 4x decimated (500 pts/trial), 4th-order Butterworth SOS filtfilt, R_glm = max_phi |exp(eta(phi)-eta_0)-1|",
            "paired_uncertainty_spec": "Exact McNemar binomial test on discordant (n10, n01), 10,000-draw paired-seed bootstrap (seed 20261230), and 2,000-draw two-stage calibration+power bootstrap (seed 20261231)",
        },
        "null_summary": null_summary,
        "power_curve": power_rows,
        "raw_pvalues": {
            "cal_p": cal_p,
            "heldout_p": ho_p,
            "power_p": power_p_by_regime,
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
