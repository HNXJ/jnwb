"""GitHub Actions workflow conclusion and publication-safety checks."""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
from typing import Iterable, List, NamedTuple, Optional, Tuple

import yaml

from scripts.release.common import REPO_ROOT

CI_WORKFLOW_PATH = ".github/workflows/workflow.yml"

#: Set to "1" to tag without resolving CI. Named, logged loudly and never the default: the
#: whole point of the check is that a red pipeline must not be taggable by omission.
SKIP_CI_ENV = "JNWB_SKIP_CI_CHECK"

#: Every required leg ran and concluded success. The only value that is a pass.
CI_VERIFIED = "verified"
#: CI was resolved and is not green. A defect in the commit.
CI_FAILED = "failed"
#: CI could not be resolved -- no ``gh``, no auth, no network, no run for this SHA, a run
#: still executing, unreadable output. Not a defect in the commit and not a pass either;
#: kept distinct from :data:`CI_FAILED` so the operator is told which problem they have.
CI_UNRESOLVED = "unresolved"


class CIOutcome(NamedTuple):
    """Tri-state, so "could not tell" can never be read as "green"."""

    status: str
    detail: str
    legs: List[Tuple[str, str, str]]   # (job name, status, conclusion)
    violations: List[str]


_MATRIX_REF = re.compile(r"\$\{\{\s*matrix\.([A-Za-z0-9_.\-]+)\s*\}\}")

def required_ci_jobs(workflow: Optional[str] = None,
                     root: Optional[pathlib.Path] = None) -> List[str]:
    """The job names that must have run and passed, expanded over the strategy matrix.

    Derived from the workflow file, for the reason recorded at :data:`CI_WORKFLOW_PATH`.

    A job carrying an ``if:`` is excluded: the publish jobs are conditional by design and
    report ``skipped`` on an ordinary push, so requiring them would make the check fail for
    every commit and therefore be switched off. A job *without* an ``if:`` is unconditional,
    and ``skipped`` on such a job means an upstream ``needs:`` never produced it -- which is
    exactly the shape this check exists to catch. Measured at 30c425cf: ``Build & Validate
    Distribution`` is ``needs: test``, and with four test legs red it reported ``skipped``
    rather than ``failure``. A rule reading "no job concluded failure" calls that green.

    A job carrying ``continue-on-error: true`` is excluded for the opposite reason: it reports
    and does not gate. Its failure must not turn the commit's CI conclusion red, so the release
    gate does not require it.
    """
    import itertools


    if workflow is None:
        workflow = ((root or REPO_ROOT) / CI_WORKFLOW_PATH).read_text(encoding="utf-8")
    document = yaml.safe_load(workflow) or {}
    jobs = document.get("jobs") or {}

    names: List[str] = []
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        if "if" in job:
            continue
        # Reports and does not gate: see the docstring.
        if job.get("continue-on-error") is True:
            continue
        template = str(job.get("name") or job_id)
        matrix = ((job.get("strategy") or {}).get("matrix")) or {}
        axes = {
            key: value for key, value in matrix.items()
            if isinstance(value, list) and key not in ("include", "exclude")
        }
        if not axes or not _MATRIX_REF.search(template):
            names.append(template.strip())
            continue
        keys = sorted(axes)
        legs = [
            {k: str(v) for k, v in zip(keys, combination)}
            for combination in itertools.product(*(axes[key] for key in keys))
        ]
        # An `exclude` entry removes each leg that matches it on all of its keys.
        for excluded in matrix.get("exclude") or []:
            legs = [leg for leg in legs
                    if not all(leg.get(k) == str(v) for k, v in excluded.items())]
        # An `include` entry adds its keys to each leg it matches on the matrix axes, and is a leg
        # of its own only when it matches none.
        for included in matrix.get("include") or []:
            entry = {k: str(v) for k, v in included.items()}
            shared = {k: v for k, v in entry.items() if k in axes}
            matched = [leg for leg in legs if all(leg[k] == v for k, v in shared.items())]
            if matched:
                for leg in matched:
                    leg.update(entry)
            else:
                legs.append(entry)
        for values in legs:
            names.append(_MATRIX_REF.sub(
                lambda m: values.get(m.group(1), m.group(0)), template).strip())
    return names


