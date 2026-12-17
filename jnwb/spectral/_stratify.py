"""Covariate and band-power trial stratification for confound-controlled comparisons.

Matches trials 1-to-1 across two conditions under an explicit standardized
distance caliper using exact linear-sum assignment
(:func:`scipy.optimize.linear_sum_assignment`). Designed for signal-agnostic
electrophysiology and general trial-feature-sample workflows where differing
band power, SNR, firing rate, or behavioral covariates confound downstream
PAC, coherence, or directed-connectivity contrasts.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence, Tuple, Union

import numpy as np
from scipy import optimize, signal

from .._units import require_positive_fs

STRATIFY_METRICS = ("chebyshev", "euclidean")


def _validate_covariates(arr: Any, name: str, func_name: str) -> np.ndarray:
    a = np.asarray(arr, dtype=float)
    if a.ndim == 1:
        a = a[:, None]
    elif a.ndim != 2:
        raise ValueError(
            f"{func_name}: {name} must be 1-D (n_trials,) or 2-D (n_trials, n_features); "
            f"got shape {a.shape}."
        )
    if a.shape[0] == 0 or a.shape[1] == 0:
        raise ValueError(f"{func_name}: {name} must be non-empty; got shape {a.shape}.")
    if not np.all(np.isfinite(a)):
        raise ValueError(f"{func_name}: {name} contains NaN or Inf.")
    return a


def _pooled_smd(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Standardized mean difference (mean_b - mean_a) / pooled_sd per feature."""
    if a.shape[0] == 0 or b.shape[0] == 0:
        return np.full(a.shape[1], np.nan, dtype=float)
    diff = np.mean(b, axis=0) - np.mean(a, axis=0)
    pooled = np.vstack([a, b])
    sd = np.std(pooled, axis=0, ddof=0)
    out = np.zeros_like(diff, dtype=float)
    nz = sd > 0.0
    out[nz] = diff[nz] / sd[nz]
    out[~nz] = np.where(diff[~nz] > 0.0, np.inf, np.where(diff[~nz] < 0.0, -np.inf, 0.0))
    return out


