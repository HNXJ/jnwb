"""Analytical, numerical, and statistical verification for jnwb.spike_field_coupling."""

from __future__ import annotations

import math
import warnings

import numpy as np
import pytest

import jnwb
from jnwb.spiking import SpikeFieldCouplingResult, spike_field_coupling


def _brute_force_ppc1_ppc2(trial_phases: list[np.ndarray]) -> tuple[float, float]:
    """Direct O(N^2) double-sum definitions of cross-trial PPC1 and PPC2."""
    active = [ph for ph in trial_phases if len(ph) > 0]
    m_act = len(active)
    num1 = 0.0
    den1 = 0
    num2 = 0.0
    for i in range(m_act):
        for j in range(m_act):
            if i == j:
                continue
            diffs = active[i][:, None] - active[j][None, :]
            cos_sum = float(np.sum(np.cos(diffs)))
            num1 += cos_sum
            den1 += len(active[i]) * len(active[j])
            num2 += cos_sum / float(len(active[i]) * len(active[j]))
    ppc1 = num1 / float(den1) if den1 > 0 else float("nan")
    ppc2 = num2 / float(m_act * (m_act - 1)) if m_act >= 2 else float("nan")
    return ppc1, ppc2


def test_exact_o_n_ppc1_and_ppc2_match_brute_force_double_sum():
    rng = np.random.default_rng(101)
    fs = 1000.0
    n_trials = 8
    n_times = 2000
    t = np.arange(n_times) / fs
    f0 = 20.0
    phi0 = rng.uniform(-np.pi, np.pi, size=n_trials)
    field = np.cos(2.0 * np.pi * f0 * t[None, :] + phi0[:, None]) + 0.05 * rng.normal(
        size=(n_trials, n_times)
    )
    counts = [0, 3, 1, 7, 2, 5, 0, 4]
    spikes = [np.sort(rng.uniform(0.5, 1.5, size=c)) for c in counts]

    res = spike_field_coupling(
        spikes, field, fs, [f0], n_cycles=5.0, n_surrogates=0, rng=1
    )
    assert isinstance(res, SpikeFieldCouplingResult)
    assert SpikeFieldCouplingResult.__module__ == "jnwb.spiking"
    assert res["n_trials"] == n_trials
    assert len(res.to_dict()["ppc1"]) == 1

    # Re-extract geodesic slerp phases from complex_tfr to compare O(N) vs O(N^2).
    tfr = jnwb.complex_tfr(
        field - field.mean(axis=1, keepdims=True), fs=fs, freqs_hz=[f0], n_cycles=5.0
    )
    z = tfr.z[:, 0, :]
    u = z / np.abs(z)
    trial_phases = []
    for tr, st in enumerate(spikes):
        if st.size == 0:
            trial_phases.append(np.zeros(0))
            continue
        pos = st * fs
        i0 = np.floor(pos).astype(int)
        al = pos - i0
        u0 = u[tr, i0]
        u1 = u[tr, i0 + 1]
        delta = np.angle(u1 * np.conj(u0))
        u_i = u0 * np.exp(1j * al * delta)
        trial_phases.append(np.angle(u_i))

    bf_ppc1, bf_ppc2 = _brute_force_ppc1_ppc2(trial_phases)
    assert res.ppc1[0] == pytest.approx(bf_ppc1, abs=1e-12)
    assert res.ppc2[0] == pytest.approx(bf_ppc2, abs=1e-12)
    all_ph = np.concatenate([p for p in trial_phases if len(p)])
    assert res.ppc0[0] == pytest.approx(
        jnwb.pairwise_phase_consistency(all_ph), abs=1e-12
    )


