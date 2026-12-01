---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: Tick a map task in its own project when its PR merges in another repo
updated: 2026-12-01
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-01: Queue: drag any queued row (mouse, or hold on a phone); the others slide aside and refused places show why ([how](docs/task-queue.md#dragging-a-row-2026-12-01)).
- 2026-12-01: GN-79: a blocked map task whose prerequisites are all queued or running offers "Queue after X" ([docs](docs/task-map-roadmap.md#tm-4-dependency-aware-runner--safe-chain-execution)).
- 2026-12-01: GN-78: the new-task form and the task page of a map task link "Back to map", focused on its card.
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Task map and STATUS.md (TM)
- [ ] [GN-80] Tick a map task in its own project when its PR merges in another repo
  HU-03 (Town Hall's map) was done in Marcobm1/baton (#171, #173) but stayed unticked, so it ran three times (#172).
  When a task with `status_project_id` merges, tick `status_task_id` in that project's STATUS.md with the date and PR
  link (reuse "Mark done", `github._tick_line`), and archive with `status compact`. On failure keep the button and say why.
  Refuse to launch a map task whose earlier run merged a PR, unless the owner confirms "Run again".
  Verify: tests with a fake second repo for the tick, a failed tick and the refused relaunch.
  Recommended: claude-code, opus, high

### Ideas from Orca and T3 Code (OR)
- [ ] [GN-81] Update the task list and the project inbox in place instead of reloading the page
  Fetch `data-live` parts, pause while typing/dragging, "Updated X ago · Retry" ([#1 of the review](docs/orca-t3code-review.md)). Verify: typed text survives.
  Recommended: claude-code, opus, high
- [ ] [GN-82] Show when the phone has lost Huo (after: GN-81)
  Status dot, "Last data X min ago", retry on return (#2). Verify: browser test dropping the server.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-83] Pending chat approvals in "Needs attention"
  Agent, waiting time, link; re-checked on open and answer (#3). Verify: listed, answered, expired.
  Recommended: claude-code, opus, high
- [ ] [GN-84] Read-only patch view on a task with a PR
  Per-file on demand, one column, tied to the shown commit, size limit (#4). Verify: fake PR, 360 px.
  Recommended: claude-code, opus, high
- [ ] [GN-85] Read the PR's state when a task page opens
  Checks, conflicts, merged/closed; no background watcher (#5). Verify: fake GitHub tests.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-86] "Continue" on a task whose PR is still open starts from the PR's head
  Today it starts from `origin/<base>` without the PR (#6). Verify: the worktree has the PR's commit.
  Recommended: claude-code, opus, high
- [ ] [GN-87] Empty states with a next step on Tasks, Projects, Chat, Town Hall and Quotas (#7)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-88] Accessibility of script-built menus and dialogs: keyboard, focus, 44 px targets (#8)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-89] Home-screen shortcuts in the manifest: New task, Chat, Quotas (#9)
  Recommended: claude-code, sonnet, low
- [ ] [GN-90] Section title and Project › Task in the phone's top bar (#10)
  Recommended: claude-code, sonnet, low
- [ ] [GN-93] (Marco) Add `Analisis=C:\IA\pruebas-opencode\analisis-orca-t3code` to BATON_WORK_FOLDERS, restart
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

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

- [ ] [GN-91] Self-update waits for Town Hall sessions; a restart marks cut sessions interrupted
  `reserve_update()` counts only queue tasks; a restart killed `b185da689e40` ([#11](docs/orca-t3code-review.md)). Verify: tests.
  Recommended: claude-code, opus, high
- [ ] [GN-92] Town Hall turn time limit on the form (120 s timed out DeepSeek and GLM every round)
  Default 120 s, up to 600 s, as `turn_timeout_seconds` ([#12](docs/orca-t3code-review.md)). Verify: form and engine tests.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-94] Say at once when an orchestration work folder can't be mounted (hard links)
  Check when the objective is created, name the files ([#13](docs/orca-t3code-review.md)). Verify: tests.
  Recommended: claude-code, sonnet, medium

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
- 2026-12-01 (claude-code): added GN-81 to GN-95 from a Town Hall review of Orca and T3 Code ([review](docs/orca-t3code-review.md)).
- 2026-12-01 (claude-code): whole-row drag for the task queue with Pointer Events, live preview and the server's rules shown before the drop (Marco's request).
- 2026-12-01 (claude-code): GN-79: `task_map.queue_after()` + `queue_after` in the map payload and stream; "Queue after X" on card, panel and menu reuses `/map/chain`; 3 tests in `tests/test_task_map.py`.
- 2026-12-01 (claude-code): GN-78: "Back to map" link (`/p/<project>?tab=map#<task>`) on `/tasks/new` and `/tasks/<id>` for map tasks; test in `tests/test_project_detail.py`.
- 2026-12-01 (claude-code): added GN-80 (tick a map task in its own project when its PR merges in another repo) after HU-03 ran three times.
- 2026-12-01 (claude-code): `/quotas`: uniform bar colour, stripes/ticks removed, `quotas.next_reset()` + `quotas.js` live countdown per provider, empty sparkline days hidden; 7 tests in `tests/test_quotas_page.py`.
