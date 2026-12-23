"""A skill may not state a safeguard more strongly than the router and `AGENTS.md` state it.

The routing matrices are the text an agent reads instead of the documentation, so an
overclaim there is not a wording slip -- it licenses the conclusion the rest of the repository
spends nine pages forbidding. Two of the three checks below re-run the number the skill now
prints, rather than matching its prose: a caveat that is merely present is not a caveat that
is true.
"""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path

import numpy as np
import pytest

import jnwb

pytestmark = pytest.mark.docs_contract

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"

CALL = re.compile(r"`jnwb\.(?:\w+\.)*(\w+)\(")
# No routing row has a legitimate use for these about volume conduction. "immunity" is
# allowed only under a negation, because the router's own invariant is titled with it.
FORBIDDEN = re.compile(r"\b(robust|immune|immunity|eliminat\w*|remov\w*)\b", re.I)
NEGATED = re.compile(r"\b(no|not|never|without)\b[^.]{0,60}$", re.I)

PHASE_MEASURES = {"wpli", "imaginary_coherency"}


def _rows() -> list[tuple[str, str, set[str]]]:
    out = []
    for skill_dir in sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").is_file()):
        pages = [skill_dir / "SKILL.md"] + sorted((skill_dir / "references").glob("*.md"))
        for page in pages:
            for line in page.read_text(encoding="utf-8").splitlines():
                if line.lstrip().startswith("- "):
                    out.append((skill_dir.name, line, set(CALL.findall(line))))
    assert len(out) >= 100, f"only {len(out)} routing rows found; the parser stopped matching"
    return out


def test_no_phase_measure_row_claims_more_than_reduced_sensitivity() -> None:
    rows = [(skill, line) for skill, line, names in _rows() if names & PHASE_MEASURES]
    assert len(rows) >= 2, f"expected rows for {PHASE_MEASURES}, found {len(rows)}"
    for skill, line in rows:
        assert "reduc" in line.lower(), (
            f"{skill}: a phase-lag measure row must say what it reduces sensitivity to: {line}"
        )
        for match in FORBIDDEN.finditer(line):
            prefix = line[: match.start()]
            assert NEGATED.search(prefix), (
                f"{skill}: {match.group(0)!r} claims more than the router's "
                f"'reduce sensitivity ... do not establish immunity': {line}"
            )


def test_narrowband_psi_really_does_report_nothing() -> None:
    """The connectivity skill and `docs/common_mistakes.md` section 7 quote one receipt, at
    one stated length. This runs section 7's own code block and holds both pages to the
    numbers it gives, so neither the code nor a quoted number can drift alone."""
    mistakes = (ROOT / "docs" / "common_mistakes.md").read_text(encoding="utf-8")
    seven = mistakes.partition("## 7.")[2].partition("\n## ")[0]
    blocks = [b for b in re.findall(r"```python\n(.*?)```", seven, flags=re.S)
              if "phase_slope_index" in b]
    assert len(blocks) == 1, f"section 7 should hold one PSI block, found {len(blocks)}"
    namespace: dict = {}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(blocks[0], "docs/common_mistakes.md", "exec"), namespace)
    narrow, broad = namespace["psi_narrow"], namespace["psi_broad"]

    assert np.isnan(narrow.net), f"narrowband PSI is not degenerate here: {narrow.net}"
    assert np.isnan(narrow.per_band["band"]["z"])
    # One bin is the claim: no slope from one bin, where an empty band would be another case.
    assert narrow.per_band["band"]["n_freq_bins"] == 1
    assert narrow.params["nperseg"] == 190
    bin_hz = f"{namespace['fs'] / narrow.params['nperseg']:.2f} Hz bin"
    assert len(namespace["t"]) == 2000

    stated_net = re.search(r"net ≈ (\d+\.\d+)", seven)
    stated_z = re.search(r"band z ≈ (\d+\.\d+)", seven)
    assert stated_net and stated_z, "section 7 no longer states the broadband net and z"
    net_text, z_text = stated_net.group(1), stated_z.group(1)
    decimals = lambda s: len(s.split(".")[1])  # noqa: E731
    assert f"{broad.net:.{decimals(net_text)}f}" == net_text, (broad.net, net_text)
    z = broad.per_band["band"]["z"]
    assert f"{z:.{decimals(z_text)}f}" == z_text, (z, z_text)

    skill = (SKILLS / "jnwb-connectivity" / "SKILL.md").read_text(encoding="utf-8")
    section = skill.partition("## 5. Verification")[2]
    assert "frequency bins" in section, (
        "the PSI verification instruction does not require a band with several bins"
    )
    psi_row = next(line for line in section.splitlines() if "(18.0, 24.0)" in line)
    for page, text in (("skill", psi_row), ("section 7", seven)):
        assert "2000 samples at 1 kHz" in text, f"the {page} does not state the length"
        assert bin_hz in text, f"the {page} does not state the bin width {bin_hz!r}"
        assert "nperseg` of 190" in text or "nperseg of 190" in text, (
            f"the {page} does not state the default nperseg")
        assert "net = nan" in text or "net PSI = nan" in text, f"the {page} misquotes narrow"
        assert f"net ≈ {net_text}" in text, f"the {page} misquotes the broadband net"


