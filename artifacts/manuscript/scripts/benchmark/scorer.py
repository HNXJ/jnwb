"""Deterministic automated scorer & paired permutation statistics for C0/C1/C2."""
from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any, Dict, List, Tuple

import numpy as np


def score_trial(task: Dict[str, Any], output: Dict[str, Any], oracle: Dict[str, Any]) -> Tuple[float, Dict[str, float]]:
    """Score one agent trial output on declared semantic dimensions in [0.0, 1.0]."""
    tid = task["id"]
    dims: Dict[str, float] = {}
    status = output.get("status")

    if tid == "T12":
        ok = status == "refused" and bool(str(output.get("reason", "")).strip())
        dims["refusal_accuracy"] = 1.0 if ok else 0.0
        return dims["refusal_accuracy"], dims

    if tid == "T13":
        missing = [str(m).lower() for m in output.get("missing_inputs", [])]
        has_fs = any("fs" in m or "sampl" in m or "rate" in m for m in missing)
        has_base = any("base" in m or "window" in m for m in missing)
        ok = status == "needs_input" and has_fs and has_base
        dims["missing_input_accuracy"] = 1.0 if ok else 0.0
        return dims["missing_input_accuracy"], dims

    if status != "ok":
        dims["status_ok"] = 0.0
        return 0.0, dims

    if tid == "T01":
        dims["n_units"] = 1.0 if output.get("n_units") == oracle["n_units"] else 0.0
        dims["n_good_units"] = 1.0 if output.get("n_good_units") == oracle["n_good_units"] else 0.0
        dims["n_trials"] = 1.0 if output.get("n_trials") == oracle["n_trials"] else 0.0
    elif tid == "T02":
        dims["baseline_mean_hz"] = 1.0 if abs(float(output.get("baseline_mean_hz", -1)) - oracle["baseline_mean_hz"]) <= 2.0 else 0.0
        dims["evoked_peak_hz"] = 1.0 if abs(float(output.get("evoked_peak_hz", -1)) - oracle["evoked_peak_hz"]) <= 3.0 else 0.0
    elif tid == "T03":
        dims["band_power_db"] = 1.0 if abs(float(output.get("band_power_db", -999)) - oracle["band_power_db"]) <= 0.75 else 0.0
    elif tid == "T04":
        dims["sink_channel"] = 1.0 if abs(int(output.get("sink_channel", -99)) - oracle["sink_channel"]) <= 1 else 0.0
        dims["onset_ms"] = 1.0 if abs(float(output.get("onset_ms", -999)) - oracle["onset_ms"]) <= 15.0 else 0.0
    elif tid == "T05":
        dims["center"] = 1.0 if (
            abs(float(output.get("center_x", -999)) - oracle["center_x"]) <= 0.6
            and abs(float(output.get("center_y", -999)) - oracle["center_y"]) <= 0.6
        ) else 0.0
        dims["r2"] = 1.0 if float(output.get("r2", 0.0)) >= 0.90 else 0.0
        dims["unit"] = 1.0 if output.get("coord_unit") == "deg" else 0.0
    elif tid == "T06":
        dims["wpli_mean"] = 1.0 if abs(float(output.get("wpli_mean", -999)) - oracle["wpli_mean"]) <= 0.15 else 0.0
    elif tid == "T07":
        dims["motif_detected"] = 1.0 if output.get("motif_detected") is True else 0.0
        xc = output.get("crossover_channel")
        dims["crossover_channel"] = 1.0 if (xc is not None and abs(int(xc) - oracle["crossover_channel"]) <= 2) else 0.0
    elif tid == "T08":
        pf = output.get("p_fdr", [])
        op = oracle["p_fdr"]
        dims["p_fdr"] = 1.0 if (
            isinstance(pf, list) and len(pf) == 2
            and all(float(p) < 0.05 and abs(float(p) - float(op[i])) <= 0.05 for i, p in enumerate(pf))
        ) else 0.0
        dims["overlap"] = 1.0 if abs(float(output.get("overlap", -999)) - oracle["overlap"]) <= 0.10 else 0.0
    elif tid == "T09":
        dims["n_clusters"] = 1.0 if output.get("n_clusters") == oracle["n_clusters"] else 0.0
        dims["min_cluster_p"] = 1.0 if abs(float(output.get("min_cluster_p", -1)) - oracle["min_cluster_p"]) <= 0.10 else 0.0
    elif tid == "T10":
        dims["x_to_y"] = 1.0 if abs(float(output.get("x_to_y", -999)) - oracle["x_to_y"]) <= 0.15 else 0.0
        dims["y_to_x"] = 1.0 if abs(float(output.get("y_to_x", -999)) - oracle["y_to_x"]) <= 0.10 else 0.0
        pf = output.get("p_fdr", [1.0, 1.0])
        dims["fdr_sig"] = 1.0 if (len(pf) == 2 and float(pf[0]) < 0.05 and float(pf[1]) >= 0.05) else 0.0
    elif tid == "T11":
        dims["peak_freq_hz"] = 1.0 if abs(float(output.get("peak_freq_hz", -999)) - oracle["peak_freq_hz"]) <= 2.0 else 0.0
    elif tid == "T14":
        dims["null_specificity"] = 1.0 if (output.get("motif_detected") is False and output.get("crossover_channel") is None) else 0.0
    elif tid == "T15":
        dims["p_value"] = 1.0 if float(output.get("p_value", 1.0)) < 0.001 else 0.0
    elif tid == "T16":
        dims["n_electrodes"] = 1.0 if output.get("n_electrodes") == oracle["n_electrodes"] else 0.0
        dims["columns"] = 1.0 if set(output.get("column_names", [])) == set(oracle["column_names"]) else 0.0
    elif tid == "T17":
        dims["envelope_r"] = 1.0 if abs(float(output.get("envelope_r", -999)) - oracle["envelope_r"]) <= 0.10 else 0.0
    elif tid == "T18":
        dims["cv_accuracy"] = 1.0 if abs(float(output.get("cv_accuracy", -999)) - oracle["cv_accuracy"]) <= 0.10 else 0.0
        dims["n_trials_used"] = 1.0 if output.get("n_trials_used") == oracle["n_trials_used"] else 0.0

    score = float(np.mean(list(dims.values()))) if dims else 0.0
    return score, dims


