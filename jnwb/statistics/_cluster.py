"""The cluster-based permutation test."""

from __future__ import annotations

import warnings
from typing import Any, Dict, List, Optional, Tuple, Union
import numpy as np
from scipy import ndimage, sparse, stats
from .._parallel import parallel_map, spawn_seeds
from .._rng import Default, RNGLike, surrogate_rng
from .._spread import is_constant as _is_constant
from ..permutation import (
    _count_at_least_as_extreme,
    _permute_from_plan,
    _within_group_plan,
)


def _finite_t(m: np.ndarray, se: np.ndarray, constant: np.ndarray,
              exact_m: np.ndarray) -> np.ndarray:
    """t = m / se, answering zero-SE points as 0.0 (zero diff) or NaN (constant non-zero diff)."""
    degenerate = constant | ~(se > 0)
    t = np.divide(m, se, out=np.zeros_like(m), where=~degenerate)
    if np.any(degenerate):
        m_d = np.where(constant, exact_m, m)
        t = np.where(degenerate, np.where(m_d == 0, 0.0, np.nan), t)
    return t


def _calc_t_paired(d: np.ndarray) -> np.ndarray:
    n = d.shape[0]
    m = np.mean(d, axis=0)
    v = np.var(d, axis=0, ddof=1)
    se = np.sqrt(v / n)
    return _finite_t(m, se, _is_constant(d, axis=0), d[0])


def _calc_t_unpaired(x1: np.ndarray, x2: np.ndarray) -> np.ndarray:
    n_a, n_b = x1.shape[0], x2.shape[0]
    m1, m2 = np.mean(x1, axis=0), np.mean(x2, axis=0)
    v1, v2 = np.var(x1, axis=0, ddof=1), np.var(x2, axis=0, ddof=1)
    se = np.sqrt(v1 / n_a + v2 / n_b)
    constant = _is_constant(x1, axis=0) & _is_constant(x2, axis=0)
    return _finite_t(m1 - m2, se, constant, x1[0] - x2[0])


def _parse_adjacency(adjacency: Any, trailing_shape: tuple[int, ...]) -> Optional[Tuple[str, Any]]:
    """Normalize ``adjacency`` into ``('structure', ndarray)`` or ``('graph', csr_matrix)``."""
    if adjacency is None:
        return None
    if sparse.issparse(adjacency):
        mat = sparse.csr_matrix(adjacency, dtype=bool)
        n_feat = int(np.prod(trailing_shape))
        if mat.ndim != 2 or mat.shape != (n_feat, n_feat):
            raise ValueError(
                f"cluster_permutation_test: sparse adjacency must have shape ({n_feat}, {n_feat}); "
                f"got {mat.shape}."
            )
        return ("graph", mat)
    arr = np.asarray(adjacency, dtype=bool)
    n_feat = int(np.prod(trailing_shape))
    if arr.ndim == 2 and arr.shape == (n_feat, n_feat) and not (
        len(trailing_shape) == 2 and all(d <= 3 for d in arr.shape)
    ):
        return ("graph", sparse.csr_matrix(arr))
    if arr.ndim == len(trailing_shape) and all(d <= 3 for d in arr.shape):
        return ("structure", arr)
    raise ValueError(
        f"cluster_permutation_test: adjacency must be a {len(trailing_shape)}-D structuring element "
        f"(axis lengths <= 3) or a ({n_feat}, {n_feat}) feature graph; got shape {arr.shape}."
    )


def _label_mask(mask: np.ndarray, adj_spec: Optional[Tuple[str, Any]]) -> Tuple[np.ndarray, int]:
    if adj_spec is None:
        return ndimage.label(mask)
    kind, obj = adj_spec
    if kind == "structure":
        return ndimage.label(mask, structure=obj)
    # Graph adjacency over flattened trailing dimensions
    active = np.flatnonzero(mask.ravel())
    if active.size == 0:
        return np.zeros(mask.shape, dtype=np.int32), 0
    sub = obj[active][:, active]
    n_comp, labels_active = sparse.csgraph.connected_components(sub, directed=False, return_labels=True)
    labeled = np.zeros(mask.size, dtype=np.int32)
    labeled[active] = labels_active + 1
    return labeled.reshape(mask.shape), int(n_comp)


