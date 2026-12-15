"""A skill routes to an operation or it declines, and the routed call says which.

Four outcomes, each settled by a real call into jnwb on small synthetic arrays:

    supported  the routed call runs and returns the documented value
    request    missing input is requested: the call raises and names what is missing
    failure    a non-identifiable result is reported as a failure -- a raise, a rejection
               flag, or NaN/None with a flag -- never as a plausible number
    decline    an unsupported claim is declined: the call raises, or the skill text declines
               the claim and the routed call exposes no output that could carry it

Every skill on disk is either tested for an outcome here or listed in ``NOT_REQUIRED`` with
the reason it needs none; ``test_every_skill_outcome_is_tested_or_excused`` holds the two
together. ``test_a_row_states_the_undefined_case`` covers calls that once returned a finite
value for a case with no estimate: each now returns NaN with its flag, and the routing row
states that value; when the code changes, the row and this test change with it.
"""

from __future__ import annotations

import ast
import inspect
import re
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
OUTCOMES = jnwb.Preflight.OUTCOMES

_ROUTER = (
    "routes to the domain skills and runs no operation of its own; each outcome is tested at "
    "the skill it routes to"
)

NOT_REQUIRED: dict[tuple[str, str], str] = {
    **{("jnwb", o): _ROUTER for o in OUTCOMES},
    ("jnwb-figures", "request"): (
        "its routes draw arrays and axes the caller already holds; no scientific input can be "
        "missing"
    ),
    ("jnwb-figures", "failure"): "it estimates nothing, so there is no estimate to fail",
    ("jnwb-figures", "decline"): (
        "it draws values and states no inference; a figure's barred claim is sealed through "
        "jnwb-landmark-viz"
    ),
    ("jnwb-landmark-viz", "failure"): "it renders values the caller computed and estimates nothing",
}

CASES: dict[tuple[str, str], object] = {}


def case(skill: str, outcome: str):
    def register(fn):
        assert (skill, outcome) not in CASES, (skill, outcome)
        CASES[(skill, outcome)] = fn
        return fn

    return register


def skill_text(name: str) -> str:
    """The skill's text with every run of whitespace collapsed, so line wrapping is irrelevant."""
    base = SKILLS_DIR / name
    parts = [(base / "SKILL.md").read_text(encoding="utf-8")]
    refdir = base / "references"
    if refdir.is_dir():
        parts += [p.read_text(encoding="utf-8") for p in sorted(refdir.glob("*.md"))]
    return re.sub(r"\s+", " ", "\n".join(parts))


def assert_states(skill: str, *phrases: str) -> None:
    text = skill_text(skill)
    missing = [p for p in phrases if p not in text]
    assert not missing, f"skills/{skill}/SKILL.md no longer states {missing}"


def _propagating_lfp(n_channels=8, n=2000, lag=2, noise=0.05, seed=0):
    """Broadband source reaching each deeper contact ``lag`` samples later."""
    rng = np.random.default_rng(seed)
    src = rng.normal(size=n + lag * n_channels)
    off = lag * n_channels
    lfp = np.stack([src[off - k * lag: off - k * lag + n] for k in range(n_channels)])
    return lfp + noise * rng.normal(size=lfp.shape)


def _directed_pair(seed=0, n=1000):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    y = np.zeros(n)
    y[1:] = 0.5 * x[:-1] + 0.5 * rng.normal(size=n - 1)
    return x, y


def _nwb():
    from jnwb.testing.nwb_fixtures import build_synth_nwb, canonical_co_resident_options

    return build_synth_nwb(canonical_co_resident_options())


def _canvas():
    pytest.importorskip("plotly")
    import jnwb.vis as jviz

    return jviz, jviz.PlotlyPublicationCanvas(layout="1col", height_mm=60, rows=1, cols=1, tags=[["A"]])


def _spectrolaminar(crossover_depth=None):
    jviz, canvas = _canvas()
    rng = np.random.default_rng(0)
    kwargs = {} if crossover_depth is None else {"crossover_depth": crossover_depth}
    jviz.laminar.plot_spectrolaminar_map(
        canvas=canvas, row=0, col=0, rel_power=rng.random((20, 8)),
        freqs=np.arange(1, 21), depths=np.linspace(0.0, 1.0, 8), depth_unit="relative", **kwargs,
    )
    notes = [a.text for a in canvas.fig.layout.annotations if "Crossover" in (a.text or "")]
    return canvas, notes


# --------------------------------------------------------------------------------- spiking


@case("jnwb-spiking", "supported")
def _():
    t = np.arange(0.0, 300.0, 1.0)
    fit = jnwb.fit_exponential_onset(t, np.where(t >= 100.0, 10.0, 1.0), t0_bounds_ms=(0.0, 250.0))
    assert fit["bound_status"] is None
    assert abs(fit["t0"] - 100.0) < 2.0


@case("jnwb-spiking", "request")
def _():
    with pytest.raises(ValueError, match="requires window_s"):
        jnwb.bin_spikes(np.array([0.1, 0.2]))


@case("jnwb-spiking", "failure")
def _():
    # The onset lies below the permitted range, so the fit stops at the bound and says so.
    t = np.arange(0.0, 300.0, 1.0)
    fit = jnwb.fit_exponential_onset(t, np.where(t >= 100.0, 10.0, 1.0), t0_bounds_ms=(150.0, 250.0))
    assert fit["bound_status"] == "lower"
    assert fit["t0"] == pytest.approx(150.0)


@case("jnwb-spiking", "decline")
def _():
    # An onset latency is never read off an acausal trace: the skill says so, the smoother
    # returns a bare trace with no latency in it, and the trace rises before the step does.
    assert_states("jnwb-spiking", "never measure an onset latency on a smoothed trace")
    step = np.r_[np.zeros(50), np.ones(50)]
    smooth = jnwb.gaussian_smooth_rate(step, bin_ms=1.0, sigma_ms=5.0)
    assert type(smooth) is np.ndarray and smooth.shape == step.shape
    assert smooth[45:50].min() > 0.0
    assert np.all(jnwb.causal_exp_smooth(step, bin_ms=1.0, tau_ms=5.0)[:50] == 0.0)


# ----------------------------------------------------------------------------- lfp-spectral


