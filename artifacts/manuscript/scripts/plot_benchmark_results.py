"""Post-hoc diagnostic analysis and Figure 5 generation for the C0/C1/C2 benchmark."""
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
BENCH_DIR = pathlib.Path(__file__).resolve().parent / "benchmark"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from scorer import holm_bonferroni, paired_sign_flip_test  # noqa: E402


def _total_tokens(usage: Dict[str, Any]) -> Dict[str, int]:
    inp = int(usage.get("input_tokens") or 0)
    cc = int(usage.get("cache_creation_input_tokens") or 0)
    cr = int(usage.get("cache_read_input_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    return {
        "input_tokens": inp,
        "cache_creation_input_tokens": cc,
        "cache_read_input_tokens": cr,
        "output_tokens": out,
        "total_tokens_all": inp + cc + cr + out,
    }


def main() -> None:
    res_path = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
    data = json.loads(res_path.read_text(encoding="utf-8"))
    trials: List[Dict[str, Any]] = data["trials"]
    tasks_doc = json.loads((BENCH_DIR / "tasks.json").read_text(encoding="utf-8"))
    task_ids = [t["id"] for t in tasks_doc["tasks"]]

    # 1. Full resource accounting per arm (including cache tokens)
    resource_accounting: Dict[str, Any] = {}
    for arm in ("C0", "C1", "C2"):
        sub = [tr for tr in trials if tr["arm"] == arm]
        tok_sums = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 0, "total_tokens_all": 0}
        for tr in sub:
            t_dict = _total_tokens(tr.get("usage") or {})
            for k, v in t_dict.items():
                tok_sums[k] += v
        resource_accounting[arm] = {
            "n_trials": len(sub),
            "json_completion_rate": float(np.mean([1.0 if tr["parse_error"] is None else 0.0 for tr in sub])),
            "mean_score": float(np.mean([tr["score"] for tr in sub])),
            "total_cost_usd": float(sum(tr["total_cost_usd"] for tr in sub)),
            "mean_cost_usd": float(np.mean([tr["total_cost_usd"] for tr in sub])),
            "mean_elapsed_s": float(np.mean([tr["elapsed_s"] for tr in sub])),
            "mean_turns": float(np.mean([tr["num_turns"] or 0 for tr in sub])),
            "mean_tool_calls": float(np.mean([tr["tool_calls"] for tr in sub])),
            "tokens": tok_sums,
        }

    # 2. Task-clustered paired sign-flip contrasts for cost, elapsed_s, tool_calls
    secondary_contrasts: Dict[str, Any] = {}
    for metric, key in [("cost_usd", "total_cost_usd"), ("elapsed_s", "elapsed_s"), ("tool_calls", "tool_calls")]:
        arm_vecs = {
            arm: np.array([
                float(np.mean([tr[key] for tr in trials if tr["arm"] == arm and tr["task_id"] == tid]))
                for tid in task_ids
            ])
            for arm in ("C0", "C1", "C2")
        }
        c_dict = {
            "C2_vs_C0": paired_sign_flip_test(arm_vecs["C2"] - arm_vecs["C0"]),
            "C1_vs_C0": paired_sign_flip_test(arm_vecs["C1"] - arm_vecs["C0"]),
            "C2_vs_C1": paired_sign_flip_test(arm_vecs["C2"] - arm_vecs["C1"]),
        }
        raw_ps = [c_dict[k]["p_value"] for k in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1")]
        for k, padj in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), holm_bonferroni(raw_ps)):
            c_dict[k]["p_holm"] = padj
        secondary_contrasts[metric] = c_dict

    # 3. Transparent breakdown of all non-1.0 trials
    non_perfect = [tr for tr in trials if tr["score"] < 1.0]
    failure_categories = {
        "T04_onset_oracle_nan": sum(1 for tr in non_perfect if tr["task_id"] == "T04"),
        "T09_c0_cluster_threshold": sum(1 for tr in non_perfect if tr["task_id"] == "T09" and tr["arm"] == "C0"),
        "execution_missing_result_json": sum(1 for tr in non_perfect if tr["parse_error"] is not None),
    }

    analysis = {
        "metadata": data["metadata"],
        "arm_overall_means": data["arm_overall_means"],
        "primary_accuracy_contrasts": data["contrasts"],
        "per_stratum_means": data["per_stratum_means"],
        "resource_accounting": resource_accounting,
        "secondary_contrasts": secondary_contrasts,
        "non_perfect_count": len(non_perfect),
        "failure_categories": failure_categories,
    }
    out_json = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_analysis.json"
    out_json.write_text(json.dumps(analysis, indent=2) + "\n", encoding="utf-8")

    # 4. Plot 3-panel Figure 5
    fig, axes = plt.subplots(1, 3, figsize=(11.8, 3.8), constrained_layout=True)

    # Panel A: Accuracy by stratum + overall
    strata_keys = ["A_single_op", "B_composite", "C_refusal_null", "D_neutral"]
    strata_labels = ["Single\nOp (n=6)", "Composite\n(n=5)", "Refusal/\nNull (n=4)", "Neutral\n(n=3)", "Overall\n(n=18)"]
    x = np.arange(len(strata_labels))
    w = 0.25
    colors = {"C0": "#7f7f7f", "C1": "#377eb8", "C2": "#1b9e77"}
    for idx_a, arm in enumerate(["C0", "C1", "C2"]):
        vals = [data["per_stratum_means"][s][arm] for s in strata_keys] + [data["arm_overall_means"][arm]]
        axes[0].bar(x + (idx_a - 1) * w, vals, width=w, label=arm, color=colors[arm])
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(strata_labels, fontsize=7.5)
    axes[0].set_ylim(0.0, 1.18)
    axes[0].set_ylabel("Mean task score")
    axes[0].set_title("A. Accuracy by Stratum (p_holm = 1.0)")
    axes[0].legend(frameon=False, fontsize=8, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.01))

    # Panel B: Mean cost vs tool calls
    arms = ["C0", "C1", "C2"]
    costs = [resource_accounting[a]["mean_cost_usd"] for a in arms]
    tools = [resource_accounting[a]["mean_tool_calls"] for a in arms]
    bx = np.arange(len(arms))
    ax_b2 = axes[1].twinx()
    b1 = axes[1].bar(bx - 0.16, costs, width=0.32, color="#d95f02", label="Cost (USD)")
    b2 = ax_b2.bar(bx + 0.16, tools, width=0.32, color="#7570b3", label="Tool calls")
    axes[1].set_xticks(bx)
    axes[1].set_xticklabels(arms)
    axes[1].set_ylabel("Mean cost / trial (USD)", color="#d95f02")
    ax_b2.set_ylabel("Mean tool calls / trial", color="#7570b3")
    axes[1].set_ylim(0.0, 0.14)
    ax_b2.set_ylim(0.0, 5.5)
    axes[1].set_title("B. Cost & Tool-Call Trade-Off")
    for bar, val in zip(b1, costs):
        axes[1].text(bar.get_x() + bar.get_width() / 2.0, val + 0.003, f"${val:.3f}", ha="center", fontsize=7.5)

    # Panel C: Breakdown of all 15 non-1.0 trials
    cats = ["T04 Onset\nOracle NaN", "T09 C0\nCluster Def.", "Exec. Missing\nresult.json"]
    cat_vals = [
        failure_categories["T04_onset_oracle_nan"],
        failure_categories["T09_c0_cluster_threshold"],
        failure_categories["execution_missing_result_json"],
    ]
    axes[2].bar(range(len(cats)), cat_vals, color=["#e6ab02", "#e41a1c", "#984ea3"])
    for idx_c, v in enumerate(cat_vals):
        axes[2].text(idx_c, v + 0.2, str(v), ha="center", fontsize=8.5)
    axes[2].set_xticks(range(len(cats)))
    axes[2].set_xticklabels(cats, fontsize=8)
    axes[2].set_ylim(0, 11)
    axes[2].set_ylabel("Trial count (out of 162)")
    axes[2].set_title("C. All 15 Non-1.0 Trials (C2=0 exec fail)")

    fig_dir = REPO_ROOT / "artifacts" / "manuscript" / "figures"
    fig.savefig(fig_dir / "fig5_agentic_benchmark.png", dpi=200)
    fig.savefig(fig_dir / "fig5_agentic_benchmark.pdf")
    plt.close(fig)
    print(json.dumps(analysis, indent=2))


if __name__ == "__main__":
    main()
