"""Read-only exploratory diagnostic for Experiment 2 estimands and unrounded resource deltas."""
from __future__ import annotations

import hashlib
import json
import pathlib
from collections import defaultdict

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
RESULTS_PATH = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
ANALYSIS_PATH = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_analysis.json"
OUT_PATH = REPO_ROOT / "artifacts" / "manuscript" / "results" / "exploratory_exp2_diagnostics.json"

FROZEN_FILES = {
    "tasks.json": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json",
    "generate_benchmark_data.py": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "generate_benchmark_data.py",
    "scorer.py": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "scorer.py",
    "run_benchmark.py": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "run_benchmark.py",
    "challenge_tasks.json": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json",
    "generate_challenge_data.py": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "generate_challenge_data.py",
    "challenge_scorer.py": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_scorer.py",
    "run_challenge.py": REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "run_challenge.py",
}


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    analysis = json.loads(ANALYSIS_PATH.read_text(encoding="utf-8"))

    expected_sha = analysis["metadata"]["frozen_sha256"]
    actual_sha = {name: sha256_file(path) for name, path in FROZEN_FILES.items()}
    sha_match = actual_sha == expected_sha
    if not sha_match:
        raise RuntimeError(f"Frozen SHA-256 mismatch: {actual_sha} vs {expected_sha}")

    trials = results["trials"]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    arms = ["C0", "C1", "C2"]

    per_model_arm: dict[str, dict[str, dict]] = {}
    resource_deltas: dict[str, dict[str, dict]] = {}

    for model in models:
        per_model_arm[model] = {}
        for arm in arms:
            subset = [t for t in trials if t["model"] == model and t["arm"] == arm]
            n_trials = len(subset)
            timed_out_trials = [t for t in subset if t.get("timed_out")]
            non_timeout_trials = [t for t in subset if not t.get("timed_out")]
            json_completed_trials = [
                t for t in subset if isinstance(t.get("output"), dict) and len(t["output"]) > 0
            ]
            timed_out_with_json = [
                t
                for t in subset
                if t.get("timed_out") and isinstance(t.get("output"), dict) and len(t["output"]) > 0
            ]

            # Task-clustered unconditional mean (primary endpoint)
            by_task_all: dict[str, list[float]] = defaultdict(list)
            for t in subset:
                by_task_all[t["task_id"]].append(float(t["score"]))
            task_means_all = [sum(v) / len(v) for v in by_task_all.values()]
            unconditional_task_mean = sum(task_means_all) / len(task_means_all)

            # Descriptive accuracy conditional on json_completed (selection-biased)
            by_task_json: dict[str, list[float]] = defaultdict(list)
            for t in json_completed_trials:
                by_task_json[t["task_id"]].append(float(t["score"]))
            cond_json_trial_mean = (
                sum(float(t["score"]) for t in json_completed_trials) / len(json_completed_trials)
                if json_completed_trials
                else None
            )
            cond_json_task_mean = (
                sum(sum(v) / len(v) for v in by_task_json.values()) / len(by_task_json)
                if by_task_json
                else None
            )

            # Descriptive accuracy conditional on non_timeout (selection-biased)
            by_task_nt: dict[str, list[float]] = defaultdict(list)
            for t in non_timeout_trials:
                by_task_nt[t["task_id"]].append(float(t["score"]))
            cond_nt_trial_mean = (
                sum(float(t["score"]) for t in non_timeout_trials) / len(non_timeout_trials)
                if non_timeout_trials
                else None
            )
            cond_nt_task_mean = (
                sum(sum(v) / len(v) for v in by_task_nt.values()) / len(by_task_nt)
                if by_task_nt
                else None
            )

            res_entry = analysis["resource_summary"][model][arm]
            per_model_arm[model][arm] = {
                "n_trials": n_trials,
                "n_timed_out": len(timed_out_trials),
                "timeout_rate": len(timed_out_trials) / n_trials,
                "n_non_timeout": len(non_timeout_trials),
                "non_timeout_rate": len(non_timeout_trials) / n_trials,
                "n_json_completed": len(json_completed_trials),
                "json_completion_rate": len(json_completed_trials) / n_trials,
                "n_timed_out_with_json": len(timed_out_with_json),
                "unconditional_task_mean_accuracy": unconditional_task_mean,
                "conditional_on_json_completion": {
                    "exploratory_descriptive_selection_biased": True,
                    "n_completed_trials": len(json_completed_trials),
                    "n_tasks_with_completion": len(by_task_json),
                    "trial_mean_accuracy": cond_json_trial_mean,
                    "task_mean_accuracy": cond_json_task_mean,
                },
                "conditional_on_non_timeout": {
                    "exploratory_descriptive_selection_biased": True,
                    "n_non_timeout_trials": len(non_timeout_trials),
                    "n_tasks_with_non_timeout": len(by_task_nt),
                    "trial_mean_accuracy": cond_nt_trial_mean,
                    "task_mean_accuracy": cond_nt_task_mean,
                },
                "total_cost_usd": res_entry["total_cost_usd"] if model != "gemini-4-carbon-medium" else None,
                "mean_cost_usd": res_entry["mean_cost_usd"] if model != "gemini-4-carbon-medium" else None,
                "mean_elapsed_s": res_entry["mean_elapsed_s"],
                "mean_turns": res_entry["mean_turns"],
                "tokens_total_all": res_entry["tokens"]["total_all"],
                "thinking_tokens": res_entry["tokens"]["thinking_tokens"],
            }

        # Exact unrounded percentage deltas
        def pct_delta(new: float, old: float) -> float:
            return (new - old) / old * 100.0

        r_c0 = per_model_arm[model]["C0"]
        r_c1 = per_model_arm[model]["C1"]
        r_c2 = per_model_arm[model]["C2"]

        resource_deltas[model] = {
            "C2_vs_C1": {
                "cost_usd_pct": (
                    pct_delta(r_c2["total_cost_usd"], r_c1["total_cost_usd"])
                    if model != "gemini-4-carbon-medium"
                    else None
                ),
                "elapsed_s_pct": pct_delta(r_c2["mean_elapsed_s"], r_c1["mean_elapsed_s"]),
                "tokens_total_pct": pct_delta(r_c2["tokens_total_all"], r_c1["tokens_total_all"]),
            },
            "C2_vs_C0": {
                "cost_usd_pct": (
                    pct_delta(r_c2["total_cost_usd"], r_c0["total_cost_usd"])
                    if model != "gemini-4-carbon-medium"
                    else None
                ),
                "elapsed_s_pct": pct_delta(r_c2["mean_elapsed_s"], r_c0["mean_elapsed_s"]),
                "tokens_total_pct": pct_delta(r_c2["tokens_total_all"], r_c0["tokens_total_all"]),
            },
        }

    out = {
        "note": "Read-only exploratory diagnostic derived from frozen challenge_benchmark_results.json and challenge_benchmark_analysis.json. Primary endpoint remains unconditional task-clustered accuracy.",
        "frozen_sha256_verified": sha_match,
        "frozen_sha256": actual_sha,
        "per_model_arm": per_model_arm,
        "unrounded_resource_deltas_pct": resource_deltas,
    }
    OUT_PATH.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} (frozen_sha256_verified={sha_match})")


if __name__ == "__main__":
    main()
