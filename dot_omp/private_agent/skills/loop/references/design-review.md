# Independent design review

A fresh subagent reviews the spec before the user approves it. A self-check does
not replace this review.

1. Run `loop design-review`. It checks the format, renders the Mermaid diagrams,
   saves a read-only copy of the spec, and prints the path of a request file. The
   request holds all the review points, so you do not need to brief the reviewer.
2. Give the request file to a new `reviewer` subagent.
3. Run `loop record-design-review <agent id>`. It checks the report and prints
   each finding. The review passes only without blockers.

If the spec changes during the review, the record is refused. Start again with a
new review.

## Handle the findings

- Show every finding to the user.
- Fix all findings of a round together. Do not spend a round on one finding.
- For a note that you do not fix, tell the user the reason.
- If a finding needs a product decision, ask the user.
- If you think that a blocker is wrong, explain why and let the user decide. If
  the user agrees, ask the same reviewer to withdraw it and to update the
  report. Then record the review again.

A changed spec is a new version, and it needs a new review by a new subagent.

## Stop after three rounds

Each spec version is one round. The loop refuses a fourth. Then stop revising.
Show the user the open findings, what each round changed, and the decisions that
you need. If the user agrees to more rounds, run
`loop allow-retry --note <reason>`. An approval also clears the count.
