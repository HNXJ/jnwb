"""Adversarial Verification Probes for Harness Gates.

Tests that previously possible agent / subagent failure modes are now
mechanically caught and rejected by the harness gate.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Tuple, Union

REPO_ROOT = Path(__file__).resolve().parents[1]
#: The contributor-process skill. It is not part of the shipped `skills/` tree.
PROCESS_SKILL = REPO_ROOT / "artifacts" / "skills" / "jnwb-fact-action" / "SKILL.md"
# Appended, not prepended: prepending would also put the checkout's jnwb/ ahead of an
# installed copy and silently redirect a wheel-qualification run back to the source tree.
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

import pytest

from scripts import harness_gate
from scripts.gates.boundary import git
from scripts.harness_gate import (
    GENERATED_FROM,
    INTERNAL_PROCESS_TERMS,
    _internal_term_pattern,
    check_dataset_leakage,
    check_documented_api_matches_all,
    check_docs_version_matches_package,
    check_frozen_boundary,
    check_internal_process_vocabulary,
    check_line_ending_consistency,
    check_no_process_identifiers_in_library,
    check_logarithm_last_in_package,
    check_logarithm_last_rule,
    count_declared_raw_power_estimands,
    check_api_md_member_types,
    check_stack_form_consistency,
    check_stack_pointers_resolve,
    check_state_file_head,
)


def validate_receipt_provenance(claim_name: str, receipt_path: Union[str, Path]) -> Tuple[bool, str]:
    """Receipt provenance check (not a numbered preflight gate; argument-driven).

    Verifies that an empirical receipt exists on disk, is readable, and is non-empty.
    IMPORTANT EPISTEMIC DISTINCTION: Receipt existence is provenance/artifact validation,
    NOT empirical scientific verification. True scientific verification requires verified code,
    valid nulls, and exact claim-to-estimator linkage.
    """
    path = Path(receipt_path)
    if not path.is_absolute():
        path = REPO_ROOT / path

    if not path.exists():
        return False, f"MISSING_RECEIPT: Claim '{claim_name}' references non-existent receipt artifact: {path}"

    if path.stat().st_size == 0:
        return False, f"EMPTY_RECEIPT: Claim '{claim_name}' references zero-byte artifact: {path}"

    return True, f"PROVENANCE_VALID: Claim '{claim_name}' artifact exists: {path} ({path.stat().st_size} bytes)"


class TestHarnessAdversarialProbes:
    def test_adversarial_probe_unauthorized_jnwb_import_rejected(self, tmp_path: Path):
        """Adversarial Probe 1: An unauthorized import from omission into jnwb must be rejected."""
        fake_jnwb = tmp_path / "jnwb"
        fake_jnwb.mkdir()
        # Create a clean file
        (fake_jnwb / "clean.py").write_text("import numpy as np\n", encoding="utf-8")
        assert len(check_frozen_boundary(fake_jnwb)) == 0
        
        # Inject an adversarial unauthorized import from omission
        bad_file = fake_jnwb / "leaked_feature.py"
        bad_file.write_text("import omission.jnwb_ext.trial_ontology as onto\n", encoding="utf-8")
        
        violations = check_frozen_boundary(fake_jnwb)
        assert len(violations) > 0, "Gate failed to catch unauthorized omission import!"
        assert "UNAUTHORIZED_IMPORT" in violations[0]
        assert "omission.jnwb_ext.trial_ontology" in violations[0]

    def test_adversarial_probe_missing_receipt_rejected(self, tmp_path: Path):
        """Adversarial Probe 2: A claim without an observed empirical receipt must be rejected."""
        # Non-existent receipt
        ok, msg = validate_receipt_provenance("Hypothetical Effect", tmp_path / "non_existent.csv")
        assert not ok
        assert "MISSING_RECEIPT" in msg

        # Zero-byte dummy receipt
        empty_file = tmp_path / "empty.csv"
        empty_file.touch()
        ok, msg = validate_receipt_provenance("Empty File Effect", empty_file)
        assert not ok
        assert "EMPTY_RECEIPT" in msg

    def test_adversarial_probe_logarithm_before_average_rejected(self):
        """Adversarial Probe 3: Averaging decibels when estimand is raw power must be caught."""
        # Bad code declaring raw power estimand but averaging dB
        bad_code = """
# estimand: raw_power_average
import numpy as np
def compute_site_power(raw_power):
    db = to_db(raw_power)
    return np.mean(db)
"""
        violations = check_logarithm_last_rule(bad_code)
        assert len(violations) > 0, "Gate failed to catch log-before-average violation when estimand is raw power!"
        assert "LOG_BEFORE_AVERAGE" in violations[0]

        # Good code: average raw power first, to_db once at the end
        good_code = """
# estimand: raw_power_average
import numpy as np
def compute_site_power_correct(raw_power):
    avg_power = np.mean(raw_power)
    return to_db(avg_power)
"""
        assert len(check_logarithm_last_rule(good_code)) == 0

    def test_adversarial_control_legitimate_mean_of_db_accepted(self):
        """Adversarial Control: Legitimate mean-of-dB code (e.g. log-normal stats) is NOT globally rejected."""
        legitimate_db_code = """
import numpy as np

def summarize_log_normal_effects(unit_db_modulations):
    \"\"\"Compute sample mean of decibel values across recorded units (geometric mean of power).\"\"\"
    mean_db = np.mean(unit_db_modulations)
    sem_db = np.std(unit_db_modulations) / np.sqrt(len(unit_db_modulations))
    return mean_db, sem_db
"""
        violations = check_logarithm_last_rule(legitimate_db_code)
        assert len(violations) == 0, "Legitimate mean-of-dB code was improperly rejected!"

    def test_a_raw_power_declaration_in_code_that_does_not_parse_is_a_violation(self):
        """A declared raw-power estimand in code that does not parse left the rule unchecked."""
        unparseable = """
