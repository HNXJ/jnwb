"""Session-stratified minimum detectable effect (MDE), power, and TOST bounds."""

from __future__ import annotations

import math

import numpy as np
from scipy import optimize, stats


def _validate_alpha_power(alpha: float, power: float, *, name: str) -> None:
    if not np.isfinite(alpha) or not (0.0 < alpha < 1.0):
        raise ValueError(f"{name}: alpha must be finite and in (0, 1), got {alpha}")
    if not np.isfinite(power) or not (0.0 < power < 1.0):
        raise ValueError(f"{name}: power must be finite and in (0, 1), got {power}")
    if power <= alpha:
        raise ValueError(f"{name}: power must exceed alpha, got power={power}, alpha={alpha}")


def _two_sided_power_from_ncp(ncp: float, df: int, t_crit: float) -> float:
    return float(stats.nct.sf(t_crit, df, ncp) + stats.nct.cdf(-t_crit, df, ncp))


def paired_t_mde(
    n: int,
    sd: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
) -> float:
    """Minimum detectable effect for a two-sided paired t-test.

    Inverts the exact two-sided noncentral-t power function with ``df = n - 1``.

    Args:
        n: Number of independent paired observations (sessions), ``n >= 2``.
        sd: Standard deviation of paired differences, strictly positive and finite.
        alpha: Two-sided significance level in ``(0, 1)``.
        power: Target statistical power in ``(alpha, 1)``.

    Returns:
        Minimum detectable mean difference in the same units as ``sd``.

    Raises:
        ValueError: On invalid ``n``, ``sd``, ``alpha``, or ``power``.
    """
    if isinstance(n, bool) or not isinstance(n, (int, np.integer)) or int(n) < 2:
        raise ValueError(f"paired_t_mde: n must be an integer >= 2, got {n!r}")
    if not np.isfinite(sd) or float(sd) <= 0.0:
        raise ValueError(f"paired_t_mde: sd must be finite and > 0, got {sd!r}")
    _validate_alpha_power(float(alpha), float(power), name="paired_t_mde")

    n_int = int(n)
    df = n_int - 1
    t_crit = float(stats.t.isf(float(alpha) / 2.0, df))

    def objective(ncp: float) -> float:
        return _two_sided_power_from_ncp(ncp, df, t_crit) - float(power)

    upper = max(t_crit + float(stats.norm.ppf(float(power))) + 2.0, 2.0)
    while objective(upper) < 0.0:
        upper *= 2.0
    ncp_star = float(optimize.brentq(objective, 0.0, upper, xtol=1e-12, rtol=1e-12))
    return float(ncp_star * (float(sd) / math.sqrt(n_int)))


def required_n_paired(
    effect_size: float,
    sd: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    max_n: int = 100_000,
) -> int:
    """Smallest integer sample size reaching target two-sided paired t power.

    Args:
        effect_size: Target nonzero mean difference (sign ignored).
        sd: Standard deviation of paired differences, strictly positive and finite.
        alpha: Two-sided significance level in ``(0, 1)``.
        power: Target statistical power in ``(alpha, 1)``.
        max_n: Upper search cap before raising ``ValueError``.

    Returns:
        Minimum number of paired observations ``n >= 2``.

    Raises:
        ValueError: On invalid inputs or if ``max_n`` is insufficient.
    """
    if not np.isfinite(effect_size) or float(effect_size) == 0.0:
        raise ValueError(f"required_n_paired: effect_size must be finite and nonzero, got {effect_size!r}")
    if not np.isfinite(sd) or float(sd) <= 0.0:
        raise ValueError(f"required_n_paired: sd must be finite and > 0, got {sd!r}")
    _validate_alpha_power(float(alpha), float(power), name="required_n_paired")

    if isinstance(max_n, bool) or not isinstance(max_n, (int, np.integer)) or int(max_n) < 2:
        raise ValueError(f"required_n_paired: max_n must be an integer >= 2, got {max_n!r}")

    target = abs(float(effect_size))
    low = 2
    high = min(16, int(max_n))
    while high < max_n and paired_t_mde(high, float(sd), alpha=alpha, power=power) > target:
        low = high + 1
        high = min(high * 2, max_n)
    if paired_t_mde(high, float(sd), alpha=alpha, power=power) > target:
        raise ValueError(
            f"required_n_paired: target effect {target} not reached by max_n={max_n}"
        )
    while low < high:
        mid = (low + high) // 2
        if paired_t_mde(mid, float(sd), alpha=alpha, power=power) <= target:
            high = mid
        else:
            low = mid + 1
    return int(low)


