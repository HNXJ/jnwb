"""
tests/test_vis.py -- Unit and integration tests for jnwb.vis.

Tests:
1. PlotlyPublicationCanvas layout, domain geometry, and collision-free math.
2. Triple-format export (.svg, .png, .html) and epistemic sidecar serialization.
3. Vector SVG text integrity (<text> tag preservation).
4. Primitives across all 6 motifs:
   - Spectrolaminar maps (Mendoza-Halliday 2024 motif)
   - Opposing laminar gradients with bootstrap CI ribbons
   - CSD depth x time profiles
   - Multi-condition raster + PSTH with bootstrap ribbons
   - Sorted population heatmaps
   - Hierarchy regressions with error_y and permutation null ribbons
   - Spectral modulation matrices with FDR indicators
   - Granger causality spectra
   - Decoding time courses with cluster permutation bars
   - RSM heatmaps
"""

from __future__ import annotations

import asyncio
import threading
import warnings
import xml.etree.ElementTree as ET
import numpy as np
import pytest

# jnwb.vis needs the optional `vis` extra; test_optional_vis_extra.py covers its absence.
pytest.importorskip("plotly")
import plotly.graph_objects as go  # noqa: E402

from jnwb.vis.canvas import PlotlyPublicationCanvas, STANDARD_LAYOUT_WIDTHS_MM, MM_TO_PX
from jnwb.vis.sidecar import EpistemicArgumentObject, serialize_argument_sidecar
from jnwb.vis.laminar import (
    plot_spectrolaminar_map,
    plot_opposing_gradients,
    plot_csd,
)
from jnwb.vis.spiking import (
    plot_multi_condition_raster_psth,
    plot_sorted_heatmap,
)
from jnwb.vis.hierarchy import plot_hierarchy_regression
from jnwb.vis.spectral import (
    plot_spectral_modulation_matrix,
    plot_granger_spectra,
)
from jnwb.vis.state_space import (
    plot_decoding_timecourse,
    plot_rsm_heatmap,
)


@pytest.fixture
def sample_argument_data():
    return {
        "QUESTION": "Does condition B change the firing rate relative to condition A?",
        "DATA": "Synthetic test corpus (12 units across 3 areas)",
        "ESTIMAND": "Fraction of units whose rate differs between conditions",
        "INFERENCE UNIT": "Sessions (n=4)",
        "RESULT": "Placeholder result for a rendering test",
        "LICENSED CLAIM": "Placeholder licensed claim",
        "BARRED CLAIM": "Placeholder barred claim",
        "SOURCE ARTIFACTS": ["test_source_receipt.json"],
    }


# ==============================================================================
# 1. Epistemic Sidecar Tests
# ==============================================================================

def test_sidecar_validation_success(sample_argument_data):
    obj = EpistemicArgumentObject.from_dict(sample_argument_data)
    d = obj.to_dict()
    assert d["QUESTION"] == sample_argument_data["QUESTION"]
    assert len(d["SOURCE ARTIFACTS"]) == 1


def test_sidecar_missing_field_raises():
    bad_data = {
        "QUESTION": "Incomplete question",
        # Missing other 7 fields
    }
    with pytest.raises(ValueError):
        EpistemicArgumentObject.from_dict(bad_data)


def test_sidecar_serialization(tmp_path, sample_argument_data):
    out_file = tmp_path / "test_argument.json"
    p = serialize_argument_sidecar(out_file, sample_argument_data)
    assert p.exists()
    loaded = EpistemicArgumentObject.load(p)
    assert loaded.RESULT == sample_argument_data["RESULT"]


def test_sidecar_source_artifacts_string_is_one_path(sample_argument_data):
    """A bare string SOURCE ARTIFACTS value was split into one list entry per character."""
    sample_argument_data["SOURCE ARTIFACTS"] = "receipt.json"  # precondition: a bare string
    obj = EpistemicArgumentObject.from_dict(sample_argument_data)
    assert obj.SOURCE_ARTIFACTS == ["receipt.json"]


def test_sidecar_source_artifacts_accepts_a_tuple_and_refuses_other_types(sample_argument_data):
    sample_argument_data["SOURCE ARTIFACTS"] = ("a.json", "b.json")
    assert EpistemicArgumentObject.from_dict(sample_argument_data).SOURCE_ARTIFACTS == ["a.json", "b.json"]
    sample_argument_data["SOURCE ARTIFACTS"] = 5
    with pytest.raises(TypeError, match="SOURCE ARTIFACTS"):
        EpistemicArgumentObject.from_dict(sample_argument_data)


# ==============================================================================
# 2. Canvas & Relative Domain Mathematics Tests
# ==============================================================================

def test_canvas_dimensions():
    for preset, width_mm in STANDARD_LAYOUT_WIDTHS_MM.items():
        canvas = PlotlyPublicationCanvas(layout=preset, height_mm=120.0)
        expected_w = int(round(width_mm * MM_TO_PX))
        expected_h = int(round(120.0 * MM_TO_PX))
        assert canvas.width_px == expected_w
        assert canvas.height_px == expected_h
        assert canvas.fig.layout.width == expected_w
        assert canvas.fig.layout.height == expected_h


