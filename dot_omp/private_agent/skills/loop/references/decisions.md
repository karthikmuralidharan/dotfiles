# Settle the technical decisions

This step opens the discussion of every technical plan. Do it after the user
approved the product page, and before you write the rest of the technical spec.

## Grill the design with the user

1. Read the code that the change affects. List the choices that would change the
   design, such as the owner of the data, a public interface, the behaviour on
   failure, a new dependency, the rollout, or a cost that is hard to undo.
2. Answer what you can from the code and the docs. Do not ask the user for facts
   that you can look up. Do not reopen the product page.
3. For the choices that remain, read and follow the installed `grill-me` skill.
   Ask in rounds, and recommend an answer for each question. Use failure
   scenarios to test the answers. If the skill is unavailable, ask the user
   before proceeding without it.
4. Stop when no open choice would change the design. If you found no real
   trade-off, tell the user so, and ask if they see one.

If a scenario shows that a behaviour criterion is missing, add it to the product
page. The user must then approve that page again.

## Record the outcome

Start the technical spec with this section. Do not copy the questions and
answers.

```markdown
### Decisions

#### D-1: Where a failed export is retried

- **Choice** The exporter retries, and its callers do not.
- **Why** Only the exporter knows if a file was already saved.
- **Rejected** A retry in each route, because two routes could save the report twice.
- **Decided by** User

#### Assumptions

- The store rejects a duplicate ID. **If wrong** a retry saves the report twice.
```

- **Decided by** is `User` or `Agent`. Write `User` only if the user chose it in
  the session. An open decision has no valid value, so settle it first.
- If a decision relies on another one, add `- **Depends on** D-1`. If D-1
  changes, check the dependent decisions too.
- **Assumptions** is optional. List only what you could not check.
- If the change needs no decision, write `No decisions.` and the reason on the
  same line.

`loop design-review` refuses an incomplete record. After the review passes, the
loop lists the decisions marked `Agent`. Show them to the user with the plan.

If a later finding needs a new choice, ask the user and record it here. Then
write the rest of the [technical spec](technical-spec.md).
