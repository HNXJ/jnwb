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

    # Epochs & Evoked conversion preserve event_id, integer codes, and code filtering
    ep = jnwb.mne.from_nwb(nwb_path, kind="epochs", table="trials", tmin_s=-0.05, tmax_s=0.1, preload=True)
    assert len(ep) == 2
    assert ep.event_id == {"stim": 1, "ctrl": 2}
    assert ep.events[:, 2].tolist() == [1, 2]
    ep_ctrl = jnwb.mne.from_nwb(
        nwb_path, kind="epochs", table="trials", tmin_s=-0.05, tmax_s=0.1, codes=[2], preload=True
    )
    assert len(ep_ctrl) == 1
    assert ep_ctrl.events[:, 2].tolist() == [2]
    with pytest.raises(ValueError, match="matched no events"):
        jnwb.mne.from_nwb(
            nwb_path, kind="epochs", table="trials", tmin_s=-0.05, tmax_s=0.1, codes=[999]
        )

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


def test_annotation_first_samp_parity_and_numeric_epoch_codes(tmp_path):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    import pynwb

    raw, _ = _make_raw(mne, first_samp=100, fs_hz=500.0)
    nwb_path = tmp_path / "ann_parity.nwb"
    ev = np.array([[200, 0, 10], [400, 0, 20]], dtype=np.int64)
    assert jnwb.mne.to_nwb(
        raw, dst=nwb_path, session_description="ann", identifier="ann-01", events=ev
    ).ok is True

    with pynwb.NWBHDF5IO(str(nwb_path), "r") as io:
        nwb = io.read()
        ann_df = nwb.intervals["annotations"].to_dataframe()
        np.testing.assert_allclose(ann_df["start_time"].to_numpy(), raw.annotations.onset, rtol=1e-12)

    loaded = jnwb.mne.from_nwb(nwb_path, preload=True)
    np.testing.assert_allclose(loaded.annotations.onset, raw.annotations.onset, rtol=1e-12)
    np.testing.assert_allclose(loaded.annotations.duration, raw.annotations.duration, rtol=1e-12)
    assert list(loaded.annotations.description) == list(raw.annotations.description)

    # Numeric-only events without event_label preserve distinct integer codes.
    ep_num = jnwb.mne.from_nwb(nwb_path, kind="epochs", table="trials", tmin_s=-0.05, tmax_s=0.1)
    assert ep_num.events[:, 2].tolist() == [10, 20]

    # Raw with meas_date=None + explicit session_start_time
    raw_no_meas = raw.copy()
    raw_no_meas.set_meas_date(None)
    raw_no_meas.set_annotations(mne.Annotations(onset=[0.2, 0.8], duration=[0.05, 0.05], description=["A", "B"]))
    nwb_no_meas = tmp_path / "ann_no_meas.nwb"
    assert jnwb.mne.to_nwb(
        raw_no_meas,
        dst=nwb_no_meas,
        session_description="ann2",
        identifier="ann-02",
        session_start_time=datetime.datetime(2026, 5, 1, tzinfo=datetime.timezone.utc),
    ).ok is True
    loaded2 = jnwb.mne.from_nwb(nwb_no_meas, preload=True)
    np.testing.assert_allclose(loaded2.annotations.onset, raw_no_meas.annotations.onset, rtol=1e-12)


