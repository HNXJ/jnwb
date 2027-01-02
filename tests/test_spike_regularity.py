"""Tests for :func:`jnwb.spiking.spike_regularity_and_bursts`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import poisson

import jnwb
from jnwb import SpikeRegularityResult, spike_regularity_and_bursts


def _refractory_poisson(
    rate_hz: float,
    refractory_s: float,
    duration_s: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Simulate a renewal Poisson process with dead-time refractory period ``R``."""
    # Expected ISI is R + 1 / lam_free = 1 / rate_hz => lam_free = rate_hz / (1 - rate_hz * R)
    if rate_hz * refractory_s >= 1.0:
        raise ValueError("rate_hz * refractory_s must be < 1")
    lam_free = rate_hz / (1.0 - rate_hz * refractory_s)
    t = 0.0
    spikes = []
    while t < duration_s:
        t += refractory_s + float(rng.exponential(1.0 / lam_free))
        if t < duration_s:
            spikes.append(t)
    return np.asarray(spikes, dtype=np.float64)


def test_clock_regular_oracle() -> None:
    st = np.arange(0.0, 10.0, 0.05)  # 200 spikes, constant 50 ms ISI
    res = spike_regularity_and_bursts(st, signal_class="spikes")
    assert isinstance(res, SpikeRegularityResult)
    assert res.cv == pytest.approx(0.0, abs=1e-12)
    assert res.cv2 == pytest.approx(0.0, abs=1e-12)
    assert res.lv == pytest.approx(0.0, abs=1e-12)
    assert res.lvr == pytest.approx(0.0, abs=1e-12)
    assert res.mean_isi_ms == pytest.approx(50.0, rel=1e-12)
    assert res.median_isi_ms == pytest.approx(50.0, rel=1e-12)
    assert res.n_spikes == 200
    assert res.n_isis == 199
    assert res.n_isi_pairs == 198
    assert res.n_bursts == 0
    assert res.burst_spike_fraction == pytest.approx(0.0)
    assert res.burst_rate_hz == pytest.approx(0.0)
    assert math.isnan(res.max_surprise)
    assert not res.is_degenerate
    assert res.diagnostics["reason"] is None


def test_alternating_isi_closed_form_oracle() -> None:
    a, b = 0.010, 0.050  # 10 ms and 50 ms
    isis = np.tile([a, b], 50)
    st = np.concatenate([[0.0], np.cumsum(isis)])
    refr_ms = 5.0
    r_s = refr_ms / 1000.0
    u = abs(a - b) / (a + b)
    expected_cv2 = 2.0 * u
    expected_lv = 3.0 * (u ** 2)
    expected_lvr = 3.0 * (u ** 2) * (1.0 + 4.0 * r_s / (a + b))

    res = spike_regularity_and_bursts(
        st, refractory_ms=refr_ms, signal_class="spikes"
    )
    assert res.cv2 == pytest.approx(expected_cv2, rel=1e-12)
    assert res.lv == pytest.approx(expected_lv, rel=1e-12)
    assert res.lvr == pytest.approx(expected_lvr, rel=1e-12)
    assert res.cv == pytest.approx(jnwb.isi_cv(st), rel=1e-12)

    # refractory_ms=0.0 recovers lvr == lv identically.
    res0 = spike_regularity_and_bursts(
        st, refractory_ms=0.0, signal_class="spikes"
    )
    assert res0.lvr == res0.lv


def test_stationary_poisson_unity_and_low_false_bursts() -> None:
    rng = np.random.default_rng(12345)
    isis = rng.exponential(0.1, size=5000)  # 10 Hz Poisson, 500 s
    st = np.cumsum(isis)
    res = spike_regularity_and_bursts(
        st, refractory_ms=0.0, surprise_threshold=3.0, signal_class="spikes"
    )
    assert res.cv == pytest.approx(1.0, abs=0.05)
    assert res.cv2 == pytest.approx(1.0, abs=0.05)
    assert res.lv == pytest.approx(1.0, abs=0.05)
    assert res.lvr == pytest.approx(1.0, abs=0.05)
    assert res.burst_spike_fraction < 0.05


