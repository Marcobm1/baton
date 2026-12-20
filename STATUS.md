---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Read answers from the top; big pastes as documents"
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
- 2026-12-20: Boot check after a self-update: a smoke step builds the new app first; `baton watchdog` rolls back, restarts and sends one Telegram line if the new commit never answers ([docs](docs/self-update.md#boot-check-and-rollback-after-the-restart-tl-10-2026-12-20)).
- 2026-12-20: After a restart, a task waiting on its open PR goes on with checks, review and merge (no agent); an interrupted parent's chain waits for "Continue from the branch" instead of being cancelled ([docs](docs/auto-merge.md#after-a-restart-finish-the-work-tl-09-2026-12-20)).
- 2026-12-20: Needs you counts only pull requests still open: every minute up to 5 unsettled PRs are read; merged sets `merged`, closed sets `pr_closed`, neither counts or is read again ([docs](docs/auto-merge.md#pull-requests-that-settle-by-themselves-gn-229-2026-12-20)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Level with T3 Code (TL)
- [ ] [TL-11] Read answers from the top; big pastes as documents
  [Plan](docs/t3code-review-4.md#tl-11)
  Recommended: claude-code, opus, high
- [ ] [TL-12] Toasts that wait, Undo, tab state
  [Plan](docs/t3code-review-4.md#tl-12)
  Recommended: claude-code, opus, medium
- [ ] [TL-13] A task cut by a restart goes on alone
  [Plan](docs/t3code-review-4.md#tl-13)
  Recommended: claude-code, opus, high
- [ ] [TL-14] Approvals say when they end; he sets how long
  [Plan](docs/t3code-review-4.md#tl-14)
  Recommended: claude-code, opus, medium
- [ ] [TL-15] Named checks from the task page
  [Plan](docs/t3code-review-4.md#tl-15)
  Recommended: claude-code, opus, high
- [ ] [TL-16] Recurring tasks: templates, schedule
  [Plan](docs/t3code-review-4.md#tl-16)
  Recommended: claude-code, opus, high
- [ ] [TL-17] Recurring tasks: conditions and Run now (after: TL-16)
  [Plan](docs/t3code-review-4.md#tl-17)
  Recommended: claude-code, opus, high
- [ ] [TL-18] Nothing secret leaves for Telegram
  [Plan](docs/t3code-review-4.md#tl-18)
  Recommended: claude-code, opus, medium
- [ ] [TL-19] Telegram opens the exact chat; approvals close
  [Plan](docs/t3code-review-4.md#tl-19)
  Recommended: claude-code, opus, high
- [ ] [TL-20] Cold-cache chip and quota left in chat
  [Plan](docs/t3code-review-4.md#tl-20)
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
- 2026-12-20 (Marco): approved G2, C5, G7, E8 ([plan](docs/t3code-review-4.md#second-batch)).
- 2026-12-16 (Marco): the anti-CSRF form tokens are kept in files in the data folder (`csrf-token`, `login-csrf-token`) so a restart does not break open pages; delete a file to get a new token.
- 2026-12-16 (Marco): the local AI gets its own folder, Desktop\IA-local, a local git repository (no GitHub token); there write_file and run_command run without asking; its commands get internet only when he turns it on for a conversation.
- 2026-12-14 (Marco): tasks may open as many subagents as they need; Huo only tells him on Telegram (first one, then once past a threshold, default 3) and never blocks or changes the task ([docs](docs/subagent-notices.md)).
- 2026-12-13 (claude-code, Marco's DS-02): Paper and Night are Huo's only theme; every colour lives in `static/paper-night.css`, a test fails on any other ([docs](docs/design.md#paper-and-night-on-every-page-ds-02-2026-12-13)).
- 2026-12-13 (Marco): Learn gets its own look, Paper and Night, and the rest of Huo follows; progress shows seen and demonstrated ([docs](docs/learn-redesign.md)).

## Log
- 2026-12-20 (claude): second T3 Code batch, TL-11 to TL-20.
- 2026-12-20 (claude-code): TL-10: `SelfUpdate.smoke()` (`SMOKE_SCRIPT`), `restart(boot_check=…)`, `start_watchdog` and `baton watchdog` (`baton/watchdog.py`, stdlib only; `stale_git_pins` moved there); `tests/test_tl10_boot_check.py`.
- 2026-12-20 (claude-code): TL-09: `Runner._resumable`/`_resume_pr` (threads started by `dispatch()`), `_merge_published` shared with `_run`, `INTERRUPTED_PARENT_WAIT` in the chain rule, `submit_batch` moves dependents to the continuation; `tests/test_tl09_resume_after_restart.py`.
- 2026-12-20 (claude-code): GN-229: `LeftOpenWatch.settle_pulls`, `Hub.pr_settle_state`, `pr_closed` column with `TaskStore.unsettled_pulls`/`settle_pull`; closed PRs leave the badge, Projects, the PR filter and the left-open sync; `tests/test_gn229_settle_pulls.py`.
- 2026-12-20 (claude-code): TL-06: `v3` session tokens carry the first sign-in; `renew_session_token` in the auth middleware (not after a route set the cookie); login hint; `tests/test_tl06_sliding_sign_in.py`.
- 2026-12-20 (claude-code): TL-07: `static/stream.js` `BatonStream`, `baton/sse.py` `PING` in the chat, task, map, orchestration and Town Hall streams; six scripts moved; `tests/test_tl07_stream.py`.