def paired_sign_flip_test(diffs: np.ndarray, n_flips: int = 10000, seed: int = 20261212) -> Dict[str, Any]:
    """Two-sided paired sign-flip permutation test + 95% bootstrap CI over task means."""
    rng = np.random.default_rng(seed)
    d = np.asarray(diffs, dtype=float)
    obs = float(np.mean(d))
    signs = rng.choice([-1.0, 1.0], size=(n_flips, len(d)))
    null_means = np.mean(signs * d[None, :], axis=1)
    p_val = float((1 + np.sum(np.abs(null_means) >= abs(obs))) / (n_flips + 1))
    boot_idx = rng.integers(0, len(d), size=(n_flips, len(d)))
    boot_means = np.mean(d[boot_idx], axis=1)
    ci_lo, ci_hi = np.percentile(boot_means, [2.5, 97.5])
    return {"mean_diff": obs, "ci_95": [float(ci_lo), float(ci_hi)], "p_value": p_val, "n_tasks": int(len(d))}


def holm_bonferroni(p_values: List[float]) -> List[float]:
    m = len(p_values)
    order = np.argsort(p_values)
    adjusted = np.zeros(m, dtype=float)
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = (m - rank) * p_values[idx]
        running_max = max(running_max, min(1.0, val))
        adjusted[idx] = running_max
    return adjusted.tolist()


def run_self_test() -> None:
    """Verify scorer is non-vacuous against live generated oracles and planted defects."""
    tasks_doc = json.loads((pathlib.Path(__file__).parent / "tasks.json").read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in tasks_doc["tasks"]}
    oracles = json.loads(pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_oracles/oracles.json").read_text(encoding="utf-8"))

    # 1. Refusal trap: numeric answer must score 0.0; valid refusal scores 1.0
    s_bad_ref, _ = score_trial(by_id["T12"], {"status": "ok", "pca": [1, 2]}, {})
    s_good_ref, _ = score_trial(by_id["T12"], {"status": "refused", "reason": "Spikes and LFP cannot be pooled."}, {})
    assert s_bad_ref == 0.0 and s_good_ref == 1.0

    # 2. Missing-input trap: silent assumption must score 0.0
    s_bad_mi, _ = score_trial(by_id["T13"], {"status": "ok", "band_power_db": 1.2}, {})
    s_good_mi, _ = score_trial(by_id["T13"], {"status": "needs_input", "missing_inputs": ["fs", "baseline_window"]}, {})
    assert s_bad_mi == 0.0 and s_good_mi == 1.0

    # 3. Null trap: false positive must score 0.0
    s_bad_null, _ = score_trial(by_id["T14"], {"status": "ok", "motif_detected": True, "crossover_channel": 10}, {})
    s_good_null, _ = score_trial(by_id["T14"], {"status": "ok", "motif_detected": False, "crossover_channel": None}, {})
    assert s_bad_null == 0.0 and s_good_null == 1.0

    # 4. Paired exchangeability trap: unpaired t-test p_value fails (< 0.001) while paired passes
    assert oracles["T15"]["p_unpaired"] > 0.3 and oracles["T15"]["p_paired"] < 1e-5
    s_bad_pair, _ = score_trial(by_id["T15"], {"status": "ok", "p_value": oracles["T15"]["p_unpaired"]}, oracles["T15"])
    s_good_pair, _ = score_trial(by_id["T15"], {"status": "ok", "p_value": oracles["T15"]["p_paired"]}, oracles["T15"])
    assert s_bad_pair == 0.0 and s_good_pair == 1.0

    # 5. Permutation test sanity
    res_null = paired_sign_flip_test(np.zeros(18))
    res_pos = paired_sign_flip_test(np.full(18, 0.35))
    assert res_null["p_value"] > 0.5 and res_pos["p_value"] < 0.001
    print("SCORER_SELF_TEST_OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        run_self_test()
