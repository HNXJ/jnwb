"""Tests for :func:`jnwb.cross_correlogram` (Amarasingham et al., 2012; Fujisawa et al., 2008; Smith & Kohn, 2008)."""

from __future__ import annotations

import json

import numpy as np
import pytest

import jnwb
from jnwb._ccg import _count_ccg_pair, _exact_interval_jitter_expected, _triangular_cdf


def _brute_force_ccg(src: np.ndarray, tgt: np.ndarray, edges_s: np.ndarray) -> np.ndarray:
    """Reference O(N_src * N_tgt) coincidence histogram on half-open [edges[k], edges[k+1])."""
    diffs = (tgt[None, :] - src[:, None]).ravel()
    low_s, high_s = float(edges_s[0]), float(edges_s[-1])
    in_win = diffs[(diffs >= low_s) & (diffs < high_s)]
    counts, _ = np.histogram(in_win, bins=edges_s)
    return counts.astype(np.float64)


def _inhomogeneous_poisson(rate_fn, duration_s: float, max_rate_hz: float, rng: np.random.Generator) -> np.ndarray:
    """Ogata thinning exact inhomogeneous Poisson spike generator."""
    n_cand = int(rng.poisson(max_rate_hz * duration_s))
    if n_cand == 0:
        return np.empty(0, dtype=np.float64)
    cand = np.sort(rng.uniform(0.0, duration_s, size=n_cand))
    accept = rng.uniform(0.0, max_rate_hz, size=n_cand) < rate_fn(cand)
    return cand[accept]


