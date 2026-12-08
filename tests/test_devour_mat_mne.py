"""Tests for jnwb.devour.from_mat and jnwb.devour.from_mne (19-34)."""

from __future__ import annotations

import datetime
import os
import subprocess
import sys
import types
from pathlib import Path

import h5py
import numpy as np
import pytest
from scipy.io import savemat

import jnwb
from jnwb._declarations import DECLARATIONS
from jnwb.nwb_write import UndeclaredUnitError, WRITE_CATEGORY
from jnwb.testing.ground_truth import GroundTruthSpec, build_ground_truth_nwb

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from tests.conftest import require_optional  # noqa: E402


def _gt_waveform(n_channels: int = 4, duration_s: float = 0.5, fs_hz: float = 500.0):
    spec = GroundTruthSpec(
        fs_hz=fs_hz,
        duration_s=duration_s,
        n_channels=n_channels,
        lfp_amplitude_v=1e-4,
    )
    nwb, _gt = build_ground_truth_nwb(spec, rng=42)
    data_tbc = np.asarray(nwb.acquisition["lfp"].data[:], dtype=np.float64)
    channels = [
        {"name": f"ch_{i}", "location": str(nwb.electrodes["location"][i])}
        for i in range(n_channels)
    ]
    return data_tbc, fs_hz, channels


def _base_meta(dst: Path) -> dict:
    return {
        "session_description": "synthetic mat/mne devour test",
        "identifier": "devour-mat-mne-01",
        "session_start_time": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        "dst": dst,
    }


def test_from_mat_v5_v73_bitwise_match_and_nested_keys(tmp_path):
    data_tbc, fs_hz, channels = _gt_waveform(n_channels=4, duration_s=0.2, fs_hz=500.0)
    data_cbt = data_tbc.T

    arr_dst = tmp_path / "from_arrays.nwb"
    v5_dst = tmp_path / "from_v5.nwb"
    v73_dst = tmp_path / "from_v73.nwb"
    v73_cbt_dst = tmp_path / "from_v73_cbt.nwb"

    jnwb.devour.from_arrays(
        data_tbc,
        fs_hz=fs_hz,
        unit="V",
        channels=channels,
        layout="time_by_channel",
        **_base_meta(arr_dst),
    )

    mat_v5 = tmp_path / "nested_v5.mat"
    savemat(mat_v5, {"rec": {"lfp": data_tbc}})
    rep_v5 = jnwb.devour.from_mat(
        mat_v5,
        data_key="rec.lfp",
        fs_hz=fs_hz,
        unit="V",
        channels=channels,
        layout="time_by_channel",
        **_base_meta(v5_dst),
    )
    assert rep_v5.ok is True
    assert rep_v5.category == WRITE_CATEGORY
    assert DECLARATIONS["jnwb.devour._mat.from_mat"].category == "convert to NWB"

    # MATLAB v7.3 stores 2-D arrays column-major, so HDF5 C-order holds data.T.
    mat_v73 = tmp_path / "nested_v73.mat"
    with h5py.File(mat_v73, "w") as handle:
        grp = handle.create_group("rec")
        grp.create_dataset("lfp", data=data_tbc.T)
    jnwb.devour.from_mat(
        mat_v73,
        data_key="rec/lfp",
        fs_hz=fs_hz,
        unit="V",
        channels=channels,
        layout="time_by_channel",
        **_base_meta(v73_dst),
    )

    mat_v73_cbt = tmp_path / "cbt_v73.mat"
    with h5py.File(mat_v73_cbt, "w") as handle:
        handle.create_dataset("lfp", data=data_cbt.T)
    jnwb.devour.from_mat(
        mat_v73_cbt,
        data_key="lfp",
        fs_hz=fs_hz,
        unit="V",
        channels=channels,
        layout="channel_by_time",
        **_base_meta(v73_cbt_dst),
    )

    with (
        h5py.File(arr_dst, "r") as f_arr,
        h5py.File(v5_dst, "r") as f_v5,
        h5py.File(v73_dst, "r") as f_v73,
        h5py.File(v73_cbt_dst, "r") as f_cbt,
    ):
        arr_vals = f_arr["acquisition/raw/data"][:]
        assert np.array_equal(arr_vals, f_v5["acquisition/raw/data"][:])
        assert np.array_equal(arr_vals, f_v73["acquisition/raw/data"][:])
        assert np.array_equal(arr_vals, f_cbt["acquisition/raw/data"][:])

    assert jnwb.verify_nwb(v5_dst).ok is True
    assert jnwb.verify_nwb(v73_dst).ok is True


