"""Statements on the method and troubleshooting pages, each held against the code it describes.

Every test here reads the statement off the page and checks it against a call, a signature or
a return value, so an edit that makes a pinned statement false fails, and so does a code change
that makes the page stale. Where parsing a sentence is impractical the sentence is pinned whole:
rewording it then fails the test, and the new wording has to be checked against the same
behaviour before the pin moves. None derives its expected value from the introspection it
checks without also reading the page.
"""
from __future__ import annotations

import ast
import importlib
import inspect
import re
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb
from jnwb._lazy_exports import OPTIONAL_SUBMODULES

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts import stack_parse  # noqa: E402

pytestmark = pytest.mark.docs_contract

DOCS = REPO_ROOT / "docs"


def _page(name: str) -> str:
    return (REPO_ROOT / name).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Whitespace collapsed, so a statement survives being re-wrapped."""
    return " ".join(text.split())


def _table_row(text: str, first_cell: str) -> list[str]:
    for line in text.splitlines():
        cells = stack_parse.cells(line)
        if line.startswith("|") and cells and cells[0] == first_cell:
            return cells
    raise AssertionError(f"no table row starting with {first_cell!r}")


def _ticked(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


# --------------------------------------------------------------- vflip_from_lfp composition


def test_vflip_from_lfp_equals_the_composition_the_specification_writes():
    """The row wrote `compute_psd(lfp, fs)`, whose default `axis=0` runs over channels on the
    channel-major input `vflip_from_lfp` takes. The composition is executed as written."""
    row = _table_row(_page("docs/10_operation_specifications.md"), "`vflip_from_lfp`")
    match = re.search(r"`compute_psd\(([^)]*)\) -> vflip\(psd, freqs\)`", " ".join(row))
    assert match, "the vflip_from_lfp row no longer writes its composition"
    args = [a.strip() for a in match.group(1).split(",")]
    assert args[:2] == ["lfp", "fs"], args
    kwargs = {k.strip(): ast.literal_eval(v) for k, v in (a.split("=") for a in args[2:])}

    from jnwb.testing.synth import synth_laminar_motif

    receipt = synth_laminar_motif(n_channels=16, n_samples=3000, rng=3)
    lfp, fs = receipt.lfp, receipt.fs
    freqs, psd = jnwb.compute_psd(lfp, fs, **kwargs)
    composed = jnwb.vflip(psd, freqs).to_dict()
    direct = jnwb.vflip_from_lfp(lfp, fs).to_dict()
    assert composed.keys() == direct.keys()
    for key, value in direct.items():
        if isinstance(value, np.ndarray):
            np.testing.assert_array_equal(composed[key], value, err_msg=key)
        elif isinstance(value, float) and np.isnan(value):
            assert np.isnan(composed[key]), key
        else:
            assert composed[key] == value, key


# --------------------------------------------------------------- missing `codes` column


def _nwb_without_codes():
    import pynwb
    from pynwb.epoch import TimeIntervals

    nwb = pynwb.NWBFile(session_description="no codes", identifier="no-codes",
                        session_start_time=datetime(2020, 1, 1, tzinfo=timezone.utc))
    table = TimeIntervals(name="trials_without_codes", description="no code column")
    table.add_row(start_time=1.5, stop_time=2.5)
    table.add_row(start_time=3.5, stop_time=4.5)
    nwb.add_time_intervals(table)
    return nwb


def test_only_events_warns_on_a_table_without_a_codes_column():
    nwb = _nwb_without_codes()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        onsets = jnwb.event_onsets(nwb)
    np.testing.assert_allclose(onsets, [1.5, 3.5])
    with pytest.warns(UserWarning, match="No 'codes' column") as record:
        jnwb.events(nwb)
    message = str([w for w in record if issubclass(w.category, UserWarning)][0].message)
    assert "Columns: [" in message, "the warning no longer names the columns"

    row = _table_row(_page("docs/errors.md"), "No `codes` column")
    assert _ticked(row[1]) == ["events"], row[1]
    assert row[2] == "The onsets, without codes. `event_onsets` returns them without the warning"
    # Each page's sentence, pinned whole: a reworded sentence is re-checked here by a reader
    # against the behaviour above rather than passing on a keyword.
    stated = {
        "docs/errors.md": "`events` returns them with a warning that names the columns, and "
                          "`event_onsets` without `codes=` returns them without one.",
        "docs/common_mistakes.md": "on a table with no `codes` column, `events` returns its "
                                   "onsets and warns that it found no codes.",
    }
    for name, sentence in stated.items():
        assert sentence in _flat(_page(name)), f"{name} no longer states: {sentence}"


# --------------------------------------------------------------- accepted `rng` types


def _public_rng_parameters():
    for name in sorted(jnwb.__all__):
        if name in OPTIONAL_SUBMODULES:
            # A submodule, so never an `rng` parameter; importing it needs its optional extra.
            continue
        obj = getattr(jnwb, name, None)
        members = []
        if inspect.isclass(obj):
            for mname, meth in sorted(vars(obj).items()):
                if not mname.startswith("_"):
                    fn = meth.__func__ if isinstance(meth, (staticmethod, classmethod)) else meth
                    if callable(fn):
                        members.append((f"{name}.{mname}", fn))
        elif callable(obj):
            members.append((name, obj))
        for qualname, fn in members:
            try:
                param = inspect.signature(fn).parameters.get("rng")
            except ValueError:
                continue
            if param is not None:
                yield qualname, param


#: The spellings of a randomness argument. A surface spelled `seed` resolves the same set.
RANDOMNESS_PARAMETERS = ("rng", "seed")


def _takes_randomness(obj) -> bool:
    try:
        params = inspect.signature(obj).parameters
    except ValueError:
        return False
    return any(p in params for p in RANDOMNESS_PARAMETERS)


def _synth_rng_builders():
    import jnwb.testing.synth as synth

    return {f"synth.{n}": f for n, f in vars(synth).items()
            if inspect.isfunction(f) and f.__module__ == synth.__name__
            and not n.startswith("_") and _takes_randomness(f)}


def _testing_seed_surfaces():
    """`jnwb.testing` exports outside `testing.synth` that take `rng` or `seed`, a
    class counted by its constructor."""
    import jnwb.testing as testing

    return {f"testing.{n}" for n in testing.__all__
            if getattr(getattr(testing, n), "__module__", "") != "jnwb.testing.synth"
            and callable(getattr(testing, n)) and _takes_randomness(getattr(testing, n))}


def _seed_only_public_surfaces():
    """Public API callables spelling the argument `seed` with no `rng` beside it."""
    out = set()
    for name in jnwb.__all__:
        if name in OPTIONAL_SUBMODULES:
            continue
        obj = getattr(jnwb, name, None)
        if callable(obj) and not inspect.isclass(obj):
            try:
                params = inspect.signature(obj).parameters
            except ValueError:
                continue
            if "seed" in params and "rng" not in params:
                out.add(name)
    return out


def _stochastic_surfaces() -> set[str]:
    """Every public surface with an `rng` or `seed` parameter, from signatures alone."""
    return ({q for q, _ in _public_rng_parameters()} | set(_synth_rng_builders())
            | _testing_seed_surfaces() | _seed_only_public_surfaces())


def test_the_surface_walk_reaches_the_seed_spelled_builders():
    """Both spell the argument `seed`; a walk over `rng` alone missed them."""
    surfaces = _stochastic_surfaces()
    assert {"synth.build_canonical_tutorial_nwb", "testing.SynthNWBBuildOptions"} <= surfaces


def test_the_sweeps_pass_without_the_vis_extra():
    """With Plotly unimportable, `jnwb.vis` is skipped instead of resolved."""
    import subprocess
    import sys

    root = str(REPO_ROOT)
    script = (
        "import sys\n"
        f"sys.path.append({root!r})\n"  # needed: child process has no pythonpath
        "sys.modules['plotly'] = None\n"
        "from tests.test_docs_operation_statements import (\n"
        "    _public_rng_parameters, _seed_only_public_surfaces)\n"
        "params = list(_public_rng_parameters())\n"
        "assert all(not q.startswith('vis') for q, _ in params), params\n"
        "assert isinstance(_seed_only_public_surfaces(), set)\n"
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


RNG_TABLE_ROWS = {
    "strict": "an `int` seed, a `Generator`, or `None`",
}


def _row_functions(cell: str) -> set[str]:
    names = set()
    for name in _ticked(cell):
        if name == "StatisticalAnalysis":
            names |= {q for q, _ in _public_rng_parameters()
                      if q.startswith("StatisticalAnalysis.")}
        elif name == "testing.synth":
            names |= set(_synth_rng_builders())
        else:
            names.add(name)
    return names


def _rng_rows():
    page = _page("docs/10_operation_specifications.md")
    return {key: _table_row(page, first) for key, first in RNG_TABLE_ROWS.items()}


def test_the_rng_table_names_every_stochastic_function_in_its_one_row():
    surfaces = _stochastic_surfaces()
    assert len(surfaces) >= 25, f"the signature walk found only {len(surfaces)}"
    page = _page("docs/10_operation_specifications.md")
    section = page.split("### 1. RNG Convention", 1)[1].split("###", 1)[0]
    lines = section.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("| Accepted `rng`"))
    rows = []
    for ln in lines[start:]:
        if not ln.startswith("|"):
            break
        rows.append(ln)
    assert len(rows) == 3, f"the RNG table should be a header, a rule and one row: {rows}"
    placed = _row_functions(_rng_rows()["strict"][1])
    assert placed == surfaces, (sorted(surfaces - placed), sorted(placed - surfaces))
    assert set(_rng_probes()) == surfaces, "a stochastic function has no probe below"


def _write_gt_probe(r):
    import tempfile
    from jnwb.testing import GroundTruthSpec, write_ground_truth_nwb

    with tempfile.TemporaryDirectory() as td:
        return write_ground_truth_nwb(
            GroundTruthSpec(fs_hz=200.0, duration_s=0.1, n_channels=4),
            dst=Path(td) / "gt.nwb",
            rng=r,
            overwrite=True,
            verify=False,
        )


def _rng_probes():
    """One minimal call per stochastic function, large enough that it draws from `rng`."""
    import jnwb.testing.synth as synth
    from jnwb.testing import GroundTruthSpec, SynthNWBBuildOptions, build_ground_truth_nwb, build_synth_nwb

    g = np.random.default_rng(9)
    a, b = g.normal(size=30), g.normal(size=30)
    x8, y8 = g.normal(size=(8, 20)), g.normal(size=(8, 20))
    s1, s2 = g.normal(size=4000), g.normal(size=4000)
    t1, t2 = g.normal(size=1000), g.normal(size=1000)
    m1, m2 = g.normal(size=(200, 4)), g.normal(size=(200, 4))
    j1, j2 = g.normal(size=(6, 5, 30)), g.normal(size=(6, 5, 30))
    xs, labs = g.normal(size=(40, 5)), np.arange(40) % 2
    x6, z4 = g.normal(size=(6, 200)), g.normal(size=(4, 2000))
    w30 = jnwb.normalize_waveforms(g.normal(size=(30, 48)))
    screen_frame = pd.DataFrame({"m": np.arange(60) % 2 + g.normal(size=60)})
    sa = jnwb.StatisticalAnalysis
    return {
        "StatisticalAnalysis.bootstrap_ci": lambda r: sa.bootstrap_ci(a, n_bootstrap=20, rng=r),
        "StatisticalAnalysis.compare_groups": lambda r: sa.compare_groups(a, b, n_bootstrap=20,
                                                                          rng=r),
        "StatisticalAnalysis.confirmatory_compare": lambda r: sa.confirmatory_compare(
            a, b, "mean A > mean B", n_bootstrap=20, rng=r),
        "StatisticalAnalysis.exact_sign_flip": lambda r: sa.exact_sign_flip(a, n_mc=20, rng=r),
        "StatisticalAnalysis.exploratory_compare": lambda r: sa.exploratory_compare(
            a, b, n_bootstrap=20, rng=r),
        "StatisticalAnalysis.permutation_test": lambda r: sa.permutation_test(
            a, b, n_permutations=20, rng=r),
        "cluster_permutation_test": lambda r: jnwb.cluster_permutation_test(
            x8, y8, n_permutations=20, rng=r),
        "circular_shift_trials": lambda r: jnwb.circular_shift_trials(x8, rng=r),
        "matched_empty_time_null": lambda r: jnwb.matched_empty_time_null(
            np.array([1.0, 2.0, 3.0]), (0.0, 10.0), rng=r),
        "trial_block_permutation": lambda r: jnwb.trial_block_permutation(
            np.repeat(np.arange(10) % 2, 4), np.repeat(np.arange(10), 4), rng=r),
        "cross_area_coherence": lambda r: jnwb.cross_area_coherence(
            s1, s2, fs=1000.0, freq_bands="canonical", n_surrogates=5, rng=r),
        "cross_modal_comparison": lambda r: jnwb.cross_modal_comparison(
            m1, m2, lag_range_ms=(-50, 50), bin_ms=10.0, n_permutations=20, rng=r),
        "exact_sign_flip": lambda r: jnwb.exact_sign_flip(a, n_mc=20, rng=r),
        "granger": lambda r: jnwb.granger(t1, t2, order=2, n_surrogates=5, rng=r),
        "granger_spectral": lambda r: jnwb.granger_spectral(t1, t2, fs=100.0, order=2,
                                                            n_surrogates=5, rng=r),
        "granger_nonparametric": lambda r: jnwb.granger_nonparametric(
            t1, t2, fs=100.0, bands={"b": (10.0, 30.0)}, n_freqs=33, n_surrogates=5, rng=r),
        "granger_time_reversed": lambda r: jnwb.granger_time_reversed(
            t1, t2, order=2, n_surrogates=5, rng=r),
        "partial_coherence": lambda r: jnwb.partial_coherence(
            s1, s2, s1[::-1] + s2, fs=1000.0, freq_bands="canonical", n_surrogates=5, rng=r),
        "coherence_bias_floor": lambda r: jnwb.coherence_bias_floor(
            g.normal(size=(2, 4, 500)), fs=1000.0, freq_bands="canonical", n_draws=5, rng=r),
        "ccgp": lambda r: jnwb.ccgp(
            g.normal(size=(16, 4)), np.repeat([0, 1], 8), np.repeat([0, 1, 2, 3], 4),
            null_method="trial_label", n_surrogates=3, rng=r, signal_class="generic"),
        "fisher_information": lambda r: jnwb.fisher_information(
            g.normal(size=(24, 4)), np.repeat([0, 1], 12),
            n_permutations=3, rng=r, signal_class="generic"),
        "multiscale_entropy": lambda r: jnwb.multiscale_entropy(
            g.normal(size=(3, 40)), scales=3, n_surrogates=3, rng=r, signal_class="lfp"),
        "detrended_fluctuation_analysis": lambda r: jnwb.detrended_fluctuation_analysis(
            g.normal(size=(2, 64)), min_window=6, max_window=16, n_windows=4,
            null_method="time_shuffle", n_surrogates=3, rng=r, signal_class="lfp"),
        "lempel_ziv_complexity": lambda r: jnwb.lempel_ziv_complexity(
            g.normal(size=(2, 64)),
            null_method="time_shuffle", n_surrogates=3, rng=r, signal_class="lfp"),
        "recurrence_quantification": lambda r: jnwb.recurrence_quantification(
            g.normal(size=(2, 40)),
            null_method="time_shuffle", n_surrogates=3, rng=r, signal_class="lfp"),
        "permutation_entropy": lambda r: jnwb.permutation_entropy(
            g.normal(size=(2, 40)),
            null_method="time_shuffle", n_surrogates=3, rng=r, signal_class="lfp"),
        "temporal_response_function": lambda r: jnwb.temporal_response_function(
            g.normal(size=(6, 40, 2)), g.normal(size=(6, 40, 2)),
            fs=100.0, lag_window_s=(0.0, 0.04), n_folds=3,
            null_method="circular_shift", n_surrogates=3, rng=r, signal_class="lfp"),
        "dynamic_mode_decomposition": lambda r: jnwb.dynamic_mode_decomposition(
            g.normal(size=(3, 4, 25)), 0.01, n_folds=3,
            null_method="circular_shift", n_surrogates=3, rng=r, signal_class="lfp"),
        "tensor_component_analysis": lambda r: jnwb.tensor_component_analysis(
            g.normal(size=(5, 4, 6)), n_components=2, n_restarts=2,
            rng=r, signal_class="lfp"),
        "ged": lambda r: jnwb.ged(
            g.normal(size=(4, 4, 30)), g.normal(size=(4, 4, 30)),
            n_surrogates=3, rng=r, signal_class="generic"),
        "comodulogram": lambda r: jnwb.comodulogram(
            s1, 1000.0, [6.0, 10.0], [40.0, 60.0], n_surrogates=3, rng=r),
        "phase_amplitude_coupling": lambda r: jnwb.phase_amplitude_coupling(
            s1, 1000.0, (6.0, 10.0), (40.0, 60.0), n_surrogates=5, rng=r),
        "jrsa": lambda r: jnwb.jrsa(j1, j2, metric="pearson", permutations=20, rng=r),
        "map_rf_grid": lambda r: jnwb.map_rf_grid(
            g.normal(size=24),
            np.repeat(np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0]), 4),
            np.repeat(np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0]), 4),
            coord_unit="deg", signal_class="spikes", n_permutations=5, baseline=None,
            fit_gaussian=False, rng=r),
        "map_rf_spikes": lambda r: jnwb.map_rf_spikes(
            np.sort(g.uniform(0.0, 10.0, 100)),
            np.linspace(0.5, 8.0, 24),
            np.repeat(np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0]), 4),
            np.repeat(np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0]), 4),
            response_window_s=(0.05, 0.2), baseline_window_s=(-0.15, 0.0),
            coord_unit="deg", n_permutations=5, fit_gaussian=False, rng=r),
        "map_rf_continuous": lambda r: jnwb.map_rf_continuous(
            g.normal(size=(2, 2000)),
            200.0,
            np.linspace(0.5, 8.0, 24),
            np.repeat(np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0]), 4),
            np.repeat(np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0]), 4),
            response_window_s=(0.05, 0.15), baseline_window_s=(-0.1, 0.0),
            coord_unit="deg", signal_class="lfp", n_permutations=5, fit_gaussian=False, rng=r),
        "nested_cv_linear_svm": lambda r: jnwb.nested_cv_linear_svm(xs, labs, 3, rng=r),
        "phase_slope_index": lambda r: jnwb.phase_slope_index(
            t1, t2, fs=100.0, bands=(10.0, 30.0), n_surrogates=5, rng=r),
        "pooled_laminar_contrast": lambda r: jnwb.pooled_laminar_contrast(
            list(x8.reshape(4, 2, 20)), list(y8.reshape(4, 2, 20)), [0, 1, 2, 3],
            n_shuffles=15, rng=r),
        "PopulationAnalyzer.compare_criteria": lambda r: jnwb.PopulationAnalyzer.compare_criteria(
            pd.DataFrame({"firing_rate": a}), pd.DataFrame({"firing_rate": b}), rng=r),
        "resample_onsets": lambda r: jnwb.resample_onsets(np.arange(10.0), target_n=20, rng=r),
        "screen_units_against_labels": lambda r: jnwb.screen_units_against_labels(
            screen_frame, np.arange(60) % 2, np.repeat(np.array(["a", "b", "c"]), 20),
            metric_columns=["m"], classifier="linear_svm", min_units=2, rng=r),
        "curate_and_label": lambda r: jnwb.curate_and_label(
            g.normal(size=(8, 4, 600)), 500.0, pitch_um=25.0, compute_xflip=False, rng=r),
        "shuffle_r2_ci": lambda r: jnwb.shuffle_r2_ci(a, a + b, n_shuffle=10, rng=r),
        "transfer_entropy": lambda r: jnwb.transfer_entropy(t1[:300], t2[:300], n_surrogates=5,
                                                            rng=r),
        "UnitAnalyzer.psth": lambda r: jnwb.UnitAnalyzer.psth(
            np.sort(g.uniform(0.0, 12.0, 300)), np.arange(1.0, 11.0), 10, window_ms=(-100, 200),
            rng=r),
        "xflip": lambda r: jnwb.xflip(x6, n_surrogates=5, rng=r),
        "vflip_aperiodic_gi": lambda r: jnwb.vflip_aperiodic_gi(
            np.abs(x6) + 0.1, np.linspace(1.0, 200.0, 200), n_permutations=19, rng=r),
        "vflip_aperiodic_gi_from_lfp": lambda r: jnwb.vflip_aperiodic_gi_from_lfp(
            g.normal(size=(6, 2000)), fs=1000.0, n_permutations=19, rng=r),
        "zflip": lambda r: jnwb.zflip(z4, 1000.0, orientation="superficial_to_deep",
                                      n_surrogates=5, rng=r),
        "shuffle_pvalue_paired": lambda r: jnwb.shuffle_pvalue_paired(a, b, 20, r),
        "shuffle_pvalue_unpaired": lambda r: jnwb.shuffle_pvalue_unpaired(a, b, 20, r),
        "paired_fire_prob_test": lambda r: jnwb.paired_fire_prob_test(a > 0, b > 0, 20, 20, r),
        "permute_labels": lambda r: jnwb.permute_labels(np.arange(10), scheme="global", rng=r),
        "build_permutation_plan": lambda r: jnwb.build_permutation_plan(
            np.arange(10) % 2, np.arange(10) // 5, n_permutations=3, rng=r),
        "synth.synth_white_noise": lambda r: synth.synth_white_noise(10, rng=r),
        "synth.synth_ar_noise": lambda r: synth.synth_ar_noise(50, tau_s=0.01, rng=r),
        "synth.synth_periodic_response": lambda r: synth.synth_periodic_response(2, 50, 1000.0,
                                                                                 rng=r),
        "synth.synth_correlation_blocks": lambda r: synth.synth_correlation_blocks(
            [2, 2], n_samples=50, rng=r),
        "synth.synth_phase_gradient": lambda r: synth.synth_phase_gradient(3, 100, 1000.0, rng=r),
        "synth.synth_unequal_groups": lambda r: synth.synth_unequal_groups(3, 4, 2, rng=r),
        "synth.synth_laminar_motif": lambda r: synth.synth_laminar_motif(16, 2000, rng=r),
        "synth.synth_vflip2_crossover": lambda r: synth.synth_vflip2_crossover(
            32, 500, 1000.0, z0=12, rng=r),
        "synth.build_canonical_tutorial_nwb": lambda r: synth.build_canonical_tutorial_nwb(
            seed=r, duration_s=2.0, n_trials=2),
        "testing.SynthNWBBuildOptions": lambda r: build_synth_nwb(
            SynthNWBBuildOptions(seed=r, n_events_per_table=3)),
        "testing.build_ground_truth_nwb": lambda r: build_ground_truth_nwb(
            GroundTruthSpec(fs_hz=200.0, duration_s=0.1, n_channels=4), rng=r),
        "testing.write_ground_truth_nwb": _write_gt_probe,
        "physmap": lambda r: _without_the_extra(
            lambda: jnwb.physmap({"a": w30, "b": w30[:, ::-1]}, resolution=1.0, embedding=False,
                                 rng=r)),
        "wavemap": lambda r: _without_the_extra(
            lambda: jnwb.wavemap(w30, resolution=1.5, embedding=False, rng=r)),
        "wavemap_resolution_sweep": lambda r: _without_the_extra(
            lambda: jnwb.wavemap_resolution_sweep(w30, [1.5], n_runs=1, fraction=1.0, rng=r)),
        "communication_subspace": lambda r: jnwb.communication_subspace(
            g.normal(size=(30, 4)), g.normal(size=(30, 3)), n_folds=3, n_surrogates=0,
            rng=r, signal_class="generic"),
        "canonical_correlation": lambda r: jnwb.canonical_correlation(
            g.normal(size=(30, 4)), g.normal(size=(30, 3)), n_folds=3, n_surrogates=0,
            rng=r, signal_class="generic"),
        "partial_directed_coherence": lambda r: jnwb.partial_directed_coherence(
            g.normal(size=(3, 80)), fs=200.0, order=2, n_freqs=16, n_surrogates=0,
            rng=r, signal_class="lfp"),
        "jpca": lambda r: jnwb.jpca(
            g.normal(size=(3, 12, 4)), dt_s=0.01, n_components=4, n_surrogates=0,
            rng=r, signal_class="generic"),
        "dpca": lambda r: jnwb.dpca(
            g.normal(size=(5, 3, 6)), n_components=2, n_surrogates=0,
            rng=r, signal_class="generic"),
        "poisson_hmm": lambda r: jnwb.poisson_hmm(
            g.poisson(2.0, size=(2, 3, 15)), bin_s=0.02, n_states=2, max_iter=5,
            n_restarts=1, rng=r, signal_class="spikes"),
        "point_process_glm": lambda r: jnwb.point_process_glm(
            g.poisson(2.0, size=30), g.normal(size=(30, 3)), bin_s=0.05,
            ridge_grid=0.1, n_folds=3, rng=r, signal_class="spikes"),
        "factor_analysis": lambda r: jnwb.factor_analysis(
            g.normal(size=(24, 5)), n_factors=2, n_folds=3, rng=r, signal_class="generic"),
        "subspace_alignment": lambda r: jnwb.subspace_alignment(
            g.normal(size=(20, 5)), g.normal(size=(20, 5)), n_dims=2, n_surrogates=0,
            rng=r, signal_class="generic"),
        "spike_field_coupling": lambda r: jnwb.spike_field_coupling(
            np.linspace(0.3, 1.7, 25), g.normal(size=2000), 1000.0, [20.0, 40.0],
            n_surrogates=0, rng=r),
        "temporal_generalization": lambda r: jnwb.temporal_generalization(
            g.normal(size=(20, 4, 5)), np.arange(20) % 2, n_splits=3,
            n_surrogates=0, rng=r, signal_class="generic"),
        "generalized_phase": lambda r: jnwb.generalized_phase(
            g.normal(size=(4, 100)), 500.0, pitch_um=100.0,
            n_surrogates=5, rng=r, signal_class="lfp"),
        "cross_correlogram": lambda r: jnwb.cross_correlogram(
            np.sort(g.uniform(0.0, 2.0, 30)), np.sort(g.uniform(0.0, 2.0, 30)),
            bin_ms=1.0, n_surrogates=5, rng=r),
        "oscillatory_bursts": lambda r: jnwb.oscillatory_bursts(
            g.normal(size=500), 500.0, np.array([20.0, 30.0]),
            n_surrogates=3, rng=r, signal_class="lfp"),
        "bicoherence": lambda r: jnwb.bicoherence(
            g.normal(size=500), 500.0, nperseg=100,
            n_surrogates=3, rng=r, signal_class="lfp"),
        "wavelet_coherence": lambda r: jnwb.wavelet_coherence(
            g.normal(size=(4, 200)), g.normal(size=(4, 200)), 500.0,
            np.array([20.0, 30.0]), n_surrogates=3, rng=r, signal_class="lfp"),
        "spike_triggered_average": lambda r: jnwb.spike_triggered_average(
            np.linspace(0.2, 0.8, 12), g.normal(size=500), 500.0,
            win_ms=(-40.0, 40.0), n_surrogates=3, rng=r),
        "population_coupling": lambda r: jnwb.population_coupling(
            g.poisson(2.0, size=(4, 40)), bin_ms=5.0, n_surrogates=3, rng=r),
        "intrinsic_timescale": lambda r: jnwb.intrinsic_timescale(
            g.normal(size=(8, 12)), bin_ms=20.0, n_bootstrap=3, rng=r, signal_class="generic"),
        "branching_ratio": lambda r: jnwb.branching_ratio(
            g.poisson(2.0, size=(4, 40)).astype(np.float64), bin_ms=5.0,
            null_method="time_shuffle", n_surrogates=3, rng=r, signal_class="spikes"),
        "neuronal_avalanches": lambda r: jnwb.neuronal_avalanches(
            g.poisson(0.6, size=(4, 80)).astype(np.float64), threshold=0.0,
            min_avalanches=5, null_method="time_shuffle", n_surrogates=3, rng=r,
            signal_class="spikes"),
        "detect_cell_assemblies": lambda r: jnwb.detect_cell_assemblies(
            g.poisson(2.0, size=(6, 40)),
            null_method="circular_shift", n_surrogates=3, rng=r, signal_class="spikes"),
        "mean_matched_fano_factor": lambda r: jnwb.mean_matched_fano_factor(
            g.poisson(4.0, size=(10, 8, 2)),
            n_resamples=3, n_bins=8, rng=r, signal_class="spikes"),
        "inter_trial_phase_coherence": lambda r: jnwb.inter_trial_phase_coherence(
            g.normal(size=(6, 120)), 250.0, np.array([20.0, 30.0]),
            null_method="phase_randomize", n_surrogates=3, rng=r, signal_class="lfp"),
        "multiset_cca": lambda r: jnwb.multiset_cca(
            [g.normal(size=(30, 3)) for _ in range(3)],
            n_components=1, ridge=0.1, n_folds=3, n_surrogates=3,
            surrogate_method="row_shuffle", rng=r, signal_class="generic"),
        "gaussian_copula_mi": lambda r: jnwb.gaussian_copula_mi(
            g.normal(size=(30, 2)), g.normal(size=(30, 2)),
            n_surrogates=3, rng=r, signal_class="generic"),
        "partial_information_decomposition": lambda r: jnwb.partial_information_decomposition(
            g.normal(size=(30, 2)), g.normal(size=(30, 2)), g.normal(size=30),
            n_surrogates=3, rng=r, signal_class="generic"),
        "cross_frequency_directionality": lambda r: jnwb.cross_frequency_directionality(
            g.normal(size=(4, 400)), 500.0, (4.0, 12.0), (45.0, 85.0),
            nperseg=200, n_surrogates=3, rng=r, signal_class="lfp"),
        "amplitude_envelope_correlation": lambda r: jnwb.amplitude_envelope_correlation(
            g.normal(size=(4, 3, 200)), fs=250.0, band_hz=(10.0, 25.0),
            n_surrogates=3, rng=r, signal_class="lfp"),
        "convergent_cross_mapping": lambda r: jnwb.convergent_cross_mapping(
            g.normal(size=60), g.normal(size=60),
            n_lib_samples=3, null_method="circular_shift",
            n_surrogates=3, rng=r, signal_class="generic"),
        "kuramoto_metastability": lambda r: jnwb.kuramoto_metastability(
            g.normal(size=(4, 3, 120)), fs=250.0, band_hz=(10.0, 25.0),
            null_method="circular_shift", n_surrogates=3, rng=r,
            signal_class="lfp"),
        "centered_kernel_alignment": lambda r: jnwb.centered_kernel_alignment(
            g.normal(size=(12, 4)), g.normal(size=(12, 5)),
            null_method="row_shuffle", n_surrogates=3, rng=r, signal_class="generic"),
        "gpfa": lambda r: jnwb.gpfa(
            g.poisson(2.0, size=(6, 4, 8)), bin_s=0.025,
            n_components=2, n_folds=3, max_iter=8, rng=r, signal_class="spikes"),
        "intrinsic_dimensionality": lambda r: jnwb.intrinsic_dimensionality(
            g.normal(size=(30, 5)), k=6, n_bootstrap=3, subsample_fraction=0.75,
            rng=r, signal_class="generic"),
        "decoder_activation_patterns": lambda r: jnwb.decoder_activation_patterns(
            g.normal(size=(16, 4)), g.normal(size=4),
            n_bootstrap=3, rng=r, signal_class="generic"),
    }


def _without_the_extra(call):
    """`wavemap` resolves `rng` before it imports the `wavemap` extra, so without the extra a
    value that reaches the ImportError was accepted; with it (CI) the full call runs."""
    try:
        return call()
    except ImportError as exc:
        assert "jnwb[wavemap]" in str(exc), exc
        return None


#: How each kind of value is spelled in the table, and one instance of it.
RNG_KINDS = {
    "`int`": lambda: 3,
    "`Generator`": lambda: np.random.default_rng(3),
    "`None`": lambda: None,
    "`SeedSequence`": lambda: np.random.SeedSequence(3),
    "bit generator": lambda: np.random.PCG64(3),
    "list": lambda: [1, 2],
    "`bool`": lambda: True,
    "`float`": lambda: 2.5,
}


def test_the_rng_row_accepts_and_refuses_what_it_says():
    """Every kind of value appears in exactly one of the row's two cells; each named as
    accepted is accepted by every function of the row, each in the other cell raises
    `TypeError` from every one."""
    row_key = "strict"
    cells = _rng_rows()[row_key]
    accepted_cell, refused_cell = cells[0], cells[2]
    probes = _rng_probes()
    wrong = []
    for kind, make in RNG_KINDS.items():
        where = (kind in accepted_cell, kind in refused_cell)
        assert where in ((True, False), (False, True)), f"{kind!r} in {row_key}: {where}"
        for name in sorted(_row_functions(cells[1])):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    probes[name](make())
                    outcome = "accepted"
                except TypeError:
                    outcome = "TypeError"
            expected = "accepted" if where[0] else "TypeError"
            if outcome != expected:
                wrong.append(f"{name} with {kind}: {outcome}, the page says {expected}")
    assert not wrong, "\n".join(wrong)


def test_the_statistics_page_states_the_default_seed_and_links_the_table():
    text = _flat(_page("docs/07_statistical_inference_and_nulls.md"))
    assert "The `StatisticalAnalysis` methods that take `rng` default to the seed `42`." in text
    assert "(10_operation_specifications.md#1-rng-convention)" in text
    defaults = {q: p.default for q, p in _public_rng_parameters()
                if q.startswith("StatisticalAnalysis.")}
    # Four methods took `rng` first; exploratory_compare and confirmatory_compare take it too.
    assert len(defaults) == 6 and all(d == 42 for d in defaults.values()), defaults


# --------------------------------------------------------------- structured returns


def _result_class(name):
    import jnwb.testing.synth as synth

    obj = getattr(jnwb, name, None) or getattr(synth, name, None)
    return obj if inspect.isclass(obj) else None


def test_the_structured_return_bullet_splits_every_result_class_by_mapping_access():
    """The classes are the ones the operation table returns plus the bullet's examples; each
    must be in the mapping list or the attribute-only list, as the class actually is."""
    page = _page("docs/10_operation_specifications.md")
    table = page.split("\n## 2. Operation Specifications\n", 1)[1]
    returned = {n for line in table.splitlines() if line.startswith("| `")
                for n in _ticked(stack_parse.cells(line)[5])
                if re.fullmatch(r"[A-Z]\w+", n) and _result_class(n)}
    section = page.split("### 4. Structured Return Types", 1)[1].split("###", 1)[0]
    examples = set(_ticked(re.search(r"\(e\.g\. ([^)]*)\)", section).group(1)))
    classes = returned | examples
    assert {"ProbeGeometry", "SynthLaminarReceipt", "VFlipResult"} <= returned, returned
    flat = _flat(section)
    mapping = set(_ticked(re.search(r"- ((?:`\w+`(?:, | and ))+`\w+`) implement `\.to_dict\(\)`",
                                    flat).group(1)))
    attribute_only = set(_ticked(re.search(r"serialize\. (.*?) are attribute-only", flat).group(1)))
    live_mapping = {n for n in classes
                    if hasattr(_result_class(n), "to_dict")
                    and hasattr(_result_class(n), "__getitem__")}
    assert mapping == live_mapping, (sorted(mapping), sorted(live_mapping))
    assert attribute_only == classes - live_mapping, (sorted(attribute_only),
                                                      sorted(classes - live_mapping))
    for name in attribute_only:
        cls = _result_class(name)
        assert not hasattr(cls, "to_dict") and not hasattr(cls, "__getitem__"), name


# --------------------------------------------------------------- per-iteration seeds


def _recorded_items(monkeypatch, module, call):
    """The items each `parallel_map` call in `module` received while `call` ran."""
    import importlib

    mod = importlib.import_module(module)
    original, seen = mod.parallel_map, []

    def recording(fn, items, *args, **kwargs):
        seen.append(list(items))
        return original(fn, items, *args, **kwargs)

    monkeypatch.setattr(mod, "parallel_map", recording)
    call()
    return seen


def test_every_parallel_draw_is_made_before_the_workers_start(monkeypatch):
    """The property (identical at every `n_jobs`) is exercised by `tests/test_parallel.py`;
    this pins the mechanism each row names: what the workers are handed is already drawn."""
    from jnwb._parallel import spawn_seeds

    page = _page("docs/10_operation_specifications.md")
    flat = _flat(page)
    assert ("a result computed across workers is fixed by iteration index and identical at "
            "every `n_jobs`, because every draw an iteration needs is made from the caller's "
            "`rng` before any worker starts") in flat
    rows = {cells[0]: cells[1] for line in page.splitlines()
            if line.startswith("| `") and line.count("|") == 3
            for cells in [stack_parse.cells(line)]}
    assert set(rows) == {"`cluster_permutation_test`", "`jrsa`", "`cross_area_coherence`"}, rows

    # cluster_permutation_test: the workers get spawn_seeds(rng, n_permutations).
    cell = rows["`cluster_permutation_test`"]
    assert "`jnwb._parallel.spawn_seeds`" in cell
    assert "`np.random.SeedSequence(entropy).spawn(n_permutations)`" in cell
    x = np.random.default_rng(1).normal(size=(8, 20))
    home = jnwb.cluster_permutation_test.__module__  # where it looks `parallel_map` up
    seen = _recorded_items(monkeypatch, home, lambda: jnwb.cluster_permutation_test(
        x, x + 0.1, n_permutations=12, rng=np.random.default_rng(5)))
    entropy = int(np.random.default_rng(5).integers(0, 2**63 - 1))
    expected = np.random.SeedSequence(entropy).spawn(12)
    got = seen[0]
    assert len(got) == 12
    for g, e in zip(got, expected):
        np.testing.assert_array_equal(g.generate_state(4), e.generate_state(4))
    reference = spawn_seeds(np.random.default_rng(5), 12)
    np.testing.assert_array_equal(reference[3].generate_state(4), got[3].generate_state(4))

    # jrsa: one integer seed per permutation.
    assert rows["`jrsa`"] == "one integer seed per permutation"
    j = np.random.default_rng(2).normal(size=(6, 5, 30))
    from jnwb.jrsa import _permutation_test

    home = _permutation_test.__module__  # where the permutations look `parallel_map` up
    seen = _recorded_items(monkeypatch, home, lambda: jnwb.jrsa(
        j, j[::-1], metric="pearson", permutations=15, rng=0))
    assert len(seen) == 1 and len(seen[0]) == 15
    assert all(isinstance(s, (int, np.integer)) for s in seen[0]), seen[0][:3]

    # cross_area_coherence: every surrogate shift, drawn from rng.
    assert rows["`cross_area_coherence`"] == "every surrogate shift"
    s = np.random.default_rng(3).normal(size=(2, 4000))
    home = jnwb.cross_area_coherence.__module__  # where it looks `parallel_map` up
    seen = _recorded_items(monkeypatch, home, lambda: jnwb.cross_area_coherence(
        s[0], s[1], fs=1000.0, freq_bands="canonical", n_surrogates=6, rng=11))
    shifts = np.random.default_rng(11).integers(1, 4000 - 1, size=6)
    assert [int(v) for v in seen[0]] == [int(v) for v in shifts]


# --------------------------------------------------------------- compare_session_quality


def test_compare_session_quality_reads_the_columns_the_page_names():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    page = _page("docs/09_decoding_and_visual_qc.md")
    assert "compare_sessions" not in page
    comment = re.search(r"# Multi-session QC comparison bars:(.*?)\nfig_comp", page, re.S)
    assert comment, "the compare_session_quality comment moved"
    text = comment.group(1).replace("#", " ")
    required_part, optional_part = text.split("optionally", 1)
    required = re.findall(r"\b(session_id|snr_mean|total_units|snr_good_rate)\b", required_part)
    optional = re.findall(r"\b(snr_good_rate)\b", optional_part)
    assert required == ["session_id", "snr_mean", "total_units"] and optional == ["snr_good_rate"]

    assert "snr_good_rate (a fraction, 0 to 1)" in text.replace("\n", " ").replace("  ", " ")

    frame = pd.DataFrame({"session_id": ["a", "b"], "snr_mean": [1.2, 0.4],
                          "total_units": [10, 4]})
    plt.close(jnwb.visual_qc.compare_session_quality(frame))
    # A fraction in, a percentage drawn: 0.6 is a bar of height 60.
    fig = jnwb.visual_qc.compare_session_quality(frame.assign(snr_good_rate=[0.6, 0.2]))
    heights = [p.get_height() for p in fig.axes[2].patches]
    assert np.allclose(heights, [60.0, 20.0]), heights
    plt.close(fig)
    for column in required:
        with pytest.raises(KeyError):
            jnwb.visual_qc.compare_session_quality(frame.drop(columns=column))
    plt.close("all")


# --------------------------------------------------------------- layout basis


def test_the_errors_page_lists_every_layout_basis():
    from jnwb.nwb_inspect import _resolve_layout

    produced = {
        _resolve_layout((1000, 64), 64)[1],
        _resolve_layout((64, 1000), None, "TimeSeries")[1],
        _resolve_layout((64, 1000), None, "ElectricalSeries")[1],
        _resolve_layout((64, 1000), None)[1],
    }
    page = _page("docs/errors.md")
    section = page.split("### `ChannelIndexError`", 1)[1].split("\n### ", 1)[0]
    listed = {stack_parse.cells(row)[0].strip("`") for row in section.splitlines()
              if row.startswith("| `")}
    assert produced == listed == {"electrode_count", "schema", "shape"}, (produced, listed)


# --------------------------------------------------------------- directed matrix


def test_the_network_matrix_is_directed_with_the_orientation_the_page_states():
    page = _page("docs/08_directed_connectivity_and_information.md")
    assert "Net matrix" not in page and 'print("Directed matrix shape:"' in page
    stated = re.search(r"# M\[i, j\]: influence of ([ij]) on ([ij])", page)
    assert stated, "the orientation comment moved"
    source, target = stated.groups()
    rng = np.random.default_rng(0)
    x = rng.normal(size=400)
    y = np.roll(x, 1) + 0.5 * rng.normal(size=400)          # A drives B
    net = jnwb.directed_network({"A": x, "B": y, "C": rng.normal(size=400)},
                                method="granger", order=2, fdr=False, n_surrogates=0, rng=0)
    m = net["matrix"]
    a, b = net["labels"].index("A"), net["labels"].index("B")
    index = {"i": a, "j": b} if (source, target) == ("i", "j") else {"i": b, "j": a}
    assert m[index["i"], index["j"]] > 10 * m[index["j"], index["i"]], m
    off = ~np.eye(3, dtype=bool)
    assert not np.allclose(m[off], -m.T[off]), "the matrix reads as a net matrix"


# --------------------------------------------------------------- testing.synth row


def test_the_synth_row_states_what_each_builder_returns():
    import jnwb.testing.synth as synth

    row = _table_row(_page("docs/10_operation_specifications.md"), "`testing.synth`")
    output = row[5]
    builders = {n for n, f in vars(synth).items()
                if inspect.isfunction(f) and f.__module__ == synth.__name__
                and not n.startswith("_")}
    stated = {}
    for clause in output.split(";"):
        names = re.findall(r"`(synth_\w+|build_\w+)`", clause)
        kind = clause.split(" from ", 1)[0].strip().rstrip(".")
        for n in names:
            stated[n] = kind
    assert set(stated) == builders, (sorted(stated), sorted(builders))
    for name, kind in stated.items():
        ann = str(inspect.signature(getattr(synth, name)).return_annotation)
        if kind == "`np.ndarray`":
            assert ann == "np.ndarray", (name, ann)
        elif kind.startswith("a `"):
            assert ann == kind[3:-1], (name, ann)
        else:
            # Count top-level items of `Tuple[...]`, so `Dict[str, Any]` counts as one.
            inner = ann[len("Tuple["):-1]
            depth, items = 0, 1
            for ch in inner:
                depth += ch == "["
                depth -= ch == "]"
                items += ch == "," and depth == 0
            assert ann.startswith("Tuple[") and items == kind.count(",") + 1, (name, ann, kind)


# --------------------------------------------------------------- jrsa nan_policy


def _conditions():
    rng = np.random.default_rng(0)
    x1 = rng.normal(size=(6, 10, 40))
    return x1, x1 + rng.normal(size=x1.shape)


def test_the_page_says_every_metric_raises_when_no_sample_remains():
    text = _flat(_page("docs/03_representational_similarity_jrsa.md"))
    assert "if none remain, every metric raises `ValueError`" in text, "the nan_policy statement moved"


@pytest.mark.parametrize("metric", sorted(importlib.import_module("jnwb.jrsa")._METRIC_DISPATCH))
def test_an_empty_condition_raises_for_every_metric(metric):
    """A slice NaN throughout that every observation crosses: a condition for the paired
    metrics, whose observations are last-axis samples, and a unit for the row metrics,
    whose observations are the conditions of axis 0."""
    x1, x2 = _conditions()
    if metric in importlib.import_module("jnwb.jrsa")._OBSERVATION_AXIS_0_METRICS:
        x1[:, 2] = np.nan
    else:
        x1[2] = np.nan
    with pytest.raises(ValueError):
        jnwb.jrsa(x1, x2, metric=metric, stats=False, rng=0)


def test_one_nan_sample_drops_that_sample_from_every_condition():
    x1, x2 = _conditions()
    holed = x1.copy()
    holed[2, 3, 7] = np.nan
    got = float(jnwb.jrsa(holed, x2, metric="pearson", stats=False, rng=0).value)
    dropped = float(jnwb.jrsa(np.delete(x1, 7, -1), np.delete(x2, 7, -1),
                              metric="pearson", stats=False, rng=0).value)
    assert got == dropped


# --------------------------------------------------------------- aperiodic sign


def test_the_aperiodic_exponent_is_positive_and_the_tilt_slope_is_negative():
    text = _flat(_page("docs/04_spectral_analysis_and_tfr.md"))
    assert "slope = -exponent" in text
    fit_near = float(re.search(r"`aperiodic_fit` returns that exponent, near ([+-]\d)", text)[1])
    tilt_near = float(re.search(r"`spectral_tilt` returns the slope, near ([+-]\d)", text)[1])

    # The trace of the page's figure: a random walk plus a 10 Hz rhythm.
    fs = 1000.0
    t = np.arange(5000) / fs
    walk = np.cumsum(np.random.default_rng(12).standard_normal(len(t)))
    lfp = (walk - walk.mean()) / walk.std() + 0.8 * np.sin(2 * np.pi * 10.0 * t)
    tilt = jnwb.spectral_tilt(lfp, fs=fs, freq_range=(2.0, 90.0))["slope"]
    freqs, psd = jnwb.compute_psd(lfp, fs=fs)
    fit = jnwb.aperiodic_fit(freqs[1:], psd[1:], freq_range=(2.0, 90.0), mode="fixed").exponent
    assert abs(tilt - tilt_near) < 0.5, tilt
    assert abs(float(fit) - fit_near) < 0.5, fit
    assert float(fit) > 0 > tilt, (fit, tilt)


# --------------------------------------------------------------- zflip raises


def _zflip_input(n_channels=4, n_samples=2000):
    return np.random.default_rng(1).normal(size=(n_channels, n_samples))


ZFLIP_OK = dict(fs=1000.0, orientation="superficial_to_deep", n_surrogates=0)

ZFLIP_RAISES = {
    "orientation outside the two orders": (_zflip_input(), {"orientation": "up"}),
    "not 2-D": (np.zeros((4, 4, 50)), {}),
    "fewer than 3 channels": (_zflip_input(2), {}),
    "a NaN sample": (np.where(np.eye(4, 2000, 5) > 0, np.nan, _zflip_input()), {}),
    "fs not positive": (_zflip_input(), {"fs": 0.0}),
    "pitch_um not positive": (_zflip_input(), {"pitch_um": -1.0}),
    "freq_range not increasing": (_zflip_input(), {"freq_range": (35.0, 15.0)}),
    "alpha outside (0, 1)": (_zflip_input(), {"alpha": 1.5}),
    "negative n_surrogates": (_zflip_input(), {"n_surrogates": -1}),
    "threshold outside [0, 1]": (_zflip_input(), {"min_wpli": 2.0}),
    "one segment": (_zflip_input(), {"nperseg": 2000, "noverlap": 0}),
}


def _zflip_cell():
    return _table_row(_page("docs/10_operation_specifications.md"), "`zflip`")[6]


def test_the_zflip_row_lists_only_raises_the_code_has():
    cell = _zflip_cell()
    for absent in ("imaginary coherency", "ill-conditioned"):
        assert absent not in cell, f"the zflip row still claims a raise for {absent}"
    for phrase in ("fewer than 3 channels", "NaN or Inf", "fewer than 2 segments",
                   "`TypeError` when `orientation` is omitted",
                   "Fewer than 3 frequency bins in `freq_range_hz` returns `accepted=False`."):
        assert phrase in cell, phrase
    with pytest.raises(TypeError):
        jnwb.zflip(_zflip_input(), fs=1000.0)
    # Identical channels have zero imaginary coherency; no raise follows from it.
    same = np.tile(_zflip_input(1), (4, 1))
    jnwb.zflip(same, **ZFLIP_OK)
    # With surrogates, so the rejection is the bin count's and not the missing null's: at
    # n_surrogates=0 every fit is rejected whatever freq_range holds.
    narrow = jnwb.zflip(_zflip_input(), **{**ZFLIP_OK, "freq_range": (15.0, 15.5),
                                           "n_surrogates": 20})
    assert narrow.accepted is False
    assert "Insufficient frequency bins" in narrow.rejection_reason


@pytest.mark.parametrize("case", sorted(ZFLIP_RAISES))
def test_each_listed_zflip_condition_raises(case):
    data, overrides = ZFLIP_RAISES[case]
    with pytest.raises(ValueError):
        jnwb.zflip(data, **{**ZFLIP_OK, **overrides})


# --------------------------------------------------------------- sliding-window p floor


def test_the_sliding_window_recipe_states_the_floor_its_null_imposes():
    page = _page("docs/03_representational_similarity_jrsa.md")
    recipe = page.split("### Sliding Windows", 1)[1].split("## 4.", 1)[0]
    width = int(re.search(r"width, step = (\d+), \d+", recipe)[1])
    lag = int(re.search(r"lag=(\d+)", recipe)[1])
    n = width - lag
    text = _flat(recipe)
    # The shift rotates the whole window, so the identity is one of `width` rotations, and the
    # two-sided p is twice the greater tail's 1 / width.
    assert f"leaving {n} pairs. The circular-shift null rotates all {width}, so p cannot fall " \
           f"below about 2/{width}, which is above 0.05" in text
    assert 2 / width > 0.05

    # x2 is x1 moved back by the lag, so the lagged pairs are identical and the observed
    # value is the largest any shift can give: p sits at the floor.
    x1 = np.random.default_rng(2).normal(size=(12, 10, 50))
    x2 = np.roll(x1, -lag, axis=-1)
    res = jnwb.jrsa(x1, x2, metric="pearson", window=(0, width), lag=lag, rng=0)
    assert res.execution["n_overlap"] == n
    assert res.p > 0.05 and abs(res.p - 2 / width) < 0.03, res.p


# --------------------------------------------------------------- directed jrsa metrics


def _directed_pair(n=4000):
    """`d` drives `f` one sample later, with its own noise on `f`."""
    rng = np.random.default_rng(1)
    d = rng.normal(size=n)
    f = 0.3 * rng.normal(size=n)
    f[1:] += 0.8 * d[:-1]
    return d, f


def test_the_jrsa_direction_table_matches_the_connectivity_functions():
    page = _page("docs/03_representational_similarity_jrsa.md")
    table = page.split("**Direction of the directed metrics**", 1)[1].split("- **Tensor", 1)[0]
    table = "\n".join(line.strip() for line in table.splitlines())
    d, f = _directed_pair()

    def lead(metric, driver, follower, **kw):
        return float(jnwb.jrsa(driver, follower, metric=metric, stats=False, **kw).value)

    for metric, connectivity in (("granger_ssr_ftest", jnwb.granger),
                                 ("transfer_entropy_histogram_nats", jnwb.transfer_entropy)):
        cells = _table_row(table, f'`"{metric}"`')
        assert cells[1].startswith("x2 → x1"), cells
        assert "the reverse of" in cells[2], cells
        # The page puts the driver second: jrsa(f, d) is d -> f, so it is the larger value and
        # equals the connectivity function called with the driver first.
        assert lead(metric, f, d) > 10 * lead(metric, d, f), metric
        result = connectivity(d, f, **({"n_surrogates": 0} if connectivity is jnwb.transfer_entropy
                                       else {}))
        assert result.x_to_y > 10 * result.y_to_x, metric

    cells = _table_row(table, '`"phase_slope"`')
    assert cells[1].startswith("positive when x1 leads x2"), cells
    assert "the same sign as" in cells[2], cells
    kw = dict(fs=1000.0, bands=(10.0, 200.0))
    assert lead("phase_slope", d, f, **kw) > 0
    assert lead("phase_slope", f, d, **kw) < 0
    assert jnwb.phase_slope_index(d, f, **kw).x_to_y > 0


# --------------------------------------------- the loop and the one-call sliding analysis


def test_the_sliding_window_loop_and_the_one_call_analysis_agree():
    page = _page("docs/03_representational_similarity_jrsa.md")
    section = page.split("### Sliding Windows", 1)[1].split("## 4.", 1)[0]
    assert "every window in one call with `sliding=True`" in _flat(section)
    code = re.search(r"```python\n(.*?)```", section, re.S)[1]

    x1 = np.random.default_rng(2).normal(size=(12, 10, 50))
    x2 = np.random.default_rng(3).normal(size=(12, 10, 50))
    scope = {"np": np, "jnwb": jnwb, "x1": x1, "x2": x2}
    exec(compile(code, "docs/03 sliding loop", "exec"), scope)
    width, step, lag = scope["width"], scope["step"], 5
    values = scope["values"]
    assert values.shape == (len(range(0, 50 - width + 1, step)),) == (7,)
    assert len(scope["starts"]) == values.shape[0], "the docs loop must yield one start per window"
    ps = []
    for s, value in zip(scope["starts"], values):
        sliced = jnwb.jrsa(x1[..., s:s + width], x2[..., s:s + width], metric="pearson",
                           lag=lag, rng=0)
        assert value == float(sliced.value), s
        ps.append(float(sliced.p))
    assert len({round(float(v), 12) for v in values}) == len(values), "windows repeat one value"
    one_call = jnwb.jrsa(x1, x2, metric="pearson", window=width, step=step, sliding=True,
                         lag=lag, rng=0)
    np.testing.assert_allclose(one_call.value, values, rtol=1e-12)
    np.testing.assert_array_equal(one_call.p, ps)
    with pytest.raises(ValueError, match="sliding=True needs window to be an int width"):
        jnwb.jrsa(x1, x2, metric="pearson", window=(0, width), sliding=True)


# --------------------------------------------------------------- transfer entropy source window


def _lag_set(page: str, l: int, u: int) -> set:
    """The lags (t minus the index) the page's source window `X_{a:b}` spans, read off its
    formula by evaluating each endpoint at t = 0."""
    match = re.search(r"X_\{(t-u(?:-l(?:\+1)?)?):(t-u(?:-l(?:\+1)?)?)\}", page)
    assert match, "the transfer-entropy formula no longer writes its source window"
    ends = [-eval(compile(e, "<window>", "eval"), {"__builtins__": {}}, {"t": 0, "u": u, "l": l})
            for e in match.groups()]
    return set(range(min(ends), max(ends) + 1))


def test_the_transfer_entropy_source_window_is_the_l_samples_ending_at_the_delay():
    page = _page("docs/08_directed_connectivity_and_information.md")
    assert "`k` is the target history, `l` the source history and $u$ is `delay`" in _flat(page)
    l, u, n = 3, 1, 6000
    window = _lag_set(page, l, u)
    assert len(window) == l, window

    te = {}
    for lag in range(0, u + l + 2):
        rng = np.random.default_rng(5)
        x = rng.normal(size=n)
        y = 0.3 * rng.normal(size=n)
        y[lag:] += x[:n - lag]
        te[lag] = jnwb.transfer_entropy(x, y, k=1, l=l, delay=u, n_surrogates=0).x_to_y
    inside = {lag: v for lag, v in te.items() if lag in window}
    outside = {lag: v for lag, v in te.items() if lag not in window}
    assert min(inside.values()) > 0.5 > 0.05 > max(outside.values()), te


# --------------------------------------------------------------- alignment for either storage


def _stored_session(path, start_s, storage):
    """A file whose every sample holds its own session time, stored with `starting_time` and
    `rate` or with `timestamps`; four trials at `start_s` plus 0.5, 1.0, 1.5 and 2.0 s."""
    from datetime import datetime, timezone

    from pynwb import NWBFile, NWBHDF5IO
    from pynwb.ecephys import ElectricalSeries

    nwb = NWBFile(session_description="storage", identifier=f"{storage}{start_s}",
                  session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc))
    device = nwb.create_device(name="probe")
    group = nwb.create_electrode_group(name="shank0", description="d", location="unknown",
                                       device=device)
    for index in range(2):
        nwb.add_electrode(group=group, location="unknown", x=0.0, y=0.0, z=float(index))
    session_s = start_s + np.arange(3000) / 1000.0
    timing = ({"starting_time": start_s, "rate": 1000.0} if storage == "rate"
              else {"timestamps": session_s})
    nwb.add_acquisition(ElectricalSeries(
        name="probe_0_lfp", data=np.column_stack([session_s, session_s]),
        electrodes=nwb.create_electrode_table_region([0, 1], "all"), **timing))
    nwb.add_trial_column(name="stimulus", description="stimulus label")
    for index, lag in enumerate((0.5, 1.0, 1.5, 2.0)):
        nwb.add_trial(start_time=start_s + lag, stop_time=start_s + lag + 0.05,
                      stimulus="grating" if index % 2 == 0 else "blank")
    nwb.add_unit(spike_times=[start_s + 0.6])
    with NWBHDF5IO(str(path), "w") as io:
        io.write(nwb)


def _fenced_python(page: str, *needles: str) -> str:
    blocks = [b for b in re.findall("```python\n(.*?)```", page, re.S)
              if all(n in b for n in needles)]
    assert len(blocks) == 1, (needles, len(blocks))
    return blocks[0]


@pytest.mark.parametrize("storage", ["rate", "timestamps"])
@pytest.mark.parametrize("start_s", [0.0, 100.0])
def test_the_alignment_patterns_put_each_epoch_on_its_onset_for_either_storage(
        tmp_path, monkeypatch, storage, start_s):
    import warnings

    _stored_session(tmp_path / "session.nwb", start_s, storage)
    mistakes = _page("docs/common_mistakes.md")
    mistakes_block = _fenced_python(mistakes, "epoch_continuous(", "acquisition_channel(")

    monkeypatch.chdir(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        mistakes_scope: dict = {"jnwb": jnwb}
        exec(compile(mistakes_block, "common_mistakes.md", "exec"), mistakes_scope)

    at_zero = mistakes_scope["epochs"][:, int(np.argmin(np.abs(mistakes_scope["t"])))]
    np.testing.assert_allclose(at_zero, start_s + np.array([0.5, 1.0, 1.5, 2.0]), rtol=0, atol=1e-9)
    assert mistakes_scope["start_s"] == pytest.approx(start_s)


# --------------------------------------------------------------- unit to layer composition


def _composition_inputs(n=24):
    import pandas as pd
    from jnwb.testing.synth import synth_laminar_motif

    receipt = synth_laminar_motif(n_channels=n, n_samples=6000, fs=1000.0, c_crossover=6.0,
                                  pitch_um=50.0, rng=0)
    electrodes_df = pd.DataFrame({"id": np.arange(n), "x": 0.0, "y": 0.0,
                                  "z": np.arange(n) * receipt.pitch_um,
                                  "location": "V1"}).set_index("id", drop=False)
    units_df = pd.DataFrame({"unit_id": np.arange(6), "peak_channel_id": [0, 3, 12, 18, 23, 99],
                             "quality": [1.0] * 6})
    return {"jnwb": jnwb, "lfp": receipt.lfp, "fs": receipt.fs,
            "electrodes_df": electrodes_df, "units_df": units_df}


def test_the_unit_to_layer_composition_on_the_addressing_page_runs_and_reads_the_peak_channel():
    page = _page("docs/02_paths_addressing_metadata.md")
    section = page.split("### Unit to Layer", 1)[1].split("### Probe Geometry", 1)[0]
    code = re.search(r"```python\n(.*?)```", section, re.S)[1]
    scope = _composition_inputs()
    exec(compile(code, "docs/02 unit to layer", "exec"), scope)
    units, layers = scope["enriched_units"], scope["layers"]

    assert "layer" not in jnwb.enrich_units_dataframe(
        scope["units_df"], scope["electrodes_df"], depth_unit="um").columns
    assert scope["vflip_result"].accepted
    assert set(layers.values()) >= {"input", "deep"}, "an all-na labelling proves no lookup"
    for channel, layer in zip(units["peak_channel_id"], units["layer"]):
        assert layer == layers.get(channel, "na"), channel
    assert units["layer"].iloc[-1] == "na", "a peak channel off the shaft must not get a layer"
    assert (units["layer"] != units["depth_class"].str.lower()).any(), (
        "the page says the two columns can disagree")

    scope = _composition_inputs()
    scope["lfp"] = np.random.default_rng(0).normal(size=scope["lfp"].shape)
    exec(compile(code, "docs/02 unit to layer", "exec"), scope)
    assert not scope["vflip_result"].accepted
    assert set(scope["enriched_units"]["layer"]) == {"na"}
    text = _flat(section)
    assert "Every unit is `\"na\"` when the profile is rejected" in text


# --------------------------------------------------------------- statements that sat in docstrings


def test_the_page_states_the_wpli_default_the_signature_has():
    default = inspect.signature(jnwb.zflip).parameters["min_wpli"].default
    page = _page("docs/laminar.md")
    assert f"`min_wpli` (default {default})" in page


def test_the_rdm_similarity_page_says_its_p_is_not_a_relatedness_test():
    page = _flat(_page("docs/03_representational_similarity_jrsa.md"))
    assert "`p_val` is not a valid test of RDM relatedness" in page
    assert "permute the condition labels" in page and '"Step 5"' in page
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=10), rng.normal(size=10)
    assert np.isnan(jnwb.rdm_similarity(a, b, metric="cosine")[1])
    assert "not a valid test of RDM relatedness" in " ".join(
        inspect.getdoc(jnwb.rdm_similarity).split())


def test_the_stored_seek_exception_on_the_streaming_page_is_the_one_the_code_makes():
    page = _flat(_page("docs/reading_nwb.md"))
    assert ("A stored entry is seeked past what the slice skips, except on CPython 3.12.0"
            in page)
    assert "A compressed entry is read forward" in page
    doc = " ".join(inspect.getdoc(jnwb.io._stored_seek_is_reliable).split())
    assert "CPython 3.12.0 loses count of the bytes left in a stored entry" in doc


def test_imaginary_coherency_sign_holds_below_pi_and_reverses_beyond_it():
    rng = np.random.default_rng(3)
    fs = 500.0
    x = rng.standard_normal(40_000)
    spectrum = np.fft.rfft(x)

    def lagged(phase):
        return np.fft.irfft(spectrum * np.exp(-1j * phase), n=x.size)

    below = jnwb.imaginary_coherency(x, lagged(0.5), fs=fs, freq_range=(5.0, 80.0),
                                     signal_class="lfp")
    beyond = jnwb.imaginary_coherency(x, lagged(4.0), fs=fs, freq_range=(5.0, 80.0),
                                      signal_class="lfp")
    assert below["icoh_mean"] > 0, below
    assert beyond["icoh_mean"] < 0, beyond
    arch_flat = _flat(_page("docs/architecture.md"))
    assert "coherence_and_tfr.md" in arch_flat, "docs/architecture.md lacks pointer to coherence_and_tfr.md"
    assert "below pi" not in arch_flat, "docs/architecture.md still states the unwrapped 'below pi' form"

    coh_flat = _flat(_page("docs/coherence_and_tfr.md"))
    assert "wrapped lag phase is in (0, pi)" in coh_flat, "docs/coherence_and_tfr.md lacks the (0, pi) condition"
    assert "in (pi, 2pi) the sign reverses" in coh_flat, "docs/coherence_and_tfr.md lacks the (pi, 2pi) reversal"
    assert "below pi" not in coh_flat, "docs/coherence_and_tfr.md still states the unwrapped 'below pi' form"
