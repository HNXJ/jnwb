"""Every public vFLIP2 rate (docs, docstrings, skills) is the figure the recovery receipt computes.

The receipt is `artifacts/evidence/0.2.13/vflip2_recovery.json`: measure 6 is the null acceptance at
matched SNR 0, measure 3 the unconditional planted recovery. Both miss their targets, so no public text
may call vFLIP2 validated.
"""

from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "artifacts" / "evidence" / "0.2.13" / "vflip2_recovery.json"

NULL_PATTERNS = (
    r"accepts (\d+) of 100 noise-only",
    r"noise-only synthetic probes it accepts (\d+) of 100",
)
RECOVERY_PATTERNS = (
    r"recovers (?:the planted crossover in )?(\d+) of 100",
    r"planted recovery is (\d+) of 100",
)


def _public_texts():
    paths = [*(ROOT / "docs").rglob("*.md"), *(ROOT / "jnwb").rglob("*.py"), *(ROOT / "skills").rglob("*.md")]
    for path in sorted(paths):
        yield path, path.read_text(encoding="utf-8")


def _hits(patterns):
    found = []
    for path, text in _public_texts():
        flat = re.sub(r"\s+", " ", text)
        for pattern in patterns:
            found += [(path.relative_to(ROOT).as_posix(), int(k)) for k in re.findall(pattern, flat)]
    return found


def _measures():
    measures = json.loads(RECEIPT.read_text(encoding="utf-8"))["measures"]
    return measures["null"]["6_null_acceptance"], measures["primary"]["3_unconditional_recovery"]


def test_null_acceptance_figures_match_the_receipt():
    null, _ = _measures()
    hits = _hits(NULL_PATTERNS)
    assert len(hits) >= 6, f"expected at least six noise-only acceptance sentences, found {hits}"
    assert null["n"] == 100 and not null["target_met"]
    wrong = [(path, k) for path, k in hits if k != null["k"]]
    assert not wrong, f"receipt null acceptance is {null['k']} of 100; these differ: {wrong}"


def test_recovery_figures_match_the_receipt():
    _, recovery = _measures()
    hits = _hits(RECOVERY_PATTERNS)
    assert len(hits) >= 6, f"expected at least six planted-recovery sentences, found {hits}"
    assert recovery["n"] == 100 and not recovery["target_met"]
    wrong = [(path, k) for path, k in hits if k != recovery["k"]]
    assert not wrong, f"receipt recovery is {recovery['k']} of 100; these differ: {wrong}"


def test_no_public_text_calls_vflip2_validated():
    lines = [
        f"{path.relative_to(ROOT).as_posix()}:{i}"
        for path, text in _public_texts()
        for i, line in enumerate(text.splitlines(), 1)
        if "vflip2" in line.lower() and "validated" in line.lower()
    ]
    assert not lines, f"vFLIP2 misses its acceptance targets; these lines call it validated: {lines}"
