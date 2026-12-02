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

## A task that runs in another repository (GN-80)

Decision, 2026-12-01.

**Need.** Town Hall's HU-03 lived on Town Hall's map but its work belonged in
`Marcobm1/baton` (`Repo:` line). Its agent worked in a worktree of Baton, so it
could only edit Baton's `STATUS.md`: HU-03 merged (#171, #173) yet stayed
unticked on Town Hall's map, so it came up as next and ran three times (#172).

**What changed.**

- When a map task's pull request merges and its project's `STATUS.md` is in
  another repository, Baton ticks it there itself (`tick_in_project` in
  `baton/review_merge.py`, `Hub.tick_map_task` in `baton/github.py`). This
  happens after Baton's own merge and also when Baton finds that the owner
  merged a PR it left open. Same-repository tasks tick themselves in their PR,
  as before.
- The tick is the one "Mark done" makes (date after the ID, `next` moved on,
  `updated_by: baton`), plus a link to the PR after the title, e.g.
  `- [x] [HU-03] 2026-12-01 Map ([Marcobm1/baton#171](…)) (after: HU-02)`.
  `status compact` then moves it to `docs/tasks-done.md`.
- If the tick fails (no write access, branch protection, the branch keeps
  moving), the merge stands; the task's result says why ("Could not tick HU-03
  in the STATUS.md of …: … Use Mark done.") and the **Mark done** button stays
  on the task page and on the map.
- Launching a map task again when an earlier run already merged a PR is
  refused unless the owner confirms **Run again**: a required checkbox on the
  new-task form, and the map's queue dialog names the merged PR and turns its
  button into "Run again". The server checks it too (409 without it).

**Why one commit through Git's objects.** The tick and the archive change up to
four files (`STATUS.md` and the three archives). The Contents API writes one
file per commit, so a failure halfway would leave a ticked task in the archive
and still open in `STATUS.md`. Building a tree and a commit, then moving the
branch only if nobody pushed meanwhile (`force: false`), changes all or
nothing. If the branch moved, Baton reads it again and retries once.

**Why the link is sometimes missing.** As in the cross-project review (GN-69),
a different repository may have a different audience: a PR in a private
repository (or one Baton cannot see) is not linked; the tick keeps the date.

## "Continue" on a map task (GN-97)

Decision, 2026-12-02.

**Need.** "Continue" on a finished task opens the new-task form with the
original's repository, agent and report, but it dropped the task's map link
(`status_project_id`, `status_task_id`). The follow-up then looked like an
unrelated task: it was not ticked on merge (GN-80), the map did not show its
item as running, and "Queue after" on a later item started that item again
next to the follow-up.

**What changed.** When the original was a map task and its item is still open
on its project's map (unchecked, not owner-only, still runs in that
repository), the form carries the link as hidden fields, like a launch from the
map. The server then applies the usual map checks: one queued or running run
per item, and "Run again" if an earlier run already merged. The agent, model
and effort are only preselected from the original; the owner can pick another
agent for the follow-up. If the item is no longer open, the form says so and
the follow-up runs as an ordinary task.
