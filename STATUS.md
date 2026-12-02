---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: Pending chat approvals in "Needs attention"
updated: 2026-12-02
updated_by: gemini
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-02: GN-82: connection status dot (`role="status"`) in the sidebar and phone top bar, amber/red on failed fetches or streams with "Last data …" and immediate retry on `visibilitychange` ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02: GN-86: "Continue" on a task whose PR is still open starts the worktree from the PR's head; the new PR still targets the base ([docs](docs/task-details.md#continue-on-a-task-whose-pr-is-still-open-gn-86-2026-12-02)).
- 2026-12-02: GN-98: tests no longer read the owner's real Codex quota from `~/.codex`; a low Codex window stopped the Codex goal-loop test ([docs](docs/self-update.md#the-owners-real-codex-quota-gn-98-2026-12-02)).
- 2026-12-02: GN-76: auto-merge resolves conflicts that are only STATUS.md and its archives (main's file + the task's own lines, clashing new IDs renumbered, compacted) and merges ([docs](docs/auto-merge.md#conflicts-that-are-only-statusmd-gn-76-2026-12-02)).
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Ideas from Orca and T3 Code (OR)
- [x] [GN-82] 2026-12-02 Show when the phone has lost Huo (after: GN-81)
- [ ] [GN-83] Pending chat approvals in "Needs attention"
  List pending chat approvals that the server can verify in "Needs attention" on `/`, showing agent, waiting time and link to the thread; re-check on open and answer ("Already answered" / "Expired") (#3 in `docs/orca-t3code-review.md`). Verify: tests for listed, answered and expired approvals.
  Recommended: claude-code, opus, high
- [ ] [GN-84] Read-only patch view on a task with a PR
  Per-file on demand, one column, tied to the shown commit, size limit (#4). Verify: fake PR, 360 px.
  Recommended: claude-code, opus, high
- [ ] [GN-88] Accessibility of script-built menus and dialogs: keyboard, focus, 44 px targets (#8)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-90] Section title and Project › Task in the phone's top bar (#10)
  Recommended: claude-code, sonnet, low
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
  overlapping writes). Show it on the objective page with what to check, and let Marco record succeeded/failed/cancelled.
  Verify: bridge + page tests with a fake interrupted run.
  Recommended: claude-code, opus, high
### Machines and alerts (MA)
- [ ] [GN-75] (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Tailscale address (`tailscale serve status`) in `.env`, restart, then **Send test notification** with Detailed on.

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-12-02 (gemini): GN-82: `static/live.js` drives the sidebar and phone top-bar connection dot across all pages by observing same-origin `fetch`/`EventSource` plus `/healthz` on wake/idle, avoiding a permanent heartbeat stream per tab ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02 (claude-code): GN-86: a follow-up of an open PR starts from its branch (`Task.start_from`, checked live on form, submit and run) and opens its own PR against the base ([docs](docs/task-details.md#continue-on-a-task-whose-pr-is-still-open-gn-86-2026-12-02)).
- 2026-12-02 (claude-code): GN-76: on STATUS.md-only conflicts the base branch's file wins and the task's own lines are re-applied (`baton/status_merge.py`); any other conflicting file still leaves the PR open ([docs](docs/auto-merge.md#conflicts-that-are-only-statusmd-gn-76-2026-12-02)).
- 2026-12-02 (gemini): GN-85: `Hub.pull_state` reads PR state on demand over REST (no background watcher, no cache, zero calls once merged); manual merges flip `task.merged` and clear cached open PRs ([docs](docs/task-details.md#live-pr-state-on-open-gn-85-2026-12-02)).
- 2026-12-02 (gemini): GN-87: shared `.empty-state` (plus `.is-compact`) with real next-step actions across Tasks, Projects, Chat, Town Hall and Quotas; `/chat` offers switches only to backends that can open ([docs](docs/design.md#empty-states-with-a-next-step-gn-87-2026-12-02)).
- 2026-12-02 (claude-code): GN-81: pages update by re-fetching themselves and swapping `data-live` parts (no JSON endpoint, no library); other pages keep the 300 s reload until they opt in ([docs](docs/live-updates.md)).
- 2026-12-02 (claude-code): GN-91: work outside the queue holds updates through `Runner.add_update_guard()` and starts through `queue_admission()`; Town Hall is the first user ([docs](docs/townhall.md#updates-and-restarts-wait-for-sessions-gn-91-2026-12-02)).
- 2026-12-02 (claude-code): GN-97: a follow-up of a map task inherits its map link only while the item is still open there; otherwise it runs unbound and the form says so ([docs](docs/map-upkeep.md#continue-on-a-map-task-gn-97)).
- 2026-12-02 (claude-code): HU-08: colleagues answer from the sandbox on an empty folder; quota floor 25 %, 1 %/turn; managed jobs never publish ([docs](docs/orchestration-bridge.md#containment-evidence-review-and-quota-hu-08)).

## Log
- 2026-12-02 (gemini): GN-82: connection dot (`role="status"`) in `base.html`, tokenised styles in `style.css`, EN/ES strings in `i18n.py`, fetch/EventSource/`/healthz`/`visibilitychange` tracking in `live.js`; unit + real server-drop browser tests in `tests/test_live_updates*.py`.
- 2026-12-02 (claude-code): GN-86: `followup_start` in `routes/tasks.py`, `Runner._start_ref`, `start_from` column, prompt and review notes, EN/ES form notices; 7 tests in `tests/test_followup_pr.py` with a real git origin.
- 2026-12-02 (claude-code): GN-98: autouse fixture in `tests/conftest.py` hides the host's Codex home from `quotas.codex_windows`/`ping`; regression test in `tests/test_chat_goal.py`; cause in `docs/self-update.md`.
- 2026-12-02 (claude-code): GN-76: `status_merge.merge_status` + `review_merge.sync_with_base` (before the tests and on a 405, up to 3 rounds), `GitHubError.status`; 11 tests in `tests/test_status_merge.py` with fake repos; replayed GN-71/GN-50.
- 2026-12-02 (gemini): GN-85: `Hub.pull_state` + `parse_pr_url` + shared `_classify_checks`, `.pr-state` strip on `/tasks/{id}` (bilingual EN/ES), manual-merge persistence; 15 tests in `tests/test_pr_state.py`.
- 2026-12-02 (gemini): GN-89: added localized `shortcuts` (`/tasks/new`, `/chat`, `/quotas`) to `/manifest.webmanifest` in `baton/routes/api.py` and `baton/i18n.py`; expanded PWA manifest test in `tests/test_design.py`.
- 2026-12-02 (gemini): GN-92: exposed `turn_timeout_seconds` (10–600 s, default 120 s) on Town Hall session and schedule forms, wired to `SessionConfig`/`ScheduleSpec`; added form, clamping, schedule and engine tests in `tests/test_townhall.py`.
