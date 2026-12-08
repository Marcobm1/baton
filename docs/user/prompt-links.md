# Prompt links into chat (GN-168, 2026-12-08)

`/chat?agent=…&folder=…&prompt=…` opens a chat with `prompt` already in the box.

- The text is cleaned (control characters dropped) and capped at 2000 characters
  (`baton/prompt_links.py`); a note says "Read it before sending".
- It is **never sent** by the link, and a link cannot set the permission mode (there is
  no `mode` parameter). Only known agents are accepted; `folder` only selects an entry
  that already exists in the folder list.
- A link opened on an existing chat (`thread=`) does not overwrite what is there.

Where Huo makes these links itself:

- **Telegram failure reports** end with "Ask in chat" (Claude Code, the failure written as a
  question, 500 characters at most). Only when a public address is set; a localhost link is
  no use from a phone.
- **The share target** (`/share`) shows "Ask in chat" beside the note, opening a chat with
  the shared text instead of a task. The link is built on the server from the shared text,
  never taken from the query.

Tests: `tests/test_gn168_prompt_links.py`.
