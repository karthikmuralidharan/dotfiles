# Approve and publish the plan

## Prepare the approval

1. Run `loop draft push`, so that the issue shows the reviewed spec. Read the
   comments with `loop draft comments`. If you change the spec, it needs a new
   design review.
2. If the repository uses Jira, find the epic. Check a given key with
   `loop find-epic --key <key>`. Otherwise, search with
   `loop find-epic <keywords>` and let the user select one. If Jira is optional,
   ask the user whether this task needs a ticket.
3. Write `.loop/scope.json`:

```json
{
  "jira": {"epic": "ENG-17"},
  "subissues": ["Add the report export", {"title": "Document CSV fields", "issue": 217}]
}
```

Use the titles of the plan items for new sub-issues. For an existing sub-issue,
give its exact title and number. Leave out `jira` if the repository has no Jira
mapping. For a task without a ticket, use `"jira": null`.

## Get one approval

Show the user the issue link, the sub-issues, the epic, the review findings, and
the decisions that you made yourself.
One approval covers all of them. After the user approves in the session, run
`loop approve --note <summary>`.

The command checks that the user reviewed this product page, that the issue
shows exactly this spec, that a design review passed for it, and that the epic
exists. If any of them changes later, the plan needs a new approval.

## Publish

Run `loop publish`. It creates the sub-issues and the Jira tickets, links them,
removes the draft label, and names the branch. Add `--slug <words>` to choose
the words in the branch name. Then it compares the plan with the sub-issues and
prints each difference.

If the command stops, fix the cause and run it again. It adds only what is
missing. If it stops at an unresolved create, follow
[the recovery steps](jira.md#recover-from-an-unconfirmed-create).

The branch starts with the Jira key, or with the issue number for a task without
a ticket. If the branch already has a remote branch or a PR under another name,
use a new local branch. To change the words later, run
`loop name-branch <words>`.
