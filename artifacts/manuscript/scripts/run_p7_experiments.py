#!/usr/bin/env python3
"""Unified jnwb==0.3.3 scientific experiment suite for JNWB manuscript p7.1.

Produces /mnt/e/repos/_jnwb_w1/artifacts/manuscript/results/p7_0_experiments.json
entirely under jnwb==0.3.3:
  - Exp A: R=100 multi-seed PAC sweeps (phase-drifting theta so circular time-shift
           surrogates break coupling cleanly) & two-condition low-SNR stress test
           (unmatched raw MI, caliper sweep [0.25, 0.50, 0.75, 1.00] with both
           Mann-Whitney and Wilcoxon tests, per-trial surrogate-z Type I error,
           and OLS log-power regression Type I error).
  - Exp B: Paired 24-ch null specificity (n=100/family), paired 24-ch planted
           crossovers (n=100/depth, uniform-gain AND random-gain arms, canonical
           narrowband Gaussian motif, reading res_ap.crossover_contact) across
           vFLIP2, vFLIP-GI, vFLIP-Aperiodic-GI (permutation & phase_randomization),
           motif energy in span{1, log f}, plus illustrative real DANDI 000253
           VISpm 10-ch LFP.
  - Exp C: DANDI 000253 100-grating vs 25-trial grating subsample (R=50) vs 25-blank
           control, per-contact D_rom/D_arith/D_geom with 1,000-draw trial-bootstrap
           95% CIs, and analytic AR(1) PSD vs theoretical Welch SE.
  - Exp D: wPLI zero-lag-only control.
  - Exp E: Frozen 0.3.0 agent benchmark secondary summaries (Gemini completed-only).
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import json
import time
from pathlib import Path

import numpy as np
from scipy import stats

import jnwb

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "artifacts/manuscript/results/p7_0_experiments.json"


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _synth_pac_drifting(
    rng: np.random.Generator,
    n_samples: int,
    fs: float,
    chi: float,
    a_fp: float,
    a_fa: float,
    sigma_noise: float,
) -> np.ndarray:
    """Phase-drifting theta oscillator (matching replicate_tort2010.py) so circular time-shift surrogates break coupling."""
    t = np.arange(n_samples) / fs
    phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.04 * rng.normal(size=n_samples))
    env = a_fa * ((1.0 - chi) * np.cos(phi) + 1.0 + chi) / 2.0
    return env * np.sin(2.0 * np.pi * 65.0 * t) + a_fp * np.sin(phi) + rng.normal(0.0, sigma_noise, size=n_samples)


def run_exp_a_pac_montecarlo(n_seeds: int = 100) -> dict:
    t0 = time.time()
    fs = 1000.0
    n_samp = 5000  # 5 s
    p_band = (4.0, 10.0)
    a_band = (45.0, 85.0)
    base_rng = np.random.default_rng(20261219)

    gamma_amps = [0.15, 0.35, 0.80, 2.00]
    mi_by_g = {a: [] for a in gamma_amps}
    z_by_g = {a: [] for a in gamma_amps}
    for s in range(n_seeds):
        for a_fa in gamma_amps:
            r = np.random.default_rng(int(base_rng.integers(0, 2**31 - 1)))
            sig = _synth_pac_drifting(r, n_samp, fs, chi=0.30, a_fp=1.50, a_fa=a_fa, sigma_noise=0.60)
            res = jnwb.phase_amplitude_coupling(sig, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=40, rng=s)
            mi_by_g[a_fa].append(float(res.value))
            z_by_g[a_fa].append(float(res.z_score))

    gamma_sweep = []
    for a_fa in gamma_amps:
        arr, zarr = np.array(mi_by_g[a_fa]), np.array(z_by_g[a_fa])
        gamma_sweep.append({
            "a_fa": a_fa,
            "mi_median": float(np.median(arr)),
            "mi_ci95": [float(np.percentile(arr, 2.5)), float(np.percentile(arr, 97.5))],
            "z_median": float(np.median(zarr)),
            "z_ci95": [float(np.percentile(zarr, 2.5)), float(np.percentile(zarr, 97.5))],
        })
    g_ratios = np.array(mi_by_g[2.00]) / np.maximum(np.array(mi_by_g[0.15]), 1e-12)

    theta_amps = [0.15, 0.35, 0.80, 2.00]
    theta_sweep = []
    for a_fp in theta_amps:
        mis, zs = [], []
        for s in range(n_seeds):
            r = np.random.default_rng(int(base_rng.integers(0, 2**31 - 1)))
            sig = _synth_pac_drifting(r, n_samp, fs, chi=0.30, a_fp=a_fp, a_fa=0.60, sigma_noise=0.60)
            res = jnwb.phase_amplitude_coupling(sig, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=40, rng=s)
            mis.append(float(res.value))
            zs.append(float(res.z_score))
        arr, zarr = np.array(mis), np.array(zs)
        theta_sweep.append({
            "a_fp": a_fp,
            "mi_median": float(np.median(arr)),
            "mi_ci95": [float(np.percentile(arr, 2.5)), float(np.percentile(arr, 97.5))],
            "z_median": float(np.median(zarr)),
            "z_ci95": [float(np.percentile(zarr, 2.5)), float(np.percentile(zarr, 97.5))],
        })

    # Two-condition low-SNR stress test (R=100, 40 trials/cond, identical chi=0.30)
    n_trials = 40
    trial_len = 2000
    calipers = [0.25, 0.50, 0.75, 1.00]
    unm_ratios, unm_z_ratios = [], []
    pt_z1_meds, pt_z2_meds, pt_z_ratios, pt_z_cliffs = [], [], [], []
    smd_before_max = []
    fp_unm_raw, fp_unm_z, fp_ols_mi, fp_ols_logmi = 0, 0, 0, 0
    cal_data = {
        c: {
            "n_pairs": [], "smd_after": [], "ratios": [], "z_ratios": [],
            "fp_mw": 0, "fp_wilc": 0, "fp_z_mw": 0, "n_elig": 0,
        }
        for c in calipers
    }
    def_n_pairs, def_smd = [], []
    def_elig, def_fp_mw, def_fp_wilc, def_fp_z_mw = 0, 0, 0, 0

    def _band_log10_power(trials: np.ndarray, f_lo: float, f_hi: float) -> np.ndarray:
        freqs_p, pxx = jnwb.compute_psd(trials, fs=fs, nperseg=min(512, trials.shape[-1]), axis=-1)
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

    for s in range(n_seeds):
        r = np.random.default_rng(10000 + s)
        a1 = r.lognormal(mean=np.log(0.45), sigma=0.45, size=n_trials)
        a2 = r.lognormal(mean=np.log(1.05), sigma=0.45, size=n_trials)
        c1 = np.stack([_synth_pac_drifting(r, trial_len, fs, chi=0.30, a_fp=float(a1[i]), a_fa=float(a1[i]), sigma_noise=0.65) for i in range(n_trials)])
        c2 = np.stack([_synth_pac_drifting(r, trial_len, fs, chi=0.30, a_fp=float(a2[i]), a_fa=float(a2[i]), sigma_noise=0.65) for i in range(n_trials)])

        p1 = jnwb.phase_amplitude_coupling(c1, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=30, rng=s)
        p2 = jnwb.phase_amplitude_coupling(c2, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=30, rng=s)
        unm_ratios.append(float(p2.value) / max(float(p1.value), 1e-12))
        unm_z_ratios.append(float(p2.z_score) / max(float(p1.z_score), 1e-3))

        res1_tr = [jnwb.phase_amplitude_coupling(tr, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=30, rng=s * 100 + i) for i, tr in enumerate(c1)]
        res2_tr = [jnwb.phase_amplitude_coupling(tr, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=30, rng=s * 100 + 50 + i) for i, tr in enumerate(c2)]
        mi1_all = np.array([float(x.value) for x in res1_tr])
        mi2_all = np.array([float(x.value) for x in res2_tr])
        z1_all = np.array([float(x.z_score) for x in res1_tr])
        z2_all = np.array([float(x.z_score) for x in res2_tr])

        pt_z1_meds.append(float(np.median(z1_all)))
        pt_z2_meds.append(float(np.median(z2_all)))
        pt_z_ratios.append(float(np.median(z2_all)) / max(float(np.median(z1_all)), 1e-3))
        u_stat = float(stats.mannwhitneyu(z2_all, z1_all, alternative="two-sided").statistic)
        pt_z_cliffs.append(2.0 * u_stat / (n_trials * n_trials) - 1.0)

        if stats.mannwhitneyu(mi1_all, mi2_all, alternative="two-sided").pvalue < 0.05:
            fp_unm_raw += 1
        if stats.mannwhitneyu(z1_all, z2_all, alternative="two-sided").pvalue < 0.05:
            fp_unm_z += 1

        # OLS log-power regression control: y ~ 1 + cond + log10(P_theta) + log10(P_gamma)
        lp_th = np.concatenate([_band_log10_power(c1, *p_band), _band_log10_power(c2, *p_band)])
        lp_ga = np.concatenate([_band_log10_power(c1, *a_band), _band_log10_power(c2, *a_band)])
        cond_vec = np.concatenate([np.zeros(n_trials), np.ones(n_trials)])
        y_mi = np.concatenate([mi1_all, mi2_all])
        y_log = np.log(np.maximum(y_mi, 1e-12))
        if _ols_cond_p(y_mi, cond_vec, lp_th, lp_ga) < 0.05:
            fp_ols_mi += 1
        if _ols_cond_p(y_log, cond_vec, lp_th, lp_ga) < 0.05:
            fp_ols_logmi += 1

        strat_def = jnwb.stratify_trials_by_power(c1, c2, fs=fs, bands_hz={"theta": p_band, "gamma": a_band})
        ia_d, ib_d = strat_def["indices_a"], strat_def["indices_b"]
        def_n_pairs.append(int(len(ia_d)))
        if len(ia_d) >= 5:
            def_elig += 1
            def_smd.append(float(np.max(np.abs(strat_def["smd_after"]))))
            if stats.mannwhitneyu(mi1_all[ia_d], mi2_all[ib_d], alternative="two-sided").pvalue < 0.05:
                def_fp_mw += 1
            if stats.wilcoxon(mi1_all[ia_d], mi2_all[ib_d]).pvalue < 0.05:
                def_fp_wilc += 1
            if stats.mannwhitneyu(z1_all[ia_d], z2_all[ib_d], alternative="two-sided").pvalue < 0.05:
                def_fp_z_mw += 1

        for cal in calipers:
            strat = jnwb.stratify_trials_by_power(c1, c2, fs=fs, bands_hz={"theta": p_band, "gamma": a_band}, max_z_distance=cal, metric="euclidean")
            idx_a, idx_b = strat["indices_a"], strat["indices_b"]
            if cal == 0.75:
                smd_before_max.append(float(np.max(np.abs(strat["smd_before"]))))
            cal_data[cal]["n_pairs"].append(int(len(idx_a)))
            if len(idx_a) >= 5:
                cal_data[cal]["n_elig"] += 1
                cal_data[cal]["smd_after"].append(float(np.max(np.abs(strat["smd_after"]))))
                pm1 = jnwb.phase_amplitude_coupling(c1[idx_a], fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=30, rng=s)
                pm2 = jnwb.phase_amplitude_coupling(c2[idx_b], fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=30, rng=s)
                cal_data[cal]["ratios"].append(float(pm2.value) / max(float(pm1.value), 1e-12))
                cal_data[cal]["z_ratios"].append(float(pm2.z_score) / max(float(pm1.z_score), 1e-3))
                if stats.mannwhitneyu(mi1_all[idx_a], mi2_all[idx_b], alternative="two-sided").pvalue < 0.05:
                    cal_data[cal]["fp_mw"] += 1
                if stats.wilcoxon(mi1_all[idx_a], mi2_all[idx_b]).pvalue < 0.05:
                    cal_data[cal]["fp_wilc"] += 1
                if stats.mannwhitneyu(z1_all[idx_a], z2_all[idx_b], alternative="two-sided").pvalue < 0.05:
                    cal_data[cal]["fp_z_mw"] += 1

    caliper_sweep = []
    for cal in calipers:
        cd = cal_data[cal]
        ne = cd["n_elig"]
        caliper_sweep.append({
            "caliper": cal,
            "n_eligible_seeds": ne,
            "n_matched_pairs_median": float(np.median(cd["n_pairs"])),
            "n_matched_pairs_p95": [float(np.percentile(cd["n_pairs"], 2.5)), float(np.percentile(cd["n_pairs"], 97.5))],
            "smd_after_max_median": float(np.median(cd["smd_after"])) if cd["smd_after"] else None,
            "matched_raw_mi_ratio": {
                "median": float(np.median(cd["ratios"])),
                "p95": [float(np.percentile(cd["ratios"], 2.5)), float(np.percentile(cd["ratios"], 97.5))],
            } if cd["ratios"] else None,
            "type1_error_matched_mw": {"rate": cd["fp_mw"] / ne, "ci95": clopper_pearson(cd["fp_mw"], ne)} if ne else None,
            "type1_error_matched_wilcoxon": {"rate": cd["fp_wilc"] / ne, "ci95": clopper_pearson(cd["fp_wilc"], ne)} if ne else None,
            "type1_error_matched_z_mw": {"rate": cd["fp_z_mw"] / ne, "ci95": clopper_pearson(cd["fp_z_mw"], ne)} if ne else None,
        })

    # Power curve under true coupling difference (aligned delta_chi in {0.05, 0.10, 0.20} + opposing -0.10, R=50 seeds)
    power_curve = []
    for label, chi1_p, chi2_p in [
        ("aligned_0.05", 0.50, 0.45),
        ("aligned_0.10", 0.50, 0.40),
        ("aligned_0.20", 0.60, 0.40),
        ("opposing_0.10", 0.40, 0.50),
    ]:
        tp_cal25_mw, tp_cal25_wilc, tp_cal50_mw, tp_cal50_wilc, tp_ols_log = 0, 0, 0, 0, 0
        n_pow = 50
        for s in range(n_pow):
            r = np.random.default_rng(20000 + int(abs(chi1_p - chi2_p) * 1000) + (500 if chi2_p > chi1_p else 0) + s)
            a1 = r.lognormal(mean=np.log(0.45), sigma=0.45, size=n_trials)
            a2 = r.lognormal(mean=np.log(1.05), sigma=0.45, size=n_trials)
            c1 = np.stack([_synth_pac_drifting(r, trial_len, fs, chi=chi1_p, a_fp=float(a1[i]), a_fa=float(a1[i]), sigma_noise=0.65) for i in range(n_trials)])
            c2 = np.stack([_synth_pac_drifting(r, trial_len, fs, chi=chi2_p, a_fp=float(a2[i]), a_fa=float(a2[i]), sigma_noise=0.65) for i in range(n_trials)])
            mi1_p = np.array([float(jnwb.phase_amplitude_coupling(tr, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=0).value) for tr in c1])
            mi2_p = np.array([float(jnwb.phase_amplitude_coupling(tr, fs=fs, phase_band_hz=p_band, amp_band_hz=a_band, n_surrogates=0).value) for tr in c2])
            lp_th = np.concatenate([_band_log10_power(c1, *p_band), _band_log10_power(c2, *p_band)])
            lp_ga = np.concatenate([_band_log10_power(c1, *a_band), _band_log10_power(c2, *a_band)])
            cond_vec = np.concatenate([np.zeros(n_trials), np.ones(n_trials)])
            y_log = np.log(np.maximum(np.concatenate([mi1_p, mi2_p]), 1e-12))
            if _ols_cond_p(y_log, cond_vec, lp_th, lp_ga) < 0.05:
                tp_ols_log += 1
            for cal, is_25 in [(0.25, True), (0.50, False)]:
                st_p = jnwb.stratify_trials_by_power(c1, c2, fs=fs, bands_hz={"theta": p_band, "gamma": a_band}, max_z_distance=cal, metric="euclidean")
                ia, ib = st_p["indices_a"], st_p["indices_b"]
                if len(ia) >= 5:
                    if stats.mannwhitneyu(mi1_p[ia], mi2_p[ib], alternative="two-sided").pvalue < 0.05:
                        if is_25:
                            tp_cal25_mw += 1
                        else:
                            tp_cal50_mw += 1
                    if stats.wilcoxon(mi1_p[ia], mi2_p[ib]).pvalue < 0.05:
                        if is_25:
                            tp_cal25_wilc += 1
                        else:
                            tp_cal50_wilc += 1
        power_curve.append({
            "regime": label, "chi_1": chi1_p, "chi_2": chi2_p, "delta_chi": round(chi1_p - chi2_p, 2), "n_seeds": n_pow,
            "tpr_cal25_mw": {"rate": tp_cal25_mw / n_pow, "ci95": clopper_pearson(tp_cal25_mw, n_pow)},
            "tpr_cal25_wilcoxon": {"rate": tp_cal25_wilc / n_pow, "ci95": clopper_pearson(tp_cal25_wilc, n_pow)},
            "tpr_cal50_mw": {"rate": tp_cal50_mw / n_pow, "ci95": clopper_pearson(tp_cal50_mw, n_pow)},
            "tpr_cal50_wilcoxon": {"rate": tp_cal50_wilc / n_pow, "ci95": clopper_pearson(tp_cal50_wilc, n_pow)},
            "tpr_ols_logmi": {"rate": tp_ols_log / n_pow, "ci95": clopper_pearson(tp_ols_log, n_pow)},
        })

    c75 = cal_data[0.75]
    ne75 = c75["n_elig"]
    return {
        "n_seeds": n_seeds,
        "elapsed_s": round(time.time() - t0, 2),
        "gamma_sweep": gamma_sweep,
        "gamma_ratio_2p0_over_0p15": {
            "median": float(np.median(g_ratios)),
            "ci95": [float(np.percentile(g_ratios, 2.5)), float(np.percentile(g_ratios, 97.5))],
        },
        "theta_sweep": theta_sweep,
        "two_condition_stress_test": {
            "n_trials_per_cond": n_trials,
            "n_matched_pairs_median": float(np.median(c75["n_pairs"])),
            "n_matched_pairs_ci95": [float(np.percentile(c75["n_pairs"], 2.5)), float(np.percentile(c75["n_pairs"], 97.5))],
            "smd_before_max_median": float(np.median(smd_before_max)),
            "smd_after_max_median": float(np.median(c75["smd_after"])),
            "unmatched_raw_mi_ratio": {"median": float(np.median(unm_ratios)), "ci95": [float(np.percentile(unm_ratios, 2.5)), float(np.percentile(unm_ratios, 97.5))]},
            "matched_raw_mi_ratio": {"median": float(np.median(c75["ratios"])), "ci95": [float(np.percentile(c75["ratios"], 2.5)), float(np.percentile(c75["ratios"], 97.5))]},
            "unmatched_z_ratio": {"median": float(np.median(unm_z_ratios)), "ci95": [float(np.percentile(unm_z_ratios, 2.5)), float(np.percentile(unm_z_ratios, 97.5))]},
            "matched_z_ratio": {"median": float(np.median(c75["z_ratios"])), "ci95": [float(np.percentile(c75["z_ratios"], 2.5)), float(np.percentile(c75["z_ratios"], 97.5))]},
            "per_trial_z_c1_median": float(np.median(pt_z1_meds)),
            "per_trial_z_c2_median": float(np.median(pt_z2_meds)),
            "per_trial_z_ratio_median": float(np.median(pt_z_ratios)),
            "per_trial_z_cliffs_delta_median": float(np.median(pt_z_cliffs)),
            "type1_error_unmatched_raw": {"rate": fp_unm_raw / n_seeds, "ci95": clopper_pearson(fp_unm_raw, n_seeds)},
            "type1_error_matched_raw_mw": {"rate": c75["fp_mw"] / ne75, "ci95": clopper_pearson(c75["fp_mw"], ne75)},
            "type1_error_matched_raw": {"rate": c75["fp_wilc"] / ne75, "ci95": clopper_pearson(c75["fp_wilc"], ne75)},
            "type1_error_unmatched_z_mw": {"rate": fp_unm_z / n_seeds, "ci95": clopper_pearson(fp_unm_z, n_seeds)},
            "type1_error_ols_mi": {"rate": fp_ols_mi / n_seeds, "ci95": clopper_pearson(fp_ols_mi, n_seeds)},
            "type1_error_ols_logmi": {"rate": fp_ols_logmi / n_seeds, "ci95": clopper_pearson(fp_ols_logmi, n_seeds)},
            "shipped_default_chebyshev_0p5": {
                "metric": "chebyshev", "max_z_distance": 0.5, "n_eligible_seeds": def_elig,
                "n_matched_pairs_median": float(np.median(def_n_pairs)),
                "smd_after_max_median": float(np.median(def_smd)),
                "type1_error_mw": {"rate": def_fp_mw / def_elig, "ci95": clopper_pearson(def_fp_mw, def_elig)},
                "type1_error_wilcoxon": {"rate": def_fp_wilc / def_elig, "ci95": clopper_pearson(def_fp_wilc, def_elig)},
                "type1_error_z_mw": {"rate": def_fp_z_mw / def_elig, "ci95": clopper_pearson(def_fp_z_mw, def_elig)},
            },
            "caliper_sweep": caliper_sweep,
            "power_curve_true_delta_chi": power_curve,
        },
    }


def _eval_null_family_worker(args: tuple) -> dict:
    fam, n_null, seed = args
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    z_norm = np.linspace(0.0, 1.0, n_ch)
    rng = np.random.default_rng(seed)
    cnt = {"vflip2": 0, "vflip_gi": 0, "ap_perm": 0, "ap_phase": 0}
    for i in range(n_null):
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

        cnt["vflip2"] += int(bool(jnwb.vflip2(psd, freqs, contact_spacing_um=100.0).accepted))
        cnt["vflip_gi"] += int(bool(jnwb.vflip_gi(psd, freqs, contact_spacing_um=100.0).accepted))
        cnt["ap_perm"] += int(bool(jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, null_method="permutation", n_permutations=200, rng=i).accepted))
        cnt["ap_phase"] += int(bool(jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, null_method="phase_randomization", n_permutations=200, rng=i).accepted))

    row = {"family": fam, "n": n_null}
    for k, v in cnt.items():
        row[k] = {"fpr": v / n_null, "ci95": clopper_pearson(v, n_null)}
    return row


def _eval_planted_depth_worker(args: tuple) -> dict:
    """Canonical narrowband Gaussian oscillatory crossover generator (matching calibrate_vflip_aperiodic.py)."""
    frac_depth, n_trials, seed_base, gain_sigma = args
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    c_true = frac_depth * (n_ch - 1)
    low_prof = np.clip((depth - frac_depth) / max(1e-6, 1.0 - frac_depth), 0.0, 1.0)[:, None]
    high_prof = np.clip((frac_depth - depth) / max(1e-6, frac_depth), 0.0, 1.0)[:, None]

    errs = {"vflip2": [], "vflip_gi": [], "ap_perm": [], "ap_phase": []}
    signed = {"vflip2": [], "vflip_gi": [], "ap_perm": [], "ap_phase": []}
    rec2 = {"vflip2": 0, "vflip_gi": 0, "ap_perm": 0, "ap_phase": 0}
    max_inv_diff = 0.0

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

        r_v2 = jnwb.vflip2(psd, freqs, contact_spacing_um=100.0)
        r_gi = jnwb.vflip_gi(psd, freqs, contact_spacing_um=100.0)
        r_ap = jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, null_method="permutation", n_permutations=400, rng=seed_base + i)
        r_ph = jnwb.vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, null_method="phase_randomization", n_permutations=400, rng=seed_base + i)

        if i < 20 and r_ap.crossover_contact is not None:
            gains = rng.uniform(0.2, 10.0, size=n_ch)
            deltas = rng.uniform(-1.0, 1.0, size=n_ch)
            psd_t = (gains[:, None] ** 2) * (freqs[None, :] ** (-deltas[:, None])) * psd
            r_t = jnwb.vflip_aperiodic_gi(psd_t, freqs, contact_spacing_um=100.0, null_method="permutation", n_permutations=400, rng=seed_base + i)
            if r_t.crossover_contact is not None:
                max_inv_diff = max(max_inv_diff, abs(float(r_ap.crossover_contact) - float(r_t.crossover_contact)))

        for key, acc, ch in [
            ("vflip2", bool(r_v2.accepted), r_v2.crossover_channel),
            ("vflip_gi", bool(r_gi.accepted), r_gi.crossover_channel),
            ("ap_perm", bool(r_ap.accepted), r_ap.crossover_contact),
            ("ap_phase", bool(r_ph.accepted), r_ph.crossover_contact),
        ]:
            if acc and ch is not None:
                e = float(ch) - c_true
                errs[key].append(abs(e))
                signed[key].append(e)
                if abs(e) <= 2.0:
                    rec2[key] += 1

    prow = {"depth_frac": frac_depth, "gain_sigma": gain_sigma, "c_true": c_true, "n": n_trials, "max_invariance_diff": float(max_inv_diff)}
    for k in errs:
        prow[k] = {
            "tpr": len(errs[k]) / n_trials,
            "cond_medae": float(np.median(errs[k])) if errs[k] else None,
            "signed_bias_median": float(np.median(signed[k])) if signed[k] else None,
            "uncond_pm2c_rate": rec2[k] / n_trials,
            "uncond_pm2c_ci95": clopper_pearson(rec2[k], n_trials),
        }
    return prow


def run_exp_b_laminar_paired(n_null: int = 100, n_planted: int = 100) -> dict:
    t0 = time.time()
    families = [
        "white_noise", "ar_background", "gain_and_tilt_null",
        "gamma_only_ramp", "beta_only_ramp", "smooth_random_profiles",
    ]
    depths = [0.2, 0.3, 0.5, 0.7, 0.8]
    with ProcessPoolExecutor(max_workers=6) as pool:
        null_rows = list(pool.map(_eval_null_family_worker, [(f, n_null, 20261219 + idx * 100) for idx, f in enumerate(families)]))
        planted_rows = list(pool.map(_eval_planted_depth_worker, [(d, n_planted, 300000 + idx * 1000, 0.0) for idx, d in enumerate(depths)]))
        # Exact paired base probes (same seed_base!) for random-gain depths 0.2 (idx 0), 0.5 (idx 2), 0.8 (idx 4)
        planted_rg_rows = list(pool.map(_eval_planted_depth_worker, [(depths[idx], n_planted, 300000 + idx * 1000, 0.6) for idx in (0, 2, 4)]))
        # Exact paired gain-SD sweep at depth 0.5 (idx 2): sigma_g in {0.0, 0.2, 0.4, 0.6}
        gain_sweep_rows = list(pool.map(_eval_planted_depth_worker, [(0.5, n_planted, 300000 + 2 * 1000, gs) for gs in (0.0, 0.2, 0.4, 0.6)]))

    # Motif energy fraction in span{1, log f} on [4, 150] Hz (octave-weighted)
    freqs = np.arange(4.0, 151.0, 1.0)
    w = 1.0 / freqs
    X = np.column_stack([np.ones_like(freqs), np.log(freqs)])
    W = np.diag(w)
    P = X @ np.linalg.inv(X.T @ W @ X) @ X.T @ W
    g_low = 0.9 * np.exp(-0.5 * ((freqs - 18.0) / 4.0) ** 2)
    g_high = 0.9 * np.exp(-0.5 * ((freqs - 80.0) / 15.0) ** 2)
    motif_low_frac = float((g_low @ W @ (P @ g_low)) / (g_low @ W @ g_low))
    motif_high_frac = float((g_high @ W @ (P @ g_high)) / (g_high @ W @ g_high))

    # Illustrative real DANDI 000253 VISpm 10-ch LFP
    from pynwb import NWBHDF5IO
    with NWBHDF5IO(str(REPO / "examples/data/dandi000253_excerpt.nwb"), "r") as io:
        nwb = io.read()
        es = nwb.acquisition["probe_1_lfp"].electrical_series["probe_1_lfp_window"]
        lfp = (np.asarray(es.data[:], dtype=float) * float(es.conversion)).T
        fs_lfp = 1249.9987
    f_real, psd_real = jnwb.compute_psd(lfp, fs=fs_lfp, nperseg=1024, axis=-1)
    r_v2 = jnwb.vflip2(psd_real, f_real, contact_spacing_um=80.0)
    r_gi = jnwb.vflip_gi(psd_real, f_real, contact_spacing_um=80.0)
    r_ap = jnwb.vflip_aperiodic_gi(psd_real, f_real, contact_spacing_um=80.0, null_method="permutation", n_permutations=400, rng=0)
    r_ph = jnwb.vflip_aperiodic_gi(psd_real, f_real, contact_spacing_um=80.0, null_method="phase_randomization", n_permutations=400, rng=0)

    return {
        "n_channels": 24,
        "elapsed_s": round(time.time() - t0, 2),
        "motif_energy_in_span_1_logf": {"low_18hz": motif_low_frac, "high_80hz": motif_high_frac},
        "paired_null_rows": null_rows,
        "paired_planted_rows": planted_rows,
        "paired_planted_random_gain_rows": planted_rg_rows,
        "paired_gain_sigma_sweep_d05": gain_sweep_rows,
        "real_dandi000253_vispm_lfp": {
            "n_channels": int(lfp.shape[0]), "fs_hz": fs_lfp,
            "vflip2": {"accepted": bool(r_v2.accepted), "crossover_channel": None if r_v2.crossover_channel is None else float(r_v2.crossover_channel)},
            "vflip_gi": {"accepted": bool(r_gi.accepted), "crossover_channel": None if r_gi.crossover_channel is None else float(r_gi.crossover_channel), "goodness": float(r_gi.goodness)},
            "vflip_aperiodic_perm": {"accepted": bool(r_ap.accepted), "crossover_contact": None if r_ap.crossover_contact is None else float(r_ap.crossover_contact), "p_value": float(r_ap.p_value)},
            "vflip_aperiodic_phase": {"accepted": bool(r_ph.accepted), "crossover_contact": None if r_ph.crossover_contact is None else float(r_ph.crossover_contact), "p_value": float(r_ph.p_value)},
        },
    }


def run_exp_c_dandi_and_analytic_psd() -> dict:
    from pynwb import NWBHDF5IO
    with NWBHDF5IO(str(REPO / "examples/data/dandi000253_excerpt.nwb"), "r") as io:
        nwb = io.read()
        df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = df["start_time"].to_numpy(float)
        ori = df["orientation"].to_numpy(float)
        grating_mask = np.isfinite(ori)
        blank_mask = ~grating_mask
        units_df = nwb.units.to_dataframe()
        good_idx = np.where(units_df["quality"].to_numpy() == "good")[0]
        csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)

        centers = np.linspace(-190.0, 490.0, 35)
        bmask, emask = centers < 0.0, (centers >= 0.0) & (centers <= 300.0)

        # Precompute per-trial pre/post rates for all 246 good units on 100 grating & 25 blank trials
        g_onsets = onsets[grating_mask]
        b_onsets = onsets[blank_mask]
        g_pre = np.zeros((len(good_idx), len(g_onsets)))
        g_post = np.zeros((len(good_idx), len(g_onsets)))
        b_pre = np.zeros((len(good_idx), len(b_onsets)))
        b_post = np.zeros((len(good_idx), len(b_onsets)))
        for ui, uid in enumerate(good_idx):
            sp = csr.unit_spikes(int(uid))
            rg = np.asarray(jnwb.bin_spikes(sp, window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=g_onsets, output="rate"), float)
            rb = np.asarray(jnwb.bin_spikes(sp, window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=b_onsets, output="rate"), float)
            g_pre[ui], g_post[ui] = rg[:, bmask].mean(1), rg[:, emask].mean(1)
            b_pre[ui], b_post[ui] = rb[:, bmask].mean(1), rb[:, emask].mean(1)

        def _fdr_count(pre_m, post_m):
            _, pv = stats.ttest_rel(post_m, pre_m, axis=1)
            pv = np.where(np.isfinite(pv), pv, 1.0)
            q = np.asarray(jnwb.fdr_correct(pv, method="bh"), float)
            return int(np.sum(q < 0.05)), float(np.mean(post_m - pre_m))

        g_sig, g_diff = _fdr_count(g_pre, g_post)
        b_sig, b_diff = _fdr_count(b_pre, b_post)

        # Power-matched 25-trial grating subsample control (R=50 draws)
        rng_sub = np.random.default_rng(2026121905)
        sub_sigs = []
        for _ in range(50):
            idx = rng_sub.choice(len(g_onsets), size=25, replace=False)
            sc, _ = _fdr_count(g_pre[:, idx], g_post[:, idx])
            sub_sigs.append(sc)

        # Per-contact D_arith, D_rom, D_geom + 1,000-draw trial-bootstrap 95% CIs
        es = nwb.acquisition["probe_1_lfp"].electrical_series["probe_1_lfp_window"]
        lfp = (np.asarray(es.data[:], dtype=float) * float(es.conversion)).T
        ticks = np.asarray(es.timestamps[:], dtype=float)
        fs_lfp = 1249.9987
        t_lfp = ticks / 30000.0
        pre_p, evk_p = [], []
        for ts in g_onsets:
            i1 = int(np.searchsorted(t_lfp, ts))
            i0 = i1 - int(round(0.25 * fs_lfp))
            i2 = i1 + int(round(0.25 * fs_lfp))
            if i0 >= 0 and i2 <= lfp.shape[1]:
                f_p, p_pre = jnwb.compute_psd(lfp[:, i0:i1], fs=fs_lfp, nperseg=256, axis=-1)
                _, p_evk = jnwb.compute_psd(lfp[:, i1:i2], fs=fs_lfp, nperseg=256, axis=-1)
                gm = (f_p >= 30.0) & (f_p <= 80.0)
                pre_p.append(p_pre[:, gm].mean(axis=1))
                evk_p.append(p_evk[:, gm].mean(axis=1))
        pre_arr = np.stack(pre_p, axis=0)
        evk_arr = np.stack(evk_p, axis=0)
        ratios = evk_arr / pre_arr
        d_arith = 10.0 * np.log10(ratios.mean(axis=0))
        d_rom = 10.0 * np.log10(evk_arr.mean(axis=0) / pre_arr.mean(axis=0))
        d_geom = 10.0 * np.mean(np.log10(ratios), axis=0)

        rng_b = np.random.default_rng(2026121906)
        n_tr = pre_arr.shape[0]
        b_arith, b_rom, b_geom, b_gap = [], [], [], []
        for _ in range(1000):
            idx = rng_b.integers(0, n_tr, size=n_tr)
            ra = ratios[idx]
            da = 10.0 * np.log10(ra.mean(axis=0))
            dr = 10.0 * np.log10(evk_arr[idx].mean(axis=0) / pre_arr[idx].mean(axis=0))
            dg = 10.0 * np.mean(np.log10(ra), axis=0)
            b_arith.append(float(da.mean()))
            b_rom.append(float(dr.mean()))
            b_geom.append(float(dg.mean()))
            b_gap.append(float((da - dg).mean()))

    # Analytic AR(1) PSD vs theoretical Welch SE
    rng = np.random.default_rng(2026121903)
    fs, phi, sigma, n_len = 1000.0, 0.7, 1.0, 200_000
    eps = rng.normal(0.0, sigma, size=n_len)
    x = np.zeros(n_len)
    for i in range(1, n_len):
        x[i] = phi * x[i - 1] + eps[i]
    f_est, psd_est = jnwb.compute_psd(x, fs=fs, nperseg=1024)
    interior = (f_est > 5.0) & (f_est < 450.0)
    f_int = f_est[interior]
    psd_true = 2.0 * (sigma**2) / (fs * np.abs(1.0 - phi * np.exp(-1j * 2.0 * np.pi * f_int / fs)) ** 2)
    rel_err = np.abs(psd_est[interior] - psd_true) / psd_true
    # 50% overlap Hann Welch with K=390 segments -> theoretical rel SD ~ sqrt(11/(9*K)) ~ 5.6% (median abs err ~ 0.6745 * 5.6% ~ 3.8%)
    n_seg = int((n_len - 1024) // 512 + 1)
    expected_rel_sd = float(np.sqrt(11.0 / (9.0 * n_seg)))

    return {
        "grating_100": {"n_trials": 100, "n_good_units": int(len(good_idx)), "n_fdr_sig": g_sig, "frac_sig": g_sig / len(good_idx), "mean_diff_hz": g_diff},
        "grating_25_subsample_R50": {"n_trials": 25, "n_fdr_sig_median": float(np.median(sub_sigs)), "n_fdr_sig_ci95": [float(np.percentile(sub_sigs, 2.5)), float(np.percentile(sub_sigs, 97.5))]},
        "blank_25_negative_control": {"n_trials": 25, "n_good_units": int(len(good_idx)), "n_fdr_sig": b_sig, "frac_sig": b_sig / len(good_idx), "mean_diff_hz": b_diff},
        "db_estimands_10_contacts": {
            "d_arith_per_contact": [float(v) for v in d_arith],
            "d_rom_per_contact": [float(v) for v in d_rom],
            "d_geom_per_contact": [float(v) for v in d_geom],
            "d_arith_mean": float(d_arith.mean()), "d_arith_ci95": [float(np.percentile(b_arith, 2.5)), float(np.percentile(b_arith, 97.5))],
            "d_rom_mean": float(d_rom.mean()), "d_rom_ci95": [float(np.percentile(b_rom, 2.5)), float(np.percentile(b_rom, 97.5))],
            "d_geom_mean": float(d_geom.mean()), "d_geom_ci95": [float(np.percentile(b_geom, 2.5)), float(np.percentile(b_geom, 97.5))],
            "arith_minus_geom_mean": float((d_arith - d_geom).mean()), "arith_minus_geom_ci95": [float(np.percentile(b_gap, 2.5)), float(np.percentile(b_gap, 97.5))],
            "arith_minus_geom_max": float((d_arith - d_geom).max()),
        },
        "analytic_ar1_psd_check": {
            "phi": phi, "fs_hz": fs, "n_samples": n_len, "n_segments": n_seg,
            "expected_welch_rel_sd": expected_rel_sd,
            "median_rel_err": float(np.median(rel_err)), "p95_rel_err": float(np.percentile(rel_err, 95)),
        },
    }


def run_exp_d_wpli_zero_lag_control() -> dict:
    rng = np.random.default_rng(2026121904)
    common = rng.normal(0.0, 1.0, size=30_000)
    res_zero = jnwb.wpli(common + rng.normal(0.0, 0.2, size=30_000), common + rng.normal(0.0, 0.2, size=30_000), fs=1000.0, nperseg=512)
    vals = np.asarray(res_zero["wpli"], dtype=float)
    return {"zero_lag_noise_only_wpli_mean": float(np.nanmean(vals))}


def run_exp_e_benchmark_secondary() -> dict:
    raw = json.loads((REPO / "artifacts/manuscript/results/challenge_benchmark_results.json").read_text())
    gem_comp = {}
    for arm in ("C0", "C1", "C2"):
        sub = [tr for tr in raw["trials"] if tr["model"] == "gemini-4-carbon-medium" and tr["arm"] == arm]
        comp = [tr["score"] for tr in sub if not tr.get("timed_out", False) and isinstance(tr.get("output"), dict) and len(tr["output"]) > 0]
        gem_comp[arm] = {"n_completed": len(comp), "n_total": len(sub), "mean_score_completed": float(np.mean(comp)) if comp else None}
    return {"gemini_completed_only_accuracy": gem_comp}


if __name__ == "__main__":
    if OUT.exists():
        OUT.unlink()
    out = {"jnwb_version": jnwb.__version__}
    out["exp_c_dandi_and_analytic_psd"] = run_exp_c_dandi_and_analytic_psd()
    print("EXP C DONE", flush=True)
    out["exp_d_wpli_zero_lag_control"] = run_exp_d_wpli_zero_lag_control()
    out["exp_e_benchmark_secondary"] = run_exp_e_benchmark_secondary()
    print("EXP D/E DONE", flush=True)
    out["exp_a_pac_montecarlo"] = run_exp_a_pac_montecarlo(n_seeds=100)
    print("EXP A DONE", flush=True)
    out["exp_b_laminar_paired"] = run_exp_b_laminar_paired(n_null=100, n_planted=100)
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("WROTE ALL", OUT, flush=True)