def test_rate_nonstationarity_invariance_control() -> None:
    rng = np.random.default_rng(2026)
    # Piecewise 10x rate modulation: 200 spikes each at 2 Hz (~100 s) and 20 Hz (~10 s), repeated.
    segs = []
    t0 = 0.0
    for _ in range(4):
        isis_low = rng.exponential(1.0 / 2.0, size=200)
        segs.append(t0 + np.cumsum(isis_low))
        t0 = float(segs[-1][-1])
        isis_high = rng.exponential(1.0 / 20.0, size=200)
        segs.append(t0 + np.cumsum(isis_high))
        t0 = float(segs[-1][-1])
    st = np.concatenate(segs)
    res = spike_regularity_and_bursts(
        st, refractory_ms=0.0, signal_class="spikes"
    )
    assert res.cv > 1.35
    assert res.cv2 == pytest.approx(1.0, abs=0.06)
    assert res.lv == pytest.approx(1.0, abs=0.06)
    assert res.lvr == pytest.approx(1.0, abs=0.06)


def test_refractory_compensation_lv_vs_lvr() -> None:
    from scipy.integrate import quad

    rng = np.random.default_rng(7)
    r_ms = 5.0
    r_s = r_ms / 1000.0
    st_low = _refractory_poisson(5.0, r_s, 400.0, rng)
    st_mid = _refractory_poisson(20.0, r_s, 150.0, rng)
    st_high = _refractory_poisson(60.0, r_s, 80.0, rng)
    res_low = spike_regularity_and_bursts(
        st_low, refractory_ms=r_ms, signal_class="spikes"
    )
    res_mid = spike_regularity_and_bursts(
        st_mid, refractory_ms=r_ms, signal_class="spikes"
    )
    res_high = spike_regularity_and_bursts(
        st_high, refractory_ms=r_ms, signal_class="spikes"
    )

    # Exact closed-form expectations for dead-time Poisson with I = R + Exp(lam_free).
    # Writing S = X1 + X2 ~ Gamma(2, lam_free) gives E[Lv] = E[S^2/(S+2R)^2] and
    # E[LvR] = E[S^2(S+6R)/(S+2R)^3], cancelling the O(R/S) term identically.
    lam_free_high = 60.0 / (1.0 - 60.0 * r_s)
    expected_lv_high, _ = quad(
        lambda s: (lam_free_high**2) * s * math.exp(-lam_free_high * s) * (s**2) / ((s + 2.0 * r_s) ** 2),
        0.0,
        np.inf,
    )
    expected_lvr_high, _ = quad(
        lambda s: (lam_free_high**2) * s * math.exp(-lam_free_high * s) * (s**2) * (s + 6.0 * r_s) / ((s + 2.0 * r_s) ** 3),
        0.0,
        np.inf,
    )

    # High firing rate strongly depresses uncompensated Lv, while LvR cancels O(R/S).
    assert res_high.lv < res_low.lv - 0.30
    assert res_high.lv == pytest.approx(expected_lv_high, abs=0.04)
    assert res_high.lvr == pytest.approx(expected_lvr_high, abs=0.04)
    assert abs(res_high.lvr - 1.0) < abs(res_high.lv - 1.0)
    assert res_mid.lvr == pytest.approx(1.0, abs=0.12)


def test_planted_bursts_recovery_and_exact_surprise_formula() -> None:
    # Sparse 1 Hz background across 40 s + two planted 5-spike bursts at 100 Hz.
    bg = np.arange(0.0, 40.0, 1.0)
    b1 = 10.2 + np.array([0.0, 0.01, 0.02, 0.03, 0.04])
    b2 = 25.5 + np.array([0.0, 0.01, 0.02, 0.03, 0.04])
    st = np.sort(np.concatenate([bg, b1, b2]))
    duration_s = 40.0
    res = spike_regularity_and_bursts(
        st,
        duration_s=duration_s,
        surprise_threshold=3.0,
        min_burst_spikes=3,
        signal_class="spikes",
    )
    assert res.n_bursts == 2
    assert res.diagnostics["rate_source"] == "duration_s"
    assert res.mean_rate_hz == pytest.approx(st.size / duration_s, rel=1e-12)
    assert res.burst_spike_fraction == pytest.approx(10 / st.size, rel=1e-12)
    assert res.burst_rate_hz == pytest.approx(2 / duration_s, rel=1e-12)
    assert res.mean_spikes_per_burst == pytest.approx(5.0)
    assert res.mean_burst_duration_ms == pytest.approx(40.0, rel=1e-9)
    assert res.mean_intraburst_rate_hz == pytest.approx(100.0, rel=1e-9)

    lam = st.size / duration_s
    expected_s = -float(poisson.logsf(5 - 2, lam * 0.04)) / math.log(10.0)
    for idx, (burst, planted) in enumerate(zip(res.bursts, (b1, b2))):
        assert burst["trial_index"] == 0
        assert burst["n_spikes"] == 5
        assert burst["start_s"] == pytest.approx(float(planted[0]), abs=1e-12)
        assert burst["end_s"] == pytest.approx(float(planted[-1]), abs=1e-12)
        assert burst["surprise"] == pytest.approx(expected_s, rel=1e-12)
        if idx > 0:
            assert burst["start_s"] > res.bursts[idx - 1]["end_s"]


