"""Private computational helpers for :func:`jnwb.spiking.spike_train_distance`."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like

_VALID_METHODS = ("victor_purpura", "van_rossum")


def _validate_single_train(obj: Any, label: str, func_name: str) -> np.ndarray:
    """Validate and return a sorted 1-D float64 copy of a single spike train (seconds)."""
    if (
        isinstance(obj, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(obj)
        or _is_dataframe_like(obj)
    ):
        raise ValueError(
            f"{func_name}: {label} must be a 1-D real numeric spike-time array; "
            f"got {type(obj).__name__}."
        )
    if _contains_bool_element(obj):
        raise ValueError(f"{func_name}: {label} must be real numeric, not boolean.")
    try:
        arr = np.asarray(obj)
    except Exception as exc:
        raise ValueError(f"{func_name}: {label} must be a 1-D numeric array.") from exc
    if arr.ndim != 1:
        raise ValueError(
            f"{func_name}: {label} must be 1-D (n_spikes,); got shape {arr.shape}."
        )
    if arr.size == 0:
        if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
            raise ValueError(
                f"{func_name}: {label} must be real numeric; got dtype {arr.dtype}."
            )
        return np.empty(0, dtype=np.float64)
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(
            f"{func_name}: {label} must be real numeric; got dtype {arr.dtype}."
        )
    try:
        out = np.asarray(arr, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: {label} contains values outside float64 range.") from exc
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: {label} contains non-finite values.")
    return np.sort(out.copy())


def _parse_scale_values(
    value: Any,
    param_name: str,
    *,
    allow_zero: bool,
    func_name: str,
) -> Tuple[np.ndarray, bool]:
    """Validate a scalar or 1-D sequence of cost/timescale values."""
    if value is None:
        raise ValueError(f"{func_name}: {param_name} is required.")
    if (
        isinstance(value, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(value)
        or _is_dataframe_like(value)
    ):
        raise ValueError(
            f"{func_name}: {param_name} must be a real numeric scalar or 1-D sequence; "
            f"got {type(value).__name__}."
        )
    if _contains_bool_element(value):
        raise ValueError(f"{func_name}: {param_name} must be real numeric, not boolean.")

    if isinstance(value, (int, float, np.integer, np.floating)):
        try:
            scalar = float(value)
        except OverflowError as exc:
            raise ValueError(
                f"{func_name}: {param_name} must be finite; got {value!r}."
            ) from exc
        if not math.isfinite(scalar) or (scalar < 0.0 if allow_zero else scalar <= 0.0):
            bound = ">= 0" if allow_zero else "> 0"
            raise ValueError(
                f"{func_name}: {param_name} must be finite and {bound}; got {value!r}."
            )
        if scalar == 0.0:
            scalar = 0.0
        return np.array([scalar], dtype=np.float64), False

    try:
        arr = np.asarray(value)
    except Exception as exc:
        raise ValueError(
            f"{func_name}: {param_name} must be a real numeric scalar or 1-D sequence."
        ) from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(
            f"{func_name}: {param_name} must be real numeric; got dtype {arr.dtype}."
        )
    if arr.ndim == 0:
        try:
            scalar = float(arr.item())
        except OverflowError as exc:
            raise ValueError(
                f"{func_name}: {param_name} must be finite; got {value!r}."
            ) from exc
        if not math.isfinite(scalar) or (scalar < 0.0 if allow_zero else scalar <= 0.0):
            bound = ">= 0" if allow_zero else "> 0"
            raise ValueError(
                f"{func_name}: {param_name} must be finite and {bound}; got {value!r}."
            )
        if scalar == 0.0:
            scalar = 0.0
        return np.array([scalar], dtype=np.float64), False
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError(
            f"{func_name}: {param_name} must be a scalar or non-empty 1-D sequence; "
            f"got shape {arr.shape}."
        )
    try:
        scales = np.asarray(arr, dtype=np.float64).copy()
    except OverflowError as exc:
        raise ValueError(
            f"{func_name}: {param_name} contains values outside float64 range."
        ) from exc
    if not np.all(np.isfinite(scales)):
        raise ValueError(f"{func_name}: {param_name} contains non-finite values.")
    if allow_zero:
        if np.any(scales < 0.0):
            raise ValueError(f"{func_name}: {param_name} entries must be >= 0.")
        scales = np.where(scales == 0.0, 0.0, scales)
    else:
        if np.any(scales <= 0.0):
            raise ValueError(f"{func_name}: {param_name} entries must be > 0.")
    return scales, True


def _validate_spike_distance_inputs(
    trains: Any,
    other: Any,
    method: Any,
    q_hz: Any,
    tau_s: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`spike_train_distance`."""
    if not isinstance(method, str) or method.lower() not in _VALID_METHODS:
        raise ValueError(
            f"{func_name}: method must be one of {_VALID_METHODS}; got {method!r}."
        )
    method_mode = method.lower()

    if method_mode == "victor_purpura":
        if tau_s is not None:
            raise ValueError(
                f"{func_name}: tau_s is only valid for method='van_rossum'; "
                "pass q_hz for method='victor_purpura'."
            )
        scales, is_multi_scale = _parse_scale_values(
            q_hz, "q_hz", allow_zero=True, func_name=func_name
        )
    else:
        if q_hz is not None:
            raise ValueError(
                f"{func_name}: q_hz is only valid for method='victor_purpura'; "
                "pass tau_s for method='van_rossum'."
            )
        scales, is_multi_scale = _parse_scale_values(
            tau_s, "tau_s", allow_zero=False, func_name=func_name
        )

    pair_mode = other is not None
    parsed_trains: List[np.ndarray] = []

    if pair_mode:
        parsed_trains.append(_validate_single_train(trains, "trains", func_name))
        parsed_trains.append(_validate_single_train(other, "other", func_name))
    else:
        if _contains_masked_element(trains):
            raise ValueError(f"{func_name}: trains must not contain MaskedArray elements.")
        if (
            isinstance(trains, (str, bytes, dict, set, frozenset))
            or _is_dataframe_like(trains)
        ):
            raise ValueError(
                f"{func_name}: trains must be a sequence of >= 2 spike trains or a 2-D "
                f"(n_trains, n_spikes) array when other is None; got {type(trains).__name__}."
            )
        if isinstance(trains, np.ndarray):
            if trains.dtype == np.bool_ or _contains_bool_element(trains):
                raise ValueError(f"{func_name}: trains must be real numeric, not boolean.")
            if np.iscomplexobj(trains) or not np.issubdtype(trains.dtype, np.number):
                raise ValueError(
                    f"{func_name}: trains must be real numeric; got dtype {trains.dtype}."
                )
            if trains.ndim != 2 or trains.shape[0] < 2:
                raise ValueError(
                    f"{func_name}: when other is None, an ndarray trains must be 2-D "
                    f"(n_trains >= 2, n_spikes); got shape {trains.shape}."
                )
            try:
                arr2 = np.asarray(trains, dtype=np.float64)
            except OverflowError as exc:
                raise ValueError(
                    f"{func_name}: trains contains values outside float64 range."
                ) from exc
            if not np.all(np.isfinite(arr2)):
                raise ValueError(f"{func_name}: trains contains non-finite values.")
            parsed_trains = [np.sort(arr2[i].copy()) for i in range(arr2.shape[0])]
        else:
            if not isinstance(trains, (list, tuple)):
                raise ValueError(
                    f"{func_name}: when other is None, trains must be a list/tuple of >= 2 "
                    f"1-D spike trains or a 2-D array; got {type(trains).__name__}."
                )
            if len(trains) < 2:
                raise ValueError(
                    f"{func_name}: requires at least 2 spike trains when other is None; "
                    f"got {len(trains)}."
                )
            parsed_trains = [
                _validate_single_train(tr, f"trains[{i}]", func_name)
                for i, tr in enumerate(trains)
            ]

    return {
        "trains": parsed_trains,
        "pair_mode": pair_mode,
        "method": method_mode,
        "scales": scales,
        "is_multi_scale": is_multi_scale,
    }


