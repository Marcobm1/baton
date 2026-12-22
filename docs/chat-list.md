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

## In his hands (HX-91)

| What | How |
| --- | --- |
| **Working** | What is in a turn is a section of its own, after what waits for him. |
| **Done** | The check on a row, its menu, several at once or a drag. It goes to *Done*, at the foot of the list, folded. Writing in it brings it back; a search finds it. It is not *Archived*, which leaves the list. |
| **Done by itself** | When the pull request it made is merged or closed. Not the pinned ones, those put off, those at work or waiting for him, nor one where he wrote after it ended. One can be told to stay (*Never put it away by itself*); Settings > Conversations turns it all off. |
| **Groups** | A name and an icon. From the menu, or dropping one on another group. A group with nobody in it goes away. |
| **Order** | *Move up* and *Move down*, or the mouse: the pinned ones, the groups and the projects. The rest keep going by their latest, or the list would stop saying what is new. |
| **Only some projects** | The folder beside the search. A copy of a project counts as it. |
| **Another project** | *Move to another project…*: from his next message it works there, and the agent is told where it was. Its files stay where they are. *New project…* makes one there and then. |
| **Put off** | The moments the menu offers are his (Settings > Conversations), and one can wait until he brings it back. |
| **Last searches** | Under the box while it is empty. They are kept in the browser. |
| **Back and forward** | Those of the browser go through the conversations; an installed Huo has its own two buttons. |
| **Too much on this computer** | A mark at the foot while the memory (94 %), the disk (97 %) or the processor (97 %, three looks in a row) stay there. It names the conversations and tasks that hold most memory, and can close one or be hushed. |

How it knows which conversation made a pull request: the branch in which the last turn that changed files left its work (`chat_turns.made`). Every ten minutes it
asks GitHub about at most a few of those branches, and stops when the hour's allowance is low. One it follows already tells it at once.

`baton/chat_list.py` (groups, order, which ones ended), `baton/routes/chat_list.py`, `baton/snooze.py` (the moments), `baton/strain.py`, `static/chat-list.js`,
`static/settings-moments.js`.

## Checks

- `tests/test_hx91_list.py` and `tests/test_hx91_pages.py` (with a browser).

- `tests/test_gn114_chat_list.py`: states for live fakes, failed set/cleared, sync of an error,
  the migration, strings in both chats.
- `tests/test_chat_list_state_browser.py` (opt-in, `BATON_VISUAL_SMOKE=1`): both chats, desktop
  and phone (360 px): groups, dots, times, no row overflowing.
