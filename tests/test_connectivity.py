"""Unit tests for jnwb.connectivity -- functional connectivity estimators.

Covers the public-import surface plus one smoke test per estimator. Deeper behavioral coverage
may live in downstream project test suites that call the same jnwb functions.
"""
from __future__ import annotations

import inspect
import warnings

import numpy as np
import pytest
from scipy import stats

import jnwb

from jnwb.connectivity import (
    spike_mutual_information,
    network_topology,
    DirectedResult,
    as_trials,
    bin_spikes,
    granger,
    granger_spectral,
    phase_slope_index,
    transfer_entropy,
    directed_connectivity,
    directed_network,
)


class TestSpikeMutualInformation:
    def test_identical_spike_trains_have_positive_mi(self):
        rng = np.random.default_rng(0)
        spikes = np.sort(rng.uniform(0, 5, 200))
        mi = spike_mutual_information(spikes, spikes, time_window_s=(0.0, 5.0), bin_ms=10.0)
        assert mi > 0

    def test_each_estimator_of_spike_mutual_information_is_finite_and_nonnegative(self):
        rng = np.random.default_rng(1)
        s1 = np.sort(rng.uniform(0, 5, 100))
        s2 = np.sort(rng.uniform(0, 5, 100))
        for estimator in ("binary_occupancy", "spike_count"):
            mi = spike_mutual_information(s1, s2, time_window_s=(0.0, 5.0), estimator=estimator)
            assert np.isfinite(mi) and mi >= 0.0


class TestNetworkTopology:
    def test_thresholds_and_counts_edges(self):
        adj = np.array([[0.0, 0.5, 0.0], [0.5, 0.0, 0.0], [0.0, 0.0, 0.0]])
        result = network_topology(adj, threshold=0.3)
        assert result["n_edges"] == 2

    def test_a_complex_matrix_is_refused_rather_than_cast_to_its_real_part(self):
        """A purely imaginary coupling of 0.5 cast to float is 0: no edge, only a warning."""
        adj = np.array([[0.0, 0.5j], [0.5j, 0.0]])
        with pytest.raises(TypeError, match="complex"):
            network_topology(adj, threshold=0.3)
        assert network_topology(np.abs(adj), threshold=0.3)["n_edges"] == 2


class TestAsTrials:
    def test_normalizes_1d_2d_and_list_input(self):
        assert as_trials(np.arange(10.0)).shape == (1, 10)
        assert as_trials(np.zeros((4, 100))).shape == (4, 100)
        assert as_trials([np.arange(10.0), np.arange(8.0)]).shape == (2, 8)


class TestBinSpikes:
    def test_returns_trials_by_bins_shape(self):
        spike_times = [np.array([0.1, 0.2, 0.35]), np.array([0.05, 0.4])]
        counts = bin_spikes(spike_times, window=(0.0, 0.5), bin_ms=100.0)
        assert counts.shape == (2, 5)

    def test_temporal_coordinates_and_bin_centers(self):
        spike_times = [np.array([0.1, 0.25])]
        counts, centers = bin_spikes(
            spike_times, window=(0.0, 0.5), bin_ms=100.0, return_centers=True
        )
        assert counts.shape == (1, 5)
        # Bins: [0, 0.1), [0.1, 0.2), [0.2, 0.3), [0.3, 0.4), [0.4, 0.5)
        # Centers: 0.05, 0.15, 0.25, 0.35, 0.45
        expected_centers = np.array([0.05, 0.15, 0.25, 0.35, 0.45])
        np.testing.assert_allclose(centers, expected_centers, rtol=1e-12)

    def test_right_open_boundary_contract(self):
        # Window: [0.0, 0.3) with 100ms bins -> 3 bins: [0, 0.1), [0.1, 0.2), [0.2, 0.3)
        # Spikes:
        # -0.01: outside left (< t0) -> excluded
        #  0.00: exactly on t0 -> bin 0
        #  0.10: exactly on edge 1 -> bin 1 (not bin 0)
        #  0.29: strictly inside bin 2 -> bin 2
        #  0.30: exactly on t1 -> excluded (right-open boundary contract)
        #  0.35: outside right (> t1) -> excluded
        spikes = np.array([-0.01, 0.0, 0.10, 0.29, 0.30, 0.35])

        # Test case 1: per-trial list
        counts_list = bin_spikes([spikes], window=(0.0, 0.3), bin_ms=100.0)
        np.testing.assert_array_equal(counts_list, [[1.0, 1.0, 1.0]])

        # Test case 2: continuous spikes with trial_starts = [0.0]
        counts_trial = bin_spikes(
            spikes, window=(0.0, 0.3), bin_ms=100.0, trial_starts=[0.0]
        )
        np.testing.assert_array_equal(counts_trial, [[1.0, 1.0, 1.0]])

        # Test case 3: continuous spikes with non-zero trial_start, interior points
        interior_spikes = np.array([5.05, 5.15, 5.25])
        counts_offset = bin_spikes(
            interior_spikes, window=(0.0, 0.3), bin_ms=100.0, trial_starts=[5.0]
        )
        np.testing.assert_array_equal(counts_offset, [[1.0, 1.0, 1.0]])

    def test_output_rate_scaling(self):
        # 2 spikes in bin 0 (width = 0.05s = 50ms) -> rate = 2 / 0.05 = 40.0 Hz
        spikes = [np.array([0.01, 0.02])]
        rates = bin_spikes(spikes, window=(0.0, 0.2), bin_ms=50.0, output="rate")
        assert rates.shape == (1, 4)
        assert rates[0, 0] == pytest.approx(40.0)
        assert rates[0, 1] == pytest.approx(0.0)

    def test_input_validation(self):
        with pytest.raises(ValueError, match="output must be 'count' or 'rate'"):
            bin_spikes([np.array([0.1])], window=(0.0, 0.5), output="invalid")
        with pytest.raises(ValueError, match="window_s must satisfy end > start"):
            bin_spikes([np.array([0.1])], window=(0.5, 0.5))
        with pytest.raises(ValueError, match="yields 1 bins; need >= 2"):
            bin_spikes([np.array([0.1])], window=(0.0, 0.1), bin_size_ms=100.0)

    def test_a_nan_trial_start_is_refused_not_an_all_zero_trial(self):
        # The NaN start made every spike of its trial NaN after the subtraction, so the trial
        # counted zero spikes and no error was raised.
        spikes = np.array([0.05, 0.15, 0.25, 0.35])
        with pytest.raises(ValueError, match=r"bin_spikes: trial_starts\[1\] is nan"):
            bin_spikes(spikes, window_s=(0.0, 0.2), bin_size_ms=100.0,
                       trial_starts=[0.0, np.nan])
        counts = bin_spikes(spikes, window_s=(0.0, 0.2), bin_ms=100.0,
                            trial_starts=[0.0, 0.2])
        assert counts.shape == (2, 2) and counts.sum() == 4

    STEADY_1KHZ = np.arange(0.0005, 3.0, 0.001)  # one spike per ms, off the bin edges

    def test_a_steady_train_reads_its_rate_in_every_bin_of_a_whole_bin_window(self):
        # 0.3 / 0.01 is 29.999999999999996 in floating point, and is still 30 whole bins.
        rates = bin_spikes(self.STEADY_1KHZ, window_s=(0.0, 0.3), bin_ms=10.0, output="rate")
        assert rates.shape == (1, 30)
        np.testing.assert_allclose(rates, 1000.0)
        # An absolute window hours into a recording carries rounding beyond 1e-9 bins:
        # this span is 99.99999999854481 bins in floating point.
        far = bin_spikes(10000.0 + self.STEADY_1KHZ, window_s=(10000.003, 10000.103),
                         bin_ms=1.0, output="rate")
        assert far.shape == (1, 100)
        np.testing.assert_allclose(far, 1000.0)

    @pytest.mark.parametrize("end", [0.305, 0.304])
    def test_a_window_that_is_not_whole_bins_is_refused(self, end):
        """Rounded up, the last bin held part of its width and read low as a rate; rounded
        down, the spikes between the last edge and the window end were dropped."""
        with pytest.raises(ValueError, match=r"window_s=\(0, 0\.3\) or window_s=\(0, 0\.31\)"):
            bin_spikes(self.STEADY_1KHZ, window_s=(0.0, end), bin_size_ms=10.0, output="rate")
        with pytest.raises(ValueError, match=r"window_s=\(-0\.1, 0\.2\) or window_s=\(-0\.1, 0\.21\)"):
            bin_spikes(self.STEADY_1KHZ, window_s=(-0.1, end - 0.1), bin_size_ms=10.0,
                       trial_starts=[1.0, 2.0])

    def test_mutual_information_refuses_at_its_own_boundary(self):
        s = np.sort(np.random.default_rng(0).uniform(0.0, 1.0, 50))
        with pytest.raises(ValueError, match=r"spike_mutual_information: time_window_s="):
            spike_mutual_information(s, s, time_window_s=(0.0, 1.0), bin_size_ms=35.0)

    def test_mutual_information_bins_a_boundary_spike_as_bin_spikes_does(self):
        """A spike on the window end is outside the right-open window, so these two trains
        occupy the same bins. A last bin closed on the right counted it and lowered the MI."""
        a = np.array([0.05, 0.15, 0.5])
        b = np.array([0.05, 0.15])
        mi = spike_mutual_information(a, b, time_window_s=(0.0, 0.5), bin_ms=100.0)
        assert mi == pytest.approx(
            spike_mutual_information(b, b, time_window_s=(0.0, 0.5), bin_ms=100.0))


