"""Gaussian-Copula Mutual Information (GCMI) for continuous and discrete variables.

Implements rank-based Gaussian-copula mutual information, conditional mutual
information, discrete-class mutual information, and co-information / interaction
information with analytical Wishart digamma bias correction (Ince et al., 2017).

References:
    Ince, R. A. A., Giordano, B. L., Kayser, C., Rousselet, G. A., Gross, J.,
    & Schyns, P. G. (2017). A statistical framework for neuroimaging data
    analysis based on mutual information estimated via a Gaussian copula.
    *Human Brain Mapping*, 38(3), 1541-1573. doi:10.1002/hbm.23471

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.special import digamma, ndtri
from scipy.stats import rankdata

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ._cca import _check_nonbool_int

__all__ = [
    "GaussianCopulaMIResult",
    "gaussian_copula_mi",
]

_VALID_Y_TYPES = ("continuous", "discrete")
_VALID_SURROGATE_METHODS = ("row_shuffle", "circular_shift")
_RANK_REL_TOL = 1e-12
_TWO_LN2 = 2.0 * math.log(2.0)
_LOG_2PI_E = math.log(2.0 * math.pi * math.e)


@dataclass
class GaussianCopulaMIResult(DictAccessMixin):
    """Structured result of :func:`gaussian_copula_mi`.

    Attributes:
        mi_bits: Bias-corrected (when ``bias_correct=True``) mutual information
            ``I(X; Y)`` (or conditional ``I(X; Y | Z)`` when ``z`` is supplied)
            in bits. ``inf`` indicates near-deterministic monotonic dependence.
        mi_uncorrected_bits: Raw plug-in Gaussian-copula mutual information in
            bits before Wishart digamma bias subtraction.
        unconditional_mi_bits: Unconditional ``I(X; Y)`` in bits when ``z`` is
            supplied (using the same ``bias_correct`` setting), else ``None``.
        interaction_information_bits: Co-information / interaction information
            ``I(X; Y) - I(X; Y | Z)`` in bits when ``z`` is supplied (positive
            indicates redundancy, negative indicates synergy), else ``None``.
        p_value: One-sided (``greater``) Phipson-Smyth surrogate p-value when
            ``n_surrogates > 0``, else ``None`` (``NaN`` if degenerate).
        surrogate_mean: Mean surrogate MI in bits when ``n_surrogates > 0``,
            else ``None``.
        surrogate_std: Sample SD (``ddof=1``) of surrogate MI in bits when
            ``n_surrogates >= 2``, ``NaN`` when ``n_surrogates == 1`` or
            degenerate, else ``None``.
        z_score: ``(mi_bits - surrogate_mean) / surrogate_std`` when
            ``n_surrogates >= 2`` and ``surrogate_std > 0``, else ``None`` or
            ``NaN``.
        n_obs: Number of observations.
        n_features_x: Number of input columns in ``x`` (before rank reduction).
        n_features_y: Number of input columns in ``y`` (``1`` when
            ``y_type="discrete"``).
        n_features_z: Number of input columns in ``z`` (``0`` when omitted).
        n_classes: Number of unique discrete classes when ``y_type="discrete"``,
            else ``None``.
        y_type: ``"continuous"`` or ``"discrete"``.
        bias_corrected: Whether Wishart digamma bias correction was applied to
            ``mi_bits``.
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` if ``x`` or continuous ``y`` had no non-constant
            active columns.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_seed_entropy``
            and ``surrogate_scheme``.
        diagnostics: Active ranks, degenerate reason, dropped constant ``z``
            flag, and ``near_deterministic`` flag.
    """

    mi_bits: float
    mi_uncorrected_bits: float
    unconditional_mi_bits: float | None
    interaction_information_bits: float | None
    p_value: float | None
    surrogate_mean: float | None
    surrogate_std: float | None
    z_score: float | None
    n_obs: int
    n_features_x: int
    n_features_y: int
    n_features_z: int
    n_classes: int | None
    y_type: str
    bias_corrected: bool
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "mi_bits": float(self.mi_bits),
            "mi_uncorrected_bits": float(self.mi_uncorrected_bits),
            "unconditional_mi_bits": (
                None if self.unconditional_mi_bits is None else float(self.unconditional_mi_bits)
            ),
            "interaction_information_bits": (
                None
                if self.interaction_information_bits is None
                else float(self.interaction_information_bits)
            ),
            "p_value": None if self.p_value is None else float(self.p_value),
            "surrogate_mean": None if self.surrogate_mean is None else float(self.surrogate_mean),
            "surrogate_std": None if self.surrogate_std is None else float(self.surrogate_std),
            "z_score": None if self.z_score is None else float(self.z_score),
            "n_obs": int(self.n_obs),
            "n_features_x": int(self.n_features_x),
            "n_features_y": int(self.n_features_y),
            "n_features_z": int(self.n_features_z),
            "n_classes": None if self.n_classes is None else int(self.n_classes),
            "y_type": str(self.y_type),
            "bias_corrected": bool(self.bias_corrected),
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _validate_continuous_matrix(obj: Any, name: str, func_name: str) -> np.ndarray:
    """Validate 1-D or 2-D finite real numeric matrix, returning shape ``(N, d)``."""
    if (
        isinstance(obj, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(obj)
        or _is_dataframe_like(obj)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a 1-D or 2-D real numeric array; got {type(obj).__name__}."
        )
    if _contains_bool_element(obj):
        raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    arr = np.asarray(obj)
    if arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: {name} must be 1-D (n_obs,) or 2-D (n_obs, n_features); got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(
            f"{func_name}: {name} must be real numeric; got dtype {arr.dtype}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if out.ndim == 1:
        out = out[:, None]
    if out.shape[0] < 4 or out.shape[1] < 1:
        raise ValueError(
            f"{func_name}: {name} requires n_obs >= 4 and n_features >= 1; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: {name} contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    return out


def _is_valid_label_value(val: Any) -> bool:
    """Return True iff ``val`` is a finite, non-null, hashable scalar or tuple label."""
    if val is None or isinstance(val, (bytes, np.bytes_, bytearray, memoryview)):
        return False
    if type(val).__name__ == "NAType":
        return False
    if isinstance(val, (float, np.floating)):
        return math.isfinite(float(val))
    if isinstance(val, (complex, np.complexfloating)):
        return math.isfinite(val.real) and math.isfinite(val.imag)
    if isinstance(val, (bool, np.bool_, int, np.integer, str)):
        return True
    if isinstance(val, tuple):
        return all(_is_valid_label_value(el) for el in val)
    return getattr(type(val), "__hash__", None) is not None


def _label_key(val: Any) -> tuple[str, Any]:
    """Canonical hash key distinguishing bool from int while matching int and float."""
    if isinstance(val, (bool, np.bool_)):
        return ("bool", bool(val))
    if isinstance(val, (int, np.integer)):
        return ("num", int(val))
    if isinstance(val, (float, np.floating)):
        return ("num", float(val))
    if isinstance(val, tuple):
        return ("tuple", tuple(_label_key(el) for el in val))
    return (type(val).__name__, val)


def _validate_discrete_labels(
    obj: Any,
    name: str,
    n_obs: int,
    func_name: str,
    *,
    require_two_classes: bool,
) -> tuple[np.ndarray, int]:
    """Validate 1-D length-``n_obs`` finite hashable labels and return integer codes."""
    if (
        isinstance(obj, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(obj)
        or _is_dataframe_like(obj)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a 1-D sequence of hashable labels; got {type(obj).__name__}."
        )
    arr = np.asarray(obj, dtype=object)
    if arr.ndim != 1 or arr.shape[0] != n_obs:
        raise ValueError(
            f"{func_name}: {name} must be 1-D of length {n_obs}; got shape {arr.shape}."
        )
    codes = np.empty(n_obs, dtype=np.int64)
    mapping: dict[tuple[str, Any], int] = {}
    for i, raw_val in enumerate(arr.tolist()):
        if not _is_valid_label_value(raw_val):
            raise ValueError(
                f"{func_name}: {name}[{i}] must be a finite non-null hashable label; "
                f"got {raw_val!r}."
            )
        key = _label_key(raw_val)
        if key not in mapping:
            mapping[key] = len(mapping)
        codes[i] = mapping[key]
    n_classes = len(mapping)
    if require_two_classes and n_classes < 2:
        raise ValueError(
            f"{func_name}: {name} must contain at least 2 distinct classes; got {n_classes}."
        )
    return codes, n_classes


def _copnorm_and_reduce(mat: np.ndarray) -> np.ndarray:
    """Rank-transform non-constant columns to standard normal and reduce collinearity."""
    n_obs = mat.shape[0]
    const_mask = np.asarray(is_constant(mat, axis=0), dtype=bool)
    active = mat[:, ~const_mask]
    if active.shape[1] == 0:
        return np.empty((n_obs, 0), dtype=np.float64)
    out = np.empty_like(active, dtype=np.float64)
    denom = float(n_obs)
    for j in range(active.shape[1]):
        ranks = rankdata(active[:, j], method="average")
        u = (ranks - 0.5) / denom
        c = ndtri(u)
        out[:, j] = c - float(np.mean(c))
    # Scale-safe thin SVD to drop exact collinear duplicate columns.
    u_s, s, _ = np.linalg.svd(out, full_matrices=False)
    if s.size == 0 or float(s[0]) <= 0.0:
        return np.empty((n_obs, 0), dtype=np.float64)
    keep = s > _RANK_REL_TOL * float(s[0])
    if not np.any(keep):
        return np.empty((n_obs, 0), dtype=np.float64)
    return u_s[:, keep] * s[keep]


def _entropy_bias_bits(n_eff: int, d: int) -> float:
    """Analytical Wishart digamma entropy bias ``b(n_eff, d)`` in bits (Ince et al., 2017)."""
    if d == 0:
        return 0.0
    dig_sum = sum(float(digamma(0.5 * float(n_eff - i))) for i in range(1, d + 1))
    return (float(d) * math.log(2.0 / float(n_eff - 1)) + dig_sum) / _TWO_LN2


def _gaussian_entropy_bits(
    mat: np.ndarray,
    *,
    bias_correct: bool,
    dof_offset: int = 0,
) -> tuple[float, float, bool]:
    """Return ``(h_unbiased_or_raw, h_raw, singular)`` in bits for centered ``mat``."""
    n_obs, d = mat.shape
    if d == 0:
        return 0.0, 0.0, False
    n_eff = n_obs - dof_offset
    scaled = mat / math.sqrt(float(n_eff - 1))
    s = np.linalg.svd(scaled, compute_uv=False)
    if s.size < d or float(s[0]) <= 0.0 or float(s[d - 1]) <= _RANK_REL_TOL * float(s[0]):
        return float("-inf"), float("-inf"), True
    log_det = 2.0 * float(np.sum(np.log(s[:d])))
    h_raw = (float(d) * _LOG_2PI_E + log_det) / _TWO_LN2
    if bias_correct:
        h_corr = h_raw - _entropy_bias_bits(n_eff, d)
        return float(h_corr), float(h_raw), False
    return float(h_raw), float(h_raw), False


def _mi_continuous_pair(
    x_r: np.ndarray,
    y_r: np.ndarray,
    *,
    bias_correct: bool,
    dof_offset: int = 0,
) -> tuple[float, float, bool]:
    """Compute ``I(X; Y) = H(X) + H(Y) - H(X, Y)`` in bits."""
    hx, hx_raw, sx = _gaussian_entropy_bits(x_r, bias_correct=bias_correct, dof_offset=dof_offset)
    hy, hy_raw, sy = _gaussian_entropy_bits(y_r, bias_correct=bias_correct, dof_offset=dof_offset)
    if sx or sy:
        return 0.0, 0.0, True
    xy = np.concatenate([x_r, y_r], axis=1)
    hxy, hxy_raw, sxy = _gaussian_entropy_bits(xy, bias_correct=bias_correct, dof_offset=dof_offset)
    if sxy:
        return float("inf"), float("inf"), True
    return float(hx + hy - hxy), float(hx_raw + hy_raw - hxy_raw), False


def _reduce_centered(
    mat: np.ndarray,
    *,
    ref_scale: float | None = None,
) -> np.ndarray:
    """Center columns and drop exact/near-collinear or round-off-constant directions."""
    if mat.shape[1] == 0:
        return np.empty((mat.shape[0], 0), dtype=np.float64)
    const_mask = np.asarray(is_constant(mat, axis=0), dtype=bool)
    active = mat[:, ~const_mask]
    if active.shape[1] == 0:
        return np.empty((mat.shape[0], 0), dtype=np.float64)
    mc = active - np.mean(active, axis=0, keepdims=True)
    u_s, s, _ = np.linalg.svd(mc, full_matrices=False)
    if s.size == 0 or float(s[0]) <= 0.0:
        return np.empty((mc.shape[0], 0), dtype=np.float64)
    s0_ref = float(s[0]) if ref_scale is None else max(float(s[0]), ref_scale)
    keep = s > _RANK_REL_TOL * s0_ref
    if not np.any(keep):
        return np.empty((mc.shape[0], 0), dtype=np.float64)
    return u_s[:, keep] * s[keep]


def _residualize_against_z(
    mat: np.ndarray,
    u_z: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Residualize ``mat`` on orthonormal ``u_z`` using pre-residualization scale.

    Returns ``(mat_proj, x_hat_proj, e_proj)`` restricted to the residual
    directions whose singular values exceed ``_RANK_REL_TOL * s0_before``.
    """
    n_obs = mat.shape[0]
    s0 = float(np.linalg.svd(mat, compute_uv=False)[0])
    if s0 <= 0.0:
        empty = np.empty((n_obs, 0), dtype=np.float64)
        return empty, empty, empty
    res = mat - u_z @ (u_z.T @ mat)
    _, s_e, vt_e = np.linalg.svd(res, full_matrices=False)
    keep = s_e > _RANK_REL_TOL * s0
    if not np.any(keep):
        empty = np.empty((n_obs, 0), dtype=np.float64)
        return empty, empty, empty
    v_keep = vt_e[keep].T
    mat_proj = mat @ v_keep
    x_hat_proj = u_z @ (u_z.T @ mat_proj)
    e_proj = mat_proj - x_hat_proj
    return mat_proj, x_hat_proj, e_proj


def _cmi_continuous(
    x_r: np.ndarray,
    y_r: np.ndarray,
    z_r: np.ndarray,
    *,
    bias_correct: bool,
) -> tuple[float, float, bool]:
    """Compute ``I(X; Y | Z)`` via residualization on ``Z`` (exact DOF ``N - r_z``)."""
    u_z, _, _ = np.linalg.svd(z_r, full_matrices=False)
    _, _, e_x = _residualize_against_z(x_r, u_z)
    _, _, e_y = _residualize_against_z(y_r, u_z)
    if e_x.shape[1] == 0 or e_y.shape[1] == 0:
        return 0.0, 0.0, False
    return _mi_continuous_pair(
        e_x, e_y, bias_correct=bias_correct, dof_offset=int(z_r.shape[1])
    )


def _mi_discrete(
    x_r: np.ndarray,
    class_indices: list[np.ndarray],
    *,
    bias_correct: bool,
) -> tuple[float, float, bool]:
    """Compute ``I(X; C) = H(X) - sum_k (N_k / N) H(X | C=k)`` in bits."""
    n_obs = float(x_r.shape[0])
    hx, hx_raw, sx = _gaussian_entropy_bits(x_r, bias_correct=bias_correct)
    if sx:
        return 0.0, 0.0, True
    h_cond = 0.0
    h_cond_raw = 0.0
    for idx in class_indices:
        xc = x_r[idx]
        xc = xc - np.mean(xc, axis=0, keepdims=True)
        hc, hc_raw, sc = _gaussian_entropy_bits(xc, bias_correct=bias_correct)
        if sc:
            return float("inf"), float("inf"), True
        w = float(idx.size) / n_obs
        h_cond += w * hc
        h_cond_raw += w * hc_raw
    return float(hx - h_cond), float(hx_raw - h_cond_raw), False


def _cmi_discrete(
    x_sub: np.ndarray,
    z_r: np.ndarray,
    class_indices: list[np.ndarray],
    *,
    bias_correct: bool,
) -> tuple[float, float, bool]:
    """Compute ``I(X; C | Z) = (H(X, Z) - H(Z)) - E_C[H(X, Z | C) - H(Z | C)]`` in bits."""
    if x_sub.shape[1] == 0:
        return 0.0, 0.0, False
    n_obs = float(x_sub.shape[0])
    xz = np.concatenate([x_sub, z_r], axis=1)
    hxz, hxz_raw, sxz = _gaussian_entropy_bits(xz, bias_correct=bias_correct)
    hz, hz_raw, sz = _gaussian_entropy_bits(z_r, bias_correct=bias_correct)
    if sz:
        return 0.0, 0.0, False
    if sxz:
        return float("inf"), float("inf"), True
    s_z0 = float(np.linalg.svd(z_r, compute_uv=False)[0])
    h_cond = 0.0
    h_cond_raw = 0.0
    for idx in class_indices:
        xc = x_sub[idx] - np.mean(x_sub[idx], axis=0, keepdims=True)
        zc_r = _reduce_centered(z_r[idx], ref_scale=s_z0)
        w = float(idx.size) / n_obs
        if zc_r.shape[1] == 0:
            hc, hc_raw, sc = _gaussian_entropy_bits(xc, bias_correct=bias_correct)
            if sc:
                return float("inf"), float("inf"), True
            h_cond += w * hc
            h_cond_raw += w * hc_raw
        else:
            xzc = np.concatenate([xc, zc_r], axis=1)
            hxzc, hxzc_raw, sxzc = _gaussian_entropy_bits(xzc, bias_correct=bias_correct)
            hzc, hzc_raw, szc = _gaussian_entropy_bits(zc_r, bias_correct=bias_correct)
            if szc or sxzc:
                return float("inf"), float("inf"), True
            h_cond += w * (hxzc - hzc)
            h_cond_raw += w * (hxzc_raw - hzc_raw)
    return float((hxz - hz) - h_cond), float((hxz_raw - hz_raw) - h_cond_raw), False


def _make_group_bins(group_codes: np.ndarray) -> list[np.ndarray]:
    """Partition observation indices by integer group code."""
    n_groups = int(np.max(group_codes)) + 1
    return [np.flatnonzero(group_codes == g) for g in range(n_groups)]


def _permute_indices(
    n_obs: int,
    group_bins: list[np.ndarray] | None,
    method: str,
    gen: np.random.Generator,
) -> np.ndarray:
    """Draw one exchangeable permutation or circular-shift index vector."""
    if group_bins is None:
        if method == "row_shuffle":
            return gen.permutation(n_obs)
        shift = int(gen.integers(0, n_obs))
        return np.roll(np.arange(n_obs, dtype=np.int64), shift)
    perm = np.arange(n_obs, dtype=np.int64)
    for idx in group_bins:
        m = int(idx.size)
        if m < 2:
            continue
        if method == "row_shuffle":
            perm[idx] = idx[gen.permutation(m)]
        else:
            shift = int(gen.integers(0, m))
            perm[idx] = np.roll(idx, shift)
    return perm


def _run_gcmi_surrogates(
    x_r: np.ndarray,
    y_r: np.ndarray,
    z_r: np.ndarray,
    y_codes: np.ndarray | None,
    class_indices: list[np.ndarray],
    n_classes: int | None,
    *,
    y_type: str,
    bias_correct: bool,
    n_surr: int,
    group_bins: list[np.ndarray] | None,
    surrogate_method: str,
    mi_val: float,
    gen: np.random.Generator,
) -> tuple[float, float, float, float]:
    """Run surrogate draws and return ``(p_value, surr_mean, surr_std, z_score)``."""
    n_obs = int(x_r.shape[0])
    r_z = int(z_r.shape[1])
    surr_vals = np.empty(n_surr, dtype=np.float64)
    if y_type == "continuous":
        if r_z > 0:
            u_z, _, _ = np.linalg.svd(z_r, full_matrices=False)
            _, _, e_x = _residualize_against_z(x_r, u_z)
            _, _, e_y = _residualize_against_z(y_r, u_z)
            if e_x.shape[1] == 0 or e_y.shape[1] == 0:
                surr_vals.fill(0.0)
            else:
                for b in range(n_surr):
                    perm = _permute_indices(n_obs, group_bins, surrogate_method, gen)
                    e_x_p = e_x[perm]
                    e_x_p = e_x_p - u_z @ (u_z.T @ e_x_p)
                    surr_vals[b], _, _ = _mi_continuous_pair(
                        e_x_p, e_y, bias_correct=bias_correct, dof_offset=r_z
                    )
        else:
            for b in range(n_surr):
                perm = _permute_indices(n_obs, group_bins, surrogate_method, gen)
                surr_vals[b], _, _ = _mi_continuous_pair(
                    x_r, y_r[perm], bias_correct=bias_correct
                )
    elif r_z > 0:
        # Freedman-Lane residual permutation preserving X-Z and C-Z dependence.
        u_z, _, _ = np.linalg.svd(z_r, full_matrices=False)
        _, x_hat_p, e_x_p = _residualize_against_z(x_r, u_z)
        if e_x_p.shape[1] == 0:
            surr_vals.fill(0.0)
        else:
            for b in range(n_surr):
                perm = _permute_indices(n_obs, group_bins, surrogate_method, gen)
                surr_vals[b], _, _ = _cmi_discrete(
                    x_hat_p + e_x_p[perm], z_r, class_indices, bias_correct=bias_correct
                )
    else:
        assert y_codes is not None and n_classes is not None
        for b in range(n_surr):
            perm = _permute_indices(n_obs, group_bins, surrogate_method, gen)
            perm_codes = y_codes[perm]
            perm_idx = [np.flatnonzero(perm_codes == k) for k in range(n_classes)]
            surr_vals[b], _, _ = _mi_discrete(x_r, perm_idx, bias_correct=bias_correct)

    if math.isfinite(mi_val):
        count_ge = _count_at_least_as_extreme(surr_vals, mi_val, "greater")
        p_val = float(_p_from_count(count_ge, n_surr, "greater"))
        if np.all(np.isfinite(surr_vals)):
            s_mean = float(np.mean(surr_vals))
            s_std = float(np.std(surr_vals, ddof=1)) if n_surr >= 2 else float("nan")
            z_sc = (
                float((mi_val - s_mean) / s_std)
                if (n_surr >= 2 and s_std > 0.0)
                else float("nan")
            )
            return p_val, s_mean, s_std, z_sc
        fin = surr_vals[np.isfinite(surr_vals)]
        s_mean = float(np.mean(fin)) if fin.size > 0 else float("nan")
        s_std = float(np.std(fin, ddof=1)) if fin.size >= 2 else float("nan")
        return p_val, s_mean, s_std, float("nan")

    n_ge = int(np.sum(np.isposinf(surr_vals)))
    fin = surr_vals[np.isfinite(surr_vals)]
    s_mean = float(np.mean(fin)) if fin.size > 0 else float("nan")
    s_std = float(np.std(fin, ddof=1)) if fin.size >= 2 else float("nan")
    return float(_p_from_count(n_ge, n_surr, "greater")), s_mean, s_std, float("nan")


def _compute_gcmi_point(
    x_r: np.ndarray,
    y_r: np.ndarray,
    z_r: np.ndarray,
    class_indices: list[np.ndarray],
    *,
    y_type: str,
    has_z_input: bool,
    bias_correct: bool,
) -> tuple[float, float, float | None, float | None, bool]:
    """Compute primary MI/CMI, optional unconditional MI, and interaction information."""
    r_z = int(z_r.shape[1])
    if r_z > 0:
        if y_type == "continuous":
            mi_val, mi_raw, nd = _cmi_continuous(x_r, y_r, z_r, bias_correct=bias_correct)
            u_val, _, u_nd = _mi_continuous_pair(x_r, y_r, bias_correct=bias_correct)
        else:
            u_z, _, _ = np.linalg.svd(z_r, full_matrices=False)
            x_proj, _, _ = _residualize_against_z(x_r, u_z)
            mi_val, mi_raw, nd = _cmi_discrete(
                x_proj, z_r, class_indices, bias_correct=bias_correct
            )
            u_val, _, u_nd = _mi_discrete(x_r, class_indices, bias_correct=bias_correct)
        uncond_mi = float(u_val)
        inter_info = (
            float(uncond_mi - mi_val)
            if (math.isfinite(uncond_mi) and math.isfinite(mi_val))
            else float("nan")
        )
        return mi_val, mi_raw, uncond_mi, inter_info, bool(nd or u_nd)

    if y_type == "continuous":
        mi_val, mi_raw, nd = _mi_continuous_pair(x_r, y_r, bias_correct=bias_correct)
    else:
        mi_val, mi_raw, nd = _mi_discrete(x_r, class_indices, bias_correct=bias_correct)
    if has_z_input:
        inter_info = 0.0 if math.isfinite(mi_val) else float("nan")
        return mi_val, mi_raw, float(mi_val), inter_info, bool(nd)
    return mi_val, mi_raw, None, None, bool(nd)


def gaussian_copula_mi(
    x: Any,
    y: Any,
    *,
    z: Any = None,
    y_type: str = "continuous",
    bias_correct: bool = True,
    n_surrogates: int,
    surrogate_method: str = "row_shuffle",
    groups: Any = None,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> GaussianCopulaMIResult:
    """Compute multivariate Gaussian-Copula Mutual Information (Ince et al., 2017).

    Transforms continuous marginal columns to standard normal scores via
    average-tie empirical ranks and inverse normal CDF (``ndtri``), then
    estimates mutual information ``I(X; Y)`` or conditional mutual information
    ``I(X; Y | Z)`` in bits from Gaussian differential entropies with optional
    analytical Wishart digamma bias subtraction (Ince et al., 2017, eq. 14-16).

    The copula transform makes estimates strictly invariant to arbitrary
    monotonically increasing per-feature transformations while remaining
    well-conditioned for multivariate blocks. When ``z`` is provided, the
    result also reports ``unconditional_mi_bits`` and co-information /
    ``interaction_information_bits = I(X; Y) - I(X; Y | Z)`` (positive for
    redundancy, negative for synergy).

    For ``n_surrogates > 0``:
    - When ``z is None``, ``y`` is permuted or circularly shifted (within
      ``groups`` if given).
    - When ``z is not None`` and ``y_type="continuous"``, Freedman-Lane
      residual permutation projects ``X`` and ``Y`` onto the orthogonal
      complement of ``Z``, permutes/shifts ``E_X``, and re-projects onto
      ``col(Z)^perp`` with residual DOF ``N - r_z``.
    - When ``z is not None`` and ``y_type="discrete"``, Freedman-Lane residual
      permutation ``X_tilde = X_hat_Z + Pi(E_X)`` preserves both ``X-Z`` and
      ``C-Z`` dependence.

    Args:
        x: Continuous observations of shape ``(n_obs,)`` or
            ``(n_obs, n_features_x)``.
        y: Continuous observations of shape ``(n_obs,)`` or
            ``(n_obs, n_features_y)`` when ``y_type="continuous"``, or 1-D
            hashable discrete class labels of length ``n_obs`` (``>= 2``
            classes) when ``y_type="discrete"``.
        z: Optional continuous confounder/conditioning block of shape
            ``(n_obs,)`` or ``(n_obs, n_features_z)``.
        y_type: ``"continuous"`` (default) or ``"discrete"``.
        bias_correct: Exact Python ``bool``. Subtract analytical Wishart
            digamma bias when ``True`` (default).
        n_surrogates: Required integer ``>= 0`` giving the number of surrogate
            draws for one-sided (``greater``) Phipson-Smyth inference.
        surrogate_method: ``"row_shuffle"`` (default) or ``"circular_shift"``.
        groups: Optional 1-D length-``n_obs`` group labels constraining
            surrogate shuffling/shifting within groups.
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Signal class identifier (e.g., ``'lfp'``, ``'spikes'``,
            ``'generic'``) or tuple matching continuous inputs.

    Returns:
        :class:`GaussianCopulaMIResult` supporting attribute and mapping access
        and ``.to_dict()``.

    Raises:
        TypeError: If ``n_surrogates`` is omitted or ``rng`` is invalid.
        ValueError: On non-numeric/boolean/complex/non-finite/masked/DataFrame
            continuous inputs, invalid labels or shapes, mismatched ``n_obs``,
            invalid hyperparameters, insufficient degrees of freedom for
            dimensionality (or within a discrete class), or groups with no
            multi-row stratum when ``n_surrogates > 0``.

    References:
        Ince, R. A. A., Giordano, B. L., Kayser, C., Rousselet, G. A., Gross,
        J., & Schyns, P. G. (2017). A statistical framework for neuroimaging
        data analysis based on mutual information estimated via a Gaussian
        copula. Human Brain Mapping, 38(3), 1541-1573.
        doi:10.1002/hbm.23471

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "gaussian_copula_mi"
    if not isinstance(y_type, str) or y_type not in _VALID_Y_TYPES:
        raise ValueError(
            f"{func_name}: y_type must be one of {_VALID_Y_TYPES}; got {y_type!r}."
        )
    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    if not isinstance(bias_correct, bool):
        raise ValueError(
            f"{func_name}: bias_correct must be a Python bool; got {type(bias_correct).__name__}."
        )
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    n_cont_inputs = 1 + (1 if y_type == "continuous" else 0) + (1 if z is not None else 0)
    _check_signal_class(func_name, signal_class, n_cont_inputs)
    checked_class = None if signal_class is _OMITTED else signal_class

    x_arr = _validate_continuous_matrix(x, "x", func_name)
    n_obs = int(x_arr.shape[0])
    n_fx = int(x_arr.shape[1])

    y_arr: np.ndarray | None = None
    y_codes: np.ndarray | None = None
    n_classes: int | None = None
    if y_type == "continuous":
        y_arr = _validate_continuous_matrix(y, "y", func_name)
        if y_arr.shape[0] != n_obs:
            raise ValueError(
                f"{func_name}: y has {y_arr.shape[0]} rows, expected {n_obs} matching x."
            )
        n_fy = int(y_arr.shape[1])
    else:
        y_codes, n_classes = _validate_discrete_labels(
            y, "y", n_obs, func_name, require_two_classes=True
        )
        n_fy = 1

    z_arr: np.ndarray | None = None
    n_fz = 0
    if z is not None:
        z_arr = _validate_continuous_matrix(z, "z", func_name)
        if z_arr.shape[0] != n_obs:
            raise ValueError(
                f"{func_name}: z has {z_arr.shape[0]} rows, expected {n_obs} matching x."
            )
        n_fz = int(z_arr.shape[1])

    group_bins: list[np.ndarray] | None = None
    n_groups = 0
    if groups is not None:
        g_codes, n_groups = _validate_discrete_labels(
            groups, "groups", n_obs, func_name, require_two_classes=False
        )
        group_bins = _make_group_bins(g_codes)
        if n_surr > 0 and max(int(idx.size) for idx in group_bins) < 2:
            raise ValueError(
                f"{func_name}: groups must contain at least one stratum with >= 2 rows "
                "when n_surrogates > 0."
            )
        if y_type == "discrete" and z_arr is None and n_surr > 0:
            assert y_codes is not None
            if not any(int(np.unique(y_codes[idx]).size) >= 2 for idx in group_bins):
                raise ValueError(
                    f"{func_name}: groups must contain at least one stratum with >= 2 distinct "
                    "discrete class labels when y_type='discrete', z is None, and n_surrogates > 0."
                )

    gen, seed_entropy = recorded_rng(rng, func_name)

    x_r = _copnorm_and_reduce(x_arr)
    r_x = int(x_r.shape[1])
    z_r = _copnorm_and_reduce(z_arr) if z_arr is not None else np.empty((n_obs, 0), dtype=np.float64)
    r_z = int(z_r.shape[1])
    constant_z_dropped = bool(z_arr is not None and r_z == 0)

    if y_type == "continuous":
        assert y_arr is not None
        y_r = _copnorm_and_reduce(y_arr)
        r_y = int(y_r.shape[1])
    else:
        y_r = np.empty((n_obs, 0), dtype=np.float64)
        r_y = 0

    params: dict[str, Any] = {
        "y_type": y_type,
        "bias_correct": bias_correct,
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "has_z": z_arr is not None,
        "n_groups": int(n_groups),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "rank_x": r_x,
        "rank_y": r_y,
        "rank_z": r_z,
        "constant_z_dropped": constant_z_dropped,
        "near_deterministic": False,
        "reason": None,
    }

    if r_x == 0 or (y_type == "continuous" and r_y == 0):
        diagnostics["reason"] = "constant_x" if r_x == 0 else "constant_y"
        has_z_eff = z_arr is not None
        return GaussianCopulaMIResult(
            mi_bits=0.0,
            mi_uncorrected_bits=0.0,
            unconditional_mi_bits=0.0 if has_z_eff else None,
            interaction_information_bits=0.0 if has_z_eff else None,
            p_value=float("nan") if n_surr > 0 else None,
            surrogate_mean=float("nan") if n_surr > 0 else None,
            surrogate_std=float("nan") if n_surr > 0 else None,
            z_score=float("nan") if n_surr > 0 else None,
            n_obs=n_obs,
            n_features_x=n_fx,
            n_features_y=n_fy,
            n_features_z=n_fz,
            n_classes=n_classes,
            y_type=y_type,
            bias_corrected=bias_correct,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    # Strict DOF checks.
    dof_margin = 1 if bias_correct else 0
    class_indices: list[np.ndarray] = []
    if y_type == "continuous":
        needed = r_x + r_y + r_z + dof_margin
        if n_obs <= needed:
            raise ValueError(
                f"{func_name}: insufficient observations ({n_obs}) for active dimensions "
                f"(rank_x={r_x}, rank_y={r_y}, rank_z={r_z}, bias_correct={bias_correct}); "
                f"need n_obs > {needed}."
            )
    else:
        assert y_codes is not None and n_classes is not None
        needed_cls = r_x + r_z + dof_margin
        for k in range(n_classes):
            idx = np.flatnonzero(y_codes == k)
            if idx.size <= needed_cls:
                raise ValueError(
                    f"{func_name}: class {k} has only {idx.size} observations; "
                    f"need > {needed_cls} for rank_x={r_x}, rank_z={r_z}, bias_correct={bias_correct}."
                )
            class_indices.append(idx)

    # Primary estimand & optional unconditional / interaction information.
    mi_val, mi_raw, uncond_mi, inter_info, near_det = _compute_gcmi_point(
        x_r,
        y_r,
        z_r,
        class_indices,
        y_type=y_type,
        has_z_input=z_arr is not None,
        bias_correct=bias_correct,
    )
    diagnostics["near_deterministic"] = bool(near_det)

    # Surrogate inference.
    p_value: float | None = None
    surr_mean: float | None = None
    surr_std: float | None = None
    z_score: float | None = None
    if n_surr > 0:
        p_value, surr_mean, surr_std, z_score = _run_gcmi_surrogates(
            x_r,
            y_r,
            z_r,
            y_codes,
            class_indices,
            n_classes,
            y_type=y_type,
            bias_correct=bias_correct,
            n_surr=n_surr,
            group_bins=group_bins,
            surrogate_method=surrogate_method,
            mi_val=mi_val,
            gen=gen,
        )

    return GaussianCopulaMIResult(
        mi_bits=float(mi_val),
        mi_uncorrected_bits=float(mi_raw),
        unconditional_mi_bits=uncond_mi,
        interaction_information_bits=inter_info,
        p_value=p_value,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        z_score=z_score,
        n_obs=n_obs,
        n_features_x=n_fx,
        n_features_y=n_fy,
        n_features_z=n_fz,
        n_classes=n_classes,
        y_type=y_type,
        bias_corrected=bias_correct,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
