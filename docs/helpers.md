# Helpers (HX-108 to HX-134)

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
- **It proposes** (HX-110) and **works by itself** (HX-109): see below.
- **The list of conversations** has a section with one folder for each helper, with "+" to begin one. What needs him still goes first.

`GET /api/aides?id=` gives all of them and the whole of one; `POST /api/aides`, `/{id}/memory`, `/{id}/look`, `/{id}/proposals/{one}`, `/{id}/times`, `/{id}/times/{one}` and `/{id}/delete` need the token.
A memory is saved with the hash of what he read, so an older page never writes over a newer line. At most 20 helpers.

## Its skills (HX-121)

How a thing is done, apart from what its job is: up to six, each with a name and up to 12,000 characters, 24,000 among them. In the form, "Write one" or
"Copy one of yours", from the ones Claude Code and Codex have on this computer.

- **A copy, not a link.** What he reads in the form is what the helper has. If the skill of his folder changes, or a project brings another of the same
  name, the helper keeps what he chose. One that is too long is not cut: it says so, and he writes the part he needs.
- **They go whole, after the job** (`aides.block`), in front of the first message of each conversation, those that begin by themselves and its looks included. The Context tab counts
  them apart ("Skills"). They work with the four agents, because they are text and not the skills of one program.
- **A skill that calls scripts of its own folder** does not work as a copy: only its text comes. For that the agent has its own skills, which it still uses.
- **The six to begin from bring one each**, and the cards of the chat up to three, written for that job. A card shows them, folded, before "Create".
- They give no permission: the helper asks him what it asked before.

## By itself (HX-109)

On its page, "Schedule": what he tells it, and when.

| When | What happens |
| --- | --- |
| **At a time** | On the days and at the times he chose, a new conversation of that helper begins with those words. |
| **A pull request (or an issue) is opened** | The same for each new one in the repository of its project, with what was opened under his words. Looked at once a minute. |
| **A pull request is merged** (HX-122) | The same for each one that is merged, whoever pressed it. |
| **The checks of the main branch fail** (HX-122) | One for each commit, with the names and the addresses of the checks that failed. It waits for the others to end, half an hour at most. What he cancelled did not fail. |
| **A task of its project ends** (HX-122) | One for each task of Huo, done or failed, with its title, its pull request and what its agent said. Not the ones he cancels, nor one that stopped at its limit and will go on. |

There is no second clock: each one is a message of [Scheduled](recurring-tasks.md) with a mark (`recurring_templates.aide_id`), so what holds those holds these.
A time missed by more than 10 minutes is skipped, one at a time, it waits for quota, three failures in a row switch it off and he is told, and there is a most per
week. They are on that page too, and "Edit" there leads to the helper. What is its own:

- **The helper decides who and how free.** The agent, model, project and what it asks him are read from the helper at each run
  (`_row_template`), never kept apart, so changing the helper changes what it does by itself. Deleting it deletes them.
- **What somebody else opened is data, and there it asks him about everything**, even if the helper asks nothing (`recurring._careful`). A public repository lets anyone
  open a pull request, and its text could carry orders. What he opened himself, his agents' pull requests included, goes as free as the helper is. **Merging it does not make it
  his:** the text is still of who wrote it. A task counts as his unless it came from an issue (`Task.untrusted`), and what is in his main branch is his.
- **What goes to the agent** (`hooks.opened`): his words, the number and the address, and how to read the commits without changing the branch of the folder. The title, the author,
  the branch and the text, or what the agent of a task said and the names of the checks, go inside the same mark as the calls from outside. The page shows his words, the number, the title and the address.
- **Once each.** What began one, or was left out, is known by its number for seven days. One that could not start is tried again ten minutes later, not every minute.
- **It does not feed itself.** A pull request that one of its own conversations follows, opened or merged, begins nothing (`aides.opened_by`), nor does a task that one asked for (`asked_for`). One it opened from a terminal, which Huo does not
  follow, would: the most per week is what stops that.

Left out: "every so often" (up to twelve times a day are enough here; Scheduled has it for messages), a copy of its own for each pull request
(they fill the disk, and reading needs none), and a look that begins because of something: a look proposes, and here there is one thing to do.

## What it proposes (HX-110)

"Look now" on its page: the helper reads the project and answers with at most five things worth doing, each with why. "Start" opens a conversation of it with
the message already in the box, and he reads it and sends it. "Dismiss" takes it away for good, with an undo, and a folded list to bring one back.

- **It cannot change anything** (`aide_looks.py`, `routes/looks.py`). A look is the read-only session of "Ask aside" and of the comparisons: what needs permission is declined, his MCP
  servers are not given to it, and neither a conversation nor a session is saved. Only Claude Code and Codex have one, so the others cannot look, and the page says so.
- **Where:** in its container, as any conversation that asks. If that is not ready it says why and offers "Look on this computer"; it never goes there without his word.
- **What it is given:** its job and what it remembers, what is open in its repository on GitHub (read by Huo, in the frame of what comes from outside), its own conversations of
  these days, and what it proposed before, with what he did about it.
