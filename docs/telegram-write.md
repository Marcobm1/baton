# Writing from Telegram (HX-128, 2026-12-24)

From the phone Marco could allow, deny and choose, but not say anything: for that he had to open Huo. Now what he writes to the bot is a
message of his in a conversation, and its answer comes back under it. It is off until he turns it on: Settings, Notices, "Write from Telegram".

## How it goes

- **He writes.** The bot asks "Who is it for?" with a button for each of his last six conversations and each helper. A helper begins a new one.
- **He goes on writing** and it goes to the same one for half an hour. `/chats` chooses another.
- **He replies** to any message of the bot about a conversation (its answer, "Turn finished", an approval that is settled): it goes to that one.
- Two eyes on his message say that it arrived. When the agent is busy the bot says that it waits its turn.
- The answer comes whole, up to 3,800 characters, without the signs of Markdown; the rest is in Huo. Keys are taken out, as in every notice.

Code: `baton/telegram_write.py` (whom it is for and whether it may), `baton/routes/telegram_write.py` (the two doors it goes in by, `open_chat` and
`say`, the same as the page). The poller is the one of [the buttons](telegram-approvals.md).

## With his voice (HX-132, 2026-12-24)

He holds the microphone of Telegram and speaks. The bot shows what it understood, with "Send to ...", "Someone else" and "Do not send", and sends it when he presses.

- **On this computer.** Huo fetches the message (`getFile`), keeps it in memory, and the model of the [dictation](dictation.md) writes it down. It has to be downloaded:
  if not, the bot says so and nothing is fetched. Telegram has the message already; nobody else gets it.
- **It waits for his press**, also when it knows for whom. A word heard wrong would give work to an agent. If it heard badly, he says it again or writes it.
- Five minutes at most, as in the page. The words of his own that he gave the dictation in Settings are used here too.
- **Why the package `av`** (his decision). The model reads WAV, MP3 and FLAC, and Telegram sends Opus in Ogg. `av` is FFmpeg as one Python package: 30 MB to
  download and 80 on the disk, no other program to keep up to date, and it is loaded only when a voice message comes. `soundfile` would need `numpy`; FFmpeg, installing it by hand.
  Version 18.1.1 and not 19: the last that works with Python 3.11.

## What holds it

Whoever writes there gives work to an agent on this computer, so this matters more than the rest of the page.

| Rule | Why |
| --- | --- |
| Off by default, and off means that Telegram is not even asked for messages | Nothing that weakens a protection comes turned on |
| Only the private chat whose number is in `BATON_TELEGRAM_CHAT_ID`, and only written by that same account | A bot can be found by anybody. In a group anybody could write, so there it cannot be turned on |
| Anything else is dropped without an answer; the log says so once an hour, without its text or who it was | An answer tells a stranger that there is something here |
| It gives no permission, answers no question and changes no setting | A phone somebody else holds must not open the door. A reply to an approval that still waits is refused: "yes" there would look like allowing it |
| Text that begins with `/` never reaches an agent | Its own commands change how it works |
| Never to a conversation that works on this computer without a container | There a message can do anything his account can |
| Forwarded messages are refused | They are the words of somebody else, and would arrive as his |
| What it understood of his voice goes only when he presses | See above |
| A voice message is opened as Ogg with Opus and as nothing else, and stops at five minutes of sound | FFmpeg reads hundreds of things, some of which name other files; and hours of silence fit in little |
| The address of the file, which has the key of the bot in it, is in no line of the log | Whoever has that key has the bot |
| One that came while Huo was off is asked about first (ten minutes) | "Delete the branch" at night should not run by itself the next morning |
| None goes twice: its number is kept before anything is done with it | After a restart Telegram gives the last ones again |
| 60 an hour | A phone that goes mad |

The buttons say for whom with a random word that lasts an hour and works once.

**What is left.** Whoever holds his unlocked phone, or his Telegram account, can write to his agents while this is on. They can do what the conversation may do in its
container, and what it asks still waits for a permission. Telegram's servers see what is written and answered: bots have no end to end encryption.

## Why not something else

- **A webhook** would answer sooner by a second and would need a door open to the internet.
- **One Telegram topic for each conversation** would save choosing, but needs a group, where who writes is harder to be sure of.
- **Commands to allow or change things** are left out on purpose.

Another program that reads the same bot takes messages away from Huo (Telegram gives each one once): give Huo a bot of its own. When Telegram does not answer,
Huo asks less and less, up to once a minute.

## Checks

`tests/test_hx128_telegram_write.py`: for whom, what is dropped, late and repeated messages, the poller with a fake Telegram, and a conversation and a helper with a fake agent.
`tests/test_hx132_said_to_the_bot.py`: voice messages made there (Opus in Ogg), what is refused, the buttons, and all the way to a fake agent with a pretend model.
Not tried with the real Telegram, nor a real voice message with the real model: it needs his bot and the download ([HX-130](task-notes.md#hx-130)).
