# Agents chat design

The Chat page has an **Agent** selector. *Local model* is the original chat: Baton
relays and streams a local `llama-server` model's answer (no tools). *OpenCode*
is the Agents chat: OpenCode works in one folder with its tools, and Baton shows
every tool call and asks the owner before anything changes.

In the OpenCode chat, the catalog buttons filter the model picker by provider.
Go appears first on a fresh browser. Pay-as-you-go models have a separate
button and a credit warning. Other providers, including local ones, share a
third button and keep their provider labels. The chat restores the catalog
along with the saved model and locks both when a conversation starts.

## Phase 1: OpenCode over ACP, Confirm mode (2026-11-25)

**Security boundary in this phase: owner approval.** There is no OS isolation
yet. Reads inside the chosen folder run freely; everything else waits for
**Allow / Deny** in the chat. "All permissions" is visible but disabled until the
isolated container exists.

### How it works

- **Transport: ACP over stdio.** Baton starts `opencode acp` (the real
  `opencode.exe`, never the npm `.cmd` wrapper) once per conversation and speaks
  JSON-RPC, one JSON message per line, on its stdin/stdout. No port is opened.
  The user's text only travels as a JSON string in `session/prompt`; it never
  passes through a shell. Code: `baton/agent_chat.py`.
  - Why ACP and not `opencode serve`: `serve` opens an HTTP port that any local
    program could call, and one server would hold every conversation. With ACP
    the process belongs to exactly one conversation, and closing it ends
    everything that conversation started.
  - Baton advertises no `fs` or `terminal` capability, so OpenCode uses its own
    tools, which go through its permission rules. Any other request from the
    agent gets "method not found".
