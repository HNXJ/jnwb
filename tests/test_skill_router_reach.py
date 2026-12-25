"""The root skill reaches every skill, and each skill describes itself once.

`skills/jnwb/SKILL.md` is the entry point: a skill it never names is reachable only by an
agent that already knows it exists. Each skill also carries its description twice, in the
SKILL.md frontmatter and in `agents/openai.yaml`, and a host reads whichever file it loads;
two texts for one description let the two hosts route differently. The router's routing table
is copied onto `docs/agents.md` for readers without a checkout, and the copy is held equal to it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

import jnwb

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts import stack_parse  # noqa: E402
from scripts.fact_graph._base import routed_operations as _routed_operations  # noqa: E402

SKILLS = Path(__file__).resolve().parents[1] / "skills"
ROUTER = SKILLS / "jnwb" / "SKILL.md"
DOCS_AGENTS = SKILLS.parent / "docs" / "agents.md"
ROUTING_HEADER = "| Task | Skill |"


def _skill_dirs() -> list[str]:
    names = sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))
    assert len(names) >= 8, f"only {len(names)} skills found under {SKILLS}"
    return names


def _skill_corpus(skill: str) -> str:
    """The whole skill text an agent reads: SKILL.md plus its references files."""
    base = SKILLS / skill
    parts = [(base / "SKILL.md").read_text(encoding="utf-8")]
    refdir = base / "references"
    if refdir.is_dir():
        parts += [p.read_text(encoding="utf-8") for p in sorted(refdir.glob("*.md"))]
    return "\n".join(parts)


def _routing_section(text: str) -> str:
    """The router's section 2, up to the next level-2 heading."""
    match = re.search(r"^## 2\. .*$", text, re.M)
    assert match, "the router has no section 2 to route from"
    return text[match.end():].split("\n## ", 1)[0]


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---"), f"{path} has no frontmatter"
    return yaml.safe_load(text.split("---", 2)[1])


def test_the_router_names_every_skill_in_its_routing_section() -> None:
    section = _routing_section(ROUTER.read_text(encoding="utf-8"))
    unreached = [s for s in _skill_dirs() if s != "jnwb" and f"`{s}`" not in section]
    assert not unreached, f"the router's routing section never names {unreached}"


def test_a_skill_named_only_outside_the_routing_section_is_unreached() -> None:
    """The section boundary is what makes the check above mean routing, not mention."""
    text = "## 1. Trigger\n`jnwb-demo` is mentioned here.\n## 2. Routing\n| a | `jnwb-x` |\n## 3. X\n"
    section = _routing_section(text)
    assert "`jnwb-x`" in section and "`jnwb-demo`" not in section


def test_each_operation_has_one_routing_row() -> None:
    """`raster_psth` had a row in both `jnwb-spiking` and `jnwb-figures`, saying different things."""
    owners: dict[str, list[str]] = {}
    for skill in _skill_dirs():
        for op in _routed_operations(_skill_corpus(skill)):
            owners.setdefault(op, []).append(skill)
    assert owners, "no routing row was found; this test checks nothing"
    shared = {op: skills for op, skills in owners.items() if len(skills) > 1}
    assert not shared, f"operations routed by more than one row: {shared}"


#: The rows `jnwb-paradigm` took from `jnwb-nwb-data`: experiment structure, timing and
#: conditions. `detect_trial_cycles` and `assign_subblock_quartiles` shared one row and moved as one.
PARADIGM_ROUTES = (
    "jnwb.assign_subblock_quartiles", "jnwb.detect_trial_cycles", "jnwb.epoch_continuous",
    "jnwb.EpochCollection", "jnwb.events", "jnwb.EventTable", "jnwb.resolve_interval_table",
)


def test_the_paradigm_rows_live_in_one_skill() -> None:
    """Each row `jnwb-paradigm` took is routed there once, and has left `jnwb-nwb-data`."""
    taken = _routed_operations(_skill_corpus("jnwb-paradigm"))
    assert sorted(taken) == sorted(PARADIGM_ROUTES), f"jnwb-paradigm routes {sorted(taken)}"
    left = set(_routed_operations(_skill_corpus("jnwb-nwb-data")))
    assert left, "no row of jnwb-nwb-data was read; the second check would pass on nothing"
    assert not left & set(PARADIGM_ROUTES), f"still routed by jnwb-nwb-data: {left & set(PARADIGM_ROUTES)}"


