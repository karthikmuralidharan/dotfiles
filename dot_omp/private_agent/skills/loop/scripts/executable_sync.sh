#!/usr/bin/env bash
# Keep the GitHub issue as the working document, and mirror it to Jira.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$HERE/lib/common.sh"
require_config
[ "${BASH_VERSINFO[0]}" -ge 4 ] || die "sync requires Bash 4 or later"

sub="${1:-}"
shift || true
case "$sub" in
    draft-push | draft-pull | publish | jira | bind-pr | clear-unconfirmed)
        if [ -z "${LOOP_WRITE_LOCK:-}" ]; then
            exec python3 "$HERE/lib/with-lock.py" "$HERE/sync.sh" "$sub" "$@"
        fi ;;
    draft-comments | list-subissues | verify) ;;
    *) die "unknown sync subcommand: $sub" ;;
esac

GH_REPO="$(gh_repo)"
declare -A ARGS
while [ "$#" -gt 0 ]; do
    case "$1" in
        --dry-run) ARGS[dry-run]=1; shift ;;
        --*) [ "$#" -ge 2 ] || die "missing value for $1"; ARGS["${1#--}"]="$2"; shift 2 ;;
        *) die "unexpected argument: $1" ;;
    esac
done

draft_copy=""
parts="$(mktemp -d "${TMPDIR:-/tmp}/loop-parts.XXXXXX")"
trap 'rm -rf -- "$parts"; [ -z "$draft_copy" ] || rm -f "$draft_copy"' EXIT

github_issue() {
    [[ "$1" =~ ^[1-9][0-9]*$ ]] || die "invalid GitHub issue number: $1"
    gh issue view "$1" --repo "$GH_REPO" --json title,body,number
}

child_issues() {
    [[ "$1" =~ ^[1-9][0-9]*$ ]] || die "invalid GitHub parent issue number: $1"
    gh api --paginate --slurp "repos/$GH_REPO/issues/$1/sub_issues" |
        jq -ec '[.[][] | {number, title, state: (.state | ascii_upcase)}]'
}

tracked_issue() {
    local number
    number="$(state_read '.issue')"
    printf '%s' "${number#\#}"
}

operation_id() {
    printf '%s\n' "$GH_REPO" "$@" | git hash-object --stdin
}

# Persist intent before a request. After a transport failure, a retry may
# reconcile an existing remote record but must not send a second create.
begin_create() {
    local journal="$LOOP_WRITE_LOCK/op-$1"
    [ ! -e "$journal" ] ||
        die "create $1 is unresolved; inspect the remote system before retrying"
    printf 'pending\n' >"$journal"
}

record_created() {
    local journal="$LOOP_WRITE_LOCK/op-$1"
    printf '%s\n' "$2" >"$journal.tmp"
    mv "$journal.tmp" "$journal"
}

known_create() {
    local journal="$LOOP_WRITE_LOCK/op-$1"
    [ -f "$journal" ] || return 0
    grep -vFx pending "$journal" || true
}

