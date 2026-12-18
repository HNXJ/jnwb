r"""
jnwb.artifact_repair -- trial-segmented LFP/TFR artifact detection-and-substitution.

Operates on plain (n_trials, n_channels, n_times) or (n_trials, n_channels, n_freqs, n_times)
arrays. Sibling to `jnwb.artifact_detection` (bad-channel/bad-trial exclusion). Defaults such
as Z_THRESH=6.0 are overridable keyword arguments.

Single source of truth for cross-channel-synchrony detection + cross-trial-median substitution
on raw (or band-filtered) LFP trial segments, shape (n_trials, n_channels, n_times). Do not
duplicate this logic per-script; import from here.

DETECTION GEOMETRY (raw LFP trials)
    Cross-channel synchrony: per-channel robust z within each trial, then median(|z|) across
    channels per timepoint. Shared deflections raise most channels together; independent noise
    does not. Default Z_THRESH=6.0 applies to this synchrony statistic (not to unrelated
    cross-trial pooled z-scores). Optionally exclude samples near a fixed post-onset reward
    window via exclude_window_ms so reward-locked transients are not repaired as movement.

METHOD (cross-trial-median substitution on trial segments)
    Detect via cross-channel synchrony; repair via CROSS-TRIAL-MEDIAN SUBSTITUTION (same
    substitution pattern as ``repair_band_artifacts`` in the TFR domain), applied to raw or
    band-filtered amplitude:
      1. Per trial, per channel: robust z of that channel's own within-trial values,
         z[trial, ch, t] = (x - median_t(x)) / (1.4826 * MAD_t(x)).
      2. synchrony[trial, t] = median over channels of |z[trial, :, t]| -- one non-negative
         statistic per (trial, time), large exactly when most channels move together at that
         instant (the movement-artifact signature; independent per-channel noise does not
         produce this).
      3. Flag (trial, time) where synchrony > z_thresh AND the timepoint is not within
         reward_window_ms of trial onset (excluded from repair eligibility entirely, not
         silently repaired).
      4. cross_trial_median[time, channel] = median over trials, at that channel, of the RAW
         (unflagged-and-flagged alike) input -- the same "2 11 2 -> 2 2 2" substitution used by
         repair_band_artifacts, not a temporal interpolation. For every flagged (trial, time),
         ALL channels at that time index are replaced by this cross-trial median. Substitution,
         not exclusion: the trial is kept.
    Operates on the (n_trials, n_channels, n_times) contract directly. n_trials < 5 is
    refused (cross-trial median undefined at low replicate count).

TESTS: `tests/test_artifact_repair.py` -- synthetic arrays with an injected cross-channel spike,
checked before trusting on real data.
"""
from __future__ import annotations

from typing import Any
import warnings
import numpy as np

from ._bins import refuse_nonfinite_times
from ._units import Default, REQUIRED, resolve_unit_alias

# DEFAULT_BANDS is deprecated (module __getattr__); listed so a star-import still binds it.
__all__ = [
    "Z_THRESH", "flagged_to_intervals", "interpolate_intervals", "repair_lfp_trials",
    "DEFAULT_BANDS", "TFR_Z_THRESH", "DETECTION_TAILS", "detect_band_outliers",
    "repair_band_artifacts",
]

Z_THRESH = 6.0                       # cross-channel-synchrony threshold, see docstring above


