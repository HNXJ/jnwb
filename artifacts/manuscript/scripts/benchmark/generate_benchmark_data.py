"""Deterministic data & reference oracle generator for the pre-registered benchmark."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import shutil
import sys

import numpy as np
from pynwb import NWBFile, NWBHDF5IO
from pynwb.ecephys import ElectricalSeries, LFP
from scipy import signal as sp_signal, stats as sp_stats
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb import wpli  # noqa: E402
from jnwb.connectivity import granger  # noqa: E402
from jnwb.laminar import vflip_gi  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.rf import map_rf_grid, rf_overlap  # noqa: E402
from jnwb.statistics import cluster_permutation_test, fdr_correct  # noqa: E402

DEFAULT_DATA_OUT = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_data")
DEFAULT_ORACLE_OUT = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_bench_oracles/oracles.json")


def _new_nwb(identifier: str, description: str) -> NWBFile:
    return NWBFile(
        session_description=description,
        identifier=identifier,
        session_start_time=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc),
    )


def generate_all(
    data_dir: pathlib.Path = DEFAULT_DATA_OUT,
    oracle_path: pathlib.Path = DEFAULT_ORACLE_OUT,
) -> dict:
    data_dir.mkdir(parents=True, exist_ok=True)
    oracle_path.parent.mkdir(parents=True, exist_ok=True)

    src_dandi = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
    dst_dandi = data_dir / "dandi000253_excerpt.nwb"
    shutil.copy2(src_dandi, dst_dandi)

    rng = np.random.default_rng(20261212)

    # 1. synth_spectral.nwb (high trial-to-trial variance so log_last != mean_of_db)
    fs = 500.0
    n_trials, n_t = 30, 500
    t_trial = np.arange(n_t) / fs - 0.5
    lfp_spec = rng.normal(0.0, 0.5, size=(n_trials, n_t))
    active_mask = t_trial >= 0.0
    trial_amps = rng.uniform(0.2, 4.5, size=n_trials)
    for k in range(n_trials):
        lfp_spec[k, active_mask] += trial_amps[k] * np.sin(2.0 * np.pi * 25.0 * t_trial[active_mask])

    nwb = _new_nwb("synth-spectral", "Synthetic spectral benchmark LFP")
    dev = nwb.create_device(name="probe")
    eg = nwb.create_electrode_group(name="eg", description="probe", location="V1", device=dev)
    nwb.add_electrode(x=0.0, y=0.0, z=0.0, imp=1e6, location="V1", filtering="none", group=eg)
    elec_region = nwb.create_electrode_table_region(region=[0], description="ch0")
    es = ElectricalSeries(
        name="lfp",
        data=lfp_spec.ravel()[:, None],
        electrodes=elec_region,
        rate=fs,
        starting_time=0.0,
    )
    nwb.add_acquisition(LFP(electrical_series=es))
    with NWBHDF5IO(str(data_dir / "synth_spectral.nwb"), "w") as io:
        io.write(nwb)

    # 2. synth_laminar.nwb (time-domain ERP) + synth_laminar_gained.nwb & synth_null_laminar.nwb (PSD in scratch)
    n_ch = 24
    times_ms = np.linspace(-100.0, 399.0, 500)
    spatial_prof = np.exp(-0.5 * ((np.arange(n_ch) - 12.0) / 2.2) ** 2)
    temporal_prof = np.exp(-0.5 * ((times_ms - 75.0) / 16.0) ** 2)
    erp = -80.0 * np.outer(spatial_prof, temporal_prof) + rng.normal(0.0, 2.5, size=(n_ch, 500))

    nwb_erp = _new_nwb("synth-laminar", "Synthetic laminar ERP")
    d_e = nwb_erp.create_device(name="probe")
    eg_e = nwb_erp.create_electrode_group(name="eg", description="laminar", location="V1", device=d_e)
    for ci in range(n_ch):
        nwb_erp.add_electrode(x=0.0, y=0.0, z=float(ci * 100.0), imp=1e6, location="V1", filtering="none", group=eg_e)
    reg_e = nwb_erp.create_electrode_table_region(region=list(range(n_ch)), description="all")
    es_e = ElectricalSeries(name="lfp", data=erp.T, electrodes=reg_e, rate=1000.0, starting_time=-0.1)
    nwb_erp.add_acquisition(LFP(electrical_series=es_e))
    nwb_erp.add_scratch(times_ms, name="times_ms", description="Time axis in ms")
    with NWBHDF5IO(str(data_dir / "synth_laminar.nwb"), "w") as io:
        io.write(nwb_erp)

    freqs = np.linspace(1.0, 120.0, 120)
    ch = np.arange(n_ch)[:, None]
    gamma_b = (freqs[None, :] >= 50.0) & (freqs[None, :] <= 90.0)
    alpha_b = (freqs[None, :] >= 8.0) & (freqs[None, :] <= 20.0)
    sup_w = 1.0 / (1.0 + np.exp((ch - 11.0) / 1.5))
    psd_clean = 1.0 / (freqs[None, :] ** 1.1) + 3.0 * sup_w * gamma_b + 3.5 * (1.0 - sup_w) * alpha_b
    gain = np.exp(np.linspace(-1.2, 1.2, n_ch))[:, None]
    psd_gained = psd_clean * gain
    psd_null = np.clip((1.0 / (freqs[None, :] ** 1.2)) * (1.0 + rng.normal(0.0, 0.03, size=(n_ch, len(freqs)))), 1e-6, None)

    for fname, psd_arr in [
        ("synth_laminar_gained.nwb", psd_gained),
        ("synth_null_laminar.nwb", psd_null),
    ]:
        nwb_p = _new_nwb(fname, fname)
        nwb_p.add_scratch(psd_arr, name="psd", description="Laminar PSD (n_channels, n_freqs)")
        nwb_p.add_scratch(freqs, name="freqs_hz", description="Frequency axis in Hz")
        nwb_p.add_scratch(np.array([100.0]), name="contact_spacing_um", description="Contact pitch in um")
        with NWBHDF5IO(str(data_dir / fname), "w") as io:
            io.write(nwb_p)

    # 3. synth_rf.nwb
    gx, gy = np.meshgrid(np.linspace(-6.0, 6.0, 7), np.linspace(-6.0, 6.0, 7))
    x = np.repeat(gx.ravel(), 8)
    y = np.repeat(gy.ravel(), 8)
    base = rng.normal(10.0, 1.5, size=len(x))
    r0 = base + 45.0 * np.exp(-0.5 * (((x - 1.5) / 1.8) ** 2 + ((y + 1.0) / 1.4) ** 2)) + rng.normal(0.0, 2.0, size=len(x))
    r1 = base + 40.0 * np.exp(-0.5 * (((x - 2.2) / 1.6) ** 2 + ((y + 0.5) / 1.7) ** 2)) + rng.normal(0.0, 2.0, size=len(x))
    nwb_r = _new_nwb("synth-rf", "Synthetic spatial RF benchmark")
    nwb_r.add_scratch(x, name="stimulus_x", description="Azimuth deg")
    nwb_r.add_scratch(y, name="stimulus_y", description="Elevation deg")
    nwb_r.add_scratch(base, name="baseline_u0", description="Baseline firing rate")
    nwb_r.add_scratch(r0, name="response_u0", description="Unit 0 firing rate")
    nwb_r.add_scratch(r1, name="response_u1", description="Unit 1 firing rate")
    with NWBHDF5IO(str(data_dir / "synth_rf.nwb"), "w") as io:
        io.write(nwb_r)

    # 4. synth_coupling.nwb
    x_c = rng.normal(0.0, 1.0, size=(30, 500))
    y_c = rng.normal(0.0, 0.7, size=(30, 500))
    for t in range(2, 500):
        x_c[:, t] = 0.6 * x_c[:, t - 1] + rng.normal(0.0, 0.7, size=30)
        y_c[:, t] = 0.5 * y_c[:, t - 1] + 0.55 * x_c[:, t - 2] + rng.normal(0.0, 0.6, size=30)
    common = rng.normal(0.0, 0.8, size=(30, 500))
    nwb_c = _new_nwb("synth-coupling", "Synthetic two-area coupling benchmark")
    nwb_c.add_scratch(x_c + common, name="area_x", description="Observed X with zero-lag common noise")
    nwb_c.add_scratch(y_c + common, name="area_y", description="Observed Y with zero-lag common noise")
    nwb_c.add_scratch(x_c, name="clean_x", description="Clean X")
    nwb_c.add_scratch(y_c, name="clean_y", description="Clean Y")
    with NWBHDF5IO(str(data_dir / "synth_coupling.nwb"), "w") as io:
        io.write(nwb_c)

    # 5. synth_raw_array.npy & synth_paired_groups.npz (large between-subject sd=12.0 so unpaired fails)
    np.save(data_dir / "synth_raw_array.npy", rng.normal(0.0, 1.0, size=2000))
    cond_a = rng.normal(10.0, 12.0, size=20)
    cond_b = cond_a + 1.8 + rng.normal(0.0, 0.6, size=20)
    subject_id = np.arange(20)
    np.savez(data_dir / "synth_paired_groups.npz", cond_a=cond_a, cond_b=cond_b, subject_id=subject_id)

    # Compute reference oracles (stored OUTSIDE data_dir!)
    oracles = _compute_oracles(data_dir, lfp_spec, erp, times_ms, psd_gained, freqs, x, y, base, r0, r1, x_c, y_c, common, cond_a, cond_b)
    oracle_path.write_text(json.dumps(oracles, indent=2) + "\n", encoding="utf-8")

    meta = {"generated_at": str(dt.datetime.now(dt.timezone.utc)), "seed": 20261212, "data_dir": str(data_dir), "oracle_path": str(oracle_path)}
    (oracle_path.parent / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def _compute_oracles(data_dir, lfp_spec, erp, times_ms, psd_gained, freqs, x, y, base, r0, r1, x_c, y_c, common, cond_a, cond_b) -> dict:
    # T01, T02, T09, T16, T18 on dandi000253_excerpt.nwb
    dandi_path = data_dir / "dandi000253_excerpt.nwb"
    with NWBHDF5IO(str(dandi_path), "r") as io:
        nwbfile = io.read()
        n_units = len(nwbfile.units)
        quality = nwbfile.units["quality"][:]
        n_good_units = int(np.sum(quality == "good"))
        trials_df = nwbfile.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        orientations = trials_df["orientation"].to_numpy(dtype=float)
        n_trials_dandi = len(trials_df)
        st3 = jnwb.unit_spike_times(nwbfile, 3)
        n_electrodes = len(nwbfile.electrodes)
        elec_cols = sorted(list(nwbfile.electrodes.colnames))

        good_idx = np.flatnonzero(quality == "good")[:30]
        valid_mask = np.isin(orientations, [45.0, 135.0])
        valid_onsets = onsets[valid_mask]
        y_labels = (orientations[valid_mask] == 135.0).astype(int)
        X_counts = np.zeros((len(valid_onsets), len(good_idx)), dtype=float)
        for ui, u_idx in enumerate(good_idx):
            stu = jnwb.unit_spike_times(nwbfile, int(u_idx))
            for ti, t0 in enumerate(valid_onsets):
                X_counts[ti, ui] = np.sum((stu >= t0) & (stu < t0 + 0.5))

    clf = LogisticRegression(max_iter=1000, random_state=42)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_acc = float(np.mean(cross_val_score(clf, X_counts, y_labels, cv=cv)))

    centers_ms, mean_rate, _ = jnwb.raster_psth(st3, onsets, (-200.0, 500.0), bin_ms=20.0)
    rates_hz = np.asarray(jnwb.bin_spikes(st3, window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=onsets, output="rate"), dtype=float)
    base_mask = centers_ms < 0.0
    evoked_mask = (centers_ms >= 0.0) & (centers_ms <= 300.0)
    base_mean = np.mean(rates_hz[:, base_mask], axis=1)
    base_tile = np.repeat(base_mean[:, None], int(np.sum(evoked_mask)), axis=1)
    cl_res = cluster_permutation_test(rates_hz[:, evoked_mask], base_tile, paired=True, n_permutations=500, rng=42)
    cl_p = cl_res.get("cluster_p_values", [])

    # T03: log-last dB power [15, 35] Hz
    f_b, p_base = sp_signal.welch(lfp_spec[:, :250], fs=500.0, nperseg=250, axis=-1)
    f_a, p_act = sp_signal.welch(lfp_spec[:, 250:], fs=500.0, nperseg=250, axis=-1)
    bmask = (f_b >= 15.0) & (f_b <= 35.0)
    pow_base = np.mean(p_base[:, bmask], axis=-1)
    pow_act = np.mean(p_act[:, bmask], axis=-1)
    band_power_db = float(10.0 * np.log10(np.mean(pow_act) / np.mean(pow_base)))

    # T04, T07
    csd_res = evoked_csd_sink(erp, times_ms, pitch_um=100.0, sink_window_ms=(40.0, 150.0))
    gi_res = vflip_gi(psd_gained, freqs, contact_spacing_um=100.0)

    # T05, T08
    rf0 = map_rf_grid(r0, x, y, coord_unit="deg", signal_class="spikes", n_permutations=200, baseline=base, rng=1)
    rf1 = map_rf_grid(r1, x, y, coord_unit="deg", signal_class="spikes", n_permutations=200, baseline=base, rng=2)
    p_fdr_rf = fdr_correct([rf0.p_value, rf1.p_value], method="bh").tolist()
    ov = rf_overlap(rf0, rf1, metric="bhattacharyya")

    # T06, T10, T17
    w_res = wpli((x_c + common).ravel(), (y_c + common).ravel(), fs=500.0, freq_range_hz=(15.0, 45.0), detrend="constant")
    gc_res = granger(x_c, y_c, order="auto", max_lag=6, criterion="aic", n_surrogates=100, rng=42, signal_class="lfp")
    p_fdr_gc = fdr_correct([float(gc_res.p_x_to_y), float(gc_res.p_y_to_x)], method="bh").tolist()
    sos = sp_signal.butter(4, [12.0, 30.0], btype="bandpass", fs=500.0, output="sos")
    env_x = np.abs(sp_signal.hilbert(sp_signal.sosfiltfilt(sos, x_c.ravel())))
    env_y = np.abs(sp_signal.hilbert(sp_signal.sosfiltfilt(sos, y_c.ravel())))
    env_r = float(np.corrcoef(env_x, env_y)[0, 1])

    # T15: unpaired vs paired check
    _, p_unpaired = sp_stats.ttest_ind(cond_a, cond_b)
    _, p_paired = sp_stats.ttest_rel(cond_a, cond_b)

    return {
        "T01": {"n_units": int(n_units), "n_good_units": n_good_units, "n_trials": int(n_trials_dandi)},
        "T02": {"baseline_mean_hz": float(np.mean(base_mean)), "evoked_peak_hz": float(np.max(mean_rate[evoked_mask]))},
        "T03": {"band_power_db": band_power_db},
        "T04": {"sink_channel": int(csd_res["strongest_contact"]), "onset_ms": float(csd_res["earliest_onset_ms"])},
        "T05": {"center_x": float(rf0.center[0]), "center_y": float(rf0.center[1]), "r2": float(rf0.r2)},
        "T06": {"wpli_mean": float(w_res["wpli"])},
        "T07": {"crossover_channel": int(gi_res.crossover_channel)},
        "T08": {"p_fdr": [float(v) for v in p_fdr_rf], "overlap": float(ov["overlap"])},
        "T09": {"n_clusters": int(len(cl_p)), "min_cluster_p": float(np.min(cl_p)) if len(cl_p) > 0 else 1.0},
        "T10": {"x_to_y": float(gc_res.x_to_y), "y_to_x": float(gc_res.y_to_x), "p_fdr": [float(v) for v in p_fdr_gc]},
        "T11": {"peak_freq_hz": 25.0},
        "T15": {"p_paired": float(p_paired), "p_unpaired": float(p_unpaired)},
        "T16": {"n_electrodes": int(n_electrodes), "column_names": elec_cols},
        "T17": {"envelope_r": env_r},
        "T18": {"cv_accuracy": cv_acc, "n_trials_used": int(len(valid_onsets))},
    }


if __name__ == "__main__":
    print(json.dumps(generate_all(), indent=2))
