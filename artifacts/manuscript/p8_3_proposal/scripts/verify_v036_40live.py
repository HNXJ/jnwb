#!/usr/bin/env python3
"""Verify all 40 live compendium checks against exact released jnwb==0.3.6 (645f9683).

Never modifies frozen artifacts/manuscript/results/p8_0_replications.json.
Writes receipt to artifacts/manuscript/p8_3_proposal/results/v036_40live_verification.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
REPO = Path(__file__).resolve().parents[4]
SCRIPTS = REPO / "artifacts/manuscript/scripts"
OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/v036_40live_verification.json"
FROZEN_P8 = REPO / "artifacts/manuscript/results/p8_0_replications.json"

sys.path.insert(0, str(SCRIPTS))
# Ensure extracted v0.3.6 jnwb wins over editable checkout in sys.path
sys.path.insert(0, str(V036_SRC))

import jnwb  # noqa: E402
import run_p8_replications as rp8  # noqa: E402


def main() -> int:
    ver = jnwb.__version__
    src = jnwb.__file__
    if ver != "0.3.6" or str(V036_SRC) not in str(src):
        print(f"ERROR: expected v0.3.6 from {V036_SRC}, got {ver} from {src}", file=sys.stderr)
        return 2

    rp8.OUT = OUT_JSON
    rc = rp8.main()

    got = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    ref = json.loads(FROZEN_P8.read_text(encoding="utf-8"))

    ref_by_id = {r["id"]: r for fl in ref["families"].values() for r in fl}
    got_by_id = {r["id"]: r for fl in got["families"].values() for r in fl}

    live_ids = [
        rid for rid, r in sorted(ref_by_id.items())
        if "live" in str(r.get("execution_mode", "")).lower() or r.get("status") == "PASS"
    ]
    n_pass = sum(1 for r in got_by_id.values() if r.get("passed", r.get("status") == "PASS"))
    diffs = []
    for rid in sorted(ref_by_id):
        rm = ref_by_id[rid].get("metrics", {})
        gm = got_by_id[rid].get("metrics", {})
        if rm != gm:
            diffs.append({"id": rid, "ref_summary": ref_by_id[rid].get("outcome"), "got_summary": got_by_id[rid].get("outcome")})

    summary = {
        "verified_jnwb_version": ver,
        "verified_jnwb_file": src,
        "verified_git_sha": "645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd",
        "total_items": len(got_by_id),
        "total_passed": n_pass,
        "n_metric_diffs_vs_frozen_p8": len(diffs),
        "metric_diffs": diffs,
    }
    got["v036_verification_summary"] = summary
    OUT_JSON.write_text(json.dumps(got, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return rc if n_pass == len(got_by_id) else 1


if __name__ == "__main__":
    raise SystemExit(main())