def _labelled_maps(
    t_map: np.ndarray,
    threshold: float,
    tail: str,
    adj_spec: Optional[Tuple[str, Any]] = None,
) -> List[Tuple[np.ndarray, int]]:
    maps = []
    if tail in ("both", "greater"):
        maps.append(_label_mask(t_map > threshold, adj_spec))
    if tail in ("both", "less"):
        maps.append(_label_mask(t_map < -threshold, adj_spec))
    return maps


def _cluster_sums(t_map: np.ndarray, labeled: np.ndarray, n_labels: int) -> List[float]:
    """Sum of ``t_map`` over each label ``1..n_labels``, in label order."""
    flat = labeled.ravel()
    points = np.flatnonzero(flat)
    points = points[np.argsort(flat[points], kind="stable")]
    values = t_map.ravel()[points]
    bounds = np.concatenate(([0], np.cumsum(np.bincount(flat[points], minlength=n_labels + 1)[1:])))
    return [float(np.sum(values[bounds[i]:bounds[i + 1]])) for i in range(n_labels)]


def _extract_clusters(
    t_map: np.ndarray,
    threshold: float,
    tail: str,
    adj_spec: Optional[Tuple[str, Any]] = None,
) -> List[Tuple[float, np.ndarray]]:
    found = []
    for labeled, n_labels in _labelled_maps(t_map, threshold, tail, adj_spec):
        sums = _cluster_sums(t_map, labeled, n_labels)
        found.extend((s, labeled == i) for i, s in enumerate(sums, start=1))
    return found


def _extremal_cluster_stat(
    t_map: np.ndarray,
    threshold: float,
    tail: str,
    adj_spec: Optional[Tuple[str, Any]] = None,
) -> float:
    if t_map.ndim == 1 and adj_spec is None:
        return _extremal_cluster_stat_1d(t_map, threshold, tail)
    sums = [s for labeled, n_labels in _labelled_maps(t_map, threshold, tail, adj_spec)
            for s in _cluster_sums(t_map, labeled, n_labels)]
    if len(sums) == 0:
        return 0.0
    if tail == "greater":
        return max(sums)
    return min(sums) if tail == "less" else max(abs(s) for s in sums)


def _paired_perm_t(
    perm_rng: np.random.Generator,
    diff: np.ndarray,
    diff_2d: np.ndarray,
    sum_diff2: np.ndarray,
    flip_shape: tuple,
    n_obs: int,
    zero_diff: np.ndarray,
    abs_const_nz: np.ndarray,
    has_abs_const_nz: bool,
    block_codes: Optional[np.ndarray] = None,
    n_blocks: int = 0,
) -> np.ndarray:
    if block_codes is not None:
        block_flips = perm_rng.choice([-1.0, 1.0], size=n_blocks)
        flips = block_flips[block_codes].reshape(flip_shape)
    else:
        flips = perm_rng.choice([-1.0, 1.0], size=flip_shape)
    sum_d = (flips.ravel() @ diff_2d).reshape(diff.shape[1:])
    m = sum_d / n_obs
    v = np.maximum(sum_diff2 - sum_d * m, 0.0) / (n_obs - 1)
    cancel = (~zero_diff) & (sum_diff2 > 0) & (v * (n_obs - 1) <= 1e-8 * sum_diff2)
    if np.any(cancel):
        flat_cancel = cancel.ravel()
        sub = diff_2d[:, flat_cancel] * flips.ravel()[:, None]
        v_flat = v.ravel().copy()
        v_flat[flat_cancel] = np.var(sub, axis=0, ddof=1)
        v = v_flat.reshape(v.shape)
    se = np.sqrt(v / n_obs)
    constant = zero_diff
    exact_m = np.zeros_like(m)
    if has_abs_const_nz:
        sub_d = diff[:, abs_const_nz] * flips.reshape(n_obs, 1)
        c_nz = _is_constant(sub_d, axis=0)
        constant = zero_diff.copy()
        constant[abs_const_nz] = c_nz
        exact_m[abs_const_nz] = np.where(c_nz, sub_d[0], 0.0)
    return _finite_t(m, se, constant, exact_m)


