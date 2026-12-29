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
issue. Show the main path and the relevant failure and edge cases.

If a write can stop partway, repeat, or overlap another attempt, show the paths
that apply. State how the system identifies the same operation. Show what is
durable after a partial write and how a retry reaches the expected end state.
If two attempts can overlap, show who owns the shared write and what each
caller receives. Record those outcomes in the behaviour criteria.

If the change carries production rollout risk, name the rollout owner and
the signals that show the rollout is healthy. State the conditions for stopping
or rolling it back and how to restore service.

## Implementation plan

Put the work checklist in `## Plan` in the shared draft. Order the items so
each one ends in a state you can verify. Under each item, give a command or
observation under **Verify** and an expected result under **Expected**.
Verify the result before you proceed to the next item.

The plan also declares the checks that `loop verify` runs. The approval pins them
with the spec, so a check cannot change without a new approval.

- **Run** gives one shell command in backticks. The command runs from the
  repository root and must exit with 0 when the behaviour works. Prefer a
  narrow command that names the test, such as `go test ./report -run
  TestRetrySameID`. An item can have more than one Run command.
- **Covers** names the behaviour criteria that the item's Run commands
  verify. Every criterion needs at least one Run command that covers it.
- **Test changes** lists the test files that the change may delete, skip, or
  reduce, and gives the reason. Use it only when the approved behaviour
  requires such a change. The ship gate blocks unlisted test changes.
- **Docs** lists the live docs that the change makes wrong or incomplete. If
  there are none, write `None` and the reason. The plan needs at least one Docs
  entry. `loop review` refuses a change that did not update a listed file.

```markdown
## Plan

- [ ] Add a retry test for report creation.
  - **Verify** Run the report integration test and count the saved reports.
  - **Run** `go test ./report -run TestRetrySameID`
  - **Covers** BC-1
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
