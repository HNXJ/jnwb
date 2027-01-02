"""
jnwb.spiking -- spike-response metrics: firing rate/latency/z-score relative to behavioral
epochs, significance classification, and spike-LFP phase locking.

``compute_response_metrics``, ``classify_response_significance``, and ``phase_locking_index``
take plain spike-time arrays and caller-supplied epoch windows or LFP phase traces.
"""

import logging
import warnings
from typing import Any, Optional, Tuple, Dict, List, Union
import numpy as np

from ._bins import (
    bin_edges,
    check_bin_label,
    onset_locked_counts,
    onset_locked_counts_right,
    onset_window,
    refuse_infinite,
    refuse_nonfinite_times,
    whole_bin_count,
)
from ._spread import is_constant, r_squared
from ._units import _REQUIRED, _window_from_positional, resolve_unit_alias
from scipy import stats

log = logging.getLogger(__name__)


def compute_response_metrics(
    spike_times: np.ndarray,
    epoch_onsets: np.ndarray,
    baseline_window_s: Optional[Tuple[float, float]] = None,
    response_window_s: Optional[Tuple[float, float]] = None,
    z_score: bool = True,
    *,
    baseline_window: Optional[Tuple[float, float]] = None,
    response_window: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    """
    Compute firing rate and spike count metrics for stimulus responses.

    The windows are in **seconds**, and now say so. They used to be named
    `baseline_window` and `response_window`, which named no unit at all, while the
    `raster_psth(win_ms=)` a caller reaches in the same workflow (e.g.
    `examples/tutorials/01_end_to_end_analysis.py`) is in milliseconds. Both take a float 2-tuple,
    so a swap is silent and is off by 1000. The old spellings still work; passing both
    names with different values is an error rather than a silent precedence rule.

    Args:
        spike_times: Array of spike times (seconds, relative to epoch start)
        epoch_onsets: Array of epoch start times (seconds)
        baseline_window_s: (start, stop) seconds relative to epoch onset for baseline
        response_window_s: (start, stop) seconds relative to epoch onset for response
        z_score: If True, return z-scored response relative to baseline
        baseline_window: Deprecated alias for `baseline_window_s`, same unit.
        response_window: Deprecated alias for `response_window_s`, same unit.

    Returns:
        Dict with metrics:
        - baseline_rate: Spikes/sec during baseline
        - response_rate: Spikes/sec during response window
        - response_count: Total spikes in response window
        - response_zscore: Z-score of the response FIRING RATE relative to the baseline
          firing rate across trials, divided by the baseline SD with ddof 1 (sample SD).
          Rates, not counts, so unequal window lengths do not
          manufacture a response. NaN when the baseline has no across-trial variance (the
          same count in every trial, silent or not), where the normal approximation is
          undefined; use a
          Poisson rate-ratio test for those units rather than reading NaN as zero.
        - latency: Time to first spike after response window start (or None)
        - baseline_rates, response_rates: float arrays, one rate (spikes/s) per onset, in
          onset order. Zeros for every onset when there are no spikes, and empty with no
          onsets.
        - baseline_counts, response_counts: integer arrays, one spike count per onset, in
          the same order; the counts `classify_response_significance` tests.
        - baseline_duration_s, response_duration_s: each window's length in seconds.

    Raises:
        ValueError: a window whose start is at or after its stop; an ``epoch_onsets``
            entry that is not finite (the message names the index); or a non-finite
            ``spike_times`` entry (the message names how many spike times are non-finite --
            they used to be dropped without a word, so a train with a NaN in it read as a
            shorter clean one).

    Example:
        >>> metrics = compute_response_metrics(spike_times, epoch_onsets)
        >>> print(f"Response z-score: {metrics['response_zscore']:.2f}")
    """
    baseline_window_s = resolve_unit_alias(
        baseline_window_s, baseline_window,
        canonical_name="baseline_window_s", alias_name="baseline_window",
        func_name="compute_response_metrics", default=(-0.250, -0.050),
    )
    response_window_s = resolve_unit_alias(
        response_window_s, response_window,
        canonical_name="response_window_s", alias_name="response_window",
        func_name="compute_response_metrics", default=(0.0, 0.150),
    )
    # A reversed window made a negative duration: the count went negative while the rate,
    # a negative count over a negative duration, came out positive.
    for name, (start, stop) in (("baseline_window_s", baseline_window_s),
                                ("response_window_s", response_window_s)):
        if not (np.isfinite(start) and np.isfinite(stop)) or not start < stop:
            raise ValueError(
                f"compute_response_metrics: {name} needs finite start < stop, got ({start}, {stop})"
            )

    metrics = {
        'baseline_rate': 0.0,
        'response_rate': 0.0,
        'response_count': 0,
        # NaN: a z-score needs a baseline dispersion, which one trial does not provide and
        # zero spikes do not define. 0.0 reads as "measured, and exactly at baseline", and
        # `classify_response_significance` then returned confidence 'none' with pvalue 1.0
        # where the two-trial case correctly returned 'undefined' and NaN.
        'response_zscore': float('nan'),
        'latency': None,
        'n_trials': len(epoch_onsets),
        'baseline_rates': np.zeros(len(epoch_onsets)),
        'response_rates': np.zeros(len(epoch_onsets)),
        # Counts travel beside the rates because the test needs integers, and a rate times
        # its duration need not round-trip to the count exactly in floating point.
        'baseline_counts': np.zeros(len(epoch_onsets), dtype=np.int64),
        'response_counts': np.zeros(len(epoch_onsets), dtype=np.int64),
    }

    baseline_start, baseline_stop = baseline_window_s
    response_start, response_stop = response_window_s
    baseline_duration = baseline_stop - baseline_start
    response_duration = response_stop - response_start
    metrics['baseline_duration_s'] = float(baseline_duration)
    metrics['response_duration_s'] = float(response_duration)

    # Checked before the empty-train return, which would otherwise give every onset a zero row.
    refuse_nonfinite_times(epoch_onsets, "compute_response_metrics", "epoch_onsets")
    st = np.asarray(spike_times, dtype=float).ravel()
    n_nonfinite_spikes = int(np.count_nonzero(~np.isfinite(st)))
    if n_nonfinite_spikes:
        # A NaN spike time sorted past every finite spike and was selected by no window, so
        # it was dropped without a word and the metrics read as if the train were shorter.
        raise ValueError(
            f"compute_response_metrics: {n_nonfinite_spikes} of {st.size} spike time(s) are "
            "non-finite; drop or impute the non-finite spike times first."
        )
    if len(epoch_onsets) == 0 or len(spike_times) == 0:
        return metrics

    baseline_spikes = []
    response_spikes = []
    latencies = []

    # Spike minus onset in each right-open window, by binary search on the sorted float64
    # train (`onset_window`, the rule `bin_spikes` and `fano_factor` use).
    st = np.sort(st)
    onsets = np.asarray(epoch_onsets, dtype=float).ravel()
    b_lo, b_hi = onset_window(st, onsets, baseline_start, baseline_stop)
    r_lo, r_hi = onset_window(st, onsets, response_start, response_stop)

    for i, onset in enumerate(onsets):
        baseline_spikes.append(b_hi[i] - b_lo[i])
        response_count = r_hi[i] - r_lo[i]
        response_spikes.append(response_count)

        # Compute latency (first spike in response window)
        if response_count > 0:
            latency = (st[r_lo[i]] - onset) - response_start
            latencies.append(latency)

    # Compute rates
    baseline_count_total = np.sum(baseline_spikes)
    response_count_total = np.sum(response_spikes)

    baseline_rate = baseline_count_total / (len(epoch_onsets) * baseline_duration)
    response_rate = response_count_total / (len(epoch_onsets) * response_duration)

    metrics['baseline_rate'] = float(baseline_rate)
    metrics['response_rate'] = float(response_rate)
    metrics['response_count'] = int(response_count_total)
    baseline_rates = np.array(baseline_spikes, dtype=float) / baseline_duration
    response_rates = np.array(response_spikes, dtype=float) / response_duration
    metrics['baseline_rates'] = baseline_rates
    metrics['response_rates'] = response_rates
    metrics['baseline_counts'] = np.array(baseline_spikes, dtype=np.int64)
    metrics['response_counts'] = np.array(response_spikes, dtype=np.int64)

    # Compute z-score on RATES, not raw counts.
    #
    # The two windows need not be the same length, and the defaults are not: baseline is
    # 0.200 s and response 0.150 s. Differencing raw counts therefore charged a
    # homogeneous unit with a response it did not have, and the spurious z grew as the
    # square root of the firing rate because the count difference scales with the rate
    # while the baseline SD scales with its square root. A Poisson unit with no stimulus
    # response at all measured z = -0.47 at 20 Hz, -1.04 at 100 Hz and -1.91 at 500 Hz,
    # and `classify_response_significance` takes abs(z), so a fast non-responsive unit
    # would eventually be certified as responding. Dividing each window by its own
    # duration is exactly a no-op when the windows are equal, which is the case where
    # differencing counts was already correct.
    if z_score and len(baseline_spikes) > 1:
        baseline_std = np.std(baseline_rates, ddof=1)
        # Constancy by exact equality: 7 spikes in 0.15 s is 46.67 Hz in every trial, yet the
        # computed std is 7e-15, which made z about 1e15.
        if not is_constant(baseline_rates) and baseline_std > 0:
            response_zscore = (np.mean(response_rates) - np.mean(baseline_rates)) / baseline_std
            metrics['response_zscore'] = float(response_zscore)
        else:
            # A baseline with no across-trial variance leaves the normal approximation
            # undefined; it does not mean the unit failed to respond. Reporting 0.0 here
            # claimed 'no response' for the strongest possible evidence: a unit driven at
            # 133 Hz from a perfectly silent baseline returned z = +0.00, 'none'. NaN says
            # 'not assessable by this statistic' instead of fabricating a null result.
            metrics['response_zscore'] = float('nan')

    # Latency
    if latencies:
        metrics['latency'] = float(np.median(latencies))

    return metrics


def classify_response_significance(
    metrics: Dict[str, float],
    zscore_threshold: float = 1.96,
    min_spike_count: int = 5,
    *,
    alpha: float = 0.05,
) -> Dict[str, Union[bool, float]]:
    """
    Classify a unit's response against its baseline from `compute_response_metrics` output.

    The p-value is the conditional binomial test of two Poisson counts, Przyborowski and
    Wilenski (1940), Biometrika 31(3/4):313-323, doi:10.2307/2332612. With ``K_r`` response
    and ``K_b`` baseline spikes summed over trials, ``N = K_r + K_b``, and ``d_r``, ``d_b``
    the window durations summed over trials, equal rates give
    ``K_r ~ Binomial(N, d_r / (d_r + d_b))``; the p-value is
    ``scipy.stats.binomtest(K_r, N, d_r / (d_r + d_b)).pvalue``, two-sided, and 1.0 when
    ``N = 0``. Conditioning on the counts makes it exact for any pair of window lengths and
    keeps it valid when the rate varies from trial to trial. It assumes Poisson firing
    within a trial; bursting or refractoriness inside a window breaks that assumption.
    Bursting makes the p-value too small, because the test counts each spike of a burst as
    an independent event. With no effect, 5 Hz firing in bursts of four spikes over 200
    trials and the default windows puts about 30% of units below p = 0.05 when the spikes
    of a burst are 4 ms apart, and about 18% when they are 50 ms apart. The p-value falls
    as trials accumulate at a fixed effect.

    ``response_zscore`` is the effect size: a response is significant when
    ``|response_zscore| >= zscore_threshold`` and ``p < alpha``. Among significant
    responses, ``|z| > 3`` is 'high' and the rest 'medium'.

    Args:
        metrics: Dict from compute_response_metrics(), carrying the per-trial
            `baseline_counts` and `response_counts` and the window lengths
            `baseline_duration_s` and `response_duration_s`.
        zscore_threshold: Effect-size cutoff on ``|response_zscore|``.
        min_spike_count: Minimum spikes needed in response window.
        alpha: Significance level for the p-value, in (0, 1); ``p < alpha`` is strict.

    Returns:
        Dict with:
        - is_significant: bool (both the effect-size cutoff and ``p < alpha`` pass)
        - pvalue: the binomial p-value; 1.0 with no spikes in either window and under
          'low'. Under 'undefined' it is still the binomial p when only `response_zscore`
          is NaN, since the test needs no baseline variance, and NaN otherwise.
        - confidence: 'high', 'medium', 'none', 'low' (fewer than `min_spike_count`
          response spikes), or 'undefined' when `response_zscore` is NaN because the
          baseline had no across-trial variance, when a count is NaN, or when `metrics`
          lacks `response_zscore`, the per-trial counts or window lengths (a `UserWarning`
          says so).
          `is_significant` is False under 'undefined' whatever the p, because the
          effect-size cutoff cannot be evaluated.

    Raises:
        ValueError: `alpha` outside (0, 1); count arrays that are not 1-D, differ in
            shape, or hold an infinite, negative or non-integer value; a window length that is not
            positive and finite.

    Example:
        >>> sig = classify_response_significance(metrics)
        >>> if sig['is_significant']:
        ...     print(f"Strong response (p={sig['pvalue']:.4f})")
    """
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"classify_response_significance: alpha must be in (0, 1), got {alpha}")
    result = {
        'is_significant': False,
        'pvalue': 1.0,
        'confidence': 'none'
    }

    # Check minimum spike count
    if metrics.get('response_count', 0) < min_spike_count:
        result['confidence'] = 'low'
        return result

    needed = ('baseline_counts', 'response_counts', 'baseline_duration_s', 'response_duration_s')
    missing = [key for key in needed if key not in metrics]
    if missing:
        warnings.warn(
            f"classify_response_significance: metrics has no {missing}, so no test can run; "
            "pass the dict compute_response_metrics returns, which carries the per-trial "
            "counts. Classified 'undefined'.",
            UserWarning,
            stacklevel=2,
        )
        result['confidence'] = 'undefined'
        result['pvalue'] = float('nan')
        return result

    if 'response_zscore' not in metrics:
        warnings.warn(
            "classify_response_significance: metrics has no 'response_zscore', so the effect "
            "size cannot be evaluated; pass the dict compute_response_metrics returns. "
            "Classified 'undefined'.",
            UserWarning,
            stacklevel=2,
        )
        zscore = float('nan')
    else:
        zscore = abs(metrics['response_zscore'])

    response_counts = np.asarray(metrics['response_counts'], dtype=float)
    baseline_counts = np.asarray(metrics['baseline_counts'], dtype=float)
    for key, counts in (('response_counts', response_counts), ('baseline_counts', baseline_counts)):
        refuse_infinite(counts, "classify_response_significance", f"metrics['{key}']")
    if response_counts.ndim != 1 or baseline_counts.ndim != 1:
        raise ValueError(
            "classify_response_significance: 'response_counts' and 'baseline_counts' must be "
            f"1-D, one count per trial; got shapes {response_counts.shape} and "
            f"{baseline_counts.shape}"
        )
    if response_counts.shape != baseline_counts.shape:
        raise ValueError(
            "classify_response_significance: 'response_counts' and 'baseline_counts' differ "
            f"in shape ({response_counts.shape} and {baseline_counts.shape})"
        )
    if np.isnan(response_counts).any() or np.isnan(baseline_counts).any():
        result['confidence'] = 'undefined'
        result['pvalue'] = float('nan')
        return result
    for name, counts in (('response_counts', response_counts),
                         ('baseline_counts', baseline_counts)):
        if np.any(counts < 0) or np.any(counts != np.round(counts)):
            raise ValueError(
                f"classify_response_significance: '{name}' must hold non-negative integers"
            )
    d_r = float(metrics['response_duration_s'])
    d_b = float(metrics['baseline_duration_s'])
    if not (np.isfinite(d_r) and np.isfinite(d_b) and d_r > 0 and d_b > 0):
        raise ValueError(
            "classify_response_significance: window lengths must be positive and finite, got "
            f"response {d_r} and baseline {d_b}"
        )

    # Equal trial counts in both arrays, so the summed durations are n * d_r and n * d_b
    # and the expected response share is d_r / (d_r + d_b).
    k_r = int(response_counts.sum())
    n_total = k_r + int(baseline_counts.sum())
    if n_total > 0:
        result['pvalue'] = float(
            stats.binomtest(k_r, n_total, d_r / (d_r + d_b), alternative='two-sided').pvalue
        )

    # NaN means the baseline had no across-trial variance, so the effect-size gate cannot be
    # evaluated; say so rather than treating it as z = 0. The counts test does not need that
    # variance, so its p stands.
    if np.isnan(zscore):
        result['confidence'] = 'undefined'
        return result

    if zscore >= zscore_threshold and result['pvalue'] < alpha:
        result['is_significant'] = True
        result['confidence'] = 'high' if zscore > 3.0 else 'medium'

    return result


def phase_locking_index(
    unit_spike_times: np.ndarray,
    lfp_phase: np.ndarray,
    lfp_timestamps: np.ndarray,
    n_bins: int = 18
) -> Dict[str, Union[float, np.ndarray]]:
    """
    Compute circular phase distribution and Rayleigh non-uniformity test of spikes relative to LFP phase.

    Measures whether spikes cluster in specific phases of an oscillation (e.g. theta, alpha, beta).

    Warning:
        The heuristic histogram contrast returned in `peak_to_mean_contrast` (and its compatibility
        alias `pli`) exhibits severe sample-count bias (~1/sqrt(N) under noise). For inferential
        comparisons across units or conditions with differing spike counts, use
        `pairwise_phase_consistency` (PPC), which is an asymptotically unbiased estimator.

    Args:
        unit_spike_times: Spike times (seconds).
        lfp_phase: Phase values at each LFP timestamp (radians, -π to π).
        lfp_timestamps: Timestamps for LFP phase samples (seconds).
        n_bins: Number of phase bins for histogram (default: 18 = 20° bins).

    Returns:
        Dict with:
        - peak_to_mean_contrast: Heuristic histogram contrast (max - mean) / (max + mean) in [0, 1].
        - pli: Backwards-compatibility alias for `peak_to_mean_contrast` (subject to sample-count bias).
        - phase_hist: Spike counts per phase bin.
        - preferred_phase: Phase bin center with most spikes (radians).
        - rayleigh_z: Rayleigh z-statistic for circular non-uniformity.
        - rayleigh_pvalue: P-value for Rayleigh non-uniformity test.
        - n_spikes: Total number of spike times evaluated.

        With no spike inside the LFP window, ``n_spikes`` is 0, ``phase_hist`` is all zeros, and
        ``peak_to_mean_contrast``, ``pli``, ``preferred_phase``, ``rayleigh_z`` and
        ``rayleigh_pvalue`` are NaN.

    Raises:
        ValueError: ``lfp_timestamps`` that are non-finite (the message names the first) or
            not strictly increasing; or a non-finite LFP
            phase value at a spike's sample, or in the sample beside one that the
            interpolation reaches (the message names how many spike phases came out
            non-finite -- such a spike used to take a NaN phase, which made ``rayleigh_z``
            NaN and ``rayleigh_pvalue`` 1.0 without a warning).

    Example:
        >>> res = phase_locking_index(spikes, lfp_phase, lfp_times)
        >>> print(f"Preferred phase: {res['preferred_phase']:.3f} (Rayleigh p={res['rayleigh_pvalue']:.4f})")
        >>> # For unbiased across-unit comparison, use PPC:
        >>> ppc = pairwise_phase_consistency(spike_phases)

    References:
        Berens, P. (2009). CircStat: a MATLAB toolbox for circular statistics.
        J. Stat. Softw. doi:10.18637/jss.v031.i10 -- the Rayleigh test z = nR^2
        for circular non-uniformity, as circ_rtest computes it. The p-value,
        exp(-z)(1 + (2z - z^2)/4n), truncates after its first-order term, and at
        every n, the large-sample series of Fisher (1993, p. 70) that circ_rtest
        lists as outdated; circ_rtest itself uses the Zar approximation. The histogram contrast
        (peak_to_mean_contrast) is jnwb's own heuristic, not the paper's.
    """
    if isinstance(n_bins, bool) or not np.isfinite(n_bins) or n_bins < 1:
        raise ValueError(f"phase_locking_index: n_bins must be finite and >= 1, got {n_bins!r}.")
    # No spike, no phase: every value field stays NaN until a spike phase is computed.
    result = {
        'peak_to_mean_contrast': float('nan'),
        'pli': float('nan'),  # Legacy alias for peak_to_mean_contrast
        'phase_hist': np.zeros(n_bins),
        'preferred_phase': float('nan'),
        'rayleigh_z': float('nan'),
        'rayleigh_pvalue': float('nan'),
        'n_spikes': len(unit_spike_times)
    }

    lfp_timestamps = np.asarray(lfp_timestamps, dtype=float)
    if lfp_timestamps.ndim != 1 or lfp_timestamps.size == 0:
        raise ValueError("phase_locking_index: lfp_timestamps must be a non-empty 1-D array.")
    # A NaN step compares False to 0, so a NaN timestamp passed the ordering check below.
    refuse_nonfinite_times(lfp_timestamps, "phase_locking_index", "lfp_timestamps")
    lfp_phase = np.asarray(lfp_phase, dtype=float)
    if lfp_phase.ndim != 1 or lfp_phase.shape != lfp_timestamps.shape:
        raise ValueError(
            f"phase_locking_index: lfp_phase shape {lfp_phase.shape} must match "
            f"lfp_timestamps shape {lfp_timestamps.shape}."
        )
    steps = np.diff(lfp_timestamps)
    if np.any(steps <= 0):
        # Descending timestamps made the window t_lo > t_hi, so every spike was excluded and
        # the warning printed the reversed window.
        bad = int(np.argmax(steps <= 0))
        raise ValueError(
            "phase_locking_index: lfp_timestamps must be strictly increasing; sample "
            f"{bad + 1} ({lfp_timestamps[bad + 1]:g} s) does not come after sample {bad} "
            f"({lfp_timestamps[bad]:g} s)."
        )

    unit_spike_times = np.asarray(unit_spike_times, dtype=float)
    refuse_nonfinite_times(unit_spike_times, "phase_locking_index", "unit_spike_times")
    if len(unit_spike_times) == 0:
        return result

    # Interpolate the LFP phase at spike times through its unit vector.
    #
    # np.interp's `period` is the period of the x coordinates, not of fp, so
    # `period=2*np.pi` wrapped the spike times and the LFP timestamps modulo 6.2832
    # SECONDS. Any recording longer than that was folded onto itself and each spike took
    # the phase of an unrelated moment. A unit locked to phase 0 with 2 ms jitter over
    # 60 s, whose true resultant length is 0.995, reported pli 0.305; the same unit
    # reported 0.804 over its first 6 s, because the defect scales with duration.
    #
    # Interpolating cos and sin separately handles the +-pi wrap that `period` was
    # presumably meant to address, and leaves the time axis alone.
    # np.interp clamps, so every spike outside [t0, t1] received the identical endpoint
    # phase and the resultant length grew with the number of excluded spikes. Ten spikes
    # 500 s past the end of a 10 s recording reported rayleigh_z 10.0 -- exactly n, the
    # maximal resultant -- with p = 0.0; mixing five of them with five in-range spikes
    # gave p = 0.0234 where the five real spikes alone give p = 0.8335.
    t_lo, t_hi = float(lfp_timestamps[0]), float(lfp_timestamps[-1])
    in_range = (unit_spike_times >= t_lo) & (unit_spike_times <= t_hi)
    n_excluded = int((~in_range).sum())
    result['n_spikes_outside_lfp_window'] = n_excluded
    if n_excluded:
        warnings.warn(
            f"phase_locking_index: {n_excluded} of {unit_spike_times.size} spike(s) fall "
            f"outside the LFP window [{t_lo:g}, {t_hi:g}] s and are excluded. They used to "
            "be assigned the nearest endpoint phase, which inflates the resultant length.",
            RuntimeWarning,
            stacklevel=2,
        )
    unit_spike_times = unit_spike_times[in_range]
    result['n_spikes'] = int(unit_spike_times.size)
    if unit_spike_times.size == 0:
        return result

    if lfp_timestamps.size == 1:
        cos_phase = np.full(unit_spike_times.size, np.cos(lfp_phase[0]))
        sin_phase = np.full(unit_spike_times.size, np.sin(lfp_phase[0]))
    else:
        idx1 = np.clip(
            np.searchsorted(lfp_timestamps, unit_spike_times, side="right"),
            1,
            lfp_timestamps.size - 1,
        )
        idx0 = idx1 - 1
        alpha = (unit_spike_times - lfp_timestamps[idx0]) / (
            lfp_timestamps[idx1] - lfp_timestamps[idx0]
        )
        p0, p1 = lfp_phase[idx0], lfp_phase[idx1]
        c0, c1 = np.cos(p0), np.cos(p1)
        s0, s1 = np.sin(p0), np.sin(p1)
        at_end = unit_spike_times == lfp_timestamps[-1]
        cos_phase = np.where(at_end, np.cos(lfp_phase[-1]), c0 + alpha * (c1 - c0))
        sin_phase = np.where(at_end, np.sin(lfp_phase[-1]), s0 + alpha * (s1 - s0))
    spike_phases = np.arctan2(sin_phase, cos_phase)

    # A non-finite LFP phase at a spike's sample, or in the sample beside it that the
    # interpolation reaches, gave that spike a NaN phase: rayleigh_z NaN and
    # rayleigh_pvalue 1.0, a null result read off a broken input, with no warning.
    n_nonfinite_phase = int(np.count_nonzero(~np.isfinite(spike_phases)))
    if n_nonfinite_phase:
        raise ValueError(
            f"phase_locking_index: {n_nonfinite_phase} of {spike_phases.size} spike phase(s) "
            "are non-finite because lfp_phase holds a non-finite value at or beside "
            "those spikes' samples; drop or impute the non-finite lfp_phase samples first."
        )

    # Phase histogram
    phase_hist, bin_edges = np.histogram(spike_phases, bins=n_bins, range=(-np.pi, np.pi))
    result['phase_hist'] = phase_hist

    # Preferred phase
    preferred_bin = np.argmax(phase_hist)
    preferred_phase = bin_edges[preferred_bin] + (bin_edges[1] - bin_edges[0]) / 2
    result['preferred_phase'] = float(preferred_phase)

    # Heuristic peak-to-mean histogram contrast: (max - mean) / (max + mean)
    # WARNING: This quantity exhibits severe positive sample-size bias (~1/sqrt(N) under noise).
    # For population comparisons across units with differing spike counts, use pairwise_phase_consistency.
    uniform_expectation = np.mean(phase_hist)
    max_count = np.max(phase_hist)
    contrast = (max_count - uniform_expectation) / (max_count + uniform_expectation) if (max_count + uniform_expectation) > 0 else 0.0
    result['peak_to_mean_contrast'] = float(contrast)
    result['pli'] = float(contrast)  # Retained for backwards compatibility

    # Rayleigh test for non-uniformity
    if len(spike_phases) > 0:
        sin_sum = np.sum(np.sin(spike_phases))
        cos_sum = np.sum(np.cos(spike_phases))
        r = np.sqrt(sin_sum**2 + cos_sum**2) / len(spike_phases)
        z = len(spike_phases) * r**2

        result['rayleigh_z'] = float(z)
        # z == 0 is a measured zero resultant, whose p-value is exactly 1.
        result['rayleigh_pvalue'] = 1.0

        # P-value approximation for Rayleigh test: the large-n series truncated after its
        # first-order term, rayleigh_pvalue ≈ exp(-z) * (1 + (2*z - z^2) / (4*n)).
        if z > 0:
            pval = np.exp(-z) * (1 + (2*z - z**2) / (4*len(spike_phases)))
            # The series expansion goes negative for large z, and a negative p-value
            # passes every `p < alpha` test and corrupts any FDR machinery downstream.
            # `+ 0.0` normalizes the IEEE -0.0 that underflow produces here.
            result['rayleigh_pvalue'] = float(min(max(pval, 0.0), 1.0)) + 0.0

    return result


def pairwise_phase_consistency(
    phases: np.ndarray,
    axis: int = -1,
) -> Union[float, np.ndarray]:
    """Compute the Pairwise Phase Consistency (PPC) across angular samples (Vinck et al., 2010).

    PPC is an unbiased estimator of rhythmic phase synchronization. Unlike the mean resultant
    length or histogram-based phase-locking indices, PPC has an expected value that is
    statistically independent of the number of spikes or observations (N).

    Contract:
        - Accepts phases directly in radians [-pi, pi) or [0, 2*pi). Phase extraction from
          continuous signals is kept strictly separate.
        - Evaluates along `axis` (default: -1).
        - For N < 2 observations along the evaluated axis, PPC is non-identifiable and returns
          NaN (never 0.0).
        - Uses the exact O(N) resultant formulation:
          PPC = (|sum e^(i*theta)|^2 - N) / (N * (N - 1))
          which is mathematically identical to the O(N^2) double sum over all unique pairs.
        - Identical phases yield 1.0.
        - A NaN or infinite phase propagates to a NaN result instead of raising.
        - Rotation-invariant: PPC(theta + phi) == PPC(theta).
        - Under a circular uniform distribution null, E[PPC] == 0.

    Args:
        phases: Array containing phase angles in radians.
        axis: Axis along which to compute PPC (default: -1).

    Returns:
        PPC value (float for 1D input, or ndarray with `axis` reduced). Returns NaN where N < 2.

    References:
        Vinck, M., et al. (2010). The pairwise phase consistency: a bias-free measure of
        rhythmic neuronal synchronization. NeuroImage. doi:10.1016/j.neuroimage.2010.01.073
        -- the PPC, the mean cosine of the phase difference over all pairs of observations,
        computed through the resultant formula above.
    """
    arr = np.asarray(phases, dtype=float)
    n = arr.shape[axis] if arr.ndim > 0 else 0
    if n < 2:
        if arr.ndim <= 1:
            return float("nan")
        out_shape = list(arr.shape)
        out_shape.pop(axis)
        return np.full(out_shape, np.nan, dtype=float)

    cos_sum = np.sum(np.cos(arr), axis=axis)
    sin_sum = np.sum(np.sin(arr), axis=axis)
    result = (cos_sum**2 + sin_sum**2 - n) / (n * (n - 1))
    if np.ndim(result) == 0:
        return float(result)
    return result


def gaussian_smooth_rate(
    rate: np.ndarray,
    bin_ms: float,
    sigma_ms: float = 20.0,
    axis: int = -1,
    nan_policy: str = "propagate",
) -> np.ndarray:
    """Apply symmetrical, acausal Gaussian smoothing to a binned firing rate trace.

    Unlike causal exponential smoothing (`causal_exp_smooth`), symmetrical Gaussian smoothing
    does not introduce the systematic one-sided forward delay characteristic of causal filters.
    It is suited for instantaneous firing rate visualization, PSTH curve presentation, and
    population trajectory (PCA) state-space construction. Note: as an acausal filter, it smooths
    bidirectionally across temporal boundaries.

    Args:
        rate: Array of firing rates (or spike counts) of arbitrary dimension.
        bin_ms: Width of each time bin in milliseconds. Must be strictly positive.
        sigma_ms: Standard deviation of Gaussian smoothing kernel in milliseconds (default: 20.0).
            If sigma_ms <= 0, returns a copy of `rate` un-smoothed (under "omit", with its
            non-finite bins set to NaN).
        axis: Axis along which to smooth (default: -1, the time axis).
        nan_policy: How non-finite bins (NaN, +Inf, -Inf) are treated (default: "propagate").
            "propagate" smooths them as they are (the spread warning below applies);
            "omit" is normalized convolution, G*(x*m) / G*m, with m the finite mask and the
            same kernel and edge handling. Under "omit" the estimate near a gap is the weighted
            mean over the bins that exist, and a bin whose kernel weight on finite bins falls
            below 1e-12 of the kernel mass is NaN; "raise" raises ValueError naming `rate` when
            any value is non-finite.

    Non-finite input:
        A Gaussian kernel is a weighted sum, so one non-finite bin contaminates every bin the
        kernel reaches. This is the one consumer of six that accepts an epoch truncated by the
        end of the recording, and it used to neither refuse nor report the support it lost.
        Measured at ``bin_ms=10, sigma_ms=20``: an interior NaN bin widens 1 into 17, and the
        NaN a boundary policy actually produces sits at an *epoch edge*, where the kernel
        reaches one side only and the same call widens 1 into 9. Contamination is nine times
        the defect at the boundary and seventeen times it in the interior.

        The array is still returned -- refusing would break every caller who is knowingly
        smoothing a padded epoch -- but a ``RuntimeWarning`` now names how many bins went in
        non-finite and how many came out that way, so the loss is reported rather than
        silent. Mask or interpolate before calling if the spread is unacceptable, or pass
        ``nan_policy="omit"`` to mask the non-finite bins inside the smoother, or
        ``nan_policy="raise"`` to refuse them.

    Returns:
        Smoothed float64 array of the same shape as `rate`. The input is converted to float64
        first, so a float32 `rate` returns float64.

    Raises:
        ValueError: If `bin_ms` is not finite and positive, or `sigma_ms` is not finite, or
            `nan_policy` is not one of "propagate", "omit", "raise", or `nan_policy="raise"`
            meets a non-finite value in `rate`.

    References:
        Nawrot, M. P., Aertsen, A., & Rotter, S. (1999). Single-trial estimation
        of neuronal firing rates: from single-neuron spike trains to population
        activity. J. Neurosci. Methods. doi:10.1016/s0165-0270(99)00127-2 --
        single-trial rate estimation by kernel smoothing. This smooths an
        already-binned rate with a symmetric acausal Gaussian (scipy), not spike
        times, and reports rather than refuses the support non-finite bins lose.
    """
    if not (np.isfinite(bin_ms) and bin_ms > 0):
        raise ValueError(f"bin_ms must be finite and strictly positive; got {bin_ms}.")
    if not np.isfinite(sigma_ms):
        raise ValueError(f"gaussian_smooth_rate: sigma_ms must be finite; got {sigma_ms}.")
    if nan_policy not in ("propagate", "omit", "raise"):
        raise ValueError(
            "gaussian_smooth_rate: nan_policy must be 'propagate', 'omit' or 'raise'; "
            f"got {nan_policy!r}."
        )
    arr = np.asarray(rate, dtype=float)
    if nan_policy == "raise" and not np.all(np.isfinite(arr)):
        n_bad = int(np.count_nonzero(~np.isfinite(arr)))
        raise ValueError(
            f"gaussian_smooth_rate: rate has {n_bad} non-finite value(s) of {arr.size}; "
            "nan_policy='raise' refuses them. Mask them, or pass nan_policy='omit'."
        )
    if sigma_ms <= 0:
        return np.where(np.isfinite(arr), arr, np.nan) if nan_policy == "omit" else arr.copy()

    from scipy.ndimage import gaussian_filter1d
    sigma_bins = sigma_ms / bin_ms
    if nan_policy == "omit":
        # Normalized convolution: the kernel is normalized to mass 1 by gaussian_filter1d, so
        # the 1e-12 threshold is relative to the kernel mass.
        finite = np.isfinite(arr)
        kernel_args = dict(sigma=sigma_bins, axis=axis, mode="reflect")
        num = gaussian_filter1d(np.where(finite, arr, 0.0), **kernel_args)
        den = gaussian_filter1d(finite.astype(float), **kernel_args)
        ok = den >= 1e-12
        return np.where(ok, num / np.where(ok, den, 1.0), np.nan)
    out = gaussian_filter1d(arr, sigma=sigma_bins, axis=axis, mode="reflect")

    # Measured on the output rather than predicted from sigma: the kernel's reach is truncated
    # at an array edge, so a boundary NaN spreads less far than an interior one and a computed
    # radius would overstate the loss at exactly the position where the loss actually occurs.
    n_bad_in = int(np.count_nonzero(~np.isfinite(arr)))
    if n_bad_in:
        n_bad_out = int(np.count_nonzero(~np.isfinite(out)))
        warnings.warn(
            f"gaussian_smooth_rate: {n_bad_in} non-finite bin(s) of {arr.size} spread to "
            f"{n_bad_out} after smoothing at sigma_ms={sigma_ms} / bin_ms={bin_ms} "
            f"({sigma_bins:g} bins). A Gaussian kernel is a weighted sum, so every bin the "
            "kernel reaches is contaminated. Mask or interpolate the non-finite bins before "
            "smoothing if that spread is not intended.",
            RuntimeWarning,
            stacklevel=2,
        )
    return out