#: The rows `jnwb-qc` routes: the audits and the unit-quality classes and tiers from
#: `jnwb-nwb-data`, the plots from `jnwb-figures`, the unit-quality measures, and the result
#: records, which no skill routed before.
QC_ROUTES = (
    "jnwb.assign_quality_tier", "jnwb.assess_channel_quality", "jnwb.audit_electrodes", "jnwb.audit_units",
    "jnwb.cache_clear", "jnwb.cache_key", "jnwb.cache_load", "jnwb.cache_store",
    "jnwb.classify_unit_quality", "jnwb.enrich_units_dataframe", "jnwb.ExecutionRecord",
    "jnwb.get_snr_analysis", "jnwb.isi_cv", "jnwb.Lineage", "jnwb.presence_ratio",
    "jnwb.Provenance", "jnwb.refractory_contamination", "jnwb.Result",
    "jnwb.spatial_derivative_sharpness", "jnwb.visual_qc",
    "jnwb.visual_qc.compare_session_quality", "jnwb.visual_qc.plot_noise_vs_signal",
    "jnwb.visual_qc.plot_unit_quality_distribution", "jnwb.visual_qc.plot_unit_waveforms",
    "jnwb.waveform_features", "jnwb.waveform_flatness", "jnwb.waveform_snr",
    "jnwb.align_waveforms", "jnwb.normalize_waveforms", "jnwb.wavemap",
    "jnwb.wavemap_resolution_sweep", "jnwb.WaveMAPResult",
    "jnwb.modality_weights", "jnwb.physmap", "jnwb.PhysMAPResult", "jnwb.prepare_modality",
    "jnwb.waveform_halfwidth", "jnwb.repolarization_slope", "jnwb.waveform_spread",
    "jnwb.amplitude_cutoff", "jnwb.screen_units_against_labels", "jnwb.unit_waveforms",
)


def test_the_qc_rows_live_in_one_skill() -> None:
    """Each row `jnwb-qc` routes is there once, and has left the skills it came from."""
    taken = _routed_operations(_skill_corpus("jnwb-qc"))
    assert sorted(taken) == sorted(QC_ROUTES), f"jnwb-qc routes {sorted(taken)}"
    for source in ("jnwb-nwb-data", "jnwb-figures"):
        left = set(_routed_operations(_skill_corpus(source)))
        assert left, f"no row of {source} was read; the check would pass on nothing"
        assert not left & set(QC_ROUTES), f"still routed by {source}: {left & set(QC_ROUTES)}"
    for symbol in QC_ROUTES:
        root_name = symbol.removeprefix("jnwb.").split(".")[0]
        assert root_name in jnwb.__all__, f"{symbol} is not exported"


NWB_IO_ROUTES = (
    "jnwb.check_ragged_indices", "jnwb.check_waveform_blocks", "jnwb.compress_fp32",
    "jnwb.devour.from_arrays", "jnwb.devour.from_mat", "jnwb.devour.from_mne",
    "jnwb.jaxfne.agsdr_optimize", "jnwb.jaxfne.extract_lfp_target",
    "jnwb.jaxfne.extract_raster_target", "jnwb.jaxfne.fit_lfp_agsdr",
    "jnwb.jaxfne.fit_multimodal_agsdr", "jnwb.jaxfne.fit_raster_agsdr",
    "jnwb.jaxfne.make_jaxfne_simulator", "jnwb.jaxfne.read_simulation_view_nwb",
    "jnwb.jaxfne.score_lfp_fit", "jnwb.jaxfne.score_raster_fit",
    "jnwb.jaxfne.write_simulation_view_nwb",
    "jnwb.normalize_series_unit", "jnwb.nwb_fingerprint",
    "jnwb.repair_nwb", "jnwb.repair_ragged_index", "jnwb.transform_nwb",
    "jnwb.validate_nwb", "jnwb.verify_nwb", "jnwb.write_nwb",
)


