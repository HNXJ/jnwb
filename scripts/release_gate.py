"""Deterministic Release Gate for jnwb.

Pipeline, in the order the steps run:
  0a. Release readiness (state, tree, open/todo stacks, roadmap, closure receipt, main ancestry, facts)
  0. Required release/test tooling present in the active environment
  0b. Declared version unpublished (or --published matches tag build)
  0c. Every declared dependency floor installable on the declared interpreter
  0d. Release body version, Python support and install command match package metadata
  0e. CI concluded success per required leg for HEAD
  2. Harness pre-flight verification gates
  2a. Recorded mutation gaps hold at HEAD
  2b. API docs generator drift check on current and floor interpreters
  3. Clean distribution build (sdist + wheel)
  4. Manifest & forbidden-content inspection
  5. Distribution metadata & README validation (twine check)
  6. Isolated environment wheel installation & pip check
  7. Installed-package smoke verification (scripts/smoke_installed.py)
  8. Every numbered tutorial runs against the installed wheel
  1. Full test suite execution & peak memory check
"""
from __future__ import annotations

import importlib.util, logging, os, pathlib, shutil, subprocess, sys, tarfile, tempfile, time, urllib.error, zipfile
import urllib.request  # noqa: F401  # monkeypatched via release_gate.urllib.request in tests
from typing import List, Tuple

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("release_gate")

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
_bs_spec = importlib.util.spec_from_file_location("_scripts_bootstrap", REPO_ROOT / "scripts" / "_bootstrap.py")
_bs_mod = importlib.util.module_from_spec(_bs_spec)
_bs_spec.loader.exec_module(_bs_mod)
_bs_mod.ensure_repo_root(REPO_ROOT)
_bs_mod.rebind_scripts_package(REPO_ROOT)

from scripts.gates.boundary import git  # noqa: E402
from scripts.release.body import (  # noqa: E402
    BODY_CHECKED, BODY_SKIPPED, LiveBodyOutcome, ReleaseMetadata, _GITHUB_REMOTE_RE, _INSTALL_RE, _PY_SUPPORT_RE,
    _claims_a_floor, _normalize_distribution, _origin_of, _version_tuple, check_live_release_body,
    check_release_body_claims, github_repository, release_metadata, resolve_github_repository)
from scripts.release.ci_status import (  # noqa: E402
    CI_FAILED, CI_UNRESOLVED, CI_VERIFIED, CI_WORKFLOW_PATH, CIOutcome, JobVerdict, PUBLISH_ACTION, SKIP_CI_ENV,
    _MATRIX_REF, _TWINE_UPLOAD, _continues_on_error, _publishes, check_ci_conclusion, evaluate_ci_jobs,
    format_leg_table, publication_continue_on_error, required_ci_jobs, required_ci_workflow_name,
    select_run_for_commit)
from scripts.release.common import (  # noqa: E402
    INDEX_SKIPPED, PYPI_JSON_URL, REQUIRED_EXTRAS, SKIP_INDEX_ENV, SKIPPED_CHECKS, _VERSION_RE, _parse_todo_stack,
    _record_skip, _remove_tree, _split_cells, _text_at, _todo_sections, jnwb_source_version as _jnwb_source_version,
    run_cmd, verified_banner)
from scripts.release.packaging import (  # noqa: E402
    FORBIDDEN_COMPONENTS, FORBIDDEN_SUBSTRINGS, POST_PUBLICATION_FLAG, _FLOOR_RE, _python_excluded,
    archive_content_digest, build_tag_digests, check_floor_is_installable, check_index_matches_tag_build,
    check_resolves_under, check_version_is_not_already_published, declared_dependency_floors,
    declared_extra_requirements, fetch_served_content_digest, forbidden_entries, interpreter_floor_tag,
    lowest_release_satisfying, package_releases, published_versions, unreleased_entry_lines,
    verify_declared_environment)
