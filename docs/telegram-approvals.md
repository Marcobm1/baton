# Allow once / Deny from Telegram (GN-139, 2026-12-07)

An agent chat in Confirm mode asks before it runs a command or edits a file.
When the question waits more than 30 seconds, Telegram gets a reminder
(`Notifier.notify_permission`). Now that reminder carries two buttons,
**Allow once** and **Deny**, so the owner can answer from the phone without
opening `/chat`.

Code: `baton/telegram_approvals.py`; wired in `baton/web.py` and
`baton/notify.py`. Tests: `tests/test_gn139_telegram_approvals.py`.

## How a press reaches Baton: long polling, not a webhook

Telegram can deliver button presses in two ways:

| Way | What it needs | Chosen? |
| --- | --- | --- |
| Webhook (`setWebhook`) | Telegram calls a public HTTPS address of Baton | No: Baton would need a port open to the internet |
| Long polling (`getUpdates`) | Baton calls Telegram and waits up to 25 s for news | **Yes** |

With long polling every connection goes out from Baton, like the messages it
already sends. Nothing new listens on the network.

The poller runs only while a button can still be pressed. With nothing
waiting, the thread sleeps and never touches Telegram. It asks only for
`callback_query` updates, so text messages to the bot are not even fetched,
unless he turned on [writing from Telegram](telegram-write.md) (HX-128): then it
polls all the time and asks for messages too.

What is lost: a press is handled when the current long poll returns (at once
when it arrives, since Telegram answers the waiting call), and only one
program may call `getUpdates` for the same bot. If another tool polls the
same bot, Telegram answers HTTP 409 and Baton logs it; give Baton its own bot.

## Security rules

- **Only the owner's chat.** A press counts only if its message is in
  `BATON_TELEGRAM_CHAT_ID`. In a private chat (positive id) the person pressing
  must also be that user, so a forwarded keyboard does nothing. In a group
  (negative id) any member of that group may answer. Presses from elsewhere
  are ignored without a reply.
- **One random token per button.** The button carries `a:<token>` or
  `d:<token>` (16 random bytes), never the chat or permission id or any
  command text. The token is bound to one pending permission of one
  conversation *and* to one answer: the Deny token cannot be turned into an
  Allow by changing its prefix.
- **Single use.** Pressing either button burns both tokens. A replayed press
  gets "This button no longer works".
- **Short-lived.** A token expires with its permission (10 minutes today) and
  never lives more than an hour. Tokens are kept in memory only: a restart
  forgets them, as it ends the conversations they belong to.
- **Checked again on use.** The answer goes through the same `chat.answer()`
  as the web page. If the question was answered on `/chat` first the press
  says "Already answered"; if it timed out or the chat closed, "It expired".
- **Never "always allow".** Telegram can only allow once or deny. The agents'
  `answer()` already pick only "allow once" options (ACP `allow_once`,
  Codex `accept`, never `acceptForSession`).
- **The bot token stays secret.** It is masked in every log line, as in the
  rest of the notifier.

After a press Baton answers the callback (the small toast on the phone) and
removes the buttons from that message (since TL-19 it also says how it ended; see below).

## The message closes itself (TL-19, 2026-12-20)

**The exact chat.** Approval, question and chat notices carry the chat's
`thread_id`. Their text ends with the address of that very chat
(`/chat?agent=…&thread=…`, from `chat_approvals.thread_href`), not the bare
`/chat`. When `BATON_PUBLIC_URL` is https and not this computer (`localhost`,
`127.x`, `::1`), they also get an **Open chat** link button. Telegram refuses a
button that points to a local or http address, and it then drops the whole
message, so without a public https address there is no button, only the link
in the text. Without a thread (local-model chats) the old "Open /chat" stays.

**Closing.** When Telegram accepts the reminder, Baton keeps its
`message_id` and text (`TelegramApprovals.sent`, in memory, the last 200). The
chat's `permission_done` event reaches `Notifier.permission_settled`, which edits
that message with `editMessageText`: same text, no buttons, and one line:

| How it ended | Line added |
| --- | --- |
| Answered on the page (or on another device) | ✔️ Answered on the page, 14:03 |
| Allow once / Deny pressed on Telegram | ✅ Allowed once, 14:03 / ⛔ Denied, 14:03 |
| Its timer ran out | ⌛ Expired, 14:03 |
| The turn was stopped or the chat closed | ⏹ Cancelled, 14:03 |

The time is in his quiet-hours zone. A press claims the message before it
answers the chat, so its own `permission_done` does not also close it as a page
answer: one edit per message. The edit runs on its own thread because
`permission_done` is emitted while the chat's lock is held. If the answer came
while the message was still on its way, `sent` closes it at once.

**A second press.** Used tokens are remembered (the last 400), so pressing a
button of a settled message again (an old phone screen, a slow edit) answers
nothing and says "Already answered." (or "It expired.").

## Snooze buttons on machine alerts (GN-189)

The same poller also serves the **1 h / 4 h / Until 08:00** buttons on machine
alerts (`s:<token>`). Same owner checks and single use; they live 12 h instead
of the permission's lifetime, so while one is pending Baton keeps polling. See
[machines.md](machines.md#snooze-one-alert-for-a-while-gn-189-2026-12-09).

## Option buttons on a task's question (AO-04)

A running task's agent may ask with `baton ask`; its options come as one button
each (`q:<token>`). Same owner checks and single use (one press burns the whole
message); they live until the question's deadline, ten minutes at most. A press
only hands that option back to that task as text: it is not an approval and
changes no permission. Free text is only taken on the task page. See
[agents-plan.md](agents-plan.md#ao-04).

## Approve or Cancel under a plan (AO-07)

A "Plan first" task sends its plan (the agent's words, labelled unchecked, cut to
2,500 characters) with two buttons, Approve and Cancel (`p:<token>`). Same owner
checks and single use; they are bound to that task and that round of its plan, so
after a Change the old message's buttons no longer work, and they live until the
plan's deadline (four hours). Approve lets the run go on with the task's usual
permissions; Cancel is the task's own cancel. Change needs a note, so it is only on
the task page, which the message links to. The message closes ("Approved on the
page", "Changes asked on the page", "No answer in time") when the plan is decided
elsewhere. See [agents-plan.md](agents-plan.md#ao-07).

## Approve or Deny a worker a chat's agent asked for (AO-08)

A `worker-request` block in a chat answer sends what the worker would be told (the
agent's words, labelled unchecked), the agent and model Huo suggests and the
permissions that worker would really have, with Approve and Deny (`w:<token>`). Same
owner checks and single use; they are bound to that conversation and that request and
live a day. Approve launches the suggested worker (saved on the request when the
message was sent); the block never chooses it. Change needs a note, so it is only on
the chat page. A press that cannot launch (no agent left, the chat moved to Confirm)
leaves the request waiting on the page. The message closes when the request is
decided on the page or the chat is deleted. See [agents-plan.md](agents-plan.md#ao-08).

## Turning it off

`BATON_TELEGRAM_APPROVALS=0` in `.env` keeps the reminder as before, without
buttons and without polling (and alerts lose their Snooze buttons; `/machines`
still has them). The webhook channel (ntfy) never gets buttons.

## Not covered

- Local-model chats (`/chat` with a local model) answer approvals through
  `LocalHarnessManager`, which is not wired to the buttons.
