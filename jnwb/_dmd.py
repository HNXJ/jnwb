"""Dynamic Mode Decomposition (DMD) with Hankel time-delay embedding.

Implements exact and projected DMD (Schmid, 2010), multi-trial Hankel
time-delay embedding without cross-trial boundary straddling (Brunton et al.,
2016), leak-free trial-level K-fold cross-validated 1-step observable R^2, and
explicit-null surrogate testing (``"circular_shift"`` or ``"time_shuffle"``)
with right-tailed Phipson-Smyth Monte Carlo p-values (Phipson & Smyth, 2010).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ._spread import is_constant, r_squared
from .permutation import (
    _TIE_RTOL,
    _count_at_least_as_extreme,
    _p_from_count,
)

_NULL_METHODS = ("circular_shift", "time_shuffle")
_ZERO_EIG_TOL = 1e-15
_GROWTH_ZERO_TOL = 1e-12
_SVD_REL_TOL = 1e-12


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_strict_bool(val: Any, name: str, func_name: str) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, np.bool_):
        raise ValueError(f"{func_name}: {name} must be a Python bool, not numpy.bool_.")  # noqa: TRY004
    raise ValueError(f"{func_name}: {name} must be a bool; got {type(val).__name__}.")


def _contains_bool(obj: Any) -> bool:
    if isinstance(obj, (bool, np.bool_)):
        return True
    if isinstance(obj, np.ndarray):
        if obj.dtype.kind == "b":
            return True
        if obj.dtype.kind == "O":
            return any(_contains_bool(item) for item in obj.flat)
        return False
    if isinstance(obj, (list, tuple)):
        return any(_contains_bool(item) for item in obj)
    return False


def _to_finite_float(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)):
        raise ValueError(f"{func_name}: {name} must be a finite real float, not bool.")
    if not isinstance(val, (int, float, np.integer, np.floating)):
        raise TypeError(
            f"{func_name}: {name} must be a finite real float; got {type(val).__name__}."
        )
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{func_name}: {name} must be finite; got {val!r}.")
    return out


def _validate_data(data: Any, func_name: str) -> tuple[np.ndarray, bool]:
    if isinstance(data, np.ma.MaskedArray):
        raise ValueError(f"{func_name}: data must not be a masked array.")
    if hasattr(data, "to_numpy") and hasattr(data, "columns"):
        raise ValueError(
            f"{func_name}: data must be a 2-D or 3-D numeric array, not a DataFrame."
        )
    if _contains_bool(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        arr = np.asarray(data)
    except Exception as exc:  # pragma: no cover - defensive
        raise TypeError(f"{func_name}: data could not be converted to a numeric array.") from exc
    if arr.dtype.kind == "b":
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    if arr.dtype.kind == "c":
        raise ValueError(f"{func_name}: data must be real numeric, not complex.")
    if arr.dtype.kind not in ("i", "u", "f"):
        raise TypeError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    arr = np.asarray(arr, dtype=np.float64)
    if arr.ndim not in (2, 3):
        raise ValueError(f"{func_name}: data must be 2-D or 3-D; got {arr.ndim}-D.")
    if arr.size == 0 or any(dim == 0 for dim in arr.shape):
        raise ValueError(f"{func_name}: data must be non-empty.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: data contains non-finite values (NaN or Inf).")
    is_2d = arr.ndim == 2
    return (arr[None, :, :] if is_2d else arr), is_2d


def _validate_rank(
    rank: Any, max_dim: int, func_name: str
) -> tuple[str, int | float | None]:
    if rank is None:
        return "auto", None
    if isinstance(rank, (bool, np.bool_)):
        raise ValueError(f"{func_name}: rank must be None, an int, or a float in (0, 1], not bool.")
    if _is_exact_int(rank):
        r_int = int(rank)
        if r_int < 1 or r_int > max_dim:
            raise ValueError(
                f"{func_name}: integer rank must lie in [1, {max_dim}]; got {r_int}."
            )
        return "int", r_int
    if isinstance(rank, (float, np.floating)):
        r_f = float(rank)
        if not math.isfinite(r_f) or not (0.0 < r_f <= 1.0):
            raise ValueError(
                f"{func_name}: float rank (energy fraction) must lie in (0, 1]; got {rank!r}."
            )
        return "energy", r_f
    raise TypeError(
        f"{func_name}: rank must be None, an int, or a float in (0, 1]; got {type(rank).__name__}."
    )


def _safe_channel_means(x: np.ndarray) -> tuple[np.ndarray, bool]:
    """Compute per-channel means ``(1, C, 1)`` safely across ``[-1.5e308, 1.5e308]``."""
    n_channels = int(x.shape[1])
    mu = np.zeros((1, n_channels, 1), dtype=np.float64)
    has_inf_span = False
    for c in range(n_channels):
        ch = x[:, c, :]
        if bool(is_constant(ch)):
            mu[0, c, 0] = float(ch.flat[0])
            continue
        x0 = float(np.min(ch))
        x1 = float(np.max(ch))
        span = x1 - x0
        if math.isfinite(span):
            mu[0, c, 0] = x0 + float(np.mean(ch - x0))
        else:
            has_inf_span = True
            half_span = 0.5 * x1 - 0.5 * x0
            mid = 0.5 * x1 + 0.5 * x0
            z_ch = (ch / half_span) - (mid / half_span)
            mu[0, c, 0] = mid + float(np.mean(z_ch)) * half_span
    return mu, has_inf_span


def _center_and_scale(
    x_train: np.ndarray, center: bool
) -> tuple[np.ndarray, np.ndarray, float, bool]:
    """Center (optionally per channel) and globally scale to ``[-1, 1]`` in uniform units."""
    n_channels = int(x_train.shape[1])
    if center:
        if all(bool(is_constant(x_train[:, c, :])) for c in range(n_channels)):
            mu_flat, _ = _safe_channel_means(x_train)
            return np.zeros_like(x_train), mu_flat, 0.0, True
        mu, has_inf_span = _safe_channel_means(x_train)
    else:
        mu = np.zeros((1, n_channels, 1), dtype=np.float64)
        has_inf_span = False

    if not has_inf_span:
        work = (x_train - mu) if center else x_train
        if np.all(np.isfinite(work)):
            max_abs = float(np.max(np.abs(work)))
            if max_abs == 0.0:
                return np.zeros_like(x_train), mu, 0.0, True
            if math.isfinite(max_abs):
                return work / max_abs, mu, max_abs, False

    # Global uniform rescaling avoids overflow AND keeps cross-channel units consistent
    # even when one channel spans [-1.5e308, +1.5e308] beside an O(1) channel.
    g_half = 0.0
    for c in range(n_channels):
        ch = x_train[:, c, :]
        x0 = float(np.min(ch))
        x1 = float(np.max(ch))
        hs = 0.5 * x1 - 0.5 * x0
        if hs > g_half:
            g_half = hs
        g_half = max(g_half, 0.5 * abs(x0), 0.5 * abs(x1))
    if g_half == 0.0 or not math.isfinite(g_half):
        return np.zeros_like(x_train), mu, 0.0, True

    x_g = x_train / g_half
    if center:
        mu_g = np.mean(x_g, axis=(0, 2), keepdims=True)
        work_g = x_g - mu_g
        mu = mu_g * g_half
    else:
        work_g = x_g
    max_g = float(np.max(np.abs(work_g)))
    if max_g == 0.0 or not math.isfinite(max_g):
        return np.zeros_like(x_train), mu, 0.0, True
    return work_g / max_g, mu, max_g * g_half, False


def _scale_validation_safe(
    x_va: np.ndarray, mu: np.ndarray, max_abs: float
) -> np.ndarray:
    """Compute ``(x_va - mu) / max_abs`` without overflowing opposite-signed extremes."""
    with np.errstate(over="ignore", under="ignore"):
        diff = x_va - mu
    if np.all(np.isfinite(diff)) and math.isfinite(max_abs) and max_abs > 0.0:
        return diff / max_abs
    # Fall back to half-scaled division if max_abs overflowed or x_va - mu hit inf.
    if not math.isfinite(max_abs):
        g_half = max(0.5 * float(np.max(np.abs(x_va))), 0.5 * float(np.max(np.abs(mu))))
        if g_half == 0.0:
            return np.zeros_like(x_va)
        return (x_va / g_half) - (mu / g_half)
    return (x_va / max_abs) - (mu / max_abs)


def _build_hankel_pairs(
    arr_3d: np.ndarray, n_delays: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build delay-embedded ``(X_mat, Y_mat, H0)`` without cross-trial straddling."""
    n_trials, n_channels, n_times = arr_3d.shape
    m_t = n_times - n_delays
    x_blocks = []
    y_blocks = []
    h0 = np.empty((n_delays * n_channels, n_trials), dtype=np.float64)
    for j in range(n_trials):
        cols = [arr_3d[j, :, d : d + m_t + 1] for d in range(n_delays)]
        h_j = np.vstack(cols)  # (n_delays * n_channels, m_t + 1)
        x_blocks.append(h_j[:, :m_t])
        y_blocks.append(h_j[:, 1 : m_t + 1])
        h0[:, j] = h_j[:, 0]
    return np.hstack(x_blocks), np.hstack(y_blocks), h0


