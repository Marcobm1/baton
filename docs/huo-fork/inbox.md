# HF-30 | Inbox and notifications

[Client PR #27](https://github.com/Marcobm1/huo-client/pull/27)
builds on [#26](https://github.com/Marcobm1/huo-client/pull/26).
The [pilot workflow](../../.github/workflows/hf04.yml) and
[package verifier](../../tests/hf22_package.py) pin
`39854c5aabdec87afb1e0198092f101adce298b6`. The fork stack stays open.
This is an isolated rehearsal with invented Atlas activity. The normal
[inbox](../inbox.md), Telegram, voice and updater keep their existing routes.

## Try it

1. Open Inbox from the Huo menu, the sidebar counter, quick switch or
   Alt + I outside an editor. The counter shows unread items that are due.
   Priority includes pending decisions even after you mark everything read.
2. Use / to filter. Move with arrows, J and K, Home or End. Enter opens
   the selection and marks it read. On a narrow screen, Escape or Back to
   inbox returns to the list. A preview or a direct link alone never submits
   an answer. Open the task or a conversation and check the draft after returning.
3. Inspect the complete sample command. Allow once and Deny record only
   a simulated answer. Questions offer two layouts. Accepting a helper idea
   records the decision without starting a task. Dismiss and Undo reopen it.
   The question and proposal can be snoozed for an hour or returned early.
   A permission cannot be snoozed.
4. Use the bell with a plus to simulate one incoming reply. Follow its alert
   to the item, then open the conversation. The portable example keeps its
   state in this tab until reload. To test coordination, open two tabs of the
   same signed-in test server with `rehearsal(..., inbox=True)`.

## Source and delivery

The fork's `prepareInbox.mjs` checks the three upstream inputs pinned in
`huo/upstream.json` before extracting code. The workflow list, row selection,
preview heading, reading keys and footer come from
[WorkflowInbox](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/workflows/WorkflowInbox.tsx).
The queue uses the original next and step functions. The notification gate
comes from `ThreadNotificationCoordinator.logic.ts`. Workflow atoms, host
APIs and native notifications stay outside the bundle. Six initial rows
use the compact list and detail panes, with a seventh for a new reply.
The list takes 42% up to 620 px. A workspace narrower than 760 px shows
one pane at a time. Narrow titles wrap and coarse inputs have larger targets.

The [optional test adapter](../../tests/hf30_fixture.py) has one POST path.
It checks the package, build, origin, session and CSRF token even for reads.
The server owns the clock and the current revision. Writes compare that
revision under a lock. A conflict refreshes the snapshot and never replays
a decision. Action names and item identifiers are closed sets. Titles,
URLs, commands and approval data cannot be supplied by a link or the API.
All decisions live in memory in one disposable test app.

A message on a build-specific channel asks other tabs to read again. It
carries no request, URL, text, access key or state. Focus and visibility
changes also refresh the view. A visible tab periodically refreshes if the
channel is unavailable. Snooze expiry schedules a read against server time.
When both tabs are hidden the reply stays available. A visible tab must win
a server claim before showing an in-app alert. Marking it unread again never
renews the claim. This gives at most one alert. A tab that closes immediately
after winning may miss the banner, but the reply remains in the list.

## Verification

- TypeScript build, 267 Node tests, 178 pinned source files and 53 package
  notices. Compared with HF-29, the portable build grew by 32,034 bytes,
  or 8,249 bytes after gzip in these builds.
- General Python suite passed 4,849 tests with 703 skipped. All 525 pilot
  cases selected by the workflow passed against the pinned client. The
  separate manual measurement was excluded. Ruff and STATUS passed.
- [21 contract cases](../../tests/test_hf30_contract.py) include concurrent
  answers and claims, session loss, malformed payloads, stale revisions,
  snooze deadlines and isolation between rehearsals.
- [12 browser cases](../../tests/hf30_browser.py) cover two tabs, hidden and
  visible delivery, hostile links, touch, keyboard, search and an unsent draft.
  Reviewed both themes at 390 and 1440 px, plus XL text and high contrast at
  320, 820 and 1920 px. Fixed a crowded sidebar control and an alert covering
  the footer. The local gallery includes 67 screenshots. Checked image decoding,
  layout, navigation, zoom and opening the example at 390 and 1440 px.
  Also checked both Huo palettes at 320, 390, 820 and 1440 px with XL text
  and increased contrast. The sidebar, reader and controls fit at every width.

No real agent, push relay, provider account, OS permission or native app
is required. Real delivery, cross-device continuity and visual approval
remain outside this pilot. HF-31 covers tasks and the queue.
