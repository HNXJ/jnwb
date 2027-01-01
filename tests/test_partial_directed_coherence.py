"""Tests for jnwb.partial_directed_coherence (Baccalá & Sameshima, 2001; Baccalá et al., 2007; Kamiński & Blinowska, 1991)."""

from __future__ import annotations

import json
import math
import pickle

import numpy as np
import pytest

import jnwb


def _simulate_mvar(
    a_lags: np.ndarray,
    n_times: int,
    *,
    n_trials: int = 1,
    noise_std: np.ndarray | None = None,
    burn_in: int = 200,
    seed: int = 0,
) -> np.ndarray:
    """Simulate a stationary K-channel MVAR(p) process ``(n_trials, K, n_times)``."""
    rng = np.random.default_rng(seed)
    order, k, _ = a_lags.shape
    stds = np.ones(k, dtype=np.float64) if noise_std is None else np.asarray(noise_std, dtype=np.float64)
    total = n_times + burn_in
    eps = rng.normal(0.0, 1.0, size=(n_trials, k, total)) * stds[None, :, None]
    x = np.zeros((n_trials, k, total), dtype=np.float64)
    for t in range(order, total):
        acc = eps[:, :, t].copy()
        for lag in range(order):
            acc += x[:, :, t - lag - 1] @ a_lags[lag].T
        x[:, :, t] = acc
    return x[:, :, burn_in:]


