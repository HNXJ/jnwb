"""Mechanical checks for jnwb module disposition vs public exports."""
from __future__ import annotations

import ast
import re
import sys
import types
from pathlib import Path

import pytest

import jnwb

# Appended, not prepended: an installed copy must not be shadowed by the source tree.
if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[1]))  # needed: wheel run clears pythonpath

from tests._api_surface import MODULE_DISPOSITION, NON_PUBLIC_MODULES  # noqa: E402
from jnwb._lazy_exports import EXPORT_MODULES, SUBMODULES  # noqa: E402
from scripts import stack_parse  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
JNWB_DIR = REPO_ROOT / "jnwb"
MODULE_MAP_PAGE = REPO_ROOT / "docs" / "architecture.md"


def _discovered_module_keys() -> set[str]:
    keys: set[str] = set()
    for path in sorted(JNWB_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(JNWB_DIR)
        if rel.parts[0] == "mcp_server":
            if rel.name == "__init__.py":
                keys.add("mcp_server")
            continue
        stem = rel.with_suffix("").as_posix().replace("/", ".")
        if stem.endswith("__init__"):
            stem = stem[: -len("__init__")].rstrip(".") or "__init__"
        keys.add(stem)
    return keys


def test_every_active_module_is_classified():
    discovered = _discovered_module_keys()
    registered = set(MODULE_DISPOSITION)
    assert discovered == registered, (
        f"unclassified or stale registry entries: "
        f"discovered-only={sorted(discovered - registered)!r}, "
        f"registry-only={sorted(registered - discovered)!r}"
    )


def test_non_public_modules_are_not_exported():
    assert NON_PUBLIC_MODULES.isdisjoint(set(EXPORT_MODULES.values()))
    assert NON_PUBLIC_MODULES.isdisjoint(SUBMODULES)
    for name in ("nwb_io", "bilinear", "nam", "mcp_server"):
        assert name not in jnwb.__all__
        assert name not in EXPORT_MODULES



def test_lazy_export_modules_are_public():
    for module_name in set(EXPORT_MODULES.values()):
        assert MODULE_DISPOSITION.get(module_name) == "public", module_name


def test_the_disposition_registry_lives_under_tests():
    """The registry describes the package and only tests read it, so it sits in tests/."""
    assert not (JNWB_DIR / "_api_surface.py").exists()
    assert (REPO_ROOT / "tests" / "_api_surface.py").exists()


# --------------------------------------------------------------------------- module map


def _owner(name: str) -> str | None:
    """The jnwb module an exported name belongs to, or None for a plain constant.

    Resolved from the registries first, so a name behind an optional extra is never imported.
    """
    if name in SUBMODULES:
        return name
    if name in EXPORT_MODULES:
        return EXPORT_MODULES[name]
    obj = getattr(jnwb, name)
    if isinstance(obj, types.ModuleType):
        return obj.__name__.split(".", 1)[1]
    if isinstance(obj, type) or callable(obj):
        module = getattr(obj, "__module__", "") or ""
        if module.startswith("jnwb."):
            return module.split(".")[1]
    return None


def _api_module_anchors() -> set[str]:
    api_text = (MODULE_MAP_PAGE.parent / "api.md").read_text(encoding="utf-8")
    anchors = set(re.findall(r"^## Module: jnwb\.([A-Za-z_]\w*)$", api_text, re.M))
    assert {"spectral", "laminar"} <= anchors and len(anchors) >= 30, sorted(anchors)
    return anchors


def _parse_module_map_rows(text: str, api_modules: set[str]) -> dict[str, str]:
    heading = re.search(r"^## [^\n]*Module Map[^\n]*$", text, re.M)
    assert heading, f"{MODULE_MAP_PAGE.name} has no Module Map section"
    section = text[heading.end():]
    following = re.search(r"^## ", section, re.M)
    section = section[: following.start()] if following else section
    rows: dict[str, str] = {}
    for line in section.splitlines():
        if not line.startswith("| ["):
            continue
        cells = stack_parse.cells(line)
        assert len(cells) == 2, f"expected 2 columns in module-map row: {line!r}"
        match = re.fullmatch(
            r"\[`([A-Za-z_]\w*)`\]\(api\.md(?:#module-jnwb([A-Za-z_]\w*))?\)",
            cells[0].strip(),
        )
        assert match, f"unexpected module-map link cell: {cells[0]!r}"
        mod, anchor = match.group(1), match.group(2)
        if anchor is not None:
            assert anchor == mod, (
                f"module-map anchor {anchor!r} does not match row {mod!r}"
            )
        elif mod in api_modules:
            raise AssertionError(
                f"module-map row {mod!r} omits #module-jnwb{mod} though docs/api.md has its heading"
            )
        rows[mod] = cells[1].strip()
    return rows


def _module_map_rows() -> dict[str, str]:
    return _parse_module_map_rows(
        MODULE_MAP_PAGE.read_text(encoding="utf-8"),
        _api_module_anchors(),
    )


def test_module_map_rejects_omitted_api_anchor():
    sample = "## 7. Module Map\n\n| Module | Core Responsibility |\n|---|---|\n| [`spectral`](api.md) | Spectra |\n"
    with pytest.raises(AssertionError, match="omits #module-jnwbspectral"):
        _parse_module_map_rows(sample, {"spectral"})


def test_the_module_map_has_a_row_for_every_module_that_owns_an_export():
    """The map on the architecture page is the only per-module summary a reader gets.

    It once omitted the modules a reader calls first -- file discovery, event onsets, the
    NWB read -- together with the time-frequency, laminar and RDM operations, and nothing
    compared it with the package. A row whose symbols another module owns, or that are no
    longer exported, misroutes the reader the same way.
    """
    rows = _module_map_rows()
    owners = {name: _owner(name) for name in jnwb.__all__}
    owning = {module for module in owners.values() if module is not None}
    # Bypasses: a table that stops parsing, or an owner lookup that resolves nothing, would
    # leave both comparisons below vacuous.
    assert "spectral" in rows and len(rows) >= 10, sorted(rows)
    assert {"spectral", "nwb_inspect", "laminar"} <= owning, sorted(owning)

    missing = sorted(owning - set(rows))
    assert not missing, f"modules owning exports with no module-map row: {missing}"

    empty = sorted(module for module, desc in rows.items() if not desc)
    assert not empty, f"module-map rows with empty responsibility: {empty}"


# --------------------------------------------------------------------------- synthetic data


def _imported_modules(tree: ast.Module, package: list[str]) -> set[str]:
    """Every absolute module name `tree` imports, relative imports resolved against `package`."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - (node.level - 1)] if node.level else []
            stem = base + (node.module.split(".") if node.module else [])
            found.add(".".join(stem))
            # `from . import testing` names the module in the alias, not in `module`.
            found.update(".".join(stem + [alias.name]) for alias in node.names)
    return found


def _is_testing(module: str) -> bool:
    return module == "jnwb.testing" or module.startswith("jnwb.testing.")


def _synthetic_violations(package_dir: Path) -> list[str]:
    """Each module under `package_dir` outside `testing/` that imports `jnwb.testing`."""
    violations = []
    for path in sorted(package_dir.rglob("*.py")):
        rel = path.relative_to(package_dir)
        if "__pycache__" in rel.parts or rel.parts[0] == "testing":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found = sorted(m for m in _imported_modules(tree, ["jnwb", *rel.parts[:-1]])
                       if _is_testing(m))
        if found:
            violations.append(f"jnwb/{rel.as_posix()} imports {found}")
    return violations


def test_no_analysis_module_imports_the_synthetic_generators():
    """`docs/architecture.md` says synthetic signals live in `jnwb.testing`
    and are never presented as measurements. That holds only while no module outside
    `jnwb/testing/` can reach the generators: an analysis path that imports one can fill a
    gap in real data with a plausible synthetic value, and nothing downstream can tell.
    """
    # The detector on each import form, so a resolver that finds nothing cannot pass.
    def detected(source: str, package: list[str]) -> set[str]:
        return {m for m in _imported_modules(ast.parse(source), package) if _is_testing(m)}

    assert detected("import jnwb.testing.synth", ["jnwb"]) == {"jnwb.testing.synth"}
    assert "jnwb.testing" in detected("from jnwb.testing import nwb_fixtures", ["jnwb"])
    assert "jnwb.testing" in detected("from . import testing", ["jnwb"])
    assert "jnwb.testing.synth" in detected("from .testing import synth", ["jnwb"])
    assert detected("def f():\n    from ..testing.synth import x\n", ["jnwb", "vis"])
    assert not detected("from .testing import x\nfrom . import spectral", ["jnwb", "vis"])

    assert "testing" not in jnwb.__all__
    violations = _synthetic_violations(JNWB_DIR)
    assert not violations, "\n".join(violations)


@pytest.mark.parametrize("source, flagged", [
    ("import jnwb.testing.synth\n", True),
    ("from jnwb.testing import nwb_fixtures\n", True),
    ("def f():\n    from ..testing.synth import x\n", True),
    ("import numpy as np\nfrom jnwb import spectral\n", False),
], ids=["import", "from-import", "relative-from-a-subpackage", "clean"])
def test_each_import_form_of_the_generators_is_flagged_in_a_planted_module(tmp_path, source, flagged):
    """Each import form the static walk resolves, planted in an analysis module. The walk does
    not see `importlib.import_module` or `__import__`; a fresh interpreter covers those in
    `tests/test_mcp_server.py`."""
    module = tmp_path / "jnwb" / "analysis" / "planted.py"
    module.parent.mkdir(parents=True)
    module.write_text(source, encoding="utf-8")
    found = _synthetic_violations(tmp_path / "jnwb")
    if flagged:
        assert len(found) == 1 and "analysis/planted.py" in found[0], found
    else:
        assert found == []


def test_the_scan_reports_a_planted_generator_import(tmp_path):
    """A scan that finds nothing cannot pass on its own word: a planted module that reaches
    the generators from an analysis path must be reported, and a clean neighbour must not."""
    package = tmp_path / "jnwb"
    (package / "testing").mkdir(parents=True)
    (package / "testing" / "synth.py").write_text("X = 1\n", encoding="utf-8")
    (package / "sub").mkdir()
    (package / "clean.py").write_text("from . import spectral\n", encoding="utf-8")
    (package / "sub" / "leak.py").write_text(
        "def f():\n    from ..testing.synth import X\n", encoding="utf-8"
    )
    violations = _synthetic_violations(package)
    assert len(violations) == 1, violations
    assert violations[0].startswith("jnwb/sub/leak.py imports ['jnwb.testing.synth'"), violations


class TestIntegration021:

    def test_all_five_primitives_exported_at_top_level(self):
        """Verify export and availability of all new 0.2.1 symbols."""
        expected_symbols = [
            "aperiodic_fit",
            "AperiodicFitResult",
            "relative_power",
            "exact_sign_flip",
            "mann_whitney_p_floor",
            "clopper_pearson",
            "stream_npz_array",
            "probe_geometry",
            "ProbeGeometry",
        ]
        for sym in expected_symbols:
            assert sym in jnwb.__all__, f"{sym} missing from jnwb.__all__"
            assert hasattr(jnwb, sym), f"{sym} missing from jnwb module namespace"
