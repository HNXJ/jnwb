"""tests/test_physmap.py -- jnwb.physmap: weighted-nearest-neighbor graph over several measures.

The reference implementation below writes the equations of Hao et al. (2021, STAR Methods)
out unit by unit; the library is held equal to it. All data are synthetic.
"""
from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

import jnwb
from jnwb import PhysMAPResult, modality_weights, physmap, prepare_modality

EPS = 1e-4


@pytest.fixture(scope="module")
def extra():
    pytest.importorskip("umap")
    pytest.importorskip("networkx")


def _ari(a, b) -> float:
    from sklearn.metrics import adjusted_rand_score

    return adjusted_rand_score(a, b)


def _planted(seed: int, n: int = 50, dim: int = 8, noise: float = 0.5):
    """Three groups; modality ``a`` separates 0 from {1, 2}, ``b`` separates {0, 1} from 2."""
    gen = np.random.default_rng(seed)
    truth = np.repeat([0, 1, 2], n)
    u, v = np.eye(dim)[0] * 4, np.eye(dim)[1] * 4
    a = np.where((truth == 0)[:, None], u, v) + noise * gen.standard_normal((3 * n, dim))
    b = np.where((truth == 2)[:, None], v, u) + noise * gen.standard_normal((3 * n, dim))
    return truth, a, b


def _random_modalities(seed: int = 0, n: int = 60, dims=(5, 4, 3)):
    gen = np.random.default_rng(seed)
    centres = gen.integers(0, 3, n)
    return {f"m{i}": gen.standard_normal((n, d)) + 1.5 * centres[:, None] * (i < 2)
            for i, d in enumerate(dims)}


# ----------------------------------------------------------------- reference implementation

def _reference(modalities, k: int):
    """Weights, per-unit kernels and per-unit candidate counts, straight from the equations."""
    xs = []
    for x in modalities.values():
        xs.append([[v / math.sqrt(sum(w * w for w in row)) for v in row] for row in x.tolist()])
    n, m_count = len(xs[0]), len(xs)
    dist = [[[math.dist(x[i], x[j]) for j in range(n)] for i in range(n)] for x in xs]
    knn = [[sorted((j for j in range(n) if j != i), key=lambda j: dist[m][i][j]) for i in range(n)]
           for m in range(m_count)]
    candidates = []
    sigma = [[0.0] * n for _ in range(m_count)]
    for m in range(m_count):
        sets = [set(knn[m][i][:k]) for i in range(n)]
        for i in range(n):
            rows = []
            for j in range(n):
                shared = len(sets[i] & sets[j])
                if j != i and shared:
                    jaccard = shared / len(sets[i] | sets[j])
                    rows.append((jaccard, -dist[m][i][j]))
            candidates.append(len(rows))
            chosen = sorted(rows)[:20]
            sigma[m][i] = sum(-d for _, d in chosen) / len(chosen)

    def theta(m, i, distance):
        d1 = dist[m][i][knn[m][i][0]]
        return math.exp(-max(distance - d1, 0.0) / (sigma[m][i] - d1))

    weights = []
    for i in range(n):
        ratios = []
        for m in range(m_count):
            own = []
            for source in range(m_count):
                dim = len(xs[m][i])
                predicted = [sum(xs[m][j][c] for j in knn[source][i][:k]) / k for c in range(dim)]
                own.append(theta(m, i, math.dist(xs[m][i], predicted)))
            ratios.append([own[m] / (own[s] + EPS) for s in range(m_count) if s != m])
        top = max(max(r) for r in ratios)
        score = [sum(math.exp(s - top) for s in r) for r in ratios]
        weights.append([s / sum(score) for s in score])

    def similarity(i, j):
        return sum(weights[i][m] * theta(m, i, dist[m][i][j]) for m in range(m_count))

    return np.array(weights), knn, similarity, candidates


@pytest.mark.parametrize("dims", [(5, 4), (5, 4, 3)])
def test_weights_equal_the_equations_written_out_unit_by_unit(dims):
    mods = _random_modalities(dims=dims)
    weights, _, _, candidates = _reference(mods, k=8)
    assert max(candidates) > 20, "no unit has more than 20 candidates: the selection is untested"
    assert np.ptp(weights[:, 0]) > 0.05, "the weights barely vary: the comparison is weak"
    np.testing.assert_allclose(modality_weights(mods, n_neighbors=8), weights, rtol=0, atol=1e-9)


