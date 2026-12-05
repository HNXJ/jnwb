r"""The Type column of docs/api.md must be true of the runtime object; gate 9 cannot check it.

Gate 9 is two checks and neither constrains that column. `check_documented_api_matches_all`
matches `^\|\s*jnwb\.(NAME)\s*\|`, the first column only, and compares that set of names
against `jnwb.__all__`. `check_api_md_is_generated` regenerates the page and compares it to the
committed one, so it asserts that the page agrees with the generator, never that either agrees
with the runtime. A wrong answer produced inside the generator is a fixed point of gate 9: it
is written into both sides of the comparison, where it cancels.

Measured at 89e954a0 -- with `_object_type_name` returning the literal "BLINDSPOT" for every
export and the page regenerated from it, all 156 rows declared a type true of nothing and the
harness still reported `ALL HARNESS GATES PASSED. 16 of 16`.

The oracle is `scripts.harness_gate.api_member_kind`, and what matters is which module it is
*not* imported from: `scripts.generate_api_md`. Importing the generator's own classifier would
rebuild that fixed point. It lived in this file until the gate half landed; it moved to
`harness_gate.py` so that gate 18 and these tests share one definition rather than two that can
drift, and this file kept the assertions.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import inspect
import json.decoder
import os
import pathlib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator, List, Tuple

import pytest

import jnwb
from jnwb._lazy_exports import OPTIONAL_SUBMODULES

# No `sys.path.insert(0, REPO_ROOT)` here, deliberately. Prepending the checkout re-shadows the
# installed copy for the whole session, which is what
# `test_the_suite_can_qualify_an_installed_copy.py` fails the suite over. REPO_ROOT stays -- it
# locates the page on disk, which is a file lookup rather than an import path.
REPO_ROOT = Path(__file__).resolve().parents[1]

# `append`, for `scripts.` only. The wheel does not ship `scripts/`, so without this the module
# fails collection in the wheel-qualification leg -- where, in a full run, it would be masked by
# an earlier module's own append and the suite would look green.
# `tests/test_test_imports_survive_the_wheel_leg.py` is what refuses that.
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.harness_gate import API_MD_ROW, api_member_kind  # noqa: E402

API_MD = REPO_ROOT / "docs" / "api.md"

#: `| jnwb.NAME | type | cell |`. The cell group admits pipes of its own: 37 of the 156 cells
#: contain one, from a rendered union such as `-> str | None`. The `$` anchor is what makes the
#: closing pipe unambiguous -- measured, a non-greedy cell group parses all 156 rows
#: identically, so the anchor carries this and the greediness does not.
#: Now gate 18's, so the page is parsed one way by the gate and by these tests.
ROW = API_MD_ROW


def parsed_rows() -> List[Tuple[str, str, str]]:
    """Every reference row as (symbol, declared type, description cell)."""
    text = API_MD.read_text(encoding="utf-8")
    return [(m.group(1), m.group(2).strip(), m.group(3).strip()) for m in ROW.finditer(text)]


#: What the object is, asked of the object -- a property rather than a list of known constant
#: types. The defect this file pins existed because the generator asked
#: `isinstance(obj, (dict, tuple, frozenset, list))`: an enumeration has to be maintained, and
#: the one scalar constant in `__all__` was missing from it. Gate 18's, as of the move to `harness_gate.py`.
expected_kind = api_member_kind


def constant_rows() -> Iterator[Tuple[str, Any, str]]:
    for name, _declared, cell in parsed_rows():
        if name in OPTIONAL_SUBMODULES:
            # A submodule, so never a constant; importing it needs its optional extra.
            continue
        obj = getattr(jnwb, name)
        if expected_kind(obj) == "constant":
            yield name, obj, cell


class TestTheParseIsNotVacuous:
    """Every assertion below iterates parsed rows, so a parser matching nothing satisfies all
    of them while checking nothing. That is this repository's dominant failure shape, so the
    guard is a test rather than a comment."""

    def test_every_export_is_parsed_exactly_once(self):
        names = [name for name, _, _ in parsed_rows()]
        assert names, "the row regex matched nothing; every assertion below is vacuous"
        assert sorted(names) == sorted(jnwb.__all__), (
            f"{len(names)} rows parsed against {len(jnwb.__all__)} exports; "
            f"missing={sorted(set(jnwb.__all__) - set(names))}, "
            f"extra={sorted(set(names) - set(jnwb.__all__))}, "
            f"duplicated={sorted({n for n in names if names.count(n) > 1})}"
        )

    def test_every_type_cell_is_populated(self):
        blank = [name for name, declared, _ in parsed_rows() if not declared]
        assert blank == [], f"rows with an empty Type cell: {blank}"


class TestDeclaredTypeIsTrueOfTheRuntimeObject:
    def test_no_non_callable_export_is_typed_function(self):
        """`jnwb.SKILLS_URL` is a `str` built from `jnwb.__version__`. It was typed
        "function" and described by the `str` constructor signature, so the page told a
        reader to call a URL."""
        offenders = [
            f"jnwb.{name} is typed 'function' but callable() is False "
            f"(runtime type {type(getattr(jnwb, name)).__name__})"
            for name, declared, _ in parsed_rows()
            if declared == "function" and name not in OPTIONAL_SUBMODULES
            and not callable(getattr(jnwb, name))
        ]
        assert offenders == [], "; ".join(offenders)

    def test_no_callable_export_is_typed_constant(self):
        """The other direction, so a generator emitting one label for everything is caught."""
        offenders = [
            f"jnwb.{name} is typed 'constant' but is callable"
            for name, declared, _ in parsed_rows()
            if declared == "constant" and name not in OPTIONAL_SUBMODULES
            and callable(getattr(jnwb, name))
        ]
        assert offenders == [], "; ".join(offenders)

    def test_every_declared_type_agrees_with_the_object(self):
        """The biconditional over all four kinds. The two tests above each pass when the
        label is wrong in the direction the other covers."""
        offenders = []
        for name, declared, _ in parsed_rows():
            if name in OPTIONAL_SUBMODULES:
                continue
            obj = getattr(jnwb, name)
            expected = expected_kind(obj)
            if declared != expected:
                offenders.append(
                    f"jnwb.{name}: page says '{declared}', runtime says '{expected}' "
                    f"(type {type(obj).__name__})"
                )
        assert offenders == [], "; ".join(offenders)


class TestConstantRowsDescribeTheValueAndNotItsType:
    """`inspect.getdoc(value)` falls back to `type(value).__doc__`.

    Asking a constant for its docstring returns the builtin type's, which is true of `str` or
    `dict` and false of the constant. At 89e954a0 all five constants carried exactly that,
    with `inspect.getdoc(obj) == inspect.getdoc(type(obj))` holding for every one.
    """

    def test_at_least_one_constant_is_exercised(self):
        """Guard: the tests below iterate a filtered subset, which an empty filter satisfies."""
        assert list(constant_rows()), "no constant rows found; the tests below are vacuous"

    def test_no_constant_row_carries_its_builtin_types_docstring(self):
        offenders = []
        for name, obj, cell in constant_rows():
            type_doc = inspect.getdoc(type(obj)) or ""
            if not type_doc:
                continue
            first = type_doc.strip().split("\n\n")[0].replace("\n", " ").strip()
            if first and first in cell:
                offenders.append(
                    f"jnwb.{name} is described by {type(obj).__name__}'s own docstring "
                    f"({first[:50]!r}...), which describes the type and not the value"
                )
        assert offenders == [], "; ".join(offenders)

    def test_every_constant_row_names_its_runtime_type(self):
        """`in` rather than `==`, so the cell may be elaborated later; what is forbidden is an
        empty cell or the wrong type."""
        offenders = [
            f"jnwb.{name}: cell {cell!r} does not name its runtime type "
            f"{type(obj).__qualname__!r}"
            for name, obj, cell in constant_rows()
            if type(obj).__qualname__ not in cell
        ]
        assert offenders == [], "; ".join(offenders)

    def test_no_constant_row_reproduces_the_constants_value(self):
        """`SKILLS_URL` interpolates `jnwb.__version__`. This page regenerates on demand, so a
        rendered value would freeze one release's version into a committed file."""
        offenders = [
            f"jnwb.{name}: the page reproduces the constant's value, which will go stale"
            for name, obj, cell in constant_rows()
            if isinstance(obj, str) and obj and obj in cell
        ]
        assert offenders == [], "; ".join(offenders)


