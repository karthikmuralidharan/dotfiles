# Maintain the loop tooling

The OMP skill at `~/.omp/agent/skills/loop` is the active version. It holds
`SKILL.md`, `scripts/`, `references/`, and `tests/`. The Pi source remains
separate. Do not edit it to maintain the OMP version.

## Code

- Run `loop --help` for the list of commands. Read `scripts/loop` for the
  approval checks, and `scripts/status.sh` for the next-step logic.
- Reuse the GitHub and Jira helpers in `scripts/lib/common.sh`.
- `scripts/lib/jira_sync.py` makes every Jira change. Keep it independent of the
  run state. It uses the OMP Aperture MCP server, not Jira credentials.
- Before you change a write command, check its recovery from a lost response.
- Keep the operation journal and the approval checks intact.
- `loop analyze` reports the format checks of `loop design-review` without a review.

## Documents

- If a step needs no judgement, put it in a command and not in a reference.
- Keep `SKILL.md`, each reference, and each review prompt under 3,800 bytes. A
  larger file gets cut when an agent reads it whole.
- Link each reference from `SKILL.md`. If you add a stage, also name its
  reference in `scripts/status.sh`.

## Tests

From the skill directory, with Bash 4 or later on `PATH`, run:

```bash
python3 tests/test_docs.py      # sizes, links, and commands; about a second
python3 tests/test_jira_mcp.py  # the Jira connection
python3 tests/test_loop.py      # the full workflow; several minutes
```

The tests use temporary repositories, and stubs for GitHub and Jira.