def test_multi_trial_non_bridging_and_shift_invariance() -> None:
    rng = np.random.default_rng(99)
    base_trials = [np.sort(rng.uniform(0.0, 2.0, 30)) for _ in range(5)]
    # Plant a tight 5-spike burst in trial 2 only.
    base_trials[2] = np.sort(
        np.concatenate([base_trials[2], 0.5 + np.array([0.0, 0.005, 0.01, 0.015, 0.02])])
    )
    shifted_trials = [tr + 1000.0 * m for m, tr in enumerate(base_trials)]

    r_base = spike_regularity_and_bursts(base_trials, signal_class="spikes")
    r_shift = spike_regularity_and_bursts(shifted_trials, signal_class="spikes")

    assert r_base.n_trials == 5
    assert r_base.params["is_multi_trial"] is True
    assert r_base.cv == pytest.approx(r_shift.cv, rel=1e-9)
    assert r_base.cv2 == pytest.approx(r_shift.cv2, rel=1e-9)
    assert r_base.lv == pytest.approx(r_shift.lv, rel=1e-9)
    assert r_base.lvr == pytest.approx(r_shift.lvr, rel=1e-9)
    assert r_base.n_bursts == r_shift.n_bursts >= 1
    assert r_base.burst_spike_fraction == pytest.approx(
        r_shift.burst_spike_fraction, rel=1e-12
    )
    assert any(b["trial_index"] == 2 for b in r_base.bursts)
    assert any(b["trial_index"] == 2 for b in r_shift.bursts)

    # Confirm trial offsets never bleed into ISIs: max ISI cannot exceed 2.0 s.
    assert r_shift.mean_isi_ms < 200.0


def test_unsorted_input_and_mapping_json_roundtrip() -> None:
    st_sorted = np.array([0.1, 0.2, 0.35, 0.5, 0.62, 0.9])
    st_shuffled = st_sorted[[3, 0, 5, 2, 1, 4]]
    r1 = spike_regularity_and_bursts(st_sorted, signal_class="spikes")
    r2 = spike_regularity_and_bursts(st_shuffled, signal_class="spikes")
    assert r1.cv == pytest.approx(r2.cv, rel=1e-14)
    assert r1.lvr == pytest.approx(r2.lvr, rel=1e-14)
    assert r1["cv2"] == r1.cv2
    d = r1.to_dict()
    encoded = json.dumps(d)
    decoded = json.loads(encoded)
    assert decoded["n_spikes"] == 6
    assert decoded["cv"] == pytest.approx(r1.cv, rel=1e-12)