from scripts.release.readiness import (  # noqa: E402
    DEFERRED_VALUE, FIGURE_REGISTRY_PATH, NEXT_CYCLE, OPEN_STACK, PEAK_MEMORY_GROWTH_FLOOR_MIB,
    PEAK_MEMORY_GROWTH_FRACTION, PEAK_MEMORY_PATH, PEAK_MEMORY_PATH_BEFORE_0_2_13, RECEIPT_MAY_FOLLOW,
    RECEIPT_PATH, RECEIPT_PATHS, RECEIPT_PRE_MOVE_PATH, RECEIPT_FINISHED_FIELD, RELEASE_CYCLE,
    RELEASE_STEP_VALUE, ROADMAP_HEADER, ROADMAP_PATH, STEP_0A_PATHS, TODO_PATH, VERSION_PATH, _BULLET,
    _ENTRY_START, _RELEASE_TAG_RE, _REQUIRED_MARKER, _ROADMAP_ID, _ROADMAP_RELEASE, _SEPARATOR_CELL, _cells,
    _finished_row_history, _is_separator, _logical_lines, _names_operation, _open_rows_in, _peak_rows,
    _previous_release_tag, _receipt_fields, _table_cells, _todo_stack_at, blocker_fixpoint_receipt,
    check_known_gaps_hold, check_release_facts, check_release_readiness, check_state_is_current,
    figure_registry_violation, main_ancestry_violations, open_rows, peak_memory_growth_violations,
    peak_memory_record_violation, receipt_commit_violation, receipt_finished_items, relabelled_after_receipt,
    required_work_outside_held_items, roadmap_rows, table_data_rows, uncommitted_paths, unassembled_fragments)

__all__ = [
    "BODY_CHECKED", "BODY_SKIPPED", "CIOutcome", "CI_FAILED", "CI_UNRESOLVED", "CI_VERIFIED",
    "CI_WORKFLOW_PATH", "DEFERRED_VALUE", "FIGURE_REGISTRY_PATH", "FORBIDDEN_COMPONENTS",
    "FORBIDDEN_SUBSTRINGS", "INDEX_SKIPPED", "JobVerdict", "LiveBodyOutcome", "NEXT_CYCLE",
    "OPEN_STACK", "PEAK_MEMORY_GROWTH_FLOOR_MIB", "PEAK_MEMORY_GROWTH_FRACTION",
    "PEAK_MEMORY_PATH", "PEAK_MEMORY_PATH_BEFORE_0_2_13", "POST_PUBLICATION_FLAG",
    "PUBLISH_ACTION", "PYPI_JSON_URL", "RECEIPT_FINISHED_FIELD", "RECEIPT_MAY_FOLLOW",
    "RECEIPT_PATH", "RECEIPT_PATHS", "RECEIPT_PRE_MOVE_PATH", "RELEASE_CYCLE",
    "RELEASE_STEP_VALUE", "REPO_ROOT", "REQUIRED_EXTRAS", "ROADMAP_HEADER", "ROADMAP_PATH",
    "ReleaseMetadata", "SKIPPED_CHECKS", "SKIP_CI_ENV", "SKIP_INDEX_ENV", "STEP_0A_PATHS",
    "TODO_PATH", "TUTORIAL_EXTRAS", "VERSION_PATH", "_BULLET", "_ENTRY_START", "_FLOOR_RE",
    "_GITHUB_REMOTE_RE", "_INSTALL_RE", "_MATRIX_REF", "_PY_SUPPORT_RE", "_RELEASE_TAG_RE",
    "_REQUIRED_MARKER", "_ROADMAP_ID", "_ROADMAP_RELEASE", "_SEPARATOR_CELL", "_TWINE_UPLOAD",
    "_VERSION_RE", "_cells", "_claims_a_floor", "_continues_on_error", "_finished_row_history",
    "_is_separator", "_logical_lines", "_names_operation", "_normalize_distribution",
    "_open_rows_in", "_origin_of", "_parse_todo_stack", "_peak_rows", "_previous_release_tag",
    "_publishes", "_python_excluded", "_receipt_fields", "_record_skip", "_remove_tree",
    "_split_cells", "_table_cells", "_text_at", "_todo_sections", "_todo_stack_at",
    "_version_tuple", "archive_content_digest", "blocker_fixpoint_receipt", "build_tag_digests",
    "check_ci_conclusion", "check_floor_is_installable", "check_index_matches_tag_build",
    "check_known_gaps_hold", "check_live_release_body", "check_release_body_claims",
    "check_release_facts", "check_release_readiness", "check_resolves_under",
    "check_state_is_current", "check_version_is_not_already_published",
    "declared_dependency_floors", "declared_extra_requirements", "evaluate_ci_jobs",
    "fetch_served_content_digest", "figure_registry_violation", "forbidden_entries",
    "format_leg_table", "git", "github_repository", "interpreter_floor_tag",
    "jnwb_source_version", "lowest_release_satisfying", "main_ancestry_violations",
    "open_rows", "package_releases", "peak_memory_growth_violations",
    "peak_memory_record_violation", "publication_continue_on_error", "published_versions",
    "receipt_commit_violation", "receipt_finished_items", "relabelled_after_receipt",
    "release_metadata", "required_ci_jobs", "required_ci_workflow_name",
    "required_work_outside_held_items", "resolve_github_repository", "roadmap_rows", "run_cmd",
    "select_run_for_commit", "table_data_rows", "uncommitted_paths", "unassembled_fragments",
    "unreleased_entry_lines", "verified_banner", "verify_declared_environment",
]

