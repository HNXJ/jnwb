"""Prepare blinded semantic-correctness adjudication packet & private key (p3.0).

Strips all arm labels (C0/C1/C2), model names, CLI names, and trial directory paths.
Includes ALL non-1.0 non-timeout executions from Exp 1 & Exp 2 plus 12 randomly
sampled 1.0 calibration controls (6 Exp 1, 6 Exp 2), shuffled under ADJ-001..ADJ-061.
"""
from __future__ import annotations

import json
import pathlib
import random
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
EXP1_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
EXP1_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json"
EXP1_ORACLES = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_oracles/oracles.json")

EXP2_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
EXP2_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json"
EXP2_ORACLES = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_oracles/oracles.json")

OUT_PACKET = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_packet.json")
OUT_KEY = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_key.json")


def _sanitize_prompt(prompt: str) -> str:
    return (
        prompt.replace("{data_dir}/", "<DATA_DIR>/")
        .replace("{out_json}", "<OUT_JSON>")
        .replace("{repro_script}", "<REPRO_SCRIPT>")
    )


def main() -> None:
    exp1_res = json.loads(EXP1_RESULTS.read_text(encoding="utf-8"))
    exp1_tasks = {t["id"]: t for t in json.loads(EXP1_TASKS.read_text(encoding="utf-8"))["tasks"]}
    exp1_oracles = json.loads(EXP1_ORACLES.read_text(encoding="utf-8")) if EXP1_ORACLES.is_file() else {}

    exp2_res = json.loads(EXP2_RESULTS.read_text(encoding="utf-8"))
    exp2_tasks = {t["id"]: t for t in json.loads(EXP2_TASKS.read_text(encoding="utf-8"))["tasks"]}
    exp2_oracles = json.loads(EXP2_ORACLES.read_text(encoding="utf-8")) if EXP2_ORACLES.is_file() else {}

    candidates = []
    controls_exp1 = []
    controls_exp2 = []

    for tr in exp1_res["trials"]:
        has_json = isinstance(tr.get("output"), dict) and len(tr.get("output") or {}) > 0
        if not has_json:
            continue
        item = {
            "experiment": "Exp1",
            "task_id": tr["task_id"],
            "model": tr.get("model", "claude-sonnet-5-5"),
            "arm": tr["arm"],
            "rep": tr["rep"],
            "frozen_score": float(tr["score"]),
            "frozen_dimensions": tr.get("dimensions", {}),
            "task_title": exp1_tasks[tr["task_id"]]["title"],
            "task_prompt": _sanitize_prompt(exp1_tasks[tr["task_id"]]["prompt"]),
            "oracle": exp1_oracles.get(tr["task_id"], {}),
            "agent_output": tr["output"],
        }
        if float(tr["score"]) < 1.0 - 1e-12:
            candidates.append(item)
        else:
            controls_exp1.append(item)

    for tr in exp2_res["trials"]:
        timed_out = bool(tr.get("timed_out", False))
        has_json = isinstance(tr.get("output"), dict) and len(tr.get("output") or {}) > 0
        if timed_out or not has_json:
            continue
        item = {
            "experiment": "Exp2",
            "task_id": tr["task_id"],
            "model": tr["model"],
            "arm": tr["arm"],
            "rep": tr["rep"],
            "frozen_score": float(tr["score"]),
            "frozen_dimensions": tr.get("dimensions", {}),
            "task_title": exp2_tasks[tr["task_id"]]["title"],
            "task_prompt": _sanitize_prompt(exp2_tasks[tr["task_id"]]["prompt"]),
            "oracle": exp2_oracles.get(tr["task_id"], {}),
            "agent_output": tr["output"],
        }
        if float(tr["score"]) < 1.0 - 1e-12:
            candidates.append(item)
        else:
            controls_exp2.append(item)

    rng = random.Random(20261213)
    sampled_c1 = rng.sample(controls_exp1, 6)
    sampled_c2 = rng.sample(controls_exp2, 6)
    all_items = candidates + sampled_c1 + sampled_c2
    rng.shuffle(all_items)

    packet_items = []
    key_map = {}
    for idx, it in enumerate(all_items, start=1):
        adj_id = f"ADJ-{idx:03d}"
        packet_items.append({
            "adj_id": adj_id,
            "task_id": it["task_id"],
            "task_title": it["task_title"],
            "task_prompt": it["task_prompt"],
            "oracle_reference": it["oracle"],
            "agent_output": it["agent_output"],
        })
        key_map[adj_id] = {
            "experiment": it["experiment"],
            "task_id": it["task_id"],
            "model": it["model"],
            "arm": it["arm"],
            "rep": it["rep"],
            "frozen_score": it["frozen_score"],
            "frozen_dimensions": it["frozen_dimensions"],
        }

    OUT_PACKET.parent.mkdir(parents=True, exist_ok=True)
    OUT_PACKET.write_text(json.dumps({"n_items": len(packet_items), "items": packet_items}, indent=2) + "\n", encoding="utf-8")
    OUT_KEY.write_text(json.dumps({"n_items": len(key_map), "key": key_map}, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PACKET} ({len(packet_items)} items: {len(candidates)} non-1.0 + 12 controls) and {OUT_KEY}")


if __name__ == "__main__":
    main()
