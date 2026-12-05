"""Measure what `import jnwb` costs, in fresh interpreter processes.

Two estimands, each from its own subprocesses so nothing is already imported:

- cold: the first import with an empty bytecode cache (PYTHONPYCACHEPREFIX points at a new
  directory), so every module, numpy and scipy included, is compiled from source.
- warm: later imports reusing that cache, reported as the median of --runs processes.

The OS file cache is warm for both; a disk-cold import cannot be produced without rebooting.

Peak memory comes from further processes of its own. Tracing allocations makes the import
itself about 3.3x slower, so a probe that starts `tracemalloc` before its timer reports the
traced cost rather than the real one; the two measurements cannot share a process.

    python scripts/benchmark_import.py            # print the profile
    python scripts/benchmark_import.py --write    # also rewrite both receipts in artifacts/benchmarks/
    python scripts/benchmark_import.py --profile  # include importtime attribution breakdown
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = REPO_ROOT / "artifacts" / "benchmarks" / "performance" / "import_profile.txt"
BREAKDOWN_PATH = REPO_ROOT / "artifacts" / "benchmarks" / "performance" / "import_breakdown.json"

# Nothing here may instrument the import: `tracemalloc` in particular triples it.
PROBE = """
import json, sys, time
before = set(sys.modules)
t0 = time.perf_counter()
import jnwb
elapsed = time.perf_counter() - t0
print(json.dumps({
    "ms": elapsed * 1000.0,
    "modules": len(set(sys.modules) - before),
    "version": jnwb.__version__,
    "symbols": len(jnwb.__all__),
    "torch_loaded": "torch" in sys.modules,
    "file": jnwb.__file__,
}))
"""

# The other half of the split: this one traces and does not time.
MEMORY_PROBE = """
import json, tracemalloc
tracemalloc.start()
import jnwb
print(json.dumps({"peak_mb": tracemalloc.get_traced_memory()[1] / 2**20}))
"""

PROFILE_PROBE = r"""
import json, re, subprocess, sys, time

cmd = [sys.executable, "-X", "importtime", "-c", "import jnwb"]
proc = subprocess.run(cmd, capture_output=True, text=True)
lines = proc.stderr.splitlines()
rows = []
for line in lines:
    m = re.match(r"import time:\s+(\d+)\s+\|\s+(\d+)\s+\|\s+(.+)", line.strip())
    if not m:
        continue
    self_us, cum_us, name = m.groups()
    rows.append({
        "name": name.strip(),
        "self_ms": int(self_us) / 1000.0,
        "cum_ms": int(cum_us) / 1000.0,
    })
