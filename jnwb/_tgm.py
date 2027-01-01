"""Private computational helpers for :func:`jnwb.decoding.temporal_generalization`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.model_selection import StratifiedKFold

from .permutation import _count_at_least_as_extreme, _p_from_count, permute_labels
from .statistics import fdr_correct

_DEFAULT_TGM_RIDGE_GRID: Tuple[float, ...] = (1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)
_VALID_TGM_SCORING = ("balanced_accuracy", "accuracy", "roc_auc")
_VALID_PERM_SCHEMES = ("global", "within_group")
_TINY = float(np.finfo(np.float64).tiny)


def _validate_tgm_X(X: Any, func_name: str) -> np.ndarray:
    raw = np.asarray(X)
    if raw.dtype == np.bool_ or np.iscomplexobj(raw):
        raise ValueError(
            f"{func_name}: X must be a real numeric 3-D array; got dtype {raw.dtype}."
        )
    if not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: X must be numeric; got dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim != 3:
        raise ValueError(
            f"{func_name}: X must be 3-D (n_trials, n_features, n_times); got shape {arr.shape}."
        )
    if arr.shape[0] < 4 or arr.shape[1] < 1 or arr.shape[2] < 1:
        raise ValueError(
            f"{func_name}: X needs n_trials >= 4, n_features >= 1, n_times >= 1; "
            f"got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(
            f"{func_name}: X contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s)."
        )
    return arr


def _validate_tgm_labels(
    labels: Any,
    n_trials: int,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    raw = np.asarray(labels)
    if raw.ndim != 1 or raw.shape[0] != n_trials:
        raise ValueError(
            f"{func_name}: labels must be 1-D of length {n_trials}; got shape {raw.shape}."
        )
    if np.iscomplexobj(raw):
        raise ValueError(f"{func_name}: labels must not be complex.")
    if raw.dtype == object:
        for elem in raw.tolist():
            if isinstance(elem, (complex, np.complexfloating)):
                raise ValueError(f"{func_name}: labels must not contain complex values.")
    missing = np.asarray(pd.isna(raw), dtype=bool)
    if raw.dtype.kind in "fc":
        missing |= ~np.isfinite(raw)
    elif raw.dtype == object:
        for idx, elem in enumerate(raw.tolist()):
            if isinstance(elem, (float, np.floating)) and not np.isfinite(elem):
                missing[idx] = True
    if missing.any():
        raise ValueError(
            f"{func_name}: labels contains {int(missing.sum())} missing or non-finite value(s)."
        )
    try:
        classes, y_int, counts = np.unique(raw, return_inverse=True, return_counts=True)
    except TypeError as exc:
        raise ValueError(
            f"{func_name}: labels must be mutually comparable; {exc}"
        ) from exc
    if classes.size < 2:
        raise ValueError(
            f"{func_name}: labels must contain at least 2 distinct classes; "
            f"got {classes.size}."
        )
    return classes, y_int.astype(np.int64), counts.astype(np.int64)


def _validate_tgm_groups(
    groups: Optional[np.ndarray],
    n_trials: int,
    func_name: str,
) -> Optional[np.ndarray]:
    if groups is None:
        return None
    raw = np.asarray(groups)
    if raw.ndim != 1 or raw.shape[0] != n_trials:
        raise ValueError(
            f"{func_name}: groups must be 1-D of length {n_trials}; got shape {raw.shape}."
        )
    if np.iscomplexobj(raw):
        raise ValueError(f"{func_name}: groups must not be complex.")
    if raw.dtype == object:
        for elem in raw.tolist():
            if isinstance(elem, (complex, np.complexfloating)):
                raise ValueError(f"{func_name}: groups must not contain complex values.")
    missing = np.asarray(pd.isna(raw), dtype=bool)
    if raw.dtype.kind in "fc":
        missing |= ~np.isfinite(raw)
    elif raw.dtype == object:
        for idx, elem in enumerate(raw.tolist()):
            if isinstance(elem, (float, np.floating)) and not np.isfinite(elem):
                missing[idx] = True
    if missing.any():
        raise ValueError(
            f"{func_name}: groups contains {int(missing.sum())} missing or non-finite value(s)."
        )
    try:
        _, codes = np.unique(raw, return_inverse=True)
    except TypeError as exc:
        raise ValueError(
            f"{func_name}: groups elements must be mutually comparable; {exc}"
        ) from exc
    return codes.astype(np.int64)


def _validate_tgm_options(
    n_splits: Any,
    ridge_grid: Optional[Sequence[float]],
    standardize: Any,
    scoring: str,
    n_classes: int,
    n_surrogates: Any,
    permutation_scheme: Optional[str],
    group_codes: Optional[np.ndarray],
    y_int: np.ndarray,
    func_name: str,
) -> Tuple[int, np.ndarray, bool, str, int, str]:
    if (
        isinstance(n_splits, (bool, np.bool_))
        or not isinstance(n_splits, (int, np.integer))
        or int(n_splits) < 2
    ):
        raise ValueError(
            f"{func_name}: n_splits must be an integer >= 2; got {n_splits!r}."
        )
    if not isinstance(standardize, (bool, np.bool_)):
        raise ValueError(
            f"{func_name}: standardize must be a bool; got {standardize!r}."
        )
    if scoring not in _VALID_TGM_SCORING:
        raise ValueError(
            f"{func_name}: scoring must be one of {_VALID_TGM_SCORING}; got {scoring!r}."
        )
    if scoring == "roc_auc" and n_classes != 2:
        raise ValueError(
            f"{func_name}: scoring='roc_auc' requires exactly 2 classes; got {n_classes}."
        )
    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )

    if ridge_grid is None:
        rg = np.asarray(_DEFAULT_TGM_RIDGE_GRID, dtype=np.float64)
    else:
        raw = np.asarray(ridge_grid)
        if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(
            raw.dtype, np.number
        ):
            raise ValueError(
                f"{func_name}: ridge_grid must be a real numeric sequence > 0."
            )
        rg = np.asarray(raw, dtype=np.float64)
        if rg.ndim != 1 or rg.size == 0 or not np.all(np.isfinite(rg)) or np.any(rg <= 0.0):
            raise ValueError(
                f"{func_name}: ridge_grid must be a non-empty 1-D sequence of finite values > 0."
            )
        rg = np.sort(rg)

    has_groups = group_codes is not None
    if permutation_scheme is None:
        scheme = "within_group" if has_groups else "global"
    else:
        if permutation_scheme not in _VALID_PERM_SCHEMES:
            raise ValueError(
                f"{func_name}: permutation_scheme must be one of {_VALID_PERM_SCHEMES}; "
                f"got {permutation_scheme!r}."
            )
        if permutation_scheme == "within_group" and not has_groups:
            raise ValueError(
                f"{func_name}: permutation_scheme='within_group' requires groups."
            )
        scheme = permutation_scheme

    n_surr_int = int(n_surrogates)
    if n_surr_int > 0 and scheme == "within_group" and group_codes is not None:
        # Fail fast before computing the observed TGM if every group holds a single label
        # (in which case within-group permutation is algebraically the identity).
        any_multi = any(
            np.unique(y_int[group_codes == g]).size >= 2 for g in np.unique(group_codes)
        )
        if not any_multi:
            raise ValueError(
                f"{func_name}: permutation_scheme='within_group' requires at least one group "
                "with >= 2 distinct labels; every group holds a single class, making within-group "
                "permutation an identity map."
            )

    return int(n_splits), rg, bool(standardize), scoring, n_surr_int, scheme


def _build_tgm_folds(
    y_int: np.ndarray,
    counts: np.ndarray,
    n_classes: int,
    n_splits: int,
    group_codes: Optional[np.ndarray],
    gen: np.random.Generator,
    func_name: str,
    *,
    strict: bool = True,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    from .decoding import _grouped_splits

    min_class = int(np.min(counts))
    if min_class < n_splits:
        raise ValueError(
            f"{func_name}: n_splits ({n_splits}) exceeds smallest class count ({min_class})."
        )
    seed_int = int(gen.integers(0, 2**31 - 1))
    dummy = np.zeros((y_int.size, 1), dtype=np.float64)
    if group_codes is None:
        splitter = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed_int)
        folds = [
            (np.asarray(tr, dtype=np.int64), np.asarray(te, dtype=np.int64))
            for tr, te in splitter.split(dummy, y_int)
        ]
    else:
        n_groups = int(np.unique(group_codes).size)
        if n_groups < n_splits:
            raise ValueError(
                f"{func_name}: n_splits ({n_splits}) exceeds unique groups ({n_groups})."
            )
        folds = [
            (np.asarray(tr, dtype=np.int64), np.asarray(te, dtype=np.int64))
            for tr, te in _grouped_splits(dummy, y_int, group_codes, n_splits, seed_int)
        ]

    if strict:
        for tr, te in folds:
            if tr.size < 2 or te.size < 1:
                raise ValueError(
                    f"{func_name}: fold split produced insufficient samples "
                    f"(train={tr.size}, test={te.size})."
                )
            present = np.unique(y_int[tr])
            if present.size < n_classes:
                raise ValueError(
                    f"{func_name}: an outer training fold holds {present.size} of {n_classes} "
                    "classes; ensure every class appears in at least 2 groups or reduce n_splits."
                )
    return folds


def _scale_train_features(
    X_tr: np.ndarray,
    standardize: bool,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Overflow- and underflow-free unit-scaled feature preprocessing on training fold only.

    Returns ``(X_act, scale_vec, mu_unit, sd_unit, active)`` where ``X_act`` has shape
    ``(n_tr, n_active)`` and all scaling parameters stay ``O(1)`` in unit-scaled space,
    never forming ``sd_unit * abs_max`` or ``1 / sd``.
    """
    n_tr, n_feat = X_tr.shape
    abs_max = np.max(np.abs(X_tr), axis=0)
    safe_abs = np.where(abs_max > _TINY, abs_max, 1.0)
    X_unit = X_tr / safe_abs[None, :]
    mu_self = np.mean(X_unit, axis=0)
    centered_self = X_unit - mu_self[None, :]
    c_max = np.max(np.abs(centered_self), axis=0)
    safe_c = np.where(c_max > _TINY, c_max, 1.0)
    sd_self = c_max * np.std(centered_self / safe_c[None, :], axis=0, ddof=1)
    is_const = (
        (abs_max <= _TINY)
        | (np.ptp(X_unit, axis=0) == 0.0)
        | (sd_self <= 1e-12 * np.maximum(np.abs(mu_self), _TINY))
    )
    active = ~is_const
    if not np.any(active):
        empty = np.zeros((n_tr, 0), dtype=np.float64)
        return (
            empty,
            np.ones(n_feat, dtype=np.float64),
            np.zeros(n_feat, dtype=np.float64),
            np.ones(n_feat, dtype=np.float64),
            active,
        )

    if standardize:
        scale_vec = safe_abs
        mu_unit = mu_self
        sd_unit = np.where(active, sd_self, 1.0)
        X_act = centered_self[:, active] / sd_unit[active][None, :]
    else:
        global_abs = float(np.max(abs_max[active]))
        scale_vec = np.full(n_feat, global_abs, dtype=np.float64)
        X_g = X_tr[:, active] / global_abs
        mu_g = np.mean(X_g, axis=0)
        mu_unit = np.zeros(n_feat, dtype=np.float64)
        mu_unit[active] = mu_g
        sd_unit = np.ones(n_feat, dtype=np.float64)
        X_act = X_g - mu_g[None, :]
    return X_act, scale_vec, mu_unit, sd_unit, active


