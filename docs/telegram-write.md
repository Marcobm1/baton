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
Not tried with the real Telegram: it needs his bot ([HX-130](task-notes.md#hx-130)).