def test_graph_equals_the_equations_written_out_unit_by_unit(extra):
    mods = _random_modalities(seed=1)
    k, reach, n = 5, 9, 60
    weights, knn, similarity, _ = _reference(mods, k=k)
    directed = np.zeros((n, n))
    expected_neighbors = []
    for i in range(n):
        union = sorted(set().union(*(knn[m][i][:reach] for m in range(3))))
        best = sorted(union, key=lambda j: -similarity(i, j))[:k]
        expected_neighbors.append(best)
        for j in best:
            directed[i, j] = similarity(i, j)
    expected = directed + directed.T - directed * directed.T

    out = physmap(mods, resolution=1.0, n_neighbors=k, knn_range=reach, embedding=False, rng=0)

    np.testing.assert_allclose(out.weights, weights, atol=1e-9)
    assert np.array_equal(out.neighbors, expected_neighbors)
    np.testing.assert_allclose(out.graph.toarray(), expected, atol=1e-9)


def test_knn_range_limits_the_candidates_to_each_modalitys_nearest(extra):
    """With `knn_range` equal to `n_neighbors`, the best units over all of them differ from the
    best within the union, so a graph that ignores `knn_range` is told apart."""
    mods = _random_modalities(seed=1)
    k, n = 5, 60
    _, knn, similarity, _ = _reference(mods, k=k)
    within, over_all = [], []
    for i in range(n):
        union = sorted(set().union(*(knn[m][i][:k] for m in range(3))))
        within.append(sorted(union, key=lambda j: -similarity(i, j))[:k])
        over_all.append(sorted((j for j in range(n) if j != i), key=lambda j: -similarity(i, j))[:k])
    assert within != over_all, "knn_range does not matter on these data: the test is vacuous"

    out = physmap(mods, resolution=1.0, n_neighbors=k, knn_range=k, embedding=False, rng=0)

    assert np.array_equal(out.neighbors, within)
    assert out.parameters["knn_range"] == k


# ----------------------------------------------------------------------------- the weights

def test_weights_are_non_negative_and_sum_to_one_per_unit():
    weights = modality_weights(_random_modalities(seed=2))
    assert weights.shape == (60, 3)
    assert np.all(weights >= 0)
    np.testing.assert_allclose(weights.sum(axis=1), 1.0, atol=1e-12)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_a_noise_modality_gets_the_lower_weight(seed):
    truth, informative, _ = _planted(seed)
    noise = np.random.default_rng(seed + 100).standard_normal(informative.shape)
    weights = modality_weights({"informative": informative, "noise": noise})
    assert weights[:, 1].mean() < 0.3 < 0.7 < weights[:, 0].mean()
    assert np.mean(weights[:, 0] > weights[:, 1]) > 0.9


def test_identical_modalities_share_the_weight_equally():
    x = _random_modalities(seed=3)["m0"]
    np.testing.assert_allclose(modality_weights({"a": x, "b": x.copy()}), 0.5, atol=1e-12)
    np.testing.assert_allclose(modality_weights({"a": x, "b": x, "c": x}), 1 / 3, atol=1e-12)


def test_units_that_are_all_alike_give_finite_equal_weights():
    """Every distance is 0, so the kernel width is 0 and the kernel is its limit."""
    x = np.ones((30, 4))
    np.testing.assert_allclose(modality_weights({"a": x, "b": x}), 0.5, atol=1e-12)


def test_units_that_are_all_alike_are_linked_with_weight_one(extra):
    """The limit of a zero-width kernel is 1 at distance 0, not 0."""
    x = np.ones((30, 4))
    out = physmap({"a": x, "b": x}, resolution=1.0, embedding=False, rng=0)
    assert out.graph.nnz > 0
    np.testing.assert_allclose(out.graph.data, 1.0, atol=1e-12)


@pytest.mark.parametrize("factor", [1e300, 1e-300])
def test_extreme_input_scales_change_nothing(factor):
    """Squaring 1e300 overflows and squaring 1e-300 underflows unless rows are pre-scaled."""
    mods = _random_modalities(seed=6)
    huge = {name: x * factor for name, x in mods.items()}
    np.testing.assert_allclose(modality_weights(huge), modality_weights(mods), atol=1e-9)
    np.testing.assert_allclose(prepare_modality(mods["m0"] * factor), prepare_modality(mods["m0"]),
                               atol=1e-9)


def test_a_very_large_affinity_ratio_does_not_overflow():
    """Tight groups that the other modality cannot predict: ratios near 1/eps, where exp
    overflows (above 709)."""
    _, a, _ = _planted(0, noise=0.01)
    noise = np.random.default_rng(5).standard_normal(a.shape)
    weights = modality_weights({"a": a, "noise": noise})
    assert np.all(np.isfinite(weights))
    np.testing.assert_allclose(weights.sum(axis=1), 1.0, atol=1e-12)
    np.testing.assert_allclose(weights[:, 0], 1.0, atol=1e-12)


def test_scaling_each_row_by_a_positive_number_changes_nothing():
    mods = _random_modalities(seed=4)
    gen = np.random.default_rng(9)
    scaled = {name: x * np.exp(gen.uniform(-5, 5, size=(len(x), 1))) for name, x in mods.items()}
    np.testing.assert_allclose(modality_weights(scaled), modality_weights(mods), atol=1e-9)


