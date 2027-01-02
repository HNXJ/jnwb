"""1-D Kernel Current Source Density (kCSD; Potworowski et al., 2012).

Estimates current source density along linear (uniform or non-uniform) laminar
electrode arrays via regularized kernel ridge regression using cylindrical
Gaussian source basis functions and exact analytical leave-one-electrode-out
cross-validation.
"""

from __future__ import annotations

import math
import warnings
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._pop_coupling import _parse_float_param
from .._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from .._spread import r_squared
from .._units import _OMITTED, _check_signal_class

_GAUSS_NODES, _GAUSS_WEIGHTS = np.polynomial.legendre.leggauss(32)
_DEFAULT_LAMBDA_GRID = np.geomspace(1e-8, 1.0, 41)
_POS_CHUNK_SIZE = 32
_SMALL_LAMBDA_WARN_FLOOR = 1e-14
_ASINH_SWITCH_RATIO = 0.5


def _parse_int_min(val: Any, label: str, min_value: int, func_name: str) -> int:
    if isinstance(val, (bool, np.bool_)) or not isinstance(val, (int, np.integer)):
        raise ValueError(f"{func_name}: {label} must be an integer; got {val!r}.")
    iv = int(val)
    if iv < min_value:
        raise ValueError(f"{func_name}: {label} must be >= {min_value}; got {iv}.")
    return iv


