"""Unit tests for jnwb.statistics's paired fire-probability testing primitives
(fires_in_window, fire_indicator, paired_fire_prob_test). Plain spike-time/onset
arrays and boolean pairs in; no session or condition semantics.
"""
from __future__ import annotations

import inspect
import pathlib
import sys

import numpy as np
import pytest

import pandas as pd

import jnwb
from jnwb._spread import percentile_interval
from jnwb.jrsa._inference import _bootstrap
from jnwb.statistics import (
    fires_in_window, fire_indicator, paired_fire_prob_test,
    rate_in_window, shuffle_pvalue_paired, shuffle_pvalue_unpaired,
    detect_trial_cycles, assign_subblock_quartiles, shuffle_r2_ci,
    cross_modal_comparison,
    clopper_pearson, mann_whitney_p_floor, exact_sign_flip, fdr_correct,
    StatisticalAnalysis,
)
from jnwb.statistics import (cluster_permutation_test)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath


class TestFiresInWindow:
    def test_spike_inside_window_returns_true(self):
        spikes = np.array([1.05])
        assert fires_in_window(spikes, onset_s=1.0, window_ms=(0.0, 100.0)) is True

    def test_no_spike_in_window_returns_false(self):
        spikes = np.array([5.0])
        assert fires_in_window(spikes, onset_s=1.0, window_ms=(0.0, 100.0)) is False

    def test_reversed_window_is_rejected(self):
        """INTENTIONAL BREAK (0.2.4): returned False, "did not fire", for an empty window."""
        spikes = np.array([1.0])
        with pytest.raises(ValueError, match="non-positive width"):
            fires_in_window(spikes, onset_s=1.0, window_ms=(100.0, 0.0))

    def test_exact_boundary_conditions_right_open(self):
        # Window: [1.0, 1.1) in seconds
        spikes_at_start = np.array([1.0])
        spikes_at_end = np.array([1.1])
        # Start boundary is INCLUDED
        assert fires_in_window(spikes_at_start, onset_s=1.0, window_ms=(0.0, 100.0)) is True
        # End boundary is EXCLUDED
        assert fires_in_window(spikes_at_end, onset_s=1.0, window_ms=(0.0, 100.0)) is False

    def test_adjacent_contiguous_windows_no_double_count(self):
        # Two contiguous windows: [0, 100) and [100, 200) ms relative to onset 1.0
        # A spike at 1.100 sits exactly on the boundary between window 1 and window 2
        spikes = np.array([1.1])
        in_w1 = fires_in_window(spikes, onset_s=1.0, window_ms=(0.0, 100.0))
        in_w2 = fires_in_window(spikes, onset_s=1.0, window_ms=(100.0, 200.0))
        assert in_w1 is False, "Boundary spike at upper edge of window 1 must be excluded"
        assert in_w2 is True, "Boundary spike at lower edge of window 2 must be included"


class TestRateInWindow:
    def test_rate_computation(self):
        # 2 spikes in 100ms window = 20 Hz
        spikes = np.array([1.02, 1.08])
        rate = rate_in_window(spikes, onset_s=1.0, window_ms=(0.0, 100.0))
        assert rate == pytest.approx(20.0)

    def test_exact_boundary_conditions_right_open(self):
        # Spike at start boundary is included, spike at end boundary is excluded
        spikes = np.array([1.0, 1.1])  # one at 1.0, one at 1.1
        # Window [1.0, 1.1): only the spike at 1.0 is counted (1 spike in 0.1s = 10 Hz)
        rate = rate_in_window(spikes, onset_s=1.0, window_ms=(0.0, 100.0))
        assert rate == pytest.approx(10.0)

    def test_adjacent_contiguous_windows_conservation(self):
        # Spikes at 1.0, 1.1, 1.15
        spikes = np.array([1.0, 1.1, 1.15])
        rate_w1 = rate_in_window(spikes, onset_s=1.0, window_ms=(0.0, 100.0))  # [1.0, 1.1) -> 1 spike = 10 Hz
        rate_w2 = rate_in_window(spikes, onset_s=1.0, window_ms=(100.0, 200.0))  # [1.1, 1.2) -> 2 spikes = 20 Hz
        rate_total = rate_in_window(spikes, onset_s=1.0, window_ms=(0.0, 200.0))  # [1.0, 1.2) -> 3 spikes = 15 Hz
        assert rate_w1 == pytest.approx(10.0)
        assert rate_w2 == pytest.approx(20.0)
        assert rate_total == pytest.approx(15.0)

    def test_no_spikes_is_a_zero_rate(self):
        assert rate_in_window(np.array([]), onset_s=1.0, window_ms=(0.0, 100.0)) == 0.0

    def test_reversed_or_empty_window_is_rejected(self):
        """INTENTIONAL BREAK (0.2.4): returned 0.0 Hz, a silent unit, for an undefined rate."""
        spikes = np.array([1.05])
        with pytest.raises(ValueError, match="non-positive width"):
            rate_in_window(spikes, onset_s=1.0, window_ms=(100.0, 0.0))
        with pytest.raises(ValueError, match="non-positive width"):
            rate_in_window(spikes, onset_s=1.0, window_ms=(50.0, 50.0))


class TestFireIndicator:
    def test_one_entry_per_onset(self):
        spikes = np.array([1.05, 3.5])
        onsets = np.array([1.0, 2.0, 3.0])
        out = fire_indicator(spikes, onsets, window_ms=(0.0, 600.0))
        np.testing.assert_array_equal(out, [True, False, True])


class TestPairedFireProbTest:
    def test_too_few_trials_returns_nan_p(self):
        result = paired_fire_prob_test(
            np.array([True]), np.array([False]), n_shuffles=10, n_bootstrap=10,
            rng=np.random.default_rng(0),
        )
        assert np.isnan(result["risk_difference"])
        assert np.isnan(result["p_value_fire_shuffle"]), result["p_value_fire_shuffle"]

    def test_all_target_none_null_has_max_risk_difference(self):
        rng = np.random.default_rng(0)
        fires_target = np.ones(20, dtype=bool)
        fires_null = np.zeros(20, dtype=bool)
        result = paired_fire_prob_test(fires_target, fires_null, n_shuffles=200, n_bootstrap=200, rng=rng)
        assert result["risk_difference"] == pytest.approx(1.0)
        assert result["p_fire_target"] == pytest.approx(1.0)
        assert result["p_fire_baseline"] == pytest.approx(0.0)
        assert result["p_value_fire_shuffle"] < 0.05

    def test_identical_arrays_give_zero_risk_difference(self):
        rng = np.random.default_rng(1)
        fires = rng.integers(0, 2, 30).astype(bool)
        result = paired_fire_prob_test(fires, fires, n_shuffles=100, n_bootstrap=100, rng=rng)
        assert result["risk_difference"] == pytest.approx(0.0)
        assert result["odds_ratio"] == pytest.approx(1.0)

    def test_returns_all_documented_keys(self):
        rng = np.random.default_rng(2)
        fires_target = rng.integers(0, 2, 15).astype(bool)
        fires_null = rng.integers(0, 2, 15).astype(bool)
        result = paired_fire_prob_test(fires_target, fires_null, n_shuffles=50, n_bootstrap=50, rng=rng)
        for key in ("p_fire_target", "p_fire_baseline", "risk_difference",
                    "risk_difference_ci_lo", "risk_difference_ci_hi", "odds_ratio",
                    "odds_ratio_ci_lo", "odds_ratio_ci_hi", "p_value_fire_shuffle", "n_trials"):
            assert key in result



class TestShufflePvaluePaired:
    def test_too_few_trials_is_undefined(self):
        """INTENTIONAL BREAK (0.2.4): returned (0.0, 1.0), which reads as a measured null result."""
        obs, p = shuffle_pvalue_paired(np.array([1.0]), np.array([2.0]), n_shuffles=10, rng=np.random.default_rng(0))
        assert np.isnan(obs) and np.isnan(p)

    def test_strong_paired_difference_is_significant_greater(self):
        rng = np.random.default_rng(0)
        a = np.full(20, 5.0)
        b = np.zeros(20)
        obs, p = shuffle_pvalue_paired(a, b, n_shuffles=500, rng=rng, alternative="greater")
        assert obs == pytest.approx(5.0)
        assert p < 0.05

    def test_identical_arrays_give_zero_observed_diff(self):
        rng = np.random.default_rng(1)
        a = rng.standard_normal(15)
        obs, p = shuffle_pvalue_paired(a, a, n_shuffles=100, rng=rng)
        assert obs == pytest.approx(0.0)


class TestShufflePvalueUnpaired:
    def test_too_few_trials_is_undefined(self):
        """INTENTIONAL BREAK (0.2.4): returned (0.0, 1.0), which reads as a measured null result."""
        obs, p = shuffle_pvalue_unpaired(np.array([1.0]), np.array([2.0]), n_shuffles=10, rng=np.random.default_rng(0))
        assert np.isnan(obs) and np.isnan(p)

    def test_strong_group_difference_is_significant(self):
        rng = np.random.default_rng(0)
        a = np.full(20, 5.0)
        b = np.zeros(20)
        obs, p = shuffle_pvalue_unpaired(a, b, n_shuffles=500, rng=rng, alternative="greater")
        assert obs == pytest.approx(5.0)
        assert p < 0.05


class TestDetectTrialCycles:
    def test_single_cluster_all_zero(self):
        df = pd.DataFrame({"start_time": [0.0, 1.0, 2.0, 3.0]})
        cycles = detect_trial_cycles(df)
        assert (cycles == 0).all()

    def test_large_gap_creates_new_cycle(self):
        df = pd.DataFrame({"start_time": [0.0, 1.0, 2.0, 1000.0, 1001.0, 1002.0]})
        cycles = detect_trial_cycles(df, gap_factor=5.0)
        assert list(cycles[:3]) == [0, 0, 0]
        assert list(cycles[3:]) == [1, 1, 1]

    def test_preserves_original_row_order(self):
        df = pd.DataFrame({"start_time": [2.0, 0.0, 1000.0, 1.0]})
        cycles = detect_trial_cycles(df, gap_factor=5.0)
        # rows 0,1,3 (times 2,0,1) are the early cluster; row 2 (time 1000) is the late one
        assert cycles[2] != cycles[0]
        assert cycles[0] == cycles[1] == cycles[3]

    def test_a_nan_start_time_is_refused_not_merged_into_one_cycle(self):
        # One NaN start made the median gap NaN, so no gap read as a break and all six trials
        # fell into cycle 0.
        df = pd.DataFrame({"start_time": [0.0, 1.0, np.nan, 1000.0, 1001.0, 1002.0]})
        with pytest.raises(ValueError, match=r"detect_trial_cycles: epochs_df\[start_time\]\[2\] is nan"):
            detect_trial_cycles(df, gap_factor=5.0)


class TestAssignSubblockQuartiles:
    def test_splits_into_requested_number_of_buckets(self):
        df = pd.DataFrame({"start_time": np.arange(8.0)})
        q = assign_subblock_quartiles(df, n_quantiles=4)
        assert set(q.tolist()) == {0, 1, 2, 3}
        assert list(q) == sorted(q)  # start_time already sorted -> buckets in order

    def test_bucket_reflects_temporal_order_not_row_order(self):
        df = pd.DataFrame({"start_time": [3.0, 1.0, 2.0, 0.0]})
        q = assign_subblock_quartiles(df, n_quantiles=4)
        # row 3 (time 0) is earliest -> bucket 0; row 0 (time 3) is latest -> bucket 3
        assert q[3] == 0
        assert q[0] == 3