find_github_create() {
    gh api --paginate --slurp -X GET "repos/$GH_REPO/issues" -f state=all -f per_page=100 |
        jq -r --arg marker "<!-- loop-operation:$1 -->" '
            [.[][] | select(.pull_request == null) |
                select(((.body // "") | split("\n") | index($marker)) != null) | .number] |
            if length > 1 then error("multiple issues match the operation") else .[0] // empty end
        '
}

create_github_issue() {
    local id="$1" title="$2" file="$3" number url
    begin_create "$id"
    url="$(gh issue create --repo "$GH_REPO" --title "$title" --body-file "$file")"
    number="${url##*/}"
    [[ "$number" =~ ^[1-9][0-9]*$ ]] || die "GitHub did not return an issue number for $id"
    record_created "$id" "$number"
    printf '%s\n' "$number"
}

# The label only shows readers that the plan is not approved yet.
set_draft_label() {
    if [ "$2" = on ]; then
        gh label create loop:draft --repo "$GH_REPO" --description "The plan is not approved yet" --force >/dev/null &&
            gh issue edit "$1" --repo "$GH_REPO" --add-label loop:draft >/dev/null
    else
        gh issue edit "$1" --repo "$GH_REPO" --remove-label loop:draft >/dev/null
    fi || warn "could not change the loop:draft label on #$1"
}

draft_hash() {
    jq -ce '[.title, (.body // "")]' <<<"$1" | git hash-object --stdin
}

plan_hash() {
    [ -z "$1" ] || jq -j '.body | gsub("\r\n"; "\n") | sub("\n+$"; "")' <<<"$1" | git hash-object --stdin
}

# An empty file hash means that GitHub does not have the whole file.
record_draft() { # file operation live-issue plan-comment file-hash
    state_set_json draft "$(jq -n --arg file "$1" --arg operation "$2" --arg hash "$(draft_hash "$3")" \
        --arg planHash "$(plan_hash "$4")" --arg fileHash "$5" \
        '{file:$file, operation:$operation, hash:$hash, planHash:$planHash, fileHash:$fileHash}')"
}

# Keep the technical plan in one comment, and edit that comment in place.
push_plan() {
    local number="$1" comment="$2"
    if [ -z "$comment" ]; then
        # A repeat after a lost response finds this comment by its first line.
        gh api -X POST "repos/$GH_REPO/issues/$number/comments" -f body="$(cat "$parts/plan.md")" >/dev/null
    elif ! github_body_matches "$comment" "$parts/plan.md" ""; then
        if [ "$(plan_hash "$comment")" != "$(state_read '.draft.planHash')" ]; then
            diff -u --label "plan comment on #$number" --label "local plan" <(jq -r '.body' <<<"$comment") "$parts/plan.md" >&2 || true
            die "the plan comment on #$number changed on GitHub since the last sync; run loop draft pull --body-file <new file> and merge the edit"
        fi
        gh api -X PATCH "repos/$GH_REPO/issues/comments/$(jq -r '.id' <<<"$comment")" -f body="$(cat "$parts/plan.md")" >/dev/null
    fi
}

draft_path() {
    local file="${ARGS[body-file]:-$(spec_path)}"
    [ -d "$(dirname "$file")" ] || die "folder not found: $(dirname "$file")"
    printf '%s/%s\n' "$(cd "$(dirname "$file")" && pwd)" "$(basename "$file")"
}

# Create the issue from the first draft, then push each later version to it.
# The body holds the product page. The technical plan follows in one comment,
# after the user has approved the product page.
cmd_draft_push() {
    local file title number operation marker="" live comment file_hash=""
    file="$(draft_path)"
    [ -s "$file" ] || die "draft file not found or empty: $file"
    check_diagrams "$file"
    state_file >/dev/null || start_run >/dev/null
    title="${ARGS[title]:-}"
    number="$(tracked_issue)"
    draft_copy="$(mktemp "${TMPDIR:-/tmp}/loop-draft.XXXXXX")"
    split_spec "$file" "$parts"
    cat -- "$parts/product.md" >"$draft_copy"
    if [ -z "$number" ]; then
        [ -n "$title" ] || die "a new issue needs --title; to adopt an issue, run loop draft pull --gh <number>"
        operation="$(operation_id draft "$(branch_run "$(git branch --show-current)")")"
        marker="<!-- loop-operation:$operation -->"
        printf '\n\n%s\n' "$marker" >>"$draft_copy"
        number="$(known_create "$operation")"
        [ -n "$number" ] || number="$(find_github_create "$operation")"
        [ -n "$number" ] || number="$(create_github_issue "$operation" "$title" "$draft_copy")"
        record_created "$operation" "$number"
        live="$(github_issue "$number")"
        state_set issue "#$number"
        record_draft "$file" "$operation" "$live" "" ""
        set_draft_label "$number" on
    else
        operation="$(state_read '.draft.operation')"
        if [ -n "$operation" ]; then
            marker="<!-- loop-operation:$operation -->"
            printf '\n\n%s\n' "$marker" >>"$draft_copy"
        fi
        live="$(github_issue "$number")"
    fi
    [ -n "$title" ] || title="$(jq -er '.title' <<<"$live")"
    if ! draft_is_live "$live" "$title" "$parts/product.md" "$marker"; then
        if [ "$(draft_hash "$live")" != "$(state_read '.draft.hash')" ]; then
            diff -u --label "GitHub #$number" --label "$file" <(jq -r '.body // ""' <<<"$live") "$draft_copy" >&2 || true
            die "issue #$number changed on GitHub since the last sync; run loop draft pull --body-file <new file> and merge the edit"
        fi
        gh issue edit "$number" --repo "$GH_REPO" --title "$title" --body-file "$draft_copy" >/dev/null
        live="$(github_issue "$number")"
        draft_is_live "$live" "$title" "$parts/product.md" "$marker" || die "issue #$number changed during the push; pull it and try again"
    fi
    comment="$(plan_comment "$GH_REPO" "$number")"
    if [ ! -s "$parts/plan.md" ]; then
        [ -n "$comment" ] || file_hash="$(git hash-object --no-filters -- "$file")"
    elif product_is_approved "$parts/product.md"; then
        push_plan "$number" "$comment"
        comment="$(plan_comment "$GH_REPO" "$number")"
        file_hash="$(git hash-object --no-filters -- "$file")"
    else
        warn "only the product page is on #$number; the technical plan waits until the user reviews that page and you run loop approve-product"
    fi
    record_draft "$file" "$operation" "$live" "$comment" "$file_hash"
    printf '#%s\n' "$number"
}

draft_is_live() {
    [ "$(jq -er '.title' <<<"$1")" = "$2" ] && github_body_matches "$1" "$3" "$4"
}

# Read the issue and its plan comment into a file. This also adopts an issue.
cmd_draft_pull() {
    local file number tracked live operation comment
    file="$(draft_path)"
    state_file >/dev/null || start_run >/dev/null
    tracked="$(tracked_issue)"
    number="${ARGS[gh]:-$tracked}"
    number="${number#\#}"
    [ -n "$number" ] || die "give the issue with --gh <number>"
    [ -z "$tracked" ] || [ "$tracked" = "$number" ] || die "this branch already tracks #$tracked"
    if [ -e "$file" ]; then
        [ "$(git hash-object --no-filters -- "$file")" = "$(state_read '.draft.fileHash')" ] ||
            die "$file has changes that are not on GitHub; pull into a new file and merge"
    fi
    live="$(github_issue "$number")"
    operation="$(jq -r '(.body // "") | gsub("\r\n"; "\n") |
        (capture("\n<!-- loop-operation:(?<id>[a-f0-9]+) -->\n*$") | .id) // ""' <<<"$live")"
    jq -j '(.body // "") | gsub("\r\n"; "\n") | sub("\n*<!-- loop-operation:[a-f0-9]+ -->\n*$"; "") | sub("\n*$"; "\n")' \
        <<<"$live" >"$file"
    comment="$(plan_comment "$GH_REPO" "$number")"
    [ -z "$comment" ] || { printf '\n'; jq -j '.body | gsub("\r\n"; "\n") | sub("^[^\n]*\n"; "") | sub("\n*$"; "\n")' <<<"$comment"; } >>"$file"
    state_set issue "#$number"
    record_draft "$file" "$operation" "$live" "$comment" "$(git hash-object --no-filters -- "$file")"
    printf '#%s\n' "$number"
}

cmd_draft_comments() {
    local number="${ARGS[gh]:-$(tracked_issue)}"
    number="${number#\#}"
    [[ "$number" =~ ^[1-9][0-9]*$ ]] || die "no issue is tracked; give it with --gh <number>"
    gh api --paginate --slurp "repos/$GH_REPO/issues/$number/comments" | jq '
        [.[][] | select((.body // "") | test("<!-- loop-|^JIRA: ") | not) |
            {author:.user.login, at:.created_at, url:.html_url, body}]'
}

validate_child_identity() {
    local parent="$1" number="$2" title="$3" approved_id="$4" data marker
    data="$(github_issue "$number")"
    [ "$(jq -er '.title' <<<"$data")" = "$title" ] || die "issue #$number does not have the approved title: $title"
    if [ -n "$approved_id" ]; then
        [ "$number" = "$approved_id" ] || die "issue #$number is not the approved existing child #$approved_id"
    else
        marker="<!-- loop-operation:$(operation_id child "$parent" "$title") -->"
        jq -e --arg marker "$marker" '((.body // "") | split("\n") | index($marker)) != null' \
            <<<"$data" >/dev/null || die "issue #$number is not the result of the approved child create"
    fi
}

add_subissue() {
    local parent="$1" title="$2" approved_id="$3" number attached id pid cid
    id="$(operation_id child "$parent" "$title")"
    attached="$(child_issues "$parent" | jq -r --arg title "$title" '
        [.[] | select(.title == $title) | .number] |
        if length > 1 then error("multiple children have the approved title") else .[0] // empty end
    ')"
    number="$approved_id"
    [ -n "$number" ] || number="$(known_create "$id")"
    [ -n "$number" ] || number="$(find_github_create "$id")"
    if [ -n "$attached" ]; then
        [ -z "$number" ] || [ "$number" = "$attached" ] || die "a different issue with this title is already attached: $title"
        number="$attached"
    fi
    if [ -z "$number" ]; then
        draft_copy="$(mktemp "${TMPDIR:-/tmp}/loop-child.XXXXXX")"
        printf '<!-- loop-operation:%s -->\n' "$id" >"$draft_copy"
        number="$(create_github_issue "$id" "$title" "$draft_copy")"
        rm -f "$draft_copy"
    fi
    validate_child_identity "$parent" "$number" "$title" "$approved_id"
    [ -n "$approved_id" ] || record_created "$id" "$number"
    if [ -z "$attached" ]; then
        pid="$(gh api "repos/$GH_REPO/issues/$parent" -q .node_id)"
        cid="$(gh api "repos/$GH_REPO/issues/$number" -q .node_id)"
        gh api graphql -f query='mutation($p:ID!,$c:ID!){addSubIssue(input:{issueId:$p,subIssueId:$c}){issue{number}}}' \
            -f p="$pid" -f c="$cid" >/dev/null
    fi
    log "sub-issue #$number: $title"
}

# Compare GitHub with Jira and correct Jira. Prints the Jira key of the issue.
reconcile_jira() {
    require_jira_config
    local -a args=(--config "$_cfg" --journal "$LOOP_WRITE_LOCK" --gh "$1")
    [ -z "$2" ] || args+=(--epic "$2")
    [ -z "${ARGS[dry-run]:-}" ] || args+=(--dry-run)
    python3 "$HERE/lib/jira_sync.py" "${args[@]}"
}

# Create everything that the approval covers. A repeat completes what is missing.
cmd_publish() {
    local scope spec_hash number title child key epic
    local -a children
    scope="$(approved_scope)"
    spec_hash="$(approved_spec_hash)"
    number="$(approved_parent "$scope")"
    mapfile -t children < <(jq -c '.subissues[]' <<<"$scope")
    for child in "${children[@]}"; do
        title="$(jq -r '.title' <<<"$child")"
        add_subissue "$number" "$title" "$(jq -r '.issue // empty' <<<"$child")"
    done
    epic="$(jq -r '.jira.epic // empty' <<<"$scope")"
    if [ -n "$epic" ]; then
        key="$(reconcile_jira "$number" "$epic")" || die "Jira is not complete; fix the cause and run loop publish again"
        state_set jira "$key"
    else
        state_set_json jira null
    fi
    set_draft_label "$number" off
    state_set published "$(approval_id "$scope" "$spec_hash")"
    log "published #$number${key:+ and $key}"
}

cmd_jira() {
    local number="${ARGS[gh]:-$(tracked_issue)}"
    number="${number#\#}"
    [[ "$number" =~ ^[1-9][0-9]*$ ]] || die "no issue is tracked; give it with --gh <number>"
    reconcile_jira "$number" "${ARGS[epic]:-}"
}

cmd_bind_pr() {
    local pr="${ARGS[pr]:?--pr required}" base="${ARGS[base]:?--base required}"
    local head_repo="${ARGS[head-repo]:-$GH_REPO}" mode="${ARGS[mode]:-full}"
    local branch run issue key data binding old old_state
    [[ "$pr" =~ ^[1-9][0-9]*$ ]] || die "use the numeric PR number"
    [[ "$head_repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "use owner/repo for --head-repo"
    git check-ref-format "refs/heads/$base" || die "invalid base branch"
    case "$mode" in full | partial) ;; *) die "use full or partial for --mode" ;; esac
    branch="$(git branch --show-current)"
    run="$(run_identity "$branch")"
    issue="$(tracked_issue)"
    key="$(work_key "$branch")"
    data="$(pr_snapshot "$GH_REPO" "$pr")"
    binding="$(jq -nc --arg repo "$GH_REPO" --arg headRepo "$head_repo" --arg number "$pr" --arg base "$base" \
        --arg mode "$mode" --arg issue "$issue" --arg run "$run" '{repo:$repo, headRepo:$headRepo, number:$number,
        base:$base, mode:$mode, issue:$issue, run:$run}')"
    pr_binding_matches "$binding" "$branch" "$key" "$data" ||
        die "the PR does not match the intended branch, repository, base, and issue scope"
    jq -e --arg head "$(git rev-parse HEAD)" '.state == "OPEN" and .headRefOid == $head' \
        <<<"$data" >/dev/null || die "bind an open PR for the current local commit"
    old="$(state_read '.prBinding' '' "$branch")"
    if [ -n "$old" ] && [ "$(jq -r '.number' <<<"$old")" != "$pr" ]; then
        old_state="$(pr_snapshot "$GH_REPO" "$(jq -r '.number' <<<"$old")" | jq -er '.state')"
        if [ "$old_state" != CLOSED ] && { [ "$old_state" != MERGED ] || [ "$(jq -r '.mode' <<<"$old")" != partial ]; }; then
            die "the run already tracks a PR; start a new run or close the previous PR first"
        fi
    elif [ -n "$old" ]; then
        jq -e --argjson new "$binding" 'del(.run) == ($new | del(.run))' <<<"$old" >/dev/null ||
            die "this PR is bound to a different repository, base, mode, or issue"
    fi
    state_set_json prBinding "$binding" "$branch"
    state_set pr "$pr" "$branch"
    log "bound PR #$pr to GitHub issue #$issue ($mode)"
    follow_github "$branch"
}

case "$sub" in
    draft-push) cmd_draft_push ;;
    draft-pull) cmd_draft_pull ;;
    draft-comments) cmd_draft_comments ;;
    publish) cmd_publish ;;
    jira) cmd_jira ;;
    bind-pr) cmd_bind_pr ;;
    verify) require_jira_config; jira_verify ;;
    list-subissues)
        parent="${ARGS[parent]:-$(tracked_issue)}"
        child_issues "${parent#\#}" ;;
    clear-unconfirmed)
        id="${ARGS[operation]:?--operation required}"
        [[ "$id" =~ ^[a-f0-9]{40,64}$ ]] || die "invalid operation ID"
        journal="$LOOP_WRITE_LOCK/op-$id"
        [ -f "$journal" ] && [ "$(cat "$journal")" = pending ] || die "operation is not pending"
        rm "$journal"
        log "cleared pending create $id" ;;
esac