def _validate_real_1d(arr_in: Any, label: str, func_name: str, *, min_len: int = 1) -> np.ndarray:
    if (
        isinstance(arr_in, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(arr_in)
        or _is_dataframe_like(arr_in)
    ):
        raise ValueError(f"{func_name}: {label} must be a 1-D real numeric array.")
    if _contains_bool_element(arr_in):
        raise ValueError(f"{func_name}: {label} must be real numeric, not boolean.")
    try:
        raw = np.asarray(arr_in)
    except Exception as exc:
        raise ValueError(f"{func_name}: {label} must be a real numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: {label} must be real numeric; got dtype {raw.dtype}.")
    try:
        out = np.asarray(raw, dtype=np.float64)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{func_name}: {label} could not be converted to float64.") from exc
    if out.ndim != 1 or out.size < min_len:
        raise ValueError(
            f"{func_name}: {label} must be 1-D with length >= {min_len}; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: {label} must be finite.")
    return out


def _validate_potentials(potentials: Any, func_name: str) -> Tuple[np.ndarray, bool]:
    if (
        isinstance(potentials, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(potentials)
        or _is_dataframe_like(potentials)
    ):
        raise ValueError(
            f"{func_name}: potentials must be a 1-D or 2-D real numeric array; "
            f"got {type(potentials).__name__}."
        )
    if _contains_bool_element(potentials):
        raise ValueError(f"{func_name}: potentials must be real numeric, not boolean.")
    try:
        raw = np.asarray(potentials)
    except Exception as exc:
        raise ValueError(f"{func_name}: potentials must be a real numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: potentials must be real numeric; got dtype {raw.dtype}.")
    try:
        arr = np.asarray(raw, dtype=np.float64)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{func_name}: potentials could not be converted to float64.") from exc
    if arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: potentials must be 1-D (n_channels,) or 2-D (n_channels, n_times); "
            f"got shape {arr.shape}."
        )
    is_2d = arr.ndim == 2
    arr_2d = arr if is_2d else arr[:, np.newaxis]
    if arr_2d.shape[0] < 3 or arr_2d.shape[1] < 1:
        raise ValueError(
            f"{func_name}: potentials requires n_channels >= 3 and n_times >= 1; "
            f"got shape {arr.shape}."
        )
    return arr_2d, is_2d


def _validate_bad_mask(
    bad_channel_mask: Any,
    n_channels: int,
    func_name: str,
) -> np.ndarray:
    if bad_channel_mask is None:
        return np.zeros(n_channels, dtype=bool)
    if (
        isinstance(bad_channel_mask, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(bad_channel_mask)
        or _is_dataframe_like(bad_channel_mask)
    ):
        raise ValueError(f"{func_name}: bad_channel_mask must be a 1-D boolean array.")
    try:
        mask = np.asarray(bad_channel_mask)
    except Exception as exc:
        raise ValueError(f"{func_name}: bad_channel_mask must be a 1-D boolean array.") from exc
    if mask.dtype != np.bool_ or mask.ndim != 1 or mask.shape[0] != n_channels:
        raise ValueError(
            f"{func_name}: bad_channel_mask must be 1-D bool of length {n_channels}; "
            f"got dtype={mask.dtype}, shape={mask.shape}."
        )
    return mask.copy()


def _validate_reg_params(
    reg_lambda: Any,
    lambda_grid: Any,
    func_name: str,
) -> Tuple[Optional[float], Optional[np.ndarray]]:
    if reg_lambda is not None and lambda_grid is not None:
        raise ValueError(f"{func_name}: pass either reg_lambda or lambda_grid, not both.")
    if reg_lambda is not None:
        lam_f = _parse_float_param(reg_lambda, "reg_lambda", allow_zero=False, func_name=func_name)
        return lam_f, None
    if lambda_grid is None:
        return None, _DEFAULT_LAMBDA_GRID.copy()
    grid = _validate_real_1d(lambda_grid, "lambda_grid", func_name, min_len=1)
    if np.any(grid <= 0.0):
        raise ValueError(f"{func_name}: all lambda_grid values must be strictly > 0.")
    return None, grid


def _validate_kcsd_inputs(
    potentials: Any,
    positions_um: Any,
    conductivity_s_per_m: Any,
    source_radius_um: Any,
    basis_width_um: Any,
    n_basis: Any,
    eval_positions_um: Any,
    reg_lambda: Any,
    lambda_grid: Any,
    bad_channel_mask: Any,
    func_name: str,
) -> Dict[str, Any]:
    pot_2d, is_2d = _validate_potentials(potentials, func_name)
    n_channels, n_times = pot_2d.shape
    bad_mask = _validate_bad_mask(bad_channel_mask, n_channels, func_name)
    good_mask = ~bad_mask
    n_good = int(np.sum(good_mask))
    if n_good < 3:
        raise ValueError(
            f"{func_name}: at least 3 unmasked good channels are required; got {n_good}."
        )

    pos_um = _validate_real_1d(positions_um, "positions_um", func_name, min_len=n_channels)
    if pos_um.shape[0] != n_channels:
        raise ValueError(
            f"{func_name}: positions_um length ({pos_um.shape[0]}) must match "
            f"n_channels ({n_channels})."
        )
    pot_good = pot_2d[good_mask]
    if not np.all(np.isfinite(pot_good)):
        raise ValueError(f"{func_name}: potentials contain non-finite values on good channels.")

    good_pos_um = pos_um[good_mask]
    sorted_pos = np.sort(good_pos_um)
    diffs = np.diff(sorted_pos)
    if np.any(diffs <= 0.0):
        raise ValueError(f"{func_name}: positions_um on good channels must be strictly distinct.")

    eval_is_default = eval_positions_um is None
    if eval_is_default:
        eval_um = pos_um.copy()
    else:
        eval_um = _validate_real_1d(eval_positions_um, "eval_positions_um", func_name, min_len=1)

    sigma = _parse_float_param(
        conductivity_s_per_m, "conductivity_s_per_m", allow_zero=False, func_name=func_name
    )
    radius_um = _parse_float_param(
        source_radius_um, "source_radius_um", allow_zero=False, func_name=func_name
    )
    if basis_width_um is None:
        width_um = 2.0 * float(np.median(diffs))
    else:
        width_um = _parse_float_param(
            basis_width_um, "basis_width_um", allow_zero=False, func_name=func_name
        )
    n_basis_i = _parse_int_min(n_basis, "n_basis", 10, func_name)
    reg_lam, grid = _validate_reg_params(reg_lambda, lambda_grid, func_name)

    return {
        "pot_good": pot_good,
        "is_2d": is_2d,
        "n_channels": int(n_channels),
        "n_good": n_good,
        "n_times": int(n_times),
        "bad_mask": bad_mask,
        "good_mask": good_mask,
        "good_pos_um": good_pos_um,
        "eval_um": eval_um,
        "eval_is_default": eval_is_default,
        "sigma": sigma,
        "radius_um": radius_um,
        "width_um": width_um,
        "n_basis": n_basis_i,
        "reg_lambda": reg_lam,
        "lambda_grid": grid,
    }


def _integrate_segment_green(
    z_m: np.ndarray,
    s_m: np.ndarray,
    a_m: np.ndarray,
    b_m: np.ndarray,
    h_m: float,
    r_m: float,
) -> np.ndarray:
    """32-point Gauss-Legendre integral of unit-conductivity Green kernel * Gaussian on [a, b]."""
    half = 0.5 * (b_m - a_m)
    mid = 0.5 * (b_m + a_m)
    z_prime = mid[:, :, np.newaxis] + half[:, :, np.newaxis] * _GAUSS_NODES[np.newaxis, np.newaxis, :]
    dz = z_m[:, np.newaxis, np.newaxis] - z_prime
    t = np.abs(dz) / r_m
    green_unit = r_m / (np.sqrt(t * t + 1.0) + t)
    ds = (z_prime - s_m[np.newaxis, :, np.newaxis]) / h_m
    gauss = np.exp(-0.5 * ds * ds)
    integral = np.tensordot(green_unit * gauss, _GAUSS_WEIGHTS, axes=([2], [0]))
    return half * integral


def _integrate_segment_asinh(
    z_m: np.ndarray,
    s_m: np.ndarray,
    a_m: np.ndarray,
    b_m: np.ndarray,
    h_m: float,
    r_m: float,
) -> np.ndarray:
    """32-point Gauss-Legendre integral via z' - z = R * sinh(u) (branch-point-free for R << h)."""
    u_a = np.arcsinh((a_m - z_m[:, np.newaxis]) / r_m)
    u_b = np.arcsinh((b_m - z_m[:, np.newaxis]) / r_m)
    half = 0.5 * (u_b - u_a)
    mid = 0.5 * (u_b + u_a)
    u = mid[:, :, np.newaxis] + half[:, :, np.newaxis] * _GAUSS_NODES[np.newaxis, np.newaxis, :]
    dz = r_m * np.sinh(u)
    # Exact identity: (R / (cosh(u) + |sinh(u)|)) * (R * cosh(u)) = 0.5 * R^2 * (1 + exp(-2|u|))
    jacobian_green = 0.5 * (r_m * r_m) * (1.0 + np.exp(-2.0 * np.abs(u)))
    ds = (z_m[:, np.newaxis, np.newaxis] + dz - s_m[np.newaxis, :, np.newaxis]) / h_m
    gauss = np.exp(-0.5 * ds * ds)
    integral = np.tensordot(jacobian_green * gauss, _GAUSS_WEIGHTS, axes=([2], [0]))
    return half * integral


def _build_forward_potential_matrix(
    z_m: np.ndarray,
    s_m: np.ndarray,
    h_m: float,
    r_m: float,
    sigma: float,
) -> np.ndarray:
    """Compute forward potential matrix B (n_pos, n_basis) for 1-D cylindrical Gaussian bases.

    Splits [s_j - 8h, s_j + 8h] at z_i whenever z_i lies inside the interval to
    eliminate the |z - z'| cusp, and switches to u = arcsinh((z' - z) / R) when
    R / h < 0.5 so nearby complex branch points z ± iR never degrade accuracy.
    """
    n_pos = z_m.size
    n_basis = s_m.size
    out = np.empty((n_pos, n_basis), dtype=np.float64)
    a_full = s_m - 8.0 * h_m
    b_full = s_m + 8.0 * h_m
    prefactor = 0.5 / sigma
    seg_fn = _integrate_segment_asinh if (r_m / h_m) < _ASINH_SWITCH_RATIO else _integrate_segment_green

    for start in range(0, n_pos, _POS_CHUNK_SIZE):
        stop = min(start + _POS_CHUNK_SIZE, n_pos)
        zc = z_m[start:stop]
        a_bc = np.broadcast_to(a_full[np.newaxis, :], (zc.size, n_basis))
        b_bc = np.broadcast_to(b_full[np.newaxis, :], (zc.size, n_basis))
        z_bc = np.broadcast_to(zc[:, np.newaxis], (zc.size, n_basis))
        split = np.clip(z_bc, a_bc, b_bc)
        left = seg_fn(zc, s_m, a_bc, split, h_m, r_m)
        right = seg_fn(zc, s_m, split, b_bc, h_m, r_m)
        out[start:stop] = prefactor * (left + right)
    return out


def _loo_errors_for_lambda(
    eig_q: np.ndarray,
    d_norm: np.ndarray,
    proj_y: np.ndarray,
    lam: float,
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Exact analytical leave-one-electrode-out residuals and inverse filter weights."""
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        inv_d = 1.0 / (d_norm + lam)
        if not np.all(np.isfinite(inv_d)):
            return None, None
        alpha_unit = eig_q @ (inv_d[:, np.newaxis] * proj_y)
        diag_inv = (eig_q * eig_q) @ inv_d
        if not (np.all(np.isfinite(diag_inv)) and np.all(diag_inv > 0.0)):
            return None, None
        e_loo = alpha_unit / diag_inv[:, np.newaxis]
    if not (np.all(np.isfinite(e_loo)) and np.all(np.isfinite(alpha_unit))):
        return None, None
    return e_loo, alpha_unit


def _log_mean_sq_energy(
    arr_unit: np.ndarray,
    col_scales: np.ndarray,
) -> float:
    """Compute log(mean((arr_unit * col_scales)^2)) safely across arbitrary column scales."""
    pos_cols = col_scales > 0.0
    if not np.any(pos_cols):
        return float("-inf")
    col_ms = np.mean(arr_unit[:, pos_cols] * arr_unit[:, pos_cols], axis=0)
    nz = col_ms > 0.0
    if not np.any(nz):
        return float("-inf")
    log_terms = np.log(col_ms[nz]) + 2.0 * np.log(col_scales[pos_cols][nz])
    m = float(np.max(log_terms))
    sum_shifted = float(np.sum(np.exp(log_terms - m)))
    return m + math.log(sum_shifted) - math.log(float(col_scales.size))


def _exp_from_log(val: float) -> float:
    if math.isnan(val):
        return float("nan")
    if val == float("-inf"):
        return 0.0
    with np.errstate(over="ignore", under="ignore"):
        return float(np.exp(val))


def _compute_basis_grid(
    good_pos_um: np.ndarray,
    width_um: float,
    n_basis_i: int,
    func_name: str,
) -> np.ndarray:
    """Build uniform 1-D basis centers spanning good_pos_um +/- 3h (eval-independent)."""
    z_min_m = float(np.min(good_pos_um)) * 1e-6
    z_max_m = float(np.max(good_pos_um)) * 1e-6
    h_m = width_um * 1e-6
    start = z_min_m - 3.0 * h_m
    stop = z_max_m + 3.0 * h_m
    if not (math.isfinite(start) and math.isfinite(stop) and math.isfinite(stop - start)):
        raise ValueError(
            f"{func_name}: electrode span plus 3*basis_width_um overflows float64."
        )
    s_m = np.linspace(start, stop, n_basis_i)
    ds_m = (stop - start) / float(n_basis_i - 1)
    if ds_m > 2.0 * h_m:
        warnings.warn(
            f"{func_name}: basis spacing ({ds_m * 1e6:.1f} um) exceeds 2 * basis_width_um "
            f"({2.0 * width_um:.1f} um); increase n_basis or basis_width_um to avoid aliasing.",
            RuntimeWarning,
            stacklevel=3,
        )
    return s_m


def _compute_cv_r2(
    e_loo: np.ndarray,
    pot_good: np.ndarray,
    col_scales: np.ndarray,
) -> float:
    """Compute grand-mean-pooled analytical LOO-CV R^2 safely across column scales."""
    pos_cols = col_scales > 0.0
    if not np.any(pos_cols):
        return float("nan")
    max_scale = float(np.max(col_scales))
    with np.errstate(over="ignore", under="ignore"):
        rel_scales = col_scales / max_scale
        e_rel = e_loo * rel_scales[np.newaxis, :]
        p_rel = pot_good / max_scale
        grand_mean = float(np.mean(p_rel))
        ss_res = float(np.sum(e_rel * e_rel))
        centered = p_rel - grand_mean
        ss_tot = float(np.sum(centered * centered))
    if ss_tot == 0.0 or not (math.isfinite(ss_res) and math.isfinite(ss_tot)):
        return float("nan")
    return float(r_squared(ss_res, ss_tot))


@dataclass
class KernelCSDResult(DictAccessMixin):
    r"""Result of :func:`kernel_csd` (1-D kCSD; Potworowski et al., 2012).

    Supports both attribute access (``res.csd``) and dictionary-style access
    (``res["csd"]``).

    Attributes:
        csd: Estimated current source density of shape ``(n_eval,)`` (1-D input)
            or ``(n_eval, n_times)`` (2-D input). With potentials in Volts,
            positions in micrometers, and ``conductivity_s_per_m`` in S/m, units
            are :math:`\mathrm{A}/\mathrm{m}^3` (negative = inward current sink,
            positive = return source).
        reconstructed_potentials: Forward-reconstructed potential at
            ``eval_positions_um``, matching ``csd`` shape and input units.
        eval_positions_um: 1-D array of evaluation depths in micrometers, shape
            ``(n_eval,)``.
        good_positions_um: 1-D array of unmasked electrode depths in micrometers,
            shape ``(n_good_channels,)``.
        bad_channel_mask: 1-D boolean mask of excluded input contacts, shape
            ``(n_channels,)``.
        selected_lambda: Selected dimensionless regularization parameter
            (relative to the largest Gram-matrix eigenvalue ``lambda_max(K)``).
            Because ``lambda_max(K)`` grows as ``~ source_radius_um^2``, a fixed
            ``reg_lambda`` is not invariant to ``source_radius_um`` or probe span.
        lambda_grid: Evaluated regularization grid under LOO-CV, or ``None``
            when ``reg_lambda`` was fixed.
        cv_errors: Leave-one-electrode-out mean squared potential error across
            ``lambda_grid`` (in squared input units; ``NaN`` for numerically
            overflowing candidates), or ``None`` when ``reg_lambda`` was fixed.
        cv_r2: Analytical leave-one-electrode-out :math:`R^2` at
            ``selected_lambda``, pooled across ``(n_good_channels, n_times)``
            against the grand mean (``NaN`` if ``is_degenerate=True`` or
            globally constant good potentials).
        basis_width_um: Gaussian source basis SD ``h`` in micrometers.
        source_radius_um: Cylindrical source radius ``R`` in micrometers.
        conductivity_s_per_m: Extracellular conductivity in S/m.
        n_channels: Total number of input electrode rows.
        n_good_channels: Number of unmasked electrodes used to fit the kernel.
        n_eval: Number of evaluation depths.
        n_times: Number of time samples (``1`` for 1-D input).
        is_degenerate: ``True`` when all good-channel potentials are identically
            zero.
        params: Recorded call parameters (plain JSON-serializable builtins).
    """

    csd: np.ndarray
    reconstructed_potentials: np.ndarray
    eval_positions_um: np.ndarray
    good_positions_um: np.ndarray
    bad_channel_mask: np.ndarray
    selected_lambda: float
    lambda_grid: Optional[np.ndarray]
    cv_errors: Optional[np.ndarray]
    cv_r2: float
    basis_width_um: float
    source_radius_um: float
    conductivity_s_per_m: float
    n_channels: int
    n_good_channels: int
    n_eval: int
    n_times: int
    is_degenerate: bool
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "csd": self.csd.tolist(),
            "reconstructed_potentials": self.reconstructed_potentials.tolist(),
            "eval_positions_um": self.eval_positions_um.tolist(),
            "good_positions_um": self.good_positions_um.tolist(),
            "bad_channel_mask": self.bad_channel_mask.tolist(),
            "selected_lambda": float(self.selected_lambda),
            "lambda_grid": None if self.lambda_grid is None else self.lambda_grid.tolist(),
            "cv_errors": None if self.cv_errors is None else self.cv_errors.tolist(),
            "cv_r2": float(self.cv_r2),
            "basis_width_um": float(self.basis_width_um),
            "source_radius_um": float(self.source_radius_um),
            "conductivity_s_per_m": float(self.conductivity_s_per_m),
            "n_channels": int(self.n_channels),
            "n_good_channels": int(self.n_good_channels),
            "n_eval": int(self.n_eval),
            "n_times": int(self.n_times),
            "is_degenerate": bool(self.is_degenerate),
            "params": deepcopy(self.params),
        }


def kernel_csd(
    potentials: Any,
    positions_um: Any,
    *,
    conductivity_s_per_m: float,
    source_radius_um: float = 500.0,
    basis_width_um: Optional[float] = None,
    n_basis: int = 300,
    eval_positions_um: Optional[Any] = None,
    reg_lambda: Optional[float] = None,
    lambda_grid: Optional[Any] = None,
    bad_channel_mask: Optional[Any] = None,
    signal_class: Any = _OMITTED,
) -> KernelCSDResult:
    r"""Estimate 1-D Kernel Current Source Density (Potworowski et al., 2012).

    Reconstructs smooth current source density along uniform or non-uniform
    linear electrode arrays (including masked bad contacts and probe edges)
    assuming a homogeneous, isotropic, infinite volume conductor with
    cylindrical Gaussian source basis functions of width ``h = basis_width_um``
    and radius ``R = source_radius_um``:

    .. math::

        b_j(z) = \frac{1}{2\sigma} \int_{s_j - 8h}^{s_j + 8h}
            \frac{R^2}{\sqrt{(z - z')^2 + R^2} + \lvert z - z' \rvert}
            \exp\!\left(-\frac{(z' - s_j)^2}{2 h^2}\right) dz'

    Regularization solves :math:`(K + \lambda \lambda_{\max}(K) I) \alpha = V`
    with dimensionless ``lambda``. Because ``lambda_max(K)`` grows as
    ``~ source_radius_um^2``, fixed ``reg_lambda`` is not invariant to
    ``source_radius_um`` or probe span. When ``reg_lambda`` is omitted,
    ``lambda`` is selected over ``lambda_grid`` (default 41 log-spaced points in
    ``[1e-8, 1]``) by exact analytical leave-one-electrode-out cross-validation.
    For 2-D inputs, columns are normalized independently so mixed-scale columns
    never underflow, while ``cv_r2`` pools against the grand mean. Evaluating at
    ``eval_positions_um`` outside ``[min(good_positions_um), max(good_positions_um)]``
    performs prior-dominated extrapolation (the basis domain spans only
    ``good_positions_um +/- 3h``, so fitted CSD at good contacts is invariant
    to ``eval_positions_um``). At finite ``source_radius_um``, a constant DC
    potential offset yields nonzero edge CSD; baseline-subtract ERPs beforehand.

    **Sign convention:** Negative values indicate inward current sinks; positive
    values indicate return current sources (matching
    :func:`current_source_density_1d`).

    Args:
        potentials: Real-valued extracellular potential array of shape
            ``(n_channels,)`` or ``(n_channels, n_times)`` with at least 3
            unmasked good channels.
        positions_um: 1-D electrode depths in micrometers, shape
            ``(n_channels,)``. Good-channel depths must be strictly distinct.
        conductivity_s_per_m: Required positive extracellular conductivity in
            S/m.
        source_radius_um: Cylindrical source radius ``R`` in micrometers
            (default ``500.0``).
        basis_width_um: Gaussian basis SD ``h`` in micrometers (default ``None``,
            set to twice the median sorted good-channel spacing).
        n_basis: Number of evenly spaced basis functions spanning
            ``good_positions_um`` plus ``3 * h`` margin on each side
            (default ``300``).
        eval_positions_um: Optional 1-D evaluation depths in micrometers
            (default ``None``, evaluates at all input ``positions_um`` including
            masked bad contacts).
        reg_lambda: Optional fixed positive dimensionless ridge parameter
            relative to ``lambda_max(K)``. Mutually exclusive with
            ``lambda_grid``.
        lambda_grid: Optional 1-D positive dimensionless ridge grid for LOO-CV
            selection. Mutually exclusive with ``reg_lambda``.
        bad_channel_mask: Optional 1-D boolean mask of excluded bad contacts
            (non-finite values are allowed inside masked rows only).
        signal_class: Signal-class identifier (e.g. ``'lfp'``, ``'ieeg'``,
            ``'eeg'``, ``'meg'``, ``'generic'``).

    Returns:
        :class:`KernelCSDResult` containing ``csd``,
        ``reconstructed_potentials``, LOO-CV diagnostics, and physical metadata.

    Raises:
        ValueError: On non-numeric/boolean/complex/masked/invalid-shape inputs,
            non-finite values on good channels, duplicate good-channel depths,
            fewer than 3 good channels, invalid physical/regularization scalars,
            passing both ``reg_lambda`` and ``lambda_grid``, or when all
            candidate ridge values yield non-finite LOO-CV residuals.

    References:
        Potworowski, J., Jakuczun, W., Łęski, S., & Wójcik, D. (2012). Kernel
        current source density method. *Neural Computation*, 24(2), 541-575.
        doi:10.1162/NECO_a_00236
    """
    func_name = "kernel_csd"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_kcsd_inputs(
        potentials,
        positions_um,
        conductivity_s_per_m,
        source_radius_um,
        basis_width_um,
        n_basis,
        eval_positions_um,
        reg_lambda,
        lambda_grid,
        bad_channel_mask,
        func_name,
    )

    pot_good = cfg["pot_good"]
    good_pos_um = cfg["good_pos_um"]
    eval_um = cfg["eval_um"]
    sigma = cfg["sigma"]
    h_m = cfg["width_um"] * 1e-6
    r_m = cfg["radius_um"] * 1e-6
    n_basis_i = cfg["n_basis"]
    reg_lam = cfg["reg_lambda"]
    grid = cfg["lambda_grid"]
    n_eval = int(eval_um.size)
    n_times = cfg["n_times"]
    is_2d = cfg["is_2d"]

    params: Dict[str, Any] = {
        "conductivity_s_per_m": float(sigma),
        "source_radius_um": float(cfg["radius_um"]),
        "basis_width_um": float(cfg["width_um"]),
        "n_basis": int(n_basis_i),
        "reg_lambda_requested": None if reg_lam is None else float(reg_lam),
        "n_lambda_grid": 0 if grid is None else int(grid.size),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }

    col_scales = np.max(np.abs(pot_good), axis=0)
    if float(np.max(col_scales)) == 0.0:
        zeros = np.zeros((n_eval, n_times) if is_2d else (n_eval,), dtype=np.float64)
        sel_lam = float(reg_lam if reg_lam is not None else grid[0])
        cv_err = None if reg_lam is not None else np.zeros(grid.size, dtype=np.float64)
        return KernelCSDResult(
            csd=zeros,
            reconstructed_potentials=zeros.copy(),
            eval_positions_um=eval_um.copy(),
            good_positions_um=good_pos_um.copy(),
            bad_channel_mask=cfg["bad_mask"],
            selected_lambda=sel_lam,
            lambda_grid=None if grid is None else grid.copy(),
            cv_errors=cv_err,
            cv_r2=float("nan"),
            basis_width_um=float(cfg["width_um"]),
            source_radius_um=float(cfg["radius_um"]),
            conductivity_s_per_m=float(sigma),
            n_channels=cfg["n_channels"],
            n_good_channels=cfg["n_good"],
            n_eval=n_eval,
            n_times=n_times,
            is_degenerate=True,
            params=params,
        )

    s_m = _compute_basis_grid(good_pos_um, cfg["width_um"], n_basis_i, func_name)
    z_good_m = good_pos_um * 1e-6
    x_eval_m = eval_um * 1e-6

    # Build forward matrices at unit conductivity so extreme sigma never underflows/overflows K.
    b_good = _build_forward_potential_matrix(z_good_m, s_m, h_m, r_m, 1.0)
    if cfg["eval_is_default"]:
        b_eval = np.empty((n_eval, n_basis_i), dtype=np.float64)
        good_mask = cfg["good_mask"]
        b_eval[good_mask] = b_good
        if np.any(cfg["bad_mask"]):
            b_eval[cfg["bad_mask"]] = _build_forward_potential_matrix(
                x_eval_m[cfg["bad_mask"]], s_m, h_m, r_m, 1.0
            )
    else:
        b_eval = _build_forward_potential_matrix(x_eval_m, s_m, h_m, r_m, 1.0)

    ds_eval = (x_eval_m[:, np.newaxis] - s_m[np.newaxis, :]) / h_m
    b_tilde_eval = np.exp(-0.5 * ds_eval * ds_eval)

    inv_m = 1.0 / float(n_basis_i)
    k_mat = (b_good @ b_good.T) * inv_m
    k_mat = 0.5 * k_mat + 0.5 * k_mat.T
    k_tilde = (b_tilde_eval @ b_good.T) * inv_m
    k_eval = (b_eval @ b_good.T) * inv_m

    eigvals, eig_q = np.linalg.eigh(k_mat)
    eigvals = np.maximum(0.0, eigvals)
    k_scale = float(eigvals[-1])
    if not (k_scale > 0.0 and math.isfinite(k_scale)):
        raise ValueError(
            f"{func_name}: degenerate forward kernel matrix (max eigenvalue={k_scale!r}); "
            "check source_radius_um and basis_width_um."
        )
    d_norm = eigvals / k_scale

    safe_scales = np.where(col_scales > 0.0, col_scales, 1.0)
    pot_unit = np.where(col_scales[np.newaxis, :] > 0.0, pot_good / safe_scales[np.newaxis, :], 0.0)
    proj_y = eig_q.T @ pot_unit

    if reg_lam is not None:
        sel_lam = float(reg_lam)
        cv_errors: Optional[np.ndarray] = None
        e_loo_best, alpha_unit = _loo_errors_for_lambda(eig_q, d_norm, proj_y, sel_lam)
        if e_loo_best is None or alpha_unit is None:
            raise ValueError(
                f"{func_name}: reg_lambda={reg_lam!r} produced non-finite LOO-CV residuals; "
                "increase reg_lambda."
            )
    else:
        assert grid is not None
        log_mse = np.full(grid.size, np.nan, dtype=np.float64)
        best_idx = -1
        best_log_mse = float("inf")
        e_loo_best = None
        alpha_unit = None
        for i, lam in enumerate(grid):
            e_loo_i, alpha_i = _loo_errors_for_lambda(eig_q, d_norm, proj_y, float(lam))
            if e_loo_i is None or alpha_i is None:
                continue
            lm = _log_mean_sq_energy(e_loo_i, col_scales)
            log_mse[i] = lm
            if math.isnan(lm):
                continue
            if lm < best_log_mse:
                best_log_mse = lm
                best_idx = i
                e_loo_best = e_loo_i
                alpha_unit = alpha_i
        if best_idx < 0 or e_loo_best is None or alpha_unit is None:
            raise ValueError(
                f"{func_name}: all lambda_grid candidates produced non-finite LOO-CV residuals; "
                "increase lambda_grid values."
            )
        sel_lam = float(grid[best_idx])
        cv_errors = np.array([_exp_from_log(v) for v in log_mse], dtype=np.float64)

    if sel_lam <= _SMALL_LAMBDA_WARN_FLOOR:
        warnings.warn(
            f"{func_name}: selected_lambda={sel_lam:.3e} is near float64 roundoff; "
            "nullspace noise in eigh(K) may be amplified.",
            RuntimeWarning,
            stacklevel=2,
        )

    cv_r2_val = _compute_cv_r2(e_loo_best, pot_good, col_scales)

    csd_unit = (k_tilde / k_scale) @ alpha_unit
    recon_unit = (k_eval / k_scale) @ alpha_unit
    with np.errstate(over="ignore", under="ignore"):
        csd_out = (csd_unit * col_scales[np.newaxis, :]) * sigma
        recon_out = recon_unit * col_scales[np.newaxis, :]
    if not is_2d:
        csd_out = csd_out[:, 0]
        recon_out = recon_out[:, 0]

    return KernelCSDResult(
        csd=csd_out,
        reconstructed_potentials=recon_out,
        eval_positions_um=eval_um.copy(),
        good_positions_um=good_pos_um.copy(),
        bad_channel_mask=cfg["bad_mask"],
        selected_lambda=sel_lam,
        lambda_grid=None if grid is None else grid.copy(),
        cv_errors=cv_errors,
        cv_r2=cv_r2_val,
        basis_width_um=float(cfg["width_um"]),
        source_radius_um=float(cfg["radius_um"]),
        conductivity_s_per_m=float(sigma),
        n_channels=cfg["n_channels"],
        n_good_channels=cfg["n_good"],
        n_eval=n_eval,
        n_times=n_times,
        is_degenerate=False,
        params=params,
    )
