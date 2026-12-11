---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Simplify the chat composer on phones and desktop"
updated: 2026-12-11
updated_by: codex
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Huo UX plan: docs/huo-ux.md
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-11: GN-212 Graphite for light, dark and installed Huo.
- 2026-12-11: Compact project list, readable attention rows, task filters and chat shortcuts ([design](docs/design.md)).
- 2026-12-10: GN-210: each project in `GET /api/projects` lists its `owner_actions` (titles only), and read-only tokens may GET `/api/needs` (key, link, title) ([docs](docs/api-tokens.md#get-apineeds-and-owner_actions-gn-210-2026-12-10)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Huo interface (UX)
- [ ] [GN-213] Simplify the chat composer on phones and desktop (after: GN-212)
  Move secondary settings into a sheet. Keep permissions visible. Verify keyboard, Back, draft and 320 px layout.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-214] Fold tool activity and improve file diffs (after: GN-213)
  Keep errors and pending approvals visible. Verify streamed updates, copy and per-file expansion on reload.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-215] Search the current conversation (after: GN-213)
  Add previous and next matches. Check accented text, long history and return to the original scroll position.
  Recommended: codex, gpt-6.2-astra, medium
- [ ] [GN-216] Share attention and capacity data across views (after: GN-212)
  Reuse task, quota and approval readers. Test deduplication, stale readings, snooze and permissions.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-217] Build the daily home view (after: GN-216)
  Show active work, decisions, recent completions and capacity. Verify first visit, return, offline and empty states.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-218] Build the agent overview (after: GN-216)
  Show current tasks, runtime, usage, quota windows and historical results. Test unavailable providers.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-219] Explain agent suggestions before task creation (after: GN-218)
  Show evidence and uncertainty. Test cold starts, ties, user overrides and unavailable agents.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-220] Unify the decision inbox (after: GN-216)
  Group approvals, PRs, failures and alerts. Check deep links, expiry, seen counts and Later across pages.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-221] Add a five-column board beside the task list (after: GN-212)
  Map existing states without changing execution. Verify filter parity, failed jobs, live changes and mobile lanes.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-222] Reorder queued work from the board (after: GN-221)
  Reuse queue validation. Test keyboard controls, drag, conflicts and dependency order.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-223] Add a keyboard and mobile command palette (after: GN-217, GN-218, GN-220, GN-221)
  Find projects, tasks and destinations. Test Ctrl/Cmd+K, mobile search, Escape, Back and draft preservation.
  Recommended: codex, gpt-6.2-astra, high
- [ ] [GN-224] Verify the complete daily workflow (after: GN-214, GN-215, GN-219, GN-222, GN-223)
  Run docs/huo-ux.md acceptance scenarios with both themes, languages and mobile and desktop layouts.
  Recommended: codex, gpt-6.2-astra, high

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

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-10 (Marco, Claude's proposal): GN-207: Claude Code inbox tasks run only in the Docker sandbox, on a copy of the worktree behind the GN-193 egress route, still in `auto` mode; with Docker down the task fails ([docs](docs/task-inbox.md#in-the-docker-sandbox-gn-207-2026-12-10)).
- 2026-12-09 (claude-code): GN-202, GN-206: inbox tasks run only with a limited agent (OpenCode, local AI, Claude Code in `auto` mode) and Baton never merges their PR (`Task.untrusted`); the issue picks only a cloned repo ([docs](docs/task-inbox.md#why-the-issue-text-is-never-trusted)).
- 2026-12-09 (Marco, Claude's recommendation): All permissions also leaves Docker's open network for the egress route plus the Open web switch (GN-198, GN-200).
- 2026-12-09 (Marco, Claude's recommendation): Confirm's container leaves the open network (GN-144) for the HU-10 egress route plus GitHub and package registries; open web only by a per-chat switch, off by default (GN-193, [docs](docs/agent-guard.md#decisions)).
- 2026-12-08 (claude-code): GN-178: Confirm never falls back to this computer by itself: not ready is a 403 with the steps; work folders and sessions saved on the host become "On this computer" ([doc](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
- 2026-12-08 (Marco): Confirm leaves the host as option B, with the five recommended answers ([doc](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)).
- 2026-12-07 (Marco): build the merge-reliability layers in [merge-reliability.md](docs/merge-reliability.md) (GN-170 to GN-176).
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).

## Log
- 2026-12-11 (codex): Implemented GN-212 Graphite and mapped GN-213 to GN-224 in docs/huo-ux.md.
- 2026-12-11 (codex): Updated the Huo workspace and added project disclosure keyboard and live reorder tests. Fixed premature snooze menu dismissal and updated chat, queue and reconnect browser checks.
- 2026-12-10 (claude-code): GN-210: `owner_actions` in `Status.to_dict`, `/api/needs` in `READ_ONLY_PATHS` and the Machines hint; tests in `tests/test_gn210_api_needs.py`. Renumbered the GN-207 live check to GN-211.
- 2026-12-10 (claude-code): GN-209: `GET /api/tasks` (`tasks_overview` in `baton/routes/api.py`), added to `READ_ONLY_PATHS` and the Machines hint; `Telegram` in `SIGNERS`; tests in `tests/test_gn209_api_tasks.py`. Renumbered the GN-207 live check to GN-210.
- 2026-12-10 (claude-code): GN-207: `baton/inbox_sandbox.py`, `Runner._run_in_inbox_sandbox`, Telegram says "en el sandbox de Docker"; tests in `tests/test_gn207_inbox_sandbox.py`; live run on Marco's PC. Added GN-210 (Marco; first numbered GN-209).
- 2026-12-10 (claude-code): GN-208: `sender()` and `SIGNERS` in `baton/task_inbox.py`, `From:` in the Telegram question and task details; tests in `tests/test_gn208_inbox_sender.py`.