TUTORIAL_EXTRAS = ("vis", "wavemap", "mne")
def jnwb_source_version(root: pathlib.Path | None = None) -> str:
    """Return the version declared in ``jnwb/__init__.py``."""
    return _jnwb_source_version(root)


def _api_md_check_commands() -> List[List[str]]:
    """Return generate_api_md --check commands for the current and floor interpreters."""
    api_script = str(REPO_ROOT / "scripts" / "generate_api_md.py")
    commands = [[sys.executable, api_script, "--check"]]
    if sys.version_info[:2] != (3, 12):
        py_launcher = shutil.which("py")
        if py_launcher is not None:
            commands.append([py_launcher, "-3.12", api_script, "--check"])
    return commands


def probe_jnwb_file(venv_python: str, cwd: str, env: dict) -> str:
    """Where `import jnwb` resolves under `env`, from `cwd`."""
    probe = subprocess.run([venv_python, "-c", "import jnwb; print(jnwb.__file__)"],
                           cwd=cwd, env=env, capture_output=True, text=True)
    if probe.returncode != 0:
        raise SystemExit(f"`import jnwb` failed in the tutorial environment:\n{probe.stderr}")
    return probe.stdout.strip()


def isolated_env() -> dict:
    """The caller's environment without PYTHONPATH."""
    return {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}


def check_jnwb_installed(purelib: str) -> None:
    """Exit unless the wheel's jnwb package is under `purelib`, the venv's site-packages."""
    if not (pathlib.Path(purelib) / "jnwb" / "__init__.py").is_file():
        raise SystemExit(f"jnwb is not installed in the isolated venv: no jnwb/__init__.py under {purelib}")


