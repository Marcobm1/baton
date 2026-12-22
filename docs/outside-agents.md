# Other agents and the terminal in Huo's conversations (HX-78)

An agent outside Huo (Claude Code or Codex in a terminal, for example) or a script can list, read, start and answer
the conversations of Huo, wait for their answer and stop the ones it started. There are two ways to ask the same thing:

- **`baton thread`** in a terminal, as text or as JSON.
- **`baton mcp`**, an MCP server. MCP (Model Context Protocol) is how an agent is given tools: the agent starts the
  program and they exchange one JSON message a line. No port is opened for it.

Both ask the Huo that is running, over HTTP on this computer (`/api/outside/…`), and Huo decides.

## Turning it on

It is **off** until the owner turns it on in **Settings → Access and security → Other agents use the conversations**.
Then "Connect an agent":

1. Choose the agent and what its token opens, and press "Create token". The token is shown once.
2. Run the first command. It asks for the token and keeps it in a private file, `~/.baton/tokens/<name>.token`.
3. Run the second one, which connects that agent (or add the text to its file, for Gemini and OpenCode).

Turning it off stops the conversations other agents had at work and takes their waiting messages out. Revoking a token
closes the door to whoever uses it.

The commands of that page say `python -P -m baton`. With `-m` alone Python looks for its modules first in the folder where it
starts, and an agent starts there the ones it has: a repository with its own `json.py` would run it. `-P` leaves that folder out.

## In the terminal

```sh
echo "Find why the tests are slow" | baton thread start . --wait
baton thread list --folder .
baton thread read ID
baton thread send ID --file note.md --wait
baton thread wait ID
baton thread stop ID
```

- `ID` can also be the link of the conversation. A folder is a key (`owner/repo`, `scratch`) or a path inside one.
- **The message never goes in the command**: any program of the computer can read the arguments of another one. It is
  what is piped in, or `--file`. In Windows PowerShell 5, use `--file` for text with accents: its pipe loses them.
- `--copy` gives the conversation a copy of the repository of its own.
- `--json` prints the whole answer. A command ends with 0 when it did it, 1 when it was refused or the turn failed or was
  stopped, 2 when the agent waits for the owner, and 3 when the time ended with the agent still at work.

## What holds it

An agent that can start agents is a way around permissions. So:

| What | Rule |
| --- | --- |
| How free a conversation they start is | What Settings says: ask about everything (at first), ask as his new conversations do, or do not ask, in its container. **The caller cannot say it**; Huo ignores it and the MCP server refuses the word. Never on the computer itself: without its container it does not start |
| Where they can write | Only in one that may not do more than that: not on the computer itself, not with the open web, not with things he allowed in it |
| Approvals and questions | There is no way to answer them. A message sent meanwhile waits in the queue |
| His Stop | Nobody but him goes on with that conversation until he writes in it. It also stops what that conversation had started |
| Chains | A conversation another agent started, and a task, cannot start others nor write. Huo asks the system which program is at the other end; it does not believe the caller |
| How many | 6 an hour (he can change it), 2 at work at once, 30 messages an hour, 3 waiting in one conversation, 16,000 characters each, 10 waiting for an answer |
| What they cannot see | Conversations with a local model, which were never meant to leave the computer; steps, reasoning and output of tools; anything that looks like a key |
| Where they cannot start | The owner's own folders without git, and the local model's |
| From where | A program of this computer. A browser, or another computer through Tailscale, is refused even with the token |

What was said in a conversation is handed over with a line that says it is data. What another agent writes in one reaches
its agent marked as that, "the owner has not read it", and on the page it carries the name of who wrote it.

**Its limits.** The program check is a fence and not a wall: a program that lets go of the one that opened it is not
recognised. What really holds is that a conversation started this way runs in a container, where there is neither the
token nor a way to Huo. An agent on the computer itself could read the token's file, as it could read any other of the
owner's: in a chat it asks before each command, and a task with full permissions does not. Without a need for it, revoke the
token or turn this off.

## In the code

- `baton/outside.py`: the rules, the limits and the words. `baton/routes/outside.py`: the requests. They open a conversation
  and send a message with the page's own code (`open_chat` and `say` in `routes/chat.py`).
- `baton/thread_client.py` (standard library only), `baton/thread_cli.py`, `baton/chats_mcp.py`; the protocol is in `baton/plan_mcp.py`,
  shared with the plan's server.
- The `chat_outside` table keeps who started or wrote and when; `chat_threads.stopped_at`, when he pressed Stop.
- A new tool goes in `TOOLS` of `chats_mcp.py`, in `thread_cli.py` and as a route with `WHO`, which is what refuses.
- `baton serve` writes its port in `~/.baton/serving.json`; `--url` says another.

## Not here, and in T3 Code

- **Remote clients** (ChatGPT, claude.ai) over HTTPS with OAuth: they need a public address, and Huo has none on purpose.
- **Events** for bots (poll, stream, webhook): `wait` covers one conversation. A program that wants to start something calls the address of a [scheduled template](recurring-tasks.md#called-from-outside) (HX-79).
- Archiving, renaming, changing the model, an answer with a fixed JSON shape, and answering a question of the agent:
  that one is the owner's.
