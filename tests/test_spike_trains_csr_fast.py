"""Parity, edge-case, and fallback tests for SpikeTrainsCSR fast-path kernels."""

from __future__ import annotations

import numpy as np
import pytest

from jnwb._bins import (
    bin_edges,
    onset_locked_counts,
    onset_locked_counts_right,
    onset_window,
)
from jnwb.spiking import SpikeTrainsCSR


def _ref_window_counts(
    csr: SpikeTrainsCSR,
    onsets: np.ndarray,
    start_s: float,
    stop_s: float,
    *,
    right_closed: bool = False,
    dtype=np.int32,
) -> np.ndarray:
    dt = np.float64 if dtype is None else np.dtype(dtype)
    out = np.empty((csr.n_units, onsets.size), dtype=dt)
    for u_i in range(csr.n_units):
        st = csr.unit_spikes(u_i)
        lo, hi = onset_window(st, onsets, start_s, stop_s, right_closed=right_closed)
        out[u_i] = hi - lo
    return out


def _ref_bin_counts(
    csr: SpikeTrainsCSR,
    onsets: np.ndarray,
    window_s: tuple[float, float],
    bin_ms: float,
    *,
    label: str = "center",
    dtype=np.int32,
) -> np.ndarray:
    t0, t1 = float(window_s[0]), float(window_s[1])
    bin_sec = float(bin_ms) / 1000.0
    n_bins = int(round((t1 - t0) / bin_sec))
    edges = bin_edges(t0, bin_sec, n_bins)
    dt = np.float64 if dtype is None else np.dtype(dtype)
    out = np.empty((csr.n_units, onsets.size, n_bins), dtype=dt)
    for u_i in range(csr.n_units):
        st = csr.unit_spikes(u_i)
        if label == "right":
            c = onset_locked_counts_right(st, onsets, t0, t1, edges, 1.0, is_sorted=True)
        else:
            c = onset_locked_counts(
                st, onsets, t0, t1, edges, 1.0, right_closed=False, is_sorted=True
            )
        out[u_i] = c
    return out


def _build_fixture() -> tuple[SpikeTrainsCSR, np.ndarray]:
    rng = np.random.default_rng(20261224)
    # Mix empty unit, dense unit, and tricky ulp-sensitive boundary spikes
    trains = [
        np.array([], dtype=np.float64),
        np.array([0.03, 0.3, 1.9, 2.0, 2.0 + 0.1, 2.0 + 0.2, 5.0]),
        np.sort(rng.uniform(0.0, 10.0, size=250)),
        np.sort(rng.uniform(0.0, 10.0, size=40)),
        np.array([1.0, 1.0, 1.0, 1.05, 1.1, 1.15, 1.2]),
    ]
    csr = SpikeTrainsCSR.from_trains(trains, unit_ids=np.array([10, 20, 30, 40, 50]))
    onsets = np.array([0.03, 1.0, 2.0, 3.33, 5.0, 7.5], dtype=np.float64)
    return csr, onsets


@pytest.mark.parametrize("right_closed", [False, True])
@pytest.mark.parametrize("dtype", [np.int32, np.int64, np.float64, None])
def test_window_counts_exact_parity(right_closed: bool, dtype) -> None:
    csr, onsets = _build_fixture()
    got = csr.window_counts(onsets, -0.1, 0.27, right_closed=right_closed, dtype=dtype)
    exp = _ref_window_counts(csr, onsets, -0.1, 0.27, right_closed=right_closed, dtype=dtype)
    assert got.dtype == exp.dtype
    np.testing.assert_array_equal(got, exp)


@pytest.mark.parametrize("label", ["center", "right"])
@pytest.mark.parametrize("dtype", [np.int32, np.int64, np.float64, None])
def test_bin_counts_exact_parity(label: str, dtype) -> None:
    csr, onsets = _build_fixture()
    got = csr.bin_counts(onsets, (-0.1, 0.3), 25.0, label=label, dtype=dtype)
    exp = _ref_bin_counts(csr, onsets, (-0.1, 0.3), 25.0, label=label, dtype=dtype)
    assert got.dtype == exp.dtype
    np.testing.assert_array_equal(got, exp)


def test_empty_units_and_empty_onsets() -> None:
    empty_csr = SpikeTrainsCSR.from_trains([])
    onsets = np.array([0.5, 1.0])
    assert empty_csr.window_counts(onsets, 0.0, 0.5).shape == (0, 2)
    assert empty_csr.bin_counts(onsets, (0.0, 0.5), 50.0).shape == (0, 2, 10)

    csr, _ = _build_fixture()
    no_onsets = np.array([], dtype=np.float64)
    assert csr.window_counts(no_onsets, 0.0, 0.5).shape == (5, 0)
    assert csr.bin_counts(no_onsets, (0.0, 0.5), 50.0).shape == (5, 0, 10)