def test_3d_coords_montage_units_missing_nan_and_1d_series(tmp_path):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    import pynwb
    from pynwb.ecephys import ElectricalSeries

    raw, _ = _make_raw(mne, n_ch=3, n_times=200, fs_hz=500.0)
    with raw.info._unlock():
        raw.info["chs"][0]["loc"][:3] = [0.0, 0.0, 0.0]
        raw.info["chs"][1]["loc"][:3] = [0.0, 0.0, 0.001]
        raw.info["chs"][2]["loc"][:3] = [0.0, 0.0, 0.002]

    # Passing channels=[...] still merges x,y,z + coord_units="m" from raw.info["chs"]
    nwb_path = tmp_path / "coords.nwb"
    ch_meta = [{"name": f"ch{i}", "location": "V1"} for i in range(3)]
    assert jnwb.mne.to_nwb(
        raw, dst=nwb_path, session_description="coords", identifier="co-01", channels=ch_meta
    ).ok is True

    with pytest.warns(UserWarning, match="coord_frame"):
        loaded = jnwb.mne.from_nwb(nwb_path, preload=True)
    for i in range(3):
        np.testing.assert_allclose(loaded.info["chs"][i]["loc"][:3], raw.info["chs"][i]["loc"][:3], rtol=1e-12)
    # Unknown coord_frame does not fabricate a 'head' DigMontage, while chs loc[:3] are preserved
    assert loaded.get_montage() is None

    # NWB with missing coords -> NaN (not 0.0), rel_x/rel_y/rel_z + um scaling, and 1D ElectricalSeries
    nwb_um = pynwb.NWBFile(
        session_description="um",
        identifier="um-01",
        session_start_time=datetime.datetime(2026, 5, 3, tzinfo=datetime.timezone.utc),
    )
    dev = nwb_um.create_device(name="p")
    grp = nwb_um.create_electrode_group(name="g", description="d", location="V1", device=dev)
    nwb_um.add_electrode_column(name="label", description="lbl")
    nwb_um.add_electrode_column(name="rel_x", description="rx")
    nwb_um.add_electrode_column(name="rel_y", description="ry")
    nwb_um.add_electrode_column(name="rel_z", description="rz")
    nwb_um.add_electrode(x=np.nan, y=np.nan, z=np.nan, rel_x=0.0, rel_y=0.0, rel_z=100.0, imp=1.0, location="V1", filtering="none", group=grp, label="E0")
    nwb_um.add_electrode(x=np.nan, y=np.nan, z=np.nan, rel_x=np.nan, rel_y=np.nan, rel_z=np.nan, imp=1.0, location="V1", filtering="none", group=grp, label="E1")
    reg = nwb_um.create_electrode_table_region([0, 1], "all")
    nwb_um.add_acquisition(ElectricalSeries(name="lfp", data=np.zeros((100, 2)), electrodes=reg, rate=500.0))
    um_path = tmp_path / "um.nwb"
    with pynwb.NWBHDF5IO(str(um_path), "w") as io:
        io.write(nwb_um)

    with pytest.warns(UserWarning, match="coord_units"):
        jnwb.mne.from_nwb(um_path, preload=True)
    raw_um = jnwb.mne.from_nwb(um_path, coord_units="um", preload=True)
    assert raw_um.ch_names == ["E0", "E1"]
    np.testing.assert_allclose(raw_um.info["chs"][0]["loc"][:3], [0.0, 0.0, 1e-4], rtol=1e-12)
    assert np.all(np.isnan(raw_um.info["chs"][1]["loc"][:3]))

    # 1D ElectricalSeries
    nwb_1d = pynwb.NWBFile(
        session_description="1d",
        identifier="1d-01",
        session_start_time=datetime.datetime(2026, 5, 3, tzinfo=datetime.timezone.utc),
    )
    dev1 = nwb_1d.create_device(name="p")
    grp1 = nwb_1d.create_electrode_group(name="g", description="d", location="V1", device=dev1)
    nwb_1d.add_electrode(x=0.0, y=0.0, z=0.001, imp=1.0, location="V1", filtering="none", group=grp1)
    reg1 = nwb_1d.create_electrode_table_region([0], "one")
    nwb_1d.add_acquisition(ElectricalSeries(name="lfp1d", data=np.arange(50, dtype=np.float64), electrodes=reg1, rate=500.0))
    path_1d = tmp_path / "one_d.nwb"
    with pynwb.NWBHDF5IO(str(path_1d), "w") as io:
        io.write(nwb_1d)
    for pre in (False, True):
        r1 = jnwb.mne.from_nwb(path_1d, preload=pre)
        np.testing.assert_allclose(r1.get_data(), np.arange(50, dtype=np.float64)[None, :], rtol=1e-12)


