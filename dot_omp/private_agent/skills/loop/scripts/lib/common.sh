#!/usr/bin/env bash
# common.sh — shared helpers for the loop traceability scripts.
#
# Sourced by every loop/*.sh script. Provides:
#   - repo-agnostic config discovery (.loop/config.json, walked up from cwd)
#   - Atlassian (Jira) access through the configured OMP MCP server
#   - jira_request / gh helpers, logging, and JSON escaping
#
# Nothing here is repo-specific: JIRA project key, site, and GH repo all come
# from config (written by `loop setup`) or env overrides. No secrets are
# printed.
set -euo pipefail

# ---------------------------------------------------------------------------
# Config and run state belong to the current Git worktree.
worktree_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
LOOP_DIR="${worktree_root:+$worktree_root/.loop}"
_cfg="${LOOP_DIR:+$LOOP_DIR/config.json}"

cfg() { # cfg <jq-path> [default] — read a value from config.json
    local path="$1" def="${2:-}"
    [ -n "${_cfg:-}" ] && [ -f "$_cfg" ] || {
        printf '%s' "$def"
        return
    }
    local v
    v="$(jq -r "$path // empty" "$_cfg" 2>/dev/null)"
    printf '%s' "${v:-$def}"
}

configured_jira_site="$(cfg '.jira.site')"
JIRA_SITE="$configured_jira_site"
JIRA_PROJECT="${LOOP_JIRA_PROJECT:-$(cfg '.jira.project')}"
export JIRA_SITE JIRA_PROJECT LOOP_DIR
LOOP_MCP_BRIDGE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/jira_mcp.py"
LOOP_VERIFY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/verify.py"

# ---------------------------------------------------------------------------
# Logging (stderr, so stdout stays machine-parseable).
# ---------------------------------------------------------------------------
log() { printf '\033[36m[loop]\033[0m %s\n' "$*" >&2; }
warn() { printf '\033[33m[loop] WARN:\033[0m %s\n' "$*" >&2; }
die() {
    printf '\033[31m[loop] ERROR:\033[0m %s\n' "$*" >&2
    exit 1
}

