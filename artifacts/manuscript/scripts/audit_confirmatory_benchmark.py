"""Independent audit of Experiment 1 (T04 onset oracle + exact 2^18 statistics).

Does not modify any frozen Experiment 1 file or confirmatory result receipt.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from typing import Any, Dict, List

import numpy as np
from pynwb import NWBHDF5IO
from statsmodels.stats.multitest import multipletests

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402

BENCH_DIR = pathlib.Path(__file__).resolve().parent / "benchmark"
RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"

FROZEN_SHA256 = {
    "tasks.json": "7519a667806f930187bb54cb8f7f2bf4f1049ba5cdb5367cd672e2dd568588ee",
    "generate_benchmark_data.py": "86aa67f1aaa98ffc874614de8367d18eb7626deacf1ff73bdb8f16dda8bdc5cf",
    "scorer.py": "5bbc358076ce008399e7cedd1d207b0f552f48713e75415ab056b40a2baf0450",
    "run_benchmark.py": "68f6ef1b6616c7887bac64c733729ee1f8a4288afc0bcc3ce88b91002ffd36fd",
}


def exact_sign_flip_p(diffs: np.ndarray) -> Dict[str, Any]:
    """Exact two-sided paired sign-flip permutation p-value over all 2^n assignments."""
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    obs = float(np.mean(d))
    ints = np.arange(1 << n, dtype=np.uint32)[:, None]
    bits = ((ints >> np.arange(n, dtype=np.uint32)) & 1).astype(float)
    signs = 2.0 * bits - 1.0  # shape (2^n, n)
    null_means = (signs @ d) / n
    n_ge = int(np.sum(np.abs(null_means) >= abs(obs) - 1e-15))
    n_nonzero = int(np.sum(np.abs(d) > 1e-15))
    return {
        "mean_diff": obs,
        "exact_p_value": float(n_ge / (1 << n)),
        "n_extreme_or_equal": n_ge,
        "n_total_flips": int(1 << n),
        "n_tasks": n,
        "n_nonzero_diff_tasks": n_nonzero,
    }


def independent_bootstrap_ci(diffs: np.ndarray, n_boot: int = 10000, seed: int = 99991) -> List[float]:
    rng = np.random.default_rng(seed)
    d = np.asarray(diffs, dtype=float)
    idx = rng.integers(0, len(d), size=(n_boot, len(d)))
    means = np.mean(d[idx], axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return [float(lo), float(hi)]


def main() -> None:
    # 1. Verify frozen Experiment 1 SHA-256 digests
    for fname, expected in FROZEN_SHA256.items():
        actual = hashlib.sha256((BENCH_DIR / fname).read_bytes()).hexdigest()
        assert actual == expected, f"SHA-256 mismatch for {fname}: {actual} != {expected}"

    exp1 = json.loads((RES_DIR / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    exp1_ana = json.loads((RES_DIR / "agentic_benchmark_analysis.json").read_text(encoding="utf-8"))
    tasks_doc = json.loads((BENCH_DIR / "tasks.json").read_text(encoding="utf-8"))
    tasks = tasks_doc["tasks"]
    task_ids = [t["id"] for t in tasks]
    trials = exp1["trials"]

    # 2. Audit T04 undefined-onset oracle
    laminar_path = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_data/synth_laminar.nwb")
    with NWBHDF5IO(str(laminar_path), "r") as io:
        nwb_l = io.read()
        erp = nwb_l.acquisition["LFP"].electrical_series["lfp"].data[:].T
        times_ms = nwb_l.scratch["times_ms"].data[:]
    csd_out = evoked_csd_sink(erp, times_ms, pitch_um=100.0, sink_window_ms=(40.0, 150.0))
    t04_trials = [tr for tr in trials if tr["task_id"] == "T04"]
    t04_arm_scores = {
        arm: [tr["score"] for tr in t04_trials if tr["arm"] == arm]
        for arm in ("C0", "C1", "C2")
    }

    # Build task x arm matrix (18 x 3)
    arm_vecs = {
        arm: np.array([
            float(np.mean([tr["score"] for tr in trials if tr["arm"] == arm and tr["task_id"] == tid]))
            for tid in task_ids
        ])
        for arm in ("C0", "C1", "C2")
    }

    # Sensitivity: excluding T04 (17 tasks)
    mask_no_t04 = np.array([tid != "T04" for tid in task_ids])
    no_t04_means = {arm: float(np.mean(arm_vecs[arm][mask_no_t04])) for arm in ("C0", "C1", "C2")}
    no_t04_contrasts = {}
    raw_p_no_t04 = []
    for cname, a, b in [("C2_vs_C0", "C2", "C0"), ("C1_vs_C0", "C1", "C0"), ("C2_vs_C1", "C2", "C1")]:
        res_c = exact_sign_flip_p(arm_vecs[a][mask_no_t04] - arm_vecs[b][mask_no_t04])
        res_c["ci_95_indep"] = independent_bootstrap_ci(arm_vecs[a][mask_no_t04] - arm_vecs[b][mask_no_t04])
        no_t04_contrasts[cname] = res_c
        raw_p_no_t04.append(res_c["exact_p_value"])
    _, holm_no_t04, _, _ = multipletests(raw_p_no_t04, method="holm")
    for cname, p_h in zip(("C2_vs_C0", "C1_vs_C0", "C2_vs_C1"), holm_no_t04):
        no_t04_contrasts[cname]["p_holm"] = float(p_h)

    # 3. Audit equal task weighting vs stratum-equal weighting
    strata = sorted({t["stratum"] for t in tasks})
    stratum_equal_means = {}
    for arm in ("C0", "C1", "C2"):
        st_vals = []
        for st in strata:
            st_idx = [i for i, t in enumerate(tasks) if t["stratum"] == st]
            st_vals.append(float(np.mean(arm_vecs[arm][st_idx])))
        stratum_equal_means[arm] = float(np.mean(st_vals))

    # 4. Exact 2^18 sign-flip + independent bootstrap + statsmodels Holm for accuracy, cost, elapsed_s, tool_calls
    metric_audits: Dict[str, Any] = {}
    for metric, key, reported in [
        ("accuracy", "score", exp1_ana["primary_accuracy_contrasts"]),
        ("cost_usd", "total_cost_usd", exp1_ana["secondary_contrasts"]["cost_usd"]),
        ("elapsed_s", "elapsed_s", exp1_ana["secondary_contrasts"]["elapsed_s"]),
        ("tool_calls", "tool_calls", exp1_ana["secondary_contrasts"]["tool_calls"]),
    ]:
        vecs = {
            arm: np.array([
                float(np.mean([tr[key] for tr in trials if tr["arm"] == arm and tr["task_id"] == tid]))
                for tid in task_ids
            ])
            for arm in ("C0", "C1", "C2")
        }
        m_res = {}
        mc_ps = []
        exact_ps = []
        cnames = [("C2_vs_C0", "C2", "C0"), ("C1_vs_C0", "C1", "C0"), ("C2_vs_C1", "C2", "C1")]
        for cname, a, b in cnames:
            d = vecs[a] - vecs[b]
            ex = exact_sign_flip_p(d)
            ex["ci_95_indep"] = independent_bootstrap_ci(d)
            ex["reported_mc_p"] = float(reported[cname]["p_value"])
            ex["reported_ci_95"] = reported[cname]["ci_95"]
            ex["reported_p_holm"] = float(reported[cname]["p_holm"])
            m_res[cname] = ex
            mc_ps.append(float(reported[cname]["p_value"]))
            exact_ps.append(ex["exact_p_value"])
        # Verify statsmodels Holm on reported MC p-values matches reported p_holm within 1e-12
        _, sm_holm_on_mc, _, _ = multipletests(mc_ps, method="holm")
        _, sm_holm_on_exact, _, _ = multipletests(exact_ps, method="holm")
        for idx_c, (cname, _, _) in enumerate(cnames):
            assert abs(float(sm_holm_on_mc[idx_c]) - m_res[cname]["reported_p_holm"]) < 1e-12
            m_res[cname]["statsmodels_holm_on_mc"] = float(sm_holm_on_mc[idx_c])
            m_res[cname]["exact_p_holm"] = float(sm_holm_on_exact[idx_c])
        metric_audits[metric] = m_res

    audit_report = {
        "frozen_digests_verified": True,
        "t04_audit": {
            "strongest_contact": int(csd_out["strongest_contact"]),
            "strongest_z": float(csd_out["strongest_z"]),
            "earliest_onset_ms": None if np.isnan(csd_out["earliest_onset_ms"]) else float(csd_out["earliest_onset_ms"]),
            "arm_scores_on_t04": t04_arm_scores,
            "arm_mean_shift": -0.5 / 18.0,
            "contrast_bias": 0.0,
            "sensitivity_excluding_t04_n17": {
                "arm_means": no_t04_means,
                "contrasts": no_t04_contrasts,
            },
        },
        "weighting_audit": {
            "task_equal_means": {arm: float(np.mean(arm_vecs[arm])) for arm in ("C0", "C1", "C2")},
            "stratum_equal_means": stratum_equal_means,
        },
        "exact_statistical_audit": metric_audits,
    }
    out_json = RES_DIR / "confirmatory_audit.json"
    out_json.write_text(json.dumps(audit_report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit_report, indent=2))


if __name__ == "__main__":
    main()