def _canonical_pair(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Return ``(shorter, longer)`` with deterministic tie-break for bit-exact symmetry."""
    if a.size > b.size:
        return b, a
    if a.size == b.size and a.size > 0:
        diff = a != b
        if np.any(diff):
            idx = int(np.argmax(diff))
            if a[idx] > b[idx]:
                return b, a
    return a, b


def _vp_pair(a: np.ndarray, b: np.ndarray, q_hz: float) -> float:
    """Exact Victor-Purpura (1997) edit distance via subtraction-free row-vectorized DP.

    Uses the exact identity ``min(2.0, q * |dt|)`` for spike shifts (shifting by more
    than ``2 / q`` is never cheaper than delete + insert). For each row, deletion and
    shift candidates are vectorized in C; when no insertion step improves any entry
    (``all(u[1:] <= u[:-1] + 1)``), the row is already exact, and otherwise an exact
    subtraction-free additive pass computes ``row[j] = min(u[j], row[j-1] + 1)`` with
    zero catastrophic cancellation down to subnormal spike shifts.
    """
    n = int(a.size)
    m = int(b.size)
    if n == 0 or m == 0:
        return float(n + m)
    if q_hz == 0.0:
        return float(abs(n - m))

    a_c, b_c = _canonical_pair(a, b)
    n = int(a_c.size)
    m = int(b_c.size)
    if n == m and np.array_equal(a_c, b_c):
        return 0.0

    with np.errstate(over="ignore", under="ignore", divide="ignore"):
        inv_2_over_q = 2.0 / q_hz

    prev = np.arange(m + 1, dtype=np.float64)
    u = np.empty(m + 1, dtype=np.float64)
    b_half = b_c * 0.5
    q_twice = 2.0 * q_hz

    for i in range(n):
        ai = float(a_c[i])
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            dt = np.abs(ai - b_c)
            if np.all(np.isfinite(dt)):
                far = dt >= inv_2_over_q
                cost = np.where(dt == 0.0, 0.0, np.where(far, 2.0, q_hz * dt))
            else:
                # Overflow-safe fallback when spike timestamps span > 1e308
                dt_half = np.abs((ai * 0.5) - b_half)
                raw_cost = q_twice * dt_half
                cost = np.where(dt == 0.0, 0.0, np.minimum(2.0, raw_cost))

        u[0] = float(i + 1)
        np.minimum(prev[1:] + 1.0, prev[:-1] + cost, out=u[1:])
        if np.any(u[1:] > u[:-1] + 1.0):
            row = u.tolist()
            cur = row[0]
            for j in range(1, m + 1):
                nxt = cur + 1.0
                val = row[j]
                if nxt < val:
                    row[j] = nxt
                    cur = nxt
                else:
                    cur = val
            prev = np.asarray(row, dtype=np.float64)
        else:
            prev, u = u, prev

    return float(prev[m])


def _merge_signed_spikes(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Merge sorted trains ``a`` (+1) and ``b`` (-1), coalescing identical timestamps."""
    na = int(a.size)
    nb = int(b.size)
    if na == 0 and nb == 0:
        return np.empty(0, dtype=np.float64), np.empty(0, dtype=np.float64)
    if na == 0:
        times = b
        weights = -np.ones(nb, dtype=np.float64)
    elif nb == 0:
        times = a
        weights = np.ones(na, dtype=np.float64)
    else:
        times = np.concatenate((a, b))
        weights = np.empty(na + nb, dtype=np.float64)
        weights[:na] = 1.0
        weights[na:] = -1.0
        order = np.argsort(times, kind="mergesort")
        times = times[order]
        weights = weights[order]

    if times.size > 1:
        new_grp = np.empty(times.size, dtype=bool)
        new_grp[0] = True
        new_grp[1:] = times[1:] != times[:-1]
        starts = np.flatnonzero(new_grp)
        u = times[starts]
        w = np.add.reduceat(weights, starts)
    else:
        u = times
        w = weights

    nz = w != 0.0
    if not np.any(nz):
        return np.empty(0, dtype=np.float64), np.empty(0, dtype=np.float64)
    return u[nz], w[nz]


def _vr_from_merged(u: np.ndarray, w: np.ndarray, tau_s: float) -> float:
    """Exact cancellation-free continuous-time van Rossum (2001) integral.

    Evaluates ``sqrt((1 / tau) * int (f_a(t) - f_b(t))^2 dt)`` as a sum of strictly
    non-negative piecewise-exponential squared terms using ``-expm1(-2 * dt / tau)``,
    avoiding catastrophic cancellation for arbitrarily close spike trains.
    """
    k = int(u.size)
    if k == 0:
        return 0.0
    if k == 1:
        return math.sqrt(0.5) * abs(float(w[0]))

    with np.errstate(over="ignore", under="ignore", divide="ignore", invalid="ignore"):
        dt = u[1:] - u[:-1]
        if np.all(np.isfinite(dt)):
            ratio = dt / tau_s
        else:
            dt_half = (u[1:] * 0.5) - (u[:-1] * 0.5)
            ratio = np.where(np.isfinite(dt), dt / tau_s, dt_half / (tau_s * 0.5))
        decay = np.exp(-ratio)
        seg = -np.expm1(-2.0 * ratio)

    c = float(w[0])
    acc = 0.0
    for d_k, s_k, w_next in zip(decay.tolist(), seg.tolist(), w[1:].tolist()):
        acc += (c * c) * s_k
        c = c * d_k + w_next
    acc += c * c
    return math.sqrt(0.5 * acc)


def _compute_spike_train_distance(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Compute exact pairwise Victor-Purpura or van Rossum spike-train distances."""
    trains: List[np.ndarray] = cfg["trains"]
    method: str = cfg["method"]
    scales: np.ndarray = cfg["scales"]
    is_multi_scale: bool = cfg["is_multi_scale"]
    pair_mode: bool = cfg["pair_mode"]

    n_trains = len(trains)
    n_scales = int(scales.size)
    n_pairs = (n_trains * (n_trains - 1)) // 2
    spike_counts = np.array([tr.size for tr in trains], dtype=np.int64)

    dist_mat = np.zeros((n_scales, n_trains, n_trains), dtype=np.float64)
    condensed = np.zeros((n_scales, n_pairs), dtype=np.float64)

    pair_idx = 0
    for i in range(n_trains):
        ti = trains[i]
        for j in range(i + 1, n_trains):
            tj = trains[j]
            if method == "victor_purpura":
                for s_idx, q_val in enumerate(scales.tolist()):
                    d_val = _vp_pair(ti, tj, q_val)
                    dist_mat[s_idx, i, j] = d_val
                    dist_mat[s_idx, j, i] = d_val
                    condensed[s_idx, pair_idx] = d_val
            else:
                u, w = _merge_signed_spikes(ti, tj)
                for s_idx, tau_val in enumerate(scales.tolist()):
                    d_val = _vr_from_merged(u, w, tau_val)
                    dist_mat[s_idx, i, j] = d_val
                    dist_mat[s_idx, j, i] = d_val
                    condensed[s_idx, pair_idx] = d_val
            pair_idx += 1

    if is_multi_scale:
        mat_out = dist_mat
        cond_out = condensed
        dist_out: Any = dist_mat[:, 0, 1].copy() if pair_mode else None
    else:
        mat_out = dist_mat[0]
        cond_out = condensed[0]
        dist_out = float(dist_mat[0, 0, 1]) if pair_mode else None

    return {
        "distance": dist_out,
        "distance_matrix": mat_out,
        "condensed": cond_out,
        "method": method,
        "scales": scales,
        "n_trains": n_trains,
        "spike_counts": spike_counts,
    }
