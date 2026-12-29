# Sync GitHub and Jira

Run `~/.omp/agent/skills/loop/scripts/loop` from the project worktree.
The examples use `loop` as shorthand for this executable.
GitHub is the source of truth, and the script changes only Jira and the links.

1. Run `loop sync jira --gh <number> --dry-run`. It shows each difference.
2. If tickets are missing, find the epic with `loop find-epic`, and show the
   user what the script will create. Creating tickets needs the user's approval.
3. Run `loop sync jira --gh <number>`. Add `--epic <key>` to create tickets.
4. If the script stops at an unconfirmed create, follow
   [the recovery steps](operations.md#recover-from-an-unconfirmed-create).

This does not need an active loop run. It needs only the
[Jira mapping](operations.md#map-github-to-jira) in `.loop/config.json`.

To publish an approved plan, follow
[publish the plan](operations.md#publish-the-plan) instead.

Do only the requested sync work. If the target is unclear, ask the user.