class TestGranger:
    def test_x_leads_y_gives_positive_net(self):
        rng = np.random.default_rng(3)
        n_trials, n_times = 20, 300
        x = rng.standard_normal((n_trials, n_times))
        y = np.zeros_like(x)
        y[:, 1:] = 0.7 * x[:, :-1] + 0.2 * rng.standard_normal((n_trials, n_times - 1))
        result = granger(x, y, order=3, signal_class="lfp")
        assert isinstance(result, DirectedResult)
        assert result.x_to_y > result.y_to_x

    def test_malformed_aic_structure_warns_instead_of_silent_fallback(self):
        from unittest.mock import patch
        from jnwb.jrsa import _granger

        class _BadModel:
            @property
            def aic(self):
                raise AttributeError("no aic on mock statsmodels result")

        fake_res = {
            1: ({"ssr_ftest": (1.0, 0.05, 2.0)}, (None, _BadModel(), None)),
        }
        x = np.linspace(0, 1, 50)
        y = np.roll(x, 1)
        with patch("statsmodels.tsa.stattools.grangercausalitytests", return_value=fake_res):
            with pytest.warns(UserWarning, match="Granger AIC extraction failed"):
                _granger(x, y, max_lag=1)

    def test_granger_surrogate_fast_receives_tgt_not_src(self):
        """F6: _granger_surrogate_fast must pass tgt (not src) in the tgt slot."""
        from jnwb.connectivity import _granger as _g_mod

        sig = inspect.signature(_g_mod._granger_surrogate_fast)
        assert "tgt" in sig.parameters

    def test_jrsa_granger_common_sample_aic_and_metadata(self):
        """F10: jrsa granger_ssr_ftest refits lags on common n_eff samples and records best_lag/df_num."""
        rng = np.random.default_rng(404)
        x = rng.normal(size=120)
        y = np.zeros_like(x)
        y[2:] = 0.8 * x[:-2] + 0.1 * rng.normal(size=118)
        res = jnwb.jrsa(y, x, metric="granger_ssr_ftest", max_lag=4, stats=False)
        assert "best_lag" in res.execution
        assert "df_num" in res.execution
        assert res.execution["best_lag"] == res.execution["df_num"]
        assert 1 <= res.execution["best_lag"] <= 4

    def test_jrsa_transfer_entropy_warns_when_samples_below_bins_cubed(self):
        """F16: plug-in 3D histogram TE warns when N < bins^3."""
        rng = np.random.default_rng(505)
        x = rng.normal(size=80)
        y = rng.normal(size=80)
        with pytest.warns(UserWarning, match="bins\\^3"):
            jnwb.jrsa(x, y, metric="transfer_entropy_histogram_nats", bins=10, stats=False)

    def test_spike_trains_csr_and_bin_spikes_compact_dtype(self):
        """F17 (JNWB-033): SpikeTrainsCSR matches bin_spikes bit-for-bit and checks integer dtype overflow."""
        from jnwb import SpikeTrainsCSR

        rng = np.random.default_rng(3301)
        trains = [np.sort(rng.uniform(0.0, 10.0, size=150)) for _ in range(5)]
        onsets = np.array([1.0, 3.5, 6.0, 8.0])
        csr = SpikeTrainsCSR.from_trains(trains, unit_ids=np.arange(10, 15))
        assert csr.n_units == 5
        assert not csr.spike_times.flags.writeable
        assert not csr.indptr.flags.writeable

        win_counts = csr.window_counts(onsets, -0.2, 0.5, dtype=np.int32)
        assert win_counts.dtype == np.int32
        assert win_counts.shape == (5, 4)

        binned = csr.bin_counts(onsets, (-0.2, 0.4), bin_ms=50.0, dtype=np.uint16)
        assert binned.dtype == np.uint16
        assert binned.shape == (5, 4, 12)
        for u_i, tr in enumerate(trains):
            ref = jnwb.bin_spikes(tr, (-0.2, 0.4), bin_ms=50.0, trial_starts=onsets, output="count")
            np.testing.assert_array_equal(binned[u_i], ref.astype(np.uint16))

        c_i32 = jnwb.bin_spikes(trains[0], (-0.2, 0.4), bin_ms=50.0, trial_starts=onsets, output="count", dtype=np.int32)
        assert c_i32.dtype == np.int32
        with pytest.raises(ValueError, match="dtype"):
            jnwb.bin_spikes(trains[0], (-0.2, 0.4), bin_ms=50.0, trial_starts=onsets, output="rate", dtype=np.int32)

        dense_train = np.full(300, 1.05)
        with pytest.raises(OverflowError, match="uint8"):
            jnwb.bin_spikes(dense_train, (1.0, 1.2), bin_ms=100.0, output="count", dtype=np.uint8)

    def test_spike_trains_csr_from_nwb_bulk_read_parity(self, tmp_path):
        """F17: SpikeTrainsCSR.from_nwb bulk-reads units/spike_times matching from_trains."""
        import datetime
        import pynwb
        from jnwb import SpikeTrainsCSR

        nwb = pynwb.NWBFile(
            session_description="csr",
            identifier="csr-1",
            session_start_time=datetime.datetime(2026, 5, 4, tzinfo=datetime.timezone.utc),
        )
        trains = [np.array([0.5, 0.1, 1.2]), np.array([0.8, 1.4])]
        for tr in trains:
            nwb.add_unit(spike_times=tr)
        p = tmp_path / "units_csr.nwb"
        with pynwb.NWBHDF5IO(str(p), "w") as io:
            io.write(nwb)

        csr_nwb = SpikeTrainsCSR.from_nwb(p)
        csr_mem = SpikeTrainsCSR.from_trains(trains)
        np.testing.assert_array_equal(csr_nwb.spike_times, csr_mem.spike_times)
        np.testing.assert_array_equal(csr_nwb.indptr, csr_mem.indptr)

    def test_spike_trains_csr_refuses_corrupt_inputs_and_missing_units(self, tmp_path):
        """21-00: SpikeTrainsCSR refuses non-finite spikes, missing unit_ids, bad ragged indices, and invalid windows."""
        import datetime
        import h5py
        import pynwb
        from jnwb import SpikeTrainsCSR, UnitNotFoundError

        with pytest.raises(ValueError, match="non-finite"):
            SpikeTrainsCSR.from_trains([np.array([0.1, np.nan, 0.3])])

        csr = SpikeTrainsCSR.from_trains([np.array([0.1, 0.2, 0.3])])
        with pytest.raises(ValueError, match="stop_s"):
            csr.window_counts(np.array([0.5]), 0.2, 0.0)
        with pytest.raises(ValueError, match="non-finite"):
            csr.window_counts(np.array([0.5]), np.nan, 0.2)

        nwb = pynwb.NWBFile(
            session_description="csr-err",
            identifier="csr-err-1",
            session_start_time=datetime.datetime(2026, 5, 4, tzinfo=datetime.timezone.utc),
        )
        nwb.add_unit(spike_times=np.array([0.1, 0.5]))
        nwb.add_unit(spike_times=np.array([0.2, 0.8]))
        p = tmp_path / "units_bad.nwb"
        with pynwb.NWBHDF5IO(str(p), "w") as io:
            io.write(nwb)
        with pytest.raises(UnitNotFoundError):
            SpikeTrainsCSR.from_nwb(p, unit_ids=[999])

        with h5py.File(p, "r+") as f:
            f["units/spike_times_index"][:] = np.array([3, 1], dtype=np.int64)
        with pytest.raises(ValueError, match="spike_times_index"):
            SpikeTrainsCSR.from_nwb(p)

    def test_granger_null_non_negative_ml_variance(self):
        """Granger causality using ML residual variance RSS/N is non-negative under plain OLS."""
        rng = np.random.default_rng(42)
        # 10 independent noise trials under true null
        x = rng.standard_normal((10, 500))
        y = rng.standard_normal((10, 500))

        result = granger(x, y, order=3, n_surrogates=0, ridge=0.0, signal_class="lfp")
        assert result.x_to_y >= 0.0, f"Expected non-negative GC under plain OLS, got {result.x_to_y}"
        assert result.y_to_x >= 0.0, f"Expected non-negative GC under plain OLS, got {result.y_to_x}"
        assert result.x_to_y == pytest.approx(0.0, abs=0.01)
        assert result.y_to_x == pytest.approx(0.0, abs=0.01)

    @staticmethod
    def _var3(seed, n_trials, n_times):
        """y depends on x at lags 1 and 3 and on its own lag 1: a VAR of order 3."""
        rng = np.random.default_rng(seed)
        burn = 100
        x = rng.standard_normal((n_trials, n_times + burn))
        e = rng.standard_normal(x.shape)
        y = np.zeros_like(x)
        for t in range(3, n_times + burn):
            y[:, t] = 0.3 * y[:, t - 1] + 0.4 * x[:, t - 1] + 0.5 * x[:, t - 3] + e[:, t]
        return x[:, burn:], y[:, burn:]

    @pytest.mark.parametrize("n_z", [0, 1, 2])
    @pytest.mark.parametrize("criterion", ["aic", "bic"])
    def test_order_criteria_are_the_ml_likelihood_on_one_trimmed_sample(self, criterion, n_z):
        """Order selection scores every candidate on the rows left after trimming the largest
        candidate, with the ML variance RSS/N. statsmodels' OLS `aic`/`bic` are -2 log L plus
        the penalty, with log L at the ML variance; on one sample they differ from the
        criterion only by a constant, so differences across orders must agree. Conditioning
        series enter both the regressors and the parameter count."""
        import statsmodels.api as sm

        from jnwb.connectivity import _granger_order_criteria

        x, y = self._var3(11, 3, 120)
        z_rng = np.random.default_rng(12)
        zs = []
        for _ in range(n_z):
            z = z_rng.standard_normal(x.shape)
            z[:, 1:] += 0.5 * y[:, :-1]  # informative about y's past, so it moves the fit
            zs.append(z)
        max_order = 6
        got = _granger_order_criteria(x, y, zs, max_order, 0.0, criterion)

        want = []
        for p in range(1, max_order + 1):
            rows, target = [], []
            for tr in range(x.shape[0]):
                for t in range(max_order, x.shape[1]):
                    row = [y[tr, t - j] for j in range(1, p + 1)]
                    row += [x[tr, t - j] for j in range(1, p + 1)]
                    for z in zs:
                        row += [z[tr, t - j] for j in range(1, p + 1)]
                    rows.append(row)
                    target.append(y[tr, t])
            fit = sm.OLS(np.asarray(target), sm.add_constant(np.asarray(rows))).fit()
            want.append(getattr(fit, criterion))
        want = np.asarray(want)
        np.testing.assert_allclose(got - got[0], want - want[0], rtol=0, atol=1e-8)

    def test_auto_order_recovers_a_known_var_order(self):
        x, y = self._var3(5, 10, 400)
        result = granger(x, y, order="auto", criterion="bic", max_lag=8, signal_class="lfp")
        assert result.params["order_x_to_y"] == 3

    def test_conditioning_on_a_common_driver_removes_a_spurious_lead(self):
        """z drives x at lag 1 and y at lag 2, and x has no influence on y. Without z, the
        past of x predicts y because it carries the past of z; with z in both models, the
        x-to-y temporal-lag asymmetry disappears."""
        rng = np.random.default_rng(8)
        n_trials, n_times = 10, 400
        z = rng.standard_normal((n_trials, n_times))
        x = np.zeros_like(z)
        y = np.zeros_like(z)
        x[:, 1:] = 0.8 * z[:, :-1]
        y[:, 2:] = 0.8 * z[:, :-2]
        x += 0.5 * rng.standard_normal(x.shape)
        y += 0.5 * rng.standard_normal(y.shape)

        without = granger(x, y, order=3, signal_class="lfp")
        with_z = granger(x, y, order=3, Z=z, signal_class="lfp")

        assert without.p_x_to_y < 1e-10
        assert without.x_to_y > 0.1
        assert with_z.p_x_to_y > 0.01
        assert with_z.x_to_y < 0.01
        assert with_z.params["n_conditioning"] == 1

    def test_the_effective_order_cap_is_recorded_and_warned(self):
        """A 200-sample record caps `order='auto'` at 12 however large `max_lag` is: the
        stacked lag design needs eight rows per lag coefficient. The cap used to be silent,
        so a coupling at lag 15 was missed with `ok_for_interpretation` True."""
        rng = np.random.default_rng(4)
        x = rng.standard_normal(200)
        y = np.zeros(200)
        y[15:] = 0.6 * x[:-15] + 0.4 * rng.standard_normal(185)
        result = granger(x, y, order="auto", max_lag=20, signal_class="lfp")
        assert result.params["order_cap"] == 12
        assert result.params["max_lag"] == 20
        assert "order_selection_capped_at_12" in result.diagnostics["warnings"], (
            "the truncated search is named, not passed silently"
        )
        assert result.diagnostics["ok_for_interpretation"] is False

    def test_no_cap_warning_while_max_lag_is_reachable(self):
        """The warning names a search truncated below `max_lag`, not a ceiling the selected
        order reached while `max_lag` was still in reach."""
        rng = np.random.default_rng(4)
        x = rng.standard_normal(1000)
        y = np.zeros(1000)
        y[1:] = 0.6 * x[:-1] + 0.4 * rng.standard_normal(999)
        result = granger(x, y, order="auto", max_lag=10, signal_class="lfp")
        assert result.params["order_cap"] == 10
        assert not any("capped" in w for w in result.diagnostics["warnings"])

    @pytest.mark.parametrize("max_lag", [0, -3])
    def test_max_lag_below_one_raises(self, max_lag):
        rng = np.random.default_rng(0)
        with pytest.raises(ValueError, match="max_lag"):
            granger(
                rng.standard_normal(100),
                rng.standard_normal(100),
                order="auto",
                max_lag=max_lag,
            )


class TestRowCodes:
    """The row codes behind transfer entropy's joint states number distinct rows in
    lexicographic order, the numbering `np.unique(axis=0)` gives."""

    @staticmethod
    def _reference(cols):
        return np.unique(np.column_stack(cols), axis=0, return_inverse=True)[1].ravel()

    def test_codes_equal_the_row_wise_unique_numbering(self):
        from jnwb.connectivity import _codes

        rng = np.random.default_rng(0)
        for _ in range(20):
            n_cols = int(rng.integers(2, 6))
            cols = [rng.integers(-3, int(rng.integers(1, 9)), size=3000) for _ in range(n_cols)]
            np.testing.assert_array_equal(_codes(cols), self._reference(cols))

    def test_codes_are_exact_when_the_radix_product_overflows_int64(self):
        from jnwb.connectivity import _codes

        rng = np.random.default_rng(1)
        wide = [rng.integers(0, 2**40, size=500, dtype=np.int64) for _ in range(2)]
        wide[0][:250] = wide[0][250:]  # repeated prefixes, so the second column orders them
        np.testing.assert_array_equal(_codes(wide), self._reference(wide))

    @pytest.mark.parametrize("dtype", [np.int8, np.int16])
    def test_codes_are_exact_for_narrow_signed_dtypes(self, dtype):
        """The shift to zero must not wrap: int8 100 - (-100) is 200, outside int8."""
        from jnwb.connectivity import _codes

        info = np.iinfo(dtype)
        cols = [np.array([-100, 100, 0, -100, 100], dtype=dtype),
                np.array([0, 1, 0, 1, 0], dtype=dtype)]
        np.testing.assert_array_equal(_codes(cols), self._reference(cols))
        rng = np.random.default_rng(2)
        cols = [rng.integers(info.min, info.max, size=2000, endpoint=True).astype(dtype)
                for _ in range(3)]
        np.testing.assert_array_equal(_codes(cols), self._reference(cols))

    def test_codes_are_exact_for_small_ranges_at_large_offsets(self):
        """Values near 2**61 (and 2**63 unsigned) with a range of four. Without the shift to
        zero, the key is the correct key plus a constant modulo 2**64; these offsets put that
        constant 11 below 2**63, so the keys would cross the int64 boundary and reorder."""
        from jnwb.connectivity import _codes

        rng = np.random.default_rng(3)
        for bases, dtype in (([2**61 - 1, 2**61, 5], np.int64),
                             ([2**63 + 2**61 - 1, 2**63 + 2**61, 5], np.uint64)):
            cols = [np.asarray(b, dtype=dtype) + rng.integers(0, 4, size=1000).astype(dtype)
                    for b in bases]
            np.testing.assert_array_equal(_codes(cols), self._reference(cols))



class TestPhaseSlopeIndex:
    def test_antisymmetric_under_swap(self):
        rng = np.random.default_rng(4)
        t = np.arange(0, 2, 1.0 / 1000.0)
        x = np.sin(2 * np.pi * 20 * t) + 0.1 * rng.standard_normal(len(t))
        lag_samples = 5
        y = np.roll(x, lag_samples)
        fwd = phase_slope_index(x, y, fs=1000.0, bands_hz=(14, 30), nperseg=256, signal_class="lfp")
        rev = phase_slope_index(y, x, fs=1000.0, bands_hz=(14, 30), nperseg=256, signal_class="lfp")
        assert fwd.net == pytest.approx(-rev.net, abs=1e-9)

    @pytest.mark.parametrize("noverlap", [256, 300, -1])
    def test_an_overlap_outside_the_segment_is_refused(self, noverlap):
        x = np.random.default_rng(5).standard_normal(2000)
        with pytest.raises(ValueError, match="noverlap must be in"):
            phase_slope_index(x, np.roll(x, 3), fs=1000.0, bands=(14, 30), nperseg=256,
                              noverlap=noverlap)

    def test_an_nperseg_longer_than_the_trial_is_refused(self):
        """A longer segment used to be shortened to the trial without a word; compute_psd
        refuses it. The trial's own length is still allowed."""
        x = np.random.default_rng(6).standard_normal(500)
        y = np.roll(x, 3)
        with pytest.raises(ValueError, match="nperseg must be at most the 500 samples"):
            phase_slope_index(x, y, fs=1000.0, bands=(14, 30), nperseg=501, jackknife=False)
        res = phase_slope_index(x, y, fs=1000.0, bands_hz=(14, 30), nperseg=500, jackknife=False, signal_class="lfp")
        assert res.params["nperseg"] == 500

    def test_multiband_psi_omnibus_pvalue(self):
        """Multi-band PSI computes omnibus top-level p-value rather than extracting first band."""
        from scipy import signal, stats
        rng = np.random.default_rng(42)
        n = 4000
        # Filtered band-limited signal in gamma (55-75 Hz) with 5 ms delay
        raw = rng.standard_normal(n)
        sos = signal.butter(4, [55.0, 75.0], btype="bandpass", fs=1000.0, output="sos")
        gamma_sig = signal.sosfiltfilt(sos, raw)
        x = gamma_sig + 0.05 * rng.standard_normal(n)
        y = np.roll(gamma_sig, 5) + 0.05 * rng.standard_normal(n)

        # Multi-band: theta (4-8 Hz, pure noise) and gamma (55-75 Hz, strong lead)
        bands = {"theta": (4.0, 8.0), "gamma": (55.0, 75.0)}
        res = phase_slope_index(x, y, fs=1000.0, bands_hz=bands, n_surrogates=0, signal_class="lfp")

        assert res.diagnostics["p_is_omnibus"] is True
        p_theta = float(2 * stats.norm.sf(abs(res.per_band["theta"]["z"])))
        p_gamma = float(2 * stats.norm.sf(abs(res.per_band["gamma"]["z"])))

        # Theta has no lead (p > 0.1), Gamma has massive lead (p < 1e-10)
        assert p_theta > 0.1
        assert p_gamma < 1e-10

        # Top-level p_x_to_y must NOT be equal to the first band (theta) p-value
        assert res.p_x_to_y != pytest.approx(p_theta, abs=1e-4)
        assert res.p_x_to_y < 0.05, f"Omnibus p must be significant, got {res.p_x_to_y}"



class TestTransferEntropy:
    def test_x_drives_y_gives_positive_x_to_y(self):
        rng = np.random.default_rng(5)
        n = 2000
        x = rng.integers(0, 4, n)
        y = np.zeros(n, dtype=int)
        y[1:] = x[:-1]
        result = transfer_entropy(x.astype(float), y.astype(float), k=1, l=1, delay=1,
                                   bins=4, n_surrogates=20, rng=0, signal_class="lfp")
        assert isinstance(result, DirectedResult)
        assert result.x_to_y > 0

    def test_the_symbolic_estimator_is_refused_and_points_to_quantile(self):
        """Two noisy copies of one white source tested significant both ways under
        it. The generic unknown-estimator error also names 'quantile', so the match
        requires the reason as well."""
        x = np.random.default_rng(0).normal(size=(2, 200))
        with pytest.raises(ValueError, match=r"not calibrated under zero-lag mixing.*"
                                             r"estimator='quantile'"):
            transfer_entropy(x[0], x[1], estimator="symbolic", n_surrogates=0)

    def test_an_unknown_bias_correction_is_refused_and_names_the_accepted_values(self):
        """'miller' used to fall through to the plug-in value with no error."""
        x = np.random.default_rng(0).normal(size=(2, 200))
        for bad in ("miller", "MM"):
            with pytest.raises(ValueError, match=r"bias_correction.*'mm'.*None"):
                transfer_entropy(x[0], x[1], bias_correction=bad, n_surrogates=0)


def _zero_lag_pair(n, seed):
    """Two noisy copies of one white source: no directed coupling and no lead."""
    rng = np.random.default_rng(seed)
    s = rng.normal(size=n)
    return s + 0.5 * rng.normal(size=n), s + 0.5 * rng.normal(size=n)


class TestTransferEntropySurrogateComparesPlugInValues:
    """The Miller-Madow term differs between the observed table and a surrogate's, because a
    surrogate removes the zero-lag dependence and occupies more cells. Applied to both, it
    made the test reject two noisy copies of one white source in 0.11 of cases at bins 4 and
    0.37 at bins 8."""

    def test_the_p_does_not_depend_on_the_bias_correction(self):
        x, y = _zero_lag_pair(1000, 0)
        mm = transfer_entropy(x, y, bins=6, n_surrogates=49, rng=3, signal_class="lfp")
        plug = transfer_entropy(x, y, bins=6, n_surrogates=49, rng=3, bias_correction=None, signal_class="lfp")
        # The correction still reaches the estimate, or the identity below is vacuous.
        assert mm.x_to_y != pytest.approx(plug.x_to_y, abs=1e-6)
        assert mm.diagnostics["bias_corrected_x_to_y"] != pytest.approx(
            plug.diagnostics["bias_corrected_x_to_y"], abs=1e-6)
        assert (mm.p_x_to_y, mm.p_y_to_x, mm.p_net) == (plug.p_x_to_y, plug.p_y_to_x, plug.p_net)
        assert mm.diagnostics["surrogates"]["p_statistic"] == "plug_in"

    def test_zero_lag_mixing_at_a_large_state_space_is_not_rejected(self):
        """Pinned seeds: 15 of these 32 p-values fell below 0.05 when the surrogates carried
        the correction; none does now."""
        p = []
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for seed in range(16):
                x, y = _zero_lag_pair(2000, seed)
                res = transfer_entropy(x, y, bins=8, n_surrogates=49, rng=seed, signal_class="lfp")
                p += [res.p_x_to_y, res.p_y_to_x]
        assert sum(v < 0.05 for v in p) <= 2, sorted(p)

    def test_a_directed_coupling_is_still_detected(self):
        rng = np.random.default_rng(1)
        x = rng.normal(size=2000)
        y = np.zeros(2000)
        y[1:] = 0.6 * x[:-1] + rng.normal(size=1999)
        res = transfer_entropy(x, y, n_surrogates=49, rng=0, signal_class="lfp")
        assert res.p_x_to_y < 0.05 and res.p_y_to_x > 0.05


