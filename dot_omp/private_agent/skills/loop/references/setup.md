# Set up and resume

The loop needs Git, Bash 4 or later, Python 3.8 or later, `gh`, and `jq`.
Authenticate `gh` first. On macOS, put the newer Bash before `/bin/bash` in
`PATH`. Jira access uses the OMP Aperture MCP server in the agent's `mcp.json`.
It needs no Jira email or API token.

## Configure a repository

Run `loop setup`. It asks for the GitHub repository, the base branch for PRs,
and the Jira project. Answer `n` to the first Jira question if the repository
does not use Jira. If several Jira sites are accessible, select one with
`loop setup --site HOST`.

Setup writes `.loop/config.json` and adds `.loop/` to `.gitignore`. The file
holds no secrets. Copy it when you create another worktree, but never copy the
state. `loop config` prints the resolved values.

Edit these settings by hand. An older configuration can lack `gh.base`, which
`loop review` and `loop open-pr` need. The others are optional.

| Setting | Use |
| --- | --- |
| `gh.base` | The branch that PRs target |
| `ci.requiredChecks` | Exact names of the required CI jobs, or `[]` without CI |
| `verify.timeoutSeconds` | Time limit for each check; the default is 1800 |
| `verify.setup` | Command that installs dependencies in a disposable worktree |
| `verify.harness` | [The app that the checks need](verify.md#start-the-app-for-the-checks) |
| `verify.protectedPaths` | [More paths that only a human may merge](pr.md#what-the-gate-blocks) |
| `jira` | [The Jira mapping](jira.md#map-github-to-jira) |

## Start and resume

`loop start` creates a run for the current local branch. Git keeps the run ID
with that branch. If you reuse a branch for other work, run `loop start --new`.
The new run needs fresh approvals.

`loop where` compares the approvals, the issue, and the PR with their live
state. It marks a changed record as STALE or DRIFT, and an unreachable service
as UNAVAILABLE. It ends with the next step. `loop state-path` prints the state
file for debugging.

A run from an older version of the loop needs a new approval. Run
`loop draft pull --body-file <new file>`, and continue from that draft. In the
scope file, give each existing sub-issue with its number.
