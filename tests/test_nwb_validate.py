"""Probes for jnwb.nwb_validate: layered NWB validation (read, pynwb schema, installed core schema,
integrity, NWB Inspector, DANDI) on small files written with pynwb."""

from __future__ import annotations

import sys
import warnings
from datetime import datetime, timezone
from types import SimpleNamespace

import h5py
import numpy as np
import pytest
from pynwb import NWBHDF5IO, NWBFile
from pynwb.ecephys import ElectricalSeries
from pynwb.file import Subject
from pynwb.misc import Units

import jnwb
from jnwb import NWBValidationReport, validate_nwb
from jnwb.nwb_validate import ValidationLayer


def _make_nwb(path, *, n_units=3):
    nwb = NWBFile(
        session_description="synthetic validation fixture", identifier="fixture-1",
        session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc), experimenter=["Doe, Jane"],
        lab="lab", institution="inst", session_id="s1",
        subject=Subject(subject_id="sub1", species="Macaca mulatta", sex="M", age="P5Y",
                        description="fixture subject"))
    dev = nwb.create_device(name="probe_dev", description="d", manufacturer="m")
    grp = nwb.create_electrode_group(name="probeA", description="g", location="V1", device=dev)
    for i in range(4):
        nwb.add_electrode(x=0.0, y=float(i), z=0.0, imp=1.0, location="V1", filtering="none",
                          group=grp, group_name="probeA")
    region = nwb.create_electrode_table_region(region=[0, 1, 2, 3], description="all")
    nwb.add_acquisition(ElectricalSeries(
        name="raw", data=np.zeros((20, 4), dtype="f4"), electrodes=region, rate=1000.0,
        conversion=1.0))
    nwb.units = Units(name="units", description="fixture units", resolution=1 / 30000.0)
    for u in range(n_units):
        nwb.add_unit(spike_times=0.0123 + 0.5 * np.arange(2 + u, dtype="f8"), id=u)
    with NWBHDF5IO(str(path), "w") as io:
        io.write(nwb)


def test_symbols_are_public():
    for name in ("validate_nwb", "NWBValidationReport"):
        assert name in jnwb.__all__ and hasattr(jnwb, name)


def test_clean_file_passes_every_layer_that_runs(tmp_path):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    rep = validate_nwb(p)
    assert isinstance(rep, NWBValidationReport) and all(isinstance(x, ValidationLayer) for x in rep.layers)
    assert [x.name for x in rep.layers] == list(jnwb.nwb_validate.LAYERS)
    for name in ("read", "pynwb_schema", "pynwb_core", "integrity"):
        assert rep.layer(name).status == "pass", rep.layer(name).messages
    assert rep.ok
    for name in ("nwbinspector", "dandi"):
        assert rep.layer(name).status in ("pass", "skipped"), rep.layer(name).messages
    assert rep.versions["pynwb"]


def test_dandi_ready_needs_the_dandi_layer_to_have_run(tmp_path, monkeypatch):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    monkeypatch.setitem(sys.modules, "dandi", None)       # import dandi -> ImportError
    rep = validate_nwb(p)
    assert rep.layer("dandi").status == "skipped" and "not installed" in rep.layer("dandi").detail
    assert rep.ok and not rep.complete and not rep.dandi_ready


def test_dandi_ready_true_when_dandi_runs_clean(tmp_path):
    pytest.importorskip("dandi")
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    rep = validate_nwb(p, layers=("read", "pynwb_schema", "pynwb_core", "dandi"))
    assert rep.layer("dandi").status == "pass", rep.layer("dandi").messages
    assert rep.dandi_ready


def test_missing_subject_fails_the_dandi_layer(tmp_path):
    pytest.importorskip("dandi")
    p = tmp_path / "nosubject.nwb"
    _make_nwb(p)
    with h5py.File(p, "r+") as f:
        del f["general/subject"]
    rep = validate_nwb(p, layers=("dandi",))
    assert rep.layer("dandi").status == "fail" and rep.layer("dandi").n_errors >= 1
    assert not rep.dandi_ready and not rep.ok


def test_ragged_index_defect_fails_the_integrity_layer(tmp_path):
    p = tmp_path / "bad_index.nwb"
    _make_nwb(p)
    with h5py.File(p, "r+") as f:
        idx = f["units/spike_times_index"]
        idx[...] = np.array([2, 1, 6], dtype=idx.dtype)       # not monotonic, wrong end
    rep = validate_nwb(p, layers=("integrity",))
    lay = rep.layer("integrity")
    assert lay.status == "fail" and "spike_times_index" in lay.messages[0]
    assert not rep.ok


