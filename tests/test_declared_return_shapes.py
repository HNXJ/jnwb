"""Shape dimension: a declared return shape, checked by calling the function.

A wrong return shape in a docstring is invisible from inside the library. The array is
whatever shape the code makes it, every test of that array passes, and only a reader building
the next step from the documentation is misled -- which is the same failure the axis
specification had, one layer down.

An introspective sweep could not settle this: it could build a call for 3 of 29 candidate
functions, and both disagreements it reported were its own, one from reading an input shape
as a return shape and one from handing a channel-major array to a time-major function. So
these are fixtures, and the dimensions are chosen mutually distinct -- 7 trials, 50 bins,
512 samples, 5 channels -- so that no two axes can be confused for one another and a
transposed return would fail rather than coincide.

Eleven exported functions declare a named shape in a `Returns:` block.
`build_time_resolved_matrix` and `compute_population_trajectory` each take a live NWB
session and are not constructible here; `TestTheUncoveredTwoAreNamed` keeps that gap stated
rather than implied by their absence. `laplacian_reference` is pinned in
`tests/test_axis_convention_matches_the_specification.py`, where its axis order is the
subject; the other eight are checked below.
"""

from __future__ import annotations

import importlib.util
import inspect
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import jnwb
from jnwb._lazy_exports import OPTIONAL_SUBMODULES

N_TRIALS, N_BINS, N_TIMES = 7, 50, 512

RETURN_SHAPE = re.compile(r"\((n_[a-z_]+(?:,\s*n_[a-z_]+)+)\)")

NEEDS_A_SESSION = ("build_time_resolved_matrix", "compute_population_trajectory")


def returns_block(func) -> str:
    """The `Returns:` section only.

    Deliberately not a search of the whole docstring: a function that describes its input
    shape and not its output would otherwise have the input claim checked against the
    returned array, which is how the sweep this module replaces produced a false finding
    against `bipolar_reference`.
    """
    doc = inspect.getdoc(func) or ""
    lines = doc.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines)
                     if ln.strip() in ("Returns:", "Returns"))
    except StopIteration:
        return ""
    out = []
    for line in lines[start + 1:]:
        if line.strip() and not line.startswith((" ", "\t")):
            break
        out.append(line)
    return "\n".join(out)


def declared_shapes(func) -> list[tuple[str, ...]]:
    return [tuple(a.strip() for a in m.split(","))
            for m in RETURN_SHAPE.findall(returns_block(func))]


class TestBinSpikes:
    def test_it_declares_trials_by_bins(self):
        assert ("n_trials", "n_bins") in declared_shapes(jnwb.bin_spikes)

    def test_it_returns_trials_by_bins(self):
        """Seven trials over a 500 ms window at 10 ms: 7 and 50 cannot be swapped."""
        rng = np.random.default_rng(0)
        spikes = [np.sort(rng.uniform(0.0, 0.5, 20)) for _ in range(N_TRIALS)]
        binned = jnwb.bin_spikes(spikes, window_s=(0.0, 0.5), bin_size_ms=10.0)
        assert binned.shape == (N_TRIALS, N_BINS)

    def test_the_bin_count_follows_the_window_and_width(self):
        """Pins the second axis as bins rather than as a number that happens to be 50."""
        rng = np.random.default_rng(1)
        spikes = [np.sort(rng.uniform(0.0, 0.5, 20)) for _ in range(N_TRIALS)]
        binned = jnwb.bin_spikes(spikes, window_s=(0.0, 0.5), bin_size_ms=25.0)
        assert binned.shape == (N_TRIALS, 20)


class TestDetectBandOutliers:
    def test_it_declares_trials_by_times(self):
        assert ("n_trials", "n_times") in declared_shapes(jnwb.detect_band_outliers)

    def test_it_returns_a_mask_of_trials_by_times(self):
        rng = np.random.default_rng(0)
        flagged, scale = jnwb.detect_band_outliers(
            rng.standard_normal((N_TRIALS, N_TIMES)))
        assert flagged.shape == (N_TRIALS, N_TIMES)
        assert flagged.dtype == bool, "the docstring calls this a bool mask"
        assert isinstance(scale, float)

    def test_the_mask_keeps_the_input_shape_when_the_axes_are_swapped(self):
        """The shape claim has to hold for the caller's array, not for one orientation."""
        rng = np.random.default_rng(0)
        flagged, _ = jnwb.detect_band_outliers(
            rng.standard_normal((N_TIMES, N_TRIALS)))
        assert flagged.shape == (N_TIMES, N_TRIALS)


