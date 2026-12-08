# Local model tool-calling harness

Baton's **Chat** page (`Agent → Local model`) stays completely offline by default:
`POST /api/chat/{model_id}` simply relays messages to your local `llama-server` on
`127.0.0.1` with zero tools and zero network access.

When you explicitly switch **Tools** from **Offline** to **Internet + tools**,
Baton enables a native OpenAI-compatible tool-calling harness
(`baton/local_harness.py`) for that conversation.

## How the harness loop works

A local LLM never executes code or makes HTTP requests itself. Instead:

1. **Tool advertisement:** Baton sends the JSON Schema definitions of the active
   tools in the `tools` field (`tool_choice: "auto"`) to
   `http://127.0.0.1:<port>/v1/chat/completions` (`stream: true`).
2. **Streaming & tool-call capture:** Baton streams `reasoning_content` and text
   `content` tokens live to the browser over SSE while accumulating any
   incremental `delta.tool_calls` chunks by `index`.
3. **Execution & confirmation:** When the model requests one or more tools,
   Baton validates the arguments, pauses for interactive **Allow / Deny** on any
   sensitive action, executes the tool on the server, and appends each result as
   a `{"role": "tool", "tool_call_id": ..., "content": ...}` message.
4. **Next round & synthesis:** Baton calls `llama-server` again with the updated
   message list (compacting older `role: "tool"` outputs beyond the most recent
   4 so 32K local contexts do not overflow) until the model writes its final
   answer, capped at `MAX_TOOL_ROUNDS = 8` plus one closing synthesis round with
   an explicit instruction to stop calling tools (`tool_choice: "none"`, with
   automatic fallback if a build rejects `"none"`). A streaming `<tool_call>`
   filter strips any leaked/truncated XML/JSON tool tags from plain text and can
   parse complete Qwen3.8 XML or JSON `<tool_call>` blocks as a fallback during
   normal rounds.

> **Note for `llama-server`:** modern `llama.cpp` builds parse tool calls using
> the model's Jinja chat template (`--jinja`, enabled by default on recent
> releases for models such as Qwen3.8 and Inkling 2 Mini). If a model is launched
> without tool-template support, Baton surfaces `llama-server`'s error with a
> hint to check `--jinja`.

## See the loop (CH-12, 2026-11-30)

The steps above are easy to read and hard to picture. With **Tools** on, the
composer has a **Loop** chip; set to *See the loop*, each round of the turn is
drawn above the answer as it happens, one fold per round:

- **Sent to the model:** what this round's request carried. Round 1 shows every
  message, including the system prompt Baton adds; later rounds show only what
  is new (the model's own tool calls and the results), say how many earlier
  messages went again, and how many old tool results were shortened first. Also
  the tools offered, `tool_choice` and the size of the request.
- **The model answered:** its text, the tool calls as it wrote them (name and
  raw JSON arguments), whether Baton had to read them out of plain text, and
  the tokens llama-server counted (`prompt_n` in, `predicted_n` out, `cache_n`
  served from its cache).
- **Given back to the model:** the exact text each tool returned.

A small example of what it teaches: in round 2 the "in" tokens are often far
fewer than the size of the request, because llama-server reuses the cache of
round 1 (`cache_n`); every round still sends the whole conversation, which is
why `compact_tool_messages` trims old tool outputs.

How it is built: `run_harness_stream(trace=True)` builds the events with
`baton/harness_trace.py` from the very objects it sends and appends, so the
view is what the model saw. The page draws them with `static/chat-loop.js`.
`tests/test_harness_trace.py` checks each event against what a fake
llama-server actually received.

What is never shown: Baton's own secrets (`background.secret_values`, now
including the GitHub token, which can come from `gh auth token`) are replaced
by `***`; a tool result that touched an `.env` file is replaced by a note, in
the round it ran and in later requests, the same rule as saved tool rows;
images appear as `[image]`. Long texts are cut at 4,000 characters in the view
only; the model gets them whole.

The trace is not saved with the conversation: it repeats the whole
conversation every round, and it exists to watch. After a reload only the
answer and its tool rows remain.

## Messages while the model works (CH-13, 2026-11-30)

The composer stays usable while a local model answers. Writing and pressing
Enter puts the message in a queue above the composer; when the answer ends,
the next one is sent by itself. **Stop**, or an answer that fails, puts the
queue on hold: nothing goes by itself until a message is sent from it.

This chat keeps its conversation in the page (each request carries the whole
of it), so the queue lives in the page too. A reload loses it, as it already
loses the answer in progress. Marco chose this over a mailbox on the server
(2026-11-30): it needs no new state on the server for a chat that has none.

**Send now** depends on Tools:

- **With tools** there is a loop on the server to join. The message goes to
  the run's inbox (`POST /api/chat-harness/{run}/steer`, `HarnessRun.steer`),
  and the loop reads it before its next request to the model, as a user
  message after the tool results. If the model had already written its final
  answer, that answer stays in the conversation and the model is asked again,
  so it reads the message now instead of in a new turn. The page splits the
  reply around it: what the model said before, the message, the rest. Once the
  loop has given its last answer the inbox closes under the same lock, so a
  message is never caught in between: a late one gets 409 and the page sends
  it as the next message. Messages with images or documents are not steered:
  they go as the next message.
- **Without tools** the answer is one request with no loop to join, so Send
  now stops it and sends this message.

Limits: 10 messages waiting, in the page and in a run's inbox.

### Checked with a real model (CH-14, 2026-11-30)

On Marco's PC with Inkling 2 Mini (official), tools on, in the scratch folder:

- **See the loop:** asked to use `calculate` and `list_files`, it took two
  rounds: round 1 sent 2 messages (2,012 tokens in, 110 out) and asked for
  both tools; round 2 sent 5 and read only 114 new tokens, because llama-server
  served 2,008 from its cache. What `list_files` gave back matched the folder.
- **Send now with tools:** a message sent while the model worked joined the
  loop after its first round (`list_files`); round 2 carried the tool result
  and then the message, and the answer ended with the line it asked for. The
  saved conversation keeps that order after a reload.
- **Send now without tools:** a long list was stopped and the waiting message
  answered at once ("OK"). With the real llama-server there is no busy error
  between the two; the fake server in the tests needs threads to behave alike.

Not checked: Qwen or the abliterated models, a steered message during a tool
approval, and Stop with messages waiting (covered by the browser tests).

## How a tool is defined (CH-10, 2026-11-29)

A model cannot do anything by itself: it can only write text. A **tool** is a
deal between Baton and the model. Baton says "these functions exist, with these
arguments"; when the model wants one, it writes the function's name and its
arguments as JSON instead of an answer; Baton runs the real function and sends
the result back as one more message. Then the model continues. That exchange,
repeated until the model answers in plain text, is the loop described above.

So a tool has two faces: what the **model** is told, and what **Baton** does.
Both are declared together in `baton/local_harness.py`:

```python
@TOOLS.tool(
    name="calculate", kind="utility", risk="read",
    description="Evaluate a mathematical expression accurately ...",
    parameters={"expression": {"type": "string", "description": "Math expression, e.g. ..."}},
    required=["expression"], title_from="expression",
)
def _tool_calculate(args, ctx):
    return safe_calculate(str(args.get("expression") or ""))
```

| Field | Who it is for | What it does |
|---|---|---|
| `name`, `description` | The model | How it decides when to call the tool. The description is the only "manual" it reads, so it says when the tool is useful, not how it is built |
| `parameters`, `required` | The model | The arguments, as JSON Schema. The model fills them in; Baton still treats every value as untrusted text |
| `kind` | The chat | How the call is drawn: read, search, edit, execute |
| `risk` | Baton | `read` and `network` run freely. `write` and `command` change the machine: the registry refuses to register them without a `confirm` step |
| `needs_workspace` | Baton | The tool works on the chosen folder; without a folder it is neither offered nor run |
| `confirm` | The owner | Runs before the tool. It returns what to show (a diff, the command) so Allow or Deny is an informed answer, or `None` to run without asking. `read_file` uses it to ask only for `.env` files |
| the function | Baton | Does the work and returns text. Whatever it returns is all the model learns |

Before this, a tool was written in three separate places (its schema, its
title, its call) plus a branch in the permission check, all matched by name.
Forgetting one gave a tool the model could see but not run, or one that ran
without asking. Now the harness asks the registry (`baton/tool_registry.py`),
and the rule "a tool that writes or runs commands must ask" is enforced when
the tool is registered, not remembered by whoever adds it.

The nine built-in tools moved without changing behaviour: the schemas sent to
the model are byte-for-byte the same as before.

## Available tools

### Always enabled when Tools = Internet + tools

| Tool | Kind | Confirmation | What it does |
|---|---|---|---|
| `web_search` | search | Direct | Searches the web using (in priority order): `BATON_SEARCH_URL` (local SearXNG JSON), `BATON_BRAVE_API_KEY` (Brave Search API), `BATON_TAVILY_API_KEY` (Tavily API), or DuckDuckGo HTML fallback (fails honestly on HTTP 202/anti-bot challenges). |
| `fetch_url` | fetch | Direct | Downloads a public `http://` or `https://` page (up to 512 KiB, text/HTML/JSON/XML only; default 6,000 chars, max 12,000) and extracts clean readable text. |
| `get_datetime` | utility | Direct | Returns the current local and UTC date, time, weekday, and timezone. |
| `calculate` | utility | Direct | Evaluates mathematical expressions using Python's `ast` module (zero `eval()`, strict node/exponent limits). |

