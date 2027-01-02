"""Gaussian-Process Factor Analysis (GPFA) for single-trial neural trajectories.

Implements exact Woodbury-form EM inference, analytical L-BFGS-B timescale
optimization, SVD orthonormalization, and trial-level K-fold cross-validation
following Yu et al. (2009).

References:
    Yu, B. M., Cunningham, J. P., Santhanam, G., Ryu, S. I., Shenoy, K. V.,
    & Sahani, M. (2009). Gaussian-process factor analysis for low-dimensional
    single-trial analysis of neural population activity. *Journal of
    Neurophysiology*, 102(1), 614-635. doi:10.1152/jn.90941.2008
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.optimize import minimize

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant
from .connectivity._cca import _check_nonbool_int

_GP_EPS = 1e-3
_LOG_2PI = math.log(2.0 * math.pi)
_MIN_DIAG_VAR = 1e-12


def _check_positive_float(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a positive finite float; got {val!r}.")
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{func_name}: {name} must be a positive finite float; got {val!r}.")
    return out


def _validate_spike_counts(
    spike_counts: Any,
    *,
    sqrt_transform: bool,
    func_name: str,
) -> tuple[np.ndarray, bool]:
    """Validate 2-D or 3-D finite real numeric spike counts -> ``(M, p, T), was_2d``."""
    if (
        isinstance(spike_counts, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(spike_counts)
        or _is_dataframe_like(spike_counts)
    ):
        raise ValueError(
            f"{func_name}: spike_counts must be a 2-D or 3-D real numeric array; "
            f"got {type(spike_counts).__name__}."
        )
    if _contains_bool_element(spike_counts):
        raise ValueError(f"{func_name}: spike_counts must be real numeric, not boolean.")
    arr = np.asarray(spike_counts)
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: spike_counts must be 2-D (n_neurons, n_bins) or 3-D "
            f"(n_trials, n_neurons, n_bins); got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(
            f"{func_name}: spike_counts must be real numeric; got dtype {arr.dtype}."
        )
    out = np.asarray(arr, dtype=np.float64)
    was_2d = out.ndim == 2
    if was_2d:
        out = out[None, :, :]
    n_trials, n_neurons, n_bins = out.shape
    if n_trials < 1 or n_neurons < 1 or n_bins < 3:
        raise ValueError(
            f"{func_name}: spike_counts requires n_trials >= 1, n_neurons >= 1, "
            f"and n_bins >= 3; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: spike_counts contains "
            f"{int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    if sqrt_transform and np.any(out < 0.0):
        raise ValueError(
            f"{func_name}: spike_counts contains negative value(s) with sqrt_transform=True."
        )
    return out, was_2d


def _parse_n_components(
    n_components: Any,
    n_folds: int,
    func_name: str,
) -> tuple[list[int], bool]:
    """Validate ``n_components`` as single int >= 1 or sequence of ints >= 1."""
    if isinstance(n_components, (bool, np.bool_)):
        raise ValueError(f"{func_name}: n_components must be an int or sequence of ints.")
    if isinstance(n_components, (int, np.integer)):
        q = int(n_components)
        if q < 1:
            raise ValueError(f"{func_name}: n_components must be >= 1; got {q}.")
        return [q], False
    if isinstance(n_components, (str, bytes)) or not isinstance(n_components, Sequence):
        raise ValueError(
            f"{func_name}: n_components must be an int >= 1 or a sequence of ints >= 1; "
            f"got {type(n_components).__name__}."
        )
    if len(n_components) == 0:
        raise ValueError(f"{func_name}: n_components sequence must be non-empty.")
    candidates: list[int] = []
    for item in n_components:
        q = _check_nonbool_int(item, "n_components", 1, func_name)
        if q not in candidates:
            candidates.append(q)
    if len(candidates) > 1 and n_folds < 2:
        raise ValueError(
            f"{func_name}: passing multiple n_components candidates requires n_folds >= 2."
        )
    return sorted(candidates), len(candidates) > 1


def _idx_diff_matrix(n_bins: int) -> np.ndarray:
    """Return signed bin-index offset matrix ``(T, T)`` without squaring seconds."""
    idx = np.arange(n_bins, dtype=np.float64)
    return idx[:, None] - idx[None, :]


def _gp_kernel(idx_diff: np.ndarray, bin_s: float, tau_s: float) -> np.ndarray:
    n_bins = idx_diff.shape[0]
    scaled = idx_diff * (bin_s / tau_s)
    k_mat = (1.0 - _GP_EPS) * np.exp(-0.5 * (scaled * scaled))
    k_mat[np.diag_indices(n_bins)] += _GP_EPS
    return k_mat


def _build_block_chol(idx_diff: np.ndarray, bin_s: float, taus: np.ndarray) -> np.ndarray:
    """Return block-diagonal Cholesky factor ``L`` of shape ``(q*T, q*T)``."""
    q = int(taus.size)
    n_bins = int(idx_diff.shape[0])
    l_block = np.zeros((q * n_bins, q * n_bins), dtype=np.float64)
    for k in range(q):
        k_mat = _gp_kernel(idx_diff, bin_s, float(taus[k]))
        l_k = np.linalg.cholesky(k_mat)
        s0 = k * n_bins
        s1 = s0 + n_bins
        l_block[s0:s1, s0:s1] = l_k
    return l_block


def _e_step(
    y_mat: np.ndarray,
    d_vec: np.ndarray,
    c_mat: np.ndarray,
    r_diag: np.ndarray,
    l_block: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Exact whitened Woodbury E-step for ``y_mat`` of shape ``(M, p, T)``.

    Returns ``(x_post, v_cov, total_log_lik)`` where ``x_post`` has shape
    ``(M, q, T)`` and ``v_cov`` has shape ``(q*T, q*T)``.
    """
    n_trials, n_neurons, n_bins = y_mat.shape
    n_lat = int(c_mat.shape[1])
    qt = n_lat * n_bins
    inv_r = 1.0 / r_diag
    log_det_r = float(np.sum(np.log(r_diag)))

    y_c = y_mat - d_vec[None, :, None]  # (M, p, T)
    # C^T R^-1 C: (q, q)
    cr_inv = c_mat.T * inv_r[None, :]  # (q, p)
    b_mat = cr_inv @ c_mat  # (q, q)

    # Form A = I_{qT} + L^T (B \otimes I_T) L cleanly without allocating B \otimes I_T.
    l_reshaped = l_block.reshape(n_lat, n_bins, qt)
    bl = np.einsum("kl,ltj->ktj", b_mat, l_reshaped).reshape(qt, qt)
    a_mat = l_block.T @ bl
    a_mat[np.diag_indices(qt)] += 1.0
    a_mat = 0.5 * (a_mat + a_mat.T)
    l_a = np.linalg.cholesky(a_mat)
    log_det_a = 2.0 * float(np.sum(np.log(np.diag(l_a))))

    # Solve W = L @ L_A^{-T} via triangular solve L_A @ Z = L^T -> W = Z^T.
    z_mat = solve_triangular(l_a, l_block.T, lower=True)
    w_mat = z_mat.T  # (qT, qT)
    v_cov = w_mat @ w_mat.T  # posterior Cov(x_m | y_m)

    # D_m = C^T R^-1 (y_m - d): (M, q, T) -> (qT, M)
    d_rhs = np.einsum("qp,mpt->mqt", cr_inv, y_c).reshape(n_trials, qt).T
    # u_m = L_A^{-1} L^T d_rhs = W^T d_rhs -> (qT, M)
    u_m = w_mat.T @ d_rhs
    x_post = (w_mat @ u_m).T.reshape(n_trials, n_lat, n_bins)

    # Cancellation-free non-negative quadratic form:
    # (y_c - C x_post)^T R^-1 (y_c - C x_post) + ||L^-1 x_post||^2
    resid = y_c - np.einsum("pk,mkt->mpt", c_mat, x_post)
    quad_r = float(np.sum((resid * resid) * inv_r[None, :, None]))
    x_flat = x_post.reshape(n_trials, qt).T
    quad_x = float(np.sum(np.square(solve_triangular(l_block, x_flat, lower=True))))
    quad_total = quad_r + quad_x
    const_term = float(n_neurons * n_bins) * _LOG_2PI + float(n_bins) * log_det_r + log_det_a
    log_lik = -0.5 * (float(n_trials) * const_term + quad_total)
    return x_post, v_cov, float(log_lik)


