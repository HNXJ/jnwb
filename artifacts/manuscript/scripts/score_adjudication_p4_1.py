"""Step 3b (p4.1): Score dual-rater blinded adjudication, reliability (kappa), & planted controls."""
from __future__ import annotations

import hashlib
import json
import pathlib
from collections import Counter

import numpy as np
from sklearn.metrics import cohen_kappa_score
from statsmodels.stats.multitest import multipletests

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
ADJ_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results" / "adjudication_p4_1"

KEY_PATH = ADJ_DIR / "key.json"
R1_PATH = ADJ_DIR / "verdicts_rater1_gemini.json"
R2_PATH = ADJ_DIR / "verdicts_rater2_sonnet.json"
OUT_JSON = ADJ_DIR / "adjudication_summary_p4_1.json"

EXP1_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
EXP1_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json"
EXP2_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
EXP2_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json"


def exact_sign_flip_2n(diffs: np.ndarray, seed: int = 2026121341) -> dict:
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    obs = float(np.mean(d))
    ints = np.arange(1 << n, dtype=np.uint32)[:, None]
    signs = 2.0 * ((ints >> np.arange(n, dtype=np.uint32)) & 1).astype(float) - 1.0
    null_means = (signs @ d) / n
    p_exact = float(np.sum(np.abs(null_means) >= abs(obs) - 1e-15) / (1 << n))
    nz = int(np.sum(np.abs(d) > 1e-12))
    min_achievable_p = float(2.0 ** (1 - nz)) if nz >= 1 else 1.0
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(10000, n))
    ci_lo, ci_hi = np.percentile(np.mean(d[idx], axis=1), [2.5, 97.5])
    return {
        "mean_diff": obs,
        "ci_95": [float(ci_lo), float(ci_hi)],
        "p_exact": p_exact,
        "n_tasks": n,
        "n_nonzero_tasks": nz,
        "min_achievable_two_sided_p": min_achievable_p,
    }


