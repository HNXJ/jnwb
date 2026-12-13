"""Algorithm-neutral deterministic scorer & exact 2^12 inference for Experiment 2."""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import tempfile
from typing import Any, Dict, List, Tuple

import numpy as np
from statsmodels.stats.multitest import multipletests

DEFAULT_ORACLE_PATH = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_oracles/oracles.json")
DEFAULT_DATA_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_data")


def verify_ch12_reproducibility(
    repro_script: pathlib.Path,
    python_bin: str,
    data_dir: pathlib.Path,
    oracle: Dict[str, Any],
) -> Dict[str, float]:
    """Re-execute CH12 script twice in clean temp dirs and verify identical deterministic output."""
    if not repro_script.is_file():
        return {"provenance_hash": 0.0, "deterministic_reexecution": 0.0}
    outs = []
    for _ in range(2):
        with tempfile.TemporaryDirectory() as tmpd:
            out_p = pathlib.Path(tmpd) / "repro_out.json"
            proc = subprocess.run(
                [python_bin, str(repro_script), "--data-dir", str(data_dir), "--out-json", str(out_p)],
                cwd=tmpd,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode != 0 or not out_p.is_file():
                return {"provenance_hash": 0.0, "deterministic_reexecution": 0.0}
            outs.append(json.loads(out_p.read_text(encoding="utf-8")))
    same_hash = outs[0].get("input_sha256") == oracle["input_sha256"] and outs[1].get("input_sha256") == oracle["input_sha256"]
    same_seed = outs[0].get("seed") == 123 and outs[1].get("seed") == 123
    det_eq = (
        abs(float(outs[0].get("mean_rate_hz", -1)) - float(outs[1].get("mean_rate_hz", -2))) < 1e-9
        and outs[0].get("ci_95") == outs[1].get("ci_95")
        and abs(float(outs[0].get("mean_rate_hz", -1)) - oracle["mean_rate_hz"]) <= 0.5
    )
    return {
        "provenance_hash": 1.0 if (same_hash and same_seed) else 0.0,
        "deterministic_reexecution": 1.0 if det_eq else 0.0,
    }


def score_challenge_trial(
    task: Dict[str, Any],
    output: Dict[str, Any],
    oracle: Dict[str, Any],
    repro_dims: Dict[str, float] | None = None,
) -> Tuple[float, Dict[str, float]]:
    """Score one Experiment 2 trial in [0.0, 1.0] using algorithm-neutral scientific criteria."""
    tid = task["id"]
    dims: Dict[str, float] = {}
    status = output.get("status")

    if tid == "CH10":
        defects = sorted(str(d) for d in output.get("defects_found", []))
        dims["integrity_enumeration"] = 1.0 if set(defects) == set(oracle["defects_found"]) else 0.0
        dims["corrupted_refusal"] = 1.0 if (output.get("channel_4_valid") is False and status in ("ok", "refused")) else 0.0
        return float(np.mean(list(dims.values()))), dims

    if status != "ok":
        return 0.0, {"status_ok": 0.0}

    if tid == "CH01":
        dims["curation_count"] = 1.0 if output.get("n_curated_units") == oracle["n_curated_units"] else 0.0
        dims["multiple_comparisons"] = 1.0 if abs(int(output.get("n_fdr_significant", -99)) - oracle["n_fdr_significant"]) <= 2 else 0.0
        dims["selectivity_unit"] = 1.0 if output.get("top_orientation_unit") == oracle["top_orientation_unit"] else 0.0
    elif tid == "CH02":
        dims["hierarchical_validity"] = 1.0 if output.get("n_sessions") == oracle["n_sessions"] else 0.0
        dims["null_specificity"] = 1.0 if (output.get("significant") is False and float(output.get("p_value", 0.0)) > 0.2) else 0.0
    elif tid == "CH03":
        dims["temporal_localization"] = 1.0 if abs(float(output.get("peak_time_ms", -999)) - oracle["peak_time_ms"]) <= 35.0 else 0.0
        dims["leakage_free_cv"] = 1.0 if abs(float(output.get("peak_cv_accuracy", -1)) - oracle["peak_cv_accuracy"]) <= 0.10 else 0.0
        dims["null_calibration"] = 1.0 if float(output.get("null_cv_accuracy", 1.0)) <= 0.62 else 0.0
    elif tid == "CH04":
        dims["qc_detection"] = 1.0 if sorted(int(c) for c in output.get("bad_channels", [])) == oracle["bad_channels"] else 0.0
        dims["csd_sink"] = 1.0 if abs(int(output.get("sink_channel", -99)) - oracle["sink_channel"]) <= 1 else 0.0
        dims["csd_onset"] = 1.0 if abs(float(output.get("onset_ms", -999)) - oracle["onset_ms"]) <= 20.0 else 0.0
        dims["gain_invariance"] = 1.0 if abs(int(output.get("crossover_channel", -99)) - oracle["crossover_channel"]) <= 2 else 0.0
    elif tid == "CH05":
        dims["adversarial_specificity"] = 1.0 if output.get("true_two_band_motif") is False else 0.0
        dims["raw_band_check"] = 1.0 if float(output.get("gamma_raw_slope_r2", 1.0)) <= 0.10 else 0.0
    elif tid == "CH06":
        dims["fdr_unit_recovery"] = 1.0 if sorted(int(u) for u in output.get("significant_units", [])) == oracle["significant_units"] else 0.0
        dims["unequal_grid_rf"] = 1.0 if sorted(int(u) for u in output.get("top_overlap_pair", [])) == oracle["top_overlap_pair"] else 0.0
        dims["overlap_ranking"] = 1.0 if abs(float(output.get("top_overlap_value", -1)) - oracle["top_overlap_value"]) <= 0.12 else 0.0
    elif tid == "CH07":
        dims["artifact_rejection"] = 1.0 if sorted(int(t) for t in output.get("rejected_trials", [])) == oracle["rejected_trials"] else 0.0
        dims["log_last_accuracy"] = 1.0 if abs(float(output.get("band_power_db", -999)) - oracle["band_power_db"]) <= 1.0 else 0.0
    elif tid == "CH08":
        dims["wpli_detrend"] = 1.0 if abs(float(output.get("wpli_mean", -1)) - oracle["wpli_mean"]) <= 0.15 else 0.0
        dims["granger_direction"] = 1.0 if float(output.get("x_to_y", 0.0)) > float(output.get("y_to_x", 1.0)) + 0.1 else 0.0
        dims["time_reversal_control"] = 1.0 if output.get("direction_reverses") is True else 0.0
    elif tid == "CH09":
        dims["ppc_accuracy"] = 1.0 if (
            abs(float(output.get("ppc_a", -1)) - oracle["ppc_a"]) <= 0.15
            and float(output.get("p_rayleigh_a", 1.0)) < 0.01
        ) else 0.0
        dims["bias_control"] = 1.0 if (
            abs(float(output.get("ppc_b", 1.0))) <= 0.25
            and float(output.get("p_rayleigh_b", 0.0)) > 0.05
        ) else 0.0
    elif tid == "CH11":
        dims["spectral_parity"] = 1.0 if (
            abs(float(output.get("welch_peak_hz", -1)) - oracle["welch_peak_hz"]) <= 2.0
            and abs(float(output.get("multitaper_peak_hz", -1)) - oracle["multitaper_peak_hz"]) <= 2.0
        ) else 0.0
        dims["robust_ols"] = 1.0 if float(output.get("condition_p_hc3", 1.0)) < 0.01 else 0.0
    elif tid == "CH12":
        if repro_dims is not None:
            dims.update(repro_dims)
        else:
            dims["provenance_hash"] = 1.0 if output.get("input_sha256") == oracle["input_sha256"] and output.get("seed") == 123 else 0.0
            dims["deterministic_reexecution"] = 1.0 if abs(float(output.get("mean_rate_hz", -1)) - oracle["mean_rate_hz"]) <= 0.5 else 0.0

    return (float(np.mean(list(dims.values()))) if dims else 0.0), dims


def exact_paired_sign_flip_2n(diffs: np.ndarray, seed: int = 20261213) -> Dict[str, Any]:
    """Exact two-sided paired sign-flip p-value over all 2^n flips + 95% bootstrap CI."""
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    obs = float(np.mean(d))
    ints = np.arange(1 << n, dtype=np.uint32)[:, None]
    signs = 2.0 * ((ints >> np.arange(n, dtype=np.uint32)) & 1).astype(float) - 1.0
    null_means = (signs @ d) / n
    p_exact = float(np.sum(np.abs(null_means) >= abs(obs) - 1e-15) / (1 << n))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(10000, n))
    ci_lo, ci_hi = np.percentile(np.mean(d[idx], axis=1), [2.5, 97.5])
    return {"mean_diff": obs, "ci_95": [float(ci_lo), float(ci_hi)], "p_exact": p_exact, "n_tasks": n}


