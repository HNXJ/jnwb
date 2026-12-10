r"""
jnwb.onset_fitting -- causal PSTH smoothing + causality-bounded exponential onset-latency fit.

All functions take plain (t, rate) arrays. ``causal_exp_smooth`` applies a forward-only
exponential kernel so post-onset activity cannot leak into pre-onset bins. ``fit_exponential_onset``
constrains onset time t0 inside caller-supplied bounds during the fit (not as a post-hoc filter).

See ``tests/test_onset_fitting.py`` for synthetic recovery checks before trusting on real data.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import least_squares, minimize_scalar

from ._bins import refuse_nonfinite_times
from ._spread import is_constant, r_squared
from ._units import resolve_unit_alias
from .unit_quality import _positive_finite

_BOUNDARY_TOL_FLOOR = 1e-9  # t0-boundary tolerance floor; numerical guard, no external source
_BOUNDARY_TOL_ULPS = 100.0  # t0-boundary tolerance in ulps of the bounds' span; numerical guard, no external source

DEFAULT_TAU_MS = 30.0


def causal_exp_smooth(rate: np.ndarray, bin_ms: float, tau_ms: float = DEFAULT_TAU_MS) -> np.ndarray:
    r"""Causal (forward-only) exponential-kernel smoothing of an already-binned rate trace.

    Same kernel construction (finite window of 5*tau_ms, normalized, left-edge-padded
    causal convolution using edge-value rate[0]), generalized to operate on a pre-binned rate array
    rather than raw spike times. Edge-padding preserves constant baseline firing rates without
    artificial startup depression.

    ESTIMATOR LATENCY PROPERTIES & HAZARD:
    A causal filter introduces an intrinsic group delay and time shift:
    - Impulse response centroid (mean delay):
        \bar{t} = \int_0^\infty t (1/\tau) e^{-t/\tau} dt \approx \tau_ms
    - Step response 50% amplitude rise delay:
        t_{50%} = \tau_ms \cdot \ln(2) \approx 0.693 \cdot \tau_ms
    - Step response 10% amplitude rise delay:
        t_{10%} = \tau_ms \cdot \ln(1/0.9) \approx 0.105 \cdot \tau_ms

    For a latency read as a threshold crossing on the smoothed trace,
    t_{observed} = t_{signal} + t_{estimator}(\tau_ms, bin_ms), and the filter delay is to be
    subtracted only from such a crossing.
    ``fit_exponential_onset``, which is the operation this module routes onsets to, is not a
    threshold crossing -- it fits t0 as the takeoff parameter of ``onset_model`` -- so no
    filter delay is subtracted from its t0.
    Sweeping tau_ms tells the two readouts apart: on a 1 ms unit step the half-amplitude
    crossing tracks the filter at about tau_ms*ln(2), while the fitted t0 on that step holds a
    tau-invariant -0.9 ms that follows bin_ms instead, measured at -0.118, -0.365, -0.860,
    -1.854 and -4.805 ms for bin_ms of 0.25, 0.5, 1, 2 and 5. That invariance belongs to the
    step response: on a graded rise the smoothed trace no longer has the model's shape, and
    the fitted t0 moves with tau_ms by an amount that depends on the rise as well as the
    filter, so no fixed correction removes it.
    Do NOT interpret cross-band or cross-condition onset latency differences as biological
    timing differences without holding tau_ms fixed across every condition and band compared,
    for either readout: a latency difference between two traces smoothed at different tau_ms
    values is a difference between the filters, as is one between bandpass envelopes with
    differing rise kinetics.

    rate: (n_times,) binned rate (Hz or counts, either works -- only smoothing, no rescaling).
    Returns smoothed rate, same shape as input.

    Raises:
        ValueError: If ``rate`` is not one-dimensional or ``bin_ms`` or ``tau_ms`` is not
            finite and positive.

    References:
        Nawrot, M. P., Aertsen, A., & Rotter, S. (1999). Single-trial estimation
        of neuronal firing rates: from single-neuron spike trains to population
        activity. J. Neurosci. Methods. doi:10.1016/s0165-0270(99)00127-2 --
        single-trial rate estimation by causal kernel smoothing. This smooths an
        already-binned rate with a finite 5-tau exponential window, left-edge
        padded, not spike times.
    """
    tau_ms = _positive_finite(tau_ms, "tau_ms", "causal_exp_smooth")
    bin_ms = _positive_finite(bin_ms, "bin_ms", "causal_exp_smooth")
    rate = np.asarray(rate, dtype=float)
    if rate.ndim != 1:
        raise ValueError(f"causal_exp_smooth: rate must be one-dimensional, got shape {rate.shape}")
    if rate.size == 0:
        return np.empty(0, dtype=float)
    t_filter = np.arange(0, 5 * tau_ms, bin_ms)
    if t_filter.size == 0:
        t_filter = np.array([0.0])
    h = np.exp(-t_filter / tau_ms)
    h /= h.sum()
    padded = np.concatenate([np.full(len(h) - 1, rate[0]), rate])
    smoothed = np.convolve(padded, h, mode="valid")
    return smoothed[: rate.size]


def causal_gaussian_smooth(rate: np.ndarray, sigma_bins: float) -> tuple[np.ndarray, float]:
    """Causal (past-only) Gaussian smoothing of an already-binned rate trace, with its mean lag.

    The kernel is w[j] proportional to exp(-j**2 / (2 sigma**2)) for j = 0..ceil(4 sigma), with j
    in bins into the past, normalised. The left edge is padded with rate[0], as in
    ``causal_exp_smooth``, so the output at bin t depends on rate[t], rate[t-1], ... only.
    A NaN in rate[k] makes smoothed[k : k + ceil(4 sigma) + 1] NaN, so a NaN in rate[0] fills the
    first window; nothing is imputed.

    mean_lag_bins is the exact centroid of the kernel applied, sum(j w[j]) / sum(w[j]). It
    is close to sigma * sqrt(2/pi), about 0.798 sigma bins: up to sigma = 20 it is within about
    1/pi bin of it (sigma = 7.5 gives about 5.7 bins against 5.98), and beyond that the 4-sigma
    truncation widens the gap slowly (0.34 bin at sigma = 100, 0.54 at sigma = 1000). A
    step's half-rise on the smoothed trace falls at the kernel's median, about 0.674 sigma bins,
    not at this centroid: at sigma 20 it is 13 bins against a centroid of 15.6. The two differ
    by about 0.12 sigma bins, so report a step's half-rise and the mean lag as separate numbers.

    rate: (n_times,) binned rate, in any units (only smoothing, no rescaling).
    sigma_bins: Gaussian standard deviation, in bins.
    Returns (smoothed, mean_lag_bins): the smoothed rate, same shape as the input, and the lag.

    Raises:
        ValueError: If ``rate`` is not one-dimensional or ``sigma_bins`` is not finite and
            positive.

    References:
        Nawrot, M. P., Aertsen, A., & Rotter, S. (1999). Single-trial estimation
        of neuronal firing rates: from single-neuron spike trains to population
        activity. J. Neurosci. Methods. doi:10.1016/s0165-0270(99)00127-2 --
        single-trial rate estimation by kernel smoothing. Nawrot's causal kernels
        are the exponential and the alpha; the past-only truncated Gaussian is
        jnwb's. It applies to an already-binned rate, not spike times,
        and returns the kernel's exact centroid as the mean lag alongside it.
    """
    sigma = _positive_finite(sigma_bins, "sigma_bins", "causal_gaussian_smooth")
    j = np.arange(int(np.ceil(4.0 * sigma)) + 1)
    raw = np.exp(-(j ** 2) / (2.0 * sigma ** 2))
    mean_lag = float(np.sum(j * raw) / np.sum(raw))
    w = raw / raw.sum()
    rate = np.asarray(rate, dtype=float)
    if rate.ndim != 1:
        raise ValueError(f"causal_gaussian_smooth: rate must be one-dimensional, got shape {rate.shape}")
    if rate.size == 0:
        return np.empty(0, dtype=float), mean_lag
    padded = np.concatenate([np.full(len(w) - 1, rate[0]), rate])
    smoothed = np.convolve(padded, w, mode="valid")
    return smoothed, mean_lag


def onset_model(t: np.ndarray, t0: float, tau: float, amplitude: float, baseline: float) -> np.ndarray:
    """rate(t) = baseline for t < t0, baseline + amplitude*(1-exp(-(t-t0)/tau)) for t >= t0.

    Raises:
        ValueError: If any argument is not finite, or ``tau`` is not positive (0 gives NaN at
            ``t0``, a negative ``tau`` grows without bound).
    """
    refuse_nonfinite_times(t, "onset_model", "t")
    for _name, _value in (("t0", t0), ("tau", tau), ("amplitude", amplitude),
                          ("baseline", baseline)):
        refuse_nonfinite_times(_value, "onset_model", _name)
    if not tau > 0:
        raise ValueError(f"onset_model: tau must be positive; got {tau!r}.")
    t = np.asarray(t, dtype=float)
    out = np.full_like(t, baseline, dtype=float)
    mask = t >= t0
    out[mask] = baseline + amplitude * (1.0 - np.exp(-(t[mask] - t0) / tau))
    return out


def fit_exponential_onset(
    t_ms: np.ndarray,
    rate: np.ndarray,
    t0_bounds_ms: tuple[float | None, float | None] | None = None,
    tau_bounds_ms: tuple[float, float] | None = None,
    baseline_window_ms: tuple[float, float] | None = None,
    min_amplitude: float = 0.0,
    t0_grid_step_ms: float | None = None,
    *,
    t0_bounds: tuple[float | None, float | None] | None = None,
    tau_bounds: tuple[float, float] | None = None,
    baseline_window: tuple[float, float] | None = None,
    t0_grid_step: float | None = None,
) -> dict:
    """Grid-search-over-t0, then bounded nonlinear least-squares fit of ``onset_model``.

    Why a grid: a joint 4-parameter fit (t0, tau, amplitude, baseline optimized
    together) is non-identifiable on real PSTHs -- for a smooth, gradually
    ramping rise (as opposed to the clean single-population step-like rises used in this
    module's original synthetic self-test), an early t0 paired with a large tau reproduces
    almost the same curve as a true later t0 with small tau, so the joint optimizer routinely
    slid to the degenerate t0~0 corner of that tradeoff. On gradually ramping real PSTHs a
    joint fit can therefore return physically implausible near-zero onsets -- a joint fit
    cannot be trusted on smooth multi-population rises.
    Fix: t0 is swept over a grid spanning [t0_lo, t0_hi] at t0_grid_step resolution; at EACH
    candidate t0, only (tau, amplitude, baseline) are fit (3 free parameters, much better
    conditioned since t0 no longer trades off against tau within the same optimization). The
    grid point with lowest SSE is then locally refined with a joint 4-parameter fit tightly
    bounded to +/- t0_grid_step around the grid winner, for sub-grid t0 precision without
    reopening the wide-range degeneracy the grid search exists to avoid.

    Every time parameter here is in the unit of the time axis, which is `t_ms`:
    milliseconds. They used to be named `t0_bounds`, `tau_bounds`, `baseline_window` and
    `t0_grid_step`, none of which said so, in a package where 23 other parameters carry
    `_ms` and 7 carry `_s`. The old spellings still work; passing a name and its alias
    with different values is an error rather than a silent precedence rule.

    t0_bounds_ms: (lo, hi) in ms; None on either side defaults to the trace's own
    [min(t), max(t)]. Left unset, the bounds are (0.0, None): t0 from 0 ms to the end of
    the trace, so a trace that ends at or before 0 ms needs explicit bounds. Enforces
    causality BY CONSTRUCTION -- t0 cannot leave [lo, hi]
    regardless of what the data would otherwise support (see module docstring).
    baseline_window_ms: (lo, hi) in ms; if None, uses the first 10% of
    samples as the baseline-rate initial guess (fit still frees baseline as a parameter).
    min_amplitude: lower bound on the fitted amplitude (0.0 permits a flat/no-rise fit, which
    is the correct behavior when a class genuinely does not respond in a given area).

    Returns dict: t0, tau, amplitude, baseline, r2, converged, cost.

    Raises:
        ValueError: If ``t_ms`` or ``rate`` holds a non-finite value, if ``t_ms``
            and ``rate`` are not 1-D of one length, or ``rate`` is
            constant: a flat trace has no onset, and every ``t0`` fits it equally well.
    """
    t0_bounds_unset = t0_bounds_ms is None and t0_bounds is None
    t0_bounds_ms = resolve_unit_alias(
        t0_bounds_ms, t0_bounds, canonical_name="t0_bounds_ms",
        alias_name="t0_bounds", func_name="fit_exponential_onset",
        default=(0.0, None),
    )
    tau_bounds_ms = resolve_unit_alias(
        tau_bounds_ms, tau_bounds, canonical_name="tau_bounds_ms",
        alias_name="tau_bounds", func_name="fit_exponential_onset",
        default=(1.0, 150.0),
    )
    baseline_window_ms = resolve_unit_alias(
        baseline_window_ms, baseline_window, canonical_name="baseline_window_ms",
        alias_name="baseline_window", func_name="fit_exponential_onset",
        default=None,
    )
    if baseline_window_ms is not None:
        try:
            b_lo, b_hi = baseline_window_ms
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"fit_exponential_onset: baseline_window_ms must be a finite (lo, hi) pair; got {baseline_window_ms!r}."
            ) from exc
        if (
            isinstance(b_lo, bool)
            or isinstance(b_hi, bool)
            or not (np.isfinite(b_lo) and np.isfinite(b_hi))
            or float(b_lo) >= float(b_hi)
        ):
            raise ValueError(
                f"fit_exponential_onset: baseline_window_ms must be a finite (lo, hi) pair with lo < hi; got {baseline_window_ms!r}."
            )
    t0_grid_step_ms = resolve_unit_alias(
        t0_grid_step_ms, t0_grid_step, canonical_name="t0_grid_step_ms",
        alias_name="t0_grid_step", func_name="fit_exponential_onset",
        default=5.0,
    )

    t_ms = np.asarray(t_ms, dtype=float)
    rate = np.asarray(rate, dtype=float)
    refuse_nonfinite_times(t_ms, "fit_exponential_onset", "t_ms")
    refuse_nonfinite_times(rate, "fit_exponential_onset", "rate")
    if t_ms.ndim != 1 or rate.shape != t_ms.shape:
        raise ValueError(
            f"fit_exponential_onset: t_ms and rate must be 1-D and of one length, got shapes "
            f"{t_ms.shape} and {rate.shape}."
        )
    if t_ms.size < 4:
        raise ValueError(f"need at least 4 time points to fit, got {t_ms.size}")
    if is_constant(rate):
        # Every onset time fits a flat trace equally well: the fit returned the upper t0
        # bound, with an amplitude at its 1e-6 floor and r2 NaN, as though it were measured.
        raise ValueError(
            f"fit_exponential_onset: rate is constant ({rate[0]:g} throughout), so it has no "
            "rise and no onset time to fit."
        )

    t0_lo = t0_bounds_ms[0] if t0_bounds_ms[0] is not None else float(t_ms.min())
    t0_hi = t0_bounds_ms[1] if t0_bounds_ms[1] is not None else float(t_ms.max())
    if t0_hi <= t0_lo:
        if t0_bounds_unset:
            raise ValueError(
                f"t0 bounds are empty: [{t0_lo}, {t0_hi}]. t0_bounds_ms was not given, so the "
                f"default lower bound of 0 ms applies and the trace ends at {t0_hi} ms. Pass "
                "t0_bounds_ms, with (None, None) for the trace's own range."
            )
        raise ValueError(f"t0 bounds are empty: [{t0_lo}, {t0_hi}]")
    tau_lo, tau_hi = tau_bounds_ms

    rate_mean = float(rate.mean())
    rate_centered = rate - rate_mean

    def _varproj_solve(t0_val: float, tau_val: float) -> tuple[float, float, float]:
        phi = np.where(t_ms >= t0_val, 1.0 - np.exp(-np.maximum(0.0, t_ms - t0_val) / tau_val), 0.0)
        m_phi = float(phi.mean())
        d_phi = phi - m_phi
        s_pp = float(np.dot(d_phi, d_phi))
        amp_val = float(np.dot(d_phi, rate_centered) / s_pp) if s_pp > 0.0 else float(min_amplitude)
        if amp_val < min_amplitude:
            amp_val = float(min_amplitude)
        base_val = float(rate_mean - amp_val * m_phi)
        resid = base_val + amp_val * phi - rate
        return 0.5 * float(np.dot(resid, resid)), amp_val, base_val

    grid = np.arange(t0_lo, t0_hi + t0_grid_step_ms, t0_grid_step_ms)
    grid = grid[grid <= t0_hi]
    if grid.size == 0 or grid[-1] < t0_hi:
        grid = np.append(grid, t0_hi)

    taus_coarse = np.geomspace(tau_lo, tau_hi, 32) if tau_lo < tau_hi else np.array([tau_lo])
    coarse_costs = np.empty(grid.size, dtype=float)
    for idx_g, t0_cand in enumerate(grid):
        dt = np.maximum(0.0, t_ms - t0_cand)
        phi_m = np.where(t_ms[None, :] >= t0_cand, 1.0 - np.exp(-dt[None, :] / taus_coarse[:, None]), 0.0)
        m_phi_m = phi_m.mean(axis=1, keepdims=True)
        d_phi_m = phi_m - m_phi_m
        s_pp_m = np.einsum("kt,kt->k", d_phi_m, d_phi_m)
        raw_amp = np.divide(d_phi_m @ rate_centered, s_pp_m, out=np.full(taus_coarse.size, float(min_amplitude)), where=s_pp_m > 0.0)
        amp_m = np.maximum(raw_amp, float(min_amplitude))
        base_m = rate_mean - amp_m * m_phi_m[:, 0]
        resid_m = base_m[:, None] + amp_m[:, None] * phi_m - rate[None, :]
        coarse_costs[idx_g] = 0.5 * float(np.min(np.einsum("kt,kt->k", resid_m, resid_m)))

    top_idx = np.argsort(coarse_costs)[:5]
    cand_indices = sorted({j for i in top_idx for j in (i - 1, i, i + 1) if 0 <= j < grid.size})

    best_cost, best_t0, best_tau, best_amp, best_base = None, None, None, None, None
    log_lo, log_hi = (float(np.log(tau_lo)), float(np.log(tau_hi))) if tau_lo < tau_hi else (0.0, 0.0)
    for idx_g in cand_indices:
        t0_cand = float(grid[idx_g])
        if tau_lo < tau_hi:
            opt = minimize_scalar(
                lambda lt, _t0=t0_cand: _varproj_solve(_t0, float(np.exp(lt)))[0],
                bounds=(log_lo, log_hi),
                method="bounded",
                options={"xatol": 1e-6},
            )
            tau_opt = float(np.exp(opt.x))
        else:
            tau_opt = float(tau_lo)
        cost_val, amp_val, base_val = _varproj_solve(t0_cand, tau_opt)
        if best_cost is None or cost_val < best_cost:
            best_cost, best_t0, best_tau, best_amp, best_base = cost_val, t0_cand, tau_opt, amp_val, base_val

    # Local refinement: joint 4-parameter fit, t0 tightly bounded around the grid winner so the
    # wide-range t0/tau tradeoff cannot reopen, seeded at the winning grid point's own solution.
    refine_lo = max(t0_lo, best_t0 - t0_grid_step_ms)
    refine_hi = min(t0_hi, best_t0 + t0_grid_step_ms)
    tau0, amp0_r, base0_r = best_tau, best_amp, best_base

    def resid4(params):
        t0, tau, amp, base = params
        return onset_model(t_ms, t0, tau, amp, base) - rate

    lb = [refine_lo, tau_lo, min_amplitude, -np.inf]
    ub = [refine_hi, tau_hi, np.inf, np.inf]
    x0 = np.clip([best_t0, tau0, amp0_r, base0_r], lb, ub)
    res = least_squares(resid4, x0=x0, bounds=(lb, ub))

    t0, tau, amp, base = (float(v) for v in res.x)
    pred = onset_model(t_ms, t0, tau, amp, base)
    ss_res = float(np.sum((rate - pred) ** 2))
    ss_tot = float(np.sum((rate - rate.mean()) ** 2))
    r2 = r_squared(ss_res, ss_tot)

    # Boundary constraint status on outer t0_bounds:
    # "lower" | "upper" means the optimizer solution is constrained against outer bounds.
    span = max(t0_hi - t0_lo, 1.0)
    tol = max(np.finfo(float).eps * span * _BOUNDARY_TOL_ULPS, _BOUNDARY_TOL_FLOOR)
    if (res.active_mask[0] == -1 and refine_lo == t0_lo) or (t0 <= t0_lo + tol):
        bound_status = "lower"
    elif (res.active_mask[0] == 1 and refine_hi == t0_hi) or (t0 >= t0_hi - tol):
        bound_status = "upper"
    else:
        bound_status = None

    return {
        "t0": t0, "tau": tau, "amplitude": amp, "baseline": base,
        "r2": r2, "converged": bool(res.success), "cost": float(res.cost),
        "bound_status": bound_status,
    }
