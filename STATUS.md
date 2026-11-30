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
- [ ] [GN-72] Select queued tasks on /tasks and reorder them by hand
  Bulk priority, top, bottom and cancel; ↑/↓ and drag with a stored `queue_rank`; chains keep their order.
  Spec and checks: [docs/task-queue.md](docs/task-queue.md#planned-select-and-reorder-queued-tasks-gn-72).
  Recommended: claude-code, opus, medium
- [ ] [GN-76] Resolve STATUS.md-only merge conflicts instead of leaving the PR open
  On 2026-11-30 GN-50 and GN-71 stopped at "405: merge conflicts": STATUS.md and the archives changed on main while they ran.
  When the only conflicts are STATUS.md and its archives, merge main into the branch, keep main's file, re-apply the task's own
  lines (its tick, new tasks, decision, log), run `baton status compact`, push, wait for green CI, merge. Other conflicts: as today.
  A new task ID that already exists on main gets the next free one (GN-71's GN-72 clashed). Verify with fake repos for each case.
  Recommended: claude-code, opus, high
- [ ] [GN-77] Flaky on Windows: after an approval times out, the goal sometimes sends one more turn
  `test_an_unanswered_approval_low_quota_or_a_closed_chat_stop_it` failed on windows-latest (PR #164): `automatic` was [(1, 5)].
  Find the race between the timeout and the goal's next-turn decision; fix the code if it is real, not only the test.
  Verify: the test passes 50 runs in a row on Windows.
  Recommended: codex, gpt-6.2-sol, high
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
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-11-30: GN-71: detailed Telegram task reports; Short / Detailed on /machines ([how](docs/machines.md#detailed-telegram-task-reports-gn-71-2026-11-30)).
- 2026-11-30: what only grows leaves `STATUS.md`: `baton status compact` moves finished tasks to `docs/tasks-done.md` (Baton still reads them), decisions past 8 to `docs/decisions.md`, older log lines to `docs/history.md` ([why](docs/status-size.md)).
- 2026-11-30 (Marco asked): the map is split by theme (TM, SB, AG, UI, TH, MA, CH) instead of one General group; task IDs keep their old prefix so links elsewhere still work.
- 2026-11-30 (Marco): Gemini's uses that Google's terms may not allow stay as they are until 2026-12-03 (no Gemini quota until then); if the terms are unchanged, they are switched off, not removed (GN-66).
- 2026-11-29 (Marco): Baton may give a terminal agent a tool of its own through MCP. The first one only shows Codex's plan; a tool that does something needs a new decision ([docs/security.md](docs/security.md)).
- 2026-11-27 (Marco): The task map lives in `STATUS.md` under `## Next` (groups, IDs, `(after: …)`, indented subtasks). No stored coordinates; progress counts top-level tasks, archived ones included.
- 2026-11-27 (Marco): Deliberation lives in `Marcobm1/townhall`, pinned by commit in `pyproject.toml`. Sessions are read-only in disposable worktrees.
- 2026-11-27 (Marco): The visible brand is **Huo**. The package, CLI, `BATON_*` variables, `~/.baton` and the scheduled task keep the Baton name.

## Log
- 2026-11-30 (claude-code): merged GN-50, GN-64 and GN-71 by hand (STATUS.md conflicts, a lint error); fixed a Town Hall test that failed near midnight; added GN-76 and GN-77.
- 2026-11-30 (claude-code): GN-71: Telegram reports built from the report sections (HTML, escaped, under 4096); webhook unchanged; added GN-75 (Marco).
- 2026-11-30 (codex): GN-50: clean worktrees are removed on task exit, and `baton prune-worktrees` previews cleanup of finished runs. [Rules and usage](docs/cancelling-tasks.md#cleaning-up-leftover-worktrees).
- 2026-11-30 (claude-code): GN-64: `baton status compact` and per-section caps; ran here, 21.6 KB -> 8 KB. GN-71/72 specs moved to their docs.
- 2026-11-30 (claude-code): added GN-72 (Marco): select queued tasks on /tasks, bulk priority/top/bottom/cancel and manual order.
- 2026-11-30 (claude-code): added GN-71 (Marco): longer Telegram task reports with summary, goals met, changes, map changes, next steps and a link.
