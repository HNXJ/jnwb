"""Reduce NWB files to the agent's derived cache (agent/cache/derived/<session>/) for pooled analyses.

    uv run --no-project --python 3.12 python agent/process_nwbs.py FILE.nwb [FILE.nwb ...] [--delete-after]

--delete-after removes each NWB once its derived copy is written and verified (use only for
downloaded copies whose originals are kept elsewhere, e.g. on Google Drive).
"""

from __future__ import annotations

import argparse
import json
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
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--delete-after", action="store_true")
    args = ap.parse_args()
    srv._b()
    for f in args.files:
        p = Path(f)
        t0 = time.time()
        try:
            meta = srv.extract_session(p)
        except Exception as exc:
            print(f"FAILED {p.name}: {type(exc).__name__}: {exc}", flush=True)
            continue
        ok = (srv.DERIVED / p.stem / "meta.json").is_file() and all(
            (srv.DERIVED / p.stem / f"probe{pr['probe_index']}.npz").is_file() for pr in meta["probes"])
        summary = [(pr["probe_index"], pr["area"], pr["native_flip_L4"], round(pr["goodness"] or 0, 2)) for pr in meta["probes"]]
        print(f"OK {p.name} in {time.time() - t0:.0f} s: {meta['n_events']} events, probes {summary}", flush=True)
        if args.delete_after and ok:
            p.unlink()
            print(f"  deleted {p}", flush=True)


if __name__ == "__main__":
    main()
