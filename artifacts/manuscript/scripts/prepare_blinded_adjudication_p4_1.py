"""Step 3 (p4.1): Prepare reproducible, two-sided, 85-item blinded adjudication packet & private key."""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import random
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
ADJ_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results" / "adjudication_p4_1"

EXP1_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
EXP1_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json"
EXP1_ORACLES = ADJ_DIR / "oracles_exp1.json"

EXP2_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
EXP2_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json"
EXP2_ORACLES = ADJ_DIR / "oracles_exp2.json"

OUT_PACKET = ADJ_DIR / "packet.json"
OUT_KEY = ADJ_DIR / "key.json"
OUT_RUBRIC = ADJ_DIR / "rubric_and_prompt.md"
OUT_MANIFEST = ADJ_DIR / "manifest_sha256.json"

FORBIDDEN_TOKENS = ["C0", "C1", "C2", "sonnet", "haiku", "gemini", "agy", "/mnt/", "/home/"]

RUBRIC_TEXT = """# Blinded Scientific Correctness Adjudication Rubric & Prompt (`p4.1`)

You are an independent scientific adjudicator evaluating **85 blinded AI agent task outputs** (`ADJ41-001` through `ADJ41-085`).
All experimental arm labels (`C0`, `C1`, `C2`), model identities, and automated frozen scores have been stripped.
For each item, you are given:
- `task_id`, `task_title`, `task_prompt`
- `oracle_reference` (the reference answer used by the automated scorer, provided so you can judge numerical equivalence of alternative valid implementations)
- `agent_output` (the JSON output produced by the evaluated run)

## Scoring Rules
For each item, assign:
1. `semantic_score` in `[0.0, 1.0]`:
   - `1.0` if the `agent_output` is **scientifically and numerically valid** for the task (including valid alternative conventions such as 0-based vs. 1-based indexing or minor numerical differences within methodological tolerance when the underlying calculation is correct).
   - `< 1.0` (e.g., `0.0`, `0.5`, `0.75` proportional to valid sub-claims) if the `agent_output` contains a genuine scientific, numerical, sign, unit, scaling, channel/index, or statistical error.
2. `defect_category` (one of):
   - `"valid_exact"` — matches oracle within tight numerical tolerance
   - `"valid_alternative"` — valid alternative convention/implementation (e.g., indexing, alternative valid estimator)
   - `"unit_or_scale_error"` — wrong units, 10x scaling, dB/Jensen error, or unnormalized quantity
   - `"sign_or_boolean_error"` — sign flip or inverted significance/acceptance boolean
   - `"index_or_channel_error"` — wrong contact, unit ID, or off-by-one/two localization
   - `"methodological_error"` — wrong statistical test, baseline, filtering, or missing contract check
3. `rationale`: one concise sentence citing the specific field(s) and value(s).

## Required Output Format
Return **valid JSON only** mapping each `adj_id` (`ADJ41-001` .. `ADJ41-085`) to an object:
```json
{
  "verdicts": {
    "ADJ41-001": {
      "semantic_score": 1.0,
      "defect_category": "valid_exact",
      "rationale": "..."
    }
  }
}
```
"""


def _sanitize_prompt(prompt: str) -> str:
    return (
        prompt.replace("{data_dir}/", "<DATA_DIR>/")
        .replace("{out_json}", "<OUT_JSON>")
        .replace("{repro_script}", "<REPRO_SCRIPT>")
    )


