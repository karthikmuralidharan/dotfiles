# Draft in the GitHub issue

Keep one local spec file, `.loop/spec.md`. The loop splits it at
`## Technical spec`:

- The issue body holds the product spec and the behaviour criteria.
- One follow-up comment holds the technical spec and the plan. The loop edits
  this comment in place.

## Push each version

```bash
loop draft push --title "Export reports"  # the first push creates the issue
loop draft push                           # each later push
loop draft comments                       # read the review comments
```

A push first renders every Mermaid diagram, and stops if one is broken. Fix the
diagram that the error names, then push again. Don't remove a diagram to pass.
If the error says that the renderer does not work, leave the diagrams alone and
tell the user. It needs `mise` and Chrome. The first run takes about a minute.

The issue has the `loop:draft` label until you publish the plan. To adopt an
existing issue, run `loop draft pull --gh <number>`. Read its sub-issues with
`loop sync list-subissues`, and keep the relevant content in the plan.

## Get the product page reviewed

Push the page, then stop and ask the user to review it on the issue. Address
each comment and push again. After the user approves the page in the session,
run `loop approve-product --note <summary>`.

Until then, a push updates only the page and holds the technical plan back. If
the page changes later, the user must review it again.

## Resolve an edit on GitHub

If someone edited the page or the plan comment on GitHub, the push stops and
shows the difference. Pull the live text into a new file, merge the edit into
the spec, and push again:

```bash
loop draft pull --body-file .loop/remote.md
```

If the plan was already approved, a changed issue needs a new design review and
a new approval. GitHub has no conditional update for issue text, so an edit in
the moment between the last check and the push can be lost.

If `loop where` reports UNAVAILABLE, check the access to GitHub and run it
again. Do not treat a missing answer as an unchanged issue.
