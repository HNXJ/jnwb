"""scripts/push_guard.py denies a plain `git push` in a jnwb checkout, whatever its folder, and lets jnwb_push.sh through."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / "scripts" / "push_guard.py"


def make_checkout(root: Path, jnwb: bool = True) -> Path:
    """A git checkout at root; with jnwb, it carries the content markers the guard reads."""
    (root / ".git").mkdir(parents=True)
    if jnwb:
        (root / "jnwb").mkdir()
        (root / "jnwb" / "__init__.py").write_text("", encoding="utf-8")
        (root / "scripts").mkdir()
        (root / "scripts" / "jnwb_push.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    return root


def run_guard(raw: str) -> str:
    out = subprocess.run([sys.executable, str(GUARD)], input=raw.encode("utf-8"), capture_output=True,
                         timeout=30, check=True).stdout.decode("utf-8")
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else "allow"


def decide(command: str, cwd: Path | str) -> str:
    return run_guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                                 "cwd": Path(cwd).as_posix()}))


def test_a_plain_push_in_a_jnwb_checkout_is_denied_under_any_name(tmp_path):
    clone = make_checkout(tmp_path / "_temp_integ")
    assert decide("git push origin dev", clone) == "deny"
    assert decide(f'git -C "{clone.as_posix()}" push origin dev', tmp_path) == "deny"
    assert decide("git push origin dev", clone / "jnwb") == "deny"


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths exist only on Windows")
def test_a_git_bash_drive_path_names_the_same_checkout(tmp_path):
    clone = make_checkout(tmp_path / "_temp_msys")
    posix = clone.as_posix()
    msys = "/" + posix[0].lower() + posix[2:]
    assert decide(f"cd {msys} && git push origin dev", tmp_path) == "deny"
    assert decide(f"git -C {msys} push origin dev", tmp_path) == "deny"


def test_a_folder_named_jnwb_without_jnwb_content_is_not_denied(tmp_path):
    plain = make_checkout(tmp_path / "jnwb", jnwb=False)
    assert decide("git push origin dev", plain) == "allow"


def test_a_chain_with_the_wrapper_is_denied_when_another_segment_pushes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_chain")
    other = make_checkout(tmp_path / "other", jnwb=False)
    wrapper = f'bash "{clone.as_posix()}/scripts/jnwb_push.sh" "{clone.as_posix()}" dev </dev/null'
    assert decide(wrapper, clone) == "allow"
    for sep in ("; ", " && ", " || ", " | ", "\n"):
        assert decide(wrapper + sep + "git push origin dev", clone) == "deny", repr(sep)
    assert decide(wrapper + "; git push origin _temp_a", clone) == "allow"
    assert decide(f'cd "{clone.as_posix()}" && git push origin dev', tmp_path) == "deny"
    assert decide(f'cd "{other.as_posix()}" && git push origin dev', clone) == "allow"


def run_guard_full(raw: bytes) -> dict:
    """The hook's whole reply. The guard must exit 0 and write nothing to stderr, whatever it reads."""
    proc = subprocess.run([sys.executable, str(GUARD)], input=raw, capture_output=True, timeout=30)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert proc.stderr == b"", proc.stderr.decode("utf-8", "replace")
    return json.loads(proc.stdout.decode("utf-8")) if proc.stdout.strip() else {}


@pytest.mark.parametrize("raw", [
    b"not json, git push origin dev",
    b"\xff\xfe git push origin dev",
    json.dumps({"tool_input": ["git push origin dev"]}).encode("utf-8"),
])
def test_an_unreadable_payload_that_names_a_push_is_denied_with_a_message(raw):
    out = run_guard_full(raw)
    deny = out["hookSpecificOutput"]
    assert deny["permissionDecision"] == "deny", raw
    assert "could not read" in deny["permissionDecisionReason"], raw


@pytest.mark.parametrize("raw", [
    b"",
    b"not json, git status",
    b"[]",
    b'{"tool_input": ["git status"]}',
])
def test_an_unreadable_payload_that_names_no_push_is_let_through(raw):
    assert run_guard_full(raw) == {}, raw


