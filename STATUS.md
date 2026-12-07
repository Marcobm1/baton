---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Turn OpenCode on in orchestration as lead, colleague and worker"
updated: 2026-12-07
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-07: GN-134: OpenCode admission takes only `opencode-go/*` models and needs Go's 5 h, week and month readings fresh and above the floor ([docs](docs/opencode-orchestration.md#admission-go-models-only-all-three-go-windows-gn-134-2026-12-07)).
- 2026-12-07: GN-133: OpenCode's sandbox sign-in volume, `baton sandbox-login opencode` and a sign-in check that reads `opencode auth list --format json` ([docs](docs/opencode-orchestration.md#the-sign-in-volume-gn-133-2026-12-07)).
- 2026-12-07: GN-131 and GN-132: OpenCode in orchestration: option (a), full parity with Claude Code and Codex; build tasks GN-133 to GN-137 ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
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
- [ ] [GN-135] Turn OpenCode on in orchestration as lead, colleague and worker (after: GN-133, GN-134)
  Undo #239's `_default_automation_allowed("opencode")` refusal when the sandbox is signed in; give the policy config the
  `opencode-go` provider; egress stays `opencode.ai` and `models.dev`. Signed out, the page says "not signed in", not "Model unavailable".
  GN-134 already refuses non-`opencode-go/*` models and reads Go's 5 h, week and month windows; keep those tests green.
  Check: tests with a fake CLI for each role; `baton egress-check opencode` still passes.
  Recommended: claude-code, opus, high
- [ ] [GN-136] (Marco) Rebuild `baton-opencode-sandbox`, then sign in OpenCode Go with `baton sandbox-login opencode` (after: GN-133)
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

- [ ] [GN-143] Tasks page: drag to reorder only; remove the checkboxes, the up/down arrows and the bulk bar
  Marco's choice (2026-12-07): on /tasks the queued rows keep only the drag handle (GN-72). Remove each row's checkbox and up/down
  buttons and the bulk bar ("Select all queued", priority select, "Change priority", "To the top", "To the end", "Cancel tasks"),
  with their JS, CSS, strings and the routes only they use; per-task priority and cancel on the task page stay.
  Check: drag still reorders on desktop and phone; tests for the removed routes updated; `baton check STATUS.md` is ok.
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
- 2026-12-07 (claude-code): added GN-143 (Tasks page: drag only), Marco's request.
- 2026-12-07 (claude-code): restored GN-134 as done in `docs/tasks-done.md` (its run deleted the line, which held the queue); added GN-142.
- 2026-12-07 (claude-code): GN-134: `model_denial` and `ORCHESTRATION_MODEL_PREFIX`, `quota_window`, `web.ADMISSION_WINDOWS`; `admit_colleague(agent, model)`; tests in `tests/test_gn134_opencode_admission.py`.
- 2026-12-07 (claude-code): GN-133: `AGENT_SANDBOX_PROFILES["opencode"]`, `sandbox_setup(signin=)`, opencode image data folder, `sandbox-login opencode`; tests in `tests/test_opencode_sandbox_signin.py`.
- 2026-12-07 (claude-code): GN-130 named-checks file on the host; GN-131 decision recorded; GN-132 mapped GN-133 to GN-137; new tasks GN-138 to GN-141.
- 2026-12-04 (claude-code): `DOCKER_RULE` in `baton/agents.py`, added to the task and work-folder prompts; test `tests/test_docker_start_rule.py`; cause and fix in `docs/docker-start.md`.
