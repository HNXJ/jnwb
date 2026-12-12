"""Reproducible worked examples WE1-WE4 pinned to jnwb==0.3.0."""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pynwb import NWBHDF5IO

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb import wpli  # noqa: E402
from jnwb.connectivity import granger  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.laminar import vflip2, vflip_gi  # noqa: E402
from jnwb.rf import map_rf_grid, rf_overlap  # noqa: E402
from jnwb.statistics import cluster_permutation_test, fdr_correct  # noqa: E402


FIG_DIR = REPO_ROOT / "artifacts" / "manuscript" / "figures"
RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"


def run_we1() -> dict:
    """WE1: Public DANDI 000253 excerpt spiking PSTH + cluster permutation test."""
    nwb_path = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
    info = jnwb.inspect(str(nwb_path))
    with NWBHDF5IO(str(nwb_path), "r") as io:
        nwbfile = io.read()
        trials_df = nwbfile.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        orientations = trials_df["orientation"].to_numpy(dtype=float)
        good_mask = nwbfile.units["quality"][:] == "good"
        good_indices = np.flatnonzero(good_mask)
        t_min, t_max = float(onsets.min() - 0.2), float(onsets.max() + 0.6)
        best_idx = int(good_indices[0])
        best_count = -1
        for idx in good_indices[:40]:
            st = jnwb.unit_spike_times(nwbfile, int(idx))
            c = int(np.sum((st >= t_min) & (st <= t_max)))
            if c > best_count:
                best_count = c
                best_idx = int(idx)
        spike_times = jnwb.unit_spike_times(nwbfile, best_idx)

    win_ms = (-200.0, 500.0)
    bin_ms = 20.0
    centers_ms, mean_rate, sem_rate = jnwb.raster_psth(spike_times, onsets, win_ms, bin_ms=bin_ms)
    rates_hz = np.asarray(
        jnwb.bin_spikes(
            spike_times,
            window_s=(win_ms[0] / 1000.0, win_ms[1] / 1000.0),
            bin_ms=bin_ms,
            trial_starts=onsets,
            output="rate",
        ),
        dtype=float,
    )

    base_mask = centers_ms < 0.0
    evoked_mask = (centers_ms >= 0.0) & (centers_ms <= 300.0)
    base_mean = np.mean(rates_hz[:, base_mask], axis=1)
    n_bins_evoked = int(np.sum(evoked_mask))
    base_tile = np.repeat(base_mean[:, None], n_bins_evoked, axis=1)
    evoked_rates = rates_hz[:, evoked_mask]
    stat_res = cluster_permutation_test(
        evoked_rates, base_tile, paired=True, n_permutations=1000, rng=42
    )

    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.3), constrained_layout=True)
    rel_spikes_x, rel_spikes_y = [], []
    for t_i, t0 in enumerate(onsets):
        rel_ms = (spike_times - t0) * 1000.0
        in_win = rel_ms[(rel_ms >= win_ms[0]) & (rel_ms <= win_ms[1])]
        rel_spikes_x.extend(in_win.tolist())
        rel_spikes_y.extend([t_i] * len(in_win))
    axes[0].scatter(rel_spikes_x, rel_spikes_y, s=3, color="#1f4e79", alpha=0.75)
    axes[0].axvline(0.0, color="#b22222", linestyle="--", linewidth=1.0)
    axes[0].set_title(f"WE1: DANDI 000253 Unit {best_idx} Raster (n={len(onsets)} trials)")
    axes[0].set_xlabel("Time from grating onset (ms)")
    axes[0].set_ylabel("Trial index")

    axes[1].plot(centers_ms, mean_rate, color="#1f4e79", linewidth=1.8, label="Mean rate")
    axes[1].fill_between(centers_ms, mean_rate - sem_rate, mean_rate + sem_rate,
                         color="#1f4e79", alpha=0.22, label="SEM")
    axes[1].axvline(0.0, color="#b22222", linestyle="--", linewidth=1.0)
    axes[1].set_title("Trial-Averaged Firing Rate & Cluster Test")
    axes[1].set_xlabel("Time from grating onset (ms)")
    axes[1].set_ylabel("Firing rate (Hz)")
    axes[1].legend(frameon=False, fontsize=8)

    fig.savefig(FIG_DIR / "we1_dandi_spiking.png", dpi=200)
    fig.savefig(FIG_DIR / "we1_dandi_spiking.pdf")
    plt.close(fig)

    cluster_p = stat_res.get("cluster_p_values", [])
    min_p = float(np.min(cluster_p)) if len(cluster_p) > 0 else 1.0
    return {
        "n_units_total": int(info["units"]["n_rows"]),
        "n_trials": int(len(onsets)),
        "selected_unit": best_idx,
        "n_spikes_in_window": best_count,
        "baseline_mean_hz": float(np.mean(base_mean)),
        "evoked_peak_hz": float(np.max(mean_rate[evoked_mask])),
        "n_clusters": int(len(cluster_p)),
        "min_cluster_p": min_p,
        "valid_orientations": int(np.sum(~np.isnan(orientations))),
    }