class TestAnalyticalJitterOracle:
    """Exact analytical interval-jitter expectation and brute-force counting parity."""

    def test_triangular_cdf_interior_and_conservation(self):
        # Exact interior CDF points: F(-0.5) = 0.125, F(0) = 0.5, F(0.5) = 0.875
        pts = np.array([-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0])
        assert _triangular_cdf(pts).tolist() == pytest.approx([0.0, 0.0, 0.125, 0.5, 0.875, 1.0, 1.0])

        edges_s = np.linspace(-0.08, 0.08, 161)
        jitter_s = 0.025
        # dm = 0 pair: support [-J, +J], sums to 1, symmetric
        exp0 = _exact_interval_jitter_expected([np.array([0.003])], [np.array([0.017])], edges_s, jitter_s)
        assert float(np.sum(exp0)) == pytest.approx(1.0, abs=1e-12)
        assert np.allclose(exp0, exp0[::-1], atol=1e-12)
        centers = 0.5 * (edges_s[:-1] + edges_s[1:])
        assert np.all(exp0[np.abs(centers) > jitter_s + 0.002] == 0.0)

        # dm = +1 cross-boundary pair: support [0, 2*J], centered at +J, sums to 1
        exp1 = _exact_interval_jitter_expected([np.array([0.004])], [np.array([0.026])], edges_s, jitter_s)
        assert float(np.sum(exp1)) == pytest.approx(1.0, abs=1e-12)
        assert np.all(exp1[centers < -0.002] == 0.0)
        assert float(centers[int(np.argmax(exp1))]) == pytest.approx(jitter_s, abs=0.001)

        # Negative spike times straddling t = 0: src in [-J, 0) (m=-1), tgt in [0, J) (m=0) => dm=+1
        exp_neg = _exact_interval_jitter_expected([np.array([-0.010])], [np.array([0.010])], edges_s, jitter_s)
        assert np.allclose(exp_neg, exp1, atol=1e-12)

        # Non-dyadic boundary 0.3 / 0.1 and max_lag_ms < jitter_ms closed-form check
        res_narrow = jnwb.cross_correlogram(
            np.array([0.301]), np.array([0.304]), bin_ms=2.0, max_lag_ms=6.0, jitter_ms=100.0, n_surrogates=0
        )
        # Window [-7 ms, +7 ms] inside [-100, +100] ms: integral = F(0.07) - F(-0.07)
        expected_total = float(_triangular_cdf(np.array([0.07]))[0] - _triangular_cdf(np.array([-0.07]))[0])
        assert float(np.sum(res_narrow.jitter_expected_counts)) == pytest.approx(expected_total, abs=1e-12)

    def test_exact_jitter_matches_monte_carlo_mean(self):
        rng = np.random.default_rng(101)
        src = np.sort(rng.uniform(-2.0, 3.0, size=250))
        tgt = np.sort(rng.uniform(-2.0, 3.0, size=280))
        bin_ms = 2.0
        max_lag_ms = 20.0
        jitter_ms = 15.0
        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=bin_ms, max_lag_ms=max_lag_ms, jitter_ms=jitter_ms, n_surrogates=0
        )
        jitter_s = jitter_ms / 1000.0
        n_half = round(max_lag_ms / bin_ms)
        edges_s = (np.arange(2 * n_half + 2) - n_half - 0.5) * (bin_ms / 1000.0)
        src_base = np.floor(src / jitter_s) * jitter_s
        tgt_base = np.floor(tgt / jitter_s) * jitter_s
        mc = np.zeros_like(res.jitter_expected_counts)
        n_mc = 600
        for _ in range(n_mc):
            sj = np.sort(src_base + rng.uniform(0.0, jitter_s, size=src_base.size))
            tj = np.sort(tgt_base + rng.uniform(0.0, jitter_s, size=tgt_base.size))
            mc += _brute_force_ccg(sj, tj, edges_s)
        mc_mean = mc / n_mc
        se_bound = np.sqrt(np.maximum(res.jitter_expected_counts, 1.0) / n_mc)
        z_err = np.abs(mc_mean - res.jitter_expected_counts) / se_bound
        assert float(np.max(z_err)) < 4.0
        assert float(np.mean(z_err)) < 1.2

    def test_exact_count_brute_force_boundaries_chunks_and_unsorted(self):
        rng = np.random.default_rng(7)
        src = rng.uniform(0.0, 2.0, size=120)  # intentionally unsorted
        tgt = rng.uniform(0.0, 2.0, size=135)
        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=20.0, jitter_ms=10.0, n_surrogates=0
        )
        edges_s = (np.arange(42) - 20.5) * 0.001
        ref = _brute_force_ccg(np.sort(src), np.sort(tgt), edges_s)
        assert np.array_equal(res.raw_counts, ref)
        # Chunked flush branch (small chunk_limit forces multi-chunk and single-spike sub-chunk flushes)
        chunked = _count_ccg_pair(np.sort(src), np.sort(tgt), edges_s, chunk_limit=7)
        assert np.array_equal(chunked, ref.astype(np.int64))

        # Exact bin boundaries (use t=0 so IEEE-754 subtraction preserves exact edge values)
        edges_small = (np.arange(4) - 1.5) * 0.001  # [-1.5, -0.5, +0.5, +1.5] ms
        src_b = np.array([0.0])
        tgt_b = np.array([-0.0015, -0.0005, 0.0005, 0.0015])
        res_b = jnwb.cross_correlogram(
            src_b, tgt_b, bin_ms=1.0, max_lag_ms=1.0, jitter_ms=5.0, n_surrogates=0
        )
        # -1.5 -> bin 0 (-1ms), -0.5 -> bin 1 (0ms), +0.5 -> bin 2 (+1ms), +1.5 -> excluded
        assert res_b.raw_counts.tolist() == [1.0, 1.0, 1.0]
        assert np.array_equal(res_b.raw_counts, _brute_force_ccg(src_b, tgt_b, edges_small))

        # Autocorrelogram (s, s) includes N self-coincidences at lag 0 (and duplicate spikes)
        s_dup = np.array([0.1, 0.1, 0.5, 0.9])
        res_ac = jnwb.cross_correlogram(s_dup, s_dup, bin_ms=1.0, max_lag_ms=5.0, jitter_ms=None, n_surrogates=0)
        zero_idx = int(np.argmin(np.abs(res_ac.lags_ms)))
        # 4 self-pairs + 2 duplicate cross-pairs at 0.1
        assert res_ac.raw_counts[zero_idx] == pytest.approx(6.0)