def _unpaired_perm_t(
    perm_rng: np.random.Generator,
    orig_labels: np.ndarray,
    perm_plan,
    pooled: np.ndarray,
    pooled_c: np.ndarray,
    pooled_c_sq: np.ndarray,
    mu: np.ndarray,
    S_total_c: np.ndarray,
    SS_total_c: np.ndarray,
    all_const: np.ndarray,
    n1: int,
    n2: int,
) -> np.ndarray:
    p_labels = _permute_from_plan(orig_labels, perm_plan, perm_rng) if perm_plan is not None else perm_rng.permutation(orig_labels)
    w = (p_labels == 0).astype(float)
    if pooled_c.ndim == 2:
        s1, ss1 = w @ pooled_c, w @ pooled_c_sq
    else:
        s1 = (w @ pooled_c.reshape(w.size, -1)).reshape(mu.shape)
        ss1 = (w @ pooled_c_sq.reshape(w.size, -1)).reshape(mu.shape)
    s2, ss2 = S_total_c - s1, SS_total_c - ss1
    m1, m2 = s1 / n1, s2 / n2
    v1 = np.maximum(ss1 - s1 * m1, 0.0) / (n1 - 1)
    v2 = np.maximum(ss2 - s2 * m2, 0.0) / (n2 - 1)
    c1 = (~all_const) & (ss1 > 0) & (v1 * (n1 - 1) <= 1e-8 * ss1)
    if np.any(c1):
        idx0_c = np.flatnonzero(p_labels == 0)
        v1_f = v1.ravel().copy()
        v1_f[c1.ravel()] = np.var(pooled[idx0_c][:, c1], axis=0, ddof=1)
        v1 = v1_f.reshape(v1.shape)
    c2 = (~all_const) & (ss2 > 0) & (v2 * (n2 - 1) <= 1e-8 * ss2)
    if np.any(c2):
        idx1_c = np.flatnonzero(p_labels == 1)
        v2_f = v2.ravel().copy()
        v2_f[c2.ravel()] = np.var(pooled[idx1_c][:, c2], axis=0, ddof=1)
        v2 = v2_f.reshape(v2.shape)
    se = np.sqrt(v1 / n1 + v2 / n2)
    md = m1 - m2
    suspected = all_const | (se <= 1e-12 * (np.abs(md) + np.abs(mu) + 1e-30))
    if not np.any(suspected):
        return md / se
    idx0 = np.flatnonzero(p_labels == 0)
    idx1 = np.flatnonzero(p_labels == 1)
    constant = np.zeros(md.shape, dtype=bool)
    sub = pooled[:, suspected]
    constant[suspected] = _is_constant(sub[idx0], axis=0) & _is_constant(sub[idx1], axis=0)
    exact_m = np.zeros_like(md)
    if np.any(constant):
        exact_m[constant] = pooled[idx0[0], constant] - pooled[idx1[0], constant]
    return _finite_t(md, se, constant, exact_m)


