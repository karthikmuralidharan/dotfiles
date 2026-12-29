# Technical spec: structure and architecture

Write the technical spec only after the user approved the product page. Use
these six `###` headings in order under `## Technical spec`. Show what exists
today, what will change, and who needs to act on the change.

1. `### Decisions`: [settle the decisions](decisions.md) with the user first.
2. `### Architecture decision`: this file and the [design principles](design-principles.md).
3. `### Data models` and `### Interfaces`: [contracts](contracts.md).
4. `### Folder structure` and `### Workflows`: [workflows and plan](plan.md).

Then write the checklist under `## Plan`. `loop design-review` checks the format
and refuses a spec that does not pass.

## Architecture decision

Write a short walkthrough in plain English. Use headings that fit the change,
not a fixed table of design labels. Give a concrete example in each subsection.
For a short decision without subsections, give at least one example.

Explain these points where they fit in the walkthrough:

- Where the behavior connects to the existing system, and how the parts work
  together. Cite the affected callers and say what changes for them.
- What must remain true, which part enforces each rule, and where input is
  checked. Describe relevant failures and their effects.
- Why the approach fits the existing code, and what it costs. Refer to a
  decision by its ID, such as D-1. Do not repeat its alternatives here.

For example, an export design could use headings such as these:

```markdown
### Architecture decision

#### How an export works

The existing report route calls the export service. The service uses the
current file store.

For example, a CSV request passes the report ID to the export service.

#### What happens when input is invalid

The export service validates the report before writing a file.

For example, an empty report returns an error and creates no file.
```

This excerpt shows the format, not a complete design. Add the other details
that apply to the change.

The format check looks for examples.
Introduce an example with `For example`, `Example`, `Examples`, or `e.g.`.
A fenced code block also counts as an example. The check accepts the previous
table format too. The independent review checks whether the explanation and
examples cover the design.
