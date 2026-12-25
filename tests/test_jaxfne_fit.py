"""Tests for bidirectional jnwb.jaxfne round-trip, targets, and multi-alpha AGSDR fitting."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import jnwb
import jnwb.jaxfne as jj


@dataclass
class _FakeSignals:
    spikes: np.ndarray
    lfp: np.ndarray
    fs_hz: float
    field_level: str = "RELATIVE_PROXY"

    def to_jnwb(self) -> jj.SimulationView:
        n_steps = self.lfp.shape[0]
        dt_ms = 1000.0 / self.fs_hz
        spike_times = tuple(
            np.nonzero(self.spikes[:, u])[0].astype(np.float64) * (dt_ms / 1000.0)
            for u in range(self.spikes.shape[1])
        )
        return jj.SimulationView(
            fs_hz=self.fs_hz,
            dt_ms=dt_ms,
            t0_s=0.0,
            n_steps=n_steps,
            spike_times_s=spike_times,
            lfp_proxy=self.lfp,
            field_level=self.field_level,
            representation="fake_signals",
        )


class _FakeModel:
    def __init__(self, params: dict[str, float] | None = None) -> None:
        self.params = {"rate_hz": 10.0, "freq_hz": 20.0} if params is None else dict(params)

    def with_parameters(self, params: dict[str, float]) -> "_FakeModel":
        merged = dict(self.params)
        merged.update(params)
        return _FakeModel(merged)

    def simulate(self, simulation: "_FakeSim") -> _FakeSignals:
        rng = np.random.default_rng(simulation.seed)
        dt_s = 1.0 / simulation.fs_hz
        n_steps = simulation.n_steps
        t = np.arange(n_steps, dtype=np.float64) * dt_s
        p_spk = np.clip(self.params["rate_hz"] * dt_s, 0.0, 1.0)
        spikes = (rng.uniform(size=(n_steps, simulation.n_units)) < p_spk).astype(np.int64)
        freq = self.params["freq_hz"]
        # Unknown scalar contact gain on RELATIVE_PROXY field
        gain = simulation.contact_gain
        lfp = gain * (
            np.sin(2.0 * np.pi * freq * t)[:, None]
            + 0.25 * rng.normal(size=(n_steps, simulation.n_channels))
        )
        return _FakeSignals(spikes=spikes, lfp=lfp, fs_hz=simulation.fs_hz, field_level=simulation.field_level)


@dataclass
class _FakeSim:
    fs_hz: float = 1000.0
    n_steps: int = 1000
    n_units: int = 8
    n_channels: int = 4
    seed: int = 0
    contact_gain: float = 1.0
    field_level: str = "RELATIVE_PROXY"

    def with_seed(self, seed: int) -> "_FakeSim":
        return _FakeSim(
            fs_hz=self.fs_hz,
            n_steps=self.n_steps,
            n_units=self.n_units,
            n_channels=self.n_channels,
            seed=int(seed),
            contact_gain=self.contact_gain,
            field_level=self.field_level,
        )


def test_simulation_view_nwb_roundtrip_lossless(tmp_path: Path) -> None:
    rng = np.random.default_rng(11)
    n, u, ch = 100, 3, 4
    lfp = rng.normal(size=(n, ch))
    v_d = rng.normal(-65.0, 2.0, size=(n, u))
    view = jj.SimulationView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(
            np.array([0.01, 0.05]),
            np.array([], dtype=np.float64),
            np.array([0.02, 0.03, 0.08]),
        ),
        lfp_proxy=lfp,
        V_d=v_d,
        contact_depths=np.array([0.0, 100.0, 200.0, 300.0]),
        field_level="RELATIVE_PROXY",
        field_calibration={"scale": 1.0},
        representation="roundtrip_test",
        neuron_metadata={"layer": ["L2/3", "L4", "L5"]},
        metadata={"V_d_unit": "mV", "origin": "unit_test"},
    )
    assert isinstance(view, jj.SimulationViewLike)
    dst = tmp_path / "sim_rt.nwb"
    rep = jj.write_simulation_view_nwb(view, dst=dst, verify=True)
    assert rep.ok

    loaded = jj.read_simulation_view_nwb(dst)
    assert isinstance(loaded, jj.SimulationView)
    assert isinstance(loaded, jj.SimulationViewLike)
    assert loaded.fs_hz == 1000.0
    assert loaded.dt_ms == 1.0
    assert loaded.n_steps == n
    assert loaded.field_level == "RELATIVE_PROXY"
    assert loaded.representation == "roundtrip_test"
    assert loaded.metadata["V_d_unit"] == "mV"
    assert loaded.metadata["origin"] == "unit_test"
    assert loaded.neuron_metadata == {"layer": ["L2/3", "L4", "L5"]}
    np.testing.assert_allclose(loaded.lfp_proxy, lfp, rtol=1e-12)
    np.testing.assert_allclose(loaded.V_d, v_d, rtol=1e-12)
    np.testing.assert_allclose(loaded.contact_depths, [0.0, 100.0, 200.0, 300.0])
    assert len(loaded.spike_times_s) == 3
    for got, exp in zip(loaded.spike_times_s, view.spike_times_s):
        np.testing.assert_allclose(got, exp, rtol=1e-12)
    assert not loaded.lfp_proxy.flags.writeable
    with pytest.raises(FileNotFoundError):
        jj.read_simulation_view_nwb(tmp_path / "missing.nwb")


def test_make_jaxfne_simulator_and_raster_agsdr_multi_alpha() -> None:
    true_model = _FakeModel({"rate_hz": 32.0, "freq_hz": 20.0})
    ref_view = true_model.simulate(_FakeSim(seed=100, n_steps=1000, n_units=12)).to_jnwb()
    target = jj.extract_raster_target(ref_view, window_s=(0.0, 1.0), bin_ms=50.0)
    assert target.signal_class == "spikes"
    assert target.n_units == 12

    sim_fn = jj.make_jaxfne_simulator(_FakeModel(), _FakeSim(n_steps=1000, n_units=12))
    res = jj.fit_raster_agsdr(
        sim_fn,
        target,
        parameters={"rate_hz": (5.0, 60.0)},
        alpha_levels=(0.2, 0.5, 0.85),
        generations=6,
        population_size=6,
        common_random_numbers=True,
        include_random_null=True,
        rng=42,
    )
    assert res.signal_class == "spikes"
    assert len(res.alpha_runs) == 3
    assert [r.alpha for r in res.alpha_runs] == [0.2, 0.5, 0.85]
    assert res.best_alpha in (0.2, 0.5, 0.85)
    assert abs(res.best_parameters["rate_hz"] - 32.0) < 8.0
    assert res.random_null_best_loss is not None
    assert math.isfinite(res.best_loss)
    # Determinism check
    res2 = jj.fit_raster_agsdr(
        sim_fn,
        target,
        parameters={"rate_hz": (5.0, 60.0)},
        alpha_levels=(0.2, 0.5, 0.85),
        generations=6,
        population_size=6,
        common_random_numbers=True,
        include_random_null=True,
        rng=42,
    )
    assert res2.best_parameters == res.best_parameters
    assert res2.best_loss == res.best_loss
    assert res.to_dict()["best_alpha"] == res.best_alpha


def test_lfp_agsdr_gain_invariant_and_relative_proxy_refuses_amplitude() -> None:
    true_model = _FakeModel({"rate_hz": 12.0, "freq_hz": 42.0})
    # Target generated at gain = 1.0, simulator uses gain = 17.5 (uncalibrated RELATIVE_PROXY)
    ref_view = true_model.simulate(_FakeSim(seed=7, n_steps=1000, contact_gain=1.0)).to_jnwb()
    target = jj.extract_lfp_target(
        ref_view.lfp_proxy, ref_view.fs_hz, freq_range_hz=(5.0, 100.0), unit="RELATIVE_PROXY", channel_axis=1
    )
    assert target.signal_class == "lfp"

    # Amplitude loss MUST be refused on RELATIVE_PROXY
    with pytest.raises(ValueError, match="RELATIVE_PROXY"):
        jj.score_lfp_fit(ref_view, target, allow_amplitude_loss=True)

    sim_fn = jj.make_jaxfne_simulator(
        _FakeModel(), _FakeSim(n_steps=1000, contact_gain=17.5, field_level="RELATIVE_PROXY")
    )
    res = jj.fit_lfp_agsdr(
        sim_fn,
        target,
        parameters={"freq_hz": (10.0, 80.0)},
        alpha_levels=(0.25, 0.65, 0.9),
        generations=6,
        population_size=6,
        common_random_numbers=True,
        include_random_null=True,
        rng=123,
    )
    assert res.signal_class == "lfp"
    assert len(res.alpha_runs) == 3
    assert abs(res.best_parameters["freq_hz"] - 42.0) < 6.0
    assert res.best_evaluation is not None
    assert res.best_evaluation.amplitude_loss_used is False
    assert res.best_evaluation.field_level == "RELATIVE_PROXY"


def test_multimodal_agsdr_keeps_modalities_separate() -> None:
    true_model = _FakeModel({"rate_hz": 28.0, "freq_hz": 30.0})
    ref_view = true_model.simulate(_FakeSim(seed=9, n_steps=1000, n_units=10, contact_gain=3.0)).to_jnwb()
    r_target = jj.extract_raster_target(ref_view, window_s=(0.0, 1.0), bin_ms=50.0)
    l_target = jj.extract_lfp_target(
        ref_view.lfp_proxy, ref_view.fs_hz, freq_range_hz=(5.0, 80.0), unit="RELATIVE_PROXY", channel_axis=1
    )
    sim_fn = jj.make_jaxfne_simulator(_FakeModel(), _FakeSim(n_steps=1000, n_units=10, contact_gain=7.0))
    res = jj.fit_multimodal_agsdr(
        sim_fn,
        r_target,
        l_target,
        parameters={"rate_hz": (5.0, 60.0), "freq_hz": (10.0, 70.0)},
        raster_weight=0.5,
        lfp_weight=0.5,
        alpha_levels=(0.3, 0.7),
        generations=5,
        population_size=6,
        common_random_numbers=True,
        rng=77,
    )
    assert res.signal_class == "multimodal_scalar_loss"
    assert res.best_evaluation is not None
    assert set(res.best_evaluation.components.keys()) == {"raster", "lfp"}
    assert res.best_evaluation.diagnostics["raster_eval"]["signal_class"] == "spikes"
    assert res.best_evaluation.diagnostics["lfp_eval"]["signal_class"] == "lfp"
    assert abs(res.best_parameters["freq_hz"] - 30.0) < 10.0


def test_agsdr_optimize_log_scale_and_validation_guards() -> None:
    def _obj(params: dict[str, float], _seed: int) -> float:
        return (math.log(params["gain"]) - math.log(0.05)) ** 2

    run = jj.agsdr_optimize(
        _obj,
        {"gain": (0.001, 1.0, "log")},
        alpha=0.65,
        generations=10,
        population_size=8,
        rng=5,
    )
    assert abs(run.best_parameters["gain"] - 0.05) < 0.02

    with pytest.raises(ValueError, match="alpha"):
        jj.agsdr_optimize(_obj, {"gain": (0.01, 1.0)}, alpha=0.0)
    with pytest.raises(ValueError, match="alpha"):
        jj.agsdr_optimize(_obj, {"gain": (0.01, 1.0)}, alpha=1.5)
    with pytest.raises(ValueError, match="lo > 0"):
        jj.agsdr_optimize(_obj, {"gain": (0.0, 1.0, "log")})
    with pytest.raises(ValueError, match="lo < hi"):
        jj.agsdr_optimize(_obj, {"gain": (2.0, 1.0)})
    with pytest.raises(ValueError, match="non-finite"):
        jj.agsdr_optimize(lambda _p, _s: float("nan"), {"x": (0.0, 1.0)})

    # Indexed unit-count mismatch must raise
    tgt = jj.extract_raster_target([np.array([0.1, 0.2]), np.array([0.3])], window_s=(0.0, 0.5), bin_ms=50.0)
    with pytest.raises(ValueError, match="indexed"):
        jj.score_raster_fit([np.array([0.1])], tgt, match_units="indexed")


def test_make_jaxfne_simulator_frozen_dataclass_and_emitter_params() -> None:
    @dataclass(frozen=True)
    class _FrozenRuntime:
        seed: int = 0

    @dataclass(frozen=True)
    class _FrozenSim:
        seed: int = 0
        fs_hz: float = 1000.0
        n_steps: int = 100
        runtime: _FrozenRuntime | None = None

        def __post_init__(self) -> None:
            if self.runtime is not None and self.runtime.seed not in (0, self.seed):
                raise ValueError(
                    f"runtime.seed ({self.runtime.seed}) != simulation.seed ({self.seed})"
                )

    class _EmitterModel:
        def __init__(self, rate_hz: float = 10.0) -> None:
            self.rate_hz = rate_hz

        def with_emitter_parameters(self, **params: float) -> "_EmitterModel":
            return _EmitterModel(rate_hz=float(params.get("rate_hz", self.rate_hz)))

        def simulate(self, simulation: _FrozenSim) -> dict[str, Any]:
            rt_seed = None if simulation.runtime is None else simulation.runtime.seed
            return {
                "seed": simulation.seed,
                "rt_seed": rt_seed,
                "rate_hz": self.rate_hz,
                "fs_hz": simulation.fs_hz,
            }

    sim_fn = jj.make_jaxfne_simulator(_EmitterModel(), _FrozenSim(seed=1))
    out_a = sim_fn({"rate_hz": 25.0}, 11)
    out_b = sim_fn({"rate_hz": 40.0}, 29)
    assert out_a == {"seed": 11, "rt_seed": None, "rate_hz": 25.0, "fs_hz": 1000.0}
    assert out_b == {"seed": 29, "rt_seed": None, "rate_hz": 40.0, "fs_hz": 1000.0}
    out_default = sim_fn({"rate_hz": 15.0}, None)
    assert out_default["seed"] == 1
    assert out_default["rate_hz"] == 15.0

    # Sync non-zero runtime.seed alongside simulation.seed (jaxfne >= 0.5.19 contract)
    sim_rt_fn = jj.make_jaxfne_simulator(
        _EmitterModel(), _FrozenSim(seed=7, runtime=_FrozenRuntime(seed=7))
    )
    out_rt = sim_rt_fn({"rate_hz": 20.0}, 42)
    assert out_rt == {"seed": 42, "rt_seed": 42, "rate_hz": 20.0, "fs_hz": 1000.0}


def test_score_lfp_fit_weak_beside_strong_channel_is_finite() -> None:
    rng = np.random.default_rng(19)
    t = np.arange(1000, dtype=np.float64) / 1000.0
    strong = 1e2 * np.sin(2.0 * np.pi * 20.0 * t)
    weak = 1e-12 * (np.sin(2.0 * np.pi * 40.0 * t) + 0.1 * rng.normal(size=t.size))
    lfp = np.column_stack([strong, weak])
    target = jj.extract_lfp_target(lfp, 1000.0, freq_range_hz=(5.0, 100.0), unit="RELATIVE_PROXY", channel_axis=1)
    ev = jj.score_lfp_fit(lfp, target, fs_hz=1000.0, channel_axis=1)
    assert math.isfinite(ev.loss)
    assert all(math.isfinite(v) for v in ev.components.values())


def test_review_p1_regressions(tmp_path: Path) -> None:
    import datetime
    import pynwb

    # 1. Corrupt JSON in nwb.notes must raise ValueError (S9)
    nwb = pynwb.NWBFile(
        session_description="corrupt notes",
        identifier="corrupt-notes-1",
        session_start_time=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        notes="{not valid json",
    )
    corrupt_path = tmp_path / "corrupt.nwb"
    with pynwb.NWBHDF5IO(str(corrupt_path), "w") as io:
        io.write(nwb)
    with pytest.raises(ValueError, match="corrupt JSON"):
        jj.read_simulation_view_nwb(corrupt_path)

    # 2. Spike-only round-trip preserves t0_s, n_steps, unit_ids; SimulationView freezes arrays
    raw_spike = np.array([0.5, 0.7])
    view = jj.SimulationView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.25,
        n_steps=1200,
        spike_times_s=(raw_spike,),
        lfp_proxy=None,
    )
    assert not view.spike_times_s[0].flags.writeable
    sp_path = tmp_path / "spike_only.nwb"
    jj.write_simulation_view_nwb(view, dst=sp_path, verify=True)
    loaded_sp = jj.read_simulation_view_nwb(sp_path)
    assert loaded_sp.t0_s == 0.25
    assert loaded_sp.n_steps == 1200
    assert loaded_sp.metadata["unit_ids"] == [0]

    # 3. Fail-closed amplitude guard on field_level=None, missing sim_unit, and unit mismatch
    t = np.arange(1000, dtype=np.float64) / 1000.0
    sig = np.sin(2.0 * np.pi * 20.0 * t)[:, None]
    tgt_v = jj.extract_lfp_target(sig, 1000.0, freq_range_hz=(5.0, 80.0), nperseg=256, unit="V", channel_axis=1)
    assert tgt_v.nperseg == 256
    # Same data with nperseg=256 must score 0.0 (not mismatched nperseg=1024)
    ev_self = jj.score_lfp_fit(sig, tgt_v, fs_hz=1000.0, channel_axis=1)
    assert ev_self.loss < 1e-12

    untyped_view = jj.SimulationView(
        fs_hz=1000.0, dt_ms=1.0, t0_s=0.0, n_steps=1000, spike_times_s=(np.array([], dtype=np.float64),), lfp_proxy=sig, field_level=None
    )
    with pytest.raises(ValueError, match="calibrated unit"):
        jj.score_lfp_fit(untyped_view, tgt_v, allow_amplitude_loss=True)
    with pytest.raises(ValueError, match="calibrated unit"):
        jj.score_lfp_fit(sig, tgt_v, fs_hz=1000.0, allow_amplitude_loss=True, channel_axis=1)
    with pytest.raises(ValueError, match="unit mismatch"):
        jj.score_lfp_fit(sig, tgt_v, fs_hz=1000.0, allow_amplitude_loss=True, sim_unit="uV", channel_axis=1)
    ev_amp_ok = jj.score_lfp_fit(sig, tgt_v, fs_hz=1000.0, allow_amplitude_loss=True, sim_unit="volts", channel_axis=1)
    assert ev_amp_ok.amplitude_loss_used is True
    assert ev_amp_ok.components["amplitude"] < 1e-12

    # 4. Out-of-range frequency grid & mismatched waveform length must raise
    short_sig = sig[:100]
    with pytest.raises(ValueError, match="does not cover target grid"):
        jj.score_lfp_fit(short_sig, tgt_v, fs_hz=1000.0, channel_axis=1)
    with pytest.raises(ValueError, match="matching lengths"):
        jj.score_lfp_fit(sig[:512], tgt_v, fs_hz=1000.0, weights={"waveform": 0.5}, channel_axis=1)

    # 5. Undefined raster components: silent sim penalized, undefined target omitted (not 0.0)
    dense = [np.linspace(0.05, 0.95, 20), np.linspace(0.07, 0.97, 20)]
    tgt_1tr = jj.extract_raster_target(dense, window_s=(0.0, 1.0), bin_ms=50.0)
    ev_silent = jj.score_raster_fit([np.array([]), np.array([])], tgt_1tr)
    assert math.isnan(ev_silent.components["fano"])
    assert "fano" in ev_silent.diagnostics["omitted_target_components"]
    assert ev_silent.components["cv_isi"] >= 1.0
    assert "cv_isi" in ev_silent.diagnostics["undefined_sim_components"]

    # 6. Event-locked fit_raster_agsdr and matched total random-null budget
    ev_spikes = [np.array([0.45, 0.55, 0.65, 1.45, 1.55, 1.65])]
    ev_target = jj.extract_raster_target(ev_spikes, window_s=(-0.1, 0.3), bin_ms=50.0, onsets_s=[0.5, 1.5])
    sim_fn = jj.make_jaxfne_simulator(_FakeModel(), _FakeSim(n_steps=2000, n_units=4))
    res_ev = jj.fit_raster_agsdr(
        sim_fn,
        ev_target,
        parameters={"rate_hz": (5.0, 40.0)},
        alpha_levels=(0.25, 0.75),
        generations=3,
        population_size=4,
        window_s=(-0.1, 0.3),
        onsets_s=[0.5, 1.5],
        common_random_numbers=True,
        include_random_null=True,
        rng=99,
    )
    assert res_ev.diagnostics["random_null_evals"] == res_ev.diagnostics["total_agsdr_evals"]
    assert res_ev.diagnostics["total_agsdr_evals"] == sum(r.n_evals for r in res_ev.alpha_runs)

    # 7. Raw Signals without converter raises TypeError naming to_jnwb_fn
    @dataclass
    class _RawSignals:
        time_ms: np.ndarray
        spikes: np.ndarray

    class _RawModel:
        def with_parameters(self, _params: dict[str, float]) -> "_RawModel":
            return self

        def simulate(self, _sim: Any) -> _RawSignals:
            return _RawSignals(time_ms=np.array([0.0, 1.0]), spikes=np.zeros((2, 1)))

    raw_sim_fn = jj.make_jaxfne_simulator(_RawModel(), _FakeSim())
    with pytest.raises(TypeError, match="to_jnwb_fn"):
        raw_sim_fn({"rate_hz": 10.0}, 1)

    # 8. Log bounds never exceed hi by 1 ulp
    run_log = jj.agsdr_optimize(
        lambda p, _s: 0.0 if p["x"] <= 10.0 else 1e9,
        {"x": (0.1, 10.0, "log")},
        generations=4,
        population_size=5,
        rng=3,
    )
    assert run_log.best_parameters["x"] <= 10.0
    assert run_log.best_parameters["x"] >= 0.1
    assert "gen_best_parameters" in run_log.history[0]
    assert "gen_best_seed" in run_log.history[0]

    # 9. Spike-only trial file round-trips concatenated t0_s=0.0 and summed n_steps
    @dataclass(frozen=True)
    class _TrialsWrap:
        fs_hz: float
        dt_ms: float
        t0_s: float
        n_steps: int
        trial_ids: tuple[str, ...]
        condition_labels: tuple[str, ...]
        views: tuple[jj.SimulationView, ...]

    tv0 = jj.SimulationView(
        fs_hz=1000.0, dt_ms=1.0, t0_s=-0.5, n_steps=1000, spike_times_s=(np.array([-0.2, 0.1]),)
    )
    tv1 = jj.SimulationView(
        fs_hz=1000.0, dt_ms=1.0, t0_s=-0.5, n_steps=1000, spike_times_s=(np.array([-0.1, 0.2]),)
    )
    tr_path = tmp_path / "spike_trials.nwb"
    jj.write_simulation_view_nwb(
        _TrialsWrap(
            fs_hz=1000.0,
            dt_ms=1.0,
            t0_s=-0.5,
            n_steps=1000,
            trial_ids=("t0", "t1"),
            condition_labels=("a", "b"),
            views=(tv0, tv1),
        ),
        dst=tr_path,
        verify=True,
    )
    loaded_tr = jj.read_simulation_view_nwb(tr_path)
    assert loaded_tr.t0_s == 0.0
    assert loaded_tr.n_steps == 2000
    assert len(loaded_tr.metadata["trials"]) == 2

    # 9b. Single-element trials=[tv0] list also re-bases t0_s to 0.0
    tr1_path = tmp_path / "spike_trial_one.nwb"
    jj.write_simulation_view_nwb(tv0, trials=[tv0], dst=tr1_path, verify=True)
    loaded_tr1 = jj.read_simulation_view_nwb(tr1_path)
    assert loaded_tr1.t0_s == 0.0
    assert loaded_tr1.n_steps == 1000

    # 10. CALIBRATED jaxfne view accepts matching sim_unit and metadata['lfp_proxy_unit'], refuses conflict
    cal_view = jj.SimulationView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=1000,
        spike_times_s=(np.array([], dtype=np.float64),),
        lfp_proxy=sig,
        field_level="CALIBRATED",
        metadata={"lfp_proxy_unit": "V"},
    )
    ev_cal_meta = jj.score_lfp_fit(cal_view, tgt_v, allow_amplitude_loss=True)
    assert ev_cal_meta.amplitude_loss_used is True
    ev_cal_kw = jj.score_lfp_fit(cal_view, tgt_v, allow_amplitude_loss=True, sim_unit="V")
    assert ev_cal_kw.amplitude_loss_used is True
    with pytest.raises(ValueError, match="conflicting simulation units"):
        jj.score_lfp_fit(cal_view, tgt_v, allow_amplitude_loss=True, sim_unit="mV")

    # 11. Zero positively weighted finite components must raise (never return perfect 0.0)
    with pytest.raises(ValueError, match="no positively weighted scoring component is finite"):
        jj.score_raster_fit(
            [np.array([0.1, 0.2]), np.array([0.3])],
            tgt_1tr,
            weights={"psth": 0.0, "unit_rates": 0.0, "cv_isi": 0.0, "fano": 1.0},
        )


@pytest.mark.parametrize("bad_weight", [-1.0, float("nan"), float("inf")])
def test_score_rejects_invalid_weights(bad_weight: float) -> None:
    tgt_r = jj.extract_raster_target([np.array([0.1, 0.2])], window_s=(0.0, 0.5), bin_ms=50.0)
    with pytest.raises(ValueError, match="finite and non-negative"):
        jj.score_raster_fit([np.array([0.1, 0.2])], tgt_r, weights={"psth": bad_weight})

    t = np.arange(500, dtype=np.float64) / 1000.0
    lfp = np.sin(2.0 * np.pi * 20.0 * t)[:, None]
    tgt_l = jj.extract_lfp_target(lfp, 1000.0, freq_range_hz=(5.0, 80.0), unit="RELATIVE_PROXY", channel_axis=1)
    with pytest.raises(ValueError, match="finite and non-negative"):
        jj.score_lfp_fit(lfp, tgt_l, fs_hz=1000.0, weights={"rel_log_psd": bad_weight}, channel_axis=1)
