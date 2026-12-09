"""Signals as trials: `as_trials`, trial pairing and detrending, and `bin_spikes`."""

from __future__ import annotations

import logging
import warnings
from typing import Any, Literal, Optional, Sequence, Tuple
import numpy as np
from .._spread import zero_detrend_residue, zscore
from .._units import Default, resolve_unit_alias
from .._bins import (
    _cast_spike_counts,
    bin_edges,
    check_bin_label,
    left_open_counts,
    onset_locked_counts,
    onset_locked_counts_right,
    refuse_nonfinite_times,
    right_open_counts,
    whole_bin_count,
)

log = logging.getLogger(__package__)


def as_trials(
    X,
    time_axis: int = -1,
    name: str = "X",
    allow_ragged: bool = True,
) -> np.ndarray:
    """
    Normalize any supported signal container to a ``(n_trials, n_times)`` float array.

    Args:
        X: 1-D array, 2-D array, or list/tuple of 1-D arrays (one per trial)
        time_axis: which axis of a 2-D input is time (default last)
        name: label used in error messages
        allow_ragged: if False, unequal trial lengths raise instead of truncating

    Raises:
        ValueError: on 3-D+ input, empty input, or non-finite samples. NaNs are
            never silently dropped — a series containing them is a hard error.
    """
    if isinstance(X, (list, tuple)):
        arrs = [np.asarray(a, dtype=float).ravel() for a in X]
        if not arrs:
            raise ValueError(f"{name}: empty trial list")
        lengths = {a.size for a in arrs}
        if len(lengths) > 1:
            if not allow_ragged:
                raise ValueError(f"{name}: ragged trial lengths {sorted(lengths)}")
            n_min = min(lengths)
            # Both channels. `log.warning` is invisible to `warnings.simplefilter`,
            # `pytest.warns` and `-W error`, so a caller who had asked to be told about
            # silent data loss was not told: the truncation reached the estimator with an
            # empty warning list. The log line stays for operators; the warning is what
            # the caller can actually act on.
            log.warning(
                "%s: ragged trials %s -> truncated to %d samples", name,
                sorted(lengths), n_min,
            )
            warnings.warn(
                f"{name}: ragged trial lengths {sorted(lengths)} truncated to {n_min} "
                f"samples, discarding {sum(lengths) - n_min * len(arrs)} sample(s). Pass "
                "allow_ragged=False to make this an error.",
                RuntimeWarning,
                stacklevel=3,
            )
            arrs = [a[:n_min] for a in arrs]
        arr = np.stack(arrs, axis=0)
    else:
        arr = np.asarray(X, dtype=float)
        if arr.ndim == 1:
            arr = arr[None, :]
        elif arr.ndim == 2:
            if time_axis in (0,):
                arr = arr.T
            elif time_axis not in (-1, 1):
                raise ValueError(f"{name}: time_axis must be 0, 1 or -1; got {time_axis}")
        else:
            raise ValueError(
                f"{name}: expected 1-D or 2-D (n_trials, n_times); got shape {arr.shape}. "
                "Reduce channels first (select or average) — this layer will not "
                "guess which axis is a channel."
            )

    if arr.size == 0:
        raise ValueError(f"{name}: empty signal")
    if not np.all(np.isfinite(arr)):
        n_bad = int(np.sum(~np.isfinite(arr)))
        raise ValueError(
            f"{name}: {n_bad} non-finite sample(s) of {arr.size}. Interpolate or drop "
            "the affected trials explicitly; connectivity will not impute them."
        )
    return arr


def _pair_trials(X, Y, time_axis: int = -1) -> Tuple[np.ndarray, np.ndarray]:
    """Normalize an X/Y pair and assert matching shape."""
    x = as_trials(X, time_axis=time_axis, name="X")
    y = as_trials(Y, time_axis=time_axis, name="Y")
    if x.shape != y.shape:
        raise ValueError(
            f"X and Y must have identical (n_trials, n_times); got {x.shape} vs {y.shape}"
        )
    return x, y