class TestPsiLeadPIsTheJackknife:
    """A shifted or re-paired Y removes every X-Y dependence, so a surrogate p tests coupling:
    under zero-lag mixing it rejected a lead that is not there in 0.46 of cases at nperseg 50."""

    def test_the_lead_p_is_unchanged_by_surrogates_and_the_coupling_p_has_its_own_key(self):
        x, y = _zero_lag_pair(2000, 0)
        plain = phase_slope_index(x, y, fs=1000.0, bands_hz=(5.0, 100.0), nperseg=50, signal_class="lfp")
        both = phase_slope_index(x, y, fs=1000.0, bands_hz=(5.0, 100.0), nperseg=50,
                                 n_surrogates=49, rng=0, signal_class="lfp")
        assert both.p_net == plain.p_net == both.p_x_to_y == both.p_y_to_x
        assert both.diagnostics["p_source"] == "jackknife_z"
        assert plain.diagnostics["p_coupling_surrogate"] is None
        coupling = both.diagnostics["p_coupling_surrogate"]
        assert coupling == both.per_band["band"]["p_surrogate"] and coupling != both.p_net

    def test_a_multi_band_lead_p_is_the_omnibus_jackknife_whether_or_not_surrogates_run(self):
        x, y = _zero_lag_pair(2000, 0)
        bands = {"a": (5.0, 40.0), "b": (45.0, 100.0)}
        plain = phase_slope_index(x, y, fs=1000.0, nperseg=50, bands_hz=bands, signal_class="lfp")
        both = phase_slope_index(x, y, fs=1000.0, nperseg=50, bands_hz=bands,
                                 n_surrogates=49, rng=0, signal_class="lfp")
        assert plain.diagnostics["p_is_omnibus"] and plain.p_net is not None
        assert both.p_net == plain.p_net == both.p_x_to_y == both.p_y_to_x
        assert both.diagnostics["p_source"] == "jackknife_z"
        assert both.diagnostics["p_coupling_surrogate"] is not None
        assert both.p_net != both.diagnostics["p_coupling_surrogate"]

    def test_without_the_jackknife_there_is_no_lead_p(self):
        x, y = _zero_lag_pair(2000, 0)
        res = phase_slope_index(x, y, fs=1000.0, nperseg=50, n_surrogates=49, rng=0,
                                jackknife=False, bands_hz={"a": (5.0, 40.0), "b": (45.0, 100.0)}, signal_class="lfp")
        assert res.p_net is None and res.p_x_to_y is None and res.p_y_to_x is None
        assert res.diagnostics["p_source"] is None
        assert 0.0 < res.diagnostics["p_coupling_surrogate"] <= 1.0

    def test_zero_lag_mixing_is_not_read_as_a_lead(self):
        """Pinned seeds: 9 of these 20 p_net values fell below 0.05 when p_net was the
        surrogate p; none does now."""
        p = []
        for seed in range(20):
            x, y = _zero_lag_pair(2000, seed)
            p.append(phase_slope_index(x, y, fs=1000.0, bands_hz=(5.0, 100.0), nperseg=50,
                                       n_surrogates=49, rng=seed, signal_class="lfp").p_net)
        assert sum(v < 0.05 for v in p) <= 2, sorted(p)


class TestDirectedConnectivityAndNetwork:
    def test_directed_connectivity_dispatches_by_method(self):
        rng = np.random.default_rng(6)
        x = rng.standard_normal((10, 200))
        y = rng.standard_normal((10, 200))
        cases = [("granger", jnwb.granger, {"order": 2}),
                 ("psi", jnwb.phase_slope_index, {"fs": 1000.0, "bands": (14, 30)}),
                 ("te", jnwb.transfer_entropy, {})]
        methods = set()
        for name, direct, kwargs in cases:
            result = directed_connectivity(x, y, method=name, **kwargs)
            expected = direct(x, y, **kwargs)
            assert isinstance(result, DirectedResult)
            assert result.method == expected.method, name
            np.testing.assert_array_equal(result.x_to_y, expected.x_to_y)
            methods.add(result.method)
        assert len(methods) == len(cases), methods

    def test_directed_network_returns_all_pairs(self):
        rng = np.random.default_rng(7)
        signals = {
            "A": rng.standard_normal((5, 100)),
            "B": rng.standard_normal((5, 100)),
            "C": rng.standard_normal((5, 100)),
        }
        result = directed_network(signals, method="granger", order=2, fdr=False, signal_class="lfp")
        assert "labels" in result
        assert set(result["labels"]) == {"A", "B", "C"}

    def test_directed_network_draws_a_generator_once_per_pair_up_front(self):
        """A Generator copied into each worker would replay one stream, so the
        surrogates would depend on n_jobs. Each pair gets an int seed drawn before any
        worker starts, in pair order, and records it."""
        rng = np.random.default_rng(8)
        signals = {k: rng.standard_normal((3, 120)) for k in "ABC"}
        res = directed_network(signals, method="granger", order=1, n_surrogates=5,
                               fdr=False, rng=np.random.default_rng(3), signal_class="lfp")
        recorded = [r.params["surrogate_seed_entropy"] for r in res["results"].values()]
        assert recorded == np.random.default_rng(3).integers(0, 2**63 - 1, size=3).tolist()

    def test_directed_network_refuses_two_different_generators(self):
        """`granger(rng=a, seed=b)` raises; the network must not hide the contradiction by
        drawing its per-pair seeds from one of them."""
        rng = np.random.default_rng(8)
        signals = {k: rng.standard_normal((3, 120)) for k in "AB"}
        with pytest.raises(ValueError, match="Conflicting values provided to directed_network"):
            directed_network(signals, method="granger", order=1, n_surrogates=5,
                             rng=np.random.default_rng(1), seed=np.random.default_rng(2))

    @pytest.mark.parametrize("given, parent", [({"rng": 7}, 7), ({"seed": 7}, 7), ({}, 0)])
    def test_an_int_seed_gives_each_pair_its_own_child_seed(self, given, parent):
        """IB-45: an int seed, the default 0 included, reached every pair
        unchanged, so every pair drew the same surrogate stream."""
        rng = np.random.default_rng(8)
        signals = {k: rng.standard_normal((3, 120)) for k in "ABC"}
        res = directed_network(signals, method="granger", order=1, n_surrogates=5,
                               fdr=False, **given)
        expected = np.random.default_rng(parent).integers(0, 2**63 - 1, size=3).tolist()
        assert list(res["pair_seeds"].values()) == expected
        assert len(set(expected)) == 3
        recorded = [r.params["surrogate_seed_entropy"] for r in res["results"].values()]
        assert recorded == expected

    def test_a_none_seed_records_the_entropy_each_pair_drew(self):
        rng = np.random.default_rng(8)
        signals = {k: rng.standard_normal((3, 120)) for k in "ABC"}
        res = directed_network(signals, method="granger", order=1, n_surrogates=5,
                               fdr=False, rng=None, signal_class="lfp")
        recorded = [r.params["surrogate_seed_entropy"] for r in res["results"].values()]
        assert list(res["pair_seeds"].values()) == recorded and len(set(recorded)) == 3


class TestConditionalDirectedNetwork:
    """Granger conditions each pair on every other node through `Z`; the
    other methods stay pairwise."""

    @staticmethod
    def _chain(n=3000, seed=11):
        """A -> B -> C at one-sample lags and no direct A -> C term."""
        rng = np.random.default_rng(seed)
        a, b, c = rng.normal(size=(3, n))
        for t in range(1, n):
            b[t] += 0.8 * a[t - 1]
            c[t] += 0.8 * b[t - 1]
        return {"A": a, "B": b, "C": c}

    def test_a_chain_has_no_direct_edge_once_conditioned(self):
        signals = self._chain()
        kw = dict(method="granger", order=2, fdr=False)
        pairwise = directed_network(signals, **kw)
        given = directed_network(signals, conditional=True, **kw)
        a, b, c = 0, 1, 2
        assert pairwise["p_matrix"][a, c] < 1e-10, "the indirect path must show pairwise"
        assert given["p_matrix"][a, c] > 0.05
        assert given["p_matrix"][a, b] < 1e-10 and given["p_matrix"][b, c] < 1e-10
        assert given["conditional"] is True and pairwise["conditional"] is False
        assert given["results"][("A", "C")].params["n_conditioning"] == 1
        assert pairwise["results"][("A", "C")].params["n_conditioning"] == 0

    @pytest.mark.parametrize("method", ["psi", "te", "granger_spectral"])
    def test_other_methods_stay_pairwise(self, method):
        with pytest.raises(ValueError, match="conditions Granger only"):
            directed_network(self._chain(n=200), method=method, conditional=True, fs=1000.0)

    def test_z_and_conditional_together_are_refused(self):
        signals = self._chain(n=200)
        with pytest.raises(ValueError, match="do not pass Z as well"):
            directed_network(signals, conditional=True, Z=signals["A"], order=1)


class TestFewTrialSurrogates:
    """Below 7 trials the surrogates circularly shift each trial instead of re-pairing
    trials: 3 trials admit 2 derangements, so the re-pairing null held two values and
    independent noise tested significant at 0.05 in 30 of 80 p-values here (bc04a791)."""

    def test_independent_noise_at_three_trials_rejects_near_alpha(self):
        ps = []
        for rep in range(40):
            g = np.random.default_rng(rep)
            x, y = g.normal(size=(3, 200)), g.normal(size=(3, 200))
            res = granger(x, y, order=1, n_surrogates=19, rng=rep, signal_class="lfp")
            ps += [res.p_x_to_y, res.p_y_to_x]
        assert np.mean(np.asarray(ps) <= 0.05) <= 0.08

    @pytest.mark.parametrize("n_trials,scheme", [(6, "circular_shift"), (7, "trial_permutation")])
    def test_every_surrogate_consumer_records_the_scheme(self, n_trials, scheme):
        g = np.random.default_rng(0)
        x, y = g.normal(size=(n_trials, 128)), g.normal(size=(n_trials, 128))
        for res in (
            granger(x, y, order=1, n_surrogates=2, signal_class="lfp"),
            granger_spectral(x, y, fs=100.0, order=1, n_freqs=16, n_surrogates=2, signal_class="lfp"),
            phase_slope_index(x, y, fs=100.0, bands_hz=(5.0, 30.0), n_surrogates=2, signal_class="lfp"),
            transfer_entropy(x, y, n_surrogates=2, signal_class="lfp"),
        ):
            assert res.params["surrogate_scheme"] == scheme, res.method
        assert granger(x, y, order=1, signal_class="lfp").params["surrogate_scheme"] is None

    def test_seven_trials_keep_the_null_they_had(self):
        """Pinned when derangements became uniform (0.2.14). The means differ across BLAS builds
        in the last bits, so they are compared to 1e-12; another null differs far more."""
        g = np.random.default_rng(11)
        x = g.normal(size=(7, 200))
        y = 0.3 * np.roll(x, 1, axis=1) + g.normal(size=(7, 200))
        res = granger(x, y, order=1, n_surrogates=19, rng=0, signal_class="lfp")
        sur = res.diagnostics["surrogates"]
        # p_net is two-sided: twice the smaller tail's 1 / 20. The 0.2.6 value was 0.05.
        assert (res.p_x_to_y, res.p_y_to_x, res.p_net) == (0.05, 0.55, 0.1)
        np.testing.assert_allclose(
            [sur["null_mean_x_to_y"], sur["null_mean_y_to_x"]],
            [0.0005044678744673741, 0.0006522710045268378], rtol=1e-12, atol=0,
        )

    @pytest.mark.parametrize("n_trials", [1, 2, 3, 4, 5, 6])
    def test_below_seven_trials_each_surrogate_trial_is_its_own_trial_shifted(
        self, n_trials, monkeypatch
    ):
        """The recorded scheme and the 3-trial rate cannot see a surrogate that still
        re-pairs trials at 4-6 while reporting 'circular_shift'. Every surrogate row must be
        a nonzero roll of the same input row."""
        import jnwb.connectivity as conn

        seen = []
        real = conn._surrogate_source

        def spy(a, rng):
            out = real(a, rng)
            seen.append((a.copy(), out))
            return out

        # patched where granger looks the name up
        monkeypatch.setattr(inspect.getmodule(conn.granger), "_surrogate_source", spy)
        g = np.random.default_rng(n_trials)
        x, y = g.normal(size=(n_trials, 60)), g.normal(size=(n_trials, 60))
        granger(x, y, order=1, n_surrogates=3, rng=0, signal_class="lfp")
        assert len(seen) == 6  # 3 surrogates, both directions
        for a, out in seen:
            for i in range(n_trials):
                assert any(np.array_equal(out[i], np.roll(a[i], s)) for s in range(1, 60)), (
                    f"surrogate trial {i} of {n_trials} is not trial {i} shifted"
                )


class TestCrossAreaCoherenceContract:
    """Out-of-contract input must fail loudly, not plausibly.

    Both cases below previously produced a result a caller could not distinguish from a
    real measurement, or an error naming neither the argument nor the contract.
    """

    def _bands(self):
        return {"beta": (15.0, 30.0)}

    @pytest.mark.parametrize("shape", [(6, 2048), (2, 2048), (1, 2048), (3, 512)])
    def test_two_dimensional_input_is_rejected(self, shape):
        rng = np.random.default_rng(0)
        a = rng.normal(size=shape)
        b = rng.normal(size=shape)
        with pytest.raises(ValueError, match=r"must be a 1-D time series"):
            jnwb.cross_area_coherence(
                a, b, fs=1000.0, freq_bands=self._bands(), n_surrogates=3
            )

    def test_rejection_names_the_offending_argument_and_shape(self):
        rng = np.random.default_rng(0)
        good = rng.normal(size=1024)
        bad = rng.normal(size=(4, 1024))
        with pytest.raises(ValueError) as excinfo:
            jnwb.cross_area_coherence(
                good, bad, fs=1000.0, freq_bands=self._bands(), n_surrogates=3
            )
        message = str(excinfo.value)
        assert "lfp_area2" in message
        assert "(4, 1024)" in message

    def test_one_dimensional_paired_input_still_computes(self):
        rng = np.random.default_rng(0)
        a = rng.normal(size=4096)
        b = rng.normal(size=4096)
        out = jnwb.cross_area_coherence(
            a, b, fs=1000.0, freq_bands_hz=self._bands(), n_surrogates=5
        )
        assert np.asarray(out["coherence_spectrum"]).ndim == 1
        assert np.asarray(out["frequencies"]).size == np.asarray(out["coherence_spectrum"]).size
        # Bounded in [0, 1]; the upper compare carries float slack because the
        # estimator can land exactly on 1.0 (see the segment-count caveat below).
        assert 0.0 <= out["peak_coherence_value"] <= 1.0 + 1e-9