def run_we2() -> dict:
    """WE2: Laminar CSD + vFLIP2 vs gain-invariant vFLIP-GI + negative controls."""
    rng = np.random.default_rng(7)
    n_ch = 24
    pitch_um = 100.0
    depths_mm = np.arange(n_ch) * (pitch_um / 1000.0)
    freqs = np.linspace(1.0, 120.0, 120)
    n_t = 500
    times_ms = np.linspace(-100.0, 399.0, n_t)

    spatial_prof = np.exp(-0.5 * ((np.arange(n_ch) - 12.0) / 2.2) ** 2)
    temporal_prof = np.exp(-0.5 * ((times_ms - 75.0) / 16.0) ** 2)
    erp = -80.0 * np.outer(spatial_prof, temporal_prof) + rng.normal(0.0, 2.5, size=(n_ch, n_t))
    csd_res = evoked_csd_sink(erp, times_ms, pitch_um=pitch_um, sink_window_ms=(40.0, 150.0))

    ch = np.arange(n_ch)[:, None]
    gamma_band = (freqs[None, :] >= 50.0) & (freqs[None, :] <= 90.0)
    alpha_band = (freqs[None, :] >= 8.0) & (freqs[None, :] <= 20.0)
    sup_w = 1.0 / (1.0 + np.exp((ch - 11.0) / 1.5))
    deep_w = 1.0 - sup_w
    psd_clean = 1.0 / (freqs[None, :] ** 1.1) + 3.0 * sup_w * gamma_band + 3.5 * deep_w * alpha_band

    gain = np.exp(np.linspace(-1.2, 1.2, n_ch))[:, None]
    psd_gained = psd_clean * gain

    res_v2_clean = vflip2(psd_clean, freqs, contact_spacing_um=pitch_um)
    res_v2_gain = vflip2(psd_gained, freqs, contact_spacing_um=pitch_um)
    res_gi_clean = vflip_gi(psd_clean, freqs, contact_spacing_um=pitch_um)
    res_gi_gain = vflip_gi(psd_gained, freqs, contact_spacing_um=pitch_um)

    psd_null = (1.0 / (freqs[None, :] ** 1.2)) * (1.0 + rng.normal(0.0, 0.03, size=(n_ch, len(freqs))))
    psd_null = np.clip(psd_null, 1e-6, None)
    res_gi_null = vflip_gi(psd_null, freqs, contact_spacing_um=pitch_um)

    # Geometric-mean normalized band profiles for visualization
    gm_clean = np.exp(np.mean(np.log(psd_clean), axis=1, keepdims=True))
    gm_gained = np.exp(np.mean(np.log(psd_gained), axis=1, keepdims=True))
    norm_clean = psd_clean / gm_clean
    norm_gained = psd_gained / gm_gained
    g_prof_clean = np.mean(norm_clean[:, (freqs >= 50.0) & (freqs <= 90.0)], axis=1)
    g_prof_gain = np.mean(norm_gained[:, (freqs >= 50.0) & (freqs <= 90.0)], axis=1)
    a_prof_clean = np.mean(norm_clean[:, (freqs >= 8.0) & (freqs <= 20.0)], axis=1)
    a_prof_gain = np.mean(norm_gained[:, (freqs >= 8.0) & (freqs <= 20.0)], axis=1)

    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.3), constrained_layout=True)
    axes[0].imshow(erp, aspect="auto", cmap="RdBu_r",
                   extent=[times_ms[0], times_ms[-1], depths_mm[-1], depths_mm[0]])
    sink_ch = int(csd_res["strongest_contact"]) if np.isfinite(csd_res["strongest_contact"]) else 0
    axes[0].axhline(depths_mm[sink_ch], color="k", linestyle="--", linewidth=1.2)
    axes[0].set_title(f"WE2: Laminar LFP & CSD Sink (ch {sink_ch})")
    axes[0].set_xlabel("Time (ms)")
    axes[0].set_ylabel("Depth (mm)")

    axes[1].plot(g_prof_clean, depths_mm, label="Gamma (clean)", color="#d95f02", linewidth=1.8)
    axes[1].plot(g_prof_gain, depths_mm, "--", label="Gamma (gained)", color="#1b9e77", linewidth=1.4)
    axes[1].plot(a_prof_clean, depths_mm, label="Alpha (clean)", color="#7570b3", linewidth=1.8)
    axes[1].plot(a_prof_gain, depths_mm, "--", label="Alpha (gained)", color="#e7298a", linewidth=1.4)
    axes[1].invert_yaxis()
    axes[1].set_title(f"vFLIP-GI Gain Invariance (xover={res_gi_gain.crossover_channel})")
    axes[1].set_xlabel("Geo-mean normalized band power")
    axes[1].set_ylabel("Depth (mm)")
    axes[1].legend(frameon=False, fontsize=7)

    labels = ["vFLIP2\nclean", "vFLIP2\ngained", "vFLIP-GI\nclean", "vFLIP-GI\ngained", "vFLIP-GI\nnull"]
    xovers = [
        res_v2_clean.crossover_channel if res_v2_clean.crossover_channel is not None else np.nan,
        res_v2_gain.crossover_channel if res_v2_gain.crossover_channel is not None else np.nan,
        res_gi_clean.crossover_channel if res_gi_clean.crossover_channel is not None else np.nan,
        res_gi_gain.crossover_channel if res_gi_gain.crossover_channel is not None else np.nan,
        res_gi_null.crossover_channel if res_gi_null.crossover_channel is not None else np.nan,
    ]
    colors = ["#4daf4a", "#e41a1c", "#377eb8", "#377eb8", "#999999"]
    axes[2].bar(range(len(labels)), [0 if np.isnan(v) else v for v in xovers], color=colors)
    for idx_b, val in enumerate(xovers):
        txt = "None" if np.isnan(val) else f"{val:.0f}"
        axes[2].text(idx_b, (0 if np.isnan(val) else val) + 0.4, txt, ha="center", fontsize=8)
    axes[2].set_xticks(range(len(labels)))
    axes[2].set_xticklabels(labels, fontsize=7.5)
    axes[2].set_ylim(0, n_ch)
    axes[2].set_ylabel("Estimated crossover channel")
    axes[2].set_title("Gain Perturbation & Null Control")

    fig.savefig(FIG_DIR / "we2_laminar_vflip_gi.png", dpi=200)
    fig.savefig(FIG_DIR / "we2_laminar_vflip_gi.pdf")
    plt.close(fig)

    return {
        "csd_sink_channel": sink_ch,
        "csd_onset_ms": float(csd_res["earliest_onset_ms"]) if np.isfinite(csd_res["earliest_onset_ms"]) else None,
        "vflip2_clean_accepted": bool(res_v2_clean.accepted),
        "vflip2_clean_crossover": res_v2_clean.crossover_channel,
        "vflip2_gained_accepted": bool(res_v2_gain.accepted),
        "vflip2_gained_crossover": res_v2_gain.crossover_channel,
        "vflip_gi_clean_accepted": bool(res_gi_clean.accepted),
        "vflip_gi_clean_crossover": res_gi_clean.crossover_channel,
        "vflip_gi_gained_accepted": bool(res_gi_gain.accepted),
        "vflip_gi_gained_crossover": res_gi_gain.crossover_channel,
        "vflip_gi_null_accepted": bool(res_gi_null.accepted),
        "vflip_gi_null_crossover": res_gi_null.crossover_channel,
    }


