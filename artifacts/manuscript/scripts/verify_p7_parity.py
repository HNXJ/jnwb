#!/usr/bin/env python3
"""Automated 100% numeric parity check between p7_0_experiments.json, main.tex, and supplement.tex."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MS = REPO / "artifacts/manuscript"
JSON_PATH = MS / "results/p7_0_experiments.json"


def main() -> None:
    raw_bytes = JSON_PATH.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()
    data = json.loads(raw_bytes.decode("utf-8"))
    main_tex = (MS / "main.tex").read_text(encoding="utf-8")
    supp_tex = (MS / "supplement.tex").read_text(encoding="utf-8")
    supp_clean = supp_tex.replace("\\allowbreak ", "")

    checks = []

    def req(where: str, text: str, needle: str, label: str) -> None:
        ok = needle in text
        checks.append((ok, f"[{where}] {label}: expected {needle!r}"))

    def forbid(where: str, text: str, needle: str, label: str) -> None:
        ok = needle not in text
        checks.append((ok, f"[{where}] {label}: stale value {needle!r} still present"))

    # Exact SHA-256 in supplement Note S6
    req("supp", supp_clean, sha, "p7_0_experiments.json SHA-256")

    # Exp B paired nulls
    nulls = {r["family"]: r for r in data["exp_b_laminar_paired"]["paired_null_rows"]}
    req("main", main_tex, f"{nulls['gamma_only_ramp']['vflip2']['fpr']:.2f}", "vFLIP2 gamma_only_ramp")
    req("main", main_tex, f"{nulls['beta_only_ramp']['vflip2']['fpr']:.2f}", "vFLIP2 beta_only_ramp")
    req("main", main_tex, f"{nulls['smooth_random_profiles']['vflip2']['fpr']:.2f}", "vFLIP2 smooth_random")
    req("supp", supp_tex, f"{nulls['gamma_only_ramp']['vflip2']['fpr']:.2f}", "S13 vFLIP2 gamma_only_ramp")
    req("supp", supp_tex, f"{nulls['beta_only_ramp']['vflip2']['fpr']:.2f}", "S13 vFLIP2 beta_only_ramp")
    req("supp", supp_tex, f"{nulls['smooth_random_profiles']['vflip2']['fpr']:.2f}", "S13 vFLIP2 smooth_random")
    req("supp", supp_tex, f"{nulls['gamma_only_ramp']['ap_perm']['fpr']:.2f}", "S13 ap_perm gamma_only")
    req("supp", supp_tex, f"{nulls['beta_only_ramp']['ap_perm']['fpr']:.2f}", "S13 ap_perm beta_only")
    req("supp", supp_tex, f"{nulls['smooth_random_profiles']['ap_perm']['fpr']:.2f}", "S13 ap_perm smooth")
    req("supp", supp_tex, f"{nulls['smooth_random_profiles']['ap_phase']['fpr']:.2f}", "S13 ap_phase smooth")

    # Exp B signed bias
    planted = {r["depth_frac"]: r for r in data["exp_b_laminar_paired"]["paired_planted_rows"]}
    req("main", main_tex, f"+{planted[0.2]['ap_perm']['signed_bias_median']:.2f}", "ap_perm signed bias d=0.2")
    req("main", main_tex, f"{planted[0.8]['ap_perm']['signed_bias_median']:.2f}", "ap_perm signed bias d=0.8")
    req("supp", supp_tex, f"+{planted[0.2]['ap_perm']['signed_bias_median']:.2f}", "S13 ap_perm signed bias d=0.2")

    # Exp A PAC sweeps & comparators
    gs = data["exp_a_pac_montecarlo"]["gamma_sweep"]
    req("main", main_tex, f"[{gs[0]['mi_ci95'][0]:.5f}, {gs[0]['mi_ci95'][1]:.5f}]", "gamma_sweep 0.15 spread")
    req("main", main_tex, f"[{gs[-1]['mi_ci95'][0]:.5f}, {gs[-1]['mi_ci95'][1]:.5f}]", "gamma_sweep 2.00 spread")
    st = data["exp_a_pac_montecarlo"]["two_condition_stress_test"]
    req("main", main_tex, f"{int(round(st['type1_error_unmatched_z_mw']['rate']*100))}\\%", "per-trial z FPR")
    req("main", main_tex, f"{int(round(st['type1_error_ols_logmi']['rate']*100))}\\%", "OLS log(MI) FPR")
    req("main", main_tex, f"{int(round(st['type1_error_matched_raw_mw']['rate']*100))}\\%", "cal 0.75 MW FPR")
    req("main", main_tex, f"{int(round(st['caliper_sweep'][0]['type1_error_matched_mw']['rate']*100))}\\%", "cal 0.25 MW FPR")

    # Forbid known stale p7.0/p7.1 values
    forbid("main", main_tex, "0.00051, 0.00383", "stale PAC 0.15 CI")
    forbid("main", main_tex, "0.02096, 0.02657", "stale PAC 2.00 CI")
    forbid("main", main_tex, "abstaining appropriately", "unsupported real-LFP claim")
    forbid("main", main_tex, "+1.35\\text{c} to -2.87", "stale MedAE-as-bias")

    failed = [msg for ok, msg in checks if not ok]
    print(f"PARITY CHECKS: {len(checks) - len(failed)}/{len(checks)} PASSED (SHA-256 {sha[:16]}...)")
    if failed:
        for msg in failed:
            print("  FAIL:", msg)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
