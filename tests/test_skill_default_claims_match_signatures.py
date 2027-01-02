"""Every default a skill states in prose is checked against the live signature.

Routing rows are bound to `inspect.signature`, but a default quoted in a skill's prose sat
outside that check -- `max_trial_fraction` (0.5), which bounds how much `repair_lfp_trials` may
alter, among them. A prose default goes stale without failing anything.

`CLAIMS` ties each sentence to the parameter it describes, and any mention of a default that no
row covers fails, so a new claim cannot land unchecked.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import jnwb
import pytest

pytestmark = pytest.mark.docs_contract

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def _skill_corpus(skill: str) -> str:
    """The whole skill text an agent reads: SKILL.md plus its references files."""
    base = SKILLS / skill
    parts = [(base / "SKILL.md").read_text(encoding="utf-8")]
    refdir = base / "references"
    if refdir.is_dir():
        parts += [p.read_text(encoding="utf-8") for p in sorted(refdir.glob("*.md"))]
    return "\n".join(parts)
NO_DEFAULT = inspect.Parameter.empty
S = jnwb.StatisticalAnalysis

#: (skill, phrase in its SKILL.md, callable, parameter, stated default). A callable of None
#: marks a claim about the whole surface, checked by `_n_jobs_is_one_everywhere`.
CLAIMS = [
    ("jnwb-qc", "48 samples at 30 kHz by default", jnwb.align_waveforms, "pre_s", 0.0004),
    ("jnwb-connectivity", "the default is not the lag search", jnwb.cross_modal_comparison,
     "bin_ms", None),
    ("jnwb-lfp-spectral", "`normalize` defaults to **True**", jnwb.band_power, "normalize", True),
    ("jnwb-lfp-spectral", "`how` is keyword-only and has no default", jnwb.aggregate_to_db,
     "how", NO_DEFAULT),
    ("jnwb-lfp-spectral", "`max_trial_fraction` argument (default 0.5)", jnwb.repair_lfp_trials,
     "max_trial_fraction", 0.5),
    ("jnwb-laminar", "`orientation` has no default", jnwb.zflip, "orientation",
     NO_DEFAULT),
    ("jnwb-laminar", "(`layer4_thickness_mm`, default vflip2's)", jnwb.xflip,
     "layer4_thickness_mm", None),
    ("jnwb-lfp-spectral", "`robust` defaults to False", jnwb.aperiodic_fit, "robust", False),
    ("jnwb-lfp-spectral", "With `amp_bw_hz=None` (default)", jnwb.comodulogram, "amp_bw_hz", None),
    ("jnwb-lfp-spectral", "default `0` skips surrogates", jnwb.comodulogram, "n_surrogates", 0),
    ("jnwb-lfp-spectral", "`metric=\"chebyshev\", max_z_distance=0.5` default", jnwb.stratify_trials_by_power, "metric", "chebyshev"),
    ("jnwb-lfp-spectral", "`metric=\"chebyshev\", max_z_distance=0.5` default", jnwb.stratify_trials_by_power, "max_z_distance", 0.5),
    ("jnwb-nwb-data", "(default column `codes`)", jnwb.events, "code_column", "codes"),
    ("jnwb-nwb-data", "(default column `codes`)", jnwb.event_onsets, "code_column", "codes"),
    ("jnwb-qc", "neither has a default or a published value", jnwb.waveform_flatness,
     "threshold", NO_DEFAULT),
    ("jnwb-qc", "neither has a default or a published value", jnwb.spatial_derivative_sharpness,
     "threshold", NO_DEFAULT),
    ("jnwb-population", "`n_splits` has no default", jnwb.nested_cv_linear_svm, "n_splits",
     NO_DEFAULT),
    ("jnwb-statistics", "the default runs two and spends two", S.exploratory_compare, "test",
     "both"),
    ("jnwb-statistics", "for the default `\"two-sided\"`", jnwb.shuffle_pvalue_paired,
     "alternative", "two-sided"),
    ("jnwb-statistics", "By default it performs two tests", S.exploratory_compare, "test", "both"),
    ("jnwb", "The default is 1 everywhere", None, "n_jobs", 1),
    ("jnwb-spiking", "`bin_ms` sets the timescale and has no default",
     jnwb.spike_count_correlation, "bin_ms", NO_DEFAULT),
    ("jnwb-spiking", "`min_trials` has no default", jnwb.noise_correlation, "min_trials",
     NO_DEFAULT),
    ("jnwb-spiking", "(`summary` has no default)", jnwb.fano_factor, "summary", NO_DEFAULT),
    ("jnwb-spiking", '`nan_policy` is `"propagate"` (default;', jnwb.gaussian_smooth_rate,
     "nan_policy", "propagate"),
    ("jnwb-spiking", "All three set what a burst is and have no default",
     jnwb.network_burst_index, "bin_ms", NO_DEFAULT),
    ("jnwb-spiking", "All three set what a burst is and have no default",
     jnwb.network_burst_index, "threshold_hz", NO_DEFAULT),
    ("jnwb-spiking", "All three set what a burst is and have no default",
     jnwb.network_burst_index, "min_duration_ms", NO_DEFAULT),
    ("jnwb-laminar", 'Defaults (`edge_policy="interior"`, `baseline_mode="per_contact"`, `onset_earliest_ms=10.0`)',
     jnwb.evoked_csd_sink, "edge_policy", "interior"),
    ("jnwb-laminar", 'Defaults (`edge_policy="interior"`, `baseline_mode="per_contact"`, `onset_earliest_ms=10.0`)',
     jnwb.evoked_csd_sink, "baseline_mode", "per_contact"),
    ("jnwb-laminar", 'Defaults (`edge_policy="interior"`, `baseline_mode="per_contact"`, `onset_earliest_ms=10.0`)',
     jnwb.evoked_csd_sink, "onset_earliest_ms", 10.0),
    ("jnwb-laminar", "geometry-conditioned `omega_cut` by default",
     jnwb.vflip_gi, "omega_cut", "geometry"),
    ("jnwb-laminar", "geometry-conditioned `omega_cut` by default",
     jnwb.vflip_gi_from_lfp, "omega_cut", "geometry"),
    ("jnwb-laminar", 'Default `null_method="permutation"`',
     jnwb.vflip_aperiodic_gi, "null_method", "permutation"),
    ("jnwb-laminar", 'Default `null_method="permutation"`',
     jnwb.vflip_aperiodic_gi_from_lfp, "null_method", "permutation"),
    ("jnwb-nwb-io", "above `10.0` V by default and fails above `max_plausible_volts` when set",
     jnwb.validate_nwb, "max_plausible_volts", None),
    ("jnwb-connectivity", 'default `normalization="generalized"`',
     jnwb.partial_directed_coherence, "normalization", "generalized"),
    ("jnwb-lfp-spectral", "narrow default flanks", jnwb.ssd, "noise_band_hz", None),
]

_MENTION = re.compile(r"\bdefaults?\b|\bby default\b", re.IGNORECASE)


def _holds(fn, param: str, expected) -> bool:
    default = inspect.signature(fn).parameters[param].default
    if expected is NO_DEFAULT:
        return default is NO_DEFAULT
    return default is not NO_DEFAULT and default == expected


def _n_jobs_is_one_everywhere() -> bool:
    defaults = []
    for name in jnwb.__all__:
        if name == "ExecutionRecord":  # a record of the count a run used, not an operation
            continue
        obj = getattr(jnwb, name)
        members = [getattr(obj, m) for m in dir(obj) if not m.startswith("_")] if inspect.isclass(
            obj
        ) else []
        for target in [obj, *members]:
            try:
                parameters = inspect.signature(target).parameters
            except (TypeError, ValueError):
                continue
            if "n_jobs" in parameters:
                defaults.append(parameters["n_jobs"].default)
    return len(defaults) >= 3 and all(d == 1 for d in defaults)


def _uncovered(text: str, phrases: list[str]) -> list[str]:
    """Lines holding a mention of a default that no registered phrase accounts for.

    Mention by mention, not line by line: each registered phrase is removed from the line and
    whatever mention remains is uncovered. Exempting the whole line once any phrase was on it
    let a second, false default ride on a registered one, and skill paragraphs are single
    lines.
    """
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        rest = line.replace("default_rng", "")
        for phrase in phrases:
            rest = rest.replace(phrase, "")
        if _MENTION.search(rest):
            out.append(f"{n}: {line.strip()[:120]}")
    return out


def test_every_default_a_skill_states_is_the_signature_default():
    wrong, phrases = [], {}
    for skill, phrase, fn, param, expected in CLAIMS:
        phrases.setdefault(skill, []).append(phrase)
        if phrase not in _skill_corpus(skill):
            wrong.append(f"{skill} no longer says {phrase!r}; update its CLAIMS row")
        elif not (_n_jobs_is_one_everywhere() if fn is None else _holds(fn, param, expected)):
            wrong.append(f"{skill}: {phrase!r} disagrees with the signature of {param}")
    for skill_dir in sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").is_file()):
        found = _uncovered(_skill_corpus(skill_dir.name), phrases.get(skill_dir.name, []))
        wrong += [f"{skill_dir.name}:{f} has no CLAIMS row" for f in found]
    assert not wrong, wrong


def test_the_check_fails_on_a_wrong_or_unregistered_default():
    def repair(x, max_trial_fraction=0.4, *, how):
        return x

    assert not _holds(repair, "max_trial_fraction", 0.5)
    assert not _holds(repair, "x", None), "a required parameter has no default"
    assert _holds(repair, "how", NO_DEFAULT)
    assert _uncovered("`order` defaults to 5.\nrng = np.random.default_rng(0)\n", []) == [
        "1: `order` defaults to 5."
    ]
    registered = "`normalize` defaults to **True**"
    line = f"{registered}, and `freq_range` defaults to (4.0, 8.0)."
    assert _uncovered(line, [registered]) == [f"1: {line}"], (
        "a false default on the same line as a registered one was exempted with it"
    )
    assert _uncovered(f"{registered}.", [registered]) == []
