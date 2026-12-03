"""Recompute the per-unit isi_cv column of NWB units tables with jnwb.isi_cv and compare it with the stored column.

    python scripts/isi_cv_realdata_receipt.py --nwb-dir DIR [--out PATH] [--write] [--seed INT]

Reads every *.nwb file in DIR in sorted order, read-only. A unit's spike train is the slice of
units/spike_times between the previous and the current end offset in units/spike_times_index. For
each unit the CV of its inter-spike intervals is computed three ways: jnwb.isi_cv, a plain-numpy
reference with the unbiased standard deviation, and the same reference with the biased standard
deviation (a control). The stored units/isi_cv value is the comparison target. Two controls show
that the tolerance separates the two variance conventions and that each stored value belongs to its
own unit.

Without --write the receipt JSON goes to stdout and nothing is written. With --write it goes to
--out, and the script refuses unless the tree is clean apart from that file. Exit 0 when every check
passes, 1 when a check fails (the receipt is still printed or written), 2 when an input is not a
readable units table or the tree is dirty.
"""

from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import pathlib  # noqa: E402
import platform  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

import h5py  # noqa: E402
import numpy as np  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Under JNWB_EXPECTED_PACKAGE_ROOT the checkout goes last, so the copy it names wins.
if os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.append(str(ROOT))
elif str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from scripts import calibrate_xflip as _xflip_receipt  # noqa: E402
from scripts.vflip2_recovery import dependency_sha256, sha256_of  # noqa: E402

TOL = 1e-11
REF_TOL = 1e-12
CONTROL_A_MIN = 0.99
CONTROL_B_MAX = 0.01
POSITIVE_TOL = 1e-15
DEFAULT_SEED = 20261202
DEFAULT_OUT = ROOT / "artifacts" / "benchmarks" / "realdata" / "isi_cv_recompute_receipt.json"
REQUIRED = ("units/spike_times", "units/spike_times_index", "units/isi_cv", "units/id")
DUPLICATES = "units/n_duplicate_spikes_removed"
QUESTION = "Does jnwb.isi_cv reproduce the per-unit isi_cv column stored in NWB units tables?"
ESTIMAND = ("For every unit, the coefficient of variation of its inter-spike intervals, with the "
            "unbiased standard deviation (ddof=1), computed by jnwb.isi_cv from the unit's spike "
            "times, equals the units/isi_cv value stored in the same file.")
SUPERSEDES = ("An earlier receipt, computed from CSV exports (units.csv and isi_features.csv) by a "
              "script that no longer exists, reported 9,056 units with max abs diff 9.9e-13; this "
              "receipt recomputes from the NWB units tables directly.")
#: (name, spike train, expected value, tolerance). An expected NaN means the value must be NaN.
POSITIVE_CONTROLS = (
    ("regular_train", (0.0, 1.0, 2.0, 3.0), 0.0, 0.0),
    ("three_spikes_two_intervals", (0.0, 1.0, 3.0), math.sqrt(2.0) / 3.0, POSITIVE_TOL),
    ("two_spikes", (0.0, 1.0), math.nan, 0.0),
    ("zero_mean_interval", (2.0, 2.0, 2.0), math.nan, 0.0),
)


class Refusal(Exception):
    """An input the receipt cannot be computed from; the run stops with exit 2."""


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          check=True).stdout


