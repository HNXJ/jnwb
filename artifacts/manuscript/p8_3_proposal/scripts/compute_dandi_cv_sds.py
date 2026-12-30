#!/usr/bin/env python3
"""Compute deterministic 5-fold stratified CV accuracies and fold SDs for DANDI 000253 Fig. 3C.

Matches artifacts/manuscript/results/dandi_audit_p4_1.json (schedule_and_confound)
and writes artifacts/manuscript/p8_3_proposal/results/dandi_cv_fold_sds_v036.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from pynwb import NWBHDF5IO
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/dandi_cv_fold_sds_v036.json"
REF_JSON = REPO / "artifacts/manuscript/results/dandi_audit_p4_1.json"


def _cv_stats(X: np.ndarray, y: np.ndarray, seed: int = 0) -> dict:
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    scores = []
    for tr, te in skf.split(X, y):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
        clf.fit(X[tr], y[tr])
        scores.append(float(balanced_accuracy_score(y[te], clf.predict(X[te]))))
    arr = np.asarray(scores, dtype=float)
    return {
        "mean": float(np.mean(arr)),
        "sd_ddof1": float(np.std(arr, ddof=1)),
        "fold_scores": [round(float(v), 6) for v in arr],
    }


def main() -> int:
    nwb_path = REPO / "examples/data/dandi000253_excerpt.nwb"
    with NWBHDF5IO(str(nwb_path), "r") as io:
        nwb = io.read()
        df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = df["start_time"].to_numpy(float)
        ori = df["orientation"].to_numpy(float)
        g_idx = np.where(np.isfinite(ori))[0]
        g_onsets = onsets[g_idx]
        g_ori = ori[g_idx]
        y = (g_ori > 90.0).astype(int)
        prev_ori = np.array([ori[i - 1] if i > 0 else np.nan for i in g_idx], dtype=float)
        m45 = np.isclose(prev_ori, 45.0)

        units_df = nwb.units.to_dataframe()
        good_idx = np.where(units_df["quality"].to_numpy() == "good")[0]
        csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)
        centers = np.linspace(-190.0, 490.0, 35)
        bmask = centers < 0.0
        emask = (centers >= 0.0) & (centers <= 300.0)

        X_pre = np.zeros((len(g_onsets), len(good_idx)), dtype=float)
        X_evk = np.zeros((len(g_onsets), len(good_idx)), dtype=float)
        for ui, uid in enumerate(good_idx):
            sp = csr.unit_spikes(int(uid))
            r = np.asarray(jnwb.bin_spikes(sp, window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=g_onsets, output="rate"), float)
            X_pre[:, ui] = r[:, bmask].mean(1)
            X_evk[:, ui] = r[:, emask].mean(1)

    X_inc = X_evk - X_pre
    X_full_mod4 = np.eye(4)[g_idx % 4]
    X_ord_mod4 = np.eye(4)[np.arange(len(g_idx)) % 4]

    # Exact match to audit_dandi_p4_1.py: StratifiedKFold(shuffle=True, random_state=42)
    res = {
        "full_table_mod4": _cv_stats(X_full_mod4, y, seed=42),
        "grating_ord_mod4": _cv_stats(X_ord_mod4, y, seed=42),
        "prestim_all": _cv_stats(X_pre, y, seed=42),
        "prestim_prev45": _cv_stats(X_pre[m45], y[m45], seed=42),
        "evoked_all": _cv_stats(X_evk, y, seed=42),
        "evoked_prev45": _cv_stats(X_evk[m45], y[m45], seed=42),
        "increment_all": _cv_stats(X_inc, y, seed=42),
    }

    ref = json.loads(REF_JSON.read_text(encoding="utf-8"))["schedule_and_confound"]
    checks = [
        ("full_table_mod4", "schedule_full_table_mod4_bal_acc"),
        ("grating_ord_mod4", "schedule_grating_ordinal_mod4_shuf_bal_acc"),
        ("prestim_all", "prestimulus_shuf_bal_acc"),
        ("evoked_prev45", "matched_prev45_evoked_bal_acc"),
        ("evoked_all", "evoked_shuf_bal_acc"),
        ("increment_all", "increment_shuf_bal_acc"),
    ]
    for rk, fk in checks:
        assert abs(res[rk]["mean"] - float(ref[fk])) < 1e-3, (rk, res[rk]["mean"], ref[fk])
    for k, v in res.items():
        print(f"  {k:18s}: mean={v['mean']:.4f} +/- {v['sd_ddof1']:.4f}  folds={v['fold_scores']}")
    print("ALL 6 REFERENCE ASSERTIONS PASSED (< 1e-3)")

    payload = {
        "schema": "jnwb.p8_4.dandi_cv_fold_sds.v1",
        "jnwb_version": jnwb.__version__,
        "n_trials_grating": int(len(g_idx)),
        "n_trials_prev45": int(np.sum(m45)),
        "n_good_units": int(len(good_idx)),
        "cv": "StratifiedKFold(n_splits=5, shuffle=True, random_state=42); StandardScaler + LogisticRegression(max_iter=1000)",
        "results": res,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
