"""Red-first tests for session-stratified MDE, required sample size, and TOST equivalence bounds."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats

from jnwb.statistics import (
    paired_t_mde,
    required_n_paired,
    session_stratified_mde,
)


def _achieved_two_sided_power(n: int, effect_size: float, sd: float, alpha: float) -> float:
    df = n - 1
    ncp = effect_size / (sd / np.sqrt(n))
    t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
    upper = float(stats.nct.sf(t_crit, df, ncp))
    lower = float(stats.nct.cdf(-t_crit, df, ncp))
    return upper + lower


def test_paired_t_mde_inverts_two_sided_noncentral_t_power() -> None:
    for n, sd, alpha, target_power in [
        (5, 0.0045, 0.05, 0.80),
        (15, 0.0045, 0.05, 0.80),
        (12, 1.5, 0.01, 0.90),
    ]:
        mde = paired_t_mde(n, sd, alpha=alpha, power=target_power)
        assert mde > 0.0
        achieved = _achieved_two_sided_power(n, mde, sd, alpha)
        assert achieved == pytest.approx(target_power, abs=1e-4)


def test_required_n_paired_is_monotone_and_consistent_with_mde() -> None:
    n_large_eff = required_n_paired(0.8, 1.0, alpha=0.05, power=0.80)
    n_small_eff = required_n_paired(0.4, 1.0, alpha=0.05, power=0.80)
    assert n_small_eff > n_large_eff >= 2
    assert paired_t_mde(n_small_eff, 1.0, alpha=0.05, power=0.80) <= 0.4 + 1e-12
    assert paired_t_mde(n_small_eff - 1, 1.0, alpha=0.05, power=0.80) > 0.4


def test_session_stratified_mde_planted_positive_and_null() -> None:
    rng = np.random.default_rng(20261226)
    positive = 1.5 + rng.normal(0.0, 0.3, size=12)
    res_pos = session_stratified_mde(positive, alpha=0.05, power=0.80, tost_alpha=0.05)
    assert res_pos["n_sessions"] == 12
    assert res_pos["mean_diff"] > res_pos["mde"]
    assert res_pos["p_two_sided"] < 0.001
    assert res_pos["ci95"][0] > 0.0
    assert res_pos["observed_dz"] > 1.0

    null_small = rng.normal(0.0, 0.2, size=8)
    null_large = rng.normal(0.0, 0.2, size=64)
    res_small = session_stratified_mde(null_small, alpha=0.05, power=0.80, tost_alpha=0.05)
    res_large = session_stratified_mde(null_large, alpha=0.05, power=0.80, tost_alpha=0.05)
    assert res_large["mde"] < res_small["mde"]
    assert res_large["tost_bound"] < res_small["tost_bound"]
    expected_tost = abs(res_large["mean_diff"]) + float(
        stats.t.ppf(0.95, 63)
    ) * (res_large["sd_diff"] / np.sqrt(64))
    assert res_large["tost_bound"] == pytest.approx(expected_tost, rel=1e-12)


@pytest.mark.parametrize(
    ("n", "sd", "alpha", "power"),
    [
        (1, 1.0, 0.05, 0.80),
        (5, 0.0, 0.05, 0.80),
        (5, -1.0, 0.05, 0.80),
        (5, float("nan"), 0.05, 0.80),
        (5, 1.0, 0.0, 0.80),
        (5, 1.0, 0.05, 0.05),
        (5, 1.0, 0.05, 1.0),
    ],
)
def test_paired_t_mde_rejects_invalid_inputs(
    n: int, sd: float, alpha: float, power: float
) -> None:
    with pytest.raises(ValueError):
        paired_t_mde(n, sd, alpha=alpha, power=power)


def test_session_stratified_mde_rejects_invalid_arrays() -> None:
    with pytest.raises(ValueError):
        session_stratified_mde(np.array([1.0]))
    with pytest.raises(ValueError):
        session_stratified_mde(np.array([1.0, float("nan"), 2.0]))
    with pytest.raises(ValueError):
        session_stratified_mde(np.array([[1.0, 2.0], [3.0, 4.0]]))
    with pytest.raises(ValueError):
        session_stratified_mde(np.array([1.0, 1.0, 1.0]))
