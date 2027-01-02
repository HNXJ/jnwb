"""Tests for :func:`jnwb.connectivity.gaussian_copula_mi`."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from jnwb import GaussianCopulaMIResult, gaussian_copula_mi


def test_bivariate_and_multivariate_gaussian_analytical_oracles() -> None:
    rng = np.random.default_rng(101)
    n = 4000
    rho = 0.7
    cov_2d = np.array([[1.0, rho], [rho, 1.0]])
    xy = rng.multivariate_normal(np.zeros(2), cov_2d, size=n)
    x, y = xy[:, 0], xy[:, 1]
    expected_biv = -0.5 * math.log2(1.0 - rho**2)

    res = gaussian_copula_mi(
        x, y, n_surrogates=0, signal_class=("lfp", "lfp")
    )
    assert isinstance(res, GaussianCopulaMIResult)
    assert res.mi_bits == pytest.approx(expected_biv, abs=0.04)
    assert res.y_type == "continuous"
    assert res.n_features_x == 1
    assert res.n_features_y == 1
    assert res.n_features_z == 0
    assert res.n_classes is None
    assert res.unconditional_mi_bits is None
    assert res.interaction_information_bits is None
    assert res.p_value is None
    assert not res.is_degenerate

    # Multivariate block-determinant oracle: I(X; Y) = 0.5 * log2(|Sx||Sy| / |Sxy|)
    cov_mv = np.array(
        [
            [1.0, 0.3, 0.5, 0.1],
            [0.3, 1.0, 0.1, 0.6],
            [0.5, 0.1, 1.0, 0.2],
            [0.1, 0.6, 0.2, 1.0],
        ]
    )
    mv = rng.multivariate_normal(np.zeros(4), cov_mv, size=n)
    _, ld_x = np.linalg.slogdet(cov_mv[:2, :2])
    _, ld_y = np.linalg.slogdet(cov_mv[2:, 2:])
    _, ld_xy = np.linalg.slogdet(cov_mv)
    expected_mv = 0.5 * (ld_x + ld_y - ld_xy) / math.log(2.0)

    res_mv = gaussian_copula_mi(
        mv[:, :2], mv[:, 2:], n_surrogates=0, signal_class=("generic", "generic")
    )
    assert res_mv.mi_bits == pytest.approx(expected_mv, abs=0.06)


def test_exact_monotonic_invariance() -> None:
    rng = np.random.default_rng(7)
    x = rng.normal(size=(200, 2))
    y = 0.8 * x + 0.4 * rng.normal(size=(200, 2))
    r_base = gaussian_copula_mi(x, y, n_surrogates=0, signal_class="generic")
    r_exp = gaussian_copula_mi(
        x, np.exp(y * 0.5), n_surrogates=0, signal_class="generic"
    )
    r_cube = gaussian_copula_mi(
        x**3, np.sinh(y), n_surrogates=0, signal_class="generic"
    )
    assert r_exp.mi_bits == pytest.approx(r_base.mi_bits, rel=1e-13, abs=1e-13)
    assert r_cube.mi_bits == pytest.approx(r_base.mi_bits, rel=1e-13, abs=1e-13)


def test_bias_correction_null_calibration() -> None:
    rng = np.random.default_rng(2027)
    raw_vals = []
    corr_vals = []
    for _ in range(100):
        x = rng.normal(size=(40, 3))
        y = rng.normal(size=(40, 3))
        r = gaussian_copula_mi(
            x, y, bias_correct=True, n_surrogates=0, signal_class="generic"
        )
        raw_vals.append(r.mi_uncorrected_bits)
        corr_vals.append(r.mi_bits)
    assert float(np.mean(raw_vals)) > 0.10
    assert abs(float(np.mean(corr_vals))) < 0.03


def test_confounder_redundancy_and_synergy_controls() -> None:
    rng = np.random.default_rng(42)
    n = 1500
    # Confounder Z -> X and Z -> Y (conditionally independent X _|_ Y | Z)
    z = rng.normal(size=(n, 1))
    x_conf = 1.5 * z + 0.5 * rng.normal(size=(n, 1))
    y_conf = 1.5 * z + 0.5 * rng.normal(size=(n, 1))
    r_conf = gaussian_copula_mi(
        x_conf,
        y_conf,
        z=z,
        n_surrogates=99,
        rng=11,
        signal_class=("lfp", "lfp", "lfp"),
    )
    assert r_conf.unconditional_mi_bits is not None
    assert r_conf.interaction_information_bits is not None
    assert r_conf.unconditional_mi_bits > 1.0
    assert abs(r_conf.mi_bits) < 0.03
    assert r_conf.interaction_information_bits > 1.0  # redundancy > 0
    assert r_conf.p_value is not None and r_conf.p_value > 0.05

    # Synergy: Y = X + Z + tiny noise with X _|_ Z => I(X; Y | Z) > I(X; Y)
    x_syn = rng.normal(size=(n, 1))
    z_syn = rng.normal(size=(n, 1))
    y_syn = x_syn + z_syn + 0.25 * rng.normal(size=(n, 1))
    r_syn = gaussian_copula_mi(
        x_syn, y_syn, z=z_syn, n_surrogates=49, rng=13, signal_class="generic"
    )
    assert r_syn.unconditional_mi_bits is not None
    assert r_syn.interaction_information_bits is not None
    assert r_syn.mi_bits > r_syn.unconditional_mi_bits + 0.5
    assert r_syn.interaction_information_bits < -0.5  # synergy < 0
    assert r_syn.p_value == pytest.approx(1.0 / 50.0)


def test_discrete_class_mi_and_conditional_confounder_control() -> None:
    rng = np.random.default_rng(19)
    n_per = 150
    c = np.repeat(["A", "B"], n_per)
    # Strong class separation
    x_sep = np.where(c == "A", -1.5, 1.5)[:, None] + rng.normal(size=(2 * n_per, 2))
    r_sep = gaussian_copula_mi(
        x_sep, c, y_type="discrete", n_surrogates=49, rng=5, signal_class="spikes"
    )
    assert r_sep.mi_bits > 0.4
    assert r_sep.n_classes == 2
    assert r_sep.p_value == pytest.approx(1.0 / 50.0)

    # Shuffled discrete null: calibrated FPR across independent permutations (not a single draw)
    null_mis = []
    null_ps = []
    for s in range(25):
        c_shuf = rng.permutation(c)
        rn = gaussian_copula_mi(
            x_sep, c_shuf, y_type="discrete", n_surrogates=49, rng=100 + s, signal_class="spikes"
        )
        null_mis.append(rn.mi_bits)
        assert rn.p_value is not None
        null_ps.append(rn.p_value)
    assert abs(float(np.mean(null_mis))) < 0.02
    assert float(np.mean(np.asarray(null_ps) <= 0.05)) <= 0.16

    # Continuous confounder Z driving both C and X (X _|_ C | Z)
    z = rng.normal(size=(2 * n_per, 1))
    prob_b = 1.0 / (1.0 + np.exp(-2.5 * z[:, 0]))
    c_conf = (rng.uniform(size=2 * n_per) < prob_b).astype(int)
    x_c = 2.0 * z + 0.4 * rng.normal(size=(2 * n_per, 1))
    r_cc = gaussian_copula_mi(
        x_c,
        c_conf,
        z=z,
        y_type="discrete",
        n_surrogates=99,
        rng=7,
        signal_class=("generic", "generic"),
    )
    assert r_cc.unconditional_mi_bits is not None
    assert r_cc.unconditional_mi_bits > 0.3
    assert abs(r_cc.mi_bits) < 0.05
    assert r_cc.interaction_information_bits is not None
    assert r_cc.interaction_information_bits > 0.25
    assert r_cc.p_value is not None and r_cc.p_value > 0.05


def test_groups_circular_shift_determinism_and_json_roundtrip() -> None:
    rng = np.random.default_rng(33)
    groups = np.repeat([0, 1, 2, 3], 25)
    x = rng.normal(size=(100, 2))
    y = 0.6 * x + 0.5 * rng.normal(size=(100, 2))

    r1 = gaussian_copula_mi(
        x, y, groups=groups, surrogate_method="circular_shift",
        n_surrogates=29, rng=123, signal_class="generic",
    )
    r2 = gaussian_copula_mi(
        x, y, groups=groups, surrogate_method="circular_shift",
        n_surrogates=29, rng=123, signal_class="generic",
    )
    r3 = gaussian_copula_mi(
        x, y, groups=groups, surrogate_method="circular_shift",
        n_surrogates=29, rng=r1.seed_entropy, signal_class="generic",
    )
    assert r1.p_value == r2.p_value == r3.p_value
    assert r1.surrogate_mean == pytest.approx(r2.surrogate_mean, rel=1e-14)
    assert r1["mi_bits"] == r1.mi_bits
    assert r1.params["surrogate_scheme"] == "circular_shift"
    decoded = json.loads(json.dumps(r1.to_dict()))
    assert decoded["mi_bits"] == pytest.approx(r1.mi_bits, rel=1e-12)


def test_constant_collinear_near_deterministic_and_extreme_scales() -> None:
    rng = np.random.default_rng(55)
    x = rng.normal(size=(80, 1))
    # Constant x -> degenerate 0.0
    r_const = gaussian_copula_mi(
        np.full((80, 2), 0.3), x, n_surrogates=9, rng=0, signal_class="generic"
    )
    assert r_const.is_degenerate is True
    assert r_const.mi_bits == 0.0
    assert r_const.diagnostics["reason"] == "constant_x"
    assert math.isnan(r_const.p_value)

    # Constant z dropped cleanly
    y = 0.7 * x + 0.5 * rng.normal(size=(80, 1))
    r_cz = gaussian_copula_mi(
        x, y, z=np.ones((80, 1)), n_surrogates=0, signal_class="generic"
    )
    assert r_cz.diagnostics["constant_z_dropped"] is True
    assert r_cz.interaction_information_bits == 0.0

    # Collinear duplicate column reduced cleanly without error
    x_dup = np.hstack([x, 3.0 * x])
    r_dup = gaussian_copula_mi(x_dup, y, n_surrogates=0, signal_class="generic")
    assert r_dup.diagnostics["rank_x"] == 1
    assert r_dup.mi_bits == pytest.approx(r_cz.mi_bits, rel=1e-12)

    # Near-deterministic monotonic dependence -> inf
    r_det = gaussian_copula_mi(
        x, np.exp(x), n_surrogates=9, rng=0, signal_class="generic"
    )
    assert math.isinf(r_det.mi_bits)
    assert r_det.diagnostics["near_deterministic"] is True

    # Extreme scale invariance
    r_lo = gaussian_copula_mi(
        x * 1e-200, y * 1e200, n_surrogates=0, signal_class="generic"
    )
    assert r_lo.mi_bits == pytest.approx(r_cz.mi_bits, rel=1e-12)


def test_invalid_inputs_and_dof_guards() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=(20, 2))
    y = rng.normal(size=(20, 2))

    with pytest.raises(TypeError):
        gaussian_copula_mi(x, y)  # missing n_surrogates
    with pytest.raises(ValueError, match="non-finite"):
        x_bad = x.copy()
        x_bad[0, 0] = np.nan
        gaussian_copula_mi(x_bad, y, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="boolean"):
        gaussian_copula_mi(
            np.ones((20, 1), dtype=bool), y, n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="real numeric"):
        gaussian_copula_mi(
            x + 1j, y, n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="must be a 1-D or 2-D"):
        gaussian_copula_mi(
            pd.DataFrame(x), y, n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="must be a 1-D or 2-D"):
        gaussian_copula_mi(
            np.ma.masked_array(x, mask=np.zeros_like(x, dtype=bool)),
            y,
            n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError, match="rows"):
        gaussian_copula_mi(x, y[:10], n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="insufficient observations"):
        gaussian_copula_mi(
            rng.normal(size=(6, 4)),
            rng.normal(size=(6, 4)),
            n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError, match="class 1"):
        gaussian_copula_mi(
            rng.normal(size=(10, 4)),
            np.array([0] * 7 + [1] * 3),
            y_type="discrete",
            n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError, match="at least 2 distinct"):
        gaussian_copula_mi(
            x, np.zeros(20, dtype=int), y_type="discrete", n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="stratum"):
        gaussian_copula_mi(
            x, y, groups=np.arange(20), n_surrogates=5, signal_class="generic"
        )
    with pytest.raises(ValueError, match="y_type"):
        gaussian_copula_mi(x, y, y_type="invalid", n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="surrogate_method"):
        gaussian_copula_mi(
            x, y, surrogate_method="invalid", n_surrogates=0, signal_class="generic"
        )
    with pytest.raises(ValueError, match="bias_correct"):
        gaussian_copula_mi(x, y, bias_correct=1, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="non-finite"):
        x_inf = x.copy()
        x_inf[0, 0] = np.inf
        gaussian_copula_mi(x_inf, y, n_surrogates=0, signal_class="generic")
    with pytest.raises(ValueError, match="n_obs >= 4"):
        gaussian_copula_mi(
            rng.normal(size=(3, 1)),
            rng.normal(size=(3, 1)),
            n_surrogates=0,
            signal_class="generic",
        )
    with pytest.raises(ValueError, match="signal_class"):
        gaussian_copula_mi(
            x, y, n_surrogates=0, signal_class=("spikes", "lfp")
        )
    # bias_correct=False exact boundary: N == d raises, N == d + 1 succeeds
    with pytest.raises(ValueError, match="insufficient observations"):
        gaussian_copula_mi(
            rng.normal(size=(4, 2)),
            rng.normal(size=(4, 2)),
            bias_correct=False,
            n_surrogates=0,
            signal_class="generic",
        )
    # Use a fresh non-degenerate seed (at N=5, exact reverse rank permutations give inf)
    rng_dof = np.random.default_rng(0)
    r_dof_ok = gaussian_copula_mi(
        rng_dof.normal(size=(5, 2)),
        rng_dof.normal(size=(5, 2)),
        bias_correct=False,
        n_surrogates=0,
        signal_class="generic",
    )
    assert math.isfinite(r_dof_ok.mi_bits)


def test_continuous_cmi_null_fpr_with_large_confounder_ratio() -> None:
    # F2 regression: non-trivial r_z / N (12 / 40 = 0.30) must stay calibrated
    # under Freedman-Lane residual re-projection onto col(Z)^perp.
    rng = np.random.default_rng(2028)
    n, r_z = 40, 12
    null_mis = []
    null_ps = []
    for s in range(25):
        z = rng.normal(size=(n, r_z))
        x = rng.normal(size=(n, 1)) + 0.5 * z[:, :1]
        y = rng.normal(size=(n, 1)) + 0.5 * z[:, :1]
        r = gaussian_copula_mi(
            x, y, z=z, n_surrogates=49, rng=300 + s, signal_class="generic"
        )
        null_mis.append(r.mi_bits)
        assert r.p_value is not None
        null_ps.append(r.p_value)
    assert abs(float(np.mean(null_mis))) < 0.04
    assert float(np.mean(np.asarray(null_ps) <= 0.05)) <= 0.16


def test_finite_mi_with_singular_surrogate_draws_does_not_collapse_p() -> None:
    # F1 regression: valid discrete data with tied x values can yield a finite
    # observed MI while random permutations place identical values into one
    # class (+inf surrogate MI). p_value must count +inf >= observed.
    x = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1, 0, 1])
    res = gaussian_copula_mi(
        x, y, y_type="discrete", n_surrogates=99, rng=42, signal_class="generic"
    )
    assert math.isfinite(res.mi_bits)
    assert res.p_value is not None
    # With 5 zeros out of 10, placing all 5 zeros in one class happens with
    # non-zero probability under permutation; those +inf draws must count as >= obs.
    assert res.p_value > 1.0 / 100.0


def test_collinear_with_z_returns_zero_or_orthogonal_cmi() -> None:
    # F3 regression: x = z, y = z, and x = [z, noise] must NOT yield inf with p=1/(B+1).
    rng = np.random.default_rng(77)
    n = 120
    z = rng.normal(size=(n, 2))
    y = rng.normal(size=(n, 1))
    noise = rng.normal(size=(n, 1))

    r_xz = gaussian_copula_mi(
        z, y, z=z, n_surrogates=29, rng=1, signal_class="generic"
    )
    assert r_xz.mi_bits == 0.0
    assert r_xz.diagnostics["near_deterministic"] is False
    assert r_xz.p_value == pytest.approx(1.0)

    r_yz = gaussian_copula_mi(
        y, z, z=z, n_surrogates=29, rng=2, signal_class="generic"
    )
    assert r_yz.mi_bits == 0.0
    assert r_yz.diagnostics["near_deterministic"] is False
    assert r_yz.p_value == pytest.approx(1.0)

    # Partial collinearity: x = [z, noise] conditioned on z reduces to I(noise; y | z)
    r_part = gaussian_copula_mi(
        np.hstack([z, noise]), y, z=z, n_surrogates=29, rng=3, signal_class="generic"
    )
    r_orth = gaussian_copula_mi(
        noise, y, z=z, n_surrogates=29, rng=3, signal_class="generic"
    )
    assert math.isfinite(r_part.mi_bits)
    assert r_part.diagnostics["near_deterministic"] is False
    assert r_part.mi_bits == pytest.approx(r_orth.mi_bits, abs=1e-10)

    # Discrete x = z conditioned on z
    c = (rng.uniform(size=n) < 0.5).astype(int)
    r_dz = gaussian_copula_mi(
        z, c, z=z, y_type="discrete", n_surrogates=29, rng=4, signal_class="generic"
    )
    assert r_dz.mi_bits == 0.0
    assert r_dz.diagnostics["near_deterministic"] is False
    assert r_dz.p_value == pytest.approx(1.0)


def test_discrete_freedman_lane_null_fpr_groups_and_binary_z() -> None:
    # F4 + F10(d): discrete Freedman-Lane CMI with z, groups, and within-class constant z.
    rng = np.random.default_rng(909)
    n = 120
    null_ps = []
    null_mis = []
    for s in range(25):
        z = rng.normal(size=(n, 2))
        prob = 1.0 / (1.0 + np.exp(-1.5 * z[:, 0]))
        c = (rng.uniform(size=n) < prob).astype(int)
        x = 1.2 * z[:, :1] + rng.normal(size=(n, 1))
        r = gaussian_copula_mi(
            x, c, z=z, y_type="discrete", n_surrogates=49, rng=500 + s, signal_class="generic"
        )
        null_mis.append(r.mi_bits)
        assert r.p_value is not None
        null_ps.append(r.p_value)
    assert abs(float(np.mean(null_mis))) < 0.05
    assert float(np.mean(np.asarray(null_ps) <= 0.05)) <= 0.16

    # Binary/constant-within-class confounder z (F4)
    c_bin = np.repeat([0, 1], 40)
    z_bin = c_bin.astype(float)[:, None]
    x_bin = rng.normal(size=(80, 1))
    r_bin = gaussian_copula_mi(
        x_bin, c_bin, z=z_bin, y_type="discrete", n_surrogates=19, rng=8, signal_class="generic"
    )
    assert math.isfinite(r_bin.mi_bits)
    assert r_bin.diagnostics["near_deterministic"] is False

    # Discrete Freedman-Lane with groups
    groups = np.repeat([0, 1, 2, 3], 20)
    z_g = rng.normal(size=(80, 1))
    r_grp = gaussian_copula_mi(
        x_bin, c_bin, z=z_g, groups=groups, y_type="discrete",
        n_surrogates=19, rng=9, signal_class="generic",
    )
    assert r_grp.p_value is not None and math.isfinite(r_grp.p_value)


def test_labels_singleton_stratum_constant_y_and_rng_variants() -> None:
    rng = np.random.default_rng(1234)
    x = rng.normal(size=(40, 2))
    y_cont = rng.normal(size=(40, 1))

    # F6: single-class-per-group discrete refusal when z is None and n_surrogates > 0
    c_same_as_grp = np.repeat([0, 1], 20)
    with pytest.raises(ValueError, match="distinct discrete class"):
        gaussian_copula_mi(
            x,
            c_same_as_grp,
            groups=c_same_as_grp,
            y_type="discrete",
            n_surrogates=9,
            signal_class="generic",
        )

    # Singleton stratum beside multi-row stratum works cleanly
    groups_mix = np.array([0] + [1] * 39)
    r_mix = gaussian_copula_mi(
        x, y_cont, groups=groups_mix, n_surrogates=9, rng=4, signal_class="generic"
    )
    assert r_mix.p_value is not None and math.isfinite(r_mix.p_value)

    # rng=None and rng=Generator produce valid reproducible seed_entropy
    r_none = gaussian_copula_mi(
        x, y_cont, n_surrogates=9, rng=None, signal_class="generic"
    )
    r_rep = gaussian_copula_mi(
        x, y_cont, n_surrogates=9, rng=r_none.seed_entropy, signal_class="generic"
    )
    assert r_none.p_value == r_rep.p_value
    assert r_none.surrogate_mean == pytest.approx(r_rep.surrogate_mean, rel=1e-14)

    gen = np.random.default_rng(321)
    r_gen = gaussian_copula_mi(
        x, y_cont, n_surrogates=9, rng=gen, signal_class="generic"
    )
    r_gen_rep = gaussian_copula_mi(
        x, y_cont, n_surrogates=9, rng=r_gen.seed_entropy, signal_class="generic"
    )
    assert r_gen.p_value == r_gen_rep.p_value

    # constant_y degenerate return
    r_cy = gaussian_copula_mi(
        x, np.full((40, 1), 0.7), n_surrogates=5, rng=0, signal_class="generic"
    )
    assert r_cy.is_degenerate is True
    assert r_cy.diagnostics["reason"] == "constant_y"
    assert r_cy.mi_bits == 0.0
    assert math.isnan(r_cy.p_value)

    # F5: invalid discrete labels raise ValueError (not raw TypeError)
    for bad_label in (None, [1, 2], bytearray(b"a"), (1, [2]), pd.NA):
        labels = [0] * 39 + [bad_label]
        with pytest.raises(ValueError, match="hashable label"):
            gaussian_copula_mi(
                x, labels, y_type="discrete", n_surrogates=0, signal_class="generic"
            )

    # bool True is distinct from int 1 while int 1 matches float 1.0
    mixed_labels = [1] * 14 + [1.0] * 6 + [True] * 20
    r_lbl = gaussian_copula_mi(
        x, mixed_labels, y_type="discrete", n_surrogates=0, signal_class="generic"
    )
    assert r_lbl.n_classes == 2

    # pd.Series accepted as 1-D array-like (matches sibling array-like validators)
    r_ser = gaussian_copula_mi(
        pd.Series(x[:, 0]), pd.Series(y_cont[:, 0]), n_surrogates=0, signal_class="generic"
    )
    assert math.isfinite(r_ser.mi_bits)