- **What it answers is data.** `parse` looks for a list and keeps four fields of each one, with limits and without hidden characters or keys. A link stays only if it leads to its own
  repository. An answer with no list in it leaves what there was and says so. Nothing it says starts anything: the text goes to a box he sends from.
- **What he dismissed does not come back.** It is told so, and then what it says is compared with that by its words (`same`), because being told is not a promise. Two addresses or two
  numbers are two things. What he started can be proposed again after thirty days: the checks of `main` can fail twice.
- **The list is that of the last look.** What it does not propose any more goes, and one that is still there keeps its place in what he decided.
- **By itself: off.** In "Schedule", "Looks and proposes" at the times he chooses, with something to look at or with only its job. It is the same kind of row as the rest
  (`recurring_templates.look`), so three failures in a row switch it off too. It never looks because something was opened: for that there are conversations.
- One look at a time of each helper, fifteen minutes at most, and it can be stopped. A restart of Huo in the middle loses it and nothing else.

Nobody is told when a look ends: the list of helpers says "3 proposals". If he misses a notice, that is one line in `notify.py`.

## What is of Orca and what is not

Read at `624c6c4` (`src/main/bots`, `src/shared/bots`, its docs), MIT, Copyright (c) 2026 Lovecast Inc. The idea is theirs: a named agent
with a job, a memory and its threads. No code was copied; some words of what a look is asked are after `bot-look-around-prompt.ts`.

| Orca | Huo | Why |
| --- | --- | --- |
| The bot keeps the state of its work, by commands it is told to run | Huo works it out | An agent that forgets, or a page it reads, cannot make the list say something else |
| It writes its memory by itself | It proposes and he decides | What one conversation reads would reach all the next ones |
| A suggestion is sent when he starts it | It waits in the box | What was read on GitHub may have written part of it, so he reads it first |
| All permissions when it is made | "Everything" is asked when it is made | The same as any new chat |
| Looks around by itself every four hours, on when it is made | Off until he gives it a time | It spends his quota and reads things from outside |

Left out: Slack, Linear and mail, rooms where several bots talk, and a picture of his own for a bot.

**What it finds by itself is told once (HX-116).** A look at one of its times ends with nobody watching, so when something new comes of it he
gets one notice with its name, how many and the first three; pressing it opens its page. It is news of a chat: the same switch, mutes and
quiet hours. What was already on the list, a look that finds nothing and one he pressed himself say nothing.

## How it looks (HX-112)

Marco asked for the look of Orca's bots, dressed as the rest of Huo, professional and plain. What was copied is the layout, read from its
panel (`BotPanelHeader`, `BotPanelSection`, `BotItemRow`, `BotUpNextSection`) and its style guide; the code is Huo's.

- **In the chat**, three places at once: the helper with how it stands in the side list, its conversation, and its home in the panel on
  the right (the **Helpers** tab, `workbench-aide.js`; pressing its name over the title opens it). The panel follows the conversation.
- **Its home** (`aide-home.js`) is one piece for the panel and for `/helpers`: its mark, its name over how it stands, and parts under small
  headings that fold: needs you, working, waiting, proposals, done, by itself, its job, what it remembers. What he folds stays folded.
- **Rows** are one line of 32 px: how it stands, the title, the pull request, the time. **Colour is only for a state**; the one filled button is "New conversation".
- **What is written has a page**: the job and a schedule open `/helpers`, so that a form is never squeezed beside a conversation.

On the corner of its picture, a dot when it needs him and a ring while it works.

## Its picture (HX-115)

Marco asked for pictures as cute as those of Orca's bots. Huo has a family of its own, twelve animals drawn as one set, and the first is
a flame, as the logo. None is Orca's: its sea animals are part of how that app is known, even if their licence allows copying them.

- `aides.FACES` has the names and `baton/static/faces/<name>.webp` the pictures: 192 px, transparent, about 9 KB each. They were
  drawn on one sheet by ChatGPT's image tool from a written brief, and cut from it. A fine cream rim, half clear, keeps the dark line
  of each one apart from a dark page; on a light one it is not seen. The column of the
  database is still `icon`; a name it does not know (an icon of before) reads as the first picture.
- `HuoIcon.face(name)` draws one, in the list, on its page, in the form, over a new chat and in the top bar. Its text for a screen
  reader is empty because its name is always written beside it; in the form each choice says which animal it is.
- **Only a helper has one.** The agents (Claude, Codex, Gemini) keep their logo, so a picture always means "one of your helpers".

## Recommended in the chat (HX-120)

Marco asked on 2026-12-23 whether he could write "recommend me a couple of helpers" in the chat and get a button that makes them, chosen
for his projects. He writes it to Claude Code, Codex, Gemini or OpenCode, in any message, and each helper of the answer is a card: its picture, its
project, why, its job, a schedule and "Create". "Recommend me" on the page of helpers opens a new chat with the question in the box.

- **When:** some patterns over his own words, in the two languages (`aide_cards.asked`). Never those of another agent, a schedule or a call from outside. "A helper
  function" is code and does not count, and if it still gets it wrong the agent is told to pass over it.
