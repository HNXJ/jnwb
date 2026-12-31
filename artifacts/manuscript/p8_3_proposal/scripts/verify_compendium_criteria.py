#!/usr/bin/env python3
"""Evaluate all 60 compendium items (R1.1-R6.10) into four mutually exclusive
evidence classes and explicit live (jnwb==0.3.6) vs frozen (0.3.0-0.3.3) provenance:

  - impl_verif   (34: 29 live, 5 frozen): deterministic identities, positive oracles, contract guards
                                          -> 33 PASS, 1 FAIL (R5.5: benchmark spec mismatch; impl exact)
  - failure_mode (10:  4 live, 6 frozen): expected artifact/confound/failure-boundary reproductions
                                          -> 10 REPRODUCED
  - stat_qual    (11:  7 live, 4 frozen): Monte Carlo / finite-sample inferential calibration
                                          -> 10 PASS, 1 PARTIAL (R2.1: Ap.(phase) d=0.2 is 0.13 < 0.21)
  - desc_repro   ( 5:  0 live, 5 frozen): public DANDI observations & inconclusive agent benchmark
                                          -> 4 OBSERVED, 1 INCONCLUSIVE (R6.10)

Criteria are first-principles numeric/statistical checks encoded post-p8.0 (never retuned).
Reads v036_40live_verification.json, p7_0_experiments.json, and r55_hill_diagnosis_v036.json.
Writes p8_3_proposal/results/compendium_criteria_audit_v036.json.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
IN_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/v036_40live_verification.json"
P7_JSON = REPO / "artifacts/manuscript/results/p7_0_experiments.json"
R55_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/r55_hill_diagnosis_v036.json"
LAM_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/laminar_composite_null_audit_v036.json"
SQ_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/stat_qual_powered_v036.json"
OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/compendium_criteria_audit_v036.json"

IMPL_VERIF_IDS = {
    "R1.1", "R1.2", "R1.3", "R1.4", "R1.5", "R1.9", "R1.10",
    "R2.8",
    "R3.1", "R3.2", "R3.3", "R3.9",
    "R4.1", "R4.2", "R4.4", "R4.5", "R4.6", "R4.7", "R4.8", "R4.9", "R4.10",
    "R5.1", "R5.2", "R5.4", "R5.5", "R5.6", "R5.8", "R5.9",
    "R6.2", "R6.3", "R6.6", "R6.7", "R6.8", "R6.9",
}
FAILURE_MODE_IDS = {
    "R1.6",
    "R2.3", "R2.4", "R2.5", "R2.6", "R2.7",
    "R3.4", "R3.5", "R3.6",
    "R5.3",
}
STAT_QUAL_IDS = {
    "R1.8",
    "R2.1", "R2.2",
    "R3.7", "R3.8", "R3.10",
    "R4.3",
    "R5.7",
    "R6.1", "R6.4", "R6.5",
}
DESC_REPRO_IDS = {
    "R1.7", "R2.9", "R2.10", "R5.10", "R6.10",
}

assert len(IMPL_VERIF_IDS) == 34
assert len(FAILURE_MODE_IDS) == 10
assert len(STAT_QUAL_IDS) == 11
assert len(DESC_REPRO_IDS) == 5
assert len(IMPL_VERIF_IDS | FAILURE_MODE_IDS | STAT_QUAL_IDS | DESC_REPRO_IDS) == 60


def _evidence_class(rid: str) -> str:
    if rid in IMPL_VERIF_IDS:
        return "impl_verif"
    if rid in FAILURE_MODE_IDS:
        return "failure_mode"
    if rid in STAT_QUAL_IDS:
        return "stat_qual"
    if rid in DESC_REPRO_IDS:
        return "desc_repro"
    raise KeyError(f"Unclassified compendium ID: {rid}")


def _run_provenance(source_receipt: str) -> str:
    if "live jnwb==0.3.6" in source_receipt and "p7_0_experiments.json" in source_receipt:
        return "mixed_froz_live_v036"
    return "live_v036" if "live jnwb==0.3.6" in source_receipt else "frozen_v030_033"


def evaluate_all(by_id: dict[str, dict], p7: dict, lam: dict, sq: dict) -> list[dict]:
    items: list[dict] = []

    def check(rid: str, criterion: str, status: str, observed: str, note: str = "", source_receipt: str | None = None) -> None:
        eclass = _evidence_class(rid)
        eff_receipt = source_receipt if source_receipt is not None else by_id[rid]["source_receipt"]
        rprov = _run_provenance(eff_receipt)
        rec = {
            "id": rid,
            "title": by_id[rid]["title"],
            "evidence_class": eclass,
            "run_provenance": rprov,
            "criterion_text": criterion,
            "observed_text": observed,
            "status": status,
            "source_receipt": eff_receipt,
        }
        if note:
            rec["note"] = note
        items.append(rec)

    def M(rid: str) -> dict:
        return by_id[rid]["metrics"]

    # Extract exact Ap.(phase) rates for R2.1 & R2.4, plus Euc-0.25 Wilcoxon CI for R3.7
    pp_by_d = {r["depth_frac"]: r for r in p7["exp_b_laminar_paired"]["paired_planted_rows"]}
    ap_phase_pm2c = [float(pp_by_d[d]["ap_phase"]["uncond_pm2c_rate"]) for d in (0.2, 0.5, 0.8)]
    pn_by_f = {r["family"]: r for r in p7["exp_b_laminar_paired"]["paired_null_rows"]}
    ap_phase_gam_bet = [float(pn_by_f[f]["ap_phase"]["fpr"]) for f in ("gamma_only_ramp", "beta_only_ramp")]
    c25_wilc = p7["exp_a_pac_montecarlo"]["two_condition_stress_test"]["caliper_sweep"][0]["type1_error_matched_wilcoxon"]
    lam_ar1 = next(r for r in lam["null_rows"] if r["family"] == "true_td_ar1_welch")
    r61_pw = sq["R6_1_cluster_fwer"]
    r57_pw = sq["R5_7_nested_cv_null"]

    # --- Family 1: Spectral & Aperiodic ---
    m = M("R1.1")
    check("R1.1", "med rel err < 5%", "PASS" if m["median_rel_err"] < 0.05 else "FAIL",
          f"med={m['median_rel_err']*100:.2f}%, p95={m['p95_rel_err']*100:.2f}%")
    m = M("R1.2")
    check("R1.2", "max rel diff < 1e-12 & df == 0",
          "PASS" if (m["max_rel_diff"] < 1e-12 and m["df_hz"] == 0.0) else "FAIL",
          f"max_rel_diff={m['max_rel_diff']:.2e}, df={m['df_hz']}")
    m = M("R1.3")
    check("R1.3", "var reduction >= 3.0x (6 tapers)",
          "PASS" if m["median_var_reduction_factor"] >= 3.0 else "FAIL",
          f"factor={m['median_var_reduction_factor']:.2f}x")
    m = M("R1.4")
    check("R1.4", "|L2 - 1| < 1e-12 & |peak - 25| < 0.5 Hz",
          "PASS" if (abs(m["unit_energy_l2"] - 1.0) < 1e-12 and abs(m["recovered_peak_hz"] - m["true_freq_hz"]) < 0.5) else "FAIL",
          f"L2={m['unit_energy_l2']:.16f}, peak={m['recovered_peak_hz']} Hz")
    m = M("R1.5")
    check("R1.5", "max |err| < 1e-6", "PASS" if m["max_abs_err"] < 1e-6 else "FAIL",
          f"max_abs_err={m['max_abs_err']:.2e}")
    m = M("R1.6")
    check("R1.6", "knee |err| < 0.05 & fixed bias > 0.10",
          "REPRODUCED" if (abs(m["knee_mode_exp"] - m["true_exponent"]) < 0.05 and abs(m["fixed_mode_exp"] - m["true_exponent"]) > 0.10) else "FAIL",
          f"knee={m['knee_mode_exp']:.3f}, fixed={m['fixed_mode_exp']:.3f} (true {m['true_exponent']:.1f})")
    m = M("R1.7")
    check("R1.7", "D_arith > D_geom (Jensen) & sign differs vs D_rom",
          "OBSERVED" if (m["d_arith"] > m["d_geom"] and (m["d_arith"] > 0 > m["d_rom"])) else "FAIL",
          f"arith={m['d_arith']:+.3f}, rom={m['d_rom']:+.3f}, geom={m['d_geom']:+.3f} dB")
    m = M("R1.8")
    check("R1.8", "|D_rom|,|D_geom| < 0.05 dB & |D_arith - 1.2494| < 0.10 dB",
          "PASS" if (abs(m["mean_d_rom_db"]) < 0.05 and abs(m["mean_d_geom_db"]) < 0.05 and abs(m["mean_d_arith_db"] - m["theoretical_jensen_db"]) < 0.10) else "FAIL",
          f"rom={m['mean_d_rom_db']:+.4f}, geom={m['mean_d_geom_db']:+.4f}, arith={m['mean_d_arith_db']:+.3f} (theo +{m['theoretical_jensen_db']:.3f})")
    m = M("R1.9")
    check("R1.9", "causal == 0 & zero-phase > 0.05",
          "PASS" if (m["causal_pre_onset_max"] == 0.0 and m["zero_phase_pre_onset_max"] > 0.05) else "FAIL",
          f"causal={m['causal_pre_onset_max']:.1e}, zero_phase={m['zero_phase_pre_onset_max']:.4f}")
    m = M("R1.10")
    check("R1.10", "60/120 Hz < -20 dB & |20 Hz| < 0.1 dB",
          "PASS" if (m["atten_60hz_db"] < -20.0 and m["atten_120hz_db"] < -20.0 and abs(m["signal_20hz_change_db"]) < 0.1) else "FAIL",
          f"60Hz={m['atten_60hz_db']:.1f}, 120Hz={m['atten_120hz_db']:.1f}, 20Hz={m['signal_20hz_change_db']:+.3f} dB")

    # --- Family 2: Laminar & CSD ---
    m = M("R2.1")
    all_above = all(v > 0.21 for v in m["vflip2_pm2c_d02_d05_d08"]) and all(v > 0.21 for v in m["ap_perm_pm2c_d02_d05_d08"]) and all(v > 0.21 for v in ap_phase_pm2c)
    check("R2.1", "all +/-2c rates > 0.21 chance incl. Ap(phase) (n=100/depth)",
          "PASS" if all_above else "PARTIAL",
          f"vFLIP2={m['vflip2_pm2c_d02_d05_d08']}, Ap(perm)={m['ap_perm_pm2c_d02_d05_d08']}, Ap(phase)={ap_phase_pm2c}",
          note="PARTIAL: recommended Ap.(phase) at depth 0.2 (0.13) falls below 0.21 uniform chance.")
    m = M("R2.2")
    ar1_fprs = {k: lam_ar1["fpr"][k]["rate"] for k in ("vflip2", "vflip_gi", "ap_perm", "ap_phase")}
    check("R2.2", "FPR <= 0.05 on power-law white (n=100) & true td-AR(1) Welch (n=200)",
          "PASS" if (m["white_noise_fpr_all4"] <= 0.05 and all(v <= 0.05 for v in ar1_fprs.values())) else "FAIL",
          f"white={m['white_noise_fpr_all4']:.2f}, tdAR1: v2={ar1_fprs['vflip2']:.3f}, GI/perm/ph={ar1_fprs['vflip_gi']:.2f}",
          source_receipt="p7_0_experiments.json; laminar_composite_null_audit_v036.json (live jnwb==0.3.6)")
    m = M("R2.3")
    check("R2.3", "vFLIP-GI FPR > 0.50 (failure mode) & Ap-GI <= 0.05",
          "REPRODUCED" if (m["vflip_gi_fpr"] > 0.50 and m["ap_perm_fpr"] <= 0.05 and m["ap_phase_fpr"] <= 0.05) else "FAIL",
          f"GI={m['vflip_gi_fpr']:.2f}, Ap(perm)={m['ap_perm_fpr']:.2f}, Ap(phase)={m['ap_phase_fpr']:.2f}")
    m = M("R2.4")
    check("R2.4", "Ap-GI (perm & phase) <= 0.05 on single-band ramps & vFLIP-GI > 0.50",
          "REPRODUCED" if (all(x <= 0.05 for x in m["ap_perm_gam_bet"]) and all(x <= 0.05 for x in ap_phase_gam_bet) and all(x > 0.50 for x in m["vflip_gi_gam_bet"])) else "FAIL",
          f"GI={m['vflip_gi_gam_bet']}, vFLIP2={m['vflip2_gam_bet']}, perm={m['ap_perm_gam_bet']}, phase={ap_phase_gam_bet}")
    m = M("R2.5")
    check("R2.5", "perm FPR > 0.05 (documents failure) & phase FPR <= 0.05",
          "REPRODUCED" if (m["ap_perm_fpr"] > 0.05 and m["ap_phase_fpr"] <= 0.05) else "FAIL",
          f"vFLIP2={m['vflip2_fpr']:.2f}, perm={m['ap_perm_fpr']:.2f}, phase={m['ap_phase_fpr']:.2f}")
    m = M("R2.6")
    check("R2.6", "Ap-GI gain diff < 1e-9 & vFLIP2 +/-2c drops > 0.50",
          "REPRODUCED" if (m["max_inv_diff"] < 1e-9 and (m["vflip2_pm2c"][0] - m["vflip2_pm2c"][-1]) > 0.50) else "FAIL",
          f"inv_diff={m['max_inv_diff']:.2e}, vFLIP2={m['vflip2_pm2c']}")
    m = M("R2.7")
    check("R2.7", "exact 126 multisets/probe & 95% CI undercoverage (< 0.90 vs z0)",
          "REPRODUCED" if (m["n_multisets"] == 126 and m["cov_true_z0"] < 0.90) else "FAIL",
          f"cov_pop={m['cov_pop_ref']:.3f}, cov_z0={m['cov_true_z0']:.3f} (n=200 probes, 126 ms/probe)")
    m = M("R2.8")
    check("R2.8", "contact == 7 & 3-pt stencil rel err < 1e-12",
          "PASS" if (m["recovered_sink_contact"] == 7 and m["rel_err_stencil"] < 1e-12) else "FAIL",
          f"ch={m['recovered_sink_contact']}, stencil={m['rel_err_stencil']:.1e}, cont={m['rel_err_continuous']*100:.1f}%")
    m = M("R2.9")
    check("R2.9", "smoothing shifts sink contact (ch 7 -> ch 2)",
          "OBSERVED" if (m["sigma_0_contact"] != m["sigma_0625_contact"]) else "FAIL",
          f"sig0=ch{m['sigma_0_contact']} (z={m['sigma_0_z']:.2f}), sig0.625=ch{m['sigma_0625_contact']} (z={m['sigma_0625_z']:.2f})")
    m = M("R2.10")
    check("R2.10", "reproduces differential abstention on partial-depth LFP",
          "OBSERVED" if (m["vflip_gi_accepted"] is True and not m["vflip2_accepted"] and not m["ap_perm_accepted"] and not m["ap_phase_accepted"]) else "FAIL",
          f"GI={m['vflip_gi_accepted']}(ch{m['vflip_gi_ch']}), vFLIP2/perm/phase abstain")

    # --- Family 3: PAC & Phase ---
    m = M("R3.1")
    check("R3.1", "MI/HR strictly increase & PLV saturates (>0.99 at chi=0.85)",
          "PASS" if (m["mi_null_to_max"][1] > m["mi_null_to_max"][0] and m["hr_null_to_max"][1] > m["hr_null_to_max"][0] and m["plv_at_chi085"] > 0.99) else "FAIL",
          f"MI={m['mi_null_to_max']}, HR={m['hr_null_to_max']}, PLV@0.85={m['plv_at_chi085']:.4f}")
    m = M("R3.2")
    check("R3.2", "bimodal MI > 0.01 & normalized MVL < 0.02",
          "PASS" if (m["bimodal_mi"] > 0.01 and m["bimodal_mvl_norm"] < 0.02) else "FAIL",
          f"MI={m['bimodal_mi']:.4f}, MVL={m['bimodal_mvl_norm']:.4f}")
    m = M("R3.3")
    check("R3.3", "nonuniform phase MVL > 0.20 & MI < 0.005",
          "PASS" if (m["independent_mvl_norm"] > 0.20 and m["independent_mi"] < 0.005) else "FAIL",
          f"MVL={m['independent_mvl_norm']:.3f}, MI={m['independent_mi']:.2e}")
    m = M("R3.4")
    check("R3.4", "sawtooth harmonic triggers false PAC (p < 0.05)",
          "REPRODUCED" if m["sawtooth_p"] < 0.05 else "FAIL",
          f"MI={m['sawtooth_mi']:.4f}, p={m['sawtooth_p']:.4f}")
    m = M("R3.5")
    check("R3.5", "evoked transient triggers false PAC (p < 0.05)",
          "REPRODUCED" if m["evoked_p"] < 0.05 else "FAIL",
          f"MI={m['evoked_mi']:.4f}, p={m['evoked_p']:.4f}")
    m = M("R3.6")
    check("R3.6", "gamma-amp MI ratio median > 2.0 (Prop. 1 inflation)",
          "REPRODUCED" if m["gamma_ratio_median"] > 2.0 else "FAIL",
          f"ratio={m['gamma_ratio_median']:.2f}x")
    m = M("R3.7")
    w_lo, w_hi = c25_wilc["ci95"]
    r37_ok = (
        m["unm_mw_fpr"] > 0.50
        and m["z_mw_fpr"] > 0.50
        and m["euc025_mw_fpr"] <= 0.05
        and m["ols_logmi_fpr"] <= 0.05
        and (w_lo <= 0.05 <= w_hi)
    )
    check("R3.7", "unm/z FPR > 0.50; Euc-0.25 MW & OLS <= 0.05; Euc-0.25 W 95% CI covers 0.05",
          "PASS" if r37_ok else "FAIL",
          f"unm={m['unm_mw_fpr']:.2f}, z={m['z_mw_fpr']:.2f}, cheb={m['cheb05_mw_fpr']:.2f}/{m['cheb05_wilc_fpr']:.2f}, euc25 MW={m['euc025_mw_fpr']:.2f}, W={c25_wilc['rate']:.2f} [{w_lo:.2f},{w_hi:.2f}], ols={m['ols_logmi_fpr']:.2f}")
    m = M("R3.8")
    check("R3.8", "all aligned/opposing dChi=0.10 power > 0.50",
          "PASS" if (all(v > 0.50 for v in m["aligned_010_cal25_cal50_ols"]) and all(v > 0.50 for v in m["opposing_010_cal25_cal50_ols"])) else "FAIL",
          f"aligned={m['aligned_010_cal25_cal50_ols']}, opposing={m['opposing_010_cal25_cal50_ols']}")
    m = M("R3.9")
    check("R3.9", "peak == [1,1] & q_FDR < 0.05",
          "PASS" if (m["peak_cell"] == m["target_cell"] and m["peak_q_fdr"] < 0.05) else "FAIL",
          f"peak={m['peak_cell']}, MI={m['peak_mi']:.4f}, q={m['peak_q_fdr']:.4f}")
    m = M("R3.10")
    check("R3.10", "|PPC| < 0.02 & PLV strictly decreases with N",
          "PASS" if (all(abs(x) < 0.02 for x in m["ppc_null_mean"]) and all(a > b for a, b in zip(m["plv_null_mean"], m["plv_null_mean"][1:]))) else "FAIL",
          f"PPC={[round(x,4) for x in m['ppc_null_mean']]}, PLV={[round(x,3) for x in m['plv_null_mean']]}")

    # --- Family 4: Connectivity ---
    m = M("R4.1")
    check("R4.1", "|Im(Coh)| < 0.10 & std Coh > 0.80",
          "PASS" if (m["abs_imag_coherency"] < 0.10 and m["std_coherence_mean"] > 0.80) else "FAIL",
          f"Coh={m['std_coherence_mean']:.3f}, |Im|={m['abs_imag_coherency']:.4f}")
    m = M("R4.2")
    check("R4.2", "wPLI lagged > 0.50 & zero-lag < 0.20",
          "PASS" if (m["wpli_lagged"] > 0.50 and m["wpli_zero_lag"] < 0.20) else "FAIL",
          f"lag={m['wpli_lagged']:.3f}, 0-lag={m['wpli_zero_lag']:.3f}")
    m = M("R4.3")
    vals = [m["bias_floor_by_n"][k] for k in ("10", "25", "50")]
    check("R4.3", "strictly decreasing with N (10 > 25 > 50)",
          "PASS" if (vals[0] > vals[1] > vals[2]) else "FAIL",
          f"{[round(v,4) for v in vals]}")
    m = M("R4.4")
    check("R4.4", "bipolar < 0.10 & monopolar > 0.50",
          "PASS" if (m["bipolar_mean_coherence"] < 0.10 and m["raw_mean_coherence"] > 0.50) else "FAIL",
          f"mono={m['raw_mean_coherence']:.3f}, bip={m['bipolar_mean_coherence']:.3f}")
    m = M("R4.5")
    check("R4.5", "order==2 & X->Y > 10 * Y->X",
          "PASS" if (m["selected_order"] == 2 and m["x_to_y"] > 10.0 * max(m["y_to_x"], 1e-12)) else "FAIL",
          f"X->Y={m['x_to_y']:.3f}, Y->X={m['y_to_x']:.4f}, p={m['selected_order']}")
    m = M("R4.6")
    check("R4.6", "cond < 0.01 & uncond > 0.20",
          "PASS" if (m["cond_x_to_y"] < 0.01 and m["uncond_x_to_y"] > 0.20) else "FAIL",
          f"uncond={m['uncond_x_to_y']:.3f}, cond={m['cond_x_to_y']:.2e}")
    m = M("R4.7")
    check("R4.7", "X->Y > 10 * Y->X",
          "PASS" if (m["np_x_to_y"] > 10.0 * max(m["np_y_to_x"], 1e-12)) else "FAIL",
          f"X->Y={m['np_x_to_y']:.3f}, Y->X={m['np_y_to_x']:.4f}")
    m = M("R4.8")
    check("R4.8", "true_confirmed==True & mix_confirmed==False",
          "PASS" if (m["true_confirmed"] is True and m["mix_confirmed"] is False) else "FAIL",
          f"true={m['true_confirmed']}, mix={m['mix_confirmed']}")
    m = M("R4.9")
    check("R4.9", "|PSI(X,Y) + PSI(Y,X)| < 1e-12",
          "PASS" if abs(m["psi_x_leads_y"] + m["psi_y_leads_x"]) < 1e-12 else "FAIL",
          f"PSI={m['psi_x_leads_y']:+.4f} / {m['psi_y_leads_x']:+.4f}")
    m = M("R4.10")
    check("R4.10", "TE > 0.10 bits & linear GC < 0.02",
          "PASS" if (m["te_x_to_y_bits"] > 0.10 and m["linear_granger_x_to_y"] < 0.02) else "FAIL",
          f"TE={m['te_x_to_y_bits']:.3f}, GC={m['linear_granger_x_to_y']:.4f}")

    # --- Family 5: Spiking, Pop. & RF ---
    m = M("R5.1")
    check("R5.1", "causal == 0 & acausal > 1.0 Hz",
          "PASS" if (m["causal_pre_onset_max"] == 0.0 and m["acausal_pre_onset_max"] > 1.0) else "FAIL",
          f"causal={m['causal_pre_onset_max']:.1f}, acausal={m['acausal_pre_onset_max']:.2f} Hz")
    m = M("R5.2")
    check("R5.2", "FF_post < 1.0 < FF_pre",
          "PASS" if (m["ff_post_median"] < 1.0 < m["ff_pre_median"]) else "FAIL",
          f"pre={m['ff_pre_median']:.2f}, post={m['ff_post_median']:.2f}")
    m = M("R5.3")
    check("R5.3", "high_rate_rsc > low_rate_rsc + 0.10",
          "REPRODUCED" if (m["high_rate_rsc"] > m["low_rate_rsc"] + 0.10) else "FAIL",
          f"low={m['low_rate_rsc']:.3f}, high={m['high_rate_rsc']:.3f}")
    m = M("R5.4")
    check("R5.4", "reg < 0.50, 0.80 <= poi <= 1.20, bur > 1.50",
          "PASS" if (m["cv_regular"] < 0.50 and 0.80 <= m["cv_poisson"] <= 1.20 and m["cv_bursty"] > 1.50) else "FAIL",
          f"reg={m['cv_regular']:.2f}, poi={m['cv_poisson']:.2f}, bur={m['cv_bursty']:.2f}")
    # R5.5: RETAIN FAIL verbatim; tolerance NOT loosened. Root cause diagnosed in r55_hill_diagnosis_v036.json.
    m = M("R5.5")
    pf, pe = m["planted_frac"], m["planted_est"]
    rel_err = abs(pe - pf) / pf
    check("R5.5", "clean <= 1.0% & |est - true|/true <= 25% ([6.8%, 11.4%])",
          "PASS" if (m["clean_est"] <= 0.01 and rel_err <= 0.25) else "FAIL",
          f"clean={m['clean_est']*100:.1f}%, planted={pf*100:.1f}%, est={pe*100:.1f}% (+{rel_err*100:.1f}%)",
          note="Frozen R5.5 FAIL retained; jnwb impl exact (0.00e+00 err on Hill oracle). Benchmark passed censored_ms=0.5 on uncensored uniform-Poisson spikes (r55_hill_diagnosis_v036.json).")
    m = M("R5.6")
    check("R5.6", "|CKA - 1| < 1e-12 & |dCor - 1| < 1e-12",
          "PASS" if (abs(m["cka_rotated"] - 1.0) < 1e-12 and abs(m["dcor_rotated"] - 1.0) < 1e-12) else "FAIL",
          f"CKA={m['cka_rotated']:.15f}, dCor={m['dcor_rotated']:.15f}")
    check("R5.7", "|mean - 0.50| <= 2*SE & 95% CI width <= 0.03 (R=100 powered)",
          "PASS" if r57_pw["passed"] else "FAIL",
          f"mean={r57_pw['mean_accuracy']:.4f} [{r57_pw['ci95_lo']:.4f}, {r57_pw['ci95_hi']:.4f}] (R=100)",
          source_receipt="stat_qual_powered_v036.json (live jnwb==0.3.6)")
    m = M("R5.8")
    check("R5.8", "R^2 > 0.95, p_planted < 0.05, p_null > 0.05",
          "PASS" if (m["r2"] > 0.95 and m["p_planted"] < 0.05 and m["p_null"] > 0.05) else "FAIL",
          f"R2={m['r2']:.3f}, p_pl={m['p_planted']:.4f}, p_null={m['p_null']:.3f}")
    m = M("R5.9")
    check("R5.9", "R^2 > 0.95, center err < 0.2 deg, p < 0.05",
          "PASS" if (m["r2"] > 0.95 and m["center_err_deg"] < 0.2 and m["p_value"] < 0.05) else "FAIL",
          f"err={m['center_err_deg']:.3f} deg, R2={m['r2']:.3f}, p={m['p_value']:.3f}")
    m = M("R5.10")
    check("R5.10", "grating sig > subsample25 med > blank sig",
          "OBSERVED" if (m["grating_sig"] > m["subsample25_med"] > m["blank_sig"]) else "FAIL",
          f"grat={m['grating_sig']}, sub25={m['subsample25_med']:.0f}, blank={m['blank_sig']}")

    # --- Family 6: Stats, QC & Contracts ---
    check("R6.1", "95% CP CI covers 0.05 & ci95_hi <= 0.09 (n=400 powered)",
          "PASS" if r61_pw["passed"] else "FAIL",
          f"FWER={r61_pw['empirical_fwer']:.4f} [{r61_pw['ci95_lo']:.4f}, {r61_pw['ci95_hi']:.4f}] (n=400)",
          source_receipt="stat_qual_powered_v036.json (live jnwb==0.3.6)")
    m = M("R6.2")
    check("R6.2", "BH tp==10, fp==0 & q_BY >= q_BH - 1e-12",
          "PASS" if (m["bh_tp"] == 10 and m["bh_fp"] == 0 and m["all_by_ge_bh"] is True) else "FAIL",
          f"BH={m['bh_tp']}/10 (fp={m['bh_fp']}), BY={m['by_tp']}/10")
    m = M("R6.3")
    check("R6.3", "abs_diff < 1e-12 vs exact 2/1024",
          "PASS" if m["abs_diff"] < 1e-12 else "FAIL",
          f"p={m['p_observed']:.6f}, diff={m['abs_diff']:.1e}")
    m = M("R6.4")
    check("R6.4", "FPR <= 0.05 or 95% CP CI covers 0.05 (n=200)",
          "PASS" if (m["empirical_fpr"] <= 0.05 or (m["ci95_lo"] <= 0.05 <= m["ci95_hi"])) else "FAIL",
          f"FPR={m['empirical_fpr']:.3f} [{m['ci95_lo']:.3f}, {m['ci95_hi']:.3f}]")
    m = M("R6.5")
    check("R6.5", "Clopper-Pearson coverage >= 0.95 for all p",
          "PASS" if all(v >= 0.95 for v in m["cp_coverage"].values()) else "FAIL",
          f"CP={[round(v*100,1) for v in m['cp_coverage'].values()]}%, Wald={[round(v*100,1) for v in m['wald_coverage'].values()]}%")
    m = M("R6.6")
    check("R6.6", "detected_bad_channels == [5]",
          "PASS" if m["detected_bad_channels"] == [5] else "FAIL",
          f"flagged={m['detected_bad_channels']}")
    m = M("R6.7")
    check("R6.7", "cross-class raises ValueError & masked ch3 is NaN",
          "PASS" if (m["cross_class_raised_value_error"] is True and m["masked_csd_ch3_is_nan"] is True) else "FAIL",
          "ValueError=True, NaN_mask=True")
    m = M("R6.8")
    check("R6.8", "dB refused, devour verified, round-trip err == 0.0 V",
          "PASS" if (m["negative_power_refused"] is True and m["devour_verified"] is True and m["roundtrip_max_abs_err_V"] == 0.0) else "FAIL",
          f"refused=True, err={m['roundtrip_max_abs_err_V']:.1e} V")
    m = M("R6.9")
    check("R6.9", "identical seed diff == 0.0",
          "PASS" if m["abs_diff_identical_seed"] == 0.0 else "FAIL",
          f"diff={m['abs_diff_identical_seed']:.1e}")
    m = M("R6.10")
    check("R6.10", "frozen 378-trial benchmark (descriptive, not PASS/FAIL)",
          "INCONCLUSIVE" if (m["exp1_trials"] == 162 and m["exp2_trials"] == 216 and m["p_holm"] == 1.0) else "FAIL",
          f"n=378, C2-C0={m['pooled_c2_minus_c0_pp']:+.1f} pp, p_Holm={m['p_holm']:.3f}")
    return items


def main() -> int:
    data = json.loads(IN_JSON.read_text(encoding="utf-8"))
    p7 = json.loads(P7_JSON.read_text(encoding="utf-8"))
    r55_diag = json.loads(R55_JSON.read_text(encoding="utf-8"))
    lam = json.loads(LAM_JSON.read_text(encoding="utf-8"))
    sq = json.loads(SQ_JSON.read_text(encoding="utf-8"))
    by_id = {r["id"]: r for fl in data["families"].values() for r in fl}
    items = evaluate_all(by_id, p7, lam, sq)
    assert len(items) == 60, len(items)

    # Exact mutually exclusive counts & live/frozen provenance assertions
    classes = ["impl_verif", "failure_mode", "stat_qual", "desc_repro"]
    class_summary: dict[str, dict] = {}
    for ec in classes:
        sub = [r for r in items if r["evidence_class"] == ec]
        n_live = sum(1 for r in sub if r["run_provenance"] == "live_v036")
        n_mixed = sum(1 for r in sub if r["run_provenance"] == "mixed_froz_live_v036")
        n_froz = sum(1 for r in sub if r["run_provenance"] == "frozen_v030_033")
        statuses: dict[str, int] = {}
        for r in sub:
            statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        class_summary[ec] = {
            "total": len(sub),
            "live_v036": n_live,
            "mixed_froz_live_v036": n_mixed,
            "frozen_v030_033": n_froz,
            "statuses": statuses,
            "non_pass_or_note_ids": [r["id"] for r in sub if r["status"] in ("FAIL", "PARTIAL", "INCONCLUSIVE")],
        }

    total_live = sum(v["live_v036"] for v in class_summary.values())
    total_mixed = sum(v["mixed_froz_live_v036"] for v in class_summary.values())
    total_froz = sum(v["frozen_v030_033"] for v in class_summary.values())
    assert sum(v["total"] for v in class_summary.values()) == 60
    assert class_summary["impl_verif"]["total"] == 34 and class_summary["impl_verif"]["live_v036"] == 29
    assert class_summary["failure_mode"]["total"] == 10 and class_summary["failure_mode"]["live_v036"] == 4
    assert class_summary["stat_qual"]["total"] == 11 and class_summary["stat_qual"]["live_v036"] == 7 and class_summary["stat_qual"]["mixed_froz_live_v036"] == 1
    assert class_summary["desc_repro"]["total"] == 5 and class_summary["desc_repro"]["live_v036"] == 0
    assert total_live == 40 and total_mixed == 1 and total_froz == 19

    payload = {
        "schema": "jnwb.p8_4.compendium_criteria_audit.v2",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": data["jnwb_version"],
        "n_total": len(items),
        "n_live_v036": total_live,
        "n_mixed_froz_live_v036": total_mixed,
        "n_frozen_v030_033": total_froz,
        "class_summary": class_summary,
        "note": (
            "Criteria are first-principles numeric/statistical checks encoded post-p8.0 (not preregistered). "
            "Items are partitioned into four mutually exclusive evidence classes; expected failure modes are "
            "labeled REPRODUCED (not PASS), R2.1 is PARTIAL (Ap.(phase) d=0.2 is 0.13 < 0.21 chance), "
            "R2.2 is mixed_froz_live_v036 (frozen white-noise + live v0.3.6 td-AR(1) Welch), "
            "R6.10 is INCONCLUSIVE, and frozen R5.5 remains FAIL (diagnosed benchmark censoring/contaminant mismatch)."
        ),
        "r55_hill_diagnosis_summary": {
            "source_json": "results/r55_hill_diagnosis_v036.json",
            "worked_example_abs_err": r55_diag["hill_worked_example_oracle"]["abs_err"],
            "ablation_r50_medians_pct": {
                k: round(v["est_median"] * 100.0, 2) for k, v in r55_diag["ablation_r50"].items()
            },
            "diagnosis": r55_diag["diagnosis"],
        },
        "items": items,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Audited {len(items)} items ({total_live} live v0.3.6 / {total_froz} frozen):")
    for ec, cs in class_summary.items():
        print(f"  {ec:13s}: total={cs['total']:2d} (live={cs['live_v036']:2d}, frozen={cs['frozen_v030_033']:2d}) {cs['statuses']}")
    print(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