def _choose_rank(s: np.ndarray, rank_mode: str, rank_val: int | float | None) -> tuple[int, int]:
    """Return ``(selected_rank, numerical_rank)``."""
    tol_s = _SVD_REL_TOL * float(s[0])
    n_nonzero = int(np.sum(s > tol_s))
    if n_nonzero == 0:
        return 0, 0
    if rank_mode == "auto":
        return n_nonzero, n_nonzero
    if rank_mode == "int":
        return min(int(rank_val), n_nonzero), n_nonzero  # type: ignore[arg-type]
    # Energy fraction mode.
    s_nz = s[:n_nonzero]
    energy = s_nz * s_nz
    total = float(np.sum(energy))
    if total <= 0.0 or not math.isfinite(total):
        return 1, n_nonzero
    cum = np.cumsum(energy) / total
    idx = int(np.searchsorted(cum, float(rank_val), side="left"))  # type: ignore[arg-type]
    return min(idx + 1, n_nonzero), n_nonzero


def _fit_reduced_dmd(
    x_mat: np.ndarray,
    y_mat: np.ndarray,
    rank_mode: str,
    rank_val: int | float | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int] | None:
    """Compute thin SVD and reduced DMD operator ``A_tilde``."""
    u, s, vt = np.linalg.svd(x_mat, full_matrices=False)
    if s.size == 0 or float(s[0]) <= 0.0 or not np.all(np.isfinite(s)):
        return None
    r_sel, n_nz = _choose_rank(s, rank_mode, rank_val)
    if r_sel == 0:
        return None
    u_r = u[:, :r_sel]
    s_r = s[:r_sel]
    v_r = vt[:r_sel, :].T
    y_vs = y_mat @ (v_r / s_r[None, :])
    a_tilde = u_r.T @ y_vs
    if not np.all(np.isfinite(a_tilde)):
        return None
    return u_r, s_r, v_r, y_vs, a_tilde, r_sel, n_nz


