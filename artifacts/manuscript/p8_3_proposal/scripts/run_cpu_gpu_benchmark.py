#!/usr/bin/env python3
"""Reproducible CPU vs CUDA numerical-parity, transfer, memory, and runtime benchmark for jnwb p8.3/p8.4.

Benchmarks all 10 CUDA_CAPABLE public exports declared in tests/test_execution_switch.py
on representative electrophysiological array sizes using fixed RNG seeds on exact jnwb v0.3.6.

Writes results to artifacts/manuscript/p8_3_proposal/results/cpu_gpu_benchmark_v036.json.
"""
from __future__ import annotations

import json
import os
import platform
import sys
import time
import tracemalloc
import warnings
from dataclasses import fields, is_dataclass
from pathlib import Path

# Import torch before cupy.linalg to avoid shared-library initialization conflicts.
try:
    import torch
except Exception:
    torch = None

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
elif str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import jnwb
import jnwb._backend as backend
from jnwb.trajectory import compute_population_trajectory

try:
    import cupy
except Exception:
    cupy = None


OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/cpu_gpu_benchmark_v036.json"


def _arrays(obj, prefix: str = "") -> dict[str, np.ndarray]:
    if is_dataclass(obj):
        obj = {
            f.name: getattr(obj, f.name)
            for f in fields(obj)
            if prefix or f.name not in ("execution", "parameters")
        }
    elif hasattr(obj, "execution") and hasattr(obj, "to_dict"):
        obj = {k: v for k, v in obj.to_dict().items() if k not in ("execution", "parameters")}
    out: dict[str, np.ndarray] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_arrays(v, f"{prefix}.{k}"))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out.update(_arrays(v, f"{prefix}[{i}]"))
    elif isinstance(obj, (np.ndarray, float, int, np.number)) and not isinstance(obj, (bool, np.bool_)):
        arr = np.asarray(obj)
        if arr.dtype.kind in "fciu":
            out[prefix or "."] = arr
    return out


def _diffs(ref, got) -> tuple[float, float]:
    a, b = _arrays(ref), _arrays(got)
    if a.keys() != b.keys():
        raise RuntimeError(f"Key mismatch: {sorted(a)} vs {sorted(b)}")
    max_abs = 0.0
    max_rel = 0.0
    for key in a:
        if a[key].shape != b[key].shape:
            raise RuntimeError(f"Shape mismatch on {key}: {a[key].shape} vs {b[key].shape}")
        fa = np.isfinite(a[key])
        fb = np.isfinite(b[key])
        if not np.array_equal(fa, fb):
            raise RuntimeError(f"Finiteness mismatch on {key}")
        if fa.any():
            dtype = np.complex128 if (np.iscomplexobj(a[key]) or np.iscomplexobj(b[key])) else np.float64
            av = a[key][fa].astype(dtype, copy=False)
            bv = b[key][fa].astype(dtype, copy=False)
            d = float(np.max(np.abs(av - bv)))
            scale = float(np.max(np.abs(av))) or 1.0
            max_abs = max(max_abs, d)
            max_rel = max(max_rel, d / scale)
    return max_abs, max_rel


def _record_device(name: str, res) -> str:
    if name == "complex_tfr":
        return str(res.device)
    if name == "granger":
        return str(res.params["device_used"])
    return str(res["device_used"])


def _sync_cuda() -> None:
    if cupy is not None and backend.cupy_available():
        cupy.cuda.Device().synchronize()
    if torch is not None and torch.cuda.is_available():
        torch.cuda.synchronize()


