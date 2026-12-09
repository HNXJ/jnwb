"""The whole-bin rule shared by every function that bins spike times into fixed-width bins.

It has no dependency beyond numpy so that eagerly imported modules can call it.
"""
from __future__ import annotations

import numpy as np

#: Floor, in bins, of the rounding tolerance on a bin count; a numerical guard, no external source.
_BIN_COUNT_TOL_FLOOR = 1e-9
#: Ulps of the larger endpoint, per bin width, added to that floor; a numerical guard, no
#: external source.
_BIN_COUNT_TOL_ULPS = 16
#: Ulps of ``|onset| + |w|`` by which the onset-window search brackets widen; a numerical guard,
#: no external source.
_ONSET_SEARCH_PAD_ULPS = 8


def _count_tolerance(start: float, end: float, width: float) -> float:
    """How far from an integer a bin count over ``[start, end)`` can land from rounding alone.

    It grows with the magnitude of the endpoints, because an absolute window hours into a
    recording carries rounding of order 1e-8 bins at 1 ms.
    """
    return _BIN_COUNT_TOL_FLOOR + _BIN_COUNT_TOL_ULPS * np.finfo(float).eps * max(abs(start), abs(end)) / width


def bins_within(span, bin_width) -> int:
    """Number of whole ``bin_width`` bins that fit in ``span``.

    A span that is a whole number of bins up to rounding counts as that number, where
    ``int(span / bin_width)`` can truncate it to one fewer.
    """
    span, width = float(span), float(bin_width)
    return int(np.floor(span / width + _count_tolerance(0.0, span, width)))


def bin_edges(start, bin_width, n_bins: int) -> np.ndarray:
    """The ``n_bins + 1`` edges ``start + k * bin_width``."""
    return float(start) + float(bin_width) * np.arange(n_bins + 1)


def right_open_counts(trains, start, end, bin_width, n_bins: int) -> np.ndarray:
    """Spike counts of each train in ``n_bins`` bins from ``start``, every bin right-open.

    A spike at or past ``end`` is excluded, including one on the last edge, which
    :func:`numpy.histogram` alone would count because it closes its last bin on the right.
    Returns a float array ``(n_trains, n_bins)``.
    """
    start, end = float(start), float(end)
    edges = bin_edges(start, bin_width, n_bins)
    rows = [np.histogram(s[(s >= start) & (s < end)], bins=edges)[0] for s in trains]
    return np.asarray(rows, dtype=float).reshape(len(rows), n_bins)


def left_open_counts(trains, start, end, bin_width, n_bins: int) -> np.ndarray:
    """Spike counts of each train in ``n_bins`` bins from ``start``, every bin left-open.

    Spikes in ``(start, end]`` are binned into ``(edges[i], edges[i + 1]]`` using
    ``np.searchsorted(edges, s, side="left") - 1``, so a spike at ``edges[i + 1]`` lands in
    bin ``i`` (labelled at its right edge). Returns a float array ``(n_trains, n_bins)``.
    """
    start, end = float(start), float(end)
    edges = bin_edges(start, bin_width, n_bins)
    low = np.nextafter(edges[0], np.inf)
    rows = [
        np.bincount(
            np.searchsorted(
                edges,
                np.clip(s[(s > start) & (s <= end)], low, edges[-1]),
                side="left",
            ) - 1,
            minlength=n_bins,
        )
        for s in trains
    ]
    return np.asarray(rows, dtype=float).reshape(len(rows), n_bins)


