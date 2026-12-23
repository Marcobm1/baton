# Helpers (HX-108, HX-109)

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
- **By itself** (HX-109): see below.
- **The list of conversations** has a section with one folder for each helper, with "+" to begin one. What needs him still goes first.

`GET /api/aides?id=` gives all of them and the whole of one; `POST /api/aides`, `/{id}/memory`, `/{id}/times`, `/{id}/times/{one}` and `/{id}/delete` need the token.
A memory is saved with the hash of what he read, so an older page never writes over a newer line. At most 20 helpers.

## By itself (HX-109)

On its page, "Schedule": what he tells it, and when.

| When | What happens |
| --- | --- |
| **At a time** | On the days and at the times he chose, a new conversation of that helper begins with those words. |
| **A pull request (or an issue) is opened** | The same for each new one in the repository of its project, with what was opened under his words. Looked at once a minute. |

There is no second clock: each one is a message of [Scheduled](recurring-tasks.md) with a mark (`recurring_templates.aide_id`), so what holds those holds these.
A time missed by more than 10 minutes is skipped, one at a time, it waits for quota, three failures in a row switch it off and he is told, and there is a most per
week. They are on that page too, and "Edit" there leads to the helper. What is its own:

- **The helper decides who and how free.** The agent, model, project and what it asks him are read from the helper at each run
  (`_row_template`), never kept apart, so changing the helper changes what it does by itself. Deleting it deletes them.
- **What somebody else opened is data, and there it asks him about everything**, even if the helper asks nothing (`recurring._careful`). A public repository lets anyone
  open a pull request, and its text could carry orders. What he opened himself, his agents' pull requests included, goes as free as the helper is.
- **What goes to the agent** (`hooks.opened`): his words, the number and the address, and how to read the commits without changing the branch of the folder. The title, the author,
  the branch and the text go inside the same mark as the calls from outside. The page shows his words, the number, the title and the address.
- **Once each.** What began one, or was left out, is known by its number for seven days. One that could not start is tried again ten minutes later, not every minute.
- **It does not feed itself.** A pull request that one of its own conversations follows begins nothing (`aides.opened_by`). One it opened from a terminal, which Huo does not
  follow, would: the most per week is what stops that.

Left out: "every so often" (up to twelve times a day are enough here; Scheduled has it for messages), a copy of its own for each pull request
(they fill the disk, and reading needs none), and starting when checks fail.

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

HX-110 (they propose, and he starts or dismisses) and HX-111 (six to begin from): [notes](task-notes.md#hx-110).