# ----------------------------------------------------------------------- graph and clusters

@pytest.mark.parametrize("seed", [0, 1, 2])
def test_groups_that_need_both_modalities_are_recovered(extra, seed):
    truth, a, b = _planted(seed)
    both = _ari(truth, physmap({"a": a, "b": b}, resolution=1.0, embedding=False, rng=0).labels)
    alone = [_ari(truth, physmap({"x": x, "again": x}, resolution=1.0, embedding=False,
                                 rng=0).labels) for x in (a, b)]
    assert both > 0.9
    assert max(alone) < 0.6


def test_reordering_the_units_reorders_the_outputs(extra):
    truth, a, b = _planted(1)
    order = np.random.default_rng(7).permutation(len(truth))
    one = physmap({"a": a, "b": b}, resolution=1.0, embedding=False, rng=0)
    two = physmap({"a": a[order], "b": b[order]}, resolution=1.0, embedding=False, rng=0)
    np.testing.assert_allclose(two.weights, one.weights[order], atol=1e-9)
    np.testing.assert_allclose(two.graph.toarray(), one.graph.toarray()[np.ix_(order, order)],
                               atol=1e-9)
    assert _ari(two.labels, one.labels[order]) > 0.95


def test_the_result_records_the_run_and_the_layout_does_not_enter_the_clusters(extra):
    truth, a, b = _planted(2)
    with_layout = physmap({"wave": a, "isi": b}, resolution=1.0, rng=3)
    without = physmap({"wave": a, "isi": b}, resolution=1.0, embedding=False, rng=3)
    assert isinstance(with_layout, PhysMAPResult)
    assert with_layout.embedding.shape == (150, 2)
    assert np.all(np.isfinite(with_layout.embedding))
    assert without.embedding is None
    assert np.array_equal(with_layout.labels, without.labels)
    assert with_layout.parameters == without.parameters
    assert with_layout.parameters["modalities"] == ("wave", "isi")
    assert with_layout.parameters["knn_range"] == 149  # 200, capped at n_units - 1
    assert with_layout.n_clusters == with_layout.labels.max() + 1
    assert np.all(np.diff(np.bincount(with_layout.labels)) <= 0)
    assert (abs(with_layout.graph - with_layout.graph.T)).max() == 0
    assert with_layout.neighbors.shape == (150, 20)
    with pytest.raises(dataclasses.FrozenInstanceError):
        with_layout.labels = None
    again = physmap({"wave": a, "isi": b}, resolution=1.0, rng=3)
    np.testing.assert_allclose(again.embedding, with_layout.embedding)
    assert jnwb.physmap is physmap


# -------------------------------------------------------------------------- prepare_modality

def test_prepare_modality_z_scores_and_keeps_distances_with_every_component():
    gen = np.random.default_rng(0)
    x = gen.standard_normal((25, 6)) * np.array([1, 10, 100, 1, 1, 1]) + 3
    out = prepare_modality(x)
    z = (x - x.mean(axis=0)) / x.std(axis=0, ddof=1)
    assert out.shape == (25, 6)
    np.testing.assert_allclose(np.linalg.norm(out[:, None] - out[None], axis=2),
                               np.linalg.norm(z[:, None] - z[None], axis=2), atol=1e-9)
    covariance = np.cov(out, rowvar=False)
    np.testing.assert_allclose(covariance - np.diag(np.diag(covariance)), 0, atol=1e-9)
    assert np.all(np.diff(np.diag(covariance)) <= 1e-9)
    np.testing.assert_allclose(prepare_modality(x, n_components=2), out[:, :2])


def test_prepare_modality_components_on_a_hand_computed_case():
    """Two features, correlated: the components are (z1 + z2)/sqrt(2) and (z1 - z2)/sqrt(2)."""
    x = np.array([[1.0, 2.0], [2.0, 1.0], [3.0, 4.0], [4.0, 3.0]])
    z = (x - x.mean(axis=0)) / x.std(axis=0, ddof=1)
    out = prepare_modality(x)
    np.testing.assert_allclose(out[:, 0], (z[:, 0] + z[:, 1]) / np.sqrt(2), atol=1e-12)
    np.testing.assert_allclose(np.abs(out[:, 1]), np.abs(z[:, 0] - z[:, 1]) / np.sqrt(2),
                               atol=1e-12)
    unscaled = prepare_modality(x * [10.0, 1.0], scale=False)
    assert abs(np.corrcoef(unscaled[:, 0], x[:, 0])[0, 1]) > 0.99


