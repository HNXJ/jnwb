"""MNE-Python ``BaseRaw`` to NWB conversion."""

from __future__ import annotations

import datetime
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jnwb.devour._arrays import _check_dst_format
from jnwb.devour._mne_impl import _to_nwb_impl
from jnwb.nwb_write import MutationReport


def _import_mne() -> Any:
    try:
        import mne
    except ImportError as exc:
        raise ImportError(
            "jnwb.devour.from_mne requires mne; install with `pip install jnwb[mne]` "
            "or `pip install jnwb[devour]`"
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
    allow_unapplied_projs: bool = False,
    chunk_samples: int = 16384,
) -> MutationReport:
    """Convert an MNE ``BaseRaw`` recording into an NWB file.

    Shares the conversion implementation with :func:`jnwb.mne.to_nwb` (with ``unit="V"``), preserving
    ``raw.first_samp`` as ``starting_time_s = raw.first_samp / fs_hz``, channel types,
    bad-channel flags, coordinate frame, annotations, and chunked streaming when
    ``raw.preload`` is False.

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
        Channel selection passed to MNE.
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
    allow_unapplied_projs : bool, default False
        Refuse unapplied SSP projectors unless True.
    chunk_samples : int, default 16384
        Chunk size in samples when streaming non-preloaded ``BaseRaw``.

    Returns
    -------
    MutationReport
        Report returned by :func:`jnwb.write_nwb` (``category="write or create"``).
    """
    _check_dst_format(dst)
    mne = _import_mne()
    _validate_mne_raw(raw, mne)
    return _to_nwb_impl(
        raw,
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
