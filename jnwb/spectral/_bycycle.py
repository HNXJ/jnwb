"""Time-domain cycle-by-cycle neural oscillation waveform analysis (Cole & Voytek, 2019).

Segments 1-D or 2-D continuous signals into individual oscillation cycles using
bandpass-guided extremum localization on the demeaned (optionally low-pass
filtered) waveform, extracts cycle-by-cycle period, amplitude, rise-decay
symmetry, peak-trough symmetry, and monotonicity, and classifies contiguous
oscillatory bursts from amplitude fraction, amplitude consistency, period
consistency, and flank monotonicity.
"""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.stats import rankdata

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._pop_coupling import _parse_float_param
from .._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class

_VALID_CENTER_EXTREMA = ("peak", "trough")
_MAX_FILTER_ORDER = 12


def _parse_int_range(
    val: Any,
    label: str,
    min_value: int,
    max_value: Optional[int],
    func_name: str,
) -> int:
    if isinstance(val, (bool, np.bool_)) or not isinstance(val, (int, np.integer)):
        raise ValueError(f"{func_name}: {label} must be an integer; got {val!r}.")
    iv = int(val)
    if iv < min_value:
        raise ValueError(f"{func_name}: {label} must be >= {min_value}; got {iv}.")
    if max_value is not None and iv > max_value:
        raise ValueError(f"{func_name}: {label} must be <= {max_value}; got {iv}.")
    return iv