class TestSignatureCellsCarryParameterKinds:
    """A keyword-only parameter rendered without its `*` reads as positional, and a call the
    page shows as valid raises. The gate parses the markers back out of the cell, so it fails
    when the generator drops them even though page and generator still agree."""

    def test_the_parser_reads_every_marker(self):
        from scripts.harness_gate import api_md_parameter_kinds

        assert api_md_parameter_kinds(
            "(a, /, b, *, c: Tuple[int, int] = (1, 2), d: str = 'x,y') -> None<br>*doc*"
        ) == [("a", "positional_only"), ("b", "positional_or_keyword"),
              ("c", "keyword_only"), ("d", "keyword_only")]
        assert api_md_parameter_kinds("(*args, k=1, **kwargs)") == [
            ("args", "var_positional"), ("k", "keyword_only"), ("kwargs", "var_keyword")]
        assert api_md_parameter_kinds("*A class docstring.*") is None
        assert api_md_parameter_kinds("`(a, *, b: str | None = None) -> int`<br>*doc*") == [
            ("a", "positional_or_keyword"), ("b", "keyword_only")]

    def test_the_rendered_page_keeps_every_signature_intact(self):
        """What a reader sees is the HTML, not the Markdown. A bare `*` opened `<em>` and
        swallowed the marker, and the `|` of `str | None` ended the cell, cutting the rest of
        the signature off; a code span keeps both literal."""
        markdown = pytest.importorskip("markdown")
        html = markdown.markdown(API_MD.read_text(encoding="utf-8"), extensions=["tables"])
        cells = {
            m.group(1): m.group(2)
            for m in re.finditer(r"<tr>\s*<td>(jnwb\.\w+)</td>\s*<td>function</td>\s*"
                                 r"<td>(.*?)</td>\s*</tr>", html, re.S)
        }
        assert len(cells) >= 100, f"only {len(cells)} function rows rendered; the parse broke"
        emphasised, uncoded, cut = [], [], []
        signed = 0
        for name, cell in cells.items():
            short = name.removeprefix("jnwb.")
            if short in OPTIONAL_SUBMODULES:
                continue
            obj = getattr(jnwb, short)
            try:
                parameters = inspect.signature(obj).parameters.values()
            except ValueError:
                continue  # rendered as a description, not a signature
            signed += 1
            signature = cell.split("<br")[0].rstrip()
            if "<em>" in signature:
                emphasised.append(name)
            if not (signature.startswith("<code>(") and signature.endswith("</code>")):
                uncoded.append(name)
            if any(param.name not in signature for param in parameters):
                cut.append(name)
        assert signed >= 100, f"only {signed} rows carry a signature; the sweep is wrong"
        assert emphasised == [], f"<em> opens inside the signature of {emphasised}"
        assert uncoded == [], f"the signature of {uncoded} is not one code span"
        assert cut == [], f"the rendered signature of {cut} lost parameters"

    def test_some_export_has_a_keyword_only_parameter(self):
        """Guard: without one, the page could drop every `*` and the comparison stay vacuous."""
        assert inspect.Parameter.KEYWORD_ONLY in _export_kinds()

    def test_the_gate_fails_when_a_keyword_only_marker_is_dropped(self, tmp_path):
        from scripts.harness_gate import check_api_md_member_types

        text = API_MD.read_text(encoding="utf-8")
        assert check_api_md_member_types(REPO_ROOT) == []
        seeded = re.sub(r"(\| jnwb\.\w+ \| function \| `\([^|`]*?), \*, ", r"\1, ", text, count=1)
        assert seeded != text, "no row with a `*` marker was found to seed"
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "api.md").write_text(seeded, encoding="utf-8")
        violations = check_api_md_member_types(tmp_path)
        assert len(violations) == 1 and violations[0].startswith("API_KIND"), violations