def _unit_trains(spike_times, name: str) -> List[np.ndarray]:
    """One 1-D float array of spike times (s) per unit; a bare train, as an array or a list
    of numbers, is refused as ambiguous."""
    if isinstance(spike_times, np.ndarray) and spike_times.dtype != object:
        single = True
    else:
        spike_times = list(spike_times)  # read a generator once, for the check and the trains
        single = any(np.ndim(u) == 0 for u in spike_times)
    if single:
        # A list of numbers would otherwise make every spike its own one-spike unit.
        raise ValueError(
            f"{name}: spike_times must be a sequence of per-unit 1-D arrays of spike times in "
            "seconds, got a single train; wrap one unit as [times]."
        )
    trains = [np.asarray(u, dtype=float).ravel() for u in spike_times]
    for i, u in enumerate(trains):
        if not np.all(np.isfinite(u)):
            raise ValueError(f"{name}: unit {i} has a non-finite spike time.")
    return trains


def _unit_counts(trains: List[np.ndarray], window_s, bin_ms: float) -> np.ndarray:
    """``(n_units, n_bins)`` counts in right-open bins, through `bin_spikes`'s whole-bin contract."""
    from .connectivity import bin_spikes
    if not np.isfinite(bin_ms) or bin_ms <= 0:
        raise ValueError(f"bin_ms must be positive and finite, got {bin_ms}.")
    if not trains:
        return np.zeros((0, 0))
    return bin_spikes(trains, window_s=window_s, bin_ms=bin_ms)


