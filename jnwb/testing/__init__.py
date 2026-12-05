"""Deterministic synthetic NWB fixtures and signal generators for tests and tutorials."""

from .ground_truth import (
    GroundTruth,
    GroundTruthSpec,
    build_ground_truth_nwb,
    write_ground_truth_nwb,
)
from .nwb_fixtures import (
    SynthNWBBuildOptions,
    SynthNWBReceipt,
    build_synth_nwb,
    canonical_co_resident_options,
    lfp_wrapped_options,
    numeric_codes_options,
    task_only_options,
    write_synth_nwb,
)
from .synth import (
    SynthLaminarReceipt,
    SynthVFlip2Receipt,
    build_canonical_tutorial_nwb,
    synth_ar_noise,
    synth_correlation_blocks,
    synth_laminar_motif,
    synth_periodic_response,
    synth_phase_gradient,
    synth_unequal_groups,
    synth_vflip2_crossover,
    synth_white_noise,
)

__all__ = [
    "GroundTruth",
    "GroundTruthSpec",
    "SynthLaminarReceipt",
    "SynthNWBBuildOptions",
    "SynthNWBReceipt",
    "SynthVFlip2Receipt",
    "build_canonical_tutorial_nwb",
    "build_ground_truth_nwb",
    "build_synth_nwb",
    "canonical_co_resident_options",
    "lfp_wrapped_options",
    "numeric_codes_options",
    "synth_ar_noise",
    "synth_correlation_blocks",
    "synth_laminar_motif",
    "synth_periodic_response",
    "synth_phase_gradient",
    "synth_unequal_groups",
    "synth_vflip2_crossover",
    "synth_white_noise",
    "task_only_options",
    "write_ground_truth_nwb",
    "write_synth_nwb",
]