def match_trials_by_covariates(
    covariates_a: np.ndarray,
    covariates_b: np.ndarray,
    *,
    max_distance: float = 0.5,
    standardize: bool = True,
    metric: str = "chebyshev",
) -> Dict[str, Any]:
    """Match trials 1-to-1 across two conditions within a covariate caliper.

    Uses exact minimum-distance linear-sum assignment
    (:func:`scipy.optimize.linear_sum_assignment`) over all pairs whose
    feature distance does not exceed ``max_distance``. Deterministic and
    invariant to trial order.

    Args:
        covariates_a: Trial covariates for condition A, shape ``(n_a,)`` or
            ``(n_a, n_features)``.
        covariates_b: Trial covariates for condition B, shape ``(n_b,)`` or
            ``(n_b, n_features)``.
        max_distance: Hard upper bound (caliper) on pairwise distance for a
            matched trial pair. Must be finite and ``> 0``.
        standardize: If ``True`` (default), z-score each feature using its
            pooled mean and standard deviation across both conditions before
            computing distances.
        metric: Pairwise distance metric across features: ``"chebyshev"``
            (max absolute feature difference, default) or ``"euclidean"``.

    Returns:
        Dictionary with keys:
        - ``indices_a``: 1-D ``int64`` array of matched trial indices in A.
        - ``indices_b``: 1-D ``int64`` array of matched trial indices in B.
        - ``n_matched``: Number of matched trial pairs (``int``).
        - ``distances``: 1-D ``float`` array of pairwise distances for matched pairs.
        - ``smd_before``: 1-D ``float`` array of pooled standardized mean
          differences ``(mean_b - mean_a) / pooled_sd`` before matching.
        - ``smd_after``: 1-D ``float`` array of pooled standardized mean
          differences after matching (all ``NaN`` if ``n_matched == 0``).
        - ``max_distance``: Caliper used (``float``).
        - ``metric``: Metric used (``str``).
        - ``standardized``: Whether pooled standardization was applied (``bool``).

    Raises:
        ValueError: If inputs are non-finite, empty, wrong dimensionality, have
            mismatched feature counts, or ``max_distance`` / ``metric`` is invalid.

    References:
        Bastos, A. M., & Schoffelen, J.-M. (2016). A tutorial review of functional
        connectivity analysis methods and their interpretational pitfalls.
        Front. Syst. Neurosci. 9:175. doi:10.3389/fnsys.2015.00175
    """
    a = _validate_covariates(covariates_a, "covariates_a", "match_trials_by_covariates")
    b = _validate_covariates(covariates_b, "covariates_b", "match_trials_by_covariates")
    if a.shape[1] != b.shape[1]:
        raise ValueError(
            "match_trials_by_covariates: covariates_a and covariates_b must have the same "
            f"number of features; got {a.shape[1]} and {b.shape[1]}."
        )
    if isinstance(max_distance, bool) or not np.isfinite(float(max_distance)) or float(max_distance) <= 0.0:
        raise ValueError(
            f"match_trials_by_covariates: max_distance must be finite and > 0; got {max_distance!r}."
        )
    caliper = float(max_distance)
    if metric not in STRATIFY_METRICS:
        raise ValueError(
            f"match_trials_by_covariates: metric must be one of {STRATIFY_METRICS}; got {metric!r}."
        )

    smd_before = _pooled_smd(a, b)

    if standardize:
        pooled = np.vstack([a, b])
        mu = np.mean(pooled, axis=0)
        sd = np.std(pooled, axis=0, ddof=0)
        xa = np.zeros_like(a, dtype=float)
        xb = np.zeros_like(b, dtype=float)
        nz = sd > 0.0
        xa[:, nz] = (a[:, nz] - mu[nz]) / sd[nz]
        xb[:, nz] = (b[:, nz] - mu[nz]) / sd[nz]
        # Constant features are identical across all trials when pooled sd == 0.
    else:
        xa = a
        xb = b

    diff = np.abs(xa[:, None, :] - xb[None, :, :])
    if metric == "chebyshev":
        dist = np.max(diff, axis=2)
    elif metric == "euclidean":
        dist = np.sqrt(np.sum(diff ** 2, axis=2))
    else:
        raise ValueError(
            f"match_trials_by_covariates: metric must be one of {STRATIFY_METRICS}; got {metric!r}."
        )

    # Exact optimal maximum-cardinality minimum-distance matching under hard caliper:
    # Unmatched pairs receive a strictly larger finite penalty than any valid pair,
    # so linear_sum_assignment maximizes matched count first and minimizes total distance second.
    n_a, n_b = a.shape[0], b.shape[0]
    n_min = min(n_a, n_b)
    penalty = float(n_min + 1) * (caliper + 1.0)
    cost = np.where(dist <= caliper, dist, penalty)
    row_ind, col_ind = optimize.linear_sum_assignment(cost)

    keep = dist[row_ind, col_ind] <= caliper
    idx_a = row_ind[keep].astype(np.int64)
    idx_b = col_ind[keep].astype(np.int64)
    matched_dist = dist[idx_a, idx_b].astype(float)

    order = np.argsort(idx_a)
    idx_a = idx_a[order]
    idx_b = idx_b[order]
    matched_dist = matched_dist[order]

    smd_after = (
        _pooled_smd(a[idx_a], b[idx_b])
        if idx_a.size > 0
        else np.full(a.shape[1], np.nan, dtype=float)
    )

    return {
        "indices_a": idx_a,
        "indices_b": idx_b,
        "n_matched": int(idx_a.size),
        "distances": matched_dist,
        "smd_before": smd_before,
        "smd_after": smd_after,
        "max_distance": caliper,
        "metric": metric,
        "standardized": bool(standardize),
    }


