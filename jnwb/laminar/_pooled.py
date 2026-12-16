"""Depth-profile resampling on a crossover grid, and a pooled laminar contrast across probes.

Both functions take per-probe arrays. The estimands and assumptions are in their docstrings.
"""

from __future__ import annotations

import itertools
import math
import numbers
from dataclasses import dataclass
from typing import Any, Iterable, Iterator, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats

from .._bins import refuse_infinite
from .._rng import RNGLike, resolve_rng
from ..permutation import _TIE_RTOL

_NULLS = ("units", "trials")


#: Floats held per batch when evaluating resamples; bounds memory for large unit counts.
_BATCH_FLOATS = 2_000_000


def resample_to_crossover_grid(
    profiles: Sequence[Any],
    depths_um: Sequence[Any],
    crossover_um: Any,
    grid_um: Any,
) -> Tuple[np.ndarray, np.ndarray]:
    """Resample each probe's depth profile onto a grid relative to its crossover.

    For probe ``i`` with contacts at depths ``depths_um[i]``, the grid is read relative to its
    crossover: contact ``k`` sits at ``depths_um[i][k] - crossover_um[i]``. The value at grid
    offset ``g`` is the linear interpolation of the profile (``numpy.interp``) at ``g``.

    Interpolation is never extrapolated: a grid offset outside the probe's contact range
    ``[min, max]`` of ``depths_um[i] - crossover_um[i]`` is NaN. A NaN contact value makes the
    interpolated values on the two intervals it bounds NaN; the support count still counts
    them, since it counts positions, not values.

    The crossover is an input of any source. The function does not check that the crossover
    is correct; pooling on crossovers from a method with poor recovery inherits that method's
    misalignment (for example vFLIP2, whose planted recovery is 29 of 100).

    Args:
        profiles: sequence of ``n_probes`` one-dimensional arrays, shape ``(n_contacts_i,)``,
            each in the profile's own units (for example a relative power, dimensionless).
            Each needs at least two contacts.
        depths_um: sequence of ``n_probes`` one-dimensional arrays, shape ``(n_contacts_i,)``,
            the contact depths in micrometres, finite and strictly increasing along the shaft.
        crossover_um: array, shape ``(n_probes,)``, the crossover depth of each probe in
            micrometres, finite.
        grid_um: array, shape ``(n_grid,)``, grid offsets in micrometres relative to each
            crossover, finite, in the order returned.

    Returns:
        values: float array, shape ``(n_probes, n_grid)``, the resampled profile in the units
            of ``profiles``; NaN outside each probe's support.
        n_support: int array, shape ``(n_grid,)``, the number of probes whose contact range
            contains each grid offset.

    Raises:
        ValueError: On mismatched lengths, a profile with fewer than two contacts, depths that
            are not finite and strictly increasing, or non-finite crossovers or grid offsets.
    """
    n_probes = len(profiles)
    if len(depths_um) != n_probes:
        raise ValueError(
            f"resample_to_crossover_grid: depths_um has {len(depths_um)} entries for "
            f"{n_probes} profiles"
        )
    crossovers = np.asarray(crossover_um, dtype=float)
    if crossovers.shape != (n_probes,) or not np.all(np.isfinite(crossovers)):
        raise ValueError(
            "resample_to_crossover_grid: crossover_um must be a finite array of shape "
            f"({n_probes},)"
        )
    grid = np.asarray(grid_um, dtype=float)
    if grid.ndim != 1 or grid.size == 0 or not np.all(np.isfinite(grid)):
        raise ValueError("resample_to_crossover_grid: grid_um must be a non-empty finite 1-D array")

    values = np.full((n_probes, grid.size), np.nan)
    support = np.zeros((n_probes, grid.size), dtype=bool)
    for i in range(n_probes):
        y = np.asarray(profiles[i], dtype=float)
        x = np.asarray(depths_um[i], dtype=float)
        if y.ndim != 1 or y.size < 2 or x.shape != y.shape:
            raise ValueError(
                f"resample_to_crossover_grid: probe {i} needs a 1-D profile of at least two "
                "contacts, with depths of the same length"
            )
        if not np.all(np.isfinite(x)) or np.any(np.diff(x) <= 0):
            raise ValueError(
                f"resample_to_crossover_grid: probe {i} depths_um must be finite and strictly "
                "increasing"
            )
        rel = x - crossovers[i]
        inside = (grid >= rel[0]) & (grid <= rel[-1])
        support[i] = inside
        values[i, inside] = np.interp(grid[inside], rel, y)
    return values, support.sum(axis=0).astype(int)


