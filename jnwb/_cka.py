"""Private computational helpers for :func:`jnwb.rsa.centered_kernel_alignment`.

Implements linear and median-scaled RBF Centered Kernel Alignment (CKA;
Kornblith et al., 2019) using either the unbiased HSIC-1 U-statistic (Song et
al., 2012) or biased HSIC (Gretton et al., 2005), exact O(n^2) leave-one-row-out
and leave-one-group-out jackknife SEs, and fixed-denominator within-group
``"row_shuffle"`` / ``"circular_shift"`` Phipson-Smyth surrogates.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.spatial.distance import pdist, squareform

from ._crossnobis import _contains_masked_element, _validate_labels_1d
from ._rsa_ceiling import _contains_bool_element
from ._spread import is_constant
from ._trf import _is_pandas_like
from .connectivity._cca import _check_nonbool_int
from .permutation import _count_at_least_as_extreme, _p_from_count

__all__ = [
    "_compute_cka",
    "_validate_cka_inputs",
]

_VALID_KERNELS = ("linear", "rbf")
_VALID_NULL_METHODS = ("row_shuffle", "circular_shift")
_MAX_PY_INT_FLOAT = 10**308
_LOG_FLOAT_MAX = math.log(np.finfo(np.float64).max)
_LOG_FLOAT_MIN = math.log(np.finfo(np.float64).tiny)


def _check_positive_float(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a positive finite float; got {val!r}.")
    if isinstance(val, int) and abs(val) > _MAX_PY_INT_FLOAT:
        raise ValueError(f"{func_name}: {name} overflows float64; got {val!r}.")
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{func_name}: {name} must be a positive finite float; got {val!r}.")
    return out


def _validate_matrix_2d(raw: Any, name: str, func_name: str) -> np.ndarray:
    if (
        isinstance(raw, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(raw)
        or _is_pandas_like(raw)
        or _contains_bool_element(raw)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a 2-D real numeric array; got {type(raw).__name__}."
        )
    arr = np.asarray(raw)
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim != 2:
        raise ValueError(
            f"{func_name}: {name} must be 2-D (n_samples, n_features); got shape {arr.shape}."
        )
    f64 = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(f64)):
        n_bad = int(np.sum(~np.isfinite(f64)))
        raise ValueError(f"{func_name}: {name} contains {n_bad} non-finite value(s).")
    if f64.shape[1] < 1:
        raise ValueError(f"{func_name}: {name} must have at least 1 feature; got {f64.shape}.")
    return f64.copy()


def _validate_cka_inputs(
    X: Any,
    Y: Any,
    *,
    kernel: Any,
    rbf_sigma_scale: Any,
    unbiased: Any,
    groups: Any,
    jackknife: Any,
    null_method: Any,
    n_surrogates: Any,
    func_name: str,
) -> dict[str, Any]:
    """Validate inputs and hyperparameters for :func:`centered_kernel_alignment`."""
    x_arr = _validate_matrix_2d(X, "X", func_name)
    y_arr = _validate_matrix_2d(Y, "Y", func_name)
    if x_arr.shape[0] != y_arr.shape[0]:
        raise ValueError(
            f"{func_name}: X and Y must share n_samples; got {x_arr.shape[0]} and {y_arr.shape[0]}."
        )
    n_samples = int(x_arr.shape[0])

    if not isinstance(kernel, str) or kernel not in _VALID_KERNELS:
        raise ValueError(f"{func_name}: kernel must be one of {_VALID_KERNELS}; got {kernel!r}.")
    sigma_scale = _check_positive_float(rbf_sigma_scale, "rbf_sigma_scale", func_name)
    if not isinstance(unbiased, bool):
        raise ValueError(f"{func_name}: unbiased must be an exact Python bool; got {unbiased!r}.")
    if not isinstance(jackknife, bool):
        raise ValueError(f"{func_name}: jackknife must be an exact Python bool; got {jackknife!r}.")

    min_n = 4 if unbiased else 2
    if n_samples < min_n:
        raise ValueError(
            f"{func_name}: requires n_samples >= {min_n} when unbiased={unbiased}; got {n_samples}."
        )

    if not isinstance(null_method, str) or null_method not in _VALID_NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_VALID_NULL_METHODS}; got {null_method!r}."
        )
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    group_codes: np.ndarray | None = None
    group_labels: list[Any] | None = None
    if groups is not None:
        if _is_pandas_like(groups):
            raise ValueError(
                f"{func_name}: groups must be a 1-D sequence or array; got {type(groups).__name__}."
            )
        group_labels, group_codes = _validate_labels_1d(groups, n_samples, "groups", func_name)
        if n_surr > 0:
            counts = np.bincount(group_codes)
            if int(np.max(counts)) < 2:
                raise ValueError(
                    f"{func_name}: all groups have size 1; no non-trivial within-group "
                    "surrogate exists."
                )

    return {
        "x_arr": x_arr,
        "y_arr": y_arr,
        "n_samples": n_samples,
        "n_fx": int(x_arr.shape[1]),
        "n_fy": int(y_arr.shape[1]),
        "kernel": kernel,
        "rbf_sigma_scale": sigma_scale,
        "unbiased": unbiased,
        "jackknife": jackknife,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "group_labels": group_labels,
        "group_codes": group_codes,
    }


def _center_frob_scale_2d(mat: np.ndarray) -> tuple[np.ndarray, float] | None:
    """Drop constant columns, center without Sterbenz loss, and scale to unit Frobenius norm."""
    keep = ~np.asarray(is_constant(mat, axis=0), dtype=bool)
    if not bool(np.any(keep)):
        return None
    active = mat[:, keep]
    # Power-of-two prescaling avoids overflow on extreme entries (e.g. ±1.5e308) with zero rounding.
    max_raw = float(np.max(np.abs(active)))
    if max_raw == 0.0:
        return None
    exp_shift = int(math.frexp(max_raw)[1]) - 1
    if abs(exp_shift) > 500:
        work = np.ldexp(active, -exp_shift)
        log_extra = exp_shift * math.log(2.0)
    else:
        work = active
        log_extra = 0.0
    anchor = work[0:1, :]
    # Subtract row 0 first to defeat Sterbenz cancellation on huge offsets (e.g. 1e8 + 1e-7 * x).
    delta = work - anchor
    delta = delta - np.mean(delta, axis=0, keepdims=True)
    max_abs = float(np.max(np.abs(delta)))
    if max_abs == 0.0 or not math.isfinite(max_abs):
        return None
    u = delta / max_abs
    frob = float(np.linalg.norm(u, ord="fro"))
    if frob == 0.0 or not math.isfinite(frob):
        return None
    log_scale = math.log(max_abs) + math.log(frob) + log_extra
    return u / frob, log_scale


def _scale_log_to_float(log_val: float) -> float:
    if log_val > _LOG_FLOAT_MAX:
        return math.inf
    if log_val < _LOG_FLOAT_MIN:
        return 0.0
    return math.exp(log_val)


def _build_kernel(
    x_unit: np.ndarray,
    log_scale: float,
    kernel: str,
    rbf_sigma_scale: float,
) -> tuple[np.ndarray, float | None, float | None]:
    """Build symmetric Gram matrix (``expm1``-shifted for RBF) and optional bandwidths."""
    if kernel == "linear":
        return x_unit @ x_unit.T, None, None
    # Euclidean metric avoids premature sqeuclidean underflow relative to outlier rows.
    dist = squareform(pdist(x_unit, metric="euclidean"))
    tri = dist[np.triu_indices(x_unit.shape[0], k=1)]
    pos = tri[tri > 0.0]
    if pos.size == 0:
        return np.zeros_like(dist), 0.0, 0.0
    med_pos = float(np.median(pos))
    log_sigma_sc = math.log(rbf_sigma_scale) + math.log(med_pos)
    sigma_scaled = _scale_log_to_float(log_sigma_sc)
    sigma_orig = _scale_log_to_float(log_sigma_sc + log_scale)
    if sigma_scaled == 0.0:
        # Limit as sigma -> 0+: identity kernel shifted by -1.0 (matches expm1(-inf)).
        return (dist == 0.0).astype(np.float64) - 1.0, 0.0, sigma_orig
    if math.isinf(sigma_scaled):
        # Limit as sigma -> +inf: constant kernel shifted by -1.0.
        return np.zeros_like(dist), math.inf, sigma_orig
    # expm1(-0.5 * (d/sigma)^2) preserves precision at large sigma and avoids 0/0 at tiny sigma.
    with np.errstate(over="ignore", under="ignore"):
        ratio = np.where(dist == 0.0, 0.0, dist / sigma_scaled)
        k_mat = np.where(dist == 0.0, 0.0, np.expm1(-0.5 * ratio * ratio))
    return k_mat, sigma_scaled, sigma_orig


def _double_center(mat: np.ndarray) -> np.ndarray:
    rm = np.mean(mat, axis=1, keepdims=True)
    cm = np.mean(mat, axis=0, keepdims=True)
    gm = float(np.mean(mat))
    return mat - rm - cm + gm


def _hsic_biased_from_centered(kc: np.ndarray, lc: np.ndarray) -> float:
    n = kc.shape[0]
    return float(np.sum(kc * lc) / ((n - 1) * (n - 1)))


def _hsic_unbiased_from_tilde(kt: np.ndarray, lt: np.ndarray) -> float:
    n = kt.shape[0]
    sk = np.sum(kt, axis=1)
    sl = np.sum(lt, axis=1)
    tr_kl = float(np.sum(kt * lt))
    s_k = float(np.sum(sk))
    s_l = float(np.sum(sl))
    term2 = (s_k * s_l) / ((n - 1) * (n - 2))
    term3 = (2.0 * float(np.dot(sk, sl))) / (n - 2)
    return float((tr_kl + term2 - term3) / (n * (n - 3)))


def _pair_hsic(k_mat: np.ndarray, l_mat: np.ndarray, unbiased: bool) -> tuple[float, float, float]:
    if unbiased:
        kt = k_mat.copy()
        lt = l_mat.copy()
        np.fill_diagonal(kt, 0.0)
        np.fill_diagonal(lt, 0.0)
        return (
            _hsic_unbiased_from_tilde(kt, lt),
            _hsic_unbiased_from_tilde(kt, kt),
            _hsic_unbiased_from_tilde(lt, lt),
        )
    kc = _double_center(k_mat)
    lc = _double_center(l_mat)
    return (
        _hsic_biased_from_centered(kc, lc),
        _hsic_biased_from_centered(kc, kc),
        _hsic_biased_from_centered(lc, lc),
    )


def _loo_hsic_unbiased_vec(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Exact O(n^2) leave-one-row-out unbiased HSIC-1 for zero-diagonal symmetric ``a, b``."""
    n = a.shape[0]
    m = n - 1
    sa = np.sum(a, axis=1)
    sb = np.sum(b, axis=1)
    big_a = float(np.sum(sa))
    big_b = float(np.sum(sb))
    tr_ab = float(np.sum(a * b))
    dot_ab = float(np.dot(sa, sb))

    q_ab = np.sum(a * b, axis=1)
    v_ab = b @ sa
    v_ba = a @ sb

    sa_m = big_a - 2.0 * sa
    sb_m = big_b - 2.0 * sb
    tr_m = tr_ab - 2.0 * q_ab
    dot_m = dot_ab - v_ab - v_ba + q_ab - sa * sb
    return (tr_m + (sa_m * sb_m) / ((m - 1) * (m - 2)) - (2.0 * dot_m) / (m - 2)) / (m * (m - 3))