# Keep each request within the recorded Jira scope.
check_jira_site() {
    [[ "$JIRA_SITE" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || die "configure a Jira site with loop setup"
    [ -z "$configured_jira_site" ] || [ "$configured_jira_site" = "$JIRA_SITE" ] ||
        die "the Jira site differs from the recorded site"
}

require_jira_site() {
    check_jira_site
    python3 "$LOOP_MCP_BRIDGE" verify-site "$JIRA_SITE" >/dev/null || die "Jira site is not available through MCP: $JIRA_SITE"
}

# The bridge never retries writes after an uncertain response.
jira_request() {
    local method="$1" path="$2"
    shift 2
    check_jira_site
    python3 "$LOOP_MCP_BRIDGE" request "$JIRA_SITE" "$method" "$path" "$@"
}

# jira_verify — 200 on /myself or die. Prints the display name.
jira_verify() {
    local who
    who="$(jira_request GET /myself | jq -r '.displayName // empty')"
    [ -n "$who" ] || die "JIRA auth failed (no displayName)"
    log "JIRA auth OK as: $who"
}

# jql_escape TEXT — escape a string for safe interpolation into a JQL
# double-quoted literal (backslash first, then double-quote — standard
# escaping order). Use this for any free-text human input going into a jql=
# string; numeric/label-derived values (e.g. gh-issue-<n>) don't need it.
jql_escape() {
    local s="${1//\\/\\\\}"
    printf '%s' "${s//\"/\\\"}"
}

# gh_repo — resolve "owner/repo" once: env override, else config, else `gh`.
# Shared so every script that needs the GH repo (sync.sh, pr-check.sh, ...)
# resolves it the same way instead of re-deriving the fallback chain.
gh_repo() {
    local r="${LOOP_GH_REPO:-$(cfg '.gh.repo')}"
    [ -n "$r" ] || r="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
    printf '%s' "$r"
}

# ---------------------------------------------------------------------------
# Git moves or removes branch config when a branch is renamed or deleted.
# An opaque run ID prevents a new branch from inheriting old approvals.
branch_run() {
    local branch="$1" id
    git show-ref --verify --quiet "refs/heads/$branch" || return 1
    id="$(git config --local --get "branch.$branch.loop-run")" || return 1
    [[ "$id" =~ ^[a-f0-9]{32}$ ]] || return 1
    printf '%s\n' "$id"
}

state_file() {
    local branch="${1:-$(git branch --show-current)}" id path owner target
    [ -n "$LOOP_DIR" ] && [ ! -L "$LOOP_DIR" ] || return 1
    [ -n "$branch" ] || return 1
    id="$(branch_run "$branch")" || return 1
    path="$LOOP_DIR/state/v3/$id.json"
    [ -f "$path" ] || return 1
    owner="$(jq -er '.branch' "$path")" || return 1
    if [ "$owner" != "$branch" ]; then
        target="$(jq -r '.renameTo // empty' "$path")" || return 1
        [ "$target" = "$branch" ] && ! git show-ref --verify --quiet "refs/heads/$owner" || return 1
    fi
    printf '%s\n' "$path"
}

start_run() {
    local branch id path
    branch="$(git branch --show-current)"
    git show-ref --verify --quiet "refs/heads/$branch" || die "check out an existing local work branch"
    id="$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
    mkdir -p "$LOOP_DIR/state/v3"
    path="$LOOP_DIR/state/v3/$id.json"
    jq -n --arg branch "$branch" '{branch:$branch}' >"$path"
    git config --local "branch.$branch.loop-run" "$id"
    printf '%s\n' "$id"
}

# state_read PATH [default] [branch] — read one jq path from a branch's
# state file. Missing file or missing path both fall back to [default],
# same contract as cfg().
state_read() {
    local path="$1" def="${2:-}" branch="${3:-}"
    local f
    f="$(state_file "$branch" 2>/dev/null)" || {
        printf '%s' "$def"
        return
    }
    [ -f "$f" ] || {
        printf '%s' "$def"
        return
    }
    local v
    v="$(jq -r "$path // empty" "$f" 2>/dev/null)"
    printf '%s' "${v:-$def}"
}

# The local spec: the file of the last push, or .loop/spec.md.
spec_path() {
    state_read '.draft.file' "$LOOP_DIR/spec.md" "${1:-}"
}

# The branch that the PR targets: the bound PR, or the configuration. The
# default branch of the repository is not a safe guess, so it is never used.
base_branch() {
    local base
    base="$(state_read '.prBinding.base' "$(cfg '.gh.base')" "$1")"
    [ -n "$base" ] || die "set gh.base in $_cfg to the branch that PRs target"
    printf '%s\n' "$base"
}

# evidence_at KIND BRANCH HEAD RUN — evidence exists for this commit and approval.
evidence_at() {
    jq -e --arg head "$3" --arg run "$4" '.head == $head and .run == $run' \
        <<<"$(state_read ".evidence_$1" '{}' "$2")" >/dev/null
}

# Merge one field under a kernel lock. Rename the complete file into place so
# readers see either the old state or the new state.
state_set() {
    state_set_json "$1" "$(jq -n --arg value "$2" '$value')" "${3:-}"
}

state_set_json() {
    local path
    path="$(state_file "${3:-}")" || die "no active loop run; run loop start"
    python3 - "$path" "$1" "$2" <<'PYTHON'
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

state_path = Path(sys.argv[1])
field = sys.argv[2]
value = json.loads(sys.argv[3])
with state_path.with_suffix(".lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state[field] = value
    fd, temporary = tempfile.mkstemp(dir=state_path.parent, prefix=".state-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(state, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, state_path)
    finally:
        Path(temporary).unlink(missing_ok=True)
PYTHON
}

# ---------------------------------------------------------------------------
# Retry budget. Each key maps to the commits on which it failed. Another
# failure on the same commit does not count again.
RETRY_SPENT='to_entries[] | select((.value | length) >= (if .key == "CI" then 2 else 3 end)) |
    "\(.key) failed on \(.value | length) commits"'

# Spec versions that may get a design review before the user must decide.
# shellcheck disable=SC2034 # used by loop and status.sh
DESIGN_ROUND_LIMIT=3

record_failure() {
    state_set_json failures "$(jq -c --arg key "$1" --arg head "$2" '.[$key] = ((.[$key] // []) + [$head] | unique)' \
        <<<"$(state_read '.failures' '{}' "$3")")" "$3"
}

clear_failures() {
    state_set_json failures "$(jq -c --arg key "$1" 'del(.[$key])' <<<"$(state_read '.failures' '{}' "$2")")" "$2"
}

require_retry_budget() {
    local spent
    spent="$(jq -r "$RETRY_SPENT" <<<"$(state_read '.failures' '{}' "$1")")"
    [ -z "$spent" ] || die "stop changing code: ${spent//$'\n'/, }. Report the failure, what you tried, and the next hypothesis to the user. If the user agrees to more attempts, run loop allow-retry --note <reason>"
}

# The approval covers the spec, its design review, the sub-issues, and the epic.
approved_spec_hash() {
    local branch="${1:-}" kind file hash
    [ "$(state_read '.approval.approved' false "$branch")" = true ] ||
        die "the plan is not approved. Get human approval, then run: loop approve"
    for kind in review spec; do
        file="$(state_read ".approval.${kind}File" '' "$branch")"
        hash="$(state_read ".approval.${kind}Hash" '' "$branch")"
        [ -n "$hash" ] && [ -f "$file" ] && [ "$(git hash-object --no-filters -- "$file")" = "$hash" ] ||
            die "the approved $kind is missing or changed; run loop approve for the current plan"
    done
    printf '%s\n' "$hash"
}

# approved_spec_snapshot TARGET [branch] — copy the approved spec and print
# its hash. The copy, not the live file, feeds the checks.
approved_spec_snapshot() {
    local target="$1" branch="${2:-}" hash
    hash="$(approved_spec_hash "$branch")" || return 1
    cp -- "$(state_read '.approval.specFile' '' "$branch")" "$target"
    [ "$(git hash-object --no-filters -- "$target")" = "$hash" ] || die "the approved spec changed while it was being read"
    printf '%s\n' "$hash"
}

# verification_guard BASE HEAD [branch] — block changes to verification
# infrastructure and test changes that the approved plan does not declare.
verification_guard() (
    local base="$1" head="$2" branch="${3:-}" snapshot
    snapshot="$(mktemp "${TMPDIR:-/tmp}/loop-guard.XXXXXX")"
    trap 'rm -f -- "$snapshot"' EXIT
    approved_spec_snapshot "$snapshot" "$branch" >/dev/null || exit 1
    python3 "$LOOP_VERIFY" guard --base "$base" --head "$head" --spec "$snapshot"
)

approved_scope() {
    local branch="${1:-}"
    approved_spec_hash "$branch" >/dev/null || return 1
    jq -ce --arg repo "$(gh_repo)" --arg site "$JIRA_SITE" --arg project "$JIRA_PROJECT" '
        select(type == "object" and .repo == $repo and
            (.jira == null or (.jira.site == $site and .jira.project == $project)))
    ' <<<"$(state_read '.approval.scope' '' "$branch")" ||
        die "the approval is for a different GitHub repository or Jira project"
}

approval_id() {
    printf '%s\n' "$1" "$2" | git hash-object --stdin
}

github_body_matches() {
    local data="$1" file="$2" marker="$3"
    jq -e --rawfile approved "$file" --arg marker "$marker" '
        def clean: gsub("\r\n"; "\n") | sub("\n+$"; "");
        (.body // "" | clean) |
        (if $marker == "" then . elif endswith("\n" + $marker)
         then .[0:-($marker | length)] | clean else empty end) == ($approved | clean)
    ' <<<"$data" >/dev/null
}

# check_diagrams FILE — refuse a spec with a diagram that GitHub cannot show.
check_diagrams() {
    python3 "$(dirname "$LOOP_VERIFY")/mermaid.py" "$1" || die "the Mermaid check did not pass; see the error above"
}

# split_spec FILE DIR — write product.md for the issue body, and plan.md for
# the follow-up comment. plan.md is empty when there is no technical spec yet.
split_spec() {
    python3 "$(dirname "$LOOP_VERIFY")/spec-structure.py" --split "$2" <"$1"
}

# plan_comment REPO NUMBER — print the comment that holds the technical plan.
plan_comment() {
    gh api --paginate --slurp "repos/$1/issues/$2/comments" |
        jq -c 'first(.[][] | select((.body // "") | startswith("<!-- loop-plan -->"))) // empty | {id, body}'
}

# issue_shows_spec REPO NUMBER ISSUE FILE MARKER — compare both parts.
issue_shows_spec() (
    parts="$(mktemp -d "${TMPDIR:-/tmp}/loop-parts.XXXXXX")" || exit 1
    trap 'rm -rf -- "$parts"' EXIT
    split_spec "$4" "$parts" && github_body_matches "$3" "$parts/product.md" "$5" || exit 1
    comment="$(plan_comment "$1" "$2")" && [ -n "$comment" ] || exit 1
    github_body_matches "$comment" "$parts/plan.md" ""
)

# product_is_approved PRODUCT-FILE — the user reviewed this product page.
product_is_approved() {
    [ "$(git hash-object --no-filters -- "$1")" = "$(state_read '.product.hash')" ]
}

# Check that the live issue still has the approved title and text.
approved_parent() {
    local scope="$1" branch="${2:-}" data="${3:-}" number operation
    number="$(jq -er '.issue' <<<"$scope")" || return 1
    if [ -z "$data" ]; then
        data="$(gh issue view "$number" --repo "$(jq -er .repo <<<"$scope")" --json number,title,body)" || return 1
    fi
    [ "$(jq -er '.title' <<<"$data")" = "$(jq -er '.title' <<<"$scope")" ] ||
        die "the title of issue #$number differs from the approved title"
    operation="$(state_read '.draft.operation' '' "$branch")"
    issue_shows_spec "$(jq -er .repo <<<"$scope")" "$number" "$data" "$(state_read '.approval.specFile' '' "$branch")" \
        "${operation:+<!-- loop-operation:$operation -->}" ||
        die "the text or plan comment of issue #$number differs from the approved plan"
    printf '%s\n' "$number"
}

# The key that starts the branch name: the Jira key, or the issue number.
work_key() {
    local key
    key="$(state_read '.jira' '' "$1")"
    [ -n "$key" ] || key="$(state_read '.issue' '' "$1")"
    [ -n "$key" ] || die "no issue is recorded for $1; run loop draft push first"
    printf '%s\n' "${key#\#}"
}

branch_matches() {
    case "$1" in
        "$2" | "$2"-* | "$2"/*) return 0 ;;
        *) return 1 ;;
    esac
}

# Only a Jira key belongs in the PR title. GitHub links the issue itself.
title_matches() {
    [[ ! "$2" =~ ^[0-9]+$ ]] || return 0
    case "$1" in
        "$2" | "$2 "* | "$2:"*) return 0 ;;
        *) return 1 ;;
    esac
}

pr_names_match() {
    local branch="$1" key="$2" pr_data="$3" title
    branch_matches "$branch" "$key" || return 1
    jq -e --arg branch "$branch" '.headRefName == $branch' <<<"$pr_data" >/dev/null || return 1
    title="$(jq -er '.title' <<<"$pr_data")" || return 1
    title_matches "$title" "$key"
}

github_issue_url() {
    printf 'https://github.com/%s/issues/%s\n' "$1" "$2"
}

jira_issue_snapshot() {
    local key="$1"
    [[ "$key" =~ ^[A-Z][A-Z0-9_]*-[0-9]+$ ]] || die "invalid Jira issue key: $key"
    jira_request GET "/issue/$key?fields=summary,status"
}

# Update Jira after a GitHub change. Jira never blocks the run.
follow_github() {
    [ -z "$(state_read '.jira' '' "$1")" ] || "$HERE/sync.sh" jira >/dev/null ||
        warn "Jira is behind GitHub; run loop sync jira later"
}

run_identity() {
    local branch="$1" scope hash issue
    scope="$(approved_scope "$branch")" || return 1
    hash="$(approved_spec_hash "$branch")" || return 1
    issue="$(approved_parent "$scope" "$branch")" || return 1
    [ "$(state_read '.published' '' "$branch")" = "$(approval_id "$scope" "$hash")" ] ||
        die "the approved plan is not published; run loop publish"
    run_fingerprint "$branch" "$scope" "$hash" "$issue" "$(work_key "$branch")"
}

run_fingerprint() {
    local id
    id="$(branch_run "$1")" || return 1
    shift
    printf '%s\n' "$id" "$@" | git hash-object --stdin
}

pr_closes_issue() {
    local repo="$1" issue="$2" data="$3"
    jq -e --arg repo "$repo" --arg number "$issue" --arg url "$(github_issue_url "$repo" "$issue")" '
        any(.closingIssuesReferences[]?;
            .url == $url or ((.number | tostring) == $number and
                ((.repository.owner.login // "") + "/" + (.repository.name // "")) == $repo))
    ' <<<"$data" >/dev/null
}

pr_snapshot() {
    local fields=number,state,url,headRefOid,headRefName,headRepository,headRepositoryOwner,baseRefName,baseRefOid,title,closingIssuesReferences,isDraft,mergeable,mergeStateStatus,reviewDecision,statusCheckRollup
    gh pr view "$2" --repo "$1" --json "$fields"
}

pr_binding_matches() {
    local binding="$1" branch="$2" ticket="$3" data="$4"
    pr_names_match "$branch" "$ticket" "$data" || return 1
    jq -e --argjson binding "$binding" '
        (.number | tostring) == $binding.number and .baseRefName == $binding.base and
        (.headRepository.nameWithOwner //
            ((.headRepositoryOwner.login // .headRepository.owner.login // "") + "/" + (.headRepository.name // ""))) == $binding.headRepo
    ' <<<"$data" >/dev/null || return 1
    case "$(jq -r '.mode' <<<"$binding")" in
        partial) return 0 ;;
        full) pr_closes_issue "$(jq -r '.repo' <<<"$binding")" "$(jq -r '.issue' <<<"$binding")" "$data" ;;
        *) return 1 ;;
    esac
}

require_pr_binding() {
    local branch="$1" run="$2" binding
    binding="$(state_read '.prBinding' '' "$branch")"
    [ -n "$binding" ] || die "bind the pull request with loop bind-pr first"
    jq -ce --arg run "$run" 'select(.run == $run)' <<<"$binding" ||
        die "the PR binding is stale; bind the pull request for the current approval"
}

verify_git_history() {
    local replacements grafts
    [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = false ] || {
        warn "cannot verify Git history in a shallow repository; unshallow it first"
        return 1
    }
    [ -z "${GIT_REPLACE_REF_BASE:-}" ] || {
        warn "cannot verify Git history with a custom replacement ref namespace"
        return 1
    }
    replacements="$(git for-each-ref --format='%(refname)' refs/replace)" || return 1
    [ -z "$replacements" ] || {
        warn "cannot verify Git history with replacement refs"
        return 1
    }
    grafts="${GIT_GRAFT_FILE:-$(git rev-parse --git-path info/grafts)}"
    [ ! -s "$grafts" ] || {
        warn "cannot verify Git history with legacy grafts"
        return 1
    }
}

pr_merge_base() {
    local head="$1" data="$2" base
    verify_git_history || return 1
    base="$(jq -er '.baseRefOid | select(type == "string" and test("^([a-f0-9]{40}|[a-f0-9]{64})$"))' <<<"$data")" || return 1
    git merge-base "$head" "$base" 2>/dev/null || {
        warn "cannot calculate the PR merge base; fetch the current base and head commits"
        return 1
    }
}

# The evidence chain: verify passed on HEAD for the approved spec, every
# deliberate break was proven against that verify record, and a fresh review
# covered HEAD from the PR merge base.
evidence_identity() {
    local branch="$1" head="$2" run="$3" base="$4" kind record file hash reviewed_base spec_hash verify_sha="" breaks_sha=""
    spec_hash="$(approved_spec_hash "$branch")" || return 1
    for kind in verify breaks review; do
        record="$(state_read ".evidence_$kind" '' "$branch")"
        file="$(jq -er --arg head "$head" --arg run "$run" 'select(.head == $head and .run == $run) | .file' <<<"$record")" ||
            case "$kind" in
                verify) die "run loop verify for commit $head and the current approval" ;;
                breaks) die "run loop prove-fail for commit $head and the current approval" ;;
                *) die "run loop review for commit $head and the current approval" ;;
            esac
        [ -n "$file" ] && [ -f "$file" ] || die "the $kind evidence file is missing"
        hash="$(git hash-object --no-filters -- "$file")" || return 1
        [ "$hash" = "$(jq -er '.sha' <<<"$record")" ] || die "the $kind evidence file changed; record it again"
        case "$kind" in
            verify)
                jq -e --arg head "$head" --arg spec "$spec_hash" '.status == "pass" and .head == $head and .specHash == $spec' \
                    "$file" >/dev/null || die "the verify evidence does not pass for HEAD and the approved spec; run loop verify"
                verify_sha="$hash" ;;
            breaks)
                jq -e --arg head "$head" --arg spec "$spec_hash" --arg verify "$verify_sha" '
                    .status == "pass" and .head == $head and .specHash == $spec and .verifySha == $verify
                ' "$file" >/dev/null || die "the deliberate breaks were not proven against the current verify evidence; run loop prove-fail"
                breaks_sha="$hash" ;;
            review)
                jq -e --arg head "$head" --arg spec "$spec_hash" '
                    .kind == "review" and .status == "pass" and .head == $head and .specHash == $spec
                ' "$file" >/dev/null || die "the code review does not pass for HEAD and the approved spec; run loop review"
                reviewed_base="$(jq -r '.base // empty' "$file")"
                [ "$reviewed_base" = "$base" ] ||
                    die "the reviewed base differs from the PR merge base; run loop review --base $base"
                [ "$(jq -r '.breaksSha // empty' "$file")" = "$breaks_sha" ] ||
                    die "the code review did not cover the current deliberate breaks; run loop review again" ;;
        esac
        printf '%s:%s\n' "$kind" "$hash"
    done
}

# require CMD... — assert each command exists.
require() { for c in "$@"; do command -v "$c" >/dev/null 2>&1 || die "missing required tool: $c"; done; }

# require_config — die unless setup has run. Jira is optional.
require_config() {
    [ -n "${LOOP_DIR:-}" ] && [ ! -L "$LOOP_DIR" ] && [ -f "$_cfg" ] ||
        die "no worktree-local .loop/config.json found; run loop setup"
}

require_jira_config() {
    [ -n "${JIRA_PROJECT:-}" ] || die "this repository has no Jira mapping in $_cfg"
}

require curl jq gh
