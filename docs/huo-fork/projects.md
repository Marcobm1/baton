# HF-29 | Projects and task maps

[Client PR #26](https://github.com/Marcobm1/huo-client/pull/26) builds on #25.
Both repositories use `codex/hf29-projects`. The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin client
`f9fda63ea66dfc74674c753ea85924da1e9dcb6b`. Keep the fork stack open. The
classic project routes, updater and installed apps stay in place.

## Try it

1. Open Projects with Alt + P outside the editor. Search, pin Beacon and
   switch between recency and alphabetical order. Only projects appear
   on the home page. Each row leads to its conversations.
2. Open Atlas. Follow the next step into the graph. The selected step's
   inspector shows its prerequisites and the tasks it unblocks. On narrow
   screens, tap a step to open the inspector in a sheet. Escape returns
   to the step. The list groups tasks and can filter by readiness.
3. Inspect RL-01, which depends on WS-03 and WS-04. Complete WS-03.
   The owner still needs to review WS-04. Mark it done manually. Reopen
   it to see the dependency block RL-01 again. Edit the graph or add
   a task from its group in the list. An edge back to a dependent step
   is rejected. Open STATUS.md to check the plan and inspect the text.
4. For a fresh draft, review WS-03 before marking it complete. Copy
   the draft, or open it in the empty Atlas conversation. The latter
   requires an explicit click. It keeps checked and unchecked subtasks,
   refuses to replace existing work and never submits a message.
   Owner actions and blocked tasks have no draft action.
5. In Repository, choose a model, effort and starting folder. Create
   a generated example, rotate it and try cancelling deletion. Switch to
   Beacon. It has separate defaults and its own key inventory. In a
   signed-in rehearsal, try editing the same revision from two tabs.
   The second writer must reload before making another change.

## What runs where

The fork imports the table and adapts ProjectPinButton from the pinned
upstream source at `d43d9ad183ea79ce10ec74cb86e14270cdf854f7`.
The [adapter](https://github.com/Marcobm1/huo-client/blob/f9fda63ea66dfc74674c753ea85924da1e9dcb6b/huo/prepareProjects.mjs)
keeps the pin toggle keyboard-accessible without loading the upstream
shortcut service. Existing navigation, project monograms, settings groups,
ThreadDetailsCard, ThreadDetailsSection and RightPanelSheet provide the shell.

The [exporter](../../tests/hf04_export.py) parses two [invented STATUS files](../../tests/hf29_status.py)
with [Huo's task map parser](../../baton/task_map.py). The graph uses
prerequisite levels, orders siblings near their parents and remeasures
connections when labels wrap. The list, notes, STATUS view and overview
read the same tab-local plan. Checks cover duplicate, missing and circular
dependencies. The STATUS preview is a projection of that plan. It does
not edit files or run the complete repository preflight.

The classic `/p/sample/atlas?tab=map` route and its Beacon equivalent
round-trip through local fragments. Project actions lead to the matching
chat, task, Git view or pull request when that destination is present.
Only Atlas and Beacon have fixture plans. The other sample folders keep
their existing conversation lists. A project name alone cannot bind a
different chat to a repository.

The offline file keeps settings and key metadata in memory. It never
generates key values. In the [signed-in rehearsal](../../tests/hf22_server.py)
only `projects=True` enables [the project endpoint](../../tests/hf29_fixture.py).
Every request, including a read, requires the current session, package,
server build, same origin and `ctx.check_post`. The server validates exact
fields and refuses stale revisions. Only demo models and folder choices are
allowed. It applies `projects.start` and checks for increases in permission.

The settings panel passes only defaults to the workspace. A newly opened
empty Atlas draft uses the chosen model and effort after settings load.
Existing chats keep their choices. The starting folder is shown when
reviewing a task. No worktree or command is launched by these controls.

The example key lifecycle uses ProjectSecrets with an in-memory sealer.
Only a random handle reaches the disposable database. Values never enter
the browser. The independent runner has no access to the sealer. The
client accepts three known example names and positive version numbers.
The controls have no value input or reveal action. Keep real key management
and provider sign-in in their existing flows.

## Verification

- TypeScript, 252 Node tests, 175 pinned inputs and 53 package notices.
  Re-exported assets matched the pinned client. The portable HTML grew
  by 47,853 bytes from HF-28, or 13,572 bytes after gzip in these builds.
- General Python suite passed 4,828 tests with 703 skipped. Ruff and the
  project status check passed. All 492 pilot tests passed against the
  pinned package.
- [Ten contract tests](../../tests/test_hf29_contract.py) cover login,
  package rollback, strict payloads, conflicting revisions and isolation
  across responses, chat, logs, storage and projects.
- [Thirteen browser cases](../../tests/hf29_browser.py) cover keyboard
  and touch, two tabs, project switching, deep links, graph edits and
  draft retention. Reviewed both themes at 390 and 1440 px, plus high
  contrast and XL text at 320, 820 and 1920 px. Fixed a three-pixel tab
  overflow and aligned imported checkboxes with their labels.
- A private gallery covers twelve views in both themes and sizes. Its
  48 captures, keyboard navigation and zoom were checked at three widths.
  No screenshots, package binaries or local paths are committed.

Live repository discovery, editing real STATUS files, running tasks,
physical-device checks and final visual approval remain outside this
rehearsal. HF-30 follows with the inbox and notification paths.
