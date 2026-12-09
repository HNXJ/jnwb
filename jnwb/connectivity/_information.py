"""Mutual information between spike trains."""

from __future__ import annotations

from typing import Any, Optional, Tuple
import numpy as np
from .._units import Default, resolve_unit_alias
from .._bins import whole_bin_count
from ._trials import bin_spikes


def _discrete_mi_from_labels(x: np.ndarray, y: np.ndarray) -> float:
    """Shannon MI (bits) between two discrete integer sequences of equal length."""
    x = np.asarray(x).ravel()
    y = np.asarray(y).ravel()
    n = len(x)
    if n == 0:
        return 0.0
    if (
        x.dtype.kind in ("b", "i", "u")
        and y.dtype.kind in ("b", "i", "u")
        and int(x.min()) >= 0
        and int(y.min()) >= 0
        and ((x_max := int(x.max())) + 1) * ((y_max := int(y.max())) + 1) <= 65536
    ):
        n_x, n_y = x_max + 1, y_max + 1
        joint = (
            np.bincount(
                x.astype(np.intp, copy=False) * n_y + y.astype(np.intp, copy=False),
                minlength=n_x * n_y,
            )
            .reshape(n_x, n_y)
            .astype(float)
        )
    else:
        _, x_inv = np.unique(x, return_inverse=True)
        _, y_inv = np.unique(y, return_inverse=True)
        n_x = int(x_inv.max()) + 1
        n_y = int(y_inv.max()) + 1
        joint = (
            np.bincount(x_inv * n_y + y_inv, minlength=n_x * n_y)
            .reshape(n_x, n_y)
            .astype(float)
        )
    p_xy = joint / n
    p_x = p_xy.sum(axis=1, keepdims=True)
    p_y = p_xy.sum(axis=0, keepdims=True)
    nz = p_xy > 0
    # Wherever p_xy[i, j] > 0, both marginals p_x[i] and p_y[j] are strictly positive.
    p_nz = p_xy[nz]
    denom = (p_x * p_y)[nz]
    return float(np.sum(p_nz * np.log2(p_nz / denom)))


def spike_mutual_information(
    spike_times1: np.ndarray,
    spike_times2: np.ndarray,
    time_window_s: Optional[Tuple[float, float]] = None,
    bin_ms: float = Default(10.0),
    estimator: str = "binary_occupancy",
    *,
    time_window: Optional[Tuple[float, float]] = None,
    bin_size_ms: Any = Default(10.0),
) -> float:
    """
    Compute Shannon Mutual Information (MI) between two binned spike trains.

    Args:
        spike_times1: Spike times of unit 1 (seconds)
        spike_times2: Spike times of unit 2 (seconds)
        time_window_s: (start_time, end_time) in seconds. `time_window` is the old
            spelling, kept working; it named no unit while `bin_ms` beside it did.
        bin_ms: Bin size in ms
        estimator:
            - ``binary_occupancy`` (default): MI of bin occupancy (hist > 0).
              This is **not** MI of full spike trains / rates.
            - ``spike_count``: MI of integer spike counts per bin.
        time_window: Deprecated keyword-only alias for ``time_window_s``.
        bin_size_ms: Deprecated keyword-only alias for ``bin_ms``.

    Returns:
        mi: Mutual Information in bits

    Raises:
        ValueError: If ``time_window_s`` is missing or invalid (``end <= start``,
            non-finite, or not a whole multiple of ``bin_ms``), if ``bin_ms`` is not
            finite and positive, if ``estimator`` is unknown, or if either spike-train
            input is empty.
        OverflowError: If binned spike counts overflow the underlying integer dtype.

    References:
        Shannon, C. E. (1948). A mathematical theory of communication. Bell Syst.
        Tech. J. doi:10.1002/j.1538-7305.1948.tb01338.x -- discrete mutual
        information from the empirical joint distribution of the binned trains,
        in bits. A plug-in estimate on finite bins with no bias correction, of
        bin occupancy or per-bin counts rather than the full trains.
    """
    bin_ms = resolve_unit_alias(
        bin_ms, bin_size_ms, canonical_name="bin_ms", alias_name="bin_size_ms",
        func_name="spike_mutual_information",
    )
    return _spike_mi(spike_times1, spike_times2, time_window_s, bin_ms, estimator,
                     time_window, "spike_mutual_information")


def _spike_mi(spike_times1, spike_times2, time_window_s, bin_ms, estimator, time_window,
              func_name: str) -> float:
    """The body of the three MI functions; ``func_name`` is the public one called, so each
    error names the function the caller used."""
    time_window_s = resolve_unit_alias(
        time_window_s, time_window,
        canonical_name="time_window_s", alias_name="time_window",
        func_name=func_name,
    )
    if estimator not in ("binary_occupancy", "spike_count"):
        raise ValueError(
            f"{func_name}: unknown estimator={estimator!r}; use 'binary_occupancy' or "
            "'spike_count'"
        )

    if len(spike_times1) == 0 or len(spike_times2) == 0:
        raise ValueError(
            f"{func_name} requires non-empty spike_times1 and spike_times2"
        )

    whole_bin_count(time_window_s, bin_ms / 1000.0, func_name,
                    "time_window_s", unit="s")
    hist1 = bin_spikes(spike_times1, window_s=time_window_s, bin_ms=bin_ms)[0]
    hist2 = bin_spikes(spike_times2, window_s=time_window_s, bin_ms=bin_ms)[0]

    if estimator == "binary_occupancy":
        x = (hist1 > 0).astype(int)
        y = (hist2 > 0).astype(int)
    else:
        x = hist1.astype(int)
        y = hist2.astype(int)

    return _discrete_mi_from_labels(x, y)
