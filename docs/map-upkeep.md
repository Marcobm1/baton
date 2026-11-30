# Keeping the task map current

Decision, 2026-11-30 (GN-68).

**Need.** An agent that finished a task ticked only its own item and drafted
the next one. Nobody looked at the rest of `## Next`, so tasks that another
piece of work had already done, or made pointless, stayed open on the map.
Example: Town Hall's orchestration plan was drafted without Huo's chat workers
(CH-07), finished the same day in another repository.

**What changed.** The instructions Baton appends to every task
(`NEXT_TASK_REQUEST` in `baton/agents.py`) and the agent rules in `AGENTS.md`
and `docs/AGENT_INSTRUCTIONS.md` now ask the finishing agent to compare the
other unchecked tasks with what it just did:

- tick a task its work finished, made obsolete or duplicated, with the date and
  a reason: `- [x] [AP-03] YYYY-MM-DD Obsolete: covered by AP-02`;
- fix dependencies its work made wrong;
- leave owner-only tasks and unrelated tasks alone;
- report every such change as a `Map:` bullet under `Changes:`.

**Why at the end of each task and not a separate review run.** The finishing
agent knows exactly what changed and already has `STATUS.md` open, so the check
costs a few hundred tokens. A separate review after every task would spend a
whole agent run, usually to find nothing.

**Why tick instead of delete.** Claude Code, Codex and Gemini tasks merge
without a review. A deleted task leaves no trace if an agent was wrong; a ticked
one with a reason can be reopened, and GN-64 archives finished tasks anyway.
`Map:` goes under `Changes:` so the structured report on the task page shows it
without a new section in the parser.

**Limit.** An agent sees only its own repository. Work in one project that
finishes or changes a task in another is not caught here. GN-69 (later) is a
periodic review across all projects with a cheap model.