def test_canvas_disjoint_domains():
    canvas = PlotlyPublicationCanvas(
        layout="2col",
        rows=2,
        cols=3,
        row_height_ratios=[1.0, 1.2],
        col_width_ratios=[1.0, 1.0, 1.5],
        tags=[["A", "B", "C"], ["D", "E", "F"]],
    )

    domains = canvas.domains
    assert len(domains) == 6

    # Verify every panel has valid non-empty domain
    for (r, c), ((x0, x1), (y0, y1)) in domains.items():
        assert 0.0 <= x0 < x1 <= 1.0
        assert 0.0 <= y0 < y1 <= 1.0

    # Verify no overlapping domains between distinct panels
    items = list(domains.items())
    for i in range(len(items)):
        (r1, c1), ((ax0, ax1), (ay0, ay1)) = items[i]
        for j in range(i + 1, len(items)):
            (r2, c2), ((bx0, bx1), (by0, by1)) = items[j]
            x_overlap = not (ax1 <= bx0 or bx1 <= ax0)
            y_overlap = not (ay1 <= by0 or by1 <= ay0)
            assert not (x_overlap and y_overlap), f"Panels ({r1},{c1}) and ({r2},{c2}) overlap!"


def test_canvas_panel_tags_anchoring():
    canvas = PlotlyPublicationCanvas(
        layout="2col",
        rows=1,
        cols=2,
        tags=[["A", "B"]],
    )
    annotations = canvas.fig.layout.annotations
    tag_texts = [a.text for a in annotations if "<b>" in a.text]
    assert "<b>A</b>" in tag_texts
    assert "<b>B</b>" in tag_texts


def test_canvas_colorbar_placement():
    canvas = PlotlyPublicationCanvas(layout="2col", rows=1, cols=2)
    cb_cfg = canvas.get_colorbar_config(row=0, col=0, title="Power")
    assert cb_cfg["xanchor"] == "left"
    assert cb_cfg["thickness"] == 12.0
    assert cb_cfg["yanchor"] == "middle"
    assert cb_cfg["title"]["text"] == "Power"


# ==============================================================================
# 3. Triple Export & Vector Text Verification Tests
# ==============================================================================

# kaleido drives a headless browser. Two at once under `pytest -n` failed to shut down
# intermittently, so every test that exports through it shares one xdist group, which
# `--dist loadgroup` in pyproject.toml runs on a single worker. The group also renders in one
# browser for the whole session (`session_browser` in conftest.py), so no export waits on a
# shutdown. A shutdown that times out after the files are written only warns, so the export
# test does not retry: a retry would re-run an export that lost a file and hide it.
BROWSER_SHUTDOWN_TIMEOUT = "Couldn't close or kill browser subprocess"


def retry_browser_shutdown(call, attempts=3):
    """Runs `call`, again when only the browser's shutdown timed out, as it can on a loaded
    machine even alone on its worker. Any other error is raised at once; each retry warns, so
    the log shows it fired. `tests/test_docs_call_shapes.py` keeps the same helper."""
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except RuntimeError as err:
            if BROWSER_SHUTDOWN_TIMEOUT not in str(err) or attempt == attempts:
                raise
            warnings.warn(f"browser shutdown timed out; attempt {attempt + 1} of {attempts}",
                          RuntimeWarning, stacklevel=2)


def test_only_a_browser_shutdown_timeout_is_retried():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError(BROWSER_SHUTDOWN_TIMEOUT)
        return "exported"

    with pytest.warns(RuntimeWarning, match="shutdown timed out"):
        assert retry_browser_shutdown(flaky) == "exported"
    assert len(calls) == 3

    def always():
        raise RuntimeError(BROWSER_SHUTDOWN_TIMEOUT)

    with pytest.warns(RuntimeWarning), pytest.raises(RuntimeError):
        retry_browser_shutdown(always)

    def broken():
        calls.append(1)
        raise RuntimeError("the figure is wrong")

    calls.clear()
    with pytest.raises(RuntimeError, match="the figure is wrong"):
        retry_browser_shutdown(broken)
    assert len(calls) == 1


@pytest.mark.xdist_group("browser_export")
def test_exports_in_the_group_render_in_the_session_browser():
    kaleido = pytest.importorskip("kaleido")
    if not hasattr(kaleido, "start_sync_server"):
        pytest.skip("this kaleido opens a browser per export")
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        kaleido.start_sync_server()  # warns when a session browser is already running
    running = any("already open" in str(w.message) for w in seen)
    if not running:
        kaleido.stop_sync_server(silence_warnings=True)
    assert running, "each export would open and shut down a browser of its own"