def run_we3() -> dict:
    """WE3: Spatial RF mapping + overlap + MNE-NWB PSD interoperability."""
    rng = np.random.default_rng(12)
    gx, gy = np.meshgrid(np.linspace(-6.0, 6.0, 7), np.linspace(-6.0, 6.0, 7))
    x_grid, y_grid = gx.ravel(), gy.ravel()
    x = np.repeat(x_grid, 8)
    y = np.repeat(y_grid, 8)
    baseline = rng.normal(10.0, 1.5, size=len(x))
    rf1_true = 45.0 * np.exp(-0.5 * (((x - 1.5) / 1.8) ** 2 + ((y + 1.0) / 1.4) ** 2))
    rf2_true = 40.0 * np.exp(-0.5 * (((x - 2.2) / 1.6) ** 2 + ((y + 0.5) / 1.7) ** 2))
    resp1 = baseline + rf1_true + rng.normal(0.0, 2.0, size=len(x))
    resp2 = baseline + rf2_true + rng.normal(0.0, 2.0, size=len(x))
    resp_null = baseline + rng.normal(0.0, 2.0, size=len(x))

    rf1 = map_rf_grid(resp1, x, y, coord_unit="deg", signal_class="spikes",
                      n_permutations=300, baseline=baseline, n_bootstrap=100, rng=1)
    rf2 = map_rf_grid(resp2, x, y, coord_unit="deg", signal_class="spikes",
                      n_permutations=300, baseline=baseline, n_bootstrap=100, rng=2)
    rf_null = map_rf_grid(resp_null, x, y, coord_unit="deg", signal_class="spikes",
                          n_permutations=300, baseline=baseline, rng=3)
    ov = rf_overlap(rf1, rf2, metric="bhattacharyya")

    import mne
    fs = 500.0
    t = np.arange(2000) / fs
    sig = np.sin(2.0 * np.pi * 20.0 * t)[None, :] + rng.normal(0.0, 0.2, size=(1, len(t)))
    info = mne.create_info(ch_names=["LFP0"], sfreq=fs, ch_types=["seeg"])
    raw = mne.io.RawArray(sig * 1e-6, info, verbose=False)
    freqs_all, psd_all = jnwb.mne.compute_psd(raw)
    band = (freqs_all >= 2.0) & (freqs_all <= 60.0)
    freqs_mne, psd_mne = freqs_all[band], psd_all[:, band]
    peak_freq_hz = float(freqs_mne[int(np.argmax(psd_mne[0]))])

    fig, axes = plt.subplots(1, 3, figsize=(10.2, 3.2), constrained_layout=True)
    im1 = axes[0].imshow(rf1.response_map, origin="lower", cmap="viridis",
                         extent=[rf1.grid_x[0], rf1.grid_x[-1], rf1.grid_y[0], rf1.grid_y[-1]])
    axes[0].plot(rf1.center[0], rf1.center[1], "r+", markersize=10, markeredgewidth=2)
    axes[0].set_title(f"WE3: Unit 1 RF (R²={rf1.r2:.2f}, p={rf1.p_value:.3f})")
    axes[0].set_xlabel("Azimuth (deg)")
    axes[0].set_ylabel("Elevation (deg)")
    fig.colorbar(im1, ax=axes[0], shrink=0.8)

    im2 = axes[1].imshow(rf2.response_map, origin="lower", cmap="viridis",
                         extent=[rf2.grid_x[0], rf2.grid_x[-1], rf2.grid_y[0], rf2.grid_y[-1]])
    axes[1].plot(rf2.center[0], rf2.center[1], "r+", markersize=10, markeredgewidth=2)
    ov_val = float(ov["bhattacharyya"] if "bhattacharyya" in ov else ov.get("overlap", 0.0))
    axes[1].set_title(f"Unit 2 RF (overlap={ov_val:.2f})")
    axes[1].set_xlabel("Azimuth (deg)")
    axes[1].set_ylabel("Elevation (deg)")
    fig.colorbar(im2, ax=axes[1], shrink=0.8)

    axes[2].semilogy(freqs_mne, psd_mne[0], color="#1f4e79", linewidth=1.6)
    axes[2].axvline(peak_freq_hz, color="#b22222", linestyle="--", linewidth=1.0)
    axes[2].set_title(f"jnwb.mne PSD (peak={peak_freq_hz:.1f} Hz)")
    axes[2].set_xlabel("Frequency (Hz)")
    axes[2].set_ylabel("PSD (V²/Hz)")

    fig.savefig(FIG_DIR / "we3_rf_mne_interop.png", dpi=200)
    fig.savefig(FIG_DIR / "we3_rf_mne_interop.pdf")
    plt.close(fig)

    return {
        "rf1_center": [float(rf1.center[0]), float(rf1.center[1])],
        "rf1_r2": float(rf1.r2),
        "rf1_p_value": float(rf1.p_value),
        "rf2_center": [float(rf2.center[0]), float(rf2.center[1])],
        "rf_null_p_value": float(rf_null.p_value),
        "bhattacharyya_overlap": ov_val,
        "ov_keys": sorted(ov.keys()),
        "mne_psd_peak_hz": peak_freq_hz,
    }