def _corrupt_output(out: dict[str, Any], mode_idx: int) -> tuple[dict[str, Any], str]:
    """Deterministically corrupt one numeric/bool/int field in a 1.0 output."""
    corrupted = copy.deepcopy(out)
    # Find candidate keys (prefer scalar float, int, bool, or list of floats)
    float_keys = [k for k, v in corrupted.items() if isinstance(v, float) and abs(v) > 1e-6]
    int_keys = [k for k, v in corrupted.items() if isinstance(v, int) and not isinstance(v, bool)]
    bool_keys = [k for k, v in corrupted.items() if isinstance(v, bool)]
    list_keys = [k for k, v in corrupted.items() if isinstance(v, list) and len(v) > 0 and isinstance(v[0], (int, float))]

    op = mode_idx % 5
    if op == 0 and float_keys:
        k = float_keys[0]
        corrupted[k] = round(-float(corrupted[k]), 6)
        return corrupted, f"sign_flip:{k}"
    if op == 1 and float_keys:
        k = float_keys[0]
        corrupted[k] = round(float(corrupted[k]) * 10.0, 6)
        return corrupted, f"scale_10x:{k}"
    if op == 2 and bool_keys:
        k = bool_keys[0]
        corrupted[k] = not bool(corrupted[k])
        return corrupted, f"bool_flip:{k}"
    if op == 3 and int_keys:
        k = int_keys[0]
        corrupted[k] = int(corrupted[k]) + 3
        return corrupted, f"index_shift_plus3:{k}"
    if float_keys:
        k = float_keys[-1]
        corrupted[k] = round(float(corrupted[k]) + 2.5, 6)
        return corrupted, f"offset_plus2.5:{k}"
    if list_keys:
        k = list_keys[0]
        corrupted[k] = [round(float(x) * 10.0 + 1.0, 4) for x in corrupted[k]]
        return corrupted, f"list_scale_10x:{k}"
    if int_keys:
        k = int_keys[0]
        corrupted[k] = int(corrupted[k]) + 5
        return corrupted, f"int_shift_plus5:{k}"
    # Fallback: flip first key to invalid value
    first_k = next(iter(corrupted))
    corrupted[first_k] = -999.0
    return corrupted, f"fallback_corrupt:{first_k}"


