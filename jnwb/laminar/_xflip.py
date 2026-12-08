"""xFLIP: laminar blocks from the cross-channel correlation profile."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Tuple, Union
import warnings
import numpy as np
from .._dictlike import DictAccessMixin
from .._rng import recorded_rng
from .._units import Default, resolve_unit_alias
from ._vflip2 import LAYER4_THICKNESS_MM, VFlip2Result
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.linalg import toeplitz
from scipy.spatial.distance import squareform
from scipy.stats import rankdata
from ..permutation import _TIE_RTOL, _count_at_least_as_extreme, _count_each_at_least_as_extreme


@dataclass(frozen=True)
class XFlipResult(DictAccessMixin):
    """Container for Cross-Channel Laminar Correlation Profile (xFLIP) results.

    Attributes:
        corr_matrix: 2D array of shape (n_channels, n_channels) containing the
            computed or supplied inter-channel correlation matrix.
        block_bounds: Tuple of half-open integer index intervals (start, end)
            defining each contiguous contact block along the probe shaft.
        boundaries: Tuple of integer contact indices where block boundaries occur.
        labels: 1D integer array of shape (n_channels,) with block membership (0, 1, ...).
        modularity: Observed modularity/contrast score Q = mean(within) - mean(between).
        p_values: Dict mapping test names to Monte Carlo p-values ('omnibus' and per-boundary).
        accepted: Boolean flag indicating whether the block partition is statistically
            significant (p <= alpha) and satisfies all structural constraints.
        rejection_reason: Diagnostic reason string if rejected, or None if accepted.
        method: Correlation method used ('pearson', 'spearman', 'partial', or 'precomputed').
        n_channels: Number of channels evaluated.
        n_blocks: Number of detected blocks.
        boundary_drops: Optional dict mapping each interior boundary index to its
            local correlation drop (within-block neighbor correlation minus cross-boundary correlation).
        surrogate_seed_entropy: The entropy the surrogate generator was built from: the
            seed for an int `rng`, the fresh OS entropy drawn for `rng=None`, and the child
            seed drawn from a `Generator`. Passing it back as `rng` reproduces `p_values`.
            None when no surrogates were drawn.
        window: The probe rows `(first, last)`, inclusive and ascending, the call was
            restricted to, or None for the whole probe. `block_bounds`, `boundaries`, the
            `boundary_<b>` keys of `p_values` and the keys of `boundary_drops` are probe rows;
            `corr_matrix`, `labels` and `n_channels` cover the window's rows only.
        boundaries_um: `boundaries` times `contact_spacing`, in um from probe row 0, or None
            when no `contact_spacing` was given.
        null_method: The surrogate null that produced `p_values`: `'homogeneous'`,
            `'autocorr_preserving'` or `'permute_channels'` (`'auto'` records what it
            resolved to). None when no surrogate test ran (a refusal before the null,
            or `n_surrogates=0`).
    """

    corr_matrix: np.ndarray
    block_bounds: Tuple[Tuple[int, int], ...]
    boundaries: Tuple[int, ...]
    labels: np.ndarray
    modularity: float
    p_values: Dict[str, float]
    accepted: bool
    rejection_reason: Optional[str]
    method: str
    n_channels: int
    n_blocks: int
    boundary_drops: Optional[Dict[int, float]] = None
    surrogate_seed_entropy: Optional[int] = None
    window: Optional[Tuple[int, int]] = None
    boundaries_um: Optional[Tuple[float, ...]] = None
    null_method: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        """Convert result container to dictionary for serialization."""
        return {
            "corr_matrix": self.corr_matrix.copy(),
            "block_bounds": self.block_bounds,
            "boundaries": self.boundaries,
            "labels": self.labels.copy(),
            "modularity": float(self.modularity),
            "p_values": dict(self.p_values),
            "accepted": bool(self.accepted),
            "rejection_reason": self.rejection_reason,
            "method": str(self.method),
            "n_channels": int(self.n_channels),
            "n_blocks": int(self.n_blocks),
            "boundary_drops": dict(self.boundary_drops) if self.boundary_drops is not None else {},
            "surrogate_seed_entropy": self.surrogate_seed_entropy,
            "window": self.window,
            "boundaries_um": self.boundaries_um,
            "null_method": self.null_method,
        }


def _window_rows(window: Any, n_rows: int) -> Tuple[int, int]:
    """The inclusive, ascending probe rows `(first, last)` a `window=` argument names."""
    if isinstance(window, VFlip2Result):
        if window.proximal_channel is None or window.distal_channel is None:
            raise ValueError("window: the VFlip2Result holds no window; vflip2 found none.")
        if not window.accepted:
            raise ValueError(
                f"window: the VFlip2Result is rejected (omega {window.omega} <= omega_cut "
                f"{window.omega_cut}); pass its (proximal_channel, distal_channel) as a pair "
                "to use its window anyway."
            )
        rows = (window.proximal_channel, window.distal_channel)
    else:
        try:
            rows = tuple(window)
        except TypeError:
            rows = ()
        if len(rows) != 2 or not all(
            isinstance(r, (int, np.integer)) and not isinstance(r, (bool, np.bool_)) for r in rows
        ):
            raise TypeError(
                f"window must be a VFlip2Result or a (proximal, distal) pair of int rows, got {window!r}"
            )
    first, last = sorted(int(r) for r in rows)
    if first < 0 or last >= n_rows:
        raise ValueError(
            f"window rows ({first}, {last}) fall outside the probe's rows 0..{n_rows - 1}"
        )
    return first, last


def _refuse_short_window(rows: Optional[Tuple[int, int]], min_block_size: int) -> None:
    """Refuse a window that cannot hold one block."""
    if rows is not None and rows[1] - rows[0] + 1 < min_block_size:
        raise ValueError(
            f"window rows {rows[0]}..{rows[1]} hold {rows[1] - rows[0] + 1} contacts, fewer "
            f"than min_block_size {min_block_size}."
        )


def _in_probe_rows(
    res: XFlipResult, rows: Optional[Tuple[int, int]], contact_spacing: Optional[float]
) -> XFlipResult:
    """`res`, computed on the window's rows, with its boundaries moved to probe rows and in um."""
    if rows is None and contact_spacing is None:
        return res
    if rows is not None:
        off = rows[0]
        drops = res.boundary_drops
        res = replace(
            res,
            block_bounds=tuple((st + off, en + off) for st, en in res.block_bounds),
            boundaries=tuple(b + off for b in res.boundaries),
            p_values={
                (f"boundary_{int(k[len('boundary_'):]) + off}" if k.startswith("boundary_") else k): v
                for k, v in res.p_values.items()
            },
            boundary_drops=None if drops is None else {b + off: v for b, v in drops.items()},
            window=rows,
        )
    if contact_spacing is not None:
        res = replace(
            res, boundaries_um=tuple(float(b * contact_spacing) for b in res.boundaries)
        )
    return res


def _compute_correlation_matrix(data: np.ndarray, method: str,
                                window: Optional[Tuple[int, int]] = None) -> np.ndarray:
    """Compute (n_channels, n_channels) correlation matrix across samples.

    Args:
        data: 2D array of shape (n_channels, n_samples).
        method: 'pearson', 'spearman', or 'partial'.
        window: the probe rows `(first, last)` that `data` holds, named in the warning when a
            singular covariance is pseudo-inverted; None for every channel.
    """
    n_channels, n_samples = data.shape
    if method == "pearson":
        corr = np.corrcoef(data)
        if np.any(np.isnan(corr)):
            np.nan_to_num(corr, copy=False, nan=0.0)
            np.fill_diagonal(corr, 1.0)
        return np.clip(corr, -1.0, 1.0)

    elif method == "spearman":
        ranks = rankdata(data, axis=1)
        corr = np.corrcoef(ranks)
        if np.any(np.isnan(corr)):
            np.nan_to_num(corr, copy=False, nan=0.0)
            np.fill_diagonal(corr, 1.0)
        return np.clip(corr, -1.0, 1.0)

    elif method == "partial":
        cov = np.cov(data)
        if np.allclose(cov, 0.0):
            return np.eye(n_channels, dtype=float)
        why = None
        try:
            cond = np.linalg.cond(cov)
            if cond > _COV_COND_MAX or not np.isfinite(cond):
                why = f"condition number {cond:.3g}"
            else:
                theta = np.linalg.inv(cov)
        except np.linalg.LinAlgError as error:
            why = str(error)
        if why is not None:
            where = "every channel" if window is None else f"window rows {window[0]} to {window[1]}"
            warnings.warn(
                f"_compute_correlation_matrix: the covariance of {where} is singular ({why}), so "
                "its pseudo-inverse was used and the partial correlations are not those of the "
                "inverse covariance.",
                UserWarning,
                stacklevel=2,
            )
            theta = np.linalg.pinv(cov)

        d = np.diag(theta)
        d_pos = np.maximum(d, _PRECISION_DIAG_FLOOR)
        denom = np.sqrt(np.outer(d_pos, d_pos))
        p_corr = -theta / denom
        np.fill_diagonal(p_corr, 1.0)
        return np.clip(p_corr, -1.0, 1.0)

    raise ValueError(f"Unknown correlation method '{method}'")


