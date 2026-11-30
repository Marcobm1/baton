---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: Sync the STATUS.md size rule to townhall
updated: 2026-11-30
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-11-30: GN-64: `baton status compact` moves finished tasks, old decisions and old log lines to `docs/`; `baton check` warns per section ([how](docs/status-size.md)).
- 2026-11-30: GN-56: the map tells upstream from downstream, filters by group and state, and routes long arrows around cards ([how](docs/project-detail.md#three-ideas-from-kanvas-gn-56-2026-11-30)).
- 2026-11-30: CH-13: messages written while a local model works wait in a queue; with tools, Send now joins the running loop at its next round ([how](docs/local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Task map and STATUS.md (TM)
- [ ] [GN-73] Sync the STATUS.md size rule to townhall (after: GN-64)
  Copy the "Keep it short" rule of [docs/AGENT_INSTRUCTIONS.md](docs/AGENT_INSTRUCTIONS.md) into its AGENTS.md,
  run `baton status compact`, commit the archives. Verify: `baton check STATUS.md` has no warnings.
  Repo: Marcobm1/townhall
  Recommended: claude-code, sonnet, low
- [ ] [GN-74] Sync the STATUS.md size rule to proyectos (after: GN-64)
  As GN-73, for every STATUS.md and copy of the agent block there.
  Repo: Marcobm1/proyectos
  Recommended: claude-code, sonnet, low
- [ ] [GN-69] Review task maps across projects (after: GN-68)
  Extend [GN-68](docs/map-upkeep.md) with a weekly or on-demand review by a cheap model. Read each tracked `STATUS.md` and
  show Marco a list of open tasks that work elsewhere finished or made obsolete, with a link to the evidence for each.
  Verify with two fake projects: list the stale task and its evidence, then write a change only after Marco accepts it.
  Recommended: claude-code, opus, medium
### Security and sandbox (SB)
- [ ] [GN-67] All permissions: check that the agent is signed in, not only that its volume exists
  `sandbox_setup()` reports a CLI ready when its auth volume exists. On 2026-11-30 Codex's volume
  existed after an unfinished `codex login --device-auth` (no `auth.json`): Huo offered All
  permissions and the turn failed with 401. Ask the CLI itself (`codex login status`, the Claude
  and agy equivalents) in a throwaway container, cached for a few minutes; never read the files.
  Verify: an empty volume shows the login step on the page. Recommended: claude-code, claude-opus-5-5, medium
### Tasks, agents and providers (AG)
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Re-read them on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)). If unchanged, turn off (do not
  remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the quota poll, behind one
  setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, claude-opus-5-5, high
- [ ] [GN-50] Remove leftover task worktrees and stop leaving them behind
  `~/.baton/worktrees` holds 28 folders from finished, failed and cancelled tasks (all clean on 2026-11-29).
  Find which task endings skip the cleanup, fix them with a test, and add a safe prune for existing ones
  (only clean worktrees whose task is finished).
  Recommended: codex, gpt-6.2-sol, medium
- [ ] [GN-72] Select queued tasks on /tasks and reorder them by hand
  Bulk priority, top, bottom and cancel; ↑/↓ and drag with a stored `queue_rank`; chains keep their order.
  Spec and checks: [docs/task-queue.md](docs/task-queue.md#planned-select-and-reorder-queued-tasks-gn-72).
  Recommended: claude-code, opus, medium
### Interface (UI)
- [ ] [GN-57] RV-C2: Remaining copy and language clean-up (after: GN-53)
  Left out of RV-C: symbols drawn by scripts (`task-map.js`, `chat-common.js`), task messages and quota
  errors stored in English, the cryptic refresh line on Quotas, the long statistics column on Ranking,
  13 help texts over 160 characters, and Town Hall session status and mode shown untranslated.
  Recommended: claude-code, opus, medium
- [ ] [GN-49] Retry: make the pages faster, with before/after timings
  Two OpenCode attempts failed on 2026-11-25 (exit code 1) and nobody retried. Measure first (page load,
  `/api` response times, static asset size), fix the slowest parts, and report a before/after table.
  Recommended: claude-code, opus, medium
### Machines and alerts (MA)
- [ ] [GN-71] Longer Telegram task reports: summary, goals met and key details
  Build the message from the report's sections plus agent, duration, PR and a link; under 4096 characters.
  Spec and checks: [docs/machines.md](docs/machines.md#planned-longer-telegram-task-reports-gn-71).
  Recommended: claude-code, opus, medium

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-11-30: what only grows leaves `STATUS.md`: `baton status compact` moves finished tasks to `docs/tasks-done.md` (Baton still reads them), decisions past 8 to `docs/decisions.md`, older log lines to `docs/history.md` ([why](docs/status-size.md)).
- 2026-11-30 (Marco asked): the map is split by theme (TM, SB, AG, UI, TH, MA, CH) instead of one General group; task IDs keep their old prefix so links elsewhere still work.
- 2026-11-30 (Marco): Gemini's uses that Google's terms may not allow stay as they are until 2026-12-03 (no Gemini quota until then); if the terms are unchanged, they are switched off, not removed (GN-66).
- 2026-11-29 (Marco): Baton may give a terminal agent a tool of its own through MCP. The first one only shows Codex's plan; a tool that does something needs a new decision ([docs/security.md](docs/security.md)).
- 2026-11-27 (Marco): The task map lives in `STATUS.md` under `## Next` (groups, IDs, `(after: …)`, indented subtasks). No stored coordinates; progress counts top-level tasks, archived ones included.
- 2026-11-27 (Marco): Deliberation lives in `Marcobm1/townhall`, pinned by commit in `pyproject.toml`. Sessions are read-only in disposable worktrees.
- 2026-11-27 (Marco): The visible brand is **Huo**. The package, CLI, `BATON_*` variables, `~/.baton` and the scheduled task keep the Baton name.
- 2026-11-26 (Marco): The UI reference is the Claude Code desktop app, with a near-black dark theme ([docs/design.md](docs/design.md)).

## Log
- 2026-11-30 (claude-code): GN-64: `baton status compact` and per-section caps; ran here, 21.6 KB -> 8 KB. GN-71/72 specs moved to their docs.
- 2026-11-30 (claude-code): added GN-72 (Marco): select queued tasks on /tasks, bulk priority/top/bottom/cancel and manual order.
- 2026-11-30 (claude-code): added GN-71 (Marco): longer Telegram task reports with summary, goals met, changes, map changes, next steps and a link.
- 2026-11-30 (claude-code): GN-56: three Kanvas ideas in the native map: green/blue upstream/downstream, state chips and Groups as filters, long arrows bent through free gaps. Browser test added.
- 2026-11-30 (claude-code): map reorganised: the 70 General tasks moved into six themed groups, finished ones by date, open ones last by priority; `next` is GN-64.
- 2026-11-30 (claude-code): GN-70: self-update to 40a48b8 rolled back on the PC: two chat tests asked the real Docker, which now has the signed-in sandbox. `tests/conftest.py` hides it; checked on the PC (15 passed).