def _optimize_timescale(
    p_k: np.ndarray,
    idx_diff: np.ndarray,
    bin_s: float,
    n_trials: int,
    tau_init: float,
    u_lo: float,
    u_hi: float,
) -> float:
    """Minimize ``(M/2) log|K_k| + (1/2) tr(K_k^-1 P_k)`` over ``u = log(tau)``."""
    n_bins = idx_diff.shape[0]
    m_f = float(n_trials)
    diag_idx = np.diag_indices(n_bins)

    def obj_and_grad(u_arr: np.ndarray) -> tuple[float, np.ndarray]:
        u = float(u_arr[0])
        tau = math.exp(u)
        scaled = idx_diff * (bin_s / tau)
        ratio = scaled * scaled
        exp_term = (1.0 - _GP_EPS) * np.exp(-0.5 * ratio)
        k_mat = exp_term.copy()
        k_mat[diag_idx] += _GP_EPS
        c_fac = cho_factor(k_mat, lower=True)
        log_det = 2.0 * float(np.sum(np.log(np.diag(c_fac[0]))))
        k_inv_p = cho_solve(c_fac, p_k)
        f_val = 0.5 * (m_f * log_det + float(np.trace(k_inv_p)))

        # dK/du = exp_term * (dt / tau)^2
        dk_du = exp_term * ratio
        k_inv = cho_solve(c_fac, np.eye(n_bins, dtype=np.float64))
        k_inv_p_kinv = k_inv_p @ k_inv
        grad_mat = m_f * k_inv - k_inv_p_kinv
        g_val = 0.5 * float(np.sum(grad_mat * dk_du))
        return f_val, np.array([g_val], dtype=np.float64)

    u0 = float(np.clip(math.log(tau_init), u_lo, u_hi))
    f_init, _ = obj_and_grad(np.array([u0], dtype=np.float64))
    res = minimize(
        obj_and_grad,
        x0=np.array([u0], dtype=np.float64),
        method="L-BFGS-B",
        jac=True,
        bounds=[(u_lo, u_hi)],
    )
    u_opt = float(np.clip(res.x[0], u_lo, u_hi))
    f_opt, _ = obj_and_grad(np.array([u_opt], dtype=np.float64))
    if not math.isfinite(f_opt) or f_opt > f_init:
        return float(math.exp(u0))
    return float(math.exp(u_opt))


