"""Unblind semantic-correctness adjudication verdicts and compute exact sensitivity stats (p3.0).

Clearly separates:
1. Methodological Conformity (preregistered frozen primary)
2. Blinded Scientific Correctness (supplementary sensitivity)
3. Execution Reliability (non-timeout JSON completion rate)
"""
from __future__ import annotations

import json
import pathlib
from collections import Counter

import numpy as np
from statsmodels.stats.multitest import multipletests

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
EXP1_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
EXP1_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json"
EXP2_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
EXP2_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json"

KEY_PATH = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_key.json")
VERDICTS_PATH = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_p3_blinded_verdicts.json")
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "blinded_adjudication_p3.json"


def exact_sign_flip_2n(diffs: np.ndarray, seed: int = 20261213) -> dict:
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    obs = float(np.mean(d))
    ints = np.arange(1 << n, dtype=np.uint32)[:, None]
    signs = 2.0 * ((ints >> np.arange(n, dtype=np.uint32)) & 1).astype(float) - 1.0
    null_means = (signs @ d) / n
    p_exact = float(np.sum(np.abs(null_means) >= abs(obs) - 1e-15) / (1 << n))
    nz = int(np.sum(np.abs(d) > 1e-12))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(10000, n))
    ci_lo, ci_hi = np.percentile(np.mean(d[idx], axis=1), [2.5, 97.5])
    return {
        "mean_diff": obs,
        "ci_95": [float(ci_lo), float(ci_hi)],
        "p_exact": p_exact,
        "n_tasks": n,
        "n_nonzero_tasks": nz,
    }


