---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Let the owner ask for a new plan after a mandate is refused"
updated: 2026-12-04
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-04: GN-116: a usage limit in an agent chat shows a card with the reset time, "send my last message at reset" and "switch agent" ([docs](docs/usage-limit.md)).
- 2026-12-04: GN-121: New task starts from the last repository and priority (read from the task history) and lists five recent tasks of the repo to reuse ([docs](docs/new-task-memory.md)).
- 2026-12-04: GN-120: the PR patch view pins the open file's header, has per-device "Viewed" marks that fold a file, and no nested scroller on the phone ([docs](docs/patch-view-phone.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-130] (Marco) Set up `~/.baton/named-checks.json` and re-run HU-05 objective A (after: GN-129)
  Add `"marcobm1/pilot-sandbox": {"unit-tests": {"command": ["python", "-m", "pytest", "-q"]}}` ([format](docs/named-checks.md)),
  rebuild the agents image if not done yet, and check the verify task's review cites `check:unit-tests`.
- [ ] [GN-125] Let the owner ask for a new plan after a mandate is refused
  Detail: [docs/hu-05-followups.md](docs/hu-05-followups.md#gn-125-let-the-owner-ask-for-a-new-plan-after-a-mandate-is-refused)
  Recommended: claude-code, sonnet, high
- [ ] [GN-128] Propose how OpenCode can work in orchestration (docs only, Marco decides)
  Detail: [docs/hu-05-followups.md](docs/hu-05-followups.md#gn-128-propose-how-opencode-can-work-in-orchestration-docs-only-marco-decides)
  Recommended: claude-code, opus, high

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
- 2026-12-04 (claude-code): GN-116: "send at reset" is an in-memory timer on the live chat (lost if Huo restarts or the chat closes; never sends if the owner wrote since); the reset time is worked out on the server from the CLI's line and the quota readings ([docs](docs/usage-limit.md)).
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: a check name means only what the owner's `named-checks.json` says per workspace (argv, no shell); unknown names refuse at the mandate and Check 3/4; checks run read-only with no network after Check 6 ([docs](docs/named-checks.md)).
- 2026-12-03 (codex): GN-119: Machines cleanup always respects retention, and shared pruning checks publication using the clone's origin refs ([docs](docs/machines.md#disk-and-worktrees-gn-119)).
- 2026-12-03 (claude-code): GN-103: a Docker outage is one `docker_down` alert (one open alert, one Telegram message) after 2 failed checks; Baton only reads Docker's log, never repairs ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03 (claude-code): GN-66: Antigravity's new section 6 permits running unmodified `agy` as a subagent, headless or over ACP; Huo never touches its tokens, so no Gemini use is switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66)).

## Log
- 2026-12-04 (claude-code): GN-116 follow-up: merged main, fixed ruff errors that failed the PR's lint job.
- 2026-12-04 (claude-code): GN-116: `baton/chat_limit.py` (reset time, timer), `AgentChat._emit_error` marks `limit`, routes `/api/chat-limit` and `/api/agents/{id}/resend[/cancel]`, `createLimitCard` in `chat-common.js`; tests in `tests/test_gn116_usage_limit.py` and `test_usage_limit_browser.py`.
- 2026-12-04 (claude-code): GN-121: `task_defaults.last_repo`/`last_priority`/`recent_for_repo`, `GET /api/recent-tasks`, `loadRecent` in `task-form.js`; tests in `tests/test_gn121_*`.
- 2026-12-04 (claude-code): GN-120: sticky `.pr-file[open] > summary`, `pre.patch` unscrolled under 900 px, `initViewed`/`paintViewed` in `pr-patch.js`, `data-viewed-key` in `_pr_files.html`; tests in `tests/test_pr_patch.py`.
- 2026-12-04 (claude-code): GN-118: `baton/pwa.py` (`shared_draft`, offline page, worker text), `/sw.js`, `/share`, `share_target` in the manifest, `X-Huo` header, `static/sw-register.js`; tests in `tests/test_gn118_offline_share.py` and `test_offline_browser.py`.
- 2026-12-04 (claude-code): GN-114: `_list_threads` adds `state` to `/api/chat-threads`; `chat_threads.failed` column and `ChatHistory.set_failed`; `relTime`, `dayGroup`, `setState` in `initSidebar`; tests in `tests/test_gn114_chat_list.py` and `test_chat_list_state_browser.py`.
