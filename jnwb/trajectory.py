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
