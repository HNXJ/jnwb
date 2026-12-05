"""Native synthetic NWB ground-truth writer for positive and null controls."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence, Tuple, Union

import numpy as np
import pynwb
from pynwb import NWBFile, TimeSeries

from .._rng import RNGLike, recorded_rng
from .._units import require_positive_fs
from ..nwb_write import write_nwb

__all__ = [
    "GroundTruth",
    "GroundTruthSpec",
    "build_ground_truth_nwb",
    "write_ground_truth_nwb",
]


def _check_positive_finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        raise TypeError(f"{name} must be a real number, got {type(value).__name__}")
    val = float(value)
    if not np.isfinite(val) or val <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {value!r}")
    return val


def _check_nonneg_finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        raise TypeError(f"{name} must be a real number, got {type(value).__name__}")
    val = float(value)
    if not np.isfinite(val) or val < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {value!r}")
    return val


def _validate_unit_sequences(spec: GroundTruthSpec) -> None:
    seqs: tuple[tuple[str, Sequence[Any]], ...] = (
        ("unit_rates_hz", spec.unit_rates_hz),
        ("unit_layers", spec.unit_layers),
        ("unit_kappa", spec.unit_kappa),
        ("unit_preferred_phase_rad", spec.unit_preferred_phase_rad),
    )
    lengths = {name: len(seq) for name, seq in seqs}
    if any(n == 0 for n in lengths.values()):
        raise ValueError("unit_* sequences must be non-empty")
    if len(set(lengths.values())) != 1:
        raise ValueError(f"unit_* sequences must have equal length, got {lengths}")
    for r in spec.unit_rates_hz:
        _check_nonneg_finite(r, "unit_rates_hz")
    for k in spec.unit_kappa:
        _check_nonneg_finite(k, "unit_kappa")
    for p in spec.unit_preferred_phase_rad:
        if isinstance(p, bool) or not isinstance(p, (int, float, np.number)):
            raise TypeError(f"unit_preferred_phase_rad entries must be real numbers, got {type(p).__name__}")
        if not np.isfinite(float(p)):
            raise ValueError(f"unit_preferred_phase_rad entries must be finite, got {p!r}")
    for layer in spec.unit_layers:
        if not isinstance(layer, str) or not layer.strip():
            raise ValueError(f"unit_layers entries must be non-empty strings, got {layer!r}")


@dataclass(frozen=True)
class GroundTruthSpec:
    """Configuration for building a synthetic ground-truth NWBFile.

    Raises:
        TypeError: If numeric or integer fields have invalid types.
        ValueError: If dimensions, rates, frequencies, or provenance strings are invalid.
    """

    fs_hz: float = 1000.0
    duration_s: float = 10.0
    n_channels: int = 16
    pitch_um: float = 100.0
    lag_s_per_channel: float = 0.0
    unit_rates_hz: Tuple[float, ...] = (5.0, 10.0)
    unit_layers: Tuple[str, ...] = ("L2/3", "L5")
    unit_kappa: Tuple[float, ...] = (0.0, 2.0)
    unit_preferred_phase_rad: Tuple[float, ...] = (0.0, 0.0)
    phase_freq_hz: float = 20.0
    lfp_unit: str = "RELATIVE_PROXY"
    lfp_amplitude_v: Optional[float] = None
    session_description: str = "SYNTHETIC: ground-truth positive control"
    identifier: Optional[str] = None

    def __post_init__(self) -> None:
        """Validate ground-truth specification fields.

        Raises:
            TypeError: If numeric or integer fields have invalid types.
            ValueError: If dimensions, rates, frequencies, or provenance strings are invalid.
        """
        require_positive_fs(self.fs_hz, "GroundTruthSpec")
        _check_positive_finite(self.duration_s, "duration_s")
        _check_positive_finite(self.pitch_um, "pitch_um")
        if isinstance(self.n_channels, bool) or not isinstance(self.n_channels, (int, np.integer)):
            raise TypeError(f"n_channels must be an int, got {type(self.n_channels).__name__}")
        if int(self.n_channels) < 2:
            raise ValueError(f"n_channels must be >= 2, got {self.n_channels}")
        if isinstance(self.lag_s_per_channel, bool) or not isinstance(
            self.lag_s_per_channel, (int, float, np.number)
        ):
            raise TypeError(
                f"lag_s_per_channel must be a real number, got {type(self.lag_s_per_channel).__name__}"
            )
        if not np.isfinite(float(self.lag_s_per_channel)):
            raise ValueError(f"lag_s_per_channel must be finite, got {self.lag_s_per_channel!r}")
        freq = _check_positive_finite(self.phase_freq_hz, "phase_freq_hz")
        if freq >= float(self.fs_hz) / 2.0:
            raise ValueError(f"phase_freq_hz ({freq}) must be < fs_hz / 2 ({float(self.fs_hz) / 2.0})")
        _validate_unit_sequences(self)
        if not isinstance(self.lfp_unit, str) or not self.lfp_unit.strip():
            raise ValueError("lfp_unit must be a non-empty string")
        if self.lfp_amplitude_v is not None:
            _check_positive_finite(self.lfp_amplitude_v, "lfp_amplitude_v")
        if not isinstance(self.session_description, str) or not self.session_description.startswith("SYNTHETIC:"):
            raise ValueError("session_description must be a string starting with 'SYNTHETIC:'")


@dataclass(frozen=True)
class GroundTruth:
    """Planted ground-truth parameters and provenance for a built NWBFile."""

    spec: GroundTruthSpec
    rng_entropy: int
    lag_s_per_channel: float
    unit_rates_hz: Tuple[float, ...]
    unit_layers: Tuple[str, ...]
    unit_kappa: Tuple[float, ...]
    unit_preferred_phase_rad: Tuple[float, ...]
    unit_peak_channels: Tuple[int, ...]
    lfp_unit: str
    series_type: str
    path: Optional[Path] = None


def _assign_channel_layers(
    n_channels: int, unit_layers: Tuple[str, ...]
) -> Tuple[Tuple[str, ...], Tuple[int, ...]]:
    unique_layers = tuple(dict.fromkeys(unit_layers))
    n_layers = len(unique_layers)
    edges = np.linspace(0, n_channels, n_layers + 1, dtype=int)
    channel_layers = [""] * n_channels
    layer_centers: dict[str, int] = {}
    for idx, layer in enumerate(unique_layers):
        lo, hi = int(edges[idx]), int(edges[idx + 1])
        if hi <= lo:
            lo = min(idx, n_channels - 1)
            hi = lo + 1
        for ch in range(lo, hi):
            channel_layers[ch] = layer
        layer_centers[layer] = (lo + hi - 1) // 2
    for ch in range(n_channels):
        if not channel_layers[ch]:
            channel_layers[ch] = unique_layers[-1]
    peak_channels = tuple(layer_centers[layer] for layer in unit_layers)
    return tuple(channel_layers), peak_channels


def _synthesize_lfp(
    spec: GroundTruthSpec, gen: np.random.Generator, phase0: float
) -> np.ndarray:
    n_samples = int(round(float(spec.duration_s) * float(spec.fs_hz)))
    t = np.arange(n_samples, dtype=np.float64) / float(spec.fs_hz)
    base_broadband = gen.normal(0.0, 1.0, size=n_samples)
    freqs = np.fft.rfftfreq(n_samples, d=1.0 / float(spec.fs_hz))
    base_fft = np.fft.rfft(base_broadband)
    osc = np.cos(2.0 * np.pi * float(spec.phase_freq_hz) * t + phase0)

    lfp = np.empty((n_samples, spec.n_channels), dtype=np.float32)
    scale = float(spec.lfp_amplitude_v) if spec.lfp_amplitude_v is not None else 1.0
    for ch in range(spec.n_channels):
        tau_c = ch * float(spec.lag_s_per_channel)
        shifted = np.fft.irfft(base_fft * np.exp(-2j * np.pi * freqs * tau_c), n=n_samples)
        noise = gen.normal(0.0, 0.1, size=n_samples)
        lfp[:, ch] = (scale * (shifted + osc + noise)).astype(np.float32)
    return lfp


def _synthesize_unit_spikes(
    rate_hz: float,
    kappa: float,
    preferred_phase_rad: float,
    duration_s: float,
    phase_freq_hz: float,
    phase0: float,
    gen: np.random.Generator,
) -> np.ndarray:
    n_spikes = int(gen.poisson(float(rate_hz) * float(duration_s)))
    if n_spikes == 0:
        return np.empty(0, dtype=np.float64)
    if kappa == 0.0:
        return np.sort(gen.uniform(0.0, float(duration_s), size=n_spikes)).astype(np.float64)
    n_cycles = max(1, int(np.floor(float(duration_s) * float(phase_freq_hz))))
    cycles = gen.integers(0, n_cycles, size=n_spikes)
    phases = gen.vonmises(float(preferred_phase_rad), float(kappa), size=n_spikes)
    times = (cycles + (phases - phase0) / (2.0 * np.pi)) / float(phase_freq_hz)
    times = np.mod(times, float(duration_s))
    return np.sort(times).astype(np.float64)


def _add_electrodes_and_series(
    nwb: NWBFile,
    spec: GroundTruthSpec,
    channel_layers: Tuple[str, ...],
    lfp_data: np.ndarray,
) -> str:
    device = nwb.create_device(name="synthetic_probe_device")
    eg = nwb.create_electrode_group(
        name="synthetic_shank",
        description="synthetic linear probe",
        location="synthetic",
        device=device,
    )
    for ch in range(spec.n_channels):
        nwb.add_electrode(
            x=0.0,
            y=0.0,
            z=float(ch * spec.pitch_um),
            imp=1.0,
            location=channel_layers[ch],
            filtering="none",
            group=eg,
        )
    if spec.lfp_amplitude_v is None:
        ts = TimeSeries(
            name="lfp",
            data=lfp_data,
            unit=spec.lfp_unit,
            rate=float(spec.fs_hz),
            starting_time=0.0,
            description="Synthetic unitless LFP proxy",
        )
        nwb.add_acquisition(ts)
        return "TimeSeries"
    region = nwb.create_electrode_table_region(
        region=list(range(spec.n_channels)),
        description="all synthetic electrodes",
    )
    es = pynwb.ecephys.ElectricalSeries(
        name="lfp",
        data=lfp_data,
        electrodes=region,
        rate=float(spec.fs_hz),
        starting_time=0.0,
        description="Synthetic LFP in volts",
    )
    nwb.add_acquisition(es)
    return "ElectricalSeries"


def build_ground_truth_nwb(
    spec: GroundTruthSpec,
    *,
    rng: RNGLike,
) -> Tuple[NWBFile, GroundTruth]:
    """Build an in-memory synthetic NWBFile with planted lag, rate, layer, and phase locking.

    Args:
        spec: Ground-truth specification.
        rng: An int seed, ``numpy.random.Generator``, or ``None`` for fresh entropy.

    Returns:
        ``(nwbfile, ground_truth)`` tuple.

    Raises:
        TypeError: If ``spec`` is not a ``GroundTruthSpec`` or ``rng`` is invalid.
    """
    if not isinstance(spec, GroundTruthSpec):
        raise TypeError(f"spec must be a GroundTruthSpec, got {type(spec).__name__}")
    gen, entropy = recorded_rng(rng, "build_ground_truth_nwb")
    phase0 = float(gen.uniform(-np.pi, np.pi))
    channel_layers, peak_channels = _assign_channel_layers(spec.n_channels, spec.unit_layers)
    lfp_data = _synthesize_lfp(spec, gen, phase0)

    identifier = spec.identifier or f"synthetic-gt-{entropy}"
    lfp_unit = "volts" if spec.lfp_amplitude_v is not None else spec.lfp_unit
    series_type = "ElectricalSeries" if spec.lfp_amplitude_v is not None else "TimeSeries"
    notes_payload = {
        "synthetic": True,
        "rng_entropy": entropy,
        "lag_s_per_channel": float(spec.lag_s_per_channel),
        "unit_rates_hz": list(spec.unit_rates_hz),
        "unit_layers": list(spec.unit_layers),
        "unit_kappa": list(spec.unit_kappa),
        "unit_preferred_phase_rad": list(spec.unit_preferred_phase_rad),
        "unit_peak_channels": list(peak_channels),
        "phase_freq_hz": float(spec.phase_freq_hz),
        "lfp_unit": lfp_unit,
        "series_type": series_type,
    }

    nwb = NWBFile(
        session_description=spec.session_description,
        identifier=identifier,
        session_start_time=datetime(1970, 1, 1, tzinfo=timezone.utc),
        notes=json.dumps(notes_payload, sort_keys=True),
    )
    series_type = _add_electrodes_and_series(nwb, spec, channel_layers, lfp_data)
    nwb.add_unit_column(name="peak_channel_id", description="Peak electrode id for unit")
    for idx, (rate, kappa, pref_phase, peak_ch) in enumerate(
        zip(
            spec.unit_rates_hz,
            spec.unit_kappa,
            spec.unit_preferred_phase_rad,
            peak_channels,
        )
    ):
        spikes = _synthesize_unit_spikes(
            rate, kappa, pref_phase, spec.duration_s, spec.phase_freq_hz, phase0, gen
        )
        nwb.add_unit(
            id=idx,
            spike_times=spikes,
            electrodes=[peak_ch],
            peak_channel_id=peak_ch,
        )

    gt = GroundTruth(
        spec=spec,
        rng_entropy=entropy,
        lag_s_per_channel=float(spec.lag_s_per_channel),
        unit_rates_hz=tuple(float(r) for r in spec.unit_rates_hz),
        unit_layers=tuple(spec.unit_layers),
        unit_kappa=tuple(float(k) for k in spec.unit_kappa),
        unit_preferred_phase_rad=tuple(float(p) for p in spec.unit_preferred_phase_rad),
        unit_peak_channels=peak_channels,
        lfp_unit=lfp_unit,
        series_type=series_type,
        path=None,
    )
    return nwb, gt


def write_ground_truth_nwb(
    spec: GroundTruthSpec,
    *,
    dst: Union[str, Path],
    rng: RNGLike,
    overwrite: bool = False,
    verify: bool = True,
) -> GroundTruth:
    """Build and persist a synthetic ground-truth NWBFile via ``jnwb.write_nwb``.

    Args:
        spec: Ground-truth specification.
        dst: Destination NWB file path.
        rng: An int seed, ``numpy.random.Generator``, or ``None`` for fresh entropy.
        overwrite: Overwrite an existing file at ``dst`` if True.
        verify: Run ``verify_nwb`` after writing if True.

    Returns:
        ``GroundTruth`` with ``path`` set to ``Path(dst)``.

    Raises:
        TypeError: If ``spec`` is not a ``GroundTruthSpec`` or ``rng`` is invalid.
        ValueError: If ``verify_nwb`` receives an invalid verification parameter.
        MissingRequiredNWBFieldError: If a required NWB field is missing.
        FileExistsError: If ``dst`` exists and ``overwrite`` is False.
        FileNotFoundError: If ``dst`` cannot be found during post-write verification.
        NWBMutationError: If the built NWBFile fails schema validation.
        NWBVerificationError: If ``verify`` is True and post-write verification fails.
    """
    nwb, gt = build_ground_truth_nwb(spec, rng=rng)
    write_nwb(nwb, dst=dst, overwrite=overwrite, verify=verify)
    return replace(gt, path=Path(dst))
