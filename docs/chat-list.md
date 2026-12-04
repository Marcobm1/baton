# Chat list: time and state (GN-114, 2026-12-04)

The conversation list in both chats (local model `chat.js`, agents `agents-chat.js`; one
`initSidebar` in `chat-common.js`) now answers two questions without opening a thread:
*when did it last move?* and *does it need me?* Idea from T3 Code (`Sidebar.logic.ts`), see the
[review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121). It builds on [GN-115](chat-polish.md).

## What a row shows

- **Group header:** Today / Yesterday / Earlier, by the browser's calendar day (not 24-hour
  windows). The list is already newest first, so each group is contiguous.
- **Relative time** (`<time>`, right of the title): `now`, `5m`, `3h`, `2d` from `updated_at`.
  Redrawn once a minute so it does not go stale on an open page.
- **State dot** (left of the title; the colour is never the only cue, each dot has an
  `aria-label`/`title` and a different shape):

| `state` | Dot | Meaning |
| --- | --- | --- |
| `approval` | amber ring | a live agent waits for the owner to allow or deny something |
| `running` | blue, pulsing (still under `prefers-reduced-motion`) | a live agent is in a turn |
| `failed` | red square | the agent's last turn ended in an error and nobody has written since |
| (none) | no dot | quiet |

Precedence: approval, then running, then failed (an agent that works again is running, not failed).

## Where the data comes from

`GET /api/chat-threads` (and the `threads` the page boots with) go through `_list_threads` in
`routes/chat.py`, which adds `state` to each thread:

- **Live agents:** `ctx.agent_chats.for_thread(id)`: `pending` permissions → `approval`, `busy` → `running`.
  This is in memory: a Baton restart ends the agent, so the dot goes away with it.
- **Failed:** the new column `chat_threads.failed` (migrated in `db.py`, default 0). `_sync_agent_thread`
  sets it when a turn's events contain an `error`; `ChatHistory.append_message` clears it when the
  owner's message is saved (and the sync clears it for an error followed by a queued message).
  `set_failed` does **not** change `updated_at`: failing is not activity, so the time and place
  in the list stay as they were. It is a column and not an in-memory flag because an agent that
  crashes is closed straight away and would otherwise lose its red dot at once.
- **Local model:** its turn runs in the browser, so the server cannot know. `chat.js` calls
  `sidebar.setState(threadId, "running")` from `setBusy`; this shows only on an already saved
  conversation (a new one is saved when its first turn ends) and only on this page.
  A local model has no `approval` or persisted `failed` state.

## Freshness

While any listed thread is `running` or `approval`, the sidebar refetches every 5 s (skipped in
a hidden tab, while a delete waits for its Undo, and while a name is being typed, so the list is
never redrawn under the owner).

## Checks

- `tests/test_gn114_chat_list.py`: states for live fakes, failed set/cleared, sync of an error,
  the migration, strings in both chats.
- `tests/test_chat_list_state_browser.py` (opt-in, `BATON_VISUAL_SMOKE=1`): both chats, desktop
  and phone (360 px): groups, dots, times, no row overflowing.
