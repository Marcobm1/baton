---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Third review of T3 Code only: new features and UI/UX for Huo, with 4-5 Sonnet subagents"
updated: 2026-12-07
updated_by: opencode
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-141: /machines counts caught minute-step failures since startup and lists the latest five as cleaned one-line summaries, without tracebacks or configured secrets ([docs](docs/machines.md#caught-background-errors-gn-141)).
- 2026-12-07: GN-140: "send at reset" is saved in SQLite; after a restart the minute tick resumes a Claude Code or Codex chat and sends at the reset time, never if the owner wrote since ([docs](docs/usage-limit.md)).
- 2026-12-07: GN-139: Telegram approval reminders carry Allow once / Deny, read by outbound long polling; only the owner's chat, single-use tokens that expire with the permission ([docs](docs/telegram-approvals.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)
- [ ] [GN-142] Third review of T3 Code only: new features and UI/UX for Huo, with 4-5 Sonnet subagents (after: GN-135, GN-138, GN-139, GN-140, GN-141)
  Clone `pingdotgg/t3code` (latest) next to Baton; read [the second pass](docs/orca-t3code-review-2.md) for what is done or left out.
  Spawn 4-5 Claude Sonnet subagents, read-only, one area each (UI/UX and visual polish first). Each covers its whole area and cites files in both tools;
  the lead sends back any report that ends early or thin. Verify claims in Baton's code, write `docs/t3code-review-3.md`, add the accepted ideas as tasks here.
  Check: the doc lists every proposal with accepted or left out and why; `baton check STATUS.md` is ok.
  Recommended: claude-code, opus, high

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
- [x] [GN-141] 2026-12-07 A counter of caught background errors on /machines
  Idea 6 of [ideas.md](docs/ideas.md): count the errors GN-58 now catches and logs, with the last few (time, where, one line), so silent failures show.
  Check: tests that a caught error raises the count and shows on the page; no secrets or full tracebacks in the page.
  Recommended: claude-code, sonnet, medium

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
- 2026-12-07 (opencode): GN-141: `Steps` keeps a thread-safe since-startup count and five cleaned one-line errors; `/machines` shows them in English and Spanish; tests in `tests/test_gn141_background_errors.py`.
- 2026-12-07 (claude-code): GN-140: `chat_resends` table, `baton/chat_resend.py` (`save`, `run_due` in the minute tick), `done` hook in `chat_limit.schedule`; tests in `tests/test_gn140_resend_survives_restart.py`.
- 2026-12-07 (claude-code): GN-139: `baton/telegram_approvals.py` (tokens, `getUpdates` poller), `reply_markup` in `Notifier`, `BATON_TELEGRAM_APPROVALS`; tests in `tests/test_gn139_telegram_approvals.py`; added GN-145.
- 2026-12-07 (claude-code): GN-138: [docs/confirm-on-host.md](docs/confirm-on-host.md) (options A–E for Confirm on the host, recommendation B); added GN-144 (Marco decides); no code.
- 2026-12-07 (claude-code): GN-135: `_default_automation_allowed("opencode")` on; `sandbox.opencode_policy_config` (`enabled_providers: ["opencode-go"]`); `sandbox_denial_text` and page notes; tests in `tests/test_gn135_opencode_roles.py`.
- 2026-12-07 (claude-code): added GN-143 (Tasks page: drag only), Marco's request.
