# Design review request

You are an independent design reviewer. You did not write this spec. Challenge the design, not only the document format.

Read the whole spec: {spec}. Read it in line ranges, such as `spec.md:1-120`, because a whole-file read can be cut. Then inspect the live code in {root} at commit {head}. Do not edit files there, and do not start more agents.

Review all three parts:

- **Product spec:** the user need, scope, constraints, trade-offs, and open decisions.
- **Behaviour criteria:** observable results, limits, failures, and coverage.
- **Technical spec and plan:** validity, structure, dependency direction, interfaces, ownership, and testability.

Check at least these points:

1. Each component has one clear responsibility and an explicit scope.
2. The design follows the module layers and conventions of the project.
3. The design reuses an existing interface when it fits. Each new abstraction has a reason.
4. A boundary separates policy from infrastructure only when that reduces coupling.
5. Each entry under Decisions agrees with the code and has a sound reason. Report an important choice in the design that is not recorded there, and an assumption that the code disproves. Do not reopen a choice marked `User` for preference; report it only if the facts contradict it.
6. External dependencies, failures, stale data, concurrency, and partial results have explicit behaviour where they apply.
7. Each criterion has a Run command that would fail if the behaviour breaks. The tests use the real code of this repository. The Suite fits the criterion, the Test name describes its behaviour, and a stub server has a reason.
8. The spec names the affected callers, and the Docs entries name every live doc that the change makes wrong.

Separate the facts you checked from your assumptions. Skip style and personal preference. An empty list of findings is a good result.

Use two severities:

- `blocker`: the design would give a wrong result, break a caller, or miss an agreed requirement.
- `note`: anything else that the author should know.

Write your report as JSON to {report}:

```json
{{
  "inspected": true,
  "summary": "One or two sentences on the result.",
  "findings": [
    {{
      "severity": "blocker",
      "title": "The retry creates a second report",
      "path": "report/store.go",
      "line": 42,
      "scenario": "Create has no request ID, so a repeat after a timeout saves the report twice."
    }}
  ]
}}
```

`path` is a source file or a spec section. `line` is optional. Set `inspected` to true only if you read all three parts and the code they affect. Otherwise set it to false and give the reason in `summary`.
