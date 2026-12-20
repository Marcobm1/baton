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
9. **Usage limits (GN-226):** a run stopped by its agent's usage limit holds that agent's
   queued tasks until the reset; other agents go on ([below](#usage-limit-hold-gn-226)).
10. **Places per agent or model (AO-09):** an optional table on Machines limits how many
   tasks of an agent, or of the models matching a pattern, run at once
   ([agents-plan.md](agents-plan.md#ao-09)).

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

- No resuming of an agent: a task whose agent was running when Baton stopped is
  failed, not restarted (its half-done worktree may be inconsistent). A task
  already past its agent, waiting on its pull request, goes on
  ([TL-09](auto-merge.md#after-a-restart-finish-the-work-tl-09-2026-12-20)).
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

<a id="usage-limit-hold-gn-226"></a>

## Hold an agent's queue on its usage limit (GN-226, 2026-12-14)

What happened twice on 2026-12-13 (15:27 and 20:40): Claude Code hit its 5-hour limit
("You've hit your 5-hour limit · resets 9:10pm (Europe/Madrid)") in the running task, which
failed with exit code 1; the queue then started each queued Claude task, and each failed
within seconds for the same reason. The old pattern did not even recognise the line:
it knew "hit your session limit" and "hit your weekly limit", not "5-hour".

### What happens now

1. **Detection** (`baton/usage_limits.py`, the one place for these patterns, also used by
   the task page and the chat's usage-limit card). Only after the agent exits with an error,
   and only in the last 8 lines it printed:
   - Claude Code: its own sentence ("You've hit your … limit", "Claude AI usage limit reached|<time>").
   - Codex and OpenCode: a CLI error line ("ERROR: …", "AI_APICallError: …", a JSON error
     event) that names a limit ("usage limit", "quota exceeded", "rate limit", "429 Too Many Requests").
   - Gemini: "RESOURCE_EXHAUSTED", "exhausted your capacity", "quota will reset", or an error
     line as above. OpenCode Go's "insufficient balance" is money, not a window: no hold.
   The Claude and Codex lines in the tests are real (task logs of 2026-12-02 and 2026-12-13);
   Gemini and OpenCode had not hit a limit on this PC yet, so theirs follow the documented wording.
2. **Stopped by quota, not failed.** The run keeps status `failed` (so every page and count
   still works), with `Task.limit_stop` (SQLite column, JSON): the line, when it stopped, the
   reset time and where it came from. Tasks shows "Stopped by quota"; its **worktree is kept**
   (Baton skips the clean-up) so the retry continues from it; Telegram gets one line for the
   first stop of a hold ("Claude Code out of quota · 6 queued tasks wait until 21:10").
3. **The hold.** While a stop is not released, `Runner.dispatch` starts no queued task of that
   agent. Other agents' tasks keep running (the slot and repository rules are unchanged), and
   **no task is ever moved to another agent**: "Run again with Codex" stays a link the owner
   chooses on the task page. The hold is read from the stopped tasks, so a restart keeps it.
4. **The reset time.** From the line itself, in the zone it names ("(Europe/Madrid)") or else
   the owner's zone (Settings › Notifications, the quiet-hours zone): "resets 9:10pm",
   "resets Dec 18, 9am", "try again at 11:30 AM", "try again at Dec 3rd, 2026 11:30 AM",
   "reset after 2h13m5s", or a unix time. A clock already past today is tomorrow; a time
   in the past or more than 8 days away is ignored. With no time in the line, the Quotas
   readings may give one (the window the line names, else the provider's next reset).
5. **Resuming** (the minute tick, `Runner.dispatch_due`):
   - with a time: at that time plus 30 s;
   - without one: when the Quotas readings show room: a window read after the stop that is
     not used up, or whose reset time has passed since the stop, and none still used up;
   - or **Resume now** on Tasks (the owner).
   After a hold ends, **one task of that agent goes first** for two minutes (a limit stops a
   run within seconds); if the limit is still there only that one stops and the hold begins again.
6. **One-click retry.** "Retry with Claude Code after the reset" on the task page, or
   "Retry the stopped task" on the Tasks notice (`POST /tasks/{id}/retry`, CSRF as every form):
   the same task, agent, model and effort, queued again **in the original's place**
   (first of its priority), starting from the stopped run's branch and kept files like
   "Continue from the branch" (GN-153). It waits for the hold with the rest of the queue.
   Tasks queued after it in a chain now wait for the retry; while a stopped run is not
   retried, they wait instead of being cancelled as "chain stopped".

### What Tasks shows

A notice per held agent above "Right now": "Claude Code hit its usage limit: its queue is
waiting · resumes at 21:10 (in 2h 03m) · 6 queued tasks wait; other agents keep running",
the CLI's line, the retry button and **Resume now**. Each held row says "Claude Code is out
of quota · resumes at 21:10" instead of its place in the line; the task page of a held task
says the same.

### What we give up

- It is a guess from words: a CLI that changes its wording is missed (the task fails as
  before) until the pattern is updated; the tests pin each wording we know.
- Without a time and without Quotas readings for that provider (Gemini without its file,
  OpenCode without the Go key), the hold lasts until **Resume now**: holding too long only
  delays work, while starting too soon throws it away.
- One hold per agent, not per model or provider: an OpenCode task on a local model waits
  behind an OpenCode Go limit too.
- The "goes first" probe is in memory: after a restart the whole queue may start at once.

Tests: `tests/test_gn226_quota_hold.py`.
