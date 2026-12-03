---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses"
updated: 2026-12-03
updated_by: codex
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-03: GN-102: the map review attaches its input to OpenCode by absolute path (OpenCode answered "File not found" for a relative one).
- 2026-12-03: HU-12: Huo admits OpenCode workers and reviewers using the OpenCode Go five-hour window ([docs](docs/orchestration-bridge.md#opencode-go-quota-admission-hu-12-2026-12-03)).
- 2026-12-02: Plain Telegram reports start with what the task was for ("De qué iba la tarea"), written from its description ([docs](docs/plain-telegram-reports.md#what-the-task-was-for-2026-12-02)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Tasks, agents and providers (AG)
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Re-read them on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)). If unchanged, turn off (do not
  remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the quota poll, behind one
  setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, opus, high
- [ ] [GN-101] Count Codex turns on the host so Codex can work and review in orchestration (after: GN-100)
  HU-10 refuses Codex: `codex exec` has no turn limit. Run it with `--json`, count tool/agent items while it runs, stop
  the container at the mandate's cap, read the summary from the last agent message; same for colleague turns.
  Verify: hermetic tests with a fake JSONL stream that crosses the cap.
  Recommended: claude-code, opus, high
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
- 2026-12-02 (claude-code): GN-99: only Detailed reports are rewritten, on the delivery thread; models get no tools (Claude `--tools ""`, Codex read-only, OpenCode deny-all) and skip under 10 % quota or after 60 s ([docs](docs/plain-telegram-reports.md#how-it-is-built-2026-12-02)).
- 2026-12-02 (claude-code): HU-10: one `--internal` network + allowlist proxy per turn; only CLIs with an enforced turn cap (Claude, OpenCode) run; colleague turns hold quota ([docs](docs/orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).
- 2026-12-02 (gemini): GN-77: ACP, Claude and Codex chats emit `permission_done` under `cond` before writing the reply to the subprocess, and `permission` before starting its timer ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02 (gemini): GN-88: isolate desktop rail vs chat drawer `[data-sidebar-toggle]`, restore focus on Escape across menus/popovers/`<dialog>`s, vary status dots by shape, and enforce 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).
- 2026-12-02 (claude-code): HU-09: a cut publication is undone, never rolled forward; only a fully restored folder settles `failed`, else `unresolved` ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).
- 2026-12-02 (claude-code): GN-84: patches come from GitHub's compare API (`base...sha`) as escaped HTML fragments loaded on open, pinned to the SHA the page showed; the last 4 commits' files stay in memory ([docs](docs/task-details.md#read-only-patch-view-gn-84-2026-12-02)).
- 2026-12-02 (claude-code): GN-96: an owner "succeeded" on an interrupted attempt skips the evidence review; the `owner` verdict is read from the host record ([docs](docs/orchestration-bridge.md#settling-an-interrupted-attempt-gn-96-2026-12-02)).
- 2026-12-02 (gemini): GN-94: check work-folder hard links on objective creation (not `GET /townhall`) and re-render `/townhall` with HTTP 400 naming the files; Check 3–5 remain ([docs](docs/orchestration-bridge.md#early-work-folder-hard-link-check-gn-94-2026-12-02)).

## Log
- 2026-12-03 (claude-code): added GN-103 (Docker down alert), GN-104 (self-update reruns failing tests once) and GN-105 (ignore `.env` backups), from today's incidents.
- 2026-12-03 (claude-code): GN-100: Docker Desktop 4.75 crashed at start on stale AF_UNIX sockets (`Docker\run\dockerInference`, `docker-secrets-engine\engine.sock`); with Marco's permission renamed both folders and turned `EnableDockerAI` off, then both `baton egress-check` profiles printed PASS.
- 2026-12-03 (codex): HU-14: pilot admission refuses stale or reset quota windows for workers and colleagues. Both HU-13 probes passed with writes locked ([docs](docs/orchestration-bridge.md#five-hour-reading-freshness-hu-14-2026-12-03)).
- 2026-12-03 (claude-code): GN-93: with Marco's permission, `.env` edited only in `BATON_WORK_FOLDERS` (+`Analisis`, +`Piloto` for HU-05) and `BATON_ORCHESTRATION_WRITES=0`, backup outside the repo, Huo restarted; both folders and the private `Marcobm1/pilot-sandbox` show in the task form.
- 2026-12-03 (claude-code): GN-102: `map_review.ask_model` passes `str(Path(folder) / "review.txt")` to `--file`; the test now asserts it is absolute.
- 2026-12-03 (codex): HU-12 wired the Go five-hour window into application admission and tested quota, shared reservations and independent review with writes locked.
