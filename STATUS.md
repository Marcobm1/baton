---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: Map the build tasks for the OpenCode option Marco chooses
updated: 2026-12-04
updated_by: human
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-04: GN-128: OpenCode in orchestration compared three ways (Go auth volume, local models, off); recommends the Go volume, reviewer-only first; Marco decides in GN-131 ([docs](docs/opencode-orchestration.md)).
- 2026-12-04: GN-125: while a plan has no mandate the owner can "Ask the lead for a new plan" (journaled as the next revision); Huo's mandate refusal stays next to the plan ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-04: GN-116: a usage limit in an agent chat shows a card with the reset time, "send my last message at reset" and "switch agent" ([docs](docs/usage-limit.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-130] (Marco) Set up `~/.baton/named-checks.json` and re-run HU-05 objective A (after: GN-129)
  Add `"marcobm1/pilot-sandbox": {"unit-tests": {"command": ["python", "-m", "pytest", "-q"]}}` ([format](docs/named-checks.md)),
  rebuild the agents image if not done yet, and check the verify task's review cites `check:unit-tests`.
- [ ] [GN-131] (Marco) Choose how OpenCode works in orchestration: (a) Go auth volume, (b) local models, (c) off (after: GN-128)
  Read [docs/opencode-orchestration.md](docs/opencode-orchestration.md) and answer its four questions.
- [ ] [GN-132] Map the build tasks for the OpenCode option Marco chooses (after: GN-131, GN-130)
  From Marco's answers in GN-131, add HP tasks here, each with a doc section and how to verify it
  (for (a): auth volume, `opencode-go/*` admission on every window, read-only mount); for (c): tick this as not needed.
  Check: `baton check STATUS.md` is ok and each new task links its section in `docs/opencode-orchestration.md`.
  Recommended: claude-code, sonnet, medium

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  With Docker up and writes locked, run a read-only objective with a Codex worker and a Codex reviewer; the task log
  should end with `== Turns counted by Baton: N of cap` and the review should carry Codex's last message.

### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-04 (claude-code): GN-116: "send at reset" is an in-memory timer on the live chat (lost if Huo restarts or the chat closes; never sends if the owner wrote since); the reset time is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: a check name means only what the owner's `named-checks.json` says per workspace (argv, no shell); unknown names refuse at the mandate and Check 3/4; checks run read-only with no network after Check 6 ([docs](docs/named-checks.md)).
- 2026-12-03 (codex): GN-119: Machines cleanup always respects retention, and shared pruning checks publication using the clone's origin refs ([docs](docs/machines.md#disk-and-worktrees-gn-119)).
- 2026-12-03 (claude-code): GN-103: a Docker outage is one `docker_down` alert (one open alert, one Telegram message) after 2 failed checks; Baton only reads Docker's log, never repairs ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).

## Log
- 2026-12-04 (claude-code): GN-128 follow-up: merged main; `start_goal` no longer announces a goal its first turn already ended (CI saw two "ended" events); test in `tests/test_chat_goal.py`.
- 2026-12-04 (claude-code): GN-128: proposal [docs/opencode-orchestration.md](docs/opencode-orchestration.md) (credential, egress, HU-12 admission and risks per option); no code.
- 2026-12-04 (claude-code): GN-125: `request_new_plan`, `mandate_refused` note, `new-plan` route and card on the objective page; tests in `tests/test_gn125_new_plan.py`.
- 2026-12-04 (claude-code): GN-125 follow-up: merged main, made the GN-125 tests independent of the host's named checks.
- 2026-12-04 (claude-code): GN-116 follow-up: merged main, fixed ruff errors that failed the PR's lint job.
- 2026-12-04 (claude-code): GN-116: `baton/chat_limit.py` (reset time, timer), `AgentChat._emit_error` marks `limit`, routes `/api/chat-limit` and `/api/agents/{id}/resend[/cancel]`, `createLimitCard` in `chat-common.js`; tests in `tests/test_gn116_usage_limit.py` and `test_usage_limit_browser.py`.