def _predict_obs(
    x_mat: np.ndarray,
    u_r: np.ndarray,
    y_vs: np.ndarray,
    a_tilde: np.ndarray,
    n_channels: int,
    exact: bool,
) -> np.ndarray:
    """Predict the newest 1-step-ahead observable block ``x(t + n_delays)``."""
    z_r = u_r.T @ x_mat
    if exact:
        return (y_vs[-n_channels:, :] @ z_r)
    return (u_r[-n_channels:, :] @ (a_tilde @ z_r))


def _obs_r2_from_operator(
    x_mat: np.ndarray,
    y_mat: np.ndarray,
    u_r: np.ndarray,
    y_vs: np.ndarray,
    a_tilde: np.ndarray,
    n_channels: int,
    exact: bool,
) -> tuple[float, float]:
    """Return ``(rss, tss)`` on newest observable rows ``[-n_channels:]``."""
    y_hat_obs = _predict_obs(x_mat, u_r, y_vs, a_tilde, n_channels, exact)
    y_obs = y_mat[-n_channels:, :]
    resid = y_obs - y_hat_obs
    centered = y_obs - np.mean(y_obs, axis=1, keepdims=True)
    return float(np.sum(resid * resid)), float(np.sum(centered * centered))


def _fit_cv_r2(
    arr_3d: np.ndarray,
    *,
    n_delays: int,
    rank_mode: str,
    rank_val: int | float | None,
    exact: bool,
    center: bool,
    n_folds: int,
) -> float:
    """Compute leak-free trial-level K-fold 1-step observable ``cv_r2``."""
    n_trials, n_channels, _ = arr_3d.shape
    fold_ids = np.arange(n_trials) % n_folds
    mu_ref, _ = _safe_channel_means(arr_3d) if center else (
        np.zeros((1, n_channels, 1), dtype=np.float64),
        False,
    )
    mu_ref_2d = mu_ref[0]  # (C, 1)

    fold_y_s: list[np.ndarray] = []
    fold_yh_s: list[np.ndarray] = []
    fold_scales: list[float] = []
    fold_mu_deltas: list[np.ndarray] = []

    for fold in range(n_folds):
        tr_mask = fold_ids != fold
        va_mask = ~tr_mask
        x_tr_raw = arr_3d[tr_mask]
        x_va_raw = arr_3d[va_mask]
        x_tr_s, mu_f, max_abs, is_deg = _center_and_scale(x_tr_raw, center)
        if is_deg:
            return math.nan
        x_tr_mat, y_tr_mat, _ = _build_hankel_pairs(x_tr_s, n_delays)
        fit = _fit_reduced_dmd(x_tr_mat, y_tr_mat, rank_mode, rank_val)
        if fit is None:
            return math.nan
        u_r, _, _, y_vs, a_tilde, _, _ = fit
        x_va_s = _scale_validation_safe(x_va_raw, mu_f, max_abs)
        x_va_mat, y_va_mat, _ = _build_hankel_pairs(x_va_s, n_delays)
        y_hat_obs_s = _predict_obs(x_va_mat, u_r, y_vs, a_tilde, n_channels, exact)
        fold_y_s.append(y_va_mat[-n_channels:, :])
        fold_yh_s.append(y_hat_obs_s)
        fold_scales.append(max_abs)
        fold_mu_deltas.append(mu_f[0])

    # Require finite positive fold scales (avoid silently zeroing an overflowed fold)
    # and combine on a single common scale + offset mu_ref so training-mean error
    # never leaks into TSS and opposite-signed means near +-1e308 never overflow.
    if not all(math.isfinite(sc) and sc > 0.0 for sc in fold_scales):
        return math.nan
    common = max(fold_scales)
    if common == 0.0 or not math.isfinite(common):
        return math.nan
    y_parts = []
    yh_parts = []
    for y_s, yh_s, sc, mu_f0 in zip(fold_y_s, fold_yh_s, fold_scales, fold_mu_deltas):
        ratio = sc / common
        shift = ((mu_f0 / common) - (mu_ref_2d / common)) if center else 0.0
        y_parts.append(y_s * ratio + shift)
        yh_parts.append(yh_s * ratio + shift)
    y_cat = np.hstack(y_parts)
    yhat_cat = np.hstack(yh_parts)
    if not (np.all(np.isfinite(y_cat)) and np.all(np.isfinite(yhat_cat))):
        return math.nan
    centered = y_cat - np.mean(y_cat, axis=1, keepdims=True)
    tss = float(np.sum(centered * centered))
    resid = y_cat - yhat_cat
    rss = float(np.sum(resid * resid))
    if not (math.isfinite(tss) and math.isfinite(rss)):
        return math.nan
    return r_squared(rss, tss)


