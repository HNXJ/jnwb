"""Direct analysis wrappers over ``jnwb`` core engines for MNE objects."""

from __future__ import annotations

from dataclasses import replace
import math
import os
from pathlib import Path
from typing import Any
import warnings

import numpy as np

from jnwb.devour._mne_impl import (
    _check_unapplied_projs,
    _classify_mne_object,
    _import_mne,
    _resolve_picks_mne,
    _validate_volt_channels,
)
from jnwb.mne._io import _OUTPUT_UNIT_SCALE, _slice_bounds, get_data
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


def _prepare_streaming_tfr_meta(
    obj: Any,
    picks: Any,
    start_s: float | None,
    stop_s: float | None,
    unit: str,
    exclude_bads: bool,
    allow_unapplied_projs: bool,
) -> tuple[str, list[int], float, float, int, int, np.ndarray]:
    if unit not in _OUTPUT_UNIT_SCALE:
        raise UndeclaredUnitError(f"unsupported unit {unit!r}; expected 'V', 'mV', or 'uV'")
    mne = _import_mne()
    kind = _classify_mne_object(obj, mne)
    _check_unapplied_projs(obj, allow_unapplied_projs)
    indices = _resolve_picks_mne(obj, picks, exclude_bads=exclude_bads, mne=mne)
    _validate_volt_channels(obj, indices)
    fs_hz = float(obj.info["sfreq"])
    t0 = float(obj.times[0]) if len(obj.times) > 0 else 0.0
    start_idx, stop_idx = _slice_bounds(len(obj.times), fs_hz, t0, start_s, stop_s)
    times_s = np.asarray(obj.times[start_idx:stop_idx], dtype=np.float64)
    return kind, indices, fs_hz, _OUTPUT_UNIT_SCALE[unit], start_idx, stop_idx, times_s


