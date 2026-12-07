---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Touch and polish: 16 px fields, press effect, hit areas, one chevron, theme-color follows the theme"
updated: 2026-12-07
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-154: "Sign out every other device" on /machines bumps a session generation signed into every cookie; same access key, this device stays in ([docs](docs/security.md#sign-out-every-other-device-gn-154-2026-12-07)).
- 2026-12-07: GN-153: a /machines switch keeps the PC awake while tasks run (60 s after the last); interrupted tasks get "Continue from the branch" (carries their unfinished files) and one Telegram line ([docs](docs/machines.md#keep-the-pc-awake-interrupted-after-a-restart-gn-153-2026-12-07)).
- 2026-12-07: GN-152: Android Back closes the More sheet, chat drawer and filters (`CloseWatcher`); a phone run bar with two-step Stop, "Lost contact · Retry now" and "Keep screen on" ([docs](docs/design.md#phone-back-and-the-run-bar-gn-152-2026-12-07)).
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
### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.
- [x] [GN-145] 2026-12-07 Local-model approval reminders reach Telegram
### Ideas from T3 Code, third pass (T3)
- [x] [GN-146] 2026-12-07 Notices and Copy: one notice macro and toast, errors in red, long errors fold, Copy that reports failure
- [ ] [GN-147] Touch and polish: 16 px fields, press effect, hit areas, one chevron, theme-color follows the theme
  On coarse pointers: fields at 16 px (no zoom on focus), a `:active` press effect (off under reduced motion), invisible 44 px hit areas.
  One rotating chevron for every `<details>`; `theme-color` follows Huo's own theme choice; pulses pause while the tab is hidden.
  Check: `pytest -q` (incl. `tests/test_design.py`); details in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Recommended: claude-code, sonnet, medium
- [ ] [GN-148] Task rows: status by shape, monochrome agent mark, PR checks chip (after: GN-143)
- [ ] [GN-149] Font-size and radius tokens, checked by `test_design.py` (after: GN-147)
- [ ] [GN-150] Live refresh keeps still under the thumb and tints changed rows (after: GN-148)
- [ ] [GN-151] A slow link says so: tap feedback, grace, "Why can't I reach Huo?", slower refresh (after: GN-150)
- [x] [GN-152] 2026-12-07 Phone: Back closes overlays; run bar with inline Stop on a running task
- [x] [GN-153] 2026-12-07 Keep the PC awake while tasks run; "Interrupted" after a restart
- [x] [GN-154] 2026-12-07 Sign out all devices from /machines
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
- 2026-12-07 (claude-code): GN-154: `SessionGeneration` and `v2.<generation>…` tokens in `baton/auth.py` (v1 = generation 0), `/machines/sign-out-all` with a "Signed-in devices" card; tests in `tests/test_gn154_sign_out_all.py`.
- 2026-12-07 (claude-code): GN-153: `baton/keep_awake.py` (SetThreadExecutionState on its own thread), `/machines/keep-awake`, `Runner.recover()` returns interrupted tasks for `Notifier.notify_interrupted`, `interrupted:<id>` start in the runner; tests in `tests/test_gn153_keep_awake.py`.
- 2026-12-07 (claude-code): GN-152: `static/back.js` (BatonBack, CloseWatcher) wired into the More sheet, chat drawer and filters; run bar, two-step Stop/Cancel and wake lock in `task.html`/`task-live.js`; tests in `tests/test_gn152_back_and_run_bar.py`.
- 2026-12-07 (claude-code): GN-146: `notice` macro, `static/notify.js` (toast + copy helper) replace `.warn` errors, the ranking toast, `.chat-undo`, `.tm-toast` and four copy paths; tests in `tests/test_gn146_notices.py`.
- 2026-12-07 (opencode): GN-145: adapted local-harness approval callbacks to the notifier's dictionary payload; added a mocked end-to-end Telegram reminder test.
- 2026-12-07 (claude-code): GN-143: removed queue checkboxes, arrows, bulk bar, their JS/CSS/strings and the priority/cancel/top/bottom/up/down actions of `Runner.edit_queue`; tests updated.