def test_planted_oscillation_frequency_selectivity_and_preferred_phase():
    rng = np.random.default_rng(202)
    fs = 1000.0
    n_trials = 24
    n_times = 2000
    t = np.arange(n_times) / fs
    f_true = 20.0
    target_phase = 0.6

    field = np.empty((n_trials, n_times), dtype=np.float64)
    spikes = []
    for tr in range(n_trials):
        phi_tr = rng.uniform(-np.pi, np.pi)
        field[tr] = (
            np.cos(2.0 * np.pi * f_true * t + phi_tr)
            + 0.4 * rng.normal(size=n_times)
        )
        k_vals = np.arange(8, 32)
        t_peaks = (target_phase - phi_tr + 2.0 * np.pi * k_vals) / (
            2.0 * np.pi * f_true
        )
        t_peaks = t_peaks[(t_peaks >= 0.4) & (t_peaks <= 1.6)]
        jitter = rng.normal(0.0, 0.001, size=t_peaks.size)
        spikes.append(np.sort(t_peaks + jitter))

    freqs = [6.0, 20.0, 75.0]
    res = spike_field_coupling(
        spikes, field, fs, freqs, n_cycles=5.0,
        n_surrogates=49, surrogate_method="trial_shuffle", rng=7,
    )
    assert res.ppc1[1] > 0.85
    assert res.ppc2[1] > 0.85
    assert abs(res.ppc1[0]) < 0.15
    assert abs(res.ppc1[2]) < 0.15
    ang_err = abs(np.angle(np.exp(1j * (res.preferred_phase_rad[1] - target_phase))))
    assert ang_err < 0.1
    assert res.p_values is not None and res.q_values is not None
    assert res.p_values[1] == pytest.approx(1.0 / 50.0)
    assert res.q_values[1] <= 0.06
    assert res.p_values[0] > 0.05
    assert res.p_values[2] > 0.05

    res_rep = spike_field_coupling(
        spikes, field, fs, freqs, n_cycles=5.0,
        n_surrogates=49, surrogate_method="trial_shuffle", rng=res.seed_entropy,
    )
    assert np.allclose(res.p_values, res_rep.p_values, equal_nan=True)
    assert np.allclose(res.q_values, res_rep.q_values, equal_nan=True)


def test_near_nyquist_geodesic_slerp_phase_recovery():
    """Geodesic unit-circle slerp eliminates chord bias near Nyquist (400 Hz @ 1000 Hz)."""
    fs = 1000.0
    n_times = 1000
    t = np.arange(n_times) / fs
    f0 = 400.0
    field = np.cos(2.0 * np.pi * f0 * t)
    # Sample at quarter-sample offsets (alpha = 0.25) where true phase is 2*pi*400*(k+0.25)/1000.
    # For k = 5m, 2*pi*400*5m/1000 = 4*pi*m == 0 mod 2*pi, so true phase = 0.2 * pi = 0.6283 rad.
    k_vals = np.arange(100, 900, 5)
    spikes = (k_vals + 0.25) / fs
    res = spike_field_coupling(
        spikes, field, fs, [f0], n_cycles=7.0, n_surrogates=0, rng=1
    )
    true_phase = 2.0 * np.pi * f0 * 0.25 / fs
    ang_err = abs(np.angle(np.exp(1j * (res.preferred_phase_rad[0] - true_phase))))
    assert ang_err < 0.02
    assert res.ppc0[0] > 0.99


def test_vinck_2012_burst_bias_and_unequal_trial_rate_separation():
    """Verify PPC0 burst bias vs unbiased PPC1/PPC2, plus unequal-rate PPC1 vs PPC2."""
    rng = np.random.default_rng(303)
    fs = 1000.0
    n_trials = 6
    n_times = 2000
    t = np.arange(n_times) / fs
    f0 = 20.0

    # Part A: Unequal spike counts across bursty uncoupled trials -> PPC0 biased > 0,
    # PPC1 and PPC2 both unbiased (~0) and distinct values on each draw.
    ppc0_vals, ppc1_vals, ppc2_vals, diffs_12 = [], [], [], []
    counts = [5, 8, 12, 20, 30, 45]
    for rep in range(15):
        field = np.empty((n_trials, n_times), dtype=np.float64)
        spikes = []
        for tr, c in enumerate(counts):
            phi_tr = rng.uniform(-np.pi, np.pi)
            field[tr] = np.cos(2.0 * np.pi * f0 * t + phi_tr)
            t_burst = rng.uniform(0.6, 1.4)
            spikes.append(t_burst + np.linspace(0.0, 0.002, c))
        r = spike_field_coupling(
            spikes, field, fs, [f0], n_cycles=5.0, n_surrogates=0, rng=rep
        )
        ppc0_vals.append(float(r.ppc0[0]))
        ppc1_vals.append(float(r.ppc1[0]))
        ppc2_vals.append(float(r.ppc2[0]))
        diffs_12.append(abs(float(r.ppc1[0] - r.ppc2[0])))

    assert float(np.mean(ppc0_vals)) > 0.15
    assert abs(float(np.mean(ppc1_vals))) < 0.07
    assert abs(float(np.mean(ppc2_vals))) < 0.07
    assert float(np.mean(diffs_12)) > 0.01  # unequal counts genuinely separate PPC1 and PPC2


