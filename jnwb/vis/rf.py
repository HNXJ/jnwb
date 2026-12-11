"""Plotly visualization for receptive-field mapping (`RFMapResult`)."""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
import plotly.graph_objects as go

from ..rf import RFMapResult
from .canvas import PlotlyPublicationCanvas
from .theme import COLOR_PALETTES, COLORS, FONT_FAMILY, FONT_SIZES, NATURE_ACCENTS, configure_axis

__all__ = ["plot_rf_map"]

_VALID_MODES = ("auto", "heatmap", "bubble")


def _ellipse_coords(
    center: Tuple[float, float],
    sigma: Tuple[float, float],
    angle_rad: float,
    scale: float,
    n_pts: int = 121,
) -> Tuple[np.ndarray, np.ndarray]:
    t = np.linspace(0.0, 2.0 * np.pi, n_pts)
    rx, ry = scale * float(sigma[0]), scale * float(sigma[1])
    ex = rx * np.cos(t)
    ey = ry * np.sin(t)
    ct, st = np.cos(angle_rad), np.sin(angle_rad)
    x = float(center[0]) + ex * ct - ey * st
    y = float(center[1]) + ex * st + ey * ct
    return x, y


def _bubble_sizes(sizes: Optional[np.ndarray], n_pts: int) -> np.ndarray:
    if sizes is None:
        return np.full(n_pts, 14.0, dtype=float)
    s = np.asarray(sizes, dtype=float)
    s_min, s_max = float(np.min(s)), float(np.max(s))
    if s_max <= s_min:
        return np.full(n_pts, 16.0, dtype=float)
    return 8.0 + 20.0 * (s - s_min) / (s_max - s_min)


