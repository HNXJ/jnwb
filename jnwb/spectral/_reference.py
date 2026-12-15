"""Re-referencing along a shaft: bipolar, Laplacian, voltage curvature and current source density."""

from typing import Optional
import numpy as np
from .._bins import refuse_nonfinite_times
from .._layout import require_channel_major


def _require_channel_permutation(
    channel_order: np.ndarray, n_channels: int, func_name: str
) -> np.ndarray:
    """Return ``channel_order`` as an index array, rejecting anything but a permutation.

    A short, long, or duplicated order silently dropped channels in ``bipolar_reference``
    and left rows of ``laplacian_reference``'s output unwritten, so the function returned
    whatever ``np.empty_like`` had been handed: two identical calls did not agree, and the
    uninitialised values (order 1e-297) are not distinguishable from a measured amplitude.
    """
    order = np.asarray(channel_order)
    if order.ndim != 1:
        raise ValueError(
            f"{func_name}: channel_order must be 1-D, got shape {order.shape}."
        )
    if not np.issubdtype(order.dtype, np.integer):
        raise ValueError(
            f"{func_name}: channel_order must be an integer index array, got dtype {order.dtype}."
        )
    if order.shape[0] != n_channels:
        raise ValueError(
            f"{func_name}: channel_order has {order.shape[0]} entries for {n_channels} "
            "channels; it must name every channel exactly once."
        )
    if not np.array_equal(np.sort(order), np.arange(n_channels)):
        raise ValueError(
            f"{func_name}: channel_order must be a permutation of range({n_channels}); "
            f"got {np.array2string(order, threshold=16)}. Repeated or out-of-range "
            "indices drop channels and leave the output partly uninitialised."
        )
    return order


def _validate_bad_channel_mask(
    bad_channel_mask: Optional[np.ndarray],
    n_channels: int,
    func_name: str,
) -> Optional[np.ndarray]:
    """Validate optional 1-D boolean ``bad_channel_mask`` of length ``n_channels``."""
    if bad_channel_mask is None:
        return None
    mask = np.asarray(bad_channel_mask, dtype=bool)
    if mask.ndim != 1 or mask.shape[0] != n_channels:
        raise ValueError(
            f"{func_name}: bad_channel_mask must be 1-D with length {n_channels}, got shape {mask.shape}."
        )
    return mask


def _refuse_nonfinite_good_channels(
    arr: np.ndarray,
    bad_mask: Optional[np.ndarray],
    axis: int,
    func_name: str,
    arg_name: str,
) -> None:
    """Refuse non-finite samples globally when unmasked, or on ``~bad_mask`` when masked."""
    if bad_mask is None:
        refuse_nonfinite_times(arr, func_name, arg_name)
        return
    good = ~bad_mask
    if not np.any(good):
        raise ValueError(f"{func_name}: all channels are marked bad in bad_channel_mask.")
    sl = [slice(None)] * arr.ndim
    sl[axis] = good
    refuse_nonfinite_times(arr[tuple(sl)], func_name, arg_name)