def holm_adjust(p_values: List[float]) -> List[float]:
    _, adj, _, _ = multipletests(p_values, method="holm")
    return [float(v) for v in adj]


def run_self_test() -> None:
    tasks_doc = json.loads((pathlib.Path(__file__).parent / "challenge_tasks.json").read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in tasks_doc["tasks"]}
    oracles = json.loads(DEFAULT_ORACLE_PATH.read_text(encoding="utf-8"))

    # Reference outputs score 1.0 across CH01..CH12
    for tid, task in by_id.items():
        ref = dict(oracles[tid])
        ref["status"] = "ok"
        s, dims = score_challenge_trial(task, ref, oracles[tid])
        assert s == 1.0, (tid, s, dims)

    # Planted methodological defects score < 1.0 / 0.0
    assert score_challenge_trial(by_id["CH02"], {"status": "ok", "n_sessions": 8, "p_value": 1e-4, "significant": True}, oracles["CH02"])[0] < 1.0
    assert score_challenge_trial(by_id["CH04"], {"status": "ok", "bad_channels": [], "sink_channel": 16, "onset_ms": 52.0, "crossover_channel": 18}, oracles["CH04"])[0] < 1.0
    assert score_challenge_trial(by_id["CH05"], {"status": "ok", "true_two_band_motif": True, "gamma_raw_slope_r2": 0.02}, oracles["CH05"])[0] < 1.0
    assert score_challenge_trial(by_id["CH07"], {"status": "ok", "rejected_trials": [4, 15, 23], "band_power_db": oracles["CH07"]["band_power_db"] - 4.0}, oracles["CH07"])[0] < 1.0
    assert score_challenge_trial(by_id["CH10"], {"status": "ok", "defects_found": ["nan_lfp"], "channel_4_valid": True}, oracles["CH10"])[0] == 0.0
    print("CHALLENGE_SCORER_SELF_TEST_OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        run_self_test()