def test_only_a_missing_chrome_may_skip_the_browser_tests(session_browser_parts):
    parts = session_browser_parts

    class ChromeNotFoundError(Exception):
        """Named as choreographer's is."""

    def ended_by(cause):
        try:
            raise parts.failed("died during calc_fig") from cause
        except parts.failed as err:
            return err

    assert parts.chrome_missing(ended_by(ChromeNotFoundError("no chrome")))
    assert not parts.chrome_missing(ended_by(FileNotFoundError("no browser")))
    assert not parts.chrome_missing(ended_by(None))

    try:  # reached only through __context__: the raise has no `from`
        try:
            raise ChromeNotFoundError("no chrome")
        except ChromeNotFoundError:
            raise parts.failed("died during calc_fig")  # noqa: B904
    except parts.failed as err:
        assert err.__cause__ is None
        assert parts.chrome_missing(err)
    assert not parts.chrome_missing(parts.failed("gave no calc_fig in 90 s"))


def test_a_call_to_a_dead_session_browser_raises_its_ending(session_browser_parts):
    parts = session_browser_parts
    launch = FileNotFoundError("no browser")

    class Server:
        """kaleido's server with its thread already ended, and a call that waits forever."""

        async def _server(self):
            raise launch

        def call_function(self, cmd, *args, **kwargs):
            threading.Event().wait()

    server = Server()
    parts.install(server)
    server.call_function.seconds = 600  # only the dead thread can end the call in time

    def serve():
        try:
            asyncio.run(server._server())
        except FileNotFoundError:
            pass

    server._thread = threading.Thread(target=serve)
    server._thread.start()
    server._thread.join()
    out = {}

    def call():
        try:
            server.call_function("calc_fig")
        except BaseException as err:  # noqa: BLE001
            out["error"] = err

    caller = threading.Thread(target=call, daemon=True)
    caller.start()
    caller.join(20)
    assert not caller.is_alive(), "a call to a dead server blocked"
    assert isinstance(out["error"], parts.failed), out
    assert out["error"].__cause__ is launch


def test_a_session_browser_call_that_never_answers_raises(session_browser_parts):
    out = {}

    def call():
        try:
            session_browser_parts.bounded(threading.Event().wait, 0.5, "render")
        except BaseException as err:  # noqa: BLE001
            out["error"] = err

    caller = threading.Thread(target=call, daemon=True)
    caller.start()
    caller.join(20)
    assert not caller.is_alive(), "a call that never answers blocked past its bound"
    assert isinstance(out["error"], session_browser_parts.failed)
    assert "gave no render in 0.5 s" in str(out["error"])


def test_an_empty_first_figure_fails_the_session_browser(session_browser_parts):
    parts = session_browser_parts
    with pytest.raises(parts.failed, match="empty figure"):
        parts.first_figure(lambda figure, opts: b"")
    assert parts.first_figure(lambda figure, opts: b"<svg/>") == b"<svg/>"


def test_only_a_shutdown_timeout_of_the_session_browser_is_forgiven(session_browser_parts):
    browser_stopper = session_browser_parts.stop
    before = threading.excepthook

    class Kaleido:
        """Raises `err` on its own thread when stopped, as kaleido's server thread does."""

        def __init__(self, err):
            self.err = err

        def stop_sync_server(self, silence_warnings):
            def close():
                raise self.err

            thread = threading.Thread(target=close)
            thread.start()
            thread.join()

    with pytest.warns(RuntimeWarning, match="shutdown timed out"):
        browser_stopper(Kaleido(RuntimeError(BROWSER_SHUTDOWN_TIMEOUT)))
    with pytest.raises(RuntimeError, match="the figure is wrong"):
        browser_stopper(Kaleido(RuntimeError("the figure is wrong")))
    assert threading.excepthook is before


@pytest.mark.xdist_group("browser_export")
def test_canvas_save_and_seal_triple_export(tmp_path, sample_argument_data):
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=80.0, rows=1, cols=1, tags=[["A"]])
    canvas.fig.add_trace(go.Scatter(x=[0, 1, 2], y=[10, 20, 15], mode="lines+markers"))

    out_paths = canvas.save_and_seal(
        output_dir=tmp_path,
        basename="test_figure",
        argument_object=sample_argument_data,
        png_dpi=150,
    )

    assert "svg" in out_paths and out_paths["svg"].exists()
    assert "png" in out_paths and out_paths["png"].exists()
    assert "html" in out_paths and out_paths["html"].exists()
    assert "argument" in out_paths and out_paths["argument"].exists()

    for fmt, p in out_paths.items():
        assert p.stat().st_size > 0

    # Parse SVG and verify presence of <text> elements
    svg_content = out_paths["svg"].read_text(encoding="utf-8")
    root = ET.fromstring(svg_content)
    # Search for text elements (handling potential XML namespace)
    text_elements = [el for el in root.iter() if el.tag.endswith("text")]
    assert len(text_elements) > 0, "Exported SVG does not contain <text> elements!"


# ==============================================================================
# 4. Scientific Primitives Tests
# ==============================================================================