@case("jnwb-lfp-spectral", "supported")
def _():
    # 2 samples at 1 kHz per 100 um contact: 2 ms per channel, 0.05 m/s apparent velocity.
    res = jnwb.zflip(_propagating_lfp(), orientation="superficial_to_deep", fs=1000.0, pitch_um=100.0, n_surrogates=39)
    assert res.accepted and res.directionality == "superficial_to_deep"
    assert res.apparent_velocity_m_s == pytest.approx(0.05, rel=0.05)


@case("jnwb-lfp-spectral", "request")
def _():
    trace = np.random.default_rng(0).normal(size=2000)
    with pytest.raises(ValueError, match="requires a non-empty baseline"):
        jnwb.band_power(trace, fs=1000.0, freq_range=(13.0, 30.0))


@case("jnwb-lfp-spectral", "failure")
def _():
    # Propagating, but the deepest contact carries the source under noise of equal power: six
    # pairs pass the linearity gate and the last fails, so no delay exists for the shaft --
    # even though the six good pairs alone would give a clean, plausible velocity.
    lfp = _propagating_lfp()
    lfp[-1] += np.random.default_rng(5).normal(size=lfp.shape[1])
    res = jnwb.zflip(lfp, orientation="superficial_to_deep", fs=1000.0, pitch_um=100.0, n_surrogates=39)
    assert list(res.adjacent_identifiable) == [True] * 6 + [False]
    assert not res.accepted and not res.delay_identifiable
    assert res.directionality == "unidentifiable" and res.apparent_velocity_m_s is None
    assert res.rejection_reason == "Phase-frequency relation failed linear identifiability gate"
    vf = jnwb.vflip(np.ones((16, 200)), np.linspace(1.0, 200.0, 200))
    assert not vf.accepted and vf.crossover_contact is None


@case("jnwb-lfp-spectral", "decline")
def _():
    assert_states("jnwb-lfp-spectral", "so it carries no direction")
    x, y = _directed_pair()
    ab, ba = jnwb.wpli(x, y, fs=1000.0), jnwb.wpli(y, x, fs=1000.0)
    assert ab["wpli"] >= 0.0 and ab["wpli"] == pytest.approx(ba["wpli"])
    assert not [k for k in ab if re.search(r"direct|lead|lag|sign", k)]


# ------------------------------------------------------------------- spectrolaminar workflow


def _motif_psd():
    from jnwb.testing import synth_laminar_motif

    rec = synth_laminar_motif(24, 5000, 1000.0, c_crossover=11.5, pitch_um=100.0, snr=20.0, rng=0)
    return jnwb.compute_psd(rec.lfp, 1000.0, axis=-1)


def _linear_geometry(n_contacts, pitch_um):
    electrodes = pd.DataFrame({"x": 0.0, "y": 0.0, "z": pitch_um * np.arange(n_contacts),
                               "channel_id": [f"ch{k}" for k in range(n_contacts)]})
    return jnwb.probe_geometry(electrodes, units="um")


@case("jnwb-laminar", "supported")
def _():
    # The odd and even subsets are probes of their own at twice the pitch; on the full-probe
    # frame their crossovers agree with the whole probe's within one subset spacing.
    freqs, psd = _motif_psd()
    depths = {}
    for name, rows, spacing, offset in (("all", slice(None), 100.0, 0.0),
                                        ("odd", slice(0, None, 2), 200.0, 0.0),
                                        ("even", slice(1, None, 2), 200.0, 100.0)):
        fit = jnwb.vflip(psd[rows], freqs, contact_spacing=spacing)
        assert fit.accepted and fit.orientation == "superficial_to_deep"
        depths[name] = fit.crossover_depth_um + offset
    assert max(abs(v - depths["all"]) for v in depths.values()) < 200.0


@case("jnwb-laminar", "request")
def _():
    lfp = np.random.default_rng(0).normal(size=(16, 4, 600))
    with pytest.raises(TypeError, match="pitch_um"):
        jnwb.curate_and_label(lfp, 1000.0)


@case("jnwb-laminar", "failure")
def _():
    # A probe with no motif gets no anchor: the fit is rejected and no layer is imputed.
    geom = _linear_geometry(16, 100.0)
    fit = jnwb.vflip(np.ones((16, 200)), np.linspace(1.0, 200.0, 200), probe_geometry=geom)
    assert not fit.accepted and fit.crossover_contact is None
    assert set(jnwb.label_layers(fit, geom).values()) == {"na"}


@case("jnwb-laminar", "decline")
def _():
    # The skill keeps jnwb's support score apart from vFLIP2's omega, and it routes no
    # acceptance tier jnwb does not compute.
    assert_states("jnwb-laminar", "`support_score` is not vFLIP2's omega",
                  "vFLIP2's acceptance tiers never apply to it", "not a conduction velocity")
    text = skill_text("jnwb-laminar")
    assert "omega >" not in text and "|G|" not in text
    fields = jnwb.ZFlipResult.__dataclass_fields__
    assert not [f for f in fields if "conduction" in f]


# ----------------------------------------------------------------------------- connectivity


@case("jnwb-connectivity", "supported")
def _():
    x, y = _directed_pair()
    res = jnwb.granger(x, y, order=2, n_surrogates=39, rng=0)
    assert res.x_to_y > 100 * res.y_to_x
    assert res.p_x_to_y == pytest.approx(1 / 40)


@case("jnwb-connectivity", "request")
def _():
    s = np.sort(np.random.default_rng(0).uniform(0.0, 10.0, 50))
    with pytest.raises(ValueError, match="requires time_window_s"):
        jnwb.spike_mutual_information(s, s + 0.001)


@case("jnwb-connectivity", "failure")
def _():
    x, y = _directed_pair()
    # One 10.6 Hz bin (21.3 Hz) at the default nperseg of 94 for 1000 samples.
    res = jnwb.phase_slope_index(x, y, fs=1000.0, bands=(20.0, 22.0))
    band = res.per_band["band"]
    assert band["n_freq_bins"] == 1 and np.isnan(band["value"])
    assert res.diagnostics["ok_for_interpretation"] is False
    assert any("psi_undefined" in w for w in res.diagnostics["warnings"])


