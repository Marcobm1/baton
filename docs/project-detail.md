# Project detail

The project page reads the project's own STATUS.md and overlays activity for
its GitHub repository. Projects in different folders of a hub share the
repository queue and PRs. Their checklists and progress stay independent.
There is no additional task or project database.

## Writing Next items

Use one top-level checkbox per task. When finishing work on an ongoing project,
mark the completed item and put the next task first among unchecked agent items.
Set the front matter `next` to its title and indent its description underneath
the checkbox, including how to verify completion. A provisional draft is enough.

```markdown
## Next
- [ ] Export the filtered report
  Include the visible columns in their current order.
  Use the sample report to check the header and row count.
- [x] 2026-11-23 Add report filters
```

The project progress bar counts only these checkboxes. **Create next task**
opens an editable draft for the first unchecked agent item. Older files can supply
just the front matter `next`. A title without instructions gets a provisional
description. Hub drafts include the project's STATUS.md path so the agent
knows which folder to update. Submitting the form starts the usual task flow.
Keep drafts within the task form limits (200 characters for the title and
5,000 for the details).

## Owner actions

An unchecked title starting with `(Owner)` (configurable via `BATON_OWNER_TAG`)
belongs in **Your turn**. It counts
toward progress. Only an agent task can become a launch draft. **Done** posts
the selected Markdown line and the Git blob ID of the displayed STATUS.md
with the form's CSRF token. Baton verifies that line is still an open owner
action and sends the file to GitHub with the expected blob ID. A stale form
cannot overwrite a newer version, even for repeated titles or a hub subproject.

## Reading the history

Done combines checked items, entries under `## Done recently` and terminal
Baton tasks, including failures and cancellations labelled with their outcome. A cloud task with a recorded
agent summary also appears here. Each source keeps its own entry because a
task title is not a reliable identifier. Prefix a checked title with an ISO
completion date to place it chronologically. Entries with no recorded date
follow dated entries in source order. Ten entries are initially visible.

**Continue** on a finished task opens New task by record ID. The editable
draft includes the original instructions, report, PR when recorded and room
for a reply. Baton reuses the original execution settings when available.

Write the newest Log entries first, as in the agent guide. The page shows the
first five and folds the remainder. The complete original STATUS.md, including
its front matter and any custom sections, stays at the bottom.

## GitHub reads

Opening a detail page requests the repository's open PRs and the combined check
state of each head commit in a paginated GraphQL query. Concurrent visitors
share the result in the Hub for the configured `BATON_CACHE_SECONDS`. This
optional query needs GitHub read access to pull requests and their checks.
Without a token or when the request fails, the page omits the PR list.

## Layout (2026-11-24)

The project page was getting long, so it is split: a compact header (name,
summary, links, progress and a blockers warning), "Your turn" and "Right now"
when they have something, then three tabs: **Next** (the next task with its
description and the next five, the rest folded), **Done** (10 per page) and
**Notes** (blockers, decisions, log and the full STATUS.md). Descriptions are
rendered as Markdown; relative links point to the file on GitHub.

## Structured reports and image attachments (2026-11-26)

When finishing a local task, agents are prompted to structure their final report
under `Summary:`, `Changes:`, `Checks:`, and `Next:` (legacy free-form Markdown
reports still render cleanly as a fallback).

For UI, visual, or game-dev tasks, agents can optionally drop up to 8 raster
screenshots (`PNG`, `JPEG`, `WebP`, or `GIF`, max 5 MiB each) into
`.baton-artifacts/` inside the worktree and list optional captions under
`Artifacts: filename.png | short caption`. Before `git status` or `git add`
runs, Baton validates each file by extension and magic bytes (refusing SVG,
HTML, symlinks, and hardlinks), copies valid images into
`<data_dir>/artifacts/<task_id>/`, and deletes `.baton-artifacts/` from the
worktree so screenshots never bloat Git history. Saved images are served only
through the authenticated `/api/tasks/{id}/artifacts/{filename}` endpoint with
`X-Content-Type-Options: nosniff` and a strict sandboxed CSP, rendered in a
lightbox gallery on `/tasks/{id}` and `/p/{id}?tab=done`, and the first image
is attached to Telegram task-completion notifications when Telegram is enabled.

## Interactive task map (`?tab=map`, 2026-11-27)

