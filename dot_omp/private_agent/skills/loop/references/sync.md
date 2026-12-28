# Sync GitHub and Jira

Run `~/.omp/agent/skills/loop/scripts/loop` from the project worktree.
The examples use `loop` as shorthand for this executable.
Read the setup and resume instructions in [operations](operations.md#set-up-and-resume).
Run `loop where` to check the active run and live state before changes.

For ticket creation, linking, or mirroring, follow
[link the tickets](operations.md#link-the-tickets). Review the existing
records and obtain the required approvals before writing. If a write is
interrupted, follow the recovery instructions in that section.

Jira access uses the existing OMP Aperture MCP server.
The CLI checks remote links before creation and journals each create.
If a response is lost, reconcile the journal and remote links before any retry.

For PR status sync, follow [bind the PR](operations.md#bind-the-pr) and
[check the PR](operations.md#check-the-pr). Use `loop sync auto-status`
when the recorded PR state requires a Jira status update.

Do only the requested sync work. Do not bypass the CLI's approval or state
checks. If the requested action or target is unclear, ask the user.
