"""Tests for ``jnwb.jaxfne`` simulation-view to NWB conversion."""

from __future__ import annotations

import ast
import datetime
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pynwb
import pytest

import jnwb
from jnwb.jaxfne import (
    SimulationTrialsLike,
    SimulationViewLike,
    write_simulation_view_nwb,
)
from jnwb.nwb_write import UndeclaredUnitError, verify_nwb
from jnwb.testing.ground_truth import GroundTruthSpec, build_ground_truth_nwb


@dataclass
class _DummyView:
    fs_hz: float
    dt_ms: float
    t0_s: float
    n_steps: int
    spike_times_s: Any
    V_m: Any = None
    sources: Any = None
    lfp_proxy: Any = None
    csd_proxy: Any = None
    phi_e_proxy: Any = None
    contact_depths: Any = None
    field_level: str | None = "RELATIVE_PROXY"
    field_calibration: Any = None
    representation: Any = "rate_and_spikes"
    neuron_metadata: Any = None
    metadata: Any = None


@dataclass
class _DummyTrials:
    fs_hz: float
    dt_ms: float
    t0_s: float
    n_steps: int
    trial_ids: list[Any]
    condition_labels: list[Any]
    views: list[_DummyView]


def _view_from_ground_truth(tmp_path: Path) -> tuple[_DummyView, list[np.ndarray], np.ndarray]:
    spec = GroundTruthSpec(
        fs_hz=1000.0,
        duration_s=1.0,
        n_channels=4,
        unit_rates_hz=(8.0, 12.0),
        unit_layers=("L2/3", "L5"),
        unit_kappa=(0.0, 1.5),
        unit_preferred_phase_rad=(0.0, 0.5),
        lfp_unit="RELATIVE_PROXY",
        lfp_amplitude_v=None,
    )
    gt_nwb, _gt = build_ground_truth_nwb(spec, rng=42)
    lfp = np.asarray(gt_nwb.acquisition["lfp"].data[:], dtype=np.float64)
    spikes = [
        np.asarray(gt_nwb.units["spike_times"][i], dtype=np.float64)
        for i in range(len(gt_nwb.units))
    ]
    n_steps = lfp.shape[0]
    view = _DummyView(
        fs_hz=spec.fs_hz,
        dt_ms=1000.0 / spec.fs_hz,
        t0_s=0.0,
        n_steps=n_steps,
        spike_times_s=spikes,
        V_m=lfp[:, :2] * 0.1,
        sources=lfp[:, :2] * 0.05,
        lfp_proxy=lfp,
        csd_proxy=np.diff(lfp, n=2, axis=1),
        phi_e_proxy=lfp * 0.5,
        contact_depths=np.linspace(0.0, 1.0, spec.n_channels),
        field_level="RELATIVE_PROXY",
        field_calibration={"scale": 1.0},
        representation="ground_truth_proxy",
        neuron_metadata={"layers": list(spec.unit_layers)},
        metadata={"source": "ground_truth_fixture", "V_m_unit": "mV"},
    )
    return view, spikes, lfp


def test_protocols_match_dummy_objects() -> None:
    view = _DummyView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=100,
        spike_times_s=[np.array([0.01, 0.05])],
    )
    trials = _DummyTrials(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=100,
        trial_ids=[0],
        condition_labels=["cond_a"],
        views=[view],
    )
    assert isinstance(view, SimulationViewLike)
    assert isinstance(trials, SimulationTrialsLike)
    assert jnwb.jaxfne.write_simulation_view_nwb is write_simulation_view_nwb


