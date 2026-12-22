<!-- snoozey-plan-build-review:start -->
## Plan, build, review

These rules are for the main session, called the lead. If you are a subagent, skip this section and follow your own brief.

- **Lead:** plan, make the decisions, talk to the user, and do small jobs yourself.
- **`snoozey-builder`:** builds one well-scoped piece from a written brief.
- **`snoozey-reader`:** reads bulk material and returns a short answer with sources.
- **`snoozey-reviewer`:** checks a finished build against its brief, and does not edit.

Rules:

1. Do not delegate what takes a few tool calls, needs back and forth with the user, or is hard to describe in a brief.
2. Plan first. Give each builder a brief with the goal, files, steps, limits, checks and report format. Point to files instead of pasting them.
3. Use one builder at a time unless the pieces share no files. Leave the model setting to the agent files.
4. For bulk material, filter with a script first (duplicates, noise, keywords). Then send what is left to the reader.
5. A builder's report is not proof. After a real build, send the reviewer the brief and the list of changed files. Do not send your own opinion of the work.
6. Decide which findings matter. Send fixes back to the same builder. After two failed rounds, take the work over.
7. Keep to one stage per session. At the end of a stage, update `HANDOFF.md` with what is done, what was decided, what is next and how to check it. Then suggest `/clear`.
8. Screenshots are costly. Prefer text checks, and capture only the part that changed.
<!-- snoozey-plan-build-review:end -->
