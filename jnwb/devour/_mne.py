"""MNE-Python ``BaseRaw`` to NWB conversion."""

from __future__ import annotations

import datetime
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from jnwb.devour._arrays import (
    _check_dst_format,
    _is_nonempty_text,
    _normalize_channels,
    _validate_finite_float,
    _validate_session_start_time,
    from_arrays,
)
from jnwb.nwb_write import MutationReport, UndeclaredUnitError

_VOLT_CHANNEL_TYPES = frozenset({"eeg", "seeg", "ecog", "dbs", "emg", "eog", "ecg"})


def _import_mne() -> Any:
    try:
        import mne
    except ImportError as exc:
        raise ImportError(
            "jnwb.devour.from_mne requires mne; install with `pip install jnwb[devour]`"
        ) from exc
    return mne


def _validate_mne_raw(raw: Any, mne: Any) -> None:
    if isinstance(raw, mne.io.BaseRaw):
        return
    ep_type = getattr(mne, "BaseEpochs", None)
    ev_type = getattr(mne, "Evoked", None)
    if (ep_type is not None and isinstance(raw, ep_type)) or (
        ev_type is not None and isinstance(raw, ev_type)
    ):
        raise TypeError(
            f"from_mne accepts mne.io.BaseRaw only; {type(raw).__name__} is not supported"
        )
    raise TypeError(f"from_mne requires mne.io.BaseRaw, got {type(raw).__name__}")


def _resolve_single_pick(item: Any, ch_names: list[str]) -> int:
    if isinstance(item, str):
        if item not in ch_names:
            raise ValueError(f"unknown channel in picks: {item!r}")
        return ch_names.index(item)
    if isinstance(item, (int, np.integer)) and not isinstance(item, bool):
        idx = int(item)
        if idx < 0:
            idx += len(ch_names)
        if not 0 <= idx < len(ch_names):
            raise ValueError(f"channel index {item!r} out of range for {len(ch_names)} channels")
        return idx
    raise TypeError(f"unsupported pick entry type: {type(item).__name__}")


def _resolve_picks_indices(ch_names: list[str], picks: Any) -> list[int]:
    if picks is None:
        return list(range(len(ch_names)))
    if isinstance(picks, slice):
        indices = list(range(*picks.indices(len(ch_names))))
    elif isinstance(picks, str):
        indices = [_resolve_single_pick(picks, ch_names)]
    elif isinstance(picks, (Sequence, np.ndarray)) and not isinstance(picks, bytes):
        indices = [_resolve_single_pick(item, ch_names) for item in picks]
    else:
        raise TypeError(f"unsupported picks type: {type(picks).__name__}")
    if not indices:
        raise ValueError("picks selected no channels")
    return indices


def _validate_volt_channels(raw: Any, picks: Any) -> None:
    ch_types = list(raw.get_channel_types(picks=picks))
    if not ch_types:
        raise ValueError("no channels selected by picks")
    non_volt = sorted({str(t).lower() for t in ch_types if str(t).lower() not in _VOLT_CHANNEL_TYPES})
    if non_volt:
        raise UndeclaredUnitError(
            f"non-volt channel types {non_volt} are not supported; "
            f"pass picks to select from {sorted(_VOLT_CHANNEL_TYPES)}"
        )


def _extract_channel_location(ch_info: Mapping[str, Any], name: str) -> tuple[str, dict[str, float]]:
    if _is_nonempty_text(ch_info.get("location")):
        return str(ch_info["location"]).strip(), {}
    loc = ch_info.get("loc")
    if loc is not None and len(loc) >= 3:
        xyz = [float(loc[0]), float(loc[1]), float(loc[2])]
        if all(math.isfinite(v) for v in xyz) and any(v != 0.0 for v in xyz):
            return f"({xyz[0]:.6g}, {xyz[1]:.6g}, {xyz[2]:.6g})", {
                "x": xyz[0],
                "y": xyz[1],
                "z": xyz[2],
            }
    raise ValueError(
        f"channel {name!r} is missing explicit location metadata; "
        "pass channels=[{'name': ..., 'location': ...}, ...]"
    )


def _build_mne_channels(raw: Any, indices: list[int], channels: Any) -> list[dict[str, Any]]:
    selected_names = [str(raw.ch_names[i]) for i in indices]
    if channels is not None:
        records = _normalize_channels(channels)
        passed_names = [str(rec["name"]) for rec in records]
        if passed_names != selected_names:
            raise ValueError(
                f"channels names {passed_names} do not match selected raw channels {selected_names}"
            )
        return records
    chs = raw.info.get("chs", [])
    if len(chs) <= max(indices):
        raise ValueError("raw.info['chs'] is missing selected channel metadata")
    records = []
    for idx, name in zip(indices, selected_names):
        loc_str, coords = _extract_channel_location(chs[idx], name)
        records.append({"name": name, "location": loc_str, **coords})
    return records