def _prepare_unpaired_cluster_inputs(
    X_arr: np.ndarray,
    Y_arr: np.ndarray,
    groups: Optional[Union[np.ndarray, Tuple[np.ndarray, np.ndarray]]],
    scheme: str,
    rng: np.random.Generator,
    seed_entropy: Optional[int],
) -> Dict[str, Any]:
    """Validate and precompute arrays for independent-sample cluster permutations."""
    if X_arr.shape[1:] != Y_arr.shape[1:]:
        raise ValueError(
            f"Independent cluster permutation requires matching trailing dimensions; "
            f"got {X_arr.shape[1:]} vs {Y_arr.shape[1:]}."
        )
    n1, n2 = X_arr.shape[0], Y_arr.shape[0]
    if n1 < 2 or n2 < 2:
        raise ValueError(f"Independent cluster permutation requires at least 2 samples per group; got {n1}, {n2}.")
    pooled = np.concatenate([X_arr, Y_arr], axis=0)
    n_total = n1 + n2
    orig_labels = np.array([0] * n1 + [1] * n2)

    if groups is not None:
        if isinstance(groups, tuple):
            if len(groups) != 2:
                raise ValueError("Tuple groups must have length 2 (groups_X, groups_Y).")
            gX, gY = np.asarray(groups[0]), np.asarray(groups[1])
            if gX.shape[0] != n1 or gY.shape[0] != n2:
                raise ValueError(f"Tuple groups lengths ({gX.shape[0]}, {gY.shape[0]}) do not match ({n1}, {n2}).")
            pooled_groups = np.concatenate([gX, gY], axis=0)
        else:
            pooled_groups = np.asarray(groups)
            if pooled_groups.shape[0] != n_total:
                raise ValueError(f"groups length {pooled_groups.shape[0]} != total samples {n_total}.")
    else:
        if scheme == "within_group":
            raise ValueError("scheme='within_group' requires groups to be specified.")
        pooled_groups = None

    perm_plan = (
        _within_group_plan(orig_labels, pooled_groups, func_name="permute_labels")[0]
        if scheme == "within_group"
        else None
    )
    mu = np.mean(pooled, axis=0)
    pooled_c = pooled - mu
    pooled_c_sq = pooled_c ** 2
    return {
        "rng": rng, "seed_entropy": seed_entropy, "X_arr": X_arr, "Y_arr": Y_arr,
        "scheme": scheme, "n1": n1, "n2": n2, "orig_labels": orig_labels,
        "perm_plan": perm_plan, "pooled": pooled, "pooled_c": pooled_c,
        "pooled_c_sq": pooled_c_sq, "mu": mu,
        "S_total_c": np.sum(pooled_c, axis=0),
        "SS_total_c": np.sum(pooled_c_sq, axis=0),
        "all_const": _is_constant(pooled, axis=0),
    }


def _resolve_cluster_threshold(
    threshold: Any,
    cluster_alpha: Optional[float],
    tail: str,
    df: int,
) -> float:
    if cluster_alpha is not None:
        if threshold is not None and not isinstance(threshold, Default):
            raise ValueError(
                "cluster_permutation_test: pass either threshold or cluster_alpha, not both."
            )
        if isinstance(cluster_alpha, (bool, np.bool_)) or not np.isfinite(cluster_alpha) or not (0.0 < float(cluster_alpha) < 1.0):
            raise ValueError(
                f"cluster_permutation_test: cluster_alpha must be finite in (0, 1); got {cluster_alpha!r}."
            )
        p_tail = 0.5 * float(cluster_alpha) if tail == "both" else float(cluster_alpha)
        return float(stats.t.isf(p_tail, df=max(1, df)))
    if threshold is None:
        raise ValueError(
            "cluster_permutation_test: threshold cannot be None unless cluster_alpha is provided."
        )
    thresh = float(threshold.value if isinstance(threshold, Default) else threshold)
    if not np.isfinite(thresh) or thresh <= 0:
        raise ValueError(
            "cluster_permutation_test: threshold must be finite and strictly positive; "
            f"got {thresh!r}."
        )
    return thresh