def install_wheel_in_venv(venv_dir: pathlib.Path, whl: pathlib.Path) -> Tuple[str, str]:
    """Create the isolated venv, install the wheel into it and run pip check."""
    subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    venv_python = str(venv_dir / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
    env = isolated_env()
    log.info("Installing wheel %s into isolated environment...", whl)
    subprocess.run([venv_python, "-m", "pip", "install", "--upgrade", "pip"], check=True, env=env)
    subprocess.run([venv_python, "-m", "pip", "install", str(whl)], check=True, env=env)
    purelib = subprocess.run(
        [venv_python, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        check=True, capture_output=True, text=True, env=env).stdout.strip()
    check_jnwb_installed(purelib)
    check_res = subprocess.run([venv_python, "-m", "pip", "check"], capture_output=True, text=True, env=env)
    if check_res.returncode != 0:
        log.error("pip check failed: %s\n%s", check_res.stderr, check_res.stdout)
        sys.exit(check_res.returncode)
    log.info("PASS: pip check verified zero broken requirements.")
    return venv_python, purelib
def _run_preflight_checks(head: str | None) -> None:
    log.info("=== STEP 0a: Checking release readiness (section 11, condition 3) ===")
    stack_violations = (check_state_is_current() + check_release_readiness(head=head)
                        + main_ancestry_violations(head=head) + check_release_facts())
    if stack_violations:
        for violation in stack_violations: log.error(violation)
        log.error("Release readiness failed (deferred to %s / %s in %s).", NEXT_CYCLE, RELEASE_STEP_VALUE, TODO_PATH)
        sys.exit(1)
    releases = [r for _, _, r in _parse_todo_stack(_text_at(REPO_ROOT, "HEAD", TODO_PATH))[0]]
    log.info("PASS: open stack empty, no required item remains; %d deferred to %s, %d %s.",
             releases.count(DEFERRED_VALUE), NEXT_CYCLE, releases.count(RELEASE_STEP_VALUE), RELEASE_STEP_VALUE)

    log.info("=== STEP 0: Checking required release/test tooling in the active environment ===")
    missing = verify_declared_environment()
    if missing:
        log.error("Interpreter (%s, Python %s) missing: %s", sys.executable, ".".join(map(str, sys.version_info[:3])), ", ".join(missing))
        log.error('Install: "%s" -m pip install ".[%s]"', sys.executable, ",".join(REQUIRED_EXTRAS))
        sys.exit(1)
    log.info("PASS: tooling from [%s] importable on Python %s.", ",".join(REQUIRED_EXTRAS), ".".join(map(str, sys.version_info[:3])))

    log.info("=== STEP 0b: Checking the declared version against the package index ===")
    version = jnwb_source_version()
    post_publication = POST_PUBLICATION_FLAG in sys.argv[1:]
    if post_publication:
        collisions = check_index_matches_tag_build(version, package_releases("jnwb"), lambda: build_tag_digests(version))
    else:
        collisions = check_version_is_not_already_published(version, published_versions())
    if collisions:
        for problem in collisions: log.error("%s", problem)
        sys.exit(1)
    log.info("PASS: %s %s.", version, "matches tag build" if post_publication else "is unpublished")

    log.info("=== STEP 0c: Checking every declared dependency floor is installable ===")
    tag, floor_problems, floors = interpreter_floor_tag(), [], declared_dependency_floors()
    if not floors:
        log.error("pyproject.toml declares no dependency floors; this check is vacuous")
        sys.exit(1)
    for extra, name, floor in floors:
        floor_problems.extend(check_floor_is_installable(name, floor, package_releases(name), tag, extra))
    if floor_problems:
        for problem in floor_problems: log.error("%s", problem)
        sys.exit(1)
    log.info("PASS: all %d declared floors install on %s.", len(floors), tag)


def _run_remote_release_checks(head: str | None) -> None:
    log.info("=== STEP 0d: Checking the release body against package metadata ===")
    metadata = release_metadata()
    repository, how = resolve_github_repository()
    if repository is None:
        log.error("release body: cannot name GitHub repository: %s", how)
        sys.exit(1)
    log.info("release body: repository %s (%s)", repository, how)
    body_outcome = check_live_release_body(metadata, repo=repository)
    if body_outcome.violations:
        for problem in body_outcome.violations: log.error("release body: %s", problem)
        sys.exit(1)
    if body_outcome.status == BODY_SKIPPED:
        log.warning("SKIP: the release body was NOT checked -- %s", body_outcome.detail)
        _record_skip("release body (STEP 0d)")
    else:
        log.info("PASS: the release body for %s agrees with package metadata (%s).", metadata.version, body_outcome.detail)

    log.info("=== STEP 0e: Resolving the CI conclusion for the commit being qualified ===")
    skip_ci = os.environ.get(SKIP_CI_ENV) == "1"
    ci = CIOutcome(CI_UNRESOLVED, "HEAD unresolved", [], []) if head is None else check_ci_conclusion(head)
    if ci.legs:
        log.info("CI legs for %s:", ci.detail)
        for row in format_leg_table(ci.legs): log.info("%s", row)
    if ci.status == CI_VERIFIED:
        log.info("PASS: every required CI leg ran and concluded success for %s (%s).", (head or "?")[:12], ci.detail)
    else:
        logger = log.warning if skip_ci else log.error
        logger("%s: %s", "CI is NOT green" if ci.status == CI_FAILED else "CI conclusion unresolved", ci.detail)
        for problem in ci.violations: logger("  %s", problem)
        if skip_ci:
            log.warning("SKIPPED: %s=1 set; tagging without CI evidence.", SKIP_CI_ENV)
            _record_skip(f"CI conclusion (STEP 0e, {SKIP_CI_ENV}=1)")
        else:
            log.error("Merge to main and let CI pass, or set %s=1.", SKIP_CI_ENV)
            sys.exit(1)


def _run_staged_distribution_checks() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        staging_dir = pathlib.Path(tmpdir)
        dist_dir = staging_dir / "dist"
        dist_dir.mkdir()
        log.info("=== STEP 3: Building sdist and wheel in staging directory: %s ===", dist_dir)
        run_cmd([sys.executable, "-m", "build", "--outdir", str(dist_dir), str(REPO_ROOT)])
        wheels, sdists = list(dist_dir.glob("*.whl")), list(dist_dir.glob("*.tar.gz"))
        if not wheels or not sdists:
            log.error("Build failed to produce wheel or sdist!")
            sys.exit(1)
        whl, sdist = wheels[0], sdists[0]
        log.info("Produced wheel: %s; sdist: %s", whl.name, sdist.name)

        log.info("=== STEP 4: Inspecting archive manifests ===")
        with zipfile.ZipFile(whl, "r") as z:
            whl_problems = forbidden_entries(z.namelist())
        if whl_problems:
            for problem in whl_problems: log.error("wheel: %s", problem)
            sys.exit(1)
        with tarfile.open(sdist, "r:gz") as t:
            sdist_problems = forbidden_entries(t.getnames())
        if sdist_problems:
            for problem in sdist_problems: log.error("sdist: %s", problem)
            sys.exit(1)
        log.info("PASS: Wheel and sdist archives contain zero forbidden entries.")

        log.info("=== STEP 5: Validating metadata with twine ===")
        run_cmd([sys.executable, "-m", "twine", "check", str(whl), str(sdist)])

        log.info("=== STEP 6: Creating isolated venv for wheel installation ===")
        venv_python, purelib = install_wheel_in_venv(staging_dir / "isolated_venv", whl)

        log.info("=== STEP 7: Executing installed-package smoke tests outside repository ===")
        smoke_env = isolated_env()
        res = subprocess.run(
            [venv_python, str(REPO_ROOT / "scripts" / "smoke_installed.py"),
             "--expected-version", jnwb_source_version(), "--not-under", str(REPO_ROOT)],
            cwd=str(staging_dir), env=smoke_env, capture_output=True, text=True)
        if res.returncode != 0:
            log.error("Smoke test failed:\nSTDOUT:\n%s\nSTDERR:\n%s", res.stdout, res.stderr)
            sys.exit(res.returncode)
        log.info(res.stdout.strip())

        log.info("=== STEP 8: Executing tutorials against the installed wheel ===")
        tutorials = sorted((REPO_ROOT / "examples" / "tutorials").glob("[0-9][0-9]_*.py"))
        if not tutorials:
            log.error("No numbered tutorials found; the tutorial step cannot be verified.")
            sys.exit(1)
        subprocess.run([venv_python, "-m", "pip", "install", f"{whl}[{','.join(TUTORIAL_EXTRAS)}]"], check=True, env=isolated_env())
        tutorial_env = isolated_env()
        tutorial_env["JNWB_EXPECTED_PACKAGE_ROOT"] = purelib
        resolved = probe_jnwb_file(venv_python, str(staging_dir), tutorial_env)
        check_resolves_under(resolved, purelib)
        for tutorial in tutorials:
            res = subprocess.run([venv_python, str(tutorial)], cwd=str(staging_dir), env=tutorial_env, capture_output=True, text=True)
            if res.returncode != 0:
                log.error("Tutorial %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s", tutorial.name, res.stdout, res.stderr)
                sys.exit(res.returncode)
            log.info("PASS: %s executed against the installed wheel.", tutorial.name)
        log.info("PASS: all %d tutorials ran against the installed artifact.", len(tutorials))


def main() -> None:
    try:
        done = git("rev-parse", "HEAD", cwd=REPO_ROOT)
        done.check_returncode()
        head = done.stdout.strip()
    except (subprocess.CalledProcessError, OSError):
        head = None
    _run_preflight_checks(head)
    _run_remote_release_checks(head)

    log.info("=== STEP 2: Running harness pre-flight verification gate ===")
    run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "harness_gate.py")])

    log.info("=== STEP 2a: Recorded mutation gaps still hold at HEAD ===")
    gaps_hold, gaps_report = check_known_gaps_hold()
    log.info(gaps_report)
    if not gaps_hold:
        log.error("A recorded mutation gap no longer matches the measurement; update `known_gaps` in scripts/mutation_harness.py.")
        sys.exit(1)

    log.info("=== STEP 2b: API docs generator drift check ===")
    for cmd in _api_md_check_commands():
        run_cmd(cmd)

    _run_staged_distribution_checks()

    log.info("=== STEP 1: Running full test suite ===")
    started = time.monotonic()
    run_cmd([sys.executable, "-m", "pytest", "-q", "-n", "auto", "--durations=10", "-p", "no:cacheprovider", "tests/"])
    log.info("Suite wall time: %.0f s", time.monotonic() - started)
    run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "measure_peak_memory.py")])

    log.info("=============================================================")
    banner = verified_banner(SKIPPED_CHECKS)
    (log.warning if SKIPPED_CHECKS else log.info)("%s", banner)
    log.info("=============================================================")
if __name__ == "__main__":
    main()