def _first_not_below(st, onsets, w: float, *, inclusive: bool) -> np.ndarray:
    """Per onset, the first index of sorted ``st`` whose ``st - onset`` is not below ``w``.

    "Below" is ``< w``, or ``<= w`` with ``inclusive``. ``st - onset`` rounds monotonically in
    ``st``, so the indices that are below form a prefix. Binary searches on ``onset + w``
    widened by a few ulps bracket the end of that prefix, and a bisection on ``st - onset``
    itself, vectorised over onsets, finds it inside the bracket in ``log2`` of its width.
    """
    pad = _ONSET_SEARCH_PAD_ULPS * np.finfo(float).eps * (np.abs(onsets) + abs(w))
    lo = np.searchsorted(st, onsets + w - pad, side="left")
    hi = np.searchsorted(st, onsets + w + pad, side="right")
    while np.any(lo < hi):
        open_ = lo < hi
        mid = (lo + hi) // 2
        rel = st[np.where(open_, mid, 0)] - onsets
        below = (rel <= w) if inclusive else (rel < w)
        lo = np.where(open_ & below, mid + 1, lo)
        hi = np.where(open_ & ~below, mid, hi)
    return lo


def onset_window(st, onsets, start_s: float, stop_s: float, *, right_closed: bool = False):
    """``(lo, hi)`` index arrays such that ``st[lo[i]:hi[i]]`` are the spikes selected for onset ``i``.

    A spike at time ``t`` is selected when ``t - onset`` lies in ``[start_s, stop_s)``, or
    ``[start_s, stop_s]`` with ``right_closed``: the onset is subtracted from the spike, as
    `bin_spikes` and :func:`right_open_counts` do on relative times, never added to the
    window edges. The two disagree for a spike within an ulp of an edge: onset 0.03 s with a
    spike at 0.3 s is exactly 0.27 s after the onset, while ``0.03 + 0.27`` rounds above 0.3.

    ``st`` is sorted float64; a NaN sorts last and is never selected. It cannot call
    :func:`right_open_counts`, whose frozen body masks every spike and has no closed right edge.
    """
    onsets = np.asarray(onsets, dtype=float).ravel()
    lo = _first_not_below(st, onsets, float(start_s), inclusive=False)
    hi = _first_not_below(st, onsets, float(stop_s), inclusive=right_closed)
    return lo, np.maximum(hi, lo)


def _onset_counts(spike_times, onsets, start_s, stop_s, edges, scale: float,
                  *, right: bool, right_closed: bool, is_sorted: bool = False) -> np.ndarray:
    """Shared body of :func:`onset_locked_counts` and :func:`onset_locked_counts_right`.

    ``right`` selects the right-labelled rule: window ``(start_s, stop_s]``, bins
    ``(edges[i], edges[i + 1]]`` by searchsorted, low clip just above ``edges[0]``. Otherwise the
    window is ``[start_s, stop_s)`` (``right_closed`` closes its right end), bins are
    :func:`numpy.histogram`'s, and the clip is onto ``edges[0]``.
    """
    st = np.asarray(spike_times, dtype=float).ravel() if is_sorted else np.sort(np.asarray(spike_times, dtype=float), axis=None)
    onsets = np.asarray(onsets, dtype=float).ravel()
    lo = _first_not_below(st, onsets, float(start_s), inclusive=right)
    hi = np.maximum(_first_not_below(st, onsets, float(stop_s), inclusive=right or right_closed), lo)
    n_bins = len(edges) - 1
    counts_per_onset = hi - lo
    total = int(counts_per_onset.sum())
    if total == 0 or n_bins == 0:
        return np.zeros((onsets.size, n_bins), dtype=float)
    low = np.nextafter(edges[0], np.inf) if right else edges[0]
    onset_idx = np.repeat(np.arange(onsets.size, dtype=np.intp), counts_per_onset)
    offsets = np.cumsum(counts_per_onset) - counts_per_onset
    spike_idx = np.arange(total, dtype=np.intp) + np.repeat(lo - offsets, counts_per_onset)
    rel = np.clip((st[spike_idx] - onsets[onset_idx]) * scale, low, edges[-1])
    if right:
        bin_idx = np.searchsorted(edges, rel, side="left") - 1
    else:
        bin_idx = np.minimum(np.searchsorted(edges, rel, side="right") - 1, n_bins - 1)
    return (
        np.bincount(onset_idx * n_bins + bin_idx, minlength=onsets.size * n_bins)
        .reshape(onsets.size, n_bins)
        .astype(float)
    )


