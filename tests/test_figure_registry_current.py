"""The figure registry is the generator's record of each figure, and it is current.

Each entry carries the hash of the code and the jnwb version of the run that wrote it, and the
panels the interactive converter cannot draw. This test draws every figure and holds each of those
to the live code, so a stale registry, or a panel the converter cannot draw that is not listed,
fails. The version is the one that rendered the figure: a version bump leaves it, and the release
gate requires the released version.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

import jnwb

REPO_ROOT = Path(__file__).resolve().parents[1]
FIGURE_SCRIPTS = REPO_ROOT / "scripts" / "figures"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, FIGURE_SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


registry = _load("figure_registry")
ENTRIES = registry.loads(registry.REGISTRY.read_text(encoding="utf-8"))
generator = _load("generate_figures")


def test_the_registry_has_one_entry_per_figure():
    assert sorted(ENTRIES) == sorted(generator.FIGURES), "registry and FIGURES disagree"


def _release(version: str) -> tuple:
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    assert match, f"{version!r} has no release number"
    return tuple(int(part) for part in match.groups())


def test_the_registry_is_current_with_the_code_and_not_ahead_of_the_jnwb_version():
    assert ENTRIES, "the registry is empty"
    for name, entry in ENTRIES.items():
        assert entry["code_sha256"] == registry.code_sha256(), f"{name} is stale: rerun the generator"
        assert _release(entry["jnwb_version"]) <= _release(jnwb.__version__), (
            f"{name} names jnwb {entry['jnwb_version']}, later than the live {jnwb.__version__}")


@pytest.mark.parametrize("rendered, live, accepted", [
    ("0.2.15", "0.2.16", True), ("0.2.16", "0.2.16", True), ("0.2.17", "0.2.16", False),
    ("0.2.9", "0.2.10", True), ("0.10.0", "0.9.9", False)])
def test_a_rendered_version_is_accepted_up_to_the_live_one(rendered, live, accepted):
    assert (_release(rendered) <= _release(live)) is accepted


@pytest.mark.parametrize("name", sorted(ENTRIES))
def test_the_named_panels_and_the_sample_are_the_live_ones(name):
    converted, _, sample_size = generator.convert_figure(name)
    assert converted.reasons == ENTRIES[name]["unconvertible"], (
        f"{name}: the converter now reports {converted.reasons}; list them with --write-registry")
    assert sample_size == (ENTRIES[name]["n"], ENTRIES[name]["n_unit"]), (
        f"{name}: the figure now records {sample_size}; rerun the generator with --write-registry")


def _entry(n: int, unit: str) -> dict:
    return {"status": "synthetic", "n": n, "n_unit": unit, "seeds": [], "input_sha256": "synthetic",
            "jnwb_version": "0.0.0"}


@pytest.mark.parametrize("n, unit, shown", [
    (1, "signals", "N = 1 signal"), (2, "signals", "N = 2 signals"), (1, "data", "N = 1 data"),
    (1, "series", "N = 1 series"), (3, "data", "N = 3 data")])
def test_the_state_line_reads_the_singular_from_the_table(n, unit, shown):
    """f15: the singular was the plural minus its last letter, so one `data` read `dat`."""
    assert f"| {shown} |" in registry.state_line(_entry(n, unit))


def test_every_registered_unit_names_its_singular():
    units = {entry["n_unit"] for entry in ENTRIES.values()}
    assert units and units <= set(registry.SINGULAR), units - set(registry.SINGULAR)
