"""
jnwb.physmap -- PhysMAP: one graph over several electrophysiological measures of each unit.

PhysMAP (Lee et al. 2026) applies the weighted-nearest-neighbor (WNN) method of Hao et al.
(2021) to units measured in several ways (for example waveform shape, interspike-interval
distribution and autocorrelogram). Each measure is a modality. Each unit gets one weight per
modality, from how well its neighbors in that modality predict it compared with its neighbors
in the other modalities, and the units are linked by the weighted sum of the per-modality
affinities.

Three functions:

1. `prepare_modality` scales the features of one modality and rotates them onto their
   principal components.
2. `modality_weights` returns the per-unit weights of two or more modalities.
3. `physmap` builds the weighted-nearest-neighbor graph, partitions it with Louvain community
   detection and, on request, lays it out in two dimensions.

A cluster is a group of units with similar measures. It is not a proven cell type.

The equations are those of Hao et al. (2021, STAR Methods, "Weighted Nearest Neighbor
Analysis"), written here from the article. For unit i and modality m, with x(m, i) the
L2-normalized row and d the Euclidean distance:

* kernel: ``theta_m(i, y) = exp(-max(d(x(m, i), y) - d1, 0) / (sigma - d1))``, where ``d1`` is
  the distance from i to its nearest neighbor in m and ``sigma`` is the bandwidth of i in m;
* bandwidth: each unit's neighbor set is its ``n_neighbors`` nearest units; among the units
  whose set shares at least one member with that of i, the 20 with the lowest Jaccard index,
  and among equal indices the farthest from i, are averaged by distance;
* prediction: the mean row of modality m over the neighbors of i found in modality n;
* ratio: ``s(m, n) = theta_m(i, own prediction) / (theta_m(i, prediction from n) + eps)``;
* weight: ``w_m = sum_n exp(s(m, n)) / sum_m sum_n exp(s(m, n))``, over n different from m;
* similarity: ``theta(i, j) = sum_m w_m(i) theta_m(i, x(m, j))``.

The articles leave these points open, and the choices here are: a unit is not one of its own
neighbors; a unit with fewer than 20 units sharing a neighbor uses all of them; where
``sigma = d1`` the kernel is its limit, 1 up to ``d1`` and 0 beyond. The bandwidth printed in
the cross-modality affinity of the M-modality equations carries the subscript of the
two-modality example; the bandwidth of modality m is used.

The module differs from the published PhysMAP analysis, which runs Seurat v4:

* affinity ratio: Lee et al. (2026, eqs. 3-4) print the denominator in the space of the other
  modality, ``theta_n(i, prediction from m)`` for the row of modality n predicted from the
  neighbors found in m. The ratio here is that of Hao et al., above, whose denominator stays in
  the space of modality m;
* clustering is Louvain where the article uses Leiden;
* the graph follows Hao et al. (the ``n_neighbors`` most similar units among the union of each
  modality's ``knn_range`` nearest) and is then symmetrized by the fuzzy union of Lee et al.
  (2026, eq. 7), where Lee et al. describe symmetrizing all pairs before a neighbor search with
  k = 200;
* `prepare_modality` keeps all principal components by default, where the article reduces every
  modality to the smallest input dimension;
* `prepare_modality` does not apply the centered log-ratio transform the article lists, which
  is undefined for signed measures such as waveforms.

The resolution follows `jnwb.wavemap`: a larger resolution gives fewer, larger clusters. It
is the reciprocal of the gamma of Lee et al. (2026, eq. 8).

`prepare_modality` and `modality_weights` need only NumPy and SciPy. `physmap` needs the
``wavemap`` extra (``umap-learn`` and ``networkx``): ``pip install jnwb[wavemap]``.

References:
    Lee, E. K., et al. (2026). A multimodal approach for visualizing and identifying
    electrophysiological cell types in vivo. Nature Communications 17, 5241.
    doi:10.1038/s41467-026-71331-0

    Hao, Y., et al. (2021). Integrated analysis of multimodal single-cell data. Cell 184(13),
    3573-3587. doi:10.1016/j.cell.2021.04.048

    Blondel, V. D., et al. (2008). Fast unfolding of communities in large networks. Journal
    of Statistical Mechanics P10008. doi:10.1088/1742-5468/2008/10/P10008
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import numpy as np
from scipy import sparse
from scipy.spatial.distance import cdist
from scipy.special import logsumexp, softmax

from ._rng import DEFAULT_SEED, RNGLike, resolve_rng
from .wavemap import _louvain, _require_extra, _resolution, _seeds

__all__ = [
    "PhysMAPResult",
    "modality_weights",
    "physmap",
    "prepare_modality",
]

#: Units averaged for the kernel bandwidth (Hao et al. 2021: "the 20 cells in the dataset
#: with the lowest non-zero Jaccard similarity"), independent of ``n_neighbors``.
_BANDWIDTH_UNITS = 20
#: A kernel width ``sigma - d1`` at or below this is zero up to rounding; rows are unit length.
_ZERO_WIDTH = 1e-12
#: UMAP's default; neither article states the minimum distance of the layout.
_MIN_DIST = 0.1


class _Modality(NamedTuple):
    x: np.ndarray       # L2-normalized rows
    d: np.ndarray       # (n, n) Euclidean distances
    order: np.ndarray   # (n, n) units by increasing distance, the unit itself last
    d1: np.ndarray      # distance to the nearest neighbor
    sigma: np.ndarray   # kernel bandwidth


def _integer(value, label: str, func_name: str, minimum: int) -> int:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)) or value < minimum:
        raise ValueError(f"{func_name}: {label} must be an int >= {minimum}; got {value!r}.")
    return int(value)


def _real_array(value, label: str, func_name: str) -> np.ndarray:
    """`value` as a float array; ValueError rather than reading a masked or imaginary part."""
    a = np.ma.asarray(value)
    if np.ma.is_masked(a):
        raise ValueError(
            f"{func_name}: {label} holds masked values, which would be read as data; drop those "
            "units or features."
        )
    if np.iscomplexobj(a):
        raise ValueError(f"{func_name}: {label} is complex; pass real values.")
    return np.asarray(a.data, dtype=float)


def _normalized_modalities(modalities, n_neighbors: int, func_name: str) -> Tuple[tuple, List[np.ndarray]]:
    """Names and L2-normalized ``(n_units, n_features)`` arrays of `modalities`, or ValueError."""
    if not isinstance(modalities, Mapping) or len(modalities) < 2:
        raise ValueError(
            f"{func_name}: modalities must map a name to (n_units, n_features) for two or more "
            "modalities."
        )
    names = tuple(modalities)
    out: List[np.ndarray] = []
    for name in names:
        x = _real_array(modalities[name], f"modalities[{name!r}]", func_name)
        if x.ndim != 2 or x.shape[1] < 2:
            raise ValueError(
                f"{func_name}: modalities[{name!r}] must be (n_units, n_features) with two or "
                f"more features (L2 normalization of one keeps only its sign); got {x.shape}."
            )
        if out and x.shape[0] != out[0].shape[0]:
            raise ValueError(
                f"{func_name}: modalities must hold the same units in the same rows; "
                f"{names[0]!r} has {out[0].shape[0]} rows and {name!r} has {x.shape[0]}."
            )
        if not np.all(np.isfinite(x)):
            raise ValueError(
                f"{func_name}: modalities[{name!r}] holds {int(np.sum(~np.isfinite(x)))} NaN or "
                "infinite value(s); drop those units from every modality."
            )
        peak = np.max(np.abs(x), axis=1, keepdims=True)
        if np.any(peak == 0):
            raise ValueError(
                f"{func_name}: modalities[{name!r}] has a row of zeros, which has no direction."
            )
        x = x / peak  # before the norm, so that squaring neither overflows nor underflows
        out.append(x / np.linalg.norm(x, axis=1, keepdims=True))
    if out[0].shape[0] <= n_neighbors:
        raise ValueError(
            f"{func_name}: {out[0].shape[0]} units is not more than n_neighbors={n_neighbors}."
        )
    return names, out


def _affinity(distance, d1, sigma) -> np.ndarray:
    """The UMAP kernel of Hao et al. (2021), broadcast over its arguments."""
    excess = np.maximum(distance - d1, 0.0)
    width = sigma - d1
    ok = width > _ZERO_WIDTH
    return np.where(ok, np.exp(-excess / np.where(ok, width, 1.0)),
                    (excess <= _ZERO_WIDTH).astype(float))


def _modality(x: np.ndarray, n_neighbors: int, name, func_name: str) -> _Modality:
    n = x.shape[0]
    d = cdist(x, x)
    others = d.copy()
    np.fill_diagonal(others, np.inf)
    order = np.argsort(others, axis=1, kind="stable")
    d1 = d[np.arange(n), order[:, 0]]

    rows = np.repeat(np.arange(n), n_neighbors)
    member = sparse.csr_matrix(
        (np.ones(n * n_neighbors, dtype=np.int32), (rows, order[:, :n_neighbors].ravel())),
        shape=(n, n))
    # Every set has n_neighbors members, so the Jaccard index rises with the number shared.
    shared = (member @ member.T).tocsr()
    sigma = np.empty(n)
    for i in range(n):
        start, stop = shared.indptr[i], shared.indptr[i + 1]
        units, count = shared.indices[start:stop], shared.data[start:stop]
        keep = (units != i) & (count > 0)
        units, count = units[keep], count[keep]
        if units.size == 0:
            raise ValueError(
                f"{func_name}: in modalities[{name!r}] no unit shares a neighbor with unit {i}, "
                "so it has no kernel bandwidth; raise n_neighbors."
            )
        first = np.lexsort((-d[i, units], count))[:_BANDWIDTH_UNITS]
        sigma[i] = d[i, units[first]].mean()
    return _Modality(x, d, order, d1, sigma)


def _weights(states: List[_Modality], n_neighbors: int, eps: float) -> np.ndarray:
    """``(n_units, M)`` modality weights (Hao et al. 2021, generalized to M modalities)."""
    scores = []
    for m, own in enumerate(states):
        theta = []
        for source in states:
            predicted = own.x[source.order[:, :n_neighbors]].mean(axis=1)
            distance = np.linalg.norm(own.x - predicted, axis=1)
            theta.append(_affinity(distance, own.d1, own.sigma))
        ratios = np.stack([theta[m] / (theta[n] + eps) for n in range(len(states)) if n != m])
        scores.append(logsumexp(ratios, axis=0))  # log of sum_n exp(s): exp(s) alone overflows
    return softmax(np.stack(scores, axis=1), axis=1)


def modality_weights(modalities, *, n_neighbors: int = 20, eps: float = 1e-4) -> np.ndarray:
    """Per-unit weight of each modality (Hao et al. 2021, STAR Methods).

    Rows are L2-normalized first. A weight is high where the neighbors found in that modality
    predict the unit's row better than neighbors found in the other modalities do; the
    equations are in the module docstring. The weights of a unit are non-negative and sum
    to 1. They say how the modalities compare for that unit, not how much either says about
    a cell type. Units at exactly equal distance are ranked by row order, so data with exact
    ties can give different weights when the rows are reordered. Each modality holds two dense
    ``(n_units, n_units)`` arrays, its distances and their order.

    Args:
        modalities: Mapping of name to ``(n_units, n_features)`` finite array, two or more
            entries with the same units in the same rows and two or more features each, for
            example the output of `prepare_modality`.
        n_neighbors: Size of each unit's neighbor set, less than ``n_units``. Default 20, the
            default k of Hao et al. and of Lee et al. (2026).
        eps: Added to the denominator of each affinity ratio. Default 1e-4 (Hao et al.).

    Returns:
        ``(n_units, n_modalities)`` array; column ``m`` is the ``m``-th entry of `modalities`
        in iteration order.

    Raises:
        ValueError: If `modalities` is not a mapping of two or more 2-D arrays with matching
            rows, or holds a NaN, an infinity, a masked or complex value or a row of zeros; if `n_neighbors` is not a
            positive int below ``n_units``; if `eps` is not finite and positive; or if a unit
            shares no neighbor with any other, which leaves it without a bandwidth.

    References:
        Hao, Y., et al. (2021). Cell 184(13), 3573-3587. doi:10.1016/j.cell.2021.04.048
    """
    name = "modality_weights"
    k = _integer(n_neighbors, "n_neighbors", name, 1)
    if not (np.isfinite(eps) and eps > 0):
        raise ValueError(f"{name}: eps must be finite and positive; got {eps!r}.")
    names, xs = _normalized_modalities(modalities, k, name)
    states = [_modality(x, k, label, name) for label, x in zip(names, xs)]
    return _weights(states, k, float(eps))


def prepare_modality(x, *, n_components: Optional[int] = None, scale: bool = True) -> np.ndarray:
    """Z-score each feature of one modality and project onto its principal components.

    Lee et al. (2026, Methods, "PhysMAP preprocessing") list, for each modality: PCA to the
    smallest feature count among the input modalities (Seurat requires equal sizes), a
    centered log-ratio transform, and rescaling each feature to unit variance and zero mean.
    Here the features are centered and scaled first and PCA follows, and the log-ratio
    transform, undefined for signed values, is not applied. This module's `physmap` does not
    require equal sizes; to follow the article's rule, pass the smallest feature count of
    your modalities as `n_components`.

    With every component kept, the rotation leaves the distances between units unchanged. A
    feature that is equal in every unit contributes nothing. Each component's sign is set so
    that its largest-magnitude loading is positive.

    Args:
        x: ``(n_units, n_features)`` finite array, two or more units.
        n_components: Components to keep, from 1 to ``min(n_units - 1, n_features)``; None
            keeps that maximum.
        scale: Divide each centered feature by its sample standard deviation (``ddof=1``).

    Returns:
        ``(n_units, n_components)`` float array of component scores.

    Raises:
        ValueError: If `x` is not 2-D with two or more rows, holds a NaN, an infinity or a
            masked value (nothing is filled in), is complex or has no feature that varies, or if `n_components` is out
            of range.

    References:
        Lee, E. K., et al. (2026). Nat. Commun. 17, 5241. doi:10.1038/s41467-026-71331-0
    """
    name = "prepare_modality"
    a = _real_array(x, "x", name)
    if a.ndim != 2 or a.shape[0] < 2 or a.shape[1] < 1:
        raise ValueError(
            f"{name}: x must be (n_units, n_features) with two or more units; got {a.shape}."
        )
    if not np.all(np.isfinite(a)):
        raise ValueError(
            f"{name}: x holds {int(np.sum(~np.isfinite(a)))} NaN or infinite value(s); drop "
            "those units or features."
        )
    most = min(a.shape[0] - 1, a.shape[1])
    keep = most if n_components is None else _integer(n_components, "n_components", name, 1)
    if keep > most:
        raise ValueError(f"{name}: n_components={keep} exceeds {most} for x of shape {a.shape}.")
    varies = a.max(axis=0) != a.min(axis=0)
    if not varies.any():
        raise ValueError(f"{name}: no feature of x varies across units.")
    z = np.where(varies, a - a.mean(axis=0), 0.0)
    if scale:
        peak = np.where(varies, np.max(np.abs(z), axis=0), 1.0)
        z = z / peak  # before the deviation, so that squaring cannot underflow to zero
        z = z / np.where(varies, z.std(axis=0, ddof=1), 1.0)
    u, s, vt = np.linalg.svd(z, full_matrices=False)
    sign = np.sign(vt[np.arange(vt.shape[0]), np.argmax(np.abs(vt), axis=1)])
    return (u * (s * sign))[:, :keep]


@dataclass(frozen=True)
class PhysMAPResult:
    """What `physmap` returns.

    Attributes:
        labels: ``(n_units,)`` int cluster labels, 0 for the largest cluster, then by
            decreasing size (ties by the smallest member row). A cluster is a group of units
            with similar measures, not a proven cell type.
        n_clusters: Number of clusters.
        modularity: Newman modularity (resolution 1) of the partition on `graph`.
        resolution: The Markov-time resolution used.
        weights: ``(n_units, n_modalities)`` modality weights, columns in the order of
            ``parameters["modalities"]``; each row sums to 1.
        graph: Symmetric weighted-nearest-neighbor graph, a ``scipy.sparse``
            ``(n_units, n_units)`` matrix.
        embedding: ``(n_units, 2)`` UMAP layout of `graph`, or None when not requested.
        neighbors: ``(n_units, n_neighbors)`` int rows of each unit's weighted nearest
            neighbors, most similar first.
        parameters: ``modalities``, ``n_neighbors``, ``knn_range`` (as applied), ``eps``,
            ``min_dist`` and the two integer seeds drawn from `rng` (``umap_seed``,
            ``louvain_seed``).

    References:
        Lee, E. K., et al. (2026). Nat. Commun. 17, 5241. doi:10.1038/s41467-026-71331-0
        Hao, Y., et al. (2021). Cell 184(13), 3573-3587. doi:10.1016/j.cell.2021.04.048
    """

    labels: np.ndarray
    n_clusters: int
    modularity: float
    resolution: float
    weights: np.ndarray
    graph: Any
    embedding: Optional[np.ndarray]
    neighbors: np.ndarray
    parameters: Dict[str, Any]


def _layout(graph, data: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
    """UMAP's force-directed layout of a precomputed graph; `data` places separate components."""
    from umap.umap_ import find_ab_params, simplicial_set_embedding

    a, b = find_ab_params(1.0, _MIN_DIST)
    embedding, _ = simplicial_set_embedding(
        np.asarray(data, dtype=np.float32), graph.astype(np.float32).tocoo(), 2, 1.0, a, b, 1.0,
        5, None, "spectral", rng, "euclidean", {}, False, {}, False)
    return np.asarray(embedding)