def onset_locked_counts(spike_times, onsets, start_s, stop_s, edges, scale: float,
                        *, right_closed: bool, is_sorted: bool = False) -> np.ndarray:
    """Spike counts of each onset's window in ``edges``, counting every selected spike.

    A spike is selected for an onset by :func:`onset_window`: its time minus the onset lies in
    ``[start_s, stop_s)``, or ``[start_s, stop_s]`` with ``right_closed``, in seconds. That
    relative time, times ``scale`` (1000 for millisecond edges), is binned in ``edges``, whose
    outer edges are ``start_s * scale`` and ``stop_s * scale``. The scaling can round a
    selected spike just outside them -- onset 2.0 s with a spike at 1.9 s gives
    -100.00000000000009 ms against a first edge of -100 -- and :func:`numpy.histogram` would
    drop it, so relative times are clipped to the outer edges. Values already inside are
    unchanged.

    The train is sorted once, in float64, and each window is a binary search. A NaN sorts
    last and is never selected. Returns a float array ``(n_onsets, len(edges) - 1)``.
    """
    return _onset_counts(spike_times, onsets, start_s, stop_s, edges, scale,
                         right=False, right_closed=right_closed, is_sorted=is_sorted)


def onset_locked_counts_right(spike_times, onsets, start_s, stop_s, edges,
                              scale: float, *, is_sorted: bool = False) -> np.ndarray:
    """Spike counts of each onset's window in ``edges``, each bin labelled at its right edge.

    The ``label="right"`` counterpart of :func:`onset_locked_counts`. A spike is selected when its
    time minus the onset lies in ``(start_s, stop_s]``, and bin ``i`` holds the relative times in
    ``(edges[i], edges[i + 1]]``, so a spike exactly at an onset falls in the bin that ends at 0.
    Scaling and clipping follow :func:`onset_locked_counts`; the low clip stays above
    ``edges[0]``, so a selected spike that rounds onto that edge is kept. Returns a float array
    ``(n_onsets, len(edges) - 1)``.
    """
    return _onset_counts(spike_times, onsets, start_s, stop_s, edges, scale,
                         right=True, right_closed=True, is_sorted=is_sorted)


def check_bin_label(label, func_name: str) -> None:
    """Refuse a bin label other than ``"center"`` or ``"right"``, naming the function."""
    if label not in ("center", "right"):
        raise ValueError(f"{func_name}: label={label!r} must be 'center' or 'right'.")


def whole_bin_count(window, bin_width, func_name: str, param: str = "win_ms",
                    unit: str = "ms", width_param: str = "bin_width") -> int:
    """Number of ``bin_width`` bins spanning ``window``, refusing a span that is not whole bins.

    ``window`` and ``bin_width`` are in the same ``unit``, which the message names. A partial
    last bin holds less than ``bin_width`` of data, so its count is short and a rate divided by
    the full width reads low; a window stretched or shrunk to whole bins has no bin of the
    stated width. The error names the nearest valid windows with the same start, and refuses
    a window whose end is not after its start, naming which. A width that is not finite and
    positive is refused under the caller's name for it, ``width_param``.
    """
    start, end = float(window[0]), float(window[1])
    width = float(bin_width)
    if not (np.isfinite(width) and width > 0):
        raise ValueError(f"{func_name}: {width_param}={width:g} must be finite and positive.")
    if not (np.isfinite(start) and np.isfinite(end) and end > start):
        what = ("must have finite ends" if not (np.isfinite(start) and np.isfinite(end))
                else "is reversed: its end precedes its start" if end < start
                else "is empty: its end equals its start")
        raise ValueError(f"{func_name}: {param}=({start:.10g}, {end:.10g}) {what}. "
                         "Give (start, end) with finite ends and end > start.")
    n = (end - start) / width
    n_whole = int(round(n))
    if abs(n - n_whole) > _count_tolerance(start, end, width) or n_whole < 1:
        nearest = [(start, start + k * width) for k in (int(np.floor(n)), int(np.ceil(n))) if k >= 1]
        p = _distinguishing_digits([start, end] + [b for _, b in nearest])
        raise ValueError(
            f"{func_name}: {param}=({start:.{p}g}, {end:.{p}g}) spans {end - start:.10g} {unit}, "
            f"which is {n:g} bins of {width:g} {unit}, so the last bin would be partial. Use "
            + " or ".join(f"{param}=({a:.{p}g}, {b:.{p}g})" for a, b in nearest)
            + ", or a bin width that divides the span."
        )
    return n_whole


