"""Population trajectory analysis using GPU-accelerated SVD (PCA).

Provides dimensionality reduction (PCA) via Singular Value Decomposition (SVD)
to track and visualize population trajectories over time.
Supports PyTorch for GPU acceleration if available.
"""

import logging
from typing import Any, Dict, List, Literal, Optional, Tuple, Union
import numpy as np
import pandas as pd

from ._backend import CPU, CUDA, resolve_device, warn_device_fallback
from ._bins import (bin_edges, check_bin_label, onset_locked_counts, onset_locked_counts_right,
                    refuse_nonfinite_times, whole_bin_count)
from ._spread import zscore
from ._units import Default, resolve_unit_alias
# SVD helpers (pin_component_signs, _svd_numpy) folded below from jnwb.gpu_pca.

log = logging.getLogger(__name__)



def build_time_resolved_matrix(
    session,
    area: str,
    epochs_df: pd.DataFrame,
    time_window_ms: Tuple[float, float],
    bin_ms: float = Default(20.0),
    quality: Optional[str] = None,
    *,
    bin_size_ms: Any = Default(20.0),
    label: Literal["center", "right"] = "center"
) -> Tuple[np.ndarray, List[int], np.ndarray]:
    """
    Build a trial-by-trial time-resolved population spike count matrix.

    Args:
        session: Generic session container or interface providing get_units() and get_spike_times()
        area: Brain area to select units from
        epochs_df: DataFrame of trials/epochs (must have 'start_time')
        time_window_ms: (start_ms, end_ms) relative to epoch onset. Its span must be a whole
            number of ``bin_ms`` bins. Every bin is right-open, as in
            :func:`jnwb.bin_spikes`, so a spike on ``end_ms`` is outside the window.
        bin_ms: Width of time bins in ms
        quality: Filter units by quality tier ('stable_plus', 'stable', etc.)
        bin_size_ms: Deprecated keyword-only alias for ``bin_ms``.
        label: ``"center"`` labels each bin at its midpoint. ``"right"`` counts a spike in
            (t - bin, t] and labels that bin at t.

    Returns:
        X: Feature matrix of shape (n_trials, n_units, n_bins)
        unit_ids: List of unit identities (raw units_df row-index positions, matching
            the session's get_spike_times primary lookup convention) represented in the rows/columns of X
        bin_centers: Bin labels relative to trial onset in ms: the centres, or the right
            edges when the caller passed ``label="right"``. The return does not name the label.

    Raises:
        ValueError: If the span of ``time_window_ms`` is not a whole multiple of
            ``bin_ms``; the message names the nearest valid windows. Also if a
            ``start_time`` is not finite; the message names its index.
    """
    check_bin_label(label, "build_time_resolved_matrix")
    bin_ms = resolve_unit_alias(
        bin_ms, bin_size_ms, canonical_name="bin_ms", alias_name="bin_size_ms",
        func_name="build_time_resolved_matrix",
    )
    n_bins = whole_bin_count(time_window_ms, bin_ms, "build_time_resolved_matrix",
                             "time_window_ms", width_param="bin_ms")
    start_sec = time_window_ms[0] / 1000.0
    end_sec = time_window_ms[1] / 1000.0
    bin_sec = bin_ms / 1000.0
    edges = bin_edges(start_sec, bin_sec, n_bins)
    bin_centers = (edges[1:] if label == "right" else edges[:-1] + bin_sec / 2.0) * 1000.0

    # Checked before the empty-population return: a NaN start is refused for every call.
    refuse_nonfinite_times(epochs_df['start_time'].values, "build_time_resolved_matrix", "start_time")
    units_df = session.get_units(quality=quality, area=area)
    if len(units_df) == 0:
        log.warning(f"No units found in area {area}")
        return np.zeros((len(epochs_df), 0, n_bins)), [], bin_centers

    # Unit identity is the raw units_df row position (units_df.index), not the 'unit_id' column:
    # kilosort cluster ids can have gaps relative to row order, while get_spike_times indexes by
    # row position. Passing the 'unit_id' column misattributes spike trains when ids are non-contiguous.
    unit_ids = units_df.index.tolist()
    n_trials = len(epochs_df)
    n_units = len(unit_ids)



    X = np.zeros((n_trials, n_units, n_bins))
    onsets = epochs_df['start_time'].values

    for j, unit_id in enumerate(unit_ids):
        spike_times = session.get_spike_times(unit_id)
        if len(spike_times) == 0:
            continue
        # The same right-open bins as `bin_spikes`: a spike on the window end is outside.
        # "right" selects (start, end] for bins (t - w, t].
        st = np.asarray(spike_times, dtype=float)
        if label == "right":
            X[:, j, :] = onset_locked_counts_right(st, onsets, start_sec, end_sec, edges, 1.0)
        else:
            X[:, j, :] = onset_locked_counts(st, onsets, start_sec, end_sec, edges, 1.0,
                                             right_closed=False)

    return X, unit_ids, bin_centers


def compute_population_trajectory(
    session,
    area: str,
    epochs_df: pd.DataFrame,
    time_window_ms: Tuple[float, float],
    bin_ms: float = Default(20.0),
    n_components: int = 3,
    quality: Optional[str] = None,
    device: str = 'cpu',
    *,
    bin_size_ms: Any = Default(20.0),
    label: Literal["center", "right"] = "center"
) -> Dict[str, Union[np.ndarray, List[int], float, str]]:
    """
    Compute population trajectory using standardized correlation PCA (SVD).
    Supports GPU SVD acceleration via PyTorch if device='cuda' and CUDA is available.

    .. note::
        This function computes standardized PCA (correlation PCA): features across units
        are centered and z-scored to unit variance before SVD. Units contribute equally
        to total variance regardless of baseline firing rate; a unit whose rate never
        changes contributes nothing. This contrasts with
        :meth:`jnwb.analyzers.PopulationAnalyzer.population_trajectory` which computes
        unstandardized covariance PCA (centering only). Both name the variances as
        scikit-learn's ``PCA`` does.

    Args:
        session: session object exposing ``get_units`` and ``get_spike_times``
        area: Brain area to decode from
        epochs_df: DataFrame of trials/epochs (must have 'start_time')
        time_window_ms: Time window in ms relative to onset.
        bin_ms: Width of time bins in ms
        n_components: Number of PCA components to keep
        quality: Filter units by quality tier
        device: 'cpu' or 'cuda' (GPU acceleration)
        bin_size_ms: Deprecated keyword-only alias for ``bin_ms``.
        label: ``"center"`` or ``"right"``, as in :func:`build_time_resolved_matrix`.

    Returns:
        Dict with:
        - trajectory: (n_trials, n_components, n_bins) projected coordinates
        - explained_variance_ratio: (n_components,) each component's share of the total
          variance, as in scikit-learn's PCA
        - explained_variance_per_component: (n_components,) variance of the z-scored data
          along each component, ``S**2 / (n_samples - 1)`` with
          ``n_samples = n_trials * n_bins``; scikit-learn's ``explained_variance_``
        - explained_variance: the same values as ``explained_variance_per_component``,
          scikit-learn's name for them; it was once the kept components' summed
          fraction, which is ``np.nansum(explained_variance_ratio)``
        - unit_ids: unit IDs in analysis
        - bin_centers: center times of bins, or right edges under ``label="right"``
        - label: the bin convention used, ``"center"`` or ``"right"``
        - device_used: 'cpu' or 'cuda', the device that performed the SVD; 'cpu' when there
          is no population and nothing was decomposed

        The variance arrays and the trajectory are NaN for a component that could not be
        estimated (fewer units or samples than ``n_components``), and wholly NaN when the
        z-scored data have exactly zero total variance or there is no population. Z-scoring
        takes a constant unit to exactly zero, so a population of constant units has none.

        Components whose singular values differ by less than the working precision are not
        determined by the data: any rotation within their plane fits it equally well, so
        CPU and CUDA can return different components there, and agreement between devices
        is undefined. Above that gap the rounding error of a component grows as the
        precision divided by the gap: in float32 (``PopulationAnalyzer.population_trajectory``
        keeps it), a relative gap of 1.5e-5 moved a loading by up to 0.009 (median 0.003)
        between CPU and CUDA over ten random 500 x 20 matrices, and a gap of 1e-3 by up to 1e-4.
        The decomposition here is in float64.

    Raises:
        ValueError: If ``label`` is invalid, ``time_window_ms`` is not a whole multiple of
            ``bin_ms``, ``bin_ms`` and ``bin_size_ms`` disagree, a ``start_time`` in
            ``epochs_df`` is non-finite, or ``device`` is unrecognised.

    References:
        Cunningham, J. P., & Yu, B. M. (2014). Dimensionality reduction for
        large-scale neural recordings. Nat. Neurosci. doi:10.1038/nn.3776 -- PCA
        as a population-trajectory method. This is standardized correlation PCA
        (units z-scored before SVD, so each contributes equally regardless of
        rate), not covariance PCA; the review surveys the method rather than
        specifying this pipeline.
    """
    check_bin_label(label, "compute_population_trajectory")
    bin_ms = resolve_unit_alias(
        bin_ms, bin_size_ms, canonical_name="bin_ms", alias_name="bin_size_ms",
        func_name="compute_population_trajectory",
    )
    X, unit_ids, bin_centers = build_time_resolved_matrix(
        session, area, epochs_df, time_window_ms, bin_ms=bin_ms, quality=quality, label=label
    )

    n_trials, n_units, n_bins = X.shape
    if n_units == 0 or n_trials == 0:
        # An explicitly requested population with no observations has no trajectory, and
        # zeros are a point in state space like any other: a caller plotting the result
        # saw a population sitting at the origin, and `explained_variance == 0.0` reads as
        # "PCA ran and explained nothing" rather than "PCA did not run". `TFRAnalyzer`
        # already answers NaN for the same condition. Zero stays valid only where zero was
        # estimated from observations.
        return {
            'trajectory': np.full((n_trials, n_components, n_bins), np.nan),
            'explained_variance': np.full(n_components, np.nan),
            'explained_variance_ratio': np.full(n_components, np.nan),
            'explained_variance_per_component': np.full(n_components, np.nan),
            'unit_ids': [],
            'bin_centers': bin_centers,
            'label': label,
            'device_used': CPU,
        }

    # Reshape X to (n_trials * n_bins, n_units) to perform PCA over the unit dimension
    X_flat = X.transpose(0, 2, 1).reshape(n_trials * n_bins, n_units)
    
    # Scale and center features; a constant unit is exactly 0 and takes no component.
    X_scaled = zscore(X_flat, axis=0)

    actual_components = min(n_components, X_flat.shape[0], n_units)

    resolved = resolve_device(device, context="compute_population_trajectory", prefer="torch", stacklevel=3)

    # Run SVD
    if resolved == CUDA:
        try:
            proj_np, V_np, S_np = _svd_torch_gpu(X_scaled, n_components=actual_components)
        except Exception as e:
            warn_device_fallback("compute_population_trajectory", e, stacklevel=3)
            log.warning(f"PyTorch SVD failed: {e}. Falling back to NumPy SVD.")
            resolved = CPU
            proj_np, V_np, S_np = _svd_numpy(X_scaled, actual_components)
    else:
        proj_np, V_np, S_np = _svd_numpy(X_scaled, actual_components)

    # Intentional change of a returned value: with exactly zero total variance the
    # trajectory is NaN, like the variances and as in PopulationAnalyzer.population_trajectory;
    # it was zero.
    proj_np, _, explained_variance, explained_variance_ratio, _ = (
        _kept_components(S_np, V_np, proj_np, X_flat.shape[0], n_components,
                         nan_projection_without_variance=True))

    # Reshape projected trajectories back to (n_trials, n_components, n_bins)
    trajectory = proj_np.reshape(n_trials, n_bins, n_components).transpose(0, 2, 1)

    return {
        'trajectory': trajectory,
        'explained_variance': explained_variance.copy(),
        'explained_variance_ratio': explained_variance_ratio,
        'explained_variance_per_component': explained_variance,
        'unit_ids': unit_ids,
        'bin_centers': bin_centers,
        'label': label,
        'device_used': resolved,
    }


