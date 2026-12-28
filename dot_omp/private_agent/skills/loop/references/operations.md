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
The command asks for the GitHub repository and Jira project.
It discovers the site when exactly one Jira site is accessible through Aperture.
If several sites are accessible, select one with `loop setup --site HOST`.
The command checks the selected host against the accessible MCP resources.
If site discovery is unavailable or ambiguous, setup stops without writing configuration.

Setup stores the repository, project, and site in `.loop/config.json`.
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

When upgrading a run without an ID, start a new run and record fresh approvals.
To keep existing tickets, approve their exact numbers and reviewed body.

## Approve the spec

Complete the independent [design review](design-review.md) first. Run
`loop design-round --spec-file .loop/spec.md` before each review; it allows
[three rounds](design-review.md#stop-after-three-rounds). Save the
passing JSON record in `.loop/` and show its findings with the spec and plan.
After the user approves, run:

```bash
loop gate-pass 1 --spec-file .loop/spec.md --review-file .loop/design-review.json --note "Approved spec"
```

Gate 1 checks that the record names a subagent, covers the product spec,
behaviour criteria, and technical spec, has no unresolved blockers, and names
the exact spec hash. Gate 1 also checks the verification plan. Each behaviour
criterion needs an ID, and at least one **Run** command must cover it. See the
[implementation plan](technical-spec.md#implementation-plan). The gate pins the review file. If either file changes,
run a fresh review and obtain approval again. The CLI validates the record; it
does not verify the identity or independence of the reviewer.

Existing approvals without a review record remain usable and are shown as
legacy in `loop where`. A new gate 1 always needs a review record.

## Link the tickets

Show the user a scope file with these fields. Use a title string for a new
child. For an existing child, use an object with its exact title and issue
number.

```json
{
  "repo": "owner/repo",
  "issue": null,
  "title": "Export reports",
  "epic": "ENG-17",
  "subissues": ["Add the report export", {"title": "Document CSV fields", "issue": 217}]
}
```

For an existing parent, run `loop sync review-issue --gh <number>` before
review. Set `issue` to its number and copy `baseBodyHash` from the same
snapshot as the body the user reviews. Keep that hash until approval. If the
body changes, show the new version before updating the scope. The script
checks the current body again just before an update. GitHub issue writes have
a short race between that read and the update.

After approval, run `loop gate-pass 2 --scope-file <scope.json>`.
The command binds the scope to the approved spec, repository, Jira site, and project.
If the approved spec or scope changes, record the new approval before writing.

1. For a new parent, run `loop sync create-issue --title <title> --body-file <spec.md>`. For an existing parent, preserve its relevant content and Jira link in the approved body. Then run `loop sync update-issue --gh <number> --body-file <spec.md>` to save the issue in the run state.
2. Run `loop sync mirror-jira --gh <number> --epic <epic>` for the parent. The command adds a GitHub issue comment for the backlink and a remote link in Jira. Run `loop sync link --gh <number> --jira <key>` to restore missing links.
3. Read the current children with `loop sync list-subissues --parent <number>`. For each approved new child, run `loop sync add-subissue --parent <number> --title <title>`. Then run `loop sync mirror-subtask --gh <child-number> --jira-parent <key>`.
4. Run `loop analyze --gh <number>` to compare the live issue with the plan and children. Run `loop sync status --to 'In Progress'` when implementation starts.

Create commands record an operation ID before sending the request. Repeat
the same command to recover an issue or finish linking it. For a known issue
that search has not returned, pass `--known <number-or-key>` to the original
create or mirror command. The command checks that record before adopting it.
To attach an existing child, approve its number in the scope first.

The command checks Jira remote links before it creates a link.
It journals each remote-link create before the request.
If the response is lost or the result is uncertain, reconcile the journal against the remote links.
If the link appears, repeat the command to adopt it.
If the link does not appear, the pending journal blocks another create.
Readback can be stale. Use an independent source to determine whether the link exists.
If an independent source shows that no link exists, run `loop sync clear-unconfirmed --operation <id>`.
Then retry the original command.

The operation journal and lock are shared by worktrees in one clone. For the
same run across separate clones, use one writer. Jira can take time to index
a new issue. Use a known issue key or confirm that the first request did not
create a record through a source other than search. Then run
`loop sync clear-unconfirmed --operation <id>` and retry.
[Jira search consistency](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/)

The Jira project must support the `Story` and `Sub-task` issue types, the
parent links used by the scope, and the `In Progress` and `Done` transitions.
If the project requires other fields or uses different names, resolve the
workflow with its owner before running ticket sync.

## Name the branch and PR

Use the recorded Jira story key at the start of both names. For story `ENG-42`, use a branch such as `ENG-42-export-reports` and a PR title such as `ENG-42 feat(reports): export CSV`.

After `loop sync mirror-jira`, run `loop name-branch <slug>` on the local work branch. The command carries approvals and ticket IDs to the new branch name. If the branch already has the right prefix, it keeps that name. If a branch needs a new name and already tracks a remote branch or has a recorded PR, use a new local branch.

Run `loop check-names '<PR title>'` before you push or publish the title. The ship gate checks the live branch name and PR title before it records a pass.

## Bind the PR

After opening the PR, run `loop bind-pr --pr <number> --base <branch>`. Use
`--head-repo <owner/repo>` for an intended fork. The command checks the actual
head repository, head branch, base, and current commit. It records the PR
number and the approved GitHub issue.

Use `Closes #<number>` for a full PR and confirm that GitHub reports the
closing relationship. Use `--mode partial` for a partial PR. Include a
visible `Refs #<number>` line for readers. The recorded binding links the
PR for Jira status sync.

`loop sync auto-status --pr <number>` uses only the bound PR. An open PR
maps to `In Progress`. A full PR that merges and closes the issue maps to
`Done`. A partial merge or a PR closed without merge keeps the Jira status.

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
more attempts, run `loop allow-retry --note <reason>`. A new gate 1 approval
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

Before reporting readiness, run `loop where`. It checks live CI and review against the recorded ship policy. Merge only within the user’s requested scope. After merge, use `loop sync auto-status --pr <number>` to update Jira.

## Test the loop locally

Run `python3 ~/.omp/agent/skills/loop/tests/test_loop.py` from the skill directory.
The tests use temporary repositories and stub GitHub and Jira providers.
