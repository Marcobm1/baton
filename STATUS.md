---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Patch review: line notes sent as a follow-up, \"Code only\" and change breakdown"
updated: 2026-12-08
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-08: GN-158: one Telegram line when a chat turn of 2+ minutes ends with no page open, a goal ends or the usage limit hits ("Chats" switch); "Mute this repo for 2 h / until tomorrow" ([docs](docs/chat-notifications.md)).
- 2026-12-08: GN-181: the local harness's approved `run_command` runs in a `--network=none` container with only the folder mounted; not ready refuses ([docs](docs/confirm-on-host.md#built-gn-181-2026-12-08)).
- 2026-12-08: GN-180: the mode chip has a third row, "On this computer" (never pre-selected, offered even when the container is not ready); work folders and saved host sessions show only it ([docs](docs/confirm-on-host.md#built-gn-180-2026-12-08)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)
### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-136] (Marco) Rebuild `baton-opencode-sandbox`, then sign in OpenCode Go with `baton sandbox-login opencode` (after: GN-133)
- [ ] [GN-137] (Marco) Live check: OpenCode as worker and as reviewer in one read-only objective (after: GN-135, GN-136)
  As GN-106, with Claude Code: the reviewer's verdict comes from OpenCode. Then Town Hall HU-17 can use OpenCode as its reviewer.

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  With Docker up and writes locked, run a read-only objective with a Codex worker and a Codex reviewer; the task log
  should end with `== Turns counted by Baton: N of cap` and the review should carry Codex's last message.
- [ ] [GN-182] (Marco) Live check per agent: two sibling folders, an approved command and a child process, a junction (after: GN-179, GN-180, GN-181)
### Merge reliability (MR)
### Ideas from T3 Code, third pass (T3)
- [ ] [GN-157] Chat list: "New reply" dot and Mark unread (after: GN-166)
- [x] [GN-158] 2026-12-08 Telegram when a long chat turn or goal ends; mute a repo for 2 h
  One Telegram line when a chat turn of 2+ minutes ends with no page watching it, a goal is met or blocked, or the usage limit hits, under the GN-117 settings plus a "Chats" switch; "Mute this repo for 2 h / until tomorrow" next to the permanent mute.
  Spec: the GN-158 row in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Check: `pytest -q` with a new `tests/test_gn158_*.py` (a long turn sends one line, a short one none, a timed mute silences and then lapses).
  Recommended: claude-code, opus, medium
- [ ] [GN-159] Patch review: line notes sent as a follow-up, "Code only" and change breakdown
  Tap a line number to add a note (per task and commit); "N notes · Ask the agent to fix these" opens a prefilled follow-up, never auto-sent; new-side line numbers; "All / Code only" and a breakdown. Spec: GN-159 row of [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Check: `pytest -q` with a new `tests/test_gn159_*.py`, `ruff check baton tests`, `baton check STATUS.md`.
  Recommended: claude-code, opus, medium
- [ ] [GN-161] Quota left on New task; "Run again at reset" for quota failures (after: GN-160)
- [ ] [GN-162] "Work on this PR" for any open PR on the project page
- [ ] [GN-163] Chat: the agent can ask questions with tappable options (after: GN-167)
- [ ] [GN-164] Chat: "Fork from here" and "Ask aside" (after: GN-166)
- [ ] [GN-165] Chat: fold finished turns into "Worked 4m · 14 steps" (after: GN-163)
- [ ] [GN-166] Chat: "Continue in…" another agent with a handoff; "Compact first, then send" (after: GN-165)
- [ ] [GN-168] Prompt links into chat and "Ask in chat" from Telegram and share (after: GN-166)
- [ ] [GN-169] "Investigate with an agent" for caught errors on /machines

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-08 (claude-code): GN-178: Confirm never falls back to this computer by itself: not ready is a 403 with the steps; work folders and sessions saved on the host become "On this computer" ([doc](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
- 2026-12-08 (Marco): Confirm leaves the host as option B, with the five recommended answers ([doc](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)).
- 2026-12-07 (Marco): build the merge-reliability layers in [merge-reliability.md](docs/merge-reliability.md) (GN-170 to GN-176).
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-07 (claude-code): GN-140: "send at reset" is also saved in SQLite; after a restart only Claude Code and Codex chats resume and send, others get the card back; never sends if the owner wrote since ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-116: the reset time of "send at reset" is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).

## Log
- 2026-12-08 (claude-code): GN-158: `chat_notify.py` (events -> `Notifier.notify_chat`), `viewing` around the chat event stream, `NotificationPreferences.chats/muted_until`, `/machines/notify/mute`; tests in `tests/test_gn158_chat_notify.py`.
- 2026-12-08 (claude-code): GN-181: `CommandSandbox` in `local_harness.py`, `sandbox_check_docker_command(read_only=False)`; tests in `tests/test_gn181_harness_command_container.py`; checked live: no DNS, no route, writes reach the folder.
- 2026-12-08 (claude-code): GN-179: Gemini and OpenCode in `CONTAINER_CONFIRM_AGENTS`, `AgentChats.confirm_setup`, `confirm_container_config`, `sandbox_docker_command(signin_volume=)`; tests in `tests/test_gn179_confirm_container.py`.
- 2026-12-08 (claude-code): GN-180: host radio, `hostOnly`/`applyPlace` in `agents-chat.js`, `data-work-folder`/`data-place` on the page; tests in `tests/test_gn180_mode_chip.py`.
- 2026-12-08 (claude-code): GN-178: mode `host`, `CONTAINER_CONFIRM_AGENTS`, `AgentChats.resolve_mode`, Codex `danger-full-access` + `untrusted` in the container, `chat_sessions.place`; tests in `tests/test_gn178_confirm_container.py`.
- 2026-12-08 (claude-code): GN-183: the send-at-reset test now schedules the reset 6 s ahead, so the timer cannot fire before `scheduled` is read (30 runs green).