def _signature_parameters(obj):
    try:
        return list(inspect.signature(obj).parameters.values())
    except ValueError:
        return []


def _export_kinds() -> set:
    """Every parameter kind used by a public callable.

    An optional submodule is a module, so it is never one of them, and is not imported
    to find out.
    """
    return {
        p.kind for name in jnwb.__all__
        if name not in OPTIONAL_SUBMODULES
        and callable(obj := getattr(jnwb, name, None)) and not inspect.isclass(obj)
        for p in _signature_parameters(obj)
    }


def test_the_sweeps_pass_without_the_vis_extra():
    """With Plotly unimportable, `jnwb.vis` is skipped instead of resolved."""
    import subprocess

    root = str(REPO_ROOT)
    script = (
        "import sys\n"
        f"sys.path.append({root!r})\n"  # needed: child process has no pythonpath
        "sys.modules['plotly'] = None\n"
        "from tests.test_api_md_member_types import _export_kinds, constant_rows\n"
        "import inspect\n"
        "assert inspect.Parameter.KEYWORD_ONLY in _export_kinds()\n"
        "assert isinstance(list(constant_rows()), list)\n"
        "print('SWEEP_OK')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=root,
    )
    assert result.returncode == 0, result.stderr
    assert "SWEEP_OK" in result.stdout, result.stdout


