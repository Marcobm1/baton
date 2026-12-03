---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Typing in chat on the phone: Enter adds a line, composer stays above the keyboard"
updated: 2026-12-03
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-03: GN-103: a Docker Desktop outage shows on /machines and goes to Telegram once, with the crash log line and the known fix, then "recovered" ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03: GN-105: `.gitignore` ignores `.env.*` (keeping `.env.example`), so `.env` backups can't be committed; the README says to keep them in `<data>/env-backups`.
- 2026-12-03: GN-101: Codex can work and review in orchestration: Baton counts its `codex exec --json` items and stops the container at the turn cap ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Phone and everyday UX, from Orca and T3 Code (UX)
- [ ] [GN-108] Typing in chat on the phone: Enter adds a line, composer stays above the keyboard (after: GN-107)
  On touch screens Enter inserts a newline and only the send button sends (desktop keeps Enter = send, Shift+Enter = line) in
  `chat.js` and `agents-chat.js`; add `enterkeyhint`, `interactive-widget=resizes-content` in the viewport meta, and hide the
  phone tab bar while the composer has focus. Spec: [review](docs/orca-t3code-review-2.md#accepted-gn-107-to-gn-121).
  Verify with Playwright (`tests/test_chat_browser.py` style, `is_mobile`/`has_touch` at 360 px, light and dark): Enter
  adds a line, the send button sends, the composer is not covered, and desktop Enter still sends. The drafts script
  (`docs/drafts.md`) must keep working.
  Recommended: claude-code, sonnet, high
- [ ] [GN-109] Search and filters on /tasks, with a search bar above the phone tab bar (after: GN-110)
  `?q=` over title, repo and summary plus agent and "PR open" chips in `routes/tasks.py`, kept by the pager and the
  status/repo chips; filter before `task_card.card` runs. Verify with route tests and a 360 px browser check (light/dark).
  Recommended: claude-code, sonnet, high
- [ ] [GN-111] One primary next step on the task page (retry, run again with another agent on quota, fix checks) (after: GN-110)
  Recommended: claude-code, opus, high
- [ ] [GN-112] "Needs you" badge on Tasks with seen state and "Mark all seen" (after: GN-109)
  Reuse `task_card.needs_owner` (open PR, owner checkpoint) so the badge and the rows' "Your turn" agree.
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
- [ ] [GN-119] Worktree cleanup card on /machines (preview, Clean now, optional daily run)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [GN-120] Patch view on the phone: sticky file header, viewed marks, no nested scroller
  Recommended: claude-code, sonnet, high
- [ ] [GN-121] Faster New task: remember repo and priority, reuse a recent task (after: GN-107)
  Recommended: claude-code, sonnet, high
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
- 2026-12-03 (claude-code): GN-103: a Docker outage is one `docker_down` alert (one open alert, one Telegram message) after 2 failed checks; Baton only reads Docker's log, never repairs ([docs](docs/machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03 (claude-code): GN-66: Antigravity's new section 6 permits running unmodified `agy` as a subagent, headless or over ACP; Huo never touches its tokens, so no Gemini use is switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66)).
- 2026-12-03 (claude-code): GN-101: a Codex turn is each tool item (counted when it starts) or agent message in `codex exec --json`; the item past the cap stops the container; the report is the last agent message ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).
- 2026-12-02 (claude-code): GN-99: only Detailed reports are rewritten, on the delivery thread; models get no tools (Claude `--tools ""`, Codex read-only, OpenCode deny-all) and skip under 10 % quota or after 60 s ([docs](docs/plain-telegram-reports.md#how-it-is-built-2026-12-02)).
- 2026-12-02 (claude-code): HU-10: one `--internal` network + allowlist proxy per turn; only CLIs with an enforced turn cap (Claude, OpenCode) run; colleague turns hold quota ([docs](docs/orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).
- 2026-12-02 (gemini): GN-77: ACP, Claude and Codex chats emit `permission_done` under `cond` before writing the reply to the subprocess, and `permission` before starting its timer ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02 (gemini): GN-88: isolate desktop rail vs chat drawer `[data-sidebar-toggle]`, restore focus on Escape across menus/popovers/`<dialog>`s, vary status dots by shape, and enforce 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).
- 2026-12-02 (claude-code): HU-09: a cut publication is undone, never rolled forward; only a fully restored folder settles `failed`, else `unresolved` ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).

## Log
- 2026-12-03 (claude-code): self-update gives `pytest` 30 minutes (was 15; the update to cf73234 timed out and rolled back); added GN-122 to make the suite faster.
- 2026-12-03 (claude-code): GN-103: `baton/docker_watch.py` checks the engine on the minute tick (every 3 min, 2 failures) and uses the alert engine (`docker_down`, `set_condition`, `on_resolved`); `BATON_DOCKER_WATCH=0` turns it off.
- 2026-12-03 (codex): GN-104 retries failed tests once by exact ID and shows the recovered test names after restart ([docs](docs/self-update.md#retrying-failed-tests-once-gn-104-2026-12-03)).
- 2026-12-03 (claude-code): added GN-107 to GN-121 from a second Orca/T3 Code review by four Sonnet subagents ([review](docs/orca-t3code-review-2.md)).
- 2026-12-03 (claude-code): GN-105: `.gitignore` gets `.env.*` and `!.env.example`; README `.env` section says to keep backups outside the repo; `tests/test_gitignore_env.py` uses `git check-ignore`.
- 2026-12-03 (claude-code): GN-66 closed: `docs/gemini-terms.md` records the 2026-12-01 terms (checked on antigravity.google/terms) and where each Huo use stands.