def _distinguishing_digits(values) -> int:
    """The fewest significant digits, ten or more, that print distinct ``values`` apart.

    Windows far from zero differ past the tenth digit: at 3e12 ms a refused window and the
    two suggested in its place all print as ``(3e+12, 3e+12)`` with ten.
    """
    for p in range(10, 17):
        if len({f"{v:.{p}g}" for v in values}) == len(set(values)):
            return p
    return 17


def refuse_infinite(values, func_name: str, name: str) -> None:
    """Raise ``ValueError`` naming the first infinite entry of ``values``.

    A NaN passes: it marks a missing value. An infinite one is refused. Complex input stays
    complex, so an infinite imaginary part is refused too.
    """
    arr = np.asarray(values)
    arr = (arr if arr.dtype.kind == "c" else arr.astype(float)).ravel()
    bad = np.flatnonzero(np.isinf(arr))
    if bad.size:
        i = int(bad[0])
        raise ValueError(
            f"{func_name}: {name}[{i}] is {arr[i]}; NaN marks a missing value, "
            "and an infinite one is refused."
        )


def refuse_nonfinite_times(values, func_name: str, name: str) -> None:
    """Raise ``ValueError`` naming the first non-finite entry of a trial-time array.

    A NaN trial start or onset makes every spike of its trial non-finite once the start is
    subtracted, so the trial counts zero spikes and no error is raised. The caller drops or
    imputes the entry.
    """
    arr = np.asarray(values, dtype=float).ravel()
    bad = np.flatnonzero(~np.isfinite(arr))
    if bad.size:
        i = int(bad[0])
        raise ValueError(
            f"{func_name}: {name}[{i}] is {arr[i]}; drop or impute the non-finite {name} first."
        )


def _cast_spike_counts(counts: np.ndarray, dtype: Any, func_name: str) -> np.ndarray:
    """Cast non-negative spike counts to ``dtype`` with overflow check for integer dtypes."""
    if dtype is None:
        return counts
    dt = np.dtype(dtype)
    if np.issubdtype(dt, np.integer):
        max_c = int(counts.max()) if counts.size else 0
        if max_c > int(np.iinfo(dt).max):
            raise OverflowError(
                f"{func_name}: max spike count {max_c} overflows dtype={dt.name} "
                f"(max {np.iinfo(dt).max})."
            )
    return counts.astype(dt, copy=False)