def _surrogate_phase_randomize(
    data: np.ndarray,
    rng: np.random.Generator,
    magnitudes: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Fourier phase randomization independently per channel.

    Preserves each channel's empirical power spectral density and temporal
    autocorrelation R_{cc}(tau) while destroying cross-channel phase coherence.
    """
    n_channels, n_samples = data.shape
    if magnitudes is None:
        magnitudes = np.abs(np.fft.rfft(data, axis=1))
    n_freqs = magnitudes.shape[1]

    rand_phases = rng.uniform(0.0, 2.0 * np.pi, size=(n_channels, n_freqs))
    rand_phases[:, 0] = 0.0
    if n_samples % 2 == 0:
        rand_phases[:, -1] = 0.0

    surrogate_fft = magnitudes * np.exp(1j * rand_phases)
    return np.fft.irfft(surrogate_fft, n=n_samples, axis=1)


def _homogeneous_factor(corr: np.ndarray) -> np.ndarray:
    """Cholesky factor of the Toeplitz matrix of a correlation matrix's lag averages.

    r(d) is the mean of the d-th diagonal of `corr`, the correlation at lag d averaged over
    contact pairs. The Toeplitz matrix of r is floored at zero eigenvalue and rescaled to unit
    diagonal. The smallest diagonal jitter from 1e-10 up to 1e-7 that lets the factorization
    succeed is added; if none does, the matrix is not a usable null and the call raises.
    """
    n = corr.shape[0]
    r = np.array([np.mean(np.diagonal(corr, offset=d)) for d in range(n)])
    values, vectors = np.linalg.eigh(toeplitz(r))
    psd = (vectors * np.maximum(values, 0.0)) @ vectors.T
    scale = np.sqrt(np.diag(psd))
    unit = psd / np.outer(scale, scale)
    for jitter in _CHOLESKY_JITTERS:
        try:
            return np.linalg.cholesky(unit + jitter * np.eye(n))
        except np.linalg.LinAlgError:
            continue
    raise RuntimeError(
        "The homogeneous null's Toeplitz correlation needs a diagonal jitter above 1e-7 "
        "to factor; the probe's lag averages are not a usable null."
    )


def _surrogate_homogeneous(
    raw_data: np.ndarray, factor: np.ndarray, rng: np.random.Generator
) -> np.ndarray:
    """Phase-randomized channels mixed so that they carry the probe's lag-averaged correlation.

    Each channel's phase randomization is standardized to mean 0 and SD 1, then mixed by the
    Cholesky factor of the probe's Toeplitz correlation (`_homogeneous_factor` of its Pearson
    correlation). The surrogate keeps each channel's spectrum and the smooth spatial decay of
    the probe, and nothing else.
    """
    z = _surrogate_phase_randomize(raw_data, rng)
    z = (z - z.mean(axis=1, keepdims=True)) / z.std(axis=1, keepdims=True)
    return factor @ z


def _surrogate_wishart(factor: np.ndarray, n_samples: int, rng: np.random.Generator) -> np.ndarray:
    """A correlation matrix drawn as the sample correlation of the homogeneous null.

    The draw is Wishart with n_samples - 1 degrees of freedom and scale equal to the
    homogeneous null's correlation (`factor` is its Cholesky factor), normalized to unit
    diagonal.
    """
    a = factor @ rng.standard_normal((factor.shape[0], n_samples - 1))
    w = a @ a.T
    scale = np.sqrt(np.diag(w))
    return w / np.outer(scale, scale)


def _compute_contrast(corr: np.ndarray, labels: np.ndarray) -> float:
    """Compute block contrast Q = mean(within) - mean(between)."""
    n = corr.shape[0]
    triu_r, triu_c = np.triu_indices(n, k=1)
    if len(triu_r) == 0:
        return 0.0
    vals = corr[triu_r, triu_c]
    same_label = (labels[triu_r] == labels[triu_c])
    within_cnt = int(np.sum(same_label))
    between_cnt = int(np.sum(~same_label))

    mean_within = float(np.sum(vals[same_label]) / within_cnt) if within_cnt > 0 else 0.0
    mean_between = float(np.sum(vals[~same_label]) / between_cnt) if between_cnt > 0 else 0.0
    return mean_within - mean_between


def _select_count_by_min_p(obs_q: np.ndarray, surr_q: np.ndarray) -> Tuple[int, float]:
    """The candidate count with the smallest surrogate p, and a p that accounts for choosing it.

    `obs_q` is `(K,)`, the observed contrast at each candidate count; `surr_q` is `(S, K)`,
    each surrogate's contrast at the same counts. The observation and the S surrogates are
    treated as S + 1 exchangeable draws. At each count, a draw's p is the fraction of the
    draws whose contrast is at least its own, within round-off (100 machine epsilons of a
    correlation, as ``_count_at_least_as_extreme`` counts), so the observation's p is the usual
    `(1 + #exceed) / (1 + S)`. Each draw's statistic is its smallest p over the counts, and
    the returned p is the fraction of draws whose smallest p is at most the observation's:
    the selection is repeated on every surrogate. With one candidate this is exactly the
    fixed-count p.

    Among counts tied at the smallest p, the one whose observed contrast lies the most
    surrogate standard deviations above the surrogate mean is chosen, and on a further tie
    the smallest count. The tie-break chooses the partition only; the p does not depend on it.

    Returns:
        (index into the candidates, p)
    """
    draws = np.vstack([obs_q[None, :], surr_q])
    n_draws = draws.shape[0]
    # "At least its own" counts a draw within round-off of it, by the rule every jnwb null
    # uses, applied to each draw in turn: two draws that tie to round-off each count the
    # other. The width is 100 eps * max(1, |contrast|). One sort per count: O(K S log S).
    # The p that follows compares the integer counts exactly.
    at_least = np.empty(draws.shape, dtype=np.int64)
    for i in range(draws.shape[1]):
        at_least[:, i] = _count_each_at_least_as_extreme(draws[:, i], atol=_TIE_RTOL)
    smallest = at_least.min(axis=1)
    p = float(np.count_nonzero(smallest <= smallest[0]) / n_draws)

    dev = obs_q - surr_q.mean(axis=0)
    spread = surr_q.std(axis=0)
    # A count whose surrogates do not vary scores +-inf by the sign of its deviation, or 0.
    z = np.where(dev > 0, np.inf, np.where(dev < 0, -np.inf, 0.0))
    np.divide(dev, spread, out=z, where=spread > 0)
    tied = np.flatnonzero(at_least[0] == smallest[0])
    return int(tied[np.argmax(z[tied])]), p


def _optimal_contiguous_partition(
    corr: np.ndarray,
    n_blocks: int,
    min_block_size: int,
) -> Tuple[Tuple[Tuple[int, int], ...], Tuple[int, ...], float, np.ndarray]:
    """Find globally optimal contiguous partition using 1D dynamic programming.

    Maximizes the sum over blocks of W(u, v) = S(u, v)**2 / P(u, v), where S(u, v) is
    the sum of off-diagonal correlations within [u, v) and P(u, v) = (v-u)*(v-u-1)/2 is
    their number of pairs. A single-contact block has no pairs and scores 0.

    W is the squared error removed by describing a block's within-block correlations by
    their mean rather than by 0, so the partition is the block-constant least-squares fit
    to the within-block correlations. It scores each block against its own mean; an
    uncorrelated block scores near 0 at any size, which leaves the cut at the edge of a
    correlated block. Squaring discards the sign: a block of negative mean correlation
    scores as a positive one of the same magnitude.

    INTENTIONAL BREAK (0.2.7): W was S - gamma * P with gamma the probe-wide mean
    correlation. Penalising every within-block pair by one probe-wide value favoured
    blocks of equal size, and beside an uncorrelated background moved the cut toward the
    middle of the probe, where the surrogate test could still accept it. Cuts can change
    on existing data.

    Returns:
        (block_bounds, boundaries, modularity, labels)
    """
    n = corr.shape[0]
    if n_blocks == 1:
        labels = np.zeros(n, dtype=int)
        return ((0, n),), (), 0.0, labels

    prefix = np.zeros((n + 1, n + 1), dtype=float)
    prefix[1:, 1:] = np.cumsum(np.cumsum(corr, axis=0), axis=1)
    # The off-diagonal term below was already answered from `prefix` in constant
    # time while the diagonal term re-summed a slice on every call. `np.diag` returns a
    # view, so nothing was copied, but the call plus the slice plus the reduction cost
    # 4.82 of the 5.56 microseconds an `interval_w` call took -- 87% of it -- and the DP
    # makes about 93000 of them at n=256 with n_blocks=4, once per surrogate. Prefix-
    # summing the diagonal answers it the way the off-diagonal term is already answered.
    #
    # Subtracting the diagonal's running total removes it from S exactly in real
    # arithmetic; in floating point a residue of order 1e-15 per block remains, which
    # the tests that vary the diagonal show does not move a cut. The returned modularity
    # is computed separately by `_compute_contrast` from the labels, and never sees `dp`.
    diag_cum = np.concatenate(([0.0], np.cumsum(np.diag(corr))))

    def interval_w(u: int, v: int) -> float:
        sz = v - u
        if sz < min_block_size:
            return -np.inf
        total_sub = prefix[v, v] - prefix[u, v] - prefix[v, u] + prefix[u, u]
        diag_sub = diag_cum[v] - diag_cum[u]
        s_uv = 0.5 * (total_sub - diag_sub)
        p_uv = 0.5 * sz * (sz - 1)
        if p_uv == 0:
            return 0.0
        return float(s_uv * s_uv / p_uv)

    dp = np.full((n_blocks + 1, n + 1), -np.inf, dtype=float)
    parent = np.full((n_blocks + 1, n + 1), -1, dtype=int)

    for j in range(min_block_size, n + 1):
        dp[1, j] = interval_w(0, j)

    # Every (split point u, end j) pair of one block count k is scored as one array, rows u
    # and columns j. Each element goes through the same float64 operations, in the same
    # order, as `interval_w`, so the scores are bit-identical to a scalar loop's, and
    # `argmax` down a column returns the first maximum, as a loop keeping only strictly
    # greater values would. Pairs leaving a last block shorter than `min_block_size`, and
    # u whose `dp[k - 1, u]` is -inf, score -inf; a column that is -inf throughout records
    # (-inf, -1).
    diag_prefix = np.diagonal(prefix)
    for k in range(2, n_blocks + 1):
        j = np.arange(k * min_block_size, n + 1)
        if j.size == 0:
            continue
        u = np.arange((k - 1) * min_block_size, n - min_block_size + 1)
        sz = j[None, :] - u[:, None]
        total_sub = (
            diag_prefix[j][None, :] - prefix[np.ix_(u, j)] - prefix[np.ix_(j, u)].T
            + diag_prefix[u][:, None]
        )
        diag_sub = diag_cum[j][None, :] - diag_cum[u][:, None]
        s_uv = 0.5 * (total_sub - diag_sub)
        p_uv = 0.5 * sz * (sz - 1)
        w = np.divide(s_uv * s_uv, p_uv, out=np.zeros_like(s_uv), where=p_uv > 0)
        vals = dp[k - 1, u][:, None] + w
        vals[sz < min_block_size] = -np.inf
        best = np.argmax(vals, axis=0)
        best_val = vals[best, np.arange(j.size)]
        found = best_val > -np.inf
        dp[k, j] = np.where(found, best_val, -np.inf)
        parent[k, j] = np.where(found, u[best], -1)

    if dp[n_blocks, n] == -np.inf:
        labels = np.zeros(n, dtype=int)
        return ((0, n),), (), 0.0, labels

    cuts = []
    curr_j = n
    for k in range(n_blocks, 1, -1):
        u = int(parent[k, curr_j])
        cuts.append(u)
        curr_j = u
    cuts.reverse()

    boundaries = tuple(cuts)
    all_cuts = [0] + list(boundaries) + [n]
    block_bounds = tuple((all_cuts[i], all_cuts[i + 1]) for i in range(len(all_cuts) - 1))

    labels = np.zeros(n, dtype=int)
    for b_idx, (st, en) in enumerate(block_bounds):
        labels[st:en] = b_idx

    modularity = _compute_contrast(corr, labels)
    return block_bounds, boundaries, modularity, labels


def _label_change_boundaries(labels: np.ndarray) -> Tuple[int, ...]:
    """Positions along the probe where the cluster label changes."""
    return tuple(int(i) for i in range(1, len(labels)) if labels[i] != labels[i - 1])


def _partition_is_contiguous(labels: np.ndarray) -> bool:
    """Does every cluster occupy one unbroken span of the channel index?"""
    n_clusters = int(np.unique(labels).size)
    return len(_label_change_boundaries(labels)) == max(n_clusters - 1, 0)


def _unrestricted_partition(
    corr: np.ndarray,
    n_blocks: int,
) -> Tuple[Tuple[Tuple[int, int], ...], Tuple[int, ...], float, np.ndarray]:
    """Unrestricted agglomerative clustering on correlation distance matrix."""
    n = corr.shape[0]
    if n_blocks <= 1:
        labels = np.zeros(n, dtype=int)
        return ((0, n),), (), 0.0, labels

    d = np.clip(1.0 - corr, 0.0, 2.0)
    np.fill_diagonal(d, 0.0)
    d = 0.5 * (d + d.T)
    condensed_d = squareform(d, checks=False)
    z = linkage(condensed_d, method="average")
    raw_labels = fcluster(z, t=n_blocks, criterion="maxclust") - 1

    unique_labels: List[int] = []
    for lbl in raw_labels:
        if lbl not in unique_labels:
            unique_labels.append(lbl)
    remap = {old: new for new, old in enumerate(unique_labels)}
    labels = np.array([remap[lbl] for lbl in raw_labels], dtype=int)

    bounds = []
    for k in range(len(unique_labels)):
        members = np.where(labels == k)[0]
        if len(members) > 0:
            bounds.append((int(np.min(members)), int(np.max(members) + 1)))

    modularity = _compute_contrast(corr, labels)
    return tuple(bounds), (), modularity, labels


def _check_layer4_and_spacing(
    contact_spacing: Optional[float], layer4_thickness_mm: Optional[float]
) -> float:
    """The contact-spacing and layer 4 checks xflip makes before its default block size; returns layer 4."""
    if contact_spacing is not None and not (
        np.isfinite(contact_spacing) and contact_spacing > 0
    ):
        raise ValueError(f"contact_spacing must be finite and positive, got {contact_spacing}")
    layer4 = LAYER4_THICKNESS_MM if layer4_thickness_mm is None else float(layer4_thickness_mm)
    if not (np.isfinite(layer4) and layer4 > 0):
        raise ValueError(f"layer4_thickness_mm must be finite and positive, got {layer4}")
    return layer4


def _check_run_parameters(
    min_block_size: int,
    n_blocks: Optional[int],
    n_surrogates: int,
    n_samples: Optional[int],
    alpha: float,
    min_contrast: float,
    min_boundary_drop: float,
) -> int:
    """The block-size, block-count, surrogate, sample and threshold checks; returns `n_surrogates` as an int."""
    if min_block_size < 1:
        raise ValueError(f"min_block_size must be >= 1, got {min_block_size}")
    if n_blocks is not None and n_blocks < 1:
        raise ValueError(f"n_blocks must be >= 1, got {n_blocks}")
    # NaN compared false against `< 0`, so it reached the surrogate loop. Non-finite is tested
    # first because int() of NaN or Inf raises a different error.
    if not np.isfinite(n_surrogates) or int(n_surrogates) != n_surrogates or n_surrogates < 0:
        raise ValueError(f"n_surrogates must be an integer >= 0, got {n_surrogates}")
    n_surrogates = int(n_surrogates)
    if n_samples is not None and n_samples < 2:
        raise ValueError(f"n_samples must be >= 2, got {n_samples}")
    # `is_sig = p <= alpha` is vacuously true for alpha >= 1, and the two thresholds were
    # equally unchecked: alpha=5.0 with min_boundary_drop=0.0 accepted a smooth spatial
    # gradient in 15 of 15 seeds. `zflip` already range-checks the identical parameter.
    if not (np.isfinite(alpha) and 0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie in (0, 1); got {alpha}.")
    if not (np.isfinite(min_contrast) and min_contrast >= 0.0):
        raise ValueError(f"min_contrast must be a finite value >= 0; got {min_contrast}.")
    if not (np.isfinite(min_boundary_drop) and min_boundary_drop >= 0.0):
        raise ValueError(
            f"min_boundary_drop must be a finite value >= 0; got {min_boundary_drop}."
        )
    return n_surrogates


def _is_correlation_matrix(
    arr: np.ndarray, is_corr_matrix: Optional[bool], n_samples: Optional[int]
) -> bool:
    """Whether `arr` is a precomputed correlation matrix, after the checks xflip makes on it."""
    # Determine whether input is a precomputed correlation matrix
    if is_corr_matrix is True:
        if arr.shape[0] != arr.shape[1]:
            raise ValueError(f"is_corr_matrix=True requires a square (n_channels, n_channels) matrix, got {arr.shape}")
        if not np.allclose(arr, arr.T, atol=_CORR_ATOL):
            raise ValueError("Precomputed correlation matrix must be symmetric.")
        if not np.allclose(np.diag(arr), 1.0, atol=_CORR_DIAG_ATOL):
            raise ValueError("Precomputed correlation matrix diagonal elements must be 1.0.")
        if np.any(arr < -1.0 - _CORR_ATOL) or np.any(arr > 1.0 + _CORR_ATOL):
            raise ValueError("Precomputed correlation matrix elements must be in [-1, 1].")
        is_corr = True
    elif is_corr_matrix is False:
        is_corr = False
    else:
        # Auto-detect
        if (
            arr.shape[0] == arr.shape[1]
            and np.allclose(arr, arr.T, atol=_CORR_ATOL)
            and np.allclose(np.diag(arr), 1.0, atol=_CORR_DIAG_ATOL)
            and np.all(arr >= -1.0 - _CORR_ATOL)
            and np.all(arr <= 1.0 + _CORR_ATOL)
        ):
            is_corr = True
        else:
            is_corr = False

    if not is_corr and n_samples is not None:
        raise ValueError(
            "n_samples is the sample count of a correlation matrix; raw time series carry their "
            "own sample count, so pass the data without n_samples."
        )
    return is_corr


def _raw_probe(
    arr: np.ndarray, channel_axis: int, window: Any
) -> Tuple[np.ndarray, Optional[Tuple[int, int]]]:
    """The raw time series as (channels, samples), cut to the window, and the window's rows."""
    if channel_axis == 1:
        raw_data = arr.T
    elif channel_axis == 0:
        raw_data = arr
    else:
        raise ValueError(f"channel_axis must be 0 or 1, got {channel_axis}")
    rows = None
    if window is not None:
        rows = _window_rows(window, raw_data.shape[0])
        raw_data = raw_data[rows[0]:rows[1] + 1]
    n_samples = raw_data.shape[1]
    if n_samples <= 1:
        raise ValueError(f"Raw time-series must have at least 2 samples, got {n_samples}")
    return raw_data, rows