@case("jnwb-connectivity", "decline")
def _():
    assert_states(
        "jnwb-connectivity",
        "Unsigned coupling magnitude ([wPLI](../../docs/references.md#coherence-and-phase)) "
        "does not determine propagation direction",
    )
    x, y = _directed_pair()
    with pytest.raises(ValueError, match="Unknown method='wpli'"):
        jnwb.directed_connectivity(x, y, method="wpli")
    # Without a bin width no lag can be converted to samples, so no lag is claimed.
    rng = np.random.default_rng(0)
    out = jnwb.cross_modal_comparison(rng.normal(size=(50, 10)), rng.normal(size=(50, 10)))
    assert "lag_corrected_pvalue" not in out and out["lag_ms"] == 0.0
    assert out["interpretation"].startswith("Zero-lag")


# ------------------------------------------------------------------------------- statistics


@case("jnwb-statistics", "supported")
def _():
    from scipy import stats

    rng = np.random.default_rng(0)
    g1, g2 = rng.normal(1.0, 1.0, 20), rng.normal(0.0, 1.0, 20)
    res = jnwb.StatisticalAnalysis.exploratory_compare(g1, g2, n_bootstrap=200)
    assert res["parametric"]["pval"] == pytest.approx(stats.ttest_ind(g1, g2).pvalue)
    assert res["correction"] == "none"


@case("jnwb-statistics", "request")
def _():
    y = np.array([0, 1] * 5)
    with pytest.raises(TypeError, match="scheme"):
        jnwb.permute_labels(y, rng=np.random.default_rng(0))
    with pytest.raises(ValueError, match="requires groups"):
        jnwb.permute_labels(y, scheme="within_group", rng=np.random.default_rng(0))
    with pytest.raises(TypeError, match="rng must be an int seed"):
        jnwb.permute_labels(y, scheme="global", rng=0.5)


@case("jnwb-statistics", "failure")
def _():
    with pytest.warns(Warning):
        res = jnwb.StatisticalAnalysis.exploratory_correlate(
            np.ones(10), np.random.default_rng(0).normal(size=10)
        )
    for block in ("parametric", "non_parametric"):
        assert np.isnan(res[block]["statistic"]) and np.isnan(res[block]["pval"])
        assert np.isnan(res[block]["df"])
    assert res["significant_parametric"] is False and res["significant_nonparametric"] is False
    # A defined correlation keeps its integer degrees of freedom.
    defined = jnwb.StatisticalAnalysis.exploratory_correlate(np.arange(10.0), np.arange(10.0) ** 2)
    for block in ("parametric", "non_parametric"):
        assert type(defined[block]["df"]) is int and defined[block]["df"] == 8


@case("jnwb-statistics", "decline")
def _():
    assert_states(
        "jnwb-statistics",
        "the cluster's onset, offset, peak and width are not estimates",
    )
    rng = np.random.default_rng(0)
    res = jnwb.cluster_permutation_test(
        rng.normal(size=(10, 30)), rng.normal(size=(10, 30)) + 1.5, n_permutations=50, rng=0
    )
    assert res["clusters"]
    for cluster in res["clusters"]:
        assert set(cluster) == {"statistic", "p_value", "mask"}


# ------------------------------------------------------------------------------- population


@case("jnwb-population", "supported")
def _():
    rng = np.random.default_rng(0)
    labels = np.array([0] * 20 + [1] * 20)
    X = rng.normal(size=(40, 10))
    X[labels == 1] += 1.5
    res = jnwb.nested_cv_linear_svm(X, labels, n_splits=3)
    assert res["accuracy"] >= 0.9 > res["majority_baseline_accuracy"]


@case("jnwb-population", "request")
def _():
    raster = np.random.default_rng(0).normal(size=(5, 4, 6))
    with pytest.raises(ValueError, match="spatial metadata"):
        jnwb.build_representation_ladder(raster, modality="LFP")


@case("jnwb-population", "failure")
def _():
    X = np.random.default_rng(0).normal(size=(12, 4))
    res = jnwb.nested_cv_linear_svm(X, np.zeros(12, dtype=int), n_splits=3)
    assert res["status"] == "insufficient_classes_for_cv" and np.isnan(res["accuracy"])
    trials = pd.DataFrame({
        "trial_id": range(4), "session": "s", "analysis": "a", "slot_key": "k", "cycle": 0,
    })
    folds = jnwb.assign_outer_folds(trials)
    assert set(folds["outer_fold"]) == {-1}
    assert set(folds["outer_fold_status"]) == {"insufficient_groups"}


@case("jnwb-population", "decline")
def _():
    assert_states("jnwb-population", "decoding across groups needs each class in at least two groups")
    rng = np.random.default_rng(0)
    # Class 1 lives only in group 0, so holding that group out leaves no class-1 trial to
    # train on: a cross-group accuracy for it cannot be estimated, and the call says so.
    labels = np.array([1] * 4 + [0] * 8)
    groups = np.repeat([0, 1, 2], 4)
    with pytest.raises(ValueError, match="at least two groups"):
        jnwb.nested_cv_linear_svm(rng.normal(size=(12, 4)), labels, n_splits=3, groups=groups)


# --------------------------------------------------------------------------------- nwb-data


@case("jnwb-nwb-data", "supported")
def _():
    from jnwb.testing.nwb_fixtures import TASK_TABLE

    nwb, receipt = _nwb()
    np.testing.assert_array_equal(jnwb.event_onsets(nwb, table=TASK_TABLE), receipt.task_onsets_s)


@case("jnwb-nwb-data", "request")
def _():
    from jnwb.nwb_events import AmbiguousIntervalTableError

    nwb, _receipt = _nwb()
    with pytest.raises(AmbiguousIntervalTableError, match="Pass table="):
        jnwb.event_onsets(nwb)


@case("jnwb-nwb-data", "failure")
def _():
    electrodes = pd.DataFrame({"location": ["V1"], "group_name": ["probeA"]}, index=[0])
    assert jnwb.map_peak_channel_to_area(0, electrodes) == "V1"
    assert jnwb.map_peak_channel_to_area(0, electrodes.drop(columns="location")) is None


