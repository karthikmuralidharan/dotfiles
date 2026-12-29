#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$HERE/lib/common.sh"
# shellcheck source=lib/readiness.sh
source "$HERE/lib/readiness.sh"
require_config

no_ci=false
required_checks='[]'
while [ "$#" -gt 0 ]; do
    case "$1" in
        --no-ci)
            no_ci=true
            shift
            ;;
        --required-check)
            required_checks="$(jq -c --arg name "${2:?--required-check needs a name}" '. + [$name]' <<<"$required_checks")"
            shift 2
            ;;
        *) die "usage: loop ship-gate [--required-check NAME ... | --no-ci]" ;;
    esac
done
if [ "$no_ci" = true ]; then
    [ "$required_checks" = '[]' ] || die "use --no-ci or --required-check"
elif [ "$required_checks" = '[]' ]; then
    # An empty list in the configuration means that the project has no CI.
    required_checks="$(jq -ce '.ci.requiredChecks | select(type == "array" and all(.[]; type == "string"))' "$_cfg")" ||
        die "set ci.requiredChecks in $_cfg to the exact names of the required CI jobs, or to [] for a project without CI. To see the names, run gh pr checks <number> --json name"
    [ "$required_checks" != '[]' ] || no_ci=true
fi

repo="$(gh_repo)"
branch="$(git branch --show-current)"
[ -n "$branch" ] || die "check out the named PR branch"
run="$(run_identity "$branch")"
require_retry_budget "$branch"
ticket="$(work_key "$branch")"
binding="$(require_pr_binding "$branch" "$run")"
branch_matches "$branch" "$ticket" || die "branch $branch must start with $ticket"
pr="$(jq -er '.number' <<<"$binding")"
pr_data="$(pr_snapshot "$repo" "$pr")"
head="$(jq -er '.headRefOid' <<<"$pr_data")"
pr_matches_run "$binding" "$branch" "$ticket" "$head" "$pr_data" ||
    die "PR #$pr does not match the recorded PR identity and issue scope"
[ "$(git rev-parse HEAD)" = "$head" ] || die "local HEAD differs from PR #$pr head $head"
base="$(pr_merge_base "$head" "$pr_data")" || die "cannot determine the PR merge base; fetch its current commits"
verification_guard "$base" "$head" "$branch" || die "the verification guard blocked PR #$pr at $head"
evidence="$(evidence_identity "$branch" "$head" "$run" "$base")"

ci='[]'
if [ "$no_ci" = false ]; then
    if ! gh pr checks "$pr" --repo "$repo" --watch --interval 10; then
        # Count a failed job, not a network error or a missing check.
        if gh pr checks "$pr" --repo "$repo" --json bucket | jq -e 'any(.[]; .bucket == "fail")' >/dev/null; then
            record_failure CI "$head" "$branch"
        fi
        die "CI did not pass for PR #$pr. Rerun the failed job once on this commit before you change code"
    fi
    clear_failures CI "$branch"
    # Keep a link to each required CI run, so anyone can check the result on GitHub.
    ci="$(gh pr checks "$pr" --repo "$repo" --json name,bucket,link,workflow | jq -ce --argjson required "$required_checks" '
        [.[] | select(.name as $name | $required | index($name)) | select(.bucket == "pass") | {name, link, workflow}] |
        select((map(.name) | unique | length) == ($required | length) and all(.[]; .link | type == "string" and test("^https://")))
    ')" || die "each required check needs a passing CI run with a link"
fi
policy="$(jq -nc --argjson binding "$binding" --arg head "$head" --arg run "$run" --arg evidence "$evidence" \
    --argjson noCI "$no_ci" --argjson requiredChecks "$required_checks" --argjson ci "$ci" \
    '{binding:$binding,head:$head,run:$run,evidence:$evidence,noCI:$noCI,requiredChecks:$requiredChecks,ci:$ci}')"
pr_ready_now "$branch" "$ticket" "$binding" "$policy" "$pr_data" ||
    die "ship gate is pending for PR #$pr at $head; check live CI, review, and the PR head"
[ "$(run_identity "$branch")" = "$run" ] || die "the approved run changed while checking the PR"
[ "$(require_pr_binding "$branch" "$run")" = "$binding" ] || die "the PR binding changed while checking the PR"
# Publish the evidence. One comment per PR is updated in place, so a repeat is safe.
evidence_file() { state_read ".evidence_$1.file" '' "$branch"; }
comment="$(python3 "$HERE/lib/report.py" --verify "$(evidence_file verify)" --breaks "$(evidence_file breaks)" \
    --review "$(evidence_file review)" --ci "$ci" --retries "$(state_read '.retryApprovals' '[]' "$branch")")"
viewer="$(gh api user --jq .login)"
existing="$(gh api --paginate --slurp "repos/$repo/issues/$pr/comments" | jq -r --arg viewer "$viewer" \
    'first(.[][] | select(.user.login == $viewer and (.body | startswith("<!-- loop-evidence -->"))) | .id) // empty')"
if [ -n "$existing" ]; then
    gh api -X PATCH "repos/$repo/issues/comments/$existing" -f body="$comment" >/dev/null
else
    gh api -X POST "repos/$repo/issues/$pr/comments" -f body="$comment" >/dev/null
fi || die "could not publish the evidence comment on PR #$pr"
state_set_json shipPass "$policy" "$branch"
log "ship gate clear for PR #$pr at $head"
follow_github "$branch"
