"""Shared serialization and estimator-provenance helpers for calibration scripts."""
from __future__ import annotations

import json
import math
import pathlib
from typing import Any, Callable, Mapping

from scripts import calibrate_xflip as _xflip_receipt


def finite_or_none(value: Any) -> Any:
    """Recursively replace non-finite floats with ``None`` for strict JSON output."""
    if isinstance(value, dict):
        return {key: finite_or_none(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite_or_none(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def write_raw(
    data: Any,
    path: str | pathlib.Path,
    *,
    transform: Callable[[Any], Any] = finite_or_none,
    default: Callable[[Any], Any] | None = str,
) -> None:
    """Write ``data`` as strict JSON with LF endings."""
    kwargs: dict[str, Any] = {"indent": 1, "allow_nan": False}
    if default is not None:
        kwargs["default"] = default
    pathlib.Path(path).write_text(
        json.dumps(transform(data), **kwargs),
        encoding="utf-8",
        newline="\n",
    )


def estimator_shas_for(estimators: Mapping[str, Callable[..., Any]]) -> dict[str, str]:
    """Return AST-normalized SHA-256 digests for each named estimator callable."""
    return {
        name: _xflip_receipt.estimator_sha256(fn)
        for name, fn in estimators.items()
    }
