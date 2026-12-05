"""Firing-window helpers and the paired fire-probability test."""

from __future__ import annotations

from typing import Dict, Tuple
import numpy as np
from .._bins import onset_window, refuse_nonfinite_times
from .._rng import RNGLike, surrogate_rng
from .._spread import percentile_interval
from .._units import _REQUIRED, _window_from_positional
from ..permutation import _count_at_least_as_extreme
from ._tests import _tie_tolerance


def _validate_spike_window(spike_times, window_ms, func_name):
    """Validate ``window_ms`` and ``spike_times`` once; return ``(spike_times, start_s, stop_s)``."""
    if not np.all(np.isfinite(window_ms)):
        raise ValueError(f"{func_name}: window_ms={window_ms} must be finite")
    if window_ms[1] <= window_ms[0]:
        raise ValueError(f"{func_name}: window_ms={tuple(window_ms)} has non-positive width")
    spike_times = np.asarray(spike_times, dtype=float)
    if not np.all(np.isfinite(spike_times)):
        raise ValueError(f"{func_name}: spike_times must be finite")
    if spike_times.size > 1 and np.any(np.diff(spike_times) < 0):
        raise ValueError(f"{func_name}: spike_times must be sorted ascending")
    return spike_times, window_ms[0] / 1000.0, window_ms[1] / 1000.0


def _spike_window_bounds(spike_times, onset_s, window_ms, func_name):
    """Validate a spike-window query; return ``(spike_times, start_s, stop_s)``.

    The bounds are in seconds, relative to the onset, for :func:`onset_window`. A reversed or
    zero-width window returned 0 Hz or "did not fire", indistinguishable from a measurement, and
    ``searchsorted`` silently miscounted unsorted spike times.
    """
    if not np.isfinite(onset_s):
        raise ValueError(f"{func_name}: onset_s={onset_s} and window_ms={window_ms} must be finite")
    return _validate_spike_window(spike_times, window_ms, func_name)


def fires_in_window(spike_times: np.ndarray, onset_s: float, *_positional,
                    window_ms=_REQUIRED) -> bool:
    """True iff >=1 spike has ``spike - onset_s`` in ``[window_ms[0]/1000, window_ms[1]/1000)``.

    Selected through :func:`jnwb._bins.onset_window` on an arbitrary onset and window.
    ``spike_times`` must be sorted ascending.

    Raises:
        TypeError: If ``window_ms`` is omitted, passed both positionally and by keyword,
            or given multiple positional values.
        ValueError: If the window has non-positive width (this returned False), a bound or
            spike time is not finite, or ``spike_times`` is not sorted.
    """
    window_ms = _window_from_positional("fires_in_window", "window_ms", window_ms, _positional)
    spike_times, start_s, stop_s = _spike_window_bounds(spike_times, onset_s, window_ms, "fires_in_window")
    lo, hi = onset_window(spike_times, [float(onset_s)], start_s, stop_s)
    return bool(hi[0] > lo[0])


def fire_indicator(spike_times: np.ndarray, onsets_s: np.ndarray, *_positional,
                   window_ms=_REQUIRED) -> np.ndarray:
    """Vectorized boolean fire indicator, one entry per onset, constant window.

    Raises:
        TypeError: If ``window_ms`` is omitted, passed both positionally and by keyword,
            or given multiple positional values.
        ValueError: If ``spike_times``, ``window_ms``, or ``onsets_s`` is invalid or non-finite.
    """
    window_ms = _window_from_positional("fire_indicator", "window_ms", window_ms, _positional)
    spike_times, start_s, stop_s = _validate_spike_window(spike_times, window_ms, "fire_indicator")
    onsets_arr = np.asarray(onsets_s, dtype=float).ravel()
    if not np.all(np.isfinite(onsets_arr)):
        raise ValueError("fire_indicator: onsets_s must be finite")
    if onsets_arr.size == 0:
        return np.zeros(0, dtype=bool)
    lo, hi = onset_window(spike_times, onsets_arr, start_s, stop_s)
    return np.asarray(hi > lo, dtype=bool)


