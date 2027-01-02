"""Regularized cross-validated Multiset Canonical Correlation Analysis (MCCA).

Generalizes bivariate :func:`jnwb.canonical_correlation` to ``M >= 2``
simultaneous multivariate populations/views via regularized MAXVAR Generalized
CCA (Kettenring, 1971; Vinod, 1976; Hardoon et al., 2004).

Given ``M`` preprocessed view matrices ``X_m`` of shape ``(n_obs, p_m)``,
thin SVDs ``X_m = U_m diag(s_m) V_m^T`` yield regularized whitened bases
``Q_m = U_m diag(s_m / sqrt(s_m^2 + lam_m))`` with scale-invariant relative
ridge penalty ``lam_m = alpha * sum(s_m^2) / p_m``. The thin SVD of
``Q = [Q_1, ..., Q_M] = U_Q diag(gamma) V_Q^T`` gives the MAXVAR eigenvalues
``mu_k = gamma_k^2`` in ``[0, M]``, group consensus variates ``G = U_Q[:, :K]``,
and view projection weights ``W_m = V_m diag(s_m / (s_m^2 + lam_m)) U_m^T G``.

References:
    Kettenring, J. R. (1971). Canonical analysis of several sets of variables.
    *Biometrika*, 58(3), 433-451. doi:10.1093/biomet/58.3.433

    Vinod, H. D. (1976). Canonical ridge and econometrics of joint production.
    *Journal of Econometrics*, 4(2), 147-166.
    doi:10.1016/0304-4076(76)90010-5

    Hardoon, D. R., Szedmák, S., & Shawe-Taylor, J. (2004). Canonical
    correlation analysis: An overview with application to learning methods.
    *Neural Computation*, 16(12), 2639-2664. doi:10.1162/0899766042321814

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585

    Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate:
    a practical and powerful approach to multiple testing. *Journal of the Royal
    Statistical Society Series B*, 57(1), 289-300.
    doi:10.1111/j.2517-6161.1995.tb02031.x
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ..statistics import fdr_correct
from ._cca import (
    _DEFAULT_CCA_RIDGE_GRID,
    _TINY,
    _check_nonbool_int,
    _check_nonneg_real_scalar,
    _fallback_ridge,
    _make_inner_folds,
    _median_ridge,
    _orthonormalize_weights,
    _preprocess_view,
    _validate_cca_groups,
    _validate_cca_matrix,
    _validate_cca_ridge_grid,
)
from ._subspace import (
    _VALID_SURROGATE_METHODS,
    _make_folds,
    _permute_source,
)

__all__ = [
    "MultisetCCAResult",
    "multiset_cca",
]

_SV_ZERO_REL = 1e-12


@dataclass
class MultisetCCAResult(DictAccessMixin):
    """Structured result of :func:`multiset_cca`.

    Attributes:
        cv_correlations: Observation-weighted mean held-out signed
            off-diagonal inter-view Pearson correlation per component, shape
            ``(n_components,)``.
        cv_correlations_sem: Reliability-weight SEM across CV folds, shape
            ``(n_components,)``.
        cv_correlations_per_fold: Per-fold mean held-out signed off-diagonal
            correlation, shape ``(n_folds, n_components)``.
        cv_pairwise_correlations: Observation-weighted held-out signed pairwise
            correlation matrix across views, shape
            ``(n_components, n_views, n_views)`` (diagonal ``1.0`` for active
            non-constant views, ``NaN`` for flat/degenerate views).
        train_correlations: Full-data mean off-diagonal inter-view Pearson
            correlation per component, shape ``(n_components,)``.
        train_pairwise_correlations: Full-data pairwise correlation matrix,
            shape ``(n_components, n_views, n_views)`` (diagonal ``1.0`` for
            active views, ``NaN`` for flat views).
        eigenvalues: Full-data MAXVAR eigenvalues ``mu_k`` in
            ``[0, n_active_views]``, shape ``(n_components,)``.
        normalized_shared_variance: ``(eigenvalues - 1) / (n_views - 1)``,
            which equals the exact canonical correlation ``rho_k`` when
            ``n_views == 2`` and ``ridge == 0.0``. Capped at
            ``(n_active_views - 1) / (n_views - 1)`` when views are flat, and
            may be negative under strong ``ridge > n_views - 1``.
        group_scores: Full-data unit-norm group consensus variates ``G``, shape
            ``(n_obs, n_components)``.
        view_weights: Length-``n_views`` list of canonical weight matrices
            ``(n_features_m, n_components)`` in preprocessed view space
            (``(X_m - mu_m) / view_abs_max[m]`` when ``standardize=False``;
            see ``diagnostics["view_abs_max"]``).
        view_bases: Length-``n_views`` list of canonical-order orthonormal
            bases ``(n_features_m, n_valid_m)`` (composable with
            :func:`jnwb.subspace_alignment`).
        view_scores: Length-``n_views`` list of canonical variates
            ``X_m_proc @ W_m``, shape ``(n_obs, n_components)``.
        view_loadings: Length-``n_views`` list of dimensionless Pearson
            correlations between preprocessed view features and
            ``group_scores``, shape ``(n_features_m, n_components)``
            (feature-to-consensus correlation, not within-view Haufe pattern).
        ridge_selected_per_fold: Relative ridge fraction selected inside each
            outer fold, shape ``(n_folds,)``.
        p_values: Uncorrected one-sided (``"greater"``) Phipson-Smyth global
            independence-null surrogate p-values per component (not sequential
            residual nulls given earlier components) when ``n_surrogates > 0``,
            else ``None``.
        q_values: Benjamini-Hochberg FDR-corrected q-values across finite
            global-null component p-values when ``n_surrogates > 0``, else
            ``None`` (does not test conditional sequential dimensionality).
        p_global: Max-statistic FWER p-value across finite components when
            ``n_surrogates > 0``, else ``None``.
        surrogate_mean: Mean surrogate ``cv_correlations`` per component when
            ``n_surrogates > 0``, else ``None``.
        surrogate_std: Standard deviation of surrogate ``cv_correlations`` per
            component when ``n_surrogates > 0``, else ``None``.
        n_obs: Number of observations.
        n_views: Number of input views ``M``.
        view_dims: Feature counts ``[p_0, ..., p_{M-1}]``.
        n_components: Number of extracted components.
        is_degenerate: ``True`` if fewer than 2 views have non-constant
            variance on the full data.
        seed_entropy: Integer entropy reproducing fold assignments and
            surrogates when passed back as ``rng=``.
        params: Provenance dictionary of resolved parameters.
        diagnostics: Regularization, grouping, active-view, and surrogate
            diagnostics.
    """

    cv_correlations: np.ndarray
    cv_correlations_sem: np.ndarray
    cv_correlations_per_fold: np.ndarray
    cv_pairwise_correlations: np.ndarray
    train_correlations: np.ndarray
    train_pairwise_correlations: np.ndarray
    eigenvalues: np.ndarray
    normalized_shared_variance: np.ndarray
    group_scores: np.ndarray
    view_weights: list[np.ndarray]
    view_bases: list[np.ndarray]
    view_scores: list[np.ndarray]
    view_loadings: list[np.ndarray]
    ridge_selected_per_fold: np.ndarray
    p_values: np.ndarray | None
    q_values: np.ndarray | None
    p_global: float | None
    surrogate_mean: np.ndarray | None
    surrogate_std: np.ndarray | None
    n_obs: int
    n_views: int
    view_dims: list[int]
    n_components: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "cv_correlations": np.asarray(self.cv_correlations, dtype=np.float64).tolist(),
            "cv_correlations_sem": np.asarray(
                self.cv_correlations_sem, dtype=np.float64
            ).tolist(),
            "cv_correlations_per_fold": np.asarray(
                self.cv_correlations_per_fold, dtype=np.float64
            ).tolist(),
            "cv_pairwise_correlations": np.asarray(
                self.cv_pairwise_correlations, dtype=np.float64
            ).tolist(),
            "train_correlations": np.asarray(
                self.train_correlations, dtype=np.float64
            ).tolist(),
            "train_pairwise_correlations": np.asarray(
                self.train_pairwise_correlations, dtype=np.float64
            ).tolist(),
            "eigenvalues": np.asarray(self.eigenvalues, dtype=np.float64).tolist(),
            "normalized_shared_variance": np.asarray(
                self.normalized_shared_variance, dtype=np.float64
            ).tolist(),
            "group_scores": np.asarray(self.group_scores, dtype=np.float64).tolist(),
            "view_weights": [np.asarray(a, dtype=np.float64).tolist() for a in self.view_weights],
            "view_bases": [np.asarray(a, dtype=np.float64).tolist() for a in self.view_bases],
            "view_scores": [np.asarray(a, dtype=np.float64).tolist() for a in self.view_scores],
            "view_loadings": [np.asarray(a, dtype=np.float64).tolist() for a in self.view_loadings],
            "ridge_selected_per_fold": np.asarray(
                self.ridge_selected_per_fold, dtype=np.float64
            ).tolist(),
            "p_values": (
                None if self.p_values is None else np.asarray(self.p_values, dtype=np.float64).tolist()
            ),
            "q_values": (
                None if self.q_values is None else np.asarray(self.q_values, dtype=np.float64).tolist()
            ),
            "p_global": None if self.p_global is None else float(self.p_global),
            "surrogate_mean": (
                None
                if self.surrogate_mean is None
                else np.asarray(self.surrogate_mean, dtype=np.float64).tolist()
            ),
            "surrogate_std": (
                None
                if self.surrogate_std is None
                else np.asarray(self.surrogate_std, dtype=np.float64).tolist()
            ),
            "n_obs": int(self.n_obs),
            "n_views": int(self.n_views),
            "view_dims": [int(d) for d in self.view_dims],
            "n_components": int(self.n_components),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _validate_views(views: Any, func_name: str) -> list[np.ndarray]:
    if isinstance(views, (str, bytes, dict, set, frozenset)) or np.ma.isMaskedArray(views):
        raise ValueError(
            f"{func_name}: views must be a sequence of M >= 2 real 2-D arrays."
        )
    if isinstance(views, np.ndarray):
        if views.dtype == np.bool_ or np.iscomplexobj(views) or not np.issubdtype(
            views.dtype, np.number
        ):
            raise ValueError(
                f"{func_name}: views must be real numeric; got dtype {views.dtype}."
            )
        if views.ndim != 3:
            raise ValueError(
                f"{func_name}: 3-D views array must have shape (n_views, n_obs, n_features); "
                f"got {views.shape}."
            )
        items: list[Any] = [views[m] for m in range(views.shape[0])]
    elif isinstance(views, Sequence):
        items = list(views)
    else:
        raise ValueError(  # noqa: TRY004
            f"{func_name}: views must be a sequence of M >= 2 real 2-D arrays."
        )
    if len(items) < 2:
        raise ValueError(f"{func_name}: requires at least 2 views; got {len(items)}.")

    checked: list[np.ndarray] = []
    n_obs: int | None = None
    for idx, item in enumerate(items):
        if np.ma.isMaskedArray(item):
            raise ValueError(f"{func_name}: views[{idx}] must not be a masked array.")
        arr = _validate_cca_matrix(item, f"views[{idx}]", func_name)
        if arr.shape[1] < 1:
            raise ValueError(f"{func_name}: views[{idx}] must have at least 1 feature.")
        if n_obs is None:
            n_obs = int(arr.shape[0])
        elif int(arr.shape[0]) != n_obs:
            raise ValueError(
                f"{func_name}: all views must share n_obs={n_obs}; "
                f"views[{idx}] has {arr.shape[0]}."
            )
        checked.append(arr)
    return checked


def _preprocess_view_safe(
    arr_tr: np.ndarray,
    arr_te: np.ndarray | None,
    standardize: bool,
) -> tuple[np.ndarray, np.ndarray | None, float]:
    """Scale by max-abs before centering to avoid float64 overflow up to ±1.5e308."""
    abs_max = float(np.max(np.abs(arr_tr))) if arr_tr.size else 0.0
    if not np.isfinite(abs_max) or abs_max <= 0.0:
        tr_z = np.zeros_like(arr_tr, dtype=np.float64)
        te_z = None if arr_te is None else np.zeros_like(arr_te, dtype=np.float64)
        return tr_z, te_z, 0.0
    tr_u = arr_tr / abs_max
    te_u = None if arr_te is None else (arr_te / abs_max)
    tr_p, te_p = _preprocess_view(tr_u, te_u, standardize)
    return tr_p, te_p, abs_max


def _view_svd_cache(
    views_tr: list[np.ndarray],
) -> list[dict[str, Any]]:
    """Precompute scale-normalized thin SVDs per view for one training fold."""
    caches: list[dict[str, Any]] = []
    for x in views_tr:
        n_obs, p = x.shape
        scale = float(np.max(np.abs(x))) if x.size else 0.0
        if not np.isfinite(scale) or scale <= _TINY:
            caches.append(
                {
                    "active": False,
                    "n_obs": n_obs,
                    "p": p,
                    "scale": 0.0,
                    "U": np.zeros((n_obs, 0), dtype=np.float64),
                    "s": np.zeros(0, dtype=np.float64),
                    "Vt": np.zeros((0, p), dtype=np.float64),
                    "s2_mean": 0.0,
                }
            )
            continue
        xs = x / scale
        u, s, vt = np.linalg.svd(xs, full_matrices=False)
        s_top = float(s[0]) if s.size else 0.0
        if s_top <= _TINY:
            caches.append(
                {
                    "active": False,
                    "n_obs": n_obs,
                    "p": p,
                    "scale": 0.0,
                    "U": np.zeros((n_obs, 0), dtype=np.float64),
                    "s": np.zeros(0, dtype=np.float64),
                    "Vt": np.zeros((0, p), dtype=np.float64),
                    "s2_mean": 0.0,
                }
            )
            continue
        s2_mean = float(np.sum(s * s)) / float(p)
        caches.append(
            {
                "active": True,
                "n_obs": n_obs,
                "p": p,
                "scale": scale,
                "U": u,
                "s": s,
                "Vt": vt,
                "s2_mean": s2_mean,
            }
        )
    return caches


def _solve_mcca_from_caches(
    caches: list[dict[str, Any]],
    alpha: float,
    n_components: int,
) -> tuple[np.ndarray, np.ndarray, list[np.ndarray], int]:
    """Solve regularized MAXVAR GCCA from per-view thin-SVD caches."""
    n_views = len(caches)
    n_obs = caches[0]["n_obs"]
    q_blocks: list[np.ndarray] = []
    view_info: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]] = []
    n_active = 0

    for c in caches:
        if not c["active"]:
            view_info.append(
                (
                    np.zeros((n_obs, 0), dtype=np.float64),
                    np.zeros((0, c["p"]), dtype=np.float64),
                    np.zeros(0, dtype=np.float64),
                    np.zeros(0, dtype=np.float64),
                    0.0,
                )
            )
            continue
        u, s, vt = c["U"], c["s"], c["Vt"]
        lam = alpha * c["s2_mean"]
        sv_tol = max(_TINY, _SV_ZERO_REL * float(s[0]))
        keep = s > sv_tol
        u_k = u[:, keep]
        s_k = s[keep]
        vt_k = vt[keep]
        if lam <= 0.0:
            q_fac = np.ones_like(s_k)
            w_fac = 1.0 / s_k
        else:
            denom = s_k * s_k + lam
            q_fac = s_k / np.sqrt(denom)
            w_fac = s_k / denom
        if s_k.size == 0:
            view_info.append(
                (
                    np.zeros((n_obs, 0), dtype=np.float64),
                    np.zeros((0, c["p"]), dtype=np.float64),
                    np.zeros(0, dtype=np.float64),
                    np.zeros(0, dtype=np.float64),
                    0.0,
                )
            )
            continue
        n_active += 1
        q_blocks.append(u_k * q_fac[np.newaxis, :])
        view_info.append((u_k, vt_k, w_fac, s_k, c["scale"]))

    g_out = np.zeros((n_obs, n_components), dtype=np.float64)
    eig_out = np.full(n_components, float("nan"), dtype=np.float64)
    weights = [np.zeros((c["p"], n_components), dtype=np.float64) for c in caches]
    if n_active < 2:
        return g_out, eig_out, weights, n_active

    q_mat = np.hstack(q_blocks)
    uq, gamma, _ = np.linalg.svd(q_mat, full_matrices=False)
    g_top = float(gamma[0]) if gamma.size else 0.0
    if g_top <= _TINY:
        return g_out, eig_out, weights, n_active
    gamma_tol = max(_TINY, _SV_ZERO_REL * g_top)
    n_pos_gamma = int(np.count_nonzero(gamma > gamma_tol))
    k_eff = min(n_components, n_pos_gamma)
    if k_eff == 0:
        return g_out, eig_out, weights, n_active
    g_raw = uq[:, :k_eff].copy()
    # Deterministic sign: largest-magnitude entry in each consensus column is positive.
    for j in range(k_eff):
        idx_max = int(np.argmax(np.abs(g_raw[:, j])))
        if g_raw[idx_max, j] < 0.0:
            g_raw[:, j] = -g_raw[:, j]
    g_out[:, :k_eff] = g_raw
    eig_out[:k_eff] = np.clip(gamma[:k_eff] * gamma[:k_eff], 0.0, float(n_views))

    for m in range(n_views):
        u_k, vt_k, w_fac, s_k, scale = view_info[m]
        if s_k.size == 0 or k_eff == 0:
            continue
        # W_m = V_m diag(w_fac) U_m^T G (undo scale factor relative to preprocessed view).
        coeff = (u_k.T @ g_raw) * w_fac[:, np.newaxis]
        weights[m][:, :k_eff] = (vt_k.T @ coeff) / scale
    return g_out, eig_out, weights, n_active


def _pairwise_corr_matrices(
    scores: list[np.ndarray],
    n_components: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute signed pairwise view correlation matrix and off-diagonal mean per component."""
    n_views = len(scores)
    n_obs = scores[0].shape[0]
    pw = np.full((n_components, n_views, n_views), float("nan"), dtype=np.float64)
    means = np.full(n_components, float("nan"), dtype=np.float64)
    if n_obs < 2:
        return pw, means

    # Per-view scale reference prevents rank-deficient roundoff columns from
    # inflating to unit norm in pairwise correlation matrices.
    view_max = [
        float(np.max(np.abs(sc))) if sc.size and np.all(np.isfinite(sc)) else 0.0
        for sc in scores
    ]
    triu_i, triu_j = np.triu_indices(n_views, k=1)
    for k in range(n_components):
        unit_cols: list[np.ndarray | None] = []
        for m in range(n_views):
            v = scores[m][:, k]
            if not np.all(np.isfinite(v)):
                unit_cols.append(None)
                continue
            vc = v - float(np.mean(v))
            mx = float(np.max(np.abs(vc)))
            v_tol = max(_TINY, _SV_ZERO_REL * view_max[m])
            if mx <= v_tol:
                unit_cols.append(None)
                continue
            vs = vc / mx
            norm = float(np.linalg.norm(vs))
            if norm <= _TINY:
                unit_cols.append(None)
                continue
            unit_cols.append(vs / norm)
            pw[k, m, m] = 1.0
        off_vals: list[float] = []
        for i, j in zip(triu_i.tolist(), triu_j.tolist(), strict=True):
            ui, uj = unit_cols[i], unit_cols[j]
            if ui is None or uj is None:
                continue
            r = float(np.clip(np.dot(ui, uj), -1.0, 1.0))
            pw[k, i, j] = r
            pw[k, j, i] = r
            off_vals.append(r)
        if off_vals:
            means[k] = float(np.mean(off_vals))
    return pw, means


