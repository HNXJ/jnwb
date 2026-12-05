#!/usr/bin/env bash
# Push the current branch of a jnwb checkout to origin only when
#   - jnwb_suite.sh passed at a full SHA on HEAD's history (its stamp), and every commit this push adds
#     after that commit changes only receipt-only paths (RECEIPT_ONLY below: the release receipt, the todo
#     and open stacks). Any other commit, code or artifacts, needs a suite run at HEAD (set 2026-11-29),
#   - the tree is clean (no uncommitted or untracked files),
#   - HEAD, re-read just before the push, is still the commit the checks read (a commit made meanwhile is
#     refused, not sent), and
#   - no Actions run on the branch is in flight, and
#   - for main, CI ran at origin's tip of the branch, read from the remote at push time: at least one
#     run is listed at that SHA and every run there completed and succeeded; a run at an earlier SHA
#     does not count (scripts/ci_gate.py --tip). dev has no remote CI gate: its CI is the local suite
#     stamp above (decided 2026-11-28: dev must pass CI locally); this check is skipped for dev.
#     Override: JNWB_PUSH_OVER_RED=1 pushes over one case only,
#     a completed run at the tip that did not succeed (ci_gate exit 3), for the push that carries the
#     fix: never to main, and only when HEAD's message names the id of every red run at the tip.
#     Every other refusal, a tip with no run or a pending run among them, stays a refusal.
# A push that changed artifacts/ since the suite run first runs the stack checks: scripts/harness_gate.py
# (gate 15 among them), tests/test_stack_item_length.py and tests/test_pointer_documents_resolve.py
# (the finished-work markers).
# Usage: jnwb_push.sh <dir> [branch=dev] [--item <id>]
#   --item <id>: also refuse a push whose diff against origin/<branch> leaves the Writes of that
#   todo item (read from origin/<branch>), beyond the always-writable stacks and changelog paths.
#   The check is verify_lane.py --push-item; an artifacts-only push whose Writes name a bare
#   directory is refused there.
# Usage: jnwb_push.sh <dir> --tag vX.Y.Z
#   Tags origin/main's tip, and only when the newest completed run on main is at that tip and
#   succeeded (no override). A tag that already exists on origin is never moved.
set -o pipefail
here=$(cd "$(dirname "$0")" && pwd)
dir="$1"; branch="${2:-dev}"
# Paths a commit may change after the suite run without a new run: the release receipt, the todo stack
# (release_gate.RECEIPT_MAY_FOLLOW) and the open stack (the stack-form decision of 2026-11-09).
RECEIPT_ONLY='^(artifacts/process/blocker_fixpoint_receipt\.md|artifacts/todo_stack\.md|artifacts/open_stack\.md)$'

if [ "$branch" = "--tag" ]; then
  tag="${3:-}"
  tag_re='^v[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?$'
  [[ "$tag" =~ $tag_re ]] || { echo "refusing: tag must be vX.Y.Z[(a|b|rc)N], got '$tag'"; exit 2; }
  cd "$dir" || exit 2
  git fetch origin main </dev/null || { echo "refusing: fetch of origin/main failed"; exit 1; }
  tip=$(git rev-parse origin/main) || { echo "refusing: origin/main is unreadable"; exit 1; }
  remote_tag=$(git ls-remote --tags origin "refs/tags/$tag" </dev/null) \
    || { echo "refusing: ls-remote of origin failed"; exit 1; }
  [ -z "$remote_tag" ] || { echo "refusing: tag $tag already exists on origin; a tag is never moved"; exit 1; }
  inflight=$(python "$here/ci_inflight.py" hnxj/jnwb main) || { echo "refusing: CI count unreadable"; exit 1; }
  [ "$inflight" = "0" ] || { echo "refusing: $inflight run(s) in flight on main"; exit 1; }
  gate_out=$(python "$here/ci_gate.py" hnxj/jnwb main --require-name "CI/CD"); gate_rc=$?
  case "$gate_rc" in
    0) ;;
    2) echo "refusing: CI conclusion unreadable: $gate_out"; exit 1 ;;
    *) echo "refusing: CI gate on main: $gate_out"; exit 1 ;;
  esac
  case "$gate_out" in
    "pass ${tip:0:8}"*) ;;
    *) echo "refusing: the newest completed main run is not at origin/main tip ${tip:0:8}: $gate_out"; exit 1 ;;
  esac
  # origin/main may have moved while CI was read; the tag goes only to the tip the CI check named.
  now_out=$(git ls-remote origin refs/heads/main </dev/null) || { echo "refusing: ls-remote of origin/main failed"; exit 1; }
  case "$now_out" in
    *$'\n'*) echo "refusing: origin lists more than one ref matching refs/heads/main"; exit 1 ;;
  esac
  now=${now_out%%$'\t'*}
  [ "$now" = "$tip" ] || { echo "refusing: origin/main moved from ${tip:0:8} to ${now:0:8} since the CI read"; exit 1; }
  git push origin "$tip:refs/tags/$tag" </dev/null || exit 1
  echo "pushed $tag at ${tip:0:8}"
  exit 0
