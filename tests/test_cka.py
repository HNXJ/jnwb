"""Tests for centered_kernel_alignment (jnwb._cka, jnwb.rsa)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

import jnwb


def _orth_matrix(rng: np.random.Generator, p: int) -> np.ndarray:
    q, _ = np.linalg.qr(rng.standard_normal((p, p)))
    return q


def test_cka_orthogonal_and_scale_invariance():
    rng = np.random.default_rng(11)
    x = rng.standard_normal((24, 10))
    q_x = _orth_matrix(rng, 10)
    q_y = _orth_matrix(rng, 10)
    y = 7.3 * (x @ q_y) + np.linspace(-5.0, 5.0, 10)[np.newaxis, :]
    x_rot = -0.4 * (x @ q_x)

    for kernel in ("linear", "rbf"):
        for unbiased in (True, False):
            r1 = jnwb.centered_kernel_alignment(
                x, y, kernel=kernel, unbiased=unbiased,
                null_method="row_shuffle", n_surrogates=0, signal_class="generic",
            )
            r2 = jnwb.centered_kernel_alignment(
                x_rot, y, kernel=kernel, unbiased=unbiased,
                null_method="row_shuffle", n_surrogates=0, signal_class="generic",
            )
            assert not r1.is_degenerate
            assert r1.cka == pytest.approx(1.0, abs=1e-12)
            assert r2.cka == pytest.approx(1.0, abs=1e-12)
            assert r1.cka_biased == pytest.approx(1.0, abs=1e-12)

    # DictAccessMixin, replay, and strict RFC-8259 JSON
    res = jnwb.centered_kernel_alignment(
        x, y, kernel="linear", unbiased=True, jackknife=True,
        null_method="row_shuffle", n_surrogates=19, rng=13, signal_class="generic",
    )
    assert "cka" in res
    assert res.get("cka") == res.cka
    assert res.get("missing_key", -1) == -1
    with pytest.raises(KeyError):
        _ = res["missing_key"]
    assert res.p_value is not None and res.p_value <= 0.05
    assert res.seed_entropy == res.params["surrogate_seed_entropy"]

    rep = jnwb.centered_kernel_alignment(
        x, y, kernel="linear", unbiased=True, jackknife=True,
        null_method="row_shuffle", n_surrogates=19, rng=res.seed_entropy,
        signal_class="generic",
    )
    assert res["cka"] == rep["cka"]
    assert res["p_value"] == rep["p_value"]
    parsed = json.loads(json.dumps(res.to_dict(), allow_nan=False))
    assert parsed["cka"] == pytest.approx(res.cka)


def test_cka_high_dimensional_debiasing_and_rbf_nonlinearity():
    biased_vals = []
    unbiased_vals = []
    n_sig = 0
    for seed in range(200, 220):
        rng = np.random.default_rng(seed)
        x = rng.standard_normal((30, 200))
        y = rng.standard_normal((30, 200))
        r = jnwb.centered_kernel_alignment(
            x, y, kernel="linear", unbiased=True,
            null_method="row_shuffle", n_surrogates=39, rng=seed,
            signal_class="generic",
        )
        biased_vals.append(r.cka_biased)
        unbiased_vals.append(r.cka)
        if r.p_value is not None and r.p_value <= 0.05:
            n_sig += 1
    assert float(np.mean(biased_vals)) > 0.70
    assert -0.08 <= float(np.mean(unbiased_vals)) <= 0.08
    assert n_sig <= 3

    # Symmetric quadratic manifold: linear CKA ~ 0, RBF CKA >> linear CKA
    rng = np.random.default_rng(51)
    u = rng.standard_normal((80, 3))
    v = u * u
    r_lin = jnwb.centered_kernel_alignment(
        u, v, kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=39, rng=3, signal_class="generic",
    )
    r_rbf = jnwb.centered_kernel_alignment(
        u, v, kernel="rbf", unbiased=True,
        null_method="row_shuffle", n_surrogates=39, rng=3, signal_class="generic",
    )
    assert abs(r_lin.cka) < 0.10
    assert r_rbf.cka > r_lin.cka + 0.20
    assert r_rbf.p_value is not None and r_rbf.p_value <= 0.05


def test_cka_jackknife_exact_parity_and_surrogate_equivalence():
    from jnwb._cka import _build_kernel, _center_frob_scale_2d, _pair_hsic

    rng = np.random.default_rng(61)
    x = rng.standard_normal((16, 6))
    y = 0.7 * x[:, :4] + 0.6 * rng.standard_normal((16, 4))

    for kernel in ("linear", "rbf"):
        for unbiased in (True, False):
            res = jnwb.centered_kernel_alignment(
                x, y, kernel=kernel, unbiased=unbiased, jackknife=True,
                null_method="row_shuffle", n_surrogates=0, signal_class="generic",
            )
            # Brute-force leave-one-row-out on fixed full-sample kernel matrices
            xu, lsx = _center_frob_scale_2d(x)
            yu, lsy = _center_frob_scale_2d(y)
            k_mat, _, _ = _build_kernel(xu, lsx, kernel, 1.0)
            l_mat, _, _ = _build_kernel(yu, lsy, kernel, 1.0)
            thetas = []
            for i in range(x.shape[0]):
                keep = np.arange(x.shape[0]) != i
                hxy, hxx, hyy = _pair_hsic(k_mat[np.ix_(keep, keep)], l_mat[np.ix_(keep, keep)], unbiased)
                thetas.append(hxy / math.sqrt(hxx * hyy))
            arr = np.asarray(thetas)
            g = arr.size
            bf_se = math.sqrt(((g - 1) / g) * float(np.sum((arr - float(np.mean(arr))) ** 2)))
            assert res.jackknife_se == pytest.approx(bf_se, abs=1e-11)

    # Leave-one-group-out jackknife parity
    groups = np.repeat(np.arange(4), 4)
    res_g = jnwb.centered_kernel_alignment(
        x, y, kernel="linear", unbiased=True, groups=groups, jackknife=True,
        null_method="row_shuffle", n_surrogates=19, rng=7, signal_class="generic",
    )
    xu, lsx = _center_frob_scale_2d(x)
    yu, lsy = _center_frob_scale_2d(y)
    k_mat, _, _ = _build_kernel(xu, lsx, "linear", 1.0)
    l_mat, _, _ = _build_kernel(yu, lsy, "linear", 1.0)
    tg = []
    for g_id in range(4):
        keep = groups != g_id
        hxy, hxx, hyy = _pair_hsic(k_mat[np.ix_(keep, keep)], l_mat[np.ix_(keep, keep)], True)
        tg.append(hxy / math.sqrt(hxx * hyy))
    arr_g = np.asarray(tg)
    bf_se_g = math.sqrt((3.0 / 4.0) * float(np.sum((arr_g - float(np.mean(arr_g))) ** 2)))
    assert res_g.jackknife_se == pytest.approx(bf_se_g, abs=1e-11)
    assert res_g.diagnostics["within_group_surrogates"] is True

    # Cached-kernel surrogate exact parity vs brute-force permuted (X, Y[perm])
    perm = rng.permutation(x.shape[0])
    for kernel in ("linear", "rbf"):
        for unbiased in (True, False):
            from jnwb._cka import _double_center, _hsic_biased_from_centered
            xu, lsx = _center_frob_scale_2d(x)
            yu, lsy = _center_frob_scale_2d(y)
            k_m, _, _ = _build_kernel(xu, lsx, kernel, 1.0)
            l_m, _, _ = _build_kernel(yu, lsy, kernel, 1.0)
            _, hxx, hyy = _pair_hsic(k_m, l_m, unbiased)
            denom = math.sqrt(hxx * hyy)
            if unbiased:
                kt, lt = k_m.copy(), l_m.copy()
                np.fill_diagonal(kt, 0.0)
                np.fill_diagonal(lt, 0.0)
                sa = np.sum(kt, axis=1)
                sb = np.sum(lt, axis=1)
                n = kt.shape[0]
                bp = lt[np.ix_(perm, perm)]
                fast_val = (
                    float(np.sum(kt * bp))
                    + (float(np.sum(sa)) * float(np.sum(lt))) / ((n - 1) * (n - 2))
                    - (2.0 * float(np.dot(sa, sb[perm]))) / (n - 2)
                ) / (n * (n - 3)) / denom
            else:
                kc = _double_center(k_m)
                lc = _double_center(l_m)
                fast_val = _hsic_biased_from_centered(kc, lc[np.ix_(perm, perm)]) / denom
            bf = jnwb.centered_kernel_alignment(
                x, y[perm], kernel=kernel, unbiased=unbiased,
                null_method="row_shuffle", n_surrogates=0, signal_class="generic",
            )
            assert fast_val == pytest.approx(bf.cka, abs=1e-12)


def test_cka_circular_shift_scale_sterbenz_degeneracy_and_n_surrogates():
    rng = np.random.default_rng(77)
    x = rng.standard_normal((20, 5))
    y = 0.8 * x + 0.3 * rng.standard_normal((20, 5))

    r_cs = jnwb.centered_kernel_alignment(
        x, y, kernel="linear", unbiased=True,
        null_method="circular_shift", n_surrogates=19, rng=2, signal_class="generic",
    )
    assert r_cs.p_value is not None and r_cs.p_value <= 0.05

    r_base = jnwb.centered_kernel_alignment(
        x, y, kernel="rbf", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    for sc in (1e-200, 1e200):
        rs = jnwb.centered_kernel_alignment(
            x * sc, y * sc, kernel="rbf", unbiased=True,
            null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
        assert rs.cka == pytest.approx(r_base.cka, abs=1e-12)

    r_unit = jnwb.centered_kernel_alignment(
        np.where(x >= 0.0, 1.0, -1.0), np.where(y >= 0.0, 1.0, -1.0),
        kernel="linear", unbiased=True, null_method="row_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    r_big = jnwb.centered_kernel_alignment(
        np.where(x >= 0.0, 1.5e308, -1.5e308), np.where(y >= 0.0, 1.5e308, -1.5e308),
        kernel="linear", unbiased=True, null_method="row_shuffle", n_surrogates=0,
        signal_class="generic",
    )
    assert r_big.cka == pytest.approx(r_unit.cka, abs=1e-12)

    x_off = 1e8 + 1e-7 * x
    y_off = 1e8 + 1e-7 * y
    r_off = jnwb.centered_kernel_alignment(
        x_off, y_off, kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_ref = jnwb.centered_kernel_alignment(
        x_off - 1e8, y_off - 1e8, kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_off.cka == pytest.approx(r_ref.cka, abs=1e-12)

    # Constant representation degeneracy
    r_const = jnwb.centered_kernel_alignment(
        np.full((10, 3), 5.0), y[:10], kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=5, signal_class="generic",
    )
    assert r_const.is_degenerate
    assert r_const.diagnostics["reason"] == "constant_representation"
    assert np.isnan(r_const.cka)
    assert r_const.p_value is None

    # n_surrogates=0 and n_surrogates=1
    r_0 = jnwb.centered_kernel_alignment(
        x, y, null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_0.p_value is None and r_0.z_score is None
    assert r_0.surrogate_mean is None and r_0.surrogate_std is None

    r_1 = jnwb.centered_kernel_alignment(
        x, y, null_method="row_shuffle", n_surrogates=1, rng=5, signal_class="generic",
    )
    assert r_1.surrogate_std is not None and np.isnan(r_1.surrogate_std)
    assert r_1.z_score is not None and np.isnan(r_1.z_score)

    # Short jackknife skip (n=4 with unbiased=True -> n-1=3 < 4)
    r_jk = jnwb.centered_kernel_alignment(
        x[:4], y[:4], unbiased=True, jackknife=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_jk.jackknife_se is None
    assert r_jk.diagnostics["jackknife_skipped_reason"] == "insufficient_samples_for_jackknife"


def test_cka_validation_errors():
    rng = np.random.default_rng(0)
    x = rng.standard_normal((12, 4))
    y = rng.standard_normal((12, 5))

    with pytest.raises(TypeError):
        jnwb.centered_kernel_alignment(x, y, signal_class="generic")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        jnwb.centered_kernel_alignment(
            x, y, null_method="row_shuffle", n_surrogates=0,
            rng=1.5, signal_class="generic",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y, null_method="row_shuffle", n_surrogates=0,
            signal_class=("spikes", "lfp"),
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x[:3], y[:3], unbiased=True, null_method="row_shuffle", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y[:-1], null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y, kernel="poly", null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y, rbf_sigma_scale=0.0, null_method="row_shuffle", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y, unbiased=1, null_method="row_shuffle", n_surrogates=0,  # type: ignore[arg-type]
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y, groups=np.arange(12), null_method="row_shuffle", n_surrogates=5,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x.astype(bool), y, null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x.astype(np.complex128), y, null_method="row_shuffle", n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            pd.DataFrame(x), y, null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            np.ma.array(x), y, null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    bad = x.copy()
    bad[0, 0] = np.inf
    with pytest.raises(ValueError, match="non-finite"):
        jnwb.centered_kernel_alignment(
            bad, y, null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x[0], y[0], null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            x, y, groups=pd.Series(np.repeat([0, 1], 6)),
            null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            np.empty((0, 4)), np.empty((0, 5)),
            null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            np.empty((6, 0)), np.empty((6, 5)),
            null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )
    with pytest.raises(ValueError):
        jnwb.centered_kernel_alignment(
            np.zeros((2, 4, 3)), np.zeros((2, 4, 3)),
            null_method="row_shuffle", n_surrogates=0, signal_class="generic",
        )


def test_cka_extreme_rbf_bandwidth_mixed_constant_and_group_jk_skip():
    rng = np.random.default_rng(91)
    x = rng.standard_normal((12, 4))
    y = 0.8 * x + 0.2 * rng.standard_normal((12, 4))

    # Tiny RBF bandwidths (denom underflow & sigma_scaled == 0) yield identity limit, never NaN.
    for s in (1e-200, 1e-323):
        for unbiased in (True, False):
            rs = jnwb.centered_kernel_alignment(
                x, y, kernel="rbf", rbf_sigma_scale=s, unbiased=unbiased,
                null_method="row_shuffle", n_surrogates=0, signal_class="generic",
            )
            if unbiased:
                assert rs.is_degenerate and rs.diagnostics["reason"] == "nonpositive_self_hsic"
                assert rs.diagnostics["sigma_x_scaled"] is not None
            else:
                assert not rs.is_degenerate
                assert rs.cka == pytest.approx(1.0, abs=1e-12)

    # Large finite RBF bandwidth (expm1 prevents cancellation) and overflowed sigma -> inf.
    r_lg = jnwb.centered_kernel_alignment(
        x, y, kernel="rbf", rbf_sigma_scale=1e6, unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_lg.is_degenerate and math.isfinite(r_lg.cka) and r_lg.cka > 0.5
    r_inf = jnwb.centered_kernel_alignment(
        x, y, kernel="rbf", rbf_sigma_scale=1e308, unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert (
        r_inf.is_degenerate
        and r_inf.diagnostics["sigma_x"] == math.inf
        and r_inf.diagnostics["sigma_y"] == math.inf
    )
    x2 = np.array([[0.0], [1.0]])
    r_inf2 = jnwb.centered_kernel_alignment(
        x2, x2, kernel="rbf", rbf_sigma_scale=1.5e308, unbiased=False,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert (
        r_inf2.is_degenerate
        and r_inf2.diagnostics["sigma_x_scaled"] == math.inf
        and r_inf2.diagnostics["sigma_x"] == pytest.approx(1.5e308, rel=1e-12)
    )

    # Mixed extreme scale with a huge constant column must drop constant column before ldexp.
    x_mix = np.array([
        [1e-200, 1e151], [2e-200, 1e151], [3e-200, 1e151], [4e-200, 1e151],
        [5e-200, 1e151], [6e-200, 1e151],
    ])
    r_mix = jnwb.centered_kernel_alignment(
        x_mix, x_mix[:, :1], kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert not r_mix.is_degenerate and r_mix.cka == pytest.approx(1.0, abs=1e-12)

    # Normal extreme-small inputs stay exact; subnormals incur zero internal loss beyond input quantization.
    r_ref = jnwb.centered_kernel_alignment(
        x, y, kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_tiny = jnwb.centered_kernel_alignment(
        x * 1e-305, y * 1e-305, kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_tiny.cka == pytest.approx(r_ref.cka, abs=1e-12)
    x_sub = x * 1e-320
    y_sub = y * 1e-320
    r_sub = jnwb.centered_kernel_alignment(
        x_sub, y_sub, kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    r_sub_rescaled = jnwb.centered_kernel_alignment(
        np.ldexp(x_sub, 1060), np.ldexp(y_sub, 1060), kernel="linear", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_sub.cka == pytest.approx(r_sub_rescaled.cka, abs=1e-12)
    assert r_sub.cka == pytest.approx(r_ref.cka, abs=1e-4)

    # Group too large for leave-one-group-out jackknife (n=6, groups of 3 -> n-3=3 < 4).
    groups = np.array([0, 0, 0, 1, 1, 1])
    r_gl = jnwb.centered_kernel_alignment(
        x[:6], y[:6], unbiased=True, groups=groups, jackknife=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert r_gl.jackknife_se is None
    assert r_gl.diagnostics["jackknife_skipped_reason"] == "group_too_large_for_jackknife"

    # Direct invocation of _run_cka_surrogates matches deterministic single-draw permutation.
    from jnwb._cka import _build_kernel, _center_frob_scale_2d, _pair_hsic, _run_cka_surrogates

    xu, lsx = _center_frob_scale_2d(x)
    yu, lsy = _center_frob_scale_2d(y)
    km, _, _ = _build_kernel(xu, lsx, "rbf", 1.0)
    lm, _, _ = _build_kernel(yu, lsy, "rbf", 1.0)
    kt, lt = km.copy(), lm.copy()
    np.fill_diagonal(kt, 0.0)
    np.fill_diagonal(lt, 0.0)
    hxy, hxx, hyy = _pair_hsic(km, lm, True)
    denom = math.sqrt(hxx) * math.sqrt(hyy)
    perm = np.random.default_rng(123).permutation(x.shape[0])
    _, _, s_mu, _, n_v, _ = _run_cka_surrogates(
        kt, lt, denom=denom, obs_cka=hxy / denom, unbiased=True,
        null_method="row_shuffle", n_surr=1, group_codes=None,
        gen=np.random.default_rng(123),
    )
    assert n_v == 1
    bf_p = jnwb.centered_kernel_alignment(
        x, y[perm], kernel="rbf", unbiased=True,
        null_method="row_shuffle", n_surrogates=0, signal_class="generic",
    )
    assert s_mu == pytest.approx(bf_p.cka, abs=1e-12)


def test_cold_submodule_imports_have_no_cycle():
    for stmt in (
        "import jnwb._cka",
        "import jnwb._trf",
        "import jnwb._branching_ratio",
        "import jnwb.connectivity._ccm",
    ):
        res = subprocess.run(
            [sys.executable, "-c", stmt],
            check=False,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"{stmt} failed:\n{res.stderr}"