def _compute_view_loadings(
    views_proc: list[np.ndarray],
    group_scores: np.ndarray,
) -> list[np.ndarray]:
    """Pearson correlation between each preprocessed feature and group consensus scores."""
    n_obs, k_comp = group_scores.shape
    loadings: list[np.ndarray] = []
    g_unit = np.zeros_like(group_scores, dtype=np.float64)
    g_ok = np.zeros(k_comp, dtype=bool)
    g_max_all = float(np.max(np.abs(group_scores))) if group_scores.size else 0.0
    g_tol = max(_TINY, _SV_ZERO_REL * g_max_all)
    if n_obs >= 2 and g_max_all > _TINY:
        for k in range(k_comp):
            gk = group_scores[:, k]
            if not np.all(np.isfinite(gk)):
                continue
            gc = gk - float(np.mean(gk))
            mx = float(np.max(np.abs(gc)))
            if mx <= g_tol:
                continue
            gs = gc / mx
            nm = float(np.linalg.norm(gs))
            if nm > _TINY:
                g_unit[:, k] = gs / nm
                g_ok[k] = True

    for x in views_proc:
        p = x.shape[1]
        ld = np.full((p, k_comp), float("nan"), dtype=np.float64)
        if n_obs >= 2 and np.any(g_ok):
            x_max_all = float(np.max(np.abs(x))) if x.size else 0.0
            x_tol = max(_TINY, _SV_ZERO_REL * x_max_all)
            xc = x - np.mean(x, axis=0, keepdims=True)
            col_max = np.max(np.abs(xc), axis=0)
            active = col_max > x_tol
            if np.any(active):
                xs = xc[:, active] / col_max[np.newaxis, active]
                norms = np.linalg.norm(xs, axis=0)
                good = norms > _TINY
                cols_idx = np.flatnonzero(active)[good]
                if cols_idx.size > 0:
                    xu = xs[:, good] / norms[np.newaxis, good]
                    ld[np.ix_(cols_idx, np.flatnonzero(g_ok))] = np.clip(
                        xu.T @ g_unit[:, g_ok], -1.0, 1.0
                    )
        loadings.append(ld)
    return loadings