def _measure_transfers(fn, expected_lib: str) -> dict[str, object]:
    """Count hookable explicit H2D and D2H array transfers during one instrumented CUDA call."""
    counts: dict[str, object] = {"h2d": 0, "d2h": 0, "note": ""}
    if expected_lib == "cupy" and cupy is not None:
        orig_asarray = cupy.asarray
        orig_array = cupy.array
        orig_asnumpy = cupy.asnumpy

        def wrapped_asarray(a, *args, **kwargs):
            if not isinstance(a, cupy.ndarray):
                counts["h2d"] = int(counts["h2d"]) + 1
            return orig_asarray(a, *args, **kwargs)

        def wrapped_array(obj, *args, **kwargs):
            if not isinstance(obj, cupy.ndarray):
                counts["h2d"] = int(counts["h2d"]) + 1
            return orig_array(obj, *args, **kwargs)

        def wrapped_asnumpy(a, *args, **kwargs):
            if isinstance(a, cupy.ndarray):
                counts["d2h"] = int(counts["d2h"]) + 1
            return orig_asnumpy(a, *args, **kwargs)

        cupy.asarray = wrapped_asarray
        cupy.array = wrapped_array
        cupy.asnumpy = wrapped_asnumpy
        counts["note"] = "cp.array/cp.asarray & cp.asnumpy only; C-level ndarray.get() is unhookable"
        try:
            fn("cuda")
            _sync_cuda()
        finally:
            cupy.asarray = orig_asarray
            cupy.array = orig_array
            cupy.asnumpy = orig_asnumpy
    elif expected_lib == "torch" and torch is not None:
        orig_as_tensor = torch.as_tensor
        orig_from_numpy = torch.from_numpy
        orig_tensor = torch.tensor
        orig_to = torch.Tensor.to
        orig_cpu = torch.Tensor.cpu
        orig_numpy = torch.Tensor.numpy

        def wrapped_as_tensor(data, *args, **kwargs):
            dev = kwargs.get("device")
            if dev is not None and "cuda" in str(dev) and not (isinstance(data, torch.Tensor) and data.is_cuda):
                counts["h2d"] = int(counts["h2d"]) + 1
            return orig_as_tensor(data, *args, **kwargs)

        def wrapped_from_numpy(ndarray):
            return orig_from_numpy(ndarray)

        def wrapped_tensor(data, *args, **kwargs):
            dev = kwargs.get("device")
            if dev is not None and "cuda" in str(dev) and not (isinstance(data, torch.Tensor) and data.is_cuda):
                counts["h2d"] = int(counts["h2d"]) + 1
            return orig_tensor(data, *args, **kwargs)

        def wrapped_to(self, *args, **kwargs):
            target = args[0] if args else kwargs.get("device")
            if target is not None:
                s = str(target)
                if "cuda" in s and not self.is_cuda:
                    counts["h2d"] = int(counts["h2d"]) + 1
                elif "cpu" in s and self.is_cuda:
                    counts["d2h"] = int(counts["d2h"]) + 1
            return orig_to(self, *args, **kwargs)

        def wrapped_cpu(self, *args, **kwargs):
            if self.is_cuda:
                counts["d2h"] = int(counts["d2h"]) + 1
            return orig_cpu(self, *args, **kwargs)

        def wrapped_numpy(self, *args, **kwargs):
            if self.is_cuda:
                counts["d2h"] = int(counts["d2h"]) + 1
            return orig_numpy(self, *args, **kwargs)

        torch.as_tensor = wrapped_as_tensor
        torch.from_numpy = wrapped_from_numpy
        torch.tensor = wrapped_tensor
        torch.Tensor.to = wrapped_to
        torch.Tensor.cpu = wrapped_cpu
        torch.Tensor.numpy = wrapped_numpy
        counts["note"] = "torch.as_tensor/tensor/to/cpu/numpy"
        try:
            fn("cuda")
            _sync_cuda()
        finally:
            torch.as_tensor = orig_as_tensor
            torch.from_numpy = orig_from_numpy
            torch.tensor = orig_tensor
            torch.Tensor.to = orig_to
            torch.Tensor.cpu = orig_cpu
            torch.Tensor.numpy = orig_numpy
    return counts


def _measure_peak_memory(fn, device: str, expected_lib: str) -> tuple[float, float]:
    """Return (peak_cpu_mib, peak_gpu_vram_mib) for a single call."""
    tracemalloc.start()
    gpu_peak_bytes = 0
    if device == "cuda":
        _sync_cuda()
        if expected_lib == "cupy" and cupy is not None:
            pool = cupy.get_default_memory_pool()
            pool.free_all_blocks()
            base_used = pool.used_bytes()
        elif expected_lib == "torch" and torch is not None:
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            base_used = torch.cuda.memory_allocated()
        else:
            base_used = 0
    try:
        fn(device)
        if device == "cuda":
            _sync_cuda()
            if expected_lib == "cupy" and cupy is not None:
                pool = cupy.get_default_memory_pool()
                gpu_peak_bytes = max(0, pool.total_bytes() - 0)
                if gpu_peak_bytes == 0:
                    gpu_peak_bytes = max(0, pool.used_bytes() - base_used)
            elif expected_lib == "torch" and torch is not None:
                gpu_peak_bytes = max(0, torch.cuda.max_memory_allocated() - base_used)
        _, cpu_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return cpu_peak / (1024.0 * 1024.0), gpu_peak_bytes / (1024.0 * 1024.0)