def _normalize_bands(
    bands_hz: Union[Mapping[str, Tuple[float, float]], Tuple[float, float]],
    fs: float,
    func_name: str,
) -> Tuple[Tuple[str, ...], Tuple[Tuple[float, float], ...]]:
    nyq = 0.5 * fs
    if isinstance(bands_hz, Mapping):
        if len(bands_hz) == 0:
            raise ValueError(f"{func_name}: bands_hz mapping must be non-empty.")
        names = tuple(str(k) for k in bands_hz.keys())
        pairs = []
        for k, v in bands_hz.items():
            if not isinstance(v, (tuple, list, np.ndarray)) or len(v) != 2:
                raise ValueError(f"{func_name}: band {k!r} must be a (low_hz, high_hz) pair.")
            lo, hi = float(v[0]), float(v[1])
            if not (np.isfinite(lo) and np.isfinite(hi)) or lo <= 0.0 or hi <= lo or hi >= nyq:
                raise ValueError(
                    f"{func_name}: band {k!r}=({lo}, {hi}) must satisfy 0 < low < high < fs/2 ({nyq})."
                )
            pairs.append((lo, hi))
        return names, tuple(pairs)
    if isinstance(bands_hz, (tuple, list, np.ndarray)) and len(bands_hz) == 2:
        lo, hi = float(bands_hz[0]), float(bands_hz[1])
        if not (np.isfinite(lo) and np.isfinite(hi)) or lo <= 0.0 or hi <= lo or hi >= nyq:
            raise ValueError(
                f"{func_name}: bands_hz=({lo}, {hi}) must satisfy 0 < low < high < fs/2 ({nyq})."
            )
        return ("band",), ((lo, hi),)
    raise ValueError(
        f"{func_name}: bands_hz must be a non-empty {{name: (low_hz, high_hz)}} mapping "
        "or a single (low_hz, high_hz) pair."
    )


def _trial_band_powers(
    signals: np.ndarray,
    fs: float,
    bands: Sequence[Tuple[float, float]],
) -> np.ndarray:
    """Compute Welch integrated band power per trial, returning (n_trials, n_features)."""
    n_times = signals.shape[-1]
    nperseg = min(n_times, max(16, min(1024, n_times)))
    freqs, psd = signal.welch(signals, fs=fs, nperseg=nperseg, axis=-1)
    # psd shape: (n_trials, n_freqs) or (n_trials, n_channels, n_freqs)
    band_vals = []
    for lo, hi in bands:
        mask = (freqs >= lo) & (freqs <= hi)
        if not np.any(mask):
            raise ValueError(
                f"stratify_trials_by_power: no Welch frequency bin falls inside ({lo}, {hi}) Hz "
                f"for n_times={n_times}, fs={fs}."
            )
        if np.sum(mask) == 1:
            df = float(freqs[1] - freqs[0]) if freqs.size > 1 else 1.0
            p = psd[..., mask][..., 0] * df
        else:
            p = np.trapezoid(psd[..., mask], freqs[mask], axis=-1)
        band_vals.append(p)
    # Stack bands on last axis -> (n_trials, n_bands) or (n_trials, n_channels, n_bands)
    stacked = np.stack(band_vals, axis=-1)
    return stacked.reshape(signals.shape[0], -1)


