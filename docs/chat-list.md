# Chat list: time and state (GN-114, 2026-12-04)

The conversation list, on every page but Learn's since [HX-126](design.md#one-frame-hx-126-2026-12-24) (`static/thread-list.js`;
a chat starts it with what is open, any other page as plain links), answers two questions without opening a thread:
*when did it last move?* and *does it need me?* Idea from T3 Code (`Sidebar.logic.ts`), see the
[review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121). It builds on [GN-115](chat-polish.md).

## Keyboard navigation (HX-142)

Search, grouping and project filters share one row since [HX-144](design.md#content-first-hx-144-2026-12-27).
Tab moves through them in that order. The native selector offers date, project or archive.
In a narrow list the clock, folder or archive icon identifies the current choice.
In a dated list the first line is always the title and agent. The second keeps the project, branch,
status and age together. Hover and keyboard actions leave the live status visible.

In the search field, Down focuses the first visible result. If recent searches are open they get Down first.
A key pressed while a new query is pending waits for its results. Typing again or leaving the field cancels
that move. The arrow keys skip folded groups. Up at the first result returns to search. Enter on a link
uses the same action as a click.

Escape returns from a result to the field, clears a query there and finally closes a phone drawer. F6 and
Shift+F6 skip a closed drawer even while it slides off screen. See the [request and redraw checks](performance.md#conversation-list-hx-142-2026-12-26).

## What a row shows

- **Group header:** Today / Yesterday / Earlier, by the browser's calendar day (not 24-hour
  windows). The list is already newest first, so each group is contiguous.
- **Relative time** (`<time>`, right of the title): `now`, `5m`, `3h`, `2d` from `updated_at`.
  The clock updates in place once a minute. A new local day moves the rows into their new groups.
- **State** (HX-104, what Marco likes most of T3 Code's list): a drawing, a word and, while something goes on, for how long. It takes the place
  of the time. The colour is never the only cue: each state has its own drawing, with a name.

| `state` | Word | Drawing | Meaning |
| --- | --- | --- | --- |
| `approval`, `question` | Needs you, Asks | amber shield, amber question mark | a live agent waits for the owner |
| `running` | Working 43s | blue dashed ring, turning slowly (still under `prefers-reduced-motion`) | a live agent is in a turn; the time is that of the turn |
| `waiting` | Waiting 4m | grey dashed ring with a dot | its agent is still, and something it started goes on (`waits`): a subagent, a task, or the checks of the pull request it follows. The time is since its last answer |
| `limit`, `failed` | Limit, Failed | amber, red mark | the last turn ended so and nobody has written since |
| (unread) | Done | green check | it answered and he has not opened it, on [any of his devices](inbox.md#seen-is-one-state-for-all-his-devices) (GN-157, HX-127) |
| (none) | the time | none | quiet |

Precedence: what asks him, running, limit or failed (until he has opened it), waiting, unread. *Waiting* wins over *Done* on purpose: "Done" says there is
nothing left but to read it.

What works or waits steps back (grey title, its logo softer); what has something for him is in full ink and a bit bolder. It is done with colours that pass the
contrast, not with the opacity of the row: at 74 % the words of Paper were 3.8:1.

**Helpers** (HX-108): a section with one folder for each of [his helpers](helpers.md), after his groups. A conversation that needs him, one he pinned and one in a
group stay where they were; the rest of a helper's go in its folder and nowhere else.

## Where the data comes from

`GET /api/chat-threads` (and the `threads` the page boots with) go through `_list_threads` in
`routes/chat.py`, which adds `state` to each thread:

- **Live agents:** `ctx.agent_chats.for_thread(id)`: `pending` permissions → `approval`, `busy` → `running`.
  This is in memory: a Baton restart ends the agent, so the dot goes away with it.
- **Waiting** (HX-104): `helpers_running(chat)`, `TaskStore.chats_with_work()` and `pull_watch.checking()`, which reads what the last look at GitHub saw: the list
  asks nobody anything. A conversation he put away as done comes back for its own agent or a subagent, not for a check or a task.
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

While any listed thread is `running` or `approval`, or waits for a subagent, the sidebar refetches every 5 s; the rest, once a minute (skipped in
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
| **Only some projects** | The filter beside the grouping selector. A copy of a project counts as it. |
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

- `tests/test_hx104_his_favourites.py`: what waits and since when, the words, the drawings and the contrast in both looks, light and dark, computer and phone.
- `tests/test_hx91_list.py` and `tests/test_hx91_pages.py` (with a browser).

- `tests/test_gn114_chat_list.py`: states for live fakes, failed set/cleared, sync of an error,
  the migration, strings in both chats.
- `tests/test_chat_list_state_browser.py` (opt-in, `BATON_VISUAL_SMOKE=1`): both chats, desktop
  and phone (360 px): groups, dots, times, no row overflowing.
