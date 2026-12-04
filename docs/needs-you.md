# "Needs you" badge on Tasks (GN-112, 2026-12-04)

The Tasks link in the sidebar and in the phone's tab bar carries a blue count of
the tasks that wait on the owner and that this browser has not seen yet. `/tasks`
shows "N new for you · Mark all seen" above the list, and each such row has a
"New" mark next to its title.

## What counts

Exactly what the rows call "Your turn": `task_card.needs_owner`, that is

* a finished task (`done`) with a pull request that is not merged, or
* a queued task waiting at an owner checkpoint.

So the badge and the rows never disagree. The "PR open" chip from GN-109
(`task_filter.pr_open`) is looser on purpose: it also keeps failed or cancelled
tasks that left an unmerged pull request, which are not counted here.

Each item has a key, `task_card.needs_owner_key`: `<task id>:pr` or
`<task id>:checkpoint`. A task seen at its checkpoint counts again when it later
opens a pull request, because that is a new thing to do.

## Seen state

Seen keys live in the browser's `localStorage` (`baton-needs-seen`), not on the
server: Baton has one owner, and seen is a per-device question (the phone and the
PC each keep their own). A key becomes seen when

* its task page is opened (`data-needs-seen` on the page), or
* a link in its row is followed (the title or "PR open ↗"), or
* "Mark all seen" is pressed on `/tasks`.

The stored list only keeps keys that still wait, so it never outgrows the badge.
Marking seen only hides the count and the "New" mark: the row still says
"Your turn" until the pull request is merged or the checkpoint is answered.
Another open tab updates through the `storage` event.

## How it is drawn

* Every page (`base.html`) puts the keys on `.shell[data-needs-you]`, from
  `TaskStore.maybe_waiting_on_owner()` (a small SQL pre-filter; `needs_owner`
  has the last word). The badge is drawn with the full count, so without scripts
  it still shows how many tasks wait.
* `static/needs-you.js` removes the seen keys and rewrites the count, the badge's
  title and the link's accessible name ("Tasks, Needs you: 2"). Until it runs the
  server's badge is `visibility: hidden` (only under `html.js`), so a count that
  is about to drop never flashes.
* On `/tasks` the live update (GN-81) swaps `#tasks-live` every few seconds; the
  bar inside it carries the fresh keys in `data-needs-you-live`, and the script
  copies them to the badges on `baton:live`.
* Blue (`--accent`), like "Your turn", so it is not mistaken for the red Machines
  alert badge.

## Tests

`tests/test_gn112_needs_you.py`: the keys agree with `needs_owner`, the store's
pre-filter agrees with `needs_owner` over all tasks, the routes draw the badge on
`/`, `/quotas`, `/tasks` and a task page (count, accessible name, hidden at zero,
rows' keys, the bar, Spanish), and an opt-in Chromium check
(`BATON_VISUAL_SMOKE=1`) at 360 px in light/dark and EN/ES: the badge and "New"
marks, opening a task marks it seen, "Mark all seen" hides badge and bar and
survives a reload, and a new pull request brings the badge back.
