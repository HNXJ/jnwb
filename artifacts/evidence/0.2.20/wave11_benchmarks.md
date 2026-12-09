# Wave 11 Benchmarks (`F1`, `F4`, `F12`, `F17`, `F18`)

Measured single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`).

| Benchmark | Baseline | Wave 11 | Ratio / Reduction |
|---|---|---|---|
| `SpikeTrainsCSR.bin_counts` (50u x 40t x 50b, `uint16`) vs `bin_spikes` loop (`float64`) | 15.63 ms (781.2 KiB) | 7.51 ms (195.3 KiB) | 2.08x faster, 4.0x smaller |
| `open_hdf5_array` `np.memmap` slice vs `h5py.Dataset` slice (`16 x 49k`) | 2.85 ms | 1.82 ms | 1.57x |
| `nwb_fingerprint(exclude_groups=('acquisition',))` vs full hash (`25.6 MB` LFP) | 101.57 ms | 25.69 ms | 3.95x faster |
| `compute_tfr(raw, streaming=True, out_path=...)` traced peak RAM (`8 x 20 x 12k`) | 70.02 MiB | 20.73 MiB | 70.4% lower |
| `_stream_epochs_tfr` direct vs per-epoch `epochs[i].get_data()` (`20` epochs) | 125.85 ms | 129.77 ms | 0.97x faster |