def test_prepare_modality_ignores_a_constant_feature_and_follows_the_unit_order():
    gen = np.random.default_rng(1)
    x = gen.standard_normal((12, 3))
    with_constant = np.column_stack([x, np.full(12, 0.1)])
    out = prepare_modality(x)
    np.testing.assert_allclose(prepare_modality(with_constant)[:, :3], out, atol=1e-12)
    np.testing.assert_allclose(prepare_modality(with_constant)[:, 3], 0, atol=1e-12)
    order = gen.permutation(12)
    np.testing.assert_allclose(prepare_modality(x[order]), out[order], atol=1e-12)


@pytest.mark.parametrize("x, kwargs, message", [
    (np.array([[1.0, np.nan], [2.0, 1.0], [0.0, 3.0]]), {}, "NaN"),
    (np.ones((5, 3)), {}, "no feature"),
    (np.ones(5), {}, "n_units, n_features"),
    (np.ones((1, 3)), {}, "n_units, n_features"),
    (np.eye(4), {"n_components": 4}, "exceeds 3"),
    (np.eye(4), {"n_components": 0}, "n_components"),
])
def test_prepare_modality_refuses(x, kwargs, message):
    with pytest.raises(ValueError, match=message):
        prepare_modality(x, **kwargs)


# -------------------------------------------------------------------------------- refusals

def _good():
    return np.random.default_rng(0).standard_normal((30, 4))


def _with(row, value):
    x = _good()
    x[row] = value
    return x


@pytest.mark.parametrize("modalities, message", [
    ({"a": _good()}, "two or more"),
    ([_good(), _good()], "two or more"),
    ({"a": _good(), "b": _with(2, np.nan)}, "NaN"),
    ({"a": _good(), "b": _with(2, np.inf)}, "infinite"),
    ({"a": _good(), "b": _with(2, 0.0)}, "row of zeros"),
    ({"a": _good(), "b": _good()[:-1]}, "same units"),
    ({"a": _good(), "b": _good()[:, :1]}, "two or more features"),
    ({"a": _good()[:20], "b": _good()[:20]}, "not more than n_neighbors"),
])
def test_bad_modalities_are_refused(modalities, message):
    with pytest.raises(ValueError, match=message):
        modality_weights(modalities)
    with pytest.raises(ValueError, match=message):
        physmap(modalities, resolution=1.0)


def _masked():
    mask = np.zeros((30, 4), dtype=bool)
    mask[2, 1] = True
    return np.ma.masked_array(_good(), mask=mask)


@pytest.mark.parametrize("bad, message", [
    (_masked(), "masked"),
    (list(_masked()), "masked"),
    (_good() + 1j * _good(), "complex"),
    (_good().astype(complex), "complex"),
])
def test_masked_and_complex_input_is_refused(bad, message):
    """Converting to float would read the masked value and drop the imaginary part."""
    with pytest.raises(ValueError, match=f"x .*{message}"):
        prepare_modality(bad)
    for call in (modality_weights, lambda m: physmap(m, resolution=1.0)):
        with pytest.raises(ValueError, match=f"'b'.*{message}"):
            call({"a": _good(), "b": bad})


def test_a_masked_array_with_nothing_masked_is_accepted():
    raw = _good()
    x = np.ma.masked_array(raw, mask=False)
    x2 = np.ma.masked_array(raw ** 2, mask=False)
    np.testing.assert_array_equal(prepare_modality(x), prepare_modality(raw))
    np.testing.assert_array_equal(modality_weights({"a": x, "b": x2}),
                                  modality_weights({"a": raw, "b": raw ** 2}))


def test_a_unit_without_a_shared_neighbor_is_refused():
    """Two mutual pairs and one neighbor each: no set overlaps, so there is no bandwidth."""
    angle = np.array([0.0, 0.01, 1.5, 1.51])
    x = np.column_stack([np.cos(angle), np.sin(angle)])
    with pytest.raises(ValueError, match="shares a neighbor"):
        modality_weights({"a": x, "b": x}, n_neighbors=1)


@pytest.mark.parametrize("kwargs, message", [
    ({"n_neighbors": 0}, "n_neighbors"),
    ({"n_neighbors": True}, "n_neighbors"),
    ({"n_neighbors": 2.5}, "n_neighbors"),
    ({"eps": 0.0}, "eps"),
    ({"eps": np.nan}, "eps"),
])
def test_bad_weight_parameters_are_refused(kwargs, message):
    with pytest.raises(ValueError, match=message):
        modality_weights({"a": _good(), "b": _good()}, **kwargs)


@pytest.mark.parametrize("kwargs, message", [
    ({"resolution": 0.0}, "resolution"),
    ({"resolution": 1.0, "knn_range": 19}, "knn_range"),
])
def test_bad_graph_parameters_are_refused(kwargs, message):
    with pytest.raises(ValueError, match=message):
        physmap({"a": _good(), "b": _good()}, **kwargs)
