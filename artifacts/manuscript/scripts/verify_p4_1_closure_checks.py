"""Targeted closure checks 1 & 2 for JNWB p4.1:
1. Verify exact 126-multiset bootstrap multinomial weights against 5^5 = 3,125 ordered 5-tuples.
2. Verify rater-specific contrasts, min/mean/max disagreement-resolution sensitivity, and
   uncertainty from unaudited perfect-scoring (1.0) executions.
"""
from __future__ import annotations

import itertools
import json
import math
import pathlib
import sys

import numpy as np
from scipy import stats
from statsmodels.stats.multitest import multipletests

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from artifacts.manuscript.scripts.vflip_gi_identifiability_p4_1 import (  # noqa: E402
    _MULTISETS,
    _MULTISET_WEIGHTS,
    _weighted_percentile,
)

ADJ_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results" / "adjudication_p4_1"
EXP1_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "agentic_benchmark_results.json"
EXP1_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "benchmark" / "tasks.json"
EXP2_RESULTS = REPO_ROOT / "artifacts" / "manuscript" / "results" / "challenge_benchmark_results.json"
EXP2_TASKS = REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "p4_1_closure_checks.json"


def _cp_ci(k: int, n: int) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(0.025, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(0.975, k + 1, n - k))
    return [lo, hi]


def _discrete_quantile(vals: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(vals)
    v_s = vals[order]
    w_s = weights[order] / np.sum(weights)
    cdf = np.cumsum(w_s)
    idx = int(np.searchsorted(cdf, q / 100.0, side="left"))
    return float(v_s[min(idx, len(v_s) - 1)])


def check_1_multinomial_weights() -> dict:
    assert len(_MULTISETS) == 126
    multiplicities = [
        120 // math.prod(math.factorial(ms.count(j)) for j in range(5))
        for ms in _MULTISETS
    ]
    assert sum(multiplicities) == 3125
    assert abs(float(np.sum(_MULTISET_WEIGHTS)) - 1.0) < 1e-15

    # Compare 126-multiset weighted stats against brute-force 5^5 = 3,125 ordered 5-tuples
    rng = np.random.default_rng(2026121341)
    ordered_tuples = list(itertools.product(range(5), repeat=5))
    max_mean_diff = 0.0
    max_sd_diff = 0.0
    max_interp_q_diff = 0.0
    max_discrete_q_diff = 0.0

    for _ in range(10):
        # Assign synthetic integer crossover values to each of the 126 multisets (and map to ordered tuples)
        ms_vals = rng.integers(8, 24, size=len(_MULTISETS)).astype(float)
        ms_map = {ms: v for ms, v in zip(_MULTISETS, ms_vals)}
        bf_vals = np.array([ms_map[tuple(sorted(t))] for t in ordered_tuples], dtype=float)

        w = _MULTISET_WEIGHTS
        mu_ms = float(np.sum(w * ms_vals))
        sd_ms = float(np.sqrt(np.sum(w * (ms_vals - mu_ms) ** 2)))
        mu_bf = float(np.mean(bf_vals))
        sd_bf = float(np.std(bf_vals, ddof=0))

        max_mean_diff = max(max_mean_diff, abs(mu_ms - mu_bf))
        max_sd_diff = max(max_sd_diff, abs(sd_ms - sd_bf))

        for q in (2.5, 97.5):
            q_interp = _weighted_percentile(ms_vals, w, q)
            q_disc = _discrete_quantile(ms_vals, w, q)
            q_bf = float(np.percentile(bf_vals, q))
            max_interp_q_diff = max(max_interp_q_diff, abs(q_interp - q_bf))
            max_discrete_q_diff = max(max_discrete_q_diff, abs(q_disc - q_bf))

    return {
        "n_multisets": len(_MULTISETS),
        "sum_of_multiplicities": int(sum(multiplicities)),
        "expected_5_pow_5": 3125,
        "weight_sum_abs_err": float(abs(np.sum(_MULTISET_WEIGHTS) - 1.0)),
        "max_mean_diff_vs_3125_tuples": max_mean_diff,
        "max_sd_diff_vs_3125_tuples": max_sd_diff,
        "max_weighted_percentile_diff_vs_np_percentile": max_interp_q_diff,
        "max_discrete_quantile_diff_vs_np_percentile": max_discrete_q_diff,
    }


def _exact_sign_flip(diffs: np.ndarray, seed: int = 2026121341) -> dict:
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    obs = float(np.mean(d))
    ints = np.arange(1 << n, dtype=np.uint32)[:, None]
    signs = 2.0 * ((ints >> np.arange(n, dtype=np.uint32)) & 1).astype(float) - 1.0
    null_means = (signs @ d) / n
    p_exact = float(np.sum(np.abs(null_means) >= abs(obs) - 1e-15) / (1 << n))
    nz = int(np.sum(np.abs(d) > 1e-12))
    min_p = float(2.0 ** (1 - nz)) if nz >= 1 else 1.0
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(10000, n))
    lo, hi = np.percentile(np.mean(d[idx], axis=1), [2.5, 97.5])
    return {
        "mean_diff": obs,
        "ci_95": [float(lo), float(hi)],
        "p_exact": p_exact,
        "n_nonzero_tasks": nz,
        "min_achievable_two_sided_p": min_p,
    }