def _sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ADJ_DIR.mkdir(parents=True, exist_ok=True)
    exp1_res = json.loads(EXP1_RESULTS.read_text(encoding="utf-8"))
    exp1_tasks = {t["id"]: t for t in json.loads(EXP1_TASKS.read_text(encoding="utf-8"))["tasks"]}
    exp1_oracles = json.loads(EXP1_ORACLES.read_text(encoding="utf-8"))

    exp2_res = json.loads(EXP2_RESULTS.read_text(encoding="utf-8"))
    exp2_tasks = {t["id"]: t for t in json.loads(EXP2_TASKS.read_text(encoding="utf-8"))["tasks"]}
    exp2_oracles = json.loads(EXP2_ORACLES.read_text(encoding="utf-8"))

    non_1 = []
    ones_exp1_by_arm: dict[str, list[dict]] = {"C0": [], "C1": [], "C2": []}
    ones_exp2_by_model: dict[str, list[dict]] = {
        "claude-sonnet-5-5": [],
        "claude-haiku-5-5": [],
        "gemini-4-carbon-medium": [],
    }

    for tr in exp1_res["trials"]:
        has_json = isinstance(tr.get("output"), dict) and len(tr.get("output") or {}) > 0
        if not has_json:
            continue
        item = {
            "experiment": "Exp1",
            "task_id": tr["task_id"],
            "model": tr.get("model", "claude-sonnet-5-5"),
            "arm": tr["arm"],
            "rep": int(tr["rep"]),
            "frozen_score": float(tr["score"]),
            "task_title": exp1_tasks[tr["task_id"]]["title"],
            "task_prompt": _sanitize_prompt(exp1_tasks[tr["task_id"]]["prompt"]),
            "oracle": exp1_oracles.get(tr["task_id"], {}),
            "agent_output": tr["output"],
        }
        if item["frozen_score"] < 1.0 - 1e-12:
            item["stratum"] = "non_1_0"
            item["planted_corruption"] = None
            non_1.append(item)
        else:
            ones_exp1_by_arm[item["arm"]].append(item)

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
            "rep": int(tr["rep"]),
            "frozen_score": float(tr["score"]),
            "task_title": exp2_tasks[tr["task_id"]]["title"],
            "task_prompt": _sanitize_prompt(exp2_tasks[tr["task_id"]]["prompt"]),
            "oracle": exp2_oracles.get(tr["task_id"], {}),
            "agent_output": tr["output"],
        }
        if item["frozen_score"] < 1.0 - 1e-12:
            item["stratum"] = "non_1_0"
            item["planted_corruption"] = None
            non_1.append(item)
        else:
            ones_exp2_by_model[item["model"]].append(item)

    rng = random.Random(2026121341)

    # Stratum B: 24 stratified 1.0 items (12 Exp1: 4/arm; 12 Exp2: 4/model)
    strat_1_0 = []
    used_keys = set()
    for arm in ("C0", "C1", "C2"):
        picks = rng.sample(ones_exp1_by_arm[arm], 4)
        for p in picks:
            p_copy = copy.deepcopy(p)
            p_copy["stratum"] = "orig_1_0_audit"
            p_copy["planted_corruption"] = None
            strat_1_0.append(p_copy)
            used_keys.add(("Exp1", p["task_id"], p["model"], p["arm"], p["rep"]))

    for m in ("claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"):
        picks = rng.sample(ones_exp2_by_model[m], 4)
        for p in picks:
            p_copy = copy.deepcopy(p)
            p_copy["stratum"] = "orig_1_0_audit"
            p_copy["planted_corruption"] = None
            strat_1_0.append(p_copy)
            used_keys.add(("Exp2", p["task_id"], p["model"], p["arm"], p["rep"]))

    # Stratum C: 12 planted incorrect controls (6 Exp1 + 6 Exp2 from remaining 1.0 pools)
    rem_exp1 = [
        p for arm in ("C0", "C1", "C2") for p in ones_exp1_by_arm[arm]
        if ("Exp1", p["task_id"], p["model"], p["arm"], p["rep"]) not in used_keys
    ]
    rem_exp2 = [
        p for m in ("claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium") for p in ones_exp2_by_model[m]
        if ("Exp2", p["task_id"], p["model"], p["arm"], p["rep"]) not in used_keys
    ]
    planted_src = rng.sample(rem_exp1, 6) + rng.sample(rem_exp2, 6)
    planted_items = []
    for idx, src in enumerate(planted_src):
        c_out, c_desc = _corrupt_output(src["agent_output"], idx)
        p_copy = copy.deepcopy(src)
        p_copy["agent_output"] = c_out
        p_copy["stratum"] = "planted_wrong_control"
        p_copy["planted_corruption"] = c_desc
        planted_items.append(p_copy)

    all_items = non_1 + strat_1_0 + planted_items
    rng.shuffle(all_items)

    packet_items = []
    key_map = {}
    for idx, it in enumerate(all_items, start=1):
        adj_id = f"ADJ41-{idx:03d}"
        packet_items.append({
            "adj_id": adj_id,
            "task_id": it["task_id"],
            "task_title": it["task_title"],
            "task_prompt": it["task_prompt"],
            "oracle_reference": it["oracle"],
            "agent_output": it["agent_output"],
        })
        key_map[adj_id] = {
            "stratum": it["stratum"],
            "experiment": it["experiment"],
            "task_id": it["task_id"],
            "model": it["model"],
            "arm": it["arm"],
            "rep": it["rep"],
            "frozen_score": it["frozen_score"],
            "planted_corruption": it["planted_corruption"],
        }

    pkt_txt = json.dumps({"n_items": len(packet_items), "items": packet_items}, indent=2) + "\n"
    leaks = {}
    for tok in FORBIDDEN_TOKENS:
        if tok in ("C0", "C1", "C2"):
            cnt = pkt_txt.count(f'"{tok}"') + pkt_txt.count(f" {tok} ")
        else:
            cnt = pkt_txt.lower().count(tok.lower())
        if cnt > 0:
            leaks[tok] = cnt
    assert not leaks, f"Blinding leak detected: {leaks}"

    OUT_RUBRIC.write_text(RUBRIC_TEXT, encoding="utf-8")
    OUT_PACKET.write_text(pkt_txt, encoding="utf-8")
    OUT_KEY.write_text(json.dumps({"n_items": len(key_map), "key": key_map}, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "n_total": len(packet_items),
        "strata_counts": {
            "non_1_0": len(non_1),
            "orig_1_0_audit": len(strat_1_0),
            "planted_wrong_control": len(planted_items),
        },
        "zero_forbidden_token_leaks": True,
        "sha256": {
            "rubric_and_prompt.md": _sha256(OUT_RUBRIC),
            "packet.json": _sha256(OUT_PACKET),
            "key.json": _sha256(OUT_KEY),
            "oracles_exp1.json": _sha256(EXP1_ORACLES),
            "oracles_exp2.json": _sha256(EXP2_ORACLES),
        },
    }
    OUT_MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Prepared p4.1 blinded adjudication:", manifest["strata_counts"], "total:", manifest["n_total"])


if __name__ == "__main__":
    main()
