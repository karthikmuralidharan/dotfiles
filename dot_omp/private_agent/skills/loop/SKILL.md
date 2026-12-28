---
name: loop
description: "Run the engineering loop from spec to pull request, sync GitHub and Jira through OMP MCP, or maintain the OMP loop tooling."
---

# Engineering loop

Keep the approved spec in the GitHub issue. Use Jira to mirror the issue hierarchy and PR status.

Run `~/.omp/agent/skills/loop/scripts/loop` from the project worktree. The instructions use `loop` as shorthand for that executable. Read references from `~/.omp/agent/skills/loop/references/` as filesystem paths. Jira access uses the existing OMP Aperture MCP server. No Jira API token or email is needed. The Pi skill remains separate.

## Choose the task

- For `/skill:loop maintain sync` or other changes to the loop skill or its
  tooling, read [maintenance](~/.omp/agent/skills/loop/references/maintenance.md). Do not start the
  engineering workflow unless the user also asks for it.
- For `/skill:loop sync` or a standalone request to sync loop tickets or PR
  status, read [sync](~/.omp/agent/skills/loop/references/sync.md). Do not start the full engineering
  workflow unless the user also asks for it.
- For the full engineering workflow, follow the sections below.

## Write in simple English

Apply the `simple-english` skill to all documentation the loop writes or edits.
This includes specs, behaviour criteria, plans, repository docs, and issue and
PR descriptions. Use pragmatic mode unless the user asks for STE. Run the
skill's self-check before you share or publish the text.

If the skill is unavailable, review the text for short sentences, active voice,
and plain words. Use one term for each concept. Preserve code, identifiers,
commands, and quoted output.

## Start or resume

- Run `loop start` on a local work branch. Use an isolated Git worktree when needed.
- Run the OMP loop executable from the project worktree. Read [operations](~/.omp/agent/skills/loop/references/operations.md) for setup, resume, and ticket commands.
- If the request names an existing GitHub issue, use `loop sync review-issue --gh <number>` to read its title, body, and body hash. Read its current sub-issues before drafting. Read the Jira epic directly if the user supplies its key.
- On resume, run `loop where` and read the saved spec and live issue before taking action. Resolve any differences between local state and the remote records.

## 1. Agree on the spec and plan

1. Work with the user to write the [product one-pager](~/.omp/agent/skills/loop/references/product-spec.md) and its behaviour criteria.
2. Follow the [technical spec](~/.omp/agent/skills/loop/references/technical-spec.md) and its design principles. Show model and interface changes in fenced before-and-after code blocks. Cite affected callers and include sequence diagrams for the main flow and relevant error flows.
3. Save the spec and checklist with these Markdown headings. Use `## Product spec`, `## Behaviour criteria`, `## Technical spec`, and `## Plan`. Give each behaviour criterion an ID such as `BC-1:`. Give each plan item a [verification step and expected result](~/.omp/agent/skills/loop/references/technical-spec.md#implementation-plan). Declare the checks as **Run** commands, and name the criteria they verify under **Covers**. Every criterion needs a Run command. Run `loop analyze --body-file <spec.md> --require-plan-evidence`.
4. Before asking for approval, have a fresh, read-only subagent review the product spec, behaviour criteria, and technical spec against the live codebase. Follow [design review](~/.omp/agent/skills/loop/references/design-review.md). Resolve or explicitly withdraw each finding. If the spec changes, get a fresh review of the revised spec. Do not continue with unresolved blockers. Run `loop design-round --spec-file <spec.md>` before each review. It allows three spec versions. If it says "stop revising the spec", stop and ask the user to decide the open findings.
5. Save the passing review record and show the user the spec, plan, and review findings in the current session. After approval, run `loop gate-pass 1 --spec-file <spec.md> --review-file <review.json> --note <summary>`. Use the approved file in the next stage. Carry the approved product spec and behaviour criteria verbatim into the GitHub issue.

## 2. Approve the ticket and link it

1. Verify a supplied Jira epic with `loop find-epic --key <key>`. Otherwise, search with `loop find-epic <keywords>` and let the user select the epic. Use the named GitHub issue as the proposed parent.
2. Show the [ticket scope file](~/.omp/agent/skills/loop/references/operations.md#link-the-tickets). Include the approved body, the reviewed body hash for an existing issue, and each existing sub-issue number. After approval, run `loop gate-pass 2 --scope-file <scope.json>`.
3. Follow the [ticket sequence](~/.omp/agent/skills/loop/references/operations.md#link-the-tickets). Record the issue IDs and cross-links as each action succeeds. After an interrupted write, read the remote record before you retry.
4. Once the Jira story is recorded, run `loop name-branch <slug>` before you push. This gives the branch the story key prefix and carries the loop state forward.

## 3. Implement and verify

1. Read [integration verification](~/.omp/agent/skills/loop/references/integration-testing.md). Run and record the baseline before changing code.
2. Implement the approved plan. Use the project’s normal entry points and existing test commands. Verify each plan item against its expected result.
3. Commit, then run `loop verify`. It runs every Run command of the approved plan on the clean commit and records the result. Never write test evidence by hand. If a Run command is wrong, amend the spec and get a new approval.
4. For each behaviour criterion, write a deliberate break under `.loop/breaks/`, then run `loop prove-fail`. Each break must make its criterion's check fail at the named test or assertion. If a check still passes, tighten the check, not the break. [Break format](~/.omp/agent/skills/loop/references/operations.md#prove-that-each-check-can-fail)
5. After each implementation round, run `loop review --base <merge-base SHA>`. Give the printed request to a fresh `reviewer` subagent, without your own summary. Then run `loop record-review <agent id>`. Follow [code review](~/.omp/agent/skills/loop/references/code-review.md). Show the user every note.
6. Fix each blocker in a new commit. Each new commit needs `loop verify`, `loop prove-fail`, and a review by a new subagent.
7. If the loop says "stop changing code", stop. Report the failure, what you tried, and the next hypothesis. Run `loop allow-retry --note <reason>` only after the user agrees. [Limits](~/.omp/agent/skills/loop/references/operations.md#stop-after-repeated-failures)

## 4. Open the PR and stay with it

1. Start the PR title with the recorded Jira story key. Run `loop check-names '<PR title>'` before you push or publish the title. Use `Closes #<number>` when the PR delivers the whole issue. For a partial PR, put `Refs #<number>` on its own line.
2. Run `loop bind-pr --pr <number> --base <branch>`. Use `--mode partial` for a partial PR and `--head-repo <owner/repo>` for an intended fork. Then run `loop sync auto-status --pr <number>`.
   Review the PR’s comments and threads. If the repository expects a bot review, wait for its result on the current PR head.
3. After each push, run the [ship gate](~/.omp/agent/skills/loop/references/operations.md#check-the-pr). Inspect failures, fix them, and check again. If fixes fail the same check, use the [failure diagnosis guide](~/.omp/agent/skills/loop/references/integration-testing.md#diagnose-repeated-failures). Report any external dependency or review decision that blocks further progress. If the gate reports that verification infrastructure changed, stop and tell the user. A human must review and merge that PR.
4. Verify that the independent review covers the final head. If later fixes changed the diff, get a new review of the full final diff. The ship gate publishes the evidence as a PR comment. Run `loop where` before reporting readiness.
5. Record the approved behavior criteria that the evidence supports. After the PR merges, run `loop sync auto-status --pr <number>` again and verify the Jira status.
