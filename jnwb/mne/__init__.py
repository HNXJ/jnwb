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
    compute_psd,
    compute_tfr,
    connectivity,
    detect_artifacts,
    laminar,
)
from jnwb.mne._convert import from_nwb, to_nwb
from jnwb.mne._io import epoch, events, get_data, inspect
from jnwb.mne._types import ConversionReport, MNEInspection, MNESignalView

__all__ = [
    "ConversionReport",
    "MNEInspection",
    "MNESignalView",
    "compute_psd",
    "compute_tfr",
    "connectivity",
    "detect_artifacts",
    "epoch",
    "events",
    "from_nwb",
    "get_data",
    "inspect",
    "laminar",
    "to_nwb",
]