def _select_mcca_ridge(
    views_tr: list[np.ndarray],
    groups_tr: np.ndarray | None,
    ridge_grid: np.ndarray,
    n_components: int,
    standardize: bool,
    gen: np.random.Generator,
) -> tuple[float, bool]:
    """Select relative ridge via inner CV maximizing component-0 mean inter-view correlation."""
    if ridge_grid.size == 1:
        return float(ridge_grid[0]), False
    n_tr = views_tr[0].shape[0]
    in_folds = _make_inner_folds(n_tr, groups_tr, gen)
    if not in_folds:
        fb_pair = _fallback_ridge([(float(a), float(a)) for a in ridge_grid.tolist()])
        return fb_pair[0], True

    scores = np.zeros(ridge_grid.size, dtype=np.float64)
    counts = np.zeros(ridge_grid.size, dtype=np.int64)
    for itr, ite in in_folds:
        if ite.size < 2 or itr.size < 3:
            continue
        v_tr_p: list[np.ndarray] = []
        v_te_p: list[np.ndarray] = []
        for x in views_tr:
            trp, tep, _ = _preprocess_view_safe(x[itr], x[ite], standardize)
            v_tr_p.append(trp)
            assert tep is not None
            v_te_p.append(tep)
        caches = _view_svd_cache(v_tr_p)
        for gi, alpha in enumerate(ridge_grid.tolist()):
            _, _, weights, n_act = _solve_mcca_from_caches(caches, alpha, n_components)
            if n_act < 2:
                continue
            sc_te = [v_te_p[m] @ weights[m] for m in range(len(views_tr))]
            _, m_corr = _pairwise_corr_matrices(sc_te, 1)
            if np.isfinite(m_corr[0]):
                scores[gi] += float(m_corr[0])
                counts[gi] += 1

    valid = counts > 0
    if not np.any(valid):
        fb_pair = _fallback_ridge([(float(a), float(a)) for a in ridge_grid.tolist()])
        return fb_pair[0], True
    mean_sc = np.where(valid, scores / np.maximum(counts, 1), -np.inf)
    return float(ridge_grid[int(np.argmax(mean_sc))]), False