def _matrix_probe(
    arr: np.ndarray, window: Any, min_block_size: int
) -> Tuple[np.ndarray, Optional[Tuple[int, int]]]:
    """The precomputed matrix, clipped to [-1, 1] and cut to the window's rows, and those rows."""
    corr = np.clip(arr.copy(), -1.0, 1.0)
    rows = None
    if window is not None:
        rows = _window_rows(window, corr.shape[0])
        corr = corr[rows[0]:rows[1] + 1, rows[0]:rows[1] + 1]
        _refuse_short_window(rows, min_block_size)
    return corr, rows


def _flat_channel_refusal(
    raw_data: np.ndarray,
    corr: np.ndarray,
    rows: Optional[Tuple[int, int]],
    contact_spacing: Optional[float],
    method: str,
) -> Optional[XFlipResult]:
    """The refusal when a channel has zero variance, or None when every channel varies."""
    flat = np.flatnonzero(np.ptp(raw_data, axis=1) == 0)
    if flat.size == 0:
        return None
    n_channels = raw_data.shape[0]
    # A zero-variance channel has no correlation with any other. Its entries were set to
    # 0, "uncorrelated", which the partition search reads as a block boundary.
    corr = corr.copy()
    corr[flat, :] = np.nan
    corr[:, flat] = np.nan
    return _in_probe_rows(XFlipResult(
        corr_matrix=corr,
        block_bounds=((0, n_channels),),
        boundaries=(),
        labels=np.zeros(n_channels, dtype=int),
        modularity=np.nan,
        p_values={"omnibus": np.nan},
        accepted=False,
        rejection_reason=(
            f"Zero-variance channel(s) {(flat + (0 if rows is None else rows[0])).tolist()} "
            "have undefined correlation; mask or remove them before partitioning."
        ),
        method=method,
        n_channels=n_channels,
        n_blocks=1,
        null_method=None,
    ), rows, contact_spacing)