def test_trial_shuffle_separates_evoked_locking_from_induced_coupling():
    rng = np.random.default_rng(404)
    fs = 1000.0
    n_trials = 20
    n_times = 2000
    t = np.arange(n_times) / fs
    f0 = 20.0
    field = np.cos(2.0 * np.pi * f0 * t)[None, :] + 0.2 * rng.normal(
        size=(n_trials, n_times)
    )
    fixed_latencies = np.arange(0.5, 1.5, 0.05)
    spikes = [
        fixed_latencies + rng.normal(0.0, 0.001, size=fixed_latencies.size)
        for _ in range(n_trials)
    ]

    res_shift = spike_field_coupling(
        spikes, field, fs, [f0], n_cycles=5.0,
        n_surrogates=39, surrogate_method="circular_shift", rng=5,
    )
    res_shuf = spike_field_coupling(
        spikes, field, fs, [f0], n_cycles=5.0,
        n_surrogates=39, surrogate_method="trial_shuffle", rng=5,
    )
    assert res_shift.ppc1[0] > 0.85
    assert res_shift.p_values is not None and res_shift.p_values[0] <= 0.05
    assert res_shuf.p_values is not None and res_shuf.p_values[0] > 0.05


def test_1d_continuous_single_trial_2d_and_small_span_shift_zero():
    rng = np.random.default_rng(455)
    fs = 1000.0
    n_times = 4000
    t0_s = -0.5
    t = t0_s + np.arange(n_times) / fs
    f0 = 20.0
    phase_drift = np.cumsum(rng.normal(0.0, 0.04, size=n_times))
    inst_phase = 2.0 * np.pi * f0 * (t - t0_s) + phase_drift
    field_1d = np.cos(inst_phase)

    edge_spikes = np.array([-0.49, -0.45, 3.45, 3.49])
    wrapped = np.angle(np.exp(1j * inst_phase))
    crest_idx = np.flatnonzero(
        (wrapped[:-1] < 0.0) & (wrapped[1:] >= 0.0)
        & (np.arange(n_times - 1) >= 400) & (np.arange(n_times - 1) <= 3600)
    )
    interior_spikes = t0_s + crest_idx / fs
    all_spikes = np.sort(np.concatenate([edge_spikes, interior_spikes]))

    res_excl = spike_field_coupling(
        all_spikes, field_1d, fs, [f0], t0_s=t0_s, n_cycles=5.0,
        exclude_coi=True, n_surrogates=39, surrogate_method="circular_shift", rng=3,
    )
    res_incl = spike_field_coupling(
        all_spikes, field_1d, fs, [f0], t0_s=t0_s, n_cycles=5.0,
        exclude_coi=False, n_surrogates=0, rng=3,
    )
    assert res_excl.diagnostics["is_1d_input"] is True
    assert res_excl.diagnostics["n_spikes_excluded_coi_per_freq"][0] == 4
    assert res_excl.n_spikes_per_freq[0] == interior_spikes.size
    assert res_incl.n_spikes_per_freq[0] == all_spikes.size
    assert res_excl.ppc0[0] > 0.85
    assert np.isnan(res_excl.ppc1[0]) and np.isnan(res_excl.ppc2[0])
    assert res_excl.params["surrogate_metric"] == "ppc0"
    assert res_excl.p_values is not None and res_excl.p_values[0] <= 0.05

    # 2-D single-trial (1, n_times) with circular_shift must fall back to ppc0, not all-NaN!
    res_2d_1tr = spike_field_coupling(
        [all_spikes], field_1d[None, :], fs, [f0], t0_s=t0_s, n_cycles=5.0,
        exclude_coi=True, n_surrogates=39, surrogate_method="circular_shift", rng=3,
    )
    assert res_2d_1tr.params["surrogate_metric"] == "ppc0"
    assert res_2d_1tr.p_values is not None and np.isfinite(res_2d_1tr.p_values[0])
    assert res_2d_1tr.p_values[0] == pytest.approx(res_excl.p_values[0])

    # Small-span circular_shift includes shift=0 so p is bounded below by ~1/span, not 1/(B+1).
    short_field = rng.normal(size=10)
    short_spikes = np.array([0.002, 0.005, 0.008])
    res_small = spike_field_coupling(
        short_spikes, short_field, 1000.0, [200.0], n_cycles=1.0,
        exclude_coi=False, n_surrogates=199, surrogate_method="circular_shift", rng=9,
    )
    # Shift=0 occurs roughly 1/10 of draws (~20 times), so p >= 0.04 even if obs is unique max.
    assert res_small.p_values is not None and res_small.p_values[0] >= 0.04