def _validate_signal_2d(data: Any, func_name: str) -> Tuple[np.ndarray, bool]:
    """Validate 1-D (n_times,) or 2-D (n_trials, n_times) finite real array."""
    if (
        isinstance(data, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(data)
        or _is_dataframe_like(data)
    ):
        raise ValueError(
            f"{func_name}: data must be a 1-D or 2-D real numeric array; "
            f"got {type(data).__name__}."
        )
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        arr = np.asarray(data)
    except Exception as exc:
        raise ValueError(f"{func_name}: data must be a real numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    try:
        arr_f = np.asarray(arr, dtype=np.float64)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{func_name}: data could not be converted to float64.") from exc
    if arr_f.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: data must be 1-D (n_times,) or 2-D (n_trials, n_times); "
            f"got shape {arr_f.shape}."
        )
    if arr_f.size == 0 or not np.all(np.isfinite(arr_f)):
        raise ValueError(f"{func_name}: data must be non-empty and finite.")
    is_2d = arr_f.ndim == 2
    arr_2d = arr_f if is_2d else arr_f[np.newaxis, :]
    if arr_2d.shape[0] < 1 or arr_2d.shape[1] < 16:
        raise ValueError(
            f"{func_name}: requires at least 1 trial and 16 time samples; "
            f"got shape {arr_f.shape}."
        )
    return arr_2d, is_2d


def _validate_freq_range(f_range_hz: Any, fs_val: float, func_name: str) -> Tuple[float, float]:
    if isinstance(f_range_hz, (str, bytes, dict, set, frozenset)) or _contains_bool_element(
        f_range_hz
    ):
        raise ValueError(f"{func_name}: f_range_hz must be an ordered 2-tuple (f_low, f_high) in Hz.")
    try:
        seq = list(f_range_hz)
    except TypeError as exc:
        raise ValueError(
            f"{func_name}: f_range_hz must be an ordered 2-tuple (f_low, f_high) in Hz."
        ) from exc
    if len(seq) != 2:
        raise ValueError(
            f"{func_name}: f_range_hz must have exactly 2 entries (f_low, f_high); got {len(seq)}."
        )
    f_low = _parse_float_param(seq[0], "f_range_hz[0]", allow_zero=False, func_name=func_name)
    f_high = _parse_float_param(seq[1], "f_range_hz[1]", allow_zero=False, func_name=func_name)
    nyq = 0.5 * fs_val
    if f_low >= f_high:
        raise ValueError(
            f"{func_name}: f_range_hz must satisfy f_low < f_high; got ({f_low:g}, {f_high:g})."
        )
    if f_high >= nyq:
        raise ValueError(
            f"{func_name}: f_range_hz upper edge ({f_high:g} Hz) must be strictly below "
            f"Nyquist ({nyq:g} Hz)."
        )
    return f_low, f_high


def _parse_unit_interval(val: Any, label: str, func_name: str) -> float:
    fv = _parse_float_param(val, label, allow_zero=True, func_name=func_name)
    if fv > 1.0:
        raise ValueError(f"{func_name}: {label} must be in [0, 1]; got {fv!r}.")
    return fv


def _validate_bycycle_inputs(
    data: Any,
    fs: Any,
    f_range_hz: Any,
    lowpass_hz: Any,
    filter_order: Any,
    center_extrema: Any,
    amp_fraction_threshold: Any,
    amp_consistency_threshold: Any,
    period_consistency_threshold: Any,
    monotonicity_threshold: Any,
    min_n_cycles: Any,
    func_name: str,
) -> Dict[str, Any]:
    arr_2d, is_2d = _validate_signal_2d(data, func_name)
    fs_val = _parse_float_param(fs, "fs", allow_zero=False, func_name=func_name)
    with np.errstate(over="ignore"):
        dt_ms_check = 1000.0 / fs_val
    if not math.isfinite(dt_ms_check):
        raise ValueError(f"{func_name}: fs={fs_val!r} is too small (1000 / fs overflows float64).")
    f_low, f_high = _validate_freq_range(f_range_hz, fs_val, func_name)

    lp_val: Optional[float]
    if lowpass_hz is None:
        lp_val = None
    else:
        lp_val = _parse_float_param(lowpass_hz, "lowpass_hz", allow_zero=False, func_name=func_name)
        nyq = 0.5 * fs_val
        if lp_val <= f_high or lp_val >= nyq:
            raise ValueError(
                f"{func_name}: lowpass_hz ({lp_val:g} Hz) must lie strictly inside "
                f"(f_high={f_high:g}, Nyquist={nyq:g}) Hz."
            )

    order_i = _parse_int_range(filter_order, "filter_order", 1, _MAX_FILTER_ORDER, func_name)
    if not isinstance(center_extrema, str) or center_extrema not in _VALID_CENTER_EXTREMA:
        raise ValueError(
            f"{func_name}: center_extrema must be one of {_VALID_CENTER_EXTREMA}; "
            f"got {center_extrema!r}."
        )

    amp_frac_th = _parse_unit_interval(amp_fraction_threshold, "amp_fraction_threshold", func_name)
    amp_cons_th = _parse_unit_interval(
        amp_consistency_threshold, "amp_consistency_threshold", func_name
    )
    per_cons_th = _parse_unit_interval(
        period_consistency_threshold, "period_consistency_threshold", func_name
    )
    mono_th = _parse_unit_interval(monotonicity_threshold, "monotonicity_threshold", func_name)
    min_cyc_i = _parse_int_range(min_n_cycles, "min_n_cycles", 1, None, func_name)

    sos_bp = butter(order_i, [f_low, f_high], btype="bandpass", fs=fs_val, output="sos")
    min_len_bp = 3 * (2 * sos_bp.shape[0] + 1) + 1
    sos_lp = (
        butter(order_i, lp_val, btype="lowpass", fs=fs_val, output="sos")
        if lp_val is not None
        else None
    )
    min_len_lp = 3 * (2 * sos_lp.shape[0] + 1) + 1 if sos_lp is not None else 0
    min_required = max(16, min_len_bp, min_len_lp)
    if arr_2d.shape[1] < min_required:
        raise ValueError(
            f"{func_name}: n_times={arr_2d.shape[1]} is too short for zero-phase SOS filtering "
            f"at filter_order={order_i} (need at least {min_required} samples)."
        )

    return {
        "arr_2d": arr_2d,
        "is_2d": is_2d,
        "n_trials": int(arr_2d.shape[0]),
        "n_times": int(arr_2d.shape[1]),
        "fs": fs_val,
        "f_range_hz": (f_low, f_high),
        "lowpass_hz": lp_val,
        "filter_order": order_i,
        "center_extrema": center_extrema,
        "amp_fraction_threshold": amp_frac_th,
        "amp_consistency_threshold": amp_cons_th,
        "period_consistency_threshold": per_cons_th,
        "monotonicity_threshold": mono_th,
        "min_n_cycles": min_cyc_i,
        "sos_bp": sos_bp,
        "sos_lp": sos_lp,
    }


def _find_alternating_extrema(
    x_shape: np.ndarray,
    x_narrow: np.ndarray,
) -> List[Tuple[int, int]]:
    """Locate alternating peaks and troughs on x_shape bracketed by x_narrow zero-crossings.

    Returns a strictly alternating sequence of ``(kind, sample_idx)`` with
    ``kind == 1`` for peak and ``kind == -1`` for trough.
    """
    signs = np.sign(x_narrow)
    nz = np.flatnonzero(signs != 0.0)
    if nz.size < 2:
        return []
    # Forward-fill exact zeros from the preceding non-zero sign; fill leading zeros from first.
    filled = signs.copy()
    filled[: nz[0]] = signs[nz[0]]
    zero_idx = np.flatnonzero(filled == 0.0)
    if zero_idx.size > 0:
        # Each zero inherits the nearest preceding non-zero sign.
        prev_pos = np.searchsorted(nz, zero_idx, side="right") - 1
        filled[zero_idx] = signs[nz[prev_pos]]

    transitions = np.flatnonzero(filled[:-1] != filled[1:])
    if transitions.size < 2:
        return []

    events: List[Tuple[int, int]] = []
    for k in range(transitions.size - 1):
        i0 = int(transitions[k]) + 1
        i1 = int(transitions[k + 1]) + 1
        if i1 <= i0:
            continue
        lobe_sign = float(filled[i0])
        seg = x_shape[i0:i1]
        if lobe_sign > 0.0:
            idx = i0 + int(np.argmax(seg))
            events.append((1, idx))
        else:
            idx = i0 + int(np.argmin(seg))
            events.append((-1, idx))
    return events


def _find_flank_midpoint_crossing(
    x_shape: np.ndarray,
    i0: int,
    i1: int,
    *,
    rising: bool,
) -> float:
    """Sub-sample linear-interpolated half-amplitude crossing on flank [i0, i1].

    Uses the mean of all strict directional midpoint crossings and exact
    midpoint sample hits (without double-weighting exact hits) for exact
    time-reversal symmetry even on noisy non-monotonic flanks. Returns NaN if
    the flank is inverted or flat.
    """
    y = x_shape[i0 : i1 + 1]
    y0 = float(y[0])
    y1 = float(y[-1])
    if rising:
        if y1 <= y0:
            return float("nan")
        mid = 0.5 * (y0 + y1)
        exact_idx = np.flatnonzero(y == mid)
        strict_mask = (y[:-1] < mid) & (y[1:] > mid)
        strict_idx = np.flatnonzero(strict_mask)
        parts = []
        if exact_idx.size > 0:
            parts.append(i0 + exact_idx.astype(np.float64))
        if strict_idx.size > 0:
            dy = y[strict_idx + 1] - y[strict_idx]
            parts.append(i0 + strict_idx + (mid - y[strict_idx]) / dy)
        if not parts:
            return float("nan")
        return float(np.mean(np.concatenate(parts)))
    if y0 <= y1:
        return float("nan")
    mid = 0.5 * (y0 + y1)
    exact_idx = np.flatnonzero(y == mid)
    strict_mask = (y[:-1] > mid) & (y[1:] < mid)
    strict_idx = np.flatnonzero(strict_mask)
    parts = []
    if exact_idx.size > 0:
        parts.append(i0 + exact_idx.astype(np.float64))
    if strict_idx.size > 0:
        dy = y[strict_idx] - y[strict_idx + 1]
        parts.append(i0 + strict_idx + (y[strict_idx] - mid) / dy)
    if not parts:
        return float("nan")
    return float(np.mean(np.concatenate(parts)))


def _extract_trial_cycles(
    x_unit: np.ndarray,
    scale2: float,
    trial_scale: float,
    trial_idx: int,
    cfg: Dict[str, Any],
    func_name: str,
) -> List[Dict[str, Any]]:
    """Segment one demeaned unit-scaled trial into individual cycles and features."""
    x_narrow = sosfiltfilt(cfg["sos_bp"], x_unit)
    x_shape = sosfiltfilt(cfg["sos_lp"], x_unit) if cfg["sos_lp"] is not None else x_unit
    if not (np.all(np.isfinite(x_narrow)) and np.all(np.isfinite(x_shape))):
        raise ValueError(
            f"{func_name}: zero-phase SOS filter produced non-finite output; "
            f"check f_range_hz={cfg['f_range_hz']!r}, lowpass_hz={cfg['lowpass_hz']!r}, "
            f"and filter_order={cfg['filter_order']} against fs={cfg['fs']!r}."
        )
    # Suppress floating-point round-off dust (e.g., pure linear ramp under odd_ext).
    if float(np.max(np.abs(x_narrow))) <= 1e-12:
        return []
    events = _find_alternating_extrema(x_shape, x_narrow)
    if len(events) < 3:
        return []

    center_kind = 1 if cfg["center_extrema"] == "peak" else -1
    dt_ms = 1000.0 / cfg["fs"]
    log_scale = math.log(scale2) + math.log(trial_scale)
    rows: List[Dict[str, Any]] = []

    for j in range(1, len(events) - 1):
        k_prev, s_start = events[j - 1]
        k_cent, s_center = events[j]
        k_next, s_end = events[j + 1]
        if k_cent != center_kind or k_prev == center_kind or k_next == center_kind:
            continue
        if not (s_start < s_center < s_end):
            continue

        period_samples = float(s_end - s_start)
        period_ms = period_samples * dt_ms

        if center_kind == 1:
            # Trough -> Peak -> Trough
            time_rise_ms = float(s_center - s_start) * dt_ms
            time_decay_ms = float(s_end - s_center) * dt_ms
            v_rise_u = float(x_shape[s_center] - x_shape[s_start])
            v_decay_u = float(x_shape[s_center] - x_shape[s_end])
            v_peak_u = float(x_shape[s_center])
            v_trough_u = 0.5 * float(x_shape[s_start] + x_shape[s_end])
            t_rise_mid = _find_flank_midpoint_crossing(x_shape, s_start, s_center, rising=True)
            t_decay_mid = _find_flank_midpoint_crossing(x_shape, s_center, s_end, rising=False)
            if math.isfinite(t_rise_mid) and math.isfinite(t_decay_mid) and t_decay_mid > t_rise_mid:
                time_peak_ms = (t_decay_mid - t_rise_mid) * dt_ms
                time_trough_ms = period_ms - time_peak_ms
                pts = time_peak_ms / period_ms
            else:
                time_peak_ms = float("nan")
                time_trough_ms = float("nan")
                pts = float("nan")
            mono_rise = float(np.mean(np.diff(x_shape[s_start : s_center + 1]) > 0.0))
            mono_decay = float(np.mean(np.diff(x_shape[s_center : s_end + 1]) < 0.0))
        else:
            # Peak -> Trough -> Peak
            time_decay_ms = float(s_center - s_start) * dt_ms
            time_rise_ms = float(s_end - s_center) * dt_ms
            v_decay_u = float(x_shape[s_start] - x_shape[s_center])
            v_rise_u = float(x_shape[s_end] - x_shape[s_center])
            v_peak_u = 0.5 * float(x_shape[s_start] + x_shape[s_end])
            v_trough_u = float(x_shape[s_center])
            t_decay_mid = _find_flank_midpoint_crossing(x_shape, s_start, s_center, rising=False)
            t_rise_mid = _find_flank_midpoint_crossing(x_shape, s_center, s_end, rising=True)
            if math.isfinite(t_decay_mid) and math.isfinite(t_rise_mid) and t_rise_mid > t_decay_mid:
                time_trough_ms = (t_rise_mid - t_decay_mid) * dt_ms
                time_peak_ms = period_ms - time_trough_ms
                pts = time_peak_ms / period_ms
            else:
                time_peak_ms = float("nan")
                time_trough_ms = float("nan")
                pts = float("nan")
            mono_decay = float(np.mean(np.diff(x_shape[s_start : s_center + 1]) < 0.0))
            mono_rise = float(np.mean(np.diff(x_shape[s_center : s_end + 1]) > 0.0))

        v_amp_u = 0.5 * (v_rise_u + v_decay_u)
        log_rise = math.log(v_rise_u) + log_scale if v_rise_u > 0.0 else float("-inf")
        log_decay = math.log(v_decay_u) + log_scale if v_decay_u > 0.0 else float("-inf")
        log_amp = math.log(v_amp_u) + log_scale if v_amp_u > 0.0 else float("-inf")
        with np.errstate(over="ignore", under="ignore"):
            v_rise = (v_rise_u * scale2) * trial_scale
            v_decay = (v_decay_u * scale2) * trial_scale
            v_amp = (v_amp_u * scale2) * trial_scale
            v_peak = (v_peak_u * scale2) * trial_scale
            v_trough = (v_trough_u * scale2) * trial_scale

        rows.append(
            {
                "trial_index": trial_idx,
                "sample_start": s_start,
                "sample_center": s_center,
                "sample_end": s_end,
                "time_start_ms": float(s_start) * dt_ms,
                "time_center_ms": float(s_center) * dt_ms,
                "time_end_ms": float(s_end) * dt_ms,
                "period_ms": period_ms,
                "time_rise_ms": time_rise_ms,
                "time_decay_ms": time_decay_ms,
                "time_peak_ms": time_peak_ms,
                "time_trough_ms": time_trough_ms,
                "volt_amp": float(v_amp),
                "volt_rise": float(v_rise),
                "volt_decay": float(v_decay),
                "volt_peak": float(v_peak),
                "volt_trough": float(v_trough),
                "log_amp": float(log_amp),
                "log_rise": float(log_rise),
                "log_decay": float(log_decay),
                "valid_flanks": bool(v_rise_u > 0.0 and v_decay_u > 0.0),
                "rise_decay_symmetry": time_rise_ms / period_ms,
                "peak_trough_symmetry": pts,
                "monotonicity": 0.5 * (mono_rise + mono_decay),
            }
        )
    return rows


def _log_ratio(la: float, lb: float) -> float:
    """Return min(a, b) / max(a, b) from log(a), log(b) without underflow/overflow."""
    return math.exp(-abs(la - lb))


def _score_burst_cycles(
    trial_index: np.ndarray,
    sample_start: np.ndarray,
    sample_end: np.ndarray,
    period_ms: np.ndarray,
    log_amp: np.ndarray,
    log_rise: np.ndarray,
    log_decay: np.ndarray,
    valid_flanks: np.ndarray,
    monotonicity: np.ndarray,
    cfg: Dict[str, Any],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute amp_fraction, flank-level amp_consistency, period_consistency, and is_burst mask."""
    n = trial_index.size
    if n == 0:
        empty_f = np.empty(0, dtype=np.float64)
        return empty_f, empty_f.copy(), empty_f.copy(), np.empty(0, dtype=bool)

    # Rank only positive-amplitude cycles so degenerate (<= 0) cycles cannot inflate amp_fraction.
    amp_fraction = np.zeros(n, dtype=np.float64)
    pos_mask = np.isfinite(log_amp)
    n_pos = int(np.sum(pos_mask))
    if n_pos > 0:
        amp_fraction[pos_mask] = rankdata(log_amp[pos_mask], method="max").astype(
            np.float64
        ) / float(n_pos)

    amp_consistency = np.full(n, np.nan, dtype=np.float64)
    period_consistency = np.full(n, np.nan, dtype=np.float64)
    is_peak_center = cfg["center_extrema"] == "peak"

    for c in range(1, n - 1):
        same_prev = (trial_index[c] == trial_index[c - 1]) and (sample_start[c] == sample_end[c - 1])
        same_next = (trial_index[c] == trial_index[c + 1]) and (sample_end[c] == sample_start[c + 1])
        if not (same_prev and same_next):
            continue
        p0, p1, p2 = float(period_ms[c - 1]), float(period_ms[c]), float(period_ms[c + 1])
        period_consistency[c] = min(min(p1, p0) / max(p1, p0), min(p1, p2) / max(p1, p2))

        if not (valid_flanks[c - 1] and valid_flanks[c] and valid_flanks[c + 1]):
            amp_consistency[c] = 0.0
        elif is_peak_center:
            # Peak-centered: adjacent flanks (decay[c-1], rise[c]), (rise[c], decay[c]), (decay[c], rise[c+1])
            amp_consistency[c] = min(
                _log_ratio(float(log_decay[c - 1]), float(log_rise[c])),
                _log_ratio(float(log_rise[c]), float(log_decay[c])),
                _log_ratio(float(log_decay[c]), float(log_rise[c + 1])),
            )
        else:
            # Trough-centered: adjacent flanks (rise[c-1], decay[c]), (decay[c], rise[c]), (rise[c], decay[c+1])
            amp_consistency[c] = min(
                _log_ratio(float(log_rise[c - 1]), float(log_decay[c])),
                _log_ratio(float(log_decay[c]), float(log_rise[c])),
                _log_ratio(float(log_rise[c]), float(log_decay[c + 1])),
            )

    local_pass = (
        valid_flanks
        & (amp_fraction >= cfg["amp_fraction_threshold"])
        & np.isfinite(amp_consistency)
        & (amp_consistency >= cfg["amp_consistency_threshold"])
        & np.isfinite(period_consistency)
        & (period_consistency >= cfg["period_consistency_threshold"])
        & (monotonicity >= cfg["monotonicity_threshold"])
    )

    is_burst = np.zeros(n, dtype=bool)
    min_run = cfg["min_n_cycles"]
    run_start = -1
    for c in range(n):
        if local_pass[c]:
            if run_start == -1:
                run_start = c
            elif not (
                trial_index[c] == trial_index[c - 1] and sample_start[c] == sample_end[c - 1]
            ):
                if c - run_start >= min_run:
                    is_burst[run_start:c] = True
                run_start = c
        elif run_start != -1:
            if c - run_start >= min_run:
                is_burst[run_start:c] = True
            run_start = -1
    if run_start != -1 and (n - run_start) >= min_run:
        is_burst[run_start:n] = True

    return amp_fraction, amp_consistency, period_consistency, is_burst


@dataclass
class CycleByCycleResult(DictAccessMixin):
    r"""Result of :func:`cycle_by_cycle` (Cole & Voytek, 2019).

    Supports both attribute access (``res.rise_decay_symmetry``) and
    dictionary-style access (``res["rise_decay_symmetry"]``).

    Attributes:
        trial_index: 0-based trial index per cycle, shape ``(n_cycles,)``.
        sample_start: Starting extremum sample index per cycle (trough for
            ``center_extrema='peak'``, peak for ``'trough'``).
        sample_center: Center extremum sample index per cycle.
        sample_end: Ending extremum sample index per cycle.
        time_start_ms: Cycle start time in milliseconds from trial onset.
        time_center_ms: Cycle center extremum time in milliseconds.
        time_end_ms: Cycle end time in milliseconds.
        period_ms: Cycle period ``time_end_ms - time_start_ms`` in milliseconds.
        time_rise_ms: Rising flank duration in milliseconds.
        time_decay_ms: Decaying flank duration in milliseconds.
        time_peak_ms: Peak half-cycle duration between half-amplitude flank
            crossings in milliseconds (``NaN`` for inverted flanks).
        time_trough_ms: Trough half-cycle duration ``period_ms - time_peak_ms``
            in milliseconds (``NaN`` for inverted flanks).
        volt_amp: Average flank amplitude ``0.5 * (volt_rise + volt_decay)`` in
            input signal units.
        volt_rise: Rising flank voltage excursion in input signal units.
        volt_decay: Decaying flank voltage excursion in input signal units.
        volt_peak: Demeaned peak voltage (or mean of bounding peaks for
            ``center_extrema='trough'``) on the broadband or low-pass filtered
            trace, in input signal units.
        volt_trough: Demeaned trough voltage (or mean of bounding troughs for
            ``center_extrema='peak'``) on the broadband or low-pass filtered
            trace, in input signal units.
        rise_decay_symmetry: Fraction of cycle period spent rising
            ``time_rise_ms / period_ms`` in ``(0, 1)`` (``0.5`` is symmetric;
            ``< 0.5`` indicates faster rise than decay).
        peak_trough_symmetry: Fraction of cycle period spent in the peak
            half-cycle ``time_peak_ms / period_ms`` in ``[0, 1]`` (``0.5`` is
            symmetric; ``< 0.5`` indicates sharper peak / broader trough; ``NaN``
            for inverted flanks).
        monotonicity: Mean fraction of strictly monotonic sample steps across
            rise and decay flanks, in ``[0, 1]``.
        amp_fraction: Empirical cumulative amplitude rank in log-amplitude space
            across all positive-amplitude detected cycles
            (``rankdata(log_amp, method='max') / n_positive`` in ``(0, 1]``;
            ``0.0`` for degenerate cycles with ``volt_amp <= 0``).
        amp_consistency: Flank-level minimum amplitude ratio across the three
            adjacent flank pairs involving the cycle (``(decay[c-1], rise[c])``,
            ``(rise[c], decay[c])``, ``(decay[c], rise[c+1])`` for
            ``center_extrema='peak'``, and the mirror pairs for ``'trough'``),
            computed in log-amplitude space (``NaN`` at non-contiguous or trial
            edges; ``0.0`` if the cycle or either neighbor has an inverted flank).
        period_consistency: Minimum period ratio against immediately contiguous
            preceding and succeeding cycles in the same trial (``NaN`` at edges).
        is_burst: Boolean mask marking cycles belonging to contiguous oscillatory
            bursts of at least ``min_n_cycles`` cycles meeting all burst criteria.
        n_cycles: Total number of detected cycles across all trials.
        n_burst_cycles: Number of cycles classified as oscillatory bursts.
        burst_fraction: Fraction ``n_burst_cycles / n_cycles`` (``0.0`` if none).
        mean_period_ms: Mean ``period_ms`` over burst cycles (``NaN`` if none).
        mean_amp: Mean ``volt_amp`` over burst cycles (``NaN`` if none).
        mean_rise_decay_symmetry: Mean ``rise_decay_symmetry`` over burst cycles.
        mean_peak_trough_symmetry: Mean finite ``peak_trough_symmetry`` over
            burst cycles.
        mean_monotonicity: Mean ``monotonicity`` over burst cycles.
        n_trials: Number of input trials (``1`` for 1-D input).
        n_times: Number of time samples per trial.
        fs: Sampling rate in Hz.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    trial_index: np.ndarray
    sample_start: np.ndarray
    sample_center: np.ndarray
    sample_end: np.ndarray
    time_start_ms: np.ndarray
    time_center_ms: np.ndarray
    time_end_ms: np.ndarray
    period_ms: np.ndarray
    time_rise_ms: np.ndarray
    time_decay_ms: np.ndarray
    time_peak_ms: np.ndarray
    time_trough_ms: np.ndarray
    volt_amp: np.ndarray
    volt_rise: np.ndarray
    volt_decay: np.ndarray
    volt_peak: np.ndarray
    volt_trough: np.ndarray
    rise_decay_symmetry: np.ndarray
    peak_trough_symmetry: np.ndarray
    monotonicity: np.ndarray
    amp_fraction: np.ndarray
    amp_consistency: np.ndarray
    period_consistency: np.ndarray
    is_burst: np.ndarray
    n_cycles: int
    n_burst_cycles: int
    burst_fraction: float
    mean_period_ms: float
    mean_amp: float
    mean_rise_decay_symmetry: float
    mean_peak_trough_symmetry: float
    mean_monotonicity: float
    n_trials: int
    n_times: int
    fs: float
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "trial_index": self.trial_index.tolist(),
            "sample_start": self.sample_start.tolist(),
            "sample_center": self.sample_center.tolist(),
            "sample_end": self.sample_end.tolist(),
            "time_start_ms": self.time_start_ms.tolist(),
            "time_center_ms": self.time_center_ms.tolist(),
            "time_end_ms": self.time_end_ms.tolist(),
            "period_ms": self.period_ms.tolist(),
            "time_rise_ms": self.time_rise_ms.tolist(),
            "time_decay_ms": self.time_decay_ms.tolist(),
            "time_peak_ms": self.time_peak_ms.tolist(),
            "time_trough_ms": self.time_trough_ms.tolist(),
            "volt_amp": self.volt_amp.tolist(),
            "volt_rise": self.volt_rise.tolist(),
            "volt_decay": self.volt_decay.tolist(),
            "volt_peak": self.volt_peak.tolist(),
            "volt_trough": self.volt_trough.tolist(),
            "rise_decay_symmetry": self.rise_decay_symmetry.tolist(),
            "peak_trough_symmetry": self.peak_trough_symmetry.tolist(),
            "monotonicity": self.monotonicity.tolist(),
            "amp_fraction": self.amp_fraction.tolist(),
            "amp_consistency": self.amp_consistency.tolist(),
            "period_consistency": self.period_consistency.tolist(),
            "is_burst": self.is_burst.tolist(),
            "n_cycles": int(self.n_cycles),
            "n_burst_cycles": int(self.n_burst_cycles),
            "burst_fraction": float(self.burst_fraction),
            "mean_period_ms": float(self.mean_period_ms),
            "mean_amp": float(self.mean_amp),
            "mean_rise_decay_symmetry": float(self.mean_rise_decay_symmetry),
            "mean_peak_trough_symmetry": float(self.mean_peak_trough_symmetry),
            "mean_monotonicity": float(self.mean_monotonicity),
            "n_trials": int(self.n_trials),
            "n_times": int(self.n_times),
            "fs": float(self.fs),
            "params": deepcopy(self.params),
        }


def _pack_rows_to_result(
    rows: List[Dict[str, Any]],
    cfg: Dict[str, Any],
    signal_class: Any,
) -> CycleByCycleResult:
    n = len(rows)
    if n == 0:
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        empty_b = np.empty(0, dtype=bool)
        arrays_i = {
            k: empty_i.copy()
            for k in ("trial_index", "sample_start", "sample_center", "sample_end")
        }
        arrays_f = {
            k: empty_f.copy()
            for k in (
                "time_start_ms",
                "time_center_ms",
                "time_end_ms",
                "period_ms",
                "time_rise_ms",
                "time_decay_ms",
                "time_peak_ms",
                "time_trough_ms",
                "volt_amp",
                "volt_rise",
                "volt_decay",
                "volt_peak",
                "volt_trough",
                "rise_decay_symmetry",
                "peak_trough_symmetry",
                "monotonicity",
            )
        }
        amp_frac, amp_cons, per_cons, is_burst = (
            empty_f.copy(),
            empty_f.copy(),
            empty_f.copy(),
            empty_b,
        )
    else:
        arrays_i = {
            k: np.array([r[k] for r in rows], dtype=np.int64)
            for k in ("trial_index", "sample_start", "sample_center", "sample_end")
        }
        arrays_f = {
            k: np.array([r[k] for r in rows], dtype=np.float64)
            for k in (
                "time_start_ms",
                "time_center_ms",
                "time_end_ms",
                "period_ms",
                "time_rise_ms",
                "time_decay_ms",
                "time_peak_ms",
                "time_trough_ms",
                "volt_amp",
                "volt_rise",
                "volt_decay",
                "volt_peak",
                "volt_trough",
                "rise_decay_symmetry",
                "peak_trough_symmetry",
                "monotonicity",
            )
        }
        log_amp = np.array([r["log_amp"] for r in rows], dtype=np.float64)
        log_rise = np.array([r["log_rise"] for r in rows], dtype=np.float64)
        log_decay = np.array([r["log_decay"] for r in rows], dtype=np.float64)
        valid_flanks = np.array([r["valid_flanks"] for r in rows], dtype=bool)
        amp_frac, amp_cons, per_cons, is_burst = _score_burst_cycles(
            arrays_i["trial_index"],
            arrays_i["sample_start"],
            arrays_i["sample_end"],
            arrays_f["period_ms"],
            log_amp,
            log_rise,
            log_decay,
            valid_flanks,
            arrays_f["monotonicity"],
            cfg,
        )

    n_burst = int(np.sum(is_burst))
    burst_frac = float(n_burst) / float(n) if n > 0 else 0.0
    if n_burst > 0:
        mean_period = float(np.mean(arrays_f["period_ms"][is_burst]))
        burst_log_amps = log_amp[is_burst]
        m_log = float(np.max(burst_log_amps))
        with np.errstate(over="ignore", under="ignore"):
            mean_shifted = float(np.mean(np.exp(burst_log_amps - m_log)))
            mean_amp = float(np.exp(m_log + math.log(mean_shifted)))
        mean_rds = float(np.mean(arrays_f["rise_decay_symmetry"][is_burst]))
        pts_burst = arrays_f["peak_trough_symmetry"][is_burst]
        finite_pts = pts_burst[np.isfinite(pts_burst)]
        mean_pts = float(np.mean(finite_pts)) if finite_pts.size > 0 else float("nan")
        mean_mono = float(np.mean(arrays_f["monotonicity"][is_burst]))
    else:
        mean_period = float("nan")
        mean_amp = float("nan")
        mean_rds = float("nan")
        mean_pts = float("nan")
        mean_mono = float("nan")

    params: Dict[str, Any] = {
        "f_range_hz": [float(cfg["f_range_hz"][0]), float(cfg["f_range_hz"][1])],
        "lowpass_hz": cfg["lowpass_hz"],
        "filter_order": int(cfg["filter_order"]),
        "center_extrema": str(cfg["center_extrema"]),
        "amp_fraction_threshold": float(cfg["amp_fraction_threshold"]),
        "amp_consistency_threshold": float(cfg["amp_consistency_threshold"]),
        "period_consistency_threshold": float(cfg["period_consistency_threshold"]),
        "monotonicity_threshold": float(cfg["monotonicity_threshold"]),
        "min_n_cycles": int(cfg["min_n_cycles"]),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return CycleByCycleResult(
        **arrays_i,
        **arrays_f,
        amp_fraction=amp_frac,
        amp_consistency=amp_cons,
        period_consistency=per_cons,
        is_burst=is_burst,
        n_cycles=n,
        n_burst_cycles=n_burst,
        burst_fraction=burst_frac,
        mean_period_ms=mean_period,
        mean_amp=mean_amp,
        mean_rise_decay_symmetry=mean_rds,
        mean_peak_trough_symmetry=mean_pts,
        mean_monotonicity=mean_mono,
        n_trials=int(cfg["n_trials"]),
        n_times=int(cfg["n_times"]),
        fs=float(cfg["fs"]),
        params=params,
    )


def cycle_by_cycle(
    data: Any,
    fs: float,
    f_range_hz: Tuple[float, float],
    *,
    lowpass_hz: Optional[float] = None,
    filter_order: int = 4,
    center_extrema: str = "peak",
    amp_fraction_threshold: float = 0.0,
    amp_consistency_threshold: float = 0.5,
    period_consistency_threshold: float = 0.5,
    monotonicity_threshold: float = 0.8,
    min_n_cycles: int = 3,
    signal_class: Any = _OMITTED,
) -> CycleByCycleResult:
    r"""Time-domain cycle-by-cycle waveform shape and burst analysis (Cole & Voytek, 2019).

    Segments each trial of a regularly sampled continuous time series into
    individual oscillation cycles, preserving nonsinusoidal waveform asymmetry
    that narrowband Fourier or Hilbert transforms discard:

    1. **Demeaning and optional broadband low-pass:** Each trial is demeaned
       (scale-before-center for floating-point safety). If ``lowpass_hz`` is
       given, a zero-phase Butterworth SOS low-pass filter removes high-frequency
       noise above ``lowpass_hz`` while preserving lower-order waveform harmonics.
    2. **Bandpass-guided extremum localization:** A zero-phase Butterworth SOS
       bandpass filter over ``f_range_hz`` brackets positive and negative half-waves
       via zero-crossings; peaks and troughs are then localized directly on the
       broadband (demeaned / optionally low-passed) trace inside each bracket.
    3. **Cycle features:** Complete trough-to-trough (``center_extrema='peak'``)
       or peak-to-peak (``center_extrema='trough'``) cycles yield exact
       ``period_ms``, ``volt_amp``, ``rise_decay_symmetry = time_rise / period``,
       ``peak_trough_symmetry = time_peak / period`` (from linear-interpolated
       flank half-amplitude crossings, robust to slow baseline drift), and flank
       ``monotonicity``.
    4. **Burst classification:** Cycles satisfying ``amp_fraction``,
       ``amp_consistency``, ``period_consistency``, and ``monotonicity`` thresholds
       in contiguous runs of length ``>= min_n_cycles`` are marked ``is_burst``.

    **Scientific qualification:** Substantial deviations of ``rise_decay_symmetry``
    or ``peak_trough_symmetry`` from ``0.5`` indicate nonsinusoidal waveform
    harmonics that can produce spurious apparent phase-amplitude coupling (PAC)
    without interaction between distinct oscillators. Conversely, ``is_burst``
    uses deterministic consistency thresholds rather than a statistical null test;
    pair with :func:`oscillatory_bursts` when testing burst rate against a
    stationary Gaussian surrogate null.

    Args:
        data: Finite real-valued signal of shape ``(n_times,)`` or
            ``(n_trials, n_times)`` with at least 16 samples (and enough samples
            for zero-phase SOS padding at ``filter_order``).
        fs: Sampling frequency in Hz (finite positive scalar).
        f_range_hz: Required frequency band ``(f_low, f_high)`` in Hz strictly
            inside ``(0, fs / 2)`` used only to bracket cycle extrema.
        lowpass_hz: Optional low-pass cutoff strictly inside ``(f_high, fs / 2)``
            applied before extremum localization to suppress high-frequency noise
            while preserving harmonics (default ``None``, unfiltered broadband).
        filter_order: Butterworth SOS filter order in ``[1, 12]`` (default ``4``).
        center_extrema: Cycle framing: ``'peak'`` (default, trough-to-trough) or
            ``'trough'`` (peak-to-peak). Both report ``rise_decay_symmetry`` as
            rising fraction and ``peak_trough_symmetry`` as peak fraction.
        amp_fraction_threshold: Minimum empirical amplitude cumulative rank in
            ``[0, 1]`` for burst cycles (default ``0.0``).
        amp_consistency_threshold: Minimum adjacent-cycle amplitude ratio in
            ``[0, 1]`` for burst cycles (default ``0.5``).
        period_consistency_threshold: Minimum adjacent-cycle period ratio in
            ``[0, 1]`` for burst cycles (default ``0.5``).
        monotonicity_threshold: Minimum mean flank monotonicity in ``[0, 1]``
            for burst cycles (default ``0.8``).
        min_n_cycles: Minimum contiguous passing cycles required for a burst
            (default ``3``).
        signal_class: Signal-class identifier (e.g. ``'lfp'``, ``'ieeg'``,
            ``'eeg'``, ``'meg'``, ``'muae'``, ``'spikes'``, ``'generic'``).

    Returns:
        :class:`CycleByCycleResult` containing per-cycle feature arrays,
        ``is_burst`` classification, and burst-cycle summary statistics.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked inputs,
            invalid shapes or trace too short for ``filter_order``, invalid
            ``fs``/``f_range_hz``/``lowpass_hz``/``filter_order``/``center_extrema``/
            thresholds/``min_n_cycles``/``signal_class``.

    References:
        Cole, S., & Voytek, B. (2019). Cycle-by-cycle analysis of neural
        oscillations. *Journal of Neurophysiology*, 122(2), 849-861.
        doi:10.1152/jn.00273.2019
    """
    func_name = "cycle_by_cycle"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_bycycle_inputs(
        data,
        fs,
        f_range_hz,
        lowpass_hz,
        filter_order,
        center_extrema,
        amp_fraction_threshold,
        amp_consistency_threshold,
        period_consistency_threshold,
        monotonicity_threshold,
        min_n_cycles,
        func_name,
    )

    arr_2d = cfg["arr_2d"]
    rows: List[Dict[str, Any]] = []
    for m in range(cfg["n_trials"]):
        x = arr_2d[m]
        if is_constant(x):
            continue
        trial_scale = float(np.max(np.abs(x)))
        if not (trial_scale > 0.0 and math.isfinite(trial_scale)):
            continue
        x_s = x / trial_scale
        x_c = x_s - float(np.mean(x_s))
        if is_constant(x_c):
            continue
        scale2 = float(np.max(np.abs(x_c)))
        if not (scale2 > 1e-14 and math.isfinite(scale2)):
            continue
        x_unit = x_c / scale2
        rows.extend(_extract_trial_cycles(x_unit, scale2, trial_scale, m, cfg, func_name))

    return _pack_rows_to_result(rows, cfg, signal_class)
