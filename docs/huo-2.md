# Huo 2.0 | Workspace and navigation

[Current handoff and checks](huo-2-handoff.md)

Owner request, 2026-12-21. Keep the existing FastAPI app, routes, permissions
and execution engines. Use the thread-first workflow in [T3 Code](https://t3.codes/docs/thread-sidebar)
as a reference. STATUS.md owns the active queue. Promote the next small item
there when ready. Work in parallel with [AO](agents-plan.md) without duplicating
agent features or changing the order of its live checks.

## Interaction rules

- Give each screen one main job. Start with the conversation, its target, the
  active model, permissions and Send. Keep warnings, pending decisions, Stop
  and active goals visible. Put infrequent settings one action away.
- At most one optional inspector at a time. Open on demand, restore focus on
  close and use a full sheet on narrow screens. Never cover the composer with
  a permanent dashboard. Show counts only when the user can act on them.
- Use existing theme tokens and drawn icons. Keep Spanish and English labels.
  Preserve deep links, drafts, scroll position and Back. Do not mix project
  data or silently carry permissions or private notes into another session.
- Ship one reversible change per PR. Capture the old and new states with
  fake data in Papel and Noche, desktop and phone. Check keyboard navigation,
  touch targets, contrast, long names, empty states and reconnects.
  Compare time to first interaction and requests against the same fixture.
  Revert the presentation change independently if it blocks normal work.

## Delivery sequence

### HX-01 | Quiet chat (first slice)

- [x] Collapse prompt ideas and advanced composer controls. Keep the common
  path visible, including the folder and permission mode. Preserve the same
  inputs, event handlers, history and agent sessions.
- [x] Cover opening, choosing a suggestion, preserving a draft and closing
  by keyboard at desktop and phone widths.
- [x] Review the preview before switching navigation.
- [ ] Check real long model
  names, the mobile keyboard, active goals and offline recovery on device.

### HX-02 | Four spaces

- [x] Replace the flat global menu with a compact switcher. Workspace groups
  Chat, Tasks and Team. Projects keeps the map and backlog. Learn stays
  independent and optional. System groups quotas, models, machines, ranking,
  and recurring jobs. Give each space its own local navigation.
- [x] Keep direct URLs, the current chat sidebar and global search. Preserve
  the current landing page until the new switcher has been checked.
- [ ] Offer
  Workspace as the default later with a saved choice and a return path.
- Verify every existing destination is reachable with keyboard and touch,
  including when Learn is disabled. Switching from an unsent draft and back
  must restore it to the correct thread.

The workspace and system menus share one open slot. The current section
opens automatically, and a dot marks a collapsed group with pending action.
On phones the three frequent destinations stay on the tab bar and More
contains the rest. The grid button in Chat and Learn opens the same list
without a second sidebar. Reading mode keeps its existing back control.
The existing button on Tasks still links to recurring jobs.

Browser regression: run tests/test_spaces_browser.py with BATON_VISUAL_SMOKE=1.
Use fake Codex and the bundled course, with and without Learn enabled. Exercise
keyboard focus, the current section, a draft round trip and narrow widths.

### HX-03 | Threads and attention

- [x] Group loaded history by folder with search, an unassigned group,
  recent previews and a date view. Keep the original thread store.
- [x] HX-10: pinning and archiving with undo. Search and the Archived view
  find archived threads without loading their messages.
- [x] HX-11: older conversations past the first 60, with a true count of
  what is left (done with HX-10).
- [x] HX-14: states in words, and what waits for him first (done with HX-10).
  See [how it works](huo-2-handoff.md#hx-10-hx-11-hx-14--the-list-of-conversations).
- [x] HX-12: one inbox for approvals, questions, failures and completed reviews.
  Deduplicate by source and event ID. Resolve the same request on Telegram
  and the web once. Show a short reason and a direct link.
- Verify two projects with identical titles, 100 threads, a lost connection
  and an approval already answered on another device.

### HX-04 | One conversation through delivery

- [x] Link thread, task, objective and run IDs without merging their stores.
  Start from the existing from_thread flow. Render plan, execution, team
  and debate as explicit actions, with a scope review before dispatch.
- [x] Keep a compact timeline. Open plan, worker graph, changes, files,
  checks or logs in a single inspector. Start with read-only output.
  Interactive terminal access requires a separate permissions design.
- Verify a retry keeps the original evidence, switching tabs never starts
  a job, and reopening an old task restores its originating conversation.

### HX-05 | Team controls

- [x] Reuse AO plans, worker requests, checks and replanning. Add saved
  teams, a dependency view, side questions and an explicit mandate edit.
  Preserve the director's authority boundaries and independent reviews.
- [x] Preview time, concurrency, retries and available usage estimates.
  Offer a reviewed handoff packet on quota exhaustion. Never infer an
  exact subscription balance from token totals.
- Verify changing workers needs explicit context selection, an unavailable
  provider cannot start a job and a paused run cannot double-dispatch.

### HX-06 | Context and comparison

- [x] Inspect Huo-supplied context with source, scope and exclusions.
  Add reusable profiles and project memories with approval and provenance.
  STATUS.md remains authoritative. Never claim access to hidden provider prompts.
- [x] Fork at a message, compare answers blind and continue one branch.
  Reuse AO-15 judging where applicable. Independent reviewers must receive
  only the selected evidence, with separate session IDs.
- Verify excluded notes never reach a fake provider and sibling drafts,
  verdicts and grants remain isolated.

### HX-07 | Supervision

- [x] Replay recorded events and link each finding to its evidence.
  Add an optional independent observer using AO journals and WS signals.
  Show uncertainty and keep unvalidated findings advisory.
- Verify a recorded run replays without calling tools, sending messages
  or starting a model. Redact secrets and keep raw logs private.

### HX-08 | Other spaces and performance

- [x] Projects: board, list, map, milestones and duplicate suggestions over
  the same task IDs. Learn: contextual notes, review queue and links to
  projects. System: usage forecasts, provider health and integrations.
  Left out: links from Learn to projects. They need a field in the topics of
  the learning repository, and no topic would have it yet (Marco decides).
- [x] Measure long threads before virtualization, defer unused modules and
  test reconnects. Evaluate a desktop shell only after measuring the web app.
- Verify changing views preserves filters and task IDs, Learn can be off,
  and hidden panels do not poll. Report before/after timings with the fixture.

## Review checklist

Use the repository checks in AGENTS.md plus BATON_VISUAL_SMOKE=1 with the
chat layout, settings, accessibility and chat browser suites. Compare 360,
390 and 1280 px. Record failures separately from unavailable infrastructure.
Only mark an implementation complete when the linked PR contains its checks.



### HX-09 | Reviewed handoff between agents

- [x] Editable draft with pinned or picked messages only (HX-09a).
- [x] Facts read from Git, choice of agent, preview of the exact text and one
  confirmed new chat (HX-09b). See [how it works](huo-2-handoff.md#hx-09--reviewed-handoff).

## What is left, in order (2026-12-21)

Checked against the code of `main` at `ad99de2` and against T3 Code at `4c102a8b`. Each line
is one pull request; struck out is done. The first unfinished ones go to STATUS.md as its size allows.

| ID | What | Why it comes here |
| --- | --- | --- |
| ~~HX-10~~ | Pin and archive conversations, with Undo; one actions menu per row in both views | Delete is the only way to clear the list, and on a phone every row carries three 44 px buttons |
| ~~HX-13~~ | A phone composer of one row at rest, model and effort in one control, actions of older answers out of the way | The composer takes a quarter of a phone's screen before a word is typed |
| ~~HX-14~~ | The row says "Working" or "Needs you" in words, those chats come first, a failure he opened stops shouting, the list refreshes when he comes back | Today the state is an 8 px dot with a tooltip a finger cannot open |
| ~~HX-12~~ | Chat approvals in Needs you, and a mark on the closed sidebar | `/api/needs` knows tasks and worker requests, not chats |
| ~~HX-11~~ | Older conversations past the first 60, and counts that are true | `list_threads` has a limit and no next page |
| ~~HX-15~~ | A new chat says where it will run, and lets him change it there | On a phone the folder is hidden until he opens a control |
| ~~HX-16~~ | Long chats: no redraw of what did not change | Three ideas of #346 never reached main |
| HX-04 to HX-08 | As described above | Larger; each needs its own slices first |

Built already, though the sections above ask for it: fork at a message (HX-06, GN-164),
a board of a project's tasks (HX-08, the map) and the review queue of Learn (HX-08).

The terminal, the web view, going back and the "/" menu, left out in
[the fourth pass](t3code-review-4.md#left-out), are in since Marco's decision of 2026-12-21:
HX-20 to HX-25 in [the workbench](workbench.md). They go before HX-04 to HX-08. Custom themes
and device pairing stay out.
