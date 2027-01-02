"""Intrinsic manifold dimensionality estimation (TwoNN, Levina-Bickel MLE, PR).

Implements the scale-free TwoNN estimator (Facco et al., 2017), multi-scale
Levina-Bickel MLE (Levina & Bickel, 2004) with MacKay-Ghahramani (2005) harmonic
aggregation, and the linear participation ratio alongside a without-replacement
subsample bootstrap.

References:
    Facco, E., d'Errico, M., Rodriguez, A., & Laio, A. (2017). Estimating the
    intrinsic dimension of datasets by a minimal neighborhood information.
    *Scientific Reports*, 7, 12140. doi:10.1038/s41598-017-11873-y

    Levina, E., & Bickel, P. J. (2004). Maximum likelihood estimation of
    intrinsic dimension. *Advances in Neural Information Processing Systems*,
    17, 777-784.

    MacKay, D. J. C., & Ghahramani, Z. (2005). Comments on "Maximum likelihood
    estimation of intrinsic dimension" by E. Levina and P. Bickel (2004).
    Technical note, University of Cambridge.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant, percentile_interval, r_squared
from .connectivity._cca import _check_nonbool_int


def _check_finite_float(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    return out


def _validate_x(obj: Any, func_name: str) -> np.ndarray:
    """Validate 2-D ``(n_samples, n_features)`` finite real numeric matrix."""
    if (
        isinstance(obj, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(obj)
        or _is_dataframe_like(obj)
    ):
        raise ValueError(
            f"{func_name}: X must be a 2-D real numeric array; got {type(obj).__name__}."
        )
    if _contains_bool_element(obj):
        raise ValueError(f"{func_name}: X must be real numeric, not boolean.")
    arr = np.asarray(obj)
    if arr.ndim != 2:
        raise ValueError(
            f"{func_name}: X must be 2-D (n_samples, n_features); got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: X must be real numeric; got dtype {arr.dtype}.")
    out = np.asarray(arr, dtype=np.float64)
    if out.shape[0] < 5 or out.shape[1] < 1:
        raise ValueError(
            f"{func_name}: X requires n_samples >= 5 and n_features >= 1; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: X contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    return out


def _parse_k_values(k: Any, func_name: str) -> list[int]:
    """Validate ``k`` as int >= 2 or non-empty sequence of ints >= 2."""
    if isinstance(k, (bool, np.bool_)):
        raise ValueError(f"{func_name}: k must be an int >= 2 or sequence of ints >= 2.")
    if isinstance(k, (int, np.integer)):
        return [_check_nonbool_int(k, "k", 2, func_name)]
    if isinstance(k, (str, bytes)) or not isinstance(k, Sequence):
        raise ValueError(
            f"{func_name}: k must be an int >= 2 or a sequence of ints >= 2; "
            f"got {type(k).__name__}."
        )
    if len(k) == 0:
        raise ValueError(f"{func_name}: k sequence must be non-empty.")
    vals: list[int] = []
    for item in k:
        kv = _check_nonbool_int(item, "k", 2, func_name)
        if kv not in vals:
            vals.append(kv)
    return sorted(vals)


_EQUIDISTANT_TOL = 1e-12


def _safe_log_ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    """Compute ``log(num / den)`` without overflow on extreme distance ratios."""
    num_b, den_b = np.broadcast_arrays(num, den)
    with np.errstate(over="ignore", under="ignore", divide="ignore", invalid="ignore"):
        ratio = num_b / den_b
        use_direct = np.isfinite(ratio) & (ratio > 0.0)
        out = np.empty_like(ratio, dtype=np.float64)
        out[use_direct] = np.log(ratio[use_direct])
        if not np.all(use_direct):
            fb = ~use_direct
            out[fb] = np.log(num_b[fb]) - np.log(den_b[fb])
    return out


def _twonn_from_dists(
    dists_nn: np.ndarray,
    discard_fraction: float,
) -> tuple[float, float, str | None]:
    """Estimate TwoNN intrinsic dimension and log-log linearity ``R^2``."""
    r1 = dists_nn[:, 0]
    r2 = dists_nn[:, 1]
    log_mu = np.maximum(0.0, _safe_log_ratio(r2, r1))
    if not np.all(np.isfinite(log_mu)):
        return float("nan"), float("nan"), "nonfinite_log_ratio"
    log_mu_sorted = np.sort(log_mu)
    n_valid = int(log_mu_sorted.size)
    n_keep = max(3, round((1.0 - discard_fraction) * n_valid))
    n_keep = min(n_keep, n_valid)
    f_emp = np.arange(1, n_valid + 1, dtype=np.float64) / float(n_valid + 1)
    x = log_mu_sorted[:n_keep]
    y = -np.log(1.0 - f_emp[:n_keep])
    xx = float(np.dot(x, x))
    if not math.isfinite(xx) or xx <= 0.0 or float(np.max(x)) <= _EQUIDISTANT_TOL:
        return float("nan"), float("nan"), "equidistant_points"
    d_est = float(np.dot(x, y) / xx)
    ss_res = float(np.sum(np.square(y - d_est * x)))
    y_mean = float(np.mean(y))
    ss_tot = float(np.sum(np.square(y - y_mean)))
    r2_val = float(r_squared(ss_res, ss_tot))
    return d_est, r2_val, None


def _mle_for_k(dists_nn: np.ndarray, k_val: int) -> tuple[float, float, np.ndarray]:
    """Return ``(harmonic_mle, arithmetic_mle, local_dims)`` for neighborhood size ``k_val``."""
    r_k = dists_nn[:, k_val - 1 : k_val]
    r_j = dists_nn[:, : k_val - 1]
    log_ratios = _safe_log_ratio(r_k, r_j)
    inv_m = np.mean(log_ratios, axis=1)
    mean_inv = float(np.mean(inv_m))
    harmonic = (
        float(1.0 / mean_inv)
        if (math.isfinite(mean_inv) and mean_inv > _EQUIDISTANT_TOL)
        else float("nan")
    )
    pos = np.isfinite(inv_m) & (inv_m > _EQUIDISTANT_TOL)
    local_dims = np.full(inv_m.shape, np.nan, dtype=np.float64)
    local_dims[pos] = 1.0 / inv_m[pos]
    arithmetic = float(np.mean(local_dims[pos])) if np.any(pos) else float("nan")
    return harmonic, arithmetic, local_dims


def _neighbor_distances(pts: np.ndarray, max_k: int) -> np.ndarray:
    """Query ``max_k`` nearest non-self neighbors and drop rows with ``r_1 <= 0``."""
    tree = cKDTree(pts)
    dists, _ = tree.query(pts, k=max_k + 1)
    nn = dists[:, 1:]
    valid = nn[:, 0] > 0.0
    return nn[valid]


def _compute_intrinsic_dimensionality(
    X: Any,
    *,
    k: int | Sequence[int],
    discard_fraction: float,
    standardize: bool,
    n_bootstrap: int,
    ci_level: float,
    subsample_fraction: float,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: Any,
) -> dict[str, Any]:
    func_name = "intrinsic_dimensionality"
    if not isinstance(standardize, bool):
        raise ValueError(
            f"{func_name}: standardize must be a Python bool; got {type(standardize).__name__}."
        )
    k_list = _parse_k_values(k, func_name)
    max_k = k_list[-1]
    k_primary = k_list[len(k_list) // 2]

    disc_f = _check_finite_float(discard_fraction, "discard_fraction", func_name)
    if disc_f < 0.0 or disc_f >= 0.5:
        raise ValueError(
            f"{func_name}: discard_fraction must lie in [0.0, 0.5); got {disc_f}."
        )
    n_boot = _check_nonbool_int(n_bootstrap, "n_bootstrap", 0, func_name)
    ci_f = _check_finite_float(ci_level, "ci_level", func_name)
    if ci_f <= 0.0 or ci_f >= 1.0:
        raise ValueError(f"{func_name}: ci_level must lie in (0.0, 1.0); got {ci_f}.")
    sub_f = _check_finite_float(subsample_fraction, "subsample_fraction", func_name)
    if sub_f <= 0.2 or sub_f >= 1.0:
        raise ValueError(
            f"{func_name}: subsample_fraction must lie in (0.2, 1.0); got {sub_f}."
        )

    x_arr = _validate_x(X, func_name)
    n_samples, n_features = int(x_arr.shape[0]), int(x_arr.shape[1])

    const_mask = np.asarray(is_constant(x_arr, axis=0), dtype=bool)
    active_mask = ~const_mask
    n_active = int(np.sum(active_mask))

    params: dict[str, Any] = {
        "k": int(k_list[0]) if len(k_list) == 1 else list(k_list),
        "k_primary": int(k_primary),
        "discard_fraction": disc_f,
        "standardize": standardize,
        "n_bootstrap": n_boot,
        "ci_level": ci_f,
        "subsample_fraction": sub_f,
        "scheme": "without_replacement_subsample" if n_boot > 0 else "none",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "active_features": n_active,
        "inactive_features": int(n_features - n_active),
        "n_duplicates_dropped": 0,
        "n_unique": 0,
        "n_valid_nn": 0,
        "subsample_size": 0,
        "reason": None,
    }

    if n_active == 0:
        diagnostics["reason"] = "constant_input"
        return {
            "twonn_dim": float("nan"),
            "twonn_r2": float("nan"),
            "mle_dim": float("nan"),
            "mle_dim_arithmetic": float("nan"),
            "mle_by_k": {int(kv): float("nan") for kv in k_list},
            "local_dims": np.empty(0, dtype=np.float64),
            "participation_ratio": float("nan"),
            "effective_rank_95": 0,
            "nonlinearity_ratio": float("nan"),
            "twonn_ci": None,
            "twonn_sem": None,
            "mle_ci": None,
            "mle_sem": None,
            "n_samples": n_samples,
            "n_features": n_features,
            "n_unique": 0,
            "k_primary": int(k_primary),
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": params,
            "diagnostics": diagnostics,
        }

    x_act = x_arr[:, active_mask]
    if standardize:
        # Pre-scale per column to [-1, 1] before mean/std to avoid float64
        # overflow near 1e154..1e308 and underflow below 1e-154.
        col_max = np.max(np.abs(x_act), axis=0, keepdims=True)
        u = x_act / col_max
        u_c = u - np.mean(u, axis=0, keepdims=True)
        c_max = np.max(np.abs(u_c), axis=0)
        nz = c_max > 0.0
        u_c = u_c[:, nz] / c_max[nz][None, :]
        n_active = int(u_c.shape[1])
        diagnostics["active_features"] = n_active
        diagnostics["inactive_features"] = int(n_features - n_active)
        if n_active == 0:
            diagnostics["reason"] = "constant_input"
            return {
                "twonn_dim": float("nan"),
                "twonn_r2": float("nan"),
                "mle_dim": float("nan"),
                "mle_dim_arithmetic": float("nan"),
                "mle_by_k": {int(kv): float("nan") for kv in k_list},
                "local_dims": np.empty(0, dtype=np.float64),
                "participation_ratio": float("nan"),
                "effective_rank_95": 0,
                "nonlinearity_ratio": float("nan"),
                "twonn_ci": None,
                "twonn_sem": None,
                "mle_ci": None,
                "mle_sem": None,
                "n_samples": n_samples,
                "n_features": n_features,
                "n_unique": 0,
                "k_primary": int(k_primary),
                "is_degenerate": True,
                "seed_entropy": int(seed_entropy),
                "params": params,
                "diagnostics": diagnostics,
            }
        col_std = np.std(u_c, axis=0, ddof=0)
        x_c = u_c / col_std[None, :]
        scale = float(np.max(np.abs(x_c)))
        x_scaled = x_c / scale
    else:
        # Global pre-scale prevents float64 mean() overflow near 1e308 while
        # preserving relative column scales and offset-centering precision.
        g_max = float(np.max(np.abs(x_act)))
        u = x_act / g_max
        x_c = u - np.mean(u, axis=0, keepdims=True)
        scale = float(np.max(np.abs(x_c)))
        if scale == 0.0:
            diagnostics["reason"] = "constant_input"
            return {
                "twonn_dim": float("nan"),
                "twonn_r2": float("nan"),
                "mle_dim": float("nan"),
                "mle_dim_arithmetic": float("nan"),
                "mle_by_k": {int(kv): float("nan") for kv in k_list},
                "local_dims": np.empty(0, dtype=np.float64),
                "participation_ratio": float("nan"),
                "effective_rank_95": 0,
                "nonlinearity_ratio": float("nan"),
                "twonn_ci": None,
                "twonn_sem": None,
                "mle_ci": None,
                "mle_sem": None,
                "n_samples": n_samples,
                "n_features": n_features,
                "n_unique": 0,
                "k_primary": int(k_primary),
                "is_degenerate": True,
                "seed_entropy": int(seed_entropy),
                "params": params,
                "diagnostics": diagnostics,
            }
        x_scaled = x_c / scale

    # Linear participation ratio & 95% effective rank (scale-invariant via SVD).
    s_vals = np.linalg.svd(x_scaled, compute_uv=False)
    eigvals = s_vals * s_vals
    eig_sum = float(np.sum(eigvals))
    eig_sq_sum = float(np.sum(eigvals * eigvals))
    if eig_sum > 0.0 and eig_sq_sum > 0.0:
        pr = float((eig_sum * eig_sum) / eig_sq_sum)
        cum = np.cumsum(eigvals) / eig_sum
        eff_rank_95 = int(np.searchsorted(cum, 0.95) + 1)
    else:
        pr = float("nan")
        eff_rank_95 = 0

    # Exact duplicate row deduplication before k-NN queries.
    x_u = np.unique(x_scaled, axis=0)
    n_unique = int(x_u.shape[0])
    diagnostics["n_unique"] = n_unique
    diagnostics["n_duplicates_dropped"] = int(n_samples - n_unique)
    min_needed = max(5, max_k + 1)
    if n_unique < min_needed:
        raise ValueError(
            f"{func_name}: only {n_unique} unique sample(s) after deduplication; "
            f"need >= {min_needed} for max(k)={max_k}."
        )

    nn_dists = _neighbor_distances(x_u, max_k)
    n_valid = int(nn_dists.shape[0])
    diagnostics["n_valid_nn"] = n_valid
    if n_valid < 3:
        diagnostics["reason"] = "insufficient_positive_neighbors"
        return {
            "twonn_dim": float("nan"),
            "twonn_r2": float("nan"),
            "mle_dim": float("nan"),
            "mle_dim_arithmetic": float("nan"),
            "mle_by_k": {int(kv): float("nan") for kv in k_list},
            "local_dims": np.empty(0, dtype=np.float64),
            "participation_ratio": pr,
            "effective_rank_95": eff_rank_95,
            "nonlinearity_ratio": float("nan"),
            "twonn_ci": None,
            "twonn_sem": None,
            "mle_ci": None,
            "mle_sem": None,
            "n_samples": n_samples,
            "n_features": n_features,
            "n_unique": n_unique,
            "k_primary": int(k_primary),
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": params,
            "diagnostics": diagnostics,
        }

    twonn_dim, twonn_r2, twonn_reason = _twonn_from_dists(nn_dists, disc_f)
    if twonn_reason is not None:
        diagnostics["reason"] = twonn_reason

    mle_by_k: dict[int, float] = {}
    mle_dim = float("nan")
    mle_arith = float("nan")
    local_dims = np.empty(0, dtype=np.float64)
    for kv in k_list:
        h_val, a_val, l_arr = _mle_for_k(nn_dists, kv)
        mle_by_k[int(kv)] = h_val
        if kv == k_primary:
            mle_dim = h_val
            mle_arith = a_val
            local_dims = l_arr

    nonlin_ratio = (
        float(pr / twonn_dim)
        if (math.isfinite(pr) and math.isfinite(twonn_dim) and twonn_dim > 0.0)
        else float("nan")
    )

    twonn_ci: tuple[float, float] | None = None
    twonn_sem: float | None = None
    mle_ci: tuple[float, float] | None = None
    mle_sem: float | None = None
    if n_boot > 0:
        sub_n = max(max_k + 2, round(sub_f * n_unique))
        if sub_n >= n_unique:
            raise ValueError(
                f"{func_name}: subsample size ({sub_n}) must be strictly less than "
                f"n_unique ({n_unique}) for without-replacement bootstrap "
                f"(lower subsample_fraction or max(k)={max_k}, or collect more samples)."
            )
        diagnostics["subsample_size"] = int(sub_n)
        boot_twonn = np.empty(n_boot, dtype=np.float64)
        boot_mle = np.empty(n_boot, dtype=np.float64)
        for b in range(n_boot):
            idx = gen.choice(n_unique, size=sub_n, replace=False)
            nn_b = _neighbor_distances(x_u[idx], k_primary)
            if nn_b.shape[0] < 3:
                boot_twonn[b] = float("nan")
                boot_mle[b] = float("nan")
                continue
            boot_twonn[b], _, _ = _twonn_from_dists(nn_b, disc_f)
            boot_mle[b], _, _ = _mle_for_k(nn_b, k_primary)
        fin_t = boot_twonn[np.isfinite(boot_twonn)]
        fin_m = boot_mle[np.isfinite(boot_mle)]
        if fin_t.size >= 2:
            lo_t, hi_t = percentile_interval(fin_t, ci_f)
            twonn_ci = (float(lo_t), float(hi_t))
            twonn_sem = float(np.std(fin_t, ddof=1))
        else:
            twonn_ci = (float("nan"), float("nan"))
            twonn_sem = float("nan")
        if fin_m.size >= 2:
            lo_m, hi_m = percentile_interval(fin_m, ci_f)
            mle_ci = (float(lo_m), float(hi_m))
            mle_sem = float(np.std(fin_m, ddof=1))
        else:
            mle_ci = (float("nan"), float("nan"))
            mle_sem = float("nan")

    return {
        "twonn_dim": float(twonn_dim),
        "twonn_r2": float(twonn_r2),
        "mle_dim": float(mle_dim),
        "mle_dim_arithmetic": float(mle_arith),
        "mle_by_k": mle_by_k,
        "local_dims": local_dims,
        "participation_ratio": pr,
        "effective_rank_95": eff_rank_95,
        "nonlinearity_ratio": nonlin_ratio,
        "twonn_ci": twonn_ci,
        "twonn_sem": twonn_sem,
        "mle_ci": mle_ci,
        "mle_sem": mle_sem,
        "n_samples": n_samples,
        "n_features": n_features,
        "n_unique": n_unique,
        "k_primary": int(k_primary),
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": diagnostics,
    }
