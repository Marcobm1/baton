# Build your own tool (CH-11, 2026-11-29)

A local model on its own can only write text. A **tool** is a function it may
ask Baton to run for it. This guide explains how that works and walks through
three working tools you can copy and change.

Tools here are for **local models in the chat** (the harness in
[local-harness.md](local-harness.md)). Claude Code, Codex, Gemini and OpenCode
bring their own tools.

## One round of the loop

1. Baton sends the model your message plus a list of tools: for each one a
   name, a description and the arguments it takes (a JSON schema).
2. The model answers with text, or with a **tool call**: a name and arguments,
   such as `add_todo {"text": "buy bread"}`. It runs nothing. It only asks.
3. Baton looks the name up. If the tool writes or runs something, Baton stops
   and shows you **Allow / Deny** with the exact arguments.
4. Baton runs the function and gets text back.
5. That text is added to the conversation as the tool's result, and the model
   is called again. It can now answer, or ask for another tool.

The loop ends when the model answers without asking for a tool (or after a
fixed number of rounds). Everything the model knows about a tool is its name,
description and schema, so **the description is the part that decides whether
the model uses it well**: say what it does and when to use it.

## Where tools live and how they are turned on

- Your tools are Python files in the `tools` folder of Baton's data folder
  (`~/.baton/tools/`). **Models → Tools** shows the exact path.
- On that page, **Copy the examples** puts the three files below in the
  folder. They arrive turned off.
- Each tool has **Turn on**. Read the code first: the page shows it.
- You turn on one exact version of the file. If the file changes by even one
  character, its tools go off until you turn them on again.
- A tool that is on is offered to the local model from the next message.

## The shape of a tool file

```python
from baton.user_tool import tool

@tool(
    name="git_status",                 # what the model calls
    description="Show the current …",  # when and why to use it
    risk="read",                       # read, network, write or command
    needs_workspace=True,              # only offered when a folder is selected
    timeout=20,                        # seconds before Baton stops it (default 30, at most 300)
)
def git_status(args, ctx):
    ...
    return "text for the model"
```

- `args` is a dictionary with what the model sent. Treat it as untrusted: the
  schema describes what you want, it does not guarantee what you get.
- `ctx.workspace` is the folder selected in the chat (a `Path`), or `None`.
- Return text. Raise an exception to report a failure; the model sees its
  message.
- The values inside `@tool(...)` must be written out literally (no variables,
  no `"x" * 20`). Baton reads them from the file's text without running the
  file, which is how it can show you a tool before you trust it.

`risk` decides whether Baton asks you:

| risk | Meaning | Asks? |
|---|---|---|
| `read` | Only looks at things | No |
| `network` | Talks to the internet | No |
| `write` | Changes files | Every time |
| `command` | Starts programs | Every time |

## Example 1: `git_status`, a tool that only reads

File: [`baton/tool_examples/git_status.py`](../baton/tool_examples/git_status.py).

```python
done = subprocess.run(
    ["git", "status", "--short", "--branch"],
    cwd=ctx.workspace, capture_output=True, text=True, timeout=15,
)
if done.returncode != 0:
    return "git could not answer: " + done.stderr.strip()[:500]
return done.stdout.strip() or "Clean: nothing to commit."
```

- The command is a **list**, not a string. No shell reads it, so nothing the
  model sends could be interpreted as a second command. This tool takes no
  arguments at all, which is the safest schema there is.
- `cwd=ctx.workspace` runs git in the chat's folder. `needs_workspace=True`
  makes sure there is one.
- Failure returns a sentence instead of raising, because "this folder is not a
  repository" is useful for the model to know.
- An empty result is replaced by a sentence. A model given an empty string
  often calls the tool again.

Try: select a repository in the chat and ask "what have I changed?".

## Example 2: `add_todo`, a tool that writes

File: [`baton/tool_examples/add_todo.py`](../baton/tool_examples/add_todo.py).

```python
text = " ".join(str(args.get("text") or "").split())
if not 3 <= len(text) <= 200:
    raise ValueError("The note must be between 3 and 200 characters.")
path = ctx.workspace / FILE
with open(path, "a", encoding="utf-8") as todo:
    todo.write(f"- [ ] {text}\n")
return f"Added to {FILE}: {text}"
```

- `risk="write"` is the only difference in the declaration, and it changes
  everything: each call stops at an Allow / Deny card showing the arguments.
  Baton decides that from the risk, so a tool cannot forget to ask.
- The first line squeezes the text into one line. Without it a model could
  send line breaks and write several entries, or a heading, into your file.
- The file name is a constant in the code. The model chooses **what** to
  write and never **where**. A `path` argument would let it write anywhere.
- It opens with `"a"` (append). It can add a line and can never erase the
  list.

Try: "remember that I have to renew the domain". Deny once and see what the
model says, then allow.

## Example 3: `open_program`, a tool that starts a program

File: [`baton/tool_examples/open_program.py`](../baton/tool_examples/open_program.py).

```python
PROGRAMS = {"notepad": "notepad.exe", "calculator": "calc.exe", "explorer": "explorer.exe"}
...
target = PROGRAMS.get(name)
if target is None:
    raise ValueError(f"'{name}' is not in the list: {', '.join(PROGRAMS)}.")
if os.name == "nt":
    os.startfile(target)
```

- This is an **allowlist**. The model picks a name; the code maps it to a
  program you chose. It never supplies a command, a path or arguments, so the
  worst outcome is one of your listed programs opening.
- The schema has an `enum` with the allowed names, which helps the model pick
  a valid one. The code checks again anyway, because a schema is a request
  and the check is the rule.
- `risk="command"`: Baton asks every time.
- To add a program, add it to `PROGRAMS` **and** to the `enum`, then turn the
  tool on again (the file changed).

The contrast worth remembering: a tool with a `command` argument that it runs
is a remote control for the whole computer; a tool with a `program` argument
checked against a list is a button.

## What Baton does for you, and what it cannot

Does:

- Reads a tool's declaration without running the file.
- Runs each call in its own process, never inside Baton, with the environment
  agents get (no Baton settings, no GitHub token) and a time limit.
- Refuses to run a file that changed after you turned it on.
- Asks you before every `write` and `command` call.
- Never lets one of your tools replace one of its own (`write_file`,
  `run_command` …).

Cannot:

- **Check that `risk` is true.** A tool marked `read` that deletes files will
  delete files without asking. The label is the author's promise; reading the
  code is the check. Only turn on code you have read.
- Sandbox a tool. It runs as you, with your files and your network.

## Ideas to try next

- `word_count`: a `read` tool with one argument (a file name inside the
  folder). Practise refusing paths that leave the folder.
- `weather`: a `network` tool. Practise timeouts and short results.
- Change `add_todo` to refuse a note that is already in the list.

## Where the code is

| File | What it does |
|---|---|
| `baton/user_tool.py` | The `@tool` decorator a tool file imports |
| `baton/user_tools.py` | Reads the folder, remembers what is on, runs a tool |
| `baton/user_tool_host.py` | The separate process a tool runs in |
| `baton/tool_registry.py` | The record every tool becomes (CH-10) |
| `baton/routes/tools.py`, `templates/tools.html` | The Tools page |
| `tests/test_user_tools.py` | Every rule above, checked |