def test_single_view_ground_truth_roundtrip_and_no_electrodes(tmp_path: Path) -> None:
    view, planted_spikes, planted_lfp = _view_from_ground_truth(tmp_path)
    out = tmp_path / "sim_single.nwb"

    report = write_simulation_view_nwb(
        view,
        dst=out,
        session_description="ground-truth simulation view",
    )
    assert report.ok
    assert verify_nwb(out).ok

    with pynwb.NWBHDF5IO(out, "r") as io:
        nwb = io.read()
        assert nwb.session_description == "SYNTHETIC: ground-truth simulation view"
        assert nwb.identifier.startswith("simview-")
        assert nwb.electrodes is None

        notes = json.loads(nwb.notes)
        assert notes["synthetic"] is True
        assert notes["field_level"] == "RELATIVE_PROXY"
        assert notes["dt_ms"] == 1.0
        assert notes["fs_hz"] == 1000.0
        assert notes["representation"] == "ground_truth_proxy"
        assert len(notes["contact_depths"]) == 4

        for name in ("lfp_proxy", "csd_proxy", "phi_e_proxy", "V_m", "sources"):
            series = nwb.acquisition[name]
            assert type(series) is pynwb.TimeSeries
            assert not isinstance(series, pynwb.ecephys.ElectricalSeries)

        np.testing.assert_allclose(nwb.acquisition["lfp_proxy"].data[:], planted_lfp)
        assert nwb.acquisition["lfp_proxy"].unit == "RELATIVE_PROXY"
        assert nwb.acquisition["csd_proxy"].unit == "RELATIVE_PROXY"
        assert nwb.acquisition["phi_e_proxy"].unit == "RELATIVE_PROXY"
        assert nwb.acquisition["V_m"].unit == "mV"
        assert nwb.acquisition["sources"].unit == "RELATIVE_PROXY"

        assert len(nwb.units) == len(planted_spikes)
        for idx, expected in enumerate(planted_spikes):
            got = np.asarray(nwb.units["spike_times"][idx], dtype=np.float64)
            assert got.dtype == np.float64
            np.testing.assert_allclose(got, expected)

    # Deterministic identifier across identical calls.
    out2 = tmp_path / "sim_single_2.nwb"
    write_simulation_view_nwb(
        view,
        dst=out2,
        session_description="ground-truth simulation view",
    )
    with pynwb.NWBHDF5IO(out, "r") as io1, pynwb.NWBHDF5IO(out2, "r") as io2:
        assert io1.read().identifier == io2.read().identifier


def test_trials_roundtrip_and_spike_shifting(tmp_path: Path) -> None:
    dt_ms = 1.0
    n_steps = 500  # dur_s = 0.5
    dur_s = n_steps * (dt_ms / 1000.0)
    t0 = 0.1
    v0 = _DummyView(
        fs_hz=1000.0,
        dt_ms=dt_ms,
        t0_s=t0,
        n_steps=n_steps,
        spike_times_s=[np.array([0.25, 0.15]), np.array([0.4])],
        lfp_proxy=np.ones((n_steps, 2), dtype=np.float64) * 1.0,
        field_level="RELATIVE_PROXY",
    )
    v1 = _DummyView(
        fs_hz=1000.0,
        dt_ms=dt_ms,
        t0_s=t0,
        n_steps=n_steps,
        spike_times_s=[np.array([0.2]), np.array([0.35])],
        lfp_proxy=np.ones((n_steps, 2), dtype=np.float64) * 2.0,
        field_level="RELATIVE_PROXY",
    )
    trials = _DummyTrials(
        fs_hz=1000.0,
        dt_ms=dt_ms,
        t0_s=t0,
        n_steps=n_steps,
        trial_ids=[10, 20],
        condition_labels=["std", "odd"],
        views=[v0, v1],
    )

    out = tmp_path / "sim_trials.nwb"
    report = write_simulation_view_nwb(trials, dst=out)
    assert report.ok
    assert verify_nwb(out).ok

    ev = jnwb.events(out, code_column="condition_label")
    assert list(ev.codes) == ["std", "odd"]
    np.testing.assert_allclose(ev.onsets, [0.0, dur_s])

    with pynwb.NWBHDF5IO(out, "r") as io:
        nwb = io.read()
        assert nwb.electrodes is None
        lfp = nwb.acquisition["lfp_proxy"].data[:]
        assert lfp.shape == (2 * n_steps, 2)
        np.testing.assert_allclose(lfp[:n_steps], 1.0)
        np.testing.assert_allclose(lfp[n_steps:], 2.0)

        u0 = np.asarray(nwb.units["spike_times"][0], dtype=np.float64)
        u1 = np.asarray(nwb.units["spike_times"][1], dtype=np.float64)
        np.testing.assert_allclose(u0, [0.15 - t0, 0.25 - t0, 0.2 + dur_s - t0])
        np.testing.assert_allclose(u1, [0.4 - t0, 0.35 + dur_s - t0])

    # Passing trials= alongside a single view also works.
    out_kw = tmp_path / "sim_trials_kw.nwb"
    report_kw = write_simulation_view_nwb(v0, dst=out_kw, trials=trials)
    assert report_kw.ok


