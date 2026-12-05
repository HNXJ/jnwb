"""Regression tests for 19-13 Lane C complexity and bug fixes."""
from __future__ import annotations

import numpy as np
import pytest

from jnwb.unit_quality import waveform_spread
from jnwb.vis.canvas import PlotlyPublicationCanvas
from jnwb.vis.spiking import plot_multi_condition_raster_psth


def test_waveform_spread_flat_after_channel_zero_raises_value_error():
    """Raise ValueError when every site left after dropping channel 0 has zero amplitude."""
    w = np.zeros((4, 30), dtype=float)
    w[0, 10] = -100.0
    w[0, 15] = 20.0
    with pytest.raises(ValueError, match="zero amplitude"):
        waveform_spread(w, site_spacing_um=20.0)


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
