"""Generate the canonical figures for jnwb documentation.

Each figure draws results of public jnwb calls on synthetic test signals with known ground
truth, producing reproducible figures for docs/assets/figures/. Figure 21 is the one empirical
figure: it draws the open-data tutorial's analysis of its DANDI 000253 excerpt. The palette, fonts, size tiers,
line widths and the figure width come from scripts/figures/figure_style.py.

Regenerate with the Matplotlib release the compared CI leg pins (`matplotlib==` in
.github/workflows/workflow.yml; each PNG records the one that wrote it) and with the figure font:
set JNWB_FIGURE_FONT_DIR to the directory holding LiberationSans-Regular.ttf and
LiberationSans-Bold.ttf from the 2.1.5 release tarball named in that workflow.

Usage:
    python scripts/figures/generate_figures.py                     # rewrite docs/assets/figures/
    python scripts/figures/generate_figures.py --out-dir DIR       # write elsewhere, e.g. to compare
    python scripts/figures/generate_figures.py --only fig07_population_decoding.png
    python scripts/figures/generate_figures.py --interactive build/figures   # Plotly HTML, no PNG
    python scripts/figures/generate_figures.py --write-registry              # figure_registry.toml
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

# The repository root, for jnwb, and this folder, for the style module. Guarded: the suite
# executes this module in-process, and an unconditional prepend there puts the checkout ahead
# of an installed jnwb. Under JNWB_EXPECTED_PACKAGE_ROOT the checkout goes last, so the copy it
# names wins.
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(REPO_ROOT) not in sys.path:
        sys.path.append(str(REPO_ROOT))
elif str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import figure_style as style
import jnwb
from figure_context import (  # noqa: E402
    AREA_COLOURS,  # noqa: F401
    FigureContext,
    register_default_provider,
)

FIGURE_DIR = REPO_ROOT / "docs" / "assets" / "figures"

# Every figure is drawn twice on a transparent background, in the light theme as NAME.png and in
# the dark theme as NAME.dark.png; a page shows the one matching its palette scheme through
# Material's `#only-light` and `#only-dark`. No figure paints its own background.
# Colours, text sizes and line widths come from scripts/figures/figure_style.py; this table holds
# only the ink each theme draws text, edges and faint marks with.
THEMES = {
    "light": {"fg": "#2d2d2d", "edge": "#8a8a8a", "faint": "#8a8a8a", "suffix": ".png"},
    "dark": {"fg": "#e0e0e0", "edge": "#707070", "faint": "#707070", "suffix": ".dark.png"},
}
_CURRENT_THEME = "light"
C_DARK = THEMES["light"]["fg"]
C_LIGHT_GRAY = THEMES["light"]["faint"]
SUFFIX = THEMES["light"]["suffix"]
#: The highlight of the theme being drawn, from the style module.
C_HIGHLIGHT = style.HIGHLIGHT["light"]

#: The exit status of a run that stopped because the figure font is absent.
FONT_MISSING_EXIT = 3

style.apply()


def apply_theme(name):
    """Set the foreground colours every figure draws with; the background stays transparent."""
    global _CURRENT_THEME, C_DARK, C_LIGHT_GRAY, SUFFIX, C_HIGHLIGHT
    _CURRENT_THEME = name
    theme = THEMES[name]
    C_DARK, C_LIGHT_GRAY, SUFFIX = theme["fg"], theme["faint"], theme["suffix"]
    C_HIGHLIGHT = style.HIGHLIGHT[name]
    plt.rcParams.update({
        "text.color": theme["fg"],
        "axes.labelcolor": theme["fg"],
        "axes.titlecolor": theme["fg"],
        "xtick.color": theme["fg"],
        "ytick.color": theme["fg"],
        "axes.edgecolor": theme["edge"],
        "legend.labelcolor": theme["fg"],
    })


def _save(fig, name):
    fig.savefig(FIGURE_DIR / name.replace(".png", SUFFIX))


def _inches_axes(fig, left, top, width, height):
    """Add axes at ``(left, top, width, height)`` in inches from the top-left of ``fig``."""
    w, h = fig.get_size_inches()
    return fig.add_axes([left / w, 1 - (top + height) / h, width / w, height / h])


def _default_ctx() -> FigureContext:
    return FigureContext(
        theme=_CURRENT_THEME,
        out_dir=FIGURE_DIR,
        sink=lambda fig, name: _save(fig, name),
        samples=None,
        jnwb=jnwb,
        inches_axes=_inches_axes,
    )


register_default_provider(_default_ctx)

from _figs_connectivity import (  # noqa: E402
    fig09_directed_connectivity,
    fig12_coherence_zero_lag,
    fig17_spectral_granger,
    fig18_psi_narrowband_trap,
    fig28_lfp_spectral_wpli,
)
from _figs_laminar import (  # noqa: E402
    fig01_addressing,
    fig13_vflip_band_profiles,
    fig25_laminar_csd_flips,
    fig29_laminar_one_call,
    fig33_addressing_contacts,
)
from _figs_qc_io import (  # noqa: E402
    fig10_artifact_repair,
    fig20_bad_channels_and_trials,
    fig31_table_alignment,
    fig32_interval_tables,
    fig34_end_to_end_synthetic,
    fig35_ragged_index_defect,
    fig37_verify_written_nwb,
    write_vis_example,
)
from _figs_spectral import (  # noqa: E402
    FIG04_RHYTHM_HZ,  # noqa: F401  # read by tests/test_figure_form.py
    fig04_spectral_tilt,
    fig05_complex_tfr,
    fig06_aggregate_db,
    fig11_spectra_bands,
)
from _figs_spikes import (  # noqa: E402
    fig02_spikes_psth,
    fig03_onset,
    fig07_decoding,
    fig08_permutation,
    fig14_causal_vs_gaussian_step,
    fig15_spike_phase_locking,
    fig16_cluster_permutation,
    fig19_rdms_and_jrsa,
    fig21_open_data_psth_db,
    fig24_statistics_groups_cluster,
    fig26_ensembles_rdm_decoding,
    fig27_spiking_psth_onset,
    fig30_unit_quality_waveforms,
    fig36_wavemap_steps,
    fig38_rf_map,
)


#: Every committed figure and the function that writes it. A PNG in FIGURE_DIR that is not a
#: key here has no generator, and the maintenance test fails on it.
FIGURES = {
    "fig01_addressing_laminar.png": fig01_addressing,
    "fig02_raster_psth.png": fig02_spikes_psth,
    "fig03_onset_fitting.png": fig03_onset,
    "fig04_psd_spectral_tilt.png": fig04_spectral_tilt,
    "fig05_complex_tfr_coi.png": fig05_complex_tfr,
    "fig06_aggregate_to_db.png": fig06_aggregate_db,
    "fig07_population_decoding.png": fig07_decoding,
    "fig08_permutation_null.png": fig08_permutation,
    "fig09_directed_connectivity.png": fig09_directed_connectivity,
    "fig10_artifact_repair.png": fig10_artifact_repair,
    "fig11_spectra_canonical_bands.png": fig11_spectra_bands,
    "fig12_coherence_zero_lag.png": fig12_coherence_zero_lag,
    "fig13_vflip_band_profiles.png": fig13_vflip_band_profiles,
    "fig14_causal_vs_gaussian_step.png": fig14_causal_vs_gaussian_step,
    "fig15_spike_phase_locking.png": fig15_spike_phase_locking,
    "fig16_cluster_permutation.png": fig16_cluster_permutation,
    "fig17_spectral_granger.png": fig17_spectral_granger,
    "fig18_psi_narrowband_trap.png": fig18_psi_narrowband_trap,
    "fig19_rdms_and_jrsa.png": fig19_rdms_and_jrsa,
    "fig20_bad_channels_and_trials.png": fig20_bad_channels_and_trials,
    "fig21_open_data_psth_db.png": fig21_open_data_psth_db,
    "fig24_statistics_groups_cluster.png": fig24_statistics_groups_cluster,
    "fig25_laminar_csd_flips.png": fig25_laminar_csd_flips,
    "fig26_ensembles_rdm_decoding.png": fig26_ensembles_rdm_decoding,
    "fig27_spiking_psth_onset.png": fig27_spiking_psth_onset,
    "fig28_lfp_spectral_wpli.png": fig28_lfp_spectral_wpli,
    "fig29_laminar_one_call.png": fig29_laminar_one_call,
    "fig30_unit_quality_waveforms.png": fig30_unit_quality_waveforms,
    "fig31_table_alignment.png": fig31_table_alignment,
    "fig32_interval_tables.png": fig32_interval_tables,
    "fig33_addressing_contacts.png": fig33_addressing_contacts,
    "fig34_end_to_end_synthetic.png": fig34_end_to_end_synthetic,
    "fig35_ragged_index_defect.png": fig35_ragged_index_defect,
    "fig36_wavemap_steps.png": fig36_wavemap_steps,
    "fig37_verify_written_nwb.png": fig37_verify_written_nwb,
    "fig38_rf_map.png": fig38_rf_map,
}


#: The figures that read a recorded file, and the file each reads. Every other figure is synthetic:
#: its data come from seeded draws in its own function.
REAL_DATA = {
    "fig21_open_data_psth_db.png": REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb",
}


def convert_figure(name):
    """Draw one figure in the light theme and convert it to Plotly.

    Returns the conversion, the seeds the figure drew with, from the calls the generator made, and the
    (count, unit) the figure records as its sample size."""
    import figure_interactive

    drawn = []
    samples = []
    apply_theme("light")
    ctx = FigureContext(
        theme="light",
        sink=lambda fig, _name: drawn.append(fig),
        samples=samples,
        jnwb=jnwb,
        inches_axes=_inches_axes,
    )
    FIGURES[name](ctx)
    if len(samples) != 1:
        raise AssertionError(f"{name} records {len(samples)} sample sizes; it must record one")
    converted = figure_interactive.convert(drawn[0])
    plt.close("all")
    return converted, sorted(set(ctx.seeds)), samples[0]


def registry_entry(name, converted, seeds, sample_size):
    import figure_registry

    source = REAL_DATA.get(name)
    return {
        "status": "real data" if source else "synthetic",
        "n": sample_size[0],
        "n_unit": sample_size[1],
        "height_px": converted.height_px,
        "seeds": seeds,
        "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest() if source else "synthetic",
        "code_sha256": figure_registry.code_sha256(HERE),
        "jnwb_version": jnwb.__version__,
        "unconvertible": converted.reasons,
    }


def interactive_run(args):
    """Write each figure's Plotly HTML, where every panel converts, and the registry from this run."""
    import figure_interactive
    import figure_registry

    entries = {}
    if figure_registry.REGISTRY.exists():
        entries = figure_registry.loads(figure_registry.REGISTRY.read_text(encoding="utf-8"))
    if args.interactive:
        args.interactive.mkdir(parents=True, exist_ok=True)
    for name in args.only:
        converted, seeds, sample_size = convert_figure(name)
        entries[name] = registry_entry(name, converted, seeds, sample_size)
        if converted.figure is None:
            print(f"  [NAMED] {name}: {'; '.join(converted.reasons)}")
            continue
        if args.interactive:
            target = args.interactive / (name[: -len(".png")] + ".html")
            target.write_bytes(figure_interactive.to_html(converted).encode("utf-8"))
        print(f"  [OK] {name}")
    if args.write_registry:
        figure_registry.REGISTRY.write_bytes(figure_registry.dumps(entries).encode("utf-8"))
        print(f"registry: {len(entries)} entries written to {figure_registry.REGISTRY}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", type=Path, default=FIGURE_DIR)
    parser.add_argument("--only", nargs="+", choices=sorted(FIGURES), default=sorted(FIGURES))
    parser.add_argument("--vis", action="store_true",
                        help="write the plotting page's sealed jnwb.vis example, and no figure")
    parser.add_argument("--quickstart", action="store_true",
                        help="write the 6-panel quickstart figure into examples/figures/ (or --out-dir)")
    parser.add_argument("--interactive", type=Path, metavar="DIR",
                        help="write each figure's Plotly HTML to DIR, where every panel converts")
    parser.add_argument("--write-registry", action="store_true",
                        help="write scripts/figures/figure_registry.toml from this run")
    args = parser.parse_args(argv)
    if args.interactive or args.write_registry:
        interactive_run(args)
        return
    if args.quickstart:
        import _figs_quickstart

        _figs_quickstart.main(args.out_dir if args.out_dir != FIGURE_DIR else None)
        return
    try:
        style.check_font()
    except style.FontMissing as exc:
        print(f"generate_figures: {exc}", file=sys.stderr)
        raise SystemExit(FONT_MISSING_EXIT)
    if args.vis:
        print(f"  [OK] {write_vis_example(args.out_dir.parent / 'vis')}")
        return
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        apply_theme(theme)
        ctx = FigureContext(theme=theme, out_dir=out_dir, jnwb=jnwb, inches_axes=_inches_axes)
        for name in args.only:
            FIGURES[name](ctx)
            plt.close("all")
            print(f"  [OK] {name.replace('.png', ctx.suffix)}")
    print(f"{len(args.only)} figure(s) in {len(THEMES)} themes written to {out_dir}")


if __name__ == "__main__":
    main()
