"""Direct analysis wrappers over ``jnwb`` core engines for MNE objects."""

from __future__ import annotations

from typing import Any

import numpy as np

from jnwb.devour._mne_impl import _classify_mne_object, _import_mne, _resolve_picks_mne
from jnwb.mne._io import get_data
from jnwb.nwb_write import UndeclaredUnitError


def _dispatch_psd(data: np.ndarray, fs_hz: float, estimator: str, kwargs: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    if estimator == "welch":
        from jnwb.spectral._psd import compute_psd as _core_psd

        return _core_psd(data, fs=fs_hz, axis=-1, **kwargs)
    if estimator == "multitaper":
        from jnwb.spectral._psd import compute_multitaper_psd as _core_mt_psd

        return _core_mt_psd(data, fs=fs_hz, axis=-1, **kwargs)
    raise ValueError(f"unknown PSD estimator {estimator!r}; expected 'welch' or 'multitaper'")


def compute_psd(
    obj: Any,
    *,
    estimator: str = "welch",
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute Welch or multitaper PSD on an MNE object via ``jnwb.spectral``."""
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    return _dispatch_psd(view.data, view.fs_hz, estimator, kwargs)


def _dispatch_tfr(
    data: np.ndarray,
    fs_hz: float,
    freqs: Any,
    n_cycles: float,
    streaming: bool,
    kind: str,
    kwargs: dict[str, Any],
) -> Any:
    from jnwb.tfr import complex_tfr as _core_tfr

    freq_arr = np.asarray(freqs, dtype=np.float64)
    if streaming and kind == "epochs":
        from jnwb.tfr_accumulator import TFRAccumulator

        n_epochs, n_ch, n_times = data.shape
        acc = TFRAccumulator((n_ch, freq_arr.size, n_times))
        for ep in range(n_epochs):
            ep_res = _core_tfr(data[ep], fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
            acc.add_trial(ep_res.z, valid=ep_res.coi_mask)
        return acc
    return _core_tfr(data, fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)


def compute_tfr(
    obj: Any,
    freqs: Any,
    *,
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    n_cycles: float = 7.0,
    streaming: bool = False,
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Compute Morlet TFR (or streaming ``TFRAccumulator`` over epochs) via ``jnwb.tfr``."""
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    return _dispatch_tfr(view.data, view.fs_hz, freqs, n_cycles, streaming, view.kind, kwargs)


def _collapse_region(arr: np.ndarray) -> np.ndarray:
    if arr.ndim == 2:
        return arr[0] if arr.shape[0] == 1 else arr.mean(axis=0)
    if arr.ndim == 3:
        return arr[:, 0, :] if arr.shape[1] == 1 else arr.mean(axis=1)
    return arr


def _dispatch_connectivity(
    x: np.ndarray,
    y: np.ndarray,
    fs_hz: float,
    method: str,
    kwargs: dict[str, Any],
) -> Any:
    if method == "wpli":
        from jnwb.spectral._coupling import wpli as _wpli

        return _wpli(x, y, fs=fs_hz, **kwargs)
    if method == "imaginary_coherency":
        from jnwb.spectral._coupling import imaginary_coherency as _icoh

        return _icoh(x, y, fs=fs_hz, **kwargs)
    if method == "cross_area_coherence":
        from jnwb.spectral._coupling import cross_area_coherence as _coh

        return _coh(x, y, fs=fs_hz, **kwargs)
    if method == "granger":
        from jnwb.connectivity._granger import granger as _granger

        return _granger(x, y, **kwargs)
    if method == "granger_spectral":
        from jnwb.connectivity._granger import granger_spectral as _gspec

        return _gspec(x, y, fs=fs_hz, **kwargs)
    if method == "phase_slope_index":
        from jnwb.connectivity._psi import phase_slope_index as _psi

        return _psi(x, y, fs=fs_hz, **kwargs)
    if method == "transfer_entropy":
        from jnwb.connectivity._transfer_entropy import transfer_entropy as _te

        return _te(x, y, **kwargs)
    raise ValueError(f"unknown connectivity method {method!r}")


def connectivity(
    obj: Any,
    *,
    method: str,
    picks_a: Any,
    picks_b: Any,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Compute coupling or directed connectivity between ``picks_a`` and ``picks_b``."""
    view_a = get_data(
        obj,
        picks=picks_a,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    view_b = get_data(
        obj,
        picks=picks_b,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    sig_a = _collapse_region(view_a.data)
    sig_b = _collapse_region(view_b.data)
    return _dispatch_connectivity(sig_a, sig_b, view_a.fs_hz, method, kwargs)


def geometry_from_mne(
    obj: Any,
    *,
    picks: Any = None,
    units: str = "m",
    exclude_bads: bool = False,
    strict_linear: bool = True,
) -> Any:
    """Build a ``ProbeGeometry`` (in micrometers) from MNE ``info['chs'][i]['loc'][:3]``."""
    mne = _import_mne()
    _classify_mne_object(obj, mne)
    indices = _resolve_picks_mne(obj, picks, exclude_bads=exclude_bads, mne=mne)
    chs = obj.info.get("chs", []) if hasattr(obj, "info") else []
    if len(chs) <= max(indices):
        raise ValueError("obj.info['chs'] is missing selected channel metadata")
    coords = np.empty((len(indices), 3), dtype=np.float64)
    for row_i, ch_idx in enumerate(indices):
        loc = chs[ch_idx].get("loc")
        if loc is None or len(loc) < 3:
            raise ValueError(f"channel {obj.ch_names[ch_idx]!r} is missing 3D loc coordinates")
        coords[row_i] = np.asarray(loc[:3], dtype=np.float64)
    if not np.all(np.isfinite(coords)):
        raise ValueError("MNE channel coordinates contain NaN or infinite values")
    if np.allclose(coords, 0.0):
        raise ValueError("MNE channel coordinates are all zero; pass explicit geometry or pitch_um")
    from jnwb.addressing import probe_geometry

    return probe_geometry(coords, units=units, strict_linear=strict_linear)


def _apply_geometry_order(data: np.ndarray, geometry: Any, channel_axis: int) -> np.ndarray:
    order = getattr(geometry, "linear_order", None) if geometry is not None else None
    if order is None:
        return data
    order_arr = np.asarray(order, dtype=np.intp)
    if order_arr.ndim != 1 or order_arr.size != data.shape[channel_axis]:
        raise ValueError(
            f"geometry.linear_order length {order_arr.size} != channel count {data.shape[channel_axis]}"
        )
    return np.take(data, order_arr, axis=channel_axis)


def _require_pitch(geometry: Any, pitch_um: float | None, method: str) -> float:
    if pitch_um is not None:
        return float(pitch_um)
    if geometry is not None:
        for attr in ("nominal_pitch", "pitch", "nominal_pitch_um"):
            val = getattr(geometry, attr, None)
            if val is not None:
                return float(val)
        pos = getattr(geometry, "contact_positions", None)
        if pos is not None and len(pos) >= 2:
            return float(np.median(np.linalg.norm(np.diff(np.asarray(pos, dtype=float), axis=0), axis=1)))
    raise ValueError(f"laminar(method={method!r}) requires explicit geometry or pitch_um")


def _dispatch_laminar(
    data: np.ndarray,
    fs_hz: float,
    method: str,
    geometry: Any,
    pitch_um: float | None,
    kind: str,
    kwargs: dict[str, Any],
) -> Any:
    if method in ("vflip", "xflip", "zflip", "curate") and data.ndim != 2:
        raise ValueError(
            f"laminar(method={method!r}) requires 2-D (n_channels, n_times) input; "
            f"got {data.ndim}-D {kind!r} data"
        )
    if method == "vflip":
        from jnwb.laminar._vflip import vflip_from_lfp as _vflip

        return _vflip(data, fs=fs_hz, probe_geometry=geometry, contact_spacing_um=pitch_um, **kwargs)
    if method == "vflip2":
        from jnwb.laminar._vflip2 import vflip2_from_lfp as _vflip2

        p_um = _require_pitch(geometry, pitch_um, method)
        ch_axis = 1 if data.ndim == 3 else 0
        ordered = _apply_geometry_order(data, geometry, ch_axis)
        if ordered.ndim == 3:
            ordered = np.transpose(ordered, (1, 2, 0))
        return _vflip2(ordered, fs=fs_hz, contact_spacing_um=p_um, **kwargs)
    if method == "xflip":
        from jnwb.laminar._xflip import xflip as _xflip

        ordered = _apply_geometry_order(data, geometry, 0)
        return _xflip(ordered, **kwargs)
    if method == "zflip":
        from jnwb.laminar._zflip import zflip as _zflip

        p_um = _require_pitch(geometry, pitch_um, method)
        ordered = _apply_geometry_order(data, geometry, 0)
        return _zflip(ordered, fs=fs_hz, pitch_um=p_um, **kwargs)
    if method == "csd":
        from jnwb.spectral._reference import current_source_density_1d as _csd

        p_um = _require_pitch(geometry, pitch_um, method)
        ch_axis = 1 if data.ndim == 3 else 0
        ordered = _apply_geometry_order(data, geometry, ch_axis)
        csd_kwargs = dict(kwargs)
        if ordered.ndim == 3:
            csd_kwargs.setdefault("axis", 1)
        return _csd(ordered, pitch_um=p_um, **csd_kwargs)
    if method == "curate":
        from jnwb.laminar_curation import curate_and_label as _curate

        p_um = _require_pitch(geometry, pitch_um, method)
        ordered = _apply_geometry_order(data, geometry, 0)
        return _curate(ordered, fs=fs_hz, pitch_um=p_um, **kwargs)
    raise ValueError(f"unknown laminar method {method!r}")


def _check_interior_bad_gap(obj: Any, picks: Any, mne: Any) -> None:
    bads = set(str(b) for b in (obj.info.get("bads", []) if hasattr(obj, "info") else ()))
    if not bads:
        return
    all_idx = _resolve_picks_mne(obj, picks, exclude_bads=False, mne=mne)
    kept_flags = [str(obj.ch_names[i]) not in bads for i in all_idx]
    if all(kept_flags):
        return
    first_kept = next((pos for pos, ok in enumerate(kept_flags) if ok), None)
    last_kept = next((pos for pos in range(len(kept_flags) - 1, -1, -1) if kept_flags[pos]), None)
    if first_kept is not None and last_kept is not None:
        if any(not kept_flags[pos] for pos in range(first_kept + 1, last_kept)):
            raise ValueError(
                "excluding interior bad channels breaks uniform pitch_um spacing; "
                "pass exclude_bads=False or an explicit geometry"
            )


def laminar(
    obj: Any,
    *,
    method: str,
    geometry: Any = None,
    pitch_um: float | None = None,
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = False,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Run laminar depth estimation (vFLIP, vFLIP2, xFLIP, zFLIP, CSD, curation) on MNE data."""
    if method == "csd" and unit != "V":
        raise UndeclaredUnitError(
            f"laminar(method='csd') requires Volt-scaled input (unit='V'), got unit={unit!r}"
        )
    if exclude_bads and geometry is None and method in ("csd", "curate", "zflip", "vflip2"):
        _check_interior_bad_gap(obj, picks, _import_mne())
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    return _dispatch_laminar(view.data, view.fs_hz, method, geometry, pitch_um, view.kind, kwargs)


def _dispatch_artifacts(data: np.ndarray, kind: str, scope: str, kwargs: dict[str, Any]) -> Any:
    if scope == "channels":
        from jnwb.artifact_detection import (
            bad_channels_from_correlation,
            channel_correlation_matrix,
        )

        arr = data
        if arr.ndim == 3:
            n_ep, n_ch, n_t = arr.shape
            arr = np.transpose(arr, (1, 0, 2)).reshape(n_ch, n_ep * n_t)
        mat = channel_correlation_matrix(arr)
        return bad_channels_from_correlation(mat, **kwargs)
    if scope == "trials":
        if kind != "epochs":
            raise ValueError("detect_artifacts(scope='trials') requires BaseEpochs input")
        from jnwb.artifact_detection import (
            bad_trials_single_channel,
            consensus_bad_trials,
        )

        cons_kwargs = {}
        trial_kwargs = dict(kwargs)
        if "min_frac_channels" in trial_kwargs:
            cons_kwargs["min_frac_channels"] = trial_kwargs.pop("min_frac_channels")
        n_ep, n_ch, n_t = data.shape
        flags = np.stack(
            [bad_trials_single_channel(data[:, ch, :], **trial_kwargs)[0] for ch in range(n_ch)],
            axis=0,
        )
        return consensus_bad_trials(flags, **cons_kwargs)
    raise ValueError(f"unknown artifact scope {scope!r}; expected 'channels' or 'trials'")


def detect_artifacts(
    obj: Any,
    *,
    scope: str = "channels",
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = False,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Detect bad channels or consensus bad trials on an MNE object via ``jnwb.artifact_detection``."""
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    return _dispatch_artifacts(view.data, view.kind, scope, kwargs)
