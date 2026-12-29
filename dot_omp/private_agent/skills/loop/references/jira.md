# Sync GitHub to Jira

GitHub is the source of truth. The script changes only Jira and the links. It
needs the mapping in `.loop/config.json`, but no active loop run.

```bash
loop sync jira --gh 217 --dry-run      # show the differences
loop sync jira --gh 217                # correct them
loop sync jira --gh 217 --epic ENG-17  # also create missing tickets
```

1. Start with the dry run.
2. If tickets are missing, find the epic with `loop find-epic`. Show the user
   what the script will create, and get the approval first.
3. Run the command without `--dry-run`.

In a loop run, you can leave out `--gh`. `loop publish`, `loop open-pr`, and the
ship gate also run the script. After publishing, a Jira failure is only a
warning. After the PR merges, run `loop sync jira` once more to complete the
tickets. Do only the sync work that the user asked for.

## Map GitHub to Jira

The issue is a Story under the approved epic. Each sub-issue is a Sub-task of
that Story. Jira gets the title, the status, and a link.

```json
{
  "jira": {
    "site": "example.atlassian.net",
    "project": "ENG",
    "required": true,
    "types": {"issue": "Story", "subissue": "Sub-task"},
    "status": {"started": "In Progress", "completed": "Done"},
    "fields": [{"name": "Team", "value": "Platform"}]
  }
}
```

Only `site` and `project` are necessary. The other values show the defaults,
except `fields`, which is empty. Use `fields` for the fields that the project
requires on a new ticket. With `"required": false`, each approval states the
choice. Without a `jira` block, the loop never uses Jira.

- An open issue moves a new, waiting, or completed ticket to the started status.
  Other manual statuses, such as In Review, stay.
- A completed issue moves its ticket to the completed status.
- An issue that is closed as not planned only gives a warning.

## Recover from an unconfirmed create

The scripts record each create before they send it. After a lost response, wait
and repeat the same command. It finds the record and continues. If it cannot
find the record, it stops with an operation ID, because a second create could
make a duplicate. Jira search can lag, so repeat it once more. If you confirm on
GitHub or Jira that no record exists, run
`loop sync clear-unconfirmed --operation <id>`, and repeat the command.

The journal is shared by the worktrees of one clone. Publish a plan from one
clone only.