class TestStationarityDiagnosticIsCalibrated:
    """`_adf_pvalue` drives `stationarity_ok` and `ok_for_interpretation` on every Granger
    result, so a miscalibrated one silently certifies non-stationary series as safe.

    It used to compare the Dickey-Fuller t-statistic to the normal distribution. The DF
    null is shifted well to the left (5% critical value near -2.86 with a constant, not
    -1.645), so it certified roughly 46-48% of pure random walks as stationary while its
    docstring called itself conservative.
    """

    def test_random_walks_are_not_certified_stationary(self):
        from jnwb.connectivity import _adf_pvalue

        rng = np.random.default_rng(0)
        for n in (200, 500):
            p = np.array([_adf_pvalue(np.cumsum(rng.standard_normal(n))) for _ in range(600)])
            rate = float(np.mean(p <= 0.05))
            assert rate <= 0.10, (
                f"n={n}: {rate:.3f} of pure random walks certified stationary; a calibrated "
                f"test rejects the unit root about 5% of the time under H0"
            )

    def test_a_stationary_series_is_still_detected(self):
        """The repair must not buy calibration by refusing to reject anything."""
        from jnwb.connectivity import _adf_pvalue

        rng = np.random.default_rng(1)
        hits = 0
        for _ in range(100):
            e = rng.standard_normal(500)
            y = np.zeros(500)
            for t in range(1, 500):
                y[t] = 0.5 * y[t - 1] + e[t]
            hits += _adf_pvalue(y) <= 0.05
        assert hits >= 90, f"only {hits}/100 stationary AR(1) series rejected the unit root"

    def test_degenerate_series_report_nan_rather_than_a_number(self):
        from jnwb.connectivity import _adf_pvalue

        assert np.isnan(_adf_pvalue(np.arange(5.0)))
        assert np.isnan(_adf_pvalue(np.ones(100)))


class TestTransferEntropyReportsDegenerateDiscretization:
    """The undersampling check could not see the opposite failure. A discretization that
    collapses produces FEWER joint states, so samples_per_joint_state goes UP and the check
    stays quiet. Quantile edges on a sparse series are the common case: spike counts
    averaging 0.05-0.1 per bin are almost all zero, so every quantile edge lands on 0 and
    the series maps to a single symbol. TE is then identically 0 by construction, and it
    was reported as 0.0000 bits, p = 1.0, ok_for_interpretation=True, no warnings -- on
    data where X drives Y at lag 1.
    """

    @staticmethod
    def _coupled(rate, n=2000, seed=0):
        rng = np.random.default_rng(seed)
        x = rng.poisson(rate, size=n).astype(float)
        y = np.zeros_like(x)
        y[1:] = x[:-1] + rng.poisson(rate, size=n - 1)
        return x, y

    @pytest.mark.parametrize("rate", [0.05, 0.1])
    def test_a_collapsed_discretization_is_not_certified_interpretable(self, rate):
        res = transfer_entropy(*self._coupled(rate), n_surrogates=50, signal_class="lfp")
        d = res.diagnostics
        assert res.x_to_y == 0.0
        assert d["n_realized_states_x"] == 1 and d["n_realized_states_y"] == 1
        assert d["ok_for_interpretation"] is False
        assert any("degenerate_discretization" in w for w in d["warnings"])

    def test_a_partially_collapsed_discretization_is_flagged(self):
        res = transfer_entropy(*self._coupled(0.3), n_surrogates=50, signal_class="lfp")
        d = res.diagnostics
        assert d["n_realized_states_x"] < 4
        assert any("discretization_collapsed" in w for w in d["warnings"])
        assert d["ok_for_interpretation"] is False

    def test_a_well_sampled_signal_is_still_clean(self):
        res = transfer_entropy(*self._coupled(5.0), n_surrogates=50, signal_class="lfp")
        d = res.diagnostics
        assert d["n_realized_states_x"] == 4 and d["warnings"] == []
        assert d["ok_for_interpretation"] is True

    def test_the_discrete_estimator_recovers_the_coupling_on_sparse_counts(self):
        """The documented route for integer spike counts still works on the same data the
        quantile estimator cannot represent."""
        x, y = self._coupled(0.1)
        res = transfer_entropy(x.astype(int), y.astype(int), estimator="discrete", n_surrogates=50, signal_class="lfp")
        assert res.x_to_y > 0.1
        assert res.p_x_to_y < 0.05
        assert res.diagnostics["ok_for_interpretation"] is True