def _surrogate_score(
    arr_3d: np.ndarray,
    *,
    n_delays: int,
    rank_mode: str,
    rank_val: int | float | None,
    exact: bool,
    center: bool,
    n_folds: int,
) -> float:
    if n_folds >= 2:
        return _fit_cv_r2(
            arr_3d,
            n_delays=n_delays,
            rank_mode=rank_mode,
            rank_val=rank_val,
            exact=exact,
            center=center,
            n_folds=n_folds,
        )
    x_s, _, _, is_deg = _center_and_scale(arr_3d, center)
    if is_deg:
        return math.nan
    x_mat, y_mat, _ = _build_hankel_pairs(x_s, n_delays)
    fit = _fit_reduced_dmd(x_mat, y_mat, rank_mode, rank_val)
    if fit is None:
        return math.nan
    u_r, _, _, y_vs, a_tilde, _, _ = fit
    rss, tss = _obs_r2_from_operator(
        x_mat, y_mat, u_r, y_vs, a_tilde, int(arr_3d.shape[1]), exact
    )
    if not (math.isfinite(tss) and math.isfinite(rss)):
        return math.nan
    return r_squared(rss, tss)


def _make_surrogate(
    arr_3d: np.ndarray, null_method: str, gen: np.random.Generator
) -> np.ndarray:
    n_trials, n_channels, n_times = arr_3d.shape
    out = np.empty_like(arr_3d)
    if null_method == "circular_shift":
        for j in range(n_trials):
            for c in range(n_channels):
                shift = int(gen.integers(1, n_times))
                out[j, c] = np.roll(arr_3d[j, c], shift)
    else:
        for j in range(n_trials):
            perm = gen.permutation(n_times)
            out[j] = arr_3d[j][:, perm]
    return out


