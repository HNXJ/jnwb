"""Priority 2: Deep independent audit of the public DANDI 000253 workflow (p3.0).

Inspects HDF5/PyNWB directly for:
1. Exact file & upstream DANDI asset provenance.
2. Orientation trial sequence, runs test, lag-1 autocorrelation, and 4 CV/null schemes
   (shuffled CV + IID null, chronological/contiguous CV, circular-shift null, class_weight,
   strict unit QC, and C regularization sweep).
3. Unit obs_intervals coverage and paired t-test vs Wilcoxon signed-rank BH-FDR overlap.
4. Exact physical VISpm electrode geometry (pitch_um, depth ordering), spike-LFP clock
   verification (+-10 ms), CSD sensitivity, and jnwb.spectral vs jnwb.mne PSD parity.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from typing import Any

import mne
import numpy as np
from pynwb import NWBHDF5IO
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.spectral import aggregate_to_db, compute_psd  # noqa: E402
from jnwb.statistics import fdr_correct  # noqa: E402

EXCERPT = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
PROVENANCE = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.provenance.json"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "public_nwb_workflow_audit_p3.json"


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _runs_test(binary_seq: np.ndarray) -> dict[str, Any]:
    """Wald-Wolfowitz runs test on a 0/1 binary sequence."""
    seq = np.asarray(binary_seq, dtype=int)
    n1 = int(np.sum(seq == 1))
    n0 = int(np.sum(seq == 0))
    n = n0 + n1
    runs = 1 + int(np.sum(seq[1:] != seq[:-1]))
    exp_runs = 1.0 + (2.0 * n0 * n1) / n
    var_runs = (2.0 * n0 * n1 * (2.0 * n0 * n1 - n)) / (n * n * (n - 1))
    z = (runs - exp_runs) / np.sqrt(var_runs) if var_runs > 0 else 0.0
    p = float(2.0 * stats.norm.sf(abs(z)))
    r1 = float(np.corrcoef(seq[:-1], seq[1:])[0, 1])
    return {
        "n_0": n0,
        "n_1": n1,
        "observed_runs": runs,
        "expected_runs": float(exp_runs),
        "z_stat": float(z),
        "p_value": p,
        "lag1_autocorr": r1,
    }


def _xcorr_lag(trace: np.ndarray, times_s: np.ndarray, spikes: np.ndarray, fs: float) -> tuple[float, float]:
    edges = np.r_[times_s, times_s[-1] + 1.0 / fs] - 0.5 / fs
    counts = np.histogram(spikes, bins=edges)[0].astype(np.float64)
    c = (counts - counts.mean()) / counts.std()
    x = (trace - trace.mean()) / trace.std()
    m = int(round(0.050 * fs))
    n = x.size
    lags = np.arange(-m, m + 1)
    r = np.array([np.mean(c[max(0, k):n + min(0, k)] * x[max(0, -k):n - max(0, k)]) for k in lags])
    best = int(np.argmax(np.abs(r)))
    return float(lags[best] / fs), float(r[best])


def main() -> None:
    prov = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    live_sha = _sha256_file(EXCERPT)
    live_size = EXCERPT.stat().st_size
    assert live_sha == prov["excerpt"]["sha256"]
    assert live_size == prov["excerpt"]["size_bytes"]

    with NWBHDF5IO(str(EXCERPT), "r") as io:
        nwb = io.read()
        trials_df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        stops = trials_df["stop_time"].to_numpy(dtype=float)
        orientations = trials_df["orientation"].to_numpy(dtype=float)
        stim_names = trials_df["stimulus_name"].astype(str).to_numpy()

        units_df = nwb.units.to_dataframe()
        quality = units_df["quality"].astype(str).to_numpy()
        isi_viol = units_df["isi_violations"].to_numpy(dtype=float)
        pres_ratio = units_df["presence_ratio"].to_numpy(dtype=float)
        snr_vals = units_df["snr"].to_numpy(dtype=float)
        all_trains = [np.asarray(t, dtype=float) for t in units_df["spike_times"]]
        obs_intervals = [np.asarray(o, dtype=float) for o in units_df["obs_intervals"]]

        lfp_cont = nwb.acquisition["probe_1_lfp"]
        lfp_segs = {}
        for seg in ("start", "window", "end"):
            ser = lfp_cont.electrical_series[f"probe_1_lfp_{seg}"]
            lfp_segs[seg] = {
                "data": np.asarray(ser.data[:], dtype=float) * float(ser.conversion),
                "ticks": np.asarray(ser.timestamps[:], dtype=float),
            }
        lfp_elec = lfp_cont.electrical_series["probe_1_lfp_window"].electrodes.to_dataframe()

    # 1. Electrode geometry & CSD orientation audit
    vert_pos = lfp_elec["probe_vertical_position"].to_numpy(dtype=float)
    horiz_pos = lfp_elec["probe_horizontal_position"].to_numpy(dtype=float)
    y_ccf = lfp_elec["y"].to_numpy(dtype=float)
    locs = lfp_elec["location"].astype(str).tolist()
    diffs_vert = np.diff(vert_pos)
    elec_ids = lfp_elec.index.to_numpy(dtype=int).tolist()

    # 2. Spike-LFP clock alignment check (+-10 ms across start, window, end)
    clock = jnwb.derive_tick_clock([lfp_segs[s]["ticks"] for s in ("start", "window", "end")], all_trains)
    fs_lfp = float(clock.fs_hz)
    good_mask = quality == "good"
    good_indices = np.flatnonzero(good_mask)
    all_good_spikes = np.sort(np.concatenate([all_trains[i] for i in good_indices]))
    t_win = clock.seconds(lfp_segs["window"]["ticks"])
    win_corrs = [_xcorr_lag(lfp_segs["window"]["data"][:, j], t_win, all_good_spikes, fs_lfp) for j in range(10)]
    best_ch = int(np.argmax([abs(r) for _, r in win_corrs]))
    clock_lags = {}
    for seg in ("start", "window", "end"):
        lag_s, r_val = _xcorr_lag(lfp_segs[seg]["data"][:, best_ch], clock.seconds(lfp_segs[seg]["ticks"]), all_good_spikes, fs_lfp)
        clock_lags[seg] = {"lag_ms": float(lag_s * 1e3), "corr": float(r_val)}

    # 3. Unit obs_intervals coverage + paired t-test vs Wilcoxon BH-FDR
    win_ms = (-200.0, 500.0)
    bin_ms = 20.0
    win_s = (-0.2, 0.5)
    lo_req = float(onsets.min() + win_s[0])
    hi_req = float(onsets.max() + win_s[1])
    obs_covered = 0
    p_t_list, p_w_list, unit_evoked_rates = [], [], []
    for uid in good_indices:
        cov = any(float(a) <= lo_req and hi_req <= float(b) for a, b in obs_intervals[int(uid)])
        if cov:
            obs_covered += 1
        rates = np.asarray(jnwb.bin_spikes(all_trains[int(uid)], window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"), dtype=float)
        c_ms = np.linspace(win_ms[0] + bin_ms / 2.0, win_ms[1] - bin_ms / 2.0, rates.shape[1])
        b_tr = np.mean(rates[:, c_ms < 0.0], axis=1)
        e_tr = np.mean(rates[:, (c_ms >= 0.0) & (c_ms <= 300.0)], axis=1)
        _, pt = stats.ttest_rel(e_tr, b_tr)
        if not np.isfinite(pt):
            pt = 1.0
        diff = e_tr - b_tr
        if np.all(diff == 0.0):
            pw = 1.0
        else:
            _, pw = stats.wilcoxon(e_tr, b_tr, zero_method="wilcox")
            if not np.isfinite(pw):
                pw = 1.0
        p_t_list.append(float(pt))
        p_w_list.append(float(pw))
        unit_evoked_rates.append(e_tr)

    q_t = fdr_correct(p_t_list, method="bh")
    q_w = fdr_correct(p_w_list, method="bh")
    sig_t = {int(uid) for uid, q in zip(good_indices, q_t) if q < 0.05}
    sig_w = {int(uid) for uid, q in zip(good_indices, q_w) if q < 0.05}

    # 4. Trial sequence & decoding sensitivity audit
    finite_mask = np.isfinite(orientations)
    y_ori = orientations[finite_mask].astype(int)
    y_bin = (y_ori == 135).astype(int)
    runs_info = _runs_test(y_bin)
    itis = np.diff(onsets)
    X_pop = np.column_stack(unit_evoked_rates)[finite_mask]

    rng = np.random.default_rng(42)
    cv_shuf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_seq = StratifiedKFold(n_splits=5, shuffle=False)
    cv_block = KFold(n_splits=5, shuffle=False)
    clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
    clf_bal = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42))

    acc_shuf_raw = float(np.mean(cross_val_score(clf, X_pop, y_ori, cv=cv_shuf)))
    acc_shuf_bal = float(np.mean(cross_val_score(clf, X_pop, y_ori, cv=cv_shuf, scoring="balanced_accuracy")))
    acc_seq_bal = float(np.mean(cross_val_score(clf, X_pop, y_ori, cv=cv_seq, scoring="balanced_accuracy")))
    # Contiguous block CV: check if every fold has both classes
    block_fold_bal = []
    for tr_idx, te_idx in cv_block.split(X_pop, y_ori):
        if len(np.unique(y_ori[tr_idx])) == 2 and len(np.unique(y_ori[te_idx])) == 2:
            clf.fit(X_pop[tr_idx], y_ori[tr_idx])
            pred = clf.predict(X_pop[te_idx])
            # balanced accuracy in fold
            tp = np.sum((pred == 135) & (y_ori[te_idx] == 135)) / max(1, np.sum(y_ori[te_idx] == 135))
            tn = np.sum((pred == 45) & (y_ori[te_idx] == 45)) / max(1, np.sum(y_ori[te_idx] == 45))
            block_fold_bal.append(float(0.5 * (tp + tn)))

    acc_cw_bal = float(np.mean(cross_val_score(clf_bal, X_pop, y_ori, cv=cv_shuf, scoring="balanced_accuracy")))

    # Strict QC units
    strict_mask = good_mask & (isi_viol < 0.05) & (pres_ratio > 0.9) & (snr_vals > 2.0)
    strict_cols = np.flatnonzero(strict_mask[good_indices])
    acc_strict_bal = float(np.mean(cross_val_score(clf, X_pop[:, strict_cols], y_ori, cv=cv_shuf, scoring="balanced_accuracy")))

    # C sweep
    c_sweep = {}
    for c_val in (0.01, 0.1, 1.0, 10.0):
        c_pipe = make_pipeline(StandardScaler(), LogisticRegression(C=c_val, max_iter=1000, random_state=42))
        c_sweep[str(c_val)] = float(np.mean(cross_val_score(c_pipe, X_pop, y_ori, cv=cv_shuf, scoring="balanced_accuracy")))

    # IID shuffles (1000) vs exact circular shifts (99 non-trivial shifts)
    iid_bal = []
    for _ in range(1000):
        yp = rng.permutation(y_ori)
        iid_bal.append(float(np.mean(cross_val_score(clf, X_pop, yp, cv=cv_shuf, scoring="balanced_accuracy"))))
    p_iid_bal = float((1 + sum(1 for a in iid_bal if a >= acc_shuf_bal)) / (len(iid_bal) + 1))

    circ_bal = []
    for shift in range(1, len(y_ori)):
        yc = np.roll(y_ori, shift)
        circ_bal.append(float(np.mean(cross_val_score(clf, X_pop, yc, cv=cv_shuf, scoring="balanced_accuracy"))))
    p_circ_bal = float((1 + sum(1 for a in circ_bal if a >= acc_shuf_bal)) / (len(circ_bal) + 1))

    # 5. CSD geometry comparison (40 um vs verified physical pitch; original vs superficial-to-deep)
    lfp_ch_by_t = lfp_segs["window"]["data"].T
    t_s = clock.seconds(lfp_segs["window"]["ticks"])
    n_pre, n_post = int(round(0.4 * fs_lfp)), int(round(0.4 * fs_lfp))
    erp_trials, base_eps, evok_eps = [], [], []
    n_base = int(round(0.35 * fs_lfp))
    for t0 in onsets:
        idx0 = int(np.searchsorted(t_s, t0))
        if idx0 - n_pre >= 0 and idx0 + n_post <= lfp_ch_by_t.shape[1]:
            erp_trials.append(lfp_ch_by_t[:, idx0 - n_pre:idx0 + n_post])
            base_eps.append(lfp_ch_by_t[:, idx0 - n_base:idx0])
            evok_eps.append(lfp_ch_by_t[:, idx0:idx0 + n_base])
    erp_arr = np.mean(np.stack(erp_trials, axis=0), axis=0)
    times_ms_lfp = np.linspace(-400.0, 400.0, erp_arr.shape[1])

    csd_40 = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=40.0, sink_window_ms=(20.0, 200.0))
    phys_pitch = float(np.median(np.abs(diffs_vert)))
    csd_phys = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=phys_pitch, sink_window_ms=(20.0, 200.0))
    # Also check reversed order (superficial-to-deep if vert_pos increases)
    csd_phys_rev = evoked_csd_sink(erp_arr[::-1].copy(), times_ms_lfp, pitch_um=phys_pitch, sink_window_ms=(20.0, 200.0))

    # 6. jnwb.spectral.compute_psd vs jnwb.mne.compute_psd parity on identical epochs
    ep_stack = np.stack(evok_eps, axis=0)  # (125, 10, 438)
    fb_spec, pb_spec = compute_psd(ep_stack[0], fs=fs_lfp, axis=1, nperseg=256)
    info_m = mne.create_info([f"c{i}" for i in range(10)], sfreq=fs_lfp, ch_types="seeg")
    raw_m = mne.io.RawArray(ep_stack[0], info_m, verbose=False)
    fb_mne, pb_mne = jnwb.mne.compute_psd(raw_m, estimator="welch", nperseg=256)
    psd_max_rel_diff = float(np.max(np.abs(pb_spec - pb_mne) / np.maximum(pb_spec, 1e-30)))

    # log-last mean_of_ratios vs ratio_of_means vs naive
    p_base_l, p_evok_l = [], []
    for b_ep, e_ep in zip(base_eps, evok_eps):
        fb, pb = compute_psd(b_ep, fs=fs_lfp, axis=1, nperseg=256)
        fe, pe = compute_psd(e_ep, fs=fs_lfp, axis=1, nperseg=256)
        gm = (fb >= 30.0) & (fb <= 80.0)
        p_base_l.append(np.mean(pb[:, gm], axis=1))
        p_evok_l.append(np.mean(pe[:, gm], axis=1))
    p_b = np.stack(p_base_l, axis=0)
    p_e = np.stack(p_evok_l, axis=0)
    db_mor = np.asarray(aggregate_to_db(p_e, p_b, how="mean_of_ratios", aggregate_over=0), dtype=float)
    db_rom = np.asarray(aggregate_to_db(p_e, p_b, how="ratio_of_means", aggregate_over=0), dtype=float)
    db_naive = np.mean(10.0 * np.log10(p_e / p_b), axis=0)

    out = {
        "provenance": {
            "excerpt_path": str(EXCERPT.relative_to(REPO_ROOT)),
            "excerpt_sha256": live_sha,
            "excerpt_size_bytes": live_size,
            "dandiset_doi": prov["dandiset"]["doi"],
            "dandiset_version": prov["dandiset"]["version"],
            "license": prov["dandiset"]["license"],
            "assets": prov["assets"],
        },
        "clock_verification": {
            "derived_fs_hz": fs_lfp,
            "best_coupling_channel_id": elec_ids[best_ch],
            "lags_by_segment": clock_lags,
            "within_10ms_bound": all(abs(v["lag_ms"]) <= 10.0 for v in clock_lags.values()),
        },
        "electrode_geometry": {
            "electrode_ids": elec_ids,
            "locations": locs,
            "probe_vertical_position_um": vert_pos.tolist(),
            "probe_horizontal_position_um": horiz_pos.tolist(),
            "ccf_y_um": y_ccf.tolist(),
            "vertical_diffs_um": diffs_vert.tolist(),
            "verified_physical_pitch_um": phys_pitch,
            "row0_is_deepest": bool(vert_pos[0] < vert_pos[-1]),
        },
        "unit_inference": {
            "n_good_units": int(len(good_indices)),
            "n_strict_qc_units": int(len(strict_cols)),
            "obs_intervals_all_covered": bool(obs_covered == len(good_indices)),
            "n_obs_covered": obs_covered,
            "n_fdr_ttest": int(len(sig_t)),
            "n_fdr_wilcoxon": int(len(sig_w)),
            "n_fdr_overlap": int(len(sig_t & sig_w)),
        },
        "decoding_audit": {
            "n_total_presentations": int(len(orientations)),
            "n_finite_orientation": int(np.sum(finite_mask)),
            "n_nan_orientation": int(np.sum(~finite_mask)),
            "stimulus_names_finite": sorted(set(stim_names[finite_mask].tolist())),
            "stimulus_names_nan": sorted(set(stim_names[~finite_mask].tolist())),
            "iti_min_s": float(np.min(itis)),
            "iti_max_s": float(np.max(itis)),
            "runs_test": runs_info,
            "cv_shuffled_raw_acc": acc_shuf_raw,
            "cv_shuffled_bal_acc": acc_shuf_bal,
            "cv_sequential_stratified_bal_acc": acc_seq_bal,
            "cv_contiguous_block_bal_acc": float(np.mean(block_fold_bal)) if block_fold_bal else None,
            "cv_contiguous_valid_folds": int(len(block_fold_bal)),
            "cv_class_weight_balanced_bal_acc": acc_cw_bal,
            "cv_strict_qc_bal_acc": acc_strict_bal,
            "c_sweep_bal_acc": c_sweep,
            "iid_null_1000": {
                "mean_bal_acc": float(np.mean(iid_bal)),
                "sd_bal_acc": float(np.std(iid_bal)),
                "p_value": p_iid_bal,
            },
            "circular_shift_null_99": {
                "mean_bal_acc": float(np.mean(circ_bal)),
                "sd_bal_acc": float(np.std(circ_bal)),
                "p_value": p_circ_bal,
            },
        },
        "csd_and_spectral": {
            "csd_pitch40_p2": {
                "strongest_contact": int(csd_40["strongest_contact"]),
                "strongest_z": float(csd_40["strongest_z"]),
                "onset_ms": float(csd_40["earliest_onset_ms"]),
            },
            "csd_phys_pitch": {
                "pitch_um": phys_pitch,
                "strongest_contact": int(csd_phys["strongest_contact"]),
                "strongest_contact_id": elec_ids[int(csd_phys["strongest_contact"])],
                "strongest_z": float(csd_phys["strongest_z"]),
                "onset_ms": float(csd_phys["earliest_onset_ms"]),
            },
            "csd_phys_pitch_reversed_sup_to_deep": {
                "strongest_contact_orig_idx": int(9 - csd_phys_rev["strongest_contact"]),
                "strongest_z": float(csd_phys_rev["strongest_z"]),
                "onset_ms": float(csd_phys_rev["earliest_onset_ms"]),
            },
            "psd_spectral_vs_mne_max_rel_diff": psd_max_rel_diff,
            "mean_db_mean_of_ratios": float(np.mean(db_mor)),
            "mean_db_ratio_of_means": float(np.mean(db_rom)),
            "mean_db_naive": float(np.mean(db_naive)),
            "mean_jensen_bias_mor_minus_naive_db": float(np.mean(db_mor - db_naive)),
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    print(f"Physical pitch: {phys_pitch} um, row0_is_deepest={out['electrode_geometry']['row0_is_deepest']}")
    print(f"Clock lags (ms): {clock_lags}")
    print(f"Decoding bal acc: shuf={acc_shuf_bal:.3f}, seq={acc_seq_bal:.3f}, block={out['decoding_audit']['cv_contiguous_block_bal_acc']}, circ_p={p_circ_bal:.4f}")


if __name__ == "__main__":
    main()
