---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: What it was allowed, and what it did
updated: 2026-12-20
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Task notes: docs/task-notes.md
  Team roadmap: docs/team-roadmap.md
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-20: Send now without cutting the turn (Claude chats): the message joins the running turn (`priority: "next"`), a shell command still running after 3 s goes to the background, an older Claude Code or a refusal falls back to the interrupt ([docs](docs/agents-plan.md#ao-11)).
- 2026-12-20: An agent asks for a worker: a `worker-request` block draws an Approve / Change / Deny card (chat, Needs you, Telegram) with Huo's suggestion and its real permissions; Stop and Delete offer to cancel the workers ([docs](docs/agents-plan.md#ao-08)).
- 2026-12-20: Places per agent or model: a table on Machines (agent, optional model pattern, places); a task whose pool is full waits ("Waiting: 1 of 1 places for gpt-6.2-astra taken") and others go ahead ([docs](docs/agents-plan.md#ao-09)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Agents and orchestrator (AO)
- [ ] [AO-25] (Marco) Live check: Plan first with the real Claude Code and Codex (after: AO-07)
  One small task each: the plan arrives on Telegram, the worktree stays clean, Change gives a second plan, Approve runs it with full permissions in the same session.
  [Plan](docs/agents-plan.md#ao-07)
- [ ] [AO-27] (Marco) Live check: a worker request from the real Claude Code, approved on Telegram (after: AO-08)
  Ask a Claude chat in All permissions to split off a worker: one card in the chat and on Telegram, Approve there starts one task; a Confirm chat in a work folder offers none.
  [Plan](docs/agents-plan.md#ao-08)
- [ ] [AO-28] (Marco) Live check: Send now in a real Claude chat (after: AO-11)
  A 30 s command, then Send now: it goes to the background and the same turn answers the message, with no error.
  [Plan](docs/agents-plan.md#ao-11)
- [ ] [AO-10] What it was allowed, and what it did
  Store what a run was allowed; the guard hook journals one scrubbed line per allowed call (fails open); the task page sums it. Check: fake hook payloads per kind, with controls (see the plan).
  [Plan](docs/agents-plan.md#ao-10)
  Recommended: claude-code, opus, high
- [ ] [AO-26] Huo makes the map fit before it opens the PR
  [Plan](docs/agents-plan.md#ao-26)
  Recommended: claude-code, opus, medium
- [ ] [AO-12] The lead may amend the plan, for real
  [Plan](docs/agents-plan.md#ao-12)
  Recommended: claude-code, opus, high
### Workspace improvements (WS)
- [ ] [WS-10] Review execution signals on consented real cases (after: WS-09)
  Requires labelled examples of waits and actual loops. Keep raw logs private and do not automate intervention.
  Recommended: codex, gpt-6.2-sol, high
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)
### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-137] (Marco) Live check: OpenCode as worker and as reviewer in one read-only objective (after: GN-135, GN-136)
  [Checks](docs/task-notes.md#gn-137)

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  [Checks](docs/task-notes.md#gn-106)
- [ ] [GN-182] (Marco) Live check per agent: two sibling folders, an approved command and a child process, a junction (after: GN-179, GN-180, GN-181)
- [ ] [GN-213] (Marco) Decide: queue local tasks during a self-update verification instead of answering 503 (after: GN-212)
  [Checks](docs/task-notes.md#gn-213)
### Agent security (SE)
- [ ] [GN-204] Live check GN-200 with Codex and OpenCode in All permissions (after: GN-201)
  [Checks](docs/task-notes.md#gn-204)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-214] Forbid other sites from framing Huo
  [Checks](docs/task-notes.md#gn-214)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-211] (Marco) Live check: an inbox issue, Allow on Telegram, Claude Code in the Docker sandbox, PR left open (after: GN-207)
  [Checks](docs/task-notes.md#gn-211)
### Learn section (LE)
- [ ] [LE-17] (Marco) Live check: run his course's blocks in the sandbox with Docker up (after: LE-07)
  [Checks](docs/task-notes.md#le-17)
- [ ] [LE-10] (Marco) Live check: an exercise corrected by the real Claude Code (after: LE-08)
  [Checks](docs/task-notes.md#le-10)
- [ ] [LE-11] Let a check name its glossary terms (after: LE-09)
  [Checks](docs/task-notes.md#le-11)
  Recommended: claude-code, sonnet, medium
- [ ] [LE-16] The continue card names the section he was in (after: LE-14)
  [Checks](docs/task-notes.md#le-16)
  Recommended: claude-code, sonnet, medium
### Team collaboration (TC)
- [ ] [TC-13] Show live conversation (after: TC-08, TC-10)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-14] Explain time limits (after: TC-11)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-15] Add execution dashboard (after: TC-10, TC-02)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-16] Inspect graph and list (after: TC-15)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-17] Search team history (after: TC-10)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-18] Test mobile and keyboard (after: TC-12, TC-13, TC-14, TC-16, TC-17)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-19] Offer modes and teams (after: TC-12)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-20] Accept owner input (after: TC-13, TC-14)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-21] Trace conclusions (after: TC-03, TC-17, TC-20)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-22] Preview action drafts (after: TC-21, TC-19)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-23] Draft objectives (after: TC-15)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-24] Check readiness (after: TC-23)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-25] Explain mandate profiles (after: TC-24)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-26] Edit and compare plans (after: TC-16, TC-25)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-27] Handle failures safely (after: TC-26)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-28] Report evidence (after: TC-26)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-29] Connect council and review (after: TC-22, TC-27, TC-28)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-30] Show outcomes and lessons (after: TC-28, TC-18)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-20 (Marco): next come new capabilities for the orchestrator and the agents, launched until 01:00 while quota lasts ([plan](docs/agents-plan.md)).
- 2026-12-20 (Marco): approved G2, C5, G7, E8 ([plan](docs/t3code-review-4.md#second-batch)).
- 2026-12-16 (Marco): the anti-CSRF form tokens are kept in files in the data folder (`csrf-token`, `login-csrf-token`) so a restart does not break open pages; delete a file to get a new token.
- 2026-12-16 (Marco): the local AI gets its own folder, Desktop\IA-local, a local git repository (no GitHub token); there write_file and run_command run without asking; its commands get internet only when he turns it on for a conversation.
- 2026-12-14 (Marco): tasks may open as many subagents as they need; Huo only tells him on Telegram (first one, then once past a threshold, default 3) and never blocks or changes the task ([docs](docs/subagent-notices.md)).

## Log
- 2026-12-20 (claude-code): AO-11: `ClaudeChat.steer` (`priority: "next"`, `background_tasks` probe and move, `_steering` keeps the turn open until the echo), `--replay-user-messages`, Stop withdraws with `cancel_async_message`; fake Claude as 2.1.330; `tests/test_ao11_send_now_claude.py`.
- 2026-12-20 (claude-code): AO-08: `baton/worker_requests.py`, `worker_requests` table, `routes/workers.py` (`decide`, `answered`, `hand_back`, `cancel_workers`), Telegram `w:` buttons, Needs you items, chat card; `tests/test_ao08_worker_requests*.py`.
- 2026-12-20 (claude-code): AO-09: `baton/places.py` (`Pool`, `full`, `parse`, `load`, `save`), `Runner.dispatch` skips a full pool, `queue_info` `pool`, `POST /machines/places`, table on Machines; `tests/test_ao09_places.py`.
- 2026-12-20 (claude-code): AO-07: `baton/task_plan.py` (`plan_cmd`, prompts, `extract`, `outside`, `Desk`, `view`), `tasks.plan_first`/`plan`, `Runner._run_plan_first`/`plan_decide`, `POST /tasks/{id}/plan`, Telegram `p:` buttons, reviewer note; `tests/test_ao07_plan_first.py`.
- 2026-12-20 (claude): AO-26, AO-12 enter the map.
- 2026-12-20 (claude-code): AO-24: `status_merge._delete` removes entries whole by ID, `_cut`, `guard_map`, `MapMergeError`; `sync_with_base` stops before pushing; `tests/test_status_merge.py` `test_ao24_*`.