def _kept_components(
    S: np.ndarray, Vt: np.ndarray, projection: np.ndarray, n_samples: int, n_components: int,
    nan_projection_without_variance: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """Pin signs, name the variances and pad to ``n_components``, from one SVD.

    Args:
        S: every singular value of the centred (or standardised) data.
        Vt: the kept right singular vectors, ``(n_kept, n_features)``.
        projection: the data projected on them, ``(n_samples, n_kept)``.
        n_samples: rows of the decomposed data.
        n_components: components requested; ``n_kept`` may be fewer.
        nan_projection_without_variance: with exactly zero total variance, make
            ``projection`` NaN too. Both public callers set it; without it the projection,
            computed from the data, is left as it is.

    Returns:
        ``(projection, Vt, explained_variance, explained_variance_ratio, explained_total)``.
        The variances are per component, as scikit-learn's PCA names them, and
        ``explained_total`` is the kept components' share together. With no total variance
        there is no ratio, no variance and no component, so all three and ``Vt`` are NaN.
        A requested component
        beyond ``n_kept`` does not exist -- too few features or samples -- so its column of
        ``projection``, its row of ``Vt`` and its variances are NaN; zero would read as a
        component measured to be zero.
    """
    # CPU and CUDA SVDs agree to 1e-13 in float64 except in the sign each picks per
    # component. See :func:`jnwb.trajectory.pin_component_signs`.
    Vt, projection = pin_component_signs(Vt, projection)
    n_kept = Vt.shape[0]
    dtype = np.asarray(S).dtype
    power = S[:n_kept] ** 2
    total_var = np.sum(S ** 2)
    if total_var > 0.0:
        explained_variance = power / (n_samples - 1)
        explained_variance_ratio = power / total_var
        explained_total = float(np.sum(power) / total_var)
    else:
        explained_variance = np.full(n_kept, np.nan, dtype=dtype)
        explained_variance_ratio = np.full(n_kept, np.nan, dtype=dtype)
        explained_total = float('nan')
        # Intentional change of a returned value: the SVD of all-zero data returns the
        # identity as Vt, which no computation on the data produced; it is NaN like the
        # variances.
        Vt = np.full_like(Vt, np.nan)
        if nan_projection_without_variance:
            # Intentional change of a returned value: a projection on
            # components that do not exist is NaN, like the components; it was zero.
            projection = np.full_like(projection, np.nan)

    missing = n_components - n_kept
    if missing > 0:
        projection = np.pad(projection, ((0, 0), (0, missing)), constant_values=np.nan)
        Vt = np.pad(Vt, ((0, missing), (0, 0)), constant_values=np.nan)
        explained_variance = np.pad(explained_variance, (0, missing), constant_values=np.nan)
        explained_variance_ratio = np.pad(explained_variance_ratio, (0, missing),
                                          constant_values=np.nan)
    return projection, Vt, explained_variance, explained_variance_ratio, explained_total


def pin_component_signs(
    components: np.ndarray, projections: np.ndarray
) -> Tuple[np.ndarray, np.ndarray]:
    """Force each component's largest-magnitude loading positive.

    An SVD determines each component only up to a sign: ``V`` and ``-V`` describe the
    same subspace and explain the same variance, and LAPACK and cuSOLVER routinely
    choose differently for the same matrix, component by component.

    Args:
        components: ``(n_components, n_features)`` right singular vectors.
        projections: ``(n_samples, n_components)`` coordinates in that basis.

    Returns:
        The same pair, with the sign of each component and its column of the
        projections flipped together, so their product is unchanged.
    """
    if components.size == 0:
        return components, projections
    magnitude = np.abs(components)
    dtype = components.dtype if np.issubdtype(components.dtype, np.floating) else np.float64
    tol = np.sqrt(np.finfo(dtype).eps)
    tied = magnitude >= magnitude.max(axis=1, keepdims=True) * (1.0 - tol)
    pivot = np.argmax(tied, axis=1)
    signs = np.sign(components[np.arange(components.shape[0]), pivot])
    signs[signs == 0.0] = 1.0
    return components * signs[:, None], projections * signs[None, :]


def _svd_torch_gpu(
    matrix: np.ndarray, n_components: Optional[int] = None
) -> Tuple[Any, ...]:
    """Run SVD on CUDA via PyTorch, returning (proj, V_top, S) or (S, Vt)."""
    import torch

    X_tensor = torch.as_tensor(matrix, device="cuda")
    if not X_tensor.is_floating_point():
        X_tensor = X_tensor.to(torch.float64)
    _, S, V = torch.linalg.svd(X_tensor, full_matrices=False)
    if n_components is None:
        return S.cpu().numpy(), V.cpu().numpy()
    V_top = V[:n_components, :]
    proj = X_tensor @ V_top.t()
    return proj.cpu().numpy(), V_top.cpu().numpy(), S.cpu().numpy()


def _svd_numpy(matrix: np.ndarray, n_components: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The NumPy SVD fallback of ``compute_population_trajectory``."""
    _, S, Vt = np.linalg.svd(matrix, full_matrices=False)
    V_top = Vt[:n_components, :]
    return matrix @ V_top.T, V_top, S


# ---------------------------------------------------------------------------
# jPCA rotational dynamics with covariance-matched surrogate testing
# ---------------------------------------------------------------------------

from dataclasses import dataclass, field  # noqa: E402
from ._dictlike import DictAccessMixin  # noqa: E402
from ._dmd import _compute_dmd  # noqa: E402
from ._gpfa import _compute_gpfa  # noqa: E402
from ._intrinsic_dim import _compute_intrinsic_dimensionality  # noqa: E402
from ._rng import DEFAULT_SEED, RNGLike, recorded_rng  # noqa: E402
from ._spread import r_squared  # noqa: E402
from ._units import _OMITTED, _check_signal_class  # noqa: E402
from .permutation import (  # noqa: E402
    _count_at_least_as_extreme,
    _p_from_count,
)

_JPCA_SURROGATE_METHODS = ("tme",)


@dataclass
class JPCAResult(DictAccessMixin):
    """Result of :func:`jpca`.

    Attributes:
        projections: Trajectories projected into ordered counter-clockwise jPC
            planes, shape ``(n_conditions, n_times, n_components)``.
        jpca_basis: Orthonormal transformation from top-``n_components`` PCA
            space to jPC planes, shape ``(n_components, n_components)``.
        pca_components: Top PCA loading vectors in neuron space, shape
            ``(n_components, n_neurons)``.
        pca_explained_variance_ratio: Fraction of total variance captured by
            each kept PC.
        m_skew: Optimal skew-symmetric dynamics matrix in PCA coordinates
            (``m_skew.T == -m_skew``), shape ``(n_components, n_components)``.
        m_unconstrained: Unconstrained least-squares linear dynamics matrix in
            PCA coordinates, shape ``(n_components, n_components)``.
        oscillation_freqs_hz: Positive oscillation frequencies (Hz) of the
            ``n_components // 2`` conjugate jPC planes in descending order.
        r2_skew: Fraction of state-derivative variance explained by
            ``m_skew``.
        r2_unconstrained: Fraction of state-derivative variance explained by
            ``m_unconstrained``.
        rotational_ratio: ``r2_skew / r2_unconstrained`` when
            ``r2_unconstrained > 0``, else ``nan``.
        p_value: Exact Monte Carlo p-value comparing ``r2_skew`` against
            covariance-matched surrogates when ``n_surrogates > 0``, else
            ``None``.
        surrogate_r2_skew_mean: Mean surrogate ``r2_skew`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_r2_skew_std: Standard deviation of surrogate ``r2_skew`` when
            ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing surrogates via ``rng=``.
        n_conditions: Number of conditions in the input tensor.
        n_times: Number of time bins per condition.
        n_neurons: Number of neural features.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Preprocessing and discretization details.
    """

    projections: np.ndarray
    jpca_basis: np.ndarray
    pca_components: np.ndarray
    pca_explained_variance_ratio: np.ndarray
    m_skew: np.ndarray
    m_unconstrained: np.ndarray
    oscillation_freqs_hz: np.ndarray
    r2_skew: float
    r2_unconstrained: float
    rotational_ratio: float
    p_value: Optional[float]
    surrogate_r2_skew_mean: Optional[float]
    surrogate_r2_skew_std: Optional[float]
    seed_entropy: int
    n_conditions: int
    n_times: int
    n_neurons: int
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "projections": self.projections.tolist(),
            "jpca_basis": self.jpca_basis.tolist(),
            "pca_components": self.pca_components.tolist(),
            "pca_explained_variance_ratio": self.pca_explained_variance_ratio.tolist(),
            "m_skew": self.m_skew.tolist(),
            "m_unconstrained": self.m_unconstrained.tolist(),
            "oscillation_freqs_hz": self.oscillation_freqs_hz.tolist(),
            "r2_skew": float(self.r2_skew),
            "r2_unconstrained": float(self.r2_unconstrained),
            "rotational_ratio": float(self.rotational_ratio),
            "p_value": None if self.p_value is None else float(self.p_value),
            "surrogate_r2_skew_mean": (
                None if self.surrogate_r2_skew_mean is None else float(self.surrogate_r2_skew_mean)
            ),
            "surrogate_r2_skew_std": (
                None if self.surrogate_r2_skew_std is None else float(self.surrogate_r2_skew_std)
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_conditions": int(self.n_conditions),
            "n_times": int(self.n_times),
            "n_neurons": int(self.n_neurons),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _preprocess_jpca_tensor(Z: np.ndarray, subtract_cross_condition_mean: bool) -> np.ndarray:
    """Apply identical mean-centering to both data and surrogate covariance estimation."""
    C = Z.shape[0]
    if subtract_cross_condition_mean and C >= 2:
        Zc = Z - Z.mean(axis=0, keepdims=True)
    else:
        Zc = Z.copy()
    return Zc - Zc.mean(axis=(0, 1), keepdims=True)


def _solve_skew_least_squares(X_state: np.ndarray, dX: np.ndarray) -> np.ndarray:
    """Exact global minimizer of ||dX - X_state @ M.T||_F^2 subject to M.T = -M.

    Solves the continuous Lyapunov equation G M + M G = H^T - H where
    G = X^T X and H = X^T dX in the eigenbasis of symmetric PSD G.
    """
    G = X_state.T @ X_state
    H = X_state.T @ dX
    rhs = H.T - H  # strictly skew-symmetric
    evals, Q = np.linalg.eigh(G)
    evals = np.maximum(evals, 0.0)
    lam_max = float(evals[-1]) if evals.size else 0.0
    if lam_max <= 0.0:
        return np.zeros_like(G)
    rhs_rot = Q.T @ rhs @ Q
    denom = evals[:, None] + evals[None, :]
    tol = 1e-12 * lam_max
    M_rot = np.where(denom > tol, rhs_rot / np.where(denom > tol, denom, 1.0), 0.0)
    M_skew = Q @ M_rot @ Q.T
    return 0.5 * (M_skew - M_skew.T)


def _extract_jpc_planes(
    M_skew: np.ndarray,
    Z_pc: np.ndarray,
    dt_s: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Extract ordered counter-clockwise 2-D jPC planes and frequencies (Hz)."""
    from scipy.linalg import schur

    d = M_skew.shape[0]
    n_planes = d // 2
    T_schur, Q_schur = schur(M_skew, output="real")
    t_scale = float(np.max(np.abs(T_schur))) if T_schur.size else 0.0
    block_tol = max(1e-12 * t_scale, float(np.finfo(np.float64).tiny))

    planes: List[Tuple[float, np.ndarray, np.ndarray]] = []
    singles: List[np.ndarray] = []
    idx = 0
    while idx < d:
        if idx + 1 < d and abs(T_schur[idx + 1, idx]) > block_tol:
            v1 = Q_schur[:, idx].copy()
            v2 = Q_schur[:, idx + 1].copy()
            omega_signed = float(T_schur[idx + 1, idx])
            if omega_signed < 0.0:
                v2 = -v2
                omega = -omega_signed
            else:
                omega = omega_signed
            planes.append((omega, v1, v2))
            idx += 2
        else:
            singles.append(Q_schur[:, idx].copy())
            idx += 1

    for i in range(0, len(singles) - 1, 2):
        planes.append((0.0, singles[i], singles[i + 1]))

    planes.sort(key=lambda item: item[0], reverse=True)
    basis_cols = []
    freqs = np.zeros(n_planes, dtype=np.float64)
    init_states = Z_pc[:, 0, :]
    for k, (omega, v1, v2) in enumerate(planes[:n_planes]):
        freqs[k] = float(np.arctan(0.5 * omega * dt_s) / (np.pi * dt_s))
        p1_0 = init_states @ v1
        pivot = int(np.argmax(np.abs(p1_0)))
        if p1_0[pivot] < 0.0:
            v1 = -v1
            v2 = -v2
        basis_cols.extend([v1, v2])

    return np.column_stack(basis_cols), freqs


def _fit_jpca_core(
    Z: np.ndarray,
    dt_s: float,
    n_components: int,
    subtract_cross_condition_mean: bool,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float]:
    """Run preprocessing, PCA, and skew/unconstrained linear dynamics on (C, T, N)."""
    C, T, N = Z.shape
    Zc = _preprocess_jpca_tensor(Z, subtract_cross_condition_mean)
    flat = Zc.reshape(C * T, N)

    _, s, Vt = np.linalg.svd(flat, full_matrices=False)
    total_var = float(np.sum(s * s))
    if total_var <= 0.0:
        d = n_components
        return (
            np.zeros((C, T, d), dtype=np.float64),
            np.zeros((d, N), dtype=np.float64),
            np.zeros(d, dtype=np.float64),
            np.zeros((d, d), dtype=np.float64),
            np.zeros((d, d), dtype=np.float64),
            np.eye(d, dtype=np.float64),
            float("nan"),
            float("nan"),
        )

    k_avail = min(n_components, Vt.shape[0])
    pca_components = np.zeros((n_components, N), dtype=np.float64)
    pca_components[:k_avail] = Vt[:k_avail]
    evr = np.zeros(n_components, dtype=np.float64)
    evr[:k_avail] = (s[:k_avail] ** 2) / total_var

    Z_pc = (flat @ pca_components.T).reshape(C, T, n_components)
    X_mid = 0.5 * (Z_pc[:, :-1, :] + Z_pc[:, 1:, :]).reshape(C * (T - 1), n_components)
    dX = ((Z_pc[:, 1:, :] - Z_pc[:, :-1, :]) / dt_s).reshape(C * (T - 1), n_components)

    dX_centered = dX - dX.mean(axis=0, keepdims=True)
    ss_tot = float(np.sum(dX_centered * dX_centered))
    if ss_tot <= 0.0:
        M_skew = np.zeros((n_components, n_components), dtype=np.float64)
        M_best = np.zeros((n_components, n_components), dtype=np.float64)
        return Z_pc, pca_components, evr, M_skew, M_best, np.eye(n_components), float("nan"), float("nan")

    M_skew = _solve_skew_least_squares(X_mid, dX)
    M_best = np.linalg.lstsq(X_mid, dX, rcond=None)[0].T

    pred_skew = X_mid @ M_skew.T
    pred_best = X_mid @ M_best.T
    r2_skew = r_squared(float(np.sum((dX - pred_skew) ** 2)), ss_tot)
    r2_best = r_squared(float(np.sum((dX - pred_best) ** 2)), ss_tot)

    return Z_pc, pca_components, evr, M_skew, M_best, np.eye(n_components), r2_skew, r2_best


def _prepare_tme_factors(
    Z_pre: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute separable Kronecker eigenfactors matching empirical C, T, N marginal covariances."""
    C, T, N = Z_pre.shape
    scale = float(np.max(np.abs(Z_pre)))
    if scale <= 0.0:
        return np.eye(C), np.eye(T), np.eye(N), np.zeros((C, T, N), dtype=np.float64)

    Y = Z_pre / scale
    total_ss = float(np.sum(Y * Y))
    if total_ss <= 0.0:
        return np.eye(C), np.eye(T), np.eye(N), np.zeros((C, T, N), dtype=np.float64)

    Y_c = Y.reshape(C, T * N)
    G_c = Y_c @ Y_c.T
    Y_t = np.transpose(Y, (1, 0, 2)).reshape(T, C * N)
    G_t = Y_t @ Y_t.T
    Y_n = np.transpose(Y, (2, 0, 1)).reshape(N, C * T)
    G_n = Y_n @ Y_n.T

    eval_c, Q_c = np.linalg.eigh(G_c)
    eval_t, Q_t = np.linalg.eigh(G_t)
    eval_n, Q_n = np.linalg.eigh(G_n)

    eval_c = np.maximum(eval_c, 0.0)
    eval_t = np.maximum(eval_t, 0.0)
    eval_n = np.maximum(eval_n, 0.0)

    std_tensor = (
        scale
        * np.sqrt(eval_c / total_ss)[:, None, None]
        * np.sqrt(eval_t / total_ss)[None, :, None]
        * np.sqrt(eval_n)[None, None, :]
    )
    return Q_c, Q_t, Q_n, std_tensor


def _sample_tme_surrogate(
    Q_c: np.ndarray,
    Q_t: np.ndarray,
    Q_n: np.ndarray,
    std_tensor: np.ndarray,
    gen: np.random.Generator,
) -> np.ndarray:
    W = gen.normal(size=std_tensor.shape) * std_tensor
    return np.einsum("ai,bj,ck,ijk->abc", Q_c, Q_t, Q_n, W, optimize=True)


def jpca(
    trajectories: np.ndarray,
    *,
    dt_s: float,
    n_components: int = 6,
    subtract_cross_condition_mean: bool = True,
    n_surrogates: int,
    surrogate_method: str = "tme",
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _OMITTED,
) -> JPCAResult:
    """Fit jPCA rotational dynamics with a covariance-matched tensor surrogate null.

    Reduces population trajectories to ``n_components`` principal components,
    fits the exact least-squares skew-symmetric dynamical matrix
    :math:`M_{\\mathrm{skew}}` via a closed-form Lyapunov solve on midpoint
    state-derivative pairs (Churchland et al., 2012), extracts ordered
    counter-clockwise jPC planes, and evaluates whether rotational variance
    explained (:math:`R^2_{\\mathrm{skew}}`) exceeds a separable
    covariance-matched Gaussian tensor null preserving empirical condition,
    time, and neuron marginal covariances (Elsayed & Cunningham, 2017).

    Note:
        Two transparent implementation choices depart from the original MATLAB
        scripts and are recorded in ``diagnostics``: (1) midpoint state pairing
        ``0.5 * (X[t] + X[t+1])`` with ``(X[t+1] - X[t]) / dt_s`` removes
        first-order Euler shrinkage bias on pure rotations; (2) the surrogate
        null uses exact closed-form separable Kronecker marginal-covariance
        matching on the preprocessed tensor rather than iterative dual-ascent
        maximum entropy.

    Args:
        trajectories: Neural trajectories of shape
            ``(n_conditions, n_times, n_neurons)`` or 2-D
            ``(n_times, n_neurons)`` (treated as a single condition).
        dt_s: Sampling interval between consecutive time bins in seconds (> 0).
        n_components: Even integer >= 2 giving the PCA subspace dimensionality
            (must not exceed ``n_neurons`` or the centered sample rank
            capacity).
        subtract_cross_condition_mean: If ``True`` and ``n_conditions >= 2``,
            subtracts the across-condition mean at each time bin and neuron
            before PCA (Churchland et al., 2012).
        n_surrogates: Number of covariance-matched surrogate draws (``0`` skips
            significance testing; required keyword argument).
        surrogate_method: Covariance-matched null method (``"tme"``).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES``).

    Returns:
        :class:`JPCAResult` containing jPC projections, orthonormal basis,
        ``m_skew``, ``m_unconstrained``, ``oscillation_freqs_hz``,
        ``r2_skew``, ``r2_unconstrained``, ``rotational_ratio``, and optional
        covariance-matched surrogate ``p_value``.

    Raises:
        ValueError: On invalid shapes, complex or non-finite inputs,
            non-positive ``dt_s``, odd or out-of-range ``n_components``, or
            unknown ``surrogate_method``.
        TypeError: On invalid ``rng`` type (e.g. ``float`` or ``bool``).

    References:
        Churchland, M. M., Cunningham, J. P., Kaufman, M. T., Foster, J. D.,
        Nuyujukian, P., Ryu, S. I., & Shenoy, K. V. (2012). Neural population
        dynamics during reaching. *Nature*, 487(7405), 51-56.
        doi:10.1038/nature11129

        Elsayed, G. F., & Cunningham, J. P. (2017). Structure in neural
        population recordings: an expected byproduct of simpler phenomena?
        *Nature Neuroscience*, 20(9), 1310-1318. doi:10.1038/nn.4617

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "jpca"
    _check_signal_class(func_name, signal_class, 1)

    if isinstance(dt_s, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: dt_s must be a positive finite float (seconds); got {dt_s!r}.")
    try:
        dt_val = float(dt_s)
    except (TypeError, ValueError):
        raise ValueError(f"{func_name}: dt_s must be a positive finite float (seconds); got {dt_s!r}.") from None
    if not np.isfinite(dt_val) or dt_val <= 0.0:
        raise ValueError(f"{func_name}: dt_s must be finite and strictly positive (seconds); got {dt_s!r}.")

    raw = np.asarray(trajectories)
    if np.iscomplexobj(raw):
        raise ValueError(f"{func_name}: trajectories must be real-valued; got complex dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim == 2:
        arr = arr[None, :, :]
    if arr.ndim != 3:
        raise ValueError(
            f"{func_name}: trajectories must be 2-D (n_times, n_neurons) or "
            f"3-D (n_conditions, n_times, n_neurons); got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(
            f"{func_name}: trajectories contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s)."
        )
    n_conditions, n_times, n_neurons = arr.shape
    if n_conditions < 1 or n_times < 3 or n_neurons < 2:
        raise ValueError(
            f"{func_name}: requires n_conditions >= 1, n_times >= 3, n_neurons >= 2; got {arr.shape}."
        )

    if (
        isinstance(n_components, (bool, np.bool_))
        or not isinstance(n_components, (int, np.integer))
        or int(n_components) < 2
        or int(n_components) % 2 != 0
    ):
        raise ValueError(f"{func_name}: n_components must be an even integer >= 2; got {n_components!r}.")
    d = int(n_components)
    sample_rank_cap = (
        (n_conditions - 1) * n_times
        if (subtract_cross_condition_mean and n_conditions >= 2)
        else (n_conditions * n_times - 1)
    )
    if d > n_neurons or d > sample_rank_cap:
        raise ValueError(
            f"{func_name}: n_components ({d}) exceeds max rank capacity "
            f"min(n_neurons={n_neurons}, centered_samples={sample_rank_cap})."
        )

    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}.")
    n_surr = int(n_surrogates)

    if surrogate_method not in _JPCA_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_JPCA_SURROGATE_METHODS}; got {surrogate_method!r}."
        )

    gen, seed_entropy = recorded_rng(rng, func_name)

    Z_pc, pca_components, evr, M_skew, M_best, _, r2_skew, r2_best = _fit_jpca_core(
        arr, dt_val, d, subtract_cross_condition_mean
    )
    jpca_basis, freqs_hz = _extract_jpc_planes(M_skew, Z_pc, dt_val)
    projections = Z_pc @ jpca_basis
    rot_ratio = float(r2_skew / r2_best) if (np.isfinite(r2_skew) and np.isfinite(r2_best) and r2_best > 0.0) else float("nan")

    p_value: Optional[float] = None
    surr_mean: Optional[float] = None
    surr_std: Optional[float] = None
    if n_surr > 0 and np.isfinite(r2_skew):
        Z_pre = _preprocess_jpca_tensor(arr, subtract_cross_condition_mean)
        Q_c, Q_t, Q_n, std_tensor = _prepare_tme_factors(Z_pre)
        surr_r2 = np.empty(n_surr, dtype=np.float64)
        for b in range(n_surr):
            Z_surr = _sample_tme_surrogate(Q_c, Q_t, Q_n, std_tensor, gen)
            _, _, _, _, _, _, sr2, _ = _fit_jpca_core(
                Z_surr, dt_val, d, subtract_cross_condition_mean
            )
            surr_r2[b] = sr2
        finite_surr = surr_r2[np.isfinite(surr_r2)]
        if finite_surr.size > 0:
            n_ge = _count_at_least_as_extreme(finite_surr, r2_skew, "greater")
            p_value = float(_p_from_count(n_ge, int(finite_surr.size), "greater"))
            surr_mean = float(np.mean(finite_surr))
            surr_std = float(np.std(finite_surr, ddof=1)) if finite_surr.size > 1 else 0.0

    diagnostics: Dict[str, Any] = {
        "discretization": "midpoint_finite_difference",
        "surrogate_formulation": "kronecker_separable_marginal_covariance_gaussian",
        "cross_condition_mean_subtracted": bool(subtract_cross_condition_mean and n_conditions >= 2),
        "pca_total_variance_captured": float(np.sum(evr)),
    }
    params: Dict[str, Any] = {
        "dt_s": dt_val,
        "n_components": d,
        "subtract_cross_condition_mean": bool(subtract_cross_condition_mean),
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return JPCAResult(
        projections=projections,
        jpca_basis=jpca_basis,
        pca_components=pca_components,
        pca_explained_variance_ratio=evr,
        m_skew=M_skew,
        m_unconstrained=M_best,
        oscillation_freqs_hz=freqs_hz,
        r2_skew=float(r2_skew),
        r2_unconstrained=float(r2_best),
        rotational_ratio=rot_ratio,
        p_value=p_value,
        surrogate_r2_skew_mean=surr_mean,
        surrogate_r2_skew_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_conditions=n_conditions,
        n_times=n_times,
        n_neurons=n_neurons,
        params=params,
        diagnostics=diagnostics,
    )


# ---------------------------------------------------------------------------
# Demixed Principal Component Analysis (dPCA)
# ---------------------------------------------------------------------------

from itertools import combinations as _combinations  # noqa: E402
from typing import Mapping as _Mapping, Sequence as _Sequence  # noqa: E402


@dataclass
class DPCAResult(DictAccessMixin):
    """Result of :func:`dpca`.

    Attributes:
        projections: Dict mapping each marginalization name to its projected
            activity tensor of shape ``(n_components, *factor_dims)``.
        encoders: Dict mapping each marginalization name to its encoder matrix
            ``F`` of shape ``(n_neurons, n_components)`` (orthonormal columns
            up to the available SVD rank; zero-padded if ``total_var == 0`` or
            ``n_components`` exceeds the sample column count).
        decoders: Dict mapping each marginalization name to its decoder matrix
            ``D`` of shape ``(n_components, n_neurons)``.
        explained_variance_ratio: Dict mapping each marginalization name to
            the fraction of total centered variance captured by each of its
            ``n_components`` components.
        marginalization_variance_fraction: Dict mapping each marginalization
            name to its exact orthogonal ANOVA share of total centered
            variance (summing to 1.0 when total variance > 0).
        demixing_scores: Dict mapping each marginalization name to per-component
            demixing purity in ``[0, 1]`` (fraction of component variance
            attributable to its target marginalization; ``NaN`` for zero-energy
            nullspace components).
        p_values: Dict mapping each marginalization name to its uncorrected
            Monte Carlo p-value under the global per-neuron iid-across-cells
            permutation null when ``n_surrogates > 0`` (all ``NaN`` if total
            variance is zero), else ``None``.
        seed_entropy: Integer entropy reproducing surrogates via ``rng=``.
        n_neurons: Number of neural features (axis 0 of input).
        factor_shape: Shape tuple of the experimental factor axes.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: ANOVA partition and regularization diagnostics.
    """

    projections: Dict[str, np.ndarray]
    encoders: Dict[str, np.ndarray]
    decoders: Dict[str, np.ndarray]
    explained_variance_ratio: Dict[str, np.ndarray]
    marginalization_variance_fraction: Dict[str, float]
    demixing_scores: Dict[str, np.ndarray]
    p_values: Optional[Dict[str, float]]
    seed_entropy: int
    n_neurons: int
    factor_shape: Tuple[int, ...]
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "projections": {k: v.tolist() for k, v in self.projections.items()},
            "encoders": {k: v.tolist() for k, v in self.encoders.items()},
            "decoders": {k: v.tolist() for k, v in self.decoders.items()},
            "explained_variance_ratio": {k: v.tolist() for k, v in self.explained_variance_ratio.items()},
            "marginalization_variance_fraction": {
                k: float(v) for k, v in self.marginalization_variance_fraction.items()
            },
            "demixing_scores": {k: v.tolist() for k, v in self.demixing_scores.items()},
            "p_values": None if self.p_values is None else {k: float(v) for k, v in self.p_values.items()},
            "seed_entropy": int(self.seed_entropy),
            "n_neurons": int(self.n_neurons),
            "factor_shape": list(self.factor_shape),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _all_nonempty_subsets(n_factors: int) -> List[Tuple[int, ...]]:
    out: List[Tuple[int, ...]] = []
    for k in range(1, n_factors + 1):
        out.extend(_combinations(range(n_factors), k))
    return out


def _resolve_dpca_marginalizations(
    n_factors: int,
    marginalizations: Optional[_Mapping[str, _Sequence[Tuple[int, ...]]]],
    func_name: str,
) -> Dict[str, Tuple[Tuple[int, ...], ...]]:
    all_subs = _all_nonempty_subsets(n_factors)
    if marginalizations is None:
        return {
            "factor_" + "x".join(str(a) for a in sub): (sub,)
            for sub in all_subs
        }
    if not isinstance(marginalizations, _Mapping) or len(marginalizations) == 0:
        raise ValueError(f"{func_name}: marginalizations must be a non-empty mapping or None.")
    resolved: Dict[str, Tuple[Tuple[int, ...], ...]] = {}
    seen: set[Tuple[int, ...]] = set()
    for name, subsets in marginalizations.items():
        if not isinstance(name, str) or not name:
            raise ValueError(f"{func_name}: marginalization names must be non-empty strings; got {name!r}.")
        norm_subs: List[Tuple[int, ...]] = []
        if isinstance(subsets, (str, bytes)):
            raise ValueError(f"{func_name}: marginalization {name!r} subsets must be a sequence of axis tuples.")
        try:
            iter_subs = list(subsets)
        except TypeError:
            raise ValueError(
                f"{func_name}: marginalization {name!r} subsets must be a sequence of axis tuples."
            ) from None
        for sub in iter_subs:
            if isinstance(sub, (str, bytes)) or not hasattr(sub, "__iter__"):
                raise ValueError(
                    f"{func_name}: each factor subset in {name!r} must be a tuple of int axes; got {sub!r}."
                )
            axes_list: List[int] = []
            for a in sub:
                if isinstance(a, (bool, np.bool_)) or not isinstance(a, (int, np.integer)):
                    raise ValueError(
                        f"{func_name}: factor axes must be integers (not bool/float); got {a!r} in {sub!r}."
                    )
                axes_list.append(int(a))
            t_sub = tuple(sorted(axes_list))
            if len(t_sub) == 0 or len(set(t_sub)) != len(t_sub) or any(a < 0 or a >= n_factors for a in t_sub):
                raise ValueError(
                    f"{func_name}: invalid factor subset {sub!r} for {n_factors} factor axes."
                )
            if t_sub in seen:
                raise ValueError(
                    f"{func_name}: marginalizations must partition all non-empty factor subsets "
                    f"without overlap; {t_sub} appeared more than once."
                )
            seen.add(t_sub)
            norm_subs.append(t_sub)
        if not norm_subs:
            raise ValueError(f"{func_name}: marginalization {name!r} has no factor subsets.")
        resolved[name] = tuple(norm_subs)
    expected = set(all_subs)
    if seen != expected:
        missing = sorted(expected - seen)
        raise ValueError(
            f"{func_name}: marginalizations must partition all non-empty factor subsets; "
            f"missing {missing}."
        )
    return resolved


def _anova_marginalize(
    X_centered: np.ndarray,
    group_map: Dict[str, Tuple[Tuple[int, ...], ...]],
) -> Dict[str, np.ndarray]:
    """Exact orthogonal ANOVA inclusion-exclusion decomposition over factor axes 1..M."""
    n_factors = X_centered.ndim - 1
    sub_tensors: Dict[Tuple[int, ...], np.ndarray] = {}
    for k in range(1, n_factors + 1):
        for sub in _combinations(range(n_factors), k):
            # Axes to average out are those NOT in sub (offset by +1 for neuron axis 0).
            comp_axes = tuple(a + 1 for a in range(n_factors) if a not in sub)
            if comp_axes:
                marg = np.mean(X_centered, axis=comp_axes, keepdims=True)
            else:
                marg = X_centered.copy()
            # Subtract all proper non-empty subsets of sub.
            for r in range(1, k):
                for proper in _combinations(sub, r):
                    marg = marg - sub_tensors[proper]
            sub_tensors[sub] = np.broadcast_to(marg, X_centered.shape).copy()

    grouped: Dict[str, np.ndarray] = {}
    for name, subs in group_map.items():
        acc = np.zeros_like(X_centered)
        for sub in subs:
            acc = acc + sub_tensors[sub]
        grouped[name] = acc
    return grouped


def _fit_dpca_core(
    X_centered: np.ndarray,
    group_map: Dict[str, Tuple[Tuple[int, ...], ...]],
    n_components: int,
    regularization: float,
) -> Tuple[
    Dict[str, np.ndarray],
    Dict[str, np.ndarray],
    Dict[str, np.ndarray],
    Dict[str, np.ndarray],
    Dict[str, float],
    Dict[str, np.ndarray],
]:
    n_neurons = X_centered.shape[0]
    factor_shape = X_centered.shape[1:]
    n_cells = int(np.prod(factor_shape))
    X_flat = X_centered.reshape(n_neurons, n_cells)
    total_var = float(np.sum(X_flat * X_flat))

    margs = _anova_marginalize(X_centered, group_map)
    margs_flat = {name: arr.reshape(n_neurons, n_cells) for name, arr in margs.items()}
    marg_var_frac = {
        name: (float(np.sum(arr * arr)) / total_var if total_var > 0.0 else float("nan"))
        for name, arr in margs_flat.items()
    }

    if total_var <= 0.0:
        zeros_p = {name: np.zeros((n_components,) + factor_shape, dtype=np.float64) for name in group_map}
        zeros_e = {name: np.zeros((n_neurons, n_components), dtype=np.float64) for name in group_map}
        zeros_d = {name: np.zeros((n_components, n_neurons), dtype=np.float64) for name in group_map}
        nans_v = {name: np.full(n_components, np.nan, dtype=np.float64) for name in group_map}
        return zeros_p, zeros_e, zeros_d, nans_v, marg_var_frac, nans_v

    U_x, s_x, Vt_x = np.linalg.svd(X_flat, full_matrices=False)
    s2 = s_x * s_x
    tol = max(float(np.finfo(np.float64).tiny), 1e-12 * float(s2[0]))
    lam = float(regularization) * (total_var / float(n_neurons))
    denom = s2 + lam
    valid = (s2 > tol) if lam == 0.0 else (denom > tol)
    filt = np.where(valid, s_x / np.where(valid, denom, 1.0), 0.0)
    # Precompute right-factor mapping X_phi_flat @ X_flat^T (X_flat X_flat^T + lam I)^{-1}
    # = (X_phi_flat @ V_x) @ diag(filt) @ U_x^T.
    V_x = Vt_x.T

    projections: Dict[str, np.ndarray] = {}
    encoders: Dict[str, np.ndarray] = {}
    decoders: Dict[str, np.ndarray] = {}
    evr: Dict[str, np.ndarray] = {}
    demixing: Dict[str, np.ndarray] = {}

    for name, X_phi in margs_flat.items():
        # Exact Kobak et al. (2016) penalized objective:
        # L_phi(F, D) = ||X_phi - F D X||_F^2 + lam ||F D||_F^2
        # Optimal D = F^T B_phi with B_phi = X_phi X^T (X X^T + lam I)^{-1},
        # and optimal orthonormal F given by top-q left singular vectors of
        # B_phi [X, sqrt(lam) I] (Gram matrix B_phi (X X^T + lam I) B_phi^T = BX_aug @ BX_aug.T).
        XV = X_phi @ V_x
        B_phi = (XV * filt[None, :]) @ U_x.T
        BX_aug = XV * np.sqrt(np.maximum(s_x * filt, 0.0))[None, :]
        U_phi, _, _ = np.linalg.svd(BX_aug, full_matrices=False)

        k_avail = min(n_components, U_phi.shape[1])
        F_phi = np.zeros((n_neurons, n_components), dtype=np.float64)
        F_phi[:, :k_avail] = U_phi[:, :k_avail]
        # Pin encoder column signs deterministically by largest-magnitude element.
        for c in range(k_avail):
            col = F_phi[:, c]
            pivot = int(np.argmax(np.abs(col)))
            if col[pivot] < 0.0:
                F_phi[:, c] = -col

        D_phi = F_phi.T @ B_phi  # (q, n_neurons)
        Z_flat = D_phi @ X_flat  # (q, n_cells)
        projections[name] = Z_flat.reshape((n_components,) + factor_shape)
        encoders[name] = F_phi
        decoders[name] = D_phi
        evr[name] = np.sum(Z_flat * Z_flat, axis=1) / total_var

        # Demixing score: target marginalization energy over sum across all marginalizations.
        # Relative tolerance prevents zero-energy nullspace vectors (~1e-32 * total_var) from
        # producing arbitrary noise ratios instead of NaN.
        energy_tol = max(float(np.finfo(np.float64).tiny), 1e-24 * total_var)
        target_e = np.sum((D_phi @ X_phi) ** 2, axis=1)
        all_e = np.zeros(n_components, dtype=np.float64)
        for other_arr in margs_flat.values():
            all_e = all_e + np.sum((D_phi @ other_arr) ** 2, axis=1)
        demixing[name] = np.where(all_e > energy_tol, target_e / np.where(all_e > energy_tol, all_e, 1.0), np.nan)

    return projections, encoders, decoders, evr, marg_var_frac, demixing


def dpca(
    X: np.ndarray,
    *,
    n_components: int = 3,
    marginalizations: Optional[_Mapping[str, _Sequence[Tuple[int, ...]]]] = None,
    regularization: float = 1e-4,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _OMITTED,
) -> DPCAResult:
    """Demixed principal component analysis decomposing variance by experimental factors.

    Partitions centered population activity ``X`` of shape
    ``(n_neurons, *factor_dims)`` into orthogonal ANOVA marginalizations and
    solves the exact regularized reduced-rank encoder-decoder objective
    :math:`\\|X_\\phi - F D X\\|_F^2 + \\lambda \\|F D\\|_F^2` per
    marginalization (Kobak et al., 2016).

    Note:
        When ``n_surrogates > 0``, ``p_values`` are computed via per-neuron
        full-cell permutation across all factor cells. This tests only the
        **global null of iid-across-cells activity per neuron** (uncorrected
        across marginalizations; apply :func:`jnwb.fdr_correct` for multiple
        marginalizations). It does not preserve dominant nuisance factors (such
        as strong condition-independent time dynamics when evaluating a small
        condition factor) and does not separate cross-neuron sharing from
        single-neuron tuning. For nuisance-controlled factor significance on
        single trials, use cross-validated trial decoding (e.g.,
        :func:`jnwb.nested_cv_linear_svm`).

    Args:
        X: Real-valued population tensor of shape ``(n_neurons, *factor_dims)``
            with ``X.ndim >= 3`` (at least two experimental factor axes, each
            of length >= 2, and ``n_neurons >= 2``).
        n_components: Number of demixed components per marginalization
            (integer >= 1, <= ``n_neurons``).
        marginalizations: Optional mapping from group name to sequence of
            0-based factor-axis tuples partitioning all non-empty subsets of
            ``range(X.ndim - 1)`` (e.g., ``{"condition": ((0,), (0, 1)),
            "time": ((1,),)}``). Defaults to one group per non-empty subset.
        regularization: Scale-normalized non-negative ridge penalty multiplier
            applied to ``trace(X X^T) / n_neurons`` (default ``1e-4``).
        n_surrogates: Number of per-neuron cell-permutation surrogates (``0``
            skips significance testing; required keyword argument).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES``).

    Returns:
        :class:`DPCAResult` containing per-marginalization ``projections``,
        orthonormal ``encoders``, ``decoders``, ``explained_variance_ratio``,
        ``marginalization_variance_fraction``, ``demixing_scores``, and
        optional ``p_values``.

    Raises:
        ValueError: On invalid tensor dimensionality, complex or non-finite
            inputs, invalid ``marginalizations`` partition, negative
            ``regularization``, or out-of-range ``n_components``.
        TypeError: On invalid ``rng`` type (e.g. ``float`` or ``bool``).

    References:
        Kobak, D., Brendel, W., Constantinidis, C., Feierstein, C. E.,
        Kepecs, A., Mainen, Z. F., Qi, X.-L., Romo, R., Uchida, N., &
        Machens, C. K. (2016). Demixed principal component analysis of neural
        population data. *eLife*, 5, e10989. doi:10.7554/eLife.10989

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "dpca"
    _check_signal_class(func_name, signal_class, 1)

    raw = np.asarray(X)
    if np.iscomplexobj(raw):
        raise ValueError(f"{func_name}: X must be real-valued; got complex dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim < 3:
        raise ValueError(
            f"{func_name}: X must have shape (n_neurons, *factor_dims) with at least 2 factor axes "
            f"(ndim >= 3); got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(
            f"{func_name}: X contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s)."
        )
    n_neurons = arr.shape[0]
    factor_shape = arr.shape[1:]
    if n_neurons < 2 or any(d < 2 for d in factor_shape):
        raise ValueError(
            f"{func_name}: requires n_neurons >= 2 and every factor dim >= 2; got shape {arr.shape}."
        )

    if (
        isinstance(n_components, (bool, np.bool_))
        or not isinstance(n_components, (int, np.integer))
        or int(n_components) < 1
        or int(n_components) > n_neurons
    ):
        raise ValueError(
            f"{func_name}: n_components must be an integer in [1, {n_neurons}]; got {n_components!r}."
        )
    q = int(n_components)

    if isinstance(regularization, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: regularization must be a finite float >= 0; got {regularization!r}.")
    try:
        reg_val = float(regularization)
    except (TypeError, ValueError):
        raise ValueError(f"{func_name}: regularization must be a finite float >= 0; got {regularization!r}.") from None
    if not np.isfinite(reg_val) or reg_val < 0.0:
        raise ValueError(f"{func_name}: regularization must be finite and >= 0; got {regularization!r}.")

    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}.")
    n_surr = int(n_surrogates)

    n_factors = len(factor_shape)
    group_map = _resolve_dpca_marginalizations(n_factors, marginalizations, func_name)
    gen, seed_entropy = recorded_rng(rng, func_name)

    factor_axes = tuple(range(1, arr.ndim))
    X_centered = arr - np.mean(arr, axis=factor_axes, keepdims=True)
    projections, encoders, decoders, evr, marg_var_frac, demixing = _fit_dpca_core(
        X_centered, group_map, q, reg_val
    )

    p_values: Optional[Dict[str, float]] = None
    if n_surr > 0:
        if float(np.sum(X_centered * X_centered)) <= 0.0:
            p_values = {name: float("nan") for name in group_map}
        else:
            obs_scores = {name: float(np.sum(evr[name])) for name in group_map}
            surr_scores = {name: np.empty(n_surr, dtype=np.float64) for name in group_map}
            n_cells = int(np.prod(factor_shape))
            X_flat = X_centered.reshape(n_neurons, n_cells)
            X_perm = np.empty_like(X_flat)
            for b in range(n_surr):
                for i in range(n_neurons):
                    X_perm[i] = X_flat[i, gen.permutation(n_cells)]
                _, _, _, s_evr, _, _ = _fit_dpca_core(
                    X_perm.reshape(arr.shape), group_map, q, reg_val
                )
                for name in group_map:
                    surr_scores[name][b] = float(np.sum(s_evr[name]))
            p_values = {}
            for name in group_map:
                finite_s = surr_scores[name][np.isfinite(surr_scores[name])]
                if finite_s.size > 0 and np.isfinite(obs_scores[name]):
                    n_ge = _count_at_least_as_extreme(finite_s, obs_scores[name], "greater")
                    p_values[name] = float(_p_from_count(n_ge, int(finite_s.size), "greater"))
                else:
                    p_values[name] = float("nan")

    diagnostics: Dict[str, Any] = {
        "anova_partition_sum": float(sum(marg_var_frac.values())) if all(np.isfinite(v) for v in marg_var_frac.values()) else float("nan"),
        "regularization_mode": "scale_normalized_ridge",
        "n_factor_axes": n_factors,
    }
    params: Dict[str, Any] = {
        "n_components": q,
        "regularization": reg_val,
        "n_surrogates": n_surr,
        "surrogate_scheme": "per_neuron_cell_permutation",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
        "marginalizations": {k: [list(s) for s in v] for k, v in group_map.items()},
    }
    return DPCAResult(
        projections=projections,
        encoders=encoders,
        decoders=decoders,
        explained_variance_ratio=evr,
        marginalization_variance_fraction=marg_var_frac,
        demixing_scores=demixing,
        p_values=p_values,
        seed_entropy=int(seed_entropy),
        n_neurons=n_neurons,
        factor_shape=factor_shape,
        params=params,
        diagnostics=diagnostics,
    )


# ---------------------------------------------------------------------------
# Shared-vs-Private Factor Analysis (EM) & Subspace Alignment
# ---------------------------------------------------------------------------

import warnings  # noqa: E402
from collections.abc import Sequence as _FA_Sequence  # noqa: E402
from ._spread import is_constant as _is_constant  # noqa: E402


@dataclass
class FactorAnalysisResult(DictAccessMixin):
    """Result of :func:`factor_analysis`.

    Attributes:
        n_factors: Selected (or requested) latent shared dimensionality ``q >= 0``.
        loadings: Orthonormalized factor loading matrix ``L_orth`` of shape
            ``(n_features, n_factors)`` whose columns are orthogonal and sorted
            by descending shared variance ``||L[:, k]||^2``.
        shared_basis: Orthonormal basis spanning the shared subspace, shape
            ``(n_features, n_factors)`` (sign-canonicalized).
        private_variances: Diagonal private noise variances :math:`\\Psi`,
            shape ``(n_features,)``.
        shared_variances: Per-feature shared variance
            :math:`[L L^\\top]_{jj}`, shape ``(n_features,)``.
        shared_variance_fraction: Per-feature fraction of total variance
            explained by shared factors,
            :math:`[L L^\\top]_{jj} / ([L L^\\top]_{jj} + \\psi_j)`,
            shape ``(n_features,)``.
        shared_eigenvalues: Descending eigenvalues of the shared covariance
            :math:`L L^\\top`, shape ``(n_factors,)``.
        effective_shared_dim: Smallest ``d`` capturing at least 95% of total
            shared variance (0 when ``n_factors == 0`` or zero shared variance).
        mean: Sample mean per feature, shape ``(n_features,)``.
        scores: Posterior mean latent factor scores
            :math:`\\mathbb{E}[z \\mid x]`, shape ``(n_obs, n_factors)``.
        log_likelihood: Total Gaussian log-likelihood of ``X`` at ``n_factors``.
        cv_log_likelihood_by_dim: Mapping ``q -> total held-out CV log-likelihood``
            when ``n_folds >= 2``, else ``None``.
        cv_log_likelihood_sem_by_dim: Mapping ``q -> across-fold SEM`` of
            mean-per-observation validation log-likelihood (observation-weighted
            by fold size, reducing to unweighted ``std(ddof=1) / sqrt(K)`` for
            equal folds) when ``n_folds >= 2``, else ``None``.
        converged: Whether EM reached relative log-likelihood tolerance ``tol``.
        n_iter: Number of EM iterations executed by the final fit.
        seed_entropy: Integer entropy reproducing CV folds via ``rng=``.
        n_obs: Number of observations.
        n_features: Number of features (neurons or channels).
        params: Provenance dictionary of resolved call parameters.
        diagnostics: 1-SE dimensionality, total shared-variance share, and
            Heywood floor diagnostics.
    """

    n_factors: int
    loadings: np.ndarray
    shared_basis: np.ndarray
    private_variances: np.ndarray
    shared_variances: np.ndarray
    shared_variance_fraction: np.ndarray
    shared_eigenvalues: np.ndarray
    effective_shared_dim: int
    mean: np.ndarray
    scores: np.ndarray
    log_likelihood: float
    cv_log_likelihood_by_dim: Optional[Dict[int, float]]
    cv_log_likelihood_sem_by_dim: Optional[Dict[int, float]]
    converged: bool
    n_iter: int
    seed_entropy: int
    n_obs: int
    n_features: int
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "n_factors": int(self.n_factors),
            "loadings": self.loadings.tolist(),
            "shared_basis": self.shared_basis.tolist(),
            "private_variances": self.private_variances.tolist(),
            "shared_variances": self.shared_variances.tolist(),
            "shared_variance_fraction": self.shared_variance_fraction.tolist(),
            "shared_eigenvalues": self.shared_eigenvalues.tolist(),
            "effective_shared_dim": int(self.effective_shared_dim),
            "mean": self.mean.tolist(),
            "scores": self.scores.tolist(),
            "log_likelihood": float(self.log_likelihood),
            "cv_log_likelihood_by_dim": (
                None
                if self.cv_log_likelihood_by_dim is None
                else {int(k): float(v) for k, v in self.cv_log_likelihood_by_dim.items()}
            ),
            "cv_log_likelihood_sem_by_dim": (
                None
                if self.cv_log_likelihood_sem_by_dim is None
                else {int(k): float(v) for k, v in self.cv_log_likelihood_sem_by_dim.items()}
            ),
            "converged": bool(self.converged),
            "n_iter": int(self.n_iter),
            "seed_entropy": int(self.seed_entropy),
            "n_obs": int(self.n_obs),
            "n_features": int(self.n_features),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _fa_log_likelihood_from_cov(
    S: np.ndarray,
    n_obs: int,
    L: np.ndarray,
    psi: np.ndarray,
) -> float:
    """Exact multivariate Gaussian log-likelihood via Woodbury identity and matrix determinant lemma."""
    p = psi.shape[0]
    inv_psi = 1.0 / psi
    log_det_psi = float(np.sum(np.log(psi)))
    tr_inv_psi_S = float(np.sum(np.diag(S) * inv_psi))

    if L.shape[1] == 0:
        return float(-0.5 * n_obs * (p * np.log(2.0 * np.pi) + log_det_psi + tr_inv_psi_S))

    Lt_inv_psi = L.T * inv_psi[None, :]
    M = np.eye(L.shape[1], dtype=np.float64) + Lt_inv_psi @ L
    w_m, v_m = np.linalg.eigh(0.5 * (M + M.T))
    w_safe = np.maximum(w_m, 1e-15)
    log_det_M = float(np.sum(np.log(w_safe)))
    M_inv = (v_m * (1.0 / w_safe)) @ v_m.T
    beta = M_inv @ Lt_inv_psi
    quad_corr = float(np.sum(beta * (Lt_inv_psi @ S)))
    tr_inv_sigma_S = max(0.0, tr_inv_psi_S - quad_corr)
    return float(-0.5 * n_obs * (p * np.log(2.0 * np.pi) + log_det_psi + log_det_M + tr_inv_sigma_S))


def _fit_fa_em(
    X_c: np.ndarray,
    n_factors: int,
    max_iter: int,
    tol: float,
    min_private_var: float,
) -> Tuple[np.ndarray, np.ndarray, float, bool, int, float]:
    """Fit Factor Analysis by exact Rubin-Thayer EM using symmetric eigh."""
    n_obs, p = X_c.shape
    S = (X_c.T @ X_c) / float(n_obs)
    diag_S = np.maximum(np.diag(S), 0.0)
    pos_var = diag_S[diag_S > 0.0]
    scale_ref = float(np.median(pos_var)) if pos_var.size > 0 else 1.0
    psi_floor = max(min_private_var * scale_ref, float(np.finfo(np.float64).tiny))

    if n_factors == 0:
        psi = np.maximum(diag_S, psi_floor)
        L0 = np.zeros((p, 0), dtype=np.float64)
        ll = _fa_log_likelihood_from_cov(S, n_obs, L0, psi)
        return L0, psi, ll, True, 0, psi_floor

    # Correlation-scale initialization: immune to high-private-variance neurons
    # hijacking top covariance eigenvectors into a Heywood boundary trap.
    std_s = np.sqrt(np.maximum(diag_S, psi_floor))
    inv_std = np.where(diag_S > 0.0, 1.0 / std_s, 0.0)
    R = S * np.outer(inv_std, inv_std)
    w_r, v_r = np.linalg.eigh(0.5 * (R + R.T))
    top_idx = np.argsort(w_r)[::-1][:n_factors]
    w_excess = np.maximum(w_r[top_idx] - 1.0, 0.05)
    L = (std_s[:, None] * v_r[:, top_idx]) * np.sqrt(w_excess)[None, :]
    row_norm_sq = np.sum(L * L, axis=1)
    max_init_shared = 0.8 * diag_S
    shrink = np.where(
        row_norm_sq > max_init_shared,
        np.sqrt(np.divide(max_init_shared, row_norm_sq, out=np.ones_like(row_norm_sq), where=row_norm_sq > 0.0)),
        1.0,
    )
    L = L * shrink[:, None]
    psi = np.maximum(diag_S - np.sum(L * L, axis=1), psi_floor)

    ll_init: Optional[float] = None
    ll_prev = -np.inf
    converged = False
    n_iter = 0
    eye_q = np.eye(n_factors, dtype=np.float64)
    neg_tol = min(tol, 1e-7)

    for it in range(1, max_iter + 1):
        n_iter = it
        inv_psi = 1.0 / psi
        Lt_inv_psi = L.T * inv_psi[None, :]
        M = eye_q + Lt_inv_psi @ L
        w_m, v_m = np.linalg.eigh(0.5 * (M + M.T))
        w_safe = np.maximum(w_m, 1e-15)
        M_inv = (v_m * (1.0 / w_safe)) @ v_m.T
        beta = M_inv @ Lt_inv_psi

        log_det_psi = float(np.sum(np.log(psi)))
        log_det_M = float(np.sum(np.log(w_safe)))
        tr_inv_psi_S = float(np.sum(diag_S * inv_psi))
        S_betaT = S @ beta.T
        quad_corr = float(np.sum(Lt_inv_psi.T * S_betaT))
        tr_inv_sigma_S = max(0.0, tr_inv_psi_S - quad_corr)
        ll = float(-0.5 * n_obs * (p * np.log(2.0 * np.pi) + log_det_psi + log_det_M + tr_inv_sigma_S))

        if ll_init is None:
            ll_init = ll
        else:
            # Scale-invariant stopping: scaling X -> c*X shifts all LL by -N*p*log|c|,
            # so both (ll - ll_prev) and (ll_prev - ll_init) are exact unit invariants.
            ll_scale = max(1.0, abs(ll_prev - ll_init))
            delta_ll = ll - ll_prev
            if delta_ll <= tol * ll_scale and delta_ll >= -neg_tol * ll_scale:
                converged = True
                break
        ll_prev = ll

        Ezz = M_inv + beta @ S_betaT
        w_z, v_z = np.linalg.eigh(0.5 * (Ezz + Ezz.T))
        z_floor = 1e-12 * max(float(w_z[-1]), 1.0)
        Ezz_inv = (v_z * (1.0 / np.maximum(w_z, z_floor))) @ v_z.T
        L = S_betaT @ Ezz_inv
        psi = np.maximum(
            diag_S - 2.0 * np.sum(L * S_betaT, axis=1) + np.sum((L @ Ezz) * L, axis=1),
            psi_floor,
        )

    ll_final = _fa_log_likelihood_from_cov(S, n_obs, L, psi)
    return L, psi, ll_final, converged, n_iter, psi_floor


def _canonicalize_fa_loadings(
    X_c: np.ndarray, L: np.ndarray, psi: np.ndarray
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Orthonormalize FA loadings via SVD and compute posterior scores and effective shared dim."""
    n_obs, p = X_c.shape
    q = L.shape[1]
    if q == 0:
        return (
            np.zeros((p, 0), dtype=np.float64),
            np.zeros((p, 0), dtype=np.float64),
            np.zeros(0, dtype=np.float64),
            np.zeros((n_obs, 0), dtype=np.float64),
            0,
        )
    zero_rows = np.all(L == 0.0, axis=1)
    U, s, _ = np.linalg.svd(L, full_matrices=False)
    for j in range(q):
        idx_max = int(np.argmax(np.abs(U[:, j])))
        if U[idx_max, j] < 0.0:
            U[:, j] *= -1.0
    L_orth = U * s[None, :]
    if np.any(zero_rows):
        L_orth[zero_rows, :] = 0.0
        n_active_s = int(np.sum(s > 0.0))
        if n_active_s > 0:
            U[zero_rows, :n_active_s] = 0.0
    shared_eigs = s * s
    total_shared = float(np.sum(shared_eigs))
    if total_shared > 0.0:
        cum = np.cumsum(shared_eigs) / total_shared
        eff_dim = min(int(np.searchsorted(cum, 0.95 - 1e-12) + 1), q)
    else:
        eff_dim = 0

    inv_psi = 1.0 / psi
    Lt_inv_psi = L_orth.T * inv_psi[None, :]
    M = np.eye(q, dtype=np.float64) + Lt_inv_psi @ L_orth
    w_m, v_m = np.linalg.eigh(0.5 * (M + M.T))
    M_inv = (v_m * (1.0 / np.maximum(w_m, 1e-15))) @ v_m.T
    beta_orth = M_inv @ Lt_inv_psi
    scores = X_c @ beta_orth.T
    return L_orth, U, shared_eigs, scores, eff_dim


def _validate_fa_array(X: np.ndarray, func_name: str) -> np.ndarray:
    raw = np.asarray(X)
    if raw.dtype.kind not in ("i", "u", "f"):
        raise ValueError(f"{func_name}: X must be a real-valued numeric 2-D array; got dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"{func_name}: X must be 2-D (n_obs, n_features); got shape {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: X contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s).")
    if arr.shape[0] < 3 or arr.shape[1] < 2:
        raise ValueError(
            f"{func_name}: X requires n_obs >= 3 and n_features >= 2; got shape {arr.shape}."
        )
    return arr


def _validate_fa_n_factors(
    n_factors: Union[int, _FA_Sequence[int]],
    n_features: int,
    n_folds_int: int,
    func_name: str,
) -> Tuple[int, ...]:
    if isinstance(n_factors, (bool, np.bool_)):
        raise ValueError(f"{func_name}: n_factors must be an int >= 0 or sequence of ints; got {n_factors!r}.")
    if isinstance(n_factors, (int, np.integer)):
        cand = [int(n_factors)]
    elif isinstance(n_factors, np.ndarray):
        if n_factors.ndim != 1:
            raise ValueError(f"{func_name}: n_factors array must be 1-D; got shape {n_factors.shape}.")
        cand = n_factors.tolist()
    elif isinstance(n_factors, _FA_Sequence) and not isinstance(n_factors, (str, bytes)):
        cand = list(n_factors)
    else:
        raise ValueError(f"{func_name}: n_factors must be an int >= 0 or sequence of ints; got {n_factors!r}.")
    if not cand:
        raise ValueError(f"{func_name}: n_factors sequence must be non-empty.")
    out: List[int] = []
    seen: set[int] = set()
    for val in cand:
        if isinstance(val, (bool, np.bool_)) or not isinstance(val, (int, np.integer)):
            raise ValueError(f"{func_name}: n_factors entry must be an integer; got {val!r}.")
        qi = int(val)
        if qi < 0 or qi >= n_features:
            raise ValueError(
                f"{func_name}: n_factors entry {qi} must satisfy 0 <= q < n_features ({n_features})."
            )
        if qi not in seen:
            seen.add(qi)
            out.append(qi)
    if len(out) > 1 and n_folds_int < 2:
        raise ValueError(
            f"{func_name}: selecting among multiple n_factors candidates requires n_folds >= 2."
        )
    return tuple(sorted(out))


def _validate_fa_groups(
    groups: Optional[np.ndarray], n_obs: int, n_folds_int: int, func_name: str
) -> Optional[np.ndarray]:
    if groups is None:
        return None
    g_raw = np.asarray(groups)
    if g_raw.ndim != 1 or g_raw.shape[0] != n_obs:
        raise ValueError(f"{func_name}: groups must be 1-D of length n_obs={n_obs}; got shape {g_raw.shape}.")
    if g_raw.dtype == np.bool_ or np.iscomplexobj(g_raw):
        raise ValueError(f"{func_name}: groups must hold discrete real/string labels; got dtype {g_raw.dtype}.")
    if np.issubdtype(g_raw.dtype, np.floating) and not np.all(np.isfinite(g_raw)):
        raise ValueError(f"{func_name}: groups contains non-finite value(s).")
    if g_raw.dtype == object:
        for item in g_raw:
            norm = item.item() if isinstance(item, np.generic) else item
            if norm is None or isinstance(norm, (bool, complex)):
                raise ValueError(f"{func_name}: groups contains invalid label {item!r}.")
            try:
                hash(norm)
            except TypeError:
                raise ValueError(f"{func_name}: groups contains unhashable label {item!r}.") from None
            if isinstance(norm, float) and not np.isfinite(norm):
                raise ValueError(f"{func_name}: groups contains non-finite value(s).")
    label_map: Dict[Any, int] = {}
    encoded = np.empty(n_obs, dtype=np.int64)
    is_obj = g_raw.dtype == object
    for idx, raw_item in enumerate(g_raw.tolist()):
        item = raw_item.item() if isinstance(raw_item, np.generic) else raw_item
        key = (type(item).__name__, item) if is_obj else item
        if key not in label_map:
            label_map[key] = len(label_map)
        encoded[idx] = label_map[key]
    if n_folds_int >= 2 and len(label_map) < n_folds_int:
        raise ValueError(
            f"{func_name}: groups has only {len(label_map)} unique group(s), fewer than n_folds={n_folds_int}."
        )
    return encoded


def _make_fa_folds(
    n_obs: int, n_folds: int, group_ids: Optional[np.ndarray], gen: np.random.Generator
) -> List[Tuple[np.ndarray, np.ndarray]]:
    if group_ids is None:
        buckets = np.array_split(gen.permutation(n_obs), n_folds)
    else:
        g_buckets = np.array_split(gen.permutation(np.unique(group_ids)), n_folds)
        buckets = [np.flatnonzero(np.isin(group_ids, gb)) for gb in g_buckets]
    folds: List[Tuple[np.ndarray, np.ndarray]] = []
    for k in range(n_folds):
        val = np.sort(buckets[k])
        tr = np.sort(np.concatenate([buckets[j] for j in range(n_folds) if j != k]))
        folds.append((tr, val))
    return folds


def _eval_fa_cv(
    arr: np.ndarray,
    cand_dims: Tuple[int, ...],
    folds: List[Tuple[np.ndarray, np.ndarray]],
    max_iter: int,
    tol: float,
    min_private_var: float,
) -> Tuple[Dict[int, float], Dict[int, float], int, int]:
    """Evaluate exact out-of-fold Gaussian log-likelihood per candidate dimensionality."""
    cv_totals: Dict[int, float] = {}
    cv_sems: Dict[int, float] = {}
    n_folds = len(folds)
    fold_sizes = np.array([float(va_idx.size) for _, va_idx in folds], dtype=np.float64)
    n_total = float(np.sum(fold_sizes))
    weights = fold_sizes / n_total
    w_sq_sum = float(np.sum(weights * weights))
    w_denom = 1.0 - w_sq_sum
    weighted_means: Dict[int, float] = {}

    if any(tr_idx.size < 2 for tr_idx, _ in folds):
        warnings.warn(
            "factor_analysis: an outer training fold has fewer than 2 observations; "
            "training covariance is zero on that fold.",
            UserWarning,
            stacklevel=3,
        )

    for q in cand_dims:
        total_ll = 0.0
        per_fold_mean = np.empty(n_folds, dtype=np.float64)
        for k, (tr_idx, va_idx) in enumerate(folds):
            X_tr, X_va = arr[tr_idx], arr[va_idx]
            mu_tr = np.mean(X_tr, axis=0)
            X_tr_c = X_tr - mu_tr
            X_va_c = X_va - mu_tr
            const_tr = np.asarray(_is_constant(X_tr, axis=0), dtype=bool)
            if np.any(const_tr):
                X_tr_c[:, const_tr] = 0.0
                for j in np.flatnonzero(const_tr):
                    if np.all(X_va[:, j] == X_tr[0, j]):
                        X_va_c[:, j] = 0.0
            L_tr, psi_tr, _, _, _, _ = _fit_fa_em(
                X_tr_c, q, max_iter, tol, min_private_var
            )
            S_va = (X_va_c.T @ X_va_c) / float(X_va.shape[0])
            ll_k = _fa_log_likelihood_from_cov(S_va, X_va.shape[0], L_tr, psi_tr)
            total_ll += ll_k
            per_fold_mean[k] = ll_k / float(X_va.shape[0])
        cv_totals[q] = float(total_ll)
        w_mean = float(total_ll / n_total)
        weighted_means[q] = w_mean
        if n_folds >= 2 and w_denom > 1e-12:
            w_var = float(np.sum(weights * (per_fold_mean - w_mean) ** 2) / w_denom)
            cv_sems[q] = float(np.sqrt(max(w_var, 0.0) * w_sq_sum))
        else:
            cv_sems[q] = float("nan")

    best_q = max(cand_dims, key=lambda q: weighted_means[q])
    best_sem = cv_sems[best_q]
    threshold = weighted_means[best_q] - (best_sem if np.isfinite(best_sem) else 0.0)
    one_se_q = min((q for q in cand_dims if weighted_means[q] >= threshold), default=best_q)
    return cv_totals, cv_sems, int(best_q), int(one_se_q)


def _validate_fa_float(val: Any, name: str, *, strict_pos: bool, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_, str, bytes)):
        raise ValueError(f"{func_name}: {name} must be a finite float; got {val!r}.")
    try:
        fv = float(val)
    except (TypeError, ValueError):
        raise ValueError(f"{func_name}: {name} must be a finite float; got {val!r}.") from None
    if not np.isfinite(fv) or (fv <= 0.0 if strict_pos else fv < 0.0):
        raise ValueError(f"{func_name}: {name} out of valid range; got {val!r}.")
    return fv


def factor_analysis(
    X: np.ndarray,
    *,
    n_factors: Union[int, _FA_Sequence[int]],
    n_folds: int = 5,
    groups: Optional[np.ndarray] = None,
    max_iter: int = 200,
    tol: float = 1e-6,
    min_private_var: float = 1e-6,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> FactorAnalysisResult:
    """Decompose population covariance into shared latent factors and private noise via EM.

    Fits the Gaussian Factor Analysis model
    :math:`x_i = \\mu + L z_i + \\varepsilon_i` with
    :math:`z_i \\sim \\mathcal{N}(0, I_q)` and diagonal private noise
    :math:`\\varepsilon_i \\sim \\mathcal{N}(0, \\Psi)` using exact Woodbury EM
    (Rubin & Thayer, 1982; Yu et al., 2009). Unlike PCA, private variance
    :math:`\\Psi` is modeled explicitly per neuron or channel, isolating true
    shared co-fluctuation dimensionality :math:`L L^\\top`. When ``n_factors``
    is a sequence of candidate dimensionalities, ``n_folds >= 2`` selects
    ``n_factors`` by held-out Gaussian log-likelihood (K-fold or grouped CV).

    Args:
        X: Real-valued population activity matrix, shape
            ``(n_obs, n_features)`` with ``n_obs >= 3`` and ``n_features >= 2``.
        n_factors: Non-negative integer latent dimensionality
            (``0 <= q < n_features``) or a sequence of candidate integers for
            cross-validated selection. Note: above the Ledermann identifiability
            bound ``0.5 * ((p - q)**2 - (p + q)) < 0``, loadings and private
            variances are not uniquely identifiable even up to rotation.
        n_folds: Number of CV folds (``0`` to skip CV, or ``>= 2``).
        groups: Optional 1-D group labels of length ``n_obs`` (e.g., trial or
            block IDs) for leak-free grouped K-fold CV.
        max_iter: Maximum EM iterations per fit (default ``200``).
        tol: Relative log-likelihood convergence tolerance (default ``1e-6``).
        min_private_var: Relative Heywood-case private variance floor scaled by
            the median positive feature variance (default ``1e-6``).
        rng: Random number generator or integer seed for CV fold splits.
        signal_class: Signal-class identifier (e.g., ``"spikes"``, ``"lfp"``,
            ``"generic"``); mixed spike/LFP strings are refused.

    Returns:
        :class:`FactorAnalysisResult` with orthonormalized ``loadings``,
        ``shared_basis``, ``private_variances``, ``shared_variance_fraction``,
        ``effective_shared_dim``, posterior ``scores``, and optional CV
        log-likelihood curve.

    Raises:
        TypeError: On invalid ``rng``.
        ValueError: On non-finite, boolean, complex, or invalid shapes,
            out-of-range ``n_factors``, invalid ``n_folds``/``groups``, or
            invalid solver parameters (``max_iter < 1``, ``tol < 0``, or
            ``min_private_var <= 0``).

    References:
        - Rubin, D. B., & Thayer, D. T. (1982). EM algorithms for ML factor
          analysis. *Psychometrika* 47(1), 69-76. doi:10.1007/BF02293851
        - Yu, B. M., Cunningham, J. P., Santhanam, G., Ryu, S. I., Shenoy,
          K. V., & Sahani, M. (2009). Gaussian-process factor analysis for
          low-dimensional single-trial analysis of neural population activity.
          *Journal of Neurophysiology* 102(1), 614-635.
          doi:10.1152/jn.90941.2008
    """
    func_name = "factor_analysis"
    _check_signal_class(func_name, signal_class, 1)
    arr = _validate_fa_array(X, func_name)
    n_obs, n_features = arr.shape

    if isinstance(n_folds, (bool, np.bool_)) or not isinstance(n_folds, (int, np.integer)) or int(n_folds) < 0:
        raise ValueError(f"{func_name}: n_folds must be 0 or an integer >= 2; got {n_folds!r}.")
    n_folds_int = int(n_folds)
    if n_folds_int == 1 or n_folds_int > n_obs:
        raise ValueError(f"{func_name}: n_folds ({n_folds_int}) must be 0 or in [2, n_obs={n_obs}].")

    if isinstance(max_iter, (bool, np.bool_)) or not isinstance(max_iter, (int, np.integer)) or int(max_iter) < 1:
        raise ValueError(f"{func_name}: max_iter must be an integer >= 1; got {max_iter!r}.")
    max_iter_int = int(max_iter)

    tol_val = _validate_fa_float(tol, "tol", strict_pos=False, func_name=func_name)
    min_priv_val = _validate_fa_float(min_private_var, "min_private_var", strict_pos=True, func_name=func_name)
    cand_dims = _validate_fa_n_factors(n_factors, n_features, n_folds_int, func_name)
    group_ids = _validate_fa_groups(groups, n_obs, n_folds_int, func_name)
    gen, seed_entropy = recorded_rng(rng, func_name)

    cv_totals: Optional[Dict[int, float]] = None
    cv_sems: Optional[Dict[int, float]] = None
    one_se_q: Optional[int] = None

    if n_folds_int >= 2:
        folds = _make_fa_folds(n_obs, n_folds_int, group_ids, gen)
        cv_totals, cv_sems, best_q, one_se_q = _eval_fa_cv(
            arr, cand_dims, folds, max_iter_int, tol_val, min_priv_val
        )
    else:
        best_q = cand_dims[0]

    mu_all = np.mean(arr, axis=0)
    X_c = arr - mu_all
    const_cols = np.asarray(_is_constant(arr, axis=0), dtype=bool)
    if np.any(const_cols):
        X_c[:, const_cols] = 0.0

    L_raw, psi, ll_full, converged, n_iter, psi_floor = _fit_fa_em(
        X_c, best_q, max_iter_int, tol_val, min_priv_val
    )
    L_orth, U_shared, shared_eigs, scores, eff_dim = _canonicalize_fa_loadings(X_c, L_raw, psi)

    shared_vars = np.sum(L_orth * L_orth, axis=1)
    total_vars = shared_vars + psi
    shared_frac = np.divide(shared_vars, total_vars, out=np.zeros_like(shared_vars), where=total_vars > 0.0)
    total_var_sum = float(np.sum(total_vars))
    overall_shared_frac = float(np.sum(shared_vars) / total_var_sum) if total_var_sum > 0.0 else 0.0

    diagnostics: Dict[str, Any] = {
        "one_se_n_factors": one_se_q,
        "overall_shared_variance_fraction": overall_shared_frac,
        "psi_floor": float(psi_floor),
        "n_heywood_floored": int(np.sum((~const_cols) & (psi <= psi_floor * (1.0 + 1e-9)))),
        "n_constant_features": int(np.sum(const_cols)),
    }
    params: Dict[str, Any] = {
        "candidate_n_factors": list(cand_dims),
        "n_folds": n_folds_int,
        "grouped": bool(group_ids is not None and n_folds_int >= 2),
        "max_iter": max_iter_int,
        "tol": tol_val,
        "min_private_var": min_priv_val,
        "scheme": (
            ("grouped_kfold_cv" if group_ids is not None else "kfold_cv")
            if n_folds_int >= 2
            else "none"
        ),
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return FactorAnalysisResult(
        n_factors=best_q,
        loadings=L_orth,
        shared_basis=U_shared,
        private_variances=psi,
        shared_variances=shared_vars,
        shared_variance_fraction=shared_frac,
        shared_eigenvalues=shared_eigs,
        effective_shared_dim=eff_dim,
        mean=mu_all,
        scores=scores,
        log_likelihood=float(ll_full),
        cv_log_likelihood_by_dim=cv_totals,
        cv_log_likelihood_sem_by_dim=cv_sems,
        converged=bool(converged),
        n_iter=int(n_iter),
        seed_entropy=int(seed_entropy),
        n_obs=n_obs,
        n_features=n_features,
        params=params,
        diagnostics=diagnostics,
    )


@dataclass
class SubspaceAlignmentResult(DictAccessMixin):
    """Result of :func:`subspace_alignment`.

    Attributes:
        alignment_index: Symmetric alignment index in ``[0, 1]``:
            ``0.5 * (alignment_a_to_b + alignment_b_to_a)`` in ``"data"`` mode,
            or ``mean_cos_sq`` in ``"basis"`` mode.
        alignment_a_to_b: Elsayed et al. (2016) directional alignment index
            :math:`\\mathrm{tr}(U_A^\\top C_B U_A) / \\sum_{i=1}^d \\lambda_i(C_B)`
            (or ``mean_cos_sq`` in ``"basis"`` mode).
        alignment_b_to_a: Reverse directional alignment index
            :math:`\\mathrm{tr}(U_B^\\top C_A U_B) / \\sum_{i=1}^d \\lambda_i(C_A)`
            (or ``mean_cos_sq`` in ``"basis"`` mode).
        principal_angles_rad: Ascending principal angles
            :math:`0 \\le \\theta_1 \\le \\dots \\le \\theta_k \\le \\pi/2`
            in radians (Björck & Golub, 1973), shape ``(k,)``.
        principal_angles_deg: Ascending principal angles in degrees,
            shape ``(k,)``.
        grassmann_distance: Geodesic Grassmann distance
            :math:`\\sqrt{\\sum_i \\theta_i^2}` in radians.
        mean_cos_sq: Mean squared cosine of principal angles
            :math:`(1/k) \\sum_i \\cos^2 \\theta_i \\in [0, 1]`.
        basis_a: Orthonormal basis for subspace ``A``, shape
            ``(n_features, d_a)``.
        basis_b: Orthonormal basis for subspace ``B``, shape
            ``(n_features, d_b)``.
        p_value_aligned: Upper-tail Phipson-Smyth p-value testing whether
            ``alignment_index`` exceeds covariance-matched (``"data"``) or
            Haar-random (``"basis"``) subspaces when ``n_surrogates > 0``,
            else ``None``.
        p_value_orthogonal: Lower-tail Phipson-Smyth p-value testing whether
            ``alignment_index`` is smaller (more orthogonal) than null
            subspaces when ``n_surrogates > 0``, else ``None``.
        surrogate_alignment_mean: Mean null alignment index when
            ``n_surrogates > 0``, else ``None``.
        surrogate_alignment_std: SD of null alignment index when
            ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing null surrogates via ``rng=``.
        n_features: Ambient feature dimensionality.
        n_dims_a: Subspace dimensionality of ``A``.
        n_dims_b: Subspace dimensionality of ``B``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Null scheme and rank/variance diagnostics.
    """

    alignment_index: float
    alignment_a_to_b: float
    alignment_b_to_a: float
    principal_angles_rad: np.ndarray
    principal_angles_deg: np.ndarray
    grassmann_distance: float
    mean_cos_sq: float
    basis_a: np.ndarray
    basis_b: np.ndarray
    p_value_aligned: Optional[float]
    p_value_orthogonal: Optional[float]
    surrogate_alignment_mean: Optional[float]
    surrogate_alignment_std: Optional[float]
    seed_entropy: int
    n_features: int
    n_dims_a: int
    n_dims_b: int
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alignment_index": float(self.alignment_index),
            "alignment_a_to_b": float(self.alignment_a_to_b),
            "alignment_b_to_a": float(self.alignment_b_to_a),
            "principal_angles_rad": self.principal_angles_rad.tolist(),
            "principal_angles_deg": self.principal_angles_deg.tolist(),
            "grassmann_distance": float(self.grassmann_distance),
            "mean_cos_sq": float(self.mean_cos_sq),
            "basis_a": self.basis_a.tolist(),
            "basis_b": self.basis_b.tolist(),
            "p_value_aligned": None if self.p_value_aligned is None else float(self.p_value_aligned),
            "p_value_orthogonal": None if self.p_value_orthogonal is None else float(self.p_value_orthogonal),
            "surrogate_alignment_mean": (
                None if self.surrogate_alignment_mean is None else float(self.surrogate_alignment_mean)
            ),
            "surrogate_alignment_std": (
                None if self.surrogate_alignment_std is None else float(self.surrogate_alignment_std)
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_features": int(self.n_features),
            "n_dims_a": int(self.n_dims_a),
            "n_dims_b": int(self.n_dims_b),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _bjorck_golub_principal_angles(U_a: np.ndarray, U_b: np.ndarray) -> np.ndarray:
    """Compute ascending principal angles in [0, pi/2] to full precision (Björck & Golub, 1973)."""
    if U_a.shape[1] > U_b.shape[1]:
        U_small, U_big = U_b, U_a
    else:
        U_small, U_big = U_a, U_b
    cos_vals = np.clip(np.linalg.svd(U_small.T @ U_big, compute_uv=False), 0.0, 1.0)
    sin_vals = np.sort(
        np.clip(np.linalg.svd(U_small - U_big @ (U_big.T @ U_small), compute_uv=False), 0.0, 1.0)
    )
    thresh = 1.0 / np.sqrt(2.0)
    angles = np.where(cos_vals > thresh, np.arcsin(sin_vals), np.arccos(cos_vals))
    return np.sort(np.clip(angles, 0.0, 0.5 * np.pi))


def _orthonormalize_basis(M: np.ndarray, name: str, func_name: str) -> np.ndarray:
    """Orthonormalize columns of M via QR, refusing rank-deficient basis matrices."""
    s = np.linalg.svd(M, compute_uv=False)
    if s.size == 0 or s[0] <= 0.0 or s[-1] <= 1e-10 * s[0]:
        raise ValueError(
            f"{func_name}: {name} basis columns are linearly dependent or zero (rank-deficient)."
        )
    Q, R = np.linalg.qr(M, mode="reduced")
    signs = np.where(np.diag(R) >= 0.0, 1.0, -1.0)
    return Q * signs[None, :]


def _random_haar_basis(p: int, d: int, gen: np.random.Generator) -> np.ndarray:
    """Draw a Haar-uniform random orthonormal basis (p, d) via Mezzadri QR."""
    G = gen.standard_normal((p, d))
    Q, R = np.linalg.qr(G, mode="reduced")
    signs = np.where(np.diag(R) >= 0.0, 1.0, -1.0)
    return Q * signs[None, :]


def _validate_subspace_input(arr_in: np.ndarray, name: str, func_name: str) -> np.ndarray:
    raw = np.asarray(arr_in)
    if raw.dtype.kind not in ("i", "u", "f"):
        raise ValueError(f"{func_name}: {name} must be a real-valued numeric 2-D array; got dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"{func_name}: {name} must be 2-D; got shape {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: {name} contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s).")
    return arr


def _alignment_data_null(
    C_a: np.ndarray,
    C_b: np.ndarray,
    C_pool: np.ndarray,
    denom_a: float,
    denom_b: float,
    d: int,
    n_surr: int,
    gen: np.random.Generator,
) -> Tuple[Optional[np.ndarray], bool]:
    """Elsayed et al. (2016) covariance-matched random subspace null."""
    w_p, v_p = np.linalg.eigh(0.5 * (C_pool + C_pool.T))
    w_max = float(w_p[-1]) if w_p.size > 0 else 0.0
    eff_rank = int(np.sum(w_p > 1e-12 * w_max)) if w_max > 0.0 else 0
    if eff_rank < d or denom_a <= 0.0 or denom_b <= 0.0:
        return None, True
    C_half = (v_p * np.sqrt(np.maximum(w_p, 0.0))[None, :]) @ v_p.T
    p = C_pool.shape[0]
    surr = np.empty(n_surr, dtype=np.float64)
    for b in range(n_surr):
        Q1, _ = np.linalg.qr(C_half @ gen.standard_normal((p, d)), mode="reduced")
        Q2, _ = np.linalg.qr(C_half @ gen.standard_normal((p, d)), mode="reduced")
        a_1b = float(np.clip(np.sum(Q1 * (C_b @ Q1)) / denom_b, 0.0, 1.0))
        a_2a = float(np.clip(np.sum(Q2 * (C_a @ Q2)) / denom_a, 0.0, 1.0))
        surr[b] = 0.5 * (a_1b + a_2a)
    return surr, False


def _score_alignment_surrogates(
    obs: float, surr: Optional[np.ndarray]
) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float]]:
    if surr is None:
        return float("nan"), float("nan"), float("nan"), float("nan")
    finite = surr[np.isfinite(surr)]
    if finite.size == 0 or not np.isfinite(obs):
        return float("nan"), float("nan"), float("nan"), float("nan")
    n_ge = _count_at_least_as_extreme(finite, obs, "greater")
    n_le = _count_at_least_as_extreme(finite, obs, "less")
    p_hi = float(_p_from_count(n_ge, int(finite.size), "greater"))
    p_lo = float(_p_from_count(n_le, int(finite.size), "less"))
    return p_hi, p_lo, float(np.mean(finite)), float(np.std(finite, ddof=0))


def _subspace_alignment_data_mode(
    arr_a: np.ndarray,
    arr_b: np.ndarray,
    n_dims: Optional[int],
    n_surr: int,
    gen: np.random.Generator,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray, float, float, float, Optional[np.ndarray], bool, bool]:
    if arr_a.shape[1] != arr_b.shape[1]:
        raise ValueError(
            f"{func_name}: A has {arr_a.shape[1]} features but B has {arr_b.shape[1]}; must match."
        )
    n_a, p = arr_a.shape
    n_b = arr_b.shape[0]
    if p < 2 or n_a < 2 or n_b < 2:
        raise ValueError(
            f"{func_name}: 'data' mode requires n_features >= 2 and >= 2 observations per matrix."
        )
    max_d = min(p, n_a - 1, n_b - 1)
    if n_dims is None:
        d = min(6, max_d)
    else:
        if isinstance(n_dims, (bool, np.bool_)) or not isinstance(n_dims, (int, np.integer)):
            raise ValueError(f"{func_name}: n_dims must be a positive integer; got {n_dims!r}.")
        d = int(n_dims)
        if d < 1 or d > max_d:
            raise ValueError(f"{func_name}: n_dims ({d}) must be in [1, {max_d}].")

    Ac = arr_a - np.mean(arr_a, axis=0)
    Bc = arr_b - np.mean(arr_b, axis=0)
    Ac[:, np.asarray(_is_constant(arr_a, axis=0), dtype=bool)] = 0.0
    Bc[:, np.asarray(_is_constant(arr_b, axis=0), dtype=bool)] = 0.0

    C_a = (Ac.T @ Ac) / float(n_a - 1)
    C_b = (Bc.T @ Bc) / float(n_b - 1)
    w_a, v_a = np.linalg.eigh(0.5 * (C_a + C_a.T))
    w_b, v_b = np.linalg.eigh(0.5 * (C_b + C_b.T))
    ord_a = np.argsort(w_a)[::-1]
    ord_b = np.argsort(w_b)[::-1]
    U_a = v_a[:, ord_a[:d]]
    U_b = v_b[:, ord_b[:d]]

    wa_max = float(w_a[ord_a[0]]) if w_a.size > 0 else 0.0
    wb_max = float(w_b[ord_b[0]]) if w_b.size > 0 else 0.0
    eff_rank_a = int(np.sum(w_a > 1e-12 * wa_max)) if wa_max > 0.0 else 0
    eff_rank_b = int(np.sum(w_b > 1e-12 * wb_max)) if wb_max > 0.0 else 0
    data_rank_def = (eff_rank_a < d) or (eff_rank_b < d)

    denom_a = float(np.sum(np.maximum(w_a[ord_a[:d]], 0.0)))
    denom_b = float(np.sum(np.maximum(w_b[ord_b[:d]], 0.0)))
    if data_rank_def or denom_a <= 0.0 or denom_b <= 0.0:
        return U_a, U_b, float("nan"), float("nan"), float("nan"), None, False, True

    align_ab = float(np.clip(np.sum(U_a * (C_b @ U_a)) / denom_b, 0.0, 1.0))
    align_ba = float(np.clip(np.sum(U_b * (C_a @ U_b)) / denom_a, 0.0, 1.0))
    align_sym = 0.5 * (align_ab + align_ba)
    surr_vals: Optional[np.ndarray] = None
    pool_rank_def = False
    if n_surr > 0:
        C_pool = ((n_a - 1) * C_a + (n_b - 1) * C_b) / float(n_a + n_b - 2)
        surr_vals, pool_rank_def = _alignment_data_null(
            C_a, C_b, C_pool, denom_a, denom_b, d, n_surr, gen
        )
    return U_a, U_b, align_ab, align_ba, align_sym, surr_vals, pool_rank_def, False


def subspace_alignment(
    A: np.ndarray,
    B: np.ndarray,
    *,
    n_dims: Optional[int] = None,
    input_mode: str = "data",
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> SubspaceAlignmentResult:
    """Measure geometric alignment and orthogonality between two neural subspaces.

    Computes exact Björck & Golub (1973) principal angles
    :math:`0 \\le \\theta_1 \\le \\dots \\le \\theta_k \\le \\pi/2`, geodesic
    Grassmann distance, mean squared cosine, and (in ``input_mode="data"``)
    the Elsayed et al. (2016) covariance-weighted alignment index
    :math:`A_{A \\to B} = \\mathrm{tr}(U_A^\\top C_B U_A) / \\sum_{i=1}^d \\lambda_i(C_B)`
    together with upper-tail (alignment) and lower-tail (orthogonality)
    Phipson-Smyth p-values against covariance-matched (``"data"``) or
    Haar-uniform (``"basis"``) random subspaces.

    Args:
        A: When ``input_mode="data"``, observation matrix of shape
            ``(n_obs_a, n_features)``; when ``input_mode="basis"``, full-rank
            basis matrix of shape ``(n_features, d_a)``.
        B: When ``input_mode="data"``, observation matrix of shape
            ``(n_obs_b, n_features)``; when ``input_mode="basis"``, full-rank
            basis matrix of shape ``(n_features, d_b)``.
        n_dims: Subspace dimensionality ``d`` to extract via PCA when
            ``input_mode="data"`` (default ``min(6, n_features, n_obs_a - 1,
            n_obs_b - 1)``). Must be ``None`` when ``input_mode="basis"``.
        input_mode: Explicit input representation: ``"data"`` (default) or
            ``"basis"``.
        n_surrogates: Required keyword-only non-negative integer number of
            random-subspace null draws (``0`` skips null p-values).
        rng: Random number generator or integer seed for null draws.
        signal_class: Signal-class identifier (e.g., ``"spikes"``, ``"lfp"``,
            ``"generic"``); mixed spike/LFP strings are refused.

    Returns:
        :class:`SubspaceAlignmentResult` with alignment indices, principal
        angles, Grassmann distance, orthonormal bases, and optional alignment /
        orthogonality p-values.

    Raises:
        TypeError: On omitted ``n_surrogates`` or invalid ``rng``.
        ValueError: On non-finite, boolean, complex, shape-mismatched, or
            rank-deficient inputs, invalid ``input_mode``, ``n_dims``, or
            ``n_surrogates``.

    References:
        - Björck, Å., & Golub, G. H. (1973). Numerical methods for computing
          angles between linear subspaces. *Mathematics of Computation*
          27(123), 579-594. doi:10.1090/S0025-5718-1973-0348991-3
        - Elsayed, G. F., Lara, A. H., Kaufman, M. T., Churchland, M. M., &
          Cunningham, J. P. (2016). Reorganization between preparatory and
          movement population responses in motor cortex. *Nature
          Communications* 7, 13239. doi:10.1038/ncomms13239
        - Phipson, B., & Smyth, G. K. (2010). Permutation p-values should
          never be zero: calculating exact p-values when permutations are
          randomly drawn. *Statistical Applications in Genetics and Molecular
          Biology* 9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "subspace_alignment"
    _check_signal_class(func_name, signal_class, 1)

    if input_mode not in ("data", "basis"):
        raise ValueError(f"{func_name}: input_mode must be 'data' or 'basis'; got {input_mode!r}.")
    if isinstance(n_surrogates, (bool, np.bool_)) or not isinstance(n_surrogates, (int, np.integer)) or int(n_surrogates) < 0:
        raise ValueError(f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}.")
    n_surr = int(n_surrogates)

    arr_a = _validate_subspace_input(A, "A", func_name)
    arr_b = _validate_subspace_input(B, "B", func_name)
    gen, seed_entropy = recorded_rng(rng, func_name)

    pool_rank_deficient = False
    data_rank_deficient = False
    p_hi: Optional[float] = None
    p_lo: Optional[float] = None
    surr_mean: Optional[float] = None
    surr_std: Optional[float] = None

    if input_mode == "data":
        U_a, U_b, align_ab, align_ba, align_sym, surr_vals, pool_rank_deficient, data_rank_deficient = (
            _subspace_alignment_data_mode(arr_a, arr_b, n_dims, n_surr, gen, func_name)
        )
        p = arr_a.shape[1]
        d_a = d_b = U_a.shape[1]
        surr_scheme = "covariance_matched_random_subspace"
        if n_surr > 0:
            p_hi, p_lo, surr_mean, surr_std = _score_alignment_surrogates(align_sym, surr_vals)
    else:
        if n_dims is not None:
            raise ValueError(f"{func_name}: n_dims must be None when input_mode='basis'; got {n_dims!r}.")
        if arr_a.shape[0] != arr_b.shape[0]:
            raise ValueError(
                f"{func_name}: A has {arr_a.shape[0]} ambient features but B has {arr_b.shape[0]}; must match."
            )
        p, d_a = arr_a.shape
        d_b = arr_b.shape[1]
        if p < 2 or d_a < 1 or d_b < 1 or d_a > p or d_b > p:
            raise ValueError(
                f"{func_name}: 'basis' mode requires n_features >= 2 and 1 <= d <= n_features."
            )
        U_a = _orthonormalize_basis(arr_a, "A", func_name)
        U_b = _orthonormalize_basis(arr_b, "B", func_name)
        surr_scheme = "haar_random_subspace"

    if data_rank_deficient:
        k_min = min(d_a, d_b)
        angles_rad = np.full(k_min, np.nan, dtype=np.float64)
        angles_deg = np.full(k_min, np.nan, dtype=np.float64)
        grassmann = float("nan")
        mean_cos_sq = float("nan")
    else:
        angles_rad = _bjorck_golub_principal_angles(U_a, U_b)
        angles_deg = np.degrees(angles_rad)
        grassmann = float(np.sqrt(np.sum(angles_rad * angles_rad)))
        mean_cos_sq = float(np.mean(np.cos(angles_rad) ** 2))

    if input_mode == "basis":
        align_ab = align_ba = align_sym = mean_cos_sq
        if n_surr > 0:
            k_min = min(d_a, d_b)
            surr_vals = np.empty(n_surr, dtype=np.float64)
            for b in range(n_surr):
                Q1 = _random_haar_basis(p, d_a, gen)
                Q2 = _random_haar_basis(p, d_b, gen)
                surr_vals[b] = float(np.sum((Q1.T @ Q2) ** 2) / float(k_min))
            p_hi, p_lo, surr_mean, surr_std = _score_alignment_surrogates(align_sym, surr_vals)

    diagnostics: Dict[str, Any] = {
        "pool_rank_deficient": bool(pool_rank_deficient),
        "data_rank_deficient": bool(data_rank_deficient),
        "n_principal_angles": int(angles_rad.size),
    }
    params: Dict[str, Any] = {
        "input_mode": input_mode,
        "n_dims_a": int(d_a),
        "n_dims_b": int(d_b),
        "n_surrogates": n_surr,
        "surrogate_scheme": surr_scheme if n_surr > 0 else "none",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return SubspaceAlignmentResult(
        alignment_index=float(align_sym),
        alignment_a_to_b=float(align_ab),
        alignment_b_to_a=float(align_ba),
        principal_angles_rad=angles_rad,
        principal_angles_deg=angles_deg,
        grassmann_distance=grassmann,
        mean_cos_sq=mean_cos_sq,
        basis_a=U_a,
        basis_b=U_b,
        p_value_aligned=p_hi,
        p_value_orthogonal=p_lo,
        surrogate_alignment_mean=surr_mean,
        surrogate_alignment_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_features=int(p),
        n_dims_a=int(d_a),
        n_dims_b=int(d_b),
        params=params,
        diagnostics=diagnostics,
    )


@dataclass
class CrossValidatedPCAResult(DictAccessMixin):
    r"""Result of :func:`cross_validated_pca`.

    Supports both attribute access (``res.shared_variance``) and
    dictionary-style access (``res["shared_variance"]``).

    Attributes:
        shared_variance: 1-D array of cross-validated shared-variance estimates
            per principal component, shape ``(n_components,)``, in squared input
            units. Entries can be negative in noise-dominated tail dimensions;
            raw squared variances saturate to ``±inf`` or ``0.0`` outside
            float64 squared range (``~[1.5e-154, 1.34e154]``) while preserving
            exact zeros.
        total_variance: 1-D array of standard in-sample PCA variances per
            component (averaged across halves when ``symmetrize=True``), shape
            ``(n_components,)``.
        shared_variance_ratio: 1-D array ``shared_variance / sum(total_variance_all)``,
            shape ``(n_components,)`` (strictly scale-invariant). Sums to
            ``signal_variance_fraction`` when ``n_components == min(dof, P)``
            (up to singular-value truncation below ``1e-13 * s_max``).
        signal_variance_fraction: Basis-independent ratio
            ``tr(X1_c^T X2_c) / total_variance_all`` estimating the fraction of
            total response variance shared across independent repeats (``1.0``
            for noiseless identical repeats, expected ``0.0`` under independent
            zero-mean noise).
        participation_ratio: Effective dimensionality ``(sum v)^2 / sum(v^2)``
            computed over strictly positive ``shared_variance`` entries among
            the retained ``n_components`` (capped at ``n_components`` if
            truncated; ``NaN`` if no entry is positive).
        raw_participation_ratio: Standard biased in-sample PCA participation
            ratio computed from the retained ``n_components`` entries of
            ``total_variance``.
        power_law_exponent: Fitted decay exponent :math:`\alpha` from unweighted
            OLS of :math:`\log_{10}(\hat{\sigma}^2_{\mathrm{shared}, k})`
            against :math:`\log_{10}(k)` over positive individual integer ranks
            in ``fit_range`` (positive for decaying spectra; ``NaN`` if fewer
            than 3 positive components fall in ``fit_range``).
        power_law_intercept: Log10 intercept of the power-law fit at rank 1.
        power_law_r2: Coefficient of determination :math:`R^2` of the log-log
            power-law fit in ``[0, 1]`` (``NaN`` if fewer than 3 positive
            components or if fitted log-variances are constant).
        n_fit_components: Number of strictly positive components inside
            ``fit_range`` used for the power-law fit.
        components: Orthonormal right singular vectors ``V1^T`` of shape
            ``(n_components, n_features)`` when ``symmetrize=False`` and
            ``is_degenerate=False`` (if ``x1`` has rank ``r < n_components``,
            rows ``r:`` are arbitrary null-space vectors with zero
            ``shared_variance``), or ``None`` when ``symmetrize=True`` or
            ``is_degenerate=True``.
        n_stimuli: Number of matched stimuli / conditions ``N``.
        n_features: Number of features / neurons ``P``.
        n_components: Number of evaluated components ``K``.
        is_degenerate: ``True`` if both repeat halves are identically zero or
            constant across stimuli within numerical tolerance, or if
            ``symmetrize=False`` and ``x1`` is zero/constant so its principal
            axes are undefined.
        params: Recorded call parameters.
    """

    shared_variance: np.ndarray
    total_variance: np.ndarray
    shared_variance_ratio: np.ndarray
    signal_variance_fraction: float
    participation_ratio: float
    raw_participation_ratio: float
    power_law_exponent: float
    power_law_intercept: float
    power_law_r2: float
    n_fit_components: int
    components: Optional[np.ndarray]
    n_stimuli: int
    n_features: int
    n_components: int
    is_degenerate: bool
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "shared_variance": self.shared_variance.tolist(),
            "total_variance": self.total_variance.tolist(),
            "shared_variance_ratio": self.shared_variance_ratio.tolist(),
            "signal_variance_fraction": float(self.signal_variance_fraction),
            "participation_ratio": float(self.participation_ratio),
            "raw_participation_ratio": float(self.raw_participation_ratio),
            "power_law_exponent": float(self.power_law_exponent),
            "power_law_intercept": float(self.power_law_intercept),
            "power_law_r2": float(self.power_law_r2),
            "n_fit_components": int(self.n_fit_components),
            "components": None if self.components is None else self.components.tolist(),
            "n_stimuli": int(self.n_stimuli),
            "n_features": int(self.n_features),
            "n_components": int(self.n_components),
            "is_degenerate": bool(self.is_degenerate),
            "params": {
                k: (list(v) if isinstance(v, (list, tuple)) else v)
                for k, v in self.params.items()
            },
        }


def cross_validated_pca(
    x1: Any,
    x2: Any,
    *,
    n_components: Optional[int] = None,
    center: bool = True,
    symmetrize: bool = True,
    fit_range: Optional[Tuple[int, int]] = None,
    signal_class: Any = _OMITTED,
) -> CrossValidatedPCAResult:
    r"""Estimate the cross-validated shared-variance eigenspectrum across independent repeats.

    Standard PCA overestimates high-rank population dimensionality because
    single-trial measurement noise inflates every eigenvalue. Given two
    independent repeat matrices :math:`X_1, X_2 \in \mathbb{R}^{N \times P}`
    recording the same :math:`N` stimuli/conditions across :math:`P` features
    on disjoint trials (Stringer et al., 2019), cross-validated PCA (cvPCA)
    computes the singular vectors :math:`V_1` of :math:`X_{1,c}` and evaluates
    the cross-covariance of the projections of both repeats along each axis:

    .. math::

        \hat{\sigma}^2_{\mathrm{shared}, k} = \frac{1}{\nu}
        (X_{1,c} v_k)^\top (X_{2,c} v_k)

    where :math:`\nu = N - 1` when ``center=True`` (else :math:`N`). When
    ``symmetrize=True`` (default), the estimator averages both directions
    (projecting onto :math:`V_1` and onto :math:`V_2`), halving variance and
    making the spectrum invariant to swapping ``X1`` and ``X2``.

    **Interpretation & qualifications:** Under pure independent zero-mean
    noise with no shared stimulus signal, :math:`\mathbb{E}[\hat{\sigma}^2_{\mathrm{shared}, k}] = 0`
    for every rank :math:`k` and individual tail entries can be negative.
    Because :math:`V_1` is estimated from noisy :math:`X_1`, finite-sample
    alignment between :math:`V_1` and noise in :math:`X_1` can leave small
    finite-sample smearing/bias in leading components when signal and noise
    coexist (Stringer et al., 2019); likewise, clipping negative tail values
    when computing ``participation_ratio`` introduces slight upward bias under
    very low SNR (and truncating ``n_components`` caps both participation
    ratios), whereas ``signal_variance_fraction`` uses the unclipped signed
    trace. For the power-law summary, ``jnwb`` fits unweighted OLS across
    individual positive integer ranks inside ``fit_range`` (unlike Stringer et
    al.'s high-SNR restricted range / log-spaced binning, linear integer ranks
    weight high ranks more densely in log space, and filtering to positive
    values creates positive-only survivorship bias that flattens
    ``power_law_exponent`` toward ``0`` if ``fit_range`` extends into
    noise-dominated ranks—even on pure noise); restrict ``fit_range`` to
    high-SNR ranks above the noise floor. Repeat halves must be statistically
    independent (shared drift or overlapping trials inflate shared variance).

    Args:
        x1: 2-D real numeric array of shape ``(n_stimuli, n_features)`` from
            repeat half 1 (``n_stimuli >= 3`` when ``center=True``, else ``>= 2``;
            ``n_features >= 2``).
        x2: 2-D real numeric array matching ``x1.shape`` from independent
            repeat half 2 over the same stimuli in the same row order.
        n_components: Optional number of leading components ``1 <= K <= min(dof, P)``
            (default ``None`` evaluates all ``min(dof, P)`` components).
        center: If ``True`` (default), subtract per-feature mean across stimuli
            separately in each repeat half (``dof = n_stimuli - 1``).
        symmetrize: If ``True`` (default), average the ``X1 -> X2`` and
            ``X2 -> X1`` spectra (``components`` is ``None``). If ``False``,
            project onto ``X1``'s principal axes and return ``components``.
        fit_range: Optional 1-based inclusive ``(k_min, k_max)`` component
            range for the log-log power-law exponent fit (default ``None`` uses
            ``(1, n_components)``).
        signal_class: Signal class label (e.g. ``"spikes"``, ``"lfp"``,
            ``"ieeg"``, ``"eeg"``, ``"meg"``, ``"muae"``, ``"generic"``).

    Returns:
        :class:`CrossValidatedPCAResult` with ``shared_variance``,
        ``total_variance``, ``shared_variance_ratio``,
        ``signal_variance_fraction``, ``participation_ratio``,
        ``raw_participation_ratio``, and power-law fit diagnostics.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked inputs,
            mismatched or undersized shapes, or invalid ``n_components``/
            ``center``/``symmetrize``/``fit_range``/``signal_class``.

    References:
        Stringer, C., Pachitariu, M., Steinmetz, N., Carandini, M., &
        Harris, K. D. (2019). High-dimensional geometry of population responses
        in visual cortex. *Nature*, 571(7765), 361-365.
        doi:10.1038/s41586-019-1346-5
    """
    from ._cv_pca import _compute_cv_pca, _validate_cvpca_inputs

    func_name = "cross_validated_pca"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_cvpca_inputs(x1, x2, n_components, center, symmetrize, fit_range, func_name)
    out = _compute_cv_pca(cfg, pin_component_signs)

    params: Dict[str, Any] = {
        "n_components": cfg["n_components"],
        "center": cfg["center"],
        "symmetrize": cfg["symmetrize"],
        "fit_range": list(cfg["fit_range"]),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return CrossValidatedPCAResult(
        shared_variance=out["shared_variance"],
        total_variance=out["total_variance"],
        shared_variance_ratio=out["shared_variance_ratio"],
        signal_variance_fraction=out["signal_variance_fraction"],
        participation_ratio=out["participation_ratio"],
        raw_participation_ratio=out["raw_participation_ratio"],
        power_law_exponent=out["power_law_exponent"],
        power_law_intercept=out["power_law_intercept"],
        power_law_r2=out["power_law_r2"],
        n_fit_components=out["n_fit_components"],
        components=out["components"],
        n_stimuli=cfg["n_stimuli"],
        n_features=cfg["n_features"],
        n_components=cfg["n_components"],
        is_degenerate=out["is_degenerate"],
        params=params,
    )


@dataclass
class TrajectoryTanglingResult(DictAccessMixin):
    r"""Result of :func:`trajectory_tangling`.

    Supports both attribute access (``res.tangling``) and dictionary-style
    access (``res["tangling"]``).

    Attributes:
        tangling: Neural trajectory tangling :math:`Q(c, t)` in :math:`\mathrm{s}^{-2}`,
            shape ``(n_times,)`` for 2-D input or ``(n_conditions, n_times)``
            for 3-D input (``NaN`` if ``is_degenerate``).
        argmax_condition: Integer array matching ``tangling.shape`` giving the
            condition index :math:`c'` achieving the maximum tangling ratio at
            each ``(c, t)`` (``-1`` if ``is_degenerate``; ties break to the
            earliest index, e.g. ``(0, 0)`` or ``(c, 0)`` when velocity is
            identically zero).
        argmax_time: Integer array matching ``tangling.shape`` giving the time
            index :math:`t'` achieving the maximum tangling ratio at each
            ``(c, t)`` (``-1`` if ``is_degenerate``).
        median_tangling: Median of ``tangling`` across all evaluated states
            (:math:`\mathrm{s}^{-2}`).
        p90_tangling: 90th percentile of ``tangling`` across all evaluated
            states (:math:`\mathrm{s}^{-2}`, Russo et al., 2018 summary).
        max_tangling: Global maximum of ``tangling`` (:math:`\mathrm{s}^{-2}`).
        eps_value: Denominator stabilization constant
            :math:`\varepsilon = c \cdot \mathrm{mean}(\lVert x - \bar{x}\rVert^2)`
            in squared input units (saturates to ``inf``/``0.0`` outside
            float64 squared range while ``tangling`` stays scale-invariant).
        n_conditions: Number of conditions ``C``.
        n_times: Number of evaluated time bins ``T_out`` (``T`` for
            ``derivative='central'``, ``T - 1`` for ``derivative='forward'``).
        n_features: Input feature dimensionality ``P``.
        n_components_used: Dimensionality used for distance/velocity norms
            (``n_components`` if PCA-reduced, else ``n_features``).
        is_degenerate: ``True`` if all evaluated states are identical/constant
            within numerical tolerance (``mean(||x - mean(x)||^2) == 0``).
        params: Recorded call parameters.
    """

    tangling: np.ndarray
    argmax_condition: np.ndarray
    argmax_time: np.ndarray
    median_tangling: float
    p90_tangling: float
    max_tangling: float
    eps_value: float
    n_conditions: int
    n_times: int
    n_features: int
    n_components_used: int
    is_degenerate: bool
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "tangling": self.tangling.tolist(),
            "argmax_condition": self.argmax_condition.tolist(),
            "argmax_time": self.argmax_time.tolist(),
            "median_tangling": float(self.median_tangling),
            "p90_tangling": float(self.p90_tangling),
            "max_tangling": float(self.max_tangling),
            "eps_value": float(self.eps_value),
            "n_conditions": int(self.n_conditions),
            "n_times": int(self.n_times),
            "n_features": int(self.n_features),
            "n_components_used": int(self.n_components_used),
            "is_degenerate": bool(self.is_degenerate),
            "params": dict(self.params),
        }


def trajectory_tangling(
    trajectories: Any,
    *,
    dt_s: float,
    eps_fraction: float = 0.1,
    derivative: str = "central",
    scope: str = "pooled",
    n_components: Optional[int] = None,
    signal_class: Any = _OMITTED,
) -> TrajectoryTanglingResult:
    r"""Compute neural population trajectory tangling (Russo et al., 2018).

    Measures how closely a neural population trajectory obeys smooth autonomous
    dynamics :math:`\dot{x} = f(x)` by evaluating, at every state :math:`(c, t)`,
    the maximum squared velocity difference per unit state separation across
    all reference states :math:`(c', t')` (Russo et al., 2018):

    .. math::

        Q(c, t) = \max_{(c', t')}
        \frac{\lVert \dot{x}(c, t) - \dot{x}(c', t') \rVert_2^2}
             {\lVert x(c, t) - x(c', t') \rVert_2^2 + \varepsilon}

    where :math:`\varepsilon = \text{eps\_fraction} \cdot \mathrm{mean}(\lVert x - \bar{x} \rVert_2^2)`
    prevents division by zero and makes :math:`Q` strictly invariant to uniform
    amplitude scaling and constant offsets, with exact physical units of
    :math:`\mathrm{s}^{-2}`. Low tangling indicates smooth autonomous
    trajectories where similar neural states always have similar velocities;
    high tangling indicates crossings or diverging velocities from nearby
    states (characteristic of strong external inputs or tangled motor outputs).

    **Qualifications:** Tangling depends on temporal smoothing (noisy
    unsmoothed trajectories amplify finite-difference velocity noise), on
    ``eps_fraction``, and on ``dt_s`` (scaling as :math:`\Delta t^{-2}`).
    When comparing two populations or brain areas, apply matched temporal
    smoothing, matched ``n_components``, matched ``dt_s``, and matched
    ``eps_fraction``. Under ``scope='within_condition'``, both ``eps_value``
    and optional PCA (``n_components``) remain pooled across all conditions so
    that :math:`Q_{\text{within}}(c, t) \le Q_{\text{pooled}}(c, t)` holds on
    a shared variance scale; when conditions carry large static baseline
    offsets, call ``trajectory_tangling(trajectories[c], ...)`` per condition
    for independent within-condition normalization. Feature columns whose
    centered variation is at or below ``128 * eps`` of their scale are treated
    as constant (zeroed) to prevent IEEE-754 non-dyadic rounding residues from
    inflating ratios.

    Args:
        trajectories: Neural state trajectories of shape
            ``(n_conditions, n_times, n_features)`` or 2-D
            ``(n_times, n_features)`` (treated as a single condition), with
            ``n_times >= 3`` and ``n_features >= 1``.
        dt_s: Sampling interval between consecutive time bins in seconds
            (strictly positive, required keyword argument).
        eps_fraction: Positive fraction of mean squared state variance used for
            denominator stabilization :math:`\varepsilon` (default ``0.1``,
            matching Russo et al., 2018).
        derivative: Finite-difference scheme: ``'central'`` (default, second-order
            interior / first-order boundary ``numpy.gradient``, preserving all
            ``n_times`` points) or ``'forward'`` (``(x[t+1] - x[t]) / dt_s``
            paired with ``x[t]``, yielding ``n_times - 1`` points).
        scope: Comparison set for the maximum: ``'pooled'`` (default, across
            all conditions and times as in Russo et al., 2018) or
            ``'within_condition'`` (restricting :math:`c' = c` while retaining
            the shared pooled ``eps_value`` and optional PCA subspace across
            conditions).
        n_components: Optional integer ``1 <= K <= min(C*T - 1, P)`` for PCA
            projection of centered trajectories prior to differentiation
            (default ``None`` uses all input features).
        signal_class: Signal class label (e.g. ``"spikes"``, ``"lfp"``,
            ``"ieeg"``, ``"eeg"``, ``"meg"``, ``"muae"``, ``"generic"``).

    Returns:
        :class:`TrajectoryTanglingResult` with per-state ``tangling``,
        ``argmax_condition``, ``argmax_time``, ``median_tangling``,
        ``p90_tangling``, ``max_tangling``, and ``eps_value``.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked inputs,
            invalid shapes (``ndim not in (2, 3)``, ``n_times < 3``), or
            invalid ``dt_s``/``eps_fraction``/``derivative``/``scope``/
            ``n_components``/``signal_class``.

    References:
        Russo, A. A., Bittner, S. R., Perkins, S. M., Seely, J. S., London,
        B. M., Lara, A. H., Miri, A., Marshall, N. J., Kohn, A., Jessell,
        T. M., Abbott, L. F., Cunningham, J. P., & Churchland, M. M. (2018).
        Motor cortex embeds muscle-like commands in an untangled population
        response. *Neuron*, 97(4), 953-966.e8.
        doi:10.1016/j.neuron.2018.01.004
    """
    from ._tangling import _compute_tangling, _validate_tangling_inputs

    func_name = "trajectory_tangling"
    _check_signal_class(func_name, signal_class, 1)
    cfg = _validate_tangling_inputs(
        trajectories, dt_s, eps_fraction, derivative, scope, n_components, func_name
    )
    out = _compute_tangling(cfg)

    params: Dict[str, Any] = {
        "dt_s": cfg["dt_s"],
        "eps_fraction": cfg["eps_fraction"],
        "derivative": cfg["derivative"],
        "scope": cfg["scope"],
        "n_components": cfg["n_components"],
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return TrajectoryTanglingResult(
        tangling=out["tangling"],
        argmax_condition=out["argmax_condition"],
        argmax_time=out["argmax_time"],
        median_tangling=out["median_tangling"],
        p90_tangling=out["p90_tangling"],
        max_tangling=out["max_tangling"],
        eps_value=out["eps_value"],
        n_conditions=cfg["n_conditions"],
        n_times=out["n_times"],
        n_features=cfg["n_features"],
        n_components_used=out["n_components_used"],
        is_degenerate=out["is_degenerate"],
        params=params,
    )


from copy import deepcopy as _ged_deepcopy  # noqa: E402


@dataclass
class GEDResult(DictAccessMixin):
    """Structured result of :func:`jnwb.ged`.

    Attributes:
        filters: Backward spatial filters ``W`` of shape ``(n_channels, k)`` in
            ``1 / (input units)``, satisfying ``W^T C_R_reg W = I_k`` and
            ``W^T C_S W = diag(eigenvalues)``.
        patterns: Haufe forward activation patterns
            ``A = C_S W diag(1 / eigenvalues)`` of shape ``(n_channels, k)`` in
            ``input units`` (interpret these, not ``filters``, for spatial or
            laminar source localization).
        eigenvalues: Descending generalized eigenvalues of shape ``(k,)``
            (signal-to-reference variance ratios, or second-moment ratios when
            ``center=False``).
        csp_eigenvalues: Common Spatial Patterns normalized ratios
            ``eigenvalues / (1 + eigenvalues)`` in ``[0, 1]`` (saturating to
            ``1.0`` in ``float64`` above ``~1e16``).
        variance_explained: Share of total generalized eigenvalue sum carried by
            each returned component, ``eigenvalues / sum(all_eigenvalues)``.
        sources_signal: Projected signal time series ``W^T X_S_centered`` when
            ``center=True`` (or ``W^T X_S`` when ``center=False``) of shape
            ``(k, n_times_s)`` (2-D) or ``(n_trials_s, k, n_times_s)`` (3-D).
            ``sources_signal[j]`` has ``ddof=1`` variance ``eigenvalues[j]``
            when ``center=True`` (uncentered mean square when ``center=False``).
        sources_reference: Projected reference time series ``W^T X_R_centered``
            when ``center=True`` (or ``W^T X_R`` when ``center=False``) of shape
            ``(k, n_times_r)`` (2-D) or ``(n_trials_r, k, n_times_r)`` (3-D).
            ``sources_reference[j]`` has unit ``ddof=1`` variance only when
            ``reg == 0`` and ``center=True`` (unit uncentered mean square when
            ``reg == 0`` and ``center=False``; else ``W^T C_R_reg W = I_k``).
        p_values: One-sided (``"greater"``) Phipson-Smyth max-eigenvalue FWER
            permutation p-values of shape ``(k,)`` when ``n_surrogates > 0``,
            else ``None``.
        surrogate_max_eigenvalue_mean: Mean of the null max-eigenvalue
            distribution when ``n_surrogates > 0``, else ``NaN``.
        surrogate_max_eigenvalue_std: Sample SD (``ddof=1``) of the null
            max-eigenvalue distribution when ``n_surrogates >= 2``, else ``NaN``.
        effective_rank: Retained rank of the regularized reference covariance
            matrix ``C_R_reg`` after ``rank_tol`` (``reg > 0`` lifts zero-variance
            or CAR null modes into the retained subspace).
        n_channels: Input channel count.
        n_components: Number of returned components ``k``.
        is_degenerate: ``True`` if either covariance vanished below numerical
            precision or lost rank.
        seed_entropy: Integer entropy reproducing permutations via ``rng=``.
        params: Run parameters including ``surrogate_seed_entropy``.
    """

    filters: np.ndarray
    patterns: np.ndarray
    eigenvalues: np.ndarray
    csp_eigenvalues: np.ndarray
    variance_explained: np.ndarray
    sources_signal: np.ndarray
    sources_reference: np.ndarray
    p_values: Optional[np.ndarray]
    surrogate_max_eigenvalue_mean: float
    surrogate_max_eigenvalue_std: float
    effective_rank: int
    n_channels: int
    n_components: int
    is_degenerate: bool
    seed_entropy: int
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "filters": np.asarray(self.filters, dtype=np.float64).tolist(),
            "patterns": np.asarray(self.patterns, dtype=np.float64).tolist(),
            "eigenvalues": np.asarray(self.eigenvalues, dtype=np.float64).tolist(),
            "csp_eigenvalues": np.asarray(self.csp_eigenvalues, dtype=np.float64).tolist(),
            "variance_explained": np.asarray(self.variance_explained, dtype=np.float64).tolist(),
            "sources_signal": np.asarray(self.sources_signal, dtype=np.float64).tolist(),
            "sources_reference": np.asarray(self.sources_reference, dtype=np.float64).tolist(),
            "p_values": None if self.p_values is None else np.asarray(self.p_values, dtype=np.float64).tolist(),
            "surrogate_max_eigenvalue_mean": float(self.surrogate_max_eigenvalue_mean),
            "surrogate_max_eigenvalue_std": float(self.surrogate_max_eigenvalue_std),
            "effective_rank": int(self.effective_rank),
            "n_channels": int(self.n_channels),
            "n_components": int(self.n_components),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": _ged_deepcopy(self.params),
        }


from ._ged import _compute_ged  # noqa: E402


def ged(
    signal: Any,
    reference: Any,
    *,
    n_components: Optional[int] = None,
    rank_tol: float = 1e-6,
    reg: float = 0.0,
    center: bool = True,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> GEDResult:
    """Compute Generalized Eigendecomposition (GED) contrasting two neural datasets.

    Solves the rank-reduced generalized eigenvalue problem
    ``C_S W = C_R_reg W diag(eigenvalues)`` maximizing the Rayleigh quotient
    between the ``signal`` covariance ``C_S`` and the regularized ``reference``
    covariance ``C_R_reg`` (Cohen, 2022), paired with Haufe et al. (2014)
    forward activation patterns ``A = C_S W diag(1 / eigenvalues)`` and optional
    trial-label permutation testing via parallel sufficient statistics
    (Phipson & Smyth, 2010).

    Args:
        signal: 2-D ``(n_channels, n_samples)`` or 3-D
            ``(n_trials_s, n_channels, n_times_s)`` finite real numeric array
            (``n_channels >= 2``, pooled samples ``>= 2``).
        reference: Matching-ndim array with the same ``n_channels``; trial count
            and time length may differ from ``signal``.
        n_components: Optional maximum number of components to return
            (``1 <= n_components <= n_channels``; capped at ``effective_rank``).
        rank_tol: Relative eigenvalue threshold in ``(0, 1)`` for rank-reduced
            whitening of ``C_R_reg`` (handles CAR and duplicate channels).
        reg: Diagonal shrinkage weight in ``[0, 1]`` blending ``C_R`` toward
            ``(trace(C_R) / n_channels) * I``.
        center: Exact Python ``bool``. If ``True``, subtract per-channel
            condition means (covariance contrast, invariant to condition DC
            offsets). If ``False``, use uncentered second-moment matrices
            (captures mean shifts plus covariance changes).
        n_surrogates: Number of trial-label permutations (``0`` skips testing).
            Requires 3-D inputs with ``n_trials_s >= 2`` and ``n_trials_r >= 2``.
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        GEDResult: Structured dataclass supporting attribute and mapping access
        and ``.to_dict()``.

    Raises:
        TypeError: If ``rng`` is not an ``int``, ``Generator``, or ``None``.
        ValueError: On invalid shapes, mismatched ``ndim`` or channel counts,
            boolean/complex/masked/non-finite inputs, invalid hyperparameters,
            or ``n_surrogates > 0`` on 2-D or undersized 3-D inputs.

    Notes:
        - Interpret ``patterns`` (not ``filters``) for spatial or laminar depth
          localization because backward filters combine signal amplification with
          reference-noise suppression (Haufe et al., 2014).
        - ``sources_signal`` and ``sources_reference`` are projected by ``W``
          on condition-centered data when ``center=True`` (or raw scaled data
          when ``center=False``), satisfying ``W^T C_R_reg W = I_k`` and
          ``W^T C_S W = diag(eigenvalues)``. ``sources_signal[j]`` has
          ``ddof=1`` variance ``eigenvalues[j]`` when ``center=True``
          (uncentered mean square when ``center=False``); ``sources_reference[j]``
          has unit variance/mean-square only when ``reg == 0``.
        - When ``n_surrogates > 0``, parallel sufficient statistics are
          algebraically identical to concatenating permuted trials. Under
          ``center=True``, per-condition centering makes the trial-label
          permutation null asymptotically (not strictly finite-sample)
          exchangeable when trial counts are unbalanced with nonzero
          trial-to-trial mean variance; unequal trial durations
          (``n_times_s != n_times_r``) also weight each trial by its own sample
          count and introduce finite-sample dispersion mismatch.
        - All-zero, all-constant, or sub-floor inputs (relative variance
          ``<= 1e-24``) return ``is_degenerate=True`` with empty component
          arrays. Raw ``filters`` and ``patterns`` saturate outside roughly
          ``float64`` exponent bounds while ``eigenvalues`` and projections
          remain exact across ``1e-200 .. +-1.5e308``.

    References:
        Cohen, M. X. (2022). A tutorial on generalized eigendecomposition for
        denoising, contrast enhancement, and dimension reduction in multichannel
        electrophysiology. NeuroImage, 247, 118809.
        doi:10.1016/j.neuroimage.2021.118809

        Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D., Blankertz,
        B., & Bießmann, F. (2014). On the interpretation of weight vectors of
        linear models in multivariate neuroimaging. NeuroImage, 87, 96-110.
        doi:10.1016/j.neuroimage.2013.10.067

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Statistical Applications in Genetics and Molecular Biology, 9(1).
        doi:10.2202/1544-6115.1585
    """
    _check_signal_class("ged", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "ged")
    out = _compute_ged(
        signal,
        reference,
        n_components=n_components,
        rank_tol=rank_tol,
        reg=reg,
        center=center,
        n_surrogates=n_surrogates,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    return GEDResult(**out)


@dataclass
class GPFAResult(DictAccessMixin):
    """Structured result of :func:`gpfa`.

    Attributes:
        n_components: Selected (or requested) latent dimensionality ``q >= 0``.
        latents: Orthonormalized single-trial latent trajectories
            ``x_orth = S V^T x_raw`` of shape ``(n_trials, n_components, n_bins)``
            satisfying ``orthonormal_basis @ latents == loadings @ raw_latents``.
        raw_latents: Unorthonormalized posterior mean latent trajectories
            ``E[x | y]`` of shape ``(n_trials, n_components, n_bins)``, aligned
            with ``timescales_s`` and ``loadings`` in descending raw column
            variance ``||C[:, k]||^2``.
        loadings: Fitted loading matrix ``C`` of shape
            ``(n_neurons, n_components)`` (zeros on inactive/constant neurons).
        orthonormal_basis: SVD-orthonormalized basis ``U`` of shape
            ``(n_neurons, n_components)`` with sign-canonicalized columns.
        private_variances: Diagonal private noise variances ``diag(R)`` of
            shape ``(n_neurons,)`` (zeros on inactive/constant neurons).
        mean: Per-neuron mean ``d`` of shape ``(n_neurons,)`` in working units
            (square-root units when ``sqrt_transform=True``).
        timescales_s: Fitted Gaussian-process kernel timescales ``tau_k`` in
            seconds, shape ``(n_components,)``, aligned with ``raw_latents``.
        shared_eigenvalues: Descending squared singular values ``S^2`` of the
            fitted loading matrix ``C``, shape ``(n_components,)``.
        log_likelihood: Total marginal Gaussian log-likelihood in original
            working units (adjusted by exact centering/scaling Jacobian).
        cv_log_likelihood_by_dim: Mapping ``q -> total held-out CV
            log-likelihood`` when ``n_folds >= 2``, else ``None``.
        cv_log_likelihood_sem_by_dim: Mapping ``q -> across-fold SEM`` of
            per-trial validation log-likelihood when ``n_folds >= 2``, else
            ``None``.
        active_mask: Boolean mask of shape ``(n_neurons,)`` marking
            non-constant neurons included in the fit.
        converged: ``True`` if EM met relative log-likelihood tolerance ``tol``.
        n_iter: Number of EM iterations executed by the final fit.
        is_degenerate: ``True`` when all neurons were constant.
        seed_entropy: Integer entropy reproducing CV splits via ``rng=``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Active/inactive counts, Heywood floor count, scale factor,
            degenerate reason, and ``ll_history``.
    """

    n_components: int
    latents: np.ndarray
    raw_latents: np.ndarray
    loadings: np.ndarray
    orthonormal_basis: np.ndarray
    private_variances: np.ndarray
    mean: np.ndarray
    timescales_s: np.ndarray
    shared_eigenvalues: np.ndarray
    log_likelihood: float
    cv_log_likelihood_by_dim: dict[int, float] | None
    cv_log_likelihood_sem_by_dim: dict[int, float] | None
    active_mask: np.ndarray
    converged: bool
    n_iter: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "n_components": int(self.n_components),
            "latents": self.latents.tolist(),
            "raw_latents": self.raw_latents.tolist(),
            "loadings": self.loadings.tolist(),
            "orthonormal_basis": self.orthonormal_basis.tolist(),
            "private_variances": self.private_variances.tolist(),
            "mean": self.mean.tolist(),
            "timescales_s": self.timescales_s.tolist(),
            "shared_eigenvalues": self.shared_eigenvalues.tolist(),
            "log_likelihood": float(self.log_likelihood),
            "cv_log_likelihood_by_dim": (
                None
                if self.cv_log_likelihood_by_dim is None
                else {int(k): float(v) for k, v in self.cv_log_likelihood_by_dim.items()}
            ),
            "cv_log_likelihood_sem_by_dim": (
                None
                if self.cv_log_likelihood_sem_by_dim is None
                else {int(k): float(v) for k, v in self.cv_log_likelihood_sem_by_dim.items()}
            ),
            "active_mask": self.active_mask.tolist(),
            "converged": bool(self.converged),
            "n_iter": int(self.n_iter),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def gpfa(
    spike_counts: Any,
    *,
    bin_s: float,
    n_components: int | _Sequence[int] = 3,
    sqrt_transform: bool = True,
    n_folds: int = 0,
    max_iter: int = 100,
    tol: float = 1e-6,
    min_var_frac: float = 0.01,
    max_tau_s: float = 10.0,
    init_tau_s: float | None = None,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> GPFAResult:
    """Fit Gaussian-Process Factor Analysis (GPFA) to single-trial neural activity.

    Extracts smooth, low-dimensional single-trial latent trajectories and
    per-dimension temporal smoothness timescales using exact whitened Woodbury
    EM inference, closed-form joint ``[C, d]`` M-steps, analytical L-BFGS-B
    timescale optimization, SVD orthonormalization, and optional trial-level
    K-fold cross-validation (Yu et al., 2009).

    Args:
        spike_counts: 3-D ``(n_trials, n_neurons, n_bins)`` or 2-D
            ``(n_neurons, n_bins)`` finite real numeric array (``n_bins >= 3``).
            When ``sqrt_transform=True``, all entries must be non-negative.
        bin_s: Positive finite bin duration in seconds.
        n_components: Latent dimensionality ``q >= 1``, or a non-empty sequence
            of candidate ints (requires ``n_folds >= 2`` when passing multiple
            candidates).
        sqrt_transform: Exact Python ``bool``. Apply variance-stabilizing
            square-root transform before fitting (Yu et al., 2009).
        n_folds: Number of trial-level K-fold CV splits (``0`` skips CV;
            ``>= 2`` enables strictly held-out evaluation and selects the
            candidate maximizing total held-out log-likelihood).
        max_iter: Maximum EM iterations (``>= 1``).
        tol: Positive relative log-likelihood convergence tolerance.
        min_var_frac: Heywood variance-floor fraction in ``(0, 1)``.
        max_tau_s: Upper bound on GP kernel timescales in seconds
            (``>= 0.5 * bin_s``).
        init_tau_s: Optional initial GP timescale in seconds within
            ``[0.5 * bin_s, max_tau_s]``.
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        GPFAResult: Structured dataclass supporting attribute and mapping
        access and ``.to_dict()``.

    Raises:
        TypeError: If ``bin_s`` is omitted or ``rng`` is invalid.
        ValueError: On non-numeric/boolean/complex/non-finite/masked/DataFrame
            inputs, negative counts when ``sqrt_transform=True``, invalid
            shapes, out-of-range hyperparameters (including ``init_tau_s``
            outside ``[0.5 * bin_s, max_tau_s]``), multiple candidates with
            ``n_folds < 2``, ``n_folds > n_trials``, or ``n_components``
            exceeding the active (non-constant) neuron count.

    Notes:
        - Data undergo per-neuron mean-centering and global max-abs scaling
          prior to EM (preserving relative neuron variances; strictly inside
          each training fold during CV) with the exact Jacobian adjustment
          applied to ``log_likelihood``. Neurons constant in any CV training
          fold are excluded from CV scoring (recorded in
          ``diagnostics["cv_neurons_dropped_in_fold"]``). A ``1e-12`` scaled
          variance floor prevents singular updates, and raw
          ``private_variances`` and ``shared_eigenvalues`` saturate outside
          roughly ``~[1e-154, 1e154]`` due to squaring in ``float64``.
        - All-constant inputs return ``is_degenerate=True`` with
          ``n_components=0`` and ``diagnostics["reason"]="all_neurons_constant"``.

    References:
        Yu, B. M., Cunningham, J. P., Santhanam, G., Ryu, S. I., Shenoy, K. V.,
        & Sahani, M. (2009). Gaussian-process factor analysis for low-dimensional
        single-trial analysis of neural population activity. Journal of
        Neurophysiology, 102(1), 614-635. doi:10.1152/jn.90941.2008
    """
    _check_signal_class("gpfa", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "gpfa")
    out = _compute_gpfa(
        spike_counts,
        bin_s=bin_s,
        n_components=n_components,
        sqrt_transform=sqrt_transform,
        n_folds=n_folds,
        max_iter=max_iter,
        tol=tol,
        min_var_frac=min_var_frac,
        max_tau_s=max_tau_s,
        init_tau_s=init_tau_s,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    return GPFAResult(**out)


@dataclass
class IntrinsicDimensionalityResult(DictAccessMixin):
    """Structured result of :func:`intrinsic_dimensionality`.

    Attributes:
        twonn_dim: Scale-free TwoNN intrinsic dimensionality estimate
            (Facco et al., 2017), ``NaN`` if degenerate or equidistant.
        twonn_r2: Coefficient of determination of the TwoNN log-log Pareto
            fit (values near ``1`` indicate locally uniform manifold density).
        mle_dim: Multi-scale Levina-Bickel MLE intrinsic dimension at
            ``k_primary`` using MacKay-Ghahramani harmonic aggregation
            (bias-reduced relative to arithmetic mean).
        mle_dim_arithmetic: Original Levina-Bickel arithmetic-mean MLE at
            ``k_primary`` (upward-biased for small ``k``).
        mle_by_k: Mapping ``k -> harmonic MLE dimension`` across all requested
            neighborhood sizes.
        local_dims: Per-point local MLE estimates at ``k_primary`` (length
            ``n_valid <= n_unique``, ``NaN`` for points with equidistant or
            degenerate neighborhoods).
        participation_ratio: Linear covariance participation ratio
            ``(sum lam)^2 / sum lam^2`` computed via SVD on all ``n_samples``
            before duplicate removal.
        effective_rank_95: Smallest linear rank capturing at least 95% of
            total variance across all ``n_samples``.
        nonlinearity_ratio: ``participation_ratio / twonn_dim`` (near ``1`` on
            isotropic linear subspaces, ``<= 1`` asymptotically on anisotropic
            linear subspaces, ``>> 1`` on curved nonlinear manifolds).
        twonn_ci: Unscaled without-replacement subsample percentile interval
            ``(lo, hi)`` for ``twonn_dim`` when ``n_bootstrap > 0`` (reflects
            subsample variability rather than a calibrated full-sample CI),
            else ``None``.
        twonn_sem: Subsample bootstrap SD of ``twonn_dim`` when
            ``n_bootstrap > 0``, else ``None``.
        mle_ci: Unscaled without-replacement subsample percentile interval
            ``(lo, hi)`` for ``mle_dim`` when ``n_bootstrap > 0`` (reflects
            subsample variability rather than a calibrated full-sample CI),
            else ``None``.
        mle_sem: Subsample bootstrap SD of ``mle_dim`` when
            ``n_bootstrap > 0``, else ``None``.
        n_samples: Input sample count before deduplication.
        n_features: Input feature count before dropping constant columns.
        n_unique: Unique sample count after exact row deduplication.
        k_primary: Primary neighborhood size (median of requested ``k``).
        is_degenerate: ``True`` if input was constant or yielded ``< 3`` valid
            positive-neighbor points.
        seed_entropy: Integer entropy reproducing subsamples via ``rng=``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Active/inactive feature counts, duplicates dropped,
            subsample size, and degenerate/equidistant reason.
    """

    twonn_dim: float
    twonn_r2: float
    mle_dim: float
    mle_dim_arithmetic: float
    mle_by_k: dict[int, float]
    local_dims: np.ndarray
    participation_ratio: float
    effective_rank_95: int
    nonlinearity_ratio: float
    twonn_ci: tuple[float, float] | None
    twonn_sem: float | None
    mle_ci: tuple[float, float] | None
    mle_sem: float | None
    n_samples: int
    n_features: int
    n_unique: int
    k_primary: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "twonn_dim": float(self.twonn_dim),
            "twonn_r2": float(self.twonn_r2),
            "mle_dim": float(self.mle_dim),
            "mle_dim_arithmetic": float(self.mle_dim_arithmetic),
            "mle_by_k": {int(k): float(v) for k, v in self.mle_by_k.items()},
            "local_dims": self.local_dims.tolist(),
            "participation_ratio": float(self.participation_ratio),
            "effective_rank_95": int(self.effective_rank_95),
            "nonlinearity_ratio": float(self.nonlinearity_ratio),
            "twonn_ci": (
                None
                if self.twonn_ci is None
                else [float(self.twonn_ci[0]), float(self.twonn_ci[1])]
            ),
            "twonn_sem": None if self.twonn_sem is None else float(self.twonn_sem),
            "mle_ci": (
                None
                if self.mle_ci is None
                else [float(self.mle_ci[0]), float(self.mle_ci[1])]
            ),
            "mle_sem": None if self.mle_sem is None else float(self.mle_sem),
            "n_samples": int(self.n_samples),
            "n_features": int(self.n_features),
            "n_unique": int(self.n_unique),
            "k_primary": int(self.k_primary),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def intrinsic_dimensionality(
    X: Any,
    *,
    k: int | _Sequence[int] = 10,
    discard_fraction: float = 0.1,
    standardize: bool = False,
    n_bootstrap: int = 0,
    ci_level: float = 0.95,
    subsample_fraction: float = 0.8,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> IntrinsicDimensionalityResult:
    """Estimate nonlinear intrinsic manifold dimensionality vs linear participation ratio.

    Combines the scale-free TwoNN estimator (Facco et al., 2017) with
    multi-scale Levina-Bickel MLE (Levina & Bickel, 2004; harmonic aggregation
    per MacKay & Ghahramani, 2005) and the SVD linear participation ratio on
    2-D ``(n_samples, n_features)`` population-state matrices.

    Args:
        X: 2-D ``(n_samples, n_features)`` finite real numeric array
            (``n_samples >= 5``, ``n_features >= 1``).
        k: Neighborhood size ``int >= 2`` or non-empty sequence of ints
            ``>= 2`` for multi-scale Levina-Bickel MLE evaluation.
        discard_fraction: Upper tail fraction in ``[0.0, 0.5)`` trimmed before
            TwoNN log-log regression (default ``0.1`` per Facco et al., 2017).
        standardize: Exact Python ``bool``. If ``True``, divide active columns
            by their SD before global max-abs scaling and k-NN queries.
        n_bootstrap: Number of without-replacement subsample bootstrap draws
            (``0`` skips uncertainty estimation).
        ci_level: Percentile confidence interval level in ``(0.0, 1.0)``.
        subsample_fraction: Without-replacement subsample fraction in
            ``(0.2, 1.0)`` used when ``n_bootstrap > 0``.
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        :class:`IntrinsicDimensionalityResult` supporting attribute and mapping
        access and ``.to_dict()``.

    Raises:
        TypeError: If ``rng`` is invalid.
        ValueError: On non-numeric/boolean/complex/non-finite/masked/DataFrame
            inputs, invalid shape or hyperparameters, too few unique samples
            after exact deduplication for ``max(k)``, or bootstrap subsample
            size ``>= n_unique``.

    References:
        Facco, E., d'Errico, M., Rodriguez, A., & Laio, A. (2017). Estimating
        the intrinsic dimension of datasets by a minimal neighborhood
        information. Scientific Reports, 7, 12140.
        doi:10.1038/s41598-017-11873-y

        Levina, E., & Bickel, P. J. (2004). Maximum likelihood estimation of
        intrinsic dimension. Advances in Neural Information Processing Systems,
        17, 777-784.

        MacKay, D. J. C., & Ghahramani, Z. (2005). Comments on "Maximum
        likelihood estimation of intrinsic dimension" by E. Levina and P.
        Bickel (2004). Technical note, University of Cambridge.
    """
    _check_signal_class("intrinsic_dimensionality", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "intrinsic_dimensionality")
    out = _compute_intrinsic_dimensionality(
        X,
        k=k,
        discard_fraction=discard_fraction,
        standardize=standardize,
        n_bootstrap=n_bootstrap,
        ci_level=ci_level,
        subsample_fraction=subsample_fraction,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    return IntrinsicDimensionalityResult(**out)


@dataclass
class DMDResult(DictAccessMixin):
    """Structured result of :func:`dynamic_mode_decomposition`.

    Attributes:
        eigenvalues: Discrete-time DMD eigenvalues ``lambda_k``, complex128
            shape ``(rank,)``.
        frequencies_hz: Oscillation frequencies ``Im(log(lambda_k)) / (2*pi*dt_s)``
            in Hz (``0.0`` when ``|lambda_k| <= 1e-15``).
        growth_rates_per_s: Exponential growth/decay rates
            ``Re(log(lambda_k)) / dt_s`` in ``1/s`` (``NaN`` when
            ``|lambda_k| <= 1e-15``).
        timescales_s: Damping timescales ``-1 / growth_rate`` in seconds where
            ``growth_rate < -1e-12``, else ``NaN``.
        modes: Complex observable spatial DMD modes extracted from the first
            ``n_channels`` rows of unit-norm delay-embedded modes, shape
            ``(n_channels, rank)``.
        mode_amplitudes: RMS initial-snapshot amplitude magnitudes across
            trials for unit-norm delay-embedded modes (``||Phi_aug[:, k]||_2 == 1``,
            not unit-norm observable-row ``modes``), in input data units,
            shape ``(rank,)``. Note that for stationary oscillations with
            ``n_delays > 1``, amplitudes scale approximately as ``sqrt(n_delays)``.
        singular_values: Kept snapshot SVD singular values in input data units,
            shape ``(rank,)``.
        r2: In-sample 1-step observable-channel ``R^2`` (``NaN`` if degenerate).
        cv_r2: Leak-free held-out trial K-fold 1-step observable ``R^2`` when
            ``n_folds >= 2``, else ``None``.
        spectral_radius: Maximum discrete-time eigenvalue magnitude
            ``max(|eigenvalues|)`` (``NaN`` if degenerate).
        p_value: Right-tailed Phipson-Smyth surrogate p-value on ``cv_r2``
            (when ``n_folds >= 2``) else ``r2``, when ``n_surrogates > 0``,
            else ``None``.
        surrogate_r2_mean: Mean surrogate ``R^2`` when ``n_surrogates > 0``,
            else ``None``.
        surrogate_r2_std: Sample SD (``ddof=1``) of surrogate ``R^2`` when
            ``n_surrogates > 0`` (``NaN`` if ``< 2`` valid draws), else
            ``None``.
        rank: Retained DMD rank.
        n_delays: Hankel time-delay embedding depth.
        n_trials: Number of trials (``1`` for 2-D input).
        n_channels: Number of observable channels.
        n_times: Number of time samples per trial.
        dt_s: Sampling interval in seconds.
        n_surrogates: Number of surrogate draws evaluated.
        is_degenerate: ``True`` if input is constant/zero or numerically
            rank-zero.
        seed_entropy: Integer entropy reproducing surrogates via ``rng=``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Numerical rank, snapshot count, zero-eigenvalue, fallback,
            and surrogate-validity counts.
    """

    eigenvalues: np.ndarray
    frequencies_hz: np.ndarray
    growth_rates_per_s: np.ndarray
    timescales_s: np.ndarray
    modes: np.ndarray
    mode_amplitudes: np.ndarray
    singular_values: np.ndarray
    r2: float
    cv_r2: float | None
    spectral_radius: float
    p_value: float | None
    surrogate_r2_mean: float | None
    surrogate_r2_std: float | None
    rank: int
    n_delays: int
    n_trials: int
    n_channels: int
    n_times: int
    dt_s: float
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "eigenvalues": {
                "real": self.eigenvalues.real.tolist(),
                "imag": self.eigenvalues.imag.tolist(),
            },
            "frequencies_hz": self.frequencies_hz.tolist(),
            "growth_rates_per_s": self.growth_rates_per_s.tolist(),
            "timescales_s": self.timescales_s.tolist(),
            "modes": {
                "real": self.modes.real.tolist(),
                "imag": self.modes.imag.tolist(),
            },
            "mode_amplitudes": self.mode_amplitudes.tolist(),
            "singular_values": self.singular_values.tolist(),
            "r2": self.r2,
            "cv_r2": self.cv_r2,
            "spectral_radius": self.spectral_radius,
            "p_value": self.p_value,
            "surrogate_r2_mean": self.surrogate_r2_mean,
            "surrogate_r2_std": self.surrogate_r2_std,
            "rank": self.rank,
            "n_delays": self.n_delays,
            "n_trials": self.n_trials,
            "n_channels": self.n_channels,
            "n_times": self.n_times,
            "dt_s": self.dt_s,
            "n_surrogates": self.n_surrogates,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def dynamic_mode_decomposition(
    data: Any,
    dt_s: float,
    *,
    rank: int | float | None = None,
    n_delays: int = 1,
    exact: bool = True,
    center: bool = False,
    n_folds: int = 0,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> DMDResult:
    """Compute exact or projected Dynamic Mode Decomposition (DMD).

    Extracts coupled spatio-temporal oscillatory modes, frequencies, growth
    rates, and damping timescales from 2-D ``(n_channels, n_times)`` or 3-D
    ``(n_trials, n_channels, n_times)`` neural recordings following Schmid
    (2010), with optional per-trial Hankel time-delay embedding (Brunton et
    al., 2016) without straddling trial boundaries. Supports leak-free
    trial-level K-fold cross-validated 1-step observable ``R^2`` and explicit
    ``"circular_shift"`` (breaks cross-channel coupling while preserving each
    channel's autocorrelation) or ``"time_shuffle"`` (preserves instantaneous
    spatial covariance while destroying temporal transitions) surrogate nulls
    using right-tailed Phipson-Smyth p-values (Phipson & Smyth, 2010). Note that
    on non-periodic finite traces, ``"circular_shift"`` introduces one
    endpoint-wrap jump per channel and trial that lowers surrogate 1-step
    ``R^2`` by ``O(1 / n_times)`` and can cause anti-conservative p-values on
    uncoupled autocorrelated channels; inspect ``cv_r2 - surrogate_r2_mean``
    alongside ``p_value``.

    Args:
        data: Real numeric 2-D ``(n_channels, n_times)`` or 3-D
            ``(n_trials, n_channels, n_times)`` array.
        dt_s: Positive sampling interval in seconds.
        rank: ``None`` (full numerical rank), positive integer rank in
            ``[1, min(n_delays * n_channels, n_trials * (n_times - n_delays))]``,
            or float energy fraction in ``(0, 1]``.
        n_delays: Hankel time-delay embedding depth (integer ``>= 1``).
        exact: If ``True``, compute exact DMD modes ``Y V S^-1 W`` (falling
            back to projected modes per column when its max-abs entry is
            ``<= 1e-15`` or non-finite, e.g., when ``lambda_k = 0``);
            if ``False``, compute projected modes ``U W``.
        center: If ``True``, subtract per-channel mean computed strictly on
            training trials.
        n_folds: ``0`` (no CV) or integer ``>= 2`` for trial-level K-fold
            ``cv_r2`` on 3-D inputs.
        null_method: Surrogate null scheme: ``"circular_shift"`` (requires
            ``n_channels >= 2`` when ``n_surrogates > 0``) or
            ``"time_shuffle"`` (keyword-only, required).
        n_surrogates: Number of surrogate draws (keyword-only, required; ``0``
            skips surrogate inference).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`DMDResult`.

    Raises:
        TypeError: If ``data``, ``dt_s``, or ``rank`` has an unsupported type,
            ``null_method``/``n_surrogates`` is omitted, or ``rng`` is invalid.
        ValueError: If ``data`` is boolean, complex, masked, empty, non-finite,
            wrongly shaped, or shorter than ``n_delays + 2``; if ``dt_s``,
            ``rank``, ``n_delays``, ``exact``, ``center``, ``n_folds``,
            ``null_method``, ``n_surrogates``, or ``signal_class`` is invalid;
            if ``null_method="circular_shift"`` is requested with
            ``n_surrogates > 0`` on 1-channel input; or if an integer ``rng``
            is negative.

    References:
        Schmid, P. J. (2010). Dynamic mode decomposition of numerical and
        experimental data. Journal of Fluid Mechanics, 656, 5-28.
        doi:10.1017/S0022112010001217

        Brunton, B. W., Johnson, L. A., Ojemann, J. G., & Kutz, J. N. (2016).
        Extracting spatial-temporal coherent patterns in large-scale neural
        recordings using dynamic mode decomposition. Journal of Neuroscience
        Methods, 258, 1-15.
        doi:10.1016/j.jneumeth.2015.10.010

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    _check_signal_class("dynamic_mode_decomposition", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "dynamic_mode_decomposition")
    out = _compute_dmd(
        data,
        dt_s,
        rank=rank,
        n_delays=n_delays,
        exact=exact,
        center=center,
        n_folds=n_folds,
        null_method=null_method,
        n_surrogates=n_surrogates,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    return DMDResult(**out)


@dataclass
class TCAResult(DictAccessMixin):
    """Structured result of :func:`tensor_component_analysis`.

    Attributes:
        trial_factors: Unit-norm trial loadings, shape ``(n_trials, n_components)``.
        feature_factors: Unit-norm feature/channel loadings, shape
            ``(n_features, n_components)``.
        time_factors: Unit-norm temporal loadings, shape ``(n_times, n_components)``.
        weights: Nonnegative component scale weights sorted descending, shape
            ``(n_components,)``.
        r_squared: Variance explained ``R^2`` (``NaN`` for constant tensors where
            total centered variance is zero).
        explained_energy: ``1 - ||X - X_hat||_F^2 / ||X||_F^2`` (``1.0`` for
            constant nonzero tensors).
        reconstruction_error: Relative Frobenius error ``||X - X_hat||_F / ||X||_F``.
        cv_r2: Leak-free speckled held-out entry ``R^2`` when ``cv_fraction > 0``,
            else ``None``.
        restart_errors: Relative Frobenius error per random restart, shape
            ``(n_restarts,)``.
        restart_similarities: Hungarian-matched signed factor similarity
            (Williams et al., 2018, eq. 4; in ``[-1, 1]``) against the best
            restart, shape ``(n_restarts,)``.
        mean_similarity: Mean similarity across non-best restarts (``1.0`` when
            ``n_restarts == 1``).
        n_components: Number of rank-1 CP components fitted.
        nonnegative: Whether nonnegative CP-HALS was used.
        n_trials: Tensor axis-0 length.
        n_features: Tensor axis-1 length.
        n_times: Tensor axis-2 length.
        n_restarts: Number of random initializations executed.
        converged: Whether the best restart met relative tolerance ``tol``.
        n_iter: Iterations executed by the best restart.
        is_degenerate: ``True`` for an all-zero tensor.
        seed_entropy: Integer entropy reproducing initializations and CV masks.
        params: Resolved call parameters including ``surrogate_seed_entropy``.
        diagnostics: Scaling, best restart index, convergence count, and CV
            entry diagnostics.
    """

    trial_factors: np.ndarray
    feature_factors: np.ndarray
    time_factors: np.ndarray
    weights: np.ndarray
    r_squared: float
    explained_energy: float
    reconstruction_error: float
    cv_r2: float | None
    restart_errors: np.ndarray
    restart_similarities: np.ndarray
    mean_similarity: float
    n_components: int
    nonnegative: bool
    n_trials: int
    n_features: int
    n_times: int
    n_restarts: int
    converged: bool
    n_iter: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        from copy import deepcopy as _dc

        return {
            "trial_factors": self.trial_factors.tolist(),
            "feature_factors": self.feature_factors.tolist(),
            "time_factors": self.time_factors.tolist(),
            "weights": self.weights.tolist(),
            "r_squared": float(self.r_squared),
            "explained_energy": float(self.explained_energy),
            "reconstruction_error": float(self.reconstruction_error),
            "cv_r2": None if self.cv_r2 is None else float(self.cv_r2),
            "restart_errors": self.restart_errors.tolist(),
            "restart_similarities": self.restart_similarities.tolist(),
            "mean_similarity": float(self.mean_similarity),
            "n_components": int(self.n_components),
            "nonnegative": bool(self.nonnegative),
            "n_trials": int(self.n_trials),
            "n_features": int(self.n_features),
            "n_times": int(self.n_times),
            "n_restarts": int(self.n_restarts),
            "converged": bool(self.converged),
            "n_iter": int(self.n_iter),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": _dc(self.params),
            "diagnostics": _dc(self.diagnostics),
        }


def tensor_component_analysis(
    data: Any,
    *,
    n_components: int,
    nonnegative: bool = False,
    n_restarts: int = 3,
    max_iter: int = 200,
    tol: float = 1e-6,
    ridge: float = 1e-8,
    cv_fraction: float = 0.0,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> TCAResult:
    """Decompose a 3-D neural tensor via CP-ALS or Nonnegative CP-HALS (TCA).

    Fits a rank-``n_components`` Canonical Polyadic decomposition to a 3-D
    array ``(n_trials, n_features, n_times)`` following Kolda & Bader (2009)
    (CP-ALS and unit-norm canonical scaling) and Williams et al. (2018),
    returning unit-norm trial, feature, and temporal factor matrices sorted by
    descending component weight, along with Hungarian-matched multi-restart
    signed similarity scores (Williams et al., 2018, eq. 4) and optional
    single-restart speckled masked-entry cross-validation ``cv_r2``.

    Args:
        data: Real numeric 3-D array of shape ``(n_trials, n_features, n_times)``
            with every axis length ``>= 2``. Must be nonnegative when
            ``nonnegative=True``.
        n_components: Required keyword-only integer number of rank-1
            components (``>= 1``).
        nonnegative: Exact Python ``bool``. If ``True``, use nonnegative
            hierarchical alternating least squares (NCP-HALS); else
            unconstrained CP-ALS.
        n_restarts: Number of random initializations (integer ``>= 1``).
        max_iter: Maximum alternating iterations per restart (integer ``>= 1``).
        tol: Relative reconstruction-error convergence tolerance (``>= 0.0``).
        ridge: Nonnegative diagonal regularization added to Gram matrices
            (``>= 0.0``). Under mode-wise renormalization, large ``ridge > 0``
            concentrates shrinkage onto mode 2 (``time_factors``).
        cv_fraction: Fraction of tensor entries held out for single-restart
            speckled masked-entry EM cross-validation in ``[0.0, 0.5)``
            (``0.0`` skips; higher variance than the multi-restart main fit).
            Scaling uses observed entries only.
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`TCAResult` supporting attribute access, mapping access, and
        ``.to_dict()``.

    Raises:
        TypeError: If ``n_components`` is omitted, ``data`` has an unsupported
            type, or ``rng`` is invalid.
        ValueError: If ``data`` is boolean, complex, masked, DataFrame,
            non-finite, wrong ndim, has any axis ``< 2``, or contains negative
            values with ``nonnegative=True``; or if any hyperparameter or
            ``signal_class`` is invalid.

    References:
        Williams, A. H., Kim, T. H., Wang, F., Vyas, S., Ryu, S. I., Shenoy,
        K. V., Schnitzer, M., Kolda, T. G., & Ganguli, S. (2018). Unsupervised
        Discovery of Demixed, Low-Dimensional Neural Dynamics across Multiple
        Timescales through Tensor Component Analysis. Neuron, 98(6),
        1099-1115.e8. doi:10.1016/j.neuron.2018.05.015

        Kolda, T. G., & Bader, B. W. (2009). Tensor Decompositions and
        Applications. SIAM Review, 51(3), 455-500. doi:10.1137/07070111X
    """
    from ._tca import _compute_tca

    _check_signal_class("tensor_component_analysis", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "tensor_component_analysis")
    out = _compute_tca(
        data,
        n_components=n_components,
        nonnegative=nonnegative,
        n_restarts=n_restarts,
        max_iter=max_iter,
        tol=tol,
        ridge=ridge,
        cv_fraction=cv_fraction,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    out["params"]["surrogate_seed_entropy"] = int(seed_entropy)
    return TCAResult(**out)


