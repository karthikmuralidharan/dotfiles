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

# Name one next step and the one reference that explains it.
step() {
    echo "next: $1"
    echo "read: ${HERE%/scripts}/references/$2"
}

next_step() {
    local head spec parts product_ok=false has_plan=false review
    head="$(git rev-parse "refs/heads/$branch")"
    if [ -n "$spent" ]; then
        step "stop changing code; report the failures to the user and wait for a decision" implement.md
    elif [ -n "$live_pr" ] && [ "$(jq -r '.state' <<<"$live_pr")" = MERGED ]; then
        if [ "$(jq -r '.mode' <<<"$binding")" = partial ]; then
            step "the PR is merged and the issue is still open; if the plan is complete, ask the user to close the issue, then run loop sync jira" pr.md
        else
            step "the PR is merged; run loop sync jira if the task has a ticket, then report the result" jira.md
        fi
    elif [ -z "$scope" ]; then
        spec="$(spec_path "$branch")"
        if [ -z "$issue" ] || [ ! -s "$spec" ]; then
            step "write the product page in $spec, then run loop draft push --title <title>" product-spec.md
            return
        fi
        parts="$(mktemp -d "${TMPDIR:-/tmp}/loop-where.XXXXXX")"
        split_spec "$spec" "$parts"
        ! product_is_approved "$parts/product.md" || product_ok=true
        [ ! -s "$parts/plan.md" ] || has_plan=true
        rm -rf -- "$parts"
        review="$(state_read '.designReview' '{}' "$branch")"
        if [ "$product_ok" = false ]; then
            step "run loop draft push, and ask the user to review the product page on the issue; after the approval, run loop approve-product" draft.md
        elif [ "$has_plan" = false ]; then
            step "settle the technical decisions with the user, then write the technical spec and the plan in $spec" decisions.md
        elif [ "$(jq -r '.hash // empty' <<<"$review")" != "$(git hash-object --no-filters -- "$spec")" ]; then
            step "finish the spec, then run loop design-review" design-review.md
        elif jq -e '.file' <<<"$review" >/dev/null; then
            step "run loop draft push, and ask the user to approve the plan, sub-issues, and epic; after the approval, run loop approve" approve.md
        elif [ -f "$(jq -r '.out' <<<"$review")/review.json" ]; then
            step "fix all findings of the design review together, then run loop design-review again" design-review.md
        else
            step "give the design review request to a fresh subagent, then run loop record-design-review <agent id>" design-review.md
        fi
    elif [ "$published" = false ]; then
        step "run loop publish" approve.md
    elif [ "$issue_drift" -ne 0 ]; then
        step "resolve the DRIFT or UNAVAILABLE lines above before other work" draft.md
    elif ! evidence_at verify "$branch" "$head" "$run"; then
        step "implement the plan, update its docs, and commit, then run loop verify" implement.md
    elif ! evidence_at breaks "$branch" "$head" "$run"; then
        step "save a break for each criterion with loop add-break, then run loop prove-fail" breaks.md
    elif ! evidence_at review "$branch" "$head" "$run"; then
        step "run loop review, and give the request to a fresh subagent; then run loop record-review <agent id>" code-review.md
    elif [ -z "$binding" ] || [ "$(jq -r '.run' <<<"$binding")" != "$run" ]; then
        step "run loop open-pr" pr.md
    elif [ "$ready" = true ]; then
        step "report that the PR is ready; merge only if the user asked for it" pr.md
    else
        step "push the branch, then run loop ship-gate" pr.md
    fi
}

echo "===== loop where (branch: $branch) ====="
if ! state_file "$branch" >/dev/null; then
    echo "No active loop run."
    step "run loop start" setup.md
    exit 0
fi
echo "run: $(branch_run "$branch")"
repo="$(gh_repo)"
drift=0

hash=""
scope=""
current_run=""
published=false
ready=false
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
        published=true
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
run="$current_run"
issue_drift="$drift"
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
        ready=true
    else
        echo "ship-gate: DRIFT -- live checks or commit evidence differ from the recorded pass"
        drift=1
    fi
fi

# The product review and the local spec belong to the checked out branch.
[ "$branch" != "$(git branch --show-current)" ] || next_step
exit "$drift"
