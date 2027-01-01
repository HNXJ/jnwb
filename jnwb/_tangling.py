"""Private computational helpers for :func:`jnwb.trajectory.trajectory_tangling`."""

from __future__ import annotations

import math
from typing import Any, Dict, Tuple

import numpy as np
from scipy.spatial.distance import cdist

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant

_VALID_DERIVATIVES = ("central", "forward")
_VALID_SCOPES = ("pooled", "within_condition")
_EPS = float(np.finfo(np.float64).eps)
_ZERO_RTOL = 128.0 * _EPS
_CHUNK_ROWS = 512


def _validate_tangling_inputs(
    trajectories: Any,
    dt_s: Any,
    eps_fraction: Any,
    derivative: Any,
    scope: Any,
    n_components: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`trajectory_tangling`."""
    if (
        isinstance(trajectories, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(trajectories)
        or _is_dataframe_like(trajectories)
    ):
        raise ValueError(
            f"{func_name}: trajectories must be a 2-D or 3-D real numeric array; "
            f"got {type(trajectories).__name__}."
        )
    if _contains_bool_element(trajectories):
        raise ValueError(f"{func_name}: trajectories must be real numeric, not boolean.")
    try:
        arr = np.asarray(trajectories)
    except Exception as exc:
        raise ValueError(f"{func_name}: trajectories must be a regular numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: trajectories must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: trajectories must be 2-D (n_times, n_features) or "
            f"3-D (n_conditions, n_times, n_features); got shape {arr.shape}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: trajectories contains non-finite values.")

    was_2d = out.ndim == 2
    traj_3d = out[None, :, :] if was_2d else out
    n_conds, n_times, n_feat = int(traj_3d.shape[0]), int(traj_3d.shape[1]), int(traj_3d.shape[2])
    if n_conds < 1 or n_times < 3 or n_feat < 1:
        raise ValueError(
            f"{func_name}: requires n_conditions >= 1, n_times >= 3, and n_features >= 1; "
            f"got shape {out.shape}."
        )

    if isinstance(dt_s, (bool, np.bool_)) or not isinstance(dt_s, (int, float, np.integer, np.floating)):
        raise ValueError(f"{func_name}: dt_s must be a positive finite float; got {dt_s!r}.")
    try:
        dt_val = float(dt_s)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: dt_s must be positive and finite; got {dt_s!r}.") from exc
    if not math.isfinite(dt_val) or dt_val <= 0.0:
        raise ValueError(f"{func_name}: dt_s must be positive and finite; got {dt_s!r}.")

    if isinstance(eps_fraction, (bool, np.bool_)) or not isinstance(
        eps_fraction, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: eps_fraction must be a positive finite float; got {eps_fraction!r}.")
    try:
        eps_val = float(eps_fraction)
    except OverflowError as exc:
        raise ValueError(
            f"{func_name}: eps_fraction must be positive and finite; got {eps_fraction!r}."
        ) from exc
    if not math.isfinite(eps_val) or eps_val <= 0.0:
        raise ValueError(f"{func_name}: eps_fraction must be positive and finite; got {eps_fraction!r}.")

    if not isinstance(derivative, str) or derivative.lower() not in _VALID_DERIVATIVES:
        raise ValueError(
            f"{func_name}: derivative must be one of {_VALID_DERIVATIVES}; got {derivative!r}."
        )
    deriv_mode = derivative.lower()

    if not isinstance(scope, str) or scope.lower() not in _VALID_SCOPES:
        raise ValueError(f"{func_name}: scope must be one of {_VALID_SCOPES}; got {scope!r}.")
    scope_mode = scope.lower()

    max_pca = min(n_conds * n_times - 1, n_feat)
    if n_components is None:
        n_comp: int | None = None
    elif isinstance(n_components, (bool, np.bool_)) or not isinstance(n_components, (int, np.integer)):
        raise ValueError(
            f"{func_name}: n_components must be None or an integer in [1, {max_pca}]; got {n_components!r}."
        )
    else:
        n_comp = int(n_components)
        if n_comp < 1 or n_comp > max_pca:
            raise ValueError(
                f"{func_name}: n_components must be in [1, {max_pca}]; got {n_comp}."
            )

    return {
        "traj_3d": traj_3d,
        "was_2d": was_2d,
        "n_conditions": n_conds,
        "n_times_in": n_times,
        "n_features": n_feat,
        "dt_s": dt_val,
        "eps_fraction": eps_val,
        "derivative": deriv_mode,
        "scope": scope_mode,
        "n_components": n_comp,
    }


def _center_and_scale_3d(traj_3d: np.ndarray) -> Tuple[np.ndarray, float, float]:
    """Per-feature overflow-safe centering and global scale normalization.

    Returns ``(x_unit_3d, scale_outer, scale_inner)`` so constant offsets (e.g. ``1e15``)
    on inactive features never crush precision on active features.
    """
    n_conds, n_times, n_feat = traj_3d.shape
    flat = traj_3d.reshape(-1, n_feat)
    col_mag = np.max(np.abs(flat), axis=0)
    nz = col_mag > 0.0
    if not np.any(nz):
        return np.zeros_like(traj_3d), 0.0, 0.0

    x_col = np.zeros_like(flat)
    x_col[:, nz] = flat[:, nz] / col_mag[None, nz]
    const_cols = is_constant(x_col, axis=0)
    mu = np.mean(x_col, axis=0)
    x_col = x_col - mu[None, :]
    if np.any(const_cols):
        x_col[:, const_cols] = 0.0
    post_max = np.max(np.abs(x_col), axis=0)
    tiny = post_max <= _ZERO_RTOL
    if np.any(tiny):
        x_col[:, tiny] = 0.0

    surv = np.max(np.abs(x_col), axis=0) > 0.0
    if not np.any(surv):
        return np.zeros_like(traj_3d), 0.0, 0.0

    scale_outer = float(np.max(col_mag[surv]))
    rel_col = col_mag[surv] / scale_outer
    x_scaled = np.zeros_like(flat)
    x_scaled[:, surv] = x_col[:, surv] * rel_col[None, :]

    scale_inner = float(np.max(np.abs(x_scaled)))
    if not math.isfinite(scale_inner) or scale_inner <= 0.0:
        return np.zeros_like(traj_3d), 0.0, 0.0
    return (x_scaled / scale_inner).reshape(n_conds, n_times, n_feat), scale_outer, scale_inner


def _differentiate_unit(x_3d: np.ndarray, derivative: str) -> Tuple[np.ndarray, np.ndarray]:
    """Return ``(states_3d, vel_per_step_3d)`` for ``central`` or ``forward`` finite differences."""
    if derivative == "central":
        vel = np.gradient(x_3d, 1.0, axis=1)
        return x_3d, vel
    # forward difference: dx[t] = x[t+1] - x[t] paired with x[t]
    return x_3d[:, :-1, :], x_3d[:, 1:, :] - x_3d[:, :-1, :]


def _tangling_block(
    states_2d: np.ndarray,
    vel_2d: np.ndarray,
    eps_u: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Chunked exact ``max_{j} ||v_i - v_j||^2 / (||x_i - x_j||^2 + eps_u)`` over ``(M, P)``."""
    m = int(states_2d.shape[0])
    q_max = np.empty(m, dtype=np.float64)
    arg_idx = np.empty(m, dtype=np.int64)

    for lo in range(0, m, _CHUNK_ROWS):
        hi = min(m, lo + _CHUNK_ROWS)
        dx_sq = cdist(states_2d[lo:hi], states_2d, metric="sqeuclidean")
        dv_sq = cdist(vel_2d[lo:hi], vel_2d, metric="sqeuclidean")
        rows_local = np.arange(hi - lo)
        dv_sq[rows_local, lo + rows_local] = 0.0
        ratio = dv_sq / (dx_sq + eps_u)
        idx_blk = np.argmax(ratio, axis=1)
        q_max[lo:hi] = ratio[rows_local, idx_blk]
        arg_idx[lo:hi] = idx_blk

    return q_max, arg_idx


def _safe_scale_positive(val_u: float, log10_factor: float) -> float:
    if val_u <= 0.0:
        return 0.0
    log10_total = math.log10(val_u) + log10_factor
    if log10_total > 308.2547155599167:
        return float("inf")
    if log10_total < -323.6:
        return 0.0
    if abs(log10_factor) <= 300.0 and abs(log10_total) <= 300.0:
        return float(val_u * (10.0 ** log10_factor))
    return float(10.0 ** log10_total)


def _safe_percentile(arr: np.ndarray, q: float) -> float:
    """Linear-interpolation percentile that handles ``+inf`` without ``inf - inf = NaN``."""
    vals = np.sort(np.asarray(arr, dtype=np.float64).ravel())
    n = int(vals.size)
    if n == 0:
        return float("nan")
    pos = (q / 100.0) * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    frac = pos - lo
    v_lo = float(vals[lo])
    v_hi = float(vals[hi])
    if lo == hi or frac == 0.0 or v_lo == v_hi:
        return v_lo
    if math.isinf(v_hi):
        return v_hi
    return float(v_lo + frac * (v_hi - v_lo))


def _compute_tangling(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Compute Russo et al. (2018) neural trajectory tangling ``Q(c, t)``."""
    traj_3d = cfg["traj_3d"]
    was_2d = cfg["was_2d"]
    n_conds = cfg["n_conditions"]
    n_times_in = cfg["n_times_in"]
    n_feat = cfg["n_features"]
    dt_s = cfg["dt_s"]
    eps_fraction = cfg["eps_fraction"]
    deriv_mode = cfg["derivative"]
    scope_mode = cfg["scope"]
    n_comp = cfg["n_components"]

    t_out = n_times_in if deriv_mode == "central" else (n_times_in - 1)
    out_shape = (t_out,) if was_2d else (n_conds, t_out)

    x_u_3d, s_outer, s_inner = _center_and_scale_3d(traj_3d)
    if s_outer <= 0.0 or s_inner <= 0.0:
        return {
            "tangling": np.full(out_shape, np.nan, dtype=np.float64),
            "argmax_condition": np.full(out_shape, -1, dtype=np.int64),
            "argmax_time": np.full(out_shape, -1, dtype=np.int64),
            "median_tangling": float("nan"),
            "p90_tangling": float("nan"),
            "max_tangling": float("nan"),
            "eps_value": 0.0,
            "n_times": t_out,
            "n_components_used": n_feat if n_comp is None else n_comp,
            "is_degenerate": True,
        }

    # Optional PCA dimensionality reduction on centered trajectories before differentiation
    if n_comp is not None:
        flat_u = x_u_3d.reshape(-1, n_feat)
        _, _, vt = np.linalg.svd(flat_u, full_matrices=False)
        x_work = (flat_u @ vt[:n_comp].T).reshape(n_conds, n_times_in, n_comp)
        n_used = n_comp
    else:
        x_work = x_u_3d
        n_used = n_feat

    states_3d, vel_3d = _differentiate_unit(x_work, deriv_mode)
    # Re-center evaluated (C, T_out) states and guard against post-slice constant columns
    # (e.g., derivative="forward" dropping the only non-constant final bin of a 0.3 trace).
    states_flat = states_3d.reshape(-1, n_used)
    vel_flat = vel_3d.reshape(-1, n_used)
    const_state_cols = np.asarray(is_constant(states_flat, axis=0), dtype=bool)
    mean_state = np.mean(states_flat, axis=0, keepdims=True)
    states_centered = states_flat - mean_state
    state_col_mag = np.max(np.abs(states_flat), axis=0)
    tiny_state_cols = np.max(np.abs(states_centered), axis=0) <= _ZERO_RTOL * np.maximum(1.0, state_col_mag)
    dead_state_cols = const_state_cols | tiny_state_cols
    if np.any(dead_state_cols):
        states_centered = states_centered.copy()
        states_centered[:, dead_state_cols] = 0.0
    mean_sq_norm = float(np.mean(np.sum(states_centered ** 2, axis=1)))
    if np.all(dead_state_cols) or not math.isfinite(mean_sq_norm) or mean_sq_norm <= _ZERO_RTOL ** 2:
        return {
            "tangling": np.full(out_shape, np.nan, dtype=np.float64),
            "argmax_condition": np.full(out_shape, -1, dtype=np.int64),
            "argmax_time": np.full(out_shape, -1, dtype=np.int64),
            "median_tangling": float("nan"),
            "p90_tangling": float("nan"),
            "max_tangling": float("nan"),
            "eps_value": 0.0,
            "n_times": t_out,
            "n_components_used": n_used,
            "is_degenerate": True,
        }

    eps_u = eps_fraction * mean_sq_norm
    log10_scale = math.log10(s_outer) + math.log10(s_inner)
    eps_phys = _safe_scale_positive(eps_u, 2.0 * log10_scale)

    if scope_mode == "pooled":
        q_flat, arg_flat = _tangling_block(states_flat, vel_flat, eps_u)
        q_3d = q_flat.reshape(n_conds, t_out)
        arg_c_3d = (arg_flat // t_out).reshape(n_conds, t_out)
        arg_t_3d = (arg_flat % t_out).reshape(n_conds, t_out)
    else:
        q_3d = np.empty((n_conds, t_out), dtype=np.float64)
        arg_c_3d = np.empty((n_conds, t_out), dtype=np.int64)
        arg_t_3d = np.empty((n_conds, t_out), dtype=np.int64)
        for c in range(n_conds):
            q_c, arg_c = _tangling_block(states_3d[c], vel_3d[c], eps_u)
            q_3d[c] = q_c
            arg_c_3d[c] = c
            arg_t_3d[c] = arg_c

    # Convert from per-step^2 to physical s^-2 safely (preserving exact zeros and avoiding
    # premature overflow/underflow when dt_s is extreme but q_3d / dt_s^2 is finite).
    if 1e-150 <= dt_s <= 1e150:
        inv_dt2 = 1.0 / (dt_s * dt_s)
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            q_phys_3d = np.where(q_3d == 0.0, 0.0, q_3d * inv_dt2)
    else:
        q_phys_3d = np.zeros_like(q_3d)
        pos = q_3d > 0.0
        if np.any(pos):
            log10_q = np.log10(q_3d[pos]) - 2.0 * math.log10(dt_s)
            out_pos = np.empty_like(log10_q)
            over = log10_q > 308.2547155599167
            under = log10_q < -323.6
            mid = ~(over | under)
            out_pos[over] = float("inf")
            out_pos[under] = 0.0
            out_pos[mid] = np.power(10.0, log10_q[mid])
            q_phys_3d[pos] = out_pos

    q_out = q_phys_3d[0] if was_2d else q_phys_3d
    arg_c_out = arg_c_3d[0] if was_2d else arg_c_3d
    arg_t_out = arg_t_3d[0] if was_2d else arg_t_3d

    return {
        "tangling": q_out,
        "argmax_condition": arg_c_out,
        "argmax_time": arg_t_out,
        "median_tangling": _safe_percentile(q_phys_3d, 50.0),
        "p90_tangling": _safe_percentile(q_phys_3d, 90.0),
        "max_tangling": float(np.max(q_phys_3d)),
        "eps_value": eps_phys,
        "n_times": t_out,
        "n_components_used": n_used,
        "is_degenerate": False,
    }
