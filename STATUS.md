---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: Build OpenCode's sandbox sign-in (GN-133), then its admission and orchestration switch
updated: 2026-12-07
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-131 and GN-132: OpenCode in orchestration: option (a), full parity with Claude Code and Codex; build tasks GN-133 to GN-137 ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-07: GN-130: `~/.baton/named-checks.json` set up for `Marcobm1/pilot-sandbox` (`unit-tests`, validated by `named_checks.load`); re-running objective A waits in Town Hall HU-17 for a second provider.
- 2026-12-04: Docker Desktop starts outside the agents: every task prompt tells agents to start it only with the `Docker Desktop` scheduled task, never themselves ([docs](docs/docker-start.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-133] OpenCode sandbox sign-in: an auth volume like Claude Code and Codex (after: GN-132)
  Add `AGENT_SANDBOX_PROFILES["opencode"]` (volume `baton-sandbox-opencode-auth` at OpenCode's data folder through `XDG_DATA_HOME`),
  `baton sandbox-login opencode`, and a sign-in check that asks the CLI, as GN-67 does ([option (a)](docs/opencode-orchestration.md#a-a-dedicated-opencode-auth-volume-like-claude-code-and-codex)).
  Check: tests with a fake CLI for signed in, signed out and no volume; `baton check STATUS.md` is ok.
  Recommended: claude-code, opus, medium
- [ ] [GN-134] OpenCode admission: only `opencode-go/*` models, and Go's week and month windows count too (after: GN-133)
  Today admission uses the agent name only and the Go 5h window. Refuse other OpenCode models with a clear reason,
  and refuse when the week or month reading is below the floor; keep the 15-minute freshness rule (HU-12, HU-14).
  Check: tests for a non-Go model, a low week, a low month and a stale reading.
  Recommended: claude-code, opus, medium
- [ ] [GN-135] Turn OpenCode on in orchestration as lead, colleague and worker (after: GN-133, GN-134)
  Undo #239's `_default_automation_allowed("opencode")` refusal when the sandbox is signed in; give the policy config the
  `opencode-go` provider; egress stays `opencode.ai` and `models.dev`. Signed out, the page says "not signed in", not "Model unavailable".
  Check: tests with a fake CLI for each role; `baton egress-check opencode` still passes.
  Recommended: claude-code, opus, high
- [ ] [GN-136] (Marco) Sign in OpenCode Go inside the sandbox with `baton sandbox-login opencode` (after: GN-133)
- [ ] [GN-137] (Marco) Live check: OpenCode as worker and as reviewer in one read-only objective (after: GN-135, GN-136)
  As GN-106, with Claude Code: the reviewer's verdict comes from OpenCode. Then Town Hall HU-17 can use OpenCode as its reviewer.

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  With Docker up and writes locked, run a read-only objective with a Codex worker and a Codex reviewer; the task log
  should end with `== Turns counted by Baton: N of cap` and the review should carry Codex's last message.
- [ ] [GN-138] Confirm mode on the host: propose how approved commands stop running as the host Windows user (docs only, Marco decides)
  The open blocker: Gemini's Confirm covers commands only, and Codex's approved commands write even under `sandbox: "read-only"`.
  Compare options (for example, run approved commands in the sandbox container, or a narrower host runner) with risks and work; no code.
  Check: a doc with the options and a recommendation, linked from the blocker; `baton check STATUS.md` is ok.
  Recommended: claude-code, opus, high
- [ ] [GN-140] "Send at reset" survives a Huo restart
  Today it is an in-memory timer (GN-116), lost on every self-update after a merge. Keep the pending send in SQLite;
  after a restart, at the reset time resume the chat and send, or show the card again if the chat cannot resume. Never send if the owner wrote since.
  Check: tests that restart the app between scheduling and the reset time.
  Recommended: claude-code, sonnet, medium

### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.
- [ ] [GN-139] Approve chat permissions from Telegram: Allow once / Deny
  Idea 1 of [ideas.md](docs/ideas.md): inline buttons on the permission alert, read by outbound long polling (no webhook port).
  Only `BATON_TELEGRAM_CHAT_ID`; each button bound to a short-lived, single-use token for one pending permission; never "always allow".
  Check: tests for another chat, a replayed or expired token, an already answered permission, and both buttons.
  Recommended: claude-code, opus, medium
- [ ] [GN-141] A counter of caught background errors on /machines
  Idea 6 of [ideas.md](docs/ideas.md): count the errors GN-58 now catches and logs, with the last few (time, where, one line), so silent failures show.
  Check: tests that a caught error raises the count and shows on the page; no secrets or full tracebacks in the page.
  Recommended: claude-code, sonnet, medium

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`). Options: GN-138.

## Decisions
- 2026-12-07 (Marco): OpenCode works in orchestration like Claude Code and Codex: option (a), as lead, colleague and worker, with its own auth volume; Go's docs say it is built for OpenCode and other coding agents ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04 (claude-code): agents never start Docker Desktop directly (it died with the agent's Job Object or the Claude app); only `schtasks /run /tn "Docker Desktop"`, and they report instead of renaming Docker's folders ([docs](docs/docker-start.md)).
- 2026-12-04 (claude-code): GN-125: before a mandate the owner may replace the plan (next revision, fresh task IDs, owner-journaled); never after one exists ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).
- 2026-12-04 (claude-code): GN-116: "send at reset" is an in-memory timer on the live chat (lost if Huo restarts or the chat closes; never sends if the owner wrote since); the reset time is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: a check name means only what the owner's `named-checks.json` says per workspace (argv, no shell); unknown names refuse at the mandate and Check 3/4; checks run read-only with no network after Check 6 ([docs](docs/named-checks.md)).

## Log
- 2026-12-07 (claude-code): GN-130 named-checks file on the host; GN-131 decision recorded; GN-132 mapped GN-133 to GN-137; new tasks GN-138 to GN-141.
- 2026-12-04 (claude-code): `DOCKER_RULE` in `baton/agents.py`, added to the task and work-folder prompts; test `tests/test_docker_start_rule.py`; cause and fix in `docs/docker-start.md`.
- 2026-12-04 (claude-code): GN-128 follow-up: merged main; `start_goal` no longer announces a goal its first turn already ended (CI saw two "ended" events); test in `tests/test_chat_goal.py`.
- 2026-12-04 (claude-code): GN-128: proposal [docs/opencode-orchestration.md](docs/opencode-orchestration.md) (credential, egress, HU-12 admission and risks per option); no code.
- 2026-12-04 (claude-code): GN-125: `request_new_plan`, `mandate_refused` note, `new-plan` route and card on the objective page; tests in `tests/test_gn125_new_plan.py`.
- 2026-12-04 (claude-code): GN-125 follow-up: merged main, made the GN-125 tests independent of the host's named checks.