@dataclass(frozen=True)
class PooledLaminarContrastResult:
    """Per-bin results of :func:`pooled_laminar_contrast`.

    Every array has one entry per depth bin, in the order of the trial arrays' last axis.
    A bin with ``n_d`` below 2 has NaN in ``effect``, ``magnitude_t``, ``magnitude_p``,
    ``sign_p`` and ``sign_p_holm``; its counts are still reported.

    Attributes:
        n_d: units present in the bin.
        effect: mean unit effect (condition a minus condition b), in the units of the trials.
        magnitude_t: ``T_d``, the absolute one-sample t of the unit effects. ``0`` when all unit
            effects are zero and ``inf`` when they are one non-zero constant.
        null: the null used for ``magnitude_p``, ``"units"`` or ``"trials"``.
        magnitude_p: family-wise max-t p value under ``null``.
        sign_p: exact two-sided sign-test p value over the units with a non-zero effect.
        sign_p_holm: ``sign_p`` Holm-adjusted across the bins that have one.
        n_positive: units with a positive effect.
        n_negative: units with a negative effect.
        n_dropped: units with a zero effect, dropped from the sign test and counted here.
        n_resamples: resamples evaluated, or the number of arrangements enumerated.
        enumerated: whether every arrangement was enumerated (the identity included), so that
            ``magnitude_p`` is exact rather than a Monte Carlo estimate.
        seed: the ``int`` seed the resamples were drawn from, or ``None`` when ``rng`` was a
            Generator (the caller holds the stream) or ``None`` (fresh OS entropy, not recoverable).
    """

    n_d: np.ndarray
    effect: np.ndarray
    magnitude_t: np.ndarray
    null: str
    magnitude_p: np.ndarray
    sign_p: np.ndarray
    sign_p_holm: np.ndarray
    n_positive: np.ndarray
    n_negative: np.ndarray
    n_dropped: np.ndarray
    n_resamples: int
    enumerated: bool
    seed: Optional[int]


def _validate_pooled_inputs(
    a: Sequence[Any],
    b: Sequence[Any],
    probe_ids: Sequence[Any],
    unit_ids: Optional[Sequence[Any]],
    null: str,
    n_shuffles: int,
) -> tuple[List[np.ndarray], List[np.ndarray], List[Any], List[List[int]], int]:
    if null not in _NULLS:
        raise ValueError(f"pooled_laminar_contrast: null must be 'units' or 'trials', got {null!r}")
    if (
        isinstance(n_shuffles, bool)
        or not isinstance(n_shuffles, numbers.Integral)
        or n_shuffles < 1
    ):
        raise ValueError(f"pooled_laminar_contrast: n_shuffles must be a positive integer, got {n_shuffles!r}")
    a_list = [np.asarray(x, dtype=float) for x in a]
    b_list = [np.asarray(x, dtype=float) for x in b]
    n_probes = len(a_list)
    if n_probes == 0 or len(b_list) != n_probes:
        raise ValueError("pooled_laminar_contrast: a and b need the same, non-zero, number of probes")
    ids = list(probe_ids)
    if len(ids) != n_probes:
        raise ValueError(f"pooled_laminar_contrast: probe_ids has {len(ids)} entries for {n_probes} probes")
    if len(set(ids)) != n_probes:
        raise ValueError("pooled_laminar_contrast: probe_ids must be unique, one per probe")
    labels = ids if unit_ids is None else list(unit_ids)
    if len(labels) != n_probes:
        raise ValueError(f"pooled_laminar_contrast: unit_ids has {len(labels)} entries for {n_probes} probes")

    n_bins = a_list[0].shape[-1] if a_list[0].ndim == 2 else -1
    for i in range(n_probes):
        for name, arr in (("a", a_list[i]), ("b", b_list[i])):
            if arr.ndim != 2 or arr.shape[1] != n_bins or arr.shape[0] < 1:
                raise ValueError(
                    f"pooled_laminar_contrast: {name}[{i}] must be a 2-D array (trials, bins) with "
                    f"{n_bins} bins and at least one trial"
                )
            refuse_infinite(arr, "pooled_laminar_contrast", f"{name}[{i}]")

    unit_index: dict[Any, int] = {}
    unit_of = np.empty(n_probes, dtype=int)
    for i, lab in enumerate(labels):
        unit_of[i] = unit_index.setdefault(lab, len(unit_index))
    units_probes: List[List[int]] = [[] for _ in range(len(unit_index))]
    for i in range(n_probes):
        units_probes[unit_of[i]].append(i)

    if null == "trials":
        for _u, members in enumerate(units_probes):
            counts = {(a_list[i].shape[0], b_list[i].shape[0]) for i in members}
            if len(counts) != 1:
                raise ValueError(
                    f"pooled_laminar_contrast: unit {labels[members[0]]!r} has probes with unequal "
                    "trial counts; null='trials' needs equal counts per condition within a unit"
                )
    return a_list, b_list, labels, units_probes, n_bins


