"""Canonical label-permutation primitive for null construction.

A decoder scored with grouped cross-validation (for example leave-one-cycle-out) but compared
against an ungrouped `rng.permutation(y)` null has an exchangeability mismatch between the test
statistic and its null. This module provides a single, shared, explicit-scheme primitive so
grouped nulls cannot silently fall back to ungrouped shuffles.

Every call site MUST name a `scheme` explicitly -- there is no default. A bare
`rng.permutation(y)` inside grouped/session-structured decoding produces that mismatch.
"""
from __future__ import annotations

import hashlib
from typing import Any, Iterable, Optional, Sequence, Tuple

import numpy as np

from ._bins import refuse_nonfinite_times
from ._rng import (
    Default, REQUIRED, RNGLike, resolve_rng, resolve_seed_alias, sklearn_random_state,
)

SCHEMES = ("within_group", "global")


def _isna_mask(arr: np.ndarray) -> np.ndarray:
    """Boolean mask of missing entries (None or NaN) without importing pandas."""
    if arr.dtype.kind in "fc":
        return np.isnan(arr)
    if arr.dtype.kind == "O":
        return np.array(
            [x is None or (isinstance(x, (float, np.floating)) and np.isnan(x)) for x in arr.flat],
            dtype=bool,
        ).reshape(arr.shape)
    return np.zeros(arr.shape, dtype=bool)

#: Relative width within which a null draw equals the observed statistic: 100 machine
#: epsilons of the observed value, the tolerance ``scipy.stats.permutation_test`` uses to
#: detect "numerically distinct but theoretically equal values in the null distribution".
_TIE_RTOL = 100.0 * float(np.finfo(float).eps)

_TAILS = ("greater", "less", "two-sided")


def _count_at_least_as_extreme(null, observed, alternative: str, *, atol: float = 0.0) -> int:
    """Number of null draws at least as extreme as ``observed``, ties within round-off included.

    A draw that reproduces the observed statistic, such as a permutation that swaps tied
    values, computes the same number with its terms summed in another order and can land an
    ulp on the wrong side of it. A bare ``>=`` then skips the draw and the p-value
    ``(1 + k) / (B + 1)`` comes out too small. A draw counts when it is within
    ``tol = max(atol, _TIE_RTOL * |observed|)`` of the observed value on the extreme side:

    - ``'greater'``: ``null >= observed - tol``;
    - ``'less'``: ``null <= observed + tol``;
    - ``'two-sided'``: the smaller of those two counts. The two-sided p is twice the p of
      that tail, capped at 1; :func:`_p_from_count` forms it.

    ``_TIE_RTOL`` is 100 machine epsilons, scipy's width. It is round-off: a draw of untied
    continuous data lands that close to the observed value with probability of order
    1e-14, so such data count the same draws as a bare comparison. ``atol`` is for a
    caller that can bound the round-off of a statistic that cancels towards zero, where a
    width relative to the value is too narrow; the mean differences of
    :mod:`jnwb.statistics` pass one. NaN draws never count.
    """
    if alternative not in _TAILS:
        raise ValueError(f"alternative must be one of {list(_TAILS)}; got {alternative!r}")
    null = np.asarray(null, dtype=float)
    obs = float(observed)
    tol = _tie_width(obs, atol)
    upper = int(np.count_nonzero(null >= obs - tol))
    lower = int(np.count_nonzero(null <= obs + tol))
    if alternative == "greater":
        return upper
    elif alternative == "less":
        return lower
    else:
        return min(upper, lower)


def _p_from_count(count, n_draws: int, alternative: str) -> float:
    """Permutation p from a count of :func:`_count_at_least_as_extreme` over ``n_draws`` draws.

    One-sided: ``(1 + count) / (n_draws + 1)``. Two-sided: ``min(1, 2 min(p_greater, p_less))``,
    which is ``min(1, 2 (1 + count) / (n_draws + 1))`` for the smaller-tail count that
    ``'two-sided'`` returns. ``n_draws`` is the number of draws the count was taken over;
    `_p_from_null` in :mod:`jnwb.jrsa` passes the draws that are not NaN.
    """
    if alternative not in _TAILS:
        raise ValueError(f"alternative must be one of {list(_TAILS)}; got {alternative!r}")
    p = (1.0 + count) / (n_draws + 1.0)
    return min(1.0, 2.0 * p) if alternative == "two-sided" else float(p)


