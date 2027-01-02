"""Bias-corrected linear Fisher information and differential-correlation geometry.

Implements the exact two-sample bias-corrected linear Fisher information
estimator and analytical variance (Kanitscheider et al., 2015), independent-
noise (shuffled) comparator, differential-correlation eigenmode decomposition
(Moreno-Bote et al., 2014), optional correlation-standardized Ledoit-Wolf
shrinkage (Ledoit & Wolf, 2004), subpopulation scaling curves, and exact
trial-label permutation inference (Phipson & Smyth, 2010).

References:
    Kanitscheider, I., Coen-Cagli, R., Kohn, A., & Pouget, A. (2015). Measuring
    Fisher information accurately in correlated neural populations. *PLoS
    Computational Biology*, 11(6), e1004218.
    doi:10.1371/journal.pcbi.1004218

    Moreno-Bote, R., Beck, J., Kanitscheider, I., Pitkow, X., Latham, P., &
    Pouget, A. (2014). Information-limiting correlations. *Nature
    Neuroscience*, 17(10), 1410-1417. doi:10.1038/nn.3807

    Ledoit, O., & Wolf, M. (2004). A well-conditioned estimator for
    large-dimensional covariance matrices. *Journal of Multivariate Analysis*,
    88(2), 365-411. doi:10.1016/S0047-259X(03)00096-4

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.stats import norm

from ._crossnobis import (
    _contains_masked_element,
    _ledoit_wolf_corr_lambda,
    _validate_labels_1d,
)
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant
from .connectivity._cca import _check_nonbool_int
from .permutation import _count_at_least_as_extreme, _p_from_count

__all__ = [
    "_compute_fisher_information",
    "_validate_fisher_inputs",
]

_SINGULAR_RTOL = 1e-12


def _check_finite_float(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    return out


def _validate_x(X: Any, func_name: str) -> np.ndarray:
    if (
        isinstance(X, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(X)
        or _is_dataframe_like(X)
    ):
        raise ValueError(
            f"{func_name}: X must be a 2-D real numeric array; got {type(X).__name__}."
        )
    if _contains_bool_element(X):
        raise ValueError(f"{func_name}: X must be real numeric, not boolean.")
    arr = np.asarray(X)
    if arr.ndim != 2:
        raise ValueError(
            f"{func_name}: X must be 2-D (n_trials, n_features); got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: X must be real numeric; got dtype {arr.dtype}.")
    out = np.asarray(arr, dtype=np.float64)
    if out.shape[0] < 4 or out.shape[1] < 1:
        raise ValueError(
            f"{func_name}: X requires n_trials >= 4 and n_features >= 1; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: X contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    return out


def _validate_fisher_inputs(X: Any, labels: Any, func_name: str) -> tuple[np.ndarray, np.ndarray]:
    """Validate ``X`` and binary ``labels`` cleanly before RNG draws."""
    x_arr = _validate_x(X, func_name)
    n_trials = int(x_arr.shape[0])
    # Reject complex / pd.NA / masked / bool / bytes / uncomparable labels with ValueError.
    if isinstance(labels, np.ndarray) and np.iscomplexobj(labels):
        raise ValueError(f"{func_name}: labels must not be complex.")
    unique_vals, codes = _validate_labels_1d(labels, n_trials, "labels", func_name)
    if any(isinstance(v, complex) for v in unique_vals):
        raise ValueError(f"{func_name}: labels must not be complex.")
    if len(unique_vals) != 2:
        raise ValueError(
            f"{func_name}: labels must contain exactly 2 distinct classes; "
            f"got {len(unique_vals)}."
        )
    return x_arr, codes.astype(np.int64)


def _parse_shrinkage(shrinkage: Any, func_name: str) -> tuple[str, float]:
    if isinstance(shrinkage, str):
        if shrinkage in ("none", "ledoit_wolf"):
            return shrinkage, 0.0
        raise ValueError(
            f"{func_name}: shrinkage must be 'none', 'ledoit_wolf', or a float in [0, 1]; "
            f"got {shrinkage!r}."
        )
    if isinstance(shrinkage, (bool, np.bool_)) or not isinstance(
        shrinkage, (int, float, np.integer, np.floating)
    ):
        raise ValueError(
            f"{func_name}: shrinkage must be 'none', 'ledoit_wolf', or a float in [0, 1]; "
            f"got {shrinkage!r}."
        )
    val = float(shrinkage)
    if not math.isfinite(val) or val < 0.0 or val > 1.0:
        raise ValueError(
            f"{func_name}: numeric shrinkage must lie in [0.0, 1.0]; got {val!r}."
        )
    return ("none" if val == 0.0 else "fixed"), val


def _parse_subset_sizes(
    subset_sizes: Any,
    p_active: int,
    n_total: int,
    shrink_mode: str,
    func_name: str,
    *,
    check_upper: bool = True,
) -> list[int] | None:
    if subset_sizes is None:
        return None
    if isinstance(subset_sizes, np.ndarray):
        if subset_sizes.ndim != 1:
            raise ValueError(
                f"{func_name}: subset_sizes array must be 1-D; got shape {subset_sizes.shape}."
            )
        seq: Sequence[Any] = subset_sizes.tolist()
    elif isinstance(subset_sizes, (str, bytes)) or not isinstance(subset_sizes, Sequence):
        raise ValueError(
            f"{func_name}: subset_sizes must be None or a non-empty sequence of ints; "
            f"got {type(subset_sizes).__name__}."
        )
    else:
        seq = subset_sizes
    if len(seq) == 0:
        raise ValueError(f"{func_name}: subset_sizes sequence must be non-empty.")
    vals: list[int] = []
    for item in seq:
        m = _check_nonbool_int(item, "subset_sizes element", 1, func_name)
        if check_upper and m > p_active:
            raise ValueError(
                f"{func_name}: subset size {m} exceeds active feature count {p_active}."
            )
        if check_upper and shrink_mode == "none" and n_total < m + 4:
            raise ValueError(
                f"{func_name}: unregularized subset size {m} requires n_trials >= {m + 4}; "
                f"got {n_total} (use shrinkage='ledoit_wolf')."
            )
        if m not in vals:
            vals.append(m)
    return sorted(vals)


def _rescale_eigenvalues_safe(eigvals_u: np.ndarray, g_max: float) -> np.ndarray:
    """Rescale eigenvalues of ``S_u`` back to input units without premature overflow or NaN."""
    out = np.zeros_like(eigvals_u, dtype=np.float64)
    pos = eigvals_u > 0.0
    if not np.any(pos) or g_max <= 0.0:
        return out
    log_g2 = 2.0 * math.log(g_max)
    vals = eigvals_u[pos]
    with np.errstate(over="ignore", under="ignore"):
        scaled = np.exp(np.log(vals) + log_g2)
    out[pos] = scaled
    return out


def _pooled_stats_from_split(
    x0_col: np.ndarray,
    x1_col: np.ndarray,
    col_scales: np.ndarray,
    delta_s: float,
    inv_ds2: float,
    shrink_mode: str,
    fixed_alpha: float,
    ci_level: float,
    compute_geom: bool,
) -> dict[str, Any]:
    """Compute Fisher info in per-feature correlation space (scale-invariant).

    ``x0_col`` and ``x1_col`` are pre-scaled per column to ``[-1, 1]`` by
    ``col_scales``. Input-unit eigenmode outputs use a separate global scale
    when ``compute_geom=True``.
    """
    n0 = int(x0_col.shape[0])
    n1 = int(x1_col.shape[0])
    p = int(x0_col.shape[1])
    nu = n0 + n1 - 2
    cn = (1.0 / n0) + (1.0 / n1)

    # Anchor constant-within-class columns to eliminate IEEE-754 mean() residue (e.g. 0.3/0.7).
    c0 = np.asarray(is_constant(x0_col, axis=0), dtype=bool)
    c1 = np.asarray(is_constant(x1_col, axis=0), dtype=bool)
    mu0 = np.where(c0, x0_col[0], np.mean(x0_col, axis=0))
    mu1 = np.where(c1, x1_col[0], np.mean(x1_col, axis=0))
    dmu = mu1 - mu0
    r0 = np.where(c0[None, :], 0.0, x0_col - mu0[None, :])
    r1 = np.where(c1[None, :], 0.0, x1_col - mu1[None, :])

    s_mat = (r0.T @ r0 + r1.T @ r1) / float(nu)
    s_diag = np.diag(s_mat)
    if np.any(s_diag <= 0.0) or not np.all(np.isfinite(s_diag)):
        return {"singular": True}

    std_vec = np.sqrt(s_diag)
    dmu_std = dmu / std_vec
    corr_mat = s_mat / np.outer(std_vec, std_vec)
    corr_mat = 0.5 * (corr_mat + corr_mat.T)
    np.fill_diagonal(corr_mat, 1.0)

    # Exact shuffled (independent-noise) bias-corrected estimator (defined only for nu > 2).
    if nu > 2:
        i_shuf_raw = float(np.sum(dmu_std * dmu_std))
        i_shuf = ((float(nu - 2) / float(nu)) * i_shuf_raw - cn * float(p)) * inv_ds2
    else:
        i_shuf = float("nan")

    if shrink_mode == "none":
        lam = 0.0
        r_used = corr_mat
        is_bc = True
    else:
        if shrink_mode == "ledoit_wolf":
            z_e = np.vstack([r0, r1]) / std_vec[None, :]
            cell_sizes = np.concatenate([np.full(n0, n0), np.full(n1, n1)])
            lam = _ledoit_wolf_corr_lambda(z_e, corr_mat, cell_sizes, nu)
        else:
            lam = fixed_alpha
        r_used = (1.0 - lam) * corr_mat + lam * np.eye(p, dtype=np.float64)
        is_bc = False

    eigvals_r, eigvecs_r = np.linalg.eigh(r_used)
    max_eig_r = float(eigvals_r[-1])
    if not math.isfinite(max_eig_r) or max_eig_r <= 0.0:
        return {"singular": True}
    # Reject numerically singular R_used across ALL modes (including shrinkage='ledoit_wolf'
    # when lam == 0.0) instead of clamping nullspace eigenvalues.
    if float(eigvals_r[0]) <= _SINGULAR_RTOL * max_eig_r:
        return {"singular": True}

    proj_r = eigvecs_r.T @ dmu_std
    quad = float(np.sum((proj_r * proj_r) / eigvals_r))
    i_naive = quad * inv_ds2

    if is_bc:
        i_est = ((float(nu - p - 1) / float(nu)) * i_naive) - (cn * float(p) * inv_ds2)
        if nu > p + 3:
            i_pos = max(0.0, i_est)
            bias_term = cn * float(p) * inv_ds2
            var_est = (2.0 / float(nu - p - 3)) * (
                (bias_term + i_pos) ** 2
                + (bias_term + 2.0 * i_pos) * (cn * inv_ds2) * float(nu - p - 1)
            )
            se: float | None = float(math.sqrt(max(0.0, var_est)))
            z_crit = float(norm.ppf(0.5 * (1.0 + ci_level)))
            ci: tuple[float, float] | None = (i_est - z_crit * se, i_est + z_crit * se)
        else:
            se = None
            ci = None
    else:
        i_est = i_naive
        se = None
        ci = None

    ratio = float(i_est / i_shuf) if (math.isfinite(i_shuf) and i_shuf > 0.0) else float("nan")
    out: dict[str, Any] = {
        "singular": False,
        "fisher_info": float(i_est),
        "fisher_info_naive": float(i_naive),
        "fisher_info_shuffled": float(i_shuf),
        "correlation_ratio": ratio,
        "analytical_se": se,
        "analytical_ci": ci,
        "is_bias_corrected": is_bc,
        "shrinkage_intensity": float(lam),
    }

    if compute_geom:
        # Compute input-unit noise covariance eigenmodes safely using global max scaling.
        g_max = float(np.max(col_scales))
        scale_rel = col_scales / g_max
        std_g = std_vec * scale_rel
        dmu_g = dmu * scale_rel
        s_g = r_used * np.outer(std_g, std_g)
        eigvals_g, eigvecs_g = np.linalg.eigh(s_g)
        eigvals_desc = np.maximum(0.0, eigvals_g[::-1].copy())
        proj_desc = eigvecs_g.T @ dmu_g
        proj_desc = proj_desc[::-1]
        dmu_norm = float(np.linalg.norm(dmu_g))
        cosines = (
            np.abs(proj_desc) / dmu_norm
            if dmu_norm > 0.0
            else np.zeros(p, dtype=np.float64)
        )
        max_eg = float(eigvals_desc[0]) if eigvals_desc.size > 0 else 0.0
        pos_mode = eigvals_desc > _SINGULAR_RTOL * max_eg if max_eg > 0.0 else np.zeros(p, dtype=bool)
        info_modes = np.zeros(p, dtype=np.float64)
        if np.any(pos_mode):
            info_modes[pos_mode] = (
                (proj_desc[pos_mode] * proj_desc[pos_mode]) / eigvals_desc[pos_mode]
            ) * inv_ds2
        out["noise_eigenvalues"] = _rescale_eigenvalues_safe(eigvals_desc, g_max)
        out["signal_noise_cosines"] = cosines
        out["info_per_noise_mode"] = info_modes
    return out


def _empty_result(
    *,
    n_trials: int,
    n0: int,
    n1: int,
    n_features: int,
    n_active: int,
    n_perms: int,
    is_bc: bool,
    lam: float,
    seed_entropy: int,
    params: dict[str, Any],
    diagnostics: dict[str, Any],
) -> dict[str, Any]:
    return {
        "fisher_info": float("nan"),
        "fisher_info_naive": float("nan"),
        "fisher_info_shuffled": float("nan"),
        "correlation_ratio": float("nan"),
        "analytical_se": None,
        "analytical_ci": None,
        "noise_eigenvalues": np.empty(0, dtype=np.float64),
        "signal_noise_cosines": np.empty(0, dtype=np.float64),
        "info_per_noise_mode": np.empty(0, dtype=np.float64),
        "scaling_curve": None,
        "p_value": None if n_perms == 0 else float("nan"),
        "p_value_shuffled": None if n_perms == 0 else float("nan"),
        "is_bias_corrected": is_bc,
        "shrinkage_intensity": lam,
        "n_trials": n_trials,
        "n0": n0,
        "n1": n1,
        "n_features": n_features,
        "n_active_features": n_active,
        "n_permutations": n_perms,
        "is_degenerate": True,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": diagnostics,
    }


def _compute_scaling_curve(
    x0_col: np.ndarray,
    x1_col: np.ndarray,
    col_scales: np.ndarray,
    parsed_subsets: list[int],
    n_subsets: int,
    core: dict[str, Any],
    ds_f: float,
    inv_ds2: float,
    shrink_mode: str,
    fixed_alpha: float,
    ci_f: float,
    gen: np.random.Generator,
) -> dict[int, dict[str, float]]:
    n_active = int(x0_col.shape[1])
    scaling_curve: dict[int, dict[str, float]] = {}
    for m in parsed_subsets:
        if m == n_active:
            scaling_curve[int(m)] = {
                "mean_fisher_info": core["fisher_info"],
                "sem_fisher_info": 0.0,
                "mean_shuffled": core["fisher_info_shuffled"],
                "sem_shuffled": 0.0,
                "mean_ratio": core["correlation_ratio"],
            }
            continue
        fi_vals = np.full(n_subsets, np.nan, dtype=np.float64)
        sh_vals = np.full(n_subsets, np.nan, dtype=np.float64)
        rt_vals = np.full(n_subsets, np.nan, dtype=np.float64)
        for s_idx in range(n_subsets):
            cols = gen.choice(n_active, size=m, replace=False)
            sub = _pooled_stats_from_split(
                x0_col[:, cols],
                x1_col[:, cols],
                col_scales[cols],
                ds_f,
                inv_ds2,
                shrink_mode,
                fixed_alpha,
                ci_f,
                False,
            )
            if not sub["singular"]:
                fi_vals[s_idx] = sub["fisher_info"]
                sh_vals[s_idx] = sub["fisher_info_shuffled"]
                rt_vals[s_idx] = sub["correlation_ratio"]
        fin_f = fi_vals[np.isfinite(fi_vals)]
        fin_s = sh_vals[np.isfinite(sh_vals)]
        fin_r = rt_vals[np.isfinite(rt_vals)]
        scaling_curve[int(m)] = {
            "mean_fisher_info": float(np.mean(fin_f)) if fin_f.size > 0 else float("nan"),
            "sem_fisher_info": (
                float(np.std(fin_f, ddof=1) / math.sqrt(fin_f.size))
                if fin_f.size >= 2
                else float("nan")
            ),
            "mean_shuffled": float(np.mean(fin_s)) if fin_s.size > 0 else float("nan"),
            "sem_shuffled": (
                float(np.std(fin_s, ddof=1) / math.sqrt(fin_s.size))
                if fin_s.size >= 2
                else float("nan")
            ),
            "mean_ratio": float(np.mean(fin_r)) if fin_r.size > 0 else float("nan"),
        }
    return scaling_curve


def _run_permutations(
    x_col: np.ndarray,
    col_scales: np.ndarray,
    y_bin: np.ndarray,
    core: dict[str, Any],
    n_perm: int,
    ds_f: float,
    inv_ds2: float,
    shrink_mode: str,
    fixed_alpha: float,
    ci_f: float,
    gen: np.random.Generator,
) -> tuple[float, float, int, int]:
    n_trials = int(x_col.shape[0])
    null_fi = np.full(n_perm, np.nan, dtype=np.float64)
    null_sh = np.full(n_perm, np.nan, dtype=np.float64)
    for b in range(n_perm):
        perm = gen.permutation(n_trials)
        m0_p = y_bin[perm] == 0
        x0_p = x_col[m0_p]
        x1_p = x_col[~m0_p]
        c0_p = np.asarray(is_constant(x0_p, axis=0), dtype=bool)
        c1_p = np.asarray(is_constant(x1_p, axis=0), dtype=bool)
        if np.any(c0_p & c1_p):
            continue
        rp = _pooled_stats_from_split(
            x0_p, x1_p, col_scales, ds_f, inv_ds2, shrink_mode, fixed_alpha, ci_f, False
        )
        if not rp["singular"]:
            null_fi[b] = rp["fisher_info"]
            null_sh[b] = rp["fisher_info_shuffled"]
    fin_nf = null_fi[np.isfinite(null_fi)]
    fin_ns = null_sh[np.isfinite(null_sh)]
    n_valid = int(fin_nf.size)
    n_skipped = int(n_perm - n_valid)
    p_val = (
        float(_p_from_count(_count_at_least_as_extreme(fin_nf, core["fisher_info"], "greater"), n_valid, "greater"))
        if n_valid > 0 and math.isfinite(core["fisher_info"])
        else float("nan")
    )
    p_val_shuf = (
        float(_p_from_count(_count_at_least_as_extreme(fin_ns, core["fisher_info_shuffled"], "greater"), int(fin_ns.size), "greater"))
        if fin_ns.size > 0 and math.isfinite(core["fisher_info_shuffled"])
        else float("nan")
    )
    return p_val, p_val_shuf, n_valid, n_skipped


def _compute_fisher_information(
    x_arr: np.ndarray,
    y_bin: np.ndarray,
    *,
    delta_s: float,
    shrinkage: Any,
    subset_sizes: Any,
    n_subsets: int,
    n_permutations: int,
    ci_level: float,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: Any,
) -> dict[str, Any]:
    func_name = "fisher_information"
    n_trials, n_features = int(x_arr.shape[0]), int(x_arr.shape[1])

    ds_f = _check_finite_float(delta_s, "delta_s", func_name)
    if ds_f <= 0.0:
        raise ValueError(f"{func_name}: delta_s must be > 0; got {ds_f}.")
    with np.errstate(over="ignore", under="ignore"):
        ds2 = ds_f * ds_f
        inv_ds2 = 1.0 / ds2 if ds2 != 0.0 else math.inf
    if ds2 == 0.0 or not math.isfinite(ds2) or not math.isfinite(inv_ds2):
        raise ValueError(
            f"{func_name}: delta_s ({ds_f!r}) underflows or overflows delta_s**2 in float64."
        )

    ci_f = _check_finite_float(ci_level, "ci_level", func_name)
    if not (0.0 < ci_f < 1.0):
        raise ValueError(f"{func_name}: ci_level must lie in (0, 1); got {ci_f}.")
    n_sub = _check_nonbool_int(n_subsets, "n_subsets", 1, func_name)
    n_perm = _check_nonbool_int(n_permutations, "n_permutations", 0, func_name)
    shrink_mode, fixed_alpha = _parse_shrinkage(shrinkage, func_name)

    mask0 = y_bin == 0
    mask1 = ~mask0
    n0 = int(np.sum(mask0))
    n1 = int(np.sum(mask1))
    if n0 < 2 or n1 < 2:
        raise ValueError(
            f"{func_name}: each class requires at least 2 trials; got n0={n0}, n1={n1}."
        )

    # Validate subset_sizes syntax eagerly before any degenerate early return.
    _parse_subset_sizes(subset_sizes, n_features, n0 + n1, shrink_mode, func_name, check_upper=False)

    # Per-feature max-abs scaling preserves arbitrary cross-feature scale ratios (e.g. 1e-200
    # beside 1e200) without underflow or overflow.
    col_max = np.max(np.abs(x_arr), axis=0)
    nonzero_col = col_max > 0.0
    c0_all = np.ones(n_features, dtype=bool)
    c1_all = np.ones(n_features, dtype=bool)
    noiseless_sep = np.zeros(n_features, dtype=bool)
    if np.any(nonzero_col):
        x_nz = x_arr[:, nonzero_col] / col_max[nonzero_col][None, :]
        c0_nz = np.asarray(is_constant(x_nz[mask0], axis=0), dtype=bool)
        c1_nz = np.asarray(is_constant(x_nz[mask1], axis=0), dtype=bool)
        c0_all[nonzero_col] = c0_nz
        c1_all[nonzero_col] = c1_nz
        both_c = c0_nz & c1_nz
        if np.any(both_c):
            sep_nz = x_nz[mask0, :][0, both_c] != x_nz[mask1, :][0, both_c]
            nz_idx = np.flatnonzero(nonzero_col)[both_c]
            noiseless_sep[nz_idx] = sep_nz

    active_mask = ~(c0_all & c1_all)
    n_active = int(np.sum(active_mask))
    params: dict[str, Any] = {
        "delta_s": ds_f,
        "shrinkage": shrinkage if isinstance(shrinkage, str) else fixed_alpha,
        "shrinkage_mode": shrink_mode,
        "n_subsets": n_sub,
        "n_permutations": n_perm,
        "ci_level": ci_f,
        "scheme": "trial_label_shuffle" if n_perm > 0 else "none",
        "surrogate_scheme": "trial_label_shuffle" if n_perm > 0 else "none",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "active_features": n_active,
        "inactive_features": int(n_features - n_active),
        "active_mask": active_mask.tolist(),
        "dof": int(n0 + n1 - 2),
        "n_valid_permutations": 0,
        "n_skipped_permutations": 0,
        "reason": None,
    }

    if np.any(noiseless_sep):
        diagnostics["reason"] = "noiseless_separation"
        diagnostics["noiseless_separation_features"] = np.flatnonzero(noiseless_sep).tolist()
        return _empty_result(
            n_trials=n_trials,
            n0=n0,
            n1=n1,
            n_features=n_features,
            n_active=n_active,
            n_perms=n_perm,
            is_bc=(shrink_mode == "none"),
            lam=fixed_alpha,
            seed_entropy=seed_entropy,
            params=params,
            diagnostics=diagnostics,
        )

    if n_active == 0:
        diagnostics["reason"] = "zero_within_class_variance"
        return _empty_result(
            n_trials=n_trials,
            n0=n0,
            n1=n1,
            n_features=n_features,
            n_active=0,
            n_perms=n_perm,
            is_bc=(shrink_mode == "none"),
            lam=fixed_alpha,
            seed_entropy=seed_entropy,
            params=params,
            diagnostics=diagnostics,
        )

    if shrink_mode == "none" and (n0 + n1) < n_active + 4:
        raise ValueError(
            f"{func_name}: unregularized Fisher information with {n_active} active feature(s) "
            f"requires n_trials >= {n_active + 4}; got {n0 + n1}. "
            "Pass shrinkage='ledoit_wolf' or reduce features."
        )

    parsed_subsets = _parse_subset_sizes(subset_sizes, n_active, n0 + n1, shrink_mode, func_name)
    params["subset_sizes"] = parsed_subsets

    col_scales = col_max[active_mask]
    x_col = x_arr[:, active_mask] / col_scales[None, :]
    x0_col = x_col[mask0]
    x1_col = x_col[mask1]

    core = _pooled_stats_from_split(
        x0_col, x1_col, col_scales, ds_f, inv_ds2, shrink_mode, fixed_alpha, ci_f, True
    )
    if core["singular"]:
        diagnostics["reason"] = "singular_covariance"
        return _empty_result(
            n_trials=n_trials,
            n0=n0,
            n1=n1,
            n_features=n_features,
            n_active=n_active,
            n_perms=n_perm,
            is_bc=(shrink_mode == "none"),
            lam=fixed_alpha,
            seed_entropy=seed_entropy,
            params=params,
            diagnostics=diagnostics,
        )

    scaling_curve = (
        _compute_scaling_curve(
            x0_col, x1_col, col_scales, parsed_subsets, n_sub, core, ds_f, inv_ds2,
            shrink_mode, fixed_alpha, ci_f, gen,
        )
        if parsed_subsets is not None
        else None
    )

    p_val: float | None = None
    p_val_shuf: float | None = None
    if n_perm > 0:
        p_val, p_val_shuf, n_valid_p, n_skip_p = _run_permutations(
            x_col, col_scales, y_bin, core, n_perm, ds_f, inv_ds2,
            shrink_mode, fixed_alpha, ci_f, gen,
        )
        diagnostics["n_valid_permutations"] = n_valid_p
        diagnostics["n_skipped_permutations"] = n_skip_p

    return {
        "fisher_info": core["fisher_info"],
        "fisher_info_naive": core["fisher_info_naive"],
        "fisher_info_shuffled": core["fisher_info_shuffled"],
        "correlation_ratio": core["correlation_ratio"],
        "analytical_se": core["analytical_se"],
        "analytical_ci": core["analytical_ci"],
        "noise_eigenvalues": core["noise_eigenvalues"],
        "signal_noise_cosines": core["signal_noise_cosines"],
        "info_per_noise_mode": core["info_per_noise_mode"],
        "scaling_curve": scaling_curve,
        "p_value": p_val,
        "p_value_shuffled": p_val_shuf,
        "is_bias_corrected": core["is_bias_corrected"],
        "shrinkage_intensity": core["shrinkage_intensity"],
        "n_trials": n_trials,
        "n0": n0,
        "n1": n1,
        "n_features": n_features,
        "n_active_features": n_active,
        "n_permutations": n_perm,
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": diagnostics,
    }
