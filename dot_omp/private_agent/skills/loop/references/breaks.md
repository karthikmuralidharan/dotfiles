# Prove that each check can fail

A check that cannot fail proves nothing. For each behaviour criterion, save one
deliberate break. Commit your work first, then repeat these steps:

1. Change the implementation so that it breaks the behaviour of the criterion.
   Do not change tests or protected paths.
2. Run `loop add-break BC-1 --failure '<regex>'`. It saves the change under
   `.loop/breaks/` and restores the code. If several checks cover the criterion,
   select one with `--check <ID>`. `loop verify` prints the IDs.

`<regex>` must match the log of the failed check, but not the passing log. Use the
name of the failing test or assertion, such as `--- FAIL: TestRetrySameID`. A
generic word such as `FAIL` is not enough.

Choose a break that a user would notice, such as a missing retry check. Do not
choose one that only stops the build.

## Run the breaks

Run `loop prove-fail`. It applies each break in a disposable worktree at the same
commit, and runs the check there. It never changes your worktree.

| Result | Meaning | Action |
| --- | --- | --- |
| proven | The check failed with the named failure | None |
| not-caught | The check passed with the behaviour broken | Make the check stricter, not the break weaker |
| inconclusive | The check failed for another reason | Read the log. Fix the break, the regex, or the harness `setup` |

A stricter check is a code change. Commit it, and run `loop verify` again. To
replace a break, delete its two files under `.loop/breaks/` and save a new one.

If the project needs dependencies in each worktree, set `setup` in the
[verification harness](verification.md), for example to `npm ci`.

The breaks stay valid for later commits while their patches still apply. The
code reviewer reads them too. If you run `loop prove-fail` again, the change
needs a new code review.