def session_stratified_mde(
    session_diffs: np.ndarray,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    tost_alpha: float = 0.05,
) -> dict[str, object]:
    """Summarize a paired contrast across independent sessions with MDE and TOST bound.

    Args:
        session_diffs: 1-D array of finite per-session paired differences (``n >= 2``).
        alpha: Two-sided significance level for the t-test, CI, and MDE.
        power: Target statistical power for the MDE in ``(alpha, 1)``.
        tost_alpha: One-sided significance level for the symmetric TOST equivalence bound.

    Returns:
        Dictionary with keys ``n_sessions``, ``mean_diff``, ``sd_diff``, ``se_diff``,
        ``t_stat``, ``p_two_sided``, ``ci95``, ``observed_dz``, ``mde``, and ``tost_bound``.

    Raises:
        ValueError: On non-1-D, non-finite, too-short, or constant inputs, or invalid alphas.
    """
    arr = np.asarray(session_diffs, dtype=float)
    if arr.ndim != 1:
        raise ValueError(
            f"session_stratified_mde: session_diffs must be 1-D, got shape {arr.shape}"
        )
    if arr.size < 2:
        raise ValueError(
            f"session_stratified_mde: need at least 2 sessions, got {arr.size}"
        )
    if not np.all(np.isfinite(arr)):
        bad = int(np.count_nonzero(~np.isfinite(arr)))
        raise ValueError(
            f"session_stratified_mde: session_diffs holds {bad} non-finite value(s)"
        )
    _validate_alpha_power(float(alpha), float(power), name="session_stratified_mde")
    if not np.isfinite(tost_alpha) or not (0.0 < tost_alpha < 0.5):
        raise ValueError(
            f"session_stratified_mde: tost_alpha must be in (0, 0.5), got {tost_alpha!r}"
        )

    n = int(arr.size)
    df = n - 1
    mean_diff = float(np.mean(arr))
    sd_diff = float(np.std(arr, ddof=1))
    if not np.isfinite(sd_diff):
        raise ValueError("session_stratified_mde: computed sd_diff is non-finite")
    if sd_diff == 0.0:
        raise ValueError(
            "session_stratified_mde: session_diffs has zero variance (all values identical)"
        )
    se_diff = float(sd_diff / math.sqrt(n))
    t_stat = float(mean_diff / se_diff)
    p_two_sided = float(2.0 * stats.t.sf(abs(t_stat), df))
    t_ci = float(stats.t.isf(float(alpha) / 2.0, df))
    ci95 = (float(mean_diff - t_ci * se_diff), float(mean_diff + t_ci * se_diff))
    t_tost = float(stats.t.isf(float(tost_alpha), df))
    tost_bound = float(abs(mean_diff) + t_tost * se_diff)
    mde = paired_t_mde(n, sd_diff, alpha=alpha, power=power)

    return {
        "n_sessions": n,
        "mean_diff": mean_diff,
        "sd_diff": sd_diff,
        "se_diff": se_diff,
        "t_stat": t_stat,
        "p_two_sided": p_two_sided,
        "ci95": ci95,
        "observed_dz": float(mean_diff / sd_diff),
        "mde": mde,
        "tost_bound": tost_bound,
    }
