---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Telegram when a long chat turn or goal ends; mute a repo for 2 h"
updated: 2026-12-08
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-175: every 30 min Baton syncs its own left-open PRs whose only conflicts are STATUS.md files; one Telegram line when a queued map run waits over 30 min on one ([docs](docs/merge-reliability.md#gn-175)).
- 2026-12-07: GN-174: after each merge Baton checks the task maps it touched; a deleted unchecked task goes back as done to the archive and a bare line joins its task, by a small PR Baton merges; anything else is one Telegram line ([docs](docs/merge-reliability.md#gn-174)).
- 2026-12-07: GN-176: a PR whose checks really fail gets one automatic fix round: a follow-up by the same agent from the PR's branch with the failing jobs' log tails; if it fails too, one Telegram line ([docs](docs/merge-reliability.md#gn-176)).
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
- [ ] [GN-178] Confirm runs in the agent's container for Claude Code and Codex (after: GN-144)
  Spec: [option B](docs/confirm-on-host.md#b-confirm-runs-in-the-agents-container) and the answers; Codex must still ask (`danger-full-access` + `untrusted`).
  Recommended: claude-code, opus, high
- [ ] [GN-179] Confirm in the container for Gemini and OpenCode (after: GN-178)
  OpenCode Go through the GN-133 volume and the `baton-chat` rules; tests with a fake `docker` and fake CLIs.
  Recommended: claude-code, opus, medium
- [ ] [GN-180] Mode chip: "Confirm" and "All permissions" in the container, "On this computer" labelled on the host (after: GN-178)
  Not ready: offer "On this computer", never pre-selected; work folders show only it; saved host sessions resume only there.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-181] The local harness's `run_command` runs in a `--network=none` container with the folder mounted (after: GN-144)
  Owner tools in `~/.baton/tools` stay on the host. Check: tests with a fake `docker`; a command cannot reach the network.
  Recommended: claude-code, opus, medium
- [ ] [GN-182] (Marco) Live check per agent: two sibling folders, an approved command and a child process, a junction (after: GN-179, GN-180, GN-181)
### Merge reliability (MR)
- [ ] [GN-183] Fix the flaky send-at-reset test seen on main's Windows run
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-183).
  Recommended: claude-code, sonnet, medium
- [ ] [GN-184] Preflight checks for Town Hall
  Repo: Marcobm1/townhall
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [ ] [GN-185] Preflight checks for Cairn
  Repo: Marcobm1/Cairn
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [ ] [GN-186] Preflight checks for Honeypot Awareness
  Repo: Marcobm1/honeypot-awareness
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [ ] [GN-187] Preflight checks for the personal website
  Repo: Marcobm1/marcobm1.github.io
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.
### Ideas from T3 Code, third pass (T3)
- [ ] [GN-157] Chat list: "New reply" dot and Mark unread (after: GN-166)
- [ ] [GN-158] Telegram when a long chat turn or goal ends; mute a repo for 2 h
  One Telegram line when a chat turn of 2+ minutes ends with no page watching it, a goal is met or blocked, or the usage limit hits, under the GN-117 settings plus a "Chats" switch; "Mute this repo for 2 h / until tomorrow" next to the permanent mute.
  Spec: the GN-158 row in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Check: `pytest -q` with a new `tests/test_gn158_*.py` (a long turn sends one line, a short one none, a timed mute silences and then lapses).
  Recommended: claude-code, opus, medium
- [ ] [GN-159] Patch review: line notes sent as a follow-up, "Code only" and change breakdown
- [ ] [GN-161] Quota left on New task; "Run again at reset" for quota failures (after: GN-160)
- [ ] [GN-162] "Work on this PR" for any open PR on the project page
- [ ] [GN-163] Chat: the agent can ask questions with tappable options (after: GN-167)
- [ ] [GN-164] Chat: "Fork from here" and "Ask aside" (after: GN-166)
- [ ] [GN-165] Chat: fold finished turns into "Worked 4m · 14 steps" (after: GN-163)
- [ ] [GN-166] Chat: "Continue in…" another agent with a handoff; "Compact first, then send" (after: GN-165)
- [ ] [GN-168] Prompt links into chat and "Ask in chat" from Telegram and share (after: GN-166)
- [ ] [GN-169] "Investigate with an agent" for caught errors on /machines

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`). Options and recommendation: [confirm-on-host.md](docs/confirm-on-host.md); Marco decides in GN-144.

## Decisions
- 2026-12-08 (Marco): Confirm leaves the host as option B, with the five recommended answers ([doc](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)).
- 2026-12-07 (Marco): build the merge-reliability layers in [merge-reliability.md](docs/merge-reliability.md) (GN-170 to GN-176).
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-07 (claude-code): GN-140: "send at reset" is also saved in SQLite; after a restart only Claude Code and Codex chats resume and send, others get the card back; never sends if the owner wrote since ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-116: the reset time of "send at reset" is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).

## Log
- 2026-12-08 (claude-code): GN-144 answers recorded; mapped GN-178 to GN-182 (Confirm in the container), GN-183 (flaky test), GN-184 to GN-187 (preflight in other repos).
- 2026-12-07 (claude-code): GN-175: `baton/left_open.py` (`LeftOpenWatch`), `Runner.left_open`, `Hub.pr_open`, `Notifier.notify_left_open_wait`, run from the minute tick; tests in `tests/test_gn175_left_open.py`.
- 2026-12-07 (claude-code): GN-174: `baton/map_guard.py` (`repair_map`, `MapGuard`), `review_merge.guard_maps`, `Hub.merge` returns the merge commit, `Hub.merge_changes`/`map_files`/`file_at`/`open_map_repair`, `Notifier.notify_map_guard`; tests in `tests/test_gn174_map_guard.py`.
- 2026-12-07 (claude-code): GN-176: `baton/fix_round.py`, `ChecksFailed`, `Runner._plan_fix_round`/`_queue_fix_round`, `Task.fix_of` column, `Hub.failed_logs`, `Notifier.format_fix_failed`; tests in `tests/test_gn176_fix_round.py`.
- 2026-12-07 (claude-code): GN-173: `baton/flaky.py`, `Hub.rerun_failed_jobs`, re-run once in `wait_for_tests`, `Notifier.notify_flaky`, /machines drawer; tests in `tests/test_gn173_flaky_rerun.py`.
- 2026-12-07 (claude-code): GN-170: `chat_goal.start_goal` emits the start before the turn; `_wait_for_task` default 90 s; tests adjusted.
