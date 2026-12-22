# Reading aloud, starting over, and an answer as a file (HX-83, 2026-12-22)

## Reading aloud (`static/chat-read.js`)

"Read aloud" under an answer, or "Read" over what he has selected. The voice is one of the device (`localService`): the
others send the text to their maker, so they are not offered, and without one of its own it says so.

- **What is read** is taken from the page: titles, paragraphs, lists, tables. Not code, drawings nor buttons. A short formula is read
  as it is; one with commands is "formula". `words()` keeps where each piece is, so a place in what is said is a place on the page.
- **The bar** over the message box pauses, changes speed or voice (kept on the device) and stops. Pausing and changing speed stop the
  voice and start it again at the same word: Android's Chrome cannot pause, and a new speed is only of what is said after it.
- **Where it is** is coloured with the browser's own highlights, so nothing is added to the answer. The conversation follows it, waits three
  seconds after he moves it himself, and "Go to where it is" takes him back. A press on a word goes on from there.

Not here, and T3 Code has it: voices of a company in the cloud, or a program with its own voice. Dictation is HX-64.

## Starting over in the same conversation: `/clear`

It is a command of the message box and a row of "More ways to send". Nothing happens until his next message: a bar says so, and can be taken back.
Then the agent's program ends, its session is forgotten, and the message is the first of a new one, with his notes. What was said stays above a line.

- **The line** (`chat_fresh.META`) is the only mark. Whoever gathers what was said for an agent goes through `chat_handover._body`, which
  begins after the last one: so nothing from before comes back when the mode changes, it goes on in another agent, or it is forked.
- A local model gets its conversation from the page (`chat.js`, `sinceFresh`), and the line is saved with its messages.
- It is refused while the agent works or messages wait.

## A conversation that is taken up again

An agent closes after half an hour of silence or a restart. Claude Code and Codex open their session again. **Gemini and OpenCode have none to
open, and until HX-83 they began again knowing nothing, without a word about it.** Now the conversation goes with the next message as text
(`chat_handover.reopened`), as it does for one of the others whose session is gone; and, if it began in another agent, what was said there too.

## An answer as a file (`static/chat-save.js`)

"Keep as a file" under an answer downloads it as Markdown or saves it in the folder. `file_views.create` makes the folders it needs, never
writes over a file, and refuses what is out of the folder, in `.git`, or named as a file of keys. A table is also copied as a picture or as text for a chat.
