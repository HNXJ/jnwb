"""B4 acceptance test: unit-suffixed public parameter names, canonical spellings, and aliases."""
from __future__ import annotations

import inspect
import warnings

import numpy as np
import pytest

import jnwb


# (callable, canonical_name, deprecated_alias)
RENAME_PAIRS = [
    (jnwb.aperiodic_fit, "freqs_hz", "freqs"),
    (jnwb.aperiodic_fit, "freq_range_hz", "freq_range"),
    (jnwb.band_power, "freq_range_hz", "freq_range"),
    (jnwb.harmonic_analysis, "freq_range_hz", "freq_range"),
    (jnwb.spectral_tilt, "freq_range_hz", "freq_range"),
    (jnwb.cross_area_coherence, "freq_bands_hz", "freq_bands"),
    (jnwb.imaginary_coherency, "freq_range_hz", "freq_range"),
    (jnwb.wpli, "freq_range_hz", "freq_range"),
    (jnwb.coherence_bias_floor, "freq_bands_hz", "freq_bands"),
    (jnwb.partial_coherence, "freq_bands_hz", "freq_bands"),
    (jnwb.bandpass_filter, "low_cut_hz", "low_cut"),
    (jnwb.bandpass_filter, "high_cut_hz", "high_cut"),
    (jnwb.notch_filter, "freq_hz", "freq"),
    (jnwb.complex_tfr, "freqs_hz", "freqs"),
    (jnwb.morlet_wavelet, "f0_hz", "f0"),
    (jnwb.repair_band_artifacts, "freqs_hz", "freqs"),
    (jnwb.repair_band_artifacts, "band_ranges_hz", "band_ranges"),
    (jnwb.vflip, "freqs_hz", "freqs"),
    (jnwb.vflip, "band_low_hz", "band_low"),
    (jnwb.vflip, "band_high_hz", "band_high"),
    (jnwb.vflip, "contact_spacing_um", "contact_spacing"),
    (jnwb.vflip_from_lfp, "band_low_hz", "band_low"),
    (jnwb.vflip_from_lfp, "band_high_hz", "band_high"),
    (jnwb.vflip_from_lfp, "contact_spacing_um", "contact_spacing"),
    (jnwb.vflip2, "freqs_hz", "freqs"),
    (jnwb.vflip2, "contact_spacing_um", "contact_spacing"),
    (jnwb.vflip2_from_lfp, "contact_spacing_um", "contact_spacing"),
    (jnwb.xflip, "rows", "window"),
    (jnwb.xflip, "contact_spacing_um", "contact_spacing"),
    (jnwb.zflip, "rows", "window"),
    (jnwb.zflip, "freq_range_hz", "freq_range"),
    (jnwb.bin_spikes, "bin_ms", "bin_size_ms"),
    (jnwb.spike_mutual_information, "bin_ms", "bin_size_ms"),
    (jnwb.granger_nonparametric, "bands_hz", "bands"),
    (jnwb.granger_spectral, "bands_hz", "bands"),
    (jnwb.phase_slope_index, "bands_hz", "bands"),
    (jnwb.effective_rate, "fs", "rate"),
    (jnwb.gaze_departure_onsets, "fs", "rate"),
    (jnwb.build_time_resolved_matrix, "bin_ms", "bin_size_ms"),
    (jnwb.compute_population_trajectory, "bin_ms", "bin_size_ms"),
    (jnwb.UnitAnalyzer.psth, "bin_ms", "bin_size_ms"),
    (jnwb.UnitAnalyzer.autocorrelogram, "bin_ms", "bin_size_ms"),
    (jnwb.TFRAnalyzer.extract_band, "freqs_hz", "freqs"),
    (jnwb.TFRAnalyzer.correlate_areas, "freqs_hz", "freqs"),
]

DEPRECATED_NAMES = {
    "sampling_rate",
    "bin_size_ms",
    "freq_range",
    "freqs",
    "bands",
    "freq_bands",
    "band_low",
    "band_high",
    "band_ranges",
    "low_cut",
    "high_cut",
    "freq",
    "f0",
    "contact_spacing",
    "rate",
}

SAMPLING_RATE_CALLERS = {
    "band_power",
    "cross_area_coherence",
    "harmonic_analysis",
    "imaginary_coherency",
    "spectral_tilt",
    "wpli",
}


