"""Non-invasive multi-family orchestrator for Experiment 2 (Challenge Benchmark).

Leaves all four Experiment 1 and all four Experiment 2 frozen files untouched,
verifying all eight SHA-256 digests before and after execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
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
from run_challenge import (  # noqa: E402
    AGGREGATE_BUDGET_USD,
    DEFAULT_CHALLENGE_RESULTS,
    DEFAULT_CHALLENGE_RUN_DIR,
    MAX_TURNS,
    PER_TRIAL_BUDGET_USD,
    SCHEDULE_SEED,
    TIMEOUT_S,
)

ALL_FROZEN_SHA256 = {
    BENCH_DIR / "tasks.json": "7519a667806f930187bb54cb8f7f2bf4f1049ba5cdb5367cd672e2dd568588ee",
    BENCH_DIR / "generate_benchmark_data.py": "86aa67f1aaa98ffc874614de8367d18eb7626deacf1ff73bdb8f16dda8bdc5cf",
    BENCH_DIR / "scorer.py": "5bbc358076ce008399e7cedd1d207b0f552f48713e75415ab056b40a2baf0450",
    BENCH_DIR / "run_benchmark.py": "68f6ef1b6616c7887bac64c733729ee1f8a4288afc0bcc3ce88b91002ffd36fd",
    CHALLENGE_DIR / "challenge_tasks.json": "153d36e9e40823f757575dd1b120300250add2cefb7867276f93548cb4941128",
    CHALLENGE_DIR / "generate_challenge_data.py": "a0f9a970011c96c77e7eab81c3ee58a9ad31e8568498fadbbf625a2d998d52ed",
    CHALLENGE_DIR / "challenge_scorer.py": "10b8a0f487bc5541566d04bafcdf69561c0e9dd9fbedc3696d5840d74fd08d82",
    CHALLENGE_DIR / "run_challenge.py": "55c833f9e1c10a32b6f6a60c4576c5c6c9164b0fb57fe10c71ff9c6872c50b55",
}

DEFAULT_SMOKE_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_smoke")
SYSTEM_PROMPT = (
    "You are a computational neuroscientist. Execute the task using only the "
    "specified Python interpreter and files. Always write output JSON to the exact absolute path requested."
)


def verify_all_frozen_digests() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for path, expected in ALL_FROZEN_SHA256.items():
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError(f"Frozen SHA-256 mismatch on {path.name}: {actual} != {expected}")
        out[path.name] = actual
    return out


def _scrubbed_env() -> Dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    return env


def _parse_claude_stream(stdout_text: str, arm: str) -> Dict[str, Any]:
    tool_calls = 0
    isolation_violations: List[str] = []
    result_event: Dict[str, Any] = {}
    resolved_model: str | None = None

    for line in stdout_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        etype = ev.get("type")
        if etype == "assistant":
            msg = ev.get("message") or {}
            if isinstance(msg, dict):
                if resolved_model is None and msg.get("model"):
                    resolved_model = str(msg["model"])
                for block in msg.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tool_calls += 1
                        inp_str = json.dumps(block.get("input") or {})
                        if arm == "C0" and ("/mnt/e/repos/" in inp_str or "import jnwb" in inp_str):
                            isolation_violations.append(f"C0:{block.get('name')}:{inp_str[:120]}")
                        if arm == "C1" and "/skills" in inp_str:
                            isolation_violations.append(f"C1:{block.get('name')}:{inp_str[:120]}")
        elif etype == "result":
            result_event = ev

    return {
        "resolved_model": resolved_model,
        "subtype": result_event.get("subtype") or ("error" if result_event.get("is_error") else "unknown"),
        "is_error": bool(result_event.get("is_error")),
        "num_turns": result_event.get("num_turns"),
        "tool_calls": tool_calls,
        "total_cost_usd": float(result_event.get("total_cost_usd") or 0.0),
        "cost_basis": "anthropic_usd",
        "usage": result_event.get("usage") or {},
        "isolation_violations": isolation_violations,
    }


def _parse_agy_json(stdout_text: str) -> Dict[str, Any]:
    payload: Dict[str, Any] = {}
    if stdout_text.strip().startswith("{"):
        try:
            payload = json.loads(stdout_text)
        except ValueError:
            payload = {}
    status = str(payload.get("status") or "unknown")
    return {
        "resolved_model": "gemini-4-carbon-medium",
        "subtype": "success" if status == "SUCCESS" else status.lower(),
        "is_error": status != "SUCCESS",
        "num_turns": payload.get("num_turns"),
        "tool_calls": None,
        "total_cost_usd": 0.0,
        "cost_basis": "tokens_only_agy",
        "usage": payload.get("usage") or {},
        "isolation_violations": [],
    }


def _safe_build_prompt(
    task: Dict[str, Any],
    arm: str,
    data_dir: pathlib.Path,
    out_json: pathlib.Path,
    trial_dir: pathlib.Path,
    python_bin: str,
) -> str:
    import shutil
    repro_script = trial_dir / "reproduce.py"
    body = (
        task["prompt"]
        .replace("{data_dir}", str(data_dir))
        .replace("{out_json}", str(out_json))
        .replace("{repro_script}", str(repro_script))
    )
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


def execute_trial(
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

    prompt = _safe_build_prompt(task, arm, data_dir, out_json, trial_dir, python_bin)
    is_gemini = model.startswith("gemini-")
    if is_gemini:
        cmd = [
            "agy",
            "--model",
            model,
            "--add-dir",
            str(data_dir),
            "--output-format",
            "json",
            "--disable-slash-commands",
            "--dangerously-skip-permissions",
            "--print-timeout",
            f"{TIMEOUT_S}s",
            f"--print={prompt}",
        ]
    else:
        cmd = [
            "claude",
            "--setting-sources",
            "",
            "--disable-slash-commands",
            "--strict-mcp-config",
            "--print",
            "--model",
            model,
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-turns",
            str(MAX_TURNS),
            "--max-budget-usd",
            f"{PER_TRIAL_BUDGET_USD:.2f}",
            "--permission-mode",
            "bypassPermissions",
            "--system-prompt",
            SYSTEM_PROMPT,
            prompt,
        ]

    t0 = time.monotonic()
    timed_out = False
    stdout_text = ""
    stderr_text = ""
    returncode = -1
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(trial_dir),
            env=_scrubbed_env(),
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
        )
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
        returncode = proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout_text = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr_text = (exc.stderr or "") if isinstance(exc.stderr, str) else ""

    elapsed_s = time.monotonic() - t0
    (trial_dir / "runner_stdout.log").write_text(stdout_text, encoding="utf-8")
    if stderr_text:
        (trial_dir / "runner_stderr.log").write_text(stderr_text, encoding="utf-8")

    telemetry = _parse_agy_json(stdout_text) if is_gemini else _parse_claude_stream(stdout_text, arm)
    if timed_out:
        telemetry["subtype"] = "timeout"

    parsed_out: Dict[str, Any] = {}
    parse_error = None
    if out_json.is_file():
        try:
            loaded = json.loads(out_json.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                parsed_out = loaded
            else:
                parse_error = f"non_dict_json:{type(loaded).__name__}"
        except Exception as exc:  # noqa: BLE001
            parse_error = f"invalid_json:{exc}"
    else:
        parse_error = "missing_result_json"

    repro_dims = None
    if task["id"] == "CH12" and parsed_out:
        repro_dims = verify_ch12_reproducibility(trial_dir / "reproduce.py", python_bin, data_dir, oracle)

    if parsed_out:
        score, dims = score_challenge_trial(task, parsed_out, oracle, repro_dims=repro_dims)
    else:
        score, dims = 0.0, {"execution_failure": 0.0}

    return {
        "task_id": task["id"],
        "stratum": task["stratum"],
        "model": model,
        "resolved_model": telemetry["resolved_model"] or model,
        "arm": arm,
        "rep": rep,
        "returncode": returncode,
        "timed_out": timed_out,
        "subtype": telemetry["subtype"],
        "is_error": telemetry["is_error"] or timed_out or (returncode != 0),
        "parse_error": parse_error,
        "elapsed_s": elapsed_s,
        "num_turns": telemetry["num_turns"],
        "tool_calls": telemetry["tool_calls"],
        "total_cost_usd": telemetry["total_cost_usd"],
        "cost_basis": telemetry["cost_basis"],
        "usage": telemetry["usage"],
        "isolation_violations": telemetry["isolation_violations"],
        "score": float(score),
        "dimensions": dims,
        "output": parsed_out,
    }


def _build_report(
    trials: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    models: List[str],
    arms: List[str],
    digests: Dict[str, str],
    budget_exhausted: bool,
) -> Dict[str, Any]:
    per_model: Dict[str, Any] = {}
    for m in models:
        sub = [tr for tr in trials if tr["model"] == m]
        vecs = {
            a: np.array([
                float(np.mean([tr["score"] for tr in sub if tr["arm"] == a and tr["task_id"] == t["id"]]))
                for t in tasks
            ])
            for a in arms
        }
        cs = {
            "C2_vs_C0": exact_paired_sign_flip_2n(vecs["C2"] - vecs["C0"]),
            "C1_vs_C0": exact_paired_sign_flip_2n(vecs["C1"] - vecs["C0"]),
            "C2_vs_C1": exact_paired_sign_flip_2n(vecs["C2"] - vecs["C1"]),
        }
        adj = holm_adjust([cs[k]["p_exact"] for k in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1")])
        for k, p_h in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), adj):
            cs[k]["p_holm"] = p_h
        per_model[m] = {
            "means": {a: float(np.mean(vecs[a])) for a in arms},
            "contrasts": cs,
        }

    pooled_vecs = {
        a: np.array([
            float(np.mean([tr["score"] for tr in trials if tr["arm"] == a and tr["task_id"] == t["id"]]))
            for t in tasks
        ])
        for a in arms
    }
    pooled_cs = {
        "C2_vs_C0": exact_paired_sign_flip_2n(pooled_vecs["C2"] - pooled_vecs["C0"]),
        "C1_vs_C0": exact_paired_sign_flip_2n(pooled_vecs["C1"] - pooled_vecs["C0"]),
        "C2_vs_C1": exact_paired_sign_flip_2n(pooled_vecs["C2"] - pooled_vecs["C1"]),
    }
    pooled_adj = holm_adjust([pooled_cs[k]["p_exact"] for k in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1")])
    for k, p_h in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), pooled_adj):
        pooled_cs[k]["p_holm"] = p_h

    strata = sorted({t["stratum"] for t in tasks})
    per_stratum_by_model: Dict[str, Any] = {}
    for m in models:
        sub = [tr for tr in trials if tr["model"] == m]
        per_stratum_by_model[m] = {}
        for st in strata:
            st_ids = [t["id"] for t in tasks if t["stratum"] == st]
            per_stratum_by_model[m][st] = {
                a: float(np.mean([np.mean([tr["score"] for tr in sub if tr["arm"] == a and tr["task_id"] == tid]) for tid in st_ids]))
                for a in arms
            }

    rel_eff: Dict[str, Any] = {}
    for m in models:
        rel_eff[m] = {}
        for a in arms:
            sub = [tr for tr in trials if tr["model"] == m and tr["arm"] == a]
            rel_eff[m][a] = {
                "n_trials": len(sub),
                "json_completion_rate": float(np.mean([1.0 if tr["parse_error"] is None else 0.0 for tr in sub])) if sub else 0.0,
                "mean_score": float(np.mean([tr["score"] for tr in sub])) if sub else 0.0,
                "total_cost_usd": float(sum(tr["total_cost_usd"] for tr in sub)),
                "mean_elapsed_s": float(np.mean([tr["elapsed_s"] for tr in sub])) if sub else 0.0,
                "mean_turns": float(np.mean([tr["num_turns"] or 0 for tr in sub])) if sub else 0.0,
                "isolation_violations": sum(len(tr["isolation_violations"]) for tr in sub),
            }

    total_cost = float(sum(tr["total_cost_usd"] for tr in trials))
    total_iso = sum(len(tr["isolation_violations"]) for tr in trials)
    return {
        "metadata": {
            "experiment_id": "Experiment_2_Challenge",
            "jnwb_version": "0.3.0",
            "baseline_commit": "9a9e28338fd8f5762d6aa76c8d79eb6138848ff6",
            "frozen_sha256": digests,
            "schedule_seed": SCHEDULE_SEED,
            "n_trials_planned": len(tasks) * len(arms) * len(models) * 2,
            "n_trials_completed": len(trials),
            "total_cost_usd": total_cost,
            "budget_ceiling_usd": AGGREGATE_BUDGET_USD,
            "budget_exhausted": budget_exhausted,
            "isolation_audit_violations": total_iso,
        },
        "pooled": {
            "means": {a: float(np.mean(pooled_vecs[a])) for a in arms},
            "contrasts": pooled_cs,
        },
        "per_model": per_model,
        "per_stratum_by_model": per_stratum_by_model,
        "reliability_and_efficiency": rel_eff,
        "trials": trials,
    }


def run_smoke() -> None:
    digests = verify_all_frozen_digests()
    env_paths = setup_isolated_envs()
    iso = verify_env_isolation(env_paths)
    doc = json.loads((CHALLENGE_DIR / "challenge_tasks.json").read_text(encoding="utf-8"))
    oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))
    ch02 = next(t for t in doc["tasks"] if t["id"] == "CH02")

    smoke_trials = []
    for m in doc["models"]:
        smoke_trials.append(
            execute_trial(
                ch02, "C0", m, 0, env_paths["C0"],
                DEFAULT_DATA_DIR, DEFAULT_SMOKE_DIR, oracles["CH02"],
            )
        )
    verify_all_frozen_digests()
    claude_costs = [tr["total_cost_usd"] for tr in smoke_trials if not tr["model"].startswith("gemini-")]
    proj_claude_144 = float(np.mean(claude_costs) * 144.0) if claude_costs else 0.0
    print(json.dumps({
        "frozen_digests_ok": True,
        "n_frozen_files": len(digests),
        "isolation": iso,
        "smoke_trials": [
            {
                "model": tr["model"],
                "resolved_model": tr["resolved_model"],
                "score": tr["score"],
                "subtype": tr["subtype"],
                "parse_error": tr["parse_error"],
                "num_turns": tr["num_turns"],
                "total_cost_usd": tr["total_cost_usd"],
                "elapsed_s": round(tr["elapsed_s"], 2),
                "isolation_violations": tr["isolation_violations"],
            }
            for tr in smoke_trials
        ],
        "projected_claude_144_usd": proj_claude_144,
    }, indent=2))


def run_confirmatory(max_workers: int = 3) -> None:
    digests = verify_all_frozen_digests()
    env_paths = setup_isolated_envs()
    verify_env_isolation(env_paths)
    doc = json.loads((CHALLENGE_DIR / "challenge_tasks.json").read_text(encoding="utf-8"))
    tasks, arms, models = doc["tasks"], doc["arms"], doc["models"]
    reps = int(doc["repetitions_per_arm_model"])
    oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))

    DEFAULT_CHALLENGE_RUN_DIR.mkdir(parents=True, exist_ok=True)
    schedule_path = DEFAULT_CHALLENGE_RUN_DIR / "schedule.json"
    ckpt_path = DEFAULT_CHALLENGE_RUN_DIR / "checkpoint.jsonl"

    schedule: List[Tuple[str, str, str, int]] = [
        (m, a, t["id"], r) for t in tasks for m in models for a in arms for r in range(reps)
    ]
    rng = np.random.default_rng(SCHEDULE_SEED)
    order = [schedule[int(i)] for i in rng.permutation(len(schedule))]
    if not schedule_path.exists():
        schedule_path.write_text(json.dumps({"seed": SCHEDULE_SEED, "order": order}, indent=2) + "\n", encoding="utf-8")
    else:
        order = [tuple(x) for x in json.loads(schedule_path.read_text(encoding="utf-8"))["order"]]

    completed: Dict[Tuple[str, str, str, int], Dict[str, Any]] = {}
    if ckpt_path.exists():
        for line in ckpt_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                completed[(rec["model"], rec["arm"], rec["task_id"], int(rec["rep"]))] = rec

    task_map = {t["id"]: t for t in tasks}
    pending = [it for it in order if it not in completed]
    lock = threading.Lock()
    running_cost = sum(float(rec.get("total_cost_usd") or 0.0) for rec in completed.values())
    budget_exhausted = running_cost >= AGGREGATE_BUDGET_USD

    print(
        f"Experiment 2 start: total={len(order)}, done={len(completed)}, "
        f"pending={len(pending)}, current_cost=${running_cost:.2f}",
        flush=True,
    )

    def _work(item: Tuple[str, str, str, int]) -> Dict[str, Any] | None:
        nonlocal running_cost, budget_exhausted
        m, a, tid, r = item
        with lock:
            if budget_exhausted or running_cost >= AGGREGATE_BUDGET_USD:
                budget_exhausted = True
                return None
        rec = execute_trial(
            task_map[tid], a, m, int(r), env_paths[a],
            DEFAULT_DATA_DIR, DEFAULT_CHALLENGE_RUN_DIR, oracles[tid],
        )
        with lock:
            completed[(m, a, tid, int(r))] = rec
            running_cost += float(rec["total_cost_usd"])
            if running_cost >= AGGREGATE_BUDGET_USD:
                budget_exhausted = True
            with ckpt_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            print(
                f"[{len(completed)}/{len(order)}] {m} {a} {tid} r{r}: "
                f"score={rec['score']:.2f} cost=${rec['total_cost_usd']:.3f} "
                f"cum=${running_cost:.2f} subtype={rec['subtype']}",
                flush=True,
            )
        return rec

    if pending and not budget_exhausted:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_work, it) for it in pending]
            for fut in as_completed(futs):
                fut.result()

    all_trials = [completed[it] for it in order if it in completed]
    verify_all_frozen_digests()
    report = _build_report(all_trials, tasks, models, arms, digests, budget_exhausted)
    DEFAULT_CHALLENGE_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_CHALLENGE_RESULTS.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"CHALLENGE_DONE: completed={len(all_trials)}/{len(order)} "
        f"total_cost=${report['metadata']['total_cost_usd']:.2f} "
        f"pooled_means={report['pooled']['means']}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--max-workers", type=int, default=3)
    args = parser.parse_args()
    if args.smoke:
        run_smoke()
    elif args.run:
        run_confirmatory(max_workers=args.max_workers)
    else:
        parser.error("Specify --smoke or --run")


if __name__ == "__main__":
    main()
