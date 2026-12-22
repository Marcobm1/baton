# On the phone (HX-82, 2026-12-22)

## A message with no connection (`static/chat-outbox.js`)

A phone on the move loses the network for a while. A message sent then stays in the box, and a line over it says that it goes by itself: when
the phone says it is online, when he comes back to the page, and every few seconds while he looks. "Leave it here" makes it a draft again.

- **Not twice.** The message can arrive and its answer be lost. A mark goes with it (`once`); Huo keeps the ones it took for two days (`routes/once.py`,
  the same table as the forms of GN-238), and says so instead of giving it to the agent again. A message he changes is another one, with another mark.
- **How long.** An hour: opening the conversation again sends it. Later it is only a draft (`drafts.js`), so nothing old goes by surprise. What he attached
  is only in the page: opened again without it, nothing goes by itself.
- **What counts as no connection:** nobody answered, or a proxy answered for Huo (no `X-Huo`). An error of Huo's own is said, as always. If Huo is there and
  the message fails three times in a row, it is something else, and he is told what.
- One message for each conversation. T3 Code keeps a queue of them, and sends it without opening the conversation.

## A row of the list with a finger (`static/chat-swipe.js`)

To the left it is archived (with Undo), to the right pinned; of the archived ones, to the right it comes back. The row says what each side does
(`item.huoSwipe`, `chat-common.js`). Nothing is deleted with a gesture. From the very edge of the screen the phone has its own gesture, and vertically it is the list that moves.

## The screen and the buzz (`static/phone.js`)

In Settings, Appearance, for each device: the screen stays on while an agent works in front of him (off until he asks for it: it uses battery), and a short
buzz when it ends or needs him (on; browsers of the iPhone have none, and Android's wait for his first touch of the page).