def test_the_nwb_io_rows_live_in_one_skill() -> None:
    """Each row `jnwb-nwb-io` routes is there once, and has left `jnwb-nwb-data`."""
    taken = _routed_operations(_skill_corpus("jnwb-nwb-io"))
    assert sorted(taken) == sorted(NWB_IO_ROUTES), f"jnwb-nwb-io routes {sorted(taken)}"
    left = set(_routed_operations(_skill_corpus("jnwb-nwb-data")))
    assert left, "no row of jnwb-nwb-data was read; the check would pass on nothing"
    assert not left & set(NWB_IO_ROUTES), f"still routed by jnwb-nwb-data: {left & set(NWB_IO_ROUTES)}"
    for symbol in NWB_IO_ROUTES:
        root_name = symbol.removeprefix("jnwb.").split(".")[0]
        assert root_name in jnwb.__all__, f"{symbol} is not exported"


def test_the_row_parser_reads_every_call_a_bullet_routes() -> None:
    rows = (
        "- `jnwb.raster_psth(st, onsets, win_ms, bin_ms)`: Binned arrays.\n"
        "- `jnwb.audit_units(nwb)`, `jnwb.audit_electrodes(nwb)`: Two audits.\n"
        "- `jnwb.jrsa(x1, x2)`: Reverse of `jnwb.granger(X, Y)`.\n"
        "- plain bullet naming `jnwb.band_power(x)`\n"
    )
    assert _routed_operations(rows) == [
        "jnwb.raster_psth", "jnwb.audit_units", "jnwb.audit_electrodes", "jnwb.jrsa"]


def test_a_second_call_routed_in_two_skills_is_found() -> None:
    """The second call of a two-call bullet is a route: routed again elsewhere, it is shared."""
    first = "- `jnwb.audit_units(nwb)`, `jnwb.audit_electrodes(nwb)`: Two audits.\n"
    second = "- `jnwb.audit_electrodes(nwb)`: One audit.\n"
    assert set(_routed_operations(first)) & set(_routed_operations(second)) == {
        "jnwb.audit_electrodes"}


def _table_rows(text: str, header: str) -> list[str]:
    """The body rows of the first table whose header line is `header`, stripped."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == header), None)
    assert start is not None, f"no table headed {header!r}"
    rows = []
    for line in lines[start + 1:]:
        line = line.strip()
        if not line.startswith("|"):
            break
        if not re.fullmatch(r"\|(?:\s*:?-+:?\s*\|)+", line):
            rows.append(line)
    return rows


_COUNT_WORDS = r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d+"
_SKILL_COUNT = re.compile(rf"\b(?:{_COUNT_WORDS})\b(?= (?:[\w-]+ ){{0,2}}skills\b)", re.I)


def _stated_skill_counts(text: str) -> list[str]:
    """Every number written in front of "skills", with at most two words between them."""
    return _SKILL_COUNT.findall(text)


def test_the_docs_skill_table_is_the_routers_table() -> None:
    """`docs/agents.md` kept a second skill table that disagreed with the router's."""
    router = _table_rows(_routing_section(ROUTER.read_text(encoding="utf-8")), ROUTING_HEADER)
    docs = _table_rows(DOCS_AGENTS.read_text(encoding="utf-8"), ROUTING_HEADER)
    assert router, "the router's routing table has no rows"
    assert docs == router, "docs/agents.md's routing table differs from the router's"


def test_the_docs_page_names_every_skill_and_states_no_count() -> None:
    """`docs/agents.md` wrote the skill count in prose, a second copy of the directory listing."""
    page = DOCS_AGENTS.read_text(encoding="utf-8")
    named = sorted(set(re.findall(r"`(jnwb(?:-[\w-]+)?)`", page)) & set(_skill_dirs()))
    assert named == _skill_dirs(), f"docs/agents.md names only {named}"
    counted = _stated_skill_counts(page)
    assert not counted, f"docs/agents.md states a skill count: {counted}"


@pytest.mark.parametrize("text", ["Nine shipped skills", "nine domain skills", "9 skills",
                                  "nine shipped domain skills"])
def test_a_planted_skill_count_is_caught(text: str) -> None:
    assert _stated_skill_counts(f"The repository has {text} in it.")