@pytest.mark.parametrize("proxy_field", ["lfp_proxy", "csd_proxy", "phi_e_proxy"])
@pytest.mark.parametrize("bad_level", [None, "", "   "])
def test_undeclared_unit_error_on_missing_field_level(
    tmp_path: Path, proxy_field: str, bad_level: str | None
) -> None:
    kwargs: dict[str, Any] = {
        "fs_hz": 1000.0,
        "dt_ms": 1.0,
        "t0_s": 0.0,
        "n_steps": 50,
        "spike_times_s": [],
        "field_level": bad_level,
        proxy_field: np.zeros((50, 2), dtype=np.float64),
    }
    view = _DummyView(**kwargs)
    with pytest.raises(UndeclaredUnitError):
        write_simulation_view_nwb(view, dst=tmp_path / "bad.nwb")


def test_subprocess_isolation_without_jaxfne_installed(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    script = tmp_path / "run_isolated.py"
    out = tmp_path / "isolated.nwb"
    script.write_text(
        "\n".join(
            [
                "import sys",
                "from dataclasses import dataclass",
                "import numpy as np",
                "sys.modules['jaxfne'] = None",
                "import jnwb",
                "@dataclass",
                "class V:",
                "    fs_hz: float = 1000.0",
                "    dt_ms: float = 1.0",
                "    t0_s: float = 0.0",
                "    n_steps: int = 20",
                "    spike_times_s: object = None",
                "    V_m: object = None",
                "    sources: object = None",
                "    lfp_proxy: object = None",
                "    csd_proxy: object = None",
                "    phi_e_proxy: object = None",
                "    contact_depths: object = None",
                "    field_level: str = 'RELATIVE_PROXY'",
                "    field_calibration: object = None",
                "    representation: object = 'isolated'",
                "    neuron_metadata: object = None",
                "    metadata: object = None",
                "v = V(spike_times_s=[np.array([0.005])], lfp_proxy=np.zeros((20, 2)))",
                f"rep = jnwb.jaxfne.write_simulation_view_nwb(v, dst={str(out)!r})",
                "assert rep.ok",
            ]
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root)
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}"
    assert out.exists()


def test_zero_external_jaxfne_imports_in_jnwb_tree() -> None:
    pkg_root = Path(__file__).resolve().parents[1] / "jnwb"
    offenders: list[str] = []
    for py_path in sorted(pkg_root.rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "jaxfne" or alias.name.startswith("jaxfne."):
                        offenders.append(f"{py_path}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module and (
                    node.module == "jaxfne" or node.module.startswith("jaxfne.")
                ):
                    offenders.append(f"{py_path}:{node.lineno}: from {node.module}")
    assert not offenders, f"Forbidden jaxfne imports found: {offenders}"


def test_multitrial_validation_units_session_start_time_lineage_and_unit_columns(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    v0 = _DummyView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=20,
        spike_times_s=[np.array([0.005]), np.array([0.01])],
        lfp_proxy=np.zeros((20, 2), dtype=np.float64),
        sources=np.ones((20, 2), dtype=np.float64),
        field_level="mV",
        neuron_metadata={"layers": ["L2/3", "L5"], "cell_type": ["exc", "inh"]},
        metadata={"sources_unit": "nA/mm^3"},
    )
    # 1. Per-trial fs_hz mismatch, field_level mismatch, n_steps mismatch, trial_ids length mismatch
    v_bad_fs = _DummyView(fs_hz=500.0, dt_ms=2.0, t0_s=0.0, n_steps=20, spike_times_s=[[], []], lfp_proxy=np.zeros((20, 2)), field_level="mV")
    with pytest.raises(ValueError, match="fs_hz"):
        write_simulation_view_nwb(v0, dst=tmp_path / "bad_fs.nwb", trials=[v0, v_bad_fs])

    v_bad_lvl = _DummyView(fs_hz=1000.0, dt_ms=1.0, t0_s=0.0, n_steps=20, spike_times_s=[[], []], lfp_proxy=np.zeros((20, 2)), field_level="uV")
    with pytest.raises(ValueError, match="field_level"):
        write_simulation_view_nwb(v0, dst=tmp_path / "bad_lvl.nwb", trials=[v0, v_bad_lvl])

    v_bad_len = _DummyView(fs_hz=1000.0, dt_ms=1.0, t0_s=0.0, n_steps=20, spike_times_s=[[], []], lfp_proxy=np.zeros((15, 2)), field_level="mV")
    with pytest.raises(ValueError, match="n_steps"):
        write_simulation_view_nwb(v_bad_len, dst=tmp_path / "bad_len.nwb")

    bad_trials = _DummyTrials(fs_hz=1000.0, dt_ms=1.0, t0_s=0.0, n_steps=20, trial_ids=[0, 1], condition_labels=["a"], views=[v0])
    with pytest.raises(ValueError, match="trial_ids"):
        write_simulation_view_nwb(bad_trials, dst=tmp_path / "bad_ids.nwb")

    # 2. Naive session_start_time refused; explicit tz-aware session_start_time, sources_unit, lineage, and units columns preserved
    with pytest.raises(ValueError, match="timezone-aware"):
        write_simulation_view_nwb(v0, dst=tmp_path / "naive.nwb", session_start_time=datetime(2026, 6, 1))

    ts = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    out = tmp_path / "full_v2.nwb"
    rep = write_simulation_view_nwb(v0, dst=out, session_start_time=ts)
    assert rep.ok
    with pynwb.NWBHDF5IO(out, "r") as io:
        nwb = io.read()
        assert nwb.session_start_time == ts
        assert nwb.acquisition["sources"].unit == "nA/mm^3"
        notes = json.loads(nwb.notes)
        assert notes["schema"] == "jnwb.jaxfne.v2"
        assert notes["source_type"] == "_DummyView"
        assert notes["n_trials"] == 1
        assert list(nwb.units["layers"][:]) == ["L2/3", "L5"]
        assert list(nwb.units["cell_type"][:]) == ["exc", "inh"]


def test_xfer08_lossless_adex2comp_units_roundtrip_and_unsupported_refusal(tmp_path: Path) -> None:
    """XFER-08: lossless 2-comp persistence, declared units, round-trip check, and unsupported-field refusal."""
    rng = np.random.default_rng(7)
    n, u = 12, 2
    vd = rng.normal(-64.0, 2.0, size=(n, u))
    iax_s = rng.normal(0.0, 5.0, size=(n, u))
    iax_r = rng.normal(0.0, 5.0, size=(n, u))
    iax_a = rng.normal(0.0, 3.0, size=(n, u))
    ires = rng.normal(0.0, 1.0, size=(n, u))
    q = rng.normal(0.5, 0.2, size=(n, u))

    @dataclass
    class _AdEx2CompView(_DummyView):
        V_d: Any = None
        I_ax_solved: Any = None
        I_ax_raw: Any = None
        I_ax_active: Any = None
        I_reset: Any = None
        q: Any = None

    meta_ok = {
        "V_m_unit": "mV",
        "V_d_unit": "mV",
        "I_ax_solved_unit": "pA",
        "I_ax_raw_unit": "pA",
        "I_ax_active_unit": "pA",
        "I_reset_unit": "pA",
        "q_unit": "dimensionless",
    }
    v_ok = _AdEx2CompView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.004]), np.array([0.008])),
        V_m=rng.normal(-65.0, 2.0, size=(n, u)),
        V_d=vd,
        I_ax_solved=iax_s,
        I_ax_raw=iax_r,
        I_ax_active=iax_a,
        I_reset=ires,
        q=q,
        field_level=None,
        metadata=meta_ok,
    )
    out = tmp_path / "adex2comp.nwb"
    rep = write_simulation_view_nwb(v_ok, dst=out, verify=True)
    assert rep.ok is True
    with pynwb.NWBHDF5IO(out, "r") as io:
        nwb = io.read()
        expected = {
            "V_d": (vd, "mV"),
            "I_ax_solved": (iax_s, "pA"),
            "I_ax_raw": (iax_r, "pA"),
            "I_ax_active": (iax_a, "pA"),
            "I_reset": (ires, "pA"),
            "q": (q, "dimensionless"),
        }
        for name, (arr, unit) in expected.items():
            assert name in nwb.acquisition, f"Missing {name} in NWB acquisition"
            assert nwb.acquisition[name].unit == unit
            np.testing.assert_allclose(nwb.acquisition[name].data[:], arr, rtol=1e-12, atol=0.0)

    # Missing unit for any 2-comp/modal field must raise UndeclaredUnitError (no file written).
    v_no_unit = _AdEx2CompView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.004]), np.array([0.008])),
        V_d=vd,
        field_level=None,
        metadata={},
    )
    bad_unit_path = tmp_path / "no_unit.nwb"
    with pytest.raises(UndeclaredUnitError, match="V_d_unit"):
        write_simulation_view_nwb(v_no_unit, dst=bad_unit_path)
    assert not bad_unit_path.exists()

    # Unknown non-None field on view must be refused explicitly (no silent drop, no file written).
    @dataclass
    class _UnsupportedFieldView(_DummyView):
        I_syn_dend: Any = None

    v_unsup = _UnsupportedFieldView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.004]), np.array([0.008])),
        I_syn_dend=np.zeros((n, u)),
    )
    unsup_path = tmp_path / "unsup.nwb"
    with pytest.raises(ValueError, match="I_syn_dend"):
        write_simulation_view_nwb(v_unsup, dst=unsup_path)
    assert not unsup_path.exists()