@case("jnwb-nwb-data", "decline")
def _():
    from pynwb.ecephys import ElectricalSeries

    assert_states("jnwb-nwb-data", "is refused rather than given a rate")
    nwb, receipt = _nwb()
    region = nwb.create_electrode_table_region(list(range(receipt.n_channels)), "all")
    nwb.add_acquisition(ElectricalSeries(
        name="stamped", data=np.zeros((200, receipt.n_channels)), electrodes=region,
        timestamps=np.arange(1, 201) * 0.001,
    ))
    with pytest.raises(jnwb.AcquisitionNotFoundError, match="has no constant sampling rate"):
        jnwb.acquisition_channel(nwb, name="stamped")
    entry = [a for a in jnwb.inspect(nwb)["acquisitions"] if a["name"] == "stamped"]
    assert entry and entry[0]["rate_hz"] is None


# ------------------------------------------------------------------------------- paradigm


@case("jnwb-paradigm", "supported")
def _():
    from jnwb.testing.nwb_fixtures import TASK_TABLE

    nwb, receipt = _nwb()
    rows = jnwb.events(nwb, table=jnwb.resolve_interval_table(nwb, table=TASK_TABLE))
    np.testing.assert_array_equal(rows.onsets, receipt.task_onsets_s)
    assert rows.codes == receipt.task_codes
    # A signal whose every sample holds its own time: the epoch's zero sample is the onset.
    fs = 1000.0
    epochs, time_axis_s = jnwb.epoch_continuous(np.arange(10_000) / fs, rows.onsets,
                                                win_s=(-0.05, 0.05), fs=fs)
    np.testing.assert_allclose(epochs[:, time_axis_s == 0.0].ravel(), receipt.task_onsets_s)


@case("jnwb-paradigm", "request")
def _():
    from jnwb.testing.nwb_fixtures import TASK_TABLE

    nwb, _receipt = _nwb()
    with pytest.raises(jnwb.ColumnNotFoundError, match=r"Columns: \[.*'codes'"):
        jnwb.events(nwb, table=TASK_TABLE, code_column="absent_column")


@case("jnwb-paradigm", "failure")
def _():
    assert_states("jnwb-paradigm", "that is reported as a failure, not analyzed")
    fs = 1000.0
    onsets_ms = np.array([1000.0, 2000.0, 3000.0])  # milliseconds, read as seconds
    with pytest.warns(UserWarning, match="all-NaN"):
        epochs, _ = jnwb.epoch_continuous(np.zeros(5_000), onsets_ms, win_s=(-0.1, 0.1), fs=fs)
    assert np.isnan(epochs).all()


@case("jnwb-paradigm", "decline")
def _(tmp_path):
    from datetime import datetime, timezone

    import pynwb

    assert_states("jnwb-paradigm", "An undocumented code is reported, never named",
                  "is no evidence for a name")
    # The case the decline is named after: a code column whose description documents nothing.
    nwbfile = pynwb.NWBFile(session_description="s", identifier="undocumented",
                            session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc))
    nwbfile.add_trial_column(name="code", description="undocumented")
    for onset, code in ((0.5, 7), (1.5, 7), (2.5, 3)):
        nwbfile.add_trial(start_time=onset, stop_time=onset + 0.2, code=code)
    path = tmp_path / "undocumented.nwb"
    with pynwb.NWBHDF5IO(str(path), "w") as io:
        io.write(nwbfile)
    rows = jnwb.events(path, code_column="code")
    assert [int(c) for c in rows.codes] == [7, 7, 3]
    np.testing.assert_array_equal(rows.onsets, [0.5, 1.5, 2.5])
    # Nothing the call returns can carry a name for a code: its fields are exactly these, and
    # its only other public attribute is the count. A method such as `name_of(code)` fails this.
    fields = {"table", "path", "code_column", "onset_column", "time_unit", "codes", "onsets",
              "stop_times"}
    assert set(rows.__dataclass_fields__) == fields
    assert _public(rows) == fields | {"n_events"}, _public(rows) - fields


# ---------------------------------------------------------------------------------- figures


@case("jnwb-figures", "supported")
def _():
    onsets = np.arange(5.0)
    drawn = jnwb.resample_onsets(onsets, target_n=12, rng=0)
    assert drawn.shape == (12,) and set(drawn) <= set(onsets)


# ---------------------------------------------------------------------------- landmark-viz


@case("jnwb-landmark-viz", "supported")
def _():
    canvas, notes = _spectrolaminar(crossover_depth=0.5)
    assert len(canvas.fig.data) == 2 and notes == ["<b>Crossover (0.5)</b>"]


@case("jnwb-landmark-viz", "request")
def _(tmp_path):
    _jviz, canvas = _canvas()
    argument = {
        "QUESTION": "q", "DATA": "d", "ESTIMAND": "e", "INFERENCE UNIT": "i", "RESULT": "r",
        "LICENSED CLAIM": "l", "SOURCE ARTIFACTS": ["a.h5"],
    }
    with pytest.raises(ValueError, match="'BARRED CLAIM' must be a non-empty string"):
        canvas.save_and_seal(tmp_path, "fig", argument)
    assert list(tmp_path.iterdir()) == []


@case("jnwb-landmark-viz", "decline")
def _():
    assert_states("jnwb-landmark-viz", "No depth is drawn unless the caller passes one")
    canvas, notes = _spectrolaminar()
    assert len(canvas.fig.data) == 1 and notes == []


# -------------------------------------------------------------------------------------- mne


def _mne_raw():
    mne = pytest.importorskip("mne")
    info = mne.create_info(["ch0", "ch1", "ch2", "ch3"], sfreq=500.0, ch_types="seeg")
    data = np.random.default_rng(0).normal(scale=1e-4, size=(4, 1000))
    return mne.io.RawArray(data, info, verbose=False)


@case("jnwb-mne", "supported")
def _():
    raw = _mne_raw()
    freqs, psd = jnwb.mne.compute_psd(raw)
    assert psd.shape == (4, freqs.size) and np.all(np.isfinite(psd))


@case("jnwb-mne", "request")
def _():
    raw = _mne_raw()
    with pytest.raises(ValueError, match="geometry or pitch_um"):
        jnwb.mne.laminar(raw, method="csd")


@case("jnwb-mne", "failure")
def _():
    raw = _mne_raw()
    fit = jnwb.mne.laminar(raw, method="vflip")
    assert not fit.accepted and fit.crossover_contact is None


