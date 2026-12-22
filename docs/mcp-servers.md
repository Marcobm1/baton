# MCP servers: one list for every agent (HX-69)

An MCP server gives an agent more tools: GitHub's issues, a browser, his notes. MCP (Model Context Protocol) is what the
agent and the server speak. There are two kinds: a **program** of this computer, which the agent starts and speaks with
through its standard input and output, and an **address** it connects to.

Each agent has a configuration file of its own for them. In Huo they are written once, in **Settings → MCP servers**, and the
conversations of Claude Code, Codex, Gemini and OpenCode get them. Huo writes in none of those files, and the agents in his own
terminals work as before.

## In the page

- **Add a server**: a name, the program and its arguments or the address, and its variables or headers. "Paste its
  configuration" takes the JSON or TOML that comes in the instructions of a server (the shapes of Claude Code, VS Code, Gemini,
  Codex and OpenCode) and fills in the form.
- **`${NAME}`** in a value or in an address is read from Huo's `.env`, or from the environment, when a conversation opens. The
  `.env` is read again each time: a line added now holds without a restart.
- **Which agents and which projects**: all of them, or the ones he ticks. A copy of a project has what the project has.
- **Also where nothing is asked**: off. See below.
- **Try it** starts the server or connects to it as it is in the form, lists its tools and ends it. It waits 60 s for a program
  to start, because `npx` and `uvx` bring it from the internet the first time.
- **Found in your agents** shows what Claude Code, Codex, Gemini and OpenCode have in their own files. "Add" fills in the form;
  values stay where they are, and he writes them again or names a variable.

A change holds for the conversations opened after it. One that is open keeps what it had.

## What each agent is told

| Agent | How | What it was checked with |
|---|---|---|
| Claude Code | `mcp_set_servers`, by its standard input, after it starts | Claude Code 2.1.355, without network and with an invented API |
| Codex | `config.mcp_servers` of `thread/start`, `resume` and `fork` | its published schema and T3 Code's code; **not yet with the program** |
| Gemini, OpenCode | `mcpServers` of ACP's `session/new` | ACP and T3 Code's code; **not yet with the programs** |

- `--strict-mcp-config` stays in Claude Code: what it has comes from Huo and from nowhere else. Codex adds them to the ones of
  its `config.toml`. One of the same name there and of the other kind would be half of each, so then Codex's stays and a notice says it.
- `mcp_set_servers` replaces the whole list, and the page of the web view (HX-70) is in the same one: `_set_servers` always sends both.
- The first message to Claude Code waits up to 25 s for the servers to start. The conversation itself opens at once.
- **Nothing here stops a conversation from opening.** A server that does not start, a variable without a value or a program that is
  not there is a line in the conversation. If an agent refuses to open with them, it opens without them and says so.

## In a container

Confirm runs in the agent's container, where the programs of this computer do not exist and an address of this computer is not
reached. Such a server stays out, and the conversation says so when it is new. An https address works: its site is added to the
list of what that container may reach (`egress.py`), for that conversation only. With "Open web" any address of outside works.

## Approvals

Every tool of these servers asks, in the modes that ask, and "allow in this conversation" is for that one tool.

- **Claude Code** asks by itself, but a folder can have a `.claude/settings.local.json` that allows them, and that file can come with a
  repository: with it, the tool ran and nobody was asked (seen on 2.1.355). So Huo also gives it an `ask` rule for each server,
  which wins over any `allow`. In "Auto" the rule goes, because there its own reviewer looks at everything.
- **Codex** does not ask for a tool that says of itself that it only reads. `default_tools_approval_mode = "prompt"` makes it ask for all.
  Its question comes as `mcpServer/elicitation/request`, which Huo now answers; anything else a server asks for that way is told no.
- **OpenCode** denies what it is not allowed: `<server>_*` is added as "ask", under every rule of Huo's own.
- **Gemini** asks before each one in the mode Huo gives it (read in T3 Code's code).
- A side question ("Ask aside") and a comparison have none: they only read.

**Where nobody is asked** (tasks, and conversations with All permissions) a server stays out unless its switch says so. Of the
tasks, only the ones of Claude Code and Codex: Gemini has no way to take one for a single run, and OpenCode's tasks are limited on purpose.
A task that came from outside, a review and the planning of a task never have them.

## Left out

- **Signing in with an account (OAuth).** It would mean keeping the tokens of other services and answering their pages. A server that
  asks for it says so in "Try it" and in the conversation, and Claude Code is not left to begin it by itself.
- T3 Code's gateway, which starts servers on demand and shares them; its interfaces inside the chat (MCP Apps); hiding skills.
- The old way to connect (SSE).

## In the code

`baton/mcp_servers.py` (the list, who gets which, tasks), `mcp_try.py` (the test), `mcp_read.py` (what is pasted and found), `mcp_start.py`
(starts one for a task of Codex), `routes/mcp.py`, `static/mcp-servers.js`. What is kept and where: [security.md](security.md#mcp-servers-hx-69-2026-12-22).
