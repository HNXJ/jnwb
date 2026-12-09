"""Unit tests for jnwb.spectral -- generic spectral/oscillatory analysis (band power,
cross-area coherence, 1/f tilt, imaginary coherency, re-referencing).
"""
from __future__ import annotations

import inspect
import warnings

import jnwb
import numpy as np
import pytest

from jnwb.spectral import (
    to_db,
    aggregate_to_db,
    DB_AGGREGATIONS,
    harmonic_analysis,
    cross_area_coherence,
    spectral_tilt,
    AperiodicFitResult,
    aperiodic_fit,
    band_power,
    relative_power,
    RELATIVE_POWER_MODELS,
    imaginary_coherency,
    bipolar_reference,
    laplacian_reference,
    CANONICAL_BANDS,
    compute_psd,
    compute_multitaper_psd,
    voltage_curvature_1d,
    current_source_density_1d,
)
from jnwb.analyzers import TFRAnalyzer


def _advanced_once(seed):
    """The state of `default_rng(seed)` after the one child-seed draw."""
    gen = np.random.default_rng(seed)
    gen.integers(0, 2**63 - 1)
    return gen.bit_generator.state


class TestPublicImport:
    def test_importable_from_top_level_jnwb(self):
        import jnwb
        assert jnwb.to_db is to_db
        assert jnwb.harmonic_analysis is harmonic_analysis
        assert jnwb.cross_area_coherence is cross_area_coherence
        assert jnwb.spectral_tilt is spectral_tilt
        assert jnwb.AperiodicFitResult is AperiodicFitResult
        assert jnwb.aperiodic_fit is aperiodic_fit
        assert jnwb.band_power is band_power
        assert jnwb.relative_power is relative_power
        assert jnwb.RELATIVE_POWER_MODELS is RELATIVE_POWER_MODELS
        assert jnwb.imaginary_coherency is imaginary_coherency
        assert jnwb.bipolar_reference is bipolar_reference
        assert jnwb.laplacian_reference is laplacian_reference
        assert jnwb.CANONICAL_BANDS is CANONICAL_BANDS
        assert jnwb.compute_psd is compute_psd
        assert jnwb.compute_multitaper_psd is compute_multitaper_psd
        assert jnwb.voltage_curvature_1d is voltage_curvature_1d
        assert jnwb.current_source_density_1d is current_source_density_1d

    def test_listed_in_jnwb_all(self):
        import jnwb
        for name in ("compute_psd", "compute_multitaper_psd", "voltage_curvature_1d", "current_source_density_1d"):
            assert name in jnwb.__all__


class TestComputePsd:
    def test_returns_freqs_and_psd_arrays(self):
        fs = 1000.0
        t = np.arange(0, 2.0, 1.0 / fs)
        x = np.sin(2 * np.pi * 40.0 * t)
        freqs, psd = compute_psd(x, fs)
        assert freqs.shape == psd.shape
        assert freqs[0] == pytest.approx(0.0)

    def test_peak_frequency_recovered(self):
        fs = 1000.0
        t = np.arange(0, 2.0, 1.0 / fs)
        x = np.sin(2 * np.pi * 40.0 * t)
        freqs, psd = compute_psd(x, fs)
        peak = freqs[np.argmax(psd)]
        assert abs(peak - 40.0) < 2.0

    def test_channel_major_input_agrees_with_the_multitaper_sibling(self):
        """`nperseg` came from `len(lfp_data)` whatever `axis` meant, so an (8, 4000)
        array was segmented into 8 samples: compute_psd returned a 5-bin spectrum while
        compute_multitaper_psd(axis=-1) returned 2001 bins over the same data."""
        fs = 1000.0
        t = np.arange(4000) / fs
        channel_major = np.stack([np.sin(2 * np.pi * 40.0 * t)] * 8)

        freqs, psd = compute_psd(channel_major, fs, axis=-1)
        mt_freqs, mt_psd = compute_multitaper_psd(channel_major, fs, axis=-1)

        assert len(freqs) > 100, "axis=-1 must segment along time, not across channels"
        peak = freqs[np.argmax(np.asarray(psd).mean(axis=0))]
        mt_peak = mt_freqs[np.argmax(np.asarray(mt_psd).mean(axis=0))]
        assert peak == pytest.approx(mt_peak, abs=2.0)
        assert peak == pytest.approx(40.0, abs=2.0)

    def test_the_default_axis_still_reads_time_major_data(self):
        fs = 1000.0
        t = np.arange(4000) / fs
        time_major = np.stack([np.sin(2 * np.pi * 40.0 * t)] * 8).T
        freqs, psd = compute_psd(time_major, fs)
        assert freqs[np.argmax(np.asarray(psd).mean(axis=-1))] == pytest.approx(40.0, abs=2.0)

    def test_a_single_sample_raises_rather_than_returning_a_zero_spectrum(self):
        with pytest.raises(ValueError, match="at least"):
            compute_psd(np.array([[1.0]]), 1000.0)

    def test_empty_and_non_finite_input_raise_like_the_other_estimators(self):
        with pytest.raises(ValueError, match="empty"):
            compute_psd(np.array([]), 1000.0)
        bad = np.ones(500)
        bad[3] = np.nan
        with pytest.raises(ValueError, match="finite"):
            compute_psd(bad, 1000.0)

    def test_a_non_positive_sampling_rate_raises(self):
        for bad_fs in (0.0, -1000.0, np.nan, np.inf):
            with pytest.raises(ValueError, match="positive and finite"):
                compute_psd(np.ones(500), bad_fs)

    def test_an_out_of_range_axis_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            compute_psd(np.ones((8, 400)), 1000.0, axis=5)

    def test_the_default_segment_is_unchanged_by_the_nperseg_argument(self):
        """`nperseg=None` keeps the segment of min(n_times, int(fs)) bit for bit."""
        from scipy import signal as sp_signal
        rng = np.random.default_rng(7)
        for shape, fs, axis in (((3000, 4), 1000.0, 0), ((4, 700), 1000.0, -1), ((2500,), 400.0, 0)):
            x = rng.standard_normal(shape)
            freqs, psd = compute_psd(x, fs, axis=axis)
            ref_f, ref_p = sp_signal.welch(x, fs=fs, nperseg=min(x.shape[axis], int(fs)), axis=axis)
            np.testing.assert_array_equal(freqs, ref_f)
            np.testing.assert_array_equal(psd, ref_p)
            np.testing.assert_array_equal(compute_psd(x, fs, axis=axis, nperseg=None)[1], psd)

    def test_nperseg_is_the_welch_segment_length(self):
        from scipy import signal as sp_signal
        x = np.random.default_rng(8).standard_normal((4000, 3))
        freqs, psd = compute_psd(x, 10000.0, nperseg=256)
        ref_f, ref_p = sp_signal.welch(x, fs=10000.0, nperseg=256, axis=0)
        np.testing.assert_array_equal(freqs, ref_f)
        np.testing.assert_array_equal(psd, ref_p)
        assert freqs[1] - freqs[0] == pytest.approx(10000.0 / 256)

    @pytest.mark.parametrize("bad", [1, 0, -4, 4001, 2.5, True, "256"])
    def test_an_nperseg_outside_two_to_the_trace_length_raises(self, bad):
        with pytest.raises(ValueError, match="nperseg"):
            compute_psd(np.ones(4000), 1000.0, nperseg=bad)

    def test_default_nperseg_with_low_sampling_rate_is_valid(self):
        """When fs < 2, default segment is floored at 2 samples, so Welch never runs with 0 or 1 samples."""
        rng = np.random.default_rng(42)
        x = rng.standard_normal(50)
        freqs, psd = compute_psd(x, fs=1.0)
        assert len(freqs) == 2
        assert freqs[1] == 0.5
        assert np.all(psd > 0.0)
        freqs, psd = compute_psd(x, fs=0.5)
        assert len(freqs) == 2
        assert freqs[1] == 0.25
        assert np.all(psd > 0.0)

    def test_listed_in_jnwb_all(self):
        import jnwb
        for name in ("to_db", "harmonic_analysis", "cross_area_coherence", "spectral_tilt",
                     "band_power", "imaginary_coherency", "bipolar_reference",
                     "laplacian_reference", "CANONICAL_BANDS"):
            assert name in jnwb.__all__


class TestCanonicalBands:
    def test_expected_band_edges(self):
        assert CANONICAL_BANDS["theta"] == (4.0, 8.0)
        assert CANONICAL_BANDS["alpha"] == (8.0, 14.0)
        assert CANONICAL_BANDS["beta"] == (14.0, 30.0)
        assert CANONICAL_BANDS["low_gamma"] == (30.0, 50.0)
        assert CANONICAL_BANDS["high_gamma"] == (50.0, 80.0)


class TestToDb:
    def test_unity_ratio_is_zero_db(self):
        assert to_db(1.0) == pytest.approx(0.0)

    def test_ten_x_ratio_is_ten_db(self):
        assert to_db(10.0) == pytest.approx(10.0)


def _sine(freq_hz, sampling_rate=1000.0, duration_s=2.0, amplitude=1.0, phase=0.0):
    t = np.arange(0, duration_s, 1.0 / sampling_rate)
    return amplitude * np.sin(2 * np.pi * freq_hz * t + phase), t


class TestHarmonicAnalysis:
    def test_empty_input_is_rejected(self):
        """INTENTIONAL BREAK (0.2.4): returned fundamental_freq 0.0, a valid-looking frequency."""
        with pytest.raises(ValueError, match="empty"):
            harmonic_analysis(np.array([]), sampling_rate=1000.0)

    def test_a_one_sample_trace_is_rejected(self):
        with pytest.raises(ValueError, match="at least 2"):
            harmonic_analysis(np.array([5.0]), fs=1000.0, freq_range=(0.0, 10.0))

    def test_constant_trace_has_no_fundamental(self):
        result = harmonic_analysis(np.full(4000, 3.0), sampling_rate=1000.0)
        assert np.isnan(result["fundamental_freq"])
        assert np.isnan(result["harmonic_ratio"])
        assert result["harmonics"] == {}

    def test_finds_fundamental_frequency_of_pure_tone(self):
        trace, _ = _sine(10.0, sampling_rate=1000.0, duration_s=4.0)
        result = harmonic_analysis(trace, sampling_rate=1000.0, freq_range=(1.0, 90.0))
        assert result["fundamental_freq"] == pytest.approx(10.0, abs=1.0)


class TestCrossAreaCoherence:
    def test_identical_signals_have_high_coherence(self):
        trace, _ = _sine(10.0, sampling_rate=1000.0, duration_s=4.0)
        result = cross_area_coherence(trace, trace, sampling_rate=1000.0, freq_bands="canonical")
        assert result["band_coherence"]["theta"] > 0.9

    def test_mismatched_lengths_raise_rather_than_returning_zeros(self):
        """INTENTIONAL BREAK (0.2.4).

        This returned a dict of zeros with a log warning. A caller reading
        `peak_coherence_value` got 0.0, which is exactly what a genuine measurement of
        no coupling looks like, and no key in the result marked it as absent.
        """
        with pytest.raises(ValueError, match=r"must have the same length"):
            cross_area_coherence(
                np.zeros(100), np.zeros(50), sampling_rate=1000.0, freq_bands="canonical"
            )

    def test_mismatched_length_error_names_both_lengths(self):
        with pytest.raises(ValueError) as excinfo:
            cross_area_coherence(
                np.zeros(4096), np.zeros(2048), sampling_rate=1000.0, freq_bands="canonical"
            )
        message = str(excinfo.value)
        assert "4096" in message and "2048" in message

    def test_equal_lengths_are_unaffected(self):
        rng = np.random.default_rng(0)
        out = cross_area_coherence(
            rng.normal(size=4096), rng.normal(size=4096),
            sampling_rate=1000.0, freq_bands="canonical", n_surrogates=3,
        )
        assert np.asarray(out["coherence_spectrum"]).size > 0

    def test_default_freq_bands_is_canonical_bands(self):
        trace, _ = _sine(10.0, sampling_rate=1000.0, duration_s=4.0)
        result = cross_area_coherence(trace, trace, sampling_rate=1000.0, freq_bands="canonical")
        assert set(result["band_coherence"].keys()) == set(CANONICAL_BANDS.keys())


class TestSpectralTilt:
    def test_empty_input_is_rejected(self):
        with pytest.raises(ValueError, match="empty"):
            spectral_tilt(np.array([]), sampling_rate=1000.0)

    def test_pink_noise_has_negative_exponent(self):
        rng = np.random.default_rng(0)
        white = rng.standard_normal(20000)
        # crude 1/f pink noise via cumulative sum (integrated white noise)
        pink = np.cumsum(white)
        pink -= pink.mean()
        result = spectral_tilt(pink, sampling_rate=1000.0, freq_range=(1.0, 100.0))
        assert result["slope"] < 0

    def test_the_exponent_key_is_removed(self):
        """`exponent` held the signed slope, the opposite sign of `aperiodic_fit`'s exponent.
        Deprecated in 0.2.7 for `slope`, it is gone in 0.2.10: reading it raises KeyError."""
        pink = np.cumsum(np.random.default_rng(0).standard_normal(20000))
        result = spectral_tilt(pink, sampling_rate=1000.0, freq_range=(1.0, 100.0))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert np.isfinite(result["slope"])
            with pytest.raises(KeyError):
                result["exponent"]
        assert "exponent" not in result and result.get("exponent") is None

    def test_flat_zero_signal_has_undefined_tilt_without_warning(self):
        """INTENTIONAL BREAK (0.2.4).

        An all-zero trace reported exponent, offset and fit quality of 0.0, which reads as a
        measured flat spectrum. It has no positive power to fit, so all three are NaN.
        """
        import warnings
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            result = spectral_tilt(np.zeros(1000), fs=1000.0)
            assert len(record) == 0, f"Expected zero warnings, got: {[r.message for r in record]}"
        assert np.isnan(result["slope"])
        assert np.isnan(result["offset"])
        assert np.isnan(result["fit_quality"])

    def test_constant_signal_has_undefined_tilt(self):
        result = spectral_tilt(np.full(1000, 5.0), sampling_rate=1000.0)
        assert np.isnan(result["slope"])
        assert np.isnan(result["offset"])
        assert np.isnan(result["fit_quality"])


class TestBandPower:
    def test_empty_input_is_rejected(self):
        """INTENTIONAL BREAK (0.2.4): returned 0.0, a measured absence of power."""
        with pytest.raises(ValueError, match="empty"):
            band_power(np.array([]), sampling_rate=1000.0, freq_range=(4, 8), normalize=False)

    def test_a_one_sample_trace_or_baseline_is_rejected(self):
        with pytest.raises(ValueError, match="lfp_trace has 1 sample.*at least 2"):
            band_power(np.array([5.0]), fs=1000.0, freq_range=(0.0, 10.0), normalize=False)
        trace = np.random.default_rng(0).standard_normal(2000)
        with pytest.raises(ValueError, match="baseline has 1 sample"):
            band_power(trace, fs=1000.0, freq_range=(4, 8), baseline=np.array([5.0]))

    def test_tone_in_band_has_higher_power_than_out_of_band(self):
        trace, _ = _sine(10.0, sampling_rate=1000.0, duration_s=4.0, amplitude=5.0)
        in_band = band_power(trace, fs=1000.0, freq_range=(8, 12), normalize=False)
        out_of_band = band_power(trace, fs=1000.0, freq_range=(60, 80), normalize=False)
        assert in_band > out_of_band


class TestImaginaryCoherency:
    def test_zero_lag_mixed_source_has_near_zero_icoh(self):
        rng = np.random.default_rng(1)
        source = rng.standard_normal(5000)
        x = source + 0.01 * rng.standard_normal(5000)
        y = source + 0.01 * rng.standard_normal(5000)
        result = imaginary_coherency(x, y, sampling_rate=1000.0, freq_range=(1, 100))
        assert result["coh_mag_mean"] > 0.5
        assert abs(result["icoh_mean"]) < 0.1

    def test_empty_input_is_rejected(self):
        with pytest.raises(ValueError, match="empty"):
            imaginary_coherency(np.array([]), np.array([]), sampling_rate=1000.0, freq_range=(1, 100))


