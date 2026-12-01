---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: A way back to the map after launching a task from it
updated: 2026-12-01
updated_by: human
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-01: Quotas page: one colour for every bar, no stripes or ticks, bars show what is left, and a live countdown to each provider's next reset ([docs](docs/design.md)).
- 2026-12-01: GN-67: All permissions asks the agent's CLI whether it is signed in (`codex login status`, `claude auth status`, `agy models`) in a throwaway container, cached ([docs](docs/agents-chat.md#is-the-agent-signed-in-gn-67-2026-12-01)).
- 2026-12-01: Town Hall HU-03: orchestration interface on `/townhall` (objective and workspace, lead confirmation, mandate approval, live DAG, evidence, handoffs, override, Stop) ([docs](docs/orchestration-interface.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Task map and STATUS.md (TM)
- [ ] [GN-78] A way back to the map after launching a task from it
  Launching from the map goes to `/tasks/new`, then to `/tasks/<id>`; getting back takes Projects, the project, then Map.
  When a task has `status_project_id`, show a "Back to map" link to `/p/<project>` (focused on `status_task_id`) on the
  new-task form and the task page (desktop and phone). Verify: a test renders both pages with and without a map task.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-79] Queue a blocked task behind the running or queued tasks it waits for
  Today a task stays "blocked" until its `(after: …)` tasks are ticked. If every unfinished dependency is running or
  queued, offer "Queue after X": reuse `/map/chain` (it already links active runs as predecessors) so it starts only
  when they finish and merge. Repeat down a chain of 4. Verify: tests for chain preview/confirm and the map state.
  Recommended: claude-code, opus, high
- [ ] [GN-80] Tick a map task in its own project when its PR merges in another repo
  HU-03 (Town Hall's map) was done in Marcobm1/baton (#171, #173) but stayed unticked, so it ran three times (#172).
  When a task with `status_project_id` merges, tick `status_task_id` in that project's STATUS.md with the date and PR
  link (reuse "Mark done", `github._tick_line`), and archive with `status compact`. On failure keep the button and say why.
  Refuse to launch a map task whose earlier run merged a PR, unless the owner confirms "Run again".
  Verify: tests with a fake second repo for the tick, a failed tick and the refused relaunch.
  Recommended: claude-code, opus, high

### Tasks, agents and providers (AG)
- [ ] [GN-76] Resolve STATUS.md-only merge conflicts instead of leaving the PR open
  On 2026-11-30 GN-50 and GN-71 stopped at "405: merge conflicts": STATUS.md and the archives changed on main while they ran.
  When the only conflicts are STATUS.md and its archives, merge main into the branch, keep main's file, re-apply the task's own
  lines (its tick, new tasks, decision, log), run `baton status compact`, push, wait for green CI, merge. Other conflicts: as today.
  A new task ID that already exists on main gets the next free one (GN-71's GN-72 clashed). Verify with fake repos for each case.
  Recommended: claude-code, opus, high
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Re-read them on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)). If unchanged, turn off (do not
  remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the quota poll, behind one
  setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, claude-opus-5-5, high
- [ ] [GN-77] Flaky on Windows: after an approval times out, the goal sometimes sends one more turn
  `test_an_unanswered_approval_low_quota_or_a_closed_chat_stop_it` failed on windows-latest (PR #164): `automatic` was [(1, 5)].
  Find the race between the timeout and the goal's next-turn decision; fix the code if it is real, not only the test.
  Verify: the test passes 50 runs in a row on Windows.
  Recommended: codex, gpt-6.2-sol, high

### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-01 (claude-code): HU-03 records every orchestration decision as the server-side owner; mandates grant exactly the plan's capabilities, and those that change files stay locked until HU-04 (`BATON_ORCHESTRATION_WRITES=1`) ([docs](docs/orchestration-interface.md)).
- 2026-12-01 (antigravity): Town Hall HU-01 reuses Huo's single `TaskStore`/`Runner`, CH-07 thread links, and hardened Docker sandbox with `tasks.policy_key`, enforcing DS-03 checks 3–6 against `host_mandates` and unconditionally disabling auto-merge ([docs](docs/orchestration-bridge.md)).
- 2026-11-30: GN-71: detailed Telegram task reports; Short / Detailed on /machines ([how](docs/machines.md#detailed-telegram-task-reports-gn-71-2026-11-30)).
- 2026-11-30: what only grows leaves `STATUS.md`: `baton status compact` moves finished tasks to `docs/tasks-done.md` (Baton still reads them), decisions past 8 to `docs/decisions.md`, older log lines to `docs/history.md` ([why](docs/status-size.md)).
- 2026-11-30 (Marco asked): the map is split by theme (TM, SB, AG, UI, TH, MA, CH) instead of one General group; task IDs keep their old prefix so links elsewhere still work.
- 2026-11-30 (Marco): Gemini's uses that Google's terms may not allow stay as they are until 2026-12-03 (no Gemini quota until then); if the terms are unchanged, they are switched off, not removed (GN-66).
- 2026-11-29 (Marco): Baton may give a terminal agent a tool of its own through MCP. The first one only shows Codex's plan; a tool that does something needs a new decision ([docs/security.md](docs/security.md)).
- 2026-11-27 (Marco): The task map lives in `STATUS.md` under `## Next` (groups, IDs, `(after: …)`, indented subtasks). No stored coordinates; progress counts top-level tasks, archived ones included.

## Log
- 2026-12-01 (claude-code): added GN-80 (tick a map task in its own project when its PR merges in another repo) after HU-03 ran three times.
- 2026-12-01 (claude-code): `/quotas`: uniform bar colour, stripes/ticks removed, `quotas.next_reset()` + `quotas.js` live countdown per provider, empty sparkline days hidden; 7 tests in `tests/test_quotas_page.py`.
- 2026-12-01 (claude-code): added GN-78 (back to the map after launching) and GN-79 (queue a blocked task behind running ones) under a new TM group.
- 2026-12-01 (codex): GN-72 added persistent manual queue order and bulk actions with chain and stale-page checks; tested desktop drag and phone arrows ([docs](docs/task-queue.md)).
- 2026-12-01 (claude-code): GN-67: `sandbox_setup()` asks each CLI in a throwaway container whether it is signed in (5 min cache for yes, 20 s for no); a new `signin_check` step when it cannot ask; 19 tests in `tests/test_sandbox_signin.py`.
- 2026-12-01 (claude-code): HU-03 second pass: the work-folder path now has its own end-to-end, auth and CSRF tests (file evidence, escaped model file names, SSE end, Stop, no `.git`); 19 orchestration tests.