def _tie_width(observed, atol: float = 0.0):
    """``max(atol, _TIE_RTOL * |observed|)``, elementwise for an array."""
    return np.maximum(float(atol), _TIE_RTOL * np.abs(observed))


def random_derangement(n: int, rng: np.random.Generator) -> np.ndarray:
    """Uniform random derangement of ``range(n)`` via rejection sampling."""
    identity = np.arange(n)
    while True:
        perm = rng.permutation(n)
        if not np.any(perm == identity):
            return perm


def _count_each_at_least_as_extreme(values, *, atol: float = 0.0) -> np.ndarray:
    """For every element ``v`` of ``values``, the number of elements at least ``v`` by the
    rule of ``_count_at_least_as_extreme(values, v, 'greater', atol=atol)``.

    One sort and one binary search per element, O(n log n) where calling that function once
    per element is O(n^2); the counts are the same integers. ``values`` must be finite.
    """
    values = np.asarray(values, dtype=float)
    if not np.all(np.isfinite(values)):
        raise ValueError("values must be finite")
    thresholds = values - _tie_width(values, atol)
    ordered = np.sort(values)
    return values.size - np.searchsorted(ordered, thresholds, side="left")


def _refuse_missing_groups(groups, func_name: str) -> None:
    """Refuse a group array holding NaN or None: a missing id equals no group, so its samples
    would keep their labels unpermuted and nothing would say so."""
    missing = int(np.count_nonzero(_isna_mask(np.asarray(groups))))
    if missing:
        raise ValueError(
            f"{func_name}: groups holds {missing} missing label(s) (NaN or None); every sample "
            "needs a group id, since a missing id matches no group and its sample is never permuted."
        )


def _within_group_plan(y, groups, *, func_name: str = "permute_labels"):
    """Validate ``y``/``groups`` and pre-index permutable groups for within-group shuffles.

    Returns ``(permutable_indices, n_unique_groups)`` where ``permutable_indices`` is a list
    of 1-D index arrays in ``np.unique(groups)`` order for groups holding >1 distinct label.
    """
    if groups is None:
        raise ValueError("scheme='within_group' requires groups")
    groups = np.asarray(groups)
    if groups.shape[0] != y.shape[0]:
        raise ValueError(f"groups length {groups.shape[0]} != y length {y.shape[0]}")
    _refuse_missing_groups(groups, func_name)
    unique_groups = np.unique(groups)
    permutable = []
    for g in unique_groups:
        idx = np.flatnonzero(groups == g)
        if len(np.unique(y[idx])) > 1:
            permutable.append(idx)
    if not permutable:
        raise ValueError(
            "scheme='within_group' has no exchangeability for this design: every group "
            "carries a single distinct label, so every permutation is the identity and any "
            "p-value computed from it would be 1.0 by construction. Labels are nested "
            "within groups here; permute at the group level instead (permute the labels "
            "attached to whole groups), or use scheme='global' if no grouping structure "
            "constrains the analysis."
        )
    return permutable, int(len(unique_groups))


def _permute_from_plan(y: np.ndarray, permutable_indices, rng: np.random.Generator) -> np.ndarray:
    """Permute ``y`` in-place copy using pre-indexed group slices."""
    out = y.copy()
    for idx in permutable_indices:
        out[idx] = rng.permutation(y[idx])
    return out


def _validate_labels(y, func_name: str) -> np.ndarray:
    """Validate label array ``y`` for non-finite or missing entries."""
    y = np.asarray(y)
    if y.dtype.kind in "fc":
        refuse_nonfinite_times(y, func_name, "y")
    else:
        missing = int(np.count_nonzero(_isna_mask(y)))
        if missing:
            raise ValueError(
                f"{func_name}: y holds {missing} missing label(s) (NaN or None); give "
                "every sample a label first, since a missing label matches no condition."
            )
    return y