def test_xfer11_trials_batch_metadata_source_contract_and_container_refusal(tmp_path: Path) -> None:
    """XFER-11: persist batch_id/trials metadata, source_contract unit fallback, and refuse unknown trials attrs."""

    @dataclass
    class _BatchTrials(_DummyTrials):
        batch_id: str | None = None
        metadata: dict[str, Any] | None = None

    @dataclass
    class _UnsupportedTrials(_BatchTrials):
        extra_trial_weights: Any = None

    n, u = 10, 2
    v0 = _DummyView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.002]), np.array([0.006])),
        V_m=np.linspace(-65.0, -58.0, n * u).reshape(n, u),
        sources=np.linspace(0.0, 1.0, n * u).reshape(n, u),
        metadata={"V_m_unit": "mV", "source_contract": {"unit": "pA"}},
    )
    v1 = _DummyView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.003]), np.array([0.007])),
        V_m=np.linspace(-64.0, -57.0, n * u).reshape(n, u),
        sources=np.linspace(0.5, 1.5, n * u).reshape(n, u),
        metadata={"V_m_unit": "mV", "source_contract": {"unit": "pA"}},
    )

    trials_a = _BatchTrials(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        trial_ids=["t0", "t1"],
        condition_labels=["ctrl", "stim"],
        views=[v0, v1],
        batch_id="batch-2026-12-08",
        metadata={"protocol": "macaque_6L", "seed": 7},
    )
    out_a = tmp_path / "batch_a.nwb"
    write_simulation_view_nwb(trials_a, dst=out_a, verify=True)

    with pynwb.NWBHDF5IO(str(out_a), "r") as io:
        read_a = io.read()
        notes_a = json.loads(read_a.notes)
        assert notes_a["batch_id"] == "batch-2026-12-08"
        assert notes_a["trials_metadata"] == {"protocol": "macaque_6L", "seed": 7}
        assert len(read_a.trials) == 2
        assert read_a.acquisition["sources"].unit == "pA"
        id_a = read_a.identifier

    trials_b = _BatchTrials(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        trial_ids=["t0", "t1"],
        condition_labels=["ctrl", "stim"],
        views=[v0, v1],
        batch_id="batch-2026-12-08-b",
        metadata={"protocol": "macaque_6L", "seed": 8},
    )
    out_b = tmp_path / "batch_b.nwb"
    write_simulation_view_nwb(trials_b, dst=out_b, verify=True)
    with pynwb.NWBHDF5IO(str(out_b), "r") as io:
        assert io.read().identifier != id_a

    # source_contract {"units": ...} fallback and explicit sources_unit override.
    v_units = _DummyView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.002]), np.array([0.006])),
        sources=np.ones((n, u)),
        metadata={"source_contract": {"units": "nA"}},
    )
    out_units = tmp_path / "sc_units.nwb"
    write_simulation_view_nwb(v_units, dst=out_units, verify=True)
    with pynwb.NWBHDF5IO(str(out_units), "r") as io:
        assert io.read().acquisition["sources"].unit == "nA"

    v_override = _DummyView(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        spike_times_s=(np.array([0.002]), np.array([0.006])),
        sources=np.ones((n, u)),
        metadata={"sources_unit": "uA", "source_contract": {"unit": "nA"}},
    )
    out_override = tmp_path / "sc_override.nwb"
    write_simulation_view_nwb(v_override, dst=out_override, verify=True)
    with pynwb.NWBHDF5IO(str(out_override), "r") as io:
        assert io.read().acquisition["sources"].unit == "uA"

    # Unsupported non-None attribute on trials container must be refused before write.
    bad_trials = _UnsupportedTrials(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=n,
        trial_ids=["t0", "t1"],
        condition_labels=["ctrl", "stim"],
        views=[v0, v1],
        extra_trial_weights=[0.4, 0.6],
    )
    bad_path = tmp_path / "bad_trials.nwb"
    with pytest.raises(ValueError, match="unsupported"):
        write_simulation_view_nwb(bad_trials, dst=bad_path)
    assert not bad_path.exists()