def test_spectrolaminar_map_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    freqs = np.linspace(1, 150, 150)
    depths = np.linspace(0.0, 1.0, 32)
    rng = np.random.default_rng(1)
    rel_power = rng.uniform(0.1, 1.0, size=(150, 32))

    plot_spectrolaminar_map(
        canvas=canvas,
        row=0,
        col=0,
        rel_power=rel_power,
        freqs=freqs,
        depths=depths,
        crossover_depth=0.4,
        depth_unit="relative",
    )

    traces = canvas.fig.data
    heatmap_traces = [t for t in traces if isinstance(t, go.Heatmap)]
    assert len(heatmap_traces) == 1
    assert heatmap_traces[0].zmin == 0.0
    assert heatmap_traces[0].zmax == 1.0


@pytest.mark.parametrize("bad", [-0.01, 1.01])
def test_spectrolaminar_map_refuses_values_outside_unit_range(bad):
    """The colour scale is fixed to [0, 1]; a ratio to baseline was clipped without a word."""
    rel_power = np.full((5, 4), 0.5)
    rel_power[2, 1] = bad
    rel_power[0, 0] = np.nan  # a gap, not a refusal
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    with pytest.raises(ValueError, match=r"fractions in \[0, 1\].*relative_power"):
        plot_spectrolaminar_map(canvas, 0, 0, rel_power=rel_power, freqs=np.arange(1.0, 6.0),
                                depths=np.linspace(0.0, 1.0, 4), depth_unit="relative")


def test_spectrolaminar_map_accepts_the_closed_unit_range_with_gaps():
    # Non-square on purpose: a square rel_power is refused because its layout is not stated.
    rel_power = np.array([[0.0, 1.0], [np.nan, 0.5], [0.2, 0.3]])
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_spectrolaminar_map(canvas, 0, 0, rel_power=rel_power, freqs=np.array([1.0, 2.0, 3.0]),
                            depths=np.array([0.0, 1.0]), depth_unit="relative")
    assert any(isinstance(t, go.Heatmap) for t in canvas.fig.data)


def test_no_crossover_depth_is_drawn_unless_the_caller_computed_one():
    """The default used to draw one study's measured depth on every recording."""
    freqs = np.linspace(1, 150, 150)
    depths = np.linspace(0.0, 1.0, 32)
    rel_power = np.random.default_rng(0).uniform(0.1, 1.0, size=(150, 32))

    bare = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_spectrolaminar_map(canvas=bare, row=0, col=0, rel_power=rel_power, freqs=freqs,
                            depths=depths, depth_unit="relative")
    assert not any("Crossover" in (a.text or "") for a in bare.fig.layout.annotations)
    assert not any(isinstance(t, go.Scatter) for t in bare.fig.data)

    given = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_spectrolaminar_map(canvas=given, row=0, col=0, rel_power=rel_power, freqs=freqs,
                            depths=depths, crossover_depth=0.37, depth_unit="relative")
    assert any("Crossover (0.37)" in (a.text or "") for a in given.fig.layout.annotations)


def test_opposing_gradients_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    depths = np.linspace(0.0, 1.0, 20)
    gamma = 1.0 - depths
    alphabeta = depths
    ci_gamma = np.column_stack([gamma - 0.1, gamma + 0.1])
    ci_ab = np.column_stack([alphabeta - 0.1, alphabeta + 0.1])

    plot_opposing_gradients(
        canvas=canvas,
        row=0,
        col=0,
        gamma_power=gamma,
        alphabeta_power=alphabeta,
        depths=depths,
        crossover_depth=0.4,
        ci_gamma=ci_gamma,
        ci_alphabeta=ci_ab,
        depth_unit="relative",
    )

    traces = canvas.fig.data
    assert len(traces) >= 6  # 2 bounds for gamma CI, 2 bounds for AB CI, 2 main lines


def test_opposing_gradients_legend_names_the_bands_it_was_given():
    """The legend names the vFLIP bands by default, and the bands the caller passes."""
    depths = np.linspace(0.0, 1.0, 20)
    default = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_opposing_gradients(default, 0, 0, gamma_power=1.0 - depths, alphabeta_power=depths,
                            depths=depths, depth_unit="relative")
    assert [t.name for t in default.fig.data if t.name] == ["Gamma (50–150 Hz)", "Alpha/Beta (8–30 Hz)"]

    given = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_opposing_gradients(given, 0, 0, gamma_power=1.0 - depths, alphabeta_power=depths,
                            depths=depths, depth_unit="relative", gamma_band=(40, 90))
    assert [t.name for t in given.fig.data if t.name] == ["Gamma (40–90 Hz)", "Alpha/Beta (8–30 Hz)"]
    assert any(t.hovertemplate and "Gamma (40–90 Hz)" in t.hovertemplate for t in given.fig.data)


