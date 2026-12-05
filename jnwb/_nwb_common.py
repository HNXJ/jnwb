"""Shared constants and small helpers across NWB I/O, validation, and repair."""
from __future__ import annotations

import warnings
from importlib import metadata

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