"""`docs/api.md` lists the experimental submodules apart, with no stability promise."""


# `scripts/` is not in the wheel; `append`, so the installed package is not shadowed.
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath



from scripts.generate_api_md import EXPERIMENTAL_SUBMODULES, generate_api_markdown  # noqa: E402




def test_the_experimental_submodules_stay_outside_all():
    assert EXPERIMENTAL_SUBMODULES == ("bilinear", "nam")
    assert not set(EXPERIMENTAL_SUBMODULES) & set(jnwb.__all__)




def test_the_page_lists_them_after_the_public_surface_with_no_stability_promise():
    text = generate_api_markdown(REPO_ROOT)
    head, sep, section = text.partition("## Experimental")
    assert sep, "the page has no Experimental section"
    assert "no stability promise" in section
    for name in EXPERIMENTAL_SUBMODULES:
        assert f"| `jnwb.{name}` | module |" in section
        assert f"jnwb.{name} |" not in head


"""docs/api.md must render the same bytes on every interpreter in the CI matrix.

Six legs run `python scripts/generate_api_md.py --check` against one committed file, so a
generator whose output depends on the interpreter can be green on at most one of them. It
was green on none: CPython 3.13 split `pathlib` into a package, making
`pathlib.Path.__module__` read `pathlib._local` there and `pathlib` on 3.12 and 3.14, and
three signature cells rendered `pathlib._local.Path`. Both 3.13 legs failed; 3.12 and 3.14
passed on both operating systems, which is what identified the interpreter rather than the
OS as the variable.

The invariant under test is not "3.13 agrees with the committed file" -- that would be
satisfied by regenerating on 3.13 and turning the other four legs red. It is that the
rendered module path of a class does not depend on which interpreter rendered it.
"""



# `scripts/` is excluded from the wheel, and the leg that qualifies the built artifact runs this
# suite from outside the checkout, so nothing puts the repository on `sys.path` there. A
# module-scope `from scripts...` raises ModuleNotFoundError -- a collection *error*, which pytest
# reports as `Interrupted` and which can take unrelated modules down with it.
# `append`, never `insert(0, ...)`: prepending the checkout re-shadows the installed package for
# the whole session, which tests/test_the_suite_can_qualify_an_installed_copy.py forbids -- and
# this module's whole subject is which copy an interpreter resolves, so the shadow would have
# been measuring the checkout while claiming to measure the wheel.
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath



from scripts.generate_api_md import (  # noqa: E402
    _canonical_type_name,
    _format_annotation,
)



MATRIX = ("3.12", "3.13", "3.14")




class TestPrivateSubmoduleCollapse:
    """Unit-level proof of the mechanism, on whatever interpreter is running."""

    def test_private_stdlib_submodule_collapses_when_parent_reexports(self):
        """Fails pristine on every interpreter, so no CI leg can miss the regression.

        ``concurrent.futures.Future.__module__`` is ``concurrent.futures._base`` on 3.12,
        3.13 and 3.14 alike, and the package re-exports it. Anchoring the discriminator
        here rather than on ``pathlib`` means the test does not depend on running under
        the one interpreter that happens to expose the defect.
        """
        assert _format_annotation(concurrent.futures.Future) == "concurrent.futures.Future"

    def test_public_submodule_is_left_alone(self):
        """Only a private (underscore-led) segment is collapsed.

        ``json.decoder`` is a documented public submodule; collapsing it would lose the
        module a reader needs to import from.
        """
        assert _format_annotation(json.decoder.JSONDecoder) == "json.decoder.JSONDecoder"

    def test_a_name_the_parent_does_not_reexport_is_kept(self):
        """The collapse never invents a name that does not resolve.

        ``pathlib`` does not export a ``PurePosixPath`` sourced from a module called
        ``pathlib._nonexistent``, so the private path must survive unchanged rather than
        being shortened to a ``pathlib.Nope`` that no reader could import.
        """
        assert _canonical_type_name("pathlib._nonexistent", "Nope") == "pathlib._nonexistent.Nope"

    def test_third_party_module_paths_are_untouched(self):
        """Dependency internals vary with the dependency version, not the interpreter.

        numpy's private module path is stable across the matrix and is deliberately out of
        scope, so this asserts the normalisation did not widen into it.
        """
        import numpy as np

        assert _format_annotation(np.random.Generator) == "numpy.random._generator.Generator"

    def test_pathlib_path_renders_without_a_private_submodule(self):
        """The defect itself. Fails pristine under 3.13; a guard under 3.12 and 3.14."""
        assert _format_annotation(pathlib.Path) == "pathlib.Path"
        assert "_local" not in generate_api_markdown(REPO_ROOT)




