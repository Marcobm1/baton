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
- 2026-12-09: GN-193: agent-guard baked into both sandbox images as root; Confirm's container reaches only its provider, GitHub and PyPI/npm, with a per-chat "Open web" switch, off by default ([docs](docs/agent-guard.md#inside-the-docker-sandboxes-gn-193-2026-12-09)).
- 2026-12-09: GN-194: Huo audits agent-guard every 10 min; refused pushes, blocked commands and unapproved new remotes alert on Telegram and `/machines`, never snoozable ([docs](docs/agent-guard.md#huo-watches-the-guard-gn-194-2026-12-09)).
- 2026-12-09: GN-189: snooze one machine alert kind for 1 h, 4 h or until 08:00 from Telegram or `/machines`; still recorded and shown, no message sent; new logins never ([docs](docs/machines.md#snooze-one-alert-for-a-while-gn-189-2026-12-09)).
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
### Agent security (SE)
- [ ] [GN-195] (Marco) Trust the agent-guard hook in Codex: run `codex`, type `/hooks`, trust it (after: GN-192)
  Codex skips user hooks until reviewed, and Huo runs `codex exec`. Then a Codex task asked to run
  `git push backup --all` should be refused and leave a `command_blocked` line in `~/.agent-guard/events.log`.
- [ ] [GN-197] (Marco) Rebuild both sandbox images and live-check GN-193 (after: GN-193)
  `docker build` both images, then a Confirm chat (Claude Code, Codex): `curl -sI https://example.com` refused,
  `pip download requests` works, `git push backup --all` refused by the hook; with Open web on, example.com answers.
  Also: does Codex run the managed hook from `/etc/codex/requirements.toml` without `/hooks`? OpenCode local model works.
- [ ] [GN-198] (Marco) Decide whether All permissions also leaves the open network (after: GN-193)
  All permissions still has Docker's default network; the same route plus "Open web" would fit (docs/agent-guard.md).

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
- 2026-12-09 (claude-code): GN-193: `agent_guard.image_setup` + `image-setup` command, system allowlist in pre-push, both Dockerfiles; `confirm_hosts`, proxy `--forward`, Confirm route in `AgentChats.create` (`open_web`), switch and badge in `/chat`; tests in `tests/test_gn193_sandbox_guard.py`.
- 2026-12-09 (claude-code): GN-194: `guard_watch.py` (`GuardWatch`, minute tick, every 10 min), `AlertEngine.open_event`, `guard_*` alert kinds, /machines card, `BATON_GUARD_WATCH=0`; tests in `tests/test_gn194_guard_watch.py`.
- 2026-12-09 (claude-code): GN-190: `_runs_a_known_model` in `models.py`, `parse_gpu_apps`/`apps` in `machines.py`, process names in the `gpu_unusual` message; tests in `tests/test_gn190_external_model.py`.
- 2026-12-09 (claude-code): GN-189: `alert_snooze.py`, `alert_snoozes` table, `AlertEngine.snooze/unsnooze/active_snoozes`, `TelegramApprovals.snooze_buttons`, `/machines` snooze and Unmute; tests in `tests/test_gn189_alert_snooze.py`. Added GN-196.
- 2026-12-09 (claude-code): GN-188: `tests/test_gn188_prompt_link_browser.py` (opt-in, desktop and mobile).
- 2026-12-09 (claude-code): GN-192: PreToolUse hook (`check_command`, `hook_main`), `install_agents`, Claude deny rules, Codex `agent-guard.rules`, `baton guard install --agents`; tests in `tests/test_gn192_agent_hooks.py`.
