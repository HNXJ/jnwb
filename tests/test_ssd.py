"""Tests for jnwb.ssd and SSDResult (Nikulin et al., 2011; Haufe et al., 2014)."""

from __future__ import annotations

import json
import warnings

import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

import jnwb
from jnwb import SSDResult, ssd


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(abs(np.dot(a, b)) / (np.linalg.norm(a) * np.linalg.norm(b)))


def _sim_rank1_ssd(
    n_ch: int = 8,
    n_times: int = 4000,
    fs: float = 250.0,
    f0_hz: float = 20.0,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    t = np.arange(n_times, dtype=np.float64) / fs
    s_true = np.cos(2.0 * np.pi * f0_hz * t) * (1.0 + 0.3 * np.sin(2.0 * np.pi * 0.5 * t))
    a_true = np.linspace(-1.0, 1.0, n_ch)
    a_true /= np.linalg.norm(a_true)
    # Strongly spatially correlated broadband noise mixes across channels so backward filter != forward pattern.
    mixer = rng.normal(size=(n_ch, n_ch))
    noise_cov_factor = mixer @ mixer.T + 0.5 * np.eye(n_ch)
    noise = noise_cov_factor @ rng.normal(scale=0.5, size=(n_ch, n_times))
    data = np.outer(a_true, s_true * 3.0) + noise
    return data, a_true, s_true


class TestAnalyticalOracles:
    def test_planted_rank1_recovers_pattern_source_and_eigen_identities(self) -> None:
        fs = 250.0
        data, a_true, s_true = _sim_rank1_ssd(n_ch=8, n_times=4000, fs=fs, f0_hz=20.0, seed=42)
        res = ssd(data, fs=fs, signal_band_hz=(18.0, 22.0), edge_trim_samples=100, signal_class="generic")

        assert isinstance(res, SSDResult)
        assert not res.is_degenerate
        assert res.eigenvalues[0] > 5.0 * res.eigenvalues[1]
        assert _cosine_sim(res.patterns[:, 0], a_true) > 0.99
        assert _cosine_sim(res.sources[0], s_true[100:-100]) > 0.95
        # Forward pattern matches true mixing topography better than raw backward filter.
        assert _cosine_sim(res.patterns[:, 0], a_true) > _cosine_sim(res.filters[:, 0], a_true)

        # Independent generalized eigenvalue identity check: W^T C_n W == I, W^T C_s W == diag(evals).
        sig_b = res.params["signal_band_hz"]
        noi_b = res.params["noise_band_hz"]
        stp_b = res.params["stop_band_hz"]
        X_c = data - np.mean(data, axis=1, keepdims=True)
        X_s = sosfiltfilt(butter(2, sig_b, btype="bandpass", fs=fs, output="sos"), X_c, axis=-1)[:, 100:-100]
        X_n = sosfiltfilt(
            butter(2, stp_b, btype="bandstop", fs=fs, output="sos"),
            sosfiltfilt(butter(2, noi_b, btype="bandpass", fs=fs, output="sos"), X_c, axis=-1),
            axis=-1,
        )[:, 100:-100]
        X_s -= np.mean(X_s, axis=1, keepdims=True)
        X_n -= np.mean(X_n, axis=1, keepdims=True)
        dof = float(X_s.shape[1] - 1)
        Cs = (X_s @ X_s.T) / dof
        Cn = (X_n @ X_n.T) / dof
        W = res.filters
        np.testing.assert_allclose(W.T @ Cn @ W, np.eye(res.n_components), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ Cs @ W, np.diag(res.eigenvalues), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ res.patterns, np.eye(res.n_components), rtol=1e-8, atol=1e-8)
        # Unit variance on flanking-noise projection (reg=0), Var(sources[j]) == eigenvalues[j].
        noise_proj = W.T @ X_n
        np.testing.assert_allclose(np.var(noise_proj, axis=1, ddof=1), np.ones(res.n_components), rtol=1e-8)
        np.testing.assert_allclose(np.var(res.sources, axis=1, ddof=1), res.eigenvalues, rtol=1e-8)

    def test_rank1_noisefree_no_pattern_roundoff_blowup(self) -> None:
        fs = 250.0
        n_ch, n_times = 6, 3000
        t = np.arange(n_times, dtype=np.float64) / fs
        a = np.linspace(-1.0, 1.0, n_ch)
        a /= np.linalg.norm(a)
        rng = np.random.default_rng(123)
        f_arr = np.fft.rfftfreq(n_times, 1.0 / fs)
        spec_n = np.zeros((n_ch, f_arr.size), dtype=np.complex128)
        mask_n = (f_arr >= 80.0) & (f_arr <= 115.0)
        spec_n[:, mask_n] = rng.normal(size=(n_ch, mask_n.sum())) + 1j * rng.normal(size=(n_ch, mask_n.sum()))
        noise_hi = np.fft.irfft(spec_n, n=n_times, axis=-1) * np.hanning(n_times)
        noise_hi /= np.std(noise_hi)
        data = np.outer(a, np.cos(2.0 * np.pi * 12.0 * t)) + 0.5 * noise_hi
        res = ssd(
            data,
            fs=fs,
            signal_band_hz=(10.0, 14.0),
            noise_band_hz=(6.0, 118.0),
            filter_order=4,
            edge_trim_samples=500,
            signal_class="generic",
        )
        assert not res.is_degenerate
        assert res.effective_rank == n_ch
        assert _cosine_sim(res.patterns[:, 0], a) > 0.9999
        assert res.eigenvalues[1] < 1e-12 * res.eigenvalues[0]
        # Trailing eigenvalues from eigh(S_red) roundoff must not produce blown-up patterns.
        assert np.all(res.patterns[:, 1:] == 0.0)

    def test_pure_out_of_band_signal_is_degenerate(self) -> None:
        fs = 250.0
        a = np.linspace(-1.0, 1.0, 4)
        # Sub-floor signal branch (max_diag_s <= 1e-24).
        t_sig = np.arange(5000, dtype=np.float64) / fs
        data_100hz = np.outer(a, np.sin(2.0 * np.pi * 100.0 * t_sig))
        r_sig = ssd(
            data_100hz,
            fs=fs,
            signal_band_hz=(10.0, 14.0),
            noise_band_hz=(6.0, 118.0),
            filter_order=4,
            edge_trim_samples=2000,
            signal_class="generic",
        )
        assert r_sig.is_degenerate is True
        assert r_sig.n_components == 0
        assert r_sig.effective_rank == 0

        # Sub-floor noise branch (max_ev_n <= 1e-24).
        alt = np.outer(a, (-1.0) ** np.arange(4000))
        r_noi = ssd(
            alt,
            fs=fs,
            signal_band_hz=(10.0, 14.0),
            noise_band_hz=(6.0, 118.0),
            filter_order=4,
            edge_trim_samples=1500,
            signal_class="generic",
        )
        assert r_noi.is_degenerate is True
        assert r_noi.n_components == 0
        assert r_noi.effective_rank == 0

    def test_two_planted_sources_spanned_by_top_two_patterns(self) -> None:
        fs = 250.0
        n_ch, n_times = 8, 5000
        rng = np.random.default_rng(7)
        t = np.arange(n_times, dtype=np.float64) / fs
        s1 = np.cos(2.0 * np.pi * 19.0 * t)
        s2 = np.cos(2.0 * np.pi * 21.0 * t + 0.7)
        a1 = np.array([1, 1, 1, 0, 0, 0, 0, 0], dtype=np.float64)
        a2 = np.array([0, 0, 0, 0, 0, 1, -1, 1], dtype=np.float64)
        a1 /= np.linalg.norm(a1)
        a2 /= np.linalg.norm(a2)
        data = np.outer(a1, 2.5 * s1) + np.outer(a2, 2.5 * s2) + rng.normal(scale=0.5, size=(n_ch, n_times))

        res = ssd(data, fs=fs, signal_band_hz=(17.0, 23.0), n_components=2, signal_class="generic")
        assert res.eigenvalues[0] > 3.0 * 1.0
        assert res.eigenvalues[1] > 3.0 * 1.0
        Q, _ = np.linalg.qr(res.patterns)
        for a_vec in (a1, a2):
            proj_norm = float(np.linalg.norm(Q.T @ a_vec))
            assert proj_norm > 0.97

    def test_pure_isotropic_white_noise_null(self) -> None:
        fs = 250.0
        data = np.random.default_rng(19).normal(size=(6, 4000))
        res = ssd(
            data,
            fs=fs,
            signal_band_hz=(18.0, 22.0),
            noise_band_hz=(12.0, 28.0),
            noise_gap_hz=1.0,
            signal_class="generic",
        )
        # Bandwidth ratio: 4 Hz / (16 - 6 Hz) = 0.4; no huge spurious peak.
        assert res.eigenvalues[0] < 1.2
        assert res.eigenvalues[0] / res.eigenvalues[-1] < 2.5

        # Default noise_band_hz=None near DC and on white noise resolves cleanly inside (0, fs/2).
        r_def = ssd(data, fs=fs, signal_band_hz=(18.0, 22.0), signal_class="generic")
        assert not r_def.is_degenerate
        assert np.all(np.isfinite(r_def.eigenvalues))
        assert r_def.eigenvalues[0] < 3.0
        r_low = ssd(data, fs=fs, signal_band_hz=(0.5, 2.0), noise_gap_hz=0.2, signal_class="generic")
        assert 0.0 < r_low.params["noise_band_hz"][0] < r_low.params["stop_band_hz"][0]
        assert r_low.params["stop_band_hz"][1] < r_low.params["noise_band_hz"][1] < fs / 2.0


class TestRankRegularizationAndInvariants:
    def test_car_and_duplicate_channel_rank_deficiency(self) -> None:
        fs = 250.0
        data, a_true, _ = _sim_rank1_ssd(n_ch=8, n_times=3000, fs=fs, seed=11)
        car = data - np.mean(data, axis=0, keepdims=True)
        r_car = ssd(car, fs=fs, signal_band_hz=(18.0, 22.0), n_components=8, signal_class="generic")
        assert r_car.effective_rank == 7
        assert r_car.n_components == 7
        assert not r_car.is_degenerate
        assert np.all(np.isfinite(r_car.patterns))
        assert np.all(np.isfinite(r_car.sources))
        np.testing.assert_allclose(np.sum(r_car.patterns, axis=0), np.zeros(7), atol=1e-10)

        dup = data.copy()
        dup[-1] = dup[0]
        r_dup = ssd(dup, fs=fs, signal_band_hz=(18.0, 22.0), signal_class="generic")
        assert r_dup.effective_rank == 7
        assert _cosine_sim(r_dup.patterns[:, 0], np.r_[a_true[:-1], a_true[0]]) > 0.98
        np.testing.assert_allclose(r_dup.patterns[0], r_dup.patterns[-1], rtol=1e-10, atol=1e-10)

    @pytest.mark.parametrize("reg", [0.1, 1.0])
    def test_3d_multitrial_shrinkage_and_edge_trim(self, reg: float) -> None:
        fs = 250.0
        trials = np.stack([_sim_rank1_ssd(n_ch=6, n_times=800, fs=fs, seed=s)[0] for s in range(4)], axis=0)
        res = ssd(
            trials,
            fs=fs,
            signal_band_hz=(18.0, 22.0),
            n_components=2,
            reg=reg,
            edge_trim_samples=50,
            signal_class="generic",
        )
        assert res.sources.shape == (4, 2, 700)
        assert res.broadband_sources.shape == (4, 2, 700)
        assert res.filters.shape == (6, 2)
        assert res.patterns.shape == (6, 2)
        assert np.all(np.isfinite(res.sources))

        # Exact regularized generalized eigenvalue and Haufe biorthogonality identities.
        X_c = trials - np.mean(trials, axis=-1, keepdims=True)
        X_s = sosfiltfilt(butter(2, res.params["signal_band_hz"], btype="bandpass", fs=fs, output="sos"), X_c, axis=-1)[
            :, :, 50:-50
        ]
        X_n = sosfiltfilt(
            butter(2, res.params["stop_band_hz"], btype="bandstop", fs=fs, output="sos"),
            sosfiltfilt(butter(2, res.params["noise_band_hz"], btype="bandpass", fs=fs, output="sos"), X_c, axis=-1),
            axis=-1,
        )[:, :, 50:-50]
        Xs_2d = X_s.transpose(1, 0, 2).reshape(6, -1)
        Xn_2d = X_n.transpose(1, 0, 2).reshape(6, -1)
        Xs_2d -= np.mean(Xs_2d, axis=1, keepdims=True)
        Xn_2d -= np.mean(Xn_2d, axis=1, keepdims=True)
        dof = float(Xs_2d.shape[1] - 1)
        Cs = (Xs_2d @ Xs_2d.T) / dof
        Cn = (Xn_2d @ Xn_2d.T) / dof
        Cn_reg = (1.0 - reg) * Cn + reg * (np.trace(Cn) / 6.0) * np.eye(6)
        W = res.filters
        np.testing.assert_allclose(W.T @ Cn_reg @ W, np.eye(2), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ Cs @ W, np.diag(res.eigenvalues), rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(W.T @ res.patterns, np.eye(2), rtol=1e-8, atol=1e-8)

        # n_eval == 2 boundary via edge_trim_samples.
        r_min = ssd(trials, fs=fs, signal_band_hz=(18.0, 22.0), edge_trim_samples=399, signal_class="generic")
        assert r_min.sources.shape[-1] == 2

    @pytest.mark.parametrize("scale", [1e-200, 1e200, 1.5e308, -1.5e308])
    def test_extreme_scale_invariance_without_warnings(self, scale: float) -> None:
        fs = 250.0
        base, _, _ = _sim_rank1_ssd(n_ch=6, n_times=1500, fs=fs, seed=5)
        base = base / np.max(np.abs(base))
        ref = ssd(base, fs=fs, signal_band_hz=(18.0, 22.0), n_components=2, signal_class="generic")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            scaled = ssd(base * scale, fs=fs, signal_band_hz=(18.0, 22.0), n_components=2, signal_class="generic")
        runtime = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert not runtime, f"unexpected RuntimeWarning at scale={scale}: {[str(w.message) for w in runtime]}"

        np.testing.assert_allclose(scaled.eigenvalues, ref.eigenvalues, rtol=1e-10, atol=1e-12)
        # Global sign flip on negative scale negates sources only if anchor flipped; compare absolute correlation.
        for j in range(2):
            assert _cosine_sim(scaled.sources[j], ref.sources[j]) > 1.0 - 1e-10
        assert not np.any(np.isnan(scaled.filters))
        assert not np.any(np.isnan(scaled.patterns))
        if abs(scale) in (1e-200, 1e200):
            assert np.all(np.isfinite(scaled.filters))
            assert np.all(np.isfinite(scaled.patterns))
            np.testing.assert_allclose(np.abs(scaled.filters * scale), np.abs(ref.filters), rtol=1e-10, atol=1e-12)
            np.testing.assert_allclose(np.abs(scaled.patterns / scale), np.abs(ref.patterns), rtol=1e-10, atol=1e-12)

    def test_mixed_huge_dc_constant_channel_and_degenerate_inputs(self) -> None:
        fs = 250.0
        base, a_true, _ = _sim_rank1_ssd(n_ch=6, n_times=1500, fs=fs, seed=9)
        mixed = base.copy()
        mixed[0] = 1e200
        res = ssd(mixed, fs=fs, signal_band_hz=(18.0, 22.0), signal_class="generic")
        assert not res.is_degenerate
        assert res.effective_rank == 5
        assert np.all(np.isfinite(res.sources))
        assert res.patterns[0, 0] == 0.0
        assert res.filters[0, 0] == 0.0
        assert _cosine_sim(res.patterns[1:, 0], a_true[1:]) > 0.98

        # 3-D mixed-scale: trial 0 constant 1e200, trial 1 active.
        t3 = np.stack([np.full_like(base, 1e200), base], axis=0)
        r3 = ssd(t3, fs=fs, signal_band_hz=(18.0, 22.0), signal_class="generic")
        assert not r3.is_degenerate
        assert np.all(np.isfinite(r3.sources))
        assert _cosine_sim(r3.patterns[:, 0], a_true) > 0.98

        for flat in (np.zeros((4, 200)), np.full((4, 200), 0.3)):
            r_flat = ssd(flat, fs=fs, signal_band_hz=(18.0, 22.0), signal_class="generic")
            assert r_flat.is_degenerate is True
            assert r_flat.n_components == 0
            assert r_flat.effective_rank == 0

    def test_mapping_access_and_json_roundtrip(self) -> None:
        fs = 250.0
        data, _, _ = _sim_rank1_ssd(n_ch=4, n_times=600, fs=fs, seed=3)
        res = ssd(data, fs=fs, signal_band_hz=(18.0, 22.0), n_components=2, signal_class="generic")
        assert res["n_components"] == 2
        assert "eigenvalues" in res
        assert res.get("missing_field", "fallback") == "fallback"
        with pytest.raises(KeyError):
            _ = res["missing_field"]
        decoded = json.loads(json.dumps(res.to_dict()))
        assert decoded["n_channels"] == 4
        assert decoded["n_components"] == 2
        assert jnwb.ssd is ssd
        assert jnwb.SSDResult is SSDResult


class TestInvalidInputs:
    def test_invalid_inputs_raise(self) -> None:
        valid = np.random.default_rng(0).normal(size=(4, 200))
        with pytest.raises(ValueError, match="boolean"):
            ssd(np.zeros((4, 200), dtype=bool), fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="real numeric"):
            ssd(valid + 1j * valid, fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="masked"):
            ssd(np.ma.array(valid), fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        bad_nan = valid.copy()
        bad_nan[0, 5] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            ssd(bad_nan, fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="2-D.*3-D"):
            ssd(np.zeros(200), fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="at least 2 channels"):
            ssd(np.zeros((1, 200)), fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="at least 16"):
            ssd(np.zeros((4, 15)), fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="fs"):
            ssd(valid, fs=0.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="signal_band_hz"):
            ssd(valid, fs=250.0, signal_band_hz={18.0, 22.0}, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="signal_band_hz"):
            ssd(valid, fs=250.0, signal_band_hz=(22.0, 18.0), signal_class="generic")
        with pytest.raises(ValueError, match="noise_gap_hz"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), noise_gap_hz=-1.0, signal_class="generic")
        with pytest.raises(ValueError, match="noise_band_hz"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), noise_band_hz=(18.0, 30.0), signal_class="generic")
        with pytest.raises(ValueError, match="filter_order"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), filter_order=0, signal_class="generic")
        with pytest.raises(ValueError, match="n_components"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), n_components=5, signal_class="generic")
        with pytest.raises(ValueError, match="rank_tol"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), rank_tol=0.0, signal_class="generic")
        with pytest.raises(ValueError, match="reg"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), reg=1.5, signal_class="generic")
        with pytest.raises(ValueError, match="edge_trim_samples"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), edge_trim_samples=100, signal_class="generic")
        with pytest.raises(ValueError, match="too short"):
            ssd(valid[:, :16], fs=250.0, signal_band_hz=(18.0, 22.0), filter_order=8, signal_class="generic")
        with pytest.raises(ValueError):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="not_a_class")
        with pytest.raises(ValueError, match="boolean"):
            ssd([[True, False] * 10, [False, True] * 10], fs=250.0, signal_band_hz=(18.0, 22.0), signal_class="generic")
        with pytest.raises(ValueError, match="filter_order"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), filter_order=2.0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="n_components"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), n_components=2.0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="edge_trim_samples"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), edge_trim_samples=1.0, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="reg"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), reg=-0.1, signal_class="generic")
        with pytest.raises(ValueError, match="rank_tol"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0), rank_tol=1.0, signal_class="generic")
        with pytest.warns(FutureWarning, match="signal_class"):
            ssd(valid, fs=250.0, signal_band_hz=(18.0, 22.0))
