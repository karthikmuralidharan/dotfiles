# Loop operations

Use Git, Bash 4 or later, Python 3.8 or later, `gh`, and `jq`.
Authenticate `gh` before you use the loop.
Jira access uses the existing OMP Aperture MCP server in the active agent's `mcp.json`.
The server provides authentication. The loop does not need a Jira email or API token.

On macOS, put your Bash 4 or later installation before `/bin/bash` in `PATH`. Run `bash --version` to check which Bash the commands will use.

Run `~/.omp/agent/skills/loop/scripts/loop` from the project worktree.
The examples use `loop` as shorthand for this executable.
Use the OMP skill at `~/.omp/agent/skills/loop` as the active version.
The Pi source remains separate and is not the OMP version.

## Set up and resume

If the worktree has no `.loop/config.json`, run `loop setup`.
The command asks for the GitHub repository, the Jira project, and whether every task needs a Jira ticket.
Answer `n` to the first Jira question for a repository that does not use Jira.
It discovers the site when exactly one Jira site is accessible through Aperture.
If several sites are accessible, select one with `loop setup --site HOST`.
The command checks the selected host against the accessible MCP resources.
If site discovery is unavailable or ambiguous, setup stops without writing configuration.

Setup stores these values in `.loop/config.json`. See the [Jira mapping](#map-github-to-jira).
These values are non-secret scope metadata. Approvals depend on their exact values.
Setup adds `.loop/` to `.gitignore`.
If the new worktree needs the same scope, copy the configuration from the main checkout.
Keep the new worktree's state local to that worktree.

Run `loop start` on the work branch. Git keeps the run ID with that branch.
Use `loop start --new` when you reuse a branch for a different run. The new
run gets fresh approvals and retains the old state file for history.

`loop where` compares approvals, tickets, and the bound PR with live state.
It reports stale approvals, remote changes, and unavailable providers
separately. Run `loop state-path` to find the active state file. Keep draft
spec files under the ignored `.loop/` directory.

A run that was approved with the earlier two gates needs a new approval. Run
`loop draft pull --body-file <new file>`, and continue from the draft. In the
scope file, give each existing sub-issue with its number.

## Draft in the GitHub issue

Keep one local spec file. The loop splits it at `## Technical spec`:

- The issue body holds the product spec and the behaviour criteria.
- One follow-up comment holds the technical spec and the plan. The loop edits
  this comment in place.

Create the issue from the first product page, and push each later version:

```bash
loop draft push --title "Export reports" --body-file .loop/spec.md
loop draft comments
loop approve-product --note "Reviewed with the user"
loop draft push --body-file .loop/spec.md
```

Run `loop approve-product` only after the user reviewed the page on the issue.
Before that, a push updates the page and holds the technical plan back. If the
page changes later, the user reviews it again before the plan can move on.

The issue has the `loop:draft` label until you publish the plan. To adopt an
existing issue, run `loop draft pull --gh <number> --body-file .loop/spec.md`.

If someone edited the page or the plan comment on GitHub, the push stops and shows the difference.
Pull the live text into a new file, merge it into the spec, and push again:

```bash
loop draft pull --body-file .loop/remote.md
```

GitHub has no conditional update for issue text. An edit in the moment between
the last check and the push can still be lost.

## Approve the plan

Complete the independent [design review](design-review.md) first. Run
`loop design-round --spec-file .loop/spec.md` before each review; it allows
[three rounds](design-review.md#stop-after-three-rounds). Save the
passing JSON record in `.loop/`. Write the scope file:

```json
{
  "jira": {"epic": "ENG-17"},
  "subissues": ["Add the report export", {"title": "Document CSV fields", "issue": 217}]
}
```

Use a title for a new sub-issue. For an existing one, give its exact title and
number. Leave out `jira` if the repository has no Jira mapping. If Jira is
optional for the repository, use `"jira": null` for a task without a ticket.

Show the user the issue, the scope, and the review findings. One approval
covers all of them. After the user approves, run:

```bash
loop approve --review-file .loop/design-review.json --scope-file .loop/scope.json --note "Approved plan"
```

The command checks these points:

- The user reviewed this version of the product page.
- The issue body and the plan comment show exactly this version of the spec.
- The design review names a subagent, covers all three sections, has no
  unresolved blockers, and names the exact spec hash.
- Each behaviour criterion has an ID and a **Run** command that covers it. See
  the [implementation plan](technical-spec.md#implementation-plan).
- The Jira choice fits the repository, and the epic exists.

If the issue, spec, or review changes later, approve the plan again. The CLI
does not verify the identity or independence of the reviewer.

## Publish the plan

Run `loop publish`. It creates the sub-issues, reconciles Jira, removes the
draft label, and names the branch. `loop verify` and the later commands do not
run until the approved plan is published. Repeat the command after an
interruption or a new approval. It adds only what is missing.

## Map GitHub to Jira

The mapping is one to one: the issue is a Story under the approved epic, and
each sub-issue is a Sub-task of that Story. Jira gets the title, the status,
and a link. The plan stays in GitHub.

```json
{
  "jira": {
    "site": "example.atlassian.net",
    "project": "ENG",
    "required": true,
    "types": {"issue": "Story", "subissue": "Sub-task"},
    "status": {"started": "In Progress", "completed": "Done"},
    "fields": [{"name": "Team", "value": "Platform"}]
  }
}
```

Only `site` and `project` are necessary. The other values show the defaults,
except `fields`, which is empty. Use `fields` for the fields that your project
requires when it creates a ticket. Without a `jira` block, the loop never uses
Jira. With `"required": false`, each approval states the choice.

`loop sync jira` compares both sides and corrects Jira. It is a plain script,
and it does not need a loop run:

```bash
loop sync jira --gh 217 --dry-run     # show the differences
loop sync jira --gh 217               # correct them
loop sync jira --gh 217 --epic ENG-17 # also create missing tickets
```

- An open issue moves a ticket to the started status only when the ticket is
  new, still waiting, or completed. Other manual statuses, such as In Review, stay.
- A completed issue moves its ticket to the completed status.
- An issue that is closed as not planned only gives a warning.

`loop publish`, `loop bind-pr`, and the ship gate run the script. After
publishing, a Jira failure is a warning and does not stop the run. Run the
script again after the PR merges.

### Recover from an unconfirmed create

The scripts record each create before they send it. Repeat the same command
after a lost response. It finds the record and continues. If it cannot find the
record, it stops with an operation ID, because a second create could make a
duplicate. Jira search can lag, so wait and repeat the command first. If you
confirm that no record exists, run `loop sync clear-unconfirmed --operation <id>`
and repeat the command.
[Jira search consistency](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/)

The journal and lock are shared by the worktrees of one clone. Use one clone to
publish a plan.

## Name the branch and PR

Use the Jira story key at the start of both names. For story `ENG-42`, use a branch such as `ENG-42-export-reports` and a PR title such as `ENG-42 feat(reports): export CSV`. Without Jira, the branch starts with the issue number, such as `217-export-reports`, and the PR title needs no key.

`loop publish` names the branch from the issue title. To choose the words, run `loop publish --slug <slug>`, or run `loop name-branch <slug>` later. The command carries approvals and ticket IDs to the new branch name. If the branch already has the right prefix, it keeps that name. If a branch needs a new name and already tracks a remote branch or has a recorded PR, use a new local branch.

Run `loop check-names '<PR title>'` before you push or publish the title. The ship gate checks the live branch name and PR title before it records a pass.

## Bind the PR

After opening the PR, run `loop bind-pr --pr <number> --base <branch>`. Use
`--head-repo <owner/repo>` for an intended fork. The command checks the actual
head repository, head branch, base, and current commit. It records the PR
number and the approved GitHub issue.

Use `Closes #<number>` for a full PR and confirm that GitHub reports the
closing relationship. Use `--mode partial` for a partial PR. Include a
visible `Refs #<number>` line for readers.

Jira follows the issue, not the PR. When a full PR merges, GitHub closes the
issue, and the next `loop sync jira` completes the ticket.

## Record evidence

The ship gate needs three records for the PR head, in this order. Each new
commit needs all three again.

1. `loop verify` runs the checks.
2. `loop prove-fail` shows that the checks can fail.
3. `loop review` and `loop record-review` record the independent code review.

### Verify the commit

Commit your changes, then run `loop verify`. The worktree must be clean. The
command runs each **Run** command of the approved plan from the worktree root.
It records the exit code, duration, and log of each check under
`.loop/evidence/<sha>/`. If a check fails, or if a check changes the worktree,
the command records no pass. Each check has a time limit of 1800 seconds. To
change it, set `verify.timeoutSeconds` in `.loop/config.json`. A check that
runs out of time fails. Each new run replaces the earlier result. You cannot
record test evidence by hand.

If a check fails, the command runs it once more on the same commit. A check
that passes the second time counts as a pass and is recorded as flaky. Do not
change the code for a flaky check. Tell the user about it.

### Start the app for the checks

If the checks need a running app, describe it in `.loop/config.json`:

```json
{
  "verify": {
    "harness": {
      "launch": "./scripts/verify/launch.sh",
      "doctor": "curl -fsS http://localhost:8080/healthz",
      "cleanup": "./scripts/verify/cleanup.sh",
      "readySeconds": 120
    }
  }
}
```

- `launch` starts the app. It can keep running, or start a service and exit
  with 0.
- `doctor` passes only when the app is ready.
- `cleanup` is optional. The loop stops the launched process itself. Use
  `cleanup` for what remains, such as containers and test data.

The loop starts the app before the checks and always stops it after them. For
`loop prove-fail`, it starts the app again in each disposable worktree, so the
app contains the break. If `doctor` passes before the launch, an older instance
is running, and the command stops. Drive the app through its real entry points
in the **Run** commands. Add the harness scripts to `verify.protectedPaths`.

### Stop after repeated failures

The loop counts the commits on which each check fails. Another failure on the
same commit does not count again, and a pass clears the count. The loop stops
after these limits:

- Three commits for one check, for the harness, or for the code review.
- Two commits for CI.

Then `loop verify`, `loop review`, and the ship gate do not run. Stop
changing code. Give the user a short report: the failing check, what you tried,
the assumption behind each fix, and the next hypothesis. If the user agrees to
more attempts, run `loop allow-retry --note <reason>`. A new approval
also clears the counts.

### Prove that each check can fail

For each behaviour criterion, write a deliberate break under `.loop/breaks/`.
A break is a Git patch and a JSON definition:

```json
{
  "covers": "BC-1",
  "check": "C1",
  "patch": "bc-1-retry.patch",
  "failure": "--- FAIL: TestRetrySameID"
}
```

- `covers` names the criterion. Every criterion needs at least one break.
- `check` names the Run check that covers it. `loop verify` prints the check
  IDs.
- `patch` is a file in the same folder. Make it with `git diff` after you
  break the behaviour, then restore the code with `git restore`. The patch
  can change only implementation files. Test files and protected paths are
  rejected.
- `failure` is a regular expression that must match the failed check's log. It
  must not match the passing log. Use the name of the failing test or
  assertion, not a generic word such as `FAIL`.

Run `loop prove-fail`. For each break, the command does these steps:

1. It creates a disposable worktree at the same commit.
2. It runs `verify.setup` from `.loop/config.json` there, if you set one.
3. It applies the patch.
4. It runs the check.

The break is proven only if the check fails and its log matches `failure`. A
check that passes is "not caught". A check that fails for another reason, such
as a build error or the time limit, is "inconclusive". The command removes each disposable
worktree. It refuses to record a pass if the work branch's HEAD or status
changed.

Some projects need dependencies in each worktree. Set `verify.setup` in
`.loop/config.json` to a setup command, for example `npm ci`.

### Record the code review

Run `loop review --base <merge-base SHA>`, give the printed request to a fresh
subagent, and then run `loop record-review <agent id>`. See
[code review](code-review.md). If you run `loop prove-fail` again, get a new
review too.

The ship gate compares the reviewed base with the PR's current merge base. If
the commits are not available locally, fetch them before running the gate. A
shallow repository, replacement ref, or legacy graft can yield a wrong merge
base. The gate refuses such history. Ask the user before changing it.

## Check the PR

Use `loop ship-gate --required-check '<job name>'` after a push. Repeat the flag for each job that must report a successful result. Use the exact check names shown by `gh pr checks <number> --json name,bucket`. For a project without CI, use `loop ship-gate --no-ci` and keep the local evidence.

The command checks the bound head, the verify, prove-fail, and review
evidence, GitHub merge state, and review threads. It checks the named CI jobs
on the head commit and records the link to each passing CI run.

If a CI job fails, rerun that job once on the same commit before you change
code. If it passes, tell the user that it is flaky.

When every check passes, the gate writes an evidence comment on the PR. It
updates the same comment on later passes, and GitHub keeps the edit history.
The comment lists each criterion with its checks and breaks, the CI runs, and
the review notes.

The ship gate also checks the diff from the PR merge base:

- **Verification infrastructure.** CI workflows, CI actions, CODEOWNERS, and
  test runner or coverage configs are protected. To protect more paths, add
  patterns to `verify.protectedPaths` in `.loop/config.json`. The config can
  add paths but cannot remove the defaults. If the PR changes a protected
  path, the gate never clears. Tell the user. A human must review and merge
  that PR.
- **Test changes.** The gate blocks three kinds of change: a deleted test
  file, an added skip or focus marker, and fewer test definitions in a file.
  The gate allows such a change only if the approved plan lists the path
  under **Test changes**. GitHub evaluates the base branch rules. These rules can include
required apps or checks on the test merge commit. Inspect top-level PR
comments and expected bot reviews separately.
[GitHub required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)

Before reporting readiness, run `loop where`. It checks live CI and review against the recorded ship policy. Merge only within the user’s requested scope. After merge, run `loop sync jira` to update Jira.

## Test the loop locally

Run `python3 ~/.omp/agent/skills/loop/tests/test_loop.py` from the skill directory.
The tests use temporary repositories and stub GitHub and Jira providers.