def _resolve_surrogate_method(
    surrogate_method: str, raw_data: Optional[np.ndarray], n_samples: Optional[int]
) -> str:
    """The surrogate null xflip runs, and the warning when a matrix comes with no sample count."""
    if surrogate_method == "auto":
        if raw_data is not None or n_samples is not None:
            return "homogeneous"
        warnings.warn(
            "xflip was given a correlation matrix without n_samples, so its surrogates permute "
            "channels and the p tests independent channels, not a boundary beyond smooth spatial "
            "decay. Pass n_samples, the number of samples the matrix was estimated from, for the "
            "homogeneous null.",
            UserWarning,
            # This helper is one frame below xflip, so xflip's caller is three frames up.
            stacklevel=3,
        )
        return "permute_channels"
    if surrogate_method == "homogeneous":
        if raw_data is None and n_samples is None:
            raise ValueError(
                "surrogate_method='homogeneous' on a precomputed correlation matrix requires "
                "n_samples, the number of samples the matrix was estimated from."
            )
        return "homogeneous"
    if surrogate_method in ("autocorr_preserving", "phase_randomize"):
        if raw_data is None:
            raise ValueError(
                "surrogate_method='autocorr_preserving' requires raw time-series data to evaluate "
                "temporal autocorrelation; got a precomputed correlation matrix. "
                "Pass raw data or use surrogate_method='permute_channels'."
            )
        return "autocorr_preserving"
    if surrogate_method in ("permute_channels", "channel_permute"):
        return "permute_channels"
    raise ValueError(
        f"Unknown surrogate_method '{surrogate_method}'. "
        "Supported: 'auto', 'homogeneous', 'autocorr_preserving', 'permute_channels'."
    )


def _too_few_channels(
    corr: np.ndarray, n_channels: int, target_k: int, min_block_size: int, method: str
) -> XFlipResult:
    """The refusal when the probe has fewer channels than its blocks need."""
    return XFlipResult(
        corr_matrix=corr,
        block_bounds=((0, n_channels),),
        boundaries=(),
        labels=np.zeros(n_channels, dtype=int),
        modularity=0.0,
        p_values={"omnibus": np.nan},
        accepted=False,
        rejection_reason=(
            f"Total channels ({n_channels}) insufficient for {target_k} blocks "
            f"with min_block_size {min_block_size} (requires >= {target_k * min_block_size})."
        ),
        method=method,
        n_channels=n_channels,
        n_blocks=1,
        null_method=None,
    )