def _detrend_trials(a: np.ndarray, mode: Optional[str]) -> np.ndarray:
    """Per-trial detrending. ``None`` leaves the data untouched."""
    if mode in (None, "none", False):
        return a
    if mode == "demean":
        return a - a.mean(axis=1, keepdims=True)
    if mode == "zscore":
        return zscore(a, axis=1)
    if mode == "linear":
        n = a.shape[1]
        t = np.linspace(-1.0, 1.0, n)
        design = np.column_stack([np.ones(n), t])
        beta = np.linalg.lstsq(design, a.T, rcond=None)[0]
        # A trial that is a straight line is exactly 0, not its fit's round-off.
        return zero_detrend_residue(a - (design @ beta).T, a, axis=1)
    raise ValueError(f"Unknown detrend={mode!r}; use None|'demean'|'zscore'|'linear'")


def _count_nonfinite_spikes(spike_times, trial_starts) -> int:
    """Number of non-finite entries in `spike_times`, whatever nesting it arrived in."""
    if trial_starts is None and isinstance(spike_times, (list, tuple)) and (
        len(spike_times) == 0 or np.ndim(spike_times[0]) >= 1
    ):
        trains = [np.asarray(s, dtype=float).ravel() for s in spike_times]
    else:
        trains = [np.asarray(spike_times, dtype=float).ravel()]
    return int(sum(int(np.sum(~np.isfinite(s))) for s in trains))


