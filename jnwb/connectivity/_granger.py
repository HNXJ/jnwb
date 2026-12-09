"""Granger causality: VAR fits, lag selection, residual diagnostics, and the time- and frequency-domain estimators."""

from __future__ import annotations

import logging
import warnings
from typing import Any, Dict, List, Optional, Tuple, Union
import numpy as np
from .._backend import CPU, CUDA, resolve_device, warn_device_fallback, warn_no_gpu_path
from .._spread import is_constant
from .._layout import require_trial_length
from .._rng import Default, RNGLike, resolve_seed_alias
from .._units import REQUIRED, _OMITTED, _check_signal_class, require_positive_fs, resolve_unit_alias
from scipy import signal, stats
from ..spectral import CANONICAL_BANDS
from ..spectral._coupling import MIN_IDENTIFIABLE_SEGMENTS, welch_segment_count
from ._common import (
    DirectedResult,
    _fixed_order,
    _surrogate_derangement,
    _surrogate_p,
    _surrogate_rng,
    _surrogate_scheme,
    _surrogate_source,
)
from ._trials import _detrend_trials, _pair_trials, as_trials

_NEG_SPECTRAL_TOL = 1e-8  # negative spectral GC beyond this is unstable; numerical, no source

log = logging.getLogger(__package__)


def _residual_variance(residuals: np.ndarray) -> float:
    """Maximum-likelihood residual variance: RSS divided by the sample count N.

    Took an ``n_params`` argument until 0.2.5 and never read it, so both call sites passed a
    parameter count into a divisor that was always ``N``. Removed rather than honoured: the
    ML convention is what the Geweke log ratio wants.
    """
    n = len(residuals)
    return float(np.sum(np.asarray(residuals, dtype=float) ** 2) / max(n, 1))


def _ridge_lstsq(A: np.ndarray, b: np.ndarray, ridge: float) -> np.ndarray:
    """Least squares with optional ridge on non-intercept columns."""
    if not np.isfinite(ridge):
        raise ValueError(f"_ridge_lstsq: ridge must be finite, got {ridge}")
    if ridge <= 0:
        beta, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
        return beta
    n_col = A.shape[1]
    ata = A.T @ A
    # Do not ridge the intercept (column 0)
    pen = np.eye(n_col) * ridge
    pen[0, 0] = 0.0
    return np.linalg.solve(ata + pen, A.T @ b)


def fit_var_bivariate(
    x: np.ndarray,
    y: np.ndarray,
    order: int,
    device: str = "cpu",
    ridge: float = 0.0,
    return_residuals: bool = False,
    context: str = "fit_var_bivariate",
    ran_on: Optional[list] = None,
) -> Union[Tuple[float, float], Tuple[float, float, np.ndarray, np.ndarray]]:
    """
    Fit restricted and unrestricted VAR(p) models for bivariate Granger causality.

    Model 1 (restricted):   x(t) = c + sum_{i=1}^p a_i x(t-i) + e_r(t)
    Model 2 (unrestricted): x(t) = c + sum_{i=1}^p a_i x(t-i) + sum_{i=1}^p b_i y(t-i) + e_u(t)

    Returns:
        var_restricted: Residual variance of the restricted model (RSS / N).
        var_unrestricted: Residual variance of the unrestricted model (RSS / N).
        residuals_restr (optional): Residual time series of the restricted model.
        residuals_unrestr (optional): Residual time series of the unrestricted model.

    Args:
        context: The public function the caller invoked, used in device warnings.
            `fit_var_bivariate` is not exported, so naming it sends the reader to code
            they did not call.
        ran_on: When given, receives the device this fit ran on, so a caller that fits
            many times can tell whether one of them fell back.
    """
    resolved = resolve_device(device, context=context, prefer="cupy")
    if resolved == CUDA and ridge > 0:
        # The GPU branch solves by lstsq only; the ridge penalty is applied in the CPU
        # branch below. Requesting both used to skip the GPU with nothing said.
        warn_no_gpu_path(
            context, "the ridge-penalised solver has no GPU path (pass ridge=0 to use "
                     "the GPU)")
    if resolved == CUDA and ridge <= 0:
        try:
            import cupy as cp

            x_gpu = cp.asarray(x)
            y_gpu = cp.asarray(y)
            n = len(x_gpu)
            if n <= order * 2 + 1:
                raise ValueError(
                    f"fit_var_bivariate requires n > 2*order+1; got n={n}, order={order}"
                )

            target = x_gpu[order:]
            n_samples = len(target)

            X_reg = cp.zeros((n_samples, order + 1))
            X_reg[:, 0] = 1.0
            for i in range(1, order + 1):
                X_reg[:, i] = x_gpu[order - i : n - i]

            XY_reg = cp.zeros((n_samples, 2 * order + 1))
            XY_reg[:, 0] = 1.0
            for i in range(1, order + 1):
                XY_reg[:, i] = x_gpu[order - i : n - i]
                XY_reg[:, order + i] = y_gpu[order - i : n - i]

            beta_restr, _, _, _ = cp.linalg.lstsq(X_reg, target, rcond=None)
            residuals_restr = target - X_reg @ beta_restr
            var_restricted = float(
                (cp.sum(residuals_restr**2) / max(n_samples, 1)).get()
            )

            beta_unrestr, _, _, _ = cp.linalg.lstsq(XY_reg, target, rcond=None)
            residuals_unrestr = target - XY_reg @ beta_unrestr
            var_unrestricted = float(
                (cp.sum(residuals_unrestr**2) / max(n_samples, 1)).get()
            )

            if return_residuals:
                result = (
                    var_restricted,
                    var_unrestricted,
                    cp.asnumpy(residuals_restr),
                    cp.asnumpy(residuals_unrestr),
                )
            else:
                result = (var_restricted, var_unrestricted)
            if ran_on is not None:
                ran_on.append(CUDA)
            return result
        except Exception as e:
            warn_device_fallback(context, e)
            log.warning(f"CUDA VAR fitting failed: {e}. Falling back to CPU.")

    # CPU implementation
    n = len(x)
    if n <= order * 2 + 1:
        raise ValueError(
            f"fit_var_bivariate requires n > 2*order+1; got n={n}, order={order}"
        )

    target = x[order:]
    n_samples = len(target)

    X_reg = np.zeros((n_samples, order + 1))
    X_reg[:, 0] = 1.0
    for i in range(1, order + 1):
        X_reg[:, i] = x[order - i : n - i]

    XY_reg = np.zeros((n_samples, 2 * order + 1))
    XY_reg[:, 0] = 1.0
    for i in range(1, order + 1):
        XY_reg[:, i] = x[order - i : n - i]
        XY_reg[:, order + i] = y[order - i : n - i]

    beta_restr = _ridge_lstsq(X_reg, target, ridge)
    residuals_restr = target - X_reg @ beta_restr
    var_restricted = _residual_variance(residuals_restr)

    beta_unrestr = _ridge_lstsq(XY_reg, target, ridge)
    residuals_unrestr = target - XY_reg @ beta_unrestr
    var_unrestricted = _residual_variance(residuals_unrestr)

    if ran_on is not None:
        ran_on.append(CPU)
    if return_residuals:
        return var_restricted, var_unrestricted, residuals_restr, residuals_unrestr
    return float(var_restricted), float(var_unrestricted)


def _info_criterion(n_samples: int, rss_var: float, n_params: int, criterion: str) -> float:
    """Computes information criterion using ML residual variance sigma2 = RSS / N."""
    if rss_var <= 0 or not np.isfinite(rss_var):
        return float("inf")
    sigma2 = float(rss_var)
    ll_term = n_samples * np.log(sigma2)
    if criterion == "aic":
        return float(ll_term + 2 * n_params)
    if criterion == "bic":
        return float(ll_term + n_params * np.log(n_samples))
    if criterion == "hqic":
        return float(ll_term + 2 * n_params * np.log(np.log(max(n_samples, 3))))
    raise ValueError(f"Unknown criterion={criterion!r}")


