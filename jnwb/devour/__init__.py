"""Convert array, MATLAB, and MNE electrophysiology data to NWB via ``jnwb.write_nwb``."""

from __future__ import annotations

from jnwb.devour._arrays import from_arrays

__all__ = ["from_arrays"]