@pytest.mark.parametrize("arg", ["gamma_band", "alphabeta_band"])
@pytest.mark.parametrize("band", [(40.0, 40.0), (90.0, 40.0), (float("nan"), 90.0),
                                  (40.0, float("inf")), (40.0,), "40-90"])
def test_opposing_gradients_refuses_a_band_that_is_not_two_finite_numbers_low_below_high(arg, band):
    depths = np.linspace(0.0, 1.0, 20)
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    with pytest.raises(ValueError, match=arg):
        plot_opposing_gradients(canvas, 0, 0, gamma_power=1.0 - depths, alphabeta_power=depths,
                                depths=depths, depth_unit="relative", **{arg: band})
    assert len(canvas.fig.data) == 0, "a refused band must draw nothing"


def test_opposing_gradients_crossover_line_is_finite_with_a_nan_in_a_trace():
    """The crossover line ends at the largest finite power of either trace, so one NaN sample
    in a trace does not make the reference line end at NaN."""
    depths = np.linspace(0.0, 1.0, 20)
    gamma = 1.0 - depths
    gamma[5] = np.nan
    assert int(np.isnan(gamma).sum()) == 1, "fixture must hold one NaN sample"
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_opposing_gradients(canvas, 0, 0, gamma_power=gamma, alphabeta_power=depths,
                            depths=depths, crossover_depth=0.4, depth_unit="relative")
    crossover = [t for t in canvas.fig.data
                 if t.y is not None and len(t.y) == 2 and all(v == 0.4 for v in t.y)]
    assert len(crossover) == 1, "the crossover line must be drawn once"
    x_max = crossover[0].x[1]
    assert np.isfinite(x_max)
    assert x_max == pytest.approx(1.05)


def test_csd_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    depths = np.linspace(0.0, 1.0, 16)
    time_ms = np.linspace(-100, 300, 100)
    rng = np.random.default_rng(2)
    csd = rng.standard_normal((16, 100))

    plot_csd(
        canvas=canvas,
        row=0,
        col=0,
        csd_matrix=csd,
        time_ms=time_ms,
        depths=depths,
        layer_boundaries={"L4": 0.4, "L5/6": 0.65},
        value_unit="A/m³",
        depth_unit="relative",
    )

    traces = canvas.fig.data
    assert any(isinstance(t, go.Heatmap) for t in traces)


def _csd_colorbar(**kwargs):
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_csd(canvas, 0, 0, csd_matrix=np.ones((3, 4)), time_ms=np.arange(4.0),
             depths=np.arange(3.0), depth_unit="mm", **kwargs)
    (heatmap,) = [t for t in canvas.fig.data if isinstance(t, go.Heatmap)]
    return heatmap.colorbar.title.text


@pytest.mark.parametrize("kwargs, label", [
    ({"value_unit": "V/m²"}, "V/m²"),
    ({"value_unit": "A/m³", "colorbar_title": "CSD"}, "CSD (A/m³)"),
])
def test_csd_colorbar_carries_the_declared_unit(kwargs, label):
    """The colorbar read "CSD (mV/mm²)" whatever unit the matrix was in."""
    assert _csd_colorbar(**kwargs) == label


def test_csd_hover_carries_the_declared_unit():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_csd(canvas, 0, 0, csd_matrix=np.ones((3, 4)), time_ms=np.arange(4.0),
             depths=np.arange(3.0), value_unit="V/m²", depth_unit="mm")
    (heatmap,) = [t for t in canvas.fig.data if isinstance(t, go.Heatmap)]
    assert "V/m²" in heatmap.hovertemplate


def test_csd_draws_no_panel_title_unless_given():
    """The default title asserted current source density for a voltage-curvature input too."""
    def titles(**kwargs):
        canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
        plot_csd(canvas, 0, 0, csd_matrix=np.ones((3, 4)), time_ms=np.arange(4.0),
                 depths=np.arange(3.0), value_unit="V/m²", depth_unit="mm", **kwargs)
        return [a.text for a in canvas.fig.layout.annotations if a.yref == "paper"]

    assert titles() == []
    assert titles(title="Voltage curvature") == ["<b>Voltage curvature</b>"]


def test_csd_value_unit_is_required():
    with pytest.raises(TypeError, match="value_unit"):
        _csd_colorbar()


@pytest.mark.parametrize("unit", ["", "  "])
def test_csd_value_unit_must_be_non_empty(unit):
    with pytest.raises(ValueError, match="value_unit"):
        _csd_colorbar(value_unit=unit)


def _sorted_heatmap(**kwargs):
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_sorted_heatmap(canvas, 0, 0, np.ones((3, 4)), np.arange(4.0), **kwargs)
    (heatmap,) = [t for t in canvas.fig.data if isinstance(t, go.Heatmap)]
    return heatmap


@pytest.mark.parametrize("kwargs, label", [
    ({"value_unit": "spikes/s"}, "spikes/s"),
    ({"value_unit": "z", "colorbar_title": "Rate"}, "Rate (z)"),
])
def test_sorted_heatmap_colorbar_carries_the_declared_unit(kwargs, label):
    """The colorbar read "Rate (Δz)" whatever the matrix held."""
    assert _sorted_heatmap(**kwargs).colorbar.title.text == label


