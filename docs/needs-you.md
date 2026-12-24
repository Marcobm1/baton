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

AO-08 adds a worker a chat's agent asked for, while it waits for Approve, Change or
Deny: `chat-<thread id>:worker-<request id>`, linking to the chat
(`worker_requests.needs_items`). It leaves the list once it is decided.

HX-12 adds a chat that waits for a permission or an answer:
`chat-<thread id>:ask-<request id>` (`chat_approvals.needs_items`). Every key that starts
with `chat-` counts on the Chat link and the rest on Tasks, so each badge is on the place
where he can act.

HX-80 adds a run of a [workflow](workflows.md) that asks him or is paused: `wf-<id>:<step line>`
(`flow_runs.needs_items`). It counts on Tasks, where a line over the list says which.

## Seen state

Since [HX-127](inbox.md#seen-is-one-state-for-all-his-devices) what he has seen is one state for all his devices, kept by Huo
(`baton/marks.py`). Until then it was a question of each browser; the copy in `localStorage` (`baton-needs-seen`) stays so a page
draws right at once. A key becomes seen when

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

## "Later" and "Next for you" (GN-155, 2026-12-07)

Spec: the GN-155 row in [t3code-review-3.md](t3code-review-3.md#accepted-gn-146-to-gn-169).

**"Later"** sits on every "Your turn" and failed row on `/tasks` and on every
Needs-attention item on `/` except chat approvals (an approval is denied by
itself after 10 minutes, so it cannot wait). It opens one small menu
(`#snooze-menu` in `base.html`, fixed on screen so a list's `overflow` never
clips it, and outside every live part so a swap never closes it):

* In 1 hour · Tonight, 20:00 (offered while that is more than an hour away) ·
  Tomorrow, 09:00 · Until something changes;
* on a failure, "Dismiss" takes the place of "Until something changes" (it
  is the same thing: a failed task does not change any more).

A put-off item leaves its list and folds under "Snoozed (N)" at the end of it;
opening the fold shows it again with "Bring back". A put-off "Your turn" key
also leaves the Tasks badge and the "N new for you" bar, and the Needs-attention
count leaves out what was put off.

**On all his devices, like the seen state** (since HX-127). The browser keeps a copy in
`localStorage` (`baton-needs-snooze`: `{key: {until, at, how}}`) and tells Huo. It was per
device at first, because it looked like a preference of the view; with an inbox it is
not: what he put off on the phone came back on the PC.

**It comes back by itself when the item changes.** The key names the item's
state, not just the item:

| Item | Key |
| --- | --- |
| Open pull request | `<task id>:pr` (the badge's key) |
| Owner checkpoint | `<task id>:checkpoint` (the badge's key) |
| Failed task | `<task id>:failed` |
| A project's "Your turn" (STATUS.md owner actions) | `owner:<12 hex of sha1(project id + action titles)>` |

So a task put off at its checkpoint is back when it opens a pull request, and a
project's item is back when an owner action is added or ticked. Timed snoozes
end at their time (the page repaints every minute); "until something changes"
entries are forgotten after 60 days so the store never grows. The task row and
the Needs-attention item for the same task share the key, so putting off one
puts off both.

**"Next for you: … →"** on a task page links to the oldest other task waiting
on the owner (the badge's definition: open PR or checkpoint; the PR's wait
starts when the task finished, the checkpoint's when it was created).
The server (`task_card.next_for_you`, template global `needs_you_next`) lists up
to ten, oldest first, and shows the first; `needs-you.js` shows instead the
first one he has not put off, and hides the line when none is left.
Failures are not in it: they are not waiting on a decision.

Left out (spec P12): a Telegram reminder when a snooze ends; the item simply
comes back. Tests: `tests/test_gn155_snooze.py` (keys, routes, Spanish, and an
opt-in Chromium check at 360 px with `BATON_VISUAL_SMOKE=1`).

## Needs you everywhere (GN-156, 2026-12-07)

`GET /api/needs` (`routes/tasks.py`) returns `{"keys": [...], "items": [{key, href, title}], "inbox": n}` (`n`: how many
things are new in [the inbox](inbox.md))
for what waits on the owner (the badge's definition, oldest first, at most 50), with
`Cache-Control: no-store`. It sits behind the same sign-in as every page.
`needs-you.js` polls it every 30 s while the page is visible, and once when the
page becomes visible again. Each answer replaces the page's keys, so the Tasks
badge is right on every page, and the title becomes "(2) Huo" (count of keys not
seen and not snoozed). A key that was not on the page at load, not
in a live `/tasks` update, and not in an earlier poll is new: if it is also
unseen and not snoozed, one `BatonNotify` toast says "Needs you: <title>" with
an "Open" button (several at once: the first plus "(+N)"). The keys on load are
the silent baseline, so opening a page never toasts. A failed poll is ignored;
the next one tries again. Left out: the app-icon badge (`setAppBadge`), which
would go stale once the app closes. Tests: `tests/test_gn156_needs_everywhere.py`.