class TestShuffleR2Ci:
    def test_perfect_correlation_gives_r2_near_one(self):
        rng = np.random.default_rng(0)
        y = np.array([0] * 15 + [1] * 15, dtype=float)
        score = np.concatenate([rng.normal(0.1, 0.05, 15), rng.normal(0.9, 0.05, 15)])
        result = shuffle_r2_ci(y, score, n_shuffle=500, random_state=0)
        assert result["r2_observed"] > 0.7
        assert result["p_val"] < 0.05

    def test_returns_all_documented_keys(self):
        rng = np.random.default_rng(0)
        y = rng.integers(0, 2, 20).astype(float)
        score = rng.standard_normal(20)
        result = shuffle_r2_ci(y, score, n_shuffle=50, random_state=1)
        for key in ("r2_observed", "r2_null_ci_lo", "r2_null_ci_hi", "r2_null_mean", "p_val", "n_shuffle"):
            assert key in result

    def test_groups_uses_within_group_scheme(self):
        y = np.array([0, 1, 0, 1], dtype=float)
        score = np.array([0.1, 0.9, 0.2, 0.8])
        groups = np.array([0, 0, 1, 1])
        result = shuffle_r2_ci(y, score, groups=groups, n_shuffle=50, random_state=0)
        assert "r2_observed" in result

    @pytest.mark.parametrize("const", [0.3, 0.1, 2.7, 1e-3, 0.5])
    def test_a_constant_score_has_no_r2_whatever_its_value(self, const):
        """np.std of a constant 0.3 is about 5.6e-17, not 0, so a spread test read that score as
        varying and reported r2 0.0 and p 1.0; 0.5, whose std is exactly 0, gave NaN."""
        y = np.array([0, 1] * 10, dtype=float)
        res = shuffle_r2_ci(y, np.full(y.size, const), n_shuffle=20, rng=0)
        assert any(k != "n_shuffle" for k in res), "the result holds no statistic, so the check below passes on nothing"
        assert all(np.isnan(v) for k, v in res.items()
                   if k not in ("n_shuffle", "scheme", "surrogate_seed_entropy")), res
        assert res["scheme"] == "global", "the null that ran is still named"
        assert res["surrogate_seed_entropy"] == 0, "the entropy that ran is still reported"
        # The same guard covers the label.
        res = shuffle_r2_ci(np.full(20, const), np.arange(20.0), n_shuffle=20, rng=0)
        assert np.isnan(res["r2_observed"]) and np.isnan(res["p_val"])
        # A real correlation is still estimated.
        score = y + np.random.default_rng(1).normal(0, 0.5, y.size)
        assert shuffle_r2_ci(y, score, n_shuffle=50, rng=0)["r2_observed"] == pytest.approx(
            0.7851, abs=1e-4)


class TestCrossModalComparison:
    def test_none_inputs_return_error(self):
        result = cross_modal_comparison(None, np.zeros(5))
        assert "error" in result

    def test_too_few_samples_return_error(self):
        result = cross_modal_comparison(np.array([1.0, 2.0]), np.array([1.0, 2.0]))
        assert "error" in result

    def test_perfectly_correlated_1d_signals(self):
        tfr = np.arange(10, dtype=float)
        spikes = np.arange(10, dtype=float)
        result = cross_modal_comparison(tfr, spikes)
        assert result["n_samples"] == 10
        assert result["correlation"]["parametric"]["statistic"] == pytest.approx(1.0, abs=1e-6)

    def test_reduces_3d_tfr_and_2d_spikes_to_1d(self):
        rng = np.random.default_rng(0)
        tfr = rng.standard_normal((4, 20, 3))   # freq x time x trials
        spikes = rng.standard_normal((20, 3))   # time x trials
        result = cross_modal_comparison(tfr, spikes)
        assert result["n_samples"] == 20
        assert "correlation" in result

    def test_default_bin_ms_none_reports_zero_lag_explicitly(self):
        tfr = np.arange(10, dtype=float)
        spikes = np.arange(10, dtype=float)
        result = cross_modal_comparison(tfr, spikes)
        assert result["lag_ms"] == 0.0
        assert result["lfp_leads_spikes"] is False

    def test_lag_sweep_recovers_known_shift_lfp_lags_spikes(self):
        # spikes[i] == tfr[i + shift]: the pattern appears in spikes first, in tfr `shift`
        # samples later -- tfr/LFP lags spikes, so lag_ms is positive and lfp_leads_spikes is
        # False. Verified empirically before writing this assertion (not assumed from doc prose).
        rng = np.random.default_rng(1)
        base = rng.standard_normal(200)
        bin_ms = 10.0
        shift_samples = 5
        tfr = base[:-shift_samples]
        spikes = base[shift_samples:]
        result = cross_modal_comparison(tfr, spikes, lag_range_ms=(-200, 200), bin_ms=bin_ms)
        assert result["lag_ms"] == pytest.approx(shift_samples * bin_ms)
        assert result["lfp_leads_spikes"] is False
        assert result["correlation"]["parametric"]["statistic"] == pytest.approx(1.0, abs=1e-6)

    def test_lag_sweep_recovers_known_shift_lfp_leads_spikes(self):
        # tfr[i] == spikes[i + shift]: the pattern appears in tfr first -- tfr/LFP leads
        # spikes, so lag_ms is negative and lfp_leads_spikes is True.
        rng = np.random.default_rng(4)
        base = rng.standard_normal(200)
        bin_ms = 10.0
        shift_samples = 5
        tfr = base[shift_samples:]
        spikes = base[:-shift_samples]
        result = cross_modal_comparison(tfr, spikes, lag_range_ms=(-200, 200), bin_ms=bin_ms)
        assert result["lag_ms"] == pytest.approx(-shift_samples * bin_ms)
        assert result["lfp_leads_spikes"] is True
        assert result["correlation"]["parametric"]["statistic"] == pytest.approx(1.0, abs=1e-6)

    def test_lag_sweep_zero_lag_when_signals_aligned(self):
        rng = np.random.default_rng(2)
        base = rng.standard_normal(100)
        result = cross_modal_comparison(base, base, lag_range_ms=(-100, 100), bin_ms=10.0)
        assert result["lag_ms"] == 0.0
        assert result["correlation"]["parametric"]["statistic"] == pytest.approx(1.0, abs=1e-6)

    @pytest.mark.parametrize("bad", [0, 0.0, -10.0, float("nan"), float("inf")])
    def test_a_bin_ms_that_is_not_a_positive_width_raises(self, bad):
        base = np.random.default_rng(3).standard_normal(100)
        with pytest.raises(ValueError, match="bin_ms must be a positive, finite"):
            cross_modal_comparison(base, base, bin_ms=bad, n_permutations=10, rng=0)


class TestClopperPearson:
    def test_known_values(self):
        # 0 successes out of 10 at alpha=0.05
        # lower bound is 0, upper bound is 1 - (alpha/2)**(1/n) = 1 - 0.025**0.1
        lo, hi = clopper_pearson(0, 10, alpha=0.05)
        assert lo == 0.0
        expected_hi = 1.0 - (0.025) ** 0.1
        assert hi == pytest.approx(expected_hi, abs=1e-6)

        # 10 successes out of 10 at alpha=0.05
        lo, hi = clopper_pearson(10, 10, alpha=0.05)
        assert hi == 1.0
        expected_lo = 0.025 ** 0.1
        assert lo == pytest.approx(expected_lo, abs=1e-6)

        # 5 out of 10 at alpha=0.05 (symmetric around 0.5)
        lo, hi = clopper_pearson(5, 10, alpha=0.05)
        assert 0.0 < lo < 0.5 < hi < 1.0
        assert (0.5 - lo) == pytest.approx(hi - 0.5, abs=1e-6)

    def test_statistical_analysis_method_equivalence(self):
        res1 = clopper_pearson(3, 10, alpha=0.10)
        res2 = StatisticalAnalysis.clopper_pearson(3, 10, alpha=0.10)
        assert res1 == res2

    def test_invalid_inputs_raise_value_error(self):
        with pytest.raises(ValueError, match="n must be >= 1"):
            clopper_pearson(0, 0)
        with pytest.raises(ValueError, match="n must be >= 1"):
            clopper_pearson(0, -5)
        with pytest.raises(ValueError, match="k must satisfy 0 <= k <= n"):
            clopper_pearson(-1, 10)
        with pytest.raises(ValueError, match="k must satisfy 0 <= k <= n"):
            clopper_pearson(11, 10)
        with pytest.raises(ValueError, match="alpha must be in"):
            clopper_pearson(5, 10, alpha=0.0)
        with pytest.raises(ValueError, match="alpha must be in"):
            clopper_pearson(5, 10, alpha=1.0)
        with pytest.raises(ValueError, match="alpha must be in"):
            clopper_pearson(5, 10, alpha=-0.05)
        with pytest.raises(ValueError, match="k and n must be exact integers"):
            clopper_pearson(2.5, 10)


class TestMannWhitneyPFloor:
    def test_known_floors(self):
        # n1=3, n2=3: comb(6, 3) = 20.
        # one-sided: 1/20 = 0.05. two-sided: 2/20 = 0.10
        assert mann_whitney_p_floor(3, 3, alternative="two-sided") == pytest.approx(0.10, abs=1e-12)
        assert mann_whitney_p_floor(3, 3, alternative="greater") == pytest.approx(0.05, abs=1e-12)
        assert mann_whitney_p_floor(3, 3, alternative="less") == pytest.approx(0.05, abs=1e-12)

        # n1=1, n2=1: comb(2, 1) = 2.
        # one-sided: 1/2 = 0.5. two-sided: min(1.0, 2/2) = 1.0
        assert mann_whitney_p_floor(1, 1, alternative="two-sided") == pytest.approx(1.0, abs=1e-12)
        assert mann_whitney_p_floor(1, 1, alternative="greater") == pytest.approx(0.5, abs=1e-12)

        # n1=4, n2=6: comb(10, 4) = 210.
        assert mann_whitney_p_floor(4, 6, alternative="two-sided") == pytest.approx(2.0 / 210.0, abs=1e-12)
        assert mann_whitney_p_floor(4, 6, alternative="greater") == pytest.approx(1.0 / 210.0, abs=1e-12)

    def test_symmetry_in_n1_n2(self):
        assert mann_whitney_p_floor(4, 7) == mann_whitney_p_floor(7, 4)

    def test_statistical_analysis_method_equivalence(self):
        assert StatisticalAnalysis.mann_whitney_p_floor(3, 5) == mann_whitney_p_floor(3, 5)

    def test_invalid_inputs_raise_value_error(self):
        with pytest.raises(ValueError, match="Sample sizes must be >= 1"):
            mann_whitney_p_floor(0, 5)
        with pytest.raises(ValueError, match="Sample sizes must be >= 1"):
            mann_whitney_p_floor(5, 0)
        with pytest.raises(ValueError, match="Sample sizes must be >= 1"):
            mann_whitney_p_floor(-1, 5)
        with pytest.raises(ValueError, match="alternative must be"):
            mann_whitney_p_floor(3, 3, alternative="invalid_tail")