def test_inspect_closes_file_handle_and_dead_conversion_report_removed(tmp_path, monkeypatch):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    assert not hasattr(jnwb.mne, "ConversionReport")

    raw, _ = _make_raw(mne, n_ch=2, n_times=100, fs_hz=500.0)
    fif_path = tmp_path / "sample_raw.fif"
    raw.save(str(fif_path), overwrite=True, verbose=False)

    closed = []
    orig_close = mne.io.BaseRaw.close

    def spy_close(self):
        closed.append(True)
        return orig_close(self)

    monkeypatch.setattr(mne.io.BaseRaw, "close", spy_close)
    insp = jnwb.mne.inspect(fif_path)
    assert insp.kind == "raw"
    assert len(closed) >= 1


def test_nwb_backed_raw_caches_h5f_and_roundtrips_units_invalid_times_metadata_evoked(tmp_path, monkeypatch):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    import h5py
    import pandas as pd
    import pynwb
    from pynwb.ecephys import ElectricalSeries

    # 1. _NWBBackedRaw caches h5py.File across multiple reads and closes cleanly
    raw, data = _make_raw(mne, n_ch=4, n_times=1000, fs_hz=500.0)
    raw.set_annotations(
        mne.Annotations(onset=[0.2, 0.5], duration=[0.05, 0.1], description=["A", "BAD_artifact"])
    )
    nwb_path = tmp_path / "cached_h5.nwb"
    assert jnwb.mne.to_nwb(raw, dst=nwb_path, session_description="cache", identifier="ch-01").ok is True

    open_count = 0
    orig_h5 = h5py.File

    def spy_h5(*args, **kwargs):
        nonlocal open_count
        open_count += 1
        return orig_h5(*args, **kwargs)

    lazy_raw = jnwb.mne.from_nwb(nwb_path, preload=False)
    monkeypatch.setattr(h5py, "File", spy_h5)
    seg1 = lazy_raw.get_data(start=0, stop=200)
    seg2 = lazy_raw.get_data(start=200, stop=400)
    assert open_count == 1, f"expected 1 cached h5py.File open, got {open_count}"
    np.testing.assert_allclose(seg1, data[:, :200], rtol=1e-12)
    np.testing.assert_allclose(seg2, data[:, 200:400], rtol=1e-12)
    lazy_raw.close()
    monkeypatch.undo()

    # BAD_* annotation -> nwb.invalid_times -> BAD_* annotation round-trip
    with pynwb.NWBHDF5IO(str(nwb_path), "r") as io:
        nwb_in = io.read()
        assert nwb_in.invalid_times is not None and len(nwb_in.invalid_times) == 1
    assert any(d.upper().startswith("BAD") for d in lazy_raw.annotations.description)

    # 2. mV / uV ElectricalSeries scale to SI Volts
    for unit_name, factor in (("mV", 1e-3), ("uV", 1e-6)):
        nwb_u = pynwb.NWBFile(
            session_description="unit",
            identifier=f"u-{unit_name}",
            session_start_time=datetime.datetime(2026, 5, 4, tzinfo=datetime.timezone.utc),
        )
        dev = nwb_u.create_device(name="p")
        grp = nwb_u.create_electrode_group(name="g", description="d", location="V1", device=dev)
        nwb_u.add_electrode(x=0.0, y=0.0, z=0.001, imp=1.0, location="V1", filtering="none", group=grp)
        reg = nwb_u.create_electrode_table_region([0], "one")
        vals = np.arange(100, dtype=np.float64).reshape(100, 1)
        nwb_u.add_acquisition(
            ElectricalSeries(name="lfp", data=vals, electrodes=reg, rate=500.0)
        )
        u_path = tmp_path / f"unit_{unit_name}.nwb"
        with pynwb.NWBHDF5IO(str(u_path), "w") as io:
            io.write(nwb_u)
        with h5py.File(u_path, "r+") as h5f:
            h5f["acquisition/lfp/data"].attrs["unit"] = unit_name
        r_u = jnwb.mne.from_nwb(u_path, preload=False)
        np.testing.assert_allclose(r_u.get_data(), vals.T * factor, rtol=1e-12)
        r_u.close()

    # 3. Epochs preload=False, epochs.metadata + tmin round-trip, and Evoked direct round-trip
    ev = np.array([[200, 0, 1], [500, 0, 2]], dtype=np.int64)
    meta = pd.DataFrame({"cond": ["std", "odd"], "rt": [0.25, 0.31]})
    ep = jnwb.mne.epoch(
        raw, ev, tmin_s=-0.05, tmax_s=0.1, event_id={"stim": 1, "ctrl": 2}, metadata=meta
    )
    ep_path = tmp_path / "ep_meta.nwb"
    assert jnwb.mne.to_nwb(ep, dst=ep_path, session_description="ep", identifier="ep-m1").ok is True
    ep_rt = jnwb.mne.from_nwb(ep_path, kind="epochs")
    assert ep_rt.tmin == pytest.approx(ep.tmin)
    assert ep_rt.metadata is not None
    assert list(ep_rt.metadata["cond"]) == ["std", "odd"]
    np.testing.assert_allclose(ep_rt.get_data(), ep.get_data(), rtol=1e-12)

    ep_lazy = jnwb.mne.from_nwb(nwb_path, kind="epochs", table="annotations", tmin_s=-0.05, tmax_s=0.1, preload=False)
    assert ep_lazy.preload is False

    evk = ep.average()
    evk_path = tmp_path / "evk_rt.nwb"
    assert jnwb.mne.to_nwb(evk, dst=evk_path, session_description="evk", identifier="evk-rt").ok is True
    evk_rt = jnwb.mne.from_nwb(evk_path, kind="evoked")
    assert evk_rt.nave == pytest.approx(evk.nave)
    assert evk_rt.tmin == pytest.approx(evk.tmin)
    np.testing.assert_allclose(evk_rt.data, evk.data, rtol=1e-12)


