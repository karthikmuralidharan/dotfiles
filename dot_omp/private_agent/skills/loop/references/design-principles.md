# Design principles

- **Favor additive integration.** Keep existing callers working through a
  stable boundary. If a caller must change, name it and explain why.
- **Compose through a stable contract.** Keep the same input and output shape
  when units wrap or replace each other. A second variant can use the same
  boundary without edits to the first variant or its callers.
- **Isolate behavior.** Keep shared state and I/O out of the unit where
  practical. Make independent instances and local tests possible.
- **Name the invariant and its owner.** Give each rule one owner. Show how
  the model, schema, or boundary check enforces it. Validate input where it
  enters the system.
- **Make order explicit.** If the outcome depends on order, state the order and
  the reason for it. Show that order in the workflow.
- **Measure the impact.** Cite repository code or reference searches for the
  caller count. Identify unverified external consumers before approval.
- **Verify the public behavior.** Use the production entry point and real
  in-repo collaborators. Follow the [integration verification](integration-testing.md) guidance.

Use these mechanisms when they fit the boundary.

| Mechanism | Composes by | Add a variant by | Breaks down when |
| --- | --- | --- | --- |
| Interface seam | substitution | a new impl | the iface grows per impl |
| Injected func | substitution | another func | the signature widens |
| Decorator | wrapping | adding a layer | order starts to matter |
| Middleware | sequencing | appending a link | links share state |
| Pipeline stage | sequencing | inserting a stage | a stage reaches back |
| Strategy | substitution | a new strategy | strategies need peers |
| Ports/adapters | swapping edges | another adapter | core imports adapter |
| Event | fan-out | another subscriber | you need the reply |

Explain the cost of any rejected design that matters to this change. Common
costs include mode flags, hidden shared state, and wide interfaces. Also look
for inheritance that fixes how units combine and abstractions with one use.
Explain why a call needs asynchronous delivery before introducing an event.

For each boundary, name the behavior inside and outside its scope. Check
whether an existing contract fits before adding a new one. Separate policy from
infrastructure when that reduces coupling. Do not require a repository or a
generic interface without a reason. State how failures, concurrent operations,
and external dependencies affect the behavior. Explain how to test the policy
and its production integration. The independent [design review](design-review.md)
checks these decisions against the product spec and the codebase.
