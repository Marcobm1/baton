# Settings: one page for all of them

`/settings` has every setting of Huo in sections, with a search box over them. Before
2026-12-22 most were at the bottom of `/machines`, some only in `.env` and some nowhere; `/machines`
keeps the alerts and the computers. A link to one of the old places still arrives.

| Section | What it has |
|---|---|
| General | Language (of Huo and of this device), keeping the PC awake, going on after a restart, places per agent |
| Appearance | Paper or Night, colours by day and by night, contrast, sizes, widths, letters, movement (**kept on each device**) |
| Agents | Versions, updates, models, what new chats and tasks start with ([machines.md](machines.md)) |
| Conversations | The small choices of the chats |
| Projects | The folders of the chats and what each one starts with ([chat-projects.md](chat-projects.md)) |
| MCP servers | [Tools for every agent](mcp-servers.md), written once |
| Notices | This device's own notices, and Telegram |
| Access and security | Signed-in devices, API tokens, [other agents in the conversations](outside-agents.md), agent guard |
| Storage | What Huo keeps on the disk, old folders of tasks, the history of tokens, unused space |
| Updates | The version that runs, what the last ones brought, restart, licences |
| Diagnostics | The last 24 hours, the programs, the log, background errors, flaky tests |

On the phone the sections are first a list. Each row has an address (`/settings#own-chat_names`), and
Ctrl+K finds them by their name or by what they say.

## Language

`BATON_LANG` is the one Huo starts with. The choice on this page goes before it, holds at once (pages,
notices, Telegram) and after a restart. It is kept in the database (`own_language`), and the watchdog
reads it too.

## Appearance is of each device

The choices are in the browser (`localStorage`, `baton-type`), so a phone can have large text and the
PC a wide conversation. They are attributes of `<html>` put there before the first paint, and
`static/style.css` says what each one does: the size of the pages moves `rem`, and the sizes of the
conversation and of the code move the `--fs-…` steps inside them.

## The log

`~/.baton/baton.log`, the last 3 MB, latest first. A failure with its traceback is one entry. Before a
line leaves for the page `secret_scrub` hides what looks like a key and the home folder becomes `~`;
what the search looks into is that same text, so searching cannot tell what a hidden key was. The
requests of the page itself are left out unless he searches for them. It needs the session: the read-only
API tokens do not open it.

## The programs

What Huo opened, each with all it opened in turn, and whose it is: a task, a chat, a local model, or
nobody. **Only one of nobody can be ended here** (press twice): the others are stopped where they
belong. The number of a program is checked together with the time it began, because the system gives the
same number to another one later. Below, what uses the computer most apart from Huo, only to look at.

## Unused space

What is deleted from an SQLite file leaves its place empty in it. "Give it back" runs `VACUUM`; if the
database is in use it says so and nothing changes.

## In the code

`baton/routes/settings.py` (the page, its sections and the index for Ctrl+K: a row that is added goes
there too, and a test checks it), `baton/diagnostics.py`, `static/settings.js`, `static/settings.css`,
`static/theme.js`. The forms keep their addresses under `/machines/…`.