def required_ci_workflow_name(workflow: Optional[str] = None,
                              root: Optional[pathlib.Path] = None) -> Optional[str]:
    """Top-level ``name`` declared by :data:`CI_WORKFLOW_PATH`, or ``None`` if absent."""
    if workflow is None:
        workflow = ((root or REPO_ROOT) / CI_WORKFLOW_PATH).read_text(encoding="utf-8")
    document = yaml.safe_load(workflow) or {}
    name = document.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return None


def select_run_for_commit(sha: str, stdout: str,
                          workflow_name: Optional[str] = None) -> Tuple[Optional[dict], Optional[str]]:
    """``(run, None)`` or ``(None, reason)`` for the newest concluded run of ``sha`` on ``main``, or
    the newest such run when none has concluded.

    A release is qualified by the ``main`` run at the tag's commit. A run on any other branch, a
    ``dev`` push or a pull request, is not a candidate however it concluded, and the reason names
    the branches the commit's runs are on. When ``workflow_name`` is given, only runs of that
    workflow qualify so an auxiliary workflow (e.g. ``dashboard``) cannot shadow ``CI/CD``.

    The SHA comparison is the whole point. ``gh run list --commit`` is asked for the right
    run, and the answer is checked anyway: a gate that trusts the query and reports on the
    branch's latest run would pass while a *different* commit was being tagged, which is this
    repository's dominant defect shape rather than a hypothetical one.
    """
    try:
        payload = json.loads(stdout)
    except ValueError as exc:
        return None, f"`gh run list` returned unreadable JSON: {exc}"
    if not isinstance(payload, list):
        return None, f"`gh run list` returned {type(payload).__name__}, expected a list of runs"

    matching = [
        run for run in payload
        if isinstance(run, dict) and str(run.get("headSha") or "").lower() == sha.lower()
    ]
    if not matching:
        seen = sorted({str(r.get("headSha"))[:12] for r in payload if isinstance(r, dict)})
        return None, (
            f"no workflow run has head commit {sha[:12]}; the query returned "
            f"{len(payload)} run(s) for {seen or 'no commit'}. Push this commit and let CI "
            f"run before tagging it."
        )
    # A run still executing does not decide the commit while another run of it has concluded: a
    # pull-request run in progress beside the push run that passed is not a failure. The newest
    # concluded run decides; a commit with none is held by its newest run. Newest first is gh's
    # order; databaseId is monotonic, so re-derive rather than assume.
    on_main = [run for run in matching if run.get("headBranch") == "main"]
    if not on_main:
        branches = sorted({str(r.get("headBranch") or "(no branch)") for r in matching})
        return None, (
            f"runs for {sha[:12]} exist only on {', '.join(branches)}; a release is qualified by "
            "the main run at the tag SHA, so merge the commit to main and let CI run there"
        )
    if workflow_name is not None:
        candidates = [run for run in on_main if run.get("workflowName") == workflow_name]
        if not candidates:
            seen_workflows = sorted({str(r.get("workflowName") or "(unnamed)") for r in on_main})
            return None, (
                f"runs for {sha[:12]} on main belong only to {', '.join(seen_workflows)}, "
                f"not {workflow_name!r}; wait for {workflow_name!r} to run on main"
            )
    else:
        candidates = on_main
    concluded = [r for r in candidates if r.get("status") == "completed"]
    return max(concluded or candidates, key=lambda r: r.get("databaseId") or 0), None


class JobVerdict(NamedTuple):
    """Per-leg findings, split by *kind* rather than by reading the message text.

    ``failures`` are statements about the commit; ``unresolved`` are statements about the
    measurement. Deciding between them by sniffing for a substring in the rendered message
    would make the verdict depend on the wording of its own error string -- a proxy for the
    thing, and the class of defect a recorded finding enumerates.
    """

    legs: List[Tuple[str, str, str]]
    failures: List[str]
    unresolved: List[str]


