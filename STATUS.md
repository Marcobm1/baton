---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Tasks page: drag to reorder only; remove the checkboxes, the up/down arrows and the bulk bar"
updated: 2026-12-07
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-142: third T3 Code review (five Sonnet subagents, 62 proposals checked in Baton) became GN-146 to GN-169 ([docs](docs/t3code-review-3.md)).
- 2026-12-07: GN-141: /machines counts caught minute-step failures since startup and lists the latest five as cleaned one-line summaries, without tracebacks or configured secrets ([docs](docs/machines.md#caught-background-errors-gn-141)).
- 2026-12-07: GN-140: "send at reset" is saved in SQLite; after a restart the minute tick resumes a Claude Code or Codex chat and sends at the reset time, never if the owner wrote since ([docs](docs/usage-limit.md)).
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
- [ ] [GN-144] (Marco) Decide how Confirm leaves the host: answer the five questions in [confirm-on-host.md](docs/confirm-on-host.md#questions-for-marco) (after: GN-138)
  Then an agent maps the accepted option into build tasks (draft list at the end of that doc).
- [ ] [GN-143] Tasks page: drag to reorder only; remove the checkboxes, the up/down arrows and the bulk bar
  Marco's choice (2026-12-07): on /tasks the queued rows keep only the drag handle (GN-72). Remove each row's checkbox and up/down
  buttons and the bulk bar ("Select all queued", priority select, "Change priority", "To the top", "To the end", "Cancel tasks"),
  with their JS, CSS, strings and the routes only they use; per-task priority and cancel on the task page stay.
  Check: drag still reorders on desktop and phone; tests for the removed routes updated; `baton check STATUS.md` is ok.
  Recommended: claude-code, sonnet, medium

### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.
- [ ] [GN-145] Local-model approval reminders reach Telegram
  `HarnessRun` calls `on_permission_wait(label, folder, title)` but `web.py` passes `Notifier.notify_permission(info)`,
  which takes one dict: the call raises `TypeError` (logged), so local-model chats never get the reminder. Pass a dict
  (`agent_label`, `folder`, `title`); optionally add the GN-139 buttons via `LocalHarnessManager`.
  Check: a test that a local run's waiting approval sends one Telegram reminder.
  Recommended: claude-code, sonnet, low
### Ideas from T3 Code, third pass (T3)
Details and order: [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
- [ ] [GN-146] Notices and Copy: one notice macro and toast, errors in red, long errors fold, Copy that reports failure
  A `notice` macro and a small `notify.js` toast replace `.warn` errors, the ranking toast, `.chat-undo` and `.tm-toast`;
  one copy helper for every Copy button (code-block Copy swallows errors, `chat-common.js:148`).
  Check: errors render red with `role=alert`; a failed copy says so; `tests/test_design.py` passes.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-147] Touch and polish: 16 px fields, press effect, hit areas, one chevron, theme-color follows the theme (after: GN-146)
- [ ] [GN-148] Task rows: status by shape, monochrome agent mark, PR checks chip (after: GN-143)
- [ ] [GN-149] Font-size and radius tokens, checked by `test_design.py` (after: GN-147)
- [ ] [GN-150] Live refresh keeps still under the thumb and tints changed rows (after: GN-148)
- [ ] [GN-151] A slow link says so: tap feedback, grace, "Why can't I reach Huo?", slower refresh (after: GN-150)
- [ ] [GN-152] Phone: Back closes overlays; run bar with inline Stop on a running task
- [ ] [GN-153] Keep the PC awake while tasks run; "Interrupted" after a restart
- [ ] [GN-154] Sign out all devices from /machines
- [ ] [GN-155] Needs you: "Later" (snooze) and "Next for you" (after: GN-150)
- [ ] [GN-156] Needs-you count and title on every page, toast for new items (after: GN-155)
- [ ] [GN-157] Chat list: "New reply" dot and Mark unread (after: GN-166)
- [ ] [GN-158] Telegram when a long chat turn or goal ends; mute a repo for 2 h
- [ ] [GN-159] Patch review: line notes sent as a follow-up, "Code only" and change breakdown
- [ ] [GN-160] "Merge now" on the task page with the head-SHA guard (after: GN-152)
- [ ] [GN-161] Quota left on New task; "Run again at reset" for quota failures (after: GN-160)
- [ ] [GN-162] "Work on this PR" for any open PR on the project page
- [ ] [GN-163] Chat: the agent can ask questions with tappable options (after: GN-167)
- [ ] [GN-164] Chat: "Fork from here" and "Ask aside" (after: GN-166)
- [ ] [GN-165] Chat: fold finished turns into "Worked 4m · 14 steps" (after: GN-163)
- [ ] [GN-166] Chat: "Continue in…" another agent with a handoff; "Compact first, then send" (after: GN-165)
- [ ] [GN-167] Chat: deny with a note; shrink phone photos and say when one is refused
- [ ] [GN-168] Prompt links into chat and "Ask in chat" from Telegram and share (after: GN-166)
- [ ] [GN-169] "Investigate with an agent" for caught errors on /machines

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`). Options and recommendation: [confirm-on-host.md](docs/confirm-on-host.md); Marco decides in GN-144.

## Decisions
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-07 (claude-code): GN-140: "send at reset" is also saved in SQLite; after a restart only Claude Code and Codex chats resume and send, others get the card back; never sends if the owner wrote since ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-116: the reset time of "send at reset" is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).

## Log
- 2026-12-07 (claude-code): GN-142: `docs/t3code-review-3.md` lists every proposal with its verdict; added group T3 (GN-146 to GN-169); no code.
- 2026-12-07 (opencode): GN-141: `Steps` keeps a thread-safe since-startup count and five cleaned one-line errors; `/machines` shows them in English and Spanish; tests in `tests/test_gn141_background_errors.py`.
- 2026-12-07 (claude-code): GN-140: `chat_resends` table, `baton/chat_resend.py` (`save`, `run_due` in the minute tick), `done` hook in `chat_limit.schedule`; tests in `tests/test_gn140_resend_survives_restart.py`.
- 2026-12-07 (claude-code): GN-139: `baton/telegram_approvals.py` (tokens, `getUpdates` poller), `reply_markup` in `Notifier`, `BATON_TELEGRAM_APPROVALS`; tests in `tests/test_gn139_telegram_approvals.py`; added GN-145.
- 2026-12-07 (claude-code): GN-138: [docs/confirm-on-host.md](docs/confirm-on-host.md) (options A–E for Confirm on the host, recommendation B); added GN-144 (Marco decides); no code.
- 2026-12-07 (claude-code): GN-135: `_default_automation_allowed("opencode")` on; `sandbox.opencode_policy_config` (`enabled_providers: ["opencode-go"]`); `sandbox_denial_text` and page notes; tests in `tests/test_gn135_opencode_roles.py`.