def paired_fire_prob_test(
    fires_target: np.ndarray,
    fires_null: np.ndarray,
    n_shuffles: int,
    n_bootstrap: int,
    rng: RNGLike,
) -> Dict:
    """Paired binary test: P(fire | target window) vs P(fire | paired baseline window).

    Two plain boolean arrays, an explicit RNG, and shuffle/bootstrap counts in.

    Significance: shuffle-null on which member of each trial's pair counts as "target"
    (sign-flip of the paired difference), alternative="greater" (tests whether the target
    window's fire probability exceeds the paired baseline's). Risk-difference CI: paired
    bootstrap over trials (percentile method) -- distinct RNG draws from the shuffle-null so the
    hypothesis test and the interval don't share randomness. Odds ratio: McNemar-style
    discordant-pair estimator with Haldane-Anscombe continuity correction (avoids div-by-zero
    when one discordant count is 0).

    Args:
        fires_target: (n,) bool array, one entry per paired trial.
        fires_null: (n,) bool array, the paired baseline/control condition.
        n_shuffles: number of sign-flip draws for the shuffle-null p-value; at least 1.
        n_bootstrap: number of paired-bootstrap draws for the risk-difference CI; at least 1.
        rng: an int seed, a numpy.random.Generator, or None for fresh OS entropy.

    Returns:
        dict with p_fire_target, p_fire_baseline, risk_difference (+ CI),
        odds_ratio (+ CI), p_value_fire_shuffle, n_trials, scheme (``'sign_flip'``: the
        null flips each pair's sign) and ``surrogate_seed_entropy`` (the entropy the flips
        and the bootstrap ran on). The risk difference, the odds
        ratio and p_value_fire_shuffle are NaN when fewer than 2 paired trials are available.

    References:
        Pitman, E. J. G. (1937). Significance tests which may be applied to
        samples from any populations. J. R. Stat. Soc. B.
        doi:10.2307/2984124 -- the shuffle-null on which member of each pair
        counts as target, a sign-flip of the paired difference. The p-value is
        the exact Monte Carlo form (1 + k)/(B + 1):
        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero. Stat. Appl. Genet. Mol. Biol. doi:10.2202/1544-6115.1585. The
        risk-difference interval is a paired percentile bootstrap and the odds
        ratio a McNemar-style discordant-pair estimate, neither paper's.

    Raises:
        TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
        ValueError: `fires_target` and `fires_null` differ in length, or `n_shuffles` or
            `n_bootstrap` is below 1.
    """
    rng, seed_entropy = surrogate_rng(rng, "paired_fire_prob_test")
    refuse_nonfinite_times(fires_target, "paired_fire_prob_test", "fires_target")
    refuse_nonfinite_times(fires_null, "paired_fire_prob_test", "fires_null")
    t = np.asarray(fires_target, dtype=bool)
    u = np.asarray(fires_null, dtype=bool)
    # `n = min(len(t), len(u))` silently paired trial i of one condition with trial i of
    # the other and dropped the remainder, so lengths 8 and 4 returned a confident
    # risk_difference of 0.5 over four pairings that do not correspond to the same trials.
    # `shuffle_pvalue_paired` already refuses exactly this, and its docstring names the harm.
    if len(t) != len(u):
        raise ValueError(
            f"paired_fire_prob_test: fires_target and fires_null must be paired (equal "
            f"length); got {len(t)} and {len(u)}. Trials were silently truncated to the "
            "shorter of the two, which pairs unrelated trials."
        )
    if n_shuffles < 1:
        raise ValueError(f"paired_fire_prob_test: n_shuffles must be >= 1, got {n_shuffles}")
    if n_bootstrap < 1:
        raise ValueError(f"paired_fire_prob_test: n_bootstrap must be >= 1, got {n_bootstrap}")
    n = len(t)
    if n < 2:
        return {
            "p_fire_target": float(np.mean(t)) if len(t) else float("nan"),
            "p_fire_baseline": float(np.mean(u)) if len(u) else float("nan"),
            "risk_difference": float("nan"),
            "risk_difference_ci_lo": float("nan"),
            "risk_difference_ci_hi": float("nan"),
            "odds_ratio": float("nan"),
            "odds_ratio_ci_lo": float("nan"),
            "odds_ratio_ci_hi": float("nan"),
            "p_value_fire_shuffle": float("nan"),
            "n_trials": int(n),
            "scheme": "sign_flip",
            "surrogate_seed_entropy": seed_entropy,
        }

    ta = t.astype(float)
    ua = u.astype(float)
    diff = ta - ua
    obs = float(np.mean(diff))
    p_target = float(np.mean(ta))
    p_null = float(np.mean(ua))

    flips = rng.choice(np.array([-1.0, 1.0]), size=(n_shuffles, n))
    null_dist = flips @ diff / n
    k = _count_at_least_as_extreme(null_dist, obs, "greater", atol=_tie_tolerance(diff))
    p_value = (1.0 + k) / (n_shuffles + 1.0)

    boot_idx = rng.integers(0, n, size=(n_bootstrap, n))
    boot_diffs = diff[boot_idx].mean(axis=1)
    ci_lo, ci_hi = percentile_interval(boot_diffs, 0.95)

    n10 = float(np.sum((ta == 1) & (ua == 0)))
    n01 = float(np.sum((ta == 0) & (ua == 1)))
    n10c, n01c = n10 + 0.5, n01 + 0.5
    odds_ratio = n10c / n01c
    se_log_or = float(np.sqrt(1.0 / n10c + 1.0 / n01c))
    log_or = float(np.log(odds_ratio))
    or_ci_lo = float(np.exp(log_or - 1.96 * se_log_or))
    or_ci_hi = float(np.exp(log_or + 1.96 * se_log_or))

    return {
        "p_fire_target": p_target,
        "p_fire_baseline": p_null,
        "risk_difference": obs,
        "risk_difference_ci_lo": float(ci_lo),
        "risk_difference_ci_hi": float(ci_hi),
        "odds_ratio": float(odds_ratio),
        "odds_ratio_ci_lo": or_ci_lo,
        "odds_ratio_ci_hi": or_ci_hi,
        "p_value_fire_shuffle": float(p_value),
        "n_trials": int(n),
        "scheme": "sign_flip",
        "surrogate_seed_entropy": seed_entropy,
    }


def rate_in_window(spike_times: np.ndarray, onset_s: float, *_positional,
                   window_ms: Tuple[float, float] = _REQUIRED) -> float:
    """Firing rate (Hz) of spikes with ``spike - onset_s`` in ``[window_ms[0]/1000, window_ms[1]/1000)``.

    Rate-valued sibling of ``fires_in_window`` (spike count divided by window width).
    ``spike_times`` must be sorted ascending.

    Raises:
        TypeError: If ``window_ms`` is omitted, passed both positionally and by keyword,
            or given multiple positional values.
        ValueError: If the window has non-positive width, ``onset_s``, the window or a spike
            time is not finite, or ``spike_times`` is not sorted. The first two returned 0.0 Hz,
            indistinguishable from a silent unit; unsorted spike times were miscounted.
    """
    window_ms = _window_from_positional("rate_in_window", "window_ms", window_ms, _positional)
    spike_times, start_s, stop_s = _spike_window_bounds(spike_times, onset_s, window_ms, "rate_in_window")
    lo, hi = onset_window(spike_times, [float(onset_s)], start_s, stop_s)
    n = int(hi[0] - lo[0])
    return n / ((window_ms[1] - window_ms[0]) / 1000.0)
