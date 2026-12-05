"""
jnwb.viz -- plotting utilities: vector-graphics setup, tight auto-scaled axes, multi-format
figure export, trial-onset resampling, and array-in PSTH computation.

All exported helpers take plain matplotlib objects or numpy arrays. Session-specific figure
suites belong in downstream project code.
"""

import logging
import warnings
from pathlib import Path
from typing import Any, List, Literal, Optional, Sequence, Tuple, Union

import numpy as np
import matplotlib.pyplot as plt

from ._bins import (
    check_bin_label,
    onset_locked_counts,
    onset_locked_counts_right,
    refuse_nonfinite_times,
    whole_bin_count,
)
from ._rng import Default, RNGLike, resolve_rng, resolve_seed_alias

log = logging.getLogger(__name__)

#: Floor on the y-range :func:`apply_tight_auto_axis` pads, so flat lines still get a visible
#: margin; a plotting choice, no external source.
_MIN_Y_RANGE = 1e-3


def setup_vector_graphics():
    """Enforce editable vector SVG font rendering in Adobe Illustrator / Inkscape."""
    plt.rcParams['svg.fonttype'] = 'none'
    plt.rcParams['font.sans-serif'] = ['Arial', 'Helvetica', 'DejaVu Sans']
    plt.rcParams['font.family'] = 'sans-serif'


def apply_tight_auto_axis(ax, x_span: Optional[Tuple[float, float]] = None, y_margin: float = 0.12):
    """Pin the x-axis to ``x_span`` and fit the y-axis to the plotted lines.

    The y lower limit is floored at 0 only when no plotted value is negative. Signed data such
    as z-scores or LFP keeps its negative values in view.
    """
    if x_span is None:
        warnings.warn(
            "Omitting `x_span` in `apply_tight_auto_axis` is deprecated; "
            "pass `x_span=(xmin, xmax)` explicitly.",
            DeprecationWarning,
            stacklevel=2,
        )
        x_span = (-500, 4124)
    ax.set_xlim(x_span)
    lines = ax.get_lines()
    if lines:
        all_y = []
        for line in lines:
            ydata = np.asarray(line.get_ydata(), dtype=float)  # set_ydata keeps a list as given
            if len(ydata) > 0 and not np.all(np.isnan(ydata)):
                all_y.extend(ydata[~np.isnan(ydata)])
        if all_y:
            ymin, ymax = np.min(all_y), np.max(all_y)
            rng = max(ymax - ymin, _MIN_Y_RANGE)
            low = ymin - y_margin * rng
            ax.set_ylim(max(0, low) if ymin >= 0 else low, ymax + y_margin * rng)


