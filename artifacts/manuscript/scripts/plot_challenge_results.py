"""Post-hoc diagnostic analysis and Figure 6 for Experiment 2 (Challenge Benchmark)."""
from __future__ import annotations

import json
import pathlib
import sys
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
CHALLENGE_DIR = pathlib.Path(__file__).resolve().parent / "challenge"
if str(CHALLENGE_DIR) not in sys.path:
    sys.path.insert(0, str(CHALLENGE_DIR))

from challenge_scorer import exact_paired_sign_flip_2n, holm_adjust  # noqa: E402


def _sum_tokens(trials: List[Dict[str, Any]]) -> Dict[str, int]:
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "cache_read_tokens", "output_tokens", "thinking_tokens")
    totals = {k: 0 for k in keys}
    for tr in trials:
        u = tr.get("usage") or {}
        for k in keys:
            totals[k] += int(u.get(k) or 0)
    totals["total_all"] = sum(totals.values())
    return totals


def main() -> None:
    res_path = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
    data = json.loads(res_path.read_text(encoding="utf-8"))
    trials: List[Dict[str, Any]] = data["trials"]
    tasks_doc = json.loads((CHALLENGE_DIR / "challenge_tasks.json").read_text(encoding="utf-8"))
    tasks = tasks_doc["tasks"]
    task_ids = [t["id"] for t in tasks]
    models = tasks_doc["models"]
    arms = tasks_doc["arms"]

    # 1. Per-model x per-arm resource & secondary contrasts
    resource_summary: Dict[str, Any] = {}
    secondary_contrasts: Dict[str, Any] = {}
    for m in models:
        resource_summary[m] = {}
        secondary_contrasts[m] = {}
        sub_m = [tr for tr in trials if tr["model"] == m]
        for a in arms:
            sub = [tr for tr in sub_m if tr["arm"] == a]
            resource_summary[m][a] = {
                "n_trials": len(sub),
                "mean_score": float(np.mean([tr["score"] for tr in sub])),
                "json_completion_rate": float(np.mean([1.0 if tr["parse_error"] is None else 0.0 for tr in sub])),
                "timeouts": sum(1 for tr in sub if tr["timed_out"]),
                "total_cost_usd": float(sum(tr["total_cost_usd"] for tr in sub)),
                "mean_cost_usd": float(np.mean([tr["total_cost_usd"] for tr in sub])),
                "mean_elapsed_s": float(np.mean([tr["elapsed_s"] for tr in sub])),
                "mean_turns": float(np.mean([tr["num_turns"] or 0 for tr in sub])),
                "tokens": _sum_tokens(sub),
            }
        for metric, key in [("cost_usd", "total_cost_usd"), ("elapsed_s", "elapsed_s")]:
            vecs = {
                a: np.array([float(np.mean([tr[key] for tr in sub_m if tr["arm"] == a and tr["task_id"] == tid])) for tid in task_ids])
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
            secondary_contrasts[m][metric] = cs

    # 2. Per-task accuracy matrix (12 x 3)
    per_task_matrix: Dict[str, Dict[str, float]] = {}
    for tid in task_ids:
        per_task_matrix[tid] = {
            m: float(np.mean([tr["score"] for tr in trials if tr["task_id"] == tid and tr["model"] == m]))
            for m in models
        }

    # 3. Non-timeout failure diagnostics
    non_timeout_failures: Dict[str, int] = {}
    for tr in trials:
        if tr["score"] < 1.0 and not tr["timed_out"]:
            k = f"{tr['task_id']}:{tr['model']}:{tr['arm']}"
            non_timeout_failures[k] = non_timeout_failures.get(k, 0) + 1

    ch12_pass = sum(1 for tr in trials if tr["task_id"] == "CH12" and tr["score"] == 1.0)
    ch12_total = sum(1 for tr in trials if tr["task_id"] == "CH12")

    analysis = {
        "metadata": data["metadata"],
        "pooled": data["pooled"],
        "per_model": data["per_model"],
        "per_stratum_by_model": data["per_stratum_by_model"],
        "resource_summary": resource_summary,
        "secondary_contrasts": secondary_contrasts,
        "per_task_matrix": per_task_matrix,
        "non_timeout_failures": non_timeout_failures,
        "ch12_reproducibility": {"passed": ch12_pass, "total": ch12_total},
    }
    out_json = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_analysis.json"
    out_json.write_text(json.dumps(analysis, indent=2) + "\n", encoding="utf-8")

    # 4. Plot 3-panel Figure 6
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 3.9), constrained_layout=True)

    # Panel A: Accuracy across models & pooled
    groups = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium", "Pooled"]
    g_labels = ["Sonnet 5.5", "Haiku 5.5", "Gemini 4\nCarbon", "Pooled\n(n=12 tasks)"]
    x = np.arange(len(groups))
    w = 0.25
    colors = {"C0": "#7f7f7f", "C1": "#377eb8", "C2": "#1b9e77"}
    for idx_a, arm in enumerate(arms):
        vals = [data["per_model"][m]["means"][arm] for m in models] + [data["pooled"]["means"][arm]]
        axes[0].bar(x + (idx_a - 1) * w, vals, width=w, label=arm, color=colors[arm])
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(g_labels, fontsize=8)
    axes[0].set_ylim(0.0, 1.18)
    axes[0].set_ylabel("Mean task accuracy")
    axes[0].set_title("A. Exp. 2 Accuracy (p_holm = 1.0)")
    axes[0].legend(frameon=False, fontsize=8, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.01))

    # Panel B: Mean elapsed time & Anthropic cost
    mx = np.arange(len(models))
    m_short = ["Sonnet 5.5", "Haiku 5.5", "Gemini 4\nCarbon"]
    for idx_a, arm in enumerate(arms):
        times_v = [resource_summary[m][arm]["mean_elapsed_s"] for m in models]
        axes[1].bar(mx + (idx_a - 1) * w, times_v, width=w, label=arm, color=colors[arm])
    axes[1].axhline(300.0, color="#b22222", linestyle="--", linewidth=1.0, label="300 s cap")
    axes[1].set_xticks(mx)
    axes[1].set_xticklabels(m_short, fontsize=8)
    axes[1].set_ylim(0.0, 360.0)
    axes[1].set_ylabel("Mean elapsed time / trial (s)")
    axes[1].set_title("B. Runtime & Gemini Timeout Overhead")
    axes[1].legend(
        frameon=False,
        fontsize=7.5,
        loc="upper center",
        ncol=4,
        bbox_to_anchor=(0.5, 1.01),
        columnspacing=0.8,
        handletextpad=0.35,
    )

    # Panel C: Per-task heatmap (12 x 3)
    mat = np.array([[per_task_matrix[tid][m] for m in models] for tid in task_ids])
    im = axes[2].imshow(mat, aspect="auto", cmap="YlGnBu", vmin=0.0, vmax=1.0)
    axes[2].set_xticks(range(len(models)))
    axes[2].set_xticklabels(["Sonnet", "Haiku", "Gemini"], fontsize=8)
    axes[2].set_yticks(range(len(task_ids)))
    axes[2].set_yticklabels(task_ids, fontsize=7.5)
    for r_i in range(len(task_ids)):
        for c_i in range(len(models)):
            v = mat[r_i, c_i]
            axes[2].text(c_i, r_i, f"{v:.2f}", ha="center", va="center",
                         color=("white" if v > 0.65 else "black"), fontsize=6.5)
    axes[2].set_title("C. Per-Task Accuracy (No Ceiling)")
    fig.colorbar(im, ax=axes[2], shrink=0.82)

    fig_dir = REPO_ROOT / "artifacts" / "manuscript" / "figures"
    fig.savefig(fig_dir / "fig6_challenge_benchmark.png", dpi=200)
    fig.savefig(fig_dir / "fig6_challenge_benchmark.pdf")
    plt.close(fig)
    print(json.dumps({
        "pooled": data["pooled"],
        "ch12_reproducibility": analysis["ch12_reproducibility"],
        "non_timeout_failures": non_timeout_failures,
        "secondary_contrasts_sonnet_cost": secondary_contrasts["claude-sonnet-5-5"]["cost_usd"],
        "secondary_contrasts_haiku_cost": secondary_contrasts["claude-haiku-5-5"]["cost_usd"],
    }, indent=2))


if __name__ == "__main__":
    main()