@pytest.mark.parametrize("form", [
    "git --git-dir={clone}/.git push origin dev",
    "git --git-dir {clone}/.git push origin dev",
    "git --work-tree={clone} push origin dev",
    "git --work-tree {clone} push origin dev",
    "git --git-dir={clone}/.git --work-tree={clone} push origin dev",
    "git -c core.quotepath=off --git-dir={clone}/.git push origin dev",
    "git -C {elsewhere} --git-dir={clone}/.git push origin dev",
])
def test_a_push_naming_a_jnwb_checkout_by_git_dir_or_work_tree_is_denied(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_gitdir")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    command = form.format(clone=clone.as_posix(), elsewhere=elsewhere.as_posix())
    assert decide(command, elsewhere) == "deny", command
    assert decide(command, clone) == "deny", command


def test_a_git_dir_or_work_tree_outside_jnwb_and_a_non_push_pass(tmp_path):
    clone = make_checkout(tmp_path / "_temp_neg")
    other = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert decide(f"git --git-dir={other.as_posix()}/.git push origin dev", tmp_path) == "allow"
    assert decide(f"git --work-tree {other.as_posix()} push origin dev", tmp_path) == "allow"
    assert decide(f"git --git-dir={clone.as_posix()}/.git status", tmp_path) == "allow"


def test_a_push_of_temp_branches_only_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_refs")
    assert decide("git push origin _temp_a _temp_b </dev/null", clone) == "allow"
    assert decide("git push -u origin +refs/heads/_temp_a:refs/heads/_temporary_a", clone) == "allow"
    assert decide("git push origin _temp_a dev", clone) == "deny"
    assert decide("git push origin _temp_a:dev", clone) == "deny"
    assert decide("git push origin", clone) == "deny"
    assert decide("git push --all origin _temp_a", clone) == "deny"
    assert decide("git push origin _temp_a && git push origin dev", clone) == "deny"


def test_pushes_elsewhere_and_other_git_commands_pass(tmp_path):
    clone = make_checkout(tmp_path / "_temp_other_refs")
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide("git push origin dev", other) == "allow"
    assert decide(f'git -C "{other.as_posix()}" push', clone) == "allow"
    assert decide("git status", clone) == "allow"


@pytest.mark.parametrize("command", [
    "git --no-pager push origin dev",
    "git -P push origin dev",
    "git -p push origin dev",
    "git --no-optional-locks push origin dev",
    "git --no-pager --no-optional-locks push origin dev",
    "git.exe push origin dev",
    "git.exe --no-pager push origin dev",
])
def test_a_push_with_another_global_option_or_git_exe_is_denied_in_a_jnwb_checkout(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_spellings")
    assert decide(command, clone) == "deny", command


@pytest.mark.parametrize("command", [
    'git --no-pager -C "{clone}" push origin dev',
    'git.exe -C "{clone}" push origin dev',
    'git -P --git-dir="{clone}/.git" push origin dev',
])
def test_a_push_with_another_global_option_or_git_exe_naming_a_jnwb_checkout_is_denied(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_spellings_dir")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    command = command.format(clone=clone.as_posix())
    assert decide(command, elsewhere) == "deny", command


def test_a_push_with_another_global_option_or_git_exe_that_is_temp_only_or_elsewhere_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_spellings_allow")
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide("git --no-pager push origin _temp_a", clone) == "allow"
    assert decide("git.exe push origin _temp_a _temp_b", clone) == "allow"
    assert decide("git --no-pager push origin dev", other) == "allow"
    assert decide("git.exe push origin dev", other) == "allow"
    assert decide("git --no-pager status", clone) == "allow"
    assert decide("git.exe status", clone) == "allow"


@pytest.mark.parametrize("command", [
    "git --namespace foo push origin dev",
    "git --namespace=foo push origin dev",
    "GIT push origin dev",
    "git.EXE push origin dev",
])
def test_namespace_and_case_spellings_cannot_bypass_guard(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_namespace")
    assert decide(command, clone) == "deny", command


# ---- 17-147-A: pushes spelled through another executable, an environment, a cd form or a wrapper ----

JNWB_REASON = "jnwb_push.sh"  # the deny message names the wrapper to use instead


def reply(command: str, cwd: Path | str, env: dict | None = None) -> dict:
    """The hook's whole reply for a Bash command run in cwd, under the given environment."""
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": Path(cwd).as_posix()})
    proc = subprocess.run([sys.executable, str(GUARD)], input=raw.encode("utf-8"), capture_output=True,
                          timeout=30, check=True, env=env)
    return json.loads(proc.stdout.decode("utf-8")) if proc.stdout.strip() else {}


def assert_denied(command: str, cwd: Path | str, env: dict | None = None) -> None:
    """The guard denies, and the reason names the wrapper; an allow fails with the command shown."""
    out = reply(command, cwd, env)
    assert out, f"allowed, expected a deny: {command!r}"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert JNWB_REASON in reason, (command, reason)


QUOTED_OR_ABSOLUTE_EXE = [
    '"C:/Program Files/Git/cmd/git.exe" push origin dev',
    "'/usr/bin/git' push origin dev",
    '"/usr/bin/git" push origin dev',
    r'"C:\Program Files\Git\cmd\git.exe" push origin dev',
    r"C:\Git\cmd\git.exe push origin dev",
    '"git" push origin dev',
    'g"i"t push origin dev',
]


@pytest.mark.parametrize("command", QUOTED_OR_ABSOLUTE_EXE)
def test_a_quoted_or_absolute_git_executable_is_denied_in_a_jnwb_checkout(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_exe")
    assert_denied(command, clone)


@pytest.mark.parametrize("command", QUOTED_OR_ABSOLUTE_EXE)
def test_a_quoted_or_absolute_git_executable_passes_for_temp_branches_and_elsewhere(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_exe_ok")
    other = make_checkout(tmp_path / "other", jnwb=False)
    temp = command.replace(" origin dev", " origin _temp_a")
    assert temp != command
    assert decide(temp, clone) == "allow", temp
    assert decide(command, other) == "allow", command


GIT_ENV_FORMS = [
    "GIT_DIR={clone}/.git git push origin dev",
    'GIT_DIR="{clone}/.git" git push origin dev',
    "env GIT_DIR={clone}/.git git push origin dev",
    "env -i GIT_DIR={clone}/.git git push origin dev",
    "GIT_WORK_TREE={clone} git push origin dev",
    "GIT_COMMON_DIR={clone}/.git git push origin dev",
    "export GIT_DIR={clone}/.git; git push origin dev",
]


@pytest.mark.parametrize("form", GIT_ENV_FORMS)
def test_a_git_dir_or_work_tree_in_the_environment_names_a_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_env")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert not (elsewhere / "jnwb" / "__init__.py").exists(), "fixture must be a non-jnwb cwd"
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_an_environment_git_dir_naming_another_checkout_or_a_temp_push_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_env_ok")
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide(f"GIT_DIR={other.as_posix()}/.git git push origin dev", tmp_path) == "allow"
    assert decide(f"export GIT_DIR={other.as_posix()}/.git; git push origin dev", tmp_path) == "allow"
    assert decide(f"GIT_DIR={clone.as_posix()}/.git git push origin _temp_a", tmp_path) == "allow"
    assert decide(f"GIT_DIR={clone.as_posix()}/.git git status", tmp_path) == "allow"


GLOBAL_OPTION_FORMS = [
    'git --namespace="x y" push origin dev',
    'git -c "user.name=a b" push origin dev',
    "git --super-prefix sub/ push origin dev",
    "git --config-env a=HOME push origin dev",
]


@pytest.mark.parametrize("command", GLOBAL_OPTION_FORMS)
def test_a_global_option_with_a_quoted_value_or_a_separate_argument_is_parsed(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_globals")
    assert_denied(command, clone)


def test_a_quoted_git_C_option_name_names_its_checkout(tmp_path):
    clone = make_checkout(tmp_path / "_temp_quoted_C")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(f'git "-C" "{clone.as_posix()}" push origin dev', elsewhere)
    assert decide(f'git "-C" "{elsewhere.as_posix()}" push origin dev', clone) == "allow"


CD_FORMS = [
    "(cd {clone} && git push origin dev)",
    "{{ cd {clone}; git push origin dev; }}",
    "pushd {clone} && git push origin dev",
    'pushd "{clone}" && git push origin dev',
]


@pytest.mark.parametrize("form", CD_FORMS)
def test_a_cd_in_a_subshell_brace_group_or_pushd_names_the_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_cd")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_a_cd_in_a_subshell_or_brace_group_to_another_checkout_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_cd_ok")
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide(f"(cd {other.as_posix()} && git push origin dev)", clone) == "allow"
    assert decide(f"{{ cd {other.as_posix()}; git push origin dev; }}", clone) == "allow"
    assert decide(f"(cd {clone.as_posix()} && git push origin _temp_a)", tmp_path) == "allow"


def test_a_tilde_cd_names_a_checkout_under_home(tmp_path):
    home = tmp_path / "home"
    clone = make_checkout(home / "_temp_home_jnwb")
    make_checkout(home / "plain_home", jnwb=False)
    plain = make_checkout(tmp_path / "plain", jnwb=False)
    env = dict(os.environ, HOME=home.as_posix(), USERPROFILE=home.as_posix())
    assert (clone / "jnwb" / "__init__.py").is_file(), "fixture must be a jnwb checkout under home"
    assert_denied("cd ~/_temp_home_jnwb && git push origin dev", plain, env)
    assert reply("cd ~/plain_home && git push origin dev", plain, env) == {}
    assert reply("cd ~/_temp_home_jnwb && git push origin _temp_a", plain, env) == {}


def test_a_push_inside_the_wrapper_call_is_checked(tmp_path):
    clone = make_checkout(tmp_path / "_temp_wrap")
    wrapper = f'bash "{clone.as_posix()}/scripts/jnwb_push.sh"'
    assert_denied(f'{wrapper} "$(git push origin dev)"', clone)
    assert reply(f'{wrapper} "$(git push origin _temp_a)"', clone) == {}
    assert reply(f'{wrapper} "{clone.as_posix()}" dev </dev/null', clone) == {}


@pytest.mark.parametrize("command", [
    "command git push origin dev",
    r"\git push origin dev",
    "/usr/bin/env git push origin dev",
    "exec git push origin dev",
    "nohup git push origin dev",
    "echo origin dev | xargs git push",
])
def test_a_word_before_git_does_not_hide_a_push_in_a_jnwb_checkout(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_prefix_words")
    assert_denied(command, clone)


# ---- 17-147-A revision: a push nested after a wrapper word, a quote or a backtick ------------------

NESTED_PUSH_FORMS = [
    "bash -c 'git push origin dev'",
    'sh -c "git push origin dev"',
    "bash -lc 'git push origin dev'",
    "`git push origin dev`",
    '"`git push origin dev`"',
    "echo `git push origin dev`",
    "x=`git push origin dev`",
    'echo "$(git push origin dev)"',
    "! git push origin dev",
    "{ git push origin dev; }",
]


@pytest.mark.parametrize("command", NESTED_PUSH_FORMS)
def test_a_push_nested_after_a_wrapper_word_or_a_backtick_is_denied_in_a_jnwb_checkout(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_nested")
    assert_denied(command, clone)


@pytest.mark.parametrize("command", NESTED_PUSH_FORMS)
def test_a_nested_push_temp_only_or_elsewhere_passes(tmp_path, command):
    clone = make_checkout(tmp_path / "_temp_nested_ok")
    other = make_checkout(tmp_path / "other", jnwb=False)
    temp = command.replace(" origin dev", " origin _temp_a")
    assert temp != command, "fixture must name the dev push"
    assert decide(temp, clone) == "allow", temp
    assert decide(command, other) == "allow", command


def test_legitimate_commands_pass_inside_and_outside_a_jnwb_checkout(tmp_path):
    clone = make_checkout(tmp_path / "_temp_legit")
    other = make_checkout(tmp_path / "other", jnwb=False)
    wrapper = f'bash "{clone.as_posix()}/scripts/jnwb_push.sh" "{clone.as_posix()}" dev </dev/null'
    for cwd in (clone, other):
        assert reply("git status", cwd) == {}, cwd
        assert reply("git push origin _temp_a", cwd) == {}, cwd
        assert reply("git push origin _temp_a _temp_b </dev/null", cwd) == {}, cwd
        assert reply(wrapper, cwd) == {}, cwd
        assert reply("bash -c 'git status'", cwd) == {}, cwd
        assert reply("bash -c 'git push origin _temp_a'", cwd) == {}, cwd
        assert reply("mygit push origin dev", cwd) == {}, cwd


# ---- 17-147-A revision 2: bounded time on pathological input --------------------------------------

BOUNDED_SECONDS = 5

PATHOLOGICAL_NOISE = [
    ("5000 backslashes", "\\" * 5000),
    ("5000 double quotes", '"' * 5000),
    ("5000 single quotes", "'" * 5000),
    ("50 KB double quotes", '"' * 50000),
    ("git with 1000 option pairs", "git " + "-c -c " * 1000 + "x"),
    ("git with 400 dash groups", "git -a -b -c " * 400),
    ("400 push words without git", "push " * 500),
]


def bounded_reply(command: str, cwd: Path | str) -> dict:
    """The hook's reply from a subprocess that must finish within BOUNDED_SECONDS; a hang fails the test."""
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": Path(cwd).as_posix()})
    try:
        proc = subprocess.run([sys.executable, str(GUARD)], input=raw.encode("utf-8"), capture_output=True,
                              timeout=BOUNDED_SECONDS, check=True)
    except subprocess.TimeoutExpired:
        pytest.fail(f"guard did not finish within {BOUNDED_SECONDS} s on a {len(command)}-character command")
    return json.loads(proc.stdout.decode("utf-8")) if proc.stdout.strip() else {}


@pytest.mark.parametrize("name, noise", PATHOLOGICAL_NOISE, ids=[n for n, _ in PATHOLOGICAL_NOISE])
def test_pathological_noise_from_a_jnwb_checkout_finishes_and_is_allowed(tmp_path, name, noise):
    clone = make_checkout(tmp_path / "_temp_patho_noise")
    assert bounded_reply(noise, clone) == {}, name


@pytest.mark.parametrize("name, noise", PATHOLOGICAL_NOISE, ids=[n for n, _ in PATHOLOGICAL_NOISE])
def test_pathological_noise_ending_in_a_real_push_finishes_and_is_denied(tmp_path, name, noise):
    clone = make_checkout(tmp_path / "_temp_patho_push")
    reason = bounded_reply(noise + " git push origin dev", clone)["hookSpecificOutput"]["permissionDecisionReason"]
    assert JNWB_REASON in reason, name


def test_a_repeated_push_word_finishes_and_is_denied(tmp_path):
    clone = make_checkout(tmp_path / "_temp_patho_repeat")
    reason = bounded_reply("git push " * 500, clone)["hookSpecificOutput"]["permissionDecisionReason"]
    assert JNWB_REASON in reason


# ---- 17-147-A revision 3: subshell cd, cd-chain time, quoted subcommands ---------------------------

import time as _time  # noqa: E402

OLD_GUARD_SHA = "bc61f8f089be571e23987b14e7832e7dd4b0a08d"  # the guard before 17-147-A


SUBSHELL_CD_DENY_FROM_CLONE = [
    "(cd {elsewhere}); git push origin dev",
    "(cd {elsewhere}) && git push origin dev",
    "(cd {elsewhere}) ; (git push origin dev)",
]


@pytest.mark.parametrize("form", SUBSHELL_CD_DENY_FROM_CLONE)
def test_a_cd_inside_a_subshell_does_not_persist_past_its_close(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_subshell")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(elsewhere=elsewhere.as_posix()), clone)


def test_a_cd_inside_a_subshell_applies_to_a_push_inside_it(tmp_path):
    clone = make_checkout(tmp_path / "_temp_subshell_in")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(f"(cd {clone.as_posix()} && git push origin dev)", elsewhere)


@pytest.mark.parametrize("form", [
    "{{ cd {clone}; }}; git push origin dev",
    "cd {clone}; git push origin dev",
])
def test_a_brace_group_or_bare_cd_persists_and_names_the_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_persist")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


@pytest.mark.parametrize("form", [
    "{{ cd {elsewhere}; }}; git push origin dev",
    "cd {elsewhere}; git push origin dev",
    "(cd {elsewhere} && git push origin dev)",
    "(cd {elsewhere}); git status",
])
def test_a_cd_to_another_directory_passes_from_a_jnwb_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_persist_ok")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert decide(form.format(elsewhere=elsewhere.as_posix()), clone) == "allow", form


def _decision(guard: Path, command: str, cwd: Path) -> str:
    """"deny" or "allow" as the given guard file decides the command in cwd."""
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd.as_posix()})
    proc = subprocess.run([sys.executable, str(guard)], input=raw.encode("utf-8"), capture_output=True,
                          timeout=30, check=True)
    return "deny" if proc.stdout.strip() else "allow"


def _old_guard(tmp_path: Path) -> Path:
    # Raw call: the old guard is written back byte for byte, which the text-mode helper decodes.
    shown = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{OLD_GUARD_SHA}:scripts/push_guard.py"],
                           capture_output=True)
    if shown.returncode != 0:
        pytest.skip("the pre-17-147-A push_guard is not in this repository's history")
    path = tmp_path / "old_push_guard.py"
    path.write_bytes(shown.stdout)
    return path


# (command, cwd, new verdict, whether the old guard's verdict is a named fix)
DIFFERENTIAL = [
    ("(cd {elsewhere}); git push origin dev", "clone", "deny", False),
    ("(cd {elsewhere}) && git push origin dev", "clone", "deny", False),
    ("(cd {clone} && git push origin dev)", "elsewhere", "deny", True),
    ("cd {clone}; git push origin dev", "elsewhere", "deny", False),
    ("cd {elsewhere}; git push origin dev", "clone", "allow", False),
    ("cd {elsewhere} && git push origin dev", "clone", "allow", False),
    ("(cd {elsewhere} && git push origin dev)", "clone", "allow", True),
    ("(cd {elsewhere}); git status", "clone", "allow", False),
    ("(git push origin dev)", "clone", "deny", False),
    ("git push origin dev", "clone", "deny", False),
    ("git push origin _temp_a", "clone", "allow", False),
]


def test_subshell_and_cd_verdicts_match_the_old_guard_except_the_named_fixes(tmp_path):
    old = _old_guard(tmp_path)
    clone = make_checkout(tmp_path / "_temp_diff")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    where = {"clone": clone, "elsewhere": elsewhere}
    differs = []
    for template, at, expected, named_fix in DIFFERENTIAL:
        command = template.format(clone=clone.as_posix(), elsewhere=elsewhere.as_posix())
        new = _decision(GUARD, command, where[at])
        prior = _decision(old, command, where[at])
        assert new == expected, (command, at, new)
        if prior != new:
            assert named_fix, (command, at, "old", prior, "new", new)
        differs.append(prior != new)
    assert any(differs), "the differential must contain a case the old guard decides differently"


# ---- cd chains: a relative chain is resolved up to a bound, and its push is denied past it ---------

CD_CHAIN_50_KB = "cd 'a b' ; " * 4500
CD_CHAIN_1_MB = "cd 'a b' ; " * 90000


@pytest.mark.parametrize("chain", [CD_CHAIN_50_KB, CD_CHAIN_1_MB], ids=["50 KB", "1 MB"])
def test_a_relative_cd_chain_finishes_quickly_and_a_push_from_it_is_denied(tmp_path, chain):
    clone = make_checkout(tmp_path / "_temp_chain")
    reason, best = None, None
    for _ in range(3):
        started = _time.perf_counter()
        reason = bounded_reply(chain + "git push origin dev", clone)["hookSpecificOutput"]["permissionDecisionReason"]
        elapsed = _time.perf_counter() - started
        best = elapsed if best is None else min(best, elapsed)
    assert JNWB_REASON in reason
    assert best < 1.5, f"best of 3: {best:.2f} s for a {len(chain)}-character chain"


def test_a_relative_cd_chain_without_a_push_is_allowed(tmp_path):
    clone = make_checkout(tmp_path / "_temp_chain_ok")
    assert bounded_reply(CD_CHAIN_50_KB + "git status", clone) == {}


# ---- 17-147 follow-up: a prefixed cd reads both ways, and the set of directories is capped ---------


def test_a_prefixed_cd_to_another_checkout_keeps_the_push_from_the_clone_denied(tmp_path):
    clone = make_checkout(tmp_path / "_temp_union")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(f"if true; then cd {elsewhere.as_posix()}; git push origin dev", clone)


def test_fourteen_prefixed_cds_finish_quickly_and_the_push_is_decided(tmp_path):
    clone = make_checkout(tmp_path / "_temp_cd_fan")
    command = "".join(f"if x; then cd -P d{i}; " for i in range(14)) + "git push origin dev"
    reason, best = None, None
    for _ in range(3):
        started = _time.perf_counter()
        out = bounded_reply(command, clone)
        elapsed = _time.perf_counter() - started
        best = elapsed if best is None else min(best, elapsed)
        reason = out["hookSpecificOutput"]["permissionDecisionReason"] if out else None
    assert best < 2.0, f"best of 3: {best:.2f} s for 14 prefixed cds"
    assert reason is not None and JNWB_REASON in reason, reason


# ---- 17-147 follow-up: the cached cd resolution is keyed on the home directory it expands against ----


def test_a_changed_home_is_not_served_a_stale_cd_verdict_from_the_cache(tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("push_guard_cache_check", GUARD)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    plain_home = make_checkout(tmp_path / "plain_home", jnwb=False)
    jnwb_home = make_checkout(tmp_path / "_temp_cache_home")
    cwd = make_checkout(tmp_path / "cwd", jnwb=False)
    payload = {"tool_input": {"command": "cd ~ && git push origin dev"}, "cwd": cwd.as_posix()}
    monkeypatch.setenv("HOME", plain_home.as_posix())
    monkeypatch.setenv("USERPROFILE", plain_home.as_posix())
    assert guard.verdict(payload) is None, "a push from a non-jnwb home must be allowed"
    monkeypatch.setenv("HOME", jnwb_home.as_posix())
    monkeypatch.setenv("USERPROFILE", jnwb_home.as_posix())
    reason = guard.verdict(payload)
    assert reason and JNWB_REASON in reason, "a push from a jnwb home must be denied, with no cache_clear"


# ---- the subcommand `push` spelled with quotes, a backslash or an empty pair -------------------------

QUOTED_PUSH_DENY = [
    'git "push" origin dev',
    "git 'push' origin dev",
    r"git pu\sh origin dev",
    'git ""push origin dev',
    'git -C "{clone}" "push" origin dev',
]


@pytest.mark.parametrize("form", QUOTED_PUSH_DENY)
def test_a_quoted_or_escaped_push_subcommand_is_denied_in_a_jnwb_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_quoted_push")
    assert_denied(form.format(clone=clone.as_posix()), clone)


@pytest.mark.parametrize("form", [
    'git "push" origin _temp_a',
    r"git pu\sh origin _temp_a",
    'git "pushx" origin dev',
    'git "status" origin dev',
])
def test_a_quoted_subcommand_temp_only_or_not_push_passes(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_quoted_push_ok")
    assert decide(form, clone) == "allow", form


# ---- 17-147-A revision 4: a `)` pairs with its own `(`, a command substitution's included -----------

COMMAND_SUBSTITUTION_DENY_FROM_ELSEWHERE = [
    "(cd {clone}; echo $(date); git push origin dev)",
    "(cd {clone}; v=$(x); git push origin dev)",
]


@pytest.mark.parametrize("form", COMMAND_SUBSTITUTION_DENY_FROM_ELSEWHERE)
def test_a_command_substitution_close_does_not_restore_the_directory_of_a_subshell(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_subst")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_a_command_substitution_after_a_subshell_cd_leaves_the_push_in_the_outer_directory(tmp_path):
    clone = make_checkout(tmp_path / "_temp_subst_outer")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert decide(f"(cd {elsewhere.as_posix()} && echo $(date); git push origin dev)", clone) == "allow"
    assert decide(f"(cd {elsewhere.as_posix()}); echo $(date); git push origin dev", clone) == "deny"


def test_a_subshell_closed_before_a_command_substitution_restores_for_the_push_after(tmp_path):
    clone = make_checkout(tmp_path / "_temp_subst_after")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(f"(cd {elsewhere.as_posix()}); echo $(date); git push origin dev", clone)


def test_nested_parentheses_finish_quickly_and_a_push_inside_them_is_denied(tmp_path):
    clone = make_checkout(tmp_path / "_temp_parens")
    depth = 50000
    best = None
    for _ in range(3):
        started = _time.perf_counter()
        reason = bounded_reply("(" * depth + "git push origin dev" + ")" * depth, clone)[
            "hookSpecificOutput"]["permissionDecisionReason"]
        elapsed = _time.perf_counter() - started
        best = elapsed if best is None else min(best, elapsed)
    assert JNWB_REASON in reason
    assert best < 1.5, f"best of 3: {best:.2f} s for {depth} nested parentheses"


# ---- 17-147-A revision 5: a cd at any command position: after `$(`, a backtick, `(`, `{` or a segment start


CD_IN_SUBSTITUTION_DENY_FROM_ELSEWHERE = [
    "echo $(cd {clone} && git push origin dev)",
    "x=$(cd {clone}; git push origin dev)",
    "echo `cd {clone} && git push origin dev`",
]


@pytest.mark.parametrize("form", CD_IN_SUBSTITUTION_DENY_FROM_ELSEWHERE)
def test_a_cd_inside_a_substitution_names_the_checkout_it_pushes_from(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_cd_subst")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_a_cd_inside_a_substitution_leaves_the_push_after_it_in_the_outer_directory(tmp_path):
    clone = make_checkout(tmp_path / "_temp_cd_subst_outer")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(f"echo $(cd {elsewhere.as_posix()}); git push origin dev", clone)
    assert decide(f"echo $(cd {clone.as_posix()}); git push origin dev", elsewhere) == "allow"
    assert decide(f"echo $(cd {elsewhere.as_posix()} && git push origin dev)", clone) == "allow"


@pytest.mark.parametrize("form", [
    "echo $(cd {elsewhere} && git push origin dev)",
    "x=$(cd {elsewhere}; git push origin dev)",
    "echo `cd {elsewhere} && git push origin dev`",
    "echo $(cd {elsewhere}); git status",
])
def test_a_cd_inside_a_substitution_to_another_directory_passes_from_a_jnwb_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_cd_subst_ok")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert decide(form.format(elsewhere=elsewhere.as_posix()), clone) == "allow", form


# (command, cwd key, new verdict, whether the old guard's verdict is a named fix), built around cd, pushd,
# substitutions, backticks, subshells and braces
SUBSTITUTION_DIFFERENTIAL = [
    ("echo $(cd {clone} && git push origin dev)", "elsewhere", "deny", True),
    ("x=$(cd {clone}; git push origin dev)", "elsewhere", "deny", True),
    ("echo `cd {clone} && git push origin dev`", "elsewhere", "deny", True),
    ("echo $(cd {elsewhere}); git push origin dev", "clone", "deny", False),
    ("echo $(cd {elsewhere}); git push origin dev", "elsewhere", "allow", False),
    ("echo $(cd {elsewhere} && git push origin dev)", "clone", "allow", True),
    ("x=$(cd {elsewhere}; git push origin dev)", "clone", "allow", True),
    ("echo `cd {elsewhere} && git push origin dev`", "clone", "allow", True),
    ("echo $(pushd {elsewhere} && git push origin dev)", "clone", "allow", True),
    ("(cd {elsewhere} && echo $(date); git push origin dev)", "clone", "allow", True),
    ("echo $(pushd {clone} && git push origin dev)", "elsewhere", "deny", True),
    ("echo $(cd {elsewhere}); echo $(cd {clone}); git push origin dev", "elsewhere", "allow", False),
]


def test_cd_in_a_substitution_matches_the_old_guard_except_the_named_fixes(tmp_path):
    """Each row is a case the old guard decides differently only where the named flag says it was wrong:
    the old guard judged the push in the cwd, not in the directory the cd moved to (over-deny), or did not
    read the cd at all (a missed push). Every other row agrees with the old guard."""
    old = _old_guard(tmp_path)
    clone = make_checkout(tmp_path / "_temp_subst_diff")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    where = {"clone": clone, "elsewhere": elsewhere}
    differs = []
    for template, at, expected, named_fix in SUBSTITUTION_DIFFERENTIAL:
        command = template.format(clone=clone.as_posix(), elsewhere=elsewhere.as_posix())
        new = _decision(GUARD, command, where[at])
        prior = _decision(old, command, where[at])
        assert new == expected, (command, at, new)
        if prior != new:
            assert named_fix, (command, at, "old", prior, "new", new)
        differs.append(prior != new)
    assert any(differs), "the differential must contain a case the old guard decides differently"


# ---- 17-147 push_guard half: the spellings the open row lists -------------------------------------
#
# Each case is one spelling from artifacts/open_stack.md row 17-147-guard. Each is denied from a
# non-jnwb cwd, or refused with a stated reason (the reason names jnwb_push.sh). The allow cases keep
# the legitimate pushes the new rules must not catch.

CONDITIONAL_CD_FORMS = [
    "if true; then cd {clone}; git push origin dev; fi",
    "for i in 1; do cd {clone}; git push origin dev; done",
    "! cd {clone}; git push origin dev",
    "time cd {clone}; git push origin dev",
    "x=1 cd {clone}; git push origin dev",
    "command cd {clone}; git push origin dev",
    "builtin cd {clone}; git push origin dev",
]


@pytest.mark.parametrize("form", CONDITIONAL_CD_FORMS)
def test_a_cd_after_then_do_bang_time_assignment_command_or_builtin_names_the_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_cond_cd")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_a_conditional_cd_to_another_directory_passes_from_elsewhere(tmp_path):
    clone = make_checkout(tmp_path / "_temp_cond_cd_ok")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide(f"if true; then cd {other.as_posix()}; git push origin dev; fi", elsewhere) == "allow"
    assert decide(f"if true; then cd {clone.as_posix()}; git push origin _temp_a; fi", elsewhere) == "allow"


CD_OPTION_FORMS = [
    "cd -P {clone} && git push origin dev",
    "cd -L {clone} && git push origin dev",
    "cd -- {clone} && git push origin dev",
    "cd {clone}>/dev/null && git push origin dev",
    'cd "{clone}">/dev/null && git push origin dev',
]


@pytest.mark.parametrize("form", CD_OPTION_FORMS)
def test_a_cd_with_an_option_or_a_redirect_names_the_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_cd_option")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_a_cd_with_an_option_or_a_redirect_to_another_directory_passes_from_elsewhere(tmp_path):
    clone = make_checkout(tmp_path / "_temp_cd_option_ok")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide(f"cd -P {other.as_posix()} && git push origin dev", elsewhere) == "allow"
    assert decide(f"cd -- {other.as_posix()}>/dev/null && git push origin dev", elsewhere) == "allow"
    assert decide(f"cd -P {clone.as_posix()} && git push origin _temp_a", elsewhere) == "allow"


def test_cd_minus_has_no_known_directory_and_its_push_is_denied_from_elsewhere(tmp_path):
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied("cd - && git push origin dev", elsewhere)
    assert reply("cd - && git push origin _temp_a", elsewhere) == {}


BASH_C_FORMS = [
    'bash -c "cd {clone} && git push origin dev"',
    "bash -c 'cd {clone} && git push origin dev'",
    'sh -c "cd {clone}; git push origin dev"',
]


@pytest.mark.parametrize("form", BASH_C_FORMS)
def test_a_cd_inside_a_shell_c_payload_names_the_checkout_it_pushes_from(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_bash_c")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.format(clone=clone.as_posix()), elsewhere)


def test_a_shell_c_payload_to_another_directory_or_a_temp_push_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_bash_c_ok")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    other = make_checkout(tmp_path / "other", jnwb=False)
    assert decide(f'bash -c "cd {other.as_posix()} && git push origin dev"', elsewhere) == "allow"
    assert decide(f'bash -c "cd {clone.as_posix()} && git push origin _temp_a"', elsewhere) == "allow"


DYNAMIC_EXEC_FORMS = [
    "$GIT push origin dev",
    '"$GIT" push origin dev',
    "${GIT} push origin dev",
    "$(which git) push origin dev",
    '"$(which git)" push origin dev',
    "$GIT -C {clone} push origin dev",
]


@pytest.mark.parametrize("form", DYNAMIC_EXEC_FORMS)
def test_a_push_run_through_a_variable_or_substitution_is_refused_with_a_reason(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_dynamic")
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form.replace("{clone}", clone.as_posix()), elsewhere)


def test_a_variable_or_substitution_that_is_not_a_push_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_dynamic_ok")
    assert decide("$GIT status", clone) == "allow"
    assert decide("echo $GIT push origin dev", clone) == "allow"


EVAL_FORMS = [
    'eval "git push origin dev"',
    "eval git push origin dev",
    'CMD="git push origin dev"; eval "$CMD"',
]


@pytest.mark.parametrize("form", EVAL_FORMS)
def test_eval_is_refused_with_a_reason(tmp_path, form):
    elsewhere = make_checkout(tmp_path / "elsewhere", jnwb=False)
    assert_denied(form, elsewhere)


def test_an_eval_argument_that_is_not_a_command_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_eval_ok")
    assert decide("echo eval", clone) == "allow"


LINE_CONTINUATION_FORMS = [
    "git pu\\\nsh origin dev",
    "git \\\npush origin dev",
    "git pu\\\r\nsh origin dev",
]


@pytest.mark.parametrize("form", LINE_CONTINUATION_FORMS)
def test_a_line_continuation_inside_git_push_is_denied_in_a_jnwb_checkout(tmp_path, form):
    clone = make_checkout(tmp_path / "_temp_continuation")
    assert_denied(form, clone)


def test_a_line_continuation_inside_a_temp_push_passes(tmp_path):
    clone = make_checkout(tmp_path / "_temp_continuation_ok")
    assert decide("git pu\\\nsh origin _temp_a", clone) == "allow"


def test_the_wrapper_push_stays_allowed_inside_the_new_forms(tmp_path):
    clone = make_checkout(tmp_path / "_temp_wrap_ok")
    wrapper = f'bash "{clone.as_posix()}/scripts/jnwb_push.sh" "{clone.as_posix()}" dev </dev/null'
    assert reply(wrapper, clone) == {}
    assert reply(f"if true; then {wrapper}; fi", clone) == {}
    assert reply(f"(cd {clone.as_posix()} && {wrapper})", clone) == {}


# ---- 17-143: `jnwb_push.sh <dir> --tag vX.Y.Z` and the artifacts-only stack checks ---------------
#
# CI reads go to the local stand-in server of test_jnwb_push.py (`ci_api`); the remote is a local bare
# repository. The scaffold commit holds the real verify_lane.py and two stand-ins for the stack checks
# (gate 15 and the item-length test), so each refusal below is caused by the case under test.

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))
from tests.test_jnwb_push import OLDER_SHA, _body, _git, _run, ci_api  # noqa: E402, F401  (fixture)
from scripts.gates.boundary import git  # noqa: E402

PUSH_SH = Path(__file__).resolve().parents[1] / "scripts" / "jnwb_push.sh"
VERIFY_LANE = Path(__file__).resolve().parents[1] / "scripts" / "verify_lane.py"
TODO_WITH_ITEM = """# 0.2.17

### 17-900 A demo item

Release: deferred-0.2.17.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: {writes}
- 17-900: demo.
"""
PASS_STUB = "import sys\nsys.exit(0)\n"
FAIL_STUB = "import sys\nprint('stub gate failed')\nsys.exit(1)\n"
ITEM_TEST_PASS = "def test_ok():\n    assert True\n"
ITEM_TEST_FAIL = "def test_ok():\n    assert False\n"
POINTER_PASS = "def test_ok():\n    assert True\n"
# The stand-in for tests/test_pointer_documents_resolve.py's finished-work check: a [DONE] heading in the stack.
POINTER_NO_DONE = (
    "from pathlib import Path\n\n\ndef test_no_finished_work_marker():\n"
    "    text = Path('artifacts/todo_stack.md').read_text(encoding='utf-8')\n"
    "    assert '[DONE]' not in text\n"
)


def _bash_path() -> str:
    if sys.platform != "win32":
        return "bash"
    git_bash = Path("C:/Program Files/Git/usr/bin/bash.exe")
    if not git_bash.exists():
        pytest.skip("Git for Windows bash not found")
    return git_bash.as_posix()


def _remote_ref(bare: Path, ref: str):
    proc = git("rev-parse", "-q", "--verify", ref, cwd=bare)
    return proc.stdout.strip() if proc.returncode == 0 else None


def _scaffold(tmp_path: Path, *, writes: str = "`artifacts/todo_stack.md`",
              gate_stub: str = PASS_STUB, item_test: str = ITEM_TEST_PASS, pointer_test: str = POINTER_PASS):
    """A clone whose origin dev and main both hold the scaffold; returns (repo, bare, home)."""
    home = tmp_path / "home"
    (home / ".claude" / "bin").mkdir(parents=True)
    (home / ".claude" / "bin" / "ci_inflight.py").write_text("print(0)\n", encoding="utf-8")
    bare = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", bare.as_posix())
    repo = tmp_path / "_temp_stack"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/dev")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "remote", "add", "origin", bare.as_posix())
    (repo / "scripts").mkdir()
    (repo / "scripts" / "verify_lane.py").write_bytes(VERIFY_LANE.read_bytes())
    (repo / "scripts" / "harness_gate.py").write_text(gate_stub, encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_stack_item_length.py").write_text(item_test, encoding="utf-8")
    (repo / "tests" / "test_pointer_documents_resolve.py").write_text(pointer_test, encoding="utf-8")
    (repo / "artifacts").mkdir()
    (repo / "artifacts" / "todo_stack.md").write_text(TODO_WITH_ITEM.format(writes=writes),
                                                      encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "scaffold")
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "push", "-q", bare.as_posix(), "HEAD:refs/heads/dev", "HEAD:refs/heads/main")
    _git(repo, "update-ref", "refs/remotes/origin/dev", head)
    _git(repo, "update-ref", "refs/remotes/origin/main", head)
    _stamp(repo, head)  # the suite passed at the scaffold commit
    return repo, bare, home


HELPER = "".join(f"VALUE_{i} = {i}\n" for i in range(20))  # 20 lines: an edited move stays a rename
# The files a commit may change after the suite run without a new run: the release receipt, the todo
# stack (release_gate.RECEIPT_MAY_FOLLOW) and the open stack, which the 2026-11-09 decision covers.
RECEIPT_ONLY_PATHS = (
    "artifacts/process/blocker_fixpoint_receipt.md",
    "artifacts/todo_stack.md",
    "artifacts/open_stack.md",
)


def _stamp(repo: Path, receipt) -> None:
    """Write the suite receipt jnwb_suite.sh leaves, or remove it when ``receipt`` is None."""
    path = repo / ".git" / "jnwb_suite_ok"
    if receipt is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(receipt + "\n", encoding="utf-8")


def _edit_and_commit(repo: Path, rel: str, text: str, message: str = "edit") -> str:
    """Append ``text`` to ``rel`` (created when absent), commit everything, return the new HEAD."""
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(old + text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _code_commit(repo: Path) -> str:
    return _edit_and_commit(repo, "scripts/helper.py", HELPER, "code")


def _wrapper(repo: Path, home: Path, api_url: str, *args: str, extra_env: dict | None = None):
    env = dict(os.environ)
    env["HOME"] = home.as_posix()
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "")])
    env["JNWB_CI_API"] = api_url
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    env.pop("JNWB_PUSH_OVER_RED", None)
    env.update(extra_env or {})
    return subprocess.run([_bash_path(), PUSH_SH.as_posix(), repo.as_posix(), *args],
                          cwd=str(repo), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=600)


def _commit_artifacts_only(repo: Path, text: str = "\n- note 17-900\n") -> None:
    todo = repo / "artifacts" / "todo_stack.md"
    todo.write_text(todo.read_text(encoding="utf-8") + text, encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "stack edit")


def test_tag_push_refuses_when_the_newest_main_run_is_not_at_the_tip(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    state["body"] = _body([_run("CI/CD", OLDER_SHA, "success")])
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "refusing" in out and "tip" in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") is None, "a tag reached the remote without a run at its tip"


def test_tag_push_refuses_when_a_main_run_at_the_tip_failed(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    state["body"] = _body([_run("CI/CD", tip, "failure")])
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "not successful" in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") is None


def test_tag_push_refuses_an_unreadable_main_answer(tmp_path, ci_api):
    state, url = ci_api
    state["status"], state["body"] = 403, b'{"message": "API rate limit exceeded"}'
    repo, bare, home = _scaffold(tmp_path)
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "unreadable" in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") is None


@pytest.mark.parametrize("name", ["0.2.17", "v0.2", "v0.2.17-rc1", "release-1"])
def test_tag_name_must_be_vX_Y_Z(tmp_path, ci_api, name):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    state["body"] = _body([_run("CI/CD", tip, "success")])
    proc = _wrapper(repo, home, url, "--tag", name)
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "vX.Y.Z" in out, out
    assert _remote_ref(bare, "refs/tags/" + name) is None


def test_tag_push_pushes_the_tag_at_main_tip_when_the_tip_runs_succeeded(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    state["body"] = _body([_run("CI/CD", tip, "success"), _run("dashboard", tip, "success")])
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _remote_ref(bare, "refs/tags/v0.2.17") == tip


def test_tag_push_refuses_to_move_an_existing_tag(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    old_tip = _git(repo, "rev-parse", "origin/main")
    _git(repo, "push", "-q", bare.as_posix(), f"{old_tip}:refs/tags/v0.2.17")
    _commit_artifacts_only(repo, "\n- main moved\n")
    new_tip = _git(repo, "rev-parse", "HEAD")
    _git(repo, "push", "-q", bare.as_posix(), "HEAD:refs/heads/main")
    _git(repo, "update-ref", "refs/remotes/origin/main", new_tip)
    state["body"] = _body([_run("CI/CD", new_tip, "success")])
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "already exists" in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") == old_tip, "an existing tag was moved"


def test_artifacts_only_push_refuses_a_bare_directory_in_writes(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path, writes="`artifacts`")
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", _remote_ref(bare, "refs/heads/dev"), "success")])
    proc = _wrapper(repo, home, url, "dev", "--item", "17-900")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "bare directory" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head, "a refused artifacts-only push reached the remote"


def test_artifacts_only_push_with_a_file_in_writes_passes(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", _remote_ref(bare, "refs/heads/dev"), "success")])
    proc = _wrapper(repo, home, url, "dev", "--item", "17-900")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _remote_ref(bare, "refs/heads/dev") == head


def test_artifacts_only_push_refuses_when_the_stack_gate_fails(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path, gate_stub=FAIL_STUB)
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", _remote_ref(bare, "refs/heads/dev"), "success")])
    proc = _wrapper(repo, home, url, "dev", "--item", "17-900")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "stack gate" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_tag_push_refuses_when_the_tip_has_no_successful_CI_CD_run(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    state["body"] = _body([_run("dashboard", tip, "success")])
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "CI/CD" in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") is None, "a tag reached the remote without a CI/CD run"


def test_the_override_does_not_reach_a_tag_push(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    state["body"] = _body([_run("CI/CD", tip, "failure"), _run("dashboard", tip, "success")])
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17", extra_env={"JNWB_PUSH_OVER_RED": "1"})
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "pushing anyway" not in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") is None, "the override pushed a tag"


def test_a_push_whose_diff_cannot_be_read_is_refused(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path)
    _commit_artifacts_only(repo)
    _git(repo, "update-ref", "-d", "refs/remotes/origin/dev")
    head = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", _remote_ref(bare, "refs/heads/dev"), "success")])
    proc = _wrapper(repo, home, url, "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "git diff" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


import threading as _threading  # noqa: E402
from http.server import BaseHTTPRequestHandler as _BaseHandler  # noqa: E402
from http.server import ThreadingHTTPServer as _Server  # noqa: E402


@pytest.fixture
def ci_api_with_hook():
    """The CI stand-in of test_jnwb_push.py, with a hook that runs before each response is sent, so a
    test can move origin/main between the CI read and the tag push."""
    state = {"status": 200, "body": b'{"workflow_runs": []}', "before_response": None}

    class Handler(_BaseHandler):
        def do_GET(self):
            hook, state["before_response"] = state["before_response"], None
            if hook is not None:
                hook()
            self.send_response(state["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(state["body"])

        def log_message(self, format, *args):
            pass

    server = _Server(("127.0.0.1", 0), Handler)
    _threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield state, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_tag_push_refuses_when_origin_main_moves_during_the_CI_read(tmp_path, ci_api_with_hook):
    state, url = ci_api_with_hook
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    _commit_artifacts_only(repo, "\n- main moves\n")
    moved = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", tip, "success")])
    state["before_response"] = lambda: _git(repo, "push", "-q", bare.as_posix(), "HEAD:refs/heads/main")
    proc = _wrapper(repo, home, url, "--tag", "v0.2.17")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "moved" in out, out
    assert _remote_ref(bare, "refs/tags/v0.2.17") is None, "a tag landed at a tip that had moved"
    assert _remote_ref(bare, "refs/heads/main") == moved


def test_a_code_file_moved_under_artifacts_and_edited_is_refused(tmp_path, ci_api):
    """Without --no-renames, `git diff --name-only` lists only the new name of a moved file, so an
    edited move looked artifacts-only and skipped the suite. The old path held code."""
    repo, bare, home = _scaffold(tmp_path)
    tip = _code_commit(repo)
    _git(repo, "push", "-q", bare.as_posix(), "HEAD:refs/heads/dev")
    _git(repo, "update-ref", "refs/remotes/origin/dev", tip)
    _stamp(repo, tip)
    _git(repo, "mv", "scripts/helper.py", "artifacts/helper.py")
    (repo / "artifacts" / "helper.py").write_text(HELPER.replace("VALUE_3 = 3\n", "VALUE_3 = 33\n"),
                                                  encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "move helper under artifacts and edit it")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "scripts/helper.py" in out, out
    assert _remote_ref(bare, "refs/heads/dev") == tip, "an edited code file moved under artifacts/ reached the remote"
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_an_unclassified_artifacts_file_after_the_suite_run_is_refused(tmp_path, ci_api):
    """An artifacts/ path outside the receipt-only set needs a suite run at HEAD, not the stack gate alone."""
    repo, bare, home = _scaffold(tmp_path)
    head = _edit_and_commit(repo, "artifacts/notes/2026-11-30.md", "# Notes, 2026-11-30\n", "note")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "artifacts/notes/2026-11-30.md" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


@pytest.mark.parametrize("rel", RECEIPT_ONLY_PATHS)
def test_a_receipt_only_commit_after_the_suite_run_passes_without_a_new_run(tmp_path, ci_api, rel):
    """The suite passed at the code commit. A later commit that changes only a receipt-only file leaves
    the tested code unchanged, so the push needs no new suite run (distinct tested SHA and docs commits)."""
    repo, bare, home = _scaffold(tmp_path)
    code = _code_commit(repo)
    _stamp(repo, code)
    head = _edit_and_commit(repo, rel, "\n- recorded after the suite run\n", "record")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert _remote_ref(bare, "refs/heads/dev") == head


@pytest.mark.parametrize("receipt", [None, "not-a-sha", "a" * 40],
                         ids=["no-receipt", "garbage", "unknown-sha"])
def test_an_artifacts_only_push_without_a_suite_receipt_on_its_history_is_refused(tmp_path, ci_api, receipt):
    repo, bare, home = _scaffold(tmp_path)
    _stamp(repo, receipt)
    head = _edit_and_commit(repo, "artifacts/todo_stack.md", "\n- note 17-900\n", "stack edit")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "jnwb_suite.sh" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_code_committed_after_the_suite_run_is_refused(tmp_path, ci_api):
    repo, bare, home = _scaffold(tmp_path)
    head = _code_commit(repo)
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "scripts/helper.py" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_receipt_only_edit_after_the_suite_run_still_runs_the_stack_gate(tmp_path, ci_api):
    repo, bare, home = _scaffold(tmp_path, gate_stub=FAIL_STUB)
    head = _edit_and_commit(repo, "artifacts/process/blocker_fixpoint_receipt.md", "\n- recorded\n", "record")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "stack gate" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_the_push_side_receipt_only_set_is_the_release_set_plus_the_open_stack():
    """Every path the release gate lets follow the receipt is a receipt-only exception in the push script, and the
    push side adds the open stack. The open stack is not a release follower (AGENTS.md section 11): a commit to it
    after a receipt fails the release gate by design, so it must stay out of RECEIPT_MAY_FOLLOW."""
    from scripts.release_gate import RECEIPT_MAY_FOLLOW
    assert RECEIPT_MAY_FOLLOW, "the release gate names no receipt-only path; the check would examine nothing"
    line = next(text for text in PUSH_SH.read_text(encoding="utf-8").splitlines()
                if text.startswith("RECEIPT_ONLY="))
    for path in RECEIPT_MAY_FOLLOW:
        assert path.replace(".", r"\.") in line, f"{path} is not a receipt-only exception in jnwb_push.sh"
    assert r"artifacts/open_stack\.md" in line, "the push side must name the open stack"
    assert "artifacts/open_stack.md" not in RECEIPT_MAY_FOLLOW, "the open stack is not a release follower"


def test_code_committed_then_reverted_after_the_suite_run_is_refused(tmp_path, ci_api):
    """The net delta since the stamp is receipt-only, but the pushed history carries unverified code: a
    code commit, its revert, then a receipt-only commit. The gate must check each commit it pushes."""
    repo, bare, home = _scaffold(tmp_path)
    _code_commit(repo)
    _git(repo, "rm", "-q", "scripts/helper.py")
    _git(repo, "commit", "-q", "-m", "revert the helper")
    head = _edit_and_commit(repo, "artifacts/todo_stack.md", "\n- note 17-900\n", "stack edit")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "scripts/helper.py" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head, "unverified code reached dev's history"


def test_code_then_revert_with_the_tip_equal_to_origin_is_refused(tmp_path, ci_api):
    """A code commit and its revert leave the tip's tree equal to origin's, but the code commit still
    reaches dev's history unverified."""
    repo, bare, home = _scaffold(tmp_path)
    origin_tip = _remote_ref(bare, "refs/heads/dev")
    _code_commit(repo)
    _git(repo, "rm", "-q", "scripts/helper.py")
    _git(repo, "commit", "-q", "-m", "revert the helper")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "scripts/helper.py" in out, out
    assert _remote_ref(bare, "refs/heads/dev") == origin_tip, "unverified code reached dev's history"


@pytest.mark.parametrize("stamp_form", ["HEAD", "short"], ids=["symbolic", "abbreviated"])
def test_a_stamp_that_is_not_a_full_sha_is_refused(tmp_path, ci_api, stamp_form):
    """git cat-file accepts any revision expression; the receipt must be a full commit SHA, as the
    check it replaced required."""
    repo, bare, home = _scaffold(tmp_path)
    _stamp(repo, _git(repo, "rev-parse", "HEAD")[:12] if stamp_form == "short" else "HEAD")
    head = _edit_and_commit(repo, "artifacts/todo_stack.md", "\n- note 17-900\n", "stack edit")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "jnwb_suite.sh" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_non_ascii_artifacts_path_still_runs_the_stack_gate(tmp_path, ci_api):
    """With core.quotePath on, git quotes a non-ASCII name, so the path no longer matched artifacts/ and
    the stack gate was skipped for an artifacts-only push with the stamp at HEAD."""
    repo, bare, home = _scaffold(tmp_path, gate_stub=FAIL_STUB)
    head = _edit_and_commit(repo, "artifacts/café.md", "# café\n", "stack note")
    _stamp(repo, head)
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "stack gate" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_receipt_path_replaced_by_a_symlink_after_the_suite_run_is_refused(tmp_path, ci_api):
    """`--name-only` lists the path only; a symlink under a receipt-only name points at another file."""
    repo, bare, home = _scaffold(tmp_path)
    todo = repo / "artifacts" / "todo_stack.md"
    todo.unlink()
    try:
        os.symlink("../scripts/harness_gate.py", todo)
    except OSError as exc:
        pytest.skip(f"this platform cannot create a symlink: {exc}")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "stack link")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "artifacts/todo_stack.md" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_receipt_path_made_executable_after_the_suite_run_is_refused(tmp_path, ci_api):
    repo, bare, home = _scaffold(tmp_path)
    (repo / "artifacts" / "todo_stack.md").chmod(0o755)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "stack mode")
    if "100755" not in _git(repo, "ls-tree", "HEAD", "artifacts/todo_stack.md"):
        pytest.skip("this platform does not record the executable bit")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "artifacts/todo_stack.md" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_binary_content_in_a_receipt_only_file_after_the_suite_run_is_refused(tmp_path, ci_api):
    """A receipt-only file must be text a reviewer can read; git shows binary content as '-' in numstat."""
    repo, bare, home = _scaffold(tmp_path)
    todo = repo / "artifacts" / "todo_stack.md"
    todo.write_bytes(todo.read_bytes() + b"\x00\x01\x02 binary\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "binary stack")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "binary" in out and "artifacts/todo_stack.md" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_artifacts_only_push_refuses_when_the_item_length_test_fails(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, home = _scaffold(tmp_path, item_test=ITEM_TEST_FAIL)
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", _remote_ref(bare, "refs/heads/dev"), "success")])
    proc = _wrapper(repo, home, url, "dev", "--item", "17-900")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_receipt_only_commit_with_a_finished_work_marker_is_refused_by_the_pointer_gate(tmp_path, ci_api):
    """The todo stack is receipt-only, so its edits skip the suite; the pointer test is the only check that
    reads finished-work markers, and the push must run it."""
    repo, bare, home = _scaffold(tmp_path, pointer_test=POINTER_NO_DONE)
    _commit_artifacts_only(repo, "\n### 05-01 finished item [DONE]\n")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "tests/test_pointer_documents_resolve.py" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_merge_commit_after_the_suite_run_is_refused_even_when_its_parents_are_receipt_only(tmp_path, ci_api):
    """A merge commit's own diff (here, a hand edit to a code file) is not in any per-commit check, so the
    merge refusal is the only gate on it."""
    repo, bare, home = _scaffold(tmp_path)
    _git(repo, "checkout", "-q", "-b", "side")
    _commit_artifacts_only(repo, "\n- side note 17-901\n")
    _git(repo, "checkout", "-q", "dev")
    _edit_and_commit(repo, "artifacts/open_stack.md", "\n- dev row 17-902\n", "dev row")
    _git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    (repo / "scripts" / "helper.py").write_text(HELPER + "HAND_EDIT = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "merge side with a hand edit")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "merge" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_binary_byte_past_the_first_8000_bytes_of_a_receipt_only_file_is_refused(tmp_path, ci_api):
    """git numstat probes only the first 8000 bytes for NUL, so a NUL later in the file reads as text there."""
    repo, bare, home = _scaffold(tmp_path)
    (repo / "artifacts" / "open_stack.md").write_bytes(b"row\n" * 2500 + b"\x00 late binary\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "late binary open stack")
    head = _git(repo, "rev-parse", "HEAD")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "binary" in out and "artifacts/open_stack.md" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_an_untracked_file_refuses_the_push_even_when_the_commits_are_receipt_only(tmp_path, ci_api):
    """The stamp certifies the committed tree; a push from a checkout with an untracked file is refused."""
    repo, bare, home = _scaffold(tmp_path)
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts" / "stray_helper.py").write_text("X = 1\n", encoding="utf-8")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "untracked" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head


def test_a_head_that_moves_after_the_checks_refuses_the_push_and_origin_keeps_its_dev(tmp_path, ci_api):
    """The checks read HEAD. A commit made while they run was never checked, so the push re-reads HEAD before it
    sends and refuses: origin keeps the tip it had (fail-closed; no unchecked commit reaches it)."""
    repo, bare, home = _scaffold(tmp_path)
    before = _remote_ref(bare, "refs/heads/dev")
    _commit_artifacts_only(repo)
    checked = _git(repo, "rev-parse", "HEAD")
    (home / ".claude" / "bin" / "ci_inflight.py").write_text(
        "import subprocess\n"
        "subprocess.run(['git', 'commit', '--allow-empty', '-q', '-m', 'race'], check=True)\n"
        "print(0)\n", encoding="utf-8")
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert _git(repo, "rev-parse", "HEAD") != checked, "the stand-in did not move HEAD"
    assert proc.returncode != 0, out
    assert "moved" in out, out
    assert _remote_ref(bare, "refs/heads/dev") == before, "a push went out after HEAD moved past the checked commit"


def test_a_head_that_moves_during_the_main_CI_read_refuses_the_push(tmp_path, ci_api_with_hook):
    """The same race on main: HEAD moves while the CI read is served, so the push refuses and origin/main stays."""
    state, url = ci_api_with_hook
    repo, bare, home = _scaffold(tmp_path)
    tip = _git(repo, "rev-parse", "origin/main")
    _git(repo, "checkout", "-q", "-B", "main", "origin/main")
    _commit_artifacts_only(repo, "\n- main work\n")
    checked = _git(repo, "rev-parse", "HEAD")
    state["body"] = _body([_run("CI/CD", tip, "success")])
    state["before_response"] = lambda: _git(repo, "commit", "-q", "--allow-empty", "-m", "race")
    proc = _wrapper(repo, home, url, "main")
    out = proc.stdout + proc.stderr
    assert _git(repo, "rev-parse", "HEAD") != checked, "the hook did not move HEAD"
    assert proc.returncode != 0, out
    assert "moved" in out, out
    assert _remote_ref(bare, "refs/heads/main") == tip, "a push went out after HEAD moved past the checked commit"


def test_a_head_that_moves_during_the_item_check_refuses_the_push(tmp_path, ci_api):
    """With --item, the Writes check reads HEAD inside verify_lane.py, after a fetch. A commit made during that
    fetch is one the check did not read: HEAD is pinned before the fetch, so the push refuses instead."""
    if sys.platform == "win32":
        pytest.skip("the git shim is a bash script")
    import shutil

    repo, bare, home = _scaffold(tmp_path)
    before = _remote_ref(bare, "refs/heads/dev")
    _commit_artifacts_only(repo)
    checked = _git(repo, "rev-parse", "HEAD")
    real_git = shutil.which("git")
    assert real_git, "git is not on PATH"
    marker = tmp_path / "raced"
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        "#!/usr/bin/env bash\n"
        f'if [ "$1" = "fetch" ] && [ ! -e "{marker.as_posix()}" ]; then\n'
        f'  touch "{marker.as_posix()}"\n'
        f'  "{real_git}" -C "$PWD" commit -q --allow-empty -m race || exit 1\n'
        "fi\n"
        f'exec "{real_git}" "$@"\n', encoding="utf-8")
    shim.chmod(0o755)
    path = os.pathsep.join([shim_dir.as_posix(), Path(sys.executable).parent.as_posix(), os.environ.get("PATH", "")])
    proc = _wrapper(repo, home, ci_api[1], "dev", "--item", "17-900", extra_env={"PATH": path})
    out = proc.stdout + proc.stderr
    raced = _git(repo, "rev-parse", "HEAD")
    assert marker.exists(), "the shim did not run its fetch race"
    assert raced != checked, "the race commit did not land"
    assert proc.returncode != 0, out
    assert "moved" in out, out
    assert _remote_ref(bare, "refs/heads/dev") == before, "a commit made during the item check reached origin"


def test_a_remote_dev_that_advances_after_the_checks_refuses_the_push_without_force(tmp_path, ci_api):
    """The checks read the local view of origin/dev. If origin's dev moved on another clone in the meantime,
    the push of the checked SHA is a non-fast-forward: refused, and origin keeps the other clone's commit."""
    repo, bare, home = _scaffold(tmp_path)
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", bare.as_posix(), other.as_posix())
    _git(other, "config", "user.email", "o@example.com")
    _git(other, "config", "user.name", "other")
    _git(other, "checkout", "-q", "-B", "dev", "origin/dev")
    moved = _edit_and_commit(other, "artifacts/open_stack.md", "\n- remote row 17-903\n", "remote move")
    _git(other, "push", "-q", bare.as_posix(), "HEAD:refs/heads/dev")
    assert _remote_ref(bare, "refs/heads/dev") == moved
    proc = _wrapper(repo, home, ci_api[1], "dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "rejected" in out or "non-fast-forward" in out, out
    assert _remote_ref(bare, "refs/heads/dev") == moved, "a refused push moved origin's dev"
    assert head != moved


def test_a_failing_git_status_refuses_the_push_instead_of_reading_as_a_clean_tree(tmp_path, ci_api):
    """An empty answer from a failing `git status` must not pass the clean-tree check. A shim fails only the
    status subcommand and delegates everything else to the real git."""
    if sys.platform == "win32":
        pytest.skip("the git shim is a bash script")
    import shutil

    repo, bare, home = _scaffold(tmp_path)
    _commit_artifacts_only(repo)
    head = _git(repo, "rev-parse", "HEAD")
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    real_git = shutil.which("git")
    assert real_git, "git is not on PATH"
    shim = shim_dir / "git"
    shim.write_text(f'#!/usr/bin/env bash\nif [ "$1" = "status" ]; then exit 1; fi\nexec "{real_git}" "$@"\n',
                    encoding="utf-8")
    shim.chmod(0o755)
    path = os.pathsep.join([shim_dir.as_posix(), Path(sys.executable).parent.as_posix(), os.environ.get("PATH", "")])
    proc = _wrapper(repo, home, ci_api[1], "dev", extra_env={"PATH": path})
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert "git status failed" in out, out
    assert _remote_ref(bare, "refs/heads/dev") != head