def _build_balanced_targets(
    y_tr: np.ndarray,
    n_classes: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return balanced sample weights, target matrix Y, and exact weighted target mean."""
    n_tr = y_tr.size
    counts = np.bincount(y_tr, minlength=n_classes).astype(np.float64)
    present = counts > 0
    n_present = float(np.sum(present))
    w = np.zeros(n_tr, dtype=np.float64)
    for c in range(n_classes):
        if counts[c] > 0:
            w[y_tr == c] = float(n_tr) / (n_present * counts[c])
    if n_classes == 2:
        Y = np.where(y_tr == 1, 1.0, -1.0)[:, None]
        y_bar = np.zeros((1,), dtype=np.float64) if (counts[0] > 0 and counts[1] > 0) else (
            (w / float(np.sum(w))) @ Y
        )
    else:
        Y = np.zeros((n_tr, n_classes), dtype=np.float64)
        Y[np.arange(n_tr), y_tr] = 1.0
        y_bar = (w / float(np.sum(w))) @ Y
    return w, Y, y_bar


def _select_ridge_gcv_svd(
    U: np.ndarray,
    s2: np.ndarray,
    Y_w: np.ndarray,
    w_norm: np.ndarray,
    var_scale: float,
    ridge_grid: np.ndarray,
) -> float:
    """Exact weighted leave-one-out PRESS selection in SVD space (zero outer leakage)."""
    if ridge_grid.size == 1 or var_scale <= _TINY or s2.size == 0:
        return float(ridge_grid[0])

    valid = s2 > max(_TINY, 1e-24 * float(s2[0]))
    if not np.any(valid):
        return float(np.max(ridge_grid))

    U_v = U[:, valid]
    s2_v = s2[valid]
    UtY = U_v.T @ Y_w
    U2 = U_v * U_v
    best_alpha = float(np.max(ridge_grid))
    best_press = np.inf
    for alpha in ridge_grid:
        lam = float(alpha) * var_scale
        filt = s2_v / (s2_v + lam)
        # Exact weighted leverage including unpenalized weighted intercept w_norm[i].
        h = w_norm + (U2 @ filt)
        one_minus_h = 1.0 - h
        if np.any(one_minus_h < 1e-8):
            continue
        Y_hat = U_v @ (filt[:, None] * UtY)
        resid = (Y_w - Y_hat) / one_minus_h[:, None]
        press = float(np.sum(resid * resid))
        if np.isfinite(press) and press < best_press:
            best_press = press
            best_alpha = float(alpha)
    return best_alpha


def _select_ridge_inner_grouped(
    X_tr_raw: np.ndarray,
    y_tr: np.ndarray,
    groups_tr: np.ndarray,
    n_classes: int,
    ridge_grid: np.ndarray,
    standardize: bool,
    scoring: str,
    inner_seed: int,
) -> Optional[float]:
    """Inner grouped CV ridge selection when groups are supplied (zero group leakage)."""
    from .decoding import _grouped_splits

    uniq_g = np.unique(groups_tr)
    n_in = min(3, int(uniq_g.size))
    if n_in < 2:
        return None
    dummy = np.zeros((y_tr.size, 1), dtype=np.float64)
    inner_splits = _grouped_splits(dummy, y_tr, groups_tr, n_in, inner_seed)
    w_scores = np.zeros(ridge_grid.size, dtype=np.float64)
    w_totals = np.zeros(ridge_grid.size, dtype=np.float64)
    for in_tr, in_va in inner_splits:
        y_in_tr, y_in_va = y_tr[in_tr], y_tr[in_va]
        if np.unique(y_in_tr).size < n_classes or y_in_va.size < 1:
            continue
        X_in_act, scale_in, mu_in, sd_in, act_in = _scale_train_features(
            X_tr_raw[in_tr], standardize
        )
        n_act_in = int(X_in_act.shape[1])
        if n_act_in == 0:
            continue
        w, Y, y_bar = _build_balanced_targets(y_in_tr, n_classes)
        w_norm = w / float(np.sum(w))
        x_bar = w_norm @ X_in_act
        sqrt_w = np.sqrt(w)
        Xw = (X_in_act - x_bar[None, :]) * sqrt_w[:, None]
        Yw = (Y - y_bar[None, :]) * sqrt_w[:, None]
        x_scale = float(np.max(np.abs(Xw)))
        if x_scale <= _TINY:
            continue
        U, s, Vt = np.linalg.svd(Xw / x_scale, full_matrices=False)
        s2 = s * s
        var_scale = float(np.sum(s2)) / float(n_act_in)
        UtYw = U.T @ Yw
        X_va_act = X_tr_raw[in_va][:, act_in]
        X_va_unit = (
            (X_va_act / scale_in[act_in][None, :] - mu_in[act_in][None, :])
            / sd_in[act_in][None, :]
            - x_bar[None, :]
        ) / x_scale
        if not np.all(np.isfinite(X_va_unit)):
            continue
        XV = X_va_unit @ Vt.T
        valid = s2 > max(_TINY, 1e-24 * float(s2[0]))
        fold_w = float(in_va.size)
        for idx, alpha in enumerate(ridge_grid):
            lam = float(alpha) * var_scale
            filt = np.where(valid, s / np.where(valid, s2 + lam, 1.0), 0.0)
            pred_scores = XV @ (filt[:, None] * UtYw) + y_bar[None, :]
            val = _score_predictions(pred_scores, y_in_va, n_classes, scoring)
            if np.isfinite(val):
                w_scores[idx] += fold_w * val
                w_totals[idx] += fold_w
    if not np.any(w_totals > 0.0):
        return None
    mean_scores = np.where(w_totals > 0.0, w_scores / np.maximum(w_totals, 1.0), -np.inf)
    return float(ridge_grid[int(np.argmax(mean_scores))])


def _fit_ridge_classifier(
    X_tr_raw: np.ndarray,
    y_tr: np.ndarray,
    groups_tr: Optional[np.ndarray],
    n_classes: int,
    ridge_grid: np.ndarray,
    standardize: bool,
    scoring: str,
    inner_seed: int,
) -> Tuple[np.ndarray, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    """Fit class-balanced scale-invariant ridge classifier on active features of one (fold, t_train)."""
    X_act, scale_vec, mu_unit, sd_unit, active = _scale_train_features(X_tr_raw, standardize)
    w, Y, y_bar = _build_balanced_targets(y_tr, n_classes)
    w_norm = w / float(np.sum(w))
    n_active = int(X_act.shape[1])

    if n_active == 0:
        W_act = np.zeros((0, Y.shape[1]), dtype=np.float64)
        x_bar = np.zeros(0, dtype=np.float64)
        return W_act, 1.0, y_bar, scale_vec, mu_unit, sd_unit, x_bar, active, False

    x_bar = w_norm @ X_act
    sqrt_w = np.sqrt(w)
    Xw = (X_act - x_bar[None, :]) * sqrt_w[:, None]
    Yw = (Y - y_bar[None, :]) * sqrt_w[:, None]

    x_scale = float(np.max(np.abs(Xw)))
    if x_scale <= _TINY:
        W_act = np.zeros((n_active, Y.shape[1]), dtype=np.float64)
        return W_act, 1.0, y_bar, scale_vec, mu_unit, sd_unit, x_bar, active, False

    U, s, Vt = np.linalg.svd(Xw / x_scale, full_matrices=False)
    s2 = s * s
    var_scale = float(np.sum(s2)) / float(n_active)

    alpha: Optional[float] = None
    fell_back = False
    if ridge_grid.size == 1:
        alpha = float(ridge_grid[0])
    elif groups_tr is not None:
        alpha = _select_ridge_inner_grouped(
            X_tr_raw, y_tr, groups_tr, n_classes, ridge_grid, standardize, scoring, inner_seed
        )
        if alpha is None:
            fell_back = True
    if alpha is None:
        alpha = _select_ridge_gcv_svd(U, s2, Yw, w_norm, var_scale, ridge_grid)

    lam = alpha * var_scale
    valid = s2 > max(_TINY, 1e-24 * float(s2[0]))
    filt = np.where(valid, s / np.where(valid, s2 + lam, 1.0), 0.0)
    W_act = (Vt.T * filt[None, :]) @ (U.T @ Yw)
    return W_act, x_scale, y_bar, scale_vec, mu_unit, sd_unit, x_bar, active, fell_back


def _score_predictions(
    scores: np.ndarray,
    y_te: np.ndarray,
    n_classes: int,
    scoring: str,
) -> float:
    """Compute balanced_accuracy, accuracy, or exact binary roc_auc on held-out fold."""
    if not np.all(np.isfinite(scores)):
        return float("nan")
    if scoring == "roc_auc":
        pos = y_te == 1
        n_pos = int(np.sum(pos))
        n_neg = int(y_te.size - n_pos)
        if n_pos == 0 or n_neg == 0:
            return float("nan")
        ranks = rankdata(scores[:, 0], method="average")
        auc = (float(np.sum(ranks[pos])) - 0.5 * n_pos * (n_pos + 1)) / float(n_pos * n_neg)
        return float(np.clip(auc, 0.0, 1.0))

    if n_classes == 2:
        y_pred = (scores[:, 0] >= 0.0).astype(np.int64)
    else:
        y_pred = np.argmax(scores, axis=1).astype(np.int64)

    if scoring == "accuracy":
        return float(np.mean(y_pred == y_te))

    recalls = []
    for c in range(n_classes):
        mask = y_te == c
        if np.any(mask):
            recalls.append(float(np.mean(y_pred[mask] == c)))
    return float(np.mean(recalls)) if recalls else float("nan")


def _evaluate_tgm_folds(
    X: np.ndarray,
    y_int: np.ndarray,
    n_classes: int,
    folds: List[Tuple[np.ndarray, np.ndarray]],
    group_codes: Optional[np.ndarray],
    ridge_grid: np.ndarray,
    standardize: bool,
    scoring: str,
    inner_base_seed: int,
) -> Tuple[np.ndarray, Dict[str, int]]:
    """Evaluate full (n_splits, n_times, n_times) temporal generalization tensor."""
    n_splits = len(folds)
    n_times = X.shape[2]
    per_fold = np.full((n_splits, n_times, n_times), np.nan, dtype=np.float64)
    inner_fallbacks = 0
    partial_test_folds = 0
    nonfinite_score_cells = 0

    for k, (tr, te) in enumerate(folds):
        y_tr = y_int[tr]
        y_te = y_int[te]
        if np.unique(y_tr).size < n_classes:
            continue
        if np.unique(y_te).size < n_classes:
            partial_test_folds += 1
        groups_tr = None if group_codes is None else group_codes[tr]
        X_te_all = X[te]  # (n_te, n_feat, n_times)
        for t_tr in range(n_times):
            inner_seed = int((inner_base_seed + k * n_times + t_tr) % (2**31 - 1))
            (
                W_act,
                x_scale,
                y_bar,
                scale_vec,
                mu_unit,
                sd_unit,
                x_bar,
                active,
                fell_back,
            ) = _fit_ridge_classifier(
                X[tr, :, t_tr],
                y_tr,
                groups_tr,
                n_classes,
                ridge_grid,
                standardize,
                scoring,
                inner_seed,
            )
            if fell_back:
                inner_fallbacks += 1
            if W_act.shape[0] == 0:
                scores_all = np.broadcast_to(
                    y_bar[None, None, :], (n_times, y_te.size, y_bar.size)
                )
            else:
                # Slice active features FIRST so inactive features never touch subtraction/division.
                X_te_act = X_te_all[:, active, :]
                with np.errstate(over="ignore", invalid="ignore"):
                    X_te_unit = (
                        (
                            X_te_act / scale_vec[active][None, :, None]
                            - mu_unit[active][None, :, None]
                        )
                        / sd_unit[active][None, :, None]
                        - x_bar[None, :, None]
                    ) / x_scale
                    scores_all = (
                        np.einsum("ijk,jl->kil", X_te_unit, W_act) + y_bar[None, None, :]
                    )
            for t_te in range(n_times):
                val = _score_predictions(scores_all[t_te], y_te, n_classes, scoring)
                if not np.isfinite(val) and not np.all(np.isfinite(scores_all[t_te])):
                    nonfinite_score_cells += 1
                per_fold[k, t_tr, t_te] = val
    return per_fold, {
        "inner_grouped_cv_fallbacks": inner_fallbacks,
        "partial_class_test_folds": partial_test_folds,
        "nonfinite_score_cells": nonfinite_score_cells,
    }


def _weighted_matrix_summary(
    per_fold: np.ndarray,
    fold_sizes: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Observation-weighted mean and reliability-weight SEM over outer folds."""
    _, n_t, _ = per_fold.shape
    mean_mat = np.full((n_t, n_t), np.nan, dtype=np.float64)
    sem_mat = np.full((n_t, n_t), np.nan, dtype=np.float64)
    w_all = fold_sizes.astype(np.float64)
    for i in range(n_t):
        for j in range(n_t):
            vals = per_fold[:, i, j]
            mask = np.isfinite(vals)
            if not np.any(mask):
                continue
            v = vals[mask]
            w = w_all[mask]
            w = w / float(np.sum(w))
            mu = float(np.sum(w * v))
            mean_mat[i, j] = mu
            sum_w2 = float(np.sum(w * w))
            if v.size > 1 and (1.0 - sum_w2) > 1e-12:
                w_var = float(np.sum(w * (v - mu) ** 2)) / (1.0 - sum_w2)
                sem_mat[i, j] = float(np.sqrt(max(0.0, w_var) * sum_w2))
            else:
                sem_mat[i, j] = float("nan")
    return mean_mat, sem_mat


def _run_tgm_surrogates(
    X: np.ndarray,
    y_int: np.ndarray,
    counts: np.ndarray,
    n_classes: int,
    n_splits: int,
    folds: List[Tuple[np.ndarray, np.ndarray]],
    fold_sizes: np.ndarray,
    group_codes: Optional[np.ndarray],
    ridge_grid: np.ndarray,
    standardize: bool,
    scoring: str,
    scheme: str,
    n_surr: int,
    obs_mat: np.ndarray,
    gen: np.random.Generator,
    func_name: str,
) -> Dict[str, Any]:
    """Run label-permutation surrogate null with Phipson-Smyth p-values and BH-FDR."""
    n_t = X.shape[2]
    p_mat = np.full((n_t, n_t), np.nan, dtype=np.float64)
    q_mat = np.full((n_t, n_t), np.nan, dtype=np.float64)
    p_diag = np.full(n_t, np.nan, dtype=np.float64)
    q_diag = np.full(n_t, np.nan, dtype=np.float64)
    s_diag_mean = np.full(n_t, np.nan, dtype=np.float64)
    s_diag_std = np.full(n_t, np.nan, dtype=np.float64)
    n_valid_mat = np.zeros((n_t, n_t), dtype=np.int64)

    if not np.any(np.isfinite(obs_mat)):
        return {
            "p_diagonal": p_diag,
            "q_diagonal": q_diag,
            "p_matrix": p_mat,
            "q_matrix": q_mat,
            "surrogate_diagonal_mean": s_diag_mean,
            "surrogate_diagonal_std": s_diag_std,
            "n_valid_surrogates_matrix": n_valid_mat.tolist(),
        }

    surr_stack = np.full((n_surr, n_t, n_t), np.nan, dtype=np.float64)
    for b in range(n_surr):
        y_perm = permute_labels(
            y_int,
            groups=group_codes if scheme == "within_group" else None,
            scheme=scheme,
            rng=gen,
        )
        inner_seed_b = int(gen.integers(0, 2**31 - 1))
        if scheme == "global":
            # Rebuild outer folds on y_perm with the exact same splitting rule so observed
            # and surrogate splits remain strictly exchangeable under class imbalance.
            folds_b = _build_tgm_folds(
                y_perm,
                counts,
                n_classes,
                n_splits,
                group_codes,
                gen,
                func_name,
                strict=False,
            )
            sizes_b = np.array([te.size for _, te in folds_b], dtype=np.int64)
        else:
            # Within-group permutation preserves per-group class counts identically.
            folds_b = folds
            sizes_b = fold_sizes
        pf, _ = _evaluate_tgm_folds(
            X,
            y_perm,
            n_classes,
            folds_b,
            group_codes,
            ridge_grid,
            standardize,
            scoring,
            inner_seed_b,
        )
        sm, _ = _weighted_matrix_summary(pf, sizes_b)
        surr_stack[b] = sm

    for i in range(n_t):
        for j in range(n_t):
            fin = surr_stack[np.isfinite(surr_stack[:, i, j]), i, j]
            n_valid_mat[i, j] = int(fin.size)
            if fin.size == 0 or not np.isfinite(obs_mat[i, j]):
                continue
            n_ge = _count_at_least_as_extreme(fin, float(obs_mat[i, j]), "greater")
            p_mat[i, j] = float(_p_from_count(n_ge, int(fin.size), "greater"))
            if i == j:
                p_diag[i] = p_mat[i, i]
                s_diag_mean[i] = float(np.mean(fin))
                s_diag_std[i] = float(np.std(fin, ddof=1)) if fin.size > 1 else float("nan")

    fin_d = np.isfinite(p_diag)
    if np.any(fin_d):
        q_diag[fin_d] = fdr_correct(p_diag[fin_d], method="bh")
    fin_m = np.isfinite(p_mat)
    if np.any(fin_m):
        q_mat[fin_m] = fdr_correct(p_mat[fin_m], method="bh")

    return {
        "p_diagonal": p_diag,
        "q_diagonal": q_diag,
        "p_matrix": p_mat,
        "q_matrix": q_mat,
        "surrogate_diagonal_mean": s_diag_mean,
        "surrogate_diagonal_std": s_diag_std,
        "n_valid_surrogates_matrix": n_valid_mat.tolist(),
    }