fi

[ "$branch" != "--item" ] || { echo "usage: jnwb_push.sh <dir> [branch] [--item <id>]"; exit 2; }
cd "$dir" || exit 2
[ "$(git rev-parse --abbrev-ref HEAD)" = "$branch" ] || { echo "not on $branch"; exit 1; }
status=$(git status --porcelain --untracked-files=all) || { echo "refusing: git status failed"; exit 1; }
[ -z "$status" ] || { echo "uncommitted or untracked changes present"; exit 1; }
# HEAD is pinned before the --item fetch and check, which read the tree at this SHA. A commit made after this
# point is refused by head_unmoved; it is never sent, and it was never checked.
head=$(git rev-parse HEAD) || { echo "refusing: HEAD does not resolve"; exit 1; }
[[ "$head" =~ ^[0-9a-f]{40}$ ]] || { echo "refusing: HEAD is not a full SHA ('$head')"; exit 1; }
head_unmoved() {
  local now
  now=$(git rev-parse HEAD) || { echo "refusing: HEAD does not resolve before the push"; exit 1; }
  [ "$now" = "$head" ] || { echo "refusing: HEAD moved from ${head:0:8} to ${now:0:8} during the checks; rerun the checks at the new HEAD"; exit 1; }
}
remote_ref=$(git ls-remote origin "refs/heads/$branch" </dev/null) \
  || { echo "refusing: ls-remote of origin/$branch failed"; exit 1; }
if [ -n "$remote_ref" ]; then
  git fetch origin "$branch" </dev/null || { echo "fetch of origin/$branch failed"; exit 1; }
fi
item=""
if [ "${3:-}" = "--item" ]; then
  item="${4:-}"
  [ -n "$item" ] || { echo "usage: jnwb_push.sh <dir> [branch] [--item <id>]"; exit 2; }
  if [ -z "$remote_ref" ]; then
    git fetch origin "$branch" </dev/null || { echo "fetch of origin/$branch failed"; exit 1; }
  fi
  python scripts/verify_lane.py --push-item "$item" --target "origin/$branch" --head "$head" || exit 1