def test_extreme_scale_offset_and_duplicate_timestamps() -> None:
    # Extreme scale/spacing with well-resolved differences.
    st_huge = np.array([0.0, 1e100, 2e100, 3e100, 4e100])
    res_huge = spike_regularity_and_bursts(st_huge, signal_class="spikes")
    assert res_huge.cv == pytest.approx(0.0, abs=1e-12)
    assert res_huge.cv2 == pytest.approx(0.0, abs=1e-12)
    assert res_huge.lv == pytest.approx(0.0, abs=1e-12)
    assert res_huge.lvr == pytest.approx(0.0, abs=1e-12)

    # Exact power-of-2 regular subnormal ISIs with refractory_ms > 0 must yield lvr == 0.0
    # (no 0*inf NaN), and extreme refractory_ms with identical ISIs must likewise yield 0.0.
    st_sub = np.array([0.0, 2.0**-1050, 2.0**-1049])
    res_sub = spike_regularity_and_bursts(
        st_sub, refractory_ms=5.0, signal_class="spikes"
    )
    assert res_sub.lvr == 0.0
    res_refr_huge = spike_regularity_and_bursts(
        np.array([0.0, 1e-5, 2e-5]), refractory_ms=1e308, signal_class="spikes"
    )
    assert res_refr_huge.lvr == 0.0

    # Duplicate timestamps create zero-sum ISI pairs and zero-duration burst seeds.
    st_dup = np.array([0.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.5])
    res_dup = spike_regularity_and_bursts(st_dup, signal_class="spikes")
    assert res_dup.diagnostics["n_zero_sum_pairs"] >= 1
    assert res_dup.diagnostics["n_nonfinite_sum_pairs"] == 0
    assert res_dup.diagnostics["n_zero_duration_bursts_skipped"] >= 1
    assert math.isfinite(res_dup.lvr)


def test_extreme_surprise_underflow_recovery_and_min_burst_spikes_two() -> None:
    from jnwb._spike_regularity import _poisson_surprise_base10

    # P(Pois(0.02) >= 99) < 1e-324 underflows scipy's pdtrc, so log-space series must engage.
    s_100 = _poisson_surprise_base10(100, 0.1, 0.2)
    tail_100 = 1.0 + 0.02 / 100.0 + (0.02 / 100.0) * (0.02 / 101.0)
    expected_100 = -(
        99 * math.log(0.02) - 0.02 - math.lgamma(100) + math.log(tail_100)
    ) / math.log(10.0)
    assert math.isfinite(s_100)
    assert s_100 == pytest.approx(expected_100, rel=1e-12)
    assert s_100 > 320.0

    # Extreme tiny mu = 1e-170 with n = 3 (k = 2) -> log10 P ≈ -340.3.
    s_3 = _poisson_surprise_base10(3, 1e-100, 1e-70)
    expected_3 = -(2 * math.log(1e-170) - math.lgamma(3)) / math.log(10.0)
    assert math.isfinite(s_3)
    assert s_3 == pytest.approx(expected_3, rel=1e-10)

    # End-to-end extreme burst must traverse the underflow fallback (mu=0.012, log10 P ~ -346)
    # and must NOT be silently dropped.
    bg = np.arange(0.0, 2000.0, 10.0)  # 200 spikes over 5000 s (0.06 Hz with 100-spike burst)
    burst = 500.0 + np.linspace(0.0, 0.2, 100)
    res_ext = spike_regularity_and_bursts(
        np.sort(np.concatenate([bg, burst])),
        duration_s=5000.0,
        surprise_threshold=3.0,
        min_burst_spikes=3,
        signal_class="spikes",
    )
    assert res_ext.n_bursts >= 1
    assert any(b["n_spikes"] >= 100 and b["surprise"] > 320.0 for b in res_ext.bursts)

    # min_burst_spikes=2 detects tight 2-spike doublets.
    bg2 = np.arange(0.0, 20.0, 1.0)
    doublet = np.array([10.5, 10.501])
    res2 = spike_regularity_and_bursts(
        np.sort(np.concatenate([bg2, doublet])),
        duration_s=20.0,
        surprise_threshold=2.0,
        min_burst_spikes=2,
        signal_class="spikes",
    )
    assert res2.n_bursts == 1
    assert res2.bursts[0]["n_spikes"] == 2

    # Empty train with explicit duration_s > 0 reports burst_rate_hz == 0.0 and NaN fraction.
    res_empty = spike_regularity_and_bursts(
        np.array([], dtype=float), duration_s=10.0, signal_class="spikes"
    )
    assert res_empty.is_degenerate is True
    assert res_empty.burst_rate_hz == 0.0
    assert math.isnan(res_empty.burst_spike_fraction)


