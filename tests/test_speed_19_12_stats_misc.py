"""Parity and edge-case tests for 19-12 Lane C optimizations."""
from __future__ import annotations

import importlib.util
import numpy as np
import pandas as pd
import pytest

from jnwb._bins import bin_edges, right_open_counts
from jnwb.decoding import build_inner_validation_partitions
from jnwb.jrsa._inference import _permutation_test
from jnwb.jrsa._metrics import _hsic, _pearson, _spearman
from jnwb.permutation import build_permutation_plan, permute_labels
from jnwb.rsa import rdm_similarity
from jnwb.spiking import _unit_counts
from jnwb.statistics._cluster import cluster_permutation_test
from jnwb.statistics._firing import fire_indicator, fires_in_window
from jnwb.trajectory import build_time_resolved_matrix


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


def test_trajectory_center_matches_right_open_counts_with_boundaries():
    class _Sess:
        def __init__(self, trains):
            self._trains = trains
            self._units = pd.DataFrame({"area": ["V1"] * len(trains)}, index=list(range(len(trains))))

        def get_units(self, quality=None, area=None):
            return self._units

        def get_spike_times(self, uid):
            return self._trains[uid]

    onsets = np.array([1.0, 2.0, 3.0])
    # Include spikes exactly on start, bin boundary, and end (right-open -> excluded)
    trains = {
        0: np.array([0.9, 1.0, 1.02, 1.1, 2.05, 2.9, 3.1]),
        1: np.array([]),
    }
    sess = _Sess(trains)
    epochs_df = pd.DataFrame({"start_time": onsets})
    X, uids, centers = build_time_resolved_matrix(
        sess, "V1", epochs_df, (-100.0, 100.0), bin_size_ms=20.0, label="center"
    )
    assert uids == [0, 1]
    assert centers.shape == (10,)
    expected_u0 = right_open_counts(
        (trains[0] - o for o in onsets), -0.1, 0.1, 0.02, 10
    )
    np.testing.assert_array_equal(X[:, 0, :], expected_u0)
    np.testing.assert_array_equal(X[:, 1, :], 0.0)


def test_permutation_plan_matches_permute_labels():
    rng = np.random.default_rng(123)
    labels = rng.integers(0, 3, size=60)
    groups = np.repeat(np.arange(5), 12)
    plan = build_permutation_plan(labels, groups, n_permutations=10, rng=17)
    import hashlib
    for i, row in plan["draw_manifest"].iterrows():
        p = permute_labels(
            labels, groups=groups, scheme="within_group", rng=np.random.default_rng(int(row["seed"]))
        )
        digest = hashlib.sha256(np.ascontiguousarray(p).tobytes()).hexdigest()
        assert digest == row["label_digest"]


def test_cluster_permutation_constant_voxels_and_n_jobs():
    rng = np.random.default_rng(99)
    X = rng.normal(0.0, 1.0, size=(12, 8))
    Y = rng.normal(0.0, 1.0, size=(12, 8))
    # Voxel 0: all-zero difference (paired) / constant 0 (unpaired)
    X[:, 0] = 0.0
    Y[:, 0] = 0.0
    # Voxel 1: constant non-zero difference
    X[:, 1] = 2.0
    Y[:, 1] = 1.0
    # Voxel 2: alternating signs in paired diff (can become constant under sign-flip)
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