def pooled_laminar_contrast(
    a: Sequence[Any],
    b: Sequence[Any],
    probe_ids: Sequence[Any],
    n_shuffles: int,
    rng: RNGLike,
    unit_ids: Optional[Sequence[Any]] = None,
    null: str = "units",
) -> PooledLaminarContrastResult:
    """Pool a two-condition laminar contrast across probes, with per-bin tests.

    For each probe, the effect at depth bin ``d`` is the mean of condition ``a`` minus the mean
    of condition ``b`` over its finite trials at ``d``. A probe is present at ``d`` when it has a
    finite trial in each condition. Under ``null="trials"`` it is present only when every one of
    its trials is finite at ``d``, so that no arrangement changes the set of probes present.

    Probes that share a ``unit_ids`` value form one unit, whose effect at ``d`` is the mean of
    its present probes' effects. ``unit_ids`` names the independent unit (an animal or a
    session); it defaults to ``probe_ids``, one unit per probe. ``n_d`` counts the units
    present at ``d``.

    Two statistics are computed per bin. The magnitude statistic is ``T_d``, the absolute
    one-sample t of the unit effects. Because it uses the unit effects' own standard error, bins
    with unequal ``n_d`` share one scale. Where the standard error is zero, ``T_d`` is ``0`` if
    all unit effects are zero and ``inf`` if they are one non-zero constant. The prevalence
    statistic is the exact two-sided sign test on the unit effects, with the zero effects
    dropped and counted.

    Magnitude is tested by resampling. The family is every bin with ``n_d`` at least 2. The
    family-wise statistic is ``T*max``, the largest ``T_d`` over the family in a resample, and
    the p value of bin ``d`` is the fraction of resamples whose ``T*max`` reaches ``T_d``. Two
    nulls are available:

    - ``null="units"``, the population null. Units are independent, and each unit's whole depth
      profile has the same distribution as its negative (joint sign symmetry across bins). A
      resample draws every unit's sign independently and uniformly from {+1, -1} and flips that
      unit's whole profile. The caller assumes the units are independent, that the sign symmetry
      holds, and, for a claim about a population, that the units are a random sample of it.
      Inference then covers the population the units sample, so a claim over animals needs
      ``unit_ids`` set to animals.
    - ``null="trials"``, the fixed-effects null. Condition labels are shuffled among each unit's
      trials, and the probes of a unit share one shuffle, so they must hold the same trials in
      the same order and the same numbers of trials per condition; unequal counts within a unit
      raise ``ValueError``. Shuffles never cross units, whose probes differ in gain and impedance.
      The null covers the sampled units only; it does not license a population claim. Randomized
      condition assignment makes labels exchangeable by design. Interleaving trials alone does
      not establish exchangeability, and this function cannot test it: exchangeability of the
      labels within each unit is the caller's assumption.

    When the number of resamples needed to enumerate every arrangement is at most
    ``n_shuffles``, every arrangement is enumerated, including the identity, and the p value
    is exact: ``#{T*max >= T_d} / M``, where ``M`` is ``2**n_units`` under ``null="units"`` and
    the product over units of ``C(n_a + n_b, n_a)`` under ``null="trials"``. Otherwise
    ``n_shuffles`` random arrangements are drawn and the p value is
    ``(1 + #{T*max >= T_d}) / (1 + n_shuffles)``. Phipson and Smyth, 2010, doi:10.2202/1544-6115.1585
    give this form, which is valid without the identity being drawn. A resampled ``T*max``
    reaches ``T_d`` when it is at least ``T_d`` up to the permutation module's tie tolerance
    (``_TIE_RTOL``, 100 machine epsilons).

    The max-t p values control the family-wise error over depth. In the weak sense they control
    it under the global null. In the strong sense they control it only under subset pivotality,
    which this function does not check. The null-calibration checks of this function test the
    global null; localization checks test one partial alternative with independent bins, where
    subset pivotality holds. Partial alternatives with dependent bins are not tested.

    Prevalence is tested per bin by the exact two-sided sign test (``scipy.stats.binomtest``,
    ``p = 0.5``) over the units with a non-zero effect. A bin whose unit effects are all zero, or
    which has ``n_d`` below 2, has NaN and leaves the family. The sign p values are
    Holm-adjusted across the bins that remain (Holm, 1979), which controls the family-wise error
    over depth in the strong sense given valid per-bin p values. The smallest attainable sign p
    value with ``n`` units is ``2**(1 - n)``. With ``m`` bins in the family, no bin can pass Holm
    at 0.05 unless ``n >= 1 + log2(20 m)``: for ``m = 32`` that is ``n >= 11``.

    Results are labelled by the null used for magnitude, and every bin reports ``n_d``.

    Args:
        a: sequence of ``n_probes`` arrays, shape ``(n_a_i, n_bins)``: condition ``a`` trials of
            each probe, in the units of the measurement. NaN marks a missing value; infinite
            values are refused.
        b: sequence of ``n_probes`` arrays, shape ``(n_b_i, n_bins)``: condition ``b`` trials,
            with ``n_bins`` equal to ``a``'s.
        probe_ids: sequence of ``n_probes`` distinct hashable ids, one per probe.
        n_shuffles: positive integer, the number of random resamples, and the largest number of
            arrangements enumerated exactly.
        rng: required. An ``int`` seed, a ``numpy.random.Generator`` (advanced in place), or
            ``None`` for fresh OS entropy. NumPy's global state is never read.
        unit_ids: optional sequence of ``n_probes`` ids naming the independent unit of each probe.
            Defaults to ``probe_ids``.
        null: ``"units"`` (the default, population sign flips) or ``"trials"`` (fixed-effects
            label shuffles within units).

    Returns:
        A :class:`PooledLaminarContrastResult`.

    Raises:
        ValueError: On an unknown ``null``; mismatched lengths or bin counts; non-unique
            ``probe_ids``; an empty condition for any probe; infinite values; a non-positive
            ``n_shuffles``; or, under ``null="trials"``, probes of one unit with unequal trial
            counts.
        TypeError: From :func:`jnwb._rng.resolve_rng` on an unsupported ``rng``.
    """
    a_list, b_list, _labels, units_probes, n_bins = _validate_pooled_inputs(
        a, b, probe_ids, unit_ids, null, n_shuffles
    )
    n_probes = len(a_list)
    n_units = len(units_probes)

    seed = int(rng) if isinstance(rng, numbers.Integral) and not isinstance(rng, bool) else None
    rng = resolve_rng(rng, func_name="pooled_laminar_contrast")

    if null == "units":
        probe_eff = _probe_effects_finite(a_list, b_list)
        e_obs = _unit_effects(probe_eff, units_probes)
    else:
        stacked = [np.vstack([a_list[i], b_list[i]]) for i in range(n_probes)]
        n_a = [a_list[members[0]].shape[0] for members in units_probes]
        n_tot = [stacked[members[0]].shape[0] for members in units_probes]
        identity = [np.arange(n_tot[u]) < n_a[u] for u in range(n_units)]
        e_obs = _split_effects(stacked, units_probes, identity)

    n_d, effect, t_obs = _bin_stats(e_obs[None])
    n_d = n_d[0]
    effect = effect[0]
    t_obs = t_obs[0]
    family = n_d >= 2

    magnitude_p = np.full(n_bins, np.nan)
    n_resamples = 0
    enumerated = False
    if family.any():
        if null == "units":
            total = 1 << n_units
            if total <= n_shuffles:
                bits = (np.arange(total)[:, None] >> np.arange(n_units)) & 1
                signs = 1.0 - 2.0 * bits
                enumerated = True
            else:
                total = n_shuffles
                signs = 1.0 - 2.0 * rng.integers(0, 2, size=(n_shuffles, n_units))
            n_resamples = total
            arrangements = (signs[k][:, None] * e_obs for k in range(total))
        else:
            comb_counts = [math.comb(n_tot[u], n_a[u]) for u in range(n_units)]
            big_m = math.prod(comb_counts)
            if big_m <= n_shuffles:
                enumerated = True
                n_resamples = big_m
                per_unit = []
                for u in range(n_units):
                    masks = []
                    for chosen in itertools.combinations(range(n_tot[u]), n_a[u]):
                        m = np.zeros(n_tot[u], dtype=bool)
                        m[list(chosen)] = True
                        masks.append(m)
                    per_unit.append(masks)
                arrangements = (
                    _split_effects(stacked, units_probes, list(choice))
                    for choice in itertools.product(*per_unit)
                )
            else:
                n_resamples = n_shuffles
                arrangements = _random_trial_splits(
                    stacked, units_probes, n_a, n_tot, n_shuffles, rng
                )
        t_max = _family_max_t(arrangements, family, n_units, n_bins)
        count_ge = _count_at_least(t_max, t_obs[family])
        if enumerated:
            magnitude_p[family] = count_ge / n_resamples
        else:
            magnitude_p[family] = (1.0 + count_ge) / (1.0 + n_resamples)

    positive = np.sum(e_obs > 0, axis=0).astype(int)
    negative = np.sum(e_obs < 0, axis=0).astype(int)
    dropped = np.sum(e_obs == 0, axis=0).astype(int)
    sign_p = np.full(n_bins, np.nan)
    for d in np.flatnonzero(family):
        nonzero = int(positive[d] + negative[d])
        if nonzero >= 1:
            sign_p[d] = stats.binomtest(int(positive[d]), nonzero, 0.5).pvalue

    return PooledLaminarContrastResult(
        n_d=n_d.astype(int),
        effect=effect,
        magnitude_t=t_obs,
        null=null,
        magnitude_p=magnitude_p,
        sign_p=sign_p,
        sign_p_holm=_holm(sign_p),
        n_positive=positive,
        n_negative=negative,
        n_dropped=dropped,
        n_resamples=int(n_resamples),
        enumerated=bool(enumerated),
        seed=seed,
    )