def _prepare_cluster_inputs(
    X: np.ndarray,
    Y: np.ndarray,
    paired: bool,
    groups: Optional[Union[np.ndarray, Tuple[np.ndarray, np.ndarray]]],
    scheme: Optional[str],
    threshold: Any,
    cluster_alpha: Optional[float],
    adjacency: Optional[Any],
    n_permutations: int,
    tail: str,
    rng: RNGLike,
) -> Dict[str, Any]:
    """Validate arguments and prepare arrays and group plan for :func:`cluster_permutation_test`."""
    if n_permutations < 1:
        raise ValueError(f"n_permutations must be >= 1; got {n_permutations}.")
    if tail not in ("both", "greater", "less"):
        raise ValueError(f"tail must be 'both', 'greater', or 'less'; got {tail!r}.")
    rng, seed_entropy = surrogate_rng(rng, "cluster_permutation_test")

    X_arr = np.asarray(X, dtype=float)
    Y_arr = np.asarray(Y, dtype=float)

    # isfinite, not isnan. An Inf sample used to pass this guard and then drive the
    # variance at its point to NaN, where `out=np.zeros_like(m)` left the pre-filled 0.0 --
    # so an infinite observation guaranteed its point joined no cluster. Inf and NaN are
    # both non-estimable, and are rejected identically.
    if not (np.isfinite(X_arr).all() and np.isfinite(Y_arr).all()):
        raise ValueError(
            "cluster_permutation_test: X and Y must be finite; "
            "drop or repair NaN or infinite values first."
        )

    if threshold is not None and not isinstance(threshold, Default):
        if not np.isfinite(float(threshold)):
            raise ValueError(f"cluster_permutation_test: threshold must be finite; got {threshold!r}.")

    explicit_scheme = scheme
    if scheme is None:
        if paired:
            scheme = "block" if groups is not None else "global"
        else:
            scheme = "within_group" if groups is not None else "global"
    elif scheme not in ("global", "within_group", "block"):
        raise ValueError(f"scheme must be 'global', 'within_group', or 'block'; got {scheme!r}.")

    adj_spec = _parse_adjacency(adjacency, X_arr.shape[1:])

    if paired:
        if explicit_scheme == "within_group":
            raise ValueError(
                "cluster_permutation_test: paired=True does not support scheme='within_group'; "
                "pass scheme='block' (with groups), scheme='global', or scheme=None."
            )
        if X_arr.shape != Y_arr.shape:
            raise ValueError(f"Paired cluster permutation requires identical shapes; got {X_arr.shape} vs {Y_arr.shape}.")
        n_obs = X_arr.shape[0]
        if n_obs < 2:
            raise ValueError(f"Paired cluster permutation requires at least 2 samples; got {n_obs}.")
        diff = X_arr - Y_arr
        block_codes: Optional[np.ndarray] = None
        n_blocks = 0
        if groups is not None:
            groups_arr = np.asarray(groups)
            if groups_arr.ndim != 1 or groups_arr.shape[0] != n_obs:
                raise ValueError(
                    f"Paired groups must be 1-D with length {n_obs}; got shape {groups_arr.shape}."
                )
            if scheme == "block":
                uniq_g, block_codes = np.unique(groups_arr, return_inverse=True)
                n_blocks = int(uniq_g.size)
                if n_blocks < 2:
                    raise ValueError(
                        f"Paired block sign-flip requires at least 2 distinct groups; got {n_blocks}."
                    )
            elif explicit_scheme == "global":
                warnings.warn(
                    "cluster_permutation_test: groups was passed with paired=True and "
                    "scheme='global'; ignoring groups and flipping individual pairs.",
                    UserWarning,
                    stacklevel=3,
                )
        elif scheme == "block":
            raise ValueError("scheme='block' requires groups to be specified.")
        thresh_val = _resolve_cluster_threshold(threshold, cluster_alpha, tail, n_obs - 1)
        return {
            "rng": rng, "seed_entropy": seed_entropy, "X_arr": X_arr, "Y_arr": Y_arr,
            "scheme": scheme, "n_obs": n_obs, "diff": diff,
            "threshold_used": thresh_val, "adj_spec": adj_spec,
            "block_codes": block_codes, "n_blocks": n_blocks,
            "flip_shape": (n_obs, *([1] * (diff.ndim - 1))),
            "diff_2d": diff.reshape(n_obs, -1),
            "sum_diff2": np.sum(diff ** 2, axis=0),
            "zero_diff": (zero_diff := np.all(diff == 0, axis=0)),
            "abs_const_nz": (abs_const_nz := _is_constant(np.abs(diff), axis=0) & ~zero_diff),
            "has_abs_const_nz": bool(np.any(abs_const_nz)),
        }

    if scheme == "block":
        raise ValueError("scheme='block' is only supported for paired=True; use 'within_group' for unpaired.")
    prep = _prepare_unpaired_cluster_inputs(X_arr, Y_arr, groups, scheme, rng, seed_entropy)
    prep["threshold_used"] = _resolve_cluster_threshold(
        threshold, cluster_alpha, tail, prep["n1"] + prep["n2"] - 2
    )
    prep["adj_spec"] = adj_spec
    return prep


