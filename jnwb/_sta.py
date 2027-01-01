"""Private computational helpers for :func:`jnwb.spiking.spike_triggered_average`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ._sfc import _validate_field, _validate_spike_list
from ._units import require_positive_fs
from .permutation import _TIE_RTOL, _p_from_count
from .statistics import fdr_correct

_VALID_STA_SURROGATES = ("circular_shift", "trial_shuffle")
_VALID_STA_DETREND = (None, "constant")
_MAX_STA_LAGS = 200_000
_CHUNK_BYTES = 8 * 1024 * 1024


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


def _validate_window_pair(pair: Any, label: str, func_name: str) -> Tuple[float, float]:
    if isinstance(pair, (str, bytes, set, frozenset, dict)) or not hasattr(pair, "__len__") or len(pair) != 2:
        raise ValueError(f"{func_name}: {label} must be a (start_ms, end_ms) pair; got {pair!r}.")
    try:
        raw_lo, raw_hi = pair[0], pair[1]
    except TypeError as exc:
        raise ValueError(f"{func_name}: {label} must be an indexable (start_ms, end_ms) pair; got {pair!r}.") from exc
    lo = _to_finite_float(raw_lo, f"{label}[0]", func_name)
    hi = _to_finite_float(raw_hi, f"{label}[1]", func_name)
    if lo >= hi:
        raise ValueError(f"{func_name}: {label} must satisfy start_ms < end_ms; got ({lo}, {hi}).")
    return lo, hi


def _validate_sta_inputs(
    spike_times: Any,
    field: Any,
    fs: Any,
    win_ms: Any,
    t0_s: Any,
    baseline_ms: Any,
    detrend: Any,
    n_surrogates: Any,
    surrogate_method: Any,
    alpha: Any,
    func_name: str,
) -> Dict[str, Any]:
    field_2d, is_1d = _validate_field(field, func_name)
    n_trials, n_times = field_2d.shape
    spike_list = _validate_spike_list(spike_times, n_trials, is_1d, func_name)

    require_positive_fs(fs, func_name)
    fs_val = float(fs)
    t0_val = _to_finite_float(t0_s, "t0_s", func_name)
    w_start, w_end = _validate_window_pair(win_ms, "win_ms", func_name)

    with np.errstate(over="ignore", invalid="ignore"):
        s_start = w_start * (fs_val / 1000.0)
        s_end = w_end * (fs_val / 1000.0)
    if not (np.isfinite(s_start) and np.isfinite(s_end)):
        raise ValueError(
            f"{func_name}: win_ms={win_ms!r} at fs={fs_val:g} Hz overflows sample indexing."
        )
    i64_limit = float(np.iinfo(np.int64).max // 2)
    if abs(s_start) > i64_limit or abs(s_end) > i64_limit:
        raise ValueError(
            f"{func_name}: win_ms={win_ms!r} at fs={fs_val:g} Hz exceeds int64 sample range."
        )
    i_start = int(np.round(s_start))
    i_end = int(np.round(s_end))
    if i_end <= i_start:
        raise ValueError(
            f"{func_name}: win_ms={win_ms!r} spans fewer than 2 samples at fs={fs_val:g} Hz."
        )
    n_lags = i_end - i_start + 1
    if n_lags > _MAX_STA_LAGS:
        raise ValueError(
            f"{func_name}: win_ms produces {n_lags} lag samples, exceeding limit {_MAX_STA_LAGS}."
        )
    lags_samples = np.arange(i_start, i_end + 1, dtype=np.int64)
    lags_ms = lags_samples.astype(np.float64) * (1000.0 / fs_val)

    if detrend not in _VALID_STA_DETREND:
        raise ValueError(f"{func_name}: detrend must be one of {_VALID_STA_DETREND}; got {detrend!r}.")
    if detrend is not None and baseline_ms is not None:
        raise ValueError(
            f"{func_name}: detrend={detrend!r} and baseline_ms cannot both be specified; "
            "choose one per-snippet offset removal."
        )

    base_mask: Optional[np.ndarray] = None
    base_pair: Optional[Tuple[float, float]] = None
    if baseline_ms is not None:
        b_lo, b_hi = _validate_window_pair(baseline_ms, "baseline_ms", func_name)
        if b_lo < lags_ms[0] - 1e-12 or b_hi > lags_ms[-1] + 1e-12:
            raise ValueError(
                f"{func_name}: baseline_ms={baseline_ms!r} must lie inside lag window "
                f"[{lags_ms[0]:g}, {lags_ms[-1]:g}] ms."
            )
        base_pair = (b_lo, b_hi)
        base_mask = (lags_ms >= b_lo - 1e-12) & (lags_ms <= b_hi + 1e-12)
        if not np.any(base_mask):
            raise ValueError(
                f"{func_name}: baseline_ms={baseline_ms!r} selects no lag samples inside "
                f"[{lags_ms[0]:g}, {lags_ms[-1]:g}] ms."
            )

    if isinstance(n_surrogates, (bool, np.bool_)) or not isinstance(n_surrogates, (int, np.integer)):
        raise ValueError(
            f"{func_name}: n_surrogates must be a non-negative integer; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    if n_surr < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surrogates!r}.")

    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_STA_SURROGATES:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_STA_SURROGATES}; "
            f"got {surrogate_method!r}."
        )
    if surrogate_method == "trial_shuffle" and n_trials < 2:
        raise ValueError(
            f"{func_name}: surrogate_method='trial_shuffle' requires 2-D field with n_trials >= 2; "
            f"got {n_trials} trial(s)."
        )

    alpha_val = _to_finite_float(alpha, "alpha", func_name)
    if not (0.0 < alpha_val < 1.0):
        raise ValueError(f"{func_name}: alpha must lie strictly inside (0, 1); got {alpha!r}.")

    return {
        "field_2d": field_2d,
        "is_1d": is_1d,
        "spike_list": spike_list,
        "fs": fs_val,
        "t0_s": t0_val,
        "win_ms": (w_start, w_end),
        "i_start": i_start,
        "i_end": i_end,
        "lags_samples": lags_samples,
        "lags_ms": lags_ms,
        "baseline_ms": base_pair,
        "base_mask": base_mask,
        "detrend": detrend,
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "alpha": alpha_val,
    }


def _extract_valid_spike_positions(
    spike_list: List[np.ndarray],
    n_times: int,
    fs: float,
    t0_s: float,
    i_start: int,
    i_end: int,
) -> Tuple[List[np.ndarray], int, int, int, int]:
    """Convert spikes in seconds to valid interior continuous sample indices ``u``.

    Snaps timestamps within ``1e-12`` samples of exact integers (matching
    ``_sfc.py``) so exact boundary spikes like ``(0.12 - 0.1) * 1000`` are not
    silently dropped by floating-point round-off.
    """
    i_min = max(0, -i_start)
    i_max = (n_times - 1) - max(0, i_end)
    n_total = 0
    n_used = 0
    valid_u: List[np.ndarray] = []
    for st in spike_list:
        n_total += int(st.size)
        if st.size == 0 or i_max < i_min:
            valid_u.append(np.empty(0, dtype=np.float64))
            continue
        with np.errstate(over="ignore", invalid="ignore"):
            u = (st - t0_s) * fs
        finite_u = np.isfinite(u)
        u_fin = u[finite_u]
        if u_fin.size == 0:
            valid_u.append(np.empty(0, dtype=np.float64))
            continue
        nearest = np.round(u_fin)
        u_snapped = np.where(np.abs(u_fin - nearest) <= 1e-12, nearest, u_fin)
        keep = (u_snapped >= float(i_min)) & (u_snapped <= float(i_max))
        u_kept = np.asarray(u_snapped[keep], dtype=np.float64)
        valid_u.append(u_kept)
        n_used += int(u_kept.size)
    return valid_u, n_total, n_used, i_min, i_max


def _gather_interpolated_chunk(
    trace: np.ndarray,
    u_chunk: np.ndarray,
    lags_samples: np.ndarray,
    n_times: int,
) -> np.ndarray:
    """Linearly interpolate ``(len(u_chunk), len(lags_samples))`` snippets from 1-D ``trace``."""
    idx0 = np.floor(u_chunk).astype(np.int64)
    frac = u_chunk - idx0
    pos0 = idx0[:, None] + lags_samples[None, :]
    if not np.any(frac != 0.0):
        return trace[pos0]
    pos1 = np.minimum(pos0 + 1, n_times - 1)
    return (1.0 - frac)[:, None] * trace[pos0] + frac[:, None] * trace[pos1]


def _compute_sta_mean_and_sem(
    field_scaled: np.ndarray,
    valid_u: List[np.ndarray],
    lags_samples: np.ndarray,
    detrend: Optional[str],
    base_mask: Optional[np.ndarray],
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute exact chunked STA mean and parallel one-pass SEM."""
    n_trials, n_times = field_scaled.shape
    n_lags = int(lags_samples.size)
    chunk_spikes = max(1, _CHUNK_BYTES // max(1, n_lags * 8))

    n_acc = 0
    mean_acc = np.zeros(n_lags, dtype=np.float64)
    m2_acc = np.zeros(n_lags, dtype=np.float64)

    for tr in range(n_trials):
        u_tr = valid_u[tr]
        m_tr = int(u_tr.size)
        if m_tr == 0:
            continue
        trace = field_scaled[tr]
        for start in range(0, m_tr, chunk_spikes):
            stop = min(start + chunk_spikes, m_tr)
            snips = _gather_interpolated_chunk(trace, u_tr[start:stop], lags_samples, n_times)
            if detrend == "constant":
                snips = snips - np.mean(snips, axis=1, keepdims=True)
            elif base_mask is not None:
                snips = snips - np.mean(snips[:, base_mask], axis=1, keepdims=True)
            m = int(snips.shape[0])
            c_mean = np.mean(snips, axis=0)
            c_m2 = np.sum((snips - c_mean) ** 2, axis=0)
            if n_acc == 0:
                mean_acc = c_mean
                m2_acc = c_m2
                n_acc = m
            else:
                delta = c_mean - mean_acc
                new_n = n_acc + m
                mean_acc = mean_acc + delta * (m / float(new_n))
                m2_acc = m2_acc + c_m2 + (delta ** 2) * (n_acc * m / float(new_n))
                n_acc = new_n

    if n_acc == 0:
        return np.full(n_lags, np.nan, dtype=np.float64), np.full(n_lags, np.nan, dtype=np.float64)
    if n_acc < 2:
        return mean_acc, np.full(n_lags, np.nan, dtype=np.float64)
    var = np.maximum(m2_acc / float(n_acc - 1), 0.0)
    sem = np.sqrt(var / float(n_acc))
    return mean_acc, sem


def _compute_sta_mean_only(
    field_scaled: np.ndarray,
    u_list: List[np.ndarray],
    lags_samples: np.ndarray,
    detrend: Optional[str],
    base_mask: Optional[np.ndarray],
    n_used: int,
    trial_order: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Fast chunked STA mean for surrogates, using linearity for detrend/baseline."""
    n_trials, n_times = field_scaled.shape
    n_lags = int(lags_samples.size)
    chunk_spikes = max(1, _CHUNK_BYTES // max(1, n_lags * 8))
    acc = np.zeros(n_lags, dtype=np.float64)

    for tr in range(n_trials):
        u_tr = u_list[tr]
        m_tr = int(u_tr.size)
        if m_tr == 0:
            continue
        f_idx = tr if trial_order is None else int(trial_order[tr])
        trace = field_scaled[f_idx]
        for start in range(0, m_tr, chunk_spikes):
            stop = min(start + chunk_spikes, m_tr)
            snips = _gather_interpolated_chunk(trace, u_tr[start:stop], lags_samples, n_times)
            acc += np.sum(snips, axis=0)

    sta = acc / float(n_used)
    if detrend == "constant":
        sta = sta - float(np.mean(sta))
    elif base_mask is not None:
        sta = sta - float(np.mean(sta[base_mask]))
    return sta


def _run_sta_surrogates(
    field_scaled: np.ndarray,
    valid_u: List[np.ndarray],
    lags_samples: np.ndarray,
    detrend: Optional[str],
    base_mask: Optional[np.ndarray],
    n_used: int,
    i_min: int,
    i_max: int,
    surrogate_method: str,
    n_surr: int,
    alpha: float,
    gen: np.random.Generator,
) -> Dict[str, Any]:
    """Run integer-sample circular-shift or trial-shuffle STA surrogates with exchangeable FWER."""
    n_trials = field_scaled.shape[0]
    n_lags = int(lags_samples.size)
    span_int = i_max - i_min

    # Compute observed STA through the exact same summation path as surrogates so identical
    # trials under trial_shuffle match bit-for-bit without summation-order tie breakage.
    obs_sta_scaled = _compute_sta_mean_only(
        field_scaled, valid_u, lags_samples, detrend, base_mask, n_used
    )

    # Pre-split integer and fractional spike coordinates so circular shifts preserve exact
    # sub-sample offsets (and linear-interpolation kernel variance) without float-modulo drift.
    pre_idx0: List[np.ndarray] = []
    pre_frac: List[np.ndarray] = []
    pre_all_int: List[bool] = []
    if surrogate_method == "circular_shift":
        for u_tr in valid_u:
            idx0 = np.floor(u_tr).astype(np.int64)
            frac = u_tr - idx0
            pre_idx0.append(idx0)
            pre_frac.append(frac)
            pre_all_int.append(bool(u_tr.size == 0 or not np.any(frac != 0.0)))

    surr_stas = np.empty((n_surr, n_lags), dtype=np.float64)
    for b in range(n_surr):
        if surrogate_method == "circular_shift":
            if span_int > 0:
                shifted_u: List[np.ndarray] = []
                for idx0, frac, all_int in zip(pre_idx0, pre_frac, pre_all_int):
                    if idx0.size == 0:
                        shifted_u.append(np.empty(0, dtype=np.float64))
                    elif all_int:
                        mod = span_int + 1
                        k_shift = int(gen.integers(0, mod))
                        shifted_u.append((i_min + np.mod(idx0 - i_min + k_shift, mod)).astype(np.float64))
                    else:
                        k_shift = int(gen.integers(0, span_int))
                        shifted_u.append(
                            (i_min + np.mod(idx0 - i_min + k_shift, span_int)).astype(np.float64) + frac
                        )
            else:
                shifted_u = valid_u
            surr_stas[b] = _compute_sta_mean_only(
                field_scaled, shifted_u, lags_samples, detrend, base_mask, n_used
            )
        else:
            perm = gen.permutation(n_trials)
            surr_stas[b] = _compute_sta_mean_only(
                field_scaled, valid_u, lags_samples, detrend, base_mask, n_used, trial_order=perm
            )

    surr_mean = np.mean(surr_stas, axis=0)
    surr_std = np.std(surr_stas, axis=0, ddof=1) if n_surr >= 2 else np.full(n_lags, np.nan)

    sta_z = np.full(n_lags, np.nan, dtype=np.float64)
    pos_sd = np.isfinite(surr_std) & (surr_std > 0.0)
    if np.any(pos_sd):
        sta_z[pos_sd] = (obs_sta_scaled[pos_sd] - surr_mean[pos_sd]) / surr_std[pos_sd]

    # Scale-invariant round-off floor prevents spurious tie breaks at cancelling lags or identical trials.
    curve_scale = max(float(np.max(np.abs(obs_sta_scaled))), float(np.max(np.abs(surr_stas))))
    atol_round = _TIE_RTOL * curve_scale

    # Pointwise two-sided Phipson-Smyth p-values (exact exchangeability on raw curve values).
    tol_pt = np.maximum(atol_round, _TIE_RTOL * np.abs(obs_sta_scaled))
    cnt_ge = np.sum(surr_stas >= obs_sta_scaled[None, :] - tol_pt[None, :], axis=0)
    cnt_le = np.sum(surr_stas <= obs_sta_scaled[None, :] + tol_pt[None, :], axis=0)
    min_tail = np.minimum(cnt_ge, cnt_le)
    p_values = np.minimum(1.0, 2.0 * (1.0 + min_tail) / float(n_surr + 1))
    q_values = np.asarray(fdr_correct(p_values, method="bh"), dtype=np.float64)

    # Exact exchangeable global max-deviation FWER using symmetric grand mean across {obs, surr_1..B}.
    grand_mean = (obs_sta_scaled + np.sum(surr_stas, axis=0)) / float(n_surr + 1)
    obs_dev = float(np.max(np.abs(obs_sta_scaled - grand_mean)))
    surr_devs = np.max(np.abs(surr_stas - grand_mean[None, :]), axis=1)
    dev_tol = max(atol_round, _TIE_RTOL * abs(obs_dev))
    glob_cnt = int(np.sum(surr_devs >= obs_dev - dev_tol))
    p_global = float(_p_from_count(glob_cnt, n_surr, "greater"))

    # Two-sided simultaneous (alpha / 2 per tail) acceptance bands centered on surrogate_mean.
    half_alpha = 0.5 * alpha
    surr_centered = surr_stas - surr_mean[None, :]
    upper_offset = float(np.quantile(np.max(surr_centered, axis=1), 1.0 - half_alpha))
    lower_offset = float(np.quantile(np.min(surr_centered, axis=1), half_alpha))
    global_upper = surr_mean + upper_offset
    global_lower = surr_mean + lower_offset

    return {
        "surrogate_mean_scaled": surr_mean,
        "surrogate_std_scaled": surr_std,
        "sta_z": sta_z,
        "p_values": p_values,
        "q_values": q_values,
        "p_global": p_global,
        "global_upper_scaled": global_upper,
        "global_lower_scaled": global_lower,
    }