class TestBipolarReference:
    def test_drops_one_channel(self):
        data = np.arange(12, dtype=float).reshape(4, 3)
        out = bipolar_reference(data)
        assert out.shape == (3, 3)

    def test_common_signal_cancels(self):
        common = np.array([1.0, 2.0, 3.0])
        data = np.stack([common, common, common])
        out = bipolar_reference(data)
        assert np.allclose(out, 0.0)

    def test_rejects_non_2d_input(self):
        with pytest.raises(ValueError):
            bipolar_reference(np.zeros(5))

    def test_a_short_channel_order_is_refused_not_silently_truncated(self):
        """8 channels with a 3-entry order used to return 2 channels and no warning."""
        data = np.random.default_rng(0).normal(size=(8, 100))
        with pytest.raises(ValueError, match="must name every channel exactly once"):
            bipolar_reference(data, channel_order=np.arange(3))

    def test_a_repeated_channel_order_is_refused(self):
        data = np.random.default_rng(0).normal(size=(8, 100))
        with pytest.raises(ValueError, match="permutation"):
            bipolar_reference(data, channel_order=np.zeros(8, dtype=int))

    def test_a_valid_permutation_reorders_and_is_deterministic(self):
        data = np.random.default_rng(1).normal(size=(6, 40))
        order = np.array([5, 4, 3, 2, 1, 0])
        first = bipolar_reference(data, channel_order=order)
        second = bipolar_reference(data, channel_order=order)
        assert np.array_equal(first, second)
        np.testing.assert_allclose(first, bipolar_reference(data[order]))


class TestLaplacianReference:
    def test_preserves_channel_count(self):
        data = np.arange(12, dtype=float).reshape(4, 3)
        out = laplacian_reference(data)
        assert out.shape == (4, 3)

    def test_common_signal_cancels_on_interior_channels(self):
        common = np.array([1.0, 2.0, 3.0])
        data = np.stack([common, common, common, common])
        out = laplacian_reference(data)
        assert np.allclose(out[1:-1], 0.0)

    def test_a_non_permutation_channel_order_is_refused(self):
        """`result[order] = out` left rows unwritten, so the function returned uninitialised
        memory: two identical calls disagreed and values of order 1e-297 appeared in the
        output, indistinguishable from a measured amplitude."""
        data = np.arange(40.0).reshape(8, 5)
        with pytest.raises(ValueError, match="permutation"):
            laplacian_reference(data, channel_order=np.zeros(8, dtype=int))
        with pytest.raises(ValueError, match="must name every channel exactly once"):
            laplacian_reference(data, channel_order=np.arange(3))
        with pytest.raises(ValueError, match="permutation"):
            laplacian_reference(data, channel_order=np.arange(1, 9))

    def test_a_non_integer_channel_order_is_refused(self):
        data = np.arange(40.0).reshape(8, 5)
        with pytest.raises(ValueError, match="integer index array"):
            laplacian_reference(data, channel_order=np.linspace(0, 7, 8))

    def test_repeated_calls_on_a_valid_permutation_are_bit_identical(self):
        data = np.random.default_rng(2).normal(size=(8, 64))
        order = np.array([3, 0, 1, 2, 7, 4, 5, 6])
        results = [laplacian_reference(data, channel_order=order) for _ in range(5)]
        for other in results[1:]:
            assert np.array_equal(results[0], other)
        assert np.isfinite(results[0]).all()

    def test_channel_order_un_permutes_back_to_input_positions(self):
        """Every channel the caller passed is present in the output at its own row."""
        data = np.random.default_rng(3).normal(size=(5, 30))
        order = np.array([4, 3, 2, 1, 0])
        out = laplacian_reference(data, channel_order=order)
        reference = laplacian_reference(data[order])
        np.testing.assert_allclose(out[order], reference)


class TestAggregateToDb:
    """The log-last contract: aggregate ratios, take 10*log10 exactly once.

    These tests pin the *defect* the function exists to prevent, not just its happy path --
    averaging decibels is a Jensen error, and the whole point of the primitive is that the
    wrong order is unreachable through it.
    """

    def test_matches_hand_computed_log_last(self):
        power = np.array([[2.0, 4.0]])
        baseline = np.array([[1.0, 2.0]])
        # ratios 2.0 and 2.0 -> mean 2.0 -> 10*log10(2.0)
        got = aggregate_to_db(power, baseline, how="mean_of_ratios", aggregate_over=1)
        np.testing.assert_allclose(got, 10.0 * np.log10(2.0))

    def test_differs_from_averaging_decibels(self):
        """The Jensen gap is real and non-zero for any non-degenerate ratio spread."""
        power = np.array([[1.0, 100.0]])
        baseline = np.ones((1, 2))
        log_last = aggregate_to_db(power, baseline, how="mean_of_ratios", aggregate_over=1)
        log_first = np.mean(to_db(power / baseline), axis=1)
        assert not np.allclose(log_last, log_first)
        # log-last is the larger: mean(log x) <= log(mean x) by Jensen.
        assert log_last[0] > log_first[0]

    def test_two_estimands_actually_differ_when_baseline_varies(self):
        power = np.array([[1.0, 10.0]])
        baseline = np.array([[1.0, 100.0]])
        mor = aggregate_to_db(power, baseline, how="mean_of_ratios", aggregate_over=1)
        rom = aggregate_to_db(power, baseline, how="ratio_of_means", aggregate_over=1)
        assert not np.allclose(mor, rom)

    def test_estimands_coincide_when_baseline_constant(self):
        power = np.array([[2.0, 6.0]])
        baseline = np.full((1, 2), 2.0)
        mor = aggregate_to_db(power, baseline, how="mean_of_ratios", aggregate_over=1)
        rom = aggregate_to_db(power, baseline, how="ratio_of_means", aggregate_over=1)
        np.testing.assert_allclose(mor, rom)

    def test_how_is_required_keyword(self):
        with pytest.raises(TypeError):
            aggregate_to_db(np.ones(3), np.ones(3))

    def test_geometric_mean_rejected_with_reason(self):
        """geomean is mean-of-dB identically, so offering it would ship the bug."""
        r = np.array([1.0, 4.0, 16.0])
        np.testing.assert_allclose(to_db(float(np.exp(np.mean(np.log(r))))), np.mean(to_db(r)))
        with pytest.raises(ValueError, match="deliberately unsupported"):
            aggregate_to_db(np.ones(3), np.ones(3), how="geomean")

    def test_unknown_how_and_nan_policy_rejected(self):
        with pytest.raises(ValueError, match="how must be one of"):
            aggregate_to_db(np.ones(3), np.ones(3), how="median_of_ratios")
        with pytest.raises(ValueError, match="nan_policy"):
            aggregate_to_db(np.ones(3), np.ones(3), how="mean_of_ratios", nan_policy="drop")

    def test_negative_input_raises_as_db_tripwire(self):
        db_like = np.array([-3.0, 1.0, -0.5])
        with pytest.raises(ValueError, match="not ratio-scale power"):
            aggregate_to_db(db_like, np.ones(3), how="mean_of_ratios")
        with pytest.raises(ValueError, match="baseline contains negative"):
            aggregate_to_db(np.ones(3), -np.ones(3), how="mean_of_ratios")

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    @pytest.mark.parametrize("aggregate_over", [None, 1])
    def test_a_zero_baseline_raises_as_relative_power_does(self, how, aggregate_over):
        power = np.array([[2.0, 4.0]])
        baseline = np.array([[1.0, 0.0]])
        with pytest.raises(ValueError, match="baseline contains zero"):
            relative_power(power, baseline)
        with pytest.raises(ValueError, match="baseline contains zero"):
            aggregate_to_db(power, baseline, how=how, aggregate_over=aggregate_over)

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    def test_a_zero_baseline_under_nan_power_is_exempt_only_under_omit(self, how):
        power = np.array([[2.0, np.nan]])
        baseline = np.array([[1.0, 0.0]])
        with pytest.raises(ValueError, match="baseline contains zero"):
            aggregate_to_db(power, baseline, how=how, aggregate_over=1, nan_policy="propagate")
        np.testing.assert_allclose(
            aggregate_to_db(power, baseline, how=how, aggregate_over=1, nan_policy="omit"),
            [to_db(2.0)], rtol=1e-12)

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    def test_a_zero_baseline_under_infinite_power_raises_under_omit(self, how):
        """+inf power is not omitted, so its zero baseline reaches the ratio."""
        power = np.array([[2.0, np.inf]])
        baseline = np.array([[1.0, 0.0]])
        with pytest.raises(ValueError, match="baseline contains zero"):
            aggregate_to_db(power, baseline, how=how, aggregate_over=1, nan_policy="omit")

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    @pytest.mark.parametrize("aggregate_over", [None, 1])
    def test_an_infinite_baseline_raises_as_relative_power_does(self, how, aggregate_over):
        """power / inf is 0, which returned -inf dB where relative_power raises."""
        power = np.array([[2.0, 4.0]])
        baseline = np.array([[1.0, np.inf]])
        with pytest.raises(ValueError, match="finite"):
            relative_power(power, baseline)
        with pytest.raises(ValueError, match="baseline is infinite"):
            aggregate_to_db(power, baseline, how=how, aggregate_over=aggregate_over)

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    def test_an_infinite_baseline_under_nan_power_is_exempt_only_under_omit(self, how):
        power = np.array([[2.0, np.nan]])
        baseline = np.array([[1.0, np.inf]])
        with pytest.raises(ValueError, match="baseline is infinite"):
            aggregate_to_db(power, baseline, how=how, aggregate_over=1, nan_policy="propagate")
        np.testing.assert_allclose(
            aggregate_to_db(power, baseline, how=how, aggregate_over=1, nan_policy="omit"),
            [to_db(2.0)], rtol=1e-12)

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    @pytest.mark.parametrize("aggregate_over", [None, 1])
    def test_a_subnormal_baseline_whose_ratio_overflows_raises(self, how, aggregate_over):
        """Finite power over the smallest subnormal overflows to +inf dB, with only a warning."""
        power = np.array([[2.0, 4.0]])
        tiny = np.full((1, 2), 5e-324)
        with pytest.raises(ValueError, match="overflows"):
            aggregate_to_db(power, tiny, how=how, aggregate_over=aggregate_over)
        # A small baseline whose ratio stays in range is still a number.
        assert np.all(np.isfinite(
            aggregate_to_db(power, np.full((1, 2), 1e-300), how=how, aggregate_over=aggregate_over)))

    @pytest.mark.parametrize("how", DB_AGGREGATIONS)
    @pytest.mark.parametrize("aggregate_over", [None, 1])
    def test_an_infinite_power_under_propagate_gives_inf_db_without_raising(self, how, aggregate_over):
        """Infinite power is the input's, not an overflow, so the overflow checks leave it."""
        out = aggregate_to_db(np.array([[2.0, np.inf]]), np.ones((1, 2)), how=how,
                              aggregate_over=aggregate_over, nan_policy="propagate")
        assert np.isposinf(out[0, 1] if aggregate_over is None else out[0])

    @pytest.mark.parametrize("model,power,baseline,match", [
        pytest.param("mean_of_ratios", np.array([1e300, 1e300]), np.array([1e-8, 1e-8]),
                     "overflows", id="test_a_mean_of_finite_ratios_that_overflows_raises"),
        pytest.param("ratio_of_means", np.array([1.0, 1.0]), np.array([1e308, 1e308]),
                     "summed baseline", id="test_a_summed_baseline_that_overflows_raises"),
        pytest.param("ratio_of_means", np.array([1e308, 1e308]), np.array([1.0, 1.0]),
                     "summed power",
                     id="test_a_summed_power_that_overflows_is_named_and_the_baseline_is_not_blamed"),
    ])
    def test_an_overflow_is_refused_under_its_named_cause(self, model, power, baseline, match):
        with pytest.raises(ValueError, match=match):
            aggregate_to_db(power, baseline, how=model, aggregate_over=0)
        with pytest.raises(ValueError, match=match):
            relative_power(power, baseline, model=model, axis=0)

    @pytest.mark.parametrize("model,axis", [
        ("mean_of_ratios", None), ("mean_of_ratios", 1), ("ratio_of_means", 1), ("log_ratio", None),
    ])
    def test_relative_power_refuses_the_same_overflow(self, model, axis):
        with pytest.raises(ValueError, match="overflows"):
            relative_power(np.array([[2.0, 4.0]]), np.full((1, 2), 5e-324), model=model, axis=axis)

    def test_nan_policy_propagate_vs_omit(self):
        power = np.array([[2.0, np.nan]])
        baseline = np.ones((1, 2))
        assert np.isnan(aggregate_to_db(power, baseline, how="mean_of_ratios",
                                        aggregate_over=1)[0])
        omitted = aggregate_to_db(power, baseline, how="mean_of_ratios",
                                  aggregate_over=1, nan_policy="omit")
        np.testing.assert_allclose(omitted, to_db(2.0))

    def test_ratio_of_means_nan_policy_omit_joint_masking(self):
        """Under ratio_of_means with nan_policy='omit', missing samples in power must not
        cause denominator to sum across samples excluded from numerator."""
        p = np.array([10.0, np.nan])
        b = np.array([10.0, 10.0])
        # Only index 0 is valid for both (10.0 / 10.0 = 1.0 -> 0.0 dB)
        omitted = aggregate_to_db(p, b, how="ratio_of_means", aggregate_over=0, nan_policy="omit")
        np.testing.assert_allclose(omitted, 0.0)

        # 2D array test with broadcasting
        p2 = np.array([[10.0, np.nan], [20.0, 30.0]])
        b2 = np.array([[10.0, 10.0]])
        # For column 1, row 0 is NaN in p2, so only row 1 is valid (30.0 / 10.0 = 3.0)
        omitted2 = aggregate_to_db(p2, b2, how="ratio_of_means", aggregate_over=0, nan_policy="omit")
        # col 0: (10 + 20) / (10 + 10) = 30 / 20 = 1.5 -> to_db(1.5)
        # col 1: (30) / (10) = 3.0 -> to_db(3.0)
        np.testing.assert_allclose(omitted2, [to_db(1.5), to_db(3.0)])


    def test_no_aggregation_is_elementwise_and_logs_once(self):
        power = np.array([[2.0, 4.0]])
        baseline = np.ones((1, 2))
        np.testing.assert_allclose(
            aggregate_to_db(power, baseline, how="mean_of_ratios"), to_db(power / baseline))

    @pytest.mark.parametrize("baseline", [np.array([[2.0, 4.0]]), np.array([[2.0], [4.0]]), 2.0])
    def test_broadcasts_baseline_against_power(self, baseline):
        power = np.array([[2.0, 4.0], [8.0, 16.0]])
        np.testing.assert_allclose(
            aggregate_to_db(power, baseline, how="mean_of_ratios"), to_db(power / baseline),
            rtol=1e-12)

    def test_a_baseline_of_fewer_dimensions_is_refused_when_the_counts_are_equal(self):
        """(n_freqs,) against (n_freqs, n_times) with n_freqs == n_times would divide time."""
        power = np.arange(1.0, 10.0).reshape(3, 3)
        per_freq = np.array([1.0, 2.0, 4.0])
        with pytest.raises(ValueError, match=r"baseline\[:, None\]"):
            aggregate_to_db(power, per_freq, how="mean_of_ratios")
        np.testing.assert_allclose(
            aggregate_to_db(power, per_freq[:, None], how="mean_of_ratios"),
            to_db(power / per_freq[:, None]), rtol=1e-12)

    def test_aggregations_constant_is_the_documented_pair(self):
        assert DB_AGGREGATIONS == ("mean_of_ratios", "ratio_of_means")

    def test_importable_from_top_level(self):
        import jnwb
        assert jnwb.aggregate_to_db is aggregate_to_db
        assert jnwb.DB_AGGREGATIONS is DB_AGGREGATIONS


