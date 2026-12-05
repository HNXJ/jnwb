"""Tests for jnwb.devour.from_arrays (19-33)."""

from __future__ import annotations

import datetime
import hashlib
import subprocess
import sys

import h5py
import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb._declarations import DECLARATIONS
from jnwb.nwb_write import AmbiguousMappingError, UndeclaredUnitError, WRITE_CATEGORY


def _channels(n: int = 3) -> list[dict[str, str]]:
    return [{"name": f"ch_{i}", "location": f"area_{i % 2}"} for i in range(n)]


def _base_kwargs(dst) -> dict:
    return {
        "fs_hz": 1000.0,
        "unit": "uV",
        "channels": _channels(3),
        "session_description": "synthetic devour array test",
        "identifier": "devour-test-01",
        "session_start_time": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        "dst": dst,
    }


def test_from_arrays_uv_round_trip_and_validate(tmp_path):
    dst = tmp_path / "out.nwb"
    raw = np.arange(60, dtype=np.float64).reshape(20, 3)
    report = jnwb.devour.from_arrays(raw, **_base_kwargs(dst))

    assert report.ok is True
    assert report.category == WRITE_CATEGORY == "write or create"
    assert report.dst == str(dst)
    assert report.dst_sha256 == hashlib.sha256(dst.read_bytes()).hexdigest()
    assert "pynwb" in report.provenance.environment
    assert "hdmf" in report.provenance.environment
    assert DECLARATIONS["jnwb.devour._arrays.from_arrays"].category == "convert to NWB"

    vrep = jnwb.verify_nwb(dst)
    assert vrep.ok is True
    val = jnwb.validate_nwb(
        dst, layers=("read", "pynwb_schema", "pynwb_core", "integrity")
    )
    assert val.ok is True

    ch0, fs = jnwb.acquisition_channel(dst, channel=0)
    assert fs == 1000.0
    np.testing.assert_allclose(ch0, raw[:, 0] * 1e-6)
    info = jnwb.inspect(dst)
    assert info["acquisitions"][0]["unit"] == "volts"
    assert info["acquisitions"][0]["rate_hz"] == 1000.0


def test_from_arrays_channel_by_time_square_and_containers(tmp_path):
    dst_cbt = tmp_path / "cbt.nwb"
    sq = np.arange(9, dtype=np.float64).reshape(3, 3)
    jnwb.devour.from_arrays(sq, layout="channel_by_time", **_base_kwargs(dst_cbt))
    with h5py.File(dst_cbt, "r") as handle:
        stored = handle["acquisition/raw/data"][:]
    np.testing.assert_allclose(stored, sq.T * 1e-6)

    for container in ("ecephys", "lfp"):
        dst_c = tmp_path / f"{container}.nwb"
        kwargs = _base_kwargs(dst_c)
        kwargs["container"] = container
        jnwb.devour.from_arrays(np.ones((10, 3)), **kwargs)
        assert jnwb.verify_nwb(dst_c).ok is True


def test_from_arrays_events_round_trip(tmp_path):
    dst = tmp_path / "events.nwb"
    events_df = pd.DataFrame(
        {"start_time": [0.1, 0.5, 1.2], "stop_time": [0.2, 0.6, 1.3], "codes": [1, 2, 1]}
    )
    jnwb.devour.from_arrays(np.ones((20, 3)), events=events_df, **_base_kwargs(dst))
    ev = jnwb.events(dst)
    np.testing.assert_allclose(ev.onsets, [0.1, 0.5, 1.2])
    assert list(ev.codes) == [1, 2, 1]
    onsets_code_1 = jnwb.event_onsets(dst, codes=1)
    np.testing.assert_allclose(onsets_code_1, [0.1, 1.2])

    dst_custom = tmp_path / "events_custom.nwb"
    events_list = [{"start_time": 0.25, "codes": "stim"}, {"start_time": 0.75, "codes": "ctrl"}]
    jnwb.devour.from_arrays(
        np.ones((20, 3)),
        events=events_list,
        events_table="stim_events",
        **_base_kwargs(dst_custom),
    )
    ev2 = jnwb.events(dst_custom, table="stim_events")
    np.testing.assert_allclose(ev2.onsets, [0.25, 0.75])
    assert list(ev2.codes) == ["stim", "ctrl"]


def test_from_arrays_refusals_write_nothing(tmp_path):
    data = np.ones((10, 3))

    for bad_unit in (None, "", "pA", "RELATIVE_PROXY"):
        dst = tmp_path / f"bad_unit_{bad_unit}.nwb"
        kw = _base_kwargs(dst)
        kw["unit"] = bad_unit
        with pytest.raises(UndeclaredUnitError):
            jnwb.devour.from_arrays(data, **kw)
        assert not dst.exists()

    for bad_channels in (
        [],
        [{"name": "c0", "location": ""}],
        [{"name": "", "location": "V1"}],
        [{"name": "c0"}],
    ):
        dst = tmp_path / "bad_ch.nwb"
        kw = _base_kwargs(dst)
        kw["channels"] = bad_channels
        with pytest.raises(ValueError):
            jnwb.devour.from_arrays(data, **kw)
        assert not dst.exists()

    dst_naive = tmp_path / "naive.nwb"
    kw_naive = _base_kwargs(dst_naive)
    kw_naive["session_start_time"] = datetime.datetime(2026, 1, 1)
    with pytest.raises(ValueError):
        jnwb.devour.from_arrays(data, **kw_naive)
    assert not dst_naive.exists()

    dst_sq = tmp_path / "square.nwb"
    with pytest.raises(AmbiguousMappingError):
        jnwb.devour.from_arrays(np.ones((3, 3)), **_base_kwargs(dst_sq))
    assert not dst_sq.exists()

    for bad_fs in (0.0, -100.0, np.nan, np.inf):
        dst = tmp_path / "bad_fs.nwb"
        kw = _base_kwargs(dst)
        kw["fs_hz"] = bad_fs
        with pytest.raises(ValueError):
            jnwb.devour.from_arrays(data, **kw)
        assert not dst.exists()

    bad_data = np.ones((10, 3))
    bad_data[0, 0] = np.nan
    dst_nan = tmp_path / "nan.nwb"
    with pytest.raises(ValueError):
        jnwb.devour.from_arrays(bad_data, **_base_kwargs(dst_nan))
    assert not dst_nan.exists()

    for ext in (".nii", ".nii.gz"):
        dst_nii = tmp_path / f"fmri{ext}"
        with pytest.raises(NotImplementedError, match="BIDS"):
            jnwb.devour.from_arrays(data, **_base_kwargs(dst_nii))
        assert not dst_nii.exists()

    dst_exists = tmp_path / "exists.nwb"
    dst_exists.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        jnwb.devour.from_arrays(data, **_base_kwargs(dst_exists))
    assert dst_exists.read_bytes() == b"keep"


def test_devour_is_lazy_on_import_jnwb():
    import os
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    if not env.get("JNWB_EXPECTED_PACKAGE_ROOT"):
        env["PYTHONPATH"] = str(repo_root)
    res = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, jnwb; assert 'jnwb.devour' not in sys.modules; "
            "fn = jnwb.devour.from_arrays; assert 'jnwb.devour' in sys.modules; "
            "assert callable(fn)",
        ],
        cwd=None if env.get("JNWB_EXPECTED_PACKAGE_ROOT") else str(repo_root),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