### Enabled only when an allowlisted Folder is selected

The folder picker only offers Baton's known clones (`BATON_LOCAL_ROOT`,
`BATON_LOCAL_PATHS`) and the optional scratch folder (`BATON_CHAT_SCRATCH`). The
browser never sends arbitrary filesystem paths.

| Tool | Kind | Confirmation | What it does |
|---|---|---|---|
| `list_files` | read | Direct | Lists files and subdirectories inside the chosen folder (skips `.git`). |
| `read_file` | read | Direct (**Allow / Deny** for `.env*`) | Reads numbered lines from a UTF-8 text file inside the chosen folder (up to 2 MiB, refuses binaries). |
| `search_files` | search | Direct | Searches text or regex across files inside the folder (skips `.git`, `node_modules`, `.venv`, `__pycache__`, and `.env*`). |
| `write_file` | edit | **Always Allow / Deny** | Shows a line-by-line diff preview; writes UTF-8 content inside the folder only after approval. |
| `run_command` | execute | **Always Allow / Deny** | Shows the exact command; runs it in a Docker container with no network and only the folder mounted at `/workspace` (GN-181), 60 s timeout, 64 KiB output cap, and process-tree teardown plus `docker rm -f`. Refuses when Docker or the image is missing. |

Consecutive read-only / search / fetch / utility calls are collapsed into a
single expandable `.ag-tool-group` summary in `/chat`, while writes, commands,
and **Allow / Deny** cards stay prominent.

## Security boundaries and honest limits

### What Baton enforces

- **Off by default:** reloading `/chat` always starts in **Offline** mode so
  regular local chats never expose tools or web access accidentally.
- **SSRF guard on `fetch_url`:** only `http://` and `https://` without embedded
  credentials are allowed. Hostnames are resolved before connecting and every
  resolved IP (including IPv4-mapped IPv6 such as `::ffff:127.0.0.1`) is checked
  to block loopback (`127.0.0.0/8`, `::1`), private LAN ranges (`10/8`,
  `172.16/12`, `192.168/16`, `fc00::/7`), link-local / cloud metadata
  (`169.254.169.254`), multicast, and reserved ranges. Redirects are followed
  manually (max 5 hops) and re-validated on every hop so a public site cannot
  redirect the model to `http://127.0.0.1:8787/`.
- **Path confinement:** every workspace tool resolves canonical paths with
  `os.path.realpath` and verifies `is_relative_to(workspace_root)` to block
  `../` traversal and symlink escapes.
- **Commands in a container (GN-181):** an approved `run_command` runs as
  `sh -c <command>` in a throwaway container from the agents' image
  (`BATON_AGENTS_SANDBOX_IMAGE`, default `baton-agents-sandbox:latest`), built
  like a named check (`sandbox_check_docker_command`, `read_only=False`):
  `--network=none`, only the chosen folder mounted writable at `/workspace`, no
  sign-in volume, `--cap-drop=ALL`, `no-new-privileges`, PID and memory caps.
  Folders with hardlinks are refused. When Docker is missing or stopped, or the
  image is not built, the tool answers with the step to take and runs nothing
  on this computer (`CommandSandbox` in `baton/local_harness.py`). The owner's
  own tools (`~/.baton/tools`) still run on the host: they are his code.
- **Secret isolation:** the `docker` client runs with `agent_env()`, stripping all
  `BATON_*`, `GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_PAT`, `ANTHROPIC_API_KEY`, and
  `OPENCODE_PERMISSION` variables. `search_files` skips `.env*` files, and
  `read_file` asks Allow/Deny before opening `.env*`.
- **One-shot CSRF-protected permissions:** every `Allow / Deny` prompt has a
  random per-run ID bound to that single `run_id`, works at most once, expires
  automatically after 10 minutes (default Deny), and triggers Baton's delayed
  mobile approval alert (>30 s) if Telegram or a Webhook is configured.
- **Abliterated models:** abliterated/uncensored local models can use the
  harness in controlled situations, display an extra caution banner, and
  **never** receive unattended/full permissions — sensitive actions always
  require explicit owner confirmation.
- **Untrusted content framing:** `web_search` and `fetch_url` outputs are
  wrapped with an explicit untrusted-data banner as defense-in-depth against
  indirect prompt injection.

### Honest limits (why this is for controlled situations)

- **Prompt injection cannot be fully solved at the prompt layer:** a malicious
  web page can try to trick a local model (especially an abliterated one) into
  calling `write_file` or `run_command` with harmful arguments, or into
  exfiltrating workspace text via a crafted `web_search` / `fetch_url` query.
  Read every diff and command carefully before clicking **Allow**, and avoid
  attaching sensitive folders when browsing untrusted pages.
