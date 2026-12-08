"""Bidirectional NWB <-> MNE-Python conversion (``from_nwb`` and ``to_nwb``)."""

from __future__ import annotations

import datetime
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd

from jnwb.devour._mne_impl import _to_nwb_impl
from jnwb.mne._io import (
    _import_mne,
    _resolve_picks_mne,
)
from jnwb.nwb_events import events as jnwb_events
from jnwb.nwb_inspect import (
    AMBIGUOUS_LAYOUT,
    AmbiguousLayoutError,
    CHANNEL_BY_TIME,
    TIME_BY_CHANNEL,
    _electrical_series_from_acquisition,
    _pynwb_channel_count,
    _require_valid_rate,
    _resolve_layout,
    _resolve_series_container,
    _series_object_unit,
    _starting_time_s,
    resolve_acquisition,
)
from jnwb.nwb_io import nwb_read_io
from jnwb.nwb_write import MutationReport, UndeclaredUnitError

_SUPPORTED_NWB_UNITS = frozenset({"volts", "v", "volt"})


def to_nwb(
    obj: Any,
    *,
    dst: str | Path,
    session_description: str,
    identifier: str,
    session_start_time: datetime.datetime | None = None,
    channels: Any = None,
    picks: Any = None,
    series_name: str = "raw",
    container: str = "acquisition",
    events: Any = None,
    event_id: Mapping[str, int] | None = None,
    events_table: str = "trials",
    overwrite: bool = False,
    verify: bool = True,
    allow_unapplied_projs: bool = False,
    chunk_samples: int = 16384,
) -> MutationReport:
    """Convert an MNE ``BaseRaw``, ``BaseEpochs``, or ``Evoked`` object into an NWB file."""
    return _to_nwb_impl(
        obj,
        dst=dst,
        session_description=session_description,
        identifier=identifier,
        session_start_time=session_start_time,
        channels=channels,
        picks=picks,
        series_name=series_name,
        container=container,
        events=events,
        event_id=event_id,
        events_table=events_table,
        overwrite=overwrite,
        verify=verify,
        allow_unapplied_projs=allow_unapplied_projs,
        chunk_samples=chunk_samples,
    )


def _scale_block_physical(
    block: np.ndarray,
    conversion: float | None,
    channel_conversion: np.ndarray | None,
    offset: float | None,
) -> np.ndarray:
    out = np.asarray(block, dtype=np.float64)
    if conversion is not None and not np.isnan(conversion) and conversion != 1.0:
        out = out * conversion
    if channel_conversion is not None:
        out = out * channel_conversion[:, None]
    if offset is not None and not np.isnan(offset) and offset != 0.0:
        out = out + offset
    return out


def _make_nwb_backed_raw_cls(mne: Any) -> type:
    class _NWBBackedRaw(mne.io.BaseRaw):
        def __init__(self, info: Any, extra: dict[str, Any], first_samp: int, n_times: int) -> None:
            super().__init__(
                info,
                preload=False,
                first_samps=[first_samp],
                last_samps=[first_samp + n_times - 1],
                filenames=[extra["filename"]],
                raw_extras=[extra],
                verbose=False,
            )

        def _read_segment_file(self, data, idx, fi, start, stop, cals, mult):
            extra = self._raw_extras[fi]
            layout = extra["layout"]
            ds_path = extra["h5_path"]
            s0 = start - extra["first_samp"]
            s1 = stop - extra["first_samp"]
            ch_indices = extra.get("ch_indices")
            ch_conv = extra["channel_conversion"]
            if ch_indices is not None:
                ch_arr = np.asarray(ch_indices, dtype=np.intp)
                if ch_arr.size == 0:
                    block = np.empty((0, s1 - s0), dtype=np.float64)
                else:
                    uniq, inv = np.unique(ch_arr, return_inverse=True)
                    ch_sel = uniq.tolist()
                    with h5py.File(extra["filename"], "r") as h5f:
                        ds = h5f[ds_path]
                        raw_chunk = ds[s0:s1, ch_sel] if layout == TIME_BY_CHANNEL else ds[ch_sel, s0:s1]
                    block = np.asarray(raw_chunk.T if layout == TIME_BY_CHANNEL else raw_chunk, dtype=np.float64)
                    if ch_conv is not None:
                        ch_conv = ch_conv[uniq]
                    block = _scale_block_physical(block, extra["conversion"], ch_conv, extra["offset"])
                    if inv.size != uniq.size or not np.array_equal(inv, np.arange(uniq.size)):
                        block = block[inv]
            else:
                with h5py.File(extra["filename"], "r") as h5f:
                    ds = h5f[ds_path]
                    raw_chunk = ds[s0:s1, :] if layout == TIME_BY_CHANNEL else ds[:, s0:s1]
                block = np.asarray(raw_chunk.T if layout == TIME_BY_CHANNEL else raw_chunk, dtype=np.float64)
                block = _scale_block_physical(block, extra["conversion"], ch_conv, extra["offset"])
            if mult is not None:
                data[:] = mult @ block
            else:
                data[:] = block[idx] * cals

    return _NWBBackedRaw


