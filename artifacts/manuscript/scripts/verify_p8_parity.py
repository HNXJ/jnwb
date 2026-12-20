#!/usr/bin/env python3
"""Automated 100% parity check for p8.0 6x10=60 Canonical Replications."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MS = REPO / "artifacts/manuscript"
JSON_PATH = MS / "results/p8_0_replications.json"


def main() -> None:
    raw = JSON_PATH.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8"))

    assert data["n_families"] == 6, data["n_families"]
    assert data["n_per_family"] == 10, data["n_per_family"]
    assert data["n_total"] == 60, data["n_total"]

    main_tex = (MS / "main.tex").read_text(encoding="utf-8")
    supp_tex = (MS / "supplement.tex").read_text(encoding="utf-8")
    supp_p8 = (MS / "supplement_p8_tables.tex").read_text(encoding="utf-8")
    supp_p8_clean = supp_p8.replace("\\allowbreak ", "")

    checks = []

    def req(where: str, text: str, needle: str, label: str) -> None:
        checks.append((needle in text, f"[{where}] {label}: expected {needle!r}"))

    req("supp_p8", supp_p8_clean, sha, "p8_0_replications.json SHA-256")
    req("supp", supp_tex, "\\input{supplement_p8_tables.tex}", "supplement includes S7 tables")

    # All 60 IDs R1.1..R6.10 present
    for fi in range(1, 7):
        for ri in range(1, 11):
            rid = f"R{fi}.{ri}"
            req("supp_p8", supp_p8, rid, f"replication ID {rid}")

    # Key highlight numbers in main.tex
    by_id = {r["id"]: r for flist in data["families"].values() for r in flist}
    req("main", main_tex, f"{by_id['R1.6']['metrics']['fixed_mode_exp']:.2f}", "R1.6 fixed-on-knee exp")
    req("main", main_tex, f"{by_id['R3.2']['metrics']['bimodal_mi']:.3f}", "R3.2 bimodal MI")
    req("main", main_tex, f"{by_id['R4.1']['metrics']['abs_imag_coherency']:.2f}", "R4.1 |Im(Coh)|")
    req("main", main_tex, f"{by_id['R4.10']['metrics']['te_x_to_y_bits']:.2f}", "R4.10 nonlinear TE")
    req("main", main_tex, f"{by_id['R5.2']['metrics']['ff_pre_median']:.2f}", "R5.2 Fano pre")
    req("main", main_tex, f"{by_id['R6.5']['metrics']['wald_coverage']['0.05']*100:.0f}\\%", "R6.5 Wald p=0.05")

    # Zero internal vocabulary
    for name, txt in [("main", main_tex), ("supp", supp_tex), ("supp_p8", supp_p8)]:
        m = re.search(r"\b(ocma|jarness|jstack|pree|gdss)\b", txt, flags=re.IGNORECASE)
        checks.append((m is None, f"[{name}] internal vocabulary found: {m.group(0) if m else ''}"))

    failed = [msg for ok, msg in checks if not ok]
    print(f"P8 PARITY CHECKS: {len(checks) - len(failed)}/{len(checks)} PASSED (SHA-256 {sha[:16]}...)")
    if failed:
        for msg in failed:
            print("  FAIL:", msg)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
