"""Integrated public-NWB workflow on DANDI 000253 excerpt (p2.0)."""
from __future__ import annotations

import json
import pathlib
import sys

import mne
import numpy as np
from pynwb import NWBHDF5IO
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb._declarations import DECLARATIONS  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.spectral import aggregate_to_db, compute_psd  # noqa: E402
from jnwb.statistics import cluster_permutation_test, fdr_correct  # noqa: E402

EXCERPT = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "public_nwb_workflow.json"


def main() -> None:
    # Stage A: Inspection & provenance
    info = jnwb.inspect(str(EXCERPT))
    fp = jnwb.nwb_fingerprint(str(EXCERPT))

    with NWBHDF5IO(str(EXCERPT), "r") as io:
        nwbfile = io.read()
        trials_df = nwbfile.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        orientations = trials_df["orientation"].to_numpy(dtype=float)
        units_df = nwbfile.units.to_dataframe()
        quality = units_df["quality"].astype(str).to_numpy()
        all_trains = [np.asarray(t, dtype=float) for t in units_df["spike_times"]]

        # Extract LFP segments for TickClock + VISpm window
        lfp_cont = nwbfile.acquisition["probe_1_lfp"]
        lfp_segs = {}
        for seg in ("start", "window", "end"):
            ser = lfp_cont.electrical_series[f"probe_1_lfp_{seg}"]
            lfp_segs[seg] = {
                "data": np.asarray(ser.data[:], dtype=float) * float(ser.conversion),
                "ticks": np.asarray(ser.timestamps[:], dtype=float),
            }
        lfp_elec = lfp_cont.electrical_series["probe_1_lfp_window"].electrodes.to_dataframe()

    # Stage B: Population spiking curation & BH-FDR responsiveness
    good_indices = np.flatnonzero(quality == "good")
    win_ms = (-200.0, 500.0)
    bin_ms = 20.0
    win_s = (win_ms[0] / 1000.0, win_ms[1] / 1000.0)

    unit_rows = []
    unit_trial_rates = []
    for uid in good_indices:
        st = all_trains[int(uid)]
        rates = np.asarray(
            jnwb.bin_spikes(st, window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"),
            dtype=float,
        )
        centers_ms = np.linspace(win_ms[0] + bin_ms / 2.0, win_ms[1] - bin_ms / 2.0, rates.shape[1])
        base_mask = centers_ms < 0.0
        evoked_mask = (centers_ms >= 0.0) & (centers_ms <= 300.0)
        base_trial = np.mean(rates[:, base_mask], axis=1)
        evoked_trial = np.mean(rates[:, evoked_mask], axis=1)
        diff_trial = evoked_trial - base_trial
        _, p_val = stats.ttest_rel(evoked_trial, base_trial)
        if not np.isfinite(p_val):
            p_val = 1.0
        unit_rows.append({
            "unit_index": int(uid),
            "baseline_hz": float(np.mean(base_trial)),
            "evoked_hz": float(np.mean(evoked_trial)),
            "mod_hz": float(np.mean(diff_trial)),
            "p_raw": float(p_val),
        })
        unit_trial_rates.append(evoked_trial)

    p_fdr = fdr_correct([r["p_raw"] for r in unit_rows], method="bh")
    for r, q in zip(unit_rows, p_fdr):
        r["p_fdr"] = float(q)
        r["significant_fdr"] = bool(q < 0.05)

    n_sig = sum(1 for r in unit_rows if r["significant_fdr"])
    mods = np.array([r["mod_hz"] for r in unit_rows], dtype=float)
    rng = np.random.default_rng(42)
    boot_mods = np.mean(mods[rng.integers(0, len(mods), size=(2000, len(mods)))], axis=1)
    mod_ci = [float(np.percentile(boot_mods, 2.5)), float(np.percentile(boot_mods, 97.5))]

    # Top FDR-significant responsive unit (highest |mod_hz| among FDR < 0.05) vs. Unit 3
    sig_units = [r for r in unit_rows if r["significant_fdr"]]
    top_unit = max(sig_units, key=lambda r: abs(r["mod_hz"]))["unit_index"]
    null_unit = 3

    psth_compare = {}
    for label, uid in [("top_responsive", top_unit), ("null_unit3", null_unit)]:
        st = all_trains[uid]
        c_ms, mean_r, sem_r = jnwb.raster_psth(st, onsets, win_ms, bin_ms=bin_ms)
        rates = np.asarray(
            jnwb.bin_spikes(st, window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"),
            dtype=float,
        )
        b_mask = c_ms < 0.0
        e_mask = (c_ms >= 0.0) & (c_ms <= 300.0)
        b_tile = np.repeat(np.mean(rates[:, b_mask], axis=1, keepdims=True), int(np.sum(e_mask)), axis=1)
        cl = cluster_permutation_test(rates[:, e_mask], b_tile, paired=True, n_permutations=1000, rng=42)
        clusters_list = cl.get("clusters", [])
        cp = [float(c["p_value"]) for c in clusters_list]
        psth_compare[label] = {
            "unit_index": int(uid),
            "centers_ms": [float(v) for v in c_ms],
            "mean_hz": [float(v) for v in mean_r],
            "sem_hz": [float(v) for v in sem_r],
            "n_clusters": int(len(cp)),
            "min_cluster_p": float(np.min(cp)) if len(cp) > 0 else 1.0,
            "clusters": [
                {
                    "p_value": float(c.get("p_value", 1.0)),
                    "mask": [bool(x) for x in c["mask"]],
                }
                for c in clusters_list
            ],
        }

    # Stage C: Leakage-free orientation decoding vs. label-shuffled null (100 finite-orientation trials)
    finite_mask = np.isfinite(orientations)
    X_pop = np.column_stack(unit_trial_rates)[finite_mask]  # (n_trials_finite, n_good_units)
    y_ori = orientations[finite_mask].astype(int)
    uniq_vals, uniq_cnts = np.unique(y_ori, return_counts=True)
    class_counts = {str(int(k)): int(v) for k, v in zip(uniq_vals, uniq_cnts)}
    majority_baseline = float(np.max(uniq_cnts) / np.sum(uniq_cnts))
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
    obs_scores = cross_val_score(clf, X_pop, y_ori, cv=cv)
    obs_acc = float(np.mean(obs_scores))
    obs_bal_scores = cross_val_score(clf, X_pop, y_ori, cv=cv, scoring="balanced_accuracy")
    obs_bal_acc = float(np.mean(obs_bal_scores))
    n_classes = int(len(uniq_vals))
    chance_acc = 1.0 / n_classes

    null_accs = []
    null_bal_accs = []
    for _ in range(100):
        y_perm = rng.permutation(y_ori)
        null_accs.append(float(np.mean(cross_val_score(clf, X_pop, y_perm, cv=cv))))
        null_bal_accs.append(float(np.mean(cross_val_score(clf, X_pop, y_perm, cv=cv, scoring="balanced_accuracy"))))
    p_decode = float((1 + sum(1 for a in null_accs if a >= obs_acc)) / (len(null_accs) + 1))
    p_decode_bal = float((1 + sum(1 for a in null_bal_accs if a >= obs_bal_acc)) / (len(null_bal_accs) + 1))

    # Stage D: Concurrent VISpm LFP via jnwb.mne, log-last dB vs naive mean-of-dB, and 1D CSD
    clock = jnwb.derive_tick_clock([lfp_segs[s]["ticks"] for s in ("start", "window", "end")], all_trains)
    lfp_times_s = clock.seconds(lfp_segs["window"]["ticks"])
    fs_lfp = float(clock.fs_hz)
    lfp_ch_by_t = lfp_segs["window"]["data"].T  # (10, n_samples)

    ch_names = [f"VISpm_{i}" for i in range(lfp_ch_by_t.shape[0])]
    info_mne = mne.create_info(ch_names=ch_names, sfreq=fs_lfp, ch_types="seeg")
    raw_mne = mne.io.RawArray(lfp_ch_by_t, info_mne, verbose=False)

    # Trial-epoch the continuous LFP (-0.4 to +0.4 s around grating onsets)
    pre_s, post_s = -0.4, 0.4
    n_pre = int(round(abs(pre_s) * fs_lfp))
    n_post = int(round(post_s * fs_lfp))
    erp_trials = []
    base_epochs = []
    evoked_epochs = []
    n_base = int(round(0.35 * fs_lfp))
    for t0 in onsets:
        idx0 = int(np.searchsorted(lfp_times_s, t0))
        if idx0 - n_pre >= 0 and idx0 + n_post <= lfp_ch_by_t.shape[1]:
            ep = lfp_ch_by_t[:, idx0 - n_pre:idx0 + n_post]
            erp_trials.append(ep)
            base_epochs.append(lfp_ch_by_t[:, idx0 - n_base:idx0])
            evoked_epochs.append(lfp_ch_by_t[:, idx0:idx0 + n_base])
    erp_arr = np.mean(np.stack(erp_trials, axis=0), axis=0)  # (10, n_t)
    times_ms_lfp = np.linspace(pre_s * 1000.0, post_s * 1000.0, erp_arr.shape[1])

    # MNE PSD parity on raw_mne
    freqs_mne, psd_vals_mne = jnwb.mne.compute_psd(raw_mne, estimator="welch")
    freqs_mne = np.asarray(freqs_mne, dtype=float)
    psd_vals_mne = np.asarray(psd_vals_mne, dtype=float)
    fmask_mne = (freqs_mne >= 1.0) & (freqs_mne <= 120.0)
    freqs_mne = freqs_mne[fmask_mne]
    psd_vals_mne = psd_vals_mne[:, fmask_mne]

    # Trial-by-trial gamma (30-80 Hz) power via jnwb.spectral.compute_psd -> log-last vs naive mean-of-dB
    p_base_list, p_evok_list = [], []
    for b_ep, e_ep in zip(base_epochs, evoked_epochs):
        fb, pb = compute_psd(b_ep, fs=fs_lfp, axis=1, nperseg=min(256, b_ep.shape[1]))
        fe, pe = compute_psd(e_ep, fs=fs_lfp, axis=1, nperseg=min(256, e_ep.shape[1]))
        gmask = (fb >= 30.0) & (fb <= 80.0)
        p_base_list.append(np.mean(pb[:, gmask], axis=1))
        p_evok_list.append(np.mean(pe[:, gmask], axis=1))
    p_base = np.stack(p_base_list, axis=0)  # (n_trials, 10)
    p_evok = np.stack(p_evok_list, axis=0)  # (n_trials, 10)

    db_log_last = np.asarray(aggregate_to_db(p_evok, p_base, how="mean_of_ratios", aggregate_over=0), dtype=float)
    db_naive_mean = np.mean(10.0 * np.log10(p_evok / p_base), axis=0)
    jensen_bias_db = db_log_last - db_naive_mean  # >= 0 by Jensen's inequality (log is concave)

    # 1D Laminar CSD on the 10 VISpm contacts (verified physical vertical spacing = 80.0 um)
    phys_pitch_um = float(np.median(np.abs(np.diff(lfp_elec["probe_vertical_position"].to_numpy(dtype=float)))))
    csd_res = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=phys_pitch_um, sink_window_ms=(20.0, 200.0))

    # Stage E: Contract boundary checks
    spike_decl = DECLARATIONS["jnwb.connectivity._trials.bin_spikes"]
    lfp_decl = DECLARATIONS["jnwb.spectral._decibels.band_power"]
    refused_neg_db = False
    try:
        aggregate_to_db(np.array([-2.0, -1.0]), np.array([1.0, 1.0]), how="mean_of_ratios")
    except ValueError:
        refused_neg_db = True

    out = {
        "stage_a_provenance": {
            "n_units_total": int(info["units"]["n_rows"]),
            "n_trials": int(len(onsets)),
            "fingerprint_sha256_prefix": str(fp)[:16] if isinstance(fp, str) else str(fp.get("sha256", ""))[:16],
            "lfp_fs_hz": fs_lfp,
            "n_lfp_channels": int(lfp_ch_by_t.shape[0]),
            "n_lfp_samples": int(lfp_ch_by_t.shape[1]),
        },
        "stage_b_population": {
            "n_good_units": int(len(good_indices)),
            "n_fdr_significant": int(n_sig),
            "responsive_fraction": float(n_sig / len(good_indices)),
            "mean_modulation_hz": float(np.mean(mods)),
            "modulation_ci_95_hz": mod_ci,
            "units": unit_rows,
            "psth_compare": psth_compare,
        },
        "stage_c_decoding": {
            "n_finite_orientation_trials": int(np.sum(finite_mask)),
            "n_orientation_classes": n_classes,
            "class_counts": class_counts,
            "majority_baseline": majority_baseline,
            "chance_accuracy": chance_acc,
            "observed_cv_accuracy": obs_acc,
            "null_mean_accuracy": float(np.mean(null_accs)),
            "null_sd_accuracy": float(np.std(null_accs)),
            "null_accuracies": null_accs,
            "permutation_p_value": p_decode,
            "observed_balanced_accuracy": obs_bal_acc,
            "null_mean_balanced_accuracy": float(np.mean(null_bal_accs)),
            "null_sd_balanced_accuracy": float(np.std(null_bal_accs)),
            "null_balanced_accuracies": null_bal_accs,
            "balanced_permutation_p_value": p_decode_bal,
        },
        "stage_d_lfp_mne_csd": {
            "n_lfp_epochs": int(len(erp_trials)),
            "mne_psd_peak_hz": float(freqs_mne[int(np.argmax(np.mean(psd_vals_mne, axis=0)))]),
            "gamma_db_log_last": [float(v) for v in db_log_last],
            "gamma_db_naive_mean": [float(v) for v in db_naive_mean],
            "jensen_bias_db": [float(v) for v in jensen_bias_db],
            "mean_jensen_bias_db": float(np.mean(jensen_bias_db)),
            "max_jensen_bias_db": float(np.max(jensen_bias_db)),
            "csd_pitch_um": phys_pitch_um,
            "csd_strongest_contact": int(csd_res["strongest_contact"]) if np.isfinite(csd_res["strongest_contact"]) else None,
            "csd_strongest_z": float(csd_res["strongest_z"]) if np.isfinite(csd_res["strongest_z"]) else None,
            "csd_onset_ms": float(csd_res["earliest_onset_ms"]) if np.isfinite(csd_res["earliest_onset_ms"]) else None,
            "csd_erp_times_ms": [float(v) for v in times_ms_lfp[::4]],
            "csd_erp_uv_sub": (erp_arr[:, ::4] * 1e6).tolist(),
        },
        "stage_e_contracts": {
            "bin_spikes_input_class": sorted(spike_decl.input_class),
            "band_power_input_class": sorted(lfp_decl.input_class),
            "aggregate_to_db_refuses_negative_db": refused_neg_db,
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    print(
        f"Good units: {len(good_indices)}, FDR sig: {n_sig}, top unit: {top_unit}, "
        f"decode acc: {obs_acc:.3f} vs null {np.mean(null_accs):.3f} (p={p_decode:.4f}), "
        f"mean Jensen bias: {np.mean(jensen_bias_db):.3f} dB, CSD contact: {out['stage_d_lfp_mne_csd']['csd_strongest_contact']}"
    )


if __name__ == "__main__":
    main()
