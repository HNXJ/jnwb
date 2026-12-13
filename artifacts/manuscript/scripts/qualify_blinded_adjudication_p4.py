"""Step 3.1 (p4.0): Qualify blinded adjudication packet isolation, control coverage, & 3 constructs."""
from __future__ import annotations

import json
import pathlib
from collections import Counter

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
PACKET = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_packet.json")
KEY = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_key.json")
VERDICTS = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_verdicts.json")
ADJ_P3 = REPO_ROOT / "artifacts" / "manuscript" / "results" / "blinded_adjudication_p3.json"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "blinded_adjudication_qualification_p4.json"

FORBIDDEN_TOKENS = [
    "C0", "C1", "C2", "sonnet", "haiku", "gemini", "agy", "/mnt/", "/home/",
]


def main() -> None:
    pkt_txt = PACKET.read_text(encoding="utf-8")
    pkt = json.loads(pkt_txt)
    key = json.loads(KEY.read_text(encoding="utf-8"))["key"]
    verdicts = json.loads(VERDICTS.read_text(encoding="utf-8"))["verdicts"]
    adj = json.loads(ADJ_P3.read_text(encoding="utf-8"))

    leaks = {}
    for tok in FORBIDDEN_TOKENS:
        # Case-sensitive for C0/C1/C2, case-insensitive for model/path tokens
        if tok in ("C0", "C1", "C2"):
            cnt = pkt_txt.count(f'"{tok}"') + pkt_txt.count(f" {tok} ")
        else:
            cnt = pkt_txt.lower().count(tok.lower())
        if cnt > 0:
            leaks[tok] = cnt

    ctrl_by_exp = Counter()
    ctrl_by_arm = Counter()
    ctrl_by_model = Counter()
    non1_by_exp = Counter()
    non1_by_arm = Counter()
    for adj_id, meta in key.items():
        if meta["frozen_score"] == 1.0:
            ctrl_by_exp[meta["experiment"]] += 1
            ctrl_by_arm[meta["arm"]] += 1
            ctrl_by_model[meta["model"]] += 1
        else:
            non1_by_exp[meta["experiment"]] += 1
            non1_by_arm[meta["arm"]] += 1

    out = {
        "packet_items": pkt["n_items"],
        "forbidden_token_leaks": leaks,
        "zero_leaks_verified": len(leaks) == 0,
        "residual_deblinding_risk": (
            "Task-specific outputs (e.g., T09 C0 1-cluster p=0.507-0.522 vs jnwb 0-cluster, or CH01 unit ID 370) "
            "can correlate with arm/implementation style for an expert reader, even though all arm/model/path tokens were stripped."
        ),
        "control_coverage": {
            "n_controls": sum(ctrl_by_exp.values()),
            "all_controls_scored_1_0": adj["calibration_controls_all_1_0"],
            "by_experiment": dict(ctrl_by_exp),
            "by_arm": dict(ctrl_by_arm),
            "by_model": dict(ctrl_by_model),
        },
        "non1_coverage": {
            "n_non1": sum(non1_by_exp.values()),
            "by_experiment": dict(non1_by_exp),
            "by_arm": dict(non1_by_arm),
        },
        "three_constructs": {
            "exp1": adj["exp1"],
            "exp2_pooled": adj["exp2"]["pooled"],
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}; zero_leaks_verified={out['zero_leaks_verified']}")


if __name__ == "__main__":
    main()