def test_to_mne_tfr_and_from_mne_tfr_roundtrip():
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    rng = np.random.default_rng(17)
    data = rng.normal(scale=1e-4, size=(4, 500))
    info = mne.create_info([f"ch{i}" for i in range(4)], sfreq=500.0, ch_types="seeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    freqs = np.array([10.0, 20.0, 40.0])
    tfr = jnwb.mne.compute_tfr(raw, freqs, n_cycles=5.0)

    mne_cpx = jnwb.mne.to_mne_tfr(tfr, info, kind="complex")
    assert isinstance(mne_cpx, mne.time_frequency.AverageTFRArray)
    back = jnwb.mne.from_mne_tfr(mne_cpx)
    np.testing.assert_allclose(back.z, tfr.z, rtol=1e-12)
    assert not back.coi_mask.any()
    assert back.normalization == "unknown"

    mne_pwr = jnwb.mne.to_mne_tfr(tfr, info, kind="power")
    with pytest.raises(ValueError, match="allow_real_power=True"):
        jnwb.mne.from_mne_tfr(mne_pwr)
    back_pwr = jnwb.mne.from_mne_tfr(mne_pwr, allow_real_power=True)
    np.testing.assert_allclose(back_pwr.power, tfr.power, rtol=1e-12)

    ev = np.array([[100, 0, 1], [300, 0, 1]], dtype=np.int64)
    epochs = jnwb.mne.epoch(raw, ev, tmin_s=0.0, tmax_s=0.2)
    acc = jnwb.mne.compute_tfr(epochs, freqs, n_cycles=5.0, streaming=True)
    with pytest.warns(RuntimeWarning, match="variable per-bin trial counts"):
        mne_acc = jnwb.mne.to_mne_tfr(acc, info, kind="power", freqs=freqs, times=epochs.times)
    assert isinstance(mne_acc, mne.time_frequency.AverageTFRArray)
    assert mne_acc.nave == 2
    np.testing.assert_allclose(mne_acc.data, acc.power(), rtol=1e-12)

    from jnwb.tfr_accumulator import TFRAccumulator
    acc_unif = TFRAccumulator(shape=(4, 3, len(epochs.times)))
    for _ in range(5):
        acc_unif.add_trial(np.ones((4, 3, len(epochs.times)), dtype=np.complex128))
    mne_unif = jnwb.mne.to_mne_tfr(acc_unif, info, kind="power", freqs=freqs, times=epochs.times)
    assert mne_unif.nave == 5


def test_nwb_backed_raw_thread_safe_and_deepcopy_while_open(tmp_path):
    """F8: _NWBBackedRaw supports concurrent threaded reads and copy.deepcopy while open."""
    import copy
    import datetime
    from concurrent.futures import ThreadPoolExecutor

    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    rng = np.random.default_rng(88)
    info = mne.create_info([f"ch{i}" for i in range(4)], sfreq=500.0, ch_types="seeg")
    raw = mne.io.RawArray(rng.normal(scale=1e-4, size=(4, 1000)), info, verbose=False)
    nwb_path = tmp_path / "concurrent.nwb"
    assert (
        jnwb.mne.to_nwb(
            raw,
            dst=nwb_path,
            session_description="f8",
            identifier="f8-1",
            session_start_time=datetime.datetime(2026, 5, 4, tzinfo=datetime.timezone.utc),
            channels=[{"name": f"ch{i}", "location": "V1"} for i in range(4)],
        ).ok
        is True
    )

    backed = jnwb.mne.from_nwb(nwb_path, preload=False)
    try:
        ref = backed.get_data()
        with ThreadPoolExecutor(max_workers=4) as ex:
            slices = list(ex.map(lambda s: backed.get_data(start=s, stop=s + 200), [0, 200, 400, 600]))
        np.testing.assert_allclose(np.concatenate(slices, axis=1), ref[:, :800], rtol=1e-12)
        cloned = copy.deepcopy(backed)
        try:
            np.testing.assert_allclose(cloned.get_data(), ref, rtol=1e-12)
        finally:
            cloned.close()
    finally:
        backed.close()


def test_from_nwb_rejects_inf_scaling_and_mismatched_channel_conversion(tmp_path):
    """Red-first check for 32-04: mne.from_nwb rejects +-Inf scaling and mismatched channel_conversion."""
    import h5py
    import mne

    info = mne.create_info(ch_names=["ch0", "ch1", "ch2"], sfreq=250.0, ch_types="seeg")
    raw = mne.io.RawArray(np.ones((3, 100), dtype=np.float64) * 1e-4, info, verbose=False)
    path = tmp_path / "bad_scale.nwb"
    assert jnwb.mne.to_nwb(
        raw,
        dst=path,
        session_description="bad_scale",
        identifier="bs-1",
        session_start_time=datetime.datetime(2026, 5, 4, tzinfo=datetime.timezone.utc),
        channels=[{"name": f"ch{i}", "location": "V1"} for i in range(3)],
    ).ok

    with h5py.File(path, "r+") as f:
        series_name = next(iter(f["acquisition"].keys()))
        f[f"acquisition/{series_name}/data"].attrs["conversion"] = np.inf
    for preload in (True, False):
        with pytest.raises(ValueError, match="non-finite conversion"):
            jnwb.mne.from_nwb(path, preload=preload)

    with h5py.File(path, "r+") as f:
        f[f"acquisition/{series_name}/data"].attrs["conversion"] = 1.0
        f[f"acquisition/{series_name}"].create_dataset("channel_conversion", data=np.array([1.0, 2.0]))
    for preload in (True, False):
        with pytest.raises(ValueError, match="channel_conversion"):
            jnwb.mne.from_nwb(path, preload=preload)


def test_extract_electrode_metadata_ch_type_null_nan_blank_falls_back_to_seeg():
    """Red-first check: None, NaN, and blank strings in df['ch_type'] fall back to 'seeg'."""
    from types import SimpleNamespace

    import pandas as pd

    from jnwb.mne._convert import _extract_electrode_metadata

    df = pd.DataFrame(
        {
            "channel_name": ["c0", "c1", "c2", "c3", "c4", "c5"],
            "ch_type": pd.Series([None, np.nan, pd.NA, "", "   ", "EEG"], dtype=object),
        }
    )
    region = SimpleNamespace(to_dataframe=lambda: df)
    series = SimpleNamespace(electrodes=region)

    _, ch_types, _, _, _ = _extract_electrode_metadata(None, series, n_ch=6)
    assert ch_types == ["seeg", "seeg", "seeg", "seeg", "seeg", "eeg"]


