"""Executable worked-example verification for JNWB p5.2 on DANDI 000253 excerpt."""
from __future__ import annotations

import pathlib
import sys

import numpy as np
from pynwb import NWBHDF5IO
from scipy import stats

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar_curation import evoked_csd_sink  # noqa: E402
from jnwb.spectral import compute_psd  # noqa: E402


def main() -> None:
    nwb_path = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"
    with NWBHDF5IO(str(nwb_path), "r") as io:
        nwbfile = io.read()
        trials_df = nwbfile.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        units_df = nwbfile.units.to_dataframe()
        good_idx = np.flatnonzero(units_df["quality"].astype(str).to_numpy() == "good")
        all_trains = [np.asarray(t, dtype=float) for t in units_df["spike_times"]]

        lfp_cont = nwbfile.acquisition["probe_1_lfp"]
        lfp_segs = {
            seg: {
                "data": np.asarray(lfp_cont.electrical_series[f"probe_1_lfp_{seg}"].data[:], dtype=float)
                * float(lfp_cont.electrical_series[f"probe_1_lfp_{seg}"].conversion),
                "ticks": np.asarray(lfp_cont.electrical_series[f"probe_1_lfp_{seg}"].timestamps[:], dtype=float),
            }
            for seg in ("start", "window", "end")
        }
        lfp_elec = lfp_cont.electrical_series["probe_1_lfp_window"].electrodes.to_dataframe()

    # 1. Spiking modulation across good units + BH-FDR + cluster permutation test
    win_ms, bin_ms = (-200.0, 500.0), 20.0
    win_s = (win_ms[0] / 1000.0, win_ms[1] / 1000.0)
    centers_ms = np.linspace(win_ms[0] + bin_ms / 2.0, win_ms[1] - bin_ms / 2.0, 35)
    base_mask, evok_mask = centers_ms < 0.0, (centers_ms >= 0.0) & (centers_ms <= 300.0)

    p_raw, mods = [], []
    for uid in good_idx:
        rates = np.asarray(
            jnwb.bin_spikes(all_trains[int(uid)], window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"),
            dtype=float,
        )
        b_tr, e_tr = np.mean(rates[:, base_mask], axis=1), np.mean(rates[:, evok_mask], axis=1)
        _, p = stats.ttest_rel(e_tr, b_tr)
        p_raw.append(float(p) if np.isfinite(p) else 1.0)
        mods.append(float(np.mean(e_tr - b_tr)))

    q_fdr = jnwb.fdr_correct(p_raw, method="bh")
    sig_mask = np.asarray(q_fdr) < 0.05
    top_uid = int(good_idx[int(np.argmax(np.abs(np.where(sig_mask, mods, 0.0))))])
    top_rates = np.asarray(
        jnwb.bin_spikes(all_trains[top_uid], window_s=win_s, bin_ms=bin_ms, trial_starts=onsets, output="rate"),
        dtype=float,
    )
    b_tile = np.repeat(np.mean(top_rates[:, base_mask], axis=1, keepdims=True), int(np.sum(evok_mask)), axis=1)
    cl_top = jnwb.cluster_permutation_test(top_rates[:, evok_mask], b_tile, paired=True, n_permutations=1000, rng=42)

    # 2. Clock derivation, gamma (30-80 Hz) log-last vs mean-of-ratios, and 1D CSD
    clock = jnwb.derive_tick_clock([lfp_segs[s]["ticks"] for s in ("start", "window", "end")], all_trains)
    lfp_t, fs_lfp = clock.seconds(lfp_segs["window"]["ticks"]), float(clock.fs_hz)
    lfp_ch = lfp_segs["window"]["data"].T

    n_pre, n_post, n_base = int(round(0.4 * fs_lfp)), int(round(0.4 * fs_lfp)), int(round(0.35 * fs_lfp))
    erps, p_base, p_evok = [], [], []
    for t0 in onsets:
        idx0 = int(np.searchsorted(lfp_t, t0))
        if idx0 - n_pre >= 0 and idx0 + n_post <= lfp_ch.shape[1]:
            erps.append(lfp_ch[:, idx0 - n_pre:idx0 + n_post])
            fb, pb = compute_psd(lfp_ch[:, idx0 - n_base:idx0], fs=fs_lfp, axis=1, nperseg=min(256, n_base))
            fe, pe = compute_psd(lfp_ch[:, idx0:idx0 + n_base], fs=fs_lfp, axis=1, nperseg=min(256, n_base))
            gmask = (fb >= 30.0) & (fb <= 80.0)
            p_base.append(np.mean(pb[:, gmask], axis=1))
            p_evok.append(np.mean(pe[:, gmask], axis=1))

    p_base_arr, p_evok_arr = np.stack(p_base, axis=0), np.stack(p_evok, axis=0)
    db_log_last = np.asarray(jnwb.aggregate_to_db(p_evok_arr, p_base_arr, how="mean_of_ratios", aggregate_over=0))
    db_geom = np.mean(10.0 * np.log10(p_evok_arr / p_base_arr), axis=0)
    estimand_diff_db = float(np.mean(db_log_last - db_geom))

    erp_arr = np.mean(np.stack(erps, axis=0), axis=0)
    times_ms_lfp = np.linspace(-400.0, 400.0, erp_arr.shape[1])
    pitch_um = float(np.median(np.abs(np.diff(lfp_elec["probe_vertical_position"].to_numpy(dtype=float)))))
    csd_res = evoked_csd_sink(erp_arr, times_ms_lfp, pitch_um=pitch_um, sink_window_ms=(20.0, 200.0))

    print(f"good_units={len(good_idx)} fdr_modulated={int(np.sum(sig_mask))} top_unit={top_uid}")
    print(f"top_cluster_p={min(c['p_value'] for c in cl_top['clusters']):.6f}")
    print(f"fs_lfp_hz={fs_lfp:.4f} pitch_um={pitch_um:.1f} estimand_diff_db={estimand_diff_db:+.6f}")
    print(
        f"csd_contact={int(csd_res['strongest_contact'])} "
        f"z={float(csd_res['strongest_z']):.4f} onset_ms={float(csd_res['earliest_onset_ms']):.4f}"
    )


if __name__ == "__main__":
    main()