- **`run_command` is Linux, offline:** an approved command sees a Linux copy of
  the tools in the image, not Windows programs, and cannot download packages
  (no network). It can still change or delete anything inside the chosen folder.
  For unattended autonomous coding with a non-abliterated local model, use
  **Agent → OpenCode** in **All permissions (Docker)** mode (`baton/sandbox.py`).
- **DNS rebinding:** `validate_public_url` validates DNS immediately before the
  request; a sophisticated attacker controlling a TTL=0 authoritative DNS server
  could still attempt a race, so always keep `BATON_ACCESS_KEY` set in `.env`.

## Reliable web search backends

Public DuckDuckGo HTML frequently rate-limits automated requests with HTTP 202
anti-bot challenges. Baton detects this honestly (failing the tool instead of
returning empty green results) and supports three reliable backends, checked in
this order:

### 1. Local SearXNG in Docker (recommended, free, zero API keys)

Start the hardened localhost-only SearXNG container shipped with Baton:

```bash
docker compose -f docker/searxng/docker-compose.yml up -d
```

Then add this line to Baton's `.env` and restart Baton:

```dotenv
BATON_SEARCH_URL=http://127.0.0.1:8888/search?format=json&q={query}
```

SearXNG listens strictly on `127.0.0.1:8888` with JSON output enabled
(`docker/searxng/settings.yml`).

If SearXNG is not running (Docker closed, PC just restarted), `web_search`
falls back to the next backend (Brave, Tavily or DuckDuckGo) and says so at
the top of its result, instead of failing.

The image is pinned by digest in `docker-compose.yml`. To update it:
`docker pull searxng/searxng:latest`, check search still works, then paste the
new digest (`docker image inspect searxng/searxng:latest --format '{{index .RepoDigests 0}}'`).

**Docker Desktop on Windows won't start** and its error mentions
`remove …\Docker\run\dockerInference` (or `docker-secrets-engine\engine.sock`):
"The file cannot be accessed by the system". A crash left Unix socket files
behind that Windows itself cannot open or delete. Quit Docker Desktop, delete
them from WSL, and start it again (do **not** use "Reset to factory defaults",
which wipes your images and containers):

```powershell
wsl -d Ubuntu -- find /mnt/c/Users/<you>/AppData/Local/Docker/run /mnt/c/Users/<you>/AppData/Local/docker-secrets-engine -maxdepth 1 -type s -delete
```

### 2. Brave Search API or Tavily API (optional, without Docker)

If you prefer a cloud search API instead of running SearXNG locally, set one of
these in `.env`:

```dotenv
BATON_BRAVE_API_KEY=...
# or:
BATON_TAVILY_API_KEY=...
```

All `BATON_*` variables are masked in errors and stripped from all child
processes by `agent_env()`.

## Tools written by the owner (CH-11, 2026-11-29)

The registry above also takes tools from `~/.baton/tools/*.py`, once the owner
has turned each one on at `/tools`. A turn's registry is fixed when the turn
starts: Baton's tools first, then the owner's. One of his can never replace one
of Baton's. They are read without being executed, bound to the file's SHA-256
when enabled, and run in a separate process with `agent_env()` and a time
limit. Guide and worked examples: [build-your-own-tool.md](build-your-own-tool.md).

## `update_plan` (CH-03, 2026-11-29)

A tenth built-in tool. The model sends its whole list of steps with a status
each, and the chat shows it in the plan panel above the composer. It is a
`read` tool: it displays and runs nothing, so it never asks. See
[agents-chat.md](agents-chat.md#the-plan-panel-ch-03-2026-11-29).

## `step_for_you` (CH-06, 2026-11-30)

An eleventh built-in tool, and the first of a new kind: a *handoff* tool. When
the model needs the owner to do a step it must not or cannot do (sign in, type
a secret, run a command outside the folder), it calls `step_for_you` with
`what`, and optionally `why`, `where` and `run`.

Nothing runs. The harness shows a card with Copy, Done and Skip and waits for
the answer the same way it waits for an approval (same time limit, same
reminder). Then the tool's function turns the answer into text for the model:
"The owner says the step is done", "The owner skipped the step", or "did not
answer in time; the step is not done".

In the registry, `handoff=True` marks such a tool. It must be `read` and have
no `confirm` step: the registry refuses anything else, because a tool the owner
answers instead of running has nothing to approve. The two answers never mix:
a step cannot be allowed or denied, and an approval cannot be marked done.
See [agents-chat.md](agents-chat.md#step-for-you-ch-06-2026-11-30) for the card
and for how the CLI agents do the same without a tool.