def _text(value) -> str:
    """An HDF5 attribute or scalar as text: bytes are decoded, arrays are joined."""
    if isinstance(value, np.ndarray):
        return ", ".join(_text(v) for v in value.reshape(-1).tolist())
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _jsonable(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _sha_of_array(arr: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()


def _plain_cv(train: np.ndarray, ddof: int) -> float:
    """CV of the inter-spike intervals in plain numpy; NaN with fewer than three spikes or a zero mean."""
    if train.size < 3:
        return math.nan
    isi = np.diff(np.sort(train))
    if isi.mean() == 0:
        return math.nan
    return float(isi.std(ddof=ddof) / isi.mean())


def _vector(value, name: str, path: pathlib.Path) -> np.ndarray:
    arr = np.asarray(value)
    if arr.ndim != 1:
        raise Refusal(f"{path.name}: {name} is not one-dimensional")
    return arr


def _identifier(f: h5py.File) -> str:
    if "identifier" in f.attrs:
        return _text(f.attrs["identifier"])
    if isinstance(f.get("identifier"), h5py.Dataset):
        return _text(f["identifier"][()])
    return "unknown"


def _read_file(path: pathlib.Path) -> dict:
    with h5py.File(path, "r") as f:
        for name in REQUIRED:
            if not isinstance(f.get(name), h5py.Dataset):
                raise Refusal(f"{path.name}: missing dataset {name}")
        raw = {name: f[name][()] for name in REQUIRED}
        datasets = {name: {"shape": [int(n) for n in f[name].shape], "dtype": str(f[name].dtype),
                           "sha256": _sha_of_array(raw[name])} for name in REQUIRED}
        isi_cv_attrs = {str(k): _text(v) for k, v in f["units/isi_cv"].attrs.items()}
        # Units whose duplicate spikes were removed had isi_cv recomputed after the removal; the
        # rest keep the value of the original conversion. Absent column: origin unknown.
        dup = f.get(DUPLICATES)
        recomputed = np.asarray(dup[()]) > 0 if isinstance(dup, h5py.Dataset) else None
        identifier = _identifier(f)
        created = "unknown"
        if isinstance(f.get("file_create_date"), h5py.Dataset):
            entries = np.asarray(f["file_create_date"][()]).reshape(-1)
            if entries.size:
                created = _text(entries[0])

    spike = _vector(raw["units/spike_times"], "units/spike_times", path)
    index = _vector(raw["units/spike_times_index"], "units/spike_times_index", path)
    index = index.astype(np.int64)
    n_units = index.size
    if n_units == 0:
        raise Refusal(f"{path.name}: units/spike_times_index is empty, so the file holds no unit")
    if index[0] < 0:
        raise Refusal(f"{path.name}: units/spike_times_index starts below 0")
    if np.any(np.diff(index) < 0):
        raise Refusal(f"{path.name}: units/spike_times_index is not non-decreasing")
    if index[-1] != spike.size:
        raise Refusal(f"{path.name}: units/spike_times_index ends at {int(index[-1])}, not at "
                      f"len(units/spike_times) = {spike.size}")
    for name in ("units/isi_cv", "units/id"):
        if _vector(raw[name], name, path).size != n_units:
            raise Refusal(f"{path.name}: {name} does not have one entry per unit ({n_units})")
    if recomputed is not None and _vector(recomputed, DUPLICATES, path).size != n_units:
        raise Refusal(f"{path.name}: {DUPLICATES} does not have one entry per unit ({n_units})")
    try:
        stored = np.asarray(raw["units/isi_cv"], dtype=float)
    except (TypeError, ValueError) as exc:
        raise Refusal(f"{path.name}: units/isi_cv is not numeric: {exc}") from exc

    start = np.concatenate(([0], index[:-1]))
    ids = [_jsonable(v) for v in raw["units/id"].tolist()]
    lib = np.empty(n_units)
    ref = np.empty(n_units)
    ddof0 = np.empty(n_units)
    for u in range(n_units):
        train = spike[start[u]:index[u]].astype(float)
        try:
            lib[u] = jnwb.isi_cv(train)
        except ValueError as exc:
            raise Refusal(f"{path.name}: unit {ids[u]!r}: jnwb.isi_cv refused its train: {exc}") from exc
        ref[u] = _plain_cv(train, ddof=1)
        ddof0[u] = _plain_cv(train, ddof=0)
    return {
        "meta": {
            "file": path.name, "bytes": path.stat().st_size, "identifier": identifier,
            "file_create_date": created, "isi_cv_attrs": isi_cv_attrs, "n_units": n_units,
            "datasets": datasets, "whole_file_hash": "not computed (file sizes)",
        },
        "ids": ids, "lib": lib, "ref": ref, "ddof0": ddof0, "stored": stored, "recomputed": recomputed,
    }


def _by_origin(files: list[dict], lib: np.ndarray, stored: np.ndarray, included: np.ndarray):
    """Units and max abs diff for stored values kept from the conversion and for those recomputed
    after duplicate-spike removal; "unknown" when a file lacks the duplicate-count column."""
    if any(f["recomputed"] is None for f in files):
        return "unknown"
    recomputed = np.concatenate([f["recomputed"] for f in files])
    out = {}
    for name, mask in (("conversion", included & ~recomputed),
                       ("recomputed_after_duplicate_removal", included & recomputed)):
        diff = np.abs(lib[mask] - stored[mask])
        out[name] = {"n_units": int(mask.sum()),
                     "max_abs_diff": float(diff.max()) if diff.size else None}
    return out


def _collect(nwb_dir: pathlib.Path) -> list[dict]:
    paths = sorted(p for p in pathlib.Path(nwb_dir).glob("*.nwb") if p.is_file())
    if not paths:
        raise Refusal(f"no *.nwb file in {nwb_dir}")
    return [_read_file(p) for p in paths]


def _derangement(n: int, rng: np.random.Generator) -> np.ndarray:
    """A permutation of range(n) with no fixed point, drawn by rejection."""
    while True:
        perm = rng.permutation(n)
        if not np.any(perm == np.arange(n)):
            return perm


def _compare(files: list[dict], seed: int) -> tuple[dict, dict]:
    lib = np.concatenate([f["lib"] for f in files])
    ref = np.concatenate([f["ref"] for f in files])
    ddof0 = np.concatenate([f["ddof0"] for f in files])
    stored = np.concatenate([f["stored"] for f in files])
    ids = [unit for f in files for unit in f["ids"]]
    labels = [f["meta"]["file"] for f in files for _ in range(f["meta"]["n_units"])]

    finite_lib, finite_stored = np.isfinite(lib), np.isfinite(stored)
    included = finite_lib & finite_stored
    n_included = int(included.sum())
    lib_nan = int(np.sum(~finite_lib & finite_stored))
    stored_nan = int(np.sum(finite_lib & ~finite_stored))
    both_nan = int(np.sum(~finite_lib & ~finite_stored))

    max_abs_diff = argmax = None
    if n_included:
        where = np.flatnonzero(included)
        worst = where[np.argmax(np.abs(lib[where] - stored[where]))]
        max_abs_diff = float(abs(lib[worst] - stored[worst]))
        argmax = {"file": labels[worst], "unit_id": ids[worst]}

    ref_pattern = bool(np.array_equal(np.isnan(ref), np.isnan(lib)))
    comparable = finite_lib & np.isfinite(ref)
    ref_max = float(np.max(np.abs(lib[comparable] - ref[comparable]))) if comparable.any() else None

    frac_a = None
    if n_included:
        frac_a = float(np.mean(np.abs(ddof0[included] - stored[included]) > TOL))

    matched = denom = skipped = 0
    for k, f in enumerate(files):
        n = f["meta"]["n_units"]
        if n < 2:
            skipped += 1
            continue
        perm = _derangement(n, np.random.default_rng(seed + k))
        inc = np.isfinite(f["lib"]) & np.isfinite(f["stored"])
        denom += int(inc.sum())
        matched += int(np.sum(inc & (np.abs(f["lib"] - f["stored"][perm]) <= TOL)))
    frac_b = matched / denom if denom else None

    checks = {
        "max_abs_diff": max_abs_diff is not None and max_abs_diff <= TOL,
        "ref_max_abs_diff": ref_max is not None and ref_max <= REF_TOL,
        "ref_nan_pattern": ref_pattern,
        "nan_disagreements": lib_nan + stored_nan == 0,
        "n_files": len(files) >= 1,
        "n_included": n_included >= 1,
        "control_a_variance_convention": frac_a is not None and frac_a >= CONTROL_A_MIN,
        "control_b_unit_identity": frac_b is not None and frac_b < CONTROL_B_MAX,
    }
    result = {
        "n_files": len(files), "n_units": int(lib.size), "n_included": n_included,
        "lib_nan_stored_finite": lib_nan, "stored_nan_lib_finite": stored_nan,
        "nan_disagreements": lib_nan + stored_nan, "both_nan": both_nan,
        "max_abs_diff": max_abs_diff, "argmax": argmax,
        "ref_max_abs_diff": ref_max, "ref_nan_pattern_matches": ref_pattern,
        "control_a_fraction": frac_a, "control_b_fraction": frac_b,
        "control_b_files_skipped": skipped,
        "by_stored_origin": _by_origin(files, lib, stored, included),
    }
    return result, checks


def _positive_controls() -> dict:
    out = {}
    for name, train, expected, tol in POSITIVE_CONTROLS:
        value = float(jnwb.isi_cv(np.asarray(train, dtype=float)))
        if math.isnan(expected):
            ok = math.isnan(value)
        else:
            ok = abs(value - expected) <= tol
        out[name] = {"value": None if math.isnan(value) else value, "pass": bool(ok)}
    return out


def _build_receipt(nwb_dir: pathlib.Path, seed: int, head: str, started: float) -> dict:
    files = _collect(nwb_dir)
    result, checks = _compare(files, seed)
    positive = _positive_controls()
    failed = [name for name, ok in checks.items() if not ok]
    failed += [f"positive_control:{name}" for name, c in positive.items() if not c["pass"]]
    result.update({"positive_controls": positive, "failed_checks": failed,
                   "verdict": "reproduced" if not failed else "not reproduced"})
    return {
        "question": QUESTION,
        "estimand": ESTIMAND,
        "tolerances": {"TOL": TOL, "REF_TOL": REF_TOL, "control_a_min_fraction": CONTROL_A_MIN,
                       "control_b_max_fraction": CONTROL_B_MAX, "positive_control_tol": POSITIVE_TOL},
        "seed": seed,
        "inputs": [f["meta"] for f in files],
        "result": result,
        "supersedes": SUPERSEDES,
        "provenance": {
            "head": head,
            "script_sha256": sha256_of(pathlib.Path(__file__).resolve()),
            "estimator_sha256": {"isi_cv": _xflip_receipt.estimator_sha256(jnwb.isi_cv)},
            "jnwb": {"version": jnwb.__version__, **dependency_sha256(ROOT)},
            "environment": {"python": platform.python_version(), "numpy": np.__version__,
                            "h5py": h5py.__version__},
            "seconds": round(time.time() - started, 1),
        },
    }


def _dirty_outside(out: pathlib.Path) -> list[str]:
    try:
        keep = out.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        keep = None
    # File by file: a new output folder would otherwise show as one untracked directory.
    lines = _git("status", "--porcelain", "--untracked-files=all").splitlines()
    return [line for line in lines if line[3:] != keep]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--nwb-dir", required=True, type=pathlib.Path,
                        help="directory holding the *.nwb units files")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="receipt path written by --write (default: %(default)s)")
    parser.add_argument("--write", action="store_true",
                        help="write the receipt to --out instead of printing it (clean tree only)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED,
                        help="seed of the control B permutations (default: %(default)s)")
    args = parser.parse_args(argv)
    started = time.time()
    if args.write:
        dirty = _dirty_outside(args.out)
        if dirty:
            print("refused: --write needs a clean tree apart from the output file:",
                  *dirty, sep="\n  ", file=sys.stderr)
            return 2
    head = _git("rev-parse", "HEAD").strip()
    try:
        receipt = _build_receipt(args.nwb_dir, args.seed, head, started)
    except Refusal as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(receipt, indent=2, allow_nan=False) + "\n"
    if args.write:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    verdict = receipt["result"]["verdict"]
    print(f"verdict: {verdict}", file=sys.stderr)
    return 0 if verdict == "reproduced" else 1


if __name__ == "__main__":
    sys.exit(main())
