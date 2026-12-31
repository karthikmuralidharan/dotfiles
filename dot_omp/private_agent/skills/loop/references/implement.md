# Implement and verify

1. Read [writing tests](writing-tests.md). Run and report the baseline before
   you change code. If the plan needs a new suite,
   [add its task](verification.md#add-a-suite).
2. Implement the approved plan one criterion at a time. Write one test,
   [see it fail](writing-tests.md#see-the-test-fail-first), and write only enough
   code to pass it. Then start the next criterion. Don't write all the tests
   first. Check each plan item against its expected result.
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

`loop review` stops if a test named in the plan is not in its suite. It also
stops on a new sleep, a skip, or a removed test that the plan does not list
under **Test changes**.

## Stop after repeated failures

The loop counts the commits on which a check fails. A pass clears the count. It
stops after three commits for one check, for an app or dependency that does not
start, or for the code review. It stops after two for CI. Then stop changing
code. Report the failing check, what you
tried, the assumption behind each fix, and the next hypothesis. If the user
agrees to more attempts, run `loop allow-retry --note <reason>`.
