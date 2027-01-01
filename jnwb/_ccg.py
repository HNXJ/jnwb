"""Private computational helpers for :func:`jnwb.spiking.cross_correlogram`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .permutation import _count_at_least_as_extreme, _p_from_count
from .statistics import fdr_correct

_VALID_CCG_NORM = ("geometric_mean", "source_rate", "counts")
_MAX_CCG_HALF_BINS = 1_000_000


def _to_finite_float(val: Any, label: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(val, (int, float, np.integer, np.floating)):
        raise ValueError(f"{func_name}: {label} must be a finite real scalar; got {val!r}.")
    try:
        out = float(val)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: {label} overflows float64; got {val!r}.") from exc
    if not np.isfinite(out):
        raise ValueError(f"{func_name}: {label} must be finite; got {val!r}.")
    return out


def _validate_spike_input(
    spikes: Any,
    name: str,
    func_name: str,
) -> Tuple[List[np.ndarray], bool]:
    """Validate 1-D spike array or sequence of 1-D per-trial spike arrays; return sorted float64 lists."""
    if isinstance(spikes, np.ndarray):
        if spikes.dtype == np.bool_ or np.iscomplexobj(spikes):
            raise ValueError(
                f"{func_name}: {name} must be real numeric spike times; got dtype {spikes.dtype}."
            )
        if spikes.ndim != 1:
            raise ValueError(
                f"{func_name}: {name} ndarray must be 1-D (or pass a sequence of 1-D trial arrays); "
                f"got shape {spikes.shape}."
            )
        if not np.issubdtype(spikes.dtype, np.number):
            raise ValueError(f"{func_name}: {name} must be numeric; got dtype {spikes.dtype}.")
        arr = np.asarray(spikes, dtype=np.float64)
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"{func_name}: {name} contains non-finite spike times.")
        return [np.sort(arr)], True

    if isinstance(spikes, (str, bytes)) or not isinstance(spikes, Sequence):
        raise ValueError(
            f"{func_name}: {name} must be a 1-D array or sequence of 1-D per-trial spike arrays."
        )
    if len(spikes) == 0:
        # Empty list is treated as a single empty 1-D spike train (matches spike_field_coupling).
        return [np.empty(0, dtype=np.float64)], True

    first = spikes[0]
    if isinstance(first, (int, float, np.integer, np.floating, bool, np.bool_, complex, np.complexfloating)):
        if any(isinstance(x, (bool, np.bool_)) for x in spikes):
            raise ValueError(f"{func_name}: {name} must be real numeric spike times, not bool.")
        try:
            raw = np.asarray(spikes)
        except ValueError as exc:
            raise ValueError(f"{func_name}: {name} must be 1-D real numeric spike times.") from exc
        if np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
            raise ValueError(f"{func_name}: {name} must be real numeric spike times.")
        arr = np.asarray(raw, dtype=np.float64)
        if arr.ndim != 1 or not np.all(np.isfinite(arr)):
            raise ValueError(f"{func_name}: {name} must be finite 1-D spike times.")
        return [np.sort(arr)], True

    # Sequence of per-trial 1-D arrays
    trials: List[np.ndarray] = []
    for idx, tr in enumerate(spikes):
        if isinstance(tr, (str, bytes)):
            raise ValueError(f"{func_name}: {name}[{idx}] must be a 1-D numeric array, not {type(tr).__name__}.")
        if isinstance(tr, (list, tuple)) and any(isinstance(x, (bool, np.bool_)) for x in tr):
            raise ValueError(f"{func_name}: {name}[{idx}] contains bool entries.")
        try:
            raw = np.asarray(tr)
        except ValueError as exc:
            raise ValueError(f"{func_name}: {name}[{idx}] must be a 1-D numeric array.") from exc
        if raw.dtype == np.bool_ or np.iscomplexobj(raw):
            raise ValueError(
                f"{func_name}: {name}[{idx}] must be real numeric; got dtype {raw.dtype}."
            )
        if raw.ndim != 1:
            raise ValueError(
                f"{func_name}: {name}[{idx}] must be 1-D; got shape {raw.shape}."
            )
        if not np.issubdtype(raw.dtype, np.number):
            raise ValueError(f"{func_name}: {name}[{idx}] must be numeric; got dtype {raw.dtype}.")
        arr = np.asarray(raw, dtype=np.float64)
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"{func_name}: {name}[{idx}] contains non-finite spike times.")
        trials.append(np.sort(arr))
    return trials, False


def _validate_ccg_options(
    bin_ms: Any,
    max_lag_ms: Any,
    jitter_ms: Any,
    normalization: str,
    n_surrogates: Any,
    alpha: Any,
    func_name: str,
) -> Tuple[float, float, int, Optional[float], str, int, float]:
    bin_val = _to_finite_float(bin_ms, "bin_ms", func_name)
    if bin_val <= 0.0:
        raise ValueError(f"{func_name}: bin_ms must be > 0; got {bin_ms!r}.")
    max_val = _to_finite_float(max_lag_ms, "max_lag_ms", func_name)
    if max_val <= 0.0:
        raise ValueError(f"{func_name}: max_lag_ms must be > 0; got {max_lag_ms!r}.")
    if max_val < bin_val:
        raise ValueError(
            f"{func_name}: max_lag_ms ({max_val}) must be >= bin_ms ({bin_val})."
        )
    ratio = max_val / bin_val
    if not np.isfinite(ratio) or ratio > float(_MAX_CCG_HALF_BINS):
        raise ValueError(
            f"{func_name}: max_lag_ms / bin_ms ({ratio}) exceeds maximum supported half-bins "
            f"({_MAX_CCG_HALF_BINS})."
        )
    n_half = round(ratio)
    if n_half < 1 or abs(ratio - n_half) > 1e-9 * max(1.0, ratio):
        raise ValueError(
            f"{func_name}: max_lag_ms ({max_val}) must be an exact integer multiple of "
            f"bin_ms ({bin_val})."
        )

    jit_val: Optional[float] = None
    if jitter_ms is not None:
        jit_val = _to_finite_float(jitter_ms, "jitter_ms", func_name)
        if jit_val <= bin_val:
            raise ValueError(
                f"{func_name}: jitter_ms ({jit_val}) must be strictly greater than bin_ms ({bin_val})."
            )

    if normalization not in _VALID_CCG_NORM:
        raise ValueError(
            f"{func_name}: normalization must be one of {_VALID_CCG_NORM}; got {normalization!r}."
        )

    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    if n_surr > 0 and jit_val is None:
        raise ValueError(
            f"{func_name}: n_surrogates > 0 requires jitter_ms to be set (not None)."
        )

    alpha_val = _to_finite_float(alpha, "alpha", func_name)
    if not (0.0 < alpha_val < 1.0):
        raise ValueError(f"{func_name}: alpha must be in (0, 1); got {alpha!r}.")

    return bin_val, max_val, int(n_half), jit_val, normalization, n_surr, alpha_val


def _accumulate_dt_chunk(
    buf_dt: List[np.ndarray],
    edges_s: np.ndarray,
    low_s: float,
    high_s: float,
    n_bins: int,
    counts: np.ndarray,
) -> None:
    all_dt = np.concatenate(buf_dt) if len(buf_dt) > 1 else buf_dt[0]
    valid = (all_dt >= low_s) & (all_dt < high_s)
    if np.any(valid):
        idx = np.searchsorted(edges_s, all_dt[valid], side="right") - 1
        idx = np.clip(idx, 0, n_bins - 1)
        counts += np.bincount(idx, minlength=n_bins)


def _count_ccg_pair(
    src: np.ndarray,
    tgt: np.ndarray,
    edges_s: np.ndarray,
    chunk_limit: int = 500_000,
) -> np.ndarray:
    """Exact half-open [edges_s[0], edges_s[-1]) lag counts for sorted 1-D trains via two pointers."""
    n_bins = edges_s.size - 1
    low_s = float(edges_s[0])
    high_s = float(edges_s[-1])
    counts = np.zeros(n_bins, dtype=np.int64)
    if src.size == 0 or tgt.size == 0:
        return counts
    # Pad search window slightly to prevent float rounding in (src + low_s) from dropping boundary lags.
    pad = np.maximum(1.0, np.abs(src)) * 1e-12 + 1e-12 * max(abs(low_s), abs(high_s))
    lefts = np.searchsorted(tgt, src + low_s - pad, side="left")
    rights = np.searchsorted(tgt, src + high_s + pad, side="right")
    spans = rights - lefts
    active = np.flatnonzero(spans > 0)
    if active.size == 0:
        return counts

    buf_dt: List[np.ndarray] = []
    buf_len = 0
    for i in active.tolist():
        l_idx = int(lefts[i])
        r_idx = int(rights[i])
        s_val = float(src[i])
        # Slice even single-spike bursts in chunk_limit pieces so peak memory stays O(chunk_limit).
        pos = l_idx
        while pos < r_idx:
            step = min(chunk_limit, r_idx - pos)
            dt = tgt[pos : pos + step] - s_val
            buf_dt.append(dt)
            buf_len += dt.size
            pos += step
            if buf_len >= chunk_limit:
                _accumulate_dt_chunk(buf_dt, edges_s, low_s, high_s, n_bins, counts)
                buf_dt.clear()
                buf_len = 0
    if buf_dt:
        _accumulate_dt_chunk(buf_dt, edges_s, low_s, high_s, n_bins, counts)
    return counts


def _count_ccg_trials(
    src_trials: List[np.ndarray],
    tgt_trials: List[np.ndarray],
    edges_s: np.ndarray,
    chunk_limit: int = 500_000,
) -> np.ndarray:
    total = np.zeros(edges_s.size - 1, dtype=np.int64)
    for s, t in zip(src_trials, tgt_trials):
        total += _count_ccg_pair(s, t, edges_s, chunk_limit=chunk_limit)
    return total


def _triangular_cdf(x: np.ndarray) -> np.ndarray:
    """Exact CDF of U2 - U1 on [-1, 1] where U1, U2 ~ i.i.d. Uniform[0, 1)."""
    out = np.zeros_like(x, dtype=np.float64)
    neg = (x > -1.0) & (x <= 0.0)
    pos = (x > 0.0) & (x < 1.0)
    out[neg] = 0.5 * (1.0 + x[neg]) ** 2
    out[pos] = 1.0 - 0.5 * (1.0 - x[pos]) ** 2
    out[x >= 1.0] = 1.0
    return out


def _exact_interval_jitter_expected(
    src_trials: List[np.ndarray],
    tgt_trials: List[np.ndarray],
    edges_s: np.ndarray,
    jitter_s: float,
) -> np.ndarray:
    """Exact analytical expectation under disjoint-interval uniform jitter (Amarasingham et al., 2012).

    Uses sparse per-trial interval-count cross-correlation and bin-sliced integration of the
    triangular density of (U2 - U1) so memory stays O(n_bins) regardless of recording span or
    max_lag_ms / jitter_ms ratio.
    """
    n_bins = edges_s.size - 1
    max_edge = float(max(abs(edges_s[0]), abs(edges_s[-1])))
    m_max = int(np.ceil(max_edge / jitter_s)) + 1
    offsets = np.arange(-m_max, m_max + 1, dtype=np.int64)
    c12 = np.zeros(offsets.size, dtype=np.int64)

    for s, t in zip(src_trials, tgt_trials):
        if s.size == 0 or t.size == 0:
            continue
        max_abs = max(float(np.max(np.abs(s))), float(np.max(np.abs(t))))
        if max_abs / jitter_s > 1e12:
            raise ValueError(
                "cross_correlogram: spike time magnitude divided by jitter_s exceeds 1e12 "
                "(floating-point precision limit for interval jitter)."
            )
        m1 = np.floor(s / jitter_s).astype(np.int64)
        m2 = np.floor(t / jitter_s).astype(np.int64)
        u1, cnt1 = np.unique(m1, return_counts=True)
        u2, cnt2 = np.unique(m2, return_counts=True)
        for o_idx, dm in enumerate(offsets.tolist()):
            shifted = u1 + dm
            pos = np.searchsorted(u2, shifted)
            in_b = pos < u2.size
            if not np.any(in_b):
                continue
            pos_in = pos[in_b]
            hit = u2[pos_in] == shifted[in_b]
            if np.any(hit):
                c12[o_idx] += int(np.sum(cnt1[in_b][hit] * cnt2[pos_in[hit]]))

    # Accumulate only nonzero interval offsets across their overlapping lag bins: O(n_bins) memory.
    expected = np.zeros(n_bins, dtype=np.float64)
    left_edges = edges_s[:-1]
    right_edges = edges_s[1:]
    nz_idx = np.flatnonzero(c12 > 0)
    for o_idx in nz_idx.tolist():
        dm = float(offsets[o_idx])
        weight = float(c12[o_idx])
        k_lo = int(np.searchsorted(right_edges, (dm - 1.0) * jitter_s, side="right"))
        k_hi = int(np.searchsorted(left_edges, (dm + 1.0) * jitter_s, side="left"))
        if k_hi > k_lo:
            a_u = left_edges[k_lo:k_hi] / jitter_s - dm
            b_u = right_edges[k_lo:k_hi] / jitter_s - dm
            expected[k_lo:k_hi] += weight * (_triangular_cdf(b_u) - _triangular_cdf(a_u))
    return expected


def _run_ccg_jitter_surrogates(
    src_trials: List[np.ndarray],
    tgt_trials: List[np.ndarray],
    edges_s: np.ndarray,
    jitter_s: float,
    expected_counts: np.ndarray,
    obs_excess: np.ndarray,
    n_surr: int,
    alpha: float,
    gen: np.random.Generator,
) -> Dict[str, Any]:
    """Run exact two-train disjoint-interval jitter surrogates with pointwise + global max-stat inference."""
    n_bins = edges_s.size - 1

    # Precompute interval bases floor(t / J) * J once per trial.
    src_bases = [np.floor(s / jitter_s) * jitter_s for s in src_trials]
    tgt_bases = [np.floor(t / jitter_s) * jitter_s for t in tgt_trials]

    surr_excess = np.empty((n_surr, n_bins), dtype=np.float64)
    for b in range(n_surr):
        sj = [
            np.sort(base + gen.uniform(0.0, jitter_s, size=base.size))
            if base.size > 0
            else base
            for base in src_bases
        ]
        tj = [
            np.sort(base + gen.uniform(0.0, jitter_s, size=base.size))
            if base.size > 0
            else base
            for base in tgt_bases
        ]
        cnt_b = _count_ccg_trials(sj, tj, edges_s)
        surr_excess[b] = cnt_b.astype(np.float64) - expected_counts

    p_exc = np.empty(n_bins, dtype=np.float64)
    p_inh = np.empty(n_bins, dtype=np.float64)
    for k in range(n_bins):
        col = surr_excess[:, k]
        n_ge = _count_at_least_as_extreme(col, float(obs_excess[k]), "greater")
        n_le = _count_at_least_as_extreme(col, float(obs_excess[k]), "less")
        p_exc[k] = float(_p_from_count(n_ge, n_surr, "greater"))
        p_inh[k] = float(_p_from_count(n_le, n_surr, "less"))

    q_exc = fdr_correct(p_exc, method="bh")
    q_inh = fdr_correct(p_inh, method="bh")

    surr_max = np.max(surr_excess, axis=1)
    surr_min = np.min(surr_excess, axis=1)
    obs_max = float(np.max(obs_excess))
    obs_min = float(np.min(obs_excess))
    p_glob_exc = float(
        _p_from_count(_count_at_least_as_extreme(surr_max, obs_max, "greater"), n_surr, "greater")
    )
    p_glob_inh = float(
        _p_from_count(_count_at_least_as_extreme(surr_min, obs_min, "less"), n_surr, "less")
    )
    # Two-sided simultaneous bands allocate alpha/2 to each global extremum tail (Fujisawa et al., 2008).
    upper_band = float(np.quantile(surr_max, 1.0 - 0.5 * alpha))
    lower_band = float(np.quantile(surr_min, 0.5 * alpha))
    surr_std = np.std(surr_excess, axis=0, ddof=1) if n_surr > 1 else np.full(n_bins, np.nan)
    return {
        "p_excitatory": p_exc,
        "p_inhibitory": p_inh,
        "q_excitatory": q_exc,
        "q_inhibitory": q_inh,
        "p_global_excitatory": p_glob_exc,
        "p_global_inhibitory": p_glob_inh,
        "global_upper_band_counts": upper_band,
        "global_lower_band_counts": lower_band,
        "surrogate_std_counts": surr_std,
    }