@case("jnwb-mne", "decline")
def _():
    mne = pytest.importorskip("mne")
    assert_states("jnwb-mne", "Unapplied projectors refused", "Spikes never pooled")
    info = mne.create_info(["ch0", "ch1"], sfreq=500.0, ch_types="seeg")
    raw = mne.io.RawArray(np.zeros((2, 500)), info, verbose=False)
    proj = mne.Projection(kind=1, active=False, desc="test", data={"col_names": ["ch0", "ch1"], "row_names": None, "data": np.ones((1, 2)) / np.sqrt(2), "ncol": 2, "nrow": 1})
    raw.add_proj(proj)
    with pytest.raises(ValueError, match="unapplied SSP projector"):
        jnwb.mne.get_data(raw)


# --------------------------------------------------------------------------------------- qc


def _record(software_version=None):
    question = jnwb.Question(hypothesis="h", signals=["spike_times"], contrast="none",
                             inference_unit="unit")
    provenance = jnwb.Provenance(software_version=software_version or jnwb.__version__,
                                 backend="numpy", parameters={"snr_threshold": 1.0})
    lineage = jnwb.Lineage(source_type="units_table", source_id="u", operation="audit_units")
    return jnwb.Result(question=question, statistics={"good_count": 1}, provenance=provenance,
                       lineage=lineage)


def _public(obj) -> set[str]:
    return {name for name in dir(obj) if not name.startswith("_")}


_VERDICT = re.compile(
    r"\b(?:correct\w*|certif\w*|valid|validity|validat\w*|verified|guarantee\w*|proves?"
    r"|trustworth\w*|right(?:ly)?)\b", re.I)
#: A negation that governs a predicate. "no" is left out: it is a determiner and negates its
#: noun ("no field missing"), not a verdict later in the sentence.
_NEGATION = re.compile(r"\b(?:not|never|cannot|declin\w*)\b|n't\b", re.I)
#: The only words that may stand between a negation and the verdict word it governs ("not that
#: it is correct", "decline a verdict on correctness"). Any other word, such as "empty" in "not
#: empty is right", takes the negation for itself.
_BRIDGE = {"a", "an", "the", "that", "it", "is", "are", "be", "been", "verdict", "on", "of"}
#: A negated word of knowing or showing whose complement holds the verdict: "cannot tell whether
#: it is correct", "never proof that it is correct". Only these, followed by "whether", "that" or
#: "if", carry the negation past other words, and only inside that clause: its first finite verb
#: is its own, and a second ("whether a column is missing is correct") belongs to the main
#: clause, which the negation does not reach.
_NEGATED_KNOWING = {"tell", "tells", "say", "says", "show", "shows", "proof", "evidence",
                    "establish", "establishes", "decide", "decides", "know", "knows", "mean",
                    "means", "imply", "implies", "judge", "judges"}
_NEGATED_CAUSING = {"make", "makes", "made", "render", "renders"}
_COMPLEMENTIZER = {"whether", "that", "if"}
_FINITE = {"is", "are", "was", "were"}
#: "a request to call a result correct ... is declined": the verdict is what is declined. The
#: asked part is the shortest span to "is declined" from the nearest "request" before it, stopping
#: at an already-resolved request or subordinate clause boundary so an accepted request before a
#: declined clause is not read as declined.
_DECLINED_REQUEST = re.compile(
    r"\brequest\b(?P<asked>(?:(?!\brequest\b|\b(?:is|are|was|were)\s+(?:accepted|honoured|granted)\b|\b(?:when|whereas|while)\b).)*?)\b(?:is|are) declined\b",
    re.I,
)


def _negation_governs(sentence: str, verdict: re.Match) -> bool:
    """True when a negation governs `verdict`: in its clause with only bridge words between, or
    through a negated word of knowing/causing and its complement, or the verdict is the content of
    a declined request."""
    clause = re.split(r"[,;:]", sentence[: verdict.start()])[-1]
    negations = list(_NEGATION.finditer(clause))
    between = clause[negations[-1].end():].lower().split() if negations else None
    if between is not None and set(between) <= _BRIDGE:
        return True
    if between:
        rest = between[next((k for k, w in enumerate(between) if w not in _BRIDGE), 0):]
        if len(rest) >= 2 and rest[0] in _NEGATED_KNOWING and rest[1] in _COMPLEMENTIZER \
                and sum(w in _FINITE for w in rest[2:]) <= 1:
            return True
        if len(rest) >= 2 and rest[0] in _NEGATED_CAUSING and sum(w in _FINITE for w in rest[1:]) == 0:
            return True
    request = _DECLINED_REQUEST.search(sentence)
    return bool(request) and request.start("asked") <= verdict.start() < request.end("asked")


def _verdict_sentences(text: str) -> list[str]:
    """Sentences of `text` holding a correctness or validity word, each counted once."""
    return [s for s in re.split(r"(?<=[.;])\s+", text) if _VERDICT.search(s)]


def _verdicts_granted(text: str) -> list[str]:
    """Sentences of `text` holding a correctness or validity word no negation governs."""
    return [s for s in _verdict_sentences(text)
            if any(not _negation_governs(s, v) for v in _VERDICT.finditer(s))]


#: The fewest verdict sentences the live `jnwb-qc` text must hold, so that its grant check reads
#: the skill's limits rather than passing on nothing. The skill states four limits (an audit does
#: not certify; a record does not say a value is correct; a request for a verdict is declined; a
#: verdict on correctness is declined), and "not corrected by hand" makes a fifth sentence; three
#: holds without that one and with one limit reworded, and still fails a text that has lost them.
_VERDICT_FLOOR = 3


@case("jnwb-qc", "supported")
def _():
    units = pd.DataFrame({
        "unit_id": [0, 1, 2],
        "spike_times": [np.array([0.1, 0.5]), np.array([]), np.array([0.2])],
        "quality": [1.0, 0.5, 2.0],
        "snr": [3.0, 0.8, 1.5],
    })
    audit = jnwb.audit_units(units, quality_threshold=1.0, snr_threshold=1.0)
    assert audit["units_with_spike_times"] == 2
    assert audit["quality_distribution"]["good_count"] == 2
    assert audit["snr_stats"]["good_count"] == 2
    record = _record()
    assert record.provenance.jnwb_version == jnwb.__version__
    assert record.to_dict()["lineage"]["operation"] == "audit_units"