def test_jrsa_metrics_validation_and_hsic_cache():
    rng = np.random.default_rng(7)
    a = rng.normal(size=30)
    b = 0.5 * a + rng.normal(scale=0.3, size=30)
    r_p, _, _, p_p, df_p = _pearson(a, b)
    r_s, _, _, p_s, df_s = _spearman(a, b)
    assert np.isfinite(r_p) and np.isfinite(p_p) and df_p == 28.0
    assert np.isfinite(r_s) and np.isfinite(p_s) and df_s == 28.0

    X = rng.normal(size=(20, 4))
    Y = rng.normal(size=(20, 4))
    with pytest.raises(ValueError, match="sigma"):
        _hsic(X, Y, sigma=0.0)
    with pytest.raises(ValueError, match="sigma"):
        _hsic(X, Y, sigma=-1.0)
    with pytest.raises(ValueError, match="sigma"):
        _hsic(X, Y, sigma=np.nan)
    with pytest.raises(ValueError, match="at least 2"):
        _hsic(X[:1], Y[:1], sigma=1.0)

    v1 = _hsic(X, Y, sigma=1.0)[0]
    v2 = _hsic(X, Y, sigma=2.0)[0]
    v1_again = _hsic(X, Y, sigma=1.0)[0]
    assert v1 == v1_again and v1 != v2

    null = _permutation_test(X, Y, _hsic, n_perm=10, rng=np.random.default_rng(1), axis=0, sigma=1.0)
    assert null.shape == (10,) and np.all(np.isfinite(null))


@pytest.mark.skipif(
    importlib.util.find_spec("umap") is None or importlib.util.find_spec("networkx") is None,
    reason="needs wavemap extra",
)
def test_wavemap_graph_matches_umap_fit():
    import umap
    from jnwb.wavemap import wavemap

    rng = np.random.default_rng(42)
    x = rng.normal(size=(60, 12))
    res = wavemap(x, resolution=1.5, n_neighbors=8, embedding=False, rng=5)
    fit_graph = umap.UMAP(
        n_neighbors=8, min_dist=0.1, metric="euclidean", random_state=res.parameters["umap_seed"]
    ).fit(x).graph_
    diff = res.graph - fit_graph
    assert diff.nnz == 0 or np.max(np.abs(diff.data)) <= 1e-5


@pytest.mark.skipif(
    importlib.util.find_spec("umap") is None or importlib.util.find_spec("networkx") is None,
    reason="needs wavemap extra",
)
def test_wavemap_graph_falls_back_without_numba_aware_pairwise_distances(monkeypatch):
    import umap
    import umap.distances as dist
    from jnwb.wavemap import wavemap

    rng = np.random.default_rng(42)
    x = rng.normal(size=(60, 12))
    res_orig = wavemap(x, resolution=1.5, n_neighbors=8, embedding=False, rng=5)
    fit_graph = umap.UMAP(
        n_neighbors=8, min_dist=0.1, metric="euclidean", random_state=res_orig.parameters["umap_seed"]
    ).fit(x).graph_

    monkeypatch.delattr(dist, "numba_aware_pairwise_distances", raising=False)
    res = wavemap(x, resolution=1.5, n_neighbors=8, embedding=False, rng=5)
    diff = res.graph - fit_graph
    assert diff.nnz == 0 or np.max(np.abs(diff.data)) <= 1e-5

    res_cos = wavemap(x, resolution=1.5, n_neighbors=8, metric="cosine", embedding=False, rng=5)
    assert res_cos.graph.shape == (60, 60)


def test_decoding_spiking_and_rsa_edge_cases():
    outer_df = pd.DataFrame(
        [
            {"session": "s1", "analysis": "a", "slot_key": "k", "trial_id": 1, "outer_fold": 0, "outer_group": "g0"},
            {"session": "s1", "analysis": "a", "slot_key": "k", "trial_id": 2, "outer_fold": 1, "outer_group": "g1"},
            {"session": "s1", "analysis": "a", "slot_key": "k", "trial_id": 3, "outer_fold": 2, "outer_group": "g2"},
        ]
    )
    inner = build_inner_validation_partitions(outer_df)
    assert set(inner["inner_role"]) == {"inner_train", "inner_validation"}
    empty_inner = build_inner_validation_partitions(outer_df.iloc[0:0])
    assert empty_inner.empty

    trains = [np.array([0.05, 0.15]), np.array([0.25])]
    uc = _unit_counts(trains, (0.0, 0.4), 100.0)
    assert uc.shape == (2, 4)
    np.testing.assert_array_equal(uc, np.array([[1.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]]))

    # Condensed RDM length 1 (from 2x2 RDM) -> (nan, nan) under pearson
    r, p = rdm_similarity(np.array([0.5]), np.array([0.8]), metric="pearson")
    assert np.isnan(r) and np.isnan(p)