def select_optimal_lag(
    x: np.ndarray,
    y: np.ndarray,
    max_lag: int = 10,
    device: str = "cpu",
    criterion: str = "aic",
    ridge: float = 0.0,
    context: str = "select_optimal_lag",
    ran_on: Optional[list] = None,
) -> int:
    """
    Select optimal VAR order p using AIC, BIC, or HQIC on the unrestricted model.

    Every candidate order is scored on one sample, the ``n - max_order`` targets left after
    trimming ``max_order`` presample values, where ``max_order`` is ``max_lag`` capped at
    ``(n - 2) // 3``. The criteria then differ only through the model, as in
    :func:`granger` (Lütkepohl 2005, section 4.3). Each order used to be scored on its own
    ``n - p`` targets, so a higher order was compared on fewer samples.

    ``ran_on``, when given, receives the device of every fit, as in
    :func:`fit_var_bivariate`.
    """
    n = len(x)
    best_ic = float("inf")
    opt_lag = 1

    actual_max = min(max_lag, (n - 2) // 3)
    if actual_max < 1:
        return 1

    # Once, before the loop. This used to resolve inside `fit_var_bivariate` on every
    # iteration, so one `select_optimal_lag(max_lag=6, device='cuda')` on a machine with
    # no GPU emitted six identical warnings.
    resolved = resolve_device(device, context=context, prefer="cupy")
    if resolved == CUDA and ridge > 0:
        warn_no_gpu_path(
            context, "the ridge-penalised solver has no GPU path (pass ridge=0 to use "
                     "the GPU)")
        resolved = CPU

    # Dropping the first `actual_max - p` samples leaves the targets x[actual_max:] for every p.
    n_samples = n - actual_max
    for p in range(1, actual_max + 1):
        _, var_unrestricted = fit_var_bivariate(
            x[actual_max - p:], y[actual_max - p:], p, device=resolved, ridge=ridge,
            context=context, ran_on=ran_on)
        n_params = 2 * p + 1
        ic = _info_criterion(n_samples, var_unrestricted, n_params, criterion)
        if ic < best_ic:
            best_ic = ic
            opt_lag = p

    return opt_lag


#: What `_adf_pvalue` reads as "the test could not run on this series" and turns into NaN:
#: a singular or non-converging least-squares fit, and the `ValueError` statsmodels raises
#: for a series too short or too flat for the regression, and the `FloatingPointError` the fit
#: raises (underflow or overflow) under a caller's ``np.errstate(all="raise")`` on a tiny, huge
#: or exponential series. Anything else propagates.
#: `LinAlgError` subclasses `ValueError`; it is named so the reader need not know that.
_ADF_NUMERICAL_FAILURES = (np.linalg.LinAlgError, ValueError, FloatingPointError)


def _adf_pvalue(series: np.ndarray) -> float:
    """Dickey-Fuller p-value (no lag augmentation, constant term). H0: unit root.

    The Dickey-Fuller t-statistic is not asymptotically normal under the unit-root null:
    its distribution is shifted well to the left, so the 5% critical value with a constant
    is near -2.86 rather than -1.645. This used to return ``stats.norm.cdf(t_stat)``,
    described as a conservative flag, but the error runs the other way. Measured on pure
    random walks, it certified 48.4% of them stationary at n = 200, 46.5% at n = 500 and
    46.0% at n = 2000, against the 5% a correct test gives, so `stationarity_ok` and
    `ok_for_interpretation` were close to coin flips on exactly the series a user needs
    warned about.

    `statsmodels` is a hard dependency, so this defers to its MacKinnon p-values for the
    same regression (``maxlag=0``, ``regression='c'``) rather than carrying a private and
    wrong approximation. A missing `statsmodels` raises `ImportError`; NaN means only that
    the test could not run on this series (:data:`_ADF_NUMERICAL_FAILURES`).
    """
    from statsmodels.tsa.stattools import adfuller

    y = np.asarray(series, dtype=float).ravel()
    if len(y) < 10:
        return float("nan")
    if not np.all(np.isfinite(y)) or is_constant(y):
        return float("nan")
    try:
        with warnings.catch_warnings():
            # statsmodels warns that adfuller's plain-tuple return will become an
            # ADFullerResult in 0.16. Read the p-value in a way that works either way
            # rather than emitting a FutureWarning from every Granger diagnostic.
            warnings.simplefilter("ignore", FutureWarning)
            res = adfuller(y, maxlag=0, regression="c", autolag=None)
    except _ADF_NUMERICAL_FAILURES:
        return float("nan")
    return float(res[1]) if isinstance(res, tuple) else float(res.pvalue)


def _ljung_box_pvalue(residuals: np.ndarray, nlags: int = 10) -> float:
    """Ljung–Box portmanteau test p-value on residual autocorrelations."""
    r = np.asarray(residuals, dtype=float).ravel()
    n = len(r)
    # Constant residuals have no autocorrelation to test; centred, they were rounding residue
    # whose "autocorrelation" was 1 at every lag, and p read 0.0.
    if n < nlags + 2 or is_constant(r):
        return float("nan")
    r = r - np.mean(r)
    denom = _sum_of_products(r, r)
    if denom <= 0:
        return float("nan")
    q = 0.0
    for k in range(1, nlags + 1):
        rk = _sum_of_products(r[k:], r[:-k]) / denom
        q += (rk**2) / (n - k)
    q *= n * (n + 2)
    return float(stats.chi2.sf(q, df=nlags))


def _series_diagnostics(series: np.ndarray, residuals: np.ndarray, order: int) -> Dict:
    adf_p = _adf_pvalue(series)
    lb_p = _ljung_box_pvalue(residuals, nlags=min(10, max(order * 2, 2)))
    warnings = []
    # Not tested is not passed. `bool(np.isnan(adf_p) or ...)` reported stationarity_ok
    # True whenever the test could not run: two pure random walks came back
    # ok_for_interpretation=True with an empty warnings list. A missing `statsmodels` now
    # raises in `_adf_pvalue`, so NaN here is a series the test could not run on.
    if np.isnan(adf_p):
        warnings.append("stationarity_not_tested")
    elif adf_p > 0.05:
        warnings.append("possible_nonstationarity_adf_p>0.05")
    if np.isnan(lb_p):
        warnings.append("residual_whiteness_not_tested")
    elif lb_p < 0.05:
        warnings.append("residual_autocorrelation_ljung_box_p<0.05")
    return {
        "adf_pvalue": adf_p,
        "ljung_box_pvalue": lb_p,
        "warnings": warnings,
        "stationarity_ok": bool(not np.isnan(adf_p) and adf_p <= 0.05),
        "residual_whiteness_ok": bool(not np.isnan(lb_p) and lb_p >= 0.05),
    }


# ---------------------------------------------------------------------------
# 1. Granger causality (linear, predictive)
# ---------------------------------------------------------------------------


def _stack_var_design(
    target: np.ndarray,
    sources: List[np.ndarray],
    order: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a lag design matrix stacked over trials, never crossing trial boundaries.

    Args:
        target: (n_trials, n_times) series being predicted
        sources: list of (n_trials, n_times) predictor series (target itself included
            by the caller when its own history should be in the model)
        order: number of lags

    Returns:
        (design, y) with design = [intercept | lag1..lagP of each source]
    """
    n_trials, n_times = target.shape
    n_here = n_times - order
    n_rows = n_trials * n_here
    n_cols = 1 + order * len(sources)
    design = np.empty((n_rows, n_cols), dtype=float)
    design[:, 0] = 1.0
    y = np.ascontiguousarray(target[:, order:], dtype=float).reshape(n_rows)
    col = 1
    for src in sources:
        win = np.lib.stride_tricks.sliding_window_view(src, order + 1, axis=-1)
        design[:, col : col + order] = win[:, :, -2::-1].reshape(n_rows, order)
        col += order
    return design, y


class _GPUSolveFailed(Exception):
    """A CUDA least-squares solve failed; :func:`granger` recomputes the whole call on the CPU."""


def _lstsq_gpu(design: np.ndarray, y: np.ndarray) -> np.ndarray:
    """``lstsq`` on the GPU, returned to the host; called only after :func:`granger` resolved
    CUDA. Any failure is a :class:`_GPUSolveFailed`."""
    try:
        import cupy as cp

        beta, _, _, _ = cp.linalg.lstsq(cp.asarray(design), cp.asarray(y), rcond=None)
        return cp.asnumpy(beta)
    except Exception as exc:
        raise _GPUSolveFailed(exc) from exc


def _ols_rss_cpu(design: np.ndarray, y: np.ndarray, ridge: float) -> Tuple[float, np.ndarray]:
    """CPU-only RSS and residuals via ``_ridge_lstsq`` (never touches CUDA)."""
    beta = _ridge_lstsq(design, y, ridge)
    resid = y - design @ beta
    return _sum_of_products(resid, resid), resid


def _ols_rss(design: np.ndarray, y: np.ndarray, ridge: float,
             device: str = CPU) -> Tuple[float, np.ndarray]:
    """RSS and residuals of one fit. With ``device='cuda'`` and ``ridge <= 0`` only the
    coefficients are solved on the GPU; residuals and their sum stay on the CPU."""
    if device == CUDA and np.isfinite(ridge) and ridge <= 0:
        beta = _lstsq_gpu(design, y)
        resid = y - design @ beta
        return _sum_of_products(resid, resid), resid
    return _ols_rss_cpu(design, y, ridge)


def _sum_of_products(a: np.ndarray, b: np.ndarray) -> float:
    """``sum(a * b)`` in an order fixed by the length alone.

    ``np.dot`` on two vectors calls the BLAS dot product, which above about ten thousand
    elements splits the sum across threads; its rounding then depends on the BLAS thread
    count, and a worker process runs a different count from the parent. NumPy's pairwise
    ``sum`` does not thread.
    """
    return float(np.sum(np.multiply(a, b)))


def _granger_order_criteria(
    src: np.ndarray,
    tgt: np.ndarray,
    z_list: List[np.ndarray],
    max_order: int,
    ridge: float,
    criterion: str,
    device: str = CPU,
) -> np.ndarray:
    """Information criterion of the unrestricted model for each order 1..``max_order``.

    Every order is scored on one sample: the rows left after trimming ``max_order``
    presample values from each trial, so the criteria differ only through the model. The
    residual variance is the maximum-likelihood ``RSS / N``. Element ``p - 1`` holds order
    ``p``; an order with no more rows than parameters scores ``inf``.
    """
    sources = [tgt, src] + list(z_list)
    design, yy = _stack_var_design(tgt, sources, max_order)
    n_obs = design.shape[0]
    scores = np.full(max_order, np.inf)
    for p in range(1, max_order + 1):
        cols = [0] + [1 + s * max_order + j for s in range(len(sources)) for j in range(p)]
        if n_obs <= len(cols):
            break
        rss, _ = _ols_rss(design[:, cols], yy, ridge, device)
        scores[p - 1] = _info_criterion(n_obs, rss / n_obs, len(cols), criterion)
    return scores


def _fit_restricted_var(
    tgt: np.ndarray,
    z_list: List[np.ndarray],
    p: int,
    ridge: float,
    solve_on: str,
) -> Tuple[np.ndarray, np.ndarray, float, float]:
    """Build and fit the restricted VAR design ``[tgt] + z_list`` once for a direction."""
    d_r, yy = _stack_var_design(tgt, [tgt] + z_list, p)
    rss_r, _ = _ols_rss(d_r, yy, ridge, solve_on)
    sig2_r = rss_r / max(d_r.shape[0], 1)
    return d_r, yy, rss_r, sig2_r


def _stack_lag_columns(src: np.ndarray, order: int) -> np.ndarray:
    """Lag columns ``lag 1..order`` of ``src``, stacked over trials."""
    n_trials, n_times = src.shape
    n_here = n_times - order
    win = np.lib.stride_tricks.sliding_window_view(src, order + 1, axis=-1)
    return np.ascontiguousarray(win[:, :, -2::-1].reshape(n_trials * n_here, order), dtype=float)


_MAX_MQS_BYTES = 64 * 1024 * 1024


def _granger_qr_setup(
    d_r: np.ndarray,
    yy: np.ndarray,
    src: np.ndarray,
    p: int,
    n_trials: int,
) -> Optional[Tuple[Any, ...]]:
    """Precompute reduced QR + FWL projection for fast OLS Granger surrogates."""
    n_obs, k_r = d_r.shape
    if n_obs <= k_r + p:
        return None
    Q_r, R_r = np.linalg.qr(d_r, mode="reduced")
    if R_r.shape[0] != k_r or np.linalg.cond(R_r) >= 1e10:
        return None
    y_perp = yy - Q_r @ (Q_r.T @ yy)
    if _surrogate_scheme(n_trials) != "trial_permutation":
        return ("shift", Q_r, y_perp)
    n_here = n_obs // n_trials
    S_2d = _stack_lag_columns(src, p)
    STS = S_2d.T @ S_2d
    if n_trials * n_trials * k_r * p * 8 > _MAX_MQS_BYTES:
        return ("perm_direct", Q_r, S_2d, STS, y_perp, n_trials, n_here)
    Q_3d = Q_r.reshape(n_trials, n_here, k_r)
    S_3d = S_2d.reshape(n_trials, n_here, p)
    y_2d = y_perp.reshape(n_trials, n_here)
    M_QS = np.einsum("tna,snb->tsab", Q_3d, S_3d)
    M_Sy = np.einsum("snb,tn->tsb", S_3d, y_2d)
    return ("perm", STS, M_QS, M_Sy, np.arange(n_trials))


def _granger_gc_from_fwl(
    G: np.ndarray,
    rhs: np.ndarray,
    rss_r: float,
    sig2_r: float,
    n_obs: int,
) -> Optional[float]:
    """Solve ``G @ beta = rhs`` for FWL delta-RSS; return ``None`` if ill-conditioned."""
    eigvals = np.linalg.eigvalsh(G)
    if eigvals[0] <= 1e-10 * max(float(eigvals[-1]), 1e-30):
        return None
    beta_s = np.linalg.solve(G, rhs)
    delta_rss = float(rhs @ beta_s)
    if not (0.0 <= delta_rss < 0.99 * rss_r):
        return None
    rss_u = rss_r - delta_rss
    sig2_u = rss_u / max(n_obs, 1)
    if not (sig2_u > 0.0) or not np.isfinite(sig2_u):
        return float("nan")
    return float(np.log(sig2_r / sig2_u))


def _granger_surrogate_fast(
    src: np.ndarray,
    tgt: np.ndarray,
    tgt_restr: Tuple[np.ndarray, np.ndarray, float, float],
    z_list: List[np.ndarray],
    p: int,
    ridge: float,
    solve_on: str,
    qr_state: Optional[Tuple[Any, ...]],
    sur_rng: np.random.Generator,
) -> float:
    """Run one surrogate draw matching ``_surrogate_source`` RNG stream via QR/FWL."""
    d_r, _, rss_r, sig2_r = tgt_restr
    n_obs = d_r.shape[0]
    if qr_state is not None and qr_state[0] == "perm":
        _, STS, M_QS, M_Sy, trial_idx = qr_state
        perm = _surrogate_derangement(src.shape[0], sur_rng)
        A = M_QS[trial_idx, perm].sum(axis=0)
        rhs = M_Sy[trial_idx, perm].sum(axis=0)
        gc_val = _granger_gc_from_fwl(STS - A.T @ A, rhs, rss_r, sig2_r, n_obs)
        if gc_val is not None:
            return gc_val
        return _granger_direction(
            src[perm], tgt, z_list, p, ridge, solve_on, restricted=tgt_restr
        )["gc"]
    if qr_state is not None and qr_state[0] == "perm_direct":
        _, Q_r, S_2d, STS, y_perp, n_tr, n_here = qr_state
        perm = _surrogate_derangement(src.shape[0], sur_rng)
        S_perm = S_2d.reshape(n_tr, n_here, p)[perm].reshape(n_obs, p)
        A = Q_r.T @ S_perm
        rhs = S_perm.T @ y_perp
        gc_val = _granger_gc_from_fwl(STS - A.T @ A, rhs, rss_r, sig2_r, n_obs)
        if gc_val is not None:
            return gc_val
        return _granger_direction(
            src[perm], tgt, z_list, p, ridge, solve_on, restricted=tgt_restr
        )["gc"]

    src_surr = _surrogate_source(src, sur_rng)
    if qr_state is not None and qr_state[0] == "shift":
        _, Q_r, y_perp = qr_state
        S = _stack_lag_columns(src_surr, p)
        A = Q_r.T @ S
        rhs = S.T @ y_perp
        gc_val = _granger_gc_from_fwl(S.T @ S - A.T @ A, rhs, rss_r, sig2_r, n_obs)
        if gc_val is not None:
            return gc_val
    return _granger_direction(
        src_surr, tgt, z_list, p, ridge, solve_on, restricted=tgt_restr
    )["gc"]


def _granger_direction(
    src: np.ndarray,
    tgt: np.ndarray,
    z_list: List[np.ndarray],
    p: int,
    ridge: float,
    solve_on: str,
    restricted: Optional[Tuple[np.ndarray, np.ndarray, float, float]] = None,
    src_lags: Optional[np.ndarray] = None,
    qr_cache: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = None,
) -> Dict[str, Any]:
    """Fit one Granger direction ``src -> tgt``, reusing ``restricted`` when supplied."""
    if restricted is None:
        restricted = _fit_restricted_var(tgt, z_list, p, ridge, solve_on)
    d_r, yy, rss_r, sig2_r = restricted
    S = _stack_lag_columns(src, p) if src_lags is None else src_lags
    n_obs = d_r.shape[0]
    k_u = d_r.shape[1] + S.shape[1]
    if n_obs <= k_u:
        raise ValueError(
            f"order={p} leaves {n_obs} observations for {k_u} parameters; "
            "lower the order or supply more trials/samples"
        )
    rss_u: Optional[float] = None
    res_u: Optional[np.ndarray] = None
    if qr_cache is not None and solve_on == CPU and np.isfinite(ridge) and ridge == 0.0:
        Q_r, y_perp, STS = qr_cache[0], qr_cache[1], qr_cache[2]
        A = Q_r.T @ S
        G = STS - A.T @ A
        eigvals = np.linalg.eigvalsh(G)
        if eigvals[0] > 1e-10 * max(float(eigvals[-1]), 1e-30):
            rhs = S.T @ y_perp
            beta_s = np.linalg.solve(G, rhs)
            cand_rss = rss_r - float(rhs @ beta_s)
            if cand_rss >= 0.0:
                rss_u = cand_rss
                res_u = y_perp - (S - Q_r @ A) @ beta_s
    if rss_u is None or res_u is None:
        d_u = np.hstack([d_r, S])
        rss_u, res_u = _ols_rss(d_u, yy, ridge, solve_on)
    return _granger_stats_from_rss(rss_r, sig2_r, rss_u, res_u, n_obs, d_r.shape[1], k_u)


def _granger_stats_from_rss(
    rss_r: float,
    sig2_r: float,
    rss_u: float,
    res_u: np.ndarray,
    n_obs: int,
    k_r: int,
    k_u: int,
) -> Dict[str, Any]:
    """Compute Granger log-variance ratio and F-test statistics from RSS values."""
    df_u = n_obs - k_u
    df_extra = k_u - k_r
    sig2_u = rss_u / max(n_obs, 1)
    # A zero unrestricted residual variance means the VAR could not be fitted, not
    # that the directed influence is zero.
    degenerate = not (sig2_u > 0) or not np.isfinite(sig2_u)
    gc_val = float(np.log(sig2_r / sig2_u)) if not degenerate else float("nan")
    if rss_u > 0 and df_extra > 0 and df_u > 0:
        f_stat = ((rss_r - rss_u) / df_extra) / (rss_u / df_u)
        p_val = float(stats.f.sf(max(f_stat, 0.0), df_extra, df_u))
    else:
        f_stat, p_val = float("nan"), float("nan")
    return {
        "gc": gc_val,
        "f_stat": float(f_stat),
        "p_f": p_val,
        "df_num": int(df_extra),
        "df_den": int(df_u),
        "n_obs": int(n_obs),
        "resid_u": res_u,
        "sig2_restricted": float(sig2_r),
        "sig2_unrestricted": float(sig2_u),
        "degenerate": bool(degenerate),
    }


def _fit_restricted_var_cpu(
    tgt: np.ndarray,
    p: int,
    ridge: float,
) -> Tuple[np.ndarray, np.ndarray, float, float]:
    """CPU-only restricted VAR fit for precomputed network evaluation."""
    d_r, yy = _stack_var_design(tgt, [tgt], p)
    rss_r, _ = _ols_rss_cpu(d_r, yy, ridge)
    sig2_r = rss_r / max(d_r.shape[0], 1)
    return d_r, yy, rss_r, sig2_r


def _granger_direction_cpu(
    restricted: Tuple[np.ndarray, np.ndarray, float, float],
    src_lags: np.ndarray,
    p: int,
    ridge: float,
) -> Dict[str, Any]:
    """CPU-only Granger direction fit from precomputed restricted VAR and lag matrix."""
    d_r, yy, rss_r, sig2_r = restricted
    n_obs = d_r.shape[0]
    k_u = d_r.shape[1] + src_lags.shape[1]
    if n_obs <= k_u:
        raise ValueError(
            f"order={p} leaves {n_obs} observations for {k_u} parameters; "
            "lower the order or supply more trials/samples"
        )
    d_u = np.hstack([d_r, src_lags])
    rss_u, res_u = _ols_rss_cpu(d_u, yy, ridge)
    return _granger_stats_from_rss(rss_r, sig2_r, rss_u, res_u, n_obs, d_r.shape[1], k_u)


def _granger_order_cap(max_lag: int, n_times: int, n_free: int, n_conditioning: int) -> int:
    """The largest order ``order='auto'`` may select in :func:`granger`.

    One helper, so the lag search, the recorded cap and the warning read the same number.
    Each lag of the stacked design spends one coefficient per source beside the intercept,
    and the ceiling keeps at least eight design rows per lag coefficient:
    ``n_free // (8 * (2 + n_conditioning))``, beside the record-length bound
    ``(n_times - 2) // 3`` and the requested ``max_lag``.
    """
    return max(
        1,
        min(int(max_lag), (n_times - 2) // 3, n_free // (8 * (2 + n_conditioning))),
    )


def granger(
    X,
    Y,
    order: Union[int, str] = "auto",
    max_lag: int = 20,
    criterion: str = "bic",
    Z=None,
    ridge: float = 0.0,
    detrend: Optional[str] = "zscore",
    n_surrogates: int = 0,
    rng: RNGLike = Default(0),
    time_axis: int = -1,
    *,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
    seed: Any = Default(0),
    device: str = "cpu",
) -> DirectedResult:
    """
    Bivariate or conditional Granger causality between two arbitrary signals.

    Works on anything sampled on a common regular grid: LFP, binned spike counts
    (see :func:`bin_spikes`), MUAe, band-power time courses. Trials are pooled by
    stacking lag-design rows, so no regression window ever spans a trial boundary.

    ``x_to_y`` is the log variance ratio for predicting Y: how much Y's residual
    variance shrinks when X's past is added to Y's own past (and Z's past, if given).

    Args:
        X, Y: (n_times,), (n_trials, n_times), or list of 1-D trials
        order: VAR lag order, or ``'auto'`` to select by ``criterion``. Every candidate
            order is scored on one sample, trimmed by the largest candidate, with the
            maximum-likelihood residual variance ``RSS / N``
        max_lag: upper bound for automatic order selection. Short records lower the
            effective cap, which ``params['order_cap']`` records and a warning names
            when it sits below ``max_lag``; ``max_lag < 1`` raises ``ValueError``
        criterion: ``'bic'`` (default, conservative) | ``'aic'`` | ``'hqic'``
        Z: optional conditioning signal(s) — same shape as X, or a list of such
            arrays. Present in *both* the restricted and unrestricted models, so
            the reported influence is X -> Y not routed through Z.
        ridge: L2 penalty on non-intercept coefficients (0 = plain OLS)
        detrend: per-trial preprocessing, default ``'zscore'``
        n_surrogates: if > 0, also run a surrogate test alongside the analytic
            F-test. Set this when residuals are not white. With 7 or more trials the
            surrogates pair the source with the wrong trial; with fewer, each source
            trial is circularly shifted by 10-90% of its length, because a few trials
            admit too few re-pairings for a null. ``params['surrogate_scheme']`` records
            which ran.
        rng: surrogate randomness: an ``int`` seed (default 0), a ``Generator``, from
            which one child seed is drawn and used, or ``None`` for fresh OS entropy; a
            float is refused. Passing ``params['surrogate_seed_entropy']`` back as ``rng``
            reproduces the p-values (``seed`` is the old spelling and still works)
        signal_class: ``'spikes'`` or ``'lfp'`` for both inputs, or a pair ``(class_1, class_2)``.
            A pair of different classes is refused. Omitted, the call warns ``FutureWarning``.
            It changes no number.
        device: ``'cpu'`` (default) or ``'cuda'``. CUDA solves every least-squares fit
            on the GPU through CuPy and agrees with the CPU to rounding; ``ridge > 0`` has no
            GPU path and computes on the CPU with a warning. A GPU failure part-way discards
            the GPU work and recomputes the whole call on the CPU.
            ``params['device_used']`` names the device that produced every value

    Returns:
        DirectedResult with ``unit='log variance ratio'``. ``p_*`` are analytic
        F-test p-values unless ``n_surrogates > 0``, in which case they are the
        surrogate p-values and the F-test values are kept in ``diagnostics``.
        Under the null the estimate approaches zero (non-negative under plain OLS since
        unrestricted RSS <= restricted RSS); read magnitude together with the p-value.

    Raises:
        TypeError: If ``rng`` (or deprecated alias ``seed``) is not an int seed, a
            ``numpy.random.Generator``, or ``None``.
        ValueError: If ``criterion`` is not ``'aic'``, ``'bic'`` or ``'hqic'``, ``max_lag < 1``,
            a trial is too short for the lag order, a ``Z`` signal's shape differs from that of
            X and Y, or an order leaves no more observations than parameters.

    Note:
        This is time-domain GC. Band-resolved directionality is *not* obtained by
        band-passing the input — filtering distorts the very lag structure GC
        reads. Use :func:`granger_spectral` (Geweke decomposition of this same
        VAR) or :func:`phase_slope_index` instead.

    References:
        Granger, C. W. J. (1969). Investigating causal relations by econometric models
        and cross-spectral methods. Econometrica. doi:10.2307/1912791 -- Granger
        causality: X Granger-predicts Y when the past of X improves the prediction of Y
        beyond the past of Y, a temporal-lag asymmetry rather than a causal effect.
        Geweke, J. (1982). Measurement of linear dependence and feedback between multiple
        time series. J. Am. Stat. Assoc. doi:10.1080/01621459.1982.10477803 -- the measure
        of linear feedback, the log ratio of restricted to unrestricted residual variance,
        which is ``x_to_y``.
        Geweke, J. F. (1984). Measures of conditional linear dependence and feedback
        between time series. J. Am. Stat. Assoc. doi:10.1080/01621459.1984.10477110
        -- the conditional measure, with the past of `Z` in both models.
        Lütkepohl, H. (2005). New Introduction to Multiple Time Series Analysis. Springer.
        doi:10.1007/978-3-540-27752-1 -- order selection, section 4.3: AIC, HQ and SC
        (``'bic'``) from the maximum-likelihood residual covariance, every candidate order
        fitted to the same sample.
    """
    _check_signal_class("granger", signal_class, 2)
    seed = resolve_seed_alias(rng, seed, alias_name='seed', func_name='granger')
    surrogate_rng, seed_entropy = _surrogate_rng(seed, "granger")
    if criterion not in ("aic", "bic", "hqic"):
        raise ValueError(f"criterion must be aic|bic|hqic; got {criterion!r}")
    if max_lag < 1:
        raise ValueError(f"max_lag must be >= 1; got {max_lag!r}")
    solve_on = resolve_device(device, context="granger", prefer="cupy")
    if solve_on == CUDA and ridge > 0:
        warn_no_gpu_path(
            "granger", "the ridge-penalised solver has no GPU path (pass ridge=0 to use the GPU)")
        solve_on = CPU

    x, y = _pair_trials(X, Y, time_axis=time_axis)
    # Checked on the resolved trial shape, before detrending: a transposed array read as many
    # very short trials pools into plenty of design rows, so nothing further down is short of
    # data and nothing raised. The missing quantity is within-trial extent.
    require_trial_length(
        x,
        max_lag if isinstance(order, str) else _fixed_order(order, "granger"),
        "granger",
        history_name="max_lag" if isinstance(order, str) else "order",
        time_axis=time_axis,
    )
    x = _detrend_trials(x, detrend)
    y = _detrend_trials(y, detrend)

    z_list: List[np.ndarray] = []
    if Z is not None:
        # A list/tuple here means "several conditioning signals", not "trials of one
        # signal" — pass multi-trial Z as a 2-D (n_trials, n_times) array.
        z_items = list(Z) if isinstance(Z, (list, tuple)) else [Z]
        for i, z in enumerate(z_items):
            zi = as_trials(z, time_axis=time_axis, name=f"Z[{i}]")
            if zi.shape != x.shape:
                raise ValueError(
                    f"Z[{i}] shape {zi.shape} does not match X/Y {x.shape}"
                )
            z_list.append(_detrend_trials(zi, detrend))

    n_trials, n_times = x.shape
    order_cap = _granger_order_cap(max_lag, n_times, n_trials * n_times, len(z_list))

    def _select_order(src: np.ndarray, tgt: np.ndarray) -> int:
        scores = _granger_order_criteria(src, tgt, z_list, order_cap, ridge, criterion,
                                         solve_on)
        return int(np.argmin(scores)) + 1

    def _fit_all(sur_rng: np.random.Generator):
        """Every fit of the call: order selection, both directions and the surrogates."""
        if order == "auto":
            o_xy, o_yx = _select_order(x, y), _select_order(y, x)
        else:
            o_xy = o_yx = _fixed_order(order, "granger")
        restr_xy = _fit_restricted_var(y, z_list, o_xy, ridge, solve_on)
        restr_yx = _fit_restricted_var(x, z_list, o_yx, ridge, solve_on)
        f_xy = _granger_direction(x, y, z_list, o_xy, ridge, solve_on, restricted=restr_xy)  # X -> Y
        f_yx = _granger_direction(y, x, z_list, o_yx, ridge, solve_on, restricted=restr_yx)  # Y -> X
        # np.empty refuses a float count, as the loop this replaced did.
        n_xy = np.empty(n_surrogates if n_surrogates > 0 else 0)
        n_yx = np.empty_like(n_xy)
        if n_xy.size > 0:
            use_fwl = solve_on == CPU and np.isfinite(ridge) and ridge == 0.0
            qr_xy = _granger_qr_setup(restr_xy[0], restr_xy[1], x, o_xy, n_trials) if use_fwl else None
            qr_yx = _granger_qr_setup(restr_yx[0], restr_yx[1], y, o_yx, n_trials) if use_fwl else None
            for i in range(n_xy.size):
                n_xy[i] = _granger_surrogate_fast(
                    x, y, restr_xy, z_list, o_xy, ridge, solve_on, qr_xy, sur_rng
                )
                n_yx[i] = _granger_surrogate_fast(
                    y, x, restr_yx, z_list, o_yx, ridge, solve_on, qr_yx, sur_rng
                )
        return o_xy, o_yx, f_xy, f_yx, n_xy, n_yx

    # One device for every fit. A GPU failure part-way discards the GPU fits and recomputes
    # the call on the CPU, with the surrogate generator rebuilt from its recorded entropy so
    # the null draws are the ones a CPU call makes.
    try:
        order_xy, order_yx, fit_xy, fit_yx, null_xy, null_yx = _fit_all(surrogate_rng)
    except _GPUSolveFailed as failure:
        warn_device_fallback("granger", failure.__cause__)
        solve_on = CPU
        surrogate_rng, _ = _surrogate_rng(seed_entropy, "granger")
        order_xy, order_yx, fit_xy, fit_yx, null_xy, null_yx = _fit_all(surrogate_rng)

    p_xy: Optional[float] = fit_xy["p_f"]
    p_yx: Optional[float] = fit_yx["p_f"]
    p_net: Optional[float] = None
    surrogate_info: Dict[str, Any] = {"n_surrogates": int(n_surrogates)}

    if n_surrogates > 0:
        obs_net = fit_xy["gc"] - fit_yx["gc"]
        # GC is log(var_r / var_f): its rounding is that of the ratio, not of GC's own size.
        p_xy = _surrogate_p(null_xy, fit_xy["gc"], "greater", scale=1.0)
        p_yx = _surrogate_p(null_yx, fit_yx["gc"], "greater", scale=1.0)
        null_net = null_xy - null_yx
        p_net = _surrogate_p(null_net, obs_net, "two-sided",
                             scale=max(1.0, abs(fit_xy["gc"])) + max(1.0, abs(fit_yx["gc"])))
        surrogate_info.update(
            {
                "null_mean_x_to_y": float(null_xy.mean()),
                "null_mean_y_to_x": float(null_yx.mean()),
                "bias_corrected_x_to_y": float(fit_xy["gc"] - null_xy.mean()),
                "bias_corrected_y_to_x": float(fit_yx["gc"] - null_yx.mean()),
                "f_test_p_x_to_y": fit_xy["p_f"],
                "f_test_p_y_to_x": fit_yx["p_f"],
            }
        )

    # Ljung-Box on the first trial's residual block only: the stacked residual
    # vector concatenates trials, and lagged products across a trial boundary
    # would be spurious autocorrelation.
    block = n_times - order_xy
    diag_xy = _series_diagnostics(y[0], fit_xy["resid_u"][:block], order_xy)
    block = n_times - order_yx
    diag_yx = _series_diagnostics(x[0], fit_yx["resid_u"][:block], order_yx)
    warnings_all = list(dict.fromkeys(diag_xy["warnings"] + diag_yx["warnings"]))
    if fit_xy.get("degenerate") or fit_yx.get("degenerate"):
        warnings_all.append("degenerate_residual_variance_var_not_identifiable")
    if order == "auto" and max(order_xy, order_yx) >= order_cap:
        warnings_all.append("selected_order_hit_max_lag_ceiling")
    if order == "auto" and order_cap < int(max_lag):
        warnings_all.append(f"order_selection_capped_at_{order_cap}")

    return DirectedResult(
        method="granger",
        x_to_y=fit_xy["gc"],
        y_to_x=fit_yx["gc"],
        net=fit_xy["gc"] - fit_yx["gc"],
        unit="log variance ratio",
        p_x_to_y=p_xy,
        p_y_to_x=p_yx,
        p_net=p_net,
        n_trials=n_trials,
        n_times=n_times,
        params={
            "order_x_to_y": order_xy,
            "order_y_to_x": order_yx,
            "order_arg": order,
            "criterion": criterion if order == "auto" else None,
            "max_lag": int(max_lag),
            "order_cap": int(order_cap),
            "ridge": float(ridge),
            "detrend": detrend,
            "n_conditioning": len(z_list),
            "seed": None if isinstance(seed, np.random.Generator) else seed,
            "surrogate_seed_entropy": seed_entropy if n_surrogates > 0 else None,
            "surrogate_scheme": _surrogate_scheme(n_trials) if n_surrogates > 0 else None,
            "device_used": solve_on,
        },
        diagnostics={
            "direction_x_to_y": {k: v for k, v in diag_xy.items()},
            "direction_y_to_x": {k: v for k, v in diag_yx.items()},
            "f_x_to_y": fit_xy["f_stat"],
            "f_y_to_x": fit_yx["f_stat"],
            "df_x_to_y": (fit_xy["df_num"], fit_xy["df_den"]),
            "df_y_to_x": (fit_yx["df_num"], fit_yx["df_den"]),
            "n_observations": fit_xy["n_obs"],
            "surrogates": surrogate_info,
            "warnings": warnings_all,
            "ok_for_interpretation": len(warnings_all) == 0,
        },
    )


# ---------------------------------------------------------------------------
# 1b. Spectral (Geweke) Granger causality
# ---------------------------------------------------------------------------


def _fit_var_matrix(
    series: List[np.ndarray], order: int, ridge: float = 0.0
) -> Tuple[np.ndarray, np.ndarray, int]:
    """
    Fit a full n-variate VAR(p) stacked over trials.

    Model: ``x_t = c + sum_k A_k x_{t-k} + e_t``, ``cov(e) = Sigma``.

    Args:
        series: list of (n_trials, n_times) arrays, one per variable
        order: lag order p
        ridge: L2 penalty on non-intercept coefficients

    Returns:
        (A, Sigma, n_obs) with ``A`` shaped (order, n_vars, n_vars) where
        ``A[k, i, j]`` multiplies variable j at lag k+1 in variable i's equation.
    """
    n_vars = len(series)
    n_trials, n_times = series[0].shape
    design, _ = _stack_var_design(series[0], series, order)
    targets = np.column_stack(
        [np.concatenate([s[tr, order:] for tr in range(n_trials)]) for s in series]
    )
    n_obs, n_par = design.shape
    if n_obs <= n_par + n_vars:
        raise ValueError(
            f"order={order} leaves {n_obs} observations for {n_par} parameters "
            f"per equation; lower the order or supply more data"
        )
    beta = _ridge_lstsq(design, targets, ridge)  # (n_par, n_vars)
    resid = targets - design @ beta
    sigma = (resid.T @ resid) / max(n_obs - n_par, 1)

    # design columns are [intercept | var0 lag1..p | var1 lag1..p | ...]
    a = np.empty((order, n_vars, n_vars))
    for j in range(n_vars):
        for k in range(order):
            a[k, :, j] = beta[1 + j * order + k, :]
    return a, np.atleast_2d(sigma), int(n_obs)


def _var_spectral_radius(a: np.ndarray) -> float:
    """Spectral radius of the VAR companion matrix; >= 1 means a non-stationary fit."""
    order, n_vars, _ = a.shape
    comp = np.zeros((order * n_vars, order * n_vars))
    comp[:n_vars, :] = np.hstack([a[k] for k in range(order)])
    if order > 1:
        comp[n_vars:, : n_vars * (order - 1)] = np.eye(n_vars * (order - 1))
    return float(np.max(np.abs(np.linalg.eigvals(comp))))


def _herm(a: np.ndarray) -> np.ndarray:
    """Conjugate transpose over the last two axes."""
    return np.conj(np.swapaxes(a, -1, -2))


def _var_transfer_matrices(a: np.ndarray, freqs: np.ndarray, fs: float) -> np.ndarray:
    """Transfer matrices ``H(f) = A(f)^-1`` of shape ``(len(freqs), 2, 2)``."""
    p = a.shape[0]
    lags = np.arange(1, p + 1, dtype=float)
    exp_term = np.exp(-2j * np.pi * freqs[:, None] * lags[None, :] / fs)
    af = np.eye(2, dtype=complex)[None, :, :] - np.einsum("fp,pij->fij", exp_term, a)
    return np.linalg.inv(af)


def _geweke_gc(h_grid: np.ndarray, sigma: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Geweke's spectral log ratios from transfer matrices ``H(f)`` and the covariance ``Sigma``.

    Returns ``(gc_y_to_x, gc_x_to_y)``, one value per frequency, before any clip of round-off
    below zero. The parametric route fills ``H`` with the inverse of the fitted ``A(f)``; the
    nonparametric route takes ``H`` from the factorization. The arithmetic is the same for both.
    """
    s11, s22 = float(sigma[0, 0]), float(sigma[1, 1])
    s12 = float(sigma[0, 1])
    s = h_grid @ sigma @ _herm(h_grid)

    # Y -> X : partial out X's noise contribution to Y's innovation
    h11_t = h_grid[:, 0, 0] + (s12 / s11) * h_grid[:, 0, 1]
    denom_x = (np.abs(h11_t) ** 2) * s11
    gc_y_to_x = np.where(
        denom_x > 0,
        np.log(s[:, 0, 0].real / np.where(denom_x > 0, denom_x, 1.0)),
        np.nan,
    )

    # X -> Y
    h22_t = h_grid[:, 1, 1] + (s12 / s22) * h_grid[:, 1, 0]
    denom_y = (np.abs(h22_t) ** 2) * s22
    gc_x_to_y = np.where(
        denom_y > 0,
        np.log(s[:, 1, 1].real / np.where(denom_y > 0, denom_y, 1.0)),
        np.nan,
    )
    return gc_y_to_x, gc_x_to_y


def _welch_cross_spectrum(
    x: np.ndarray, y: np.ndarray, fs: float, nperseg: int, noverlap: int
) -> Tuple[np.ndarray, np.ndarray, int]:
    """Two-sided cross-spectral matrix on the Welch grid, averaged over trials.

    Each trial pair is windowed and segmented as in :func:`cross_area_coherence` (scipy's Hann
    window, constant detrend). Returns ``(freqs, S, n_segments)``, with ``S[k]`` the 2x2 density
    at ``freqs[k]`` in ``E[X X^H]`` form and units of sample variance per radian. Averaged over
    the full grid, ``S`` gives the zero-lag covariance weighted by the squared window and averaged
    over segments, not the plain covariance of the samples. Only the bins up to Nyquist are
    returned; the caller supplies the rest from ``S(-w) = conj S(w)``.
    """
    freqs = None
    acc = None
    n_segments = 0
    for tr in range(x.shape[0]):
        f, pxx = signal.welch(x[tr], fs=fs, nperseg=nperseg, noverlap=noverlap)
        _, pyy = signal.welch(y[tr], fs=fs, nperseg=nperseg, noverlap=noverlap)
        _, pxy = signal.csd(x[tr], y[tr], fs=fs, nperseg=nperseg, noverlap=noverlap)
        if acc is None:
            freqs = f
            acc = np.zeros((len(f), 2, 2), dtype=complex)
        m = np.empty((len(f), 2, 2), dtype=complex)
        m[:, 0, 0] = pxx
        m[:, 1, 1] = pyy
        # scipy returns E[conj(X) Y]; this module's convention is E[X conj(Y)], as in
        # `imaginary_coherency`, so that a lead of x shows in the x-to-y direction.
        m[:, 0, 1] = np.conj(pxy)
        m[:, 1, 0] = pxy
        acc += m
        n_segments += welch_segment_count(x.shape[1], nperseg, noverlap)
    # One-sided density to two-sided per radian: the interior bins are doubled by scipy and
    # halved back here; DC and Nyquist are not doubled; fs converts Hz to radians per sample.
    weight = np.full(len(freqs), 0.5)
    weight[0] = 1.0
    if nperseg % 2 == 0:
        weight[-1] = 1.0
    return freqs, fs * weight[:, None, None] * (acc / x.shape[0]), n_segments


def _wilson_factor(
    s_grid: np.ndarray, max_iter: int, tol: float
) -> Tuple[np.ndarray, int, float]:
    """Causal spectral factor of a density on a uniform grid, by Wilson's iteration (1972).

    ``s_grid[k]`` is the density at ``omega_k = 2 pi k / N`` over the full circle, with
    ``S(-w) = conj S(w)``. Returns ``(psi, n_iterations, residual)``: ``psi[k]`` samples
    ``Psi(w) = sum_j psi_j exp(-i w j)`` with ``Psi Psi^H = S``, and ``residual`` is
    ``max |S - Psi Psi^H| / max |S|``. Each iteration sets ``Psi <- Psi (I/2 + [G]_+)``, where
    ``G = Psi^-1 S Psi^-H`` and ``[G]_+`` is its causal part with the zero and Nyquist lags
    halved. The iteration stops once ``residual < tol``. If it has not after ``max_iter``
    iterations it raises; it does not return the last iterate.
    """
    n = s_grid.shape[0]
    eye = np.eye(2)
    try:
        psi0 = np.linalg.cholesky(np.fft.ifft(s_grid, axis=0)[0].real)
    except np.linalg.LinAlgError:
        raise ValueError(
            "granger_nonparametric: the cross-spectrum is not positive definite at zero lag "
            "(a constant or collinear input)"
        ) from None
    psi = np.broadcast_to(psi0, s_grid.shape).astype(complex)
    scale = float(np.max(np.abs(s_grid)))

    def _residual(p: np.ndarray) -> float:
        return float(np.max(np.abs(s_grid - p @ _herm(p))) / scale)

    residual = _residual(psi)
    n_iter = 0
    while residual >= tol and n_iter < max_iter:
        psi_inv = np.linalg.inv(psi)
        g = np.fft.ifft(psi_inv @ s_grid @ _herm(psi_inv), axis=0)
        causal = np.zeros_like(g)
        causal[0] = g[0] / 2.0
        if n % 2 == 0:
            causal[n // 2] = g[n // 2] / 2.0
        causal[1:(n + 1) // 2] = g[1:(n + 1) // 2]
        psi = psi @ (0.5 * eye + np.fft.fft(causal, axis=0))
        n_iter += 1
        residual = _residual(psi)
    if residual >= tol:
        raise RuntimeError(
            "granger_nonparametric: Wilson factorization did not converge "
            f"in {n_iter} iteration(s): residual {residual:.3e} against tol {tol:.1e}"
        )
    return psi, n_iter, residual


def _nonparametric_transfer(
    x: np.ndarray, y: np.ndarray, fs: float, nperseg: int, noverlap: int,
    max_iter: int, tol: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, int, int, float]:
    """Transfer matrices ``H(f)`` and innovation covariance ``Sigma`` from the Welch cross-spectrum.

    Returns ``(freqs, H, sigma, n_segments, n_iterations, residual)``, with ``H[k]`` on the
    one-sided grid. ``H = Psi psi0^-1`` has zero-lag term ``I``, and ``sigma = psi0 psi0^H``, the
    normalization the parametric route gives ``A(f)^-1`` and its residual covariance.
    """
    freqs, s_one, n_segments = _welch_cross_spectrum(x, y, fs, nperseg, noverlap)
    n_bins = len(freqs)
    s_grid = np.empty((nperseg, 2, 2), dtype=complex)
    s_grid[:n_bins] = s_one
    # Bins above Nyquist mirror the ones below: S(-w) = conj S(w) for real signals.
    s_grid[n_bins:] = np.conj(s_one[nperseg - np.arange(n_bins, nperseg)])
    psi, n_iter, residual = _wilson_factor(s_grid, max_iter, tol)
    psi0 = np.fft.ifft(psi, axis=0)[0]
    sigma = (psi0 @ _herm(psi0)).real
    h = psi[:n_bins] @ np.linalg.inv(psi0)
    return freqs, h, sigma, n_segments, n_iter, residual


def _mean_over(freqs: np.ndarray, values: np.ndarray, mask: np.ndarray) -> float:
    """Trapezoidal frequency average == Geweke's integral over [0, Nyquist]."""
    f_sel, v_sel = freqs[mask], values[mask]
    if f_sel.size < 2:
        return float("nan")
    span = f_sel[-1] - f_sel[0]
    if span <= 0:
        return float(v_sel.mean())
    return float(np.sum((v_sel[:-1] + v_sel[1:]) / 2.0 * np.diff(f_sel)) / span)


def granger_spectral(
    X,
    Y,
    fs: float,
    order: Union[int, str] = "auto",
    max_lag: int = 20,
    criterion: str = "bic",
    n_freqs: int = 256,
    bands_hz: Union[str, Dict[str, Tuple[float, float]], Tuple[float, float], None] = Default(None),
    ridge: float = 0.0,
    detrend: Optional[str] = "zscore",
    n_surrogates: int = 0,
    rng: RNGLike = Default(0),
    time_axis: int = -1,
    *,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
    seed: Any = Default(0),
    bands: Any = Default(None),
) -> DirectedResult:
    """
    Frequency-resolved Granger causality (Geweke, 1982) — directionality per band.

    This is the *parametric* route: a single bivariate VAR is fitted once (the
    same fit :func:`granger` uses), then decomposed in the frequency domain via
    the transfer function ``H(f) = A(f)^-1`` and noise covariance ``Sigma``.
    Wilson spectral factorization is required only for the *non*-parametric
    variant that starts from an observed cross-spectrum; it is not needed here
    and is not implemented.

    ``f_{X->Y}(f) = ln( S_yy(f) / (|H~_yy(f)|^2 * Sigma_yy) )``, with ``H~`` the
    instantaneous-causality-normalized transfer function. The estimate is >= 0 at
    every frequency by construction.

    Geweke's decomposition means the frequency average approaches the time-domain
    value as the fitted past grows, so ``x_to_y`` here is comparable to
    ``granger(X, Y).x_to_y``. In a finite fit the two differ slightly; a large
    disagreement is a symptom (usually VAR misspecification), not noise.

    Args:
        X, Y: any signal accepted by :func:`as_trials`
        fs: sampling rate in Hz
        order: VAR order, or ``'auto'`` (selected exactly as in :func:`granger`)
        n_freqs: frequency grid points on [0, Nyquist]
        bands_hz: ``None`` (whole spectrum), ``'canonical'``, ``(fmin, fmax)``, or a
            ``{name: (fmin, fmax)}`` dict. Each band reports its mean and its
            peak frequency in both directions.
        n_surrogates: surrogate test (there is no analytic null here); the scheme is
            as in :func:`granger` and is recorded in ``params['surrogate_scheme']``
        rng: surrogate randomness, as in :func:`granger`; passing
            ``params['surrogate_seed_entropy']`` back as ``rng`` reproduces the p-values
        signal_class: as in :func:`granger`: ``'spikes'`` or ``'lfp'``, or a pair; a mixed pair is
            refused, and omitted the call warns ``FutureWarning``. It changes no number.
        bands: Deprecated keyword-only alias for ``bands_hz``.

    Returns:
        DirectedResult with ``unit='log variance ratio'``,
        ``spectrum = {freqs, gc_x_to_y, gc_y_to_x}``, and
        ``per_band[name] = {value, value_reverse, peak_hz, peak_hz_reverse, ...}``.
        ``x_to_y``/``y_to_x`` are the frequency averages over the full spectrum.
        ``diagnostics['spectral_radius'] >= 1`` means the VAR is non-stationary
        and the decomposition must not be interpreted. ``diagnostics['stationary']``
        is the fitted-VAR predicate ``spectral_radius < 1``: VAR stability, not a
        stationarity test. A slowly decaying mode (AR phi = 0.999, radius 0.99860)
        passes it unflagged, while the ADF check in ``granger`` calls the same series
        a unit root.

    References:
        Geweke, J. (1982). Measurement of linear dependence and feedback between multiple
        time series. J. Am. Stat. Assoc. doi:10.1080/01621459.1982.10477803 -- the
        frequency decomposition of the measure of linear feedback, from the transfer
        function of the fitted VAR.

    Raises:
        TypeError: If ``rng`` (or deprecated alias ``seed``) is not an int seed, a
            ``numpy.random.Generator``, or ``None``.
        ValueError: `fs` is None, not finite, or not positive; the VAR residual covariance is
            degenerate (constant input); or `bands_hz` is a string other than `'canonical'`.
    """
    _check_signal_class("granger_spectral", signal_class, 2)
    bands_hz = resolve_unit_alias(
        bands_hz, bands, canonical_name="bands_hz", alias_name="bands",
        func_name="granger_spectral",
    )
    seed = resolve_seed_alias(rng, seed, alias_name='seed', func_name='granger_spectral')
    surrogate_rng, seed_entropy = _surrogate_rng(seed, "granger_spectral")
    require_positive_fs(fs, "granger_spectral")

    x, y = _pair_trials(X, Y, time_axis=time_axis)
    require_trial_length(
        x,
        max_lag if isinstance(order, str) else _fixed_order(order, "granger_spectral"),
        "granger_spectral",
        history_name="max_lag" if isinstance(order, str) else "order",
        time_axis=time_axis,
    )
    x = _detrend_trials(x, detrend)
    y = _detrend_trials(y, detrend)
    n_trials, n_times = x.shape

    if order == "auto":
        probe = granger(
            x, y, order="auto", max_lag=max_lag, criterion=criterion,
            ridge=ridge, detrend=None, n_surrogates=0, signal_class=signal_class,
        )
        p = int(max(probe.params["order_x_to_y"], probe.params["order_y_to_x"]))
    else:
        p = _fixed_order(order, "granger_spectral")

    a, sigma, n_obs = _fit_var_matrix([x, y], p, ridge=ridge)
    radius = _var_spectral_radius(a)

    freqs = np.linspace(0.0, fs / 2.0, int(n_freqs))
    s11, s22 = float(sigma[0, 0]), float(sigma[1, 1])
    if s11 <= 0 or s22 <= 0:
        raise ValueError("degenerate VAR residual covariance; check for constant input")

    gc_y_to_x, gc_x_to_y = _geweke_gc(_var_transfer_matrices(a, freqs, fs), sigma)

    warnings_all: List[str] = []
    min_val = float(min(gc_x_to_y.min(), gc_y_to_x.min()))
    if min_val < -_NEG_SPECTRAL_TOL:
        warnings_all.append(f"negative_spectral_gc_{min_val:.2e}_numerically_unstable")
    # Geweke GC is non-negative analytically; clip float noise only.
    gc_x_to_y = np.clip(gc_x_to_y, 0.0, None)
    gc_y_to_x = np.clip(gc_y_to_x, 0.0, None)
    if radius >= 1.0:
        warnings_all.append(f"var_non_stationary_spectral_radius_{radius:.3f}")

    if bands_hz is None:
        band_map = {"full": (float(freqs[0]), float(freqs[-1]))}
    elif isinstance(bands_hz, str):
        if bands_hz != "canonical":
            raise ValueError(f"bands_hz string must be 'canonical'; got {bands_hz!r}")
        band_map = dict(CANONICAL_BANDS)
    elif isinstance(bands_hz, dict):
        band_map = {k: (float(v[0]), float(v[1])) for k, v in bands_hz.items()}
    else:
        band_map = {"band": (float(bands_hz[0]), float(bands_hz[1]))}

    per_band: Dict[str, Dict[str, Any]] = {}
    for name, (f_lo, f_hi) in band_map.items():
        mask = (freqs >= f_lo) & (freqs <= f_hi)
        if mask.sum() < 2:
            warnings_all.append(f"band_{name}_has_{int(mask.sum())}_grid_points")
            per_band[name] = {
                "value": float("nan"), "value_reverse": float("nan"),
                "peak_hz": float("nan"), "peak_hz_reverse": float("nan"),
                "band_hz": (f_lo, f_hi), "n_freq_bins": int(mask.sum()),
                "p_surrogate": None,
            }
            continue
        sel = np.flatnonzero(mask)
        per_band[name] = {
            "value": _mean_over(freqs, gc_x_to_y, mask),
            "value_reverse": _mean_over(freqs, gc_y_to_x, mask),
            "peak_hz": float(freqs[sel[np.argmax(gc_x_to_y[sel])]]),
            "peak_hz_reverse": float(freqs[sel[np.argmax(gc_y_to_x[sel])]]),
            "band_hz": (f_lo, f_hi),
            "n_freq_bins": int(mask.sum()),
            "p_surrogate": None,
        }

    all_mask = np.ones(len(freqs), dtype=bool)
    total_xy = _mean_over(freqs, gc_x_to_y, all_mask)
    total_yx = _mean_over(freqs, gc_y_to_x, all_mask)

    p_xy = p_yx = None
    if n_surrogates > 0:
        null_xy = np.empty(int(n_surrogates))
        null_yx = np.empty(int(n_surrogates))
        null_xy_by_band: Dict[str, List[float]] = {name: [] for name in per_band}
        for i in range(int(n_surrogates)):
            xs = _surrogate_source(x, surrogate_rng)
            a_s, sig_s, _ = _fit_var_matrix([xs, y], p, ridge=ridge)
            tmp = _spectral_gc_from_var(a_s, sig_s, freqs, fs)
            null_xy[i] = _mean_over(freqs, tmp[1], all_mask)
            ys = _surrogate_source(y, surrogate_rng)
            a_s2, sig_s2, _ = _fit_var_matrix([x, ys], p, ridge=ridge)
            tmp2 = _spectral_gc_from_var(a_s2, sig_s2, freqs, fs)
            null_yx[i] = _mean_over(freqs, tmp2[0], all_mask)
            for name, vals in per_band.items():
                f_lo, f_hi = vals["band_hz"]
                mask = (freqs >= f_lo) & (freqs <= f_hi)
                if mask.sum() >= 2:
                    null_xy_by_band[name].append(_mean_over(freqs, tmp[1], mask))
        # Each frequency's GC is a log ratio, rounded at the scale of the ratio (see granger).
        p_xy = _surrogate_p(null_xy, total_xy, "greater", scale=1.0)
        p_yx = _surrogate_p(null_yx, total_yx, "greater", scale=1.0)
        for name, vals in per_band.items():
            f_lo, f_hi = vals["band_hz"]
            mask = (freqs >= f_lo) & (freqs <= f_hi)
            if mask.sum() >= 2:
                obs_xy = vals["value"]
                nb_xy = np.asarray(null_xy_by_band[name], dtype=float)
                vals["p_surrogate"] = _surrogate_p(nb_xy, obs_xy, "greater", scale=1.0)

    return DirectedResult(
        method="granger_spectral",
        x_to_y=total_xy,
        y_to_x=total_yx,
        net=total_xy - total_yx,
        unit="log variance ratio",
        p_x_to_y=p_xy,
        p_y_to_x=p_yx,
        p_net=None,
        per_band=per_band,
        spectrum={
            "freqs": freqs,
            "gc_x_to_y": gc_x_to_y,
            "gc_y_to_x": gc_y_to_x,
        },
        n_trials=n_trials,
        n_times=n_times,
        fs=float(fs),
        params={
            "order": p,
            "order_arg": order,
            "criterion": criterion if order == "auto" else None,
            "n_freqs": int(n_freqs),
            "bands": {k: list(v) for k, v in band_map.items()},
            "ridge": float(ridge),
            "detrend": detrend,
            "n_surrogates": int(n_surrogates),
            "seed": None if isinstance(seed, np.random.Generator) else seed,
            "surrogate_seed_entropy": seed_entropy if n_surrogates > 0 else None,
            "surrogate_scheme": _surrogate_scheme(n_trials) if n_surrogates > 0 else None,
        },
        diagnostics={
            "spectral_radius": radius,
            "stationary": bool(radius < 1.0),
            "noise_covariance": sigma.tolist(),
            "n_observations": int(n_obs),
            "min_raw_spectral_gc": min_val,
            "warnings": warnings_all,
            "ok_for_interpretation": len(warnings_all) == 0,
        },
    )


#: Wilson iteration limit and residual tolerance of :func:`granger_nonparametric`. Module
#: constants rather than arguments: the route exposes no knob for them.
_WILSON_MAX_ITER = 500
_WILSON_TOL = 1e-10


def granger_nonparametric(
    X,
    Y,
    *,
    fs: float,
    bands_hz=Default(REQUIRED),
    n_freqs: int = 256,
    n_surrogates: int = 0,
    rng: RNGLike = Default(0),
    detrend: Optional[str] = "zscore",
    time_axis: int = -1,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
    seed: Any = Default(0),
    bands: Any = Default(REQUIRED),
) -> DirectedResult:
    """
    Frequency-resolved Granger causality by spectral factorization, with no fitted model.

    The 2 x 2 cross-spectral matrix of X and Y is estimated by Welch's method, averaged over trials
    with a Hann window and 50% overlap, and factorized by Wilson's iteration into ``S = H Sigma H^*``.
    The Geweke log ratios of :func:`granger_spectral` follow from ``H`` and ``Sigma``. No VAR is fitted,
    so there is no model order. Each segment holds ``nperseg = 2 * (n_freqs - 1)`` samples, and the
    frequency grid is ``numpy.linspace(0, fs / 2, n_freqs)``, the grid of :func:`granger_spectral`.

    Estimand: ``f_{X->Y}(f) = ln( S_yy(f) / (|H~_yy(f)|^2 Sigma_yy) )`` per frequency, a log variance ratio,
    with ``H~`` the instantaneous-causality-normalized transfer function. Each band and the full spectrum
    take the trapezoidal mean of the per-frequency values. The estimate is at least zero at every frequency
    by construction. ``net`` is ``x_to_y - y_to_x``.

    Args:
        X, Y: any signal accepted by :func:`as_trials`, paired to the same ``(n_trials, n_times)``
        fs: sampling rate in Hz
        bands_hz: required. ``'canonical'``, a ``(fmin, fmax)`` pair, or a ``{name: (fmin, fmax)}`` dict. A
            band holding fewer than two grid points reports NaN and a warning.
        n_freqs: grid points on ``[0, Nyquist]``, at least 2
        n_surrogates: surrogate draws. Each draw destroys the cross-signal alignment of X, then of Y, with
            :func:`_surrogate_source` and factorizes the surrogate pair. The one-sided p compares the
            full-spectrum mean of each direction with its null.
        rng: randomness of the surrogates, as in :func:`granger`
        detrend: per-trial detrending, as in :func:`granger`
        time_axis: time axis of a 2-D input
        seed: the old spelling of ``rng``
        bands: deprecated keyword-only alias for ``bands_hz``.

    Raises:
        TypeError: If neither ``bands_hz`` nor ``bands`` is provided, or if ``rng`` (or
            ``seed``) is not an int seed, a ``numpy.random.Generator``, or ``None``.
        ValueError: ``fs`` not positive and finite; ``bands_hz`` None; ``n_freqs`` below 2; X and Y of unequal
            shape, or input refused by :func:`as_trials`; fewer than two Welch segments over all trials, the
            message naming ``n_freqs`` and the record length.
        RuntimeError: the factorization does not reach the tolerance within 500 iterations; the message names
            the count and the residual.

    An input whose samples are all equal gives NaN values and the warning ``'constant_input'``. The
    surrogate p-values are then not computed (None).

    Random draws: each surrogate draw takes one X surrogate, then one Y surrogate, from the generator built
    from ``rng``. ``params['surrogate_seed_entropy']`` reproduces them.

    Returns:
        DirectedResult with ``unit='log variance ratio'``, ``method='granger_nonparametric'``,
        ``spectrum = {freqs, gc_x_to_y, gc_y_to_x}``, ``per_band[name] = {value, value_reverse, peak_hz,
        peak_hz_reverse, band_hz, n_freq_bins, p_surrogate}``, and ``diagnostics`` with
        ``factorization_iterations``, ``factorization_residual`` and ``n_segments``. ``p_net`` is None.

    References:
        Wilson, G. T. (1972). The factorization of matricial spectral densities. SIAM J. Appl. Math.
        doi:10.1137/0123044 -- the causal factor of a spectral density, by iteration.
        Dhamala, M., Rangarajan, G., & Ding, M. (2008). Estimating Granger causality from Fourier and
        wavelet transforms of time series data. Phys. Rev. Lett. doi:10.1103/PhysRevLett.100.018701 -- the
        Geweke measure from a factorized cross-spectrum.
    """
    _check_signal_class("granger_nonparametric", signal_class, 2)
    seed = resolve_seed_alias(rng, seed, alias_name='seed', func_name='granger_nonparametric')
    surrogate_rng, seed_entropy = _surrogate_rng(seed, "granger_nonparametric")
    require_positive_fs(fs, "granger_nonparametric")
    bands_hz = resolve_unit_alias(
        bands_hz, bands, canonical_name="bands_hz", alias_name="bands",
        func_name="granger_nonparametric",
    )
    if bands_hz is None or (isinstance(bands_hz, dict) and len(bands_hz) == 0):
        raise ValueError(
            "granger_nonparametric needs bands_hz: 'canonical', a (fmin, fmax) pair, or a "
            "non-empty {name: (fmin, fmax)} dict"
        )
    if isinstance(n_freqs, bool) or not isinstance(n_freqs, (int, np.integer)) or n_freqs < 2:
        raise ValueError(f"n_freqs must be an integer >= 2; got {n_freqs!r}")
    n_freqs = int(n_freqs)
    nperseg = 2 * (n_freqs - 1)
    noverlap = nperseg // 2

    x, y = _pair_trials(X, Y, time_axis=time_axis)
    n_trials, n_times = x.shape
    n_seg_total = n_trials * welch_segment_count(n_times, nperseg, noverlap)
    if n_seg_total < MIN_IDENTIFIABLE_SEGMENTS:
        raise ValueError(
            f"the cross-spectrum is not identifiable from {n_seg_total} Welch segment(s): "
            f"n_freqs={n_freqs} sets nperseg={nperseg} samples, and each trial holds {n_times} "
            "samples. Supply a smaller n_freqs or a longer record."
        )
    freqs = np.linspace(0.0, fs / 2.0, n_freqs)
    all_mask = np.ones(n_freqs, dtype=bool)

    warnings_all: List[str] = []
    constant = bool(is_constant(x) or is_constant(y))
    if constant:
        n_iter, residual = None, float("nan")
        gc_x_to_y = np.full(n_freqs, np.nan)
        gc_y_to_x = np.full(n_freqs, np.nan)
        warnings_all.append("constant_input")
    else:
        x = _detrend_trials(x, detrend)
        y = _detrend_trials(y, detrend)
        _, h_grid, sigma, _, n_iter, residual = _nonparametric_transfer(
            x, y, fs, nperseg, noverlap, _WILSON_MAX_ITER, _WILSON_TOL
        )
        gc_y_to_x, gc_x_to_y = _geweke_gc(h_grid, sigma)

    min_val = float(min(gc_x_to_y.min(), gc_y_to_x.min()))
    if min_val < -_NEG_SPECTRAL_TOL:
        warnings_all.append(f"negative_spectral_gc_{min_val:.2e}_numerically_unstable")
    # Geweke GC is non-negative analytically; clip float noise only.
    gc_x_to_y = np.clip(gc_x_to_y, 0.0, None)
    gc_y_to_x = np.clip(gc_y_to_x, 0.0, None)

    def _peak(values: np.ndarray, sel: np.ndarray) -> float:
        if not np.all(np.isfinite(values[sel])):
            return float("nan")
        return float(freqs[sel[np.argmax(values[sel])]])

    if isinstance(bands_hz, str):
        if bands_hz != "canonical":
            raise ValueError(f"bands_hz string must be 'canonical'; got {bands_hz!r}")
        band_map = dict(CANONICAL_BANDS)
    elif isinstance(bands_hz, dict):
        band_map = {k: (float(v[0]), float(v[1])) for k, v in bands_hz.items()}
    else:
        band_map = {"band": (float(bands_hz[0]), float(bands_hz[1]))}

    per_band: Dict[str, Dict[str, Any]] = {}
    for name, (f_lo, f_hi) in band_map.items():
        mask = (freqs >= f_lo) & (freqs <= f_hi)
        if mask.sum() < 2:
            warnings_all.append(f"band_{name}_has_{int(mask.sum())}_grid_points")
            per_band[name] = {
                "value": float("nan"), "value_reverse": float("nan"),
                "peak_hz": float("nan"), "peak_hz_reverse": float("nan"),
                "band_hz": (f_lo, f_hi), "n_freq_bins": int(mask.sum()),
                "p_surrogate": None,
            }
            continue
        sel = np.flatnonzero(mask)
        per_band[name] = {
            "value": _mean_over(freqs, gc_x_to_y, mask),
            "value_reverse": _mean_over(freqs, gc_y_to_x, mask),
            "peak_hz": _peak(gc_x_to_y, sel),
            "peak_hz_reverse": _peak(gc_y_to_x, sel),
            "band_hz": (f_lo, f_hi),
            "n_freq_bins": int(mask.sum()),
            "p_surrogate": None,
        }

    total_xy = _mean_over(freqs, gc_x_to_y, all_mask)
    total_yx = _mean_over(freqs, gc_y_to_x, all_mask)

    p_xy = p_yx = None
    if n_surrogates > 0 and not constant:
        null_xy = np.empty(int(n_surrogates))
        null_yx = np.empty(int(n_surrogates))
        null_xy_by_band: Dict[str, List[float]] = {name: [] for name in per_band}
        for i in range(int(n_surrogates)):
            xs = _surrogate_source(x, surrogate_rng)
            _, h_xs, sig_xs, _, _, _ = _nonparametric_transfer(
                xs, y, fs, nperseg, noverlap, _WILSON_MAX_ITER, _WILSON_TOL
            )
            gc_yx_s, gc_xy_s = (np.clip(v, 0.0, None) for v in _geweke_gc(h_xs, sig_xs))
            null_xy[i] = _mean_over(freqs, gc_xy_s, all_mask)
            ys = _surrogate_source(y, surrogate_rng)
            _, h_ys, sig_ys, _, _, _ = _nonparametric_transfer(
                x, ys, fs, nperseg, noverlap, _WILSON_MAX_ITER, _WILSON_TOL
            )
            gc_yx_s2, _ = (np.clip(v, 0.0, None) for v in _geweke_gc(h_ys, sig_ys))
            null_yx[i] = _mean_over(freqs, gc_yx_s2, all_mask)
            for name, vals in per_band.items():
                f_lo, f_hi = vals["band_hz"]
                mask = (freqs >= f_lo) & (freqs <= f_hi)
                if mask.sum() >= 2:
                    null_xy_by_band[name].append(_mean_over(freqs, gc_xy_s, mask))
        # Each frequency's GC is a log ratio, rounded at the scale of the ratio (see granger).
        p_xy = _surrogate_p(null_xy, total_xy, "greater", scale=1.0)
        p_yx = _surrogate_p(null_yx, total_yx, "greater", scale=1.0)
        for name, vals in per_band.items():
            f_lo, f_hi = vals["band_hz"]
            mask = (freqs >= f_lo) & (freqs <= f_hi)
            if mask.sum() >= 2:
                nb_xy = np.asarray(null_xy_by_band[name], dtype=float)
                vals["p_surrogate"] = _surrogate_p(nb_xy, vals["value"], "greater", scale=1.0)

    return DirectedResult(
        method="granger_nonparametric",
        x_to_y=total_xy,
        y_to_x=total_yx,
        net=total_xy - total_yx,
        unit="log variance ratio",
        p_x_to_y=p_xy,
        p_y_to_x=p_yx,
        p_net=None,
        per_band=per_band,
        spectrum={
            "freqs": freqs,
            "gc_x_to_y": gc_x_to_y,
            "gc_y_to_x": gc_y_to_x,
        },
        n_trials=n_trials,
        n_times=n_times,
        fs=float(fs),
        params={
            "n_freqs": n_freqs,
            "nperseg": nperseg,
            "noverlap": noverlap,
            "bands": {k: list(v) for k, v in band_map.items()},
            "detrend": detrend,
            "n_surrogates": int(n_surrogates),
            "seed": None if isinstance(seed, np.random.Generator) else seed,
            "surrogate_seed_entropy": seed_entropy if n_surrogates > 0 else None,
            "surrogate_scheme": _surrogate_scheme(n_trials) if n_surrogates > 0 else None,
        },
        diagnostics={
            "factorization_iterations": n_iter,
            "factorization_residual": residual,
            "n_segments": n_seg_total,
            "min_raw_spectral_gc": min_val,
            "warnings": warnings_all,
            "ok_for_interpretation": len(warnings_all) == 0,
        },
    )


def _net_surrogate_p(
    x: np.ndarray,
    y: np.ndarray,
    order: int,
    n_surrogates: int,
    surrogate_rng: np.random.Generator,
    detrend: Optional[str],
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
) -> float:
    """Two-sided surrogate p of the net flow ``x_to_y - y_to_x`` of trials ``x`` and ``y`` at ``order``.

    Each draw takes an X surrogate, then a Y surrogate, from ``surrogate_rng``. The null of each
    direction is the :func:`granger` flow on the surrogate pair, and the null of the net is their
    difference. The tie width is that of :func:`_surrogate_p` for the magnitude of the two observed flows.
    """
    _check_signal_class("granger", signal_class, 2)
    x_p, y_p = _pair_trials(x, y)
    order = _fixed_order(order, "granger")
    require_trial_length(x_p, order, "granger", history_name="order", time_axis=-1)
    x_d = _detrend_trials(x_p, detrend)
    y_d = _detrend_trials(y_p, detrend)

    restr_xy = _fit_restricted_var(y_d, [], order, 0.0, CPU)
    restr_yx = _fit_restricted_var(x_d, [], order, 0.0, CPU)
    gc_xy = _granger_direction(x_d, y_d, [], order, 0.0, CPU, restricted=restr_xy)["gc"]
    gc_yx = _granger_direction(y_d, x_d, [], order, 0.0, CPU, restricted=restr_yx)["gc"]

    null = np.empty(int(n_surrogates))
    for i in range(int(n_surrogates)):
        x_s = _surrogate_source(x_d, surrogate_rng)
        null_xy = _granger_direction(x_s, y_d, [], order, 0.0, CPU, restricted=restr_xy)["gc"]
        y_s = _surrogate_source(y_d, surrogate_rng)
        null_yx = _granger_direction(y_s, x_d, [], order, 0.0, CPU, restricted=restr_yx)["gc"]
        null[i] = null_xy - null_yx
    return _surrogate_p(
        null, gc_xy - gc_yx, "two-sided",
        scale=max(1.0, abs(gc_xy)) + max(1.0, abs(gc_yx)),
    )


def granger_time_reversed(
    X,
    Y,
    *,
    order: int,
    n_surrogates: int = 0,
    rng: RNGLike = Default(0),
    detrend: Optional[str] = "zscore",
    time_axis: int = -1,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
    seed: Any = Default(0),
) -> DirectedResult:
    """
    Time-reversed Granger control: a directed claim needs the net flow to change sign under reversal.

    The forward flows are :func:`granger` at a fixed order on the trials. The same call runs on each
    trial reversed along time, which is a fixed transformation applied trial by trial, never a pooled
    or concatenated flip. ``sign_flip`` is True when the two net flows have opposite signs.

    Decision: a directed claim requires ``sign_flip``. Without it the result adds the warning
    ``'no_sign_flip_on_time_reversal'``, sets ``ok_for_interpretation`` to False, and declines the
    directed claim. The flip alone decides. The surrogate p-values below do not enter the decision.

    Args:
        X, Y: any signal accepted by :func:`as_trials`, paired to the same ``(n_trials, n_times)``
        order: fixed VAR order, an integer >= 1. ``'auto'`` is refused: the control needs the same order on
            both runs, and a selected order could differ between them.
        n_surrogates: surrogate draws for the two nets (default 0, no p-values)
        rng: randomness of the surrogates, as in :func:`granger`
        detrend: per-trial detrending, as in :func:`granger`
        time_axis: time axis of a 2-D input
        signal_class: as in :func:`granger`: ``'spikes'`` or ``'lfp'`` for both inputs, or a pair; a mixed
            pair is refused. Omitted, the call warns ``FutureWarning`` naming this function, once. It changes
            no number.
        seed: the old spelling of ``rng``

    Raises:
        TypeError: If ``rng`` (or deprecated alias ``seed``) is not an int seed, a
            ``numpy.random.Generator``, or ``None``.
        ValueError: ``order`` is ``'auto'``, or not an integer >= 1 (through :func:`_fixed_order`); a
            ``signal_class`` pair that mixes spikes and LFP; input refused by :func:`granger`.

    Random draws: with ``n_surrogates > 0`` the forward draws come first and then the reversed draws, each
    draw taking an X surrogate then a Y surrogate, all from the generator built from ``rng``.
    ``params['surrogate_seed_entropy']`` reproduces them.

    Returns:
        DirectedResult with ``unit='log variance ratio'``, ``method='granger_time_reversed'``, ``x_to_y`` and
        ``y_to_x`` the forward flows, ``net`` the forward net, and ``per_band={}``. ``diagnostics`` holds
        ``net_forward``, ``net_reversed``, ``sign_flip``, ``p_net_forward`` and ``p_net_reversed`` (None
        without surrogates), and the warnings. ``p_net`` is ``p_net_forward``. The per-direction p-values
        are not reported (None).

    References:
        Haufe, S., Nikulin, V. V., Müller, K.-R., & Nolte, G. (2013). A critical assessment of connectivity
        measures for EEG data: a simulation study. NeuroImage. doi:10.1016/j.neuroimage.2012.09.036 -- the
        simulation comparison of directed measures that the control is set against.
        Winkler, I., Panknin, D., Bartz, D., Müller, K.-R., & Haufe, S. (2016). Validity of time reversal for
        testing Granger causality. IEEE Trans. Signal Process. doi:10.1109/TSP.2016.2531628 -- the sign rule
        under time reversal.
    """
    _check_signal_class("granger_time_reversed", signal_class, 2)
    seed = resolve_seed_alias(rng, seed, alias_name='seed', func_name='granger_time_reversed')
    surrogate_rng, seed_entropy = _surrogate_rng(seed, "granger_time_reversed")
    if isinstance(order, str):
        raise ValueError(
            "granger_time_reversed needs a fixed integer order; 'auto' is not offered"
        )
    order = _fixed_order(order, "granger_time_reversed")

    x, y = _pair_trials(X, Y, time_axis=time_axis)
    x_rev = np.ascontiguousarray(x[:, ::-1])
    y_rev = np.ascontiguousarray(y[:, ::-1])
    # An omitted class was warned once above; the inner calls must not repeat it under their own name.
    with warnings.catch_warnings():
        if signal_class is _OMITTED:
            warnings.filterwarnings(
                "ignore", message=r"granger: pass signal_class=", category=FutureWarning
            )
        forward = granger(x, y, order=order, n_surrogates=0, detrend=detrend,
                          signal_class=signal_class)
        reverse = granger(x_rev, y_rev, order=order, n_surrogates=0, detrend=detrend,
                          signal_class=signal_class)
        net_forward = float(forward.net)
        net_reversed = float(reverse.net)
        sign_flip = bool(net_forward * net_reversed < 0)

        p_net_forward = p_net_reversed = None
        if int(n_surrogates) > 0:
            p_net_forward = _net_surrogate_p(
                x, y, order, int(n_surrogates), surrogate_rng, detrend, signal_class
            )
            p_net_reversed = _net_surrogate_p(
                x_rev, y_rev, order, int(n_surrogates), surrogate_rng, detrend, signal_class
            )

    warnings_all = list(forward.diagnostics["warnings"])
    for warning in reverse.diagnostics["warnings"]:
        if warning not in warnings_all:
            warnings_all.append(warning)
    if not sign_flip:
        warnings_all.append("no_sign_flip_on_time_reversal")

    return DirectedResult(
        method="granger_time_reversed",
        x_to_y=forward.x_to_y,
        y_to_x=forward.y_to_x,
        net=forward.net,
        unit="log variance ratio",
        p_x_to_y=None,
        p_y_to_x=None,
        p_net=p_net_forward,
        per_band={},
        n_trials=forward.n_trials,
        n_times=forward.n_times,
        params={
            "order": order,
            "detrend": detrend,
            "n_surrogates": int(n_surrogates),
            "seed": None if isinstance(seed, np.random.Generator) else seed,
            "surrogate_seed_entropy": seed_entropy if int(n_surrogates) > 0 else None,
            "surrogate_scheme": (
                _surrogate_scheme(forward.n_trials) if int(n_surrogates) > 0 else None
            ),
        },
        diagnostics={
            "net_forward": net_forward,
            "net_reversed": net_reversed,
            "sign_flip": sign_flip,
            "p_net_forward": p_net_forward,
            "p_net_reversed": p_net_reversed,
            "warnings": warnings_all,
            "ok_for_interpretation": len(warnings_all) == 0,
        },
    )


def _spectral_gc_from_var(
    a: np.ndarray, sigma: np.ndarray, freqs: np.ndarray, fs: float
) -> Tuple[np.ndarray, np.ndarray]:
    """(gc_y_to_x, gc_x_to_y) over ``freqs`` from VAR coefficients — surrogate helper."""
    gc_y_to_x, gc_x_to_y = _geweke_gc(_var_transfer_matrices(a, freqs, fs), sigma)
    return np.clip(gc_y_to_x, 0.0, None), np.clip(gc_x_to_y, 0.0, None)
