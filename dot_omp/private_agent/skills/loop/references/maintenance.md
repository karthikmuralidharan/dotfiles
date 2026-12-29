# Maintain the loop tooling

The OMP skill at `~/.omp/agent/skills/loop` is the active version.
It holds `SKILL.md`, `scripts/`, `references/`, and `tests/`.
The Pi source remains separate. Do not edit it to maintain the OMP version.

- Read `SKILL.md` and [operations](operations.md).
- Read `~/.omp/agent/skills/loop/scripts/loop` for the current commands and approval checks.
- Reuse the GitHub and Jira helpers in `scripts/lib/common.sh`.
- Jira requests use the existing OMP Aperture MCP server, not Jira credentials in the loop configuration.
- Before you change a write command, check recovery for a lost response.
- Keep the operation journal and the approval check intact.
- `scripts/lib/jira_sync.py` makes every Jira change. Keep it independent of the run state.
- From the skill directory, run `python3 tests/test_loop.py` with Bash 4 or later on `PATH`.