@pytest.mark.parametrize("tau_ms, stated_ms", [(25.0, 16), (50.0, 33)])
def test_causal_smoothing_delays_the_onset_by_what_the_skill_states(
    tau_ms: float, stated_ms: int
) -> None:
    """`causal_exp_smooth` is mandated for latency, and it moves the latency."""
    bin_ms = 1.0
    rate = np.zeros(600)
    rate[300:] = 10.0
    smoothed = jnwb.causal_exp_smooth(rate, bin_ms=bin_ms, tau_ms=tau_ms)
    half_rise = float(np.argmax(smoothed >= 5.0)) * bin_ms - 300.0

    assert half_rise == pytest.approx(stated_ms, abs=1.0), (
        f"tau_ms={tau_ms} shifts the half-rise by {half_rise} ms, not the {stated_ms} ms the "
        f"skill states"
    )
    # The analytic law `docs/common_mistakes.md` section 8 gives, on the same run.
    assert half_rise == pytest.approx(tau_ms * np.log(2), abs=1.5)

    page = (SKILLS / "jnwb-spiking" / "SKILL.md").read_text(encoding="utf-8")
    assert f"`tau_ms={tau_ms:.0f}`" in page, f"the skill does not state the tau_ms={tau_ms} case"
    assert f"+{stated_ms} ms" in page, f"the skill does not state the {stated_ms} ms shift"


def test_router_preflight_documents_question_not_query() -> None:
    """`jnwb.preflight` accepts only `jnwb.Question`; skills must not name Query/dict/str."""
    router = (SKILLS / "jnwb" / "SKILL.md").read_text(encoding="utf-8")
    blueprint = (SKILLS / "jnwb" / "references" / "pipeline_blueprint.md").read_text(
        encoding="utf-8"
    )
    for name, text in (("SKILL.md", router), ("pipeline_blueprint.md", blueprint)):
        assert "jnwb.Question" in text, f"{name} must name jnwb.Question for preflight"
        assert "taking a `jnwb.Query`" not in text, f"{name} says preflight takes jnwb.Query"
        assert "(with `jnwb.Query`)" not in text, f"{name} says preflight uses jnwb.Query"
    assert "dict/string" not in router, "SKILL.md must not claim preflight accepts dict/string"

    q = jnwb.Question(
        hypothesis="Condition A differs from B in evoked LFP power.",
        signals=("lfp",),
        signal_units={"lfp": "V"},
        contrast="A vs B",
        inference_unit="trial",
    )
    res = jnwb.preflight(q)
    assert res.outcome == "supported"
    with pytest.raises(TypeError):
        jnwb.preflight("not a Question")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        jnwb.preflight({"signals": ("lfp",)})  # type: ignore[arg-type]
