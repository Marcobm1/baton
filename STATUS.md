---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: Accessible script-built menus and dialogs (keyboard, focus, 44 px targets)
updated: 2026-12-02
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-02: HU-09: folder publication is all or nothing (journal, undo on error and restart); deletion evidence needs a readable folder or commit ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).
- 2026-12-02: GN-82: connection dot (`role="status"`) in the sidebar and phone top bar turns amber/red when fetches, streams or `/healthz` fail, says "Last data X min ago" and retries on `visibilitychange`/`online` ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02: GN-83: chat approvals waiting for the owner show first in "Needs attention" (agent, waiting time, link), re-checked on open and on answer ([docs](docs/agents-chat.md#approvals-in-needs-attention-gn-83-2026-12-02)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-88] Accessible script-built menus and dialogs (keyboard, focus, 44 px targets)
  Menus and dialogs built by scripts (task queue row menus, chat menus, theme/sidebar toggles, the artifact
  lightbox): `aria-expanded` on toggles, Escape closes and focus returns to the opener, states not by colour
  alone, 44 px touch targets on phones (#8 in `docs/orca-t3code-review.md`). Verify: a Playwright keyboard-only
  walk of those controls at 1280 and 360 px, plus a 44 px size check like `tests/test_pr_patch.py`'s.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-93] (Marco) Add `Analisis=C:\IA\pruebas-opencode\analisis-orca-t3code` to BATON_WORK_FOLDERS, restart
- [ ] [GN-95] (Marco) With Claude, run the four-agent read-only orchestration review (after: GN-93, GN-92)

### Tasks, agents and providers (AG)
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Re-read them on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)). If unchanged, turn off (do not
  remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the quota poll, behind one
  setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, claude-opus-5-5, high
- [ ] [GN-77] Flaky on Windows: after an approval times out, the goal sometimes sends one more turn
  `test_an_unanswered_approval_low_quota_or_a_closed_chat_stop_it` failed on windows-latest (PR #164): `automatic` was [(1, 5)].
  Find the race between the timeout and the goal's next-turn decision; fix the code if it is real, not only the test.
  Verify: the test passes 50 runs in a row on Windows.
  Recommended: codex, gpt-6.2-sol, high
- [ ] [GN-94] Say at once when an orchestration work folder can't be mounted (hard links)
  Check when the objective is created, name the files ([#13](docs/orca-t3code-review.md)). Verify: tests.
  Recommended: claude-code, sonnet, medium
- [ ] [GN-96] Let the owner settle an "unresolved" Huo attempt
  HU-06 leaves a run cut by a restart that may have pushed or written in a work folder as `unresolved` (no outcome, blocks
  overlapping writes); since HU-09 also a publication whose undo failed (journal in `<data>/publications/`, reason names the files). Show it on the objective page with what to check, and let Marco record succeeded/failed/cancelled.
  Verify: bridge + page tests with a fake interrupted run.
  Recommended: claude-code, opus, high
### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-02 (claude-code): HU-09: a cut publication is undone, never rolled forward; only a fully restored folder settles `failed`, else `unresolved` ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).
- 2026-12-02 (claude-code): GN-84: patches come from GitHub's compare API (`base...sha`) as escaped HTML fragments loaded on open, pinned to the SHA the page showed; the last 4 commits' files stay in memory ([docs](docs/task-details.md#read-only-patch-view-gn-84-2026-12-02)).
- 2026-12-02 (claude-code): GN-96: an owner "succeeded" on an interrupted attempt skips the evidence review; the `owner` verdict is read from the host record ([docs](docs/orchestration-bridge.md#settling-an-interrupted-attempt-gn-96-2026-12-02)).
- 2026-12-02 (gemini): GN-94: check work-folder hard links on objective creation (not `GET /townhall`) and re-render `/townhall` with HTTP 400 naming the files; Check 3–5 remain ([docs](docs/orchestration-bridge.md#early-work-folder-hard-link-check-gn-94-2026-12-02)).
- 2026-12-02 (claude-code): GN-82: `static/live.js` wraps same-origin `fetch`/`EventSource` and probes `/healthz` (30 s idle, 10 s degraded, at once on return) instead of a heartbeat stream per tab ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02 (claude-code): GN-83: inbox lists only approvals of open chats (in memory); links go through `/approvals/<chat>/<id>`, which re-checks; a second answer gets 409 "Already answered" or 404 "Expired" ([docs](docs/agents-chat.md#approvals-in-needs-attention-gn-83-2026-12-02)).
- 2026-12-02 (claude-code): GN-86: a follow-up of an open PR starts from its branch (`Task.start_from`, checked live on form, submit and run) and opens its own PR against the base ([docs](docs/task-details.md#continue-on-a-task-whose-pr-is-still-open-gn-86-2026-12-02)).
- 2026-12-02 (claude-code): GN-76: on STATUS.md-only conflicts the base branch's file wins and the task's own lines are re-applied (`baton/status_merge.py`); any other conflicting file still leaves the PR open ([docs](docs/auto-merge.md#conflicts-that-are-only-statusmd-gn-76-2026-12-02)).

## Log
- 2026-12-02 (claude-code): HU-09: `attempt_workspace.Publication`, `bridge._recover_publications`/`mark_unresolved`, `HostEvidenceReader._absent`; 13 tests in `tests/test_hu09_publication.py`.
- 2026-12-02 (claude-code): GN-82: finished Gemini's WIP (stopped by a 404): merged with GN-90's phone top bar, `conn_status` macro, `live.js` tracking, EN/ES strings; unit + real server-drop browser tests at 1280/360 px.
- 2026-12-02 (claude-code): GN-83: `baton/chat_approvals.py` (pending + state), `Permission.created`, `AgentChats.open_chats`, `/approvals/...` redirect, `approval=` notice on /chat, 409 on a second answer; 4 tests in `tests/test_chat_approvals.py`.
- 2026-12-02 (gemini): GN-90: `.mobile-loc` section title in `base.html`/`style.css` + `mobile_loc` breadcrumbs (`Project › Task`, `Projects › Name`, etc.) across detail templates; EN/ES tests in `tests/test_design.py`.
- 2026-12-02 (claude-code): GN-86: `followup_start` in `routes/tasks.py`, `Runner._start_ref`, `start_from` column, prompt and review notes, EN/ES form notices; 7 tests in `tests/test_followup_pr.py` with a real git origin.
- 2026-12-02 (claude-code): GN-98: autouse fixture in `tests/conftest.py` hides the host's Codex home from `quotas.codex_windows`/`ping`; regression test in `tests/test_chat_goal.py`; cause in `docs/self-update.md`.
