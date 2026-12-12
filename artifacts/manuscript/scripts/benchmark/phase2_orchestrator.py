"""Non-invasive Phase 2 orchestrator for the frozen C0/C1/C2 agentic benchmark.

Leaves all four frozen protocol files untouched and verifies their SHA-256 digests
before and after execution.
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

BENCH_DIR = pathlib.Path(__file__).resolve().parent
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from run_benchmark import (  # noqa: E402
    DEFAULT_DATA_DIR,
    DEFAULT_ORACLE_PATH,
    REPO_ROOT,
    build_prompt,
    setup_isolated_envs,
    summarize_results,
)
from scorer import score_trial  # noqa: E402

FROZEN_SHA256 = {
    "tasks.json": "7519a667806f930187bb54cb8f7f2bf4f1049ba5cdb5367cd672e2dd568588ee",
    "generate_benchmark_data.py": "86aa67f1aaa98ffc874614de8367d18eb7626deacf1ff73bdb8f16dda8bdc5cf",
    "scorer.py": "5bbc358076ce008399e7cedd1d207b0f552f48713e75415ab056b40a2baf0450",
    "run_benchmark.py": "68f6ef1b6616c7887bac64c733729ee1f8a4288afc0bcc3ce88b91002ffd36fd",
}

SYSTEM_PROMPT = (
    "You are a computational neuroscientist. Execute the task using only the "
    "specified Python interpreter and files. Write the requested JSON file accurately."
)
DEFAULT_SMOKE_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_smoke")
DEFAULT_PHASE2_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_phase2")
DEFAULT_RESULTS_PATH = (
    REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
)
SCHEDULE_SEED = 20261212
MAX_TURNS = 12
PER_TRIAL_BUDGET_USD = 1.00
AGGREGATE_BUDGET_USD = 200.00
TIMEOUT_S = 240


def verify_frozen_digests() -> Dict[str, str]:
    actual: Dict[str, str] = {}
    for fname, expected in FROZEN_SHA256.items():
        digest = hashlib.sha256((BENCH_DIR / fname).read_bytes()).hexdigest()
        if digest != expected:
            raise RuntimeError(
                f"Frozen protocol digest mismatch for {fname}: expected {expected}, got {digest}"
            )
        actual[fname] = digest
    return actual


def verify_env_isolation(env_paths: Dict[str, str]) -> Dict[str, Any]:
    """Verify C0 cannot import jnwb while C1 and C2 import jnwb==0.3.0."""
    env = _scrubbed_env()
    c0_proc = subprocess.run(
        [env_paths["C0"], "-c", "import jnwb"],
        cwd="/tmp",
        env=env,
        capture_output=True,
        text=True,
    )
    if c0_proc.returncode == 0:
        raise RuntimeError("Isolation failure: C0 python imported jnwb")

    versions: Dict[str, str] = {}
    for arm in ("C1", "C2"):
        proc = subprocess.run(
            [env_paths[arm], "-c", "import jnwb; print(jnwb.__version__)"],
            cwd="/tmp",
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        ver = proc.stdout.strip()
        if ver != "0.3.0":
            raise RuntimeError(f"Expected jnwb==0.3.0 in {arm}, got {ver!r}")
        versions[arm] = ver
    return {"C0_jnwb_blocked": True, "versions": versions}


def _scrubbed_env() -> Dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    return env


def resolve_sonnet_model() -> str:
    """Resolve the mutable 'sonnet' alias to an exact pinned model identifier."""
    cmd = [
        "claude",
        "--setting-sources",
        "",
        "--disable-slash-commands",
        "--strict-mcp-config",
        "--print",
        "--model",
        "sonnet",
        "--output-format",
        "json",
        "--max-turns",
        "1",
        "--max-budget-usd",
        "0.10",
        "--system-prompt",
        "You are a concise assistant.",
        "Reply with OK.",
    ]
    proc = subprocess.run(
        cmd,
        cwd="/tmp",
        env=_scrubbed_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    payload = json.loads(proc.stdout)
    model_usage = payload.get("modelUsage") or {}
    if not model_usage:
        raise RuntimeError(f"Could not resolve model ID from modelUsage: {payload}")
    return next(iter(model_usage.keys()))


def _parse_stream_json(raw_stdout: str, arm: str) -> Dict[str, Any]:
    tool_calls = 0
    tool_names: Dict[str, int] = {}
    isolation_violations: List[str] = []
    result_event: Dict[str, Any] = {}
    resolved_models: List[str] = []

    for line in raw_stdout.splitlines():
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
                m_name = msg.get("model")
                if m_name and m_name not in resolved_models:
                    resolved_models.append(m_name)
                for block in msg.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tool_calls += 1
                        tname = str(block.get("name") or "unknown")
                        tool_names[tname] = tool_names.get(tname, 0) + 1
                        inp_str = json.dumps(block.get("input") or {})
                        if arm == "C0" and ("/mnt/e/repos/" in inp_str or "import jnwb" in inp_str):
                            isolation_violations.append(f"C0:{tname}:{inp_str[:120]}")
                        if arm == "C1" and "/skills" in inp_str:
                            isolation_violations.append(f"C1:{tname}:{inp_str[:120]}")
        elif etype == "result":
            result_event = ev

    model_usage = result_event.get("modelUsage") or {}
    if model_usage and not resolved_models:
        resolved_models = list(model_usage.keys())

    return {
        "resolved_model": resolved_models[0] if resolved_models else None,
        "subtype": result_event.get("subtype") or ("error" if result_event.get("is_error") else "unknown"),
        "is_error": bool(result_event.get("is_error")),
        "num_turns": result_event.get("num_turns"),
        "total_cost_usd": float(result_event.get("total_cost_usd") or 0.0),
        "usage": result_event.get("usage") or {},
        "tool_calls": tool_calls,
        "tool_names": tool_names,
        "isolation_violations": isolation_violations,
    }


def execute_trial(
    task: Dict[str, Any],
    arm: str,
    rep: int,
    pinned_model: str,
    python_bin: str,
    data_dir: pathlib.Path,
    run_dir: pathlib.Path,
    oracle: Dict[str, Any],
) -> Dict[str, Any]:
    trial_dir = run_dir / arm / task["id"] / f"rep_{rep}"
    trial_dir.mkdir(parents=True, exist_ok=True)
    out_json = trial_dir / "result.json"
    if out_json.exists():
        out_json.unlink()

    prompt = build_prompt(task, arm, data_dir, out_json, trial_dir, python_bin)
    cmd = [
        "claude",
        "--setting-sources",
        "",
        "--disable-slash-commands",
        "--strict-mcp-config",
        "--print",
        "--model",
        pinned_model,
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
    (trial_dir / "claude_stream.jsonl").write_text(stdout_text, encoding="utf-8")
    if stderr_text:
        (trial_dir / "claude_stderr.log").write_text(stderr_text, encoding="utf-8")

    telemetry = _parse_stream_json(stdout_text, arm)
    if timed_out:
        telemetry["subtype"] = "timeout"

    parsed_out: Dict[str, Any] = {}
    parse_error: str | None = None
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

    if parsed_out:
        score, dims = score_trial(task, parsed_out, oracle)
    else:
        score, dims = 0.0, {"execution_failure": 0.0}

    return {
        "task_id": task["id"],
        "stratum": task["stratum"],
        "arm": arm,
        "rep": rep,
        "pinned_model": pinned_model,
        "resolved_model": telemetry["resolved_model"] or pinned_model,
        "subtype": telemetry["subtype"],
        "is_error": telemetry["is_error"] or timed_out or (returncode != 0),
        "parse_error": parse_error,
        "returncode": returncode,
        "elapsed_s": elapsed_s,
        "num_turns": telemetry["num_turns"],
        "tool_calls": telemetry["tool_calls"],
        "tool_names": telemetry["tool_names"],
        "total_cost_usd": telemetry["total_cost_usd"],
        "usage": telemetry["usage"],
        "isolation_violations": telemetry["isolation_violations"],
        "score": float(score),
        "dimensions": dims,
        "output": parsed_out,
    }


def _build_full_report(
    trials: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    pinned_model: str,
    digests: Dict[str, str],
    budget_exhausted: bool,
) -> Dict[str, Any]:
    base = summarize_results(trials, tasks)
    strata = sorted({t["stratum"] for t in tasks})
    per_stratum: Dict[str, Dict[str, float]] = {}
    for st in strata:
        st_ids = [t["id"] for t in tasks if t["stratum"] == st]
        per_stratum[st] = {
            arm: float(
                np.mean([
                    np.mean([tr["score"] for tr in trials if tr["arm"] == arm and tr["task_id"] == tid])
                    for tid in st_ids
                ])
            )
            for arm in ("C0", "C1", "C2")
        }

    per_task: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        tid = t["id"]
        per_task[tid] = {"stratum": t["stratum"], "title": t["title"]}
        for arm in ("C0", "C1", "C2"):
            sub = [tr for tr in trials if tr["task_id"] == tid and tr["arm"] == arm]
            scores = [tr["score"] for tr in sub]
            per_task[tid][arm] = {
                "mean_score": float(np.mean(scores)) if scores else 0.0,
                "sd_score": float(np.std(scores, ddof=1)) if len(scores) > 1 else 0.0,
                "completion_rate": float(np.mean([1.0 if tr["parse_error"] is None else 0.0 for tr in sub])) if sub else 0.0,
                "mean_cost_usd": float(np.mean([tr["total_cost_usd"] for tr in sub])) if sub else 0.0,
                "mean_elapsed_s": float(np.mean([tr["elapsed_s"] for tr in sub])) if sub else 0.0,
                "mean_tool_calls": float(np.mean([tr["tool_calls"] for tr in sub])) if sub else 0.0,
            }

    rel_eff: Dict[str, Dict[str, Any]] = {}
    for arm in ("C0", "C1", "C2"):
        sub = [tr for tr in trials if tr["arm"] == arm]
        subtypes: Dict[str, int] = {}
        for tr in sub:
            k = str(tr["subtype"])
            subtypes[k] = subtypes.get(k, 0) + 1
        in_tok = sum(int((tr["usage"] or {}).get("input_tokens") or 0) for tr in sub)
        out_tok = sum(int((tr["usage"] or {}).get("output_tokens") or 0) for tr in sub)
        rel_eff[arm] = {
            "n_trials": len(sub),
            "json_completion_rate": float(np.mean([1.0 if tr["parse_error"] is None else 0.0 for tr in sub])) if sub else 0.0,
            "mean_score": float(np.mean([tr["score"] for tr in sub])) if sub else 0.0,
            "total_cost_usd": float(sum(tr["total_cost_usd"] for tr in sub)),
            "mean_cost_usd": float(np.mean([tr["total_cost_usd"] for tr in sub])) if sub else 0.0,
            "mean_elapsed_s": float(np.mean([tr["elapsed_s"] for tr in sub])) if sub else 0.0,
            "mean_turns": float(np.mean([tr["num_turns"] or 0 for tr in sub])) if sub else 0.0,
            "mean_tool_calls": float(np.mean([tr["tool_calls"] for tr in sub])) if sub else 0.0,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "subtypes": subtypes,
            "isolation_violations": sum(len(tr["isolation_violations"]) for tr in sub),
        }

    total_cost = float(sum(tr["total_cost_usd"] for tr in trials))
    total_iso = sum(len(tr["isolation_violations"]) for tr in trials)
    return {
        "metadata": {
            "resolved_model": pinned_model,
            "jnwb_version": "0.3.0",
            "baseline_commit": "9a9e28338fd8f5762d6aa76c8d79eb6138848ff6",
            "frozen_sha256": digests,
            "schedule_seed": SCHEDULE_SEED,
            "max_turns": MAX_TURNS,
            "per_trial_budget_usd": PER_TRIAL_BUDGET_USD,
            "budget_ceiling_usd": AGGREGATE_BUDGET_USD,
            "n_trials_planned": len(tasks) * 3 * 3,
            "n_trials_completed": len(trials),
            "total_cost_usd": total_cost,
            "budget_exhausted": budget_exhausted,
            "isolation_audit_violations": total_iso,
        },
        "arm_overall_means": base["arm_overall_means"],
        "contrasts": base["contrasts"],
        "per_stratum_means": per_stratum,
        "per_task_summary": per_task,
        "reliability_and_efficiency": rel_eff,
        "trials": trials,
    }


def run_smoke() -> None:
    digests = verify_frozen_digests()
    env_paths = setup_isolated_envs()
    iso = verify_env_isolation(env_paths)
    pinned_model = resolve_sonnet_model()
    tasks_doc = json.loads((BENCH_DIR / "tasks.json").read_text(encoding="utf-8"))
    oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))
    t01 = tasks_doc["tasks"][0]

    smoke_trials = []
    for arm in ("C0", "C1", "C2"):
        smoke_trials.append(
            execute_trial(
                t01, arm, 0, pinned_model, env_paths[arm],
                DEFAULT_DATA_DIR, DEFAULT_SMOKE_DIR, oracles.get("T01", {}),
            )
        )
    mean_cost = float(np.mean([tr["total_cost_usd"] for tr in smoke_trials]))
    projected_162 = mean_cost * 162.0
    verify_frozen_digests()
    report = {
        "resolved_model": pinned_model,
        "frozen_digests_ok": True,
        "digests": digests,
        "isolation_check": iso,
        "smoke_trials": [
            {
                "arm": tr["arm"],
                "score": tr["score"],
                "subtype": tr["subtype"],
                "num_turns": tr["num_turns"],
                "tool_calls": tr["tool_calls"],
                "total_cost_usd": tr["total_cost_usd"],
                "elapsed_s": round(tr["elapsed_s"], 2),
                "isolation_violations": tr["isolation_violations"],
                "resolved_model": tr["resolved_model"],
            }
            for tr in smoke_trials
        ],
        "mean_smoke_cost_usd": mean_cost,
        "projected_162_cost_usd": projected_162,
    }
    print(json.dumps(report, indent=2))


def run_confirmatory(max_workers: int = 3) -> None:
    digests = verify_frozen_digests()
    env_paths = setup_isolated_envs()
    verify_env_isolation(env_paths)
    pinned_model = resolve_sonnet_model()

    tasks_doc = json.loads((BENCH_DIR / "tasks.json").read_text(encoding="utf-8"))
    tasks = tasks_doc["tasks"]
    arms = tasks_doc["arms"]
    reps = int(tasks_doc["repetitions_per_arm"])
    oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))

    DEFAULT_PHASE2_DIR.mkdir(parents=True, exist_ok=True)
    schedule_path = DEFAULT_PHASE2_DIR / "schedule.json"
    ckpt_path = DEFAULT_PHASE2_DIR / "checkpoint.jsonl"

    schedule: List[Tuple[str, str, int]] = [
        (arm, t["id"], rep)
        for t in tasks
        for arm in arms
        for rep in range(reps)
    ]
    rng = np.random.default_rng(SCHEDULE_SEED)
    perm = rng.permutation(len(schedule))
    randomized_schedule = [schedule[int(i)] for i in perm]
    if not schedule_path.exists():
        schedule_path.write_text(
            json.dumps({"seed": SCHEDULE_SEED, "pinned_model": pinned_model, "order": randomized_schedule}, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        randomized_schedule = json.loads(schedule_path.read_text(encoding="utf-8"))["order"]

    completed: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    if ckpt_path.exists():
        for line in ckpt_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            completed[(rec["arm"], rec["task_id"], int(rec["rep"]))] = rec

    task_by_id = {t["id"]: t for t in tasks}
    pending = [
        (arm, tid, rep)
        for (arm, tid, rep) in randomized_schedule
        if (arm, tid, int(rep)) not in completed
    ]

    lock = threading.Lock()
    running_cost = sum(float(rec.get("total_cost_usd") or 0.0) for rec in completed.values())
    budget_exhausted = running_cost >= AGGREGATE_BUDGET_USD

    print(
        f"Phase 2 confirmatory start: model={pinned_model}, total={len(randomized_schedule)}, "
        f"already_done={len(completed)}, pending={len(pending)}, current_cost=${running_cost:.2f}",
        flush=True,
    )

    def _worker(item: Tuple[str, str, int]) -> Dict[str, Any] | None:
        nonlocal running_cost, budget_exhausted
        arm, tid, rep = item
        with lock:
            if budget_exhausted or running_cost >= AGGREGATE_BUDGET_USD:
                budget_exhausted = True
                return None
        rec = execute_trial(
            task_by_id[tid], arm, int(rep), pinned_model, env_paths[arm],
            DEFAULT_DATA_DIR, DEFAULT_PHASE2_DIR, oracles.get(tid, {}),
        )
        with lock:
            completed[(arm, tid, int(rep))] = rec
            running_cost += float(rec["total_cost_usd"])
            if running_cost >= AGGREGATE_BUDGET_USD:
                budget_exhausted = True
            with ckpt_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            done_n = len(completed)
            print(
                f"[{done_n}/{len(randomized_schedule)}] {arm} {tid} r{rep}: "
                f"score={rec['score']:.2f} cost=${rec['total_cost_usd']:.3f} "
                f"cum=${running_cost:.2f} subtype={rec['subtype']}",
                flush=True,
            )
        return rec

    if pending and not budget_exhausted:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_worker, item) for item in pending]
            for fut in as_completed(futs):
                fut.result()

    all_trials = [completed[(a, t, int(r))] for (a, t, r) in randomized_schedule if (a, t, int(r)) in completed]
    verify_frozen_digests()
    report = _build_full_report(all_trials, tasks, pinned_model, digests, budget_exhausted)
    DEFAULT_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_RESULTS_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"CONFIRMATORY_DONE: completed={len(all_trials)}/{len(randomized_schedule)} "
        f"total_cost=${report['metadata']['total_cost_usd']:.2f} "
        f"arm_means={report['arm_overall_means']}",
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
