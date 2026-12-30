#!/usr/bin/env python3
"""Diagnose the systematic overshoot in frozen R5.5 (Hill et al. 2011 refractory contamination).

Does NOT modify jnwb/ or frozen run_p8_replications.py.
Outputs p8_3_proposal/results/r55_hill_diagnosis_v036.json with:
  1. Exact Hill (2011) worked-example oracle proving zero algebraic bug in jnwb.refractory_contamination.
  2. 4-cell R=50 factorial ablation (seeds 8500..8549) separating:
     - passing censored_ms=0.5 on an uncensored spike train (tau_c_true=0 vs tau_c_arg=0.5 ms), and
     - injecting unrefractory uniform Poisson spikes (contaminant-contaminant violations) vs a single
       refractory contaminating unit (Hill's model).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/r55_hill_diagnosis_v036.json"


def _greedy_censor(st: np.ndarray, dead_s: float) -> np.ndarray:
    """Drop any spike occurring strictly within dead_s after the last kept spike."""
    st = np.sort(st)
    if st.size == 0:
        return st
    kept = [st[0]]
    last = st[0]
    for t in st[1:]:
        if t - last >= dead_s:
            kept.append(t)
            last = t
    return np.asarray(kept, dtype=np.float64)


def _summ(ests: list[float], trues: list[float], analytic: float, sub_05_fracs: list[float] | None = None) -> dict:
    arr = np.asarray(ests, dtype=np.float64)
    t_arr = np.asarray(trues, dtype=np.float64)
    t_med = float(np.median(t_arr))
    within_25 = int(np.sum(np.abs(arr - t_arr) <= 0.25 * t_arr))
    out = {
        "n_seeds": len(ests),
        "true_median": t_med,
        "est_median": float(np.median(arr)),
        "est_mean": float(np.mean(arr)),
        "est_iqr": [float(np.percentile(arr, 25)), float(np.percentile(arr, 75))],
        "est_p95": [float(np.percentile(arr, 2.5)), float(np.percentile(arr, 97.5))],
        "median_rel_err": float((np.median(arr) - t_med) / t_med),
        "frac_within_25pct": within_25 / len(ests),
        "analytic_prediction": float(analytic),
    }
    if sub_05_fracs is not None:
        out["frac_violations_under_0p5ms_median"] = float(np.median(sub_05_fracs))
    return out


def _analytic_hill_inverse(r_over_denom_factor: float) -> float:
    disc = 1.0 - 4.0 * r_over_denom_factor
    return float(0.5 * (1.0 - np.sqrt(max(disc, 0.0))))


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__

    # 1. Exact Hill (2011) worked-example implementation oracle
    spikes_w = np.arange(10000) * 0.1
    spikes_w[1:41:2] = spikes_w[0:40:2] + 0.002
    got_w = jnwb.refractory_contamination(spikes_w, duration_s=1000.0, refractory_ms=3.0, censored_ms=1.0)
    expected_w = float(0.5 * (1.0 - np.sqrt(0.8)))
    abs_err_w = abs(float(got_w["contamination"]) - expected_w)
    assert abs_err_w < 1e-12, f"Hill oracle failed: {abs_err_w}"

    dur = 1000.0
    tau_r_ms = 2.0
    dead_s = 0.0025
    cens_s = 0.0005

    a_est, a_true, a_sub = [], [], []
    b_est, b_true, b_sub = [], [], []
    c_est, c_true = [], []
    d_est, d_true = [], []

    for s in range(50):
        # Cell A & B share the EXACT frozen R5.5 base generator (seeds 8500..8549)
        rng = np.random.default_rng(8500 + s)
        clean_isis = dead_s + rng.exponential(scale=0.0975, size=10000)
        clean_st = np.cumsum(clean_isis)
        clean_st = clean_st[clean_st < dur]
        n_cont = int(0.10 * len(clean_st))
        f_true = n_cont / (len(clean_st) + n_cont)
        cont_pois = rng.uniform(0.0, dur, size=n_cont)
        st_pois = np.sort(np.concatenate([clean_st, cont_pois]))
        isis_p = np.diff(st_pois)
        n_viol = int(np.sum(isis_p < tau_r_ms / 1000.0 - 1e-9))
        n_sub = int(np.sum(isis_p < cens_s - 1e-9))
        sub_frac = n_sub / max(n_viol, 1)

        ra = jnwb.refractory_contamination(st_pois, duration_s=dur, refractory_ms=tau_r_ms, censored_ms=0.5)
        rb = jnwb.refractory_contamination(st_pois, duration_s=dur, refractory_ms=tau_r_ms, censored_ms=0.0)
        a_est.append(float(ra["contamination"]))
        a_true.append(f_true)
        a_sub.append(sub_frac)
        b_est.append(float(rb["contamination"]))
        b_true.append(f_true)
        b_sub.append(sub_frac)

        # Cell C & D: single refractory contaminating unit (2.5 ms dead time, matching Hill's model)
        rng_c = np.random.default_rng(18500 + s)
        clean_c = np.cumsum(dead_s + rng_c.exponential(scale=0.0975, size=10000))
        clean_c = clean_c[clean_c < dur]
        # Target ~10% extra rate (~1 Hz) with 2.5 ms dead time
        cont_c = np.cumsum(dead_s + rng_c.exponential(scale=1.0 - dead_s, size=2000))
        cont_c = cont_c[cont_c < dur]
        f_c = len(cont_c) / (len(clean_c) + len(cont_c))
        st_c = np.sort(np.concatenate([clean_c, cont_c]))
        rc = jnwb.refractory_contamination(st_c, duration_s=dur, refractory_ms=tau_r_ms, censored_ms=0.0)
        c_est.append(float(rc["contamination"]))
        c_true.append(f_c)

        # Cell D: apply genuine 0.5 ms hardware dead-time censoring to merged train, pass censored_ms=0.5
        st_d = _greedy_censor(st_c, cens_s)
        rd = jnwb.refractory_contamination(st_d, duration_s=dur, refractory_ms=tau_r_ms, censored_ms=0.5)
        # True fraction slightly adjusted only by ~0.05% censoring; track merged pre-censor f_c
        d_est.append(float(rd["contamination"]))
        d_true.append(f_c)

    # Analytical expectations at f_ref = median(a_true)
    f_ref = float(np.median(a_true))
    llobet_pair_rate = f_ref - 0.5 * (f_ref ** 2)
    anal_a = _analytic_hill_inverse((2.0 / 1.5) * llobet_pair_rate)
    anal_b = _analytic_hill_inverse(1.0 * llobet_pair_rate)
    anal_c = float(np.median(c_true))
    anal_d = float(np.median(d_true))

    payload = {
        "schema": "jnwb.p8_4.r55_hill_diagnosis.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "hill_worked_example_oracle": {
            "n_spikes": int(got_w["n_spikes"]),
            "n_violations": int(got_w["n_violations"]),
            "estimated": float(got_w["contamination"]),
            "expected": expected_w,
            "abs_err": abs_err_w,
            "passed_lt_1e12": bool(abs_err_w < 1e-12),
        },
        "ablation_r50": {
            "A_frozen_r55_spec": _summ(a_est, a_true, anal_a, a_sub),
            "B_uncensored_poisson_tauc0": _summ(b_est, b_true, anal_b, b_sub),
            "C_refractory_unit_tauc0": _summ(c_est, c_true, anal_c),
            "D_refractory_unit_censored05": _summ(d_est, d_true, anal_d),
        },
        "frozen_r55_seed8505": {
            "est": a_est[5],
            "true": a_true[5],
            "rel_err": float((a_est[5] - a_true[5]) / a_true[5]),
            "frac_violations_under_0p5ms": a_sub[5],
        },
        "diagnosis": (
            "jnwb.unit_quality.refractory_contamination implements Hill et al. (2011) Eq. 2 without algebraic error "
            f"(worked-example abs err {abs_err_w:.2e}). Frozen R5.5 overshoot arises from two benchmark-specification "
            "mismatches in run_p8_replications.py: (1) primary — passing censored_ms=0.5 on an uncensored spike train "
            "(inflating violations by tau_R/(tau_R-tau_C) = 2.0/1.5 = 4/3); (2) secondary — injecting unrefractory uniform "
            "Poisson spikes rather than a refractory contaminating unit (adding contaminant-contaminant pairs, "
            "Llobet et al. 2022). Frozen R5.5 remains FAIL verbatim in the compendium."
        ),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Oracle abs_err={abs_err_w:.2e}")
    for k, v in payload["ablation_r50"].items():
        print(
            f"  {k:30s}: est_med={v['est_median']*100:.2f}% "
            f"(true {v['true_median']*100:.2f}%, anal {v['analytic_prediction']*100:.2f}%), "
            f"within_25%={v['frac_within_25pct']*100:.0f}%"
        )
    print(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