def test_pdtrc_parity_and_dense_train_speed() -> None:
    import time

    from jnwb._spike_regularity import _poisson_surprise_base10

    for n_sp, lam, dt in (
        (2, 1.0, 0.05),
        (3, 5.0, 0.02),
        (5, 2.0, 0.10),
        (10, 0.5, 0.30),
        (25, 10.0, 0.50),
        (40, 2.0, 15.0),
    ):
        expected = -float(poisson.logsf(n_sp - 2, lam * dt)) / math.log(10.0)
        got = _poisson_surprise_base10(n_sp, lam, dt)
        assert got == pytest.approx(max(0.0, expected), rel=1e-12, abs=1e-12)

    rng = np.random.default_rng(31415)
    st = np.cumsum(rng.exponential(1.0 / 50.0, size=50_000))
    t0 = time.perf_counter()
    res = spike_regularity_and_bursts(st, signal_class="spikes")
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"50k-spike burst detection took {elapsed:.2f}s (expected < 2.0s)"
    assert res.n_spikes == 50_000
    assert res.cv2 == pytest.approx(1.0, abs=0.03)


def test_sub_picosecond_duration_guard() -> None:
    st_tiny = np.array([0.0, 1e-13, 2e-13])
    with pytest.raises(ValueError, match="duration_s"):
        spike_regularity_and_bursts(st_tiny, duration_s=1e-15, signal_class="spikes")


@pytest.mark.parametrize(
    "st,expected_reason",
    [
        (np.array([], dtype=float), "empty_spike_train"),
        (np.array([1.0]), "zero_duration"),
        (np.array([1.0, 1.0]), "zero_duration"),
        (np.array([1.0, 2.0]), "insufficient_isi_pairs"),
    ],
)
def test_degenerate_trains(st: np.ndarray, expected_reason: str) -> None:
    res = spike_regularity_and_bursts(st, signal_class="spikes")
    assert res.is_degenerate is True
    assert res.diagnostics["reason"] == expected_reason
    assert math.isnan(res.cv2)
    assert math.isnan(res.lv)
    assert math.isnan(res.lvr)


def test_explicit_duration_shorter_than_span_and_invalid_inputs() -> None:
    st = np.array([0.0, 0.5, 1.0, 1.5, 2.0])
    with pytest.raises(ValueError, match="duration_s"):
        spike_regularity_and_bursts(st, duration_s=1.0, signal_class="spikes")

    with pytest.raises(ValueError, match="non-finite"):
        spike_regularity_and_bursts(
            np.array([0.0, np.nan, 1.0]), signal_class="spikes"
        )
    with pytest.raises(ValueError, match="non-finite"):
        spike_regularity_and_bursts(
            np.array([0.0, np.inf, 1.0]), signal_class="spikes"
        )
    with pytest.raises(ValueError, match="boolean"):
        spike_regularity_and_bursts([True, False, True], signal_class="spikes")
    with pytest.raises(ValueError, match="real numeric"):
        spike_regularity_and_bursts(
            np.array([0.0 + 1j, 1.0 + 0j, 2.0]), signal_class="spikes"
        )
    with pytest.raises(ValueError, match="spike_times"):
        spike_regularity_and_bursts(
            np.ma.masked_array([0.0, 1.0, 2.0], mask=[False, True, False]),
            signal_class="spikes",
        )
    with pytest.raises(ValueError, match="spike_times"):
        spike_regularity_and_bursts(
            pd.DataFrame({"t": [0.0, 1.0, 2.0]}), signal_class="spikes"
        )
    with pytest.raises(ValueError, match="1-D"):
        spike_regularity_and_bursts(np.ones((2, 3)), signal_class="spikes")
    with pytest.raises(ValueError, match="mix"):
        spike_regularity_and_bursts(
            [0.1, np.array([0.2, 0.3])], signal_class="spikes"
        )
    with pytest.raises(ValueError, match="overflow"):
        spike_regularity_and_bursts(
            np.array([-1e308, 0.0, 1e308]), signal_class="spikes"
        )

    for kwargs in (
        {"refractory_ms": -1.0},
        {"refractory_ms": True},
        {"refractory_ms": np.nan},
        {"surprise_threshold": 0.0},
        {"surprise_threshold": -2.0},
        {"surprise_threshold": np.inf},
        {"min_burst_spikes": 1},
        {"min_burst_spikes": 2.5},
        {"min_burst_spikes": True},
        {"duration_s": 0.0},
        {"duration_s": -5.0},
        {"duration_s": True},
        {"signal_class": "not_a_class"},
    ):
        with pytest.raises(ValueError):
            spike_regularity_and_bursts(st, **kwargs)