class TestExactSignFlip:
    def test_tiny_direct_enumeration_n3(self):
        # diffs = [1.0, 2.0, 3.0]
        # 2^3 = 8 combinations:
        # sum of signs:
        # +++: 6 (mean 2)
        # ++-: 0 (mean 0)
        # +-+:-2 (mean -2/3)
        # +--:-4 (mean -4/3)
        # -++: 4 (mean 4/3)
        # -+-: 2 (mean 2/3)
        # --+: 0 (mean 0)
        # ---:-6 (mean -2)
        # obs_mean = 2.0.
        # greater (mean >= 2.0): only +++ -> 1/8 = 0.125
        # less (mean <= 2.0): all 8 -> 8/8 = 1.0
        # two-sided (|mean| >= 2.0): +++ and --- -> 2/8 = 0.25
        obs, p_two, p_floor = exact_sign_flip([1.0, 2.0, 3.0], alternative="two-sided")
        assert obs == pytest.approx(2.0, abs=1e-12)
        assert p_two == pytest.approx(0.25, abs=1e-12)
        assert p_floor == pytest.approx(0.25, abs=1e-12)

        obs, p_gt, p_floor_gt = exact_sign_flip([1.0, 2.0, 3.0], alternative="greater")
        assert p_gt == pytest.approx(0.125, abs=1e-12)
        assert p_floor_gt == pytest.approx(0.125, abs=1e-12)

        obs, p_lt, _ = exact_sign_flip([1.0, 2.0, 3.0], alternative="less")
        assert p_lt == pytest.approx(1.0, abs=1e-12)

    def test_the_monte_carlo_two_sided_floor_is_the_smallest_attainable_p(self):
        # 25 equal positive differences: no sign flip but the identity reaches the observed mean,
        # so each p is its smallest attainable value, and the floor must equal it.
        diffs = np.ones(25)
        assert diffs.size > 20, "fixture must take the Monte Carlo branch"
        for alt, expected in (("two-sided", 2.0 / 1001.0), ("greater", 1.0 / 1001.0)):
            _, p, p_floor = exact_sign_flip(diffs, alternative=alt, n_mc=1000, rng=0)
            assert p == pytest.approx(expected, rel=1e-12)
            assert p_floor == pytest.approx(expected, rel=1e-12)

    def test_direct_enumeration_with_zeros_and_ties(self):
        # diffs with zero and ties
        diffs = np.array([0.0, 2.0, -2.0, 4.0])
        # n = 4, 16 permutations
        obs, p_val, p_floor = exact_sign_flip(diffs, alternative="two-sided")
        assert obs == pytest.approx(1.0, abs=1e-12)
        assert p_floor == pytest.approx(2.0 / 16.0, abs=1e-12)

        # Independent enumeration check
        all_means = []
        for i in range(16):
            s = np.array([1.0 if (i >> b) & 1 else -1.0 for b in range(4)])
            all_means.append(np.mean(s * diffs))
        all_means = np.array(all_means)
        expected_p = float(np.mean(np.abs(all_means) >= abs(obs) - 1e-12))
        assert p_val == pytest.approx(expected_p, abs=1e-12)

    @pytest.mark.parametrize("n", [12, 30])
    def test_the_p_value_does_not_depend_on_the_units(self, n):
        """Differences of 1e-13..1e-11 are ordinary band powers in V^2/Hz; an absolute tie
        tolerance of 1e-12 counted every flip as a tie there, and p went from 0.0049 in
        uV^2/Hz to 1.0 for the same data. n = 30 takes the Monte Carlo branch."""
        base = np.random.default_rng(3).normal(0.8, 0.5, n)
        for alternative in ("two-sided", "greater", "less"):
            ps = {exact_sign_flip(base * scale, alternative=alternative, rng=7)[1]
                  for scale in (1.0, 1e-12, 1e12)}
            assert len(ps) == 1, (alternative, ps)

    def test_exact_sign_flip_n1(self):
        obs, p_val, p_floor = exact_sign_flip([5.0], alternative="two-sided")
        assert obs == 5.0
        assert p_val == 1.0  # |+5| >= 5 and |-5| >= 5
        assert p_floor == 1.0

        obs, p_gt, _ = exact_sign_flip([5.0], alternative="greater")
        assert p_gt == 0.5  # only +5 >= 5

    def test_n_greater_than_20_monte_carlo(self):
        rng = np.random.default_rng(123)
        # N = 25 (> 20)
        diffs = rng.normal(loc=1.0, scale=0.2, size=25)  # all positive -> strongly significant
        obs, p_val, p_floor = exact_sign_flip(diffs, alternative="two-sided", n_mc=1000, rng=42)
        assert obs == pytest.approx(np.mean(diffs), abs=1e-12)
        # With all positive differences, null sign flips will rarely match obs
        assert p_val < 0.01
        assert p_floor == pytest.approx(2.0 / 1001.0, abs=1e-12)

    def test_statistical_analysis_method_equivalence(self):
        res1 = exact_sign_flip([1.0, 2.0, 3.0])
        res2 = StatisticalAnalysis.exact_sign_flip([1.0, 2.0, 3.0])
        assert res1 == res2

    def test_invalid_inputs_raise_value_error(self):
        with pytest.raises(ValueError, match="diffs cannot be empty"):
            exact_sign_flip([])
        with pytest.raises(ValueError, match="finite numerical values"):
            exact_sign_flip([1.0, np.nan, 2.0])
        with pytest.raises(ValueError, match="finite numerical values"):
            exact_sign_flip([1.0, np.inf, 2.0])
        with pytest.raises(ValueError, match="alternative must be"):
            exact_sign_flip([1.0, 2.0], alternative="invalid")


class TestFDRCorrect:
    def test_standalone_matches_statistical_analysis(self):
        p_vals = [0.001, 0.01, 0.04, 0.05, 0.2]
        q1 = fdr_correct(p_vals)
        q2 = StatisticalAnalysis.fdr_correct(p_vals)
        np.testing.assert_allclose(q1, q2)

    def test_empty_input(self):
        q = fdr_correct([])
        assert len(q) == 0

    def test_monotonicity_and_bounds(self):
        p_vals = np.array([0.005, 0.01, 0.02, 0.03, 0.05, 0.1, 0.8])
        q = fdr_correct(p_vals)
        assert np.all(q >= p_vals)
        assert np.all(q <= 1.0)

    # By hand, m = 3. BH: sorted p 0.001, 0.04, 0.2 scale by 3/1, 3/2, 3/3 to 0.003, 0.06, 0.2,
    # already monotone. BY multiplies BH by 1 + 1/2 + 1/3 = 11/6.
    UNSORTED_P = [0.04, 0.001, 0.2]

    @pytest.mark.parametrize("correct", [fdr_correct, StatisticalAnalysis.fdr_correct])
    def test_q_values_come_back_in_input_order(self, correct):
        np.testing.assert_allclose(correct(self.UNSORTED_P), [0.06, 0.003, 0.2], rtol=1e-12)

    @pytest.mark.parametrize("correct", [fdr_correct, StatisticalAnalysis.fdr_correct])
    def test_by_is_benjamini_yekutieli_and_not_bh(self, correct):
        by = correct(self.UNSORTED_P, method="by")
        np.testing.assert_allclose(by, [0.11, 0.0055, 0.2 * 11 / 6], rtol=1e-12)
        assert not np.allclose(by, correct(self.UNSORTED_P, method="bh"))


# ── No key may assert a correction it did not apply ────────────────────
#
# These names are written out here on purpose. They are NOT read from
# `jnwb.statistics` -- not from the keys the exploratory wrappers strip, not from any
# tuple or map inside the module. A case set generated by the structure under test
# cannot reach a value that structure is missing.
#
# Fragments rather than the two names once reported, so that a newly invented
# `pval_corrected`, `bonferroni_p` or `p_adjusted` is caught by the same assertion
# instead of needing this list extended.
_CORRECTION_NAME_FRAGMENTS = (
    "fdr", "corrected", "adjusted", "bonferroni", "holm", "sidak", "qval", "q_value",
)

# Keys that do assert a correction and are entitled to, because
# `test_confirmatory_q_values_are_the_bh_transform` proves the correction happened.
_ENTITLED_CORRECTION_KEYS = frozenset({"q_parametric", "q_nonparametric", "q_matrix"})


def _name_asserts_a_correction(key: str) -> bool:
    low = key.lower()
    return low.startswith("q_") or any(frag in low for frag in _CORRECTION_NAME_FRAGMENTS)


def _walk_keys(obj, prefix=""):
    """Every key in a result, including keys of nested dicts.

    A defect can hide one level down as ``result['parametric']['fdr_pval']``; a top-level
    scan would report the result clean.
    """
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield prefix + str(k), str(k)
            yield from _walk_keys(v, prefix + str(k) + ".")


class TestNoKeyAssertsAnUncorrectedCorrection:
    """A key whose name asserts a correction must not carry an uncorrected value.

    What would make these pass while the invariant is violated: running them only on the
    ``exploratory_*`` wrappers. Those wrappers strip keys on the way out, so a badly named
    key reintroduced in ``compare_groups`` would be popped before any assertion saw it.
    The raw producers are therefore asserted directly, and the wrappers separately.
    """

    RNG = np.random.default_rng(0)
    G1 = np.random.default_rng(11).normal(0.0, 1.0, 40)
    G2 = np.random.default_rng(12).normal(1.4, 1.0, 40)
    X = np.random.default_rng(13).normal(size=60)
    Y = 0.6 * X + np.random.default_rng(14).normal(size=60) * 0.8
    GROUPS = {
        "a": np.random.default_rng(15).normal(0.0, 1.0, 30),
        "b": np.random.default_rng(16).normal(1.0, 1.0, 30),
        "c": np.random.default_rng(17).normal(2.0, 1.0, 30),
    }
    HYP = "group 1 differs from group 2"

    def _raw_producers(self):
        return {
            "compare_groups": StatisticalAnalysis.compare_groups(self.G1, self.G2),
            "compare_groups(paired=True)": StatisticalAnalysis.compare_groups(
                self.G1, self.G2, paired=True
            ),
            "compare_multiple_groups": StatisticalAnalysis.compare_multiple_groups(self.GROUPS),
            "correlate": StatisticalAnalysis.correlate(self.X, self.Y),
        }

    def _wrappers(self):
        return {
            "exploratory_compare": StatisticalAnalysis.exploratory_compare(self.G1, self.G2),
            "exploratory_correlate": StatisticalAnalysis.exploratory_correlate(self.X, self.Y),
            "exploratory_multi": StatisticalAnalysis.exploratory_multi(self.GROUPS),
            "confirmatory_compare": StatisticalAnalysis.confirmatory_compare(
                self.G1, self.G2, hypothesis=self.HYP
            ),
        }

    def test_the_walker_actually_reaches_the_keys(self):
        """Guard against a vacuous pass: a walker returning nothing satisfies every
        assertion below without inspecting anything."""
        seen = [path for path, _ in _walk_keys(self._raw_producers()["compare_groups"])]
        assert len(seen) >= 20, f"walker reached only {len(seen)} keys: {seen}"
        assert "parametric.pval" in seen, seen
        assert "multiple_comparison.applied" in seen, seen

    def test_the_detector_would_recognise_the_reported_names(self):
        """Guard against a vacuous pass: a detector that recognises nothing also passes."""
        for name in ("fdr_pval_parametric", "fdr_pval_nonparametric", "pval_corrected",
                     "bonferroni_p", "p_adjusted", "q_parametric"):
            assert _name_asserts_a_correction(name), name
        for name in ("pval", "parametric", "non_parametric", "multiple_comparison",
                     "statistic", "significant_parametric", "mean_diff_ci"):
            assert not _name_asserts_a_correction(name), name

    @pytest.mark.parametrize("where", ["compare_groups", "compare_groups(paired=True)",
                                       "compare_multiple_groups", "correlate"])
    def test_raw_producers_return_no_correction_asserting_key(self, where):
        result = self._raw_producers()[where]
        offenders = [
            path for path, leaf in _walk_keys(result)
            if _name_asserts_a_correction(leaf) and leaf not in _ENTITLED_CORRECTION_KEYS
        ]
        assert not offenders, (
            f"{where} returns {offenders}: a key whose name asserts a correction, from a "
            f"function that applies none."
        )

    @pytest.mark.parametrize("where", ["exploratory_compare", "exploratory_correlate",
                                       "exploratory_multi", "confirmatory_compare"])
    def test_wrappers_return_no_unentitled_correction_asserting_key(self, where):
        result = self._wrappers()[where]
        offenders = [
            path for path, leaf in _walk_keys(result)
            if _name_asserts_a_correction(leaf) and leaf not in _ENTITLED_CORRECTION_KEYS
        ]
        assert not offenders, f"{where} returns {offenders}"

    def test_confirmatory_q_values_are_the_bh_transform(self):
        """The anti-mirror check: the two entitled keys must carry corrected values.

        Benjamini-Hochberg over a family of two is written out here rather than obtained
        from ``fdr_correct``, so this fails if ``confirmatory_compare`` is ever changed to
        mirror its raw p-values under the ``q_`` names -- which is the shape that was reported.
        """
        res = StatisticalAnalysis.confirmatory_compare(self.G1, self.G2, hypothesis=self.HYP)
        p_param = res["parametric"]["pval"]
        p_nonparam = res["non_parametric"]["pval"]
        lo, hi = sorted((p_param, p_nonparam))
        # Without this guard the fixture could drift to one where BH leaves both p-values
        # untouched, and every assertion below would hold for a mirroring implementation.
        assert 2.0 * lo < hi, (
            f"fixture no longer discriminates: BH over ({lo}, {hi}) does not move the "
            f"smaller p, so a mirroring implementation would pass this test"
        )
        if p_param < p_nonparam:
            assert res["q_parametric"] == pytest.approx(2.0 * p_param)
            assert res["q_nonparametric"] == pytest.approx(p_nonparam)
            assert res["q_parametric"] != pytest.approx(p_param)
        else:
            assert res["q_nonparametric"] == pytest.approx(2.0 * p_nonparam)
            assert res["q_parametric"] == pytest.approx(p_param)
            assert res["q_nonparametric"] != pytest.approx(p_nonparam)

    def test_no_wrapper_silently_strips_a_badly_named_key(self):
        """The strip must not become a place defects go to hide.

        ``exploratory_compare`` used to pop ``fdr_pval_parametric`` and
        ``fdr_pval_nonparametric`` -- names nothing in the package assigns. Popping a
        wrongly named key is indistinguishable from never producing one, so the wrapper
        would have concealed a reintroduction in ``compare_groups`` from every assertion
        made on the wrapper's own return.
        """
        from tests._sources import read_sources, unread_by

        for source in read_sources("statistics-keys", "jnwb.statistics"):
            src = source.text
            assert "fdr_pval_parametric" not in src, (
                f"{source.path.name} still names a key no code path assigns; a reader takes "
                "the name for a returned value, which is how the defect was reported"
            )
            assert "fdr_pval_nonparametric" not in src, source.path.name
        assert unread_by("statistics-keys", "jnwb.statistics") == []