def main() -> None:
    key = json.loads(KEY_PATH.read_text(encoding="utf-8"))["key"]
    verdicts = json.loads(VERDICTS_PATH.read_text(encoding="utf-8"))["verdicts"]
    exp1_res = json.loads(EXP1_RESULTS.read_text(encoding="utf-8"))
    exp1_tids = [t["id"] for t in json.loads(EXP1_TASKS.read_text(encoding="utf-8"))["tasks"]]
    exp2_res = json.loads(EXP2_RESULTS.read_text(encoding="utf-8"))
    exp2_tids = [t["id"] for t in json.loads(EXP2_TASKS.read_text(encoding="utf-8"))["tasks"]]

    # Verify all 12 calibration controls scored 1.0
    ctrl_scores = []
    unblinded_lookup = {}
    cat_counts = Counter()
    for adj_id, meta in key.items():
        v = verdicts[adj_id]
        cat_counts[v["defect_category"]] += 1
        if meta["frozen_score"] == 1.0:
            ctrl_scores.append(float(v["semantic_score"]))
        unblinded_lookup[(meta["experiment"], meta["task_id"], meta["model"], meta["arm"], int(meta["rep"]))] = v

    # Exp 1: Conformity vs Semantic Correctness vs Execution Reliability
    arms = ["C0", "C1", "C2"]
    exp1_conf_means, exp1_sem_means, exp1_rel_means = {}, {}, {}
    exp1_sem_task_vecs = {}
    for arm in arms:
        conf_t, sem_t, rel_t = [], [], []
        for tid in exp1_tids:
            trs = [tr for tr in exp1_res["trials"] if tr["task_id"] == tid and tr["arm"] == arm]
            conf_t.append(float(np.mean([tr["score"] for tr in trs])))
            rel_t.append(float(np.mean([1.0 if (isinstance(tr.get("output"), dict) and len(tr["output"]) > 0) else 0.0 for tr in trs])))
            s_vals = []
            for tr in trs:
                k = ("Exp1", tid, tr.get("model", "claude-sonnet-5-5"), arm, int(tr["rep"]))
                if k in unblinded_lookup:
                    s_vals.append(float(unblinded_lookup[k]["semantic_score"]))
                else:
                    s_vals.append(float(tr["score"]))
            sem_t.append(float(np.mean(s_vals)))
        exp1_conf_means[arm] = float(np.mean(conf_t))
        exp1_sem_means[arm] = float(np.mean(sem_t))
        exp1_rel_means[arm] = float(np.mean(rel_t))
        exp1_sem_task_vecs[arm] = np.array(sem_t)

    exp1_contrasts = {}
    p_raw_1 = []
    pairs = [("C2_vs_C0", "C2", "C0"), ("C1_vs_C0", "C1", "C0"), ("C2_vs_C1", "C2", "C1")]
    for cname, a, b in pairs:
        res = exact_sign_flip_2n(exp1_sem_task_vecs[a] - exp1_sem_task_vecs[b])
        exp1_contrasts[cname] = res
        p_raw_1.append(res["p_exact"])
    _, adj_1, _, _ = multipletests(p_raw_1, method="holm")
    for (cname, _, _), ph in zip(pairs, adj_1):
        exp1_contrasts[cname]["p_holm"] = float(ph)

    # Exp 2: Pooled + Per-Model
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    exp2_by_model = {}
    for m in models + ["pooled"]:
        conf_m, sem_m, rel_m = {}, {}, {}
        sem_vecs = {}
        for arm in arms:
            conf_t, sem_t, rel_t = [], [], []
            for tid in exp2_tids:
                trs = [
                    tr for tr in exp2_res["trials"]
                    if tr["task_id"] == tid and tr["arm"] == arm and (m == "pooled" or tr["model"] == m)
                ]
                conf_t.append(float(np.mean([tr["score"] for tr in trs])))
                rel_t.append(float(np.mean([
                    1.0 if (not tr.get("timed_out", False) and isinstance(tr.get("output"), dict) and len(tr["output"]) > 0) else 0.0
                    for tr in trs
                ])))
                s_vals = []
                for tr in trs:
                    k = ("Exp2", tid, tr["model"], arm, int(tr["rep"]))
                    if k in unblinded_lookup:
                        s_vals.append(float(unblinded_lookup[k]["semantic_score"]))
                    else:
                        s_vals.append(float(tr["score"]))
                sem_t.append(float(np.mean(s_vals)))
            conf_m[arm] = float(np.mean(conf_t))
            sem_m[arm] = float(np.mean(sem_t))
            rel_m[arm] = float(np.mean(rel_t))
            sem_vecs[arm] = np.array(sem_t)
        c_dict = {}
        p_raw_2 = []
        for cname, a, b in pairs:
            r = exact_sign_flip_2n(sem_vecs[a] - sem_vecs[b])
            c_dict[cname] = r
            p_raw_2.append(r["p_exact"])
        _, adj_2, _, _ = multipletests(p_raw_2, method="holm")
        for (cname, _, _), ph in zip(pairs, adj_2):
            c_dict[cname]["p_holm"] = float(ph)
        exp2_by_model[m] = {
            "methodological_conformity": conf_m,
            "blinded_scientific_correctness": sem_m,
            "execution_reliability": rel_m,
            "semantic_contrasts": c_dict,
        }

    out = {
        "n_adjudicated_items": len(key),
        "calibration_controls_n": len(ctrl_scores),
        "calibration_controls_all_1_0": bool(all(s == 1.0 for s in ctrl_scores)),
        "defect_category_counts": dict(cat_counts),
        "exp1": {
            "methodological_conformity": exp1_conf_means,
            "blinded_scientific_correctness": exp1_sem_means,
            "execution_reliability": exp1_rel_means,
            "semantic_contrasts": exp1_contrasts,
        },
        "exp2": exp2_by_model,
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    print(f"Controls 1.0: {out['calibration_controls_all_1_0']} ({len(ctrl_scores)}/12)")
    print(f"Categories: {dict(cat_counts)}")
    print(f"Exp1 Semantic: {exp1_sem_means}, C2-C0 p_holm={exp1_contrasts['C2_vs_C0']['p_holm']:.4f}")
    print(f"Exp2 Pooled Semantic: {exp2_by_model['pooled']['blinded_scientific_correctness']}")


if __name__ == "__main__":
    main()