def permute_labels(
    y,
    *,
    groups=None,
    scheme: str,
    rng: RNGLike,
):
    """Permute labels under an explicitly named exchangeability scheme.

    Args:
        y: label array, any dtype, shape (n,).
        groups: group id per sample (e.g. cycle_id), shape (n,). Required for
            scheme="within_group": within-group permutation preserves each group's own label
            composition and is exchangeable under the null that labels are unrelated to the
            outcome CONDITIONAL on group membership -- the correct null when the CV scheme
            itself holds out whole groups (leave-one-group-out), since it never lets a
            permutation draw create a label pattern that couldn't have arisen from the real
            per-group structure.
        scheme: "within_group" (permute inside each group independently, group composition
            preserved) or "global" (permute across all samples, ignoring groups -- only valid
            when there is no grouping structure the CV scheme depends on; passing this scheme
            for grouped/LOCO-style CV reproduces the exchangeability mismatch and should be
            treated as a code-review red flag, not a default).
        rng: required. An int seed, a numpy.random.Generator (advanced in place), or None
            for fresh OS entropy; NumPy's global state is never read.

    Returns:
        A permuted copy of `y`, same shape and dtype.

    Raises:
        TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
        ValueError: If ``scheme='within_group'`` and ``groups`` holds a NaN or None id.
    """
    y = _validate_labels(y, "permute_labels")
    if scheme not in SCHEMES:
        raise ValueError(f"scheme must be one of {SCHEMES}, got {scheme!r}")
    rng = resolve_rng(rng, func_name="permute_labels")

    if scheme == "global":
        return rng.permutation(y)

    # scheme == "within_group"
    permutable_indices, _ = _within_group_plan(y, groups, func_name="permute_labels")
    return _permute_from_plan(y, permutable_indices, rng)


def _block_structure(labels, groups, blocks, *, func_name: str = "build_permutation_plan"):
    """Block code per sample, and the first sample of each block, in code order.

    A block must carry one label and lie inside one group. A block that breaks either rule is
    refused by name, before any draw.
    """
    block_to_code: dict[Any, int] = {}
    block_ids: list[Any] = []
    codes_list: list[int] = []
    first_list: list[int] = []
    seen_labels: list[set[Any]] = []
    seen_groups: list[set[Any]] = []
    for idx, (blk, lbl, grp) in enumerate(zip(blocks, labels, groups)):
        key = blk.item() if isinstance(blk, np.generic) else blk
        code = block_to_code.get(key)
        if code is None:
            code = len(block_ids)
            block_to_code[key] = code
            block_ids.append(key)
            first_list.append(idx)
            seen_labels.append(set())
            seen_groups.append(set())
        codes_list.append(code)
        lbl_key = lbl.item() if isinstance(lbl, np.generic) else lbl
        grp_key = grp.item() if isinstance(grp, np.generic) else grp
        seen_labels[code].add(lbl_key)
        seen_groups[code].add(grp_key)
        if len(seen_labels[code]) > 1:
            raise ValueError(
                f"{func_name}: blocks={block_ids[code]!r} holds more than one label; "
                "a label that varies inside a block cannot be permuted as one unit."
            )
        if len(seen_groups[code]) > 1:
            raise ValueError(
                f"{func_name}: blocks={block_ids[code]!r} spans more than one "
                "group; a block must lie inside one group."
            )
    return np.asarray(codes_list, dtype=int), np.asarray(first_list, dtype=int)


def _permute_blocks(labels, groups, codes, first, rng):
    """One draw of block-constant labels: the block labels are permuted among the blocks of
    each group by :func:`permute_labels`, then every sample takes its block's new label."""
    block_labels = permute_labels(
        labels[first], groups=groups[first], scheme="within_group", rng=rng
    )
    return block_labels[codes]