# ── The caller names the primary test ──────────────────────────────────

class TestCallerNamesThePrimaryTest:
    """How many tests were performed must be the caller's to declare.

    A pre-registered family budget is a statement about tests performed. Filtering a dual
    result on the way out would satisfy every key-presence assertion below while still
    performing two tests, so ``test_the_unselected_test_is_never_executed`` checks the
    call and not the return.
    """

    G1 = np.random.default_rng(21).normal(0.0, 1.0, 40)
    G2 = np.random.default_rng(22).normal(1.3, 1.0, 40)
    GROUPS = {
        "a": np.random.default_rng(23).normal(0.0, 1.0, 25),
        "b": np.random.default_rng(24).normal(1.0, 1.0, 25),
        "c": np.random.default_rng(25).normal(2.0, 1.0, 25),
    }

    def _call(self, func_name, test):
        if func_name == "compare_groups":
            return StatisticalAnalysis.compare_groups(self.G1, self.G2, test=test)
        if func_name == "compare_multiple_groups":
            return StatisticalAnalysis.compare_multiple_groups(self.GROUPS, test=test)
        if func_name == "exploratory_compare":
            return StatisticalAnalysis.exploratory_compare(self.G1, self.G2, test=test)
        if func_name == "exploratory_multi":
            return StatisticalAnalysis.exploratory_multi(self.GROUPS, test=test)
        raise AssertionError(func_name)

    def _call_with_no_test_argument(self, func_name):
        """Deliberately omits ``test=``. Passing ``test="both"`` here would exercise the
        argument and not the default, so a changed default would go unnoticed -- which is
        what this test did until mutant N2 walked through it."""
        if func_name == "compare_groups":
            return StatisticalAnalysis.compare_groups(self.G1, self.G2)
        if func_name == "compare_multiple_groups":
            return StatisticalAnalysis.compare_multiple_groups(self.GROUPS)
        if func_name == "exploratory_compare":
            return StatisticalAnalysis.exploratory_compare(self.G1, self.G2)
        if func_name == "exploratory_multi":
            return StatisticalAnalysis.exploratory_multi(self.GROUPS)
        raise AssertionError(func_name)

    ALL = ["compare_groups", "compare_multiple_groups",
           "exploratory_compare", "exploratory_multi"]

    @pytest.mark.parametrize("func_name", ALL)
    def test_the_parameter_exists_and_defaults_to_both(self, func_name):
        """The signature, not the docstring: the reported defect was that no parameter selects."""
        import inspect

        target = getattr(StatisticalAnalysis, func_name)
        param = inspect.signature(target).parameters.get("test")
        assert param is not None, f"{func_name} still has no test= parameter"
        assert param.kind is param.KEYWORD_ONLY, (
            f"{func_name}: test must be keyword-only, or it captures a positional "
            f"argument callers already pass"
        )
        assert param.default == "both", (
            f"{func_name}: the default must stay 'both'; changing it is a behaviour "
            f"change that belongs in CHANGELOG.md"
        )

    @pytest.mark.parametrize("func_name", ALL)
    def test_default_is_unchanged_dual_reporting(self, func_name):
        """Called without ``test=``: the existing behaviour of every caller that predates
        this parameter."""
        result = self._call_with_no_test_argument(func_name)
        assert "parametric" in result
        assert "non_parametric" in result
        assert "significant_parametric" in result
        assert "significant_nonparametric" in result

    @pytest.mark.parametrize("func_name", ALL)
    def test_passing_both_explicitly_matches_passing_nothing(self, func_name):
        assert set(self._call_with_no_test_argument(func_name)) == set(self._call(func_name, "both"))

    @pytest.mark.parametrize("func_name", ALL)
    def test_naming_parametric_returns_none_of_the_other_test(self, func_name):
        """Discriminator: a call naming one test that returns the other's
        keys must fail."""
        result = self._call(func_name, "parametric")
        assert "parametric" in result
        assert "non_parametric" not in result
        assert "significant_parametric" in result
        assert "significant_nonparametric" not in result

    @pytest.mark.parametrize("func_name", ALL)
    def test_naming_nonparametric_returns_none_of_the_other_test(self, func_name):
        result = self._call(func_name, "nonparametric")
        assert "non_parametric" in result
        assert "parametric" not in result
        assert "significant_nonparametric" in result
        assert "significant_parametric" not in result

    @pytest.mark.parametrize("func_name", ["compare_groups", "compare_multiple_groups"])
    def test_the_result_records_how_many_tests_were_spent(self, func_name):
        assert self._call(func_name, "both")["multiple_comparison"]["n_tests"] == 2
        assert self._call(func_name, "parametric")["multiple_comparison"]["n_tests"] == 1
        assert self._call(func_name, "nonparametric")["multiple_comparison"]["n_tests"] == 1

    @pytest.mark.parametrize("func_name", ALL)
    @pytest.mark.parametrize("bad", ["", "para", "non_parametric", "BOTH", None, 1, True])
    def test_an_unrecognised_test_name_is_refused(self, func_name, bad):
        """No silent fallback to 'both'. An unrecognised name that quietly ran two tests
        would be a substitution of the same kind."""
        with pytest.raises(ValueError, match="test must be one of"):
            self._call(func_name, bad)

    @pytest.mark.parametrize(
        "test,skipped_callable,partner",
        [
            ("parametric", "mannwhitneyu", "nonparametric"),
            ("nonparametric", "ttest_ind", "parametric"),
        ],
    )
    def test_the_unselected_test_is_never_executed(
        self, monkeypatch, test, skipped_callable, partner
    ):
        """The count of tests performed, not the count of keys returned.

        The sabotage is asserted live before it is relied on: with the estimator patched
        to raise, ``test='both'`` must raise. Without that half, a patch that silently
        failed to attach would make this test pass against an implementation that
        computes both tests and filters the result.
        """
        import jnwb.statistics as statistics_module

        def boom(*args, **kwargs):
            raise AssertionError(f"{skipped_callable} was called for test={test!r}")

        monkeypatch.setattr(statistics_module.stats, skipped_callable, boom)

        with pytest.raises(AssertionError, match=skipped_callable):
            StatisticalAnalysis.compare_groups(self.G1, self.G2, test="both")
        with pytest.raises(AssertionError, match=skipped_callable):
            StatisticalAnalysis.compare_groups(self.G1, self.G2, test=partner)

        result = StatisticalAnalysis.compare_groups(self.G1, self.G2, test=test)
        assert "parametric" in result or "non_parametric" in result

    def test_selecting_one_test_does_not_change_that_test_s_numbers(self):
        """Selection must not be a different estimator wearing the same name."""
        both = StatisticalAnalysis.compare_groups(self.G1, self.G2)
        only_p = StatisticalAnalysis.compare_groups(self.G1, self.G2, test="parametric")
        only_np = StatisticalAnalysis.compare_groups(self.G1, self.G2, test="nonparametric")
        assert only_p["parametric"] == both["parametric"]
        assert only_np["non_parametric"] == both["non_parametric"]

    def test_confirmatory_still_gets_both_p_values_for_its_family(self):
        """``confirmatory_compare`` corrects across the two dual p-values, so it must keep
        requesting both whatever this parameter now permits."""
        res = StatisticalAnalysis.confirmatory_compare(
            self.G1, self.G2, hypothesis="group 1 differs from group 2"
        )
        assert "parametric" in res and "non_parametric" in res
        assert "q_parametric" in res and "q_nonparametric" in res


# ── The caller names the correlation ─────────────────────────────────────────

class TestCallerNamesTheCorrelation:
    """`correlate` and `exploratory_correlate` take `method=`, so the number of correlations
    performed is the caller's to declare.

    What would pass while the invariant is violated: computing both and filtering the return.
    Every key assertion holds for that, so `test_the_unnamed_correlation_is_never_computed`
    checks the call, and it first proves its sabotage is live.
    """

    X = np.random.default_rng(31).normal(size=70)
    Y = np.exp(0.8 * X) + np.random.default_rng(32).normal(size=70) * 0.3
    FUNCS = ["correlate", "exploratory_correlate"]

    @staticmethod
    def _call(func_name, *args, **kwargs):
        return getattr(StatisticalAnalysis, func_name)(*args, **kwargs)

    @pytest.mark.parametrize("func_name", FUNCS)
    def test_the_parameter_is_keyword_only_and_defaults_to_both(self, func_name):
        import inspect

        param = inspect.signature(getattr(StatisticalAnalysis, func_name)).parameters.get("method")
        assert param is not None, f"{func_name} has no method= parameter"
        assert param.kind is param.KEYWORD_ONLY
        assert param.default == "both"

    @pytest.mark.parametrize("func_name", FUNCS)
    def test_both_is_the_scipy_pair_and_equals_passing_nothing(self, func_name):
        """Value-identical to the dual report: each statistic is scipy's own, and passing
        nothing is the same result as naming "both" (a changed default would split them)."""
        from scipy import stats as sps

        silent = self._call(func_name, self.X, self.Y)
        named = self._call(func_name, self.X, self.Y, method="both")
        assert silent == named
        r, p = sps.pearsonr(self.X, self.Y)
        rho, p_rho = sps.spearmanr(self.X, self.Y)
        assert silent["parametric"]["statistic"] == float(r)
        assert silent["parametric"]["pval"] == float(p)
        assert silent["non_parametric"]["statistic"] == float(rho)
        assert silent["non_parametric"]["pval"] == float(p_rho)
        # The exploratory wrapper strips the multiple_comparison block; the producer keeps it.
        if func_name == "correlate":
            assert silent["multiple_comparison"]["n_tests"] == 2

    @pytest.mark.parametrize("func_name", FUNCS)
    @pytest.mark.parametrize(
        "method, kept, dropped",
        [("pearson", "parametric", "non_parametric"),
         ("spearman", "non_parametric", "parametric")],
    )
    def test_naming_one_returns_only_its_statistic(self, func_name, method, kept, dropped):
        both = self._call(func_name, self.X, self.Y)
        one = self._call(func_name, self.X, self.Y, method=method)
        assert one[kept] == both[kept], "naming one must not change its numbers"
        assert dropped not in one
        flag = {"parametric": "significant_parametric",
                "non_parametric": "significant_nonparametric"}
        assert flag[kept] in one and flag[dropped] not in one
        if func_name == "correlate":
            assert one["multiple_comparison"]["n_tests"] == 1

    @pytest.mark.parametrize(
        "method, skipped, partner",
        [("pearson", "spearmanr", "spearman"), ("spearman", "pearsonr", "pearson")],
    )
    def test_the_unnamed_correlation_is_never_computed(self, monkeypatch, method, skipped, partner):
        import jnwb.statistics as statistics_module

        def boom(*args, **kwargs):
            raise AssertionError(f"{skipped} was called for method={method!r}")

        monkeypatch.setattr(statistics_module.stats, skipped, boom)
        with pytest.raises(AssertionError, match=skipped):
            StatisticalAnalysis.correlate(self.X, self.Y, method=partner)
        with pytest.raises(AssertionError, match=skipped):
            StatisticalAnalysis.correlate(self.X, self.Y)
        StatisticalAnalysis.correlate(self.X, self.Y, method=method)

    @pytest.mark.parametrize("func_name", FUNCS)
    @pytest.mark.parametrize("bad", ["", "Pearson", "kendall", "parametric", "BOTH", None, 1, True])
    def test_an_unknown_method_is_refused(self, func_name, bad):
        with pytest.raises(ValueError, match="method must be one of"):
            self._call(func_name, self.X, self.Y, method=bad)

    def test_an_unknown_method_is_refused_even_when_there_is_too_little_data(self):
        """The insufficient-sample return must not swallow a misspelt method."""
        with pytest.raises(ValueError, match="method must be one of"):
            StatisticalAnalysis.correlate([1.0, 2.0], [2.0, 1.0], method="kendall")


# ── Permutation_test is a flat shuffle and must say so ─────────────────

def _confounded_grouped_design():
    """Two sessions, zero true condition effect, conditions unbalanced across sessions.

    The marginal difference between the conditions is entirely session artifact, so a
    shuffle that ignores sessions must find it and one that respects them must not.
    """
    rng = np.random.default_rng(789)
    s0_a = rng.normal(0.0, 0.5, 12)
    s0_b = rng.normal(0.0, 0.5, 4)
    s1_a = rng.normal(6.0, 0.5, 4)
    s1_b = rng.normal(6.0, 0.5, 12)
    x = np.concatenate([s0_a, s1_a])
    y = np.concatenate([s0_b, s1_b])
    groups = np.concatenate([[0] * 12 + [1] * 4, [0] * 4 + [1] * 12])
    return x, y, groups


