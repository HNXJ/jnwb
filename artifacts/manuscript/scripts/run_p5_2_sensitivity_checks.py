"""Tier 2 sensitivity checks for JNWB p5.2 (equal-duration DANDI swap + true GI known-band oracle & vFLIP2 recovery)."""
from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_var] = "1"

import concurrent.futures as futures  # noqa: E402
import json
import pathlib
import sys
import time

import numpy as np
import pynwb
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar import gain_invariant_psd, vflip2, vflip_gi  # noqa: E402
from jnwb.testing import synth_vflip2_crossover  # noqa: E402

EXCERPT = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
FROZEN_DANDI = REPO_ROOT / "artifacts" / "manuscript" / "results" / "dandi_audit_p4_1.json"
FROZEN_VFLIP = REPO_ROOT / "artifacts" / "manuscript" / "results" / "vflip_gi_identifiability_p4_1.json"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "p5_2_sensitivity_checks.json"

N_CONTACTS = 32
SPACING_UM = 100.0
FS = 1000.0
N_SAMPLES = 5000
MAX_WORKERS = 10


def _cv_bal(X: np.ndarray, y: np.ndarray, cv) -> float:
    preds = np.empty_like(y)
    for tr, te in cv.split(X, y):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, C=1.0))
        clf.fit(X[tr], y[tr])
        preds[te] = clf.predict(X[te])
    return float(balanced_accuracy_score(y, preds))