def test_sorted_heatmap_hover_carries_the_declared_unit():
    assert "spikes/s" in _sorted_heatmap(value_unit="spikes/s").hovertemplate


def test_sorted_heatmap_value_unit_is_required():
    with pytest.raises(TypeError, match="value_unit"):
        _sorted_heatmap()


@pytest.mark.parametrize("unit", ["", "  "])
def test_sorted_heatmap_value_unit_must_be_non_empty(unit):
    with pytest.raises(ValueError, match="value_unit"):
        _sorted_heatmap(value_unit=unit)


def _laminar_call(name, depths, **kwargs):
    """Draw one laminar panel on a fresh canvas and return the depth-axis title."""
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    n = len(depths)
    if name == "map":
        plot_spectrolaminar_map(canvas, 0, 0, rel_power=np.full((5, n), 0.5),
                                freqs=np.arange(1.0, 6.0), depths=depths, **kwargs)
    elif name == "gradients":
        plot_opposing_gradients(canvas, 0, 0, gamma_power=np.linspace(1, 0, n),
                                alphabeta_power=np.linspace(0, 1, n), depths=depths, **kwargs)
    else:
        plot_csd(canvas, 0, 0, csd_matrix=np.ones((n, 4)), time_ms=np.arange(4.0),
                 depths=depths, value_unit="A/m³", **kwargs)
    _, y_axis = canvas.get_axis_names(0, 0)
    yaxis_name = "yaxis" if y_axis == "y" else f"yaxis{y_axis[1:]}"
    return getattr(canvas.fig.layout, yaxis_name).title.text


LAMINAR_PLOTS = ["map", "gradients", "csd"]


@pytest.mark.parametrize("name", LAMINAR_PLOTS)
@pytest.mark.parametrize("unit, label", [
    ("mm", "Cortical Depth (mm)"),
    ("um", "Cortical Depth (μm)"),
    ("relative", "Relative Depth (0=Pia, 1=WM)"),
])
def test_laminar_depth_axis_is_labelled_from_the_declared_unit(name, unit, label):
    """A 0-1.55 mm probe was labelled relative depth because the unit was read off the maximum."""
    assert _laminar_call(name, np.linspace(0.0, 1.55, 8), depth_unit=unit) == label


@pytest.mark.parametrize("name", LAMINAR_PLOTS)
def test_laminar_depth_unit_is_required_and_validated(name):
    with pytest.raises(TypeError, match="depth_unit"):
        _laminar_call(name, np.linspace(0.0, 1.0, 8))
    with pytest.raises(ValueError, match="'mm', 'um' or 'relative'"):
        _laminar_call(name, np.linspace(0.0, 1.0, 8), depth_unit="cm")


def test_granger_spectra_draws_the_inputs():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    freqs = np.linspace(1.0, 100.0, 7)
    gc_ff = np.array([0.013, 0.21, 0.37, 0.05, 0.11, 0.002, 0.3])
    gc_fb = gc_ff[::-1] / 3.0
    null = np.column_stack([np.linspace(0.01, 0.02, 7), np.linspace(0.04, 0.09, 7)])
    plot_granger_spectra(canvas, 0, 0, freqs, gc_ff, gc_fb, null_ribbon=null,
                         ff_label="X → Y", fb_label="Y → X")
    low, high, ff, fb = canvas.fig.data
    for trace, y in [(low, null[:, 0]), (high, null[:, 1]), (ff, gc_ff), (fb, gc_fb)]:
        np.testing.assert_allclose(trace.x, freqs, rtol=1e-12)
        np.testing.assert_allclose(trace.y, y, rtol=1e-12)
    assert high.fill == "tonexty"
    assert (ff.name, fb.name) == ("X → Y", "Y → X")
    assert canvas.fig.layout.xaxis.title.text == "Frequency (Hz)"
    assert canvas.fig.layout.yaxis.title.text == "Granger Causality"


def test_rsm_heatmap_draws_the_inputs():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    labels = ["a", "b", "c"]
    rsm = np.array([[0.0, 0.31, 0.72], [0.31, 0.0, 0.113], [0.72, 0.113, 0.0]])
    plot_rsm_heatmap(canvas, 0, 0, rsm, labels, colorbar_title="1 - r")
    (heatmap,) = canvas.fig.data
    np.testing.assert_allclose(np.asarray(heatmap.z, dtype=float), rsm, rtol=1e-12)
    assert list(heatmap.x) == labels and list(heatmap.y) == labels
    assert heatmap.colorbar.title.text == "1 - r"
    assert canvas.fig.layout.yaxis.autorange == "reversed"
    # An asymmetric matrix: row i is the y label, column j the x label.
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_rsm_heatmap(canvas, 0, 0, np.array([[0.0, 0.2], [0.7, 0.0]]), ["a", "b"])
    assert canvas.fig.data[0].z[0][1] == 0.2


