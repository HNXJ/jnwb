"""Unit tests for jnwb.viz -- generic plotting utilities (vector-graphics setup, tight
auto-scaled axes, multi-page/format figure export, trial-onset resampling, array-in PSTH),
plotting helpers on plain matplotlib/numpy inputs.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest

from jnwb.viz import (
    setup_vector_graphics,
    apply_tight_auto_axis,
    save_figure_suite,
    resample_onsets,
    raster_psth,
)


class TestSetupVectorGraphics:
    def test_sets_editable_svg_fonttype(self):
        plt.rcParams['svg.fonttype'] = 'path'
        setup_vector_graphics()
        assert plt.rcParams['svg.fonttype'] == 'none'


class TestApplyTightAutoAxis:
    def test_sets_xlim_to_span(self):
        fig, ax = plt.subplots()
        ax.plot([0, 1, 2], [1.0, 2.0, 3.0])
        apply_tight_auto_axis(ax, x_span=(-100, 100))
        assert ax.get_xlim() == (-100, 100)
        plt.close(fig)

    def test_ylim_expands_with_margin_and_stays_nonnegative(self):
        fig, ax = plt.subplots()
        ax.plot([0, 1], [2.0, 4.0])
        apply_tight_auto_axis(ax, x_span=(0, 1), y_margin=0.1)
        ymin, ymax = ax.get_ylim()
        assert ymin >= 0
        assert ymax > 4.0
        plt.close(fig)

    def test_ylim_keeps_a_negative_minimum_in_view(self):
        """A floor at 0 drew data with a minimum of -5 outside the axes. The floor is for
        non-negative data only."""
        fig, ax = plt.subplots()
        ax.plot([0, 1, 2], [-5.0, 0.0, 3.0])
        assert min(ax.get_lines()[0].get_ydata()) == -5.0  # the fixture must go negative
        apply_tight_auto_axis(ax, x_span=(0, 2), y_margin=0.12)
        ymin, ymax = ax.get_ylim()
        assert ymin <= -5
        assert ymax >= 3
        plt.close(fig)

    def test_ylim_floor_at_zero_still_applies_to_nonnegative_data(self):
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0.5, 4.0])
        assert min(ax.get_lines()[0].get_ydata()) >= 0  # the fixture must not go negative
        apply_tight_auto_axis(ax, x_span=(0, 1), y_margin=0.5)  # the margin would reach -1.25 without the floor
        assert ax.get_ylim()[0] == 0
        plt.close(fig)

    def test_omitting_x_span_emits_deprecation_warning(self):
        fig, ax = plt.subplots()
        ax.plot([0, 1], [1.0, 2.0])
        with pytest.warns(DeprecationWarning, match="x_span"):
            apply_tight_auto_axis(ax)
        assert ax.get_xlim() == (-500, 4124)
        plt.close(fig)


class TestSaveFigureSuite:
    def test_default_formats_is_immutable_tuple(self):
        import inspect
        default = inspect.signature(save_figure_suite).parameters["formats"].default
        assert default == ("png", "pdf") and isinstance(default, tuple)
    def test_writes_one_file_per_page_and_format(self, tmp_path):
        figs = [plt.figure() for _ in range(2)]
        output_dir = tmp_path / "multi_format"
        expected = [
            output_dir / "test_page1.png",
            output_dir / "test_page2.png",
            output_dir / "test_page1.pdf",
            output_dir / "test_page2.pdf",
        ]
        try:
            save_figure_suite(figures=figs, output_dir=output_dir, basename="test", formats=["png", "pdf"])
            assert all(p.exists() for p in expected)
        finally:
            for fig in figs:
                plt.close(fig)


class TestResampleOnsets:
    def test_empty_input_returns_empty(self):
        assert resample_onsets(np.array([])).size == 0

    def test_downsamples_without_replacement(self):
        onsets = np.arange(200.0)
        out = resample_onsets(onsets, target_n=50, random_state=0)
        assert len(out) == 50
        assert len(np.unique(out)) == 50  # no replacement when oversupplied

    def test_upsamples_with_replacement(self):
        onsets = np.array([1.0, 2.0, 3.0])
        out = resample_onsets(onsets, target_n=10, random_state=0)
        assert len(out) == 10
        assert set(out.tolist()) <= {1.0, 2.0, 3.0}

    def test_deterministic_given_seed(self):
        onsets = np.arange(50.0)
        a = resample_onsets(onsets, target_n=20, random_state=7)
        b = resample_onsets(onsets, target_n=20, random_state=7)
        assert np.array_equal(a, b)

    def test_accepts_python_list_onsets(self):
        out = resample_onsets([1.0, 2.0, 3.0, 4.0], target_n=3, rng=0)
        assert isinstance(out, np.ndarray) and out.shape == (3,)

    @pytest.mark.parametrize("bad_n", [0, -5, True, False, 2.5, "3"])
    def test_invalid_target_n_raises(self, bad_n):
        with pytest.raises(ValueError, match="target_n"):
            resample_onsets(np.array([1.0, 2.0]), target_n=bad_n, rng=0)


class TestRasterPsth:
    def test_empty_onsets_give_an_undefined_curve(self):
        """INTENTIONAL BREAK (0.2.4): zero trials returned a zero PSTH, which reads as a silent unit."""
        centers, mean, sem = raster_psth(np.array([]), np.array([]), (-100, 100), bin_ms=10.0)
        assert np.all(np.isnan(mean))
        assert np.all(np.isnan(sem))
        assert len(centers) == len(mean)

    def test_known_rate_recovered(self):
        # 2 trials, each with a spike exactly 20ms after onset -> counted in one bin.
        onsets = np.array([0.0, 1.0])
        st = np.array([0.02, 1.02])
        centers, mean, sem = raster_psth(st, onsets, (0, 100), bin_ms=10.0)
        assert mean.sum() > 0
        peak_bin = np.argmax(mean)
        assert abs(centers[peak_bin] - 25.0) < 15.0

    def test_a_nan_onset_is_refused_not_a_zero_trial(self):
        """A NaN onset selected no spike and joined the mean as a zero-rate trial."""
        st = np.array([0.01, 0.02])
        with pytest.raises(ValueError, match=r"raster_psth: onsets\[1\] is nan"):
            raster_psth(st, np.array([0.0, np.nan]), (0, 100), bin_ms=50.0)
        _, mean, _ = raster_psth(st, np.array([0.0, 1.0]), (0, 100), bin_ms=50.0)
        assert mean[0] == pytest.approx(20.0)  # 2 spikes in 50 ms, averaged over 2 trials

    STEADY_1KHZ = np.arange(0.0005, 3.0, 0.001)  # one spike per ms, off the bin edges

    def test_a_window_of_partial_bins_is_refused_with_the_nearest_valid_windows(self):
        """A 705 ms span at 10 ms bins made a last bin holding 5 ms of spikes divided by
        10 ms: a steady 1000 Hz train read 500 Hz there."""
        with pytest.raises(ValueError, match=r"win_ms=\(-200, 500\) or win_ms=\(-200, 510\)"):
            raster_psth(self.STEADY_1KHZ, np.array([1.0, 1.5]), (-200.0, 505.0), bin_ms=10.0)

    def test_a_window_of_whole_bins_reads_the_steady_rate_in_every_bin(self):
        centers, mean, _ = raster_psth(self.STEADY_1KHZ, np.array([1.0, 1.5]), (-200.0, 500.0), 10.0)
        assert centers.size == 70 and centers[-1] == pytest.approx(495.0)
        assert np.allclose(mean, 1000.0)
        # 0.3 / 0.1 is 2.9999999999999996 in floating point, and is still three whole bins.
        assert raster_psth(self.STEADY_1KHZ, np.array([1.0]), (0.0, 0.3), 0.1)[0].size == 3

    def test_a_list_or_unsorted_train_gives_the_sorted_array_result(self):
        """A list `st` raised TypeError from the comparison mask; an unsorted train with a
        repeated spike must still count every spike in each window."""
        onsets = np.array([1.0, 2.0])
        st = [2.35, 1.02, 0.93, 1.31, 2.07, 2.07, 1.93, 1.01, 0.5]
        want = raster_psth(np.sort(np.array(st)), onsets, (-100.0, 300.0), 50.0)
        for got in (raster_psth(st, onsets, (-100.0, 300.0), 50.0),
                    raster_psth(np.array(st), onsets, (-100.0, 300.0), 50.0)):
            for g, w in zip(got, want):
                np.testing.assert_array_equal(g, w)
        # Three spikes per trial, at -70, +10, +20 ms and at -70, +70, +70 ms; 20 Hz is one
        # spike per 50 ms bin averaged over the two trials.
        np.testing.assert_array_equal(want[1], [20.0, 0.0, 20.0, 20.0, 0.0, 0.0, 0.0, 0.0])

    def test_the_window_is_start_inclusive_and_end_exclusive(self):
        """Edges exactly representable in binary: 1.0 - 0.25 and 1.0 + 0.5. The spike at the
        start counts in the first bin; the spike at the end is outside the window."""
        _, mean, _ = raster_psth([0.75, 1.5], np.array([1.0]), (-250.0, 500.0), 250.0)
        np.testing.assert_array_equal(mean, [4.0, 0.0, 0.0])

    def test_a_spike_selected_at_the_window_start_is_counted_despite_ms_rounding(self):
        """1.001 s is exactly 1.001 s after onset 0, so it is selected for a window starting at
        1001 ms, but 1.001 * 1000 is 1000.9999999999999, below the first edge, and the
        histogram dropped it. A spike whose time minus the onset is below the start is not
        selected: 1.9 s is -0.10000000000000009 s from onset 2.0 s."""
        spike, onset = 1.001, 0.0
        assert spike - onset == 1.001 and (spike - onset) * 1000.0 < 1001.0  # the fixture rounds
        _, mean, _ = raster_psth(np.array([spike]), np.array([onset]), (1001.0, 1101.0), 10.0)
        expected = np.zeros(10)
        expected[0] = 100.0  # one spike in a 10 ms bin over one trial
        np.testing.assert_array_equal(mean, expected)
        assert 1.9 - 2.0 < -0.1
        _, mean, _ = raster_psth(np.array([1.9]), np.array([2.0]), (-100.0, 100.0), 10.0)
        np.testing.assert_array_equal(mean, np.zeros(20))

    def test_label_center_is_default_and_bit_identical(self):
        st = np.array([0.92, 1.01, 1.06, 1.98, 2.04])
        onsets = np.array([1.0, 2.0])
        out_def = raster_psth(st, onsets, (-100.0, 100.0), bin_ms=50.0)
        out_ctr = raster_psth(st, onsets, (-100.0, 100.0), bin_ms=50.0, label="center")
        for a, b in zip(out_def, out_ctr):
            np.testing.assert_array_equal(a, b)

    def test_label_right_shifts_labels_and_puts_t0_in_bin_zero(self):
        # Interior spikes (-75 ms, +25 ms) stay in same bins; t == 0 lands in bin labelled 0.
        st = np.array([0.925, 1.0, 1.025])
        onsets = np.array([1.0])
        t_ctr, m_ctr, _ = raster_psth(st, onsets, (-100.0, 100.0), bin_ms=50.0, label="center")
        t_rgt, m_rgt, _ = raster_psth(st, onsets, (-100.0, 100.0), bin_ms=50.0, label="right")
        np.testing.assert_allclose(t_rgt - t_ctr, 25.0, rtol=1e-12, atol=0.0)
        assert m_ctr[0] == m_rgt[0] == 20.0
        assert m_ctr[2] == 40.0 and m_rgt[2] == 20.0
        idx_zero = int(np.argmin(np.abs(t_rgt)))
        assert t_rgt[idx_zero] == 0.0
        assert m_rgt[idx_zero] == 20.0

    def test_invalid_label_raises(self):
        with pytest.raises(ValueError, match="raster_psth"):
            raster_psth(np.array([1.0]), np.array([1.0]), (-100.0, 100.0), bin_ms=50.0, label="left")