def common_average_reference(
    channel_data: np.ndarray,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
    mask_bad_output: bool = True,
) -> np.ndarray:
    """Common Average Reference (CAR) excluding masked bad contacts.

    Subtracts the mean across good (``~bad_channel_mask``) channels at each time
    sample from every channel. When ``bad_channel_mask`` is provided and
    ``mask_bad_output`` is ``True`` (default), bad output rows are set to ``NaN``.

    References:
        Ludwig et al. (2009), *J. Neurophysiol.*, doi:10.1152/jn.90989.2008.

    Args:
        channel_data: ``(n_channels, n_samples)`` LFP array, at least 2 channels.
        bad_channel_mask: Optional ``(n_channels,)`` bool mask of bad contacts to
            exclude from the common average.
        mask_bad_output: When ``True`` (default) and ``bad_channel_mask`` is given,
            set bad rows in the returned array to ``NaN``.

    Returns:
        ``(n_channels, n_samples)`` CAR-referenced array.

    Raises:
        ValueError: If ``channel_data`` is not 2-D, has fewer than 2 channels,
            ``bad_channel_mask`` is invalid or masks all channels, or good contacts
            contain non-finite values.
    """
    arr = np.asarray(channel_data, dtype=float)
    if arr.ndim != 2:
        raise ValueError(f"channel_data must be 2D (n_channels, n_samples), got shape {arr.shape}")
    if arr.shape[0] < 2:
        raise ValueError(f"common_average_reference needs at least 2 channels, got {arr.shape[0]}")
    bad = _validate_bad_channel_mask(bad_channel_mask, arr.shape[0], "common_average_reference")
    _refuse_nonfinite_good_channels(arr, bad, 0, "common_average_reference", "channel_data")
    good = slice(None) if bad is None else ~bad
    ref = np.mean(arr[good], axis=0, keepdims=True)
    out = arr - ref
    if bad is not None and mask_bad_output:
        out[bad, :] = np.nan
    return out


def common_median_reference(
    channel_data: np.ndarray,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
    mask_bad_output: bool = True,
) -> np.ndarray:
    """Common Median Reference (CMR) excluding masked bad contacts.

    Subtracts the median across good (``~bad_channel_mask``) channels at each time
    sample from every channel, providing robustness against residual unflagged
    single-channel outliers.

    References:
        Ludwig et al. (2009), *J. Neurophysiol.*, doi:10.1152/jn.90989.2008.

    Args:
        channel_data: ``(n_channels, n_samples)`` LFP array, at least 2 channels.
        bad_channel_mask: Optional ``(n_channels,)`` bool mask of bad contacts to
            exclude from the common median.
        mask_bad_output: When ``True`` (default) and ``bad_channel_mask`` is given,
            set bad rows in the returned array to ``NaN``.

    Returns:
        ``(n_channels, n_samples)`` CMR-referenced array.

    Raises:
        ValueError: If ``channel_data`` is not 2-D, has fewer than 2 channels,
            ``bad_channel_mask`` is invalid or masks all channels, or good contacts
            contain non-finite values.
    """
    arr = np.asarray(channel_data, dtype=float)
    if arr.ndim != 2:
        raise ValueError(f"channel_data must be 2D (n_channels, n_samples), got shape {arr.shape}")
    if arr.shape[0] < 2:
        raise ValueError(f"common_median_reference needs at least 2 channels, got {arr.shape[0]}")
    bad = _validate_bad_channel_mask(bad_channel_mask, arr.shape[0], "common_median_reference")
    _refuse_nonfinite_good_channels(arr, bad, 0, "common_median_reference", "channel_data")
    good = slice(None) if bad is None else ~bad
    ref = np.median(arr[good], axis=0, keepdims=True)
    out = arr - ref
    if bad is not None and mask_bad_output:
        out[bad, :] = np.nan
    return out


