"""Tests for multiscale_entropy (MSE and RCMSE with FT surrogates)."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb import MultiscaleEntropyResult, multiscale_entropy


def _brute_force_counts(y: np.ndarray, m: int, tol: float) -> tuple[int, int, int]:
    """Independent O(N^2) Chebyshev <= tol match counter on shared N_t = L - m."""
    n_t = int(y.shape[0]) - m
    b_cnt = 0
    a_cnt = 0
    for i in range(n_t):
        for j in range(i + 1, n_t):
            d_m = float(np.max(np.abs(y[i : i + m] - y[j : j + m])))
            if d_m <= tol:
                b_cnt += 1
                if abs(float(y[i + m] - y[j + m])) <= tol:
                    a_cnt += 1
    return a_cnt, b_cnt, n_t


def _brute_force_mse(
    data: np.ndarray,
    scales: list[int],
    m: int,
    r: float,
    r_mode: str,
    composite: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    arr = data[None, :] if data.ndim == 1 else data
    out_e = np.full(len(scales), np.nan)
    out_b = np.zeros(len(scales), dtype=np.int64)
    out_a = np.zeros(len(scales), dtype=np.int64)
    out_nt = np.zeros(len(scales), dtype=np.int64)
    for si, tau in enumerate(scales):
        tot_a = tot_b = tot_nt = 0
        for row in arr:
            if np.all(row == row[0]):
                continue
            z = (row - np.mean(row)) / np.std(row, ddof=0)
            offsets = range(tau) if composite else (0,)
            for k in offsets:
                length_k = (z.shape[0] - k) // tau
                if length_k < m + 2:
                    continue
                cg = z[k : k + length_k * tau].reshape(length_k, tau).mean(axis=1)
                if r_mode == "fixed":
                    tol = r * 1.0
                    a, b, nt = _brute_force_counts(cg, m, tol)
                else:
                    sig_t = float(np.std(cg, ddof=0))
                    if sig_t <= 1e-12:
                        nt = length_k - m
                        a = b = (nt * (nt - 1)) // 2
                    else:
                        a, b, nt = _brute_force_counts(cg, m, r * sig_t)
                tot_a += a
                tot_b += b
                tot_nt += nt
        out_a[si] = tot_a
        out_b[si] = tot_b
        out_nt[si] = tot_nt
        if tot_a > 0 and tot_b > 0:
            out_e[si] = -math.log(tot_a / tot_b)
    return out_e, out_b, out_a, out_nt


def _pink_noise(rng: np.random.Generator, n: int) -> np.ndarray:
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n)
    scale = np.ones_like(freqs)
    scale[1:] = 1.0 / np.sqrt(freqs[1:])
    scale[0] = 0.0
    return np.fft.irfft(spec * scale, n=n)


@pytest.mark.parametrize("composite", [False, True])
@pytest.mark.parametrize("r_mode", ["fixed", "per_scale"])
def test_exact_parity_with_bruteforce_1d_and_2d(composite: bool, r_mode: str) -> None:
    rng = np.random.default_rng(101)
    x1 = rng.standard_normal(85)
    x2 = rng.standard_normal((3, 60))
    scales = [1, 2, 3, 5]

    r1 = multiscale_entropy(
        x1, scales=scales, m=2, r=0.35, r_mode=r_mode, composite=composite,
        n_surrogates=0, signal_class="generic",
    )
    e1, b1, a1, nt1 = _brute_force_mse(x1, scales, 2, 0.35, r_mode, composite)
    assert isinstance(r1, MultiscaleEntropyResult)
    assert r1.params["signal_class"] == "generic"
    assert r1.params["surrogate_seed_entropy"] == r1.seed_entropy
    np.testing.assert_array_equal(r1.match_counts_m, b1)
    np.testing.assert_array_equal(r1.match_counts_m1, a1)
    np.testing.assert_array_equal(r1.n_valid_templates, nt1)
    np.testing.assert_allclose(r1.entropy, e1, atol=1e-12, rtol=0.0, equal_nan=True)
    assert np.all(r1.match_counts_m1 <= r1.match_counts_m)

    r2 = multiscale_entropy(
        x2, scales=scales, m=2, r=0.4, r_mode=r_mode, composite=composite,
        n_surrogates=0, signal_class="lfp",
    )
    e2, b2, a2, nt2 = _brute_force_mse(x2, scales, 2, 0.4, r_mode, composite)
    assert r2.params["signal_class"] == "lfp"
    np.testing.assert_array_equal(r2.match_counts_m, b2)
    np.testing.assert_array_equal(r2.match_counts_m1, a2)
    np.testing.assert_array_equal(r2.n_valid_templates, nt2)
    np.testing.assert_allclose(r2.entropy, e2, atol=1e-12, rtol=0.0, equal_nan=True)


def test_white_vs_pink_costa2002_and_per_scale_mode() -> None:
    rng = np.random.default_rng(7)
    n = 2400
    white = rng.standard_normal(n)
    pink = _pink_noise(rng, n)

    rw_fixed = multiscale_entropy(
        white, scales=10, m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="generic",
    )
    rp_fixed = multiscale_entropy(
        pink, scales=10, m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="generic",
    )
    assert rw_fixed.mse_slope < -0.05
    assert rw_fixed.entropy[-1] < rw_fixed.entropy[0]
    assert rp_fixed.entropy[-1] > rw_fixed.entropy[-1]

    rw_ps = multiscale_entropy(
        white, scales=10, m=2, r=0.2, r_mode="per_scale", composite=True,
        n_surrogates=0, signal_class="generic",
    )
    assert abs(rw_ps.mse_slope) < 0.03
    assert np.all(np.isfinite(rw_ps.entropy))


def test_pure_sinusoid_exact_integer_period_guard() -> None:
    period = 8
    t = np.arange(400, dtype=np.float64)
    sig = np.sin(2.0 * math.pi * t / period)

    for mode in ("fixed", "per_scale"):
        res = multiscale_entropy(
            sig, scales=[period], m=2, r=0.2, r_mode=mode, composite=True,
            n_surrogates=0, signal_class="lfp",
        )
        assert res.entropy[0] == 0.0
        assert math.copysign(1.0, float(res.entropy[0])) == 1.0
        assert res.match_counts_m[0] == res.match_counts_m1[0] > 0


def test_rcmse_reduces_variance_and_undefined_scales() -> None:
    rng = np.random.default_rng(2025)
    trials = rng.standard_normal((12, 80))
    std_e = []
    rc_e = []
    std_undef = 0
    rc_undef = 0
    for i in range(trials.shape[0]):
        rs = multiscale_entropy(
            trials[i], scales=[6, 8, 10], m=2, r=0.15, r_mode="fixed",
            composite=False, n_surrogates=0, signal_class="generic",
        )
        rc = multiscale_entropy(
            trials[i], scales=[6, 8, 10], m=2, r=0.15, r_mode="fixed",
            composite=True, n_surrogates=0, signal_class="generic",
        )
        std_undef += int(np.sum(~np.isfinite(rs.entropy)))
        rc_undef += int(np.sum(~np.isfinite(rc.entropy)))
        if np.isfinite(rs.entropy[0]):
            std_e.append(float(rs.entropy[0]))
        if np.isfinite(rc.entropy[0]):
            rc_e.append(float(rc.entropy[0]))
    assert rc_undef <= std_undef
    assert len(rc_e) >= len(std_e)
    assert np.var(rc_e, ddof=1) < np.var(std_e, ddof=1)


def test_ft_surrogates_null_and_nonlinear_rejection() -> None:
    rng = np.random.default_rng(31)
    n = 600
    # Stationary AR(1) linear Gaussian process.
    ar1 = np.zeros(n, dtype=np.float64)
    eps = rng.standard_normal(n)
    for t in range(1, n):
        ar1[t] = 0.6 * ar1[t - 1] + eps[t]

    r_null = multiscale_entropy(
        ar1, scales=[1, 2, 3, 4], m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=49, rng=11, signal_class="lfp",
    )
    assert r_null.p_values is not None and r_null.q_values is not None
    assert r_null.p_complexity is not None
    assert r_null.p_complexity > 0.05
    assert np.all(r_null.p_values > 0.0) and np.all(r_null.p_values <= 1.0)
    assert np.all(r_null.q_values >= r_null.p_values - 1e-12)
    np.testing.assert_allclose(
        r_null.q_values, jnwb.fdr_correct(r_null.p_values, method="bh"), atol=1e-12
    )

    # Nonlinear deterministic logistic map (chaotic, strongly non-Gaussian phase structure).
    x = np.empty(n, dtype=np.float64)
    x[0] = 0.31
    for t in range(1, n):
        x[t] = 3.9 * x[t - 1] * (1.0 - x[t - 1])
    x = x - np.mean(x)

    r_nl = multiscale_entropy(
        x, scales=[1, 2, 3, 4], m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=49, rng=12, signal_class="generic",
    )
    assert r_nl.z_scores is not None and r_nl.p_complexity is not None
    assert r_nl.z_scores[0] < -2.0
    assert r_nl.p_complexity < 0.05

    # Odd-length surrogate test.
    r_odd = multiscale_entropy(
        ar1[:-1], scales=[1, 2, 3], m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=9, rng=13, signal_class="lfp",
    )
    assert r_odd.p_values is not None and np.all(np.isfinite(r_odd.p_values))


def test_scale_shift_invariance_degenerate_rng_and_json() -> None:
    rng = np.random.default_rng(55)
    x = rng.standard_normal(120)
    base = multiscale_entropy(
        x, scales=5, m=2, r=0.25, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="lfp",
    )
    for factor in (1e-200, 1e200):
        rs = multiscale_entropy(
            x * factor, scales=5, m=2, r=0.25, r_mode="fixed", composite=True,
            n_surrogates=0, signal_class="lfp",
        )
        np.testing.assert_allclose(rs.entropy, base.entropy, atol=1e-12, rtol=0.0)

    r_shift = multiscale_entropy(
        x + 1e6, scales=5, m=2, r=0.25, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="lfp",
    )
    np.testing.assert_allclose(r_shift.entropy, base.entropy, atol=1e-9, rtol=0.0)

    # Full float64 dynamic range: symmetric & asymmetric [-1.5e308, +1.0e308].
    x_huge = np.where(x >= 0, 1.5e308, -1.5e308)
    r_huge = multiscale_entropy(
        x_huge, scales=3, m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="generic",
    )
    assert np.all(np.isfinite(r_huge.entropy))
    x_asym = np.where(x >= 0, 1.0e308, -1.5e308)
    r_asym = multiscale_entropy(
        x_asym, scales=3, m=2, r=0.2, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="generic",
    )
    assert np.all(np.isfinite(r_asym.entropy))

    # Near-ULP spacing must be preserved by subtract-before-divide (Sterbenz).
    from jnwb.spectral._mse import _normalize_active_trials

    eps = np.finfo(np.float64).eps
    row_ulp = np.array([[1.0, 1.0 + eps, 1.0 + 3.0 * eps]])
    z_ulp, _, _ = _normalize_active_trials(row_ulp)
    ratio = (z_ulp[0, 2] - z_ulp[0, 1]) / (z_ulp[0, 1] - z_ulp[0, 0])
    np.testing.assert_allclose(ratio, 2.0, atol=1e-12)

    # All-constant 1-D & 2-D degenerate inputs.
    r_flat = multiscale_entropy(
        np.full(50, 0.3), scales=4, m=2, r=0.2, n_surrogates=5, rng=1, signal_class="lfp"
    )
    assert r_flat.is_degenerate is True
    assert r_flat.n_active_trials == 0
    assert r_flat.diagnostics["n_undefined_scales"] == 4
    assert np.all(np.isnan(r_flat.entropy))
    assert math.isnan(r_flat.complexity_index)
    assert math.isnan(r_flat.mse_slope)
    assert r_flat.p_values is not None and np.all(np.isnan(r_flat.p_values))

    # Mixed flat + active trial excludes flat trial cleanly.
    mixed = np.vstack([np.full(120, 0.3), x])
    r_mix = multiscale_entropy(
        mixed, scales=5, m=2, r=0.25, r_mode="fixed", composite=True,
        n_surrogates=0, signal_class="lfp",
    )
    assert r_mix.n_trials == 2 and r_mix.n_active_trials == 1
    assert r_mix.diagnostics["flat_trial_indices"] == [0]
    np.testing.assert_allclose(r_mix.entropy, base.entropy, atol=1e-12)

    # Scale too large & zero-match tolerance.
    r_skip = multiscale_entropy(
        x[:10], scales=[1, 5], m=2, r=0.8, n_surrogates=0, signal_class="lfp"
    )
    assert np.isfinite(r_skip.entropy[0]) and math.isnan(r_skip.entropy[1])
    assert r_skip.diagnostics["n_skipped_scales"] == 1
    assert math.isnan(r_skip.complexity_index) and math.isnan(r_skip.mse_slope)

    r_zero = multiscale_entropy(
        x, scales=3, m=2, r=1e-12, n_surrogates=0, signal_class="lfp"
    )
    assert r_zero.is_degenerate is True
    assert np.all(np.isnan(r_zero.entropy))

    # n_surrogates=1 yields NaN surrogate_std/z_scores and finite p_values.
    r_s1 = multiscale_entropy(
        x, scales=3, m=2, r=0.25, n_surrogates=1, rng=3, signal_class="lfp"
    )
    assert r_s1.surrogate_std is not None and np.all(np.isnan(r_s1.surrogate_std))
    assert r_s1.z_scores is not None and np.all(np.isnan(r_s1.z_scores))
    assert r_s1.p_values is not None and np.all(np.isfinite(r_s1.p_values))

    # RNG replay (None + Generator) & DictAccessMixin / JSON round-trip.
    rn = multiscale_entropy(
        x, scales=3, m=2, r=0.25, n_surrogates=9, rng=None, signal_class="lfp"
    )
    rr = multiscale_entropy(
        x, scales=3, m=2, r=0.25, n_surrogates=9, rng=rn.seed_entropy, signal_class="lfp"
    )
    np.testing.assert_allclose(rn.p_values, rr.p_values, atol=0.0)
    rg1 = multiscale_entropy(
        x, scales=3, m=2, r=0.25, n_surrogates=9, rng=np.random.default_rng(99), signal_class="lfp"
    )
    rg2 = multiscale_entropy(
        x, scales=3, m=2, r=0.25, n_surrogates=9, rng=rg1.seed_entropy, signal_class="lfp"
    )
    np.testing.assert_allclose(rg1.p_values, rg2.p_values, atol=0.0)
    assert rn["n_active_trials"] == 1
    assert json.loads(json.dumps(rn.to_dict()))["seed_entropy"] == rn.seed_entropy
    assert hasattr(jnwb, "multiscale_entropy") and hasattr(jnwb, "MultiscaleEntropyResult")

    # m=1, minimal n_samples == m + 2, unsorted scales, and omitted signal_class.
    r_m1 = multiscale_entropy(
        x[:3], scales=[1], m=1, r=0.9, n_surrogates=0, signal_class="generic"
    )
    assert r_m1.n_samples == 3 and r_m1.m == 1
    r_uns = multiscale_entropy(
        x, scales=[5, 1, 3], m=1, r=0.25, n_surrogates=0, signal_class="lfp"
    )
    np.testing.assert_array_equal(r_uns.scales, [1, 3, 5])
    with pytest.warns(FutureWarning, match="signal_class"):
        r_omit = multiscale_entropy(x, scales=2, n_surrogates=0)
    assert r_omit.params["signal_class"] is None


def test_surrogate_complexity_excludes_mismatched_scale_masks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jnwb.spectral import _mse as mse_mod

    orig = mse_mod._eval_mse_trials
    calls = {"n": 0}

    def _patched(*args, **kwargs):
        ent, cm, cm1, nt, sk = orig(*args, **kwargs)
        calls["n"] += 1
        # Call 1 is observed; call 2 is surrogate 0 -> drop scale 3 on surrogate 0 only.
        if calls["n"] == 2:
            ent = ent.copy()
            ent[-1] = np.nan
        return ent, cm, cm1, nt, sk

    rng = np.random.default_rng(7)
    x = rng.standard_normal(120)
    monkeypatch.setattr(mse_mod, "_eval_mse_trials", _patched)
    res = multiscale_entropy(
        x, scales=[1, 2, 3], m=2, r=0.3, n_surrogates=4, rng=5, signal_class="lfp"
    )
    # First surrogate drops scale 3 (obs is finite on 1, 2, 3) -> excluded from complexity null.
    assert res.diagnostics["n_valid_surrogate_complexities"] == 3


def test_validation_errors() -> None:
    x = np.random.default_rng(0).standard_normal(40)
    with pytest.raises(TypeError):
        multiscale_entropy(x)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        multiscale_entropy(x, n_surrogates=0, rng=1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        multiscale_entropy(["a", "b", "c", "d"], n_surrogates=0)
    with pytest.raises(TypeError):
        multiscale_entropy(x, scales=[1.5, 2.0], n_surrogates=0)  # type: ignore[list-item]
    with pytest.raises(TypeError):
        multiscale_entropy(x, scales="123", n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="boolean"):
        multiscale_entropy(np.ones(20, dtype=bool), n_surrogates=0)
    with pytest.raises(ValueError, match="complex"):
        multiscale_entropy(x + 1j, n_surrogates=0)
    with pytest.raises(ValueError, match="masked"):
        multiscale_entropy(np.ma.masked_array(x), n_surrogates=0)
    with pytest.raises(ValueError, match="DataFrame"):
        multiscale_entropy(pd.DataFrame(x[:, None]), n_surrogates=0)
    with pytest.raises(ValueError, match="non-finite"):
        xb = x.copy()
        xb[3] = np.nan
        multiscale_entropy(xb, n_surrogates=0)
    with pytest.raises(ValueError, match="1-D or 2-D"):
        multiscale_entropy(np.zeros((2, 2, 10)), n_surrogates=0)
    with pytest.raises(ValueError, match="m \\+ 2"):
        multiscale_entropy(x[:3], m=2, n_surrogates=0)
    with pytest.raises(ValueError, match="m must be"):
        multiscale_entropy(x, m=0, n_surrogates=0)
    with pytest.raises(ValueError, match="r must be"):
        multiscale_entropy(x, r=0.0, n_surrogates=0)
    with pytest.raises(ValueError, match="r_mode"):
        multiscale_entropy(x, r_mode="bad", n_surrogates=0)
    with pytest.raises(ValueError, match="composite"):
        multiscale_entropy(x, composite=1, n_surrogates=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="n_surrogates"):
        multiscale_entropy(x, n_surrogates=-1)
    with pytest.raises(ValueError, match="duplicate"):
        multiscale_entropy(x, scales=[1, 2, 2], n_surrogates=0)
    with pytest.raises(ValueError, match=">= 1"):
        multiscale_entropy(x, scales=[0, 2], n_surrogates=0)
    with pytest.raises(ValueError, match="non-empty"):
        multiscale_entropy(x, scales=[], n_surrogates=0)
    with pytest.raises(ValueError, match="not bool"):
        multiscale_entropy(x, scales=True, n_surrogates=0)
    with pytest.raises(ValueError, match="<="):
        multiscale_entropy(x, scales=[1, 10**20], n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="r must be"):
        multiscale_entropy(x, r=np.nan, n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="r must be"):
        multiscale_entropy(x, r=np.inf, n_surrogates=0, signal_class="lfp")
    with pytest.raises(ValueError, match="m must be"):
        multiscale_entropy(x, m=True, n_surrogates=0, signal_class="lfp")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="n_surrogates"):
        multiscale_entropy(x, n_surrogates=True, signal_class="lfp")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="composite"):
        multiscale_entropy(x, composite=np.bool_(True), n_surrogates=0, signal_class="lfp")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="signal_class"):
        multiscale_entropy(x, n_surrogates=0, signal_class="invalid")