def test_rsm_heatmap_default_title_names_the_dissimilarity_matrix():
    """The input is a dissimilarity matrix, so the default title says so, as the colour bar does."""
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_rsm_heatmap(canvas, 0, 0, np.array([[0.0, 0.5], [0.5, 0.0]]), ["a", "b"])
    assert canvas.fig.data[0].colorbar.title.text == "Dissimilarity"
    assert "<b>Representational Dissimilarity Matrix (RDM)</b>" in [
        a.text for a in canvas.fig.layout.annotations]


def test_multi_condition_raster_psth_reads_a_steady_rate_to_the_last_bin_and_refuses_partial_bins():
    """The default window spanned 781 ms at 10 ms bins, so its last bin held 1 ms of spikes
    divided by 10 ms and a steady 1000 Hz train drew a dip to about 100 Hz at the end."""
    steady = np.arange(0.0005, 10.0, 0.001)
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=120.0, rows=2, cols=1)
    plot_multi_condition_raster_psth(
        canvas, 0, 0, 1, 0, steady, {"A": np.array([2.0, 4.0])}, win_ms=(-250.0, 530.0)
    )
    line = [t for t in canvas.fig.data if isinstance(t, go.Scatter) and t.name == "A"][0]
    assert np.allclose(line.y, 1000.0)
    with pytest.raises(ValueError, match="the last bin would be partial"):
        plot_multi_condition_raster_psth(
            canvas, 0, 0, 1, 0, steady, {"A": np.array([2.0])}, win_ms=(-100.0, 305.0))


def test_multi_condition_raster_psth_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=120.0, rows=2, cols=1, row_height_ratios=[1.2, 1.0])
    st = np.sort(np.random.default_rng(0).uniform(0, 100, 500))
    onsets = {
        "Condition A": np.array([5.0, 15.0, 25.0, 35.0]),
        "Condition B": np.array([45.0, 55.0, 65.0, 75.0]),
    }
    for t0 in onsets.values():
        assert any(((st > t - 0.1) & (st < t + 0.3)).any() for t in t0), "each condition needs a spike"

    plot_multi_condition_raster_psth(
        canvas=canvas,
        row_raster=0,
        col_raster=0,
        row_psth=1,
        col_psth=0,
        st=st,
        onsets=onsets,
        win_ms=(-100, 300),
        stim_dur_ms=200,
    )

    traces = canvas.fig.data
    # WebGL Scattergl traces for rasters
    scattergl_traces = [t for t in traces if isinstance(t, go.Scattergl)]
    assert len(scattergl_traces) == 2
    # PSTH line traces
    psth_traces = [t for t in traces if isinstance(t, go.Scatter) and t.mode == "lines"]
    assert len(psth_traces) >= 2


def test_hierarchy_regression_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    ranks = np.arange(5)
    values = np.array([1.2, 2.5, 3.1, 4.2, 3.8])
    ci_low = values - 0.5
    ci_high = values + 0.5
    areas = ["A1", "A2", "A3", "A4", "A5"]

    plot_hierarchy_regression(
        canvas=canvas,
        row=0,
        col=0,
        hierarchy_ranks=ranks,
        values=values,
        ci_low=ci_low,
        ci_high=ci_high,
        area_labels=areas,
        r_squared=0.82,
        p_perm=0.012,
        null_line=5.0,
        y_label="Prevalence (%)",
    )

    traces = canvas.fig.data
    # Data points trace with error_y
    data_traces = [t for t in traces if hasattr(t, "error_y") and t.error_y.visible]
    assert len(data_traces) == 1
    assert data_traces[0].error_y.visible is True


def _hierarchy_y_title(**kwargs):
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    v = np.array([80.0, 95.0, 110.0])
    plot_hierarchy_regression(canvas, 0, 0, hierarchy_ranks=np.arange(3), values=v,
                              ci_low=v - 5, ci_high=v + 5, area_labels=["a", "b", "c"], **kwargs)
    return canvas.fig.layout.yaxis.title.text


def test_hierarchy_axis_label_is_the_callers():
    """The axis read "Prevalence (%)" by default although values may be onset latency."""
    assert _hierarchy_y_title(y_label="Onset latency (ms)") == "Onset latency (ms)"


def test_hierarchy_axis_label_is_required():
    with pytest.raises(TypeError, match="y_label"):
        _hierarchy_y_title()


@pytest.mark.parametrize("label", ["", "  "])
def test_hierarchy_axis_label_must_be_non_empty(label):
    with pytest.raises(ValueError, match="y_label"):
        _hierarchy_y_title(y_label=label)


