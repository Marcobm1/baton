---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Needs-you count and title on every page, toast for new items"
updated: 2026-12-07
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-155: "Later" on "Your turn"/failed rows and Needs-attention items (1 h, tonight, tomorrow 09:00, until it changes; Dismiss for failures), per device, folded under "Snoozed (N)"; "Next for you: … →" on a task page ([docs](docs/needs-you.md#later-and-next-for-you-gn-155-2026-12-07)).
- 2026-12-07: GN-151: a tap shows a 2 px bar and holds the post's button ("Still waiting for Huo…" after 8 s, never re-sent); the dot waits 15 s; "Why can't I reach Huo?" sheet; refresh slows to 60 s on a slow link ([docs](docs/live-updates.md#a-slow-link-says-so-gn-151-2026-12-07)).
- 2026-12-07: GN-149: seven font-size tokens (`--fs-*`) and `--radius-xs` replace ~400 hard-coded sizes and radii; `test_design.py` rejects new ones ([docs](docs/design.md#type-and-radius-scale-gn-149-2026-12-07)).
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
### Ideas from T3 Code, third pass (T3)
- [x] [GN-151] 2026-12-07 A slow link says so: tap feedback, grace, "Why can't I reach Huo?", slower refresh (after: GN-150)
- [x] [GN-155] 2026-12-07 Needs you: "Later" (snooze) and "Next for you" (after: GN-150)
- [ ] [GN-156] Needs-you count and title on every page, toast for new items (after: GN-155)
  While the page is visible, poll a small `GET /api/needs` (the badge's keys) every 30 s; `needs-you.js` keeps the Tasks badge and the title ("(2) Huo") right on every page, leaving out seen and snoozed keys, and shows one `notify.js` toast for a key not seen before (silent baseline on load).
  Spec: the GN-156 row in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169); design in [needs-you.md](docs/needs-you.md).
  Check: `pytest -q` with a new `tests/test_gn156_*.py` (route shape, owner-only, opt-in browser: a new PR changes the title and toasts once).
  Recommended: claude-code, opus, medium
- [ ] [GN-157] Chat list: "New reply" dot and Mark unread (after: GN-166)
- [ ] [GN-158] Telegram when a long chat turn or goal ends; mute a repo for 2 h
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
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-07 (claude-code): GN-140: "send at reset" is also saved in SQLite; after a restart only Claude Code and Codex chats resume and send, others get the card back; never sends if the owner wrote since ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-116: the reset time of "send at reset" is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).

## Log
- 2026-12-07 (claude-code): GN-155: `task_card.snooze_key`/`next_for_you`, `owner_snooze_key` on attention items, `#snooze-menu` in `base.html`, snooze store in `needs-you.js`; tests in `tests/test_gn155_snooze.py`.
- 2026-12-07 (claude-code): GN-151: `static/pending.js` (nav bar, submit hold, 8 s toast), `live.js` grace/`ERROR_AFTER`/`pace()`/backoff and `#conn-sheet` in `base.html`; tests in `tests/test_gn151_slow_link.py`.
- 2026-12-07 (claude-code): GN-149: `--fs-*`/`--radius-xs` tokens in `style.css`, all seven stylesheets moved to them; `test_type_and_radius_use_the_tokens` in `test_design.py`.
- 2026-12-07 (claude-code): GN-160: `next_step.can_merge_now` + `merge_now` step, `pull_state` returns `merge_state`, `POST /tasks/{id}/merge` → `review_merge.merge_now`; tests in `tests/test_gn160_merge_now.py`.
- 2026-12-07 (claude-code): GN-150: `live.js` stillness wait (touch, 1 s after scroll), anchor by `data-live-key`, `.live-changed` tint ignoring `<time>`/`data-live-ignore`; keys on task rows, project cards, attention items; tests in `tests/test_gn150_live_still.py`.
- 2026-12-07 (claude-code): GN-167: `answer(..., note=)` on the three chat classes (only Claude Code sends it), `note` in `/api/agents/{id}/permission`, note box in `chat-common.js`, `shrink()`/`refuse()` for images; tests in `tests/test_chat_deny_note.py`.