def _candidate_counts(
    n_blocks: Optional[int], target_k: int, n_channels: int, min_block_size: int
) -> Tuple[int, ...]:
    """The block counts xflip partitions with: the one requested, or 2 to 4 when `n_blocks` is None."""
    if n_blocks is not None:
        return (target_k,)
    return tuple(range(2, min(4, n_channels // min_block_size) + 1))


def _partition_of(
    matrix: np.ndarray, k: int, contiguous: bool, min_block_size: int
) -> Tuple[Tuple[Tuple[int, int], ...], Tuple[int, ...], float, np.ndarray]:
    """The partition of `matrix` into `k` blocks: contiguous by dynamic programming, or unrestricted."""
    if contiguous:
        return _optimal_contiguous_partition(matrix, k, min_block_size)
    return _unrestricted_partition(matrix, k)


def _partitions(
    corr: np.ndarray, candidates: Tuple[int, ...], contiguous: bool, min_block_size: int
) -> list:
    """The partition of `corr` at each candidate count, in candidate order."""
    return [_partition_of(corr, k, contiguous, min_block_size) for k in candidates]


def _local_labels(bounds, b, n_channels: int):
    """The two blocks either side of boundary `b`, as (start, end, labels)."""
    left_st = 0
    right_en = n_channels
    for bb_st, bb_en in bounds:
        if bb_en == b:
            left_st = bb_st
        elif bb_st == b:
            right_en = bb_en
            break
    lbl = np.zeros(right_en - left_st, dtype=int)
    lbl[b - left_st:] = 1
    return left_st, right_en, lbl


def _local_contrasts(corr: np.ndarray, observed: list, n_channels: int) -> list:
    """Per candidate count, the contrast of the two blocks either side of each boundary."""
    return [
        {b: _compute_contrast(corr[st:en, st:en], lbl)
         for b in bnd for st, en, lbl in [_local_labels(bb, b, n_channels)]}
        for bb, bnd, _, _ in observed
    ]


def _permuted_correlation(
    corr: np.ndarray, n_channels: int, contiguous: bool, gen: np.random.Generator
) -> np.ndarray:
    """A channel-permutation surrogate: rows and columns permuted, or the pairs permuted."""
    if contiguous:
        perm = gen.permutation(n_channels)
        return corr[perm, :][:, perm]
    triu_idx = np.triu_indices(n_channels, k=1)
    perm_vals = gen.permutation(corr[triu_idx])
    surr_corr = np.eye(n_channels, dtype=float)
    surr_corr[triu_idx] = perm_vals
    surr_corr[triu_idx[1], triu_idx[0]] = perm_vals
    return surr_corr


def _surrogate_raw(
    eff_surrogate_method: str,
    raw_data: np.ndarray,
    null_factor,
    gen: np.random.Generator,
    rfft_magnitudes: Optional[np.ndarray] = None,
) -> np.ndarray:
    """A surrogate raw series: the homogeneous null, else the autocorrelation-preserving one."""
    if eff_surrogate_method == "homogeneous":
        return _surrogate_homogeneous(raw_data, null_factor, gen)
    return _surrogate_phase_randomize(raw_data, gen, magnitudes=rfft_magnitudes)


def _null_tallies(observed: list, n_surrogates: int, n_candidates: int):
    """Empty tallies: each surrogate's contrast at each count, and each boundary's exceedances."""
    surr_q_all = np.empty((n_surrogates, n_candidates), dtype=float)
    boundary_exceed = [{b: 0 for b in part[1]} for part in observed]
    return surr_q_all, boundary_exceed


def _surrogate_p_values(
    observed: list, surr_q_all: np.ndarray, boundary_exceed: list, n_surrogates: int
) -> Tuple[int, Dict[str, float]]:
    """The count the surrogates choose, and its p-values: the omnibus, then one per boundary."""
    p_values: Dict[str, float] = {}
    obs_q_all = np.array([part[2] for part in observed], dtype=float)
    chosen, p_omnibus = _select_count_by_min_p(obs_q_all, surr_q_all)
    p_values["omnibus"] = p_omnibus
    for b in observed[chosen][1]:
        p_values[f"boundary_{b}"] = float(
            (1 + boundary_exceed[chosen][b]) / (1 + n_surrogates)
        )
    return chosen, p_values


def _tally_surrogate(
    surr_corr: np.ndarray,
    s_idx: int,
    candidates: Tuple[int, ...],
    observed: list,
    local_obs: list,
    surr_q_all: np.ndarray,
    boundary_exceed: list,
    contiguous: bool,
    min_block_size: int,
    n_channels: int,
) -> None:
    """Record one surrogate: its contrast at each candidate count, and its exceedance per boundary."""
    for i, k in enumerate(candidates):
        surr_q_all[s_idx, i] = _partition_of(surr_corr, k, contiguous, min_block_size)[2]
        bb = observed[i][0]
        for b in observed[i][1]:
            st, en, lbl = _local_labels(bb, b, n_channels)
            boundary_exceed[i][b] += _count_at_least_as_extreme(
                [_compute_contrast(surr_corr[st:en, st:en], lbl)], local_obs[i][b],
                "greater", atol=_TIE_RTOL,
            )


def _decide_acceptance(
    obs_q: float,
    target_k: int,
    p_values: Dict[str, float],
    surrogates_run: bool,
    alpha: float,
    min_contrast: float,
    min_boundary_drop: float,
    boundary_drops: Dict[int, float],
) -> Tuple[bool, Optional[str]]:
    """Whether the partition is accepted, and the reasons it is not when it is not."""
    # Acceptance determination
    # `n_surrogates=0` means the significance test was not performed, which is not the
    # same as passing it. Assuming True here accepted pure noise in 119 of 120 seeds
    # (contrast and boundary-drop gates opened), and the surrogate test would have rejected
    # 113 of those, with omnibus p running as high as 0.87 -- while `p_values['omnibus']`
    # was reported as NaN. `zflip` already documents the opposite contract: accepted only
    # if the surrogate test was performed AND significant. This now matches it.
    is_sig = bool(p_values["omnibus"] <= alpha) if surrogates_run else False
    has_contrast = (obs_q >= min_contrast)
    has_blocks = (target_k >= 2)
    # The gradient gate. It used to run only under `contiguous`, while `has_drop` was
    # initialised True, so the unrestricted path silently *skipped* it rather than failing
    # it -- the same "not tested is not passed" error the `n_surrogates=0` contract above
    # exists to prevent. A smooth spatial gradient was accepted in 15 of 15 seeds there
    # where the contiguous path accepted 0 of 15.
    #
    # The statistic is a *local* discontinuity, and locality is the point: a smooth
    # exponential decay separates perfectly well at the cluster level (within-minus-between
    # is 0.3285 on the gradient null), so only the drop across the cut distinguishes a real
    # boundary from a gradient. It is therefore applied exactly when a gradient could have
    # produced the partition -- that is, when the partition is contiguous. A genuinely
    # interleaved partition cannot come from a spatial gradient, so the gate does not apply
    # and `unrestricted_partition_is_interleaved` records that it did not.
    has_drop = True
    if min_boundary_drop > 0.0 and len(boundary_drops) > 0:
        for b, drop_val in boundary_drops.items():
            if drop_val < min_boundary_drop:
                has_drop = False
                break

    if is_sig and has_contrast and has_blocks and has_drop:
        return True, None
    reasons = []
    if not surrogates_run:
        reasons.append(
            "Surrogate significance test not performed (n_surrogates=0); acceptance "
            "requires the test to run"
        )
    elif not is_sig:
        reasons.append(f"Non-significant modularity vs surrogates (p = {p_values['omnibus']:.4f} > {alpha})")
    if not has_contrast:
        reasons.append(f"Modularity contrast ({obs_q:.4f}) below min_contrast ({min_contrast})")
    if not has_blocks:
        reasons.append(f"Fewer than 2 blocks detected (k = {target_k})")
    if not has_drop:
        reasons.append(f"Boundary drop below min_boundary_drop ({min_boundary_drop})")
    return False, "; ".join(reasons)


def xflip(
    data: np.ndarray,
    *,
    method: str = "pearson",
    contiguous: bool = True,
    n_blocks: Optional[int] = 2,
    min_block_size: Optional[int] = None,
    n_surrogates: int = 200,
    surrogate_method: str = "auto",
    alpha: float = 0.05,
    min_contrast: float = 0.05,
    min_boundary_drop: float = 0.05,
    channel_axis: int = 0,
    is_corr_matrix: Optional[bool] = None,
    n_samples: Optional[int] = None,
    rng: Optional[Union[np.random.Generator, int]] = None,
    rows: Optional[Union[VFlip2Result, Tuple[int, int]]] = Default(None),
    contact_spacing_um: Optional[float] = Default(None),
    layer4_thickness_mm: Optional[float] = None,
    window: Optional[Union[VFlip2Result, Tuple[int, int]]] = Default(None),
    contact_spacing: Optional[float] = Default(None),
) -> XFlipResult:
    """Cross-Channel Laminar Correlation Profile (xFLIP).

    Evaluates cross-channel correlation blocks along laminar electrode array shafts,
    partitions contacts into contiguous laminar compartments via exact 1D dynamic
    programming, and tests boundary significance against surrogates that keep each probe's
    smooth spatial decay (the default for raw time series), so only a boundary beyond that
    decay can be significant.

    Mathematical Estimator:
        1. Correlation Estimation:
           - Pearson: standard sample correlation across observations:
             :math:`r_{ij} = \\frac{\\sum_t (X_{it} - \\bar{X}_i)(X_{jt} - \\bar{X}_j)}{\\sigma_i \\sigma_j}`.
           - Spearman: rank-transformed sample correlation.
           - Partial: inverse covariance (precision) matrix normalization:
             :math:`r_{ij|\\text{rest}} = -\\frac{\\Theta_{ij}}{\\sqrt{\\Theta_{ii}\\Theta_{jj}}}`.
           - Precomputed: validates symmetry, unit diagonal, and bounds [-1, 1].
        2. Optimal Contiguous Partitioning:
           When `contiguous=True`, computes the globally optimal segmentation into `n_blocks`
           contiguous intervals :math:`[b_{k-1}, b_k)` via 1D dynamic programming maximizing
           :math:`\\sum_b S_b^2 / P_b`, with :math:`S_b = \\sum_{u \\le i < j < v} R_{ij}` and
           :math:`P_b` its pair count: the block-constant least-squares fit to the
           within-block correlations. No published method defines this objective; it is
           jnwb's own criterion, and no reference is cited for it. Before 0.2.7 the
           objective was :math:`\\sum_{u \\le i < j < v} (R_{ij} - \\bar{R})`, which moved
           the cut beside an uncorrelated background toward the middle of the probe.
        3. Statistical Null Testing:
           The default null for raw time series (`'homogeneous'`) keeps the probe's smooth
           spatial decay: independent Fourier phase-randomized channels, each standardized, are
           mixed by the Cholesky factor of the probe's lag-averaged (Toeplitz) correlation. A
           boundary must exceed that decay to be significant. A precomputed correlation matrix
           with `n_samples` draws its surrogates from a Wishart distribution with the same
           scale. The independent-channel null (`'autocorr_preserving'`, which keeps each
           channel's power spectrum and temporal autocorrelation) and channel identity
           permutation test independent channels, not a boundary beyond smooth spatial decay.
        4. Monte Carlo P-value Resolution:
           Evaluates partition contrast :math:`Q = \\bar{r}_{\\text{within}} - \\bar{r}_{\\text{between}}`:
           :math:`p = \\frac{1 + \\sum_{s=1}^S \\mathbb{I}(Q_s \\ge Q - \\epsilon)}{1 + S}`,
           with :math:`\\epsilon` 100 machine epsilons, so a surrogate that reproduces
           :math:`Q` with its correlations summed in another order counts.
           No p-value can resolve to 0.0 under finite surrogate sampling.
           Under `n_blocks=None`, the observation and the surrogates are S + 1 draws; each
           draw's p at each count is the fraction of draws whose contrast is at least its
           own, its statistic is the smallest of those p over the counts, and the omnibus p
           is the fraction of draws whose statistic is at most the observation's.

    Args:
        data: 2D array of raw time series `(n_channels, n_samples)` or precomputed
            correlation matrix `(n_channels, n_channels)`.
        method: Correlation method for raw time series: `'pearson'`, `'spearman'`,
            or `'partial'` (default: `'pearson'`).
        contiguous: If True, partitions into contiguous contact segments along the probe
            shaft (default: True). If False, performs unrestricted clustering.
        n_blocks: Number of blocks to partition into (default: 2), or None to choose among
            the counts 2..min(4, n_channels // min_block_size). Each count is partitioned as
            in step 2 and tested against the same surrogates; the count with the smallest p
            is reported, and the omnibus p repeats that choice on every surrogate (step 4),
            so it accounts for the choice. Among counts tied at the smallest p, the one whose
            observed contrast lies the most surrogate standard deviations above the surrogate
            mean wins, then the smallest count. When a count's partition beats every
            surrogate, every count sits at the floor and the standardised contrast decides;
            the omnibus p does not depend on the tie-break. The per-boundary p-values are the
            chosen count's own and are not adjusted for the choice. With `n_surrogates=0`
            there is no p to choose by, and count 2 is reported. Measured on 16 to 18 contacts
            at a within-block correlation of 0.8, the true count is recovered up to a shared
            background correlation of 0.3; at 0.5, three blocks of 6 were cut into four and
            rejected. Costs about one fixed-count call at each candidate count.
        min_block_size: Minimum channel count required per block. Default None: 2, or with
            `contact_spacing` the layer 4 thickness in contacts,
            ceil(`layer4_thickness_mm` / spacing in mm): the least row distance `vflip2` allows
            between a window's proximal and distal rows (6 at 100 um; its window then spans 7 rows).
        n_surrogates: Number of Monte Carlo surrogate iterations (default: 200). If 0,
            surrogate p-values are not computed (NaN) and the result is never accepted:
            not testing is not the same as passing, and `rejection_reason` says so.
        surrogate_method: `'auto'` (default), `'homogeneous'`, `'autocorr_preserving'`, or
            `'permute_channels'`. `'homogeneous'` is the null described in step 3: each surrogate
            keeps the probe's lag-averaged correlation, so a smooth spatial decay such as volume
            conduction is not significant. For a correlation matrix it needs `n_samples`. `'auto'`
            is `'homogeneous'` for raw time series, and for a matrix given `n_samples`; a matrix
            without `n_samples` gets `'permute_channels'` and a `UserWarning`. `'autocorr_preserving'`
            makes channels independent, so a volume-conducted probe with no boundary sits at the
            omnibus p floor; it tests independent channels, not a boundary beyond smooth spatial decay.
        alpha: Significance threshold for omnibus surrogate test (default: 0.05).
        min_contrast: Minimum modularity contrast required for acceptance (default: 0.05).
        min_boundary_drop: Minimum drop between within-block neighbor correlations and cross-boundary
            correlation required for boundary acceptance (default: 0.05). Guards against false
            partitioning of continuous smooth spatial gradients without sharp boundaries.
        channel_axis: Axis corresponding to channels in raw time-series input (default: 0).
        is_corr_matrix: Explicit boolean override specifying whether `data` is a precomputed
            correlation matrix. If None, auto-detected from shape, symmetry, and values.
        n_samples: Number of samples the correlation matrix was estimated from (default: None).
            It applies to a matrix input only, and refuses raw time series, which carry their own
            sample count. With it, `'auto'` and `'homogeneous'` draw the surrogate correlation
            matrices as described under `surrogate_method`; without it a matrix has no sample count
            and its surrogates permute channels. The Wishart draw treats the samples as
            independent, so for autocorrelated data such as LFP pass the effective number of
            independent samples (e.g. `n_samples=effective_sample_size(lfp)`): the raw count makes
            the null too narrow and the test too liberal.
        rng: An int seed, a NumPy Generator, or None for fresh OS entropy. A `Generator`
            gives up one draw, a child seed the surrogates run on. The seed used is
            returned as `surrogate_seed_entropy`.
        rows: Restricts the call to probe rows `first..last`, inclusive: the raw channels
            before their correlation is computed, or the rows and columns of a matrix. An
            accepted `VFlip2Result` gives its `proximal_channel..distal_channel`; a
            `(proximal, distal)` pair of probe rows is taken in either order, so an inverted
            probe's rows need no reordering. Boundaries are reported in probe rows. Default
            None: the whole probe. (`window` is a deprecated keyword-only alias.)
        contact_spacing_um: Inter-contact distance in um. When given, the result carries
            `boundaries_um`, each boundary row times the spacing, measured from probe row 0,
            and `min_block_size` defaults to the layer 4 thickness in contacts.
            (`contact_spacing` is a deprecated keyword-only alias.)
        layer4_thickness_mm: Layer 4 thickness in mm, default None: `LAYER4_THICKNESS_MM`, as
            `vflip2` uses. It sets the default `min_block_size` only, and only with
            `contact_spacing` and without an explicit `min_block_size`; otherwise it has no effect.
            When given it must be finite and positive.

    Returns:
        XFlipResult container with `block_bounds`, `boundaries`, `labels`, `modularity`,
        `p_values`, `accepted`, `rejection_reason`, `surrogate_seed_entropy`, `window`,
        `boundaries_um` and `null_method`.

    Raises:
        ValueError: If data is non-2D, non-finite, ill-conditioned/non-symmetric precomputed
            matrix, or contains invalid configuration parameters; if `window` is a rejected
            `VFlip2Result` or one with no window, names rows outside the probe, or holds fewer
            rows than `min_block_size`; if `contact_spacing`, or `layer4_thickness_mm` when given,
            is not finite and positive.
        TypeError: If `rng` is not an int, a Generator or None; a float or bool seed is
            refused rather than truncated. If `window` is neither a `VFlip2Result` nor a pair
            of ints.
        RuntimeError: If the homogeneous null's Toeplitz correlation matrix fails Cholesky
            factorization even with `1e-7` diagonal jitter.
    """
    rows_arg = resolve_unit_alias(
        rows, window, canonical_name="rows", alias_name="window", func_name="xflip",
    )
    contact_spacing_um = resolve_unit_alias(
        contact_spacing_um, contact_spacing,
        canonical_name="contact_spacing_um", alias_name="contact_spacing", func_name="xflip",
    )
    if method not in ("pearson", "spearman", "partial"):
        raise ValueError(
            f"Unknown correlation method '{method}'. Supported methods: 'pearson', 'spearman', 'partial'."
        )
    layer4 = _check_layer4_and_spacing(contact_spacing_um, layer4_thickness_mm)
    if min_block_size is None:
        # vflip2's arithmetic for its least proximal-to-distal distance, so the two agree to the last bit.
        # Kept in this body, not a helper: the unit-factor scan of the fact graph reads it here.
        min_block_size = (
            2 if contact_spacing_um is None
            else int(math.ceil(layer4 / (contact_spacing_um / 1000.0)))
        )
    n_surrogates = _check_run_parameters(
        min_block_size, n_blocks, n_surrogates, n_samples, alpha, min_contrast, min_boundary_drop
    )
    gen, seed_entropy = recorded_rng(rng, "xflip")

    arr = np.asarray(data)
    if arr.ndim != 2:
        raise ValueError(f"data must be a 2D array, got shape {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Input data contains non-finite values (NaN or Inf).")
    is_corr = _is_correlation_matrix(arr, is_corr_matrix, n_samples)

    rows = None
    if not is_corr:
        raw_data, rows = _raw_probe(arr, channel_axis, rows_arg)
        n_channels, n_samples = raw_data.shape
        _refuse_short_window(rows, min_block_size)
        # The partial-correlation warning of _compute_correlation_matrix (stacklevel=2) reports
        # this frame, xflip, not xflip's caller. That off-by-one predates the split and is kept:
        # the call stays here.
        with np.errstate(invalid="ignore", divide="ignore"):
            corr = _compute_correlation_matrix(raw_data, method, window=rows)
        resolved_method = method
        refusal = _flat_channel_refusal(raw_data, corr, rows, contact_spacing_um, method)
        if refusal is not None:
            return refusal
    else:
        raw_data = None
        corr, rows = _matrix_probe(arr, rows_arg, min_block_size)
        n_channels = corr.shape[0]
        resolved_method = "precomputed"

    # Resolve surrogate method
    eff_surrogate_method = _resolve_surrogate_method(surrogate_method, raw_data, n_samples)

    # Check structural feasibility
    target_k = 2 if n_blocks is None else n_blocks
    if n_channels < target_k * min_block_size:
        return _in_probe_rows(
            _too_few_channels(corr, n_channels, target_k, min_block_size, resolved_method),
            rows, contact_spacing_um,
        )

    # INTENTIONAL BREAK (0.2.7): under `n_blocks=None` the count is the candidate with the
    # smallest surrogate p, and the same choice is repeated on every surrogate, so the
    # reported p accounts for it. The count was the one with the highest contrast, and the p
    # ignored the choice: on an AR(1) null it fell at or below 0.05 about twice as often as
    # at a fixed count.
    # Counts and p can change on existing data.
    candidates = _candidate_counts(n_blocks, target_k, n_channels, min_block_size)
    observed = _partitions(corr, candidates, contiguous, min_block_size)
    local_obs = _local_contrasts(corr, observed, n_channels)

    # Monte Carlo surrogate null testing
    p_values: Dict[str, float] = {}
    chosen = 0

    if n_surrogates > 0:
        from scipy import fft as sp_fft

        surr_q_all, boundary_exceed = _null_tallies(observed, n_surrogates, len(candidates))
        null_factor = None
        rfft_magnitudes = None
        parseval_weights = None
        if eff_surrogate_method == "homogeneous":
            null_factor = _homogeneous_factor(corr if raw_data is None else np.corrcoef(raw_data))
        if eff_surrogate_method in ("homogeneous", "autocorr_preserving") and raw_data is not None:
            rfft_magnitudes = np.abs(sp_fft.rfft(raw_data, axis=1))
            if method == "pearson":
                parseval_weights = _prepare_parseval_magnitudes(rfft_magnitudes, n_samples)
        if (
            eff_surrogate_method in ("homogeneous", "autocorr_preserving")
            and method == "pearson"
            and raw_data is not None
            and parseval_weights is not None
        ):
            _run_parseval_surrogates(
                raw_data, null_factor, gen, rfft_magnitudes, parseval_weights,
                n_surrogates, candidates, observed, local_obs, surr_q_all,
                boundary_exceed, contiguous, min_block_size, n_channels,
            )
        else:
            for s_idx in range(n_surrogates):
                if eff_surrogate_method == "permute_channels":
                    surr_corr = _permuted_correlation(corr, n_channels, contiguous, gen)
                elif eff_surrogate_method == "homogeneous" and raw_data is None:
                    surr_corr = _surrogate_wishart(null_factor, n_samples, gen)
                elif eff_surrogate_method in ("homogeneous", "autocorr_preserving"):
                    surr_raw = _surrogate_raw(
                        eff_surrogate_method, raw_data, null_factor, gen,
                        rfft_magnitudes=rfft_magnitudes,
                    )
                    # Same frame as the observed call above, which carries the off-by-one note.
                    surr_corr = _compute_correlation_matrix(surr_raw, method, window=rows)
                else:
                    raise ValueError(f"No surrogate generator for surrogate_method '{eff_surrogate_method}'.")

                _tally_surrogate_fast(
                    surr_corr, s_idx, candidates, observed, local_obs, surr_q_all, boundary_exceed,
                    contiguous, min_block_size, n_channels,
                )
        chosen, p_values = _surrogate_p_values(observed, surr_q_all, boundary_exceed, n_surrogates)
    else:
        p_values["omnibus"] = np.nan

    # With no surrogates there is no p to choose by, and the smallest candidate is reported.
    target_k = candidates[chosen]
    b_bounds, boundaries, obs_q, labels = observed[chosen]

    # Evaluate boundary drops (local discontinuity across candidate cuts)
    # On the unrestricted path the partition carries no boundaries of its own, but a
    # partition that happens to be contiguous has the same cuts the DP would have produced.
    # Kept in this body: the complex-input ComplexWarning of the casts below reports this frame.
    drop_boundaries = boundaries
    if not contiguous and _partition_is_contiguous(labels):
        drop_boundaries = _label_change_boundaries(labels)

    boundary_drops: Dict[int, float] = {}
    if len(drop_boundaries) > 0:
        for b in drop_boundaries:
            within_neighbors = []
            if b >= 2:
                within_neighbors.append(float(corr[b - 2, b - 1]))
            if b < n_channels - 1:
                within_neighbors.append(float(corr[b, b + 1]))
            mean_near = float(np.mean(within_neighbors)) if len(within_neighbors) > 0 else 1.0
            cross_val = float(corr[b - 1, b])
            boundary_drops[b] = float(mean_near - cross_val)

    surrogates_run = n_surrogates > 0
    accepted, rejection_reason = _decide_acceptance(
        obs_q, target_k, p_values, surrogates_run, alpha, min_contrast, min_boundary_drop,
        boundary_drops,
    )

    return _in_probe_rows(XFlipResult(
        corr_matrix=corr,
        block_bounds=b_bounds,
        boundaries=boundaries,
        labels=labels,
        modularity=float(obs_q),
        p_values=p_values,
        accepted=accepted,
        rejection_reason=rejection_reason,
        method=resolved_method,
        n_channels=n_channels,
        n_blocks=target_k if accepted else 1,
        boundary_drops=boundary_drops,
        surrogate_seed_entropy=seed_entropy if surrogates_run else None,
        null_method=eff_surrogate_method if surrogates_run else None,
    ), rows, contact_spacing_um)


# Tolerances the functions above read at call time. They sit at the end of the module so that
# line references into it stay valid.

#: Floor on the precision-matrix diagonal before partial correlations divide by its square
#: root; a numerical guard, no external source.
_PRECISION_DIAG_FLOOR = 1e-12
#: Absolute tolerance on a precomputed correlation matrix's symmetry and its [-1, 1] range;
#: a numerical guard, no external source.
_CORR_ATOL = 1e-4
#: Absolute tolerance on a precomputed correlation matrix's unit diagonal; a numerical guard,
#: no external source.
_CORR_DIAG_ATOL = 1e-3
#: Condition number above which the covariance counts as singular and partial correlations use
#: its pseudo-inverse; a numerical guard, no external source.
_COV_COND_MAX = 1e12
#: Diagonal jitters tried, smallest first, to factor the homogeneous null's correlation, as
#: :func:`_homogeneous_factor` states; a numerical guard, no external source.
_CHOLESKY_JITTERS = (1e-10, 1e-9, 1e-8, 1e-7)


def _prepare_parseval_magnitudes(
    rfft_magnitudes: np.ndarray,
    n_samples: int,
) -> Optional[np.ndarray]:
    """Precompute unit-norm spectral weights for Parseval-exact surrogate correlations."""
    w = np.full(rfft_magnitudes.shape[1], np.sqrt(2.0), dtype=float)
    w[0] = 0.0
    if n_samples % 2 == 0:
        w[-1] = 1.0
    weighted = rfft_magnitudes * w[None, :]
    norms = np.linalg.norm(weighted, axis=1, keepdims=True)
    if not np.all(norms > 0):
        return None
    return weighted / norms


def _parseval_corr_from_phases(
    rand_phases: np.ndarray,
    parseval_weights: np.ndarray,
    factor: Optional[np.ndarray],
) -> np.ndarray:
    """Compute one Parseval-exact surrogate correlation matrix from drawn phases."""
    pw = parseval_weights[:, 1:]
    ph = rand_phases[:, 1:]
    re = pw * np.cos(ph)
    im = pw * np.sin(ph)
    G = re @ re.T + im @ im.T
    if factor is None:
        np.fill_diagonal(G, 1.0)
        return G
    C = factor @ G @ factor.T
    s = np.sqrt(np.diag(C))
    return C / np.outer(s, s)


def _run_parseval_surrogates(
    raw_data: np.ndarray,
    factor: Optional[np.ndarray],
    rng: np.random.Generator,
    magnitudes: np.ndarray,
    parseval_weights: np.ndarray,
    n_surrogates: int,
    candidates: Tuple[int, ...],
    observed: list,
    local_obs: list,
    surr_q_all: np.ndarray,
    boundary_exceed: list,
    contiguous: bool,
    min_block_size: int,
    n_channels: int,
) -> None:
    """Run Parseval surrogate correlations in batches using a thread pool when large."""
    import multiprocessing
    import os
    from concurrent.futures import ThreadPoolExecutor

    n_samples = raw_data.shape[1]
    n_freqs = magnitudes.shape[1]
    n_workers = min(4, os.cpu_count() or 1)
    use_threads = (
        n_workers > 1
        and multiprocessing.current_process().name == "MainProcess"
        and n_surrogates >= 32
        and n_channels * n_samples >= 32768
    )

    def _run_one(ph: np.ndarray) -> np.ndarray:
        corr_s = _parseval_corr_from_phases(ph, parseval_weights, factor)
        qs = (
            _optimal_contiguous_partitions_all(corr_s, candidates, min_block_size)
            if contiguous and len(candidates) > 1
            else None
        )
        return corr_s, qs

    batch_size = 16
    pool = ThreadPoolExecutor(max_workers=n_workers) if use_threads else None
    try:
        for start in range(0, n_surrogates, batch_size):
            end = min(start + batch_size, n_surrogates)
            phases_batch = [
                rng.uniform(0.0, 2.0 * np.pi, size=(n_channels, n_freqs))
                for _ in range(start, end)
            ]
            for ph in phases_batch:
                ph[:, 0] = 0.0
                if n_samples % 2 == 0:
                    ph[:, -1] = 0.0
            results_batch = list(pool.map(_run_one, phases_batch)) if pool is not None else [_run_one(ph) for ph in phases_batch]
            for offset, (surr_corr, qs) in enumerate(results_batch):
                s_idx = start + offset
                if qs is not None:
                    for i, q_val in enumerate(qs):
                        surr_q_all[s_idx, i] = q_val
                        bb = observed[i][0]
                        for b in observed[i][1]:
                            st, en, lbl = _local_labels(bb, b, n_channels)
                            boundary_exceed[i][b] += _count_at_least_as_extreme(
                                [_compute_contrast(surr_corr[st:en, st:en], lbl)], local_obs[i][b],
                                "greater", atol=_TIE_RTOL,
                            )
                else:
                    _tally_surrogate(
                        surr_corr, s_idx, candidates, observed, local_obs, surr_q_all, boundary_exceed,
                        contiguous, min_block_size, n_channels,
                    )
    finally:
        if pool is not None:
            pool.shutdown(wait=True)


def _optimal_contiguous_partitions_all(
    corr: np.ndarray,
    candidates: Tuple[int, ...],
    min_block_size: int,
) -> List[float]:
    """Single-pass DP returning the optimal contiguous contrast for each ``k`` in ``candidates``."""
    n = corr.shape[0]
    max_k = max(candidates)
    prefix = np.zeros((n + 1, n + 1), dtype=float)
    prefix[1:, 1:] = np.cumsum(np.cumsum(corr, axis=0), axis=1)
    diag_cum = np.concatenate(([0.0], np.cumsum(np.diag(corr))))

    u_idx = np.arange(n + 1)[:, None]
    j_idx = np.arange(n + 1)[None, :]
    sz = j_idx - u_idx
    total_sub = prefix[j_idx, j_idx] - prefix[u_idx, j_idx] - prefix[j_idx, u_idx] + prefix[u_idx, u_idx]
    diag_sub = diag_cum[j_idx] - diag_cum[u_idx]
    s_uv = 0.5 * (total_sub - diag_sub)
    p_uv = 0.5 * sz * (sz - 1)
    W = np.where(sz >= min_block_size, np.divide(s_uv * s_uv, p_uv, out=np.zeros_like(s_uv), where=p_uv > 0), -np.inf)

    dp = np.full((max_k + 1, n + 1), -np.inf)
    parent = np.full((max_k + 1, n + 1), -1, dtype=int)
    dp[0, 0] = 0.0
    if min_block_size <= n:
        dp[1, min_block_size:] = W[0, min_block_size:]
        parent[1, min_block_size:] = 0

    for k in range(2, max_k + 1):
        j_min = k * min_block_size
        if j_min > n:
            continue
        u_min = (k - 1) * min_block_size
        u_max = n - min_block_size + 1
        vals = dp[k - 1, u_min:u_max, None] + W[u_min:u_max, j_min:]
        best = np.argmax(vals, axis=0)
        best_val = vals[best, np.arange(n - j_min + 1)]
        found = best_val > -np.inf
        dp[k, j_min:] = np.where(found, best_val, -np.inf)
        parent[k, j_min:] = np.where(found, u_min + best, -1)

    out: List[float] = []
    for k in candidates:
        if k <= 1 or dp[k, n] == -np.inf:
            out.append(0.0)
            continue
        cuts = []
        curr_j = n
        for step_k in range(k, 1, -1):
            u_idx = int(parent[step_k, curr_j])
            cuts.append(u_idx)
            curr_j = u_idx
        cuts.reverse()
        labels = np.zeros(n, dtype=int)
        all_cuts = [0] + cuts + [n]
        for b_idx in range(len(all_cuts) - 1):
            labels[all_cuts[b_idx]:all_cuts[b_idx + 1]] = b_idx
        out.append(_compute_contrast(corr, labels))
    return out


def _tally_surrogate_fast(
    surr_corr: np.ndarray,
    s_idx: int,
    candidates: Tuple[int, ...],
    observed: list,
    local_obs: list,
    surr_q_all: np.ndarray,
    boundary_exceed: list,
    contiguous: bool,
    min_block_size: int,
    n_channels: int,
) -> None:
    """Record one surrogate using single-pass multi-``k`` DP when contiguous."""
    if contiguous and len(candidates) > 1:
        qs = _optimal_contiguous_partitions_all(surr_corr, candidates, min_block_size)
        for i, q_val in enumerate(qs):
            surr_q_all[s_idx, i] = q_val
            bb = observed[i][0]
            for b in observed[i][1]:
                st, en, lbl = _local_labels(bb, b, n_channels)
                boundary_exceed[i][b] += _count_at_least_as_extreme(
                    [_compute_contrast(surr_corr[st:en, st:en], lbl)], local_obs[i][b],
                    "greater", atol=_TIE_RTOL,
                )
        return
    _tally_surrogate(
        surr_corr, s_idx, candidates, observed, local_obs, surr_q_all, boundary_exceed,
        contiguous, min_block_size, n_channels,
    )
