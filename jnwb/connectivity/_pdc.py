"""Multivariate frequency-domain Partial Directed Coherence (PDC/gPDC) and Directed Transfer Function (DTF/gDTF).

Implements multivariate autoregressive (MVAR) spectral directed connectivity:
- Standard & Generalized Partial Directed Coherence (Baccalá & Sameshima, 2001;
  Baccalá, Takahashi & Sameshima, 2007), isolating direct frequency-specific
  information flow between pairs of recorded channels while conditioning on all
  other simultaneously recorded channels.
- Standard & Generalized Directed Transfer Function (Kamiński & Blinowska, 1991),
  capturing total (direct plus indirect cascade) frequency-specific inflow.

References:
    Baccalá, L. A., & Sameshima, K. (2001). Partial directed coherence: a new
    concept in neural structure determination. *Biological Cybernetics*, 84(6),
    463-474. doi:10.1007/PL00007990

    Baccalá, L. A., Takahashi, D. Y., & Sameshima, K. (2007). Generalized partial
    directed coherence. *2007 15th International Conference on Digital Signal
    Processing (ICDSP)*, 163-166. doi:10.1109/ICDSP.2007.4288544

    Kamiński, M. J., & Blinowska, K. J. (1991). A new method of the description
    of the information flow in the brain structures. *Biological Cybernetics*,
    65(3), 203-210. doi:10.1007/BF00198091

    Lütkepohl, H. (2005). *New Introduction to Multiple Time Series Analysis*.
    Springer. doi:10.1007/978-3-540-27752-1
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple, Union

import numpy as np

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class
from ..statistics import fdr_correct

__all__ = [
    "PDCResult",
    "partial_directed_coherence",
]

_VALID_CRITERIA = ("bic", "aic", "hqic")
_VALID_NORMALIZATIONS = ("generalized", "standard")
_VALID_SURROGATE_METHODS = ("circular_shift", "trial_shuffle")
_EPS = float(np.finfo(np.float64).eps)
_ZERO_RTOL = 128.0 * _EPS
_TIE_ATOL = 100.0 * _EPS
_LN10 = math.log(10.0)


@dataclass
class PDCResult(DictAccessMixin):
    r"""Result of :func:`partial_directed_coherence`.

    Supports both attribute access (``res.pdc``) and dictionary-style access
    (``res["pdc"]``).

    Axis convention matches :func:`jnwb.directed_network`: axis 0 is the
    **source** channel ``src`` and axis 1 is the **target** channel ``tgt``, so
    ``pdc[src, tgt, f]`` measures direct flow ``src -> tgt`` at ``freqs_hz[f]``
    (normalized to sum to ``1`` over targets: ``pdc.sum(axis=1) == 1``), and
    ``dtf[src, tgt, f]`` measures total (direct + cascade) flow ``src -> tgt``
    (normalized to sum to ``1`` over sources: ``dtf.sum(axis=0) == 1``).

    Attributes:
        freqs_hz: Frequency grid in Hz, shape ``(n_freqs,)`` spanning
            ``[0, fs / 2]``.
        pdc: Squared (generalized or standard) Partial Directed Coherence in
            ``[0, 1]``, shape ``(n_channels, n_channels, n_freqs)``, indexed
            ``[src, tgt, f]`` (``NaN`` if ``is_degenerate``).
        dtf: Squared (generalized or standard) Directed Transfer Function in
            ``[0, 1]``, shape ``(n_channels, n_channels, n_freqs)``, indexed
            ``[src, tgt, f]`` (``NaN`` if ``is_degenerate``).
        band_pdc: Optional dict mapping each band name in ``bands_hz`` to its
            mean ``(n_channels, n_channels)`` PDC matrix (``None`` when
            ``bands_hz is None``; a band containing zero frequency bins yields
            an all-``NaN`` matrix).
        band_dtf: Optional dict mapping each band name in ``bands_hz`` to its
            mean ``(n_channels, n_channels)`` DTF matrix (``None`` when
            ``bands_hz is None``; a band containing zero frequency bins yields
            an all-``NaN`` matrix).
        p_pdc: One-sided (``greater``) Phipson-Smyth surrogate p-values for
            off-diagonal ``pdc`` entries, shape ``(n_channels, n_channels, n_freqs)``
            (diagonal ``NaN``; all ``NaN`` when ``n_surrogates == 0`` or
            ``is_degenerate``).
        q_pdc: Benjamini-Hochberg FDR-adjusted q-values over all off-diagonal
            ``p_pdc`` entries, same shape as ``p_pdc``.
        p_dtf: One-sided (``greater``) Phipson-Smyth surrogate p-values for
            off-diagonal ``dtf`` entries, same shape as ``dtf``.
        q_dtf: Benjamini-Hochberg FDR-adjusted q-values over all off-diagonal
            ``p_dtf`` entries, same shape as ``dtf``.
        order: Selected or fixed MVAR lag order :math:`p \ge 1`.
        order_scores: Mapping from candidate lag order ``p`` to criterion value
            when ``order='auto'``, else ``None``.
        spectral_radius: Maximum eigenvalue modulus of the MVAR companion
            matrix (``< 1.0`` indicates a stable stationary VAR fit; ``NaN`` if
            ``is_degenerate``).
        is_stable: ``True`` when ``spectral_radius < 1.0`` and not degenerate.
        is_degenerate: ``True`` when any channel is constant, has zero residual
            variance under ``normalization='generalized'``, or yields a singular
            transfer matrix.
        n_channels: Number of channels ``K``.
        n_trials: Number of trials ``M`` (``1`` for 2-D input).
        n_times: Number of samples per trial ``T``.
        n_surrogates: Number of surrogates evaluated.
        seed_entropy: Integer seed entropy recorded for reproducibility.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    freqs_hz: np.ndarray
    pdc: np.ndarray
    dtf: np.ndarray
    band_pdc: Optional[Dict[str, np.ndarray]]
    band_dtf: Optional[Dict[str, np.ndarray]]
    p_pdc: np.ndarray
    q_pdc: np.ndarray
    p_dtf: np.ndarray
    q_dtf: np.ndarray
    order: int
    order_scores: Optional[Dict[int, float]]
    spectral_radius: float
    is_stable: bool
    is_degenerate: bool
    n_channels: int
    n_trials: int
    n_times: int
    n_surrogates: int
    seed_entropy: int
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "freqs_hz": self.freqs_hz.tolist(),
            "pdc": self.pdc.tolist(),
            "dtf": self.dtf.tolist(),
            "band_pdc": (
                None
                if self.band_pdc is None
                else {k: v.tolist() for k, v in self.band_pdc.items()}
            ),
            "band_dtf": (
                None
                if self.band_dtf is None
                else {k: v.tolist() for k, v in self.band_dtf.items()}
            ),
            "p_pdc": self.p_pdc.tolist(),
            "q_pdc": self.q_pdc.tolist(),
            "p_dtf": self.p_dtf.tolist(),
            "q_dtf": self.q_dtf.tolist(),
            "order": int(self.order),
            "order_scores": (
                None
                if self.order_scores is None
                else {int(k): float(v) for k, v in self.order_scores.items()}
            ),
            "spectral_radius": float(self.spectral_radius),
            "is_stable": bool(self.is_stable),
            "is_degenerate": bool(self.is_degenerate),
            "n_channels": int(self.n_channels),
            "n_trials": int(self.n_trials),
            "n_times": int(self.n_times),
            "n_surrogates": int(self.n_surrogates),
            "seed_entropy": int(self.seed_entropy),
            "params": {
                k: ({bk: list(bv) for bk, bv in v.items()} if isinstance(v, dict) else v)
                for k, v in self.params.items()
            },
        }


