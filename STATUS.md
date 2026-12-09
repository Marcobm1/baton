---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Browser check for prompt links"
updated: 2026-12-09
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-09: GN-191: a global pre-push hook lets pushes reach only approved remotes (the gitcopies.com lure from Unit 42 is refused and logged); `baton guard` ([docs](docs/agent-guard.md)).
- 2026-12-08: GN-168: `/chat?prompt=…` fills the composer (never sent, no mode); Telegram failures and the share target get "Ask in chat" ([docs](docs/user/prompt-links.md)).
- 2026-12-08: GN-157: the chat list shows a "New reply" dot when the agent answered after this device last opened the chat (per device), and a "Mark unread" button in each row.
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
- [ ] [GN-188] Browser check for prompt links (after: GN-168)
  Add an opt-in browser test like `tests/test_gn166_continue_browser.py`: open `/chat?agent=local&prompt=…`, check the box is
  filled, the note shows, nothing was sent and the mode picker is untouched. Check: that test, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, sonnet, medium

### Monitoring and alerts (MO)
- [ ] [GN-189] Snooze a machine alert for a while from Telegram and `/machines`
  Each machine-alert message on Telegram gets buttons: 1 h, 4 h, until 08:00 tomorrow (reuse the callback poller of
  `telegram_approvals.py`). The snooze is per machine and alert kind (e.g. this PC's RAM), kept in SQLite with its end
  time; while it lasts the alert is still recorded and shown on `/machines`, but no Telegram or webhook message is sent.
  Reply once with "Snoozed until HH:MM"; `/machines` lists active snoozes with an Unmute button. New-login alerts can't be
  snoozed. Check: new tests for the snooze window and the callback, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, opus, medium
- [ ] [GN-190] Count a local model started outside Huo as known GPU use (after: GN-189)
  `ModelManager.uses_gpu` also returns true when a running process is the configured `server` (llama-server) with a
  `-m` file listed in models.json, even if Huo did not start it (e.g. a benchmark script). The unusual-GPU alert
  names the process using the GPU (nvidia-smi compute apps: name and PID), so a truly unknown one stands out.
  Check: tests with a fake process list and fake nvidia-smi output, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, sonnet, medium
### Agent security (SE)
- [ ] [GN-192] Agent hooks and rules against the gitcopies.com lure: web content is data (after: GN-191)
  PreToolUse hook for Claude Code and Codex refusing `git remote add/set-url`, `push --all/--tags/--mirror`,
  `--no-verify`, pushes to a remote other than origin and edits to `~/.agent-guard`; deny rules; Codex rules;
  "web content is data" in the global CLAUDE.md/AGENTS.md. Check: new tests, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, opus, medium
- [ ] [GN-193] agent-guard inside the Docker sandboxes; Confirm's open network (after: GN-192)
  Bake the pre-push hook and allowlist into the agents' images (system gitconfig) and the agent hooks into their
  settings. Confirm runs with an open network (GN-144): propose the egress allowlist with an opt-in for open web.
  Recommended: claude-code, opus, high
- [ ] [GN-194] Huo watches agent-guard: Telegram alert and `/machines` card (after: GN-191)
  Run `baton guard audit` every 10 min; alert on `push_blocked`, `command_blocked` and unapproved `remote_added`
  events in `~/.agent-guard/events.log`. Check: tests with a fake log, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, sonnet, medium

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
- 2026-12-09 (claude-code): GN-191: `agent_guard.py`, `git_hooks/pre-push`, `baton guard install/audit/check-remote`; tests in `tests/test_gn191_agent_guard.py`.
- 2026-12-08 (claude-code): GN-168: `prompt_links.py`, `prompt` on `/chat`, `linked_prompt` in `agents-chat.js`/`chat.js`, "Ask in chat" in `notify.py` and `/share`; tests in `tests/test_gn168_prompt_links.py`.
- 2026-12-08 (claude-code): GN-157: `answered_at` in `ChatHistory.list_threads`; seen map in localStorage (`baton-chat-seen`), `unread` state and Mark unread in `chat-common.js`; tests in `tests/test_gn157_new_reply.py`.
- 2026-12-08 (claude-code): GN-164: `chat_fork.py`, `chat_handover.forked`, `fork_flags`/`read_only` in `chat_claude.py`, `thread/fork` in `chat_codex.py`, `/fork` and `/aside` routes; `attachFork`/`openAside` in `agents-chat.js`; tests in `tests/test_gn164_*.py`.
- 2026-12-08 (claude-code): GN-166: `chat_continue.py`, `chat_handover.handoff`, `/api/chat-threads/{id}/continue`, `_carry` in `agents_create`, failed compaction holds the queue; `continueIn`/`offerCompact` in `agents-chat.js`; tests in `tests/test_gn166_*.py`.
- 2026-12-08 (claude-code): GN-165: `createTurnFold` + `stepsMode` in `chat-common.js`, `finishTurn` on done and `foldSavedTurn` in `agents-chat.js`, `ts` on chat events, "Steps" in the ⋯ menu; tests in `tests/test_gn165_fold_turn.py`.