def test_jaxfne_sparse_uid_metadata_clock_guard_and_identifier(tmp_path):
    from dataclasses import dataclass

    @dataclass
    class _V:
        fs_hz: float
        dt_ms: float
        t0_s: float
        n_steps: int
        spike_times_s: dict
        lfp_proxy: np.ndarray
        field_level: str
        neuron_metadata: dict

    t = np.zeros((20, 2), dtype=np.float64)
    # Sparse out-of-order units: unit 2 spikes before unit 0; unit 1 is silent
    v = _V(
        fs_hz=1000.0,
        dt_ms=1.0,
        t0_s=0.0,
        n_steps=20,
        spike_times_s={2: [0.005], 0: [0.010]},
        lfp_proxy=t,
        field_level="mV",
        neuron_metadata={"layer": ["L2/3", "L4", "L5"]},
    )
    dst = tmp_path / "sparse.nwb"
    rep = jnwb.jaxfne.write_simulation_view_nwb(v, dst=dst, verify=True)
    assert rep.ok
    from pynwb import NWBHDF5IO
    with NWBHDF5IO(dst, "r") as io:
        nwb = io.read()
        u_df = nwb.units.to_dataframe()
        assert list(u_df.index) == [0, 2]
        assert list(u_df["layer"]) == ["L2/3", "L5"]

    # dt_ms != 1000 / fs_hz is refused
    v_bad_dt = _V(1000.0, 2.0, 0.0, 20, {0: [0.005]}, t, "mV", {"layer": ["L2/3"]})
    with pytest.raises(ValueError, match="dt_ms"):
        jnwb.jaxfne.write_simulation_view_nwb(v_bad_dt, dst=tmp_path / "bad_dt.nwb")

    # Deterministic identifier distinguishes spike-only, array, and start-time changes
    v_sp1 = _V(1000.0, 1.0, 0.0, 20, {0: [0.005]}, None, "mV", {"layer": ["L2/3"]})
    v_sp2 = _V(1000.0, 1.0, 0.0, 20, {0: [0.009]}, None, "mV", {"layer": ["L2/3"]})
    p_sp1 = tmp_path / "sp1.nwb"
    p_sp2 = tmp_path / "sp2.nwb"
    p_t1 = tmp_path / "t1.nwb"
    jnwb.jaxfne.write_simulation_view_nwb(v_sp1, dst=p_sp1)
    jnwb.jaxfne.write_simulation_view_nwb(v_sp2, dst=p_sp2)
    jnwb.jaxfne.write_simulation_view_nwb(
        v_sp1,
        dst=p_t1,
        session_start_time=datetime.datetime(2026, 7, 1, tzinfo=datetime.timezone.utc),
    )
    ids = []
    for p in (dst, p_sp1, p_sp2, p_t1):
        with NWBHDF5IO(p, "r") as io:
            ids.append(io.read().identifier)
    assert len(set(ids)) == 4