def _empty_result(
    *,
    n_trials: int,
    n_channels: int,
    n_times: int,
    n_delays: int,
    dt_s: float,
    n_surr: int,
    n_folds: int,
    seed_entropy: int,
    params: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    empty_c1 = np.empty(0, dtype=np.complex128)
    empty_f1 = np.empty(0, dtype=np.float64)
    return {
        "eigenvalues": empty_c1,
        "frequencies_hz": empty_f1,
        "growth_rates_per_s": empty_f1.copy(),
        "timescales_s": empty_f1.copy(),
        "modes": np.empty((n_channels, 0), dtype=np.complex128),
        "mode_amplitudes": empty_f1.copy(),
        "singular_values": empty_f1.copy(),
        "r2": math.nan,
        "cv_r2": math.nan if n_folds >= 2 else None,
        "spectral_radius": math.nan,
        "p_value": math.nan if n_surr > 0 else None,
        "surrogate_r2_mean": math.nan if n_surr > 0 else None,
        "surrogate_r2_std": math.nan if n_surr > 0 else None,
        "rank": 0,
        "n_delays": n_delays,
        "n_trials": n_trials,
        "n_channels": n_channels,
        "n_times": n_times,
        "dt_s": dt_s,
        "n_surrogates": n_surr,
        "is_degenerate": True,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": {
            "numerical_rank": 0,
            "n_snapshot_pairs": n_trials * (n_times - n_delays),
            "n_zero_eigenvalues": 0,
            "n_projected_fallbacks": 0,
            "n_valid_surrogates": 0,
            "reason": reason,
        },
    }


def _extract_dmd_modes(
    u_r: np.ndarray,
    y_vs: np.ndarray,
    a_tilde: np.ndarray,
    h0: np.ndarray,
    *,
    exact_b: bool,
    max_abs: float,
    dt_f: float,
    inv_dt: float,
    n_channels: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int]:
    """Compute, normalize, and deterministically sort DMD eigenpairs and modes."""
    r_sel = int(u_r.shape[1])
    eigs, w_eig = np.linalg.eig(a_tilde)
    phi_aug = (y_vs @ w_eig) if exact_b else (u_r @ w_eig)

    col_maxs = np.max(np.abs(phi_aug), axis=0)
    n_fallbacks = 0
    if exact_b:
        for k in range(r_sel):
            if not math.isfinite(col_maxs[k]) or float(col_maxs[k]) <= _ZERO_EIG_TOL:
                phi_aug[:, k] = u_r @ w_eig[:, k]
                n_fallbacks += 1
    for k in range(r_sel):
        c_max = float(np.max(np.abs(phi_aug[:, k])))
        if c_max > 0.0 and math.isfinite(c_max):
            scaled = phi_aug[:, k] / c_max
            phi_aug[:, k] = scaled / float(np.linalg.norm(scaled))

    b_all = np.linalg.lstsq(phi_aug, h0, rcond=None)[0]
    with np.errstate(over="ignore"):
        mode_amps = np.sqrt(np.mean(np.abs(b_all) ** 2, axis=1)) * max_abs

    freqs = np.zeros(r_sel, dtype=np.float64)
    growth = np.full(r_sel, math.nan, dtype=np.float64)
    taus = np.full(r_sel, math.nan, dtype=np.float64)
    n_zero_eigs = 0
    for k in range(r_sel):
        lam = complex(eigs[k])
        if abs(lam) <= _ZERO_EIG_TOL:
            n_zero_eigs += 1
            continue
        log_lam = np.log(lam)
        freqs[k] = float(log_lam.imag / (2.0 * math.pi * dt_f))
        with np.errstate(over="ignore"):
            g_k = float(log_lam.real * inv_dt)
        growth[k] = g_k
        if math.isfinite(g_k) and g_k < -_GROWTH_ZERO_TOL:
            taus[k] = float(-1.0 / g_k)

    # Canonical deterministic ordering: descending amplitude, |lambda|, frequency, imag.
    sort_keys = [
        (
            -(float(mode_amps[k]) if math.isfinite(mode_amps[k]) else math.inf),
            -abs(complex(eigs[k])),
            -float(freqs[k]),
            -float(eigs[k].imag),
        )
        for k in range(r_sel)
    ]
    order = np.asarray(sorted(range(r_sel), key=lambda idx: sort_keys[idx]), dtype=np.int64)
    return (
        eigs[order],
        freqs[order],
        growth[order],
        taus[order],
        phi_aug[:n_channels, order],
        mode_amps[order],
        n_zero_eigs,
        n_fallbacks,
    )