def _validate_pdc_array(data: Any, func_name: str) -> Tuple[np.ndarray, int, int, int]:
    """Validate multichannel ``data`` into 3-D float64 ``(n_trials, n_channels, n_times)``."""
    if _contains_masked_element(data):
        raise ValueError(f"{func_name}: data must not be or contain a MaskedArray.")
    if isinstance(data, (str, bytes, dict, set, frozenset)) or _is_dataframe_like(data):
        raise ValueError(
            f"{func_name}: data must be a 2-D (n_channels, n_times) or 3-D "
            f"(n_trials, n_channels, n_times) real numeric array; got {type(data).__name__}."
        )
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        arr = np.asarray(data)
    except Exception as exc:
        raise ValueError(f"{func_name}: data must be a regular numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: data must be 2-D (n_channels, n_times) or 3-D "
            f"(n_trials, n_channels, n_times); got shape {arr.shape}."
        )
    try:
        out = np.asarray(arr, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: data contains values outside float64 range.") from exc
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: data contains non-finite values.")

    data_3d = out[None, :, :] if out.ndim == 2 else out
    n_trials, n_channels, n_times = (
        int(data_3d.shape[0]),
        int(data_3d.shape[1]),
        int(data_3d.shape[2]),
    )
    if n_trials < 1 or n_channels < 2 or n_times < 4:
        raise ValueError(
            f"{func_name}: requires n_trials >= 1, n_channels >= 2, and n_times >= 4; "
            f"got shape {out.shape}."
        )
    return data_3d, n_trials, n_channels, n_times


def _parse_positive_or_nonneg_float(
    val: Any, name: str, *, allow_zero: bool, func_name: str
) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        kind = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{func_name}: {name} must be a {kind} finite float; got {val!r}.")
    try:
        fval = float(val)
    except OverflowError as exc:
        kind = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{func_name}: {name} must be {kind} and finite; got {val!r}.") from exc
    bad = fval < 0.0 if allow_zero else fval <= 0.0
    if not math.isfinite(fval) or bad:
        kind = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{func_name}: {name} must be {kind} and finite; got {val!r}.")
    return 0.0 if fval == 0.0 else fval


def _validate_pdc_order(
    order: Any,
    max_order: Any,
    n_trials: int,
    n_channels: int,
    n_times: int,
    ridge_val: float,
    func_name: str,
) -> Tuple[Union[str, int], int]:
    """Validate ``order`` and ``max_order`` against sample count and parameter budget."""
    if isinstance(order, str):
        if order.lower() != "auto":
            raise ValueError(
                f"{func_name}: order must be 'auto' or an integer >= 1; got {order!r}."
            )
        if isinstance(max_order, (bool, np.bool_)) or not isinstance(
            max_order, (int, np.integer)
        ):
            raise ValueError(
                f"{func_name}: max_order must be an integer >= 1; got {max_order!r}."
            )
        max_ord = int(max_order)
        if max_ord < 1 or max_ord >= n_times - 1:
            raise ValueError(
                f"{func_name}: max_order must satisfy 1 <= max_order < n_times - 1 "
                f"({n_times - 1}); got {max_ord}."
            )
        n_eff = n_trials * (n_times - max_ord)
        n_params = n_channels * max_ord + 1
        if ridge_val == 0.0 and n_eff <= n_params:
            raise ValueError(
                f"{func_name}: insufficient samples for unregularized MVAR(max_order={max_ord}): "
                f"n_eff={n_eff} <= n_params={n_params}. Lower max_order or pass ridge > 0."
            )
        return "auto", max_ord

    if isinstance(order, (bool, np.bool_)) or not isinstance(order, (int, np.integer)):
        raise ValueError(f"{func_name}: order must be 'auto' or an integer >= 1; got {order!r}.")
    ord_int = int(order)
    if ord_int < 1 or ord_int >= n_times - 1:
        raise ValueError(
            f"{func_name}: order must satisfy 1 <= order < n_times - 1 ({n_times - 1}); "
            f"got {ord_int}."
        )
    n_eff = n_trials * (n_times - ord_int)
    n_params = n_channels * ord_int + 1
    if ridge_val == 0.0 and n_eff <= n_params:
        raise ValueError(
            f"{func_name}: insufficient samples for unregularized MVAR(order={ord_int}): "
            f"n_eff={n_eff} <= n_params={n_params}. Lower order or pass ridge > 0."
        )
    return ord_int, ord_int


def _validate_pdc_bands(
    bands_hz: Any, fs_val: float, func_name: str
) -> Optional[Dict[str, Tuple[float, float]]]:
    """Validate optional ``bands_hz`` mapping within ``[0, fs / 2]``."""
    if bands_hz is None:
        return None
    if not isinstance(bands_hz, dict) or len(bands_hz) == 0:
        raise ValueError(
            f"{func_name}: bands_hz must be None or a non-empty dict of (f_low, f_high) pairs."
        )
    parsed: Dict[str, Tuple[float, float]] = {}
    nyq = 0.5 * fs_val
    for name, bounds in bands_hz.items():
        if not isinstance(name, str) or not name:
            raise ValueError(f"{func_name}: band names must be non-empty strings; got {name!r}.")
        if not isinstance(bounds, (tuple, list)) or len(bounds) != 2:
            raise ValueError(
                f"{func_name}: band {name!r} must be a (low_hz, high_hz) 2-tuple; got {bounds!r}."
            )
        lo_f = _parse_positive_or_nonneg_float(
            bounds[0], f"band {name!r} low_hz", allow_zero=True, func_name=func_name
        )
        hi_f = _parse_positive_or_nonneg_float(
            bounds[1], f"band {name!r} high_hz", allow_zero=False, func_name=func_name
        )
        if not (0.0 <= lo_f < hi_f <= nyq):
            raise ValueError(
                f"{func_name}: band {name!r} must satisfy 0 <= low < high <= fs/2 ({nyq}); "
                f"got ({lo_f}, {hi_f})."
            )
        parsed[name] = (lo_f, hi_f)
    return parsed


def _validate_pdc_inputs(
    data: Any,
    fs: Any,
    order: Any,
    max_order: Any,
    criterion: Any,
    n_freqs: Any,
    bands_hz: Any,
    normalization: Any,
    ridge: Any,
    detrend: Any,
    n_surrogates: Any,
    surrogate_method: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`partial_directed_coherence`."""
    data_3d, n_trials, n_channels, n_times = _validate_pdc_array(data, func_name)
    fs_val = _parse_positive_or_nonneg_float(fs, "fs", allow_zero=False, func_name=func_name)
    ridge_val = _parse_positive_or_nonneg_float(
        ridge, "ridge", allow_zero=True, func_name=func_name
    )

    if not isinstance(criterion, str) or criterion.lower() not in _VALID_CRITERIA:
        raise ValueError(
            f"{func_name}: criterion must be one of {_VALID_CRITERIA}; got {criterion!r}."
        )
    if not isinstance(normalization, str) or normalization.lower() not in _VALID_NORMALIZATIONS:
        raise ValueError(
            f"{func_name}: normalization must be one of {_VALID_NORMALIZATIONS}; "
            f"got {normalization!r}."
        )
    if not isinstance(detrend, (bool, np.bool_)):
        raise ValueError(f"{func_name}: detrend must be a boolean; got {detrend!r}.")
    if isinstance(n_freqs, (bool, np.bool_)) or not isinstance(n_freqs, (int, np.integer)):
        raise ValueError(f"{func_name}: n_freqs must be an integer >= 2; got {n_freqs!r}.")
    n_freqs_val = int(n_freqs)
    if n_freqs_val < 2:
        raise ValueError(f"{func_name}: n_freqs must be >= 2; got {n_freqs_val}.")
    if isinstance(n_surrogates, (bool, np.bool_)) or not isinstance(
        n_surrogates, (int, np.integer)
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr_val = int(n_surrogates)
    if n_surr_val < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr_val}.")
    if (
        not isinstance(surrogate_method, str)
        or surrogate_method.lower() not in _VALID_SURROGATE_METHODS
    ):
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    surr_mode = surrogate_method.lower()
    if n_surr_val > 0 and surr_mode == "trial_shuffle" and n_trials < 2:
        raise ValueError(
            f"{func_name}: surrogate_method='trial_shuffle' requires n_trials >= 2; "
            f"got {n_trials}."
        )

    order_val, max_ord_val = _validate_pdc_order(
        order, max_order, n_trials, n_channels, n_times, ridge_val, func_name
    )
    parsed_bands = _validate_pdc_bands(bands_hz, fs_val, func_name)

    return {
        "data_3d": data_3d,
        "n_trials": n_trials,
        "n_channels": n_channels,
        "n_times": n_times,
        "fs": fs_val,
        "order": order_val,
        "max_order": max_ord_val,
        "criterion": criterion.lower(),
        "n_freqs": n_freqs_val,
        "bands_hz": parsed_bands,
        "normalization": normalization.lower(),
        "ridge": ridge_val,
        "detrend": bool(detrend),
        "n_surrogates": n_surr_val,
        "surrogate_method": surr_mode,
    }


def _log10_product(a: float, b: float) -> float:
    return math.log10(a) + math.log10(b)


def _standardize_channels(
    data_3d: np.ndarray,
    detrend: bool,
) -> Tuple[np.ndarray, np.ndarray, bool]:
    """Overflow-safe per-channel centering and unit-RMS normalization.

    When ``detrend=True``, each trial-channel mean is removed. When ``detrend=False``,
    between-trial mean differences are preserved while only the global per-channel DC
    offset is removed (which is absorbed identically by the unpenalized MVAR intercept
    and prevents large static offsets from inflating condition numbers or ridge bias).

    Returns ``(x_unit_3d, log10_scale, is_degenerate)``.
    """
    _, n_channels, _ = data_3d.shape
    x_unit = np.empty_like(data_3d, dtype=np.float64)
    log10_scale = np.zeros(n_channels, dtype=np.float64)

    for c in range(n_channels):
        xc = data_3d[:, c, :]
        col_mag = float(np.max(np.abs(xc)))
        if not math.isfinite(col_mag) or col_mag <= 0.0:
            return x_unit, log10_scale, True
        xn = xc / col_mag
        if is_constant(xn.ravel()):
            return x_unit, log10_scale, True
        if detrend:
            xn = xn - np.mean(xn, axis=-1, keepdims=True)
        else:
            xn = xn - float(np.mean(xn))
        post_max = float(np.max(np.abs(xn)))
        if not math.isfinite(post_max) or post_max <= _ZERO_RTOL:
            return x_unit, log10_scale, True
        rms = float(np.sqrt(np.mean(xn * xn)))
        if not math.isfinite(rms) or rms <= _ZERO_RTOL:
            return x_unit, log10_scale, True
        x_unit[:, c, :] = xn / rms
        log10_scale[c] = _log10_product(col_mag, rms)

    return x_unit, log10_scale, False


def _fit_mvar(
    x_unit: np.ndarray,
    order: int,
    ridge: float,
    start_t: Optional[int] = None,
) -> Tuple[np.ndarray, np.ndarray, bool]:
    """Fit MVAR(order) on ``x_unit`` ``(M, K, T)`` starting targets at ``start_t`` (default ``order``).

    Returns ``(A_lags, sigma_ml, failed)`` where ``A_lags`` has shape ``(order, K, K)``
    with ``A_lags[k, target, source]``.
    """
    n_trials, n_channels, n_times = x_unit.shape
    t0 = order if start_t is None else start_t
    n_t = n_times - t0
    n_eff = n_trials * n_t

    y_mat = x_unit[:, :, t0:].transpose(0, 2, 1).reshape(n_eff, n_channels)
    n_cols = 1 + n_channels * order
    z_mat = np.empty((n_eff, n_cols), dtype=np.float64)
    z_mat[:, 0] = 1.0
    for k in range(1, order + 1):
        sl = x_unit[:, :, t0 - k : n_times - k].transpose(0, 2, 1).reshape(n_eff, n_channels)
        z_mat[:, 1 + (k - 1) * n_channels : 1 + k * n_channels] = sl

    if ridge <= 0.0:
        beta, _, _, _ = np.linalg.lstsq(z_mat, y_mat, rcond=None)
    else:
        # Overflow-safe augmented SVD least squares (unpenalized intercept)
        pen = math.sqrt(ridge) * math.sqrt(float(n_eff))
        if not math.isfinite(pen):
            return (
                np.full((order, n_channels, n_channels), np.nan, dtype=np.float64),
                np.full((n_channels, n_channels), np.nan, dtype=np.float64),
                True,
            )
        z_aug = np.zeros((n_eff + n_channels * order, n_cols), dtype=np.float64)
        z_aug[:n_eff, :] = z_mat
        diag_idx = np.arange(n_channels * order)
        z_aug[n_eff + diag_idx, 1 + diag_idx] = pen
        y_aug = np.zeros((n_eff + n_channels * order, n_channels), dtype=np.float64)
        y_aug[:n_eff, :] = y_mat
        beta, _, _, _ = np.linalg.lstsq(z_aug, y_aug, rcond=None)

    if not np.all(np.isfinite(beta)):
        return (
            np.full((order, n_channels, n_channels), np.nan, dtype=np.float64),
            np.full((n_channels, n_channels), np.nan, dtype=np.float64),
            True,
        )

    with np.errstate(over="ignore", invalid="ignore"):
        resid = y_mat - z_mat @ beta
        sigma_ml = (resid.T @ resid) / float(n_eff)
    if not np.all(np.isfinite(sigma_ml)):
        return (
            np.full((order, n_channels, n_channels), np.nan, dtype=np.float64),
            np.full((n_channels, n_channels), np.nan, dtype=np.float64),
            True,
        )
    # beta[1:, :] has shape (order * K, K) where row (k*K + src) predicts col tgt
    a_lags = beta[1:, :].reshape(order, n_channels, n_channels).transpose(0, 2, 1).copy()
    return a_lags, sigma_ml, False


def _is_singular_covariance(sigma_ml: np.ndarray) -> bool:
    """Return True if ``sigma_ml`` is numerically rank-deficient (e.g. duplicated channels)."""
    if not np.all(np.isfinite(sigma_ml)):
        return True
    eigs = np.linalg.eigvalsh(0.5 * (sigma_ml + sigma_ml.T))
    if not np.all(np.isfinite(eigs)):
        return True
    max_eig = float(np.max(eigs))
    min_eig = float(np.min(eigs))
    return max_eig <= _ZERO_RTOL ** 2 or min_eig <= (_ZERO_RTOL ** 2) * max(1.0, max_eig)


def _companion_spectral_radius(a_lags: np.ndarray) -> float:
    """Compute maximum eigenvalue modulus of the MVAR companion matrix."""
    if not np.all(np.isfinite(a_lags)):
        return float("nan")
    order, n_channels, _ = a_lags.shape
    dim = order * n_channels
    comp = np.zeros((dim, dim), dtype=np.float64)
    for k in range(order):
        comp[:n_channels, k * n_channels : (k + 1) * n_channels] = a_lags[k]
    if order > 1:
        comp[n_channels:, : (order - 1) * n_channels] = np.eye(
            (order - 1) * n_channels, dtype=np.float64
        )
    eigs = np.linalg.eigvals(comp)
    if not np.all(np.isfinite(eigs)):
        return float("nan")
    return float(np.max(np.abs(eigs)))


def _select_mvar_order(
    x_unit: np.ndarray,
    max_order: int,
    criterion: str,
    ridge: float,
) -> Tuple[int, Dict[int, float], bool]:
    """Select optimal MVAR lag order on identical trimmed sample ``t = max_order..T-1``."""
    n_trials, n_channels, n_times = x_unit.shape
    n_common = n_trials * (n_times - max_order)
    scores: Dict[int, float] = {}
    best_p = 1
    best_score = float("inf")

    for p in range(1, max_order + 1):
        _, sigma_ml, failed = _fit_mvar(x_unit, p, ridge, start_t=max_order)
        if failed or _is_singular_covariance(sigma_ml):
            score = float("inf")
        else:
            sign, logdet = np.linalg.slogdet(sigma_ml)
            if sign <= 0.0 or not math.isfinite(logdet):
                score = float("inf")
            else:
                n_free = float(p * n_channels * n_channels)
                if criterion == "aic":
                    penalty = (2.0 * n_free) / float(n_common)
                elif criterion == "bic":
                    penalty = (math.log(float(n_common)) * n_free) / float(n_common)
                elif criterion == "hqic":
                    penalty = (
                        2.0 * math.log(math.log(max(float(n_common), 3.0))) * n_free
                    ) / float(n_common)
                else:
                    raise ValueError(f"partial_directed_coherence: unknown criterion {criterion!r}.")
                score = float(logdet + penalty)
        scores[p] = score
        if score < best_score:
            best_score = score
            best_p = p

    all_failed = not math.isfinite(best_score)
    return best_p, scores, all_failed


def _log_softmax_squared(
    abs_vals: np.ndarray,
    log_weights: np.ndarray,
    axis: int,
) -> Tuple[np.ndarray, bool]:
    """Exact overflow/underflow-safe normalized squared weights via per-slice log-sum-exp."""
    pos = abs_vals > 0.0
    if not np.all(np.any(pos, axis=axis)):
        return np.full_like(abs_vals, np.nan, dtype=np.float64), True
    safe_abs = np.where(pos, abs_vals, 1.0)
    log_terms = np.where(pos, 2.0 * np.log(safe_abs) + log_weights, -np.inf)
    max_log = np.max(log_terms, axis=axis, keepdims=True)
    if not np.all(np.isfinite(max_log)):
        return np.full_like(abs_vals, np.nan, dtype=np.float64), True
    with np.errstate(under="ignore"):
        shifted = np.where(pos, np.exp(log_terms - max_log), 0.0)
    denom = np.sum(shifted, axis=axis, keepdims=True)
    if np.any(denom <= 0.0) or not np.all(np.isfinite(denom)):
        return np.full_like(abs_vals, np.nan, dtype=np.float64), True
    probs = shifted / denom
    if not np.all(np.isfinite(probs)):
        return np.full_like(abs_vals, np.nan, dtype=np.float64), True
    return probs, False


def _pdc_dtf_from_mvar(
    a_lags: np.ndarray,
    sigma_ml: np.ndarray,
    log10_scale: np.ndarray,
    freqs_hz: np.ndarray,
    fs: float,
    normalization: str,
) -> Tuple[np.ndarray, np.ndarray, bool]:
    """Compute squared PDC and DTF ``(K, K, F)`` indexed ``[src, tgt, f]``."""
    order, n_channels, _ = a_lags.shape
    n_freqs = int(freqs_hz.size)
    nan_arr = np.full((n_channels, n_channels, n_freqs), np.nan, dtype=np.float64)

    # A_bar(f) = I - sum_{k=1}^p A_k * exp(-i * 2*pi*f/fs * k), shape (F, K, K) [f, tgt, src]
    omega = (2.0 * math.pi / fs) * freqs_hz  # (F,)
    lags = np.arange(1, order + 1, dtype=np.float64)  # (p,)
    exp_factors = np.exp(-1j * omega[:, None] * lags[None, :])  # (F, p)
    with np.errstate(over="ignore", invalid="ignore"):
        a_bar = np.eye(n_channels, dtype=np.complex128)[None, :, :] - np.einsum(
            "fp,pij->fij", exp_factors, a_lags
        )
    if not np.all(np.isfinite(a_bar)):
        return nan_arr, nan_arr.copy(), True

    # Guard against singular A_bar(f) explicitly via singular values before inverting
    s_vals = np.linalg.svd(a_bar, compute_uv=False)
    if not np.all(np.isfinite(s_vals)) or np.any(
        s_vals[:, -1] <= _ZERO_RTOL * np.maximum(1.0, s_vals[:, 0])
    ):
        return nan_arr, nan_arr.copy(), True
    h_mat = np.linalg.inv(a_bar)
    if not np.all(np.isfinite(h_mat)):
        return nan_arr, nan_arr.copy(), True

    a_abs = np.abs(a_bar)  # (F, tgt, src), overflow-safe hypot
    h_abs = np.abs(h_mat)  # (F, tgt, src), overflow-safe hypot
    if not np.all(np.isfinite(a_abs)) or not np.all(np.isfinite(h_abs)):
        return nan_arr, nan_arr.copy(), True

    if normalization == "generalized":
        sigma2 = np.diag(sigma_ml)
        if not np.all(np.isfinite(sigma2)) or np.any(sigma2 <= _ZERO_RTOL ** 2):
            return nan_arr, nan_arr.copy(), True
        log_sigma2 = np.log(sigma2)
        log_w_pdc = -log_sigma2[None, :, None]
        log_w_dtf = log_sigma2[None, None, :]
    else:
        ln_scale = _LN10 * log10_scale
        log_w_pdc = (2.0 * ln_scale)[None, :, None]
        log_w_dtf = (-2.0 * ln_scale)[None, None, :]

    pdc_f_tgt_src, pdc_deg = _log_softmax_squared(a_abs, log_w_pdc, axis=1)
    dtf_f_tgt_src, dtf_deg = _log_softmax_squared(h_abs, log_w_dtf, axis=2)
    if pdc_deg or dtf_deg:
        return nan_arr, nan_arr.copy(), True

    pdc = np.ascontiguousarray(pdc_f_tgt_src.transpose(2, 1, 0))
    dtf = np.ascontiguousarray(dtf_f_tgt_src.transpose(2, 1, 0))
    return pdc, dtf, False


def _band_means(
    spec: np.ndarray,
    freqs_hz: np.ndarray,
    bands_hz: Optional[Dict[str, Tuple[float, float]]],
) -> Optional[Dict[str, np.ndarray]]:
    """Average ``(K, K, F)`` spectrum within each inclusive ``[lo, hi]`` Hz band."""
    if bands_hz is None:
        return None
    out: Dict[str, np.ndarray] = {}
    k = int(spec.shape[0])
    for name, (lo, hi) in bands_hz.items():
        mask = (freqs_hz >= lo) & (freqs_hz <= hi)
        if not np.any(mask):
            out[name] = np.full((k, k), np.nan, dtype=np.float64)
        else:
            out[name] = np.mean(spec[:, :, mask], axis=2)
    return out


def _apply_offdiag_fdr(p_arr: np.ndarray) -> np.ndarray:
    """Apply Benjamini-Hochberg FDR across all finite off-diagonal ``(src != tgt, f)`` entries."""
    k = int(p_arr.shape[0])
    q_arr = np.full_like(p_arr, np.nan, dtype=np.float64)
    off = ~np.eye(k, dtype=bool)[:, :, None]
    mask = off & np.isfinite(p_arr)
    if np.any(mask):
        q_arr[mask] = fdr_correct(p_arr[mask], method="bh")
    return q_arr


def partial_directed_coherence(
    data: Any,
    *,
    fs: float,
    order: Union[int, str] = "auto",
    max_order: int = 10,
    criterion: str = "bic",
    n_freqs: int = 256,
    bands_hz: Optional[Dict[str, Tuple[float, float]]] = None,
    normalization: str = "generalized",
    ridge: float = 0.0,
    detrend: bool = True,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> PDCResult:
    r"""Compute multivariate Partial Directed Coherence (PDC/gPDC) and DTF/gDTF.

    Fits a joint :math:`K`-channel multivariate autoregressive model MVAR(:math:`p`)
    across all simultaneously recorded channels (Lütkepohl, 2005) and computes
    both squared **Partial Directed Coherence** (direct frequency-specific
    coupling, conditioning on all other channels; Baccalá & Sameshima, 2001;
    Baccalá, Takahashi & Sameshima, 2007) and squared **Directed Transfer
    Function** (total direct plus indirect cascade flow; Kamiński & Blinowska,
    1991). Comparing PDC against DTF separates direct connections from indirect
    multi-hop cascades (e.g., on :math:`0 \to 1 \to 2`, PDC recovers ``0 -> 2 = 0``
    while DTF recovers ``0 -> 2 > 0``).

    **Axis convention:** ``pdc[src, tgt, f]`` and ``dtf[src, tgt, f]`` give
    predictive influence from ``src`` to ``tgt`` at ``freqs_hz[f]``, matching
    :func:`jnwb.directed_network` and :func:`jnwb.network_topology`. For every
    frequency ``f``, ``pdc[src, :, f].sum() == 1`` (outflow normalization) and
    ``dtf[:, tgt, f].sum() == 1`` (inflow normalization).

    **Qualifications:** Like parametric Granger prediction, PDC and DTF measure
    linear predictive directionality under the fitted stationary MVAR(:math:`p`)
    model, not proof of monosynaptic or anatomical coupling, and are not
    immune to instantaneous volume conduction, unobserved common inputs, or
    asymmetric measurement noise. Band-pass filtering prior to MVAR fitting
    distorts order selection and spectral poles; pass broadband series and read
    ``band_pdc`` / ``band_dtf``. Prefer ``normalization='generalized'``
    (default) whenever channels differ in amplitude scale.

    Args:
        data: Real numeric multichannel array of shape ``(n_channels, n_times)``
            or ``(n_trials, n_channels, n_times)`` with ``n_channels >= 2`` and
            ``n_times >= 4``.
        fs: Sampling rate in Hz (strictly positive, required keyword argument).
        order: MVAR lag order ``p >= 1`` or ``'auto'`` (default, selects
            ``p`` in ``1..max_order`` minimizing ``criterion`` on the common
            trimmed sample ``t = max_order..n_times - 1``).
        max_order: Maximum lag order considered when ``order='auto'``
            (default ``10``).
        criterion: Information criterion for ``order='auto'``: ``'bic'``
            (default), ``'aic'``, or ``'hqic'``.
        n_freqs: Number of frequency bins linearly spaced on ``[0, fs / 2]``
            (default ``256``, ``>= 2``).
        bands_hz: Optional mapping of band names to ``(low_hz, high_hz)`` pairs
            within ``[0, fs / 2]`` for band-averaged ``(K, K)`` matrices (a band
            containing zero frequency bins yields an all-``NaN`` matrix).
        normalization: ``'generalized'`` (default, scale-invariant gPDC/gDTF
            weighted by MVAR innovation variances) or ``'standard'`` (original
            unweighted PDC/DTF, which depends on channel amplitude scaling).
        ridge: Non-negative L2 penalty on MVAR lag weights in unit-RMS space
            (default ``0.0``).
        detrend: If ``True`` (default), remove each trial-channel mean before
            MVAR estimation; if ``False``, preserve between-trial mean shifts
            while removing only the global per-channel DC offset (absorbed by
            the MVAR intercept).
        n_surrogates: Number of surrogate draws for off-diagonal significance
            testing (required keyword argument; ``0`` skips surrogates). When
            ``order='auto'``, surrogates are fitted at the observed selected
            order (conditional on order selection); ``params['n_valid_surrogates']``
            records how many non-degenerate surrogates entered the p-values.
        surrogate_method: Null generator when ``n_surrogates > 0``:
            ``'circular_shift'`` (default, independent per-channel/trial time
            shifts preserving exact autocorrelation) or ``'trial_shuffle'``
            (independent per-channel trial permutation, requires
            ``n_trials >= 2``, preserving shared stimulus-locked ERPs).
        rng: Random seed or ``numpy.random.Generator`` (default ``42``).
        signal_class: Signal class label (e.g. ``"lfp"``, ``"spikes"``,
            ``"ieeg"``, ``"eeg"``, ``"meg"``, ``"muae"``, ``"generic"``).

    Returns:
        :class:`PDCResult` containing ``freqs_hz``, ``pdc``, ``dtf``, optional
        ``band_pdc``/``band_dtf``, surrogate ``p_*``/``q_*`` arrays, ``order``,
        ``spectral_radius``, and ``is_stable``.

    Raises:
        TypeError: On omitted required keyword arguments (``fs``,
            ``n_surrogates``) or invalid ``rng``.
        ValueError: On invalid shapes, non-finite/boolean/complex/masked data,
            insufficient samples for the requested MVAR order, invalid
            parameters, or ``surrogate_method='trial_shuffle'`` with ``< 2``
            trials.

    References:
        Baccalá, L. A., & Sameshima, K. (2001). Partial directed coherence: a new
        concept in neural structure determination. *Biological Cybernetics*,
        84(6), 463-474. doi:10.1007/PL00007990

        Baccalá, L. A., Takahashi, D. Y., & Sameshima, K. (2007). Generalized
        partial directed coherence. *2007 15th International Conference on
        Digital Signal Processing (ICDSP)*, 163-166.
        doi:10.1109/ICDSP.2007.4288544

        Kamiński, M. J., & Blinowska, K. J. (1991). A new method of the
        description of the information flow in the brain structures. *Biological
        Cybernetics*, 65(3), 203-210. doi:10.1007/BF00198091

        Lütkepohl, H. (2005). *New Introduction to Multiple Time Series
        Analysis*. Springer. doi:10.1007/978-3-540-27752-1

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal of
        the Royal Statistical Society Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "partial_directed_coherence"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_pdc_inputs(
        data,
        fs,
        order,
        max_order,
        criterion,
        n_freqs,
        bands_hz,
        normalization,
        ridge,
        detrend,
        n_surrogates,
        surrogate_method,
        func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)

    data_3d = cfg["data_3d"]
    n_trials = cfg["n_trials"]
    n_channels = cfg["n_channels"]
    n_times = cfg["n_times"]
    fs_val = cfg["fs"]
    n_freqs_val = cfg["n_freqs"]
    norm_mode = cfg["normalization"]
    ridge_val = cfg["ridge"]
    n_surr = cfg["n_surrogates"]
    surr_mode = cfg["surrogate_method"]
    bands = cfg["bands_hz"]

    freqs_hz = np.linspace(0.0, 0.5 * fs_val, n_freqs_val, dtype=np.float64)
    nan_spec = np.full((n_channels, n_channels, n_freqs_val), np.nan, dtype=np.float64)

    params: Dict[str, Any] = {
        "fs": fs_val,
        "order": cfg["order"],
        "max_order": cfg["max_order"],
        "criterion": cfg["criterion"],
        "n_freqs": n_freqs_val,
        "bands_hz": (
            None if bands is None else {k: [float(v[0]), float(v[1])] for k, v in bands.items()}
        ),
        "normalization": norm_mode,
        "ridge": ridge_val,
        "detrend": cfg["detrend"],
        "n_surrogates": n_surr,
        "n_valid_surrogates": 0,
        "surrogate_method": surr_mode,
        "surrogate_scheme": surr_mode if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }

    x_unit, log10_scale, is_deg = _standardize_channels(data_3d, cfg["detrend"])
    if is_deg:
        fallback_order = 1 if cfg["order"] == "auto" else int(cfg["order"])
        return PDCResult(
            freqs_hz=freqs_hz,
            pdc=nan_spec.copy(),
            dtf=nan_spec.copy(),
            band_pdc=_band_means(nan_spec, freqs_hz, bands),
            band_dtf=_band_means(nan_spec, freqs_hz, bands),
            p_pdc=nan_spec.copy(),
            q_pdc=nan_spec.copy(),
            p_dtf=nan_spec.copy(),
            q_dtf=nan_spec.copy(),
            order=fallback_order,
            order_scores=None,
            spectral_radius=float("nan"),
            is_stable=False,
            is_degenerate=True,
            n_channels=n_channels,
            n_trials=n_trials,
            n_times=n_times,
            n_surrogates=n_surr,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    if cfg["order"] == "auto":
        sel_order, order_scores, order_failed = _select_mvar_order(
            x_unit, cfg["max_order"], cfg["criterion"], ridge_val
        )
    else:
        sel_order = int(cfg["order"])
        order_scores = None
        order_failed = False

    if order_failed:
        return PDCResult(
            freqs_hz=freqs_hz,
            pdc=nan_spec.copy(),
            dtf=nan_spec.copy(),
            band_pdc=_band_means(nan_spec, freqs_hz, bands),
            band_dtf=_band_means(nan_spec, freqs_hz, bands),
            p_pdc=nan_spec.copy(),
            q_pdc=nan_spec.copy(),
            p_dtf=nan_spec.copy(),
            q_dtf=nan_spec.copy(),
            order=sel_order,
            order_scores=order_scores,
            spectral_radius=float("nan"),
            is_stable=False,
            is_degenerate=True,
            n_channels=n_channels,
            n_trials=n_trials,
            n_times=n_times,
            n_surrogates=n_surr,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    a_lags, sigma_ml, fit_failed = _fit_mvar(x_unit, sel_order, ridge_val)
    if fit_failed or (ridge_val == 0.0 and _is_singular_covariance(sigma_ml)):
        return PDCResult(
            freqs_hz=freqs_hz,
            pdc=nan_spec.copy(),
            dtf=nan_spec.copy(),
            band_pdc=_band_means(nan_spec, freqs_hz, bands),
            band_dtf=_band_means(nan_spec, freqs_hz, bands),
            p_pdc=nan_spec.copy(),
            q_pdc=nan_spec.copy(),
            p_dtf=nan_spec.copy(),
            q_dtf=nan_spec.copy(),
            order=sel_order,
            order_scores=order_scores,
            spectral_radius=float("nan"),
            is_stable=False,
            is_degenerate=True,
            n_channels=n_channels,
            n_trials=n_trials,
            n_times=n_times,
            n_surrogates=n_surr,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    spec_rad = _companion_spectral_radius(a_lags)
    pdc, dtf, spec_deg = _pdc_dtf_from_mvar(
        a_lags, sigma_ml, log10_scale, freqs_hz, fs_val, norm_mode
    )

    if spec_deg:
        return PDCResult(
            freqs_hz=freqs_hz,
            pdc=nan_spec.copy(),
            dtf=nan_spec.copy(),
            band_pdc=_band_means(nan_spec, freqs_hz, bands),
            band_dtf=_band_means(nan_spec, freqs_hz, bands),
            p_pdc=nan_spec.copy(),
            q_pdc=nan_spec.copy(),
            p_dtf=nan_spec.copy(),
            q_dtf=nan_spec.copy(),
            order=sel_order,
            order_scores=order_scores,
            spectral_radius=spec_rad,
            is_stable=False,
            is_degenerate=True,
            n_channels=n_channels,
            n_trials=n_trials,
            n_times=n_times,
            n_surrogates=n_surr,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    is_stable = bool(math.isfinite(spec_rad) and spec_rad < 1.0)
    band_pdc = _band_means(pdc, freqs_hz, bands)
    band_dtf = _band_means(dtf, freqs_hz, bands)

    if n_surr > 0:
        counts_pdc = np.zeros((n_channels, n_channels, n_freqs_val), dtype=np.int64)
        counts_dtf = np.zeros((n_channels, n_channels, n_freqs_val), dtype=np.int64)
        valid_surr = 0
        x_surr = np.empty_like(x_unit)

        for _ in range(n_surr):
            if surr_mode == "circular_shift":
                shifts = gen.integers(0, n_times, size=(n_trials, n_channels))
                for m_idx in range(n_trials):
                    for c_idx in range(n_channels):
                        sh = int(shifts[m_idx, c_idx])
                        if sh == 0:
                            x_surr[m_idx, c_idx, :] = x_unit[m_idx, c_idx, :]
                        else:
                            x_surr[m_idx, c_idx, :] = np.roll(x_unit[m_idx, c_idx, :], sh)
            else:
                for c_idx in range(n_channels):
                    perm = gen.permutation(n_trials)
                    x_surr[:, c_idx, :] = x_unit[perm, c_idx, :]

            a_s, sig_s, fail_s = _fit_mvar(x_surr, sel_order, ridge_val)
            if fail_s or (ridge_val == 0.0 and _is_singular_covariance(sig_s)):
                continue
            pdc_s, dtf_s, deg_s = _pdc_dtf_from_mvar(
                a_s, sig_s, log10_scale, freqs_hz, fs_val, norm_mode
            )
            if deg_s:
                continue
            valid_surr += 1
            counts_pdc += (pdc_s >= pdc - _TIE_ATOL)
            counts_dtf += (dtf_s >= dtf - _TIE_ATOL)

        params["n_valid_surrogates"] = int(valid_surr)

        if valid_surr > 0:
            p_pdc = (1.0 + counts_pdc) / float(valid_surr + 1)
            p_dtf = (1.0 + counts_dtf) / float(valid_surr + 1)
            diag_idx = np.arange(n_channels)
            p_pdc[diag_idx, diag_idx, :] = np.nan
            p_dtf[diag_idx, diag_idx, :] = np.nan
            q_pdc = _apply_offdiag_fdr(p_pdc)
            q_dtf = _apply_offdiag_fdr(p_dtf)
        else:
            p_pdc = nan_spec.copy()
            q_pdc = nan_spec.copy()
            p_dtf = nan_spec.copy()
            q_dtf = nan_spec.copy()
    else:
        p_pdc = nan_spec.copy()
        q_pdc = nan_spec.copy()
        p_dtf = nan_spec.copy()
        q_dtf = nan_spec.copy()

    return PDCResult(
        freqs_hz=freqs_hz,
        pdc=pdc,
        dtf=dtf,
        band_pdc=band_pdc,
        band_dtf=band_dtf,
        p_pdc=p_pdc,
        q_pdc=q_pdc,
        p_dtf=p_dtf,
        q_dtf=q_dtf,
        order=sel_order,
        order_scores=order_scores,
        spectral_radius=spec_rad,
        is_stable=is_stable,
        is_degenerate=False,
        n_channels=n_channels,
        n_trials=n_trials,
        n_times=n_times,
        n_surrogates=n_surr,
        seed_entropy=int(seed_entropy),
        params=params,
    )
