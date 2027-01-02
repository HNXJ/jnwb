"""Tests for jnwb.laminar.kernel_csd (1-D kCSD; Potworowski et al., 2012)."""

from __future__ import annotations

import json

import numpy as np
import pytest
from scipy.integrate import quad

import jnwb
from jnwb.laminar import KernelCSDResult, kernel_csd
from jnwb.laminar._kcsd import _build_forward_potential_matrix
from jnwb.spectral import current_source_density_1d


class _FakeDF:
    columns = ()
    iloc = None

    def to_numpy(self):
        return np.zeros((4, 2))


def _forward_gaussian_csd(
    z_um: np.ndarray,
    centers_um: list[float],
    amps: list[float],
    widths_um: list[float],
    sigma: float,
    radius_um: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate exact potential and true CSD for a sum of cylindrical Gaussian sources."""
    z_m = z_um * 1e-6
    r_m = radius_um * 1e-6
    pot = np.zeros_like(z_m, dtype=np.float64)
    csd = np.zeros_like(z_m, dtype=np.float64)
    for c_um, a, w_um in zip(centers_um, amps, widths_um):
        c_m = c_um * 1e-6
        w_m = w_um * 1e-6
        csd += a * np.exp(-0.5 * ((z_m - c_m) / w_m) ** 2)
        b = _build_forward_potential_matrix(z_m, np.array([c_m]), w_m, r_m, sigma)[:, 0]
        pot += a * b
    return pot, csd


class TestAnalyticalForwardRecovery:
    def test_gaussian_sink_and_dipole_recovery_with_edges(self):
        z_um = np.arange(0, 24, dtype=np.float64) * 100.0
        sigma = 0.3
        radius_um = 500.0
        # Plant a laminar dipole: negative sink at 800 um, positive source at 1300 um
        pot, csd_true = _forward_gaussian_csd(
            z_um, [800.0, 1300.0], [-1.0, 0.8], [180.0, 180.0], sigma, radius_um
        )
        res = kernel_csd(
            pot,
            z_um,
            conductivity_s_per_m=sigma,
            source_radius_um=radius_um,
            signal_class="lfp",
        )
        assert isinstance(res, KernelCSDResult)
        assert res.csd.shape == z_um.shape
        assert res.reconstructed_potentials.shape == z_um.shape
        assert res.is_degenerate is False
        assert res.cv_r2 > 0.999

        ss_res = float(np.sum((res.csd - csd_true) ** 2))
        ss_tot = float(np.sum((csd_true - np.mean(csd_true)) ** 2))
        assert 1.0 - ss_res / ss_tot > 0.99

        # Sink is negative, source is positive, and localized within < 100 um
        sink_depth = float(z_um[int(np.argmin(res.csd))])
        src_depth = float(z_um[int(np.argmax(res.csd))])
        assert abs(sink_depth - 800.0) <= 50.0
        assert abs(src_depth - 1300.0) <= 50.0
        assert float(np.min(res.csd)) < 0.0
        assert float(np.max(res.csd)) > 0.0

        # Edge recovery: plant sink near z=100 um where standard 3-point CSD loses row 0
        pot_edge, csd_edge = _forward_gaussian_csd(
            z_um, [100.0], [-1.0], [160.0], sigma, radius_um
        )
        r_edge = kernel_csd(
            pot_edge, z_um, conductivity_s_per_m=sigma, source_radius_um=radius_um, signal_class="lfp"
        )
        assert int(np.argmin(r_edge.csd)) == 1
        assert abs(float(r_edge.csd[0] - csd_edge[0])) < 0.20

    def test_large_radius_limit_matches_standard_1d_csd(self):
        pitch_um = 50.0
        sigma = 0.3
        z_um = np.arange(0, 41, dtype=np.float64) * pitch_um
        # Smooth localized Gaussian potential -> exact second derivative.
        # Choose R = 10 mm (40x source width) with small reg_lambda relative to the
        # constant-potential Gram mode lambda_max(K) ~ R^2.
        pot = -1e-4 * np.exp(-0.5 * ((z_um - 1000.0) / 250.0) ** 2)
        csd_std = current_source_density_1d(pot[:, None], pitch_um=pitch_um, conductivity_s_per_m=sigma)[:, 0]
        res = kernel_csd(
            pot,
            z_um,
            conductivity_s_per_m=sigma,
            source_radius_um=10000.0,
            basis_width_um=100.0,
            reg_lambda=1e-12,
            signal_class="lfp",
        )
        interior = slice(4, -4)
        corr = float(np.corrcoef(res.csd[interior], csd_std[3:-3])[0, 1])
        assert corr > 0.999
        # Magnitudes agree closely in the wide-radius 1-D limit
        ratio = float(np.min(res.csd[interior]) / np.min(csd_std[3:-3]))
        assert 0.95 < ratio < 1.05

    @pytest.mark.parametrize("r_over_h", [1e-3, 1e-2, 1e-1, 1.0, 10.0])
    def test_forward_potential_matches_independent_scipy_quad(self, r_over_h: float):
        h_m = 200e-6
        r_m = r_over_h * h_m
        sigma = 0.3
        s_m = np.array([500e-6])
        z_m = np.array([200e-6, 500e-6, 550e-6, 900e-6])
        b_mat = _build_forward_potential_matrix(z_m, s_m, h_m, r_m, sigma)[:, 0]

        def integrand(zp: float, zi: float) -> float:
            dz = zi - zp
            green = (np.sqrt(dz * dz + r_m * r_m) - abs(dz)) if r_over_h >= 0.5 else (
                (r_m * r_m) / (np.sqrt(dz * dz + r_m * r_m) + abs(dz))
            )
            return green * np.exp(-0.5 * ((zp - s_m[0]) / h_m) ** 2)

        a = float(s_m[0] - 8.0 * h_m)
        b = float(s_m[0] + 8.0 * h_m)
        for i, zi in enumerate(z_m):
            pts = [float(zi)] if a < zi < b else None
            val, _ = quad(integrand, a, b, args=(float(zi),), points=pts, epsabs=0.0, epsrel=1e-11, limit=200)
            expected = (0.5 / sigma) * val
            assert b_mat[i] == pytest.approx(expected, rel=1e-9, abs=1e-18)


class TestBadChannelsNonUniformAndLOOCV:
    def test_masked_bad_gap_reconstructs_across_nans(self):
        z_um = np.arange(0, 24, dtype=np.float64) * 100.0
        sigma = 0.3
        radius_um = 500.0
        pot, csd_true = _forward_gaussian_csd(
            z_um, [900.0], [-1.0], [220.0], sigma, radius_um
        )
        bad_mask = np.zeros(z_um.size, dtype=bool)
        bad_mask[[8, 9]] = True
        pot_with_nans = pot.copy()
        pot_with_nans[bad_mask] = np.nan

        res = kernel_csd(
            pot_with_nans,
            z_um,
            conductivity_s_per_m=sigma,
            source_radius_um=radius_um,
            bad_channel_mask=bad_mask,
            signal_class="lfp",
        )
        assert res.n_good_channels == 22
        assert res.csd.shape == z_um.shape
        assert np.all(np.isfinite(res.csd))
        assert np.all(np.isfinite(res.reconstructed_potentials))
        assert abs(float(z_um[int(np.argmin(res.csd))]) - 900.0) <= 100.0
        assert float(np.corrcoef(res.csd, csd_true)[0, 1]) > 0.99

        # Unmasked NaN must raise ValueError
        with pytest.raises(ValueError, match="non-finite"):
            kernel_csd(pot_with_nans, z_um, conductivity_s_per_m=sigma, signal_class="lfp")

    def test_nonuniform_spacing_and_row_permutation_invariance(self):
        rng = np.random.default_rng(13)
        z_um = np.array(
            [0.0, 80.0, 190.0, 280.0, 410.0, 500.0, 620.0, 740.0, 860.0, 990.0, 1120.0, 1260.0]
        )
        eval_um = np.linspace(0.0, 1260.0, 26)
        pot, _ = _forward_gaussian_csd(z_um, [600.0], [-1.0], [200.0], 0.3, 500.0)
        r_ord = kernel_csd(
            pot, z_um, conductivity_s_per_m=0.3, eval_positions_um=eval_um, signal_class="lfp"
        )
        perm = rng.permutation(z_um.size)
        r_perm = kernel_csd(
            pot[perm],
            z_um[perm],
            conductivity_s_per_m=0.3,
            eval_positions_um=eval_um,
            signal_class="lfp",
        )
        assert np.allclose(r_perm.csd, r_ord.csd, rtol=1e-9, atol=1e-9)
        assert np.allclose(
            r_perm.reconstructed_potentials, r_ord.reconstructed_potentials, rtol=1e-9, atol=1e-9
        )
        assert r_perm.selected_lambda == pytest.approx(r_ord.selected_lambda, rel=1e-12)
        assert r_ord.csd.shape == eval_um.shape
        assert abs(float(eval_um[int(np.argmin(r_ord.csd))]) - 600.0) <= 60.0

        # Adding a distant eval_positions_um point must NOT alter fitted CSD at original depths
        eval_ext = np.concatenate([z_um, [5000.0]])
        r_base = kernel_csd(pot, z_um, conductivity_s_per_m=0.3, signal_class="lfp")
        r_ext = kernel_csd(
            pot, z_um, conductivity_s_per_m=0.3, eval_positions_um=eval_ext, signal_class="lfp"
        )
        assert np.allclose(r_ext.csd[:-1], r_base.csd, rtol=1e-12, atol=1e-12)
        assert r_ext.selected_lambda == pytest.approx(r_base.selected_lambda, rel=1e-12)
        assert r_ext.cv_r2 == pytest.approx(r_base.cv_r2, rel=1e-12)

    def test_exact_analytical_loo_cv_matches_bruteforce_and_denoises(self):
        z_um = np.arange(0, 12, dtype=np.float64) * 100.0
        sigma = 0.3
        radius_um = 500.0
        width_um = 200.0
        n_basis = 80
        pot, csd_true = _forward_gaussian_csd(z_um, [500.0], [-1.0], [width_um], sigma, radius_um)
        rng = np.random.default_rng(7)
        pot_noisy = pot + 0.05 * float(np.max(np.abs(pot))) * rng.standard_normal(z_um.size)
        grid = np.array([1e-6, 1e-4, 1e-2, 1e-1])

        res = kernel_csd(
            pot_noisy,
            z_um,
            conductivity_s_per_m=sigma,
            source_radius_um=radius_um,
            basis_width_um=width_um,
            n_basis=n_basis,
            lambda_grid=grid,
            signal_class="lfp",
        )

        # Brute-force leave-one-electrode-out refit using the exact same K matrix
        z_m = z_um * 1e-6
        h_m = width_um * 1e-6
        r_m = radius_um * 1e-6
        s_m = np.linspace(z_m.min() - 3.0 * h_m, z_m.max() + 3.0 * h_m, n_basis)
        b_all = _build_forward_potential_matrix(z_m, s_m, h_m, r_m, sigma)
        k_all = (b_all @ b_all.T) / float(n_basis)
        k_all = 0.5 * (k_all + k_all.T)
        k_scale = float(np.linalg.eigvalsh(k_all)[-1])

        for idx, lam in enumerate(grid):
            errs = []
            for i in range(z_um.size):
                keep = np.arange(z_um.size) != i
                k_sub = k_all[np.ix_(keep, keep)] + lam * k_scale * np.eye(z_um.size - 1)
                alpha_sub = np.linalg.solve(k_sub, pot_noisy[keep])
                pred_i = float(k_all[i, keep] @ alpha_sub)
                errs.append(pred_i - float(pot_noisy[i]))
            brute_mse = float(np.mean(np.square(errs)))
            assert res.cv_errors[idx] == pytest.approx(brute_mse, rel=1e-10, abs=1e-15)

        # Denoising: LOO-CV beats severely under-regularized reg_lambda=1e-8
        r_under = kernel_csd(
            pot_noisy,
            z_um,
            conductivity_s_per_m=sigma,
            source_radius_um=radius_um,
            basis_width_um=width_um,
            n_basis=n_basis,
            reg_lambda=1e-8,
            signal_class="lfp",
        )
        mse_cv = float(np.mean((res.csd - csd_true) ** 2))
        mse_under = float(np.mean((r_under.csd - csd_true) ** 2))
        assert res.selected_lambda > 1e-6
        assert mse_cv < mse_under


class TestScalingDegeneracyAndValidation:
    @pytest.mark.parametrize("scale", [1e-200, 1e200])
    def test_linearity_conductivity_scaling_and_extreme_magnitudes(self, scale: float):
        z_um = np.arange(0, 14, dtype=np.float64) * 100.0
        pot, _ = _forward_gaussian_csd(z_um, [600.0], [-1.0], [200.0], 0.3, 500.0)
        r_ref = kernel_csd(pot, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="lfp")
        r_v = kernel_csd(
            pot * scale, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="lfp"
        )
        assert np.allclose(r_v.csd, r_ref.csd * scale, rtol=1e-12)
        assert np.allclose(
            r_v.reconstructed_potentials, r_ref.reconstructed_potentials * scale, rtol=1e-12
        )
        assert r_v.cv_r2 == pytest.approx(r_ref.cv_r2, rel=1e-12)

        r_sig = kernel_csd(pot, z_um, conductivity_s_per_m=0.9, reg_lambda=1e-3, signal_class="lfp")
        assert np.allclose(r_sig.csd, r_ref.csd * 3.0, rtol=1e-12)
        assert np.allclose(r_sig.reconstructed_potentials, r_ref.reconstructed_potentials, rtol=1e-12)

        # +-1.5e308 potential stays finite in cv_r2 without crashing
        pot_big = np.where(np.arange(z_um.size) % 2 == 0, 1.5e308, -1.5e308)
        r_big = kernel_csd(
            pot_big, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-2, signal_class="generic"
        )
        assert np.isfinite(r_big.cv_r2)

    def test_mixed_scale_2d_extreme_sigma_constant_and_subnormal_guards(self):
        z_um = np.arange(0, 12, dtype=np.float64) * 100.0
        pot, _ = _forward_gaussian_csd(z_um, [500.0], [-1.0], [200.0], 0.3, 500.0)
        # Mixed-scale 2-D columns (>400 decades apart) + zero column: none underflows
        r_ref = kernel_csd(pot, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="lfp")
        mat = np.column_stack([pot * 1e200, pot * 1e-200, np.zeros_like(pot)])
        r_mix = kernel_csd(mat, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="lfp")
        assert np.allclose(r_mix.csd[:, 0], r_ref.csd * 1e200, rtol=1e-12)
        assert np.allclose(r_mix.csd[:, 1], r_ref.csd * 1e-200, rtol=1e-12)
        assert np.all(r_mix.csd[:, 2] == 0.0)

        # Extreme conductivity sigma=1e200 scales linearly without underflowing K
        r_hi_sig = kernel_csd(
            pot, z_um, conductivity_s_per_m=1e200, reg_lambda=1e-3, signal_class="generic"
        )
        assert np.all(np.isfinite(r_hi_sig.csd))
        assert np.allclose(r_hi_sig.csd, r_ref.csd * (1e200 / 0.3), rtol=1e-12)

        # Constant nonzero potential (0.3) -> cv_r2 is NaN, is_degenerate=False
        r_const = kernel_csd(
            np.full(12, 0.3), z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="generic"
        )
        assert r_const.is_degenerate is False
        assert np.isnan(r_const.cv_r2)

        # Rank-deficient K (n_channels=14 > n_basis=10) with subnormal lambda_grid:
        # overflowing candidate records NaN (never 0.0) and is skipped; all-bad raises ValueError.
        z_rd = np.arange(0, 14, dtype=np.float64) * 100.0
        pot_rd, _ = _forward_gaussian_csd(z_rd, [600.0], [-1.0], [250.0], 0.3, 500.0)
        r_sub = kernel_csd(
            pot_rd,
            z_rd,
            conductivity_s_per_m=0.3,
            basis_width_um=250.0,
            n_basis=10,
            lambda_grid=[1e-320, 1e-3],
            signal_class="lfp",
        )
        assert r_sub.selected_lambda == pytest.approx(1e-3)
        assert np.isnan(r_sub.cv_errors[0])
        assert np.isfinite(r_sub.cv_errors[1])
        with pytest.raises(ValueError, match="non-finite"):
            kernel_csd(
                pot_rd,
                z_rd,
                conductivity_s_per_m=0.3,
                basis_width_um=250.0,
                n_basis=10,
                lambda_grid=[1e-320],
                signal_class="lfp",
            )

        # Tiny basis_width_um with n_basis=10 triggers aliasing RuntimeWarning
        with pytest.warns(RuntimeWarning, match="aliasing"):
            kernel_csd(
                pot,
                z_um,
                conductivity_s_per_m=0.3,
                basis_width_um=20.0,
                n_basis=10,
                reg_lambda=1e-3,
                signal_class="lfp",
            )

        # Masked +-inf rows are allowed while non-finite positions/eval/lambda_grid raise
        bad_mask = np.zeros(12, dtype=bool)
        bad_mask[[4, 5]] = True
        pot_inf = pot.copy()
        pot_inf[4] = np.inf
        pot_inf[5] = -np.inf
        r_inf = kernel_csd(
            pot_inf, z_um, conductivity_s_per_m=0.3, bad_channel_mask=bad_mask, signal_class="lfp"
        )
        assert np.all(np.isfinite(r_inf.csd))
        with pytest.raises(ValueError):
            z_bad = z_um.copy()
            z_bad[0] = np.nan
            kernel_csd(pot, z_bad, conductivity_s_per_m=0.3, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(
                pot, z_um, conductivity_s_per_m=0.3, eval_positions_um=[np.inf], signal_class="lfp"
            )
        with pytest.raises(ValueError):
            kernel_csd(
                pot, z_um, conductivity_s_per_m=0.3, lambda_grid=[np.nan, 1e-2], signal_class="lfp"
            )

    def test_1d_2d_parity_zero_degenerate_and_serialization(self):
        z_um = np.arange(0, 12, dtype=np.float64) * 100.0
        pot, _ = _forward_gaussian_csd(z_um, [500.0], [-1.0], [200.0], 0.3, 500.0)
        pot_2d = np.column_stack([pot, 2.0 * pot, -0.5 * pot])
        r_1d = kernel_csd(pot, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="lfp")
        r_2d = kernel_csd(pot_2d, z_um, conductivity_s_per_m=0.3, reg_lambda=1e-3, signal_class="lfp")
        assert r_2d.csd.shape == (12, 3)
        assert np.allclose(r_2d.csd[:, 0], r_1d.csd, rtol=1e-12)
        assert np.allclose(r_2d.csd[:, 1], 2.0 * r_1d.csd, rtol=1e-12)
        assert np.allclose(r_2d.csd[:, 2], -0.5 * r_1d.csd, rtol=1e-12)

        # All-zero degenerate potentials
        r_zero = kernel_csd(
            np.zeros_like(pot), z_um, conductivity_s_per_m=0.3, signal_class="generic"
        )
        assert r_zero.is_degenerate is True
        assert np.all(r_zero.csd == 0.0)
        assert np.isnan(r_zero.cv_r2)
        assert json.loads(json.dumps(r_zero.to_dict()))["is_degenerate"] is True

        # Dict access & top-level export
        assert r_1d["selected_lambda"] == r_1d.selected_lambda
        assert r_1d.cv_errors is None and r_1d.lambda_grid is None
        payload = json.dumps(r_1d.to_dict())
        assert '"conductivity_s_per_m": 0.3' in payload
        assert hasattr(jnwb, "kernel_csd")
        assert hasattr(jnwb, "KernelCSDResult")

    @pytest.mark.parametrize(
        "bad_pot",
        [
            "bad",
            {"a": [1, 2, 3]},
            _FakeDF(),
            np.ma.masked_array(np.ones(6), mask=[True] + [False] * 5),
            np.ones(6, dtype=bool),
            np.ones(6, dtype=np.complex128),
            np.zeros((2, 2, 2)),
            np.zeros(2),
            np.zeros((4, 0)),
            np.array([1.0, 2.0, np.nan, 4.0]),
            np.array([1.0, 2.0, np.inf, 4.0]),
        ],
    )
    def test_invalid_potentials_rejected(self, bad_pot):
        z = np.arange(len(bad_pot) if hasattr(bad_pot, "__len__") and not isinstance(bad_pot, (str, dict)) else 6, dtype=np.float64) * 100.0
        with pytest.raises(ValueError):
            kernel_csd(bad_pot, z, conductivity_s_per_m=0.3, signal_class="generic")

    def test_invalid_parameters_rejected(self):
        z = np.arange(8, dtype=np.float64) * 100.0
        v = np.sin(z / 200.0)
        with pytest.raises(ValueError):
            kernel_csd(v, z[:-1], conductivity_s_per_m=0.3, signal_class="lfp")
        with pytest.raises(ValueError):
            z_dup = z.copy()
            z_dup[3] = z_dup[2]
            kernel_csd(v, z_dup, conductivity_s_per_m=0.3, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.0, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, source_radius_um=-1.0, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, basis_width_um=0.0, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, n_basis=5, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, n_basis=True, signal_class="lfp")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            kernel_csd(
                v, z, conductivity_s_per_m=0.3, reg_lambda=1e-3, lambda_grid=[1e-3], signal_class="lfp"
            )
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, reg_lambda=0.0, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, lambda_grid=[0.0, 1e-2], signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(
                v, z, conductivity_s_per_m=0.3, bad_channel_mask=np.ones(8, dtype=int), signal_class="lfp"
            )
        with pytest.raises(ValueError):
            mask = np.ones(8, dtype=bool)
            mask[:2] = False
            kernel_csd(v, z, conductivity_s_per_m=0.3, bad_channel_mask=mask, signal_class="lfp")
        with pytest.raises(ValueError):
            kernel_csd(v, z, conductivity_s_per_m=0.3, signal_class="bogus")