def save_figure_suite(
    figures: List[plt.Figure],
    output_dir: Union[str, Path],
    basename: str,
    dpi: int = 300,
    formats: Sequence[str] = ("png", "pdf"),
) -> None:
    """
    Save a suite of figures to disk with consistent naming.

    Args:
        figures: List of matplotlib figures
        output_dir: Output directory
        basename: Base filename (will add page numbers and format)
        dpi: Resolution for raster formats
        formats: List of formats to save ('png', 'pdf', 'svg')

    Example:
        >>> figs = [plt.figure(), plt.figure()]
        >>> save_figure_suite(figs, 'outputs/figures', 'raster_family_a')
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    for fig_idx, fig in enumerate(figures):
        for fmt in formats:
            filename = f"{basename}_page{fig_idx+1}.{fmt}"
            filepath = output_dir / filename

            if fmt == 'pdf':
                fig.savefig(filepath, format='pdf', bbox_inches='tight')
            else:
                fig.savefig(filepath, format=fmt, dpi=dpi, bbox_inches='tight')

            log.info(f"Saved: {filepath}")


def resample_onsets(
    onsets: np.ndarray,
    target_n: int = 100,
    rng: RNGLike = Default(42),
    *,
    random_state: Any = Default(42),
) -> np.ndarray:
    """Resample a trial-onset array to exactly ``target_n`` onsets (with replacement if there
    are fewer than ``target_n`` available), for a consistent raster trial count across units
    with different trial counts.

    ``random_state`` is the old spelling of ``rng`` and still works; passing both
    different values raises.

    Raises:
        TypeError: If ``rng`` or ``random_state`` is not an int, a ``numpy.random.Generator``,
            or ``None``.
        ValueError: If ``target_n`` is not an integer >= 1, or if ``onsets`` contains a
            non-finite entry.
    """
    if isinstance(target_n, (bool, np.bool_)) or not isinstance(target_n, (int, np.integer)) or target_n < 1:
        raise ValueError(
            f"resample_onsets: target_n must be an integer >= 1, got {target_n!r}"
        )
    onsets = np.asarray(onsets)
    if len(onsets) == 0:
        return np.array([])
    refuse_nonfinite_times(onsets, "resample_onsets", "onsets")
    gen = resolve_rng(
        resolve_seed_alias(rng, random_state, alias_name="random_state",
                           func_name="resample_onsets"),
        func_name="resample_onsets",
    )
    if len(onsets) >= target_n:
        idx = gen.choice(len(onsets), size=target_n, replace=False)
    else:
        idx = gen.choice(len(onsets), size=target_n, replace=True)
    return onsets[idx]


def raster_psth(st, onsets, win_ms, bin_ms: float = 10.0, *, label: Literal["center", "right"] = "center"):
    """Trial-averaged PSTH (mean + SEM firing rate per bin) for a raw spike-time array against
    an explicit onset array -- raw arrays in, no session/unit_id lookup. Distinct from
    :func:`jnwb.spiking.compute_response_metrics`'s single-response-window-scalar contract:
    this returns the full time-binned PSTH curve.

    Also distinct from :meth:`jnwb.analyzers.UnitAnalyzer.psth`, which is not a redundant
    duplicate but a different contract: SEM here uses ``ddof=1`` ("real" SEM) vs.
    ``UnitAnalyzer.psth``'s bootstrap CI; both use right-open ``[t_k, t_{k+1})`` bins under
    ``label="center"`` and left-open ``(t_{k-1}, t_k]`` bins under ``label="right"``, both
    returned in ms, and the return shape is a plain tuple here vs. a dict
    there. Prefer this function for a quick trial-averaged rate curve with a plain-tuple
    return; prefer ``UnitAnalyzer.psth`` when you want a bootstrap CI or the analyzer's dict
    contract (e.g. alongside ``UnitAnalyzer.raster``). Both are retained deliberately.

    Args:
        st: 1D array or list of spike times (seconds), in any order.
        onsets: 1D array of trial onset times (seconds).
        win_ms: (start_ms, end_ms) window relative to each onset. Its span must be a whole
            number of ``bin_ms`` bins.
        bin_ms: bin width in ms.
        label: Bin labelling rule: ``"center"`` (default, right-open bins ``[t_k, t_{k+1})``
            labelled at bin centers) or ``"right"`` (left-open bins ``(t_{k-1}, t_k]``
            labelled at right edges).

    Returns:
        (bin_labels_ms, mean_rate_hz, sem_rate_hz). With no onsets the mean and SEM are NaN.

    Raises:
        ValueError: If ``win_ms`` is not finite with end > start, ``bin_ms`` is not positive,
            or the span of ``win_ms`` is not a whole multiple of ``bin_ms``; the message names
            the nearest valid windows. Also if an onset is not finite; the message names its
            index. Also if ``label`` is not ``"center"`` or ``"right"``.

    References:
        Gerstein, G. L., & Kiang, N. Y.-S. (1960). An approach to the quantitative
        analysis of electrophysiological data from single neurons. Biophys. J.
        doi:10.1016/s0006-3495(60)86872-5 -- the post-stimulus time histogram:
        trial-averaged firing rate in time bins around onset. This returns the
        full mean-plus-SEM rate curve in millisecond bins, NaN with
        no onsets.
    """
    check_bin_label(label, "raster_psth")
    if not (np.all(np.isfinite(win_ms)) and win_ms[1] > win_ms[0]):
        raise ValueError(f"raster_psth: win_ms={tuple(win_ms)} must be finite with end > start")
    if not (np.isfinite(bin_ms) and bin_ms > 0):
        raise ValueError(f"raster_psth: bin_ms must be positive and finite, got {bin_ms}")
    n_bins = whole_bin_count(win_ms, bin_ms, "raster_psth")
    onsets = np.asarray(onsets, dtype=float)
    refuse_nonfinite_times(onsets, "raster_psth", "onsets")
    edges = win_ms[0] + bin_ms * np.arange(n_bins + 1)
    labels = edges[1:] if label == "right" else edges[:-1] + bin_ms / 2.0
    if onsets.size == 0:
        # No trials, so no trial average. This returned zeros, which reads as a silent unit.
        return labels, np.full_like(labels, np.nan), np.full_like(labels, np.nan)
    if label == "right":
        counts = onset_locked_counts_right(
            st, onsets, win_ms[0] / 1000.0, win_ms[1] / 1000.0, edges, 1000.0
        )
    else:
        # The window is [start, end), selected in seconds and binned in ms. The train is sorted
        # in float64 first: a float32 train would otherwise be compared in float32 by some NumPy
        # versions and in float64 by others.
        counts = onset_locked_counts(
            st, onsets, win_ms[0] / 1000.0, win_ms[1] / 1000.0, edges, 1000.0, right_closed=False
        )
    rate = counts / (bin_ms / 1000.0)
    mean = rate.mean(axis=0)
    # NaN, not zeros. One trial has no dispersion to measure, and a returned 0.0 reads as
    # a measured absence of variability -- error bars of exactly zero on a single trial.
    # `UnitAnalyzer.psth` already returns NaN for this case.
    sem = (
        rate.std(axis=0, ddof=1) / np.sqrt(rate.shape[0])
        if rate.shape[0] > 1
        else np.full_like(mean, np.nan)
    )
    return labels, mean, sem