def _theoretical_gpdc_gdtf(
    a_lags: np.ndarray,
    noise_std: np.ndarray,
    freqs_hz: np.ndarray,
    fs: float,
    generalized: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Closed-form analytical PDC/gPDC and DTF/gDTF ``[src, tgt, f]`` from exact MVAR parameters."""
    order, k, _ = a_lags.shape
    omega = (2.0 * math.pi / fs) * freqs_hz
    lags = np.arange(1, order + 1, dtype=np.float64)
    a_bar = np.eye(k, dtype=np.complex128)[None, :, :] - np.einsum(
        "fp,pij->fij", np.exp(-1j * omega[:, None] * lags[None, :]), a_lags
    )
    h_mat = np.linalg.inv(a_bar)
    a_sq = np.abs(a_bar) ** 2
    h_sq = np.abs(h_mat) ** 2
    if generalized:
        s2 = noise_std ** 2
        w_p = a_sq / s2[None, :, None]
        w_d = h_sq * s2[None, None, :]
    else:
        w_p = a_sq
        w_d = h_sq
    pdc = (w_p / w_p.sum(axis=1, keepdims=True)).transpose(2, 1, 0)
    dtf = (w_d / w_d.sum(axis=2, keepdims=True)).transpose(2, 1, 0)
    return pdc, dtf


class TestPDCAnalyticalOraclesAndCascade:
    def test_exact_2ch_unidirectional_var1_oracle_and_normalization(self):
        """2-channel unidirectional VAR(1) recovers exact closed-form gPDC, gDTF, and sum-to-one identities."""
        # Channel 0 drives channel 1: x1(t) = 0.7 * x0(t-1) + e1(t)
        a1 = np.array([[0.5, 0.0], [0.7, 0.4]], dtype=np.float64)[None, :, :]
        noise_std = np.array([1.0, 0.5], dtype=np.float64)
        data = _simulate_mvar(a1, n_times=6000, n_trials=4, noise_std=noise_std, seed=11)

        res = jnwb.partial_directed_coherence(
            data, fs=200.0, order=1, n_freqs=65, normalization="generalized",
            n_surrogates=0, signal_class="lfp",
        )
        assert isinstance(res, jnwb.PDCResult)
        assert res.is_degenerate is False
        assert res.is_stable is True
        assert res.spectral_radius == pytest.approx(0.5, abs=0.03)
        assert res.pdc.shape == (2, 2, 65)
        assert res.dtf.shape == (2, 2, 65)

        # Exact normalization invariants: outflow sum_tgt PDC = 1, inflow sum_src DTF = 1
        np.testing.assert_allclose(res.pdc.sum(axis=1), 1.0, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(res.dtf.sum(axis=0), 1.0, rtol=1e-12, atol=1e-12)

        # Compare against exact closed-form analytical gPDC and gDTF
        pdc_ref, dtf_ref = _theoretical_gpdc_gdtf(a1, noise_std, res.freqs_hz, 200.0, generalized=True)
        np.testing.assert_allclose(res.pdc, pdc_ref, atol=0.03)
        np.testing.assert_allclose(res.dtf, dtf_ref, atol=0.03)
        # Directionality: 0 -> 1 strong, 1 -> 0 near zero
        assert float(np.mean(res.pdc[0, 1])) > 0.35
        assert float(np.mean(res.pdc[1, 0])) < 0.005

        # Standard normalization matches exact unweighted analytical PDC and DTF
        res_std = jnwb.partial_directed_coherence(
            data, fs=200.0, order=1, n_freqs=65, normalization="standard",
            n_surrogates=0, signal_class="lfp",
        )
        pdc_std_ref, dtf_std_ref = _theoretical_gpdc_gdtf(
            a1, noise_std, res_std.freqs_hz, 200.0, generalized=False
        )
        np.testing.assert_allclose(res_std.pdc, pdc_std_ref, atol=0.03)
        np.testing.assert_allclose(res_std.dtf, dtf_std_ref, atol=0.03)

    def test_3node_cascade_pdc_isolates_direct_while_dtf_captures_indirect(self):
        """On 0 -> 1 -> 2 cascade with no direct 0 -> 2 edge, PDC[0, 2] ~ 0 while DTF[0, 2] > 0."""
        a1 = np.array(
            [
                [0.4, 0.0, 0.0],
                [0.75, 0.3, 0.0],
                [0.0, 0.75, 0.3],
            ],
            dtype=np.float64,
        )[None, :, :]
        noise_std = np.array([1.0, 0.6, 0.6], dtype=np.float64)
        data = _simulate_mvar(a1, n_times=5000, n_trials=4, noise_std=noise_std, seed=23)

        bands = {"low": (1.0, 25.0), "high": (30.0, 80.0)}
        res = jnwb.partial_directed_coherence(
            data, fs=200.0, order="auto", max_order=5, criterion="bic",
            n_freqs=65, bands_hz=bands, n_surrogates=0, signal_class="lfp",
        )
        assert res.order == 1
        assert res.order_scores is not None and set(res.order_scores.keys()) == {1, 2, 3, 4, 5}
        assert res.band_pdc is not None and res.band_dtf is not None

        # Verify full 3-node cascade against exact closed-form analytical gPDC and gDTF
        pdc_ref, dtf_ref = _theoretical_gpdc_gdtf(a1, noise_std, res.freqs_hz, 200.0, generalized=True)
        np.testing.assert_allclose(res.pdc, pdc_ref, atol=0.03)
        np.testing.assert_allclose(res.dtf, dtf_ref, atol=0.03)
        # Direct edges 0->1 and 1->2 are strong in BOTH PDC and DTF
        assert res.band_pdc["low"][0, 1] > 0.45
        assert res.band_pdc["low"][1, 2] > 0.45
        assert res.band_dtf["low"][0, 1] > 0.45
        assert res.band_dtf["low"][1, 2] > 0.12
        # Cascade 0->2: PDC isolates direct flow (~0), while DTF captures indirect 0->1->2 flow!
        assert res.band_pdc["low"][0, 2] < 0.01
        assert res.band_dtf["low"][0, 2] > 0.30
        # All reverse directions near zero
        for src, tgt in ((1, 0), (2, 1), (2, 0)):
            assert res.band_pdc["low"][src, tgt] < 0.01
            assert res.band_dtf["low"][src, tgt] < 0.01

    def test_frequency_specific_oscillatory_driver_and_bic_order2_recovery(self):
        """Resonant 25 Hz AR(2) driver on channel 0 transfers narrowband 25 Hz peak to channel 1."""
        fs = 200.0
        f0 = 25.0
        r = 0.9
        a1_osc = 2.0 * r * math.cos(2.0 * math.pi * f0 / fs)
        a2_osc = -(r ** 2)
        a_lags = np.zeros((2, 2, 2), dtype=np.float64)
        a_lags[0] = [[a1_osc, 0.0], [0.5, 0.2]]
        a_lags[1] = [[a2_osc, 0.0], [0.0, 0.0]]
        data = _simulate_mvar(a_lags, n_times=4000, n_trials=4, seed=37)

        res = jnwb.partial_directed_coherence(
            data, fs=fs, order="auto", max_order=5, criterion="bic",
            n_freqs=101, bands_hz={"target": (18.0, 32.0), "off": (60.0, 90.0)},
            n_surrogates=39, surrogate_method="circular_shift", rng=5, signal_class="lfp",
        )
        assert res.order == 2
        assert res.band_dtf["target"][0, 1] > 2.0 * res.band_dtf["off"][0, 1]
        # Surrogate significance: 0->1 significant, 1->0 not significant, diagonal NaN
        assert np.all(np.isnan(res.p_pdc[0, 0]))
        assert np.all(np.isnan(res.q_pdc[1, 1]))
        assert float(np.min(res.q_pdc[0, 1])) <= 0.05
        assert float(np.median(res.p_pdc[1, 0])) > 0.1
        assert res.params["n_valid_surrogates"] == 39
        assert res.params["surrogate_scheme"] == "circular_shift"

        # AIC and HQIC order criteria also recover order >= 2 cleanly, and seed_entropy reproduces p-values
        for crit in ("aic", "hqic"):
            rc = jnwb.partial_directed_coherence(
                data, fs=fs, order="auto", max_order=4, criterion=crit,
                n_freqs=33, n_surrogates=0, signal_class="lfp",
            )
            assert rc.order >= 2 and rc.params["surrogate_scheme"] is None

        res_rep = jnwb.partial_directed_coherence(
            data, fs=fs, order=2, n_freqs=101,
            n_surrogates=39, surrogate_method="circular_shift", rng=res.seed_entropy, signal_class="lfp",
        )
        np.testing.assert_array_equal(res_rep.p_pdc, res.p_pdc)
        np.testing.assert_array_equal(res_rep.p_dtf, res.p_dtf)


class TestPDCControlsScaleAndValidation:
    def test_generalized_scale_invariance_1e250_vs_standard_sensitivity(self):
        """gPDC/gDTF are strictly invariant to independent per-channel 1e-250..1e250 scaling."""
        a1 = np.array([[0.4, 0.0], [0.6, 0.3]], dtype=np.float64)[None, :, :]
        data = _simulate_mvar(a1, n_times=1500, n_trials=1, seed=41)[0]  # 2-D (2, 1500)

        ref_g = jnwb.partial_directed_coherence(
            data, fs=200.0, order=1, n_freqs=33, normalization="generalized",
            n_surrogates=0, signal_class="generic",
        )
        scaled = data.copy()
        scaled[0] *= 1e-250
        scaled[1] *= 1e250
        got_g = jnwb.partial_directed_coherence(
            scaled, fs=200.0, order=1, n_freqs=33, normalization="generalized",
            n_surrogates=0, signal_class="generic",
        )
        np.testing.assert_allclose(got_g.pdc, ref_g.pdc, rtol=1e-11, atol=1e-12)
        np.testing.assert_allclose(got_g.dtf, ref_g.dtf, rtol=1e-11, atol=1e-12)

        # Standard PDC/DTF changes when channel 1 is rescaled by 10x, yet stays finite under 1e250
        ref_s = jnwb.partial_directed_coherence(
            data, fs=200.0, order=1, n_freqs=33, normalization="standard",
            n_surrogates=0, signal_class="generic",
        )
        scaled_10 = data.copy()
        scaled_10[1] *= 10.0
        got_s10 = jnwb.partial_directed_coherence(
            scaled_10, fs=200.0, order=1, n_freqs=33, normalization="standard",
            n_surrogates=0, signal_class="generic",
        )
        assert float(np.mean(got_s10.pdc[0, 1])) > float(np.mean(ref_s.pdc[0, 1])) + 0.1
        got_s_ext = jnwb.partial_directed_coherence(
            scaled, fs=200.0, order=1, n_freqs=33, normalization="standard",
            n_surrogates=0, signal_class="generic",
        )
        assert np.all(np.isfinite(got_s_ext.pdc)) and np.all(np.isfinite(got_s_ext.dtf))

        # 3-channel >150-decade standard PDC/DTF preservation via log-sum-exp (no global clip collapse!)
        # Directly test _pdc_dtf_from_mvar with exact A_1 = [[0.5, 0, 0], [0.6, 0.3, 0], [0, 0, 0.4]]
        # and physical scales [1e-200, 1e-160, 1.0]: ch 0 -> 1 is 40 decades larger than ch 0 -> 0!
        from jnwb.connectivity._pdc import _pdc_dtf_from_mvar

        a_3 = np.array([[[0.5, 0.0, 0.0], [0.6, 0.3, 0.0], [0.0, 0.0, 0.4]]], dtype=np.float64)
        sig_3 = np.eye(3, dtype=np.float64)
        freqs_3 = np.linspace(0.0, 100.0, 17)
        pdc_3, dtf_3, deg_3 = _pdc_dtf_from_mvar(
            a_3, sig_3, np.array([-200.0, -160.0, 0.0]), freqs_3, 200.0, "standard"
        )
        assert deg_3 is False
        # In col 0, A_{20} == 0 so s_2 = 1.0 must NOT mask the 40-decade ratio s_1/s_0 = 1e40!
        np.testing.assert_allclose(pdc_3[0, 1], 1.0, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(pdc_3[0, 0], 0.0, atol=1e-12)
        np.testing.assert_allclose(pdc_3.sum(axis=1), 1.0, rtol=1e-12)
        np.testing.assert_allclose(dtf_3.sum(axis=0), 1.0, rtol=1e-12)

        # detrend=False preserves invariance to large 1e12 global DC offsets
        r_nodet_base = jnwb.partial_directed_coherence(
            data, fs=200.0, order=1, n_freqs=17, detrend=False, ridge=0.05,
            n_surrogates=0, signal_class="generic",
        )
        data_dc = data.copy()
        data_dc[0] += 1e12
        r_nodet_dc = jnwb.partial_directed_coherence(
            data_dc, fs=200.0, order=1, n_freqs=17, detrend=False, ridge=0.05,
            n_surrogates=0, signal_class="generic",
        )
        np.testing.assert_allclose(r_nodet_dc.pdc, r_nodet_base.pdc, rtol=1e-6, atol=1e-6)

    def test_shared_erp_trial_shuffle_negative_control_and_uncoupled_null(self):
        """Trial-shuffle null rejects false coupling driven purely by a shared lagged ERP."""
        rng = np.random.default_rng(53)
        n_trials, n_times = 20, 200
        t = np.linspace(0.0, 1.0, n_times)
        erp0 = 2.0 * np.exp(-((t - 0.30) / 0.04) ** 2)
        erp1 = 2.0 * np.exp(-((t - 0.33) / 0.04) ** 2)  # lagged deterministic ERP, zero trial-to-trial coupling
        data = rng.normal(0.0, 0.5, size=(n_trials, 2, n_times))
        data[:, 0, :] += erp0[None, :]
        data[:, 1, :] += erp1[None, :]

        res = jnwb.partial_directed_coherence(
            data, fs=200.0, order=3, n_freqs=33, n_surrogates=39,
            surrogate_method="trial_shuffle", rng=7, signal_class="lfp",
        )
        # Because ERP is identical across trials, trial_shuffle preserves it -> no BH-FDR false positives!
        assert float(np.nanmin(res.q_pdc)) > 0.05

        # Independent noise null with circular_shift also stays well above 0.05
        noise = rng.normal(0.0, 1.0, size=(3, 800))
        res_null = jnwb.partial_directed_coherence(
            noise, fs=200.0, order=2, n_freqs=33, n_surrogates=39,
            surrogate_method="circular_shift", rng=9, signal_class="spikes",
        )
        assert float(np.nanmin(res_null.q_pdc)) > 0.05

    def test_degenerate_constant_and_noiseless_copy_plus_ridge_and_serialization(self):
        """Constant channel or noiseless exact copy returns is_degenerate=True; ridge & JSON/pickle work."""
        rng = np.random.default_rng(61)
        x = rng.normal(0.0, 1.0, size=(2, 200))
        x_const = x.copy()
        x_const[1, :] = 0.3
        r_deg = jnwb.partial_directed_coherence(
            x_const, fs=200.0, order=2, n_freqs=17, n_surrogates=5, rng=1, signal_class="generic"
        )
        assert r_deg.is_degenerate is True
        assert np.all(np.isnan(r_deg.pdc))
        assert np.all(np.isnan(r_deg.p_pdc))

        # Noiseless exact lag-1 copy -> zero residual variance on ch 1 -> degenerate under generalized
        x_copy = np.zeros((2, 200), dtype=np.float64)
        x_copy[0] = rng.normal(0.0, 1.0, size=200)
        x_copy[1, 1:] = x_copy[0, :-1]
        r_zero_res = jnwb.partial_directed_coherence(
            x_copy, fs=200.0, order=1, n_freqs=17, normalization="generalized",
            n_surrogates=0, signal_class="generic",
        )
        assert r_zero_res.is_degenerate is True

        # Instantaneously duplicated channels (x1 == x0) -> singular sigma_ml -> degenerate even under order="auto"
        x_dup = np.vstack([x[0], x[0]])
        r_dup = jnwb.partial_directed_coherence(
            x_dup, fs=200.0, order="auto", max_order=3, n_freqs=17,
            n_surrogates=0, signal_class="generic",
        )
        assert r_dup.is_degenerate is True
        assert np.all(np.isnan(r_dup.pdc))

        # Huge ridge=1e308 must not overflow pen = sqrt(ridge)*sqrt(n_eff) -> stays finite & stable!
        r_huge_ridge = jnwb.partial_directed_coherence(
            x, fs=200.0, order=2, n_freqs=17, ridge=1e308, n_surrogates=0, signal_class="generic"
        )
        assert r_huge_ridge.is_degenerate is False
        assert np.all(np.isfinite(r_huge_ridge.pdc))

        # Empty frequency band yields all-NaN (K, K) matrix
        r_empty_band = jnwb.partial_directed_coherence(
            x, fs=200.0, order=1, n_freqs=5, bands_hz={"gap": (1.0, 2.0)},
            n_surrogates=0, signal_class="generic",
        )
        assert np.all(np.isnan(r_empty_band.band_pdc["gap"]))
        assert np.all(np.isnan(r_empty_band.band_dtf["gap"]))

        # Ridge allows fitting when samples are tight, and serialization/immutability hold
        x_orig = x.copy()
        r_ridge = jnwb.partial_directed_coherence(
            x, fs=np.float32(200.0), order=np.int64(2), n_freqs=np.int64(17),
            bands_hz={"all": (1.0, 80.0)}, ridge=np.float64(0.05),
            n_surrogates=5, rng=2, signal_class="lfp",
        )
        np.testing.assert_array_equal(x, x_orig)
        assert r_ridge["order"] == 2
        d = r_ridge.to_dict()
        assert isinstance(json.dumps(d), str)
        d["params"]["bands_hz"]["all"].append(999.0)
        assert r_ridge.params["bands_hz"]["all"] == [1.0, 80.0]
        rt = pickle.loads(pickle.dumps(r_ridge))
        np.testing.assert_array_equal(rt.pdc, r_ridge.pdc)

    def test_validation_errors(self):
        rng = np.random.default_rng(71)
        x = rng.normal(0.0, 1.0, size=(3, 100))

        class _FakeDF:
            def __init__(self, a):
                self._a = a
                self.columns = ["a", "b"]
                self.iloc = None

            def __array__(self, dtype=None):
                return np.asarray(self._a, dtype=dtype)

        with pytest.raises(TypeError):
            jnwb.partial_directed_coherence(x, fs=200.0, signal_class="lfp")
        with pytest.raises(TypeError):
            jnwb.partial_directed_coherence(x, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="2-D"):
            jnwb.partial_directed_coherence(x[0], fs=200.0, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="n_channels >= 2"):
            jnwb.partial_directed_coherence(x[:1], fs=200.0, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="n_times >= 4"):
            jnwb.partial_directed_coherence(x[:, :3], fs=200.0, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="bool"):
            jnwb.partial_directed_coherence(x > 0, fs=200.0, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="bool"):
            jnwb.partial_directed_coherence(
                [[True, 1.0, 2.0, 3.0], [1.0, 2.0, 3.0, 4.0]], fs=200.0, n_surrogates=0, signal_class="lfp"
            )
        with pytest.raises(ValueError, match="real numeric"):
            jnwb.partial_directed_coherence(x + 1j, fs=200.0, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match=r"real numeric|float64"):
            jnwb.partial_directed_coherence(
                np.array([[10**400, 1, 2, 3], [1, 2, 3, 4]]), fs=200.0, n_surrogates=0, signal_class="lfp"
            )
        with pytest.raises(ValueError, match="non-finite"):
            bad = x.copy()
            bad[0, 5] = np.nan
            jnwb.partial_directed_coherence(bad, fs=200.0, n_surrogates=0, signal_class="lfp")
        with pytest.raises(ValueError, match="MaskedArray"):
            jnwb.partial_directed_coherence(
                np.ma.array(x, mask=False), fs=200.0, n_surrogates=0, signal_class="lfp"
            )
        with pytest.raises(ValueError, match="2-D"):
            jnwb.partial_directed_coherence(_FakeDF(x), fs=200.0, n_surrogates=0, signal_class="lfp")
        for bad_fs in (0.0, -10.0, float("nan"), float("inf"), True, 10**400):
            with pytest.raises(ValueError, match="fs"):
                jnwb.partial_directed_coherence(x, fs=bad_fs, n_surrogates=0, signal_class="lfp")
        for bad_ord in (0, -1, True, 1.5, "aic", 99):
            with pytest.raises(ValueError, match="order"):
                jnwb.partial_directed_coherence(
                    x, fs=200.0, order=bad_ord, n_surrogates=0, signal_class="lfp"
                )
        for bad_max_ord in (0, -1, True, 1.5, 99):
            with pytest.raises(ValueError, match="max_order"):
                jnwb.partial_directed_coherence(
                    x, fs=200.0, order="auto", max_order=bad_max_ord, n_surrogates=0, signal_class="lfp"
                )
        with pytest.raises(ValueError, match="insufficient samples"):
            jnwb.partial_directed_coherence(
                rng.normal(size=(5, 20)), fs=200.0, order=5, n_surrogates=0, signal_class="lfp"
            )
        with pytest.raises(ValueError, match="criterion"):
            jnwb.partial_directed_coherence(
                x, fs=200.0, criterion="mallows", n_surrogates=0, signal_class="lfp"
            )
        with pytest.raises(ValueError, match="normalization"):
            jnwb.partial_directed_coherence(
                x, fs=200.0, normalization="info", n_surrogates=0, signal_class="lfp"
            )
        with pytest.raises(ValueError, match="detrend"):
            jnwb.partial_directed_coherence(
                x, fs=200.0, detrend="yes", n_surrogates=0, signal_class="lfp"
            )
        for bad_surr in (-1, True, 2.5):
            with pytest.raises(ValueError, match="n_surrogates"):
                jnwb.partial_directed_coherence(
                    x, fs=200.0, n_surrogates=bad_surr, signal_class="lfp"
                )
        with pytest.raises(ValueError, match="surrogate_method"):
            jnwb.partial_directed_coherence(
                x, fs=200.0, n_surrogates=0, surrogate_method="bootstrap", signal_class="lfp"
            )
        for bad_r in (-0.1, float("nan"), float("inf"), True, 10**400):
            with pytest.raises(ValueError, match="ridge"):
                jnwb.partial_directed_coherence(
                    x, fs=200.0, ridge=bad_r, n_surrogates=0, signal_class="lfp"
                )
        with pytest.raises(ValueError, match="n_freqs"):
            jnwb.partial_directed_coherence(x, fs=200.0, n_freqs=1, n_surrogates=0, signal_class="lfp")
        for bad_bands in (
            {},
            {"bad": (50.0, 150.0)},
            {"inv": (40.0, 20.0)},
            {"len": (10.0,)},
            {"bool": (False, 20.0)},
            {"big": (1.0, 10**400)},
            {"": (1.0, 10.0)},
        ):
            with pytest.raises(ValueError, match=r"bands_hz|band"):
                jnwb.partial_directed_coherence(
                    x, fs=200.0, bands_hz=bad_bands, n_surrogates=0, signal_class="lfp"
                )
        with pytest.raises(ValueError, match="trial_shuffle"):
            jnwb.partial_directed_coherence(
                x, fs=200.0, n_surrogates=5, surrogate_method="trial_shuffle", signal_class="lfp"
            )
        with pytest.raises(ValueError, match="signal_class"):
            jnwb.partial_directed_coherence(x, fs=200.0, n_surrogates=0, signal_class="spikes+lfp")