class SpikeTrainsCSR:
    """Read-only Compressed Sparse Row (CSR) multi-unit spike-train container.

    Stores sorted per-unit spike times in one contiguous ``float64`` array indexed by
    ``indptr`` (length ``n_units + 1``), eliminating per-unit sorting and per-trial
    Python/HDF5 overhead across multi-unit windowing and binning.
    """

    def __init__(self, spike_times: np.ndarray, indptr: np.ndarray, unit_ids: np.ndarray) -> None:
        """Initialize from contiguous spike times, CSR ``indptr``, and ``unit_ids``.

        Raises:
            ValueError: If ``spike_times`` is not 1-D/finite/sorted per unit, or ``indptr``/``unit_ids`` are invalid.
        """
        st = np.ascontiguousarray(spike_times, dtype=np.float64)
        ptr = np.ascontiguousarray(indptr, dtype=np.int64)
        uids = np.ascontiguousarray(unit_ids)
        if st.ndim != 1:
            raise ValueError(f"SpikeTrainsCSR: spike_times must be 1-D; got {st.ndim}-D.")
        if not np.isfinite(st).all():
            raise ValueError("SpikeTrainsCSR: spike_times must be finite.")
        if ptr.ndim != 1 or ptr.size == 0 or ptr[0] != 0 or ptr[-1] != st.size or np.any(np.diff(ptr) < 0):
            raise ValueError("SpikeTrainsCSR: invalid CSR indptr array.")
        if uids.shape != (ptr.size - 1,):
            raise ValueError(f"SpikeTrainsCSR: unit_ids shape {uids.shape} != ({ptr.size - 1},).")
        for u_i in range(ptr.size - 1):
            s0, s1 = int(ptr[u_i]), int(ptr[u_i + 1])
            if s1 - s0 > 1 and np.any(st[s0 : s1 - 1] > st[s0 + 1 : s1]):
                raise ValueError(f"SpikeTrainsCSR: unit {u_i} spike_times must be sorted ascending.")
        st.setflags(write=False)
        ptr.setflags(write=False)
        uids.setflags(write=False)
        self.spike_times = st
        self.indptr = ptr
        self.unit_ids = uids

    @property
    def n_units(self) -> int:
        return int(self.indptr.size - 1)

    @property
    def n_spikes(self) -> int:
        return int(self.spike_times.size)

    def unit_spikes(self, unit_index: int) -> np.ndarray:
        """Read-only view of sorted spike times for unit ``unit_index``.

        Raises:
            IndexError: If ``unit_index`` is out of bounds.
        """
        idx = int(unit_index)
        if idx < 0:
            idx += self.n_units
        if idx < 0 or idx >= self.n_units:
            raise IndexError(f"SpikeTrainsCSR: unit_index {unit_index} out of range for {self.n_units} units.")
        return self.spike_times[int(self.indptr[idx]) : int(self.indptr[idx + 1])]

    @classmethod
    def from_trains(cls, trains, unit_ids=None) -> "SpikeTrainsCSR":
        """Build a :class:`SpikeTrainsCSR` from a sequence of per-unit 1-D spike-time arrays."""
        import warnings

        sorted_parts: list[np.ndarray] = []
        indptr = [0]
        n_dropped = 0
        for tr in trains:
            arr = np.asarray(tr, dtype=np.float64).ravel()
            finite = np.isfinite(arr)
            if not np.all(finite):
                n_dropped += int(np.sum(~finite))
                arr = arr[finite]
            sorted_parts.append(np.sort(arr))
            indptr.append(indptr[-1] + arr.size)
        if n_dropped:
            warnings.warn(
                f"SpikeTrainsCSR.from_trains: dropped {n_dropped} non-finite spike time(s).",
                RuntimeWarning,
                stacklevel=2,
            )
        st = np.concatenate(sorted_parts) if sorted_parts else np.empty(0, dtype=np.float64)
        uids = np.arange(len(sorted_parts), dtype=np.int64) if unit_ids is None else np.asarray(unit_ids)
        return cls(st, np.asarray(indptr, dtype=np.int64), uids)

    @classmethod
    def from_nwb(cls, path_or_nwb, unit_ids=None) -> "SpikeTrainsCSR":
        """Bulk-read ``units/spike_times`` from an NWB path or open ``NWBFile``.

        Raises:
            FileNotFoundError: If ``path_or_nwb`` does not exist.
            MissingRequiredNWBFieldError: If required NWB fields are missing.
            TypeError: If ``path_or_nwb`` is not a path or ``NWBFile``.
            ValueError: If ``units`` timestamps or CSR indices are invalid.
        """
        from .nwb_io import _with_nwb

        def _extract(nwbfile):
            units = nwbfile.units
            if units is None:
                return cls(np.empty(0, dtype=np.float64), np.zeros(1, dtype=np.int64), np.empty(0, dtype=np.int64))
            all_ids = np.asarray(units.id[:])
            if unit_ids is not None:
                id_to_row = {int(uid): i for i, uid in enumerate(all_ids)}
                rows = [id_to_row[int(uid)] for uid in unit_ids]
                trains = [units["spike_times"][r] for r in rows]
                return cls.from_trains(trains, unit_ids=np.asarray(unit_ids))
            vec = units["spike_times"]
            raw_data = np.asarray(vec.target.data[:], dtype=np.float64)
            raw_idx = np.asarray(vec.data[:], dtype=np.int64)
            starts = np.concatenate(([0], raw_idx[:-1])) if raw_idx.size else np.empty(0, dtype=np.int64)
            trains = [raw_data[s:e] for s, e in zip(starts, raw_idx)]
            return cls.from_trains(trains, unit_ids=all_ids)

        return _with_nwb(path_or_nwb, _extract)

    def window_counts(
        self,
        onsets,
        start_s: float,
        stop_s: float,
        *,
        right_closed: bool = False,
        dtype: Any = np.int32,
    ) -> np.ndarray:
        """Count spikes per unit in ``[start_s, stop_s)`` (or ``]``) around each onset.

        Raises:
            IndexError: If unit indexing fails.
            OverflowError: If counts overflow an integer ``dtype``.
            ValueError: If ``onsets`` contains non-finite times.
        """
        onsets_arr = np.asarray(onsets, dtype=np.float64).ravel()
        refuse_nonfinite_times(onsets_arr, "SpikeTrainsCSR.window_counts", "onsets")
        dt = np.float64 if dtype is None else np.dtype(dtype)
        is_int = np.issubdtype(dt, np.integer)
        max_allowed = int(np.iinfo(dt).max) if is_int else None
        out = np.empty((self.n_units, onsets_arr.size), dtype=dt)
        for u_i in range(self.n_units):
            st = self.unit_spikes(u_i)
            lo, hi = onset_window(st, onsets_arr, start_s, stop_s, right_closed=right_closed)
            c = hi - lo
            if is_int and c.size and int(c.max()) > max_allowed:
                raise OverflowError(
                    f"SpikeTrainsCSR.window_counts: max spike count {int(c.max())} overflows "
                    f"dtype={dt.name} (max {max_allowed})."
                )
            out[u_i] = c
        return out

    def bin_counts(
        self,
        onsets,
        window_s: tuple[float, float],
        bin_ms: float,
        *,
        label: str = "center",
        dtype: Any = np.int32,
    ) -> np.ndarray:
        """Bin spikes for all units across ``onsets`` in ``(n_units, n_onsets, n_bins)``.

        Raises:
            IndexError: If unit indexing fails.
            OverflowError: If counts overflow an integer ``dtype``.
            ValueError: If ``label``, ``window_s``, ``bin_ms``, or ``onsets`` is invalid.
        """
        check_bin_label(label, "SpikeTrainsCSR.bin_counts")
        onsets_arr = np.asarray(onsets, dtype=np.float64).ravel()
        refuse_nonfinite_times(onsets_arr, "SpikeTrainsCSR.bin_counts", "onsets")
        t0, t1 = float(window_s[0]), float(window_s[1])
        bin_sec = float(bin_ms) / 1000.0
        n_bins = whole_bin_count((t0, t1), bin_sec, "SpikeTrainsCSR.bin_counts", "window_s", unit="s")
        edges = bin_edges(t0, bin_sec, n_bins)
        dt = np.float64 if dtype is None else np.dtype(dtype)
        is_int = np.issubdtype(dt, np.integer)
        max_allowed = int(np.iinfo(dt).max) if is_int else None
        out = np.empty((self.n_units, onsets_arr.size, n_bins), dtype=dt)
        for u_i in range(self.n_units):
            st = self.unit_spikes(u_i)
            if label == "right":
                c = onset_locked_counts_right(st, onsets_arr, t0, t1, edges, 1.0, is_sorted=True)
            else:
                c = onset_locked_counts(st, onsets_arr, t0, t1, edges, 1.0, right_closed=False, is_sorted=True)
            if is_int and c.size and int(c.max()) > max_allowed:
                raise OverflowError(
                    f"SpikeTrainsCSR.bin_counts: max spike count {int(c.max())} overflows "
                    f"dtype={dt.name} (max {max_allowed})."
                )
            out[u_i] = c
        return out
