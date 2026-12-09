#!/usr/bin/env python3
"""Reproducible Wave 11 before/after benchmarks under OMP_NUM_THREADS=1."""
from __future__ import annotations

import datetime
import os
import tempfile
import time
import tracemalloc
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import h5py
import mne
import numpy as np
import pynwb
from pynwb.ecephys import ElectricalSeries

import jnwb
from jnwb import SpikeTrainsCSR, open_hdf5_array


def _bench(fn, repeats: int = 5) -> float:
    fn()
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    return float(np.median(times))


def main() -> None:
    rng = np.random.default_rng(20261209)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 1. SpikeTrainsCSR.bin_counts (50 units x 40 trials x 50 bins, uint16) vs bin_spikes loop (float64)
        trains = [rng.uniform(0.0, 20.0, size=600) for _ in range(50)]
        onsets = np.linspace(1.0, 18.0, 40)
        csr = SpikeTrainsCSR.from_trains(trains)

        def _csr_bin():
            return csr.bin_counts(onsets, (-0.2, 0.3), bin_ms=10.0, dtype=np.uint16)

        def _loop_bin():
            return np.stack(
                [jnwb.bin_spikes(t, (-0.2, 0.3), bin_ms=10.0, trial_starts=onsets) for t in trains],
                axis=0,
            )

        t_csr_ms = _bench(_csr_bin)
        t_loop_ms = _bench(_loop_bin)
        arr_csr = _csr_bin()
        arr_loop = _loop_bin()
        np.testing.assert_array_equal(arr_csr, arr_loop.astype(np.uint16))

        # 2. open_hdf5_array np.memmap vs h5py slice reads
        h5_path = tmp / "contig.h5"
        data_big = rng.standard_normal((16, 200_000))
        with h5py.File(h5_path, "w") as f:
            f.create_dataset("lfp", data=data_big)

        def _read_mmap():
            with open_hdf5_array(h5_path, "lfp", mmap=True) as v:
                assert v.is_memmap is True
                return float(np.asarray(v.array[:, 1000:50000]).mean())

        def _read_h5():
            with h5py.File(h5_path, "r") as f:
                return float(np.asarray(f["lfp"][:, 1000:50000]).mean())

        t_mmap_ms = _bench(_read_mmap, repeats=10)
        t_h5_ms = _bench(_read_h5, repeats=10)

        # 3. nwb_fingerprint(exclude_groups=('acquisition',)) vs full nwb_fingerprint
        nwb_fp_path = tmp / "fp.nwb"
        nwb = pynwb.NWBFile(
            session_description="bench",
            identifier="bench-1",
            session_start_time=datetime.datetime(2026, 5, 4, tzinfo=datetime.timezone.utc),
        )
        dev = nwb.create_device(name="p")
        grp = nwb.create_electrode_group(name="g", description="d", location="V1", device=dev)
        for ch in range(16):
            nwb.add_electrode(x=0.0, y=0.0, z=float(ch) * 100.0, imp=1.0, location="V1", filtering="none", group=grp)
        reg = nwb.create_electrode_table_region(list(range(16)), "all")
        nwb.add_acquisition(ElectricalSeries(name="lfp", data=data_big.T, electrodes=reg, rate=1000.0))
        for _ in range(20):
            nwb.add_unit(spike_times=np.sort(rng.uniform(0.0, 20.0, size=200)))
        with pynwb.NWBHDF5IO(str(nwb_fp_path), "w") as io:
            io.write(nwb)

        t_fp_full_ms = _bench(lambda: jnwb.nwb_fingerprint(nwb_fp_path))
        t_fp_excl_ms = _bench(lambda: jnwb.nwb_fingerprint(nwb_fp_path, exclude_groups=("acquisition",)))

        # 4. compute_tfr(raw, streaming=True, out_path=...) peak traced memory vs in-memory
        info = mne.create_info([f"ch{i}" for i in range(8)], sfreq=500.0, ch_types="seeg")
        raw = mne.io.RawArray(rng.normal(scale=1e-4, size=(8, 12_000)), info, verbose=False)
        freqs = np.linspace(5.0, 60.0, 20)
        tfr_h5 = tmp / "tfr_stream.h5"

        tracemalloc.start()
        res_mem = jnwb.mne.compute_tfr(raw, freqs, n_cycles=5.0)
        _, peak_mem_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        tracemalloc.start()
        jnwb.mne.compute_tfr(raw, freqs, n_cycles=5.0, streaming=True, chunk_samples=2000, out_path=tfr_h5)
        _, peak_stream_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        # 5. _stream_epochs_tfr (direct) vs legacy per-epoch Epochs slicing
        ev = np.column_stack([np.arange(500, 10500, 500), np.zeros(20, dtype=int), np.ones(20, dtype=int)])
        epochs = jnwb.mne.epoch(raw, ev, tmin_s=-0.1, tmax_s=0.3, preload=True)
        t_ep_direct_ms = _bench(lambda: jnwb.mne.compute_tfr(epochs, freqs, n_cycles=5.0, streaming=True), repeats=3)

        def _legacy_ep():
            from jnwb.tfr import complex_tfr as _core_tfr
            from jnwb.tfr_accumulator import TFRAccumulator
            acc = TFRAccumulator((8, freqs.size, len(epochs.times)))
            for i in range(len(epochs)):
                arr = np.asarray(epochs[i].get_data(), dtype=np.float64)[0]
                r = _core_tfr(arr, fs=500.0, freqs_hz=freqs, n_cycles=5.0)
                acc.add_trial(r.z, valid=r.coi_mask)
            return acc

        t_ep_legacy_ms = _bench(_legacy_ep, repeats=3)

        lines = [
            "# Wave 11 Benchmarks (`F1`, `F4`, `F12`, `F17`, `F18`)",
            "",
            "Measured single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`).",
            "",
            "| Benchmark | Baseline | Wave 11 | Ratio / Reduction |",
            "|---|---|---|---|",
            f"| `SpikeTrainsCSR.bin_counts` (50u x 40t x 50b, `uint16`) vs `bin_spikes` loop (`float64`) | {t_loop_ms:.2f} ms ({arr_loop.nbytes / 1024:.1f} KiB) | {t_csr_ms:.2f} ms ({arr_csr.nbytes / 1024:.1f} KiB) | {t_loop_ms / max(t_csr_ms, 1e-6):.2f}x faster, {arr_loop.nbytes / arr_csr.nbytes:.1f}x smaller |",
            f"| `open_hdf5_array` `np.memmap` slice vs `h5py.Dataset` slice (`16 x 49k`) | {t_h5_ms:.2f} ms | {t_mmap_ms:.2f} ms | {t_h5_ms / max(t_mmap_ms, 1e-6):.2f}x |",
            f"| `nwb_fingerprint(exclude_groups=('acquisition',))` vs full hash (`25.6 MB` LFP) | {t_fp_full_ms:.2f} ms | {t_fp_excl_ms:.2f} ms | {t_fp_full_ms / max(t_fp_excl_ms, 1e-6):.2f}x faster |",
            f"| `compute_tfr(raw, streaming=True, out_path=...)` traced peak RAM (`8 x 20 x 12k`) | {peak_mem_bytes / (1024 * 1024):.2f} MiB | {peak_stream_bytes / (1024 * 1024):.2f} MiB | {100.0 * (1.0 - peak_stream_bytes / max(peak_mem_bytes, 1)):.1f}% lower |",
            f"| `_stream_epochs_tfr` direct vs per-epoch `epochs[i].get_data()` (`20` epochs) | {t_ep_legacy_ms:.2f} ms | {t_ep_direct_ms:.2f} ms | {t_ep_legacy_ms / max(t_ep_direct_ms, 1e-6):.2f}x faster |",
        ]
        out_md = Path(__file__).with_name("wave11_benchmarks.md")
        out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(out_md.read_text(encoding="utf-8"))
        assert res_mem.z.shape == (8, 20, 12_000)


if __name__ == "__main__":
    main()
