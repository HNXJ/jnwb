"""Integrated workflow: array -> NWB -> QC masking -> PAC comodulogram -> connectivity.

Demonstrates a complete signal-agnostic pipeline without external datasets:
1. Ingest synthetic multi-channel arrays into a verified NWB 2.0 file (`jnwb.devour.from_arrays`).
2. Screen bad channels and mask transient artifacts (`assess_channel_quality`, `detect_artifacts`).
3. Compute a 2-D comodulogram with automatic AM sideband sizing (`amp_bw_hz=None`).
4. Match trials across power-confounded conditions (`stratify_trials_by_power`).
5. Confirm directed coupling with time-reversed Granger (`granger_time_reversed`).
6. Record reproducible execution provenance (`ExecutionRecord`).
"""
from __future__ import annotations

import datetime
import tempfile
from pathlib import Path

import numpy as np

import jnwb


def main() -> None:
    rng = np.random.default_rng(42)
    fs = 500.0
    n_ch, n_trials, n_times = 4, 20, 1000
    t = np.arange(n_times) / fs

    # 1. Synthetic continuous array with one noisy bad channel (ch 3) and planted theta->gamma PAC
    phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.03 * rng.normal(size=n_times))
    pac_sig = (1.0 + 0.75 * np.cos(phi)) * np.sin(2.0 * np.pi * 65.0 * t) + 1.2 * np.cos(phi)
    raw = np.zeros((n_ch, n_trials * n_times), dtype=np.float64)
    for c in range(3):
        raw[c] = np.tile(pac_sig, n_trials) + 0.25 * rng.normal(size=n_trials * n_times)
    raw[3] = 25.0 * rng.normal(size=n_trials * n_times)  # bad channel

    with tempfile.TemporaryDirectory(prefix="jnwb_tut06_") as td:
        nwb_path = Path(td) / "demo.nwb"
        channels = [{"name": f"ch{i}", "location": "ctx", "x": 0.0, "y": 0.0, "z": float(i * 100)} for i in range(n_ch)]  # coordinates in um
        rep = jnwb.devour.from_arrays(
            raw,  # synthetic microvolt-scale trace; devour converts to Volts on write
            fs_hz=fs,
            unit="uV",
            channels=channels,
            session_description="Synthetic integrated tutorial 06",
            identifier="tut06-demo",
            session_start_time=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            dst=nwb_path,
            layout="channel_by_time",
            overwrite=True,
            verify=True,
        )
        assert rep.ok

        # 2. Validate NWB file and run six-criterion channel QC
        vrep = jnwb.validate_nwb(nwb_path, layers=("read", "pynwb_schema", "integrity"))
        assert vrep.ok
        qc = jnwb.assess_channel_quality(raw, fs=fs)
        good_idx = np.where(qc.usable_mask)[0]
        assert good_idx.size >= 2

        # 3. Mask transient artifacts on a good channel and drop non-finite trials before PAC
        epochs_a = raw[good_idx[0]].reshape(n_trials, n_times)
        # Condition B has overlapping log-power distribution (moderate shift + trial variability)
        scale_b = rng.lognormal(mean=0.15, sigma=0.35, size=(n_trials, 1))
        epochs_b = scale_b * epochs_a + 0.25 * rng.normal(size=(n_trials, n_times))
        repaired_a, _, rep_report = jnwb.repair_lfp_trials(epochs_a[:, None, :], action="mask")
        assert repaired_a.shape == (n_trials, 1, n_times) and rep_report is not None
        keep_a = np.all(np.isfinite(repaired_a[:, 0, :]), axis=1)
        clean_a = repaired_a[keep_a, 0, :]
        assert clean_a.shape[0] >= 5

        # 4. Comodulogram with automatic sideband bandwidth (amp_bw_hz=None) on a finite trial
        com = jnwb.comodulogram(
            clean_a[0], fs=fs, phase_freqs_hz=[4.0, 7.0, 12.0], amp_freqs_hz=[40.0, 65.0, 100.0],
            amp_bw_hz=None, n_surrogates=0,
        )
        assert com["diagnostics"]["bandwidth_sufficient"] is True

        # 5. Power-stratified trial matching across conditions (euclidean 0.50 for unpaired MW / OLS)
        strat = jnwb.stratify_trials_by_power(
            clean_a, epochs_b, fs=fs, bands_hz={"theta": (5.0, 9.0), "gamma": (50.0, 80.0)},
            max_z_distance=0.50, metric="euclidean",
        )
        assert strat["n_matched"] > 0

        # 6. Directed lag coupling with time-reversed Granger control
        x = rng.normal(size=(20, 400))
        y = np.zeros_like(x)
        for k in range(20):
            e = rng.normal(size=400)
            for ti in range(1, 400):
                y[k, ti] = 0.55 * x[k, ti - 1] + 0.35 * y[k, ti - 1] + e[ti]
        trg = jnwb.granger_time_reversed(x, y, order=2, n_surrogates=0, signal_class="generic")
        assert trg.diagnostics["sign_flip"] is True

        # 7. Record execution device/worker provenance
        rec = jnwb.ExecutionRecord(device="cpu", n_jobs=1)
        print(
            f"OK n_good={good_idx.size} bw_ok={com['diagnostics']['bandwidth_sufficient']} "
            f"n_matched={strat['n_matched']} sign_flip={trg.diagnostics['sign_flip']} "
            f"device={rec.device} n_jobs={rec.n_jobs}"
        )


if __name__ == "__main__":
    main()