class TestPlantedCouplingAndControls:
    """Excitatory peak, inhibitory trough, slow co-modulation null, and H0 calibration."""

    def test_planted_excitatory_synaptic_lag(self):
        rng = np.random.default_rng(12)
        src = np.sort(rng.uniform(0.0, 30.0, size=600))
        bg = rng.uniform(0.0, 30.0, size=500)
        coupled_mask = rng.random(src.size) < 0.35
        coupled = src[coupled_mask] + 0.003 + rng.normal(0.0, 0.00025, size=int(np.sum(coupled_mask)))
        tgt = np.sort(np.concatenate([bg, coupled]))

        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=10.0, jitter_ms=25.0, n_surrogates=499, rng=42
        )
        assert res.peak_lag_ms == pytest.approx(3.0)
        assert res.p_global_excitatory == pytest.approx(1.0 / 500.0)
        assert res.peak_value > res.global_upper_band
        peak_idx = int(np.argmin(np.abs(res.lags_ms - 3.0)))
        assert res.q_excitatory[peak_idx] < 0.05
        assert res.asymmetry_index > 0.3

    def test_planted_inhibitory_trough_and_signed_asymmetry(self):
        rng = np.random.default_rng(23)
        src = np.sort(rng.uniform(0.0, 40.0, size=500))
        tgt_raw = np.sort(rng.uniform(0.0, 40.0, size=2500))
        keep = np.ones(tgt_raw.size, dtype=bool)
        lo = np.searchsorted(tgt_raw, src + 0.0035, side="left")
        hi = np.searchsorted(tgt_raw, src + 0.0045, side="right")
        for a, b in zip(lo, hi):
            if b > a:
                keep[a:b] &= rng.random(b - a) >= 0.95
        tgt = tgt_raw[keep]

        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=10.0, jitter_ms=20.0, n_surrogates=199, rng=7
        )
        assert res.trough_lag_ms == pytest.approx(4.0)
        assert res.trough_value < 0.0
        assert res.p_global_inhibitory <= 0.025
        assert res.trough_value < res.global_lower_band
        # Pure positive-lag inhibitory trough drives signed asymmetry_index negative
        assert res.asymmetry_index < 0.0

    def test_slow_comodulation_negative_control(self):
        """Conditionally independent trains sharing a slow 4 Hz rate wave must flatten under jitter."""
        rng = np.random.default_rng(314)
        duration_s = 60.0
        rate_fn = lambda t: 25.0 * (1.0 + 0.95 * np.sin(2.0 * np.pi * 4.0 * t))
        src = _inhomogeneous_poisson(rate_fn, duration_s, 50.0, rng)
        tgt = _inhomogeneous_poisson(rate_fn, duration_s, 50.0, rng)

        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=2.0, max_lag_ms=100.0, jitter_ms=25.0, n_surrogates=99, rng=99
        )
        center_mask = np.abs(res.lags_ms) <= 10.0
        edge_mask = np.abs(res.lags_ms) >= 80.0
        raw_bump = float(np.mean(res.raw_counts[center_mask]) - np.mean(res.raw_counts[edge_mask]))
        corr_bump = float(
            np.mean(res.corrected_counts[center_mask]) - np.mean(res.corrected_counts[edge_mask])
        )
        assert raw_bump > 15.0
        assert abs(corr_bump) < 0.15 * raw_bump
        assert res.p_global_excitatory > 0.05
        assert res.p_global_inhibitory > 0.05
        assert res.peak_value <= res.global_upper_band
        assert res.trough_value >= res.global_lower_band

    def test_h0_calibration_both_tails_and_surrogate_std(self):
        rng = np.random.default_rng(2027)
        fp_exc = 0
        fp_inh = 0
        fp_two_sided = 0
        n_pairs = 40
        for i in range(n_pairs):
            src = np.sort(rng.uniform(0.0, 12.0, size=140))
            tgt = np.sort(rng.uniform(0.0, 12.0, size=140))
            res = jnwb.cross_correlogram(
                src, tgt, bin_ms=2.0, max_lag_ms=16.0, jitter_ms=20.0, n_surrogates=39, alpha=0.10, rng=1000 + i
            )
            if res.p_global_excitatory <= 0.05:
                fp_exc += 1
            if res.p_global_inhibitory <= 0.05:
                fp_inh += 1
            if res.peak_value > res.global_upper_band or res.trough_value < res.global_lower_band:
                fp_two_sided += 1
        assert fp_exc <= 6
        assert fp_inh <= 6
        assert fp_two_sided <= 9

        # Check surrogate_std matches empirical SD of independent jitter draws
        src0 = np.sort(rng.uniform(0.0, 10.0, size=200))
        tgt0 = np.sort(rng.uniform(0.0, 10.0, size=200))
        res_sd = jnwb.cross_correlogram(
            src0, tgt0, bin_ms=2.0, max_lag_ms=10.0, jitter_ms=20.0, normalization="counts", n_surrogates=199, rng=5
        )
        assert np.all(np.isfinite(res_sd.surrogate_std))
        assert np.all(res_sd.surrogate_std > 0.0)
        # Under Poisson-like independence, SD of counts approximates sqrt(expected_counts) within 30%
        ratio = res_sd.surrogate_std / np.sqrt(np.maximum(res_sd.jitter_expected_counts, 1.0))
        assert float(np.median(ratio)) == pytest.approx(1.0, abs=0.3)