def _compute_dmd(
    data: Any,
    dt_s: float,
    *,
    rank: int | float | None,
    n_delays: int,
    exact: bool,
    center: bool,
    n_folds: int,
    null_method: str,
    n_surrogates: int,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: Any,
) -> dict[str, Any]:
    func_name = "dynamic_mode_decomposition"
    arr_3d, is_2d = _validate_data(data, func_name)
    n_trials, n_channels, n_times = int(arr_3d.shape[0]), int(arr_3d.shape[1]), int(arr_3d.shape[2])

    dt_f = _to_finite_float(dt_s, "dt_s", func_name)
    if dt_f <= 0.0:
        raise ValueError(f"{func_name}: dt_s must be > 0; got {dt_f}.")
    with np.errstate(over="ignore"):
        inv_dt = 1.0 / dt_f
    if not math.isfinite(inv_dt):
        raise ValueError(f"{func_name}: dt_s ({dt_f!r}) underflows 1 / dt_s in float64.")

    if not _is_exact_int(n_delays) or int(n_delays) < 1:
        raise ValueError(f"{func_name}: n_delays must be an integer >= 1; got {n_delays!r}.")
    d_int = int(n_delays)
    if n_times < d_int + 2:
        raise ValueError(
            f"{func_name}: n_times ({n_times}) must be >= n_delays + 2 ({d_int + 2})."
        )

    m_t = n_times - d_int
    max_dim = min(d_int * n_channels, n_trials * m_t)
    rank_mode, rank_val = _validate_rank(rank, max_dim, func_name)

    exact_b = _validate_strict_bool(exact, "exact", func_name)
    center_b = _validate_strict_bool(center, "center", func_name)

    if not _is_exact_int(n_folds) or int(n_folds) < 0 or int(n_folds) == 1:
        raise ValueError(f"{func_name}: n_folds must be 0 or an integer >= 2; got {n_folds!r}.")
    n_folds_i = int(n_folds)
    if n_folds_i >= 2:
        if is_2d:
            raise ValueError(
                f"{func_name}: n_folds >= 2 requires 3-D (n_trials, n_channels, n_times) input."
            )
        if n_trials < n_folds_i:
            raise ValueError(
                f"{func_name}: n_trials ({n_trials}) must be >= n_folds ({n_folds_i})."
            )

    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; got {null_method!r}."
        )
    if not _is_exact_int(n_surrogates) or int(n_surrogates) < 0:
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    if n_surr > 0 and null_method == "circular_shift" and n_channels < 2:
        raise ValueError(
            f"{func_name}: null_method='circular_shift' with n_surrogates > 0 requires "
            "n_channels >= 2 (use 'time_shuffle' for 1-channel input)."
        )

    params: dict[str, Any] = {
        "dt_s": dt_f,
        "rank": None if rank is None else (int(rank) if rank_mode == "int" else float(rank)),
        "rank_mode": rank_mode,
        "n_delays": d_int,
        "exact": exact_b,
        "center": center_b,
        "n_folds": n_folds_i,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "signal_class": checked_class,
        "surrogate_seed_entropy": int(seed_entropy),
    }

    arr_s, _, max_abs, is_deg = _center_and_scale(arr_3d, center_b)
    if is_deg:
        return _empty_result(
            n_trials=n_trials,
            n_channels=n_channels,
            n_times=n_times,
            n_delays=d_int,
            dt_s=dt_f,
            n_surr=n_surr,
            n_folds=n_folds_i,
            seed_entropy=seed_entropy,
            params=params,
            reason="constant_or_zero_input",
        )

    x_mat, y_mat, h0 = _build_hankel_pairs(arr_s, d_int)
    fit = _fit_reduced_dmd(x_mat, y_mat, rank_mode, rank_val)
    if fit is None:
        return _empty_result(
            n_trials=n_trials,
            n_channels=n_channels,
            n_times=n_times,
            n_delays=d_int,
            dt_s=dt_f,
            n_surr=n_surr,
            n_folds=n_folds_i,
            seed_entropy=seed_entropy,
            params=params,
            reason="zero_numerical_rank",
        )
    u_r, s_r, _, y_vs, a_tilde, r_sel, n_nz = fit

    with np.errstate(over="ignore"):
        singular_values = s_r * max_abs
    (
        eigs,
        freqs,
        growth,
        taus,
        modes,
        mode_amps,
        n_zero_eigs,
        n_fallbacks,
    ) = _extract_dmd_modes(
        u_r,
        y_vs,
        a_tilde,
        h0,
        exact_b=exact_b,
        max_abs=max_abs,
        dt_f=dt_f,
        inv_dt=inv_dt,
        n_channels=n_channels,
    )

    rss, tss = _obs_r2_from_operator(x_mat, y_mat, u_r, y_vs, a_tilde, n_channels, exact_b)
    r2 = r_squared(rss, tss) if (math.isfinite(tss) and math.isfinite(rss)) else math.nan
    spectral_radius = float(np.max(np.abs(eigs))) if eigs.size > 0 else math.nan

    cv_r2: float | None = None
    if n_folds_i >= 2:
        cv_r2 = _fit_cv_r2(
            arr_3d,
            n_delays=d_int,
            rank_mode=rank_mode,
            rank_val=rank_val,
            exact=exact_b,
            center=center_b,
            n_folds=n_folds_i,
        )

    p_value: float | None = None
    surr_mean: float | None = None
    surr_std: float | None = None
    n_valid_surr = 0
    if n_surr > 0:
        obs_stat = float(cv_r2) if n_folds_i >= 2 and cv_r2 is not None else r2
        surr_scores = np.full(n_surr, math.nan, dtype=np.float64)
        for b in range(n_surr):
            arr_b = _make_surrogate(arr_3d, null_method, gen)
            surr_scores[b] = _surrogate_score(
                arr_b,
                n_delays=d_int,
                rank_mode=rank_mode,
                rank_val=rank_val,
                exact=exact_b,
                center=center_b,
                n_folds=n_folds_i,
            )
        valid = surr_scores[np.isfinite(surr_scores)]
        n_valid_surr = int(valid.shape[0])
        if n_valid_surr >= 1:
            surr_mean = float(np.mean(valid))
            surr_std = float(np.std(valid, ddof=1)) if n_valid_surr >= 2 else math.nan
        else:
            surr_mean = math.nan
            surr_std = math.nan
        if math.isfinite(obs_stat) and n_valid_surr >= 1:
            cnt = _count_at_least_as_extreme(valid, obs_stat, "greater", atol=_TIE_RTOL)
            p_value = _p_from_count(cnt, n_valid_surr, "greater")
        else:
            p_value = math.nan

    return {
        "eigenvalues": eigs,
        "frequencies_hz": freqs,
        "growth_rates_per_s": growth,
        "timescales_s": taus,
        "modes": modes,
        "mode_amplitudes": mode_amps,
        "singular_values": singular_values,
        "r2": r2,
        "cv_r2": cv_r2,
        "spectral_radius": spectral_radius,
        "p_value": p_value,
        "surrogate_r2_mean": surr_mean,
        "surrogate_r2_std": surr_std,
        "rank": int(r_sel),
        "n_delays": d_int,
        "n_trials": n_trials,
        "n_channels": n_channels,
        "n_times": n_times,
        "dt_s": dt_f,
        "n_surrogates": n_surr,
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": {
            "numerical_rank": n_nz,
            "n_snapshot_pairs": n_trials * m_t,
            "n_zero_eigenvalues": n_zero_eigs,
            "n_projected_fallbacks": n_fallbacks,
            "n_valid_surrogates": n_valid_surr,
            "reason": "ok",
        },
    }