class TestSpikingPopulationMeasures:
    """The shapes are dict fields, so the declared shape is checked on the named field."""

    def test_spike_count_correlation_declares_and_returns_units_by_units(self):
        assert ("n_units", "n_units") in declared_shapes(jnwb.spike_count_correlation)
        units = [np.array([0.01, 0.02, 0.5]), np.array([0.015, 0.6]), np.array([0.3])]
        out = jnwb.spike_count_correlation(units, (0.0, 1.0), bin_ms=100.0)
        assert out["r"].shape == (3, 3)

    def test_noise_correlation_declares_and_returns_units_by_units(self):
        assert ("n_units", "n_units") in declared_shapes(jnwb.noise_correlation)
        counts = np.random.default_rng(0).poisson(5.0, size=(3, 8))
        out = jnwb.noise_correlation(counts, np.repeat([0, 1], 4), min_trials=4)
        assert out["r"].shape == (3, 3)
        assert out["geometric_mean_count"].shape == (3, 3)

    def test_fano_factor_declares_and_returns_units_by_trials(self):
        assert ("n_units", "n_trials") in declared_shapes(jnwb.fano_factor)
        units = [np.array([0.1, 1.1, 1.2]), np.array([2.2])]
        out = jnwb.fano_factor(units, np.array([0.0, 1.0, 2.0]), (0.0, 0.5), summary="mean")
        assert out["counts"].shape == (2, 3)


class TestNormalizeWaveforms:
    def test_it_declares_and_returns_units_by_samples(self):
        """Three units of 48 samples: 3 and 48 cannot be swapped."""
        assert ("n_units", "n_samples") in declared_shapes(jnwb.normalize_waveforms)
        rng = np.random.default_rng(0)
        assert jnwb.normalize_waveforms(rng.standard_normal((3, 48))).shape == (3, 48)


@pytest.mark.skipif(importlib.util.find_spec("umap") is None
                    or importlib.util.find_spec("networkx") is None,
                    reason="needs the wavemap extra: pip install jnwb[wavemap]")
class TestWavemapResolutionSweep:
    def test_it_declares_and_returns_runs_by_subset(self):
        """Three runs of 30 of 60 units: 3 and 30 cannot be swapped."""
        assert ("n_runs", "n_subset") in declared_shapes(jnwb.wavemap_resolution_sweep)
        x = jnwb.normalize_waveforms(np.random.default_rng(0).standard_normal((60, 48)))
        out = jnwb.wavemap_resolution_sweep(x, [1.0], n_runs=3, fraction=0.5, rng=0)
        assert out["units"].shape == (3, 30)


class TestTheUncoveredTwoAreNamed:
    """A gap that is stated cannot be mistaken later for a dimension that was checked."""

    @pytest.mark.parametrize("name", NEEDS_A_SESSION)
    def test_it_still_declares_a_return_shape(self, name: str):
        assert declared_shapes(getattr(jnwb, name)), (
            f"{name} was listed here as declaring a return shape that no fixture checks; "
            f"if the claim is gone, remove it from NEEDS_A_SESSION"
        )

    @pytest.mark.parametrize("name", NEEDS_A_SESSION)
    def test_it_still_requires_a_session(self, name: str):
        """If the session argument goes, the reason for not covering it goes with it."""
        first = next(iter(inspect.signature(getattr(jnwb, name)).parameters))
        assert first == "session", (
            f"{name} no longer takes a session first, so it may now be constructible here"
        )


class TestResampleToCrossoverGrid:
    def test_it_declares_probes_by_grid(self):
        assert ("n_probes", "n_grid") in declared_shapes(jnwb.resample_to_crossover_grid)

    def test_it_returns_probes_by_grid_and_a_count_per_offset(self):
        """Three probes onto a five-offset grid: 3 and 5 cannot be swapped."""
        depths = [np.arange(n_contacts) * 100.0 for n_contacts in (8, 10, 12)]
        profiles = [np.linspace(0.0, 1.0, d.size) for d in depths]
        grid = np.array([-200.0, -100.0, 0.0, 100.0, 200.0])
        values, n_support = jnwb.resample_to_crossover_grid(profiles, depths, [400.0, 500.0, 600.0], grid)
        assert values.shape == (3, grid.size)
        assert n_support.shape == (grid.size,)


class TestGainInvariantPsd:
    def test_it_declares_channels_by_freqs(self):
        assert ("n_channels", "n_freqs") in declared_shapes(jnwb.gain_invariant_psd)

    def test_it_returns_channels_by_freqs(self):
        freqs = np.arange(1.0, 151.0)
        psd = np.ones((7, 150), dtype=float)
        out = jnwb.gain_invariant_psd(psd, freqs)
        assert out.shape == (7, 150)


