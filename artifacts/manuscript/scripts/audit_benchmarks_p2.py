"""Deep methodological audit of Experiment 1 and Experiment 2 frozen benchmark results (p2.0)."""
from __future__ import annotations

import hashlib
import json
import pathlib
from collections import Counter, defaultdict

import numpy as np
from statsmodels.stats.multitest import multipletests

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
EXP1_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
EXP1_ANALYSIS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_analysis.json"
EXP1_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json"
EXP2_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
EXP2_ANALYSIS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_analysis.json"
EXP2_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json"
OUT_PATH = REPO_ROOT / "artifacts" / "manuscript" / "results" / "benchmark_methodological_audit_p2.json"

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


def exact_sign_flip_2n(diffs: np.ndarray) -> dict:
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    obs = float(np.mean(d))
    ints = np.arange(1 << n, dtype=np.uint32)[:, None]
    signs = 2.0 * ((ints >> np.arange(n, dtype=np.uint32)) & 1).astype(float) - 1.0
    null_means = (signs @ d) / n
    p_exact = float(np.sum(np.abs(null_means) >= abs(obs) - 1e-15) / (1 << n))
    nz = int(np.sum(np.abs(d) > 1e-12))
    min_attainable_p = float(2.0 ** (-(nz - 1))) if nz > 0 else 1.0
    return {
        "mean_diff": obs,
        "p_exact": p_exact,
        "n_tasks": n,
        "n_nonzero_tasks": nz,
        "min_attainable_two_sided_p": min_attainable_p,
    }


