# HF-31 | Task history and queue

[Client PR #28](https://github.com/Marcobm1/huo-client/pull/28) builds on
[#27](https://github.com/Marcobm1/huo-client/pull/27). The
[pilot workflow](../../.github/workflows/hf04.yml) and
[package verifier](../../tests/hf22_package.py) pin
`df2928b0daab6ff7ef6496ff927d0a31e3633814`. The fork stack stays open.

## Try it

1. Open Tasks in the portable pilot. History starts with 381 synthetic
   records. Search by title, number, project or model. Search ignores case
   and accents. Combine a project with a status and page through 10, 20
   or 50 rows at a time.
2. Select the second row, a failure. Compare Output and the check report
   under Artifacts. In Replay, play, pause or move through the recorded
   steps. Nothing runs. Escape returns focus to the row. The first history
   item also links to the existing sample conversation and change review.
3. Choose Retry task, then cancel or confirm. A confirmed retry links back
   to the original and keeps its project, model and reasoning. The original
   now links to the single retry. Opening a task URL cannot start a retry.
4. Queue starts with 13 rows. Drag the handle on desktop, use the arrows,
   or focus a title and press Alt + Up or Down. Clear filters first so the
   destination always describes a position in the complete queue.
5. The toolbar model is the default for new tasks in this tab. Choose New
   task, enter a title, optionally add instructions, and select a project and
   model. Confirm to append one row. The example allows up to 53 queued rows.
   Reloading the portable file resets it.

## Source and layout

The fork's [preparation step](https://github.com/Marcobm1/huo-client/blob/df2928b0daab6ff7ef6496ff927d0a31e3633814/huo/prepareTasks.mjs)
extracts four pieces from the pinned MIT source. The build verifies input
hashes in `huo/upstream.json` before extraction.

- [IssuesPage](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/issue/IssuesPage.tsx)
  supplies the radio filter. A single choice closes the menu so it cannot
  intercept the next tap.
- [WorkflowRunFeed](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/workflows/WorkflowRunFeed.tsx)
  supplies the inspector article, title and metadata styles.
- [ThreadDetailsTasks](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ThreadDetailsTasks.tsx)
  supplies the step list. Playback moves a cursor over sample events.
- [threadWorkflows](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/client-runtime/src/state/threadWorkflows.ts)
  supplies the adjacent move anchors. The client removes the moving row
  before converting the anchor to a final position.

Huo supplies the task records, queue contract, bilingual labels, grid and
inspector behavior. Desktop headers and rows share a grid that fills the
available pane. The inspector reserves space only when open. Narrow panes
switch to a single view. Phone rows wrap the title and use fixed starting
positions for the project, model and controls.

## Scope and recovery

The [test app](../../tests/hf22_server.py) only serves
[the queue](../../tests/hf31_fixture.py) with `rehearsal(..., tasks=True)`.
One instance holds one in-memory queue. Two tabs signed into that instance
can see each other's changes. Each POST verifies the session, origin,
CSRF token with `ctx.check_post`, client digest and server build. The server
accepts a bounded schema and checks the current revision under a lock.
A revision can be spent once. A failed history ID can be retried once.

A broadcast asks other tabs to refresh. It carries no task, draft or action.
A stale write triggers a read. If a create reply is lost, the dialog can
offer to open a matching new row. The client never resends a write on its
own. Without the opt-in marker the workspace retains its read-only projection.
No real task, agent, provider session, scheduler or worktree is involved.

## Verification

- TypeScript and portable builds passed with 286 Node tests, 182 pinned
  source files and 53 package notices. Compared with HF-30, the portable
  file grew by 39,863 bytes, or 12,004 bytes after gzip in these builds.
- The general suite passed 4,880 cases with 703 skipped. All 565 pilot
  cases selected by the workflow passed against the pinned client.
  Manual measurement stays separate. Ruff and the STATUS check passed.
- The [31 contract cases](../../tests/test_hf31_contract.py) cover malformed
  drafts, origin, token, session and build checks, queue limits, concurrent
  writes and isolation across rehearsal instances.
- [Browser coverage](../../tests/hf31_browser.py) includes Spanish layout,
  paging and filters, keyboard and drag moves, touch controls, reports,
  replay, lost replies and one confirmed retry shared by two tabs.
- The local 39-image gallery includes HF-30 and HF-31 at 390 and 1440 px in
  light and dark, plus 320, 820 and 1920 px with XL text and forced colors.
  Checked image decoding, navigation, zoom and the link to the portable app.

Real execution, native-device tests and final visual approval remain open.
HF-32 covers helpers and notes.
