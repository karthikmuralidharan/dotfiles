#!/usr/bin/env bash
# Show the current run. A recorded pass is history until live checks agree.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$HERE/lib/common.sh"
# shellcheck source=lib/readiness.sh
source "$HERE/lib/readiness.sh"
require_config

branch="${1:-$(git branch --show-current)}"
echo "===== loop where (branch: $branch) ====="
if ! state_file "$branch" >/dev/null; then
    echo "No active loop run. Use loop start to begin."
    exit 0
fi
echo "run: $(branch_run "$branch")"
repo="$(gh_repo)"
drift=0

hash=""
scope=""
current_run=""
product_at="$(state_read '.product.at' '' "$branch")"
echo "product page: ${product_at:+reviewed at }${product_at:-not reviewed}"
if [ "$(state_read '.approval.approved' false "$branch")" != true ]; then
    echo "plan: not approved"
elif scope="$(approved_scope "$branch" 2>/dev/null)"; then
    hash="$(approved_spec_hash "$branch")"
    note="$(state_read '.approval.note' '' "$branch")"
    echo "plan: APPROVED at $(state_read '.approval.at' '' "$branch")${note:+ ($note)}"
    echo "approved spec: $(state_read '.approval.specFile' '' "$branch") ($hash)"
    if [ "$(state_read '.published' '' "$branch")" = "$(approval_id "$scope" "$hash")" ]; then
        current_run="$(run_fingerprint "$branch" "$scope" "$hash" "$(jq -r '.issue' <<<"$scope")" "$(work_key "$branch")")"
    else
        echo "publish: PENDING -- run loop publish"
    fi
else
    echo "plan: STALE -- the approved spec, review, repository, or Jira project changed"
    drift=1
fi
rounds="$(jq 'length' <<<"$(state_read '.designRounds' '[]' "$branch")")"
[ "$rounds" -eq 0 ] || echo "design review rounds: $rounds of $DESIGN_ROUND_LIMIT used"
spent="$(jq -r "$RETRY_SPENT" <<<"$(state_read '.failures' '{}' "$branch")")"
[ -z "$spent" ] || echo "retries: STOPPED -- ${spent//$'\n'/, }; the user must allow more attempts"

issue="$(state_read '.issue' '' "$branch")"
jira="$(state_read '.jira' '' "$branch")"
if [ -z "$issue" ]; then
    echo "issue: not tracked"
elif ! github="$(gh issue view "${issue#\#}" --repo "$repo" --json number,state,title,body 2>/dev/null)"; then
    echo "issue: $issue -- UNAVAILABLE: could not read from GitHub"
    drift=1
elif [ -n "$scope" ] && ! approved_parent "$scope" "$branch" "$github" >/dev/null 2>&1; then
    echo "issue: $issue -- DRIFT: approved issue title or body differs"
    drift=1
else
    echo "issue: $issue ($(jq -r '.state' <<<"$github")) -- $(jq -r '.title' <<<"$github")"
fi
# Jira follows GitHub, so a Jira problem is a warning and not drift.
if [ -z "$jira" ]; then
    echo "jira: none"
elif ! jira_data="$(jira_issue_snapshot "$jira" 2>/dev/null)"; then
    echo "jira: $jira -- WARN: could not read Jira"
else
    echo "jira: $jira ($(jq -r '.fields.status.name // "unknown"' <<<"$jira_data")); run loop sync jira --dry-run to compare"
fi

binding="$(state_read '.prBinding' '' "$branch")"
live_pr=""
[ "$drift" -eq 0 ] || current_run=""
if [ -z "$binding" ]; then
    echo "pr: not bound"
elif [ -z "$current_run" ] || [ "$(jq -r '.run' <<<"$binding")" != "$current_run" ]; then
    echo "pr: STALE -- bind the PR for the current approval"
    drift=1
else
    recorded_pr="$(jq -er '.number' <<<"$binding")"
    if ! live_pr="$(pr_snapshot "$repo" "$recorded_pr" 2>/dev/null)"; then
        echo "pr: #$recorded_pr -- UNAVAILABLE: could not read from GitHub"
        live_pr=""
        drift=1
    elif ! pr_binding_matches "$binding" "$branch" "$(work_key "$branch")" "$live_pr"; then
        echo "pr: #$recorded_pr -- DRIFT: current repository, base, branch, or issue differs from the binding"
        drift=1
    else
        echo "pr: #$recorded_pr ($(jq -r '.state' <<<"$live_pr")) $(jq -r '.url' <<<"$live_pr")"
    fi
fi

policy="$(state_read '.shipPass' '' "$branch")"
if [ -z "$policy" ]; then
    echo "ship-gate: no recorded pass"
else
    last_pass="$(jq -r '.head // empty' <<<"$policy")"
    echo "ship-gate: last passed at $last_pass"
    if [ "$drift" -ne 0 ] || [ -z "$binding" ] || [ -z "$live_pr" ] ||
        [ "$(jq -r '.run // empty' <<<"$policy")" != "$current_run" ] ||
        ! jq -e --argjson binding "$binding" '.binding == $binding' <<<"$policy" >/dev/null; then
        echo "ship-gate: DRIFT -- approval, ticket, or PR binding differs from the recorded pass"
        drift=1
    elif [ "$(jq -r '.state' <<<"$live_pr")" = MERGED ]; then
        echo "ship-gate: PR merged"
    elif pr_ready_now "$branch" "$(work_key "$branch")" "$binding" "$policy" "$live_pr"; then
        echo "ship-gate: ready at $last_pass (live GitHub policy and recorded evidence checked)"
    else
        echo "ship-gate: DRIFT -- live checks or commit evidence differ from the recorded pass"
        drift=1
    fi
fi

exit "$drift"
