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
            proj_np, V_np, S_np = _svd_torch_cuda(X_scaled, n_components=actual_components)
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


def _svd_torch_cuda(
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