def _bench_call(name: str, fn, device: str, n_warmup: int = 1, n_repeat: int = 5):
    caught_warnings: list[str] = []
    # Warmup
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        last = fn(device)
        if device == "cuda":
            _sync_cuda()
        caught_warnings.extend(
            str(item.message) for item in w if issubclass(item.category, RuntimeWarning)
        )
    times_ms: list[float] = []
    for _ in range(n_repeat):
        if device == "cuda":
            _sync_cuda()
        t0 = time.perf_counter()
        last = fn(device)
        if device == "cuda":
            _sync_cuda()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    return last, times_ms, caught_warnings


class _BenchSession:
    def __init__(self, n_units: int = 64, n_spikes: int = 1200, seed: int = 20261229):
        r = np.random.default_rng(seed)
        self._df = pd.DataFrame({
            "unit_id": list(range(n_units)),
            "area": ["V1"] * n_units,
            "quality": ["stable"] * n_units,
        })
        self._spikes = {i: np.sort(r.uniform(0.0, 120.0, n_spikes)) for i in range(n_units)}

    def get_units(self, quality=None, area=None):
        return self._df

    def get_spike_times(self, unit_id):
        return self._spikes.get(unit_id, np.array([]))


def main() -> int:
    if jnwb.__version__ != "0.3.6":
        print(f"ERROR: Expected jnwb==0.3.6, got {jnwb.__version__} from {jnwb.__file__}", file=sys.stderr)
        return 2
    if not backend.cupy_available():
        print("ERROR: CuPy CUDA is not available in this interpreter.", file=sys.stderr)
        return 2
    if torch is None or not torch.cuda.is_available():
        print("ERROR: PyTorch CUDA is not available in this interpreter.", file=sys.stderr)
        return 2

    rng = np.random.default_rng(20261229)
    fs = 1000.0
    n_sig = 32768
    t = np.arange(n_sig) / fs
    x = np.sin(2 * np.pi * 20 * t) + 0.5 * rng.standard_normal(n_sig)
    y = np.roll(x, 7) + 0.5 * rng.standard_normal(n_sig)

    tfr_arr = rng.standard_normal((16, 8192))
    tfr_freqs = np.geomspace(4.0, 120.0, 32)

    spikes = np.sort(rng.uniform(0.0, 500.0, 50000))
    pop = rng.standard_normal((4000, 128))

    session = _BenchSession(n_units=64, n_spikes=1200, seed=20261229)
    epochs = pd.DataFrame({"start_time": np.arange(2.0, 116.0, 2.0)})

    workloads = [
        (
            "complex_tfr",
            "cupy",
            "16 ch x 8192 samp, 32 freqs (Morlet, f64)",
            lambda d: jnwb.complex_tfr(tfr_arr, fs, tfr_freqs, device=d),
        ),
        (
            "cross_area_coherence",
            "cupy",
            "32768 samp, canonical bands, 20 surrogates",
            lambda d: jnwb.cross_area_coherence(
                x, y, fs=fs, freq_bands="canonical", n_surrogates=20, device=d
            ),
        ),
        (
            "spectral_tilt",
            "cupy",
            "32768 samp (1 kHz)",
            lambda d: jnwb.spectral_tilt(x, fs=fs, device=d),
        ),
        (
            "harmonic_analysis",
            "cupy",
            "32768 samp (1 kHz)",
            lambda d: jnwb.harmonic_analysis(x, fs=fs, device=d),
        ),
        (
            "imaginary_coherency",
            "cupy",
            "32768 samp, nperseg=1024",
            lambda d: jnwb.imaginary_coherency(x, y, fs=fs, nperseg=1024, device=d),
        ),
        (
            "wpli",
            "cupy",
            "32768 samp, nperseg=1024",
            lambda d: jnwb.wpli(x, y, fs=fs, nperseg=1024, device=d),
        ),
        (
            "granger",
            "cupy",
            "4000 samp, VAR order=4, lfp",
            lambda d: jnwb.granger(x[:4000], y[:4000], order=4, signal_class="lfp", device=d),
        ),
        (
            "UnitAnalyzer.autocorrelogram",
            "cupy",
            "50000 spikes over 500 s",
            lambda d: jnwb.UnitAnalyzer.autocorrelogram(spikes, device=d),
        ),
        (
            "PopulationAnalyzer.population_trajectory",
            "cupy",
            "4000 timepoints x 128 units (PCA/SVD)",
            lambda d: jnwb.PopulationAnalyzer.population_trajectory(pop, device=d),
        ),
        (
            "compute_population_trajectory",
            "torch",
            "64 units, 57 epochs, [-1000, 2000] ms",
            lambda d: compute_population_trajectory(
                session, "V1", epochs, time_window_ms=(-1000, 2000), device=d
            ),
        ),
    ]

    device_props = torch.cuda.get_device_properties(0)
    rows = []
    for name, expected_lib, size_desc, fn in workloads:
        print(f"Benchmarking {name} ({expected_lib}) ...", flush=True)
        cpu_res, cpu_ms, cpu_warn = _bench_call(name, fn, "cpu", n_warmup=1, n_repeat=5)
        cuda_res, cuda_ms, cuda_warn = _bench_call(name, fn, "cuda", n_warmup=1, n_repeat=5)
        transfers = _measure_transfers(fn, expected_lib)
        cpu_peak_mib, _ = _measure_peak_memory(fn, "cpu", expected_lib)
        _, gpu_peak_mib = _measure_peak_memory(fn, "cuda", expected_lib)

        cpu_dev = _record_device(name, cpu_res)
        cuda_dev = _record_device(name, cuda_res)
        max_abs, max_rel = _diffs(cpu_res, cuda_res)
        cpu_med = float(np.median(cpu_ms))
        cuda_med = float(np.median(cuda_ms))
        speedup = cpu_med / cuda_med if cuda_med > 0 else float("nan")
        fallback_warn = [m for m in cuda_warn if "fallback" in m.lower() or "GPU computation failed" in m]

        row = {
            "function": name,
            "backend_library": expected_lib,
            "workload": size_desc,
            "cpu_device_used": cpu_dev,
            "cuda_device_used": cuda_dev,
            "cpu_median_ms": round(cpu_med, 4),
            "cpu_iqr_ms": round(float(np.percentile(cpu_ms, 75) - np.percentile(cpu_ms, 25)), 4),
            "cpu_runs_ms": [round(v, 4) for v in cpu_ms],
            "cuda_median_ms": round(cuda_med, 4),
            "cuda_iqr_ms": round(float(np.percentile(cuda_ms, 75) - np.percentile(cuda_ms, 25)), 4),
            "cuda_runs_ms": [round(v, 4) for v in cuda_ms],
            "speedup_cpu_over_cuda": round(speedup, 3),
            "cpu_peak_mib": round(cpu_peak_mib, 3),
            "cuda_peak_vram_mib": round(gpu_peak_mib, 3),
            "h2d_transfers": int(transfers["h2d"]),
            "d2h_transfers": int(transfers["d2h"]),
            "transfer_note": str(transfers["note"]),
            "max_abs_diff": max_abs,
            "max_rel_diff": max_rel,
            "parity_pass_1e9": bool(max_rel <= 1e-9),
            "cuda_runtime_warnings": cuda_warn,
            "fallback_detected": bool(fallback_warn or cuda_dev != "cuda"),
        }
        rows.append(row)
        print(
            f"  cpu={cpu_med:.2f} ms ({cpu_peak_mib:.1f} MiB) | cuda={cuda_med:.2f} ms ({gpu_peak_mib:.1f} MiB) "
            f"| {speedup:.2f}x | H2D/D2H={transfers['h2d']}/{transfers['d2h']} "
            f"| max_rel={max_rel:.2e} | dev={cuda_dev} | fallback={row['fallback_detected']}",
            flush=True,
        )

    payload = {
        "schema": "jnwb.p8_3.cpu_gpu_benchmark.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seed": 20261229,
        "n_warmup": 1,
        "n_repeat": 5,
        "tolerance_rtol": 1e-9,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "jnwb_version": jnwb.__version__,
            "numpy": np.__version__,
            "scipy": __import__("scipy").__version__,
            "cupy": cupy.__version__ if cupy is not None else None,
            "torch": torch.__version__ if torch is not None else None,
            "gpu_name": device_props.name,
            "gpu_total_vram_gb": round(device_props.total_memory / (1024**3), 2),
            "cuda_version": torch.version.cuda,
            "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
            "omp_num_threads": os.environ.get("OMP_NUM_THREADS"),
            "mkl_num_threads": os.environ.get("MKL_NUM_THREADS"),
        },
        "summary": {
            "n_functions": len(rows),
            "n_cuda_executed": sum(1 for r in rows if not r["fallback_detected"]),
            "n_parity_pass_1e9": sum(1 for r in rows if r["parity_pass_1e9"]),
            "worst_max_rel_diff": max(r["max_rel_diff"] for r in rows),
            "worst_max_abs_diff": max(r["max_abs_diff"] for r in rows),
            "note_metal": "Metal (JAX float32) path is implemented for complex_tfr only and remains unverified on Apple Silicon hardware.",
        },
        "rows": rows,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
