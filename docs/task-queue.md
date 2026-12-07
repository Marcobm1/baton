# Local task queue with priority

Decided 2026-11-24 (owner's request). Before this, Baton refused a new local
task when its repository already had one running.

## Rules

1. A new local task is saved as `queued`. `Runner.dispatch()` starts queued
   tasks while there are free slots, in queue order.
2. **One task at a time per repository**, and at most `BATON_MAX_PARALLEL`
   (default 3) local tasks on the whole computer. Cloud tasks don't count.
3. **Order:** priority (`high`, `normal`, `low`; `normal` by default), then
   manual rank, then creation time and ID. Queued predecessors come first. A started task is never
   interrupted: priority only matters while a task is waiting.
4. A slot is freed only when the task's thread ends, which is after the
   tests on GitHub, the review and the auto-merge. `dispatch()` runs at that
   point, when a task is submitted, and when the server starts.
5. **Fetch and worktree when the task starts**, not when it is created: the
   task's thread runs `git fetch origin <base>` and `git worktree add … origin/<base>`
   as its first steps, so it begins from what the previous task merged.
6. A queued task's priority can be changed, and it can be cancelled, from its
   page (POST with the same CSRF token + `Origin` check as the task form).
   Cancelling a queued task creates nothing: no worktree, no branch.
7. **Restart:** tasks still `running` in SQLite are marked `failed`
   (their processes died with the old Baton); `queued` tasks keep their place
   and start when the server is up (FastAPI's lifespan start-up).
8. The list and the task page show, for a queued task: its priority, its place
   in **its repository's queue** ("queued, 2nd") and what it waits for: the
   queued task just ahead of it, otherwise the task running in that repository,
   otherwise "a free slot" (when only the global limit holds it back).

## Why these choices

- **SQLite is the queue.** Status, priority, manual rank, creation time and
  predecessor IDs reconstruct the queue after a restart.
- **One lock for the queue and for cancelling.** Starting a task (status
  `queued` → `running` plus creating its thread), changing its priority and
  cancelling a queued task all happen under `Runner._lock`. So a cancel or a
  priority change can never land on a task that has just started: it either
  sees the task still queued or already running. This keeps the "one writer
  per task" rule from docs/cancelling-tasks.md: while queued, the queue writes
  the task; once running, only its own thread does.
- **Running repositories are counted from memory** (`Runner._active`, the
  threads of this run), not from SQLite. After a crash the file may say
  `running` for a task nobody runs; counting it would block its repository
  forever. `recover()` fixes those records at start-up.
- **Position per repository**, not global: with one task per repository, the
  global order says little about when *this* task will start, while its
  place in its own repository's queue does.
- **Start-up dispatch in the lifespan**, not in `create_app()`, so building
  the app (as the tests do) doesn't launch agents; the real server does.

## What we give up

- No resuming: a task that was running when Baton stopped is failed, not
  restarted (its half-done worktree may be inconsistent).
- Manual moves respect the repository and global concurrency limits.
- `BATON_MAX_PARALLEL` is read at start-up; changing it needs a restart.

<a id="planned-select-and-reorder-queued-tasks-gn-72"></a>

## Reorder queued tasks by dragging (GN-72, GN-143)

On **Tasks**, dragging is the only way to reorder waiting tasks. GN-72 first
added row checkboxes, a bulk bar (priority, top, end, cancel) and up/down
arrows; Marco chose on 2026-12-07 to remove them (GN-143). A task's priority
and Cancel stay on its own page. `POST /tasks/queue` now accepts only
`before` and `after` for one task; any other action or several ids is a 400.

### Dragging a row (2026-12-01)

Any queued row can be dragged: with the mouse from anywhere on it (links,
buttons and boxes keep their click), on a phone by holding it for 300 ms
(a swipe still scrolls the page), or at once from the ⠿ grip, which has
`touch-action: none`. While it moves, the other rows slide aside to show where
it will land, and the page scrolls near the top or bottom edge.

`static/task-queue.js` uses Pointer Events instead of the HTML5 drag-and-drop
API, which does not work with touch and can't animate the other rows. It
repeats `task_queue.move_tasks()`'s rules to show, before the drop:

- the dependent tasks that travel with the row ("Brings 1 dependent task");
- a priority change when the row lands in another priority group ("Becomes
  high priority"); at a group border it keeps its own priority when it can;
- in red, a place that is not allowed (before the task it waits for, or a
  chain priority conflict). Dropping there puts the row back and sends nothing.

The server still checks every move; the page only previews it. Escape or a
cancelled touch puts the row back.

Moving a predecessor carries all its queued descendants, including indirect
ones. Dropping a child before a
queued parent is refused. When crossing priority groups, the moved block takes
the destination row's priority. If priorities and dependencies make that
position impossible, the edit leaves the queue intact. Each time the queue is read, the highest-priority
eligible row is chosen after its queued predecessors.

Manual positions live in the nullable SQLite column `tasks.queue_rank`.
Existing and new unranked rows follow ranked rows within their priority and
retain creation order. The list, per-repository positions and dispatcher
use the same dependency-aware ordering. Dispatch reads the ranks again under
the runner lock after fetching checklist information.

Every list edit posts the usual CSRF token and a digest of the displayed queue.
Under the runner lock, Baton compares the digest and saves the changed rows in
one transaction. If a task starts or another edit changes the queue first,
the server returns HTTP 409 and the browser reloads the list.
Automatic refresh pauses during dragging.

`tests/test_queue_edits.py` covers persisted ranks, chain moves, the removed bulk
actions and stale submissions. Set `BATON_VISUAL_SMOKE=1` to run
`tests/test_queue_edits_browser.py` for the grip, whole-row drag with a mouse and
with a touch hold, refused places and the priority hint.