def test_scale_invariance_1e308_outlier_trial_and_flat_fields():
    rng = np.random.default_rng(505)
    fs = 1000.0
    t = np.arange(1500) / fs
    field = np.cos(2.0 * np.pi * 25.0 * t) + 0.1 * rng.normal(size=1500)
    spikes = np.arange(0.4, 1.1, 0.04)

    res_base = spike_field_coupling(
        spikes, field, fs, [25.0], n_cycles=5.0, n_surrogates=0, rng=1,
    )
    for scale in (1e-6, 1e-160, 1e155):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            res_s = spike_field_coupling(
                spikes, field * scale, fs, [25.0], n_cycles=5.0, n_surrogates=0, rng=1,
            )
        assert res_s.ppc0[0] == pytest.approx(res_base.ppc0[0], abs=1e-10)
        assert res_s.plv[0] == pytest.approx(res_base.plv[0], abs=1e-10)
        assert res_s.preferred_phase_rad[0] == pytest.approx(
            res_base.preferred_phase_rad[0], abs=1e-10
        )

    # Outlier trial (1e15x larger amplitude) must NOT drop valid normal-amplitude trials.
    field_mixed = np.vstack([field * 1e15, field, field, field])
    res_mixed = spike_field_coupling(
        [spikes] * 4, field_mixed, fs, [25.0], n_cycles=5.0, n_surrogates=0, rng=1
    )
    assert res_mixed.n_active_trials_per_freq[0] == 4
    assert res_mixed.ppc1[0] > 0.90

    # Flat/constant fields including 1e308 and float64-inexact 1e9 + 0.1 MUST return NaN.
    for const_val in (0.0, 1e9 + 0.1, 0.1, 1e308):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            res_flat = spike_field_coupling(
                spikes, np.full(1500, const_val), fs, [25.0],
                n_cycles=5.0, n_surrogates=10, rng=1,
            )
        assert res_flat.diagnostics["flat_field"] is True
        assert res_flat.n_spikes_per_freq[0] == 0
        assert np.isnan(res_flat.ppc0[0])
        assert np.isnan(res_flat.plv[0])
        assert res_flat.p_values is not None and np.all(np.isnan(res_flat.p_values))


