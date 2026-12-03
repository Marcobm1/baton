---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Marco fixes the OpenCode Go key (HU-15), then the first write pilot (HU-05)"
updated: 2026-12-03
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-03: GN-101: Codex can work and review in orchestration: Baton counts its `codex exec --json` items and stops the container at the turn cap ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).
- 2026-12-03: GN-102: the map review attaches its input to OpenCode by absolute path (OpenCode answered "File not found" for a relative one).
- 2026-12-03: HU-12: Huo admits OpenCode workers and reviewers using the OpenCode Go five-hour window ([docs](docs/orchestration-bridge.md#opencode-go-quota-admission-hu-12-2026-12-03)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Phone and everyday UX, from Orca and T3 Code (UX)
- [ ] [GN-107] Drafts survive in the task form, chat and Town Hall
  Spec and checks: [review](docs/orca-t3code-review-2.md#accepted-gn-107-to-gn-121).
  Recommended: claude-code, sonnet, high
- [ ] [GN-108] Typing in chat on the phone: Enter adds a line, composer stays above the keyboard (after: GN-107)
  Recommended: claude-code, sonnet, high
- [ ] [GN-110] Task rows as three-line cards, with running/last-step/took times
  Recommended: claude-code, opus, high
- [ ] [GN-109] Search and filters on /tasks, with a search bar above the phone tab bar (after: GN-110)
  Recommended: claude-code, sonnet, high
- [ ] [GN-111] One primary next step on the task page (retry, run again with another agent on quota, fix checks) (after: GN-110)
  Recommended: claude-code, opus, high
- [ ] [GN-112] "Needs you" badge on Tasks with seen state and "Mark all seen" (after: GN-109)
  Recommended: claude-code, opus, high
- [ ] [GN-113] Task log watch mode (follow, jump to error, copy) and a lighter live stream (after: GN-111)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [GN-115] Chat polish: undo delete, rename in place, fold long messages, clearer send button, Quote (after: GN-108)
  Recommended: claude-code, sonnet, high
- [ ] [GN-114] Chat list shows time and running/approval/failed state (after: GN-115)
  Recommended: claude-code, sonnet, high
- [ ] [GN-116] Usage-limit card in chat with the reset time and "send at reset" (after: GN-114)
  Recommended: claude-code, sonnet, high
- [ ] [GN-117] Notification control: failures only, quiet hours, per-repo mute
  Recommended: codex, gpt-6.2-sol, high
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
- [ ] [GN-103] Say on /machines and Telegram when Docker Desktop is down or crashed, with the known fix
  On 2026-12-03 Docker Desktop 4.75 crashed at start on stale sockets and tasks waited silently. Check the engine every few
  minutes; when down, show it on /machines and send one alert with the backend's error line (no user paths) and the fix
  (quit Docker, rename `Docker\run` and `docker-secrets-engine`, start). Never delete or rename anything by itself.
  Verify: tests with a fake engine probe and log (up, down, crashed, recovered; one alert per outage).
  Recommended: claude-code, sonnet, high
- [ ] [GN-104] Self-update: rerun the failing tests once before rolling back
  On 2026-12-03 a flaky keyboard test failed `pytest -q` and blocked an update until a new commit. Rerun only the failed tests once (`pytest --lf`); roll back only if they fail again, and record the flaky names on /machines and in the task log.
  Verify: tests with a fake pytest that fails then passes, and fails twice.
  Recommended: codex, gpt-6.2-sol, high
- [ ] [GN-105] Ignore `.env` backups in Git
  Add `.env.*` (keeping `.env.example` tracked) to `.gitignore` so a backup like `.env.bak-<date>` can never be committed; say where to keep backups in the README's `.env` section.
  Verify: a test that `git check-ignore` matches `.env.bak-20261203` and not `.env.example`.
  Recommended: claude-code, sonnet, high
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-03 (claude-code): GN-66: Antigravity's new section 6 permits running unmodified `agy` as a subagent, headless or over ACP; Huo never touches its tokens, so no Gemini use is switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66)).
- 2026-12-03 (claude-code): GN-101: a Codex turn is each tool item (counted when it starts) or agent message in `codex exec --json`; the item past the cap stops the container; the report is the last agent message ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).
- 2026-12-02 (claude-code): GN-99: only Detailed reports are rewritten, on the delivery thread; models get no tools (Claude `--tools ""`, Codex read-only, OpenCode deny-all) and skip under 10 % quota or after 60 s ([docs](docs/plain-telegram-reports.md#how-it-is-built-2026-12-02)).
- 2026-12-02 (claude-code): HU-10: one `--internal` network + allowlist proxy per turn; only CLIs with an enforced turn cap (Claude, OpenCode) run; colleague turns hold quota ([docs](docs/orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).
- 2026-12-02 (gemini): GN-77: ACP, Claude and Codex chats emit `permission_done` under `cond` before writing the reply to the subprocess, and `permission` before starting its timer ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02 (gemini): GN-88: isolate desktop rail vs chat drawer `[data-sidebar-toggle]`, restore focus on Escape across menus/popovers/`<dialog>`s, vary status dots by shape, and enforce 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).
- 2026-12-02 (claude-code): HU-09: a cut publication is undone, never rolled forward; only a fully restored folder settles `failed`, else `unresolved` ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).
- 2026-12-02 (claude-code): GN-84: patches come from GitHub's compare API (`base...sha`) as escaped HTML fragments loaded on open, pinned to the SHA the page showed; the last 4 commits' files stay in memory ([docs](docs/task-details.md#read-only-patch-view-gn-84-2026-12-02)).

## Log
- 2026-12-03 (claude-code): added GN-107 to GN-121 from a second Orca/T3 Code review by four Sonnet subagents ([review](docs/orca-t3code-review-2.md)).
- 2026-12-03 (claude-code): GN-66 closed: `docs/gemini-terms.md` records the 2026-12-01 terms (checked on antigravity.google/terms) and where each Huo use stands.
- 2026-12-03 (claude-code): GN-101: `baton/codex_turns.py` counts Codex turns; workers follow the task log, colleagues read stdout; HU-10's turn-cap list now includes Codex. Hermetic tests only (Docker down).
- 2026-12-03 (claude-code): added GN-103 (Docker down alert), GN-104 (self-update reruns failing tests once) and GN-105 (ignore `.env` backups), from today's incidents.
- 2026-12-03 (claude-code): GN-100: Docker Desktop 4.75 crashed at start on stale AF_UNIX sockets (`Docker\run\dockerInference`, `docker-secrets-engine\engine.sock`); with Marco's permission renamed both folders and turned `EnableDockerAI` off, then both `baton egress-check` profiles printed PASS.
- 2026-12-03 (codex): HU-14: pilot admission refuses stale or reset quota windows for workers and colleagues. Both HU-13 probes passed with writes locked ([docs](docs/orchestration-bridge.md#five-hour-reading-freshness-hu-14-2026-12-03)).