def _probe_effects_finite(a_list, b_list) -> np.ndarray:
    """Per-probe effects under null='units': means over each probe's finite trials."""
    eff = np.full((len(a_list), a_list[0].shape[1]), np.nan)
    for i, (xa, xb) in enumerate(zip(a_list, b_list)):
        fa = np.isfinite(xa)
        fb = np.isfinite(xb)
        na = fa.sum(axis=0)
        nb = fb.sum(axis=0)
        present = (na > 0) & (nb > 0)
        mean_a = np.where(fa, xa, 0.0).sum(axis=0)
        mean_b = np.where(fb, xb, 0.0).sum(axis=0)
        eff[i, present] = mean_a[present] / na[present] - mean_b[present] / nb[present]
    return eff


def _nanmean_rows(rows: np.ndarray) -> np.ndarray:
    """Mean over axis 0 of the finite entries; NaN where none is finite."""
    ok = np.isfinite(rows)
    count = ok.sum(axis=0)
    total = np.where(ok, rows, 0.0).sum(axis=0)
    out = np.full(rows.shape[1], np.nan)
    out[count > 0] = total[count > 0] / count[count > 0]
    return out


def _unit_effects(probe_eff: np.ndarray, units_probes: List[List[int]]) -> np.ndarray:
    """Unit effects: the mean of each unit's present probe effects, NaN where none is present."""
    return np.vstack([_nanmean_rows(probe_eff[members]) for members in units_probes])