def test_from_mat_concatenates_multiple_files_and_refuses_invalid(tmp_path):
    data_tbc, fs_hz, channels = _gt_waveform(n_channels=4, duration_s=0.2, fs_hz=500.0)
    mid = data_tbc.shape[0] // 2
    p1 = tmp_path / "part1.mat"
    p2 = tmp_path / "part2.mat"
    savemat(p1, {"lfp": data_tbc[:mid]})
    with h5py.File(p2, "w") as handle:
        handle.create_dataset("lfp", data=data_tbc[mid:].T)

    dst = tmp_path / "concat.nwb"
    jnwb.devour.from_mat(
        [p1, p2],
        data_key="lfp",
        fs_hz=fs_hz,
        unit="V",
        channels=channels,
        layout="time_by_channel",
        **_base_meta(dst),
    )
    ch0, out_fs = jnwb.acquisition_channel(dst, channel=0)
    assert out_fs == fs_hz
    np.testing.assert_array_equal(ch0, data_tbc[:, 0])

    for bad_nii in (tmp_path / "fmri.nii", tmp_path / "fmri.nii.gz"):
        with pytest.raises(NotImplementedError, match="BIDS"):
            jnwb.devour.from_mat(
                p1,
                data_key="lfp",
                fs_hz=fs_hz,
                unit="V",
                channels=channels,
                **{**_base_meta(bad_nii)},
            )
        with pytest.raises(NotImplementedError, match="BIDS"):
            jnwb.devour.from_mat(
                bad_nii,
                data_key="lfp",
                fs_hz=fs_hz,
                unit="V",
                channels=channels,
                **_base_meta(tmp_path / "never.nwb"),
            )

    with pytest.raises(KeyError):
        jnwb.devour.from_mat(
            p1,
            data_key="missing_key",
            fs_hz=fs_hz,
            unit="V",
            channels=channels,
            **_base_meta(tmp_path / "missing_key.nwb"),
        )


