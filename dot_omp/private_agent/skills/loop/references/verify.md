# Implement and verify

1. Read [integration testing](integration-testing.md). Run and report the
   baseline before you change code.
2. Implement the approved plan. Check each plan item against its expected
   result.
3. Update each file listed under **Docs** in the plan, and any other live doc
   that is now wrong. Describe only how the system works now. Leave out history,
   plans, and decisions, because the GitHub issue holds them. Delete text that is
   no longer true.
4. Commit, then run `loop verify`.

`loop verify` runs each **Run** command of the approved plan from the worktree
root. The worktree must be clean, and a check must not change it. Each new run
replaces the earlier result. If a Run command is wrong, amend the spec, and get a
new design review and approval.

A failed check runs once more on the same commit. If it then passes, it is
recorded as flaky. Do not change the code for a flaky check. Tell the user.

Verification covers one commit. After each new commit, `loop review` runs the
missing checks again.

## Diagnose a failure

Read the log that the command names. Find the cause before you change code. If
two fixes rely on the same assumption and both fail, state the assumption. Find
an observation that would disprove it, and test it before the next fix.

If a required test or dependency is unavailable, report `BLOCKED`. Do not count
a skipped test as a pass.

## Stop after repeated failures

The loop counts the commits on which a check fails. A pass clears the count. It
stops after three commits for one check, the harness, or the code review, and
after two for CI. Then stop changing code. Report the failing check, what you
tried, the assumption behind each fix, and the next hypothesis. If the user
agrees to more attempts, run `loop allow-retry --note <reason>`.

## Start the app for the checks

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

- `launch` starts the app. It can keep running, or exit with 0.
- `doctor` passes only when the app is ready.
- `cleanup` is optional. The loop stops the launched process itself. Use this
  command for what remains, such as containers and test data.

The loop starts the app before the checks and always stops it after them. If
`doctor` passes before the launch, an older instance is running, and the command
stops. Drive the app through its real entry points in the Run commands. Add the
harness scripts to `verify.protectedPaths`.