fi
stamp="$(git rev-parse --git-dir)/jnwb_suite_ok"
# --no-renames: with renames on, --name-only lists only the new name of a moved file, so a code file moved
# under artifacts/ (and edited) read as artifacts-only and skipped the suite. quotePath off: a non-ASCII
# name is listed as written, not quoted, so the artifacts/ match and the receipt-only match both see it.
changed=$(git -c core.quotePath=false diff --no-renames --name-only "origin/$branch...$head") || { echo "refusing: git diff origin/$branch...$head failed"; exit 1; }
commits=$(git rev-list "origin/$branch..$head") || { echo "refusing: git rev-list origin/$branch..$head failed"; exit 1; }
if [ -n "$commits" ]; then
  # The suite receipt is the commit jnwb_suite.sh passed at: a full SHA that is on HEAD's history.
  suite=$(cat "$stamp" 2>/dev/null || true)
  if ! [[ "$suite" =~ ^[0-9a-f]{40}$ ]] || ! git cat-file -e "$suite^{commit}" 2>/dev/null \
     || ! git merge-base --is-ancestor "$suite" "$head" 2>/dev/null; then
    echo "no passing jnwb_suite.sh run on HEAD's history (receipt: ${suite:-none}); run it at HEAD, then push"
    exit 1
  fi
  # The commits this push adds after the suite run. Each is checked alone: a code commit that a later commit
  # reverts leaves the net delta receipt-only, while the code commit itself still reaches dev's history.
  merges=$(git rev-list --merges "$head" "^origin/$branch" "^$suite") || { echo "refusing: git rev-list failed"; exit 1; }
  if [ -n "$merges" ]; then
    echo "no passing jnwb_suite.sh run covers merge ${merges:0:8}, which this push adds after the run at ${suite:0:8}"
    exit 1
  fi
  after=$(git rev-list --no-merges --reverse "$head" "^origin/$branch" "^$suite") || { echo "refusing: git rev-list failed"; exit 1; }
  since=""
  for c in $after; do
    paths=$(git -c core.quotePath=false diff-tree --no-commit-id -r --no-renames --name-only "$c") \
      || { echo "refusing: git diff-tree of ${c:0:8} failed"; exit 1; }
    bad=$(printf '%s\n' "$paths" | grep -Ev "^\$|$RECEIPT_ONLY"); st=$?
    [ "$st" -le 1 ] || { echo "refusing: the receipt-only pattern did not read (grep status $st)"; exit 1; }
    if [ "$st" -eq 0 ]; then
      echo "no passing jnwb_suite.sh run at ${head:0:8}: commit ${c:0:8}, after the run at ${suite:0:8}, changes paths that are not receipt-only exceptions:"
      echo "$bad" | head -5
      exit 1
    fi
    # --name-only drops the mode: a symlink or an executable file under a receipt-only name would pass the
    # name check. The receipt files are regular files; only deletions (000000) and 100644 may follow.
    raw=$(git diff-tree --no-commit-id -r --no-renames --raw "$c") \
      || { echo "refusing: git diff-tree --raw of ${c:0:8} failed"; exit 1; }
    modes=$(printf '%s\n' "$raw" | awk 'NF && $2 != "100644" && $2 != "000000"')
    if [ -n "$modes" ]; then
      echo "no passing jnwb_suite.sh run at ${head:0:8}: commit ${c:0:8}, after the run at ${suite:0:8}, sets a file to a mode other than a regular file (symlink, executable or submodule):"
      echo "$modes" | head -5
      exit 1
    fi
    # Binary content cannot be reviewed. numstat shows "-" only when git's probe, the first 8000 bytes, finds a
    # NUL, so a NUL later in the file reads as text there: each added or changed blob is scanned in full.
    numstat=$(git diff-tree --no-commit-id -r --no-renames --numstat "$c") \
      || { echo "refusing: git diff-tree --numstat of ${c:0:8} failed"; exit 1; }
    binary=$(printf '%s\n' "$numstat" | awk '$1 == "-"')
    if [ -n "$binary" ]; then
      echo "no passing jnwb_suite.sh run at ${head:0:8}: commit ${c:0:8}, after the run at ${suite:0:8}, sets binary content a reviewer cannot read:"
      echo "$binary" | head -5
      exit 1
    fi
    present=$(git -c core.quotePath=false diff-tree --no-commit-id -r --no-renames --name-only --diff-filter=d "$c") \
      || { echo "refusing: git diff-tree of ${c:0:8} failed"; exit 1; }
    while IFS= read -r p; do
      [ -n "$p" ] || continue
      nuls=$(git cat-file blob "$c:$p" | tr -cd '\000' | wc -c) \
        || { echo "refusing: the blob of $p at ${c:0:8} did not read"; exit 1; }
      nul_count=${nuls//[[:space:]]/}
      [ -n "$nul_count" ] || { echo "refusing: the NUL count of $p at ${c:0:8} did not read"; exit 1; }
      if [ "$nul_count" != "0" ]; then
        echo "no passing jnwb_suite.sh run at ${head:0:8}: commit ${c:0:8}, after the run at ${suite:0:8}, sets binary content in $p a reviewer cannot read"
        exit 1
      fi
    done <<< "$present"
    since="$since$paths"$'\n'
  done
  # The stack checks gate the receipt-only edits made since the suite run, and any artifacts-only push.
  since_art=$(printf '%s\n' "$since" | grep '^artifacts/'); st=$?
  [ "$st" -le 1 ] || { echo "refusing: the artifacts/ match did not read (grep status $st)"; exit 1; }
  outside=$(printf '%s\n' "$changed" | grep -v '^artifacts/' | grep -v '^$' || true)
  if [ -n "$since_art" ] || [ -z "$outside" ]; then
    log=$(mktemp)
    if ! python scripts/harness_gate.py </dev/null >"$log" 2>&1; then
      echo "refusing: stack gate (scripts/harness_gate.py) failed on a push that changed artifacts/:"
      tail -n 20 "$log"; rm -f "$log"; exit 1
    fi
    if ! python -m pytest tests/test_stack_item_length.py -q -p no:cacheprovider >"$log" 2>&1; then
      echo "refusing: tests/test_stack_item_length.py failed on a push that changed artifacts/:"
      tail -n 20 "$log"; rm -f "$log"; exit 1
    fi
    # The finished-work markers (a [DONE] heading) are read only by the pointer test; a receipt-only stack edit
    # skips the suite, so the push runs it here.
    if ! python -m pytest tests/test_pointer_documents_resolve.py -q -p no:cacheprovider >"$log" 2>&1; then
      echo "refusing: tests/test_pointer_documents_resolve.py failed on a push that changed artifacts/:"
      tail -n 20 "$log"; rm -f "$log"; exit 1
    fi
    rm -f "$log"
  fi
fi
inflight=$(python "$here/ci_inflight.py" hnxj/jnwb "$branch") || { echo "CI count unreadable"; exit 1; }
[ "$inflight" = "0" ] || { echo "$inflight run(s) in flight on $branch"; exit 1; }
# dev has no remote CI gate, so its tip is not read: its gate is the suite stamp above.
if [ "$branch" = "dev" ]; then
  echo "dev: no remote CI at the tip is required; the local suite stamp on HEAD's history is the gate"
  # The SHA the checks read, not the branch name: a commit that lands on dev after the checks must not reach origin.
  head_unmoved
  git push origin "$head:refs/heads/$branch" </dev/null
  exit $?
fi
# CI must have run at the commit this push builds on, origin's tip of the branch as the remote holds
# it now; the newest run of the branch may sit at an earlier SHA and says nothing about the tip.
tip_out=$(git ls-remote origin "refs/heads/$branch" </dev/null) \
  || { echo "refusing: ls-remote of origin/$branch failed"; exit 1; }
# ls-remote matches a pattern by its trailing path, so a ref such as refs/heads/a/refs/heads/dev is
# listed too, and sorts first; one line is the only answer that names the branch.
case "$tip_out" in
  *$'\n'*) echo "refusing: origin lists more than one ref matching refs/heads/$branch"; exit 1 ;;
