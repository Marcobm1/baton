# Search and filters on /tasks (GN-109, 2026-12-03)

The history on `/tasks` can be searched and filtered. The idea comes from Orca's
`BottomSearchBar.tsx` ([review](orca-t3code-review-2.md)); the code is
`baton/task_filter.py`, `routes/tasks.py` (`tasks_page`), `templates/tasks.html`,
`static/task-filters.js` and the "Task search and filters" block of `style.css`.

## What the owner sees

| Parameter | Meaning |
| --- | --- |
| `?q=` | Case-insensitive search over title, repository, branch and the first 2000 characters of the summary. Every word must appear somewhere ("login fix" finds "Fix the login page"). At most 100 characters; blank means no search. |
| `?agent=` | One agent. A cloud task is its own "agent" (`cloud`), not the agent it ran. An unknown value is ignored, like `?repo=`. |
| `?pr=open` | Tasks with a pull request that is not merged. Any other value is ignored. |
| `?status=`, `?repo=`, `?page=` | As before. |

All of them combine, and every chip, the pager and the search form keep the others.
A new search or chip starts again at page 1.

The chip numbers are *faceted*: each says how many tasks the page would show if
that chip were picked with every other filter kept ("Failed 1" under `?q=login`).
Repo and agent chips ignore the status filter (they say how many tasks of that
repo or agent exist) and stay listed at 0 so a chip never vanishes while selected.
Agent chips appear with two or more agents, the "PR open" chip with any open PR.

With a search that matches nothing the page says **No tasks match “q”** (EN) /
**Ninguna tarea coincide con “q”** (ES), with "Clear search" (and "Show all" when a
chip is also on). The search bar stays, so the text can be edited.

## Why only the history

Search and filters apply to the history, as `?status=` and `?repo=` always did.
"Right now" stays whole because the queue's checkboxes, drag-and-drop and
priorities (`task-queue.js`) assume they see every queued row; hiding some could
reorder a queue the owner cannot see. A running task is one tap away anyway.

## Layout

* **Desktop (≥ 900 px):** a search row above the chips, inside the history section.
  The "Filters" button is hidden; the chips are always shown.
* **Phone with scripts:** the search row is pinned above the tab bar
  (`bottom: calc(var(--tab-h) + safe-area)`); "Filters · N" (N = status, repo, agent
  and PR open filters in use; the search text is already visible) opens the chips
  upward from it. Tap outside or Escape closes them (Escape returns focus to the
  button). `main` gets extra bottom padding so the last card is never behind the bar.
  The field is 16 px so iOS does not zoom, and every control is 44 px tall.
* **No scripts:** the form is a plain GET (`action="/tasks#history"`) and the chips
  are simply shown in the page; the bar is not pinned (`html.js` gates the pinning).

## Decisions and pitfalls

* The panel's open state is `html.filters-open`, not a class inside `#tasks-live`:
  `live.js` swaps that region every 10 s and would drop it.
* The bar lives inside `#tasks-live` so counts stay live. `live.js` already waits
  while a field is focused or changed, so a live update never eats typed text.
* The template macro that builds chip links is called `q(...)`, so the context
  variable holding the search text is `query`, not `q`.
* Summaries can be kilobytes long; only the start is searched, so the page stays
  cheap to render.
* Without scripts, the `<noscript>` meta refresh (every 10 s while a task runs) still
  reloads the page and loses unsent search text. That is how the page already worked.

## Tests

`tests/test_task_search.py`: the rules (`task_filter`), the route (q over each field,
case, truncation, agent, cloud, PR open, combinations, faceted counts, pager and chip
links, form hidden fields, escaping, empty state in EN/ES, "Right now" untouched), and
one Chromium check at 360 px in light and dark (bar sits on the tab bar, 44 px controls,
no sideways scroll, Filters opens upward, Escape closes and refocuses, a chip keeps the
search) plus desktop and no-script layouts. It skips when Chromium is missing.
