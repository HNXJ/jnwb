#!/usr/bin/env python3
"""Evaluate all 60 compendium items (R1.1-R6.10) against independently justified
first-principles numeric/statistical pass/fail criteria (never retuned post hoc).

Reads live v0.3.6 metrics from p8_3_proposal/results/v036_40live_verification.json
and runs a quick diagnostic R=50 multi-seed Hill refractory-contamination check
(preserving the frozen single-seed R5.5 outcome verbatim).

Writes p8_3_proposal/results/compendium_criteria_audit_v036.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402

IN_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/v036_40live_verification.json"
OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/compendium_criteria_audit_v036.json"


def _cp_ci(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return lo, hi


def _hill_multiseed_diagnostic(n_seeds: int = 50) -> dict:
    """Diagnostic R=50 check of Hill (2011) refractory contamination estimator (matching R5.5 generator)."""
    dur = 1000.0
    clean_ests = []
    planted_ests = []
    planted_true_vals = []
    for s in range(n_seeds):
        rng = np.random.default_rng(8500 + s)
        clean_isis = 0.0025 + rng.exponential(scale=0.0975, size=10000)
        clean_st = np.cumsum(clean_isis)
        clean_st = clean_st[clean_st < dur]
        c_est = float(jnwb.refractory_contamination(clean_st, duration_s=dur, refractory_ms=2.0, censored_ms=0.5)["contamination"])
        clean_ests.append(c_est)
        n_cont = int(0.10 * len(clean_st))
        planted_true_vals.append(float(n_cont / (len(clean_st) + n_cont)))
        cont_st = np.sort(np.concatenate([clean_st, rng.uniform(0.0, dur, size=n_cont)]))
        p_est = float(jnwb.refractory_contamination(cont_st, duration_s=dur, refractory_ms=2.0, censored_ms=0.5)["contamination"])
        planted_ests.append(p_est)
    c_arr = np.asarray(clean_ests)
    p_arr = np.asarray(planted_ests)
    planted_true = float(np.median(planted_true_vals))
    within_25 = int(np.sum(np.abs(p_arr - planted_true) <= 0.25 * planted_true))
    return {
        "n_seeds": n_seeds,
        "planted_true": planted_true,
        "clean_median": float(np.median(c_arr)),
        "planted_median": float(np.median(p_arr)),
        "planted_iqr": [float(np.percentile(p_arr, 25)), float(np.percentile(p_arr, 75))],
        "planted_p95": [float(np.percentile(p_arr, 2.5)), float(np.percentile(p_arr, 97.5))],
        "frac_within_25pct": within_25 / n_seeds,
        "note": "Diagnostic only; frozen single-seed R5.5 (seed 8505) remains evaluated against +/-25% rel. error.",
    }


def evaluate_all(by_id: dict[str, dict]) -> list[dict]:
    items: list[dict] = []

    def check(rid: str, category: str, criterion: str, passed: bool, observed: str, note: str = "") -> None:
        rec = {
            "id": rid,
            "title": by_id[rid]["title"],
            "category": category,
            "criterion_text": criterion,
            "observed_text": observed,
            "status": "PASS" if passed else "FAIL",
            "source_receipt": by_id[rid]["source_receipt"],
        }
        if note:
            rec["note"] = note
        items.append(rec)

    def M(rid: str) -> dict:
        return by_id[rid]["metrics"]

    # --- Family 1: Spectral & Aperiodic ---
    m = M("R1.1")
    check("R1.1", "recovery_oracle", "med rel err < 5%", m["median_rel_err"] < 0.05,
          f"med={m['median_rel_err']*100:.2f}%, p95={m['p95_rel_err']*100:.2f}%")
    m = M("R1.2")
    check("R1.2", "exact_identity", "max rel diff < 1e-12 & df == 0",
          m["max_rel_diff"] < 1e-12 and m["df_hz"] == 0.0,
          f"max_rel_diff={m['max_rel_diff']:.2e}, df={m['df_hz']}")
    m = M("R1.3")
    check("R1.3", "recovery_oracle", "var reduction >= 3.0x (6 tapers)",
          m["median_var_reduction_factor"] >= 3.0,
          f"factor={m['median_var_reduction_factor']:.2f}x")
    m = M("R1.4")
    check("R1.4", "exact_identity", "|L2 - 1| < 1e-12 & |peak - 25| < 0.5 Hz",
          abs(m["unit_energy_l2"] - 1.0) < 1e-12 and abs(m["recovered_peak_hz"] - m["true_freq_hz"]) < 0.5,
          f"L2={m['unit_energy_l2']:.16f}, peak={m['recovered_peak_hz']} Hz")
    m = M("R1.5")
    check("R1.5", "recovery_oracle", "max |err| < 1e-6", m["max_abs_err"] < 1e-6,
          f"max_abs_err={m['max_abs_err']:.2e}")
    m = M("R1.6")
    check("R1.6", "confound_control", "knee |err| < 0.05 & fixed bias > 0.10",
          abs(m["knee_mode_exp"] - m["true_exponent"]) < 0.05 and abs(m["fixed_mode_exp"] - m["true_exponent"]) > 0.10,
          f"knee={m['knee_mode_exp']:.3f}, fixed={m['fixed_mode_exp']:.3f} (true {m['true_exponent']:.1f})")
    m = M("R1.7")
    check("R1.7", "public_boundary", "D_arith > D_geom (Jensen) & sign differs vs D_rom",
          m["d_arith"] > m["d_geom"] and (m["d_arith"] > 0 > m["d_rom"]),
          f"arith={m['d_arith']:+.3f}, rom={m['d_rom']:+.3f}, geom={m['d_geom']:+.3f} dB")
    m = M("R1.8")
    check("R1.8", "null_calibration", "|D_rom|,|D_geom| < 0.05 dB & |D_arith - 1.2494| < 0.10 dB",
          abs(m["mean_d_rom_db"]) < 0.05 and abs(m["mean_d_geom_db"]) < 0.05 and abs(m["mean_d_arith_db"] - m["theoretical_jensen_db"]) < 0.10,
          f"rom={m['mean_d_rom_db']:+.4f}, geom={m['mean_d_geom_db']:+.4f}, arith={m['mean_d_arith_db']:+.3f} (theo +{m['theoretical_jensen_db']:.3f})")
    m = M("R1.9")
    check("R1.9", "confound_control", "causal == 0 & zero-phase > 0.05",
          m["causal_pre_onset_max"] == 0.0 and m["zero_phase_pre_onset_max"] > 0.05,
          f"causal={m['causal_pre_onset_max']:.1e}, zero_phase={m['zero_phase_pre_onset_max']:.4f}")
    m = M("R1.10")
    check("R1.10", "recovery_oracle", "60/120 Hz < -20 dB & |20 Hz| < 0.1 dB",
          m["atten_60hz_db"] < -20.0 and m["atten_120hz_db"] < -20.0 and abs(m["signal_20hz_change_db"]) < 0.1,
          f"60Hz={m['atten_60hz_db']:.1f}, 120Hz={m['atten_120hz_db']:.1f}, 20Hz={m['signal_20hz_change_db']:+.3f} dB")

    # --- Family 2: Laminar & CSD ---
    m = M("R2.1")
    check("R2.1", "receipt_linked", "all +/-2c rates > 0.21 uniform chance (n=100/depth)",
          all(v > 0.21 for v in m["vflip2_pm2c_d02_d05_d08"]) and all(v > 0.21 for v in m["ap_perm_pm2c_d02_d05_d08"]),
          f"vFLIP2={m['vflip2_pm2c_d02_d05_d08']}, Ap(perm)={m['ap_perm_pm2c_d02_d05_d08']}")
    m = M("R2.2")
    check("R2.2", "null_calibration", "FPR <= 0.05 on white & AR(1) (n=100)",
          m["white_noise_fpr_all4"] <= 0.05 and m["ar_background_fpr_all4"] <= 0.05,
          f"white={m['white_noise_fpr_all4']:.2f}, AR(1)={m['ar_background_fpr_all4']:.2f}")
    m = M("R2.3")
    check("R2.3", "confound_control", "vFLIP-GI FPR > 0.50 (failure mode) & Ap-GI <= 0.05",
          m["vflip_gi_fpr"] > 0.50 and m["ap_perm_fpr"] <= 0.05 and m["ap_phase_fpr"] <= 0.05,
          f"GI={m['vflip_gi_fpr']:.2f}, Ap(perm)={m['ap_perm_fpr']:.2f}, Ap(phase)={m['ap_phase_fpr']:.2f}")
    m = M("R2.4")
    check("R2.4", "confound_control", "Ap-GI <= 0.05 on both single-band ramps & vFLIP-GI > 0.50",
          all(x <= 0.05 for x in m["ap_perm_gam_bet"]) and all(x > 0.50 for x in m["vflip_gi_gam_bet"]),
          f"GI={m['vflip_gi_gam_bet']}, vFLIP2={m['vflip2_gam_bet']}, Ap={m['ap_perm_gam_bet']}")
    m = M("R2.5")
    check("R2.5", "failure_boundary", "perm FPR > 0.05 (documents failure) & phase FPR <= 0.05",
          m["ap_perm_fpr"] > 0.05 and m["ap_phase_fpr"] <= 0.05,
          f"vFLIP2={m['vflip2_fpr']:.2f}, perm={m['ap_perm_fpr']:.2f}, phase={m['ap_phase_fpr']:.2f}")
    m = M("R2.6")
    check("R2.6", "confound_control", "Ap-GI gain diff < 1e-9 & vFLIP2 +/-2c drops > 0.50",
          m["max_inv_diff"] < 1e-9 and (m["vflip2_pm2c"][0] - m["vflip2_pm2c"][-1]) > 0.50,
          f"inv_diff={m['max_inv_diff']:.2e}, vFLIP2={m['vflip2_pm2c']}")
    m = M("R2.7")
    check("R2.7", "failure_boundary", "exact 126 multisets & documents 95% CI undercoverage (< 0.90 vs z0)",
          m["n_multisets"] == 126 and m["cov_true_z0"] < 0.90,
          f"cov_pop={m['cov_pop_ref']:.3f}, cov_z0={m['cov_true_z0']:.3f} (n={m['n_multisets']})")
    m = M("R2.8")
    check("R2.8", "exact_identity", "contact == 7 & 3-pt stencil rel err < 1e-12",
          m["recovered_sink_contact"] == 7 and m["rel_err_stencil"] < 1e-12,
          f"ch={m['recovered_sink_contact']}, stencil={m['rel_err_stencil']:.1e}, cont={m['rel_err_continuous']*100:.1f}%")
    m = M("R2.9")
    check("R2.9", "public_boundary", "smoothing shifts sink contact (ch 7 -> ch 2)",
          m["sigma_0_contact"] != m["sigma_0625_contact"],
          f"sig0=ch{m['sigma_0_contact']} (z={m['sigma_0_z']:.2f}), sig0.625=ch{m['sigma_0625_contact']} (z={m['sigma_0625_z']:.2f})")
    m = M("R2.10")
    check("R2.10", "public_boundary", "reproduces differential abstention on partial-depth LFP",
          m["vflip_gi_accepted"] is True and not m["vflip2_accepted"] and not m["ap_perm_accepted"] and not m["ap_phase_accepted"],
          f"GI={m['vflip_gi_accepted']}(ch{m['vflip_gi_ch']}), vFLIP2/perm/phase abstain")

    # --- Family 3: PAC & Phase ---
    m = M("R3.1")
    check("R3.1", "receipt_linked", "MI/HR strictly increase & PLV saturates (>0.99 at chi=0.85)",
          m["mi_null_to_max"][1] > m["mi_null_to_max"][0] and m["hr_null_to_max"][1] > m["hr_null_to_max"][0] and m["plv_at_chi085"] > 0.99,
          f"MI={m['mi_null_to_max']}, HR={m['hr_null_to_max']}, PLV@0.85={m['plv_at_chi085']:.4f}")
    m = M("R3.2")
    check("R3.2", "confound_control", "bimodal MI > 0.01 & normalized MVL < 0.02",
          m["bimodal_mi"] > 0.01 and m["bimodal_mvl_norm"] < 0.02,
          f"MI={m['bimodal_mi']:.4f}, MVL={m['bimodal_mvl_norm']:.4f}")
    m = M("R3.3")
    check("R3.3", "confound_control", "nonuniform phase MVL > 0.20 & MI < 0.005",
          m["independent_mvl_norm"] > 0.20 and m["independent_mi"] < 0.005,
          f"MVL={m['independent_mvl_norm']:.3f}, MI={m['independent_mi']:.2e}")
    m = M("R3.4")
    check("R3.4", "confound_control", "sawtooth harmonic triggers false PAC (p < 0.05)",
          m["sawtooth_p"] < 0.05, f"MI={m['sawtooth_mi']:.4f}, p={m['sawtooth_p']:.4f}")
    m = M("R3.5")
    check("R3.5", "confound_control", "evoked transient triggers false PAC (p < 0.05)",
          m["evoked_p"] < 0.05, f"MI={m['evoked_mi']:.4f}, p={m['evoked_p']:.4f}")
    m = M("R3.6")
    check("R3.6", "receipt_linked", "gamma-amp MI ratio median > 2.0 (Prop. 1 inflation)",
          m["gamma_ratio_median"] > 2.0, f"ratio={m['gamma_ratio_median']:.2f}x")
    m = M("R3.7")
    check("R3.7", "receipt_linked", "unm/z FPR > 0.50 & Euc-0.25/OLS <= 0.05 (MW)",
          m["unm_mw_fpr"] > 0.50 and m["z_mw_fpr"] > 0.50 and m["euc025_mw_fpr"] <= 0.05 and m["ols_logmi_fpr"] <= 0.05,
          f"unm={m['unm_mw_fpr']:.2f}, z={m['z_mw_fpr']:.2f}, cheb={m['cheb05_mw_fpr']:.2f}/{m['cheb05_wilc_fpr']:.2f}, euc25={m['euc025_mw_fpr']:.2f}, ols={m['ols_logmi_fpr']:.2f}")
    m = M("R3.8")
    check("R3.8", "receipt_linked", "all aligned/opposing dChi=0.10 power > 0.50",
          all(v > 0.50 for v in m["aligned_010_cal25_cal50_ols"]) and all(v > 0.50 for v in m["opposing_010_cal25_cal50_ols"]),
          f"aligned={m['aligned_010_cal25_cal50_ols']}, opposing={m['opposing_010_cal25_cal50_ols']}")
    m = M("R3.9")
    check("R3.9", "recovery_oracle", "peak == [1,1] & q_FDR < 0.05",
          m["peak_cell"] == m["target_cell"] and m["peak_q_fdr"] < 0.05,
          f"peak={m['peak_cell']}, MI={m['peak_mi']:.4f}, q={m['peak_q_fdr']:.4f}")
    m = M("R3.10")
    check("R3.10", "null_calibration", "|PPC| < 0.02 & PLV strictly decreases with N",
          all(abs(x) < 0.02 for x in m["ppc_null_mean"]) and all(a > b for a, b in zip(m["plv_null_mean"], m["plv_null_mean"][1:])),
          f"PPC={[round(x,4) for x in m['ppc_null_mean']]}, PLV={[round(x,3) for x in m['plv_null_mean']]}")

    # --- Family 4: Connectivity ---
    m = M("R4.1")
    check("R4.1", "confound_control", "|Im(Coh)| < 0.10 & std Coh > 0.80",
          m["abs_imag_coherency"] < 0.10 and m["std_coherence_mean"] > 0.80,
          f"Coh={m['std_coherence_mean']:.3f}, |Im|={m['abs_imag_coherency']:.4f}")
    m = M("R4.2")
    check("R4.2", "receipt_linked", "wPLI lagged > 0.50 & zero-lag < 0.20",
          m["wpli_lagged"] > 0.50 and m["wpli_zero_lag"] < 0.20,
          f"lag={m['wpli_lagged']:.3f}, 0-lag={m['wpli_zero_lag']:.3f}")
    m = M("R4.3")
    vals = [m["bias_floor_by_n"][k] for k in ("10", "25", "50")]
    check("R4.3", "null_calibration", "strictly decreasing with N (10 > 25 > 50)",
          vals[0] > vals[1] > vals[2], f"{[round(v,4) for v in vals]}")
    m = M("R4.4")
    check("R4.4", "confound_control", "bipolar < 0.10 & monopolar > 0.50",
          m["bipolar_mean_coherence"] < 0.10 and m["raw_mean_coherence"] > 0.50,
          f"mono={m['raw_mean_coherence']:.3f}, bip={m['bipolar_mean_coherence']:.3f}")
    m = M("R4.5")
    check("R4.5", "recovery_oracle", "order==2 & X->Y > 10 * Y->X",
          m["selected_order"] == 2 and m["x_to_y"] > 10.0 * max(m["y_to_x"], 1e-12),
          f"X->Y={m['x_to_y']:.3f}, Y->X={m['y_to_x']:.4f}, p={m['selected_order']}")
    m = M("R4.6")
    check("R4.6", "confound_control", "cond < 0.01 & uncond > 0.20",
          m["cond_x_to_y"] < 0.01 and m["uncond_x_to_y"] > 0.20,
          f"uncond={m['uncond_x_to_y']:.3f}, cond={m['cond_x_to_y']:.2e}")
    m = M("R4.7")
    check("R4.7", "recovery_oracle", "X->Y > 10 * Y->X",
          m["np_x_to_y"] > 10.0 * max(m["np_y_to_x"], 1e-12),
          f"X->Y={m['np_x_to_y']:.3f}, Y->X={m['np_y_to_x']:.4f}")
    m = M("R4.8")
    check("R4.8", "confound_control", "true_confirmed==True & mix_confirmed==False",
          m["true_confirmed"] is True and m["mix_confirmed"] is False,
          f"true={m['true_confirmed']}, mix={m['mix_confirmed']}")
    m = M("R4.9")
    check("R4.9", "exact_identity", "|PSI(X,Y) + PSI(Y,X)| < 1e-12",
          abs(m["psi_x_leads_y"] + m["psi_y_leads_x"]) < 1e-12,
          f"PSI={m['psi_x_leads_y']:+.4f} / {m['psi_y_leads_x']:+.4f}")
    m = M("R4.10")
    check("R4.10", "confound_control", "TE > 0.10 bits & linear GC < 0.02",
          m["te_x_to_y_bits"] > 0.10 and m["linear_granger_x_to_y"] < 0.02,
          f"TE={m['te_x_to_y_bits']:.3f}, GC={m['linear_granger_x_to_y']:.4f}")

    # --- Family 5: Spiking, Pop. & RF ---
    m = M("R5.1")
    check("R5.1", "confound_control", "causal == 0 & acausal > 1.0 Hz",
          m["causal_pre_onset_max"] == 0.0 and m["acausal_pre_onset_max"] > 1.0,
          f"causal={m['causal_pre_onset_max']:.1f}, acausal={m['acausal_pre_onset_max']:.2f} Hz")
    m = M("R5.2")
    check("R5.2", "recovery_oracle", "FF_post < 1.0 < FF_pre",
          m["ff_post_median"] < 1.0 < m["ff_pre_median"],
          f"pre={m['ff_pre_median']:.2f}, post={m['ff_post_median']:.2f}")
    m = M("R5.3")
    check("R5.3", "confound_control", "high_rate_rsc > low_rate_rsc + 0.10",
          m["high_rate_rsc"] > m["low_rate_rsc"] + 0.10,
          f"low={m['low_rate_rsc']:.3f}, high={m['high_rate_rsc']:.3f}")
    m = M("R5.4")
    check("R5.4", "recovery_oracle", "reg < 0.50, 0.80 <= poi <= 1.20, bur > 1.50",
          m["cv_regular"] < 0.50 and 0.80 <= m["cv_poisson"] <= 1.20 and m["cv_bursty"] > 1.50,
          f"reg={m['cv_regular']:.2f}, poi={m['cv_poisson']:.2f}, bur={m['cv_bursty']:.2f}")
    # R5.5: DO NOT weaken! Pre-specified +/-25% relative error around planted truth 9.1%.
    m = M("R5.5")
    pf = m["planted_frac"]
    pe = m["planted_est"]
    rel_err = abs(pe - pf) / pf
    check("R5.5", "recovery_oracle", "clean <= 1.0% & |est - true|/true <= 25% ([6.8%, 11.4%])",
          m["clean_est"] <= 0.01 and rel_err <= 0.25,
          f"clean={m['clean_est']*100:.1f}%, planted={pf*100:.1f}%, est={pe*100:.1f}% (rel err +{rel_err*100:.1f}%)",
          note="Honest FAIL on single seed 8505; tolerance not loosened post hoc.")
    m = M("R5.6")
    check("R5.6", "exact_identity", "|CKA - 1| < 1e-12 & |dCor - 1| < 1e-12",
          abs(m["cka_rotated"] - 1.0) < 1e-12 and abs(m["dcor_rotated"] - 1.0) < 1e-12,
          f"CKA={m['cka_rotated']:.15f}, dCor={m['dcor_rotated']:.15f}")
    m = M("R5.7")
    se = (0.25 / m["n_samples"]) ** 0.5
    check("R5.7", "null_calibration", "acc within 0.50 +/- 2*SE ([0.388, 0.612])",
          abs(m["nested_cv_accuracy"] - 0.50) <= 2.0 * se,
          f"acc={m['nested_cv_accuracy']:.3f} (n={m['n_samples']})")
    m = M("R5.8")
    check("R5.8", "receipt_linked", "R^2 > 0.95, p_planted < 0.05, p_null > 0.05",
          m["r2"] > 0.95 and m["p_planted"] < 0.05 and m["p_null"] > 0.05,
          f"R2={m['r2']:.3f}, p_pl={m['p_planted']:.4f}, p_null={m['p_null']:.3f}")
    m = M("R5.9")
    check("R5.9", "recovery_oracle", "R^2 > 0.95, center err < 0.2 deg, p < 0.05",
          m["r2"] > 0.95 and m["center_err_deg"] < 0.2 and m["p_value"] < 0.05,
          f"err={m['center_err_deg']:.3f} deg, R2={m['r2']:.3f}, p={m['p_value']:.3f}")
    m = M("R5.10")
    check("R5.10", "public_boundary", "grating sig > subsample25 med > blank sig",
          m["grating_sig"] > m["subsample25_med"] > m["blank_sig"],
          f"grat={m['grating_sig']}, sub25={m['subsample25_med']:.0f}, blank={m['blank_sig']}")

    # --- Family 6: Stats, QC & Contracts ---
    m = M("R6.1")
    check("R6.1", "null_calibration", "95% CP CI covers nominal 0.05 (n=60)",
          m["ci95_lo"] <= 0.05 <= m["ci95_hi"],
          f"FWER={m['empirical_fwer']:.3f} [{m['ci95_lo']:.3f}, {m['ci95_hi']:.3f}]")
    m = M("R6.2")
    check("R6.2", "exact_identity", "BH tp==10, fp==0 & q_BY >= q_BH - 1e-12",
          m["bh_tp"] == 10 and m["bh_fp"] == 0 and m["all_by_ge_bh"] is True,
          f"BH={m['bh_tp']}/10 (fp={m['bh_fp']}), BY={m['by_tp']}/10")
    m = M("R6.3")
    check("R6.3", "exact_identity", "abs_diff < 1e-12 vs exact 2/1024",
          m["abs_diff"] < 1e-12, f"p={m['p_observed']:.6f}, diff={m['abs_diff']:.1e}")
    m = M("R6.4")
    check("R6.4", "null_calibration", "FPR <= 0.05 or 95% CP CI covers 0.05 (n=200)",
          m["empirical_fpr"] <= 0.05 or (m["ci95_lo"] <= 0.05 <= m["ci95_hi"]),
          f"FPR={m['empirical_fpr']:.3f} [{m['ci95_lo']:.3f}, {m['ci95_hi']:.3f}]")
    m = M("R6.5")
    check("R6.5", "null_calibration", "Clopper-Pearson coverage >= 0.95 for all p",
          all(v >= 0.95 for v in m["cp_coverage"].values()),
          f"CP={[round(v*100,1) for v in m['cp_coverage'].values()]}%, Wald={[round(v*100,1) for v in m['wald_coverage'].values()]}%")
    m = M("R6.6")
    check("R6.6", "recovery_oracle", "detected_bad_channels == [5]",
          m["detected_bad_channels"] == [5], f"flagged={m['detected_bad_channels']}")
    m = M("R6.7")
    check("R6.7", "exact_identity", "cross-class raises ValueError & masked ch3 is NaN",
          m["cross_class_raised_value_error"] is True and m["masked_csd_ch3_is_nan"] is True,
          "ValueError=True, NaN_mask=True")
    m = M("R6.8")
    check("R6.8", "exact_identity", "dB refused, devour verified, round-trip err == 0.0 V",
          m["negative_power_refused"] is True and m["devour_verified"] is True and m["roundtrip_max_abs_err_V"] == 0.0,
          f"refused=True, err={m['roundtrip_max_abs_err_V']:.1e} V")
    m = M("R6.9")
    check("R6.9", "exact_identity", "identical seed diff == 0.0",
          m["abs_diff_identical_seed"] == 0.0, f"diff={m['abs_diff_identical_seed']:.1e}")
    m = M("R6.10")
    check("R6.10", "failure_boundary", "reports frozen 378-trial inconclusive contrast (p_Holm==1.0)",
          m["exp1_trials"] == 162 and m["exp2_trials"] == 216 and m["p_holm"] == 1.0,
          f"n=378, C2-C0={m['pooled_c2_minus_c0_pp']:+.1f} pp, p_Holm={m['p_holm']:.3f}")
    return items


def main() -> int:
    data = json.loads(IN_JSON.read_text(encoding="utf-8"))
    by_id = {r["id"]: r for fl in data["families"].values() for r in fl}
    items = evaluate_all(by_id)
    assert len(items) == 60, len(items)
    n_pass = sum(1 for r in items if r["status"] == "PASS")
    failed = [r["id"] for r in items if r["status"] != "PASS"]
    diag_hill = _hill_multiseed_diagnostic(n_seeds=50)

    payload = {
        "schema": "jnwb.p8_4.compendium_criteria_audit.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": data["jnwb_version"],
        "n_total": len(items),
        "n_pass": n_pass,
        "n_fail": len(failed),
        "failed_ids": failed,
        "note": "Criteria derive from first-principles numerical identities, theoretical bounds, or primary-paper directional expectations; R5.5 tolerance (+/-25% rel. error) was NOT loosened to accommodate single-seed overshoot.",
        "hill_multiseed_diagnostic_r50": diag_hill,
        "items": items,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Audited {len(items)} items: {n_pass} PASS, {len(failed)} FAIL ({failed})")
    print(f"Hill R=50 diagnostic: median planted={diag_hill['planted_median']*100:.2f}% (true {diag_hill['planted_true']*100:.2f}%), within 25%: {diag_hill['frac_within_25pct']*100:.0f}%")
    print(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