class TestAperiodicAndReferenceShapes:
    def test_aperiodic_excess_psd_shape(self):
        assert ("n_channels", "n_freqs") in declared_shapes(jnwb.aperiodic_excess_psd)
        freqs = np.arange(1.0, 151.0)
        psd = np.ones((7, 150), dtype=float)
        ex, exp, off = jnwb.aperiodic_excess_psd(psd, freqs)
        assert ex.shape == (7, 150) and exp.shape == (7,) and off.shape == (7,)

    def test_common_reference_shapes(self):
        for fn in (jnwb.common_average_reference, jnwb.common_median_reference):
            assert ("n_channels", "n_samples") in declared_shapes(fn)
            out = fn(np.ones((5, 40), dtype=float))
            assert out.shape == (5, 40)

    def test_comodulogram_shape(self):
        assert ("n_amp", "n_phase") in declared_shapes(jnwb.comodulogram)
        fs = 500.0
        t = np.arange(int(2.0 * fs)) / fs
        sig = np.sin(2.0 * np.pi * 6.0 * t) + 0.5 * np.sin(2.0 * np.pi * 60.0 * t)
        out = jnwb.comodulogram(
            sig,
            fs=fs,
            phase_freqs_hz=np.array([6.0, 8.0]),
            amp_freqs_hz=np.array([50.0, 60.0, 70.0]),
            n_surrogates=0,
        )
        assert out["matrix"].shape == (3, 2)

    def test_stratify_trials_by_power_shape(self):
        shapes = declared_shapes(jnwb.stratify_trials_by_power)
        assert ("n_a", "n_features") in shapes and ("n_b", "n_features") in shapes
        rng = np.random.default_rng(7)
        a = rng.normal(size=(6, 500))
        b = rng.normal(size=(5, 500))
        out = jnwb.stratify_trials_by_power(
            a, b, fs=500.0, bands_hz={"theta": (4.0, 8.0), "gamma": (40.0, 60.0)}
        )
        assert out["power_a"].shape == (6, 2)
        assert out["power_b"].shape == (5, 2)


class TestPhysmapShapes:
    def test_modality_weights_is_units_by_modalities(self):
        assert ("n_units", "n_modalities") in declared_shapes(jnwb.modality_weights)
        x = np.random.default_rng(0).standard_normal((30, 4))
        assert jnwb.modality_weights({"a": x, "b": x ** 2, "c": x ** 3}).shape == (30, 3)

    def test_prepare_modality_is_units_by_components(self):
        assert ("n_units", "n_components") in declared_shapes(jnwb.prepare_modality)
        x = np.random.default_rng(0).standard_normal((9, 4))
        assert jnwb.prepare_modality(x, n_components=2).shape == (9, 2)
        assert jnwb.prepare_modality(x.T).shape == (4, 3)


class TestTheListOfDeclaringFunctionsIsComplete:
    def test_every_function_declaring_a_return_shape_is_accounted_for(self):
        """A new declaration must be covered or named, not silently join the gap."""
        covered = {"bin_spikes", "detect_band_outliers", "laplacian_reference",
                   "spike_count_correlation", "noise_correlation", "fano_factor", "normalize_waveforms",
                   "wavemap_resolution_sweep", "resample_to_crossover_grid", "gain_invariant_psd",
                   "aperiodic_excess_psd", "common_average_reference", "common_median_reference",
                   "comodulogram", "stratify_trials_by_power", "modality_weights",
                   "prepare_modality", *NEEDS_A_SESSION}
        declaring = declaring_functions()
        assert declaring <= covered, (
            f"{sorted(declaring - covered)} declare a return shape that nothing checks"
        )


def declaring_functions() -> set:
    """Public functions whose docstring declares a return shape.

    An optional submodule is a module, so it is never one of them, and is not imported
    to find out.
    """
    return {
        name for name in jnwb.__all__
        if name not in OPTIONAL_SUBMODULES
        and callable(getattr(jnwb, name, None))
        and not inspect.isclass(getattr(jnwb, name))
        and declared_shapes(getattr(jnwb, name))
    }


def test_the_sweep_passes_without_the_vis_extra():
    """With Plotly unimportable, `jnwb.vis` is skipped instead of resolved."""
    root = str(Path(__file__).resolve().parents[1])
    script = (
        "import sys\n"
        f"sys.path.append({root!r})\n"  # needed: child process has no pythonpath
        "sys.modules['plotly'] = None\n"
        "from tests.test_declared_return_shapes import declaring_functions\n"
        "assert isinstance(declaring_functions(), set)\n"
        "print('SWEEP_OK')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=root,
    )
    assert result.returncode == 0, result.stderr
    assert "SWEEP_OK" in result.stdout, result.stdout