def _matrix_interpreters() -> dict[str, str]:
    """Locate a dependency-equipped interpreter for each matrix version, if present.

    ``JNWB_MATRIX_PYTHONS`` (os.pathsep-separated interpreter paths) is honoured first.
    Without it this discovers only what the machine happens to have installed with the
    dependencies present, which on a developer box is typically not the interpreter that
    exposes an interpreter-dependent defect -- so the comparison can silently narrow to a
    pair that already agrees and pass for the wrong reason.
    """
    found: dict[str, str] = {}
    override = [p for p in os.environ.get("JNWB_MATRIX_PYTHONS", "").split(os.pathsep) if p]
    for version in MATRIX:
        candidates = []
        for path in override:
            probe = subprocess.run(
                [path, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                cwd=REPO_ROOT, capture_output=True, text=True,
            )
            if probe.returncode == 0 and probe.stdout.strip() == version:
                candidates.append(path)
        if f"{sys.version_info.major}.{sys.version_info.minor}" == version:
            candidates.append(sys.executable)
        launcher = shutil.which("py")
        if launcher:
            candidates.append(f"{launcher}|-{version}")
        uv = shutil.which("uv")
        if uv:
            probe = subprocess.run(
                [uv, "python", "find", version],
                cwd=REPO_ROOT, capture_output=True, text=True,
            )
            if probe.returncode == 0 and probe.stdout.strip():
                candidates.append(probe.stdout.strip())
        for candidate in candidates:
            argv = candidate.split("|")
            check = subprocess.run(
                [*argv, "-c", "import numpy, pandas, jnwb"],
                cwd=REPO_ROOT, capture_output=True, text=True,
            )
            if check.returncode == 0:
                found[version] = candidate
                break
    return found




class TestAcrossTheMatrix:
    """End-to-end: the committed page is what every available interpreter generates."""

    def test_generated_bytes_are_identical_across_available_interpreters(self):
        interpreters = _matrix_interpreters()
        if len(interpreters) < 2:
            pytest.skip(
                "need two dependency-equipped matrix interpreters to compare; "
                f"found {sorted(interpreters)}"
            )
        committed = (REPO_ROOT / "docs" / "api.md").read_bytes()
        digests = {}
        for version, candidate in sorted(interpreters.items()):
            res = subprocess.run(
                [*candidate.split("|"), "scripts/generate_api_md.py", "--check"],
                cwd=REPO_ROOT, capture_output=True, text=True,
            )
            digests[version] = (res.returncode, res.stdout.strip())
        failed = {v: d for v, d in digests.items() if d[0] != 0}
        assert not failed, (
            "docs/api.md is not what every interpreter generates; "
            f"committed sha256={hashlib.sha256(committed).hexdigest()} results={digests}"
        )

    def test_committed_page_has_lf_endings_in_bytes(self):
        """A text-mode rewrite of a generated file reintroduces CRLF invisibly.

        ``--check`` compares ``read_text`` output, which normalises endings, so it cannot
        see this; only a byte-level assertion can.
        """
        raw = (REPO_ROOT / "docs" / "api.md").read_bytes()
        assert raw.count(b"\r") == 0, "docs/api.md contains CR bytes; it must be LF-only"
        assert raw.endswith(b"\n")

    def test_committed_page_has_no_double_quoted_annotations(self):
        """a19d-15: stringified annotations must not render as \"'...'\""""
        text = (REPO_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
        assert "\"'" not in text, "docs/api.md contains double-quoted stringified annotations"
