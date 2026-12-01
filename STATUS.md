---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "All permissions: check that the agent is signed in, not only that its volume exists"
updated: 2026-12-01
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-01: Town Hall HU-03: orchestration interface on `/townhall` (objective and workspace, lead confirmation, mandate approval, live DAG, evidence, handoffs, override, Stop), tested on a repository and a work folder ([docs](docs/orchestration-interface.md)).
- 2026-12-01: Town Hall HU-01: policy-aware execution bridge (`PolicyExecutionBridge`) on Huo's queue and Docker sandbox enforcing DS-03 checks 3–6 ([docs](docs/orchestration-bridge.md)).
- 2026-12-01: GN-49: `/tasks/new` and `/townhall` 115 -> 9 ms, no 1.6 s wait when model lists expire, `/machines` poll 137 -> 79 ms ([table](docs/performance.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Security and sandbox (SB)
- [ ] [GN-67] All permissions: check that the agent is signed in, not only that its volume exists
  `sandbox_setup()` reports a CLI ready when its auth volume exists. On 2026-11-30 Codex's volume
  existed after an unfinished `codex login --device-auth` (no `auth.json`): Huo offered All
  permissions and the turn failed with 401. Ask the CLI itself (`codex login status`, the Claude
  and agy equivalents) in a throwaway container, cached for a few minutes; never read the files.
  Verify: an empty volume shows the login step on the page. Recommended: claude-code, claude-opus-5-5, medium
### Tasks, agents and providers (AG)
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Re-read them on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)). If unchanged, turn off (do not
  remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the quota poll, behind one
  setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, claude-opus-5-5, high
- [ ] [GN-72] Select queued tasks on /tasks and reorder them by hand
  Bulk priority, top, bottom and cancel; ↑/↓ and drag with a stored `queue_rank`; chains keep their order.
  Spec and checks: [docs/task-queue.md](docs/task-queue.md#planned-select-and-reorder-queued-tasks-gn-72).
  Recommended: claude-code, opus, medium
- [ ] [GN-76] Resolve STATUS.md-only merge conflicts instead of leaving the PR open
  On 2026-11-30 GN-50 and GN-71 stopped at "405: merge conflicts": STATUS.md and the archives changed on main while they ran.
  When the only conflicts are STATUS.md and its archives, merge main into the branch, keep main's file, re-apply the task's own
  lines (its tick, new tasks, decision, log), run `baton status compact`, push, wait for green CI, merge. Other conflicts: as today.
  A new task ID that already exists on main gets the next free one (GN-71's GN-72 clashed). Verify with fake repos for each case.
  Recommended: claude-code, opus, high
- [ ] [GN-77] Flaky on Windows: after an approval times out, the goal sometimes sends one more turn
  `test_an_unanswered_approval_low_quota_or_a_closed_chat_stop_it` failed on windows-latest (PR #164): `automatic` was [(1, 5)].
  Find the race between the timeout and the goal's next-turn decision; fix the code if it is real, not only the test.
  Verify: the test passes 50 runs in a row on Windows.
  Recommended: codex, gpt-6.2-sol, high
### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-71)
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
- 2026-12-01 (claude-code): HU-03 retry: work folder end to end (file evidence with SHA-256, refused out-of-scope write shown as text, SSE, Stop); auth, CSRF and phone tests now run for a repository and a work folder (21 tests).
- 2026-12-01 (claude-code): HU-03: `baton/orchestration.py`, `/townhall/orchestrations/*` pages, SSE and `orchestration.js` on the HU-01 bridge; `ai-townhall` pin to `a286e37` (HU-02); 17 tests incl. auth, CSRF, XSS, SSE and phone layout.
- 2026-12-01 (antigravity): HU-01 added `PolicyExecutionBridge` on Huo's queue and Docker sandbox (DS-03 checks 3–6, AttemptKey dedup, cancellation, CH-07 thread fence, no auto-merge) and bumped `ai-townhall` pin to `6d162dd`.
- 2026-12-01 (antigravity): closed GN-73 (`townhall` PR #16) and GN-74 (`proyectos` PR #9) in STATUS.md and compacted finished tasks.
- 2026-12-01 (codex): GN-69: on-demand cross-project review lists linked evidence and asks before ticking a task. Verified preview, acceptance and stale proposals with two fake projects ([usage](docs/map-upkeep.md)).
- 2026-12-01 (claude-code): GN-49 (retried after power loss): reviewed the WIP, measured every page and API (`scripts/bench_pages.py`); cached CLI lookups off the event loop, stale-while-revalidate model lists, no second nvidia-smi per poll.
