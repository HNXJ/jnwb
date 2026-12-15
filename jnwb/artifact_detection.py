r"""
jnwb.artifact_detection -- bad-channel and bad-trial DETECTION (exclusion), for raw wideband LFP.

Distinct from jnwb.artifact_repair (interpolation/substitution within kept trials). This
module decides what to DROP entirely: whole channels, whole trials.

Method:

Bad channels: correlate every channel's raw trace against every other channel
(channel x channel Pearson correlation matrix, pooled across all trials/time). A channel whose
sensor contact is damaged or detached is uncorrelated with the rest of the probe -- its own
noise, not shared local field -- so its row of the correlation matrix separates out as a low
outlier relative to every other (good) channel's row. Per-channel summary statistic = median
off-diagonal correlation; flagged via a robust (MAD-based) z-score against the OTHER channels'
summaries, not a fixed correlation cutoff (channel-to-channel correlation baseline varies by
session/probe/reference scheme, so a fixed threshold does not transfer across sessions).

Bad trials: for a single GOOD channel, correlate every trial's waveform against every other
trial's waveform (trial x trial Pearson correlation matrix). A trial contaminated by a
transient artifact (movement, chewing, cable jerk) looks different from the bulk of trials for
that channel, so it separates out as a low-correlation outlier the same way a bad channel does
-- plus its own max |amplitude| is an outlier high. A genuine artifact is a shared physical
event that appears on every good channel, not a single-channel quirk, so a trial is only called bad by CONSENSUS across multiple good channels'
independent flags, not from one channel's flag alone (a single flagged channel more likely means
that channel is itself imperfectly screened, not that the trial is bad).
"""
from __future__ import annotations

from typing import Tuple

import numpy as np

from ._bins import refuse_infinite, refuse_nonfinite_times
from ._layout import require_channel_major

MAD_SCALE = 1.4826  # normal-consistent scaling for the median absolute deviation
MEAN_AD_SCALE = 1.253314  # normal-consistent scaling for the mean absolute deviation, sqrt(pi / 2)


def _robust_z_zero_fallback(x: np.ndarray) -> np.ndarray:
    """Robust z of each finite value about the median, scaled by the MAD.

    When more than half the values tie, the MAD is 0. The mean absolute deviation about the
    median, scaled by 1.253314, then stands in for it. Only when that is also 0, so that every
    value equals the median, are the z all 0 and no value is flagged.

    References:
        Iglewicz, B., & Hoaglin, D. C. (1993). How to Detect and Handle Outliers. ASQC Quality
        Press -- the modified z-score, and its mean-absolute-deviation scaling for a zero MAD.
    """
    x = np.asarray(x, dtype=float)
    valid = np.isfinite(x)
    if not np.any(valid):
        return np.full_like(x, np.nan)
    center = np.median(x[valid])
    scale = np.median(np.abs(x[valid] - center)) * MAD_SCALE
    # Degenerate only relative to the data: an absolute 1e-12 cutoff set every z to 0 for
    # small-amplitude quantities such as per-trial peak amplitude in volts.
    magnitude = np.finfo(float).eps * np.max(np.abs(x[valid]))
    if scale <= magnitude:
        scale = np.mean(np.abs(x[valid] - center)) * MEAN_AD_SCALE
    if scale <= magnitude:
        res = np.zeros_like(x)
        res[~valid] = np.nan
        return res
    z = (x - center) / scale
    z[~valid] = np.nan
    return z


def _pearson_rows(x: np.ndarray) -> np.ndarray:
    """Pearson correlation between the rows of a 2-D array. The body both public
    correlation helpers share: they differ in what a row is, not in what is computed."""
    return np.corrcoef(np.asarray(x, dtype=float))


