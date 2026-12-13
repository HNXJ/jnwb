"""Step 1 (p4.1): Dual schedule controls (B1), independent MNE Welch comparison (M9), & CSD grid."""
from __future__ import annotations

import json
import pathlib
import sys

import h5py
import mne
import numpy as np
import pynwb
from scipy import signal
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.spectral import compute_psd  # noqa: E402

EXCERPT = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "dandi_audit_p4_1.json"


def _cv_bal(X: np.ndarray, y: np.ndarray, cv) -> float:
    preds = np.empty_like(y)
    for tr, te in cv.split(X, y):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, C=1.0))
        clf.fit(X[tr], y[tr])
        preds[te] = clf.predict(X[te])
    return float(balanced_accuracy_score(y, preds))


def main() -> None:
    with pynwb.NWBHDF5IO(str(EXCERPT), "r") as io:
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

    # 1. Schedule analysis: full-table mod 4 vs grating-ordinal mod 4
    finite_mask = np.isfinite(orientations)
    finite_idx = np.flatnonzero(finite_mask)
    y_ori = orientations[finite_mask].astype(int)

    full_mod4 = finite_idx % 4
    grat_mod4 = np.arange(len(y_ori)) % 4

    cont_full = {
        str(m): {"45": int(np.sum((full_mod4 == m) & (y_ori == 45))), "135": int(np.sum((full_mod4 == m) & (y_ori == 135)))}
        for m in range(4)
    }
    cont_grat = {
        str(m): {"45": int(np.sum((grat_mod4 == m) & (y_ori == 45))), "135": int(np.sum((grat_mod4 == m) & (y_ori == 135)))}
        for m in range(4)
    }
    is_exact_period4 = bool(np.array_equal(y_ori, np.tile([45, 45, 45, 135], 25)))

    # Lag-1 transitions & matched-history (prev_ori == 45)
    lag1_table: dict[str, int] = {}
    for prev, curr in zip(y_ori[:-1], y_ori[1:]):
        k = f"{prev}->{curr}"
        lag1_table[k] = lag1_table.get(k, 0) + 1
    matched_hist_idx = [i for i in range(1, len(y_ori)) if y_ori[i - 1] == 45]
    y_matched = y_ori[matched_hist_idx]

    # 2. Extract neural features: prestimulus [-200, 0) ms, evoked [0, 300] ms, increment
    good_indices = np.flatnonzero(quality == "good")
    win_ms = (-200.0, 500.0)
    bin_ms = 20.0
    win_s = (-0.2, 0.5)
    pre_list, evok_list = [], []
    for uid in good_indices:
        rates = np.asarray(
            jnwb.bin_spikes(all_trains[int(uid)], window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"),
            dtype=float,
        )
        c_ms = np.linspace(win_ms[0] + bin_ms / 2.0, win_ms[1] - bin_ms / 2.0, rates.shape[1])
        pre_list.append(np.mean(rates[:, c_ms < 0.0], axis=1))
        evok_list.append(np.mean(rates[:, (c_ms >= 0.0) & (c_ms <= 300.0)], axis=1))
    X_pre = np.column_stack(pre_list)[finite_mask]
    X_evok = np.column_stack(evok_list)[finite_mask]
    X_inc = X_evok - X_pre

    cv_shuf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_seq = StratifiedKFold(n_splits=5, shuffle=False)

    acc_sched_full = _cv_bal(np.eye(4)[full_mod4], y_ori, cv_shuf)
    acc_sched_grat_shuf = _cv_bal(np.eye(4)[grat_mod4], y_ori, cv_shuf)
    acc_sched_grat_seq = _cv_bal(np.eye(4)[grat_mod4], y_ori, cv_seq)
    acc_pre_shuf = _cv_bal(X_pre, y_ori, cv_shuf)
    acc_pre_seq = _cv_bal(X_pre, y_ori, cv_seq)
    acc_evok_shuf = _cv_bal(X_evok, y_ori, cv_shuf)
    acc_evok_seq = _cv_bal(X_evok, y_ori, cv_seq)
    acc_inc_shuf = _cv_bal(X_inc, y_ori, cv_shuf)
    acc_inc_seq = _cv_bal(X_inc, y_ori, cv_seq)
    acc_matched_evok = _cv_bal(X_evok[matched_hist_idx], y_matched, cv_shuf)
    acc_matched_pre = _cv_bal(X_pre[matched_hist_idx], y_matched, cv_shuf)

    # Sequence-preserving within-trial swap null (1000 perms -> floor 1/1001)
    rng = np.random.default_rng(42)
    obs_diff = acc_evok_shuf - acc_pre_shuf
    swap_diffs = []
    for _ in range(1000):
        flip = rng.random(len(y_ori)) < 0.5
        Xa = np.where(flip[:, None], X_pre, X_evok)
        Xb = np.where(flip[:, None], X_evok, X_pre)
        swap_diffs.append(_cv_bal(Xa, y_ori, cv_shuf) - _cv_bal(Xb, y_ori, cv_shuf))
    p_swap = float((1 + sum(1 for dv in swap_diffs if dv >= obs_diff)) / (len(swap_diffs) + 1))

    # 3. Independent MNE implementation comparison (jnwb.spectral.compute_psd vs mne.time_frequency.psd_array_welch)
    clock = jnwb.derive_tick_clock([lfp_segs[s]["ticks"] for s in ("start", "window", "end")], all_trains)
    fs_lfp = float(clock.fs_hz)
    lfp_ch_by_t = np.asarray(lfp_segs["window"]["data"].T, dtype=float)
    t_s = clock.seconds(lfp_segs["window"]["ticks"])

    # Extract 100 grating-trial 0.35s epochs [0, 0.35]s (matching run_public_nwb_workflow.py)
    n_ep = int(round(0.35 * fs_lfp))
    epochs = np.stack([
        lfp_ch_by_t[:, int(np.searchsorted(t_s, t0)) : int(np.searchsorted(t_s, t0)) + n_ep]
        for t0 in onsets[finite_mask]
    ], axis=0)  # (100, 10, n_ep)

    f_jnwb, psd_jnwb = compute_psd(epochs, fs=fs_lfp, axis=-1, nperseg=256)
    psd_jnwb_mean = np.mean(psd_jnwb, axis=0)  # (10, n_freq)

    # Match Welch conventions: Hann window, n_fft=256, n_per_seg=256, n_overlap=128, remove_dc=True
    # Note: MNE psd_array_welch returns density (V^2/Hz) when window energy normalization is used; verify both!
    psd_mne_ep, f_mne = mne.time_frequency.psd_array_welch(
        epochs,
        sfreq=fs_lfp,
        fmin=0.0,
        fmax=np.inf,
        n_fft=256,
        n_overlap=128,
        n_per_seg=256,
        window="hann",
        remove_dc=True,
        average="mean",
        verbose=False,
    )
    psd_mne_mean = np.mean(psd_mne_ep, axis=0)
    # Check if MNE output='power' differs by ENBW or matches density directly
    f_mask = (f_jnwb >= 1.0) & (f_jnwb <= 120.0)
    rel_diff_direct = np.abs(psd_jnwb_mean[:, f_mask] - psd_mne_mean[:, f_mask]) / np.maximum(psd_jnwb_mean[:, f_mask], 1e-30)

    # Also compute explicit MNE-vs-SciPy ratio to document exact convention parity
    win = signal.get_window("hann", 256)
    enbw_hz = float(fs_lfp * np.sum(win ** 2) / (np.sum(win) ** 2))
    ratio_med = float(np.median(psd_mne_mean[:, f_mask] / np.maximum(psd_jnwb_mean[:, f_mask], 1e-30)))

    # 4. CSD smoothing grid at 80 um verified pitch
    n_pre, n_post = int(round(0.4 * fs_lfp)), int(round(0.4 * fs_lfp))
    erp_trials = [lfp_ch_by_t[:, int(np.searchsorted(t_s, t0)) - n_pre : int(np.searchsorted(t_s, t0)) + n_post] for t0 in onsets]
    erp_arr = np.mean(np.stack(erp_trials, axis=0), axis=0)
    times_ms_lfp = np.linspace(-400.0, 400.0, erp_arr.shape[1])

    csd_grid = []
    for sigma in (0.0, 0.5, 0.625, 1.0, 1.25, 1.5):
        sm_um = sigma * 80.0
        r_win = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=80.0, smooth_um=sm_um, sink_window_ms=(20.0, 200.0))
        r_def = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=80.0, smooth_um=sm_um)
        csd_grid.append({
            "sigma_contacts": sigma,
            "smooth_um": sm_um,
            "win_20_200": {
                "contact": int(r_win["strongest_contact"]),
                "z": float(r_win["strongest_z"]),
                "onset_ms": float(r_win["earliest_onset_ms"]),
                "mag": float(r_win["strongest_csd_magnitude"]),
            },
            "default_window": {
                "contact": int(r_def["strongest_contact"]),
                "z": float(r_def["strongest_z"]),
                "onset_ms": float(r_def["earliest_onset_ms"]),
                "mag": float(r_def["strongest_csd_magnitude"]),
            },
        })

    out = {
        "schedule_and_confound": {
            "is_exact_period4_45_45_45_135_x25": is_exact_period4,
            "full_table_mod4_contingency": cont_full,
            "grating_ordinal_mod4_contingency": cont_grat,
            "schedule_full_table_mod4_bal_acc": acc_sched_full,
            "schedule_grating_ordinal_mod4_shuf_bal_acc": acc_sched_grat_shuf,
            "schedule_grating_ordinal_mod4_seq_bal_acc": acc_sched_grat_seq,
            "lag1_transitions": lag1_table,
            "prestimulus_shuf_bal_acc": acc_pre_shuf,
            "prestimulus_seq_bal_acc": acc_pre_seq,
            "evoked_shuf_bal_acc": acc_evok_shuf,
            "evoked_seq_bal_acc": acc_evok_seq,
            "increment_shuf_bal_acc": acc_inc_shuf,
            "increment_seq_bal_acc": acc_inc_seq,
            "matched_prev45_evoked_bal_acc": acc_matched_evok,
            "matched_prev45_pre_bal_acc": acc_matched_pre,
            "within_trial_swap_null_1000": {
                "obs_evoked_minus_pre": float(obs_diff),
                "null_mean_diff": float(np.mean(swap_diffs)),
                "null_sd_diff": float(np.std(swap_diffs)),
                "p_value": p_swap,
                "p_floor_note": "1 / (1000 + 1) permutation floor; report as p <= 0.001",
            },
        },
        "independent_mne_welch_comparison": {
            "mne_version": mne.__version__,
            "n_epochs": int(epochs.shape[0]),
            "n_channels": int(epochs.shape[1]),
            "n_samples_per_epoch": int(epochs.shape[2]),
            "fs_hz": fs_lfp,
            "nperseg_nfft": 256,
            "noverlap": 128,
            "window": "hann",
            "freq_grid_max_abs_diff_hz": float(np.max(np.abs(f_jnwb - f_mne))),
            "direct_max_abs_diff": float(np.max(np.abs(psd_jnwb_mean[:, f_mask] - psd_mne_mean[:, f_mask]))),
            "direct_max_rel_diff": float(np.max(rel_diff_direct)),
            "direct_median_rel_diff": float(np.median(rel_diff_direct)),
            "median_mne_over_jnwb_ratio": ratio_med,
            "enbw_hz": enbw_hz,
        },
        "csd_smoothing_grid_80um": {
            "fwer_correction": "none (uncorrected per-contact peak z)",
            "grid": csd_grid,
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("Wrote", OUT_JSON)
    print("B1 full_mod4:", acc_sched_full, "grat_mod4:", acc_sched_grat_shuf, "exact_period4:", is_exact_period4)
    print("M9 MNE direct max_rel_diff:", out["independent_mne_welch_comparison"]["direct_max_rel_diff"], "ratio:", ratio_med)
    print("CSD grid z (20-200ms):", [(g["sigma_contacts"], round(g["win_20_200"]["z"], 3)) for g in csd_grid])


if __name__ == "__main__":
    main()
