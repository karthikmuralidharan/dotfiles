# Independent code review

A fresh subagent does not have your conversation, so it judges the change and
not your intentions.

1. Commit the change, then run `loop review`. It runs `loop verify` and
   `loop prove-fail` if this commit has no results yet. Then it prints the path
   of a request file with the spec, the full diff, the breaks, and the review
   points.
2. Give the request file to a new `reviewer` subagent. Do not resume an earlier
   reviewer.
3. Run `loop record-review <agent id>`. It checks the report, prints each
   finding, and records the result for the commit.

The review covers the whole change from the merge base with `gh.base`, or with
the branch of the bound PR. If the PR will target another branch, or if `origin`
is a fork, give its merge base with `--base <full SHA>`.

## Handle the findings

- **Blockers.** Each one has a command and output that show the defect. Fix all
  blockers in a new commit, and run `loop review` again.
- **Notes.** Show every note to the user. A note can still be a real defect,
  such as a race that is hard to reproduce. Fix a note only if the user agrees.
- **Wrong blockers.** Explain why you think that the blocker is wrong, and let
  the user decide.
- **Invalid reports.** If the loop rejects the report, ask the same reviewer to
  correct it. A blocker without a reproduction must get one or become a note.

If the loop reports a shallow repository, replacement refs, or grafts, stop and
ask the user how to get a clean history.
