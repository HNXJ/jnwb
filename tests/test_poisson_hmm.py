"""Tests for jnwb.poisson_hmm (Rabiner 1989; Escola et al. 2011 multivariate Poisson HMM)."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb


def _simulate_poisson_hmm(
    n_trials: int = 12,
    n_bins: int = 120,
    bin_s: float = 0.02,
    rates_hz: np.ndarray | None = None,
    trans: np.ndarray | None = None,
    seed: int = 17,
):
    rng = np.random.default_rng(seed)
    if rates_hz is None:
        # 3 distinct states across 8 units (ordered low -> high mean rate)
        rates_hz = np.array([
            [5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0],
            [60.0, 60.0, 60.0, 60.0, 5.0, 5.0, 5.0, 5.0],
            [10.0, 10.0, 10.0, 10.0, 90.0, 90.0, 90.0, 90.0],
        ], dtype=float)
    n_states, n_units = rates_hz.shape
    if trans is None:
        trans = np.full((n_states, n_states), 0.04 / (n_states - 1))
        np.fill_diagonal(trans, 0.96)
    init = np.full(n_states, 1.0 / n_states)

    states = np.zeros((n_trials, n_bins), dtype=int)
    counts = np.zeros((n_trials, n_units, n_bins), dtype=float)
    for m in range(n_trials):
        s = int(rng.choice(n_states, p=init))
        for t in range(n_bins):
            states[m, t] = s
            counts[m, :, t] = rng.poisson(rates_hz[s] * bin_s)
            s = int(rng.choice(n_states, p=trans[s]))
    return counts, states, rates_hz, trans


def _best_state_alignment_acc(true_states: np.ndarray, pred_states: np.ndarray, n_states: int) -> float:
    from itertools import permutations

    best = 0.0
    for perm in permutations(range(n_states)):
        mapped = np.array(perm)[pred_states]
        acc = float(np.mean(mapped == true_states))
        if acc > best:
            best = acc
    return best


def test_poisson_hmm_recovers_planted_states_rates_and_transitions():
    bin_s = 0.02
    counts, true_states, true_rates, true_trans = _simulate_poisson_hmm(
        n_trials=15, n_bins=100, bin_s=bin_s, seed=23,
    )
    res = jnwb.poisson_hmm(
        counts, bin_s=bin_s, n_states=3, max_iter=80, n_restarts=4, rng=42, signal_class="spikes",
    )
    assert isinstance(res, jnwb.PoissonHMMResult)
    assert res.rates_hz.shape == (3, 8)
    assert res.transition_matrix.shape == (3, 3)
    assert res.viterbi_states.shape == (15, 100)
    assert res.state_posteriors.shape == (15, 100, 3)
    assert np.allclose(res.transition_matrix.sum(axis=1), 1.0, atol=1e-10)
    assert np.allclose(res.state_posteriors.sum(axis=-1), 1.0, atol=1e-10)
    assert np.allclose(res.initial_probs.sum(), 1.0, atol=1e-10)
    assert res.converged
    # Exact EM monotonicity: log-likelihood history must be non-decreasing up to numerical noise
    diffs = np.diff(res.log_likelihood_history)
    assert np.all(diffs >= -1e-6)
    acc = _best_state_alignment_acc(true_states, res.viterbi_states, 3)
    assert acc > 0.94
    # Mean diagonal transition probability close to planted 0.96
    assert abs(float(np.mean(np.diag(res.transition_matrix))) - 0.96) < 0.04
    # DictAccessMixin + to_dict
    assert res["log_likelihood"] == res.log_likelihood
    assert "rates_hz" in res.to_dict()


def test_poisson_hmm_bic_and_cv_select_true_state_count():
    bin_s = 0.02
    counts, _, _, _ = _simulate_poisson_hmm(n_trials=12, n_bins=80, bin_s=bin_s, seed=9)
    bics = {}
    cv_lls = {}
    for k in (1, 2, 3, 4):
        r = jnwb.poisson_hmm(
            counts, bin_s=bin_s, n_states=k, max_iter=50, n_restarts=3, n_folds=3, rng=7, signal_class="spikes",
        )
        bics[k] = r.bic
        cv_lls[k] = r.cv_log_likelihood
        assert r.cv_log_likelihood is not None and np.isfinite(r.cv_log_likelihood)
    # 3-state planted model achieves lowest BIC and strictly beats 1-state and 2-state on held-out CV LL
    assert bics[3] < bics[1] and bics[3] < bics[2] and bics[3] < bics[4]
    assert cv_lls[3] > cv_lls[2] and cv_lls[3] > cv_lls[1]


def test_poisson_hmm_reproducibility_2d_input_and_guards():
    bin_s = 0.02
    counts, _, _, _ = _simulate_poisson_hmm(n_trials=4, n_bins=60, bin_s=bin_s, seed=5)
    r1 = jnwb.poisson_hmm(counts, bin_s=bin_s, n_states=2, n_restarts=2, rng=11, signal_class="spikes")
    r2 = jnwb.poisson_hmm(counts, bin_s=bin_s, n_states=2, n_restarts=2, rng=11, signal_class="spikes")
    assert np.allclose(r1.rates_hz, r2.rates_hz)
    assert np.array_equal(r1.viterbi_states, r2.viterbi_states)

    # Generator reproduces via seed_entropy
    g = np.random.default_rng(77)
    rg = jnwb.poisson_hmm(counts, bin_s=bin_s, n_states=2, n_restarts=2, rng=g, signal_class="spikes")
    rr = jnwb.poisson_hmm(counts, bin_s=bin_s, n_states=2, n_restarts=2, rng=rg.seed_entropy, signal_class="spikes")
    assert np.allclose(rg.rates_hz, rr.rates_hz)

    # 2-D single-trial input works cleanly
    r2d = jnwb.poisson_hmm(counts[0], bin_s=bin_s, n_states=2, n_restarts=2, rng=0, signal_class="spikes")
    assert r2d.viterbi_states.shape == (1, 60)

    # Omitted signal_class warns
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        jnwb.poisson_hmm(counts[0], bin_s=bin_s, n_states=1, n_restarts=1, rng=0)
    assert any(issubclass(w.category, FutureWarning) and "signal_class=" in str(w.message) for w in caught)

    # Guards
    with pytest.raises(ValueError, match="non-negative"):
        bad = counts.copy()
        bad[0, 0, 0] = -1.0
        jnwb.poisson_hmm(bad, bin_s=bin_s, n_states=2, signal_class="spikes")
    with pytest.raises(ValueError, match="real-valued"):
        jnwb.poisson_hmm(counts + 1j, bin_s=bin_s, n_states=2, signal_class="spikes")
    with pytest.raises(ValueError, match="numeric"):
        jnwb.poisson_hmm(counts > 0, bin_s=bin_s, n_states=2, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.poisson_hmm(counts, bin_s=0.0, n_states=2, signal_class="spikes")
    with pytest.raises(ValueError):
        jnwb.poisson_hmm(counts, bin_s=bin_s, n_states=0, signal_class="spikes")
    with pytest.raises(TypeError):
        jnwb.poisson_hmm(counts, bin_s=bin_s, n_states=2, rng=1.5, signal_class="spikes")


def test_poisson_hmm_bruteforce_fb_viterbi_unconverged_and_edge_cases():
    # Defect 6/3/5 regressions: exact brute-force verification on T=4, S=2 (16 paths)
    from itertools import product
    from scipy.special import gammaln
    from jnwb.spiking import _hmm_forward_backward_batch, _hmm_viterbi_one, _poisson_log_emissions

    counts = np.array([[[0.0, 2.0, 1.0, 3.0], [1.0, 0.0, 4.0, 2.0]]], dtype=float)  # (1, 2, 4)
    pi = np.array([0.35, 0.65])
    trans = np.array([[0.8, 0.2], [0.15, 0.85]])
    mu = np.array([[0.5, 1.2], [2.5, 3.1]])
    const_term = np.sum(gammaln(counts + 1.0), axis=1)
    log_b = _poisson_log_emissions(counts, const_term, mu)
    log_pi, log_a = np.log(pi), np.log(trans)

    ll, gamma, xi_sum = _hmm_forward_backward_batch(log_b, log_pi, log_a, need_xi=True)
    vit = _hmm_viterbi_one(log_b[0], log_pi, log_a)

    # Brute force over all 2^4 = 16 state paths
    paths = list(product(range(2), repeat=4))
    path_lls = np.empty(len(paths), dtype=float)
    for idx, p in enumerate(paths):
        val = log_pi[p[0]] + log_b[0, 0, p[0]]
        for t in range(1, 4):
            val += log_a[p[t - 1], p[t]] + log_b[0, t, p[t]]
        path_lls[idx] = val
    mx = np.max(path_lls)
    bf_ll = float(mx + np.log(np.sum(np.exp(path_lls - mx))))
    weights = np.exp(path_lls - bf_ll)
    bf_gamma = np.zeros((4, 2))
    bf_xi = np.zeros((2, 2))
    for w, p in zip(weights, paths):
        for t in range(4):
            bf_gamma[t, p[t]] += w
        for t in range(3):
            bf_xi[p[t], p[t + 1]] += w
    bf_vit = np.array(paths[int(np.argmax(path_lls))])

    assert np.isclose(ll, bf_ll, atol=1e-12)
    assert np.allclose(gamma[0], bf_gamma, atol=1e-12)
    assert np.allclose(xi_sum, bf_xi, atol=1e-12)
    assert np.array_equal(vit, bf_vit)

    # Defect 3 regression: unconverged max_iter=1 must match log_likelihood == history[-1]
    c3, _, _, _ = _simulate_poisson_hmm(n_trials=4, n_bins=30, bin_s=0.02, seed=2)
    r_unconv = jnwb.poisson_hmm(c3, bin_s=0.02, n_states=2, max_iter=1, n_restarts=3, rng=5, signal_class="spikes")
    assert not r_unconv.converged
    assert np.isclose(r_unconv.log_likelihood, r_unconv.log_likelihood_history[-1], atol=1e-10)

    # Defect 5 regression: non-integer counts emit UserWarning; all-zero and n_bins=2 stay finite
    with pytest.warns(UserWarning, match="non-integer"):
        r_flt = jnwb.poisson_hmm(c3 + 0.5, bin_s=0.02, n_states=2, max_iter=5, n_restarts=1, rng=0, signal_class="generic")
    assert r_flt.diagnostics["non_integer_counts"] is True

    r_zero = jnwb.poisson_hmm(np.zeros((2, 3, 2)), bin_s=0.01, n_states=2, max_iter=5, n_restarts=1, rng=0, signal_class="spikes")
    assert np.isfinite(r_zero.log_likelihood) and np.all(np.isfinite(r_zero.state_posteriors))
