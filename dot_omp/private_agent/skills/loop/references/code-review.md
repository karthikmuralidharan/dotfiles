# Independent code review

After each implementation round, get a code review from a fresh subagent. A
fresh subagent does not have your conversation, so it judges the change and not
your intentions. Do not resume an earlier reviewer, and do not reuse the design
reviewer. If you cannot start a subagent, stop and tell the user.

## Request the review

1. Commit the change. Run `loop verify` and `loop prove-fail` for that commit.
2. Run `loop review --base <sha>`. Use the full SHA of the PR's merge base.
   Without a PR, use the commit before the whole implementation. Do not review
   only the latest fix.
3. The command prints the path of a request file. The file names the approved
   spec, the full diff, the recorded breaks, and the points to check.
4. Start a fresh `reviewer` subagent with this task only: "Read `<request file>`
   and follow it." Do not add your own summary, opinion, or expected result.

The repository must not be shallow, and must have no replacement refs or legacy
grafts. If it does, stop and ask the user how to get a clean history.

The reviewer runs code only in its own temporary checkout. It writes its report
next to the request.

## Record the review

Run `loop record-review <agent id>`. The command checks the report and records
it for the commit. A blocker needs a reproduction: the command that the reviewer
ran, and the output that shows the defect. The command rejects a blocker
without one. Ask the same reviewer to add the reproduction or to change the
finding to a note.

- Fix each blocker in a new commit. Then run `loop verify`, `loop prove-fail`,
  and a new review with a new subagent.
- Show every note to the user. A note can still be a real defect. For example, a
  race can be hard to reproduce. Do not fix a note unless the user agrees.
- If you think that a blocker is wrong, explain why to the user and let the user
  decide.
