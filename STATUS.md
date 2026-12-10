---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Read-only API token for the Telegram assistant: GET-only access to the status endpoints"
updated: 2026-12-10
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-09: GN-206: inbox tasks may run Claude Code (Opus) in its restricted `auto` mode, never full permissions; PR still never merged ([docs](docs/task-inbox.md#claude-code-in-restricted-mode-gn-206-2026-12-09)).
- 2026-12-09: GN-201: GN-200 checked live in All permissions chats (Claude Code, pilot-sandbox): example.com 403, PyPI 200, `git remote add` refused; Open web on: example.com 200 ([docs](docs/agent-guard.md#all-permissions-gn-201-2026-12-09)).
- 2026-12-09: GN-202 (hub MD-02): task inbox: labelled GitHub issues from Muse and dots start only after Allow on Telegram, with a limited agent and the PR left open ([docs](docs/task-inbox.md)).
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
- [ ] [GN-205] Read-only API token for the Telegram assistant: GET-only access to the status endpoints
  A scoped Bearer token, stored only as a hash like the machine tokens and never `BATON_ACCESS_KEY`,
  that allows only GET `/api/projects`, `/api/quotas`, `/api/machines` and `/api/alerts`; created,
  listed and revoked from Huo. Tests: every other route and any POST answer 401. Needed by
  Marcobm1/asistente-telegram TG-02.
  Recommended: claude-code, opus, medium
- [ ] [GN-208] Task inbox: say who sent each issue (Muse, dots or Marco) on Telegram and in the task
  Muse and dots open issues through their GitHub apps as Marco's own account (`Marcobm1`), so the author
  login cannot tell them apart. Read an optional last line `— Muse` / `— dots` from the issue body, show it
  as "From: Muse" in the Telegram question and the task details (plain text, never trusted for anything
  else), and document the signature line in docs/task-inbox.md. Tests: signed, unsigned, forged markup.
  Recommended: claude-code, opus, medium
### Agent security (SE)
- [ ] [GN-204] Live check GN-200 with Codex and OpenCode in All permissions (after: GN-201)
  As GN-201 (docs/agent-guard.md#all-permissions-gn-201-2026-12-09), with Docker up: open All permissions chats through
  `AgentChats.create(mode="full", open_web=...)` for Codex and for OpenCode with a local model (llama-server running) on
  `Marcobm1/pilot-sandbox`; off: example.com 403, PyPI 200, the model still answers (OpenCode through `--forward`); on: example.com 200.
  Also switch Open web on in a running chat (new container, line in the chat). Record the table in docs/agent-guard.md.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-207] Run inbox Claude Code tasks in the Docker sandbox with the closed egress route (after: GN-206)
  Proposal in docs/task-inbox.md#why-not-the-docker-sandbox-yet-proposed-as-gn-207: a policy-free sandbox path in
  `Runner._run_agent` for `Task.untrusted` (worktree-only mount, Claude sign-in volume, GN-193 egress route opened
  and closed, container stopped on cancel; Docker down = task fails, never runs on the PC). Needs Marco's OK first.
  Recommended: claude-code, opus, high

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-09 (claude-code): GN-202, GN-206: inbox tasks run only with a limited agent (OpenCode, local AI, Claude Code in `auto` mode) and Baton never merges their PR (`Task.untrusted`); the issue picks only a cloned repo ([docs](docs/task-inbox.md#why-the-issue-text-is-never-trusted)).
- 2026-12-09 (Marco, Claude's recommendation): All permissions also leaves Docker's open network for the egress route plus the Open web switch (GN-198, GN-200).
- 2026-12-09 (Marco, Claude's recommendation): Confirm's container leaves the open network (GN-144) for the HU-10 egress route plus GitHub and package registries; open web only by a per-chat switch, off by default (GN-193, [docs](docs/agent-guard.md#decisions)).
- 2026-12-08 (claude-code): GN-178: Confirm never falls back to this computer by itself: not ready is a 403 with the steps; work folders and sessions saved on the host become "On this computer" ([doc](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
- 2026-12-08 (Marco): Confirm leaves the host as option B, with the five recommended answers ([doc](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)).
- 2026-12-07 (Marco): build the merge-reliability layers in [merge-reliability.md](docs/merge-reliability.md) (GN-170 to GN-176).
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).

## Log
- 2026-12-10 (claude-code): GN-203 ticked (inbox open, Deny tested, Allow untried); GN-208 added: show who sent an inbox issue.
- 2026-12-09 (claude-code): GN-206: `BATON_INBOX_AGENT=claude-code` runs `--permission-mode auto` (forced by `Task.untrusted` in `build_agent_cmd`), `BATON_INBOX_EFFORT`; agent and model on Telegram; tests in `tests/test_gn206_inbox_claude.py`. Added GN-207.
- 2026-12-09 (claude-code): GN-136 and GN-195 ticked: Marco did both on 2026-12-09 afternoon.
- 2026-12-09 (claude-code): GN-205 added: read-only API token for the Telegram assistant (its TG-02).
- 2026-12-09 (claude-code): GN-201: live check of GN-200 in All permissions chats (Claude Code, Sonnet), with and without Open web, plus the chip and badge in Chromium; table in docs/agent-guard.md. Added GN-204.
- 2026-12-09 (claude-code): GN-202 (hub MD-02): `task_inbox.py`, Allow / Deny buttons in `telegram_approvals.py`, `Task.untrusted` (never merged), `BATON_INBOX_*`; tests in `tests/test_gn202_task_inbox.py`. Added GN-203.