def _all_public_callables():
    for name in sorted(jnwb.__all__):
        obj = getattr(jnwb, name)
        if inspect.isfunction(obj):
            yield name, obj
    for cls in (jnwb.UnitAnalyzer, jnwb.TFRAnalyzer, jnwb.PopulationAnalyzer, jnwb.StatisticalAnalysis):
        for mname, member in inspect.getmembers(cls, predicate=inspect.isfunction):
            if not mname.startswith("_"):
                yield f"{cls.__name__}.{mname}", member


class TestB4SignatureScheme:
    def test_no_non_deprecated_parameter_uses_old_names(self):
        alias_map = {(fn, old) for fn, _, old in RENAME_PAIRS}
        offenders = []
        for qname, fn in _all_public_callables():
            sig = inspect.signature(fn)
            for pname, param in sig.parameters.items():
                if pname in DEPRECATED_NAMES:
                    if pname == "sampling_rate" and qname in SAMPLING_RATE_CALLERS:
                        continue
                    if (fn, pname) in alias_map:
                        assert param.kind is inspect.Parameter.KEYWORD_ONLY, (
                            f"{qname}.{pname} must be KEYWORD_ONLY"
                        )
                        continue
                    # `rate` in onset_fitting / spiking / causal_exp_smooth is a firing-rate array, not sampling rate
                    if pname == "rate" and qname in (
                        "causal_exp_smooth",
                        "causal_gaussian_smooth",
                        "fit_exponential_onset",
                        "gaussian_smooth_rate",
                    ):
                        continue
                    offenders.append(f"{qname}.{pname}")
        assert not offenders, f"Unmigrated B4 parameter names: {offenders}"

    def test_window_exemptions_and_rows_canonical(self):
        for fn in (jnwb.xflip, jnwb.zflip):
            params = inspect.signature(fn).parameters
            assert "rows" in params
            assert params["window"].kind is inspect.Parameter.KEYWORD_ONLY
        for fn in (jnwb.phase_slope_index, jnwb.vflip_from_lfp):
            param = inspect.signature(fn).parameters["window"]
            assert param.default == "hann"
        assert "sample indices" in (jnwb.jrsa.__doc__ or "")

    @pytest.mark.parametrize(
        "fn,canonical,old",
        RENAME_PAIRS,
        ids=[f"{fn.__qualname__}.{old}" for fn, _, old in RENAME_PAIRS],
    )
    def test_every_renamed_alias_is_keyword_only(self, fn, canonical, old):
        params = inspect.signature(fn).parameters
        assert canonical in params, f"{fn.__qualname__} missing canonical {canonical}"
        assert old in params, f"{fn.__qualname__} missing deprecated alias {old}"
        assert params[old].kind is inspect.Parameter.KEYWORD_ONLY


