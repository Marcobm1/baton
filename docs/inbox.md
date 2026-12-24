# Inbox (HX-127, 2026-12-24)

One list with what waits for Marco, what finished and what his helpers found. Before it he had to look in four places:
Tasks ("new for you"), Projects ("Needs your attention"), the list of conversations and Helpers. It is the first place
of the strip and of the phone's bar. The idea is of Orca's Activity inbox (MIT, credited in `baton/inbox.py`); no code of it is used.

## What is in it

| In the list | Until | New until |
| --- | --- | --- |
| **Waits for you:** a permission or a question of a conversation, a worker an agent asks for, a workflow that asks or stopped, a pull request without merging, a task at a checkpoint | it is answered | he sees it |
| **Finished or failed:** an answer, a task, a debate | 14 days | he sees it, here or on its own page |
| **An idea of a helper** | he starts or dismisses it | he sees it |

What still works is not here: the list of conversations and Tasks say it already. What he put away, put off or said is done
does not come back through here.

The page opens on what waits and what is new; "All" shows the last two weeks. What waits comes first, and of that what runs out by itself
(a permission is denied after ten minutes).

## What he does in a row

- **Open it:** that marks it as read.
- **Mark as read or not read**, one or all of them, with Undo.
- **Allow or deny** a permission, only when all it allows is on the row (`whole` in `chat_approvals.pending`): a command that is longer than what fits, or the
  changes of a file, are read in the conversation. Nobody should allow half a sentence.
- **Start or dismiss** an idea, with Undo.
- **Put off** what waits and does not run out.

Each press uses the call its own page uses. The inbox decides nothing.

## Why it keeps nothing

`baton/inbox.py` reads each thing from where it lives, every time. The alternative was a table of notices, written when something happens: quicker to read, but
it would have to be mended each time a task is merged elsewhere or a chat is deleted, and it would end up saying something else than the page of that thing.
The price is that counting costs about 75 ms with 110 conversations, and the dot is on every page: `fresh` keeps the count until something changed
(`workspace.revisions`, the same signs that tell the pages) or 20 seconds went by.

## Seen is one state for all his devices

Until now each browser kept what he had seen and put off, and a box in View shared it if he ticked it on each one. An inbox that is new again on the phone after he
read it on the PC is not an inbox, so it is always shared now and the box is gone. `baton/marks.py` keeps the name of the thing, when, and whether it is seen, not
seen or put off until; never a title nor a text. A mark lasts 30 days.

- It begins with the last day: what is older counts as seen, or the first visit would be a month of old news.
- What a browser already knew is said once, the first time it opens the new version, and then forgotten there.
- The page says it before it asks for anything (`HuoNeeds.see`), so what he opens from the inbox is read when he comes back.
- A conversation left open in a window nobody has touched for three minutes does not read what comes to it.

## Projects has only the projects (HX-139, 2026-12-24)

"Needs attention" and "Activity" stood above the cards of Projects and said again what is here; Marco agreed to take them out. What they had and this list has not:

| It was there | Now |
| --- | --- |
| His own tasks of each project, the `(Marco)` lines of its STATUS.md | On the card of the project: "Your turn (2)" and the first of them. They are not in the inbox: they are his plan, not something that happened, and would never leave it |
| Compact view | Settings, How it looks, "List of projects" |
| Remember what he opens with the search | Settings, How it looks, "What you open with the search". Turned off, what was kept goes too |
| One project at a time ("Focus"), the last seven days, "Open the daily report on arrival" | Gone: the page of the project, and "All" here |

What he had chosen in that dialog comes with him the first time he opens a page.

## Checks

`tests/test_hx139_projects.py`: the cards, the two choices, and that what he had chosen is kept.

`tests/test_hx127_inbox.py` (what goes in and what does not, the order, the count, the marks) and `tests/test_hx127_inbox_pages.py` (with a browser: read, unread, undo,
answer, dismiss, put off, the keyboard, a phone, two devices).
