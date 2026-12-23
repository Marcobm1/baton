# Huo's own notices (HX-59)

Telegram was the only thing that reached him with Huo closed. Now Huo itself does, on each device
that asks for it (**Machines > Notices**), as T3 Code's desktop and phone apps do.

## What goes, and to whom

Everything `Notifier` sends goes there too, with the same mutes, modes and quiet hours (at night it
arrives without a sound; an approval always sounds). Two things are only for these devices:

- **Any answer he is not watching**, not only the ones over two minutes. "Every answer" turns that off.
- **An approval or a question, at once** (2 s), when no page shows its chat. Telegram keeps its wait of
  30 s; its reminder then takes the first notice's place, without another sound (`tag`).

A press opens the exact conversation, in the window that already shows it or in one that is open. With
Huo in front of him the worker hands it to the page, which says it in a corner. Opening the
conversation removes its notice. The count of what waits is on the icon of the installed app.

**Inside the desktop or the Android app** there is no Web Push: the app asks [the feed](apps.md) of the same
notices, with the same rules (HX-95). There the card of Notices is the app's own. They are kept only while an
app has asked in the last day, and for a day.

**Sound** is a choice of each device: two notes made by the page, no file.

## How it travels, and what the service in between sees

Web Push: the browser gives an address at its maker's push service and two keys. `web_push.py` encrypts
each notice for that browser alone (RFC 8291) and signs who sends it (RFC 8292). The service sees that
this computer sent something, when, and how long it is; never the text. Telegram, for comparison, reads
its own messages.

- **The address comes from a browser, so it is not trusted**: https, and only Google's, Mozilla's, Apple's
  and Microsoft's services (`allowed`). It cannot make this computer call anything else, and no redirect
  is followed.
- **A device is tied to its session.** It keeps the seal of the access key and of the session generation.
  "Sign out everywhere", another key, 180 days, or 30 days without opening Huo there, and it gets nothing
  more. Signing out on the device removes it at once.
- **The signing key** (`web-push-key.pem`) is made once and stays in the data folder. It is not the key of
  any account: losing it only means asking again on each device.
- The page never sees another device's address, only its name.

It needs https or `localhost`, as the browsers ask. On an iPhone or iPad Huo has to be on the home screen first.
The package `cryptography` does the arithmetic; without it (an install that has not caught up) the
card says so and all else works.

## The PC stays awake for chats too

`KeepAwake` only looked at the queue of tasks, so the PC could sleep in the middle of an answer or of a goal.
Its `busy` is now "a task runs, or an agent works in a chat, or its goal goes on between two turns".

## Left out

Allow and Deny on the notice itself: some phones run them without unlocking. Telegram has them, in a
chat only he reads.

Tests: `tests/test_hx59_notices.py` (the example of RFC 8291, a push service that is not one, the page).
