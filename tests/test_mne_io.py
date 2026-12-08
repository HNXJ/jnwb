"""Tests for jnwb.mne core I/O, inspection, events, epoching, and bidirectional conversion."""

from __future__ import annotations

import datetime
import sys
from pathlib import Path

import numpy as np
import pytest

import jnwb
from jnwb.nwb_write import UndeclaredUnitError

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from tests.conftest import require_optional  # noqa: E402


def _make_raw(mne, *, n_ch=4, n_times=1000, fs_hz=500.0, first_samp=100, seed=11):
    rng = np.random.default_rng(seed)
    data = rng.normal(scale=1e-4, size=(n_ch, n_times))
    info = mne.create_info([f"ch{i}" for i in range(n_ch)], sfreq=fs_hz, ch_types="seeg")
    info.set_meas_date(datetime.datetime(2026, 5, 1, tzinfo=datetime.timezone.utc))
    info["bads"] = ["ch1"]
    with info._unlock():
        for i in range(n_ch):
            info["chs"][i]["loc"][:3] = [0.0, 0.0, 0.001 * (i + 1)]
    raw = mne.io.RawArray(data, info, first_samp=first_samp, verbose=False)
    raw.set_annotations(mne.Annotations(onset=[0.2, 0.8], duration=[0.05, 0.05], description=["A", "B"]))
    return raw, data


def test_inspect_get_data_events_epoch_and_projs(tmp_path):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    raw, data = _make_raw(mne)

    insp = jnwb.mne.inspect(raw)
    assert insp.kind == "raw"
    assert insp.sfreq_hz == 500.0
    assert insp.first_samp == 100
    assert insp.n_annotations == 2
    assert insp.bads == ("ch1",)

    view_uv = jnwb.mne.get_data(raw, start_s=0.2, stop_s=0.6, unit="uV", exclude_bads=True)
    assert view_uv.unit == "uV"
    assert view_uv.ch_names == ("ch0", "ch2", "ch3")
    np.testing.assert_allclose(view_uv.data, data[[0, 2, 3], 100:300] * 1e6, rtol=1e-12)

    with pytest.raises(UndeclaredUnitError):
        jnwb.mne.get_data(raw, unit="pV")

    ev_tbl = jnwb.mne.events(raw)
    assert ev_tbl.n_events == 2
    np.testing.assert_allclose(ev_tbl.onsets, [0.4, 1.0])

    epochs = jnwb.mne.epoch(raw, ev_tbl, tmin_s=-0.05, tmax_s=0.15)
    assert len(epochs) == 2

    with raw.info._unlock():
        raw.info["projs"] = [{"desc": "bad_proj", "active": False, "data": {}, "kind": 1, "explained_var": None}]
    with pytest.raises(ValueError, match="unapplied SSP projector"):
        jnwb.mne.get_data(raw)
    allowed = jnwb.mne.get_data(raw, allow_unapplied_projs=True)
    assert allowed.data.shape[0] == 3


def test_bidirectional_raw_epochs_evoked_and_lazy_from_nwb(tmp_path):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    raw, data = _make_raw(mne)
    nwb_path = tmp_path / "roundtrip.nwb"
    ev = np.array([[200, 0, 1], [400, 0, 2]], dtype=np.int64)

    rep = jnwb.mne.to_nwb(
        raw,
        dst=nwb_path,
        session_description="roundtrip",
        identifier="rt-01",
        events=ev,
        event_id={"stim": 1, "ctrl": 2},
    )
    assert rep.ok is True

    # Lazy from_nwb (preload=False) + picks
    lazy_raw = jnwb.mne.from_nwb(nwb_path, preload=False, picks=["ch0", "ch2"])
    assert lazy_raw.preload is False
    assert lazy_raw.first_samp == 100
    assert lazy_raw.ch_names == ["ch0", "ch2"]
    np.testing.assert_allclose(lazy_raw.get_data(), data[[0, 2]], rtol=1e-12)

    # Preloaded from_nwb preserves bads and annotations
    loaded_raw = jnwb.mne.from_nwb(nwb_path, preload=True)
    assert loaded_raw.info["bads"] == ["ch1"]
    assert len(loaded_raw.annotations) == 2
    np.testing.assert_allclose(loaded_raw.get_data(), data, rtol=1e-12)

    # Epochs & Evoked conversion
    ep = jnwb.mne.from_nwb(nwb_path, kind="epochs", table="trials", tmin_s=-0.05, tmax_s=0.1)
    assert len(ep) == 2
    ep_path = tmp_path / "ep.nwb"
    assert jnwb.mne.to_nwb(ep, dst=ep_path, session_description="ep", identifier="ep-01").ok is True

    evk = jnwb.mne.from_nwb(nwb_path, kind="evoked", table="trials", tmin_s=-0.05, tmax_s=0.1)
    evk_path = tmp_path / "evk.nwb"
    assert jnwb.mne.to_nwb(evk, dst=evk_path, session_description="evk", identifier="evk-01").ok is True


def test_from_nwb_refuses_irregular_timestamps_and_excludes_spikes(tmp_path):
    require_optional("mne", "JNWB_REQUIRE_MNE")
    import pynwb
    from pynwb.ecephys import ElectricalSeries

    nwb = pynwb.NWBFile(
        session_description="ts",
        identifier="ts-01",
        session_start_time=datetime.datetime(2026, 5, 2, tzinfo=datetime.timezone.utc),
    )
    dev = nwb.create_device(name="p")
    grp = nwb.create_electrode_group(name="g", description="d", location="V1", device=dev)
    for i in range(2):
        nwb.add_electrode(x=0.0, y=0.0, z=float(i), imp=1.0, location="V1", filtering="none", group=grp)
    reg = nwb.create_electrode_table_region([0, 1], "all")
    nwb.add_acquisition(ElectricalSeries(name="irreg", data=np.zeros((100, 2)), electrodes=reg, timestamps=np.arange(100) * 0.002))
    nwb.add_unit(spike_times=np.array([0.05, 0.1]))
    ts_path = tmp_path / "irreg.nwb"
    with pynwb.NWBHDF5IO(str(ts_path), "w") as io:
        io.write(nwb)

    with pytest.raises(jnwb.AcquisitionNotFoundError, match="constant sampling rate"):
        jnwb.mne.from_nwb(ts_path)


def test_lazy_from_nwb_picks_reads_only_requested_channels_from_hdf5(tmp_path, monkeypatch):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    import h5py

    raw, data = _make_raw(mne, n_ch=6, n_times=1000)
    nwb_path = tmp_path / "picks_slab.nwb"
    assert jnwb.mne.to_nwb(raw, dst=nwb_path, session_description="picks", identifier="pk-01").ok is True

    lazy_raw = jnwb.mne.from_nwb(nwb_path, preload=False, picks=["ch4", "ch1"])
    seen_keys = []
    orig_getitem = h5py.Dataset.__getitem__

    def spy_getitem(self, key):
        if self.name.endswith("/data"):
            seen_keys.append(key)
        return orig_getitem(self, key)

    monkeypatch.setattr(h5py.Dataset, "__getitem__", spy_getitem)
    got = lazy_raw.get_data()
    np.testing.assert_allclose(got, data[[4, 1]], rtol=1e-12)
    assert seen_keys, "expected HDF5 data reads"
    for key in seen_keys:
        assert isinstance(key, tuple) and len(key) == 2
        assert key[1] != slice(None), f"read all channels instead of picked slab: {key!r}"