def channel_correlation_matrix(data_ch_by_time: np.ndarray) -> np.ndarray:
    """data_ch_by_time: (n_channels, n_samples). Returns (n_channels, n_channels) Pearson corr.

    A time-major array used to pass straight through: a (6000, 64) input returned a
    (6000, 6000) matrix, and ``bad_channels_from_correlation`` then reported a 6000-entry
    verdict flagging 0 "channels". The refusal is here rather than in the verdict because
    this is where rows stop being channels.

    Raises:
        ValueError: If ``data_ch_by_time`` contains non-finite values, or is 2-D with more
            rows than the laminar channel-count limit.

    References:
        Bigdely-Shamlo, N., et al. (2015). The PREP pipeline: standardized
        preprocessing for large-scale EEG analysis. Front. Neuroinform.
        doi:10.3389/fninf.2015.00016 -- correlation-based bad-channel screening,
        for which this is the Pearson matrix the detector consumes. The paper's
        screening criteria are not this function.
    """
    arr = np.asarray(data_ch_by_time, dtype=float)
    if arr.ndim != 2:
        raise ValueError(
            f"channel_correlation_matrix: data_ch_by_time must be 2-D (n_channels, n_samples), got shape {arr.shape}."
        )
    refuse_nonfinite_times(arr, "channel_correlation_matrix", "data_ch_by_time")
    require_channel_major(
        arr, 0, "channel_correlation_matrix", argument="data_ch_by_time"
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        return _pearson_rows(arr)


def _offdiag_median_z(corr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Median off-diagonal entry per row and its robust z-score, flagging all-NaN rows."""
    n = corr.shape[0]
    off_diag_mask = ~np.eye(n, dtype=bool)
    summary = np.empty(n, dtype=float)
    unconnected = np.zeros(n, dtype=bool)
    for i in range(n):
        row = corr[i][off_diag_mask[i]]
        valid_entries = row[np.isfinite(row)]
        if len(valid_entries) == 0:
            summary[i] = np.nan
            unconnected[i] = True
        else:
            summary[i] = float(np.median(valid_entries))
    z = _robust_z_zero_fallback(summary)
    z[unconnected] = -np.inf
    return summary, z, unconnected


def bad_channels_from_correlation(corr: np.ndarray, z_thresh: float = 5.0) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """corr: (n_ch, n_ch). Returns (bad_mask, summary_per_channel, z_per_channel).

    summary = median off-diagonal correlation for that channel's row (how well it agrees with
    the rest of the probe). bad = summary is a robust-z low outlier vs the OTHER channels'
    summaries (self-referential: a session with genuinely no bad channels should flag ~0).

    References:
        Bigdely-Shamlo, N., et al. (2015). The PREP pipeline: standardized
        preprocessing for large-scale EEG analysis. Front. Neuroinform.
        doi:10.3389/fninf.2015.00016 -- correlation-based bad-channel screening.
        This flags median off-diagonal correlation as a robust-z low outlier
        against the other channels, not PREP's criteria.
        Leys, C., et al. (2013). Detecting outliers: do not use standard
        deviation around the mean, use absolute deviation around the median.
        J. Exp. Soc. Psychol. doi:10.1016/j.jesp.2013.03.013 -- the median/MAD
        outlier rule, with the normal-consistent x1.4826 scaling. The default
        threshold (5.0) is jnwb's, not the paper's.

    A NaN entry is missing and left out of the channel's median; an infinite entry is
    refused with a ``ValueError`` naming ``corr``.

    Raises:
        ValueError: If ``corr`` contains any infinite entry.
    """
    corr_arr = np.asarray(corr, dtype=float)
    if corr_arr.ndim != 2 or corr_arr.shape[0] != corr_arr.shape[1]:
        raise ValueError(
            f"bad_channels_from_correlation: corr must be 2-D square, got shape {corr_arr.shape}."
        )
    refuse_infinite(corr_arr, "bad_channels_from_correlation", "corr")
    n = corr_arr.shape[0]
    if n < 2:
        return np.zeros(n, dtype=bool), np.full(n, np.nan), np.full(n, np.nan)
    summary, z, unconnected = _offdiag_median_z(corr_arr)
    bad = (z < -z_thresh) | unconnected
    return bad, summary, z


def trial_correlation_matrix(trial_waveforms: np.ndarray) -> np.ndarray:
    """trial_waveforms: (n_trials, n_times), single channel. Returns (n_trials, n_trials) corr.

    A NaN or infinite sample propagates: every correlation the sample touches is
    non-finite, instead of the trial being dropped.

    References:
        Bigdely-Shamlo, N., et al. (2015). The PREP pipeline: standardized
        preprocessing for large-scale EEG analysis. Front. Neuroinform.
        doi:10.3389/fninf.2015.00016 -- correlation-based bad-trial screening,
        for which this is the Pearson matrix the detector consumes. The paper's
        screening criteria are not this function.
    """
    return _pearson_rows(trial_waveforms)


def bad_trials_single_channel(
    trial_waveforms: np.ndarray, corr_z_thresh: float = 5.0, amp_z_thresh: float = 5.0
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """trial_waveforms: (n_trials, n_times), single GOOD channel.

    Returns (flag_per_trial, corr_z_per_trial, amp_z_per_trial) -- robust z-scores, not the
    summaries they are computed from. This said ``corr_summary_per_trial, amp_per_trial``, so a
    reader took the third element for an amplitude in the signal's own unit; measured on one
    fixture, element seven was 332.40 against a true max |amplitude| of 54.21. The docs and the
    tests already named them ``corr_z`` and ``amp_z``; only this line did not.
    ``bad_channels_from_correlation`` above returns the summary *and* its z, so the two are not
    the same shape of return.

    A trial is flagged if its median correlation to all other trials on this channel is a low
    robust-z outlier, OR its own max |amplitude| is a high robust-z outlier (either is
    sufficient on a single channel; cross-channel consensus below is what actually decides
    exclusion).

    References:
        Bigdely-Shamlo, N., et al. (2015). The PREP pipeline: standardized
        preprocessing for large-scale EEG analysis. Front. Neuroinform.
        doi:10.3389/fninf.2015.00016 -- correlation-based bad-trial screening on
        a single channel. The cross-channel consensus that actually decides
        exclusion is jnwb's, not PREP's.
        Leys, C., et al. (2013). Detecting outliers: do not use standard
        deviation around the mean, use absolute deviation around the median.
        J. Exp. Soc. Psychol. doi:10.1016/j.jesp.2013.03.013 -- the median/MAD
        outlier rule (x1.4826) behind both the correlation and the amplitude
        flags. The default thresholds are jnwb's, not the paper's.

    A NaN sample is missing: the correlations it touches are left out of the medians.
    An infinite sample is refused with a ``ValueError`` naming ``trial_waveforms``.

    Raises:
        ValueError: If ``trial_waveforms`` contains any infinite sample.
    """
    trial_waveforms = np.asarray(trial_waveforms, dtype=float)
    refuse_infinite(trial_waveforms, "bad_trials_single_channel", "trial_waveforms")
    n = trial_waveforms.shape[0]
    if n < 2:
        return np.zeros(n, dtype=bool), np.full(n, np.nan), np.full(n, np.nan)
    corr = trial_correlation_matrix(trial_waveforms)
    _, corr_z, unconnected = _offdiag_median_z(corr)
    abs_w = np.abs(trial_waveforms)
    has_finite = np.any(np.isfinite(abs_w), axis=1)
    max_amp = np.full(n, np.nan, dtype=float)
    if np.any(has_finite):
        max_amp[has_finite] = np.nanmax(abs_w[has_finite], axis=1)
    amp_z = _robust_z_zero_fallback(max_amp)
    flag = (corr_z < -corr_z_thresh) | (amp_z > amp_z_thresh) | unconnected
    return flag, corr_z, amp_z


def consensus_bad_trials(per_channel_flags: np.ndarray, min_frac_channels: float = 0.5) -> Tuple[np.ndarray, np.ndarray]:
    """per_channel_flags: (n_good_channels, n_trials) bool. A trial is excluded only if flagged
    on at least `min_frac_channels` of the good channels independently -- the cross-channel-
    consensus requirement (real artifacts are shared events, not one channel's quirk).

    Returns (consensus_bad_mask, frac_channels_flagged_per_trial).

    Raises:
        ValueError: If ``per_channel_flags`` or ``min_frac_channels`` contains non-finite values.
    """
    refuse_nonfinite_times(per_channel_flags, "consensus_bad_trials", "per_channel_flags")
    # A NaN threshold makes every comparison False and flags nothing.
    refuse_nonfinite_times(min_frac_channels, "consensus_bad_trials", "min_frac_channels")
    per_channel_flags = np.asarray(per_channel_flags, dtype=bool)
    if per_channel_flags.shape[0] == 0:
        n_trials = per_channel_flags.shape[1] if per_channel_flags.ndim == 2 else 0
        return np.zeros(n_trials, dtype=bool), np.zeros(n_trials)
    frac = per_channel_flags.mean(axis=0)
    return frac >= min_frac_channels, frac