def _normalize_mne_events(
    events: Any, fs_hz: float, event_id: Mapping[str, int] | None
) -> Any:
    if events is None or isinstance(events, pd.DataFrame):
        return events
    if (
        isinstance(events, Sequence)
        and not isinstance(events, (str, bytes))
        and all(isinstance(r, Mapping) for r in events)
    ):
        return events
    arr = np.asarray(events)
    if arr.ndim != 2 or arr.shape[1] != 3 or arr.dtype.kind not in ("i", "u"):
        raise ValueError(
            "events must be an (n_events, 3) integer array, DataFrame, or sequence of mappings"
        )
    code_to_label = {int(v): str(k) for k, v in event_id.items()} if event_id is not None else None
    rows: list[dict[str, Any]] = []
    for sample, _prev, code in arr:
        t = float(sample) / fs_hz
        row: dict[str, Any] = {"start_time": t, "stop_time": t, "event_code": int(code)}
        if code_to_label is not None:
            row["event_label"] = code_to_label.get(int(code), "")
        rows.append(row)
    return rows


def from_mne(
    raw: Any,
    *,
    channels: Any = None,
    session_description: str,
    identifier: str,
    session_start_time: datetime.datetime | None = None,
    dst: str | Path,
    picks: Any = None,
    series_name: str = "raw",
    container: str = "acquisition",
    events: Any = None,
    event_id: Mapping[str, int] | None = None,
    events_table: str = "trials",
    overwrite: bool = False,
    verify: bool = True,
) -> MutationReport:
    """Convert an MNE ``BaseRaw`` recording into an NWB file.

    Extracts volt-scaled signals via ``raw.get_data(picks=picks)`` and delegates
    to :func:`jnwb.devour.from_arrays` with ``unit="V"`` and
    ``layout="channel_by_time"``.

    Parameters
    ----------
    raw : mne.io.BaseRaw
        Continuous MNE ``BaseRaw`` instance. ``BaseEpochs`` and ``Evoked`` are refused.
    channels : DataFrame or Sequence[Mapping], optional
        Optional channel table matching the selected channels; required unless every
        selected channel in ``raw.info["chs"]`` carries explicit location metadata.
    session_description : str
        Non-empty NWB session description.
    identifier : str
        Non-empty NWB session identifier.
    session_start_time : datetime.datetime, optional
        Timezone-aware session start timestamp; defaults to ``raw.info["meas_date"]``.
    dst : str or Path
        Destination ``.nwb`` path. ``.nii`` / ``.nii.gz`` paths are declined.
    picks : str, slice, or sequence, optional
        Channel selection passed to ``raw.get_channel_types`` and ``raw.get_data``.
    series_name : str, default "raw"
        Name of the created ``ElectricalSeries``.
    container : {"acquisition", "ecephys", "processing/ecephys", "lfp"}, default "acquisition"
        Target NWB container for the series.
    events : array_like, DataFrame, or Sequence[Mapping], optional
        MNE ``(n_events, 3)`` integer sample array ``[sample, prev, code]``,
        DataFrame, or sequence of mappings.
    event_id : Mapping[str, int], optional
        Optional MNE ``event_id`` mapping labels to integer event codes.
    events_table : str, default "trials"
        Name of the ``TimeIntervals`` table when ``events`` is provided.
    overwrite : bool, default False
        Allow overwriting an existing ``dst``.
    verify : bool, default True
        Run :func:`jnwb.verify_nwb` after writing.

    Returns
    -------
    MutationReport
        Report returned by :func:`jnwb.write_nwb` (``category="write or create"``).

    Raises
    ------
    NotImplementedError
        ``dst`` ends with ``.nii`` or ``.nii.gz`` (use BIDS for 4D fMRI).
    ImportError
        ``mne`` is not installed (``pip install jnwb[devour]``).
    TypeError
        ``raw`` is not an ``mne.io.BaseRaw`` (such as ``BaseEpochs`` or ``Evoked``),
        or ``picks`` has an unsupported type.
    UndeclaredUnitError
        Selected channels include non-volt channel types.
    AmbiguousMappingError
        Propagated if array orientation is ambiguous.
    ValueError
        ``picks``, ``channels``, ``session_start_time``, ``raw.info["sfreq"]``,
        ``events``, or NWB metadata fails validation.
    FileExistsError
        ``dst`` exists and ``overwrite`` is False.
    NWBMutationError
        The constructed ``NWBFile`` fails schema validation.
    NWBVerificationError
        ``verify`` is True and a post-write check fails.
    """
    _check_dst_format(dst)
    mne = _import_mne()
    _validate_mne_raw(raw, mne)
    fs_hz = _validate_finite_float(raw.info.get("sfreq"), "raw.info['sfreq']", positive=True)
    start_dt = session_start_time if session_start_time is not None else raw.info.get("meas_date")
    _validate_session_start_time(start_dt)
    indices = _resolve_picks_indices(list(raw.ch_names), picks)
    _validate_volt_channels(raw, picks)
    ch_records = _build_mne_channels(raw, indices, channels)
    data = np.asarray(raw.get_data(picks=picks))
    norm_events = _normalize_mne_events(events, fs_hz, event_id)
    return from_arrays(
        data,
        fs_hz=fs_hz,
        unit="V",
        channels=ch_records,
        session_description=session_description,
        identifier=identifier,
        session_start_time=start_dt,
        dst=dst,
        layout="channel_by_time",
        series_name=series_name,
        container=container,
        events=norm_events,
        events_table=events_table,
        overwrite=overwrite,
        verify=verify,
    )