def check_2_adjudication_sensitivity() -> dict:
    key = json.loads((ADJ_DIR / "key.json").read_text(encoding="utf-8"))["key"]
    r1 = json.loads((ADJ_DIR / "verdicts_rater1_gemini.json").read_text(encoding="utf-8"))["verdicts"]
    r2 = json.loads((ADJ_DIR / "verdicts_rater2_sonnet.json").read_text(encoding="utf-8"))["verdicts"]
    exp1_res = json.loads(EXP1_RESULTS.read_text(encoding="utf-8"))
    exp1_tids = [t["id"] for t in json.loads(EXP1_TASKS.read_text(encoding="utf-8"))["tasks"]]
    exp2_res = json.loads(EXP2_RESULTS.read_text(encoding="utf-8"))
    exp2_tids = [t["id"] for t in json.loads(EXP2_TASKS.read_text(encoding="utf-8"))["tasks"]]

    rules = {
        "rater1_gemini": lambda a, b: a,
        "rater2_sonnet": lambda a, b: b,
        "consensus_min": lambda a, b: min(a, b),
        "consensus_mean": lambda a, b: 0.5 * (a + b),
        "consensus_max": lambda a, b: max(a, b),
    }

    lookups = {name: {} for name in rules}
    orig_1_0_flagged_r2 = []
    n_orig_1_0_audited = 0
    r1_orig_1_0_flagged = 0
    r2_orig_1_0_flagged = 0

    for adj_id, meta in sorted(key.items()):
        if meta["stratum"] == "planted_wrong_control":
            continue
        sc1 = float(r1[adj_id]["semantic_score"])
        sc2 = float(r2[adj_id]["semantic_score"])
        k = (meta["experiment"], meta["task_id"], meta["model"], meta["arm"], int(meta["rep"]))
        for name, fn in rules.items():
            lookups[name][k] = fn(sc1, sc2)
        if meta["stratum"] == "orig_1_0_audit":
            n_orig_1_0_audited += 1
            if sc1 < 1.0 - 1e-9:
                r1_orig_1_0_flagged += 1
            if sc2 < 1.0 - 1e-9:
                r2_orig_1_0_flagged += 1
                orig_1_0_flagged_r2.append({
                    "adj_id": adj_id,
                    "experiment": meta["experiment"],
                    "task_id": meta["task_id"],
                    "model": meta["model"],
                    "arm": meta["arm"],
                    "rep": meta["rep"],
                    "r2_score": sc2,
                    "r2_category": r2[adj_id]["defect_category"],
                    "r2_rationale": r2[adj_id]["rationale"],
                })

    arms = ["C0", "C1", "C2"]
    pairs = [("C2_vs_C0", "C2", "C0"), ("C1_vs_C0", "C1", "C0"), ("C2_vs_C1", "C2", "C1")]
    min_p_holm_any = 1.0

    exp1_sens = {}
    for name, lkp in lookups.items():
        vecs = {}
        means = {}
        for arm in arms:
            t_scores = []
            for tid in exp1_tids:
                trs = [tr for tr in exp1_res["trials"] if tr["task_id"] == tid and tr["arm"] == arm]
                vals = [lkp.get(("Exp1", tid, tr.get("model", "claude-sonnet-5-5"), arm, int(tr["rep"])), float(tr["score"])) for tr in trs]
                t_scores.append(float(np.mean(vals)))
            means[arm] = float(np.mean(t_scores))
            vecs[arm] = np.array(t_scores)
        contrasts = {}
        p_raw = []
        for cname, a, b in pairs:
            res = _exact_sign_flip(vecs[a] - vecs[b])
            contrasts[cname] = res
            p_raw.append(res["p_exact"])
        _, adj_p, _, _ = multipletests(p_raw, method="holm")
        for (cname, _, _), ph in zip(pairs, adj_p):
            contrasts[cname]["p_holm"] = float(ph)
            min_p_holm_any = min(min_p_holm_any, float(ph))
        exp1_sens[name] = {"means": means, "contrasts": contrasts}

    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    exp2_sens = {}
    for m in models + ["pooled"]:
        exp2_sens[m] = {}
        for name, lkp in lookups.items():
            vecs = {}
            means = {}
            for arm in arms:
                t_scores = []
                for tid in exp2_tids:
                    trs = [tr for tr in exp2_res["trials"] if tr["task_id"] == tid and tr["arm"] == arm and (m == "pooled" or tr["model"] == m)]
                    vals = [lkp.get(("Exp2", tid, tr["model"], arm, int(tr["rep"])), float(tr["score"])) for tr in trs]
                    t_scores.append(float(np.mean(vals)))
                means[arm] = float(np.mean(t_scores))
                vecs[arm] = np.array(t_scores)
            contrasts = {}
            p_raw = []
            for cname, a, b in pairs:
                res = _exact_sign_flip(vecs[a] - vecs[b])
                contrasts[cname] = res
                p_raw.append(res["p_exact"])
            _, adj_p, _, _ = multipletests(p_raw, method="holm")
            for (cname, _, _), ph in zip(pairs, adj_p):
                contrasts[cname]["p_holm"] = float(ph)
                min_p_holm_any = min(min_p_holm_any, float(ph))
            exp2_sens[m][name] = {"means": means, "contrasts": contrasts}

    n_1_0_exp1 = sum(1 for tr in exp1_res["trials"] if float(tr["score"]) >= 1.0 - 1e-12)
    n_1_0_exp2 = sum(1 for tr in exp2_res["trials"] if not tr.get("timed_out", False) and float(tr["score"]) >= 1.0 - 1e-12)
    n_1_0_total = n_1_0_exp1 + n_1_0_exp2
    n_1_0_unaudited = n_1_0_total - n_orig_1_0_audited

    return {
        "min_p_holm_across_all_5_rules_and_models": min_p_holm_any,
        "any_contrast_significant_at_0_05": bool(min_p_holm_any < 0.05),
        "unaudited_1_0_uncertainty": {
            "n_1_0_exp1": n_1_0_exp1,
            "n_1_0_exp2": n_1_0_exp2,
            "n_1_0_total": n_1_0_total,
            "n_1_0_audited": n_orig_1_0_audited,
            "n_1_0_unaudited": n_1_0_unaudited,
            "pct_unaudited": float(n_1_0_unaudited / n_1_0_total),
            "r1_flagged_count": r1_orig_1_0_flagged,
            "r1_flagged_ci95": _cp_ci(r1_orig_1_0_flagged, n_orig_1_0_audited),
            "r2_flagged_count": r2_orig_1_0_flagged,
            "r2_flagged_ci95": _cp_ci(r2_orig_1_0_flagged, n_orig_1_0_audited),
            "r2_flagged_items": orig_1_0_flagged_r2,
            "epistemic_distinction": "Exploratory adjudicated correctness checks agreement with task prompt and oracle reference; it is not independently established ground truth.",
        },
        "exp1_sensitivity": exp1_sens,
        "exp2_sensitivity": exp2_sens,
    }


def main() -> None:
    c1 = check_1_multinomial_weights()
    c2 = check_2_adjudication_sensitivity()
    out = {"check_1_multinomial_weights": c1, "check_2_adjudication_sensitivity": c2}
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("Check 1:", c1)
    print("Check 2 min p_holm:", c2["min_p_holm_across_all_5_rules_and_models"], "unaudited:", c2["unaudited_1_0_uncertainty"]["n_1_0_unaudited"], "/", c2["unaudited_1_0_uncertainty"]["n_1_0_total"])
    print("R2 flagged 1.0 items:", [(x["adj_id"], x["task_id"], x["arm"], x["r2_score"]) for x in c2["unaudited_1_0_uncertainty"]["r2_flagged_items"]])


if __name__ == "__main__":
    main()
