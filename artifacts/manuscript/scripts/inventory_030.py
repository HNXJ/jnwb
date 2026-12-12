"""Compute exact structural inventory of jnwb==0.3.0 for manuscript characterization."""
from __future__ import annotations

import json
import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb._declarations import DECLARATIONS  # noqa: E402
from jnwb._lazy_exports import SUBMODULES  # noqa: E402


def main() -> None:
    pkg_dir = REPO_ROOT / "jnwb"
    py_files = sorted(
        str(p.relative_to(REPO_ROOT))
        for p in pkg_dir.rglob("*.py")
        if "__pycache__" not in p.parts
    )
    skills = sorted(
        p.parent.name for p in (REPO_ROOT / "skills").glob("*/SKILL.md")
    )
    frozen_path = REPO_ROOT / "artifacts" / "process" / "frozen_validated.json"
    frozen_data = json.loads(frozen_path.read_text(encoding="utf-8"))
    frozen_entries = frozen_data.get("functions", [])

    fact_text = (REPO_ROOT / "artifacts" / "fact_stack.md").read_text(encoding="utf-8")
    fact_ids = sorted(set(re.findall(r"^\|\s*`?([A-Z]\d+)`?\s*\|", fact_text, re.MULTILINE)))

    out = {
        "version": jnwb.__version__,
        "n_public_exports": len(jnwb.__all__),
        "n_py_files": len(py_files),
        "n_top_level_submodules": len(SUBMODULES),
        "top_level_submodules": sorted(SUBMODULES),
        "n_declarations": len(DECLARATIONS),
        "n_typed_facts": len(fact_ids),
        "n_shipped_skills": len(skills),
        "shipped_skills": skills,
        "n_frozen_validated": len(frozen_entries),
    }
    out_path = REPO_ROOT / "artifacts" / "manuscript" / "results" / "inventory_030.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