def _stream_epochs_tfr(
    obj: Any,
    indices: list[int],
    fs_hz: float,
    scale: float,
    start_idx: int,
    stop_idx: int,
    freq_arr: np.ndarray,
    n_cycles: Any,
    kwargs: dict[str, Any],
) -> Any:
    from jnwb.tfr import complex_tfr as _core_tfr
    from jnwb.tfr_accumulator import TFRAccumulator

    n_times = stop_idx - start_idx
    acc = TFRAccumulator((len(indices), freq_arr.size, n_times))
    if getattr(obj, "preload", False) and getattr(obj, "_data", None) is not None:
        raw_data = obj._data
        for ep_i in range(raw_data.shape[0]):
            ep_arr = np.asarray(raw_data[ep_i, indices, start_idx:stop_idx], dtype=np.float64)
            if scale != 1.0:
                ep_arr = ep_arr * scale
            ep_res = _core_tfr(ep_arr, fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
            acc.add_trial(ep_res.z, valid=ep_res.coi_mask)
        return acc
    for ep_full in obj:
        ep_arr = np.asarray(ep_full[indices, start_idx:stop_idx], dtype=np.float64)
        if scale != 1.0:
            ep_arr = ep_arr * scale
        ep_res = _core_tfr(ep_arr, fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
        acc.add_trial(ep_res.z, valid=ep_res.coi_mask)
    return acc


def _stream_raw_tfr(
    obj: Any,
    indices: list[int],
    fs_hz: float,
    scale: float,
    unit: str,
    start_idx: int,
    stop_idx: int,
    times_s: np.ndarray,
    freq_arr: np.ndarray,
    n_cycles: Any,
    chunk_samples: int,
    out_path: str | os.PathLike | None,
    kwargs: dict[str, Any],
) -> Any:
    from jnwb.tfr import ComplexTFR, _build_coi_mask, complex_tfr as _core_tfr, morlet_wavelet

    n_ch = len(indices)
    n_times = stop_idx - start_idx
    step = max(1, int(chunk_samples))
    if step >= n_times and out_path is None:
        arr = np.asarray(obj.get_data(picks=indices, start=start_idx, stop=stop_idx), dtype=np.float64)
        if scale != 1.0:
            arr = arr * scale
        res = _core_tfr(arr, fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
        return replace(res, times=times_s.copy())

    if freq_arr.ndim != 1 or freq_arr.size == 0 or not np.all(np.isfinite(freq_arr)) or np.any(freq_arr <= 0.0):
        raise ValueError("compute_tfr: freqs must be a non-empty 1-D finite positive array.")
    nc_arr = np.broadcast_to(np.asarray(n_cycles, dtype=np.float64), freq_arr.shape)
    if not np.all(np.isfinite(nc_arr)) or np.any(nc_arr <= 0.0):
        raise ValueError("compute_tfr: n_cycles must be finite and positive.")
    cutoff_sigma = float(kwargs.get("cutoff_sigma", 4.0))
    pad = int(math.ceil(cutoff_sigma * float(np.max(nc_arr / (2.0 * np.pi * freq_arr))) * fs_hz)) + 4
    norm = str(kwargs.get("normalization", "amplitude"))

    if out_path is not None:
        import h5py
        import os

        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_dest = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
        first_res: Any = None
        try:
            with h5py.File(tmp_dest, "w") as h5f:
                ds_z = None
                for c0 in range(start_idx, stop_idx, step):
                    c1 = min(stop_idx, c0 + step)
                    r0 = max(start_idx, c0 - pad)
                    r1 = min(stop_idx, c1 + pad)
                    blk = np.asarray(obj.get_data(picks=indices, start=r0, stop=r1), dtype=np.float64)
                    if scale != 1.0:
                        blk = blk * scale
                    chunk_res = _core_tfr(blk, fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
                    if ds_z is None:
                        first_res = chunk_res
                        chunks = (1, freq_arr.size, min(step, n_times))
                        ds_z = h5f.create_dataset(
                            "z", shape=(n_ch, freq_arr.size, n_times), dtype=chunk_res.z.dtype, chunks=chunks
                        )
                    s0 = c0 - r0
                    s1 = c1 - r0
                    ds_z[:, :, c0 - start_idx : c1 - start_idx] = chunk_res.z[:, :, s0:s1]
                assert first_res is not None
                kernels = [
                    morlet_wavelet(
                        f0_hz=float(f), fs=fs_hz, n_cycles=float(nc),
                        normalization=norm, cutoff_sigma=cutoff_sigma,
                    )[0]
                    for f, nc in zip(first_res.freqs, first_res.n_cycles)
                ]
                coi_2d = _build_coi_mask(
                    first_res.freqs, first_res.n_cycles, kernels, n_times,
                    kwargs.get("coi_sigma", None), fs_hz, (), (), (1, freq_arr.size, n_times),
                )[0]
                ds_coi = h5f.create_dataset(
                    "coi_mask", shape=(n_ch, freq_arr.size, n_times), dtype=bool,
                    chunks=(1, freq_arr.size, min(step, n_times)),
                )
                for ch_i in range(n_ch):
                    ds_coi[ch_i, :, :] = coi_2d
                h5f.create_dataset("freqs", data=first_res.freqs)
                h5f.create_dataset("times", data=times_s)
                h5f.attrs["fs"] = float(first_res.fs)
                h5f.attrs["n_cycles"] = np.asarray(first_res.n_cycles, dtype=np.float64)
                h5f.attrs["normalization"] = str(first_res.normalization)
                h5f.attrs["device"] = str(first_res.device)
                h5f.attrs["ch_names"] = [str(obj.ch_names[i]) for i in indices]
                h5f.attrs["unit"] = str(unit)
            os.replace(tmp_dest, dest)
        except BaseException:
            if tmp_dest.exists():
                tmp_dest.unlink()
            raise
        return dest

    z_out: np.ndarray | None = None
    first_res = None
    for c0 in range(start_idx, stop_idx, step):
        c1 = min(stop_idx, c0 + step)
        r0 = max(start_idx, c0 - pad)
        r1 = min(stop_idx, c1 + pad)
        blk = np.asarray(obj.get_data(picks=indices, start=r0, stop=r1), dtype=np.float64)
        if scale != 1.0:
            blk = blk * scale
        chunk_res = _core_tfr(blk, fs=fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
        if z_out is None:
            z_out = np.empty((n_ch, freq_arr.size, n_times), dtype=chunk_res.z.dtype)
            first_res = chunk_res
        s0 = c0 - r0
        s1 = c1 - r0
        z_out[:, :, c0 - start_idx : c1 - start_idx] = chunk_res.z[:, :, s0:s1]
    assert z_out is not None and first_res is not None
    kernels = [
        morlet_wavelet(
            f0_hz=float(f),
            fs=fs_hz,
            n_cycles=float(nc),
            normalization=norm,
            cutoff_sigma=cutoff_sigma,
        )[0]
        for f, nc in zip(first_res.freqs, first_res.n_cycles)
    ]
    coi_out = _build_coi_mask(
        first_res.freqs,
        first_res.n_cycles,
        kernels,
        n_times,
        kwargs.get("coi_sigma", None),
        fs_hz,
        (n_ch,),
        (),
        z_out.shape,
    )
    return ComplexTFR(
        z=z_out,
        freqs=first_res.freqs,
        times=times_s.copy(),
        coi_mask=coi_out,
        fs=first_res.fs,
        n_cycles=first_res.n_cycles,
        normalization=first_res.normalization,
        device=first_res.device,
    )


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
    chunk_samples: int = 16384,
    out_path: str | os.PathLike | None = None,
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Compute Morlet TFR (or streaming ``TFRAccumulator`` / chunked ``ComplexTFR`` / HDF5 sink) via ``jnwb.tfr``."""
    from jnwb.tfr import complex_tfr as _core_tfr

    if out_path is not None and not streaming:
        raise ValueError("compute_tfr: out_path requires streaming=True.")
    freq_arr = np.asarray(freqs, dtype=np.float64)
    if streaming:
        kind, indices, fs_hz, scale, start_idx, stop_idx, times_s = _prepare_streaming_tfr_meta(
            obj, picks, start_s, stop_s, unit, exclude_bads, allow_unapplied_projs
        )
        if kind == "epochs":
            if out_path is not None:
                raise ValueError("compute_tfr: out_path is only supported for streaming Raw inputs.")
            return _stream_epochs_tfr(
                obj, indices, fs_hz, scale, start_idx, stop_idx, freq_arr, n_cycles, kwargs
            )
        if kind == "raw":
            return _stream_raw_tfr(
                obj,
                indices,
                fs_hz,
                scale,
                unit,
                start_idx,
                stop_idx,
                times_s,
                freq_arr,
                n_cycles,
                chunk_samples,
                out_path,
                kwargs,
            )
        if out_path is not None:
            raise ValueError("compute_tfr: out_path is only supported for BaseRaw with streaming=True.")
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    res = _core_tfr(view.data, fs=view.fs_hz, freqs_hz=freq_arr, n_cycles=n_cycles, **kwargs)
    return replace(res, times=view.times_s.copy())


def _collapse_region(arr: np.ndarray, *, label: str = "picks", caller: str = "connectivity") -> np.ndarray:
    if arr.ndim == 2:
        if arr.shape[0] > 1:
            warnings.warn(
                f"{caller}: averaging {arr.shape[0]} channels in {label}; "
                "opposite-polarity dipoles may cancel",
                UserWarning,
                stacklevel=3,
            )
            return arr.mean(axis=0)
        return arr[0]
    if arr.ndim == 3:
        if arr.shape[1] > 1:
            warnings.warn(
                f"{caller}: averaging {arr.shape[1]} channels in {label}; "
                "opposite-polarity dipoles may cancel",
                UserWarning,
                stacklevel=3,
            )
            return arr.mean(axis=1)
        return arr[:, 0, :]
    return arr


def _dispatch_connectivity(
    x: np.ndarray,
    y: np.ndarray,
    fs_hz: float,
    method: str,
    kwargs: dict[str, Any],
) -> Any:
    sig_kw = {**kwargs, "signal_class": kwargs.get("signal_class", "lfp")}
    if method == "wpli":
        from jnwb.spectral._coupling import wpli as _wpli

        return _wpli(x, y, fs=fs_hz, **kwargs)
    if method == "imaginary_coherency":
        from jnwb.spectral._coupling import imaginary_coherency as _icoh

        return _icoh(x, y, fs=fs_hz, **sig_kw)
    if method == "cross_area_coherence":
        from jnwb.spectral._coupling import cross_area_coherence as _coh

        return _coh(x, y, fs=fs_hz, **kwargs)
    if method == "granger":
        from jnwb.connectivity._granger import granger as _granger

        return _granger(x, y, **sig_kw)
    if method == "granger_spectral":
        from jnwb.connectivity._granger import granger_spectral as _gspec

        return _gspec(x, y, fs=fs_hz, **sig_kw)
    if method == "phase_slope_index":
        from jnwb.connectivity._psi import phase_slope_index as _psi

        return _psi(x, y, fs=fs_hz, **sig_kw)
    if method == "transfer_entropy":
        from jnwb.connectivity._transfer_entropy import transfer_entropy as _te

        return _te(x, y, **sig_kw)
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
    if method in ("wpli", "imaginary_coherency", "cross_area_coherence") and view_a.data.ndim != 2:
        raise ValueError(
            f"connectivity(method={method!r}) requires 1-D continuous signals (BaseRaw or Evoked); "
            f"got {obj.__class__.__name__}"
        )
    sig_a = _collapse_region(view_a.data, label="picks_a")
    sig_b = _collapse_region(view_b.data, label="picks_b")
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
    if method in ("vflip", "xflip", "zflip") and data.ndim != 2:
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
    if method == "vflip_gi":
        from jnwb.laminar._vflip_gi import vflip_gi_from_lfp as _vflip_gi

        p_um = _require_pitch(geometry, pitch_um, method)
        ch_axis = 1 if data.ndim == 3 else 0
        ordered = _apply_geometry_order(data, geometry, ch_axis)
        if ordered.ndim == 3:
            ordered = np.transpose(ordered, (1, 2, 0))
        return _vflip_gi(ordered, fs=fs_hz, contact_spacing_um=p_um, **kwargs)
    if method == "vflip_aperiodic_gi":
        from jnwb.laminar._vflip_aperiodic import vflip_aperiodic_gi_from_lfp as _vflip_ap

        p_um = _require_pitch(geometry, pitch_um, method)
        ch_axis = 1 if data.ndim == 3 else 0
        ordered = _apply_geometry_order(data, geometry, ch_axis)
        if ordered.ndim == 3:
            ordered = np.transpose(ordered, (1, 2, 0))
        return _vflip_ap(ordered, fs=fs_hz, contact_spacing_um=p_um, **kwargs)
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

        if data.ndim != 3:
            raise ValueError(
                f"laminar(method='curate') requires 3-D (n_epochs, n_channels, n_times) BaseEpochs; "
                f"got {data.ndim}-D {kind!r} data"
            )
        p_um = _require_pitch(geometry, pitch_um, method)
        ordered = _apply_geometry_order(data, geometry, 1)
        ordered = np.transpose(ordered, (1, 0, 2))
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
    """Run laminar depth estimation (vFLIP, vFLIP2, vFLIP-GI, xFLIP, zFLIP, CSD, curation) on MNE data."""
    if method == "csd" and unit != "V":
        raise UndeclaredUnitError(
            f"laminar(method='csd') requires Volt-scaled input (unit='V'), got unit={unit!r}"
        )
    if exclude_bads and geometry is None and method in ("csd", "curate", "zflip", "vflip2", "vflip_gi"):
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
    disp_kwargs = dict(kwargs)
    if method == "vflip" and not exclude_bads and "bad_channel_mask" not in disp_kwargs:
        bads = set(str(b) for b in (obj.info.get("bads", []) if hasattr(obj, "info") else ()))
        if bads:
            disp_kwargs["bad_channel_mask"] = np.array([name in bads for name in view.ch_names], dtype=bool)
    return _dispatch_laminar(view.data, view.fs_hz, method, geometry, pitch_um, view.kind, disp_kwargs)


def _dispatch_artifacts(
    data: np.ndarray,
    kind: str,
    scope: str,
    kwargs: dict[str, Any],
    *,
    fs_hz: float | None = None,
    start_offset_s: float = 0.0,
) -> Any:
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
    if scope == "continuous":
        if kind != "raw":
            raise ValueError("detect_artifacts(scope='continuous') requires BaseRaw input")
        from jnwb.artifact_detection import detect_continuous_artifacts

        res = detect_continuous_artifacts(data, float(fs_hz), **kwargs)
        mne = _import_mne()
        onsets = [s + float(start_offset_s) for s, _ in res["intervals_s"]]
        durations = [e - s for s, e in res["intervals_s"]]
        res["annotations"] = mne.Annotations(
            onset=onsets,
            duration=durations,
            description=["BAD_artifact"] * len(onsets),
        )
        return res
    raise ValueError(
        f"unknown artifact scope {scope!r}; expected 'channels', 'trials', or 'continuous'"
    )


def detect_artifacts(
    obj: Any,
    *,
    scope: str = "channels",
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool | None = None,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Detect bad channels, consensus bad trials, or continuous artifacts on an MNE object."""
    eff_exclude_bads = (scope in ("trials", "continuous")) if exclude_bads is None else bool(exclude_bads)
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=eff_exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    return _dispatch_artifacts(
        view.data,
        view.kind,
        scope,
        kwargs,
        fs_hz=view.fs_hz,
        start_offset_s=float(view.times_s[0]) if view.times_s.size else 0.0,
    )


def filter(
    obj: Any,
    *,
    low_cut_hz: float | None = None,
    high_cut_hz: float | None = None,
    notch_hz: float | None = None,
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = False,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Apply zero-phase/causal bandpass and/or notch filtering via ``jnwb.filtering``."""
    has_low = low_cut_hz is not None
    has_high = high_cut_hz is not None
    if has_low != has_high:
        raise ValueError("bandpass filtering requires both low_cut_hz and high_cut_hz")
    if not has_low and notch_hz is None:
        raise ValueError("filter requires (low_cut_hz, high_cut_hz) and/or notch_hz")
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    arr = view.data
    if has_low and has_high and notch_hz is not None:
        import inspect
        from jnwb.filtering import bandpass_filter, notch_filter

        bp_params = set(inspect.signature(bandpass_filter).parameters) - {"data", "fs", "low_cut_hz", "high_cut_hz"}
        nt_params = set(inspect.signature(notch_filter).parameters) - {"data", "fs", "freq_hz"}
        unknown = set(kwargs) - (bp_params | nt_params)
        if unknown:
            raise TypeError(f"filter() got unexpected keyword argument(s): {', '.join(sorted(unknown))}")
        bp_kw = {k: v for k, v in kwargs.items() if k in bp_params}
        nt_kw = {k: v for k, v in kwargs.items() if k in nt_params}
        bp_kw.setdefault("axis", -1)
        nt_kw.setdefault("axis", -1)
        arr = bandpass_filter(arr, view.fs_hz, low_cut_hz=low_cut_hz, high_cut_hz=high_cut_hz, **bp_kw)
        arr = notch_filter(arr, view.fs_hz, freq_hz=notch_hz, **nt_kw)
    elif has_low and has_high:
        from jnwb.filtering import bandpass_filter

        bp_kw = dict(kwargs)
        bp_kw.setdefault("axis", -1)
        arr = bandpass_filter(arr, view.fs_hz, low_cut_hz=low_cut_hz, high_cut_hz=high_cut_hz, **bp_kw)
    elif notch_hz is not None:
        from jnwb.filtering import notch_filter

        nt_kw = dict(kwargs)
        nt_kw.setdefault("axis", -1)
        arr = notch_filter(arr, view.fs_hz, freq_hz=notch_hz, **nt_kw)
    return replace(view, data=arr)


def _rereference_2d(mat: np.ndarray, method: str, kwargs: dict[str, Any]) -> np.ndarray:
    if method == "car":
        from jnwb.spectral._reference import common_average_reference

        return common_average_reference(mat, **kwargs)
    if method == "cmr":
        from jnwb.spectral._reference import common_median_reference

        return common_median_reference(mat, **kwargs)
    if method == "bipolar":
        from jnwb.spectral._reference import bipolar_reference

        return bipolar_reference(mat, **kwargs)
    if method == "laplacian":
        from jnwb.spectral._reference import laplacian_reference

        return laplacian_reference(mat, **kwargs)
    raise ValueError(
        f"unknown rereference method {method!r}; expected 'car', 'cmr', 'bipolar', or 'laplacian'"
    )


def rereference(
    obj: Any,
    *,
    method: str = "car",
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Re-reference MNE signals (CAR, CMR, bipolar, or Laplacian) via ``jnwb.spectral._reference``."""
    if exclude_bads and method in ("bipolar", "laplacian") and "channel_order" not in kwargs:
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
    arr = view.data
    if arr.ndim == 2:
        ref = _rereference_2d(arr, method, kwargs)
    elif arr.ndim == 3:
        ref = np.stack([_rereference_2d(arr[ep], method, kwargs) for ep in range(arr.shape[0])], axis=0)
    else:
        raise ValueError(f"rereference expects 2-D or 3-D signal array, got shape {arr.shape}")
    if method == "bipolar":
        order = kwargs.get("channel_order")
        idx_order = list(range(len(view.ch_names))) if order is None else [int(i) for i in order]
        names = tuple(f"{view.ch_names[b]}-{view.ch_names[a]}" for a, b in zip(idx_order[:-1], idx_order[1:]))
        types = tuple(view.ch_types[b] for b in idx_order[1:])
        return replace(view, data=ref, ch_names=names, ch_types=types)
    return replace(view, data=ref)


def decode(
    obj: Any,
    *,
    labels: Any = None,
    n_splits: int = 5,
    mode: str = "time_resolved",
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    rng: Any = 42,
    **kwargs: Any,
) -> dict[str, Any]:
    """Decode trial labels from MNE ``BaseEpochs`` via ``jnwb.nested_cv_linear_svm``."""
    if mode not in ("time_resolved", "flat"):
        raise ValueError(f"unknown decode mode {mode!r}; expected 'time_resolved' or 'flat'")
    view = get_data(
        obj,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    if view.kind != "epochs":
        raise ValueError(f"decode requires BaseEpochs input, got {view.kind!r}")
    y = np.asarray(obj.events[:, 2] if labels is None else labels)
    from jnwb.decoding import nested_cv_linear_svm

    n_ep, n_ch, n_t = view.data.shape
    if mode == "flat":
        return nested_cv_linear_svm(view.data.reshape(n_ep, n_ch * n_t), y, n_splits=n_splits, rng=rng, **kwargs)
    per_time = [
        nested_cv_linear_svm(view.data[:, :, t], y, n_splits=n_splits, rng=rng, **kwargs)
        for t in range(n_t)
    ]
    return {
        "times_s": view.times_s,
        "accuracy": np.asarray([float(r["accuracy"]) for r in per_time], dtype=np.float64),
        "auc": np.asarray([float(r["auc"]) for r in per_time], dtype=np.float64),
        "f1": np.asarray([float(r["f1"]) for r in per_time], dtype=np.float64),
        "per_time": per_time,
    }


def jrsa(
    obj_a: Any,
    obj_b: Any = None,
    *,
    picks_a: Any = None,
    picks_b: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Run ``jnwb.jrsa`` on one or two MNE objects."""
    view_a = get_data(
        obj_a,
        picks=picks_a,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    data_b = None
    if obj_b is not None or picks_b is not None:
        target_b = obj_a if obj_b is None else obj_b
        view_b = get_data(
            target_b,
            picks=picks_b,
            start_s=start_s,
            stop_s=stop_s,
            unit=unit,
            exclude_bads=exclude_bads,
            allow_unapplied_projs=allow_unapplied_projs,
        )
        data_b = view_b.data
    from jnwb.jrsa import jrsa as _core_jrsa

    return _core_jrsa(view_a.data, data_b, **kwargs)


def compare(
    obj_a: Any,
    obj_b: Any,
    *,
    method: str = "cluster",
    geometry: Any = None,
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Compare two MNE objects via ``cluster_permutation_test`` or ``confirmatory_compare``."""
    view_a = get_data(
        obj_a,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    view_b = get_data(
        obj_b,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    if method == "cluster":
        from jnwb.statistics._cluster import cluster_permutation_test

        if view_a.data.ndim != 3 or view_b.data.ndim != 3:
            raise ValueError(
                "compare(method='cluster') requires 3-D BaseEpochs inputs so epochs serve as trials"
            )
        if view_a.data.shape[1] != view_b.data.shape[1]:
            raise ValueError(
                f"compare(method='cluster') channel counts differ ({view_a.data.shape[1]} vs {view_b.data.shape[1]})"
            )
        if view_a.data.shape[1] == 1:
            return cluster_permutation_test(view_a.data[:, 0, :], view_b.data[:, 0, :], **kwargs)
        if geometry is None:
            raise ValueError(
                "compare(method='cluster') on multi-channel BaseEpochs requires a linear ProbeGeometry "
                "(`geometry=`) to define channel adjacency, or select a single channel via `picks=`"
            )
        if not getattr(geometry, "is_linear", True):
            raise ValueError(
                "compare(method='cluster') requires a linear ProbeGeometry (is_linear=True)"
            )
        order = np.asarray(geometry.linear_order, dtype=int)
        if order.size != view_a.data.shape[1]:
            raise ValueError(
                f"geometry.linear_order length ({order.size}) does not match selected channels ({view_a.data.shape[1]})"
            )
        return cluster_permutation_test(view_a.data[:, order, :], view_b.data[:, order, :], **kwargs)
    if method == "confirmatory":
        from jnwb.statistics._analysis import StatisticalAnalysis

        if view_a.data.ndim != 3 or view_b.data.ndim != 3:
            raise ValueError(
                "compare(method='confirmatory') requires 3-D BaseEpochs inputs so each epoch is one observation"
            )
        ep_a = view_a.data.mean(axis=(1, 2))
        ep_b = view_b.data.mean(axis=(1, 2))
        return StatisticalAnalysis.confirmatory_compare(ep_a, ep_b, **kwargs)
    raise ValueError(f"unknown compare method {method!r}; expected 'cluster' or 'confirmatory'")


def phase_amplitude_coupling(
    obj: Any,
    *,
    phase_band_hz: tuple[float, float],
    amp_band_hz: tuple[float, float],
    picks_phase: Any = None,
    picks_amp: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> Any:
    """Compute phase-amplitude coupling on an MNE object via ``jnwb.phase_amplitude_coupling``."""
    from jnwb.spectral._pac import phase_amplitude_coupling as _core_pac

    view_phase = get_data(
        obj,
        picks=picks_phase,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    sig_phase = _collapse_region(view_phase.data, label="picks_phase", caller="phase_amplitude_coupling")
    sig_amp = None
    if picks_amp is not None:
        view_amp = get_data(
            obj,
            picks=picks_amp,
            start_s=start_s,
            stop_s=stop_s,
            unit=unit,
            exclude_bads=exclude_bads,
            allow_unapplied_projs=allow_unapplied_projs,
        )
        sig_amp = _collapse_region(view_amp.data, label="picks_amp", caller="phase_amplitude_coupling")
    return _core_pac(
        sig_phase,
        fs=view_phase.fs_hz,
        phase_band_hz=phase_band_hz,
        amp_band_hz=amp_band_hz,
        signal_amp=sig_amp,
        **kwargs,
    )


def comodulogram(
    obj: Any,
    *,
    phase_freqs_hz: Any,
    amp_freqs_hz: Any,
    picks_phase: Any = None,
    picks_amp: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    """Compute a PAC comodulogram on an MNE object via ``jnwb.comodulogram``."""
    from jnwb.spectral._pac import comodulogram as _core_comod

    view_phase = get_data(
        obj,
        picks=picks_phase,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    sig_phase = _collapse_region(view_phase.data, label="picks_phase", caller="comodulogram")
    sig_amp = None
    if picks_amp is not None:
        view_amp = get_data(
            obj,
            picks=picks_amp,
            start_s=start_s,
            stop_s=stop_s,
            unit=unit,
            exclude_bads=exclude_bads,
            allow_unapplied_projs=allow_unapplied_projs,
        )
        sig_amp = _collapse_region(view_amp.data, label="picks_amp", caller="comodulogram")
    return _core_comod(
        sig_phase,
        fs=view_phase.fs_hz,
        phase_freqs_hz=phase_freqs_hz,
        amp_freqs_hz=amp_freqs_hz,
        signal_amp=sig_amp,
        **kwargs,
    )


def stratify_trials_by_power(
    epochs_a: Any,
    epochs_b: Any,
    *,
    bands_hz: Any,
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    """Match trials 1-to-1 across two MNE ``BaseEpochs`` objects by band power via ``jnwb.stratify_trials_by_power``."""
    from jnwb.spectral._stratify import stratify_trials_by_power as _core_strat

    mne = _import_mne()
    if _classify_mne_object(epochs_a, mne) != "epochs" or _classify_mne_object(epochs_b, mne) != "epochs":
        raise ValueError("stratify_trials_by_power requires two MNE BaseEpochs inputs")
    view_a = get_data(
        epochs_a,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    view_b = get_data(
        epochs_b,
        picks=picks,
        start_s=start_s,
        stop_s=stop_s,
        unit=unit,
        exclude_bads=exclude_bads,
        allow_unapplied_projs=allow_unapplied_projs,
    )
    if not math.isclose(view_a.fs_hz, view_b.fs_hz, rel_tol=1e-9, abs_tol=1e-9):
        raise ValueError(
            f"stratify_trials_by_power: sampling rates differ ({view_a.fs_hz} vs {view_b.fs_hz} Hz)"
        )
    if view_a.data.shape[1] != view_b.data.shape[1]:
        raise ValueError(
            f"stratify_trials_by_power: channel counts differ ({view_a.data.shape[1]} vs {view_b.data.shape[1]})"
        )
    if list(view_a.ch_names) != list(view_b.ch_names):
        raise ValueError(
            f"stratify_trials_by_power: channel names/order differ ({list(view_a.ch_names)} vs {list(view_b.ch_names)})"
        )
    return _core_strat(view_a.data, view_b.data, fs=view_a.fs_hz, bands_hz=bands_hz, **kwargs)
