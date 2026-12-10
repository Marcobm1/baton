---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Live check GN-200 with Codex and OpenCode in All permissions"
updated: 2026-12-10
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-10: GN-209: read-only tokens may also GET `/api/tasks` (running, queued with place, last 10 finished; allow-listed fields, no prompt, logs or paths); `— Telegram` inbox signature ([docs](docs/api-tokens.md#get-apitasks-gn-209-2026-12-10)).
- 2026-12-10: GN-207: Claude Code inbox tasks run in the Docker sandbox (copy of the worktree, GN-193 egress route, `auto` mode); Docker down = task fails, never on the PC; verified live ([docs](docs/task-inbox.md#in-the-docker-sandbox-gn-207-2026-12-10)).
- 2026-12-10: GN-208: an inbox issue's optional last line `— Muse` / `— dots` shows as "From: Muse" on Telegram and in the task; plain text, never trusted ([docs](docs/task-inbox.md#who-sent-it-the-signature-line-gn-208-2026-12-10)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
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
- [ ] [GN-210] (Marco) Live check: an inbox issue, Allow on Telegram, Claude Code in the Docker sandbox, PR left open (after: GN-207)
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
- 2026-12-10 (claude-code): GN-209: `GET /api/tasks` (`tasks_overview` in `baton/routes/api.py`), added to `READ_ONLY_PATHS` and the Machines hint; `Telegram` in `SIGNERS`; tests in `tests/test_gn209_api_tasks.py`. Renumbered the GN-207 live check to GN-210.
- 2026-12-10 (claude-code): GN-207: `baton/inbox_sandbox.py`, `Runner._run_in_inbox_sandbox`, Telegram says "en el sandbox de Docker"; tests in `tests/test_gn207_inbox_sandbox.py`; live run on Marco's PC. Added GN-210 (Marco; first numbered GN-209).
- 2026-12-10 (claude-code): GN-208: `sender()` and `SIGNERS` in `baton/task_inbox.py`, `From:` in the Telegram question and task details; tests in `tests/test_gn208_inbox_sender.py`.
- 2026-12-10 (claude-code): GN-205: `baton/api_tokens.py`, `api_tokens` table, Bearer check in `require_auth`, Read-only API tokens card on /machines; tests in `tests/test_gn205_api_tokens.py`.
- 2026-12-10 (claude-code): GN-203 ticked (inbox open, Deny tested, Allow untried); GN-208 added: show who sent an inbox issue.
- 2026-12-09 (claude-code): GN-206: `BATON_INBOX_AGENT=claude-code` runs `--permission-mode auto` (forced by `Task.untrusted` in `build_agent_cmd`), `BATON_INBOX_EFFORT`; agent and model on Telegram; tests in `tests/test_gn206_inbox_claude.py`. Added GN-207.
