"""Execute the Minimal Workflow blocks in skills/ and verify finite outputs (19-06)."""
from __future__ import annotations

import pathlib
import re

import numpy as np
import pytest

import jnwb

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"


def _minimal_workflow_code(skill_name: str) -> str:
    text = (SKILLS_DIR / skill_name / "SKILL.md").read_text(encoding="utf-8")
    section = text.split("## 4. Minimal Workflow", 1)[1].split("\n## ", 1)[0]
    match = re.search(r"```python\n(.*?)```", section, re.DOTALL)
    assert match is not None, f"no python block under Minimal Workflow in {skill_name}"
    return match.group(1)


def test_nwb_data_minimal_workflow_executes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ns: dict = {}
    exec(_minimal_workflow_code("jnwb-nwb-data"), ns)
    assert ns["info"]["units"]["n_rows"] == 1
    assert len(ns["onsets"]) == 1
    assert ns["fs_hz"] == 1000.0
    assert ns["spikes"].size == 3
    assert ns["lfp"].ndim == 1


def test_paradigm_minimal_workflow_executes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ns: dict = {}
    exec(_minimal_workflow_code("jnwb-paradigm"), ns)
    assert not np.isnan(ns["epochs"]).all()
    assert ns["epochs"].shape == (len(ns["rows"].onsets), len(ns["time_axis_s"]))


def test_lfp_spectral_minimal_workflow_executes():
    ns: dict = {}
    exec(_minimal_workflow_code("jnwb-lfp-spectral"), ns)
    power = ns["power"]
    assert power.shape == (4, len(ns["freqs"]), 2000)
    # Every listed frequency (including 10 Hz) must have finite interior samples outside COI.
    assert np.all(np.isfinite(power).any(axis=(0, 2)))


def test_statistics_empty_group_paired_vs_unpaired():
    """S3: unpaired empty returns NaN; paired empty raises ValueError."""
    unpaired = jnwb.StatisticalAnalysis.exploratory_compare([], [], paired=False)
    assert np.isnan(unpaired["parametric"]["pval"])
    assert np.isnan(unpaired["non_parametric"]["pval"])
    with pytest.raises(ValueError, match="paired=True"):
        jnwb.StatisticalAnalysis.exploratory_compare([], [], paired=True)