class TestSpectralSamplingRateResolution:
    """Verify that spectral routines accept both canonical `fs` and backwards-compatible `sampling_rate`."""

    def test_fs_and_sampling_rate_equivalence(self):
        fs = 1000.0
        t = np.arange(0, 1.0, 1.0 / fs)
        sig1 = np.sin(2 * np.pi * 10 * t)
        sig2 = np.sin(2 * np.pi * 10 * t + 0.5)

        # 1. harmonic_analysis
        res_fs = harmonic_analysis(sig1, fs=fs)
        res_sr = harmonic_analysis(sig1, sampling_rate=fs)
        assert res_fs["fundamental_freq"] == pytest.approx(res_sr["fundamental_freq"])

        # 2. cross_area_coherence
        res_coh_fs = cross_area_coherence(sig1, sig2, fs=fs, freq_bands="canonical")
        res_coh_sr = cross_area_coherence(sig1, sig2, sampling_rate=fs, freq_bands="canonical")
        np.testing.assert_allclose(res_coh_fs["frequencies"], res_coh_sr["frequencies"])
        np.testing.assert_allclose(res_coh_fs["coherence_spectrum"], res_coh_sr["coherence_spectrum"])

        # 3. spectral_tilt
        res_tilt_fs = spectral_tilt(sig1, fs=fs)
        res_tilt_sr = spectral_tilt(sig1, sampling_rate=fs)
        assert res_tilt_fs["slope"] == pytest.approx(res_tilt_sr["slope"])
        assert res_tilt_fs["fit_quality"] == pytest.approx(res_tilt_sr["fit_quality"])

        # 4. band_power
        bp_fs = band_power(sig1, fs=fs, freq_range=(8.0, 14.0), normalize=False)
        bp_sr = band_power(sig1, sampling_rate=fs, freq_range=(8.0, 14.0), normalize=False)
        assert bp_fs == pytest.approx(bp_sr)

        # 5. imaginary_coherency
        res_icoh_fs = imaginary_coherency(sig1, sig2, fs=fs)
        res_icoh_sr = imaginary_coherency(sig1, sig2, sampling_rate=fs)
        assert res_icoh_fs["icoh_mean"] == pytest.approx(res_icoh_sr["icoh_mean"])
        assert res_icoh_fs["coh_mag_mean"] == pytest.approx(res_icoh_sr["coh_mag_mean"])

    def test_conflicting_fs_and_sampling_rate_raises(self):
        sig = np.ones(100)
        with pytest.raises(ValueError, match="Conflicting"):
            harmonic_analysis(sig, fs=1000.0, sampling_rate=2000.0)

        with pytest.raises(ValueError, match="Conflicting"):
            cross_area_coherence(sig, sig, fs=1000.0, sampling_rate=2000.0, freq_bands="canonical")

        with pytest.raises(ValueError, match="Conflicting"):
            spectral_tilt(sig, fs=1000.0, sampling_rate=2000.0)

        with pytest.raises(ValueError, match="Conflicting"):
            band_power(sig, fs=1000.0, sampling_rate=2000.0)

        with pytest.raises(ValueError, match="Conflicting"):
            imaginary_coherency(sig, sig, fs=1000.0, sampling_rate=2000.0)

    def test_missing_both_fs_and_sampling_rate_raises(self):
        sig = np.ones(100)
        with pytest.raises(ValueError, match="requires sampling rate `fs`"):
            harmonic_analysis(sig)

        with pytest.raises(ValueError, match="requires sampling rate `fs`"):
            cross_area_coherence(sig, sig, freq_bands="canonical")

        with pytest.raises(ValueError, match="requires sampling rate `fs`"):
            spectral_tilt(sig)

        with pytest.raises(ValueError, match="requires sampling rate `fs`"):
            band_power(sig)

        with pytest.raises(ValueError, match="requires sampling rate `fs`"):
            imaginary_coherency(sig, sig)


class TestComputeMultitaperPsd:
    def test_parseval_power_recovery_white_noise(self):
        rng = np.random.default_rng(100)
        fs = 1000.0
        n_samples = 2000
        x = rng.standard_normal(n_samples)
        freqs, psd = compute_multitaper_psd(x, fs=fs, nw=3.0, k_tapers=5)
        df = freqs[1] - freqs[0]
        integrated_pwr = np.sum(psd) * df
        empirical_var = np.var(x, ddof=0)
        assert integrated_pwr == pytest.approx(empirical_var, rel=0.08)

    def test_sinusoid_frequency_recovery(self):
        fs = 1000.0
        t = np.arange(0, 2.0, 1.0 / fs)
        f0 = 35.0
        x = np.sin(2 * np.pi * f0 * t)
        freqs, psd = compute_multitaper_psd(x, fs=fs, nw=2.5)
        peak_freq = freqs[np.argmax(psd)]
        assert abs(peak_freq - f0) < 1.0

    def test_multidimensional_axes(self):
        rng = np.random.default_rng(101)
        data = rng.standard_normal((3, 500))
        freqs1, psd1 = compute_multitaper_psd(data, fs=500.0, axis=-1)
        freqs0, psd0 = compute_multitaper_psd(data.T, fs=500.0, axis=0)
        np.testing.assert_allclose(freqs1, freqs0)
        np.testing.assert_allclose(psd1, psd0.T)

    def test_zero_signal_returns_zeros(self):
        zeros = np.zeros(200)
        freqs, psd = compute_multitaper_psd(zeros, fs=100.0)
        np.testing.assert_allclose(psd, 0.0)

    def test_invalid_parameters_raise(self):
        x = np.ones(100)
        with pytest.raises(ValueError, match="strictly positive"):
            compute_multitaper_psd(x, fs=0.0)
        with pytest.raises(ValueError, match="strictly positive"):
            compute_multitaper_psd(x, fs=1000.0, nw=-1.0)
        with pytest.raises(ValueError, match="between 1 and signal length"):
            compute_multitaper_psd(x, fs=1000.0, k_tapers=0)
        with pytest.raises(ValueError, match="between 1 and signal length"):
            compute_multitaper_psd(x, fs=1000.0, k_tapers=200)

    def test_nan_raises(self):
        x = np.ones(100)
        x[10] = np.nan
        with pytest.raises(ValueError, match="NaN"):
            compute_multitaper_psd(x, fs=1000.0)

    def test_inf_raises(self):
        x = np.ones(100)
        x[10] = np.inf
        with pytest.raises(ValueError, match="finite"):
            compute_multitaper_psd(x, fs=1000.0)

    def test_a_non_finite_fs_is_refused(self):
        # NaN passed `fs <= 0` and returned a non-finite PSD; inf raised ZeroDivisionError.
        x = np.random.default_rng(0).normal(size=200)
        for bad in (np.nan, np.inf, -np.inf):
            with pytest.raises(ValueError, match="compute_multitaper_psd: fs"):
                compute_multitaper_psd(x, fs=bad)


class TestVoltageCurvatureAndCSD:
    def test_known_quadratic_potential_curvature(self):
        # Full quadratic potential: V(z) = a * z^2 + b * z + c (in Volts)
        # Analytical 1st derivative: dV/dz = 2*a*z + b (in V/m)
        # Analytical 2nd derivative: d^2V/dz^2 = 2*a (in V/m^2, constant across all z)
        # Physical CSD: CSD(z) = -sigma * d^2V/dz^2 = -2 * a * sigma (in A/m^3)
        a = 3.5    # V / m^2
        b = -1.2   # V / m
        c = 0.05   # V
        pitch_um = 50.0  # 50 micrometers inter-contact spacing
        pitch_m = pitch_um * 1e-6  # 5e-5 m
        n_contacts = 12
        z_m = np.arange(n_contacts) * pitch_m  # depth in meters
        v_profile = a * (z_m ** 2) + b * z_m + c  # potential in Volts
        # Broadcast across 100 time samples
        lfp = np.tile(v_profile[:, None], (1, 100))

        # Discrete second spatial derivative: curvature in V/m^2
        curvature = voltage_curvature_1d(lfp, pitch_um=pitch_um, axis=0)
        assert curvature.shape == (n_contacts - 2, 100)
        # For any quadratic polynomial, the second central difference is exact:
        # (V(z+h) - 2*V(z) + V(z-h)) / h^2 = 2*a
        np.testing.assert_allclose(curvature, 2.0 * a, rtol=1e-6)

        # Physical CSD with physiological conductivity sigma = 0.3 S/m
        sigma = 0.3  # S/m = A / (V * m)
        csd = current_source_density_1d(lfp, pitch_um=pitch_um, conductivity_s_per_m=sigma, axis=0)
        assert csd.shape == (n_contacts - 2, 100)
        expected_csd = -sigma * (2.0 * a)  # A/m^3
        np.testing.assert_allclose(csd, expected_csd, rtol=1e-6)

    def test_pitch_squared_scaling(self):
        lfp = np.tile(np.array([1.0, 3.0, 2.0, 4.0, 1.0])[:, None], (1, 10))
        curv_50 = voltage_curvature_1d(lfp, pitch_um=50.0)
        curv_100 = voltage_curvature_1d(lfp, pitch_um=100.0)
        # Doubling pitch must reduce curvature by factor of 4 (1/delta_z^2)
        np.testing.assert_allclose(curv_50, curv_100 * 4.0)

    def test_csd_requires_positive_conductivity(self):
        lfp = np.ones((5, 10))
        with pytest.raises(ValueError, match="strictly positive"):
            current_source_density_1d(lfp, pitch_um=50.0, conductivity_s_per_m=0.0)
        with pytest.raises(ValueError, match="strictly positive"):
            current_source_density_1d(lfp, pitch_um=50.0, conductivity_s_per_m=-0.3)

    def test_a_nan_or_infinite_pitch_or_conductivity_is_refused(self):
        # NaN passes `<= 0`, so both functions returned an all-NaN array with no error.
        lfp = np.ones((5, 10))
        for bad in (np.nan, np.inf, -np.inf):
            with pytest.raises(ValueError, match="voltage_curvature_1d: pitch_um"):
                voltage_curvature_1d(lfp, pitch_um=bad)
            with pytest.raises(ValueError, match="current_source_density_1d: conductivity_s_per_m"):
                current_source_density_1d(lfp, pitch_um=50.0, conductivity_s_per_m=bad)

    def test_too_few_channels_raises(self):
        lfp = np.ones((2, 10))
        with pytest.raises(ValueError, match="at least 3 channels"):
            voltage_curvature_1d(lfp, pitch_um=50.0)




class TestCrossAreaCoherenceSurrogateContract:
    """JNWB-003/004/005/006: the surrogate null must be seedable, single-estimator,
    of a caller-chosen size, and honestly described."""

    @staticmethod
    def _signals(n=2048, seed=7):
        rng = np.random.default_rng(seed)
        base = rng.normal(size=n)
        return base + 0.3 * rng.normal(size=n), base + 0.3 * rng.normal(size=n)

    @staticmethod
    def _uncoupled_signals(n=2048, seed=11):
        """Independent traces, so the surrogate null is not saturated.

        The coupled `_signals` pair drives every band to the p-value floor 1/(n+1)
        under the repaired estimator, which makes two different nulls indistinguishable
        for the wrong reason. Before 0.2.4 this test discriminated only because a
        single Welch segment pinned observed AND surrogate coherence at 1.0, so the
        p-values differed by tie-counting noise alone.
        """
        rng = np.random.default_rng(seed)
        return rng.normal(size=n), rng.normal(size=n)

    def test_rng_is_accepted_and_changes_the_null(self):
        """JNWB-003: the null used to be unseedable, so every caller got one null."""
        x, y = self._uncoupled_signals()
        a = cross_area_coherence(x, y, fs=1000.0, rng=np.random.default_rng(1), freq_bands="canonical")
        b = cross_area_coherence(x, y, fs=1000.0, rng=np.random.default_rng(2), freq_bands="canonical")
        assert a['band_coherence'] == b['band_coherence'], "observed value must not depend on the RNG"
        assert a['band_significance'] != b['band_significance'], (
            "two independent nulls produced identical p-values across every band"
        )

    def test_default_rng_is_reproducible_and_reports_its_seed(self):
        x, y = self._signals()
        a = cross_area_coherence(x, y, fs=1000.0, freq_bands="canonical")
        b = cross_area_coherence(x, y, fs=1000.0, freq_bands="canonical")
        assert a['band_significance'] == b['band_significance']
        assert a['surrogate_seed_entropy'] == 42, "the default seed must be recordable in a receipt"

    def test_a_generator_gives_a_recorded_child_seed_that_reproduces_the_null(self):
        """A Generator was drawn from in place and recorded None, so the result alone could
        not reproduce its p-values. It now gives up one draw, the child seed recorded."""
        x, y = self._signals()
        gen = np.random.default_rng(99)
        out = cross_area_coherence(x, y, fs=1000.0, rng=gen, freq_bands="canonical")
        child = int(np.random.default_rng(99).integers(0, 2**63 - 1))
        assert out['surrogate_seed_entropy'] == child
        assert gen.bit_generator.state == _advanced_once(99)
        again = cross_area_coherence(x, y, fs=1000.0, rng=child, freq_bands="canonical")
        assert again['band_significance'] == out['band_significance']
        assert again['surrogate_seed_entropy'] == child

    def test_n_surrogates_sets_the_p_value_floor(self):
        """JNWB-005: the floor used to depend on input length, undisclosed."""
        x, y = self._signals()
        out = cross_area_coherence(x, y, fs=1000.0, n_surrogates=10, freq_bands="canonical")
        assert out['n_surrogates_used'] == 10
        assert out['p_value_floor'] == pytest.approx(1 / 11)
        assert min(out['band_significance'].values()) >= out['p_value_floor'] - 1e-12

    def test_default_floor_permits_rejection_at_alpha_05(self):
        """The old long-signal branch gave a floor of 1/11 = 0.0909, above alpha."""
        x, y = self._signals()
        out = cross_area_coherence(x, y, fs=1000.0, freq_bands="canonical")
        assert out['n_surrogates_used'] == 50
        assert out['p_value_floor'] == pytest.approx(1 / 51)
        assert out['p_value_floor'] < 0.05

    def test_surrogate_count_no_longer_depends_on_signal_length(self):
        """JNWB-005: len > 50000 used to silently drop 50 surrogates to 10."""
        short_x, short_y = self._signals(n=2048)
        long_x, long_y = self._signals(n=60000)
        short = cross_area_coherence(short_x, short_y, fs=1000.0, freq_bands="canonical")
        long = cross_area_coherence(long_x, long_y, fs=1000.0, freq_bands="canonical")
        assert short['n_surrogates_used'] == long['n_surrogates_used'] == 50
        assert short['p_value_floor'] == long['p_value_floor'], (
            "the smallest attainable p-value must not be a function of input length"
        )

    def test_invalid_n_surrogates_rejected(self):
        x, y = self._signals()
        with pytest.raises(ValueError, match="n_surrogates"):
            cross_area_coherence(x, y, fs=1000.0, n_surrogates=0, freq_bands="canonical")

    def test_device_used_is_reported_and_cpu_request_is_honoured(self):
        """JNWB-004: nothing in the result used to say which estimator produced it."""
        x, y = self._signals()
        out = cross_area_coherence(x, y, fs=1000.0, device='cpu', freq_bands="canonical")
        assert out['device_used'] == 'cpu'

    def test_cuda_failure_falls_back_wholesale_and_warns(self, monkeypatch):
        """A GPU failure must not yield a null that mixes two estimators."""
        import jnwb._backend as backend

        # patched where cross_area_coherence looks the name up
        spectral_module = inspect.getmodule(cross_area_coherence)

        def always_fails(*args, **kwargs):
            raise RuntimeError("simulated GPU out-of-memory")

        # Claim a GPU so the cuda branch is entered on machines without one, then fail
        # inside it -- the mid-computation failure this fallback exists for.
        monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: True)
        monkeypatch.setattr(spectral_module, "_welch_csd_gpu", always_fails)
        x, y = self._signals()
        with pytest.warns(RuntimeWarning, match="recomputing"):
            out = cross_area_coherence(x, y, fs=1000.0, device='cuda', freq_bands="canonical")
        assert out['device_used'] == 'cpu', "the result must name the estimator that produced it"
        cpu = cross_area_coherence(x, y, fs=1000.0, device='cpu', freq_bands="canonical")
        assert out['band_coherence'] == cpu['band_coherence']
        assert out['band_significance'] == cpu['band_significance'], (
            "after a wholesale fallback the null must be identical to a pure CPU run"
        )

    def test_docstring_names_the_surrogate_it_actually_implements(self):
        """JNWB-006: it called a circular shift 'phase-randomized'."""
        doc = " ".join(cross_area_coherence.__doc__.lower().split())
        assert "circularly shifting" in doc or "circular shift" in doc
        assert "different null hypothesis" in doc, (
            "the docstring must say the old 'phase randomization' wording named a "
            "different null, since callers may have relied on it"
        )

    def test_band_dependence_is_documented_not_hidden(self):
        """Sharing surrogates across bands is correct, but must be stated."""
        doc = " ".join(cross_area_coherence.__doc__.lower().split())
        assert "dependent by construction" in doc
        assert "same set of surrogate signals" in doc

    def test_surrogate_spectra_are_computed_once_not_once_per_band(self, monkeypatch):
        """The old loop recomputed every surrogate spectrum inside each band.

        Identical shifts were drawn per band, so those recomputations produced
        identical spectra -- n_surrogates x n_bands estimator calls to obtain
        n_surrogates distinct results.
        """
        import jnwb.spectral as spectral_module

        calls = {"n": 0}
        real = spectral_module.signal.coherence

        def counting(*args, **kwargs):
            calls["n"] += 1
            return real(*args, **kwargs)

        monkeypatch.setattr(spectral_module.signal, "coherence", counting)
        x, y = self._signals()
        n_surr = 20
        out = cross_area_coherence(x, y, fs=1000.0, n_surrogates=n_surr, freq_bands="canonical")
        n_bands = len(out['band_coherence'])
        assert n_bands >= 2, "need several bands for this to mean anything"
        assert calls["n"] == n_surr + 1, (
            f"expected 1 observed + {n_surr} surrogate estimator calls, got {calls['n']}; "
            f"the per-band recomputation would be {1 + n_surr * n_bands}"
        )


