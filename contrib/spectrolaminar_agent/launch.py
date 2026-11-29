"""Start the spectrolaminar MCP server with the agent's packages, without the venv's python.exe.

Some lab Windows machines run an Application Control policy that blocks the copied
``.venv\\Scripts\\python.exe`` (uv then fails with "An Application Control policy has blocked
this file"), while the uv-managed base interpreter is allowed. ``.mcp.json`` therefore runs
``uv run --no-project --python 3.12 python agent/launch.py``: the base interpreter, plus the
packages installed in ``agent/.venv`` (by ``uv sync --project agent``) or ``agent/.deps``
(by ``uv pip install --python 3.12 --target agent/.deps -r agent/requirements.txt``).
"""

from __future__ import annotations

import runpy
import site
import sys
from pathlib import Path

AGENT = Path(__file__).resolve().parent
_CANDIDATES = [
    AGENT / ".venv" / "Lib" / "site-packages",  # Windows venv
    *sorted((AGENT / ".venv" / "lib").glob("python3*/site-packages")),  # macOS / Linux venv
    AGENT / ".deps",
]
for path in _CANDIDATES:
    if path.is_dir():
        site.addsitedir(str(path))

sys.path.insert(0, str(AGENT))
sys.argv = [str(AGENT / "mcp_server.py"), *sys.argv[1:]]
runpy.run_path(str(AGENT / "mcp_server.py"), run_name="__main__")
