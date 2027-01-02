"""
jnwb.connectivity -- functional connectivity, mutual information, and Granger causality.

Every estimator is modality-agnostic (LFP traces, binned spike counts, MUAe envelopes,
band-power time courses -- any regularly sampled series). ``CANONICAL_BANDS`` is imported from
``jnwb.spectral``.

Provides directed connectivity estimators (Granger causality, phase slope index, transfer
entropy), Shannon mutual information between spike trains, and network graph analysis.

MI estimators:
- ``binary_occupancy`` — MI of per-bin spike presence (0/1); discards count/rate structure
- ``spike_count`` — MI of per-bin spike counts (discrete)

Granger returns residual diagnostics; optional ridge VAR; lag selection via AIC/BIC/HQIC.
Residual variance is the maximum-likelihood RSS / N, not RSS / (N - p): the Geweke measure
is a log ratio of ML variances, and the information criteria in ``_info_criterion`` carry
their own explicit parameter counts. This line read ``explicit N - p divisors`` while
``_residual_variance`` took an ``n_params`` argument it never used.

Modality-agnostic directed connectivity
--------------------------------------
``granger`` / ``phase_slope_index`` / ``transfer_entropy`` all take the same
``(X, Y, ...)`` contract and return the same ``DirectedResult`` shape, so LFP
traces, binned spike counts, MUAe envelopes, band-power time courses and any
other regularly sampled series go through identical code:

    >>> import jnwb
    >>> jnwb.granger(v1_lfp, pfc_lfp, order='auto')          # (n_trials, n_times)
    >>> jnwb.granger_spectral(v1_lfp, pfc_lfp, fs=1000.0)    # Geweke, per band
    >>> jnwb.phase_slope_index(v1_lfp, pfc_lfp, fs=1000.0)   # frequency-resolved
    >>> jnwb.transfer_entropy(rate_a, rate_b, n_surrogates=200)
    >>> jnwb.bin_spikes(spike_times, (-0.5, 1.0), 10.0)      # spikes -> (trials, bins)

Sign convention is uniform: ``x_to_y`` is X -> Y (X leads / X predicts Y).

"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

#: Settled band edges (Hz) -- single source of truth is jnwb.spectral.CANONICAL_BANDS;
#: re-exported here unchanged so this module's existing consumers and internal uses below
#: keep working without modification.
from ..spectral import CANONICAL_BANDS as CANONICAL_BANDS

from ._common import (
    DirectedResult as DirectedResult,
    _surrogate_rng as _surrogate_rng,
    _MIN_TRIALS_FOR_TRIAL_PERMUTATION as _MIN_TRIALS_FOR_TRIAL_PERMUTATION,
    _surrogate_scheme as _surrogate_scheme,
    _surrogate_source as _surrogate_source,
    _surrogate_p as _surrogate_p,
)
from ._trials import (
    as_trials as as_trials,
    _detrend_trials as _detrend_trials,
    bin_spikes as bin_spikes,
)
from ._information import (
    _discrete_mi_from_labels as _discrete_mi_from_labels,
    spike_mutual_information as spike_mutual_information,
)
from ._granger import (
    _residual_variance as _residual_variance,
    fit_var_bivariate as fit_var_bivariate,
    select_optimal_lag as select_optimal_lag,
    _ADF_NUMERICAL_FAILURES as _ADF_NUMERICAL_FAILURES,
    _adf_pvalue as _adf_pvalue,
    _ljung_box_pvalue as _ljung_box_pvalue,
    _series_diagnostics as _series_diagnostics,
    _granger_order_criteria as _granger_order_criteria,
    granger as granger,
    _fit_var_matrix as _fit_var_matrix,
    granger_spectral as granger_spectral,
    granger_nonparametric as granger_nonparametric,
    granger_time_reversed as granger_time_reversed,
    _spectral_gc_from_var as _spectral_gc_from_var,
)
from ._psi import (
    _welch_segments as _welch_segments,
    _psi_from_spectra as _psi_from_spectra,
    _psi_leave_one_out as _psi_leave_one_out,
    _psi_round_off as _psi_round_off,
    phase_slope_index as phase_slope_index,
)
from ._transfer_entropy import (
    _discretize as _discretize,
    _codes as _codes,
    _entropy_bits as _entropy_bits,
    _te_one_direction as _te_one_direction,
    transfer_entropy as transfer_entropy,
)
from ._network import (
    network_topology as network_topology,
    DIRECTED_METHODS as DIRECTED_METHODS,
    directed_connectivity as directed_connectivity,
    directed_network as directed_network,
)
from ._subspace import (
    CommunicationSubspaceResult as CommunicationSubspaceResult,
    communication_subspace as communication_subspace,
)
from ._cca import (
    CCAResult as CCAResult,
    canonical_correlation as canonical_correlation,
)
from ._mcca import (
    MultisetCCAResult as MultisetCCAResult,
    multiset_cca as multiset_cca,
)
from ._gcmi import (
    GaussianCopulaMIResult as GaussianCopulaMIResult,
    gaussian_copula_mi as gaussian_copula_mi,
)
from ._pid import (
    PIDResult as PIDResult,
    partial_information_decomposition as partial_information_decomposition,
)
from ._cfd import (
    CrossFrequencyDirectionalityResult as CrossFrequencyDirectionalityResult,
    cross_frequency_directionality as cross_frequency_directionality,
)
from ._aec import (
    AmplitudeEnvelopeCorrelationResult as AmplitudeEnvelopeCorrelationResult,
    amplitude_envelope_correlation as amplitude_envelope_correlation,
)
from ._pdc import (
    PDCResult as PDCResult,
    partial_directed_coherence as partial_directed_coherence,
)
from ._ccm import (
    CCMResult as CCMResult,
    convergent_cross_mapping as convergent_cross_mapping,
)
from ._kuramoto import (
    KuramotoMetastabilityResult as KuramotoMetastabilityResult,
    kuramoto_metastability as kuramoto_metastability,
)


# Public classes keep the module path they had before the split, so pickles and reprs
# that name it still resolve.
for _cls in (DirectedResult, CommunicationSubspaceResult, CCAResult, MultisetCCAResult, GaussianCopulaMIResult, PIDResult, CrossFrequencyDirectionalityResult, AmplitudeEnvelopeCorrelationResult, PDCResult, CCMResult, KuramotoMetastabilityResult):
    _cls.__module__ = __name__
del _cls
