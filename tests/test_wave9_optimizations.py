"""Parity and edge-case tests for Wave 9 CPU, GPU, and JAX optimizations."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import signal, stats

from jnwb._bins import _onset_counts, refuse_infinite
from jnwb.artifact_repair import repair_lfp_trials
from jnwb.connectivity._information import _discrete_mi_from_labels
from jnwb.connectivity._psi import phase_slope_index
from jnwb.decoding import nested_cv_linear_svm
from jnwb.jrsa import jrsa
from jnwb.laminar._vflip2 import _band_regress, _longest_true_run, _movmean5, vflip2
from jnwb.spectral._coupling import _csd_spectra_cpu, _partial_coherence_from_matrix, imaginary_coherency, partial_coherence
from jnwb.spiking import phase_locking_index
from jnwb.tfr import complex_tfr


def test_nested_cv_linear_svm_direct_matches_gridsearchcv(monkeypatch):
    import jnwb.decoding as decoding
    from sklearn.model_selection import GridSearchCV

    rng = np.random.default_rng(7)
    X = rng.normal(size=(40, 12))
    labels = np.tile([0, 1], 20)
    groups = np.repeat(np.arange(8), 5)

    fast_res = nested_cv_linear_svm(X, labels, n_splits=4, rng=11)
    fast_grp = nested_cv_linear_svm(X, labels, n_splits=4, rng=11, groups=groups)

    class RefGridSearchCV(GridSearchCV):
        pass

    monkeypatch.setattr(decoding, "GridSearchCV", RefGridSearchCV)
    ref_res = nested_cv_linear_svm(X, labels, n_splits=4, rng=11)
    ref_grp = nested_cv_linear_svm(X, labels, n_splits=4, rng=11, groups=groups)

    for res, ref in ((fast_res, ref_res), (fast_grp, ref_grp)):
        np.testing.assert_allclose(res["accuracy"], ref["accuracy"], rtol=1e-12)
        np.testing.assert_allclose(res["fold_accuracies"], ref["fold_accuracies"], rtol=1e-12)
        np.testing.assert_allclose(res["auc"], ref["auc"], rtol=1e-12)
        np.testing.assert_allclose(res["f1"], ref["f1"], rtol=1e-12)
        assert res["best_params"] == ref["best_params"]


def test_vflip2_helpers_and_zero_column_parity():
    rng = np.random.default_rng(19)
    x = rng.normal(size=25)
    ref_mov = np.empty_like(x)
    ref_mov[0] = x[:3].mean()
    ref_mov[1] = x[:4].mean()
    ref_mov[2:-2] = np.lib.stride_tricks.sliding_window_view(x, 5).mean(axis=1)
    ref_mov[-2] = x[-4:].mean()
    ref_mov[-1] = x[-3:].mean()
    np.testing.assert_allclose(_movmean5(x), ref_mov, rtol=1e-12)

    mask = np.array([False, True, True, False, True, True, True, False, True])
    np.testing.assert_array_equal(_longest_true_run(mask), np.array([4, 5, 6]))
    np.testing.assert_array_equal(_longest_true_run(np.zeros(5, dtype=bool)), np.array([], dtype=int))

    y = rng.normal(size=12)
    slope, _r2, p = _band_regress(y)
    des = np.column_stack((np.arange(1, 13) ** 2, np.arange(1, 13), np.ones(12)))
    coef, *_ = np.linalg.lstsq(des, y, rcond=None)
    yhat = des @ coef
    sse = float(np.sum((y - yhat) ** 2))
    rss = float(np.sum((yhat - y.mean()) ** 2))
    f = (rss / 2.0) / (sse / 9.0)
    np.testing.assert_allclose(slope, 2 * coef[0] * 6 + coef[1], rtol=1e-12)
    np.testing.assert_allclose(p, float(stats.f.sf(f, 2, 9)), rtol=1e-12)

    # Zero-column PSD edge case must still return valid VFlip2Result without crashing
    psd = rng.uniform(0.1, 2.0, size=(20, 150))
    psd[:, 0] = 0.0
    freqs = np.arange(1, 151, dtype=float)
    res = vflip2(psd, freqs, contact_spacing_um=100.0)
    assert np.isfinite(res.omega_cut)


def test_csd_spectra_cpu_and_imaginary_coherency_match_scipy():
    rng = np.random.default_rng(23)
    x = rng.normal(size=2048)
    y = 0.5 * np.roll(x, 3) + 0.5 * rng.normal(size=2048)
    freqs, pxx, pyy, sxy = _csd_spectra_cpu(x, y, 1000.0, 256, 128)
    rf, rpxx = signal.welch(x, fs=1000.0, nperseg=256, noverlap=128)
    _, rpyy = signal.welch(y, fs=1000.0, nperseg=256, noverlap=128)
    _, rsxy = signal.csd(x, y, fs=1000.0, nperseg=256, noverlap=128)
    np.testing.assert_allclose(freqs, rf, rtol=1e-12)
    np.testing.assert_allclose(pxx, rpxx, rtol=1e-12)
    np.testing.assert_allclose(pyy, rpyy, rtol=1e-12)
    np.testing.assert_allclose(sxy, rsxy, rtol=1e-12)

    icoh = imaginary_coherency(x, y, fs=1000.0, freq_range_hz=(4.0, 40.0), signal_class="lfp")
    assert np.isfinite(icoh["icoh_mean"]) and icoh["n_freqs"] > 0


def test_partial_coherence_3x3_cofactor_matches_linalg_inv():
    rng = np.random.default_rng(31)
    A = rng.normal(size=(16, 3, 10)) + 1j * rng.normal(size=(16, 3, 10))
    mats = np.einsum("fia,fja->fij", A, np.conj(A)) / 10.0
    freqs = np.linspace(1.0, 50.0, 16)
    fast = _partial_coherence_from_matrix(mats, freqs)

    diag = np.real(np.diagonal(mats, axis1=1, axis2=2))
    scale = np.sqrt(diag)
    unit = mats / (scale[:, :, None] * scale[:, None, :])
    inv = np.linalg.inv(unit)
    ref = np.abs(inv[:, 0, 1]) ** 2 / (np.real(inv[:, 0, 0]) * np.real(inv[:, 1, 1]))
    np.testing.assert_allclose(fast, ref, rtol=1e-12)

    x = rng.normal(size=1024)
    z = rng.normal(size=1024)
    y = 0.6 * x + 0.3 * z + 0.2 * rng.normal(size=1024)
    pc = partial_coherence(x, y, z, fs=250.0, freq_bands_hz={"low": (4.0, 20.0)}, n_surrogates=10, rng=5)
    assert 0.0 <= pc["band_coherence"]["low"] <= 1.0


def test_psi_surrogate_null_parity_trial_and_shift():
    rng = np.random.default_rng(41)
    x_8 = rng.normal(size=(8, 400))
    y_8 = 0.7 * np.roll(x_8, 2, axis=1) + 0.3 * rng.normal(size=(8, 400))
    res_8 = phase_slope_index(x_8, y_8, fs=250.0, n_surrogates=12, seed=9, signal_class="lfp")
    assert res_8.params["surrogate_scheme"] == "trial_permutation"
    assert np.isfinite(res_8.net) and 0.0 < res_8.diagnostics["p_coupling_surrogate"] <= 1.0

    x_4 = x_8[:4]
    y_4 = y_8[:4]
    res_4 = phase_slope_index(x_4, y_4, fs=250.0, n_surrogates=12, seed=9, signal_class="lfp")
    assert res_4.params["surrogate_scheme"] == "circular_shift"
    assert np.isfinite(res_4.net) and 0.0 < res_4.diagnostics["p_coupling_surrogate"] <= 1.0


@pytest.mark.parametrize("metric", ["cka", "rv", "hsic"])
@pytest.mark.parametrize("null", ["iid", "circular_shift", "block"])
def test_jrsa_precomputed_perm_matches_uncached_metric(metric, null):
    from jnwb.jrsa._inference import _null_index, _permutation_test
    from jnwb.jrsa._metrics import _cka, _hsic, _rv

    rng = np.random.default_rng(53)
    X = rng.normal(size=(24, 5))
    Y = 0.5 * X + 0.5 * rng.normal(size=(24, 5))
    kw = {"block_len": 4} if null == "block" else {}

    metric_fn = {"cka": _cka, "rv": _rv, "hsic": _hsic}[metric]
    fast_null = _permutation_test(
        X, Y, metric_fn, 15, np.random.default_rng(17), axis=0, scheme=null, **kw
    )

    test_rng = np.random.default_rng(17)
    seeds = test_rng.integers(0, 2**31 - 1, size=15)
    ref_null = []
    for s in seeds:
        idx = _null_index(np.random.default_rng(int(s)), 24, null, kw.get("block_len"))
        val = metric_fn(X, Y[idx])[0]
        ref_null.append(float(val))
    np.testing.assert_allclose(fast_null, np.asarray(ref_null), rtol=1e-12)

    res = jrsa(X, Y, metric=metric, permutations=15, stats="permutation", null=null, rng=17, adim=0, **kw)
    assert np.isfinite(res.p) and 0.0 < res.p <= 1.0


def test_repair_lfp_trials_and_bins_and_pli_and_mi_parity():
    rng = np.random.default_rng(61)
    segs = rng.normal(size=(12, 4, 200))
    segs[2, :, 17] += 40.0
    segs[5, :, 99] -= 40.0
    repaired, frac, diag = repair_lfp_trials(segs, z_thresh=4.0)
    assert diag["n_flagged_cells"] >= 2 and frac > 0.0
    np.testing.assert_allclose(repaired[2, :, 17], np.median(np.delete(segs[:, :, 17], 2, axis=0), axis=0), rtol=1e-12)

    st = np.sort(rng.uniform(0.0, 5.0, size=300))
    onsets = np.array([0.5, 1.5, 2.5, 3.5])
    edges = np.linspace(-100.0, 300.0, 9)
    c_left = _onset_counts(st, onsets, -0.1, 0.3, edges, 1000.0, right=False, right_closed=False)
    c_right = _onset_counts(st, onsets, -0.1, 0.3, edges, 1000.0, right=True, right_closed=True)
    for i, t0 in enumerate(onsets):
        sel = st[(st >= t0 - 0.1) & (st < t0 + 0.3)]
        rel = np.clip((sel - t0) * 1000.0, edges[0], edges[-1])
        ref_h, _ = np.histogram(rel, bins=edges)
        np.testing.assert_array_equal(c_left[i], ref_h.astype(float))
        sel_r = st[(st > t0 - 0.1) & (st <= t0 + 0.3)]
        rel_r = np.clip((sel_r - t0) * 1000.0, np.nextafter(edges[0], np.inf), edges[-1])
        ref_r = np.bincount(np.searchsorted(edges, rel_r, side="left") - 1, minlength=len(edges) - 1)
        np.testing.assert_array_equal(c_right[i], ref_r.astype(float))

    refuse_infinite(np.array([1.0, np.nan, 2.0]), "test", "arr")

    t_lfp = np.linspace(0.0, 1.0, 501)
    ph_lfp = np.linspace(-np.pi, np.pi, 501)
    spikes = np.array([0.0, 0.253, 0.5, 1.0])
    pli = phase_locking_index(spikes, ph_lfp, t_lfp)
    ref_cos = np.interp(spikes, t_lfp, np.cos(ph_lfp))
    ref_sin = np.interp(spikes, t_lfp, np.sin(ph_lfp))
    ref_ph = np.arctan2(ref_sin, ref_cos)
    ref_z = len(spikes) * (np.hypot(np.sum(np.sin(ref_ph)), np.sum(np.cos(ref_ph))) / len(spikes)) ** 2
    assert pli["n_spikes"] == 4
    np.testing.assert_allclose(pli["rayleigh_z"], ref_z, rtol=1e-12)

    xb = np.array([0, 1, 0, 1, 1, 0, 0, 1])
    yb = np.array([0, 1, 1, 1, 0, 0, 0, 1])
    xn = np.array([-2, 3, -2, 3, 3, -2, -2, 3])
    yn = np.array([-1, 5, 5, 5, -1, -1, -1, 5])
    np.testing.assert_allclose(_discrete_mi_from_labels(xb, yb), _discrete_mi_from_labels(xn, yn), rtol=1e-12)

    sig = rng.normal(size=(2, 500))
    tfr128 = complex_tfr(sig, fs=500.0, freqs_hz=np.array([10.0, 20.0]), dtype=np.complex128)
    tfr64 = complex_tfr(sig, fs=500.0, freqs_hz=np.array([10.0, 20.0]), dtype=np.complex64)
    assert tfr64.dtype == np.complex64
    assert np.max(np.abs(tfr128.z - tfr64.z)) / np.max(np.abs(tfr128.z)) < 1e-5