def test_from_mne_absent_subprocess_still_allows_arrays_and_mat(tmp_path):
    probe = tmp_path / "probe_no_mne.py"
    probe.write_text(
        "\n".join(
            [
                "import sys",
                "sys.modules['mne'] = None",
                "import jnwb",
                "assert callable(jnwb.devour.from_arrays)",
                "assert callable(jnwb.devour.from_mat)",
                "try:",
                "    jnwb.devour.from_mne(",
                "        None,",
                "        session_description='x',",
                "        identifier='id',",
                "        dst='out.nwb',",
                "    )",
                "except ImportError as exc:",
                "    assert 'pip install jnwb[devour]' in str(exc), str(exc)",
                "else:",
                "    raise AssertionError('expected ImportError')",
                "print('OK')",
            ]
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)
    res = subprocess.run(
        [sys.executable, str(probe)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=env,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "OK" in res.stdout


def _make_stub_mne():
    class BaseRaw:
        def __init__(self, data, sfreq, ch_names, ch_types, meas_date=None, chs=None):
            self._data = np.asarray(data, dtype=np.float64)
            self.ch_names = list(ch_names)
            self._ch_types = list(ch_types)
            self.info = {
                "sfreq": float(sfreq),
                "meas_date": meas_date,
                "chs": chs
                if chs is not None
                else [{"ch_name": n, "loc": np.full(12, np.nan)} for n in self.ch_names],
            }

        def _pick_indices(self, picks):
            if picks is None:
                return list(range(len(self.ch_names)))
            if isinstance(picks, slice):
                return list(range(*picks.indices(len(self.ch_names))))
            if isinstance(picks, str):
                return [self.ch_names.index(picks)]
            return [self.ch_names.index(p) if isinstance(p, str) else int(p) for p in picks]

        def get_channel_types(self, picks=None):
            return [self._ch_types[i] for i in self._pick_indices(picks)]

        def get_data(self, picks=None):
            return self._data[self._pick_indices(picks)]

    class BaseEpochs:
        pass

    class Evoked:
        pass

    stub_io = types.SimpleNamespace(BaseRaw=BaseRaw)
    return types.SimpleNamespace(io=stub_io, BaseEpochs=BaseEpochs, Evoked=Evoked)


def test_from_mne_stub_round_trip_picks_events_and_refusals(tmp_path, monkeypatch):
    stub_mne = _make_stub_mne()
    monkeypatch.setitem(sys.modules, "mne", stub_mne)

    data_tbc, fs_hz, channels = _gt_waveform(n_channels=4, duration_s=0.4, fs_hz=500.0)
    meas_dt = datetime.datetime(2026, 2, 1, tzinfo=datetime.timezone.utc)
    chs_with_loc = [
        {"ch_name": ch["name"], "location": ch["location"]} for ch in channels
    ]
    raw = stub_mne.io.BaseRaw(
        data_tbc.T,
        sfreq=fs_hz,
        ch_names=[ch["name"] for ch in channels],
        ch_types=["eeg", "seeg", "ecog", "eeg"],
        meas_date=meas_dt,
        chs=chs_with_loc,
    )

    dst = tmp_path / "mne_stub.nwb"
    events = np.array([[10, 0, 1], [50, 0, 2], [100, 0, 1]], dtype=np.int64)
    rep = jnwb.devour.from_mne(
        raw,
        session_description="stub mne round-trip",
        identifier="stub-mne-01",
        dst=dst,
        events=events,
        event_id={"stim": 1, "ctrl": 2},
    )
    assert rep.ok is True
    assert rep.category == WRITE_CATEGORY
    assert DECLARATIONS["jnwb.devour._mne.from_mne"].category == "convert to NWB"
    assert jnwb.verify_nwb(dst).ok is True

    ch1, out_fs = jnwb.acquisition_channel(dst, channel=1)
    assert out_fs == fs_hz
    np.testing.assert_allclose(ch1, data_tbc[:, 1], rtol=1e-12, atol=0.0)

    ev = jnwb.events(dst)
    np.testing.assert_allclose(ev.onsets, [10 / fs_hz, 50 / fs_hz, 100 / fs_hz])

    # Mixed volt + stim channels: refuse without picks, succeed with picks narrowing to volt.
    mixed_data = np.vstack([data_tbc.T, np.ones((1, data_tbc.shape[0]))])
    mixed_raw = stub_mne.io.BaseRaw(
        mixed_data,
        sfreq=fs_hz,
        ch_names=[ch["name"] for ch in channels] + ["STIM"],
        ch_types=["eeg", "eeg", "eeg", "eeg", "stim"],
        meas_date=meas_dt,
        chs=chs_with_loc + [{"ch_name": "STIM", "location": "trigger"}],
    )
    with pytest.raises(UndeclaredUnitError):
        jnwb.devour.from_mne(
            mixed_raw,
            session_description="mixed",
            identifier="mixed-01",
            dst=tmp_path / "mixed_fail.nwb",
        )
    picks_dst = tmp_path / "mixed_picks.nwb"
    jnwb.devour.from_mne(
        mixed_raw,
        picks=["ch_0", "ch_2"],
        session_description="picked",
        identifier="picked-01",
        dst=picks_dst,
    )
    picked_ch, _ = jnwb.acquisition_channel(picks_dst, channel=1)
    np.testing.assert_allclose(picked_ch, data_tbc[:, 2], rtol=1e-12, atol=0.0)

    # Refusals: BaseEpochs, Evoked, non-BaseRaw, missing location, .nii/.nii.gz.
    for bad_obj in (stub_mne.BaseEpochs(), stub_mne.Evoked(), object()):
        with pytest.raises(TypeError):
            jnwb.devour.from_mne(
                bad_obj,
                session_description="bad type",
                identifier="bad-type",
                session_start_time=meas_dt,
                dst=tmp_path / "bad_type.nwb",
            )

    no_loc_raw = stub_mne.io.BaseRaw(
        data_tbc.T,
        sfreq=fs_hz,
        ch_names=[ch["name"] for ch in channels],
        ch_types=["eeg"] * 4,
        meas_date=meas_dt,
    )
    with pytest.raises(ValueError, match="location"):
        jnwb.devour.from_mne(
            no_loc_raw,
            session_description="no loc",
            identifier="no-loc",
            dst=tmp_path / "no_loc.nwb",
        )

    with pytest.raises(NotImplementedError, match="BIDS"):
        jnwb.devour.from_mne(
            raw,
            session_description="nii",
            identifier="nii-01",
            dst=tmp_path / "out.nii.gz",
        )


def test_from_mne_real_mne_round_trip_and_epochs_refusal(tmp_path):
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    data_tbc, fs_hz, channels = _gt_waveform(n_channels=3, duration_s=0.4, fs_hz=500.0)
    info = mne.create_info(
        ch_names=[ch["name"] for ch in channels],
        sfreq=fs_hz,
        ch_types="eeg",
    )
    info.set_meas_date(datetime.datetime(2026, 3, 1, tzinfo=datetime.timezone.utc))
    raw = mne.io.RawArray(data_tbc.T, info)

    dst = tmp_path / "real_mne.nwb"
    rep = jnwb.devour.from_mne(
        raw,
        channels=channels,
        session_description="real mne round-trip",
        identifier="real-mne-01",
        dst=dst,
    )
    assert rep.ok is True
    assert jnwb.verify_nwb(dst).ok is True
    ch0, out_fs = jnwb.acquisition_channel(dst, channel=0)
    assert out_fs == fs_hz
    np.testing.assert_allclose(ch0, data_tbc[:, 0], rtol=1e-12, atol=0.0)

    events = np.array([[20, 0, 1], [60, 0, 1]], dtype=np.int64)
    epochs = mne.Epochs(raw, events, event_id={"stim": 1}, tmin=0.0, tmax=0.1, baseline=None)
    with pytest.raises(TypeError):
        jnwb.devour.from_mne(
            epochs,
            channels=channels,
            session_description="epochs",
            identifier="epochs-01",
            dst=tmp_path / "epochs.nwb",
        )


def test_from_mne_ten_interop_contracts_and_streaming_memory(tmp_path):
    import tracemalloc
    import h5py

    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    fs_hz = 500.0
    n_ch, n_times = 4, 400
    rng = np.random.default_rng(7)
    data = rng.normal(scale=1e-4, size=(n_ch, n_times))
    info = mne.create_info(["ch0", "ch1", "ch2", "STIM"], sfreq=fs_hz, ch_types=["seeg", "eeg", "seeg", "stim"])
    info.set_meas_date(datetime.datetime(2026, 4, 1, tzinfo=datetime.timezone.utc))
    info["bads"] = ["ch1"]
    with info._unlock():
        for i in range(3):
            info["chs"][i]["loc"][:3] = [0.001 * (i + 1), 0.002 * (i + 1), 0.003 * (i + 1)]
    raw = mne.io.RawArray(data, info, first_samp=150, verbose=False)
    raw.set_annotations(mne.Annotations(onset=[0.1, 0.4], duration=[0.05, 0.1], description=["stim", "resp"]))

    # 1. Duplicate picks & bool mask / type-string picks
    with pytest.raises(ValueError, match="duplicate"):
        jnwb.devour.from_mne(raw, picks=[0, 0], session_description="dup", identifier="dup", dst=tmp_path / "dup.nwb")

    # 2. Unapplied proj refusal
    proj = mne.Projection(kind=1, active=False, desc="avg", data={"col_names": ["ch0", "ch1", "ch2"], "row_names": None, "data": np.ones((1, 3)) / np.sqrt(3), "ncol": 3, "nrow": 1})
    raw.add_proj(proj)
    with pytest.raises(ValueError, match="unapplied SSP projector"):
        jnwb.devour.from_mne(raw, picks="seeg", session_description="proj", identifier="proj", dst=tmp_path / "proj.nwb")
    raw.del_proj(0)

    # 3. Type-string / bool-mask picks, first_samp, codes, ch_type, bad, coord_frame, annotations, provenance
    dst = tmp_path / "contracts.nwb"
    ev = np.array([[160, 0, 1], [220, 0, 2]], dtype=np.int64)
    rep = jnwb.devour.from_mne(
        raw,
        picks=[True, True, True, False],
        session_description="contracts",
        identifier="contracts-01",
        dst=dst,
        events=ev,
        event_id={"A": 1, "B": 2},
    )
    assert rep.ok is True
    assert rep.provenance.parameters["first_samp"] == 150
    assert rep.provenance.parameters["mne_version"] == mne.__version__
    assert rep.provenance.parameters["n_annotations"] == 2
    assert rep.lineage.source_type == "mne.RawArray"

    with h5py.File(dst, "r") as h5f:
        assert float(h5f["acquisition/raw/starting_time"][()]) == pytest.approx(150 / fs_hz)
        assert "codes" in h5f["intervals/trials"]
        assert "annotations" in h5f["intervals"]
        assert "ch_type" in h5f["general/extracellular_ephys/electrodes"]
        assert "bad" in h5f["general/extracellular_ephys/electrodes"]
        assert "coord_frame" in h5f["general/extracellular_ephys/electrodes"]

    # 4. Bounded-memory chunked streaming on preload=False (B03 < 45 MiB for 32 ch x 120 s x 1 kHz)
    n_stream_ch, n_stream_t = 32, 120_000
    fif_path = tmp_path / "stream_raw.fif"
    stream_info = mne.create_info([f"E{i}" for i in range(n_stream_ch)], sfreq=1000.0, ch_types="seeg")
    stream_info.set_meas_date(datetime.datetime(2026, 4, 2, tzinfo=datetime.timezone.utc))
    with stream_info._unlock():
        for i in range(n_stream_ch):
            stream_info["chs"][i]["loc"][:3] = [0.0, 0.0, 0.001 * (i + 1)]
    mne.io.RawArray(np.zeros((n_stream_ch, n_stream_t), dtype=np.float64), stream_info, verbose=False).save(
        fif_path, overwrite=True, verbose=False
    )
    lazy_raw = mne.io.read_raw_fif(fif_path, preload=False, verbose=False)
    tracemalloc.start()
    try:
        stream_dst = tmp_path / "stream_out.nwb"
        rep_stream = jnwb.devour.from_mne(
            lazy_raw,
            session_description="stream b03",
            identifier="stream-b03",
            dst=stream_dst,
            verify=False,
        )
        _curr, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert rep_stream.ok is True
    assert peak_bytes < 45 * 1024 * 1024, f"peak={peak_bytes / (1024 * 1024):.2f} MiB >= 45 MiB"