class TestCrossAreaCoherenceBandsAreExplicit:
    """The band taxonomy decides every band p-value, so the caller names it (0.1.4)."""

    @staticmethod
    def _pair():
        gen = np.random.default_rng(5)
        base = gen.normal(size=2048)
        return base + 0.3 * gen.normal(size=2048), base + 0.3 * gen.normal(size=2048)

    def test_missing_bands_raises(self):
        x, y = self._pair()
        with pytest.raises(ValueError, match="needs freq_bands"):
            cross_area_coherence(x, y, fs=1000.0)

    def test_unknown_band_string_raises(self):
        x, y = self._pair()
        with pytest.raises(ValueError, match="'canonical'"):
            cross_area_coherence(x, y, fs=1000.0, freq_bands="standard")

    def test_canonical_equals_the_explicit_dict(self):
        from jnwb.spectral import CANONICAL_BANDS

        x, y = self._pair()
        a = cross_area_coherence(x, y, fs=1000.0, freq_bands="canonical", n_surrogates=8)
        b = cross_area_coherence(x, y, fs=1000.0, freq_bands=dict(CANONICAL_BANDS), n_surrogates=8)
        assert a["band_coherence"] == b["band_coherence"]
        assert a["band_significance"] == b["band_significance"]

    def test_custom_bands_are_used_as_given(self):
        x, y = self._pair()
        out = cross_area_coherence(x, y, fs=1000.0, freq_bands={"slow": (2.0, 6.0)}, n_surrogates=8)
        assert set(out["band_coherence"]) == {"slow"}


class TestAperiodicFit:
    def test_fixed_mode_analytic_recovery(self):
        """Verify exact parameter recovery on noise-free analytic fixed spectrum."""
        freqs = np.linspace(2.0, 100.0, 99)
        b_true = 2.5
        chi_true = 1.75
        psd = 10 ** (b_true - chi_true * np.log10(freqs))

        res = aperiodic_fit(freqs, psd, freq_range=(2.0, 100.0), mode="fixed")
        assert isinstance(res, AperiodicFitResult)
        assert res.accepted is True
        assert res.mode == "fixed"
        assert res.knee is None
        assert res.offset == pytest.approx(b_true, abs=1e-5)
        assert res.exponent == pytest.approx(chi_true, abs=1e-5)
        assert res.r_squared == pytest.approx(1.0, abs=1e-5)
        assert res.freq_range == (2.0, 100.0)

    def test_knee_mode_analytic_recovery(self):
        """Verify exact parameter recovery on noise-free analytic knee spectrum."""
        freqs = np.linspace(1.0, 150.0, 300)
        b_true = 3.0
        chi_true = 2.0
        k_true = 25.0
        psd = 10 ** (b_true - np.log10(k_true + freqs ** chi_true))

        res = aperiodic_fit(freqs, psd, freq_range=(1.0, 150.0), mode="knee")
        assert isinstance(res, AperiodicFitResult)
        assert res.accepted is True
        assert res.mode == "knee"
        assert res.offset == pytest.approx(b_true, rel=1e-3)
        assert res.exponent == pytest.approx(chi_true, rel=1e-3)
        assert res.knee == pytest.approx(k_true, rel=1e-2)
        assert res.r_squared == pytest.approx(1.0, abs=1e-3)

    def test_amplitude_scaling_changes_offset_not_exponent(self):
        """Scaling PSD by factor S increases offset by log10(S) while leaving exponent unchanged."""
        freqs = np.linspace(5.0, 80.0, 76)
        b_true = 1.2
        chi_true = 1.4
        psd = 10 ** (b_true - chi_true * np.log10(freqs))

        scale_factor = 100.0
        res_orig = aperiodic_fit(freqs, psd, freq_range=(5.0, 80.0), mode="fixed")
        res_scaled = aperiodic_fit(freqs, psd * scale_factor, freq_range=(5.0, 80.0), mode="fixed")

        assert res_scaled.exponent == pytest.approx(res_orig.exponent, abs=1e-6)
        assert res_scaled.offset == pytest.approx(res_orig.offset + np.log10(scale_factor), abs=1e-6)
        assert res_scaled.r_squared == pytest.approx(res_orig.r_squared, abs=1e-6)

    def test_mathematical_agreement_with_spectral_tilt_fitting_stage(self):
        """Verify identical regression values between aperiodic_fit (fixed) and spectral_tilt fitting math on the same PSD."""
        freqs = np.linspace(2.0, 80.0, 79)
        psd = 10 ** (2.0 - 1.5 * np.log10(freqs))

        # Directly run linear regression as implemented in spectral_tilt
        log_freqs = np.log10(freqs)
        log_power = np.log10(psd)
        tilt_coeffs = np.polyfit(log_freqs, log_power, 1)
        tilt_exponent = float(tilt_coeffs[0])
        tilt_offset_log = float(tilt_coeffs[1])

        res = aperiodic_fit(freqs, psd, freq_range=(2.0, 80.0), mode="fixed")

        # In aperiodic_fit: exponent = -slope, offset = intercept
        assert res.exponent == pytest.approx(-tilt_exponent, abs=1e-7)
        assert res.offset == pytest.approx(tilt_offset_log, abs=1e-7)

    def test_multidimensional_batch_support(self):
        """Multi-channel PSD arrays (n_channels, n_freqs) return structured list of AperiodicFitResult."""
        freqs = np.linspace(2.0, 60.0, 59)
        b_vals = [1.0, 2.0, 3.0]
        chi_vals = [1.2, 1.5, 1.8]
        psd_multi = np.array([
            10 ** (b - chi * np.log10(freqs))
            for b, chi in zip(b_vals, chi_vals)
        ])  # shape: (3, 59)

        results = aperiodic_fit(freqs, psd_multi, freq_range=(2.0, 60.0), mode="fixed")
        assert len(results) == 3
        for i, res in enumerate(results):
            assert isinstance(res, AperiodicFitResult)
            assert res.offset == pytest.approx(b_vals[i], abs=1e-5)
            assert res.exponent == pytest.approx(chi_vals[i], abs=1e-5)

    def test_dict_and_mapping_interface(self):
        """Verify mapping access and serialization methods on AperiodicFitResult."""
        freqs = np.linspace(2.0, 50.0, 49)
        psd = 10 ** (1.5 - 1.2 * np.log10(freqs))
        res = aperiodic_fit(freqs, psd, freq_range=(2.0, 50.0), mode="fixed")

        assert res["offset"] == res.offset
        assert res["exponent"] == res.exponent
        assert res.get("mode") == "fixed"
        assert res.get("unknown_key", "default_val") == "default_val"

        d = res.to_dict()
        assert isinstance(d, dict)
        assert d["offset"] == res.offset
        assert d["exponent"] == res.exponent
        assert d["accepted"] is True

    def test_determinism_repeated_calls(self):
        """Repeated evaluation yields identical numerical results."""
        freqs = np.linspace(2.0, 80.0, 80)
        psd = 10 ** (2.0 - 1.5 * np.log10(freqs))
        r1 = aperiodic_fit(freqs, psd, freq_range=(2.0, 80.0), mode="fixed")
        r2 = aperiodic_fit(freqs, psd, freq_range=(2.0, 80.0), mode="fixed")
        assert r1.offset == r2.offset
        assert r1.exponent == r2.exponent
        assert r1.r_squared == r2.r_squared

    def test_invalid_mode_raises(self):
        freqs = np.linspace(2.0, 50.0, 49)
        psd = np.ones_like(freqs)
        with pytest.raises(ValueError, match="Invalid mode 'unsupported'"):
            aperiodic_fit(freqs, psd, freq_range=(2.0, 50.0), mode="unsupported")

    def test_nonmonotonic_or_invalid_freqs_raise(self):
        freqs_non_monotonic = np.array([1.0, 5.0, 3.0, 10.0])
        psd = np.ones(4)
        with pytest.raises(ValueError, match="strictly increasing"):
            aperiodic_fit(freqs_non_monotonic, psd, freq_range=(1.0, 10.0))

        freqs_negative = np.array([-1.0, 2.0, 5.0, 10.0])
        with pytest.raises(ValueError, match="strictly positive"):
            aperiodic_fit(freqs_negative, psd, freq_range=(1.0, 10.0))

        freqs_nan = np.array([1.0, np.nan, 5.0, 10.0])
        with pytest.raises(ValueError, match="NaN or infinite"):
            aperiodic_fit(freqs_nan, psd, freq_range=(1.0, 10.0))

    def test_invalid_psd_raises(self):
        freqs = np.linspace(2.0, 50.0, 49)
        psd_zero = np.ones_like(freqs)
        psd_zero[10] = 0.0
        with pytest.raises(ValueError, match="non-positive"):
            aperiodic_fit(freqs, psd_zero, freq_range=(2.0, 50.0))

        psd_negative = np.ones_like(freqs)
        psd_negative[5] = -0.5
        with pytest.raises(ValueError, match="non-positive"):
            aperiodic_fit(freqs, psd_negative, freq_range=(2.0, 50.0))

        psd_nan = np.ones_like(freqs)
        psd_nan[3] = np.nan
        with pytest.raises(ValueError, match="NaN or infinite"):
            aperiodic_fit(freqs, psd_nan, freq_range=(2.0, 50.0))

        psd_mismatched = np.ones(20)
        with pytest.raises(ValueError, match="Trailing dimension"):
            aperiodic_fit(freqs, psd_mismatched, freq_range=(2.0, 50.0))

    def test_invalid_freq_range_raises(self):
        freqs = np.linspace(2.0, 50.0, 49)
        psd = np.ones_like(freqs)
        with pytest.raises(ValueError, match="strictly less than"):
            aperiodic_fit(freqs, psd, freq_range=(30.0, 10.0))

        with pytest.raises(ValueError, match="strictly positive"):
            aperiodic_fit(freqs, psd, freq_range=(-5.0, 20.0))

    def test_insufficient_points_raises(self):
        """Fewer than 4 bins inside freq_range raises ValueError."""
        freqs = np.array([1.0, 10.0, 20.0, 30.0, 40.0, 50.0])
        psd = np.ones_like(freqs)
        # Bins inside (15.0, 35.0) are [20.0, 30.0], i.e., 2 bins < 4
        with pytest.raises(ValueError, match="Insufficient frequency bins"):
            aperiodic_fit(freqs, psd, freq_range=(15.0, 35.0))

    def test_fixed_mode_rejection_returns_unavailable_parameters_never_zeros(self, monkeypatch):
        """When the linear fit fails, accepted=False and parameters are None, never plausible numerical zeros."""
        freqs = np.linspace(2.0, 50.0, 49)
        psd = 10 ** (1.5 - 1.2 * np.log10(freqs))

        def _mock_polyfit_fail(*args, **kwargs):
            raise RuntimeError("Linear regression divergence")

        monkeypatch.setattr(np, "polyfit", _mock_polyfit_fail)
        res = aperiodic_fit(freqs, psd, freq_range=(2.0, 50.0), mode="fixed")
        assert isinstance(res, AperiodicFitResult)
        assert res.accepted is False
        assert res.offset is None
        assert res.exponent is None
        assert res.knee is None
        assert res.r_squared is None
        assert res.mode == "fixed"
        assert res.freq_range == (2.0, 50.0)

    def test_knee_mode_rejection_returns_unavailable_parameters_never_zeros(self, monkeypatch):
        """Same contract when `curve_fit` fails to converge.

        This used to be the second half of the fixed-mode test, which left its failing
        `np.polyfit` patch installed. The knee branch calls `np.polyfit` before
        `optimize.curve_fit` inside one `try`, so it raised on the leaked patch and the
        `curve_fit` mock below was never reached -- replacing that mock with one that
        succeeded did not change the result. Patching only `curve_fit` here restores the
        failure mode the test is named for, and the call count keeps it honest: if the
        mock ever stops being reached again, this fails instead of passing silently.
        """
        from scipy import optimize

        freqs = np.linspace(2.0, 50.0, 49)
        psd = 10 ** (1.5 - 1.2 * np.log10(freqs))
        calls = {"n": 0}

        def _mock_curve_fit_fail(*args, **kwargs):
            calls["n"] += 1
            raise RuntimeError("Optimal parameters not found: maxfev reached")

        monkeypatch.setattr(optimize, "curve_fit", _mock_curve_fit_fail)
        res = aperiodic_fit(freqs, psd, freq_range=(2.0, 50.0), mode="knee")
        assert calls["n"] == 1, "curve_fit was never reached, so nothing here was tested"
        assert isinstance(res, AperiodicFitResult)
        assert res.accepted is False
        assert res.offset is None
        assert res.exponent is None
        assert res.knee is None
        assert res.r_squared is None
        assert res.mode == "knee"
        assert res.freq_range == (2.0, 50.0)


class TestAperiodicFitRSquaredOnFlatSpectrum:
    """A flat log power has no variance for the fit to explain, so r_squared is NaN. Round-off
    in the total sum of squares was reported as a fit quality (0.8 in fixed mode, -1e9 in knee)."""

    @staticmethod
    def _log_power_ss_and_tol(psd):
        log_power = np.log10(psd)
        ss_tot = float(np.sum((log_power - log_power.mean()) ** 2))
        tol = log_power.size * np.finfo(float).eps * max(1.0, float(np.max(np.abs(log_power)))) ** 2
        return ss_tot, tol

    @pytest.mark.parametrize("mode", ["fixed", "knee"])
    def test_round_off_flat_spectrum_has_nan_r_squared(self, mode):
        freqs = np.arange(1.0, 51.0)
        psd = np.random.default_rng(0).uniform(1.0, 1.0 + 1e-15, size=freqs.size)
        ss_tot, tol = self._log_power_ss_and_tol(psd)
        assert 0.0 < ss_tot <= tol, "fixture must be flat to round-off, not exactly flat"
        res = aperiodic_fit(freqs, psd, freq_range=(1.0, 50.0), mode=mode)
        assert res.accepted
        assert np.isnan(res.r_squared)

    @pytest.mark.parametrize("mode", ["fixed", "knee"])
    def test_exactly_flat_spectrum_has_nan_r_squared(self, mode):
        freqs = np.arange(1.0, 51.0)
        psd = np.full(freqs.size, 0.37)
        ss_tot, tol = self._log_power_ss_and_tol(psd)
        assert ss_tot == 0.0, "fixture must be exactly flat"
        res = aperiodic_fit(freqs, psd, freq_range=(1.0, 50.0), mode=mode)
        assert res.accepted
        assert np.isnan(res.r_squared)

    @pytest.mark.parametrize("mode, expected", [("fixed", 0.9976468465367427),
                                                ("knee", 0.9976468465367426)])
    def test_one_over_f_with_noise_keeps_its_r_squared(self, mode, expected):
        """Pinned on the unmodified code: a fit with variance to explain keeps its value."""
        rng = np.random.default_rng(3)
        freqs = np.arange(1.0, 101.0)
        psd = 10.0 ** (0.5 - 1.2 * np.log10(freqs)) * (1.0 + 0.05 * rng.normal(size=freqs.size))
        ss_tot, tol = self._log_power_ss_and_tol(psd)
        assert ss_tot > tol, "fixture must have variance to explain"
        res = aperiodic_fit(freqs, psd, freq_range=(1.0, 100.0), mode=mode)
        np.testing.assert_allclose(res.r_squared, expected, rtol=1e-12)