def test_jaxfne_rejects_nonfinite_t0_and_none_or_nonfinite_dt_ms(tmp_path):
    """Red-first check for 32-05: jaxfne rejects non-finite t0_s and None/non-finite dt_ms."""
    from dataclasses import dataclass

    @dataclass
    class _V:
        fs_hz: float
        dt_ms: float | None
        t0_s: float
        n_steps: int
        spike_times_s: dict
        lfp_proxy: np.ndarray
        field_level: str

    arr = np.zeros((10, 2), dtype=np.float64)
    for bad_t0 in (np.nan, np.inf, -np.inf):
        v = _V(1000.0, 1.0, bad_t0, 10, {0: [0.005]}, arr, "mV")
        with pytest.raises(ValueError, match="t0_s"):
            jnwb.jaxfne.write_simulation_view_nwb(v, dst=tmp_path / "bad_t0.nwb")

    for bad_dt in (None, np.nan, np.inf, 0.0, -1.0):
        v = _V(1000.0, bad_dt, 0.0, 10, {0: [0.005]}, arr, "mV")
        with pytest.raises(ValueError, match="dt_ms"):
            jnwb.jaxfne.write_simulation_view_nwb(v, dst=tmp_path / "bad_dt.nwb")


def test_jaxfne_rejects_transposed_proxy_vs_contact_depths(tmp_path):
    """2-D proxy arrays must have shape (n_steps, n_channels) matching len(contact_depths)."""
    from dataclasses import dataclass

    @dataclass
    class _V:
        fs_hz: float
        dt_ms: float
        t0_s: float
        n_steps: int | None
        spike_times_s: dict
        lfp_proxy: np.ndarray | None
        csd_proxy: np.ndarray | None
        contact_depths: list[float]
        field_level: str

    depths = [i * 100.0 for i in range(8)]
    transposed = np.zeros((8, 1000), dtype=np.float64)
    v_lfp = _V(1000.0, 1.0, 0.0, None, {}, transposed, None, depths, "mV")
    with pytest.raises(ValueError, match=r"\(n_steps, n_channels\)"):
        jnwb.jaxfne.write_simulation_view_nwb(v_lfp, dst=tmp_path / "transposed_lfp.nwb")

    v_csd = _V(1000.0, 1.0, 0.0, None, {}, None, transposed, depths, "mV")
    with pytest.raises(ValueError, match=r"\(n_steps, n_channels\)"):
        jnwb.jaxfne.write_simulation_view_nwb(v_csd, dst=tmp_path / "transposed_csd.nwb")

    # Matching (n_steps, n_channels) and 1-D finite-difference CSD (n_channels - 2) succeed.
    ok_lfp = np.zeros((1000, 8), dtype=np.float64)
    ok_csd = np.zeros((1000, 6), dtype=np.float64)
    v_ok = _V(1000.0, 1.0, 0.0, 1000, {}, ok_lfp, ok_csd, depths, "mV")
    rep = jnwb.jaxfne.write_simulation_view_nwb(v_ok, dst=tmp_path / "ok_lfp_csd.nwb")
    assert rep.ok

