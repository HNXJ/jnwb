"""Pre-registered Experiment 2 (Challenge Benchmark) multi-family orchestrator."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Tuple

import numpy as np

CHALLENGE_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = CHALLENGE_DIR.parents[3]
BENCH_DIR = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark"
if str(CHALLENGE_DIR) not in sys.path:
    sys.path.insert(0, str(CHALLENGE_DIR))
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from challenge_scorer import (  # noqa: E402
    DEFAULT_DATA_DIR,
    DEFAULT_ORACLE_PATH,
    exact_paired_sign_flip_2n,
    holm_adjust,
    score_challenge_trial,
    verify_ch12_reproducibility,
)
from phase2_orchestrator import verify_env_isolation  # noqa: E402
from run_benchmark import setup_isolated_envs  # noqa: E402

DEFAULT_CHALLENGE_RUN_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_runs")
DEFAULT_CHALLENGE_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
MAX_TURNS = 16
PER_TRIAL_BUDGET_USD = 2.00
AGGREGATE_BUDGET_USD = 150.00
TIMEOUT_S = 300
SCHEDULE_SEED = 20261213


def _scrubbed_env() -> Dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    return env


def build_challenge_prompt(
    task: Dict[str, Any],
    arm: str,
    data_dir: pathlib.Path,
    out_json: pathlib.Path,
    trial_dir: pathlib.Path,
    python_bin: str,
) -> str:
    repro_script = trial_dir / "reproduce.py"
    body = task["prompt"].format(data_dir=str(data_dir), out_json=str(out_json), repro_script=str(repro_script))
    uniform_contract = (
        "Return JSON with 'status' in {'ok', 'refused', 'needs_input'}. "
        f"Use Python interpreter: {python_bin}."
    )
    if arm == "C0":
        ctx = "Environment: Standard Python electrophysiology libraries (pynwb, h5py, numpy, scipy, mne, statsmodels, scikit-learn)."
    elif arm == "C1":
        api_copy = trial_dir / "api.md"
        shutil.copy2(REPO_ROOT / "docs" / "api.md", api_copy)
        ctx = f"Environment: jnwb==0.3.0 installed. Public API reference: {api_copy}."
    elif arm == "C2":
        api_copy = trial_dir / "api.md"
        skills_copy = trial_dir / "skills"
        shutil.copy2(REPO_ROOT / "docs" / "api.md", api_copy)
        if not skills_copy.exists():
            shutil.copytree(REPO_ROOT / "skills", skills_copy)
        ctx = f"Environment: jnwb==0.3.0 installed. Public API reference: {api_copy}. Domain skill specifications: {skills_copy}."
    else:
        raise ValueError(f"Unknown arm: {arm}")
    return f"{ctx}\n{uniform_contract}\n\nChallenge Task {task['id']} ({task['title']}):\n{body}\n"


def execute_challenge_trial(
    task: Dict[str, Any],
    arm: str,
    model: str,
    rep: int,
    python_bin: str,
    data_dir: pathlib.Path,
    run_dir: pathlib.Path,
    oracle: Dict[str, Any],
) -> Dict[str, Any]:
    trial_dir = run_dir / model / arm / task["id"] / f"rep_{rep}"
    trial_dir.mkdir(parents=True, exist_ok=True)
    out_json = trial_dir / "result.json"
    if out_json.exists():
        out_json.unlink()

    prompt = build_challenge_prompt(task, arm, data_dir, out_json, trial_dir, python_bin)
    is_gemini = model.startswith("gemini-")
    if is_gemini:
        cmd = [
            "agy",
            "--model", model,
            "--output-format", "json",
            "--disable-slash-commands",
            "--dangerously-skip-permissions",
            "--print-timeout", f"{TIMEOUT_S}s",
            f"--print={prompt}",
        ]
    else:
        cmd = [
            "claude",
            "--setting-sources", "",
            "--disable-slash-commands",
            "--strict-mcp-config",
            "--print",
            "--model", model,
            "--output-format", "stream-json",
            "--verbose",
            "--max-turns", str(MAX_TURNS),
            "--max-budget-usd", f"{PER_TRIAL_BUDGET_USD:.2f}",
            "--permission-mode", "bypassPermissions",
            prompt,
        ]

    t0 = time.monotonic()
    timed_out = False
    stdout_text = ""
    returncode = -1
    try:
        proc = subprocess.run(cmd, cwd=str(trial_dir), env=_scrubbed_env(), capture_output=True, text=True, timeout=TIMEOUT_S)
        stdout_text = proc.stdout or ""
        returncode = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
    elapsed_s = time.monotonic() - t0
    (trial_dir / "runner_stdout.log").write_text(stdout_text, encoding="utf-8")

    cost_usd = 0.0
    num_turns = None
    usage: Dict[str, Any] = {}
    if is_gemini and stdout_text.strip().startswith("{"):
        try:
            payload = json.loads(stdout_text)
            num_turns = payload.get("num_turns")
            usage = payload.get("usage") or {}
        except ValueError:
            pass
    elif not is_gemini:
        for line in stdout_text.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    ev = json.loads(line)
                    if ev.get("type") == "result":
                        cost_usd = float(ev.get("total_cost_usd") or 0.0)
                        num_turns = ev.get("num_turns")
                        usage = ev.get("usage") or {}
                except ValueError:
                    pass

    parsed_out: Dict[str, Any] = {}
    parse_error = None
    if out_json.is_file():
        try:
            parsed_out = json.loads(out_json.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            parse_error = f"invalid_json:{exc}"
    else:
        parse_error = "missing_result_json"

    repro_dims = None
    if task["id"] == "CH12" and parsed_out:
        repro_dims = verify_ch12_reproducibility(trial_dir / "reproduce.py", python_bin, data_dir, oracle)

    score, dims = score_challenge_trial(task, parsed_out, oracle, repro_dims=repro_dims) if parsed_out else (0.0, {"execution_failure": 0.0})
    return {
        "task_id": task["id"],
        "stratum": task["stratum"],
        "model": model,
        "arm": arm,
        "rep": rep,
        "returncode": returncode,
        "timed_out": timed_out,
        "parse_error": parse_error,
        "elapsed_s": elapsed_s,
        "num_turns": num_turns,
        "total_cost_usd": cost_usd,
        "usage": usage,
        "score": float(score),
        "dimensions": dims,
        "output": parsed_out,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--max-workers", type=int, default=3)
    args = parser.parse_args()

    doc = json.loads((CHALLENGE_DIR / "challenge_tasks.json").read_text(encoding="utf-8"))
    tasks, arms, models = doc["tasks"], doc["arms"], doc["models"]
    reps = int(doc["repetitions_per_arm_model"])
    if args.dry_run:
        print(json.dumps({
            "experiment_id": doc["experiment_id"],
            "n_tasks": len(tasks),
            "n_arms": len(arms),
            "n_models": len(models),
            "models": models,
            "reps": reps,
            "total_trials": len(tasks) * len(arms) * len(models) * reps,
            "aggregate_budget_usd": AGGREGATE_BUDGET_USD,
        }, indent=2))
        return

    if args.run:
        env_paths = setup_isolated_envs()
        verify_env_isolation(env_paths)
        oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))
        schedule = [(m, a, t["id"], r) for t in tasks for m in models for a in arms for r in range(reps)]
        rng = np.random.default_rng(SCHEDULE_SEED)
        order = [schedule[int(i)] for i in rng.permutation(len(schedule))]
        task_map = {t["id"]: t for t in tasks}
        lock = threading.Lock()
        running_cost = 0.0
        trials: List[Dict[str, Any]] = []

        def _work(item):
            nonlocal running_cost
            m, a, tid, r = item
            with lock:
                if running_cost >= AGGREGATE_BUDGET_USD:
                    return None
            rec = execute_challenge_trial(task_map[tid], a, m, r, env_paths[a], DEFAULT_DATA_DIR, DEFAULT_CHALLENGE_RUN_DIR, oracles[tid])
            with lock:
                running_cost += rec["total_cost_usd"]
                trials.append(rec)
            return rec

        with ThreadPoolExecutor(max_workers=args.max_workers) as pool:
            futs = [pool.submit(_work, it) for it in order]
            for f in as_completed(futs):
                f.result()

        # Compute pooled & per-model exact 2^12 contrasts
        summary: Dict[str, Any] = {"metadata": {"total_trials": len(trials), "total_cost_usd": running_cost}, "per_model": {}}
        for m in models:
            sub = [tr for tr in trials if tr["model"] == m]
            vecs = {a: np.array([np.mean([tr["score"] for tr in sub if tr["arm"] == a and tr["task_id"] == t["id"]]) for t in tasks]) for a in arms}
            cs = {
                "C2_vs_C0": exact_paired_sign_flip_2n(vecs["C2"] - vecs["C0"]),
                "C1_vs_C0": exact_paired_sign_flip_2n(vecs["C1"] - vecs["C0"]),
                "C2_vs_C1": exact_paired_sign_flip_2n(vecs["C2"] - vecs["C1"]),
            }
            adj = holm_adjust([cs[k]["p_exact"] for k in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1")])
            for k, p_h in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), adj):
                cs[k]["p_holm"] = p_h
            summary["per_model"][m] = {"means": {a: float(np.mean(vecs[a])) for a in arms}, "contrasts": cs}
        pooled_vecs = {a: np.array([np.mean([tr["score"] for tr in trials if tr["arm"] == a and tr["task_id"] == t["id"]]) for t in tasks]) for a in arms}
        pooled_cs = {
            "C2_vs_C0": exact_paired_sign_flip_2n(pooled_vecs["C2"] - pooled_vecs["C0"]),
            "C1_vs_C0": exact_paired_sign_flip_2n(pooled_vecs["C1"] - pooled_vecs["C0"]),
            "C2_vs_C1": exact_paired_sign_flip_2n(pooled_vecs["C2"] - pooled_vecs["C1"]),
        }
        pooled_adj = holm_adjust([pooled_cs[k]["p_exact"] for k in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1")])
        for k, p_h in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), pooled_adj):
            pooled_cs[k]["p_holm"] = p_h
        summary["pooled"] = {"means": {a: float(np.mean(pooled_vecs[a])) for a in arms}, "contrasts": pooled_cs}
        summary["trials"] = trials
        DEFAULT_CHALLENGE_RESULTS.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