def _split_effects(stacked, units_probes, masks) -> np.ndarray:
    """Unit effects under one label arrangement, one boolean mask of trials per unit.

    A probe's effect is the mean over the mask's trials minus the mean over the rest. Any NaN
    trial makes that probe's effect NaN at the bin, so presence is fixed under every mask.
    """
    n_bins = stacked[0].shape[1]
    out = np.empty((len(units_probes), n_bins))
    for u, members in enumerate(units_probes):
        m = masks[u]
        rows = np.vstack([stacked[i][m].mean(axis=0) - stacked[i][~m].mean(axis=0) for i in members])
        out[u] = _nanmean_rows(rows)
    return out


def _random_trial_splits(stacked, units_probes, n_a, n_tot, n_draws, rng) -> Iterator[np.ndarray]:
    """Yield unit effects for ``n_draws`` independent random arrangements, one per unit each."""
    for _ in range(n_draws):
        masks = []
        for u in range(len(units_probes)):
            m = np.zeros(n_tot[u], dtype=bool)
            m[rng.permutation(n_tot[u])[: n_a[u]]] = True
            masks.append(m)
        yield _split_effects(stacked, units_probes, masks)


def _bin_stats(effects: np.ndarray):
    """(n_d, mean, T) per bin for unit effects of shape (..., units, bins).

    ``T`` is the absolute one-sample t with the unit effects' own standard error; ``0`` when
    every unit effect is zero and ``inf`` when they are one non-zero constant. NaN where fewer
    than two units are present.
    """
    present = np.isfinite(effects)
    n = present.sum(axis=-2)
    total = np.where(present, effects, 0.0).sum(axis=-2)
    with np.errstate(invalid="ignore", divide="ignore", over="ignore", under="ignore"):
        mean = total / n
        # t is scale-invariant, so each bin is divided by its largest magnitude before the
        # squares are formed: squares of effects near 1e-200 would underflow to zero.
        scale = np.where(present, np.abs(effects), 0.0).max(axis=-2)
        scale = np.where(scale > 0, scale, 1.0)
        scaled = effects / scale[..., None, :]
        scaled_mean = np.where(present, scaled, 0.0).sum(axis=-2) / n
        dev = np.where(present, scaled - scaled_mean[..., None, :], 0.0)
        sd = np.sqrt((dev * dev).sum(axis=-2) / (n - 1))
        t = np.abs(scaled_mean) / (sd / np.sqrt(n))
        hi = np.where(present, effects, -np.inf).max(axis=-2)
        lo = np.where(present, effects, np.inf).min(axis=-2)
    # A zero standard error is a constant set of unit effects; both tests are on the values.
    degenerate = (hi == lo) | (sd == 0)
    t = np.where(degenerate, np.where(hi == 0, 0.0, np.inf), t)
    t = np.where(n >= 2, t, np.nan)
    mean = np.where(n >= 2, mean, np.nan)
    return n, mean, t


