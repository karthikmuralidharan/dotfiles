---
name: loop
description: "Run the engineering loop from spec to pull request, sync GitHub and Jira through OMP MCP, or maintain the OMP loop tooling."
---

# Engineering loop

The GitHub issue is the source of truth. Create it early, and update it while the plan grows. After the user approves the plan, a script mirrors the issue to Jira. Never edit Jira by hand to match GitHub.

Run `~/.omp/agent/skills/loop/scripts/loop` from the project worktree. This text uses `loop` for that command. Links are relative to `~/.omp/agent/skills/loop/`.

## Choose the task

- To sync tickets or explain the Jira mapping, read [Jira](references/jira.md) only.
- To change this skill or its scripts, read [maintenance](references/maintenance.md) only.
- For engineering work, follow the workflow.

## Workflow

1. If the worktree has no `.loop/config.json`, read [setup](references/setup.md). If the repository has no `mise.toml`, read [tooling](references/tooling.md).
2. Run `loop start` on a local work branch. If the user names an existing issue, run `loop draft pull --gh <number>`.
3. Run `loop where`. It prints one `next:` step and the file to `read:`.
4. Read that file, do that step, and run `loop where` again. Do not skip a step.

To resume, start at step 3. Then read the saved spec and the live issue.

| Stage | References |
| --- | --- |
| Product page | [product spec](references/product-spec.md), [draft](references/draft.md) |
| Technical spec | [decisions](references/decisions.md), [structure](references/technical-spec.md), [principles](references/design-principles.md), [contracts](references/contracts.md), [plan](references/plan.md), [verification](references/verification.md) |
| Design review and approval | [design review](references/design-review.md), [approve and publish](references/approve.md) |
| Implementation | [writing tests](references/writing-tests.md), [implement](references/implement.md), [breaks](references/breaks.md) |
| Code review | [code review](references/code-review.md) |
| Pull request | [PR and ship gate](references/pr.md) |

## Rules

- **The user decides.** Stop and ask for the review of the product page, the approval of the plan, sub-issues, and epic, and any extra attempts. Run `loop approve-product`, `loop approve`, or `loop allow-retry` only after the user agrees in the session.
- **Use mise tasks.** Run builds, tests, and tools with `mise run <task>`. If a task is missing, add it. Do not call the command behind it.
- **Reviews are independent.** Give each review request to a new subagent. Send only this task: "Read `<request file>` and follow it." Do not add a summary or an expected result. If you cannot start a subagent, stop and tell the user.
- **The loop records evidence.** Never write or edit files under `.loop/evidence/`. If a command stops, fix the cause that it names.
- **Stop when the loop says stop.** Report what failed, what you tried, and the next hypothesis.
- **Write simple English.** Apply the `simple-english` skill in pragmatic mode to specs, docs, issues, and PR text. If it is unavailable, use short sentences, active voice, and one term for each concept. Keep code and identifiers unchanged.