def physmap(modalities, *, resolution: float, n_neighbors: int = 20, knn_range: int = 200,
            embedding: bool = True, rng: RNGLike = DEFAULT_SEED) -> PhysMAPResult:
    """Cluster units on the weighted-nearest-neighbor graph of several measures (PhysMAP).

    Each unit's weights come from `modality_weights`. Among the union of its `knn_range`
    nearest units in each modality, the `n_neighbors` with the highest weighted affinity
    ``sum_m w_m(i) theta_m(i, j)`` are its neighbors (Hao et al. 2021). That directed graph
    ``A``, weighted by the affinity, is symmetrized as ``A + A^T - A * A^T`` (Lee et al.
    2026, eq. 7) and partitioned by Louvain at `resolution` in the convention of
    `jnwb.wavemap` (larger, fewer clusters). There is no default resolution: compare several
    and report the one used; neither article fixes one (Lee et al. scanned their gamma from 0.1
    to 3.0). The module docstring lists where this departs from the published analysis. The
    weights of each unit sum to 1. Clusters are groups of units with similar measures, not
    proven cell types.

    Exact ties are broken by row order: units at equal distance in a modality, or with equal
    affinity in the joint graph, are ranked lower row first, so data with exact ties can give
    different results when the rows are reordered.

    Each modality holds two dense ``(n_units, n_units)`` arrays, its distances and their order.

    Args:
        modalities: Mapping of name to ``(n_units, n_features)`` finite array, two or more
            entries with the same units in the same rows and two or more features each,
            ``n_units > n_neighbors``. Rows are L2-normalized here; scale features first
            (`prepare_modality`).
        resolution: Louvain resolution (Markov time), finite and positive.
        n_neighbors: Neighbors per unit, in each modality and in the joint graph. Default 20,
            the per-modality value of Hao et al. and of Lee et al. (2026). Hao et al. use it
            for the joint graph too; Lee et al. state 200 there.
        knn_range: Candidates each modality contributes, at least `n_neighbors`; capped at
            ``n_units - 1``. Default 200 (Hao et al.).
        embedding: Also compute the 2-d layout, for display; it does not enter the clustering.
        rng: Seed or Generator for the layout and Louvain seeds.

    Returns:
        `PhysMAPResult`.

    Raises:
        ValueError: As `modality_weights`; also if `resolution` is not finite and positive, or
            `knn_range` is not an int >= `n_neighbors`.
        ImportError: Without the ``wavemap`` extra.
        TypeError: If `rng` is not an int, a Generator or None.

    References:
        Lee, E. K., et al. (2026). Nat. Commun. 17, 5241. doi:10.1038/s41467-026-71331-0
        Hao, Y., et al. (2021). Cell 184(13), 3573-3587. doi:10.1016/j.cell.2021.04.048
        Blondel, V. D., et al. (2008). J. Stat. Mech. P10008. doi:10.1088/1742-5468/2008/10/P10008
    """
    name = "physmap"
    k = _integer(n_neighbors, "n_neighbors", name, 1)
    reach = _integer(knn_range, "knn_range", name, k)
    resolution = _resolution(resolution, name)
    names, xs = _normalized_modalities(modalities, k, name)
    gen = resolve_rng(rng, func_name=name)
    _require_extra(name)
    umap_seed, louvain_seed = _seeds(gen)

    n = xs[0].shape[0]
    reach = min(reach, n - 1)
    eps = 1e-4
    states = [_modality(x, k, label, name) for label, x in zip(names, xs)]
    weights = _weights(states, k, eps)

    neighbors = np.empty((n, k), dtype=int)
    similarity = np.empty((n, k))
    for i in range(n):
        candidates = np.unique(np.concatenate([st.order[i, :reach] for st in states]))
        theta = sum(weights[i, m] * _affinity(st.d[i, candidates], st.d1[i], st.sigma[i])
                    for m, st in enumerate(states))
        top = np.argsort(-theta, kind="stable")[:k]
        neighbors[i], similarity[i] = candidates[top], theta[top]
    directed = sparse.csr_matrix(
        (np.minimum(similarity.ravel(), 1.0), (np.repeat(np.arange(n), k), neighbors.ravel())),
        shape=(n, n))
    graph = (directed + directed.T - directed.multiply(directed.T)).tocsr()
    graph.eliminate_zeros()

    labels, q = _louvain(graph, resolution, louvain_seed)
    emb = _layout(graph, np.hstack(xs), np.random.RandomState(umap_seed)) if embedding else None
    return PhysMAPResult(labels=labels, n_clusters=int(labels.max()) + 1, modularity=q,
                         resolution=resolution, weights=weights, graph=graph, embedding=emb,
                         neighbors=neighbors,
                         parameters={"modalities": names, "n_neighbors": k, "knn_range": reach,
                                     "eps": eps, "min_dist": _MIN_DIST, "umap_seed": umap_seed,
                                     "louvain_seed": louvain_seed})


import sys as _sys
import types as _types


class _CallablePhysMAPModule(_types.ModuleType):
    __call__ = staticmethod(physmap)


_this_mod = _sys.modules[__name__]
if not isinstance(_this_mod, _CallablePhysMAPModule):
    _this_mod.__class__ = _CallablePhysMAPModule
del _this_mod
