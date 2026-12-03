"""The isi_cv real-data receipt: the script's checks on synthetic units tables, and the committed receipt.

The synthetic tests write NWB-shaped units tables in tmp_path, run the script's main() in process,
and check each planted failure against the check that should catch it. The committed-receipt tests
read artifacts/benchmarks/realdata/isi_cv_recompute_receipt.json and fail when it is missing.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import math
import pathlib
import sys

import h5py
import numpy as np
import pytest

import jnwb

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath
from scripts import calibrate_xflip as xflip_receipt  # noqa: E402

SCRIPT = ROOT / "scripts" / "isi_cv_realdata_receipt.py"


def _load_script():
    """The script loaded from this checkout by path, so the copy under test is the one beside it."""
    spec = importlib.util.spec_from_file_location("isi_cv_realdata_receipt", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


receipt = _load_script()
RECEIPT = ROOT / "artifacts" / "benchmarks" / "realdata" / "isi_cv_recompute_receipt.json"
N_UNITS = 20
ID_OFFSET = 100  # unit ids are 100, 101, ...; an id is not an index, so argmax must map back
TOP_KEYS = {"question", "estimand", "tolerances", "seed", "inputs", "result", "supersedes",
            "provenance"}
INPUT_KEYS = {"file", "bytes", "identifier", "file_create_date", "isi_cv_attrs", "n_units",
              "datasets", "whole_file_hash"}
DATASET_NAMES = {"units/spike_times", "units/spike_times_index", "units/isi_cv", "units/id"}
RESULT_KEYS = {"n_files", "n_units", "n_included", "lib_nan_stored_finite", "stored_nan_lib_finite",
               "nan_disagreements", "both_nan", "max_abs_diff", "argmax", "ref_max_abs_diff",
               "ref_nan_pattern_matches", "control_a_fraction", "control_b_fraction",
               "control_b_files_skipped", "by_stored_origin", "positive_controls", "failed_checks",
               "verdict"}
PROVENANCE_KEYS = {"head", "script_sha256", "estimator_sha256", "jnwb", "environment", "seconds"}
FORBIDDEN_KEYS = {"jnwb_version", "jnwb_wavemap_commit"}


@pytest.fixture(autouse=True)
def fixed_git(monkeypatch):
    """The script reads HEAD and the tree state through git; fix both so the tests run in any checkout."""
    def fake(*args):
        return "" if args[:1] == ("status",) else "0" * 40 + "\n"
    monkeypatch.setattr(receipt, "_git", fake)


def _numpy_cv(train: np.ndarray, ddof: int = 1) -> float:
    isi = np.diff(np.sort(train))
    return float(isi.std(ddof=ddof) / isi.mean())


def _trains(seed: int, n_units: int = N_UNITS) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    trains = []
    for _ in range(n_units):
        n = int(rng.integers(50, 501))
        spikes = np.cumsum(rng.gamma(rng.uniform(0.5, 3.0), 0.02, size=n))
        trains.append(rng.permutation(spikes))  # stored in arbitrary order, as units tables may be
    return trains


def _write_units(path: pathlib.Path, trains, stored, *, identifier: str, drop=(), index=None,
                 duplicates=None) -> None:
    spike = np.concatenate(trains)
    end = np.cumsum([t.size for t in trains]).astype(np.int32) if index is None else index
    with h5py.File(path, "w") as f:
        f.attrs["identifier"] = identifier
        f.create_dataset("file_create_date",
                         data=np.array(["2026-12-02T00:00:00+00:00"], dtype=h5py.string_dtype()))
        units = f.create_group("units")
        if "spike_times" not in drop:
            units.create_dataset("spike_times", data=spike)
        if "spike_times_index" not in drop:
            units.create_dataset("spike_times_index", data=end)
        if "isi_cv" not in drop:
            ds = units.create_dataset("isi_cv", data=np.asarray(stored, dtype=float))
            ds.attrs["description"] = "coefficient of variation of the inter-spike intervals"
        if "id" not in drop:
            units.create_dataset("id", data=np.arange(len(trains), dtype=np.int64) + ID_OFFSET)
        if duplicates is not None:
            units.create_dataset("n_duplicate_spikes_removed", data=np.asarray(duplicates, dtype=np.int64))


def _corpus(root: pathlib.Path, *, ddof: int = 1, b_set=None, b_drop=(), b_index=None,
            extra_single_unit: bool = False) -> pathlib.Path:
    """Two synthetic units files, a.nwb and b.nwb; `b_*` alter b only. Stored values use `ddof`."""
    root.mkdir(parents=True, exist_ok=True)
    for seed, name in ((1, "a.nwb"), (2, "b.nwb")):
        trains = _trains(seed)
        stored = [_numpy_cv(t, ddof) for t in trains]
        if name == "b.nwb":
            for pos, value in (b_set or {}).items():
                stored[pos] = value
            _write_units(root / name, trains, stored, identifier=f"synthetic-{seed}",
                         drop=b_drop, index=b_index)
        else:
            _write_units(root / name, trains, stored, identifier=f"synthetic-{seed}")
    if extra_single_unit:
        train = _trains(3, n_units=1)
        _write_units(root / "c.nwb", train, [_numpy_cv(train[0])], identifier="synthetic-3")
    return root


def _run(capsys, argv):
    code = receipt.main(argv)
    captured = capsys.readouterr()
    return code, captured


def _keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key)
            yield from _keys(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _keys(value)


# --- A. synthetic, always run --------------------------------------------------------------------


def test_correct_stored_values_reproduce(tmp_path, capsys):
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb"))])
    assert code == 0, cap.err
    out = json.loads(cap.out)
    assert set(out) == TOP_KEYS
    assert set(out["provenance"]) == PROVENANCE_KEYS
    assert set(out["provenance"]["estimator_sha256"]) == {"isi_cv"}
    result = out["result"]
    assert set(result) == RESULT_KEYS
    assert result["verdict"] == "reproduced"
    assert result["failed_checks"] == []
    assert result["n_files"] == 2
    assert result["n_units"] == 2 * N_UNITS
    assert result["n_included"] == result["n_units"]
    assert result["max_abs_diff"] <= receipt.TOL
    assert result["ref_max_abs_diff"] <= receipt.REF_TOL
    assert result["control_a_fraction"] >= receipt.CONTROL_A_MIN
    assert result["control_b_fraction"] < receipt.CONTROL_B_MAX
    assert all(c["pass"] for c in result["positive_controls"].values())
    assert [i["file"] for i in out["inputs"]] == ["a.nwb", "b.nwb"]
    for item in out["inputs"]:
        assert set(item) == INPUT_KEYS
        assert item["whole_file_hash"] == "not computed (file sizes)"
        assert set(item["datasets"]) == DATASET_NAMES
        for entry in item["datasets"].values():
            assert set(entry) == {"shape", "dtype", "sha256"}
    assert out["inputs"][1]["identifier"] == "synthetic-2"
    assert out["inputs"][0]["file_create_date"] == "2026-12-02T00:00:00+00:00"
    assert out["inputs"][0]["isi_cv_attrs"] == {
        "description": "coefficient of variation of the inter-spike intervals"}
    assert out["inputs"][0]["datasets"]["units/isi_cv"]["dtype"] == "float64"


def test_stored_origin_splits_on_the_duplicate_count(tmp_path, capsys):
    """Without the duplicate-count column the origin is unknown; with it, units split by count > 0."""
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "plain"))])
    assert code == 0, cap.err
    assert json.loads(cap.out)["result"]["by_stored_origin"] == "unknown"

    root = tmp_path / "dup"
    root.mkdir()
    trains = _trains(5)
    stored = [_numpy_cv(t) for t in trains]
    stored[4] += 1e-6  # a recomputed unit that misses
    duplicates = [0] * N_UNITS
    duplicates[4] = duplicates[7] = 3
    _write_units(root / "a.nwb", trains, stored, identifier="synthetic-5", duplicates=duplicates)
    code, cap = _run(capsys, ["--nwb-dir", str(root)])
    assert code == 1
    origin = json.loads(cap.out)["result"]["by_stored_origin"]
    assert origin["conversion"]["n_units"] == N_UNITS - 2
    assert origin["conversion"]["max_abs_diff"] <= receipt.TOL
    assert origin["recomputed_after_duplicate_removal"]["n_units"] == 2
    assert origin["recomputed_after_duplicate_removal"]["max_abs_diff"] > 1e-7


def test_positive_controls_match_the_stated_values():
    """The four synthetic values, checked against jnwb.isi_cv directly rather than the script."""
    assert jnwb.isi_cv(np.array([0.0, 1.0, 2.0, 3.0])) == 0.0
    assert abs(jnwb.isi_cv(np.array([0.0, 1.0, 3.0])) - math.sqrt(2.0) / 3.0) <= 1e-15
    assert math.isnan(jnwb.isi_cv(np.array([0.0, 1.0])))
    assert math.isnan(jnwb.isi_cv(np.array([2.0, 2.0, 2.0])))
    controls = receipt._positive_controls()
    assert set(controls) == {"regular_train", "three_spikes_two_intervals", "two_spikes",
                             "zero_mean_interval"}
    assert all(c["pass"] for c in controls.values())
    assert controls["regular_train"]["value"] == 0.0
    assert controls["two_spikes"]["value"] is None


def test_perturbed_stored_value_fails_max_abs_diff(tmp_path, capsys):
    original = _numpy_cv(_trains(2)[3])
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb", b_set={3: original + 1e-6}))])
    assert code == 1
    result = json.loads(cap.out)["result"]
    assert "max_abs_diff" in result["failed_checks"]
    assert result["max_abs_diff"] == pytest.approx(1e-6, abs=1e-12)
    assert result["argmax"] == {"file": "b.nwb", "unit_id": ID_OFFSET + 3}
    assert result["verdict"] == "not reproduced"


def test_nan_stored_for_a_finite_cv_is_counted_as_a_disagreement(tmp_path, capsys):
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb", b_set={3: math.nan}))])
    assert code == 1
    result = json.loads(cap.out)["result"]
    assert result["stored_nan_lib_finite"] == 1
    assert result["lib_nan_stored_finite"] == 0
    assert result["nan_disagreements"] == 1
    assert "nan_disagreements" in result["failed_checks"]
    assert result["n_included"] + result["both_nan"] + result["nan_disagreements"] == result["n_units"]


def test_biased_variance_convention_fails_the_tolerance(tmp_path, capsys):
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb", ddof=0))])
    assert code == 1
    result = json.loads(cap.out)["result"]
    assert "max_abs_diff" in result["failed_checks"]
    assert "control_a_variance_convention" in result["failed_checks"]
    assert result["max_abs_diff"] > receipt.TOL
    assert result["control_a_fraction"] == 0.0


def test_single_unit_file_is_skipped_by_control_b(tmp_path, capsys):
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb", extra_single_unit=True))])
    assert code == 0, cap.err
    result = json.loads(cap.out)["result"]
    assert result["control_b_files_skipped"] == 1
    assert result["n_files"] == 3
    assert result["failed_checks"] == []


@pytest.mark.parametrize("drop, needle", [
    (("isi_cv",), "units/isi_cv"),
    (("spike_times",), "units/spike_times"),
    (("id",), "units/id"),
])
def test_missing_dataset_refuses_with_exit_2(tmp_path, capsys, drop, needle):
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb", b_drop=drop))])
    assert code == 2
    assert "b.nwb" in cap.err and needle in cap.err
    assert cap.out == ""


@pytest.mark.parametrize("case", ["non_monotonic", "last_not_total"])
def test_bad_index_refuses_with_exit_2(tmp_path, capsys, case):
    index = np.cumsum([t.size for t in _trains(2)]).astype(np.int32)
    if case == "non_monotonic":
        index[5], index[6] = index[6], index[5]
    else:
        index[-1] += 1
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb", b_index=index))])
    assert code == 2
    assert "units/spike_times_index" in cap.err
    assert cap.out == ""


def test_empty_directory_refuses_with_exit_2(tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    code, cap = _run(capsys, ["--nwb-dir", str(empty)])
    assert code == 2
    assert "no *.nwb file" in cap.err


def test_receipt_has_no_forbidden_key(tmp_path, capsys):
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb"))])
    assert code == 0, cap.err
    keys = set(_keys(json.loads(cap.out)))
    assert "verdict" in keys  # the scan reads the receipt, not an empty dict
    assert not FORBIDDEN_KEYS & keys


def test_write_refuses_a_dirty_tree(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(receipt, "_git", lambda *args: (
        " M jnwb/unit_quality.py\n" if args[:1] == ("status",) else "0" * 40 + "\n"))
    out = tmp_path / "receipt.json"
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb")), "--write", "--out", str(out)])
    assert code == 2
    assert not out.exists()
    assert "jnwb/unit_quality.py" in cap.err


def test_a_new_output_folder_does_not_count_as_dirty(tmp_path, monkeypatch):
    """In a real repository, the output file alone in a new untracked folder leaves the tree clean;
    any other untracked file beside it does not."""
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "tracked.txt").write_text("x\n")
    subprocess.run(["git", "-C", str(repo), "add", "tracked.txt"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "-m", "init"], check=True)
    monkeypatch.setattr(receipt, "ROOT", repo)
    monkeypatch.setattr(receipt, "_git", lambda *args: subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout)
    out = repo / "new" / "folder" / "receipt.json"
    out.parent.mkdir(parents=True)
    out.write_text("{}\n")
    assert receipt._dirty_outside(out) == []
    (out.parent / "other.json").write_text("{}\n")
    assert receipt._dirty_outside(out) == ["?? new/folder/other.json"]


def test_write_puts_the_receipt_on_disk_with_a_trailing_lf(tmp_path, capsys):
    out = tmp_path / "nested" / "receipt.json"
    code, cap = _run(capsys, ["--nwb-dir", str(_corpus(tmp_path / "nwb")), "--write", "--out", str(out)])
    assert code == 0, cap.err
    raw = out.read_bytes()
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    assert b"\r" not in raw
    assert json.loads(raw.decode("utf-8"))["result"]["verdict"] == "reproduced"


# --- B. committed receipt (a missing receipt fails) -----------------------------------------------


@functools.cache
def _committed() -> dict:
    return json.loads(RECEIPT.read_text(encoding="utf-8"))


def test_committed_receipt_reproduces():
    result = _committed()["result"]
    assert result["verdict"] == "reproduced"
    assert result["failed_checks"] == []


def test_committed_receipt_has_no_forbidden_key():
    assert not FORBIDDEN_KEYS & set(_keys(_committed()))


def test_committed_receipt_records_the_module_tolerances():
    assert _committed()["tolerances"] == {
        "TOL": receipt.TOL, "REF_TOL": receipt.REF_TOL,
        "control_a_min_fraction": receipt.CONTROL_A_MIN,
        "control_b_max_fraction": receipt.CONTROL_B_MAX,
        "positive_control_tol": receipt.POSITIVE_TOL}


def test_committed_receipt_counts_add_up():
    result = _committed()["result"]
    assert result["n_files"] == 22
    assert result["nan_disagreements"] == 0
    assert result["n_included"] + result["both_nan"] + result["nan_disagreements"] == result["n_units"]


def test_committed_receipt_tolerances_hold():
    result = _committed()["result"]
    assert result["max_abs_diff"] <= receipt.TOL
    assert result["ref_max_abs_diff"] <= receipt.REF_TOL
    assert result["ref_nan_pattern_matches"] is True
    # Values kept from the conversion and values recomputed after duplicate removal each match.
    origin = result["by_stored_origin"]
    assert set(origin) == {"conversion", "recomputed_after_duplicate_removal"}
    assert sum(o["n_units"] for o in origin.values()) == result["n_included"]
    assert all(o["n_units"] > 0 and o["max_abs_diff"] <= receipt.TOL for o in origin.values())


def test_committed_receipt_controls_hold():
    result = _committed()["result"]
    assert result["control_a_fraction"] >= receipt.CONTROL_A_MIN
    assert result["control_b_fraction"] < receipt.CONTROL_B_MAX
    assert set(result["positive_controls"]) == {
        "regular_train", "three_spikes_two_intervals", "two_spikes", "zero_mean_interval"}
    assert all(c["pass"] for c in result["positive_controls"].values())


def test_committed_receipt_inputs_are_hashed():
    inputs = _committed()["inputs"]
    assert len(inputs) == _committed()["result"]["n_files"]
    for item in inputs:
        assert set(item["datasets"]) == DATASET_NAMES, item["file"]
        for name, entry in item["datasets"].items():
            assert set(entry) == {"shape", "dtype", "sha256"}, (item["file"], name)
            assert len(entry["sha256"]) == 64, (item["file"], name)


def test_committed_receipt_pins_the_script_and_the_estimator():
    provenance = _committed()["provenance"]
    assert provenance["script_sha256"] == hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    assert provenance["estimator_sha256"]["isi_cv"] == xflip_receipt.estimator_sha256(jnwb.isi_cv)