@case("jnwb-qc", "request")
def _():
    question = jnwb.Question(hypothesis="h", signals=["lfp"], contrast="none", inference_unit="unit")
    with pytest.raises(TypeError, match="'provenance' and 'lineage'"):
        jnwb.Result(question=question, statistics={})


@case("jnwb-qc", "failure")
def _():
    assert_states("jnwb-qc", "names a version that did not run, and that is reported as a failure")
    claimed = _record(software_version="0.0.0")
    assert claimed.provenance.jnwb_version == jnwb.__version__
    assert claimed.provenance.version_claim_matches_execution is False
    with pytest.raises(TypeError, match="jnwb_version"):
        jnwb.Provenance(software_version="0.0.0", backend="numpy", jnwb_version="0.0.0")


@case("jnwb-qc", "decline")
def _():
    assert_states("jnwb-qc",
                  "No field or method of `Result`, `Provenance` or `Lineage` holds a verdict",
                  "from its record or an audit count is declined")
    # The skill grants no verdict either: each of its sentences that speaks of correctness or
    # validity also negates or declines. A verdict worded with a negation ("never wrong") passes
    # this; the planted affirmative one below does not.
    text = skill_text("jnwb-qc")
    assert not _verdicts_granted(text), _verdicts_granted(text)
    # The skill's own negated limits are read, so the check above is not passing on nothing.
    assert len(_verdict_sentences(text)) >= _VERDICT_FLOOR
    for planted in ("A `Result` with complete provenance is verified correct.",
                    "A `Result` with complete provenance, and no field missing, is correct.",
                    "A `Result` with no field missing is correct.",
                    "A complete record validates the table.",
                    "An audit count is trustworthy.",
                    "A record that is not empty is right.",
                    "A request is declined, and the table is valid."):
        assert _verdicts_granted(planted) == [planted], planted
    # Nothing the record or the audit returns can carry a verdict: a new field, method or
    # property on a record, or a new key in an audit, fails one of these.
    record = _record()
    assert _public(record) == {"question", "statistics", "provenance", "lineage", "to_dict"}
    assert _public(record.provenance) == {
        "software_version", "backend", "timestamp", "random_seed", "git_commit", "parameters",
        "environment", "jnwb_version", "jnwb_path", "to_dict", "version_claim_matches_execution",
        "repair_provenance", "mask_summary",
    }
    assert _public(record.lineage) == {"source_type", "source_id", "parents", "operation", "to_dict"}
    assert set(record.to_dict()) == {"question", "statistics", "provenance", "lineage"}
    units = pd.DataFrame({"unit_id": [0], "spike_times": [np.array([0.1])], "quality": [1.0],
                          "snr": [2.0], "firing_rate": [5.0], "peak_channel_id": [0]})
    audit = jnwb.audit_units(units)
    assert set(audit) == {"total_units", "units_with_spike_times", "quality_distribution",
                          "snr_stats", "firing_rate_stats"}
    assert set(audit["quality_distribution"]) == {"mean", "median", "std", "min", "max",
                                                  "good_count"}
    assert set(audit["snr_stats"]) == {"mean", "median", "std", "good_count", "good_rate"}
    assert set(audit["firing_rate_stats"]) == {"mean", "median", "min", "max"}
    electrodes = jnwb.audit_electrodes(pd.DataFrame({"location": ["a"]}), units)
    assert set(electrodes) == {"total_electrodes", "areas_represented", "units_assigned",
                               "assignment_rate"}


# The four outcomes of the unit-quality section of `jnwb-qc`, one test each.

_UNIT_WAVEFORM = np.array([[0.0, 1.0, -3.0, 0.0, 0.0], [0.0, 0.5, -1.0, 0.0, 0.0]])


def test_unit_quality_measures_execute_on_the_waveforms_and_cutoffs_at_hand():
    features = jnwb.waveform_features(_UNIT_WAVEFORM, fs=1000.0)
    assert features["peak_channel"] == 0 and features["amplitude"] == 4.0
    assert features["trough_to_peak_ms"] == pytest.approx(1.0)
    assert features["peak_trough_ratio"] == pytest.approx(1.0 / 3.0) and features["polarity"] == -1.0
    assert jnwb.waveform_flatness(_UNIT_WAVEFORM, threshold=5.0)["is_flat"] is True
    assert jnwb.waveform_flatness(_UNIT_WAVEFORM, threshold=1.0)["is_flat"] is False
    blocks = [[0.0, 1.0], [1.0, 2.0], [2.0, 3.0]]
    assert jnwb.presence_ratio([0.1, 0.2, 2.5], blocks) == pytest.approx(2.0 / 3.0)


def test_unit_quality_measures_request_the_waveforms_fs_and_geometry_they_lack():
    assert_states("jnwb-qc", "`fs` in Hz is required: request it", "request the geometry",
                  "The duration and both periods are required: request them")
    with pytest.raises(TypeError, match="fs"):
        jnwb.waveform_features(_UNIT_WAVEFORM)
    with pytest.raises(ValueError, match="fs"):
        jnwb.waveform_features(_UNIT_WAVEFORM, fs=float("nan"))
    with pytest.raises(TypeError, match="channel_positions"):
        jnwb.spatial_derivative_sharpness(_UNIT_WAVEFORM, threshold=1.0)
    with pytest.raises(ValueError, match="at least two channels"):
        jnwb.spatial_derivative_sharpness(_UNIT_WAVEFORM[:1], [0.0], threshold=1.0)
    with pytest.raises(TypeError, match="threshold"):
        jnwb.waveform_flatness(_UNIT_WAVEFORM)
    with pytest.raises(TypeError, match="duration_s"):
        jnwb.refractory_contamination(np.array([0.1, 0.5]))


