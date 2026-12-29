# HF-32 | Helpers and notes

[Client PR #29](https://github.com/Marcobm1/huo-client/pull/29) builds on
[#28](https://github.com/Marcobm1/huo-client/pull/28). The
[pilot workflow](../../.github/workflows/hf04.yml) and
[package verifier](../../tests/hf22_package.py) pin
`fa378cc347a801cda85a1dc673e4aa2cb3806c68`. The fork stack stays open.

## Try it

1. Open Helpers from the Huo menu, quick switch or Alt + H. Search by
   helper, project, model or area. Enter opens the first match. On a
   narrow screen, Escape from the section controls returns to the list
   and restores focus. Arrow keys, Home and End move between sections.
2. Select the Atlas reviewer. Dismiss its proposal, open Inbox, undo the
   dismissal and follow the link back. Both views use [one decision](inbox.md).
   Accepting records the choice in the simulation. It cannot queue a task.
3. Keep the suggested memory. In Memory, enter a note, remove it and undo
   the removal. Leave a second note unfinished. Switch to the Beacon editor
   and check that its memory and draft are empty. Return to the reviewer.
4. Enable a skill and turn on in-app reminders. Try the reminder and dismiss
   it. The switches and reminder belong to the selected helper. Alerts start
   off and the example never requests system notification permission.
5. In Shift Left, compare a sample check with a proposed correction. Keep
   the correction in that helper's memory, dismiss it or undo either choice.
   This changes only the example. It cannot install a rule, change
   preferences, run a check or write a skill file.

## Source and layout

The [preparation step](https://github.com/Marcobm1/huo-client/blob/fa378cc347a801cda85a1dc673e4aa2cb3806c68/huo/prepareHelpers.mjs)
checks source anchors against the fork's pinned files. The client keeps
the upstream notices and the Huo identity.

- [ThreadSubagentsPanel](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ThreadSubagentsPanel.tsx)
  supplies the button row, title and metadata. Huo provides the project,
  provider and model. The row opens a helper without starting an agent.
- [GuideNotes](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/pullRequest/guide/GuideNotes.tsx)
  supplies the numbered markers and list. The pilot renders notes as text.
- The [switch](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ui/switch.tsx)
  works with the existing settings group and thread details sections.
  The context inspector moves below the content as the pane narrows.
  On small screens the list and details share one slot. Large type can
  wrap section controls onto a second row.

## Isolation and recovery

The offline file keeps changes in its tab until reload. It has no helper
endpoint. In the [signed-in test server](../../tests/hf22_server.py),
enable `helpers=True` and `inbox=True` to rehearse both surfaces. The
[fixture](../../tests/hf32_fixture.py) holds two invented profiles for
the lifetime of that server. The installed app and its real helpers,
provider accounts, files and notifications stay untouched.

Each helper has a separate revision, draft, pending write and refresh
channel. Signals ask other tabs to read again and carry no note content.
A write includes the helper ID and revision. The server verifies the
session, build, origin and CSRF token before accepting a bounded request.
A lock ensures that only one write can spend a revision. On a conflict
the client refreshes, retains the draft and waits for an explicit retry.
The same refresh logic handles the task queue. The helper's Inbox proposal
continues to use the Inbox revision.

Each profile can hold 20 manual notes of up to 400 Unicode code points.
Removed notes still occupy slots so they can be restored. Suggested
memories and Shift Left choices are separate from that limit.

## Verification on Windows

- The client build, portable export and 301 Node tests passed. The portable
  file grew by 42,028 bytes over HF-31, or 11,021 bytes with gzip.
- The general suite passed 4,900 tests with 703 skipped. All 594 cases
  selected by the pilot workflow passed across runs. The first run passed
  593. The conflict test originally returned a bare 409, which correctly
  triggered the session guard. It now sends a mismatched revision to the
  rehearsal and checks the real response. It passed alone and in a group
  of 50 cases covering Helpers, Tasks and Inbox. Ruff and STATUS passed.
- The [20 contract cases](../../tests/test_hf32_contract.py) cover opt-in,
  request validation, session and origin checks, revision conflicts,
  reversibility, limits and independent helpers.
- The [nine browser cases](../../tests/hf32_browser.py) cover touch,
  keyboard, search, optional proposals, helper and Inbox navigation,
  a rejected note, two tabs and high contrast with a 400-character note.
- The local gallery contains 50 captures including the HF-31 and HF-32
  menus at 390 and 1440 px in both themes and the new panels at 320,
  820 and 1920 px with XL text. Checked decoding, navigation, zoom and
  opening the offline example. At 320 px the XL touch target used to
  extend 7 px beyond the note. Reserving its full width fixed the overflow.

Real helpers, durable storage, system delivery, physical-device checks
and final visual approval remain open. HF-33 covers debates and teams.
