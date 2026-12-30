# Open the PR and stay with it

## Open and bind

Write the PR description to a file. State what changed, which criteria the
evidence supports, and any provider behaviour that you could not verify. Then
run:

```bash
loop open-pr --title "feat(reports): export CSV" --body-file .loop/pr.md
```

The command pushes the branch, adds the Jira key to the title, adds
`Closes #<number>`, opens the PR, and binds it to the approved run. If it stops,
run it again. It uses the PR that is already open.

- For a PR that delivers part of the plan, add `--partial`. The PR then says
  `Refs #<number>`, and the issue stays open.
- The PR targets `gh.base` from the configuration. For another branch, such as
  the branch below it in a stack, add `--base <branch>`.
- GitHub closes issues only from its default branch. For any other target, the
  command uses `Refs #<number>` and tells you so.
- For a PR from a fork, open it yourself. Then run
  `loop bind-pr --pr <number> --base <branch> --head-repo <owner/repo>`.

## Run the ship gate

After each push, run `loop ship-gate`. It waits for CI. It checks the evidence,
the reviews and threads, and the merge state on GitHub. The required CI jobs come
from `ci.requiredChecks` in `.loop/config.json`. You can also give them with
`--required-check <name>`, or use `--no-ci`.

When every check passes, the gate writes one evidence comment on the PR and
updates it on later passes.

- If a CI job fails, rerun it once on the same commit before you change code. If
  it passes, tell the user that it is flaky.
- For a real failure, fix it in a new commit. Then run `loop review`, push, and
  run the gate again.
- Read the comments and threads on the PR. If the repository expects a bot
  review, wait for its result on the current commit.
- If an external service or a human decision blocks the PR, report it.

## What the gate blocks

- **Verification infrastructure.** This covers CI workflows and actions,
  CODEOWNERS, `verification-harness.json`, and test runner or coverage configs.
  Its `protectedPaths` setting adds paths. The gate never clears such a PR. Tell
  the user, because a human must review and merge it.
- **Test changes.** The gate blocks a deleted test file, a new skip, focus
  marker, or sleep, and a lost test definition. It allows them only if the approved plan
  lists the path under **Test changes**.

## Finish

Run `loop where` before you report that the PR is ready. Merge only if the user
asked for it. If the plan is complete but the issue is still open after the
merge, ask the user to close it. Then run `loop sync jira` to complete the
tickets.