def _loo_hsic_biased_vec(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Exact O(n^2) leave-one-row-out biased HSIC for symmetric ``a, b`` (diagonal kept)."""
    n = a.shape[0]
    m = n - 1
    da = np.diag(a)
    db = np.diag(b)
    ra = np.sum(a, axis=1)
    rb = np.sum(b, axis=1)
    ga = float(np.sum(ra))
    gb = float(np.sum(rb))
    tr_ab = float(np.sum(a * b))
    dot_ab = float(np.dot(ra, rb))

    q_ab = np.sum(a * b, axis=1)
    v_ab = b @ ra
    v_ba = a @ rb

    ga_m = ga - 2.0 * ra + da
    gb_m = gb - 2.0 * rb + db
    tr_m = tr_ab - 2.0 * q_ab + da * db
    dot_m = dot_ab - v_ab - v_ba + q_ab - (ra - da) * (rb - db)
    return (tr_m - (2.0 * dot_m) / m + (ga_m * gb_m) / (m * m)) / ((m - 1) * (m - 1))


def _compute_jackknife_se(
    k_mat: np.ndarray,
    l_mat: np.ndarray,
    *,
    unbiased: bool,
    group_codes: np.ndarray | None,
) -> tuple[float | None, str | None]:
    """Compute exact leave-one-row-out or leave-one-group-out jackknife SE."""
    n = int(k_mat.shape[0])
    min_sub = 4 if unbiased else 2

    if group_codes is None:
        if n - 1 < min_sub:
            return None, "insufficient_samples_for_jackknife"
        if unbiased:
            kt = k_mat.copy()
            lt = l_mat.copy()
            np.fill_diagonal(kt, 0.0)
            np.fill_diagonal(lt, 0.0)
            h_xy = _loo_hsic_unbiased_vec(kt, lt)
            h_xx = _loo_hsic_unbiased_vec(kt, kt)
            h_yy = _loo_hsic_unbiased_vec(lt, lt)
        else:
            h_xy = _loo_hsic_biased_vec(k_mat, l_mat)
            h_xx = _loo_hsic_biased_vec(k_mat, k_mat)
            h_yy = _loo_hsic_biased_vec(l_mat, l_mat)
        ok = (h_xx > 0.0) & (h_yy > 0.0)
        if int(np.sum(ok)) < 2:
            return None, "nonpositive_jackknife_self_hsic"
        thetas = h_xy[ok] / (np.sqrt(h_xx[ok]) * np.sqrt(h_yy[ok]))
        g = int(thetas.size)
        return float(math.sqrt(((g - 1) / g) * float(np.sum((thetas - float(np.mean(thetas))) ** 2)))), None

    uniq_g = np.unique(group_codes)
    if uniq_g.size < 2:
        return None, "insufficient_groups_for_jackknife"
    thetas_list = []
    for g_id in uniq_g:
        keep = group_codes != g_id
        if int(np.sum(keep)) < min_sub:
            return None, "group_too_large_for_jackknife"
        hxy, hxx, hyy = _pair_hsic(k_mat[np.ix_(keep, keep)], l_mat[np.ix_(keep, keep)], unbiased)
        if hxx > 0.0 and hyy > 0.0:
            thetas_list.append(hxy / (math.sqrt(hxx) * math.sqrt(hyy)))
    if len(thetas_list) < 2:
        return None, "nonpositive_jackknife_self_hsic"
    thetas = np.asarray(thetas_list, dtype=np.float64)
    g = int(thetas.size)
    return float(math.sqrt(((g - 1) / g) * float(np.sum((thetas - float(np.mean(thetas))) ** 2)))), None


def _draw_perm(
    n: int,
    null_method: str,
    group_indices: list[np.ndarray] | None,
    gen: np.random.Generator,
) -> np.ndarray:
    if group_indices is None:
        if null_method == "row_shuffle":
            return gen.permutation(n)
        shift = int(gen.integers(1, n))
        return np.roll(np.arange(n, dtype=np.int64), shift)
    perm = np.arange(n, dtype=np.int64)
    for g_idx in group_indices:
        if g_idx.size < 2:
            continue
        if null_method == "row_shuffle":
            perm[g_idx] = g_idx[gen.permutation(g_idx.size)]
        else:
            shift = int(gen.integers(1, g_idx.size))
            perm[g_idx] = np.roll(g_idx, shift)
    return perm


def _run_cka_surrogates(
    a_mat: np.ndarray,
    b_mat: np.ndarray,
    *,
    denom: float,
    obs_cka: float,
    unbiased: bool,
    null_method: str,
    n_surr: int,
    group_codes: np.ndarray | None,
    gen: np.random.Generator,
) -> tuple[float | None, float | None, float | None, float | None, int, bool]:
    """Run fixed-denominator within-group kernel permutation surrogates."""
    within_group = group_codes is not None
    if n_surr <= 0:
        return None, None, None, None, 0, within_group
    n = int(a_mat.shape[0])
    group_indices = (
        [np.flatnonzero(group_codes == g) for g in np.unique(group_codes)]
        if group_codes is not None
        else None
    )
    sa = np.sum(a_mat, axis=1) if unbiased else None
    big_s_term = (
        (float(np.sum(sa)) * float(np.sum(b_mat))) / ((n - 1) * (n - 2)) if unbiased else 0.0
    )
    sb_orig = np.sum(b_mat, axis=1) if unbiased else None
    draws = np.empty(n_surr, dtype=np.float64)
    for i in range(n_surr):
        perm = _draw_perm(n, null_method, group_indices, gen)
        bp = b_mat[np.ix_(perm, perm)]
        if unbiased:
            tr_ab = float(np.sum(a_mat * bp))
            dot_ab = float(np.dot(sa, sb_orig[perm]))
            hsic = (tr_ab + big_s_term - (2.0 * dot_ab) / (n - 2)) / (n * (n - 3))
        else:
            hsic = float(np.sum(a_mat * bp) / ((n - 1) * (n - 1)))
        draws[i] = hsic / denom

    fin = draws[np.isfinite(draws)]
    n_valid = int(fin.size)
    if n_valid == 0:
        return None, None, None, None, 0, within_group
    mu = float(np.mean(fin))
    if n_valid >= 2 and not is_constant(fin):
        sd = float(np.std(fin, ddof=1))
        z_val = float((obs_cka - mu) / sd) if sd > 0.0 else math.nan
    else:
        sd = math.nan
        z_val = math.nan
    cnt = _count_at_least_as_extreme(fin, obs_cka, "greater")
    p_val = float(_p_from_count(cnt, n_valid, "greater"))
    return p_val, z_val, mu, sd, n_valid, within_group


def _degenerate_cka_result(
    cfg: dict[str, Any],
    *,
    reason: str,
    seed_entropy: int,
    checked_class: str | None,
    cka_biased: float = math.nan,
    hsic_xy: float = math.nan,
    hsic_xx: float = math.nan,
    hsic_yy: float = math.nan,
    sig_xs: float | None = None,
    sig_ys: float | None = None,
    sig_xo: float | None = None,
    sig_yo: float | None = None,
) -> dict[str, Any]:
    return {
        "cka": math.nan,
        "cka_biased": cka_biased,
        "hsic_xy": hsic_xy,
        "hsic_xx": hsic_xx,
        "hsic_yy": hsic_yy,
        "jackknife_se": None,
        "p_value": None,
        "z_score": None,
        "surrogate_mean": None,
        "surrogate_std": None,
        "kernel": str(cfg["kernel"]),
        "unbiased": bool(cfg["unbiased"]),
        "n_samples": int(cfg["n_samples"]),
        "n_features_x": int(cfg["n_fx"]),
        "n_features_y": int(cfg["n_fy"]),
        "is_degenerate": True,
        "seed_entropy": int(seed_entropy),
        "params": {
            "kernel": str(cfg["kernel"]),
            "rbf_sigma_scale": float(cfg["rbf_sigma_scale"]),
            "unbiased": bool(cfg["unbiased"]),
            "jackknife": bool(cfg["jackknife"]),
            "null_method": str(cfg["null_method"]),
            "n_surrogates": int(cfg["n_surrogates"]),
            "surrogate_scheme": str(cfg["null_method"]),
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": reason,
            "n_valid_surrogates": 0,
            "within_group_surrogates": cfg["group_codes"] is not None,
            "jackknife_skipped_reason": None,
            "sigma_x_scaled": sig_xs,
            "sigma_y_scaled": sig_ys,
            "sigma_x": sig_xo,
            "sigma_y": sig_yo,
        },
    }


def _compute_cka(
    cfg: dict[str, Any],
    *,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: str | None,
) -> dict[str, Any]:
    """Run linear or RBF CKA, comparator, jackknife SE, and surrogate inference."""
    x_pack = _center_frob_scale_2d(cfg["x_arr"])
    y_pack = _center_frob_scale_2d(cfg["y_arr"])
    if x_pack is None or y_pack is None:
        return _degenerate_cka_result(
            cfg, reason="constant_representation", seed_entropy=seed_entropy,
            checked_class=checked_class,
        )

    x_unit, log_sx = x_pack
    y_unit, log_sy = y_pack
    kernel = str(cfg["kernel"])
    sigma_scale = float(cfg["rbf_sigma_scale"])
    unbiased = bool(cfg["unbiased"])

    k_mat, sig_xs, sig_xo = _build_kernel(x_unit, log_sx, kernel, sigma_scale)
    l_mat, sig_ys, sig_yo = _build_kernel(y_unit, log_sy, kernel, sigma_scale)

    kc = _double_center(k_mat)
    lc = _double_center(l_mat)
    b_xy = _hsic_biased_from_centered(kc, lc)
    b_xx = _hsic_biased_from_centered(kc, kc)
    b_yy = _hsic_biased_from_centered(lc, lc)
    cka_biased = (
        float(b_xy / (math.sqrt(b_xx) * math.sqrt(b_yy)))
        if (b_xx > 0.0 and b_yy > 0.0 and math.isfinite(b_xx) and math.isfinite(b_yy))
        else math.nan
    )

    if unbiased:
        kt = k_mat.copy()
        lt = l_mat.copy()
        np.fill_diagonal(kt, 0.0)
        np.fill_diagonal(lt, 0.0)
        h_xy = _hsic_unbiased_from_tilde(kt, lt)
        h_xx = _hsic_unbiased_from_tilde(kt, kt)
        h_yy = _hsic_unbiased_from_tilde(lt, lt)
        a_surr, b_surr = kt, lt
    else:
        h_xy, h_xx, h_yy = b_xy, b_xx, b_yy
        a_surr, b_surr = kc, lc

    if h_xx <= 0.0 or h_yy <= 0.0 or not (math.isfinite(h_xx) and math.isfinite(h_yy)):
        return _degenerate_cka_result(
            cfg, reason="nonpositive_self_hsic", seed_entropy=seed_entropy,
            checked_class=checked_class, cka_biased=cka_biased,
            hsic_xy=h_xy, hsic_xx=h_xx, hsic_yy=h_yy,
            sig_xs=sig_xs, sig_ys=sig_ys, sig_xo=sig_xo, sig_yo=sig_yo,
        )

    denom = math.sqrt(h_xx) * math.sqrt(h_yy)
    cka_val = float(h_xy / denom)

    jk_se: float | None = None
    jk_skip: str | None = None
    if bool(cfg["jackknife"]):
        jk_se, jk_skip = _compute_jackknife_se(
            k_mat, l_mat, unbiased=unbiased, group_codes=cfg["group_codes"]
        )

    p_val, z_val, s_mu, s_sd, n_valid_s, within_group = _run_cka_surrogates(
        a_surr, b_surr, denom=denom, obs_cka=cka_val, unbiased=unbiased,
        null_method=str(cfg["null_method"]), n_surr=int(cfg["n_surrogates"]),
        group_codes=cfg["group_codes"], gen=gen,
    )

    return {
        "cka": cka_val,
        "cka_biased": cka_biased,
        "hsic_xy": h_xy,
        "hsic_xx": h_xx,
        "hsic_yy": h_yy,
        "jackknife_se": jk_se,
        "p_value": p_val,
        "z_score": z_val,
        "surrogate_mean": s_mu,
        "surrogate_std": s_sd,
        "kernel": kernel,
        "unbiased": unbiased,
        "n_samples": int(cfg["n_samples"]),
        "n_features_x": int(cfg["n_fx"]),
        "n_features_y": int(cfg["n_fy"]),
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": {
            "kernel": kernel,
            "rbf_sigma_scale": sigma_scale,
            "unbiased": unbiased,
            "jackknife": bool(cfg["jackknife"]),
            "null_method": str(cfg["null_method"]),
            "n_surrogates": int(cfg["n_surrogates"]),
            "surrogate_scheme": str(cfg["null_method"]),
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": None,
            "n_valid_surrogates": n_valid_s,
            "within_group_surrogates": within_group,
            "jackknife_skipped_reason": jk_skip,
            "sigma_x_scaled": sig_xs,
            "sigma_y_scaled": sig_ys,
            "sigma_x": sig_xo,
            "sigma_y": sig_yo,
        },
    }
