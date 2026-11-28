# Project map review and Kanvas integration plan

Reviewed on 2026-11-28 against Baton's `ddedd22` and Kanvas `v0.5.0` at
[`3038ee1`](https://github.com/XMihura/Kanvas/commit/3038ee1e690ab0fe4ead32042856ce5efbfc29ff).
The goal is for the map to be the main view when opening an individual project
in Huo. This proposal covers the project detail page and its task graph.

## Recommendation

Make the existing Baton map the first view, then test direct reuse of a Kanvas
renderer against the same Baton data. Keep `STATUS.md` as the shared plan and
Baton as the authority for task execution. This gets the default view into use
independently of the renderer choice. Kanvas is worth adopting if it improves
large graphs or navigation enough to justify maintaining the integration.

## What exists today

| Area | Baton | Kanvas v0.5.0 |
| --- | --- | --- |
| Entry point | `/p/{pid}` defaults to Next. `?tab=map` opens a dependency graph on desktop or the state board below 640 px. | The standalone HTML page opens a board with Graph and Board views. The browser can load it from the local server, a file, or a read-only HTML snapshot. |
| Graph | Group lanes, dependency depth, automatic ordering, folded completed tasks, hidden transitive edges, text search, keyboard navigation, and task links. | Many of the same controls. Group and state filters, upstream/downstream highlighting, and routing long arrows through intervening levels are worth comparing. |
| Data | `STATUS.md` `## Next` holds grouped tasks, IDs, dependencies, indented subtasks, completion dates, owner actions, `Repo:` destinations and `Recommended:` settings. Legacy files have a preview and explicit conversion. | `kanvas.json` format 1 holds groups, task IDs, `deps`, Markdown descriptions and a state. It can also hold notes, review history and references to files in `kanvas-files/`. |
| Workflow | Checklist completion combines with queue and run state from Baton. **Queue up to here** previews prerequisites and stops at an unchecked owner action. The runner checks the source checklist again before dispatch. | `proposed`, `todo`, `doing`, `review`, `done`. Blocked is derived from dependencies. Agents use the CLI to propose, start and finish tasks. The YOLO workflow applies Kanvas's own approval and review rules. |
| Saving and updates | GitHub blob SHA guards writes. Baton batches edits, retries compatible changes by task ID, and uses server-sent events (SSE) to show current revisions and activity. | The standalone browser uses `GET` and `PUT` on `api/board`, ETags and polling. The Python server compares file revisions under a lock and writes `kanvas.json`. |

[Baton's project guide](project-detail.md), [Baton's runner phase](task-map-roadmap.md#tm-4-dependency-aware-runner--safe-chain-execution),
[Baton's project routes](../baton/routes/projects.py), [Kanvas workflow and board](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/README.md#how-it-works),
[Kanvas format](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/README.md#file-format),
and [Kanvas's save handler](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/kanvas.py#L2613-L2651).

## Ways to integrate

| Approach | What it buys | What it costs |
| --- | --- | --- |
| Put Baton's current map first and adopt selected Kanvas ideas | The smallest change, with the existing editing, navigation and runner integration already available. | Baton maintains its own renderer. Advanced layout improvements would need evaluation and implementation here. |
| Embed a read-only Kanvas snapshot inside the project page | A direct way to compare Kanvas inside Huo using the same tasks. Stock snapshot mode already renders a graph and supports `#<ID>`. | A snapshot is frozen at load time. Integrated selection, live updates, theming and Baton-specific actions need additional work. Use a preview for comparison and keep the native editor available. |
| Reuse Kanvas rendering with a Baton data and action adapter | Direct interactive reuse within the Huo project page, with Baton controls and a single task source. This could be an upstream component or a narrowly scoped extraction. | The pinned HTML bundles layout, DOM, workflow, storage and navigation in one script. There is no documented embedding API in this revision. A reusable boundary or maintained patch is needed before updates can be adopted reliably. |
| Run the complete Kanvas server and adopt `kanvas.json` | Full standalone Kanvas workflow and CLI, including proposals, review notes and attachments. | Moves the source of truth for planning, requires redesign of discovery, agent instructions and the dependency runner, and adds a server and access model. An iframe or proxy alone would still inherit Kanvas's storage and workflow. Two writable formats would require conflict and identity rules for every edit. |

The `kanvas-board` wheel ships the CLI module, its HTML page and an agent
skill. Installing it provides those assets. Rendering inside a fast-moving
Huo project page still needs a stable integration boundary. The MIT license
permits reuse with the upstream copyright and license notice retained. If a
prototype copies upstream code, pin the release or commit and record local
changes next to the notice. The standalone server's phone mode is intended for
trusted Tailscale devices. Huo's preview and any later editor should use Huo's
project access rules, with no additional listening service.
[Kanvas packaging](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/pyproject.toml),
[browser startup](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/kanvas.html#L5987-L6005),
[phone access](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/README.md#on-your-phone),
[MIT license](https://github.com/XMihura/Kanvas/blob/3038ee1e690ab0fe4ead32042856ce5efbfc29ff/LICENSE).

## Data and action boundary

Use Baton's existing map payload as the adapter input. For example,
`[AP-02] Implement handlers (after: AP-01)` becomes a card with `id: AP-02`,
`group: AP`, `deps: [AP-01]`, `title: Implement handlers` and `state: todo`
when unchecked and idle. The existing `AP-01` card determines whether the
Kanvas card looks blocked. Baton still owns the launch action and decides when
the work can start.

- Copy group IDs, task IDs, order, title and dependencies into the renderer.
  Use the full Baton project ID, which includes the location for hub
  subprojects, to pair a card with an action. Distinct hub projects can both
  have an `AP-02`. Legacy preview IDs remain provisional until conversion.
- Render descriptions and subtasks as display Markdown in a snapshot. Keep
  their structured values, dates, owner flags, destination and recommendation
  in Baton's payload. If editing is added, translate each supported action to
  a Baton edit on that structured data. A replacement board or round-trip of
  display Markdown can lose fields and alter task IDs.
- Map a checked item to `done`. An unchecked item maps to `todo` for the
  snapshot. In an interactive integration, queue and running indicators come
  from Baton's live activity, and owner actions retain Baton's **Your turn**
  state. Starting and completing work are explicit Baton actions. Kanvas
  proposals, notes, uploads and its approval/review transitions would require
  separate product decisions.
- Use the existing revision-checked map save and SSE routes for an interactive
  integration. A Git blob SHA identifies the exact `STATUS.md` read by the
  editor. For example, editing `AP-02` while an agent completes `AP-01` can
  merge on different IDs. Competing edits to the same card must use Baton's
  conflict response and draft recovery. Route launches and chain previews
  through Baton, including destination and owner-checkpoint checks.

## Implementation plan and acceptance checks

### 1. Make the native map the project landing view

Use `map` as the default in `baton/routes/projects.py`, put Map first in
`baton/templates/project.html`, and make the map the first task content. Keep
the compact project header and explicit Next, Done and Notes tabs. Place
secondary activity below the map when it would otherwise push the canvas
down, and keep `#owner-actions` and other existing anchors reachable. Leave
`?tab=map#AP-02` working and keep the mobile Board layout within Map.

Verify a direct project URL and a click from Projects open Map, explicit tabs
and deep links still work, and both repo roots and hub subprojects load. Cover
an empty Next section, a legacy preview, an invalid graph and a read-only
project. Simply opening any of them must perform zero writes. Check launch
and owner actions plus layout at desktop and 390 px. Check initial render
with a cached hub and slow GitHub PR checks: `_map_payload()` can currently
look up manual merges for unfinished checklist items. If those checks delay
the common entry page, move the refresh off the first paint and let its
result update the card asynchronously. Compare an empty/small project and a
200-task fixture before shipping. Reverting the default can be done as a UI
change without a data migration.

### 2. Evaluate a direct read-only Kanvas preview

Use an opt-in preview on the Baton project page. Generate the format-1 board
from the existing project payload in memory and use the pinned Kanvas
snapshot mode, which accepts JSON in the document and skips the live server.
Serve it through the authenticated project path. Use script-safe JSON and
allow script execution in the sandboxed iframe while isolating its origin
from Huo. Set a content security policy that permits the pinned script and
blocks outbound requests. Verify containment with fixture descriptions
containing HTML-like text. Labels for owner actions must make the checkpoint
clear even in the read-only preview.

Compare both renderers with the same fixtures: a small project, a 200-task
graph and a hub subproject with long dependency edges. Record time to usable
graph, how often edges cross or run under cards, and how easily a reviewer
can find a ready task and trace its prerequisites with keyboard and touch.
Check shared task links, light and dark themes and both Huo languages before
recommending a renderer change. The preview remains optional while any gap
remains. If the benefit is limited to one feature such as long-edge routing,
file that feature against the native map and drop the preview.

### 3. Adopt an interactive renderer only if the preview earns it

Define a mount point plus data and action callbacks with Kanvas upstream, or
vendor a small renderer extraction if it can be maintained independently.
Keep the shell, localization, navigation, permissions and task actions in
Huo. Start with reading and selection, then wire editing, undo, live updates
and task actions to the existing Baton endpoints. Keep the native renderer
available during a pilot so rolling back takes one UI switch. Changes to
Kanvas itself would belong in `XMihura/Kanvas`.

Before replacing the native view, require parity for read-only preview and
conversion, serializing IDs and metadata, Markdown Apply, stale and concurrent
saves, SSE refresh, linked runs and cross-repo delegation. Retest dependency
chains including an unchecked owner action, a failed ancestor, a manual PR
merge and a checked predecessor. Confirm that opening, selecting or reloading
a card never starts a task. Existing coverage lives in
[the map tests](../tests/test_task_map.py) and
[the desktop/mobile browser test](../tests/test_task_map_browser.py).

## Evidence and review decision

The source review covered the pinned Kanvas release, license, package contents,
file format, browser boot paths and save handler. A local Edge check proved
that `/p/me/demo` opens Next today and `/p/me/demo?tab=map` renders the three
tasks from an in-memory fixture. The same three tasks opened in the stock
Kanvas read-only snapshot, including the `#AP-02` selection, without extra
network requests. The two captures are attached to the Baton task report.
This check used synthetic data. An embedded editor, large-graph performance
and a live GitHub round trip remain to be tested in the implementation phases.
The Baton baseline suite finished with 341 passed and 6 skipped on Windows
with Edge. Python reported a locked temporary directory while exiting with
status 0. `baton check STATUS.md` also passed.

For review, decide when to schedule the Map-first entry and whether to try
the read-only Kanvas preview. Use the comparison to decide whether an
interactive integration offers enough benefit to maintain.