def fleiss_kappa(counts: np.ndarray) -> float:
    r"""Fleiss' kappa: chance-corrected agreement of many raters on nominal categories (Fleiss 1971).

    ``counts[i, j]`` is how many raters put item ``i`` in category ``j``; every row sums to the
    same number of raters ``m >= 2``. With :math:`p_j` the share of all ratings in category
    ``j``, :math:`P_i = (\sum_j n_{ij}^2 - m) / (m(m-1))`, :math:`\bar P` their mean and
    :math:`P_e = \sum_j p_j^2`, kappa is :math:`(\bar P - P_e) / (1 - P_e)`.

    For binary spike states the items are time bins and the raters are units. From a boolean
    ``active`` array of shape ``(n_units, n_bins)``::

        k = active.sum(axis=0)
        counts = np.column_stack([active.shape[0] - k, k])

    Args:
        counts: ``(n_items, n_categories)`` array of non-negative integer rater counts.

    Returns:
        Kappa as a float: 1 for perfect agreement, 0 at chance, negative below chance.

    Raises:
        ValueError: If `counts` is not 2-D with at least one item and two categories, holds a
            negative, fractional or non-finite count, has rows with different sums or fewer than
            two raters per item, or is constant -- every rating in one category, where
            :math:`P_e = 1` and kappa is 0/0. A constant table is refused, never returned as 0.

    References:
        Fleiss, J. L. (1971). Measuring nominal scale agreement among many raters.
        Psychological Bulletin 76(5), 378-382. doi:10.1037/h0031619
    """
    arr = np.asarray(counts, dtype=float)
    if arr.ndim != 2 or arr.shape[0] < 1 or arr.shape[1] < 2:
        raise ValueError(
            f"fleiss_kappa: counts must be 2-D (n_items, n_categories) with at least one item "
            f"and two categories, got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)) or np.any(arr < 0) or np.any(arr != np.round(arr)):
        raise ValueError("fleiss_kappa: counts must be non-negative integers.")
    m = arr.sum(axis=1)
    if np.any(m != m[0]):
        raise ValueError(
            f"fleiss_kappa: every item needs the same number of raters; row sums run from "
            f"{m.min():g} to {m.max():g}."
        )
    m = m[0]
    if m < 2:
        raise ValueError(f"fleiss_kappa: agreement needs at least two raters per item, got {m:g}.")
    p_j = arr.sum(axis=0) / (arr.shape[0] * m)
    p_e = float(np.sum(p_j ** 2))
    if p_e >= 1.0:
        raise ValueError(
            "fleiss_kappa: every rating falls in one category, so chance agreement is 1 and "
            "kappa is 0/0 (undefined)."
        )
    p_i = (np.sum(arr ** 2, axis=1) - m) / (m * (m - 1))
    return float((p_i.mean() - p_e) / (1.0 - p_e))


def spike_count_correlation(
    spike_times,
    *_positional,
    window_s: Tuple[float, float] = _REQUIRED,
    bin_ms: float,
) -> Dict[str, Any]:
    """Mean pairwise Pearson correlation of binned spike counts (Cohen and Kohn 2011).

    Each unit's spikes are counted in right-open bins of `bin_ms` over `window_s` (the
    `bin_spikes` contract), and the Pearson r of every pair of units' count series is averaged.
    The bin width sets the timescale the correlation measures, so it has no default.

    The samples are time bins within one window, not repeated trials, so a rate change shared
    by two units (signal correlation) raises r as much as shared trial-to-trial variability.
    This is not the trial-based noise correlation :math:`r_{sc}` of Cohen and Kohn (2011);
    for that, correlate per-trial counts, or subtract the trial-averaged rate from each bin first.

    A unit whose counts do not vary has no defined r with any partner. It is excluded and
    reported, never scored as r = 0, which would pull the mean toward zero.

    Args:
        spike_times: Sequence of per-unit 1-D arrays of spike times in seconds.
        window_s: ``(start, end)`` in seconds; the span must be at least 3 whole bins.
        bin_ms: Bin width in milliseconds; required.

    Returns:
        Dict with ``mean_r`` (NaN with fewer than two usable units), ``r`` (the
        ``(n_units, n_units)`` correlation matrix, NaN in excluded units' rows and columns and
        on the diagonal), ``n_pairs``, ``n_units``, ``n_bins``, ``excluded_units`` (indices of
        zero-variance units) and ``n_excluded``.

    Raises:
        TypeError: If `window_s` is omitted, passed both positionally and by keyword, or given
            more than one positional value.
        ValueError: If `spike_times` is a bare array, a spike time is non-finite, `bin_ms` is not
            positive and finite, or the window is not whole bins or is fewer than 3 bins.
        OverflowError: If binned spike counts overflow the underlying integer dtype.

    References:
        Cohen, M. R., and Kohn, A. (2011). Measuring and interpreting neuronal correlations.
        Nature Neuroscience 14(7), 811-819. doi:10.1038/nn.2842
    """
    window_s = _window_from_positional("spike_count_correlation", "window_s", window_s, _positional)
    trains = _unit_trains(spike_times, "spike_count_correlation")
    counts = _unit_counts(trains, window_s, bin_ms)
    n_window_bins = whole_bin_count(window_s, float(bin_ms) / 1000.0, "spike_count_correlation",
                                    "window_s", unit="s")
    if n_window_bins < 3:
        # INTENTIONAL BREAK (0.2.10): 2 bins returned a mean of correlations that are all +1
        # or -1, since a Pearson r of two points is +-1 whatever the units do.
        raise ValueError(
            f"spike_count_correlation: window_s {tuple(window_s)} at bin_ms={bin_ms:g} gives "
            f"{n_window_bins} bins; a Pearson r needs at least 3, because with 2 every r is "
            "+1 or -1."
        )
    n_units = len(trains)
    n_bins = counts.shape[1] if n_units else 0
    excluded = [i for i in range(n_units) if np.all(counts[i] == counts[i, 0])] if n_bins else list(range(n_units))
    keep = [i for i in range(n_units) if i not in excluded]
    r = np.full((n_units, n_units), np.nan)
    if len(keep) >= 2:
        sub = np.corrcoef(counts[keep])
        r[np.ix_(keep, keep)] = sub
    np.fill_diagonal(r, np.nan)
    iu = np.triu_indices(len(keep), k=1)
    pair_r = r[np.ix_(keep, keep)][iu] if len(keep) >= 2 else np.array([])
    return {
        "mean_r": float(pair_r.mean()) if pair_r.size else float("nan"),
        "r": r,
        "n_pairs": int(pair_r.size),
        "n_units": n_units,
        "n_bins": int(n_bins),
        "excluded_units": np.asarray(excluded, dtype=int),
        "n_excluded": len(excluded),
    }


def noise_correlation(
    counts,
    condition_id,
    *,
    min_trials: int,
) -> Dict[str, Any]:
    """Trial-based noise correlation: Pearson r of within-condition residual counts (Cohen and Kohn 2011).

    `counts` holds one row per unit and one column per trial, binned by the caller, so the
    counting window is the caller's choice. For each unit and condition, the counts are
    z-scored across that condition's trials: the condition mean is subtracted and the sample SD
    (ddof=1) divided out. The residuals are pooled over conditions, and the Pearson r of each
    pair of units is taken across the pooled trials. Subtracting each condition's mean removes
    the rate change that two units share from one condition to another, so that signal
    correlation does not enter r. A rate drift shared within one condition still enters r.

    The function draws nothing, so it takes no `rng`.

    Pitfall: at a fixed underlying correlation, r rises with the firing rate and with the
    counting window (de la Rocha et al. 2007). Report each pair's geometric-mean count beside
    r, as `geometric_mean_count` does; divide it by the window length for a rate. No
    correction is applied here.

    Args:
        counts: ``(n_units, n_trials)`` spike counts per trial window, int or float.
        condition_id: ``(n_trials,)`` condition label of each trial.
        min_trials: Fewest trials a condition may hold; required, no default.

    Returns:
        Dict with ``mean_r`` (NaN with fewer than two usable units), ``r`` (the
        ``(n_units, n_units)`` correlation matrix, NaN in excluded units' rows and columns and on
        the diagonal), ``n_pairs``, ``n_units``, ``n_trials``, ``excluded_units`` (indices of
        units with zero SD in some condition), ``n_excluded``, ``n_trials_per_condition`` (the
        trial count of each condition, aligned with ``conditions``), ``conditions`` (every label,
        in sorted order), and ``geometric_mean_count`` (the ``(n_units, n_units)`` matrix of
        sqrt(mean count of unit i * mean count of unit j) over all trials, in counts per trial
        window, NaN wherever ``r`` is NaN).

    Raises:
        ValueError: If `counts` is not 2-D or holds no trials, `condition_id` does not give one
            label per trial, `min_trials` is not a positive integer, a count is NaN or infinite
            (the unit is named), a condition has fewer than `min_trials` trials (the condition
            and its count are named), a condition has fewer than two trials, or fewer than three
            trials are pooled over the kept conditions.

    References:
        Cohen, M. R., and Kohn, A. (2011). Measuring and interpreting neuronal correlations.
        Nature Neuroscience 14(7), 811-819. doi:10.1038/nn.2842
        de la Rocha, J., Doiron, B., Shea-Brown, E., Josić, K., and Reyes, A. (2007).
        Correlation between neural spike trains increases with firing rate. Nature 448(7155), 802-806.
        doi:10.1038/nature06028
    """
    arr = np.asarray(counts, dtype=float)
    if arr.ndim != 2:
        raise ValueError(
            f"noise_correlation: counts must be 2-D (n_units, n_trials), got shape {arr.shape}."
        )
    n_units, n_trials = arr.shape
    if n_trials == 0:
        raise ValueError("noise_correlation: counts holds no trials.")
    labels = np.asarray(condition_id)
    if labels.ndim != 1 or labels.shape[0] != n_trials:
        raise ValueError(
            f"noise_correlation: condition_id must give one label per trial; counts has "
            f"{n_trials} trials, condition_id has shape {labels.shape}."
        )
    if labels.dtype.kind in "fc" and not np.all(np.isfinite(labels)):
        raise ValueError("noise_correlation: condition_id must not contain NaN or Inf.")
    if labels.dtype == object and any(
        v is None or (isinstance(v, (float, np.floating)) and not np.isfinite(v))
        for v in labels
    ):
        raise ValueError("noise_correlation: condition_id must not contain missing values.")
    nonfinite = np.flatnonzero(~np.all(np.isfinite(arr), axis=1))
    if nonfinite.size:
        raise ValueError(
            f"noise_correlation: unit {int(nonfinite[0])} has a non-finite count (NaN or inf)."
        )
    if isinstance(min_trials, bool) or not isinstance(min_trials, (int, np.integer)) or min_trials < 1:
        raise ValueError(
            f"noise_correlation: min_trials must be a positive integer, got {min_trials!r}."
        )
    conditions = np.unique(labels)
    n_per = np.array([int(np.sum(labels == c)) for c in conditions], dtype=int)
    for c, n in zip(conditions, n_per):
        if n < min_trials:
            raise ValueError(
                f"noise_correlation: condition {c} has {n} trials, fewer than min_trials="
                f"{min_trials}."
            )
        if n < 2:
            raise ValueError(
                f"noise_correlation: condition {c} has {n} trial; a within-condition SD "
                "needs at least 2."
            )
    if n_trials < 3:
        # As in spike_count_correlation: with 2 points every Pearson r is +1 or -1.
        raise ValueError(
            f"noise_correlation: {n_trials} pooled trials over the kept conditions; a Pearson r "
            "needs at least 3, because with 2 every r is +1 or -1."
        )
    z = np.empty_like(arr)
    constant = np.zeros(n_units, dtype=bool)
    for c in conditions:
        idx = np.flatnonzero(labels == c)
        block = arr[:, idx]
        const_c = np.all(block == block[:, :1], axis=1)
        constant |= const_c
        # A constant unit is excluded below; its SD is set to 1 here only to avoid 0/0.
        sd = np.where(const_c, 1.0, block.std(axis=1, ddof=1))
        z[:, idx] = (block - block.mean(axis=1, keepdims=True)) / sd[:, None]
    excluded = np.flatnonzero(constant)
    keep = np.flatnonzero(~constant)
    r = np.full((n_units, n_units), np.nan)
    if keep.size >= 2:
        r[np.ix_(keep, keep)] = np.corrcoef(z[keep])
    np.fill_diagonal(r, np.nan)
    iu = np.triu_indices(keep.size, k=1)
    pair_r = r[np.ix_(keep, keep)][iu] if keep.size >= 2 else np.array([])
    mean_count = arr.mean(axis=1)
    geometric_mean_count = np.sqrt(np.outer(mean_count, mean_count))
    geometric_mean_count[np.isnan(r)] = np.nan
    return {
        "mean_r": float(pair_r.mean()) if pair_r.size else float("nan"),
        "r": r,
        "n_pairs": int(pair_r.size),
        "n_units": n_units,
        "n_trials": int(n_trials),
        "excluded_units": np.asarray(excluded, dtype=int),
        "n_excluded": int(excluded.size),
        "n_trials_per_condition": n_per,
        "conditions": conditions,
        "geometric_mean_count": geometric_mean_count,
    }


def _count_fano(counts) -> np.ndarray:
    """Fano factor of each row of a count array ``(n_rows, n_counts)``: the unbiased
    (ddof=1) variance over the mean, NaN where the mean is 0. The one Fano rule of the
    library; `fano_factor` and `UnitAnalyzer.quality_metrics` call it."""
    counts = np.asarray(counts, dtype=float)
    mean = counts.mean(axis=1)
    out = np.full(counts.shape[0], np.nan)
    ok = mean > 0
    out[ok] = counts[ok].var(axis=1, ddof=1) / mean[ok]
    return out


def fano_factor(
    spike_times,
    onsets_s,
    *_positional,
    window_s: Tuple[float, float] = _REQUIRED,
    summary: str,
) -> Dict[str, Any]:
    """Fano factor per unit across trials, summarised over units (Churchland et al. 2010).

    For each unit, the spikes whose time minus the onset lies in ``[window_s[0], window_s[1])``
    are counted on every trial, as in `bin_spikes`, and the count's across-trial variance
    (ddof=1, the unbiased estimate, so a Poisson unit has expectation 1) is divided by its mean. `summary` chooses
    the mean or the median over units and has no default.

    A unit with a zero mean count has no defined Fano factor. It is excluded and reported, never
    returned as 0 or 1.

    Args:
        spike_times: Sequence of per-unit 1-D arrays of spike times in seconds.
        onsets_s: 1-D array of trial onsets in seconds; at least two trials.
        window_s: ``(start, end)`` in seconds relative to each onset, start before end.
        summary: ``'mean'`` or ``'median'`` over the usable units; required.

    Returns:
        Dict with ``fano`` (the summary; NaN when no unit is usable), ``per_unit`` (NaN for
        excluded units), ``counts`` (``(n_units, n_trials)``), ``n_units``, ``n_trials``,
        ``excluded_units`` and ``n_excluded``.

    Raises:
        TypeError: If `window_s` is omitted, passed both positionally and by keyword, or given
            more than one positional value.
        ValueError: If `spike_times` is a bare array, a time is non-finite, there are fewer than
            two onsets, the window's start is not before its end, or `summary` is not
            ``'mean'`` or ``'median'``.

    References:
        Churchland, M. M., et al. (2010). Stimulus onset quenches neural variability: a
        widespread cortical phenomenon. Nature Neuroscience 13(3), 369-378.
        doi:10.1038/nn.2501
    """
    window_s = _window_from_positional("fano_factor", "window_s", window_s, _positional)
    if summary not in ("mean", "median"):
        raise ValueError(f"fano_factor: summary must be 'mean' or 'median', got {summary!r}.")
    trains = _unit_trains(spike_times, "fano_factor")
    onsets = np.asarray(onsets_s, dtype=float).ravel()
    if onsets.size < 2 or not np.all(np.isfinite(onsets)):
        raise ValueError(
            f"fano_factor: needs at least two trial onsets, all finite, for a variance; got "
            f"{onsets.size}, {int(np.sum(~np.isfinite(onsets)))} non-finite."
        )
    w0, w1 = (float(v) for v in window_s)
    if not (np.isfinite(w0) and np.isfinite(w1) and w0 < w1):
        raise ValueError(f"fano_factor: window_s start must be before its end, got {window_s}.")
    counts = np.zeros((len(trains), onsets.size))
    for i, u in enumerate(trains):
        lo, hi = onset_window(np.sort(u), onsets, w0, w1)
        counts[i] = hi - lo
    mean = counts.mean(axis=1) if trains else np.zeros(0)
    excluded = np.flatnonzero(mean == 0)
    per_unit = _count_fano(counts)
    usable = per_unit[mean > 0]
    agg = np.mean if summary == "mean" else np.median
    return {
        "fano": float(agg(usable)) if usable.size else float("nan"),
        "per_unit": per_unit,
        "counts": counts,
        "n_units": len(trains),
        "n_trials": int(onsets.size),
        "excluded_units": excluded,
        "n_excluded": int(excluded.size),
    }


#: Relative tolerance of the burst threshold and duration comparisons in
#: :func:`network_burst_index`; a numerical guard, no external source.
_BURST_RTOL = 1e-9


def network_burst_index(
    spike_times,
    *_positional,
    window_s: Tuple[float, float] = _REQUIRED,
    bin_ms: float,
    threshold_hz: float,
    min_duration_ms: float,
) -> Dict[str, Any]:
    """Fraction of spikes inside network bursts found from the population rate (Wagenaar et al. 2006).

    All units' spikes are pooled and counted in right-open bins of `bin_ms` over `window_s`;
    the population rate of a bin is its count over the bin width (Hz, summed over units). A
    network burst is a maximal run of consecutive bins at or above `threshold_hz` lasting at
    least `min_duration_ms`. The index is the number of spikes in burst bins over all spikes in
    the window. Bin width, threshold and minimum duration each set what counts as a burst, so
    none has a default.

    Args:
        spike_times: Sequence of per-unit 1-D arrays of spike times in seconds.
        window_s: ``(start, end)`` in seconds; the span must be whole bins.
        bin_ms: Bin width in milliseconds; required.
        threshold_hz: Population-rate threshold in Hz, summed over units; required, positive.
        min_duration_ms: Shortest run that counts as a burst, in milliseconds; required,
            non-negative.

    Returns:
        Dict with ``burst_index`` (NaN when the window holds no spike), ``n_bursts``,
        ``bursts_s`` (``(n_bursts, 2)`` start and end times in seconds, right-open),
        ``n_spikes`` and ``n_spikes_in_bursts``.

    Raises:
        TypeError: If `window_s` is omitted, passed both positionally and by keyword, or given
            more than one positional value.
        ValueError: If `spike_times` is a bare array, a time is non-finite, `bin_ms` or
            `threshold_hz` is not positive and finite, `min_duration_ms` is negative or
            non-finite, or the window is not whole bins.
        OverflowError: If binned spike counts overflow the underlying integer dtype.

    References:
        Wagenaar, D. A., Pine, J., and Potter, S. M. (2006). An extremely rich repertoire of
        bursting patterns during the development of cortical cultures. BMC Neuroscience 7, 11.
        doi:10.1186/1471-2202-7-11
    """
    window_s = _window_from_positional("network_burst_index", "window_s", window_s, _positional)
    if not np.isfinite(threshold_hz) or threshold_hz <= 0:
        raise ValueError(f"network_burst_index: threshold_hz must be positive and finite, got {threshold_hz}.")
    if not np.isfinite(min_duration_ms) or min_duration_ms < 0:
        raise ValueError(
            f"network_burst_index: min_duration_ms must be non-negative and finite, got {min_duration_ms}."
        )
    trains = _unit_trains(spike_times, "network_burst_index")
    pooled = np.concatenate(trains) if trains else np.zeros(0)
    counts = _unit_counts([pooled], window_s, bin_ms)[0]
    # Compared in counts and bins, with a relative tolerance: 7 spikes in a 70 ms bin is
    # 99.99999999999999 Hz in floating point, and "at or above 100 Hz" must include it.
    tol = 1.0 - _BURST_RTOL
    above = np.concatenate([[False], counts >= threshold_hz * bin_ms / 1000.0 * tol, [False]])
    edges = np.flatnonzero(np.diff(above.astype(int)))
    starts, stops = edges[0::2], edges[1::2]
    keep = (stops - starts) >= min_duration_ms / bin_ms * tol
    starts, stops = starts[keep], stops[keep]
    in_burst = int(sum(counts[a:b].sum() for a, b in zip(starts, stops)))
    total = int(counts.sum())
    t0 = float(window_s[0])
    step = bin_ms / 1000.0
    return {
        "burst_index": in_burst / total if total else float("nan"),
        "n_bursts": int(starts.size),
        "bursts_s": np.column_stack([t0 + starts * step, t0 + stops * step]).reshape(-1, 2),
        "n_spikes": total,
        "n_spikes_in_bursts": in_burst,
    }


_HAS_NUMBA: bool | None = None
_NUMBA_WINDOW_FN: Any = None
_NUMBA_BIN_FN: Any = None
_NUMBA_SEARCH_FN: Any = None
_NUMBA_UNIFORM_FN: Any = None


def _search_rel_bound_impl(
    st: np.ndarray,
    lo_start: int,
    hi_end: int,
    onset: float,
    target: float,
    inclusive: bool,
) -> int:
    """IEEE-754 monotone lower-bound on ``st[k] - onset`` starting at ``lo_start`` with galloping."""
    lo = lo_start
    if lo >= hi_end:
        return hi_end
    rel = st[lo] - onset
    if not ((rel <= target) if inclusive else (rel < target)):
        return lo
    step = 1
    hi = lo + step
    while hi < hi_end:
        rel = st[hi] - onset
        if not ((rel <= target) if inclusive else (rel < target)):
            break
        lo = hi
        step <<= 1
        hi = lo + step
    if hi > hi_end:
        hi = hi_end
    lo += 1
    while lo < hi:
        mid = (lo + hi) >> 1
        rel = st[mid] - onset
        if (rel <= target) if inclusive else (rel < target):
            lo = mid + 1
        else:
            hi = mid
    return lo


def _window_counts_numba_impl(
    st: np.ndarray,
    indptr: np.ndarray,
    onsets: np.ndarray,
    start_s: float,
    stop_s: float,
    right_closed: bool,
) -> np.ndarray:
    """Module-level closure-free Numba windowing kernel for SpikeTrainsCSR.window_counts."""
    n_units = indptr.size - 1
    n_onsets = onsets.size
    out = np.empty((n_units, n_onsets), dtype=np.int64)
    for u_i in range(n_units):
        p0 = indptr[u_i]
        p1 = indptr[u_i + 1]
        if p1 <= p0:
            for j in range(n_onsets):
                out[u_i, j] = 0
            continue
        prev_onset = 0.0
        prev_lo = p0
        prev_hi = p0
        for j in range(n_onsets):
            onset = onsets[j]
            if j > 0 and onset >= prev_onset:
                lo_hint = prev_lo
                hi_hint = prev_hi
            else:
                lo_hint = p0
                hi_hint = p0
            lo = _NUMBA_SEARCH_FN(st, lo_hint, p1, onset, start_s, False)
            hi_start = lo if lo > hi_hint else hi_hint
            hi = _NUMBA_SEARCH_FN(st, hi_start, p1, onset, stop_s, right_closed)
            out[u_i, j] = hi - lo if hi > lo else 0
            prev_onset = onset
            prev_lo = lo
            prev_hi = hi
    return out


def _bin_counts_uniform_check(edges: np.ndarray, n_bins: int) -> bool:
    e0 = edges[0]
    e_last = edges[n_bins]
    if not (e_last > e0):
        return False
    w0 = edges[1] - e0
    tol = 1e-12 * (abs(w0) if abs(w0) > 1.0 else 1.0)
    for b in range(1, n_bins):
        if abs((edges[b + 1] - edges[b]) - w0) > tol:
            return False
    return True


def _bin_counts_numba_side(
    st: np.ndarray,
    indptr: np.ndarray,
    onsets: np.ndarray,
    start_s: float,
    stop_s: float,
    edges: np.ndarray,
    low_clip: float,
    high_clip: float,
    right: bool,
) -> np.ndarray:
    """Module-level closure-free Numba binning kernel for SpikeTrainsCSR.bin_counts."""
    n_units = indptr.size - 1
    n_onsets = onsets.size
    n_bins = edges.size - 1
    out = np.zeros((n_units, n_onsets, n_bins), dtype=np.int64)
    if n_bins <= 0:
        return out
    e0 = edges[0]
    e_last = edges[n_bins]
    uniform = _NUMBA_UNIFORM_FN(edges, n_bins)
    inv_w = n_bins / (e_last - e0) if uniform else 0.0
    for u_i in range(n_units):
        p0 = indptr[u_i]
        p1 = indptr[u_i + 1]
        if p1 <= p0:
            continue
        prev_onset = 0.0
        prev_lo = p0
        prev_hi = p0
        for j in range(n_onsets):
            onset = onsets[j]
            if j > 0 and onset >= prev_onset:
                lo_hint = prev_lo
                hi_hint = prev_hi
            else:
                lo_hint = p0
                hi_hint = p0
            lo = _NUMBA_SEARCH_FN(st, lo_hint, p1, onset, start_s, right)
            hi_start = lo if lo > hi_hint else hi_hint
            hi = _NUMBA_SEARCH_FN(st, hi_start, p1, onset, stop_s, right)
            prev_onset = onset
            prev_lo = lo
            prev_hi = hi
            for k in range(lo, hi):
                rel = st[k] - onset
                if rel < low_clip:
                    rel = low_clip
                elif rel > high_clip:
                    rel = high_clip
                if uniform:
                    bi = int((rel - e0) * inv_w)
                    if bi < 0:
                        bi = 0
                    elif bi >= n_bins:
                        bi = n_bins - 1
                    if right:
                        while bi > 0 and rel <= edges[bi]:
                            bi -= 1
                        while bi + 1 < n_bins and rel > edges[bi + 1]:
                            bi += 1
                    else:
                        while bi > 0 and rel < edges[bi]:
                            bi -= 1
                        while bi + 1 < n_bins and rel >= edges[bi + 1]:
                            bi += 1
                else:
                    e_lo, e_hi = 0, n_bins + 1
                    while e_lo < e_hi:
                        mid = (e_lo + e_hi) >> 1
                        if (edges[mid] < rel) if right else (edges[mid] <= rel):
                            e_lo = mid + 1
                        else:
                            e_hi = mid
                    bi = e_lo - 1
                    if not right and bi >= n_bins:
                        bi = n_bins - 1
                if 0 <= bi < n_bins:
                    out[u_i, j, bi] += 1
    return out


def _ensure_csr_numba() -> bool:
    """Lazily compile optional single-thread Numba CSR kernels with cache-hit safety.

    Uses module-level closure-free kernels and ``parallel=False`` so on-disk caching
    hits reliably across processes and Linux ``fork()`` pools stay safe.
    """
    global _HAS_NUMBA, _NUMBA_WINDOW_FN, _NUMBA_BIN_FN, _NUMBA_SEARCH_FN, _NUMBA_UNIFORM_FN
    if _HAS_NUMBA is not None:
        return _HAS_NUMBA
    try:
        from numba import njit
    except ImportError:  # pragma: no cover - optional dependency
        _HAS_NUMBA = False
        return False

    import os
    from pathlib import Path

    use_cache = os.access(Path(__file__).resolve().parent, os.W_OK)
    _NUMBA_SEARCH_FN = njit(parallel=False, cache=use_cache)(_search_rel_bound_impl)
    _NUMBA_UNIFORM_FN = njit(parallel=False, cache=use_cache)(_bin_counts_uniform_check)
    _NUMBA_WINDOW_FN = njit(parallel=False, cache=use_cache)(_window_counts_numba_impl)
    _NUMBA_BIN_FN = njit(parallel=False, cache=use_cache)(_bin_counts_numba_side)
    _HAS_NUMBA = True
    return True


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
        """Build a :class:`SpikeTrainsCSR` from a sequence of per-unit 1-D spike-time arrays.

        Raises:
            ValueError: If any spike time is non-finite.
        """
        sorted_parts: list[np.ndarray] = []
        indptr = [0]
        for tr in trains:
            arr = np.asarray(tr, dtype=np.float64).ravel()
            refuse_nonfinite_times(arr, "SpikeTrainsCSR.from_trains", "trains")
            sorted_parts.append(np.sort(arr))
            indptr.append(indptr[-1] + arr.size)
        st = np.concatenate(sorted_parts) if sorted_parts else np.empty(0, dtype=np.float64)
        uids = np.arange(len(sorted_parts), dtype=np.int64) if unit_ids is None else np.asarray(unit_ids)
        return cls(st, np.asarray(indptr, dtype=np.int64), uids)

    @classmethod
    def from_nwb(cls, path_or_nwb, unit_ids=None) -> "SpikeTrainsCSR":
        """Bulk-read ``units/spike_times`` from an NWB path or open ``NWBFile``.

        Raises:
            FileNotFoundError: If ``path_or_nwb`` does not exist.
            MissingRequiredNWBFieldError: If required NWB fields are missing.
            UnitNotFoundError: If any requested ``unit_ids`` is absent.
            TypeError: If ``path_or_nwb`` is not a path or ``NWBFile``.
            ValueError: If ``units`` timestamps or CSR indices are invalid.
        """
        from .nwb_inspect import UnitNotFoundError
        from .nwb_io import _with_nwb

        def _extract(nwbfile):
            units = nwbfile.units
            if units is None:
                if unit_ids is not None and len(unit_ids) > 0:
                    raise UnitNotFoundError("NWB file has no units table")
                return cls(np.empty(0, dtype=np.float64), np.zeros(1, dtype=np.int64), np.empty(0, dtype=np.int64))
            all_ids = np.asarray(units.id[:])
            if unit_ids is not None:
                id_to_row = {int(uid): i for i, uid in enumerate(all_ids)}
                missing = [int(uid) for uid in unit_ids if int(uid) not in id_to_row]
                if missing:
                    raise UnitNotFoundError(
                        f"SpikeTrainsCSR.from_nwb: unit_id(s) {missing} not found in units table."
                    )
                rows = [id_to_row[int(uid)] for uid in unit_ids]
                trains = [units["spike_times"][r] for r in rows]
                return cls.from_trains(trains, unit_ids=np.asarray(unit_ids))
            vec = units["spike_times"]
            raw_data = np.asarray(vec.target.data[:], dtype=np.float64)
            raw_idx = np.asarray(vec.data[:], dtype=np.int64)
            if (
                raw_idx.ndim != 1
                or raw_idx.size != all_ids.size
                or (raw_idx.size > 0 and (np.any(raw_idx < 0) or np.any(raw_idx > raw_data.size) or np.any(np.diff(raw_idx) < 0)))
            ):
                raise ValueError("SpikeTrainsCSR.from_nwb: corrupt units/spike_times_index ragged bounds.")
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
            ValueError: If ``onsets``, ``start_s``, or ``stop_s`` are invalid or non-finite.
        """
        if isinstance(start_s, bool) or isinstance(stop_s, bool):
            raise ValueError("SpikeTrainsCSR.window_counts: start_s and stop_s must be numeric, not bool.")
        s0 = float(start_s)
        s1 = float(stop_s)
        if not (np.isfinite(s0) and np.isfinite(s1)):
            raise ValueError("SpikeTrainsCSR.window_counts: start_s and stop_s must be finite (non-finite given).")
        if s0 >= s1:
            raise ValueError(f"SpikeTrainsCSR.window_counts: start_s ({s0}) must be < stop_s ({s1}).")
        onsets_arr = np.asarray(onsets, dtype=np.float64).ravel()
        refuse_nonfinite_times(onsets_arr, "SpikeTrainsCSR.window_counts", "onsets")
        dt = np.float64 if dtype is None else np.dtype(dtype)
        is_int = np.issubdtype(dt, np.integer)
        max_allowed = int(np.iinfo(dt).max) if is_int else None
        if self.n_units == 0 or onsets_arr.size == 0:
            return np.empty((self.n_units, onsets_arr.size), dtype=dt)
        if _ensure_csr_numba():
            c_i64 = _NUMBA_WINDOW_FN(
                self.spike_times,
                self.indptr,
                np.ascontiguousarray(onsets_arr, dtype=np.float64),
                s0,
                s1,
                bool(right_closed),
            )
            if is_int and c_i64.size and int(c_i64.max()) > max_allowed:
                raise OverflowError(
                    f"SpikeTrainsCSR.window_counts: max spike count {int(c_i64.max())} overflows "
                    f"dtype={dt.name} (max {max_allowed})."
                )
            return c_i64.astype(dt, copy=False)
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
        if self.n_units == 0 or onsets_arr.size == 0 or n_bins == 0:
            return np.zeros((self.n_units, onsets_arr.size, n_bins), dtype=dt)
        if _ensure_csr_numba():
            is_right = label == "right"
            low_clip = float(np.nextafter(edges[0], np.inf)) if is_right else float(edges[0])
            c_i64 = _NUMBA_BIN_FN(
                self.spike_times,
                self.indptr,
                np.ascontiguousarray(onsets_arr, dtype=np.float64),
                t0,
                t1,
                np.ascontiguousarray(edges, dtype=np.float64),
                low_clip,
                float(edges[-1]),
                is_right,
            )
            if is_int and c_i64.size and int(c_i64.max()) > max_allowed:
                raise OverflowError(
                    f"SpikeTrainsCSR.bin_counts: max spike count {int(c_i64.max())} overflows "
                    f"dtype={dt.name} (max {max_allowed})."
                )
            return c_i64.astype(dt, copy=False)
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


# ---------------------------------------------------------------------------
# Multivariate Poisson Hidden Markov Model (Baum-Welch + Viterbi)
# ---------------------------------------------------------------------------

from dataclasses import dataclass as _hmm_dataclass, field as _hmm_field  # noqa: E402
from ._dictlike import DictAccessMixin as _HMMDictAccessMixin  # noqa: E402
from ._rng import DEFAULT_SEED, RNGLike, recorded_rng  # noqa: E402
from ._units import _OMITTED, _check_signal_class  # noqa: E402


@_hmm_dataclass
class PoissonHMMResult(_HMMDictAccessMixin):
    """Result of :func:`poisson_hmm`.

    Attributes:
        rates_hz: Estimated firing rates (Hz) per hidden state and unit, shape
            ``(n_states, n_units)``, ordered by descending mean population
            firing rate.
        transition_matrix: Row-stochastic Markov state transition matrix, shape
            ``(n_states, n_states)``.
        initial_probs: Initial state distribution across trials, shape
            ``(n_states,)``.
        viterbi_states: Most probable (MAP) discrete state sequence per trial,
            shape ``(n_trials, n_bins)``.
        state_posteriors: Forward-backward marginal posterior state
            probabilities, shape ``(n_trials, n_bins, n_states)``.
        log_likelihood: Total log-likelihood of ``spike_counts`` under the best
            EM restart.
        log_likelihood_history: Per-iteration EM log-likelihood trace of the
            winning restart.
        aic: Akaike information criterion ``2 * n_params - 2 * log_likelihood``.
        bic: Bayesian information criterion
            ``n_params * log(n_trials * n_bins) - 2 * log_likelihood``.
        cv_log_likelihood: Sum of held-out test-trial log-likelihoods when
            ``n_folds >= 2``, else ``None``.
        converged: Whether EM reached relative/absolute tolerance ``tol``.
        n_iter: Number of EM iterations executed by the winning restart.
        n_params: Free parameter count ``(S - 1) + S * (S - 1) + S * U``.
        seed_entropy: Integer entropy reproducing restarts and CV folds via
            ``rng=``.
        n_trials: Number of trials in input.
        n_units: Number of neural units.
        n_bins: Number of time bins per trial.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Convergence and restart log-likelihood summary.
    """

    rates_hz: np.ndarray
    transition_matrix: np.ndarray
    initial_probs: np.ndarray
    viterbi_states: np.ndarray
    state_posteriors: np.ndarray
    log_likelihood: float
    log_likelihood_history: np.ndarray
    aic: float
    bic: float
    cv_log_likelihood: Optional[float]
    converged: bool
    n_iter: int
    n_params: int
    seed_entropy: int
    n_trials: int
    n_units: int
    n_bins: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rates_hz": self.rates_hz.tolist(),
            "transition_matrix": self.transition_matrix.tolist(),
            "initial_probs": self.initial_probs.tolist(),
            "viterbi_states": self.viterbi_states.tolist(),
            "state_posteriors": self.state_posteriors.tolist(),
            "log_likelihood": float(self.log_likelihood),
            "log_likelihood_history": self.log_likelihood_history.tolist(),
            "aic": float(self.aic),
            "bic": float(self.bic),
            "cv_log_likelihood": None if self.cv_log_likelihood is None else float(self.cv_log_likelihood),
            "converged": bool(self.converged),
            "n_iter": int(self.n_iter),
            "n_params": int(self.n_params),
            "seed_entropy": int(self.seed_entropy),
            "n_trials": int(self.n_trials),
            "n_units": int(self.n_units),
            "n_bins": int(self.n_bins),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _poisson_log_emissions(
    counts: np.ndarray,
    const_term: np.ndarray,
    mu: np.ndarray,
) -> np.ndarray:
    """Compute exact Poisson log emission probabilities (n_trials, n_bins, n_states)."""
    mu_safe = np.maximum(mu, 1e-12)
    log_mu = np.log(mu_safe)  # (S, U)
    sum_mu = np.sum(mu_safe, axis=1)  # (S,)
    # counts: (M, U, T) -> einsum("mut,su->mts")
    return np.einsum("mut,su->mts", counts, log_mu) - sum_mu[None, None, :] - const_term[:, :, None]


def _hmm_forward_backward_batch(
    log_b: np.ndarray,
    log_pi: np.ndarray,
    log_a: np.ndarray,
    *,
    need_xi: bool = True,
) -> Tuple[float, np.ndarray, np.ndarray]:
    """Vectorized exact log-space forward-backward pass across all trials (M, T, S)."""
    M, T, S = log_b.shape
    log_alpha = np.empty((M, T, S), dtype=np.float64)
    log_alpha[:, 0, :] = log_pi[None, :] + log_b[:, 0, :]
    for t in range(1, T):
        tmp = log_alpha[:, t - 1, :, None] + log_a[None, :, :]
        mx = np.max(tmp, axis=1)
        log_alpha[:, t, :] = mx + np.log(np.sum(np.exp(tmp - mx[:, None, :]), axis=1)) + log_b[:, t, :]

    mx_end = np.max(log_alpha[:, T - 1, :], axis=1)
    ll_trials = mx_end + np.log(np.sum(np.exp(log_alpha[:, T - 1, :] - mx_end[:, None]), axis=1))
    total_ll = float(np.sum(ll_trials))

    log_beta = np.zeros((M, T, S), dtype=np.float64)
    xi_sum = np.zeros((S, S), dtype=np.float64)
    for t in range(T - 2, -1, -1):
        b_plus_beta = log_b[:, t + 1, :] + log_beta[:, t + 1, :]
        tmp = log_a[None, :, :] + b_plus_beta[:, None, :]
        mx = np.max(tmp, axis=2)
        log_beta[:, t, :] = mx + np.log(np.sum(np.exp(tmp - mx[:, :, None]), axis=2))
        if need_xi:
            # Accumulate expected transitions in O(M * S^2) memory instead of O(M * T * S^2).
            log_xi_t = (
                log_alpha[:, t, :, None]
                + log_a[None, :, :]
                + b_plus_beta[:, None, :]
                - ll_trials[:, None, None]
            )
            xi_sum += np.sum(np.exp(log_xi_t), axis=0)

    gamma = np.exp(log_alpha + log_beta - ll_trials[:, None, None])
    gamma = gamma / np.maximum(gamma.sum(axis=2, keepdims=True), 1e-300)
    return total_ll, gamma, xi_sum


def _hmm_score_trials(
    counts: np.ndarray,
    const_term: np.ndarray,
    pi: np.ndarray,
    trans: np.ndarray,
    mu: np.ndarray,
) -> Tuple[float, np.ndarray]:
    """Evaluate total log-likelihood and posteriors on counts (M, U, T)."""
    log_b_all = _poisson_log_emissions(counts, const_term, mu)
    log_pi = np.log(np.maximum(pi, 1e-300))
    log_a = np.log(np.maximum(trans, 1e-300))
    total_ll, post, _ = _hmm_forward_backward_batch(log_b_all, log_pi, log_a, need_xi=False)
    return total_ll, post


def _hmm_viterbi_one(
    log_b: np.ndarray,
    log_pi: np.ndarray,
    log_a: np.ndarray,
) -> np.ndarray:
    T, S = log_b.shape
    dp = np.empty((T, S), dtype=np.float64)
    back = np.zeros((T, S), dtype=np.int64)
    dp[0] = log_pi + log_b[0]
    for t in range(1, T):
        scores = dp[t - 1, :, None] + log_a
        back[t] = np.argmax(scores, axis=0)
        dp[t] = scores[back[t], np.arange(S)] + log_b[t]
    path = np.empty(T, dtype=np.int64)
    path[T - 1] = int(np.argmax(dp[T - 1]))
    for t in range(T - 2, -1, -1):
        path[t] = back[t + 1, path[t + 1]]
    return path


def _fit_poisson_hmm_single_restart(
    counts: np.ndarray,
    const_term: np.ndarray,
    n_states: int,
    max_iter: int,
    tol: float,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float, List[float], bool]:
    M, U, T = counts.shape
    if n_states == 1:
        pi = np.array([1.0], dtype=np.float64)
        trans = np.array([[1.0]], dtype=np.float64)
        mu = np.maximum(np.mean(counts, axis=(0, 2))[None, :], 1e-12)
        ll, _ = _hmm_score_trials(counts, const_term, pi, trans, mu)
        return pi, trans, mu, ll, [ll], True

    # Initialize emissions from randomly sampled time-bin windows + jitter around mean rates.
    flat_bins = np.transpose(counts, (0, 2, 1)).reshape(M * T, U)
    base_mean = np.maximum(np.mean(flat_bins, axis=0), 1e-3)
    mu = np.empty((n_states, U), dtype=np.float64)
    for k in range(n_states):
        idx = gen.integers(0, M * T, size=min(8, M * T))
        sample_mu = np.mean(flat_bins[idx], axis=0)
        jitter = gen.uniform(0.7, 1.3, size=U)
        mu[k] = np.maximum(0.5 * sample_mu + 0.5 * base_mean * jitter, 1e-6)

    stay = float(gen.uniform(0.80, 0.96))
    trans = np.full((n_states, n_states), (1.0 - stay) / (n_states - 1), dtype=np.float64)
    np.fill_diagonal(trans, stay)
    pi = gen.dirichlet(np.ones(n_states, dtype=np.float64))

    history: List[float] = []
    converged = False
    prev_ll = -np.inf

    for _ in range(max_iter):
        log_b_all = _poisson_log_emissions(counts, const_term, mu)
        log_pi = np.log(np.maximum(pi, 1e-300))
        log_a = np.log(np.maximum(trans, 1e-300))

        total_ll, gamma, xi_acc = _hmm_forward_backward_batch(log_b_all, log_pi, log_a, need_xi=True)
        init_acc = np.sum(gamma[:, 0, :], axis=0)
        gamma_sum = np.sum(gamma, axis=(0, 1))
        rate_num = np.einsum("mts,mut->su", gamma, counts)

        history.append(total_ll)
        if len(history) >= 2 and abs(total_ll - prev_ll) <= tol * max(1.0, abs(prev_ll)):
            converged = True
            break
        prev_ll = total_ll

        # M-step with tiny numerical floor to prevent log(0) collapse.
        pi = np.maximum(init_acc / float(M), 1e-12)
        pi = pi / np.sum(pi)

        row_sums = xi_acc.sum(axis=1, keepdims=True)
        trans = np.where(row_sums > 1e-15, xi_acc / np.where(row_sums > 1e-15, row_sums, 1.0), 1.0 / n_states)
        trans = np.maximum(trans, 1e-12)
        trans = trans / trans.sum(axis=1, keepdims=True)

        denom_g = np.maximum(gamma_sum[:, None], 1e-15)
        mu = np.maximum(rate_num / denom_g, 1e-12)

    if not converged:
        # Score returned post-M-step parameters so restart selection and history[-1] match res.log_likelihood.
        final_ll, _ = _hmm_score_trials(counts, const_term, pi, trans, mu)
        history.append(final_ll)
    return pi, trans, mu, history[-1], history, converged


def _fit_poisson_hmm_multistart(
    counts: np.ndarray,
    const_term: np.ndarray,
    n_states: int,
    max_iter: int,
    tol: float,
    n_restarts: int,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float, List[float], bool, List[float]]:
    best = None
    restart_lls: List[float] = []
    n_runs = 1 if n_states == 1 else n_restarts
    for _ in range(n_runs):
        cand = _fit_poisson_hmm_single_restart(counts, const_term, n_states, max_iter, tol, gen)
        restart_lls.append(cand[3])
        if best is None or cand[3] > best[3]:
            best = cand
    assert best is not None
    return best[0], best[1], best[2], best[3], best[4], best[5], restart_lls


def poisson_hmm(
    spike_counts: np.ndarray,
    *,
    bin_s: float,
    n_states: int,
    max_iter: int = 100,
    tol: float = 1e-6,
    n_restarts: int = 5,
    n_folds: int = 0,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _OMITTED,
) -> PoissonHMMResult:
    """Fit a discrete-state multivariate Poisson Hidden Markov Model to binned spike counts.

    Estimates latent population state firing rates (Hz), Markov transition
    probabilities, marginal state posteriors, and exact Viterbi MAP state
    sequences via log-space Baum-Welch EM across multiple random restarts
    (Rabiner, 1989; Escola et al., 2011). Discovered states are sorted by
    descending mean population firing rate for deterministic indexing. Optional
    trial-level cross-validation (``n_folds >= 2``) scores held-out trial
    log-likelihood for principled state-count selection alongside AIC/BIC.

    Args:
        spike_counts: Non-negative finite spike-count array of shape
            ``(n_trials, n_units, n_bins)`` or 2-D ``(n_units, n_bins)``
            (treated as one trial).
        bin_s: Time-bin width in seconds (> 0) used to express ``rates_hz`` in
            spikes/s.
        n_states: Number of discrete hidden states (integer >= 1).
        max_iter: Maximum Baum-Welch EM iterations per restart (integer >= 1).
        tol: Relative log-likelihood convergence tolerance (>= 0).
        n_restarts: Number of random EM restarts (integer >= 1; 1 for
            ``n_states == 1``).
        n_folds: Optional number of trial-level cross-validation folds (``0``
            skips CV; integer >= 2 evaluates held-out trial log-likelihood).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES``).

    Returns:
        :class:`PoissonHMMResult` with ``rates_hz``, ``transition_matrix``,
        ``initial_probs``, ``viterbi_states``, ``state_posteriors``,
        ``log_likelihood``, ``aic``, ``bic``, optional ``cv_log_likelihood``,
        and ``seed_entropy``.

    Raises:
        ValueError: On boolean, negative, complex, or non-finite counts,
            invalid shapes, non-positive ``bin_s``, or invalid ``n_states``/
            ``max_iter``/``tol``/``n_restarts``/``n_folds``.
        TypeError: On invalid ``rng`` type (e.g. ``float`` or ``bool``).

    References:
        Rabiner, L. R. (1989). A tutorial on hidden Markov models and selected
        applications in speech recognition. *Proceedings of the IEEE*, 77(2),
        257-286. doi:10.1109/5.18626

        Escola, S., Fontanini, A., Katz, D., & Paninski, L. (2011). Hidden
        Markov models for the stimulus-response relationships of multistate
        neural systems. *Neural Computation*, 23(5), 1071-1132.
        doi:10.1162/NECO_a_00118
    """
    from scipy.special import gammaln

    func_name = "poisson_hmm"
    _check_signal_class(func_name, signal_class, 1)

    if isinstance(bin_s, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: bin_s must be a positive finite float (seconds); got {bin_s!r}.")
    try:
        bin_val = float(bin_s)
    except (TypeError, ValueError):
        raise ValueError(f"{func_name}: bin_s must be a positive finite float (seconds); got {bin_s!r}.") from None
    if not np.isfinite(bin_val) or bin_val <= 0.0:
        raise ValueError(f"{func_name}: bin_s must be finite and strictly positive (seconds); got {bin_s!r}.")

    raw = np.asarray(spike_counts)
    if raw.dtype == np.bool_ or np.iscomplexobj(raw):
        raise ValueError(
            f"{func_name}: spike_counts must be real-valued numeric counts (not bool/complex); "
            f"got dtype {raw.dtype}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim == 2:
        arr = arr[None, :, :]
    if arr.ndim != 3:
        raise ValueError(
            f"{func_name}: spike_counts must be 2-D (n_units, n_bins) or "
            f"3-D (n_trials, n_units, n_bins); got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(
            f"{func_name}: spike_counts contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s)."
        )
    if np.any(arr < 0.0):
        raise ValueError(f"{func_name}: spike_counts must be non-negative.")
    non_integer = bool(np.any(arr != np.floor(arr)))
    if non_integer:
        warnings.warn(
            f"{func_name}: spike_counts contains non-integer values; evaluating continuous "
            "gammaln(y + 1) yields an unnormalized quasi-Poisson score whose AIC/BIC are not "
            "exact discrete likelihood criteria.",
            UserWarning,
            stacklevel=2,
        )

    n_trials, n_units, n_bins = arr.shape
    if n_trials < 1 or n_units < 1 or n_bins < 2:
        raise ValueError(
            f"{func_name}: requires n_trials >= 1, n_units >= 1, n_bins >= 2; got shape {arr.shape}."
        )

    for pname, pval, lo in (
        ("n_states", n_states, 1),
        ("max_iter", max_iter, 1),
        ("n_restarts", n_restarts, 1),
    ):
        if isinstance(pval, (bool, np.bool_)) or not isinstance(pval, (int, np.integer)) or int(pval) < lo:
            raise ValueError(f"{func_name}: {pname} must be an integer >= {lo}; got {pval!r}.")
    s_int = int(n_states)
    max_iter_int = int(max_iter)
    n_restarts_int = int(n_restarts)

    if isinstance(tol, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: tol must be a finite float >= 0; got {tol!r}.")
    try:
        tol_val = float(tol)
    except (TypeError, ValueError):
        raise ValueError(f"{func_name}: tol must be a finite float >= 0; got {tol!r}.") from None
    if not np.isfinite(tol_val) or tol_val < 0.0:
        raise ValueError(f"{func_name}: tol must be finite and >= 0; got {tol!r}.")

    if isinstance(n_folds, (bool, np.bool_)) or not isinstance(n_folds, (int, np.integer)) or int(n_folds) < 0:
        raise ValueError(f"{func_name}: n_folds must be 0 or an integer >= 2; got {n_folds!r}.")
    n_folds_int = int(n_folds)
    if n_folds_int == 1 or n_folds_int > n_trials:
        raise ValueError(
            f"{func_name}: n_folds ({n_folds_int}) must be 0 or in [2, n_trials={n_trials}]."
        )

    gen, seed_entropy = recorded_rng(rng, func_name)

    # Precompute constant sum_u log(y_{m,u,t}!) once: (M, T)
    const_term = np.sum(gammaln(arr + 1.0), axis=1)

    pi, trans, mu, ll, history, converged, restart_lls = _fit_poisson_hmm_multistart(
        arr, const_term, s_int, max_iter_int, tol_val, n_restarts_int, gen
    )

    # Sort states canonically by descending mean population firing rate.
    order = np.argsort(-np.mean(mu, axis=1), kind="mergesort")
    pi = pi[order]
    trans = trans[np.ix_(order, order)]
    mu = mu[order]

    total_ll, posteriors = _hmm_score_trials(arr, const_term, pi, trans, mu)
    log_b_all = _poisson_log_emissions(arr, const_term, mu)
    log_pi = np.log(np.maximum(pi, 1e-300))
    log_a = np.log(np.maximum(trans, 1e-300))
    viterbi = np.empty((n_trials, n_bins), dtype=np.int64)
    for m in range(n_trials):
        viterbi[m] = _hmm_viterbi_one(log_b_all[m], log_pi, log_a)

    cv_ll: Optional[float] = None
    if n_folds_int >= 2:
        trial_perm = gen.permutation(n_trials)
        buckets = np.array_split(trial_perm, n_folds_int)
        cv_total = 0.0
        for k in range(n_folds_int):
            te = np.sort(buckets[k])
            tr = np.sort(np.concatenate([buckets[j] for j in range(n_folds_int) if j != k]))
            f_pi, f_tr, f_mu, _, _, _, _ = _fit_poisson_hmm_multistart(
                arr[tr], const_term[tr], s_int, max_iter_int, tol_val, n_restarts_int, gen
            )
            te_ll, _ = _hmm_score_trials(arr[te], const_term[te], f_pi, f_tr, f_mu)
            cv_total += te_ll
        cv_ll = float(cv_total)

    n_params = (s_int - 1) + s_int * (s_int - 1) + s_int * n_units
    n_obs_total = n_trials * n_bins
    aic = float(2.0 * n_params - 2.0 * total_ll)
    bic = float(n_params * np.log(float(n_obs_total)) - 2.0 * total_ll)

    diagnostics: Dict[str, Any] = {
        "restart_log_likelihoods": [float(v) for v in restart_lls],
        "state_ordering": "descending_mean_rate_hz",
        "non_integer_counts": non_integer,
    }
    params: Dict[str, Any] = {
        "bin_s": bin_val,
        "n_states": s_int,
        "max_iter": max_iter_int,
        "tol": tol_val,
        "n_restarts": n_restarts_int,
        "n_folds": n_folds_int,
        "scheme": "trial_kfold_cv" if n_folds_int >= 2 else "none",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return PoissonHMMResult(
        rates_hz=mu / bin_val,
        transition_matrix=trans,
        initial_probs=pi,
        viterbi_states=viterbi,
        state_posteriors=posteriors,
        log_likelihood=float(total_ll),
        log_likelihood_history=np.asarray(history, dtype=np.float64),
        aic=aic,
        bic=bic,
        cv_log_likelihood=cv_ll,
        converged=bool(converged),
        n_iter=min(len(history), max_iter_int) if s_int > 1 else 1,
        n_params=int(n_params),
        seed_entropy=int(seed_entropy),
        n_trials=n_trials,
        n_units=n_units,
        n_bins=n_bins,
        params=params,
        diagnostics=diagnostics,
    )


# ---------------------------------------------------------------------------
# Regularized Point-Process (Poisson) GLM with Nested Deviance Partitioning
# ---------------------------------------------------------------------------

from collections.abc import (  # noqa: E402
    Hashable as _GLM_Hashable,
    Mapping as _GLM_Mapping,
    Sequence as _GLM_Sequence,
)


@_hmm_dataclass
class PointProcessGLMResult(_HMMDictAccessMixin):
    """Result of :func:`point_process_glm`.

    Attributes:
        intercept: Log-rate intercept in ``log(Hz)`` on the original feature
            scale, so baseline rate at ``X = 0`` is ``exp(intercept)`` Hz.
        coefficients: Estimated covariate weights on the original feature
            scale, shape ``(n_features,)``.
        standardized_coefficients: Estimated weights on the standardized
            feature scale when ``standardize=True``, else equal to
            ``coefficients``, shape ``(n_features,)``.
        predicted_rate_hz: Full-data predicted firing rate (Hz) per
            observation, shape ``(n_obs,)``.
        train_deviance_explained: In-sample Poisson deviance explained
            :math:`D^2_{\\text{train}} = 1 - D(y, \\hat\\mu) / D(y, \\bar y)`
            (``NaN`` if null deviance is zero).
        cv_deviance_explained: Pooled out-of-fold cross-validated Poisson
            deviance explained :math:`D^2_{\\text{CV}}` when ``n_folds >= 2``,
            else ``None`` (``NaN`` if pooled out-of-fold null deviance is zero).
        cv_deviance_explained_sem: Across-fold SEM of per-fold
            :math:`D^2_k` when ``n_folds >= 2``, else ``None``.
        cv_bits_per_spike: Out-of-fold log-likelihood gain over the constant
            training-fold mean rate in bits per spike,
            :math:`(D_{\\text{null}} - D_{\\text{model}}) / (2 \\sum y \\ln 2)`,
            when ``n_folds >= 2``, else ``None``.
        fold_deviance_explained: Per-fold out-of-fold :math:`D^2_k`, shape
            ``(n_folds,)``, when ``n_folds >= 2``, else ``None``.
        best_ridge: Selected L2 regularization strength :math:`\\lambda \\ge 0`.
        group_unique_deviance: Drop-one unique deviance explained
            :math:`\\Delta D^2_g = D^2(\\text{full}) - D^2(\\text{full} \\setminus g)`
            per named group when ``feature_groups`` is provided, else ``None``.
        group_marginal_deviance: Marginal deviance explained
            :math:`D^2(g)` using only group ``g`` on identical folds when
            ``feature_groups`` is provided, else ``None``.
        log_likelihood: Exact discrete Poisson log-likelihood of ``y`` under
            the full-data fit (or continuous ``gammaln(y + 1)`` quasi-Poisson
            score when ``y`` contains non-integer values).
        null_log_likelihood: Exact discrete Poisson log-likelihood of the
            constant-rate intercept-only null model (quasi-Poisson when ``y``
            is non-integer).
        aic: Nominal Akaike information criterion
            ``2 * (1 + n_features) - 2 * log_likelihood``.
        bic: Nominal Bayesian information criterion
            ``(1 + n_features) * log(n_obs) - 2 * log_likelihood``.
        converged: Whether the full-data IRLS/Newton solver reached ``tol``.
        n_iter: Number of Newton iterations executed by the full-data fit.
        seed_entropy: Integer entropy reproducing CV splits via ``rng=``.
        n_obs: Number of observations.
        n_features: Number of covariate columns in ``X``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Effective degrees of freedom, fold ridge selections,
            and solver diagnostics.
    """

    intercept: float
    coefficients: np.ndarray
    standardized_coefficients: np.ndarray
    predicted_rate_hz: np.ndarray
    train_deviance_explained: float
    cv_deviance_explained: Optional[float]
    cv_deviance_explained_sem: Optional[float]
    cv_bits_per_spike: Optional[float]
    fold_deviance_explained: Optional[np.ndarray]
    best_ridge: float
    group_unique_deviance: Optional[Dict[str, float]]
    group_marginal_deviance: Optional[Dict[str, float]]
    log_likelihood: float
    null_log_likelihood: float
    aic: float
    bic: float
    converged: bool
    n_iter: int
    seed_entropy: int
    n_obs: int
    n_features: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "intercept": float(self.intercept),
            "coefficients": self.coefficients.tolist(),
            "standardized_coefficients": self.standardized_coefficients.tolist(),
            "predicted_rate_hz": self.predicted_rate_hz.tolist(),
            "train_deviance_explained": float(self.train_deviance_explained),
            "cv_deviance_explained": (
                None if self.cv_deviance_explained is None else float(self.cv_deviance_explained)
            ),
            "cv_deviance_explained_sem": (
                None
                if self.cv_deviance_explained_sem is None
                else float(self.cv_deviance_explained_sem)
            ),
            "cv_bits_per_spike": (
                None if self.cv_bits_per_spike is None else float(self.cv_bits_per_spike)
            ),
            "fold_deviance_explained": (
                None
                if self.fold_deviance_explained is None
                else self.fold_deviance_explained.tolist()
            ),
            "best_ridge": float(self.best_ridge),
            "group_unique_deviance": (
                None
                if self.group_unique_deviance is None
                else {k: float(v) for k, v in self.group_unique_deviance.items()}
            ),
            "group_marginal_deviance": (
                None
                if self.group_marginal_deviance is None
                else {k: float(v) for k, v in self.group_marginal_deviance.items()}
            ),
            "log_likelihood": float(self.log_likelihood),
            "null_log_likelihood": float(self.null_log_likelihood),
            "aic": float(self.aic),
            "bic": float(self.bic),
            "converged": bool(self.converged),
            "n_iter": int(self.n_iter),
            "seed_entropy": int(self.seed_entropy),
            "n_obs": int(self.n_obs),
            "n_features": int(self.n_features),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


_GLM_MU_FLOOR = 1e-12
_GLM_LOG_MU_MIN = float(np.log(_GLM_MU_FLOOR))
_GLM_LOG_MU_MAX = 30.0


def _poisson_deviance(y: np.ndarray, mu: np.ndarray) -> float:
    """Exact Poisson deviance 2 * sum(y * log(y / mu) - (y - mu)) >= 0."""
    mu_safe = np.maximum(mu, _GLM_MU_FLOOR)
    pos = y > 0.0
    term = np.zeros_like(y, dtype=np.float64)
    if np.any(pos):
        term[pos] = y[pos] * np.log(y[pos] / mu_safe[pos])
    dev = 2.0 * float(np.sum(term - (y - mu_safe)))
    return max(0.0, dev)


def _poisson_ll(y: np.ndarray, mu: np.ndarray, log_fact: np.ndarray) -> float:
    """Exact Poisson log-likelihood sum(y * log(mu) - mu - log(y!))."""
    mu_safe = np.maximum(mu, _GLM_MU_FLOOR)
    return float(np.sum(y * np.log(mu_safe) - mu_safe - log_fact))


def _fit_poisson_ridge_irls(
    y: np.ndarray,
    X: np.ndarray,
    bin_s: float,
    ridge: float,
    standardize: bool,
    max_iter: int,
    tol: float,
) -> Tuple[float, np.ndarray, np.ndarray, bool, int, float, str, int]:
    """Fit L2-penalized log-link Poisson GLM by damped Newton-IRLS.

    Minimizes ``(1/N) sum(mu_i - y_i log mu_i) + (ridge / 2) ||beta||_2^2``
    where ``log mu_i = beta_0 + x_i^T beta + log(bin_s)``.

    Returns ``(intercept_orig, coef_orig, coef_std, converged, n_iter,
    effective_df, stopping_reason, damped_steps)``.
    """
    n_obs, n_feat = X.shape
    y_mean = float(np.mean(y))
    log_dt = float(np.log(bin_s))

    if n_feat == 0:
        log_mu0 = float(np.clip(np.log(max(y_mean, _GLM_MU_FLOOR)), _GLM_LOG_MU_MIN, _GLM_LOG_MU_MAX))
        empty = np.zeros(0, dtype=np.float64)
        return log_mu0 - log_dt, empty, empty, True, 0, 1.0, "empty_features", 0

    if y_mean <= 0.0:
        zeros = np.zeros(n_feat, dtype=np.float64)
        return _GLM_LOG_MU_MIN - log_dt, zeros, zeros.copy(), True, 0, 1.0, "all_zero", 0

    if standardize:
        const_mask = np.asarray(is_constant(X, axis=0), dtype=bool)
        active = ~const_mask
        x_mean = np.zeros(n_feat, dtype=np.float64)
        scale = np.ones(n_feat, dtype=np.float64)
        X_s = np.zeros((n_obs, n_feat), dtype=np.float64)
        if np.any(active):
            X_act = X[:, active]
            m_act = np.mean(X_act, axis=0)
            centered = X_act - m_act
            s_act = np.std(centered, axis=0)
            valid = np.isfinite(m_act) & np.isfinite(s_act) & (s_act > 0.0)
            act_idx = np.flatnonzero(active)
            good_idx = act_idx[valid]
            if good_idx.size > 0:
                x_mean[good_idx] = m_act[valid]
                scale[good_idx] = s_act[valid]
                X_s[:, good_idx] = centered[:, valid] / s_act[valid]
            active = np.zeros(n_feat, dtype=bool)
            active[good_idx] = True
    else:
        x_mean = np.zeros(n_feat, dtype=np.float64)
        scale = np.ones(n_feat, dtype=np.float64)
        X_s = X

    # Augmented design [1, X_s] of shape (N, 1 + p)
    X_aug = np.empty((n_obs, n_feat + 1), dtype=np.float64)
    X_aug[:, 0] = 1.0
    X_aug[:, 1:] = X_s

    theta = np.zeros(n_feat + 1, dtype=np.float64)
    init_log_mu = float(np.clip(np.log(max(y_mean, _GLM_MU_FLOOR)), _GLM_LOG_MU_MIN, _GLM_LOG_MU_MAX))
    theta[0] = init_log_mu - log_dt

    pen_diag = np.zeros(n_feat + 1, dtype=np.float64)
    pen_diag[1:] = ridge

    inv_n = 1.0 / float(n_obs)

    def _objective(th: np.ndarray) -> Tuple[float, np.ndarray, np.ndarray]:
        log_mu = X_aug @ th + log_dt
        if np.any(~np.isfinite(log_mu)) or np.any(log_mu < _GLM_LOG_MU_MIN) or np.any(log_mu > _GLM_LOG_MU_MAX):
            return np.inf, log_mu, np.empty(n_obs, dtype=np.float64)
        mu = np.exp(log_mu)
        val = inv_n * float(np.sum(mu - y * log_mu)) + 0.5 * ridge * float(
            np.dot(th[1:], th[1:])
        )
        return val, log_mu, mu

    obj, _, mu = _objective(theta)
    converged = False
    n_iter = 0
    damped_steps = 0
    stopping_reason = "max_iter"

    for it in range(1, max_iter + 1):
        n_iter = it
        grad = inv_n * (X_aug.T @ (mu - y)) + pen_diag * theta
        grad_inf = float(np.max(np.abs(grad)))
        if grad_inf <= tol:
            converged = True
            stopping_reason = "gradient_tol"
            break

        # Exact symmetric PSD Hessian H = (X_aug^T diag(mu) X_aug) / N + diag(pen_diag)
        H = (X_aug.T * (mu * inv_n)) @ X_aug
        H[np.arange(n_feat + 1), np.arange(n_feat + 1)] += pen_diag
        H_sym = 0.5 * (H + H.T)
        eigvals, eigvecs = np.linalg.eigh(H_sym)
        eig_floor = 1e-12 * max(float(eigvals[-1]), 1.0)
        if float(eigvals[0]) <= eig_floor:
            damped_steps += 1
        eigvals_safe = np.maximum(eigvals, eig_floor)
        step = -(eigvecs @ ((eigvecs.T @ grad) / eigvals_safe))
        if not np.all(np.isfinite(step)) or float(np.dot(grad, step)) >= 0.0:
            step = -grad

        slope = float(np.dot(grad, step))
        alpha = 1.0
        accepted = False
        for _ in range(40):
            th_cand = theta + alpha * step
            obj_cand, _, mu_cand = _objective(th_cand)
            if np.isfinite(obj_cand) and obj_cand <= obj + 1e-4 * alpha * slope:
                accepted = True
                break
            alpha *= 0.5
        if not accepted:
            stopping_reason = "line_search_blocked"
            break

        theta = th_cand
        obj, mu = obj_cand, mu_cand
        grad_new = inv_n * (X_aug.T @ (mu - y)) + pen_diag * theta
        if float(np.max(np.abs(grad_new))) <= tol:
            converged = True
            stopping_reason = "gradient_tol"
            break

    # Compute effective degrees of freedom tr(H_pen^+ H_data) via symmetric eigh
    H_data = (X_aug.T * (mu * inv_n)) @ X_aug
    H_pen = H_data.copy()
    H_pen[np.arange(n_feat + 1), np.arange(n_feat + 1)] += pen_diag
    H_pen_sym = 0.5 * (H_pen + H_pen.T)
    w_pen, v_pen = np.linalg.eigh(H_pen_sym)
    tol_pen = 1e-12 * max(float(w_pen[-1]), 1.0)
    inv_w = np.divide(1.0, w_pen, out=np.zeros_like(w_pen), where=w_pen > tol_pen)
    H_pen_pinv = (v_pen * inv_w) @ v_pen.T
    eff_df = float(np.clip(np.trace(H_pen_pinv @ H_data), 1.0, float(n_feat + 1)))

    coef_std = theta[1:].copy()
    if standardize:
        coef_orig = np.zeros(n_feat, dtype=np.float64)
        if np.any(active):
            coef_orig[active] = coef_std[active] / scale[active]
            intercept_orig = float(theta[0] - np.dot(x_mean[active], coef_orig[active]))
        else:
            intercept_orig = float(theta[0])
    else:
        coef_orig = coef_std.copy()
        intercept_orig = float(theta[0])

    return intercept_orig, coef_orig, coef_std, converged, n_iter, eff_df, stopping_reason, damped_steps


def _predict_poisson_mu(
    X: np.ndarray, intercept: float, coef: np.ndarray, bin_s: float
) -> np.ndarray:
    """Predict expected counts mu = exp(clip(intercept + X @ coef + log(bin_s)))."""
    log_dt = float(np.log(bin_s))
    if X.shape[1] == 0:
        log_mu = np.full(X.shape[0], intercept + log_dt, dtype=np.float64)
    else:
        log_mu = intercept + X @ coef + log_dt
    log_mu_safe = np.clip(log_mu, _GLM_LOG_MU_MIN, _GLM_LOG_MU_MAX)
    return np.exp(log_mu_safe)


def _make_glm_folds(
    n_obs: int,
    n_folds: int,
    group_ids: Optional[np.ndarray],
    gen: np.random.Generator,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    """Build deterministic K-fold (train_idx, val_idx) pairs (grouped if group_ids given)."""
    if group_ids is None:
        perm = gen.permutation(n_obs)
        buckets = np.array_split(perm, n_folds)
    else:
        unique_g = np.unique(group_ids)
        perm_g = gen.permutation(unique_g)
        g_buckets = np.array_split(perm_g, n_folds)
        buckets = [np.flatnonzero(np.isin(group_ids, gb)) for gb in g_buckets]

    folds: List[Tuple[np.ndarray, np.ndarray]] = []
    for k in range(n_folds):
        val = np.sort(buckets[k])
        tr = np.sort(np.concatenate([buckets[j] for j in range(n_folds) if j != k]))
        folds.append((tr, val))
    return folds


def _eval_glm_cv(
    y: np.ndarray,
    X_sub: np.ndarray,
    bin_s: float,
    outer_folds: List[Tuple[np.ndarray, np.ndarray]],
    inner_folds_per_outer: List[Optional[List[Tuple[np.ndarray, np.ndarray]]]],
    ridge_tuple: Tuple[float, ...],
    standardize: bool,
    max_iter: int,
    tol: float,
) -> Tuple[float, float, float, np.ndarray, List[float]]:
    """Evaluate nested-CV deviance explained, SEM, bits/spike, per-fold D^2, and selected ridges."""
    n_folds = len(outer_folds)
    fold_d2 = np.full(n_folds, np.nan, dtype=np.float64)
    total_dev_model = 0.0
    total_dev_null = 0.0
    selected_ridges: List[float] = []

    for k, (tr_idx, va_idx) in enumerate(outer_folds):
        y_tr, X_tr = y[tr_idx], X_sub[tr_idx]
        y_va, X_va = y[va_idx], X_sub[va_idx]

        # Select ridge strictly inside outer training fold if grid has >1 value and inner folds exist
        inner_folds = inner_folds_per_outer[k]
        if len(ridge_tuple) == 1 or X_sub.shape[1] == 0 or inner_folds is None:
            lam_k = ridge_tuple[0]
        else:
            best_lam = ridge_tuple[0]
            best_inner_dev = np.inf
            for lam in ridge_tuple:
                dev_sum = 0.0
                for itr, iva in inner_folds:
                    b0_i, c_i, _, _, _, _, _, _ = _fit_poisson_ridge_irls(
                        y_tr[itr], X_tr[itr], bin_s, lam, standardize, max_iter, tol
                    )
                    mu_i = _predict_poisson_mu(X_tr[iva], b0_i, c_i, bin_s)
                    dev_sum += _poisson_deviance(y_tr[iva], mu_i)
                if dev_sum < best_inner_dev:
                    best_inner_dev = dev_sum
                    best_lam = lam
            lam_k = best_lam
        selected_ridges.append(float(lam_k))

        b0, coef, _, _, _, _, _, _ = _fit_poisson_ridge_irls(
            y_tr, X_tr, bin_s, lam_k, standardize, max_iter, tol
        )
        mu_va = _predict_poisson_mu(X_va, b0, coef, bin_s)
        y_tr_mean = float(np.mean(y_tr))
        if y_tr_mean <= 0.0 and float(np.sum(y_va)) <= 0.0:
            d_mod = 0.0
            d_nul = 0.0
        else:
            mu_null_val = max(y_tr_mean, _GLM_MU_FLOOR)
            mu_null = np.full_like(y_va, mu_null_val, dtype=np.float64)
            d_mod = _poisson_deviance(y_va, mu_va)
            d_nul = _poisson_deviance(y_va, mu_null)
        total_dev_model += d_mod
        total_dev_null += d_nul
        fold_d2[k] = r_squared(d_mod, d_nul, floor=1e-12)

    cv_d2 = r_squared(total_dev_model, total_dev_null, floor=1e-12)

    valid_folds = fold_d2[np.isfinite(fold_d2)]
    if valid_folds.size >= 2:
        cv_sem = float(np.std(valid_folds, ddof=1) / np.sqrt(valid_folds.size))
    else:
        cv_sem = float("nan")

    total_spikes = float(np.sum(y))
    if total_spikes > 0.0:
        cv_bps = float((total_dev_null - total_dev_model) / (2.0 * total_spikes * np.log(2.0)))
    else:
        cv_bps = float("nan")

    return cv_d2, cv_sem, cv_bps, fold_d2, selected_ridges


def _validate_glm_float(val: Any, name: str, *, strict_pos: bool, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_, str, bytes)):
        bound_msg = "positive" if strict_pos else "non-negative"
        raise ValueError(f"{func_name}: {name} must be a {bound_msg} finite float; got {val!r}.")
    try:
        out = float(val)
    except (TypeError, ValueError):
        bound_msg = "positive" if strict_pos else "non-negative"
        raise ValueError(f"{func_name}: {name} must be a {bound_msg} finite float; got {val!r}.") from None
    bad = (not np.isfinite(out)) or (out <= 0.0 if strict_pos else out < 0.0)
    if bad:
        bound_msg = "strictly positive" if strict_pos else ">= 0"
        raise ValueError(f"{func_name}: {name} must be finite and {bound_msg}; got {val!r}.")
    return out


def _validate_glm_y_X(
    y: np.ndarray, X: np.ndarray, func_name: str
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, bool]:
    from scipy.special import gammaln

    raw_y = np.asarray(y)
    if raw_y.dtype.kind not in ("i", "u", "f"):
        raise ValueError(
            f"{func_name}: y must be real-valued numeric spike counts (not bool/complex/string/object); "
            f"got dtype {raw_y.dtype}."
        )
    y_arr = np.asarray(raw_y, dtype=np.float64)
    if y_arr.ndim != 1 or y_arr.shape[0] < 2:
        raise ValueError(f"{func_name}: y must be a 1-D array with at least 2 observations; got shape {y_arr.shape}.")
    if not np.all(np.isfinite(y_arr)):
        raise ValueError(f"{func_name}: y contains {int(np.sum(~np.isfinite(y_arr)))} non-finite value(s).")
    if np.any(y_arr < 0.0):
        raise ValueError(f"{func_name}: y must be non-negative.")
    log_fact = gammaln(y_arr + 1.0)
    if not np.all(np.isfinite(log_fact)):
        raise ValueError(f"{func_name}: y contains count(s) too large for finite log-factorial evaluation.")
    non_integer = bool(np.any(y_arr != np.floor(y_arr)))
    if non_integer:
        warnings.warn(
            f"{func_name}: y contains non-integer values; evaluating continuous "
            "gammaln(y + 1) yields an unnormalized quasi-Poisson score whose AIC/BIC are not "
            "exact discrete likelihood criteria.",
            UserWarning,
            stacklevel=3,
        )

    raw_X = np.asarray(X)
    if raw_X.dtype.kind not in ("i", "u", "f"):
        raise ValueError(
            f"{func_name}: X must be a real-valued numeric 2-D array (not bool/complex/string/object); "
            f"got dtype {raw_X.dtype}."
        )
    X_arr = np.asarray(raw_X, dtype=np.float64)
    if X_arr.ndim != 2:
        raise ValueError(f"{func_name}: X must be 2-D (n_obs, n_features); got shape {X_arr.shape}.")
    if not np.all(np.isfinite(X_arr)):
        raise ValueError(f"{func_name}: X contains {int(np.sum(~np.isfinite(X_arr)))} non-finite value(s).")
    if X_arr.shape[0] != y_arr.shape[0]:
        raise ValueError(
            f"{func_name}: X has {X_arr.shape[0]} rows but y has {y_arr.shape[0]} observations; must match."
        )
    if X_arr.shape[1] < 1:
        raise ValueError(f"{func_name}: X must have at least 1 feature column; got shape {X_arr.shape}.")
    return y_arr, X_arr, log_fact, non_integer


def _validate_glm_ridge_grid(
    ridge_grid: Optional[Union[float, _GLM_Sequence[float]]],
    n_folds_int: int,
    func_name: str,
) -> Tuple[float, ...]:
    if ridge_grid is None:
        return (1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0) if n_folds_int >= 2 else (1e-2,)
    if isinstance(ridge_grid, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: ridge_grid must be a float or sequence of non-negative finite floats.")
    if isinstance(ridge_grid, (int, float, np.integer, np.floating)):
        cand_list = [ridge_grid]
    elif isinstance(ridge_grid, np.ndarray):
        if ridge_grid.ndim != 1:
            raise ValueError(f"{func_name}: ridge_grid array must be 1-D; got shape {ridge_grid.shape}.")
        cand_list = ridge_grid.tolist()
    elif isinstance(ridge_grid, _GLM_Sequence):
        cand_list = list(ridge_grid)
    else:
        raise ValueError(f"{func_name}: ridge_grid must be a float or sequence of non-negative finite floats.")
    if not cand_list:
        raise ValueError(f"{func_name}: ridge_grid must be non-empty.")
    ridge_tuple = tuple(
        _validate_glm_float(rv, "ridge_grid entry", strict_pos=False, func_name=func_name)
        for rv in cand_list
    )
    if n_folds_int == 0 and len(ridge_tuple) > 1:
        raise ValueError(
            f"{func_name}: multiple ridge_grid values require n_folds >= 2 for cross-validated selection; "
            "pass a single float when n_folds=0."
        )
    return ridge_tuple


def _validate_glm_groups(
    groups: Optional[np.ndarray], n_obs: int, n_folds_int: int, func_name: str
) -> Optional[np.ndarray]:
    if groups is None:
        return None
    g_raw = np.asarray(groups)
    if g_raw.ndim != 1 or g_raw.shape[0] != n_obs:
        raise ValueError(
            f"{func_name}: groups must be a 1-D array of length n_obs={n_obs}; got shape {g_raw.shape}."
        )
    if g_raw.dtype == np.bool_ or np.iscomplexobj(g_raw):
        raise ValueError(
            f"{func_name}: groups must hold discrete real/string labels (not bool/complex); got dtype {g_raw.dtype}."
        )
    if np.issubdtype(g_raw.dtype, np.floating) and not np.all(np.isfinite(g_raw)):
        raise ValueError(f"{func_name}: groups contains non-finite value(s).")
    if g_raw.dtype == object:
        for item in g_raw:
            if item is None or isinstance(item, (bool, np.bool_, complex, np.complexfloating)):
                raise ValueError(f"{func_name}: groups contains invalid label {item!r}.")
            if not isinstance(item, _GLM_Hashable):
                raise ValueError(f"{func_name}: groups contains unhashable label {item!r}.")
            if isinstance(item, (float, np.floating)) and not np.isfinite(item):
                raise ValueError(f"{func_name}: groups contains non-finite value(s).")
    label_map: Dict[Any, int] = {}
    encoded = np.empty(n_obs, dtype=np.int64)
    is_obj = g_raw.dtype == object
    for idx, item in enumerate(g_raw.tolist()):
        key = (type(item).__name__, item) if is_obj else item
        if key not in label_map:
            label_map[key] = len(label_map)
        encoded[idx] = label_map[key]
    if n_folds_int >= 2 and len(label_map) < n_folds_int:
        raise ValueError(
            f"{func_name}: groups has only {len(label_map)} unique group(s), fewer than n_folds={n_folds_int}."
        )
    return encoded


def _validate_glm_feature_groups(
    feature_groups: Optional[_GLM_Mapping[str, _GLM_Sequence[int]]],
    n_features: int,
    func_name: str,
) -> Optional[Dict[str, Tuple[int, ...]]]:
    if feature_groups is None:
        return None
    if not isinstance(feature_groups, _GLM_Mapping) or len(feature_groups) == 0:
        raise ValueError(f"{func_name}: feature_groups must be a non-empty mapping of name -> column indices.")
    parsed: Dict[str, Tuple[int, ...]] = {}
    for gname, cols in feature_groups.items():
        if not isinstance(gname, str) or not gname.strip():
            raise ValueError(f"{func_name}: feature_groups keys must be non-empty strings; got {gname!r}.")
        if isinstance(cols, np.ndarray):
            if cols.ndim != 1:
                raise ValueError(f"{func_name}: feature_groups[{gname!r}] array must be 1-D; got shape {cols.shape}.")
            cols_iter = cols.tolist()
        elif isinstance(cols, (str, bytes)) or not isinstance(cols, _GLM_Sequence):
            raise ValueError(f"{func_name}: feature_groups[{gname!r}] must be a sequence of integer column indices.")
        else:
            cols_iter = list(cols)
        col_list: List[int] = []
        seen: set[int] = set()
        for c in cols_iter:
            if isinstance(c, (bool, np.bool_)) or not isinstance(c, (int, np.integer)):
                raise ValueError(f"{func_name}: feature_groups[{gname!r}] index must be an integer; got {c!r}.")
            ci = int(c)
            if ci < 0 or ci >= n_features:
                raise ValueError(
                    f"{func_name}: feature_groups[{gname!r}] index {ci} out of bounds for n_features={n_features}."
                )
            if ci in seen:
                raise ValueError(f"{func_name}: feature_groups[{gname!r}] contains duplicate index {ci}.")
            seen.add(ci)
            col_list.append(ci)
        if not col_list:
            raise ValueError(f"{func_name}: feature_groups[{gname!r}] must be non-empty.")
        parsed[gname] = tuple(sorted(col_list))
    return parsed


def _build_glm_inner_folds(
    outer_folds: List[Tuple[np.ndarray, np.ndarray]],
    group_ids: Optional[np.ndarray],
    ridge_tuple: Tuple[float, ...],
    gen: np.random.Generator,
    func_name: str,
) -> Tuple[List[Optional[List[Tuple[np.ndarray, np.ndarray]]]], str]:
    if len(ridge_tuple) <= 1:
        return [None] * len(outer_folds), "none"
    inner_per_outer: List[Optional[List[Tuple[np.ndarray, np.ndarray]]]] = []
    scheme = "none"
    warned_single_group = False
    warned_tiny_fold = False
    for tr_idx, _ in outer_folds:
        if tr_idx.size < 2:
            if not warned_tiny_fold:
                warnings.warn(
                    f"{func_name}: outer training fold has fewer than 2 observations; "
                    "skipping inner ridge_grid selection and using ridge_grid[0] for that fold.",
                    UserWarning,
                    stacklevel=3,
                )
                warned_tiny_fold = True
            inner_per_outer.append(None)
            scheme = "skipped_tiny_training_fold"
            continue
        if group_ids is not None:
            tr_g = group_ids[tr_idx]
            n_tr_g = int(np.unique(tr_g).size)
            if n_tr_g >= 2:
                inner_per_outer.append(_make_glm_folds(tr_idx.size, min(3, n_tr_g), tr_g, gen))
                if scheme == "none":
                    scheme = "grouped_inner_kfold"
                continue
            if not warned_single_group:
                warnings.warn(
                    f"{func_name}: outer training fold contains only 1 unique group; "
                    "falling back to ungrouped inner K-fold for ridge_grid selection "
                    "(pass >= 3 unique groups or a single ridge value to avoid this).",
                    UserWarning,
                    stacklevel=3,
                )
                warned_single_group = True
            inner_per_outer.append(_make_glm_folds(tr_idx.size, min(3, tr_idx.size), None, gen))
            scheme = "inner_kfold_single_group_fallback"
            continue
        inner_per_outer.append(_make_glm_folds(tr_idx.size, min(3, tr_idx.size), None, gen))
        if scheme == "none":
            scheme = "inner_kfold"
    return inner_per_outer, scheme


def _select_glm_best_ridge(
    y_arr: np.ndarray,
    X_arr: np.ndarray,
    bin_val: float,
    outer_folds: List[Tuple[np.ndarray, np.ndarray]],
    ridge_tuple: Tuple[float, ...],
    std_flag: bool,
    max_iter_int: int,
    tol_val: float,
) -> float:
    if len(ridge_tuple) == 1:
        return float(ridge_tuple[0])
    best_ridge = float(ridge_tuple[0])
    best_outer_dev = np.inf
    for lam in ridge_tuple:
        d_sum = 0.0
        for tr_idx, va_idx in outer_folds:
            b0_o, c_o, _, _, _, _, _, _ = _fit_poisson_ridge_irls(
                y_arr[tr_idx], X_arr[tr_idx], bin_val, lam, std_flag, max_iter_int, tol_val
            )
            mu_o = _predict_poisson_mu(X_arr[va_idx], b0_o, c_o, bin_val)
            d_sum += _poisson_deviance(y_arr[va_idx], mu_o)
        if d_sum < best_outer_dev:
            best_outer_dev = d_sum
            best_ridge = float(lam)
    return best_ridge


def _partition_glm_groups(
    y_arr: np.ndarray,
    X_arr: np.ndarray,
    bin_val: float,
    parsed_groups: Dict[str, Tuple[int, ...]],
    *,
    outer_folds: Optional[List[Tuple[np.ndarray, np.ndarray]]],
    inner_folds_per_outer: List[Optional[List[Tuple[np.ndarray, np.ndarray]]]],
    ridge_tuple: Tuple[float, ...],
    best_ridge: float,
    std_flag: bool,
    max_iter_int: int,
    tol_val: float,
    full_d2: float,
    null_dev_all: float,
) -> Tuple[Dict[str, float], Dict[str, float], str]:
    n_features = X_arr.shape[1]
    group_unique: Dict[str, float] = {}
    group_marginal: Dict[str, float] = {}
    use_cv = outer_folds is not None
    basis = "cv" if use_cv else "train"

    for gname, gcols in parsed_groups.items():
        gset = set(gcols)
        keep_drop = [j for j in range(n_features) if j not in gset]
        if not keep_drop:
            d2_without = 0.0 if np.isfinite(full_d2) else float("nan")
        elif use_cv:
            assert outer_folds is not None
            d2_without, _, _, _, _ = _eval_glm_cv(
                y_arr, X_arr[:, keep_drop], bin_val, outer_folds, inner_folds_per_outer,
                ridge_tuple, std_flag, max_iter_int, tol_val,
            )
        else:
            b0_d, c_d, _, _, _, _, _, _ = _fit_poisson_ridge_irls(
                y_arr, X_arr[:, keep_drop], bin_val, best_ridge, std_flag, max_iter_int, tol_val
            )
            mu_d = _predict_poisson_mu(X_arr[:, keep_drop], b0_d, c_d, bin_val)
            d2_without = r_squared(_poisson_deviance(y_arr, mu_d), null_dev_all, floor=1e-12)

        if use_cv:
            assert outer_folds is not None
            d2_alone, _, _, _, _ = _eval_glm_cv(
                y_arr, X_arr[:, list(gcols)], bin_val, outer_folds, inner_folds_per_outer,
                ridge_tuple, std_flag, max_iter_int, tol_val,
            )
        else:
            b0_m, c_m, _, _, _, _, _, _ = _fit_poisson_ridge_irls(
                y_arr, X_arr[:, list(gcols)], bin_val, best_ridge, std_flag, max_iter_int, tol_val
            )
            mu_m = _predict_poisson_mu(X_arr[:, list(gcols)], b0_m, c_m, bin_val)
            d2_alone = r_squared(_poisson_deviance(y_arr, mu_m), null_dev_all, floor=1e-12)

        group_unique[gname] = (
            float(full_d2 - d2_without)
            if (np.isfinite(full_d2) and np.isfinite(d2_without))
            else float("nan")
        )
        group_marginal[gname] = float(d2_alone)
    return group_unique, group_marginal, basis


def point_process_glm(
    y: np.ndarray,
    X: np.ndarray,
    *,
    bin_s: float,
    feature_groups: Optional[_GLM_Mapping[str, _GLM_Sequence[int]]] = None,
    ridge_grid: Optional[Union[float, _GLM_Sequence[float]]] = None,
    n_folds: int = 5,
    groups: Optional[np.ndarray] = None,
    standardize: bool = True,
    max_iter: int = 200,
    tol: float = 1e-8,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> PointProcessGLMResult:
    """Fit a regularized log-link Poisson point-process GLM with nested deviance partitioning.

    Models binned spike counts :math:`y_i \\sim \\mathrm{Poisson}(\\Delta t \\exp(\\beta_0 + x_i^\\top \\beta))`
    by damped Newton-IRLS minimizing the mean-scaled penalized negative
    log-likelihood :math:`(1/N) \\sum_i (\\mu_i - y_i \\log \\mu_i) +
    (\\lambda / 2) \\|\\beta\\|_2^2` with an unpenalized intercept
    (Truccolo et al., 2005; Pillow et al., 2008). Because the data term is
    averaged by ``1 / n_obs``, ``ridge_grid`` values scale independently of
    sample size. When ``n_folds >= 2``, feature standardization and
    ``ridge_grid`` selection run strictly inside each training fold, and
    out-of-fold Poisson deviance explained :math:`D^2_{\\text{CV}}` and bits
    per spike are evaluated against the training-fold constant-rate null
    (using K-fold CV by default, or grouped K-fold CV when ``groups`` is
    supplied). When ``feature_groups`` is provided, drop-one unique deviance
    :math:`\\Delta D^2_g = D^2(\\text{full}) - D^2(\\text{full} \\setminus g)`
    and marginal deviance :math:`D^2(g)` are computed on identical folds.

    Args:
        y: Non-negative spike counts, shape ``(n_obs,)`` with ``n_obs >= 2``.
            Non-integer counts emit ``UserWarning`` and are evaluated as a
            quasi-Poisson score.
        X: Real-valued design matrix of covariates (e.g., stimulus, task,
            spike-history, or LFP features), shape ``(n_obs, n_features)``.
        bin_s: Time bin duration in seconds (strictly positive finite float).
            Enters as the exact log-exposure offset ``log(bin_s)`` so
            ``exp(intercept)`` is in Hz.
        feature_groups: Optional mapping from non-empty group name to a
            non-empty sequence of unique column indices in ``[0, n_features)``
            for nested drop-one unique and marginal deviance partitioning.
        ridge_grid: Non-negative L2 penalty float or sequence of candidate
            penalties. Defaults to ``(1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0)``
            when ``n_folds >= 2`` and ``(1e-2,)`` when ``n_folds == 0``.
            Passing multiple candidates with ``n_folds == 0`` raises
            ``ValueError``.
        n_folds: Number of outer CV folds (``0`` to skip CV, or ``>= 2``).
        groups: Optional 1-D group labels of length ``n_obs`` (e.g., trial IDs)
            for leak-free grouped K-fold CV; requires at least ``n_folds``
            unique groups when ``n_folds >= 2``.
        standardize: If ``True`` (default), z-score each non-constant column of
            ``X`` inside every training fold before applying L2 regularization,
            then map ``intercept`` and ``coefficients`` back to original units.
        max_iter: Maximum Newton-IRLS iterations per fit (default ``200``).
        tol: Stationarity convergence tolerance on the infinity norm of the
            penalized gradient (default ``1e-8``).
        rng: Random number generator or integer seed for CV fold assignment.
        signal_class: Signal-class identifier (e.g., ``"spikes"`` or
            ``"generic"``); mixed spike/LFP strings are refused.

    Returns:
        :class:`PointProcessGLMResult` with full-data parameters, in-sample and
        out-of-fold deviance explained, bits per spike, optional per-group
        unique and marginal deviance partitioning, and solver diagnostics.

    Raises:
        TypeError: On invalid ``rng``.
        ValueError: On non-finite, negative, boolean, complex, or non-numeric
            inputs, shape mismatches, or invalid ``bin_s``, ``n_folds``,
            ``ridge_grid``, ``groups``, ``feature_groups``, ``max_iter``, or
            ``tol``.

    References:
        - Truccolo, W., Eden, U. T., Fellows, M. R., Donoghue, J. P., &
          Brown, E. N. (2005). A point process framework for relating neural
          spiking activity to spiking history, neural ensemble, and extrinsic
          covariate effects. *Journal of Neurophysiology* 93(2), 1074-1089.
          doi:10.1152/jn.00697.2004
        - Pillow, J. W., Shlens, J., Paninski, L., Sher, A., Litke, A. M.,
          Chichilnisky, E. J., & Simoncelli, E. P. (2008). Spatio-temporal
          correlations and visual signalling in a complete neuronal population.
          *Nature* 454(7207), 995-999. doi:10.1038/nature07140
    """
    func_name = "point_process_glm"
    _check_signal_class(func_name, signal_class, 1)

    bin_val = _validate_glm_float(bin_s, "bin_s", strict_pos=True, func_name=func_name)
    y_arr, X_arr, log_fact, non_integer = _validate_glm_y_X(y, X, func_name)
    n_obs, n_features = X_arr.shape

    if not isinstance(standardize, (bool, np.bool_)):
        raise ValueError(f"{func_name}: standardize must be a bool; got {standardize!r}.")
    std_flag = bool(standardize)

    if isinstance(max_iter, (bool, np.bool_)) or not isinstance(max_iter, (int, np.integer)) or int(max_iter) < 1:
        raise ValueError(f"{func_name}: max_iter must be an integer >= 1; got {max_iter!r}.")
    max_iter_int = int(max_iter)
    tol_val = _validate_glm_float(tol, "tol", strict_pos=False, func_name=func_name)

    if isinstance(n_folds, (bool, np.bool_)) or not isinstance(n_folds, (int, np.integer)) or int(n_folds) < 0:
        raise ValueError(f"{func_name}: n_folds must be 0 or an integer >= 2; got {n_folds!r}.")
    n_folds_int = int(n_folds)
    if n_folds_int == 1 or n_folds_int > n_obs:
        raise ValueError(f"{func_name}: n_folds ({n_folds_int}) must be 0 or in [2, n_obs={n_obs}].")

    ridge_tuple = _validate_glm_ridge_grid(ridge_grid, n_folds_int, func_name)
    group_ids = _validate_glm_groups(groups, n_obs, n_folds_int, func_name)
    parsed_groups = _validate_glm_feature_groups(feature_groups, n_features, func_name)
    gen, seed_entropy = recorded_rng(rng, func_name)

    all_zero = bool(np.sum(y_arr) <= 0.0)
    y_mean_all = max(float(np.mean(y_arr)), _GLM_MU_FLOOR)
    mu_null_all = np.full_like(y_arr, y_mean_all, dtype=np.float64)
    null_dev_all = 0.0 if all_zero else _poisson_deviance(y_arr, mu_null_all)
    null_ll = _poisson_ll(y_arr, mu_null_all, log_fact)

    cv_d2: Optional[float] = None
    cv_sem: Optional[float] = None
    cv_bps: Optional[float] = None
    fold_d2: Optional[np.ndarray] = None
    fold_ridges: List[float] = []
    outer_folds: Optional[List[Tuple[np.ndarray, np.ndarray]]] = None
    inner_folds_per_outer: List[Optional[List[Tuple[np.ndarray, np.ndarray]]]] = []
    inner_cv_scheme = "none"

    if n_folds_int >= 2:
        outer_folds = _make_glm_folds(n_obs, n_folds_int, group_ids, gen)
        inner_folds_per_outer, inner_cv_scheme = _build_glm_inner_folds(
            outer_folds, group_ids, ridge_tuple, gen, func_name
        )
        cv_d2, cv_sem, cv_bps, fold_d2, fold_ridges = _eval_glm_cv(
            y_arr, X_arr, bin_val, outer_folds, inner_folds_per_outer,
            ridge_tuple, std_flag, max_iter_int, tol_val,
        )
        best_ridge = _select_glm_best_ridge(
            y_arr, X_arr, bin_val, outer_folds, ridge_tuple, std_flag, max_iter_int, tol_val
        )
    else:
        best_ridge = float(ridge_tuple[0])

    intercept, coef_orig, coef_std, converged, n_iter, eff_df, stopping_reason, damped_steps = (
        _fit_poisson_ridge_irls(
            y_arr, X_arr, bin_val, best_ridge, std_flag, max_iter_int, tol_val
        )
    )
    mu_full = _predict_poisson_mu(X_arr, intercept, coef_orig, bin_val)
    pred_rate_hz = mu_full / bin_val
    train_dev = _poisson_deviance(y_arr, mu_full)
    train_d2 = r_squared(train_dev, null_dev_all, floor=1e-12)
    full_ll = _poisson_ll(y_arr, mu_full, log_fact)

    n_params_nominal = 1 + n_features
    aic = float(2.0 * n_params_nominal - 2.0 * full_ll)
    bic = float(n_params_nominal * np.log(float(n_obs)) - 2.0 * full_ll)

    group_unique: Optional[Dict[str, float]] = None
    group_marginal: Optional[Dict[str, float]] = None
    partition_basis = "none"
    if parsed_groups is not None:
        base_d2 = cv_d2 if (outer_folds is not None and cv_d2 is not None) else train_d2
        group_unique, group_marginal, partition_basis = _partition_glm_groups(
            y_arr, X_arr, bin_val, parsed_groups,
            outer_folds=outer_folds,
            inner_folds_per_outer=inner_folds_per_outer,
            ridge_tuple=ridge_tuple,
            best_ridge=best_ridge,
            std_flag=std_flag,
            max_iter_int=max_iter_int,
            tol_val=tol_val,
            full_d2=base_d2,
            null_dev_all=null_dev_all,
        )

    diagnostics: Dict[str, Any] = {
        "effective_df": float(eff_df),
        "n_params_nominal": int(n_params_nominal),
        "fold_selected_ridges": fold_ridges,
        "inner_cv_scheme": inner_cv_scheme,
        "partition_basis": partition_basis,
        "stopping_reason": stopping_reason,
        "damped_steps": int(damped_steps),
        "all_zero_counts": all_zero,
        "non_integer_counts": non_integer,
    }
    params: Dict[str, Any] = {
        "bin_s": bin_val,
        "ridge_grid": [float(r) for r in ridge_tuple],
        "n_folds": n_folds_int,
        "grouped": bool(group_ids is not None and n_folds_int >= 2),
        "standardize": std_flag,
        "max_iter": max_iter_int,
        "tol": tol_val,
        "scheme": (
            ("grouped_kfold_cv" if group_ids is not None else "kfold_cv")
            if n_folds_int >= 2
            else "none"
        ),
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return PointProcessGLMResult(
        intercept=float(intercept),
        coefficients=coef_orig,
        standardized_coefficients=coef_std,
        predicted_rate_hz=pred_rate_hz,
        train_deviance_explained=train_d2,
        cv_deviance_explained=cv_d2,
        cv_deviance_explained_sem=cv_sem,
        cv_bits_per_spike=cv_bps,
        fold_deviance_explained=fold_d2,
        best_ridge=best_ridge,
        group_unique_deviance=group_unique,
        group_marginal_deviance=group_marginal,
        log_likelihood=full_ll,
        null_log_likelihood=null_ll,
        aic=aic,
        bic=bic,
        converged=bool(converged),
        n_iter=int(n_iter),
        seed_entropy=int(seed_entropy),
        n_obs=n_obs,
        n_features=n_features,
        params=params,
        diagnostics=diagnostics,
    )


from typing import Sequence  # noqa: E402
from ._sfc import (  # noqa: E402
    _extract_unit_phasors,
    _interpolate_trial_phasors,
    _normalize_field_for_tfr,
    _prepare_spike_positions,
    _run_sfc_surrogates,
    _score_frequency_from_trials,
    _validate_field,
    _validate_sfc_scalars,
    _validate_spike_list,
)


@_hmm_dataclass
class SpikeFieldCouplingResult(_HMMDictAccessMixin):
    """Result of :func:`spike_field_coupling`.

    Attributes:
        freqs_hz: Evaluated frequency grid in Hz, shape ``(n_freqs,)``.
        ppc0: Pooled Pairwise Phase Consistency across all COI-valid spikes
            (Vinck et al., 2010), shape ``(n_freqs,)``. Unbiased by spike
            count under iid spikes, but sensitive to within-trial spike
            bursting or refractory history.
        ppc1: Spike-pair-weighted cross-trial Pairwise Phase Consistency
            (Vinck et al., 2012), shape ``(n_freqs,)``. Unbiased under
            within-trial spike history; ``NaN`` for 1-D inputs or when fewer
            than two trials contribute spikes.
        ppc2: Trial-weighted cross-trial Pairwise Phase Consistency
            (Vinck et al., 2012), shape ``(n_freqs,)``. Unbiased under
            both within-trial spike history and across-trial firing-rate
            variance; ``NaN`` for 1-D inputs or fewer than two active trials.
        plv: Mean resultant length :math:`|\\frac{1}{N}\\sum e^{i\\theta}|`,
            shape ``(n_freqs,)`` (positively biased at finite ``N``).
        preferred_phase_rad: Circular mean spike phase in ``(-pi, pi]``,
            shape ``(n_freqs,)``.
        rayleigh_z: Rayleigh test statistic :math:`z = N R^2`, shape
            ``(n_freqs,)``.
        rayleigh_p: Approximate Rayleigh non-uniformity p-value (Berens,
            2009), shape ``(n_freqs,)``; ``NaN`` when fewer than two valid
            spikes are present.
        n_spikes_per_freq: Number of valid spikes included at each frequency,
            shape ``(n_freqs,)``.
        n_active_trials_per_freq: Number of trials contributing >= 1 valid
            spike at each frequency, shape ``(n_freqs,)``.
        p_values: One-sided (``greater``) Phipson-Smyth surrogate p-values on
            the primary unbiased metric (``ppc1`` when ``n_trials >= 2``,
            ``ppc0`` for 1-D or single-trial inputs) when ``n_surrogates > 0``,
            else ``None``.
        q_values: Benjamini-Hochberg FDR-adjusted q-values across finite
            ``p_values`` when ``n_surrogates > 0``, else ``None``.
        surrogate_mean: Mean surrogate statistic per frequency when
            ``n_surrogates > 0``, else ``None``.
        surrogate_std: Standard deviation of surrogate statistic per frequency
            when ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing surrogate draws when passed
            back as ``rng=``.
        n_trials: Number of trials (``1`` for 1-D continuous input).
        n_times: Number of field samples per trial.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Exclusion counts, COI coverage, and surrogate validity
            notes.
    """

    freqs_hz: np.ndarray
    ppc0: np.ndarray
    ppc1: np.ndarray
    ppc2: np.ndarray
    plv: np.ndarray
    preferred_phase_rad: np.ndarray
    rayleigh_z: np.ndarray
    rayleigh_p: np.ndarray
    n_spikes_per_freq: np.ndarray
    n_active_trials_per_freq: np.ndarray
    p_values: Optional[np.ndarray]
    q_values: Optional[np.ndarray]
    surrogate_mean: Optional[np.ndarray]
    surrogate_std: Optional[np.ndarray]
    seed_entropy: int
    n_trials: int
    n_times: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "freqs_hz": self.freqs_hz.tolist(),
            "ppc0": self.ppc0.tolist(),
            "ppc1": self.ppc1.tolist(),
            "ppc2": self.ppc2.tolist(),
            "plv": self.plv.tolist(),
            "preferred_phase_rad": self.preferred_phase_rad.tolist(),
            "rayleigh_z": self.rayleigh_z.tolist(),
            "rayleigh_p": self.rayleigh_p.tolist(),
            "n_spikes_per_freq": self.n_spikes_per_freq.tolist(),
            "n_active_trials_per_freq": self.n_active_trials_per_freq.tolist(),
            "p_values": None if self.p_values is None else self.p_values.tolist(),
            "q_values": None if self.q_values is None else self.q_values.tolist(),
            "surrogate_mean": (
                None if self.surrogate_mean is None else self.surrogate_mean.tolist()
            ),
            "surrogate_std": (
                None if self.surrogate_std is None else self.surrogate_std.tolist()
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_trials": int(self.n_trials),
            "n_times": int(self.n_times),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def spike_field_coupling(
    spike_times: Union[np.ndarray, Sequence[np.ndarray]],
    field: np.ndarray,
    fs: float,
    freqs_hz: Sequence[float],
    *,
    t0_s: float = 0.0,
    n_cycles: Union[float, Sequence[float]] = 5.0,
    exclude_coi: bool = True,
    coi_sigma: Optional[float] = None,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    rng: RNGLike = DEFAULT_SEED,
) -> SpikeFieldCouplingResult:
    """Compute frequency-resolved spike-field phase coupling (PPC0, PPC1, PPC2, PLV).

    Extracts instantaneous oscillatory phase from ``field`` via complex Morlet
    wavelets (:func:`jnwb.complex_tfr`), excludes cone-of-influence (COI) edge
    samples by default, interpolates unit complex phasors geodesically on the
    unit circle at continuous spike timestamps, and computes unbiased Pairwise
    Phase Consistency spectra (``ppc0``, Vinck et al., 2010; history- and
    rate-unbiased cross-trial ``ppc1`` and ``ppc2``, Vinck et al., 2012), mean
    resultant length (``plv``), preferred phase, Rayleigh statistics (Berens,
    2009), and optional Phipson-Smyth surrogate tests with Benjamini-Hochberg
    FDR q-values.

    Null semantics when ``n_surrogates > 0``:
        - ``"circular_shift"`` shifts each trial's COI-valid field phasors
          circularly in time, testing total phase locking against uniform phase
          while preserving spike-train burst structure and field autocorrelation.
          Note: on a strictly stationary noiseless sinusoid paired with
          perfectly periodic spikes, rotation invariance leaves PPC unchanged
          under circular shifts; circular-shift testing requires finite
          oscillation phase drift or non-periodic spiking.
        - ``"trial_shuffle"`` permutes trial pairings between spikes and field
          (requires >= 2 trials), separating trial-by-trial induced spike-field
          coupling from shared stimulus-locked evoked transients.

    Spike-field phase coupling measures temporal phase consistency between a
    spike train and an oscillatory field; it does not establish synaptic
    causality, and local spike bleed-through into the LFP on the same contact
    can produce spurious high-frequency coupling.

    Args:
        spike_times: 1-D array of spike times in seconds for a 1-D ``field``,
            or a sequence of ``n_trials`` 1-D spike-time arrays in seconds for
            a 2-D ``(n_trials, n_times)`` ``field``.
        field: Continuous signal ``(n_times,)`` or trial-aligned signals
            ``(n_trials, n_times)``.
        fs: Sampling frequency of ``field`` in Hz (must be > 0).
        freqs_hz: Strictly increasing 1-D sequence of positive center
            frequencies in Hz below Nyquist (``fs / 2``).
        t0_s: Timestamp in seconds of sample index ``0`` of ``field``
            (default ``0.0``; set e.g. ``-0.5`` for pre-stimulus epochs).
        n_cycles: Morlet wavelet cycle count (positive scalar or 1-D sequence
            matching ``freqs_hz``; default ``5.0``).
        exclude_coi: If ``True`` (default), exclude spikes whose bracketing
            samples fall inside the wavelet cone of influence (zero-padded
            edges).
        coi_sigma: Passed through to :func:`jnwb.complex_tfr`. ``None``
            (default) derives the exact kernel half-width from ``cutoff_sigma``.
        n_surrogates: Number of surrogate null draws (``0`` skips significance
            testing; required keyword argument).
        surrogate_method: ``"circular_shift"`` (default) or ``"trial_shuffle"``
            (requires >= 2 trials).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None``
            for fresh OS entropy. Reproducible via ``result.seed_entropy``.

    Returns:
        :class:`SpikeFieldCouplingResult` with per-frequency ``ppc0``,
        ``ppc1``, ``ppc2``, ``plv``, ``preferred_phase_rad``, ``rayleigh_z``,
        ``rayleigh_p``, spike/trial counts, and optional surrogate ``p_values``
        and BH-FDR ``q_values``.

    Raises:
        ValueError: On invalid shapes, boolean/complex/non-finite inputs,
            invalid ``fs``/``freqs_hz``/``n_cycles``/``t0_s``/``exclude_coi``,
            invalid ``surrogate_method``, or ``"trial_shuffle"`` with < 2
            trials.
        TypeError: On invalid ``rng`` type or omitted ``n_surrogates``.
        IndexError: Propagated from :func:`jnwb.complex_tfr` on invalid time
            axis indexing.

    References:
        Vinck, M., van Wingerden, M., Womelsdorf, T., Fries, P., & Pennartz,
        C. M. A. (2010). The pairwise phase consistency: a bias-free measure of
        rhythmic neuronal synchronization. *NeuroImage*, 51(1), 112-122.
        doi:10.1016/j.neuroimage.2010.01.073

        Vinck, M., Battaglia, F. P., Womelsdorf, T., & Pennartz, C. M. A.
        (2012). Improved measures of phase-coupling between spikes and the
        Local Field Potential. *Journal of Computational Neuroscience*, 33(1),
        53-75. doi:10.1007/s10827-011-0374-4

        Torrence, C., & Compo, G. P. (1998). A practical guide to wavelet
        analysis. *Bulletin of the American Meteorological Society*, 79(1),
        61-78. doi:10.1175/1520-0477(1998)079<0061:APGTWA>2.0.CO;2

        Berens, P. (2009). CircStat: a MATLAB toolbox for circular statistics.
        *Journal of Statistical Software*, 31(10). doi:10.18637/jss.v031.i10

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal
        of the Royal Statistical Society Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    from .tfr import complex_tfr

    func_name = "spike_field_coupling"
    field_2d, is_1d = _validate_field(field, func_name)
    n_trials, n_times = field_2d.shape
    spike_list = _validate_spike_list(spike_times, n_trials, is_1d, func_name)
    fs_val, t0_val, excl_coi, n_surr = _validate_sfc_scalars(
        fs, t0_s, exclude_coi, n_surrogates, surrogate_method, n_trials, is_1d, func_name
    )

    gen, seed_entropy = recorded_rng(rng, func_name)
    field_norm, is_flat = _normalize_field_for_tfr(field_2d)

    tfr = complex_tfr(
        field_norm,
        fs=fs_val,
        freqs_hz=freqs_hz,
        n_cycles=n_cycles,
        time_axis=-1,
        coi_sigma=coi_sigma,
    )
    freqs_out = np.asarray(tfr.freqs, dtype=np.float64)
    n_freqs = freqs_out.size
    coi_2d = np.asarray(tfr.coi_mask[0], dtype=bool)
    unit_phasors = _extract_unit_phasors(tfr.z, is_flat)

    positions, n_spikes_total, n_spikes_outside = _prepare_spike_positions(
        spike_list, t0_val, fs_val, n_times
    )

    ppc0 = np.full(n_freqs, np.nan, dtype=np.float64)
    ppc1 = np.full(n_freqs, np.nan, dtype=np.float64)
    ppc2 = np.full(n_freqs, np.nan, dtype=np.float64)
    plv = np.full(n_freqs, np.nan, dtype=np.float64)
    pref_phase = np.full(n_freqs, np.nan, dtype=np.float64)
    ray_z = np.full(n_freqs, np.nan, dtype=np.float64)
    ray_p = np.full(n_freqs, np.nan, dtype=np.float64)
    n_spk_freq = np.zeros(n_freqs, dtype=np.int64)
    n_act_freq = np.zeros(n_freqs, dtype=np.int64)
    coi_excl_freq = np.zeros(n_freqs, dtype=np.int64)
    low_amp_freq = np.zeros(n_freqs, dtype=np.int64)

    for fi in range(n_freqs):
        coi_row = coi_2d[fi] if excl_coi else None
        trial_phasors: List[np.ndarray] = []
        for tr in range(n_trials):
            i0, i1, alpha = positions[tr]
            ph, n_coi, n_low = _interpolate_trial_phasors(
                unit_phasors[tr, fi], i0, i1, alpha, coi_row
            )
            coi_excl_freq[fi] += n_coi
            low_amp_freq[fi] += n_low
            trial_phasors.append(ph)
        scores = _score_frequency_from_trials(trial_phasors, is_1d)
        ppc0[fi] = scores["ppc0"]
        ppc1[fi] = scores["ppc1"]
        ppc2[fi] = scores["ppc2"]
        plv[fi] = scores["plv"]
        pref_phase[fi] = scores["preferred_phase_rad"]
        ray_z[fi] = scores["rayleigh_z"]
        ray_p[fi] = scores["rayleigh_p"]
        n_spk_freq[fi] = int(scores["n_spikes"])
        n_act_freq[fi] = int(scores["n_active_trials"])

    use_ppc1 = (not is_1d) and (n_trials >= 2)
    surr_metric = "ppc1" if use_ppc1 else "ppc0"
    obs_stat = ppc1 if use_ppc1 else ppc0

    p_values: Optional[np.ndarray] = None
    q_values: Optional[np.ndarray] = None
    surr_mean: Optional[np.ndarray] = None
    surr_std: Optional[np.ndarray] = None
    n_valid_surr: Optional[List[int]] = None
    if n_surr > 0:
        p_values, q_values, surr_mean, surr_std, n_valid_surr = _run_sfc_surrogates(
            unit_phasors,
            positions,
            coi_2d if excl_coi else None,
            obs_stat,
            use_ppc1,
            surrogate_method,
            n_surr,
            gen,
        )

    diagnostics: Dict[str, Any] = {
        "is_1d_input": is_1d,
        "flat_field": is_flat,
        "n_spikes_input": int(n_spikes_total),
        "n_spikes_outside_window": int(n_spikes_outside),
        "n_spikes_excluded_coi_per_freq": coi_excl_freq.tolist(),
        "n_spikes_low_amplitude_per_freq": low_amp_freq.tolist(),
        "coi_valid_samples_per_freq": np.sum(coi_2d, axis=1).astype(int).tolist(),
        "n_valid_surrogates_per_freq": n_valid_surr,
    }
    params: Dict[str, Any] = {
        "fs": fs_val,
        "t0_s": t0_val,
        "n_cycles": np.asarray(tfr.n_cycles, dtype=np.float64).tolist(),
        "exclude_coi": excl_coi,
        "coi_sigma": coi_sigma,
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method,
        "surrogate_metric": surr_metric,
        "surrogate_seed_entropy": int(seed_entropy),
    }
    return SpikeFieldCouplingResult(
        freqs_hz=freqs_out,
        ppc0=ppc0,
        ppc1=ppc1,
        ppc2=ppc2,
        plv=plv,
        preferred_phase_rad=pref_phase,
        rayleigh_z=ray_z,
        rayleigh_p=ray_p,
        n_spikes_per_freq=n_spk_freq,
        n_active_trials_per_freq=n_act_freq,
        p_values=p_values,
        q_values=q_values,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_trials=n_trials,
        n_times=n_times,
        params=params,
        diagnostics=diagnostics,
    )