def _init_params(
    y_mat: np.ndarray,
    n_lat: int,
    bin_s: float,
    min_var_frac: float,
    init_tau_s: float | None,
    u_lo: float,
    u_hi: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """SVD initialization for ``(d, C, R, taus, r_floor)`` on scaled ``y_mat``."""
    n_trials, n_neurons, n_bins = y_mat.shape
    y_2d = np.transpose(y_mat, (0, 2, 1)).reshape(n_trials * n_bins, n_neurons)
    d_vec = np.mean(y_2d, axis=0)
    y_c = y_2d - d_vec[None, :]
    var_y = np.mean(y_c * y_c, axis=0)
    r_floor = np.maximum(min_var_frac * var_y, _MIN_DIAG_VAR)

    _, s, vt = np.linalg.svd(y_c, full_matrices=False)
    denom = math.sqrt(float(max(n_trials * n_bins - 1, 1)))
    c_mat = np.zeros((n_neurons, n_lat), dtype=np.float64)
    k_copy = min(n_lat, s.size)
    if k_copy > 0:
        c_mat[:, :k_copy] = (vt[:k_copy].T) * (s[:k_copy] / denom)

    # Residual private variances initialized at remaining variance above r_floor.
    shared_var = np.sum(c_mat * c_mat, axis=1)
    r_diag = np.maximum(var_y - shared_var, r_floor)

    if init_tau_s is not None:
        taus = np.full(n_lat, float(np.clip(init_tau_s, math.exp(u_lo), math.exp(u_hi))), dtype=np.float64)
    elif n_lat == 1:
        taus = np.array([float(np.clip(4.0 * bin_s, math.exp(u_lo), math.exp(u_hi)))], dtype=np.float64)
    else:
        lo_init = min(math.exp(u_hi), max(math.exp(u_lo), 1.5 * bin_s))
        hi_init = min(math.exp(u_hi), max(lo_init, 0.5 * float(n_bins) * bin_s))
        taus = np.geomspace(lo_init, hi_init, num=n_lat, dtype=np.float64)
    return d_vec, c_mat, r_diag, taus, r_floor


def _fit_gpfa_em(
    y_mat: np.ndarray,
    idx_diff: np.ndarray,
    n_lat: int,
    bin_s: float,
    *,
    max_iter: int,
    tol: float,
    min_var_frac: float,
    u_lo: float,
    u_hi: float,
    init_tau_s: float | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, bool, int, list[float]]:
    """Run exact Woodbury EM on scaled ``y_mat`` of shape ``(M, p, T)``."""
    n_trials, n_neurons, n_bins = y_mat.shape
    mt = float(n_trials * n_bins)
    d_vec, c_mat, r_diag, taus, r_floor = _init_params(
        y_mat, n_lat, bin_s, min_var_frac, init_tau_s, u_lo, u_hi
    )

    y_sum = np.sum(y_mat, axis=(0, 2))  # (p,)
    ll_history: list[float] = []
    converged = False
    n_iter = 0

    for it in range(1, max_iter + 1):
        n_iter = it
        l_block = _build_block_chol(idx_diff, bin_s, taus)
        x_post, v_cov, ll = _e_step(y_mat, d_vec, c_mat, r_diag, l_block)
        ll_history.append(ll)

        if it >= 2:
            prev_ll = ll_history[-2]
            rel_delta = (ll - prev_ll) / max(abs(prev_ll), 1.0)
            if abs(rel_delta) < tol:
                converged = True
                break

        # E-step sufficient statistics.
        # Sum of same-time posterior covariance blocks sum_t V[:, t, :, t] (q, q).
        v_4d = v_cov.reshape(n_lat, n_bins, n_lat, n_bins)
        v_time_sum = np.einsum("ktlt->kl", v_4d)
        x_sum = np.sum(x_post, axis=(0, 2))  # (q,)
        e_xx = np.einsum("mkt,mlt->kl", x_post, x_post) + float(n_trials) * v_time_sum
        e_yx = np.einsum("mpt,mqt->pq", y_mat, x_post)

        # Joint closed-form M-step for [C, d].
        lhs = np.empty((n_lat + 1, n_lat + 1), dtype=np.float64)
        lhs[:n_lat, :n_lat] = e_xx
        lhs[:n_lat, n_lat] = x_sum
        lhs[n_lat, :n_lat] = x_sum
        lhs[n_lat, n_lat] = mt
        rhs = np.empty((n_lat + 1, n_neurons), dtype=np.float64)
        rhs[:n_lat, :] = e_yx.T
        rhs[n_lat, :] = y_sum
        sol = np.linalg.solve(lhs, rhs)
        c_new = sol[:n_lat, :].T
        d_new = sol[n_lat, :]

        # Cancellation-free non-negative private variance M-step with Heywood floor.
        resid = y_mat - d_new[None, :, None] - np.einsum("pk,mkt->mpt", c_new, x_post)
        r_new = (
            np.sum(resid * resid, axis=(0, 2))
            + float(n_trials) * np.einsum("pk,kl,pl->p", c_new, v_time_sum, c_new)
        ) / mt
        r_new = np.maximum(r_new, r_floor)

        # Timescale M-step per latent dimension via exact analytical L-BFGS-B.
        taus_new = np.empty(n_lat, dtype=np.float64)
        for k in range(n_lat):
            x_k = x_post[:, k, :]  # (M, T)
            p_k = x_k.T @ x_k + float(n_trials) * v_4d[k, :, k, :]
            taus_new[k] = _optimize_timescale(
                p_k, idx_diff, bin_s, n_trials, float(taus[k]), u_lo, u_hi
            )

        d_vec, c_mat, r_diag, taus = d_new, c_new, r_new, taus_new

    # Final E-step at the returned parameters so posteriors and LL match exactly.
    l_block = _build_block_chol(idx_diff, bin_s, taus)
    x_post, _, ll_final = _e_step(y_mat, d_vec, c_mat, r_diag, l_block)
    if not ll_history or abs(ll_final - ll_history[-1]) > 0.0:
        ll_history.append(ll_final)
    return d_vec, c_mat, r_diag, taus, x_post, ll_final, converged, n_iter, ll_history


def _canonicalize_outputs(
    c_mat: np.ndarray,
    x_post: np.ndarray,
    taus: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Sort raw dimensions by descending ``||C[:, k]||^2`` and SVD-orthonormalize."""
    # Sort raw latent coordinates so timescales_s aligns with raw_latents/loadings.
    col_norm_sq = np.sum(c_mat * c_mat, axis=0)
    order = np.argsort(-col_norm_sq, kind="mergesort")
    c_sorted = c_mat[:, order]
    x_raw = x_post[:, order, :]
    taus_sorted = taus[order]

    # Deterministic column signs on raw loadings (largest-abs entry positive).
    for k in range(c_sorted.shape[1]):
        idx = int(np.argmax(np.abs(c_sorted[:, k])))
        if c_sorted[idx, k] < 0.0:
            c_sorted[:, k] = -c_sorted[:, k]
            x_raw[:, k, :] = -x_raw[:, k, :]

    # SVD orthonormalization: C = U @ diag(S) @ Vt -> x_orth = diag(S) @ Vt @ x_raw.
    u_orth, s_vals, vt = np.linalg.svd(c_sorted, full_matrices=False)
    for k in range(u_orth.shape[1]):
        idx = int(np.argmax(np.abs(u_orth[:, k])))
        if u_orth[idx, k] < 0.0:
            u_orth[:, k] = -u_orth[:, k]
            vt[k, :] = -vt[k, :]
    svt = s_vals[:, None] * vt
    x_orth = np.einsum("kl,mlt->mkt", svt, x_raw)
    shared_var = s_vals * s_vals
    return c_sorted, x_raw, taus_sorted, u_orth, x_orth, shared_var


def _compute_gpfa(
    spike_counts: Any,
    *,
    bin_s: float,
    n_components: int | Sequence[int],
    sqrt_transform: bool,
    n_folds: int,
    max_iter: int,
    tol: float,
    min_var_frac: float,
    max_tau_s: float,
    init_tau_s: float | None,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: Any,
) -> dict[str, Any]:
    func_name = "gpfa"
    if not isinstance(sqrt_transform, bool):
        raise ValueError(
            f"{func_name}: sqrt_transform must be a Python bool; got {type(sqrt_transform).__name__}."
        )
    bin_s_f = _check_positive_float(bin_s, "bin_s", func_name)
    tol_f = _check_positive_float(tol, "tol", func_name)
    min_vf = _check_positive_float(min_var_frac, "min_var_frac", func_name)
    if min_vf >= 1.0:
        raise ValueError(f"{func_name}: min_var_frac must be in (0, 1); got {min_vf}.")
    max_tau_f = _check_positive_float(max_tau_s, "max_tau_s", func_name)
    if max_tau_f < 0.5 * bin_s_f:
        raise ValueError(
            f"{func_name}: max_tau_s ({max_tau_f}) must be >= 0.5 * bin_s ({0.5 * bin_s_f})."
        )
    init_tau_f: float | None = None
    if init_tau_s is not None:
        init_tau_f = _check_positive_float(init_tau_s, "init_tau_s", func_name)
        if init_tau_f < 0.5 * bin_s_f or init_tau_f > max_tau_f:
            raise ValueError(
                f"{func_name}: init_tau_s ({init_tau_f}) must lie in "
                f"[0.5 * bin_s ({0.5 * bin_s_f}), max_tau_s ({max_tau_f})]."
            )
    max_it = _check_nonbool_int(max_iter, "max_iter", 1, func_name)
    n_f = _check_nonbool_int(n_folds, "n_folds", 0, func_name)
    if n_f == 1:
        raise ValueError(f"{func_name}: n_folds must be 0 (no CV) or >= 2; got 1.")

    counts, was_2d = _validate_spike_counts(
        spike_counts, sqrt_transform=sqrt_transform, func_name=func_name
    )
    n_trials, n_neurons, n_bins = counts.shape
    candidates, multi_cand = _parse_n_components(n_components, n_f, func_name)
    if n_f >= 2 and n_trials < n_f:
        raise ValueError(
            f"{func_name}: n_folds ({n_f}) exceeds n_trials ({n_trials})."
        )

    y_all = np.sqrt(counts) if sqrt_transform else counts.copy()
    y_flat = np.transpose(y_all, (0, 2, 1)).reshape(n_trials * n_bins, n_neurons)
    const_mask = np.asarray(is_constant(y_flat, axis=0), dtype=bool)
    active_mask = ~const_mask
    n_active = int(np.sum(active_mask))

    u_lo = math.log(0.5 * bin_s_f)
    u_hi = math.log(max_tau_f)

    params: dict[str, Any] = {
        "bin_s": bin_s_f,
        "n_components_requested": candidates[0] if not multi_cand else list(candidates),
        "sqrt_transform": sqrt_transform,
        "n_folds": n_f,
        "max_iter": max_it,
        "tol": tol_f,
        "min_var_frac": min_vf,
        "max_tau_s": max_tau_f,
        "init_tau_s": init_tau_f,
        "was_2d": was_2d,
        "scheme": "trial_kfold_cv" if n_f >= 2 else "none",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "active_neurons": n_active,
        "inactive_neurons": int(n_neurons - n_active),
        "heywood_floored_count": 0,
        "scale_factor": 1.0,
        "reason": None,
        "ll_history": [],
    }

    if n_active == 0:
        diagnostics["reason"] = "all_neurons_constant"
        q_out = 0
        return {
            "n_components": q_out,
            "latents": np.empty((n_trials, q_out, n_bins), dtype=np.float64),
            "raw_latents": np.empty((n_trials, q_out, n_bins), dtype=np.float64),
            "loadings": np.empty((n_neurons, q_out), dtype=np.float64),
            "orthonormal_basis": np.empty((n_neurons, q_out), dtype=np.float64),
            "private_variances": np.zeros(n_neurons, dtype=np.float64),
            "mean": np.mean(y_flat, axis=0),
            "timescales_s": np.empty(q_out, dtype=np.float64),
            "shared_eigenvalues": np.empty(q_out, dtype=np.float64),
            "log_likelihood": 0.0,
            "cv_log_likelihood_by_dim": None,
            "cv_log_likelihood_sem_by_dim": None,
            "active_mask": active_mask,
            "converged": True,
            "n_iter": 0,
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": params,
            "diagnostics": diagnostics,
        }

    # Check every candidate fits within n_active.
    if max(candidates) > n_active:
        raise ValueError(
            f"{func_name}: requested n_components={max(candidates)} exceeds "
            f"active (non-constant) neuron count ({n_active})."
        )

    y_act = y_all[:, active_mask, :]
    d_offset = np.mean(y_act, axis=(0, 2))
    y_centered = y_act - d_offset[None, :, None]
    scale = float(np.max(np.abs(y_centered)))
    y_scaled = y_centered / scale
    ll_jacobian = -float(n_trials * n_bins * n_active) * math.log(scale)
    diagnostics["scale_factor"] = scale

    idx_diff = _idx_diff_matrix(n_bins)

    # Optional trial-level K-fold CV (strictly held-out trials; zero mean/scale leakage).
    cv_by_dim: dict[int, float] | None = None
    cv_sem_by_dim: dict[int, float] | None = None
    selected_q = candidates[0]
    if n_f >= 2:
        perm = gen.permutation(n_trials)
        folds = np.array_split(perm, n_f)
        # Drop neurons that are exactly constant in any training fold so no held-out
        # spike hits an unscaled 1e-12 variance floor and all folds share one subset.
        keep_cv = np.ones(n_active, dtype=bool)
        for val_idx in folds:
            train_mask = np.ones(n_trials, dtype=bool)
            train_mask[val_idx] = False
            y_tr_tmp = y_act[train_mask]
            y_tr_flat = np.transpose(y_tr_tmp, (0, 2, 1)).reshape(
                y_tr_tmp.shape[0] * n_bins, n_active
            )
            keep_cv &= ~np.asarray(is_constant(y_tr_flat, axis=0), dtype=bool)
        n_cv_neurons = int(np.sum(keep_cv))
        diagnostics["cv_active_neurons"] = n_cv_neurons
        diagnostics["cv_neurons_dropped_in_fold"] = int(n_active - n_cv_neurons)
        if n_cv_neurons < max(candidates):
            raise ValueError(
                f"{func_name}: only {n_cv_neurons} neuron(s) remain non-constant across "
                f"all {n_f} CV training folds; need >= max(n_components)={max(candidates)}."
            )
        y_cv_base = y_act[:, keep_cv, :]
        cv_by_dim = {}
        cv_sem_by_dim = {}
        best_ll = float("-inf")
        for q_cand in candidates:
            fold_totals: list[float] = []
            fold_means: list[float] = []
            for val_idx in folds:
                train_mask = np.ones(n_trials, dtype=bool)
                train_mask[val_idx] = False
                y_tr_raw = y_cv_base[train_mask]
                y_va_raw = y_cv_base[val_idx]
                d_tr_offset = np.mean(y_tr_raw, axis=(0, 2))
                y_tr_c = y_tr_raw - d_tr_offset[None, :, None]
                scale_tr = float(np.max(np.abs(y_tr_c)))
                y_tr = y_tr_c / scale_tr
                y_va = (y_va_raw - d_tr_offset[None, :, None]) / scale_tr
                d_tr, c_tr, r_tr, tau_tr, _, _, _, _, _ = _fit_gpfa_em(
                    y_tr,
                    idx_diff,
                    q_cand,
                    bin_s_f,
                    max_iter=max_it,
                    tol=tol_f,
                    min_var_frac=min_vf,
                    u_lo=u_lo,
                    u_hi=u_hi,
                    init_tau_s=init_tau_f,
                )
                l_tr = _build_block_chol(idx_diff, bin_s_f, tau_tr)
                _, _, ll_va_scaled = _e_step(y_va, d_tr, c_tr, r_tr, l_tr)
                ll_va = ll_va_scaled - float(val_idx.size * n_bins * n_cv_neurons) * math.log(
                    scale_tr
                )
                fold_totals.append(float(ll_va))
                fold_means.append(float(ll_va) / float(val_idx.size))
            total_cv = float(sum(fold_totals))
            cv_by_dim[int(q_cand)] = total_cv
            cv_sem_by_dim[int(q_cand)] = (
                float(np.std(fold_means, ddof=1) / math.sqrt(float(n_f)))
                if n_f >= 2
                else 0.0
            )
            if total_cv > best_ll:
                best_ll = total_cv
                selected_q = int(q_cand)

    # Final full-data EM fit at selected_q.
    d_sc, c_sc, r_sc, taus, x_post, ll_sc, converged, n_iter, ll_hist = _fit_gpfa_em(
        y_scaled,
        idx_diff,
        selected_q,
        bin_s_f,
        max_iter=max_it,
        tol=tol_f,
        min_var_frac=min_vf,
        u_lo=u_lo,
        u_hi=u_hi,
        init_tau_s=init_tau_f,
    )
    y_act_flat = np.transpose(y_scaled, (0, 2, 1)).reshape(n_trials * n_bins, n_active)
    var_act_sc = np.var(y_act_flat, axis=0)
    r_floor_sc = np.maximum(min_vf * var_act_sc, _MIN_DIAG_VAR)
    diagnostics["heywood_floored_count"] = int(np.sum(r_sc <= r_floor_sc * (1.0 + 1e-12)))
    diagnostics["ll_history"] = [float(v + ll_jacobian) for v in ll_hist]

    c_sorted, x_raw, taus_sorted, u_orth, x_orth_sc, shared_var_sc = _canonicalize_outputs(
        c_sc, x_post, taus
    )

    # Map active parameters back to full (n_neurons,) layout and original input scale.
    full_mean = np.mean(y_flat, axis=0)
    full_mean[active_mask] = d_offset + d_sc * scale
    full_loadings = np.zeros((n_neurons, selected_q), dtype=np.float64)
    full_loadings[active_mask, :] = c_sorted * scale
    full_basis = np.zeros((n_neurons, selected_q), dtype=np.float64)
    full_basis[active_mask, :] = u_orth
    full_private = np.zeros(n_neurons, dtype=np.float64)
    full_private[active_mask] = r_sc * (scale * scale)

    return {
        "n_components": int(selected_q),
        "latents": x_orth_sc * scale,
        "raw_latents": x_raw,
        "loadings": full_loadings,
        "orthonormal_basis": full_basis,
        "private_variances": full_private,
        "mean": full_mean,
        "timescales_s": taus_sorted,
        "shared_eigenvalues": shared_var_sc * (scale * scale),
        "log_likelihood": float(ll_sc + ll_jacobian),
        "cv_log_likelihood_by_dim": cv_by_dim,
        "cv_log_likelihood_sem_by_dim": cv_sem_by_dim,
        "active_mask": active_mask,
        "converged": bool(converged),
        "n_iter": int(n_iter),
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": diagnostics,
    }
