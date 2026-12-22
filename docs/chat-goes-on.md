# A chat goes on (HX-76, 2026-12-22)

Code: `baton/chat_kept.py` (what each chat is in the middle of), `baton/chat_revive.py` (open one again
without a page), `baton/static/chat-kept.js`. Tests: `tests/test_hx76_goes_on.py` and
`tests/test_hx76_goes_on_browser.py` (a page that stays open while Huo restarts).

## Before this

An update restarted Huo in the middle of a chat's turn: it waited for tasks, debates and terminals, not for
chats. The turn ended there, what the agent had said in it was not saved, and the messages waiting behind it
and a goal were gone. An answer that ended with no page open was only saved when a page asked for it.

## What is kept

One thread (`Keeper`) follows the events of the open chats. It saves each answer when its turn ends, and
keeps one row per chat in `chat_midway` while there is something under way: the turn, what the agent has said
so far (every 15 seconds, for a power cut), the messages waiting, the goal and how much of it is used. The row
goes when nothing is left. Messages that waited in a chat whose agent closed are still there when he opens it:
they are held until he sends one.

## After a restart

1. An update waits while an agent works in a chat. One that begins during the tests has three minutes to end.
2. When Huo starts, each row with a turn is a turn that was cut. The chat opens again with its own session,
   folder, permissions, queue and goal. Its agent is told that it was cut, and to check first whether the step
   it was on already happened. A line in the chat says so; an open page follows it without a reload.
3. A chat in a container waits for Docker, 15 minutes at most.

It waits for him instead, with the reason, a **Go on** button and a notice, when:

- the switch of interrupted tasks and chats on `/machines` is off;
- it was already taken up twice in half an hour (a turn that brings Huo down must not do it forever);
- its agent keeps no session (OpenCode, Gemini), or the session or the folder is gone.

An approval that was waiting is asked again by the agent. Nothing here ever answers one.

## An agent that closes

An idle agent closes after 30 minutes. The next message now opens the chat again by itself with its own
session, its permissions and its place. Before, that message failed the first time, and a chat begun on
that same page went on with a new session and the old one as text. **Restart the agent** (in the chat's menu, or
`/restart`) ends its program by hand, for one that got stuck.

## By themselves, if he asks

Three choices in Machines, under Conversations, all off at first:

- **Go on after a usage limit.** The same wait as "Send at 14:00" ([usage-limit.md](usage-limit.md)), without
  the press. A turn that had got somewhere goes on from there; one that had not sends his message again.
- **Compact from 70, 80 or 90 % full.** Right after an answer, with nothing waiting and no goal. One that frees
  nothing is said once and not tried again in that chat.
- **Compact before the cache goes cold.** Claude Code only, from 200k tokens, about two minutes before its
  program closes for being idle ([chat-cold-cache.md](chat-cold-cache.md)). It uses quota for the summary.

## Left out

- The answer of a subagent that was running in the background: its agent is told it ended.
- A chat with a local model: the page itself holds its turn.
