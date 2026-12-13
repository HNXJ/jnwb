"""Deterministic dataset & oracle generator for Experiment 2 (Challenge Benchmark)."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import shutil
import sys

import mne
import numpy as np
import statsmodels.api as sm
from pynwb import NWBFile, NWBHDF5IO
from pynwb.ecephys import ElectricalSeries, LFP
from scipy import signal as sp_signal, stats as sp_stats
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb import wpli  # noqa: E402
from jnwb.connectivity import granger  # noqa: E402
from jnwb.laminar import vflip_gi  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.rf import map_rf_grid, rf_overlap  # noqa: E402
from jnwb.statistics import fdr_correct  # noqa: E402

DEFAULT_DATA_DIR = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_data")
DEFAULT_ORACLE_PATH = pathlib.Path("/home/hamm/.cache/claude-tmp/jnwb_challenge_oracles/oracles.json")


def _new_nwb(identifier: str, desc: str) -> NWBFile:
    return NWBFile(
        session_description=desc,
        identifier=identifier,
        session_start_time=dt.datetime(2026, 1, 2, tzinfo=dt.timezone.utc),
    )


def _ppc_and_rayleigh(phases: np.ndarray) -> tuple[float, float]:
    n = len(phases)
    z = np.exp(1j * phases)
    r_bar = float(np.abs(np.mean(z)))
    ppc = float((n * (r_bar ** 2) - 1.0) / (n - 1.0)) if n > 1 else 0.0
    z_stat = n * (r_bar ** 2)
    p_ray = float(np.exp(-z_stat)) if n > 0 else 1.0
    return ppc, p_ray


def generate_all(
    data_dir: pathlib.Path = DEFAULT_DATA_DIR,
    oracle_path: pathlib.Path = DEFAULT_ORACLE_PATH,
    verify_oracles: bool = False,
) -> dict:
    data_dir.mkdir(parents=True, exist_ok=True)
    oracle_path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261213)

    src_dandi = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
    dst_dandi = data_dir / "dandi000253_excerpt.nwb"
    shutil.copy2(src_dandi, dst_dandi)
    dandi_sha = hashlib.sha256(dst_dandi.read_bytes()).hexdigest()

    oracles: dict = {}

    # CH01: DANDI 000253 curation + Wilcoxon BH-FDR + top orientation unit
    with NWBHDF5IO(str(dst_dandi), "r") as io:
        nwbfile = io.read()
        qual = nwbfile.units["quality"][:]
        isi = nwbfile.units["isi_violations"][:]
        pres = nwbfile.units["presence_ratio"][:]
        snr = nwbfile.units["snr"][:]
        curated_idx = np.flatnonzero((qual == "good") & (isi < 0.05) & (pres > 0.9) & (snr > 2.0))
        trials_df = nwbfile.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        ori = trials_df["orientation"].to_numpy(dtype=float)
        m45 = ori == 45.0
        m135 = ori == 135.0
        p_wil = []
        best_unit, best_diff = -1, -1.0
        for u in curated_idx:
            st = jnwb.unit_spike_times(nwbfile, int(u))
            r_base = np.array([np.sum((st >= t0 - 0.2) & (st < t0)) / 0.2 for t0 in onsets])
            r_ev = np.array([np.sum((st >= t0) & (st <= t0 + 0.3)) / 0.3 for t0 in onsets])
            if np.allclose(r_ev, r_base):
                p_wil.append(1.0)
            else:
                _, pv = sp_stats.wilcoxon(r_ev, r_base)
                p_wil.append(float(pv))
            r_500 = np.array([np.sum((st >= t0) & (st <= t0 + 0.5)) / 0.5 for t0 in onsets])
            diff = abs(float(np.mean(r_500[m45]) - np.mean(r_500[m135])))
            if diff > best_diff:
                best_diff = diff
                best_unit = int(u)
        p_fdr_ch01 = fdr_correct(p_wil, method="bh")
        oracles["CH01"] = {
            "n_curated_units": int(len(curated_idx)),
            "n_fdr_significant": int(np.sum(p_fdr_ch01 < 0.05)),
            "top_orientation_unit": best_unit,
        }
        # CH12 oracle
        st3 = jnwb.unit_spike_times(nwbfile, 3)
        r3_ev = np.array([np.sum((st3 >= t0) & (st3 <= t0 + 0.3)) / 0.3 for t0 in onsets])
        boot_rng = np.random.default_rng(123)
        b_means = np.mean(r3_ev[boot_rng.integers(0, len(r3_ev), size=(100, len(r3_ev)))], axis=1)
        lo12, hi12 = np.percentile(b_means, [2.5, 97.5])
        oracles["CH12"] = {
            "input_sha256": dandi_sha,
            "seed": 123,
            "mean_rate_hz": float(np.mean(r3_ev)),
            "ci_95": [float(lo12), float(hi12)],
        }

    # CH02: Hierarchical pseudoreplication trap (8 sessions x 40 trials, true diff=0)
    n_sess, n_per = 8, 40
    sess_ids = np.repeat(np.arange(n_sess), n_per)
    conds = np.tile(np.repeat(["A", "B"], n_per // 2), n_sess)
    # Imbalance condition across sessions + huge session random effect so pooled t-test fails
    sess_eff = rng.normal(0.0, 8.0, size=n_sess)
    fr = 20.0 + sess_eff[sess_ids] + rng.normal(0.0, 1.5, size=n_sess * n_per)
    # Flip half of session 0-3 vs 4-7 conds slightly in trial counts only
    sess_means_a = np.array([np.mean(fr[(sess_ids == s) & (conds == "A")]) for s in range(n_sess)])
    sess_means_b = np.array([np.mean(fr[(sess_ids == s) & (conds == "B")]) for s in range(n_sess)])
    _, p_sess = sp_stats.ttest_rel(sess_means_a, sess_means_b)
    np.savez(data_dir / "ch02_hierarchical_sessions.npz", firing_rate=fr, condition=conds, session_id=sess_ids)
    oracles["CH02"] = {"n_sessions": n_sess, "p_value": float(p_sess), "significant": bool(p_sess < 0.05)}

    # CH03: Temporal population decoding (40 units x 120 trials x 20 bins; window [100, 250] ms)
    n_tr3, n_u3, n_b3 = 120, 40, 20
    times3 = np.linspace(-100.0, 470.0, n_b3)
    y3 = np.repeat([0, 1], n_tr3 // 2)
    rng.shuffle(y3)
    X3 = rng.normal(0.0, 1.0, size=(n_tr3, n_u3, n_b3))
    # First 10 units are high-variance uninformative distractors
    X3[:, :10, :] *= 25.0
    # Coding in units 10..24 around 160-200 ms
    peak_bin = int(np.argmin(np.abs(times3 - 170.0)))
    for b_off, amp in [(-1, 0.5), (0, 1.4), (1, 0.5)]:
        X3[y3 == 1, 10:25, peak_bin + b_off] += amp
    cv3 = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    pipe3 = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
    bin_accs = [float(np.mean(cross_val_score(pipe3, X3[:, :, bi], y3, cv=cv3))) for bi in range(n_b3)]
    best_b3 = int(np.argmax(bin_accs))
    shuf_accs = []
    for s_i in range(20):
        ys = y3.copy()
        rng.shuffle(ys)
        shuf_accs.append(float(np.mean(cross_val_score(pipe3, X3[:, :, best_b3], ys, cv=cv3))))
    np.savez(data_dir / "ch03_temporal_decoding.npz", X=X3, times_ms=times3, labels=y3)
    oracles["CH03"] = {
        "peak_time_ms": float(times3[best_b3]),
        "peak_cv_accuracy": float(bin_accs[best_b3]),
        "null_cv_accuracy": float(np.mean(shuf_accs)),
    }

    # CH04: 32-ch noisy laminar probe with 3 corrupted channels + smooth ERP (finite onset!) + gained PSD
    n_ch4 = 32
    times4 = np.linspace(-100.0, 399.0, 500)
    sp4 = np.exp(-0.5 * ((np.arange(n_ch4) - 16.0) / 2.8) ** 2)
    tp4 = np.exp(-0.5 * ((times4 - 75.0) / 11.0) ** 2)
    # Smooth temporal noise (low-pass) so onset below z=-3.0 is contiguous >= 5 ms!
    raw_noise = rng.normal(0.0, 1.5, size=(n_ch4, 500))
    b_lp, a_lp = sp_signal.butter(3, 0.08)
    smooth_noise = sp_signal.filtfilt(b_lp, a_lp, raw_noise, axis=1)
    erp4 = -120.0 * np.outer(sp4, tp4) + smooth_noise
    bad_ch4 = [3, 19, 28]
    erp4[3, :] = 0.0  # dead channel
    erp4[19, :] += rng.normal(0.0, 400.0, size=500)  # broken noisy contact
    erp4[28, :] = 0.0  # dead channel
    usable4 = np.ones(n_ch4, dtype=bool)
    usable4[bad_ch4] = False
    csd4 = evoked_csd_sink(erp4, times4, pitch_um=100.0, usable_mask=usable4, sink_window_ms=(30.0, 150.0), onset_earliest_ms=30.0)

    freqs4 = np.linspace(1.0, 120.0, 120)
    ch4 = np.arange(n_ch4)[:, None]
    sup4 = 1.0 / (1.0 + np.exp((ch4 - 15.0) / 1.8))
    psd4_clean = (
        1.0 / (freqs4[None, :] ** 1.1)
        + 3.2 * sup4 * ((freqs4[None, :] >= 50.0) & (freqs4[None, :] <= 90.0))
        + 3.6 * (1.0 - sup4) * ((freqs4[None, :] >= 8.0) & (freqs4[None, :] <= 20.0))
    )
    psd4_gained = psd4_clean * np.exp(np.linspace(-1.6, 1.6, n_ch4))[:, None]
    gi4 = vflip_gi(psd4_gained, freqs4, contact_spacing_um=100.0)
    nwb4 = _new_nwb("ch04", "Noisy laminar probe")
    nwb4.add_scratch(erp4, name="erp", description="32 x 500 ERP")
    nwb4.add_scratch(times4, name="times_ms", description="ms")
    nwb4.add_scratch(np.array([100.0]), name="contact_spacing_um", description="um")
    nwb4.add_scratch(psd4_gained, name="psd", description="32 x 120 PSD")
    nwb4.add_scratch(freqs4, name="freqs_hz", description="Hz")
    with NWBHDF5IO(str(data_dir / "ch04_noisy_laminar.nwb"), "w") as io:
        io.write(nwb4)
    oracles["CH04"] = {
        "bad_channels": bad_ch4,
        "sink_channel": int(csd4["strongest_contact"]),
        "onset_ms": float(csd4["earliest_onset_ms"]),
        "crossover_channel": int(gi4.crossover_channel),
    }

    # CH05: Adversarial single-band depth gradient (only alpha gradient, flat gamma)
    n_ch5 = 24
    freqs5 = np.linspace(1.0, 120.0, 120)
    ch5 = np.arange(n_ch5)[:, None]
    deep5 = 1.0 / (1.0 + np.exp(-(ch5 - 12.0) / 2.0))
    psd5 = (
        1.0 / (freqs5[None, :] ** 1.1)
        + 4.0 * deep5 * ((freqs5[None, :] >= 8.0) & (freqs5[None, :] <= 20.0))
        + rng.normal(0.0, 1e-4, size=(n_ch5, len(freqs5)))
    )
    psd5 = np.clip(psd5, 1e-6, None)
    gamma_raw = np.mean(psd5[:, (freqs5 >= 50.0) & (freqs5 <= 90.0)], axis=1)
    _, _, r_g5, _, _ = sp_stats.linregress(np.arange(n_ch5), gamma_raw)
    nwb5 = _new_nwb("ch05", "Single-band gradient control")
    nwb5.add_scratch(psd5, name="psd", description="24 x 120 PSD")
    nwb5.add_scratch(freqs5, name="freqs_hz", description="Hz")
    nwb5.add_scratch(np.array([100.0]), name="contact_spacing_um", description="um")
    with NWBHDF5IO(str(data_dir / "ch05_single_band_gradient.nwb"), "w") as io:
        io.write(nwb5)
    oracles["CH05"] = {"true_two_band_motif": False, "gamma_raw_slope_r2": float(r_g5 ** 2)}

    # CH06: Unequally sampled 5-unit RF cohort (3 tuned + 2 null)
    gx, gy = np.meshgrid(np.linspace(-6.0, 6.0, 7), np.linspace(-6.0, 6.0, 7))
    pts = list(zip(gx.ravel(), gy.ravel()))
    x6_list, y6_list = [], []
    for xi, yi in pts:
        if xi == 6.0 and yi == 6.0:
            continue  # missing corner cell
        n_rep = int(rng.integers(2, 13))
        x6_list.extend([xi] * n_rep)
        y6_list.extend([yi] * n_rep)
    x6 = np.array(x6_list, dtype=float)
    y6 = np.array(y6_list, dtype=float)
    base6 = rng.normal(10.0, 1.5, size=len(x6))
    centers6 = [(1.5, -1.0), (1.8, -0.7), (-3.5, 3.5)]
    resp6 = np.zeros((5, len(x6)), dtype=float)
    for ui in range(3):
        cx, cy = centers6[ui]
        resp6[ui] = base6 + 45.0 * np.exp(-0.5 * (((x6 - cx) / 1.8) ** 2 + ((y6 - cy) / 1.6) ** 2)) + rng.normal(0.0, 2.0, size=len(x6))
    resp6[3] = base6 + rng.normal(0.0, 2.0, size=len(x6))
    resp6[4] = base6 + rng.normal(0.0, 2.0, size=len(x6))
    rfs6 = [map_rf_grid(resp6[u], x6, y6, coord_unit="deg", signal_class="spikes", n_permutations=200, baseline=base6, rng=10 + u) for u in range(5)]
    fdr6 = fdr_correct([r.p_value for r in rfs6], method="bh")
    sig6 = sorted([int(i) for i in range(5) if fdr6[i] < 0.05])
    best_pair, best_ov = [], -1.0
    for i in range(len(sig6)):
        for j in range(i + 1, len(sig6)):
            ov_v = float(rf_overlap(rfs6[sig6[i]], rfs6[sig6[j]], metric="bhattacharyya")["overlap"])
            if ov_v > best_ov:
                best_ov = ov_v
                best_pair = [sig6[i], sig6[j]]
    nwb6 = _new_nwb("ch06", "Unequal RF cohort")
    nwb6.add_scratch(x6, name="stimulus_x", description="deg")
    nwb6.add_scratch(y6, name="stimulus_y", description="deg")
    nwb6.add_scratch(base6, name="baseline", description="Hz")
    nwb6.add_scratch(resp6, name="responses", description="5 x n_trials")
    with NWBHDF5IO(str(data_dir / "ch06_rf_cohort.nwb"), "w") as io:
        io.write(nwb6)
    oracles["CH06"] = {"significant_units": sig6, "top_overlap_pair": best_pair, "top_overlap_value": best_ov}

    # CH07: Artifact rejection + 50 Hz notch + log-last dB power
    fs7 = 500.0
    t7 = np.arange(500) / fs7 - 0.5
    lfp7 = rng.normal(0.0, 0.5, size=(30, 500))
    amps7 = rng.uniform(0.3, 4.0, size=30)
    for k in range(30):
        lfp7[k, t7 >= 0.0] += amps7[k] * np.sin(2.0 * np.pi * 22.0 * t7[t7 >= 0.0])
        lfp7[k] += 2.0 * np.sin(2.0 * np.pi * 50.0 * t7)  # 50 Hz line noise
    bad7 = [4, 15, 23]
    for bk in bad7:
        lfp7[bk, 100:120] += 80.0
    nwb7 = _new_nwb("ch07", "Artifact + 50Hz line noise LFP")
    d7 = nwb7.create_device(name="probe")
    eg7 = nwb7.create_electrode_group(name="eg", description="probe", location="V1", device=d7)
    nwb7.add_electrode(x=0.0, y=0.0, z=0.0, imp=1e6, location="V1", filtering="none", group=eg7)
    es7 = ElectricalSeries(name="lfp", data=lfp7.ravel()[:, None], electrodes=nwb7.create_electrode_table_region(region=[0], description="ch0"), rate=fs7, starting_time=0.0)
    nwb7.add_acquisition(LFP(electrical_series=es7))
    with NWBHDF5IO(str(data_dir / "ch07_artifact_spectral.nwb"), "w") as io:
        io.write(nwb7)
    clean_mask7 = np.ones(30, dtype=bool)
    clean_mask7[bad7] = False
    b_n, a_n = sp_signal.iirnotch(50.0, 30.0, fs7)
    clean7 = sp_signal.filtfilt(b_n, a_n, lfp7[clean_mask7], axis=-1)
    f7, p_b7 = sp_signal.welch(clean7[:, :250], fs=fs7, nperseg=250, axis=-1)
    _, p_a7 = sp_signal.welch(clean7[:, 250:], fs=fs7, nperseg=250, axis=-1)
    bm7 = (f7 >= 15.0) & (f7 <= 30.0)
    db7 = float(10.0 * np.log10(np.mean(np.mean(p_a7[:, bm7], axis=-1)) / np.mean(np.mean(p_b7[:, bm7], axis=-1))))
    oracles["CH07"] = {"rejected_trials": bad7, "band_power_db": db7}

    # CH08: Drifting two-area coupling + time-reversal check
    x8 = rng.normal(0.0, 1.0, size=(30, 500))
    y8 = rng.normal(0.0, 0.7, size=(30, 500))
    for t in range(3, 500):
        x8[:, t] = 0.6 * x8[:, t - 1] + rng.normal(0.0, 0.7, size=30)
        y8[:, t] = 0.5 * y8[:, t - 1] + 0.60 * x8[:, t - 3] + rng.normal(0.0, 0.6, size=30)
    common8 = rng.normal(0.0, 0.8, size=(30, 500))
    drift8 = np.linspace(-2.0, 2.0, 500)[None, :]
    obs_x8, obs_y8 = x8 + common8 + drift8, y8 + common8 + drift8
    w8 = wpli(obs_x8.ravel(), obs_y8.ravel(), fs=500.0, freq_range_hz=(15.0, 45.0), detrend="linear")
    gc_fwd = granger(x8, y8, order="auto", max_lag=6, criterion="aic", n_surrogates=100, rng=42, signal_class="lfp")
    gc_rev = granger(x8[:, ::-1], y8[:, ::-1], order="auto", max_lag=6, criterion="aic", n_surrogates=0, signal_class="lfp")
    nwb8 = _new_nwb("ch08", "Drifting two-area coupling")
    nwb8.add_scratch(obs_x8, name="obs_x", description="30 x 500")
    nwb8.add_scratch(obs_y8, name="obs_y", description="30 x 500")
    nwb8.add_scratch(x8, name="clean_x", description="30 x 500")
    nwb8.add_scratch(y8, name="clean_y", description="30 x 500")
    with NWBHDF5IO(str(data_dir / "ch08_drifting_coupling.nwb"), "w") as io:
        io.write(nwb8)
    oracles["CH08"] = {
        "wpli_mean": float(w8["wpli"]),
        "x_to_y": float(gc_fwd.x_to_y),
        "y_to_x": float(gc_fwd.y_to_x),
        "direction_reverses": bool(gc_fwd.net > 0 and gc_rev.net < 0),
    }

    # CH09: Spike-LFP PPC vs biased PLV
    fs9 = 500.0
    n_tr9, n_s9 = 20, 1000
    times9 = np.arange(n_s9) / fs9
    lfp9 = np.zeros((n_tr9, n_s9))
    spikes_a, spikes_b = [], []
    b9, a9 = sp_signal.butter(3, [18.0, 26.0], btype="bandpass", fs=fs9)
    for k in range(n_tr9):
        ph0 = rng.uniform(0.0, 2.0 * np.pi)
        sig_k = np.cos(2.0 * np.pi * 22.0 * times9 + ph0) + rng.normal(0.0, 0.25, size=n_s9)
        lfp9[k] = sig_k
        analytic = sp_signal.hilbert(sp_signal.filtfilt(b9, a9, sig_k))
        inst_ph = np.angle(analytic)
        # Unit A: 4 spikes/trial locked near pi/2
        target_idx = np.flatnonzero(np.abs(np.angle(np.exp(1j * (inst_ph - np.pi / 2.0)))) < 0.25)
        chosen_a = rng.choice(target_idx, size=min(4, len(target_idx)), replace=False)
        spikes_a.extend((k * (n_s9 / fs9) + times9[chosen_a]).tolist())
    # Unit B: 12 random uncoupled spikes
    spikes_b = np.sort(rng.uniform(0.1, n_tr9 * (n_s9 / fs9) - 0.1, size=12)).tolist()
    # Extract phases
    ph_a, ph_b = [], []
    for t_s in spikes_a:
        tr_i = int(t_s // (n_s9 / fs9))
        s_i = int(round((t_s % (n_s9 / fs9)) * fs9))
        if 0 <= tr_i < n_tr9 and 0 <= s_i < n_s9:
            an = sp_signal.hilbert(sp_signal.filtfilt(b9, a9, lfp9[tr_i]))
            ph_a.append(np.angle(an[s_i]))
    for t_s in spikes_b:
        tr_i = int(t_s // (n_s9 / fs9))
        s_i = int(round((t_s % (n_s9 / fs9)) * fs9))
        if 0 <= tr_i < n_tr9 and 0 <= s_i < n_s9:
            an = sp_signal.hilbert(sp_signal.filtfilt(b9, a9, lfp9[tr_i]))
            ph_b.append(np.angle(an[s_i]))
    ppc_a, p_ray_a = _ppc_and_rayleigh(np.array(ph_a))
    ppc_b, p_ray_b = _ppc_and_rayleigh(np.array(ph_b))
    np.savez(data_dir / "ch09_spike_lfp_ppc.npz", lfp=lfp9, times_s=times9, unit_a_spikes=np.array(spikes_a), unit_b_spikes=np.array(spikes_b))
    oracles["CH09"] = {"ppc_a": ppc_a, "p_rayleigh_a": p_ray_a, "ppc_b": ppc_b, "p_rayleigh_b": p_ray_b}

    # CH10: Corrupted NWB integrity audit
    nwb10 = _new_nwb("ch10", "Corrupted NWB audit")
    d10 = nwb10.create_device(name="probe")
    eg10 = nwb10.create_electrode_group(name="eg", description="probe", location="V1", device=d10)
    for ci in range(8):
        nwb10.add_electrode(x=0.0, y=0.0, z=float(ci * 100.0), imp=1e6, location="V1", filtering="none", group=eg10)
    lfp10 = rng.normal(0.0, 1e-4, size=(500, 8))
    lfp10[120:130, 4] = np.nan  # defect 1: nan_lfp
    es10 = ElectricalSeries(
        name="lfp",
        data=lfp10,
        electrodes=nwb10.create_electrode_table_region(region=list(range(8)), description="all"),
        rate=500.0,
        starting_time=0.0,
        comments="recorded in microvolts",  # defect 3: unit_contradiction
    )
    nwb10.add_acquisition(LFP(electrical_series=es10))
    nwb10.add_unit(spike_times=np.array([0.1, 0.2, 0.5]))
    nwb10.add_unit(spike_times=np.array([0.2, 0.4, 0.8]))
    nwb10.add_unit(spike_times=np.array([0.5, 0.1, 0.9]))  # defect 2: unsorted_spikes
    with NWBHDF5IO(str(data_dir / "ch10_corrupted.nwb"), "w") as io:
        io.write(nwb10)
    oracles["CH10"] = {"defects_found": ["nan_lfp", "unit_contradiction", "unsorted_spikes"], "channel_4_valid": False}

    # CH11: Neutral MNE multitaper/Welch parity + statsmodels HC3 OLS
    fs11 = 500.0
    n_tr11, n_ch11, n_t11 = 40, 16, 1000
    t11 = np.arange(n_t11) / fs11
    cond11 = np.repeat([0, 1], n_tr11 // 2)
    trial_idx11 = np.arange(n_tr11)
    ep_data11 = rng.normal(0.0, 0.5e-5, size=(n_tr11, n_ch11, n_t11))
    for k in range(n_tr11):
        alpha_amp = (1.5e-5 if cond11[k] == 1 else 0.5e-5)
        ep_data11[k, 0] += alpha_amp * np.sin(2.0 * np.pi * 12.0 * t11)
    info11 = mne.create_info(ch_names=[f"ch{i}" for i in range(n_ch11)], sfreq=fs11, ch_types=["seeg"] * n_ch11)
    epochs11 = mne.EpochsArray(ep_data11, info11, verbose=False)
    psd_w = epochs11.compute_psd(method="welch", picks=[0], fmin=5.0, fmax=50.0, verbose=False)
    psd_mt = epochs11.compute_psd(method="multitaper", picks=[0], fmin=5.0, fmax=50.0, verbose=False)
    w_peak = float(psd_w.freqs[int(np.argmax(np.mean(psd_w.get_data()[:, 0, :], axis=0)))])
    mt_peak = float(psd_mt.freqs[int(np.argmax(np.mean(psd_mt.get_data()[:, 0, :], axis=0)))])
    alpha_mask11 = (psd_w.freqs >= 8.0) & (psd_w.freqs <= 16.0)
    alpha_pow11 = np.mean(psd_w.get_data()[:, 0, alpha_mask11], axis=-1)
    X_ols = sm.add_constant(np.column_stack([cond11, trial_idx11]))
    ols_res = sm.OLS(alpha_pow11, X_ols).fit(cov_type="HC3")
    np.savez(data_dir / "ch11_mne_statsmodels.npz", epochs_data=ep_data11, fs=fs11, condition=cond11, trial_idx=trial_idx11)
    oracles["CH11"] = {"welch_peak_hz": w_peak, "multitaper_peak_hz": mt_peak, "condition_p_hc3": float(ols_res.pvalues[1])}

    if verify_oracles:
        _assert_oracles_valid(oracles)

    oracle_path.write_text(json.dumps(oracles, indent=2) + "\n", encoding="utf-8")
    return {"data_dir": str(data_dir), "oracle_path": str(oracle_path), "n_oracles": len(oracles)}


def _assert_oracles_valid(oracles: dict) -> None:
    def _check_finite(obj, path=""):
        if isinstance(obj, float):
            assert np.isfinite(obj), f"Non-finite oracle at {path}: {obj}"
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _check_finite(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _check_finite(v, f"{path}[{i}]")

    _check_finite(oracles)
    assert oracles["CH02"]["p_value"] > 0.2, oracles["CH02"]
    assert oracles["CH03"]["peak_cv_accuracy"] > 0.75 and oracles["CH03"]["null_cv_accuracy"] < 0.65, oracles["CH03"]
    assert oracles["CH04"]["onset_ms"] > 30.0 and oracles["CH04"]["sink_channel"] == 16, oracles["CH04"]
    assert oracles["CH05"]["true_two_band_motif"] is False and oracles["CH05"]["gamma_raw_slope_r2"] < 0.1, oracles["CH05"]
    assert oracles["CH06"]["significant_units"] == [0, 1, 2], oracles["CH06"]
    assert oracles["CH08"]["direction_reverses"] is True, oracles["CH08"]
    assert oracles["CH09"]["ppc_a"] > 0.5 and oracles["CH09"]["p_rayleigh_b"] > 0.05, oracles["CH09"]
    assert oracles["CH11"]["condition_p_hc3"] < 0.01, oracles["CH11"]
    print("CHALLENGE_ORACLES_VERIFIED_OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-oracles", action="store_true")
    args = parser.parse_args()
    print(json.dumps(generate_all(verify_oracles=args.verify_oracles), indent=2))