def build_permutation_plan(
    labels: Iterable[object],
    groups: Iterable[object],
    *,
    n_permutations: int,
    rng: RNGLike = Default(REQUIRED),
    seed: Any = Default(REQUIRED),
    blocks: Optional[Iterable[object]] = None,
) -> dict:
    """Create an explicit within-group null plan (a manifest of digested draws); no model
    fitting occurs.

    Sibling to ``permute_labels``: wraps that primitive with a reproducible manifest (per-draw
    seed and label digest).

    Args:
        labels: label array, any dtype.
        groups: group id per sample, same length as ``labels``.
        n_permutations: number of permutation draws to generate.
        rng: required. An ``int`` base seed, a ``Generator`` or ``None`` for fresh OS
            entropy. Draw ``i`` is seeded with ``base + i``. An int is the base itself; a
            Generator gives one int drawn from it and ``None`` one int from a fresh
            ``default_rng()``. The base used is returned as ``seed``, and passing it back
            as ``rng`` reproduces the plan. (``seed`` is the old spelling and still works.)
        blocks: optional block id per sample, same length as ``labels``. A block is permuted
            as one unit: the block labels of each group are permuted among that group's
            blocks, and every sample takes its block's new label. A block must carry one
            label and lie inside one group.

    Returns:
        dict with ``draw_manifest`` (DataFrame: permutation, seed, label_digest, n_samples,
        n_groups), ``scheme`` (always "within_group"), ``seed`` (the int base seed used),
        ``n_permutations``, and ``group_composition_preserved`` (always True).

    Raises:
        TypeError: If ``rng`` is not an int, a Generator or None, or ``groups`` is None.
        ValueError: If ``blocks`` has the wrong length, ``groups`` holds a NaN or None, a
            block holds more than one label or spans more than one group, ``rng`` is
            non-finite, or ``seed`` is given with a different value from ``rng``. A float
            ``rng`` with no ``seed`` is a TypeError, unless it is non-finite.
    """
    if groups is None:
        raise TypeError(
            "build_permutation_plan: groups is required, one group id per label; the plan "
            "permutes labels within groups. Give every label the same id to permute across "
            "all of them."
        )
    seed = resolve_seed_alias(rng, seed, alias_name='seed',
                              func_name='build_permutation_plan')
    if isinstance(seed, float) and not np.isfinite(seed):
        raise ValueError(
            "build_permutation_plan: rng is non-finite; pass an int seed, a Generator, "
            "or None for fresh entropy."
        )
    # The manifest names every draw by an integer seed, so a Generator or None is turned
    # into one int base seed first, and an int is used as given.
    seed = sklearn_random_state(seed, func_name="build_permutation_plan")
    y = np.asarray(list(labels))
    group_array = np.asarray(list(groups))
    if y.ndim != 1 or group_array.shape != y.shape:
        raise ValueError("labels and groups must be one-dimensional and equally sized")
    _refuse_missing_groups(group_array, "build_permutation_plan")
    block_plan = None
    if blocks is not None:
        block_array = np.asarray(list(blocks))
        if block_array.ndim != 1 or block_array.shape != y.shape:
            raise ValueError(
                "build_permutation_plan: blocks must be one-dimensional with one block id per "
                f"label; got shape {block_array.shape} for {len(y)} labels."
            )
        block_plan = _block_structure(y, group_array, block_array)
    if n_permutations < 1:
        raise ValueError("n_permutations must be positive")
    y = _validate_labels(y, "permute_labels")
    if block_plan is None:
        permutable_indices, n_groups = _within_group_plan(
            y, group_array, func_name="permute_labels"
        )
        n_permutable = len(permutable_indices)
    else:
        codes, first = block_plan
        block_y = y[first]
        block_perm_indices, _ = _within_group_plan(
            block_y, group_array[first], func_name="permute_labels"
        )
        unique_groups = np.unique(group_array)
        n_groups = int(len(unique_groups))
        n_permutable = sum(
            len(np.unique(y[group_array == g])) > 1 for g in unique_groups
        )
    n_samples = int(len(y))
    draws = []
    for permutation in range(n_permutations):
        draw_seed = int(seed + permutation)
        draw_rng = np.random.default_rng(draw_seed)
        if block_plan is None:
            permuted = _permute_from_plan(y, permutable_indices, draw_rng)
        else:
            permuted = _permute_from_plan(block_y, block_perm_indices, draw_rng)[codes]
        digest = hashlib.sha256(np.ascontiguousarray(permuted).tobytes()).hexdigest()
        draws.append(
            {
                "permutation": permutation,
                "seed": draw_seed,
                "label_digest": digest,
                "n_samples": n_samples,
                "n_groups": n_groups,
            }
        )
    import pandas as pd

    manifest = pd.DataFrame(draws)
    return {
        "draw_manifest": manifest,
        "scheme": "within_group",
        "seed": int(seed),
        "n_permutations": int(n_permutations),
        "group_composition_preserved": True,
        # How much null there actually is. A manifest of n_permutations rows says nothing
        # about whether the draws differ from each other or from the observed labelling.
        "n_permutable_groups": int(n_permutable),
        "n_distinct_draws": int(manifest["label_digest"].nunique()),
    }