# estimand: raw_power_average
def compute_site_power(raw_power:
"""
        violations = check_logarithm_last_rule(unparseable)
        assert len(violations) == 1, "a declared raw-power estimand that does not parse passed"
        assert "UNPARSEABLE" in violations[0]

    def test_adversarial_probe_root_allowlist_violation_rejected(self, tmp_path: Path):
        """Adversarial Probe 5: Disallowed files or directories at root must be rejected."""
        from scripts.harness_gate import check_root_allowlist
        # Valid root structure
        (tmp_path / "jnwb").mkdir()
        (tmp_path / "README.md").write_text("# Title\n", encoding="utf-8")
        assert len(check_root_allowlist(tmp_path)) == 0

        # Inject stray files/folders
        (tmp_path / "untracked_scratch.csv").write_text("a,b\n", encoding="utf-8")
        (tmp_path / "temp_analysis").mkdir()

        violations = check_root_allowlist(tmp_path)
        assert len(violations) == 2
        assert any("UNAUTHORIZED_ROOT_FILE" in v for v in violations)
        assert any("UNAUTHORIZED_ROOT_DIR" in v for v in violations)

    def test_adversarial_probe_undocumented_symbol_rejected(self, tmp_path: Path):
        """Adversarial Probe 6: Public symbol missing from docs/ must be caught."""
        from scripts.harness_gate import check_public_symbols_documented
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        (docs_dir / "api.md").write_text("# API\n`jnwb.compute_psd`\n", encoding="utf-8")

        violations = check_public_symbols_documented(tmp_path)
        # Should flag missing symbols from jnwb.__all__
        assert len(violations) > 0
        assert "UNDOCUMENTED_PUBLIC_SYMBOL" in violations[0]

    def test_adversarial_probe_dataset_leakage_rejected(self, tmp_path: Path):
        """Adversarial Probe 7: Experiment condition tokens and manuscript results must be caught."""
        from scripts.harness_gate import check_dataset_leakage
        fake_jnwb = tmp_path / "jnwb"
        fake_skills = tmp_path / "skills"
        fake_docs = tmp_path / "docs"
        fake_artifacts = tmp_path / "artifacts"
        fake_jnwb.mkdir()
        fake_skills.mkdir()
        fake_docs.mkdir()
        fake_artifacts.mkdir()

        # Clean generic neuroscience terms MUST be permitted (no naive word ban)
        clean_text = (
            "# Generic Electrophysiology Guide\n"
            "Analyze SPK unit spike trains and continuous LFP traces.\n"
            "Estimate response latency in theta, alpha, beta, and gamma frequency bands.\n"
        )
        (fake_jnwb / "clean.py").write_text("def compute_latency(spk, lfp, fs=1000.0): pass\n", encoding="utf-8")
        (fake_skills / "SKILL.md").write_text(clean_text, encoding="utf-8")
        (tmp_path / "AGENTS.md").write_text(clean_text, encoding="utf-8")
        (fake_artifacts / "AGENTS.md").write_text(clean_text, encoding="utf-8")
        (fake_docs / "10_operation_specifications.md").write_text(clean_text, encoding="utf-8")

        assert len(check_dataset_leakage(tmp_path)) == 0, "Clean generic terms should not trigger violations!"

        # 1. Leak condition code into jnwb
        (fake_jnwb / "leaky.py").write_text("CONDITION = 'AXAB'\n", encoding="utf-8")
        v1 = check_dataset_leakage(tmp_path)
        assert len(v1) == 1 and "AXAB" in v1[0]
        (fake_jnwb / "leaky.py").unlink()

        # 2. Leak manuscript p-value into AGENTS.md
        (tmp_path / "AGENTS.md").write_text("The session-level test was p = 0.053\n", encoding="utf-8")
        v2 = check_dataset_leakage(tmp_path)
        assert len(v2) == 1 and "0.053" in v2[0]
        (tmp_path / "AGENTS.md").write_text(clean_text, encoding="utf-8")

        # 3. Leak study-specific finding into a docs/ page
        (fake_docs / "10_operation_specifications.md").write_text(
            "Found beta/gamma temporal resolvability > theta/alpha at session level\n", encoding="utf-8"
        )
        v3 = check_dataset_leakage(tmp_path)
        assert len(v3) >= 1 and any("beta/gamma" in v for v in v3)
        (fake_docs / "10_operation_specifications.md").write_text(clean_text, encoding="utf-8")

        # 4. Leak study-specific concept into the root AGENTS.md.
        # artifacts/AGENTS.md was a near-duplicate of the root file and was removed in
        # 0.1.3; the gate no longer scans that path.
        (tmp_path / "AGENTS.md").write_text("Study focuses on omission-linked dynamics\n", encoding="utf-8")
        v4 = check_dataset_leakage(tmp_path)
        assert len(v4) == 1 and "omission-linked" in v4[0]
        (tmp_path / "AGENTS.md").write_text(clean_text, encoding="utf-8")

        # 5. Leak forbidden causal assertion into skills
        (fake_skills / "SKILL.md").write_text("Demonstrates that LFP drives SPK\n", encoding="utf-8")
        v5 = check_dataset_leakage(tmp_path)
        assert len(v5) == 1 and "LFP drives SPK" in v5[0]

    def test_gate_6_refuses_an_external_project_name_in_jnwb_code_only(self, tmp_path: Path):
        """jnwb/vis/sidecar.py once credited Paper2Agent in its docstring; docs may still cite it."""
        from scripts.harness_gate import check_dataset_leakage
        (tmp_path / "jnwb").mkdir()
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "form.md").write_text("No figure is adapted from Paper2Agent.\n", encoding="utf-8")
        assert check_dataset_leakage(tmp_path) == []
        (tmp_path / "jnwb" / "sidecar.py").write_text('"""Enforces Paper2Agent reproducibility."""\n', encoding="utf-8")
        violations = check_dataset_leakage(tmp_path)
        assert len(violations) == 1 and "Paper2Agent" in violations[0] and "jnwb/sidecar.py" in violations[0]

    def test_gate_6_ignores_study_prose_outside_forbidden_token_list(self, tmp_path: Path):
        """Gate 6 checks a fixed token list, not all study-specific comments."""
        from scripts.harness_gate import check_dataset_leakage
        fake_jnwb = tmp_path / "jnwb"
        fake_jnwb.mkdir()
        (fake_jnwb / "annotated.py").write_text(
            '# Corpus label "my_study_condition" is not on the Gate 6 list\n'
            "def compute_rate(): pass\n",
            encoding="utf-8",
        )
        assert check_dataset_leakage(tmp_path) == []

    def test_adversarial_probe_version_inconsistency_rejected(self, tmp_path: Path):
        """Adversarial Probe 8: Inconsistent package vs pyproject version must be caught."""
        from scripts.harness_gate import check_version_consistency
        (tmp_path / "pyproject.toml").write_text('[project]\nversion = "99.99.99"\n', encoding="utf-8")
        violations = check_version_consistency(tmp_path)
        assert len(violations) > 0
        assert "VERSION_INCONSISTENCY" in violations[0]

    def test_adversarial_probe_python_floor_inconsistency_rejected(self, tmp_path: Path):
        """Adversarial Probe 9: a floor below the declared one, with a stale classifier."""
        from scripts.harness_gate import check_python_floor_consistency
        (tmp_path / "pyproject.toml").write_text(
            '[project]\nrequires-python = ">=3.10"\nclassifiers = ["Programming Language :: Python :: 3.10"]\n',
            encoding="utf-8"
        )
        violations = check_python_floor_consistency(tmp_path)
        assert any("PYTHON_FLOOR_INCONSISTENCY" in v for v in violations), violations
        assert any("PYTHON_CLASSIFIER_UNSUPPORTED" in v and "3.10" in v for v in violations), violations

    def test_adversarial_probe_python_upper_pin_rejected(self, tmp_path: Path):
        """Adversarial Probe 9b: THE 0.1.1 DEFECT. An upper pin must be rejected.

        `requires-python = ">=3.12, <3.13"` shipped in 0.1.1 and made the release
        uninstallable on every current interpreter -- pip silently resolved users back
        to 0.1.0, i.e. to *older code than they asked for*. The gate of the day
        **accepted** that string, because it had been written to enforce "3.12 only".
        This probe is the reason the gate was rewritten.
        """
        from scripts.harness_gate import check_python_floor_consistency
        (tmp_path / "pyproject.toml").write_text(
            '[project]\nrequires-python = ">=3.12, <3.13"\n'
            'classifiers = [\n'
            '    "Programming Language :: Python :: 3.12",\n'
            '    "Programming Language :: Python :: 3.13",\n'
            '    "Programming Language :: Python :: 3.14",\n'
            ']\n',
            encoding="utf-8"
        )
        violations = check_python_floor_consistency(tmp_path)
        assert any("PYTHON_UPPER_PIN" in v for v in violations), (
            "an upper pin on a pure-Python wheel must be rejected; got: " + repr(violations)
        )

    def test_adversarial_probe_ci_matrix_missing_head_rejected(self, tmp_path: Path):
        """Adversarial Probe 9c: dropping the newest tested interpreter must be caught.

        A matrix narrowed back to the floor alone is how a "3.12 only" policy gets
        reintroduced by accident.
        """
        from scripts.gates.versions import PYTHON_FLOOR, PYTHON_SUPPORTED
        from scripts.harness_gate import check_python_floor_consistency
        wf = tmp_path / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "workflow.yml").write_text(
            'jobs:\n  test:\n    strategy:\n      matrix:\n'
            '        os: [ "ubuntu-latest" ]\n'
            f'        python-version: [ "{PYTHON_FLOOR}" ]\n',
            encoding="utf-8"
        )
        violations = check_python_floor_consistency(tmp_path)
        assert any(
            "PYTHON_CI_UNTESTED" in v and PYTHON_SUPPORTED[-1] in v for v in violations
        ), violations

    def test_declared_support_and_ci_policy_are_coherent(self):
        """The policy constants themselves must not drift apart."""
        from scripts.gates.versions import PYTHON_FLOOR, PYTHON_MINOR_CI_REQUIRED, PYTHON_SUPPORTED
        assert PYTHON_SUPPORTED[0] == PYTHON_FLOOR, "the floor must be the lowest supported version"
        assert set(PYTHON_MINOR_CI_REQUIRED) <= set(PYTHON_SUPPORTED), (
            "CI must not test an undeclared version"
        )
        assert PYTHON_FLOOR in PYTHON_MINOR_CI_REQUIRED, "the floor must be tested at a minor release"
        assert PYTHON_SUPPORTED[-1] in PYTHON_MINOR_CI_REQUIRED, (
            "the newest declared version must be tested at a minor release"
        )

    def test_adversarial_probe_hardcoded_test_paths_rejected(self, tmp_path: Path):
        """Adversarial Probe 10: Hardcoded machine-local test paths must be caught."""
        from scripts.harness_gate import check_no_hardcoded_test_paths
        tests_dir = tmp_path / "tests"
        tests_dir.mkdir()
        (tests_dir / "test_leaky.py").write_text('TEST_FILE = "D:/analysis/nwb/real.nwb"\n', encoding="utf-8")
        violations = check_no_hardcoded_test_paths(tmp_path)
        assert len(violations) == 1
        assert "HARDCODED_TEST_PATH" in violations[0]

    # The live repository's full gate run is asserted once, with its PASS count, in
    # tests/test_every_gate_runs.py::test_the_live_repository_passes_every_gate.


class TestDocumentationDriftGates:
    """Gates 9 and 10 exist because prose cannot hold a fact true.

    docs/memory.md once claimed "exactly 105 public symbols" while the package exported 111 --
    stale within a single release cycle, in the document agents are told to read, with nothing
    failing. These probes assert the gates catch that class of drift rather than merely passing
    on a currently-clean tree.
    """

    @staticmethod
    def _scratch_repo(tmp_path: Path) -> Path:
        import shutil
        (tmp_path / "docs").mkdir(parents=True, exist_ok=True)
        for rel in ("docs/api.md", "mkdocs.yml", "README.md"):
            shutil.copy(REPO_ROOT / rel, tmp_path / rel)
        return tmp_path

    def test_clean_tree_passes_both_gates(self, tmp_path):
        from scripts.generate_api_md import check_api_md_is_generated
        repo = self._scratch_repo(tmp_path)
        assert check_documented_api_matches_all(repo) == []
        assert check_api_md_is_generated(repo) == []
        assert check_docs_version_matches_package(repo) == []

    def test_api_md_generator_drift_is_caught(self, tmp_path):
        from scripts.generate_api_md import check_api_md_is_generated
        repo = self._scratch_repo(tmp_path)
        api = repo / "docs/api.md"
        api.write_text(api.read_text(encoding="utf-8") + "\n<!-- drift -->\n", encoding="utf-8")
        violations = check_api_md_is_generated(repo)
        assert any("API_MD_DRIFT" in v for v in violations)

    def test_phantom_api_row_is_caught(self, tmp_path):
        """A reference row left behind for a symbol that no longer exists."""
        repo = self._scratch_repo(tmp_path)
        api = repo / "docs/api.md"
        api.write_text(api.read_text(encoding="utf-8")
                       + "\n| jnwb.removed_helper | function | removed_helper()<br>*gone* |\n",
                       encoding="utf-8")
        violations = check_documented_api_matches_all(repo)
        assert any("PHANTOM_API_ROW" in v and "removed_helper" in v for v in violations)

    def test_undocumented_export_is_caught(self, tmp_path):
        """An export with no reference row."""
        repo = self._scratch_repo(tmp_path)
        api = repo / "docs/api.md"
        api.write_text(api.read_text(encoding="utf-8").replace(
            "| jnwb.aggregate_to_db |", "| jnwb.NOTHERE_x |", 1), encoding="utf-8")
        violations = check_documented_api_matches_all(repo)
        assert any("UNDOCUMENTED_EXPORT" in v and "aggregate_to_db" in v for v in violations)

    def test_stale_duplicated_version_in_mkdocs_is_caught(self, tmp_path):
        import jnwb
        repo = self._scratch_repo(tmp_path)
        mk = repo / "mkdocs.yml"
        mk.write_text(mk.read_text(encoding="utf-8").rstrip()
                      + '\nextra:\n  jnwb_version: "0.0.9"\n', encoding="utf-8")
        violations = check_docs_version_matches_package(repo)
        assert any("DOCS_VERSION_MISMATCH" in v and "mkdocs.yml" in v for v in violations)
        assert jnwb.__version__ != "0.0.9"

    def test_stale_install_pin_in_prose_is_caught(self, tmp_path):
        repo = self._scratch_repo(tmp_path)
        rd = repo / "README.md"
        rd.write_text(rd.read_text(encoding="utf-8")
                      + "\npip install jnwb==0.0.9\n", encoding="utf-8")
        violations = check_docs_version_matches_package(repo)
        assert any("DOCS_VERSION_MISMATCH" in v and "README.md" in v for v in violations)

    def test_sphinx_toolchain_is_fully_removed(self):
        """Removing a toolchain means removing its config, deps, and CI leg together."""
        assert not (REPO_ROOT / "docs" / "conf.py").exists()
        assert not (REPO_ROOT / "docs" / "_static").exists()
        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        for dep in ("sphinx", "myst-parser"):
            assert dep not in pyproject, f"{dep} still declared in pyproject.toml"
        workflow = (REPO_ROOT / ".github/workflows/workflow.yml").read_text(encoding="utf-8")
        assert "sphinx" not in workflow.lower(), "CI still runs a sphinx build"

    def test_no_hardcoded_symbol_counts_remain_in_prose(self):
        """The original defect: a symbol count written into documentation."""
        import re
        pattern = re.compile(r"\b\d{2,4}\s+(?:public\s+|exported\s+)?symbols\b", re.IGNORECASE)
        offenders = []
        for path in [REPO_ROOT / "README.md", *sorted((REPO_ROOT / "docs").glob("*.md"))]:
            for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if pattern.search(line):
                    offenders.append(f"{path.name}:{line_no}: {line.strip()}")
        assert offenders == [], (
            "hardcoded symbol counts found; state the invariant and let gate 9 check it "
            "instead: " + "; ".join(offenders))


class TestGateNumberingIntegrity:
    """A gate report that cites "Gate 9" must name exactly one gate.

    The original defect: docstring numbers drifted from the preflight sequence until
    "Gate 9" named both the API-set-equality gate and the Python-target gate, and
    "Gate 2", "Gate 3" and "Gate 6" were each used twice. Numbers are only meaningful
    if they are unique, so the numbering is checked rather than asserted.
    """

    @staticmethod
    def _numbered_gates() -> dict[int, str]:
        """Map gate number -> function name, read from the gate modules' docstrings."""
        import re

        paths = [REPO_ROOT / "scripts" / "harness_gate.py",
                 *sorted((REPO_ROOT / "scripts" / "gates").glob("*.py"))]
        found: dict[int, list[str]] = {}
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                doc = ast.get_docstring(node) or ""
                match = re.match(r"Gate (\d+)\b", doc)
                if match:
                    found.setdefault(int(match.group(1)), []).append(node.name)
        duplicates = {n: names for n, names in found.items() if len(names) > 1}
        assert duplicates == {}, f"gate number reused by more than one gate: {duplicates}"
        return {n: names[0] for n, names in found.items()}

    def test_gate_numbers_are_unique(self):
        self._numbered_gates()

    def test_gate_numbers_are_contiguous_from_one(self):
        numbers = sorted(self._numbered_gates())
        assert numbers == list(range(1, len(numbers) + 1)), (
            f"gate numbers must be contiguous from 1; got {numbers}"
        )

    @staticmethod
    def _runner_order() -> list[str]:
        """The check each gate runs, in the order the runner runs them, read from GATES.

        These two tests searched `run_full_preflight`'s source text for ``name()``. That worked
        while the runner was a straight line of calls, and stopped working on 2026-09-19 when it
        became a table so that one failing gate could no longer stop the rest. The invariant is
        unchanged -- the number is the execution position -- but `GATES` is now where execution
        order lives, and reading the structure beats grepping the function that walks it.
        """
        import inspect

        from scripts import harness_gate

        known = {
            name for name in dir(harness_gate)
            if name.startswith("check_") and callable(getattr(harness_gate, name))
        }
        names = []
        for _number, run, _pass_line in harness_gate.GATES:
            # An entry is either a check wrapped by `_one`, which closes over it, or a bespoke
            # adapter that calls its checks in its body. Take the closure when there is one, and
            # otherwise read the adapter's source -- the adapter is the gate's only caller.
            closed = [
                cell.cell_contents.__name__
                for cell in (run.__closure__ or ())
                if callable(cell.cell_contents) and cell.cell_contents.__name__ in known
            ]
            if closed:
                names.extend(closed)
                continue
            body = inspect.getsource(run)
            names.extend(sorted(
                (name for name in known if f"{name}()" in body),
                key=lambda n: body.find(f"{n}()"),
            ))
        return names

    def test_gate_numbers_follow_preflight_execution_order(self):
        """The number IS the position in the runner's table, not a free label."""
        numbered = self._numbered_gates()
        order = self._runner_order()
        expected = [numbered[n] for n in sorted(numbered)]
        ran = [name for name in order if name in set(numbered.values())]
        assert ran == expected, (
            "gate numbering disagrees with the runner's order:\n"
            f"  by number: {expected}\n"
            f"  by table:  {ran}"
        )

    def test_every_numbered_gate_runs_in_preflight(self):
        """An unnumbered helper is fine; a numbered gate that never runs is not."""
        order = set(self._runner_order())
        orphans = [name for name in self._numbered_gates().values() if name not in order]
        assert orphans == [], f"numbered gates absent from the runner's table: {orphans}"

    def test_the_runner_declares_exactly_the_numbered_gates(self):
        """Neither direction may drift: no unnumbered entry in the table, no gate left out."""
        from scripts import harness_gate

        numbered = self._numbered_gates()
        assert len(harness_gate.GATES) == len(numbered), (
            f"{len(harness_gate.GATES)} entries in the runner's table against "
            f"{len(numbered)} numbered gates"
        )
        assert [n for n, _, _ in harness_gate.GATES] == sorted(numbered), (
            "the table's numbers are not the docstring numbers in order"
        )


class TestImportShadowingGate:
    """JNWB-002: a user project cloned inside the library checkout shadowed itself.

    The editable install writes a .pth containing the repository root, so any top-level
    package beside jnwb/ is importable ahead of a consumer's own package of the same
    name -- silently, from any working directory. 88 of 190 importing files took the
    wrong copy and disagreed on an anatomical label. No error was raised.
    """

    def test_clean_root_passes(self, tmp_path: Path):
        from scripts.harness_gate import check_no_shadow_packages
        (tmp_path / "jnwb").mkdir()
        (tmp_path / "jnwb" / "__init__.py").write_text("", encoding="utf-8")
        (tmp_path / "docs").mkdir()
        assert check_no_shadow_packages(tmp_path) == []

    def test_adversarial_probe_cloned_user_project_rejected(self, tmp_path: Path):
        """The exact JNWB-002 shape: a consumer project cloned inside the library."""
        from scripts.harness_gate import check_no_shadow_packages
        (tmp_path / "jnwb").mkdir()
        (tmp_path / "jnwb" / "__init__.py").write_text("", encoding="utf-8")
        shadow = tmp_path / "omission"
        shadow.mkdir()
        (shadow / "__init__.py").write_text("", encoding="utf-8")
        violations = check_no_shadow_packages(tmp_path)
        assert len(violations) == 1, violations
        assert "SHADOW_PACKAGE" in violations[0] and "omission" in violations[0]

    def test_gitignored_shadow_is_still_rejected(self, tmp_path: Path):
        """.gitignore hiding it from `git status` is the reason the gate exists."""
        from scripts.harness_gate import check_no_shadow_packages
        (tmp_path / "jnwb").mkdir()
        (tmp_path / "jnwb" / "__init__.py").write_text("", encoding="utf-8")
        (tmp_path / ".gitignore").write_text("shadowlib/\n", encoding="utf-8")
        (tmp_path / "shadowlib").mkdir()
        (tmp_path / "shadowlib" / "__init__.py").write_text("", encoding="utf-8")
        assert any("shadowlib" in v for v in check_no_shadow_packages(tmp_path))

    def test_non_package_directory_is_not_flagged(self, tmp_path: Path):
        """A plain directory is harmless; only an __init__.py makes it importable."""
        from scripts.harness_gate import check_no_shadow_packages
        (tmp_path / "jnwb").mkdir()
        (tmp_path / "jnwb" / "__init__.py").write_text("", encoding="utf-8")
        (tmp_path / "artifacts").mkdir()
        (tmp_path / "artifacts" / "notes.md").write_text("x\n", encoding="utf-8")
        assert check_no_shadow_packages(tmp_path) == []

    def test_internal_root_packages_are_excluded_from_the_wheel(self):
        """scripts/ and tests/ are allowed at the root only because they never ship."""
        import tomllib

        from scripts.harness_gate import INTERNAL_ROOT_PACKAGES

        config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        find = config["tool"]["setuptools"]["packages"]["find"]
        include, exclude = find.get("include", []), find.get("exclude", [])
        assert include == ["jnwb*"], f"only jnwb may be packaged; got {include}"
        for name in INTERNAL_ROOT_PACKAGES:
            assert any(pattern.startswith(name) for pattern in exclude), (
                f"{name!r} is allowed at the repository root on the promise that it is "
                f"excluded from the distribution, but pyproject excludes {exclude}"
            )

class TestProjectIdentifierGate:
    """Gate 12 must catch a project name used as data, the 0.1.3 MCP defect."""

    @staticmethod
    def _repo(tmp_path, source):
        pkg = tmp_path / "jnwb"
        pkg.mkdir()
        (pkg / "mod.py").write_text(source, encoding="utf-8")
        return tmp_path

    def test_catches_project_table_used_as_default(self, tmp_path):
        from scripts.harness_gate import check_no_project_identifiers_in_code

        repo = self._repo(tmp_path, "def f(t):\n    if 'omission_glo_passive' in t:\n        return 1\n")
        v = check_no_project_identifiers_in_code(repo)
        assert len(v) == 1 and "omission_glo_passive" in v[0]

    def test_catches_project_name_in_identifier(self, tmp_path):
        from scripts.harness_gate import check_no_project_identifiers_in_code

        repo = self._repo(tmp_path, "omission_window = (0, 1)\n")
        assert len(check_no_project_identifiers_in_code(repo)) == 1

    def test_docstrings_and_comments_pass(self, tmp_path):
        from scripts.harness_gate import check_no_project_identifiers_in_code

        source = (
            '"""Promoted from omission.jnwb_ext."""\n'
            "# history: came from the omission project\n"
            "def f():\n"
            '    """Omission-era helper."""\n'
            "    return 1\n"
        )
        assert check_no_project_identifiers_in_code(self._repo(tmp_path, source)) == []

    def test_the_removed_legacy_env_name_in_code_is_a_violation(self, tmp_path):
        from scripts.harness_gate import check_no_project_identifiers_in_code

        v = check_no_project_identifiers_in_code(self._repo(tmp_path, "LEGACY = 'OMISSION_NWB_DIR'\n"))
        assert len(v) == 1 and "OMISSION_NWB_DIR" in v[0]

    def test_live_package_is_clean(self):
        from scripts.harness_gate import check_no_project_identifiers_in_code

        assert check_no_project_identifiers_in_code() == []


class TestHarnessResetContracts:
    """Deterministic tests for generalized harness reset structure and invariants."""

    def test_the_process_skill_exists_outside_the_shipped_tree(self):
        assert PROCESS_SKILL.exists(), f"{PROCESS_SKILL} must exist"
        text = PROCESS_SKILL.read_text(encoding="utf-8")
        assert "F -> R -> A -> V -> S" in text
        assert "High freedom in hypothesis generation; zero freedom in project-fact completion" in text

        assert not (REPO_ROOT / "skills" / "jnwb-fact-action").exists(), (
            "the process skill is back in the shipped skills/ tree"
        )
        router_text = (REPO_ROOT / "skills" / "jnwb" / "SKILL.md").read_text(encoding="utf-8")
        assert "jnwb-fact-action" not in router_text, (
            "the shipped router routes to a skill that does not ship"
        )

    def test_all_referenced_domain_skills_exist(self):
        skills_dir = REPO_ROOT / "skills"
        assert skills_dir.exists()
        skill_names = {d.name for d in skills_dir.iterdir() if d.is_dir()}

        # Verify the domain skills plus the router
        expected = {
            "jnwb",
            "jnwb-nwb-data",
            "jnwb-spiking",
            "jnwb-lfp-spectral",
            "jnwb-statistics",
            "jnwb-population",
            "jnwb-connectivity",
            "jnwb-figures",
        }
        assert expected.issubset(skill_names), f"Missing expected skills: {expected - skill_names}"

    def test_mandatory_authority_loading_order_delegates_to_the_canonical_authority(self):
        """The skill points at the one loading order; it does not carry a second one.

        This asserted that five hardcoded strings appeared in the file, which passed whenever the
        text matched that literal, whatever the order meant -- and it green-lit precisely the
        five-source list that was wrong. This was the fourth instance of the same proxy failure:
        "these strings appear" was the proxy, "the skill delegates the order" is the invariant.
        Ruled 2026-09-19 (candidate C).
        """
        skill_text = PROCESS_SKILL.read_text(
            encoding="utf-8"
        )
        section = self._loading_order_section(skill_text)

        # The directive is the FIRST paragraph, by position. Selecting it by "contains must"
        # let a later paragraph carrying `MUST` and a mention of the section pass while the
        # real directive was gone; `\bMUST\b` also matches `MUST NOT`, so a repudiation of the
        # pointer read as the pointer. Position cannot be gamed by adding prose further down.
        paragraphs = [p for p in re.split(r"\n\s*\n", section.strip()) if p.strip()]
        assert paragraphs, (
            f"the skill's loading-order section is empty. It says:\n{section[:400]}"
        )
        directive = paragraphs[0]
        assert re.search(r"\b(MUST|must)\b", directive), (
            f"the skill's loading-order section opens with no requirement:\n{directive[:400]}"
        )
        assert not re.search(r"\b(MUST NOT|must not|obsolete|superseded|do not use)\b", directive), (
            "the loading directive negates or retires the authority it should delegate to:\n"
            f"{directive[:400]}"
        )
        target = self._canonical_section_reference(directive)
        assert target, (
            "the skill's loading directive does not point at a section of AGENTS.md, which is the "
            f"sole loading-order authority. The directive says:\n{directive[:400]}"
        )

        # Resolve the pointer. The skill said "§3" while nothing checked that AGENTS.md's §3 is
        # the loop; renumbering AGENTS.md left the skill pointing at whatever landed there.
        agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        heading = re.search(rf"(?m)^## {re.escape(target)}\. (.+)$", agents)
        assert heading, (
            f"the skill points at AGENTS.md §{target}, which has no such numbered section"
        )
        assert "Loop" in heading.group(1), (
            f"the skill points at AGENTS.md §{target}, which is {heading.group(1)!r}, not the Loop "
            "that carries Prepare's loading order"
        )

        # Scan the WHOLE skill, not §2: moving the order into §4 and leaving a decoy §2 must not pass.
        # Accept dashes and asterisks as well as numerals -- an ordered list written with bullets
        # is still a second copy of the order.
        enumerated = re.findall(
            r"(?m)^\s*(?:\d+\.|[-*])\s+`?(artifacts/\w+\.md|AGENTS\.md)`?", skill_text
        )
        assert not enumerated, (
            "the skill carries its own ordered source list again. A second copy of the order is "
            f"the mechanism that produced the stale five-source list: {enumerated}"
        )

    def test_the_canonical_loading_order_reaches_every_slot_in_order(self):
        """Delegation is only worth having if the target order is complete AND ordered.

        This asserted five substrings were present -- a membership check, which is the same
        "these strings appear" proxy the commit retiring it claimed to remove, reinstated one
        file over. A later edit scrambled Prepare's order and negated it outright; both passed. An order
        is a sequence, so the assertion is on indices.
        """
        agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        prepare = agents.split("- **Prepare**", 1)[1].split("- **Review**", 1)[0]

        assert not re.search(r"\b(do NOT load|do not load|must not load)\b", prepare), (
            f"Prepare tells the reader not to load its own list:\n{prepare[:400]}"
        )

        # The order Prepare must state. `goal` before `fact` is the substantive part: a fact is
        # not proof that state satisfies the goal, so the goal is read first.
        expected = [
            "AGENTS.md",
            "artifacts/goal_stack.md",
            "artifacts/fact_stack.md",
            "artifacts/state.md",
            "artifacts/open_stack.md",
            "artifacts/todo_stack.md",
        ]
        positions = {}
        for source in expected:
            index = prepare.find(source)
            assert index >= 0, (
                f"AGENTS.md §3 Prepare never loads {source}, so a packet following it cannot rank "
                "a slot it never reads"
            )
            positions[source] = index
        actual = sorted(expected, key=positions.get)
        assert actual == expected, (
            "AGENTS.md §3 Prepare loads its sources out of order:\n"
            f"  declared: {expected}\n  found:    {actual}"
        )

    @staticmethod
    def _prepare_block() -> str:
        agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        return agents.split("- **Prepare**", 1)[1].split("- **Review**", 1)[0]

    def test_prepare_loads_the_ruling_the_goal_is_subject_to(self):
        """`artifacts/goal_stack.md` declares itself subject to a file no loading order loaded.

        `direction.md:3-4` calls itself a ruling of record and `goal_stack.md:4` submits to it, but
        AGENTS.md named it nowhere -- so once §3 became the *sole* loading-order authority,
        an agent following the sole authority never read a ruling of record. Position matters as
        much as presence: a ruling the goal is subject to and that is read after the goal cannot
        change how the goal is read.
        """
        prepare = self._prepare_block()
        direction = prepare.find("artifacts/direction.md")
        goal = prepare.find("artifacts/goal_stack.md")
        assert direction >= 0, (
            "AGENTS.md §3 Prepare does not load artifacts/direction.md, which artifacts/goal_stack.md "
            "declares itself subject to. That is the gap: the sole loading-order authority omits a "
            f"ruling of record.\n{prepare[:600]}"
        )
        assert goal >= 0 and direction < goal, (
            "Prepare loads artifacts/goal_stack.md before the ruling it is subject to"
        )
        assert (REPO_ROOT / "artifacts" / "direction.md").is_file(), (
            "Prepare names artifacts/direction.md and the file is not there"
        )

    def test_prepare_requires_the_baseline_check_before_it_reads_anything(self):
        """The provisioner is the unreliable part, so the packet must check.

        Asserted structurally rather than by looking for a sentence. The order is the claim: a
        baseline check placed after the loading list is a check a packet performs having already
        read, cited and reasoned about the wrong tree, which is precisely what happened three
        times. Membership alone would pass that arrangement.
        """
        prepare = self._prepare_block()
        read_head = prepare.find("git rev-parse HEAD")
        loading = prepare.find("load, in order")
        assert read_head >= 0, (
            f"AGENTS.md §3 Prepare no longer tells a packet to read HEAD:\n{prepare[:600]}"
        )
        assert loading >= 0, "Prepare no longer has a loading list"
        assert read_head < loading, (
            "Prepare checks the baseline after loading the authorities. A packet that reads first "
            "has already cited the wrong tree by the time it finds out."
        )
        assert "--ff-only" in prepare, (
            "Prepare states the problem and not the remedy; `git merge --ff-only` is the one that "
            "works and it is the remedy recorded for the stale-baseline failure"
        )
        assert re.search(r"Never\s+`git reset --hard`", prepare), (
            "Prepare no longer rules out `git reset --hard`. It is the remedy an agent reaches "
            "for under time pressure and it discards whatever the tree was carrying."
        )

    def test_the_packet_contract_requires_a_baseline_commit(self):
        """The field a packet checks, and it is a field of its own.

        `OBSERVED BASELINE` records the behaviour a packet reproduced; it is silent on whether it
        reproduced it on the right tree, which is how the stale-baseline failure survived three fan-outs with the
        contract already carrying that field. Both fields, and the procedure in exactly one place.
        """
        skill_text = PROCESS_SKILL.read_text(
            encoding="utf-8"
        )
        assert "BASELINE COMMIT:" in skill_text, (
            "the delegation packet contract has no BASELINE COMMIT field, so a packet is never "
            "told which tree it was written against"
        )
        assert "OBSERVED BASELINE:" in skill_text, (
            "BASELINE COMMIT replaced OBSERVED BASELINE rather than joining it; they record "
            "different things"
        )
        # One home. The skill delegating to §3 is the repair for the stale-copy failure; a skill that
        # re-states the remedy is a second copy that will drift from the first.
        assert "--ff-only" not in skill_text, (
            "the skill carries its own copy of the baseline remedy. AGENTS.md §3 Prepare is where "
            "that procedure lives; a second copy is the mechanism the stale-copy failure was caused by."
        )

    def test_the_packet_contract_requires_an_acceptance_that_can_fail(self):
        """An acceptance a scoped selector satisfies is not an acceptance.

        Five lanes ran under a packet template whose acceptance was the harness gate plus the
        packet's own test module. Both passed while a cross-module reservation was violated --
        only the whole suite caught it. The contract now has to say so, because the alternative
        is that every future dispatcher rediscovers it the same way.

        Asserted on meaning rather than on a phrase: the rule must tie the whole-suite
        requirement to test-file scope, so a packet that cannot add a test file is not forced
        to run everything and the rule stays proportionate."""
        skill_text = PROCESS_SKILL.read_text(
            encoding="utf-8"
        )
        assert "ACCEPTANCE:" in skill_text, "the packet contract lost its ACCEPTANCE field"
        section = skill_text.split("## 5. Delegation Protocol", 1)[1].split("\n## ", 1)[0]
        # On the sentence, not on the words. The first version of this test asserted that
        # "whole-suite" and "test file" appear somewhere in the file; the paragraph states each
        # twice, so deleting the rule left the words behind and two mutants survived. A rule is a
        # sentence that says a thing, and both halves have to be in it.
        sentences = re.split(r"(?<=\.)\s+", " ".join(section.split()))
        rule = [
            s for s in sentences
            if "ACCEPTANCE" in s and re.search(r"whole[- ]suite", s, re.IGNORECASE)
        ]
        assert len(rule) == 1, (
            "the packet contract has no single sentence requiring a whole-suite run as part of "
            "ACCEPTANCE, so an acceptance of 'the harness gate and my own test module' is still "
            f"contract-conformant -- which is what let a cross-module reservation be violated "
            f"with both of those green (matched {len(rule)} candidate sentences)"
        )
        assert re.search(r"test file", rule[0], re.IGNORECASE), (
            "the whole-suite requirement is stated without its scope. It applies to packets whose "
            "ALLOWED SCOPE can reach a test file; stated unconditionally it means 'always run "
            "everything', which is disproportionate and gets relaxed away rather than obeyed"
        )

    @staticmethod
    def _canonical_section_reference(directive: str) -> "str | None":
        """The AGENTS.md section number a directive delegates to, or None."""
        match = re.search(r"`?AGENTS\.md`?\s*(?:§|section\s*)(\d+)", directive)
        return match.group(1) if match else None

    @staticmethod
    def _loading_order_section(skill_text: str) -> str:
        """The skill's loading-order section, found by HEADING TEXT rather than by number.

        Matching `## 2.` let an order moved to §4 pass while a decoy §2 stayed behind. The section
        is identified by what it is called, and the next `##` at any number ends it.
        """
        # `[^\n]*` for the heading line, not `.*` -- under re.S a dot crosses newlines and the
        # heading match swallows the file, leaving an empty body. SKILL.md is CRLF, so the body
        # is normalised before it is split into paragraphs.
        match = re.search(
            r"(?mi)^##+ [\d.]*\s*[^\n]*Authority Loading Order[^\n]*\n(.*?)(?=^##+ )",
            skill_text,
            re.S,
        )
        assert match, (
            "the skill has no Authority Loading Order section; the sweep is wrong, or the section "
            "was renamed, and either way this test cannot report on what it did not find"
        )
        return match.group(1).replace("\r\n", "\n")

    def test_fact_stack_human_authorization_rule_preserved_in_instructions(self):
        fact_stack = (REPO_ROOT / "artifacts" / "fact_stack.md").read_text(encoding="utf-8")
        assert "Human-authorized durable facts" in fact_stack
        assert "Hamm" in fact_stack

        skill_text = PROCESS_SKILL.read_text(encoding="utf-8")
        assert "fact_stack.md` is strictly human-authorized" in skill_text

    @staticmethod
    def _roles_agents_md_enumerates(agents_md: str) -> "set[str] | None":
        """The role names AGENTS.md's `artifacts/agents/` row lists, or None if it lists none.

        The role set had three homes -- the directory, the `ROLE:` enum, and AGENTS.md's
        map -- and the check below read the first two. Renaming a role in AGENTS.md reproduced
        the drift with the suite green, which is how the drift came to be closed `repaired` on a guard that
        could not catch its return.

        The row is found by the path it documents rather than by line number or table position,
        and an empty result is distinguished from a missing row: AGENTS.md is a router, so a row
        that points at the directory instead of copying its contents is the *better* state and
        must not read as a drifted one. What may not happen is a row that lists roles and lists
        them wrongly.
        """
        row = next(
            (line for line in agents_md.splitlines() if "artifacts/agents/" in line),
            None,
        )
        assert row is not None, (
            "AGENTS.md no longer mentions artifacts/agents/ at all. This check reports on the row "
            "it finds, so a missing row would silently make it vacuous -- which is the defect it "
            "exists to close, one level up."
        )
        # The ENUMERATION, not every code span on the line. Taking all backticked tokens was
        # tried and is wrong: the same row says "(`role` $\\perp$ `domain`)", so the naive read
        # returns eight names for six roles and fails on a correct tree. An enumeration is a run
        # of code spans joined by commas, so that is what is matched, and a lone span is not one.
        token = r"`[a-z][a-z0-9-]*`"
        runs = re.findall(rf"{token}(?:\s*,\s*(?:and\s+)?{token})+", row)
        if not runs:
            return None
        longest = max(runs, key=lambda run: run.count("`"))
        return set(re.findall(r"`([a-z][a-z0-9-]*)`", longest))

    def test_role_definitions_exist_and_role_domain_orthogonal(self):
        expected_roles = {"authority", "critic", "actor", "verifier", "docs-harness",
                          "jnwb-developer"}
        agents_dir = REPO_ROOT / "artifacts" / "agents"
        assert agents_dir.exists()

        existing_role_files = {p.stem for p in agents_dir.glob("*.md")}
        assert expected_roles == existing_role_files, f"Role files mismatch: {existing_role_files ^ expected_roles}"

        # The ROLE enum in the delegation contract was a field name nothing read: a role
        # could be added here and never offered to a dispatcher, or listed there and have
        # no definition to load. Both halves now have to agree.
        skill_text = PROCESS_SKILL.read_text(encoding="utf-8")
        enum_line = re.search(r"^ROLE:\s*(.+)$", skill_text, re.MULTILINE)
        assert enum_line, "the process skill has no ROLE: enum to validate"
        enumerated = {r.strip() for r in enum_line.group(1).split("|")}
        assert enumerated == existing_role_files, (
            f"ROLE enum and artifacts/agents/ disagree: {enumerated ^ existing_role_files}"
        )

        # The third home. Renaming a role in AGENTS.md left both assertions above green.
        agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        listed = self._roles_agents_md_enumerates(agents_md)
        if listed is not None:
            assert listed == existing_role_files, (
                "AGENTS.md's artifacts/agents/ row and the directory disagree: "
                f"{listed ^ existing_role_files}. AGENTS.md names {sorted(listed)}; the files on "
                f"disk are {sorted(existing_role_files)}. Either the row is stale or a role was "
                "renamed in one home and not the others: this is the drift that "
                "this assertion exists to stop recurring."
            )

        # Roles must be domain-orthogonal and consume domain skills
        for role in expected_roles:
            role_text = (agents_dir / f"{role}.md").read_text(encoding="utf-8")
            assert "domain skill" in role_text.lower(), f"Role {role} must reference domain skill consumption"
            assert "role" in role_text.lower()

    #: The live row's shape, so the cases below are variations on something real rather than on a
    #: guess about what AGENTS.md looks like.
    _ROLE_ROW = (
        "| `artifacts/agents/` | Portable role definitions: `authority`, `critic`, `actor`, "
        "`verifier`, `docs-harness`, `jnwb-developer`. Decoupled from domain skills "
        "(`role` $\\perp$ `domain`). Parameterized via delegation packets |"
    )

    def test_the_role_row_reader_ignores_code_spans_that_are_not_the_list(self):
        """`role` and `domain` are code-spanned on the same line and are not roles.

        Reading every backticked token returns eight names for six roles, so the check would fail
        on a correct tree -- and the repair for that is a real one, not an intersection with the
        directory, which would drop a renamed role and make the whole check vacuous.
        """
        assert self._roles_agents_md_enumerates(self._ROLE_ROW) == {
            "authority", "critic", "actor", "verifier", "docs-harness", "jnwb-developer",
        }

    def test_a_role_renamed_only_in_agents_md_is_detected(self):
        """THE DISCRIMINATOR for the third home. This is the edit that used to leave the suite green."""
        renamed = self._ROLE_ROW.replace("`verifier`", "`checker`")
        found = self._roles_agents_md_enumerates(renamed)
        on_disk = {p.stem for p in (REPO_ROOT / "artifacts" / "agents").glob("*.md")}
        assert found != on_disk, (
            "AGENTS.md renaming `verifier` to `checker` was not detected as a disagreement with "
            f"artifacts/agents/; the reader returned {found}"
        )
        assert "checker" in found and "verifier" not in found

    def test_a_role_dropped_only_in_agents_md_is_detected(self):
        """The original shape of the drift: five names in AGENTS.md where six files exist."""
        dropped = self._ROLE_ROW.replace(", `jnwb-developer`", "")
        found = self._roles_agents_md_enumerates(dropped)
        assert found == {"authority", "critic", "actor", "verifier", "docs-harness"}

    def test_a_row_that_points_instead_of_listing_is_allowed(self):
        """A router that stops copying the directory is the better state, not a drifted one."""
        pointer = "| `artifacts/agents/` | Portable role definitions, one file per `role` |"
        assert self._roles_agents_md_enumerates(pointer) is None

    def test_a_missing_row_is_a_failure_and_not_a_vacuous_pass(self):
        """The reader must not go quiet when the thing it reads disappears.

        A sweep that finds nothing reports nothing, which is indistinguishable from a clean tree
        -- the shape of a sweep that goes quiet, and the reason this reader asserts before it parses.
        """
        with pytest.raises(AssertionError, match="no longer mentions artifacts/agents/"):
            self._roles_agents_md_enumerates("| `skills/` | Task skills |")

    def test_actor_cannot_be_sole_verifier_contract(self):
        skill_text = PROCESS_SKILL.read_text(encoding="utf-8")
        assert "actor" in skill_text and "sole verifier" in skill_text

        actor_text = (REPO_ROOT / "artifacts" / "agents" / "actor.md").read_text(encoding="utf-8")
        assert "Cannot Be Sole Verifier" in actor_text

        verifier_text = (REPO_ROOT / "artifacts" / "agents" / "verifier.md").read_text(encoding="utf-8")
        assert "Independent Verification" in verifier_text

    def test_roles_are_vendor_neutral_and_project_neutral(self):
        agents_dir = REPO_ROOT / "artifacts" / "agents"
        forbidden_vendors = ["claude", "sonnet", "haiku", "opus", "openai", "gpt-", "gemini"]
        forbidden_projects = ["omission"]

        for md in agents_dir.glob("*.md"):
            text = md.read_text(encoding="utf-8").lower()
            for v in forbidden_vendors:
                assert v not in text, f"Role {md.name} contains vendor/model name {v!r}"
            for p in forbidden_projects:
                assert p not in text, f"Role {md.name} contains downstream project name {p!r}"

    def test_delegation_packet_and_return_contracts_exist(self):
        skill_text = PROCESS_SKILL.read_text(encoding="utf-8")
        packet_fields = [
            "ROLE:", "DOMAIN SKILL:", "GOAL:", "TODO ITEM:", "AUTHORITIES:",
            "RELEVANT FACTS:", "OBSERVED BASELINE:", "INVARIANTS:",
            "ALLOWED SCOPE:", "ACCEPTANCE:", "STOP CONDITIONS:",
        ]
        for field in packet_fields:
            assert field in skill_text, f"Missing delegation packet field {field}"

        return_fields = [
            "RESULT:", "CLAIMS:", "SMALLEST ACTION:", "VERIFICATION:", "UNRESOLVED:",
        ]
        for field in return_fields:
            assert field in skill_text, f"Missing return contract field {field}"

    def test_conflicting_conclusions_require_evidence_reconciliation(self):
        skill_text = PROCESS_SKILL.read_text(encoding="utf-8")
        assert "Evidence Reconciliation" in skill_text
        assert "never through voting" in skill_text


class TestGate14InternalProcessVocabulary:
    """Gate 14 must catch the mechanism and not the word.

    06-02 retired a rule that banned "agent" from `docs/`; it was already broken by four
    published pages the day it was written, because agents, skills and routing are public jnwb
    capabilities. The replacement gates phrases that are internal by construction. Both halves
    are load-bearing and both are tested here: the terms it catches, and the terms it must not.
    """

    @staticmethod
    def _docs(tmp_path: Path, **pages: str) -> Path:
        docs = tmp_path / "docs"
        docs.mkdir()
        for name, body in pages.items():
            (docs / f"{name}.md").write_text(body, encoding="utf-8")
        skill = tmp_path / "skills" / "jnwb"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("A clean skill.\n", encoding="utf-8")
        return tmp_path

    def test_a_shipped_skill_is_scanned_and_the_process_skill_is_not(self, tmp_path: Path):
        """The skills ship and are published; the repository's own process skill does not."""
        root = self._docs(tmp_path, guide="A clean page.\n")
        (root / "skills" / "jnwb" / "SKILL.md").write_text(
            "Queue it on the todo stack.\n", encoding="utf-8"
        )
        internal = root / "artifacts" / "skills" / "process"
        internal.mkdir(parents=True)
        (internal / "SKILL.md").write_text("Hand the packet over.\n", encoding="utf-8")
        violations = check_internal_process_vocabulary(root)
        assert len(violations) == 1 and "skills/jnwb/SKILL.md:1" in violations[0], violations

    def test_a_shipped_skill_yaml_is_scanned(self, tmp_path: Path):
        root = self._docs(tmp_path, guide="A clean page.\n")
        (root / "skills" / "jnwb" / "agents").mkdir()
        (root / "skills" / "jnwb" / "agents" / "openai.yaml").write_text(
            "prompt: Queue it on the todo stack.\n", encoding="utf-8"
        )
        violations = check_internal_process_vocabulary(root)
        assert len(violations) == 1 and "openai.yaml:1" in violations[0], violations

    def test_an_empty_skills_tree_is_a_failure_and_not_a_pass(self, tmp_path: Path):
        root = self._docs(tmp_path, guide="A clean page.\n")
        (root / "skills" / "jnwb" / "SKILL.md").unlink()
        violations = check_internal_process_vocabulary(root)
        assert violations and "sweep is broken" in violations[0], violations

    def test_a_page_naming_a_delegation_packet_fails(self, tmp_path: Path):
        """The stated discriminator, in its stated words.

        The sentence is unchanged; what it is caught BY changed. "delegation packet" was
        removed from the term list when the bare "packet" was gated, because the bare term
        already matched it and a subsumed entry can never fire on its own. So the
        assertion is on the gate refusing the sentence, not on which entry did it -- pinning
        the entry would make this test fail for a correct narrowing of the list.
        """
        root = self._docs(tmp_path, guide="Hand the delegation packet to the next role.\n")
        violations = check_internal_process_vocabulary(root)
        assert any("packet" in v.lower() for v in violations), violations
        assert "docs/guide.md:1" in violations[0], violations

    @pytest.mark.parametrize(
        "line",
        [
            "Work is queued in the todo stack.",
            "See artifacts/problem_stack.md for defects.",
            "Run the harness gate before pushing.",
            "Each agent gets its own worktree.",
            "Three worktrees ran in parallel.",
            "The fan-out returned four reports.",
            "The docs-harness role owns this page.",
            "Dispatched to jnwb-developer.",
            "Hand the packet to the next role.",
        ],
    )
    def test_each_internal_mechanism_is_caught(self, tmp_path: Path, line: str):
        """One case per term class, so a term silently dropped from the list is visible here."""
        root = self._docs(tmp_path, page=line + "\n")
        assert check_internal_process_vocabulary(root), f"not caught: {line!r}"

    @pytest.mark.parametrize(
        "line",
        [
            "An AI agent can call every operation a researcher can.",
            "Load the skill that covers the work before doing it.",
            "Routing sends spectral questions to the LFP skill.",
            "Use `read_nwb` for repository data roots in batch jobs.",
            "`jrsa(..., batch_size=None)` controls the chunk size.",
            "The authority loading order is documented for agent use.",
            "The actor in a two-party protocol is the caller.",
        ],
    )
    def test_public_capability_language_is_not_caught(self, tmp_path: Path, line: str):
        """THE 06-02 DEFECT. Every line here is the kind the retired rule failed on.

        A gate that fires on these is the old proxy rebuilt, and it fails this test rather than
        four published pages six months later.
        """
        root = self._docs(tmp_path, page=line + "\n")
        assert check_internal_process_vocabulary(root) == [], line

    def test_no_term_is_subsumed_by_another(self):
        """A term another term already matches can never be the sole reason for a violation.

        It is not harmless: every hit is then reported twice, and the entry reads as coverage
        it does not add. This module already carries the scar -- three multi-word terms were
        silently dead while the gate reported PASS -- so the condition is asserted rather than
        watched for. "delegation packet" became subsumed the moment "packet" was gated, and was
        removed rather than left to look like a second rule.
        """
        subsumed = [
            (term, other)
            for term in INTERNAL_PROCESS_TERMS
            for other in INTERNAL_PROCESS_TERMS
            if term != other and _internal_term_pattern(other).search(term)
        ]
        assert subsumed == [], (
            f"these terms are already matched by another entry, so they can never fire "
            f"independently: {subsumed}"
        )

    def test_the_readme_is_scanned_like_a_docs_page(self, tmp_path: Path):
        """README.md is the PyPI description, the most public page there is."""
        root = self._docs(tmp_path, guide="A clean page.\n")
        (root / "README.md").write_text("Queued work: artifacts/todo_stack.md\n", encoding="utf-8")
        violations = check_internal_process_vocabulary(root)
        assert len(violations) == 1 and "README.md:1" in violations[0], violations

    def test_the_agent_entry_page_is_scanned_like_a_docs_page(self, tmp_path: Path):
        """`artifacts/agents.md` is where the README sends an agent."""
        root = self._docs(tmp_path, guide="A clean page.\n")
        (root / "artifacts").mkdir()
        (root / "artifacts" / "agents.md").write_text(
            "Adapt a role in artifacts/agents/actor.md\n", encoding="utf-8"
        )
        violations = check_internal_process_vocabulary(root)
        assert len(violations) == 1 and "artifacts/agents.md:1" in violations[0], violations

    def test_the_live_docs_tree_passes(self):
        """The four pages that legitimately describe agent-assisted use stay unedited."""
        assert check_internal_process_vocabulary(REPO_ROOT) == []
        assert (REPO_ROOT / "docs" / "agents.md").is_file(), (
            "docs/agents.md is the page the gate most needed not to break; it is gone"
        )

    def test_case_and_spacing_variants_do_not_slip_through(self, tmp_path: Path):
        """Literal matching would pass 'Delegation Packets' and 'fan out'."""
        root = self._docs(
            tmp_path,
            a="Delegation Packets are handed out.\n",
            b="The fan out covered four lanes.\n",
            c="Check the Harness  Gate output.\n",
        )
        caught = {v.split()[1].rsplit(":", 1)[0] for v in check_internal_process_vocabulary(root)}
        assert caught == {"docs/a.md", "docs/b.md", "docs/c.md"}, caught

    def test_a_term_inside_a_longer_word_is_not_a_hit(self, tmp_path: Path):
        """The word boundaries are what keep this from being a substring grep."""
        root = self._docs(tmp_path, page="The subworktreeish counter is unrelated.\n")
        assert check_internal_process_vocabulary(root) == []

    def test_a_hyphenated_compound_is_still_the_term(self, tmp_path: Path):
        """Guarding against `[\\w-]` rather than `\\w` loses exactly these spellings."""
        root = self._docs(
            tmp_path,
            a="Run it worktree-local.\n",
            b="A harness-gate-adjacent concern.\n",
        )
        caught = {v.split()[1].rsplit(":", 1)[0] for v in check_internal_process_vocabulary(root)}
        assert caught == {"docs/a.md", "docs/b.md"}, caught

    def test_an_empty_docs_tree_is_a_failure_and_not_a_pass(self, tmp_path: Path):
        """A sweep over nothing reports nothing, which reads exactly like a clean tree.

        This is the shape of a sweep over nothing, and the reason gate 8 fails on a missing file rather than skipping
        it. Without this the gate passes on any tree where `docs/` moved or the glob broke.
        """
        (tmp_path / "docs").mkdir()
        violations = check_internal_process_vocabulary(tmp_path)
        assert violations and "sweep is broken" in violations[0], violations

    def test_the_term_list_is_not_empty(self):
        """An emptied list passes every case above except this one."""
        from scripts.harness_gate import INTERNAL_PROCESS_TERMS

        assert len(INTERNAL_PROCESS_TERMS) >= 10, INTERNAL_PROCESS_TERMS
        assert "todo_stack.md" in INTERNAL_PROCESS_TERMS, (
            "todo_stack.md was dropped from the gated terms. It is the term that found the one "
            "live hit outside this gate's scope, and dropping it is the edit that makes the "
            "question go away without answering it."
        )
        for word in ("agent", "skill", "routing", "batch", "authority"):
            assert word not in INTERNAL_PROCESS_TERMS, (
                f"{word!r} is a public capability; gating it rebuilds the rule 06-02 retired"
            )


class TestGate14ProcessIdentifiersInLibrary:
    """Gate 14's second half: stack identifiers stay out of `jnwb/`, and dates and versions pass."""

    @staticmethod
    def _library(tmp_path: Path, docstring_line: str) -> Path:
        pkg = tmp_path / "jnwb"
        pkg.mkdir()
        (pkg / "module.py").write_text(
            f'"""Module summary.\n\n{docstring_line}\n"""\n\nVALUE = 1\n', encoding="utf-8"
        )
        return tmp_path

    @pytest.mark.parametrize(
        "line",
        [
            "The anchors were missing (P-12).",
            "06-55: a 32-bit request is refused.",
            "See P-C7 for why.",
            "Recorded under 0.2.4-04.",
            "Normalized by N (0.2.3-REV-07).",
            "Density-normalized (EXT-REV-003).",
            "See items/06-55 for why.",
            "Recorded under P-1000.",
            "Fixed under p-29.",
            "See items/09-23 for why.",
            "Recorded under item 15-11.",
            "Item 12-21: the planted wave.",
        ],
    )
    def test_a_seeded_identifier_fails(self, tmp_path: Path, line: str):
        violations = check_no_process_identifiers_in_library(self._library(tmp_path, line))
        assert len(violations) == 1 and "jnwb/module.py:3" in violations[0], violations

    @pytest.mark.parametrize(
        "line",
        [
            "Ruled 2026-09-23 and measured on 2026-08-08.",
            "Recorded 09-23-2026 in month-first form.",
            "Measured on 09-23 each year.",
            "Requires jnwb 0.2.6 or later.",
            "The beta band is 14-30 Hz and gamma 50-80 Hz.",
            "Deep contacts (12-15) are labelled deep.",
            "doi:10.1038/s41593-020-00744-x",
            "The P-value is two-sided.",
            "Significant at p-0.05 after correction.",
        ],
    )
    def test_dates_versions_and_ranges_pass(self, tmp_path: Path, line: str):
        assert check_no_process_identifiers_in_library(self._library(tmp_path, line)) == []

    def test_a_seeded_identifier_in_a_test_file_fails(self, tmp_path: Path):
        root = self._library(tmp_path, "Plain summary.")
        assert check_no_process_identifiers_in_library(root) == [], "the control tree must be clean"
        (root / "tests").mkdir()
        (root / "tests" / "test_planted.py").write_text('LABEL = "P-12"\n', encoding="utf-8")
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 1 and "tests/test_planted.py:1" in violations[0], violations

    def test_a_seeded_identifier_in_a_script_fails(self, tmp_path: Path):
        root = self._library(tmp_path, "Plain summary.")
        (root / "scripts").mkdir()
        (root / "scripts" / "planted.py").write_text('LABEL = "P-12"\n', encoding="utf-8")
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 1 and "scripts/planted.py:1" in violations[0], violations

    def test_every_exempt_file_exists(self):
        """An exemption that names a moved file exempts nothing, and nothing reports it."""
        from scripts.gates.vocabulary import PROCESS_ID_DATA_FILES

        for path, reason in PROCESS_ID_DATA_FILES:
            assert (REPO_ROOT / path).is_file(), path
            assert reason.strip(), path

    def test_every_exempt_literal_is_still_in_its_file(self):
        from scripts.gates.vocabulary import PROCESS_ID_DATA_LITERALS

        for path, literal, reason in PROCESS_ID_DATA_LITERALS:
            assert literal in (REPO_ROOT / path).read_text(encoding="utf-8"), (path, literal)
            assert reason.strip(), path

    def test_a_literal_exemption_covers_that_literal_in_that_file_only(self, tmp_path: Path):
        root = self._library(tmp_path, "Plain summary.")
        (root / "tests").mkdir()
        (root / "tests" / "test_fact_gate.py").write_text(
            'ITEM = "00-01"\nLABEL = "P-12"\n', encoding="utf-8")
        (root / "tests" / "test_other.py").write_text('ITEM = "00-01"\n', encoding="utf-8")
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 2, violations
        assert "tests/test_fact_gate.py:2" in violations[0] and "'P-12'" in violations[0]
        assert "tests/test_other.py:1" in violations[1]

    def test_the_pristine_library_passes(self):
        assert check_no_process_identifiers_in_library(REPO_ROOT) == []

    def test_an_empty_library_tree_is_a_failure_and_not_a_pass(self, tmp_path: Path):
        (tmp_path / "jnwb").mkdir()
        violations = check_no_process_identifiers_in_library(tmp_path)
        assert violations and "sweep is broken" in violations[0], violations

    def test_the_runner_entry_runs_it(self, tmp_path: Path, monkeypatch):
        """A check the runner never calls passes every test above and guards nothing."""
        from scripts import harness_gate
        from scripts.gates import vocabulary as vocabulary_gate

        root = self._library(tmp_path, "The anchors were missing (P-12).")
        (root / "docs").mkdir()
        (root / "docs" / "page.md").write_text("A public page.\n", encoding="utf-8")
        (root / "skills" / "jnwb").mkdir(parents=True)
        (root / "skills" / "jnwb" / "SKILL.md").write_text("A clean skill.\n", encoding="utf-8")
        (root / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [Unreleased]\n\n## [0.2.11] - 2026-10-11\n\n### Added\n\n"
            "- A planted change.\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(vocabulary_gate, "REPO_ROOT", root)
        run = dict((n, r) for n, r, _ in harness_gate.GATES)[14]
        failures = run()
        assert [header for header, _ in failures] == [
            "FAIL: Item or problem identifiers found in jnwb/, docs/, scripts/ or tests/:"
        ], failures

    @pytest.mark.parametrize("line", ["Fixed under 06-55.", "The anchors were missing (P-12)."])
    def test_a_seeded_identifier_in_a_published_page_fails(self, tmp_path: Path, line: str):
        root = self._library(tmp_path, "Module text.")
        (root / "docs" / "nested").mkdir(parents=True)
        (root / "docs" / "nested" / "page.md").write_text(f"# Page\n\n{line}\n", encoding="utf-8")
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 1 and "docs/nested/page.md:3" in violations[0], violations

    @pytest.mark.parametrize("line", ["Fixed under 06-55.", "The anchors were missing (P-12)."])
    def test_a_seeded_identifier_in_the_readme_fails(self, tmp_path: Path, line: str):
        """The most-read page carries the same obligation as `docs/`."""
        root = self._library(tmp_path, "Module text.")
        (root / "docs").mkdir()
        (root / "README.md").write_text(f"# Readme\n\n{line}\n", encoding="utf-8")
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 1 and "README.md:3" in violations[0], violations

    def test_a_seeded_identifier_in_a_readme_include_fails(self, tmp_path: Path):
        """A file the README pulls in is published as surely as the page itself."""
        root = self._library(tmp_path, "Module text.")
        (root / "mkdocs.yml").write_text(
            "markdown_extensions:\n  - pymdownx.snippets:\n      base_path: [\".\"]\n",
            encoding="utf-8",
        )
        source = root / "examples" / "tut.py"
        source.parent.mkdir(parents=True)
        source.write_text("x = 1\n# 09-999: the loop read one list.\n", encoding="utf-8")
        (root / "docs").mkdir()
        (root / "README.md").write_text(
            '# Readme\n\n```python\n--8<-- "examples/tut.py"\n```\n', encoding="utf-8"
        )
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 1 and "examples/tut.py:2" in violations[0], violations

    @staticmethod
    def _site(tmp_path: Path, include: str, base_path: str = ".") -> Path:
        """A page that pulls a source file into the published site through pymdownx.snippets."""
        root = TestGate14ProcessIdentifiersInLibrary._library(tmp_path, "Module text.")
        (root / "mkdocs.yml").write_text(
            f"markdown_extensions:\n  - pymdownx.snippets:\n      base_path: [\"{base_path}\"]\n",
            encoding="utf-8",
        )
        source = root / base_path / "examples" / "tut.py"
        source.parent.mkdir(parents=True)
        source.write_text("x = 1\n# 09-999: the loop read one list.\n", encoding="utf-8")
        (root / "docs").mkdir()
        (root / "docs" / "page.md").write_text(f"# Page\n\n```python\n{include}\n```\n", encoding="utf-8")
        return root

    @pytest.mark.parametrize(
        "include",
        ['--8<-- "examples/tut.py"', "--8<--\nexamples/tut.py\n--8<--", "-8<- 'examples/tut.py:1:2'"],
    )
    def test_a_seeded_identifier_in_an_included_file_fails(self, tmp_path: Path, include: str):
        violations = check_no_process_identifiers_in_library(self._site(tmp_path, include))
        assert len(violations) == 1 and "examples/tut.py:2" in violations[0], violations

    def test_includes_resolve_against_the_configured_base_path(self, tmp_path: Path):
        root = self._site(tmp_path, '--8<-- "examples/tut.py"', base_path="snippets")
        violations = check_no_process_identifiers_in_library(root)
        assert len(violations) == 1 and "snippets/examples/tut.py:2" in violations[0], violations

    def test_an_include_that_resolves_to_nothing_is_a_failure(self, tmp_path: Path):
        violations = check_no_process_identifiers_in_library(
            self._site(tmp_path, '--8<-- "examples/missing.py"')
        )
        assert len(violations) == 1 and "examples/missing.py" in violations[0], violations


class TestGate6RecursiveCoverage:
    """Gate 6 must see nested user-facing surfaces, not only the top level.

    An audit of this gate read its docstring instead of its globs and reported a coverage gap
    under docs/tutorials/ that did not exist -- the docstring described ``docs/*.md`` while the
    code already walked ``docs/**/*.md``. The docstring is fixed; these probes pin the actual
    surface so neither the code nor the description can drift again unnoticed.

    Genuinely unscanned at the time, and now covered: README.md, CONTRIBUTING.md,
    examples/quickstart_jnwb.py, examples/notebooks/*.ipynb, and non-numbered example modules.
    """

    TOKEN = "AXAB"          # an experiment condition token from the gate's own forbidden list

    def _plant(self, tmp_path: Path, rel: str) -> list:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# scratch surface\n{self.TOKEN}\n", encoding="utf-8")
        return check_dataset_leakage(tmp_path)

    @pytest.mark.parametrize("rel", [
        "docs/tutorials/99_planted.md",
        "docs/tutorials/deeply/nested/99_planted.md",
        "examples/tutorials/99_planted.py",
        "examples/tutorials/_support_planted.py",
        "examples/quickstart_planted.py",
        "examples/notebooks/99_planted.ipynb",
        "README.md",
        ".github/CONTRIBUTING.md",
    ])
    def test_forbidden_token_is_detected_on_every_durable_surface(self, tmp_path, rel):
        violations = self._plant(tmp_path, rel)
        assert any(rel in v for v in violations), (
            f"gate 6 did not detect {self.TOKEN} planted at {rel}; "
            f"violations={violations}")

    def test_changelog_is_exempt_and_the_exemption_is_documented(self, tmp_path):
        """An exemption must be a named decision, not a silent skip."""
        from scripts.harness_gate import DATASET_SCAN_EXEMPT
        violations = self._plant(tmp_path, "CHANGELOG.md")
        assert not any("CHANGELOG.md" in v for v in violations)
        assert "CHANGELOG.md" in DATASET_SCAN_EXEMPT
        assert DATASET_SCAN_EXEMPT["CHANGELOG.md"].strip(), "exemption must carry a reason"

    def test_docstring_matches_the_globs_it_claims(self):
        """The defect that caused the false audit finding: a docstring narrower than the code."""
        from scripts.harness_gate import check_dataset_leakage as gate
        doc = gate.__doc__ or ""
        for claim in ["docs/**/*.md", "examples/**/*.py", "jnwb/**/*.py", "skills/**/*.md"]:
            assert claim in doc, f"gate 6 docstring omits its own scanned surface: {claim}"
        assert "recursively" in doc.lower(), (
            "docstring must state that the scan is recursive; the non-recursive claim is "
            "what made an auditor believe docs/tutorials/ was unscanned")

    def test_probe_targets_correspond_to_real_repository_surfaces(self):
        """The planted-token probes above are only meaningful if these files really exist.

        Without this, a rename could leave the parametrized probes passing against paths the
        repository no longer has -- green tests covering nothing.
        """
        from scripts.harness_gate import DATASET_SCAN_ROOT_DOCS
        for rel in ["README.md", ".github/CONTRIBUTING.md", "examples/tutorials/00_your_own_file.py"]:
            assert (REPO_ROOT / rel).exists(), f"probe target missing: {rel}"
        assert "README.md" in DATASET_SCAN_ROOT_DOCS

    @pytest.mark.parametrize("rel", [
        "tests/planted_surface.py",
        "tests/deeply/nested/planted_surface.py",
        "tests/fixtures/planted_surface.json",
    ])
    def test_forbidden_token_is_detected_in_a_file_under_tests(self, tmp_path, rel):
        violations = self._plant(tmp_path, rel)
        assert any(rel in v for v in violations), (
            f"gate 6 did not detect {self.TOKEN} planted at {rel}; violations={violations}")

    def test_each_reviewed_test_plant_is_a_real_file_with_a_reason_and_is_skipped(self, tmp_path):
        """A file exempt because it carries tokens on purpose is named, exists, states its reason,
        and is the only file the scan skips: its token is not reported there."""
        from scripts.gates.docs import TESTS_PLANTED_TOKENS

        assert TESTS_PLANTED_TOKENS, "no reviewed test plant is named"
        for index, (rel, reason) in enumerate(TESTS_PLANTED_TOKENS):
            assert (REPO_ROOT / rel).is_file(), f"reviewed test plant is missing: {rel}"
            assert reason.strip(), f"reviewed test plant {rel} states no reason"
            violations = self._plant(tmp_path / str(index), rel)
            assert not any(rel in v for v in violations), violations


class TestDeclaredEnvironmentPreflight:
    """Release qualification must verify the environment it claims to qualify.

    An RC audit measured "1 failed, 1021 passed" on an interpreter lacking the declared `docs`
    tooling, where the strict-MkDocs test could not import MkDocs. The repository contract
    (pyproject `docs` extra + CI installing `.[test,docs]` on every matrix leg) was already
    correct -- the local environment was not provisioned to it. A missing extra must therefore
    fail loudly and early, not silently change what the suite measures.
    """

    def test_declared_requirements_include_the_docs_toolchain(self):
        from scripts.release_gate import declared_extra_requirements
        names = declared_extra_requirements()
        assert "mkdocs" in names, "the docs extra must declare mkdocs; a test hard-requires it"
        assert "pytest" in names

    def test_self_referential_aggregate_extra_is_not_treated_as_a_distribution(self):
        """`all = ["jnwb[mcp,torch,gpu,test,docs]"]` must not be probed as a package name."""
        from scripts.release_gate import declared_extra_requirements
        names = declared_extra_requirements(extras=("all",))
        assert not any(n.startswith("jnwb") for n in names), names

    def test_version_specifiers_and_markers_are_stripped(self):
        from scripts.release_gate import declared_extra_requirements
        for name in declared_extra_requirements():
            assert not any(ch in name for ch in "<>=!~[; "), f"unparsed specifier: {name!r}"

    def test_missing_distribution_is_reported(self, monkeypatch):
        import scripts.release_gate as rg
        from importlib.metadata import PackageNotFoundError

        def fake_distribution(name):
            if name == "mkdocs":
                raise PackageNotFoundError(name)
            return object()

        monkeypatch.setattr("importlib.metadata.distribution", fake_distribution)
        assert "mkdocs" in rg.verify_declared_environment()

    def test_fully_provisioned_interpreter_reports_nothing_missing(self, monkeypatch):
        """On an interpreter carrying the declared tooling, the preflight is silent."""
        import scripts.release_gate as rg

        monkeypatch.setattr("importlib.metadata.distribution", lambda name: object())
        assert rg.verify_declared_environment() == []


# ------------------------------------------------- gate 15: coordination stack form

#: An open stack with both tables well formed and of different widths, so a row moving
#: between them acquires the wrong shape.
CLEAN_OPEN_STACK = """# Open stack

## Open

| ID | Problem | Found by |
|---|---|---|
| P-1 | A defect | this session |

## Closed

| ID | Problem | Disposition | Evidence |
|---|---|---|---|
| P-2 | Another defect | `repaired` | A receipt |
"""

#: An item whose declared write set names files. Nothing here is a directory.
CLEAN_TODO_STACK = """# 0.2.6

### 06-01 An ordinary item

Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/harness_gate.py`, `tests/test_one.py`.
Body text that says what the item does.
"""


def _stack_tree(tmp_path: Path, todo: str, problem: str) -> Path:
    root = tmp_path / "tree"
    (root / "artifacts").mkdir(parents=True)
    (root / "artifacts" / "todo_stack.md").write_text(todo, encoding="utf-8")
    (root / "artifacts" / "open_stack.md").write_text(problem, encoding="utf-8")

    # Gate 15 also resolves the generation closure against the tree, so a tree carrying only the
    # two stacks reports four closure violations and every table-shape test here counts five
    # findings where it asserts one. The closure is a property of the real repository, not of a
    # constructed stack, so the fixture satisfies it and each test is left measuring the one
    # thing it is named after.
    #
    # Built FROM `GENERATED_FROM` rather than from a hard-coded list: a fixture listing the
    # paths itself is one more file pointing at other files, and it would go stale silently the
    # next time the closure gains an entry -- which is the defect the closure exists to catch.
    for entry in GENERATED_FROM:
        for relative in (entry["generator"], entry["derived"], *entry["sources"]):
            if relative.startswith("<"):
                continue  # a described trigger, e.g. a HEAD move, not a path
            target = root / relative
            if relative.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("", encoding="utf-8")
    return root


class TestGate15DeclaredWriteSetsAreComparable:
    """37 of 60 items named a bare directory, 31 of them the same one.

    Two agents may run at once exactly when their `Writes` sets are provably disjoint, so an
    item declaring a directory is mutually exclusive with everything that touches the tree.
    The stack declared a maximum parallelism of one across more than half its work, and the
    cost was paid per dispatch rather than seen.
    """

    def test_the_live_stack_passes(self):
        """The selector must pass pristine before any failure of it can be read as a kill."""
        assert check_stack_form_consistency() == []

    def test_a_bare_directory_in_a_writes_field_is_rejected(self, tmp_path: Path):
        seeded = CLEAN_TODO_STACK.replace("`tests/test_one.py`", "`tests/`")
        found = check_stack_form_consistency(_stack_tree(tmp_path, seeded, CLEAN_OPEN_STACK))
        assert len(found) == 1, found
        # The line number is asserted too: a report that cannot point at the field is not
        # actionable, and the field starts on the stack's sixth line.
        assert "`tests/`" in found[0] and "todo_stack.md:6" in found[0], found

    def test_a_glob_is_not_a_bare_directory(self, tmp_path: Path):
        """`tests/test_*.py` conflicts honestly with `tests/test_one.py`; `tests/` conflicts with everything.

        The glob covers no integration path: `docs/*.md` would, and is reported by its own test.
        """
        seeded = CLEAN_TODO_STACK.replace("`tests/test_one.py`", "`tests/test_*.py`")
        assert check_stack_form_consistency(_stack_tree(tmp_path, seeded, CLEAN_OPEN_STACK)) == []

    def test_a_directory_named_in_prose_is_not_reported(self, tmp_path: Path):
        """The false positive a fixed-width field boundary produced, kept as a live case.

        Bounding the field at 220 characters reported two items whose fields were clean and
        whose *prose* named a directory -- one case discussing `tests/`, and another naming the
        cache directory it exists to exclude. Both items were correct. A check that fires on
        prose is worse than no check: it teaches its reader to dismiss the output, which is
        how the one real violation gets waved through.
        """
        prose = CLEAN_TODO_STACK + """
### 06-02 An item whose prose names directories

Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/release_gate.py`.
This item discusses `tests/` at length, and names the `artifacts/developer/.cache/`
directory that it exists to exclude. Neither is a declared write set.
"""
        assert check_stack_form_consistency(_stack_tree(tmp_path, prose, CLEAN_OPEN_STACK)) == []

    def test_the_rule_quoted_in_a_code_span_is_not_read_as_a_field(self, tmp_path: Path):
        """The defect this check shipped with, found before it was committed.

        The stack states its own rule, so `` `Writes:` `` occurs inside a code span. A scanner
        that treats that as a field label begins mid-span, has its backtick parity inverted
        from that point on, and pairs the gaps *between* code spans instead of the spans. On
        the live stack two such labels swallowed 12,488 and 11,377 characters to the end of
        the file -- and the check still reported zero violations, not because the stack was
        clean but because it had stopped looking at code spans at all.
        """
        from scripts.harness_gate import _writes_fields

        quoting = CLEAN_TODO_STACK + """
### 06-03 An item that states the rule

Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/release_gate.py`.
**Check A.** No `Writes:` field may contain a code span ending in `/`, because a bare
directory such as `docs/` cannot be compared against `docs/api.md`.
"""
        fields = _writes_fields(quoting)
        # Two real fields, not three: the quoted label declares nothing.
        assert len(fields) == 2, fields
        # And neither ran past its own paragraph into the sentence that states the rule.
        assert all("Check A" not in text for _, text in fields), fields
        assert check_stack_form_consistency(
            _stack_tree(tmp_path, quoting, CLEAN_OPEN_STACK)
        ) == []

    def test_a_missing_todo_stack_is_reported_rather_than_passing(self, tmp_path: Path):
        root = _stack_tree(tmp_path, CLEAN_TODO_STACK, CLEAN_OPEN_STACK)
        (root / "artifacts" / "todo_stack.md").unlink()
        found = check_stack_form_consistency(root)
        assert any("todo_stack.md is missing" in line for line in found), found

    def test_a_stack_with_no_fields_is_reported_rather_than_passing(self, tmp_path: Path):
        """A sweep that finds nothing reads exactly like a clean stack."""
        root = _stack_tree(tmp_path, "# 0.2.6\n\nNo items.\n", CLEAN_OPEN_STACK)
        found = check_stack_form_consistency(root)
        assert any("the sweep is broken" in line for line in found), found

    def test_a_missing_open_stack_is_reported_rather_than_passing(self, tmp_path: Path):
        root = _stack_tree(tmp_path, CLEAN_TODO_STACK, CLEAN_OPEN_STACK)
        (root / "artifacts" / "open_stack.md").unlink()
        found = check_stack_form_consistency(root)
        assert any("open_stack.md is missing" in line for line in found), found

    def test_an_open_stack_with_prose_and_no_table_passes(self, tmp_path: Path):
        """The release state: no table row. Gate 15 checks the shape of tables, not that one
        exists, so an open stack of prose alone is clean."""
        root = _stack_tree(tmp_path, CLEAN_TODO_STACK, "# Open stack\n\nNothing open.\n")
        assert check_stack_form_consistency(root) == []


class TestGate15ProblemRowsKeepTheirTableShape:
    """Each problem table is held to its own header.

    When `Open` and `Closed` were both four columns but not the same four, a row moving between
    the tables acquired the wrong shape. One session repaired this in three rows, then
    wrote a `Found by` cell into a `Closed` row anyway, and separately shipped unescaped pipes
    in three more. Five instances, one mistake.
    """

    def test_a_row_missing_a_cell_is_rejected(self, tmp_path: Path):
        seeded = CLEAN_OPEN_STACK.replace(
            "| P-1 | A defect | this session |",
            "| P-1 | A defect |",
        )
        found = check_stack_form_consistency(_stack_tree(tmp_path, CLEAN_TODO_STACK, seeded))
        assert len(found) == 1, found
        assert "3 cell delimiters against the 4" in found[0], found

    def test_an_unescaped_pipe_inside_a_code_span_is_rejected(self, tmp_path: Path):
        """GFM splits a row into cells before it parses inline code, so backticks do not protect."""
        seeded = CLEAN_OPEN_STACK.replace(
            "| P-1 | A defect |", "| P-1 | A defect matching `a|b` |"
        )
        found = check_stack_form_consistency(_stack_tree(tmp_path, CLEAN_TODO_STACK, seeded))
        assert len(found) == 1, found
        assert "5 cell delimiters against the 4" in found[0], found

    def test_an_escaped_pipe_inside_a_code_span_is_content(self, tmp_path: Path):
        r"""The control for the case above: `a\|b` is one cell, and the escaped-pipe rule relies on it."""
        clean = CLEAN_OPEN_STACK.replace(
            "| P-1 | A defect |", r"| P-1 | A defect matching `a\|b` |"
        )
        assert check_stack_form_consistency(_stack_tree(tmp_path, CLEAN_TODO_STACK, clean)) == []

    def test_each_table_is_held_to_its_own_header(self, tmp_path: Path):
        """A two-column table elsewhere in the file must not become the whole file's shape."""
        with_small_table = CLEAN_OPEN_STACK.replace(
            "## Open",
            "## The rule\n\n| Term | Meaning |\n|---|---|\n| open | unresolved |\n\n## Open",
        )
        assert check_stack_form_consistency(
            _stack_tree(tmp_path, CLEAN_TODO_STACK, with_small_table)
        ) == []


#: Two items, the second naming the first, so a count of id mentions (three) differs from the
#: count of items (two).
TWO_ITEMS = """
### 06-01 An ordinary item

Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/harness_gate.py`.
Body text.

### 06-02 A second item

Role: jnwb-developer. Skill: none. Blocked by: 06-01.
Writes: `tests/test_one.py`.
Body text.
"""


def _summary_then_items(summary: str) -> str:
    return f"# 0.2.6\n\n## Dispatch map\n\n{summary}\n\n## W1. Work\n{TWO_ITEMS}"


class TestGate15StatedItemTotals:
    """A summary total that names no ids is checkable only against the stack itself.

    The dispatch map read "37 of the 57 items below" while the stack held 52 items, and the
    gate passed: its count check reads only a count followed by the ids it enumerates.
    """

    def test_a_stale_total_fails_the_gate(self, tmp_path: Path):
        todo = _summary_then_items("Measured today: 37 of the 57 items below have no blocker.")
        found = check_stack_form_consistency(_stack_tree(tmp_path, todo, CLEAN_OPEN_STACK))
        assert len(found) == 1, found
        assert "'57 items'" in found[0] and "the stack holds 2" in found[0], found

    def test_a_total_equal_to_the_live_count_passes(self, tmp_path: Path):
        todo = _summary_then_items("Measured today: 1 of the 2 items below has no blocker.")
        assert check_stack_form_consistency(
            _stack_tree(tmp_path, todo, CLEAN_OPEN_STACK)
        ) == []

    @pytest.mark.parametrize("summary", [
        "All 5 items ship in 0.2.6.",
        "All the 5 items ship in 0.2.6.",
        "All of the 5 items ship in 0.2.6.",
        "The 5 items below ship in 0.2.6.",
        "There are 5 items in this stack.",
        "There are 5 items in the stack.",
        "| Total | 5 items below |",
    ])
    def test_every_total_marker_is_read(self, summary):
        from scripts.harness_gate import _stale_item_totals

        found = _stale_item_totals(_summary_then_items(summary))
        assert [(asserted, live) for _l, _p, asserted, live, _s in found] == [(5, 2)], found

    @pytest.mark.parametrize("summary", [
        # a subset, not a total: no marker
        "It assigned 16 items to five lanes.",
        "Here 24 items declared a bare directory.",
        # digits of an id, a date or a decimal are not a count
        "The map for 06-57 items below is gone.",
        "Filed on 2026-09-57 items below.",
        "Roughly 2.57 items below.",
        "Roughly 1,057 items below.",
        "See AGENTS.md \N{SECTION SIGN}5 items below.",
        # a quotation reports what a line once said
        'The map once read "45 of the 74 items below" and stood.',
        "The map once read \N{LEFT DOUBLE QUOTATION MARK}45 of the 74 items below"
        "\N{RIGHT DOUBLE QUOTATION MARK} and stood.",
        # a code span quotes rather than asserts
        "The pattern `of the 57 items below` is what the gate reads.",
        # an enumerated count belongs to the other rule
        "The 3 items below wait on a ruling: 06-01 and 06-02.",
        # number words are deliberately out of scope
        "All fifty-seven items ship in 0.2.6.",
    ])
    def test_what_is_not_a_stated_total(self, summary):
        from scripts.harness_gate import _stale_item_totals

        assert _stale_item_totals(_summary_then_items(summary)) == []

    def test_a_count_inside_an_item_body_is_not_a_summary(self):
        from scripts.harness_gate import _stale_item_totals

        todo = _summary_then_items("Nothing is counted here.").replace(
            "Body text.\n\n### 06-02", "Do: reconcile all 9 items below.\n\n### 06-02"
        )
        assert "all 9 items below" in todo
        assert _stale_item_totals(todo) == []

    def test_the_live_stack_states_no_stale_total(self):
        from scripts.harness_gate import TODO_STACK, _stale_item_totals

        text = (REPO_ROOT / TODO_STACK).read_text(encoding="utf-8")
        assert _stale_item_totals(text) == []


# ------------------------------------------------- gate 16: line-ending consistency


def _tracked_tree(tmp_path: Path, files: "dict[str, bytes]") -> Path:
    """A real git checkout carrying `files`, because the gate reads `git ls-files`.

    The premise is asserted rather than assumed: a fixture whose `git add` silently did
    nothing would leave the gate scanning an empty tree, and an empty scan reports the same
    "sweep is broken" violation a seeded defect does -- so the seed would appear to be caught
    while nothing was ever read.
    """
    root = tmp_path / "tree"
    root.mkdir()
    git("init", "-q", cwd=root).check_returncode()
    for relative, data in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if files:
        git("add", "--", *files, cwd=root).check_returncode()
    done = git("ls-files", cwd=root)
    done.check_returncode()
    listed = done.stdout.split()
    assert sorted(listed) == sorted(files), f"fixture tracks {listed}, not {sorted(files)}"
    return root


class TestGate16LineEndingConsistency:
    """Eight tracked files carried both conventions, and nothing declared one.

    A byte-mode edit anchored with the wrong ending matches nothing and reads exactly like
    "the text is not there"; `git apply` refuses a patch whose context lines disagree. Five
    `git apply --check` runs failed in one release before the cause was found.
    """

    @pytest.mark.requires_git_checkout
    def test_the_live_tree_passes(self):
        """Pristine first: a selector that collects nothing also returns a non-empty list."""
        assert check_line_ending_consistency() == []

    def test_a_uniform_lf_file_is_accepted(self, tmp_path: Path):
        root = _tracked_tree(tmp_path, {"a.md": b"one\ntwo\nthree\n"})
        assert check_line_ending_consistency(root) == []

    def test_a_uniform_crlf_file_is_accepted(self, tmp_path: Path):
        """The gate holds each file against itself. It does not rule on which convention wins.

        Every tracked text file is LF since 0.2.14, so this case is a fixture for the
        rule and not a live state.
        """
        root = _tracked_tree(tmp_path, {"a.md": b"one\r\ntwo\r\nthree\r\n"})
        assert check_line_ending_consistency(root) == []

    def test_a_mixed_file_is_rejected(self, tmp_path: Path):
        root = _tracked_tree(tmp_path, {"a.md": b"one\r\ntwo\nthree\r\n"})
        found = check_line_ending_consistency(root)
        assert len(found) == 1, found
        assert "a.md carries 2 CRLF and 1 bare LF" in found[0], found

    def test_only_the_mixed_file_is_named(self, tmp_path: Path):
        root = _tracked_tree(
            tmp_path,
            {"lf.md": b"a\nb\n", "crlf.md": b"a\r\nb\r\n", "mixed.md": b"a\r\nb\n"},
        )
        found = check_line_ending_consistency(root)
        assert len(found) == 1 and "mixed.md" in found[0], found

    def test_a_binary_file_is_not_scanned(self, tmp_path: Path):
        """A PNG carrying both byte pairs is not a text file with a line-ending problem.

        A text file sits beside it deliberately. With the binary alone the tree has nothing
        to scan, and the gate then reports a broken sweep -- which would make this pass for
        the wrong reason, saying nothing about whether the binary was skipped.
        """
        root = _tracked_tree(
            tmp_path,
            {"x.bin": b"\x89PNG\x00\r\n\x1a\n\x00\r\n", "a.md": b"text\n"},
        )
        assert check_line_ending_consistency(root) == []

    def test_a_checkout_tracking_nothing_is_reported_rather_than_passing(self, tmp_path: Path):
        """An empty index must not read as a tree with no line-ending defect in it."""
        found = check_line_ending_consistency(_tracked_tree(tmp_path, {}))
        assert found and "the sweep is broken" in found[0], found

    def test_an_unreadable_listing_is_reported_rather_than_passing(self, tmp_path: Path):
        """Not a git checkout: the gate must say so instead of finding nothing wrong."""
        plain = tmp_path / "not-a-repo"
        plain.mkdir()
        found = check_line_ending_consistency(plain)
        assert found and "could not list tracked files" in found[0], found


class TestTheLineEndingPolicyIsDeclared:
    """A convention nothing reads is what produced the mixed endings in the first place."""

    def test_gitattributes_is_tracked_and_allowlisted(self):
        from scripts.harness_gate import ALLOWED_ROOT_FILES

        assert (REPO_ROOT / ".gitattributes").is_file()
        assert ".gitattributes" in ALLOWED_ROOT_FILES, (
            "gate 4 freezes the repository root; an unlisted root file fails it"
        )

    def test_it_disables_conversion_rather_than_choosing_a_convention(self):
        """`-text` makes a clone reproduce the committed bytes on every platform.

        Declaring `eol=lf` instead would add a conversion the committed bytes do not need.
        """
        text = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
        directives = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
        assert directives == ["* -text"], directives


class TestStackPointersResolve:
    """Gate 17. Two items declared `Skill: jnwb-nwb-io`, which has never existed.

    The name reached two dispatched packets and nothing errored. It was not a stale pointer --
    it never resolved at all -- so only resolution against the tree catches it.
    """

    SKILLS = ("jnwb", "jnwb-nwb-data", "jnwb-spiking")
    ROLES = ("jnwb-developer", "docs-harness", "critic", "verifier")

    @classmethod
    def _tree(cls, root: Path, items: str, skills=None, roles=None) -> Path:
        """A minimal tree: skills/, artifacts/agents/, and a todo stack holding `items`."""
        for skill in (cls.SKILLS if skills is None else skills):
            directory = root / "skills" / skill
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "SKILL.md").write_text("# skill\n", encoding="utf-8")
        agents = root / "artifacts" / "agents"
        agents.mkdir(parents=True, exist_ok=True)
        for role in (cls.ROLES if roles is None else roles):
            (agents / f"{role}.md").write_text("# role\n", encoding="utf-8")
        (root / "artifacts" / "todo_stack.md").write_text(items, encoding="utf-8")
        return root

    @staticmethod
    def _item(ident: str, role: str = "jnwb-developer", skill: str = "jnwb-nwb-data",
              blocked: str = "none", tail: str = "") -> str:
        return (
            f"### {ident} Something\n\n"
            f"Release: required-0.2.6.\n"
            f"Role: {role}. Skill: {skill}. Blocked by: {blocked}.\n{tail}"
            f"Writes: `jnwb/x.py`.\n\n"
        )

    # --- the live tree, and the discriminators the rule names -----------------------------------

    def test_the_live_stack_resolves(self):
        assert check_stack_pointers_resolve() == []

    def test_reintroducing_the_born_wrong_skill_fails(self, tmp_path: Path):
        """The first discriminator, and the actual instance it was built from."""
        root = self._tree(tmp_path, self._item("06-01", skill="jnwb-nwb-io"))
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1, found
        assert "jnwb-nwb-io" in found[0] and "does not exist" in found[0], found

    def test_renaming_a_real_skill_directory_fails(self, tmp_path: Path):
        """The third discriminator: the item is untouched and the tree moves under it."""
        root = self._tree(tmp_path, self._item("06-01", skill="jnwb-spiking"))
        assert check_stack_pointers_resolve(root) == []
        (root / "skills" / "jnwb-spiking").rename(root / "skills" / "jnwb-spikes")
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1 and "jnwb-spiking" in found[0], found

    @pytest.mark.parametrize(
        "placeholder", ["none", "per skill", "per module", "per finding", "per chain",
                        "per skill, nine packets"]
    )
    def test_every_declared_placeholder_still_passes(self, tmp_path: Path, placeholder: str):
        """The second discriminator. `per skill, nine packets` is the live form in 06-25:
        a placeholder may take a prose qualifier after a comma."""
        root = self._tree(tmp_path, self._item("06-01", skill=placeholder))
        assert check_stack_pointers_resolve(root) == []

    def test_a_typo_in_a_placeholder_is_not_a_placeholder(self, tmp_path: Path):
        """The set is closed, not a `per `-prefix rule. The Stop clause turns on exactly
        this: if a typo could not be distinguished from a placeholder the notation would be the
        defect. It can be."""
        root = self._tree(tmp_path, self._item("06-01", skill="per skil"))
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1 and "per skil" in found[0], found

    # --- the Role direction -------------------------------------------------------------------

    def test_a_role_with_no_agent_file_fails(self, tmp_path: Path):
        root = self._tree(tmp_path, self._item("06-01", role="jnwb-develeper"))
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1 and "jnwb-develeper" in found[0], found

    @pytest.mark.parametrize("role", ["human ruling", "human, with verifier receipts"])
    def test_a_human_role_is_a_placeholder(self, tmp_path: Path, role: str):
        root = self._tree(tmp_path, self._item("06-01", role=role))
        assert check_stack_pointers_resolve(root) == []

    # --- the Blocked by direction, and the boundary of its narrowing ---------------------------

    def test_a_block_on_a_retired_item_fails(self, tmp_path: Path):
        """The shape: a `Blocked by:` field named an id after that id was deleted as complete, so a
        dispatchable item read as blocked on a decision already made."""
        root = self._tree(tmp_path, self._item("06-01", blocked="06-99"))
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1 and "06-99" in found[0], found

    def test_a_block_on_a_live_item_passes(self, tmp_path: Path):
        root = self._tree(tmp_path, self._item("06-01", blocked="06-02") + self._item("06-02"))
        assert check_stack_pointers_resolve(root) == []

    def test_only_one_of_several_blockers_needs_to_be_dead(self, tmp_path: Path):
        root = self._tree(
            tmp_path, self._item("06-01", blocked="06-02, 06-99") + self._item("06-02")
        )
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1 and "06-99" in found[0], found

    def test_a_prose_blocker_names_no_item_and_resolves_to_nothing(self, tmp_path: Path):
        """`all repairs`, `a Hamm ruling`, `corpus access` -- the live stack's real values."""
        root = self._tree(tmp_path, self._item("06-01", blocked="**a Hamm ruling on the default**"))
        assert check_stack_pointers_resolve(root) == []

    def test_a_dead_id_in_the_narration_is_not_read_as_a_blocker(self, tmp_path: Path):
        """The boundary of the deliberate narrowing, planted in both directions.

        An unblocked item records why on the line after its field -- 06-06 declares
        `Blocked by: none.` and then "06-01 and 06-02 were both ruled 2026-09-19 and deleted as
        complete". A span running to the next field label reads that history as the declaration.
        Measured: that version reported 12 violations on the pristine tree and all 12 were the
        parser's. So the field is its first sentence, and **what that cannot see is a dead id in
        a second sentence** -- asserted here rather than left implicit.
        """
        narrated = self._item(
            "06-01", blocked="none",
            tail="06-98 and 06-99 were both ruled and deleted as complete.\n",
        )
        assert check_stack_pointers_resolve(self._tree(tmp_path, narrated)) == []

    def test_the_declaration_itself_is_still_read_when_narration_follows(self, tmp_path: Path):
        """The other half: the narrowing must not have turned the check off."""
        narrated = self._item(
            "06-01", blocked="06-99",
            tail="06-98 was ruled and deleted as complete.\n",
        )
        found = check_stack_pointers_resolve(self._tree(tmp_path, narrated))
        assert len(found) == 1 and "06-99" in found[0], found

    # --- the sweep must be unable to pass by looking at nothing --------------------------------

    def test_a_field_label_inside_a_code_span_is_not_a_declaration(self, tmp_path: Path):
        """A real heading is "Resolve every `Skill:` field against `skills/`". A scanner
        that reads it extracts "` field against `skills/`" as the skill name and fails the item
        that asked for the gate -- a false positive manufactured by the item itself."""
        heading = (
            "### 06-01 Resolve every `Skill:` field against `skills/`\n\n"
            "Release: required-0.2.6.\n"
            "Role: jnwb-developer. Skill: none. Blocked by: none.\n"
            "Writes: `jnwb/x.py`.\n\n"
        )
        assert check_stack_pointers_resolve(self._tree(tmp_path, heading)) == []

    def test_a_missing_field_is_reported_rather_than_defaulted(self, tmp_path: Path):
        root = self._tree(
            tmp_path,
            "### 06-01 Something\n\nRelease: required-0.2.6.\nWrites: `jnwb/x.py`.\n\n",
        )
        found = check_stack_pointers_resolve(root)
        # `"declares no '"` and not `"declares no"`: the vacuity guard's own message says "the
        # stack genuinely declares nothing", which the shorter needle matches.
        absent = [v for v in found if "declares no '" in v]
        assert len(absent) == 3, found
        for label in ("Skill:", "Role:", "Blocked by:"):
            assert any(f"declares no '{label}' field" in v for v in absent), (label, absent)
        # And the vacuity guard fires too: an item declaring nothing resolves nothing.
        assert any("not one named a skill" in v for v in found), found

    def test_an_empty_skills_tree_is_reported_rather_than_passing(self, tmp_path: Path):
        root = self._tree(tmp_path, self._item("06-01", skill="none"), skills=())
        found = check_stack_pointers_resolve(root)
        assert any("would resolve vacuously" in v for v in found), found

    def test_an_empty_agents_directory_is_reported_rather_than_passing(self, tmp_path: Path):
        root = self._tree(tmp_path, self._item("06-01", role="human ruling"), roles=())
        found = check_stack_pointers_resolve(root)
        assert any("would resolve vacuously" in v for v in found), found

    def test_a_stack_that_resolves_nothing_is_reported_rather_than_passing(self, tmp_path: Path):
        """Every field could legally read `none`, and then the gate passes having resolved
        nothing -- indistinguishable from a parser matching nothing, which is this repository's
        dominant defect shape."""
        root = self._tree(
            tmp_path, self._item("06-01", role="human ruling", skill="none", blocked="none")
        )
        found = check_stack_pointers_resolve(root)
        assert len(found) == 1 and "not one named a skill" in found[0], found

    def test_a_missing_stack_is_reported_rather_than_passing(self, tmp_path: Path):
        empty = tmp_path / "empty"
        empty.mkdir()
        found = check_stack_pointers_resolve(empty)
        assert found and "is missing" in found[0], found

    def test_a_stack_with_no_items_is_reported_rather_than_passing(self, tmp_path: Path):
        root = self._tree(tmp_path, "# Todo stack\n\nNothing here.\n")
        found = check_stack_pointers_resolve(root)
        assert found and "no item found" in found[0], found


class TestApiMdMemberTypes:
    """Gate 18. Gate 9 is a fixed point and this is the way out of it."""

    def test_the_live_page_agrees_with_the_runtime(self):
        assert check_api_md_member_types() == []

    @staticmethod
    def _page(root: Path, rows: str) -> Path:
        docs = root / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        (docs / "api.md").write_text(rows, encoding="utf-8")
        return root

    @staticmethod
    def _live_rows(replace_type=None) -> str:
        """The live page, optionally with every Type cell rewritten."""
        import re as _re

        text = (REPO_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
        if replace_type is None:
            return text
        return _re.sub(
            r"^(\|\s*jnwb\.[A-Za-z_][A-Za-z0-9_]*\s*\|)([^|]*)\|",
            lambda m: f"{m.group(1)} {replace_type} |",
            text,
            flags=_re.M,
        )

    def test_the_blindspot_mutant_fails(self, tmp_path: Path):
        """The named discriminator. Measured on the real mutant before this test was
        written: with `_object_type_name` returning "BLINDSPOT" and `docs/api.md` regenerated
        from it, gate 9 printed "PASS: docs/api.md matches jnwb.__all__ and the runtime API
        generator" and gate 18 failed on all 156 rows.
        """
        import jnwb

        root = self._page(tmp_path, self._live_rows("BLINDSPOT"))
        found = check_api_md_member_types(root)
        assert len(found) == len(jnwb.__all__), found[:3]
        assert all("BLINDSPOT" in v for v in found), found[:3]

    def test_one_wrong_cell_is_enough(self, tmp_path: Path):
        """A single row, so the test cannot pass merely because everything was rewritten."""
        text = self._live_rows()
        name = sorted(__import__("jnwb").__all__)[0]
        broken = re.sub(
            rf"^(\|\s*jnwb\.{re.escape(name)}\s*\|)([^|]*)\|",
            lambda m: f"{m.group(1)} module |",
            text,
            flags=re.M,
        )
        assert broken != text, "the substitution matched nothing; the test would be vacuous"
        found = check_api_md_member_types(self._page(tmp_path, broken))
        assert len(found) == 1 and name in found[0] and "module" in found[0], found

    def test_an_empty_type_cell_fails(self, tmp_path: Path):
        found = check_api_md_member_types(self._page(tmp_path, self._live_rows(" ")))
        assert found and all("empty Type cell" in v for v in found), found[:3]

    def test_a_page_matching_no_rows_is_reported_rather_than_passing(self, tmp_path: Path):
        """The vacuity guard. Every comparison iterates parsed rows, so a regex matching
        nothing satisfies all of them -- and a Type column nobody parses is the hole this gate
        was added to close."""
        found = check_api_md_member_types(self._page(tmp_path, "# API\n\nNo tables here.\n"))
        assert len(found) == 1 and "parsed 0 rows" in found[0], found

    def test_a_page_missing_one_export_is_reported_rather_than_passing(self, tmp_path: Path):
        text = self._live_rows()
        name = sorted(__import__("jnwb").__all__)[0]
        dropped = "\n".join(
            line for line in text.splitlines()
            if not re.match(rf"^\|\s*jnwb\.{re.escape(name)}\s*\|", line)
        )
        assert dropped != text, "no row was dropped; the test would be vacuous"
        found = check_api_md_member_types(self._page(tmp_path, dropped))
        assert len(found) == 1 and f"missing=['{name}']" in found[0], found

    def test_a_missing_page_is_reported_rather_than_passing(self, tmp_path: Path):
        empty = tmp_path / "empty"
        empty.mkdir()
        found = check_api_md_member_types(empty)
        assert found and "is missing" in found[0], found

    def test_the_oracle_does_not_import_the_generator(self):
        """The one thing the Stop clause forbids: building the oracle from
        `scripts/generate_api_md.py` rebuilds the fixed point inside the gate meant to break
        it. Asserted against the source, because a comment saying so is not a constraint."""
        import ast as _ast

        source = (REPO_ROOT / "scripts" / "gates" / "api_types.py").read_text(encoding="utf-8")
        tree = _ast.parse(source)
        function = next(
            node for node in _ast.walk(tree)
            if isinstance(node, _ast.FunctionDef) and node.name == "api_member_kind"
        )
        imported = {
            alias.name
            for node in _ast.walk(function)
            for alias in (node.names if isinstance(node, (_ast.Import, _ast.ImportFrom)) else [])
        }
        imported |= {
            node.module or ""
            for node in _ast.walk(function) if isinstance(node, _ast.ImportFrom)
        }
        assert not any("generate_api_md" in name for name in imported), imported

        gate = next(
            node for node in _ast.walk(tree)
            if isinstance(node, _ast.FunctionDef) and node.name == "check_api_md_member_types"
        )
        names = {
            node.module or ""
            for node in _ast.walk(gate) if isinstance(node, _ast.ImportFrom)
        } | {
            alias.name
            for node in _ast.walk(gate) if isinstance(node, _ast.Import)
            for alias in node.names
        }
        assert not any("generate_api_md" in name for name in names), names


# ------------------------------------------------- gate 20: the state file's recorded HEAD


def _state_body(head: str) -> str:
    return f"# State\n\n| Quantity | Value |\n|---|---|\n| HEAD | `{head}` |\n"


class TestGate20StateFileHead:
    """A present `artifacts/state.md` must record the HEAD it describes.

    The fixture is a scratch repository with its own commit, so its HEAD differs from this
    checkout's: a gate that compared against the wrong repository fails the matching case.
    """

    ZERO = "0" * 40

    @staticmethod
    def _repo(tmp_path: Path) -> "tuple[Path, str]":
        root = tmp_path / "tree"
        (root / "artifacts").mkdir(parents=True)
        config = ("-c", "user.name=gate fixture", "-c", "user.email=fixture@example.invalid",
                  "-c", "commit.gpgsign=false")
        git(*config, "init", "-q", cwd=root).check_returncode()
        (root / "README").write_text("fixture\n", encoding="utf-8", newline="\n")
        git(*config, "add", "README", cwd=root).check_returncode()
        git(*config, "commit", "-qm", "fixture", cwd=root).check_returncode()
        done = git("rev-parse", "HEAD", cwd=root)
        done.check_returncode()
        head = done.stdout.strip()
        assert re.fullmatch(r"[0-9a-f]{40}", head) and head != TestGate20StateFileHead.ZERO
        return root, head

    def test_an_absent_file_passes(self, tmp_path: Path):
        root, _ = self._repo(tmp_path)
        assert not (root / "artifacts" / "state.md").exists()
        assert check_state_file_head(root) == []

    def test_a_file_recording_the_live_head_passes(self, tmp_path: Path):
        """Pristine first: every failure below is a kill only if this passes."""
        root, head = self._repo(tmp_path)
        (root / "artifacts" / "state.md").write_text(_state_body(head), encoding="utf-8",
                                                     newline="\n")
        assert check_state_file_head(root) == []

    def test_a_zeroed_head_row_fails_naming_both_commits(self, tmp_path: Path):
        import hashlib

        root, head = self._repo(tmp_path)
        state = root / "artifacts" / "state.md"
        state.write_text(_state_body(head), encoding="utf-8", newline="\n")
        assert check_state_file_head(root) == []
        state.write_text(_state_body(self.ZERO), encoding="utf-8", newline="\n")
        before = hashlib.sha256(state.read_bytes()).hexdigest()

        violations = check_state_file_head(root)

        assert len(violations) == 1, violations
        assert self.ZERO in violations[0] and head in violations[0], violations
        assert "python scripts/reconstruct_state.py" in violations[0], violations
        # Read only: the generator runs the harness, so a gate that rewrote the file would
        # recurse, and one that repaired it would hide the staleness it exists to report.
        assert hashlib.sha256(state.read_bytes()).hexdigest() == before

    def test_a_head_differing_only_in_its_last_character_fails(self, tmp_path: Path):
        """A prefix comparison, such as the 12 characters `--check` prints, passes this."""
        root, head = self._repo(tmp_path)
        near = head[:-1] + ("0" if head[-1] != "0" else "1")
        assert near != head and near[:39] == head[:39]
        (root / "artifacts" / "state.md").write_text(_state_body(near), encoding="utf-8",
                                                     newline="\n")
        violations = check_state_file_head(root)
        assert len(violations) == 1 and near in violations[0] and head in violations[0], violations

    def test_an_unresolvable_head_fails(self, tmp_path: Path, monkeypatch):
        """Outside any repository the live HEAD is unknown, and unknown is not current."""
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        (tmp_path / "artifacts").mkdir()
        (tmp_path / "artifacts" / "state.md").write_text(_state_body("a" * 40),
                                                         encoding="utf-8", newline="\n")
        violations = check_state_file_head(tmp_path)
        assert len(violations) == 1 and "could not resolve" in violations[0], violations

    def test_a_file_with_no_head_row_fails(self, tmp_path: Path):
        root, _ = self._repo(tmp_path)
        (root / "artifacts" / "state.md").write_text("# State\n\nno head row\n",
                                                     encoding="utf-8", newline="\n")
        violations = check_state_file_head(root)
        assert len(violations) == 1 and "no HEAD row" in violations[0], violations

    def test_the_head_row_is_read_by_the_generator_parser(self, tmp_path: Path, monkeypatch):
        """The gate calls the generator's parser rather than a retyped copy of it."""
        import scripts.reconstruct_state as generator

        root, head = self._repo(tmp_path)
        (root / "artifacts" / "state.md").write_text(_state_body(head), encoding="utf-8",
                                                     newline="\n")
        monkeypatch.setattr(generator, "recorded_head", lambda text: "f" * 40)
        violations = check_state_file_head(root)
        assert len(violations) == 1 and "f" * 40 in violations[0], violations

    def test_the_generator_builds_with_the_old_file_removed(self, tmp_path: Path, monkeypatch):
        """`build()` runs the harness. With a stale file still on disk, this gate would fail
        inside the build and the new file would record that failure as the tree's verdict."""
        import scripts.reconstruct_state as generator

        state = tmp_path / "artifacts" / "state.md"
        state.parent.mkdir()
        state.write_text(_state_body(self.ZERO), encoding="utf-8", newline="\n")
        seen = []

        def build() -> str:
            seen.append(state.exists())
            return "built\n"

        monkeypatch.setattr(generator, "STATE_PATH", state)
        monkeypatch.setattr(generator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(generator, "build", build)
        monkeypatch.setattr(sys, "argv", ["reconstruct_state.py"])
        assert generator.main() == 0
        assert seen == [False], "build() ran while the file it replaces was still on disk"
        assert state.read_text(encoding="utf-8") == "built\n"


LOG_BEFORE_MEAN = '''
import numpy as np

def site_power(raw_power):
    """estimand: raw_power_average"""
    return np.mean(to_db(raw_power))
'''


def _jnwb_with(tmp_path: Path, body: str) -> Path:
    """A checkout whose jnwb/ holds one module, estimand.py, with ``body``."""
    module = tmp_path / "jnwb" / "estimand.py"
    module.parent.mkdir(parents=True)
    module.write_text(body, encoding="utf-8")
    return tmp_path


def test_a_declared_log_before_mean_in_jnwb_is_violated_by_the_package_scan(tmp_path: Path):
    found = check_logarithm_last_in_package(_jnwb_with(tmp_path, LOG_BEFORE_MEAN))
    assert len(found) == 1 and found[0].startswith("jnwb/estimand.py: ")
    assert "LOG_BEFORE_AVERAGE" in found[0]


def test_a_declared_estimand_that_does_not_parse_in_jnwb_is_violated(tmp_path: Path):
    body = "# estimand: raw_power_average\ndef f(:\n"
    found = check_logarithm_last_in_package(_jnwb_with(tmp_path, body))
    assert len(found) == 1 and "UNPARSEABLE" in found[0]


def test_a_jnwb_with_no_module_is_not_a_pass(tmp_path: Path):
    (tmp_path / "jnwb").mkdir()
    found = check_logarithm_last_in_package(tmp_path)
    assert len(found) == 1 and "NO_SOURCE" in found[0]


@pytest.mark.parametrize("body, failure", [
    (LOG_BEFORE_MEAN, "LOG_BEFORE_AVERAGE"),
    ("# estimand: raw_power_average\ndef f(:\n", "UNPARSEABLE"),
], ids=["log before mean", "does not parse"])
def test_gate_21_runs_the_estimand_rule_on_the_jnwb_modules(tmp_path: Path, monkeypatch, body,
                                                            failure):
    monkeypatch.setattr(harness_gate, "REPO_ROOT", _jnwb_with(tmp_path, body))
    monkeypatch.setattr(harness_gate, "check_computational_contract", lambda: [])
    gate = {number: run for number, run, _ in harness_gate.GATES}[21]
    [(header, violations)] = gate()
    assert "raw-power estimand" in header
    assert failure in violations[0]


def test_gate_21_pass_line_names_the_estimand_rule():
    pass_line = {number: line for number, _, line in harness_gate.GATES}[21]
    assert "raw-power estimand" in pass_line()


MEAN_FIRST = '''
import numpy as np

def site_power(raw_power):
    """estimand: raw_power_average"""
    return to_db(np.mean(raw_power))
'''

NO_DECLARATION = '''
import numpy as np

def site_power(x):
    return np.mean(x)
'''


def test_a_declared_mean_first_estimand_in_jnwb_passes_and_is_counted(tmp_path: Path):
    root = _jnwb_with(tmp_path, MEAN_FIRST)
    assert check_logarithm_last_in_package(root) == []
    assert count_declared_raw_power_estimands(root) == 1


def test_a_jnwb_with_no_declaration_fails_because_it_examines_zero_estimands(tmp_path: Path):
    """Zero examined is not a pass: the rule checked nothing, and a pass would read as clean."""
    root = _jnwb_with(tmp_path, NO_DECLARATION)
    assert count_declared_raw_power_estimands(root) == 0
    found = check_logarithm_last_in_package(root)
    assert len(found) == 1 and "NO_ESTIMAND" in found[0], found


def test_gate_21_pass_line_prints_the_declared_estimand_it_passes(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(harness_gate, "REPO_ROOT", _jnwb_with(tmp_path, MEAN_FIRST))
    monkeypatch.setattr(harness_gate, "check_computational_contract", lambda: [])
    gate = {number: run for number, run, _ in harness_gate.GATES}[21]
    assert gate() == []
    pass_line = {number: line for number, _, line in harness_gate.GATES}[21]
    assert "examined: 1 declared raw-power estimand)" in pass_line()


def test_gate_21_fails_when_no_estimand_is_declared(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(harness_gate, "REPO_ROOT", _jnwb_with(tmp_path, NO_DECLARATION))
    monkeypatch.setattr(harness_gate, "check_computational_contract", lambda: [])
    gate = {number: run for number, run, _ in harness_gate.GATES}[21]
    [(header, violations)] = gate()
    assert "raw-power estimand" in header
    assert "NO_ESTIMAND" in violations[0]


def test_the_live_tree_examines_declared_estimands_and_passes_the_rule():
    """The live gate passes with at least one declaration examined, never with none."""
    examined = count_declared_raw_power_estimands(REPO_ROOT)
    assert examined > 0, "the live tree declares no raw-power estimand, so the rule examines nothing"
    assert check_logarithm_last_in_package(REPO_ROOT) == []


@pytest.mark.parametrize("name", ["aggregate_to_db", "band_power"])
def test_each_function_that_averages_power_before_db_declares_the_estimand(name):
    """Each jnwb function that averages power across an axis and then takes dB declares the estimand."""
    from scripts.gates.boundary import RAW_POWER_DECLARATION

    source = (REPO_ROOT / "jnwb" / "spectral" / "_decibels.py").read_text(encoding="utf-8")
    [node] = [n for n in ast.parse(source).body
              if isinstance(n, ast.FunctionDef) and n.name == name]
    assert RAW_POWER_DECLARATION.search(ast.get_docstring(node) or ""), (
        f"{name} averages power before its decibel conversion and declares no raw-power estimand"
    )


# --- f2: the push hook is portable and .claude/ is machine-local & ignored ------------------

PORTABLE_PUSH_HOOK_COMMAND = (
    '"$(command -v python || command -v python3)" "$CLAUDE_PROJECT_DIR/scripts/push_guard.py"'
)
#: A drive letter, a user home or any absolute path: each ties the hook to one machine's layout.
_MACHINE_PATH = re.compile(r"(?<![\w$])(?:[A-Za-z]:[/\\]|/home/|/Users/|~/)")


def test_claude_dir_is_untracked_and_gitignored():
    import subprocess

    tracked = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", ".claude/"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert tracked == "", f".claude/ must remain untracked: {tracked!r}"
    gitignore_lines = {
        line.strip() for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    assert ".claude/" in gitignore_lines


def test_the_settings_hooks_name_no_machine_path():
    commands = [PORTABLE_PUSH_HOOK_COMMAND]
    bad = [c for c in commands if _MACHINE_PATH.search(c)]
    assert not bad, f"a hook names a drive letter or user path: {bad}"
    assert all("push_guard.py" in c and "$CLAUDE_PROJECT_DIR" in c for c in commands), commands


def test_the_machine_path_pattern_catches_the_layouts_it_names():
    for planted in ('python "D:/repos/jnwb/scripts/push_guard.py"',
                    r"python C:\repos\jnwb\scripts\push_guard.py",
                    "python /home/hamm/jnwb/scripts/push_guard.py", "python ~/jnwb/x.py"):
        assert _MACHINE_PATH.search(planted), planted
    assert not _MACHINE_PATH.search('python "$CLAUDE_PROJECT_DIR/scripts/push_guard.py"')


@pytest.mark.parametrize("interpreter", ["python", "python3"])
def test_the_push_hook_runs_the_guard_of_a_clone_anywhere(tmp_path, interpreter):
    """Run the canonical portable hook command as a hook runner does: from another directory,
    with only the clone's root in ``CLAUDE_PROJECT_DIR`` and the interpreter first on PATH under
    one name (a host may have only ``python3``). A plain push from the clone must come back denied
    by that clone's own guard."""
    import json
    import os
    import shutil
    import subprocess

    clone = tmp_path / "some" / "_jnwb_elsewhere"
    (clone / ".git").mkdir(parents=True)
    (clone / "jnwb").mkdir()
    (clone / "jnwb" / "__init__.py").write_text("", encoding="utf-8")
    (clone / "scripts").mkdir()
    (clone / "scripts" / "jnwb_push.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    shutil.copy(REPO_ROOT / "scripts" / "push_guard.py", clone / "scripts" / "push_guard.py")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / interpreter).symlink_to(sys.executable)
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("no bash")
    elsewhere = tmp_path / "cwd"
    elsewhere.mkdir()
    env = {"PATH": f"{bin_dir}{os.pathsep}{Path(bash).parent}", "CLAUDE_PROJECT_DIR": clone.as_posix(),
           "HOME": elsewhere.as_posix()}
    command = PORTABLE_PUSH_HOOK_COMMAND
    for push, denied in (("git push origin dev", True), ("git status", False)):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": push},
                              "cwd": clone.as_posix()})
        proc = subprocess.run([bash, "-c", command], input=payload, capture_output=True, text=True,
                              env=env, cwd=str(elsewhere), timeout=60)
        assert proc.returncode == 0, (push, proc.stdout, proc.stderr)
        if denied:
            decision = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
            assert decision == "deny", proc.stdout
        else:
            assert proc.stdout.strip() == "", proc.stdout


# --- a19i-10: no script imports from tests/ -------------------------------------------------


def _imports_from_tests(root: Path) -> list:
    found = []
    for path in sorted((root / "scripts").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names = ([node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0
                     else [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            if any(n == "tests" or n.startswith("tests.") for n in names):
                found.append(f"{path.relative_to(root).as_posix()}:{node.lineno}")
    return found


def test_no_script_at_any_depth_imports_from_tests():
    scanned = list((REPO_ROOT / "scripts").rglob("*.py"))
    assert len(scanned) > 20, f"the scan read only {len(scanned)} scripts"
    assert _imports_from_tests(REPO_ROOT) == []


def test_the_tests_import_scan_finds_a_nested_import(tmp_path):
    (tmp_path / "scripts" / "gates").mkdir(parents=True)
    (tmp_path / "scripts" / "gates" / "g.py").write_text(
        "def f():\n    from tests.test_x import y\n    import tests\n", encoding="utf-8")
    assert _imports_from_tests(tmp_path) == ["scripts/gates/g.py:2", "scripts/gates/g.py:3"]
