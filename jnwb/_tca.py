"""Tensor Component Analysis (CP decomposition) via ALS and Nonnegative HALS.

Implements rank-``R`` Canonical Polyadic (CP) decomposition on 3-D neural data
tensors ``(n_trials, n_features, n_times)`` following Kolda & Bader (2009)
(CP-ALS and unit-norm scaling) and Williams et al. (2018), supporting
unconstrained alternating least squares (CP-ALS), nonnegative hierarchical
alternating least squares (NCP-HALS), Hungarian-matched multi-restart
similarity scoring, overflow-safe float64 scaling, and speckled masked-entry
cross-validation.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from ._spread import r_squared as _r_squared

_MIN_DIAG = 1e-15


def _is_exact_int(val: Any) -> bool:
    return isinstance(val, (int, np.integer)) and not isinstance(val, (bool, np.bool_))


def _contains_bool_element(obj: Any) -> bool:
    if isinstance(obj, (bool, np.bool_)):
        return True
    if isinstance(obj, np.ndarray):
        if obj.dtype == np.bool_:
            return True
        if obj.dtype == object:
            return any(isinstance(el, (bool, np.bool_)) for el in obj.ravel())
    if isinstance(obj, (list, tuple)):
        return any(_contains_bool_element(el) for el in obj)
    return False


def _validate_tensor_3d(data: Any, func_name: str) -> np.ndarray:
    """Validate 3-D real finite numeric array with each axis >= 2."""
    if isinstance(data, np.ma.MaskedArray):
        raise ValueError(f"{func_name}: data must not be a masked array.")
    if hasattr(data, "to_numpy") and hasattr(data, "columns"):
        raise ValueError(f"{func_name}: data must be a 3-D numeric array, not a DataFrame.")
    if isinstance(data, (str, bytes, dict, set, frozenset)):
        raise TypeError(f"{func_name}: data must be a 3-D numeric array; got {type(data).__name__}.")
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    arr = np.asarray(data)
    if arr.dtype.kind == "b":
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    if arr.dtype.kind == "c":
        raise ValueError(f"{func_name}: data must be real numeric, not complex.")
    if arr.dtype.kind not in ("i", "u", "f"):
        raise TypeError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    out = np.asarray(arr, dtype=np.float64)
    if out.ndim != 3:
        raise ValueError(f"{func_name}: data must be 3-D (n_trials, n_features, n_times); got {out.ndim}-D.")
    if any(dim < 2 for dim in out.shape):
        raise ValueError(
            f"{func_name}: each tensor axis must have length >= 2; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: data contains non-finite values (NaN or Inf).")
    return out


def _validate_float(
    val: Any, name: str, *, lo: float, hi: float | None, hi_inclusive: bool, func_name: str
) -> float:
    if isinstance(val, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    try:
        fv = float(val)
    except (TypeError, ValueError):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.") from None
    if not math.isfinite(fv) or fv < lo:
        raise ValueError(f"{func_name}: {name} must be finite and >= {lo}; got {fv!r}.")
    if hi is not None:
        bad_hi = fv > hi if hi_inclusive else fv >= hi
        if bad_hi:
            op = "<=" if hi_inclusive else "<"
            raise ValueError(f"{func_name}: {name} must be {op} {hi}; got {fv!r}.")
    return fv


def _reconstruct(
    weights: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    c: np.ndarray,
) -> np.ndarray:
    return np.einsum("r,ir,jr,kr->ijk", weights, a, b, c, optimize=True)


def _normalize_factors(
    a: np.ndarray,
    b: np.ndarray,
    c: np.ndarray,
    *,
    nonnegative: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Normalize factor columns to unit L2 norm, sort by descending weight."""
    r = int(a.shape[1])
    na = np.linalg.norm(a, axis=0)
    nb = np.linalg.norm(b, axis=0)
    nc = np.linalg.norm(c, axis=0)
    weights = na * nb * nc

    a_out = a.copy()
    b_out = b.copy()
    c_out = c.copy()
    for k in range(r):
        if na[k] > 0.0:
            a_out[:, k] /= na[k]
        if nb[k] > 0.0:
            b_out[:, k] /= nb[k]
        if nc[k] > 0.0:
            c_out[:, k] /= nc[k]
        if not nonnegative and weights[k] > 0.0:
            # Anchor signs so largest-magnitude entry of trial and feature modes is positive.
            idx_a = int(np.argmax(np.abs(a_out[:, k])))
            if a_out[idx_a, k] < 0.0:
                a_out[:, k] = -a_out[:, k]
                c_out[:, k] = -c_out[:, k]
            idx_b = int(np.argmax(np.abs(b_out[:, k])))
            if b_out[idx_b, k] < 0.0:
                b_out[:, k] = -b_out[:, k]
                c_out[:, k] = -c_out[:, k]

    order = np.argsort(weights)[::-1]
    return a_out[:, order], b_out[:, order], c_out[:, order], weights[order]