def _resolve_required_rng(rng: RNGLike, func_name: str) -> np.random.Generator:
    """Resolve a required ``rng`` argument, refusing an omitted ``Default(REQUIRED)``."""
    if isinstance(rng, Default):
        raise TypeError(
            f"{func_name}: rng is required; pass an int seed, a numpy.random.Generator, or None."
        )
    return resolve_rng(rng, func_name=func_name)


def _validate_shift_bounds(min_shift: int, max_shift: Optional[int], n: int) -> Tuple[int, int]:
    """Validate ``0 <= min_shift < max_shift <= n`` for integer shift bounds."""
    if isinstance(min_shift, (bool, np.bool_)) or not isinstance(min_shift, (int, np.integer)):
        raise ValueError(f"circular_shift_trials: min_shift must be an int; got {min_shift!r}.")
    hi = n if max_shift is None else max_shift
    if isinstance(hi, (bool, np.bool_)) or not isinstance(hi, (int, np.integer)):
        raise ValueError(
            f"circular_shift_trials: max_shift must be an int or None; got {max_shift!r}."
        )
    lo_i, hi_i = int(min_shift), int(hi)
    if not (0 <= lo_i < hi_i <= n):
        raise ValueError(
            f"circular_shift_trials: require 0 <= min_shift < max_shift <= {n}; "
            f"got min_shift={lo_i}, max_shift={hi_i}."
        )
    return lo_i, hi_i


def _circular_shift_trials(
    data: np.ndarray,
    gen: np.random.Generator,
    min_shift: int = 0,
    max_shift: Optional[int] = None,
    axis: int = -1,
) -> np.ndarray:
    """Shared implementation for :func:`circular_shift_trials` and internal callers."""
    arr = np.asarray(data)
    if arr.ndim == 0:
        raise ValueError("circular_shift_trials: data must be at least 1-D.")
    if axis < -arr.ndim or axis >= arr.ndim:
        raise ValueError(
            f"circular_shift_trials: axis {axis} is out of bounds for {arr.ndim}-D data."
        )
    ax = axis % arr.ndim
    n = arr.shape[ax]
    if n < 1:
        raise ValueError("circular_shift_trials: data must be non-empty along axis.")
    if arr.dtype.kind in "fc" and not np.all(np.isfinite(arr)):
        raise ValueError("circular_shift_trials: data must be finite (no NaN or Inf).")
    lo, hi = _validate_shift_bounds(min_shift, max_shift, n)
    if arr.ndim == 1:
        return np.roll(arr, int(gen.integers(lo, hi)))
    moved = np.moveaxis(arr, ax, -1)
    out = np.empty_like(moved)
    for idx in np.ndindex(moved.shape[:-1]):
        out[idx] = np.roll(moved[idx], int(gen.integers(lo, hi)))
    return np.moveaxis(out, -1, ax)


def circular_shift_trials(
    data: np.ndarray,
    *,
    rng: RNGLike = Default(REQUIRED),
    min_shift: int = 0,
    max_shift: Optional[int] = None,
    axis: int = -1,
) -> np.ndarray:
    """Circularly shift each slice independently along ``axis`` by a uniform integer shift.

    Draws an integer shift uniformly from ``[min_shift, max_shift)`` for each slice along
    ``axis`` and applies :func:`numpy.roll`. Preserves within-trial autocorrelation while
    breaking cross-trial or cross-series temporal alignment.

    Args:
        data: Input array of at least 1 dimension.
        rng: Required random source: an ``int`` seed, a :class:`numpy.random.Generator`,
            or ``None`` for fresh OS entropy.
        min_shift: Inclusive lower bound on the integer shift (default 0).
        max_shift: Exclusive upper bound on the integer shift; defaults to ``n``, the
            length of ``data`` along ``axis``.
        axis: Axis along which to circularly shift each slice (default -1).

    Returns:
        Circularly shifted copy of ``data`` with the same shape and dtype.

    Raises:
        TypeError: If ``rng`` is omitted or not an int seed, a Generator, or None.
        ValueError: If ``data`` is 0-D, empty along ``axis``, or contains NaN/Inf; if
            ``axis`` is out of bounds; or if ``min_shift`` / ``max_shift`` are invalid or
            violate ``0 <= min_shift < max_shift <= n``.

    References:
        Pitman, E. J. G. (1937). Significance tests which may be applied to samples from any
        populations. Supplement to the Journal of the Royal Statistical Society, 4(1),
        119-130. doi:10.2307/2984124
    """
    gen = _resolve_required_rng(rng, "circular_shift_trials")
    return _circular_shift_trials(data, gen, min_shift=min_shift, max_shift=max_shift, axis=axis)


