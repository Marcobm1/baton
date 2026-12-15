---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Review execution signals on consented real cases"
updated: 2026-12-15
updated_by: chatgpt
open_source: true
tags: [tooling, ai-agents]
links:
  Task notes: docs/task-notes.md
  Team roadmap: docs/team-roadmap.md
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-14: A task whose agent opens subagents sends one Telegram notice (count, models, 5-hour and weekly quota) and at most one more past a threshold; the task page shows how many and the peak ([notes](docs/subagent-notices.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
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
- [x] [TC-01] 2026-12-15 Reconcile active objectives beyond the history limit
- [x] [TC-02] 2026-12-15 Serialize live refreshes and keep the latest state
- [x] [TC-03] 2026-12-15 Retry partial synthesis
- [x] [TC-04] 2026-12-15 Recover after restart
- [x] [TC-05] 2026-12-15 Save before notifying
- [ ] [TC-06] Paginate and time history (after: TC-01)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-07] Share idle streams (after: TC-02, TC-06)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [x] [TC-08] 2026-12-15 Append turns in place
- [ ] [TC-09] Refresh status and models (after: TC-06)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-10] Separate team navigation (after: TC-06)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-11] Build council wizard (after: TC-10)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-12] Explain team selection (after: TC-11, TC-09)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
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
- 2026-12-14 (Marco): tasks may open as many subagents as they need; Huo only tells him on Telegram (first one, then once past a threshold, default 3) and never blocks or changes the task ([docs](docs/subagent-notices.md)).
- 2026-12-13 (Marco, Claude's recommendation): LE-06: `python run` blocks run on this PC in a Docker container with no network, named by position and hash, never sent as code; not ready means Copy ([docs](docs/learning.md#runnable-python-blocks-le-07-2026-12-13)).
- 2026-12-13 (claude-code, Marco's DS-02): Paper and Night are Huo's only theme; every colour lives in `static/paper-night.css`, a test fails on any other ([docs](docs/design.md#paper-and-night-on-every-page-ds-02-2026-12-13)).
- 2026-12-13 (Marco): Learn gets its own look, Paper and Night, and the rest of Huo follows; progress shows seen and demonstrated ([docs](docs/learn-redesign.md)).
- 2026-12-13 (Marco): Learn section: content in a private folder outside Baton, Spanish with English terms, NumPy pilot first, open exercises corrected in the chat ([docs](docs/learning.md#decisions-marco-2026-12-13)).
- 2026-12-10 (Marco, Claude's proposal): GN-207: Claude Code inbox tasks run only in the Docker sandbox, on a copy of the worktree behind the GN-193 egress route, still in `auto` mode; with Docker down the task fails ([docs](docs/task-inbox.md#in-the-docker-sandbox-gn-207-2026-12-10)).
- 2026-12-09 (claude-code): GN-202, GN-206: inbox tasks run only with a limited agent (OpenCode, local AI, Claude Code in `auto` mode) and Baton never merges their PR (`Task.untrusted`); the issue picks only a cloned repo ([docs](docs/task-inbox.md#why-the-issue-text-is-never-trusted)).
- 2026-12-09 (Marco, Claude's recommendation): All permissions also leaves Docker's open network for the egress route plus the Open web switch (GN-198, GN-200).

## Log
- 2026-12-15 (chatgpt): TC-04 and TC-08 added approved recovery and incremental live transcripts ([details](docs/team-roadmap.md#session-recovery)). Pinned Town Hall #46.
- 2026-12-15 (chatgpt): TC-03 and TC-05 added partial result warnings, approved moderator retries and durable terminal events. Pinned Town Hall DV-02/03 ([notes](docs/team-roadmap.md#session-recovery)).
- 2026-12-15 (chatgpt): TC-01 and TC-02 cover older objectives and overlapping updates. Pinned Town Hall DV-01. TC-01 to TC-30 added. Moved task details to docs/task-notes.md ([plan](docs/team-roadmap.md)).
- 2026-12-14 (claude-code): GN-228. `subagents.py` (one place; Claude Code from stream-json, TODOs for Codex and Gemini), Claude task runs print stream-json read as text by `format_claude_log`, `Task.subagents`, two notices at most, threshold setting, task page line; GN-227 ticked.