def run_equal_duration_swap_check() -> dict:
    with pynwb.NWBHDF5IO(str(EXCERPT), "r") as io:
        nwb = io.read()
        trials_df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        orientations = trials_df["orientation"].to_numpy(dtype=float)
        units_df = nwb.units.to_dataframe()
        quality = units_df["quality"].astype(str).to_numpy()
        all_trains = [np.asarray(t, dtype=float) for t in units_df["spike_times"]]

    finite_mask = np.isfinite(orientations)
    y_ori = orientations[finite_mask].astype(int)
    good_indices = np.flatnonzero(quality == "good")

    win_ms, bin_ms, win_s = (-200.0, 500.0), 20.0, (-0.2, 0.5)
    pre_list, evok200_list = [], []
    n_pre_bins, n_evok200_bins = 0, 0
    for uid in good_indices:
        rates = np.asarray(
            jnwb.bin_spikes(all_trains[int(uid)], window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"),
            dtype=float,
        )
        c_ms = np.linspace(win_ms[0] + bin_ms / 2.0, win_ms[1] - bin_ms / 2.0, rates.shape[1])
        pre_mask = (c_ms >= -200.0) & (c_ms < 0.0)
        evok200_mask = (c_ms >= 0.0) & (c_ms < 200.0)
        n_pre_bins = int(np.sum(pre_mask))
        n_evok200_bins = int(np.sum(evok200_mask))
        assert n_pre_bins == 10 and n_evok200_bins == 10
        pre_list.append(np.mean(rates[:, pre_mask], axis=1))
        evok200_list.append(np.mean(rates[:, evok200_mask], axis=1))

    X_pre = np.column_stack(pre_list)[finite_mask]
    X_evok200 = np.column_stack(evok200_list)[finite_mask]
    X_inc200 = X_evok200 - X_pre

    cv_shuf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_seq = StratifiedKFold(n_splits=5, shuffle=False)

    acc_pre_shuf = _cv_bal(X_pre, y_ori, cv_shuf)
    acc_evok200_shuf = _cv_bal(X_evok200, y_ori, cv_shuf)
    acc_evok200_seq = _cv_bal(X_evok200, y_ori, cv_seq)
    acc_inc200_shuf = _cv_bal(X_inc200, y_ori, cv_shuf)

    frozen_dandi = json.loads(FROZEN_DANDI.read_text(encoding="utf-8"))
    frozen_pre = float(frozen_dandi["schedule_and_confound"]["prestimulus_shuf_bal_acc"])
    assert abs(acc_pre_shuf - frozen_pre) < 1e-12, f"pre_shuf mismatch: {acc_pre_shuf} vs {frozen_pre}"

    rng = np.random.default_rng(42)
    obs_diff = acc_evok200_shuf - acc_pre_shuf
    swap_diffs = []
    for _ in range(1000):
        flip = rng.random(len(y_ori)) < 0.5
        Xa = np.where(flip[:, None], X_pre, X_evok200)
        Xb = np.where(flip[:, None], X_evok200, X_pre)
        swap_diffs.append(_cv_bal(Xa, y_ori, cv_shuf) - _cv_bal(Xb, y_ori, cv_shuf))
    p_swap = float((1 + sum(1 for dv in swap_diffs if dv >= obs_diff)) / (len(swap_diffs) + 1))

    return {
        "n_grating_trials": int(len(y_ori)),
        "n_good_units": int(len(good_indices)),
        "pre_window_ms": [-200.0, 0.0],
        "evok_window_ms": [0.0, 200.0],
        "n_pre_bins": n_pre_bins,
        "n_evok_bins": n_evok200_bins,
        "acc_pre_shuf": acc_pre_shuf,
        "acc_evok200_shuf": acc_evok200_shuf,
        "acc_evok200_seq": acc_evok200_seq,
        "acc_inc200_shuf": acc_inc200_shuf,
        "obs_diff_200": float(obs_diff),
        "null_mean_diff": float(np.mean(swap_diffs)),
        "null_sd_diff": float(np.std(swap_diffs)),
        "p_value": p_swap,
        "frozen_pre_shuf_replay_ok": True,
    }


def _lfp_to_trial_periodograms(lfp: np.ndarray, trial_len: int = 1000) -> np.ndarray:
    n_tr = lfp.shape[1] // trial_len
    chunks = lfp[:, : n_tr * trial_len].reshape(lfp.shape[0], n_tr, trial_len)
    win = np.hanning(trial_len)
    scale = 1.0 / (FS * np.sum(win ** 2))
    seg = chunks * win[None, None, :]
    spec = np.fft.rfft(seg, axis=-1)
    psd = (np.abs(spec) ** 2) * scale
    psd[:, :, 1:-1] *= 2.0
    return np.transpose(psd[:, :, 1 : trial_len // 2 + 1], (1, 0, 2))


def _oracle_crossover_from_psd(psd: np.ndarray, freqs: np.ndarray) -> float:
    low_m = (freqs >= 13.0) & (freqs <= 23.0)
    high_m = (freqs >= 60.0) & (freqs <= 90.0)
    low_c = np.mean(psd[:, low_m], axis=1)
    high_c = np.mean(psd[:, high_m], axis=1)
    low_n = low_c / max(float(np.max(low_c)), 1e-30)
    high_n = high_c / max(float(np.max(high_c)), 1e-30)
    diff = low_n - high_n
    for i in range(len(diff) - 1):
        if diff[i] >= 0.0 and diff[i + 1] <= 0.0 and (diff[i] - diff[i + 1]) > 1e-12:
            return float(i + diff[i] / (diff[i] - diff[i + 1]))
    return float(np.argmin(np.abs(diff)))


def _log_contrast_crossover(psd: np.ndarray, freqs: np.ndarray) -> float:
    low_m = (freqs >= 13.0) & (freqs <= 23.0)
    high_m = (freqs >= 60.0) & (freqs <= 90.0)
    log_p = np.log(np.maximum(psd, 1e-30))
    lam = np.mean(log_p[:, high_m], axis=1) - np.mean(log_p[:, low_m], axis=1)  # negative low, positive high -> ascending
    for i in range(len(lam) - 1):
        if lam[i] <= 0.0 and lam[i + 1] >= 0.0 and (lam[i + 1] - lam[i]) > 1e-12:
            return float(i + (-lam[i]) / (lam[i + 1] - lam[i]))
    return float(np.argmin(np.abs(lam)))


def _eval_gi_worker(args):
    seed, snr, z0, gain_mode = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=int(z0), snr=snr, rng=rng)
    lfp = rec.lfp
    if gain_mode == "random":
        gains = np.exp(rng.uniform(-np.log(2.0), np.log(2.0), size=N_CONTACTS))
        lfp = gains[:, None] * lfp

    psd = np.mean(_lfp_to_trial_periodograms(lfp), axis=0)
    freqs = np.arange(1, psd.shape[1] + 1, dtype=float)

    r2 = vflip2(psd, freqs, contact_spacing_um=SPACING_UM)
    rgi = vflip_gi(psd, freqs, contact_spacing_um=SPACING_UM)

    p_gi = gain_invariant_psd(psd, freqs, norm_band_hz=(5.0, 149.0))
    z_true_gi_maxnorm = _oracle_crossover_from_psd(p_gi, freqs)
    z_true_gi_logcontrast = _log_contrast_crossover(psd, freqs)

    return {
        "z0": int(z0),
        "v2_acc": bool(r2.accepted),
        "v2_cross": float(r2.crossover_channel) if r2.crossover_channel is not None else None,
        "gi_acc": bool(rgi.accepted),
        "gi_cross": float(rgi.crossover_channel) if rgi.crossover_channel is not None else None,
        "true_gi_maxnorm": z_true_gi_maxnorm,
        "true_gi_logcontrast": z_true_gi_logcontrast,
    }


def run_true_gi_oracle_and_vflip2_check() -> dict:
    # Verify exact gain invariance on a random-gain witness probe
    rng_test = np.random.default_rng(777)
    rec_test = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=15, snr=4.0, rng=rng_test)
    psd0 = np.mean(_lfp_to_trial_periodograms(rec_test.lfp), axis=0)
    freqs0 = np.arange(1, psd0.shape[1] + 1, dtype=float)
    gains_test = np.exp(rng_test.uniform(-np.log(2.0), np.log(2.0), size=N_CONTACTS))
    psd1 = (gains_test ** 2)[:, None] * psd0
    err_maxnorm = abs(
        _oracle_crossover_from_psd(gain_invariant_psd(psd0, freqs0, norm_band_hz=(5.0, 149.0)), freqs0)
        - _oracle_crossover_from_psd(gain_invariant_psd(psd1, freqs0, norm_band_hz=(5.0, 149.0)), freqs0)
    )
    err_logcon = abs(_log_contrast_crossover(psd0, freqs0) - _log_contrast_crossover(psd1, freqs0))
    assert err_maxnorm < 1e-12 and err_logcon < 1e-12, (err_maxnorm, err_logcon)

    frozen_vflip = json.loads(FROZEN_VFLIP.read_text(encoding="utf-8"))["oracle_decomposition"]

    root_ss = np.random.SeedSequence(2026121304)
    _cal_ss, eval_ss = root_ss.spawn(2)

    cells = {}
    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        for snr in (1.0, 2.0, 4.0, 8.0):
            for mode in ("uniform", "random"):
                key = f"snr{int(snr)}_{mode}"
                tasks = [(k, snr, 8 + (i % 16), mode) for i, k in enumerate(eval_ss.spawn(200))]
                rows = list(pool.map(_eval_gi_worker, tasks))

                gi_acc = [r for r in rows if r["gi_acc"] and r["gi_cross"] is not None]
                gi_1c = float(sum(1 for r in gi_acc if abs(r["gi_cross"] - r["z0"]) <= 1.0) / 200)
                frozen_gi_1c = float(frozen_vflip[key]["gi_1c_vs_z0"])
                assert abs(gi_1c - frozen_gi_1c) < 1e-12, f"Replay mismatch on {key}: {gi_1c} vs {frozen_gi_1c}"

                v2_acc = [r for r in rows if r["v2_acc"] and r["v2_cross"] is not None]
                v2_1c_uncond = float(sum(1 for r in v2_acc if abs(r["v2_cross"] - r["z0"]) <= 1.0) / 200)
                v2_1c_cond = float(sum(1 for r in v2_acc if abs(r["v2_cross"] - r["z0"]) <= 1.0) / len(v2_acc)) if v2_acc else 0.0
                v2_errs = [abs(r["v2_cross"] - r["z0"]) for r in v2_acc]

                mn_errs = [abs(r["true_gi_maxnorm"] - r["z0"]) for r in rows]
                lc_errs = [abs(r["true_gi_logcontrast"] - r["z0"]) for r in rows]

                cells[key] = {
                    "n_total": 200,
                    "replay_gi_1c_vs_z0": gi_1c,
                    "true_gi_maxnorm_1c_vs_z0": float(sum(1 for e in mn_errs if e <= 1.0) / 200),
                    "true_gi_maxnorm_med_abs_err": float(np.median(mn_errs)),
                    "true_gi_logcontrast_1c_vs_z0": float(sum(1 for e in lc_errs if e <= 1.0) / 200),
                    "true_gi_logcontrast_med_abs_err": float(np.median(lc_errs)),
                    "vflip2_accept_rate": float(len(v2_acc) / 200),
                    "vflip2_1c_vs_z0_uncond": v2_1c_uncond,
                    "vflip2_1c_vs_z0_given_acc": v2_1c_cond,
                    "vflip2_med_abs_err_vs_z0": float(np.median(v2_errs)) if v2_errs else None,
                }

    return {
        "invariance_check": {
            "maxnorm_gain_diff": float(err_maxnorm),
            "logcontrast_gain_diff": float(err_logcon),
        },
        "exact_seed_replay_ok": True,
        "cells": cells,
    }


def main() -> None:
    t0 = time.time()
    dandi_swap = run_equal_duration_swap_check()
    vflip_checks = run_true_gi_oracle_and_vflip2_check()
    out = {
        "dandi_equal_duration_swap_200ms": dandi_swap,
        "true_gi_oracle_and_vflip2": vflip_checks,
        "elapsed_s": round(time.time() - t0, 2),
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("Wrote", OUT_JSON, f"in {out['elapsed_s']}s")
    print(
        "DANDI 200ms swap:",
        f"pre={dandi_swap['acc_pre_shuf']:.3f}",
        f"evok200={dandi_swap['acc_evok200_shuf']:.3f}",
        f"inc200={dandi_swap['acc_inc200_shuf']:.3f}",
        f"p={dandi_swap['p_value']:.4f}",
    )
    for k, v in vflip_checks["cells"].items():
        print(
            k,
            f"GI={v['replay_gi_1c_vs_z0']:.3f}",
            f"TrueGI_MN={v['true_gi_maxnorm_1c_vs_z0']:.3f}({v['true_gi_maxnorm_med_abs_err']:.2f}c)",
            f"TrueGI_LC={v['true_gi_logcontrast_1c_vs_z0']:.3f}({v['true_gi_logcontrast_med_abs_err']:.2f}c)",
            f"v2={v['vflip2_1c_vs_z0_uncond']:.3f}(acc={v['vflip2_accept_rate']:.2f},med={v['vflip2_med_abs_err_vs_z0']:.1f}c)",
        )


if __name__ == "__main__":
    main()