class TestPermutationTestIsFlatAndSaysSo:
    """A caller reading only this method's own documentation must not be able to
    apply it to grouped data believing it is correct."""

    def test_a_flat_shuffle_and_a_within_group_shuffle_disagree_materially(self):
        """The premise, measured. Without this the docstring assertion below would be
        guarding a claim nobody checked.
        """
        import jnwb

        x, y, groups = _confounded_grouped_design()

        flat = StatisticalAnalysis.permutation_test(
            x, y, n_permutations=2000, rng=np.random.default_rng(0)
        )

        values = np.concatenate([x, y])
        labels = np.array(["A"] * len(x) + ["B"] * len(y))
        observed = values[labels == "A"].mean() - values[labels == "B"].mean()
        wrng = np.random.default_rng(0)
        null = np.empty(2000)
        for i in range(2000):
            perm = jnwb.permute_labels(labels, groups=groups, scheme="within_group", rng=wrng)
            null[i] = values[perm == "A"].mean() - values[perm == "B"].mean()
        p_within = (1 + int(np.sum(np.abs(null) >= abs(observed)))) / 2001.0

        assert flat["observed_difference"] == pytest.approx(observed)
        # The true condition effect is zero, so the flat result is a false positive.
        assert flat["significant"], "flat shuffle should falsely find the session artifact"
        assert p_within > 0.05, "within-group shuffle should not reject a true null"
        # Not merely a different p: a differently shaped null.
        assert null.std() < 0.5 * flat["perm_std"], (
            f"null widths {null.std()} vs {flat['perm_std']} are not materially different"
        )

    def test_either_it_accepts_grouping_or_its_docstring_refuses_grouped_data(self):
        """Written as an implication so that adding grouping later does not make this
        test wrong -- it makes the first branch true instead.

        What would make a weaker version of this pass while the invariant is violated:
        checking for the word 'group'. The unrepaired docstring read "difference between
        two groups", so ``"group" in doc`` was already true and said nothing about nesting.
        The fragments below are therefore phrases that only a real refusal contains.
        """
        import inspect

        sig = inspect.signature(StatisticalAnalysis.permutation_test)
        if "groups" in sig.parameters or "scheme" in sig.parameters:
            pytest.skip("permutation_test now accepts grouping; the docstring rule is moot")

        doc = inspect.getdoc(StatisticalAnalysis.permutation_test) or ""
        low = doc.lower()
        assert "do not use it on grouped or nested data" in low, (
            "the docstring must refuse grouped data in words, not merely describe a shuffle"
        )
        assert "permute_labels" in doc, (
            "the docstring must name the tool that does handle grouping"
        )
        assert "within_group" in doc
        assert "nested" in low

    def test_the_refusal_is_reachable_from_the_object_a_caller_inspects(self):
        """``help()`` and ``?`` read ``__doc__`` on the underlying function."""
        import inspect

        doc = inspect.getdoc(StatisticalAnalysis.permutation_test)
        assert doc is not None and len(doc) > 200
        assert doc == inspect.getdoc(StatisticalAnalysis.__dict__["permutation_test"].__func__)


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(
    "groups",
    [
        {"a": np.ones(5), "b": np.ones(5), "c": np.ones(5)},
        {"a": np.array([]), "b": np.arange(5.0), "c": np.arange(5.0) + 1},
    ],
    ids=["identical-constant", "one-empty"],
)
def test_a_multi_group_comparison_with_no_test_reports_nan(groups):
    """ANOVA and Kruskal-Wallis with no estimate are NaN, not statistic 0.0 and p 1.0."""
    res = StatisticalAnalysis.exploratory_multi(groups)
    for block in ("parametric", "non_parametric"):
        assert np.isnan(res[block]["statistic"]) and np.isnan(res[block]["pval"])
    assert np.isnan(res["parametric"]["effect_size"])
    assert np.isnan(res["parametric"]["df_between"]) and np.isnan(res["parametric"]["df_within"])
    assert res["group_sizes"] == [len(g) for g in groups.values()]
    assert res["significant_parametric"] is False and res["significant_nonparametric"] is False
    # A defined ANOVA keeps its integer degrees of freedom.
    defined = StatisticalAnalysis.exploratory_multi(
        {"a": np.arange(5.0), "b": np.arange(5.0) + 1, "c": np.arange(5.0) + 3}
    )["parametric"]
    assert (defined["df_between"], defined["df_within"]) == (2, 12)
    assert type(defined["df_between"]) is int and type(defined["df_within"]) is int


@pytest.mark.filterwarnings("ignore")
def test_one_observation_per_group_has_no_anova_but_an_eta_squared_of_one():
    """With one value per group every deviation lies between groups, so the ANOVA has no
    within-group variance to test against while eta_squared is 1.0; the changelog entry for the
    no-estimate case says so rather than calling eta_squared NaN."""
    import pathlib

    res = StatisticalAnalysis.compare_multiple_groups(
        {"a": np.array([1.0]), "b": np.array([2.0]), "c": np.array([4.0])}
    )["parametric"]
    assert np.isnan(res["statistic"]) and np.isnan(res["pval"])
    assert np.isnan(res["df_between"]) and np.isnan(res["df_within"])
    assert res["effect_size_name"] == "eta_squared" and res["effect_size"] == 1.0

    # Released blocks move from CHANGELOG.md to the archive, so both are read.
    root = pathlib.Path(__file__).resolve().parents[1]
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8") + (
        root / "artifacts" / "archive" / "changelog_archive.md").read_text(encoding="utf-8")
    entry = changelog.split("  - `compare_multiple_groups` and `exploratory_multi`", 1)[1]
    entry = entry.split("\n  - ", 1)[0]
    assert "`eta_squared` is 1.0" in " ".join(entry.split()), entry


# np.std and np.var of a constant 0.3 are about 1e-17, not 0: the mean of ten 0.3 is not 0.3 in
# floating point. Each case below pairs values whose spread is exactly 0 (0.5, 1.0, 0.0) with
# values whose computed spread is not (0.3, 0.1, 2.7, 1e-3); both must give the same answer.
@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("a, b", [(0.3, 0.3), (0.1, 0.1), (2.7, 2.7), (1e-3, 1e-3), (0.5, 0.5)])
def test_identical_constant_groups_have_no_t_test_whatever_the_value(a, b):
    res = StatisticalAnalysis.exploratory_compare(np.full(10, a), np.full(10, b), n_bootstrap=20)
    par = res["parametric"]
    assert all(np.isnan(par[k]) for k in ("statistic", "pval", "df", "effect_size")), par
    assert type(par["df"]) is float and res["significant_parametric"] is False


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("a, b, n_a", [(0.3, 0.7, 10), (0.3, 0.7, 3), (0.1, 2.7, 4),
                                        (0.5, 1.0, 10)])
def test_distinct_constant_groups_give_an_unbounded_t_whatever_the_value(a, b, n_a):
    """Zero within-group spread and a non-zero difference: t is -inf and p 0.0, as scipy gives
    when the spread computes to exactly 0, and Cohen's d, whose SD is zero, is NaN."""
    par = StatisticalAnalysis.compare_groups(np.full(n_a, a), np.full(10, b),
                                             n_bootstrap=20)["parametric"]
    assert par["statistic"] == -np.inf and par["pval"] == 0.0, par
    assert par["df"] == n_a + 8 and type(par["df"]) is int
    assert np.isnan(par["effect_size"])


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("a, b", [(0.3, 0.0), (2.7, 0.1), (0.5, 0.0)])
def test_a_constant_paired_difference_gives_an_unbounded_t_whatever_the_value(a, b):
    par = StatisticalAnalysis.compare_groups(np.full(10, a), np.full(10, b), paired=True,
                                             n_bootstrap=20)["parametric"]
    assert par["statistic"] == np.inf and par["pval"] == 0.0 and par["df"] == 9, par
    assert np.isnan(par["effect_size"])


@pytest.mark.filterwarnings("ignore")
def test_constant_groups_leave_real_data_and_eta_squared_exact():
    from scipy import stats as sps

    rng = np.random.default_rng(7)
    g1, g2 = rng.normal(0.0, 1.0, 12), rng.normal(0.8, 1.0, 9)
    for paired, ref in ((False, sps.ttest_ind(g1, g2)), (True, sps.ttest_rel(g1[:9], g2))):
        par = StatisticalAnalysis.compare_groups(g1[:9] if paired else g1, g2, paired=paired,
                                                 n_bootstrap=20)["parametric"]
        assert (par["statistic"], par["pval"]) == (float(ref.statistic), float(ref.pvalue))
    # Two identical constant groups have no variance to share out; a 0.1 group of 3 against one
    # of 4 reported eta_squared 2.29.
    eta = StatisticalAnalysis.compare_multiple_groups(
        {"a": np.full(3, 0.1), "b": np.full(4, 0.1)})["parametric"]["effect_size"]
    assert np.isnan(eta)
    # Constant groups at distinct values put every deviation between groups: exactly 1.0.
    eta = StatisticalAnalysis.compare_multiple_groups(
        {"a": np.full(5, 0.3), "b": np.full(6, 0.7), "c": np.full(7, 0.9)})["parametric"]
    assert eta["effect_size"] == 1.0
    # The permutation-null correlation reads 0.0 for a constant input, as its docstring says.
    from jnwb.statistics import _abs_pearson
    assert _abs_pearson(np.full(10, 0.3), g1[:10]) == 0.0


@pytest.mark.filterwarnings("ignore")
def test_cluster_t_map_recognises_constant_points_whatever_the_value():
    """A constant non-zero paired difference is NaN and two equal constant groups are 0.0 at
    that point, as the zero-standard-error rule says; at 0.3 they read 1.8e16 and 3.3."""

    rng = np.random.default_rng(0)
    X, Y = rng.normal(size=(12, 6)), rng.normal(size=(12, 6))
    X[:, 2], Y[:, 2] = 0.3, 0.0
    X[:, 3], Y[:, 3] = 0.3, 0.3
    paired = cluster_permutation_test(X, Y, paired=True, n_permutations=20, rng=0)["stat_map"]
    assert np.isnan(paired[2]) and paired[3] == 0.0
    unpaired = cluster_permutation_test(X[:7], Y, n_permutations=20, rng=0)["stat_map"]
    assert np.isnan(unpaired[2]) and unpaired[3] == 0.0
    assert np.all(np.isfinite(np.delete(unpaired, [2, 3])))


@pytest.mark.parametrize("tail", ["both", "greater", "less"])
def test_each_cluster_statistic_is_the_sum_of_its_mask_bitwise(tail):
    """Cluster sums come from one sort of the labelled points, not a mask per cluster; each
    must still equal ``np.sum(stat_map[mask])`` to the last bit, for many small clusters and
    for clusters past numpy's 8- and 128-element pairwise-summation blocks."""

    rng = np.random.default_rng(11)
    X, Y = rng.normal(size=(10, 60, 70)), rng.normal(size=(10, 60, 70))
    X[:, 5:25, 5:30] += 1.5          # 500 points
    X[:, 35:55, 40:65] -= 1.5
    res = cluster_permutation_test(X, Y, paired=True, threshold=0.7, n_permutations=5,
                                   tail=tail, rng=0)
    clusters = res["clusters"]
    sizes = [int(c["mask"].sum()) for c in clusters]
    assert len(clusters) > 50 and max(sizes) > 128 and min(sizes) < 8
    for c in clusters:
        assert c["statistic"].hex() == float(np.sum(res["stat_map"][c["mask"]])).hex()
    covered = np.sum([c["mask"] for c in clusters], axis=0)
    expected = {"both": np.abs(res["stat_map"]) > 0.7, "greater": res["stat_map"] > 0.7,
                "less": res["stat_map"] < -0.7}[tail]
    np.testing.assert_array_equal(covered, expected.astype(int))


