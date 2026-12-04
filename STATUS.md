---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "\"Needs you\" badge on Tasks with seen state and \"Mark all seen\""
updated: 2026-12-04
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-04: GN-124: a lead plan that Town Hall's validation refuses goes back to the lead once, with the refusal quoted as data; both attempts are journaled ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04: GN-122: `pytest -q` runs in parallel (pytest-xdist) and no test app waits for the host's `agy` or logs: 1 min 48 s on the PC, 2 min 19 s with CI's 4 workers ([docs](docs/testing.md)).
- 2026-12-04: GN-129: Huo runs a plan's `run_check` from the owner's `named-checks.json` (no network, time limit) and the reviewer gets exit code and output as evidence ([docs](docs/named-checks.md)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Phone and everyday UX, from Orca and T3 Code (UX)
- [ ] [GN-112] "Needs you" badge on Tasks with seen state and "Mark all seen" (after: GN-109)
  Reuse `task_card.needs_owner` (open PR, owner checkpoint) so the badge and the rows' "Your turn" agree; a badge on the
  Tasks tab and sidebar, seen state in `localStorage`, "Mark all seen" (`task_filter.pr_open` from GN-109 is looser: any unmerged PR).
  Verify with route tests and a 360 px check (light/dark, EN/ES).
  Recommended: claude-code, opus, high
- [ ] [GN-113] Task log watch mode (follow, jump to error, copy) and a lighter live stream (after: GN-111)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [GN-115] Chat polish: undo delete, rename in place, fold long messages, clearer send button, Quote (after: GN-108)
  Recommended: claude-code, sonnet, high
- [ ] [GN-114] Chat list shows time and running/approval/failed state (after: GN-115)
  Recommended: claude-code, sonnet, high
- [ ] [GN-116] Usage-limit card in chat with the reset time and "send at reset" (after: GN-114)
  Recommended: claude-code, sonnet, high
- [ ] [GN-118] "Can't reach Huo" offline page and an Android share target into New task
  Recommended: claude-code, sonnet, high
- [ ] [GN-120] Patch view on the phone: sticky file header, viewed marks, no nested scroller
  Recommended: claude-code, sonnet, high
- [ ] [GN-121] Faster New task: remember repo and priority, reuse a recent task (after: GN-107)
  Recommended: claude-code, sonnet, high
### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-130] (Marco) Set up `~/.baton/named-checks.json` and re-run HU-05 objective A (after: GN-129)
  Add `"marcobm1/pilot-sandbox": {"unit-tests": {"command": ["python", "-m", "pytest", "-q"]}}` ([format](docs/named-checks.md)),
  rebuild the agents image if not done yet, and check the verify task's review cites `check:unit-tests`.
- [ ] [GN-125] Let the owner ask for a new plan after a mandate is refused
  Detail: [docs/hu-05-followups.md](docs/hu-05-followups.md#gn-125-let-the-owner-ask-for-a-new-plan-after-a-mandate-is-refused)
  Recommended: claude-code, sonnet, high
- [ ] [GN-126] Say "stale" and offer "Refresh now" when a quota reading is too old
  Detail: [docs/hu-05-followups.md](docs/hu-05-followups.md#gn-126-say-stale-and-offer-refresh-now-when-a-quota-reading-is-too-old)
  Recommended: claude-code, sonnet, high
- [ ] [GN-127] Plan view: list each capability once, one per line
  Detail: [docs/hu-05-followups.md](docs/hu-05-followups.md#gn-127-plan-view-list-each-capability-once-one-per-line)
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
- 2026-12-04 (claude-code): GN-124: a plan refused by validation (`LeadOutputError`) is retried once with the refusal fenced as data; validation never relaxes ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04 (claude-code): GN-122: tests run in parallel by default (`-n auto`); each test must be isolated (`tmp_path`, port 0, no host CLIs or logs) and wait on conditions, not fixed sleeps ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: a check name means only what the owner's `named-checks.json` says per workspace (argv, no shell); unknown names refuse at the mandate and Check 3/4; checks run read-only with no network after Check 6 ([docs](docs/named-checks.md)).
- 2026-12-03 (codex): GN-119: Machines cleanup always respects retention, and shared pruning checks publication using the clone's origin refs ([docs](docs/machines.md#disk-and-worktrees-gn-119)).
- 2026-12-03 (claude-code): GN-103: a Docker outage is one `docker_down` alert (one open alert, one Telegram message) after 2 failed checks; Baton only reads Docker's log, never repairs ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03 (claude-code): GN-66: Antigravity's new section 6 permits running unmodified `agy` as a subagent, headless or over ACP; Huo never touches its tokens, so no Gemini use is switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66)).
- 2026-12-03 (claude-code): GN-101: a Codex turn is each tool item (counted when it starts) or agent message in `codex exec --json`; the item past the cap stops the container; the report is the last agent message ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).
- 2026-12-02 (claude-code): GN-99: only Detailed reports are rewritten, on the delivery thread; models get no tools (Claude `--tools ""`, Codex read-only, OpenCode deny-all) and skip under 10 % quota or after 60 s ([docs](docs/plain-telegram-reports.md#how-it-is-built-2026-12-02)).

## Log
- 2026-12-04 (claude-code): GN-124: `_draft_plan` asks the lead once more after a refused plan, with the refusal; tests in `tests/test_gn124_plan_retry.py`.
- 2026-12-04 (claude-code): GN-122: faster test suite: host's agy/logs hidden from test apps, compiled templates reused, pytest-xdist `-n auto` ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: named checks run on the host after the worker; their records are evidence the reviewer verifies ([docs](docs/named-checks.md)).
- 2026-12-04 (claude-code): mapped GN-129 (host-run named checks), the HU-05 pilot's open blocker.
- 2026-12-04 (claude-code): mapped GN-124–128, follow-ups from the HU-05 pilot.
- 2026-12-04 (claude-code): a managed repository task starts from its prerequisites' commits (HU-05: the verify task never saw the implement task's work).
