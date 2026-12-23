---
name: grill-me
description: "Use for brainstorming, ideation, or exploring an idea. Interview the user to stress-test plans, decisions, and designs."
---

# Grill me

Adapted for OMP from Matt Pocock's [grilling skill](https://github.com/mattpocock/skills/tree/main/skills/productivity/grilling), revision `1fffdf0c54d934d4cde43044cdf7477ec5284dfd`.

Interview the user until you reach a shared understanding. Map the idea as a design tree. Each decision branches into decisions that depend on it.

Work in rounds. The frontier contains decisions whose prerequisites are settled. Ask the frontier questions that can be answered now. Recommend an answer for each question, then wait for the user before the next round. Do not reopen settled decisions.

Use OMP's `ask` tool for related choices. Ask at most four questions per round. Give each question two to four distinct options. Use the tool's `recommended` field for the recommended option. The tool adds the recommendation label.

After each round, update the tree. Ask dependent questions only after their prerequisites are settled. If more than four questions are ready, ask the remaining questions in a later round.

Find facts from the environment yourself. Do not ask the user for facts you can inspect. Follow the session's delegation rules when using subagents. Ask the user for decisions and preferences.

When the open decisions are settled or the user asks to stop, finish. Summarize the agreed direction. Do not implement it until the user confirms the shared understanding.
