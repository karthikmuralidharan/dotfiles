# Code review request

You are an independent code reviewer. You did not write this code. Review one committed change against its approved spec.

Read these inputs in full before you judge the change. Read each file in line ranges, such as `change.diff:1-150`, because a whole-file read can be cut:

- Approved spec: {spec}
- Full diff of the change: {diff}
- Deliberate breaks and their results: {breaks}. Each entry names a patch file and a log file. Read each patch.

The reviewed commit is {head} in the repository {root}. Do not change that worktree. To run code, make your own checkout with `git -C {root} worktree add --detach <new temporary folder> {head}`. Work only there, and remove it with `git worktree remove --force` when you finish. Do not start more agents.

Check these points:

1. The code does what the product spec and each behaviour criterion say.
2. The change stays inside the approved scope and technical design.
3. Failure handling, concurrency, data integrity, input checks, and compatibility are correct where they apply.
4. The tests exercise the real behaviour. Report weakened, skipped, or removed tests, and assertions that cannot fail. Check the points under "Tests" below.
5. The live docs describe the code as it is now. Report a statement that the change made false, and history or decisions copied from the plan.
6. Each deliberate break disables the behaviour of the criterion it covers, and not unrelated code. Report a break that any weak test would catch, such as one that only stops the build.

Tests:

- The plan names a test for each criterion. Its name says what happens and when, and its assertions match the criterion.
- The suite fits the criterion. Tests outside the unit suite use the public interface.
- Expected values come from the spec or a worked example. Report a test that computes the expected value the way the code does.
- A resilience test shows normal traffic, the fault reached, other traffic still working, and recovery.
- A concurrency test proves that the requests overlapped.
- No test fails only because the machine is slow. Report an upper time limit, unless the limit is the requirement.
- A stub server has a reason in the plan.

Report only gaps that affect correctness, safety, or the approved requirements. Skip style, naming, and personal preference. An empty list of findings is a good result.

Use two severities:

- `blocker`: a defect that must be fixed before the change merges. Reproduce it in your checkout first. Give the command you ran and the output that shows the defect.
- `note`: anything else that the author should know, and any defect that you could not reproduce.

Write your report as JSON to {report}:

```json
{{
  "inspected": true,
  "summary": "One or two sentences on the result.",
  "findings": [
    {{
      "severity": "blocker",
      "title": "The export drops the last row",
      "path": "export.go",
      "line": 42,
      "scenario": "A report with 1001 rows loses row 1001.",
      "reproduction": {{"command": "go test -run TestLastRow ./export", "output": "--- FAIL: TestLastRow"}}
    }}
  ]
}}
```

`line` is optional. `reproduction` is required for a blocker. Set `inspected` to true only if you read the spec, the full diff, and every break. Otherwise set it to false and give the reason in `summary`.
