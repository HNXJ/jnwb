"""Private computational helpers for :func:`jnwb.rsa.rsa_noise_ceiling`."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy import stats

from ._spread import is_constant

_VALID_CEILING_METRICS = ("spearman", "pearson", "kendall", "cosine")
_EPS = float(np.finfo(np.float64).eps)
_CANCEL_RTOL = 1e-14
_TIE_TOL = 128.0 * _EPS


def _contains_bool_element(obj: Any) -> bool:
    """Return True if *obj* is or recursively contains a Python/NumPy bool."""
    if isinstance(obj, (bool, np.bool_)):
        return True
    if isinstance(obj, np.ndarray):
        return obj.dtype == np.bool_ or (
            obj.dtype == object and any(_contains_bool_element(x) for x in obj.flat)
        )
    if isinstance(obj, (list, tuple)):
        return any(_contains_bool_element(x) for x in obj)
    return False


def _is_dataframe_like(obj: Any) -> bool:
    return hasattr(obj, "columns") and hasattr(obj, "iloc")


def _is_pandas_like(obj: Any) -> bool:
    """Reject pandas DataFrame / Series objects without importing pandas."""
    if _is_dataframe_like(obj):
        return True
    mod = type(obj).__module__
    return (mod == "pandas" or mod.startswith("pandas.")) and hasattr(obj, "index") and hasattr(obj, "iloc")


def _coerce_rdm_list(rdms: Any, as_condensed_fn: Any, func_name: str) -> Tuple[np.ndarray, int]:
    """Validate and stack a collection of >= 2 matching RDMs into ``(M, L)`` float64."""
    if isinstance(rdms, (str, bytes, dict, set, frozenset, np.ma.MaskedArray)) or _is_dataframe_like(rdms):
        raise ValueError(f"{func_name}: rdms must be a sequence or array of >= 2 RDMs; got {type(rdms).__name__}.")
    if isinstance(rdms, np.ndarray):
        if rdms.dtype == np.bool_ or np.iscomplexobj(rdms) or not np.issubdtype(rdms.dtype, np.number):
            raise ValueError(f"{func_name}: rdms must be real numeric; got dtype {rdms.dtype}.")
        if rdms.ndim == 2:
            items: List[Any] = [rdms[i] for i in range(rdms.shape[0])]
        elif rdms.ndim == 3:
            items = [rdms[i] for i in range(rdms.shape[0])]
        else:
            raise ValueError(
                f"{func_name}: ndarray rdms must be 2-D (n_rdms, n_pairs) or "
                f"3-D (n_rdms, n_conditions, n_conditions); got shape {rdms.shape}."
            )
    else:
        if not hasattr(rdms, "__len__") or not hasattr(rdms, "__iter__"):
            raise ValueError(f"{func_name}: rdms must be a sequence or array of >= 2 RDMs.")
        items = list(rdms)

    n_rdms = len(items)
    if n_rdms < 2:
        raise ValueError(f"{func_name}: requires at least 2 RDMs; got {n_rdms}.")

    condensed_list: List[np.ndarray] = []
    expected_len: int | None = None
    for idx, item in enumerate(items):
        if isinstance(item, np.ma.MaskedArray) or _is_dataframe_like(item):
            raise ValueError(f"{func_name}: rdms[{idx}] must be a regular numeric array; got {type(item).__name__}.")
        if _contains_bool_element(item):
            raise ValueError(f"{func_name}: rdms[{idx}] must be real numeric, not boolean.")
        try:
            raw = np.asarray(item)
        except Exception as exc:
            raise ValueError(f"{func_name}: rdms[{idx}] must be a regular numeric array.") from exc
        if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
            raise ValueError(f"{func_name}: rdms[{idx}] must be real numeric; got dtype {raw.dtype}.")
        if not np.all(np.isfinite(raw)):
            raise ValueError(f"{func_name}: rdms[{idx}] contains non-finite values.")
        v = as_condensed_fn(raw, f"{func_name}: rdms[{idx}]")
        if expected_len is None:
            expected_len = int(v.size)
        elif int(v.size) != expected_len:
            raise ValueError(
                f"{func_name}: all RDMs must have identical length; rdms[0] has {expected_len} "
                f"pairs whereas rdms[{idx}] has {int(v.size)}."
            )
        condensed_list.append(np.asarray(v, dtype=np.float64))

    assert expected_len is not None
    if expected_len == 0:
        raise ValueError(f"{func_name}: requires at least 3 conditions (n_pairs >= 3); got 0 conditions (0 pair(s)).")
    n_conditions = (1 + math.isqrt(1 + 8 * expected_len)) // 2
    if expected_len < 3 or n_conditions < 3:
        raise ValueError(
            f"{func_name}: requires at least 3 conditions (n_pairs >= 3); got "
            f"{n_conditions} conditions ({expected_len} pair(s))."
        )
    return np.vstack(condensed_list), n_conditions


def _validate_ceiling_metric(metric: Any, func_name: str) -> str:
    if not isinstance(metric, str) or metric.lower() not in _VALID_CEILING_METRICS:
        raise ValueError(
            f"{func_name}: metric must be one of {_VALID_CEILING_METRICS}; got {metric!r}."
        )
    return metric.lower()


def _unit_normalize_rows(
    mat: np.ndarray,
    metric: str,
) -> Tuple[np.ndarray, bool]:
    """Build per-RDM unit-norm vectors ``U`` (centered for correlation metrics; raw for cosine).

    Returns ``(U, has_degenerate_rdm)``. Uses ``is_constant`` before centering and
    per-row max scaling so float64 residue and extreme per-RDM scales never corrupt
    normalizations.
    """
    n_rdms, n_pairs = mat.shape
    u_mat = np.zeros((n_rdms, n_pairs), dtype=np.float64)

    for i in range(n_rdms):
        row = mat[i]
        if metric == "cosine":
            rmax = float(np.max(np.abs(row)))
            if not np.isfinite(rmax) or rmax <= 0.0:
                return u_mat, True
            scaled = row / rmax
            norm = float(np.linalg.norm(scaled))
            if not np.isfinite(norm) or norm <= 0.0:
                return u_mat, True
            u_mat[i] = scaled / norm
        else:
            if bool(is_constant(row)):
                return u_mat, True
            if metric in ("spearman", "kendall"):
                vec = stats.rankdata(row, method="average").astype(np.float64)
            else:
                rmax = float(np.max(np.abs(row)))
                if not np.isfinite(rmax) or rmax <= 0.0:
                    return u_mat, True
                vec = row / rmax
            centered = vec - float(np.mean(vec))
            norm = float(np.linalg.norm(centered))
            if not np.isfinite(norm) or norm <= 0.0:
                return u_mat, True
            u_mat[i] = centered / norm

    return u_mat, False


def _exact_column_mean(rows: np.ndarray) -> np.ndarray:
    """Order-invariant exact full-precision column mean via :func:`math.fsum`."""
    n_rows, n_cols = rows.shape
    inv_n = 1.0 / float(n_rows)
    out = np.empty(n_cols, dtype=np.float64)
    for col in range(n_cols):
        out[col] = math.fsum(rows[:, col].tolist()) * inv_n
    return out


def _snap_near_ties(vec: np.ndarray, tol: float) -> np.ndarray:
    """Collapse IEEE-754 rounding near-ties within ``tol`` without order dependence."""
    n = int(vec.size)
    if n <= 1:
        return vec.copy()
    order = np.argsort(vec, kind="mergesort")
    out = np.empty(n, dtype=np.float64)
    start = 0
    while start < n:
        anchor = float(vec[order[start]])
        end = start + 1
        while end < n and float(vec[order[end]]) - anchor <= tol:
            end += 1
        val = 0.5 * (anchor + float(vec[order[end - 1]])) if end - start > 1 else anchor
        out[order[start:end]] = val
        start = end
    return out


def _prepare_reference(
    raw_ref: np.ndarray,
    metric: str,
    cancel_tol: float,
) -> Tuple[np.ndarray, float]:
    """Stabilize a reference vector and return ``(prepared_ref, norm)``."""
    ref_norm = float(np.linalg.norm(raw_ref))
    if not np.isfinite(ref_norm) or ref_norm <= cancel_tol:
        return np.zeros_like(raw_ref), 0.0
    if metric in ("spearman", "kendall"):
        snapped = _snap_near_ties(raw_ref, _TIE_TOL)
        if bool(is_constant(snapped)):
            return np.zeros_like(raw_ref), 0.0
        snapped_norm = float(np.linalg.norm(snapped))
        if not np.isfinite(snapped_norm) or snapped_norm <= cancel_tol:
            return np.zeros_like(raw_ref), 0.0
        return snapped / snapped_norm, snapped_norm
    return raw_ref / ref_norm, ref_norm


def _pair_sim(
    row_raw: np.ndarray,
    row_unit: np.ndarray,
    ref_unit: np.ndarray,
    ref_norm: float,
    metric: str,
    cancel_tol: float,
) -> float:
    """Similarity between one subject RDM and a prepared reference vector."""
    if not np.isfinite(ref_norm) or ref_norm <= cancel_tol:
        return 0.0
    if metric in ("pearson", "cosine"):
        return float(np.clip(float(np.dot(row_unit, ref_unit)), -1.0, 1.0))
    if bool(is_constant(ref_unit)):
        return 0.0
    if metric == "spearman":
        val = float(stats.spearmanr(row_raw, ref_unit).statistic)
        return 0.0 if not np.isfinite(val) else float(np.clip(val, -1.0, 1.0))
    # kendall (tau-b, matching jnwb.rdm_similarity)
    val = float(stats.kendalltau(row_raw, ref_unit).statistic)
    return 0.0 if not np.isfinite(val) else float(np.clip(val, -1.0, 1.0))


def _compute_noise_ceiling(
    mat: np.ndarray,
    metric: str,
) -> Dict[str, Any]:
    """Compute Nili et al. (2014) upper/lower noise ceiling bounds and per-RDM profiles."""
    n_rdms, n_pairs = mat.shape
    u_mat, has_deg = _unit_normalize_rows(mat, metric)
    if has_deg:
        return {
            "upper_bound": float("nan"),
            "lower_bound": float("nan"),
            "upper_sem": float("nan"),
            "lower_sem": float("nan"),
            "per_rdm_upper": np.full(n_rdms, np.nan, dtype=np.float64),
            "per_rdm_lower": np.full(n_rdms, np.nan, dtype=np.float64),
            "reference_rdm": np.full(n_pairs, np.nan, dtype=np.float64),
            "has_degenerate_rdm": True,
        }

    cancel_tol = max(_CANCEL_RTOL, 64.0 * _EPS * math.sqrt(float(n_pairs)))
    u_bar = _exact_column_mean(u_mat)
    ref_rdm, ref_norm = _prepare_reference(u_bar, metric, cancel_tol)

    per_upper = np.empty(n_rdms, dtype=np.float64)
    per_lower = np.empty(n_rdms, dtype=np.float64)
    mask = np.ones(n_rdms, dtype=bool)
    for i in range(n_rdms):
        per_upper[i] = _pair_sim(mat[i], u_mat[i], ref_rdm, ref_norm, metric, cancel_tol)
        mask[i] = False
        u_loo = _exact_column_mean(u_mat[mask])
        mask[i] = True
        loo_unit, loo_norm = _prepare_reference(u_loo, metric, cancel_tol)
        per_lower[i] = _pair_sim(mat[i], u_mat[i], loo_unit, loo_norm, metric, cancel_tol)

    upper = float(np.mean(per_upper))
    lower = float(np.mean(per_lower))
    upper_sem = float(np.std(per_upper, ddof=1) / np.sqrt(n_rdms))
    lower_sem = float(np.std(per_lower, ddof=1) / np.sqrt(n_rdms))

    return {
        "upper_bound": upper,
        "lower_bound": lower,
        "upper_sem": upper_sem,
        "lower_sem": lower_sem,
        "per_rdm_upper": per_upper,
        "per_rdm_lower": per_lower,
        "reference_rdm": ref_rdm,
        "has_degenerate_rdm": False,
    }