class TestRelativePower:
    def test_numerical_distinction_under_unequal_baselines(self):
        """Under unequal baselines, mean of ratios, ratio of means, and mean dB strictly diverge."""
        power = np.array([2.0, 8.0])
        baseline = np.array([1.0, 2.0])

        # 1. Linear mean of ratios: (2/1 + 8/2) / 2 = (2 + 4) / 2 = 3.0
        r_mean_of_ratios = relative_power(power, baseline, model="mean_of_ratios", axis=0)
        assert r_mean_of_ratios == pytest.approx(3.0)

        # 2. Linear ratio of means: (2 + 8) / (1 + 2) = 10 / 3 = 3.3333333333333335
        r_ratio_of_means = relative_power(power, baseline, model="ratio_of_means", axis=0)
        assert r_ratio_of_means == pytest.approx(10.0 / 3.0)

        # 3. Log ratio (elementwise dB): [10*log10(2), 10*log10(4)]
        r_log_ratio = relative_power(power, baseline, model="log_ratio")
        expected_db = np.array([10.0 * np.log10(2.0), 10.0 * np.log10(4.0)])
        np.testing.assert_allclose(r_log_ratio, expected_db)

        # Mean of decibels (the Jensen inequality defect)
        mean_db = float(np.mean(r_log_ratio))

        # 10*log10(mean of ratios) = 10*log10(3.0) = 4.7712 dB
        db_from_mean_of_ratios = float(10.0 * np.log10(r_mean_of_ratios))

        # 10*log10(ratio of means) = 10*log10(3.333) = 5.2288 dB
        db_from_ratio_of_means = float(10.0 * np.log10(r_ratio_of_means))

        # Verify all four quantities are strictly distinct
        assert r_mean_of_ratios != pytest.approx(r_ratio_of_means)
        assert db_from_mean_of_ratios != pytest.approx(db_from_ratio_of_means)
        assert mean_db != pytest.approx(db_from_mean_of_ratios)
        assert mean_db != pytest.approx(db_from_ratio_of_means)

    def test_coincidence_under_equal_baselines(self):
        """Under strictly equal baselines, mean of ratios and ratio of means coincide exactly."""
        power = np.array([4.0, 10.0])
        baseline = np.array([2.0, 2.0])

        # (4/2 + 10/2) / 2 = 7 / 2 = 3.5
        r_mor = relative_power(power, baseline, model="mean_of_ratios", axis=0)
        # (4 + 10) / (2 + 2) = 14 / 4 = 3.5
        r_rom = relative_power(power, baseline, model="ratio_of_means", axis=0)

        assert r_mor == pytest.approx(3.5)
        assert r_rom == pytest.approx(3.5)
        assert r_mor == pytest.approx(r_rom)

    def test_elementwise_mean_of_ratios_when_axis_is_none(self):
        """model='mean_of_ratios' with axis=None returns elementwise linear ratios without reduction."""
        power = np.array([[2.0, 4.0], [6.0, 8.0]])
        baseline = np.array([[1.0, 2.0], [3.0, 4.0]])
        res = relative_power(power, baseline, model="mean_of_ratios", axis=None)
        expected = np.array([[2.0, 2.0], [2.0, 2.0]])
        np.testing.assert_allclose(res, expected)

    def test_ratio_of_means_reduces_all_elements_when_axis_is_none(self):
        """model='ratio_of_means' with axis=None reduces all elements."""
        power = np.array([[2.0, 4.0], [6.0, 8.0]])
        baseline = np.array([[1.0, 2.0], [3.0, 4.0]])
        res = relative_power(power, baseline, model="ratio_of_means", axis=None)
        expected = (2.0 + 4.0 + 6.0 + 8.0) / (1.0 + 2.0 + 3.0 + 4.0)  # 20 / 10 = 2.0
        assert res == pytest.approx(expected)

    def test_a_scalar_or_same_ndim_baseline_broadcasts_without_a_warning(self):
        power = np.array([[2.0, 4.0], [8.0, 16.0]])
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            res_scalar = relative_power(power, 2.0, model="mean_of_ratios", axis=None)
            res_column = relative_power(power, np.array([[2.0], [4.0]]), model="mean_of_ratios")
        np.testing.assert_allclose(res_scalar, [[1.0, 2.0], [4.0, 8.0]], rtol=1e-12)
        np.testing.assert_allclose(res_column, [[1.0, 2.0], [2.0, 4.0]], rtol=1e-12)

    @pytest.mark.parametrize("model", ["mean_of_ratios", "ratio_of_means", "log_ratio"])
    def test_a_baseline_of_fewer_dimensions_is_refused(self, model):
        """A (2,) baseline against (2, 2) power would align with the trailing axis, dividing
        each column. Broadcast with a FutureWarning from 0.2.7, it is refused from 0.2.10,
        as in aggregate_to_db and TFRAccumulator.add_trial."""
        power = np.array([[2.0, 4.0], [8.0, 16.0]])
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with pytest.raises(ValueError, match=r"baseline\[:, None\]"):
                relative_power(power, np.array([2.0, 4.0]), model=model)

    def test_preservation_of_linear_scale(self):
        """Linear ratios are never converted to decibels unless model='log_ratio'."""
        power = np.array([10.0, 100.0])
        baseline = np.array([1.0, 1.0])
        r_linear = relative_power(power, baseline, model="mean_of_ratios", axis=0)
        assert r_linear == pytest.approx(55.0)  # (10 + 100) / 2 = 55.0 != 10*log10(55)

        r_db = relative_power(power, baseline, model="log_ratio")
        expected_db = np.array([10.0, 20.0])
        np.testing.assert_allclose(r_db, expected_db)

    def test_axis_with_log_ratio_raises(self):
        """Passing axis to model='log_ratio' raises ValueError (use aggregate_to_db for aggregated dB)."""
        power = np.array([2.0, 4.0])
        baseline = np.array([1.0, 2.0])
        with pytest.raises(ValueError, match="model='log_ratio' computes elementwise decibels"):
            relative_power(power, baseline, model="log_ratio", axis=0)

    def test_invalid_model_raises(self):
        power = np.array([2.0, 4.0])
        baseline = np.array([1.0, 2.0])
        with pytest.raises(ValueError, match="model must be one of"):
            relative_power(power, baseline, model="unsupported_model")

    def test_empty_inputs_raise(self):
        with pytest.raises(ValueError, match="must not be empty"):
            relative_power(np.array([]), np.array([]))

    def test_negative_inputs_raise(self):
        with pytest.raises(ValueError, match="power contains negative values"):
            relative_power(np.array([-1.0, 2.0]), np.array([1.0, 2.0]))

        with pytest.raises(ValueError, match="baseline contains negative values"):
            relative_power(np.array([1.0, 2.0]), np.array([-1.0, 2.0]))

    def test_nonfinite_inputs_raise(self):
        with pytest.raises(ValueError, match="finite values"):
            relative_power(np.array([np.nan, 2.0]), np.array([1.0, 2.0]))

        with pytest.raises(ValueError, match="finite values"):
            relative_power(np.array([1.0, 2.0]), np.array([np.inf, 2.0]))

    def test_zero_baseline_division_raises(self):
        with pytest.raises(ValueError, match="baseline contains zero values"):
            relative_power(np.array([1.0, 2.0]), np.array([0.0, 2.0]))

    def test_mismatched_nonbroadcastable_shapes_raise(self):
        power = np.ones((3, 4))
        baseline = np.ones((2, 5))
        with pytest.raises(ValueError, match="cannot broadcast"):
            relative_power(power, baseline)

    def test_device_fallback_warning_on_cuda_unavailability(self):
        """Requesting device='cuda' when unavailable emits RuntimeWarning and computes on CPU."""
        import warnings
        power = np.array([2.0, 4.0])
        baseline = np.array([1.0, 2.0])
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            res = relative_power(power, baseline, model="mean_of_ratios", axis=0, device="cuda")
        cuda_warnings = [r for r in record if issubclass(r.category, RuntimeWarning)]
        assert len(cuda_warnings) >= 1
        assert "device='cuda' was requested" in str(cuda_warnings[0].message)
        assert res == pytest.approx(2.0)


class TestWelchCsdGpuParity:
    """Test _welch_csd_gpu numerical parity with SciPy."""

    def _gpu_available(self):
        try:
            import cupy as cp
            return cp.cuda.runtime.getDeviceCount() > 0
        except Exception:
            return False

    def test_welch_csd_gpu_parity_even_nperseg(self):
        if not self._gpu_available():
            pytest.skip("CUDA GPU not available")
        from scipy import signal
        from jnwb.spectral import _welch_csd_gpu

        rng = np.random.default_rng(42)
        x = rng.standard_normal(2048) + 15.0  # non-zero mean to verify detrend='constant'
        y = rng.standard_normal(2048) - 8.0
        fs = 1000.0
        nperseg = 256
        noverlap = 128

        f_cpu, p_cpu = signal.welch(x, fs=fs, nperseg=nperseg, noverlap=noverlap)
        _, csd_cpu = signal.csd(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap)

        f_gpu, p_gpu, _, csd_gpu = _welch_csd_gpu(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap)

        assert np.allclose(f_cpu, f_gpu)
        assert np.allclose(p_cpu, p_gpu, rtol=1e-10, atol=1e-10)
        assert np.allclose(csd_cpu, csd_gpu, rtol=1e-10, atol=1e-10)

    def test_welch_csd_gpu_parity_odd_nperseg(self):
        if not self._gpu_available():
            pytest.skip("CUDA GPU not available")
        from scipy import signal
        from jnwb.spectral import _welch_csd_gpu

        rng = np.random.default_rng(101)
        x = rng.standard_normal(2048) + 5.0
        y = rng.standard_normal(2048) + 2.0
        fs = 1000.0
        nperseg = 255  # odd nperseg
        noverlap = 128

        f_cpu, p_cpu = signal.welch(x, fs=fs, nperseg=nperseg, noverlap=noverlap)
        _, csd_cpu = signal.csd(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap)

        f_gpu, p_gpu, _, csd_gpu = _welch_csd_gpu(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap)

        assert np.allclose(f_cpu, f_gpu)
        # Verifies that positive frequencies including the last bin are doubled properly
        assert np.allclose(p_cpu, p_gpu, rtol=1e-10, atol=1e-10)
        assert np.allclose(csd_cpu, csd_gpu, rtol=1e-10, atol=1e-10)

    def test_welch_csd_gpu_short_segment_padding(self):
        if not self._gpu_available():
            pytest.skip("CUDA GPU not available")
        from jnwb.spectral import _welch_csd_gpu

        rng = np.random.default_rng(23)
        x = rng.standard_normal(50)
        f_gpu, p_gpu, py_gpu, csd_gpu = _welch_csd_gpu(x, x, fs=100.0, nperseg=64)
        assert len(f_gpu) == len(p_gpu) == 33
        assert np.all(np.isfinite(p_gpu))
        assert np.all(p_gpu >= 0)


class TestCoherenceIdentifiability:
    """0.2.4: coherence must never be reported from a non-identifiable segmentation.

    With K = 1 Welch segment, |X Y*|^2 = |X|^2 |Y|^2 exactly, so magnitude-squared
    coherence is 1.0 at every frequency for any two signals. Before this repair the
    default nperseg = min(N, 4096) put every input up to ~8192 samples in that regime,
    and independent Gaussian noise reported perfect coherence with no warning.
    """

    FS = 1000.0
    BANDS = {"beta": (15.0, 30.0)}

    @staticmethod
    def _independent(n, seed=0):
        rng = np.random.default_rng(seed)
        return rng.normal(size=n), rng.normal(size=n)

    @staticmethod
    def _shared_oscillation(n, fs=1000.0, f0=20.0, phase=0.0, seed=3, amp=1.0):
        rng = np.random.default_rng(seed)
        t = np.arange(n) / fs
        x = amp * np.sin(2 * np.pi * f0 * t) + rng.normal(size=n)
        y = amp * np.sin(2 * np.pi * f0 * t + phase) + rng.normal(size=n)
        return x, y

    # -- segment counting ------------------------------------------------------
    @pytest.mark.parametrize(
        "n_samples,nperseg,noverlap,expected",
        [(1024, 1024, 512, 1), (1024, 512, 256, 3), (1024, 256, 128, 7),
         (1024, 128, 0, 8), (100, 256, 128, 0), (8192, 1024, 512, 15)],
    )
    def test_welch_segment_count_matches_scipy(self, n_samples, nperseg, noverlap, expected):
        from scipy.signal import spectrogram

        from jnwb.spectral import welch_segment_count

        assert welch_segment_count(n_samples, nperseg, noverlap) == expected
        if expected:
            _, _, spec = spectrogram(
                np.zeros(n_samples), fs=self.FS, nperseg=nperseg,
                noverlap=noverlap, mode="complex",
            )
            assert spec.shape[-1] == expected

    # -- the defect itself -----------------------------------------------------
    @pytest.mark.parametrize("n_samples", [1024, 2048, 4096, 5000])
    def test_independent_signals_do_not_report_perfect_coherence(self, n_samples):
        """The regression. Every one of these returned 1.0 before the repair."""
        x, y = self._independent(n_samples)
        out = cross_area_coherence(
            x, y, fs=self.FS, freq_bands=self.BANDS, n_surrogates=10
        )
        spectrum = np.asarray(out["coherence_spectrum"])
        assert out["n_segments_used"] >= 2
        assert spectrum.mean() < 0.35, (
            f"independent signals report mean coherence {spectrum.mean():.3f} from "
            f"{out['n_segments_used']} segments"
        )
        assert out["band_coherence"]["beta"] < 0.5

    @pytest.mark.parametrize("n_samples", [1024, 4096])
    def test_single_segment_is_rejected_not_reported(self, n_samples):
        x, y = self._independent(n_samples)
        with pytest.raises(ValueError, match=r"not identifiable from 1 Welch segment"):
            cross_area_coherence(
                x, y, fs=self.FS, freq_bands=self.BANDS,
                nperseg=n_samples, n_surrogates=3,
            )

    def test_the_rejected_configuration_would_have_returned_exactly_one(self):
        """Proves the rejection guards a real degeneracy, not a hypothetical one."""
        from scipy import signal as sp_signal

        x, y = self._independent(2048)
        _, coherency = sp_signal.coherence(x, y, fs=self.FS, nperseg=2048, noverlap=1024)
        assert np.allclose(coherency, 1.0), "K=1 coherence should be identically 1.0"

    def test_minimum_accepted_segment_count_is_two(self):
        from jnwb.spectral import MIN_IDENTIFIABLE_SEGMENTS, welch_segment_count

        assert MIN_IDENTIFIABLE_SEGMENTS == 2
        x, y = self._independent(1536)
        out = cross_area_coherence(
            x, y, fs=self.FS, freq_bands=self.BANDS,
            nperseg=1024, noverlap=512, n_surrogates=3,
        )
        assert welch_segment_count(1536, 1024, 512) == 2
        assert out["n_segments_used"] == 2

    # -- known-answer behaviour ------------------------------------------------
    def test_identical_signals_still_report_high_coherence(self):
        rng = np.random.default_rng(5)
        x = rng.normal(size=8192)
        out = cross_area_coherence(
            x, x, fs=self.FS, freq_bands=self.BANDS, n_surrogates=10
        )
        assert out["band_coherence"]["beta"] > 0.99

    def test_shared_oscillation_separates_from_independent_noise(self):
        n = 8192
        coupled_x, coupled_y = self._shared_oscillation(n)
        indep_x, indep_y = self._independent(n, seed=9)
        bands = {"beta": (18.0, 22.0)}
        coupled = cross_area_coherence(
            coupled_x, coupled_y, fs=self.FS, freq_bands=bands, n_surrogates=20
        )
        null = cross_area_coherence(
            indep_x, indep_y, fs=self.FS, freq_bands=bands, n_surrogates=20
        )
        assert coupled["band_coherence"]["beta"] > 0.8
        assert null["band_coherence"]["beta"] < 0.3
        assert coupled["band_significance"]["beta"] < null["band_significance"]["beta"]

    @pytest.mark.parametrize("phase", [0.0, np.pi / 4, np.pi / 2, np.pi])
    def test_coherence_magnitude_is_insensitive_to_a_constant_phase_shift(self, phase):
        """Coherence is a magnitude: a fixed lag changes phase, not |C|."""
        x, y = self._shared_oscillation(8192, phase=phase)
        out = cross_area_coherence(
            x, y, fs=self.FS, freq_bands={"beta": (18.0, 22.0)}, n_surrogates=5
        )
        assert out["band_coherence"]["beta"] > 0.8

    # -- parameter surface -----------------------------------------------------
    def test_explicit_nperseg_and_noverlap_are_honoured_and_reported(self):
        x, y = self._independent(8192)
        out = cross_area_coherence(
            x, y, fs=self.FS, freq_bands=self.BANDS,
            nperseg=512, noverlap=128, n_surrogates=3,
        )
        assert out["nperseg"] == 512
        assert out["noverlap"] == 128
        assert out["n_segments_used"] == 1 + (8192 - 512) // (512 - 128)

    def test_default_segmentation_is_reported(self):
        x, y = self._independent(8192)
        out = cross_area_coherence(
            x, y, fs=self.FS, freq_bands=self.BANDS, n_surrogates=3
        )
        assert out["nperseg"] == 1024
        assert out["noverlap"] == 512
        assert out["n_segments_used"] == 15

    @pytest.mark.parametrize("noverlap", [-1, 512, 999])
    def test_invalid_noverlap_is_rejected(self, noverlap):
        x, y = self._independent(8192)
        with pytest.raises(ValueError, match=r"noverlap"):
            cross_area_coherence(
                x, y, fs=self.FS, freq_bands=self.BANDS,
                nperseg=512, noverlap=noverlap, n_surrogates=3,
            )

    def test_null_coherence_falls_as_segment_count_rises(self):
        """E[C] ~ 1/K: measured, and the trend is what makes K interpretable."""
        x, y = self._independent(16384, seed=21)
        means = []
        for nperseg in (4096, 2048, 1024, 512):
            out = cross_area_coherence(
                x, y, fs=self.FS, freq_bands=self.BANDS,
                nperseg=nperseg, n_surrogates=3,
            )
            means.append((out["n_segments_used"], np.asarray(out["coherence_spectrum"]).mean()))
        counts = [k for k, _ in means]
        values = [m for _, m in means]
        assert counts == sorted(counts), "segment count should rise as nperseg falls"
        assert values == sorted(values, reverse=True), (
            f"null coherence should fall as K rises, got {means}"
        )

    # -- surrogates share the segmentation -------------------------------------
    def test_surrogates_use_the_same_segmentation_as_the_observed_statistic(self):
        """A surrogate null built at a different K belongs to a different estimator."""
        import jnwb.spectral as spectral_module

        seen = []
        original = spectral_module.signal.coherence

        def recording_coherence(x, y, **kwargs):
            seen.append((kwargs.get("nperseg"), kwargs.get("noverlap")))
            return original(x, y, **kwargs)

        x, y = self._independent(8192)
        try:
            spectral_module.signal.coherence = recording_coherence
            cross_area_coherence(
                x, y, fs=self.FS, freq_bands=self.BANDS,
                nperseg=512, noverlap=256, n_surrogates=4,
            )
        finally:
            spectral_module.signal.coherence = original

        assert len(seen) == 5, "one observed spectrum plus one per surrogate"
        assert set(seen) == {(512, 256)}, f"surrogates used other segmentations: {set(seen)}"

    def test_surrogate_null_is_not_saturated_under_the_default(self):
        x, y = self._independent(8192, seed=31)
        out = cross_area_coherence(
            x, y, fs=self.FS, freq_bands=self.BANDS, n_surrogates=30
        )
        assert 0.0 < out["band_significance"]["beta"] < 1.0

    def test_deterministic_for_a_given_surrogate_seed(self):
        x, y = self._independent(8192)
        kwargs = dict(fs=self.FS, freq_bands=self.BANDS, n_surrogates=8)
        a = cross_area_coherence(x, y, rng=np.random.default_rng(4), **kwargs)
        b = cross_area_coherence(x, y, rng=np.random.default_rng(4), **kwargs)
        assert a["band_significance"] == b["band_significance"]
        assert a["n_segments_used"] == b["n_segments_used"]


