---
name: loop
description: "Run the engineering loop from spec to pull request, sync GitHub and Jira through OMP MCP, or maintain the OMP loop tooling."
---

# Engineering loop

The GitHub issue is the source of truth. Create it early, and update it while the plan grows. After the user approves the plan, a script mirrors the issue to Jira. Never edit Jira by hand to match GitHub.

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
- If the request names an existing GitHub issue, run `loop draft pull --gh <number> --body-file .loop/spec.md`. Read its sub-issues with `loop sync list-subissues` before drafting. Keep its relevant content in the plan.
- On resume, run `loop where` and read the saved spec and live issue before taking action. Resolve any differences between local state and the remote records.

## 1. Agree on the spec and plan

1. Work with the user to write the [product one-pager](~/.omp/agent/skills/loop/references/product-spec.md) and its behaviour criteria. As soon as a first version exists, run `loop draft push --title <title> --body-file .loop/spec.md`. This creates the GitHub issue as a draft. Push again after each round of changes, so the user can review on GitHub. [Drafts](~/.omp/agent/skills/loop/references/operations.md#draft-in-the-github-issue)
   Stop here and ask the user to review the product page. Read the comments with `loop draft comments` and address them. After the user approves the page in the session, run `loop approve-product --note <summary>`. Do not write the technical spec before this.
2. Follow the [technical spec](~/.omp/agent/skills/loop/references/technical-spec.md) and its design principles. Show model and interface changes in fenced before-and-after code blocks. Cite affected callers and include sequence diagrams for the main flow and relevant error flows.
3. Save the spec and checklist with these Markdown headings. Use `## Product spec`, `## Behaviour criteria`, `## Technical spec`, and `## Plan`. Give each behaviour criterion an ID such as `BC-1:`. Give each plan item a [verification step and expected result](~/.omp/agent/skills/loop/references/technical-spec.md#implementation-plan). Declare the checks as **Run** commands, and name the criteria they verify under **Covers**. Every criterion needs a Run command. Run `loop analyze --body-file <spec.md> --require-plan-evidence`.
4. Before asking for approval, have a fresh, read-only subagent review the product spec, behaviour criteria, and technical spec against the live codebase. Follow [design review](~/.omp/agent/skills/loop/references/design-review.md). Resolve or explicitly withdraw each finding. If the spec changes, get a fresh review of the revised spec. Do not continue with unresolved blockers. Run `loop design-round --spec-file <spec.md>` before each review. It allows three spec versions. If it says "stop revising the spec", stop and ask the user to decide the open findings.
5. Run `loop draft push --body-file .loop/spec.md` to post the technical spec and plan as one follow-up comment on the issue. Read the review comments with `loop draft comments`, and address each one. If the spec changed, it needs a new design review. If the product page changed, it also needs a new review by the user and `loop approve-product`.

## 2. Approve and publish

1. If the repository uses Jira, find the epic. Verify a supplied key with `loop find-epic --key <key>`. Otherwise, search with `loop find-epic <keywords>` and let the user select one. If Jira is optional for the repository, ask the user whether this task needs it.
2. Write the [scope file](~/.omp/agent/skills/loop/references/operations.md#approve-the-plan) with the sub-issues and the Jira choice. Give the user the issue link, the scope, and the review findings. Ask for one approval of the plan, sub-issues, and epic.
3. After the user approves in the session, run `loop approve --review-file <review.json> --scope-file <scope.json> --note <summary>`.
4. Run `loop publish`. It creates the sub-issues and the Jira tickets, links them, and names the branch. If it stops, fix the cause and run it again. Run `loop analyze` to compare the plan with the sub-issues.

## 3. Implement and verify

1. Read [integration verification](~/.omp/agent/skills/loop/references/integration-testing.md). Run and record the baseline before changing code.
2. Implement the approved plan. Use the project’s normal entry points and existing test commands. Verify each plan item against its expected result.
3. Commit, then run `loop verify`. It runs every Run command of the approved plan on the clean commit and records the result. Never write test evidence by hand. If a Run command is wrong, amend the spec and get a new approval.
4. For each behaviour criterion, write a deliberate break under `.loop/breaks/`, then run `loop prove-fail`. Each break must make its criterion's check fail at the named test or assertion. If a check still passes, tighten the check, not the break. [Break format](~/.omp/agent/skills/loop/references/operations.md#prove-that-each-check-can-fail)
5. After each implementation round, run `loop review --base <merge-base SHA>`. Give the printed request to a fresh `reviewer` subagent, without your own summary. Then run `loop record-review <agent id>`. Follow [code review](~/.omp/agent/skills/loop/references/code-review.md). Show the user every note.
6. Fix each blocker in a new commit. Each new commit needs `loop verify`, `loop prove-fail`, and a review by a new subagent.
7. If the loop says "stop changing code", stop. Report the failure, what you tried, and the next hypothesis. Run `loop allow-retry --note <reason>` only after the user agrees. [Limits](~/.omp/agent/skills/loop/references/operations.md#stop-after-repeated-failures)

## 4. Open the PR and stay with it

1. If the task has a Jira story, start the PR title with its key. Run `loop check-names '<PR title>'` before you push or publish the title. Use `Closes #<number>` when the PR delivers the whole issue. For a partial PR, put `Refs #<number>` on its own line.
2. Run `loop bind-pr --pr <number> --base <branch>`. Use `--mode partial` for a partial PR and `--head-repo <owner/repo>` for an intended fork. This also updates Jira.
   Review the PR’s comments and threads. If the repository expects a bot review, wait for its result on the current PR head.
3. After each push, run the [ship gate](~/.omp/agent/skills/loop/references/operations.md#check-the-pr). Inspect failures, fix them, and check again. If fixes fail the same check, use the [failure diagnosis guide](~/.omp/agent/skills/loop/references/integration-testing.md#diagnose-repeated-failures). Report any external dependency or review decision that blocks further progress. If the gate reports that verification infrastructure changed, stop and tell the user. A human must review and merge that PR.
4. Verify that the independent review covers the final head. If later fixes changed the diff, get a new review of the full final diff. The ship gate publishes the evidence as a PR comment. Run `loop where` before reporting readiness.
5. Record the approved behavior criteria that the evidence supports. After the PR merges, run `loop sync jira` to complete the Jira tickets.