def main() -> None:
    key = json.loads(KEY_PATH.read_text(encoding="utf-8"))["key"]
    r1 = json.loads(R1_PATH.read_text(encoding="utf-8"))["verdicts"]
    r2 = json.loads(R2_PATH.read_text(encoding="utf-8"))["verdicts"]

    exp1_res = json.loads(EXP1_RESULTS.read_text(encoding="utf-8"))
    exp1_tids = [t["id"] for t in json.loads(EXP1_TASKS.read_text(encoding="utf-8"))["tasks"]]
    exp2_res = json.loads(EXP2_RESULTS.read_text(encoding="utf-8"))
    exp2_tids = [t["id"] for t in json.loads(EXP2_TASKS.read_text(encoding="utf-8"))["tasks"]]

    # 1. Inter-rater reliability across all 85 items and per stratum
    all_ids = sorted(key.keys())
    b1 = [1 if float(r1[i]["semantic_score"]) >= 1.0 - 1e-9 else 0 for i in all_ids]
    b2 = [1 if float(r2[i]["semantic_score"]) >= 1.0 - 1e-9 else 0 for i in all_ids]
    s1 = [float(r1[i]["semantic_score"]) for i in all_ids]
    s2 = [float(r2[i]["semantic_score"]) for i in all_ids]

    overall_agree = float(np.mean([a == b for a, b in zip(b1, b2)]))
    overall_kappa = float(cohen_kappa_score(b1, b2))
    overall_mae = float(np.mean(np.abs(np.array(s1) - np.array(s2))))

    strata_stats = {}
    for st in ("non_1_0", "orig_1_0_audit", "planted_wrong_control"):
        ids = [i for i in all_ids if key[i]["stratum"] == st]
        sb1 = [1 if float(r1[i]["semantic_score"]) >= 1.0 - 1e-9 else 0 for i in ids]
        sb2 = [1 if float(r2[i]["semantic_score"]) >= 1.0 - 1e-9 else 0 for i in ids]
        strata_stats[st] = {
            "n": len(ids),
            "r1_valid_1_0": int(sum(sb1)),
            "r2_valid_1_0": int(sum(sb2)),
            "r1_caught_error": int(len(ids) - sum(sb1)),
            "r2_caught_error": int(len(ids) - sum(sb2)),
            "both_caught_error": int(sum(1 for a, b in zip(sb1, sb2) if a == 0 and b == 0)),
            "binary_agreement": float(np.mean([a == b for a, b in zip(sb1, sb2)])),
        }

    # Lookup for real items (exclude planted_wrong_control) using conservative consensus = min(r1, r2)
    consensus_lookup = {}
    r1_lookup, r2_lookup = {}, {}
    for i in all_ids:
        meta = key[i]
        if meta["stratum"] == "planted_wrong_control":
            continue
        k = (meta["experiment"], meta["task_id"], meta["model"], meta["arm"], int(meta["rep"]))
        sc1 = float(r1[i]["semantic_score"])
        sc2 = float(r2[i]["semantic_score"])
        consensus_lookup[k] = min(sc1, sc2)
        r1_lookup[k] = sc1
        r2_lookup[k] = sc2

    arms = ["C0", "C1", "C2"]
    pairs = [("C2_vs_C0", "C2", "C0"), ("C1_vs_C0", "C1", "C0"), ("C2_vs_C1", "C2", "C1")]

    # Exp 1
    exp1_out = {}
    for label, lkp in [("consensus_min", consensus_lookup), ("rater1_gemini", r1_lookup), ("rater2_sonnet", r2_lookup)]:
        means = {}
        vecs = {}
        for arm in arms:
            t_scores = []
            for tid in exp1_tids:
                trs = [tr for tr in exp1_res["trials"] if tr["task_id"] == tid and tr["arm"] == arm]
                vals = []
                for tr in trs:
                    k = ("Exp1", tid, tr.get("model", "claude-sonnet-5-5"), arm, int(tr["rep"]))
                    vals.append(lkp.get(k, float(tr["score"])))
                t_scores.append(float(np.mean(vals)))
            means[arm] = float(np.mean(t_scores))
            vecs[arm] = np.array(t_scores)
        contrasts = {}
        p_raw = []
        for cname, a, b in pairs:
            res = exact_sign_flip_2n(vecs[a] - vecs[b])
            contrasts[cname] = res
            p_raw.append(res["p_exact"])
        _, adj, _, _ = multipletests(p_raw, method="holm")
        for (cname, _, _), ph in zip(pairs, adj):
            contrasts[cname]["p_holm"] = float(ph)
        exp1_out[label] = {"means": means, "contrasts": contrasts}

    # Exp 2
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    exp2_out = {}
    for m in models + ["pooled"]:
        exp2_out[m] = {}
        for label, lkp in [("consensus_min", consensus_lookup), ("rater1_gemini", r1_lookup), ("rater2_sonnet", r2_lookup)]:
            means = {}
            vecs = {}
            for arm in arms:
                t_scores = []
                for tid in exp2_tids:
                    trs = [
                        tr for tr in exp2_res["trials"]
                        if tr["task_id"] == tid and tr["arm"] == arm and (m == "pooled" or tr["model"] == m)
                    ]
                    vals = []
                    for tr in trs:
                        k = ("Exp2", tid, tr["model"], arm, int(tr["rep"]))
                        vals.append(lkp.get(k, float(tr["score"])))
                    t_scores.append(float(np.mean(vals)))
                means[arm] = float(np.mean(t_scores))
                vecs[arm] = np.array(t_scores)
            contrasts = {}
            p_raw = []
            for cname, a, b in pairs:
                res = exact_sign_flip_2n(vecs[a] - vecs[b])
                contrasts[cname] = res
                p_raw.append(res["p_exact"])
            _, adj, _, _ = multipletests(p_raw, method="holm")
            for (cname, _, _), ph in zip(pairs, adj):
                contrasts[cname]["p_holm"] = float(ph)
            exp2_out[m][label] = {"means": means, "contrasts": contrasts}

    summary = {
        "n_total_adjudicated": len(all_ids),
        "inter_rater_reliability": {
            "binary_agreement": overall_agree,
            "cohens_kappa": overall_kappa,
            "continuous_mae": overall_mae,
        },
        "strata": strata_stats,
        "exp1_exploratory_semantic": exp1_out,
        "exp2_exploratory_semantic": exp2_out,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    manifest_path = ADJ_DIR / "manifest_sha256.json"
    if manifest_path.is_file():
        mf = json.loads(manifest_path.read_text(encoding="utf-8"))
        for fname in (
            "rater_configs.json",
            "verdicts_rater1_gemini.json",
            "verdicts_rater2_sonnet.json",
            "adjudication_summary_p4_1.json",
        ):
            fp = ADJ_DIR / fname
            if fp.is_file():
                mf["sha256"][fname] = hashlib.sha256(fp.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(mf, indent=2) + "\n", encoding="utf-8")
    print("Wrote", OUT_JSON)
    print("Reliability:", summary["inter_rater_reliability"])
    print("Strata:", strata_stats)
    print("Exp1 consensus:", exp1_out["consensus_min"]["means"], "C2-C0:", exp1_out["consensus_min"]["contrasts"]["C2_vs_C0"])
    print("Exp2 pooled consensus:", exp2_out["pooled"]["consensus_min"]["means"], "C2-C0:", exp2_out["pooled"]["consensus_min"]["contrasts"]["C2_vs_C0"])


if __name__ == "__main__":
    main()