def evaluate_ci_jobs(required: Iterable[str], payload: object) -> JobVerdict:
    """Judge one run's jobs against the required job names.

    Per leg, never in aggregate. A run's own ``conclusion`` can read ``success`` while a leg
    was skipped or cancelled, so the aggregate answers a weaker question than the one asked.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        return JobVerdict([], [], ["`gh run view` returned no readable `jobs` array"])

    legs: List[Tuple[str, str, str]] = []
    by_name: dict = {}
    for job in payload["jobs"]:
        if not isinstance(job, dict):
            continue
        row = (str(job.get("name")), str(job.get("status")), str(job.get("conclusion")))
        legs.append(row)
        by_name.setdefault(row[0], row)

    failures: List[str] = []
    unresolved: List[str] = []
    for name in required:
        row = by_name.get(name)
        if row is None:
            failures.append(
                f"required leg {name!r} is absent from the run: it never started, so nothing "
                f"about it has been verified")
            continue
        _, status, conclusion = row
        if status != "completed":
            unresolved.append(
                f"required leg {name!r} is {status!r} and has not concluded yet")
        elif conclusion != "success":
            failures.append(f"required leg {name!r} concluded {conclusion!r}, not 'success'")
    return JobVerdict(legs, failures, unresolved)


def check_ci_conclusion(sha: str,
                        required: Optional[Iterable[str]] = None,
                        runner=None,
                        timeout: float = 60.0,
                        workflow_name: Optional[str] = None) -> CIOutcome:
    """Resolve the CI verdict for exactly the commit ``sha``.

    Fails closed. Every way of not reaching an answer -- no ``gh`` on PATH, no
    authentication, no network, no run of this SHA on main, a run still executing, unreadable
    output -- returns :data:`CI_UNRESOLVED` with a reason that says which, and the caller
    treats that as non-passing. The alternative fails hardest when the network is down,
    which is when a release is least verifiable.

    ``git fetch`` is deliberately not used: this clone's fetch aborts on missing v0.1.x tag
    objects, so a check built on it would be unresolvable here forever.
    """
    run = runner if runner is not None else subprocess.run
    if required is None:
        try:
            required = required_ci_jobs()
            if workflow_name is None:
                workflow_name = required_ci_workflow_name()
        except Exception as exc:  # noqa: BLE001 - an unreadable workflow is unresolved, not green
            return CIOutcome(
                CI_UNRESOLVED, f"the required job list could not be derived from "
                               f"{CI_WORKFLOW_PATH}: {exc}", [], [])
    required = list(required)
    if not required:
        return CIOutcome(
            CI_UNRESOLVED,
            f"{CI_WORKFLOW_PATH} declares no unconditional job, so 'CI passed' would be "
            f"vacuously true", [], [])

    def invoke(args: List[str]) -> Tuple[Optional[str], Optional[str]]:
        try:
            result = run(args, capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            return None, "the `gh` CLI is not on PATH"
        except Exception as exc:  # noqa: BLE001
            return None, f"`{' '.join(args[:3])}` failed: {exc}"
        if result.returncode != 0:
            first = (result.stderr or result.stdout or "").strip().splitlines()
            return None, (f"`{' '.join(args[:3])}` exited {result.returncode}: "
                          f"{first[0] if first else 'no diagnostic'}")
        return result.stdout, None

    stdout, error = invoke([
        "gh", "run", "list", "--commit", sha, "--limit", "20",
        "--json", "databaseId,headBranch,headSha,status,conclusion,workflowName",
    ])
    if error is not None:
        return CIOutcome(CI_UNRESOLVED, error, [], [])

    selected, reason = select_run_for_commit(sha, stdout or "", workflow_name=workflow_name)
    if selected is None:
        return CIOutcome(CI_UNRESOLVED, reason or "no run selected", [], [])

    run_id = str(selected.get("databaseId"))
    where = (f"run {run_id} ({selected.get('workflowName')}) at "
             f"{str(selected.get('headSha'))[:12]}")
    if selected.get("status") != "completed":
        return CIOutcome(
            CI_UNRESOLVED,
            f"{where} is {selected.get('status')!r} and has not concluded yet", [], [])

    stdout, error = invoke(["gh", "run", "view", run_id, "--json", "jobs,headSha,conclusion"])
    if error is not None:
        return CIOutcome(CI_UNRESOLVED, error, [], [])
    try:
        detail_payload = json.loads(stdout or "")
    except ValueError as exc:
        return CIOutcome(
            CI_UNRESOLVED, f"`gh run view {run_id}` returned unreadable JSON: {exc}", [], [])

    # The second call is asked for its head SHA too, and it is checked: two `gh` invocations
    # are two chances to be handed a different run.
    returned_sha = str((detail_payload or {}).get("headSha") or "")
    if returned_sha and returned_sha.lower() != sha.lower():
        return CIOutcome(
            CI_UNRESOLVED,
            f"`gh run view {run_id}` reports head {returned_sha[:12]}, not {sha[:12]}", [], [])

    verdict = evaluate_ci_jobs(required, detail_payload)
    if verdict.failures:
        return CIOutcome(CI_FAILED, where, verdict.legs,
                         verdict.failures + verdict.unresolved)
    if verdict.unresolved:
        return CIOutcome(CI_UNRESOLVED, where, verdict.legs, verdict.unresolved)
    return CIOutcome(CI_VERIFIED, where, verdict.legs, [])


def format_leg_table(legs: Iterable[Tuple[str, str, str]]) -> List[str]:
    """The per-leg verdicts as aligned rows, so the report shows what was measured."""
    rows = list(legs)
    if not rows:
        return ["    (no jobs reported)"]
    width = max(len(name) for name, _, _ in rows)
    return [f"    {name.ljust(width)}  {status:<10}  {conclusion}" for name, status, conclusion in rows]



PUBLISH_ACTION = "pypa/gh-action-pypi-publish"
#: A run that uploads with twine, by any interpreter: ``twine upload`` or ``python -m twine upload``.
_TWINE_UPLOAD = re.compile(r"\btwine\s+upload\b")


def _publishes(step: dict) -> bool:
    """Whether one step uploads a distribution: the PyPI action, or a twine upload in its run."""
    return (str(step.get("uses") or "").startswith(PUBLISH_ACTION)
            or _TWINE_UPLOAD.search(str(step.get("run") or "")) is not None)


def _continues_on_error(value) -> bool:
    """Whether a ``continue-on-error`` value lets a failure pass: anything but absent or false."""
    return value is not None and value is not False and str(value).strip().lower() != "false"


def publication_continue_on_error(workflow: str) -> List[str]:
    """Each publication job, and each step of one, that continues on error.

    A publication job has a step that uses :data:`PUBLISH_ACTION` or runs ``twine upload``. A job
    that calls a reusable workflow counts too: that workflow's steps are in a file this check does
    not read, so the call is refused as publication rather than taken as none. A failed upload in
    one would read as a passing release. ``continue-on-error`` on any other job is not refused: the
    pandas 3 job reports and does not gate, and :func:`required_ci_jobs` skips it for that reason.
    """

    document = yaml.safe_load(workflow) or {}
    found = []
    for job_id, job in (document.get("jobs") or {}).items():
        if not isinstance(job, dict):
            continue
        steps = [s for s in (job.get("steps") or []) if isinstance(s, dict)]
        if not (job.get("uses") or any(_publishes(s) for s in steps)):
            continue
        if _continues_on_error(job.get("continue-on-error")):
            found.append(f"publication job {job_id!r} continues on error, so a failed upload "
                         "would not fail the release")
        for step in steps:
            if _continues_on_error(step.get("continue-on-error")):
                found.append(f"a step of publication job {job_id!r} continues on error, so a "
                             "failed upload would not fail the release")
    return found