class TestB4BehavioralEquivalenceAndRefusals:
    def test_required_default_parameters_raise_type_error_when_omitted(self):
        rng = np.random.default_rng(0)
        sig = rng.standard_normal(256)
        with pytest.raises(TypeError, match="requires"):
            jnwb.partial_coherence(sig, sig, sig, fs=100.0)
        with pytest.raises(TypeError, match="requires"):
            jnwb.coherence_bias_floor(rng.standard_normal((2, 4, 256)), fs=100.0)
        with pytest.raises(TypeError, match="requires"):
            jnwb.aperiodic_fit(np.linspace(1.0, 50.0, 20), np.ones(20))
        with pytest.raises(TypeError, match="requires"):
            jnwb.bandpass_filter(sig, 100.0)
        with pytest.raises(TypeError, match="requires"):
            jnwb.morlet_wavelet(fs=100.0)
        with pytest.raises(TypeError, match="requires"):
            jnwb.complex_tfr(sig, 100.0)
        with pytest.raises(TypeError, match="requires"):
            jnwb.repair_band_artifacts(np.ones((2, 4, 10)))
        with pytest.raises(TypeError, match="requires"):
            jnwb.vflip2(np.ones((8, 50)), np.linspace(1.0, 50.0, 50))
        with pytest.raises(TypeError, match="requires"):
            jnwb.effective_rate(sig)
        with pytest.raises(TypeError, match="requires"):
            jnwb.gaze_departure_onsets(sig, baseline_window_s=(0.0, 0.1), reference_trials=[0])
        with pytest.raises(TypeError, match="requires"):
            jnwb.granger_nonparametric(sig, sig, fs=100.0)

    def test_frozen_and_core_aliases_warn_match_and_refuse_conflicts(self):
        rng = np.random.default_rng(7)
        t = np.linspace(0, 2.0, 2000, endpoint=False)
        x = np.sin(2 * np.pi * 10.0 * t) + 0.1 * rng.standard_normal(len(t))
        y = np.sin(2 * np.pi * 10.0 * t + 0.4) + 0.1 * rng.standard_normal(len(t))

        # band_power (frozen)
        bp_new = jnwb.band_power(x, fs=1000.0, freq_range_hz=(8.0, 14.0), normalize=False)
        with pytest.warns(DeprecationWarning, match="freq_range"):
            bp_old = jnwb.band_power(x, fs=1000.0, freq_range=(8.0, 14.0), normalize=False)
        assert bp_new == bp_old
        with pytest.warns(DeprecationWarning, match="freq_range"):
            with pytest.raises(ValueError, match="Conflicting values"):
                jnwb.band_power(x, fs=1000.0, freq_range_hz=(8.0, 14.0), freq_range=(1.0, 4.0), normalize=False)

        # sampling_rate warning
        with pytest.warns(DeprecationWarning, match="sampling_rate"):
            bp_sr = jnwb.band_power(x, sampling_rate=1000.0, freq_range_hz=(8.0, 14.0), normalize=False)
        assert bp_sr == bp_new

        # harmonic_analysis (frozen)
        ha_new = jnwb.harmonic_analysis(x, fs=1000.0, freq_range_hz=(5.0, 50.0))
        with pytest.warns(DeprecationWarning, match="freq_range"):
            ha_old = jnwb.harmonic_analysis(x, fs=1000.0, freq_range=(5.0, 50.0))
        assert ha_new["fundamental_freq"] == ha_old["fundamental_freq"]

        # imaginary_coherency (frozen)
        ic_new = jnwb.imaginary_coherency(x, y, fs=1000.0, freq_range_hz=(8.0, 14.0), signal_class="lfp")
        with pytest.warns(DeprecationWarning, match="freq_range"):
            ic_old = jnwb.imaginary_coherency(x, y, fs=1000.0, freq_range=(8.0, 14.0), signal_class="lfp")
        assert ic_new == ic_old

        # cross_area_coherence (frozen)
        cac_new = jnwb.cross_area_coherence(x, y, fs=1000.0, freq_bands_hz={"alpha": (8.0, 14.0)}, n_surrogates=5, rng=1)
        with pytest.warns(DeprecationWarning, match="freq_bands"):
            cac_old = jnwb.cross_area_coherence(x, y, fs=1000.0, freq_bands={"alpha": (8.0, 14.0)}, n_surrogates=5, rng=1)
        assert cac_new["band_coherence"] == cac_old["band_coherence"]

        # bin_spikes (frozen)
        spikes = np.array([0.1, 0.25, 0.5, 0.75])
        bs_new = jnwb.bin_spikes(spikes, window_s=(0.0, 1.0), bin_ms=50.0)
        with pytest.warns(DeprecationWarning, match="bin_size_ms"):
            bs_old = jnwb.bin_spikes(spikes, window_s=(0.0, 1.0), bin_size_ms=50.0)
        np.testing.assert_array_equal(bs_new, bs_old)
        with pytest.warns(DeprecationWarning, match="bin_size_ms"):
            with pytest.raises(ValueError, match="Conflicting values"):
                jnwb.bin_spikes(spikes, window_s=(0.0, 1.0), bin_ms=50.0, bin_size_ms=25.0)

        # effective_rate & gaze_departure_onsets
        er_new = jnwb.effective_rate(x, fs=1000.0)
        with pytest.warns(DeprecationWarning, match="rate"):
            er_old = jnwb.effective_rate(x, rate=1000.0)
        assert er_new.repeat_fraction == er_old.repeat_fraction

        # xflip rows vs window
        lfp = rng.standard_normal((8, 400))
        xf_new = jnwb.xflip(lfp, rows=(0, 7), n_surrogates=0)
        with pytest.warns(DeprecationWarning, match="window"):
            xf_old = jnwb.xflip(lfp, window=(0, 7), n_surrogates=0)
        assert xf_new.boundaries == xf_old.boundaries