class TestSymmetryNormalizationAndLayouts:
    """Swap anti-symmetry, normalization formulas, multi-trial isolation, and sparse spans."""

    @pytest.mark.parametrize("norm", ["geometric_mean", "counts"])
    def test_swap_antisymmetry(self, norm):
        rng = np.random.default_rng(55)
        src = np.sort(rng.uniform(0.0, 10.0, size=200))
        tgt = np.sort(np.concatenate([rng.uniform(0.0, 10.0, size=180), src[:60] + 0.0042]))
        ab = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=20.0, jitter_ms=15.0, normalization=norm, n_surrogates=0
        )
        ba = jnwb.cross_correlogram(
            tgt, src, bin_ms=1.0, max_lag_ms=20.0, jitter_ms=15.0, normalization=norm, n_surrogates=0
        )
        assert np.allclose(ab.raw_counts, ba.raw_counts[::-1], atol=1e-12)
        assert np.allclose(ab.jitter_expected_counts, ba.jitter_expected_counts[::-1], atol=1e-12)
        assert np.allclose(ab.corrected_counts, ba.corrected_counts[::-1], atol=1e-12)
        assert np.allclose(ab.ccg_corrected, ba.ccg_corrected[::-1], atol=1e-12)
        assert ab.peak_lag_ms == pytest.approx(-ba.peak_lag_ms)
        assert ab.trough_lag_ms == pytest.approx(-ba.trough_lag_ms)
        assert ab.asymmetry_index == pytest.approx(-ba.asymmetry_index, abs=1e-12)

    def test_normalization_exact_identities(self):
        rng = np.random.default_rng(66)
        src = np.sort(rng.uniform(0.0, 5.0, size=80))
        tgt = np.sort(rng.uniform(0.0, 5.0, size=120))
        r_gm = jnwb.cross_correlogram(src, tgt, bin_ms=2.0, max_lag_ms=10.0, normalization="geometric_mean", n_surrogates=0)
        r_sr = jnwb.cross_correlogram(src, tgt, bin_ms=2.0, max_lag_ms=10.0, normalization="source_rate", n_surrogates=0)
        r_ct = jnwb.cross_correlogram(src, tgt, bin_ms=2.0, max_lag_ms=10.0, normalization="counts", n_surrogates=0)
        assert np.allclose(r_gm.ccg_raw * np.sqrt(80.0 * 120.0), r_ct.raw_counts)
        assert np.allclose(r_sr.ccg_raw * (80.0 * 0.002), r_ct.raw_counts)
        assert np.allclose(r_ct.ccg_corrected, r_ct.corrected_counts)

    def test_multitrial_isolation_and_mixed_empty_trials(self):
        rng = np.random.default_rng(77)
        src_trials = [np.sort(rng.uniform(0.0, 1.0, size=25)) for _ in range(8)]
        tgt_trials = [np.sort(s + 0.002) for s in src_trials]
        # Append mixed empty/non-empty trials
        src_trials_mix = src_trials + [np.array([]), np.array([0.2, 0.5])]
        tgt_trials_mix = tgt_trials + [np.array([0.1, 0.3]), np.array([])]
        res_mt = jnwb.cross_correlogram(
            src_trials_mix, tgt_trials_mix, bin_ms=1.0, max_lag_ms=15.0, jitter_ms=10.0, n_surrogates=0
        )
        src_cat = np.concatenate([s + 100.0 * k for k, s in enumerate(src_trials)])
        tgt_cat = np.concatenate([t + 100.0 * k for k, t in enumerate(tgt_trials)])
        res_1d = jnwb.cross_correlogram(
            src_cat, tgt_cat, bin_ms=1.0, max_lag_ms=15.0, jitter_ms=10.0, n_surrogates=0
        )
        assert res_mt.n_trials == 10
        assert res_mt.diagnostics["is_1d_input"] is False
        assert np.allclose(res_mt.raw_counts, res_1d.raw_counts)
        assert np.allclose(res_mt.jitter_expected_counts, res_1d.jitter_expected_counts)
        # Reversing trial order breaks exact +2 ms lock (no cross-trial leakage)
        res_shuf = jnwb.cross_correlogram(
            src_trials, tgt_trials[::-1], bin_ms=1.0, max_lag_ms=15.0, jitter_ms=10.0, n_surrogates=0
        )
        assert res_shuf.peak_value < 0.5 * res_1d.peak_value

    def test_jitter_none_and_large_lag_ratio_memory_safety(self):
        src = np.array([0.1, 0.2, 0.3])
        tgt = np.array([0.102, 0.202, 0.302])
        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=10.0, jitter_ms=None, n_surrogates=0
        )
        assert res.jitter_expected_counts is None
        assert res.ccg_jitter_mean is None
        assert np.array_equal(res.corrected_counts, res.raw_counts)
        assert res.peak_lag_ms == pytest.approx(2.0)

        # Sparse O(n_bins) jitter expectation stays fast and tiny even at large max_lag_ms / jitter_ms
        res_wide = jnwb.cross_correlogram(
            np.array([0.1, 10.0]), np.array([0.103, 10.003]),
            bin_ms=0.5, max_lag_ms=1000.0, jitter_ms=2.0, n_surrogates=0,
        )
        assert res_wide.lags_ms.size == 4001
        assert res_wide.peak_lag_ms == pytest.approx(3.0)

    def test_sparse_huge_span_and_precision_guard(self):
        src = np.linspace(0.0, 1e6, 40)
        tgt = src + 0.003
        res = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=10.0, jitter_ms=25.0, n_surrogates=10, rng=1
        )
        assert res.peak_lag_ms == pytest.approx(3.0)
        assert res.raw_counts[res.lags_ms == 3.0][0] == pytest.approx(40.0)
        with pytest.raises(ValueError, match="precision limit"):
            jnwb.cross_correlogram(
                np.array([1e13, 1e13 + 1.0]), np.array([1e13 + 0.003]),
                bin_ms=1.0, jitter_ms=25.0, n_surrogates=0
            )


