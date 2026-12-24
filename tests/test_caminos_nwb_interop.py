"""End-to-end synthetic E/I laminar circuit NWB excerpt & AGSDR interop test (36-04, task-jnwb-caminos)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

import jnwb
import jnwb.jaxfne as jj


def _synth_caminos_excerpt(
    *,
    exc_rate_hz: float = 18.0,
    inh_rate_hz: float = 34.0,
    beta_hz: float = 20.0,
    gamma_hz: float = 55.0,
    n_exc: int = 8,
    n_inh: int = 4,
    n_contacts: int = 16,
    fs_hz: float = 1000.0,
    duration_s: float = 2.0,
    gain_scale: float = 1.0,
    seed: int = 0,
) -> jj.SimulationView:
    """Synthetic multi-population E/I laminar SimulationView mirroring CAMINOS schema."""
    rng = np.random.default_rng(seed)
    n_steps = int(round(duration_s * fs_hz))
    dt_s = 1.0 / fs_hz
    t = np.arange(n_steps, dtype=np.float64) * dt_s

    spikes = []
    for _ in range(n_exc):
        mask = rng.uniform(size=n_steps) < exc_rate_hz * dt_s
        spikes.append(t[mask])
    for _ in range(n_inh):
        mask = rng.uniform(size=n_steps) < inh_rate_hz * dt_s
        spikes.append(t[mask])

    depth = np.linspace(0.0, 1.0, n_contacts)
    beta_wave = np.sin(2.0 * np.pi * beta_hz * t)
    gamma_wave = np.sin(2.0 * np.pi * gamma_hz * t)
    lfp = np.empty((n_steps, n_contacts), dtype=np.float64)
    for c in range(n_contacts):
        w_deep = depth[c]
        w_sup = 1.0 - depth[c]
        lfp[:, c] = gain_scale * (
            2.0 * w_deep * beta_wave + 2.0 * w_sup * gamma_wave + 0.3 * rng.normal(size=n_steps)
        )

    neuron_metadata = {
        "population": ["E"] * n_exc + ["I"] * n_inh,
        "layer": (["L2/3"] * (n_exc // 2) + ["L5"] * (n_exc - n_exc // 2) + ["L2/3"] * (n_inh // 2) + ["L5"] * (n_inh - n_inh // 2)),
    }
    return jj.SimulationView(
        fs_hz=fs_hz,
        dt_ms=1000.0 / fs_hz,
        t0_s=0.0,
        n_steps=n_steps,
        spike_times_s=tuple(spikes),
        lfp_proxy=lfp,
        contact_depths=100.0 * np.arange(n_contacts, dtype=np.float64),
        field_level="RELATIVE_PROXY",
        field_calibration={"model": "synthetic_caminos_excerpt"},
        representation="multi_population_ei_laminar",
        neuron_metadata=neuron_metadata,
        metadata={"scheme": "caminos_schema_synthetic", "n_exc": n_exc, "n_inh": n_inh},
    )


def test_caminos_nwb_roundtrip_csr_vflip_and_agsdr(tmp_path: Path) -> None:
    excerpt = _synth_caminos_excerpt(seed=42)
    nwb_path = tmp_path / "caminos_synthetic_excerpt.nwb"

    rep = jj.write_simulation_view_nwb(
        excerpt,
        dst=nwb_path,
        session_description="SYNTHETIC: caminos E/I laminar excerpt",
        verify=True,
    )
    assert rep.ok
    assert jnwb.verify_nwb(nwb_path).ok

    loaded = jj.read_simulation_view_nwb(nwb_path)
    assert loaded.field_level == "RELATIVE_PROXY"
    assert loaded.neuron_metadata["population"].count("E") == 8
    assert loaded.neuron_metadata["population"].count("I") == 4
    np.testing.assert_allclose(loaded.lfp_proxy, excerpt.lfp_proxy, rtol=1e-12)

    # SpikeTrainsCSR direct NWB read + fast window/bin counts
    csr = jnwb.SpikeTrainsCSR.from_nwb(nwb_path)
    assert csr.n_units == 12
    onsets = np.array([0.0, 1.0])
    win = csr.window_counts(onsets, 0.0, 0.5)
    binned = csr.bin_counts(onsets, (0.0, 0.5), 50.0)
    assert win.shape == (12, 2)
    assert binned.shape == (12, 2, 10)
    np.testing.assert_array_equal(binned.sum(axis=2), win)

    # Spectral & laminar readout on NWB-loaded LFP proxy (channels-first for vflip_gi_from_lfp)
    lfp_ch_first = loaded.lfp_proxy.T
    vgi = jnwb.vflip_gi_from_lfp(lfp_ch_first, fs=loaded.fs_hz, contact_spacing_um=100.0)
    assert vgi.observable == "relative_spectral_composition"
    assert vgi.accepted

    # Multi-alpha AGSDR fit to raster target loaded from NWB
    r_target = jj.extract_raster_target(nwb_path, window_s=(0.0, 1.0), bin_ms=50.0, onsets_s=onsets)
    r_fit = jj.fit_raster_agsdr(
        lambda p, s: _synth_caminos_excerpt(
            exc_rate_hz=p["exc_rate_hz"],
            inh_rate_hz=p["exc_rate_hz"] * 1.9,
            duration_s=1.0,
            seed=s,
        ),
        r_target,
        parameters={"exc_rate_hz": (5.0, 40.0)},
        alpha_levels=(0.25, 0.65),
        generations=4,
        population_size=5,
        common_random_numbers=True,
        rng=7,
    )
    assert len(r_fit.alpha_runs) == 2
    assert r_fit.signal_class == "spikes"
    assert abs(r_fit.best_parameters["exc_rate_hz"] - 18.0) < 8.0

    # Multi-alpha gain-invariant AGSDR fit to LFP target loaded from NWB
    l_target = jj.extract_lfp_target(
        loaded.lfp_proxy,
        loaded.fs_hz,
        freq_range_hz=(5.0, 100.0),
        unit="RELATIVE_PROXY",
        channel_axis=1,
    )
    l_fit = jj.fit_lfp_agsdr(
        lambda p, s: _synth_caminos_excerpt(
            beta_hz=p["beta_hz"],
            gain_scale=4.5,
            duration_s=1.0,
            seed=s,
        ),
        l_target,
        parameters={"beta_hz": (8.0, 38.0)},
        alpha_levels=(0.25, 0.65),
        generations=4,
        population_size=5,
        common_random_numbers=True,
        rng=9,
    )
    assert len(l_fit.alpha_runs) == 2
    assert l_fit.signal_class == "lfp"
    assert abs(l_fit.best_parameters["beta_hz"] - 20.0) < 6.0
