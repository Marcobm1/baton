---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: A retry is told what the reviewer found
updated: 2026-12-20
updated_by: claude
open_source: true
tags: [tooling, ai-agents]
links:
  Task notes: docs/task-notes.md
  Team roadmap: docs/team-roadmap.md
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-20: Commits and PRs carry the agent's Summary, Changes (and Checks in the PR) plus "Code +80 −10 · Tests +120", without local paths; the prompt folds under `<details>`. Failed checks link to their job and "Show the end of the log" loads it on demand ([docs](docs/t3code-review-4.md#tl-22)).
- 2026-12-20: A running task's page shows "4 files · +60 −9 so far" and a folding file list, read from its own worktree at most every 15 s and only while the page is in front ([docs](docs/live-changes.md)).
- 2026-12-20: Chat: "May be cold · 240k tokens · Compact first / Keep" beside Send once Claude's prompt cache has expired (also for a closed chat), and "9 % left · resets 14:00" beside the model ([docs](docs/chat-cold-cache.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Agents and orchestrator (AO)
- [ ] [AO-01] A retry is told what the reviewer found
  An orchestration attempt above the first gets one fenced block of untrusted reviewer notes in its prompt (`workflow_bridge._build_scoped_prompt`): last verdict's summary, findings, masked failed-check output, 2,000 characters at most; its row says "Retried with the reviewer's notes".
  Check: unit test of the prompt builder with a stored rejected verdict (findings there, a secret masked, attempt 1 without the block).
  [Plan](docs/agents-plan.md#ao-01)
  Recommended: claude-code, opus, medium
- [ ] [AO-03] A running task reports progress and decisions
  [Plan](docs/agents-plan.md#ao-03)
  Recommended: claude-code, opus, high
- [ ] [AO-04] A task asks him a question while it runs (after: AO-03)
  [Plan](docs/agents-plan.md#ao-04)
  Recommended: claude-code, opus, high
- [ ] [AO-02] A follow-up resumes the agent's own session
  [Plan](docs/agents-plan.md#ao-02)
  Recommended: claude-code, opus, high
- [ ] [AO-07] Plan first, approve on the phone (after: AO-02)
  [Plan](docs/agents-plan.md#ao-07)
  Recommended: claude-code, opus, high
- [ ] [AO-05] What each task cost
  [Plan](docs/agents-plan.md#ao-05)
  Recommended: claude-code, opus, high
- [ ] [AO-06] Who delivers working code (after: AO-05)
  [Plan](docs/agents-plan.md#ao-06)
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
- 2026-12-13 (claude-code, Marco's DS-02): Paper and Night are Huo's only theme; every colour lives in `static/paper-night.css`, a test fails on any other ([docs](docs/design.md#paper-and-night-on-every-page-ds-02-2026-12-13)).
- 2026-12-13 (Marco): Learn gets its own look, Paper and Night, and the rest of Huo follows; progress shows seen and demonstrated ([docs](docs/learn-redesign.md)).

## Log
- 2026-12-20 (claude): AO-02, AO-07, AO-05, AO-06 enter the map.
- 2026-12-20 (claude-code): TL-22: `baton/commit_text.py` (`commit_message`, `pr_body`, `size_line`, `strip_local_paths`), `failed_links` in `Hub.pull_state`, `GET /tasks/{id}/failed-logs`, `static/failed-logs.js`; `tests/test_tl22_commit_text.py`.
- 2026-12-20 (claude-code): TL-21: `baton/live_changes.py` (`LiveChanges`, `read`, `parse`), `changes` in `/api/tasks/{id}/events`, `#task-changes` in `task.html`; `tests/test_tl21_live_changes.py`.
- 2026-12-20 (claude): agents and orchestrator plan (five readers); first AO tasks in the map.
- 2026-12-20 (claude-code): TL-20: `ContextState.note_cache`/`cache_answered`/`cache_state`, cache on Claude's `done` and in `chat_threads.cache`, `baton/chat_quota.py`, `GET /api/chat-quota`, two composer chips; `tests/test_tl20_cold_cache.py`.
- 2026-12-20 (claude-code): TL-19: `thread_id` in chat/approval notices, `Notifier.chat_link`/`open_chat_row`/`permission_settled`, `TelegramApprovals.sent`/`settle` (`editMessageText`), `AgentChats(on_permission_done=…)`; `tests/test_tl19_telegram_close.py`.
