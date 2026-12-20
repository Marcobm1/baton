---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: A follow-up resumes the agent's own session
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
- 2026-12-20: A running task's agent asks with `baton ask "…" --option A --default A --wait 8m`; the question shows in Needs you, on the task page and on Telegram (one button per option), five a task, and the answer is only text for that task ([docs](docs/agents-plan.md#ao-04)).
- 2026-12-20: A running task's agent reports with `baton say progress|decision|milestone`; Huo reads its outbox as hostile input and the task page shows the progress line and "Decisions" ([docs](docs/agents-plan.md#ao-03)).
- 2026-12-20: A retried orchestration attempt gets the last reviewer's notes (summary, findings, masked end of failed checks, 2,000 characters) in one fenced untrusted block; its row says "Retried with the reviewer's notes" ([docs](docs/agents-plan.md#ao-01)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Agents and orchestrator (AO)
- [ ] [AO-02] A follow-up resumes the agent's own session
  First check with the installed CLIs whether `claude -p --resume <id>` works from another worktree and `codex exec` gives a resumable id (findings in the plan). Then keep it in `tasks.agent_session` and resume a same-agent follow-up, else today's prompt.
  Check: a fake CLI that records its arguments: the second run carries the id; a missing worktree or a failed resume falls back.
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
- [ ] [AO-09] Places per agent or model
  [Plan](docs/agents-plan.md#ao-09)
  Recommended: claude-code, opus, medium
- [ ] [AO-08] An agent asks for a worker; he approves
  [Plan](docs/agents-plan.md#ao-08)
  Recommended: claude-code, opus, high
- [ ] [AO-11] Send now without cutting the turn (Claude chats)
  [Plan](docs/agents-plan.md#ao-11)
  Recommended: claude-code, opus, medium
- [ ] [AO-10] What it was allowed, and what it did
  [Plan](docs/agents-plan.md#ao-10)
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
- 2026-12-20 (claude): AO-09, AO-08, AO-11, AO-10 enter the map.
- 2026-12-20 (claude-code): AO-04: `baton/task_questions.py` (`ask`, `parse`, `Desk`, `answer`), `baton ask`, `tasks.questions`, Needs you, "Questions" on the task page, `POST /tasks/{id}/questions/{qid}`, Telegram option buttons; `tests/test_ao04_questions.py`.
- 2026-12-20 (claude-code): AO-03: `baton/outbox.py` (`session`, `Follower`, `write`, `clean_text`), `baton say`, `tasks.reports`, progress line and "Decisions" on the task page; `tests/test_ao03_outbox.py`.
- 2026-12-20 (claude-code): AO-01: `baton/retry_notes.py` (`notes_text`, `block`, `previous_notes`), `_build_scoped_prompt(..., reviewer_notes)`, `PolicyExecutionBridge.review_verdicts`/`_notes_for`, `host_attempts.reviewer_notes`; `tests/test_ao01_retry_notes.py`.
- 2026-12-20 (claude): AO-02, AO-07, AO-05, AO-06 enter the map.
- 2026-12-20 (claude-code): TL-22: `baton/commit_text.py` (`commit_message`, `pr_body`, `size_line`, `strip_local_paths`), `failed_links` in `Hub.pull_state`, `GET /tasks/{id}/failed-logs`, `static/failed-logs.js`; `tests/test_tl22_commit_text.py`.
