"""The dashboard workflow publishes what the build wrote, from main, without a forced orphan.

Static checks read .github/workflows/dashboard.yml as YAML. The check script runs on temporary
site directories. Each refusal must exit 1 and name what it refused, so a missing script (exit 2)
cannot pass a refusal test.

The build and the publish are separate jobs on separate runners: the build holds no write token and uploads the
site; the publish holds the token and runs no repository code.
"""

import json
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "dashboard.yml"
CHECK = REPO / "scripts" / "check_dashboard_build.py"
SHA = "0123456789abcdef0123456789abcdef01234567"
# The publish push, exactly. The header carries the token only through the masked variable.
PUBLISH = 'git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $auth" push origin HEAD:gh-pages'
# The repository's Actions policy (Settings, Actions, General) admits only these.
ALLOWED_ACTIONS = ("HNXJ/", "actions/", "github/", "pypa/gh-action-pypi-publish@")
# Strings that name a credential. Only the publish step may hold one.
CREDENTIAL_NAMES = ("secrets.", "github.token", "GITHUB_TOKEN")


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _triggers(doc):
    # PyYAML (YAML 1.1) reads the bare key `on` as the boolean True.
    return doc["on"] if "on" in doc else doc[True]


def _build(doc):
    return doc["jobs"]["build"]


def _publish(doc):
    return doc["jobs"]["publish"]


def _as_list(value):
    return value if isinstance(value, list) else [value]


def _step_index(steps, needle):
    hits = [i for i, s in enumerate(steps) if needle in str(s.get("run", ""))]
    assert len(hits) == 1, f"expected one step running {needle!r}, found {hits}"
    return hits[0]


def test_triggers_are_push_to_main_and_manual_dispatch_only():
    """An ordinary dev push never reaches gh-pages (set 2026-11-29); a push to main does."""
    on = _triggers(_workflow())
    assert set(on) == {"push", "workflow_dispatch"}
    assert set(on["push"]) == {"branches"}
    assert on["push"]["branches"] == ["main"]


def test_a_manual_run_publishes_only_from_main():
    """workflow_dispatch can run on any branch; the guard on each job keeps every other branch off gh-pages."""
    doc = _workflow()
    for job in ("build", "publish"):
        assert doc["jobs"][job].get("if") == "github.ref == 'refs/heads/main'", job


def test_the_build_and_the_publish_are_separate_jobs_and_publish_waits_for_the_build():
    doc = _workflow()
    assert set(doc["jobs"]) == {"build", "publish"}, sorted(doc["jobs"])
    assert _as_list(_publish(doc)["needs"]) == ["build"]
    assert "needs" not in _build(doc)


def test_contents_write_is_granted_to_the_publish_job_only():
    doc = _workflow()
    assert (doc.get("permissions") or {}).get("contents") == "read"
    assert _build(doc)["permissions"] == {"contents": "read"}
    assert _publish(doc)["permissions"] == {"contents": "write"}


def test_the_publish_job_runs_no_build_step():
    """The publish runs no repository code: no build, install, test or figure step may sit in it."""
    steps = _publish(_workflow())["steps"]
    for step in steps:
        run = str(step.get("run", ""))
        for needle in ("build_dashboard", "pytest", "pip install", "generate_figures", "scripts/"):
            assert needle not in run, (step.get("name"), needle)


def test_concurrency_queues_runs_without_cancelling():
    assert _workflow()["concurrency"] == {"group": "dashboard", "cancel-in-progress": False}