def _extract_electrode_metadata(nwb: Any, series: Any, n_ch: int) -> tuple[list[str], list[str], list[str], np.ndarray]:
    region = getattr(series, "electrodes", None)
    ch_names = [f"ch_{i}" for i in range(n_ch)]
    ch_types = ["seeg"] * n_ch
    bads: list[str] = []
    locs = np.zeros((n_ch, 3), dtype=np.float64)
    if region is None:
        return ch_names, ch_types, bads, locs
    df = region.to_dataframe()
    if "channel_name" in df.columns:
        ch_names = [str(v) for v in df["channel_name"].tolist()]
    if "ch_type" in df.columns:
        ch_types = [str(v).lower() or "seeg" for v in df["ch_type"].tolist()]
    if "bad" in df.columns:
        bads = [ch_names[i] for i, flag in enumerate(df["bad"].tolist()) if bool(flag)]
    for axis_i, col in enumerate(("x", "y", "z")):
        if col in df.columns:
            vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
            locs[:, axis_i] = np.where(np.isfinite(vals), vals, 0.0)
    return ch_names, ch_types, bads, locs


def _nwb_annotations_to_mne(nwb: Any, mne: Any, starting_time_s: float) -> Any | None:
    intervals = getattr(nwb, "intervals", None) or {}
    ann_tbl = intervals.get("annotations")
    if ann_tbl is None or len(ann_tbl) == 0:
        return None
    df = ann_tbl.to_dataframe()
    onsets = np.asarray(df["start_time"], dtype=np.float64) - starting_time_s
    stops = np.asarray(df["stop_time"], dtype=np.float64) if "stop_time" in df.columns else onsets + starting_time_s
    durations = np.maximum(0.0, stops - np.asarray(df["start_time"], dtype=np.float64))
    descs = [str(v) for v in df["codes"].tolist()] if "codes" in df.columns else ["event"] * len(onsets)
    return mne.Annotations(onset=onsets, duration=durations, description=descs)