def test_integrity_layer_reports_what_check_ragged_indices_reports(tmp_path, monkeypatch):
    # the layer delegates the index rules to check_ragged_indices instead of restating them
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    calls = []
    bad = SimpleNamespace(column="spike_times", ok=False, monotonic=True, nonnegative=True,
                          ends_at_data_len=True, length_fits=True, offset_bug="detected")

    def fake(path, **kw):
        calls.append(path)
        return SimpleNamespace(columns=(bad,), unlisted_ragged_columns=())

    monkeypatch.setattr(jnwb.nwb_integrity, "check_ragged_indices", fake)
    lay = validate_nwb(p, layers=("integrity",)).layer("integrity")
    assert calls, "check_ragged_indices was not called"
    assert lay.status == "fail" and "offset_bug=detected" in lay.messages[0]


def test_missing_nwbinspector_skips_its_layer_and_is_not_a_pass(tmp_path, monkeypatch):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    monkeypatch.setitem(sys.modules, "nwbinspector", None)  # import nwbinspector -> ImportError
    rep = validate_nwb(p, layers=("read", "nwbinspector"))
    lay = rep.layer("nwbinspector")
    assert lay.status == "skipped" and "not installed" in lay.detail
    assert not rep.complete


def test_electrode_region_outside_table_fails_the_integrity_layer(tmp_path):
    p = tmp_path / "bad_region.nwb"
    _make_nwb(p)
    with h5py.File(p, "r+") as f:
        f["acquisition/raw/electrodes"][...] = np.array([0, 1, 2, 9], dtype="i8")
    lay = validate_nwb(p, layers=("integrity",)).layer("integrity")
    assert lay.status == "fail" and "outside electrodes table" in lay.messages[0]


def test_repeated_electrode_row_in_a_region_is_allowed(tmp_path):
    # one column per unit, several units on one electrode
    p = tmp_path / "dup.nwb"
    _make_nwb(p)
    with h5py.File(p, "r+") as f:
        f["acquisition/raw/electrodes"][...] = np.array([0, 0, 1, 1], dtype="i8")
    assert validate_nwb(p, layers=("integrity",)).layer("integrity").status == "pass"


def test_units_electrode_region_outside_table_fails_the_integrity_layer(tmp_path):
    # the layer documents every electrode region, and units is where most of them sit
    p = tmp_path / "bad_units_region.nwb"
    _make_nwb(p)
    with h5py.File(p, "r+") as f:
        assert "electrodes" not in f["units"]  # the fixture builds no units region
        ds = f["units"].create_dataset("electrodes", data=np.array([0, 1, 9], dtype="i8"))
        ds.attrs["neurodata_type"] = "DynamicTableRegion"
    lay = validate_nwb(p, layers=("integrity",)).layer("integrity")
    assert lay.status == "fail"
    assert "/units/electrodes: rows 0..9 outside electrodes table of 4 rows" in lay.messages


def test_an_empty_layer_selection_is_refused_not_read_as_clean(tmp_path):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    with pytest.raises(ValueError, match="empty"):
        validate_nwb(p, layers=())


def test_unreadable_file_fails_read_without_raising(tmp_path):
    p = tmp_path / "junk.nwb"
    p.write_bytes(b"not an hdf5 file")
    rep = validate_nwb(p, layers=("read", "pynwb_schema"))
    assert rep.layer("read").status == "fail" and not rep.ok


def test_argument_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        validate_nwb(tmp_path / "missing.nwb")
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    with pytest.raises(ValueError, match="unknown layers"):
        validate_nwb(p, layers=("read", "nope"))
    with pytest.raises(KeyError):
        validate_nwb(p, layers=("read",)).layer("dandi")


def test_summary_names_every_layer(tmp_path):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    s = validate_nwb(p, layers=("read", "integrity")).summary()
    assert "read" in s and "integrity" in s and "dandi_ready=False" in s


def test_report_version_is_the_source_version_not_the_installed_one(tmp_path, monkeypatch):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    real = jnwb.nwb_validate._version
    monkeypatch.setattr(jnwb.nwb_validate, "_version",
                        lambda dist: "0.0.1" if dist == "jnwb" else real(dist))
    assert validate_nwb(p, layers=("read",)).versions["jnwb"] == jnwb.__version__


def test_read_layer_counts_the_warnings_the_read_emits(tmp_path):
    p = tmp_path / "squeezed.nwb"
    _make_nwb(p)
    with h5py.File(p, "r+") as f:
        f.attrs["probe_attr"] = np.array([b"x"])     # one length-1 array attribute: one warning per read
        del f["general/devices/probe_dev"].attrs["manufacturer"]   # else hdmf's own DeprecationWarning adds one
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        jnwb.read_nwb(p)
    assert len(caught) == 1, [str(w.message) for w in caught]   # the fixture must emit one warning
    lay = validate_nwb(p, layers=("read",)).layer("read")
    assert lay.status == "pass" and lay.n_warnings == 1, lay.messages