def bipolar_reference(
    channel_data: np.ndarray,
    channel_order: Optional[np.ndarray] = None,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Bipolar (adjacent-channel difference) re-reference along a probe's depth order.

    Each output channel i is ``data[order[i+1]] - data[order[i]]``, so a common
    signal present identically on adjacent contacts (shared reference, distant
    volume-conducted source) cancels; a genuine local generator does not.
    Output has one fewer channel than the input.

    Args:
        channel_data: (n_channels, n_samples) array, one row per electrode contact.
        channel_order: optional (n_channels,) index array giving depth order
            (shallow to deep or vice versa); defaults to row order as given.

    Returns:
        (n_channels - 1, n_samples) bipolar-referenced array.

    Raises:
        ValueError: If ``channel_data`` holds NaN or Inf, is not 2-D or has fewer than 2
            channels, or ``channel_order`` is not a permutation of ``range(n_channels)``.

    References:
        Bastos, A. M., et al. (2020). Layer and rhythm specificity for predictive routing.
        PNAS. doi:10.1073/pnas.2014868117 -- Experimental Procedures, "Local Field Potential
        Power, Coherence, and Granger Causality Analysis": sample-by-sample bipolar
        differences taken before coherence and Granger causality, because a common
        reference can make both spurious. The paper subtracts contacts 400 um apart; this
        function subtracts adjacent contacts.
    """
    channel_data = np.asarray(channel_data, dtype=float)
    if channel_data.ndim != 2:
        raise ValueError(f"channel_data must be 2D (n_channels, n_samples), got shape {channel_data.shape}")
    if channel_data.shape[0] < 2:
        raise ValueError(f"bipolar_reference needs at least 2 channels, got {channel_data.shape[0]}")
    bad = _validate_bad_channel_mask(bad_channel_mask, channel_data.shape[0], "bipolar_reference")
    _refuse_nonfinite_good_channels(channel_data, bad, 0, "bipolar_reference", "channel_data")
    order = (
        np.arange(channel_data.shape[0])
        if channel_order is None
        else _require_channel_permutation(
            channel_order, channel_data.shape[0], "bipolar_reference"
        )
    )
    ordered = channel_data[order]
    out = ordered[1:] - ordered[:-1]
    if bad is not None:
        bad_ord = bad[order]
        bad_pair = bad_ord[1:] | bad_ord[:-1]
        out[bad_pair, :] = np.nan
    return out


def laplacian_reference(
    channel_data: np.ndarray,
    channel_order: Optional[np.ndarray] = None,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    1D nearest-neighbor Laplacian re-reference along a probe's depth order.

    Output row ``order[i]`` holds ``data[order[i]] - mean(data[order[i-1]], data[order[i+1]])``
    for interior i, so each row keeps its input position; ``bipolar_reference`` returns its
    n - 1 rows in ``channel_order``.
    Like ``bipolar_reference``, this cancels signal shared identically across
    neighboring contacts (shared reference / distant volume conduction) while
    preserving a source local to one contact. Edge channels (first/last in
    ``channel_order``) use their single available neighbor instead of a two-
    neighbor mean.

    Args:
        channel_data: (n_channels, n_samples) array, one row per electrode contact.
        channel_order: optional (n_channels,) index array giving depth order;
            defaults to row order as given.

    Returns:
        (n_channels, n_samples) Laplacian-referenced array, same channel count
        as input (unlike ``bipolar_reference``, which drops one channel).

    Raises:
        ValueError: If ``channel_data`` is not 2-D, has fewer than 2 channels, or
            ``channel_order`` is not a permutation of ``range(n_channels)``.

    References:
        Nicholson, C., & Freeman, J. A. (1975). Theory of current source-density
        analysis and determination of conductivity tensor for anuran cerebellum.
        J. Neurophysiol. doi:10.1152/jn.1975.38.2.356 -- the three-point second
        difference of the potential along the shaft. Each interior output is
        data minus the neighbor mean, which is -1/2 times that difference, with
        no pitch or conductivity scaling; edge channels subtract their single
        neighbor, a first difference, and the output keeps every channel.
    """
    channel_data = np.asarray(channel_data, dtype=float)
    if channel_data.ndim != 2:
        raise ValueError(f"channel_data must be 2D (n_channels, n_samples), got shape {channel_data.shape}")
    bad = _validate_bad_channel_mask(bad_channel_mask, channel_data.shape[0], "laplacian_reference")
    _refuse_nonfinite_good_channels(channel_data, bad, 0, "laplacian_reference", "channel_data")
    order = (
        np.arange(channel_data.shape[0])
        if channel_order is None
        else _require_channel_permutation(
            channel_order, channel_data.shape[0], "laplacian_reference"
        )
    )
    ordered = channel_data[order]
    n_ch = ordered.shape[0]
    if n_ch < 2:
        # A single contact has no neighbour; this returned the channel minus itself (zeros).
        raise ValueError(f"laplacian_reference needs at least 2 channels, got {n_ch}")
    out = np.empty_like(ordered)
    bad_ord = None if bad is None else bad[order]
    for i in range(n_ch):
        if i == 0:
            if bad_ord is not None and (bad_ord[0] or bad_ord[1]):
                out[i] = np.nan
                continue
            neighbor_mean = ordered[1] if n_ch > 1 else ordered[0]
        elif i == n_ch - 1:
            if bad_ord is not None and (bad_ord[i] or bad_ord[i - 1]):
                out[i] = np.nan
                continue
            neighbor_mean = ordered[i - 1]
        else:
            if bad_ord is not None and (bad_ord[i] or bad_ord[i - 1] or bad_ord[i + 1]):
                out[i] = np.nan
                continue
            neighbor_mean = 0.5 * (ordered[i - 1] + ordered[i + 1])
        out[i] = ordered[i] - neighbor_mean
    # Result is in `order` order; un-permute back to original channel positions.
    result = np.empty_like(out)
    result[order] = out
    return result


def voltage_curvature_1d(
    lfp_matrix: np.ndarray,
    pitch_um: float,
    axis: int = 0,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Compute the discrete second spatial derivative of extracellular potential along a laminar probe.

    Estimates spatial voltage curvature (Nicholson & Freeman, 1975):
        Curvature(z_i) = (V[i+1] - 2*V[i] + V[i-1]) / (pitch_um * 1e-6)^2

    Scientific Distinction:
        Voltage curvature is the purely electrical second derivative (in V/m^2 when potential is in Volts).
        It does NOT assume a tissue conductivity tensor and is NOT physical Current Source Density (CSD).
        To compute physical CSD in A/m^3, call ``current_source_density_1d(..., conductivity_s_per_m=...)``.

    Args:
        lfp_matrix: 2D array of continuous local field potentials in Volts (V),
            with shape (n_channels, n_times) when axis=0. Minimum 3 channels required.
        pitch_um: Inter-contact spacing (electrode pitch) in micrometers (um). Must be strictly positive.
        axis: Spatial/channel axis along which to take the second derivative (default: 0).

    Returns:
        Curvature array in V/m^2 with 2 fewer channels along `axis` than `lfp_matrix`
        (interior channels 1 to N-2).

    Raises:
        ValueError: If `pitch_um` is NaN, infinite or `<= 0`, or number of channels along `axis` is less than 3.

    References:
        Nicholson, C., & Freeman, J. A. (1975). Theory of current source-density analysis
        and determination of conductivity tensor for anuran cerebellum. J. Neurophysiol.
        doi:10.1152/jn.1975.38.2.356 -- the second spatial derivative of the potential
        that current source density scales by -sigma, here as the three-point difference.
    """
    if not np.isfinite(pitch_um) or pitch_um <= 0:
        raise ValueError(
            f"voltage_curvature_1d: pitch_um must be finite and strictly positive (um); got {pitch_um!r}."
        )
    arr = np.asarray(lfp_matrix, dtype=float)
    # Before the count is read as a contact count, check it can be one. `bandpass_filter`
    # defaults axis=-1 and this function defaults axis=0, so the obvious two-call chain hands
    # the second derivative a time axis and neither call raised.
    require_channel_major(
        arr, axis, "voltage_curvature_1d", pitch_um=pitch_um, argument="lfp_matrix"
    )
    n_ch = arr.shape[axis]
    if n_ch < 3:
        raise ValueError(f"Voltage curvature requires at least 3 channels along spatial axis; got {n_ch}.")
    bad = _validate_bad_channel_mask(bad_channel_mask, n_ch, "voltage_curvature_1d")
    _refuse_nonfinite_good_channels(arr, bad, axis, "voltage_curvature_1d", "lfp_matrix")

    pitch_m = pitch_um * 1e-6
    delta_z2 = pitch_m ** 2

    # Second spatial difference: (V[i+1] - 2*V[i] + V[i-1]) / delta_z2
    sl_prev = [slice(None)] * arr.ndim
    sl_curr = [slice(None)] * arr.ndim
    sl_next = [slice(None)] * arr.ndim

    sl_prev[axis] = slice(0, n_ch - 2)
    sl_curr[axis] = slice(1, n_ch - 1)
    sl_next[axis] = slice(2, n_ch)

    d2v = (arr[tuple(sl_next)] - 2.0 * arr[tuple(sl_curr)] + arr[tuple(sl_prev)]) / delta_z2
    if bad is not None:
        bad_triplet = bad[:-2] | bad[1:-1] | bad[2:]
        sl_out = [slice(None)] * d2v.ndim
        sl_out[axis] = bad_triplet
        d2v[tuple(sl_out)] = np.nan
    return d2v


def current_source_density_1d(
    lfp_matrix: np.ndarray,
    pitch_um: float,
    conductivity_s_per_m: float,
    axis: int = 0,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Compute physical 1D Current Source Density (CSD) along a laminar electrode array.

    Physical CSD models transmembrane current sources and sinks per unit volume via Poisson's equation
    in an assumed isotropic, homogeneous extracellular medium:
        CSD(z_i) = -sigma * d^2V / dz^2
                 ≈ -conductivity_s_per_m * (V[i+1] - 2*V[i] + V[i-1]) / (pitch_um * 1e-6)^2

    Sign Convention:
        - Negative values indicate a CURRENT SINK (inward transmembrane current, e.g. excitatory synaptic input).
        - Positive values indicate a CURRENT SOURCE (outward passive/return current).

    Dimensional Invariant:
        Potential V must be in Volts (V).
        Pitch must be in micrometers (um, converted to m).
        Conductivity must be explicitly supplied in Siemens per meter (S/m).
        Output is returned in SI physical units: Amperes per cubic meter (A/m^3).
        (Note: 1 A/m^3 = 10^-3 uA/mm^3 = 1 nA/mm^3).

    Args:
        lfp_matrix: 2D array of continuous local field potentials in Volts (V),
            with shape (n_channels, n_times) when axis=0. Minimum 3 channels required.
        pitch_um: Inter-contact spacing in micrometers (um). Must be strictly positive.
        conductivity_s_per_m: Extracellular tissue conductivity in S/m (e.g. 0.3 to 0.4 S/m in mammalian cortex).
            Required argument; never defaulted. Must be strictly positive.
        axis: Spatial/channel axis along probe depth (default: 0).

    Returns:
        Array of physical Current Source Density in A/m^3, with 2 fewer channels along `axis`.

    Raises:
        ValueError: If `pitch_um` or `conductivity_s_per_m` is NaN, infinite or `<= 0`, or
            channel count < 3.

    References:
        Nicholson, C., & Freeman, J. A. (1975). Theory of current source-density analysis
        and determination of conductivity tensor for anuran cerebellum. J. Neurophysiol.
        doi:10.1152/jn.1975.38.2.356 -- current source density as -sigma times the second
        spatial derivative of the potential, in one dimension with homogeneous conductivity.
    """
    if not np.isfinite(conductivity_s_per_m) or conductivity_s_per_m <= 0:
        raise ValueError(
            "current_source_density_1d: conductivity_s_per_m must be finite and strictly positive "
            f"(S/m); got {conductivity_s_per_m!r}. "
            "CSD is physically undefined without positive conductivity."
        )
    curvature = voltage_curvature_1d(
        lfp_matrix, pitch_um=pitch_um, axis=axis, bad_channel_mask=bad_channel_mask
    )
    return -conductivity_s_per_m * curvature
