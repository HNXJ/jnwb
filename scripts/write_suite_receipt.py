"""Parse a pytest summary log and write suite_receipt.json."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

_COUNT_RE = re.compile(r"(\d+)\s+(passed|skipped|xfailed|failed)\b")
_DURATION_RE = re.compile(r"\bin\s+(\d+(?:\.\d+)?)s\b")


def parse_summary(log_text: str) -> dict[str, int | float]:
    """Extract pytest counts and duration from the final summary line."""
    for line in reversed(log_text.splitlines()):
        counts = {name: int(num) for num, name in _COUNT_RE.findall(line)}
        duration = _DURATION_RE.search(line)
        if counts and duration:
            return {
                "passed": counts.get("passed", 0),
                "skipped": counts.get("skipped", 0),
                "xfailed": counts.get("xfailed", 0),
                "failed": counts.get("failed", 0),
                "duration_s": round(float(duration.group(1)), 1),
            }
    raise ValueError("no pytest summary line found in log")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: write_suite_receipt.py <log> <commit> <out_json>", file=sys.stderr)
        return 2
    log_path, commit, out_path = Path(argv[1]), argv[2], Path(argv[3])
    receipt = parse_summary(log_path.read_text(encoding="utf-8", errors="replace"))
    receipt["commit"] = commit
    receipt["coverage"] = None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