def test_spectral_modulation_matrix_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    areas = ["A1", "A2", "A3"]
    bands = ["θ", "α", "β", "γ"]
    delta_db = np.array([[-1.2, 0.5, -0.3, 2.1], [0.1, -1.8, -0.5, 1.4], [-0.2, 0.1, 1.5, -0.8]])
    sig_mask = np.array([[True, False, False, True], [False, True, False, True], [False, False, True, False]])

    plot_spectral_modulation_matrix(
        canvas=canvas,
        row=0,
        col=0,
        delta_db_matrix=delta_db,
        areas=areas,
        bands=bands,
        sig_mask=sig_mask,
    )

    traces = canvas.fig.data
    assert any(isinstance(t, go.Heatmap) for t in traces)


def test_spectral_modulation_matrix_refuses_a_shape_that_does_not_match_its_axes():
    """The matrix was drawn against area and band labels of another length without a word."""
    bands = ["θ", "α", "β", "γ"]
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_spectral_modulation_matrix(canvas, 0, 0, delta_db_matrix=np.zeros((2, 4)),
                                    areas=["A1", "A2"], bands=bands)  # precondition: shapes agree
    fresh = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    with pytest.raises(ValueError, match=r"delta_db_matrix shape \(3, 4\).*expected \(2, 4\)"):
        plot_spectral_modulation_matrix(fresh, 0, 0, delta_db_matrix=np.zeros((3, 4)),
                                        areas=["A1", "A2"], bands=bands)


def test_decoding_timecourse_primitive():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    time_ms = np.linspace(-100, 400, 100)
    accuracy = 0.5 + 0.25 * np.exp(-((time_ms - 150) ** 2) / (2 * 50**2))
    ci_low = accuracy - 0.05
    ci_high = accuracy + 0.05

    plot_decoding_timecourse(
        canvas=canvas,
        row=0,
        col=0,
        time_ms=time_ms,
        accuracy=accuracy,
        ci_low=ci_low,
        ci_high=ci_high,
        chance_level=0.5,
        sig_clusters=[(100.0, 220.0)],
    )

    traces = canvas.fig.data
    assert len(traces) >= 3  # chance line, CI lower, CI upper fill, main line


def test_decoding_cluster_annotation_names_no_p_value():
    """The annotation read "p < 0.05" for every cluster, whatever test the caller ran."""
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    time_ms = np.linspace(-100, 400, 100)
    plot_decoding_timecourse(canvas, 0, 0, time_ms=time_ms, accuracy=np.full(100, 0.6),
                             sig_clusters=[(100.0, 220.0)])
    (note,) = [a.text for a in canvas.fig.layout.annotations if a.text and "cluster" in a.text.lower()]
    assert note == "<b>cluster</b>"



def test_opposing_gradients_ribbons_take_the_colors_they_were_given():
    """The two CI ribbons were filled horizontally with tonexty (filling to zero) and fixed RGBA
    values, so a caller who passed other colors got lines in one color and ribbons in another."""
    depths = np.linspace(0.0, 1.0, 20)
    ci = np.column_stack([depths - 0.1, depths + 0.1])
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=90.0, rows=1, cols=1)
    plot_opposing_gradients(canvas, 0, 0, gamma_power=depths, alphabeta_power=depths,
                            depths=depths, ci_gamma=ci, ci_alphabeta=ci, depth_unit="relative",
                            gamma_color="#112233", alphabeta_color="#A0B0C0")
    assert [t.fill for t in canvas.fig.data if t.fill] == ["tonextx", "tonextx"]
    fills = [t.fillcolor for t in canvas.fig.data if t.fill]
    assert fills == ["rgba(17, 34, 51, 0.15)", "rgba(160, 176, 192, 0.15)"]


def test_multi_condition_raster_psth_omitting_win_ms_warns_and_named_colors_work():
    canvas = PlotlyPublicationCanvas(layout="1col", height_mm=120.0, rows=2, cols=1)
    st = np.array([1.95, 2.05, 3.95, 4.05])
    with pytest.warns(DeprecationWarning, match="win_ms"):
        plot_multi_condition_raster_psth(
            canvas, 0, 0, 1, 0, st, {"A": np.array([2.0, 4.0])}, colors={"A": "blue"}
        )


def test_vis_init_drops_unused_apply_publication_theme():
    import jnwb.vis as vis
    assert not hasattr(vis, "apply_publication_theme")


def test_plot_multi_condition_raster_psth_accepts_named_colors():
    """Accept matplotlib named colors such as 'blue' in colors mapping."""
    canvas = PlotlyPublicationCanvas(rows=2, cols=1)
    st = np.array([0.05, 0.12, 1.04, 1.15])
    onsets = {"a": np.array([0.0, 1.0])}
    plot_multi_condition_raster_psth(
        canvas,
        row_raster=0,
        col_raster=0,
        row_psth=1,
        col_psth=0,
        st=st,
        onsets=onsets,
        colors={"a": "blue"},
    )
    fill_traces = [tr for tr in canvas.fig.data if getattr(tr, "fill", None) == "tonexty"]
    assert len(fill_traces) == 1
    assert fill_traces[0].fillcolor == "rgba(0, 0, 255, 0.20)"
