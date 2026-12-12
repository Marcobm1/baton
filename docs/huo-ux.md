# Huo daily workflow

The [task map](../STATUS.md#next) owns status, dependencies and launch settings.
This document describes what to build and how to review each change. Each
numbered item can ship independently once its prerequisites are in place.

## 1. Graphite · GN-212

Keep the existing Huo mark. Use a neutral canvas, one action colour, consistent
initials, amber for attention and red for failures. Label every state in text.
The selected light and dark themes also cover the login screen, system bars and
offline fallback. Check the theme after reloading and changing the OS preference.

## 2. Chat · GN-213 to GN-215

1. **Composer.** Keep attach, model, permission mode and send/stop within reach.
   Move reasoning effort, presets, notes, folder selection and goals into a
   labelled settings sheet. Keep active restrictions, destination and elevated
   permissions visible. Reuse the existing controls and draft keys. Verify at
   320 px with the keyboard open. Escape and Android Back close the sheet first.
2. **Activity and changes.** Fold finished tools under a summary with counts.
   Show current work, failures and pending decisions directly. Group diffs by
   file, show additions and deletions, and allow copying code. Reconnect during
   a running command and check that updates do not duplicate rows or hide a
   permission prompt.
3. **Find in conversation.** Search the selected thread only. Handle accents,
   previous/next, result count and zero matches. Indicate when history is partial.
   Closing search restores the reading position. Never persist search strings.

## 3. Shared data and Home · GN-216 to GN-217

Build a read-only view over the existing project, task, quota and approval
readers. Define stable keys, source links, timestamps and freshness. Represent
unknown capacity explicitly. Keep the existing per-device seen and snooze
semantics. Deduplicate the same PR across views by repository and PR number.

Introduce Home as a separate destination. Preserve current project URLs,
bookmarks and shortcuts. Keep the phone tab count stable. Show these four
answers in order, with a short list and a link to the full view.

| Question | Source | Edge case to test |
| --- | --- | --- |
| What needs me? | Shared inbox items | Expired approval disappears without granting permission |
| What is running? | Active tasks and queue | A queued task becomes active during refresh |
| What finished? | Terminal tasks since the previous visit | First visit, two tabs and an interrupted refresh |
| What capacity remains? | Machines and provider quota windows | Stale, unavailable or incomparable readings |

Record the visit cursor per device after a successful render. A background poll
must not move the cursor. Keep the last known data labelled when offline.

## 4. Agents · GN-218 to GN-219

Combine current runs, elapsed time, availability, consumption, reset windows
and reviewed outcomes for Claude Code, Codex, Gemini, OpenCode and local models.
Link to the underlying task, quota or ranking. Separate estimates from reviewed
results. Include sample size and time window. Never add unlike quotas together.

In the task form, recommend an eligible agent using task type, availability,
quota and comparable historical reviews. Explain the top reasons and show
alternatives. With insufficient evidence, say so. A recommendation never starts
a job, raises permissions or overrides a manual selection.

## 5. Inbox · GN-220

Use GN-216 for chat approvals, questions, pending reviews, failed tasks and
machine or quota alerts. Group by urgency and then age. Open the original
decision screen. Keep read, deferred and resolved states distinct. Time-limited
approvals cannot be snoozed. Test a new failure on the same repo, a resolved PR,
a change on another tab and a snooze that expires while Home is open.

## 6. Board and command palette · GN-221 to GN-223

- **Board.** Offer list and board views with shared search and filters. Pending
  holds actionable project items without runs. Show queued, running, review
  and completed work in separate lanes. Match by linked task ID, never by title.
  A failed or cancelled run keeps its outcome and recovery link. Never count
  it as a success. Use a lane picker on phones. Test the same item before and
  after a live transition and ensure each run appears once.
- **Queue.** Initially allow reordering within Queued only. Reuse the existing
  versioned queue endpoint and dependency checks. Provide keyboard move buttons.
  On conflict, restore server order and explain the change. A drag cannot launch
  a task, approve a PR or mark work done.
- **Commands.** Ctrl/Cmd+K on desktop and a search button on phones open one
  palette. Find projects, tasks and destinations. Offer new chat and new task
  entry points. Opening a form leaves submission to the user. Test no matches,
  arrow navigation, Escape, Back, focus return and unsent drafts.

## 7. Release checks · GN-224

Exercise the complete path with fixtures in Spanish and English, light and
dark, at 320, 390, 768 and 1440 px. Include touch, keyboard and reduced motion.
Capture the same data before and after each change. Check these outcomes:

- Open a pending review from Home in at most two taps. Defer it where allowed
  and confirm Home, Inbox and badges agree after refresh.
- Find a task, inspect its changes and return to the same scroll position.
  Lose the connection mid-edit and confirm the draft survives recovery.
- Compare two agents and open a task draft without submitting. Reorder a
  queued task on a second client and confirm stale edits cannot win.
- No page-level horizontal overflow, clipped controls or colour-only states.
  Check 4.5:1 body text contrast and 44 px primary touch targets.
- Run the standard suite, opt-in browser checks, Ruff, JavaScript syntax checks
  and the status validator. Keep a working list route and existing deep links
  during rollout so a single feature can be reverted independently.

## Implementation and verification · 2026-12-12

- The existing project route remains at `/`. The sidebar and More menu link
  to `/home`, `/agents` and `/inbox`. The command palette loads titles and
  internal links on demand, without storing queries. Chat search only examines
  loaded message text. Its highlights do not replace Markdown or copy handlers.
- Home uses the last rendered foreground visit as its lower bound. The live
  region only swaps on success and the existing connection indicator reports
  outages. Only the initial render advances the device cursor. Each tab keeps
  its initial boundary until navigation. The latest five results link to history.
- The task badge counts unseen task decisions. The inbox also shows chat
  approvals, project actions and alerts. Expiring decisions cannot be deferred.
  A new failure gets its own run key. Machine alert settings stay on Machines.
- Quota windows over one hour old or past reset do not count as evidence.
  Never compare percentages between providers. The comparison uses explicit
  human ratings out of ten for similar task titles in the last 30 days.
  Require three samples each for two available agents with known capacity
  above 10% and a unique leader. Missing evidence, including local quota, is
  labelled. The form never changes the chosen radio button on this basis.
- Select Board at `/tasks?view=board`. Both views use the same history page
  and filters. Active work stays complete so reordering sees the whole queue.
  Pending excludes owner actions, unmet dependencies and mapped runs. Finished
  includes failed and cancelled outcomes with links to the run. Returning to
  `/tasks` always restores the original list.
- Run `BATON_VISUAL_SMOKE=1 pytest tests/test_daily.py tests/test_chat_browser.py
  tests/test_queue_edits_browser.py tests/test_chat_settings_browser.py`.
  The fixtures use a loopback server and no executing agents. Browser emulation
  covers narrow screens and the native dialog close request. Device-specific
  keyboard and system Back gestures still merit a physical phone check.