def trial_block_permutation(
    labels: Iterable[object],
    blocks: Iterable[object],
    *,
    groups: Optional[Iterable[object]] = None,
    rng: RNGLike = Default(REQUIRED),
) -> np.ndarray:
    """Permute intact blocks of labels while preserving block and group structure.

    Each block must carry a single constant label and lie inside a single group. When
    ``groups`` is ``None``, all blocks share one group and are permuted globally.

    Args:
        labels: 1-D sequence of sample labels.
        blocks: 1-D sequence of block identifiers, same length as ``labels``.
        groups: Optional 1-D sequence of group identifiers, same length as ``labels``.
        rng: Required random source: an ``int`` seed, a :class:`numpy.random.Generator`,
            or ``None`` for fresh OS entropy.

    Returns:
        Permuted 1-D label array of the same length as ``labels``.

    Raises:
        TypeError: If ``rng`` is omitted or not an int seed, a Generator, or None.
        ValueError: If inputs are empty, have mismatched lengths, or contain NaN/None;
            if ``rng`` is non-finite; if any block carries more than one label or spans
            more than one group; or if no group holds more than one distinct block label.

    References:
        Pitman, E. J. G. (1937). Significance tests which may be applied to samples from any
        populations. Supplement to the Journal of the Royal Statistical Society, 4(1),
        119-130. doi:10.2307/2984124
    """
    if isinstance(rng, float) and not np.isfinite(rng):
        raise ValueError(
            "trial_block_permutation: rng is non-finite; pass an int seed, a Generator, "
            "or None for fresh entropy."
        )
    gen = _resolve_required_rng(rng, "trial_block_permutation")
    y = np.asarray(list(labels))
    block_array = np.asarray(list(blocks))
    if y.ndim != 1 or y.size == 0:
        raise ValueError("trial_block_permutation: labels must be a non-empty 1-D sequence.")
    if block_array.ndim != 1 or block_array.shape != y.shape:
        raise ValueError(
            f"trial_block_permutation: blocks must be 1-D with length {len(y)}; "
            f"got shape {block_array.shape}."
        )
    if int(np.count_nonzero(_isna_mask(block_array))):
        raise ValueError("trial_block_permutation: blocks must not contain NaN or None.")
    y = _validate_labels(y, "trial_block_permutation")
    if groups is None:
        group_array = np.zeros(len(y), dtype=int)
    else:
        group_array = np.asarray(list(groups))
        if group_array.ndim != 1 or group_array.shape != y.shape:
            raise ValueError(
                f"trial_block_permutation: groups must be 1-D with length {len(y)}; "
                f"got shape {group_array.shape}."
            )
        _refuse_missing_groups(group_array, "trial_block_permutation")
    codes, first = _block_structure(
        y, group_array, block_array, func_name="trial_block_permutation"
    )
    return _permute_blocks(y, group_array, codes, first, gen)


def _admissible_intervals(
    t_start: float,
    t_end: float,
    exclude_windows: Optional[Sequence[Tuple[float, float]]],
) -> list[Tuple[float, float]]:
    """Subtract and merge ``exclude_windows`` from ``[t_start, t_end]``."""
    if not exclude_windows:
        return [(t_start, t_end)]
    clipped = []
    for win in exclude_windows:
        if len(win) != 2:
            raise ValueError("matched_empty_time_null: each exclude window must have 2 elements.")
        w0, w1 = float(win[0]), float(win[1])
        if not (np.isfinite(w0) and np.isfinite(w1)) or w1 < w0:
            raise ValueError(
                f"matched_empty_time_null: invalid exclude window ({w0!r}, {w1!r}); "
                "require finite bounds with w1 >= w0."
            )
        c0, c1 = max(t_start, w0), min(t_end, w1)
        if c1 > c0:
            clipped.append((c0, c1))
    if not clipped:
        return [(t_start, t_end)]
    clipped.sort(key=lambda pair: pair[0])
    merged = [clipped[0]]
    for c0, c1 in clipped[1:]:
        prev0, prev1 = merged[-1]
        if c0 <= prev1:
            merged[-1] = (prev0, max(prev1, c1))
        else:
            merged.append((c0, c1))
    admissible = []
    cursor = t_start
    for c0, c1 in merged:
        if c0 > cursor:
            admissible.append((cursor, c0))
        cursor = max(cursor, c1)
    if cursor < t_end:
        admissible.append((cursor, t_end))
    if not admissible:
        raise ValueError(
            "matched_empty_time_null: exclude_windows cover the entire recording_span."
        )
    return admissible


