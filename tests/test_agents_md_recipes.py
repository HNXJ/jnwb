"""Executes `docs/recipes.md` under FutureWarning=error and checks statistics skill parity."""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RECIPES = REPO_ROOT / "docs" / "recipes.md"


def _python_blocks(text: str) -> list[str]:
    return re.findall(r"^```python\n(.*?)^```", text, re.M | re.S)


def test_the_sweep_finds_the_recipe_block():
    blocks = _python_blocks(RECIPES.read_text(encoding="utf-8"))
    assert blocks, "docs/recipes.md has no ```python block; this file checks nothing"


@pytest.mark.parametrize("index", range(len(_python_blocks(RECIPES.read_text(encoding="utf-8")))))
def test_every_python_block_in_the_recipes_runs_as_written(index, tmp_path, monkeypatch):
    """Executed outside the checkout with FutureWarning as error."""
    block = _python_blocks(RECIPES.read_text(encoding="utf-8"))[index]
    monkeypatch.chdir(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        exec(compile(block, "docs/recipes.md", "exec"), {"__name__": "__recipes__"})  # noqa: S102


def test_the_recipes_and_the_statistics_skill_route_to_one_comparison_entry_point():
    recipes = RECIPES.read_text(encoding="utf-8")
    skill = (REPO_ROOT / "skills" / "jnwb-statistics" / "SKILL.md").read_text(encoding="utf-8")
    called = re.compile(r"StatisticalAnalysis\.(\w+)\(")
    in_recipes = set(called.findall(recipes))
    in_skill = set(called.findall(skill))
    for name in ("exploratory_compare", "compare_groups"):
        assert (name in in_recipes) == (name in in_skill)
