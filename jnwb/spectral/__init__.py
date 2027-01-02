"""
jnwb.spectral -- spectral/oscillatory analysis: band-limited power, cross-area coherence,
1/f tilt, imaginary coherency, and re-referencing for LFP time series.

All functions take plain time-series arrays and generic keyword parameters. ``CANONICAL_BANDS``
is the default band-edge table (theta/alpha/beta/gamma); override via ``freq_bands_hz=`` on any
caller that accepts it.
"""

from scipy import signal as signal  # noqa: F401 -- re-exported for test monkeypatching

from .._backend import CUDA as CUDA  # noqa: F401 -- re-exported for test attribute lookup

from ._common import (
    _require_band_bins,
    _require_finite_nonempty_trace,
    _require_two_samples,
    _flat_as_zero,
    CANONICAL_BANDS,
    _resolve_fs,
    _require_positive_fs,
)
from ._psd import (
    _TILT_DC_FLOOR_HZ,
    _MIN_TILT_BINS,
    compute_psd,
    harmonic_analysis,
    spectral_tilt,
    AperiodicFitResult,
    aperiodic_fit,
    _welch_csd_gpu,
    compute_multitaper_psd,
)
from ._decibels import (
    _ratio_to_db,
    to_db,
    DB_AGGREGATIONS,
    RELATIVE_POWER_MODELS,
    aggregate_to_db,
    relative_power,
    band_power,
)
from ._coupling import (
    _require_equal_lengths,
    _require_1d_pair,
    _require_finite_nonempty_pair,
    ZERO_LAG_RTOL,
    _wpli_from_cross_spectra,
    _require_identifiable_segmentation,
    MIN_IDENTIFIABLE_SEGMENTS,
    MIN_COHERENCE_NPERSEG,
    welch_segment_count,
    cross_area_coherence,
    partial_coherence,
    coherence_bias_floor,
    imaginary_coherency,
    wpli,
)
from ._reference import (
    _require_channel_permutation,
    common_average_reference,
    common_median_reference,
    bipolar_reference,
    laplacian_reference,
    voltage_curvature_1d,
    current_source_density_1d,
)
from ._pac import (
    PACResult,
    comodulogram,
    mean_vector_length,
    modulation_index,
    phase_amplitude_coupling,
)
from ._stratify import (
    match_trials_by_covariates,
    stratify_trials_by_power,
)
from ._gp import (
    GeneralizedPhaseResult,
    generalized_phase,
)
from ._bursts import (
    OscillatoryBurstsResult,
    oscillatory_bursts,
)
from ._wcoh import (
    WaveletCoherenceResult,
    wavelet_coherence,
)
from ._bycycle import (
    CycleByCycleResult,
    cycle_by_cycle,
)
from ._bicoherence import (
    BicoherenceResult,
    bicoherence,
)
from ._irasa import (
    IRASAResult,
    irasa,
)
from ._ssd import (
    SSDResult,
    ssd,
)
from ._itpc import (
    ITPCResult,
    inter_trial_phase_coherence,
)
from ._mse import (
    MultiscaleEntropyResult,
    multiscale_entropy,
)
from ._dfa import (
    DFAResult,
    detrended_fluctuation_analysis,
)
from ._lzc import (
    LZComplexityResult,
    lempel_ziv_complexity,
)
from ._rqa import (
    RecurrenceQuantificationResult,
    recurrence_quantification,
)
from ._perm_entropy import (
    PermutationEntropyResult,
    permutation_entropy,
)

# Public classes keep the module path they had before the split, so pickles and reprs
# that name it still resolve.
for _cls in (
    AperiodicFitResult,
    PACResult,
    GeneralizedPhaseResult,
    OscillatoryBurstsResult,
    WaveletCoherenceResult,
    CycleByCycleResult,
    BicoherenceResult,
    IRASAResult,
    SSDResult,
    ITPCResult,
    MultiscaleEntropyResult,
    DFAResult,
    LZComplexityResult,
    RecurrenceQuantificationResult,
    PermutationEntropyResult,
):
    _cls.__module__ = __name__
del _cls

from .._lazy_exports import make_lazy_getattr

_FACADE_EXPORTS = {
    "complex_tfr": "tfr",
    "morlet_wavelet": "tfr",
    "ComplexTFR": "tfr",
    "TFRAccumulator": "tfr_accumulator",
    "assert_mergeable": "tfr_accumulator",
}

__getattr__ = make_lazy_getattr(_FACADE_EXPORTS, __name__, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_FACADE_EXPORTS))