- **What the agent is told** (`routes/aide_cards.brief`): each project with what its `STATUS.md` says (summary, status, next, tasks left), **how many** pull requests, failing checks
  and issues are open, how much he has used it in 30 days, and the helpers he has. Titles and texts of GitHub are not there: anyone writes those. It goes to the
  provider of the agent he is talking to, and the Context tab shows it whole. GitHub has six seconds; after that it goes without its numbers.
- **What it answers is data** (`aide_cards.read`): a block with a JSON list, read on the server with limits and without hidden characters or keys. The page draws what the
  server read, so what is on the card is what is made. A block that is not a list is shown as it came.
- **A card makes nothing until he presses it**, and then with the rules of the form. The agent decides neither what the helper may do without asking ("Everything", always)
  nor who does it (the agent of that conversation), and what it would do by itself is off until he ticks it or asks for it (below). "Change" edits the name, the project, the job
  and the hours on the card.
- **Once each:** the helper keeps the conversation and the card it came from (`aides.origin`), so after a reload, or on another device, the card says "Created" and leads to it. If
  he deletes the helper, he can create it again.

**With its skills and its hours (HX-123).** Marco asked whether he could say "recommend me the skills and the hours too" and get the helper made with them.

- **He says it in his message.** Then every card brings at least one skill and what it does by itself: up to three things, each at its days and hours or when something happens. Hours
  he says are kept; with none, the agent chooses the ones that suit the job.
- **They come ticked only because of his own words** (`aide_cards.wants_hours`, read by the server in the messages he wrote before that answer, back to where he asked). The agent, or
  something it read, cannot tick them. "Without a schedule" leaves them off, and the last that he says of it counts. The card says why they are ticked and that it spends quota, and
  nothing exists until he presses "Create". Without those words they are there, not ticked, as before.
- **Missing it costs him a tick**, and a wrong one is a tick he sees, so the patterns ask for a wish: "I waste hours on this" is not one.
- **In "New helper"**, "Let an agent complete it" under the job takes what he wrote (and the project, if he chose one) to the chat, in the box, and he sends it. It is a way in and not a
  second machine: the same cards, the same rules. It is not there for a text too long for a link (2,000 characters).
- **All or nothing:** if one of its schedules cannot be kept, neither the helper nor the others are made.

Left out: the chat with a local model (its answers do not pass through the server in the same way), and a tool with which the agent makes them itself: then what it reads could make one.

## Changed in the chat (HX-134)

"Give Reviewer a skill to read migrations, and let it look every morning at 9". He says it to any agent, or to the helper itself in one of its conversations ("do it every
morning"), and the answer brings a card with one row for each thing that would change: the job, a skill, what it does by itself. Each row has a box to leave it out, the
text it would have and the one it has now. "Apply" does it, and "Undo" puts it back. "Change it by talking", in the form of a helper, is the way in from its page.

- **When** (`aide_changes.meant`): his words name a helper of his, or speak of "my helpers", with a verb of change, a skill, or hours. In a conversation of a helper it needs no name.
- **What the agent is told**: that helper whole (job, skills, what it does by itself with its ids), because what changes is written whole. Of the others, nothing.
- **What a card may change**: the job, up to three skills, up to three things that it does by itself, and what it must lose. Not its name, its project, who does it, **nor what it asks
  him**: that is his, on its page. One that says what is so already is no card.
- **Only where he had asked** (`routes/aide_changes.found`, in his last twelve messages before that answer). A new helper asks him everything, but one he has can be free to do anything, so a
  page the agent read must not be able to put a button there that rewrites its job. The press looks at it again.
- **Hours come ticked** only if his words asked for them, as on the cards of new ones.
- **All of it or nothing**, and once: the card remembers that it was done (`aide_changes` in the database, with what the helper had), so it says "Changed" on his other devices too.
- **Undo** does not write over what he changed later: then it says so, and he does it on its page.
- Its open conversations keep the job they began with, as when he changes it in the form.

Left out: changing the hours on the card (he says another one, or edits it on its page), and doing it from Telegram, where there are no cards.

## Six to begin from (HX-111)

On the empty page and in "New helper": PR reviewer, CI failures, Docs, Dependencies, Project briefing and Unreviewed work.
They are in `baton/aide_starts.py`, in the two languages: a job is longer than a text of the page, and its reader is an agent.

- **Choosing one saves nothing.** It fills the form in his language, and he changes it and saves it, or leaves without being asked.
- **Another one changes only what he has not written.** His name stays, and a box he empties is filled again.
- **Each one says what it is not to do without him** (comment, merge, delete, install). That is a request to the agent; what stops it is what
  the helper asks him, which is "Everything" when it is made.
- **None brings a time or a look.** Those are added on its page, so that nothing works by itself because a template said so.
- A new helper begins with the agent he starts his chats with, and without one, with that of his latest conversation (`usual`). It was the first of the list, OpenCode, which cannot be saved without a model.

The six kinds are after the catalogue of Orca (`bot-template-catalog`, 24 of them); the texts are written for Huo. Of the other eighteen,
some need Slack, Linear, mail or a calendar; the rest (release notes, triage of issues, a security check) he can write in the same form when he wants one.
