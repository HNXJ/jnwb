"""Convert array, MATLAB, and MNE electrophysiology data to NWB via ``jnwb.write_nwb``."""

from __future__ import annotations

from jnwb.devour._arrays import from_arrays
from jnwb.devour._mat import from_mat
from jnwb.devour._mne import from_mne

__all__ = ["from_arrays", "from_mat", "from_mne"]
