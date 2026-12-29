# Product one-pager

Draft this with the user before writing the technical spec. Keep the product
spec and its behaviour criteria to about one page.

## Build context before drafting

Read any existing issue and relevant docs. Inspect the current behavior. Look
up facts the repository can answer. Ask the user about choices that affect
scope, requirements, or expected behavior.

For brainstorming or unresolved product decisions, first
read and follow the installed `grill-me` skill. Use it to resolve open choices
in rounds. Do not reopen decisions the user has already settled. If the skill is
unavailable, ask the user before proceeding without it.

Record agreed answers in the one-pager and its behaviour criteria. If the
scope and requirements are already clear, draft the one-pager directly.

## Product spec

Start with one sentence that says who the feature is for and what they need to
accomplish.

- **Functional requirements.** State what the feature must do. Describe the
  main result and the failure behavior that matters to the user.
- **Non-functional requirements.** State the relevant performance, security,
  reliability, and usage limits. Use a measurable target when one applies.
  Mark open targets for review.

## Behaviour criteria

Write an observable checklist that a test can use. Start each item with a
unique ID, such as `BC-1:`. The plan and the evidence use these IDs. In each
item, use Given for the starting condition, When for the action, and Then for
the expected result. Describe what the caller can observe through the public
interface.

If a write can repeat, stop partway, or overlap another attempt, add criteria
for the cases that apply. State what remains after a failure and what the
caller sees after recovery.

For example, a failed report export can use this criterion.

- [ ] BC-1: Given a report with no rows, when a user exports it, then the app
  shows that the report is empty and creates no file.

## Markdown template

Use these headings in the shared draft.

```markdown
## Product spec

[Who needs this and what they need to accomplish.]

### Functional requirements

- [Required behavior or result.]

### Non-functional requirements

- [Relevant constraint and any agreed target.]

## Behaviour criteria

- [ ] BC-1: Given [starting condition], when [action], then [observable result].
```

## Review before approval

- Make sure the requirements reflect what the user agreed to.
- Make sure each criterion gives a test a clear expected result.
- The user reviews this page on the GitHub issue before the technical spec starts.
  Follow [draft in the GitHub issue](operations.md#draft-in-the-github-issue).
- Use the loop's [simple-English guidance](../SKILL.md#write-in-simple-english).