def from_nwb(
    path_or_nwb: str | Path | Any,
    *,
    name: str | None = None,
    kind: str = "raw",
    picks: Any = None,
    preload: bool = False,
    table: str | None = None,
    tmin_s: float | None = None,
    tmax_s: float | None = None,
    code_column: str | None = None,
    codes: Sequence[Any] | None = None,
) -> Any:
    """Load an NWB ``ElectricalSeries`` into an MNE ``BaseRaw``, ``BaseEpochs``, or ``Evoked``."""
    if kind not in ("raw", "epochs", "evoked"):
        raise ValueError(f"kind must be 'raw', 'epochs', or 'evoked', got {kind!r}")
    if kind in ("epochs", "evoked") and (tmin_s is None or tmax_s is None):
        raise ValueError(f"kind={kind!r} requires explicit tmin_s and tmax_s")
    mne = _import_mne()

    def _build(nwb: Any) -> Any:
        acq_name = resolve_acquisition(nwb, name)
        container = _resolve_series_container(nwb, acq_name)
        series = _electrical_series_from_acquisition(container, acq_name)
        unit = (_series_object_unit(series) or "").strip().lower()
        if unit not in _SUPPORTED_NWB_UNITS:
            raise UndeclaredUnitError(
                f"Series '{acq_name}' declares unit {unit!r}, which is not Volts; cannot load as MNE"
            )
        fs_hz = _require_valid_rate(series, acq_name)
        shape = series.data.shape
        n_elec = _pynwb_channel_count(series)
        layout, _ = _resolve_layout(shape, n_elec, getattr(series, "neurodata_type", None))
        if layout == AMBIGUOUS_LAYOUT:
            raise AmbiguousLayoutError(f"Ambiguous data layout {shape} for series '{acq_name}'")
        n_times, n_ch = (int(shape[0]), int(shape[1])) if layout == TIME_BY_CHANNEL else (int(shape[1]), int(shape[0]))
        ch_names, ch_types, bads, locs = _extract_electrode_metadata(nwb, series, n_ch)
        info = mne.create_info(ch_names=ch_names, sfreq=fs_hz, ch_types=ch_types)
        info["bads"] = bads
        if getattr(nwb, "session_start_time", None) is not None:
            info.set_meas_date(nwb.session_start_time.astimezone(datetime.timezone.utc))
        with info._unlock():
            for i in range(n_ch):
                info["chs"][i]["loc"][:3] = locs[i]
        t0_s = _starting_time_s(series) or 0.0
        first_samp = int(round(t0_s * fs_hz))
        conv = getattr(series, "conversion", None)
        conv_f = None if conv is None else float(conv)
        cc_raw = getattr(series, "channel_conversion", None)
        cc_arr = None if cc_raw is None else np.asarray(cc_raw[:], dtype=np.float64).ravel()
        off = getattr(series, "offset", None)
        off_f = None if off is None else float(off)

        can_lazy = (not preload) and isinstance(path_or_nwb, (str, Path)) and hasattr(series.data, "name")
        if can_lazy:
            ch_indices = None
            if picks is not None:
                ch_indices = _resolve_picks_mne(
                    type("_InfoCarrier", (), {"ch_names": ch_names, "info": info})(),
                    picks,
                    exclude_bads=False,
                    mne=mne,
                )
                info = mne.pick_info(info, ch_indices, copy=True)
            cls = _make_nwb_backed_raw_cls(mne)
            raw_obj = cls(
                info,
                {
                    "filename": str(Path(path_or_nwb)),
                    "h5_path": str(series.data.name),
                    "layout": layout,
                    "conversion": conv_f,
                    "channel_conversion": cc_arr,
                    "offset": off_f,
                    "ch_indices": ch_indices,
                    "first_samp": first_samp,
                },
                first_samp,
                n_times,
            )
        else:
            arr = np.asarray(series.data[:], dtype=np.float64)
            block = arr.T if layout == TIME_BY_CHANNEL else arr
            block = _scale_block_physical(block, conv_f, cc_arr, off_f)
            raw_obj = mne.io.RawArray(block, info, first_samp=first_samp, verbose=False)
            if picks is not None:
                raw_obj = raw_obj.pick(picks)

        ann = _nwb_annotations_to_mne(nwb, mne, t0_s)
        if ann is not None:
            raw_obj.set_annotations(ann)
        if kind == "raw":
            return raw_obj
        ev_tbl = jnwb_events(nwb, table=table, code_column=code_column)
        if codes is not None:
            want = set(codes)
            keep = [i for i, c in enumerate(ev_tbl.codes or ()) if c in want]
            from dataclasses import replace

            ev_tbl = replace(
                ev_tbl,
                onsets=ev_tbl.onsets[keep],
                codes=[ev_tbl.codes[i] for i in keep] if ev_tbl.codes is not None else None,
                stop_times=ev_tbl.stop_times[keep] if ev_tbl.stop_times is not None else None,
            )
        from jnwb.mne._io import epoch as mne_epoch

        epochs_obj = mne_epoch(raw_obj, ev_tbl, tmin_s=float(tmin_s), tmax_s=float(tmax_s), preload=True)
        return epochs_obj.average() if kind == "evoked" else epochs_obj

    if isinstance(path_or_nwb, (str, Path)):
        with nwb_read_io(path_or_nwb) as io:
            return _build(io.read())
    return _build(path_or_nwb)
