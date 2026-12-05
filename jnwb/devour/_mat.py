"""MATLAB ``.mat`` (v5/v7 and HDF5 v7.3) to NWB conversion."""

from __future__ import annotations

import datetime
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import h5py
import numpy as np

from jnwb.devour._arrays import (
    _check_dst_format,
    _normalize_channels,
    _orient_data,
    _validate_nonempty_str,
    from_arrays,
)
from jnwb.nwb_write import MutationReport


def _check_mat_input_path(path: Any) -> Path:
    if not isinstance(path, (str, Path)) or not str(path).strip():
        raise ValueError("each path must be a non-empty string or Path")
    checked = _check_dst_format(path)
    if not checked.is_file():
        raise FileNotFoundError(f"MATLAB file not found: {checked}")
    return checked


def _normalize_mat_paths(paths: Any) -> list[Path]:
    if isinstance(paths, (str, Path)):
        raw_paths: list[Any] = [paths]
    elif isinstance(paths, bytes) or not isinstance(paths, Sequence):
        raise ValueError("paths must be a path or a non-empty sequence of paths")
    else:
        raw_paths = list(paths)
    if not raw_paths:
        raise ValueError("paths must not be empty")
    return [_check_mat_input_path(p) for p in raw_paths]


def _split_data_key(data_key: Any) -> list[str]:
    key = _validate_nonempty_str(data_key, "data_key")
    normalized = key.strip().lstrip("/").replace(".", "/")
    parts = normalized.split("/")
    if not parts or any(not part for part in parts):
        raise ValueError(f"invalid data_key {data_key!r}")
    return parts


def _load_mat_v73(path: Path, parts: list[str], data_key: str) -> np.ndarray:
    with h5py.File(path, "r") as handle:
        obj: Any = handle
        for part in parts:
            if not isinstance(obj, h5py.Group) or part not in obj:
                raise KeyError(f"data_key {data_key!r} not found in {path}")
            obj = obj[part]
        if not isinstance(obj, h5py.Dataset):
            raise ValueError(f"data_key {data_key!r} in {path} is not a dataset")
        arr = np.asarray(obj[...])
    return arr.T if arr.ndim == 2 else arr


def _unwrap_mat_obj(obj: Any) -> Any:
    while isinstance(obj, np.ndarray) and obj.dtype == object and obj.size == 1:
        obj = obj.flat[0]
    return obj


def _load_mat_v5(path: Path, parts: list[str], data_key: str) -> np.ndarray:
    from scipy.io import loadmat

    cur: Any = loadmat(path, squeeze_me=False, struct_as_record=False)
    for part in parts:
        cur = _unwrap_mat_obj(cur)
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        elif hasattr(cur, part):
            cur = getattr(cur, part)
        else:
            raise KeyError(f"data_key {data_key!r} not found in {path}")
    return np.asarray(_unwrap_mat_obj(cur))


def _load_mat_array(path: Path, parts: list[str], data_key: str) -> np.ndarray:
    if h5py.is_hdf5(path):
        return _load_mat_v73(path, parts, data_key)
    return _load_mat_v5(path, parts, data_key)


def from_mat(
    paths: str | Path | Sequence[str | Path],
    *,
    data_key: str,
    fs_hz: float,
    unit: str,
    channels: Any,
    session_description: str,
    identifier: str,
    session_start_time: datetime.datetime,
    dst: str | Path,
    layout: str | None = "auto",
    series_name: str = "raw",
    container: str = "acquisition",
    starting_time_s: float = 0.0,
    events: Any = None,
    events_table: str = "trials",
    overwrite: bool = False,
    verify: bool = True,
) -> MutationReport:
    """Convert one or more MATLAB ``.mat`` files (v5/v7 or HDF5 v7.3) into an NWB file.

    HDF5 v7.3 2-D datasets are transposed to undo MATLAB column-major storage so v5/v7
    and v7.3 inputs match :func:`jnwb.devour.from_arrays` bitwise under the same ``layout``.
    Multiple files are concatenated along the time axis after orienting each array.

    Parameters
    ----------
    paths : str, Path, or Sequence[str | Path]
        One ``.mat`` path or a non-empty sequence of ``.mat`` paths to concatenate in order.
    data_key : str
        Variable name or nested struct/group path (``"a/b"`` or ``"a.b"``).
    fs_hz : float
        Positive finite sampling rate in Hz.
    unit : str
        Voltage unit of the stored array: ``"V"``, ``"mV"``, ``"uV"``, ``"volts"``,
        ``"millivolts"``, or ``"microvolts"``.
    channels : DataFrame or Sequence[Mapping]
        Non-empty channel table; every record must provide non-empty ``name`` and
        ``location``.
    session_description : str
        Non-empty NWB session description.
    identifier : str
        Non-empty NWB session identifier.
    session_start_time : datetime.datetime
        Timezone-aware session start timestamp.
    dst : str or Path
        Destination ``.nwb`` path. ``.nii`` / ``.nii.gz`` paths are declined.
    layout : {"auto", "time_by_channel", "channel_by_time"} or None, default "auto"
        Axis order of each loaded MATLAB array.
    series_name : str, default "raw"
        Name of the created ``ElectricalSeries``.
    container : {"acquisition", "ecephys", "processing/ecephys", "lfp"}, default "acquisition"
        Target NWB container for the series.
    starting_time_s : float, default 0.0
        Series start time in seconds.
    events : DataFrame or Sequence[Mapping], optional
        Optional event rows with ``start_time`` (and optional ``stop_time``, ``codes``).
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
        ``dst`` or an input path ends with ``.nii`` or ``.nii.gz`` (use BIDS for 4D fMRI).
    FileNotFoundError
        An input ``.mat`` file does not exist.
    KeyError
        ``data_key`` is not found in a ``.mat`` file.
    UndeclaredUnitError
        ``unit`` is missing, empty, or not a supported voltage unit.
    AmbiguousMappingError
        ``layout`` is ``"auto"`` or ``None`` and a loaded array is square.
    ValueError
        ``paths``, ``data_key``, ``fs_hz``, ``starting_time_s``, ``channels``,
        ``layout``, ``container``, ``session_description``, ``identifier``,
        ``session_start_time``, ``events``, or a loaded array fails validation.
    FileExistsError
        ``dst`` exists and ``overwrite`` is False.
    NWBMutationError
        The constructed ``NWBFile`` fails schema validation.
    NWBVerificationError
        ``verify`` is True and a post-write check fails.
    """
    _check_dst_format(dst)
    path_list = _normalize_mat_paths(paths)
    parts = _split_data_key(data_key)
    n_channels = len(_normalize_channels(channels))
    oriented = [_orient_data(_load_mat_array(p, parts, data_key), n_channels, layout) for p in path_list]
    combined = oriented[0] if len(oriented) == 1 else np.concatenate(oriented, axis=0)
    return from_arrays(
        combined,
        fs_hz=fs_hz,
        unit=unit,
        channels=channels,
        session_description=session_description,
        identifier=identifier,
        session_start_time=session_start_time,
        dst=dst,
        layout="time_by_channel",
        series_name=series_name,
        container=container,
        starting_time_s=starting_time_s,
        events=events,
        events_table=events_table,
        overwrite=overwrite,
        verify=verify,
    )