def main() -> None:
    exp1_res = json.loads(EXP1_RESULTS.read_text(encoding="utf-8"))
    exp1_ana = json.loads(EXP1_ANALYSIS.read_text(encoding="utf-8"))
    exp1_tasks = json.loads(EXP1_TASKS.read_text(encoding="utf-8"))["tasks"]
    exp2_res = json.loads(EXP2_RESULTS.read_text(encoding="utf-8"))
    exp2_ana = json.loads(EXP2_ANALYSIS.read_text(encoding="utf-8"))
    exp2_tasks = json.loads(EXP2_TASKS.read_text(encoding="utf-8"))["tasks"]

    expected_sha = exp2_ana["metadata"]["frozen_sha256"]
    actual_sha = {k: sha256_file(p) for k, p in FROZEN_FILES.items()}
    if actual_sha != expected_sha:
        raise RuntimeError("Frozen SHA-256 mismatch!")

    # 1. Exp 1 T04 & T09 deep audits
    t1_trials = exp1_res["trials"]
    t04_rows = []
    for tr in sorted((t for t in t1_trials if t["task_id"] == "T04"), key=lambda x: (x["arm"], x["rep"])):
        out = tr.get("output") or {}
        t04_rows.append({
            "arm": tr["arm"],
            "rep": tr["rep"],
            "score": tr["score"],
            "sink_channel": out.get("sink_channel"),
            "onset_ms": out.get("onset_ms"),
            "dims": tr.get("dimensions"),
        })

    t09_rows = []
    for tr in sorted((t for t in t1_trials if t["task_id"] == "T09"), key=lambda x: (x["arm"], x["rep"])):
        out = tr.get("output") or {}
        t09_rows.append({
            "arm": tr["arm"],
            "rep": tr["rep"],
            "score": tr["score"],
            "n_clusters": out.get("n_clusters"),
            "min_cluster_p": out.get("min_cluster_p"),
            "dims": tr.get("dimensions"),
        })

    # Exp 1 exact sign-flip attainability & supplementary sensitivity (T04-corrected & T09-null-retention)
    t1_ids = [t["id"] for t in exp1_tasks]
    arms = ["C0", "C1", "C2"]
    task_means_frozen = {
        arm: np.array([np.mean([tr["score"] for tr in t1_trials if tr["task_id"] == tid and tr["arm"] == arm]) for tid in t1_ids])
        for arm in arms
    }
    all_1_tasks = [
        tid for idx, tid in enumerate(t1_ids)
        if all(abs(task_means_frozen[a][idx] - 1.0) < 1e-12 for a in arms)
    ]
    tied_tasks = [
        tid for idx, tid in enumerate(t1_ids)
        if len({round(float(task_means_frozen[a][idx]), 6) for a in arms}) == 1
    ]

    exp1_attainability = {}
    for name, a1, a2 in [("C2_vs_C0", "C2", "C0"), ("C1_vs_C0", "C1", "C0"), ("C2_vs_C1", "C2", "C1")]:
        exp1_attainability[name] = exact_sign_flip_2n(task_means_frozen[a1] - task_means_frozen[a2])

    # Supplementary: T04 sink_channel=12 passes (1.0) and T09 valid null retention passes (1.0)
    task_means_t04_corr = {a: task_means_frozen[a].copy() for a in arms}
    t04_idx = t1_ids.index("T04")
    t09_idx = t1_ids.index("T09")
    for a in arms:
        task_means_t04_corr[a][t04_idx] = 1.0  # all 9 trials recovered sink_channel=12
    task_means_t04_t09_corr = {a: task_means_t04_corr[a].copy() for a in arms}
    task_means_t04_t09_corr["C0"][t09_idx] = 1.0  # C0 retained null (p ~ 0.51-0.52 >= 0.05)

    exp1_supp_t04 = {
        "means": {a: float(np.mean(task_means_t04_corr[a])) for a in arms},
        "C2_vs_C0": exact_sign_flip_2n(task_means_t04_corr["C2"] - task_means_t04_corr["C0"]),
    }
    exp1_supp_t04_t09 = {
        "means": {a: float(np.mean(task_means_t04_t09_corr[a])) for a in arms},
        "C2_vs_C0": exact_sign_flip_2n(task_means_t04_t09_corr["C2"] - task_means_t04_t09_corr["C0"]),
    }

    # 2. Exp 2 non-timeout partial-score audit & 12 x 9 Model x Arm matrix
    t2_trials = exp2_res["trials"]
    t2_ids = [t["id"] for t in exp2_tasks]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]

    non_timeout_partials = []
    dim_failure_counts: dict[str, Counter] = defaultdict(Counter)
    for tr in t2_trials:
        if not tr.get("timed_out") and float(tr["score"]) < 1.0:
            failed_dims = [k for k, v in (tr.get("dimensions") or {}).items() if float(v) < 1.0]
            for d in failed_dims:
                dim_failure_counts[tr["task_id"]][d] += 1
            non_timeout_partials.append({
                "task_id": tr["task_id"],
                "model": tr["model"],
                "arm": tr["arm"],
                "rep": tr["rep"],
                "score": float(tr["score"]),
                "failed_dims": failed_dims,
                "dimensions": tr.get("dimensions"),
            })

    matrix_12x9 = {}
    for tid in t2_ids:
        matrix_12x9[tid] = {}
        for m in models:
            matrix_12x9[tid][m] = {}
            for a in arms:
                sub = [tr for tr in t2_trials if tr["task_id"] == tid and tr["model"] == m and tr["arm"] == a]
                matrix_12x9[tid][m][a] = {
                    "mean_accuracy": float(np.mean([tr["score"] for tr in sub])),
                    "n_timeouts": int(sum(1 for tr in sub if tr.get("timed_out"))),
                    "n_trials": len(sub),
                }

    # 3. Exp 2 multiplicity-family sensitivity (18-contrast and 12-contrast Anthropic-only Holm)
    sec = exp2_ana["secondary_contrasts"]
    family_18 = []
    for m in models:
        for metric in ("cost_usd", "elapsed_s"):
            for c in ("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"):
                family_18.append({
                    "model": m,
                    "metric": metric,
                    "contrast": c,
                    "p_exact": float(sec[m][metric][c]["p_exact"]),
                    "p_holm_within3": float(sec[m][metric][c]["p_holm"]),
                })
    _, adj18, _, _ = multipletests([r["p_exact"] for r in family_18], method="holm")
    for r, p18 in zip(family_18, adj18):
        r["p_holm_family18"] = float(p18)

    family_12_anth = [r for r in family_18 if r["model"] != "gemini-4-carbon-medium"]
    _, adj12, _, _ = multipletests([r["p_exact"] for r in family_12_anth], method="holm")
    for r, p12 in zip(family_12_anth, adj12):
        r["p_holm_anthropic12"] = float(p12)

    # 4. Task-alignment classification
    exp1_alignment = {
        "A_single_op_and_B_composite_method_general": ["T01", "T02", "T03", "T04", "T05", "T06", "T07", "T08", "T09", "T10", "T11"],
        "C_refusal_and_null_safeguards": ["T12", "T13", "T14", "T15"],
        "D_neutral_non_jnwb": ["T16", "T17", "T18"],
    }
    exp2_alignment = {
        "method_general_multistage_nwb_stats": ["CH01", "CH02", "CH03", "CH06", "CH07", "CH08", "CH09"],
        "jnwb_specific_laminar_or_contract_audit": ["CH04", "CH05", "CH10"],
        "neutral_and_reproducibility": ["CH11", "CH12"],
    }

    out = {
        "frozen_sha256_verified": True,
        "exp1_audit": {
            "t04_trials": t04_rows,
            "t09_trials": t09_rows,
            "n_all_1_tasks": len(all_1_tasks),
            "all_1_tasks": all_1_tasks,
            "n_tied_tasks": len(tied_tasks),
            "tied_tasks": tied_tasks,
            "exact_sign_flip_attainability": exp1_attainability,
            "supplementary_t04_corrected": exp1_supp_t04,
            "supplementary_t04_and_t09_null_retained": exp1_supp_t04_t09,
        },
        "exp2_audit": {
            "n_non_timeout_partial_trials": len(non_timeout_partials),
            "dim_failure_counts_by_task": {k: dict(v) for k, v in sorted(dim_failure_counts.items())},
            "non_timeout_partial_trials": non_timeout_partials,
            "matrix_12x9": matrix_12x9,
            "multiplicity_family_18": family_18,
            "multiplicity_family_12_anthropic": family_12_anth,
        },
        "task_alignment_classification": {
            "exp1": exp1_alignment,
            "exp2": exp2_alignment,
        },
    }
    OUT_PATH.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH}")
    print("Exp1 T04 trials:", len(t04_rows), "T09 trials:", len(t09_rows), "tied_tasks:", len(tied_tasks))
    print("Exp2 non-timeout partial trials:", len(non_timeout_partials), "dims:", {k: dict(v) for k, v in sorted(dim_failure_counts.items())})


if __name__ == "__main__":
    main()
