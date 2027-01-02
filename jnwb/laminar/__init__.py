"""
jnwb.laminar -- Laminar electrophysiology analysis.

Provides validated computational routines for cortical depth and laminar analysis:
- Vectorized Frequency-based Laminar Identity Profile (vFLIP): identifies the
  spectrolaminar crossover contact between supragranular gamma dominance and
  infragranular alpha/beta dominance along linear electrode array shafts.

References:
    Mendoza-Halliday, D., et al. (2024). A ubiquitous spectrolaminar motif of local field
    potential power across the primate cortex. Nature Neuroscience.
    doi:10.1038/s41593-023-01554-7 -- the motif `vflip` tests for: gamma relative power
    peaks superficially, alpha-beta deep, and their crossover marks layer 4.
    `vflip` is not the paper's FLIP or vFLIP; its docstring says how it differs.
"""

from __future__ import annotations

import logging

from ._vflip import (
    CANONICAL_VFLIP_BANDS,
    VFlipResult,
    _DEPTH_AXES,
    _SHALLOW_ENDS,
    _MIN_FREQ_BINS,
    _refuse_a_deep_first_declaration,
    _depth_anchored_order,
    _unit_range,
    vflip,
    vflip_from_lfp,
)
from ._vflip2 import (
    VFlip2Result,
    vflip2,
    vflip2_from_lfp,
)
from ._vflip_gi import (
    VFLIP_GI_OMEGA_CUT,
    VFlipGIDiagnosis,
    VFlipGIResult,
    diagnose_vflip_gi,
    gain_invariant_psd,
    vflip_gi,
    vflip_gi_from_lfp,
)
from ._vflip_aperiodic import (
    VFlipAperiodicResult,
    aperiodic_excess_psd,
    vflip_aperiodic_gi,
    vflip_aperiodic_gi_from_lfp,
)
from ._labels import (
    LAYER_BOUNDARY_TOL_CONTACTS,
    label_layers,
)
from ._xflip import (
    XFlipResult,
    _compute_correlation_matrix,
    _surrogate_phase_randomize,
    _compute_contrast,
    _select_count_by_min_p,
    _optimal_contiguous_partition,
    _label_change_boundaries,
    _partition_is_contiguous,
    _unrestricted_partition,
    xflip,
)
from ._zflip import (
    ZFlipResult,
    _ZFLIP_ORIENTATIONS,
    _LINEAR_ROUNDOFF_EPS,
    _linear_to_roundoff,
    zflip,
)

from ._pooled import (
    PooledLaminarContrastResult,
    pooled_laminar_contrast,
    resample_to_crossover_grid,
)
from ._kcsd import (
    KernelCSDResult,
    kernel_csd,
)

log = logging.getLogger(__name__)

# Public classes report the package path, so pickles and reprs survive a private-module move.
for _cls in (VFlipResult, VFlip2Result, VFlipGIResult, VFlipGIDiagnosis, VFlipAperiodicResult, XFlipResult, ZFlipResult, PooledLaminarContrastResult, KernelCSDResult):
    _cls.__module__ = __name__
del _cls

from .._lazy_exports import make_lazy_getattr

_FACADE_EXPORTS = {
    "curate_and_label": "laminar_curation",
    "detect_bad_channels": "laminar_curation",
    "evoked_csd_sink": "laminar_curation",
    "fuse_laminar_anchors": "laminar_curation",
    "interpolate_channel_runs": "laminar_curation",
    "LaminarCurationResult": "laminar_curation",
    "map_peak_channel_to_layer": "laminar_curation",
    "voltage_curvature_1d": "spectral",
    "current_source_density_1d": "spectral",
}

__getattr__ = make_lazy_getattr(_FACADE_EXPORTS, __name__, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_FACADE_EXPORTS))