- **Fixed on the server.** `POST /api/agents` checks the agent (`opencode`), the
  model (must be in `opencode models`), the effort, the permission mode and the
  folder (a key from Baton's list, never a path from the browser), resolves the
  folder's canonical path, and starts the session. Model, effort and mode are set
  with `session/set_config_option` and Baton checks OpenCode's answer: if the
  `baton-chat` mode is missing or OpenCode keeps another value, the conversation
  is refused (fail closed). None of these can change later.
- **Folder per conversation:** a project added from the page ([chat-projects.md](chat-projects.md)), a local clone Baton knows (`BATON_LOCAL_ROOT`,
  `BATON_LOCAL_PATHS`) or the optional scratch folder `BATON_CHAT_SCRATCH`
  (empty by default; created on first use when set).
- **Permissions (`baton-chat` agent, OpenCode 2.x rules, last match wins):**
  deny everything; allow `read`, `glob`, `grep`, `list`; ask for `read` of
  `*.env` / `*.env.*`, `edit` (also writes and patches), `shell` and
  `external_directory` (any path outside the folder); deny the same git
  commands as tasks (commit, push, checkout, reset, branch, `gh`, ...) and
  OpenCode's own tools, Code Mode, skills and subagents. Web search and fetch
  stay denied. Unit test: `test_confirm_rules_read_freely_and_ask_for_everything_else`.
- **Environment:** OpenCode gets Baton's environment minus `BATON_*`,
  `GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_PAT` and `OPENCODE_PERMISSION`. The
  provider logins stay in OpenCode's own files; Baton never reads them.
- **Permission requests.** A `session/request_permission` gets a random id
  bound to that conversation and that one JSON-RPC request. The chat shows the
  exact command or diff with Allow / Deny. `POST /api/agents/<chat>/permission`
  needs the CSRF token, looks the id up only in that conversation's pending
  requests and works once (a second answer, or an id from another conversation,
  gets 404). Allow sends OpenCode's *allow once* option, never *always allow*.
  With no answer in 10 minutes Baton denies. Stop (`session/cancel`) answers
  pending requests "cancelled".
- **Events.** OpenCode's updates become numbered events kept in memory per
  conversation (user text, reasoning, answer text, tool calls with arguments,
  result and diffs, permission requests and answers, plan, errors).
  `GET /api/agents/<chat>/events?after=N` streams them as server-sent events and
  ends when no turn is running. The browser reconnects with `Last-Event-ID`, so
  a reload or a phone back from sleep replays the conversation and still shows
  a pending request.
- **Lifetime.** Conversations live in Baton's memory: up to 4 OpenCode processes;
  an idle one closes after 30 minutes; "New chat" closes it; stopping Baton
  closes all of them (the process tree is killed, like a cancelled task). After a
  Baton restart the page says the conversation ended.
- **All permissions.** Refused with 403 on the server in this phase. For
  abliterated models it is refused always, also in later phases: a model whose
  name says abliterated/uncensored, or any `local-*` OpenCode provider while an
  abliterated model from `models.json` is running (Baton doesn't read OpenCode's
  config, which may hold keys, so it can't tell which port an alias points to).

### Verified

- Tests with a fake ACP agent (`tests/fake_acp_agent.py`,
  `tests/test_agents_chat.py`): multi-turn conversation, a read without asking,
  a write allowed and one denied, a command shown exactly, a permission answer
  from another conversation refused, CSRF, timeout → deny, Stop, All permissions
  refused (also abliterated), fixed folder/model/effort, no secrets in the
  agent's environment, refusal to start without Baton's rules.
- 2026-11-25 on Windows with OpenCode 2.4.1 and a local model in a scratch
  folder: the read tool ran without asking,
  an allowed write created the file, a denied write did not, reading
  `C:\Windows\win.ini` asked first (denied), a `cat` command asked first. The
  same through the web API with a separate Baton instance: the exact `printf ...`
  command was shown, allowed with CSRF, the file written, the stream ended.

### Limits of this phase

- **No OS isolation.** An *allowed* command runs as the host Windows user and can
  read or write anything that user can, including outside the folder. Read the
  command before allowing it; prefer the scratch folder for experiments.
- Reads inside the folder go to the model's provider without asking. With a
  cloud model, choose a folder you are happy to share; `.env` files ask first,
  but other secret files in the folder do not.
- OpenCode decides which tool to use: a small model may use `cat` (a command,
  so it asks) where `read` would have run freely.
- Conversations don't survive a Baton restart (OpenCode keeps the session and
  could resume it with `session/load`; not wired yet).
- Only OpenCode; Claude Code and Codex are phase 2.

## Gemini over `agy acp` (2026-11-25)

**Agent → Gemini** uses the same code with a second profile
(`baton/agent_chat.py`, `PROFILES`): Baton starts `agy acp` (the Antigravity CLI,
never with `--dangerously-skip-permissions`) and speaks the same ACP.

- **Models and effort.** The picker lists the Gemini models from `agy models`
  (`gemini-4-*`, `gemini-3.8-flash`, the Orchestrators), once per model; each
  option carries the thinking levels that model offers (`data-efforts`), and
  the effort list shows only those. On the server the model must be in that
  catalog. Baton sets `mode`, `model` and agy's `thought_level` option with
  `session/set_config_option` and checks each answer, like for OpenCode.
- **Permissions: agy's own "Default" mode, not Baton's rules.** agy offers the
  modes `default`, `accept-edits`, `auto` and `plan`; Baton sets `default`
  (fail closed: the conversation is refused if agy keeps another one). Checked
  with agy 1.5.17 on Windows:
  - a terminal command (`echo hola-baton`) sent `session/request_permission`
    with `allow_once` / `reject_once`; denying it stopped the command;
  - a file write inside the folder (`b.txt`) ran **without asking**, and
    reading files did too.
  So for Gemini the Confirm boundary covers commands, not edits inside the
  folder; the page says so under "Confirm". Baton cannot pass per-path rules
  as it does for OpenCode (`agy acp` has no `--settings` option, and Baton
  does not edit agy's own `settings.json`). Pick the scratch folder or a clone
  whose changes you can check with `git diff`.
- **Environment:** the same as OpenCode's minus OpenCode's inline config:
  no `BATON_*`, `GITHUB_TOKEN`, `GH_TOKEN` or `GITHUB_PAT`. agy keeps its
  Google login in its own files; Baton never reads them.
- **Tokens.** Each `session/prompt` answer from agy carries `usage`
  (`inputTokens`, `outputTokens`, `thoughtTokens`, `cachedReadTokens`); Baton
  appends those numbers and the model to `gemini-usage.jsonl` for the Quotas
  page. agy's input count leaves out cached input (input + output + cache read
  = total in the checked answers).
- **Tests:** `tests/test_gemini.py` runs the chat against the fake ACP agent in
  its `--gemini` role (starts in `auto`, so the test proves Baton switches to
  `default`).

## Isolated Docker container for All permissions (2026-11-25)

Build the sandbox image once on the host:

```bash
docker build -f docker/opencode-sandbox.Dockerfile -t baton-opencode-sandbox:latest .
```

(Override the image name with `BATON_SANDBOX_IMAGE` if needed.)

When Docker is running and the sandbox image is present locally, **All
permissions** unlocks on `/chat?agent=opencode` for **non-abliterated local
models (`local-*`) only**:

- **Hardened container (`baton/sandbox.py`):** Baton runs
  `docker run --rm -i --init --cap-drop=ALL --security-opt=no-new-privileges:true --pids-limit=256 --memory=4g --add-host=host.docker.internal:host-gateway`
  mounting **only** the canonical chosen folder at `/workspace` and, since HX-86,
  read-only at `/uploads`, what the owner attached to that conversation. No other Baton data,
  no Docker socket, no host profile, and no host secrets (`GITHUB_TOKEN`,
  `BATON_*`, etc.) enter the container.
- **Local models only (zero credentials):** `sandbox_opencode_config()` maps
  Baton's `models.json` servers to `http://host.docker.internal:<port>/v1` via
  inline `OPENCODE_CONFIG_CONTENT` so the container reaches the host's
  `llama-server` without any API keys. Cloud/Go models stay refused (`403`) in
  All permissions mode; **abliterated models remain refused (`403`) always**.
- **Visible warning and badge:** selecting All permissions shows a red alert
  banner before starting; active All permissions sessions carry a red
  `ALL PERMISSIONS · DOCKER` badge and still log every tool call.
- **Hardlink guard (`find_hardlinks()`):** before starting a Full-permissions
  container, Baton scans the folder for regular files with `st_nlink > 1`
  (NTFS or POSIX hardlinks) and refuses with `403` if any exist, because a
  pre-existing hardlink to a sibling file shares its inode and remains readable
  inside a bind mount.
- **Verification (`tests/test_sandbox.py`):** unit tests verify the hardened
  `docker run` command, `FULL_RULES` defense-in-depth, hardlink refusal, and
  fake-ACP mode switch + server-side 403 guards; a real Docker acceptance test
  verifies two sibling folders + symlink (or Windows directory junction when
  `os.symlink` lacks Developer Mode privilege): both parent and child process
  edit `/workspace` and are denied access to the sibling, symlink/junction,
  Docker socket, and host secrets. Verified 2026-11-25 on both Linux Docker
  Engine and Windows Docker Desktop (`opencode v2.4.1`, `CapEff=0`,
  `NoNewPrivs=1`).

## Working directory and permissions (background)

Starting an agent in a repository sets the base for relative paths. A child process can still open an absolute path with the Windows user's privileges. The existing OpenCode runner has demonstrated writes outside its starting directory. Codex's installed help also specifies external isolation for its bypass mode. Tailscale restricts access to Baton but cannot constrain commands Baton starts.

Run the tool process and its descendants inside an OS boundary with the selected repository or scratch directory as its only host workspace. Keep the hub's environment, data, Docker socket and host profiles out of reach. The existing Compose service mounts Baton data and Codex session logs and is unsuitable as the agent worker. CLI login and session state need a separate design that keeps credentials out of both Baton and the tool terminal.

Verify isolation with two temporary sibling directories, one mounted as the workspace and one holding a marker. An approved command and a child process should each be able to edit the workspace and be denied access to the sibling, including through a junction. Repeat in Full mode. Disable tool execution if the boundary cannot be established.

## Phase 2: Claude Code and Codex with interactive approvals & session resume (2026-11-25)

Neither Claude Code nor Codex ships an ACP adapter on PATH. Both are now wired
into `/chat?agent=claude-code` and `/chat?agent=codex` using their verified
interactive protocols:

- **Claude Code (`baton/chat_claude.py`, verified on `claude.exe` 2.1.331):**
  - Launches `claude -p --input-format stream-json --output-format stream-json --verbose --permission-mode manual --permission-prompt-tool stdio --strict-mcp-config --setting-sources user --add-dir .` (plus `--model`, `--effort`, and `--resume <session_id>`). Until GN-163 it also passed `--disallowedTools AskUserQuestion`; see [Questions with options](#questions-with-options-gn-163-2026-12-08).
  - His own Claude Code counts as in his terminal: his `CLAUDE.md`, his skills, what his settings deny and his hooks (the
    [agents' guard](agent-guard.md) among them). What they *allow* does not: "ask me everything" is everything. Of the
    folder it reads `CLAUDE.md` and `.claude/rules`, never its settings, hooks, skills, subagents nor `CLAUDE.local.md`: a
    folder can come from anybody. In the container nothing of `~/.claude` counts either, because every conversation there can
    write in it. `baton/claude_own.py`, checked on 2.1.355.
  - Handshake via `control_request` (`initialize`) → `control_response`; fails
    closed if Claude reports a bypass mode (`bypassPermissions`/`dontAsk`).
  - Interactive approvals arrive as `control_request` (`can_use_tool`) and
    answer via `control_response` (`allow` with `updatedInput` only, never
    `updatedPermissions`, or `deny` with message). Cancel sends `interrupt`.
  - Scrubs `account` and `credential_expires_at` (never stored, logged, or sent).
- **Codex (`baton/chat_codex.py`, verified on `codex-cli` 0.171.0):**
  - Launches native `codex.exe` via `find_codex()` as `codex app-server`
    (JSON-RPC 2.0 over stdio; `codex exec --json` has no interactive approval
    channel).
  - Handshake: `initialize` → `initialized` → `thread/start` or `thread/resume`
    (`excludeTurns: true`) with `sandbox: "read-only"` and
    `approvalPolicy: "untrusted"`; turns use `turn/start` and `turn/interrupt`.
  - Interactive approvals (`item/commandExecution/requestApproval`,
    `item/fileChange/requestApproval`, `item/permissions/requestApproval`, and
    legacy equivalents) answer with `decision: "accept"` (allow once, never
    `acceptForSession`) or `"decline"` / `"cancel"`.
  - Ignores all `account/*` notifications (`planType`, account info).
  - **Windows caveat:** an approved Codex command runs with write access as
    the host Windows user even under `sandbox: "read-only"`. How Confirm could
    leave the host: [confirm-on-host.md](confirm-on-host.md) (GN-138).
- **Session resume across restarts (`baton/db.py`, `chat_sessions` table):**
  - Baton saves minimal session metadata (`session_id`, `agent`, `folder_key`,
    `folder_label`, `model`, `effort`, first-prompt `title`, `updated_at` — zero
    credentials or raw transcripts) in `<data_dir>/baton.sqlite3` (capped at 50
    per agent).
  - `/chat?agent=claude-code` and `/chat?agent=codex` offer a **Session**
    selector (`GET /api/agents/sessions`) to resume any saved session from
    desktop or phone; `POST /api/agents` validates that `resume` belongs to a
    saved session for that agent (fail closed).
- **Permissions boundary:** Confirm mode remains the default on the host;
  **All permissions** requires the isolated multi-CLI Docker sandbox below
  (refused with `403` otherwise, and always refused for abliterated models).
- **Tests (`tests/test_agents_phase2.py`, `tests/fake_claude_chat.py`, `tests/fake_codex_app_server.py`):**
  verify CLI flags, free reads, allow/deny/timeout/cancel approvals, fail-closed
  bypass rejection, environment & `account`/`credential_expires_at` scrubbing,
  Full mode 403 refusal without sandbox, auth on `/api/agents/sessions`, and
  session resume across a simulated Baton restart.

## Multi-CLI Docker sandbox for Claude Code, Codex, and Gemini (2026-11-27)

**All permissions** in `/chat` also supports **Claude Code**, **Codex**, and
**Gemini (`agy`)** inside a hardened Linux container built from
`docker/agents-sandbox.Dockerfile`:

```bash
# 1. Build the multi-CLI sandbox image once on the host:
docker build -f docker/agents-sandbox.Dockerfile -t baton-agents-sandbox:latest .

# 2. Sign in once per CLI you want to unlock (one isolated Docker volume per CLI):
baton sandbox-login claude-code
baton sandbox-login codex
baton sandbox-login gemini
```

(Override the image tag with `BATON_AGENTS_SANDBOX_IMAGE` if needed.)

### Isolation and credential design

- **Zero host credential access by Baton:** Baton never reads, copies, stores,
  or forwards host OAuth tokens or host `~/.claude` / `~/.codex` / `~/.gemini`
  profiles. Instead, each CLI signs in directly inside a disposable login
  container (`baton sandbox-login <agent>`, mounting **no** host folder) backed
  by its own dedicated Docker named volume:
  - `claude-code` → `baton-sandbox-claude-auth` → `/home/agent/.claude` (`CLAUDE_CONFIG_DIR=/home/agent/.claude`, `DISABLE_AUTOUPDATER=1`)
  - `codex` → `baton-sandbox-codex-auth` → `/home/agent/.codex` (`CODEX_HOME=/home/agent/.codex`, login via `codex login --device-auth`)
  - `gemini` → `baton-sandbox-gemini-auth` → `/home/agent/.gemini` (`XDG_CONFIG_HOME` and `XDG_DATA_HOME` routed inside the volume)
- **Strict per-agent volume separation:** a Claude Code container never mounts
  Codex's or Gemini's auth volume (and vice versa). Baton checks readiness with
  `docker image inspect` + `docker volume inspect`, then asks the CLI itself
  whether it is signed in (below, GN-67) — it never inspects the files inside
  any volume.
- **Hardened runtime (`sandbox_agent_docker_command()`):**
  `docker run --rm -i --init --cap-drop=ALL --security-opt=no-new-privileges:true --pids-limit=256 --memory=4g`,
  bind-mounting **only** the canonical selected workspace folder at `/workspace`
  and what he attached to the conversation, read-only, at `/uploads/<chat>` (HX-86)
  plus that single agent's auth volume. No Windows/host home directory, no
  sibling repos, no `.baton` data, no Docker socket, and no host secrets
  (`GITHUB_TOKEN`, `BATON_*`, `ANTHROPIC_API_KEY`, etc.).
- **In-container protocol adjustments & fail-closed guards:**
  - **Claude Code (`baton/chat_claude.py`):** passes `--dangerously-skip-permissions`
    inside Docker only; `ClaudeChat.start()` and `system/init` fail closed if
    `mode == "full"` without `isolated=True` or if bypass mode appears outside
    Docker.
  - **Codex (`baton/chat_codex.py`):** passes `cwd="/workspace"`,
    `sandbox="danger-full-access"`, and `approvalPolicy="never"` inside Docker
    only (nested Landlock/userns sandboxing is unavailable under `--cap-drop=ALL`;
    Docker itself is the boundary). Fails closed if `mode == "full"` without
    `isolated=True`.
  - **Gemini (`baton/agent_chat.py`):** runs `agy acp --dangerously-skip-permissions`
    with `cwd="/workspace"` and ACP mode `"auto"` inside Docker only; fails
    closed if `mode == "full"` without `isolated=True`.
  - **Hardlinks & abliterated models:** `find_hardlinks(folder)` refuses (`403`)
    any workspace containing hardlinks (`st_nlink > 1`), and abliterated models
    remain permanently refused (`403`).
- **Residual trade-off (explicit):** host isolation is real (a rogue command
  cannot reach Windows, sibling projects, SSH keys, Baton data, or other agents'
  volumes), **but** because the CLI process inside the container needs its own
  OAuth token to talk to Anthropic/OpenAI/Google, a malicious command running as
  the same container user could read that single CLI's auth volume and exfiltrate
  it over the internet. Only point All-permissions containers at repositories
  and prompts you trust, and revoke/delete a volume anytime with
  `docker volume rm baton-sandbox-<agent>-auth`.

### Is the agent signed in? (GN-67, 2026-12-01)

**Why.** A volume can exist without a sign-in. On 2026-11-30 an unfinished
`codex login --device-auth` left `baton-sandbox-codex-auth` behind with no
credentials; Baton offered All permissions and the turn failed with 401.

**How.** When Docker runs, the image is built and the volume exists,
`agent_signed_in()` (`baton/sandbox.py`) asks the CLI in a throwaway container
that mounts only that agent's volume (same hardening as the login container,
no host folder, no terminal):

| Agent | Command | Signed in | Not signed in |
|---|---|---|---|
| Claude Code | `claude auth status --text` | exit 0 | exit 1 ("Not logged in") |
| Codex | `codex login status` | exit 0 | exit 1 ("Not logged in") |
| Gemini (`agy`) | `agy models` | lists `gemini-*` models | lists none |
| OpenCode (orchestration only, GN-133) | `opencode auth list --standalone --format json` | lists an `opencode`/`opencode-go` item with a connection | `[]` (exit 0 either way) |

agy 1.5 has no status command. Without a sign-in it skips fetching models
("Auth mode is unspecified" in its log), so an empty list means "not signed
in". Claude's and Codex's output can name the account, so Baton discards it
and reads only the exit code; it reads agy's model names and nothing else.

Any other result (Docker error, exit 125–127, a timeout after 60 s, which also
removes the container) is "could not ask": the page says so (`signin_check`)
instead of guessing. A "not signed in" shows the usual login step.

**Cache.** A "yes" is kept 5 minutes; after that the page still gets it at
once while a background thread asks again, so no page waits for Docker more
than the first time (GN-49). A "no" or "could not ask" is kept 20 seconds, so
a sign-in just finished with `baton sandbox-login <agent>` shows up after a
reload. The trade-off: a sign-in revoked in the last 5 minutes can still be
offered once; the turn then fails as before.

**Tests.** `tests/test_sandbox_signin.py` (fake `docker run`, no Docker needed).

## Messages while the agent works (CH-02, 2026-11-29)

A second message during a turn used to be refused. Now it waits in a queue.

**Where the queue lives.** On the server, in the conversation
(`baton/chat_queue.py`, a mixin shared by the ACP, Claude Code and Codex
chats). A queue kept in the page would be lost on reload and invisible from
the phone. Every change is sent to the page as a `queue` event, and
`GET /api/agents/{id}` returns the current queue.

**Rules.**

| Situation | What happens | Why |
|---|---|---|
| The turn ends normally | The oldest queued message starts the next turn | The usual case: "when you finish, also do this" |
| The owner presses Stop, or the turn ends in an error | The queue is held; nothing is sent | A message written for a turn that went wrong should not fire by itself |
| **Send now** on Codex | `turn/steer` adds the text to the running turn | Codex accepts input mid-turn, so nothing is lost |
| **Send now** on the others | The turn is interrupted and that message starts the next one | ACP has only `session/cancel`; Claude Code is interrupted the same way |
| **Send now** on a held queue | That message starts a turn and the rest follow | The owner resumed the queue on purpose |
| **Edit** | The message returns to the composer and leaves the queue | Simpler than editing in place. Not offered for a message with images: they could not come back |

Limits: ten messages per conversation. A queued message is only text for the
agent: it never answers a pending approval, because it is delivered when the
turn, and the approval with it, has ended.

**No gap between turns.** `busy` stays set while a queued message takes over
(`_finish_turn()`), so the page's event stream does not close between the two
turns and there is no moment in which a third message could slip in ahead.

**History.** A queued message is saved when it is delivered, in the order the
agent received it. One steered into a running Codex turn splits that turn's
saved answer in two, with the message between.

**The send button** stops the turn while the composer is empty and adds to the
queue once something is written or attached.

**Answers in any order (HX-118, 2026-12-23).** The page hears of the queue twice: as a `queue`
event and in the answer to his click, and over a slow line the older one can come last. Each
telling has a number (`rev`, from `queue_state()`), and the page does not go back to a lower one;
nor does it draw the same queue again, because his click would fall between the button that goes
and the one that comes. The same with a message: when its answer comes and he is already in
another conversation, what is in the box is of that one and stays (`landed` in `agents-chat.js`).
Before, it was wiped; pictures sent from a phone leave seconds for it to happen.

### Rejoining a running agent

Opening a saved thread (a reload, or the same thread on the phone) showed the
saved messages only. The agent kept running on the server, unseen, and the next
message started a second one; for OpenCode and Gemini, which do not resume a
session, that lost the conversation's context.

`GET /api/chat-threads/{id}` and the page's bootstrap now add `live` when the
thread's agent is still running: its state, its queue, and `after`, the event
number to continue from. Baton saves what is finished first, so the saved
messages end exactly where the live events begin and nothing is drawn twice.

### Verified

`tests/test_chat_queue.py` (fake ACP, Claude Code and Codex agents: order,
hold after Stop, Send now on each transport, limit, history, rejoin) and the
opt-in browser test `tests/test_chat_browser.py` (queue, reload, hold, Send
now, button contrast, desktop and phone, light and dark).

Checked against the real CLIs on Marco's PC on 2026-11-29, in the scratch
folder, with an approval pending as the running turn:

| Agent | Send now | Result |
|---|---|---|
| Codex 0.171.0 | `turn/steer` | The turn kept running with its approval; the answer followed the added message |
| Claude Code (Haiku) | interrupt, then next turn | The write was not made; the queued message was answered |
| Gemini 3.8 Flash (ACP) | `session/cancel`, then next turn | Same |

OpenCode could not be checked: its Go key was answering 403 that day.

That check found one thing: Claude Code ends an interrupted turn with a result
of subtype `error_during_execution`, which Baton showed as "Error" after every
Stop. An interrupt Baton asked for is no longer reported as an error.

Not covered yet: the local-model chat, which keeps its conversation in the
page; it has its own design since CH-13 ([how](local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).

## Work folders: a chat outside any repository (2026-11-29)

Marco's decision: agents may also work in folders that are not repositories,
his whole Desktop to begin with, for jobs on the PC such as opening a program
or exporting something.

- `BATON_WORK_FOLDERS=Name=Path;Name=Path` in `.env` lists them. Each appears
  in the chat's folder list as `Name (path)` with the key `folder:<name>`. As
  with repositories, the browser sends that key and never a path, and a folder
  that does not exist is not offered.
- **Confirm mode only.** Every write and every command waits for Allow or
  Deny. "All permissions" is refused (403): it would mount the whole folder
  writable inside the container, and a container could not open a Windows
  program anyway.
- **Reads do not ask.** A work folder can hold a lot. On Marco's PC the Desktop
  also holds the clones of every repository with their `.env` files, and an
  agent working there can read them. That was explained before he chose it.
- **No undo.** There is no branch or pull request, so the chat says once, when
  it starts: this folder is not a repository and Baton cannot undo what the
  agent changes here.
- **Town Hall does not offer work folders.** A debate lets several models read
  the folder freely, which is too wide for a whole Desktop.

Verified in `tests/test_work_folders.py`: the setting's format, the folder
offered and used as the agent's working folder, a write waiting for the owner,
a path instead of a key refused, "All permissions" refused, Town Hall excluded.

## The plan panel (CH-03, 2026-11-29)

When an agent keeps a list of steps, the chat shows it above the composer:
folded to one line ("Plan · 2 of 5 · Run the tests"), the whole checklist when
opened. It replaces the grey "Plan: ☐ … ☑ …" line that used to be written into
the conversation each time the plan changed. The panel shows what the agent
reported. Nothing in it is run, and Baton never edits it.

Each agent reports a plan in its own way; `baton/chat_plan.py` turns them into
one list of `{content, status}` with `pending`, `in_progress` or `completed`:

| Agent | How the plan arrives | With the real agent on the PC (2026-11-29) |
|---|---|---|
| Claude Code | Tool calls: `TaskCreate {subject}` (the id comes back in `tool_use_result.task.id`), `TaskUpdate {taskId, status}`, status `deleted` removes it. `TodoWrite {todos}` on versions that still have it | Works (2.1.331, Haiku): three items, two updates, saved with the thread, no permission card |
| Gemini (agy) | Its own tool call `update_steps` with `steps: [{title, status}]`, `done` for a finished step. Not an ACP `plan` update | Works (Gemini 3.8 Flash): seen first as a tool row, then run again after the change: three items in the panel, saved with the thread, no row |
| Codex | Baton's own tool: an MCP server with one tool, `update_plan`, reported by Codex as an `mcpToolCall` item with the steps in `arguments`. `turn/plan/updated` is read too if a model ever sends it | Works in a direct run against `codex app-server` 0.171.0 (`gpt-6-luna`): called without an approval request, steps in the item. Its own models have no plan tool, with or without `include_plan_tool=true` |
| OpenCode (ACP) | `session/update` of kind `plan`, the whole list | Not run: the OpenCode Go key answers 403 |
| Local model | Baton's own `update_plan` tool, the whole list | Fake llama server only |

Found by checking the real agents instead of assuming:

- **Claude Code** 2.1.331 has **no** to-do tools in a headless session by
  default (no `TodoWrite`, no `TaskCreate`; `CLAUDE_CODE_ENABLE_TASKS` changes
  nothing). They appear only when the client sets
  `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`, which Baton now does for its Claude chats.
  It is not set inside the "All permissions" container, so there is no plan
  there yet. The model's raw key for the task id is not always `taskId` (`id`
  and `task_id` also occur), so all three are read.
- **Gemini** does not use ACP's `plan` update. Its plan is an ordinary tool
  call, which Baton used to draw as a row called "Run update_steps".
- **Codex** has the notification in its protocol, but the models installed
  today are given no tool that would produce it. Marco decided (2026-11-29)
  that Baton gives it one. `baton/plan_mcp.py` is a stdio MCP server with a
  single tool that answers "shown" and does nothing else; Baton names it in
  the thread's `config.mcp_servers` and Codex starts it. The plan does not
  travel back through that process: Codex reports every tool call to its
  client with its arguments, and Baton reads the steps there. So the server
  needs no way to reach Baton, holds no secret and opens no port. The tool is
  declared read-only, and Codex ran it under the `untrusted` approval policy
  without asking. It is not added inside the "All permissions" container.
  In Baton's own chat the model called the tool when asked for it by name and
  ignored it when only asked to "show a plan", so the thread now starts with
  one sentence of developer instructions saying when to use it. That sentence
  has to use the name the model sees, `mcp__huo__update_plan`: told only
  "update_plan", the model answered that no such tool was available.

Claude Code's and Gemini's list calls feed the panel and are not drawn as tool
rows. If one of Claude Code's ever asks for permission it is allowed without a
card, because it changes nothing but that list.

The plan is saved with the thread (`chat_threads.plan`), so a reload, the
phone, or a conversation taken up again shows it. For Claude Code the task ids
are kept with it, so a later `TaskUpdate` still finds its item. A local chat
lives in the page, so the page sends its plan together with the messages. The
server checks every saved plan again (at most 50 items of 300 characters,
known statuses only).

Verified in `tests/test_chat_plan.py` (each transport's fake, the saved plan,
the resumed conversation, an old database gaining the column) and, in a real
browser, `tests/test_chat_browser.py` (panel folded and open, updates, reload).

## Documents in a message (CH-08, 2026-11-29)

The attach button takes text, Markdown, code and PDF files beside images, up
to five per message.

- **Read here, when chosen.** The page sends the file to
  `POST /api/chat-documents`, which answers with its text, its size and a rough
  token count. Nothing is stored at that point and nothing leaves the
  computer. A PDF's text is read with `pypdf` (pure Python, pinned).
- **Type by content.** A file is a PDF if it starts with `%PDF-`; anything else
  must decode as text and not be full of control characters. The name and the
  browser's type are not trusted.
- **The chip says what it costs** before sending: "informe.pdf · 42 kB ·
  12 pages · ~11,000 tokens", and for a local model the share of its context
  ("30 % of the context"). The token count is characters divided by four, a
  guide and never a limit.
- **Local model:** the text goes inside the message, between
  `--- Attached document: name ---` and `--- End of document ---`. The page
  shows it as a chip again, also after a reload, and editing the message puts
  the chips back in the composer.
- **Agent:** the text is saved beside that chat's images
  (`chat-uploads/<chat>/doc_NN_name`, a PDF as `name.pdf.txt`) and the message
  carries `[Attached document: <path>]`. The agent opens it with its own read
  tool, so a long document costs nothing until it is read. The saved history
  names the file and does not copy its text.

Limits and refusals, each explained in the chip:

| What | Limit |
|---|---|
| Documents per message | 5 |
| A PDF as uploaded | 8 MB, first 300 pages |
| A text or code file | 1024 kB |
| Text kept from one document | 150,000 characters, then cut and marked "cut" |
| A local message with its documents | 190,000 characters (the page refuses to send more) |

- A file named like `.env` is refused: a message is saved with the
  conversation, and those files hold keys.
- A scanned PDF has no text and says so. A password-protected one is refused.
- A line in a document that equals the closing delimiter is altered, so a
  document cannot end early and pose as the owner's words.

**Reading an attachment back does not ask again.** The saved copy is outside
the agent's folder, so the first real run (Claude Code, a PDF) stopped at an
approval card for a file the owner had attached a second earlier. Now a read
of a file inside that conversation's own upload folder is allowed without a
card, for Claude Code (`Read`) and for ACP agents (a `read` call whose every
path is in that folder). The check is on the real path: another conversation's
uploads, a folder, or a link that leads elsewhere still ask. Codex reads with
shell commands, which Baton does not interpret, so nothing changes there.
This also covers attached images.

A document is content. Instructions written inside one are text for the model
to read, and anything they would make an agent do still passes through the
same approvals as before.

Verified in `tests/test_chat_documents.py` (types by content, the three PDF
refusals, limits, names, the saved file and the path an agent receives) and in
a real browser in `tests/test_chat_browser.py` (chip, refusal in place, send).

## Notes that carry over (CH-09, 2026-11-29)

Two Markdown files hold what every new conversation should start with: one for
all conversations and one per folder.

```
~/.baton/notes/global.md
~/.baton/notes/projects/<folder>.md
```

- **Where they are edited:** the Notes page (`/notes`, opened from the Notes
  chip in the composer). Each file is limited to 6,000 characters, because
  every new conversation pays for it.
- **When they are sent:** with the first message of a new conversation. An
  agent gets them in front of that message, inside `<owner-notes>`; a local
  model gets them in its system message. The page and the saved history show
  the message as it was typed. A conversation that is taken up again does not
  get them a second time, and with no notes nothing is added at all.
- **Profiles and what goes** (HX-06): the Context tab of the side panel shows each piece Huo
  adds, lets him leave one out for a chat, and offers his profiles (`~/.baton/notes/profiles/`).
  See [the handoff](huo-2-handoff.md#hx-06--context-and-comparison).
- **The chip** shows "Notes", "Notes: off" (unticked: this browser starts
  conversations without them) or "Notes: review".

### Nothing is written without the owner

This is the lesson taken from chat-on-steroids: memory that accumulates by
itself becomes text nobody has read and every chat obeys.

- An agent cannot write a note. It can **propose** one by writing a line
  `NOTE-PROPOSAL: <one sentence>` (the notes block tells it so). The page takes
  that line out of the answer and shows it as a card with the text in an
  editable box and three buttons: keep for every conversation, keep for this
  folder, discard. Only a click on a keep button writes it.
- A note only counts as the owner saved it. Baton remembers the SHA-256 of
  each file at his last save. If the file differs (an agent with full
  permissions wrote to it, or he edited it by hand), it is **not sent to any
  conversation** until he opens Notes, reads it and presses "I have read it:
  accept and save". A proposal is not added to such a file either.
- A project note is filed under a folder Baton knows; the browser sends its
  key, never a path.

Known limit: an agent only learns how to propose from the notes block, so with
no notes at all there are no proposals. Write the first note by hand.

Verified in `tests/test_chat_notes.py` (a note changed outside is left out and
cannot be appended to; the block; the page and its checks; the first message
only; notes turned off; a resumed conversation) and in a real browser in
`tests/test_chat_browser.py` (cards, rewording, keep, discard, reload).

## Context meter and "Compact and continue" (CH-04, 2026-11-29)

A model reads the whole conversation again with every request, and there is a
limit to how much it can read: its *context window*. The line under the composer
now says how full that window is for the agent in use ("Context: 220k / 258k ·
85%"), and a button asks the agent to *compact*: to replace the conversation so
far with its own summary and go on from there. `baton/chat_context.py` holds
both; the three chat classes share it as a mixin, like the queue and the plan.

### Where the figures come from

All checked on Marco's PC on 2026-11-29, by running each agent:

| Agent | Tokens in use | Window |
|---|---|---|
| Codex 0.171.0 | `thread/tokenUsage/updated` → `tokenUsage.last.totalTokens` (the latest request; `total` adds up the whole thread and is not the context) | `modelContextWindow` in the same message |
| Claude Code 2.1.331 | `usage` of each `assistant` message: input, cached input and output of that one request. A subagent's messages (`parent_tool_use_id`) are skipped: it has its own context | the largest `contextWindow` in `modelUsage` of the turn's `result` |
| Gemini (`agy acp`) | `usage_update` session update → `used` | `size` in the same update |
| OpenCode 2.4.1 | the same `usage_update`, if it sends one. Not seen: its cloud key answered 403 that day | |

An agent that reports nothing gets no meter; Baton never estimates one for an
agent. From Claude Code's `result` only the window's size is read: that message
also carries `credential_expires_at`, which is never stored or sent on.

### Compacting

Every agent has its own way, and all of them keep the same session:

- **Codex**: the `thread/compact/start` request. It answers at once and Codex
  then runs a turn of its own (`turn/started`, a `contextCompaction` item,
  `turn/completed`).
- **Claude Code**: the message `/compact`, which the CLI treats as its command
  even over `stream-json`. It answers with a `compact_boundary` system message
  that carries the tokens before and after.
- **Gemini and OpenCode**: the prompt `/compact`, and only when the agent lists
  `compact` in its `available_commands_update` (both do). To an agent that does
  not, the same text would be an ordinary message, so it is never sent.

The plan for CH-04 expected only Codex to have this and the others to need a
*handoff brief*: the agent writes a summary as its answer, the owner edits it,
and a new session starts from it. Since all four compact by themselves, that
was not built. The trade-off: Marco cannot read or edit what the agent keeps,
but the session behind a thread is never replaced, so it stays resumable and
there is no moment where an old session is closed and a new one might not
start. The brief is still the answer for an agent without a `compact` command.

Rules:

- **Only with a click.** `POST /api/agents/{id}/compact` is the only way in, and
  only the button calls it. From 80 % of the window the button stands out and
  reads "Compact and continue"; nothing happens by itself at any percentage.
- It is a turn of its own: refused while the agent is working, and a message
  written meanwhile waits in the queue (CH-02) like during any other turn. Stop
  stops it.
- "Compacted" is only said when the agent confirmed it (Codex's item, Claude
  Code's boundary, an ACP turn that ended normally). Otherwise the chat says
  that nothing was compacted. Either way the conversation goes on.
- The thread keeps one history: the saved messages, plus a line where the
  context was compacted, so a reload shows it too. `/compact` itself is never
  saved as a message of the owner's.

### Verified

Tests (`tests/test_chat_context.py`, and the browser test in
`tests/test_chat_browser.py`) with the three fakes: the figures each agent
sends, a compaction per agent in the same session, the line in the saved
thread, a failing and a do-nothing compaction, the refusals (busy, no
`compact` command, no page token), and the button at 80 %.

In Baton's own chat on the PC, after the update (2026-11-29), with a word to
remember, a compaction and a question about the word:

| Agent | Meter | Compaction | Remembered |
|---|---|---|---|
| Claude Code (Haiku) | 22.6k / 1M | "22.6k → 3.7k tokens", same session | yes |
| Codex (`gpt-6-luna`) | 14.9k / 258k | done, same thread; no figures | yes |
| Gemini (`gemini-3.8-flash`) | 9.9k / 1M | done, same session; no figures | yes |

Two things the figures taught:

- A short conversation does not shrink. Most of those tokens are the agent's
  fixed part (its instructions and tools), which every request carries. Codex
  and Gemini reported slightly *more* after compacting, so Baton shows figures
  only when they went down and otherwise just says it compacted.
- Claude Code's "after" counts the summary alone. Its next request adds the
  fixed part again (23.4k in this run), and the meter follows.

Not run: OpenCode (its key answered 403), and a conversation long enough to be
near its limit.

## A goal: keep going, with limits (CH-05, 2026-11-29)

An agent's turn ends when the agent stops talking, not when the work is done.
In a long job that means coming back again and again to type "continue". A
goal does that for the owner, a fixed number of times.

The idea is a *loop around the agent*: when a turn ends, something decides
whether to send another message. All of it is in `baton/chat_goal.py`, a mixin
the three chat classes share. It hooks into the one place where every turn of
every agent ends, `PromptQueue._finish_turn`.

### How it is used

- The **Goal** chip in the composer picks a cap: up to 1, 3, 5 or 10 more
  turns. The next message sent is then the goal. The chip goes back to "off"
  by itself: one message, one goal.
- The agent gets the message with a short block of rules after it: this is a
  goal; an automatic "continue" may follow up to N times; write a line
  `GOAL-DONE` when it is met, or `GOAL-BLOCKED: <what you need>` when it cannot
  go on without the owner.
- While it runs, a band above the composer shows the goal, the count
  ("automatic 2 of 3") and **End goal**. Each automatic message is drawn in the
  conversation as such, and a line says why the goal ended. All of it is saved
  with the thread.

### Every way out

After each turn, in this order:

| The turn… | The goal |
|---|---|
| did not end normally (error, stopped, closed) | stops |
| ended with `GOAL-DONE` | ends: met |
| ended with `GOAL-BLOCKED: …` | stops, and shows what the agent needs |
| had an approval nobody answered until it timed out | stops: nobody is there to approve |
| ended while a message of the owner's waits | stops; his message goes next |
| was the last one the cap allows | stops |
| ended with under 10 % of the agent's quota window left | stops |
| anything else | one "continue" is sent and counted |

And at any moment: the owner writing a message, pressing Stop or pressing End
goal ends it at once. End goal lets the running turn finish; Stop does not.

Things worth knowing:

- Only a line of its own counts as a declaration, and the last one wins. An
  agent that repeats the rules ("I will write GOAL-DONE when…") has declared
  nothing. Decoration is tolerated (`**GOAL-DONE**`), because agents add it.
- The automatic message never answers an approval: it is only sent between
  turns, and an approval belongs to a turn that is still running. An approval
  the owner answers, allowing or denying, does not stop the goal. One that
  times out does. So in Confirm mode a goal still waits for every write and
  command; it saves typing "continue", not approving.
- A goal is never queued. It starts only on an idle agent with nothing waiting.
- The quota is the least that is left among the agent's windows on the Quotas
  page (Claude, Codex, Gemini, OpenCode Go). No reading means no quota check;
  the cap still holds. A local model through OpenCode uses no quota.
- The cap counts automatic messages, so "up to 3" is at most four turns.

### Why not the agents' own goals

Codex has `thread/goal/set` (objective, status and a token budget; read from
its schema on Marco's PC, 2026-11-29), and OpenCode and Gemini list a `/goal`
command. They were weighed first, as the plan asked, and not used: Codex's only
limit is a token budget and it starts its turns by itself, so "at most N turns"
and the ways out above could not be the same for the four agents, or be
checked by Baton. Typing `/goal` to an agent still reaches the agent's own
feature, outside these limits.

### Verified

`tests/test_chat_goal.py` (what counts as a declaration; the cap; done and
blocked; a message, Stop and End goal; an unanswered approval; the quota;
nothing sent after close; the refusals; Claude Code and Codex on the same
loop) and the browser test (chip, band, automatic messages, reload).

In Baton's own chat on the PC (2026-11-30), with a goal that needs three turns
("write one number per turn; done when you have written 3"):

| Agent | What happened |
|---|---|
| Claude Code (Haiku) | "1", continue, "2", continue, "3" and `GOAL-DONE`: ended as met after 2 of 5 |
| Codex (`gpt-6-luna`) | the same, with `GOAL-DONE` on a line of its own |
| Gemini (`gemini-3.8-flash`) | one turn, then stopped: 1 % of its weekly quota was left. The quota exit, with a real reading |

Also with Claude Code: asked for something it could not know, it wrote
`GOAL-BLOCKED` in its first turn and the goal stopped showing what it needed;
with a cap of 1 on a longer job it got exactly one automatic message. There it
declared itself blocked "because the automatic turns ran out", so the last
message now says that running out is not a reason for `GOAL-BLOCKED`.

Not run: OpenCode (its key answered 403), Gemini's loop beyond the first turn
(its quota), a goal with real approvals in the middle, and a long real job.

### Approval timeout ordering (GN-77, 2026-12-02)

`answer()` in all three chat backends (`AgentChat`, `ClaudeChat`, `CodexChat`)
used to pop the request from `pending`, write the denial to the agent's stdin,
and only then emit `permission_done`. When a timeout fired and the agent
finished the turn before the timer thread ran `emit()`, `_finish_turn()` saw an
empty `pending` map and no `permission_done` event yet, so `_goal_after_turn()`
launched one extra automatic turn (and the late `permission_done` then stopped
the goal after that turn).

Now each backend pops `pending` and emits `permission_done` atomically under
`self.cond` *before* writing the response to the agent subprocess (keeping pipe
I/O outside the lock). Starting a permission follows the same rule: `pending`
and `permission` are recorded under `self.cond` before the timeout timer starts.
This closes both the goal-continuation race and the gap where
`chat_approvals.state()` could briefly see an answered request as expired.
Verified by `test_approval_timeout_is_recorded_before_the_agent_can_finish_the_turn`
across ACP, Claude Code and Codex, plus 50 consecutive runs on Windows.

## Step for you (CH-06, 2026-11-30)

Some steps an agent must not or cannot do: sign in, type a secret, approve
something in a web page, run a command outside its folder. Asked in prose, such
a step is easy to miss in a long answer. Now the agent hands it over as a card:
what to do, why, where, and the command if there is one, with **Copy**,
**Done** and **Skip**. Huo never runs it, and the card says so.

### How each agent does it

Marco chose (2026-11-30) a block in the answer for the CLI agents, the same
idea as `NOTE-PROPOSAL:` and `GOAL-DONE`, instead of a tool of Baton's:

    ```step-for-you
    what: Sign in to the GitHub CLI
    why: The push needs your account, and I must not handle credentials.
    where: C:\IA\pruebas-opencode
    run: gh auth login
    ```

`what` is required; `run` comes last and may take several lines. The server
reads it in `baton/chat_steps.py` and the page in `chat-common.js`
(`splitSteps`), with the same keys and limits; a test checks they agree. While
the answer is still arriving, a block that is not closed yet is hidden rather
than shown raw.

The agents learn the format from a short block of instructions, `HINT` in
`chat_steps.py`, given where each one takes instructions:

| Agent | Where the format goes |
|---|---|
| Claude Code | `--append-system-prompt` (2.1.331 has it, checked on the PC) |
| Codex | `developerInstructions`, with the plan tool's sentence |
| Gemini, OpenCode | the end of the first message of a new session (ACP has no system prompt). The page and the saved thread show the message without it |

A local model gets a real tool, `step_for_you`, because there Baton is the
harness ([local-harness.md](local-harness.md#step_for_you-ch-06-2026-11-30)).
The trade-off of the block: a model can get the format wrong and then the step
is just text, and the agent's turn ends when it hands a step over. In exchange,
nothing new can call into Baton, and the four agents work the same way.

### What Done and Skip do

They send the agent a message of the owner's with fixed text: `Done: <what>`,
or `Skipped: <what>. Go on without it if you can, or say what is blocked.`
Nothing else from the page reaches the agent. Like any message of his:

- while the agent is working it waits in the queue (CH-02);
- it never answers an approval that is waiting;
- it ends a goal (CH-05). A goal also stops by itself when a turn hands over a
  step, because nobody does it by continuing.

The answer is saved with the thread (`step-done:<id>` on the message), so after
a reload the card shows it was done or skipped. A card nobody answered can
still be answered later, from any device. Copy only copies.

### Verified

`tests/test_chat_steps.py`: the grammar; each agent gets the format, once and
only where it should; Done and Skip as messages, queued while busy, saved; the
refusals (bad id, bad outcome, no page token); a goal stopping; the local tool
waiting, answered once, timing out. The browser test draws, answers and reloads
a card, and checks the local model's card and the page's reader.

In Baton's own chat on the PC (2026-11-30), asked in Spanish for help to push a
folder to GitHub with `gh`, which has no session and which the agent must not
sign in to:

| Agent | What happened |
|---|---|
| Claude Code (Haiku) | a well-formed block (`gh auth login --web`, where and why); after Done it went on, asking whether the repository should be public, and ran nothing |
| Codex (`gpt-6-luna`) | a well-formed block. Skip pressed on the card in the page: saved as `step-skipped:<id>`, still shown as skipped after a reload, and the agent answered that it cannot go on without the sign-in |
| Gemini (`gemini-3.8-flash`) | a well-formed block from the instructions at the end of its first message; the saved message does not contain them |

Not run: OpenCode (its key answered 403) and a real local model with
`step_for_you`.


## Workers from the chat (CH-07, 2026-11-30)

A long piece of work often has parts that can run on their own: "write the
tests for this module", "check the other repository". Now a plan item or an
answer can be sent to a **worker**, and the conversation goes on while it runs.

### What a worker is

A worker is an ordinary task of Baton's queue: its own worktree, its own agent
and model, a pull request at the end (or, in a work folder, the folder itself,
as any folder task). The only new thing is a link: the task remembers the
conversation that launched it (`tasks.chat_thread_id`).

Why the queue and not sub-sessions inside the chat: the queue already isolates
the work, limits what runs at once, respects quotas, reviews OpenCode's and
local models' output and survives a restart. A second system would have to
earn all of that again. The worker also follows exactly the rules of
**New task**: the same agents, the same model check (`local_choice` in
`routes/tasks.py`, now shared by both), the same work-folder limits.

### How it looks

- **Launch:** a **Worker** button on each plan item and under each answer, and
  **New worker** in the conversation's menu. It opens a form in the chat:
  title, instructions (the item or the answer, editable), an optional block
  with the end of the conversation (a worker starts cold in its own worktree),
  and agent, model and effort, starting from the conversation's own.
- **A card per worker** where it was launched, with its state, the step it is
  on, and links to the task and its pull request. The page asks
  `GET /api/chat-threads/{id}/workers` every 4 s while a worker runs, and not
  while the page is hidden.
- **The result** arrives as a card when the worker ends: its report, or why
  it failed.
- **Give to the agent** puts the result in the composer, framed as a report
  from another task (`Report from the worker "…" (Baton task …), status: …`).
  Marco reads it, edits it if he wants, and sends it.

### Nothing reaches the agent by itself

A worker's report is text written by another agent. Whether it reaches the
conversation's agent is Marco's decision, the same rule as notes (CH-09) and
steps (CH-06). That is also why the result is not delivered to a running goal
(CH-05): a goal keeps going only on its own "continue" messages.

### Where the lines are saved

Two system messages in the conversation, written only by the server (the page
cannot write them: one forged result would hide the real one):

| meta | content | when |
|---|---|---|
| `worker:<task id>` | the title | at launch, so a reload draws the card in the same place |
| `worker-result:<task id>` | the report | when the task ends |

The result is saved by the runner's end-of-task hook and again, if missing,
whenever the page asks for the workers. The second path covers the ends the
runner does not announce: a task cancelled while queued, one marked failed
after a restart. A lock and a check on the meta keep it to one line.

### Limits

- Agent conversations only. The local model's chat keeps its messages in the
  page and saves them whole, so a line added by the server would be
  overwritten. CH-13 kept that chat's conversation in the page (Marco's
  choice), so workers there would need the server to keep it first.
- Where the conversation works decides where its workers do: a repository
  Baton tracks and has cloned here, or a work folder (then only Claude Code,
  Codex and Gemini, as for any folder task). Not the scratch folder.
- Up to 5 unfinished workers per conversation; the queue still runs them in
  turn with everything else.
- If the agent's turn is still streaming when a result arrives, the result
  shows below the answer while live, and above it after a reload (the answer
  is saved when its turn ends).

### Checked with the real agents (CH-14, 2026-11-30)

On Marco's PC, in a Codex chat (GPT-6-Luna, low) on `Marcobm1/baton`:

- The Worker button under an answer opened the form with the conversation's
  agent, model and effort. A read-only worker ("count the `.py` files directly
  in `baton/`") ran in its own worktree and ended with no changes; its card
  went from running to "no changes" and the result card arrived.
- "Give to the agent" filled the composer; sent with a request to check it,
  the chat's Codex listed the folder (one approval) and said the worker was
  wrong. The worker had answered 12; the chat's agent 57; the folder holds 58.
  Both numbers are the models' mistakes, not Huo's, and the case is the reason
  a result reaches the agent only through the owner.
- After a reload both cards were drawn once; the task page links back to the
  conversation. The repository stayed clean.

Not checked: Claude Code, Gemini and OpenCode as workers, a worker that opens a
pull request, and one in the Desktop work folder.

Code: `baton/chat_workers.py`, `baton/routes/workers.py`,
`baton/static/chat-workers.js`. Tests: `tests/test_chat_workers.py` and, with
`BATON_VISUAL_SMOKE=1`, `tests/test_chat_workers_browser.py`.

## Changing the model and effort between turns (GN-46, 2026-11-30)

The model and effort chips used to lock after the first message. Now they stay
open between turns: pick another model or effort and the agent switches without
starting over. The conversation, its session and its context are kept. While a
turn runs, or while messages wait in the queue, the chips are locked. A change in
the middle of a turn would land halfway through the work. A line in the
conversation marks the switch ("From here on: Sol · effort High"), and the
history saves it, so a reload shows it at the same place.

### How each agent switches

Each one has its own way, checked on Marco's PC on 2026-11-30 before writing code:

| Agent | How | What says it worked |
| --- | --- | --- |
| Claude Code 2.1.331 | Control requests `set_model` and `apply_flag_settings` with `{"effortLevel": ...}` | `get_settings` → `applied.model`, `applied.effort` |
| Codex 0.171.0 | `turn/start` takes `model` and `effort`, which hold "for this turn and subsequent turns" (schema) | `thread/resume` in a new process reported the new pair |
| OpenCode, Gemini (ACP) | `session/set_config_option`, the same call as at the start | Its answer carries the option's `currentValue` |

What the checks found:

- Claude Code takes an alias (`opus`) and applies the full name
  (`claude-opus-5-5`). The line on the page shows both.
- Claude Code with `effortLevel: null` goes back to the model's own default,
  even when it was started with `--effort high`. Baton uses `null` for
  **Default**.
- Codex keeps an effort once one is sent. Leaving it out does not go back to the
  default. For **Default**, Baton therefore sends the effort the thread started
  with: Codex's own choice from its config, reported by `thread/start`. In a
  resumed thread that is unknown, so Baton uses the model's
  `defaultReasoningEffort` from `model/list`.
- ACP: Baton remembers the effort the agent had before Baton touched it, and uses
  that for **Default**. An effort the new model does not offer falls back to
  **Default**, with the same notice as at the start.

The change is checked on the server the same way as at the start: the model must
be in this agent's catalogue, an abliterated model is refused, and in All
permissions OpenCode stays on local models. If the agent refuses, the
conversation keeps what it had and the page says why. The thread record
(`chat_threads.model`, `.effort`) is updated, so a conversation that is reopened
or resumed later starts with what was in force.

During the switch the conversation counts as busy for a moment. A message
written then waits in the queue and goes out right after the switch, so it never
reaches an agent that is half switched (`baton/chat_settings.py`).

**Family.** The model chip still has its family tabs (providers in OpenCode).
Picking a model from another tab works the same way, because it is still the same
agent. Changing the *agent* (Claude Code → Codex) is a new conversation: one
agent cannot read another one's session.

**Local chat.** The local chat already allowed changing model and effort between
messages, because each request carries the whole conversation. Nothing changed
there.

### Checked with the real agents (2026-11-30)

On Marco's PC, through the page's own chips, each switch followed by a turn:

- **Claude Code** (Confirm, scratch folder): Haiku 5.5 at Low → Sonnet 5.5 at
  High. Claude Code's own session log records `claude-haiku-5-5` for the first
  answer and `claude-sonnet-5-5` for the second, in the same session. After a
  reload, the two lines and the chips (Sonnet 5.5, High) were still there.
- **Codex**: GPT-6-Luna at Default → Low → GPT-6.2-Sol. After closing the
  conversation, a separate `codex app-server` resumed the thread and reported
  `gpt-6.2-sol` / `low`. That is what a reopened conversation starts with.
- **OpenCode**: DeepSeek V4.1 Flash at Default → Beam Free at High. OpenCode
  confirmed each value in its `configOptions` answer, and the next turn answered.
- **Gemini**: not checked; its quota was out. It uses the same ACP path as
  OpenCode.

### Confirm ↔ All permissions in a running conversation

The mode chip also opens between turns. Changing the mode is different from
changing the model. In "On this computer" the agent runs on this computer; in
All permissions and in Confirm (Claude Code and Codex since GN-178, Gemini and
OpenCode since GN-179) it runs in its Docker container, with its own login (an
auth volume). A session cannot move between
the two places, so Baton:

1. checks the switch as it checks a start: no turn running and nothing queued,
   never an abliterated model, OpenCode only with local models, not in a work
   folder, and the container ready (or what is missing, step by step);
2. starts a **new session** in the other mode, before touching the old one, so a
   failure leaves the conversation as it was;
3. closes the old session, keeps the thread, the plan and the history, and marks
   the switch with a line ("From here on: All permissions, in an isolated
   container…"), saved like the others;
4. gives the new session the conversation so far **with the next message**,
   inside `<earlier-conversation>` (`baton/chat_handover.py`). That is the
   owner's messages and the agent's answers, built from the saved history.
   Tool results, reasoning and Baton's own lines stay behind. A long conversation
   keeps its latest messages (40,000 characters) and says how many were left out.
   The owner's notes and the step format go with that message again, as with any
   first message. The page shows his message as he typed it.

What the new session does not have is the old one's internal state: files it had
read, tool output, its own compacted summary. It knows what was *said*, not
everything that was *seen*. That is why the chip says so before the click.

Checked on Marco's PC (2026-11-30) with OpenCode and Inkling 2 Mini in the scratch
folder. In Confirm, the owner asked it to remember a keyword, GIRASOL. Inkling tried
a command, which asked first and was denied. Between turns the mode chip
switched to All permissions: a new session in the container, with the line in
the conversation. Asked to add "the keyword from before" to a file, it did so
without asking. Its reasoning names the earlier conversation as the source, and
it even set aside an old test file in the folder that says "girasol 42". Windows
showed the line. After a reload the line and the chip were still there, and
switching back to Confirm worked. Claude Code, Codex and Gemini waited for their
login in the sandbox (GN-65).

Then, once Marco had signed them in (2026-11-30), the same test with
**Claude Code** (Haiku 5.5) and **Codex** (GPT-6-Luna, low): each was started in
Confirm and given a keyword, then switched to All permissions. Each wrote the
keyword into a file created on Windows, from its container, without asking, and
Windows showed it. Codex's first try failed with "401 Unauthorized". Its login
had not finished: the volume held only `auth.json.lock`. Huo had still offered
All permissions, because it checks only that the volume exists (GN-67). A second
`baton sandbox-login codex` fixed it (`codex login status`: "Logged in using
ChatGPT"). Gemini waits for GN-66.

`Shift+Tab` still cycles the mode before the first message, but not in a running
conversation. Raising a running agent to All permissions takes a deliberate click
in the chip, not a stray key.

### All permissions says what is missing

The **All permissions** option used to be disabled with one fixed sentence. Now
`sandbox_setup()` (`baton/sandbox.py`) lists what is missing, in order, and the
page shows it:

1. `install`: no `docker` on this computer.
2. `start`: Docker is installed but its engine does not answer
   (`docker version` has no server). Docker Desktop is closed or has crashed.
3. `image`: the sandbox image is not built, with the exact `docker build` command.
4. `login`: the agent never logged in inside the sandbox (its auth volume does
   not exist), with the exact `baton sandbox-login <agent>` command.

Without a running engine the image and the login cannot be checked, so only
`start` is shown until Docker runs. Starting a conversation in All permissions
anyway gets the same text in the 403.

### All permissions on Windows: checked (2026-11-30)

Docker Desktop on Marco's PC had stopped starting. Its engine failed to remove
two old AF_UNIX socket files left from 2026-11-27, which Windows refused to
delete even with WSL shut down (error 1920): `%LOCALAPPDATA%\Docker\run\dockerInference`
and `%LOCALAPPDATA%\docker-secrets-engine\engine.sock`. Renaming the two folders
to `*.old-20261130` let Docker create fresh ones, and the engine started (29.5.2).
If it happens again, do the same. Avoid "Reset to factory defaults", which also
deletes images and volumes.

`baton-agents-sandbox:latest` was then built from `docker/agents-sandbox.Dockerfile`
(Claude Code 2.1.332, Codex 0.172.0, agy 1.5.20). Logging the CLIs in is still
the owner's step (GN-65): it is his account, and Baton never handles it.

With Baton's own hardening flags (`--cap-drop=ALL`, `no-new-privileges`, user
`agent`, only the folder mounted), a container:

- created and edited files in `C:\IA\pruebas-opencode`, and Windows saw the
  changes at once, including an edit to a file created on Windows;
- **could not use git** in a repository mounted from Windows. Inside the
  container the files belong to root while the agent runs as uid 1000, so git
  stops with "detected dubious ownership". An agent in All permissions could
  not even run `git status`.

The fix: both containers (agents and OpenCode) get `safe.directory=/workspace`
through `GIT_CONFIG_*` environment variables (`GIT_SAFE_WORKSPACE` in
`baton/sandbox.py`). Only the mounted folder is trusted, the one the owner chose.
`*` would trust every repository. The setting needs no image rebuild and writes
nothing into the folder. Checked: `git status` and a commit inside the
container worked, and Windows' own git saw that commit.

**OpenCode and the local model.** The first real All permissions conversation
(OpenCode, Inkling 2 Mini) failed with "Authentication required". The container
does reach llama-server: Docker Desktop forwards `host.docker.internal` to this
computer's 127.0.0.1. But Marco's `~/.baton/models.json` starts llama-server with
`--cors-origins localhost`, which answers 403 "Cross-origin request not allowed"
to any request whose `Host` header is not localhost. OpenCode shows that 403 as an
authentication error. The provider config Baton puts in the container now sends
`Host: localhost:<port>` (`local_provider_config` in `baton/sandbox.py`). Marco's
setting stays as it is, so a web page in the browser is still refused, and
llama-server still listens on 127.0.0.1 only. Checked by hand first: with the
header, OpenCode in the container answered through Inkling.

**End to end through Huo** (2026-11-30): a `/chat` conversation with OpenCode,
Inkling 2 Mini and All permissions in the scratch folder ran in its container
(`isolated`). Asked to add a line to a file created on Windows, it did, keeping
the file's CRLF line endings, and Windows showed the new line. No approval was
asked, as All permissions intends.

One limit: `safe.directory` covers exactly `/workspace`, the folder that was
chosen. A repository in a *subfolder* of it (possible in the scratch folder) is
still refused by git. The container's git (2.39, Debian 12) does not support
`/workspace/*`, and `*` would trust every repository the container sees. In
normal use the chosen folder is the repository itself, and that works.

So the container can make Windows-native edits, and a separate host mode is not
needed for that. This keeps the permission boundary simple: All permissions
always means "inside the container, this folder only".

## Approvals in "Needs attention" (GN-83, 2026-12-02)

Since HX-127 they are in [the inbox](inbox.md), and since HX-139 only there: the box on Projects is gone.

A conversation in Confirm mode stops until the owner allows or denies each
command or edit. The question used to show only on the chat page (and as a
Telegram reminder after 30 s). Now the projects page lists it first in its
"Needs attention" box: the agent, what it asks, how long it has waited and a
link to the thread. Idea from Orca's phone inbox, approvals first
([review](orca-t3code-review.md), item 3).

**What is listed.** Only what the server can verify: the questions in the
`pending` map of a conversation that is open right now
(`chat_approvals.pending`, over `AgentChats.open_chats()`). Nothing is stored:
a restart ends the conversations and empties the list with them. The waiting
time comes from `Permission.created`. Local-model harness runs are left out:
their questions live in a single request stream, with no thread to link to.

**Checked again on open.** The link is `/approvals/<chat>/<id>`, not the thread
itself. It looks the question up again (`chat_approvals.state`): still pending,
it redirects to `/chat?agent=…&thread=…`, where the question waits with its
buttons (a running turn is replayed on reload). Otherwise it redirects to the
same thread with `approval=answered` or `approval=expired`, and the page says
so. The `agent` and `thread` in the link are used only when the conversation is
gone; the chat page accepts only those two notice values.

**Checked again on answer.** A second answer (another device, an old page) used
to get "This request is no longer pending". Now the server reads the
question's `permission_done` event: `allowed`/`denied` answers 409 "Already
answered"; `timeout`, `cancelled` (turn stopped, chat closed) or no event
answers 404 "Expired". The chat page labels the question with either.

**Freshness.** The box is part of `#projects-live`, so it refreshes every 60 s
without a reload ([live updates](live-updates.md)); answering and coming back
to `/` shows it gone at once.

### Verified

`tests/test_chat_approvals.py`, against the fake ACP agent: a pending write is
listed with agent, waiting time and link, and the link leads to its thread; once
answered it leaves the list, a second answer gets 409 and the old link says
"already answered"; one denied by its timer, or in a closed conversation, says
"expired".

## Questions with options (GN-163, 2026-12-08)

Claude Code can ask the owner a question with options in the middle of a turn
(its `AskUserQuestion` tool). The chat shows it as a card: one button per
option, "Something else…" for the owner's own words, several choices where
Claude allows them, and "1 of 3" when it asks more than one thing at once.
Nothing is sent until "Send answers"; "Don't answer" tells Claude the owner
chose not to.

### Why it was off, and what changed

Phase 2 (2026-11-25) started Claude with `--disallowedTools AskUserQuestion`
without writing down why. The likely reason: Baton had no way to show a
question, and the only answer it could send was the approval's Allow, which
hands Claude no answers. Checked live on this PC with `claude.exe` 2.1.331
(2026-12-08, model `haiku`, an empty scratch folder, one test question):

- The question comes as an ordinary approval request, with the tool's input:

  ```json
  {"type": "control_request", "request_id": "…", "request": {
    "subtype": "can_use_tool", "tool_name": "AskUserQuestion",
    "input": {"questions": [{"question": "Which fruits do you like?", "header": "Fruits",
      "multiSelect": true, "options": [{"label": "Apple", "description": "…"}, …]}]},
    "tool_use_id": "toolu_…", "requires_user_interaction": true}}
  ```

- The answer is `allow` with Claude's own input plus `answers`, keyed by the
  question's exact text; several choices joined with `", "`:

  ```json
  {"behavior": "allow", "updatedInput": {"questions": […],
    "answers": {"Which fruits do you like?": "Apple, Pear"}}}
  ```

  Claude then reads back `Your questions have been answered: "…"="Apple, Pear"`.
- In Full mode (`--dangerously-skip-permissions`) the question still comes
  this way when `--permission-prompt-tool stdio` is also passed, so Baton now
  passes it in both modes. With bypass on, nothing else came over stdio; if
  something ever does, it is asked like in Confirm mode, never allowed unseen.

### Rules

- **Never answered by itself.** Allow is not an answer: the approval endpoint
  refuses it with 400, `ClaudeChat.answer(id, True)` returns False, and
  Telegram gets no Allow once / Deny buttons for a question. Only
  `POST /api/agents/{chat}/question` with the owner's choices answers it.
- **Same clock as an approval.** No answer in 10 minutes denies it ("The user
  did not answer in time."); Stop and closing the chat cancel it.
- **Checked against the question.** `chat_questions.build_answers` accepts only
  the options shown, one for a single choice, and an answer for every
  question; anything else is a 400 and nothing changes. Questions Baton cannot
  show (none, repeated texts, over 1,000 characters) are denied at once with
  "Ask in plain text instead."
- **Everywhere an approval goes.** It waits in the same `pending` map, so the
  chat list's "approval" dot, "Needs attention" (tagged "Question") and its
  `/approvals/…` link work unchanged; the Telegram reminder lists the
  questions and options and links to `/chat`.
- **History.** The tool row reads as the first question and keeps Claude's
  read-back of the answers, so a reopened chat still shows what was answered.

### Codex

`codex-cli` 0.171.0 has the same idea, but **experimental**:
`codex app-server generate-json-schema` lists a server request
`item/tool/requestUserInput` (`ToolRequestUserInputParams`: `questions` with
`id`, `header`, `question`, `options`, `isOther`, `isSecret`, plus
`isBlocking`) answered with `{"answers": {"<question id>": {"answers": [...]}}}`.
Codex sends it from its plan collaboration mode, which Baton's chats do not
use. Baton still answers any request it does not offer with a JSON-RPC
error, so nothing hangs. Adding it is a separate task once the protocol is
stable; the card and endpoint here are shaped so it could reuse them.

### Verified

- Live on 2.1.331, Confirm and Full mode: the shapes above.
- `tests/test_gn163_ask_questions.py`: parsing and answer checks, the command
  line, the card's event, answers in `updatedInput`, Allow refused, skip /
  timeout / cancel, refused questions, the inbox, the Telegram text without
  buttons, and an end-to-end run with the fake CLI (`ask` in
  `tests/fake_claude_chat.py`).

## Folded steps (GN-165, 2026-12-08)

When a turn ends, its tool rows fold under one line: `Worked 4m 12s · 14 steps · 3 files +42 −7`.

- **Time**: from the first tool event to the `done` event (each event now carries `ts`, the server's clock). In a reopened chat it is the owner's message to the last answer of that turn (`created_at`).
- **Steps** = tool rows (the "step for you" cards are not tool rows). **Files and lines** come from the tools' diffs.
- The rows keep their place between the text bubbles: the fold only hides them (`.ag-folded`), so the order of the chat never changes. Question cards (GN-163) and approvals are never part of it.
- A failed step opens the fold. Per device (localStorage `baton-chat-steps`, set in the "⋯" menu, "Steps"): **Show all** (no fold), **Fold finished** (default), **Only problems** (folded, but a failed row stays visible).
- Live (`agents-chat.js`, on `done` and before the next message) and reopened (`foldSavedTurn`). Local-model chats (`chat.js`) do not fold: they have no per-turn event times.
- Checks: `tests/test_gn165_fold_turn.py`; rendered, `BATON_VISUAL_SMOKE=1 pytest tests/test_gn165_fold_browser.py`.

## Continue in another agent, and compact first (GN-166, 2026-12-08)

Spec: the GN-166 row in [t3code-review-3.md](t3code-review-3.md#accepted-gn-146-to-gn-169) (proposals C5 and C14).

**Continue in…** ("⋯" menu, and "Continue in X" on the [usage-limit card](usage-limit.md)) carries a chat
on with another agent in the same folder:

1. The card lists the other agents, most quota left first (`GET /api/chat-threads/{id}/continue`,
   `chat_continue.targets` over `next_step.rank_agents`): only installed ones, none whose quota is used
   up, and in a work folder only Claude Code, Codex and Gemini (`FOLDER_AGENTS`).
2. A tap: `POST /api/chat-threads/{id}/continue {agent}` makes a new thread for that agent with the same
   folder and title, and writes one line in each (`continued-from` / `continued-to`, content
   `<agent> <thread id> <title>`), drawn as "Continued from Claude Code: title →" and back. Only the
   server writes them: `POST …/messages` refuses those metas, so a page cannot point a chat at another
   conversation. What was in the composer (or, from the card, the last message) waits there as a draft.
3. The owner picks model, effort and mode as for any chat and sends. `POST /api/agents` with that
   thread sees the `continued-from` line and no message of the owner's yet, reads the source thread
   **then** (so it holds everything said up to that moment) and sets `_carry` to
   `chat_handover.handoff()`: the owner's messages and the other agent's answers, labelled with its
   name, oldest first, cut from the start past 40 000 characters. It goes before the first message
   only; the saved message is what the owner typed.

Why a new thread and not a new session of the same one (as the mode switch does, GN-46): each thread
has one agent, which the list, resume and the model chips rely on; two linked threads keep both
histories whole and each resumable. Why the handoff is read at the first message and not at the tap:
the source may still be answering, and nothing is sent until the owner writes.

**Compact first, then send.** From 80 % of the context (the same threshold as "Compact and continue",
`chat_context.OFFER_AT`), Send on an idle agent that can compact asks first: "Compact first, then send",
"Send anyway" or "Cancel". The first starts the compaction (`POST …/compact`) and then posts the message,
which the server queues behind the compaction turn. It goes right after a compaction the agent
confirmed; after one that failed (no `compacted` event) the queue is **held** (`_turn_ended_well` in
`chat_queue.py`), so nothing is sent into a context that is still full. "Send anyway" is not asked again
until the context reaches 90 % or is compacted. A goal's message is never queued, so it is not offered there.

- Code: `chat_continue.py`, `chat_handover.handoff`, the two routes and `_carry` in `agents_create`
  (`routes/chat.py`); `continueIn`, `showContinue`, `linkLine`, `offerCompact` in `agents-chat.js`;
  `BatonChat.createContinueCard` and `continueIn` in the limit card (`chat-common.js`).
- Checks: `tests/test_gn166_continue_in.py`; rendered, `BATON_VISUAL_SMOKE=1 pytest -n0
  tests/test_gn166_continue_browser.py` (desktop and phone: compact first, then Continue in Codex and back).

## Fork from here and Ask aside (GN-164, 2026-12-08)

Spec: the GN-164 row in [t3code-review-3.md](t3code-review-3.md#accepted-gn-146-to-gn-169) (proposal C2).

**What the CLIs offer** (checked on this computer, 2026-12-08):

| CLI | Fork | Fork at an earlier point | Throwaway |
| --- | --- | --- | --- |
| Claude Code 2.1.331 | `--resume <id> --fork-session` (new session id, the old one untouched) | hidden `--resume-session-at <message id>`: needs the CLI's message ids, which Baton does not save | `--no-session-persistence` (only with `-p`) |
| codex-cli 0.171.0 | `thread/fork {threadId}` | `lastTurnId` (inclusive): needs Codex's turn ids, not saved either | `ephemeral: true` |

Gemini (`agy`) and OpenCode chats have no session Baton resumes, so they fork as text.

**Fork from here.** Every saved answer, and the last live one, has "Fork from here" next to Copy and Quote.

1. `POST /api/chat-threads/{id}/fork {message}` (`message` = the saved message id; empty = the last
   answer) makes a thread for the same agent, folder, model, effort and mode, titled "<title> (fork)",
   copies the saved messages up to and including that answer (`chat_fork.copied`, without the source's
   own link and usage-limit lines) and links both ways with `forked-from` / `forked-to` lines, drawn
   like GN-166's ("Forked from: title →"). Only the server writes them (`POST …/messages` refuses the
   three fork metas).
2. **Native** when it was the last answer of an idle Claude Code or Codex chat with a saved session
   (`chat_fork.native_session`): a hidden `fork-session` line keeps that session id. The first
   `POST /api/agents` on the fork starts the CLI with `--fork-session` / `thread/fork`, if the session
   is saved and lives in the same place as the mode asked (container or this computer); the new
   session id is recorded with the first answer. If the CLI cannot fork it, the fork starts as text.
3. **As text** otherwise: `chat_handover.forked()` of the copied messages goes before the first
   message, once (like the GN-166 handoff, but labelled as the agent's own answers).

Why not fork at an earlier point natively: it needs the CLI's own message or turn ids for each saved
answer. Possible later (save them with the `done` event), but the text block already gives the right
conversation, and the latest answer, the common case, is native.

**Ask aside** ("⋯" menu, Claude Code and Codex chats that have answered once): `POST /api/agents/{id}/aside`
starts a read-only, throwaway fork of the live session, even while a turn runs, shown in a sheet
(top right on a wide screen, so the composer stays free; a bottom sheet on a phone).

- Read-only: Claude runs in `--permission-mode plan` (never `--dangerously-skip-permissions`, even from
  All permissions) and Codex with `approvalPolicy: "untrusted"`; every permission request is then
  declined by Baton at once with no card (`read_only` in `chat_claude.py` / `chat_codex.py`), with a
  "Declined …: a side question is read-only" line in the sheet. Reading and searching still work.
- Throwaway: nothing is saved to the chat's history or to the resumable sessions, no Telegram lines;
  "Close" ends the process (closing the main chat closes its asides too).
- "Add to chat" quotes the last answer in the main composer under "From a side question:"; it is
  never sent by itself.

- Code: `chat_fork.py`, `chat_handover.forked`, `fork_flags` and `read_only` in `chat_claude.py`,
  `thread/fork` and `read_only` in `chat_codex.py`, `fork`/`aside` in `AgentChats.create`, the fork and
  aside routes and the pending fork in `agents_create` (`routes/chat.py`); `attachFork`, `openAside`
  in `agents-chat.js`.
- Checks: `tests/test_gn164_fork_and_aside.py` (fakes for both CLIs fork their memory); rendered,
  `BATON_VISUAL_SMOKE=1 pytest -n0 tests/test_gn164_fork_browser.py` (desktop and phone).
- Not checked live: the real CLIs' fork with Baton (the fakes follow the flags and methods above).