def cluster_permutation_test(
    X: np.ndarray,
    Y: np.ndarray,
    *,
    paired: bool = False,
    groups: Optional[Union[np.ndarray, Tuple[np.ndarray, np.ndarray]]] = None,
    scheme: Optional[str] = None,
    threshold: float = Default(2.0),
    cluster_alpha: Optional[float] = None,
    adjacency: Optional[Any] = None,
    n_permutations: int = 1000,
    tail: str = "both",
    rng: RNGLike = 0,
    n_jobs: int = 1,
) -> Dict[str, Any]:
    """Non-parametric cluster-based permutation test for multidimensional signals (Maris & Oostenveld, 2007).

    Identifies spatiotemporal or spectrotemporal clusters exceeding a cluster-forming threshold,
    evaluating their significance against a null distribution of the maximum cluster-level statistic
    formed under paired (sign-flip), paired-block (cluster sign-flip), independent (label-shuffle),
    or grouped (within-group restricted) exchangeability schemes.

    Multiple comparisons across time, frequency, and channels are controlled via the maximum-cluster
    statistic (family-wise error rate control).

    Finite Monte Carlo p-values are computed with exact pseudo-count correction:
        p = (1 + k) / (B + 1)
    where k is the number of permutation draws at least as extreme as the observed cluster,
    with tol = 100 * eps * |observed_stat| so that a draw reproducing the observed split with
    its sum taken in another order counts:
        - For tail='greater': k = sum(max_null_stats >= observed_stat - tol)
        - For tail='less':    k = sum(max_null_stats <= observed_stat + tol)
        - For tail='both':    k = sum(max_null_stats >= abs(observed_stat) - tol)

    Args:
        X: Sample array for condition 1, shape (n_samples_X, ...).
        Y: Sample array for condition 2, shape (n_samples_X, ...) if paired=True,
            or (n_samples_Y, ...) if paired=False. Trailing dimensions must match X.
        paired: If True, tests paired differences (X - Y) via random sign-flipping.
            If False, tests independent samples (Welch unequal-variance t-test) via condition label shuffling.
        groups: Group identifiers for exchangeability restriction (e.g. session_id or subject_id).
            - When paired=True: Array of shape (n_samples_X,). Defaults to ``scheme='block'``
              (all pairs sharing a group flip sign together, preserving within-group dependence).
              Pass ``scheme='global'`` explicitly to ignore ``groups`` (emits a ``UserWarning``).
            - When paired=False: Either a tuple (groups_X, groups_Y) matching X and Y samples,
              or a single array of shape (n_samples_X + n_samples_Y,).
            Required when scheme='within_group' or scheme='block'.
        scheme: Explicit exchangeability scheme:
            - 'global': Unrestricted sign flips (paired=True) or label shuffle (paired=False).
            - 'block': Paired group-level sign flips (paired=True only; default when groups is
              provided with paired=True).
            - 'within_group': Condition labels shuffled strictly within each group/session
              (paired=False only; default when groups is provided with paired=False).
        threshold: Cluster-forming threshold (positive float) applied to point-wise t-statistics
            (|t| > threshold). Mutually exclusive with explicit ``cluster_alpha``.
        cluster_alpha: Optional point-wise alpha in (0, 1) to calibrate the cluster-forming
            Student-t threshold from degrees of freedom (two-sided for tail='both', one-sided
            otherwise). Cannot be combined with an explicit ``threshold``.
        adjacency: Optional spatial/feature connectivity for clustering across trailing axes:
            either a structuring element matching ``X.shape[1:]`` dimensionality (axes <= 3)
            for ``scipy.ndimage.label``, or a 2-D ``(n_features, n_features)`` graph adjacency
            matrix for ``scipy.sparse.csgraph.connected_components``.
        n_permutations: Number of permutation draws (default: 1000). Must be >= 1.
        tail: One of 'both' (positive and negative clusters), 'greater' (positive clusters only),
            or 'less' (negative clusters only). Default is 'both'.
        rng: An explicit numpy.random.Generator instance (e.g. np.random.default_rng(seed)).
        n_jobs: CPU workers for the permutation loop. Default 1 (serial); -1 uses every
            core. Results are identical for any n_jobs, because each permutation is
            seeded from `rng` before the loop starts.

    Returns:
        Dict with:
        - 'stat_map': Observed point-wise t-statistic map, shape X.shape[1:].
        - 'clusters': List of dicts, each describing an identified cluster:
            - 'statistic': Float, sum of point-wise t-statistics in the cluster.
            - 'p_value': Float, exact finite Monte Carlo p-value in (0, 1].
            - 'mask': Boolean ndarray with shape X.shape[1:], indicating cluster members.
        - 'max_null_stats': 1D ndarray of length `n_permutations`, containing the extremal cluster
            statistic under each null permutation draw (maximum for 'greater', minimum for 'less',
            or maximum absolute value for 'both').
        - 'scheme': the exchangeability scheme the null drew under (``'global'``, ``'block'``,
            or ``'within_group'``).
        - 'threshold_used': Float, the cluster-forming t-threshold applied.
        - 'surrogate_seed_entropy': the entropy the permutation seeds ran on: the seed for an
            int ``rng``, the fresh OS entropy drawn for ``rng=None``, None for a ``Generator``.

    Raises:
        ValueError: If inputs have mismatched shapes, threshold is NaN, infinite or <= 0,
            n_permutations < 1,
            invalid tail specification, or invalid group configuration.
        TypeError: If rng is provided but not an instance of numpy.random.Generator.

    References:
        Maris, E., & Oostenveld, R. (2007). Nonparametric statistical testing of EEG- and
        MEG-data. J. Neurosci. Methods. doi:10.1016/j.jneumeth.2007.03.024 -- the
        cluster-based permutation test: the sum of t within each suprathreshold cluster,
        tested against the permutation distribution of the largest cluster statistic.
        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be zero.
        Stat. Appl. Genet. Mol. Biol. doi:10.2202/1544-6115.1585 -- the p-value
        ``(1 + k) / (B + 1)`` over B random permutations.
    """
    prep = _prepare_cluster_inputs(
        X, Y, paired, groups, scheme, threshold, cluster_alpha, adjacency, n_permutations, tail, rng,
    )
    rng = prep["rng"]
    seed_entropy = prep["seed_entropy"]
    scheme = prep["scheme"]
    thresh_val = prep["threshold_used"]
    adj_spec = prep["adj_spec"]

    # 1. Observed statistic map and clusters
    obs_t = _calc_t_paired(prep["diff"]) if paired else _calc_t_unpaired(prep["X_arr"], prep["Y_arr"])
    n_degenerate = int(np.isnan(obs_t).sum())
    if n_degenerate:
        warnings.warn(
            f"cluster_permutation_test: {n_degenerate} point(s) have a constant non-zero "
            "difference across observations, so the t statistic there is undefined (zero "
            "standard error). They are reported as NaN and take part in no cluster.",
            RuntimeWarning,
            stacklevel=2,
        )
    obs_clusters = _extract_clusters(obs_t, thresh_val, tail, adj_spec)

    # One seed per permutation, drawn before any worker starts, so permutation b uses
    # the same randomness whether this runs serially or across twelve cores. Advancing
    # the shared generator inside the loop would tie the result to scheduling order.
    permutation_seeds = spawn_seeds(rng, n_permutations)

    def _one_permutation(seed: np.random.SeedSequence) -> float:
        perm_rng = np.random.default_rng(seed)
        if paired:
            p_t = _paired_perm_t(
                perm_rng, prep["diff"], prep["diff_2d"], prep["sum_diff2"],
                prep["flip_shape"], prep["n_obs"], prep["zero_diff"],
                prep["abs_const_nz"], prep["has_abs_const_nz"],
                prep["block_codes"], prep["n_blocks"],
            )
        else:
            p_t = _unpaired_perm_t(
                perm_rng, prep["orig_labels"], prep["perm_plan"], prep["pooled"],
                prep["pooled_c"], prep["pooled_c_sq"], prep["mu"], prep["S_total_c"],
                prep["SS_total_c"], prep["all_const"], prep["n1"], prep["n2"],
            )

        # A null draw needs only the extremal sum, never a cluster mask.
        return _extremal_cluster_stat(p_t, thresh_val, tail, adj_spec)

    max_null_stats = np.asarray(
        parallel_map(_one_permutation, permutation_seeds, n_jobs=n_jobs), dtype=float
    )

    # 3. Exact finite Monte Carlo p-values with (1 + k) / (B + 1)
    cluster_results: List[Dict[str, Union[float, np.ndarray]]] = []
    for stat, mask in obs_clusters:
        # 'both' compares |stat| with a null that is already a maximum of |sums|.
        if tail == "less":
            k = _count_at_least_as_extreme(max_null_stats, stat, "less")
        else:
            k = _count_at_least_as_extreme(max_null_stats, abs(stat), "greater")
        p_val = (1.0 + k) / (n_permutations + 1.0)
        cluster_results.append({
            'statistic': stat,
            'p_value': float(p_val),
            'mask': mask,
        })

    # Sort clusters by statistical prominence (largest absolute sum first)
    cluster_results.sort(key=lambda c: abs(c['statistic']), reverse=True)

    return {
        'stat_map': obs_t,
        'clusters': cluster_results,
        'max_null_stats': max_null_stats,
        'scheme': scheme,
        'threshold_used': thresh_val,
        'surrogate_seed_entropy': seed_entropy,
    }


def _extremal_cluster_stat_1d(t_map: np.ndarray, threshold: float, tail: str) -> float:
    """Fast 1-D extremal cluster sum without ``scipy.ndimage.label``."""
    sums: List[float] = []
    if tail in ("both", "greater"):
        above = t_map > threshold
        if above.any():
            m = np.empty(t_map.size + 2, dtype=np.int8)
            m[0] = 0
            m[-1] = 0
            m[1:-1] = above
            d = np.diff(m)
            for s, e in zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()):
                sums.append(float(t_map[s:e].sum()))
    if tail in ("both", "less"):
        below = t_map < -threshold
        if below.any():
            m = np.empty(t_map.size + 2, dtype=np.int8)
            m[0] = 0
            m[-1] = 0
            m[1:-1] = below
            d = np.diff(m)
            for s, e in zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()):
                sums.append(float(t_map[s:e].sum()))
    if not sums:
        return 0.0
    if tail == "greater":
        return max(sums)
    if tail == "less":
        return min(sums)
    return max(abs(s) for s in sums)