def test_the_null_is_the_extremal_cluster_of_each_tail():
    """Swapping X and Y negates every paired t map exactly under the same sign flips, so the
    'less' null is the negated 'greater' null of the swapped data, and 'both' takes the
    larger magnitude of the two at each draw."""

    rng = np.random.default_rng(12)
    X, Y = rng.normal(size=(9, 40, 30)), rng.normal(size=(9, 40, 30))
    X[:, 3:15, 3:12] += 1.2
    X[:, 25:35, 15:28] -= 1.2
    kw = dict(paired=True, threshold=0.8, n_permutations=40, rng=3)
    null = {tail: cluster_permutation_test(X, Y, tail=tail, **kw)["max_null_stats"]
            for tail in ("both", "greater", "less")}
    swapped = cluster_permutation_test(Y, X, tail="greater", **kw)["max_null_stats"]
    assert np.all(null["less"] < 0) and np.all(null["greater"] > 0)
    np.testing.assert_array_equal(null["less"], -swapped)
    np.testing.assert_array_equal(null["both"], np.maximum(null["greater"], -null["less"]))


@pytest.mark.parametrize("tail", ["both", "greater", "less"])
def test_a_null_draw_with_no_cluster_contributes_zero(tail):
    """No point crosses the threshold in any draw, so every null statistic is 0.0 and no
    cluster is reported."""

    rng = np.random.default_rng(13)
    X, Y = rng.normal(size=(8, 50)), rng.normal(size=(8, 50))
    res = cluster_permutation_test(X, Y, paired=True, threshold=1e6, n_permutations=25,
                                   tail=tail, rng=0)
    assert res["clusters"] == []
    assert res["max_null_stats"].shape == (25,)
    assert np.array_equal(res["max_null_stats"], np.zeros(25))


def test_the_paired_null_reports_block_with_groups_and_global_when_explicit():
    """F5: paired=True with groups defaults to 'block'; explicit scheme='global' warns and ignores groups."""

    rng = np.random.default_rng(14)
    X, Y = rng.normal(size=(8, 30)), rng.normal(size=(8, 30))
    groups = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    kw = dict(paired=True, threshold=1.0, n_permutations=30, rng=2)
    plain = cluster_permutation_test(X, Y, **kw)
    grouped = cluster_permutation_test(X, Y, groups=groups, **kw)
    with pytest.warns(UserWarning, match="groups"):
        explicit_global = cluster_permutation_test(X, Y, groups=groups, scheme="global", **kw)
    assert np.any(plain["max_null_stats"] != 0), "the fixture must draw a non-empty null"
    assert plain["scheme"] == "global"
    assert grouped["scheme"] == "block"
    assert explicit_global["scheme"] == "global"
    np.testing.assert_array_equal(explicit_global["max_null_stats"], plain["max_null_stats"])


def test_the_unpaired_scheme_still_follows_groups():

    rng = np.random.default_rng(15)
    X, Y = rng.normal(size=(6, 20)), rng.normal(size=(7, 20))
    groups = np.tile([0, 1], 7)[:13]
    assert cluster_permutation_test(X, Y, n_permutations=10, rng=0)["scheme"] == "global"
    assert cluster_permutation_test(X, Y, groups=groups, n_permutations=10,
                                    rng=0)["scheme"] == "within_group"


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("a, b", [(-np.inf, -np.inf), (np.inf, np.inf), (-np.inf, 1.0),
                                  (1.0, np.inf)])
def test_constant_groups_at_a_non_finite_value_have_no_test(a, b):
    """A silent channel in decibels is -inf in every trial. The unbounded t is for finite
    constants: a group constant at inf or -inf has no t-test and no eta_squared."""

    res = StatisticalAnalysis.exploratory_compare(np.full(6, a), np.full(6, b), n_bootstrap=20)
    par = res["parametric"]
    assert np.isnan(par["statistic"]) and np.isnan(par["pval"]), par
    assert res["significant_parametric"] is False
    eta = StatisticalAnalysis.compare_multiple_groups(
        {"a": np.full(6, a), "b": np.full(4, b)})["parametric"]["effect_size"]
    assert np.isnan(eta)
    # The paired and cluster paths drop or refuse non-finite values before any t is formed.
    with pytest.raises(ValueError, match="at least two paired observations"):
        StatisticalAnalysis.compare_groups(np.full(6, a), np.full(6, b), paired=True)
    with pytest.raises(ValueError, match="infinite"):
        cluster_permutation_test(np.full((6, 3), a), np.full((6, 3), b), n_permutations=20,
                                 rng=0)


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("paired", [False, True])
def test_a_finite_difference_too_large_to_represent_keeps_its_sign(paired):
    """1e308 - (-1e308) overflows to inf, but both values are finite and the difference is
    positive, so the zero-spread t is +inf, not an absent test."""
    par = StatisticalAnalysis.compare_groups(np.full(6, 1e308), np.full(6, -1e308),
                                             paired=paired)["parametric"]
    assert par["statistic"] == np.inf and par["pval"] == 0.0, par


def test_the_source_list_follows_definitions_into_the_package_submodules():
    """A source scan of `jnwb.statistics` must read the submodules that define its names. The
    class keeps `jnwb.statistics` as `__module__`, so it is located by its definition."""
    from tests._sources import _defining_file, public_definition_files

    assert {p.name for p in public_definition_files("jnwb.statistics")} == {
        "_analysis.py", "_autocorrelation.py", "_cluster.py", "_firing.py", "_mde.py",
        "_regression.py", "_tests.py", "_trials.py"}
    assert StatisticalAnalysis.__module__ == "jnwb.statistics"
    assert _defining_file(StatisticalAnalysis).name == "_analysis.py"


def test_the_source_list_covers_subpackage_all_and_optional_modules():
    """Names exported by a subpackage's `__all__` and the optional modules are public too."""
    from tests._sources import public_definition_files

    listed = {p.relative_to(p.parents[1]).as_posix() for p in public_definition_files()}
    assert {"testing/synth.py", "testing/nwb_fixtures.py", "mcp_server/event_tools.py",
            "mcp_server/nwb_tools.py", "mcp_server/__main__.py", "jnwb/nam.py", "jnwb/bilinear.py"} <= listed, listed


# ── Degenerate inputs: stated values ───────────────────────────────────


def _sentences_naming(doc: str, word: str):
    text = " ".join(doc.split())
    return [s for s in text.split(". ") if word in s]


def test_eta_squared_of_one_value_per_group_is_one_and_the_docstring_says_why():
    res = StatisticalAnalysis.compare_multiple_groups({"a": [1.0], "b": [2.0], "c": [3.0]})
    assert np.isnan(res["parametric"]["statistic"]) and np.isnan(res["parametric"]["pval"])
    assert res["parametric"]["effect_size"] == 1.0
    said = " ".join(_sentences_naming(StatisticalAnalysis.compare_multiple_groups.__doc__,
                                      "1.0"))
    assert "one observation per group" in said, said


def test_eta_squared_of_an_empty_group_is_nan_and_the_docstring_names_it():
    res = StatisticalAnalysis.compare_multiple_groups(
        {"a": [], "b": [2.0, 3.0], "c": [3.0, 5.0]}, test="parametric")
    assert np.isnan(res["parametric"]["effect_size"])
    said = _sentences_naming(StatisticalAnalysis.compare_multiple_groups.__doc__,
                             "``eta_squared`` is NaN")
    assert said and "empty" in said[0], said


def test_confirmatory_correction_names_the_step_that_made_the_q_values():
    g1 = np.random.default_rng(11).normal(0.0, 1.0, 40)
    g2 = np.random.default_rng(12).normal(0.5, 1.0, 40)
    res = StatisticalAnalysis.confirmatory_compare(g1, g2, hypothesis="g1 differs from g2")
    q = fdr_correct([res["parametric"]["pval"], res["non_parametric"]["pval"]], method="bh")
    assert res["correction"] == "bh"
    assert (res["q_parametric"], res["q_nonparametric"]) == (q[0], q[1])
    assert StatisticalAnalysis.exploratory_compare(g1, g2)["correction"] == "none"


def test_paired_difference_constant_up_to_round_off_gives_a_finite_huge_t():
    res = StatisticalAnalysis.compare_groups([1.1, 2.1, 3.1, 4.1], [1, 2, 3, 4], paired=True,
                                             test="parametric")
    t = res["parametric"]["statistic"]
    assert np.isfinite(t) and t > 1e13, t
    doc = " ".join(StatisticalAnalysis.compare_groups.__doc__.split())
    assert "round-off" in doc and "finite, huge" in doc


def test_sign_flip_tie_tolerance_is_eight_eps_times_the_absolute_sum():
    from jnwb.statistics._tests import _tie_tolerance

    v = np.array([1.0, -2.0, 3.5])
    assert _tie_tolerance(v) == 8.0 * np.finfo(float).eps * 6.5


def test_permutation_test_of_an_overflowing_pool_reports_no_p():
    res = StatisticalAnalysis.permutation_test(
        [1e308, 1.7e308, 1e308], [-1e308, -1.7e308, -1.5e308], n_permutations=199, rng=0)
    assert np.isnan(res["pval"]) and np.isnan(res["observed_difference"])
    assert res["significant"] is False


def test_the_one_test_note_names_the_argument_its_caller_takes():
    x, y = [1.0, 2.0, 3.0, 4.0], [2.0, 1.0, 4.0, 3.0]
    note = StatisticalAnalysis.correlate(x, y, method="pearson")["multiple_comparison"]["note"]
    assert "method=" in note and "test=" not in note, note
    note = StatisticalAnalysis.compare_groups(x, y, n_bootstrap=10, test="parametric")[
        "multiple_comparison"]["note"]
    assert "test=" in note, note


@pytest.mark.parametrize("block", [None, 64])
@pytest.mark.parametrize("statistic_func", [np.mean, np.median])
@pytest.mark.parametrize("n", [7, 200])
def test_bootstrap_ci_draws_the_resamples_a_per_resample_loop_draws(statistic_func, n, block,
                                                                     monkeypatch):
    """The vectorised draw must leave a seeded result and the caller's stream unchanged,
    in one block or in many."""
    if block is not None:
        import jnwb.statistics._analysis as analysis
        monkeypatch.setattr(analysis, "_BOOTSTRAP_BLOCK_ELEMENTS", block)
    data = np.random.default_rng(1).normal(size=n)
    reference = np.random.default_rng(5)
    stats_ref = np.array([statistic_func(reference.choice(data, size=n, replace=True))
                          for _ in range(300)])
    rng = np.random.default_rng(5)
    res = StatisticalAnalysis.bootstrap_ci(data, statistic_func, n_bootstrap=300, rng=rng)
    alpha = (1 - 0.95) / 2                     # bootstrap_ci's own arithmetic, not 2.5
    # percentile_interval rounds the levels to 10 decimals, so a bound can differ from
    # alpha * 100 by about 1e-16 relative. The draws are still checked exactly through
    # bootstrap_std and the caller's stream below.
    np.testing.assert_allclose(res["bootstrap_ci"],
                               (np.percentile(stats_ref, alpha * 100),
                                np.percentile(stats_ref, (1 - alpha) * 100)), rtol=1e-12)
    assert res["bootstrap_std"] == float(np.std(stats_ref))
    assert rng.random() == reference.random()


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_an_unpaired_non_finite_value_is_excluded_like_a_paired_one(bad):
    rng = np.random.default_rng(21)
    g1, g2 = rng.normal(size=12), rng.normal(0.5, size=12)
    with_bad = np.append(g1, bad)
    res = StatisticalAnalysis.compare_groups(with_bad, g2, paired=False, n_bootstrap=200)
    ref = StatisticalAnalysis.compare_groups(g1, g2, paired=False, n_bootstrap=200)
    assert res["n1"] == 12
    assert np.isfinite(res["mean1"]) and res["mean1"] == ref["mean1"]
    assert res["mean_diff_ci"]["bootstrap_ci"] == ref["mean_diff_ci"]["bootstrap_ci"]
    multi = StatisticalAnalysis.compare_multiple_groups({"a": with_bad, "b": g2, "c": g1})
    assert multi == StatisticalAnalysis.compare_multiple_groups({"a": g1, "b": g2, "c": g1})
    assert StatisticalAnalysis.bootstrap_ci(with_bad, n_bootstrap=200) == \
        StatisticalAnalysis.bootstrap_ci(g1, n_bootstrap=200)


