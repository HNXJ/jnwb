"""Regression tests for CI release / PyPI trigger topology.

Production PyPI is reached only from a `v*` tag push naming a final release, and only after
that run uploaded to TestPyPI and verified the upload from there. The same run then creates the
GitHub Release, its notes checked before it is created. No other event reaches PyPI.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "workflow.yml"

# 0.1.6 dual-trigger condition that caused publish-pypi on both tag push and release.
_LEGACY_DUAL_TRIGGER_IF = (
    "(github.event_name == 'release' && !github.event.release.prerelease "
    "&& github.event.action == 'published') || "
    "(github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v') "
    "&& !contains(github.ref, 'rc'))"
)


def _load_workflow() -> dict:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _publish_pypi_if() -> str:
    jobs = _load_workflow()["jobs"]
    condition = jobs["publish-pypi"]["if"]
    return " ".join(str(condition).split())


class TestWorkflowReleasePolicy:
    def test_publish_pypi_runs_only_on_a_v_tag_push(self):
        condition = _publish_pypi_if()
        assert condition.startswith(
            "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v') && "), condition
        assert " || " not in condition, condition
        assert "release" not in condition.replace("refs/tags/v", ""), condition
        assert "workflow_dispatch" not in condition and "inputs." not in condition, condition

    def test_no_published_release_triggers_the_workflow(self):
        """A second publishing path is a second run that can reach PyPI."""
        triggers = _load_workflow()[True]
        assert "release" not in triggers, sorted(triggers)
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        assert "github.event.release" not in text
        assert "event_name == 'release'" not in text and "event_name != 'release'" not in text

    def test_prerelease_cannot_reach_production_pypi(self):
        """publish-pypi runs only when the verify job says the tag names a final release."""
        assert _publish_pypi_if().endswith(
            " && needs.verify-testpypi.outputs.final == 'true'"), _publish_pypi_if()
        verify = _load_workflow()["jobs"]["verify-testpypi"]
        assert verify["outputs"] == {"final": "${{ steps.kind.outputs.final }}"}, verify.get("outputs")

    def test_the_final_release_rule_agrees_with_pep_440(self):
        """The regex the `kind` step applies, against `packaging`'s own reading. A rule that
        admitted `rc`, `a`, `b` or `dev` would publish a prerelease to PyPI."""
        import subprocess

        from packaging.version import Version

        step = next(s for s in _load_workflow()["jobs"]["verify-testpypi"]["steps"]
                    if s.get("id") == "kind")
        assert " ".join(str(step["env"]["TAG"]).split()) == "${{ github.ref_name }}", step["env"]
        pattern = re.search(r'\[\[ "\$version" =~ (\S+) \]\]', step["run"]).group(1)
        assert 'echo "final=$final" >> "$GITHUB_OUTPUT"' in step["run"], step["run"]
        cases = ["0.2.9", "1.0", "10.20.30", "0.2.9.post1", "0.2.9rc1", "0.2.9a1", "0.2.9b2",
                 "0.2.9.dev3", "0.2.9rc1.post1", "0.2.9.post1.dev1", "1!0.2.9"]
        for version in cases:
            matched = re.fullmatch(pattern, version)
            # Not final by PEP 440 must never match; the epoch spelling may be refused too.
            assert bool(matched) <= (not Version(version).is_prerelease), version
            if "!" not in version:
                assert bool(matched) == (not Version(version).is_prerelease), version
        # The same pattern as bash reads it. `_bash` finds Git's bash, so a WSL launcher in System32
        # cannot stand in for it; with no Git bash the half is skipped with a record, not passed.
        bash = self._bash()
        if bash is None:
            pytest.skip("no Git bash on this machine")
        out = subprocess.run(
            [bash, "-c",
             f'for v in "$@"; do if [[ "$v" =~ {pattern} ]]; then echo "$v"; fi; done',
             "_", *cases], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        assert out.stdout.split() == ["0.2.9", "1.0", "10.20.30", "0.2.9.post1"], out.stdout

    @staticmethod
    def _bash():
        """A POSIX bash, or None. On Windows a bare `bash` can resolve to the WSL launcher in
        System32 ahead of PATH, so Git's own bash is looked up next to `git`."""
        import shutil
        import sys

        if sys.platform != "win32":
            return shutil.which("bash")
        git = shutil.which("git")
        # git.exe sits in Git\cmd, Git\bin or Git\mingw64\bin; bash in Git\usr\bin or Git\bin.
        for base in (Path(git).resolve().parents if git else ()):
            for candidate in (base / "usr" / "bin" / "bash.exe", base / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)
        return None

    def test_the_kind_step_run_in_bash_says_final_only_for_a_final_tag(self, tmp_path):
        """The step itself, not its regex: a `final=true` inserted before the output line, or
        a branch that never reaches `final=true`, passes a test that only reads the pattern."""
        import os
        import subprocess

        import pytest

        bash = self._bash()
        if bash is None:
            pytest.skip("no bash on this machine")
        step = next(s for s in _load_workflow()["jobs"]["verify-testpypi"]["steps"]
                    if s.get("id") == "kind")
        assert set(step["env"]) == {"TAG"}, step["env"]
        script = tmp_path / "kind.sh"
        script.write_bytes(step["run"].encode("utf-8"))
        expected = {"v0.2.9": "true", "v1.0": "true", "v0.2.9.post1": "true",
                    "v0.2.9rc1": "false", "v0.2.9a1": "false", "v0.2.9b1": "false",
                    "v0.2.9.dev1": "false"}
        for tag, final in expected.items():
            output = tmp_path / f"output_{tag}"
            output.write_bytes(b"")
            env = dict(os.environ, TAG=tag, GITHUB_OUTPUT=output.as_posix())
            result = subprocess.run([bash, script.as_posix()], env=env, capture_output=True,
                                    text=True, timeout=60)
            assert result.returncode == 0, (tag, result.stderr)
            lines = output.read_text(encoding="utf-8").splitlines()
            assert lines == [f"final={final}"], (tag, lines)

    def test_legacy_dual_trigger_if_is_rejected(self):
        """Regression: 0.1.6 workflow published on tag push *and* on release."""
        condition = _publish_pypi_if()
        normalized_legacy = " ".join(_LEGACY_DUAL_TRIGGER_IF.split())
        assert condition != normalized_legacy

    def test_testpypi_needs_build_and_pypi_needs_the_verification(self):
        """PyPI waits for the TestPyPI upload and its verification in the same run, and through
        them for the build and every test leg."""
        jobs = _load_workflow()["jobs"]
        assert jobs["publish-testpypi"]["needs"] == "build"
        assert jobs["verify-testpypi"]["needs"] == "publish-testpypi"
        assert jobs["publish-pypi"]["needs"] == "verify-testpypi"

    def test_every_test_leg_and_the_build_are_unconditional_and_required(self):
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.release_gate import required_ci_jobs

        jobs = _load_workflow()["jobs"]
        for jid in ("qualified", "test", "test-floors", "build"):
            assert "if" not in jobs[jid], (jid, jobs[jid].get("if"))
        required = required_ci_jobs(root=REPO_ROOT)
        assert jobs["build"]["name"] in required and jobs["test-floors"]["name"] in required
        assert any(name.startswith("Test (Python ") for name in required), required

    def test_any_condition_makes_a_job_optional_and_none_keeps_it_required(self):
        """No condition is special-cased: the release-event skip no longer exists, so a job
        carrying it is conditional like any other."""
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.release_gate import required_ci_jobs

        workflow = (
            "jobs:\n"
            "  a:\n    name: A\n    if: github.event_name != 'release'\n    runs-on: x\n"
            "  b:\n    name: B\n    if: github.event_name == 'push'\n    runs-on: x\n"
            "  c:\n    name: C\n    runs-on: x\n"
        )
        assert sorted(required_ci_jobs(workflow)) == ["C"]

    def test_tag_push_still_triggers_validation_pipeline(self):
        workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")
        assert re.search(r"tags:\s*\[\s*\"v\*\"\s*\]", workflow_text)
        assert "publish-pypi:" in workflow_text

    def test_every_tag_push_publishes_to_testpypi(self):
        """A final tag's push skipped TestPyPI because the condition required `rc` in the ref,
        and the non-prerelease release run skipped it too, so a final version reached PyPI
        without ever being on TestPyPI."""
        condition = _load_workflow()["jobs"]["publish-testpypi"]["if"]
        text = " ".join(str(condition).split())
        assert "(github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v'))" in text
        assert "'rc'" not in text, "a final tag's push must publish to TestPyPI as well"
        assert "workflow_dispatch" in text

    def test_the_release_event_does_not_upload_to_testpypi_again(self):
        """The tag's push run already uploaded those files; a second upload is refused."""
        text = " ".join(str(_load_workflow()["jobs"]["publish-testpypi"]["if"]).split())
        assert "release" not in text.replace("refs/tags/v", ""), text


