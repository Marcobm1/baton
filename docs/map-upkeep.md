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

## On-demand cross-project review (GN-69)

Run `baton status review` for a read-only list. It uses the same GitHub
discovery as `baton index`, including separate projects in a hub repository.
On demand keeps OpenCode Go usage under the owner's control. Each run with
tasks and evidence to compare sends their text, including private project
entries, to `opencode-go/deepseek-v4.1-flash` through the native OpenCode CLI.

The model gets open agent tasks, checked tasks (including linked task archives),
recent deliveries, decisions and log entries. It returns references to entries
and a verdict of finished or obsolete. Baton checks that the task is open
and the cited entry belongs to another project, then prints its exact text
and a GitHub line link. The owner judges whether the evidence is sufficient.

For example, if the library records delivery of the app's shared exporter,
the list shows the app's open exporter task beside the library's delivery line.
Run `baton status review --interactive` for a fresh list and enter the number
of one task to mark done. Enter skips all proposals. Baton rechecks both
projects, then uses the usual version-checked GitHub write to date the tick
and advance `next`. This requires Contents write access to the target.
The commit records the verdict and evidence link, omitting the link when
it leads to a different private repository.
