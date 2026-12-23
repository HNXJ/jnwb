"""Executable closure probes for the root README quickstart blocks."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import jnwb
import pytest

pytestmark = pytest.mark.docs_contract

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
#: Where a repository-relative path has to be written so that it also resolves from PyPI.
BLOB = "https://github.com/HNXJ/jnwb/blob/main/"


def test_readme_is_concise():
    """19-15: root README stays a concise entry card (75-line cap includes How to Cite BibTeX)."""
    lines = README.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 75, f"README.md has {len(lines)} lines (> 75)"


def test_readme_python_block_symbols_exist():
    """Every jnwb.<symbol> call in README.md's quickstart block resolves on jnwb."""
    text = README.read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```", text, re.M | re.S)
    assert blocks, "no ```python block found in README.md"
    symbols = re.findall(r"\bjnwb\.([a-zA-Z_][a-zA-Z0-9_]*)\b", "\n".join(blocks))
    assert symbols, "no jnwb.<symbol> references found in README.md quickstart block"
    for symbol in symbols:
        assert hasattr(jnwb, symbol), f"README.md references missing jnwb.{symbol}"


def test_readme_plain_array_block_executes_and_refuses_invalid_fs(capsys):
    """The plain-array quickstart block in README.md must run self-contained and show a refusal."""
    text = README.read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```", text, re.M | re.S)
    array_blocks = [b for b in blocks if "band_power" in b]
    assert len(array_blocks) == 1, f"expected 1 plain-array block, found {len(array_blocks)}"
    exec(compile(array_blocks[0], "README.md", "exec"), {"__name__": "__readme_array__"})  # noqa: S102
    out = capsys.readouterr().out
    assert "beta=" in out and "refused:" in out, f"unexpected README block output: {out!r}"


def test_readme_links_resolve_from_the_page_that_renders_it():
    """`readme = "README.md"` makes this file the PyPI long description.

    PyPI renders it verbatim and does not rewrite relative links, so
    `[CONTRIBUTING.md](CONTRIBUTING.md)` resolved against pypi.org and 404'd.

    An absolute link can be wrong in the other direction -- a URL that looks right and
    points at nothing -- so each `blob/main` target is resolved against the checkout.
    """
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["readme"] == "README.md", (
        "README.md is no longer the long description; this test guards the wrong file"
    )

    links = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", README.read_text(encoding="utf-8"))
    assert len(links) >= 7, f"only {len(links)} links found; the sweep has stopped working"
    for label, target in links:
        assert target.startswith(("http://", "https://")), (
            f"README link {label!r} -> {target!r} is relative, so it is dead on the PyPI "
            "page this file is rendered on"
        )
        if target.startswith(BLOB):
            rel = target[len(BLOB):]
            assert (REPO_ROOT / rel).exists(), (
                f"README link {label!r} points at {rel}, which is not in the repository"
            )


def test_readme_does_not_hardcode_public_symbol_count():
    text = README.read_text(encoding="utf-8")
    assert not re.search(r"\b\d{2,4}\s+public\s+symbols\b", text, re.I)


def test_readme_python_version_matches_policy():
    """Compares the README against the files that define the policy.

    Asserting the literals `"3.12"` and `"3.14"` appear somewhere in the README cannot
    detect the drift it is named for: both strings survive any change to
    `requires-python` or to the CI matrix, and neither file was read.
    """
    text = README.read_text(encoding="utf-8")
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    workflow = (REPO_ROOT / ".github" / "workflows" / "workflow.yml").read_text(
        encoding="utf-8"
    )

    declared_min = re.search(r'requires-python\s*=\s*">=([\d.]+)"', pyproject)
    assert declared_min, "pyproject.toml has no requires-python to compare against"
    minimum = declared_min.group(1)
    assert re.search(rf"Requires Python \*\*{re.escape(minimum)} or newer\*\*", text), (
        f"README does not state the minimum {minimum} declared by requires-python"
    )

    ci_versions = re.search(r"python-version:\s*\[([^\]]*)\]", workflow)
    assert ci_versions, "workflow.yml has no python-version matrix to compare against"
    tested = re.findall(r"\d+\.\d+", ci_versions.group(1))
    assert tested, "the CI matrix parsed empty; this assertion would be vacuous"
    # The matrix runs on Linux only (2026-11-28), so the README's tested clause names the same set.
    stated = re.search(r"Tested in CI on ([\d., and]+\d) on Linux", text)
    assert stated, "README does not state which versions CI tests on Linux"
    assert re.findall(r"\d+\.\d+", stated.group(1)) == tested, (
        f"README claims CI tests {stated.group(1).strip()} on Linux, workflow.yml runs {tested}"
    )

    classifiers = re.findall(r"Programming Language :: Python :: (\d+\.\d+)", pyproject)
    assert set(tested) <= set(classifiers), (
        f"CI tests {tested} but pyproject classifies only {classifiers} as supported"
    )