def plot_rf_map(
    canvas: PlotlyPublicationCanvas,
    row: int,
    col: int,
    result: RFMapResult,
    *,
    mode: str = "auto",
    show_fit: bool = True,
    n_sigma: float = 2.0,
    stimulus_pos: Optional[Tuple[float, float]] = None,
    cmap: str = "Viridis",
    title: Optional[str] = None,
    colorbar_title: str = "Response",
) -> None:
    """Render a spatial receptive-field map with optional 2D Gaussian contour overlay.

    Parameters
    ----------
    canvas : PlotlyPublicationCanvas
        Target publication canvas.
    row, col : int
        Subplot grid coordinates.
    result : RFMapResult
        Output of ``map_rf_grid``, ``map_rf_spikes``, or ``map_rf_continuous``.
    mode : {'auto', 'heatmap', 'bubble'}
        ``'auto'`` draws a bubble plot when multiple stimulus sizes are present or the
        Cartesian grid is under 50% populated, otherwise a 2D heatmap.
    show_fit : bool
        Overlay the fitted 2D Gaussian center and ``1*sigma`` / ``n_sigma`` ellipses.
    n_sigma : float
        Outer ellipse radius in standard deviations (default ``2.0``).
    stimulus_pos : (float, float) or None
        Optional stimulus coordinate ``(x, y)`` to mark alongside the RF.
    cmap : str
        Plotly colorscale name (default ``'Viridis'``).
    title : str or None
        Optional panel title.
    colorbar_title : str
        Colorbar title (default ``'Response'``).
    """
    if mode not in _VALID_MODES:
        raise ValueError(f"plot_rf_map: mode must be one of {_VALID_MODES}; got {mode!r}.")
    if not np.isfinite(n_sigma) or float(n_sigma) <= 0.0:
        raise ValueError(f"plot_rf_map: n_sigma must be finite and positive; got {n_sigma!r}.")
    if not isinstance(colorbar_title, str) or not colorbar_title.strip():
        raise ValueError("plot_rf_map: colorbar_title must be a non-empty string.")

    x_axis, y_axis = canvas.get_axis_names(row, col)
    colorscale = COLOR_PALETTES.get(cmap, cmap)
    cb_cfg = canvas.get_colorbar_config(row, col, title=colorbar_title)

    fill_frac = float(np.mean(result.counts > 0)) if result.counts.size else 0.0
    resolved_mode = (
        ("bubble" if (result.unique_sizes is not None or fill_frac < 0.5) else "heatmap")
        if mode == "auto" else mode
    )

    if resolved_mode == "heatmap":
        canvas.fig.add_trace(
            go.Heatmap(
                x=result.grid_x,
                y=result.grid_y,
                z=result.response_map,
                colorscale=colorscale,
                colorbar=cb_cfg,
                xaxis=x_axis,
                yaxis=y_axis,
                hovertemplate=(
                    f"X: %{{x:.3g}} {result.coord_unit}<br>"
                    f"Y: %{{y:.3g}} {result.coord_unit}<br>"
                    f"{colorbar_title}: %{{z:.3g}}<extra></extra>"
                ),
            )
        )
    else:
        marker_sizes = _bubble_sizes(result.unique_sizes, result.unique_x.size)
        canvas.fig.add_trace(
            go.Scatter(
                x=result.unique_x,
                y=result.unique_y,
                mode="markers",
                marker=dict(
                    size=marker_sizes,
                    color=result.location_means,
                    colorscale=colorscale,
                    showscale=True,
                    colorbar=cb_cfg,
                    line=dict(color=COLORS["text"], width=0.6),
                ),
                showlegend=False,
                xaxis=x_axis,
                yaxis=y_axis,
                hovertemplate=(
                    f"X: %{{x:.3g}} {result.coord_unit}<br>"
                    f"Y: %{{y:.3g}} {result.coord_unit}<br>"
                    f"{colorbar_title}: %{{marker.color:.3g}}<extra></extra>"
                ),
            )
        )

    if show_fit and result.fit_converged:
        for scale, dash, name in ((1.0, "dot", "1σ"), (float(n_sigma), "solid", f"{n_sigma:g}σ")):
            ex, ey = _ellipse_coords(result.center, result.sigma, result.angle_rad, scale)
            canvas.fig.add_trace(
                go.Scatter(
                    x=ex,
                    y=ey,
                    mode="lines",
                    line=dict(color=COLORS["text"], width=1.4 if dash == "solid" else 1.0, dash=dash),
                    name=name,
                    showlegend=False,
                    xaxis=x_axis,
                    yaxis=y_axis,
                )
            )
        canvas.fig.add_trace(
            go.Scatter(
                x=[result.center[0]],
                y=[result.center[1]],
                mode="markers",
                marker=dict(symbol="cross", size=8, color=NATURE_ACCENTS[2]),
                showlegend=False,
                xaxis=x_axis,
                yaxis=y_axis,
            )
        )

    if stimulus_pos is not None:
        sx, sy = float(stimulus_pos[0]), float(stimulus_pos[1])
        canvas.fig.add_trace(
            go.Scatter(
                x=[sx],
                y=[sy],
                mode="markers",
                marker=dict(symbol="x", size=9, color=NATURE_ACCENTS[1]),
                showlegend=False,
                xaxis=x_axis,
                yaxis=y_axis,
            )
        )

    xaxis_name = "xaxis" if x_axis == "x" else f"xaxis{x_axis[1:]}"
    yaxis_name = "yaxis" if y_axis == "y" else f"yaxis{y_axis[1:]}"
    configure_axis(getattr(canvas.fig.layout, xaxis_name), title=f"Horizontal ({result.coord_unit})")
    y_dict = getattr(canvas.fig.layout, yaxis_name)
    configure_axis(y_dict, title=f"Vertical ({result.coord_unit})")
    y_dict["scaleanchor"] = x_axis
    y_dict["scaleratio"] = 1.0
    if title:
        x_dom, y_dom = canvas.get_domain(row, col)
        canvas.fig.add_annotation(
            text=f"<b>{title}</b>",
            xref="paper",
            yref="paper",
            x=(x_dom[0] + x_dom[1]) / 2.0,
            y=y_dom[1] + 0.02,
            showarrow=False,
            xanchor="center",
            yanchor="bottom",
            font=dict(family=FONT_FAMILY, size=FONT_SIZES["title"], color=COLORS["text"]),
        )