def flagged_to_intervals(flagged, fs, pad_ms=40.0, merge_gap_ms=100.0):
    """Boolean flagged-sample array -> list of (start_idx, end_idx) padded, merged intervals.

    Belongs to the INTERVAL-INTERPOLATION repair method (``interpolate_intervals`` below),
    NOT the cross-trial-median method (``repair_lfp_trials`` above) -- the two methods are
    deliberately distinct (see module docstring's METHOD section), so this pair is not a
    replacement for repair_lfp_trials, just its own canonical home.
    """
    if flagged.size == 0:
        return []
    d = np.diff(flagged.astype(np.int8))
    starts = list(np.where(d == 1)[0] + 1)
    ends = list(np.where(d == -1)[0] + 1)
    if flagged[0]:
        starts = [0] + starts
    if flagged[-1]:
        ends = ends + [len(flagged)]
    pad = int(round(pad_ms / 1000.0 * fs))
    raw = [(max(0, s - pad), min(len(flagged), e + pad)) for s, e in zip(starts, ends)]
    raw.sort()
    gap = int(round(merge_gap_ms / 1000.0 * fs))
    merged = []
    for s, e in raw:
        if merged and s <= merged[-1][1] + gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def interpolate_intervals(seg, intervals, *, axis: int = 0, method: str = "linear"):
    """Repair or mask a 2-D segment across ``(start_idx, end_idx)`` intervals.

    Overlapping or touching intervals are sorted and merged before interpolation so internal
    artifact samples are never used as anchors.

    Args:
        seg: 2-D array; by default ``(n_samples, n_channels)`` with ``axis=0``. Pass
            ``axis=-1`` or ``axis=1`` for ``(n_channels, n_samples)``.
        intervals: Sequence of ``(start_idx, end_idx)`` half-open sample intervals.
        axis: Sample axis along which intervals are indexed (``0``, ``1``, ``-1``, or ``-2``).
        method: ``"linear"`` (default, per-channel linear interpolation from adjacent clean
            samples) or ``"mask"`` (sets flagged intervals to ``NaN``).

    Returns:
        Repaired or masked 2-D float array matching ``seg`` shape.

    Raises:
        ValueError: If ``seg`` is not 2-D, ``axis`` is invalid, or ``method`` is not
            ``"linear"`` or ``"mask"``.
    """
    if method not in ("linear", "mask"):
        raise ValueError(f"method must be 'linear' or 'mask'; got {method!r}")
    arr = np.asarray(seg, dtype=float)
    if arr.ndim != 2:
        raise ValueError(f"interpolate_intervals requires a 2-D array, got shape {arr.shape}")
    if axis not in (0, 1, -1, -2):
        raise ValueError(f"axis must be 0, 1, -1, or -2 for 2-D seg; got {axis!r}")
    norm_axis = axis % 2
    out = np.moveaxis(arr, norm_axis, 0).copy()
    n = out.shape[0]

    clipped = []
    for s, e in intervals:
        s_req, e_req = int(s), int(e)
        if e_req <= s_req or e_req <= 0 or s_req >= n:
            continue
        clipped.append((s_req, e_req, max(s_req, 0), min(e_req, n)))
    clipped.sort(key=lambda item: (item[2], item[3]))
    merged = []
    for s_req, e_req, s, e in clipped:
        if merged and s <= merged[-1][3]:
            prev_s_req, prev_e_req, prev_s, prev_e = merged[-1]
            merged[-1] = (min(prev_s_req, s_req), max(prev_e_req, e_req), prev_s, max(prev_e, e))
        else:
            merged.append((s_req, e_req, s, e))

    for s_req, e_req, s, e in merged:
        if method == "mask":
            out[s:e, :] = np.nan
            continue
        left_available = s_req >= 1
        right_available = e_req <= n - 1
        if not left_available and not right_available:
            warnings.warn(
                f"interpolate_intervals: interval ({s_req}, {e_req}) spans the whole "
                f"segment of {n} samples, so there is no clean sample to interpolate from. "
                "It is left unrepaired.",
                RuntimeWarning,
                stacklevel=2,
            )
            continue
        if left_available and right_available:
            left = out[s - 1, :]
            right = out[e, :]
            ramp = np.linspace(0, 1, e - s + 2)[1:-1][:, None]
            out[s:e, :] = left[None, :] + ramp * (right - left)[None, :]
        elif right_available:
            out[0:e, :] = out[e, :][None, :]
        else:
            out[s:n, :] = out[s - 1, :][None, :]
    return np.moveaxis(out, 0, norm_axis)


def _floored_robust_z(values, centre):
    """Robust z over the last axis: (values - centre) / (1.4826 * MAD), using a scale-relative
    floor so constant channels give z = 0 (not NaN), zero-MAD channels with isolated spikes
    still flag, and amplitude scaling is preserved."""
    diff = values - centre
    mad = np.median(np.abs(diff), axis=2, keepdims=True) * 1.4826
    scale_floor = np.finfo(float).eps * np.max(np.abs(diff), axis=2, keepdims=True)
    scale = np.where(mad > scale_floor, mad, scale_floor)
    return np.where(scale > 0.0, diff / np.where(scale > 0.0, scale, 1.0), 0.0)


def _pooled_robust_z(resid, scale):
    """Residual / (1.4826 * pooled MAD scale). The caller refuses a zero scale."""
    return resid / (1.4826 * scale)


def _validate_donor_mask(donor_mask: Any, n_trials: int, caller: str) -> np.ndarray:
    """Validate that ``donor_mask`` is a 1-D boolean mask of length ``n_trials`` with >=1 True."""
    donor_arr = np.asarray(donor_mask)
    if donor_arr.dtype != bool or donor_arr.ndim != 1 or donor_arr.shape[0] != n_trials:
        raise ValueError(
            f"{caller}: donor_mask must be 1-D bool of length {n_trials}; "
            f"got shape {donor_arr.shape}, dtype {donor_arr.dtype}."
        )
    if not np.any(donor_arr):
        raise ValueError(f"{caller}: donor_mask must contain at least one True donor trial.")
    return donor_arr


def _validate_repair_controls(
    n_trials: int,
    min_trials: int,
    groups: Any,
    donor_mask: Any,
    action: str,
    caller: str,
) -> tuple[Any, Any]:
    """Validate ``groups``, ``donor_mask``, and ``action`` for trial/band repair."""
    if action not in ("substitute", "mask"):
        raise ValueError(f"{caller}: action must be 'substitute' or 'mask'; got {action!r}.")
    groups_arr = None
    if groups is not None:
        groups_arr = np.asarray(groups)
        if groups_arr.ndim != 1 or groups_arr.shape[0] != n_trials:
            raise ValueError(
                f"{caller}: groups must be 1-D with length {n_trials}; got shape {groups_arr.shape}."
            )
    donor_arr = None
    if donor_mask is not None:
        donor_arr = _validate_donor_mask(donor_mask, n_trials, caller)
    if groups_arr is not None:
        for g in np.unique(groups_arr):
            g_mask = groups_arr == g
            g_count = int(np.sum(g_mask))
            if g_count < min_trials:
                raise ValueError(
                    f"{caller}: group {g!r} has {g_count} trials, fewer than min_trials={min_trials}."
                )
            if donor_arr is not None and not np.any(donor_arr & g_mask):
                raise ValueError(
                    f"{caller}: group {g!r} has no True entry in donor_mask."
                )
    return groups_arr, donor_arr


