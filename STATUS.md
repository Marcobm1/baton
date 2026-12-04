---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Usage-limit card in chat with the reset time and \"send at reset\""
updated: 2026-12-04
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-04: GN-120: the PR patch view pins the open file's header, has per-device "Viewed" marks that fold a file, and no nested scroller on the phone ([docs](docs/patch-view-phone.md)).
- 2026-12-04: GN-118: a service worker shows a "Can't reach Huo" page (never stores pages) and the installed app is an Android share target into New task ([docs](docs/offline-and-share.md)).
- 2026-12-04: GN-114: the chat list groups rows Today / Yesterday / Earlier, shows a relative time and a dot for running / waiting for approval / failed ([docs](docs/chat-list.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Phone and everyday UX, from Orca and T3 Code (UX)
- [x] [GN-114] 2026-12-04 Chat list shows time and running/approval/failed state (after: GN-115)
- [ ] [GN-116] Usage-limit card in chat with the reset time and "send at reset"
  When an agent chat turn fails because the provider's usage limit is reached, show a card in the conversation:
  "Claude resets at 14:00 (in 2h 10m)" with two actions, send the last message again at the reset, or switch agent.
  The reset time comes from what the official CLIs report (`baton/quotas.py`; never read provider credentials).
  Build on `_sync_agent_thread` / the chat events in `baton/routes/chat.py` and the card styles in `chat-common.js`.
  Verify with unit tests for the limit detection and a browser test on phone and desktop like
  `tests/test_chat_list_state_browser.py`. Scope: [Orca and T3 Code review](docs/orca-t3code-review-2.md#accepted-gn-107-to-gn-121).
  Recommended: claude-code, sonnet, high
- [x] [GN-118] 2026-12-04 "Can't reach Huo" offline page and an Android share target into New task
- [x] [GN-120] 2026-12-04 Patch view on the phone: sticky file header, viewed marks, no nested scroller
- [ ] [GN-121] Faster New task: remember repo and priority, reuse a recent task (after: GN-107)
  Recommended: claude-code, sonnet, high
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
- 2026-12-04 (claude-code): GN-126: "Refresh now" is owner-only, once a minute per provider (Claude Code, Codex); Baton rechecks admission but never restarts the step ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: a check name means only what the owner's `named-checks.json` says per workspace (argv, no shell); unknown names refuse at the mandate and Check 3/4; checks run read-only with no network after Check 6 ([docs](docs/named-checks.md)).
- 2026-12-03 (codex): GN-119: Machines cleanup always respects retention, and shared pruning checks publication using the clone's origin refs ([docs](docs/machines.md#disk-and-worktrees-gn-119)).
- 2026-12-03 (claude-code): GN-103: a Docker outage is one `docker_down` alert (one open alert, one Telegram message) after 2 failed checks; Baton only reads Docker's log, never repairs ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03 (claude-code): GN-66: Antigravity's new section 6 permits running unmodified `agy` as a subagent, headless or over ACP; Huo never touches its tokens, so no Gemini use is switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66)).
- 2026-12-03 (claude-code): GN-101: a Codex turn is each tool item (counted when it starts) or agent message in `codex exec --json`; the item past the cap stops the container; the report is the last agent message ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).

## Log
- 2026-12-04 (claude-code): GN-120: sticky `.pr-file[open] > summary`, `pre.patch` unscrolled under 900 px, `initViewed`/`paintViewed` in `pr-patch.js`, `data-viewed-key` in `_pr_files.html`; tests in `tests/test_pr_patch.py`.
- 2026-12-04 (claude-code): GN-118: `baton/pwa.py` (`shared_draft`, offline page, worker text), `/sw.js`, `/share`, `share_target` in the manifest, `X-Huo` header, `static/sw-register.js`; tests in `tests/test_gn118_offline_share.py` and `test_offline_browser.py`.
- 2026-12-04 (claude-code): GN-114: `_list_threads` adds `state` to `/api/chat-threads`; `chat_threads.failed` column and `ChatHistory.set_failed`; `relTime`, `dayGroup`, `setState` in `initSidebar`; tests in `tests/test_gn114_chat_list.py` and `test_chat_list_state_browser.py`.
- 2026-12-04 (claude-code): GN-115: `deleteWithUndo`, `renameInPlace`, `foldLong`, `setSendState(mode)`, `attachQuoteButton` in `chat-common.js`; tests in `tests/test_gn115_chat_polish.py` and `test_chat_polish_browser.py`.
- 2026-12-04 (codex): GN-113: task detail watch controls and log patches with slower hidden-tab polling; route and 360 px browser tests.
- 2026-12-04 (claude-code): GN-112: `task_card.needs_owner_key(s)`, `TaskStore.maybe_waiting_on_owner`, badge in `base.html`, bar and "New" marks on `/tasks`, `static/needs-you.js`; tests in `tests/test_gn112_needs_you.py`.
