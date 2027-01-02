"""Private computational helpers for :func:`jnwb.spiking.spike_regularity_and_bursts`."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.special import pdtrc

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like

_LN10 = math.log(10.0)
_MAX_EXTENSION_LOOKAHEAD = 10
_GAP_STOP_MULTIPLIER = 2.0
_SEED_RATE_FACTOR = 0.5
_SPAN_REL_TOL = 1e-12
_F64_MAX = float(np.finfo(np.float64).max)
_SERIES_REL_TOL = 1e-16
_SERIES_MAX_TERMS = 10000


def _validate_real_scalar(
    value: Any,
    param_name: str,
    *,
    allow_zero: bool,
    func_name: str,
) -> float:
    """Validate a finite non-boolean real scalar parameter."""
    if isinstance(value, (bool, np.bool_, str, bytes, complex, np.complexfloating)):
        raise ValueError(
            f"{func_name}: {param_name} must be a finite real float; got {value!r}."
        )
    if not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(
            f"{func_name}: {param_name} must be a finite real float; got {type(value).__name__}."
        )
    out = float(value)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = ">= 0" if allow_zero else "> 0"
        raise ValueError(
            f"{func_name}: {param_name} must be finite and {bound}; got {value!r}."
        )
    return 0.0 if out == 0.0 else out


def _validate_min_burst_spikes(value: Any, func_name: str) -> int:
    """Validate exact non-boolean integer ``min_burst_spikes >= 2``."""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(
            f"{func_name}: min_burst_spikes must be an integer >= 2; got {value!r}."
        )
    out = int(value)
    if out < 2:
        raise ValueError(
            f"{func_name}: min_burst_spikes must be an integer >= 2; got {value!r}."
        )
    return out


def _is_real_scalar(obj: Any) -> bool:
    """Return True iff ``obj`` is a non-boolean real numeric scalar."""
    if isinstance(obj, (bool, np.bool_)):
        return False
    return isinstance(obj, (int, float, np.integer, np.floating))


def _validate_single_train(obj: Any, label: str, func_name: str) -> np.ndarray:
    """Validate and return a sorted 1-D float64 copy of one spike train (seconds)."""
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
    arr = np.asarray(obj)
    if arr.ndim != 1:
        raise ValueError(
            f"{func_name}: {label} must be 1-D (n_spikes,); got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(
            f"{func_name}: {label} must be real numeric; got dtype {arr.dtype}."
        )
    if arr.size == 0:
        return np.empty(0, dtype=np.float64)
    out = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: {label} contains non-finite values.")
    return np.sort(out.copy())


def _validate_spike_times_collection(
    spike_times: Any,
    func_name: str,
) -> tuple[list[np.ndarray], bool]:
    """Parse ``spike_times`` as one 1-D train or a sequence of per-trial 1-D trains."""
    if (
        isinstance(spike_times, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(spike_times)
        or _is_dataframe_like(spike_times)
    ):
        raise ValueError(
            f"{func_name}: spike_times must be a 1-D real numeric array or sequence of "
            f"1-D arrays; got {type(spike_times).__name__}."
        )
    if isinstance(spike_times, (list, tuple)):
        if len(spike_times) == 0:
            return [np.empty(0, dtype=np.float64)], False
        scalar_flags = [_is_real_scalar(el) for el in spike_times]
        if all(scalar_flags):
            return [_validate_single_train(spike_times, "spike_times", func_name)], False
        if any(scalar_flags):
            raise ValueError(
                f"{func_name}: spike_times cannot mix numeric scalars and trial arrays."
            )
        trials: list[np.ndarray] = []
        for idx, el in enumerate(spike_times):
            if _contains_bool_element(el):
                raise ValueError(
                    f"{func_name}: spike_times[{idx}] must be real numeric, not boolean."
                )
            trials.append(_validate_single_train(el, f"spike_times[{idx}]", func_name))
        return trials, True
    if _contains_bool_element(spike_times):
        raise ValueError(f"{func_name}: spike_times must be real numeric, not boolean.")
    return [_validate_single_train(spike_times, "spike_times", func_name)], False


def _validate_regularity_inputs(
    spike_times: Any,
    refractory_ms: Any,
    surprise_threshold: Any,
    min_burst_spikes: Any,
    duration_s: Any,
    func_name: str,
) -> dict[str, Any]:
    """Validate all inputs for :func:`spike_regularity_and_bursts`."""
    trials, is_multi_trial = _validate_spike_times_collection(spike_times, func_name)
    refr_val = _validate_real_scalar(
        refractory_ms, "refractory_ms", allow_zero=True, func_name=func_name
    )
    thr_val = _validate_real_scalar(
        surprise_threshold, "surprise_threshold", allow_zero=False, func_name=func_name
    )
    min_spk = _validate_min_burst_spikes(min_burst_spikes, func_name)
    dur_val: float | None = None
    if duration_s is not None:
        dur_val = _validate_real_scalar(
            duration_s, "duration_s", allow_zero=False, func_name=func_name
        )

    isis_per_trial: list[np.ndarray] = []
    observed_span_s = 0.0
    for idx, t in enumerate(trials):
        if t.size >= 2:
            if (float(t[-1]) * 0.5) - (float(t[0]) * 0.5) > 0.5 * _F64_MAX:
                raise ValueError(
                    f"{func_name}: spike_times[{idx}] inter-spike intervals overflow float64."
                )
            span_m = float(t[-1] - t[0])
            isis_m = np.diff(t)
            if not math.isfinite(span_m) or not np.all(np.isfinite(isis_m)):
                raise ValueError(
                    f"{func_name}: spike_times[{idx}] inter-spike intervals overflow float64."
                )
            if observed_span_s * 0.5 + span_m * 0.5 > 0.5 * _F64_MAX:
                raise ValueError(
                    f"{func_name}: cumulative observed spike span overflows float64."
                )
            observed_span_s += span_m
            isis_per_trial.append(isis_m)
        else:
            isis_per_trial.append(np.empty(0, dtype=np.float64))

    if dur_val is not None and observed_span_s > 0.0:
        tol = _SPAN_REL_TOL * observed_span_s
        if dur_val < observed_span_s - tol:
            raise ValueError(
                f"{func_name}: duration_s ({dur_val:g} s) must cover the observed "
                f"within-trial spike span ({observed_span_s:g} s)."
            )

    return {
        "trials": trials,
        "isis_per_trial": isis_per_trial,
        "is_multi_trial": is_multi_trial,
        "refractory_ms": refr_val,
        "surprise_threshold": thr_val,
        "min_burst_spikes": min_spk,
        "duration_s": dur_val,
        "observed_span_s": observed_span_s,
    }


def _poisson_surprise_base10(n_spikes: int, lam: float, dt: float) -> float:
    """Base-10 conditional waiting-time surprise ``-log10 P(Pois(lam * dt) >= n - 1)``.

    Given a starting spike at ``t_i``, the next ``n - 1`` inter-spike intervals of a
    homogeneous Poisson process of rate ``lam`` span an Erlang(``n - 1``, ``lam``) wait,
    whose exact probability of finishing within ``dt`` is ``P(Pois(lam * dt) >= n - 1)``.

    SciPy's ``pdtrc`` computes the Poisson upper tail directly in C and returns
    ``0.0`` when it underflows below ``~4.94e-324``. When that occurs with
    ``mu < k`` (``k = n_spikes - 1``), we evaluate the exact convergent series
    in log space:
    ``logpmf(k, mu) + log1p(sum_{j>=1} prod_{r=1}^j mu / (k + r))``.
    """
    mu = lam * dt
    if mu <= 0.0 or not math.isfinite(mu):
        return float("nan")
    k = n_spikes - 1
    p_tail = float(pdtrc(k - 1, mu))
    log_p = math.log(p_tail) if (math.isfinite(p_tail) and p_tail > 0.0) else float("-inf")
    if not math.isfinite(log_p) and mu < float(k):
        log_pmf = float(k) * math.log(mu) - mu - math.lgamma(k + 1)
        extra = 0.0
        term = 1.0
        for j in range(1, _SERIES_MAX_TERMS + 1):
            term *= mu / float(k + j)
            extra += term
            if term <= _SERIES_REL_TOL * (1.0 + extra):
                break
        log_p = log_pmf + math.log1p(extra)
    if not math.isfinite(log_p):
        return float("nan")
    val = -log_p / _LN10
    return 0.0 if val <= 0.0 else float(val)


def _detect_trial_bursts(
    t: np.ndarray,
    trial_index: int,
    lam: float,
    surprise_threshold: float,
    min_burst_spikes: int,
) -> tuple[list[dict[str, Any]], int]:
    """Detect non-overlapping Poisson-surprise bursts in one sorted spike train."""
    k0 = min_burst_spikes - 1
    n = int(t.size)
    if n < min_burst_spikes or lam <= 0.0 or not math.isfinite(lam):
        return [], 0

    dts = t[k0:] - t[:-k0]
    seed_dt_cap = _SEED_RATE_FACTOR * float(k0) / lam
    zero_dur_skipped = int(np.sum(dts <= 0.0))
    seed_indices = np.flatnonzero((dts > 0.0) & (dts < seed_dt_cap))
    if seed_indices.size == 0:
        return [], zero_dur_skipped

    gap_stop = _GAP_STOP_MULTIPLIER / lam
    bursts: list[dict[str, Any]] = []
    next_free = 0
    for raw_i in seed_indices:
        i = int(raw_i)
        if i < next_free:
            continue

        # 1. Forward extension from seed [i, i + k0].
        j_best = i + k0
        s_best = _poisson_surprise_base10(k0 + 1, lam, float(t[j_best] - t[i]))
        if not math.isfinite(s_best):
            continue

        j_end = j_best + 1
        while j_end < n and (j_end - j_best) <= _MAX_EXTENSION_LOOKAHEAD:
            if float(t[j_end] - t[j_end - 1]) > gap_stop:
                break
            dt_cand = float(t[j_end] - t[i])
            if dt_cand > 0.0:
                s_cand = _poisson_surprise_base10(j_end - i + 1, lam, dt_cand)
                if math.isfinite(s_cand) and s_cand > s_best:
                    s_best = s_cand
                    j_best = j_end
            j_end += 1

        # 2. Head trimming with end j_best fixed.
        i_best = i
        for i_cand in range(i + 1, j_best - k0 + 1):
            dt_cand = float(t[j_best] - t[i_cand])
            if dt_cand > 0.0:
                s_cand = _poisson_surprise_base10(j_best - i_cand + 1, lam, dt_cand)
                if math.isfinite(s_cand) and s_cand > s_best:
                    s_best = s_cand
                    i_best = i_cand

        if s_best >= surprise_threshold:
            nb = j_best - i_best + 1
            start_s = float(t[i_best])
            end_s = float(t[j_best])
            dt_s = end_s - start_s
            duration_ms = 1000.0 * dt_s
            bursts.append(
                {
                    "trial_index": int(trial_index),
                    "start_s": start_s,
                    "end_s": end_s,
                    "duration_ms": float(duration_ms),
                    "n_spikes": int(nb),
                    "surprise": float(s_best),
                    "mean_isi_ms": float(duration_ms / float(nb - 1)),
                    "intraburst_rate_hz": float(float(nb - 1) / dt_s),
                }
            )
            next_free = j_best + 1

    return bursts, zero_dur_skipped


def _compute_spike_regularity_and_bursts(
    cfg: dict[str, Any],
    checked_class: str | None,
) -> dict[str, Any]:
    """Compute global CV, local CV2/Lv/LvR, and Poisson-surprise burst summary."""
    trials: list[np.ndarray] = cfg["trials"]
    isis_per_trial: list[np.ndarray] = cfg["isis_per_trial"]
    refractory_ms: float = cfg["refractory_ms"]
    surprise_threshold: float = cfg["surprise_threshold"]
    min_burst_spikes: int = cfg["min_burst_spikes"]
    dur_arg: float | None = cfg["duration_s"]
    observed_span_s: float = cfg["observed_span_s"]

    n_trials = len(trials)
    n_spikes = int(sum(t.size for t in trials))
    nonempty_isis = [arr for arr in isis_per_trial if arr.size > 0]
    if nonempty_isis:
        all_isis = np.concatenate(nonempty_isis)
        n_isis = int(all_isis.size)
        mean_isi_ms = float(1000.0 * float(np.mean(all_isis)))
        median_isi_ms = float(1000.0 * float(np.median(all_isis)))
    else:
        all_isis = np.empty(0, dtype=np.float64)
        n_isis = 0
        mean_isi_ms = float("nan")
        median_isi_ms = float("nan")

    # Scale-safe global CV (ddof=1), matching jnwb.isi_cv on single trains.
    cv = float("nan")
    if n_isis >= 2:
        scale = float(np.max(all_isis))
        if scale > 0.0 and math.isfinite(scale):
            u_isi = all_isis / scale
            u_mean = float(np.mean(u_isi))
            if u_mean > 0.0:
                cv = float(np.std(u_isi, ddof=1) / u_mean)

    # Consecutive within-trial ISI pairs (never bridging across separate trials).
    i1_parts: list[np.ndarray] = []
    i2_parts: list[np.ndarray] = []
    for arr in isis_per_trial:
        if arr.size >= 2:
            i1_parts.append(arr[:-1])
            i2_parts.append(arr[1:])

    n_zero_sum_pairs = 0
    n_nonfinite_sum_pairs = 0
    if i1_parts:
        i1 = np.concatenate(i1_parts)
        i2 = np.concatenate(i2_parts)
        s = i1 + i2
        is_fin = np.isfinite(s)
        n_nonfinite_sum_pairs = int(np.sum(~is_fin))
        n_zero_sum_pairs = int(np.sum(is_fin & (s <= 0.0)))
        valid = is_fin & (s > 0.0)
        n_isi_pairs = int(np.sum(valid))
    else:
        i1 = np.empty(0, dtype=np.float64)
        i2 = np.empty(0, dtype=np.float64)
        s = np.empty(0, dtype=np.float64)
        valid = np.empty(0, dtype=bool)
        n_isi_pairs = 0

    if n_isi_pairs > 0:
        i1_v = i1[valid]
        i2_v = i2[valid]
        s_v = s[valid]
        # Exact cancellation-free identity: 1 - 4*I1*I2/(I1+I2)^2 == ((I1 - I2)/(I1 + I2))^2
        u = (i1_v - i2_v) / s_v
        u2 = u * u
        cv2 = float(np.mean(2.0 * np.abs(u)))
        lv = float(3.0 * np.mean(u2))
        r_s = refractory_ms / 1000.0
        if r_s == 0.0:
            lvr = lv
        else:
            lvr_terms = np.zeros_like(u2)
            nz = u2 > 0.0
            if np.any(nz):
                lvr_terms[nz] = u2[nz] * (1.0 + 4.0 * (r_s / s_v[nz]))
            lvr = float(3.0 * np.mean(lvr_terms))
    else:
        cv2 = float("nan")
        lv = float("nan")
        lvr = float("nan")

    if dur_arg is not None:
        eff_duration_s = float(dur_arg)
        rate_source = "duration_s"
        mean_rate_hz = float(n_spikes) / eff_duration_s
    else:
        eff_duration_s = float(observed_span_s)
        rate_source = "mean_isi"
        mean_rate_hz = float(n_isis) / eff_duration_s if eff_duration_s > 0.0 else float("nan")

    bursts: list[dict[str, Any]] = []
    n_zero_dur_skipped = 0
    if eff_duration_s > 0.0 and mean_rate_hz > 0.0 and math.isfinite(mean_rate_hz):
        for m, t_m in enumerate(trials):
            b_m, skipped_m = _detect_trial_bursts(
                t_m, m, mean_rate_hz, surprise_threshold, min_burst_spikes
            )
            bursts.extend(b_m)
            n_zero_dur_skipped += skipped_m

    n_bursts = len(bursts)
    if eff_duration_s > 0.0:
        burst_rate_hz = float(n_bursts) / eff_duration_s
        burst_spike_fraction = (
            float(sum(b["n_spikes"] for b in bursts)) / float(n_spikes)
            if n_spikes > 0
            else float("nan")
        )
    else:
        burst_rate_hz = float("nan")
        burst_spike_fraction = float("nan")

    if n_bursts > 0:
        mean_spikes_per_burst = float(np.mean([b["n_spikes"] for b in bursts]))
        mean_burst_duration_ms = float(np.mean([b["duration_ms"] for b in bursts]))
        mean_intraburst_rate_hz = float(np.mean([b["intraburst_rate_hz"] for b in bursts]))
        max_surprise = float(np.max([b["surprise"] for b in bursts]))
    else:
        mean_spikes_per_burst = float("nan")
        mean_burst_duration_ms = float("nan")
        mean_intraburst_rate_hz = float("nan")
        max_surprise = float("nan")

    is_degenerate = bool(n_isi_pairs == 0 or eff_duration_s <= 0.0)
    reason: str | None = None
    if n_spikes == 0:
        reason = "empty_spike_train"
    elif eff_duration_s <= 0.0:
        reason = "zero_duration"
    elif n_isi_pairs == 0:
        reason = "insufficient_isi_pairs"

    params: dict[str, Any] = {
        "refractory_ms": float(refractory_ms),
        "surprise_threshold": float(surprise_threshold),
        "min_burst_spikes": int(min_burst_spikes),
        "duration_s": None if dur_arg is None else float(dur_arg),
        "signal_class": checked_class,
        "is_multi_trial": bool(cfg["is_multi_trial"]),
    }
    diagnostics: dict[str, Any] = {
        "reason": reason,
        "rate_source": rate_source,
        "n_zero_sum_pairs": int(n_zero_sum_pairs),
        "n_nonfinite_sum_pairs": int(n_nonfinite_sum_pairs),
        "n_zero_duration_bursts_skipped": int(n_zero_dur_skipped),
        "observed_span_s": float(observed_span_s),
        "effective_duration_s": float(eff_duration_s),
    }

    return {
        "cv": float(cv),
        "cv2": float(cv2),
        "lv": float(lv),
        "lvr": float(lvr),
        "mean_isi_ms": float(mean_isi_ms),
        "median_isi_ms": float(median_isi_ms),
        "mean_rate_hz": float(mean_rate_hz),
        "n_trials": int(n_trials),
        "n_spikes": int(n_spikes),
        "n_isis": int(n_isis),
        "n_isi_pairs": int(n_isi_pairs),
        "bursts": bursts,
        "n_bursts": int(n_bursts),
        "burst_rate_hz": float(burst_rate_hz),
        "burst_spike_fraction": float(burst_spike_fraction),
        "mean_spikes_per_burst": float(mean_spikes_per_burst),
        "mean_burst_duration_ms": float(mean_burst_duration_ms),
        "mean_intraburst_rate_hz": float(mean_intraburst_rate_hz),
        "max_surprise": float(max_surprise),
        "is_degenerate": is_degenerate,
        "params": params,
        "diagnostics": diagnostics,
    }