class TestEdgeCasesSerializationAndValidation:
    """Empty trains, n_surrogates=1, seed_entropy reproducibility, to_dict, and input errors."""

    def test_empty_trains_counts_norm_and_n_surrogates_one(self):
        res_empty = jnwb.cross_correlogram(
            np.array([]), np.array([0.1, 0.2]), bin_ms=1.0, max_lag_ms=10.0, n_surrogates=10, rng=0
        )
        assert res_empty.diagnostics["empty_pair"] is True
        assert np.all(np.isnan(res_empty.ccg_corrected))
        assert np.isnan(res_empty.peak_lag_ms)
        assert np.isnan(res_empty.p_global_excitatory)
        assert np.all(np.isnan(res_empty.p_excitatory))

        res_empty_cnt = jnwb.cross_correlogram(
            [], [0.1, 0.2], bin_ms=1.0, max_lag_ms=5.0, normalization="counts", n_surrogates=0
        )
        assert np.all(res_empty_cnt.ccg_corrected == 0.0)
        assert np.isnan(res_empty_cnt.asymmetry_index)

        src = np.array([0.1, 0.5, 0.9])
        tgt = np.array([0.102, 0.502, 0.902])
        res_one = jnwb.cross_correlogram(
            src, tgt, bin_ms=1.0, max_lag_ms=10.0, jitter_ms=25.0, n_surrogates=1, rng=5
        )
        assert np.all(np.isnan(res_one.surrogate_std))

    def test_reproducibility_generator_and_serialization(self):
        rng = np.random.default_rng(19)
        src = np.sort(rng.uniform(0.0, 5.0, size=100))
        tgt = np.sort(rng.uniform(0.0, 5.0, size=100))
        gen = np.random.default_rng(999)
        r1 = jnwb.cross_correlogram(src, tgt, bin_ms=1.0, n_surrogates=19, rng=gen)
        r2 = jnwb.cross_correlogram(src, tgt, bin_ms=1.0, n_surrogates=19, rng=r1.seed_entropy)
        assert np.array_equal(r1.p_excitatory, r2.p_excitatory)
        assert np.array_equal(r1.p_inhibitory, r2.p_inhibitory)
        assert np.array_equal(r1.q_excitatory, r2.q_excitatory)
        assert np.array_equal(r1.q_inhibitory, r2.q_inhibitory)
        assert r1.p_global_excitatory == r2.p_global_excitatory
        assert r1.p_global_inhibitory == r2.p_global_inhibitory
        assert r1.global_upper_band == r2.global_upper_band
        assert r1.global_lower_band == r2.global_lower_band
        assert r1["peak_lag_ms"] == r1.peak_lag_ms
        d = r1.to_dict()
        json.dumps(d)
        d["params"]["bin_ms"] = -999.0
        d["diagnostics"]["empty_pair"] = True
        assert r1.params["bin_ms"] == 1.0
        assert r1.diagnostics["empty_pair"] is False

    def test_input_validation(self):
        s = np.array([0.1, 0.2, 0.3])
        with pytest.raises(TypeError):
            jnwb.cross_correlogram(s, s, bin_ms=1.0)
        with pytest.raises(TypeError):
            jnwb.cross_correlogram(s, s, n_surrogates=0)
        with pytest.raises(TypeError):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, n_surrogates=0, rng=1.5)
        with pytest.raises(ValueError, match="source_spikes"):
            jnwb.cross_correlogram(np.array([0.1, np.nan]), s, bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="source_spikes"):
            jnwb.cross_correlogram(np.array([0.1, np.inf]), s, bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="source_spikes"):
            jnwb.cross_correlogram(np.array([0.1, -np.inf]), s, bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="source_spikes"):
            jnwb.cross_correlogram(np.array([1 + 2j]), s, bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="source_spikes"):
            jnwb.cross_correlogram(np.array([], dtype=object), s, bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="target_spikes"):
            jnwb.cross_correlogram(s, np.array([True, False]), bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="1-D"):
            jnwb.cross_correlogram(np.ones((2, 3)), np.ones((2, 3)), bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="1-D"):
            jnwb.cross_correlogram([np.ones((2, 2))], [s], bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="bool"):
            jnwb.cross_correlogram([[True, False]], [s], bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="trial count"):
            jnwb.cross_correlogram([s, s], [s], bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="layout"):
            jnwb.cross_correlogram(s, [s], bin_ms=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="integer multiple"):
            jnwb.cross_correlogram(s, s, bin_ms=3.0, max_lag_ms=10.0, n_surrogates=0)
        with pytest.raises(ValueError, match="strictly greater"):
            jnwb.cross_correlogram(s, s, bin_ms=5.0, max_lag_ms=20.0, jitter_ms=5.0, n_surrogates=0)
        with pytest.raises(ValueError, match="requires jitter_ms"):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, jitter_ms=None, n_surrogates=10)
        with pytest.raises(ValueError, match="normalization"):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, normalization="bad", n_surrogates=0)
        with pytest.raises(ValueError, match="alpha"):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, alpha=1.0, n_surrogates=0)
        with pytest.raises(ValueError, match="n_surrogates"):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, n_surrogates=-1)
        with pytest.raises(ValueError, match="n_surrogates"):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, n_surrogates=1.5)
        with pytest.raises(ValueError, match="n_surrogates"):
            jnwb.cross_correlogram(s, s, bin_ms=1.0, n_surrogates=True)
        with pytest.raises(ValueError, match="maximum supported half-bins"):
            jnwb.cross_correlogram(s, s, bin_ms=1e-300, max_lag_ms=1e300, n_surrogates=0)
        with pytest.raises(ValueError, match="overflows float64"):
            jnwb.cross_correlogram(s, s, bin_ms=10**400, max_lag_ms=10.0, n_surrogates=0)
