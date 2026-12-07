"""Logical spiking namespace facade (`jnwb.spikes`).

Lazily re-exports spike-train, onset-fitting, unit-quality, WaveMAP, binning,
and firing-window primitives without duplicating implementations.
"""
from __future__ import annotations

import importlib

_EXPORT_MODULES: dict[str, str] = {
    # spiking
    "compute_response_metrics": "spiking",
    "classify_response_significance": "spiking",
    "phase_locking_index": "spiking",
    "pairwise_phase_consistency": "spiking",
    "gaussian_smooth_rate": "spiking",
    "fleiss_kappa": "spiking",
    "spike_count_correlation": "spiking",
    "noise_correlation": "spiking",
    "fano_factor": "spiking",
    "network_burst_index": "spiking",
    # onset_fitting
    "causal_exp_smooth": "onset_fitting",
    "causal_gaussian_smooth": "onset_fitting",
    "fit_exponential_onset": "onset_fitting",
    "onset_model": "onset_fitting",
    # unit_quality
    "waveform_features": "unit_quality",
    "waveform_halfwidth": "unit_quality",
    "repolarization_slope": "unit_quality",
    "waveform_spread": "unit_quality",
    "amplitude_cutoff": "unit_quality",
    "waveform_snr": "unit_quality",
    "waveform_flatness": "unit_quality",
    "spatial_derivative_sharpness": "unit_quality",
    "presence_ratio": "unit_quality",
    "isi_cv": "unit_quality",
    "refractory_contamination": "unit_quality",
    "screen_units_against_labels": "unit_quality",
    # wavemap
    "WaveMAPResult": "wavemap",
    "align_waveforms": "wavemap",
    "normalize_waveforms": "wavemap",
    "wavemap": "wavemap",
    "wavemap_resolution_sweep": "wavemap",
    # connectivity spike helpers
    "bin_spikes": "connectivity",
    "spike_mutual_information": "connectivity",
    # viz spike helpers
    "raster_psth": "viz",
    "resample_onsets": "viz",
    # statistics firing helpers
    "fires_in_window": "statistics",
    "fire_indicator": "statistics",
    "rate_in_window": "statistics",
    "paired_fire_prob_test": "statistics",
}

__all__ = list(_EXPORT_MODULES)


def __getattr__(name: str):
    if name in _EXPORT_MODULES:
        mod = importlib.import_module(f"..{_EXPORT_MODULES[name]}", __name__)
        val = getattr(mod, name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