class TestCrossSpectralRatioFamilyIdentifiability:
    """The K=1 degeneracy is a property of the ratio, so every ratio estimator has it.

    `cross_area_coherence` was found first; `imaginary_coherency` (coh_mag_mean = 1.0 at
    N <= 1024) and `wpli` (wpli = 1.0 at N <= 256) had the same defect under their own
    defaults. Plain PSD estimators are deliberately excluded: a one-segment periodogram
    is noisy but not degenerate.
    """

    FS = 1000.0

    @staticmethod
    def _independent(n, seed=0):
        rng = np.random.default_rng(seed)
        return rng.normal(size=n), rng.normal(size=n)

    @pytest.mark.parametrize("n_samples", [512, 1024, 4096])
    def test_imaginary_coherency_does_not_report_unit_magnitude(self, n_samples):
        x, y = self._independent(n_samples)
        out = jnwb.imaginary_coherency(x, y, fs=self.FS)
        assert out["coh_mag_mean"] < 0.5, (
            f"independent signals report coh_mag_mean={out['coh_mag_mean']:.3f}"
        )

    def test_wpli_band_without_bins_is_rejected_not_zero(self):
        """n=128 gives nperseg=16 (62.5 Hz bins): no bin in 10-40 Hz. This returned 0.0."""
        x, y = self._independent(128)
        with pytest.raises(ValueError, match="contains no bin"):
            jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0))

    @pytest.mark.parametrize("n_samples", [256, 1024])
    def test_wpli_does_not_report_unity_for_independent_signals(self, n_samples):
        x, y = self._independent(n_samples)
        out = jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0))
        assert out["n_segments"] >= 2
        assert float(np.nanmean(out["wpli"])) < 0.95

    def test_imaginary_coherency_rejects_a_single_segment(self):
        x, y = self._independent(1024)
        with pytest.raises(ValueError, match=r"not identifiable from 1 Welch segment"):
            jnwb.imaginary_coherency(x, y, fs=self.FS, nperseg=1024)

    def test_wpli_rejects_a_single_segment(self):
        x, y = self._independent(1024)
        with pytest.raises(ValueError, match=r"not identifiable from 1 Welch segment"):
            jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0), nperseg=1024)

    def test_rejection_names_the_function_and_the_quantity(self):
        x, y = self._independent(1024)
        with pytest.raises(ValueError) as excinfo:
            jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0), nperseg=1024)
        message = str(excinfo.value)
        assert "wpli" in message
        assert "nperseg=1024" in message

    def test_debiased_wpli_is_approximately_unbiased_under_the_null(self):
        """The debiased estimator is what makes wPLI usable near zero coupling."""
        values = []
        for seed in range(25):
            x, y = self._independent(8192, seed=seed)
            out = jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0))
            values.append(np.nanmean(out["wpli_debiased_sq"]))
        mean_null = float(np.mean(values))
        # Plain wPLI squared has a null mean near 0.02 here, so 0.01 separates the two; a
        # constant output has no spread across seeds.
        assert abs(mean_null) < 0.01, f"debiased wPLI null mean {mean_null:.4f}"
        assert np.std(values) > 0, values

    def test_plain_wpli_null_bias_falls_as_segment_count_rises(self):
        means = []
        for n_samples in (1024, 4096, 16384):
            values = [
                np.nanmean(
                    jnwb.wpli(
                        *self._independent(n_samples, seed=s),
                        fs=self.FS,
                        freq_range=(10.0, 40.0),
                    )["wpli"]
                )
                for s in range(10)
            ]
            means.append(float(np.mean(values)))
        assert means == sorted(means, reverse=True), (
            f"plain wPLI null bias should fall with more segments, got {means}"
        )

    def test_plain_psd_estimators_are_not_gated(self):
        """A one-segment periodogram is legitimate; the guard must not overreach."""
        rng = np.random.default_rng(0)
        trace = rng.normal(size=256)
        freqs, psd = jnwb.compute_multitaper_psd(trace, fs=self.FS)
        assert len(freqs) == len(psd)
        assert np.all(np.isfinite(psd))


