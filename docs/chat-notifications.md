# Telegram lines for chats and a timed mute (GN-158)

Only waiting approvals reached Telegram from a chat before. Now one line is sent when:

- a **turn of 2 minutes or more** ends and **no page holds the chat's event stream open**
  (`chat_notify.viewing` wraps `/api/agents/{id}/events`; a phone that sleeps drops the
  stream, so the line goes out);
- a **goal** is met (`GOAL-DONE`) or stops because it needs the owner (blocked, a step for
  him, an approval, the turn cap, quota or an error). A goal that ends because he wrote, or
  because the chat was closed, stays quiet, and the turns inside a goal send nothing;
- the account's **usage limit** hits (sent once; the goal's own "error" stop adds no second line);
- the **pull request** a conversation follows changes (HX-67, [pull-requests.md](pull-requests.md)), when no page shows that conversation.

A line has the agent, the folder, the minutes, the first 200 characters of the last answer
and a link to `/chat` (`BATON_PUBLIC_URL` when set).

Rules, all from the GN-117 settings (`notify_preferences.py`):

- the new **Chats** checkbox, the task mode (a goal that stopped, and the usage limit, count as
  failures; "Off" silences everything), quiet hours (failures stay audible unless the owner chose
  otherwise);
- the repo is the chat's `folder_key` when it looks like `owner/repo`; a chat in another folder
  is never muted by repo.

**Timed mute.** Next to the permanent list, `/settings` has "Mute for 2 h", "Mute until
tomorrow 08:00" (next 08:00 in the quiet-hours zone) and "Unmute". It is stored as
`muted_until` lines (`owner/repo <unix seconds>`); lapsed ones are ignored and dropped on the
next change. It silences task reports and chat lines alike, and saving the settings form
keeps it.

Why a stream counter and not a timestamp: it is exact at the moment the turn ends, with no
guess about how long since the page last polled. Left out: per-chat mutes, and a mute for
approvals (those always sound).

Since HX-59 a short turn is told too, only to the devices that get [Huo's own notices](own-notices.md).