rows.sort(key=lambda r: r["cum_ms"], reverse=True)
jnwb_rows = [r for r in rows if r["name"] == "jnwb" or r["name"].startswith("jnwb.")]
third_party_prefixes = (
    "scipy", "numpy", "pandas", "matplotlib", "sklearn", "pynwb", "hdmf", "h5py",
)
third_party = [
    r for r in rows
    if any(r["name"] == p or r["name"].startswith(p + ".") for p in third_party_prefixes)
]
print(json.dumps({
    "jnwb_total_ms": next((r["cum_ms"] for r in rows if r["name"] == "jnwb"), None),
    "top_jnwb_modules": jnwb_rows[:20],
    "top_third_party": third_party[:20],
    "heavy_third_party_roots": sorted({
        r["name"].split(".", 1)[0]
        for r in third_party
        if r["cum_ms"] >= 50.0
    }),
}))
"""


def _run(cache_dir: str, probe: str = PROBE) -> dict:
    expected_env = os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT")
    env = dict(os.environ, PYTHONPYCACHEPREFIX=cache_dir)
    if not expected_env:
        repo = str(REPO_ROOT)
        existing = os.environ.get("PYTHONPATH", "")
        env["PYTHONPATH"] = repo if not existing else f"{repo}{os.pathsep}{existing}"
    # Without a bytecode cache the warm run repeats the cold one.
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    out = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        env=env,
        cwd=tempfile.gettempdir(),
        check=True,
    )
    data = json.loads(out.stdout.strip().splitlines()[-1])
    imported_file = data.pop("file", None)
    if expected_env and imported_file is not None:
        expected = Path(expected_env).resolve()
        if expected not in Path(imported_file).resolve().parents:
            raise SystemExit(
                f"refusing: imported jnwb from {imported_file}, outside "
                f"JNWB_EXPECTED_PACKAGE_ROOT={expected_env}"
            )
    return data


def measure(runs: int, *, profile: bool = False) -> dict:
    with tempfile.TemporaryDirectory() as cache_dir:
        cold = _run(cache_dir)
        warm = [_run(cache_dir) for _ in range(runs)]
        warm_peak = _run(cache_dir, MEMORY_PROBE)["peak_mb"]
        breakdown = _run(cache_dir, PROFILE_PROBE) if profile else None
    # A cold peak needs a cache as empty as the cold timing run had.
    with tempfile.TemporaryDirectory() as cold_cache:
        cold["peak_mb"] = _run(cold_cache, MEMORY_PROBE)["peak_mb"]
    warm_ms = [r["ms"] for r in warm]
    result = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "version": cold["version"],
        "symbols": cold["symbols"],
        "torch_loaded": cold["torch_loaded"],
        "cold": cold,
        "warm_median_ms": statistics.median(warm_ms),
        "warm_mean_ms": statistics.mean(warm_ms),
        "warm_stdev_ms": statistics.pstdev(warm_ms) if len(warm_ms) > 1 else 0.0,
        "warm_min_ms": min(warm_ms),
        "warm_max_ms": max(warm_ms),
        "warm_peak_mb": warm_peak,
        "modules": warm[0]["modules"],
        "runs": runs,
        "breakdown": breakdown,
    }
    return result


def render(p: dict, profile: bool = False) -> str:
    lines = [
        "# jnwb import profile",
        "",
        "Generated by `python scripts/benchmark_import.py --write`. Each number comes from a fresh",
        "interpreter process; see the script docstring for what cold and warm mean.",
        "",
        f"- jnwb {p['version']} ({p['symbols']} public symbols), Python {p['python']}, {p['platform']}",
        f"- torch loaded by the import: {p['torch_loaded']}",
        "",
        "| Estimand | Time | Peak traced memory | Modules imported |",
        "|---|---|---|---|",
        (
            f"| Cold (empty bytecode cache, 1 process) | {p['cold']['ms']:.0f} ms "
            f"| {p['cold']['peak_mb']:.1f} MB | {p['cold']['modules']} |"
        ),
        (
            f"| Warm (cache reused, median of {p['runs']}) | {p['warm_median_ms']:.0f} ms "
            f"(mean {p['warm_mean_ms']:.0f}, stdev {p['warm_stdev_ms']:.0f}, "
            f"range {p['warm_min_ms']:.0f}-{p['warm_max_ms']:.0f}) "
            f"| {p['warm_peak_mb']:.1f} MB | {p['modules']} |"
        ),
        "",
        "Peak memory is what tracemalloc sees, which excludes allocations made by C extensions.",
        "It is measured in separate processes from the timings, one per cache state: tracing the",
        "import also slows it down about 3.3x, so a probe that does both reports neither.",
    ]
    if profile and p.get("breakdown"):
        b = p["breakdown"]
        lines.extend([
            "",
            "## importtime attribution (`import jnwb` only)",
            "",
            "Attribution, not causation: `-X importtime` charges a shared dependency entirely to",
            "whichever module imports it first, so the module at the top of these tables is the",
            "one that got there first, not the one responsible for the cost.",
            "",
            f"- jnwb cumulative tree: {b['jnwb_total_ms']:.0f} ms",
            f"- heavy third-party roots (>= 50 ms cumulative): {', '.join(b['heavy_third_party_roots']) or 'none'}",
            "",
            "### Top jnwb modules (cumulative ms)",
            "",
            "| Module | Cumulative ms | Self ms |",
            "|---|---|---|",
        ])
        for row in b["top_jnwb_modules"]:
            lines.append(
                f"| `{row['name']}` | {row['cum_ms']:.1f} | {row['self_ms']:.1f} |"
            )
        lines.extend([
            "",
            "### Top third-party modules (cumulative ms)",
            "",
            "| Module | Cumulative ms | Self ms |",
            "|---|---|---|",
        ])
        for row in b["top_third_party"]:
            lines.append(
                f"| `{row['name']}` | {row['cum_ms']:.1f} | {row['self_ms']:.1f} |"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=10, help="warm processes (default 10)")
    parser.add_argument("--write", action="store_true", help=f"rewrite {PROFILE_PATH.name}")
    parser.add_argument(
        "--profile",
        action="store_true",
        help="also render the importtime attribution tables into the profile",
    )
    args = parser.parse_args()
    payload = measure(args.runs, profile=args.profile or args.write)
    text = render(payload, profile=args.profile)
    print(text)
    if args.write:
        # newline="\n" on both: see scripts/generate_api_md.py. These two files are
        # tracked, so a platform-dependent ending makes --write a whole-file diff.
        PROFILE_PATH.write_text(text, encoding="utf-8", newline="\n")
        BREAKDOWN_PATH.write_text(
            json.dumps(payload, indent=2), encoding="utf-8", newline="\n"
        )
        for path in (PROFILE_PATH, BREAKDOWN_PATH):
            print(f"wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
