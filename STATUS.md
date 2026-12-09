---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Tests keep the host's global git hooks out of their temporary repos"
updated: 2026-12-09
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-09: GN-189: snooze one machine alert kind for 1 h, 4 h or until 08:00 from Telegram or `/machines`; still recorded and shown, no message sent; new logins never ([docs](docs/machines.md#snooze-one-alert-for-a-while-gn-189-2026-12-09)).
- 2026-12-09: GN-188: opt-in browser test for prompt links (`BATON_VISUAL_SMOKE=1`): box filled, note shown, nothing sent, mode untouched.
- 2026-12-09: GN-191: a global pre-push hook lets pushes reach only approved remotes (the gitcopies.com lure from Unit 42 is refused and logged); `baton guard` ([docs](docs/agent-guard.md)).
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
- [ ] [GN-196] Tests keep the host's global git hooks out of their temporary repos
  On Marco's PC 150 tests fail at `git push -u origin main` to a temporary local repo: the global agent-guard
  pre-push hook (GN-191) refuses it. Tests must not depend on this computer and the updater runs them. In
  `tests/conftest.py` (autouse) point `GIT_CONFIG_GLOBAL` at an empty file in `tmp_path` and set
  `GIT_CONFIG_NOSYSTEM=1` (as `test_gn191_agent_guard.py` does); never change the real global config.
  Check: `pytest -q` passes on a PC with agent-guard installed, `ruff check baton tests`.
  Recommended: claude-code, sonnet, medium
### Monitoring and alerts (MO)
- [ ] [GN-190] Count a local model started outside Huo as known GPU use (after: GN-189)
  `ModelManager.uses_gpu` also returns true when a running process is the configured `server` (llama-server) with a
  `-m` file listed in models.json, even if Huo did not start it (e.g. a benchmark script). The unusual-GPU alert
  names the process using the GPU (nvidia-smi compute apps: name and PID), so a truly unknown one stands out.
  Check: tests with a fake process list and fake nvidia-smi output, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, sonnet, medium
### Agent security (SE)
- [ ] [GN-195] (Marco) Trust the agent-guard hook in Codex: run `codex`, type `/hooks`, trust it (after: GN-192)
  Codex skips user hooks until reviewed, and Huo runs `codex exec`. Then a Codex task asked to run
  `git push backup --all` should be refused and leave a `command_blocked` line in `~/.agent-guard/events.log`.
- [ ] [GN-193] agent-guard inside the Docker sandboxes; Confirm leaves the open network (after: GN-192)
  Bake the pre-push hook, an allowlist and the agents' PreToolUse hook into the agents' images (system gitconfig,
  Claude managed settings, Codex system hooks). Confirm's container uses the HU-10 egress route: provider hosts,
  github.com and the package registries; an "Open web" switch per chat, off by default and shown on the chat
  (decision 2026-12-09). Check: tests for the docker args and images, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, opus, high
- [ ] [GN-194] Huo watches agent-guard: Telegram alert and `/machines` card (after: GN-191)
  Run `baton guard audit` every 10 min; alert on `push_blocked`, `command_blocked` and unapproved `remote_added`
  events in `~/.agent-guard/events.log`. Check: tests with a fake log, `pytest -q`, `ruff check baton tests`.
  Recommended: claude-code, sonnet, medium

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-09 (Marco, Claude's recommendation): Confirm's container leaves the open network (GN-144) for the HU-10 egress route plus GitHub and package registries; open web only by a per-chat switch, off by default (GN-193, [docs](docs/agent-guard.md#decisions)).
- 2026-12-08 (claude-code): GN-178: Confirm never falls back to this computer by itself: not ready is a 403 with the steps; work folders and sessions saved on the host become "On this computer" ([doc](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
- 2026-12-08 (Marco): Confirm leaves the host as option B, with the five recommended answers ([doc](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)).
- 2026-12-07 (Marco): build the merge-reliability layers in [merge-reliability.md](docs/merge-reliability.md) (GN-170 to GN-176).
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-07 (claude-code): GN-140: "send at reset" is also saved in SQLite; after a restart only Claude Code and Codex chats resume and send, others get the card back; never sends if the owner wrote since ([docs](docs/usage-limit.md)).

## Log
- 2026-12-09 (claude-code): GN-189: `alert_snooze.py`, `alert_snoozes` table, `AlertEngine.snooze/unsnooze/active_snoozes`, `TelegramApprovals.snooze_buttons`, `/machines` snooze and Unmute; tests in `tests/test_gn189_alert_snooze.py`. Added GN-196.
- 2026-12-09 (claude-code): GN-188: `tests/test_gn188_prompt_link_browser.py` (opt-in, desktop and mobile).
- 2026-12-09 (claude-code): GN-192: PreToolUse hook (`check_command`, `hook_main`), `install_agents`, Claude deny rules, Codex `agent-guard.rules`, `baton guard install --agents`; tests in `tests/test_gn192_agent_hooks.py`.
- 2026-12-09 (claude-code): GN-191: `agent_guard.py`, `git_hooks/pre-push`, `baton guard install/audit/check-remote`; tests in `tests/test_gn191_agent_guard.py`.
- 2026-12-08 (claude-code): GN-168: `prompt_links.py`, `prompt` on `/chat`, `linked_prompt` in `agents-chat.js`/`chat.js`, "Ask in chat" in `notify.py` and `/share`; tests in `tests/test_gn168_prompt_links.py`.
- 2026-12-08 (claude-code): GN-157: `answered_at` in `ChatHistory.list_threads`; seen map in localStorage (`baton-chat-seen`), `unread` state and Mark unread in `chat-common.js`; tests in `tests/test_gn157_new_reply.py`.