@pytest.mark.parametrize("criterion", ["aic", "bic", "hqic"])
def test_select_optimal_lag_scores_every_order_on_granger_common_sample(criterion):
    """Each order was scored on its own n - p targets; on these 60-sample pairs that picked
    another order than the common-sample criteria of `granger` in about a quarter of cases."""
    from jnwb.connectivity import _granger_order_criteria, select_optimal_lag

    n, max_lag = 60, 10
    cap = min(max_lag, (n - 2) // 3)
    for s in range(40):
        e = np.random.default_rng(s).normal(size=(2, n))
        x, y = np.zeros(n), np.zeros(n)
        for t in range(2, n):
            x[t] = 0.3 * x[t - 1] + 0.2 * x[t - 2] + 0.3 * y[t - 1] + e[0, t]
            y[t] = 0.4 * y[t - 1] + e[1, t]
        scores = _granger_order_criteria(y[None], x[None], [], cap, 0.0, criterion)
        assert select_optimal_lag(x, y, max_lag=max_lag, criterion=criterion) == \
            int(np.argmin(scores)) + 1, f"seed {s}"


class TestCrossModalLagSearchPaysForItself:
    """`cross_modal_comparison` reported the p at the max-|r| lag without correcting for
    the search, so on independent white noise over 101 lags it called 99.5% of runs
    significant. It also swept a symmetric +-min(|lo|, |hi|) window, so (0, 500) searched
    nothing at all and (100, 500) searched +-100 ms.
    """

    @staticmethod
    def _independent(n=600, seed=0):
        rng = np.random.default_rng(seed)
        return rng.standard_normal(n), rng.standard_normal(n)

    def test_the_corrected_p_is_not_the_uncorrected_one(self):
        from jnwb.statistics import cross_modal_comparison

        x, y = self._independent()
        res = cross_modal_comparison(x, y, bin_ms=10.0, n_permutations=200, seed=0)
        assert res["n_lags_searched"] == 101
        assert res["lag_corrected_pvalue"] > res["uncorrected_pvalue"]

    @pytest.mark.parametrize(
        "lag_range,expected_lags,lo,hi",
        [((-500, 500), 101, -500.0, 500.0), ((-500, 100), 61, -500.0, 100.0),
         ((0, 500), 51, 0.0, 500.0), ((100, 500), 41, 100.0, 500.0)],
    )
    def test_every_searched_lag_lies_inside_the_request(self, lag_range, expected_lags, lo, hi):
        from jnwb.statistics import cross_modal_comparison

        x, y = self._independent()
        res = cross_modal_comparison(
            x, y, lag_range_ms=lag_range, bin_ms=10.0, n_permutations=20, seed=0
        )
        assert res["n_lags_searched"] == expected_lags
        assert lo <= res["lag_ms"] <= hi

    def test_a_real_lagged_coupling_is_recovered_when_the_series_is_long_enough(self):
        from jnwb.statistics import cross_modal_comparison

        rng = np.random.default_rng(0)
        x = rng.standard_normal(4000)
        y = 0.5 * np.roll(x, 20) + rng.standard_normal(4000)
        res = cross_modal_comparison(x, y, bin_ms=10.0, n_permutations=200, seed=0)
        assert res["lag_ms"] == pytest.approx(-200.0)
        assert res["lag_corrected_pvalue"] < 0.05
        assert res["warnings"] == []

    def test_a_lag_window_too_wide_for_the_series_is_flagged(self):
        """The corrected p cannot resolve below about n_lags / n_samples, so a short series
        with a wide lag window cannot reach 0.05 however strong the coupling is."""
        from jnwb.statistics import cross_modal_comparison

        x, y = self._independent(n=600)
        res = cross_modal_comparison(x, y, bin_ms=10.0, n_permutations=100, seed=0)
        assert res["lag_search_resolution_floor"] == pytest.approx(101 / 600)
        assert any("lag_window_too_wide" in w for w in res["warnings"])

    @pytest.mark.parametrize("rng", [None, 3, "generator"])
    def test_the_recorded_seed_reproduces_the_corrected_p(self, rng):
        """The result names the seed its null ran on, so it alone reproduces the p."""
        from jnwb.statistics import cross_modal_comparison

        x, y = self._independent()
        given = np.random.default_rng(11) if rng == "generator" else rng
        first = cross_modal_comparison(x, y, bin_ms=10.0, n_permutations=60, rng=given)
        seed = first["surrogate_seed_entropy"]
        assert isinstance(seed, int)
        if rng == 3:
            assert seed == 3
        if rng == "generator":
            assert seed == int(np.random.default_rng(11).integers(0, 2**63 - 1))
        again = cross_modal_comparison(x, y, bin_ms=10.0, n_permutations=60, rng=seed)
        assert again["lag_corrected_pvalue"] == first["lag_corrected_pvalue"]
        assert again["surrogate_seed_entropy"] == seed

    def test_no_seed_is_recorded_without_a_sweep(self):
        from jnwb.statistics import cross_modal_comparison

        x, y = self._independent()
        assert cross_modal_comparison(x, y, rng=3)["surrogate_seed_entropy"] is None


class TestPsiInferenceIsNotOverstated:
    """A 10-segment jackknife reported p = 0.0, and overlapping bands were summed
    twice into the headline estimate."""

    @staticmethod
    def _lagged_pair(n=6000, lag=10, seed=0):
        rng = np.random.default_rng(seed)
        base = rng.normal(size=n)
        return base, np.roll(base, lag) + 0.5 * rng.normal(size=n)

    def test_the_jackknife_p_reflects_the_segment_count(self):
        """`2 * norm.sf(|z|)` gave exactly 0.0 -- a p no 10-segment jackknife can support."""
        x, y = self._lagged_pair()
        res = phase_slope_index(x, y, fs=1000.0, nperseg=1024, signal_class="lfp")
        assert res.diagnostics["p_source"] == "jackknife_z"
        assert res.p_net > 0.0, "a finite jackknife cannot support p = 0"
        n_seg = res.diagnostics["n_segments"]
        z = res.per_band["full"]["z"]
        expected = float(2 * stats.t.sf(abs(z), df=max(n_seg - 1, 1)))
        assert res.p_net == pytest.approx(expected, rel=1e-9)

    def test_fewer_segments_give_a_larger_p_for_the_same_z(self):
        """The Gaussian tail did not respond to the segment count at all."""
        z = 3.2876
        p_small = float(2 * stats.t.sf(z, df=5))
        p_large = float(2 * stats.t.sf(z, df=200))
        p_gauss = float(2 * stats.norm.sf(z))
        assert p_small > p_large > p_gauss

    def test_duplicate_bands_warn_instead_of_doubling_the_estimate(self):
        """{'a': (14, 30), 'b': (14, 30)} returned exactly 2x {'beta': (14, 30)}."""
        x, y = self._lagged_pair()
        single = phase_slope_index(x, y, fs=1000.0, nperseg=1024, bands_hz={"beta": (14.0, 30.0)}, signal_class="lfp")
        with pytest.warns(RuntimeWarning, match="bands overlap"):
            doubled = phase_slope_index(
                x, y, fs=1000.0, nperseg=1024, bands={"a": (14.0, 30.0), "b": (14.0, 30.0)}
            )
        assert doubled.net == pytest.approx(2.0 * single.net, rel=1e-9)
        assert any("overlapping_bands" in w for w in doubled.diagnostics["warnings"])

    def test_partially_overlapping_bands_also_warn(self):
        x, y = self._lagged_pair()
        with pytest.warns(RuntimeWarning, match="bands overlap"):
            phase_slope_index(
                x, y, fs=1000.0, nperseg=1024, bands={"a": (14.0, 30.0), "b": (25.0, 40.0)}
            )

    def test_disjoint_bands_do_not_warn(self):
        x, y = self._lagged_pair()
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            # One trial: the segment-jackknife warning is expected and is not about bands.
            warnings.filterwarnings("ignore", message=".*leaves out one Welch segment")
            res = phase_slope_index(
                x, y, fs=1000.0, nperseg=1024, bands_hz={"beta": (14.0, 30.0), "gamma": (35.0, 50.0)}
            , signal_class="lfp")
        assert not any("overlapping_bands" in w for w in res.diagnostics["warnings"])

    def test_the_sign_convention_is_unchanged(self):
        """Antisymmetry and direction were verified correct against Nolte et al. 2008."""
        x, y = self._lagged_pair()
        fwd = phase_slope_index(x, y, fs=1000.0, nperseg=1024, signal_class="lfp")
        rev = phase_slope_index(y, x, fs=1000.0, nperseg=1024, signal_class="lfp")
        assert fwd.net == pytest.approx(-rev.net, rel=1e-9)
        assert fwd.net > 0.0

    def test_the_returned_spectrum_carries_the_same_sign_as_net(self):
        """The spectrum is public and plotted; summed over the band's adjacent-bin pairs it is
        the band estimate itself, so its sign is pinned by the headline value."""
        x, y = self._lagged_pair()
        fwd = phase_slope_index(x, y, fs=1000.0, nperseg=1024, signal_class="lfp")
        rev = phase_slope_index(y, x, fs=1000.0, nperseg=1024, signal_class="lfp")
        freqs = fwd.spectrum["freqs"]
        lo, hi = fwd.per_band["full"]["band_hz"]
        idx = np.flatnonzero((freqs >= lo) & (freqs <= hi))
        in_band = fwd.spectrum["psi_per_freq"][idx[:-1]].sum()
        assert in_band == pytest.approx(fwd.net, rel=1e-9)
        np.testing.assert_allclose(
            fwd.spectrum["psi_per_freq"], -rev.spectrum["psi_per_freq"], atol=1e-12)

    @staticmethod
    def _periodic(n=1024, period=32, seed=1):
        """Period 32 with nperseg 64 and hop 32: every Welch segment is the same segment."""
        return np.random.default_rng(seed).normal(size=period)[np.arange(n) % period]

    @pytest.mark.parametrize("bands", [None, {"a": (5.0, 20.0), "b": (20.0, 45.0)}])
    def test_a_jackknife_without_spread_has_no_z(self, bands):
        """Y equal to a periodic X made every replicate agree to rounding: sd was 8e-32, z
        -7.8e13, p 0.0 and ok_for_interpretation True."""
        x = self._periodic()
        with pytest.warns(RuntimeWarning, match="agree to rounding"):
            res = phase_slope_index(x, x.copy(), fs=100.0, nperseg=64, bands=bands)
        assert res.diagnostics["n_segments"] >= 8
        assert res.per_band, "phase_slope_index reported no band to test for NaN"
        assert all(np.isnan(b["z"]) for b in res.per_band.values())
        assert res.p_net is None
        assert res.diagnostics["ok_for_interpretation"] is False
        assert any("jackknife_spread_is_round_off" in w for w in res.diagnostics["warnings"])

    def test_the_width_sits_between_round_off_and_a_part_in_1e9(self):
        """Y equal to aperiodic noise leaves replicates that differ by round-off alone (sd
        3.9e-18, the largest measured, against a width of 4.7e-12); a variation of one part
        in 1e9 gives sd 1.1e-10 and keeps its z."""
        from jnwb.connectivity._psi import _psi_round_off

        rng = np.random.default_rng(0)
        x = rng.normal(size=1024)
        with pytest.warns(RuntimeWarning, match="agree to rounding"):
            same = phase_slope_index(x, x.copy(), fs=100.0, nperseg=64)
        assert np.isnan(same.per_band["full"]["z"])
        perturbed = x + 1e-9 * rng.normal(size=1024)
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            warnings.filterwarnings("ignore", message=".*leaves out one Welch segment")
            res = phase_slope_index(x, perturbed, fs=100.0, nperseg=64, signal_class="lfp")
        assert np.isfinite(res.per_band["full"]["z"])
        # Both sides of the width: above the largest measured round-off, below the spread.
        width = _psi_round_off(31, 31, 31)
        assert res.params["n_segments"] == 31 and res.per_band["full"]["n_freq_bins"] == 32
        assert 1e3 * 3.9e-18 < width < res.per_band["full"]["sd"] / 10

    def test_a_jackknife_with_spread_keeps_its_z(self):
        """The guard sits at rounding: an ordinary lagged pair keeps a finite z and no warning."""
        x, y = self._lagged_pair()
        res = phase_slope_index(x, y, fs=1000.0, nperseg=1024, signal_class="lfp")
        assert np.isfinite(res.per_band["full"]["z"])
        assert not any("round_off" in w for w in res.diagnostics["warnings"])


class TestGrangerNotTestedIsNotPassed:
    """An untested assumption and a degenerate fit were both reported as
    interpretable results."""

    @staticmethod
    def _random_walks():
        rng = np.random.default_rng(0)
        return np.cumsum(rng.normal(size=800)), np.cumsum(rng.normal(size=800))

    def test_a_missing_statsmodels_raises_instead_of_reading_as_untested(self, monkeypatch):
        """`statsmodels` is a declared dependency, so its absence is a broken install, not a
        series the test could not run on. `_adf_pvalue` turned the ImportError into NaN, and
        every Granger diagnostic then read "stationarity_not_tested" with no error."""
        import sys

        from jnwb.connectivity import _adf_pvalue

        a, b = self._random_walks()
        # None in sys.modules makes `from statsmodels.tsa.stattools import ...` raise
        # ImportError; monkeypatch puts the real module back afterwards.
        monkeypatch.setitem(sys.modules, "statsmodels.tsa.stattools", None)
        with pytest.raises(ImportError):
            _adf_pvalue(a)
        with pytest.raises(ImportError):
            _adf_pvalue(np.arange(5.0))
        with pytest.raises(ImportError):
            granger(a, b, order=3)

    @pytest.mark.parametrize("failure", [np.linalg.LinAlgError("SVD did not converge"),
                                         ValueError("Invalid input, x is constant")])
    def test_a_numerical_failure_is_nan_and_reported_untested(self, monkeypatch, failure):
        """A fit that cannot run on the series stays NaN, and NaN is not a pass: two pure
        random walks once came back ok_for_interpretation=True with an empty warnings list."""
        from jnwb.connectivity import _adf_pvalue

        def singular(*args, **kwargs):
            raise failure

        a, b = self._random_walks()
        monkeypatch.setattr("statsmodels.tsa.stattools.adfuller", singular)
        assert np.isnan(_adf_pvalue(a))
        d = granger(a, b, order=3, signal_class="lfp").diagnostics
        assert d["ok_for_interpretation"] is False
        assert "stationarity_not_tested" in d["warnings"]

    def test_a_floating_point_error_under_strict_errstate_is_nan_and_untested(self):
        """Under a caller's ``np.errstate(all="raise")`` the fit underflows on a series of
        amplitude 1e-300 and raised FloatingPointError, where 0.2.8 returned NaN. The series
        is finite and not constant, so it reaches the fit rather than an early NaN return."""
        from jnwb.connectivity import _adf_pvalue, _series_diagnostics

        y = 1e-300 * np.random.default_rng(12345).normal(size=50)
        assert np.all(np.isfinite(y)) and np.ptp(y) > 0
        with np.errstate(all="raise"):
            assert np.isnan(_adf_pvalue(y))
            d = _series_diagnostics(y, np.random.default_rng(0).normal(size=50), order=3)
        assert np.isnan(d["adf_pvalue"])
        assert "stationarity_not_tested" in d["warnings"]
        assert d["stationarity_ok"] is False

    def test_an_error_that_is_not_numerical_propagates(self, monkeypatch):
        """Only the named numerical failures become NaN; a defect in the call raises."""
        from jnwb.connectivity import _adf_pvalue

        def broken(*args, **kwargs):
            raise TypeError("adfuller() got an unexpected keyword argument")

        monkeypatch.setattr("statsmodels.tsa.stattools.adfuller", broken)
        with pytest.raises(TypeError, match="unexpected keyword"):
            _adf_pvalue(self._random_walks()[0])

    def test_a_tested_and_passing_series_is_still_interpretable(self):
        rng = np.random.default_rng(1)
        g = granger(rng.normal(size=800), rng.normal(size=800), order=3, signal_class="lfp")
        assert g.diagnostics["warnings"] == []
        assert g.diagnostics["ok_for_interpretation"] is True

    def test_a_degenerate_fit_is_not_a_measured_zero(self):
        """granger(ones, ones) returned x_to_y = y_to_x = 0.0 with an empty warnings list
        and ok_for_interpretation=True, while transfer_entropy warns on the same input."""
        constant = np.ones(800)
        g = granger(constant, constant, order=3, signal_class="lfp")
        assert np.isnan(g.x_to_y)
        assert np.isnan(g.y_to_x)
        assert any("degenerate" in w for w in g.diagnostics["warnings"])
        assert g.diagnostics["ok_for_interpretation"] is False

    def test_the_degenerate_verdict_matches_its_siblings(self):
        constant = np.ones(800)
        g = granger(constant, constant, order=3, signal_class="lfp")
        te = transfer_entropy(constant, constant, signal_class="lfp")
        assert g.diagnostics["ok_for_interpretation"] == te.diagnostics["ok_for_interpretation"] is False

    def test_a_degenerate_fit_with_surrogates_reports_no_p_rather_than_the_floor(self):
        """Every surrogate of a constant series is degenerate, so no draw is finite and no p
        can be formed. The count used to be 1 / (n_surrogates + 1) = 1 / 21 for each direction."""
        constant = np.ones(800)
        g = granger(constant, constant, order=3, n_surrogates=20, rng=np.random.default_rng(0), signal_class="lfp")
        assert np.isnan(g.x_to_y)
        assert np.isnan(g.p_x_to_y), g.p_x_to_y
        assert np.isnan(g.p_y_to_x), g.p_y_to_x
        assert g.p_net is None or np.isnan(g.p_net), g.p_net


class TestDirectedEstimatorEdges:
    """The PSI segment default, its pinned spectrum, the partial-band `net`, the
    silent all-NaN q_matrix and the mutual-information error names."""

    @pytest.mark.parametrize("shape, nperseg, n_segments", [
        ((2000,), 190, 20),       # n_times // 4 = 500 left 7 segments
        ((10, 400), 100, 70),     # n_times // 4 already leaves 70: unchanged
        ((100,), 16, 11),         # the 16-sample floor wins over the segment count
    ])
    def test_the_default_segment_count(self, shape, nperseg, n_segments):
        """D10(c): the default leaves at least about 20 segments."""
        rng = np.random.default_rng(0)
        res = phase_slope_index(rng.normal(size=shape), rng.normal(size=shape), fs=1000.0, signal_class="lfp")
        assert (res.params["nperseg"], res.params["n_segments"]) == (nperseg, n_segments)

    def test_psi_freqs_and_the_first_term_are_pinned(self):
        """`psi_freqs` and `psi_per_freq` were returned and never checked. The first
        term is recomputed here from eq. 3 of Nolte et al. (2008) on the same segments."""
        rng = np.random.default_rng(3)
        x = rng.normal(size=640)
        y = np.roll(x, 2) + 0.5 * rng.normal(size=640)
        res = phase_slope_index(x, y, fs=100.0, nperseg=64, signal_class="lfp")
        np.testing.assert_array_equal(res.spectrum["psi_freqs"],
                                      (np.arange(32) + 0.5) * 100.0 / 64)

        def spectra(a):
            a = a - a.mean()
            seg = np.stack([a[s:s + 64] for s in range(0, 640 - 64 + 1, 32)])
            return np.fft.rfft((seg - seg.mean(axis=1, keepdims=True)) * np.hanning(64), axis=1)

        fx, fy = spectra(x), spectra(y)
        c = np.mean(fx * np.conj(fy), axis=0) / np.sqrt(
            np.mean(np.abs(fx) ** 2, axis=0) * np.mean(np.abs(fy) ** 2, axis=0))
        assert res.spectrum["psi_per_freq"].shape == (32,)
        assert res.spectrum["psi_per_freq"][0] == pytest.approx(
            np.imag(np.conj(c[0]) * c[1]), rel=1e-12, abs=1e-15)
        assert res.spectrum["psi_per_freq"][0] != 0.0

    def test_net_sums_only_the_bands_with_a_slope(self):
        """A band with fewer than two bins is left out of `net`, as the docstring
        says, not counted as zero or as NaN."""
        rng = np.random.default_rng(0)
        x = rng.normal(size=2000)
        y = np.roll(x, 5) + rng.normal(size=2000)
        res = phase_slope_index(x, y, fs=1000.0, nperseg=200,
                                bands_hz={"beta": (14.0, 30.0), "tiny": (20.5, 21.0)}, signal_class="lfp")
        assert np.isnan(res.per_band["tiny"]["value"])
        assert res.net == res.per_band["beta"]["value"]
        assert res.diagnostics["ok_for_interpretation"] is False
        assert "sums those bands alone" in " ".join(phase_slope_index.__doc__.split())

    def test_fdr_with_no_p_value_warns(self):
        """The all-NaN q_matrix of PSI with jackknife=False came back without a word."""
        sig = np.random.default_rng(0).normal(size=(3, 1000))
        with pytest.warns(RuntimeWarning, match="no pair returned a p-value"):
            res = directed_network(sig, method="psi", fs=1000.0, jackknife=False)
        assert np.all(np.isnan(res["q_matrix"]))
        assert "fdr_requested_but_no_pair_has_a_p_value" in res["warnings"]
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            quiet = directed_network(sig, method="psi", fs=1000.0, jackknife=False, fdr=False, signal_class="lfp")
        assert "fdr_requested_but_no_pair_has_a_p_value" not in quiet["warnings"]

    @pytest.mark.parametrize("fn", [spike_mutual_information])
    def test_each_mutual_information_function_names_itself(self, fn):
        """Each error names the function the caller used."""
        name = fn.__name__
        with pytest.raises(ValueError, match=rf"^{name} requires non-empty"):
            fn(np.array([]), np.array([0.1]), (0.0, 1.0))
        with pytest.raises(ValueError, match=rf"^{name}\b"):
            fn(np.array([0.1]), np.array([0.2]), (0.0, 1.0), bin_size_ms=3.0)


class TestPsiJackknifeUnit:
    """The jackknife leaves out one trial from three trials on, and
    one segment with a warning below that. Leaving out one of a trial's overlapping segments
    rejected in 0.059 to 0.068 under zero-lag mixing on 3 to 30 trials; one trial, 0.040 to
    0.059 (artifacts/evidence/0.2.10/10-06/records.md)."""

    KW = dict(fs=1000.0, bands=(5.0, 100.0), nperseg=100)

    @staticmethod
    def _lagged(n_trials, seed=5):
        rng = np.random.default_rng(seed)
        x = rng.normal(size=(n_trials, 400))
        return x, np.roll(x, 3, axis=1) + 2.0 * rng.normal(size=(n_trials, 400))

    def test_three_or_more_trials_leave_out_a_trial(self):
        """Each replicate is recomputed as the PSI of the other trials, a fresh call."""
        x, y = self._lagged(4)
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            res = phase_slope_index(x, y, **self.KW)
            reps = np.array([phase_slope_index(np.delete(x, i, 0), np.delete(y, i, 0),
                                               **self.KW).net for i in range(4)])
        sd = np.sqrt(3 / 4 * np.sum((reps - reps.mean()) ** 2))
        band = res.per_band["band"]
        assert res.params["jackknife_unit"] == "trial"
        assert band["sd"] == pytest.approx(sd, rel=1e-9)
        assert res.p_net == pytest.approx(2 * stats.t.sf(abs(band["value"] / sd), df=3),
                                          rel=1e-9)

    def test_fewer_than_three_trials_leave_out_a_segment_and_warn(self):
        x, y = self._lagged(2)
        with pytest.warns(RuntimeWarning, match="leaves out one Welch segment"):
            res = phase_slope_index(x, y, **self.KW)
        n_seg = res.params["n_segments"]
        assert res.params["jackknife_unit"] == "segment" and n_seg == 14
        z = res.per_band["band"]["z"]
        assert res.p_net == pytest.approx(2 * stats.t.sf(abs(z), df=n_seg - 1), rel=1e-12)

    def test_the_round_off_bound_is_k_n_eps_scale(self):
        """The round-off bound: k = 4, n the segments, scale the bin pairs times sqrt(units - 1), as the
        docstring of `_psi_round_off` derives."""
        from jnwb.connectivity._psi import _psi_round_off

        eps = np.finfo(float).eps
        # abs=0: approx's default abs of 1e-12 exceeds these bounds and accepted any k.
        assert _psi_round_off(70, 9, 10) == pytest.approx(
            4 * 70 * eps * 9 * 3.0, rel=1e-15, abs=0)
        assert _psi_round_off(20, 5, 20) == pytest.approx(
            4 * 20 * eps * 5 * np.sqrt(19), rel=1e-15, abs=0)


class TestRoundOffBounds:
    """Width and constant checks use a round-off bound
    k * n * eps * scale, with k stated and derived where the bound is defined."""

    def test_a_linearly_detrended_line_is_exactly_zero_and_noise_survives(self):
        """The residue of a fitted line was 5e-15 and 3e-11 on these two trials."""
        from jnwb.connectivity._trials import _detrend_trials

        t = np.arange(1000.0)
        line = np.stack([3.7 + 0.013 * t, -2e5 + 41.0 * t])
        np.testing.assert_array_equal(_detrend_trials(line, "linear"), 0.0)
        noisy = line + 1e-6 * np.random.default_rng(0).normal(size=line.shape)
        assert np.all(np.std(_detrend_trials(noisy, "linear"), axis=1) > 5e-7)

    def test_granger_on_a_detrended_line_is_degenerate_not_a_number(self):
        """The residue passed the exact zero-variance guard: y_to_x was 0.0027 with no
        degenerate warning on a pure line."""
        x = 5.0 + 0.01 * np.arange(500.0)
        y = np.random.default_rng(0).normal(size=500)
        res = granger(x, y, order=2, detrend="linear", signal_class="lfp")
        assert np.isnan(res.y_to_x)
        assert "degenerate_residual_variance_var_not_identifiable" in res.diagnostics["warnings"]

    def test_the_detrend_bound_is_k_n_eps_scale_with_k_4(self):
        from jnwb._spread import DETREND_ROUND_OFF_K, zero_detrend_residue

        assert DETREND_ROUND_OFF_K == 4.0
        original = np.array([[2.0, -8.0, 1.0, 0.5]])
        bound = 4.0 * 4 * np.finfo(float).eps * 8.0
        at = np.array([[bound, -bound, 0.0, 0.5 * bound]])
        np.testing.assert_array_equal(zero_detrend_residue(at, original, axis=1), 0.0)
        over = at * 1.01
        np.testing.assert_array_equal(zero_detrend_residue(over, original, axis=1), over)

    def test_the_te_bound_is_k_n_eps_scale_with_k_4(self):
        from jnwb.connectivity._transfer_entropy import _te_round_off

        eps = np.finfo(float).eps
        assert _te_round_off((1.0, 2.0, 0.5, 2.5), (4, 16, 4, 64)) == pytest.approx(
            4 * 88 * eps * 6.0, rel=1e-15, abs=0)
        assert _te_round_off((0.1, 0.1, 0.05, 0.1), (2, 2, 2, 2)) == pytest.approx(
            4 * 8 * eps * 1.0, rel=1e-15, abs=0)

    def test_the_te_net_tie_width_follows_the_entropies(self, monkeypatch):
        """The net width was 100 eps (|TE_xy| + |TE_yx|), the size of a value near zero, not
        of the four entropies of about two bits each it cancels."""
        import jnwb.connectivity._transfer_entropy as te_mod

        seen = []
        real = te_mod._surrogate_p

        def record(null, observed, alternative, scale=0.0, atol=0.0):
            seen.append((alternative, scale, atol))
            return real(null, observed, alternative, scale=scale, atol=atol)

        monkeypatch.setattr(te_mod, "_surrogate_p", record)
        rng = np.random.default_rng(2)
        x, y = rng.normal(size=600), rng.normal(size=600)
        res = transfer_entropy(x, y, n_surrogates=9, rng=0, signal_class="lfp")
        xq = te_mod._discretize(x[None], 4, "quantile")
        yq = te_mod._discretize(y[None], 4, "quantile")
        ro_xy = te_mod._te_one_direction(xq, yq, 1, 1, 1, "mm", return_round_off=True)[4]
        ro_yx = te_mod._te_one_direction(yq, xq, 1, 1, 1, "mm", return_round_off=True)[4]
        net = [atol for alternative, _, atol in seen if alternative == "two-sided"]
        assert len(net) == 1 and res.p_net is not None
        one_way = [atol for alternative, _, atol in seen if alternative == "greater"]
        assert len(one_way) == 2 and one_way[0] > ro_xy and one_way[1] > ro_yx
        plain = 100 * np.finfo(float).eps * (abs(res.x_to_y) + abs(res.y_to_x))
        assert net[0] > ro_xy + ro_yx > 100 * plain

    def test_a_caller_tie_width_reaches_the_count(self):
        from jnwb.connectivity._common import _surrogate_p

        null = np.array([0.0])
        assert _surrogate_p(null, 1e-13, "greater") == 0.5
        assert _surrogate_p(null, 1e-13, "greater", atol=2e-13) == 1.0

    def test_the_te_one_way_tie_width_is_observed_plus_draw_round_off(self, monkeypatch):
        """With every round-off bound pinned to 1.0 the one-way width is 2.0 (observed plus
        the draws' largest) and the net width 4.0; dropping the observed term gave 1.0 and
        2.0, a width that still exceeded the observed bound on real data."""
        import jnwb.connectivity._transfer_entropy as te_mod

        seen = []
        real = te_mod._surrogate_p

        def record(null, observed, alternative, scale=0.0, atol=0.0):
            seen.append((alternative, atol))
            return real(null, observed, alternative, scale=scale, atol=atol)

        monkeypatch.setattr(te_mod, "_surrogate_p", record)
        monkeypatch.setattr(te_mod, "_te_round_off", lambda entropies, cells: 1.0)
        rng = np.random.default_rng(2)
        transfer_entropy(rng.normal(size=600), rng.normal(size=600), n_surrogates=9, rng=0, signal_class="lfp")
        assert [a for alt, a in seen if alt == "greater"] == [2.0, 2.0]
        assert [a for alt, a in seen if alt == "two-sided"] == [4.0]

    @pytest.mark.parametrize("residue_has_nan", [True, False])
    def test_a_nan_slice_is_left_as_it_is_and_a_clean_one_is_zeroed(self, residue_has_nan):
        """The max of a slice holding a NaN is NaN, so no bound admits it: its finite
        round-off-sized entries stay, where a NaN-skipping max zeroed them."""
        from jnwb._spread import zero_detrend_residue

        original = np.array([[1.0, 2.0, np.nan, 4.0], [1.0, 2.0, 3.0, 4.0],
                             [1.0, 2.0, 3.0, 4.0]])
        tiny = np.tile([1e-20, 2e-20, 3e-20, 4e-20], (3, 1))
        if residue_has_nan:
            tiny[0, 2] = np.nan
        tiny[2, 1] = np.nan      # finite original, NaN residue
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            out = zero_detrend_residue(tiny, original, axis=1)
        np.testing.assert_array_equal(out[0], tiny[0])
        np.testing.assert_array_equal(out[1], 0.0)
        np.testing.assert_array_equal(out[2], tiny[2])


class TestEstimatorEdgesRound2:
    """Each assertion is on the quantity a one-line mutant moves."""

    def test_conditioning_uses_every_other_node_not_the_first(self):
        """Four nodes, pair (A, D): the others are X then B. A -> B -> D has no direct
        A -> D edge; conditioning on X alone left it at p < 1e-10."""
        rng = np.random.default_rng(3)
        n = 3000
        a, x, b, d = rng.normal(size=(4, n))
        for t in range(1, n):
            b[t] += 0.8 * a[t - 1]
            d[t] += 0.8 * b[t - 1]
        res = directed_network({"A": a, "X": x, "B": b, "D": d}, method="granger", order=2,
                               fdr=False, conditional=True, signal_class="lfp")
        assert res["results"][("A", "D")].params["n_conditioning"] == 2
        assert res["p_matrix"][0, 3] > 0.05
        assert res["p_matrix"][0, 2] < 1e-10 and res["p_matrix"][2, 3] < 1e-10

    def test_multiband_total_p_uses_trial_degrees_of_freedom(self):
        """Leaving out a trial, the total's t has trials - 1 degrees of freedom, not the
        segment count minus one."""
        kw = dict(fs=1000.0, nperseg=100,
                  bands={"lo": (5.0, 30.0), "hi": (40.0, 100.0)})
        rng = np.random.default_rng(5)
        x = rng.normal(size=(4, 400))
        y = np.roll(x, 3, axis=1) + 2.0 * rng.normal(size=(4, 400))
        res = phase_slope_index(x, y, **kw)
        reps = np.array([phase_slope_index(np.delete(x, i, 0), np.delete(y, i, 0), **kw).net
                         for i in range(4)])
        sd = np.sqrt(3 / 4 * np.sum((reps - reps.mean()) ** 2))
        assert res.params["jackknife_unit"] == "trial" and res.params["n_segments"] != 4
        assert res.p_net == pytest.approx(2 * stats.t.sf(abs(res.net / sd), df=3), rel=1e-9)

    def test_the_gc_alias_is_granger(self):
        rng = np.random.default_rng(1)
        x, y = rng.normal(size=(2, 400))
        a = directed_connectivity(x, y, method="gc", order=2, signal_class="lfp")
        b = directed_connectivity(x, y, method="granger", order=2, signal_class="lfp")
        assert (a.method, a.x_to_y, a.y_to_x) == (b.method, b.x_to_y, b.y_to_x)
        net = directed_network({"x": x, "y": y}, method="gc", order=2, fdr=False, signal_class="lfp")
        assert net["matrix"][0, 1] == b.x_to_y
        z = rng.normal(size=400)
        cond = directed_network({"x": x, "y": y, "z": z}, method="gc", order=2, fdr=False,
                                conditional=True, signal_class="lfp")
        assert cond["matrix"].shape == (3, 3)


class TestRidgeMustBeFinite:
    @pytest.mark.parametrize("ridge", [float("nan"), float("inf")])
    def test_a_non_finite_ridge_is_refused(self, ridge):
        # NaN compared false against `ridge <= 0`, so it went to the solver as a NaN penalty.
        rng = np.random.default_rng(0)
        x, y = rng.normal(size=(2, 400))
        with pytest.raises(ValueError, match="ridge"):
            jnwb.granger(x, y, order=2, ridge=ridge, n_surrogates=0)


class TestSurrogatePNaNDraws:
    """`_surrogate_p` counts the draws that are not NaN in n; a null with none is refused."""

    def test_nan_draws_are_left_out_of_n(self):
        from jnwb.connectivity._common import _surrogate_p

        null = np.array([np.nan, 0.1, 0.2, 0.3, np.nan])
        assert np.count_nonzero(np.isnan(null)) == 2, "fixture must hold two NaN draws"
        # Three draws, none at least 0.5: (1 + 0) / (3 + 1). With n = 5 it was 1 / 6.
        np.testing.assert_allclose(_surrogate_p(null, 0.5, "greater"), 1 / 4, rtol=1e-12)

    def test_an_infinite_draw_is_a_draw(self):
        from jnwb.connectivity._common import _surrogate_p

        null = np.array([np.inf, 0.1, 0.2])
        assert np.isinf(null[0]), "fixture must hold a +inf draw"
        np.testing.assert_allclose(_surrogate_p(null, 0.5, "greater"), 2 / 4, rtol=1e-12)

    def test_a_null_with_no_non_nan_draw_is_refused(self):
        from jnwb.connectivity._common import _surrogate_p

        with pytest.raises(ValueError, match=r"_surrogate_p: .*every one is NaN"):
            _surrogate_p(np.full(4, np.nan), 0.5, "greater")

    def test_a_non_finite_observed_value_gives_nan_whatever_the_null(self):
        from jnwb.connectivity._common import _surrogate_p

        assert np.isnan(_surrogate_p(np.array([0.1, 0.2]), np.nan, "greater"))
        assert np.isnan(_surrogate_p(np.full(4, np.nan), np.nan, "greater"))


def _var2_x_to_y(seed, n=4000):
    """x drives y at lags 1 and 2; y does not drive x. A stable VAR(2) (companion spectral
    radius 0.55) with unit innovations, so the parametric fit at order 2 is the true model."""
    rng = np.random.default_rng(seed)
    e = rng.normal(size=(n, 2))
    x = np.zeros(n)
    y = np.zeros(n)
    for t in range(2, n):
        x[t] = 0.5 * x[t - 1] - 0.3 * x[t - 2] + e[t, 0]
        y[t] = 0.4 * y[t - 1] - 0.2 * y[t - 2] + 0.5 * x[t - 1] + 0.3 * x[t - 2] + e[t, 1]
    return x, y


#: Median relative difference over frequencies between the Wilson-factorized and the parametric
#: x-to-y spectrum at the true order (N = 4000, nperseg = 64, the same 33-point grid). Measured
#: 0.1406, 0.1367 and 0.2008 at seeds 0, 1, 2; pinned at 1.5 x the worst.
NONPARAMETRIC_TOLERANCE = 0.30125


class TestDefaultPathIsUnchanged:
    """The default path of each estimator gives the value it gave before the nonparametric
    route and the time-reversal control were added."""

    def test_granger_default_x_to_y_is_pinned(self):
        x, y = _var2_x_to_y(0)
        result = granger(x, y, order=2, signal_class="lfp")
        np.testing.assert_allclose(result.x_to_y, 0.4295609166523047, rtol=1e-12)

    def test_granger_spectral_default_x_to_y_is_pinned(self):
        x, y = _var2_x_to_y(0)
        result = granger_spectral(x, y, fs=500.0, order=2, signal_class="lfp")
        np.testing.assert_allclose(result.x_to_y, 0.4289358751148893, rtol=1e-12)


class TestNonparametricRefusals:
    """Inputs the nonparametric route cannot use are refused, not accepted and dropped."""

    def test_a_var_order_is_not_an_argument_of_the_route(self):
        x, y = _var2_x_to_y(0)
        with pytest.raises(TypeError):
            jnwb.granger_nonparametric(x, y, fs=500.0, bands=(0.0, 250.0), order=2)

    def test_bands_are_required_and_none_is_refused(self):
        x, y = _var2_x_to_y(0)
        with pytest.raises(TypeError):
            jnwb.granger_nonparametric(x, y, fs=500.0)
        with pytest.raises(ValueError, match="needs bands"):
            jnwb.granger_nonparametric(x, y, fs=500.0, bands=None)

    @pytest.mark.parametrize("fs", [0.0, -1.0, float("nan"), float("inf")])
    def test_a_non_positive_or_non_finite_fs_is_refused(self, fs):
        x, y = _var2_x_to_y(0)
        with pytest.raises(
            ValueError, match="granger_nonparametric: fs must be finite and strictly positive"
        ):
            jnwb.granger_nonparametric(x, y, fs=fs, bands=(0.0, 250.0))

    @pytest.mark.parametrize("n_freqs", [1, 2.5, True])
    def test_n_freqs_below_two_or_not_an_integer_is_refused(self, n_freqs):
        x, y = _var2_x_to_y(0)
        with pytest.raises(ValueError, match="n_freqs"):
            jnwb.granger_nonparametric(x, y, fs=500.0, bands=(0.0, 250.0), n_freqs=n_freqs)

    def test_a_record_too_short_for_one_segment_names_n_freqs_and_the_length(self):
        x, y = _var2_x_to_y(0, n=200)
        with pytest.raises(ValueError, match=r"n_freqs=256 .* 200 samples"):
            jnwb.granger_nonparametric(x, y, fs=500.0, bands=(0.0, 250.0))

    def test_non_convergence_is_raised_and_names_the_count_and_the_residual(self, monkeypatch):
        import jnwb.connectivity._granger as granger_module

        monkeypatch.setattr(granger_module, "_WILSON_MAX_ITER", 1)
        x, y = _var2_x_to_y(0)
        with pytest.raises(RuntimeError, match=r"in 1 iteration.*residual"):
            jnwb.granger_nonparametric(x, y, fs=500.0, bands=(0.0, 250.0), n_freqs=251)

    @pytest.mark.parametrize("order", ["auto", 0, 2.5, True])
    def test_time_reversed_refuses_auto_and_anything_but_a_fixed_integer(self, order):
        x, y = _var2_x_to_y(0)
        with pytest.raises(ValueError, match="order"):
            jnwb.granger_time_reversed(x, y, order=order)


class TestNonparametricSpectrum:
    def test_the_frequency_grid_is_the_granger_spectral_grid(self):
        x, y = _var2_x_to_y(0)
        result = jnwb.granger_nonparametric(x, y, fs=500.0, n_freqs=33, bands_hz=(0.0, 250.0), signal_class="lfp")
        np.testing.assert_allclose(result.spectrum["freqs"], np.linspace(0.0, 250.0, 33))
        assert result.params["nperseg"] == 64 and result.params["noverlap"] == 32

    def test_the_x_to_y_spectrum_stays_within_its_pinned_gap_of_the_parametric_at_the_true_order(self):
        worst = 0.0
        for seed in (0, 1, 2):
            x, y = _var2_x_to_y(seed)
            parametric = granger_spectral(x, y, fs=500.0, order=2, n_freqs=33, signal_class="lfp")
            nonparametric = jnwb.granger_nonparametric(x, y, fs=500.0, n_freqs=33, bands_hz=(0.0, 250.0), signal_class="lfp")
            np.testing.assert_allclose(
                nonparametric.spectrum["freqs"], parametric.spectrum["freqs"]
            )
            ref = parametric.spectrum["gc_x_to_y"]
            assert parametric.x_to_y > 0.2, "fixture must carry the x-to-y coupling"
            assert np.all(ref > 0.0), "the relative difference needs a non-zero reference"
            rel = np.abs(nonparametric.spectrum["gc_x_to_y"] - ref) / np.abs(ref)
            worst = max(worst, float(np.median(rel)))
        assert worst <= NONPARAMETRIC_TOLERANCE, (
            f"median relative difference {worst:.4f} exceeds the pinned {NONPARAMETRIC_TOLERANCE}"
        )

    def test_wilson_recovers_a_known_var2_factor_exactly(self):
        """The factorization with no estimation error. The spectral matrix of the VAR(2) that
        `_var2_x_to_y` simulates, sampled on a 64-point grid, is factorized by Wilson's iteration;
        the innovation covariance and the transfer matrices come back to rtol 1e-6."""
        from jnwb.connectivity._granger import _wilson_factor

        a1 = np.array([[0.5, 0.0], [0.5, 0.4]])
        a2 = np.array([[-0.3, 0.0], [0.3, -0.2]])
        n = 64
        eye = np.eye(2)
        h_true = np.empty((n, 2, 2), dtype=complex)
        for k in range(n):
            w = 2.0 * np.pi * k / n
            h_true[k] = np.linalg.inv(eye - a1 * np.exp(-1j * w) - a2 * np.exp(-2j * w))
        assert np.max(np.abs(h_true - eye)) > 0.1, "the transfer must be non-trivial"
        s_true = h_true @ np.conj(np.swapaxes(h_true, -1, -2))
        psi, _, residual = _wilson_factor(s_true, 500, 1e-10)
        assert residual < 1e-10
        psi0 = np.fft.ifft(psi, axis=0)[0]
        sigma = (psi0 @ np.conj(psi0.T)).real
        h = psi[: n // 2 + 1] @ np.linalg.inv(psi0)
        np.testing.assert_allclose(sigma, eye, rtol=1e-6, atol=1e-12)
        np.testing.assert_allclose(
            h, h_true[: n // 2 + 1], rtol=1e-6, atol=1e-6 * np.max(np.abs(h_true))
        )

    def test_a_constant_input_gives_nan_and_says_so(self):
        x, y = _var2_x_to_y(0)
        result = jnwb.granger_nonparametric(np.ones_like(x), y, fs=500.0, n_freqs=33, bands_hz=(0.0, 250.0), signal_class="lfp")
        assert np.isnan(result.x_to_y) and np.isnan(result.y_to_x)
        assert np.all(np.isnan(result.spectrum["gc_x_to_y"]))
        assert "constant_input" in result.diagnostics["warnings"]
        assert result.p_x_to_y is None, "no surrogate test runs on a constant input"

    def test_y_to_x_stays_below_its_surrogate_95th_percentile(self):
        x, y = _var2_x_to_y(0)
        n = len(y)
        shifts = np.random.default_rng(0).integers(n // 10, n - n // 10, size=99)
        bands = (0.0, 250.0)
        observed = jnwb.granger_nonparametric(x, y, fs=500.0, n_freqs=251, bands_hz=bands, signal_class="lfp")
        null_yx = np.array([
            jnwb.granger_nonparametric(x, np.roll(y, s), fs=500.0, n_freqs=251, bands_hz=bands, signal_class="lfp").y_to_x
            for s in shifts
        ])
        null_xy = np.array([
            jnwb.granger_nonparametric(np.roll(x, s), y, fs=500.0, n_freqs=251, bands_hz=bands, signal_class="lfp").x_to_y
            for s in shifts
        ])
        assert np.ptp(null_yx) > 0.0, "the surrogate null must not be degenerate"
        assert observed.x_to_y > np.percentile(null_xy, 95), (
            "the coupled direction must sit above its own surrogate null"
        )
        assert observed.y_to_x < np.percentile(null_yx, 95), (
            "y to x must stay below its surrogate 95th percentile"
        )

    def test_the_reported_entropy_reproduces_the_surrogate_p_values(self):
        x, y = _var2_x_to_y(0, n=1000)
        first = jnwb.granger_nonparametric(
            x, y, fs=500.0, n_freqs=33, bands_hz=(0.0, 250.0), n_surrogates=19, rng=None,
        signal_class="lfp", )
        again = jnwb.granger_nonparametric(
            x, y, fs=500.0, n_freqs=33, bands_hz=(0.0, 250.0), n_surrogates=19,
            rng=first.params["surrogate_seed_entropy"],
        signal_class="lfp", )
        assert first.params["surrogate_scheme"] in ("trial_permutation", "circular_shift")
        assert first.p_x_to_y == again.p_x_to_y and first.p_y_to_x == again.p_y_to_x

    def test_a_known_var2_flow_reads_strong_forward_and_near_zero_back(self):
        """Planted values. The fixture feeds y from x at lags 1 and 2 with unit innovations,
        so the Wilson-factorized spectral Geweke integrates to ~0.46 forward and ~0.04 back:
        x_to_y above 0.2, y_to_x below 0.05 and a positive net at seeds 0 and 1."""
        seen = set()
        for seed in (0, 1):
            x, y = _var2_x_to_y(seed)
            result = jnwb.granger_nonparametric(x, y, fs=500.0, bands_hz=(0.0, 250.0), signal_class="lfp")
            assert result.x_to_y > 0.2, f"seed {seed}: forward flow {result.x_to_y:.4f} lost"
            assert result.y_to_x < 0.05, f"seed {seed}: reverse flow {result.y_to_x:.4f} too high"
            assert result.net > 0.0, f"seed {seed}: the net must stay positive"
            seen.add(round(result.x_to_y, 6))
        assert len(seen) == 2, "two seeds must change the estimate"


class TestTimeReversedControl:
    """The control's bookkeeping, on a fixture with a known unidirectional flow."""

    def test_the_forward_flows_are_the_granger_flows_and_the_flip_is_the_sign_of_the_product(self):
        x, y = _var2_x_to_y(0)
        result = jnwb.granger_time_reversed(x, y, order=2, signal_class="lfp")
        forward = granger(x, y, order=2, signal_class="lfp")
        assert result.x_to_y == forward.x_to_y and result.y_to_x == forward.y_to_x
        assert result.net == forward.net
        assert result.diagnostics["net_forward"] == forward.net
        assert result.diagnostics["sign_flip"] == bool(
            result.diagnostics["net_forward"] * result.diagnostics["net_reversed"] < 0
        )

    def test_the_warning_and_the_verdict_follow_the_sign_flip(self):
        x, y = _var2_x_to_y(0)
        result = jnwb.granger_time_reversed(x, y, order=2, signal_class="lfp")
        flipped = result.diagnostics["sign_flip"]
        warnings = result.diagnostics["warnings"]
        assert ("no_sign_flip_on_time_reversal" in warnings) == (not flipped)
        assert result.diagnostics["ok_for_interpretation"] == (len(warnings) == 0)
        assert result.ok == (len(warnings) == 0)

    def test_surrogate_p_values_are_reported_and_p_net_is_the_forward_one(self):
        x, y = _var2_x_to_y(0, n=1000)
        result = jnwb.granger_time_reversed(x, y, order=2, n_surrogates=19, rng=3, signal_class="lfp")
        assert result.p_net == result.diagnostics["p_net_forward"]
        for key in ("p_net_forward", "p_net_reversed"):
            assert 0.0 < result.diagnostics[key] <= 1.0
        assert result.p_x_to_y is None and result.per_band == {}

    def test_the_reported_entropy_reproduces_the_surrogate_p_values(self):
        x, y = _var2_x_to_y(0, n=1000)
        first = jnwb.granger_time_reversed(x, y, order=2, n_surrogates=19, rng=None, signal_class="lfp")
        again = jnwb.granger_time_reversed(
            x, y, order=2, n_surrogates=19, rng=first.params["surrogate_seed_entropy"],
        signal_class="lfp", )
        assert first.diagnostics["p_net_forward"] == again.diagnostics["p_net_forward"]
        assert first.diagnostics["p_net_reversed"] == again.diagnostics["p_net_reversed"]

    def test_a_unidirectional_flow_flips_its_sign_under_time_reversal(self):
        """Planted values. Reversal swaps lead and lag, so the fixture's +0.43 forward net
        returns as -0.42 reversed: net_forward above 0.3, net_reversed below -0.3 and
        sign_flip set, at seeds 0 and 1."""
        for seed in (0, 1):
            x, y = _var2_x_to_y(seed)
            result = jnwb.granger_time_reversed(x, y, order=2, signal_class="lfp")
            assert result.diagnostics["net_forward"] > 0.3, (
                f"seed {seed}: forward net {result.diagnostics['net_forward']:.4f} lost"
            )
            assert result.diagnostics["net_reversed"] < -0.3, (
                f"seed {seed}: reversed net {result.diagnostics['net_reversed']:.4f} kept its sign"
            )
            assert result.diagnostics["sign_flip"], f"seed {seed}: the flip was not reported"


def test_a_zero_spectral_denominator_is_undefined_not_zero_influence():
    """A transfer matrix whose partialled diagonal is zero leaves Geweke's ratio undefined at
    that frequency; it reads NaN, never the 0 of no influence."""
    from jnwb.connectivity._granger import _geweke_gc

    sigma = np.eye(2)
    degenerate = np.zeros((1, 2, 2), dtype=complex)
    degenerate[0, 1, 1] = 1.0
    assert abs(degenerate[0, 0, 0] + sigma[0, 1] / sigma[0, 0] * degenerate[0, 0, 1]) == 0, (
        "fixture must zero the Y->X denominator"
    )
    y_to_x, x_to_y = _geweke_gc(degenerate, sigma)
    assert np.isnan(y_to_x[0])
    assert np.isfinite(x_to_y[0])


def test_the_trial_permutation_draws_the_nine_derangements_of_four_uniformly(monkeypatch):
    """Each of the 9 derangements of four trials should be drawn with equal frequency. The
    trial-permutation branch runs from 7 trials up, so its threshold is lowered to 4 here to
    reach it at four trials; the trial index of each output row identifies the permutation."""
    from collections import Counter

    from jnwb.connectivity import _common

    monkeypatch.setattr(_common, "_MIN_TRIALS_FOR_TRIAL_PERMUTATION", 4)
    assert _common._surrogate_scheme(4) == "trial_permutation", "precondition: the branch runs"
    a = np.arange(4.0)[:, None] * np.ones((4, 5))
    rng = np.random.default_rng(0)
    draws = [tuple(int(v) for v in _common._surrogate_source(a, rng)[:, 0]) for _ in range(10000)]
    assert all(all(p[i] != i for i in range(4)) for p in draws), "a draw keeps a trial's partner"
    counts = Counter(draws)
    assert len(counts) == 9, f"expected all 9 derangements of 4 trials, saw {sorted(counts)}"
    keys = sorted(counts)
    _, p_value = stats.chisquare([counts[k] for k in keys], np.full(9, 10000 / 9))
    assert p_value > 0.01, f"chi-square p = {p_value} over {dict(counts)}"


def test_directed_network_corrects_its_family_through_the_fdr_owner(monkeypatch):
    from jnwb.statistics._analysis import StatisticalAnalysis

    calls = []
    original = StatisticalAnalysis.fdr_correct

    def spy(p_values, method="bh"):
        calls.append(np.asarray(p_values).size)
        return original(p_values, method=method)

    monkeypatch.setattr(StatisticalAnalysis, "fdr_correct", staticmethod(spy))
    signals = np.random.default_rng(4).normal(size=(3, 800))
    directed_network(signals, method="granger", order=2, fdr=True, signal_class="lfp")
    assert calls == [6], f"the six off-diagonal p-values go through the owner, got {calls}"


def test_directed_network_keeps_its_q_values_on_a_fixed_input():
    signals = np.random.default_rng(4).normal(size=(3, 800))
    q = directed_network(signals, method="granger", order=2, fdr=True, signal_class="lfp")["q_matrix"]
    off = ~np.eye(3, dtype=bool)
    np.testing.assert_allclose(
        q[off],
        [0.9662791037032177, 0.5622007263736049, 0.35949900918963834,
         0.9662791037032177, 0.5622007263736049, 0.9662791037032177],
        rtol=1e-12)


class TestGrangerSpectralBandPValues:
    def test_per_band_surrogate_p_not_identical_when_bands_differ(self):
        from scipy import signal

        rng = np.random.default_rng(42)
        fs = 1000.0
        n = 512
        t = np.arange(n) / fs
        carrier = np.sin(2 * np.pi * 12.0 * t)
        x = carrier + 0.05 * rng.normal(size=n)
        y = np.roll(carrier, 8) + 0.05 * rng.normal(size=n)
        # High band is uncoupled broadband noise only
        x += signal.filtfilt(*signal.butter(4, [40 / (fs / 2), 70 / (fs / 2)], btype="band"), rng.normal(size=n))
        y += signal.filtfilt(*signal.butter(4, [40 / (fs / 2), 70 / (fs / 2)], btype="band"), rng.normal(size=n))
        res = jnwb.granger_spectral(
            x, y, fs=fs, order=4, n_surrogates=60, rng=0,
            bands_hz={"low": (8.0, 16.0), "high": (40.0, 70.0)},
        signal_class="lfp", )
        p_low = res.per_band["low"]["p_surrogate"]
        p_high = res.per_band["high"]["p_surrogate"]
        assert p_low is not None and p_high is not None
        assert p_low < p_high


class TestJrsaMetricIdentity:
    def test_renamed_granger_metric_rejects_legacy_alias(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(3, 80))
        with pytest.raises(ValueError, match="granger_ssr_ftest"):
            jnwb.jrsa(x, x, metric="granger", stats=False)

    def test_granger_ssr_ftest_returns_f_statistic(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(80,))
        y = np.roll(x, 2) + 0.1 * rng.normal(size=(80,))
        res = jnwb.jrsa(x, y, metric="granger_ssr_ftest", stats=False)
        assert res.value > 0

    def test_renamed_te_metric_rejects_legacy_alias(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(3, 80))
        with pytest.raises(ValueError, match="transfer_entropy_histogram_nats"):
            jnwb.jrsa(x, x, metric="transfer_entropy", stats=False)

    def test_transfer_entropy_histogram_nats_differs_from_connectivity_bits(self):
        rng = np.random.default_rng(42)
        x = rng.normal(size=150)
        y = rng.normal(size=150)
        jr = jnwb.jrsa(x, y, metric="transfer_entropy_histogram_nats", stats=False)
        te = jnwb.transfer_entropy(x, y, n_surrogates=0, signal_class="lfp")
        assert not np.isclose(float(jr.value), float(te.x_to_y), rtol=0.05, atol=0.05)


class TestPsiNetworkFdrFamilyIsOneTestPerPair:
    """PSI returns one lead test per pair (``p_covers_both_directions``), written to both cells
    of ``p_matrix``. Correcting both cells counted every test twice: a family of N(N-1) where
    N(N-1)/2 tests ran. A test that passes while the defect stands would compare q against a
    correction of ``p_matrix[off]``; this one recomputes the correction on the upper triangle."""

    @pytest.mark.parametrize("fdr_method", ["bh", "by"])
    def test_q_is_the_upper_triangle_correction_mirrored(self, fdr_method):
        from jnwb.statistics._analysis import StatisticalAnalysis

        rng = np.random.default_rng(11)
        n_nodes, n_trials, n_times = 4, 20, 256
        x = rng.standard_normal((n_nodes, n_trials, n_times))
        for i in range(1, n_nodes):
            x[i, :, 3:] += 0.5 * i * x[i - 1, :, :-3]
        out = directed_network(x, method="psi", fs=1000.0, fdr=True, fdr_method=fdr_method,
                               signal_class="lfp")
        p, q = out["p_matrix"], out["q_matrix"]
        upper = np.triu_indices(n_nodes, k=1)
        assert np.all(np.isfinite(p[upper])), "fixture must give every pair a p-value"
        np.testing.assert_array_equal(p, p.T)  # one test per pair, written to both cells
        assert len(np.unique(p[upper])) > 1, "fixture must give distinct p-values"
        expected = StatisticalAnalysis.fdr_correct(p[upper], method=fdr_method)
        np.testing.assert_allclose(q[upper], expected, rtol=1e-12)
        np.testing.assert_array_equal(q, q.T)
        assert out["fdr_family_size"] == n_nodes * (n_nodes - 1) // 2


class TestTransferEntropyHistoryAndCountChecks:
    """The embedding reads ``max(k, delay + l - 1)`` leading samples (``_te_one_direction``);
    the length floor used ``max(k, delay * l)`` and refused trials long enough to estimate."""

    def test_a_trial_long_enough_for_the_embedding_is_accepted(self):
        rng = np.random.default_rng(3)
        x, y = rng.standard_normal((2, 30, 13))
        # (k, l, delay) = (1, 2, 2): the embedding starts at sample 3; 13 = 3 + 10 rows.
        res = transfer_entropy(x, y, k=1, l=2, delay=2, n_surrogates=0, signal_class="lfp")
        assert np.isfinite(res.x_to_y)
        with pytest.raises(ValueError, match="each trial has 12 samples"):
            transfer_entropy(x[:, :12], y[:, :12], k=1, l=2, delay=2, n_surrogates=0,
                             signal_class="lfp")

    @pytest.mark.parametrize("estimator", ["quantile", "uniform"])
    @pytest.mark.parametrize("bins", [1, 0])
    def test_fewer_than_two_bins_is_refused(self, estimator, bins):
        rng = np.random.default_rng(4)
        x, y = rng.standard_normal((2, 200))
        with pytest.raises(ValueError, match="bins"):
            transfer_entropy(x, y, estimator=estimator, bins=bins, n_surrogates=0,
                             signal_class="lfp")

    def test_a_negative_surrogate_count_is_refused(self):
        rng = np.random.default_rng(5)
        x, y = rng.standard_normal((2, 200))
        with pytest.raises(ValueError, match="n_surrogates"):
            transfer_entropy(x, y, n_surrogates=-1, signal_class="lfp")


class TestBinSpikesLabel:
    """bin_spikes label='center' (default) vs label='right'."""

    def test_label_center_is_default_and_bit_identical(self):
        from jnwb.connectivity import bin_spikes

        trains = [np.array([-0.05, 0.02, 0.08]), np.array([-0.03, 0.04])]
        out_def, t_def = bin_spikes(trains, window_s=(-0.1, 0.1), bin_ms=50.0, return_centers=True)
        out_ctr, t_ctr = bin_spikes(
            trains, window_s=(-0.1, 0.1), bin_ms=50.0, return_centers=True, label="center"
        )
        np.testing.assert_array_equal(out_def, out_ctr)
        np.testing.assert_array_equal(t_def, t_ctr)

        abs_spikes = np.array([0.95, 1.02, 1.08, 1.97, 2.04])
        starts = np.array([1.0, 2.0])
        a_def, ta_def = bin_spikes(
            abs_spikes, window_s=(-0.1, 0.1), bin_ms=50.0, trial_starts=starts, return_centers=True
        )
        a_ctr, ta_ctr = bin_spikes(
            abs_spikes,
            window_s=(-0.1, 0.1),
            bin_ms=50.0,
            trial_starts=starts,
            return_centers=True,
            label="center",
        )
        np.testing.assert_array_equal(a_def, a_ctr)
        np.testing.assert_array_equal(ta_def, ta_ctr)

    def test_label_right_shifts_labels_and_puts_t0_in_bin_zero(self):
        from jnwb.connectivity import bin_spikes

        # Interior spikes (-0.075, 0.025) stay in the same bins; spike at t == 0 lands in bin labelled 0.
        trains = [np.array([-0.075, 0.0, 0.025])]
        c_ctr, t_ctr = bin_spikes(
            trains, window_s=(-0.1, 0.1), bin_ms=50.0, return_centers=True, label="center"
        )
        c_rgt, t_rgt = bin_spikes(
            trains, window_s=(-0.1, 0.1), bin_ms=50.0, return_centers=True, label="right"
        )
        np.testing.assert_allclose(t_rgt - t_ctr, 0.025, rtol=1e-12, atol=0.0)
        assert c_ctr[0, 0] == c_rgt[0, 0] == 1.0
        assert c_ctr[0, 2] == 2.0 and c_rgt[0, 2] == 1.0
        idx_zero = int(np.argmin(np.abs(t_rgt)))
        assert t_rgt[idx_zero] == 0.0
        assert c_rgt[0, idx_zero] == 1.0

        # Trial-starts path
        a_ctr, ta_ctr = bin_spikes(
            np.array([0.925, 1.0, 1.025]),
            window_s=(-0.1, 0.1),
            bin_ms=50.0,
            trial_starts=np.array([1.0]),
            return_centers=True,
            label="center",
        )
        a_rgt, ta_rgt = bin_spikes(
            np.array([0.925, 1.0, 1.025]),
            window_s=(-0.1, 0.1),
            bin_ms=50.0,
            trial_starts=np.array([1.0]),
            return_centers=True,
            label="right",
        )
        np.testing.assert_allclose(ta_rgt - ta_ctr, 0.025, rtol=1e-12, atol=0.0)
        assert a_ctr[0, 0] == a_rgt[0, 0] == 1.0
        assert a_ctr[0, 2] == 2.0 and a_rgt[0, 2] == 1.0
        idx_zero_a = int(np.argmin(np.abs(ta_rgt)))
        assert ta_rgt[idx_zero_a] == 0.0
        assert a_rgt[0, idx_zero_a] == 1.0

    def test_invalid_label_raises(self):
        from jnwb.connectivity import bin_spikes

        with pytest.raises(ValueError, match="bin_spikes"):
            bin_spikes([np.array([0.0])], window_s=(-0.1, 0.1), bin_size_ms=50.0, label="left")


class TestConnectivityFastPathParity:
    @pytest.mark.parametrize("n_trials", [4, 10])
    @pytest.mark.parametrize("ridge", [0.0, 1e-3])
    def test_granger_surrogate_fast_path_and_rng_parity(self, n_trials, ridge):
        rng_data = np.random.default_rng(55 + n_trials)
        x = rng_data.normal(size=(n_trials, 150))
        y = np.zeros_like(x)
        y[:, 2:] = 0.6 * x[:, 1:-1] + 0.3 * rng_data.normal(size=(n_trials, 148))

        rng_a = np.random.default_rng(777)
        res_a = jnwb.granger(
            x, y, max_lag=3, n_surrogates=20, ridge=ridge, rng=rng_a, signal_class="lfp"
        )
        rng_b = np.random.default_rng(777)
        res_b = jnwb.granger(
            x, y, max_lag=3, n_surrogates=20, ridge=ridge, rng=rng_b, signal_class="lfp"
        )

        assert rng_a.bit_generator.state == rng_b.bit_generator.state
        np.testing.assert_allclose(res_a.x_to_y, res_b.x_to_y, rtol=1e-12, atol=0.0)
        np.testing.assert_allclose(res_a.y_to_x, res_b.y_to_x, rtol=1e-12, atol=0.0)
        np.testing.assert_allclose(res_a.p_x_to_y, res_b.p_x_to_y, rtol=1e-12, atol=0.0)
        np.testing.assert_allclose(res_a.p_y_to_x, res_b.p_y_to_x, rtol=1e-12, atol=0.0)

    def test_directed_network_granger_precomputed_parity(self):
        rng = np.random.default_rng(88)
        signals = rng.normal(size=(4, 8, 200))
        signals[1, :, 2:] += 0.55 * signals[0, :, 1:-1]
        signals[2, :, 2:] += 0.45 * signals[1, :, 1:-1]

        net = jnwb.directed_network(signals, method="granger", max_lag=3, n_jobs=1, signal_class="lfp")
        for i in range(4):
            for j in range(i + 1, 4):
                pair = jnwb.granger(signals[i], signals[j], max_lag=3, signal_class="lfp")
                np.testing.assert_allclose(net["matrix"][i, j], pair.x_to_y, rtol=1e-12, atol=1e-12)
                np.testing.assert_allclose(net["matrix"][j, i], pair.y_to_x, rtol=1e-12, atol=1e-12)
                np.testing.assert_allclose(net["p_matrix"][i, j], pair.p_x_to_y, rtol=1e-12, atol=1e-12)
                np.testing.assert_allclose(net["p_matrix"][j, i], pair.p_y_to_x, rtol=1e-12, atol=1e-12)

    @pytest.mark.parametrize("l_param,bins", [(1, 4), (2, 4), (4, 16)])
    def test_transfer_entropy_bincount_and_high_radix_rng_parity(self, l_param, bins):
        rng_data = np.random.default_rng(99 + l_param + bins)
        x = rng_data.normal(size=(4, 300))
        y = np.zeros_like(x)
        y[:, 1:] = 0.5 * x[:, :-1] + 0.5 * rng_data.normal(size=(4, 299))

        rng1 = np.random.default_rng(202)
        res1 = jnwb.transfer_entropy(
            x, y, k=1, l=l_param, delay=1, bins=bins, n_surrogates=20, rng=rng1, signal_class="lfp"
        )
        rng2 = np.random.default_rng(202)
        res2 = jnwb.transfer_entropy(
            x, y, k=1, l=l_param, delay=1, bins=bins, n_surrogates=20, rng=rng2, signal_class="lfp"
        )

        assert rng1.bit_generator.state == rng2.bit_generator.state
        np.testing.assert_allclose(res1.x_to_y, res2.x_to_y, rtol=1e-12, atol=0.0)
        np.testing.assert_allclose(res1.p_x_to_y, res2.p_x_to_y, rtol=1e-12, atol=0.0)


def test_granger_spectral_geweke_vectorized_parity():
    from jnwb.connectivity import _granger as granger_mod

    rng = np.random.default_rng(7)
    x = rng.standard_normal((8, 250))
    y = rng.standard_normal((8, 250))
    y[:, 1:] += 0.5 * x[:, :-1]

    res = granger_spectral(
        x, y, fs=500.0, order=2, n_freqs=64, n_surrogates=5,
        bands_hz="canonical", signal_class="lfp", rng=11,
    )
    a, sigma, _ = granger_mod._fit_var_matrix(
        [granger_mod._detrend_trials(x, "zscore"), granger_mod._detrend_trials(y, "zscore")],
        2,
    )
    freqs = res.spectrum["freqs"]
    yx_ref, xy_ref = granger_mod._spectral_gc_from_var(a, sigma, freqs, 500.0)
    np.testing.assert_allclose(res.spectrum["gc_x_to_y"], xy_ref, rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(res.spectrum["gc_y_to_x"], yx_ref, rtol=1e-12, atol=1e-15)


def test_granger_with_conditioning_and_surrogates():
    rng = np.random.default_rng(19)
    z = rng.standard_normal((10, 200))
    x = 0.6 * z + rng.standard_normal((10, 200))
    y = 0.5 * z + rng.standard_normal((10, 200))
    y[:, 1:] += 0.4 * x[:, :-1]

    res = granger(
        x, y, order=2, Z=z, n_surrogates=8, signal_class="lfp", rng=3,
    )
    assert np.isfinite(res.x_to_y)
    assert np.isfinite(res.y_to_x)
    assert 0.0 < res.p_x_to_y <= 1.0
    assert 0.0 < res.p_net <= 1.0


def test_net_surrogate_p_skips_adf_and_ljung_box(monkeypatch):
    from jnwb.connectivity import _granger as granger_mod, granger_time_reversed

    rng = np.random.default_rng(23)
    x = rng.standard_normal((6, 150))
    y = rng.standard_normal((6, 150))
    y[:, 1:] += 0.5 * x[:, :-1]

    def _forbid(*args, **kwargs):
        raise AssertionError("ADF/Ljung-Box must not run inside _net_surrogate_p")

    monkeypatch.setattr(granger_mod, "_series_diagnostics", _forbid)
    p = granger_mod._net_surrogate_p(
        x, y, order=2, n_surrogates=5,
        surrogate_rng=np.random.default_rng(0),
        detrend="zscore", signal_class="lfp",
    )
    assert 0.0 < p <= 1.0
    monkeypatch.undo()

    res = granger_time_reversed(x, y, order=2, n_surrogates=5, signal_class="lfp", rng=0)
    assert np.isclose(p, res.diagnostics["p_net_forward"], rtol=1e-12, atol=1e-15)


def test_discrete_mi_vectorized_parity():
    from jnwb.connectivity import _information as info_mod

    rng = np.random.default_rng(31)
    x = rng.integers(0, 12, size=500)
    y = (x + rng.integers(0, 3, size=500)) % 10

    _, xi = np.unique(x, return_inverse=True)
    _, yi = np.unique(y, return_inverse=True)
    joint = np.zeros((xi.max() + 1, yi.max() + 1), dtype=float)
    np.add.at(joint, (xi, yi), 1.0)
    p_xy = joint / len(x)
    p_x = p_xy.sum(axis=1)
    p_y = p_xy.sum(axis=0)
    mi_ref = sum(
        p_xy[i, j] * np.log2(p_xy[i, j] / (p_x[i] * p_y[j]))
        for i in range(p_xy.shape[0])
        for j in range(p_xy.shape[1])
        if p_xy[i, j] > 0
    )
    mi_fast = info_mod._discrete_mi_from_labels(x, y)
    np.testing.assert_allclose(mi_fast, mi_ref, rtol=1e-14, atol=0.0)
    assert info_mod._discrete_mi_from_labels(np.array([]), np.array([])) == 0.0

    st1 = np.sort(rng.uniform(0.0, 5.0, size=300))
    st2 = np.sort(rng.uniform(0.0, 5.0, size=300))
    assert np.isfinite(spike_mutual_information(st1, st2, time_window_s=(0.0, 5.0), bin_ms=10.0))


def test_psi_welch_segments_empty_bands_and_signature():
    from jnwb.connectivity import _psi as psi_mod

    rng = np.random.default_rng(41)
    a = rng.standard_normal((4, 103))
    segs = psi_mod._welch_segments(a, nperseg=20, noverlap=7)
    ref = []
    for tr in range(a.shape[0]):
        for start in range(0, a.shape[1] - 20 + 1, 13):
            ref.append(a[tr, start : start + 20])
    np.testing.assert_array_equal(segs, np.asarray(ref, dtype=float))

    with pytest.raises(ValueError, match="no segments"):
        psi_mod._welch_segments(a, nperseg=200, noverlap=10)

    x = rng.standard_normal((4, 200))
    y = rng.standard_normal((4, 200))
    with pytest.raises(ValueError, match="bands dict must not be empty"):
        phase_slope_index(x, y, fs=200.0, bands={}, signal_class="lfp")

    assert "weights" not in inspect.signature(jnwb.phase_slope_index).parameters
    assert "weights" not in inspect.signature(psi_mod._psi_from_spectra).parameters


def test_transfer_entropy_surrogates_and_mm_none():
    from jnwb.connectivity import transfer_entropy

    rng = np.random.default_rng(53)
    x = rng.standard_normal((8, 250))
    y = rng.standard_normal((8, 250))
    y[:, 2:] += 0.6 * x[:, :-2]

    for bc in ("mm", None):
        res = transfer_entropy(
            x, y, k=2, l=2, delay=2, bins=4,
            bias_correction=bc, n_surrogates=10, signal_class="lfp", rng=5,
        )
        assert np.isfinite(res.x_to_y)
        assert np.isfinite(res.y_to_x)
        assert 0.0 < res.p_x_to_y <= 1.0
        assert 0.0 < res.p_net <= 1.0


def test_bin_spikes_trial_starts_right_open_boundaries():
    trial_starts = np.array([0.03, 1.0, 2.0])
    spikes = np.array([
        0.02999999999999999,
        0.03,
        0.30,
        0.32999999999999996,
        0.33,
        1.0,
        1.155,
        1.30,
        2.055,
    ])
    counts = bin_spikes(
        spikes, window_s=(0.0, 0.3), bin_ms=10.0, trial_starts=trial_starts
    )
    assert counts.shape == (3, 30)
    assert counts[0, 0] == 1.0
    assert counts[0, 27] == 1.0
    assert counts[0, -1] == 1.0
    assert counts[0].sum() == 3.0
    assert counts[1, 0] == 1.0
    assert counts[1, 15] == 1.0
    assert counts[1].sum() == 2.0
    assert counts[2, 5] == 1.0
    assert counts[2].sum() == 1.0

    rates, centers = bin_spikes(
        spikes, window_s=(0.0, 0.3), bin_ms=10.0,
        trial_starts=trial_starts, output="rate", return_centers=True,
    )
    np.testing.assert_allclose(rates, counts / 0.01, rtol=1e-14)
    assert centers.shape == (30,)


def test_granger_nonparametric_signal_class_and_empty_bands():
    from jnwb.connectivity import granger_nonparametric

    rng = np.random.default_rng(1)
    x = rng.normal(size=(4, 1200))
    y = rng.normal(size=(4, 1200))
    with pytest.raises(ValueError, match="bands_hz"):
        granger_nonparametric(x, y, fs=1000.0, bands_hz={})
    with pytest.raises(ValueError, match="spikes"):
        granger_nonparametric(x, y, fs=1000.0, bands_hz={"beta": (15.0, 30.0)}, signal_class=("lfp", "spikes"))


def test_granger_qr_perm_direct_matches_perm_when_budget_exceeded(monkeypatch):
    from jnwb.connectivity import _granger as _g

    rng = np.random.default_rng(11)
    x = rng.normal(size=(12, 200))
    y = 0.5 * np.roll(x, 1, axis=1) + 0.5 * rng.normal(size=(12, 200))
    res_perm = _g.granger(x, y, order=2, n_surrogates=20, rng=7, signal_class="lfp")

    monkeypatch.setattr(_g, "_MAX_MQS_BYTES", 0)
    res_direct = _g.granger(x, y, order=2, n_surrogates=20, rng=7, signal_class="lfp")
    assert np.isclose(res_direct.x_to_y, res_perm.x_to_y, rtol=1e-12)
    assert np.isclose(res_direct.p_x_to_y, res_perm.p_x_to_y, rtol=1e-12)
    assert np.isclose(res_direct.p_y_to_x, res_perm.p_y_to_x, rtol=1e-12)


def test_spike_trains_csr_validation_and_negative_index():
    """R4-05: SpikeTrainsCSR rejects unsorted/non-finite spikes and supports negative indexing."""
    with pytest.raises(ValueError, match="sorted"):
        jnwb.SpikeTrainsCSR(np.array([0.5, 0.1]), np.array([0, 2]), np.array([0]))
    with pytest.raises(ValueError, match="finite"):
        jnwb.SpikeTrainsCSR(np.array([0.1, np.nan]), np.array([0, 2]), np.array([0]))

    csr = jnwb.SpikeTrainsCSR.from_trains([np.array([0.1]), np.array([0.2, 0.4])], unit_ids=[10, 20])
    np.testing.assert_allclose(csr.unit_spikes(-1), [0.2, 0.4])
    with pytest.raises(IndexError):
        csr.unit_spikes(5)
    with pytest.raises(IndexError):
        csr.unit_spikes(-3)