Every project page includes a **Map** tab alongside **Next**, **Done**, and
**Notes**. Instead of maintaining a second database or JSON file that could
drift out of sync with `STATUS.md`, the graph lives directly inside the
`## Next` section of `STATUS.md`:

```markdown
## Next

### API (AP)
- [x] [AP-01] 2026-11-20 Define the REST endpoints
  - [x] Draft the OpenAPI spec
- [ ] [AP-02] Implement the handlers (after: AP-01)
  Handlers for /tasks and /groups, with validation.
  Recommended: claude-code, opus, medium
  - [x] GET /tasks
  - [ ] POST /tasks

### Release (RL)
- [ ] [RL-01] (Owner) Approve and merge (after: AP-02)
```

Key design choices and trade-offs:

- **Explicit opt-in for existing projects:** a legacy `STATUS.md` without
  `### Group (PFX)` subheadings or `[ID]` prefixes opens in **read-only preview
  mode** with provisional `GN-01`… IDs. Clicking **Enable task map**
  (`POST /api/projects/{pid}/map/enable`) writes a single commit that adds
  `### General (GN)` and `[ID]` prefixes while keeping every existing task,
  description, date, owner tag, and section outside `## Next` intact.
- **Automatic dependency-depth layout & scaling (TM-1):** columns/levels are
  computed from each task's dependency depth (inspired by Kanvas), with 3-sweep
  barycenter crossing reduction (**Auto** vs **Manual** order, `M`),
  non-overlapping lane packing (**Compact**), **Left → Right** / **Top → Bottom**
  orientation (`L`), adjustable level spacing (`[` / `]`), and fit-to-screen
  zoom (`0`). Redundant transitive arrows (`A → C` when `A → B → C` exists) are
  computed via `task_map.transitive_edges()` and hidden by default—appearing
  dashed on hover/selection—while lanes with 3+ completed tasks fold into a
  single expandable `"N done"` pill so active work stays front and centre. All
  view preferences persist in `localStorage` (`baton-tm-prefs`).
- **Cycle-free DAG enforcement:** drawing an arrow in the browser checks for
  cycles immediately, and `baton/task_map.py` enforces strict three-colour DFS
  cycle rejection on every write (`400 Bad Request`). Hand-edited `STATUS.md`
  files with a cycle degrade safely on read and surface a format warning.
- **Batched commits.** A burst of edits produces one commit 1.5 seconds after
  the last edit. **Save now**, hiding the tab and leaving the page flush the
  pending batch. The browser sends the CSRF header, the base snapshot and the
  expected blob SHA. Small requests use `fetch` with `keepalive`. When a second
  batch is waiting for a response or a request exceeds the 64 KiB keepalive
  limit, closing the page can prompt you to wait.
- **Concurrent edits.** After a stale SHA, Baton compares the base, edited and
  current maps by group and task ID. For example, completing `AP-01` and
  editing `UI-03` can coexist. Baton validates the combined dependencies and
  order, then retries once against the latest file, preserving its other
  sections. Incompatible edits or another race return the current map with
  HTTP 409. The editor displays a conflict notice and reloads that version.
- **Top-level progress only:** `Status.tasks_done` / `Status.tasks_total` count
  only column-0 checkboxes so indented subtasks (`  - [ ] …`) do not inflate
  the project progress bar.
- **Live queue and launch bridge:** active (`running` / `queued`) Baton tasks
  whose title contains `[ID]` (or matches the task title) highlight their card
  with a direct link to `/tasks/{id}`. The map's SSE endpoint sends an initial
  snapshot and subsequent changes, including a cleared highlight when a run
  finishes. A changed blob SHA refreshes the map after pending edits settle.
  Direct GitHub edits become visible when the shared Hub cache refreshes.
  Clicking **Launch
  task…** on a ready card opens `/tasks/new` prefilled with `[ID] <title>`,
  description, subtasks, and `Recommended:` agent/model/effort.
- **Graph and Board.** Graph arranges cards by dependency depth. Board uses the
  same computed state to group tasks into Blocked, Ready, Your turn, Running
  and Done. Queued tasks appear in Running with their own badge. Board opens
  by default below 640 px and stacks the five groups vertically. Select a card
  in either view to open its details or copy its URL, such as `?tab=map#AP-02`.