class TestExploratoryAndConfirmatoryTakeAnRng:
    """Both entry points draw their bootstrap interval from `rng`, as compare_groups does. The
    default is the seed compare_groups uses, so the default interval is unchanged."""

    G1 = np.random.default_rng(3).normal(size=30)
    G2 = np.random.default_rng(4).normal(0.4, size=30)

    def test_exploratory_compare_passes_rng_to_the_bootstrap(self):
        ci = {
            seed: StatisticalAnalysis.exploratory_compare(
                self.G1, self.G2, n_bootstrap=300, rng=seed)["mean_diff_ci"]["bootstrap_ci"]
            for seed in (1, 2)
        }
        assert ci[1] != ci[2], ci

    def test_confirmatory_compare_passes_rng_to_the_bootstrap(self):
        ci = {
            seed: StatisticalAnalysis.confirmatory_compare(
                self.G1, self.G2, "mean A > mean B", n_bootstrap=300, rng=seed
            )["mean_diff_ci"]["bootstrap_ci"]
            for seed in (1, 2)
        }
        assert ci[1] != ci[2], ci

    def test_the_default_reproduces_the_compare_groups_interval(self):
        ref = StatisticalAnalysis.compare_groups(
            self.G1, self.G2, n_bootstrap=300)["mean_diff_ci"]["bootstrap_ci"]
        explore = StatisticalAnalysis.exploratory_compare(self.G1, self.G2, n_bootstrap=300)
        confirm = StatisticalAnalysis.confirmatory_compare(
            self.G1, self.G2, "mean A > mean B", n_bootstrap=300)
        explicit = StatisticalAnalysis.exploratory_compare(
            self.G1, self.G2, n_bootstrap=300, rng=42)
        assert explore["mean_diff_ci"]["bootstrap_ci"] == ref
        assert confirm["mean_diff_ci"]["bootstrap_ci"] == ref
        assert explicit["mean_diff_ci"]["bootstrap_ci"] == ref


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("slot", ["x", "y"])
def test_correlate_drops_a_non_finite_value_as_it_drops_nan(bad, slot):
    import warnings

    rng = np.random.default_rng(31)
    x = rng.normal(size=20)
    y = 0.5 * x + rng.normal(size=20)
    x_bad, y_bad = x.copy(), y.copy()
    x_nan, y_nan = x.copy(), y.copy()
    (x_bad if slot == "x" else y_bad)[4] = bad
    (x_nan if slot == "x" else y_nan)[4] = np.nan
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        res = StatisticalAnalysis.correlate(x_bad, y_bad)
    ref = StatisticalAnalysis.correlate(x_nan, y_nan)
    keep = np.arange(20) != 4
    assert res == ref
    assert res["n"] == 19
    assert res["parametric"]["statistic"] == pytest.approx(
        np.corrcoef(x[keep], y[keep])[0, 1], rel=1e-12)


def test_compare_groups_warns_with_the_count_it_dropped_from_each_group():
    rng = np.random.default_rng(41)
    g1, g2 = rng.normal(size=12), rng.normal(0.5, size=12)
    ref = StatisticalAnalysis.compare_groups(g1, g2, n_bootstrap=200, rng=3)
    ref_paired = StatisticalAnalysis.compare_groups(g1, g2, paired=True, n_bootstrap=200, rng=3)
    with pytest.warns(RuntimeWarning, match=r"compare_groups: dropped 1 non-finite sample\(s\) "
                                             r"\(1 from group1, 0 from group2\)"):
        res_1 = StatisticalAnalysis.compare_groups(np.append(g1, np.nan), g2,
                                                   n_bootstrap=200, rng=3)
    with pytest.warns(RuntimeWarning, match=r"compare_groups: dropped 2 non-finite sample\(s\) "
                                             r"\(0 from group1, 2 from group2\)"):
        res_2 = StatisticalAnalysis.compare_groups(g1, np.append(g2, [np.nan, np.inf]),
                                                   n_bootstrap=200, rng=3)
    with pytest.warns(RuntimeWarning,
                      match=r"compare_groups: dropped 1 pair\(s\) holding a non-finite value"):
        res_3 = StatisticalAnalysis.compare_groups(np.append(g1, np.nan), np.append(g2, 0.1),
                                                   paired=True, n_bootstrap=200, rng=3)
    assert res_1 == ref and res_2 == ref
    assert res_3 == ref_paired


def test_bootstrap_ci_warns_with_the_count_it_dropped():
    data = np.random.default_rng(43).normal(size=20)
    ref = StatisticalAnalysis.bootstrap_ci(data, n_bootstrap=200, rng=5)
    with pytest.warns(RuntimeWarning, match=r"bootstrap_ci: dropped 2 non-finite sample\(s\)\."):
        res = StatisticalAnalysis.bootstrap_ci(np.append(data, [np.nan, -np.inf]),
                                               n_bootstrap=200, rng=5)
    assert res == ref


# --- the percentile interval, owned by jnwb._spread ---------------------------------------

def test_percentile_interval_at_0_95_is_the_2_5_and_97_5_percentiles():
    x = np.random.default_rng(2).normal(size=500)
    np.testing.assert_array_equal(percentile_interval(x, 0.95), np.percentile(x, [2.5, 97.5]))


@pytest.mark.parametrize("alpha", [0.05, 0.025, 0.1])
def test_percentile_interval_at_one_minus_two_alpha_is_the_alpha_pair(alpha):
    x = np.random.default_rng(2).normal(size=500)
    np.testing.assert_allclose(percentile_interval(x, 1 - 2 * alpha),
                               np.percentile(x, [alpha * 100, (1 - alpha) * 100]), rtol=1e-12)


def test_the_percentile_helper_is_not_a_public_export():
    assert not hasattr(jnwb, "percentile_interval")


@pytest.mark.parametrize("func", [StatisticalAnalysis.bootstrap_ci,
                                  StatisticalAnalysis._bootstrap_mean_diff_ci,
                                  _bootstrap, paired_fire_prob_test])
def test_the_percentile_sites_call_the_helper(func):
    assert "percentile_interval(" in inspect.getsource(func)


def test_jrsa_bootstrap_interval_keeps_its_values_on_a_fixed_input():
    rng = np.random.default_rng(3)
    x1 = rng.normal(size=40)
    x2 = 0.5 * x1 + rng.normal(size=40)
    ci = _bootstrap(x1, x2, lambda a, b, axis=-1: (np.mean(a - b, axis=axis),), 300,
                    np.random.default_rng(11))
    np.testing.assert_allclose(ci, [-0.22439953801517257, 0.4905188601250156], rtol=1e-12)


def test_paired_fire_prob_test_keeps_its_risk_difference_interval_on_a_fixed_input():
    r = np.random.default_rng(21)
    fires_target = r.random(60) < 0.4
    fires_null = r.random(60) < 0.25
    res = paired_fire_prob_test(fires_target, fires_null, n_shuffles=200, n_bootstrap=400, rng=5)
    np.testing.assert_allclose([res["risk_difference_ci_lo"], res["risk_difference_ci_hi"]],
                               [0.03291666666666669, 0.3333333333333333], rtol=1e-12)


def test_mean_difference_interval_keeps_its_values_at_0_9_on_a_fixed_input():
    a = np.random.default_rng(8).normal(0.3, 1.0, size=30)
    b = np.random.default_rng(9).normal(0.0, 1.0, size=30)
    res = StatisticalAnalysis._bootstrap_mean_diff_ci(a, b, False, 500, 0.9, 9)
    np.testing.assert_allclose(res["bootstrap_ci"],
                               [-0.35404071427792144, 0.5641095642614554], rtol=1e-12)


def test_bootstrap_ci_keeps_its_interval_at_0_9_on_a_fixed_input():
    data = np.random.default_rng(4).normal(size=50)
    res = StatisticalAnalysis.bootstrap_ci(data, np.mean, 500, 0.9, 4)
    np.testing.assert_allclose(res["bootstrap_ci"],
                               [-0.3205184816062278, 0.1500022579842534], rtol=1e-12)


class TestCompareGroupsPairedContract:
    def test_paired_length_mismatch_raises(self):
        with pytest.raises(ValueError, match="paired=True"):
            StatisticalAnalysis.compare_groups([1, 2, 3, 4], [1, 2, 3], paired=True)

    def test_paired_equal_lengths_use_paired_test(self):
        res = StatisticalAnalysis.compare_groups([1, 2, 3], [2, 3, 4], paired=True)
        assert res["parametric"]["test"] == "paired_t_test"

    def test_paired_asymmetric_nan_pairwise_alignment(self):
        """Asymmetric NaNs must not shift pair alignment.
        True paired diff across complete pairs (idx 0 and 3) is exactly 0.0."""
        g1 = np.array([10.0, 100.0, np.nan, 20.0])
        g2 = np.array([10.0, np.nan, 200.0, 20.0])
        res = StatisticalAnalysis.compare_groups(g1, g2, paired=True, n_bootstrap=100)
        assert res["n1"] == 2
        assert res["n2"] == 2
        assert res["mean_diff_ci"]["observed_mean_diff"] == pytest.approx(0.0)
        # Every difference is zero, so the t statistic is 0/0: no test, not p = 1.
        assert np.isnan(res["parametric"]["pval"])
        assert np.isnan(res["parametric"]["effect_size"])
        assert np.isnan(res["parametric"]["df"])
        assert res["significant_parametric"] is False

    def test_paired_insufficient_finite_pairs_raises(self):
        """When fewer than 2 pairs are mutually finite, ValueError must be raised."""
        g1 = np.array([10.0, np.nan, np.nan])
        g2 = np.array([10.0, 20.0, 30.0])
        with pytest.raises(ValueError, match="at least two paired observations"):
            StatisticalAnalysis.compare_groups(g1, g2, paired=True)


class TestFinalAuditRecurrence:

    def test_compare_groups_paired_single_pair_raises(self):
        with pytest.raises(ValueError, match="at least two paired"):
            StatisticalAnalysis.compare_groups([5.0], [7.0], paired=True)


class TestIntegration021:

    def test_statistical_analysis_parity(self):
        """Verify StatisticalAnalysis exposes the exact statistics methods."""
        sa = jnwb.StatisticalAnalysis
        assert hasattr(sa, "exact_sign_flip")
        assert hasattr(sa, "mann_whitney_p_floor")
        assert hasattr(sa, "clopper_pearson")

        # Check equivalence of calling via top-level vs StatisticalAnalysis
        diffs = [0.5, 1.2, -0.3, 0.8, 0.4]
        res1 = jnwb.exact_sign_flip(diffs, alternative="greater")
        res2 = sa.exact_sign_flip(diffs, alternative="greater")
        assert res1 == res2

        floor1 = jnwb.mann_whitney_p_floor(5, 5, alternative="two-sided")
        floor2 = sa.mann_whitney_p_floor(5, 5, alternative="two-sided")
        assert floor1 == floor2

        ci1 = jnwb.clopper_pearson(7, 10, alpha=0.05)
        ci2 = sa.clopper_pearson(7, 10, alpha=0.05)
        assert ci1 == ci2


@pytest.mark.parametrize("bad_count", [np.nan, np.inf, -np.inf, 0, True])
def test_nonfinite_param_require_draws_bootstrap(bad_count):
    with pytest.raises(ValueError, match="n_bootstrap"):
        jnwb.StatisticalAnalysis.bootstrap_ci(np.array([1.0, 2.0, 3.0]), n_bootstrap=bad_count, rng=0)


@pytest.mark.parametrize("bad_count", [np.nan, np.inf, -np.inf, 0, True])
def test_nonfinite_param_require_draws_permutation(bad_count):
    with pytest.raises(ValueError, match="n_permutations"):
        jnwb.StatisticalAnalysis.permutation_test(
            np.array([1.0, 2.0, 3.0]), np.array([2.0, 3.0, 4.0]),
            n_permutations=bad_count, rng=0,
        )


def test_vectorized_bootstrap_ci_and_1d_cluster_perm_rng_parity():
    rng = np.random.default_rng(303)
    a = rng.normal(0.5, 1.0, size=40)
    b_eq = rng.normal(0.0, 1.0, size=40)
    b_ne = rng.normal(0.0, 1.0, size=25)

    for paired, b_arr in ((True, b_eq), (False, b_eq), (False, b_ne)):
        r1 = np.random.default_rng(505)
        res1 = jnwb.StatisticalAnalysis.confirmatory_compare(
            a, b_arr, "a != b", paired=paired, n_bootstrap=200, rng=r1
        )
        r2 = np.random.default_rng(505)
        res2 = jnwb.StatisticalAnalysis.confirmatory_compare(
            a, b_arr, "a != b", paired=paired, n_bootstrap=200, rng=r2
        )
        assert r1.bit_generator.state == r2.bit_generator.state
        np.testing.assert_allclose(res1["q_parametric"], res2["q_parametric"], rtol=1e-12, atol=0.0)

    x_1d = rng.normal(0.5, 1.0, size=(12, 80))
    y_1d = rng.normal(0.0, 1.0, size=(12, 80))
    c1 = jnwb.cluster_permutation_test(x_1d, y_1d, paired=False, n_permutations=50, rng=np.random.default_rng(606), n_jobs=1)
    c2 = jnwb.cluster_permutation_test(x_1d, y_1d, paired=False, n_permutations=50, rng=np.random.default_rng(606), n_jobs=2)
    np.testing.assert_allclose(c1["max_null_stats"], c2["max_null_stats"], rtol=1e-12, atol=0.0)