def bin_spikes(
    spike_times,
    window_s: Optional[Tuple[float, float]] = None,
    bin_ms: float = Default(10.0),
    trial_starts: Optional[Sequence[float]] = None,
    output: str = "count",
    return_centers: bool = False,
    *,
    window: Optional[Tuple[float, float]] = None,
    bin_size_ms: Any = Default(10.0),
    label: Literal["center", "right"] = "center",
    dtype: Any = None,
):
    r"""Bridge spike data into the ``(n_trials, n_bins)`` contract used by every estimator.

    Temporal Axis Contract
    ----------------------
    - **Bins**: $K = (t_1 - t_0) / \Delta$ intervals, where
      $t_0, t_1 = \text{window\_s}$ (seconds) and $\Delta = \text{bin\_ms} / 1000$ (seconds).
      $K$ must be a whole number, so every bin is $\Delta$ wide.
      Each bin $k \in \{0, \dots, K-1\}$ covers the right-open interval:
      $$[t_k, t_{k+1}) = [t_0 + k\Delta,\; t_0 + (k+1)\Delta)$$
    - **Boundary Exclusion**: Spikes strictly prior to $t_0$ ($t < t_0$) or at/beyond
      the terminal boundary ($t \ge t_1$) are excluded. This enforces uniform right-open
      semantics $[t_k, t_{k+1})$ across all bins, avoiding the default NumPy histogram
      right-closed boundary artifact on the last bin.
    - **Coordinates / Bin Centers**: When ``return_centers=True``, returns the bin centers
      $c_k = t_0 + (k + 0.5)\Delta$ (seconds, aligned to the trial or window time origin).

    Args:
        spike_times: 1-D array of absolute spike times (seconds) if ``trial_starts``
            is provided; or a list/tuple of per-trial 1-D arrays relative to window.
        window_s: ``(start, end)`` in seconds. Relative to trial start if
            ``trial_starts`` is given, else absolute. ``window`` is a deprecated alias.
        bin_ms: Bin width in milliseconds ($\Delta \times 1000$).
        trial_starts: Optional trial-aligned event times (seconds) to epoch a single
            continuous spike train into trials.
        output: ``'count'`` (integer spike count per bin) or ``'rate'`` (spikes / sec = Hz).
        return_centers: If True, also return 1-D array of bin coordinate labels.
        window: Deprecated keyword-only alias for ``window_s``.
        bin_size_ms: Deprecated keyword-only alias for ``bin_ms``.
        label: Bin labelling rule: ``"center"`` (default, right-open bins ``[t_k, t_{k+1})``
            labelled at bin centers) or ``"right"`` (left-open bins ``(t_k, t_{k+1}]``
            labelled at right edges).
        dtype: Optional NumPy dtype for the returned array (integer overflow checked for
            ``output='count'``; floating dtype applied for ``output='rate'``).

    Returns:
        ``(n_trials, n_bins)`` float array, or ``(array, centers)`` if ``return_centers=True``.

    Raises:
        ValueError: If the span of ``window_s`` is not a whole multiple of ``bin_ms``;
            the message names the nearest valid windows. Also if a ``trial_starts`` entry is
            not finite; the message names its index. Also if ``label`` is not ``"center"`` or
            ``"right"``.
        OverflowError: If an integer ``dtype`` overflows for the binned spike counts.
    """
    check_bin_label(label, "bin_spikes")
    # `window` named no unit while its neighbour `bin_size_ms` did, in the same call.
    # Both are times, one in seconds and one in milliseconds, and only one said so.
    window_s = resolve_unit_alias(
        window_s, window, canonical_name="window_s", alias_name="window",
        func_name="bin_spikes",
    )
    bin_ms = resolve_unit_alias(
        bin_ms, bin_size_ms, canonical_name="bin_ms", alias_name="bin_size_ms",
        func_name="bin_spikes",
    )
    if output not in ("count", "rate"):
        raise ValueError(f"output must be 'count' or 'rate'; got {output!r}")
    t0, t1 = float(window_s[0]), float(window_s[1])
    if not t1 > t0:
        raise ValueError(f"window_s must satisfy end > start; got {window_s}")
    bin_sec = float(bin_ms) / 1000.0
    n_bins = whole_bin_count((t0, t1), bin_sec, "bin_spikes", "window_s", unit="s")
    if n_bins < 2:
        raise ValueError(
            f"window_s {window_s} at bin_ms={bin_ms} yields {n_bins} bins; need >= 2"
        )
    edges = bin_edges(t0, bin_sec, n_bins)

    n_nonfinite = _count_nonfinite_spikes(spike_times, trial_starts)
    if n_nonfinite:
        # These were dropped by the `(s >= t0) & (s < t1)` comparison, which is False for
        # NaN, so a train of NaN spike times produced a confident all-zero rate with no
        # indication that anything had been discarded.
        warnings.warn(
            f"bin_spikes: {n_nonfinite} non-finite spike time(s) dropped. They cannot be "
            "assigned to a bin; the returned counts are over the finite spikes only.",
            RuntimeWarning,
            stacklevel=2,
        )

    if trial_starts is not None:
        refuse_nonfinite_times(trial_starts, "bin_spikes", "trial_starts")
        if label == "right":
            counts = onset_locked_counts_right(spike_times, trial_starts, t0, t1, edges, 1.0)
        else:
            counts = onset_locked_counts(
                spike_times, trial_starts, t0, t1, edges, 1.0, right_closed=False
            )
    else:
        if isinstance(spike_times, (list, tuple)) and (
            len(spike_times) == 0 or np.ndim(spike_times[0]) >= 1
        ):
            trains = [np.asarray(s, dtype=float).ravel() for s in spike_times]
        else:
            trains = [np.asarray(spike_times, dtype=float).ravel()]
        if label == "right":
            counts = left_open_counts(trains, t0, t1, bin_sec, n_bins)
        else:
            counts = right_open_counts(trains, t0, t1, bin_sec, n_bins)
    if counts.size == 0:
        raise ValueError("bin_spikes produced no trials")
    dt = None if dtype is None else np.dtype(dtype)
    if dt is not None and output == "rate" and np.issubdtype(dt, np.integer):
        raise ValueError("bin_spikes: integer dtype cannot be used with output='rate'.")
    if output == "rate":
        out = counts / bin_sec
        if dt is not None:
            out = out.astype(dt, copy=False)
    else:
        out = _cast_spike_counts(counts, dt, "bin_spikes")
    if return_centers:
        coords = edges[1:] if label == "right" else edges[:-1] + bin_sec / 2.0
        return out, coords
    return out
