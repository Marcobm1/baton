---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "\"Needs you\" badge on Tasks with seen state and \"Mark all seen\""
updated: 2026-12-03
updated_by: codex
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-03: The OpenCode Go card works again: Huo sends its own User-Agent (Cloudflare refused Python's default with error 1010, shown as "no Go subscription").
- 2026-12-03: GN-123: when opencode.ai refuses the Go key, Quotas shows OpenCode's reason (never the key).
- 2026-12-03: GN-109: `/tasks` history has `?q=` search (title, repo, branch, summary) plus agent and "PR open" chips; on phones a search bar sits above the tab bar with "Filters · N" ([docs](docs/task-search.md)).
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
- [ ] [GN-124] When the lead's plan fails validation, give it the error and ask once more
  HU-05 lost three rounds to shape slips ("read" for an operation, a bare-string artifact, a path as a check name),
  each needing a new objective or a manual "ask again". In `_draft_plan`, on a `LeadOutputError` retry the lead once
  with the refusal text fenced as data; never relax validation. Record both attempts in the journal. Tests with a fake
  lead that fails then succeeds, and one that fails twice.
  Recommended: claude-code, opus, high
- [ ] [GN-125] Let the owner ask for a new plan after a mandate is refused
  HU-05 plan v1 asked for `run_check ./`, the mandate refused it, and the only way out was stopping and registering the objective again. Offer "Ask the lead for a new plan" on a plan with no mandate (journaled, owner only, same validation), and show the mandate refusal next to the plan.
  Recommended: claude-code, sonnet, high
- [ ] [GN-126] Say "stale" and offer "Refresh now" when a quota reading is too old
  Admission said "unknown or below the floor of 25%" for a Claude reading 26 minutes old (HU-14 limit 15). Distinguish
  stale from low in the message, and add an owner button on the orchestration page that runs the same refresh as
  `baton ping claude|codex` for that provider (POST, CSRF, rate-limited), then retries admission.
  Recommended: claude-code, sonnet, high
- [ ] [GN-127] Plan view: list each capability once, one per line
  The plan card printed `read_artifact pilot/text.pyread_artifact tests/test_text.py…`: items glued together and every input read twice (from inputs and capabilities). Deduplicate with `task_capabilities` order kept and render a list; same in the JSON view.
  Recommended: claude-code, sonnet, high
- [ ] [GN-128] Propose how OpenCode can work in orchestration (docs only, Marco decides)
  OpenCode is off in orchestration since #239: its sandbox has no credentials and no local-model provider. Compare (a)
  a dedicated OpenCode auth volume like Claude/Codex, (b) passing local `llama-server` models through the policy
  sandbox (provider config + egress to the host), (c) leaving it off. For each: what credential enters the container,
  egress hosts, quota admission (HU-12), and risks. No code.
  Recommended: claude-code, opus, high

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  With Docker up and writes locked, run a read-only objective with a Codex worker and a Codex reviewer; the task log
  should end with `== Turns counted by Baton: N of cap` and the review should carry Codex's last message.
### Machines and alerts (MA)
- [ ] [GN-122] Make the test suite fast enough for the self-update
  On Marco's PC `pytest -q` takes about 14+ minutes (Windows CI ~13). Measure with `--durations=30`, speed up the slowest (shared browser and app fixtures, no real sleeps or timeouts in tests), and consider `pytest-xdist` (pinned) if tests are isolated. Goal: under 6 minutes on Windows CI.
  Recommended: claude-code, opus, high
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-03 (codex): GN-119: Machines cleanup always respects retention, and shared pruning checks publication using the clone's origin refs ([docs](docs/machines.md#disk-and-worktrees-gn-119)).
- 2026-12-03 (claude-code): GN-103: a Docker outage is one `docker_down` alert (one open alert, one Telegram message) after 2 failed checks; Baton only reads Docker's log, never repairs ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03 (claude-code): GN-66: Antigravity's new section 6 permits running unmodified `agy` as a subagent, headless or over ACP; Huo never touches its tokens, so no Gemini use is switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66)).
- 2026-12-03 (claude-code): GN-101: a Codex turn is each tool item (counted when it starts) or agent message in `codex exec --json`; the item past the cap stops the container; the report is the last agent message ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).
- 2026-12-02 (claude-code): GN-99: only Detailed reports are rewritten, on the delivery thread; models get no tools (Claude `--tools ""`, Codex read-only, OpenCode deny-all) and skip under 10 % quota or after 60 s ([docs](docs/plain-telegram-reports.md#how-it-is-built-2026-12-02)).
- 2026-12-02 (claude-code): HU-10: one `--internal` network + allowlist proxy per turn; only CLIs with an enforced turn cap (Claude, OpenCode) run; colleague turns hold quota ([docs](docs/orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).
- 2026-12-02 (gemini): GN-77: ACP, Claude and Codex chats emit `permission_done` under `cond` before writing the reply to the subprocess, and `permission` before starting its timer ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02 (gemini): GN-88: isolate desktop rail vs chat drawer `[data-sidebar-toggle]`, restore focus on Escape across menus/popovers/`<dialog>`s, vary status dots by shape, and enforce 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).

## Log
- 2026-12-04 (claude-code): mapped GN-124–128, follow-ups from the HU-05 pilot.
- 2026-12-04 (claude-code): HU-05 pilot gaps: OpenCode off in orchestration (sandbox has no credentials), workers write no .pyc/pytest cache, agents image gets python + pytest (rebuild needed) ([doc](docs/orchestration-bridge.md#what-the-hu-05-pilot-found-in-the-sandbox-2026-12-04)).
- 2026-12-03 (claude-code): Town Hall pin moved to 78a923e (townhall #39): capability scopes the mandate would refuse now fail when the plan is drafted, and the prompt explains each scope.
- 2026-12-03 (claude-code): Town Hall pin moved to 758bf2c (townhall #38): the plan prompt spells out the artifact shape and that commit/open_pr are refused.
- 2026-12-03 (claude-code): Town Hall pin moved to b3e9611 (townhall #37): the lead's plan prompt now names the valid operations; the HU-05 pilot's first plan had been refused for `"read"`.
- 2026-12-03 (claude-code): OpenCode Go 403 was Cloudflare error 1010 on the `Python-urllib` User-Agent (checked without any key: default UA 403, `baton`/`curl` UA 401); `quotas.GO_USER_AGENT`, firewall refusals named as such.