from copy import deepcopy as _ccg_deepcopy  # noqa: E402

from ._ccg import (  # noqa: E402
    _count_ccg_trials,
    _exact_interval_jitter_expected,
    _run_ccg_jitter_surrogates,
    _validate_ccg_options,
    _validate_spike_input,
)


@_hmm_dataclass
class CrossCorrelogramResult(_HMMDictAccessMixin):
    """Result of :func:`cross_correlogram`.

    Attributes:
        lags_ms: Symmetric bin centers in milliseconds ``[-max_lag_ms, ..., +max_lag_ms]``
            where positive lags denote ``source`` firing before ``target``
            (``tau = t_target - t_source > 0``), shape ``(2 * n_half + 1,)``.
        raw_counts: Raw coincidence counts per lag bin summed across trials,
            shape ``(n_bins,)``.
        jitter_expected_counts: Exact analytical expected coincidence counts under
            uniform disjoint-interval jitter (Amarasingham et al., 2012), or ``None``
            when ``jitter_ms=None``.
        corrected_counts: Jitter-subtracted excess coincidence counts
            ``raw_counts - jitter_expected_counts`` (equals ``raw_counts`` when
            ``jitter_ms=None``), shape ``(n_bins,)``.
        ccg_raw: Normalized raw cross-correlogram (by ``geometric_mean``,
            ``source_rate``, or ``counts``), shape ``(n_bins,)``.
        ccg_jitter_mean: Normalized analytical interval-jitter baseline, or
            ``None`` when ``jitter_ms=None``.
        ccg_corrected: Normalized jitter-corrected cross-correlogram, shape
            ``(n_bins,)``.
        peak_lag_ms: Lag (ms) of maximum ``ccg_corrected`` (ties broken toward the
            smallest lag; ``NaN`` if empty).
        peak_value: Maximum value of ``ccg_corrected`` (``NaN`` if empty).
        trough_lag_ms: Lag (ms) of minimum ``ccg_corrected`` (ties broken toward
            the smallest lag; ``NaN`` if empty).
        trough_value: Minimum value of ``ccg_corrected`` (``NaN`` if empty).
        asymmetry_index: Signed directional lag asymmetry over nonzero lags,
            ``(sum(ccg_corrected[lags > 0]) - sum(ccg_corrected[lags < 0])) /
            (sum(|ccg_corrected[lags > 0]|) + sum(|ccg_corrected[lags < 0]|))``
            in ``[-1, 1]`` (lag ``0`` excluded; ``NaN`` if denominator is zero or
            empty). Positive values indicate ``source`` leading ``target`` for
            positive (excitatory) excess and invert sign for negative (inhibitory)
            excess.
        p_excitatory: Pointwise one-sided (``"greater"``) Phipson-Smyth p-values
            across lags when ``n_surrogates > 0``, else ``None``.
        p_inhibitory: Pointwise one-sided (``"less"``) Phipson-Smyth p-values
            across lags when ``n_surrogates > 0``, else ``None``.
        q_excitatory: BH-FDR adjusted excitatory q-values across the ``n_bins``
            lags when ``n_surrogates > 0``, else ``None``.
        q_inhibitory: BH-FDR adjusted inhibitory q-values across the ``n_bins``
            lags when ``n_surrogates > 0``, else ``None``.
        p_global_excitatory: One-sided family-wise error controlled global
            max-statistic p-value across all lags (Fujisawa et al., 2008) when
            ``n_surrogates > 0``, else ``None``. Checking both one-sided global
            p-values at ``alpha`` gives two-sided FWER up to ``2 * alpha``; compare
            each against ``alpha / 2`` for two-sided FWER control at ``alpha``.
        p_global_inhibitory: One-sided family-wise error controlled global
            min-statistic p-value across all lags when ``n_surrogates > 0``, else
            ``None``.
        global_upper_band: Empirical ``1 - alpha / 2`` quantile of surrogate global
            maximum normalized excess (two-sided simultaneous upper band at level
            ``alpha``; Fujisawa et al., 2008) when ``n_surrogates > 0``, else
            ``None``. Linear quantile interpolation at small ``n_surrogates``
            (``n_surrogates < 2 / alpha - 1``) can sit below the empirical maximum
            even when the Phipson-Smyth p-value floor exceeds ``alpha / 2``.
        global_lower_band: Empirical ``alpha / 2`` quantile of surrogate global
            minimum normalized excess (two-sided simultaneous lower band at level
            ``alpha``) when ``n_surrogates > 0``, else ``None``.
        surrogate_std: Normalized sample SD of surrogate excess per bin (``NaN``
            when ``n_surrogates < 2``) when ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing jitter surrogates when passed
            back as ``rng=``.
        n_source_spikes: Total source spike count across all trials.
        n_target_spikes: Total target spike count across all trials.
        n_trials: Number of trials.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Normalization factor, jitter-window metadata, and empty-train flags.
    """

    lags_ms: np.ndarray
    raw_counts: np.ndarray
    jitter_expected_counts: Optional[np.ndarray]
    corrected_counts: np.ndarray
    ccg_raw: np.ndarray
    ccg_jitter_mean: Optional[np.ndarray]
    ccg_corrected: np.ndarray
    peak_lag_ms: float
    peak_value: float
    trough_lag_ms: float
    trough_value: float
    asymmetry_index: float
    p_excitatory: Optional[np.ndarray]
    p_inhibitory: Optional[np.ndarray]
    q_excitatory: Optional[np.ndarray]
    q_inhibitory: Optional[np.ndarray]
    p_global_excitatory: Optional[float]
    p_global_inhibitory: Optional[float]
    global_upper_band: Optional[float]
    global_lower_band: Optional[float]
    surrogate_std: Optional[np.ndarray]
    seed_entropy: int
    n_source_spikes: int
    n_target_spikes: int
    n_trials: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lags_ms": self.lags_ms.tolist(),
            "raw_counts": self.raw_counts.tolist(),
            "jitter_expected_counts": (
                None if self.jitter_expected_counts is None else self.jitter_expected_counts.tolist()
            ),
            "corrected_counts": self.corrected_counts.tolist(),
            "ccg_raw": self.ccg_raw.tolist(),
            "ccg_jitter_mean": (
                None if self.ccg_jitter_mean is None else self.ccg_jitter_mean.tolist()
            ),
            "ccg_corrected": self.ccg_corrected.tolist(),
            "peak_lag_ms": float(self.peak_lag_ms),
            "peak_value": float(self.peak_value),
            "trough_lag_ms": float(self.trough_lag_ms),
            "trough_value": float(self.trough_value),
            "asymmetry_index": float(self.asymmetry_index),
            "p_excitatory": None if self.p_excitatory is None else self.p_excitatory.tolist(),
            "p_inhibitory": None if self.p_inhibitory is None else self.p_inhibitory.tolist(),
            "q_excitatory": None if self.q_excitatory is None else self.q_excitatory.tolist(),
            "q_inhibitory": None if self.q_inhibitory is None else self.q_inhibitory.tolist(),
            "p_global_excitatory": (
                None if self.p_global_excitatory is None else float(self.p_global_excitatory)
            ),
            "p_global_inhibitory": (
                None if self.p_global_inhibitory is None else float(self.p_global_inhibitory)
            ),
            "global_upper_band": (
                None if self.global_upper_band is None else float(self.global_upper_band)
            ),
            "global_lower_band": (
                None if self.global_lower_band is None else float(self.global_lower_band)
            ),
            "surrogate_std": None if self.surrogate_std is None else self.surrogate_std.tolist(),
            "seed_entropy": int(self.seed_entropy),
            "n_source_spikes": int(self.n_source_spikes),
            "n_target_spikes": int(self.n_target_spikes),
            "n_trials": int(self.n_trials),
            "params": _ccg_deepcopy(self.params),
            "diagnostics": _ccg_deepcopy(self.diagnostics),
        }


