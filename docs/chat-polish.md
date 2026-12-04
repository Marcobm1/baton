# Chat polish (GN-115, 2026-12-04)

Five small changes to both chat pages (local model chat `chat.js`, agents chat
`agents-chat.js`), all in the shared `chat-common.js` / `chat.css`. Ideas from T3
Code (`thread-undo-notice.ts`, `CollapsibleUserMessageBody.tsx`,
`composerSendPresentation.ts`, `AssistantSelectionToolbar.tsx`), see the
[review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121).

| Before | Now |
| --- | --- |
| `confirm()` box on every delete | the conversation disappears and a bar says "Conversation deleted. **Undo**" for 5 seconds |
| `prompt()` box to rename | the name becomes a text field where it stands (history list and header title) |
| A pasted 300-line log fills the screen | the message folds to about 9 lines with "Show more" / "Show less" |
| Round arrow whatever it does | the button changes with what a tap does: send, queue or stop |
| Copy and Regenerate only | a "Quote" button under every answer |

## Delete with Undo

- Clicking Delete (history list or the header's "⋯" menu) **hides** the conversation
  at once and starts a 5 s timer (`UNDO_MS`). Only when it ends is the `DELETE` sent.
  Undo cancels the timer and shows the conversation again; nothing ever left the server.
- If the deleted one was open, the page was already cleared (as before), so Undo
  opens it again (`/chat?agent=…&thread=…`).
- One delete waits at a time: starting a second one makes the first final.
- Leaving or closing the page sends the pending `DELETE` at once (`pagehide`, with
  `keepalive`), so a delete never silently turns into "maybe". The cost: if the
  browser dies in those 5 seconds the conversation stays (and shows up again).
- If the server refuses, the conversation comes back and a red bar says so.
- Why not a server-side "trash"? It would need a new column and a purge job for a
  5-second window; the client wait gives the same Undo with no data model change.

## Rename in place

`renameInPlace()` hides the name, puts an `<input>` next to it, selects its text
and saves on **Enter** or when the field loses focus; **Esc** cancels (and does not
close the phone drawer). An empty or unchanged name is dropped. A failed save shows a
red bar. Names are cut at 120 characters like the server does.

## Long messages fold

`foldLong()`: a message of the owner's with at least 900 characters or more than 12
lines gets `is-folded` (max 9.5 em plus a fade) and a button with `aria-expanded`.
Goal "continue" lines are never folded. Assistant answers are not folded: they are
what you came to read.

## The button says what it does

`setSendState(btn, mode)` with `mode` = `send` | `queue` | `stop` (`data-mode` on the
button):

| Mode | When | Icon and label |
| --- | --- | --- |
| send | idle | arrow, "Send" |
| queue | the agent works and something is written | plus, "Queue" (tooltip "Add to queue") |
| stop | the agent works and the field is empty | square, "Stop" |

The label is drawn in queue and stop (and always on wide screens); on a phone, idle send
stays the bare round arrow (the label is still the `aria-label`).

## Quote

"Quote" under an answer appends it to the composer as a Markdown quote (`> ` before every
line, a blank line after) and focuses the field, so the next message can answer one
part. If part of the answer is **selected** (desktop), only that part is quoted; on a
phone a tap usually clears the selection, so the whole answer is quoted and the owner
trims it. At most 4000 characters are quoted (the cut ends with "…").

## Checked by

- `tests/test_gn115_chat_polish.py` (always): both chats get the strings; no
  `confirm()` / `prompt()` left in the chat scripts.
- `tests/test_chat_polish_browser.py` (`BATON_VISUAL_SMOKE=1`), desktop and 360 px phone,
  both chats: delete waits and Undo restores, the delete goes through after 5 s, leaving
  the page finishes it, rename from the list and the header (Enter, Esc, no dialogs),
  fold and "Show more", send / queue / stop labels, Quote, and the fold in the local chat.
- Known: `test_local_queue_browser.py::test_send_now_joins_the_running_loop` fails
  with and without this change (the "Enters the next round" row never shows).
