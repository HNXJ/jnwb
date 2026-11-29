"""Fill the agent's L4 cache for every saved session and rewrite the lab-wide L4 table.

Run it overnight or on a schedule so Claude can answer cross-session questions instantly:

    uv run --no-project --python 3.12 python agent/refresh_l4.py [--folder Four-Glo] [--vflip-module vysha]

Only sessions that are new, were re-processed, or whose L4 code changed are downloaded and
recomputed; everything else comes from agent/cache/l4/. Output: agent/cache/l4_table.csv.
Read-only on S3.
"""

from __future__ import annotations

import argparse
import site
import sys
import time
from pathlib import Path

AGENT = Path(__file__).resolve().parent
for path in [AGENT / ".venv" / "Lib" / "site-packages", *(AGENT / ".venv" / "lib").glob("python3*/site-packages"), AGENT / ".deps"]:
    if path.is_dir():
        site.addsitedir(str(path))
sys.path.insert(0, str(AGENT))

import mcp_server as srv  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--folder", default=None)
    ap.add_argument("--vflip-module", default=None)
    args = ap.parse_args()
    t0 = time.time()
    out = srv.build_l4_table(refresh=True, folder=args.folder, vflip_module=args.vflip_module)
    print(f"{out['n_sessions']} sessions, {out['n_probes']} probes in {time.time() - t0:.0f} s -> {out['csv']}")
    for name, err in out["failures"].items():
        print(f"  FAILED {name}: {err}")


if __name__ == "__main__":
    main()