def stratify_trials_by_power(
    signals_a: np.ndarray,
    signals_b: np.ndarray,
    *,
    fs: float,
    bands_hz: Union[Mapping[str, Tuple[float, float]], Tuple[float, float]],
    max_z_distance: float = 0.5,
    log_power: bool = True,
    metric: str = "chebyshev",
) -> Dict[str, Any]:
    """Match trials 1-to-1 across two conditions by joint band power.

    Signal-agnostic power stratification for any regularly sampled 2-D
    ``(n_trials, n_times)`` or 3-D ``(n_trials, n_channels, n_times)`` arrays
    (EEG, iEEG, MEG, LFP, binned/smoothed firing rates, or synthetic series).
    Mitigates band-power / SNR-asymmetry confounds before comparing PAC,
    coherence, or directed connectivity across conditions.

    Args:
        signals_a: Condition A trials, shape ``(n_a, n_times)`` or
            ``(n_a, n_channels, n_times)``.
        signals_b: Condition B trials, shape ``(n_b, n_times)`` or
            ``(n_b, n_channels, n_times)``.
        fs: Sampling rate in Hz (strictly positive and finite).
        bands_hz: Mapping ``{band_name: (low_hz, high_hz)}`` (e.g.
            ``{"theta": (4.0, 8.0), "gamma": (50.0, 80.0)}``) or a single
            ``(low_hz, high_hz)`` tuple.
        max_z_distance: Standardized distance caliper passed to
            :func:`match_trials_by_covariates` (default ``0.5``).
        log_power: If ``True`` (default), match on ``log10(power)`` so
            multiplicative power differences are matched on a symmetric scale.
        metric: Feature distance metric (``"chebyshev"`` or ``"euclidean"``).

    Returns:
        Dictionary with keys:
        - ``indices_a``: Matched trial indices in ``signals_a``.
        - ``indices_b``: Matched trial indices in ``signals_b``.
        - ``n_matched``: Number of matched trial pairs.
        - ``power_a``: Per-trial band power matrix for A, shape ``(n_a, n_features)``.
        - ``power_b``: Per-trial band power matrix for B, shape ``(n_b, n_features)``.
        - ``band_names``: Tuple of band names in feature order.
        - ``smd_before``: Pooled standardized mean differences before matching.
        - ``smd_after``: Pooled standardized mean differences after matching.
        - ``distances``: Matched pairwise distances.
        - ``diagnostics``: Summary metadata dict.

    Raises:
        ValueError: If inputs are non-finite, wrong shape, mismatched channel
            counts, invalid ``fs``, or invalid ``bands_hz``.

    References:
        Bastos, A. M., & Schoffelen, J.-M. (2016). A tutorial review of functional
        connectivity analysis methods and their interpretational pitfalls.
        Front. Syst. Neurosci. 9:175. doi:10.3389/fnsys.2015.00175

        Tort, A. B. L., Komorowski, R., Eichenbaum, H., & Kopell, N. (2010).
        Measuring phase-amplitude coupling between neuronal oscillations of
        different frequencies. J. Neurophysiol. 104(2), 1195-1210.
        doi:10.1152/jn.00106.2010
    """
    require_positive_fs(fs, "stratify_trials_by_power")
    a = np.asarray(signals_a, dtype=float)
    b = np.asarray(signals_b, dtype=float)
    if a.ndim not in (2, 3) or b.ndim != a.ndim:
        raise ValueError(
            "stratify_trials_by_power: signals_a and signals_b must both be 2-D "
            f"(n_trials, n_times) or 3-D (n_trials, n_channels, n_times); got {a.shape} and {b.shape}."
        )
    if a.shape[0] == 0 or b.shape[0] == 0 or a.shape[-1] < 2 or b.shape[-1] < 2:
        raise ValueError(
            f"stratify_trials_by_power: signals must be non-empty with n_times >= 2; got {a.shape} and {b.shape}."
        )
    if a.ndim == 3 and a.shape[1] != b.shape[1]:
        raise ValueError(
            "stratify_trials_by_power: signals_a and signals_b must have the same n_channels; "
            f"got {a.shape[1]} and {b.shape[1]}."
        )
    if not np.all(np.isfinite(a)):
        raise ValueError("stratify_trials_by_power: signals_a contains NaN or Inf.")
    if not np.all(np.isfinite(b)):
        raise ValueError("stratify_trials_by_power: signals_b contains NaN or Inf.")

    band_names, bands = _normalize_bands(bands_hz, float(fs), "stratify_trials_by_power")
    pow_a = _trial_band_powers(a, float(fs), bands)
    pow_b = _trial_band_powers(b, float(fs), bands)

    if log_power:
        cov_a = np.log10(np.maximum(pow_a, 1e-30))
        cov_b = np.log10(np.maximum(pow_b, 1e-30))
    else:
        cov_a = pow_a
        cov_b = pow_b

    matched = match_trials_by_covariates(
        cov_a,
        cov_b,
        max_distance=max_z_distance,
        standardize=True,
        metric=metric,
    )
    return {
        "indices_a": matched["indices_a"],
        "indices_b": matched["indices_b"],
        "n_matched": matched["n_matched"],
        "power_a": pow_a,
        "power_b": pow_b,
        "band_names": band_names,
        "smd_before": matched["smd_before"],
        "smd_after": matched["smd_after"],
        "distances": matched["distances"],
        "diagnostics": {
            "n_trials_a": int(a.shape[0]),
            "n_trials_b": int(b.shape[0]),
            "n_channels": int(a.shape[1]) if a.ndim == 3 else 1,
            "log_power": bool(log_power),
            "max_z_distance": float(max_z_distance),
            "metric": metric,
        },
    }
