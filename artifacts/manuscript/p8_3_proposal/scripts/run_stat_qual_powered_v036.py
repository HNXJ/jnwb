#!/usr/bin/env python3
"""J4: Powered statistical qualification for R6.1 (n=400 AR(1) cluster-permutation FWER)
and R5.7 (R=100 independent 80x120 Gaussian nested-CV null realizations) on exact jnwb==0.3.6.

Preserves frozen p8.2 v036_40live_verification.json untouched.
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

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/stat_qual_powered_v036.json"


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()

    # R6.1: n=400 fresh AR(1) nulls (20 trials x 30 timepoints, phi=0.7, n_permutations=200)
    n_cl = 400
    fp_cl = 0
    for s in range(n_cl):
        rng = np.random.default_rng(700000 + s)
        a = np.zeros((20, 30), dtype=np.float64)
        b = np.zeros((20, 30), dtype=np.float64)
        for t in range(1, 30):
            a[:, t] = 0.7 * a[:, t - 1] + rng.normal(size=20)
            b[:, t] = 0.7 * b[:, t - 1] + rng.normal(size=20)
        res = jnwb.cluster_permutation_test(a, b, n_permutations=200, rng=700000 + s)
        if any(c.get("p_value", 1.0) < 0.05 for c in res["clusters"]):
            fp_cl += 1
    cl_lo, cl_hi = jnwb.clopper_pearson(fp_cl, n_cl, alpha=0.05)
    fwer = fp_cl / n_cl
    r61_ok = bool(cl_lo <= 0.05 <= cl_hi and cl_hi <= 0.09)
    print(f"R6.1 powered (n={n_cl}): fp={fp_cl}, FWER={fwer:.4f} [{cl_lo:.4f}, {cl_hi:.4f}], pass={r61_ok}", flush=True)

    # R5.7: R=100 fresh independent 80x120 Gaussian nulls (5-fold nested_cv_linear_svm)
    n_cv = 100
    y_null = np.array([0] * 40 + [1] * 40)
    accs = []
    for s in range(n_cv):
        rng = np.random.default_rng(710000 + s)
        X_null = rng.normal(size=(80, 120))
        ncv = jnwb.nested_cv_linear_svm(X_null, y_null, n_splits=5, rng=710000 + s)
        accs.append(float(ncv["accuracy"]))
    arr = np.asarray(accs, dtype=np.float64)
    mean_acc = float(np.mean(arr))
    se_acc = float(np.std(arr, ddof=1) / np.sqrt(n_cv))
    ci_lo = mean_acc - 1.96 * se_acc
    ci_hi = mean_acc + 1.96 * se_acc
    r57_ok = bool(abs(mean_acc - 0.50) <= 2.0 * se_acc and (ci_hi - ci_lo) <= 0.03)
    print(f"R5.7 powered (R={n_cv}): mean={mean_acc:.4f}, SE={se_acc:.4f}, 95% CI [{ci_lo:.4f}, {ci_hi:.4f}], width={ci_hi-ci_lo:.4f}, pass={r57_ok}", flush=True)

    payload = {
        "schema": "jnwb.p8_4.stat_qual_powered.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "elapsed_s": round(time.time() - t0, 2),
        "R6_1_cluster_fwer": {
            "n_null_runs": n_cl,
            "n_permutations": 200,
            "n_false_positives": fp_cl,
            "empirical_fwer": fwer,
            "ci95_lo": float(cl_lo),
            "ci95_hi": float(cl_hi),
            "criterion": "95% CP CI covers 0.05 and ci95_hi <= 0.09 (rules out >2x inflation)",
            "passed": r61_ok,
        },
        "R5_7_nested_cv_null": {
            "n_realizations": n_cv,
            "n_samples": 80,
            "n_features": 120,
            "mean_accuracy": mean_acc,
            "sd_accuracy": float(np.std(arr, ddof=1)),
            "se_accuracy": se_acc,
            "ci95_lo": float(ci_lo),
            "ci95_hi": float(ci_hi),
            "ci95_width": float(ci_hi - ci_lo),
            "criterion": "|mean - 0.50| <= 2*SE and 95% CI width <= 0.03",
            "passed": r57_ok,
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
