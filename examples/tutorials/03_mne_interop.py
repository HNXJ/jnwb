"""Tutorial 3: MNE-Python interoperability -- inspect, convert to/from NWB, analyze, and check refusals.

Run: python examples/tutorials/03_mne_interop.py

Builds a deterministic synthetic MNE `RawArray` with non-zero `first_samp`, inspects metadata
without preloading, writes NWB via `jnwb.mne.to_nwb`, reloads lazily via `jnwb.mne.from_nwb`,
runs direct `jnwb.mne` wrappers (`compute_psd`, `compute_tfr`, `detect_artifacts`), and checks
refusals for unapplied SSP projectors and non-volt channels.
"""
from __future__ import annotations

import datetime
import pathlib
import tempfile

import mne
import numpy as np

import jnwb


def build_synthetic_raw(seed: int = 0) -> mne.io.BaseRaw:
    """Create a 4-channel SEEG RawArray with a 10 Hz rhythm and non-zero first_samp."""
    fs_hz = 500.0
    n_samples = 2_000
    t = np.arange(n_samples) / fs_hz
    rng = np.random.default_rng(seed)
    data = 1e-4 * (
        np.sin(2.0 * np.pi * 10.0 * t)[None, :]
        + 0.25 * rng.normal(size=(4, n_samples))
    )
    info = mne.create_info(
        ch_names=["seeg0", "seeg1", "seeg2", "seeg3"],
        sfreq=fs_hz,
        ch_types="seeg",
    )
    info.set_meas_date(datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc))
    return mne.io.RawArray(data, info, first_samp=250, verbose=False)


def main() -> None:
    raw = build_synthetic_raw(seed=0)
    insp = jnwb.mne.inspect(raw)
    print(f"Inspected MNE Raw: sfreq={insp.sfreq_hz} Hz, first_samp={insp.first_samp}, channels={insp.ch_names}")

    channels = [{"name": ch, "location": "V1"} for ch in raw.ch_names]
    with tempfile.TemporaryDirectory() as tmpdir:
        nwb_path = pathlib.Path(tmpdir) / "mne_tutorial.nwb"
        report = jnwb.mne.to_nwb(
            raw,
            dst=nwb_path,
            channels=channels,
            session_description="synthetic MNE interoperability tutorial",
            identifier="tutorial-03-mne",
        )
        assert report.ok, f"to_nwb failed: {report}"

        reloaded = jnwb.mne.from_nwb(nwb_path, name="raw", kind="raw", preload=False)
        assert reloaded.first_samp == raw.first_samp
        assert np.allclose(reloaded.get_data(), raw.get_data())
        print(f"Round-trip parity verified: first_samp={reloaded.first_samp}, preload={reloaded.preload}")

    freqs, psd = jnwb.mne.compute_psd(raw, estimator="welch", unit="V")
    tfr = jnwb.mne.compute_tfr(raw, freqs=np.array([10.0, 20.0, 30.0]), n_cycles=5.0, unit="V")
    artifacts = jnwb.mne.detect_artifacts(raw, scope="channels")
    print(f"PSD shape={psd.shape}, TFR shape={tfr.shape}, bad_channels={artifacts}")

    # Refusal 1: unapplied SSP projector
    raw_proj = raw.copy()
    proj = mne.Projection(
        kind=mne.io.constants.FIFF.FIFFV_PROJ_ITEM_EEG_AVREF,
        active=False,
        desc="synthetic_ssp",
        data={
            "col_names": list(raw_proj.ch_names),
            "row_names": None,
            "data": np.full((1, len(raw_proj.ch_names)), 1.0 / len(raw_proj.ch_names)),
            "ncol": len(raw_proj.ch_names),
            "nrow": 1,
        },
    )
    raw_proj.add_proj(proj)
    try:
        jnwb.mne.get_data(raw_proj)
    except ValueError as exc:
        print(f"Refused unapplied SSP projector: {exc}")

    # Refusal 2: non-volt channel (stim)
    stim_info = mne.create_info(ch_names=["stim0"], sfreq=500.0, ch_types="stim")
    stim_raw = mne.io.RawArray(np.zeros((1, 500)), stim_info, verbose=False)
    try:
        jnwb.mne.get_data(stim_raw)
    except jnwb.UndeclaredUnitError as exc:
        print(f"Refused non-volt channel: {exc}")


if __name__ == "__main__":
    main()