class TestPairedTraceContract:
    """Unpaired traces must be refused, not silently truncated.

    `wpli` and `imaginary_coherency` took n = min(len(x), len(y)) and discarded the tail
    of the longer trace. The two traces then no longer describe the same interval, and
    nothing in the result said so. `cross_area_coherence` had the sibling form of this
    defect (returning zeros) and was repaired in the same release.
    """

    FS = 1000.0

    @staticmethod
    def _pair(n_x, n_y, seed=0):
        rng = np.random.default_rng(seed)
        return rng.normal(size=n_x), rng.normal(size=n_y)

    def test_wpli_rejects_unpaired_traces(self):
        x, y = self._pair(8192, 4096)
        with pytest.raises(ValueError, match=r"must have the same length"):
            jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0))

    def test_imaginary_coherency_rejects_unpaired_traces(self):
        x, y = self._pair(8192, 4096)
        with pytest.raises(ValueError, match=r"must have the same length"):
            jnwb.imaginary_coherency(x, y, fs=self.FS)

    def test_error_names_the_function_and_both_lengths(self):
        x, y = self._pair(8192, 4096)
        with pytest.raises(ValueError) as excinfo:
            jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0))
        message = str(excinfo.value)
        assert "wpli" in message
        assert "8192" in message and "4096" in message

    @pytest.mark.parametrize("n_samples", [2048, 8192])
    def test_equal_lengths_are_unaffected(self, n_samples):
        x, y = self._pair(n_samples, n_samples)
        out = jnwb.wpli(x, y, fs=self.FS, freq_range=(10.0, 40.0))
        assert out["n_segments"] >= 2
        assert np.isfinite(out["wpli"])

    def test_documented_defaults_match_the_implementation(self):
        """The segmentation repair silently invalidated both docstrings once."""
        for func in (jnwb.wpli, jnwb.imaginary_coherency):
            doc = func.__doc__
            assert "min(len(x), 256)" not in doc
            assert "min(len(x), 1024)" not in doc
            assert "N // 8" in doc

    def test_wpli_matches_an_independent_oracle(self):
        """wPLI recomputed from first principles: segment, window, detrend, rFFT.

        Deliberately does not reuse any jnwb helper, so a shared bug cannot cancel.
        """
        from scipy import signal as sp_signal

        fs, n_samples = self.FS, 8192
        rng = np.random.default_rng(7)
        t = np.arange(n_samples) / fs
        x = np.sin(2 * np.pi * 20 * t) + 0.5 * rng.normal(size=n_samples)
        y = np.sin(2 * np.pi * 20 * t + np.pi / 3) + 0.5 * rng.normal(size=n_samples)

        nperseg = min(max(n_samples // 8, 8), 256)
        noverlap = nperseg // 2
        step = nperseg - noverlap
        window = sp_signal.get_window("hann", nperseg)

        cross = []
        start = 0
        while start + nperseg <= n_samples:
            seg_x = x[start:start + nperseg]
            seg_y = y[start:start + nperseg]
            spec_x = np.fft.rfft((seg_x - seg_x.mean()) * window)
            spec_y = np.fft.rfft((seg_y - seg_y.mean()) * window)
            cross.append(np.conj(spec_x) * spec_y)
            start += step
        imag = np.imag(np.array(cross))
        numerator = np.abs(imag.sum(axis=0))
        denominator = np.abs(imag).sum(axis=0)
        spectrum = np.divide(
            numerator, denominator, out=np.zeros_like(numerator), where=denominator > 0
        )
        freqs = np.fft.rfftfreq(nperseg, d=1.0 / fs)
        band = (freqs >= 18.0) & (freqs <= 22.0)
        expected = float(np.mean(spectrum[band]))

        out = jnwb.wpli(x, y, fs=fs, freq_range=(18.0, 22.0))
        assert out["n_segments"] == len(cross)
        assert out["wpli"] == pytest.approx(expected, abs=1e-12)

    def test_wpli_is_insensitive_to_zero_lag_coupling(self):
        """The defining property: wPLI weights the imaginary cross-spectrum only."""
        fs, n_samples = self.FS, 8192
        rng = np.random.default_rng(7)
        t = np.arange(n_samples) / fs
        base = np.sin(2 * np.pi * 20 * t)
        x = base + 0.5 * rng.normal(size=n_samples)
        zero_lag = base + 0.5 * rng.normal(size=n_samples)
        lagged = np.sin(2 * np.pi * 20 * t + np.pi / 3) + 0.5 * rng.normal(size=n_samples)

        low = jnwb.wpli(x, zero_lag, fs=fs, freq_range=(18.0, 22.0))["wpli"]
        high = jnwb.wpli(x, lagged, fs=fs, freq_range=(18.0, 22.0))["wpli"]
        assert low < 0.3, f"zero-lag coupling gave wPLI {low:.3f}"
        assert high > 0.8, f"lagged coupling gave wPLI {high:.3f}"

    def test_wpli_magnitude_is_unsigned_and_argument_symmetric(self):
        fs, n_samples = self.FS, 8192
        rng = np.random.default_rng(7)
        t = np.arange(n_samples) / fs
        x = np.sin(2 * np.pi * 20 * t) + 0.5 * rng.normal(size=n_samples)
        y = np.sin(2 * np.pi * 20 * t + np.pi / 3) + 0.5 * rng.normal(size=n_samples)
        forward = jnwb.wpli(x, y, fs=fs, freq_range=(18.0, 22.0))["wpli"]
        reverse = jnwb.wpli(y, x, fs=fs, freq_range=(18.0, 22.0))["wpli"]
        assert forward >= 0.0 and reverse >= 0.0
        assert forward == pytest.approx(reverse, abs=1e-12)

    def test_wpli_detrend_parameter_controls_dc_leakage_and_legacy_parity(self):
        """F3: wpli(detrend=...) supports 'constant' (default), 'linear', and None/False."""
        fs, n_samples = self.FS, 4096
        rng = np.random.default_rng(19)
        t = np.arange(n_samples) / fs
        x = np.sin(2 * np.pi * 20 * t) + 0.3 * rng.normal(size=n_samples) + 100.0
        y = np.sin(2 * np.pi * 20 * t + np.pi / 4) + 0.3 * rng.normal(size=n_samples) + 100.0
        r_const = jnwb.wpli(x, y, fs=fs, freq_range=(1.0, 40.0), detrend="constant")
        r_none = jnwb.wpli(x, y, fs=fs, freq_range=(1.0, 40.0), detrend=None)
        r_false = jnwb.wpli(x, y, fs=fs, freq_range=(1.0, 40.0), detrend=False)
        r_lin = jnwb.wpli(x, y, fs=fs, freq_range=(1.0, 40.0), detrend="linear")
        assert r_none["wpli"] == pytest.approx(r_false["wpli"], rel=1e-12)
        assert abs(r_const["wpli"] - r_none["wpli"]) > 1e-3
        assert np.isfinite(r_lin["wpli"])
        with pytest.raises(ValueError, match="detrend"):
            jnwb.wpli(x, y, fs=fs, detrend="quadratic")


class TestMultitaperOneSidedScalingAtOddLengths:
    """One-sided scaling doubles every bin except DC and Nyquist. An rfft grid only HAS a
    Nyquist bin when n_fft is even; for odd n_fft the last bin is an ordinary positive
    frequency. Excluding it unconditionally left the top bin of every odd-length epoch a
    factor of two small. Broadband total power hardly notices one bin in 501, which is why
    a Parseval check did not catch it.
    """

    @staticmethod
    def _top_bin_ratio(n, n_reps=200):
        """Mean p[-1] / p[-2] for white noise, whose true PSD is flat."""
        rng = np.random.default_rng(0)
        ratios = [
            (lambda psd: psd[-1] / psd[-2])(
                compute_multitaper_psd(rng.standard_normal(n), fs=1000.0)[1]
            )
            for _ in range(n_reps)
        ]
        return float(np.mean(ratios))

    def test_the_top_bin_of_an_odd_length_record_is_doubled_like_its_neighbour(self):
        ratio = self._top_bin_ratio(1001)
        assert ratio == pytest.approx(1.0, abs=0.1), (
            f"top bin is {ratio:.3f} of its neighbour on flat-spectrum input; an odd-length "
            f"rfft grid has no Nyquist bin, so the last bin must be doubled like the rest"
        )

    def test_the_nyquist_bin_of_an_even_length_record_is_still_not_doubled(self):
        """The repair must not double Nyquist, which the two sides share."""
        freqs, _ = compute_multitaper_psd(np.zeros(1000), fs=1000.0)
        assert freqs[-1] == pytest.approx(500.0)
        ratio = self._top_bin_ratio(1000)
        assert ratio == pytest.approx(0.5, abs=0.1), (
            f"Nyquist bin is {ratio:.3f} of its neighbour; it must not be doubled"
        )

    @pytest.mark.parametrize("n", [100, 101, 512, 513, 1000, 1001])
    def test_total_power_matches_the_variance_at_either_parity(self, n):
        x = np.random.default_rng(0).standard_normal(n)
        freqs, psd = compute_multitaper_psd(x, fs=1000.0)
        assert float(np.trapezoid(psd, freqs)) == pytest.approx(x.var(), rel=0.06)


class TestImaginaryCoherencyIsScaleFree:
    """Coherency is invariant to the amplitude units of its inputs, so its numerical guard
    must be too. The denominator was clipped at an absolute 1e-30 on pxx*pyy, and the
    product of two PSDs scales as the fourth power of the signal amplitude, so a recording
    stored in a smaller unit walked into the clip. On a genuinely coherent pair, |icoh_mean|
    held at 0.5144 down to a scale of 1e-6, then fell to 0.000142 at 1e-8 and to zero
    below that: a fabricated zero produced by the choice of unit alone.
    """

    @staticmethod
    def _coherent(n=4000, seed=0):
        rng = np.random.default_rng(seed)
        x = rng.standard_normal(n)
        return x, np.roll(x, 3) + rng.standard_normal(n)

    @pytest.mark.parametrize("scale", [1e-40, 1e-20, 1e-10, 1e-8, 1e-6, 1.0, 1e6, 1e20])
    def test_the_estimate_does_not_depend_on_amplitude_units(self, scale):
        x, y = self._coherent()
        kw = dict(fs=1000.0, freq_range=(5.0, 100.0))
        reference = imaginary_coherency(x, y, **kw)
        scaled = imaginary_coherency(x * scale, y * scale, **kw)
        assert scaled["icoh_mean"] == pytest.approx(reference["icoh_mean"], rel=1e-9)
        assert scaled["coh_mag_mean"] == pytest.approx(reference["coh_mag_mean"], rel=1e-9)


class TestSpectralTiltBandIsHonest:
    """No bin guard, and a hidden 0.5 Hz floor that silently narrowed the request."""

    @staticmethod
    def _pink(n=4000, seed=0):
        rng = np.random.default_rng(seed)
        return np.cumsum(rng.normal(size=n)) / 30.0 + rng.normal(size=n)

    def test_a_band_too_narrow_to_fit_raises(self):
        """freq_range=(400, 401) returned exponent -995.2, offset inf and fit_quality
        0.687 behind nothing but a RuntimeWarning."""
        with pytest.raises(ValueError, match="bin"):
            spectral_tilt(self._pink(), fs=1000.0, freq_range=(400.0, 401.0))

    def test_a_band_off_the_grid_entirely_raises(self):
        with pytest.raises(ValueError, match="no bin|bin"):
            spectral_tilt(self._pink(), fs=1000.0, freq_range=(499.0, 499.5))

    def test_the_fitted_band_is_reported_not_the_requested_one(self):
        """(0.1, 100) and (0.5, 100) returned a bit-identical exponent, because everything
        below the 0.5 Hz floor was dropped with nothing to say so."""
        x = self._pink()
        low = spectral_tilt(x, fs=1000.0, freq_range=(0.1, 100.0))
        at_floor = spectral_tilt(x, fs=1000.0, freq_range=(0.5, 100.0))
        assert low["slope"] == at_floor["slope"]
        assert low["fitted_band_hz"] == at_floor["fitted_band_hz"]
        assert low["fitted_band_hz"][0] > 0.5
        assert low["n_bins_fitted"] == at_floor["n_bins_fitted"] > 0

    def test_a_constant_trace_is_undefined_not_an_error(self):
        """A band with bins but no positive power is a different condition from a band
        with too few bins: the tilt is undefined, which is NaN, not a malformed request."""
        res = spectral_tilt(np.ones(4000), fs=1000.0)
        assert np.isnan(res["slope"])
        assert np.isnan(res["offset"])

    def test_a_wide_band_still_recovers_a_plausible_exponent(self):
        res = spectral_tilt(self._pink(), fs=1000.0, freq_range=(1.0, 100.0))
        assert np.isfinite(res["slope"])
        assert -3.0 < res["slope"] < 0.0
        assert res["n_bins_fitted"] >= 6


class TestBandPowerEstimandIsDocumented:
    """The docstring said "power in a frequency band" while the function returned
    `mean(PSD[mask])`, a bandwidth-independent density. Nothing numerical changed; these
    pin the estimand so the documented claim and the returned quantity cannot drift apart.
    """

    @staticmethod
    def _trace():
        return np.random.default_rng(0).normal(size=4000)

    @pytest.mark.parametrize("band", [(19.0, 21.0), (10.0, 40.0), (4.0, 8.0)])
    def test_band_power_is_the_mean_psd_over_the_band(self, band):
        from scipy import signal as _signal

        x = self._trace()
        freqs, psd = _signal.welch(x, fs=1000.0, nperseg=min(len(x), 4096))
        mask = (freqs >= band[0]) & (freqs <= band[1])
        assert band_power(x, fs=1000.0, freq_range=band, normalize=False) == float(
            np.mean(psd[mask])
        )

    def test_the_value_is_independent_of_the_bandwidth(self):
        """A 2 Hz band and a 30 Hz band of white noise agree to within 20%, where their
        integrated powers differ by roughly the bandwidth ratio. That is the property the
        docstring has to state, because it is what makes two bands non-comparable as
        powers. A ratio of two bands cannot see Welch's density scaling, which cancels;
        `test_band_power_is_the_mean_psd_over_the_band` checks that.
        """
        x = self._trace()
        narrow = band_power(x, fs=1000.0, freq_range=(19.0, 21.0), normalize=False)
        wide = band_power(x, fs=1000.0, freq_range=(10.0, 40.0), normalize=False)
        assert 0.8 < narrow / wide < 1.25

    def test_the_docstring_names_the_estimand_and_its_units(self):
        doc = band_power.__doc__
        assert "power spectral density" in doc.lower()
        assert "units^2/Hz" in doc
        assert "independent of the bandwidth" in doc


class TestCoherenceGpuFallbackKeepsTheNull:
    """A CUDA failure part-way through the surrogate null fell back to the CPU after the
    generator had advanced, so the CPU recompute drew different shifts: p differed from
    a CPU run under the same reported seed."""

    @staticmethod
    def _signals():
        r = np.random.default_rng(0)
        x = r.standard_normal(2000)
        return x, 0.5 * x + r.standard_normal(2000)

    KW = dict(fs=500.0, freq_bands={"a": (8.0, 12.0), "b": (20.0, 40.0)}, rng=7, n_surrogates=40)

    @pytest.mark.parametrize("fail_after", [5, 20])
    def test_a_mid_null_failure_reproduces_the_cpu_result(self, monkeypatch, fail_after):
        import jnwb.spectral as sp
        from scipy import signal

        x, y = self._signals()
        # Each CPU estimator call's second trace, in call order: the observed y, then each
        # circular shift of it. Band p-values count the shifts as a set, so a fallback that
        # used another order or set of shifts could match them and still differ here (IB-60).
        cpu_inputs = []
        real_coherence = signal.coherence

        def recording_coherence(a, b, *args, **kwargs):
            cpu_inputs.append(np.asarray(b).tobytes())
            return real_coherence(a, b, *args, **kwargs)

        monkeypatch.setattr(signal, "coherence", recording_coherence)
        cpu = sp.cross_area_coherence(x, y, device="cpu", **self.KW)
        cpu_run, cpu_inputs[:] = list(cpu_inputs), []
        assert len(cpu_run) == self.KW["n_surrogates"] + 1
        calls = {"n": 0}

        def flaky_gpu(a, b, fs, nperseg, noverlap=None, **_):
            calls["n"] += 1
            if calls["n"] > fail_after:
                raise RuntimeError("injected CUDA failure")
            f, pxx = signal.welch(a, fs=fs, nperseg=nperseg, noverlap=noverlap)
            _, pyy = signal.welch(b, fs=fs, nperseg=nperseg, noverlap=noverlap)
            _, pxy = signal.csd(a, b, fs=fs, nperseg=nperseg, noverlap=noverlap)
            return f, pxx, pyy, pxy

        coupling = inspect.getmodule(sp.cross_area_coherence)
        monkeypatch.setattr(coupling, "resolve_device", lambda *a, **k: sp.CUDA)
        monkeypatch.setattr(coupling, "_welch_csd_gpu", flaky_gpu)
        with pytest.warns(Warning):
            fell_back = sp.cross_area_coherence(x, y, device="cuda", **self.KW)

        assert calls["n"] == fail_after + 1
        assert cpu_inputs == cpu_run, "the fallback's shifts differ from the CPU run's"
        assert fell_back["device_used"] == "cpu"
        assert fell_back["surrogate_seed_entropy"] == cpu["surrogate_seed_entropy"]
        assert fell_back["band_significance"] == cpu["band_significance"]
        np.testing.assert_allclose(fell_back["coherence_spectrum"], cpu["coherence_spectrum"], rtol=1e-12)

    def test_an_invalid_device_leaves_the_callers_generator_untouched(self):
        import jnwb.spectral as sp

        x, y = self._signals()
        gen = np.random.default_rng(3)
        before = gen.bit_generator.state
        kw = dict(self.KW, rng=gen)
        with pytest.raises(ValueError):
            sp.cross_area_coherence(x, y, device="no-such-device", **kw)
        assert gen.bit_generator.state == before


class TestDecibelSitesShareOneConversion:
    """`relative_power(model="log_ratio")` and `band_power(normalize=True)` each retyped
    ``10*log10`` instead of passing through the conversion `to_db` owns (invariant 4.7)."""

    FS = 1000.0
    BAND = (4.0, 30.0)

    @staticmethod
    def _bits(value):
        return np.ascontiguousarray(np.asarray(value, dtype=np.float64)).tobytes()

    def _traces(self):
        rng = np.random.default_rng(0)
        return rng.standard_normal(2000), rng.standard_normal(2000)

    def _reference_db(self, trace, baseline):
        """``10*log10`` of the band-mean Welch ratio, computed here without jnwb."""
        from scipy import signal

        def band_mean(z):
            f, p = signal.welch(z, fs=self.FS, nperseg=min(len(z), 4096))
            return float(np.mean(p[(f >= self.BAND[0]) & (f <= self.BAND[1])]))

        with np.errstate(divide="ignore"):
            return 10 * np.log10(band_mean(trace) / band_mean(baseline))

    def test_both_sites_call_the_shared_conversion(self, monkeypatch):
        import jnwb.spectral as sp

        calls = []
        shared = sp._ratio_to_db

        def recording(ratio):
            calls.append(np.shape(ratio))
            return shared(ratio)

        monkeypatch.setattr(inspect.getmodule(sp.band_power), "_ratio_to_db", recording)
        sp.relative_power(np.full((2, 3), 2.0), np.ones((2, 3)), model="log_ratio")
        assert calls == [(2, 3)], "relative_power(model='log_ratio') bypassed to_db"
        x, base = self._traces()
        sp.band_power(x, fs=self.FS, freq_range=self.BAND, baseline=base)
        assert calls == [(2, 3), ()], "band_power(normalize=True) bypassed the shared conversion"

    def test_log_ratio_values_and_refusals_are_unchanged(self):
        rng = np.random.default_rng(0)
        p, b = rng.random((4, 5)) + 0.1, rng.random((4, 5)) + 0.1
        zero = np.zeros((2, 3))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            random_db = relative_power(p, b, model="log_ratio")
            zero_db = relative_power(zero, np.ones((2, 3)), model="log_ratio")
        assert self._bits(random_db) == self._bits(10.0 * np.log10(p / b))
        assert self._bits(zero_db) == self._bits(np.full((2, 3), -np.inf))
        with pytest.raises(ValueError, match="power contains negative values"):
            relative_power(-p, b, model="log_ratio")
        with pytest.raises(ValueError, match="must contain finite values"):
            relative_power(np.array([np.inf, 1.0]), np.ones(2), model="log_ratio")
        with pytest.raises(ValueError, match="overflows to inf"):
            relative_power(np.array([1e308, 1.0]), np.array([1e-308, 1.0]), model="log_ratio")
        # The bare conversion keeps its own contract on a negative ratio: NaN, silently.
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert np.isnan(to_db(-1.0))

    def test_band_power_db_values_and_warnings_are_unchanged(self):
        x, base = self._traces()
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            got = band_power(x, fs=self.FS, freq_range_hz=self.BAND, baseline=base)
        assert self._bits(got) == self._bits(self._reference_db(x, base))
        flat = np.ones(2000)
        with pytest.warns(RuntimeWarning, match="divide by zero encountered in log10"):
            zero_band = band_power(flat, fs=self.FS, freq_range_hz=self.BAND, baseline=base)
        assert zero_band == -np.inf
        huge = band_power(1e150 * x, fs=self.FS, freq_range=self.BAND, baseline=1e-150 * base)
        assert huge == np.inf
        with pytest.raises(ValueError, match="baseline has no power"):
            band_power(x, fs=self.FS, freq_range=self.BAND, baseline=flat)
        with pytest.raises(ValueError, match="must be finite"):
            band_power(np.r_[np.inf, x[1:]], fs=self.FS, freq_range=self.BAND, baseline=base)


class TestConstantTraceSpectrumIsZero:
    """A constant trace left rounding residue (1e-33 to 1e-23) in both PSD estimators, a
    spectrum with power where the detrended trace has none."""

    @staticmethod
    def _rows():
        rng = np.random.default_rng(5)
        rows = rng.standard_normal((3, 2000))
        rows[1] = 0.3  # 0.3 is inexact in binary, so its mean-removal leaves residue
        return rows

    def test_welch_constant_channel_is_exactly_zero_and_others_unchanged(self):
        from scipy import signal

        rows = self._rows()
        _, psd = compute_psd(rows, 1000.0, axis=-1)
        assert np.all(psd[1] == 0.0)
        _, ref = signal.welch(rows[[0, 2]], fs=1000.0, nperseg=1000, axis=-1)
        assert psd[[0, 2]].tobytes() == ref.tobytes()
        _, time_major = compute_psd(rows.T, 1000.0, axis=0)
        assert np.all(time_major[:, 1] == 0.0)

    def test_multitaper_constant_channel_is_exactly_zero_and_others_unchanged(self):
        rows = self._rows()
        _, psd = compute_multitaper_psd(rows, 1000.0)
        assert np.all(psd[1] == 0.0)
        for k in (0, 2):
            assert psd[k].tobytes() == compute_multitaper_psd(rows[k], 1000.0)[1].tobytes()

    def test_multitaper_infinite_constant_is_refused(self):
        with pytest.raises(ValueError, match="finite"):
            compute_multitaper_psd(np.full(64, np.inf), 1000.0)


class TestAperiodicFitRobust:
    """`aperiodic_fit` fitted every bin, so a 10 Hz peak moved a 1/f^2 exponent to about
    2.16. `robust=True` is FOOOF's robust aperiodic fit (`_robust_ap_fit`)."""

    FREQS = np.arange(1.0, 120.0, 0.5)

    def _spectra(self):
        noise = np.exp(np.random.default_rng(0).normal(0.0, 0.05, self.FREQS.size))
        clean = 10 ** (1.0 - 2.0 * np.log10(self.FREQS)) * noise
        peak = 1.0 + 3.0 * np.exp(-0.5 * ((self.FREQS - 10.0) / 1.5) ** 2)
        return clean, clean * peak

    @pytest.mark.parametrize("mode", ["fixed", "knee"])
    def test_a_peak_biases_the_default_and_not_the_robust_fit(self, mode):
        clean, peaked = self._spectra()
        default = aperiodic_fit(self.FREQS, peaked, (2.0, 40.0), mode=mode)
        robust = aperiodic_fit(self.FREQS, peaked, (2.0, 40.0), mode=mode, robust=True)
        assert default.exponent - 2.0 > 0.15, default
        # The knee fit trades exponent for knee, so its tolerance is wider; it must still beat
        # the default fit.
        tolerance = 0.03 if mode == "fixed" else 0.15
        assert abs(robust.exponent - 2.0) < min(tolerance, abs(default.exponent - 2.0)), robust
        assert robust.accepted and robust.mode == mode
        on_clean = aperiodic_fit(self.FREQS, clean, (2.0, 40.0), mode=mode, robust=True)
        assert abs(on_clean.exponent - 2.0) < 0.01, on_clean

    def test_the_default_is_unchanged_and_the_flag_is_keyword_only(self):
        _, peaked = self._spectra()
        assert (aperiodic_fit(self.FREQS, peaked, (2.0, 40.0)).to_dict()
                == aperiodic_fit(self.FREQS, peaked, (2.0, 40.0), robust=False).to_dict())
        sig = inspect.signature(aperiodic_fit).parameters["robust"]
        assert sig.kind is inspect.Parameter.KEYWORD_ONLY and sig.default is False

    def test_fewer_than_four_kept_bins_reject_the_fit(self):
        """Four bins with noise: least-squares residuals sum to 0, so at least one lies above
        the first fit and is dropped, leaving three; a rejected fit, not a fabricated one."""
        clean, _ = self._spectra()
        assert aperiodic_fit(self.FREQS, clean, (2.0, 3.5)).accepted
        res = aperiodic_fit(self.FREQS, clean, (2.0, 3.5), robust=True)
        assert not res.accepted and res.exponent is None

    def test_only_the_bins_at_the_threshold_percentile_are_refitted(self):
        """Residuals that are mostly positive, so the percentile decides the kept set. Every
        8th bin lies on a parallel line 0.5 decades lower; the first fit passes between, so
        only those bins sit below it and clip to 0. The 0.025th percentile keeps them alone
        and the refit lands on their line (offset 0.5); a 50th or 75th percentile also keeps
        bins of the upper line and raises the offset."""
        log_f = np.log10(self.FREQS)
        offset = np.where(np.arange(self.FREQS.size) % 8 == 0, 0.5, 1.0)
        psd = 10 ** (offset - 2.0 * log_f)
        res = aperiodic_fit(self.FREQS, psd, (2.0, 40.0), robust=True)
        assert res.accepted
        assert res.offset == pytest.approx(0.5, abs=1e-9)
        assert res.exponent == pytest.approx(2.0, abs=1e-9)


def _cuda_device_count():
    try:
        import cupy as cp
        return cp.cuda.runtime.getDeviceCount()
    except Exception:
        return 0


class TestCoherenceWithAConstantChannel:
    """A constant channel's mean removal leaves rounding residue, and the coherence ratio
    turned it into a value: about 0.05 per band on the CPU and 0.0 on CUDA, with a p-value
    beside it. Coherence with a channel that does not vary is undefined."""

    KW = dict(fs=1000.0, freq_bands_hz="canonical", n_surrogates=20)

    @pytest.mark.parametrize("device", [
        "cpu",
        pytest.param("cuda", marks=pytest.mark.skipif(
            _cuda_device_count() == 0, reason="CUDA GPU not available")),
    ])
    @pytest.mark.parametrize("which", [0, 1])
    def test_every_value_is_nan_on_each_device(self, device, which):
        x = np.random.default_rng(0).standard_normal(4000)
        pair = [x, np.full(4000, 0.3)]
        if which:
            pair.reverse()
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            out = cross_area_coherence(*pair, device=device, **self.KW)
        assert out["device_used"] == device
        assert set(out["band_coherence"]) == set(CANONICAL_BANDS)
        assert all(np.isnan(v) for v in out["band_coherence"].values())
        assert all(np.isnan(v) for v in out["band_significance"].values())
        assert np.all(np.isnan(out["coherence_spectrum"]))
        assert np.isnan(out["peak_coherence_value"]) and np.isnan(out["peak_coherence_freq"])
        ref = cross_area_coherence(x, x[::-1].copy(), device="cpu", **self.KW)
        np.testing.assert_array_equal(out["frequencies"], ref["frequencies"])
        assert out["surrogate_seed_entropy"] == 42

    def test_a_varying_pair_is_unchanged(self):
        rng = np.random.default_rng(1)
        x, y = rng.standard_normal(4000), rng.standard_normal(4000)
        out = cross_area_coherence(x, y, **self.KW)
        assert out["band_coherence"], "the result holds no band values, so the check below passes on nothing"
        assert all(np.isfinite(v) for v in out["band_coherence"].values())


class TestBandPowerNormalize:
    def test_normalize_without_baseline_raises(self):
        rng = np.random.default_rng(20)
        x = rng.standard_normal(1000)
        with pytest.raises(ValueError, match="baseline"):
            jnwb.band_power(x, fs=1000.0, freq_range=(10, 30), normalize=True, baseline=None)


class TestFinalAuditRecurrence:

    def test_band_power_empty_freq_range_raises(self):
        rng = np.random.default_rng(21)
        sig = rng.standard_normal(1000)
        with pytest.raises(ValueError, match="no Welch bins"):
            jnwb.band_power(sig, fs=1000.0, freq_range=(600.0, 700.0), normalize=False)


class TestIntegration021:

    def test_spectral_conventions_shared(self):
        """Verify spectral conventions and estimand boundaries between aperiodic_fit and relative_power."""
        freqs = np.linspace(5.0, 100.0, 96)
        # Synthetic PSD: 1/f^2 (offset=4.0, exponent=2.0)
        true_offset = 4.0
        true_exponent = 2.0
        psd_baseline = 10.0 ** (true_offset - true_exponent * np.log10(freqs))

        # Condition: 20% power increase across all frequencies
        psd_condition = psd_baseline * 1.20

        # 1. Fit aperiodic model on baseline
        fit = jnwb.aperiodic_fit(freqs, psd_baseline, freq_range=(10.0, 80.0), mode="fixed")
        assert fit.accepted is True
        assert fit.offset == pytest.approx(true_offset, abs=1e-4)
        assert fit.exponent == pytest.approx(true_exponent, abs=1e-4)
        assert fit.knee is None
        assert fit.r_squared == pytest.approx(1.0, abs=1e-4)

        # 2. Compute relative power
        rel_mean_ratios = jnwb.relative_power(psd_condition, psd_baseline, model="mean_of_ratios", axis=0)
        rel_ratio_means = jnwb.relative_power(psd_condition, psd_baseline, model="ratio_of_means", axis=0)
        rel_log_ratio = jnwb.relative_power(psd_condition, psd_baseline, model="log_ratio")

        assert rel_mean_ratios == pytest.approx(1.20)
        assert rel_ratio_means == pytest.approx(1.20)
        # Log ratio must be in dB: 10 * log10(1.20) ~= 0.7918 dB
        assert np.allclose(rel_log_ratio, 10.0 * np.log10(1.20))


class TestResolvedJnwbDefects:

    def test_f2_band_definitions_reconciled(self):
        """F2: TFRAnalyzer.BANDS and spectral.CANONICAL_BANDS agree across all canonical bands."""
        with pytest.warns(DeprecationWarning, match=r"TFRAnalyzer\.BANDS"):
            tfr_bands = TFRAnalyzer.BANDS
        for band in ("theta", "alpha", "beta", "low_gamma", "high_gamma"):
            assert tfr_bands[band] == CANONICAL_BANDS[band]

        # 14.5 Hz is consistently Beta across both tables
        f_probe = 14.5
        tfr_alpha = tfr_bands["alpha"][0] <= f_probe <= tfr_bands["alpha"][1]
        canonical_alpha = CANONICAL_BANDS["alpha"][0] <= f_probe <= CANONICAL_BANDS["alpha"][1]
        assert tfr_alpha == canonical_alpha == False

        tfr_beta = tfr_bands["beta"][0] <= f_probe <= tfr_bands["beta"][1]
        canonical_beta = CANONICAL_BANDS["beta"][0] <= f_probe <= CANONICAL_BANDS["beta"][1]
        assert tfr_beta == canonical_beta == True


@pytest.mark.parametrize("freq_range", [(np.nan, 50.0), (1.0, np.inf), (-np.inf, 50.0), (50.0, 10.0)])
def test_nonfinite_param_harmonic_analysis_freq_range(freq_range):
    trace = np.sin(2 * np.pi * 10.0 * np.arange(1000) / 1000.0)
    with pytest.raises(ValueError, match="freq_range"):
        jnwb.harmonic_analysis(trace, fs=1000.0, freq_range=freq_range)


@pytest.mark.parametrize("harmonic_orders", [np.nan, np.inf, 0, True])
def test_nonfinite_param_harmonic_orders(harmonic_orders):
    trace = np.sin(2 * np.pi * 10.0 * np.arange(1000) / 1000.0)
    with pytest.raises(ValueError, match="harmonic_orders"):
        jnwb.harmonic_analysis(trace, fs=1000.0, harmonic_orders=harmonic_orders)


@pytest.mark.parametrize("freq_range", [(np.nan, 50.0), (1.0, np.inf), (-np.inf, 50.0), (50.0, 10.0)])
def test_nonfinite_param_spectral_tilt_freq_range(freq_range):
    trace = np.random.default_rng(0).normal(size=1000)
    with pytest.raises(ValueError, match="freq_range"):
        jnwb.spectral_tilt(trace, fs=1000.0, freq_range=freq_range)


@pytest.mark.parametrize("freq_range", [(np.nan, 50.0), (1.0, np.inf), (-np.inf, 50.0), (50.0, 10.0)])
def test_nonfinite_param_band_power_freq_range(freq_range):
    trace = np.random.default_rng(0).normal(size=1000)
    with pytest.raises(ValueError, match="freq_range"):
        jnwb.band_power(trace, fs=1000.0, freq_range=freq_range, normalize=False)


class TestSpectralSlabAndBatchParity:
    def test_cached_dpss_readonly_and_multitaper_slab_parity(self):
        from jnwb.spectral._psd import _cached_dpss

        tapers, ratios = _cached_dpss(512, 3.5, 6)
        assert not tapers.flags.writeable
        assert not ratios.flags.writeable

        rng = np.random.default_rng(11)
        # 64 channels x 1024 samples triggers the ThreadPoolExecutor slab path (>=16 rows, >=262144 ops)
        data = rng.normal(size=(64, 1024))
        freqs, psd = jnwb.compute_multitaper_psd(data, fs=1000.0, nw=3.5, axis=-1)
        assert psd.shape == (64, freqs.shape[0])
        # Compare against single-row calls (non-threaded path)
        for idx in (0, 17, 63):
            f_single, p_single = jnwb.compute_multitaper_psd(
                data[idx], fs=1000.0, nw=3.5, axis=-1
            )
            np.testing.assert_allclose(freqs, f_single, rtol=1e-12, atol=0.0)
            np.testing.assert_allclose(psd[idx], p_single, rtol=1e-12, atol=0.0)

        # Non-terminal axis and odd n_samples
        data_odd = rng.normal(size=(4, 513, 3))
        f_odd, p_odd = jnwb.compute_multitaper_psd(data_odd, fs=500.0, axis=1)
        assert p_odd.shape == (4, f_odd.shape[0], 3)
        _, p_odd_02 = jnwb.compute_multitaper_psd(data_odd[2, :, 1], fs=500.0, axis=0)
        np.testing.assert_allclose(p_odd[2, :, 1], p_odd_02, rtol=1e-12, atol=0.0)

    def test_aperiodic_fit_fixed_batch_parity_and_flat_nan(self):
        freqs = np.linspace(1.0, 100.0, 129)
        rng = np.random.default_rng(22)
        offsets = rng.uniform(0.5, 2.5, size=(3, 4))
        exps = rng.uniform(0.8, 2.2, size=(3, 4))
        psd_3d = 10.0 ** (offsets[..., None] - exps[..., None] * np.log10(freqs))
        psd_3d[1, 2, :] = 1.0  # flat spectrum -> r_squared = nan

        res = jnwb.aperiodic_fit(freqs, psd_3d, freq_range_hz=(2.0, 80.0), mode="fixed", robust=False)
        assert len(res) == 3 and len(res[0]) == 4
        assert np.isnan(res[1][2].r_squared)
        for i in range(3):
            for j in range(4):
                single = jnwb.aperiodic_fit(
                    freqs, psd_3d[i, j], freq_range_hz=(2.0, 80.0), mode="fixed", robust=False
                )
                np.testing.assert_allclose(res[i][j].offset, single.offset, rtol=1e-12, atol=1e-12)
                np.testing.assert_allclose(res[i][j].exponent, single.exponent, rtol=1e-12, atol=1e-12)
                if np.isnan(single.r_squared):
                    assert np.isnan(res[i][j].r_squared)
                else:
                    np.testing.assert_allclose(res[i][j].r_squared, single.r_squared, rtol=1e-12, atol=1e-12)

    def test_cross_area_coherence_batch_rng_and_n_jobs_parity(self):
        rng = np.random.default_rng(33)
        a1 = rng.normal(size=4000)
        a2 = 0.4 * np.roll(a1, 3) + rng.normal(scale=0.8, size=4000)

        rng1 = np.random.default_rng(101)
        res1 = jnwb.cross_area_coherence(
            a1, a2, fs=1000.0, freq_bands_hz="canonical", nperseg=256, noverlap=128, n_surrogates=20, rng=rng1, n_jobs=1
        )
        rng2 = np.random.default_rng(101)
        res2 = jnwb.cross_area_coherence(
            a1, a2, fs=1000.0, freq_bands_hz="canonical", nperseg=256, noverlap=128, n_surrogates=20, rng=rng2, n_jobs=2
        )

        # Exact RNG stream invariance
        assert rng1.bit_generator.state == rng2.bit_generator.state
        for band, val in res1["band_coherence"].items():
            np.testing.assert_allclose(val, res2["band_coherence"][band], rtol=1e-12, atol=0.0)
            np.testing.assert_allclose(
                res1["band_significance"][band], res2["band_significance"][band], rtol=1e-12, atol=0.0
            )


def _audit_pair(n, seed=0):
    rng = np.random.default_rng(seed)
    return rng.normal(size=n), rng.normal(size=n)


def test_cross_area_coherence_segment_claim_matches_the_code():
    from jnwb.spectral._coupling import MIN_COHERENCE_NPERSEG, welch_segment_count

    doc = cross_area_coherence.__doc__
    assert "15 segments for any N" not in doc
    assert "14 or 15" in doc
    assert "(N - nperseg) // (nperseg - noverlap)" in doc
    counts = set()
    for n in range(1024, 32769):
        nperseg = min(max(n // 8, MIN_COHERENCE_NPERSEG), 4096)
        counts.add(welch_segment_count(n, nperseg, nperseg // 2))
    assert counts == {14, 15}


def test_too_short_advice_gives_two_segments_with_an_explicit_noverlap():
    import re

    x, y = _audit_pair(1000)
    with pytest.raises(ValueError, match="not identifiable") as info:
        cross_area_coherence(x, y, fs=1000.0, freq_bands="canonical", nperseg=600, noverlap=0)
    assert "from 1 Welch segment" in str(info.value)
    advised = int(re.search(r"<= (\d+) keeps at least 2 segments", str(info.value)).group(1))
    out = cross_area_coherence(x, y, fs=1000.0, freq_bands="canonical", nperseg=advised, noverlap=0)
    assert out["n_segments_used"] >= 2


def test_aperiodic_fit_docstring_refuses_zero_power_as_the_code_does():
    doc = aperiodic_fit.__doc__
    assert "strictly non-negative" not in doc
    assert "strictly positive and finite" in doc
    raises = doc.split("Raises:", 1)[1].split("References:", 1)[0]
    assert "zero" in raises


def test_aperiodic_fit_refuses_a_zero_power_bin():
    freqs = np.arange(1.0, 11.0)
    psd = np.ones(10)
    psd[3] = 0.0
    with pytest.raises(ValueError, match="non-positive"):
        aperiodic_fit(freqs, psd, (1.0, 10.0))


def test_bipolar_reference_refuses_one_channel_by_name():
    from jnwb.spectral._reference import bipolar_reference

    with pytest.raises(ValueError, match="at least 2 channels"):
        bipolar_reference(np.ones((1, 50)))


def test_bipolar_reference_of_two_channels_has_one_row():
    from jnwb.spectral._reference import bipolar_reference

    assert bipolar_reference(np.arange(100.0).reshape(2, 50)).shape == (1, 50)


def test_spectral_tilt_refuses_one_sample_by_the_two_sample_rule():
    with pytest.raises(ValueError, match="needs at least 2"):
        spectral_tilt(np.array([1.0]), fs=1000.0, freq_range=(1.0, 100.0))


class TestSegmentRfftParity:
    @pytest.mark.parametrize("nperseg", [128, 129, 256])
    def test_auto_and_cross_match_scipy(self, nperseg):
        from scipy import signal
        from jnwb.spectral._coupling import (
            _auto_spectrum_from_rfft,
            _cross_spectrum_from_rfft,
            _segment_rfft_cpu,
        )

        rng = np.random.default_rng(42)
        x = rng.standard_normal((3, 1024))
        y = rng.standard_normal((3, 1024))
        fs = 500.0
        noverlap = nperseg // 2

        freqs, X, weights = _segment_rfft_cpu(x, fs, nperseg, noverlap)
        _, Y, _ = _segment_rfft_cpu(y, fs, nperseg, noverlap)
        pxx = _auto_spectrum_from_rfft(X, weights)
        sxy = _cross_spectrum_from_rfft(X, Y, weights)

        ref_f, ref_pxx = signal.welch(x, fs=fs, nperseg=nperseg, noverlap=noverlap, axis=-1)
        _, ref_sxy = signal.csd(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap, axis=-1)

        np.testing.assert_allclose(freqs, ref_f, rtol=1e-14, atol=1e-14)
        np.testing.assert_allclose(pxx, ref_pxx, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(sxy, ref_sxy, rtol=1e-12, atol=1e-12)


def test_spectral_tilt_rejects_2d_input():
    with pytest.raises(ValueError, match="1-D"):
        spectral_tilt(np.ones((2, 200)), fs=1000.0)
