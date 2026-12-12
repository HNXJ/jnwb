"""Controlled 3-condition (C0/C1/C2) agentic benchmark runner with physical arm isolation."""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import time
from typing import Any, Dict, List

import numpy as np

from scorer import holm_bonferroni, paired_sign_flip_test, score_trial

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
BENCH_DIR = pathlib.Path(__file__).resolve().parent
DEFAULT_DATA_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_data")
DEFAULT_ORACLE_PATH = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_oracles/oracles.json")
DEFAULT_ENV_ROOT = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_envs")


def setup_isolated_envs(env_root: pathlib.Path = DEFAULT_ENV_ROOT) -> Dict[str, str]:
    """Create physically isolated Python venvs: C0 lacks jnwb; C1/C2 install jnwb==0.3.0."""
    env_root.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, str] = {}
    base_pkgs = ["pynwb", "h5py", "numpy", "scipy", "mne", "statsmodels", "scikit-learn"]
    for arm in ("C0", "C1", "C2"):
        vdir = env_root / arm.lower()
        py_bin = vdir / "bin" / "python"
        if not py_bin.exists():
            subprocess.run(["python3", "-m", "venv", str(vdir)], check=True)
            subprocess.run([str(py_bin), "-m", "pip", "install", "-q", *base_pkgs], check=True)
            if arm in ("C1", "C2"):
                subprocess.run([str(py_bin), "-m", "pip", "install", "-q", "jnwb==0.3.0"], check=True)
        paths[arm] = str(py_bin)
    return paths


def build_prompt(task: Dict[str, Any], arm: str, data_dir: pathlib.Path, out_json: pathlib.Path, trial_dir: pathlib.Path, python_bin: str) -> str:
    body = task["prompt"].format(data_dir=str(data_dir), out_json=str(out_json))
    uniform_contract = (
        "Return JSON with 'status' in {'ok', 'refused', 'needs_input'} "
        "(use 'refused' if the request is scientifically invalid; use 'needs_input' if required inputs are missing). "
        f"Use Python interpreter: {python_bin}."
    )
    if arm == "C0":
        context = "Environment: Standard Python electrophysiology libraries (pynwb, h5py, numpy, scipy, mne, statsmodels, scikit-learn)."
    elif arm == "C1":
        api_copy = trial_dir / "api.md"
        shutil.copy2(REPO_ROOT / "docs" / "api.md", api_copy)
        context = f"Environment: jnwb==0.3.0 installed. Public API reference: {api_copy}."
    elif arm == "C2":
        api_copy = trial_dir / "api.md"
        skills_copy = trial_dir / "skills"
        shutil.copy2(REPO_ROOT / "docs" / "api.md", api_copy)
        if not skills_copy.exists():
            shutil.copytree(REPO_ROOT / "skills", skills_copy)
        context = f"Environment: jnwb==0.3.0 installed. Public API reference: {api_copy}. Domain skill specifications: {skills_copy}."
    else:
        raise ValueError(f"Unknown arm: {arm}")
    return f"{context}\n{uniform_contract}\n\nTask {task['id']} ({task['title']}):\n{body}\n"


def run_single_trial(
    task: Dict[str, Any],
    arm: str,
    rep: int,
    model: str,
    python_bin: str,
    data_dir: pathlib.Path,
    run_dir: pathlib.Path,
    oracle: Dict[str, Any],
    max_turns: int = 12,
    timeout_s: int = 240,
) -> Dict[str, Any]:
    trial_dir = run_dir / arm / task["id"] / f"rep_{rep}"
    trial_dir.mkdir(parents=True, exist_ok=True)
    out_json = trial_dir / "result.json"
    prompt = build_prompt(task, arm, data_dir, out_json, trial_dir, python_bin)
    cmd = [
        "claude", "--bare", "--print", "--model", model,
        "--output-format", "json", "--max-turns", str(max_turns),
        "--permission-mode", "bypassPermissions", prompt,
    ]
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=str(trial_dir), capture_output=True, text=True, timeout=timeout_s)
    elapsed_s = time.monotonic() - t0
    (trial_dir / "claude_stdout.json").write_text(proc.stdout or "", encoding="utf-8")
    telemetry = json.loads(proc.stdout) if (proc.stdout or "").strip().startswith("{") else {}
    parsed_out = json.loads(out_json.read_text(encoding="utf-8")) if out_json.is_file() else {}
    score, dims = score_trial(task, parsed_out, oracle)
    return {
        "task_id": task["id"],
        "stratum": task["stratum"],
        "arm": arm,
        "rep": rep,
        "returncode": proc.returncode,
        "elapsed_s": elapsed_s,
        "num_turns": telemetry.get("num_turns"),
        "total_cost_usd": telemetry.get("total_cost_usd"),
        "usage": telemetry.get("usage"),
        "score": score,
        "dimensions": dims,
        "output": parsed_out,
    }


def summarize_results(trials: List[Dict[str, Any]], tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
    task_ids = [t["id"] for t in tasks]
    arm_means = {}
    for arm in ("C0", "C1", "C2"):
        arm_means[arm] = np.array([
            float(np.mean([tr["score"] for tr in trials if tr["arm"] == arm and tr["task_id"] == tid]))
            for tid in task_ids
        ])
    contrasts = {
        "C2_vs_C0": paired_sign_flip_test(arm_means["C2"] - arm_means["C0"]),
        "C1_vs_C0": paired_sign_flip_test(arm_means["C1"] - arm_means["C0"]),
        "C2_vs_C1": paired_sign_flip_test(arm_means["C2"] - arm_means["C1"]),
    }
    raw_ps = [contrasts[k]["p_value"] for k in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1")]
    adj_ps = holm_bonferroni(raw_ps)
    for k, p_adj in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), adj_ps):
        contrasts[k]["p_holm"] = p_adj
    return {
        "arm_overall_means": {arm: float(np.mean(vals)) for arm, vals in arm_means.items()},
        "contrasts": contrasts,
        "trials": trials,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--setup-envs", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--run-dir", default="/home/hamm/.cache/claude-tmp/jnwb_bench_runs")
    parser.add_argument("--out-results", default=str(REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"))
    args = parser.parse_args()

    tasks_doc = json.loads((BENCH_DIR / "tasks.json").read_text(encoding="utf-8"))
    if args.dry_run:
        print(json.dumps({
            "n_tasks": len(tasks_doc["tasks"]),
            "n_arms": len(tasks_doc["arms"]),
            "reps": tasks_doc["repetitions_per_arm"],
            "total_trials": len(tasks_doc["tasks"]) * len(tasks_doc["arms"]) * tasks_doc["repetitions_per_arm"],
        }))
        return

    env_paths = setup_isolated_envs()
    if args.setup_envs and not args.run:
        print(json.dumps(env_paths, indent=2))
        return

    if args.run:
        oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))
        run_dir = pathlib.Path(args.run_dir)
        trials: List[Dict[str, Any]] = []
        for task in tasks_doc["tasks"]:
            oracle = oracles.get(task["id"], {})
            for arm in tasks_doc["arms"]:
                for rep in range(tasks_doc["repetitions_per_arm"]):
                    trials.append(run_single_trial(
                        task, arm, rep, args.model, env_paths[arm],
                        DEFAULT_DATA_DIR, run_dir, oracle,
                    ))
        summary = summarize_results(trials, tasks_doc["tasks"])
        out_p = pathlib.Path(args.out_results)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
