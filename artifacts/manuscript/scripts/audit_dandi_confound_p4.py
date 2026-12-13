"""Step 2 (p4.0): DANDI 000253 period-4 confound controls, clock metadata, & CSD z-score mechanism."""
from __future__ import annotations

import json
import pathlib
import sys

import h5py
import numpy as np
from pynwb import NWBHDF5IO
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402

EXCERPT = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "dandi_confound_audit_p4.json"


def _cv_bal(X: np.ndarray, y: np.ndarray, cv) -> float:
    clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
    return float(np.mean(cross_val_score(clf, X, y, cv=cv, scoring="balanced_accuracy")))


def main() -> None:
    with NWBHDF5IO(str(EXCERPT), "r") as io:
        nwb = io.read()
        trials_df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        orientations = trials_df["orientation"].to_numpy(dtype=float)
        units_df = nwb.units.to_dataframe()
        quality = units_df["quality"].astype(str).to_numpy()
        all_trains = [np.asarray(t, dtype=float) for t in units_df["spike_times"]]

        lfp_cont = nwb.acquisition["probe_1_lfp"]
        lfp_segs = {}
        for seg in ("start", "window", "end"):
            ser = lfp_cont.electrical_series[f"probe_1_lfp_{seg}"]
            lfp_segs[seg] = {
                "data": np.asarray(ser.data[:], dtype=float) * float(ser.conversion),
                "ticks": np.asarray(ser.timestamps[:], dtype=float),
            }

    # HDF5 + provenance metadata clock verification
    prov = json.loads((REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.provenance.json").read_text(encoding="utf-8"))
    dev_fs = float(prov["source_values"]["declared_rates_hz"]["device_sampling_rate_hz"])
    eg_lfp_fs = float(prov["source_values"]["declared_rates_hz"]["electrode_group_lfp_sampling_rate_hz"])
    with h5py.File(str(EXCERPT), "r") as h:
        t_start_ticks = h["acquisition/probe_1_lfp/probe_1_lfp_start/timestamps"][:]
        t_end_ticks = h["acquisition/probe_1_lfp/probe_1_lfp_end/timestamps"][:]
        tick_step = float(np.median(np.diff(t_start_ticks)))
        first_tick = float(t_start_ticks[0])
        last_tick = float(t_end_ticks[-1])

    # 1. Exact schedule analysis on 100 finite-orientation trials
    finite_mask = np.isfinite(orientations)
    finite_idx = np.flatnonzero(finite_mask)
    y_ori = orientations[finite_mask].astype(int)
    pos_mod4 = (finite_idx % 4).tolist()
    # Check exact collinearity between y_ori and (finite_idx % 4)
    mod4_arr = finite_idx % 4
    contingency_mod4 = {
        str(m): {"45": int(np.sum((mod4_arr == m) & (y_ori == 45))), "135": int(np.sum((mod4_arr == m) & (y_ori == 135)))}
        for m in range(4)
    }

    # Lag-1 and Lag-2 history among finite trials
    lag1_table = {}
    for prev, curr in zip(y_ori[:-1], y_ori[1:]):
        k = f"{prev}->{curr}"
        lag1_table[k] = lag1_table.get(k, 0) + 1
    # Check which prev_ori values have both 45 and 135 as next_ori
    matched_hist_idx = [i for i in range(1, len(y_ori)) if y_ori[i - 1] == 45]
    y_matched = y_ori[matched_hist_idx]
    prev_45_counts = {"45": int(np.sum(y_matched == 45)), "135": int(np.sum(y_matched == 135))}

    # 2. Extract X_pre [-200, 0) ms, X_evoked [0, 300] ms, and X_inc = X_evoked - X_pre
    good_indices = np.flatnonzero(quality == "good")
    win_ms = (-200.0, 500.0)
    bin_ms = 20.0
    win_s = (-0.2, 0.5)
    pre_list, evok_list = [], []
    for uid in good_indices:
        rates = np.asarray(jnwb.bin_spikes(all_trains[int(uid)], window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"), dtype=float)
        c_ms = np.linspace(win_ms[0] + bin_ms / 2.0, win_ms[1] - bin_ms / 2.0, rates.shape[1])
        pre_list.append(np.mean(rates[:, c_ms < 0.0], axis=1))
        evok_list.append(np.mean(rates[:, (c_ms >= 0.0) & (c_ms <= 300.0)], axis=1))
    X_pre = np.column_stack(pre_list)[finite_mask]
    X_evok = np.column_stack(evok_list)[finite_mask]
    X_inc = X_evok - X_pre

    cv_shuf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_seq = StratifiedKFold(n_splits=5, shuffle=False)

    # Schedule-only control (one-hot mod4)
    X_sched = np.eye(4)[mod4_arr]
    acc_sched = _cv_bal(X_sched, y_ori, cv_shuf)

    # Prestimulus, evoked, increment, and matched-history (prev=45)
    acc_pre_shuf = _cv_bal(X_pre, y_ori, cv_shuf)
    acc_pre_seq = _cv_bal(X_pre, y_ori, cv_seq)
    acc_evok_shuf = _cv_bal(X_evok, y_ori, cv_shuf)
    acc_evok_seq = _cv_bal(X_evok, y_ori, cv_seq)
    acc_inc_shuf = _cv_bal(X_inc, y_ori, cv_shuf)
    acc_inc_seq = _cv_bal(X_inc, y_ori, cv_seq)
    acc_matched_evok = _cv_bal(X_evok[matched_hist_idx], y_matched, cv_shuf)
    acc_matched_pre = _cv_bal(X_pre[matched_hist_idx], y_matched, cv_shuf)

    # Experimentally justified null: within-trial (X_evok[k], X_pre[k]) swap preserving exact schedule (1000 perms)
    rng = np.random.default_rng(42)
    obs_diff_evok_minus_pre = acc_evok_shuf - acc_pre_shuf
    swap_diffs = []
    for _ in range(1000):
        flip = rng.random(len(y_ori)) < 0.5
        Xa = np.where(flip[:, None], X_pre, X_evok)
        Xb = np.where(flip[:, None], X_evok, X_pre)
        swap_diffs.append(_cv_bal(Xa, y_ori, cv_shuf) - _cv_bal(Xb, y_ori, cv_shuf))
    p_swap = float((1 + sum(1 for d in swap_diffs if d >= obs_diff_evok_minus_pre)) / (len(swap_diffs) + 1))

    # 3. Exact CSD z-score pitch-vs-smoothing proof
    clock = jnwb.derive_tick_clock([lfp_segs[s]["ticks"] for s in ("start", "window", "end")], all_trains)
    fs_lfp = float(clock.fs_hz)
    lfp_ch_by_t = lfp_segs["window"]["data"].T
    t_s = clock.seconds(lfp_segs["window"]["ticks"])
    n_pre, n_post = int(round(0.4 * fs_lfp)), int(round(0.4 * fs_lfp))
    erp_trials = [lfp_ch_by_t[:, int(np.searchsorted(t_s, t0)) - n_pre : int(np.searchsorted(t_s, t0)) + n_post] for t0 in onsets]
    erp_arr = np.mean(np.stack(erp_trials, axis=0), axis=0)
    times_ms_lfp = np.linspace(-400.0, 400.0, erp_arr.shape[1])

    csd_40_s50 = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=40.0, smooth_um=50.0, sink_window_ms=(20.0, 200.0))
    csd_80_s50 = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=80.0, smooth_um=50.0, sink_window_ms=(20.0, 200.0))
    csd_80_s100 = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=80.0, smooth_um=100.0, sink_window_ms=(20.0, 200.0))
    csd_40_s0 = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=40.0, smooth_um=0.0, sink_window_ms=(20.0, 200.0))
    csd_80_s0 = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=80.0, smooth_um=0.0, sink_window_ms=(20.0, 200.0))

    out = {
        "metadata_clock": {
            "device_sampling_rate_hz": dev_fs,
            "electrode_group_lfp_sampling_rate_hz": eg_lfp_fs,
            "lfp_timestamp_step_ticks": tick_step,
            "nominal_ratio_hz": float(dev_fs / tick_step),
            "first_tick": first_tick,
            "last_tick": last_tick,
            "derived_clock_fs_hz": fs_lfp,
        },
        "schedule_and_confound": {
            "contingency_mod4": contingency_mod4,
            "lag1_transitions": lag1_table,
            "matched_history_prev45_counts": prev_45_counts,
            "schedule_only_mod4_bal_acc": acc_sched,
            "prestimulus_shuf_bal_acc": acc_pre_shuf,
            "prestimulus_seq_bal_acc": acc_pre_seq,
            "evoked_shuf_bal_acc": acc_evok_shuf,
            "evoked_seq_bal_acc": acc_evok_seq,
            "increment_shuf_bal_acc": acc_inc_shuf,
            "increment_seq_bal_acc": acc_inc_seq,
            "matched_prev45_evoked_bal_acc": acc_matched_evok,
            "matched_prev45_pre_bal_acc": acc_matched_pre,
            "within_trial_swap_null_1000": {
                "obs_evoked_minus_pre": float(obs_diff_evok_minus_pre),
                "null_mean_diff": float(np.mean(swap_diffs)),
                "null_sd_diff": float(np.std(swap_diffs)),
                "p_value": p_swap,
            },
        },
        "csd_pitch_mechanism": {
            "pitch40_smooth50_sigma1.25": {
                "z": float(csd_40_s50["strongest_z"]),
                "mag": float(csd_40_s50["strongest_csd_magnitude"]),
            },
            "pitch80_smooth50_sigma0.625": {
                "z": float(csd_80_s50["strongest_z"]),
                "mag": float(csd_80_s50["strongest_csd_magnitude"]),
            },
            "pitch80_smooth100_sigma1.25": {
                "z": float(csd_80_s100["strongest_z"]),
                "mag": float(csd_80_s100["strongest_csd_magnitude"]),
            },
            "pitch40_smooth0": {
                "z": float(csd_40_s0["strongest_z"]),
                "mag": float(csd_40_s0["strongest_csd_magnitude"]),
            },
            "pitch80_smooth0": {
                "z": float(csd_80_s0["strongest_z"]),
                "mag": float(csd_80_s0["strongest_csd_magnitude"]),
            },
            "z_diff_matched_sigma1.25": float(abs(csd_40_s50["strongest_z"] - csd_80_s100["strongest_z"])),
            "z_diff_unsmoothed": float(abs(csd_40_s0["strongest_z"] - csd_80_s0["strongest_z"])),
            "mag_ratio_40_over_80_unsmoothed": float(csd_40_s0["strongest_csd_magnitude"] / csd_80_s0["strongest_csd_magnitude"]),
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    print("Schedule-only mod4 bal acc:", acc_sched, "Pre bal acc:", acc_pre_shuf, "Evoked:", acc_evok_shuf, "Inc:", acc_inc_shuf, "p_swap:", p_swap)
    print("CSD z matched sigma=1.25 diff:", out["csd_pitch_mechanism"]["z_diff_matched_sigma1.25"], "unsmoothed diff:", out["csd_pitch_mechanism"]["z_diff_unsmoothed"])


if __name__ == "__main__":
    main()