def test_fdr_docstring_counts_the_forwarding_pairs():
    from jnwb.statistics import _analysis

    pairs = sorted(
        name for name in vars(_analysis.StatisticalAnalysis)
        if not name.startswith("_") and callable(vars(_analysis).get(name))
    )
    assert pairs == ["clopper_pearson", "exact_sign_flip", "fdr_correct", "mann_whitney_p_floor"]
    assert "The other three module/class pairs" in " ".join(_analysis.fdr_correct.__doc__.split())


def test_cross_modal_comparison_lag_sweep():
    rng = np.random.default_rng(31)
    x = rng.standard_normal(400)
    y = 0.6 * np.roll(x, 2) + 0.4 * rng.standard_normal(400)
    res = cross_modal_comparison(
        x, y, lag_range_ms=(-50, 50), bin_ms=5.0, n_permutations=20, rng=7
    )
    assert abs(res["lag_ms"] - (-10.0)) <= 5.0
    assert 0.0 < res["lag_corrected_pvalue"] <= 1.0


def test_fire_indicator_parity_and_boundaries():
    spikes = np.array([0.0, 0.1, 0.2, 0.3, 0.5, 1.0, 1.05, 1.1])
    onsets = np.array([0.0, 0.1, 0.25, 1.0, 2.0])
    got = fire_indicator(spikes, onsets, window_ms=(0.0, 100.0))
    expected = np.array(
        [fires_in_window(spikes, float(o), window_ms=(0.0, 100.0)) for o in onsets],
        dtype=bool,
    )
    np.testing.assert_array_equal(got, expected)

    empty = fire_indicator(spikes, np.array([]), window_ms=(0.0, 100.0))
    assert empty.dtype == bool and empty.shape == (0,)

    with pytest.raises(ValueError, match="sorted"):
        fire_indicator(np.array([0.5, 0.1]), onsets, window_ms=(0.0, 100.0))
    with pytest.raises(ValueError, match="onsets_s"):
        fire_indicator(spikes, np.array([0.0, np.nan]), window_ms=(0.0, 100.0))
    with pytest.raises(ValueError, match="non-positive"):
        fire_indicator(spikes, onsets, window_ms=(10.0, 10.0))


def test_cluster_permutation_constant_voxels_and_n_jobs():
    from jnwb.statistics._cluster import cluster_permutation_test

    rng = np.random.default_rng(99)
    X = rng.normal(0.0, 1.0, size=(12, 8))
    Y = rng.normal(0.0, 1.0, size=(12, 8))
    X[:, 0] = 0.0
    Y[:, 0] = 0.0
    X[:, 1] = 2.0
    Y[:, 1] = 1.0
    X[:, 2] = np.array([1.0, -1.0] * 6)
    Y[:, 2] = 0.0

    with pytest.warns(RuntimeWarning):
        r1 = cluster_permutation_test(X, Y, paired=True, n_permutations=20, rng=3, n_jobs=1)
    with pytest.warns(RuntimeWarning):
        r2 = cluster_permutation_test(X, Y, paired=True, n_permutations=20, rng=3, n_jobs=2)
    np.testing.assert_allclose(r1["stat_map"], r2["stat_map"], rtol=1e-12, equal_nan=True)
    np.testing.assert_allclose(r1["max_null_stats"], r2["max_null_stats"], rtol=1e-12)
    assert r1["stat_map"][0] == 0.0
    assert np.isnan(r1["stat_map"][1])


def test_paired_cluster_t_avoids_cancellation_and_refuses_within_group():
    from jnwb.statistics._cluster import _paired_perm_t, cluster_permutation_test

    rng = np.random.default_rng(7)
    diff = 1e7 + rng.normal(0.0, 1e-2, size=(12, 4))
    flips_rng = np.random.default_rng(5)
    t_got = _paired_perm_t(
        flips_rng,
        diff,
        diff.reshape(12, 4),
        np.sum(diff ** 2, axis=0),
        (12, 1),
        12,
        np.zeros(4, dtype=bool),
        np.zeros(4, dtype=bool),
        False,
    )
    flips = np.random.default_rng(5).choice([-1.0, 1.0], size=(12, 1))
    flipped = diff * flips
    t_ref = np.mean(flipped, axis=0) / (np.std(flipped, axis=0, ddof=1) / np.sqrt(12))
    np.testing.assert_allclose(t_got, t_ref, rtol=1e-11)

    X = rng.normal(size=(8, 10))
    Y = rng.normal(size=(8, 10))
    groups = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    with pytest.raises(ValueError, match="within_group"):
        cluster_permutation_test(X, Y, paired=True, groups=groups, scheme="within_group")


def test_statistics_input_dimension_and_n_mc_guards():
    from jnwb.statistics import exact_sign_flip, shuffle_pvalue_paired, shuffle_pvalue_unpaired

    with pytest.raises(ValueError, match="n_mc"):
        exact_sign_flip(np.arange(21.0), n_mc=True)
    with pytest.raises(ValueError, match="1-D"):
        shuffle_pvalue_paired(np.ones((2, 3)), np.ones((2, 3)), 10, 0)
    with pytest.raises(ValueError, match="1-D"):
        shuffle_pvalue_unpaired(np.ones((2, 3)), np.ones((2, 3)), 10, 0)


def test_unpaired_perm_t_two_pass_cancellation_guard():
    from jnwb.statistics._cluster import _calc_t_unpaired, _unpaired_perm_t

    rng = np.random.default_rng(17)
    n1, n2, n_t = 12, 12, 5
    # Separated group means (0 vs 1e8) with SD=1.0: under identity permutation, mu ~ 0.5e8,
    # so ss1 - s1*m1 cancels ~16 digits (<= 1e-8 * ss1) and triggers the two-pass guard.
    x = rng.normal(0.0, 1.0, size=(n1, n_t))
    y = 1e8 + rng.normal(0.0, 1.0, size=(n2, n_t))
    pooled = np.vstack([x, y])
    mu = pooled.mean(axis=0)
    pooled_c = pooled - mu
    pooled_c_sq = pooled_c * pooled_c
    labels = np.array([0] * n1 + [1] * n2)

    class _IdentityRng:
        def permutation(self, a):
            return a.copy()

    # Prove non-vacuity: naive single-pass variance triggers cancellation (c1/c2)
    s1 = pooled_c[:n1].sum(axis=0)
    ss1 = pooled_c_sq[:n1].sum(axis=0)
    v1_naive = np.maximum(ss1 - s1 * (s1 / n1), 0.0) / (n1 - 1)
    assert np.all(v1_naive * (n1 - 1) <= 1e-8 * ss1)

    t_vals = _unpaired_perm_t(
        _IdentityRng(), labels, None, pooled, pooled_c, pooled_c_sq,
        mu, pooled_c.sum(axis=0), pooled_c_sq.sum(axis=0),
        np.zeros(n_t, dtype=bool), n1, n2,
    )
    ref = _calc_t_unpaired(x, y)
    np.testing.assert_allclose(t_vals, ref, rtol=1e-11)


def test_paired_cluster_groups_defaults_to_block_exchangeability_and_preserves_fwer():
    """F5: paired=True with groups uses block sign-flips (not silent global), preserving FWER under session correlation."""
    from jnwb.statistics._cluster import cluster_permutation_test

    rng = np.random.default_rng(101)
    n_sessions = 10
    n_per_session = 6
    n_obs = n_sessions * n_per_session
    groups = np.repeat(np.arange(n_sessions), n_per_session)

    # Hierarchical null: strong session-level shared noise, weak unit noise
    fp_block = 0
    fp_global = 0
    n_sims = 30
    for s in range(n_sims):
        sess_eff = rng.normal(0.0, 2.0, size=(n_sessions, 8))[groups]
        X = sess_eff + rng.normal(0.0, 0.2, size=(n_obs, 8))
        Y = np.zeros_like(X)
        res_block = cluster_permutation_test(X, Y, paired=True, groups=groups, n_permutations=199, rng=s)
        assert res_block["scheme"] == "block"
        if any(c["p_value"] < 0.05 for c in res_block["clusters"]):
            fp_block += 1
        with pytest.warns(UserWarning, match="groups"):
            res_glob = cluster_permutation_test(
                X, Y, paired=True, groups=groups, scheme="global", n_permutations=199, rng=s
            )
        assert res_glob["scheme"] == "global"
        if any(c["p_value"] < 0.05 for c in res_glob["clusters"]):
            fp_global += 1
    assert fp_block <= 4, f"block sign-flip FWER inflated: {fp_block}/{n_sims}"
    assert fp_global > fp_block + 5, f"expected global FWER inflation over block: {fp_global} vs {fp_block}"


def test_cluster_permutation_explicit_adjacency_separates_probes():
    """F13: explicit 2-D adjacency matrix prevents merging disconnected probes across trailing axis."""
    from jnwb.statistics._cluster import cluster_permutation_test

    rng = np.random.default_rng(202)
    X = rng.normal(0.0, 0.2, size=(16, 4))
    Y = np.zeros_like(X)
    # Signal on probe 0 (ch 0, 1) and probe 1 (ch 2, 3) adjacent in array index 1<->2
    X[:, :] += 1.5
    adj = np.zeros((4, 4), dtype=bool)
    adj[0, 1] = adj[1, 0] = True
    adj[2, 3] = adj[3, 2] = True
    res_default = cluster_permutation_test(X, Y, paired=True, n_permutations=49, rng=0)
    res_split = cluster_permutation_test(X, Y, paired=True, adjacency=adj, n_permutations=49, rng=0)
    assert len(res_default["clusters"]) == 1
    assert len(res_split["clusters"]) == 2


def test_cluster_alpha_calibrates_threshold_to_df():
    """F19: cluster_alpha computes exact t.ppf threshold from df and refuses conflicting threshold."""
    from scipy import stats
    from jnwb.statistics._cluster import cluster_permutation_test

    rng = np.random.default_rng(303)
    X5 = rng.normal(size=(5, 6))
    Y5 = np.zeros_like(X5)
    r5 = cluster_permutation_test(X5, Y5, paired=True, cluster_alpha=0.05, n_permutations=29, rng=0)
    np.testing.assert_allclose(r5["threshold_used"], stats.t.ppf(0.975, df=4), rtol=1e-12)

    X50 = rng.normal(size=(50, 6))
    Y50 = rng.normal(size=(50, 6))
    r50 = cluster_permutation_test(X50, Y50, paired=False, cluster_alpha=0.05, n_permutations=29, rng=0)
    np.testing.assert_allclose(r50["threshold_used"], stats.t.ppf(0.975, df=98), rtol=1e-12)

    r5_none = cluster_permutation_test(X5, Y5, paired=True, threshold=None, cluster_alpha=0.05, n_permutations=29, rng=0)
    np.testing.assert_allclose(r5_none["threshold_used"], r5["threshold_used"], rtol=1e-12)

    with pytest.raises(ValueError, match="cluster_alpha"):
        cluster_permutation_test(X5, Y5, paired=True, threshold=2.5, cluster_alpha=0.05, n_permutations=19, rng=0)
    with pytest.raises(ValueError, match="cluster_alpha"):
        cluster_permutation_test(X5, Y5, paired=True, threshold=None, cluster_alpha=None, n_permutations=19, rng=0)


class TestStatisticsGuardsV032:
    """Red-first checks for 32-11: bootstrap_ci ValueError on empty/n<2 and compare_conditions float64 mean_diff."""

    @pytest.mark.parametrize("bad", [[], [np.nan, np.inf], [1.0]])
    def test_bootstrap_ci_raises_value_error_on_empty_or_single_sample(self, bad):
        with pytest.raises(ValueError, match="bootstrap_ci"):
            StatisticalAnalysis.bootstrap_ci(bad, n_bootstrap=50, rng=0)

    def test_compare_conditions_mean_diff_avoids_float32_sum_overflow_nan(self):
        from jnwb.analyzers import TFRAnalyzer

        tfr1 = np.full((1, 1, 1, 10000), 1e35, dtype=np.float32)
        tfr2 = np.full((1, 1, 1, 10000), 1e35, dtype=np.float32)
        res = TFRAnalyzer.compare_conditions(tfr1, tfr2)
        assert np.isfinite(res["mean_diff"])
        assert res["mean_diff"] == 0.0

