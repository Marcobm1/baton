# Local Security & Subprocess Isolation

This document records the security boundaries added in Phase 1 of the hardening roadmap (`docs/hardening-roadmap.md`).

## 1. Subprocess environment isolation (`agent_env()`)

When Baton starts, it loads `.env` into its own process environment (`os.environ`). By default on both Windows and Linux, every child process inherits its parent's full environment.

To prevent any AI CLI or restricted agent (`opencode`, local AI, `baton delegate`, Agents chat, quota pings, model discovery, and reviewers) from reading Baton's secrets, all agent subprocesses receive a filtered copy returned by `baton.ping.agent_env()`.

Variables stripped case-insensitively:
- Every `BATON_*` variable (`BATON_ACCESS_KEY`, `BATON_OPENCODE_GO_KEY`, `BATON_OWNER`, `BATON_LOCAL_ROOT`, etc.)
- `GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_PAT`
- `ANTHROPIC_API_KEY` (so Claude Code always uses the subscription plan, not API billing)
- `OPENCODE_PERMISSION` and `OPENCODE_CONFIG_CONTENT` (so an inherited override cannot weaken Baton's deny-first OpenCode rules; Baton sets its own config after the filter where OpenCode needs one)

Baton's own process environment is never mutated, so its GitHub API calls, `git fetch`/`push`, quota checks, and authentication continue to work normally. For Claude Code and Codex tasks/reviews, `Ranking.worktree_env()` injects only `BATON_DELEGATION_DIR` *after* `agent_env()`, scoped to a temporary directory inside the task worktree.

## 2. Preventing local privilege escalation (`BATON_ACCESS_KEY`)

### Threat model
Baton runs full-permission auto-merging agents (Claude Code, Codex, Gemini) alongside restricted agents (OpenCode, local AI, and future containerized chats). Without authentication on `http://127.0.0.1:8787`, any restricted local process that can reach loopback could:
1. `GET /tasks/new` to scrape the CSRF token, and
2. `POST /tasks` to launch a full-permission Claude Code / Codex / Gemini task with auto-merge, start/stop local models, open an agent chat, or trigger a self-update.

### Design
Setting `BATON_ACCESS_KEY` in `.env` enables session-cookie authentication via a centralized HTTP middleware in `baton/web.py` (fail-closed by default):

- **Public routes:** only `GET/HEAD /healthz`, `GET/HEAD /static/*`, and `GET/HEAD/POST /login`.
- **Unauthenticated requests:** HTML `GET`/`HEAD` requests redirect (`303`) to `/login?next=<safe_path>` without rendering the main CSRF token; all `/api/*` requests and all non-GET/HEAD requests return `401 Unauthorized` before reaching any route handler—even if a CSRF token is supplied.
- **Session cookie (`baton_session`):** HMAC-SHA256 signed payload (`v3.<generation>.<first sign-in>.<expires>.<nonce>.<sig>`; older `v2.<generation>.<expires>.<nonce>.<sig>` and `v1.<expires>.<nonce>.<sig>` cookies still work, `v1` as generation 0) using a key derived from `BATON_ACCESS_KEY`. Flags:
  - `HttpOnly`: unreadable by JavaScript.
  - `SameSite=Strict`: never attached to cross-site navigations/requests.
  - `Secure`: enabled automatically when served over HTTPS (including behind Tailscale Serve via `X-Forwarded-Proto: https`) and omitted on plain `http://127.0.0.1`.
  - **30 days without use, 180 at most** (TL-06, [below](#sliding-sign-in-tl-06-2026-12-20)) and key-derived signature: sessions survive Baton restarts (`SelfUpdate`) on desktop and phone, while rotating `BATON_ACCESS_KEY` immediately invalidates every session.
- **Sign out every other device (GN-154):** see [below](#sign-out-every-other-device-gn-154-2026-12-07).
- **Read-only API tokens (GN-205):** a request with `Authorization: Bearer` is judged only by the read-only tokens (hash stored, created and revoked on /machines): `GET` on `/api/projects`, `/api/quotas`, `/api/machines` and `/api/alerts`, and `401` for everything else, public routes included. Machine heartbeats keep their own tokens. See [api-tokens.md](api-tokens.md).
- **The address of a recurring template (HX-79):** `POST /api/hooks/<8 hex digits>`, that path exactly, passes without a session; its route asks for the secret of that template or a signature made with it. Off until he makes the secret. See [recurring-tasks.md](recurring-tasks.md#called-from-outside).
- **Writing from Telegram (HX-128):** off until he turns it on. The bot is read from here, so no door opens. Only his own private chat counts; what arrives is a message to a conversation in its container, never a permission, an answer or a setting. A voice message is written down here and goes when he presses. See [telegram-write.md](telegram-write.md#what-holds-it).
- **Workflows (HX-80):** data, never code. A step's agent is always in its container, a command is only one he saved, and in a run that began with somebody else's words no command runs without his press (from a fork, never). See [workflows.md](workflows.md#what-holds-it).
- **Separate login CSRF + Origin check + rate limiter:** `/login` uses its own CSRF token (never exposing the authenticated form CSRF token) and throttles repeated failed attempts (`429 Too Many Requests` after 10 failures within 60 seconds).

### Why `Tailscale-User-Login` is NOT trusted on `127.0.0.1`
When Baton binds to `127.0.0.1:8787`, Tailscale Serve proxies phone requests to `127.0.0.1:8787`—the exact same loopback socket reachable by restricted local agents on the host. Any local process can spoof `Tailscale-User-Login` directly against `127.0.0.1:8787`, which would bypass authentication completely. Requiring the `BATON_ACCESS_KEY` cookie on each browser (again after 30 days without use, and at most every 180 days) closes that bypass with almost zero friction.

### Setup
Generate a random key and add it to `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```dotenv
BATON_ACCESS_KEY=<paste-generated-key>
```

Restart Baton, then sign in once from your desktop browser and once from your phone.

### One device at a time, and adding a phone with a QR code (HX-77, 2026-12-22)
Each signed-in browser has a name in Settings and can be signed out by itself, and a phone can come in with a
one-time code instead of the key: [devices.md](devices.md) says what the code is, how long it lasts and what it does
not protect from.

### Sign out every other device (GN-154, 2026-12-07)
For a lost phone, or a computer that was signed in and should not be, the
"Signed-in devices" row on `/settings` has **Sign out every other device**
(POST `/machines/sign-out-all`, with CSRF, Origin check and a confirmation).

- Every cookie carries a *generation* number inside its signed payload. Huo
  keeps the current one in the `meta` table of `baton.sqlite3`
  (`session_generation`) and reads it once at start; the middleware accepts a
  cookie only when its generation matches. The button adds one, saves it, and
  gives the browser that pressed it a fresh cookie, so it stays in.
- Why a counter instead of rotating `BATON_ACCESS_KEY`: rotating needs a `.env`
  edit and a restart from the PC, and every device must learn a new key. The
  counter ends the sessions at once, from any signed-in device, and the same key
  still works to sign back in.
- Why it is signed into the cookie instead of a list of sessions on the server:
  Huo stays stateless per device (no session table to grow or clean), and an
  attacker who edits the number breaks the HMAC.
- Cookies from before GN-154 (`v1`) count as generation 0, so the update signs
  nobody out; the first press ends them too.
- If the number cannot be read at start, Huo picks one no cookie carries (fail
  closed): every device signs in again, and logs the exception type.
- Left out (T3 Code P5): a device list and pairing links. They add a new way in;
  typing the key once every 30 days is rare (`docs/t3code-review-3.md`).

### Sliding sign-in (TL-06, 2026-12-20)
A cookie used to end 30 days after sign-in however much the browser was used,
so a phone that opened Huo every day still had to type the key once a month.
Now a session lasts **30 days without use, 180 at most**:

- The token carries the date of its first sign-in (`v3.<generation>.<first
  sign-in>.<expires>.<nonce>.<sig>`), signed like the rest.
- When a request passes the sign-in middleware with a valid cookie that has
  **under 15 days left**, the response also sets a fresh cookie: same
  generation, same first sign-in, 30 more days, but never past **180 days**
  after the first sign-in. At that limit nothing is renewed and the next
  sign-in needs the key.
- Not renewed: public paths (`/healthz`, `/static/*`, `/login`, the manifest
  and service worker) and Bearer requests (API tokens, heartbeats) never reach
  that step; a response whose route already set or deleted the cookie
  (`/logout`, "Sign out every other device") and a generation that changed
  during the request keep the route's answer, or the renewal would undo the
  sign-out.
- "Sign out every other device" and a new `BATON_ACCESS_KEY` still end every
  session: the renewed cookie is signed for the same generation and key. The
  device that pressed the button keeps its first sign-in date, so the button
  cannot stretch a session past 180 days.
- Cookies from before (`v1`, `v2`) were made at sign-in for 30 days, so their
  first sign-in is read as "end minus 30 days" and they slide too.
- Why these numbers: 30 days without use follows T3 Code
  (`auth/SessionStore.ts`, [plan](t3code-review-4.md#tl-06)); renewing only
  in the last 15 days keeps a `Set-Cookie` off almost every response; the
  180-day ceiling makes a stolen cookie that is kept in use die anyway. Why in
  the cookie and not a server-side session table: the same reason as the
  generation above, Huo stays stateless per device.

## 3. Avoiding `.cmd` wrappers on Windows (`find_codex()`)

Executing a `.cmd` or `.bat` npm wrapper on Windows implicitly invokes `cmd.exe`, which:
- interprets shell metacharacters (`&`, `|`, `<`, `>`, `^`, `%VAR%`) in CLI arguments (model names, effort levels, paths), and
- inserts extra `cmd.exe` / `node.exe` parent layers that complicate process-tree teardown.

`baton.ping.find_codex()` therefore prefers native binaries in this order on Windows:
1. Explicit `BATON_CODEX_BIN` if configured.
2. `codex.exe` directly on `PATH` (or any non-wrapper `codex` on `PATH`).
3. When `PATH` resolves to an npm wrapper (`codex.cmd` / `codex.ps1` / `codex.bat`), the native `codex.exe` shipped inside the adjacent `node_modules/@openai/codex*` package for the host architecture (`x64` / `arm64`), matching how `find_opencode()` resolves `opencode.exe`.
4. Only if no native binary exists anywhere does `find_codex()` fall back to the `.cmd` wrapper so custom installations keep working.

## Work folders: agents outside a repository (2026-11-29)

Marco chose to let agents work on his whole Desktop, in chat and in tasks. What
that changes, and what limits it:

- **Chat:** Confirm mode only. Every write and command waits for Allow or Deny;
  reads do not ask, so an agent there can read anything in the folder,
  including the `.env` files of the clones kept on the Desktop.
- **Tasks:** full permissions, like every task by Claude Code, Codex and
  Gemini, but in the real folder: no worktree, no pull request, no undo. The
  only record is the list of files created, changed and deleted
  ([work-folders.md](work-folders.md)).
- The browser can only name a folder by a key from `BATON_WORK_FOLDERS`. A path
  is refused.
- The folder is never passed to worktree or clean-up code, so cancelling a task
  cannot remove it.
- Agents whose work needs a review (OpenCode, local models) cannot run a task
  there, and Town Hall does not offer these folders.
- `agent_env()` applies as everywhere: Baton's own settings and tokens are not
  in the agent's environment.

## The owner's own tools for local models (CH-11, 2026-11-29)

Files in `~/.baton/tools` are code the owner chose to run, so the aim is that
nothing runs by surprise:

- Listing the folder parses each file with `ast`. No file is executed to be
  shown, so a file that appears there does nothing until the owner acts.
- A tool is off until turned on at `/tools` (CSRF-protected), and what is
  turned on is one SHA-256 of the file. An edited file is off again, and the
  helper process checks the hash once more before running.
- A tool runs in its own process with `agent_env()` (no `BATON_*`, no GitHub
  token), a time limit, and is stopped when the turn is cancelled. Baton's
  process never imports the file.
- `write` and `command` tools always wait for Allow or Deny, showing the tool,
  its file and the exact arguments. A tool cannot take the name of a built-in
  one.
- **Not protected:** the `risk` label is the author's claim and the process is
  not sandboxed. A tool marked `read` can do anything the owner's account can.
  Anything able to write into `~/.baton/tools` still needs the owner to turn
  the tool on; anything able to write `~/.baton/tools.json` could turn one on,
  and such a process can already run code as the owner.

## A tool server for agents: the plan tool for Codex (2026-11-29)

Marco's decision: Baton may give a terminal agent a tool of its own. The first
and only one shows Codex's plan (`baton/plan_mcp.py`).

- It is a separate process started by Codex, speaking MCP over its standard
  input and output. No port is opened.
- Nothing flows from it into Baton. Baton reads the plan from the tool call
  that Codex reports to every client, the same stream it already parses.
- It has one tool, which displays. It reads no file, starts no process, uses
  no network and gets none of Baton's settings. A test checks its imports.
- A plan is data: at most 50 items of 300 characters, shown as text. Nothing
  in it is run or followed.
- Any further tool for agents (a "step for you" card, for example) is a new
  decision, because a tool that does something is a different risk.
  The servers he adds himself are another matter: see "MCP servers" below (HX-69).

## Documents attached to a chat (CH-08, 2026-11-29)

- Files are parsed on this computer; nothing is sent anywhere to read them.
  PDF parsing is the one new place where Baton reads a complex format from a
  file: it uses `pypdf` (pure Python, no native code), bounded by size (8 MB)
  and pages (300), and any parsing error becomes a refusal.
- The type is decided by content. The file name is only a label: path parts and
  odd characters are removed before it is shown or used to name the saved copy.
- `.env`-style names are refused, because a message is stored with the thread.
- The endpoint that reads a file needs the CSRF token and stores nothing.
- A document cannot break out of its place in a local model's message: the
  closing delimiter is altered if it appears inside the text.
- One approval is answered by Baton itself: an agent reading a file inside its
  own conversation's upload folder (what the owner attached there). The path is
  resolved first, so a link pointing elsewhere, another conversation's folder
  or any other file outside the working folder still waits for the owner.

## Notes sent to every conversation (CH-09, 2026-11-29)

Text that every future conversation reads is the most valuable thing an
attacker (or a confused agent) could write: one poisoned line would steer
everything after it. So:

- No code path writes a note except two actions of the owner, both behind the
  CSRF token: Save on the Notes page, and Keep on a proposal card.
- A proposal is model output, and may have been shaped by a web page or a
  document the model read. It is shown as plain text in an editable box and
  does nothing until the owner keeps it. Read it as you would read any
  suggestion from a stranger.
- A notes file that changed outside Baton is not sent to any conversation
  until the owner has read and accepted it (its hash is compared with the one
  recorded at his last save). A task with full permissions can write to the
  file; it cannot make Baton use what it wrote. The record of accepted hashes
  is a file too: something able to rewrite both can already run code as the
  owner.
- Each file is limited to 6,000 characters, and a kept proposal to one line of
  300.

## Compacting an agent's context (CH-04, 2026-11-29)

- Compacting makes the agent forget detail, so it only starts with the owner's
  click (`POST /api/agents/{id}/compact`, behind the CSRF token). No percentage
  triggers it, and nothing an agent writes can.
- `/compact` is sent only to an agent that lists `compact` among its own
  commands; to any other it would be an ordinary message to the model.
- The meter keeps numbers only: tokens in use and the window's size. From
  Claude Code's `result`, which also carries `credential_expires_at`, nothing
  else is read ([how](agents-chat.md#context-meter-and-compact-and-continue-ch-04-2026-11-29)).

## A goal that keeps an agent going (CH-05, 2026-11-29)

A goal makes Baton send messages nobody typed, so its limits are the point:

- It only starts with the owner's own message (behind the CSRF token), with a
  cap from 1 to 10 that the server checks. Nothing an agent writes can start
  one, raise the cap or restart one that ended.
- The automatic message is fixed text from `baton/chat_goal.py` plus two
  numbers. Nothing the agent wrote is copied into it.
- It is never an approval and never answers one. Permission mode does not
  change: in Confirm mode every write and command still waits for the owner,
  and an approval left unanswered stops the goal.
- What the agent can do is end it early (`GOAL-DONE`, `GOAL-BLOCKED`). A page
  or file that tricks the agent into writing those lines stops the goal; it
  cannot extend it.
- A message from the owner, Stop, an error, a closed conversation or a quota
  window under 10 % all end it ([every way out](agents-chat.md#every-way-out)).

## Step for you (CH-06, 2026-11-30)

A step card shows a command an agent wants the owner to run himself. That is
its purpose, and also its risk: an agent misled by a web page or a file could
hand over a harmful command. So:

- Huo never runs it. There is no Run button, only Copy, and the card says the
  agent asked for it and that it should be read first.
- The block is text in the agent's answer, so no new way into Baton exists for
  the CLI agents. A local model's `step_for_you` tool runs nothing either.
- Done and Skip send fixed text with the step's name, cut to 200 characters,
  behind the page's token. They never answer an approval, and a step can never
  be allowed (nor an approval marked done).
- A goal stops when a step is handed over, so nothing continues on its own
  past something only the owner can do.


## Keys of a project (HX-140, 2026-12-24)

[project-keys.md](project-keys.md) says how they are kept, who gets them and what that does not stop. In short: encrypted by Windows for his
user, never shown again, given only to tasks of Claude Code, Codex and Gemini whose text is his, taken out of the output before it is
written, and looked for in every commit before a push. No key of an AI provider.

Unlike the values of an MCP server, these are in the agent's environment: its tests and its scripts have to find them there.

## MCP servers (HX-69, 2026-12-22)

[mcp-servers.md](mcp-servers.md) says what they are and how each agent gets them. They change two things: programs he adds run on this
computer as him, and Huo keeps keys of other services. What holds them:

- **Only he adds one**, from the page and with its token. No file of a repository can: `.mcp.json` and the like are not read.
  `agent-guard` refuses an agent that writes `~/.baton/mcp-servers.json`.
- **Where the keys are.** In `mcp-servers.json` of the data folder, as they are, readable only by his user (`0600`; on Windows his
  folder already is). Not in the database. This is the same protection `.env` has: a program that runs as him can read it. With `${NAME}`
  the key stays in `.env` and the list has only its name.
- **Never shown again.** The page gets that there is a value, not which. A saved value is sent only to the site it was written for: changing
  the address to another one asks for it again.
- **Never in a command line**, which every program of this computer can read, **nor in the agent's environment**, where any command it runs
  finds it. A conversation's agent gets them through its standard input. A task's, in a file of `mcp-run/` with the same permissions, which
  goes when the task ends (and at the next start, if the computer stopped). The headers of an address go to a task of Codex in its environment,
  with the order to leave them empty for the commands it runs.
- **A key in the arguments or in an address is refused** when it is recognised, with where to put it.
- **Not in errors, logs or conversations**: what a server or an agent says about a failure goes through `Given.hide()`, which takes out the
  values, and `secret_scrub`.
- **No key of an AI provider.** What looks like one of Anthropic, OpenAI or Google's models is not saved, nor passed on when a variable has it.
  Nor are Huo's own settings (`BATON_*`).
- **The program is the one of this computer.** It starts in the conversation's folder, so its whole path is worked out before: a repository
  cannot put an `npx` of its own in the way. A path that begins in the folder is refused.
- **Found in your agents** reads their files, takes the servers and lets go of the rest. No value leaves `mcp_read.py`.

**Not protected.** A server is not confined: a bad one can do anything he can. `npx` looks in the folder's own `node_modules` before the
internet. An agent that wants the keys of its servers can find them, because it holds them. And a server with a key that writes (GitHub's, for
example) can change things without passing by `agent-guard`, which looks at git: that is why its tools ask, and why where nothing asks it is out.