def _weighted_fold_stats(
    per_fold: np.ndarray,
    pw_folds: np.ndarray,
    fold_sizes: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Observation-weighted mean, reliability-weight SEM, and mean pairwise matrix across folds."""
    n_views = pw_folds.shape[2]
    k_comp = per_fold.shape[1]
    means = np.full(k_comp, float("nan"), dtype=np.float64)
    sems = np.full(k_comp, float("nan"), dtype=np.float64)
    pw_mean = np.full((k_comp, n_views, n_views), float("nan"), dtype=np.float64)
    for k in range(k_comp):
        vals = per_fold[:, k]
        mask = np.isfinite(vals)
        if not np.any(mask):
            continue
        v = vals[mask]
        w = fold_sizes[mask].astype(np.float64)
        w = w / float(np.sum(w))
        mu = float(np.sum(w * v))
        means[k] = mu
        sum_w2 = float(np.sum(w * w))
        if v.size > 1 and (1.0 - sum_w2) > 1e-12:
            w_var = float(np.sum(w * (v - mu) ** 2)) / (1.0 - sum_w2)
            sems[k] = float(np.sqrt(max(0.0, w_var) * sum_w2))
        else:
            sems[k] = 0.0
        for i in range(n_views):
            for j in range(i, n_views):
                pv = pw_folds[:, k, i, j]
                pm = np.isfinite(pv)
                if np.any(pm):
                    wp = fold_sizes[pm].astype(np.float64)
                    wp = wp / float(np.sum(wp))
                    val = float(np.sum(wp * pv[pm]))
                    pw_mean[k, i, j] = val
                    pw_mean[k, j, i] = val
    return means, sems, pw_mean


def _evaluate_cv_mcca(
    views: list[np.ndarray],
    folds: list[tuple[np.ndarray, np.ndarray]],
    n_components: int,
    ridge_grid: np.ndarray,
    groups: np.ndarray | None,
    standardize: bool,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Run outer CV loop and return per-fold mean corr, pairwise corr, ridges, and fallbacks."""
    n_folds = len(folds)
    n_views = len(views)
    per_fold = np.full((n_folds, n_components), float("nan"), dtype=np.float64)
    pw_folds = np.full((n_folds, n_components, n_views, n_views), float("nan"), dtype=np.float64)
    sel_ridge = np.zeros(n_folds, dtype=np.float64)
    fallback_folds = 0

    for fi, (tr, te) in enumerate(folds):
        groups_tr = None if groups is None else groups[tr]
        alpha, used_fb = _select_mcca_ridge(
            [x[tr] for x in views], groups_tr, ridge_grid, n_components, standardize, gen
        )
        sel_ridge[fi] = alpha
        if used_fb:
            fallback_folds += 1
        v_tr_p: list[np.ndarray] = []
        v_te_p: list[np.ndarray] = []
        for x in views:
            trp, tep, _ = _preprocess_view_safe(x[tr], x[te], standardize)
            v_tr_p.append(trp)
            assert tep is not None
            v_te_p.append(tep)
        caches = _view_svd_cache(v_tr_p)
        _, _, weights, n_act = _solve_mcca_from_caches(caches, alpha, n_components)
        if n_act < 2:
            continue
        sc_te = [v_te_p[m] @ weights[m] for m in range(n_views)]
        pw_k, m_k = _pairwise_corr_matrices(sc_te, n_components)
        per_fold[fi] = m_k
        pw_folds[fi] = pw_k
    return per_fold, pw_folds, sel_ridge, fallback_folds


def _run_mcca_surrogates(
    views: list[np.ndarray],
    folds: list[tuple[np.ndarray, np.ndarray]],
    fold_sizes: np.ndarray,
    n_components: int,
    ridge_grid: np.ndarray,
    groups: np.ndarray | None,
    group_indices: list[np.ndarray] | None,
    standardize: bool,
    surrogate_method: str,
    n_surr: int,
    obs_cv: np.ndarray,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, float, np.ndarray, np.ndarray, dict[str, Any]]:
    """Compute one-sided global-null Phipson-Smyth p/q values and max-statistic p_global."""
    p_vals = np.full(n_components, float("nan"), dtype=np.float64)
    q_vals = np.full(n_components, float("nan"), dtype=np.float64)
    s_means = np.full(n_components, float("nan"), dtype=np.float64)
    s_stds = np.full(n_components, float("nan"), dtype=np.float64)
    n_valid_list = [0] * n_components
    if not np.any(np.isfinite(obs_cv)):
        return p_vals, q_vals, float("nan"), s_means, s_stds, {
            "n_valid_surrogates_per_component": n_valid_list,
            "n_valid_global_surrogates": 0,
        }

    surr_mat = np.full((n_surr, n_components), float("nan"), dtype=np.float64)
    null_max_list: list[float] = []
    obs_fin = np.isfinite(obs_cv)
    obs_max = float(np.max(obs_cv[obs_fin]))
    for b in range(n_surr):
        # Fix view 0 and independently permute views 1..M-1 to break all cross-view coupling.
        perm_views = [views[0]] + [
            _permute_source(views[m], group_indices, surrogate_method, gen)
            for m in range(1, len(views))
        ]
        spf, spw, _, _ = _evaluate_cv_mcca(
            perm_views, folds, n_components, ridge_grid, groups, standardize, gen
        )
        sm, _, _ = _weighted_fold_stats(spf, spw, fold_sizes)
        surr_mat[b] = sm
        valid_b = sm[obs_fin & np.isfinite(sm)]
        if valid_b.size > 0:
            null_max_list.append(float(np.max(valid_b)))

    for j in range(n_components):
        fin = surr_mat[np.isfinite(surr_mat[:, j]), j]
        n_valid_list[j] = int(fin.size)
        if fin.size == 0 or not np.isfinite(obs_cv[j]):
            continue
        n_ge = _count_at_least_as_extreme(fin, float(obs_cv[j]), "greater")
        p_vals[j] = float(_p_from_count(n_ge, int(fin.size), "greater"))
        s_means[j] = float(np.mean(fin))
        s_stds[j] = float(np.std(fin, ddof=1)) if fin.size > 1 else float("nan")

    fin_p = np.isfinite(p_vals)
    if np.any(fin_p):
        q_vals[fin_p] = np.asarray(fdr_correct(p_vals[fin_p], method="bh"), dtype=np.float64)

    if len(null_max_list) > 0:
        null_max = np.asarray(null_max_list, dtype=np.float64)
        n_ge_g = _count_at_least_as_extreme(null_max, obs_max, "greater")
        p_global = float(_p_from_count(n_ge_g, int(null_max.size), "greater"))
    else:
        p_global = float("nan")

    return p_vals, q_vals, p_global, s_means, s_stds, {
        "n_valid_surrogates_per_component": n_valid_list,
        "n_valid_global_surrogates": len(null_max_list),
    }


def multiset_cca(
    views: Sequence[np.ndarray] | np.ndarray,
    *,
    n_components: int | None = None,
    ridge: float | None = None,
    ridge_grid: Sequence[float] | None = None,
    n_folds: int = 5,
    groups: np.ndarray | None = None,
    standardize: bool = False,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> MultisetCCAResult:
    """Estimate shared linear dimensions across ``M >= 2`` views via MAXVAR GCCA.

    Generalizes :func:`jnwb.canonical_correlation` to ``M >= 2`` simultaneous
    neural populations or recording sites (Kettenring, 1971) with
    scale-invariant relative ridge penalties (Vinod, 1976; Hardoon et al.,
    2004), inside-fold preprocessing and ridge selection, held-out pairwise
    correlation matrices, and optional global-null surrogate inference
    (Phipson & Smyth, 2010; Benjamini & Hochberg, 1995).

    Args:
        views: Sequence of ``M >= 2`` real finite 2-D arrays sharing ``n_obs``
            rows, or a 3-D array of shape ``(M, n_obs, n_features)``.
        n_components: Number of shared components to extract (defaults to
            ``min(min_view_dim, n_obs - 1, 5)``).
        ridge: Optional fixed non-negative relative ridge fraction shared
            across views (``0.0`` recovers unregularized MAXVAR GCCA; at
            ``M = 2`` and ``ridge = 0.0``, ``normalized_shared_variance``
            equals exact Hotelling canonical correlations). When ``None``,
            selected strictly inside each outer training fold over
            ``ridge_grid``.
        ridge_grid: Optional non-empty 1-D sequence of non-negative relative
            ridge fractions searched by inner CV when ``ridge is None``
            (maximizing component-0 mean inter-view correlation; default
            ``(1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)``).
        n_folds: Number of outer CV folds (integer ``>= 2``; default ``5``).
        groups: Optional 1-D array of length ``n_obs`` assigning observations
            to independent trials or blocks so no group splits across folds.
        standardize: Exact Python ``bool``. If ``True``, scale each feature to
            unit variance strictly inside each training fold.
        n_surrogates: Required integer ``>= 0`` specifying surrogate draws
            (``0`` skips null testing and returns ``None`` for surrogate maps).
        surrogate_method: Null resampling scheme fixing view ``0`` and
            independently permuting views ``1..M-1``: ``"circular_shift"``
            (preserves within-view autocorrelation; note non-zero shifts exclude
            lag ``0`` for pairs ``(0, m)`` while pairs ``(i, j)`` with
            ``i, j >= 1`` collide with probability ``1 / (L - 1)`` for
            ``L = n_obs`` or ``n_groups``) or ``"row_shuffle"`` (exchangeable
            observations or equal-sized groups).
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES`` or a
            matching ``M``-tuple; mixing distinct classes raises
            ``ValueError``).

    Returns:
        MultisetCCAResult: Structured dataclass supporting attribute/mapping
        access and ``.to_dict()``.

    Raises:
        TypeError: If ``n_surrogates`` is omitted or ``rng`` is invalid.
        ValueError: On invalid view counts/shapes/dtypes/non-finite/masked
            inputs, mismatched ``n_obs``, invalid hyperparameters, insufficient
            observations/folds, or mixed ``signal_class``.

    References:
        Kettenring, J. R. (1971). Canonical analysis of several sets of
        variables. *Biometrika*, 58(3), 433-451. doi:10.1093/biomet/58.3.433

        Vinod, H. D. (1976). Canonical ridge and econometrics of joint
        production. *Journal of Econometrics*, 4(2), 147-166.
        doi:10.1016/0304-4076(76)90010-5

        Hardoon, D. R., Szedmák, S., & Shawe-Taylor, J. (2004). Canonical
        correlation analysis: An overview with application to learning methods.
        *Neural Computation*, 16(12), 2639-2664. doi:10.1162/0899766042321814

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal
        of the Royal Statistical Society Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "multiset_cca"
    view_list = _validate_views(views, func_name)
    n_views = len(view_list)
    _check_signal_class(func_name, signal_class, n_views)
    checked_class = None if signal_class is _OMITTED else signal_class

    n_obs = int(view_list[0].shape[0])
    view_dims = [int(x.shape[1]) for x in view_list]
    if not isinstance(standardize, bool):
        raise ValueError(  # noqa: TRY004
            f"{func_name}: standardize must be a Python bool; got {type(standardize).__name__}."
        )
    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    n_folds_i = _check_nonbool_int(n_folds, "n_folds", 2, func_name)
    n_surr_i = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)
    if n_obs < max(6, 3 * n_folds_i):
        raise ValueError(
            f"{func_name}: requires n_obs >= max(6, 3 * n_folds)={max(6, 3 * n_folds_i)}; "
            f"got {n_obs}."
        )
    max_comp = min(min(view_dims), n_obs - 1)
    if n_components is None:
        k_comp = max(1, min(max_comp, 5))
    else:
        k_comp = _check_nonbool_int(n_components, "n_components", 1, func_name)
        if k_comp > max_comp:
            raise ValueError(
                f"{func_name}: n_components={k_comp} exceeds max identifiable rank "
                f"{max_comp} (min(view_dims, n_obs - 1))."
            )

    validated_grid = (
        _validate_cca_ridge_grid(ridge_grid, func_name)
        if ridge_grid is not None
        else np.asarray(_DEFAULT_CCA_RIDGE_GRID, dtype=np.float64)
    )
    if ridge is not None:
        ridge_val = _check_nonneg_real_scalar(ridge, "ridge", func_name)
        eff_grid = np.array([ridge_val], dtype=np.float64)
        ridge_mode = "fixed"
    else:
        eff_grid = validated_grid
        ridge_mode = "inner_cv"

    groups_arr, group_indices = _validate_cca_groups(
        groups, n_obs, n_folds_i, n_surr_i, func_name
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    folds = _make_folds(n_obs, n_folds_i, groups_arr, gen)
    fold_sizes = np.asarray([int(te.size) for _, te in folds], dtype=np.int64)
    train_sizes = np.asarray([int(tr.size) for tr, _ in folds], dtype=np.int64)
    if np.any(fold_sizes < 2) or np.any(train_sizes < 3):
        raise ValueError(
            f"{func_name}: each CV fold must contain at least 2 test and 3 train observations."
        )

    per_fold, pw_folds, sel_ridge, fallback_folds = _evaluate_cv_mcca(
        view_list, folds, k_comp, eff_grid, groups_arr, standardize, gen
    )
    cv_corr, cv_sem, cv_pw = _weighted_fold_stats(per_fold, pw_folds, fold_sizes)

    # Full-data fit uses fixed ridge or _median_ridge (log-space when all > 0, else median).
    full_ridge = float(eff_grid[0]) if ridge is not None else _median_ridge(sel_ridge)

    full_proc_triples = [_preprocess_view_safe(x, None, standardize) for x in view_list]
    full_proc = [t[0] for t in full_proc_triples]
    view_abs_max = [float(t[2]) for t in full_proc_triples]
    full_caches = _view_svd_cache(full_proc)
    g_scores, evals, view_weights, n_active = _solve_mcca_from_caches(
        full_caches, full_ridge, k_comp
    )
    is_deg = n_active < 2
    norm_sv = (
        (evals - 1.0) / float(n_views - 1)
        if not is_deg
        else np.full(k_comp, float("nan"), dtype=np.float64)
    )
    view_scores = [full_proc[m] @ view_weights[m] for m in range(n_views)]
    train_pw, train_corr = _pairwise_corr_matrices(view_scores, k_comp)
    view_bases = [_orthonormalize_weights(w) for w in view_weights]
    view_loadings = _compute_view_loadings(full_proc, g_scores)

    surr_diag: dict[str, Any] = {
        "n_valid_surrogates_per_component": [0] * k_comp,
        "n_valid_global_surrogates": 0,
    }
    if n_surr_i > 0:
        p_vals, q_vals, p_global, s_mean, s_std, surr_diag = _run_mcca_surrogates(
            view_list,
            folds,
            fold_sizes,
            k_comp,
            eff_grid,
            groups_arr,
            group_indices,
            standardize,
            surrogate_method,
            n_surr_i,
            cv_corr,
            gen,
        )
    else:
        p_vals = q_vals = s_mean = s_std = None
        p_global = None

    params: dict[str, Any] = {
        "n_components": int(k_comp),
        "ridge": None if ridge is None else float(ridge),
        "full_data_ridge": float(full_ridge),
        "ridge_mode": ridge_mode,
        "ridge_grid": eff_grid.tolist(),
        "n_folds": int(n_folds_i),
        "standardize": bool(standardize),
        "n_surrogates": int(n_surr_i),
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "n_active_views": int(n_active),
        "view_abs_max": view_abs_max,
        "inner_cv_fallback_folds": int(fallback_folds),
        "grouped": groups_arr is not None,
        "n_groups": 0 if groups_arr is None else len(np.unique(groups_arr)),
        **surr_diag,
    }

    return MultisetCCAResult(
        cv_correlations=cv_corr,
        cv_correlations_sem=cv_sem,
        cv_correlations_per_fold=per_fold,
        cv_pairwise_correlations=cv_pw,
        train_correlations=train_corr,
        train_pairwise_correlations=train_pw,
        eigenvalues=evals,
        normalized_shared_variance=norm_sv,
        group_scores=g_scores,
        view_weights=view_weights,
        view_bases=view_bases,
        view_scores=view_scores,
        view_loadings=view_loadings,
        ridge_selected_per_fold=sel_ridge,
        p_values=p_vals,
        q_values=q_vals,
        p_global=p_global,
        surrogate_mean=s_mean,
        surrogate_std=s_std,
        n_obs=n_obs,
        n_views=n_views,
        view_dims=view_dims,
        n_components=k_comp,
        is_degenerate=is_deg,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
