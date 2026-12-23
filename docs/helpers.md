# Helpers (HX-108)

A helper is an agent with a job of its own: "review my pull requests", "look after the docs". It has a name, a job, an
agent with its model and its project, what it asks him, what it remembers and its conversations. The page is `/helpers`
("Ayudantes"). In the code one is an **aide**, because "helper" already names the subagents of a conversation (`chat_helpers.py`).

Marco asked on 2026-12-23 whether the bots of [Orca](https://github.com/stablyai/orca) would suit Huo, read the plan and said to begin.

## How it works

- **The job** is a text he writes, up to 4,000 characters. It goes in front of the first message of each of its
  conversations, after his notes and before his words (`aides.block`, `_with_start` in `routes/chat.py`). The Context tab
  shows it before it goes and keeps what went. Changing it changes the next conversations, not the open ones.
- **What it remembers** is one more note of `chat_notes.py` (`<data dir>/notes/aides/<id>.md`), with the same rules: the agent
  proposes a line (`NOTE-PROPOSAL:`), only his click keeps it ("Keep it for Reviewer"), and a file that changed outside Huo is not sent until
  he reads it. The helper a line is kept for is the one of that conversation, looked up on the server and never taken from the page.
- **Its conversations** are ordinary ones with a mark (`chat_threads.aide_id`). A fork, a handover, another agent that
  goes on with it and the chosen answer of a comparison are of the same helper (`chat_list.along`). Deleting the helper leaves them in the list.
- **How each one stands** is worked out by Huo (`aides.stands`), not noted by the agent:

  | Place | What puts it there |
  | --- | --- |
  | Needs you | it asks for permission or asks something, failed, or stopped at its limit |
  | Working | its agent is at work |
  | Waiting | something it started is still going, he put it off, or its pull request is open |
  | Done | the rest, and the ones he said are done |

- **Permissions** are those of any conversation: each helper says what it asks him, "Everything" when it is made. A helper gives no more
  than what he could choose by hand, and saving one starts nothing.
- **The list of conversations** has a section with one folder for each helper, with "+" to begin one. What needs him still goes first.

`GET /api/aides?id=` gives all of them and the whole of one; `POST /api/aides`, `/{id}/memory` and `/{id}/delete` need the token.
A memory is saved with the hash of what he read, so an older page never writes over a newer line. At most 20 helpers.

## What is of Orca and what is not

Read at `624c6c4` (`src/main/bots`, `src/shared/bots`, its docs), MIT, Copyright (c) 2026 Lovecast Inc. The idea is theirs: a named agent
with a job, a memory and its threads. No code was copied.

| Orca | Huo | Why |
| --- | --- | --- |
| The bot keeps the state of its work, by commands it is told to run | Huo works it out | An agent that forgets, or a page it reads, cannot make the list say something else |
| It writes its memory by itself | It proposes and he decides | What one conversation reads would reach all the next ones |
| All permissions when it is made | "Everything" is asked when it is made | The same as any new chat |
| Looks around by itself every four hours, on when it is made | Off until he turns it on (HX-110) | It spends his quota and reads things from outside |

Left out: Slack, Linear and mail, rooms where several bots talk, mascots and avatars.

## What comes next

HX-109 (they work by themselves), HX-110 (they propose, and he starts or dismisses) and HX-111 (six to begin from):
[notes](task-notes.md#hx-109).
