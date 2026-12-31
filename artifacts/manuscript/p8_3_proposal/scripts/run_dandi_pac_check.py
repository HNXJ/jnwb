#!/usr/bin/env python3
"""Lightweight recorded-data PAC check on the existing local public DANDI 000253
VISpm 10-contact LFP excerpt (single session, zero new downloads).

Runs two checks using jnwb==0.3.6 library functions:
  (a) Continuous 10-contact VISpm LFP PAC:
      phase=(4, 10) Hz, amp=(30, 80) Hz, n_bins=18, filter_order=4,
      n_surrogates=200 (time_shift), edge_trim_s=0.5, rng=0, BH-FDR across 10 contacts.
  (b) Trial-level evoked [0, 0.5) vs. baseline [-0.5, 0) on the 100 grating trials
      (plus grating [0, 0.5) n=100 vs. blank [0, 0.5) n=25):
      Continuous-trace bandpass + Hilbert before slicing (no epoch-edge ringing),
      per-trial Tort MI via jnwb.modulation_index, comparing unmatched MW / Wilcoxon,
      jnwb.stratify_trials_by_power (Cheb 0.50, Euc 0.50, Euc 0.25), and OLS log(MI)
      adjusting for log10(P_theta) + log10(P_gamma) (floor 1e-12).

Writes artifacts/manuscript/p8_3_proposal/results/dandi_pac_check_v036.json.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import time
from pathlib import Path

import jnwb
import numpy as np
from pynwb import NWBHDF5IO
from scipy import stats

REPO = Path(__file__).resolve().parents[4]
EXCERPT = REPO / "examples/data/dandi000253_excerpt.nwb"
OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/dandi_pac_check_v036.json"

PHASE_BAND = (4.0, 10.0)
AMP_BAND = (30.0, 80.0)
N_BINS = 18
FILTER_ORDER = 4
N_SURROGATES = 200
EDGE_TRIM_S = 0.5
RNG_SEED = 0
WIN_S = 0.5
MI_FLOOR = 1e-12
BANDS = {"theta": PHASE_BAND, "gamma": AMP_BAND}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_mw(a: np.ndarray, b: np.ndarray) -> dict[str, float | int]:
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    if len(a) < 2 or len(b) < 2:
        return {"n_a": int(len(a)), "n_b": int(len(b)), "stat": float("nan"), "p": float("nan")}
    res = stats.mannwhitneyu(a, b, alternative="two-sided")
    return {"n_a": int(len(a)), "n_b": int(len(b)), "stat": float(res.statistic), "p": float(res.pvalue)}


def _safe_wilc(a: np.ndarray, b: np.ndarray) -> dict[str, float | int]:
    ok = np.isfinite(a) & np.isfinite(b)
    d = a[ok] - b[ok]
    if len(d) < 5 or np.all(d == 0.0):
        return {"n_pairs": int(len(d)), "stat": float("nan"), "p": float("nan")}
    res = stats.wilcoxon(d, alternative="two-sided", zero_method="wilcox")
    return {"n_pairs": int(len(d)), "stat": float(res.statistic), "p": float(res.pvalue)}


def _ols_logmi(
    mi_a: np.ndarray,
    mi_b: np.ndarray,
    pow_a: np.ndarray,
    pow_b: np.ndarray,
) -> dict[str, float | int]:
    """OLS: log(max(MI, 1e-12)) ~ 1 + cond(a=1, b=0) + log10(P_theta) + log10(P_gamma)."""
    ok_a = np.isfinite(mi_a) & np.all(np.isfinite(pow_a), axis=1)
    ok_b = np.isfinite(mi_b) & np.all(np.isfinite(pow_b), axis=1)
    y = np.concatenate([
        np.log(np.maximum(mi_a[ok_a], MI_FLOOR)),
        np.log(np.maximum(mi_b[ok_b], MI_FLOOR)),
    ])
    cond = np.concatenate([np.ones(int(ok_a.sum())), np.zeros(int(ok_b.sum()))])
    lp = np.vstack([
        np.log10(np.maximum(pow_a[ok_a], 1e-30)),
        np.log10(np.maximum(pow_b[ok_b], 1e-30)),
    ])
    X = np.column_stack([np.ones(len(y)), cond, lp])
    n, p = X.shape
    df = n - p
    if df <= 2:
        return {"n_a": int(ok_a.sum()), "n_b": int(ok_b.sum()), "beta": float("nan"), "se": float("nan"), "t": float("nan"), "p": float("nan"), "ratio": float("nan")}
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    s2 = float(resid @ resid) / df
    cov = s2 * np.linalg.inv(X.T @ X)
    se = float(np.sqrt(max(cov[1, 1], 0.0)))
    t_val = float(beta[1] / se) if se > 0 else float("nan")
    p_val = float(2.0 * stats.t.sf(abs(t_val), df)) if np.isfinite(t_val) else float("nan")
    return {
        "n_a": int(ok_a.sum()),
        "n_b": int(ok_b.sum()),
        "df": int(df),
        "beta": float(beta[1]),
        "se": se,
        "t": t_val,
        "p": p_val,
        "ratio_exp_beta": float(np.exp(beta[1])),
    }


def _slice_epochs(arr: np.ndarray, starts: np.ndarray, n_win: int) -> np.ndarray:
    """Slice arr (..., n_samples) at integer starts into (len(starts), ..., n_win)."""
    return np.stack([arr[..., s : s + n_win] for s in starts], axis=0)


def _compare_pair(
    sig_a: np.ndarray,
    sig_b: np.ndarray,
    mi_a: np.ndarray,
    mi_b: np.ndarray,
    fs: float,
    paired: bool,
) -> dict:
    """Compare condition A vs B with unmatched, stratified (Cheb 0.50, Euc 0.50, Euc 0.25), and OLS."""
    out: dict = {
        "median_mi_a": float(np.nanmedian(mi_a)),
        "median_mi_b": float(np.nanmedian(mi_b)),
        "n_valid_a": int(np.isfinite(mi_a).sum()),
        "n_valid_b": int(np.isfinite(mi_b).sum()),
        "n_nan_a": int((~np.isfinite(mi_a)).sum()),
        "n_nan_b": int((~np.isfinite(mi_b)).sum()),
        "unmatched_mw": _safe_mw(mi_a, mi_b),
    }
    if paired:
        out["unmatched_wilcoxon"] = _safe_wilc(mi_a, mi_b)

    calipers = [
        ("cheb_050", "chebyshev", 0.50),
        ("euc_050", "euclidean", 0.50),
        ("euc_025", "euclidean", 0.25),
    ]
    pow_a = pow_b = None
    for key, metric, max_z in calipers:
        st = jnwb.stratify_trials_by_power(
            sig_a,
            sig_b,
            fs=fs,
            bands_hz=BANDS,
            max_z_distance=max_z,
            log_power=True,
            metric=metric,
        )
        if pow_a is None:
            pow_a = st["power_a"]
            pow_b = st["power_b"]
        ia = np.asarray(st["indices_a"], dtype=int)
        ib = np.asarray(st["indices_b"], dtype=int)
        smd_before = [float(x) for x in np.asarray(st["smd_before"], float).ravel()]
        smd_after = [float(x) for x in np.asarray(st["smd_after"], float).ravel()]
        # Filter to matched pairs where both MI values are finite
        ok_m = np.isfinite(mi_a[ia]) & np.isfinite(mi_b[ib]) if len(ia) else np.zeros(0, dtype=bool)
        ma = mi_a[ia][ok_m]
        mb = mi_b[ib][ok_m]
        entry = {
            "metric": metric,
            "max_z_distance": max_z,
            "n_matched": int(st["n_matched"]),
            "n_matched_finite_mi": int(ok_m.sum()),
            "smd_before_theta_gamma": smd_before,
            "smd_after_theta_gamma": smd_after,
            "smd_before_max": float(np.max(np.abs(smd_before))) if smd_before else float("nan"),
            "smd_after_max": float(np.max(np.abs(smd_after))) if smd_after else float("nan"),
            "mw": _safe_mw(ma, mb),
            "wilcoxon": _safe_wilc(ma, mb),
        }
        out[key] = entry

    assert pow_a is not None and pow_b is not None
    # Mean log10 power shifts (cond A - cond B)
    lpa = np.log10(np.maximum(pow_a, 1e-30))
    lpb = np.log10(np.maximum(pow_b, 1e-30))
    out["mean_delta_log10_power_theta"] = float(np.mean(lpa[:, 0]) - np.mean(lpb[:, 0]))
    out["mean_delta_log10_power_gamma"] = float(np.mean(lpa[:, 1]) - np.mean(lpb[:, 1]))
    out["ols_logmi"] = _ols_logmi(mi_a, mi_b, pow_a, pow_b)
    return out


def main() -> int:
    t0 = time.time()
    assert EXCERPT.exists(), f"Missing {EXCERPT}"
    excerpt_sha = _sha256_file(EXCERPT)

    with NWBHDF5IO(str(EXCERPT), "r") as io:
        nwb = io.read()
        trials_df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = trials_df["start_time"].to_numpy(dtype=float)
        ori = trials_df["orientation"].to_numpy(dtype=float)
        is_blank = np.isnan(ori)
        is_grating = ~is_blank

        units_df = nwb.units.to_dataframe()
        all_trains = [np.asarray(t, dtype=float) for t in units_df["spike_times"]]

        lfp_cont = nwb.acquisition["probe_1_lfp"]
        tick_segs = [
            np.asarray(lfp_cont.electrical_series[f"probe_1_lfp_{s}"].timestamps[:], dtype=float)
            for s in ("start", "window", "end")
        ]
        es_win = lfp_cont.electrical_series["probe_1_lfp_window"]
        lfp_uv = (np.asarray(es_win.data[:], dtype=float) * float(es_win.conversion)).T  # (10, n_samples)
        ticks_win = tick_segs[1]
        elec_df = es_win.electrodes.to_dataframe()
        elec_ids = [int(i) for i in elec_df.index.to_numpy()]
        vert_pos_um = [float(v) for v in elec_df["probe_vertical_position"].to_numpy()]
        locations = [str(s) for s in elec_df["location"].to_numpy()]

    clock = jnwb.derive_tick_clock(tick_segs, all_trains)
    fs = float(clock.fs_hz)
    t_win = clock.seconds(ticks_win)
    n_ch, n_samp = lfp_uv.shape
    edge_trim = int(round(EDGE_TRIM_S * fs))
    n_win = int(round(WIN_S * fs))

    # (a) Continuous 10-contact VISpm LFP PAC
    cont_rows = []
    for ch in range(n_ch):
        res = jnwb.phase_amplitude_coupling(
            lfp_uv[ch],
            fs,
            PHASE_BAND,
            AMP_BAND,
            method="tort_mi",
            n_bins=N_BINS,
            filter_order=FILTER_ORDER,
            n_surrogates=N_SURROGATES,
            surrogate_method="time_shift",
            edge_trim_samples=edge_trim,
            rng=RNG_SEED,
        )
        cont_rows.append({
            "ch_idx": ch,
            "electrode_id": elec_ids[ch],
            "probe_vertical_position_um": vert_pos_um[ch],
            "location": locations[ch],
            "mi": float(res.mi),
            "z_score": float(res.z_score),
            "p_value": float(res.p_value),
            "preferred_phase_rad": float(res.preferred_phase_rad),
            "mvl_normalized": float(res.mvl_normalized),
            "surrogate_mean": float(res.surrogate_mean),
            "surrogate_std": float(res.surrogate_std),
            "n_samples_trimmed": int(n_samp - 2 * edge_trim),
            "duration_trimmed_s": float((n_samp - 2 * edge_trim) / fs),
        })
    p_cont = np.array([r["p_value"] for r in cont_rows], dtype=float)
    q_cont = np.asarray(jnwb.fdr_correct(p_cont, method="bh"), dtype=float)
    for r, q in zip(cont_rows, q_cont):
        r["q_bh"] = float(q)
        r["sig_bh_005"] = bool(q < 0.05)

    # (b) Trial-level PAC: continuous-trace filter + Hilbert before slicing (no epoch edge artifacts)
    pac_mod = importlib.import_module(jnwb.phase_amplitude_coupling.__module__)
    phi_all, amp_all = pac_mod._extract_phase_and_amp(
        lfp_uv, lfp_uv, fs, PHASE_BAND, AMP_BAND, FILTER_ORDER, 0
    )

    on_g = onsets[is_grating]
    on_b = onsets[is_blank]
    idx_g_evok = np.searchsorted(t_win, on_g)
    idx_g_base = idx_g_evok - n_win
    idx_b_evok = np.searchsorted(t_win, on_b)
    assert np.all(idx_g_base >= edge_trim) and np.all(idx_g_evok + n_win <= n_samp - edge_trim)
    assert np.all(idx_b_evok >= edge_trim) and np.all(idx_b_evok + n_win <= n_samp - edge_trim)

    evok_base_rows = []
    grat_blank_rows = []
    for ch in range(n_ch):
        sig_g_evok = _slice_epochs(lfp_uv[ch], idx_g_evok, n_win)
        sig_g_base = _slice_epochs(lfp_uv[ch], idx_g_base, n_win)
        sig_b_evok = _slice_epochs(lfp_uv[ch], idx_b_evok, n_win)

        phi_g_evok = _slice_epochs(phi_all[ch], idx_g_evok, n_win)
        amp_g_evok = _slice_epochs(amp_all[ch], idx_g_evok, n_win)
        phi_g_base = _slice_epochs(phi_all[ch], idx_g_base, n_win)
        amp_g_base = _slice_epochs(amp_all[ch], idx_g_base, n_win)
        phi_b_evok = _slice_epochs(phi_all[ch], idx_b_evok, n_win)
        amp_b_evok = _slice_epochs(amp_all[ch], idx_b_evok, n_win)

        mi_g_evok = np.array(
            [float(jnwb.modulation_index(phi_g_evok[i], amp_g_evok[i], n_bins=N_BINS)["mi"]) for i in range(len(on_g))],
            dtype=float,
        )
        mi_g_base = np.array(
            [float(jnwb.modulation_index(phi_g_base[i], amp_g_base[i], n_bins=N_BINS)["mi"]) for i in range(len(on_g))],
            dtype=float,
        )
        mi_b_evok = np.array(
            [float(jnwb.modulation_index(phi_b_evok[i], amp_b_evok[i], n_bins=N_BINS)["mi"]) for i in range(len(on_b))],
            dtype=float,
        )

        eb = _compare_pair(sig_g_evok, sig_g_base, mi_g_evok, mi_g_base, fs, paired=True)
        eb.update({"ch_idx": ch, "electrode_id": elec_ids[ch], "location": locations[ch]})
        evok_base_rows.append(eb)

        gb = _compare_pair(sig_g_evok, sig_b_evok, mi_g_evok, mi_b_evok, fs, paired=False)
        gb.update({"ch_idx": ch, "electrode_id": elec_ids[ch], "location": locations[ch]})
        grat_blank_rows.append(gb)

    # BH-FDR across the 10 contacts per method (descriptive single-session multiplicity check)
    def _add_bh(rows: list[dict], getter) -> dict[str, int]:
        pvals = np.array([getter(r) for r in rows], dtype=float)
        ok = np.isfinite(pvals)
        qvals = np.full_like(pvals, np.nan)
        if ok.any():
            qvals[ok] = np.asarray(jnwb.fdr_correct(pvals[ok], method="bh"), dtype=float)
        return {"n_sig_p005": int(np.sum(pvals[ok] < 0.05)), "n_sig_q005": int(np.sum(qvals[ok] < 0.05)), "min_q": float(np.nanmin(qvals)) if ok.any() else float("nan")}

    method_getters_eb = {
        "unmatched_mw": lambda r: r["unmatched_mw"]["p"],
        "unmatched_wilcoxon": lambda r: r["unmatched_wilcoxon"]["p"],
        "cheb_050_mw": lambda r: r["cheb_050"]["mw"]["p"],
        "cheb_050_wilcoxon": lambda r: r["cheb_050"]["wilcoxon"]["p"],
        "euc_050_mw": lambda r: r["euc_050"]["mw"]["p"],
        "euc_050_wilcoxon": lambda r: r["euc_050"]["wilcoxon"]["p"],
        "euc_025_mw": lambda r: r["euc_025"]["mw"]["p"],
        "euc_025_wilcoxon": lambda r: r["euc_025"]["wilcoxon"]["p"],
        "ols_logmi": lambda r: r["ols_logmi"]["p"],
    }
    method_getters_gb = {k: v for k, v in method_getters_eb.items() if k != "unmatched_wilcoxon"}

    eb_summary = {k: _add_bh(evok_base_rows, fn) for k, fn in method_getters_eb.items()}
    gb_summary = {k: _add_bh(grat_blank_rows, fn) for k, fn in method_getters_gb.items()}

    # Add per-row q_bh for key tests
    for name, fn in method_getters_eb.items():
        ps = np.array([fn(r) for r in evok_base_rows], dtype=float)
        qs = np.asarray(jnwb.fdr_correct(ps, method="bh"), dtype=float) if np.all(np.isfinite(ps)) else np.full_like(ps, np.nan)
        for r, q in zip(evok_base_rows, qs):
            r.setdefault("q_bh", {})[name] = float(q)
    for name, fn in method_getters_gb.items():
        ps = np.array([fn(r) for r in grat_blank_rows], dtype=float)
        qs = np.asarray(jnwb.fdr_correct(ps, method="bh"), dtype=float) if np.all(np.isfinite(ps)) else np.full_like(ps, np.nan)
        for r, q in zip(grat_blank_rows, qs):
            r.setdefault("q_bh", {})[name] = float(q)

    peak_ch = int(np.argmax([r["mi"] for r in cont_rows]))
    payload = {
        "schema": "jnwb.p8_3.dandi_pac_check.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "elapsed_s": round(time.time() - t0, 2),
        "dataset": {
            "path": "examples/data/dandi000253_excerpt.nwb",
            "sha256": excerpt_sha,
            "area": "VISpm",
            "n_sessions": 1,
            "n_contacts": n_ch,
            "n_samples": n_samp,
            "fs_hz": fs,
            "duration_s": float(n_samp / fs),
            "n_grating_trials": int(is_grating.sum()),
            "n_blank_trials": int(is_blank.sum()),
            "note": "Single-session descriptive recorded-data illustration (no population generalization or histology).",
        },
        "parameters": {
            "phase_band_hz": list(PHASE_BAND),
            "amp_band_hz": list(AMP_BAND),
            "n_bins": N_BINS,
            "filter_order": FILTER_ORDER,
            "n_surrogates": N_SURROGATES,
            "surrogate_method": "time_shift",
            "edge_trim_s": EDGE_TRIM_S,
            "edge_trim_samples": edge_trim,
            "rng_seed": RNG_SEED,
            "trial_window_s": WIN_S,
            "trial_window_samples": n_win,
            "mi_floor": MI_FLOOR,
            "trial_filtering": "continuous-trace bandpass_filter (order=4, zero_phase=True) + Hilbert before epoch slicing",
        },
        "continuous_summary": {
            "n_sig_bh_005": int(sum(r["sig_bh_005"] for r in cont_rows)),
            "n_sig_p_005": int(sum(r["p_value"] < 0.05 for r in cont_rows)),
            "mi_min": float(min(r["mi"] for r in cont_rows)),
            "mi_median": float(np.median([r["mi"] for r in cont_rows])),
            "mi_max": float(max(r["mi"] for r in cont_rows)),
            "peak_ch_idx": peak_ch,
            "peak_electrode_id": elec_ids[peak_ch],
            "peak_location": locations[peak_ch],
            "peak_mi": float(cont_rows[peak_ch]["mi"]),
            "peak_z": float(cont_rows[peak_ch]["z_score"]),
            "peak_p": float(cont_rows[peak_ch]["p_value"]),
            "peak_q_bh": float(cont_rows[peak_ch]["q_bh"]),
        },
        "continuous_contacts": cont_rows,
        "trial_evoked_vs_baseline_summary": eb_summary,
        "trial_evoked_vs_baseline_contacts": evok_base_rows,
        "trial_grating_vs_blank_summary": gb_summary,
        "trial_grating_vs_blank_contacts": grat_blank_rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']:.2f} s")
    print("Continuous:", json.dumps(payload["continuous_summary"]))
    print("Evoked vs baseline (100 grating):", json.dumps(eb_summary))
    print("Grating vs blank (100 vs 25):", json.dumps(gb_summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
