"""Logical signal-processing namespace facade (`jnwb.signal`).

Lazily re-exports continuous time-series, filtering, artifact detection/repair,
and referencing operations without duplicating implementations.
"""
from __future__ import annotations

from .._lazy_exports import make_lazy_getattr

_EXPORT_MODULES: dict[str, str] = {
    # continuous
    "EffectiveRate": "continuous",
    "TickClock": "continuous",
    "derive_tick_clock": "continuous",
    "effective_rate": "continuous",
    "epoch_continuous": "continuous",
    "gaze_departure_onsets": "continuous",
    # filtering
    "bandpass_filter": "filtering",
    "causal_band_envelope": "filtering",
    "notch_filter": "filtering",
    # artifact_detection
    "channel_correlation_matrix": "artifact_detection",
    "bad_channels_from_correlation": "artifact_detection",
    "trial_correlation_matrix": "artifact_detection",
    "bad_trials_single_channel": "artifact_detection",
    "consensus_bad_trials": "artifact_detection",
    # artifact_repair
    "repair_lfp_trials": "artifact_repair",
    "repair_band_artifacts": "artifact_repair",
    "detect_band_outliers": "artifact_repair",
    "DETECTION_TAILS": "artifact_repair",
    # spectral._reference
    "common_average_reference": "spectral",
    "common_median_reference": "spectral",
    "bipolar_reference": "spectral",
    "laplacian_reference": "spectral",
}

__all__ = list(_EXPORT_MODULES)

__getattr__ = make_lazy_getattr(_EXPORT_MODULES, __name__, globals())


def __dir__() -> list[str]:
    return sorted(__all__)
