---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Run the tests with the clock ahead (HX-114)"
updated: 2026-12-23
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Huo 2.0 handoff: docs/huo-2-handoff.md
  All of T3 Code: docs/t3code-parity.md
  Task notes: docs/task-notes.md
  Team roadmap: docs/team-roadmap.md
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-23: HX-113: one frame for every page: the same bar at the top, one width, one filled button, no box inside a box ([rules](docs/design.md))
- 2026-12-23: HX-112: the helpers with the layout of Orca: how each stands in the side list, and its home beside its conversation ([how](docs/helpers.md#how-it-looks-hx-112))
- 2026-12-23: HX-111: six helpers to begin from, each with its job written; choosing one saves nothing ([how](docs/helpers.md#six-to-begin-from-hx-111))
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Huo 2.0 (HX)
- [ ] [HX-34] (Marco) Live check of the night of 2026-12-22, with the real Claude Code and Codex
  [Checks](docs/task-notes.md#hx-34)
- [ ] [HX-101] (Marco) Install the two apps, and make the key of the Android one
  [Steps](docs/task-notes.md#hx-101)
- [ ] [HX-99] (Marco) Decide: test each update in a copy apart
  [Why](docs/task-notes.md#hx-99)
- [ ] [HX-114] Run the tests with the clock ahead
  15 tests of usage expire in about a year; find such tests before they fail. [Which and how](docs/task-notes.md#hx-114)
  Recommended: claude-code, sonnet, medium
### Agents and orchestrator (AO)
- [ ] [AO-25] (Marco) Live check: Plan first with the real Claude Code and Codex (after: AO-07)
  [Plan](docs/agents-plan.md#ao-07)
- [ ] [AO-27] (Marco) Live check: a real worker request, approved on Telegram (after: AO-08)
  [Plan](docs/agents-plan.md#ao-08)
- [ ] [AO-28] (Marco) Live check: Send now in a real Claude chat (after: AO-11)
  [Plan](docs/agents-plan.md#ao-11)
- [ ] [AO-29] (Marco) Live check: a real Claude Code and Codex task's journal (after: AO-10)
  [Plan](docs/agents-plan.md#ao-10)
- [ ] [AO-31] (Marco) Live check: the lead amends a real objective's plan (after: AO-12)
  [Plan](docs/agents-plan.md#ao-12)
- [ ] [AO-32] (Marco) Live check: agent-guard stops a real task (after: AO-14)
  [Plan](docs/agents-plan.md#ao-14)
- [ ] [AO-33] (Marco) Live check: a goal on a named check (after: AO-13)
### Shift left (SL)
- [ ] [SL-02] (Marco) Live check: Shift left and Apply a global rule in a chat
### Workspace improvements (WS)
- [ ] [WS-10] Review execution signals on consented real cases (after: WS-09)
  [Checks](docs/task-notes.md#ws-10)
  Recommended: codex, gpt-6.2-sol, high
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) Run the four-agent read-only orchestration review with Claude (after: GN-93, GN-92)
### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-137] (Marco) Live check: OpenCode as worker and as reviewer (after: GN-135, GN-136)
  [Checks](docs/task-notes.md#gn-137)

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  [Checks](docs/task-notes.md#gn-106)
- [ ] [GN-182] (Marco) Live check per agent: folders beside it, an approved command, a child process (after: GN-179, GN-180, GN-181)
- [ ] [GN-213] (Marco) Decide: queue local tasks during a self-update check instead of a 503 (after: GN-212)
  [Checks](docs/task-notes.md#gn-213)
### Agent security (SE)
- [ ] [GN-204] Live check GN-200 with Codex and OpenCode in All permissions (after: GN-201)
  [Checks](docs/task-notes.md#gn-204)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-211] (Marco) Live check: inbox issue, Allow on Telegram, Claude Code in the sandbox, PR left open (after: GN-207)
  [Checks](docs/task-notes.md#gn-211)
### Learn section (LE)
- [ ] [LE-17] (Marco) Live check: run his course's blocks in the sandbox with Docker up (after: LE-07)
  [Checks](docs/task-notes.md#le-17)
- [ ] [LE-10] (Marco) Live check: an exercise corrected by the real Claude Code (after: LE-08)
  [Checks](docs/task-notes.md#le-10)
- [ ] [LE-25] (Marco) Live check: ask the helper while reading a real part (after: LE-24)
  [Checks](docs/task-notes.md#le-25)
- [ ] [LE-27] (Marco) Live check: give Readings the next thing he reads (after: LE-26)
  [Checks](docs/task-notes.md#le-27)
- [ ] [LE-11] Let a check name its glossary terms (after: LE-09)
  [Checks](docs/task-notes.md#le-11)
  Recommended: claude-code, sonnet, medium
- [ ] [LE-21] Read a part by sections, each a step (after: LE-20)
  [Checks](docs/task-notes.md#le-21)
- [ ] [LE-22] Python blocks he edits, checked by hidden tests (after: LE-07)
  [Checks](docs/task-notes.md#le-22)
### Team collaboration (TC)
- [ ] [TC-15] Add execution dashboard (after: TC-10, TC-02)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-16] Inspect graph and list (after: TC-15)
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
- 2026-12-23 (Marco): helpers after Orca's bots: Huo works out how their work stands, and they look around only when he turns it on ([why](docs/helpers.md)).
- 2026-12-23 (Marco): the logo is the green flame with the tail of a message and two eyes; every size comes from `huo-icon.svg` ([design](docs/design.md)).
- 2026-12-22 (Marco): a desktop app and an Android app, told of each change; they are a shell (Electron, Kotlin) around the same pages ([contract](docs/apps.md)).
- 2026-12-20 (Marco): shift left (check > skill > repo > global > nota); Huo writes a global rule only on his click ([docs](docs/shift-left.md)).
- 2026-12-20 (Marco): next come new capabilities for the orchestrator and the agents, launched until 01:00 while quota lasts ([plan](docs/agents-plan.md)).
- 2026-12-16 (Marco): the anti-CSRF form tokens are kept in files in the data folder (`csrf-token`, `login-csrf-token`) so a restart does not break open pages; delete a file to get a new token.
- 2026-12-16 (Marco): the local AI gets its own folder, Desktop\IA-local, a local git repository (no GitHub token); there write_file and run_command run without asking; its commands get internet only when he turns it on for a conversation.
- 2026-12-14 (Marco): tasks may open as many subagents as they need; Huo only tells him on Telegram (first one, then once past a threshold, default 3) and never blocks or changes the task ([docs](docs/subagent-notices.md)).

## Log
- 2026-12-23 (claude-code): HX-113: `.page-head`, `.page-tabs`, `.empty-state` in pages-frame.css, `m.up`, the heads of 14 templates, `marks` of a debate; tests/test_hx113_frame.py
- 2026-12-23 (claude-code): HX-112: aide-parts.js, aide-home.js, workbench-aide.js, aides.css, chat-list.js (`dressAide`), `/api/aides?words=1`; tests/test_hx112_look.py
- 2026-12-23 (claude-code): HX-111: aide_starts.py, aides.js (`write`, the empty page), routes/aides.py (`usual`); tests/test_hx111_starts.py, test_hx111_pages.py
- 2026-12-23 (claude-code): HX-110: aide_looks.py, routes/looks.py, routes/aides.py (look, proposals), `aide_proposals`, `recurring_templates.look`, aides.js; tests/test_hx110_proposals.py, test_hx110_pages.py
- 2026-12-23 (claude-code): HX-109: `recurring_templates.aide_id`, recurring.py (`_careful`), hooks.py (`opened`, `settled`), routes/aides.py (times), aides.js; tests/test_hx109_by_themselves.py, test_hx109_pages.py
- 2026-12-23 (claude-code): HX-108: aides.py, routes/aides.py, aides.js, `chat_threads.aide_id`, note scope `aide:`; tests/test_hx108_aides.py, test_hx108_pages.py
