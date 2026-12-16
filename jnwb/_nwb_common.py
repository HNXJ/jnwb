"""Shared constants and small helpers across NWB I/O, validation, and repair."""
from __future__ import annotations

import math
import warnings
from importlib import metadata
from typing import Any

#: Attributes the NWB schema specifies as sequences. A length-1 value of one of these is
#: a one-element list, not a scalar that happens to be wrapped, so squeeze repairs must
#: leave it alone.
_REPAIR_SEQUENCE_ATTRIBUTES = frozenset({"colnames"})


def _version(dist: str, *, warn_missing: bool = True) -> str | None:
    """Return the installed version of ``dist``, or ``None`` if not installed."""
    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError as exc:
        if warn_missing:
            warnings.warn(
                f"{dist!r} is not installed ({exc}); recording None",
                UserWarning,
                stacklevel=2,
            )
        return None


def _finite_optional_scalar(value: Any, *, field: str, name: str) -> float | None:
    """Validate optional scalar scaling/offset; NaN means unset (``None``), ``+-Inf`` raises."""
    if value is None:
        return None
    val = float(value)
    if math.isnan(val):
        return None
    if not math.isfinite(val):
        raise ValueError(f"Series '{name}' has non-finite {field} {val!r}")
    return val


def _validated_channel_conversion(
    channel_conversion: Any, n_channels: int, name: str
) -> Any:
    """Validate ``channel_conversion`` length against ``n_channels`` and finiteness."""
    if channel_conversion is None:
        return None
    import numpy as np

    factors = np.asarray(channel_conversion[:], dtype=np.float64).ravel()
    if factors.size != n_channels:
        raise ValueError(
            f"Series '{name}' stores {factors.size} channel_conversion factors "
            f"for {n_channels} channels; physical values cannot be computed"
        )
    if not np.all(np.isfinite(factors)):
        raise ValueError(f"Series '{name}' has non-finite channel_conversion factors")
    return factors