class TestATagPushReusesTheMainRunOfItsCommit:
    """A `v*` tag push skips the test and floors legs' steps when a main push run of this workflow
    at the same commit concluded success; the build always runs, so what is published is built
    and checked in the tag's own run.

    What would pass while that is broken: a lookup that accepts a failed or unfinished run, a run
    of another commit or branch (a dev push included), or a lookup on pull requests; a failed
    lookup read as a match; a leg step that runs regardless or skips unconditionally; or a build
    that skips too, leaving TestPyPI files no job in the run built.
    """

    LEGS = ("test", "test-floors")

    @staticmethod
    def _find_step():
        job = _load_workflow()["jobs"]["qualified"]
        steps = [s for s in job["steps"] if s.get("id") == "find"]
        assert len(steps) == 1, job["steps"]
        return job, steps[0]

    def test_only_a_tag_push_looks_for_a_passed_dev_run(self):
        job, step = self._find_step()
        assert job["outputs"] == {"run_id": "${{ steps.find.outputs.run_id }}"}, job["outputs"]
        env = {k: " ".join(str(v).split()) for k, v in step["env"].items()}
        assert env["SHA"] == "${{ github.sha }}", env
        assert env["EVENT_REF"] == "${{ github.event_name }}:${{ github.ref }}", env
        run = step["run"]
        block = re.search(r'^\s*case "\$EVENT_REF" in\n(.*?)^\s*esac\b', run, re.M | re.S)
        assert block, run
        arms = re.findall(r"^\s*([^\s(][^\n]*?)\)[ \t]*\n", block.group(1), re.M)
        assert arms == ["push:refs/tags/v*"], arms
        before = run[:block.start()]
        assert 'run_id=""' in before and "gh api" not in before, before

    def test_the_run_it_accepts_is_a_successful_main_push_of_this_commit(self):
        run = self._find_step()[1]["run"]
        assert "actions/runs?event=push&branch=main&head_sha=$SHA&status=success" in run, run
        assert "scripts/workflow_checks.py qualifying-run" in run, run
        assert "branch=dev" not in run, run

    def test_only_a_passed_main_run_of_this_commit_qualifies(self):
        """The selection the lookup applies, driven with planted listings. A passed run on dev
        does not qualify, nor a failed main run, nor a run of another commit, nor a listing with
        no runs in it (a rate-limit body). A passed main run of this commit does."""
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.workflow_checks import qualifying_run_id

        sha = "a" * 40
        path = ".github/workflows/workflow.yml"

        def run(run_id, *, branch="main", head=sha, conclusion="success"):
            return {"id": run_id, "head_sha": head, "head_branch": branch, "path": path,
                    "conclusion": conclusion}

        assert qualifying_run_id({"workflow_runs": [run(1, branch="dev")]}, sha) == ""
        assert qualifying_run_id({"workflow_runs": [run(2)]}, sha) == "2"
        assert qualifying_run_id({"workflow_runs": [run(3, conclusion="failure")]}, sha) == ""
        assert qualifying_run_id({"workflow_runs": [run(4, head="b" * 40)]}, sha) == ""
        assert qualifying_run_id({"workflow_runs": [run(5, branch="dev"), run(6)]}, sha) == "6"
        assert qualifying_run_id({"message": "API rate limit exceeded"}, sha) == ""

    def test_a_failed_lookup_runs_the_tests(self):
        run = self._find_step()[1]["run"]
        assert "set -e" not in run.replace("set -euo", ""), "a failed lookup must not end the job"
        assert re.search(r'if ! run_id=\$\(gh api .*?\); then\n(?:[^\n]*\n)*?\s*run_id=""\n\s*fi',
                         run, re.S), run
        assert 'echo "run_id=$run_id" >> "$GITHUB_OUTPUT"' in run, run

    def test_each_leg_skips_its_steps_exactly_when_a_run_matched(self):
        jobs = _load_workflow()["jobs"]
        for jid in self.LEGS:
            job = jobs[jid]
            assert job["needs"] == "qualified", (jid, job.get("needs"))
            assert job["env"]["QUALIFIED_BY"] == "${{ needs.qualified.outputs.run_id }}", jid
            report, *work = job["steps"]
            assert report["if"] == "env.QUALIFIED_BY != ''" and "$QUALIFIED_BY" in report["run"]
            assert work, (jid, "a leg has no work steps after its report step")
            for step in work:
                condition = " ".join(str(step.get("if", "")).split())
                assert re.fullmatch(r"(?:.+ && )?env\.QUALIFIED_BY == ''", condition), (
                    jid, step.get("name") or step.get("uses"), condition)

    def test_the_build_runs_in_full_on_every_push(self):
        build = _load_workflow()["jobs"]["build"]
        assert "QUALIFIED_BY" not in str(build) and "qualified" not in str(build.get("if")), build
        assert all("if" not in step for step in build["steps"]), [
            s.get("name") for s in build["steps"] if "if" in s]


