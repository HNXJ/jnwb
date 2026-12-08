"""Direct analysis wrappers over ``jnwb`` core engines for MNE objects."""

from __future__ import annotations

from typing import Any

import numpy as np

from jnwb.mne._io import get_data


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
    kwargs: dict[str, Any],
) -> Any:
    if method == "vflip":
        from jnwb.laminar._vflip import vflip_from_lfp as _vflip

        return _vflip(data, fs=fs_hz, probe_geometry=geometry, contact_spacing_um=pitch_um, **kwargs)
    if method == "vflip2":
        from jnwb.laminar._vflip2 import vflip2_from_lfp as _vflip2

        p_um = pitch_um if pitch_um is not None else (
            getattr(geometry, "nominal_pitch", None) if geometry is not None else None
        )
        return _vflip2(data, fs=fs_hz, contact_spacing_um=p_um, **kwargs)
    if method == "xflip":
        from jnwb.laminar._xflip import xflip as _xflip

        return _xflip(data, **kwargs)
    if method == "zflip":
        from jnwb.laminar._zflip import zflip as _zflip

        p_um = _require_pitch(geometry, pitch_um, method)
        return _zflip(data, fs=fs_hz, pitch_um=p_um, **kwargs)
    if method == "csd":
        from jnwb.spectral._reference import current_source_density_1d as _csd

        p_um = _require_pitch(geometry, pitch_um, method)
        return _csd(data, pitch_um=p_um, **kwargs)
    if method == "curate":
        from jnwb.laminar_curation import curate_and_label as _curate

        p_um = _require_pitch(geometry, pitch_um, method)
        return _curate(data, fs=fs_hz, pitch_um=p_um, **kwargs)
    raise ValueError(f"unknown laminar method {method!r}")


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
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Run laminar depth estimation (vFLIP, vFLIP2, xFLIP, zFLIP, CSD, curation) on MNE data."""
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    return _dispatch_laminar(view.data, view.fs_hz, method, geometry, pitch_um, kwargs)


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
