"""First-class MNE-Python interoperability and direct ``jnwb`` analysis wrappers."""

from __future__ import annotations

try:
    import mne  # noqa: F401
except ImportError as exc:
    raise ImportError(
        "jnwb.mne requires MNE-Python, which jnwb installs only with the optional 'mne' extra: "
        "pip install jnwb[mne]"
    ) from exc

from jnwb.mne._analysis import (
    comodulogram,
    compare,
    compute_psd,
    compute_tfr,
    connectivity,
    decode,
    detect_artifacts,
    filter,
    geometry_from_mne,
    jrsa,
    laminar,
    phase_amplitude_coupling,
    rereference,
    stratify_trials_by_power,
)
from jnwb.mne._convert import from_mne_tfr, from_nwb, to_mne_tfr, to_nwb
from jnwb.mne._io import epoch, events, get_data, inspect
from jnwb.mne._types import MNEInspection, MNESignalView

__all__ = [
    "MNEInspection",
    "MNESignalView",
    "comodulogram",
    "compare",
    "compute_psd",
    "compute_tfr",
    "connectivity",
    "decode",
    "detect_artifacts",
    "epoch",
    "events",
    "filter",
    "from_mne_tfr",
    "from_nwb",
    "geometry_from_mne",
    "get_data",
    "inspect",
    "jrsa",
    "laminar",
    "phase_amplitude_coupling",
    "rereference",
    "stratify_trials_by_power",
    "to_mne_tfr",
    "to_nwb",
]
