"""Estimand choices fixed by ruling, and output row placement of the re-referencing functions.

``laplacian_reference`` keeps each contact in its input position; ``bipolar_reference``
returns its rows in ``channel_order``. These tests pin the current behaviour.
"""

import math

import numpy as np
import pandas as pd

from jnwb.spectral._reference import bipolar_reference, laplacian_reference
from jnwb.spiking import compute_response_metrics
from jnwb.statistics._trials import detect_trial_cycles


def _distinct_rows():
    rng = np.random.default_rng(17132)
    x = rng.standard_normal((4, 50))
    order = np.array([2, 0, 3, 1])
    return x, order


def test_laplacian_places_each_contact_at_its_input_row():
    x, order = _distinct_rows()
    out = laplacian_reference(x, order)
    # Interior depth position i = 1: contact order[1] = 0, neighbours order[0] = 2, order[2] = 3.
    i = 1
    expected = x[order[i]] - 0.5 * (x[order[i - 1]] + x[order[i + 1]])
    np.testing.assert_allclose(out[order[i]], expected, rtol=1e-12)
    # Edge: depth position 0 = contact order[0] = 2, single neighbour order[1] = 0.
    np.testing.assert_allclose(out[order[0]], x[order[0]] - x[order[1]], rtol=1e-12)


def test_bipolar_rows_follow_channel_order():
    x, order = _distinct_rows()
    out = bipolar_reference(x, order)
    assert out.shape == (3, x.shape[1])
    for i in range(3):
        np.testing.assert_allclose(out[i], x[order[i + 1]] - x[order[i]], rtol=1e-12)


# Response z-score: the baseline SD is taken with ddof 1.

def _zscore_trains():
    """Ten trials, onsets 10 s apart. Baseline window (-0.2, 0) s, response (0, 0.15) s.

    Baseline counts are distinct, so the across-trial SD is non-degenerate.
    """
    onsets = 10.0 * np.arange(10)
    b_counts = np.array([1, 4, 7, 2, 9, 5, 0, 8, 3, 6])
    r_counts = np.array([5, 3, 8, 1, 6, 4, 9, 2, 7, 10])
    spikes = []
    for t0, nb, nr in zip(onsets, b_counts, r_counts):
        spikes += [t0 - 0.19 + 0.01 * j for j in range(nb)]
        spikes += [t0 + 0.01 + 0.01 * j for j in range(nr)]
    return np.sort(np.array(spikes)), onsets, b_counts, r_counts


def test_response_zscore_divides_by_baseline_sd_with_ddof_one():
    spikes, onsets, b_counts, r_counts = _zscore_trains()
    m = compute_response_metrics(spikes, onsets, (-0.2, 0.0), (0.0, 0.15))
    base_rate = b_counts / 0.2
    resp_rate = r_counts / 0.15
    expected = (resp_rate.mean() - base_rate.mean()) / np.std(base_rate, ddof=1)
    np.testing.assert_allclose(m["response_zscore"], expected, rtol=1e-12)


def test_one_baseline_trial_sets_no_response_zscore():
    m = compute_response_metrics(np.array([0.05, 0.1]), np.array([0.0]), (-0.2, 0.0), (0.0, 0.15))
    assert math.isnan(m["response_zscore"])


def test_constant_baseline_gives_nan_response_zscore():
    onsets = 10.0 * np.arange(5)
    # One baseline spike and one response spike in every trial: no baseline variance.
    spikes = np.sort(np.concatenate([onsets - 0.1, onsets + 0.05]))
    m = compute_response_metrics(spikes, onsets, (-0.2, 0.0), (0.0, 0.15))
    assert math.isnan(m["response_zscore"])


# Trial cycles: the gap threshold uses the median of positive gaps only.

def _cycle_table(starts):
    return pd.DataFrame({"start_time": np.asarray(starts, dtype=float)})


def test_duplicated_trial_rows_give_the_cycles_of_the_deduplicated_table():
    starts = [0.0, 1.0, 2.0, 3.0, 50.0, 51.0, 52.0, 53.0]
    dedup = detect_trial_cycles(_cycle_table(starts))
    # Every row written twice, in place: each original row and its duplicate share a cycle.
    doubled = [t for t in starts for _ in range(2)]
    dup = detect_trial_cycles(_cycle_table(doubled))
    np.testing.assert_array_equal(dup, np.repeat(dedup, 2))
    np.testing.assert_array_equal(dedup, [0, 0, 0, 0, 1, 1, 1, 1])


def test_all_zero_gaps_give_one_cycle():
    cycles = detect_trial_cycles(_cycle_table([5.0, 5.0, 5.0, 5.0]))
    np.testing.assert_array_equal(cycles, [0, 0, 0, 0])