def run_we4() -> dict:
    """WE4: Multi-area wPLI + Granger causality + surrogate nulls + FDR."""
    rng = np.random.default_rng(99)
    fs = 500.0
    n_trials, n_t = 30, 500
    x = rng.normal(0.0, 1.0, size=(n_trials, n_t))
    y = rng.normal(0.0, 0.7, size=(n_trials, n_t))
    for t in range(2, n_t):
        x[:, t] = 0.6 * x[:, t - 1] + rng.normal(0.0, 0.7, size=n_trials)
        y[:, t] = 0.5 * y[:, t - 1] + 0.55 * x[:, t - 2] + rng.normal(0.0, 0.6, size=n_trials)
    common = rng.normal(0.0, 0.8, size=(n_trials, n_t))
    x_obs = x + common
    y_obs = y + common

    # wpli operates on 1D continuous signals: concatenate or evaluate on concatenated signal
    wpli_res = wpli(x_obs.ravel(), y_obs.ravel(), fs=fs, freq_range_hz=(4.0, 80.0), detrend="constant")
    gc_res = granger(x, y, order="auto", max_lag=6, criterion="aic",
                     n_surrogates=100, rng=42, signal_class="lfp")

    p_vals = np.array([
        float(gc_res.p_x_to_y) if gc_res.p_x_to_y is not None else 1.0,
        float(gc_res.p_y_to_x) if gc_res.p_y_to_x is not None else 1.0,
    ])
    p_fdr = fdr_correct(p_vals, method="bh")

    freqs_w = np.asarray(wpli_res["freqs"], dtype=float)
    spec_w = np.asarray(wpli_res["wpli_spectrum"], dtype=float)
    band_mask = (freqs_w >= 4.0) & (freqs_w <= 80.0)

    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.2), constrained_layout=True)
    axes[0].plot(freqs_w[band_mask], spec_w[band_mask], color="#2b8cbe", linewidth=1.6)
    axes[0].set_title(f"WE4: wPLI Under Shared Zero-Lag Noise (mean={wpli_res['wpli']:.3f})")
    axes[0].set_xlabel("Frequency (Hz)")
    axes[0].set_ylabel("wPLI")

    bars = axes[1].bar(["X -> Y", "Y -> X"], [float(gc_res.x_to_y), float(gc_res.y_to_x)],
                       color=["#1f4e79", "#b0b0b0"])
    axes[1].set_title(f"Granger Causality (FDR p={p_fdr[0]:.3f}, {p_fdr[1]:.3f})")
    axes[1].set_ylabel("Granger causality (nats)")
    for b, val in zip(bars, [gc_res.x_to_y, gc_res.y_to_x]):
        axes[1].text(b.get_x() + b.get_width() / 2.0, val + 0.005, f"{val:.3f}", ha="center", fontsize=8)

    fig.savefig(FIG_DIR / "we4_connectivity_nulls.png", dpi=200)
    fig.savefig(FIG_DIR / "we4_connectivity_nulls.pdf")
    plt.close(fig)

    return {
        "wpli_mean": float(wpli_res["wpli"]),
        "wpli_peak_hz": float(freqs_w[band_mask][int(np.argmax(spec_w[band_mask]))]),
        "wpli_peak_val": float(np.max(spec_w[band_mask])),
        "granger_x_to_y": float(gc_res.x_to_y),
        "granger_y_to_x": float(gc_res.y_to_x),
        "p_raw": [float(v) for v in p_vals],
        "p_fdr_bh": [float(v) for v in p_fdr],
    }


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    RES_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "jnwb_version": jnwb.__version__,
        "we1": run_we1(),
        "we2": run_we2(),
        "we3": run_we3(),
        "we4": run_we4(),
    }
    out_path = RES_DIR / "worked_examples_summary.json"
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