def test_the_site_crosses_jobs_only_as_an_artifact_that_keeps_hidden_files():
    """.nojekyll is a hidden file: the upload must include it, and the publish must download the same site."""
    build_steps = _build(_workflow())["steps"]
    uploads = [s for s in build_steps if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert len(uploads) == 1, uploads
    up = uploads[0]["with"]
    assert up["name"] == "site" and up["path"] == "${{ runner.temp }}/site", up
    assert up.get("include-hidden-files") is True, up
    downloads = [s for s in _publish(_workflow())["steps"]
                 if str(s.get("uses", "")).startswith("actions/download-artifact@")]
    assert len(downloads) == 1, downloads
    down = downloads[0]["with"]
    assert down["name"] == "site" and down["path"] == "${{ runner.temp }}/site", down


def test_publish_is_a_non_orphan_non_forced_push_of_the_site_from_the_source_sha():
    steps = _publish(_workflow())["steps"]
    run = steps[_step_index(steps, PUBLISH)]["run"]
    lines = [line.strip() for line in run.splitlines()]
    # Non-orphan: the commit sits on the existing gh-pages history.
    assert "git fetch origin gh-pages" in lines
    assert 'git worktree add --detach "$RUNNER_TEMP/pages" origin/gh-pages' in lines
    assert "--orphan" not in run
    # Not forced: no --force, -f or +refspec on the push. The push authenticates with an explicit header
    # carrying the token, which is masked before the push runs.
    push = [line for line in lines if "push origin HEAD:gh-pages" in line]
    assert push == [PUBLISH], push
    mask = lines.index('echo "::add-mask::$auth"')
    assert lines.index("auth=$(printf 'x-access-token:%s' \"$GH_TOKEN\" | base64 -w0)") < mask < lines.index(PUBLISH)
    # The old files go and only the build's files come in.
    remove = lines.index("git rm -r -q --ignore-unmatch .")
    copy = lines.index('cp -a "$RUNNER_TEMP/site/." .')
    assert remove < copy
    assert any(line.startswith("git commit") and "$GITHUB_SHA" in line for line in lines)


def test_the_checkout_keeps_no_credentials_for_any_job():
    """persist-credentials defaults to true, which writes the token into .git/config. Every checkout of every
    job must turn it off."""
    doc = _workflow()
    checkouts = [s for job in doc["jobs"].values() for s in job["steps"]
                 if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert len(checkouts) == 2, "the check expects one checkout per job"
    for step in checkouts:
        assert (step.get("with") or {}).get("persist-credentials") is False, step


def test_both_jobs_check_out_the_commit_that_triggered_the_run():
    """The publish must publish the commit the build checked, not whatever branch tip the job starts on."""
    doc = _workflow()
    for job in ("build", "publish"):
        checkouts = [s for s in doc["jobs"][job]["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
        assert len(checkouts) == 1, (job, checkouts)
        assert checkouts[0]["with"].get("ref") == "${{ github.sha }}", (job, checkouts[0])


def test_the_publish_refuses_a_site_with_links_or_git_entries_before_it_copies_the_site():
    steps = _publish(_workflow())["steps"]
    run = steps[_step_index(steps, PUBLISH)]["run"]
    assert "-type l" in run and "-name .git" in run, "the publish must refuse links and .git entries"
    refusal = run.index("-type l")
    assert refusal < run.index('cp -a "$RUNNER_TEMP/site/." .'), "the refusal must precede the copy"
    assert "exit 1" in run[refusal:run.index('cp -a "$RUNNER_TEMP/site/." .')]


def test_only_the_publish_step_is_given_the_token():
    doc = _workflow()
    steps = _publish(doc)["steps"]
    publish = steps[_step_index(steps, PUBLISH)]
    assert (publish.get("env") or {}).get("GH_TOKEN") == "${{ secrets.GITHUB_TOKEN }}", publish
    # Every other place in the file: each step, each job's env, the workflow env, each job's permissions.
    offenders = []
    for job_name, job in doc["jobs"].items():
        if job.get("env"):
            offenders.append((job_name, "job env"))
        for step in job["steps"]:
            if step is publish:
                continue
            text = yaml.safe_dump(step)
            if any(name in text for name in CREDENTIAL_NAMES):
                offenders.append((job_name, step.get("name") or step.get("uses")))
    assert not doc.get("env"), "a workflow-level env would reach every job"
    assert not offenders, f"places other than the publish step name a credential: {offenders}"


def test_every_action_in_every_workflow_is_one_the_repository_allows():
    """A disallowed action fails the run at startup, before any job reports."""
    used = []
    workflows = REPO / ".github" / "workflows"
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job in doc["jobs"].values():
            if "uses" in job:  # a reusable workflow
                used.append((path.name, job["uses"]))
            used += [(path.name, s["uses"]) for s in job.get("steps", []) if "uses" in s]
    assert used, "no workflow step uses an action; the scan read nothing"
    # GitHub matches owner names without case; local actions (./) stay in the repository.
    allowed = tuple(prefix.lower() for prefix in ALLOWED_ACTIONS) + ("./",)
    refused = [(name, uses) for name, uses in used if not uses.lower().startswith(allowed)]
    assert not refused, refused


def test_build_runs_before_the_check_and_the_check_before_the_upload():
    steps = _build(_workflow())["steps"]
    build = _step_index(steps, "scripts/build_dashboard.py")
    check = _step_index(steps, "scripts/check_dashboard_build.py")
    upload = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/upload-artifact@"))
    assert build < check < upload


def test_check_step_is_given_the_site_and_the_source_sha():
    steps = _build(_workflow())["steps"]
    run = steps[_step_index(steps, "scripts/check_dashboard_build.py")]["run"]
    assert "site" in run
    assert "$GITHUB_SHA" in run or "${{ github.sha }}" in run


def _site(tmp_path, *, data_commit=SHA, drop=()):
    site = tmp_path / "site"
    site.mkdir()
    files = {
        "index.html": "<!doctype html>",
        "app.js": "",
        "data.json": json.dumps({"generated": {"commit": data_commit, "date": "2026-10-12"}, "validations": []}),
    }
    for name, text in files.items():
        if name not in drop:
            (site / name).write_text(text, encoding="utf-8")
    return site


def _run_check(site, sha=SHA):
    return subprocess.run(
        [sys.executable, str(CHECK), str(site), sha],
        capture_output=True, text=True, cwd=REPO, timeout=120,
    )


def test_check_passes_a_complete_site_whose_commit_matches(tmp_path):
    proc = _run_check(_site(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_check_refuses_a_site_missing_data_json(tmp_path):
    proc = _run_check(_site(tmp_path, drop=("data.json",)))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "data.json" in proc.stdout + proc.stderr


def test_check_refuses_a_data_commit_that_is_not_the_source_sha(tmp_path):
    proc = _run_check(_site(tmp_path, data_commit="f" * 40))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "commit" in (proc.stdout + proc.stderr).lower()


def _dashboard_extra() -> list[str]:
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]["dashboard"]


def test_the_built_data_is_validated_with_jsonschema_between_check_and_upload():
    steps = _build(_workflow())["steps"]
    hits = [i for i, s in enumerate(steps) if "data.schema.json" in str(s.get("run", ""))]
    assert len(hits) == 1, f"expected one step validating against the schema, found {hits}"
    run = steps[hits[0]]["run"]
    assert "jsonschema" in run, "the step must run jsonschema"
    assert any(r.startswith("jsonschema") for r in _dashboard_extra()), "dashboard extra must declare jsonschema"
    assert _step_index(steps, ".[dashboard]") < hits[0], ".[dashboard] must be installed before schema validation"
    assert "$RUNNER_TEMP/site/data.json" in run, "the step must validate the built data.json"
    upload = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/upload-artifact@"))
    assert _step_index(steps, "scripts/check_dashboard_build.py") < hits[0] < upload


BROWSER_TEST = ("tests/test_dashboard_page.py::"
                "test_every_route_renders_in_light_and_dark_without_errors")


def test_a_browser_step_pins_playwright_runs_the_route_test_and_must_not_skip_before_the_upload():
    """CI installs Chromium and runs the route test; a missing browser fails the step instead of
    skipping it."""
    steps = _build(_workflow())["steps"]
    hits = [i for i, s in enumerate(steps) if BROWSER_TEST in str(s.get("run", ""))]
    assert len(hits) == 1, f"expected one step running the route test, found {hits}"
    step = steps[hits[0]]
    extra = _dashboard_extra()
    assert "playwright==1.62.0" in extra, "dashboard extra must pin playwright==1.62.0"
    assert "python -m playwright install --with-deps chromium" in step["run"]
    # pyproject's addopts passes --dist, which pytest rejects (exit 4) without pytest-xdist.
    assert any(r.startswith("pytest-xdist") for r in extra), "dashboard extra must include pytest-xdist for --dist"
    assert _step_index(steps, ".[dashboard]") < hits[0], ".[dashboard] must be installed before route test"
    assert (step.get("env") or {}).get("JNWB_REQUIRE_BROWSER") == "1", (
        "the step must refuse to skip when Chromium cannot launch")
    upload = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/upload-artifact@"))
    assert hits[0] < upload, "the browser step must run before the upload"