def test_rayleigh_n1_nan_no_negative_zero_fdr_mixed_nan_and_edges():
    rng = np.random.default_rng(606)
    fs = 1000.0
    t = np.arange(2000) / fs
    field = np.cos(2.0 * np.pi * 20.0 * t)

    # N = 1 spike -> rayleigh_p is NaN (unidentifiable), not 0.4598.
    res_one = spike_field_coupling(
        np.array([1.0]), field, fs, [20.0], n_cycles=5.0, n_surrogates=0, rng=1
    )
    assert res_one.n_spikes_per_freq[0] == 1
    assert np.isnan(res_one.rayleigh_p[0])
    assert np.isnan(res_one.ppc0[0])

    # High rayleigh_z (> 750) -> rayleigh_p is +0.0, NEVER IEEE -0.0.
    many_spikes = np.linspace(0.5, 1.5, 1000)
    res_hi = spike_field_coupling(
        np.full(800, 1.0), field, fs, [20.0], n_cycles=5.0, n_surrogates=0, rng=1
    )
    assert res_hi.rayleigh_z[0] > 750.0
    assert res_hi.rayleigh_p[0] == 0.0
    assert math.copysign(1.0, res_hi.rayleigh_p[0]) > 0.0

    # Mixed finite/NaN p_values in BH-FDR: 1.0 Hz has 0 COI-valid samples -> NaN;
    # 20.0 Hz and 40.0 Hz get finite p_values and BH q_values; n_surr=1 gives NaN std.
    res_mix = spike_field_coupling(
        many_spikes[:20], field + 0.3 * rng.normal(size=2000), fs, [1.0, 20.0, 40.0],
        n_cycles=5.0, n_surrogates=1, surrogate_method="circular_shift", rng=2,
    )
    assert res_mix.p_values is not None and res_mix.q_values is not None
    assert np.isnan(res_mix.p_values[0]) and np.isnan(res_mix.q_values[0])
    assert np.isfinite(res_mix.p_values[1]) and np.isfinite(res_mix.q_values[1])
    assert res_mix.surrogate_std is not None and np.isnan(res_mix.surrogate_std[1])

    # Non-dyadic t0_s and fs exact COI boundary with BOTH trial_shuffle and circular_shift,
    # plus n_trials == 2 trial_shuffle and out-of-window spike accounting.
    fs_nd = 300.0
    t0_nd = -0.3
    field_nd = rng.normal(size=(2, 600))
    tfr_nd = jnwb.complex_tfr(field_nd, fs=fs_nd, freqs_hz=[20.0], n_cycles=5.0)
    valid_idx = np.flatnonzero(tfr_nd.coi_mask[0, 0])
    first_t = t0_nd + float(valid_idx[0]) / fs_nd
    last_t = t0_nd + float(valid_idx[-1]) / fs_nd
    spikes_nd = [
        np.array([-1.0, first_t, 0.5, last_t, 5.0]),  # 2 out-of-window, 3 COI-valid
        np.array([first_t, 0.6, last_t]),
    ]
    for method in ("trial_shuffle", "circular_shift"):
        r_nd = spike_field_coupling(
            spikes_nd, field_nd, fs_nd, [20.0], t0_s=t0_nd, n_cycles=5.0,
            n_surrogates=15, surrogate_method=method, rng=2,
        )
        assert r_nd.diagnostics["n_spikes_outside_window"] == 2
        assert r_nd.n_spikes_per_freq[0] == 6
        assert r_nd.p_values is not None and np.isfinite(r_nd.p_values[0])


def test_validation_guards():
    rng = np.random.default_rng(707)
    fs = 1000.0
    field = rng.normal(size=(4, 1000))
    spikes = [np.array([0.4, 0.5]) for _ in range(4)]

    with pytest.raises(TypeError):
        spike_field_coupling(spikes[0], field[0], fs, [20.0])  # type: ignore[call-arg]

    with pytest.raises(ValueError, match="trial_shuffle"):
        spike_field_coupling(
            spikes[0], field[0], fs, [20.0], n_surrogates=0, surrogate_method="trial_shuffle"
        )

    with pytest.raises(ValueError, match="surrogate_method"):
        spike_field_coupling(
            spikes[0], field[0], fs, [20.0], n_surrogates=0, surrogate_method="bad"
        )

    with pytest.raises(ValueError, match="field must be a real numeric"):
        spike_field_coupling(spikes[0], field[0] > 0, fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match=">= 2 time samples"):
        spike_field_coupling(spikes[0], np.array([1.0]), fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match=">= 1 trial"):
        spike_field_coupling([], np.zeros((0, 100)), fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match="len\\(spike_times\\)"):
        spike_field_coupling(spikes[:2], field, fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match="numeric"):
        spike_field_coupling(np.array([], dtype=str), field[0], fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match="real numeric"):
        spike_field_coupling(np.array([0.4 + 1j]), field[0], fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match="non-finite"):
        spike_field_coupling(np.array([0.4, np.nan]), field[0], fs, [20.0], n_surrogates=0)

    with pytest.raises(ValueError, match="t0_s"):
        spike_field_coupling(spikes[0], field[0], fs, [20.0], t0_s=np.nan, n_surrogates=0)

    with pytest.raises(ValueError, match="exclude_coi"):
        spike_field_coupling(
            spikes[0], field[0], fs, [20.0], exclude_coi="yes", n_surrogates=0  # type: ignore[arg-type]
        )

    with pytest.raises(ValueError, match="n_surrogates"):
        spike_field_coupling(spikes[0], field[0], fs, [20.0], n_surrogates=-1)

    with pytest.raises(TypeError):
        spike_field_coupling(
            spikes[0], field[0], fs, [20.0], n_surrogates=0, rng=1.5  # type: ignore[arg-type]
        )
