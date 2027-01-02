"""Declared signal types of the spike and LFP operations.

Each entry grounds fact I1: the operations that take or return spikes or LFP declare
their input signal class, estimator, output estimand, unit, and time or index base,
so composition edges can be type-checked. Keys are ``module.qualname`` of the public
callable, the same spelling the fact-graph scans use. ``input_class`` holds one or
both of the two signal classes, never pooled into one: an operation taking both,
such as spike-field coupling, declares both.

``base`` follows the operation's time parameterization: ``"seconds"`` for spike
times in seconds, ``"samples at fs Hz"`` where an ``fs`` rate parameter sets the
time scale, ``"samples, 0-based"`` for array layouts with no rate parameter. Every
value below is read from the function's own signature and docstring; where the
docstring does not state the input class or the output unit, the callable is left
out instead of guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, FrozenSet, Tuple

__all__ = [
    "DECLARATIONS",
    "Declaration",
]


@dataclass(frozen=True)
class Declaration:
    """The declared contract of one public operation.

    Signal operations declare their input class, estimator, output estimand, unit, and
    time or index base. Side-effecting operations (a file write, transform or repair, or
    a cache write) declare none of those and carry ``category`` instead: the one entry
    of the declared ``mutation categories`` or ``cache categories`` the operation
    records on its report.
    """

    input_class: FrozenSet[str]
    estimator: str
    estimand: str
    unit: str
    base: str
    category: str = ""
    axes: str = ""
    mask_param: str = ""
    provenance_fields: Tuple[str, ...] = ()
    grouping_param: str = ""


#: The declared operations, keyed by ``module.qualname``. A domain callable with no
#: entry here is undeclared, which the signature scan reports; the reason for each
#: omission is recorded in the report, not guessed into this dict.
DECLARATIONS: Dict[str, Declaration] = {
    # "Autocorrelogram of one spike train"; spike_times in seconds; acg histogram.
    "jnwb.analyzers.UnitAnalyzer.autocorrelogram": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="autocorrelogram",
        estimand="binned spike counts",
        unit="counts",
        base="seconds",
    ),
    # "Mean power spectral density over a frequency band"; dB against a baseline when normalized.
    "jnwb.spectral._decibels.band_power": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Welch band-mean PSD",
        estimand="mean power spectral density, or its ratio to a baseline",
        unit="input-units^2/Hz, or dB with normalize=True",
        base="samples at fs Hz",
    ),
    # "Bridge spike data into the (n_trials, n_bins) contract"; count or spikes/sec.
    "jnwb.connectivity._trials.bin_spikes": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="binned spike counts",
        estimand="per-bin counts or rates",
        unit="counts or spikes/s",
        base="seconds",
    ),
    # "Compute firing rate and spike count metrics"; rates in spikes/sec, counts, latency.
    "jnwb.spiking.compute_response_metrics": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="peri-stimulus response metrics",
        estimand="baseline/response rates, counts and latency",
        unit="spikes/s, counts and s",
        base="seconds",
    ),
    # "Compute frequency-resolved coherence between two LFP signals"; coherence, unitless.
    "jnwb.spectral._coupling.cross_area_coherence": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Welch magnitude-squared coherence",
        estimand="inter-area coherence",
        unit="unitless",
        base="samples at fs Hz",
    ),
    # "local field potentials in Volts"; output "in A/m^3"; (n_channels, n_times).
    "jnwb.spectral._reference.current_source_density_1d": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Poisson-equation CSD",
        estimand="current source density",
        unit="A/m^3",
        base="samples, 0-based",
        axes="(n_channels, n_times)",
        mask_param="bad_channel_mask",
    ),
    # "Fano factor per unit"; variance over mean; window_s in seconds.
    "jnwb.spiking.fano_factor": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="Fano factor",
        estimand="across-trial count variance over mean",
        unit="unitless",
        base="seconds",
    ),
    # "Input class: one unit's spike times in seconds"; coefficient of variation.
    "jnwb.unit_quality.isi_cv": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="coefficient of variation",
        estimand="ISI variability",
        unit="unitless",
        base="seconds",
    ),
    # "Fraction of spikes inside network bursts"; window_s in seconds.
    "jnwb.spiking.network_burst_index": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="burst fraction",
        estimand="fraction of spikes inside network bursts",
        unit="fraction",
        base="seconds",
    ),
    # Spike times in seconds with LFP phase in radians at LFP timestamps in seconds.
    "jnwb.spiking.phase_locking_index": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="circular phase histogram with Rayleigh test",
        estimand="spike-phase coupling",
        unit="unitless with counts and radians",
        base="seconds",
    ),
    # Spike times in seconds with continuous or trial-aligned oscillatory field traces.
    "jnwb.spiking.spike_field_coupling": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="Morlet wavelet phase with pooled PPC0 and cross-trial PPC1/PPC2",
        estimand="frequency-resolved spike-field phase coupling",
        unit="unitless PPC/PLV with Hz, radians, and counts",
        base="seconds",
    ),
    "jnwb.spiking.cross_correlogram": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="interval-jitter-corrected spike-train cross-correlogram",
        estimand="millisecond-scale pairwise spike temporal correlation",
        unit="coincidences per geometric-mean spike, Hz, or counts vs ms lag",
        base="seconds",
    ),
    "jnwb.spiking.spike_triggered_average": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="linearly interpolated spike-triggered field average and parallel SEM",
        estimand="time-domain spike-triggered continuous waveform",
        unit="input field units vs ms lag",
        base="seconds",
    ),
    # "Input class: one unit's spike times in seconds"; "Unitless, between 0 and 1".
    "jnwb.unit_quality.presence_ratio": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="presence ratio",
        estimand="fraction of blocks holding a spike",
        unit="unitless fraction",
        base="seconds",
    ),
    # "Input class: one unit's spike times in seconds"; "unitless, between 0 and 1/2".
    "jnwb.unit_quality.refractory_contamination": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="Hill contamination estimate",
        estimand="fraction of spikes from a contaminating source",
        unit="unitless",
        base="seconds",
    ),
    # "Mean pairwise Pearson correlation of binned spike counts"; window_s in seconds.
    "jnwb.spiking.spike_count_correlation": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="mean pairwise Pearson correlation",
        estimand="binned spike-count correlation",
        unit="unitless",
        base="seconds",
    ),
    # "Rate-invariant firing regularity (CV2, Lv, LvR) and Poisson-surprise bursts"; seconds.
    "jnwb.spiking.spike_regularity_and_bursts": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="local ISI regularity and Poisson-surprise burst detector",
        estimand="CV, CV2, Lv, LvR, and base-10 waiting-time surprise bursts",
        unit="unitless, ms, Hz, and s",
        base="seconds",
    ),
    # "Spike times of unit 1 (seconds)"; "Mutual Information (MI) in bits".
    "jnwb.connectivity._information.spike_mutual_information": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="plug-in discrete mutual information",
        estimand="mutual information between binned trains",
        unit="bits",
        base="seconds",
    ),
    # "extracellular potential"; "Curvature array in V/m^2"; (n_channels, n_times).
    "jnwb.spectral._reference.voltage_curvature_1d": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="three-point second difference",
        estimand="spatial voltage curvature",
        unit="V/m^2",
        base="samples, 0-based",
        axes="(n_channels, n_times)",
        mask_param="bad_channel_mask",
    ),
    # "Input class: the unit's individual spike waveforms"; "The SNR as a float".
    "jnwb.unit_quality.waveform_snr": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="signal-to-noise ratio",
        estimand="single-unit isolation on one channel",
        unit="unitless ratio",
        base="samples, 0-based",
    ),
    # Spike times in seconds; per-trial histogram divided by the bin width in seconds.
    "jnwb.analyzers.UnitAnalyzer.psth": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="peristimulus time histogram with bootstrap CI",
        estimand="trial-averaged firing rate",
        unit="spikes/s",
        base="seconds",
    ),
    # Spike times in seconds; ISI, refractory violations and a Fano factor over 1-s windows.
    "jnwb.analyzers.UnitAnalyzer.quality_metrics": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="ISI, refractory-violation and Fano-factor metrics",
        estimand="single-unit quality",
        unit="percent, unitless and s",
        base="seconds",
    ),
    # Spike times in seconds; each trial's spikes minus its onset, in seconds.
    "jnwb.analyzers.UnitAnalyzer.raster": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="onset-aligned spike times",
        estimand="per-trial spike times relative to onset",
        unit="s",
        base="seconds",
    ),
    # Spike times in seconds and acquisition ticks; returns the tick-to-seconds map.
    "jnwb.continuous.derive_tick_clock": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="tick span over spike span",
        estimand="map from acquisition ticks to spike-clock seconds",
        unit="ticks/s and s",
        base="seconds",
    ),
    # (n_channels, n_times) LFP voltage at fs Hz; Welch PSD, then vflip.
    "jnwb.laminar._vflip.vflip_from_lfp": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Welch PSD then vFLIP band-ratio crossover",
        estimand="laminar crossover contact",
        unit="contact index and um",
        base="samples at fs Hz",
        axes="(n_channels, n_times)",
        mask_param="bad_channel_mask",
        provenance_fields=("accepted", "crossover_contact", "rejection_reason"),
    ),
    # (n_channels, n_samples) continuous voltage at fs Hz; Hanning PSD, then vflip2.
    "jnwb.laminar._vflip2.vflip2_from_lfp": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="vFLIP2.m Hanning PSD then vFLIP2 fit",
        estimand="laminar crossover depth",
        unit="mm and contact index",
        base="samples at fs Hz",
        axes="(n_channels, n_samples) or (n_channels, n_samples, n_trials)",
        provenance_fields=("accepted", "crossover_channel", "omega"),
    ),
    # (n_channels, n_samples) continuous voltage at fs Hz; Hanning PSD, geometric-mean GI, then vflip_gi.
    "jnwb.laminar._vflip_gi.vflip_gi_from_lfp": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="vFLIP2.m Hanning PSD, per-contact geometric-mean normalization, then vFLIP-GI fit",
        estimand="laminar crossover depth of relative spectral composition",
        unit="mm and contact index",
        base="samples at fs Hz",
        axes="(n_channels, n_samples) or (n_channels, n_samples, n_trials)",
        mask_param="bad_channel_mask",
        provenance_fields=("accepted", "crossover_channel", "n_bad_channels", "bad_channel_mask"),
    ),
    # (n_channels, n_times) LFP at fs Hz; phase slopes across ordered contacts.
    "jnwb.laminar._zflip.zflip": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="cross-spectral phase slope with wPLI and surrogate gates",
        estimand="depth phase gradient and apparent delay",
        unit="radians/Hz, s and m/s",
        base="samples at fs Hz",
        axes="(n_channels, n_samples)",
        provenance_fields=("accepted", "directionality", "surrogate_seed_entropy"),
    ),
    # Laminar LFP at fs Hz; bad contacts, anchor and compartment labels.
    "jnwb.laminar_curation.curate_and_label": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="bad-contact curation, vFLIP anchor and graded fusion",
        estimand="per-contact cortical compartment labels",
        unit="labels, grade and um",
        base="samples at fs Hz",
        axes="(n_channels, n_epochs, n_samples)",
        provenance_fields=("grade", "anchor_source", "anchor_um", "parameters"),
    ),
    # "Welch power spectral density of a plain LFP array"; fs in Hz.
    "jnwb.spectral._psd.compute_psd": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Welch PSD",
        estimand="power spectral density",
        unit="input-units^2/Hz",
        base="samples at fs Hz",
    ),
    # "Decompose LFP trace into fundamental and harmonic components"; fs in Hz.
    "jnwb.spectral._psd.harmonic_analysis": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Welch PSD peak and harmonic tracking",
        estimand="fundamental frequency and harmonic powers",
        unit="Hz and input-units^2/Hz",
        base="samples at fs Hz",
    ),
    # "Fit 1/f spectral tilt via linear regression of log10 power versus log10 frequency".
    "jnwb.spectral._psd.spectral_tilt": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="log-log linear regression of the Welch PSD",
        estimand="aperiodic spectral slope",
        unit="unitless slope",
        base="samples at fs Hz",
    ),
    # Sorted spike times in seconds; one boolean per onset for a window in ms.
    "jnwb.statistics._firing.fire_indicator": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="spike presence in a window",
        estimand="whether a unit fired after each onset",
        unit="boolean",
        base="seconds",
    ),
    # Sorted spike times in seconds; True iff a spike falls in the window.
    "jnwb.statistics._firing.fires_in_window": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="spike presence in a window",
        estimand="whether a unit fired after one onset",
        unit="boolean",
        base="seconds",
    ),
    # "Firing rate (Hz)" in a window after an onset; sorted spike times in seconds.
    "jnwb.statistics._firing.rate_in_window": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="spike count over window width",
        estimand="firing rate in one window",
        unit="Hz",
        base="seconds",
    ),
    # A TFR-derived series against a spike-count series, both reduced to 1D.
    "jnwb.statistics._regression.cross_modal_comparison": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="lagged correlation with a circular-shift null",
        estimand="correlation between a TFR-derived series and a spike-count series",
        unit="unitless r and p",
        base="samples, 0-based",
    ),
    # Bivariate or conditional Granger causality; a log variance ratio; no rate parameter.
    "jnwb.connectivity._granger.granger": Declaration(
        input_class=frozenset({"spikes", "lfp"}),
        estimator="VAR log variance ratio, conditional on Z when given (Granger 1969; Geweke 1982)",
        estimand="Granger statistic in each direction and their difference",
        unit="log variance ratio",
        base="samples, 0-based",
    ),
    # All-pairs directed estimators; the unit follows the chosen method, q-values are unitless.
    "jnwb.connectivity._network.directed_network": Declaration(
        input_class=frozenset({"spikes", "lfp"}),
        estimator="all-pairs directed estimators with Benjamini-Hochberg FDR",
        estimand="directed influence matrix with p- and q-values per ordered pair",
        unit="method-dependent; q-values unitless",
        base="method-dependent: samples at fs Hz (psi), samples, 0-based (granger)",
    ),
    # Imaginary part of coherency (Nolte et al. 2004); a ratio of spectra, so unitless; fs in Hz.
    "jnwb.spectral._coupling.imaginary_coherency": Declaration(
        input_class=frozenset({"spikes", "lfp"}),
        estimator="Welch cross-spectrum, imaginary part of coherency (Nolte et al. 2004)",
        estimand="signed and absolute band means of Im(coherency), and mean coherence",
        unit="unitless",
        base="samples at fs Hz",
    ),
    # Converts 2-D arrays and metadata into NWB via write_nwb.
    "jnwb.devour._arrays.from_arrays": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="convert to NWB",
    ),
    # Converts simulation views (and optional trials) into NWB via write_nwb.
    "jnwb.jaxfne.write_simulation_view_nwb": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="convert to NWB",
    ),
    # Converts MATLAB .mat (v5/v7 and HDF5 v7.3) files into NWB via from_arrays.
    "jnwb.devour._mat.from_mat": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="convert to NWB",
    ),
    # Converts MNE BaseRaw recordings into NWB via from_arrays.
    "jnwb.devour._mne.from_mne": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="convert to NWB",
    ),
    # Writes a caller-built file; records WRITE_CATEGORY on its report.
    "jnwb.nwb_write.write_nwb": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="write or create",
    ),
    # Copies a file with declared changes; records TRANSFORM_CATEGORY on its report.
    "jnwb.nwb_write.transform_nwb": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="copy or transform",
    ),
    # Repairs a representation whose intended form is identified; records REPAIR_CATEGORY.
    "jnwb.nwb_write.repair_nwb": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="structural repair",
    ),
    # Normalizes declared units or layouts of one series; records NORMALIZE_CATEGORY.
    "jnwb.nwb_write.normalize_series_unit": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="normalize declared units or layouts",
    ),
    # Corrects one ragged index; a dry run writes nothing. Records REPAIR_CATEGORY.
    "jnwb.nwb_integrity.repair_ragged_index": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="structural repair",
    ),
    # Persists one cache entry as an ``.npz`` archive; the key mixes in the version.
    "jnwb.execution.cache_store": Declaration(
        input_class=frozenset(),
        estimator="",
        estimand="",
        unit="",
        base="",
        category="safe artifact persistence",
    ),
    # Spatial RF map from spike times; firing rate per visual-field condition in spikes/s.
    "jnwb.rf.map_rf_spikes": Declaration(
        input_class=frozenset({"spikes"}),
        estimator="spatial receptive field map",
        estimand="trial-averaged firing rate per visual-field location",
        unit="spikes/s",
        base="seconds",
    ),
    # Aperiodic-aware gain- and tilt-invariant spectrolaminar motif detector from LFP.
    "jnwb.laminar._vflip_aperiodic.vflip_aperiodic_gi_from_lfp": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="Welch PSD + aperiodic-excess depth-permutation Berger IUT",
        estimand="spectrolaminar motif acceptance and sub-contact crossover",
        unit="contact index / um",
        base="samples at fs Hz",
        axes="(n_channels, n_samples) or (n_channels, n_samples, n_trials)",
        mask_param="bad_channel_mask",
        provenance_fields=(
            "accepted",
            "index_space",
            "n_bad_channels",
            "bad_channel_mask",
            "surrogate_seed_entropy",
            "rejection_reason",
        ),
    ),
    # Composition-contract operations (category="composition contract" keeps signal/effect scans scoped cleanly).
    "jnwb.channel_qc.assess_channel_quality": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="six-criterion multichannel LFP quality assessment",
        estimand="per-channel quality masks, bridged pairs, and robust z-scores",
        unit="boolean masks and z-scores",
        base="samples at fs Hz",
        category="composition contract",
        axes="(n_channels, n_samples) or (n_channels, n_epochs, n_samples)",
        mask_param="bad_channel_mask",
        provenance_fields=("bad_mask", "usable_mask", "n_bad", "reasons", "bridged_pairs"),
    ),
    "jnwb.spectral._reference.common_average_reference": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="leave-bad-out common average reference",
        estimand="re-referenced LFP",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_channels, n_samples) or (n_channels, n_epochs, n_samples)",
        mask_param="bad_channel_mask",
    ),
    "jnwb.spectral._reference.common_median_reference": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="leave-bad-out common median reference",
        estimand="re-referenced LFP",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_channels, n_samples) or (n_channels, n_epochs, n_samples)",
        mask_param="bad_channel_mask",
    ),
    "jnwb.spectral._reference.bipolar_reference": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="adjacent-contact difference",
        estimand="bipolar re-referenced LFP",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_channels, n_samples)",
        mask_param="bad_channel_mask",
    ),
    "jnwb.spectral._reference.laplacian_reference": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="1-D spatial Laplacian reference",
        estimand="Laplacian re-referenced LFP",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_channels, n_samples)",
        mask_param="bad_channel_mask",
    ),
    "jnwb.artifact_repair.repair_lfp_trials": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="cross-channel transient detection + donor-only substitution or NaN masking",
        estimand="repaired or masked trial-segmented LFP",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_trials, n_channels, n_times)",
        mask_param="donor_mask",
        provenance_fields=(
            "action",
            "n_flagged_cells",
            "repaired_mask",
            "n_time_locked_samples_protected",
        ),
        grouping_param="groups, donor_mask",
    ),
    "jnwb.artifact_repair.detect_band_outliers": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="pooled cross-trial MAD outlier detector",
        estimand="outlier mask and pooled robust scale",
        unit="boolean mask and input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_trials, n_times)",
        mask_param="donor_mask",
        grouping_param="donor_mask",
    ),
    "jnwb.artifact_repair.repair_band_artifacts": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="band-wise cross-channel median detection + donor-only substitution or NaN masking",
        estimand="repaired or masked TFR power",
        unit="input-units^2",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_trials, n_channels, n_freqs, n_times) or (n_trials, n_freqs, n_times)",
        mask_param="donor_mask",
        grouping_param="groups, donor_mask",
    ),
    "jnwb.laminar_curation.evoked_csd_sink": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="smoothed interior-only evoked CSD sink localization",
        estimand="strongest and earliest evoked sink contact, z-score, and magnitude",
        unit="A/m^3, z-score, um, and ms",
        base="ms",
        category="composition contract",
        axes="(n_channels, n_times)",
        mask_param="usable_mask, interpolated_mask",
        provenance_fields=("strongest_contact", "strongest_z", "strongest_csd_magnitude"),
    ),
    "jnwb.laminar._vflip_aperiodic.vflip_aperiodic_gi": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="aperiodic-excess depth-permutation Berger IUT",
        estimand="spectrolaminar motif acceptance and sub-contact crossover",
        unit="contact index / um",
        base="frequencies in Hz",
        category="composition contract",
        axes="(n_channels, n_freqs)",
        mask_param="bad_channel_mask",
        provenance_fields=(
            "accepted",
            "index_space",
            "n_bad_channels",
            "bad_channel_mask",
            "surrogate_seed_entropy",
            "rejection_reason",
        ),
    ),
    "jnwb.statistics._laminar_contrast.pooled_laminar_contrast": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="cluster-preserving two-condition laminar contrast",
        estimand="contrast map, prevalence, and Holm-adjusted p-values",
        unit="input-units and p-values",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_probes, n_depth_bins, n_times)",
        grouping_param="probe_ids, unit_ids, null",
    ),
    "jnwb.permutation.trial_block_permutation": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="block-preserving label permutation",
        estimand="permuted labels respecting block/session structure",
        unit="labels",
        base="trials",
        category="composition contract",
        axes="(n_trials,)",
        grouping_param="blocks, groups",
    ),
    "jnwb.permutation.build_permutation_plan": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="reproducible hierarchical permutation schedule",
        estimand="seeded permutation index plan",
        unit="indices",
        base="trials",
        category="composition contract",
        axes="(n_trials,)",
        grouping_param="groups, blocks",
    ),
    "jnwb.permutation.permute_labels": Declaration(
        input_class=frozenset({"lfp", "spikes"}),
        estimator="grouped or global label permutation",
        estimand="permuted trial labels",
        unit="labels",
        base="trials",
        category="composition contract",
        axes="(n_trials,)",
        grouping_param="groups, scheme",
    ),
    "jnwb.filtering.notch_harmonics": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="sequential harmonic IIR notch filter",
        estimand="line-noise-attenuated LFP",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_channels, n_samples)",
        mask_param="bad_channel_mask",
    ),
    "jnwb.artifact_detection.detect_continuous_artifacts": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="cross-channel median |robust z| transient detector",
        estimand="artifact sample mask and intervals",
        unit="indices and seconds",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_channels, n_samples)",
        mask_param="bad_channel_mask",
        provenance_fields=("intervals", "intervals_s", "n_bad_channels", "flagged_fraction"),
    ),
    "jnwb.artifact_detection.bad_trials_single_channel": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="single-channel trial correlation or RMS outlier screen",
        estimand="per-trial bad mask and robust z-scores",
        unit="robust z-scores",
        base="trials",
        category="composition contract",
        axes="(n_trials, n_times)",
    ),
    "jnwb.artifact_repair.interpolate_intervals": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="merged-interval linear interpolation or NaN masking",
        estimand="repaired or masked 2-D array",
        unit="input-units",
        base="samples, 0-based",
        category="composition contract",
        axes="(n_samples, n_channels) or (n_channels, n_samples)",
    ),
    "jnwb.laminar._vflip_gi.diagnose_vflip_gi": Declaration(
        input_class=frozenset({"lfp"}),
        estimator="vFLIP-GI calibration-domain, aperiodic-tilt, and single-band diagnostic",
        estimand="vFLIP-GI result paired with confound and domain flags",
        unit="contact index",
        base="frequencies in Hz",
        category="composition contract",
        axes="(n_channels, n_freqs)",
        mask_param="bad_channel_mask",
        provenance_fields=(
            "in_calibration_domain",
            "aperiodic_tilt_flag",
            "single_band_flag",
            "vflip2_concordant",
        ),
    ),
}