def _update_als_mode(
    mttkrp: np.ndarray,
    gram: np.ndarray,
    ridge: float,
) -> np.ndarray:
    """Solve ``(gram + ridge * I) @ A.T = mttkrp.T`` safely without silent handlers."""
    r = int(gram.shape[0])
    g_reg = gram + ridge * np.eye(r, dtype=np.float64) if ridge > 0.0 else gram
    sol, _, _, _ = np.linalg.lstsq(g_reg, mttkrp.T, rcond=None)
    return sol.T


def _update_hals_mode(
    a_cur: np.ndarray,
    mttkrp: np.ndarray,
    gram: np.ndarray,
    ridge: float,
) -> np.ndarray:
    """Sequential column-wise nonnegative HALS update."""
    a_new = a_cur.copy()
    r = int(a_new.shape[1])
    for k in range(r):
        denom = float(gram[k, k]) + ridge
        if denom <= _MIN_DIAG:
            a_new[:, k] = 0.0
            continue
        resid = mttkrp[:, k] - a_new @ gram[:, k] + float(gram[k, k]) * a_new[:, k]
        a_new[:, k] = np.maximum(0.0, resid / denom)
    return a_new


def _init_factors(
    shape: tuple[int, int, int],
    n_components: int,
    nonnegative: bool,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n0, n1, n2 = shape
    if nonnegative:
        a = np.abs(gen.standard_normal((n0, n_components))) + 0.1
        b = np.abs(gen.standard_normal((n1, n_components))) + 0.1
        c = np.abs(gen.standard_normal((n2, n_components))) + 0.1
    else:
        a = gen.standard_normal((n0, n_components))
        b = gen.standard_normal((n1, n_components))
        c = gen.standard_normal((n2, n_components))
    for mat in (a, b, c):
        norms = np.linalg.norm(mat, axis=0, keepdims=True)
        mat /= np.where(norms > 0.0, norms, 1.0)
    return a, b, c


def _fit_single_cp(
    x_s: np.ndarray,
    n_components: int,
    *,
    nonnegative: bool,
    max_iter: int,
    tol: float,
    ridge: float,
    gen: np.random.Generator,
    held_mask: np.ndarray | None = None,
    mu_train: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, bool, int]:
    """Run one CP-ALS or NCP-HALS restart on scaled tensor ``x_s``.

    Notes:
        Under NCP-HALS, ``weights`` are propagated into each mode's scaled
        active matrix before calling :func:`_update_hals_mode` so cyclic
        column coordinate descent subtracts the true weighted contributions of
        un-updated components ``j != k``. With large ``ridge > 0``, mode-wise
        renormalization concentrates effective shrinkage onto mode 2 (``c``).
        When ``held_mask`` is provided, ``x_s[held_mask]`` is never read by
        the optimizer or stopping norm ``x_norm``.
    """
    a, b, c = _init_factors(x_s.shape, n_components, nonnegative, gen)
    x_work = x_s.copy()
    if held_mask is not None:
        fill_val = max(0.0, mu_train) if nonnegative else mu_train
        x_work[held_mask] = fill_val
        x_norm = float(np.linalg.norm(x_s[~held_mask]))
    else:
        x_norm = float(np.linalg.norm(x_s))

    prev_err = math.inf
    converged = False
    n_iter = 0
    weights = np.ones(n_components, dtype=np.float64)

    for it in range(1, max_iter + 1):
        n_iter = it
        # Mode 0 (trials)
        m0 = np.einsum("ijk,jr,kr->ir", x_work, b, c, optimize=True)
        g0 = (b.T @ b) * (c.T @ c)
        if nonnegative:
            a_sc = _update_hals_mode(a * weights[None, :], m0, g0, ridge)
        else:
            a_sc = _update_als_mode(m0, g0, ridge)

        na = np.linalg.norm(a_sc, axis=0)
        weights = na.copy()
        a = a_sc / np.where(na > 0.0, na, 1.0)

        # Mode 1 (features)
        m1 = np.einsum("ijk,ir,kr->jr", x_work, a, c, optimize=True)
        g1 = (a.T @ a) * (c.T @ c)
        if nonnegative:
            b_sc = _update_hals_mode(b * weights[None, :], m1, g1, ridge)
        else:
            b_sc = _update_als_mode(m1, g1, ridge)

        nb = np.linalg.norm(b_sc, axis=0)
        weights = nb.copy()
        b = b_sc / np.where(nb > 0.0, nb, 1.0)

        # Mode 2 (time)
        m2 = np.einsum("ijk,ir,jr->kr", x_work, a, b, optimize=True)
        g2 = (a.T @ a) * (b.T @ b)
        if nonnegative:
            c_sc = _update_hals_mode(c * weights[None, :], m2, g2, ridge)
        else:
            c_sc = _update_als_mode(m2, g2, ridge)

        nc = np.linalg.norm(c_sc, axis=0)
        weights = nc.copy()
        c_unit = c_sc / np.where(nc > 0.0, nc, 1.0)
        x_hat = _reconstruct(weights, a, b, c_unit)

        if held_mask is not None:
            x_work[held_mask] = x_hat[held_mask]
            obs_diff = x_s[~held_mask] - x_hat[~held_mask]
            err = float(np.linalg.norm(obs_diff))
        else:
            err = float(np.linalg.norm(x_s - x_hat))

        c = c_unit
        denom = max(x_norm, _MIN_DIAG)
        rel_change = abs(prev_err - err) / denom
        if it > 1 and rel_change <= tol:
            converged = True
            break
        prev_err = err

    # Absorb weights back before final canonical normalization/sorting.
    a_out, b_out, c_out, w_out = _normalize_factors(
        a, b, c * weights[None, :], nonnegative=nonnegative
    )
    if held_mask is not None:
        x_hat_final = _reconstruct(w_out, a_out, b_out, c_out)
        err_final = float(np.linalg.norm(x_s[~held_mask] - x_hat_final[~held_mask]))
    else:
        x_hat_final = _reconstruct(w_out, a_out, b_out, c_out)
        err_final = float(np.linalg.norm(x_s - x_hat_final))
    return a_out, b_out, c_out, w_out, err_final, converged, n_iter


def _tca_similarity(
    fit_ref: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    fit_other: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
) -> float:
    """Williams et al. (2018) eq. 4 Hungarian-matched factor similarity in [-1, 1].

    Uses the signed triple cosine product so paired sign flips
    ``(-a, -b, c)`` remain ``+1`` while negated tensors ``(-a, b, c)`` yield
    ``-1``.
    """
    a1, b1, c1, w1 = fit_ref
    a2, b2, c2, w2 = fit_other
    r = int(w1.shape[0])
    cos_prod = (a1.T @ a2) * (b1.T @ b2) * (c1.T @ c2)
    max_w = np.maximum(w1[:, None], w2[None, :])
    min_w = np.minimum(w1[:, None], w2[None, :])
    w_pen = min_w / np.where(max_w > 0.0, max_w, 1.0)
    sim_mat = np.where(max_w > 0.0, w_pen * cos_prod, 0.0)
    row_ind, col_ind = linear_sum_assignment(-sim_mat)
    # Handle degenerate all-zero pairs cleanly.
    if float(np.max(w1)) == 0.0 and float(np.max(w2)) == 0.0:
        return 1.0
    return float(np.sum(sim_mat[row_ind, col_ind]) / float(r))


def _compute_tca(
    data: Any,
    *,
    n_components: int,
    nonnegative: bool,
    n_restarts: int,
    max_iter: int,
    tol: float,
    ridge: float,
    cv_fraction: float,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: Any,
) -> dict[str, Any]:
    """Validate inputs and run multi-restart CP-ALS / NCP-HALS TCA."""
    func_name = "tensor_component_analysis"
    arr = _validate_tensor_3d(data, func_name)
    n_trials, n_features, n_times = (int(d) for d in arr.shape)

    if not isinstance(nonnegative, bool):
        raise ValueError(
            f"{func_name}: nonnegative must be a Python bool; got {type(nonnegative).__name__}."
        )
    if nonnegative and bool(np.any(arr < 0.0)):
        raise ValueError(f"{func_name}: data contains negative entries with nonnegative=True.")

    max_rank = min(n_trials * n_features, n_trials * n_times, n_features * n_times)
    if not _is_exact_int(n_components) or int(n_components) < 1 or int(n_components) > max_rank:
        raise ValueError(
            f"{func_name}: n_components must be an integer in [1, {max_rank}]; got {n_components!r}."
        )
    r = int(n_components)

    if not _is_exact_int(n_restarts) or int(n_restarts) < 1:
        raise ValueError(f"{func_name}: n_restarts must be an integer >= 1; got {n_restarts!r}.")
    n_rest = int(n_restarts)

    if not _is_exact_int(max_iter) or int(max_iter) < 1:
        raise ValueError(f"{func_name}: max_iter must be an integer >= 1; got {max_iter!r}.")
    max_it = int(max_iter)

    tol_f = _validate_float(tol, "tol", lo=0.0, hi=None, hi_inclusive=True, func_name=func_name)
    ridge_f = _validate_float(ridge, "ridge", lo=0.0, hi=None, hi_inclusive=True, func_name=func_name)
    cv_frac = _validate_float(cv_fraction, "cv_fraction", lo=0.0, hi=0.5, hi_inclusive=False, func_name=func_name)

    scale = float(np.max(np.abs(arr)))
    params: dict[str, Any] = {
        "n_components": r,
        "nonnegative": nonnegative,
        "n_restarts": n_rest,
        "max_iter": max_it,
        "tol": tol_f,
        "ridge": ridge_f,
        "cv_fraction": cv_frac,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "scale": scale,
        "best_restart_index": 0,
        "n_converged_restarts": 0,
        "reason": None,
        "weights_overflow": False,
    }

    if scale == 0.0:
        diagnostics["reason"] = "all_zero_tensor"
        return {
            "trial_factors": np.zeros((n_trials, r), dtype=np.float64),
            "feature_factors": np.zeros((n_features, r), dtype=np.float64),
            "time_factors": np.zeros((n_times, r), dtype=np.float64),
            "weights": np.zeros(r, dtype=np.float64),
            "r_squared": math.nan,
            "explained_energy": math.nan,
            "reconstruction_error": math.nan,
            "cv_r2": math.nan if cv_frac > 0.0 else None,
            "restart_errors": np.full(n_rest, math.nan, dtype=np.float64),
            "restart_similarities": np.full(n_rest, math.nan, dtype=np.float64),
            "mean_similarity": math.nan,
            "n_components": r,
            "nonnegative": nonnegative,
            "n_trials": n_trials,
            "n_features": n_features,
            "n_times": n_times,
            "n_restarts": n_rest,
            "converged": False,
            "n_iter": 0,
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": params,
            "diagnostics": diagnostics,
        }

    x_s = arr / scale
    ss_energy = float(np.sum(x_s * x_s))
    x_mean = float(np.mean(x_s))
    ss_tot = float(np.sum((x_s - x_mean) ** 2))

    fits = []
    restart_errors = np.empty(n_rest, dtype=np.float64)
    n_conv = 0
    for idx in range(n_rest):
        fit = _fit_single_cp(
            x_s,
            r,
            nonnegative=nonnegative,
            max_iter=max_it,
            tol=tol_f,
            ridge=ridge_f,
            gen=gen,
        )
        fits.append(fit)
        restart_errors[idx] = fit[4] / math.sqrt(ss_energy)
        if fit[5]:
            n_conv += 1

    best_idx = int(np.argmin(restart_errors))
    a_best, b_best, c_best, w_s, err_best, conv_best, nit_best = fits[best_idx]
    diagnostics["best_restart_index"] = best_idx
    diagnostics["n_converged_restarts"] = n_conv

    ref_tuple = (a_best, b_best, c_best, w_s)
    sims = np.empty(n_rest, dtype=np.float64)
    for idx, fit in enumerate(fits):
        if idx == best_idx:
            sims[idx] = 1.0
        else:
            sims[idx] = _tca_similarity(ref_tuple, (fit[0], fit[1], fit[2], fit[3]))
    if n_rest >= 2:
        mean_sim = float(np.mean(np.delete(sims, best_idx)))
    else:
        mean_sim = 1.0

    ss_res = err_best * err_best
    r2_val = float(_r_squared(ss_res, ss_tot))
    explained_energy = float(_r_squared(ss_res, ss_energy))
    recon_err = float(math.sqrt(ss_res / ss_energy))

    cv_r2_val: float | None = None
    if cv_frac > 0.0:
        n_total = int(arr.size)
        n_held = max(1, min(n_total - 1, round(cv_frac * n_total)))
        flat_idx = gen.choice(n_total, size=n_held, replace=False)
        held_mask = np.zeros(n_total, dtype=bool)
        held_mask[flat_idx] = True
        held_mask = held_mask.reshape(arr.shape)
        obs_vals = arr[~held_mask]
        scale_tr = float(np.max(np.abs(obs_vals)))
        diagnostics["n_held_out_entries"] = n_held
        if scale_tr == 0.0:
            cv_r2_val = math.nan
        else:
            # Scale strictly from observed entries so held-out magnitudes cannot leak.
            obs_scaled = np.zeros_like(arr)
            obs_scaled[~held_mask] = obs_vals / scale_tr
            mu_train = float(np.mean(obs_scaled[~held_mask]))
            a_cv, b_cv, c_cv, w_cv, _, _, _ = _fit_single_cp(
                obs_scaled,
                r,
                nonnegative=nonnegative,
                max_iter=max_it,
                tol=tol_f,
                ridge=ridge_f,
                gen=gen,
                held_mask=held_mask,
                mu_train=mu_train,
            )
            x_hat_cv = _reconstruct(w_cv, a_cv, b_cv, c_cv)
            held_scaled = arr[held_mask] / scale_tr
            ss_res_held = float(np.sum((held_scaled - x_hat_cv[held_mask]) ** 2))
            ss_tot_held = float(np.sum((held_scaled - mu_train) ** 2))
            cv_r2_val = float(_r_squared(ss_res_held, ss_tot_held))

    weights_abs = np.empty_like(w_s)
    weights_overflow = False
    for k in range(r):
        wk = float(w_s[k])
        if wk == 0.0:
            weights_abs[k] = 0.0
        else:
            prod = wk * scale
            if not math.isfinite(prod):
                weights_abs[k] = math.inf
                weights_overflow = True
            else:
                weights_abs[k] = prod
    if weights_overflow:
        diagnostics["weights_overflow"] = True

    return {
        "trial_factors": a_best,
        "feature_factors": b_best,
        "time_factors": c_best,
        "weights": weights_abs,
        "r_squared": r2_val,
        "explained_energy": explained_energy,
        "reconstruction_error": recon_err,
        "cv_r2": cv_r2_val,
        "restart_errors": restart_errors,
        "restart_similarities": sims,
        "mean_similarity": mean_sim,
        "n_components": r,
        "nonnegative": nonnegative,
        "n_trials": n_trials,
        "n_features": n_features,
        "n_times": n_times,
        "n_restarts": n_rest,
        "converged": bool(conv_best),
        "n_iter": int(nit_best),
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": diagnostics,
    }
