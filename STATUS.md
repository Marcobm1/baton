---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Review execution signals on consented real cases"
updated: 2026-12-13
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-13: Self-update unblocked: the hanging browser test fixed, a time limit per test, browser tests in CI (GN-212).
- 2026-12-13: Learn section: course loader, `baton learn check` and an example course ([format](docs/learning.md#built-le-01-2026-12-13)).
- 2026-12-12: Task timelines, scope checks, weekly trends and an on-demand execution health page ([guide](docs/huo-roadmap.md)).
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
  As GN-106, with Claude Code: the reviewer's verdict comes from OpenCode. Then Town Hall HU-17 can use OpenCode as its reviewer.

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  With Docker up and writes locked, run a read-only objective with a Codex worker and a Codex reviewer; the task log
  should end with `== Turns counted by Baton: N of cap` and the review should carry Codex's last message.
- [ ] [GN-182] (Marco) Live check per agent: two sibling folders, an approved command and a child process, a junction (after: GN-179, GN-180, GN-181)
- [ ] [GN-213] (Marco) Decide: queue local tasks during a self-update verification instead of answering 503 (after: GN-212)
  Proposal and trade-offs in [self-update.md](docs/self-update.md#why-new-tasks-get-503-during-verification-and-a-proposal-gn-212-2026-12-13).
### Agent security (SE)
- [ ] [GN-204] Live check GN-200 with Codex and OpenCode in All permissions (after: GN-201)
  As GN-201 (docs/agent-guard.md#all-permissions-gn-201-2026-12-09), with Docker up: open All permissions chats through
  `AgentChats.create(mode="full", open_web=...)` for Codex and for OpenCode with a local model (llama-server running) on
  `Marcobm1/pilot-sandbox`; off: example.com 403, PyPI 200, the model still answers (OpenCode through `--forward`); on: example.com 200.
  Also switch Open web on in a running chat (new container, line in the chat). Record the table in docs/agent-guard.md.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-211] (Marco) Live check: an inbox issue, Allow on Telegram, Claude Code in the Docker sandbox, PR left open (after: GN-207)
  With Docker up and `BATON_INBOX_AGENT=claude-code`: the task log shows "Docker sandbox ready" and the egress hosts,
  the PR opens and is not merged. Then stop Docker and allow another issue: the task fails saying it is not ready.
### Learn section (LE)
- [ ] [LE-02] Learn pages: overview, subject, topic and parts (after: LE-01)
  Navigation entry only when the folder is set. Markdown with raw HTML off, the five callouts, fenced blocks shown as plain code for now.
  Read with `learning.load_course` (Built section of learning.md): render each `Markdown` block, never the rubric paths.
  Phone first, both languages, [design.md](docs/design.md). Playwright check at 380 px on the example course.
  Recommended: claude-code, opus, high
- [ ] [LE-03] Glossary popovers and library pages (after: LE-02)
  `[[id]]` opens a popover (tap, click, keyboard; closes with Escape). Library lists with filter, and the topics that cite each entry.
  Recommended: claude-code, opus, medium
- [ ] [LE-04] Inline checks, topic quiz and progress (after: LE-02)
  Graded in the page; answers and part progress in Baton's SQLite, never in the content folder. "Continue" on `/learn`. Soft gates only.
  Recommended: claude-code, opus, high
- [ ] [LE-05] Widgets in sandboxed frames (after: LE-02)
  Exactly the rules in [learning.md](docs/learning.md#security): path stays in the topic folder, no `allow-same-origin`, the CSP header,
  one accepted message shape. Tests for path escape and for the headers.
  Recommended: claude-code, opus, high
- [ ] [LE-06] (Marco) Decide where `python run` code executes (after: LE-05)
  Options and recommendation in [learning.md](docs/learning.md#open-decision-for-le-06-where-python-run-code-executes).
- [ ] [LE-07] Runnable Python blocks (after: LE-06)
  Recommended: claude-code, opus, high
- [ ] [LE-08] Reading checks and exercises corrected in the chat (after: LE-04)
  Submit from the page; a read-only agent gets statement, rubric and answer as data and returns the correction, saved with the attempt.
  The rubric never reaches the browser before a submission. Test that.
  Recommended: claude-code, opus, high
- [ ] [LE-09] Review queue with spaced repetition (after: LE-04)
  Missed questions and their glossary terms come back after 1, 3, 7, 16 and 35 days. `/learn/review` shows what is due.
  Recommended: claude-code, sonnet, medium

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-13 (Marco): Learn section: content in a private folder outside Baton, Spanish with English terms, NumPy pilot first, open exercises corrected in the chat ([docs](docs/learning.md#decisions-marco-2026-12-13)).
- 2026-12-10 (Marco, Claude's proposal): GN-207: Claude Code inbox tasks run only in the Docker sandbox, on a copy of the worktree behind the GN-193 egress route, still in `auto` mode; with Docker down the task fails ([docs](docs/task-inbox.md#in-the-docker-sandbox-gn-207-2026-12-10)).
- 2026-12-09 (claude-code): GN-202, GN-206: inbox tasks run only with a limited agent (OpenCode, local AI, Claude Code in `auto` mode) and Baton never merges their PR (`Task.untrusted`); the issue picks only a cloned repo ([docs](docs/task-inbox.md#why-the-issue-text-is-never-trusted)).
- 2026-12-09 (Marco, Claude's recommendation): All permissions also leaves Docker's open network for the egress route plus the Open web switch (GN-198, GN-200).
- 2026-12-09 (Marco, Claude's recommendation): Confirm's container leaves the open network (GN-144) for the HU-10 egress route plus GitHub and package registries; open web only by a per-chat switch, off by default (GN-193, [docs](docs/agent-guard.md#decisions)).
- 2026-12-08 (claude-code): GN-178: Confirm never falls back to this computer by itself: not ready is a 403 with the steps; work folders and sessions saved on the host become "On this computer" ([doc](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
- 2026-12-08 (Marco): Confirm leaves the host as option B, with the five recommended answers ([doc](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)).
- 2026-12-07 (Marco): build the merge-reliability layers in [merge-reliability.md](docs/merge-reliability.md) (GN-170 to GN-176).

## Log
- 2026-12-13 (claude-code): GN-212. Browser proxy leaves live streams pending, 180 s limit per test, CI `browser` job with Chromium ([testing.md](docs/testing.md#browser-tests-that-hung-the-self-update-gn-212-2026-12-13)).
- 2026-12-13 (claude-code): LE-01. `baton/learning.py`, `baton learn check`, `docs/learning-example/`, BATON_LEARNING_DIR; open points decided in docs/learning.md. Marco's course passes.
- 2026-12-13 (claude): Learn section designed with Marco: format and security rules in docs/learning.md, tasks LE-01 to LE-09. No code yet.
- 2026-12-12 (codex): WS-08 and WS-09. Compare saved task evidence with Git and CI when available. Diagnostics remain advisory. See tests/test_oversight.py.
- 2026-12-12 (codex): WS-07. Added read-only evidence and quota projections. No agent dispatch or changes to permissions. See tests/test_evidence.py.
- 2026-12-12 (codex): WS-04 through WS-06, including Spanish mobile checks. See [workspace guide](docs/huo-roadmap.md) and tests/test_workspace_daily.py. No changes to permission modes or owner-only work.
