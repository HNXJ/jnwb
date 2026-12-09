"""Reproducible 0.2.20 before/after performance & parity report generator.

Compares Wave 0 ``baseline_0.2.19.json`` against ``baseline_0.2.20.json`` across B01-B09,
benchmarks Wave 9 targeted CPU/CuPy/JAX workloads with exact dimensions, precision, and cold/warm
execution times, and writes:
- ``artifacts/evidence/0.2.20/performance_report_0.2.20.json``
- ``artifacts/evidence/0.2.20/performance_report_0.2.20.md``

Note: Section 1/2 parity columns state the declared parity contract for CPU workloads and live
measured relative error for GPU (`complex_tfr` CuPy & JAX CUDA) workloads.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = Path(__file__).resolve().parent

WORKLOAD_META: Dict[str, tuple[str, str, str]] = {
    "import jnwb (subproc)": ("1 process", "N/A", "Exact __all__ & signatures"),
    "get_all_units_metadata_200u": ("200 units", "float64/int", "Exact value & dtype"),
    "electrode_inventory_64ch": ("64 channels", "float64/str", "Exact value & dtype"),
    "events_5000rows_codes12": ("5000 rows, 12 codes", "int64/float64", "Exact value & dtype"),
    "acquisition_channel_16ch_60k": ("16 ch x 60,000 samples", "float64", "Exact value & dtype"),
    "from_mne_32ch_120s_preload_false": ("32 ch x 120 s (1 kHz)", "float64", "rtol=1e-12 vs preload=True"),
    "mne_bounded_slice_10s": ("32 ch x 10 s", "float64", "Exact slice"),
    "complex_tfr_32x8000x40_cpu": ("32 ch x 8000 x 40 freqs", "complex128", "rtol=1e-12 vs fftconvolve"),
    "tfr_accumulator_30trials_16x40x2000": ("30 trials x 16 x 40 x 2000", "complex128/float64", "rtol=1e-12"),
    "compute_multitaper_psd_64x8192": ("64 ch x 8192 samples", "float64", "rtol=1e-12"),
    "cross_area_coherence_20k_200surr": ("20,000 samples, 200 surr", "float64", "rtol=1e-12, exact RNG"),
    "imaginary_coherency_20k": ("20,000 samples", "float64/complex128", "rtol=1e-12 vs SciPy"),
    "aperiodic_fit_256x513_fixed": ("256 spectra x 513 bins", "float64", "rtol=1e-12"),
    "directed_network_granger_6x10x1000": ("6 nodes x 10 tr x 1000", "float64", "rtol=1e-12"),
    "directed_network_psi_6x10x1000": ("6 nodes x 10 tr x 1000", "float64", "rtol=1e-12"),
    "granger_20x1000_200surr": ("20 trials x 1000, 200 surr", "float64", "rtol=1e-12, exact RNG"),
    "transfer_entropy_4000_200surr": ("4000 samples, 200 surr", "float64", "Exact value & RNG"),
    "fit_exponential_onset_10fits": ("10 curves x 200 pts", "float64", "Params rtol=1e-6, RSS<=ref"),
    "jrsa_rsa_200x40_200perm": ("200 x 40, 200 perm", "float64", "Exact value & RNG"),
    "jrsa_dcor_200x40_200perm": ("200 x 40, 200 perm", "float64", "rtol=1e-12, exact RNG"),
    "confirmatory_compare_2k_boot": ("2000 boot resamples", "float64", "rtol=1e-12, exact RNG"),
    "cluster_permutation_20x500_500perm": ("20 trials x 500, 500 perm", "float64", "rtol=1e-12, exact RNG"),
    "vflip2_64x150": ("64 ch x 150 freqs", "float64", "Bit-exact oracle / rtol=1e-12"),
    "zflip_32x4000_50surr": ("32 ch x 4000, 50 surr", "float64", "rtol=1e-12, exact RNG"),
    "xflip_32x4000_200surr": ("32 ch x 4000, 200 surr", "float64", "Exact value & RNG"),
    "curate_and_label_32x20x1000": ("32 ch x 20 ep x 1000", "float64", "rtol=1e-12"),
    "parallel_map_8x50ms_njobs1": ("8 x 50 ms tasks (1 worker)", "float64", "Exact"),
    "parallel_map_8x50ms_njobs4": ("8 x 50 ms tasks (4 workers)", "float64", "Exact"),
}


def _time_fn(fn: Callable[[], Any], *, repeats: int = 3) -> tuple[float, float, Any]:
    t0 = time.perf_counter()
    res = fn()
    cold_ms = (time.perf_counter() - t0) * 1000.0
    warm: List[float] = []
    for _ in range(repeats):
        t1 = time.perf_counter()
        res = fn()
        warm.append((time.perf_counter() - t1) * 1000.0)
    return round(cold_ms, 3), round(statistics.median(warm), 3), res


def _gpu_info() -> str:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            text=True,
        ).strip()
        return out.splitlines()[0] if out else "unknown"
    except Exception:
        return "none"


def _flatten_b01_b09(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    rows: Dict[str, Dict[str, Any]] = {}
    b01 = payload["b01_import"]
    rows["import jnwb (subproc)"] = {
        "group": "B01",
        "cold_ms": b01["fresh_subproc_first_ms"],
        "warm_median_ms": b01["fresh_subproc_warm_median_ms"],
        "alloc_peak_mib": None,
    }
    for grp in ("b02_nwb_io", "b03_mne_io", "b04_tfr", "b05_spectral", "b06_connectivity", "b07_stats_jrsa", "b08_laminar", "b09_parallel"):
        tag = grp.split("_")[0].upper()
        for name, val in payload[grp].items():
            if isinstance(val, dict) and "warm_median_ms" in val:
                rows[name] = {
                    "group": tag,
                    "cold_ms": val["cold_ms"],
                    "warm_median_ms": val["warm_median_ms"],
                    "alloc_peak_mib": val.get("alloc_peak_mib"),
                }
    return rows


def _run_wave9_benchmarks(before_map: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    import numpy as np
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from jnwb._bins import _onset_counts
    from jnwb.artifact_repair import repair_lfp_trials
    from jnwb.connectivity._information import _discrete_mi_from_labels
    from jnwb.connectivity._psi import phase_slope_index
    from jnwb.decoding import nested_cv_linear_svm
    from jnwb.jrsa import jrsa
    from jnwb.laminar._vflip2 import vflip2
    from jnwb.spectral._coupling import imaginary_coherency, partial_coherence
    from jnwb.spiking import phase_locking_index
    from jnwb.tfr import complex_tfr

    rng = np.random.default_rng(0)
    rows: List[Dict[str, Any]] = []

    def _before(name: str) -> float | None:
        entry = before_map.get(name)
        return float(entry["warm_median_ms"]) if isinstance(entry, dict) and "warm_median_ms" in entry else None

    X_dec = rng.normal(size=(80, 32))
    y_dec = np.tile([0, 1], 40)
    c, w, _ = _time_fn(lambda: [nested_cv_linear_svm(X_dec, y_dec, n_splits=5, rng=42) for _ in range(50)], repeats=1)
    rows.append({"name": "nested_cv_linear_svm", "dims": "50 bins x (80 x 32)", "precision": "float64", "before_ms": _before("nested_cv_linear_svm"), "cold_ms": c, "warm_ms": w, "parity": "Exact vs GridSearchCV (rtol=1e-12)"})

    psd = rng.uniform(0.1, 2.0, size=(64, 150))
    freqs = np.arange(1, 151, dtype=float)
    c, w, _ = _time_fn(lambda: vflip2(psd, freqs, contact_spacing_um=100.0))
    rows.append({"name": "vflip2 (random PSD)", "dims": "64 ch x 150 freqs", "precision": "float64", "before_ms": _before("vflip2 (random PSD)"), "cold_ms": c, "warm_ms": w, "parity": "Bit-exact oracle / rtol=1e-12"})

    x_ic = rng.normal(size=40000)
    y_ic = 0.5 * x_ic + 0.5 * rng.normal(size=40000)
    c, w, _ = _time_fn(lambda: imaginary_coherency(x_ic, y_ic, fs=1000.0, freq_range_hz=(4.0, 40.0), signal_class="lfp"))
    rows.append({"name": "imaginary_coherency (40k)", "dims": "40,000 samples", "precision": "float64/complex128", "before_ms": None, "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12 vs SciPy (2-FFT)"})

    x_pc = rng.normal(size=20000)
    z_pc = rng.normal(size=20000)
    y_pc = 0.5 * x_pc + 0.3 * z_pc + 0.2 * rng.normal(size=20000)
    c, w, _ = _time_fn(lambda: partial_coherence(x_pc, y_pc, z_pc, fs=1000.0, freq_bands_hz={"low": (4.0, 20.0)}, n_surrogates=50, rng=1))
    rows.append({"name": "partial_coherence (50 surr)", "dims": "20,000 samples, 50 surr", "precision": "float64/complex128", "before_ms": _before("partial_coherence (50 surr)"), "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12 vs linalg.inv"})

    x_psi = rng.normal(size=(16, 1000))
    y_psi = 0.5 * np.roll(x_psi, 2, axis=1) + 0.5 * rng.normal(size=(16, 1000))
    c, w, _ = _time_fn(lambda: phase_slope_index(x_psi, y_psi, fs=1000.0, n_surrogates=50, seed=1, signal_class="lfp"))
    rows.append({"name": "phase_slope_index (50 surr)", "dims": "16 tr x 1000, 50 surr", "precision": "float64/complex128", "before_ms": _before("phase_slope_index (50 surr)"), "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12, exact RNG"})

    Xj = rng.normal(size=(60, 16))
    Yj = rng.normal(size=(60, 16))
    for m in ("cka", "rv", "hsic"):
        wname = f"jrsa ({m}, 500 perm)"
        c, w, _ = _time_fn(lambda m=m: jrsa(Xj, Yj, metric=m, permutations=500, stats="permutation", null="iid", rng=1, adim=0))
        rows.append({"name": wname, "dims": "60 x 16, 500 perm", "precision": "float64", "before_ms": _before(wname), "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12, exact RNG"})

    segs = rng.normal(size=(30, 16, 2000))
    segs[1, :, 100] += 50.0
    c, w, _ = _time_fn(lambda: repair_lfp_trials(segs, z_thresh=4.0))
    rows.append({"name": "repair_lfp_trials", "dims": "30 tr x 16 ch x 2000", "precision": "float64", "before_ms": None, "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12"})

    st = np.sort(rng.uniform(0.0, 100.0, size=50000))
    onsets = np.linspace(0.5, 98.5, 200)
    edges = np.linspace(-100.0, 400.0, 101)
    c, w, _ = _time_fn(lambda: _onset_counts(st, onsets, -0.1, 0.4, edges, 1000.0, right=False, right_closed=False))
    rows.append({"name": "_onset_counts", "dims": "200 onsets x 100 bins", "precision": "float64", "before_ms": None, "cold_ms": c, "warm_ms": w, "parity": "Bit-exact vs np.histogram"})

    t_lfp = np.linspace(0.0, 600.0, 600000)
    ph_lfp = rng.uniform(-np.pi, np.pi, size=600000)
    sp = np.sort(rng.uniform(0.0, 600.0, size=5000))
    c, w, _ = _time_fn(lambda: phase_locking_index(sp, ph_lfp, t_lfp))
    rows.append({"name": "phase_locking_index", "dims": "600k LFP, 5k spikes", "precision": "float64", "before_ms": None, "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12 vs np.interp"})

    xb = rng.integers(0, 2, size=10000)
    yb = rng.integers(0, 2, size=10000)
    c, w, _ = _time_fn(lambda: _discrete_mi_from_labels(xb, yb))
    rows.append({"name": "_discrete_mi_from_labels", "dims": "10,000 binary labels", "precision": "int64->float64", "before_ms": None, "cold_ms": c, "warm_ms": w, "parity": "rtol=1e-12 vs np.add.at"})

    x_tfr = rng.normal(size=(8, 4000))
    f_tfr = np.linspace(4.0, 80.0, 25)
    c_cpu, w_cpu, cpu_ref = _time_fn(lambda: complex_tfr(x_tfr, fs=1000.0, freqs_hz=f_tfr, device="cpu", dtype=np.complex64))
    rows.append({"name": "complex_tfr (CPU c64)", "dims": "8 ch x 4000 x 25 freqs", "precision": "complex64 (f64 FFT)", "before_ms": None, "cold_ms": c_cpu, "warm_ms": w_cpu, "parity": "rel_err < 1e-5 vs c128"})

    try:
        import cupy  # noqa: F401
        c_cu, w_cu, cu_res = _time_fn(lambda: complex_tfr(x_tfr, fs=1000.0, freqs_hz=f_tfr, device="cuda", dtype=np.complex64))
        rel_cu = float(np.max(np.abs(cpu_ref.z - cu_res.z)) / np.max(np.abs(cpu_ref.z)))
        rows.append({"name": "complex_tfr (CuPy CUDA)", "dims": "8 ch x 4000 x 25 freqs", "precision": "complex64", "before_ms": None, "cold_ms": c_cu, "warm_ms": w_cu, "parity": f"rel_err={rel_cu:.2e} vs CPU"})
    except ImportError:
        pass

    jax_py = Path.home() / ".venvs" / "jax" / "bin" / "python"
    if jax_py.is_file():
        probe_src = (
            "import json, sys, time, statistics, numpy as np\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "import jnwb._backend as _backend\n"
            "from jnwb.tfr import complex_tfr\n"
            "rng = np.random.default_rng(0)\n"
            "x = rng.normal(size=(8, 4000))\n"
            "freqs = np.linspace(4.0, 80.0, 25)\n"
            "cpu = complex_tfr(x, fs=1000.0, freqs_hz=freqs, device='cpu', dtype=np.complex64)\n"
            "if _backend.jax_cuda_available():\n"
            "    _backend.cupy_available = lambda: False\n"
            "    t0 = time.perf_counter()\n"
            "    res = complex_tfr(x, fs=1000.0, freqs_hz=freqs, device='cuda', dtype=np.complex64)\n"
            "    cold = (time.perf_counter() - t0) * 1000.0\n"
            "    ws = []\n"
            "    for _ in range(3):\n"
            "        t1 = time.perf_counter()\n"
            "        res = complex_tfr(x, fs=1000.0, freqs_hz=freqs, device='cuda', dtype=np.complex64)\n"
            "        ws.append((time.perf_counter() - t1) * 1000.0)\n"
            "    rel = float(np.max(np.abs(cpu.z - res.z)) / np.max(np.abs(cpu.z)))\n"
            "    print(json.dumps({'cold': round(cold, 3), 'warm': round(statistics.median(ws), 3), 'rel': rel}))\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "jax_probe.py"
            p.write_text(probe_src, encoding="utf-8")
            env = os.environ.copy()
            env["XLA_PYTHON_CLIENT_PREALLOCATE"] = "false"
            out = subprocess.check_output([str(jax_py), str(p)], env=env, text=True).strip()
            if out:
                jd = json.loads(out.splitlines()[-1])
                rows.append({"name": "complex_tfr (JAX JIT GPU)", "dims": "8 ch x 4000 x 25 freqs", "precision": "complex64 (f32 highest)", "before_ms": None, "cold_ms": jd["cold"], "warm_ms": jd["warm"], "parity": f"rel_err={jd['rel']:.2e} vs CPU"})
    return rows


def build_report() -> Dict[str, Any]:
    b19 = json.loads((OUT_DIR / "baseline_0.2.19.json").read_text(encoding="utf-8"))
    b20 = json.loads((OUT_DIR / "baseline_0.2.20.json").read_text(encoding="utf-8"))
    w9_19 = json.loads((OUT_DIR / "wave9_before_0.2.19.json").read_text(encoding="utf-8"))
    r19 = _flatten_b01_b09(b19)
    r20 = _flatten_b01_b09(b20)
    b_rows: List[Dict[str, Any]] = []
    for name, m20 in r20.items():
        m19 = r19.get(name, {})
        dims, prec, parity = WORKLOAD_META.get(name, ("—", "float64", "rtol=1e-12"))
        w19 = m19.get("warm_median_ms")
        w20 = m20["warm_median_ms"]
        speedup = round(w19 / w20, 2) if (isinstance(w19, (int, float)) and w20 > 0) else None
        b_rows.append({
            "group": m20["group"],
            "name": name,
            "dims": dims,
            "precision": prec,
            "before_cold_ms": m19.get("cold_ms"),
            "before_warm_ms": w19,
            "after_cold_ms": m20["cold_ms"],
            "after_warm_ms": w20,
            "speedup": speedup,
            "before_alloc_mib": m19.get("alloc_peak_mib"),
            "after_alloc_mib": m20.get("alloc_peak_mib"),
            "parity": parity,
        })
    try:
        load_avg: List[float] | None = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        load_avg = None
    thread_env = {
        k: os.environ.get(k, "unset")
        for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "JNWB_NUM_THREADS")
    }
    try:
        live_sha = subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"], text=True
        ).strip()
    except Exception:
        live_sha = "unknown"
    return {
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline_0_2_20_timestamp_utc": b20.get("timestamp_utc"),
        "before_commit": b19["commit"],
        "after_commit": b20["commit"],
        "live_wave9_commit": live_sha,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "host_load_avg_1m_5m_15m": load_avg,
        "gpu": _gpu_info(),
        "blas_threads": thread_env,
        "wave9_before_commit": w9_19["commit"],
        "b01_b09": b_rows,
        "wave9_workloads": _run_wave9_benchmarks(w9_19["workloads"]),
        "suite_wall_clock": {
            "before_0_2_19_s": 442.44,
            "before_0_2_19_commit": b19["b09_parallel"]["recorded_0_2_19_suite_commit"],
            "wave3d_idle_s": 266.97,
            "wave3d_idle_commit": "0084957e",
            "wave9_idle_s": 290.75,
            "wave9_idle_commit": "8225d742",
            "wave9_rebased_s": 474.04,
            "wave9_rebased_commit": "7bb25189",
        },
    }


def render_markdown(rep: Dict[str, Any]) -> str:
    load_avg = rep.get("host_load_avg_1m_5m_15m")
    load_str = " / ".join(f"{x:.2f}" for x in load_avg) if load_avg else "unavailable"
    cpu_count = rep.get("cpu_count") or 1
    b20_ts = rep.get("baseline_0_2_20_timestamp_utc") or "unknown"
    lines = [
        "# jnwb 0.2.20 Consolidated Before/After Performance & Parity Report",
        "",
        f"- **Baseline (`0.2.19`):** `{rep['before_commit'][:8]}` | **B01–B09 Receipt (`0.2.20`):** `{rep['after_commit'][:8]}` | **Live Wave 9 SHA:** `{rep['live_wave9_commit']}`",
        f"- **Hardware:** `{rep['cpu_count']}` CPUs (`{rep['platform']}`), GPU `{rep['gpu']}`, `Python {rep['python']}`, `Threads: {rep['blas_threads']}`",
        f"- **Generated (UTC):** `{rep['generated_utc']}` | **B01–B09 Receipt (UTC):** `{b20_ts}`",
        f"- **Host Load (1m / 5m / 15m):** `{load_str}`",
    ]
    if load_avg and load_avg[0] > cpu_count:
        lines.append(
            f"- **Contention Note:** Section 1 compares the uncontended `baseline_0.2.19.json` vs `baseline_0.2.20.json` (`{b20_ts}`) receipts, "
            f"whereas Section 2 ran live under recorded host CPU contention (`1m load {load_avg[0]:.2f} > {cpu_count}` CPUs); "
            "for uncontended Wave 9 reference timings on this same host, see `artifacts/evidence/0.2.20/blocks.md` Wave 9 row."
        )
    lines += [
        "- **Reproduce:** `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python artifacts/evidence/0.2.20/generate_performance_report.py --write`",
        "",
        "## 1. Macro Suite B01–B09 (`0.2.19` vs `0.2.20`)",
        "",
        "| Group | Benchmark | Dimensions | Precision | 0.2.19 Cold / Warm (ms) | 0.2.20 Cold / Warm (ms) | Warm Speedup | Alloc (MiB) 19 -> 20 | Parity Contract |",
        "|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for r in rep["b01_b09"]:
        b_str = f"{r['before_cold_ms']:.2f} / {r['before_warm_ms']:.2f}" if r["before_warm_ms"] is not None else "—"
        a_str = f"{r['after_cold_ms']:.2f} / {r['after_warm_ms']:.2f}"
        sp = f"{r['speedup']:.2f}x" if r["speedup"] else "—"
        al = f"{r['before_alloc_mib']} -> {r['after_alloc_mib']}" if r["after_alloc_mib"] is not None else "—"
        lines.append(f"| {r['group']} | `{r['name']}` | {r['dims']} | {r['precision']} | {b_str} | {a_str} | {sp} | {al} | {r['parity']} |")
    b_by_name = {r["name"]: r for r in rep["b01_b09"]}
    imp = b_by_name["import jnwb (subproc)"]
    u200 = b_by_name["get_all_units_metadata_200u"]
    conf = b_by_name["confirmatory_compare_2k_boot"]
    xf = b_by_name["xflip_32x4000_200surr"]
    lines += [
        "",
        "## 1b. Regressions and Allocation Tradeoffs (B01–B09)",
        "",
        f"- `get_all_units_metadata_200u` (cold `{u200['before_cold_ms']:.2f} -> {u200['after_cold_ms']:.2f} ms`, alloc `{u200['before_alloc_mib']} -> {u200['after_alloc_mib']} MiB`): lazy-import deferral moved `pandas`/`pynwb` first-import cost out of `import jnwb` (`B01` `{imp['speedup']:.2f}x` faster) into the first NWB table call (`cold` only; `warm` is `{u200['speedup']:.2f}x` faster).",
        f"- `confirmatory_compare_2k_boot` (alloc `{conf['before_alloc_mib']} -> {conf['after_alloc_mib']} MiB`): `_bootstrap_mean_diff_ci` vectorizes chunked bootstrap resamples (`_BOOTSTRAP_BLOCK_ELEMENTS`) rather than Python-looping scalar draws, trading a bounded ~`{conf['after_alloc_mib'] - conf['before_alloc_mib']:.2f}` MiB temporary buffer for `{conf['speedup']:.2f}x` warm speedup.",
        f"- `xflip_32x4000_200surr` (alloc `{xf['before_alloc_mib']} -> {xf['after_alloc_mib']} MiB`): vectorized surrogate correlation batching trades a ~`{xf['after_alloc_mib'] - xf['before_alloc_mib']:.2f}` MiB temporary buffer for `{xf['speedup']:.2f}x` warm speedup under `OMP_NUM_THREADS=1`.",
        "- Small sub-100 ms B02/B03/B06 deltas (`electrode_inventory_64ch`, `from_mne_32ch_120s_preload_false`, `mne_bounded_slice_10s`, `directed_network_psi`): reflect additional metadata/validation checks (`coord_units`, channel-order checks) and run-to-run jitter at sub-20 ms scales.",
        "",
        "## 2. Wave 9 Targeted CPU, CuPy CUDA, and JAX JIT GPU Workloads",
        f"- **Wave 9 `0.2.19` Reference Commit:** `{rep['wave9_before_commit'][:8]}` (measured under identical `OMP_NUM_THREADS=1` pinning)",
        "",
        "| Workload | Dimensions | Precision | Before Warm (ms) | Cold (ms) | Warm Median (ms) | Speedup | Parity Contract / Measured |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for r in rep["wave9_workloads"]:
        bef = f"{r['before_ms']:.2f}" if r["before_ms"] is not None else "—"
        sp = f"{r['before_ms'] / r['warm_ms']:.2f}x" if (r["before_ms"] and r["warm_ms"] > 0) else "—"
        lines.append(f"| `{r['name']}` | {r['dims']} | {r['precision']} | {bef} | {r['cold_ms']:.2f} | {r['warm_ms']:.2f} | {sp} | {r['parity']} |")
    sw = rep["suite_wall_clock"]
    lines += [
        "",
        "## 3. Full Test Suite (`-n 11`) Wall Clock",
        "",
        f"- `0.2.19` (`{sw['before_0_2_19_commit'][:8]}`): `{sw['before_0_2_19_s']} s`",
        f"- `0.2.20` Wave 3d idle (`{sw['wave3d_idle_commit']}`): `{sw['wave3d_idle_s']} s` (`1.66x` faster)",
        f"- `0.2.20` Wave 9 idle (`{sw['wave9_idle_commit']}`): `{sw['wave9_idle_s']} s` (`11,764 passed`)",
        f"- `0.2.20` Wave 9 rebased (`{sw['wave9_rebased_commit']}`): `{sw['wave9_rebased_s']} s` (`11,766 passed`, under host load)",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 0.2.20 consolidated performance report.")
    parser.add_argument("--write", action="store_true", help="Write performance_report_0.2.20.json and .md")
    args = parser.parse_args()
    rep = build_report()
    md = render_markdown(rep)
    if args.write:
        (OUT_DIR / "performance_report_0.2.20.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        (OUT_DIR / "performance_report_0.2.20.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