def _physical_gap_bounds(
    starts: np.ndarray, ends: np.ndarray, k: int, min_gap: float
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute greedy earliest and latest feasible physical-time positions for ``k`` events."""
    n_iv = starts.size
    earliest = np.empty(k, dtype=float)
    j_cur = 0
    for i in range(k):
        t_cur = starts[0] if i == 0 else earliest[i - 1] + min_gap
        while j_cur < n_iv and ends[j_cur] < t_cur:
            j_cur += 1
        if j_cur >= n_iv:
            raise ValueError(
                f"matched_empty_time_null: admissible intervals cannot fit {k} events "
                f"with physical min_gap_s={min_gap:.6g}."
            )
        earliest[i] = max(t_cur, starts[j_cur])

    latest = np.empty(k, dtype=float)
    j_cur = n_iv - 1
    for i in range(k - 1, -1, -1):
        t_cur = ends[-1] if i == k - 1 else latest[i + 1] - min_gap
        while j_cur >= 0 and starts[j_cur] > t_cur:
            j_cur -= 1
        if j_cur < 0:
            raise ValueError(
                f"matched_empty_time_null: admissible intervals cannot fit {k} events "
                f"with physical min_gap_s={min_gap:.6g}."
            )
        latest[i] = min(t_cur, ends[j_cur])
    return earliest, latest


def _sample_in_admissible_range(
    gen: np.random.Generator, starts: np.ndarray, ends: np.ndarray, lo_b: float, hi_b: float
) -> float:
    sub_s = np.maximum(starts, lo_b)
    sub_e = np.minimum(ends, hi_b)
    sub_len = np.maximum(sub_e - sub_s, 0.0)
    tot = float(sub_len.sum())
    if tot <= 0.0:
        mid = 0.5 * (lo_b + hi_b)
        cand = np.clip(mid, starts, ends)
        j = int(np.argmin(np.abs(cand - mid)))
        return float(cand[j])
    r = float(gen.uniform(0.0, tot))
    c = np.cumsum(sub_len)
    o = c - sub_len
    ix = min(int(np.searchsorted(c, r, side="right")), starts.size - 1)
    while sub_len[ix] <= 0.0 and ix > 0:
        ix -= 1
    return float(np.clip(sub_s[ix] + (r - o[ix]), sub_s[ix], sub_e[ix]))


def _sample_with_physical_gap(
    gen: np.random.Generator,
    starts: np.ndarray,
    ends: np.ndarray,
    lengths: np.ndarray,
    k: int,
    min_gap: float,
) -> np.ndarray:
    earliest, latest = _physical_gap_bounds(starts, ends, k, min_gap)
    total_len = float(lengths.sum())
    if starts.size == 1:
        slack = total_len - (k - 1) * min_gap
        u = np.sort(gen.uniform(0.0, slack, size=k)) + np.arange(k, dtype=float) * min_gap
        return starts[0] + u
    cum = np.cumsum(lengths)
    offsets = cum - lengths
    for _ in range(128):
        u = np.sort(gen.uniform(0.0, total_len, size=k))
        idx = np.minimum(np.searchsorted(cum, u, side="right"), starts.size - 1)
        cand = np.sort(starts[idx] + (u - offsets[idx]))
        if np.all(np.diff(cand) >= min_gap):
            return cand
    out = np.empty(k, dtype=float)
    for i in range(k):
        lo_i = earliest[i] if i == 0 else max(earliest[i], out[i - 1] + min_gap)
        out[i] = _sample_in_admissible_range(gen, starts, ends, lo_i, latest[i])
    for sweep in range(8):
        order = range(k) if sweep % 2 == 0 else range(k - 1, -1, -1)
        for i in order:
            lo_i = starts[0] if i == 0 else out[i - 1] + min_gap
            hi_i = ends[-1] if i == k - 1 else out[i + 1] - min_gap
            out[i] = _sample_in_admissible_range(gen, starts, ends, lo_i, hi_i)
    return out


def matched_empty_time_null(
    event_times: np.ndarray,
    recording_span: Tuple[float, float],
    *,
    exclude_windows: Optional[Sequence[Tuple[float, float]]] = None,
    n_events: Optional[int] = None,
    min_gap_s: float = 0.0,
    rng: RNGLike = Default(REQUIRED),
) -> np.ndarray:
    """Draw sorted uniform timestamps from the admissible subset of ``recording_span``.

    Constructs a matched null point process by subtracting and merging ``exclude_windows``
    (clipped to ``recording_span``) and drawing ``k = len(event_times)`` (or ``n_events``)
    sorted timestamps uniformly over the remaining admissible intervals, optionally
    enforcing a minimum inter-event gap ``min_gap_s``.

    Args:
        event_times: 1-D array of observed event times (used for default event count).
        recording_span: Tuple ``(t_start, t_end)`` with finite bounds and ``t_end > t_start``.
        exclude_windows: Optional sequence of ``(w0, w1)`` windows to exclude.
        n_events: Optional non-negative integer overriding ``len(event_times)``.
        min_gap_s: Minimum gap in seconds between consecutive drawn timestamps (default 0.0).
        rng: Required random source: an ``int`` seed, a :class:`numpy.random.Generator`,
            or ``None`` for fresh OS entropy.

    Returns:
        Sorted 1-D float array of ``k`` drawn timestamps inside the admissible span.

    Raises:
        TypeError: If ``rng`` is omitted or not an int seed, a Generator, or None.
        ValueError: If ``event_times`` is not 1-D or contains non-finite values; if
            ``recording_span`` is invalid; if any exclude window is non-finite or has
            ``w1 < w0``; if ``min_gap_s`` is non-finite or negative; if ``n_events`` is
            negative; if exclusions cover the entire span; or if the admissible span
            cannot fit ``k`` events with ``min_gap_s``.

    References:
        Pitman, E. J. G. (1937). Significance tests which may be applied to samples from any
        populations. Supplement to the Journal of the Royal Statistical Society, 4(1),
        119-130. doi:10.2307/2984124
    """
    gen = _resolve_required_rng(rng, "matched_empty_time_null")
    et = np.asarray(event_times, dtype=float)
    if et.ndim != 1:
        raise ValueError("matched_empty_time_null: event_times must be 1-D.")
    refuse_nonfinite_times(et, "matched_empty_time_null", "event_times")
    if n_events is None:
        k = int(len(et))
    elif (
        isinstance(n_events, (bool, np.bool_))
        or not isinstance(n_events, (int, np.integer))
        or n_events < 0
    ):
        raise ValueError(
            f"matched_empty_time_null: n_events must be a non-negative int; got {n_events!r}."
        )
    else:
        k = int(n_events)
    if len(recording_span) != 2:
        raise ValueError("matched_empty_time_null: recording_span must be a 2-tuple (start, end).")
    t_start, t_end = float(recording_span[0]), float(recording_span[1])
    if not (np.isfinite(t_start) and np.isfinite(t_end)) or t_end <= t_start:
        raise ValueError(
            f"matched_empty_time_null: recording_span=({t_start!r}, {t_end!r}) must be finite "
            "with end > start."
        )
    if isinstance(min_gap_s, (bool, np.bool_)):
        raise ValueError(
            f"matched_empty_time_null: min_gap_s must be a non-negative float; got {min_gap_s!r}."
        )
    min_gap = float(min_gap_s)
    if not np.isfinite(min_gap) or min_gap < 0.0:
        raise ValueError(
            f"matched_empty_time_null: min_gap_s must be finite and >= 0; got {min_gap_s!r}."
        )
    admissible = _admissible_intervals(t_start, t_end, exclude_windows)
    if k == 0:
        return np.empty(0, dtype=float)
    starts = np.array([a for a, _ in admissible], dtype=float)
    ends = np.array([b for _, b in admissible], dtype=float)
    lengths = ends - starts
    total_len = float(lengths.sum())
    if k == 1 or min_gap == 0.0:
        u = np.sort(gen.uniform(0.0, total_len, size=k))
        cum = np.cumsum(lengths)
        offsets = cum - lengths
        idx = np.minimum(np.searchsorted(cum, u, side="right"), len(admissible) - 1)
        return np.sort(starts[idx] + (u - offsets[idx]))
    return _sample_with_physical_gap(gen, starts, ends, lengths, k, min_gap)
