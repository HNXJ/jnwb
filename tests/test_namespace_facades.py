"""Tests for backward-compatible logical namespace facades (`20-05`)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import jnwb

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_logical_namespace_facades_resolve_identically_to_legacy_exports():
    assert jnwb.nwb.read_nwb is jnwb.read_nwb
    assert jnwb.nwb.inspect is jnwb.inspect
    assert jnwb.nwb.events is jnwb.events
    assert jnwb.nwb.validate_nwb is jnwb.validate_nwb
    assert jnwb.nwb.write_nwb is jnwb.write_nwb
    assert jnwb.nwb.from_arrays is jnwb.devour.from_arrays

    assert jnwb.signal.bandpass_filter is jnwb.bandpass_filter
    assert jnwb.signal.epoch_continuous is jnwb.epoch_continuous
    assert jnwb.signal.repair_lfp_trials is jnwb.repair_lfp_trials
    assert jnwb.signal.bipolar_reference is jnwb.bipolar_reference

    assert jnwb.spikes.compute_response_metrics is jnwb.compute_response_metrics
    assert jnwb.spikes.fit_exponential_onset is jnwb.fit_exponential_onset
    assert jnwb.spikes.isi_cv is jnwb.isi_cv
    assert jnwb.spikes.wavemap is jnwb.wavemap
    assert jnwb.spikes.bin_spikes is jnwb.bin_spikes

    assert jnwb.decoding.nested_cv_linear_svm is jnwb.nested_cv_linear_svm
    assert jnwb.decoding.jrsa is jnwb.jrsa
    assert jnwb.decoding.rdm is jnwb.rdm
    assert jnwb.decoding.compute_population_trajectory is jnwb.compute_population_trajectory

    assert jnwb.spectral.complex_tfr is jnwb.complex_tfr
    assert jnwb.spectral.TFRAccumulator is jnwb.TFRAccumulator
    assert jnwb.laminar.curate_and_label is jnwb.curate_and_label
    assert jnwb.laminar.current_source_density_1d is jnwb.current_source_density_1d
    assert jnwb.statistics.permute_labels is jnwb.permute_labels


def test_importing_nwb_signal_spikes_stays_lazy_on_pynwb_and_scipy():
    code = (
        "import sys\n"
        "import jnwb.nwb\n"
        "import jnwb.signal\n"
        "import jnwb.spikes\n"
        "assert 'pynwb' not in sys.modules\n"
        "assert 'scipy' not in sys.modules\n"
        "print('OK')\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, cwd=REPO_ROOT, env=env, check=False,
    )
    assert "OK" in proc.stdout, proc.stdout + proc.stderr


def test_namespace_facades_and_submodules_resolve_in_fresh_process():
    """Fresh `import jnwb` resolves every advertised facade/submodule and keeps wavemap/jrsa callable."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)

    code_facades = (
        "import jnwb\n"
        "for name in ('decoding', 'statistics', 'viz', 'analyzers', 'metadata', "
        "'unit_quality', 'onset_fitting', 'ontology', 'execution'):\n"
        "    assert hasattr(jnwb, name), f'missing {name}'\n"
        "assert jnwb.decoding.jrsa is jnwb.jrsa\n"
        "assert jnwb.statistics.permute_labels is jnwb.permute_labels\n"
        "assert jnwb.statistics.StatisticalAnalysis is jnwb.StatisticalAnalysis\n"
        "assert jnwb.viz.raster_psth is jnwb.raster_psth\n"
        "assert jnwb.laminar.curate_and_label is jnwb.curate_and_label\n"
        "assert jnwb.spectral.complex_tfr is jnwb.complex_tfr\n"
        "for mod, exp in [(jnwb.laminar, 'curate_and_label'), (jnwb.spectral, 'complex_tfr'), "
        "(jnwb.statistics, 'permute_labels'), (jnwb.decoding, 'jrsa')]:\n"
        "    assert exp in dir(mod), f'{exp} missing from dir({mod.__name__})'\n"
        "print('FACADES_OK')\n"
    )
    res_f = subprocess.run(
        [sys.executable, "-c", code_facades],
        capture_output=True, text=True, cwd=REPO_ROOT, env=env, check=False,
    )
    assert res_f.returncode == 0 and "FACADES_OK" in res_f.stdout, res_f.stdout + res_f.stderr

    for script in (
        "import importlib, jnwb; wm = importlib.import_module('jnwb.wavemap'); assert callable(jnwb.wavemap) and jnwb.wavemap is wm.wavemap",
        "import importlib, jnwb; fn = jnwb.wavemap; wm = importlib.import_module('jnwb.wavemap'); assert fn is wm.wavemap and jnwb.wavemap is wm.wavemap",
        "import importlib; wm = importlib.import_module('jnwb.wavemap'); import jnwb; assert callable(jnwb.wavemap) and jnwb.wavemap is wm.wavemap",
        "import importlib; jm = importlib.import_module('jnwb.jrsa'); import jnwb; assert callable(jnwb.jrsa) and jnwb.jrsa is jm.jrsa",
    ):
        res = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, cwd=REPO_ROOT, env=env, check=False,
        )
        assert res.returncode == 0, f"failed on {script!r}:\n{res.stdout}{res.stderr}"