- **Navigation and actions.** Arrow keys select a nearby visible card. Enter
  focuses its details, and `?` opens the shortcut list. Right-click a card to
  copy its ID, launch a ready task or edit it. Adding a predecessor creates a
  task and its dependency in one undoable edit. Right-click an arrow to visit
  either endpoint or unlink it. A lane menu creates a task or renames the
  group. Delete is available for empty groups when another group remains.
- **Editing Markdown.** Open **STATUS.md** after pending saves finish to edit
  the displayed `## Next` section. **Apply** validates IDs, dependencies and
  task structure on the server and saves through the same revision-checked
  endpoint as card edits. Invalid input stays in the drawer for correction.
  Existing titles longer than 200 characters can pass through unchanged.
  New titles and replacements use the same limit as the card editor.
  An incompatible concurrent change leaves the draft available to copy before
  reopening the current revision. Preview mode retains a read-only drawer.

The dependency-aware runner is described in [the task map roadmap](task-map-roadmap.md).
For the proposed Map-first view and direct renderer reuse options, see
[the Kanvas integration review](project-map-kanvas-review.md).

With Playwright and Chromium installed, run
`pytest -q tests/test_task_map_browser.py` to check both layouts against an
in-memory project. Set `PLAYWRIGHT_CHANNEL=msedge` to use an installed Edge.

### Drawer and live refresh (GN-60, 2026-11-30)

The Markdown drawer ignores whitespace-only lines before `## Next`. The
first nonblank line still has to be the unindented `## Next` heading, and
**Apply** accepts only that section.

An open map stream keeps its last project snapshot if a refresh fails or
returns a list without that project. Baton keeps reporting local task
changes and sending keepalives during the gap. When the project returns with
a new blob SHA, the same connection reports it so the browser can reload the
map.

`pytest -q tests/test_task_map.py` checks drawer saves and rejections, plus
local queue events, keepalives and recovery for both refresh failures.
See [audit section 3](townhall-audit-2026-11-28.md#3-task-map-tabmap-markdown-drawer--sse-stream-resilience-gn-60).

## Map first (RV-B, 2026-11-29)

`/p/{id}` opens on **Map**; `?tab=next`, `?tab=done` and `?tab=notes` still
work, and so does `?tab=map#AP-02`. The header is one block: name, badges and
progress on one row, the summary on one line (full text in its tooltip), and
blockers as a link next to the other links. **Your turn** and **Right now**
are `<details>`: one line each above the map, open on the other tabs.
"Your turn" links from Projects go to `?tab=next#owner-actions`.

The page is rendered without asking GitHub whether an open PR was merged by
hand. The payload says `merge_checks_pending`, and the map then requests
`/api/projects/{id}/map`, which does the check and updates the card.


## Three ideas from Kanvas (GN-56, 2026-11-30)

The [Kanvas decision](review-2026-11-29.md#kanvas) kept Baton's own map and
brought over three of Kanvas's ideas. All three only change what the browser
draws; `STATUS.md` and the saved map are untouched.

- **Upstream and downstream.** Selecting (or hovering) a card splits its chain
  in two: what it waits for is outlined in green, with green arrows, and what
  waits for it is outlined in blue. The bar shows "2 before · 2 after" while a
  card is selected. Before, the whole chain had one colour, so a long chain did
  not say which side was which.
- **Group and state filters.** The state counts in the bar (ready, blocked,
  owner, running, done) are now toggles: pressing some shows only those states.
  **Groups** opens a list with one checkbox per group and an **Only** button.
  These filters *hide* cards and the map lays itself out again (empty lanes go
  too); the text filter still only *fades* cards. The selected card always
  stays, and opening a task by link shows its group again. Counts follow the
  group filter. The board view applies the group filter only, since its
  columns already are the states. Filters live in the page and are not saved.
- **Long arrows around cards.** An arrow that skips levels (for example from a
  level-0 task to a level-3 one) used to cut straight through the cards in
  between. Now, for each skipped level, Baton finds where the straight line
  would cross it, and if a card (or a lane title) is there it moves the arrow
  to the nearest free gap at that level, at least 6 px from any card. Arrows
  that already pass through free space keep their old curve. The same code
  serves both orientations: it works with "along the flow" and "across the
  flow" coordinates instead of x and y.

`tests/test_task_map_browser.py::test_kanvas_ideas_highlight_filters_and_routing`
checks the three in Edge or Chromium. For routing it samples a point every
4 px along each arrow and fails if one lands inside a card the arrow does not
join; with routing switched off it reports `DS-01->UI-01 crosses AP-03`.