def _repair_lfp_trials_block(
    segments: np.ndarray,
    times_arr: Any,
    z_thresh: float,
    effective_exclude: Any,
    max_trial_fraction: Any,
    donor_arr: Any,
    action: str,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Run synchrony detection and substitution/masking on one homogeneous trial block."""
    n_trials = segments.shape[0]
    med_t = np.median(segments, axis=2, keepdims=True)
    diff_seg = segments - med_t
    mad_seg = np.median(np.abs(diff_seg), axis=2, keepdims=True) * 1.4826
    z = _floored_robust_z(segments, med_t)
    eps = np.finfo(float).eps
    zero_mad_mask = mad_seg <= eps * np.maximum(np.max(np.abs(diff_seg), axis=2, keepdims=True), 0.0)
    used_quantized_scale = False
    for t_i in np.flatnonzero(zero_mad_mask.any(axis=1)[:, 0]):
        active_mads = mad_seg[t_i, ~zero_mad_mask[t_i, :, 0], 0]
        active_med_t = float(np.median(active_mads)) if active_mads.size else 0.0
        for ch_i in np.flatnonzero(zero_mad_mask[t_i, :, 0]):
            abs_d = np.abs(diff_seg[t_i, ch_i])
            nz = abs_d[abs_d > 0.0]
            if nz.size >= 2:
                q_scale = 1.4826 * float(np.median(nz))
                z[t_i, ch_i] = diff_seg[t_i, ch_i] / q_scale
                used_quantized_scale = True
            elif nz.size == 1 and active_med_t > 0.0:
                z[t_i, ch_i] = diff_seg[t_i, ch_i] / active_med_t
                used_quantized_scale = True

    synchrony = np.median(np.abs(z), axis=1)
    sync_max = float(np.max(synchrony)) if synchrony.size else 0.0
    flagged = synchrony > z_thresh

    reward_excluded = 0
    if effective_exclude is not None and times_arr is not None:
        in_excluded_window = (times_arr >= effective_exclude[0]) & (times_arr < effective_exclude[1])
        reward_excluded = int((flagged & in_excluded_window[None, :]).sum())
        flagged = flagged & ~in_excluded_window[None, :]

    eligible_base = np.ones(n_trials, dtype=bool) if donor_arr is None else donor_arr
    per_sample_fraction = flagged[eligible_base].mean(axis=0)
    max_sample_frac = float(per_sample_fraction.max()) if per_sample_fraction.size else 0.0
    n_protected = 0
    block_warnings: list[str] = []
    if max_trial_fraction is not None:
        time_locked = per_sample_fraction > float(max_trial_fraction)
        n_protected = int(time_locked.sum())
        if time_locked.any():
            block_warnings.append(f"time_locked_samples_not_repaired_{n_protected}_samples")
            flagged = flagged & ~time_locked[None, :]

    repaired = segments.copy()
    if flagged.any():
        if action == "mask":
            for ti in np.flatnonzero(flagged.any(axis=0)):
                repaired[flagged[:, ti], :, ti] = np.nan
        else:
            for ti in np.flatnonzero(flagged.any(axis=0)):
                bad_tr = flagged[:, ti]
                donor_tr = eligible_base & ~bad_tr
                if not np.any(donor_tr):
                    donor_tr = eligible_base
                donor_med = np.median(segments[donor_tr, :, ti], axis=0)
                repaired[bad_tr, :, ti] = donor_med

    meta = {
        "used_quantized_scale": used_quantized_scale,
        "synchrony_z_max": sync_max,
        "reward_excluded_cells": reward_excluded,
        "max_fraction_trials_flagged_at_a_sample": max_sample_frac,
        "n_time_locked_samples_protected": n_protected,
        "warnings": block_warnings,
    }
    return repaired, flagged, meta


def repair_lfp_trials(segments, times_ms=None, z_thresh=Z_THRESH,
                      exclude_window_ms=None, reward_window_ms=None, min_trials=5,
                      max_trial_fraction=0.5, *,
                      groups=None, donor_mask=None, action="substitute"):
    """Cross-channel-synchrony detection + cross-trial-median substitution.

    Parameters
    ----------
    segments : ndarray, shape (n_trials, n_channels, n_times)
        Raw or band-filtered LFP, trial-segmented, all channels of interest for the
        synchrony statistic (more channels = a better-conditioned synchrony score; a
        single-digit channel count still works but is a weaker detector than the full
        probe -- state how many channels were used when reporting a repair rate).
    times_ms : ndarray, shape (n_times,), optional
        Time axis in ms relative to trial onset. Required only if exclude_window_ms
        (or legacy reward_window_ms) is not None.
    z_thresh : float
        Cross-channel-synchrony threshold (default 6.0, see module docstring).
    exclude_window_ms : (float, float) or None
        Samples with times_ms in this half-open interval are never flagged for repair.
        Pass None to disable (default).
    reward_window_ms : (float, float) or None, optional
        Deprecated alias for exclude_window_ms.
    min_trials : int
        Below this many trials the cross-trial median is not meaningful, so a
        ValueError naming the minimum and the count given is raised (this was
        once a silent pass-through of the untouched input).
    max_trial_fraction : float or None
        A time sample flagged on more than this fraction of trials is treated as
        time-locked signal, not artifact, and is never substituted. Default 0.5; pass
        None to disable the guard.

        The detector is cross-channel synchrony, and an evoked response is synchronous
        across channels by construction, so it is flagged exactly like an artifact. The
        substitution then replaces each trial's own deflection with the cross-trial median
        of the same deflection, which preserves the trial average while erasing the
        single-trial variability many analyses are built on. Measured on 40 trials x 16
        channels with a sharp evoked deflection whose amplitude varied across trials, with
        the guard disabled: the correlation between the true single-trial amplitude and the
        repaired peak fell from 0.9996 to 0.4607 and the across-trial SD at the peak fell
        from 8.27 to 3.64, while the mean moved only from 29.33 to 28.59 -- so the damage
        does not show up in a trial average.

        The threshold is where the substitution becomes self-defeating rather than a tuned
        value: substitution replaces flagged trials with a median taken over ALL trials, so
        once more than half the trials are flagged at a sample, the "clean" median is drawn
        mostly from the flagged population and cannot be removing a rare contaminant.
        `exclude_window_ms` remains the way to protect a known response window explicitly.
    groups : array-like of shape (n_trials,), optional
        Condition/block labels so detection and donor substitution run separately
        per block.
    donor_mask : array-like of bool of shape (n_trials,), optional
        Boolean mask of eligible donor trials (e.g., training fold). When provided,
        time-locked protection and substitution medians are computed from donor
        trials only, preventing held-out trial leakage.
    action : {'substitute', 'mask'}, default 'substitute'
        ``'substitute'`` replaces flagged cells with the clean donor median;
        ``'mask'`` sets flagged cells to ``NaN`` without imputation.

    Returns
    -------
    repaired : ndarray, same shape as segments
    frac_flagged : float
        Fraction of (trial, time) cells flagged and repaired (substituted or masked).
    diagnostics : dict
        n_trials, n_channels, n_times, n_flagged_cells, reward_excluded_cells,
        synchrony_z_max, z_thresh, exclude_window_ms, reward_window_ms,
        max_trial_fraction, n_time_locked_samples_protected,
        max_fraction_trials_flagged_at_a_sample, action, repaired_mask, warnings.

    Raises
    ------
    ValueError
        If ``segments`` is not 3-D, contains NaN or Inf, or holds fewer than
        ``min_trials`` trials.

    References:
        Leys, C., et al. (2013). Detecting outliers: do not use standard
        deviation around the mean, use absolute deviation around the median.
        J. Exp. Soc. Psychol. doi:10.1016/j.jesp.2013.03.013 -- the median/MAD
        (x1.4826) robust z-scores the synchrony detector is built from. The
        cross-channel synchrony statistic and the cross-trial median
        substitution are jnwb's, not the paper's.
    """
    # A window is meaningless without the time axis it indexes. Both were silently dropped
    # when `times_ms` was None, while `diagnostics` still echoed `exclude_window_ms` back
    # and reported `reward_excluded_cells: 0` with an empty warnings list -- a protection
    # asserted but never applied.
    if times_ms is None and (exclude_window_ms is not None or reward_window_ms is not None):
        given = "exclude_window_ms" if exclude_window_ms is not None else "reward_window_ms"
        raise ValueError(
            f"repair_lfp_trials: {given} was given without times_ms, so there is no time "
            "axis to apply it to. The window used to be dropped while the diagnostics "
            "still reported it as applied. Pass times_ms, or drop the window argument."
        )
    if (
        exclude_window_ms is not None
        and reward_window_ms is not None
        and tuple(exclude_window_ms) != tuple(reward_window_ms)
    ):
        raise ValueError(
            "repair_lfp_trials: exclude_window_ms and reward_window_ms disagree; pass only exclude_window_ms."
        )
    if isinstance(z_thresh, bool) or not np.isfinite(float(z_thresh)) or float(z_thresh) <= 0.0:
        raise ValueError(f"repair_lfp_trials: z_thresh must be a finite positive number; got {z_thresh!r}.")
    if max_trial_fraction is not None:
        if (
            isinstance(max_trial_fraction, bool)
            or not np.isfinite(float(max_trial_fraction))
            or not (0.0 <= float(max_trial_fraction) <= 1.0)
        ):
            raise ValueError(
                f"repair_lfp_trials: max_trial_fraction must be a finite number in [0, 1]; got {max_trial_fraction!r}."
            )
    effective_exclude = exclude_window_ms if exclude_window_ms is not None else reward_window_ms
    segments = np.asarray(segments, dtype=np.float64)
    if segments.ndim != 3:
        raise ValueError(f"segments must be (n_trials, n_channels, n_times), got shape {segments.shape}")
    if not np.all(np.isfinite(segments)):
        # A NaN hid its own trial's artifact behind a nan synchrony score and wrote NaN
        # into the repaired values of other trials, both silently.
        n_bad = int((~np.isfinite(segments)).sum())
        raise ValueError(f"segments contains {n_bad} NaN or Inf values; repair or drop those cells first")
    n_trials, n_channels, n_times = segments.shape

    diagnostics = {
        "n_trials": int(n_trials), "n_channels": int(n_channels), "n_times": int(n_times),
        "z_thresh": float(z_thresh), "exclude_window_ms": effective_exclude,
        "reward_window_ms": effective_exclude,
        "n_flagged_cells": 0, "reward_excluded_cells": 0, "synchrony_z_max": 0.0,
        "max_trial_fraction": max_trial_fraction,
        "n_time_locked_samples_protected": 0,
        "max_fraction_trials_flagged_at_a_sample": 0.0,
        "action": action,
        "repaired_mask": np.zeros((n_trials, n_times), dtype=bool),
        "warnings": [],
    }
    groups_arr, donor_arr = _validate_repair_controls(
        n_trials, min_trials, groups, donor_mask, action, "repair_lfp_trials"
    )
    if times_ms is not None:
        times_arr = np.asarray(times_ms, dtype=float)
        if times_arr.ndim != 1 or times_arr.shape[0] != segments.shape[2]:
            raise ValueError(
                f"repair_lfp_trials: times_ms must be 1-D with length {segments.shape[2]}; "
                f"got shape {times_arr.shape}"
            )
        if not np.all(np.isfinite(times_arr)):
            raise ValueError("repair_lfp_trials: times_ms must be finite.")
    else:
        times_arr = None
    if effective_exclude is not None:
        try:
            lo_ex, hi_ex = effective_exclude
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"repair_lfp_trials: exclude_window_ms must be a (start, end) pair; got {effective_exclude!r}"
            ) from exc
        if (
            isinstance(lo_ex, bool)
            or isinstance(hi_ex, bool)
            or not (np.isfinite(lo_ex) and np.isfinite(hi_ex))
            or float(lo_ex) > float(hi_ex)
        ):
            raise ValueError(
                f"repair_lfp_trials: exclude_window_ms bounds must be finite with start <= end; "
                f"got {effective_exclude!r}"
            )
    if n_trials < min_trials:
        raise ValueError(
            f"repair_lfp_trials needs at least {min_trials} trials for a cross-trial "
            f"median; got {n_trials}"
        )

    # ---- cross-channel synchrony + substitution/masking (per group when given) ----------------
    if groups_arr is None:
        repaired, flagged, meta = _repair_lfp_trials_block(
            segments, times_arr, z_thresh, effective_exclude, max_trial_fraction, donor_arr, action
        )
        diagnostics["synchrony_z_max"] = meta["synchrony_z_max"]
        diagnostics["reward_excluded_cells"] = meta["reward_excluded_cells"]
        diagnostics["max_fraction_trials_flagged_at_a_sample"] = meta["max_fraction_trials_flagged_at_a_sample"]
        diagnostics["n_time_locked_samples_protected"] = meta["n_time_locked_samples_protected"]
        diagnostics["warnings"].extend(meta["warnings"])
        used_quantized_scale = meta["used_quantized_scale"]
    else:
        repaired = segments.copy()
        flagged = np.zeros((n_trials, n_times), dtype=bool)
        used_quantized_scale = False
        for g in np.unique(groups_arr):
            idx = np.flatnonzero(groups_arr == g)
            g_donor = None if donor_arr is None else donor_arr[idx]
            g_rep, g_flag, meta = _repair_lfp_trials_block(
                segments[idx], times_arr, z_thresh, effective_exclude, max_trial_fraction, g_donor, action
            )
            repaired[idx] = g_rep
            flagged[idx] = g_flag
            diagnostics["synchrony_z_max"] = max(diagnostics["synchrony_z_max"], meta["synchrony_z_max"])
            diagnostics["reward_excluded_cells"] += meta["reward_excluded_cells"]
            diagnostics["max_fraction_trials_flagged_at_a_sample"] = max(
                diagnostics["max_fraction_trials_flagged_at_a_sample"],
                meta["max_fraction_trials_flagged_at_a_sample"],
            )
            diagnostics["n_time_locked_samples_protected"] += meta["n_time_locked_samples_protected"]
            diagnostics["warnings"].extend(meta["warnings"])
            used_quantized_scale = used_quantized_scale or meta["used_quantized_scale"]

    if used_quantized_scale:
        msg = (
            "repair_lfp_trials: channel(s) in a trial have zero MAD "
            "(quantized/clipped trace); using per-channel non-zero step scale to prevent "
            "1-LSB z-score inflation."
        )
        diagnostics["warnings"].append(msg)
        warnings.warn(msg, RuntimeWarning, stacklevel=2)

    diagnostics["n_flagged_cells"] = int(flagged.sum())
    diagnostics["repaired_mask"] = flagged.copy()
    frac_flagged = float(flagged.mean())
    return repaired, frac_flagged, diagnostics


#: The bands :func:`repair_band_artifacts` uses when ``band_ranges_hz`` is None.
_REPAIR_BANDS = {"Theta(4-8Hz)": (4, 8), "Alpha(8-14Hz)": (8, 14), "Beta(14-30Hz)": (14, 30),
                 "Gamma(Low,30-50Hz)": (30, 50), "Gamma(High,50-80Hz)": (50, 80)}
TFR_Z_THRESH = 6.0


def __getattr__(name):
    # DEFAULT_BANDS is deprecated in 0.2.17. It returns the live default object, so an in-place
    # edit still changes what band_ranges_hz=None reads, as it did before.
    if name == "DEFAULT_BANDS":
        warnings.warn(
            "jnwb.artifact_repair.DEFAULT_BANDS is deprecated and will be removed once no known "
            "consumer imports it; "
            "no replacement: repair_band_artifacts(band_ranges_hz=None) uses the same bands",
            DeprecationWarning,
            stacklevel=2,
        )
        return _REPAIR_BANDS
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted([*globals(), "DEFAULT_BANDS"])


#: Accepted tails for :func:`detect_band_outliers`. ``"upper"`` is the default because the
#: artifacts this detector was built for are power *increases*; see that function's warning
#: about what ``"both"`` costs when the response of interest is a decrease.
DETECTION_TAILS = ("upper", "both")


def detect_band_outliers(
    band_trace,
    z_thresh=TFR_Z_THRESH,
    sided="upper",
    *,
    donor_mask=None,
    transform: str = "linear",
):
    """Flag (trial, time) cells whose power departs from the cross-trial trend.

    Split out of :func:`repair_band_artifacts` so the detection *rule* can be reused
    without the substitution it is normally paired with, and without the 4-D array layout that
    function requires. It exists because the rule was demonstrably easier to retype than to
    reuse: a downstream reimplementation silently turned this one-sided test into a two-sided
    one while its docstring still claimed parity with the library. Exposing the detector makes
    the tail an argument the caller states, rather than a detail buried in a copy.

    trend = median over trials (the shared evoked shape); resid = value - trend;
    scale = median(|resid|) pooled over all (trial, time) -- a single global scale, not one per
    time bin, because a per-bin MAD is itself inflated during the evoked response and would
    mask a real outlier exactly where one matters most.

    Args:
        band_trace: (n_trials, n_times) array, already reduced to one value per (trial, time).
        z_thresh: robust-z threshold.
        sided: ``"upper"`` (default) flags increases only. ``"both"`` also flags decreases.
        donor_mask: Optional 1-D boolean mask of length ``n_trials`` restricting the
            cross-trial median trend and pooled MAD scale to donor rows only.
        transform: ``"linear"`` (default) or ``"log10"`` (scores log10-transformed trace for
            multiplicative / heteroscedastic power; requires strictly positive values).

    Returns:
        (flagged, scale) -- a bool (n_trials, n_times) mask and the pooled robust scale. A
        scale of 0.0 means the trend was matched to round-off and nothing is flagged.

    Raises:
        TypeError: If ``z_thresh`` is a boolean.
        ValueError: If ``band_trace`` is not 2-D, contains NaN or Inf, ``transform`` is
            invalid, or ``transform="log10"`` receives non-positive values.

    References:
        Leys, C., et al. (2013). Detecting outliers: do not use standard
        deviation around the mean, use absolute deviation around the median.
        J. Exp. Soc. Psychol. doi:10.1016/j.jesp.2013.03.013 -- the median/MAD
        outlier rule (x1.4826), here with a pooled global scale over all
        (trial, time) rather than per-bin scales, and a caller-set threshold.

    Warning:
        ``sided="both"`` is not the conservative choice. When the response under study is a
        power decrease, a two-sided detector flags genuine decreases as artifacts and
        substitutes them away -- the detector eats the effect it was meant to protect. Choose
        ``"both"`` only when artifacts in this data genuinely go in both directions.
    """
    if sided not in DETECTION_TAILS:
        raise ValueError(f"sided must be one of {list(DETECTION_TAILS)}; got {sided!r}")
    if transform not in ("linear", "log10"):
        raise ValueError(f"transform must be 'linear' or 'log10'; got {transform!r}")
    if isinstance(z_thresh, (bool, np.bool_)):
        raise TypeError(f"z_thresh must be a positive real number, got {z_thresh!r}")
    z_val = float(z_thresh)
    if not (np.isfinite(z_val) and z_val > 0.0):
        raise ValueError(f"z_thresh must be finite and positive, got {z_thresh!r}")
    band_trace = np.asarray(band_trace, dtype=float)
    if band_trace.ndim != 2:
        raise ValueError(f"band_trace must be 2-D (n_trials, n_times), got shape {band_trace.shape}")
    if not np.all(np.isfinite(band_trace)):
        # A NaN made the pooled scale NaN, so nothing anywhere could be flagged.
        raise ValueError("band_trace contains NaN or Inf; repair or drop those cells first")
    if transform == "log10":
        if not np.all(band_trace > 0.0):
            raise ValueError("detect_band_outliers: transform='log10' requires strictly positive band_trace")
        band_trace = np.log10(band_trace)
    if donor_mask is not None:
        donor_arr = _validate_donor_mask(donor_mask, band_trace.shape[0], "detect_band_outliers")
        ref = band_trace[donor_arr]
    else:
        ref = band_trace
    trend = np.median(ref, axis=0)
    resid_ref = ref - trend[None, :]
    scale = np.median(np.abs(resid_ref))
    # Degenerate only when the residual scale is round-off relative to the data. The absolute
    # 1e-12 cutoff this replaces flagged nothing in power expressed at small amplitude.
    if scale <= np.finfo(float).eps * np.max(np.abs(ref)):
        return np.zeros(band_trace.shape, dtype=bool), 0.0
    resid = band_trace - trend[None, :]
    z = _pooled_robust_z(resid, scale)
    flagged = np.abs(z) > z_val if sided == "both" else z > z_val
    return flagged, float(scale)


def _repair_band_block(
    repaired: np.ndarray,
    idx: np.ndarray,
    sub_power: np.ndarray,
    sel: np.ndarray,
    freq_idx: np.ndarray,
    donor_arr: Any,
    z_thresh: float,
    sided: str,
    max_trial_fraction: Any,
    action: str,
    transform: str,
) -> tuple[int, int]:
    """Run outlier detection and repair on one ``(band, block)`` slice."""
    n_sub = sub_power.shape[0]
    band_trace = np.median(sub_power[:, :, sel, :], axis=1).mean(axis=1)
    eligible_base = np.ones(n_sub, dtype=bool) if donor_arr is None else donor_arr[idx]
    flagged, scale = detect_band_outliers(
        band_trace,
        z_thresh=z_thresh,
        sided=sided,
        donor_mask=None if donor_arr is None else donor_arr[idx],
        transform=transform,
    )
    n_cells = int(flagged.size)
    if scale == 0.0:
        return 0, n_cells
    if max_trial_fraction is not None:
        time_locked = flagged[eligible_base].mean(axis=0) > float(max_trial_fraction)
        if time_locked.any():
            flagged = flagged & ~time_locked[None, :]
    n_flagged = int(flagged.sum())
    if not flagged.any():
        return n_flagged, n_cells

    if action == "mask":
        for ti in np.flatnonzero(flagged.any(axis=0)):
            for b in np.flatnonzero(flagged[:, ti]):
                repaired[idx[b]][:, freq_idx, ti] = np.nan
    else:
        for ti in np.flatnonzero(flagged.any(axis=0)):
            bad_tr = flagged[:, ti]
            donor_tr = eligible_base & ~bad_tr
            if not np.any(donor_tr):
                donor_tr = eligible_base
            band_median = np.median(sub_power[donor_tr][:, :, sel, ti], axis=0)
            for b in np.flatnonzero(bad_tr):
                repaired[idx[b]][:, freq_idx, ti] = band_median
    return n_flagged, n_cells


def repair_band_artifacts(
    power,
    freqs_hz=Default(REQUIRED),
    band_ranges_hz=Default(None),
    z_thresh=TFR_Z_THRESH,
    sided="upper",
    max_trial_fraction=None,
    *,
    freqs=Default(REQUIRED),
    band_ranges=Default(None),
    groups=None,
    donor_mask=None,
    action="substitute",
    transform: str = "linear",
):
    """Per-band, cross-trial-median substitution of sparse single-trial TFR power spikes.

    Detection runs separately per band (not pooled 3-200 Hz)
    so a spike confined to one band cannot be diluted below threshold by ~99 mostly-unaffected
    frequency rows.

    Per band: channel-mean power within that band's frequency rows, per trial x time.
    trend[time] = median over trials (the shared evoked shape); resid = value - trend;
    scale = median(|resid|) POOLED over all (trial, time) in that band (a single global scale,
    not one per time bin -- a per-time-bin MAD is itself inflated during the evoked response and
    would mask a real outlier there). Any (trial,
    time) with resid/scale beyond z_thresh has ALL channels and ALL of that band's frequency
    rows, at that time index only, replaced by the cross-trial median ("2 11 2 -> 2 2 2": median
    across trials at the same condition and time, not a temporal filter). Detection itself is
    :func:`detect_band_outliers`, which this function calls rather than restates -- the rule has
    exactly one implementation. One-sided by default: artifacts are power INCREASES, not
    decreases. Read that function's warning before passing ``sided="both"``.

    Args:
        power: (n_trials, n_channels, n_freqs, n_times), or (n_trials, n_freqs, n_times) for data
            already reduced over channels -- the reduced form returns the same reduced shape. Detection
            runs on the channel-averaged trace in both cases, so the two agree by construction; the 3-D
            form exists so a caller holding channel-averaged power can call this instead of retyping it.
        freqs_hz: 1D array of frequency coordinates in Hz.
        band_ranges_hz: Optional dict mapping band name to ``(low_hz, high_hz)``; defaults to
            ``_REPAIR_BANDS``.
        z_thresh: Robust z-score threshold (default ``TFR_Z_THRESH``).
        sided: ``"upper"`` (default) or ``"both"``.
        freqs: Deprecated alias for ``freqs_hz`` (in Hz).
        band_ranges: Deprecated alias for ``band_ranges_hz`` (in Hz).
        groups: Optional ``(n_trials,)`` condition/block labels so detection and
            donor substitution run separately per block.
        donor_mask: Optional ``(n_trials,)`` boolean mask of eligible donor trials.
            When provided, trend, pooled scale, time-locked protection, and
            substitution medians use donor trials only.
        action: ``"substitute"`` (default, cross-trial donor median) or ``"mask"``
            (sets flagged cells to ``NaN``).
        transform: ``"linear"`` (default) or ``"log10"`` (passed to
            :func:`detect_band_outliers` for multiplicative power scaling; substitution/masking
            still operates on the input ``power``).

    Returns:
        (repaired, frac_flagged_by_band).

    Raises:
        TypeError: If ``freqs_hz`` (and its alias ``freqs``) is omitted.
        ValueError: If ``power`` is not 3-D or 4-D, or holds fewer than 5 trials.

    References:
        Leys, C., et al. (2013). Detecting outliers: do not use standard
        deviation around the mean, use absolute deviation around the median.
        J. Exp. Soc. Psychol. doi:10.1016/j.jesp.2013.03.013 -- the median/MAD
        outlier rule the detector applies per band, through
        :func:`detect_band_outliers`. The cross-trial median substitution of
        flagged cells is jnwb's, not the paper's.
    """
    freqs = resolve_unit_alias(
        freqs_hz,
        freqs,
        canonical_name="freqs_hz",
        alias_name="freqs",
        func_name="repair_band_artifacts",
    )
    band_ranges = resolve_unit_alias(
        band_ranges_hz,
        band_ranges,
        canonical_name="band_ranges_hz",
        alias_name="band_ranges",
        func_name="repair_band_artifacts",
    )
    band_ranges = _REPAIR_BANDS if band_ranges is None else band_ranges
    refuse_nonfinite_times(freqs, "repair_band_artifacts", "freqs_hz")
    # A NaN cell hid its trial's artifact and, with no band matching, passed through silently.
    refuse_nonfinite_times(power, "repair_band_artifacts", "power")
    power = np.asarray(power)
    if power.ndim not in (3, 4):
        raise ValueError(
            "power must be (n_trials, n_channels, n_freqs, n_times) or, for data already "
            f"reduced over channels, (n_trials, n_freqs, n_times); got ndim={power.ndim}"
        )
    # A caller holding channel-averaged power should not have to retype the rule to use it.
    # Detection already runs on the channel-averaged trace either way, so a length-1 channel
    # axis makes the 3-D case bit-identical to the 4-D path rather than a second code path.
    channel_axis_added = power.ndim == 3
    if channel_axis_added:
        power = power[:, None, :, :]
    n_trials = power.shape[0]
    if n_trials < 5:
        raise ValueError(
            f"repair_band_artifacts needs at least 5 trials for a cross-trial "
            f"median; got {n_trials}"
        )
    freqs = np.asarray(freqs, dtype=float)
    if freqs.ndim != 1 or freqs.shape[0] != power.shape[2]:
        raise ValueError(
            f"repair_band_artifacts: freqs_hz must be 1-D with length {power.shape[2]}; "
            f"got shape {freqs.shape}"
        )

    if max_trial_fraction is not None:
        if isinstance(max_trial_fraction, (bool, np.bool_)) or not (
            np.isfinite(max_trial_fraction) and 0.0 < float(max_trial_fraction) <= 1.0
        ):
            raise ValueError(f"max_trial_fraction must be in (0, 1], got {max_trial_fraction!r}")
    groups_arr, donor_arr = _validate_repair_controls(
        n_trials, 5, groups, donor_mask, action, "repair_band_artifacts"
    )

    repaired = power.astype(float, copy=True)
    frac_flagged = {}

    if groups_arr is None:
        group_indices = [np.arange(n_trials)]
    else:
        group_indices = [
            np.flatnonzero(groups_arr == g) for g in np.unique(groups_arr)
        ]

    for name, (lo, hi) in band_ranges.items():
        sel = (freqs >= lo) & (freqs < hi)
        freq_idx = np.where(sel)[0]
        if freq_idx.size == 0:
            continue

        total_flagged_cells = 0
        total_cells = 0
        for idx in group_indices:
            sub_power = power if groups_arr is None else power[idx]
            n_flagged, n_cells = _repair_band_block(
                repaired, idx, sub_power, sel, freq_idx, donor_arr,
                z_thresh, sided, max_trial_fraction, action, transform,
            )
            total_flagged_cells += n_flagged
            total_cells += n_cells
        frac_flagged[name] = float(total_flagged_cells / max(1, total_cells))

    if channel_axis_added:
        repaired = repaired[:, 0]
    return repaired, frac_flagged