def _family_max_t(arrangements: Iterable[np.ndarray], family: np.ndarray, n_units: int, n_bins: int) -> np.ndarray:
    """``T*max`` over the family for each arrangement's unit effects, batched for memory."""
    chunk = max(1, _BATCH_FLOATS // max(1, n_units * n_bins))
    out: List[np.ndarray] = []
    buffer: List[np.ndarray] = []
    for effects in arrangements:
        buffer.append(effects)
        if len(buffer) == chunk:
            out.append(_max_over(np.stack(buffer), family))
            buffer = []
    if buffer:
        out.append(_max_over(np.stack(buffer), family))
    return np.concatenate(out)


def _max_over(batch: np.ndarray, family: np.ndarray) -> np.ndarray:
    _, _, t = _bin_stats(batch)
    return t[:, family].max(axis=1)


def _count_at_least(t_max: np.ndarray, t_obs: np.ndarray) -> np.ndarray:
    """#{T*max >= T_d} for each bin, counting values within _TIE_RTOL of T_d as reaching it."""
    threshold = np.where(np.isfinite(t_obs), t_obs * (1.0 - _TIE_RTOL), t_obs)
    ordered = np.sort(t_max)
    return t_max.size - np.searchsorted(ordered, threshold, side="left")


def _holm(p: np.ndarray) -> np.ndarray:
    """Holm step-down adjustment of the finite entries of ``p``; NaN elsewhere."""
    out = np.full(p.shape, np.nan)
    keep = np.flatnonzero(np.isfinite(p))
    if keep.size == 0:
        return out
    values = p[keep]
    m = values.size
    order = np.argsort(values, kind="stable")
    scaled = (m - np.arange(m)) * values[order]
    adjusted = np.minimum(1.0, np.maximum.accumulate(scaled))
    result = np.empty(m)
    result[order] = adjusted
    out[keep] = result
    return out