def cross_correlogram(
    source_spikes: Any,
    target_spikes: Any,
    *,
    bin_ms: float,
    max_lag_ms: float = 50.0,
    jitter_ms: Optional[float] = 25.0,
    normalization: str = "geometric_mean",
    n_surrogates: int,
    alpha: float = 0.05,
    rng: RNGLike = DEFAULT_SEED,
) -> CrossCorrelogramResult:
    """Compute a jitter-corrected spike-train cross-correlogram (Amarasingham et al., 2012).

    Counts spike coincidences at lag ``tau = t_target - t_source`` across symmetric
    half-open bins ``[edges[k], edges[k+1])`` centered at ``0`` ms, where positive
    lags denote ``source`` firing before ``target``. When ``jitter_ms`` is given,
    subtracts the exact analytical expectation under independent uniform spike
    jitter within fixed disjoint intervals ``[m * J, (m + 1) * J)`` anchored at
    ``t = 0`` (exact piecewise-quadratic integral of the triangular lag kernel of
    ``U_2 - U_1``; Amarasingham et al., 2012), removing firing-rate co-modulation
    much slower than ``jitter_ms`` without Monte Carlo baseline noise.

    When ``n_surrogates > 0``, draws exchangeable two-train disjoint-interval
    jitter surrogates (matching the exact analytical null) to compute pointwise
    one-sided excitatory (``"greater"``) and inhibitory (``"less"``) Phipson-Smyth
    p-values, separate per-tail BH-FDR q-values across ``n_bins``, one-sided
    family-wise error controlled global max/min-statistic p-values, and two-sided
    simultaneous acceptance bands (``global_upper_band``, ``global_lower_band`` at
    the ``1 - alpha / 2`` and ``alpha / 2`` quantiles; Fujisawa et al., 2008).

    **Scientific qualifications:**
    - A sharp peak or trough on a jitter-corrected CCG indicates millisecond-scale
      functional temporal coupling (putative synaptic drive or shared fast common
      input), never proof of a monosynaptic connection on its own.
    - Two-train independent uniform interval jitter tests the conditional
      independent-given-interval-counts null; it destroys sub-``jitter_ms``
      autocorrelation, refractory periods, and burst structure in both trains,
      is anchored to the fixed ``t = 0`` interval grid (finite-sample boundary
      phase sensitivity), and calling ``cross_correlogram(s, s, ...)`` includes
      ``N`` self-coincidences at lag ``0``.
    - ``normalization="geometric_mean"`` divides by ``sqrt(N_source * N_target)``
      (Smith & Kohn, 2008) without a finite-trial triangular overlap factor
      ``theta(tau) = T - |tau|`` (because raw spike-time inputs carry no trial
      duration), matching closely when ``max_lag_ms`` is much smaller than the
      recording or trial duration.

    Args:
        source_spikes: 1-D array of source spike times in seconds, or sequence of
            1-D per-trial spike-time arrays matching ``target_spikes`` length.
        target_spikes: 1-D array of target spike times in seconds, or sequence of
            1-D per-trial spike-time arrays matching ``source_spikes`` length.
        bin_ms: Lag bin width in milliseconds (finite scalar > 0; required, no default).
        max_lag_ms: Maximum lag magnitude in milliseconds; must be an exact
            positive integer multiple of ``bin_ms`` (default ``50.0``).
        jitter_ms: Disjoint interval jitter width in milliseconds (must be
            strictly greater than ``bin_ms``; default ``25.0``), or ``None`` to
            skip jitter correction.
        normalization: Scaling applied to ``ccg_raw``, ``ccg_jitter_mean``, and
            ``ccg_corrected``: ``"geometric_mean"`` (divides by
            ``sqrt(N_source * N_target)``, dimensionless coincidences per
            geometric-mean spike; Smith & Kohn, 2008), ``"source_rate"`` (divides
            by ``N_source * bin_s``, yielding coincidences per source spike per
            second in Hz), or ``"counts"``.
        n_surrogates: Number of two-train interval-jitter surrogates (``0`` skips
            surrogate testing; required keyword argument).
        alpha: Two-sided significance level in ``(0, 1)`` for the simultaneous
            global acceptance bands (``alpha / 2`` per tail; default ``0.05``).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.

    Returns:
        :class:`CrossCorrelogramResult` with ``lags_ms``, raw/jitter/corrected
        counts and normalized curves, peak/trough summaries, ``asymmetry_index``,
        and optional pointwise + global max-statistic significance fields.

    Raises:
        ValueError: On invalid spike array shapes/dtypes/non-finite values,
            mismatched single-trial vs multi-trial layouts or trial counts,
            invalid ``bin_ms``/``max_lag_ms``/``jitter_ms``/``normalization``/
            ``n_surrogates``/``alpha``, non-integer ``max_lag_ms / bin_ms``,
            excessive bin counts or timestamp-to-jitter ratios, or
            ``n_surrogates > 0`` with ``jitter_ms=None``.
        TypeError: On invalid ``rng`` type or omitted ``bin_ms`` or ``n_surrogates``.

    References:
        Amarasingham, A., Harrison, M. T., Hatsopoulos, N. G., & Geman, S. (2012).
        Conditional modeling and the jitter method of spike resampling.
        *Journal of Neurophysiology*, 107(2), 517-531. doi:10.1152/jn.00633.2011

        Fujisawa, S., Amarasingham, A., Harrison, M. T., & Buzsáki, G. (2008).
        Behavior-dependent short-term assembly dynamics in the medial prefrontal
        cortex. *Nature Neuroscience*, 11(7), 823-833. doi:10.1038/nn.2134

        Smith, M. A., & Kohn, A. (2008). Spatial and temporal scales of neuronal
        correlation in primary visual cortex. *Journal of Neuroscience*, 28(48),
        12591-12603. doi:10.1523/JNEUROSCI.2929-08.2008

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal of
        the Royal Statistical Society Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "cross_correlogram"
    src_trials, src_is_1d = _validate_spike_input(source_spikes, "source_spikes", func_name)
    tgt_trials, tgt_is_1d = _validate_spike_input(target_spikes, "target_spikes", func_name)
    if src_is_1d != tgt_is_1d or len(src_trials) != len(tgt_trials):
        raise ValueError(
            f"{func_name}: source_spikes and target_spikes must share layout and trial count "
            f"(got {len(src_trials)} vs {len(tgt_trials)} trials)."
        )

    bin_val, max_val, n_half, jit_val, norm_name, n_surr, alpha_val = _validate_ccg_options(
        bin_ms, max_lag_ms, jitter_ms, normalization, n_surrogates, alpha, func_name
    )
    gen, seed_entropy = recorded_rng(rng, func_name)

    n_trials = len(src_trials)
    n_src = int(sum(s.size for s in src_trials))
    n_tgt = int(sum(t.size for t in tgt_trials))
    n_bins = 2 * n_half + 1
    bin_s = bin_val / 1000.0
    lags_ms = (np.arange(n_bins, dtype=np.float64) - float(n_half)) * bin_val
    edges_s = (np.arange(n_bins + 1, dtype=np.float64) - float(n_half) - 0.5) * bin_s

    raw_counts = _count_ccg_trials(src_trials, tgt_trials, edges_s).astype(np.float64)

    if jit_val is not None:
        jitter_s = jit_val / 1000.0
        jitter_expected: Optional[np.ndarray] = _exact_interval_jitter_expected(
            src_trials, tgt_trials, edges_s, jitter_s
        )
        corrected_counts = raw_counts - jitter_expected
    else:
        jitter_s = None
        jitter_expected = None
        corrected_counts = raw_counts.copy()

    empty_pair = (n_src == 0) or (n_tgt == 0)
    if norm_name == "geometric_mean":
        norm_denom = float(np.sqrt(float(n_src) * float(n_tgt)))
    elif norm_name == "source_rate":
        norm_denom = float(n_src) * bin_s
    elif norm_name == "counts":
        norm_denom = 1.0
    else:
        raise ValueError(f"{func_name}: unrecognized normalization {norm_name!r}.")

    if norm_denom > 0.0 and not empty_pair:
        norm_scale = 1.0 / norm_denom
        ccg_raw = raw_counts * norm_scale
        ccg_jit = None if jitter_expected is None else jitter_expected * norm_scale
        ccg_corr = corrected_counts * norm_scale
        peak_idx = int(np.argmax(ccg_corr))
        trough_idx = int(np.argmin(ccg_corr))
        peak_lag = float(lags_ms[peak_idx])
        peak_val = float(ccg_corr[peak_idx])
        trough_lag = float(lags_ms[trough_idx])
        trough_val = float(ccg_corr[trough_idx])
        pos_mask = lags_ms > 0.0
        neg_mask = lags_ms < 0.0
        pos_sum = float(np.sum(ccg_corr[pos_mask]))
        neg_sum = float(np.sum(ccg_corr[neg_mask]))
        abs_denom = float(np.sum(np.abs(ccg_corr[pos_mask])) + np.sum(np.abs(ccg_corr[neg_mask])))
        asym = (pos_sum - neg_sum) / abs_denom if abs_denom > 0.0 else float("nan")
    else:
        norm_scale = float("nan")
        ccg_raw = np.full(n_bins, np.nan, dtype=np.float64) if norm_name != "counts" else raw_counts.copy()
        ccg_jit = (
            None
            if jitter_expected is None
            else (np.full(n_bins, np.nan, dtype=np.float64) if norm_name != "counts" else jitter_expected.copy())
        )
        ccg_corr = np.full(n_bins, np.nan, dtype=np.float64) if norm_name != "counts" else corrected_counts.copy()
        peak_lag = float("nan")
        peak_val = float("nan")
        trough_lag = float("nan")
        trough_val = float("nan")
        asym = float("nan")

    p_exc = p_inh = q_exc = q_inh = surr_std = None
    p_glob_exc = p_glob_inh = glob_up = glob_lo = None
    if n_surr > 0 and jitter_expected is not None and jitter_s is not None:
        if not empty_pair:
            sres = _run_ccg_jitter_surrogates(
                src_trials,
                tgt_trials,
                edges_s,
                jitter_s,
                jitter_expected,
                corrected_counts,
                n_surr,
                alpha_val,
                gen,
            )
            p_exc = sres["p_excitatory"]
            p_inh = sres["p_inhibitory"]
            q_exc = sres["q_excitatory"]
            q_inh = sres["q_inhibitory"]
            p_glob_exc = sres["p_global_excitatory"]
            p_glob_inh = sres["p_global_inhibitory"]
            glob_up = float(sres["global_upper_band_counts"] * norm_scale)
            glob_lo = float(sres["global_lower_band_counts"] * norm_scale)
            surr_std = sres["surrogate_std_counts"] * norm_scale
        else:
            p_exc = np.full(n_bins, np.nan, dtype=np.float64)
            p_inh = np.full(n_bins, np.nan, dtype=np.float64)
            q_exc = np.full(n_bins, np.nan, dtype=np.float64)
            q_inh = np.full(n_bins, np.nan, dtype=np.float64)
            p_glob_exc = float("nan")
            p_glob_inh = float("nan")
            glob_up = float("nan")
            glob_lo = float("nan")
            surr_std = np.full(n_bins, np.nan, dtype=np.float64)

    diagnostics: Dict[str, Any] = {
        "is_1d_input": src_is_1d,
        "empty_pair": empty_pair,
        "n_bins": n_bins,
        "normalization_denominator": norm_denom,
    }
    params: Dict[str, Any] = {
        "bin_ms": bin_val,
        "max_lag_ms": max_val,
        "jitter_ms": jit_val,
        "normalization": norm_name,
        "n_surrogates": n_surr,
        "alpha": alpha_val,
        "surrogate_scheme": None if n_surr == 0 else "interval_jitter",
        "surrogate_seed_entropy": int(seed_entropy),
    }
    return CrossCorrelogramResult(
        lags_ms=lags_ms,
        raw_counts=raw_counts,
        jitter_expected_counts=jitter_expected,
        corrected_counts=corrected_counts,
        ccg_raw=ccg_raw,
        ccg_jitter_mean=ccg_jit,
        ccg_corrected=ccg_corr,
        peak_lag_ms=peak_lag,
        peak_value=peak_val,
        trough_lag_ms=trough_lag,
        trough_value=trough_val,
        asymmetry_index=asym,
        p_excitatory=p_exc,
        p_inhibitory=p_inh,
        q_excitatory=q_exc,
        q_inhibitory=q_inh,
        p_global_excitatory=p_glob_exc,
        p_global_inhibitory=p_glob_inh,
        global_upper_band=glob_up,
        global_lower_band=glob_lo,
        surrogate_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_source_spikes=n_src,
        n_target_spikes=n_tgt,
        n_trials=n_trials,
        params=params,
        diagnostics=diagnostics,
    )


@_hmm_dataclass
class SpikeTriggeredAverageResult(_HMMDictAccessMixin):
    """Result of :func:`spike_triggered_average`.

    Supports both attribute access (``res.sta``) and dictionary-style access
    (``res["sta"]``).

    Attributes:
        lags_ms: 1-D lag grid in milliseconds, shape ``(n_lags,)`` (negative
            lags precede the spike; positive lags follow the spike).
        sta: 1-D spike-triggered average waveform in input field units, shape
            ``(n_lags,)`` (``NaN`` if ``n_spikes_used == 0``).
        sta_sem: 1-D standard error of the mean across spike snippets
            (``ddof=1`` divided by ``sqrt(n_spikes_used)``; ``NaN`` when
            ``n_spikes_used < 2``), shape ``(n_lags,)``.
        peak_lag_ms: Lag in milliseconds of the largest ``|sta|`` excursion
            (``NaN`` when ``flat_field`` or ``n_spikes_used == 0``).
        peak_value: Signed ``sta`` value at ``peak_lag_ms`` in input field
            units (``NaN`` when ``flat_field`` or ``n_spikes_used == 0``).
        peak_to_trough: Non-negative peak-to-trough range
            ``max(sta) - min(sta)`` in input field units (``0.0`` on flat
            fields; ``NaN`` when ``n_spikes_used == 0``).
        surrogate_mean: Mean surrogate STA across surrogates, shape
            ``(n_lags,)`` (``NaN`` when ``n_surrogates == 0`` or
            ``n_spikes_used == 0``).
        surrogate_std: Standard deviation (``ddof=1``) across surrogate STAs,
            shape ``(n_lags,)`` (``NaN`` when ``n_surrogates < 2`` or
            ``n_spikes_used == 0``).
        sta_z: Pointwise z-score ``(sta - surrogate_mean) / surrogate_std``
            (``NaN`` where ``surrogate_std <= 0`` or ``n_surrogates < 2``),
            shape ``(n_lags,)``.
        p_values: Pointwise two-sided Phipson-Smyth surrogate p-values, shape
            ``(n_lags,)``.
        q_values: Benjamini-Hochberg FDR-adjusted pointwise p-values across
            lags, shape ``(n_lags,)``.
        p_global: Global max-deviation FWER p-value computed from the
            exchangeable grand-mean-centered maximum absolute excursion across
            ``{obs, surr_1, ..., surr_B}`` (``NaN`` when ``n_surrogates == 0``
            or ``n_spikes_used == 0``).
        global_upper_band: Upper simultaneous ``(1 - alpha / 2)`` acceptance
            envelope around ``surrogate_mean``, shape ``(n_lags,)``.
        global_lower_band: Lower simultaneous ``(alpha / 2)`` acceptance
            envelope around ``surrogate_mean``, shape ``(n_lags,)``.
        n_spikes_total: Total spike count supplied across all trials.
        n_spikes_used: Spikes whose full lag window fell inside the recording.
        n_spikes_excluded_edge: Spikes dropped because their window extended
            beyond recording boundaries (never zero-padded).
        n_trials: Number of trials (``1`` for 1-D ``field``).
        n_surrogates: Number of surrogates evaluated.
        flat_field: ``True`` if ``field`` is constant across all samples.
        seed_entropy: Integer seed entropy reproducing the surrogate stream via
            ``rng=result.seed_entropy``.
        params: Recorded call parameters.
    """

    lags_ms: np.ndarray
    sta: np.ndarray
    sta_sem: np.ndarray
    peak_lag_ms: float
    peak_value: float
    peak_to_trough: float
    surrogate_mean: np.ndarray
    surrogate_std: np.ndarray
    sta_z: np.ndarray
    p_values: np.ndarray
    q_values: np.ndarray
    p_global: float
    global_upper_band: np.ndarray
    global_lower_band: np.ndarray
    n_spikes_total: int
    n_spikes_used: int
    n_spikes_excluded_edge: int
    n_trials: int
    n_surrogates: int
    flat_field: bool
    seed_entropy: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "lags_ms": self.lags_ms.tolist(),
            "sta": self.sta.tolist(),
            "sta_sem": self.sta_sem.tolist(),
            "peak_lag_ms": float(self.peak_lag_ms),
            "peak_value": float(self.peak_value),
            "peak_to_trough": float(self.peak_to_trough),
            "surrogate_mean": self.surrogate_mean.tolist(),
            "surrogate_std": self.surrogate_std.tolist(),
            "sta_z": self.sta_z.tolist(),
            "p_values": self.p_values.tolist(),
            "q_values": self.q_values.tolist(),
            "p_global": float(self.p_global),
            "global_upper_band": self.global_upper_band.tolist(),
            "global_lower_band": self.global_lower_band.tolist(),
            "n_spikes_total": int(self.n_spikes_total),
            "n_spikes_used": int(self.n_spikes_used),
            "n_spikes_excluded_edge": int(self.n_spikes_excluded_edge),
            "n_trials": int(self.n_trials),
            "n_surrogates": int(self.n_surrogates),
            "flat_field": bool(self.flat_field),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
        }


def spike_triggered_average(
    spike_times: Union[np.ndarray, Any],
    field: np.ndarray,
    fs: float,
    *,
    win_ms: Tuple[float, float],
    t0_s: float = 0.0,
    baseline_ms: Optional[Tuple[float, float]] = None,
    detrend: Optional[str] = None,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    alpha: float = 0.05,
    rng: RNGLike = DEFAULT_SEED,
) -> SpikeTriggeredAverageResult:
    """Compute time-domain spike-triggered average (STA) of a continuous signal.

    Extracts continuous-time linearly interpolated snippets of ``field`` around
    each interior spike timestamp across ``win_ms`` (negative lags precede the
    spike; positive lags follow the spike), excluding spikes whose timestamp or
    full lag window falls outside the recording without zero-padding, and
    computes the spike-weighted mean ``sta`` and descriptive snippet-wise
    standard error ``sta_sem`` (treating overlapping snippets as independent;
    Fries et al., 2001; Schwartz et al., 2006).

    Works on any regularly sampled 1-D ``(n_times,)`` or trial-aligned 2-D
    ``(n_trials, n_times)`` continuous trace (LFP, EEG, MEG, CSD, firing rate,
    or behavioral signal) paired with spike timestamps in seconds. Note that
    with ``detrend=None`` and ``baseline_ms=None``, ``peak_lag_ms`` and
    ``peak_value`` (``argmax(|sta|)``) reflect any DC offset in ``field``.

    **Surrogate nulls and evoked-response qualification:**
    - ``surrogate_method="circular_shift"`` applies integer-sample circular
      shifts to interior spike timestamps independently within each trial's
      valid interior interval, preserving exact spike counts, sub-sample
      interpolation offsets, inter-spike intervals (modulo one wrap), and the
      untouched continuous field. It tests total spike-field locking (evoked
      plus induced) against a stationary time-shift null (note that a strictly
      periodic spike train on a strictly periodic sinusoid of the same
      frequency whose period divides the valid span remains amplitude-matched
      under every shift; on a single short 1-D trace where ``win_ms`` or field
      autocorrelation spans a noticeable fraction of the recording, uniform
      shifts occasionally land near zero and reduce ``p_global`` power while
      preserving exact null calibration).
    - ``surrogate_method="trial_shuffle"`` (requires 2-D ``field`` with
      ``n_trials >= 2``) uniformly permutes trial indices of ``field`` relative
      to ``spike_times``, preserving both the stimulus-locked firing-rate PSTH
      and the stimulus-locked field ERP. ``surrogate_mean`` captures the
      stimulus-locked baseline while ``p_global`` and ``p_values`` test
      specifically for trial-by-trial induced spike-field coupling (slow
      across-trial excitability co-modulation can still reject this null).

    **Multiple testing:** Adjacent STA lags are strongly autocorrelated;
    ``q_values`` applies Benjamini-Hochberg FDR (which assumes independence or
    PRDS across lags), whereas ``p_global`` provides exact finite-sample FWER
    control via the exchangeable grand-mean-centered maximum absolute excursion
    across ``{obs, surr_1, ..., surr_B}``. ``global_upper_band`` and
    ``global_lower_band`` report two-sided (``alpha / 2`` per tail)
    simultaneous acceptance envelopes centered on ``surrogate_mean``.

    Args:
        spike_times: 1-D spike timestamps in seconds (for 1-D ``field``) or
            sequence of ``n_trials`` 1-D arrays (for 2-D ``field``).
        field: 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)`` finite real
            continuous signal.
        fs: Sampling rate of ``field`` in Hz (strictly positive finite scalar).
        win_ms: Required ``(start_ms, end_ms)`` lag window around each spike
            in milliseconds, with ``start_ms < end_ms``.
        t0_s: Timestamp in seconds of ``field[..., 0]`` (default ``0.0``).
        baseline_ms: Optional ``(b_start_ms, b_end_ms)`` window inside
            ``win_ms`` subtracted from each snippet before averaging (mutually
            exclusive with ``detrend="constant"``).
        detrend: Optional per-snippet offset removal: ``None`` (default) or
            ``"constant"`` (subtracts each snippet's full-window mean).
        n_surrogates: Number of surrogate draws (``0`` skips surrogate testing;
            required keyword).
        surrogate_method: ``"circular_shift"`` (default) or ``"trial_shuffle"``.
        alpha: Two-sided simultaneous band error rate in ``(0, 1)`` (default
            ``0.05``).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.

    Returns:
        :class:`SpikeTriggeredAverageResult` with ``lags_ms``, ``sta``,
        ``sta_sem``, peak/range summaries, and optional surrogate significance
        and simultaneous acceptance bands.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite inputs, shape
            mismatches, invalid ``fs``/``t0_s``/``win_ms``/``baseline_ms``/
            ``detrend``/``n_surrogates``/``surrogate_method``/``alpha``, or
            ``"trial_shuffle"`` on fewer than 2 trials.
        TypeError: On omitted ``win_ms``/``n_surrogates`` or invalid ``rng``.

    References:
        Fries, P., Reynolds, J. H., Rorie, A. E., & Desimone, R. (2001).
        Modulation of oscillatory neuronal synchronization by selective visual
        attention. *Science*, 291(5508), 1560-1563.
        doi:10.1126/science.1055465

        Schwartz, O., Pillow, J. W., Rust, N. C., & Simoncelli, E. P. (2006).
        Spike-triggered neural characterization. *Journal of Vision*, 6(4),
        484-507. doi:10.1167/6.4.13

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal of
        the Royal Statistical Society: Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    from ._sta import (
        _compute_sta_mean_and_sem,
        _extract_valid_spike_positions,
        _run_sta_surrogates,
        _validate_sta_inputs,
    )

    func_name = "spike_triggered_average"
    cfg = _validate_sta_inputs(
        spike_times,
        field,
        fs,
        win_ms,
        t0_s,
        baseline_ms,
        detrend,
        n_surrogates,
        surrogate_method,
        alpha,
        func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)

    field_2d = cfg["field_2d"]
    n_trials, n_times = field_2d.shape
    lags_samples = cfg["lags_samples"]
    lags_ms = cfg["lags_ms"]
    n_lags = int(lags_ms.size)
    n_surr = int(cfg["n_surrogates"])
    detrend_mode = cfg["detrend"]
    base_mask = cfg["base_mask"]

    valid_u, n_total, n_used, i_min, i_max = _extract_valid_spike_positions(
        cfg["spike_list"], n_times, cfg["fs"], cfg["t0_s"], cfg["i_start"], cfg["i_end"]
    )
    n_excl = n_total - n_used
    first_val = float(field_2d.flat[0])
    flat_field = bool(np.all(field_2d == first_val))

    params: Dict[str, Any] = {
        "fs": cfg["fs"],
        "t0_s": cfg["t0_s"],
        "win_ms": cfg["win_ms"],
        "baseline_ms": cfg["baseline_ms"],
        "detrend": detrend_mode,
        "n_surrogates": n_surr,
        "surrogate_method": cfg["surrogate_method"],
        "surrogate_scheme": None if n_surr == 0 else cfg["surrogate_method"],
        "surrogate_seed_entropy": int(seed_entropy),
        "alpha": cfg["alpha"],
    }

    nan_vec = lambda: np.full(n_lags, np.nan, dtype=np.float64)

    if n_used == 0:
        return SpikeTriggeredAverageResult(
            lags_ms=lags_ms,
            sta=nan_vec(),
            sta_sem=nan_vec(),
            peak_lag_ms=float("nan"),
            peak_value=float("nan"),
            peak_to_trough=float("nan"),
            surrogate_mean=nan_vec(),
            surrogate_std=nan_vec(),
            sta_z=nan_vec(),
            p_values=nan_vec(),
            q_values=nan_vec(),
            p_global=float("nan"),
            global_upper_band=nan_vec(),
            global_lower_band=nan_vec(),
            n_spikes_total=n_total,
            n_spikes_used=0,
            n_spikes_excluded_edge=n_excl,
            n_trials=n_trials,
            n_surrogates=n_surr,
            flat_field=flat_field,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    if flat_field:
        const_out = 0.0 if (detrend_mode == "constant" or base_mask is not None) else first_val
        sta = np.full(n_lags, const_out, dtype=np.float64)
        sta_sem = np.zeros(n_lags, dtype=np.float64) if n_used >= 2 else nan_vec()
        surr_mean = np.full(n_lags, const_out, dtype=np.float64) if n_surr > 0 else nan_vec()
        surr_std = np.zeros(n_lags, dtype=np.float64) if n_surr >= 2 else nan_vec()
        p_vals = np.ones(n_lags, dtype=np.float64) if n_surr > 0 else nan_vec()
        q_vals = np.ones(n_lags, dtype=np.float64) if n_surr > 0 else nan_vec()
        p_glob = 1.0 if n_surr > 0 else float("nan")
        band = np.full(n_lags, const_out, dtype=np.float64) if n_surr > 0 else nan_vec()
        return SpikeTriggeredAverageResult(
            lags_ms=lags_ms,
            sta=sta,
            sta_sem=sta_sem,
            peak_lag_ms=float("nan"),
            peak_value=float("nan"),
            peak_to_trough=0.0,
            surrogate_mean=surr_mean,
            surrogate_std=surr_std,
            sta_z=nan_vec(),
            p_values=p_vals,
            q_values=q_vals,
            p_global=p_glob,
            global_upper_band=band.copy(),
            global_lower_band=band.copy(),
            n_spikes_total=n_total,
            n_spikes_used=n_used,
            n_spikes_excluded_edge=n_excl,
            n_trials=n_trials,
            n_surrogates=n_surr,
            flat_field=True,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    # Pre-scale to [-1, 1] before parallel variance and surrogates so uniform extreme scales
    # (1e-300..1e300) do not underflow or overflow; remove global mean first when per-snippet
    # constant/baseline subtraction is enabled so large DC offsets do not cancel in sums.
    scale = float(np.max(np.abs(field_2d)))
    field_scaled = field_2d / scale
    if detrend_mode == "constant" or base_mask is not None:
        field_scaled = field_scaled - float(np.mean(field_scaled))
    sta_scaled, sem_scaled = _compute_sta_mean_and_sem(
        field_scaled, valid_u, lags_samples, detrend_mode, base_mask
    )
    sta = sta_scaled * scale
    sta_sem = sem_scaled * scale

    peak_idx = int(np.argmax(np.abs(sta_scaled)))
    peak_lag_ms = float(lags_ms[peak_idx])
    peak_value = float(sta[peak_idx])
    peak_to_trough = float((np.max(sta_scaled) - np.min(sta_scaled)) * scale)

    if n_surr > 0:
        sres = _run_sta_surrogates(
            field_scaled=field_scaled,
            valid_u=valid_u,
            lags_samples=lags_samples,
            detrend=detrend_mode,
            base_mask=base_mask,
            n_used=n_used,
            i_min=i_min,
            i_max=i_max,
            surrogate_method=cfg["surrogate_method"],
            n_surr=n_surr,
            alpha=cfg["alpha"],
            gen=gen,
        )
        surr_mean = sres["surrogate_mean_scaled"] * scale
        surr_std = sres["surrogate_std_scaled"] * scale
        sta_z = sres["sta_z"]
        p_vals = sres["p_values"]
        q_vals = sres["q_values"]
        p_glob = sres["p_global"]
        glob_up = sres["global_upper_scaled"] * scale
        glob_lo = sres["global_lower_scaled"] * scale
    else:
        surr_mean = nan_vec()
        surr_std = nan_vec()
        sta_z = nan_vec()
        p_vals = nan_vec()
        q_vals = nan_vec()
        p_glob = float("nan")
        glob_up = nan_vec()
        glob_lo = nan_vec()

    return SpikeTriggeredAverageResult(
        lags_ms=lags_ms,
        sta=sta,
        sta_sem=sta_sem,
        peak_lag_ms=peak_lag_ms,
        peak_value=peak_value,
        peak_to_trough=peak_to_trough,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        sta_z=sta_z,
        p_values=p_vals,
        q_values=q_vals,
        p_global=p_glob,
        global_upper_band=glob_up,
        global_lower_band=glob_lo,
        n_spikes_total=n_total,
        n_spikes_used=n_used,
        n_spikes_excluded_edge=n_excl,
        n_trials=n_trials,
        n_surrogates=n_surr,
        flat_field=False,
        seed_entropy=int(seed_entropy),
        params=params,
    )


@_hmm_dataclass
class SpikeTrainDistanceResult(_HMMDictAccessMixin):
    r"""Result of :func:`spike_train_distance`.

    Supports both attribute access (``res.distance_matrix``) and dictionary-style
    access (``res["distance_matrix"]``).

    Attributes:
        distance: Exact distance between ``trains`` and ``other`` when called in
            pair mode (``other is not None``): scalar ``float`` for a single
            scale or 1-D ``(n_scales,)`` array for a sequence of scales; ``None``
            in collection mode (``other is None``).
        distance_matrix: Symmetric pairwise distance matrix of shape
            ``(n_trains, n_trains)`` for a scalar scale or
            ``(n_scales, n_trains, n_trains)`` for a sequence of scales, with
            exact ``0.0`` diagonal.
        condensed: Upper-triangle condensed pairwise distances matching
            ``scipy.spatial.distance.squareform``, shape ``(n_pairs,)`` or
            ``(n_scales, n_pairs)`` where ``n_pairs = n_trains * (n_trains - 1) // 2``.
        method: Metric name (``'victor_purpura'`` or ``'van_rossum'``).
        scales: 1-D ``float64`` array of evaluated cost parameters ``q_hz``
            (:math:`\mathrm{s}^{-1}`) or kernel time constants ``tau_s``
            (:math:`\mathrm{s}`).
        n_trains: Number of input spike trains (``2`` in pair mode, ``M >= 2``
            in collection mode).
        spike_counts: 1-D ``int64`` array of spike counts per input train, shape
            ``(n_trains,)``.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    distance: Optional[Union[float, np.ndarray]]
    distance_matrix: np.ndarray
    condensed: np.ndarray
    method: str
    scales: np.ndarray
    n_trains: int
    spike_counts: np.ndarray
    params: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        if self.distance is None:
            dist_val: Any = None
        elif isinstance(self.distance, np.ndarray):
            dist_val = self.distance.tolist()
        else:
            dist_val = float(self.distance)
        return {
            "distance": dist_val,
            "distance_matrix": self.distance_matrix.tolist(),
            "condensed": self.condensed.tolist(),
            "method": str(self.method),
            "scales": self.scales.tolist(),
            "n_trains": int(self.n_trains),
            "spike_counts": self.spike_counts.tolist(),
            "params": {k: list(v) if isinstance(v, list) else v for k, v in self.params.items()},
        }


def spike_train_distance(
    trains: Any,
    other: Any = None,
    *,
    method: str,
    q_hz: Any = None,
    tau_s: Any = None,
) -> SpikeTrainDistanceResult:
    r"""Compute exact Victor-Purpura or van Rossum spike-train metric distances.

    Evaluates a true mathematical metric on spike-time trains in seconds,
    interpolating continuously between pure spike-count (rate) coding and
    millisecond-precision temporal coding:

    - **Victor-Purpura** (``method='victor_purpura'``, Victor & Purpura, 1997):
      minimum edit cost transforming train :math:`A` into :math:`B` by inserting
      or deleting spikes (cost ``1``) or shifting a spike by :math:`|\Delta t|`
      (cost ``q_hz * |dt|``, where ``q_hz >= 0`` is in :math:`\mathrm{s}^{-1}`).
      ``q_hz = 0`` yields exact spike-count difference :math:`||A| - |B||`;
      large ``q_hz`` approaches :math:`|A| + |B| - 2 \cdot n_{\text{coincident}}`.
    - **van Rossum** (``method='van_rossum'``, van Rossum, 2001): exact
      continuous-time :math:`L^2` distance between causally filtered traces
      :math:`f_A(t) = \sum_i H(t - a_i) e^{-(t - a_i)/\tau}` using van Rossum's
      original :math:`1/\tau` normalization:

      .. math::

          D_{\mathrm{vR}}(A, B; \tau) = \sqrt{\frac{1}{\tau}
          \int_{-\infty}^{\infty} \bigl(f_A(t) - f_B(t)\bigr)^2 \, dt}

      computed without time discretization or catastrophic cancellation via
      exact piecewise-exponential integration over merged spike times. Under
      this normalization, a single spike versus an empty train has distance
      :math:`1/\sqrt{2}` and two widely separated single spikes have distance
      :math:`1` (packages that normalize single-spike vs empty to ``1`` scale
      this value by :math:`\sqrt{2}`).

    Args:
        trains: In pair mode (``other is not None``), a 1-D real numeric array
            of spike times in seconds (may be empty or unsorted; duplicates are
            preserved). In collection mode (``other is None``), a list/tuple of
            ``M >= 2`` 1-D spike trains (ragged lengths allowed) or a 2-D
            ``(M, N)`` numeric array.
        other: Optional second 1-D spike-time array (seconds) for pair mode.
        method: Required metric name: ``'victor_purpura'`` or ``'van_rossum'``.
        q_hz: Required for ``method='victor_purpura'``: non-negative finite
            shift cost in :math:`\mathrm{s}^{-1}` (scalar or non-empty 1-D
            sequence for multi-scale sweeps). Must be ``None`` for
            ``'van_rossum'``.
        tau_s: Required for ``method='van_rossum'``: strictly positive finite
            exponential decay time constant in seconds (scalar or non-empty 1-D
            sequence). Must be ``None`` for ``'victor_purpura'``.

    Returns:
        :class:`SpikeTrainDistanceResult` with ``distance`` (pair mode),
        symmetric ``distance_matrix``, ``condensed`` upper-triangle vector,
        ``scales``, ``n_trains``, and ``spike_counts``.

    Raises:
        ValueError: On unsupported ``method``, missing or mismatched
            ``q_hz``/``tau_s``, negative/non-positive/non-finite scale values,
            or invalid/non-finite/boolean/complex/masked spike-train inputs.

    References:
        Victor, J. D., & Purpura, K. P. (1997). Metric-space analysis of spike
        trains: theory, algorithms and application. *Network: Computation in
        Neural Systems*, 8(2), 127-164. doi:10.1088/0954-898X/8/2/003

        van Rossum, M. C. W. (2001). A novel spike distance. *Neural
        Computation*, 13(4), 751-763. doi:10.1162/089976601300014321
    """
    from ._spike_dist import _compute_spike_train_distance, _validate_spike_distance_inputs

    func_name = "spike_train_distance"
    cfg = _validate_spike_distance_inputs(trains, other, method, q_hz, tau_s, func_name)
    out = _compute_spike_train_distance(cfg)

    scales_list = [float(s) for s in out["scales"].tolist()]
    scale_record: Any = scales_list if cfg["is_multi_scale"] else scales_list[0]
    params: Dict[str, Any] = {
        "method": cfg["method"],
        "q_hz": scale_record if cfg["method"] == "victor_purpura" else None,
        "tau_s": scale_record if cfg["method"] == "van_rossum" else None,
        "scale_unit": "Hz" if cfg["method"] == "victor_purpura" else "s",
    }
    return SpikeTrainDistanceResult(
        distance=out["distance"],
        distance_matrix=out["distance_matrix"],
        condensed=out["condensed"],
        method=out["method"],
        scales=out["scales"],
        n_trains=out["n_trains"],
        spike_counts=out["spike_counts"],
        params=params,
    )


@_hmm_dataclass
class PopulationCouplingResult(_HMMDictAccessMixin):
    """Result of :func:`population_coupling` (Okun et al., 2015).

    Supports both attribute access (``res.coupling``) and dictionary-style
    access (``res["coupling"]``).

    Attributes:
        coupling: Zero-lag spike-triggered mean-subtracted leave-one-out
            population rate (``stPR(0)``) per unit, shape ``(n_units,)``, in
            leave-one-out population spikes/s (Hz). ``NaN`` for silent units.
        stpr: Lag-resolved spike-triggered mean-subtracted leave-one-out
            population rate per unit, shape ``(n_units, n_lags)``, in Hz.
        lags_ms: Symmetric time-lag axis in milliseconds, shape ``(n_lags,)``,
            always containing ``0.0`` at the center index. Positive lag means
            population rate peaks after the trigger neuron fires.
        peak_coupling: Maximum value of ``stpr`` across ``lags_ms`` per unit,
            shape ``(n_units,)`` (``NaN`` for silent units).
        peak_lag_ms: Time lag (ms) of ``peak_coupling`` per unit, shape
            ``(n_units,)`` (``NaN`` for silent units or flat multi-lag curves;
            ``0.0`` when ``max_lag_ms == 0.0`` for active units).
        correlation: Zero-lag Pearson correlation between each unit's smoothed
            rate and its leave-one-out smoothed population rate, shape
            ``(n_units,)`` (``NaN`` if either trace is constant).
        spike_counts: Total activity weight (spike count) per unit across all
            trials and bins, shape ``(n_units,)``.
        mean_rates_hz: Mean firing rate per unit across the full recording
            duration (Hz), shape ``(n_units,)``.
        surrogate_mean: Mean zero-lag ``coupling`` across surrogates, shape
            ``(n_units,)``, or ``None`` when ``n_surrogates == 0``.
        surrogate_std: Sample SD (``ddof=1``) of zero-lag surrogate coupling,
            shape ``(n_units,)`` (``NaN`` when ``n_surrogates < 2``), or
            ``None`` when ``n_surrogates == 0``.
        excess_coupling: ``coupling - surrogate_mean`` per unit, shape
            ``(n_units,)``, or ``None`` when ``n_surrogates == 0``. Under
            ``surrogate_method='trial_shuffle'``, removes shared stimulus-locked
            PSTH co-modulation to isolate trial-to-trial co-fluctuation.
        z_scores: Standardized zero-lag coupling
            ``(coupling - surrogate_mean) / surrogate_std``, shape
            ``(n_units,)``, or ``None`` when ``n_surrogates == 0``.
        p_values: Two-sided exchangeable Phipson-Smyth permutation p-values
            around the pooled mean, shape ``(n_units,)``, or ``None`` when
            ``n_surrogates == 0``.
        p_positive: One-sided upper-tail Phipson-Smyth p-values testing
            positive coupling, shape ``(n_units,)``, or ``None`` when
            ``n_surrogates == 0``.
        q_values: Benjamini-Hochberg FDR-adjusted two-sided q-values across
            active units (via :func:`jnwb.statistics.fdr_correct`), shape
            ``(n_units,)``, or ``None`` when ``n_surrogates == 0``.
        n_units: Number of units in the population.
        n_trials: Number of trials (``1`` for 2-D continuous input).
        n_bins: Number of time bins per trial.
        n_surrogates: Number of surrogate draws performed.
        surrogate_method: Surrogate scheme name (``'circular_shift'`` or
            ``'trial_shuffle'``).
        seed_entropy: Integer RNG seed entropy recorded for reproducibility.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    coupling: np.ndarray
    stpr: np.ndarray
    lags_ms: np.ndarray
    peak_coupling: np.ndarray
    peak_lag_ms: np.ndarray
    correlation: np.ndarray
    spike_counts: np.ndarray
    mean_rates_hz: np.ndarray
    surrogate_mean: Optional[np.ndarray]
    surrogate_std: Optional[np.ndarray]
    excess_coupling: Optional[np.ndarray]
    z_scores: Optional[np.ndarray]
    p_values: Optional[np.ndarray]
    p_positive: Optional[np.ndarray]
    q_values: Optional[np.ndarray]
    n_units: int
    n_trials: int
    n_bins: int
    n_surrogates: int
    surrogate_method: str
    seed_entropy: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""

        def _opt_list(arr: Optional[np.ndarray]) -> Any:
            return None if arr is None else arr.tolist()

        return {
            "coupling": self.coupling.tolist(),
            "stpr": self.stpr.tolist(),
            "lags_ms": self.lags_ms.tolist(),
            "peak_coupling": self.peak_coupling.tolist(),
            "peak_lag_ms": self.peak_lag_ms.tolist(),
            "correlation": self.correlation.tolist(),
            "spike_counts": self.spike_counts.tolist(),
            "mean_rates_hz": self.mean_rates_hz.tolist(),
            "surrogate_mean": _opt_list(self.surrogate_mean),
            "surrogate_std": _opt_list(self.surrogate_std),
            "excess_coupling": _opt_list(self.excess_coupling),
            "z_scores": _opt_list(self.z_scores),
            "p_values": _opt_list(self.p_values),
            "p_positive": _opt_list(self.p_positive),
            "q_values": _opt_list(self.q_values),
            "n_units": int(self.n_units),
            "n_trials": int(self.n_trials),
            "n_bins": int(self.n_bins),
            "n_surrogates": int(self.n_surrogates),
            "surrogate_method": str(self.surrogate_method),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
        }


def population_coupling(
    activity: Any,
    *,
    bin_ms: float,
    sigma_ms: Optional[float] = 12.0,
    max_lag_ms: float = 0.0,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    rng: Optional[Union[int, np.random.Generator]] = 42,
) -> PopulationCouplingResult:
    r"""Compute single-neuron population coupling via leave-one-out stPR.

    Quantifies how strongly each neuron's spiking co-fluctuates with the
    aggregate firing rate of all other simultaneously recorded neurons
    (Okun et al., 2015). For each unit :math:`i`, the leave-one-out population
    rate :math:`R_{-i}(t) = \sum_{j \neq i} (X_j / \Delta t) * K_\sigma` is
    assembled without subtraction via prefix-suffix sums, Gaussian-smoothed
    within each trial using boundary-normalized convolution, and mean-subtracted
    to :math:`\tilde{R}_{-i}(t) = R_{-i}(t) - \bar{R}_{-i}`. The lag-resolved
    spike-triggered population rate is:

    .. math::

        \mathrm{stPR}_i(\tau) =
        \frac{\sum_{m, t \in \Omega_\tau} X_{m, i, t} \, \tilde{R}_{m, -i, t + \tau}}
             {\sum_{m, t \in \Omega_\tau} X_{m, i, t}}

    evaluated strictly over overlapping interior bins :math:`\Omega_\tau`
    without zero-padding. Dividing by neuron :math:`i`'s spike count renders
    ``coupling = stPR_i(0)`` invariant to multiplicative scaling of neuron
    :math:`i`'s own baseline firing rate, separating choristers (strongly
    coupled) from soloists (weakly coupled). Because ``coupling`` is expressed
    in leave-one-out population Hz (rather than Okun et al.'s median-shuffled
    ratio), its absolute magnitude still scales with population size
    :math:`N - 1` and background firing rates; zero-lag leave-one-out Pearson
    ``correlation`` is reported alongside ``coupling`` as a dimensionless
    complement.

    Surrogate testing holds each unit's leave-one-out population rate
    :math:`\tilde{R}_{-i}` fixed so background population fluctuations are
    preserved in the null distribution. Two-sided ``p_values`` use the strictly
    exchangeable pooled-mean absolute-deviation Phipson-Smyth test
    :math:`(1 + \#\{|s_b - \mu_{\text{pool}}| \ge |c_{\text{obs}} - \mu_{\text{pool}}|\}) / (B + 1)`
    (not doubled smaller-tail), alongside one-sided upper-tail ``p_positive``:

    - ``surrogate_method='circular_shift'``: circularly shifts unit :math:`i`'s
      activity independently per trial, preserving its within-trial
      autocorrelation and per-trial mean firing rate to test within-trial
      temporal coupling (slow flat trial-to-trial gain shifts stay inside
      ``surrogate_mean``).
    - ``surrogate_method='trial_shuffle'``: permutes trial indices of unit
      :math:`i` (requires 3-D input with ``n_trials >= 2``), preserving both
      unit :math:`i`'s stimulus-locked PSTH and the leave-one-out population
      PSTH so ``excess_coupling`` and ``p_values`` isolate trial-to-trial
      co-fluctuation above shared evoked responses.

    Population coupling measures statistical co-fluctuation with local network
    activity and is not proof of direct synaptic connectivity.

    Args:
        activity: Non-negative binned spike counts per bin of shape
            ``(n_units, n_bins)`` or ``(n_trials, n_units, n_bins)`` with
            ``n_units >= 2`` and ``n_bins >= 2``. Passing already-rate-valued
            or envelope arrays scales Hz-valued outputs (``coupling``, ``stpr``,
            ``mean_rates_hz``) by an additional ``1 / (bin_ms / 1000)`` while
            leaving ``correlation`` and surrogate p-values invariant.
        bin_ms: Bin width in milliseconds (strictly positive; required keyword).
        sigma_ms: Gaussian smoothing SD in milliseconds applied to each unit's
            rate before leave-one-out summation (default ``12.0``; pass ``0``
            or ``None`` for unsmoothed rates).
        max_lag_ms: Maximum symmetric time lag in milliseconds for ``stpr``
            (default ``0.0`` for zero-lag only; must stay below recording
            length).
        n_surrogates: Number of surrogate draws (``0`` skips significance
            testing; required keyword).
        surrogate_method: Null resampling scheme: ``'circular_shift'``
            (default) or ``'trial_shuffle'`` (requires 3-D input with
            ``n_trials >= 2``).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.

    Returns:
        :class:`PopulationCouplingResult` with zero-lag ``coupling``,
        lag-resolved ``stpr``, ``lags_ms``, ``peak_coupling``, ``peak_lag_ms``,
        leave-one-out ``correlation``, ``spike_counts``, ``mean_rates_hz``, and
        optional surrogate summaries, Phipson-Smyth ``p_values`` /
        ``p_positive``, and BH-FDR ``q_values``.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/negative inputs,
            invalid shapes (``n_units < 2`` or ``n_bins < 2``), invalid
            ``bin_ms``/``sigma_ms``/``max_lag_ms``/``n_surrogates``/
            ``surrogate_method``, or ``'trial_shuffle'`` on fewer than 2 trials.
        TypeError: On omitted ``bin_ms``/``n_surrogates`` or invalid ``rng``.

    References:
        Okun, M., Steinmetz, N. A., Cossell, L., Iacaruso, M. F., Ko, H.,
        Barthó, P., Moore, T., Hofer, S. B., Mrsic-Flogel, T. D., Carandini,
        M., & Harris, K. D. (2015). Diverse coupling of neurons to populations
        in sensory cortex. *Nature*, 521(7553), 511-515.
        doi:10.1038/nature14273

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal of
        the Royal Statistical Society: Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    from ._pop_coupling import (
        _compute_population_coupling,
        _validate_pop_coupling_inputs,
    )

    func_name = "population_coupling"
    cfg = _validate_pop_coupling_inputs(
        activity,
        bin_ms,
        sigma_ms,
        max_lag_ms,
        n_surrogates,
        surrogate_method,
        func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_population_coupling(cfg, gen, func_name)

    params: Dict[str, Any] = {
        "bin_ms": float(cfg["bin_ms"]),
        "sigma_ms": float(cfg["sigma_ms"]),
        "max_lag_ms": float(cfg["max_lag_ms"]),
        "n_surrogates": int(cfg["n_surrogates"]),
        "surrogate_method": str(cfg["surrogate_method"]),
        "surrogate_scheme": (
            str(cfg["surrogate_method"]) if cfg["n_surrogates"] > 0 else None
        ),
        "surrogate_seed_entropy": int(seed_entropy),
    }
    return PopulationCouplingResult(
        coupling=out["coupling"],
        stpr=out["stpr"],
        lags_ms=out["lags_ms"],
        peak_coupling=out["peak_coupling"],
        peak_lag_ms=out["peak_lag_ms"],
        correlation=out["correlation"],
        spike_counts=out["spike_counts"],
        mean_rates_hz=out["mean_rates_hz"],
        surrogate_mean=out["surrogate_mean"],
        surrogate_std=out["surrogate_std"],
        excess_coupling=out["excess_coupling"],
        z_scores=out["z_scores"],
        p_values=out["p_values"],
        p_positive=out["p_positive"],
        q_values=out["q_values"],
        n_units=int(cfg["n_units"]),
        n_trials=int(cfg["n_trials"]),
        n_bins=int(cfg["n_bins"]),
        n_surrogates=int(cfg["n_surrogates"]),
        surrogate_method=str(cfg["surrogate_method"]),
        seed_entropy=int(seed_entropy),
        params=params,
    )


@_hmm_dataclass
class IntrinsicTimescaleResult(_HMMDictAccessMixin):
    r"""Result of :func:`intrinsic_timescale` (Murray et al., 2014).

    Supports both attribute access (``res.tau_ms``) and dictionary-style access
    (``res["tau_ms"]``).

    Attributes:
        tau_ms: Fitted intrinsic decay timescale :math:`\tau` in milliseconds
            for the aggregate/population autocorrelation curve, or ``NaN`` when
            no positive decaying exponential is identifiable.
        amplitude: Fitted exponential amplitude :math:`A > 0`, or ``NaN``.
        offset: Fitted asymptotic offset :math:`B`, or ``NaN``.
        r2: Goodness-of-fit :math:`R^2` of the exponential model on ``acf``,
            or ``NaN``.
        converged: ``True`` iff a positive decaying exponential fit succeeded.
        bound_status: ``None`` when ``tau_ms`` lies strictly inside
            ``tau_bounds_ms`` (or fit did not converge), ``'lower'`` when
            pinned at the lower bound, or ``'upper'`` when pinned at the upper
            bound.
        tau_integrated_ms: Non-parametric trapezoidal integral of positive
            ``acf`` from lag ``0`` (``R(0) = 1``) to the first zero crossing,
            first ``NaN``, or ``max_lag_ms`` (whichever comes first), in
            milliseconds. Computed directly on ``acf`` regardless of
            ``converged``; note that the ``(0, 1) -> (lags_ms[0], acf[0])``
            linear bridge adds a ``~0.5 * lags_ms[0]`` baseline on white noise
            (and overestimates fast decays when ``min_lag_ms > bin_ms``), and a
            positive slow offset ``B > 0`` or right-truncation at ``max_lag_ms``
            makes ``tau_integrated_ms`` depend on ``max_lag_ms``.
        lags_ms: Evaluated positive time lags in milliseconds, shape
            ``(n_lags,)``.
        acf: Aggregate/population autocorrelation across ``lags_ms``, shape
            ``(n_lags,)``.
        acf_sem: Standard error of ``acf`` across active units
            (``n_units >= 2``) or across overlapping bin pairs
            (``n_units == 1`` in across-trial mode), shape ``(n_lags,)``
            (``NaN`` for 1-D continuous input).
        acf_fit: Fitted exponential values at ``lags_ms``, shape ``(n_lags,)``
            (all ``NaN`` when ``converged=False``).
        unit_acf: Per-unit across-trial autocorrelation matrix of shape
            ``(n_units, n_lags)`` for 2-D/3-D input, or ``None`` for 1-D input.
        unit_tau_ms: Per-unit fitted :math:`\tau` (ms) of shape ``(n_units,)``
            for 2-D/3-D input, or ``None`` for 1-D input.
        unit_r2: Per-unit :math:`R^2` of shape ``(n_units,)``, or ``None``.
        unit_converged: Per-unit boolean convergence flags of shape
            ``(n_units,)``, or ``None``.
        unit_bound_status: Per-unit bound status list (each ``None``,
            ``'lower'``, or ``'upper'``), or ``None``.
        tau_sem_ms: Trial-bootstrap sample SD (``ddof=1``) of ``tau_ms``, or
            ``None`` when ``n_bootstrap == 0``.
        tau_ci_low_ms: Trial-bootstrap lower percentile CI bound for
            ``tau_ms``, or ``None`` when ``n_bootstrap == 0``.
        tau_ci_high_ms: Trial-bootstrap upper percentile CI bound for
            ``tau_ms``, or ``None`` when ``n_bootstrap == 0``.
        bootstrap_converged_fraction: Fraction of bootstrap replicates with a
            converged exponential fit, or ``None`` when ``n_bootstrap == 0``.
        estimation_mode: ``'across_trials'`` (2-D/3-D input) or
            ``'continuous'`` (1-D input).
        n_trials: Number of trials (``1`` for 1-D continuous input).
        n_units: Number of units/channels (``1`` for 1-D/2-D input).
        n_bins: Number of time bins per trial.
        n_bootstrap: Number of trial-bootstrap replicates requested.
        seed_entropy: Integer RNG seed entropy recorded for reproducibility.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    tau_ms: float
    amplitude: float
    offset: float
    r2: float
    converged: bool
    bound_status: Optional[str]
    tau_integrated_ms: float
    lags_ms: np.ndarray
    acf: np.ndarray
    acf_sem: np.ndarray
    acf_fit: np.ndarray
    unit_acf: Optional[np.ndarray]
    unit_tau_ms: Optional[np.ndarray]
    unit_r2: Optional[np.ndarray]
    unit_converged: Optional[np.ndarray]
    unit_bound_status: Optional[List[Optional[str]]]
    tau_sem_ms: Optional[float]
    tau_ci_low_ms: Optional[float]
    tau_ci_high_ms: Optional[float]
    bootstrap_converged_fraction: Optional[float]
    estimation_mode: str
    n_trials: int
    n_units: int
    n_bins: int
    n_bootstrap: int
    seed_entropy: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""

        def _opt_list(arr: Optional[np.ndarray]) -> Any:
            return None if arr is None else arr.tolist()

        def _opt_float(val: Optional[float]) -> Any:
            return None if val is None else float(val)

        return {
            "tau_ms": float(self.tau_ms),
            "amplitude": float(self.amplitude),
            "offset": float(self.offset),
            "r2": float(self.r2),
            "converged": bool(self.converged),
            "bound_status": self.bound_status,
            "tau_integrated_ms": float(self.tau_integrated_ms),
            "lags_ms": self.lags_ms.tolist(),
            "acf": self.acf.tolist(),
            "acf_sem": self.acf_sem.tolist(),
            "acf_fit": self.acf_fit.tolist(),
            "unit_acf": _opt_list(self.unit_acf),
            "unit_tau_ms": _opt_list(self.unit_tau_ms),
            "unit_r2": _opt_list(self.unit_r2),
            "unit_converged": _opt_list(self.unit_converged),
            "unit_bound_status": (
                None if self.unit_bound_status is None else list(self.unit_bound_status)
            ),
            "tau_sem_ms": _opt_float(self.tau_sem_ms),
            "tau_ci_low_ms": _opt_float(self.tau_ci_low_ms),
            "tau_ci_high_ms": _opt_float(self.tau_ci_high_ms),
            "bootstrap_converged_fraction": _opt_float(self.bootstrap_converged_fraction),
            "estimation_mode": str(self.estimation_mode),
            "n_trials": int(self.n_trials),
            "n_units": int(self.n_units),
            "n_bins": int(self.n_bins),
            "n_bootstrap": int(self.n_bootstrap),
            "seed_entropy": int(self.seed_entropy),
            "params": {
                k: (list(v) if isinstance(v, (list, tuple)) else v)
                for k, v in self.params.items()
            },
        }


def intrinsic_timescale(
    activity: Any,
    *,
    bin_ms: float,
    max_lag_ms: Optional[float] = None,
    min_lag_ms: Optional[float] = None,
    tau_bounds_ms: Optional[Tuple[float, float]] = None,
    n_bootstrap: int = 0,
    ci_level: float = 0.95,
    rng: Optional[Union[int, np.random.Generator]] = 42,
    signal_class: Any = _OMITTED,
) -> IntrinsicTimescaleResult:
    r"""Estimate neural intrinsic timescale via exponential autocorrelation decay.

    Implements the across-trial spike-count (or continuous signal)
    autocorrelation decay model of Murray et al. (2014):

    .. math::

        R(k\Delta) = A \exp\!\left(-\frac{k\Delta}{\tau}\right) + B,
        \qquad A \ge 0

    where :math:`\Delta = \text{bin\_ms}` is the bin width, :math:`\tau` is the
    intrinsic decay timescale (ms), :math:`A` is the decaying amplitude, and
    :math:`B` captures slower background drift beyond the trial window. Murray
    et al. (2014) write the equivalent factored form
    :math:`A[\exp(-k\Delta/\tau) + B_{\text{Murray}}]` with
    :math:`B_{\text{Murray}} = B / A` for :math:`A > 0`.

    - **Across-trial mode** (2-D ``(n_trials, n_bins)`` or 3-D
      ``(n_trials, n_units, n_bins)``, ``n_trials >= 2``): computes the
      across-trial Pearson correlation between every bin pair
      :math:`(t_1, t_1 + k)` separately per unit, averages over valid bin pairs
      at each lag :math:`k`, and pools equally across active units. Subtracting
      each bin's across-trial mean removes arbitrary non-stationary
      stimulus-locked PSTHs or ERPs before estimating temporal memory.
    - **Continuous mode** (1-D ``(n_bins,)``, ``n_bins >= 6``): computes the
      within-series sample Pearson autocorrelation at each lag :math:`k`
      (assumes stationarity; trial bootstrapping is disallowed).

    Fitting uses cancellation-free variable projection over
    :math:`(A \ge 0, B)` via ``expm1(-dt / tau)``, combined with an adaptive
    log-spaced grid search and multi-bracket bounded scalar refinement over
    :math:`\log \tau \in [\log \tau_{\text{lo}}, \log \tau_{\text{hi}}]`. Lag
    exclusion is controlled via caller-supplied ``min_lag_ms`` rather than
    Murray et al.'s heuristic max-decrease start-lag rule. Non-decaying or flat
    autocorrelations return ``converged=False`` and ``NaN`` parameters rather
    than fabricating a timescale; boundary-pinned fits are flagged via
    ``bound_status`` (``'lower'`` or ``'upper'``). A non-parametric trapezoidal
    integral ``tau_integrated_ms`` from :math:`R(0) = 1` to the first zero
    crossing (or first ``NaN`` / ``max_lag_ms``) is returned alongside the
    exponential fit; interpret it alongside ``min_lag_ms`` (skipping lag 1
    inflates the linear lag-0 bridge), ``max_lag_ms`` (right-truncation when
    ``B > 0``), and the white-noise baseline ``~0.5 * lags_ms[0]``.

    Args:
        activity: Finite real-valued binned activity (spike counts, firing
            rates, LFP band envelopes, or continuous signals) of shape
            ``(n_bins,)`` (continuous), ``(n_trials, n_bins)`` (single unit
            across trials), or ``(n_trials, n_units, n_bins)`` (population
            across trials).
        bin_ms: Time-bin width in milliseconds (strictly positive; required
            keyword).
        max_lag_ms: Maximum lag in milliseconds to include in the fit (default
            ``None`` uses all usable lags: ``(n_bins - 1) * bin_ms`` in
            across-trial mode or ``(n_bins - 3) * bin_ms`` in continuous mode).
        min_lag_ms: Minimum lag in milliseconds to include (default ``None``
            starts at lag 1, ``bin_ms``; increase to skip short-lag refractory
            or smoothing artifacts).
        tau_bounds_ms: Optional ``(lo_ms, hi_ms)`` positive search bounds for
            :math:`\tau` (default ``None`` uses
            ``(0.25 * bin_ms, 5.0 * max_evaluated_lag_ms)``).
        n_bootstrap: Number of trial-level bootstrap replicates for percentile
            confidence intervals on ``tau_ms`` (default ``0`` skips
            bootstrapping; requires 2-D or 3-D across-trial input).
        ci_level: Confidence level in ``(0, 1)`` for bootstrap percentile
            intervals (default ``0.95``).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal-class identifier (e.g. ``'spikes'``, ``'lfp'``,
            ``'ieeg'``, ``'eeg'``, ``'meg'``, ``'muae'``, ``'generic'``).

    Returns:
        :class:`IntrinsicTimescaleResult` with ``tau_ms``, ``amplitude``,
        ``offset``, ``r2``, ``converged``, ``bound_status``,
        ``tau_integrated_ms``, ``lags_ms``, ``acf``, ``acf_sem``, ``acf_fit``,
        per-unit arrays (across-trial mode), and optional trial-bootstrap
        uncertainty.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked inputs,
            invalid shapes, fewer than 3 usable lags, invalid ``bin_ms``/
            ``min_lag_ms``/``max_lag_ms``/``tau_bounds_ms``/``n_bootstrap``/
            ``ci_level``/``signal_class``, or ``n_bootstrap > 0`` on 1-D input.
        TypeError: On omitted ``bin_ms`` or invalid ``rng``.

    References:
        Murray, J. D., Bernacchia, A., Freedman, D. J., Romo, R., Wallis,
        J. D., Cai, X., Padoa-Schioppa, C., Pasternak, T., Seo, H., Lee, D.,
        & Wang, X.-J. (2014). A hierarchy of intrinsic timescales across
        primate cortex. *Nature Neuroscience*, 17(12), 1661-1663.
        doi:10.1038/nn.3862
    """
    from ._timescale import (
        _compute_intrinsic_timescale,
        _validate_timescale_inputs,
    )

    func_name = "intrinsic_timescale"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_timescale_inputs(
        activity,
        bin_ms,
        max_lag_ms,
        min_lag_ms,
        tau_bounds_ms,
        n_bootstrap,
        ci_level,
        func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_intrinsic_timescale(cfg, gen)

    params: Dict[str, Any] = {
        "bin_ms": float(cfg["bin_ms"]),
        "min_lag_ms": float(cfg["k_min"]) * float(cfg["bin_ms"]),
        "max_lag_ms": float(cfg["k_max"]) * float(cfg["bin_ms"]),
        "tau_bounds_ms": [float(cfg["tau_bounds_ms"][0]), float(cfg["tau_bounds_ms"][1])],
        "n_bootstrap": int(cfg["n_bootstrap"]),
        "ci_level": float(cfg["ci_level"]),
        "estimation_mode": str(cfg["estimation_mode"]),
        "signal_class": None if signal_class is _OMITTED else signal_class,
        "surrogate_scheme": "trial_bootstrap" if cfg["n_bootstrap"] > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
    }
    return IntrinsicTimescaleResult(
        tau_ms=out["tau_ms"],
        amplitude=out["amplitude"],
        offset=out["offset"],
        r2=out["r2"],
        converged=out["converged"],
        bound_status=out["bound_status"],
        tau_integrated_ms=out["tau_integrated_ms"],
        lags_ms=out["lags_ms"],
        acf=out["acf"],
        acf_sem=out["acf_sem"],
        acf_fit=out["acf_fit"],
        unit_acf=out["unit_acf"],
        unit_tau_ms=out["unit_tau_ms"],
        unit_r2=out["unit_r2"],
        unit_converged=out["unit_converged"],
        unit_bound_status=out["unit_bound_status"],
        tau_sem_ms=out["tau_sem_ms"],
        tau_ci_low_ms=out["tau_ci_low_ms"],
        tau_ci_high_ms=out["tau_ci_high_ms"],
        bootstrap_converged_fraction=out["bootstrap_converged_fraction"],
        estimation_mode=str(cfg["estimation_mode"]),
        n_trials=int(cfg["n_trials"]),
        n_units=int(cfg["n_units"]),
        n_bins=int(cfg["n_bins"]),
        n_bootstrap=int(cfg["n_bootstrap"]),
        seed_entropy=int(seed_entropy),
        params=params,
    )


@_hmm_dataclass
class CellAssembliesResult(_HMMDictAccessMixin):
    r"""Result of :func:`detect_cell_assemblies` (Lopes-dos-Santos et al., 2013).

    Supports both attribute access (``res.patterns``) and dictionary-style
    access (``res["patterns"]``).

    Attributes:
        patterns: Unit-norm assembly weight vectors of shape
            ``(n_assemblies, n_units)``, zero on inactive/constant units,
            sign-oriented so the largest-magnitude weight is positive, and
            sorted by descending shared variance ``w_k^T C w_k``.
        activations: Time-resolved zero-diagonal assembly activation strength
            :math:`R_k(t) = z(t)^\top (w_k w_k^\top - \mathrm{diag}(w_k^2)) z(t)`
            of shape ``(n_assemblies, n_bins)`` (2-D input) or
            ``(n_assemblies, n_trials, n_bins)`` (3-D input).
        member_mask: Boolean mask of above-uniform positive assembly members
            (``patterns > 1 / sqrt(n_active_units)``), shape
            ``(n_assemblies, n_units)``. Patterns are sign-oriented so the
            largest-magnitude weight is positive; strongly anti-correlated
            units with negative weights (``patterns < -1 / sqrt(n_active_units)``)
            are excluded from ``member_mask`` while quadratic ``activations``
            remain sign-invariant.
        eigenvalues: Correlation matrix eigenvalues of active units sorted
            descending, shape ``(n_active_units,)``.
        eigenvalue_threshold: Analytical Marchenko-Pastur upper bound
            :math:`(1 + \sqrt{N_{\text{act}} / T})^2` or empirical
            ``1 - alpha`` sample quantile of circular-shift maximum eigenvalues.
        eigenvalue_p_values: Max-eigenvalue FWER Phipson-Smyth p-values
            ``(1 + b) / (n_surrogates + 1)`` of shape ``(n_active_units,)``
            under ``null_method='circular_shift'``, or ``None`` under
            ``null_method='marchenko_pastur'``.
        n_significant: Number of significant eigenvalues. Under
            ``'marchenko_pastur'``, counts ``eigenvalues > eigenvalue_threshold``;
            under ``'circular_shift'``, counts ``eigenvalue_p_values <= alpha``
            (which requires ``n_surrogates >= ceil(1 / alpha) - 1`` to reject
            and may differ slightly from ``eigenvalues > eigenvalue_threshold``
            at finite ``n_surrogates``).
        n_assemblies: Number of extracted assemblies (equals ``n_significant``
            unless ``n_assemblies`` was explicitly specified; forced to ``0``
            when ``is_degenerate=True``).
        active_mask: Boolean mask of non-constant units, shape ``(n_units,)``.
        n_active_units: Count of non-constant units included in the correlation
            matrix.
        n_units: Total number of input units/features.
        n_trials: Number of trials (``1`` for 2-D input).
        n_bins: Number of time bins per trial.
        converged: ``True`` if symmetric FastICA converged (or ``rotation='pca'``
            or ``n_assemblies <= 1``).
        n_iter: Number of FastICA iterations executed.
        is_degenerate: ``True`` when fewer than 2 non-constant active units
            exist.
        seed_entropy: Integer RNG seed entropy recorded for reproducibility.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    patterns: np.ndarray
    activations: np.ndarray
    member_mask: np.ndarray
    eigenvalues: np.ndarray
    eigenvalue_threshold: float
    eigenvalue_p_values: Optional[np.ndarray]
    n_significant: int
    n_assemblies: int
    active_mask: np.ndarray
    n_active_units: int
    n_units: int
    n_trials: int
    n_bins: int
    converged: bool
    n_iter: int
    is_degenerate: bool
    seed_entropy: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "patterns": self.patterns.tolist(),
            "activations": self.activations.tolist(),
            "member_mask": self.member_mask.tolist(),
            "eigenvalues": self.eigenvalues.tolist(),
            "eigenvalue_threshold": float(self.eigenvalue_threshold),
            "eigenvalue_p_values": (
                None if self.eigenvalue_p_values is None else self.eigenvalue_p_values.tolist()
            ),
            "n_significant": int(self.n_significant),
            "n_assemblies": int(self.n_assemblies),
            "active_mask": self.active_mask.tolist(),
            "n_active_units": int(self.n_active_units),
            "n_units": int(self.n_units),
            "n_trials": int(self.n_trials),
            "n_bins": int(self.n_bins),
            "converged": bool(self.converged),
            "n_iter": int(self.n_iter),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
        }


def detect_cell_assemblies(
    activity: Any,
    *,
    null_method: str,
    n_surrogates: int,
    alpha: float = 0.05,
    rotation: str = "ica",
    n_assemblies: Optional[int] = None,
    max_iter: int = 500,
    tol: float = 1e-6,
    rng: Optional[Union[int, np.random.Generator]] = 42,
    signal_class: Any = _OMITTED,
) -> CellAssembliesResult:
    r"""Detect co-active neural cell assemblies via RMT-PCA and FastICA.

    Implements the PCA/ICA cell-assembly framework of Lopes-dos-Santos,
    Ribeiro & Tort (2013):

    1. **Standardization:** Non-constant active units are z-scored across all
       :math:`T = n_{\text{trials}} \cdot n_{\text{bins}}` time bins into
       :math:`Z \in \mathbb{R}^{N_{\text{act}} \times T}` with correlation
       matrix :math:`C = \frac{1}{T} Z Z^\top`.
    2. **Significant subspace selection:** Eigenvalues of :math:`C` are tested
       against either:

       - ``null_method='marchenko_pastur'`` (Marchenko & Pastur, 1967):
         analytical upper bound :math:`\lambda_+ = (1 + \sqrt{N_{\text{act}} / T})^2`.
         Assumes temporally independent bins; temporal smoothing or slow drift
         can inflate false assembly counts under this bound.
       - ``null_method='circular_shift'``: empirical max-eigenvalue FWER null
         obtained by circularly shifting each unit independently per trial
         (preserving per-unit autocorrelation and marginal distributions),
         yielding Phipson-Smyth ``eigenvalue_p_values``. Because per-(unit,
         trial) shifts break cross-unit temporal alignment, independent units
         sharing a stimulus-locked evoked PSTH/ERP can still exceed this null
         unless trial-mean evoked responses are subtracted beforehand or
         ongoing/baseline epochs are analyzed.

    3. **Pattern extraction:** Under ``rotation='ica'`` (default), symmetric
       FastICA (Hyvärinen, 1999; ``logcosh`` nonlinearity, SVD decorrelation)
       rotates the whitened significant PCA subspace and maps forward mixing
       columns :math:`P_{\text{sig}} \Lambda^{1/2} W^\top` back to unit space,
       recovering both disjoint and overlapping cell assemblies without
       suppressor bleed-through. Pass ``rotation='pca'`` for orthogonal PCA
       patterns without ICA rotation.
    4. **Zero-diagonal activation strength:** For each unit-norm pattern
       :math:`w_k`, time-resolved co-activation strength is computed in
       :math:`O(K N T)` via:

       .. math::

           R_k(t) = z(t)^\top \bigl(w_k w_k^\top - \mathrm{diag}(w_k^2)\bigr) z(t)
                  = (w_k^\top z(t))^2 - \sum_i w_{k, i}^2 z_i(t)^2

       which vanishes identically when only one neuron fires at time :math:`t`
       and has zero expectation for independent neurons.

    Detected assemblies reflect statistical co-fluctuation across bins and are
    not proof of direct synaptic connectivity.

    Args:
        activity: Finite real-valued binned population activity (spike counts,
            firing rates, calcium traces, or LFP envelopes) of shape
            ``(n_units, n_bins)`` or ``(n_trials, n_units, n_bins)`` with
            ``n_units >= 2``, ``n_bins >= 2``, and ``n_trials * n_bins >= 3``.
        null_method: Required null criterion for significant eigenvalue count:
            ``'marchenko_pastur'`` (analytical i.i.d. RMT bound; requires
            ``n_surrogates=0``) or ``'circular_shift'`` (autocorrelation-
            preserving empirical max-eigenvalue null; requires
            ``n_surrogates >= 1``).
        n_surrogates: Number of circular-shift surrogates (required keyword;
            must be ``0`` for ``'marchenko_pastur'`` and ``>= 1`` for
            ``'circular_shift'``).
        alpha: Family-wise significance level in ``(0, 1)`` for
            ``null_method='circular_shift'`` (default ``0.05``).
        rotation: Subspace basis method: ``'ica'`` (default; symmetric FastICA)
            or ``'pca'`` (orthogonal principal components).
        n_assemblies: Optional explicit assembly count override (``>= 1`` up to
            active correlation matrix rank; ``None`` uses ``n_significant``).
        max_iter: Maximum FastICA iterations (default ``500``).
        tol: FastICA convergence tolerance in ``(0, 1)`` on
            ``max |1 - |<w_new, w>||`` (default ``1e-6``).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Controls FastICA initialization and circular-shift
            surrogates; reproducible via ``result.seed_entropy``.
        signal_class: Signal-class identifier (e.g. ``'spikes'``, ``'lfp'``,
            ``'ieeg'``, ``'eeg'``, ``'meg'``, ``'muae'``, ``'generic'``).

    Returns:
        :class:`CellAssembliesResult` with unit-norm ``patterns``, zero-diagonal
        ``activations``, ``member_mask``, ``eigenvalues``,
        ``eigenvalue_threshold``, optional ``eigenvalue_p_values``, and
        convergence diagnostics.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked inputs,
            invalid shapes, unsupported ``null_method``/``rotation``,
            mismatched ``n_surrogates``, invalid ``alpha``/``n_assemblies``/
            ``max_iter``/``tol``/``signal_class``, or ``n_assemblies`` exceeding
            active correlation matrix rank.
        TypeError: On omitted ``null_method``/``n_surrogates`` or invalid ``rng``.

    References:
        Lopes-dos-Santos, V., Ribeiro, S., & Tort, A. B. L. (2013). Detecting
        cell assemblies in large neuronal populations. *Journal of Neuroscience
        Methods*, 220(2), 149-166. doi:10.1016/j.jneumeth.2013.04.010

        Marchenko, V. A., & Pastur, L. A. (1967). Distribution of eigenvalues
        for some sets of random matrices. *Mathematics of the USSR-Sbornik*,
        1(4), 457-483. doi:10.1070/SM1967v001n04ABEH001994

        Hyvärinen, A. (1999). Fast and robust fixed-point algorithms for
        independent component analysis. *IEEE Transactions on Neural Networks*,
        10(3), 626-634. doi:10.1109/72.761722

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585
    """
    from ._assemblies import _compute_cell_assemblies, _validate_assemblies_inputs

    func_name = "detect_cell_assemblies"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_assemblies_inputs(
        activity,
        null_method,
        n_surrogates,
        alpha,
        rotation,
        n_assemblies,
        max_iter,
        tol,
        func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_cell_assemblies(cfg, gen, func_name)

    params: Dict[str, Any] = {
        "null_method": str(cfg["null_method"]),
        "n_surrogates": int(cfg["n_surrogates"]),
        "alpha": float(cfg["alpha"]),
        "rotation": str(cfg["rotation"]),
        "n_assemblies_requested": cfg["n_assemblies"],
        "max_iter": int(cfg["max_iter"]),
        "tol": float(cfg["tol"]),
        "signal_class": None if signal_class is _OMITTED else signal_class,
        "surrogate_scheme": (
            "circular_shift" if cfg["null_method"] == "circular_shift" else None
        ),
        "surrogate_seed_entropy": int(seed_entropy),
    }
    return CellAssembliesResult(
        patterns=out["patterns"],
        activations=out["activations"],
        member_mask=out["member_mask"],
        eigenvalues=out["eigenvalues"],
        eigenvalue_threshold=out["eigenvalue_threshold"],
        eigenvalue_p_values=out["eigenvalue_p_values"],
        n_significant=out["n_significant"],
        n_assemblies=out["n_assemblies"],
        active_mask=out["active_mask"],
        n_active_units=out["n_active_units"],
        n_units=int(cfg["n_units"]),
        n_trials=int(cfg["n_trials"]),
        n_bins=int(cfg["n_bins"]),
        converged=out["converged"],
        n_iter=out["n_iter"],
        is_degenerate=out["is_degenerate"],
        seed_entropy=int(seed_entropy),
        params=params,
    )


@_hmm_dataclass
class MeanMatchedFanoResult(_HMMDictAccessMixin):
    """Structured result of :func:`mean_matched_fano_factor`.

    Attributes:
        fano_raw: Unmatched zero-intercept regression slope of across-trial
            variance on mean count at each time bin, shape ``(n_times,)``.
            ``NaN`` when all mean counts at a bin are zero.
        fano_raw_se: Analytical regression standard error of ``fano_raw``.
        fano_raw_ci_low: Lower confidence bound for ``fano_raw``.
        fano_raw_ci_high: Upper confidence bound for ``fano_raw``.
        fano_matched: Mean-matched Fano factor averaged across ``n_resamples``
            subsamples drawn from the greatest common mean-count distribution
            (Churchland et al., 2010), shape ``(n_times,)``.
        fano_matched_ci_low: Lower Rubin-style combined confidence bound
            incorporating within-resample regression variance and
            across-resample subsampling variance (``NaN`` when fewer than 2
            finite resamples).
        fano_matched_ci_high: Upper Rubin-style combined confidence bound
            (``NaN`` when fewer than 2 finite resamples).
        fano_matched_resample_sd: Sample SD (``ddof=1``) across finite
            resamples (``NaN`` when fewer than 2 finite resamples).
        raw_mean_count: Mean across-condition/unit spike count at each bin.
        matched_mean_count: Mean spike count of the matched subsamples at each
            bin (held nearly constant across time when mean matching succeeds).
        raw_ratio_mean: Mean per-point variance/mean ratio over positive means.
        raw_ratio_median: Median per-point variance/mean ratio over positive
            means.
        common_histogram: Greatest common point count per mean-count bin across
            all time bins, shape ``(n_hist_bins,)``.
        bin_edges: Histogram bin edges for mean-count matching, shape
            ``(n_hist_bins + 1,)``.
        n_matched_points: Total points retained in the greatest common
            distribution.
        n_total_points: Total ``(condition, unit)`` points supplied.
        matched_fraction: ``n_matched_points / n_total_points``.
        n_conditions: Number of condition arrays pooled.
        n_times: Number of time bins.
        is_degenerate: ``True`` if counts are all zero, overlap falls below
            ``min_matched_points``, or all matched slopes are undefined
            (``diagnostics["reason"] == "zero_matched_slope"``).
        seed_entropy: Integer entropy reproducing subsamples via ``rng=``.
        params: Run parameters including ``surrogate_seed_entropy``.
        diagnostics: Match-overlap diagnostics and per-bin finite resample
            counts.
    """

    fano_raw: np.ndarray
    fano_raw_se: np.ndarray
    fano_raw_ci_low: np.ndarray
    fano_raw_ci_high: np.ndarray
    fano_matched: np.ndarray
    fano_matched_ci_low: np.ndarray
    fano_matched_ci_high: np.ndarray
    fano_matched_resample_sd: np.ndarray
    raw_mean_count: np.ndarray
    matched_mean_count: np.ndarray
    raw_ratio_mean: np.ndarray
    raw_ratio_median: np.ndarray
    common_histogram: np.ndarray
    bin_edges: np.ndarray
    n_matched_points: int
    n_total_points: int
    matched_fraction: float
    n_conditions: int
    n_times: int
    is_degenerate: bool
    seed_entropy: int
    params: Dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: Dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "fano_raw": np.asarray(self.fano_raw, dtype=np.float64).tolist(),
            "fano_raw_se": np.asarray(self.fano_raw_se, dtype=np.float64).tolist(),
            "fano_raw_ci_low": np.asarray(self.fano_raw_ci_low, dtype=np.float64).tolist(),
            "fano_raw_ci_high": np.asarray(self.fano_raw_ci_high, dtype=np.float64).tolist(),
            "fano_matched": np.asarray(self.fano_matched, dtype=np.float64).tolist(),
            "fano_matched_ci_low": np.asarray(self.fano_matched_ci_low, dtype=np.float64).tolist(),
            "fano_matched_ci_high": np.asarray(self.fano_matched_ci_high, dtype=np.float64).tolist(),
            "fano_matched_resample_sd": np.asarray(self.fano_matched_resample_sd, dtype=np.float64).tolist(),
            "raw_mean_count": np.asarray(self.raw_mean_count, dtype=np.float64).tolist(),
            "matched_mean_count": np.asarray(self.matched_mean_count, dtype=np.float64).tolist(),
            "raw_ratio_mean": np.asarray(self.raw_ratio_mean, dtype=np.float64).tolist(),
            "raw_ratio_median": np.asarray(self.raw_ratio_median, dtype=np.float64).tolist(),
            "common_histogram": np.asarray(self.common_histogram, dtype=np.int64).tolist(),
            "bin_edges": np.asarray(self.bin_edges, dtype=np.float64).tolist(),
            "n_matched_points": int(self.n_matched_points),
            "n_total_points": int(self.n_total_points),
            "matched_fraction": float(self.matched_fraction),
            "n_conditions": int(self.n_conditions),
            "n_times": int(self.n_times),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": _ccg_deepcopy(self.params),
            "diagnostics": _ccg_deepcopy(self.diagnostics),
        }


def mean_matched_fano_factor(
    counts: Any,
    *,
    n_resamples: int,
    n_bins: Optional[int],
    bin_width: Optional[float] = None,
    rng: RNGLike = DEFAULT_SEED,
    weighted: bool = True,
    ci_level: float = 0.95,
    min_matched_points: int = 5,
    eps: float = 0.01,
    signal_class: Any = _OMITTED,
) -> MeanMatchedFanoResult:
    """Compute time-resolved mean-matched Fano factor (Churchland et al., 2010).

    Removes firing-rate confounds from trial-to-trial variability quenching by
    subsampling ``(condition, unit)`` points at each time bin to share the
    greatest common mean-count distribution across all time bins and fitting a
    zero-intercept variance-on-mean regression slope (weighted by
    ``1 / (mu + eps)^2`` when ``weighted=True``).

    Args:
        counts: Non-negative finite real spike counts as a 3-D array
            ``(n_units, n_trials, n_times)``, a 4-D array
            ``(n_conditions, n_units, n_trials, n_times)``, or a non-empty
            sequence of 3-D arrays with matching ``n_times`` (allowing unequal
            trial counts across conditions). Each condition requires
            ``n_trials >= 2`` for unbiased sample variance (``ddof=1``).
        n_resamples: Required positive integer specifying random subsamples
            drawn from the greatest common distribution at each time bin.
        n_bins: Required number of equal-width mean-count bins spanning
            ``[0, max_mean]`` (must be ``>= 2``), or ``None`` when
            ``bin_width`` is supplied.
        bin_width: Optional positive histogram bin width in counts for mean
            matching. Supply exactly one of ``bin_width`` or ``n_bins``.
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        weighted: Exact Python ``bool``. If ``True``, weight regression points
            by ``1 / (mu + eps)^2`` (Churchland et al., 2010); if ``False``,
            use unweighted zero-intercept OLS.
        ci_level: Confidence level strictly in ``(0, 1)`` (default ``0.95``).
        min_matched_points: Minimum total points in the greatest common
            distribution before flagging ``is_degenerate=True`` and returning
            ``NaN`` matched curves (default ``5``).
        eps: Strictly positive stabilization constant in the regression weights
            ``1 / (mu + eps)^2`` (default ``0.01``).
        signal_class: Signal class identifier (e.g., ``'spikes'``, ``'lfp'``,
            ``'generic'``); validated via
            :func:`jnwb._units._check_signal_class` (omitting emits a
            ``FutureWarning``).

    Returns:
        MeanMatchedFanoResult: Structured dataclass supporting attribute and
        mapping access and ``.to_dict()``.

    Raises:
        TypeError: If ``n_resamples`` or ``n_bins`` is omitted or ``rng`` is
            invalid.
        ValueError: On negative/non-finite/boolean/complex/masked counts,
            invalid shapes, mismatched condition ``n_times``, or invalid
            hyperparameters.

    Notes:
        - Confidence intervals for ``fano_matched`` combine within-resample
          regression variance ``V_w`` and across-resample variance ``V_b`` via
          ``V_total = mean(V_w) + (1 + 1 / n_fin) * V_b``.
        - Zero-mean time bins yield ``NaN`` slopes, never ``0`` or ``1``.
        - Stationary Poisson counts yield expected slope ``1.0`` regardless of
          firing-rate changes; doubly stochastic rate modulation yields slopes
          above ``1.0`` scaling with mean rate.

    References:
        Churchland, M. M., et al. (2010). Stimulus onset quenches neural
        variability: a widespread cortical phenomenon. Nature Neuroscience,
        13(3), 369-378. doi:10.1038/nn.2501
    """
    from ._mean_matched_fano import _compute_mean_matched_fano

    _check_signal_class("mean_matched_fano_factor", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "mean_matched_fano_factor")
    out = _compute_mean_matched_fano(
        counts,
        n_resamples=n_resamples,
        bin_width=bin_width,
        n_bins=n_bins,
        weighted=weighted,
        ci_level=ci_level,
        min_matched_points=min_matched_points,
        eps=eps,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    out["params"]["surrogate_seed_entropy"] = int(seed_entropy)
    return MeanMatchedFanoResult(**out)


@_hmm_dataclass
class SpikeRegularityResult(_HMMDictAccessMixin):
    """Structured result of :func:`spike_regularity_and_bursts`.

    Attributes:
        cv: Global unbiased (``ddof=1``) ISI coefficient of variation
            (``NaN`` if fewer than 2 ISIs or zero mean ISI).
        cv2: Local variation ``CV2`` (Holt et al., 1996): ``0`` for perfectly
            regular firing, ``1`` for stationary Poisson, ``> 1`` for bursty.
        lv: Local variation ``Lv`` (Shinomoto et al., 2003): ``0`` regular,
            ``1`` Poisson, ``> 1`` bursty.
        lvr: Refractory-revised local variation ``LvR`` (Shinomoto et al.,
            2009, eq. 4) with refractory constant ``refractory_ms``.
        mean_isi_ms: Mean within-trial inter-spike interval in ms.
        median_isi_ms: Median within-trial inter-spike interval in ms.
        mean_rate_hz: Mean firing rate in Hz used for Poisson-surprise bursts
            (``n_spikes / duration_s`` when ``duration_s`` is given, else
            ``n_isis / observed_span_s``).
        n_trials: Number of spike-train trials supplied.
        n_spikes: Total spikes across all trials.
        n_isis: Total within-trial inter-spike intervals.
        n_isi_pairs: Number of finite positive-sum consecutive ISI pairs.
        bursts: List of non-overlapping detected burst dictionaries with keys
            ``trial_index``, ``start_s``, ``end_s``, ``duration_ms``,
            ``n_spikes``, ``surprise``, ``mean_isi_ms``, and
            ``intraburst_rate_hz``.
        n_bursts: Number of detected bursts.
        burst_rate_hz: Bursts per second over effective duration.
        burst_spike_fraction: Fraction of total spikes belonging to bursts.
        mean_spikes_per_burst: Mean spike count per detected burst (``NaN`` if
            no bursts).
        mean_burst_duration_ms: Mean burst duration in ms (``NaN`` if none).
        mean_intraburst_rate_hz: Mean within-burst rate in Hz (``NaN`` if none).
        max_surprise: Largest base-10 Poisson surprise among detected bursts
            (``NaN`` if none).
        is_degenerate: ``True`` when no valid ISI pairs exist or effective
            duration is non-positive.
        params: Resolved call parameters.
        diagnostics: Rate source, degenerate reason, zero-sum pairs, non-finite
            sum pairs, and skipped zero-duration burst windows.
    """

    cv: float
    cv2: float
    lv: float
    lvr: float
    mean_isi_ms: float
    median_isi_ms: float
    mean_rate_hz: float
    n_trials: int
    n_spikes: int
    n_isis: int
    n_isi_pairs: int
    bursts: list[dict[str, Any]]
    n_bursts: int
    burst_rate_hz: float
    burst_spike_fraction: float
    mean_spikes_per_burst: float
    mean_burst_duration_ms: float
    mean_intraburst_rate_hz: float
    max_surprise: float
    is_degenerate: bool
    params: dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "cv": float(self.cv),
            "cv2": float(self.cv2),
            "lv": float(self.lv),
            "lvr": float(self.lvr),
            "mean_isi_ms": float(self.mean_isi_ms),
            "median_isi_ms": float(self.median_isi_ms),
            "mean_rate_hz": float(self.mean_rate_hz),
            "n_trials": int(self.n_trials),
            "n_spikes": int(self.n_spikes),
            "n_isis": int(self.n_isis),
            "n_isi_pairs": int(self.n_isi_pairs),
            "bursts": _ccg_deepcopy(self.bursts),
            "n_bursts": int(self.n_bursts),
            "burst_rate_hz": float(self.burst_rate_hz),
            "burst_spike_fraction": float(self.burst_spike_fraction),
            "mean_spikes_per_burst": float(self.mean_spikes_per_burst),
            "mean_burst_duration_ms": float(self.mean_burst_duration_ms),
            "mean_intraburst_rate_hz": float(self.mean_intraburst_rate_hz),
            "max_surprise": float(self.max_surprise),
            "is_degenerate": bool(self.is_degenerate),
            "params": _ccg_deepcopy(self.params),
            "diagnostics": _ccg_deepcopy(self.diagnostics),
        }


def spike_regularity_and_bursts(
    spike_times: Any,
    *,
    refractory_ms: float = 5.0,
    surprise_threshold: float = 3.0,
    min_burst_spikes: int = 3,
    duration_s: Optional[float] = None,
    signal_class: Any = _OMITTED,
) -> SpikeRegularityResult:
    """Compute rate-invariant firing regularity (CV2, Lv, LvR) and Poisson-surprise bursts.

    Evaluates global ISI ``cv`` alongside local consecutive-ISI metrics that
    suppress confounding firing-rate nonstationarity:

    - **CV2** (Holt et al., 1996): mean of ``2 |I_i - I_{i+1}| / (I_i + I_{i+1})``.
    - **Lv** (Shinomoto et al., 2003): mean of ``3 ((I_i - I_{i+1}) / (I_i + I_{i+1}))^2``.
    - **LvR** (Shinomoto et al., 2009, eq. 4): mean of
      ``3 ((I_i - I_{i+1}) / (I_i + I_{i+1}))^2 * (1 + 4 R / (I_i + I_{i+1}))``
      where ``R = refractory_ms / 1000``. Setting ``refractory_ms=0.0`` recovers
      ``lvr == lv`` identically.

    Consecutive ISI pairs are formed strictly within each trial (never bridging
    across separate trials). Duplicate timestamps yielding ``I_i + I_{i+1} == 0``
    are excluded from local metrics and counted in
    ``diagnostics["n_zero_sum_pairs"]``.

    Single-unit burst detection follows Legendy & Salcman (1985) using greedy
    forward extension and head trimming per trial (seed span cap
    ``0.5 * (min_burst_spikes - 1) / lambda``, forward gap stop
    ``2.0 / lambda``, and lookahead of ``10`` spikes past the current best
    end), with two explicit departures: (1) surprise is reported on a
    **base-10** logarithmic scale (``surprise_threshold=3.0`` corresponds to
    ``p <= 1e-3``, more permissive than Legendy & Salcman's natural-log
    ``10``, i.e. base-10 ``4.34``), and (2) conditional on a burst starting at
    spike ``i``, the exact Erlang(``n - 1``, ``lambda``) waiting-time tail
    ``-log10 P(Pois(lambda * dt) >= n - 1)`` is computed via
    ``scipy.special.pdtrc(n - 2, lambda * dt)`` with an exact convergent
    log-space series fallback when ``pdtrc`` underflows below ``~4.94e-324``,
    rather than the unconditioned ``n``-spike Poisson tail.

    Args:
        spike_times: 1-D spike-time array in seconds, or a sequence of per-trial
            1-D spike-time arrays in seconds. Each trial is sorted independently.
        refractory_ms: Refractory period constant ``R`` in ms for ``LvR``
            (finite float >= 0, default ``5.0``).
        surprise_threshold: Minimum base-10 Poisson surprise for retaining a
            burst (finite float > 0, default ``3.0``).
        min_burst_spikes: Minimum spikes per burst (integer >= 2, default ``3``).
        duration_s: Optional total observation duration in seconds covering the
            summed within-trial spike spans. When provided,
            ``mean_rate_hz = n_spikes / duration_s``; when ``None``,
            ``mean_rate_hz = n_isis / observed_span_s``.
        signal_class: Signal class identifier (e.g., ``'spikes'``, ``'generic'``);
            validated via :func:`jnwb._units._check_signal_class` (omitting
            emits a ``FutureWarning``).

    Returns:
        SpikeRegularityResult: Structured dataclass supporting attribute and
        mapping access and ``.to_dict()``.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked/DataFrame
            inputs, 2-D arrays or mixed scalar/array sequences, overflowed
            inter-spike intervals, invalid hyperparameters, or ``duration_s``
            shorter than the observed within-trial spike span.

    References:
        Shinomoto, S., Shima, K., & Tanji, J. (2003). Differences in spiking
        patterns among cortical neurons. Neural Computation, 15(12), 2823-2842.
        doi:10.1162/089976603322518759

        Shinomoto, S., et al. (2009). Relating neuronal firing patterns to
        functional differentiation of cerebral cortex. PLoS Computational
        Biology, 5(7), e1000433. doi:10.1371/journal.pcbi.1000433

        Holt, G. R., Softky, W. R., Koch, C., & Douglas, R. J. (1996).
        Comparison of discharge variability in vitro and in vivo in cat visual
        cortex neurons. Journal of Neurophysiology, 75(5), 1806-1814.
        doi:10.1152/jn.1996.75.5.1806

        Legendy, C. R., & Salcman, M. (1985). Bursts and recurrences of bursts
        in the spike trains of spontaneously active striate cortex neurons.
        Journal of Neurophysiology, 53(4), 926-939.
        doi:10.1152/jn.1985.53.4.926
    """
    from ._spike_regularity import (
        _compute_spike_regularity_and_bursts,
        _validate_regularity_inputs,
    )

    func_name = "spike_regularity_and_bursts"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    cfg = _validate_regularity_inputs(
        spike_times,
        refractory_ms,
        surprise_threshold,
        min_burst_spikes,
        duration_s,
        func_name,
    )
    out = _compute_spike_regularity_and_bursts(cfg, checked_class)
    return SpikeRegularityResult(**out)


from copy import deepcopy as _br_deepcopy  # noqa: E402


@_hmm_dataclass
class BranchingRatioResult(_HMMDictAccessMixin):
    """Structured result of :func:`branching_ratio`.

    Attributes:
        branching_ratio: Subsampling-invariant multistep regression (MR)
            branching ratio ``m_hat`` (Wilting & Priesemann, 2018), or ``0.0``
            when all fitted amplitudes hit zero (``NaN`` if degenerate).
        m_naive: Naive lag-1 OLS autoregressive slope ``r_1`` (downward biased
            under spatial subsampling).
        tau_ms: Implied autocorrelation timescale ``-bin_ms / ln(m_hat)`` in
            milliseconds (``0.0`` when ``m_hat == 0.0``; ``NaN`` if
            degenerate).
        b: Fitted exponential amplitude ``b >= 0``.
        offset: Fitted additive offset ``c`` when
            ``fit_model="exponential_offset"``, else ``None``.
        fit_energy: Identifiable exponential-decay variance reduction
            ``SSE_null - SSE_fit`` (``sum((b * m^k)^2)`` for
            ``"exponential"``, ``sum((b * (m^k - mean(m^k)))^2)`` for
            ``"exponential_offset"``). Used as the ``"time_shuffle"`` test
            statistic because ``m`` is unidentified under ``b = 0``.
        fit_r2: Coefficient of determination ``R^2`` of the exponential fit to
            the multistep slopes ``r_k``.
        bound_status: ``"lower"`` or ``"upper"`` if ``m_hat`` lies on a fit
            boundary, else ``None``.
        lags_bins: Integer lag axis in bins of shape ``(n_lags,)``.
        lags_ms: Lag axis in milliseconds of shape ``(n_lags,)``.
        mr_slopes: Pooled within-trial OLS slopes ``r_k`` at each lag.
        m_ci: Percentile confidence interval ``(lo, hi)`` for
            ``branching_ratio`` when ``n_bootstrap > 0`` and at least ``2``
            valid replicates exist (and ``n_bins >= 8 * max_lag_bins`` for
            single-trial input), else ``None``.
        tau_ms_ci: Percentile confidence interval ``(lo, hi)`` for ``tau_ms``
            when ``n_bootstrap > 0`` and at least ``2`` valid replicates exist
            (and ``n_bins >= 8 * max_lag_bins`` for single-trial input), else
            ``None``.
        p_value: Right-tailed Phipson-Smyth ``"time_shuffle"`` p-value on
            ``fit_energy`` when ``n_surrogates > 0`` and ``fit_energy`` is
            finite, else ``None``.
        z_score: Standardized effect ``(fit_energy - surrogate_energy_mean) /
            surrogate_energy_std`` when ``n_valid_surrogates >= 2`` and null
            varies, else ``NaN`` (or ``None`` when skipped).
        surrogate_energy_mean: Mean valid surrogate ``fit_energy``, or
            ``None``.
        surrogate_energy_std: Sample SD (``ddof=1``) of valid surrogate
            ``fit_energy`` (``NaN`` if ``n_valid_surrogates < 2`` or constant
            null), or ``None``.
        fit_model: ``"exponential"`` or ``"exponential_offset"``.
        n_trials: Trial count (``1`` for 1-D continuous input).
        n_bins: Time-bin count per trial.
        is_degenerate: ``True`` when activity is constant or fewer than 3
            finite lags exist.
        seed_entropy: Integer seed entropy reproducing bootstrap and
            surrogate draws.
        params: Provenance dictionary of resolved parameters.
        diagnostics: Finite lag counts, valid draw counts, bootstrap scheme,
            and any ``bootstrap_skipped_reason`` /
            ``surrogate_skipped_reason``.
    """

    branching_ratio: float
    m_naive: float
    tau_ms: float
    b: float
    offset: float | None
    fit_energy: float
    fit_r2: float
    bound_status: str | None
    lags_bins: np.ndarray
    lags_ms: np.ndarray
    mr_slopes: np.ndarray
    m_ci: tuple[float, float] | None
    tau_ms_ci: tuple[float, float] | None
    p_value: float | None
    z_score: float | None
    surrogate_energy_mean: float | None
    surrogate_energy_std: float | None
    fit_model: str
    n_trials: int
    n_bins: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "branching_ratio": self.branching_ratio,
            "m_naive": self.m_naive,
            "tau_ms": self.tau_ms,
            "b": self.b,
            "offset": self.offset,
            "fit_energy": self.fit_energy,
            "fit_r2": self.fit_r2,
            "bound_status": self.bound_status,
            "lags_bins": self.lags_bins.tolist(),
            "lags_ms": self.lags_ms.tolist(),
            "mr_slopes": self.mr_slopes.tolist(),
            "m_ci": None if self.m_ci is None else list(self.m_ci),
            "tau_ms_ci": None if self.tau_ms_ci is None else list(self.tau_ms_ci),
            "p_value": self.p_value,
            "z_score": self.z_score,
            "surrogate_energy_mean": self.surrogate_energy_mean,
            "surrogate_energy_std": self.surrogate_energy_std,
            "fit_model": self.fit_model,
            "n_trials": self.n_trials,
            "n_bins": self.n_bins,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": _br_deepcopy(self.params),
            "diagnostics": _br_deepcopy(self.diagnostics),
        }


def branching_ratio(
    activity: Any,
    *,
    bin_ms: float,
    min_lag_bins: int = 1,
    max_lag_bins: int | None = None,
    fit_model: str = "exponential",
    n_bootstrap: int = 0,
    ci_level: float = 0.95,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> BranchingRatioResult:
    """Estimate the subsampling-invariant branching ratio via multistep regression.

    Implements the multistep regression (MR) estimator of Wilting & Priesemann
    (2018), fitting ``r_k = b * m^k`` (or ``b * m^k + c`` under
    ``fit_model="exponential_offset"``) to pooled within-trial OLS lag slopes
    ``r_k``. Spatial subsampling attenuates ``b`` (and ``m_naive = r_1``)
    while leaving ``m`` unbiased under stationary stochastic dynamics.

    Only ``null_method="time_shuffle"`` is offered because linear Fourier
    phase randomization preserves the circular autocovariance identically, so
    linear OLS slopes ``r_k`` are invariant up to ``O(k/T)`` endpoint wrap.
    Surrogate p- and z-values test the identifiable decay energy
    ``fit_energy = SSE_null - SSE_fit`` rather than raw ``m_hat``, because
    ``m`` is unidentified when ``b = 0``. For ``n_bootstrap > 0``, trial
    resampling is used when ``n_trials >= 2`` and non-concatenated circular
    blocks (requiring ``n_bins >= 8 * max_lag_bins`` for at least two
    non-inflating blocks of length ``>= 4 * max_lag_bins``) when
    ``n_trials == 1``. Shorter single trials skip bootstrap CIs with
    ``diagnostics["bootstrap_skipped_reason"] = "insufficient_bins_for_block_bootstrap"``.

    Args:
        activity: Real finite 1-D ``(n_bins,)`` or 2-D ``(n_trials, n_bins)``
            activity array (e.g., summed population spike counts or continuous
            envelope).
        bin_ms: Positive finite bin width in milliseconds.
        min_lag_bins: Minimum lag in bins (integer ``>= 1``).
        max_lag_bins: Optional maximum lag in bins (integer in
            ``[min_lag_bins + 2, n_bins - 3]``). ``None`` selects a bounded
            quarter-window span up to ``40`` bins.
        fit_model: ``"exponential"`` or ``"exponential_offset"``.
        n_bootstrap: Number of bootstrap replicates for percentile CIs
            (``0`` skips; single-trial ``circular_block`` requires
            ``n_bins >= 8 * max_lag_bins``, otherwise skipped with ``None``
            CIs and a diagnostic reason).
        ci_level: Confidence level in ``(0, 1)``.
        null_method: Required keyword-only surrogate scheme (``"time_shuffle"``
            only).
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`BranchingRatioResult` supporting attribute access, mapping
        access, and ``.to_dict()``.

    Raises:
        TypeError: If ``bin_ms``, ``null_method``, or ``n_surrogates`` is
            omitted, or ``rng`` is invalid.
        ValueError: If ``activity`` is non-numeric, boolean, complex, masked,
            pandas object, non-finite, wrong rank, or too short; or if any
            hyperparameter or ``signal_class`` is invalid.

    References:
        Wilting, J., & Priesemann, V. (2018). Inferring collective dynamical
        states from widely unobserved systems. Nature Communications, 9, 2325.
        doi:10.1038/s41467-018-04725-4

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    from ._branching_ratio import _compute_branching_ratio, _validate_branching_inputs

    func_name = "branching_ratio"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    cfg = _validate_branching_inputs(
        activity,
        bin_ms=bin_ms,
        min_lag_bins=min_lag_bins,
        max_lag_bins=max_lag_bins,
        fit_model=fit_model,
        n_bootstrap=n_bootstrap,
        ci_level=ci_level,
        null_method=null_method,
        n_surrogates=n_surrogates,
        func_name=func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_branching_ratio(
        cfg, gen=gen, seed_entropy=seed_entropy, checked_class=checked_class
    )
    out["params"]["surrogate_seed_entropy"] = int(seed_entropy)
    return BranchingRatioResult(**out)


@_hmm_dataclass
class AvalancheResult(_HMMDictAccessMixin):
    """Structured result of :func:`neuronal_avalanches`."""

    sizes: np.ndarray
    durations: np.ndarray
    n_avalanches: int
    branching_parameter_naive: float
    size_exponent: float
    size_min_used: float
    size_max_used: float | None
    size_ks: float
    size_n_tail: int
    size_llr_exp: dict[str, float]
    size_llr_lognormal: dict[str, float]
    duration_exponent: float
    duration_min_used: float
    duration_max_used: float | None
    duration_ks: float
    duration_n_tail: int
    duration_llr_exp: dict[str, float]
    duration_llr_lognormal: dict[str, float]
    scaling_exponent_fit: float
    scaling_exponent_pred: float
    scaling_gap: float
    scaling_r2: float
    scaling_durations: np.ndarray
    scaling_mean_sizes: np.ndarray
    p_mean_size: float | None
    z_mean_size: float | None
    p_mean_duration: float | None
    z_mean_duration: float | None
    surrogate_summary: dict[str, Any]
    n_trials: int
    n_bins: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = _hmm_field(default_factory=dict)
    diagnostics: dict[str, Any] = _hmm_field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-ready Python types."""
        return {
            "sizes": self.sizes.tolist(),
            "durations": self.durations.tolist(),
            "n_avalanches": int(self.n_avalanches),
            "branching_parameter_naive": float(self.branching_parameter_naive),
            "size_exponent": float(self.size_exponent),
            "size_min_used": float(self.size_min_used),
            "size_max_used": None if self.size_max_used is None else float(self.size_max_used),
            "size_ks": float(self.size_ks),
            "size_n_tail": int(self.size_n_tail),
            "size_llr_exp": dict(self.size_llr_exp),
            "size_llr_lognormal": dict(self.size_llr_lognormal),
            "duration_exponent": float(self.duration_exponent),
            "duration_min_used": float(self.duration_min_used),
            "duration_max_used": (
                None if self.duration_max_used is None else float(self.duration_max_used)
            ),
            "duration_ks": float(self.duration_ks),
            "duration_n_tail": int(self.duration_n_tail),
            "duration_llr_exp": dict(self.duration_llr_exp),
            "duration_llr_lognormal": dict(self.duration_llr_lognormal),
            "scaling_exponent_fit": float(self.scaling_exponent_fit),
            "scaling_exponent_pred": float(self.scaling_exponent_pred),
            "scaling_gap": float(self.scaling_gap),
            "scaling_r2": float(self.scaling_r2),
            "scaling_durations": self.scaling_durations.tolist(),
            "scaling_mean_sizes": self.scaling_mean_sizes.tolist(),
            "p_mean_size": None if self.p_mean_size is None else float(self.p_mean_size),
            "z_mean_size": None if self.z_mean_size is None else float(self.z_mean_size),
            "p_mean_duration": (
                None if self.p_mean_duration is None else float(self.p_mean_duration)
            ),
            "z_mean_duration": (
                None if self.z_mean_duration is None else float(self.z_mean_duration)
            ),
            "surrogate_summary": dict(self.surrogate_summary),
            "n_trials": int(self.n_trials),
            "n_bins": int(self.n_bins),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def neuronal_avalanches(
    activity: Any,
    *,
    threshold: float = 0.0,
    size_min: float | None = None,
    size_max: float | None = None,
    duration_min: int | None = None,
    duration_max: int | None = None,
    min_avalanches: int = 10,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> AvalancheResult:
    """Extract neuronal avalanches and test power-law, Vuong LLR, and crackling scaling.

    Segments non-straddling contiguous epochs exceeding ``threshold`` (Beggs &
    Plenz, 2003), fits exact bounded/unbounded discrete or continuous power-law
    tails by MLE with KS ``xmin`` selection (Clauset, Shalizi & Newman, 2009),
    compares against exponential and truncated lognormal alternatives on the
    exact same tail via Vuong (1989) likelihood-ratio tests, evaluates the
    crackling-noise scaling relation (Friedman et al., 2012), and runs optional
    within-trial ``"time_shuffle"`` Phipson-Smyth surrogates.

    Args:
        activity: Real finite non-negative 1-D ``(n_bins,)`` or 2-D
            ``(n_trials, n_bins)`` binned activity array.
        threshold: Non-negative threshold separating active bins (``> threshold``).
        size_min: Optional fixed lower bound for size tail fitting (``None``
            selects by KS minimization).
        size_max: Optional upper truncation bound for size tail fitting.
        duration_min: Optional fixed lower bound for duration tail fitting.
        duration_max: Optional upper truncation bound for duration tail fitting.
        min_avalanches: Minimum avalanche count required for non-degenerate fitting.
        null_method: Required keyword-only surrogate scheme (``"time_shuffle"``).
            Within-trial permutations conserve both total size and total
            duration, so ``p_mean_size`` and ``p_mean_duration`` are both
            monotone in ``1 / n_avalanches`` (not independent tests).
        n_surrogates: Required keyword-only number of surrogate draws (``>= 0``).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`AvalancheResult` supporting attribute access, mapping access,
        and ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, or
            ``rng`` is invalid.
        ValueError: If ``activity`` is negative, non-numeric, boolean, complex,
            masked, pandas object, non-finite, wrong rank, or too short; or if
            any hyperparameter or ``signal_class`` is invalid.

    References:
        Beggs, J. M., & Plenz, D. (2003). Neuronal avalanches in neocortical
        circuits. *Journal of Neuroscience*, 23(35), 11167-11177.
        doi:10.1523/JNEUROSCI.23-35-11167.2003

        Clauset, A., Shalizi, C. R., & Newman, M. E. J. (2009). Power-law
        distributions in empirical data. *SIAM Review*, 51(4), 661-703.
        doi:10.1137/070710111

        Friedman, N., Ito, S., Brinkman, B. A. W., Shimono, M., DeVille,
        R. E. L., Dahmen, K. A., Beggs, J. M., & Butler, T. C. (2012).
        Universal critical dynamics in high resolution neuronal avalanche data.
        *Physical Review Letters*, 108(20), 208102.
        doi:10.1103/PhysRevLett.108.208102

        Vuong, Q. H. (1989). Likelihood ratio tests for model selection and
        non-nested hypotheses. *Econometrica*, 57(2), 307-333.
        doi:10.2307/1912557

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    from ._avalanches import _compute_avalanches, _validate_avalanche_inputs

    func_name = "neuronal_avalanches"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    cfg = _validate_avalanche_inputs(
        activity,
        threshold=threshold,
        size_min=size_min,
        size_max=size_max,
        duration_min=duration_min,
        duration_max=duration_max,
        min_avalanches=min_avalanches,
        null_method=null_method,
        n_surrogates=n_surrogates,
        func_name=func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_avalanches(
        cfg, gen=gen, seed_entropy=seed_entropy, checked_class=checked_class
    )
    out["params"]["surrogate_seed_entropy"] = int(seed_entropy)
    return AvalancheResult(**out)