def test_numpy_and_numba_fast_paths_agree(monkeypatch) -> None:
    import jnwb.spiking as sp

    if not sp._ensure_csr_numba():
        pytest.skip("numba not installed")
    csr, onsets = _build_fixture()
    win_default = csr.window_counts(onsets, -0.1, 0.27, right_closed=False)
    win_closed = csr.window_counts(onsets, -0.1, 0.27, right_closed=True)
    bin_center = csr.bin_counts(onsets, (-0.1, 0.3), 25.0, label="center")
    bin_right = csr.bin_counts(onsets, (-0.1, 0.3), 25.0, label="right")

    monkeypatch.setattr(sp, "_HAS_NUMBA", False)
    np.testing.assert_array_equal(
        csr.window_counts(onsets, -0.1, 0.27, right_closed=False), win_default
    )
    np.testing.assert_array_equal(
        csr.window_counts(onsets, -0.1, 0.27, right_closed=True), win_closed
    )
    np.testing.assert_array_equal(
        csr.bin_counts(onsets, (-0.1, 0.3), 25.0, label="center"), bin_center
    )
    np.testing.assert_array_equal(
        csr.bin_counts(onsets, (-0.1, 0.3), 25.0, label="right"), bin_right
    )


def test_overflow_and_nonfinite_guards() -> None:
    csr = SpikeTrainsCSR.from_trains([np.zeros(300, dtype=np.float64)])
    onsets = np.array([0.0])
    with pytest.raises(OverflowError):
        csr.window_counts(onsets, -0.1, 0.1, dtype=np.uint8)
    with pytest.raises(OverflowError):
        csr.bin_counts(onsets, (-0.1, 0.1), 100.0, dtype=np.int8)
    with pytest.raises(ValueError, match="onsets"):
        csr.window_counts(np.array([0.0, np.nan]), -0.1, 0.1)
    with pytest.raises(ValueError, match="start_s"):
        csr.window_counts(onsets, np.inf, 0.2)
    with pytest.raises(ValueError, match="start_s"):
        csr.window_counts(onsets, 0.2, 0.2)
    with pytest.raises(ValueError, match="label"):
        csr.bin_counts(onsets, (-0.1, 0.1), 100.0, label="left")


@pytest.mark.parametrize("right_closed", [False, True])
def test_window_counts_unsorted_and_duplicate_onsets(right_closed: bool) -> None:
    csr, _ = _build_fixture()
    onsets = np.array([5.0, 1.0, 1.0, 7.5, 2.0, 0.03, 2.0], dtype=np.float64)
    got = csr.window_counts(onsets, -0.1, 0.27, right_closed=right_closed)
    exp = _ref_window_counts(csr, onsets, -0.1, 0.27, right_closed=right_closed)
    np.testing.assert_array_equal(got, exp)


@pytest.mark.parametrize("label", ["center", "right"])
def test_bin_counts_unsorted_and_duplicate_onsets(label: str) -> None:
    csr, _ = _build_fixture()
    onsets = np.array([5.0, 1.0, 1.0, 7.5, 2.0, 0.03, 2.0], dtype=np.float64)
    got = csr.bin_counts(onsets, (-0.1, 0.3), 25.0, label=label)
    exp = _ref_bin_counts(csr, onsets, (-0.1, 0.3), 25.0, label=label)
    np.testing.assert_array_equal(got, exp)


@pytest.mark.parametrize("label", ["center", "right"])
@pytest.mark.parametrize("n_bins", [1, 100])
def test_bin_counts_exact_edge_and_ulp_boundaries(label: str, n_bins: int, monkeypatch) -> None:
    import jnwb.spiking as sp

    onset = 3.0
    t0, t1 = -0.1, 0.3
    bin_ms = (t1 - t0) * 1000.0 / n_bins
    edges = bin_edges(t0, bin_ms / 1000.0, n_bins)
    probe_edges = np.unique(np.array([edges[0], edges[len(edges) // 2], edges[-1]]))
    spikes = []
    for e in probe_edges:
        spikes.extend(
            [
                onset + np.nextafter(e, -np.inf),
                onset + e,
                onset + np.nextafter(e, np.inf),
            ]
        )
    csr = SpikeTrainsCSR.from_trains([np.sort(np.asarray(spikes, dtype=np.float64))])
    onsets = np.array([onset, onset + 1.0, onset], dtype=np.float64)

    got = csr.bin_counts(onsets, (t0, t1), bin_ms, label=label)
    exp = _ref_bin_counts(csr, onsets, (t0, t1), bin_ms, label=label)
    np.testing.assert_array_equal(got, exp)

    monkeypatch.setattr(sp, "_HAS_NUMBA", False)
    got_np = csr.bin_counts(onsets, (t0, t1), bin_ms, label=label)
    np.testing.assert_array_equal(got_np, got)


@pytest.mark.parametrize("right_closed", [False, True])
def test_window_counts_exact_edge_and_ulp_boundaries(right_closed: bool, monkeypatch) -> None:
    import jnwb.spiking as sp

    onset = 3.0
    start_s, stop_s = -0.1, 0.27
    spikes = np.sort(
        np.array(
            [
                onset + np.nextafter(start_s, -np.inf),
                onset + start_s,
                onset + np.nextafter(start_s, np.inf),
                onset + np.nextafter(stop_s, -np.inf),
                onset + stop_s,
                onset + np.nextafter(stop_s, np.inf),
            ],
            dtype=np.float64,
        )
    )
    csr = SpikeTrainsCSR.from_trains([spikes])
    onsets = np.array([onset, onset - 0.5, onset], dtype=np.float64)

    got = csr.window_counts(onsets, start_s, stop_s, right_closed=right_closed)
    exp = _ref_window_counts(csr, onsets, start_s, stop_s, right_closed=right_closed)
    np.testing.assert_array_equal(got, exp)

    monkeypatch.setattr(sp, "_HAS_NUMBA", False)
    got_np = csr.window_counts(onsets, start_s, stop_s, right_closed=right_closed)
    np.testing.assert_array_equal(got_np, got)