def test_layers_and_validation_layer_are_public(tmp_path):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    assert jnwb.LAYERS is jnwb.nwb_validate.LAYERS
    assert jnwb.ValidationLayer is jnwb.nwb_validate.ValidationLayer
    assert "LAYERS" in jnwb.__all__ and "ValidationLayer" in jnwb.__all__
    rep = validate_nwb(p)
    assert rep.layers, "the fixture report carries no layers"
    for lay in rep.layers:
        assert isinstance(lay, jnwb.ValidationLayer) and lay.name in jnwb.LAYERS


def test_nwbinspector_layer_classifies_critical_as_fail_and_best_practice_as_warnings(
    tmp_path, monkeypatch
):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)

    def _msg(importance, check_name="check_x", text="detail"):
        return SimpleNamespace(
            importance=SimpleNamespace(name=importance),
            check_function_name=check_name,
            object_type="Units",
            object_name="units",
            message=text,
        )

    fake_mod = SimpleNamespace(
        inspect_nwbfile=lambda nwbfile_path: [
            _msg("CRITICAL", "check_crit", "bad field"),
            _msg("BEST_PRACTICE_VIOLATION", "check_bp", "style note"),
        ]
    )
    monkeypatch.setitem(sys.modules, "nwbinspector", fake_mod)
    rep_fail = validate_nwb(p, layers=("nwbinspector",))
    lay_fail = rep_fail.layer("nwbinspector")
    assert lay_fail.status == "fail" and lay_fail.n_errors == 1 and lay_fail.n_warnings == 1
    assert not rep_fail.ok

    fake_mod.inspect_nwbfile = lambda nwbfile_path: [
        _msg("BEST_PRACTICE_VIOLATION", "check_bp", "style note"),
        _msg("BEST_PRACTICE_SUGGESTION", "check_sug", "optional note"),
    ]
    rep_pass = validate_nwb(p, layers=("nwbinspector",))
    lay_pass = rep_pass.layer("nwbinspector")
    assert lay_pass.status == "pass" and lay_pass.n_errors == 0 and lay_pass.n_warnings == 2
    assert rep_pass.ok


def test_integrity_warns_on_default_and_fails_strict_for_volts_unit_scale_contradiction(tmp_path):
    """JNWB-030: ElectricalSeries declaring 'volts' with microvolt-scale samples (~200)."""
    p = tmp_path / "scale_bad.nwb"
    _make_nwb(p)
    rng = np.random.default_rng(30)
    with h5py.File(p, "r+") as f:
        ds = f["acquisition/raw/data"]
        ds[...] = (200.0 * rng.normal(size=ds.shape)).astype(ds.dtype)
        ds.attrs["unit"] = "volts"
        ds.attrs["conversion"] = 1.0

    # Default stays backward compatible (pass with warning, no inferred rescaling)
    rep_default = validate_nwb(p, layers=("integrity",))
    lay_default = rep_default.layer("integrity")
    assert lay_default.status == "pass"
    assert lay_default.n_warnings >= 1
    assert any("volts" in m and "does not infer a gain" in m for m in lay_default.messages)

    # Strict explicit ceiling fails the integrity layer
    rep_strict = validate_nwb(p, layers=("integrity",), max_plausible_volts=0.05)
    lay_strict = rep_strict.layer("integrity")
    assert lay_strict.status == "fail" and lay_strict.n_errors >= 1
    assert not rep_strict.ok
    assert any("/acquisition/raw" in m and "0.05" in m for m in lay_strict.messages)


def test_integrity_accepts_properly_scaled_volts_electrical_series(tmp_path):
    p = tmp_path / "scale_ok.nwb"
    _make_nwb(p)
    rng = np.random.default_rng(31)
    with h5py.File(p, "r+") as f:
        ds = f["acquisition/raw/data"]
        ds[...] = (200.0 * rng.normal(size=ds.shape)).astype(ds.dtype)
        ds.attrs["unit"] = "volts"
        ds.attrs["conversion"] = 1e-6  # physical p95 ~ 4e-4 V

    rep = validate_nwb(p, layers=("integrity",), max_plausible_volts=0.05)
    lay = rep.layer("integrity")
    assert lay.status == "pass" and lay.n_errors == 0 and lay.n_warnings == 0


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf"), True])
def test_validate_nwb_rejects_invalid_max_plausible_volts(tmp_path, bad):
    p = tmp_path / "ok.nwb"
    _make_nwb(p)
    with pytest.raises(ValueError, match="max_plausible_volts"):
        validate_nwb(p, layers=("integrity",), max_plausible_volts=bad)