class TestTestPyPIBeforePyPI:
    """The tag push publishes to TestPyPI, verifies the upload from there, and only then
    publishes to PyPI, in one run: `needs:` orders the jobs, and PyPI receives this run's
    artifact, each file checked against TestPyPI's hash before the upload.

    What would pass while the order is broken: a download from another run, a hash check that
    runs after the upload, carries `continue-on-error` or an `if:`, or reads another tag.
    """

    @staticmethod
    def _steps():
        return _load_workflow()["jobs"]["publish-pypi"]["steps"]

    def test_nothing_before_the_upload_can_be_skipped_or_forgiven(self):
        job = _load_workflow()["jobs"]["publish-pypi"]
        assert not job.get("continue-on-error"), "publish-pypi is continue-on-error"
        steps = self._steps()
        uploads = [i for i, s in enumerate(steps) if "pypi-publish" in str(s.get("uses", ""))]
        assert len(uploads) == 1, uploads
        for step in steps[:uploads[0] + 1]:
            assert "if" not in step and not step.get("continue-on-error"), step.get("name")

    def test_no_two_jobs_share_a_name(self):
        """Job names are what the release gate reads of a run; two alike cannot be told apart."""
        names = [job.get("name", jid) for jid, job in _load_workflow()["jobs"].items()]
        assert len(names) == len(set(names)), sorted(names)

    def test_pypi_receives_the_files_testpypi_received(self):
        """The artifact is this run's, the one build stored and publish-testpypi uploaded, and
        each file's sha256 must equal TestPyPI's record of it before the upload."""
        jobs = _load_workflow()["jobs"]
        stored = [s for s in jobs["build"]["steps"] if "upload-artifact" in str(s.get("uses", ""))]
        assert len(stored) == 1, stored
        name = stored[0]["with"]["name"]
        for jid in ("publish-testpypi", "publish-pypi"):
            got = [s for s in jobs[jid]["steps"] if "download-artifact" in str(s.get("uses", ""))]
            assert len(got) == 1, (jid, got)
            # Exactly a name and a path: a run-id, token or repository fetches another run's.
            assert got[0]["with"] == {"name": name, "path": "dist/"}, (jid, got[0]["with"])
        steps = self._steps()
        upload = next(i for i, s in enumerate(steps) if "pypi-publish" in str(s.get("uses", "")))
        download = next(i for i, s in enumerate(steps)
                        if "download-artifact" in str(s.get("uses", "")))
        assert download < upload, [s.get("name") for s in steps]
        checks = [s for s in steps[download + 1:upload]
                  if "https://test.pypi.org/pypi/jnwb/$version/json" in str(s.get("run", ""))]
        assert len(checks) == 1, "no step compares the files with TestPyPI before the upload"
        step = checks[0]
        run = step["run"]
        assert " ".join(str(step["env"]["TAG"]).split()) == "${{ github.ref_name }}", step["env"]
        assert "set -euo pipefail" in run and 'version="${TAG#v}"' in run, run
        assert "select(.filename == $name) | .digests.sha256" in run, run
        assert 'have=$(sha256sum "$file" | cut -d\' \' -f1)' in run, run
        assert re.search(r'if \[ -z "\$want" \] \|\| \[ "\$want" != "\$have" \]; then\s*\n'
                         r'[^\n]*\n\s*exit 1\b', run), run
        assert re.search(r'if \[ "\$count" -eq 0 \] \|\| \[ "\$count" -ne "\$remote" \]; then'
                         r'\s*\n[^\n]*\n\s*exit 1\b', run), run

    def test_pypi_publishes_through_the_pypi_environment_with_trusted_publishing(self):
        """The environment carries the approval rule; trusted publishing needs the OIDC token
        and nothing more."""
        job = _load_workflow()["jobs"]["publish-pypi"]
        assert job["environment"] == {"name": "pypi", "url": "https://pypi.org/p/jnwb"}, job
        assert job["permissions"] == {"id-token": "write", "contents": "read"}, job["permissions"]
        upload = [s for s in self._steps() if "pypi-publish" in str(s.get("uses", ""))][0]
        assert "password" not in (upload.get("with") or {}), upload
        assert "repository-url" not in (upload.get("with") or {}), upload

    # --- the verification of the upload from TestPyPI -------------------------------------

    @staticmethod
    def _verify_job():
        jobs = _load_workflow()["jobs"]
        verify = [j for j in jobs.values() if isinstance(j, dict)
                  and "test.pypi.org/simple" in " ".join(str(s.get("run", "")) for s in j["steps"])]
        assert len(verify) == 1, f"expected one job installing from TestPyPI, found {len(verify)}"
        return verify[0]

    def test_the_verify_job_runs_after_the_upload_and_only_after_it(self):
        assert self._verify_job()["needs"] == "publish-testpypi"

    def test_the_verify_job_installs_the_tags_version_from_testpypi(self):
        job = self._verify_job()
        step = next(s for s in job["steps"] if "test.pypi.org/simple" in str(s.get("run", "")))
        run = step["run"]
        assert " ".join(str(step["env"]["TAG"]).split()) == "${{ github.ref_name }}", step["env"]
        assert 'version="${TAG#v}"' in run and '"jnwb==$version"' in run, run
        # Only the candidate comes from TestPyPI; its dependencies resolve on the default index,
        # where no upload to TestPyPI can stand in for them.
        assert re.search(r"pip download --no-cache-dir --no-deps --only-binary :all: \\\n\s*"
                         r'--index-url https://test.pypi.org/simple/ "jnwb==\$version" '
                         r"-d /tmp/candidate;", run), run
        assert "extra-index-url" not in run, run
        assert run.count("test.pypi.org") == 1, run
        assert '/tmp/testpypi_env/bin/pip install --no-cache-dir "${wheels[0]}"\n' in run, run
        assert re.search(r'--expected-version "\$version"', run), run
        # A fresh environment, and the import resolved outside the checkout.
        assert "python -m venv /tmp/testpypi_env" in run and "cd /tmp" in run, run
        assert '--not-under "$GITHUB_WORKSPACE"' in run, run

    def test_the_verify_job_retries_the_install_a_bounded_number_of_times(self):
        run = next(str(s["run"]) for s in self._verify_job()["steps"]
                   if "test.pypi.org/simple" in str(s.get("run", "")))
        loop = re.search(r"for attempt in \$\(seq 1 (\d+)\); do\n(.*?)\n\s*done", run, re.S)
        assert loop, run
        assert f'if [ "$attempt" -eq {loop.group(1)} ]' in loop.group(2), loop.group(2)
        assert re.search(r"\bexit 1\b", loop.group(2)), loop.group(2)

    def test_the_pypi_upload_needs_the_verify_job(self):
        jobs = _load_workflow()["jobs"]
        assert self._verify_job() == jobs["verify-testpypi"]
        assert jobs["publish-pypi"]["needs"] == "verify-testpypi"

    def test_the_verify_job_checks_the_installed_environment(self):
        """`pip check` in the venv under test, between the install and the smoke script: a
        dependency the wheel declares but cannot satisfy fails the verification."""
        run = next(str(s["run"]) for s in self._verify_job()["steps"]
                   if "test.pypi.org/simple" in str(s.get("run", "")))
        lines = [line.strip() for line in run.splitlines()]
        install = lines.index('/tmp/testpypi_env/bin/pip install --no-cache-dir "${wheels[0]}"')
        smoke = next(i for i, line in enumerate(lines) if "smoke_installed.py" in line)
        assert "/tmp/testpypi_env/bin/pip check" in lines[install + 1:smoke], lines

    def test_the_build_job_and_the_verify_job_run_the_same_smoke_script(self):
        jobs = _load_workflow()["jobs"]
        script = '"$GITHUB_WORKSPACE/scripts/smoke_installed.py"'
        for name, job in (("build", jobs["build"]), ("verify", self._verify_job())):
            runs = [str(s.get("run", "")) for s in job["steps"] if script in str(s.get("run", ""))]
            assert len(runs) == 1, f"the {name} job does not run {script} once"
            assert "--expected-version" in runs[0] and "cd /tmp" in runs[0], runs[0]
            assert any("actions/checkout" in str(s.get("uses", "")) for s in job["steps"]), name
        assert (REPO_ROOT / "scripts" / "smoke_installed.py").is_file()

    # Status functions that let a job or step run after something it depends on failed.
    _RUNS_AFTER_FAILURE = re.compile(r"\b(?:always|cancelled|failure)\s*\(")

    def test_no_job_the_pypi_upload_needs_can_be_forgiven(self):
        """A `continue-on-error` job concludes success when it fails, so `needs:` would read a
        failed upload or verification, or a failed job either depends on, as a pass. An `if:`
        with `always()`, `!cancelled()` or `failure()` runs a job after its dependency failed,
        which forgives that failure the same way."""
        jobs = _load_workflow()["jobs"]
        pending = ["publish-pypi"]
        seen = set()
        while pending:
            jid = pending.pop()
            if jid in seen:
                continue
            seen.add(jid)
            job = jobs[jid]
            assert not job.get("continue-on-error"), f"{jid} is continue-on-error"
            assert not self._RUNS_AFTER_FAILURE.search(str(job.get("if", ""))), (jid, job["if"])
            for step in job["steps"]:
                assert not step.get("continue-on-error"), f"{jid}: {step.get('name')!r}"
                assert not self._RUNS_AFTER_FAILURE.search(str(step.get("if", ""))), (
                    jid, step.get("name"), step["if"])
            needs = job.get("needs") or []
            pending.extend([needs] if isinstance(needs, str) else needs)
        assert {"verify-testpypi", "publish-testpypi", "build", "test", "test-floors"} <= seen, seen

    def test_the_status_function_check_sees_each_form(self):
        for condition in ("${{ always() }}", "${{ !cancelled() }}", "failure() || success()",
                          "!cancelled() && github.event_name == 'push'"):
            assert self._RUNS_AFTER_FAILURE.search(condition), condition
        assert not self._RUNS_AFTER_FAILURE.search("github.event_name == 'push'")

    def test_the_smoke_steps_clear_pythonpath_before_they_run(self):
        """The tutorial step clears PYTHONPATH so a checkout cannot satisfy `import jnwb`. The two
        smoke steps check the installed package the same way, so each clears it before its run."""
        build = next(str(s["run"]) for s in _load_workflow()["jobs"]["build"]["steps"]
                     if "smoke_installed.py" in str(s.get("run", "")))
        verify = next(str(s["run"]) for s in self._verify_job()["steps"]
                      if "smoke_installed.py" in str(s.get("run", "")))
        for name, run in (("build", build), ("verify", verify)):
            assert "unset PYTHONPATH" in run, f"the {name} smoke step does not clear PYTHONPATH"
            assert run.index("unset PYTHONPATH") < run.index("smoke_installed.py"), name

    def test_a_yanked_testpypi_file_is_refused_before_upload(self):
        """A yanked file stays listed on TestPyPI with its digest, so a comparison that does not
        read `yanked` passes it, and the file a release was pulled over would reach PyPI."""
        run = next(str(s["run"]) for s in _load_workflow()["jobs"]["publish-pypi"]["steps"]
                   if "test.pypi.org/pypi/jnwb" in str(s.get("run", "")))
        assert ".yanked" in run, "the TestPyPI comparison does not refuse a yanked file"

    def test_the_verify_job_refuses_anything_but_one_wheel(self):
        """Two wheels in /tmp/candidate make `"${wheels[0]}"` an arbitrary pick; zero make
        the install fail on an empty expansion. The step refuses both before installing."""
        run = next(str(s["run"]) for s in self._verify_job()["steps"]
                   if "test.pypi.org/simple" in str(s.get("run", "")))
        assert "wheels=(/tmp/candidate/jnwb-*.whl)" in run, run
        assert '"${#wheels[@]}" -ne 1' in run, (
            "the step does not count the downloaded wheels before installing one")
        assert re.search(r'\bexit 1\b', run), run


class TestTheInstalledSmokeScript:
    """The script the build job and the TestPyPI verification both run. Each check is driven
    to its failure: a check that cannot fail passes an installed package it should refuse.

    The checkout goes on ``PYTHONPATH`` so ``import jnwb`` resolves to it. A directory ahead of
    it holds an ``omission`` stand-in: one that raises ``ModuleNotFoundError`` makes the
    package absent whatever this environment has installed, and an empty one makes it present.
    """

    SCRIPT = REPO_ROOT / "scripts" / "smoke_installed.py"

    @classmethod
    def _run(cls, tmp_path, *args, omission_present=False):
        import os
        import subprocess
        import sys

        shadow = tmp_path / "shadow"
        shadow.mkdir(exist_ok=True)
        (shadow / "omission.py").write_text(
            "" if omission_present else 'raise ModuleNotFoundError("absent in this test")\n',
            encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(shadow), str(REPO_ROOT)])
        return subprocess.run([sys.executable, str(cls.SCRIPT), *args], cwd=tmp_path, env=env,
                              capture_output=True, text=True, timeout=300)

    def test_a_wrong_version_fails(self, tmp_path):
        result = self._run(tmp_path, "--expected-version", "0.0.0.dev999")
        assert result.returncode != 0, result.stdout
        assert "FAIL: installed jnwb is" in result.stderr, result.stderr
        assert "expected 0.0.0.dev999" in result.stderr, result.stderr

    def test_a_package_imported_from_the_checkout_fails(self, tmp_path):
        probe = self._run(tmp_path, "--expected-version", "0.0.0.dev999")
        version = re.search(r"^Installed jnwb version: (\S+)$", probe.stdout, re.M).group(1)
        result = self._run(tmp_path, "--expected-version", version, "--not-under", str(REPO_ROOT))
        assert result.returncode != 0, result.stdout
        assert "FAIL: installed jnwb is" not in result.stderr, result.stderr
        assert "FAIL: jnwb was imported from" in result.stderr, result.stderr
        assert f"inside {REPO_ROOT}" in result.stderr, result.stderr

    def test_an_importable_omission_fails(self, tmp_path):
        result = self._run(tmp_path, "--expected-version", "0.0.0.dev999",
                           omission_present=True)
        assert result.returncode != 0, result.stdout
        assert "RuntimeError: omission is unexpectedly importable!" in result.stderr, (
            result.stderr)
        assert "Installed jnwb version" not in result.stdout, result.stdout

    def test_an_absent_omission_passes_that_check(self, tmp_path):
        """The stand-in really does make the package absent, so the three failures above are
        each the check named, not an import error before it."""
        result = self._run(tmp_path, "--expected-version", "0.0.0.dev999")
        assert "PASS: omission is strictly absent and unimportable" in result.stdout, (
            result.stdout, result.stderr)

    @classmethod
    def _sweep(cls) -> str:
        """The installed-without-extras exports check, read out of the script it ships in.

        Sliced, not copied: a copy drifts from the script, and then these tests pass while
        the script they describe fails. The slice runs after `import jnwb`, so each test
        below selects what that import resolves to.
        """
        import textwrap

        source = cls.SCRIPT.read_text(encoding="utf-8")
        start = source.index("    from jnwb._lazy_exports import OPTIONAL_SUBMODULES")
        end = source.index('    print(f"PASS: installed jnwb')
        return textwrap.dedent(source[start:end])

    @classmethod
    def _run_sweep(cls, tmp_path, body: str, block_plotly: bool):
        import os
        import subprocess
        import sys

        preamble = "\n".join([
            "import sys",
            f"sys.path.append({str(REPO_ROOT)!r})",  # needed: child process has no pythonpath
            "sys.modules['plotly'] = None" if block_plotly else "",
            "sys.modules['mne'] = None" if block_plotly else "",
            "import jnwb",
        ])
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        return subprocess.run(
            [sys.executable, "-c", preamble + "\n" + body],
            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=300)

    def test_the_pass_branch_names_every_export(self, tmp_path):
        """Without Plotly every export resolves except `vis`, which names its extra: the
        sweep exits zero and says how many it cleared."""
        result = self._run_sweep(tmp_path, self._sweep(), block_plotly=True)
        assert result.returncode == 0, result.stderr
        assert "public exports resolved or name their extra" in result.stdout, result.stdout

    def test_a_missing_export_fails_the_sweep(self, tmp_path):
        """A wheel that dropped a module still carries its name in `__all__`: the sweep
        refuses it, naming the missing export."""
        body = "jnwb.__all__ = list(jnwb.__all__) + ['_bogus_missing_export']\n" + self._sweep()
        result = self._run_sweep(tmp_path, body, block_plotly=True)
        assert result.returncode != 0, result.stdout
        assert "Missing exports" in result.stderr and "_bogus_missing_export" in result.stderr, (
            result.stderr)

    def test_a_resolving_optional_submodule_fails_the_sweep(self, tmp_path):
        """With its extra installed, `jnwb.vis` resolves: against a wheel built without
        extras that must not happen, so the sweep refuses it."""
        pytest.importorskip("plotly")
        result = self._run_sweep(tmp_path, self._sweep(), block_plotly=False)
        assert result.returncode != 0, result.stdout
        assert "resolved without the vis extra" in result.stderr, result.stderr


