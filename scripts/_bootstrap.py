"""Shared repository-root path guard and `scripts` package rebinding for standalone scripts."""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path


def ensure_repo_root(repo_root: Path | None = None) -> Path:
    """Add ``repo_root`` to ``sys.path``, yielding to ``JNWB_EXPECTED_PACKAGE_ROOT`` when set."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    if os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
        if str(root) not in sys.path:
            sys.path.append(str(root))
    else:
        while str(root) in sys.path:
            sys.path.remove(str(root))
        sys.path.insert(0, str(root))
    return root


def rebind_scripts_package(repo_root: Path | None = None) -> Path:
    """Bind ``sys.modules['scripts']`` to ``repo_root / 'scripts' / '__init__.py'``."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    if str(root) not in sys.path:
        sys.path.append(str(root))  # never insert(0): pyproject sets pythonpath = ["."]
    _SCRIPTS_INIT = root / "scripts" / "__init__.py"
    bound = sys.modules.get("scripts")
    bound_file = getattr(bound, "__file__", None)
    if bound is None or not bound_file or Path(bound_file).resolve() != _SCRIPTS_INIT.resolve():
        for name in [n for n in sys.modules if n == "scripts" or n.startswith("scripts.")]:
            del sys.modules[name]
        spec = importlib.util.spec_from_file_location("scripts", _SCRIPTS_INIT)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["scripts"] = mod
        spec.loader.exec_module(mod)
    return root


def load_bootstrap_sibling(script_file: str | Path) -> Path:
    """Rebind ``scripts`` to ``script_file``'s checkout even if another checkout is on ``sys.path``."""
    return rebind_scripts_package(Path(script_file).resolve().parent.parent)