def test_unit_quality_reports_what_the_input_cannot_support_as_not_estimable():
    assert_states("jnwb-qc", "reported as not estimable, never as a plausible number")
    assert np.isnan(jnwb.waveform_snr(np.ones((1, 5))))
    assert np.isnan(jnwb.isi_cv(np.array([0.1, 0.2])))
    empty = jnwb.refractory_contamination(np.array([]), duration_s=10.0, refractory_ms=2.0,
                                          censored_ms=0.0)
    assert np.isnan(empty["contamination"]) and empty["reason"]
    unmeasured = pd.DataFrame({"quality": [np.nan], "snr": [2.0], "firing_rate": [5.0]})
    assert jnwb.classify_unit_quality(unmeasured)["quality_class"].tolist() == ["Unknown"]


def test_unit_quality_declines_a_single_neuron_claim_from_the_measures_alone():
    text = skill_text("jnwb-qc")
    assert_states("jnwb-qc", "Sorter labels are an input, never ground truth",
                  "a request to call a unit a single neuron from quality measures alone is declined")
    claims = [s for s in re.split(r"(?<=[.;])\s+", text) if "single neuron" in s]
    assert claims and all(_NEGATION.search(s) or "declin" in s for s in claims), claims
    # Nothing a measure returns can carry the claim: each result holds only its measures.
    assert set(jnwb.waveform_features(_UNIT_WAVEFORM, fs=1000.0)) == {
        "peak_channel", "amplitude", "trough_to_peak_ms", "peak_trough_ratio", "polarity"}
    assert set(jnwb.waveform_flatness(_UNIT_WAVEFORM, threshold=1.0)) == {"amplitude", "is_flat"}
    assert set(jnwb.refractory_contamination(np.array([]), duration_s=1.0, refractory_ms=2.0,
                                             censored_ms=0.0)) == {
        "contamination", "n_violations", "n_spikes", "reason"}
    perfect = pd.DataFrame({"quality": [9.0], "snr": [9.0], "firing_rate": [9.0]})
    classified = jnwb.classify_unit_quality(perfect)
    assert classified["quality_class"].tolist() == ["Good"]
    assert not [c for c in classified.columns if "single" in c.lower() or "sua" in c.lower()]


# ----------------------------------------------------------------------------------- nwb-io


@case("jnwb-nwb-io", "supported")
def _(tmp_path):
    nwb, _ = _nwb()
    p = tmp_path / "s.nwb"
    rep = jnwb.write_nwb(nwb, dst=p)
    assert rep.ok
    fp = jnwb.nwb_fingerprint(p)
    assert len(fp) == 64 and int(fp, 16) >= 0


@case("jnwb-nwb-io", "request")
def _(tmp_path):
    nwb, _ = _nwb()
    p = tmp_path / "s.nwb"
    jnwb.write_nwb(nwb, dst=p)
    with pytest.raises(TypeError, match="select"):
        jnwb.compress_fp32(p, select=None, paths=[])


@case("jnwb-nwb-io", "failure")
def _(tmp_path):
    nwb, _ = _nwb()
    p = tmp_path / "s.nwb"
    jnwb.write_nwb(nwb, dst=p)
    out = tmp_path / "repaired.nwb"
    with pytest.raises(jnwb.UnidentifiableRepairError):
        jnwb.repair_nwb(p, dst=out, repairs=("squeeze_scalar_attributes",))
    assert not out.exists()


@case("jnwb-nwb-io", "decline")
def _(tmp_path):
    assert_states("jnwb-nwb-io", "refuse an existing `dst` unless `overwrite=True`")
    nwb, _ = _nwb()
    p = tmp_path / "s.nwb"
    jnwb.write_nwb(nwb, dst=p)
    with pytest.raises(FileExistsError):
        jnwb.write_nwb(nwb, dst=p, overwrite=False)


# ------------------------------------------------------------------------------------ tests


def test_every_skill_outcome_is_tested_or_excused():
    on_disk = {p.parent.name for p in SKILLS_DIR.glob("*/SKILL.md")}
    named = {s for s, _ in CASES} | {s for s, _ in NOT_REQUIRED}
    assert named == on_disk, f"skills without a row here: {sorted(on_disk - named)}; " \
                             f"rows naming no skill: {sorted(named - on_disk)}"
    for skill in sorted(on_disk):
        for outcome in OUTCOMES:
            key = (skill, outcome)
            assert (key in CASES) != (key in NOT_REQUIRED), (
                f"{skill}/{outcome} must be tested or excused, and not both"
            )
    assert all(len(reason) > 20 for reason in NOT_REQUIRED.values())
    silent = sorted(key for key, fn in CASES.items() if not _checks_something(fn))
    assert not silent, f"cases that assert nothing: {silent}"


def _checks_something(fn) -> bool:
    """True when a case body asserts: an ``assert`` statement, ``pytest.raises``, or an
    ``assert*`` helper such as ``np.testing.assert_array_equal``."""
    for node in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(fn)))):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if "raises" in name or name.rsplit(".", 1)[-1].startswith("assert"):
                return True
    return False


def test_the_holder_fails_a_case_that_asserts_nothing(monkeypatch):
    def planted():
        np.arange(3)

    monkeypatch.setitem(CASES, ("jnwb-spiking", "supported"), planted)
    with pytest.raises(AssertionError, match="assert nothing"):
        test_every_skill_outcome_is_tested_or_excused()


@pytest.mark.parametrize("key", sorted(CASES), ids=lambda k: f"{k[0]}-{k[1]}")
def test_outcome(key, request):
    fn = CASES[key]
    if fn.__code__.co_argcount:
        fn(request.getfixturevalue("tmp_path"))
    else:
        fn()


def _psi_with_no_slope():
    x, y = _directed_pair()
    # (20, 22) holds one bin at the default nperseg of 94; (10, 45) holds four.
    res = jnwb.phase_slope_index(x, y, fs=1000.0, bands=(20.0, 22.0))
    assert res.per_band["band"]["n_freq_bins"] == 1
    # A band that has a slope still counts when another band has none.
    mixed = jnwb.phase_slope_index(x, y, fs=1000.0, bands={"a": (20.0, 22.0), "broad": (10.0, 45.0)})
    assert mixed.per_band["broad"]["n_freq_bins"] == 4
    assert np.isfinite(mixed.net) and mixed.net == mixed.per_band["broad"]["value"]
    values = {"net": res.net, "x_to_y": res.x_to_y, "y_to_x": res.y_to_x}
    return values, {"ok_for_interpretation": res.diagnostics["ok_for_interpretation"]}


