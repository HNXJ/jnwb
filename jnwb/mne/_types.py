"""Structured result types for ``jnwb.mne``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class MNEInspection:
    """Summary metadata for an MNE ``BaseRaw``, ``BaseEpochs``, or ``Evoked`` object."""

    kind: str
    sfreq_hz: float
    n_channels: int
    n_times: int
    n_epochs: int | None
    first_samp: int
    duration_s: float
    ch_names: tuple[str, ...]
    ch_types: tuple[str, ...]
    bads: tuple[str, ...]
    has_unapplied_projs: bool
    n_annotations: int
    meas_date: Any
    filenames: tuple[str, ...]
    tmin_s: float
    tmax_s: float


@dataclass(frozen=True)
class MNESignalView:
    """Volt-scaled (or requested-unit) signal array extracted from an MNE object."""

    data: np.ndarray
    fs_hz: float
    unit: str
    ch_names: tuple[str, ...]
    ch_types: tuple[str, ...]
    bads: tuple[str, ...]
    kind: str
    first_samp: int
    start_s: float
    stop_s: float
    times_s: np.ndarray


@dataclass(frozen=True)
class ConversionReport:
    """Provenance record for an NWB <-> MNE conversion."""

    direction: str
    source_kind: str
    target_kind: str
    mne_version: str
    fs_hz: float
    first_samp: int
    starting_time_s: float
    n_channels: int
    n_times: int
    ch_types: tuple[str, ...]
    bads: tuple[str, ...]
    n_annotations: int
    projs_applied: bool
    dropped_fields: tuple[str, ...]
    source_filenames: tuple[str, ...]


for _cls in (MNEInspection, MNESignalView, ConversionReport):
    _cls.__module__ = "jnwb.mne"
del _cls