def test_a_skill_table_row_changed_on_one_side_is_caught() -> None:
    table = f"{ROUTING_HEADER}\n|---|---|\n| Spike trains | `jnwb-spiking` |\n\nAfter.\n"
    assert _table_rows(table, ROUTING_HEADER) == ["| Spike trains | `jnwb-spiking` |"]
    changed = table.replace("Spike trains", "Spike trains and LFP")
    assert _table_rows(changed, ROUTING_HEADER) != _table_rows(table, ROUTING_HEADER)


@pytest.mark.parametrize("skill", _skill_dirs())
def test_openai_yaml_description_equals_the_skill_description(skill: str) -> None:
    md = _frontmatter(SKILLS / skill / "SKILL.md")["description"]
    host = yaml.safe_load(
        (SKILLS / skill / "agents" / "openai.yaml").read_text(encoding="utf-8")
    )["interface"]["description"]
    assert isinstance(md, str) and isinstance(host, str)
    assert host == md, f"{skill}: openai.yaml says {host!r}; SKILL.md says {md!r}"


#: The router's second table: one row for each task that needs several skills, naming them in the
#: order a chain runs them. It has its own header, so the routing table that `docs/agents.md`
#: copies is still the one `test_the_docs_skill_table_is_the_routers_table` compares.
COMPOSITE_HEADER = "| Multi-skill task | Skills, in order |"

#: Each task and the skill set it needs. A multi-skill task has to reach its whole set from one
#: row: a reader who takes the first of several rows that each name part of it gets part of it.
TASK_SKILL_SETS = {
    "plotting supplied arrays": {"jnwb-figures", "jnwb-qc"},
    "band comparison between conditions": {
        "jnwb-nwb-data", "jnwb-paradigm", "jnwb-lfp-spectral", "jnwb-statistics",
        "jnwb-figures", "jnwb-qc"},
    "spike trains": {"jnwb-spiking"},
    "bootstrap": {"jnwb-statistics"},
    "linear svm decoding": {"jnwb-population"},
    "directed coupling": {"jnwb-connectivity"},
    "plotly multi-panel figures": {"jnwb-landmark-viz"},
}


def _router_rows(text: str) -> list[str]:
    """The body rows of the router's routing table and, when it has one, its composite table."""
    section = _routing_section(text)
    rows = _table_rows(section, ROUTING_HEADER)
    if COMPOSITE_HEADER in section:
        rows += _table_rows(section, COMPOSITE_HEADER)
    return rows


def _task_skills(text: str, task: str) -> set[str]:
    """The skills named by the one router row whose task cell holds `task`."""
    hits = [row for row in _router_rows(text) if task in stack_parse.cells(row)[0].lower()]
    assert len(hits) == 1, f"{len(hits)} router rows route {task!r}; a task needs exactly one"
    return set(re.findall(r"`(jnwb(?:-[\w-]+)?)`", stack_parse.cells(hits[0])[1]))


def test_the_task_skill_sets_name_only_skills_that_exist() -> None:
    named = set().union(*TASK_SKILL_SETS.values())
    assert named <= set(_skill_dirs()), f"no skills/ directory for {named - set(_skill_dirs())}"


@pytest.mark.parametrize("task", sorted(TASK_SKILL_SETS))
def test_a_task_reaches_its_whole_skill_set_from_one_row(task: str) -> None:
    text = ROUTER.read_text(encoding="utf-8")
    assert _task_skills(text, task) == TASK_SKILL_SETS[task]


def test_a_task_split_over_two_rows_is_found() -> None:
    """Two rows that each name part of a task are an error, whichever of them the reader takes."""
    split = (
        "## 2. Routing\n"
        "| Task | Skill |\n|---|---|\n| Plotting supplied arrays | `jnwb-figures` |\n\n"
        "| Multi-skill task | Skills, in order |\n|---|---|\n"
        "| Plotting supplied arrays | `jnwb-figures`, `jnwb-qc` |\n\n## 3. X\n"
    )
    with pytest.raises(AssertionError, match="2 router rows"):
        _task_skills(split, "plotting supplied arrays")
    whole = split.replace("| Plotting supplied arrays | `jnwb-figures` |\n", "")
    assert _task_skills(whole, "plotting supplied arrays") == {"jnwb-figures", "jnwb-qc"}
