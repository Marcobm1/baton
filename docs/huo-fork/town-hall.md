# HF-33 | Town Hall, schedules and teams

[Client PR #30](https://github.com/Marcobm1/huo-client/pull/30) builds on
[#29](https://github.com/Marcobm1/huo-client/pull/29). The
[pilot workflow](../../.github/workflows/hf04.yml) and
[package verifier](../../tests/hf22_package.py) pin
`57f162762b1343f4ceb853eff5d856f675c9576d`. The fork stack remains open.

## Try it

1. Open Town Hall in the Huo menu or quick switch. Search for text from a
   turn, a project or a model. Search ignores accents and case. Combine
   the type, status, project and model filters. Enter opens the first
   match. Escape in search clears the filters. On a narrow screen, Escape
   from the reader returns to the selected row.
2. Follow the small-screen discussion from Inbox. It has a recommendation
   and six turns, including two objections. Compare it with the stopped
   offline guide discussion and the failed inspector synthesis. Both
   retain the available turns. Neither has a fabricated conclusion.
3. Choose New debate. It can stage only the literal `/debate ` prefix in
   an empty Atlas chat. Finish the question and choose the participants
   there. An occupied draft is preserved. The existing [chat debate
   rules](debates.md) still govern confirmation, stop and synthesis
   retry. Return to Town Hall, select the transcript or open its chat.
4. On Team, compare the keyboard access goal with the completed guide.
   Inspect the lead, plan steps and report. Check the per-tab model
   defaults. A goal is a separate example with its own progress.
5. On Schedules, enter a name and a question. Choose two to four distinct
   example models, a moderator, an interval in hours and optionally an
   active window. Switch sections before saving to check the draft.
   Save, pause, resume and choose Run now. Open the transcript. Delete
   the schedule after confirming and find the previous run in History.

## Reused components

The fork pins the MIT sources at `d43d9ad183ea79ce10ec74cb86e14270cdf854f7`
and retains the upstream notices. The [preparation step](https://github.com/Marcobm1/huo-client/blob/57f162762b1343f4ceb853eff5d856f675c9576d/huo/prepareDebateHall.mjs)
extracts the row, status dot and text layout of
[ThreadAutomationsPanel](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ThreadAutomationsPanel.tsx).
It omits the upstream RPC client and webhook controls.

- [Town Hall](https://github.com/Marcobm1/huo-client/blob/57f162762b1343f4ceb853eff5d856f675c9576d/huo/src/DebateHall.tsx)
  uses the timeline answer layout, [task filters and step list](tasks.md),
  the [proposed plan card](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ProposedPlanCard.tsx)
  and thread detail sections. The inspector moves below the transcript
  when space is limited. Narrow panes switch between list and reader.
- The [chat reader](https://github.com/Marcobm1/huo-client/blob/57f162762b1343f4ceb853eff5d856f675c9576d/huo/src/DebatePanel.tsx)
  and history share one turn renderer. The original speaker order, model
  marks and plain text survive a stop or a failed synthesis. Only explicit
  annotations in the examples receive a dissent label. Chat turns keep
  their original wording. Huo never infers agreement from a missing reply.
- A history recommendation has no action or handoff to a task, goal,
  timer, agent or file. The reader can open the original conversation.
  It never inserts the answer into a draft. The last visited version of
  each chat in the tab supplies its history. Search terms, prompts and
  chat receipts stay out of Town Hall URLs.

## Boundaries and recovery

The offline file keeps all changes in memory until reload. It has no
schedule transport. In the [signed-in test server](../../tests/hf22_server.py)
enable `schedules=True` and optionally `inbox=True`. The [fixture](../../tests/hf33_fixture.py)
checks the active build, session, origin, CSRF token and strict JSON
shape. Writes require the current revision under a lock. A stale write
refreshes the list and keeps the draft for explicit retry. Other tabs
receive only an invalidation signal. Each run captures the original
schedule data so it can still be read after deletion.

The simulation supports 12 schedules and 24 recorded runs per example.
It accepts intervals of 1 to 8,760 whole hours. It stores the active
window and has no clock, background worker, paid model or external
notification. Run now records one scripted transcript. Production
scheduling, credentials, the installed app and the updater are unchanged.

The pilot covers the current team overview, goals and plans using sample
data. Live orchestration, guest participation, timeout controls, historical
date ranges and durable history remain in the existing client. The
[team roadmap](../team-roadmap.md) stays independent. Physical-device
checks and final visual approval remain open.

## Verification on Windows

- The build, portable export and 318 Node tests passed. The portable
  file grew by 38,348 bytes over HF-32, or 10,505 bytes with gzip.
- 4,914 general tests passed with 703 skipped. All 619 pilot cases passed.
  Ruff and the STATUS check passed.
- [14 contract cases](../../tests/test_hf33_contract.py) cover opt-in,
  malformed requests, permissions, isolation, limits, concurrency,
  immutable history and the absence of real scheduling.
- [11 browser cases](../../tests/hf33_browser.py) cover search, focus,
  keyboard, filters, dissent, stopped and failed replies, draft safety,
  a shared session, stale writes and a 300-character unbroken question.
  The search handles Enter before moving focus so a mobile reader does
  not immediately activate its Back button.
- The local gallery has 53 captures including HF-32 and HF-33 at 390 and
  1440 px in both themes and three XL runs at 320, 820 and 1920 px with
  forced colors. Verified image decoding, navigation, zoom and the
  link to the portable app.

HF-34 covers recurring tasks, reminders, workflows and webhook status.
The decision about consolidating entry points remains with the owner.
