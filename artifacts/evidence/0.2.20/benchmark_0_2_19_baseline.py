"""Reproducible 0.2.19 baseline benchmark suite for jnwb 0.2.20 Wave 0.

Measures cold and warm wall time, peak RSS (/proc/self/status VmHWM),
tracemalloc peak, and deterministic numerical parity scalars across B01-B09.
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
import tracemalloc
from pathlib import Path
from typing import Any, Callable, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = Path(__file__).resolve().parent


def _vmhwm_mib() -> float | None:
    status = Path("/proc/self/status")
    if not status.is_file():
        return None
    for line in status.read_text(encoding="utf-8").splitlines():
        if line.startswith("VmHWM:"):
            kb = int(line.split()[1])
            return round(kb / 1024.0, 3)
    return None


def _time_cold_warm(
    fn: Callable[[], Any],
    *,
    repeats: int = 5,
    measure_alloc: bool = True,
) -> Dict[str, Any]:
    """Run 1 cold call, then `repeats` warm calls; return timing & memory stats."""
    if measure_alloc:
        tracemalloc.start()
    t0 = time.perf_counter()
    res = fn()
    cold_ms = (time.perf_counter() - t0) * 1000.0
    alloc_peak_mib = None
    if measure_alloc:
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        alloc_peak_mib = round(peak_bytes / (1024.0 * 1024.0), 3)

    warm_runs: List[float] = []
    for _ in range(repeats):
        t1 = time.perf_counter()
        res = fn()
        warm_runs.append((time.perf_counter() - t1) * 1000.0)

    return {
        "cold_ms": round(cold_ms, 3),
        "warm_median_ms": round(statistics.median(warm_runs), 3),
        "warm_min_ms": round(min(warm_runs), 3),
        "warm_max_ms": round(max(warm_runs), 3),
        "alloc_peak_mib": alloc_peak_mib,
        "vmhwm_mib": _vmhwm_mib(),
        "_last_result": res,
    }


def _strip_result(d: Dict[str, Any], extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    out = {k: v for k, v in d.items() if k != "_last_result"}
    if extra:
        out.update(extra)
    return out


def bench_b01_import() -> Dict[str, Any]:
    perf_json = REPO_ROOT / "artifacts" / "benchmarks" / "performance" / "import_breakdown.json"
    recorded = json.loads(perf_json.read_text(encoding="utf-8")) if perf_json.is_file() else {}
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["OMP_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    # Run fresh subprocesses importing jnwb using a tiny temp script (no python -c).
    with tempfile.TemporaryDirectory() as td:
        probe = Path(td) / "probe_import.py"
        probe.write_text(
            "import time\nt0 = time.perf_counter()\nimport jnwb\nprint((time.perf_counter() - t0) * 1000.0)\n",
            encoding="utf-8",
        )
        times_ms: List[float] = []
        for _ in range(4):
            proc = subprocess.run(
                [sys.executable, str(probe)],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            times_ms.append(round(float(proc.stdout.strip()), 3))
    return {
        "fresh_subproc_first_ms": times_ms[0],
        "fresh_subproc_warm_median_ms": round(statistics.median(times_ms[1:]), 3),
        "fresh_subproc_runs_ms": times_ms,
        "recorded_0_2_19_warm_median_ms": recorded.get("warm_median_ms"),
        "recorded_0_2_19_cold_ms": recorded.get("cold", {}).get("ms"),
        "recorded_0_2_19_modules": recorded.get("cold", {}).get("modules"),
        "recorded_0_2_19_rss_mib": recorded.get("warm_peak_mb"),
    }


def bench_b02_nwb_io(np: Any) -> Dict[str, Any]:
    import datetime as dt
    import pynwb
    from pynwb import NWBFile, NWBHDF5IO
    from pynwb.ecephys import ElectricalSeries
    from hdmf.backends.hdf5 import H5DataIO
    import jnwb

    rng = np.random.default_rng(202002)
    n_samples, n_ch = 60_000, 64
    with tempfile.TemporaryDirectory() as td:
        nwb_path = Path(td) / "bench_0219.nwb"
        nwbfile = NWBFile(
            session_description="0.2.19 baseline benchmark",
            identifier="bench-0219",
            session_start_time=dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.timezone.utc),
        )
        dev = nwbfile.create_device(name="probe_dev")
        eg = nwbfile.create_electrode_group(name="shank0", description="s0", location="cortex", device=dev)
        for i in range(n_ch):
            nwbfile.add_electrode(
                x=0.0, y=0.0, z=float(i * 40), imp=1.0,
                location="V1", filtering="none", group=eg,
            )
        reg = nwbfile.create_electrode_table_region(list(range(n_ch)), "all")
        raw = rng.standard_normal((n_samples, n_ch)).astype(np.float32) * 1e-4
        es = ElectricalSeries(
            name="lfp",
            data=H5DataIO(raw, chunks=(2000, n_ch)),
            electrodes=reg,
            rate=1000.0,
            conversion=1.0,
        )
        nwbfile.add_acquisition(es)

        # 200 units with ragged spike times
        nwbfile.add_unit_column("peak_channel_id", "peak channel id")
        for u in range(200):
            sp = np.sort(rng.uniform(0.0, 60.0, size=150))
            nwbfile.add_unit(spike_times=sp, peak_channel_id=u % n_ch)

        # 5,000 trial rows
        nwbfile.add_trial_column("codes", "trial codes")
        for t in range(5000):
            st = t * 0.01
            nwbfile.add_trial(start_time=st, stop_time=st + 0.005, codes=(t % 4) + 1)

        with NWBHDF5IO(str(nwb_path), "w") as io:
            io.write(nwbfile)

        r_units = _time_cold_warm(lambda: jnwb.get_all_units_metadata(nwb_path), repeats=3)
        r_elec = _time_cold_warm(lambda: jnwb.electrode_inventory(nwb_path), repeats=3)
        r_events = _time_cold_warm(lambda: jnwb.event_onsets(nwb_path, codes=[1, 2]), repeats=3)

        def _read_16ch() -> float:
            total = 0.0
            for ch in range(16):
                arr, _ = jnwb.acquisition_channel(nwb_path, "lfp", ch)
                total += float(arr[0])
            return total

        r_ch16 = _time_cold_warm(_read_16ch, repeats=3)
        return {
            "get_all_units_metadata_200u": _strip_result(r_units, {"n_units": len(r_units["_last_result"])}),
            "electrode_inventory_64ch": _strip_result(r_elec, {"n_rows": len(r_elec["_last_result"])}),
            "events_5000rows_codes12": _strip_result(r_events, {"n_onsets": len(r_events["_last_result"])}),
            "acquisition_channel_16ch_60k": _strip_result(r_ch16, {"checksum": round(r_ch16["_last_result"], 12)}),
        }


def bench_b03_mne_io(np: Any) -> Dict[str, Any]:
    import datetime as dt
    import mne
    import jnwb

    rng = np.random.default_rng(202003)
    n_ch, n_times = 32, 120_000
    data = rng.standard_normal((n_ch, n_times)) * 1e-4
    info = mne.create_info([f"E{i:02d}" for i in range(n_ch)], sfreq=1000.0, ch_types="seeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    ch_meta = [{"name": f"E{i:02d}", "location": f"ch{i}", "x": 0.0, "y": 0.0, "z": float(i * 40)} for i in range(n_ch)]
    ev = np.column_stack([np.arange(1000, 110_000, 1000), np.zeros(109, dtype=int), np.ones(109, dtype=int)])

    with tempfile.TemporaryDirectory() as td:
        fif_path = Path(td) / "bench_raw.fif"
        raw.save(str(fif_path), overwrite=True, verbose=False)
        raw_lazy = mne.io.read_raw_fif(str(fif_path), preload=False, verbose=False)
        nwb_dst = Path(td) / "from_mne.nwb"

        def _run_from_mne() -> int:
            rep = jnwb.devour.from_mne(
                raw_lazy,
                channels=ch_meta,
                session_description="mne baseline",
                identifier="mne-0219",
                session_start_time=dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.timezone.utc),
                dst=nwb_dst,
                events=ev,
                event_id={"stim": 1},
                overwrite=True,
            )
            return 1 if rep.dst else 0

        r_from_mne = _time_cold_warm(_run_from_mne, repeats=3)
        r_slice = _time_cold_warm(lambda: raw_lazy.get_data(start=0, stop=10_000), repeats=5)
        return {
            "from_mne_32ch_120s_preload_false": _strip_result(r_from_mne),
            "mne_bounded_slice_10s": _strip_result(r_slice, {"shape": list(r_slice["_last_result"].shape)}),
        }


def bench_b04_tfr(np: Any) -> Dict[str, Any]:
    import jnwb

    rng = np.random.default_rng(202004)
    x = rng.standard_normal((32, 8000))
    freqs = np.geomspace(4.0, 120.0, 40)
    r_tfr = _time_cold_warm(
        lambda: jnwb.complex_tfr(x, fs=1000.0, freqs_hz=freqs, dtype=np.complex64, device="cpu"),
        repeats=3,
    )
    z_trial = (rng.standard_normal((16, 40, 2000)) + 1j * rng.standard_normal((16, 40, 2000))).astype(np.complex64)

    def _run_acc() -> float:
        acc = jnwb.TFRAccumulator((16, 40, 2000))
        for _ in range(30):
            acc.add_trial(z_trial)
        return float(np.mean(acc.power()))

    r_acc = _time_cold_warm(_run_acc, repeats=3)
    return {
        "complex_tfr_32x8000x40_cpu": _strip_result(r_tfr, {"mean_abs": round(float(np.mean(np.abs(r_tfr["_last_result"].z))), 8)}),
        "tfr_accumulator_30trials_16x40x2000": _strip_result(r_acc, {"mean_power": round(r_acc["_last_result"], 8)}),
    }


def bench_b05_spectral(np: Any) -> Dict[str, Any]:
    import jnwb

    rng = np.random.default_rng(202005)
    x_mt = rng.standard_normal((64, 8192))
    r_mt = _time_cold_warm(lambda: jnwb.compute_multitaper_psd(x_mt, fs=1000.0, nw=4.0, k_tapers=7), repeats=5)

    x1 = rng.standard_normal(20_000)
    x2 = 0.5 * x1 + rng.standard_normal(20_000)
    r_coh = _time_cold_warm(
        lambda: jnwb.cross_area_coherence(
            x1, x2, fs=1000.0, freq_bands_hz="canonical", n_surrogates=200, rng=np.random.default_rng(11)
        ),
        repeats=3,
    )
    r_icoh = _time_cold_warm(lambda: jnwb.imaginary_coherency(x1, x2, fs=1000.0, signal_class="lfp"), repeats=5)

    freqs = np.linspace(1.0, 200.0, 513)
    psd_256 = (10.0 / (freqs ** 1.5))[None, :] * rng.uniform(0.8, 1.2, size=(256, 513))
    r_ap = _time_cold_warm(lambda: jnwb.aperiodic_fit(freqs, psd_256, (2.0, 150.0), mode="fixed"), repeats=5)
    coh_res = r_coh["_last_result"]
    coh_val = coh_res["coherence_spectrum"] if isinstance(coh_res, dict) else getattr(coh_res, "coherence", 0.0)
    icoh_res = r_icoh["_last_result"]
    icoh_val = float(icoh_res["icoh_abs_mean"]) if isinstance(icoh_res, dict) else float(np.mean(np.abs(icoh_res[1])))
    return {
        "compute_multitaper_psd_64x8192": _strip_result(r_mt, {"mean_psd": round(float(np.mean(r_mt["_last_result"][1])), 8)}),
        "cross_area_coherence_20k_200surr": _strip_result(r_coh, {"mean_coh": round(float(np.mean(coh_val)), 8)}),
        "imaginary_coherency_20k": _strip_result(r_icoh, {"mean_abs_icoh": round(icoh_val, 8)}),
        "aperiodic_fit_256x513_fixed": _strip_result(r_ap),
    }


def bench_b06_connectivity(np: Any) -> Dict[str, Any]:
    import jnwb

    rng = np.random.default_rng(202006)
    sigs = rng.standard_normal((6, 10, 1000))
    sigs[1, :, 2:] += 0.4 * sigs[0, :, :-2]
    r_net_g = _time_cold_warm(lambda: jnwb.directed_network(sigs, method="granger", order=4, signal_class="lfp"), repeats=3)
    r_net_psi = _time_cold_warm(lambda: jnwb.directed_network(sigs, method="psi", fs=1000.0, bands_hz={"beta": (13.0, 30.0)}, signal_class="lfp"), repeats=3)

    a = rng.standard_normal((20, 1000))
    b = 0.5 * np.roll(a, 2, axis=-1) + rng.standard_normal((20, 1000))
    r_gr_surr = _time_cold_warm(
        lambda: jnwb.granger(a, b, order=4, n_surrogates=200, signal_class="lfp", rng=np.random.default_rng(22)),
        repeats=3,
    )
    x1d = rng.standard_normal(4000)
    y1d = 0.5 * np.roll(x1d, 2) + rng.standard_normal(4000)
    r_te = _time_cold_warm(
        lambda: jnwb.transfer_entropy(x1d, y1d, delay=2, bins=4, n_surrogates=200, signal_class="lfp", rng=np.random.default_rng(33)),
        repeats=3,
    )
    return {
        "directed_network_granger_6x10x1000": _strip_result(r_net_g),
        "directed_network_psi_6x10x1000": _strip_result(r_net_psi),
        "granger_20x1000_200surr": _strip_result(r_gr_surr, {"x_to_y": round(float(r_gr_surr["_last_result"].x_to_y), 8)}),
        "transfer_entropy_4000_200surr": _strip_result(r_te, {"x_to_y": round(float(r_te["_last_result"].x_to_y), 8)}),
    }


def bench_b07_stats_jrsa(np: Any) -> Dict[str, Any]:
    import jnwb

    rng = np.random.default_rng(202007)
    t_ms = np.arange(-100.0, 400.0, 2.0)
    rates = [5.0 + 15.0 * (1.0 - np.exp(-np.maximum(0.0, t_ms - 50.0) / 40.0)) + rng.normal(0, 0.5, t_ms.size) for _ in range(10)]
    r_onset = _time_cold_warm(lambda: [jnwb.fit_exponential_onset(t_ms, r) for r in rates], repeats=3)

    x_rep = rng.standard_normal((200, 40))
    y_rep = 0.3 * x_rep + rng.standard_normal((200, 40))
    r_jrsa_rsa = _time_cold_warm(
        lambda: jnwb.jrsa(x_rep, y_rep, metric="rsa", permutations=200, null="iid", rng=np.random.default_rng(44)),
        repeats=3,
    )
    r_jrsa_dcor = _time_cold_warm(
        lambda: jnwb.jrsa(x_rep, y_rep, metric="distance_correlation", permutations=200, null="iid", rng=np.random.default_rng(45)),
        repeats=3,
    )

    g1 = rng.standard_normal(200) + 0.4
    g2 = rng.standard_normal(200)
    r_boot = _time_cold_warm(
        lambda: jnwb.StatisticalAnalysis.confirmatory_compare(g1, g2, "g1 > g2", n_bootstrap=2000, rng=np.random.default_rng(46)),
        repeats=3,
    )
    xc = rng.standard_normal((20, 500)) + 0.5
    yc = rng.standard_normal((20, 500))
    r_cl = _time_cold_warm(
        lambda: jnwb.cluster_permutation_test(xc, yc, paired=False, n_permutations=500, rng=np.random.default_rng(47)),
        repeats=3,
    )
    onset_0 = r_onset["_last_result"][0]
    first_t0 = onset_0["t0"] if isinstance(onset_0, dict) else onset_0.t0
    return {
        "fit_exponential_onset_10fits": _strip_result(r_onset, {"first_t0_ms": round(float(first_t0), 4)}),
        "jrsa_rsa_200x40_200perm": _strip_result(r_jrsa_rsa, {"stat": round(float(np.mean(r_jrsa_rsa["_last_result"].value)), 8)}),
        "jrsa_dcor_200x40_200perm": _strip_result(r_jrsa_dcor, {"stat": round(float(np.mean(r_jrsa_dcor["_last_result"].value)), 8)}),
        "confirmatory_compare_2k_boot": _strip_result(r_boot),
        "cluster_permutation_20x500_500perm": _strip_result(r_cl),
    }


def bench_b08_laminar(np: Any) -> Dict[str, Any]:
    import jnwb

    rng = np.random.default_rng(202008)
    freqs = np.linspace(1.0, 150.0, 150)
    psd = rng.uniform(0.5, 2.0, size=(64, 150))
    r_vf2 = _time_cold_warm(lambda: jnwb.vflip2(psd, freqs, contact_spacing_um=40.0), repeats=3)

    lfp = rng.standard_normal((32, 4000))
    r_zf = _time_cold_warm(
        lambda: jnwb.zflip(lfp, 1000.0, orientation="superficial_to_deep", n_surrogates=50, rng=np.random.default_rng(55)),
        repeats=3,
    )
    r_xf = _time_cold_warm(
        lambda: jnwb.xflip(lfp, n_surrogates=200, rng=np.random.default_rng(56)),
        repeats=3,
    )
    lfp_ep = rng.standard_normal((32, 20, 1000))
    r_cur = _time_cold_warm(lambda: jnwb.curate_and_label(lfp_ep, 1000.0, pitch_um=40.0), repeats=3)
    return {
        "vflip2_64x150": _strip_result(r_vf2),
        "zflip_32x4000_50surr": _strip_result(r_zf),
        "xflip_32x4000_200surr": _strip_result(r_xf),
        "curate_and_label_32x20x1000": _strip_result(r_cur),
    }


def bench_b09_parallel(
    *,
    suite_seconds: float | None = None,
    suite_commit: str | None = None,
) -> Dict[str, Any]:
    from jnwb._parallel import parallel_map

    def _work(val: int) -> int:
        time.sleep(0.05)
        return val * val

    items = list(range(8))
    r_ser = _time_cold_warm(lambda: parallel_map(_work, items, n_jobs=1), repeats=2, measure_alloc=False)
    r_par = _time_cold_warm(lambda: parallel_map(_work, items, n_jobs=4), repeats=2, measure_alloc=False)
    out: Dict[str, Any] = {
        "parallel_map_8x50ms_njobs1": _strip_result(r_ser),
        "parallel_map_8x50ms_njobs4": _strip_result(r_par),
        "recorded_0_2_19_full_suite_s": 442.44,
        "recorded_0_2_19_suite_commit": "dedc1c6d5a10214e8a5d2ecdbcec1e1e8853662f",
    }
    if suite_seconds is not None:
        out["measured_full_suite_s"] = round(float(suite_seconds), 2)
    if suite_commit is not None:
        out["measured_suite_commit"] = suite_commit
    return out


def run_all(
    *,
    suite_seconds: float | None = None,
    suite_commit: str | None = None,
) -> Dict[str, Any]:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    import numpy as np
    import jnwb

    head = subprocess.check_output(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        text=True,
    ).strip()

    results = {
        "version": jnwb.__version__,
        "commit": head,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "b01_import": bench_b01_import(),
        "b02_nwb_io": bench_b02_nwb_io(np),
        "b03_mne_io": bench_b03_mne_io(np),
        "b04_tfr": bench_b04_tfr(np),
        "b05_spectral": bench_b05_spectral(np),
        "b06_connectivity": bench_b06_connectivity(np),
        "b07_stats_jrsa": bench_b07_stats_jrsa(np),
        "b08_laminar": bench_b08_laminar(np),
        "b09_parallel": bench_b09_parallel(suite_seconds=suite_seconds, suite_commit=suite_commit),
    }
    return results


def _render_markdown(payload: Dict[str, Any]) -> str:
    lines = [
        f"# jnwb {payload['version']} Baseline Performance Receipt",
        "",
        f"- **Version:** `{payload['version']}` at `{payload['commit']}`",
        f"- **Timestamp (UTC):** `{payload['timestamp_utc']}`",
        f"- **Host / Python:** `{payload['platform']}` / `Python {payload['python']}` (`{payload['cpu_count']}` CPUs, BLAS threads=1)",
        "",
        "| Group | Benchmark | Cold (ms) | Warm Median (ms) | Peak Alloc (MiB) | VmHWM (MiB) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    b01 = payload["b01_import"]
    lines.append(
        f"| B01 | `import jnwb` (subproc) | {b01['fresh_subproc_first_ms']} | {b01['fresh_subproc_warm_median_ms']} | — | {b01.get('recorded_0_2_19_rss_mib', '—')} |"
    )
    for grp in ("b02_nwb_io", "b03_mne_io", "b04_tfr", "b05_spectral", "b06_connectivity", "b07_stats_jrsa", "b08_laminar", "b09_parallel"):
        sec = payload[grp]
        for name, val in sec.items():
            if not isinstance(val, dict) or "warm_median_ms" not in val:
                continue
            alloc = val.get("alloc_peak_mib")
            alloc_s = f"{alloc:.3f}" if isinstance(alloc, (int, float)) else "—"
            hwm = val.get("vmhwm_mib")
            hwm_s = f"{hwm:.3f}" if isinstance(hwm, (int, float)) else "—"
            lines.append(f"| {grp.split('_')[0].upper()} | `{name}` | {val['cold_ms']:.3f} | {val['warm_median_ms']:.3f} | {alloc_s} | {hwm_s} |")
    lines.append("")
    lines.append(f"Full `0.2.19` suite wall clock at `{payload['b09_parallel']['recorded_0_2_19_suite_commit'][:8]}`: `{payload['b09_parallel']['recorded_0_2_19_full_suite_s']} s` (`-n 11`).")
    if "measured_full_suite_s" in payload["b09_parallel"]:
        sc = payload["b09_parallel"].get("measured_suite_commit", payload["commit"])[:8]
        lines.append(f"Measured `0.2.20` suite wall clock at `{sc}`: `{payload['b09_parallel']['measured_full_suite_s']} s` (`-n 11`).")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run baseline benchmarks for jnwb 0.2.20.")
    parser.add_argument("--write", action="store_true", help="Write <out-prefix>.json and <out-prefix>.md")
    parser.add_argument("--out-prefix", default="baseline_0.2.19", help="Output filename stem (default: baseline_0.2.19)")
    parser.add_argument("--suite-seconds", type=float, default=None, help="Measured full suite wall time in seconds")
    parser.add_argument("--suite-commit", default=None, help="Commit SHA at which --suite-seconds was measured")
    args = parser.parse_args()
    payload = run_all(suite_seconds=args.suite_seconds, suite_commit=args.suite_commit)
    if args.write:
        (OUT_DIR / f"{args.out_prefix}.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        (OUT_DIR / f"{args.out_prefix}.md").write_text(_render_markdown(payload), encoding="utf-8")
    print(_render_markdown(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
