# Folder structure, workflows, and plan

## Folder structure

Show only paths that change. Mark each line.

```text
internal/
  authz/                 NEW  grant evaluation, no I/O
    grant.go             NEW
    grant_test.go        NEW
  resolver/
    dial.go              MOD  takes an authz.Evaluator
    acl.go               DEL  folded into authz/
cmd/server/
  main.go                MOD  wires the evaluator
```

The tree is where a reviewer sees the pattern made real. If the chosen
pattern was ports and adapters but the tree puts I/O inside the core, that
contradiction is visible here and nowhere else.

## Workflows

Use Mermaid `sequenceDiagram` blocks so GitHub renders the workflows in the
issue. Show the main path and the relevant failure and edge cases. Don't put a
`;` in a message or note, because Mermaid ends the line there.

If a write can stop partway, repeat, or overlap another attempt, show the paths
that apply. State how the system identifies the same operation. Show what is
durable after a partial write and how a retry reaches the expected end state.
If two attempts can overlap, show who owns the shared write and what each
caller receives. Record those outcomes in the behaviour criteria.

If the change carries production rollout risk, name the rollout owner and
the signals that show the rollout is healthy. State the conditions for stopping
or rolling it back and how to restore service.

## Implementation plan

Put the work checklist in `## Plan`. Order the items so each one ends in a state
you can check. Say how under **Verify**, and what you expect under **Expected**.
The approval covers these checks, so a changed check needs a new approval.

- **Run**: one [mise task](tooling.md) in backticks, run from the repository root.
  Prefer one that runs only the named test. An item can have several.
- **Covers**: the criteria that the Run commands check. Cover every criterion.
- **Suite**: [the suite that fits](verification.md#pick-the-suite).
- **Test**: [the test names](writing-tests.md#name-the-test) in backticks. If no
  automated test can check it, write `None` and the reason.
- **Test changes**: test files that the change may delete, skip, reduce, or add
  a sleep to, and the reason.
- **Docs**: live docs that the change makes wrong. If there are none, write
  `None` and the reason.

```markdown
## Plan

- [ ] Add a retry test for report creation.
  - **Verify** Run the report integration test and count the saved reports.
  - **Run** `mise run test:integration -- -run TestRetryReturnsTheSameReport`
  - **Covers** BC-1
  - **Suite** integration
  - **Test** `TestRetryReturnsTheSameReport`
  - **Expected** Both attempts return the same report ID. One report exists.
  - **Docs** `docs/reports.md`
```

## Self-check before approval

- Name the boundary and justify each existing caller that must change.
- Explain how another variant can use the boundary and which order it needs.
- Show before-and-after code for each change. For additions and removals,
  show the side that exists.
- Record model compatibility, migration, and rollback.
- Record each breaking interface change and cite its consumer count.
- Record who enforces each changed invariant and where input is validated.
- If a write can retry, stop partway, or overlap, show its observable outcome.
- Make sure that the folder tree and workflow diagrams match the design.