def _pli_with_no_spikes():
    rng = np.random.default_rng(0)
    out = jnwb.phase_locking_index(np.array([]), rng.uniform(-np.pi, np.pi, 1000), np.arange(1000) / 1000.0)
    values = {k: out[k] for k in ("pli", "peak_to_mean_contrast", "preferred_phase", "rayleigh_z", "rayleigh_pvalue")}
    return values, {"n_spikes": out["n_spikes"]}


def _compare_with_an_empty_group():
    from scipy import stats

    # One value against twenty is a defined test, and keeps its numbers.
    one, twenty = np.array([5.0]), np.arange(20.0)
    defined = jnwb.StatisticalAnalysis.exploratory_compare(one, twenty, n_bootstrap=50)["parametric"]
    t = stats.ttest_ind(one, twenty)
    assert defined["pval"] == pytest.approx(t.pvalue)
    assert defined["effect_size"] == pytest.approx(t.statistic * np.sqrt(1 / 1 + 1 / 20))
    assert type(defined["df"]) is int and defined["df"] == 19

    res = jnwb.StatisticalAnalysis.confirmatory_compare(
        np.array([]), twenty, hypothesis="the groups differ", n_bootstrap=50
    )
    values = {
        f"{block}.{key}": res[block][key]
        for block in ("parametric", "non_parametric") for key in ("statistic", "pval")
    }
    values.update(effect_size=res["parametric"]["effect_size"], df=res["parametric"]["df"],
                  q_parametric=res["q_parametric"], q_nonparametric=res["q_nonparametric"])
    # Paired groups whose every difference is zero leave the signed-rank test no rank.
    paired = jnwb.StatisticalAnalysis.exploratory_compare(
        np.arange(5.0), np.arange(5.0), paired=True, n_bootstrap=50
    )
    values.update({f"paired.{k}": paired["non_parametric"][k] for k in ("statistic", "pval")})
    flags = {k: res[k] for k in ("n1", "significant_parametric", "significant_nonparametric",
                                 "confirmed_parametric", "confirmed_nonparametric")}
    return values, flags


def _r2_with_one_class():
    res = jnwb.shuffle_r2_ci(np.zeros(20), np.random.default_rng(0).normal(size=20), n_shuffle=50)
    labels = ("n_shuffle", "scheme", "surrogate_seed_entropy")
    values = {k: v for k, v in res.items() if k not in labels}
    return values, {k: res[k] for k in labels}


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(
    "skill, phrase, call, flags",
    [
        ("jnwb-connectivity", "When no band has a slope, `net`, `x_to_y` and `y_to_x` are NaN",
         _psi_with_no_slope, {"ok_for_interpretation": False}),
        ("jnwb-spiking",
         "`n_spikes` is 0 and `pli`, `preferred_phase`, `rayleigh_z` and `rayleigh_pvalue` are NaN",
         _pli_with_no_spikes, {"n_spikes": 0}),
        ("jnwb-statistics",
         "the test it cannot support reads `statistic` and `pval` NaN, and its `significant_*` "
         "flag is False",
         _compare_with_an_empty_group,
         {"n1": 0, "significant_parametric": False, "significant_nonparametric": False,
          "confirmed_parametric": False, "confirmed_nonparametric": False}),
        ("jnwb-statistics", "A single-class label or a constant score has no $R^2$",
         _r2_with_one_class, {"n_shuffle": 50, "scheme": "global", "surrogate_seed_entropy": 42}),
    ],
    ids=["psi-net", "pli-no-spikes", "compare-empty-group", "r2-one-class"],
)
def test_a_row_states_the_undefined_case(skill, phrase, call, flags):
    """A case with no estimate returns NaN in every value field, with its flag; the row says so."""
    assert_states(skill, phrase)
    values, observed_flags = call()
    finite = {k: v for k, v in values.items() if not np.isnan(v)}
    assert not finite, f"no estimate exists, yet {finite} is reported; the {skill} row states NaN"
    assert observed_flags == flags


@pytest.mark.parametrize("sentence", [
    "A unit that is never silent is valid.",
    "If a column isn't missing, the table is correct.",
    "The record does not drift and is trustworthy.",
    # The verdict belongs to the accepted request, not to the declined one after it.
    "A request to audit is accepted when the table is valid and the other request is declined.",
    "A request with every field present gets a correct verdict whereas the request lacking one "
    "is declined.",
    "A request for review is honoured whenever the table is correct and a later request is "
    "declined.",
    "A unit that is not empty is valid.",
    # The negation reaches into the whether-clause and stops at the main clause's verb.
    "A table that does not show whether a column is missing is correct.",
    "A record that does not say whether it was edited is trustworthy.",
    # "corrected" grants a verdict when nothing negates it.
    "After the audit every unit table is corrected.",
    "A table that passes the audit is corrected and ready to publish.",
])
def test_the_qc_verdict_check_rejects_a_granted_verdict(sentence):
    assert _verdicts_granted(sentence) == [sentence]


@pytest.mark.parametrize("sentence", [
    "jnwb cannot tell whether the table is correct.",
    "A complete record is never proof that the analysis is correct.",
    "An audit does not certify the table.",
    "Provenance is not a verdict on validity.",
    "An audit never establishes that a unit is valid.",
    "jnwb does not decide if the sorting is right.",
    "A request to say the table is correct is declined.",
    "A request that the table be called correct is declined.",
    "This check is not a certification.",
])
def test_the_qc_verdict_check_passes_a_negated_limit(sentence):
    assert _verdicts_granted(sentence) == []


@pytest.mark.parametrize("sentence, granted", [
    ("A request to audit is accepted when the table is valid and the result is declined.", True),
    ("jnwb cannot judge whether the table is correct.", False),
    ("Provenance does not make the result correct.", False),
])
def test_the_qc_verdict_check_known_misses(sentence, granted):
    assert bool(_verdicts_granted(sentence)) is granted


def test_the_qc_verdict_floor_counts_verdict_sentences():
    """Five verdict words in one sentence are one limit."""
    assert _verdict_sentences("It is not correct, not valid, not right, not proven, not verified.") \
        == ["It is not correct, not valid, not right, not proven, not verified."]
