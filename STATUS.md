---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses"
updated: 2026-12-02
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-02: HU-10: orchestration turns reach only their provider's API hosts, Codex/Gemini are refused (no turn cap), and colleagues share the workers' quota admission ([docs](docs/orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).
- 2026-12-02: GN-77: approval timeouts and answers now record `permission_done` under `cond` before waking the agent subprocess (ACP, Claude Code, Codex), stopping goals from sending an extra turn ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02: GN-88: script-built menus, toggles, popovers and `<dialog>`s now keep `aria-expanded`, restore focus on Escape, add non-colour cues, and meet 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-93] (Marco) Add `Analisis=C:\IA\pruebas-opencode\analisis-orca-t3code` to BATON_WORK_FOLDERS, restart
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Tasks, agents and providers (AG)
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Re-read them on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)). If unchanged, turn off (do not
  remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the quota poll, behind one
  setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, opus, high
- [ ] [GN-94] Say at once when an orchestration work folder can't be mounted (hard links)
  Check when the objective is created, name the files ([#13](docs/orca-t3code-review.md)). Verify: tests.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-96] Let the owner settle an "unresolved" Huo attempt
  HU-06 leaves a run cut by a restart that may have pushed or written in a work folder as `unresolved` (no outcome, blocks
  overlapping writes); since HU-09 also a publication whose undo failed (journal in `<data>/publications/`, reason names the files). Show it on the objective page with what to check, and let Marco record succeeded/failed/cancelled.
  Verify: bridge + page tests with a fake interrupted run.
  Recommended: claude-code, opus, high
- [ ] [GN-100] (Marco) Start Docker Desktop, run `baton egress-check claude-code` and `baton egress-check opencode`, confirm the HU-10 pilot profile
  Both must print PASS; evidence in `<data>/egress-checks/`. Fix a wrong host list with `BATON_EGRESS_HOSTS_<AGENT>` ([profile](docs/orchestration-bridge.md#pilot-profile-proposed-for-marco-to-confirm)). Keep writes locked.
- [ ] [GN-101] Count Codex turns on the host so Codex can work and review in orchestration (after: GN-100)
  HU-10 refuses Codex: `codex exec` has no turn limit. Run it with `--json`, count tool/agent items while it runs, stop
  the container at the mandate's cap, read the summary from the last agent message; same for colleague turns.
  Verify: hermetic tests with a fake JSONL stream that crosses the cap.
  Recommended: claude-code, opus, high
### Machines and alerts (MA)
- [ ] [GN-99] Telegram reports rewritten in plain language by a small model, with a fallback queue
  A model (Sonnet 5.5 first) rewrites each finished task's report: what happened, why it matters, what Marco must do.
  Fallback queue set on /machines; if all fail, today's report goes out unchanged ([spec](docs/plain-telegram-reports.md)).
  Verify: fake models for the rewrite, a fallback, all failing, masking and the off switch.
  Recommended: claude-code, opus, high
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-02 (claude-code): HU-10: one `--internal` network + allowlist proxy per turn; only CLIs with an enforced turn cap (Claude, OpenCode) run; colleague turns hold quota ([docs](docs/orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).
- 2026-12-02 (gemini): GN-77: ACP, Claude and Codex chats emit `permission_done` under `cond` before writing the reply to the subprocess, and `permission` before starting its timer ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02 (gemini): GN-88: isolate desktop rail vs chat drawer `[data-sidebar-toggle]`, restore focus on Escape across menus/popovers/`<dialog>`s, vary status dots by shape, and enforce 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).
- 2026-12-02 (claude-code): HU-09: a cut publication is undone, never rolled forward; only a fully restored folder settles `failed`, else `unresolved` ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).
- 2026-12-02 (claude-code): GN-84: patches come from GitHub's compare API (`base...sha`) as escaped HTML fragments loaded on open, pinned to the SHA the page showed; the last 4 commits' files stay in memory ([docs](docs/task-details.md#read-only-patch-view-gn-84-2026-12-02)).
- 2026-12-02 (claude-code): GN-96: an owner "succeeded" on an interrupted attempt skips the evidence review; the `owner` verdict is read from the host record ([docs](docs/orchestration-bridge.md#settling-an-interrupted-attempt-gn-96-2026-12-02)).
- 2026-12-02 (gemini): GN-94: check work-folder hard links on objective creation (not `GET /townhall`) and re-render `/townhall` with HTTP 400 naming the files; Check 3–5 remain ([docs](docs/orchestration-bridge.md#early-work-folder-hard-link-check-gn-94-2026-12-02)).
- 2026-12-02 (claude-code): GN-82: `static/live.js` wraps same-origin `fetch`/`EventSource` and probes `/healthz` (30 s idle, 10 s degraded, at once on return) instead of a heartbeat stream per tab ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).

## Log
- 2026-12-02 (claude-code): HU-10: `baton/egress.py` + `egress_proxy.py`, `baton egress-check`, `PolicyExecutionBridge.admit_colleague`/`turn_cap_denial`, colleague `--max-turns`/`steps`; 20 tests in `tests/test_hu10_limits.py`.
- 2026-12-02 (claude-code): added GN-99 (plain-language Telegram reports with a fallback model queue; Marco's idea).
- 2026-12-02 (gemini): GN-77: atomic `pending` + `permission`/`permission_done` ordering before subprocess I/O in `agent_chat.py`, `chat_claude.py`, `chat_codex.py`; regression test for all 3 transports in `tests/test_chat_goal.py` + 50 Windows runs.
- 2026-12-02 (gemini): GN-88: keyboard/focus/aria-expanded/44 px/non-colour updates across `base.html`, `theme.js`, `lightbox.js`, `chat*`, `task-queue.js`, `task-map*`, `style.css`; 6 tests in `tests/test_accessibility.py` (1280 & 360 px Playwright).
- 2026-12-02 (claude-code): HU-09: `attempt_workspace.Publication`, `bridge._recover_publications`/`mark_unresolved`, `HostEvidenceReader._absent`; 13 tests in `tests/test_hu09_publication.py`.
- 2026-12-02 (claude-code): GN-82: finished Gemini's WIP (stopped by a 404): merged with GN-90's phone top bar, `conn_status` macro, `live.js` tracking, EN/ES strings; unit + real server-drop browser tests at 1280/360 px.