esac
tip=${tip_out%%$'\t'*}
if [ -z "$tip" ]; then
  gate_out="refuse: origin has no $branch, so no CI run can be at its tip"; gate_rc=1
else
  gate_out=$(python "$here/ci_gate.py" hnxj/jnwb "$branch" --tip "$tip"); gate_rc=$?
fi
case "$gate_rc" in
  0) ;;
  2) echo "CI conclusion unreadable: $gate_out"; exit 1 ;;
  3) [ "${JNWB_PUSH_OVER_RED:-}" = "1" ] || {
       echo "CI gate on $branch: $gate_out; refusing. Read its failure; to push the fix, name its run id in HEAD's message and set JNWB_PUSH_OVER_RED=1"
       exit 1
     }
     [ "$branch" != "main" ] || { echo "CI gate on main: $gate_out; refusing: main takes no push over red"; exit 1; }
     # The fix push names every red run at the tip in HEAD's message, as a whole number.
     ids=${gate_out##*; run ids: }
     msg=$(git log -1 --format=%B "$head") || { echo "refusing: HEAD's message is unreadable"; exit 1; }
     for id in $ids; do
       [[ "$id" =~ ^[0-9]+$ ]] && [[ "$msg" =~ (^|[^0-9])$id([^0-9]|$) ]] || {
         echo "CI gate on $branch: $gate_out; refusing: HEAD's message does not name red run $id"
         exit 1
       }
     done
     echo "CI gate on $branch: $gate_out; pushing anyway (JNWB_PUSH_OVER_RED=1)" ;;
  *) echo "CI gate on $branch: $gate_out; refusing"; exit 1 ;;
esac
head_unmoved
git push origin "$head:refs/heads/$branch" </dev/null