class TestInstalledArtifactVerification:
    """The artifact must be exercised as installed, not as a checkout.

    The tutorials are the only end-to-end consumers of the public API, and they are the
    surface where a packaging omission (a subpackage excluded from the wheel) or a
    source-tree-only import would actually show up. Running them with the repository on
    ``PYTHONPATH`` cannot detect either, so CI must run them against the installed wheel.
    """

    def _build_steps(self) -> list:
        return _load_workflow()["jobs"]["build"]["steps"]

    def _tutorial_step(self) -> dict:
        steps = [
            s for s in self._build_steps()
            if "tutorials" in s.get("name", "").lower()
        ]
        assert steps, (
            "the distribution job runs no tutorial step; the wheel would ship unverified "
            "end-to-end"
        )
        assert len(steps) == 1, f"expected one tutorial step, found {[s['name'] for s in steps]}"
        return steps[0]

    def test_distribution_job_runs_tutorials_against_installed_wheel(self):
        run = self._tutorial_step()["run"]
        assert "clean_env" in run, "tutorials must run on the clean-venv interpreter"
        assert "examples/tutorials" in run, "tutorial sources must be the executed scripts"

    def test_tutorial_step_cannot_import_from_the_checkout(self):
        run = self._tutorial_step()["run"]
        assert "unset PYTHONPATH" in run, (
            "PYTHONPATH must be cleared, otherwise the checkout can satisfy `import jnwb` "
            "and the step proves nothing about the wheel"
        )
        assert "cd /tmp" in run, "the CWD must be outside the repository"

    def test_tutorial_step_runs_after_the_wheel_is_installed(self):
        names = [s.get("name", "") for s in self._build_steps()]
        install = next(i for i, n in enumerate(names) if "clean virtualenv" in n.lower())
        tutorials = next(i for i, n in enumerate(names) if "tutorials" in n.lower())
        assert install < tutorials, "tutorials must run after the wheel is installed"

    def test_release_gate_also_runs_tutorials_against_the_installed_wheel(self):
        gate = (REPO_ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        assert "STEP 8" in gate, "the local release gate must mirror the CI tutorial check"
        assert 'k != "PYTHONPATH"' in gate, (
            "the release gate must strip PYTHONPATH before running tutorials"
        )
        assert 'tutorial_env["JNWB_EXPECTED_PACKAGE_ROOT"]' in gate, (
            "without JNWB_EXPECTED_PACKAGE_ROOT each tutorial's guard imports the checkout, "
            "so STEP 8 runs the source tree, not the wheel"
        )

    def test_release_gate_smoke_step_clears_pythonpath_too(self):
        """STEP 7 runs the installed-package smoke script. It clears PYTHONPATH as CI's smoke step
        does; inheriting it lets the checkout satisfy `import jnwb` at the step meant to prove the
        wheel."""
        gate = (REPO_ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        step7 = gate[gate.index("=== STEP 7"):gate.index("=== STEP 8")]
        assert "smoke_env = isolated_env()" in step7, "STEP 7 does not use the PYTHONPATH-free environment"
        assert "env=smoke_env" in step7, "STEP 7 runs the smoke script with the inherited environment"
        helper = gate[gate.index("def isolated_env"):gate.index("def check_jnwb_installed")]
        assert 'k != "PYTHONPATH"' in helper, "isolated_env does not strip PYTHONPATH"

    def test_release_gate_installs_the_extras_the_ci_tutorial_step_has(self):
        """CI's tutorial step runs after `vis` and `wavemap` are installed into the clean env;
        STEP 8 must install the same, or tutorial 10 fails locally and passes in CI."""
        workflow = (REPO_ROOT / ".github" / "workflows" / "workflow.yml").read_text(encoding="utf-8")
        assert "workflow_checks.py wheel-test-reqs" in workflow, "build job must invoke workflow_checks.py wheel-test-reqs"
        checks_src = (REPO_ROOT / "scripts" / "workflow_checks.py").read_text(encoding="utf-8")
        ci = set(re.findall(r'extras\["(\w+)"\]', checks_src))
        gate = (REPO_ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        local = re.search(r"^TUTORIAL_EXTRAS = \(([^)]*)\)", gate, re.M)
        assert local, "release_gate.py names no TUTORIAL_EXTRAS"
        local = set(re.findall(r'"(\w+)"', local.group(1)))
        assert {"vis", "wavemap"} <= ci, f"fixture: CI installs {sorted(ci)}"
        assert {"vis", "wavemap"} <= local, f"STEP 8 installs {sorted(local)}"

    def test_step8_check_fails_when_jnwb_resolves_outside_purelib(self, tmp_path):
        """With JNWB_EXPECTED_PACKAGE_ROOT dropped, `import jnwb` lands in the checkout, outside
        purelib. STEP 8 must check that before the tutorial loop and fail, naming both paths."""
        gate = (REPO_ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        call = gate.find("check_resolves_under(resolved, purelib)")
        loop = gate.find("for tutorial in tutorials:")
        assert 0 <= call < loop, "STEP 8 must check where jnwb resolves before the tutorial loop"

        from scripts.release_gate import check_resolves_under

        purelib = tmp_path / "site-packages"
        installed = purelib / "jnwb" / "__init__.py"
        checkout = tmp_path / "checkout" / "jnwb" / "__init__.py"
        assert installed.is_relative_to(purelib), "fixture: the installed path is under purelib"
        assert not checkout.is_relative_to(purelib), "fixture: the fallback path is outside purelib"

        check_resolves_under(str(installed), str(purelib))
        with pytest.raises(SystemExit) as failure:
            check_resolves_under(str(checkout), str(purelib))
        message = str(failure.value.code)
        assert str(checkout) in message and str(purelib) in message, message

    def test_step8_refuses_an_empty_purelib_or_an_unknown_resolution(self, tmp_path):
        """An empty purelib makes Path("") the cwd, so a file under the cwd passes the old check.
        An empty or "None" resolution is no evidence, so it is refused with its own message."""
        from scripts.release_gate import check_resolves_under

        cwd_file = Path.cwd() / "jnwb" / "__init__.py"
        assert cwd_file.is_relative_to(Path.cwd()), "fixture: a file under the cwd, which an empty purelib resolves to"
        with pytest.raises(SystemExit, match="cannot verify"):
            check_resolves_under(str(cwd_file), "")
        for resolved in ("", "None"):
            with pytest.raises(SystemExit, match="cannot verify"):
                check_resolves_under(resolved, str(tmp_path / "site-packages"))

    def test_step8_probe_failure_exits_with_the_probes_stderr(self, tmp_path, monkeypatch):
        """A failing `import jnwb` probe must surface its stderr, not a bare CalledProcessError."""
        import subprocess

        from scripts import release_gate

        failing = subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="ModuleNotFoundError: No module named 'jnwb'")
        monkeypatch.setattr(release_gate.subprocess, "run", lambda *args, **kwargs: failing)
        assert failing.returncode != 0, "fixture: the probe fails"
        with pytest.raises(SystemExit) as failure:
            release_gate.probe_jnwb_file("python", str(tmp_path), {})
        assert "No module named 'jnwb'" in str(failure.value.code), failure.value.code

    @staticmethod
    def _pinned_version_literals(source):
        """Every string literal in `source` whose VALUE is exactly a version string.

        A pin is a literal the gate could compare against. A version that merely appears
        inside prose is not: `scripts/release_gate.py` legitimately contains the comment
        "# 7. 0.2.4 additions: wpli, zflip, rdm" inside the smoke script it generates, and
        the log line "No numbered tutorials found; <id> cannot be verified." naming an
        internal item code. This guard used to scan the whole file as one string, so both
        of those failed it the moment the version became exactly `0.2.4`; they had passed
        only because `0.2.4rc1` is not a substring of either.
        """
        import ast

        return {
            node.value
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }

    def test_release_gate_does_not_hardcode_the_expected_version(self):
        import jnwb

        source = (REPO_ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        assert jnwb.__version__ not in self._pinned_version_literals(source), (
            "the release gate pins the current version as a literal; it must derive the "
            "expected version from the source package so it cannot drift"
        )
        assert "def jnwb_source_version" in source

    def test_the_version_pin_guard_would_catch_a_real_pin(self):
        """The guard is only worth having if narrowing it did not defang it."""
        assert "9.9.9" in self._pinned_version_literals('EXPECTED_VERSION = "9.9.9"')
        assert "9.9.9" in self._pinned_version_literals('assert v == "9.9.9"')
        assert "9.9.9" not in self._pinned_version_literals("x = 1  # 9.9.9 additions")
        assert "9.9.9" not in self._pinned_version_literals(
            'log.error("tutorials missing; 9.9.9-03 cannot be verified")'
        )


class TestShippedReleaseMetadataMatchesTheRelease:
    """`jnwb.__status__` and `jnwb.__release_date__` are shipped inside the wheel, so a stale
    value is a false claim in the artifact rather than a stale note in the repository. Both
    drifted during 0.2.4: the package still called itself a Release Candidate after the
    version became final, and carried a release date two days before its own changelog entry.
    Nothing checked either, so nothing caught it.
    """

    @staticmethod
    def _changelog_date(version):
        import re

        text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        m = re.search(r"^## \[" + re.escape(version) + r"\] - (\d{4}-\d{2}-\d{2})\s*$",
                      text, re.MULTILINE)
        assert m, f"CHANGELOG.md has no dated heading for {version}"
        return m.group(1)

    def test_release_date_matches_the_changelog_entry_for_this_version(self):
        import jnwb

        assert jnwb.__release_date__ == self._changelog_date(jnwb.__version__)

    def test_status_agrees_with_the_packaging_classifier(self):
        import jnwb

        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        classifiers = [
            line.split("::")[-1].strip().strip('",')
            for line in pyproject.splitlines()
            if "Development Status ::" in line
        ]
        assert len(classifiers) == 1, classifiers
        # The classifier is spelled "4 - Beta"; the maturity word is what must agree.
        maturity = classifiers[0].split("-")[-1].strip()
        assert jnwb.__status__.lower() == maturity.lower(), (
            f"jnwb.__status__ is {jnwb.__status__!r} but the wheel is classified "
            f"{classifiers[0]!r}"
        )

    def test_a_prerelease_marker_does_not_survive_into_a_final_version(self):
        import jnwb

        final = not any(m in jnwb.__version__ for m in ("rc", "a", "b", "dev"))
        if final:
            assert "candidate" not in jnwb.__status__.lower(), (
                "the version is final but the package still calls itself a release candidate"
            )



class TestPublishCapablePipelineHygiene:
    """Three gaps on a pipeline that can upload to PyPI, each reproduced before repair.

    No workflow-level ``permissions``, so every job inherited the repository default while
    two of them ask for ``id-token: write``. No ``concurrency``, so two pushes in quick
    succession ran overlapping publish-capable pipelines. And ``workflow_dispatch`` defaulted
    to ``testpypi``, so pressing Run workflow without reading the form published.
    """

    def test_a_least_privilege_floor_is_declared_at_the_workflow_level(self):
        permissions = _load_workflow().get("permissions")
        assert permissions == {"contents": "read"}, permissions

    def test_only_the_publish_jobs_raise_that_floor(self):
        """Of the two other jobs that raise it, one reads Actions runs and nothing more, and the
        one that creates the GitHub Release writes contents and nothing more."""
        jobs = _load_workflow()["jobs"]
        raised = {
            name: job["permissions"]
            for name, job in jobs.items()
            if isinstance(job, dict) and "permissions" in job
        }
        assert set(raised) == {"publish-testpypi", "publish-pypi", "qualified",
                               "github-release"}, raised
        assert raised.pop("qualified") == {"actions": "read", "contents": "read"}
        assert raised.pop("github-release") == {"contents": "write"}
        for name, permissions in raised.items():
            assert permissions.get("id-token") == "write", (name, permissions)

    def test_one_run_per_ref(self):
        concurrency = _load_workflow().get("concurrency")
        assert concurrency, "no concurrency group; overlapping runs are possible again"
        assert "github.ref" in concurrency["group"], concurrency

    def test_a_run_that_can_publish_is_never_cancelled_mid_upload(self):
        """Cancelling a tag run is the failure this is meant to prevent."""
        cancel = " ".join(str(_load_workflow()["concurrency"]["cancel-in-progress"]).split())
        assert cancel == "${{ !startsWith(github.ref, 'refs/tags/') }}", cancel
        assert cancel.strip().lower() not in {"true", "${{ true }}"}, cancel

    def test_a_manual_dispatch_publishes_nothing_by_default(self):
        target = _load_workflow()[True]["workflow_dispatch"]["inputs"]["target"]
        assert target["default"] == "none", target
        assert set(target["options"]) == {"none", "testpypi"}, target

    def test_the_default_really_does_reach_no_publish_job(self):
        """The condition, not just the default: `none` must satisfy neither publish job."""
        jobs = _load_workflow()["jobs"]
        for name in ("publish-testpypi", "publish-pypi"):
            condition = " ".join(str(jobs[name]["if"]).split())
            assert "inputs.target == 'none'" not in condition, (name, condition)
        testpypi = " ".join(str(jobs["publish-testpypi"]["if"]).split())
        assert "inputs.target == 'testpypi'" in testpypi, testpypi
        assert "workflow_dispatch" not in " ".join(str(jobs["publish-pypi"]["if"]).split())

    def test_every_third_party_action_is_pinned_to_a_commit(self):
        """A branch ref on a step holding `id-token: write` is whatever that branch becomes."""
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        uses = re.findall(r"^\s*uses:\s*(\S+)", text, re.M)
        assert len(uses) >= 6, f"only {len(uses)} actions found; the sweep is wrong"
        publishers = [u for u in uses if "pypi-publish" in u]
        assert len(publishers) == 2, publishers
        for ref in publishers:
            _, _, version = ref.partition("@")
            assert re.fullmatch(r"[0-9a-f]{40}", version), (
                f"{ref} is not pinned to a commit; a mutable ref can be moved under a step "
                f"that mints an OIDC token for this project"
            )

    def test_each_pin_records_which_version_it_is(self):
        """A bare 40-hex string nobody can read is a pin that never gets updated."""
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        pinned = re.findall(r"uses:\s*\S*pypi-publish@[0-9a-f]{40}\s*#\s*(v[\d.]+)", text)
        assert len(pinned) == 2, f"a pin carries no version comment: {pinned}"
        assert len(set(pinned)) == 1, f"the two publish jobs pin different versions: {pinned}"


class TestTheTagPushCreatesTheRelease:
    """After the PyPI upload the same run creates the GitHub Release, its notes written by
    `scripts/release_body.py` and refused by the body check before `gh release create` runs.

    What would pass while that is broken: a release job that runs before or without the upload,
    a check step that is skipped or forgiven, notes created from another file than the one
    checked, or a Release created with notes GitHub generates.
    """

    BODY_SCRIPT = "python scripts/release_body.py --tag \"$TAG\" --output \"$RUNNER_TEMP/release_body.md\""

    @staticmethod
    def _job():
        return _load_workflow()["jobs"]["github-release"]

    def test_the_release_follows_the_pypi_upload_in_the_tag_push_run(self):
        job = self._job()
        assert job["needs"] == "verify-pypi", job.get("needs")
        condition = " ".join(str(job["if"]).split())
        assert condition == "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
        assert not job.get("continue-on-error")

    def test_the_notes_are_checked_before_the_release_is_created(self):
        steps = self._job()["steps"]
        runs = [str(s.get("run", "")) for s in steps]
        write = [i for i, r in enumerate(runs) if self.BODY_SCRIPT in r]
        create = [i for i, r in enumerate(runs) if "gh release create" in r]
        assert len(write) == 1 and len(create) == 1 and write[0] < create[0], runs
        for step in steps[:create[0] + 1]:
            assert "if" not in step and not step.get("continue-on-error"), step.get("name")
        for i in (write[0], create[0]):
            assert " ".join(str(steps[i]["env"]["TAG"]).split()) == "${{ github.ref_name }}"
        command = " ".join(runs[create[0]].replace("\\\n", " ").split())
        assert command == ('gh release create "$TAG" --verify-tag --title "$TAG" '
                           '--notes-file "$RUNNER_TEMP/release_body.md"'), command
        assert steps[create[0]]["env"]["GH_TOKEN"] == "${{ github.token }}"
        assert any("actions/checkout" in str(s.get("uses", "")) for s in steps[:write[0]])

    def test_no_job_that_can_write_leaves_its_token_in_the_checkout(self):
        """`actions/checkout` stores the job's token in `.git/config` unless told not to; in a
        job with `contents: write` any later step could push with it."""
        jobs = _load_workflow()["jobs"]
        writers = [jid for jid, job in jobs.items()
                   if "write" in (job.get("permissions") or {}).get("contents", "")]
        assert writers == ["github-release"], writers
        for jid in writers:
            checkouts = [s for s in jobs[jid]["steps"]
                         if "actions/checkout" in str(s.get("uses", ""))]
            assert checkouts, jid
            for step in checkouts:
                assert (step.get("with") or {}).get("persist-credentials") is False, (jid, step)

    def test_the_notes_are_checked_before_anything_reaches_pypi(self):
        """A body the check refuses stops the run while PyPI is still untouched."""
        steps = _load_workflow()["jobs"]["verify-testpypi"]["steps"]
        checks = [s for s in steps if self.BODY_SCRIPT in str(s.get("run", ""))]
        assert len(checks) == 1, [s.get("name") for s in steps]
        assert checks[0]["if"] == "steps.kind.outputs.final == 'true'", checks[0].get("if")
        assert not checks[0].get("continue-on-error")
        kind = next(i for i, s in enumerate(steps) if s.get("id") == "kind")
        assert steps.index(checks[0]) > kind

    def test_the_contributing_steps_describe_this_order(self):
        """Steps 4 to 6 of "Releasing" are what a maintainer follows; a step that still says to
        publish a Release by hand would have them do what the workflow no longer reads."""
        text = (REPO_ROOT / ".github" / "CONTRIBUTING.md").read_text(encoding="utf-8")
        section = re.search(r"^## Releasing\n(.*?)^## ", text, re.M | re.S).group(1)
        steps = dict(re.findall(r"^([4-6])\. (.*?)(?=^\d\. |^\*\*|\Z)", section, re.M | re.S))
        assert sorted(steps) == ["4", "5", "6"], sorted(steps)
        four, five = (" ".join(steps[k].split()) for k in ("4", "5"))
        assert "`publish-testpypi`" in four and "`verify-testpypi`" in four, four
        assert "`scripts/release_body.py`" in four, four
        assert "`publish-pypi` needs `verify-testpypi`" in five, five
        assert "this run's distribution artifact" in five and "`pypi` environment" in five, five
        assert "`github-release`" in five and "`check_release_body_claims`" in five, five
        assert "`gh release create`" in five and "for a final version only" in five, five
        jobs = _load_workflow()["jobs"]
        for job_id in re.findall(r"`([a-z]+(?:-[a-z]+)+)`", four + five):
            assert job_id in jobs, job_id
        assert "release: published" not in section and "Create a **GitHub Release**" not in section

    def test_the_body_script_exists_and_reuses_the_release_gates_check(self):
        source = (REPO_ROOT / "scripts" / "release_body.py").read_text(encoding="utf-8")
        assert "from scripts.release_gate import" in source, source[:400]
        for name in ("check_release_body_claims", "release_metadata"):
            assert re.search(rf"^\s+{name},$", source, re.M), name


class TestPython315IsBlockingOnUbuntu:
    """Python 3.15 is a blocking leg of the test matrix on Ubuntu. h5py ships no CPython 3.15 wheel
    yet, so the Ubuntu leg builds it against the system HDF5 headers. The matrix has no Windows
    leg (2026-11-28), so there is no Windows 3.15 leg to exclude.

    What would pass while that is broken: a 3.15 leg without the HDF5 step (h5py fails to build),
    a Windows 3.15 leg (no wheel to install), or 3.15 run in a job outside the matrix, which leaves
    the test matrix unchanged.
    """

    @staticmethod
    def _test_job() -> dict:
        return _load_workflow()["jobs"]["test"]

    def test_python_315_is_in_the_test_matrix(self):
        matrix = self._test_job()["strategy"]["matrix"]
        assert "3.15" in matrix["python-version"], matrix["python-version"]

    def test_the_matrix_runs_ubuntu_only_and_excludes_nothing(self):
        matrix = self._test_job()["strategy"]["matrix"]
        assert matrix["os"] == ["ubuntu-latest"], matrix["os"]
        assert not matrix.get("exclude"), matrix.get("exclude")

    def test_no_separate_test_py315_job_remains(self):
        assert "test-py315" not in _load_workflow()["jobs"]

    def test_the_hdf5_headers_are_installed_on_the_315_leg_before_pip_builds_h5py(self):
        steps = self._test_job()["steps"]
        hdf5 = [i for i, s in enumerate(steps) if "libhdf5-dev" in str(s.get("run", ""))]
        install = [s.get("name") for s in steps].index("Install dependencies")
        assert len(hdf5) == 1 and hdf5[0] < install, (hdf5, install)
        step = steps[hdf5[0]]
        assert "sudo apt-get update" in step["run"], step["run"]
        assert "sudo apt-get install -y libhdf5-dev pkg-config" in step["run"], step["run"]
        assert step.get("if") == "matrix.python-version == '3.15' && env.QUALIFIED_BY == ''", (
            step.get("if"))

    def test_the_install_step_names_the_hdf5_pkgconfig_library(self):
        steps = self._test_job()["steps"]
        install = next(s for s in steps if s.get("name") == "Install dependencies")
        assert install.get("env") == {"HDF5_PKGCONFIG_NAME": "hdf5-serial"}, install.get("env")

    def test_setup_python_allows_prereleases_only_on_the_315_leg(self):
        steps = self._test_job()["steps"]
        setup = [s for s in steps if "setup-python" in str(s.get("uses", ""))]
        assert len(setup) == 1, setup
        assert setup[0]["with"]["allow-prereleases"] == "${{ matrix.python-version == '3.15' }}", (
            setup[0]["with"])


class TestPandas3LegIsNonBlocking:
    """The pandas 3 leg runs the suite on pandas 3, which hdmf's `pandas<3` cap keeps out of the
    install. It reports; no job that publishes or releases waits on it.

    What would pass while this is broken: a leg without `continue-on-error`, which gates the run
    when it fails; a leg that installs pandas 3 but never asserts the version, so pandas 2 would
    pass; or a publish or release job that lists the leg in `needs:`.
    """

    LEG = "test-pandas3"

    def _leg(self) -> dict:
        jobs = _load_workflow()["jobs"]
        assert self.LEG in jobs, sorted(jobs)
        return jobs[self.LEG]

    def _runs(self) -> list[str]:
        return [str(step.get("run", "")) for step in self._leg()["steps"]]

    def test_the_leg_runs_python_313_on_ubuntu(self):
        leg = self._leg()
        assert leg["runs-on"] == "ubuntu-latest", leg["runs-on"]
        setup = [s for s in leg["steps"] if "setup-python" in str(s.get("uses", ""))]
        assert len(setup) == 1 and setup[0]["with"]["python-version"] == "3.13", setup

    def test_the_leg_is_continue_on_error(self):
        assert self._leg().get("continue-on-error") is True, self._leg().get("continue-on-error")

    def test_the_leg_installs_pandas_3_after_jnwb(self):
        # Both installs share one `run:` block, so the order is read within its text.
        body = "\n".join(self._runs())
        jnwb = body.find(".[test,docs,vis,wavemap,mne]")
        pandas = body.find('pip install "pandas>=3')
        assert body.count('pip install "pandas>=3') == 1, body
        assert 0 <= jnwb < pandas, (jnwb, pandas)

    def test_the_leg_prints_and_asserts_the_pandas_major_version(self):
        body = "\n".join(self._runs())
        assert re.search(r"print\(pandas\.__version__\)", body), body
        assert re.search(r"assert pandas\.__version__\.startswith\(['\"]3['\"]\)", body), body

    def test_the_suite_runs_after_the_version_assertion(self):
        runs = self._runs()
        check = [i for i, run in enumerate(runs) if "assert pandas.__version__" in run]
        suite = [i for i, run in enumerate(runs) if "pytest -n auto -q tests/" in run]
        assert len(check) == 1 and len(suite) == 1 and check[0] < suite[0], (check, suite)

    def test_no_job_needs_the_leg_and_no_publish_or_release_job_is_gated_by_it(self):
        jobs = _load_workflow()["jobs"]
        assert self.LEG in jobs, sorted(jobs)
        for jid in ("publish-testpypi", "verify-testpypi", "publish-pypi", "github-release"):
            assert jid in jobs, jid
        for jid, job in jobs.items():
            needs = job.get("needs") or []
            needs = [needs] if isinstance(needs, str) else needs
            assert self.LEG not in needs, f"{jid} needs {self.LEG}"


#: The release gate's required jobs under the minor-release matrix (2026-11-28):
#: Ubuntu 3.12 and 3.15 only (the matrix has no Windows leg). Before that matrix the set held
#: ten names, with the 3.13 and 3.14 legs and a Windows figures leg (baseline 0d6b9d63); the lookup
#: job has read `main` runs since 0.2.14, and the floors leg moved to ubuntu-24.04 on 2026-11-08. The pandas
#: 3 leg is not required.
def _baseline_required_jobs() -> list[str]:
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
    from scripts.gates.versions import python_ci_requirement

    _, required_versions = python_ci_requirement(REPO_ROOT)
    return sorted([
        "Build & Validate Distribution",
        "Find a passed main run of this commit",
        "Test (dependency floors, Python 3.12.0 on ubuntu-24.04)",
        *(f"Test (Python {v} on ubuntu-latest)" for v in required_versions),
    ])


BASELINE_REQUIRED_JOBS = _baseline_required_jobs()


class TestContinueOnErrorJobsAreNotRequired:
    """A job that reports and does not gate is not one the release gate requires.

    What would pass while this is broken: a continue-on-error job listed as required, so a red
    report reads as a red CI conclusion; or the exclusion widened so a gating job drops out.
    """

    WITH_FLAG = (
        "jobs:\n"
        "  gate:\n    name: Gate\n    runs-on: x\n"
        "  report:\n    name: Report\n    continue-on-error: true\n    runs-on: x\n"
    )
    WITHOUT_FLAG = (
        "jobs:\n"
        "  gate:\n    name: Gate\n    runs-on: x\n"
        "  report:\n    name: Report\n    runs-on: x\n"
    )

    def test_a_continue_on_error_job_is_not_listed(self):
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.release_gate import required_ci_jobs

        assert sorted(required_ci_jobs(self.WITH_FLAG)) == ["Gate"]

    def test_the_same_job_without_the_flag_is_listed(self):
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.release_gate import required_ci_jobs

        assert sorted(required_ci_jobs(self.WITHOUT_FLAG)) == ["Gate", "Report"]

    def test_the_live_pandas_leg_is_not_required_and_no_other_job_moved(self):
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.release_gate import required_ci_jobs

        names = required_ci_jobs(root=REPO_ROOT)
        assert len(names) == len(BASELINE_REQUIRED_JOBS) and names, names
        assert not any(name.startswith("Test (pandas 3") for name in names), names
        assert sorted(names) == BASELINE_REQUIRED_JOBS, sorted(set(names) ^ set(BASELINE_REQUIRED_JOBS))


#: The actions a workflow may run. Each is pinned to a full commit SHA, with the tag it was
#: resolved from in a trailing comment. An action not listed here is refused by name.
ALLOWED_ACTIONS = frozenset({
    "actions/checkout",
    "actions/download-artifact",
    "actions/setup-python",
    "actions/upload-artifact",
    "pypa/gh-action-pypi-publish",
})
_USES_LINE = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
_TAG_COMMENT = re.compile(r"\s+#\s*v\d+(?:\.\d+)*\s*")


def _uses_violations(text):
    """Each `uses:` line that is not an allow-listed action at a full commit SHA with its tag."""
    found = []
    for line in text.splitlines():
        match = _USES_LINE.match(line)
        if match is None:
            continue
        ref, rest = match.groups()
        if ref.startswith("./.github/actions/"):
            assert (REPO_ROOT / ref.removeprefix("./")).is_dir(), f"missing local action: {ref}"
            continue
        action, _, pin = ref.partition("@")
        if action not in ALLOWED_ACTIONS:
            found.append(f"not allow-listed: {ref}")
        elif re.fullmatch(r"[0-9a-f]{40}", pin) is None:
            found.append(f"not pinned to a full commit SHA: {ref}")
        elif _TAG_COMMENT.fullmatch(rest) is None:
            found.append(f"no trailing tag comment: {ref}")
    return found


class TestActionsArePinnedToFullShas:
    def test_every_uses_line_in_every_workflow_is_allow_listed_and_pinned(self):
        """A tag can move, so `@v4` runs whatever it names that day. The scan counts the lines it
        examined, so an empty scan cannot pass."""
        paths = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        assert paths, "no workflow file found"
        examined = 0
        problems = []
        for path in paths:
            text = path.read_text(encoding="utf-8")
            examined += sum(1 for line in text.splitlines() if _USES_LINE.match(line))
            problems += [f"{path.name}: {found}" for found in _uses_violations(text)]
        assert examined > 0, "no `uses:` line was examined"
        assert not problems, "\n".join(problems)

    def test_an_unpinned_or_unlisted_action_is_refused(self):
        """One fixture line per refusal and one that passes, so each message is shown to fire."""
        sha = "11d5960a326750d5838078e36cf38b85af677262"
        fixture = "\n".join([
            "      - uses: actions/checkout@v4",
            f"      - uses: actions/checkout@{sha}",
            f"      - uses: evil/action@{sha}  # v1",
            f"      - uses: actions/checkout@{sha}  # v4",
        ])
        assert _uses_violations(fixture) == [
            "not pinned to a full commit SHA: actions/checkout@v4",
            f"no trailing tag comment: actions/checkout@{sha}",
            f"not allow-listed: evil/action@{sha}",
        ]


class TestTheHarnessGateReadsABuiltState:
    """Gate 20 reads artifacts/state.md, and passes over it while the file is absent, as on a
    fresh checkout. Each job that runs the harness gate builds the state in the same job, before
    every run of the gate.

    What would pass while this is broken: a job that runs the gate with no build step before it;
    a build step placed after the gate it should feed; or a check that finds no gate and so
    examines nothing.
    """

    @staticmethod
    def _gate_violations(jobs):
        """How many harness-gate steps `jobs` run, and each one with no state build before it."""
        examined, problems = 0, []
        for jid, job in jobs.items():
            steps = job.get("steps") or []
            runs = [str(step.get("run", "")) for step in steps]
            builds = [i for i, run in enumerate(runs) if "reconstruct_state.py" in run]
            for gate in (i for i, run in enumerate(runs) if "harness_gate.py" in run):
                examined += 1
                if not any(build < gate for build in builds):
                    problems.append(f"{jid}: {steps[gate].get('name', gate)!r}")
        return examined, problems

    def test_every_run_of_the_harness_gate_follows_a_state_build_in_its_job(self):
        examined, problems = self._gate_violations(_load_workflow()["jobs"])
        assert examined > 0, "no job runs the harness gate; the check examined nothing"
        assert problems == [], problems

    def test_a_gate_with_no_build_before_it_in_its_job_is_refused(self):
        """One planted job per case: a build before the gate passes; after it, or absent, fails."""
        workflow = yaml.safe_load(
            "jobs:\n"
            "  built:\n    steps:\n"
            "      - run: python scripts/reconstruct_state.py\n"
            "      - run: python scripts/harness_gate.py\n"
            "  built-late:\n    steps:\n"
            "      - run: python scripts/harness_gate.py\n"
            "      - run: python scripts/reconstruct_state.py\n"
            "  unbuilt:\n    steps:\n"
            "      - run: python scripts/harness_gate.py\n"
        )
        examined, problems = self._gate_violations(workflow["jobs"])
        assert examined == 3, examined
        assert sorted(p.split(":")[0] for p in problems) == ["built-late", "unbuilt"], problems


class TestTheMatrixIsUbuntuOnlyAndRunsTheRequiredVersions:
    """The test matrix runs on Ubuntu only (2026-11-28). It runs every Python version the release
    requires: the floor and the newest declared version at a minor release, every declared version at
    a major release (``scripts/gates/versions.py``).

    What would pass while this is broken: a required version missing from the matrix, a leg
    excluded beyond the one named, or a check that reads the matrix without the required versions.
    """

    @staticmethod
    def _matrix() -> dict:
        return _load_workflow()["jobs"]["test"]["strategy"]["matrix"]

    @staticmethod
    def _required() -> tuple:
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.gates.versions import python_ci_requirement

        kind, required = python_ci_requirement(REPO_ROOT)
        assert kind is not None, "jnwb/__init__.py must declare an X.Y.Z version"
        return required

    def _unexplained(self, matrix: dict, required: tuple | None = None) -> set:
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.workflow_checks import missing_matrix_legs

        needed = self._required() if required is None else required
        return missing_matrix_legs(matrix, needed)

    def test_the_matrix_runs_every_required_leg_on_ubuntu(self):
        assert self._unexplained(self._matrix()) == set()

    def test_the_matrix_has_no_windows_leg(self):
        assert self._matrix()["os"] == ["ubuntu-latest"], self._matrix()["os"]

    def test_a_major_release_requires_every_declared_version(self):
        import copy

        minor_matrix = copy.deepcopy(self._matrix())
        minor_matrix["python-version"] = ["3.12", "3.15"]
        assert self._unexplained(minor_matrix, ("3.12", "3.13", "3.14", "3.15")) == {
            ("ubuntu-latest", "3.13"), ("ubuntu-latest", "3.14"),
        }

    def test_a_removed_floor_leg_is_refused(self):
        import copy

        matrix = copy.deepcopy(self._matrix())
        matrix["python-version"] = [v for v in matrix["python-version"] if v != "3.12"]
        # The figures include names the floor leg too; GitHub would run it as a new leg, so it goes as well.
        matrix["include"] = [leg for leg in matrix.get("include", []) if leg["python-version"] != "3.12"]
        assert self._unexplained(matrix) == {("ubuntu-latest", "3.12")}

    def test_a_removed_newest_leg_is_refused(self):
        import copy

        matrix = copy.deepcopy(self._matrix())
        matrix["python-version"] = [v for v in matrix["python-version"] if v != "3.15"]
        assert self._unexplained(matrix) == {("ubuntu-latest", "3.15")}

    def test_an_exclude_that_removes_a_required_leg_is_refused(self):
        import copy

        matrix = copy.deepcopy(self._matrix())
        matrix["exclude"] = [{"os": "ubuntu-latest", "python-version": "3.12"}]
        assert self._unexplained(matrix) == {("ubuntu-latest", "3.12")}


class TestTheUploadToPyPIIsVerifiedAfterIt:
    """The release as PyPI serves it. A verify job after publish-pypi installs the tag's version from
    PyPI, checks its wheel against the build artifact of this run, then runs pip check and the
    installed smoke script. github-release waits for that job, so the release is created only
    after the check passed.

    What would pass while this is broken: a job that reads the index but not the build artifact, a
    comparison that a failure does not stop, an install from TestPyPI, or a release that does not
    wait for the check.
    """

    @staticmethod
    def _job() -> dict:
        return _load_workflow()["jobs"]["verify-pypi"]

    def test_the_verify_job_follows_the_pypi_upload_under_the_same_condition(self):
        jobs = _load_workflow()["jobs"]
        job = self._job()
        assert "publish-pypi" in job["needs"], job["needs"]
        assert " ".join(str(job["if"]).split()) == " ".join(str(jobs["publish-pypi"]["if"]).split())
        assert not job.get("continue-on-error"), "verify-pypi is continue-on-error"
        assert jobs["github-release"]["needs"] == "verify-pypi", jobs["github-release"]["needs"]

    def test_the_release_installed_from_pypi_has_the_build_wheel_and_passes_pip_check_and_smoke(self):
        steps = self._job()["steps"]
        downloads = [s for s in steps if "download-artifact" in str(s.get("uses", ""))]
        assert len(downloads) == 1 and downloads[0]["with"] == {
            "name": "python-package-distributions", "path": "dist/"}, downloads
        run = "\n".join(str(s.get("run", "")) for s in steps)
        lines = [line.strip() for line in run.splitlines()]
        assert "--index-url https://pypi.org/simple/" in run and "test.pypi.org" not in run, run
        compare = next(i for i, line in enumerate(lines) if "scripts/workflow_checks.py same-wheel" in line)
        install = next(i for i, line in enumerate(lines)
                       if line.startswith("/tmp/pypi_env/bin/pip install --no-cache-dir"))
        check = lines.index("/tmp/pypi_env/bin/pip check")
        smoke = next(i for i, line in enumerate(lines) if "scripts/smoke_installed.py" in line)
        assert compare < install < check < smoke, (compare, install, check, smoke)
        assert '--not-under "$GITHUB_WORKSPACE"' in run and "unset PYTHONPATH" in run, run

    def test_a_fetched_wheel_with_another_sha256_is_refused(self, tmp_path):
        """The comparison is a function: a planted mismatch fails it, and a byte-identical copy
        passes."""
        import hashlib
        import sys

        if str(REPO_ROOT) not in sys.path:
            sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath
        from scripts.workflow_checks import wheel_problem

        built = tmp_path / "jnwb-9.9.9-py3-none-any.whl"
        fetched = tmp_path / "fetched.whl"
        built.write_bytes(b"the build artifact")
        fetched.write_bytes(b"the build artifact")
        assert wheel_problem(built, fetched) == ""
        fetched.write_bytes(b"a different wheel")
        problem = wheel_problem(built, fetched)
        assert hashlib.sha256(b"the build artifact").hexdigest() in problem, problem
        assert hashlib.sha256(b"a different wheel").hexdigest() in problem, problem


def test_every_job_that_runs_the_gates_checks_out_the_tags():
    """Gate 15 resolves the newest v* tag HEAD descends from and fails in a clone with none, so
    a job that runs pytest (tests/test_every_gate_runs.py runs every gate) or harness_gate.py
    must check out full history: a shallow checkout turned every test leg red at c53c78fe."""
    examined, shallow = [], []
    for name, job in _load_workflow()["jobs"].items():
        steps = job.get("steps", [])
        runs = " ".join(str(step.get("run", "")) for step in steps)
        if "pytest" not in runs and "harness_gate.py" not in runs:
            continue
        examined.append(name)
        for step in steps:
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                if (step.get("with") or {}).get("fetch-depth") != 0:
                    shallow.append(name)
    assert len(examined) >= 3, examined  # test, test-floors, the pandas leg and build at least
    assert not shallow, f"jobs that run the gates from a shallow checkout: {shallow}"


RUFF_PINNED_SPEC = re.compile(r"^ruff==\d+\.\d+\.\d+$")
RUFF_C901_COMMAND = "ruff check --select C901 jnwb/"


def test_one_ci_job_installs_a_pinned_ruff_and_runs_the_c901_ceiling():
    """tests/test_complexity_ceiling.py skips wherever ruff is absent, so ruff is pinned in the
    `[test]` extra of pyproject.toml and one CI leg installs `.[test,...]` before running C901."""
    import tomllib

    test_reqs = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]["test"]
    pinned = [r for r in test_reqs if RUFF_PINNED_SPEC.match(r)]
    assert len(pinned) == 1, f"ruff pin in [test] extra: {pinned}"

    installs, checks = [], []
    for name, job in _load_workflow()["jobs"].items():
        for index, step in enumerate(job.get("steps", [])):
            lines = [line.strip() for line in str(step.get("run", "")).splitlines()]
            for line_no, line in enumerate(lines):
                if "pip install" in line and "[test" in line:
                    installs.append((name, index, line_no))
                if line == RUFF_C901_COMMAND:
                    checks.append((name, index, line_no))
                    guard = str(step.get("if", ""))
    assert checks and "matrix.os == 'ubuntu-latest'" in guard, f"ruff step condition: {checks and guard!r}"
    assert "matrix.python-version == '3.12'" in guard, f"ruff step condition: {guard!r}"
    assert len(checks) == 1, f"lines that run `{RUFF_C901_COMMAND}`: {checks}"
    same_job = [pos for pos in installs if pos[0] == checks[0][0] and pos[1:] < checks[0][1:]]
    assert same_job, f"check runs without `.[test,...]` install in {checks[0][0]}: {installs}"


def test_workflow_checks_subcommands(tmp_path):
    """a19i-19: workflow_checks.py floors-in, floors-check, and wheel-test-reqs work cleanly."""
    from scripts import workflow_checks

    floors_in = tmp_path / "floors.in"
    workflow_checks.write_floors_in(floors_in)
    assert "numpy>=" in floors_in.read_text(encoding="utf-8")

    reqs_out = tmp_path / "test-reqs.txt"
    workflow_checks.write_wheel_test_reqs(REPO_ROOT / "pyproject.toml", reqs_out)
    reqs_text = reqs_out.read_text(encoding="utf-8")
    assert "pytest>=" in reqs_text and "mkdocs>=" in reqs_text

    lock_ok = tmp_path / "floors.lock"
    from scripts.release_gate import declared_dependency_floors
    core = [(n, f) for extra, n, f in declared_dependency_floors() if not extra]
    lock_ok.write_text("".join(f"{n}=={f}\n" for n, f in core), encoding="utf-8")
    floors_txt = tmp_path / "floors.txt"
    assert workflow_checks.check_floors_lock(lock_ok, floors_txt) == []
    assert "numpy==" in floors_txt.read_text(encoding="utf-8")

    lock_bad = tmp_path / "floors_bad.lock"
    lock_bad.write_text(
        "".join(f"{n}==99.0.0\n" if n == "numpy" else f"{n}=={f}\n" for n, f in core),
        encoding="utf-8",
    )
    assert workflow_checks.check_floors_lock(lock_bad, tmp_path / "floors_bad.txt") == ["numpy"]


def test_workflow_checks_floors_runs_stdlib_only(tmp_path):
    """test-floors runs floors-in and floors-check before PyYAML or project deps are installed."""
    import subprocess
    import sys

    floors_in = tmp_path / "floors.in"
    res_in = subprocess.run(
        [sys.executable, "-S", str(REPO_ROOT / "scripts" / "workflow_checks.py"), "floors-in", "--out", str(floors_in)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert res_in.returncode == 0, res_in.stderr
    in_text = floors_in.read_text(encoding="utf-8")
    assert "numpy>=" in in_text

    floors_lock = tmp_path / "floors.lock"
    floors_lock.write_text(in_text.replace(">=", "=="), encoding="utf-8")
    floors_txt = tmp_path / "floors.txt"
    res_check = subprocess.run(
        [
            sys.executable,
            "-S",
            str(REPO_ROOT / "scripts" / "workflow_checks.py"),
            "floors-check",
            "--lock",
            str(floors_lock),
            "--out",
            str(floors_txt),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert res_check.returncode == 0, res_check.stderr
    assert "numpy==" in floors_txt.read_text(encoding="utf-8")


def test_ci_312_leg_enforces_optional_torch_and_jax():
    """17-133: the 3.12 test leg installs .[torch,jax] and sets JNWB_REQUIRE_TORCH/JAX=1."""
    test_job = _load_workflow()["jobs"]["test"]
    opt_step = next(s for s in test_job["steps"] if s.get("name") == "Install optional torch and jax extras")
    run_step = next(s for s in test_job["steps"] if s.get("name") == "Run pytest")
    assert "3.12" in str(opt_step.get("if", ""))
    assert ".[torch,jax]" in opt_step["run"]
    env = run_step["env"]
    assert "JNWB_REQUIRE_TORCH" in env and "3.12" in str(env["JNWB_REQUIRE_TORCH"])
    assert "JNWB_REQUIRE_JAX" in env and "3.12" in str(env["JNWB_REQUIRE_JAX"])


def test_require_optional_fails_when_env_switch_is_set(monkeypatch, require_optional):
    """17-133: require_optional fails instead of skipping when its env switch is 1."""
    from _pytest.outcomes import Failed, Skipped

    monkeypatch.delenv("JNWB_REQUIRE_TORCH", raising=False)
    with pytest.raises(Skipped):
        require_optional("_nonexistent_pkg_for_17_133_test", "JNWB_REQUIRE_TORCH")

    monkeypatch.setenv("JNWB_REQUIRE_TORCH", "1")
    with pytest.raises(Failed):
        require_optional("_nonexistent_pkg_for_17_133_test", "JNWB_REQUIRE_TORCH")
