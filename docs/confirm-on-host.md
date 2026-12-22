# Confirm mode on the host: options (GN-138, 2026-12-07)

**Status: decided (option B, GN-144); being built.** GN-178 (Claude Code and
Codex), GN-180 (mode chip), GN-179 (Gemini and OpenCode) and GN-181 (local
harness) are built; Marco's live check (GN-182) remains. This page answered the blocker in
`STATUS.md`: in Confirm mode an approved command ran as the host Windows user.

## The problem today

In the chat, **Confirm** starts the agent's CLI on this computer, in the chosen
folder, with Baton's environment filter (`agent_env()`). The CLI asks before
some actions; after **Allow** the CLI itself runs the action, as Marco's Windows
account. Only **All permissions** runs in a container ([agents-chat.md](agents-chat.md#multi-cli-docker-sandbox-for-claude-code-codex-and-gemini-2026-11-27)).

| Agent | What asks in Confirm | Where an approved action runs |
|---|---|---|
| OpenCode (`baton-chat` rules) | edits, commands, any path outside the folder, `.env` reads | host user |
| Gemini (`agy acp`, mode `default`) | **commands only**; edits inside the folder run without asking | host user |
| Claude Code (`--permission-mode manual`) | edits and commands | host user |
| Codex (`sandbox: "read-only"`, `approvalPolicy: "untrusted"`) | edits and commands | host user, **with write access** despite `read-only` |
| Local model harness (`run_command`) | every command | host user; Baton runs it itself (`local_harness.py`). Since GN-181: a `--network=none` container |

What the host user can reach, and so what one approved command can reach:

- every repository on the Desktop with its `.env`, `~/.ssh`, browser profiles;
- the host CLIs' own sign-ins (`~/.claude`, `~/.codex`, agy's files) and Baton's
  `.env` and data folder;
- **Docker**: the owner's account may run `docker`. A command such as
  `docker run -v C:\:/host …` sees the whole disk, and
  `docker run -v baton-sandbox-claude-auth:/a …` reads a sandbox sign-in. So a
  command approved on the host also gets around every container boundary
  Baton has built;
- Huo itself on `127.0.0.1:8787` if `BATON_ACCESS_KEY` is not set
  ([security.md](security.md#2-preventing-local-privilege-escalation-baton_access_key)).

**Why reading the command is a weak boundary.** The card shows `npm test` or
`python check.py`, which looks harmless. What runs is whatever `package.json`
or `check.py` says, and the agent may have written that file a minute earlier.
With Gemini the file write did not even ask. A web page or a file the agent read
can steer what it writes there (prompt injection). The owner approves a name;
the operating system runs its contents.

## What a fix must give

1. An approved command **and its child processes** reach only the chosen
   folder. Proof: the check already written in
   [agents-chat.md](agents-chat.md#working-directory-and-permissions-background):
   two sibling folders, a marker in one, a junction; the command edits the
   workspace and is denied the sibling and the junction.
2. All four CLIs, and Gemini's unasked edits.
3. Baton never handles an AI provider's credential (AGENTS.md).
4. Tests that do not need Docker or a signed-in CLI (fake `docker`, fake agents).
5. Marco's **work folders** decision (2026-11-29: an agent on the Desktop may
   open a program or export something) stays possible, or the page says plainly
   that it does not.

## Options

### A. Keep it, say it louder

Nothing changes but the words: the Confirm card and the mode chip say "runs on
this computer as you".

- Closes: nothing.
- Work: an hour.
- Only worth it as the label for whatever host mode stays (see the
  recommendation).

### B. Confirm runs in the agent's container

Start the same container as All permissions (image, the agent's own sign-in
volume, only the folder at `/workspace`, `--cap-drop=ALL`, `no-new-privileges`,
no Docker socket, no host profile), but keep the CLI's **asking** mode instead
of its bypass flag:

| Agent | In the container, Confirm |
|---|---|
| Claude Code | `--permission-mode manual --permission-prompt-tool stdio`, no `--dangerously-skip-permissions` |
| Codex | `approvalPolicy: "untrusted"`; sandbox `danger-full-access`, because Codex's own Landlock sandbox cannot start under `--cap-drop=ALL` (as in All permissions). **To check:** Codex 0.172 still asks for every command and edit with that pair |
| Gemini | `agy acp` in mode `default` (commands ask; edits stay unasked but cannot leave the folder) |
| OpenCode | `opencode acp` with the `baton-chat` rules; Go models through the sign-in volume from GN-133 |

The approval stream is unchanged: it is still stdio between Baton and the CLI,
now through `docker run -i`, as All permissions already does.

- **Closes:** everything an approved command, a child process, or an unasked
  Gemini edit can do outside the folder, including Docker and the host
  sign-ins. The boundary is the operating system, not the CLI's rules.
- **Stays:**
  - the folder itself: an approved command can still change or delete anything
    in it (for a repository, `git` can undo it; the scratch folder has no undo);
  - the agent's sign-in volume is readable by a command inside the container,
    the residual risk All permissions already has. In Confirm each command is
    shown first;
  - the network: the chat container has open internet today, so an approved
    command could send the folder's contents away. Baton's provider allowlist
    (HU-10, `baton/egress.py`) could close that later, at the cost of package
    downloads (`pip`, `npm`) inside the chat. *Done in GN-193 (2026-12-09): the
    provider, GitHub and PyPI/npm only, open web by a per-chat switch
    ([agent-guard.md](agent-guard.md#confirm-leaves-the-open-network)).*
- **Costs:**
  - Docker Desktop must be running, the image built and the agent signed in
    inside the sandbox. Agents may not start Docker themselves
    ([docker-start.md](docker-start.md)), so some days Confirm in the container
    is not available;
  - Linux, not Windows: no `.exe`, no PowerShell, no Windows program. A
    Windows `.venv` or `node_modules` with native parts in the folder does not
    run; the agent would set up its own inside the container;
  - a folder mounted from Windows is slower for many small files (`git status`,
    large test suites);
  - `find_hardlinks()` refuses folders with hardlinks, as it does for All
    permissions;
  - saved host sessions of Claude Code and Codex live in the host profile, not
    in the volume, so they cannot be resumed in the container.
- **Gains besides security:** Confirm and All permissions run in the same
  place, so switching mode might keep the CLI's session instead of handing
  over the conversation (to check: the session files are in the volume either
  way).
- **Work:** medium. The container command, the stdio transport and the
  readiness check (`sandbox_setup()`) exist. New: a `mode` that is
  "confirm, isolated" for each of the four chats, their flags, the page's mode
  labels, tests with a fake `docker`, and a live check per agent on the PC.

### C. Agent on the host, only commands in a container

Keep the CLI on Windows and route only commands into a throwaway container:

- ACP has a client `terminal` capability (`terminal/create`, `…/output`,
  `…/wait_for_exit`). If Baton advertised it, an ACP agent could ask Baton to
  run its commands, and Baton would run them in a container. **To check**
  whether OpenCode and agy use it for their shell tool; neither is known to.
- Claude Code and Codex have no such channel. Baton would turn off their shell
  tool (`--disallowedTools Bash`; Codex: to check) and give them an MCP tool
  that runs a command in a container. That is a new agent tool that *does*
  something, a new decision by [security.md](security.md#a-tool-server-for-agents-the-plan-tool-for-codex-2026-11-29).

- Closes: approved commands. Not edits, not the CLI's own reads, web tools or
  plugins, which still run as the host user.
- Costs: four different integrations that break when a CLI changes; commands
  see a Linux copy of a Windows project (same `.venv`/`node_modules` problem as
  B) while edits happen on Windows.
- Work: large and fragile. **One exception:** the local model harness, where
  Baton already runs `run_command` itself. Moving that one into a container
  (like the named checks, `sandbox_check_docker_command`) is small.

### D. A narrower runner on Windows itself

Keep commands Windows-native, but under a weaker identity:

- **D1. A separate local Windows account** for agents, with NTFS rights on the
  chosen folders only, its own profile and its own CLI sign-ins. Baton would
  start the CLI as that account. Needs that account's password stored where
  Baton can use it (a secret), or a service; folder rights to manage; Docker
  access must stay off that account. Everything readable by "Users" (Program
  Files, `C:\Users\Public`) stays readable. Not testable off this PC. Work:
  large, Windows-only.
- **D2. Each CLI's own sandbox.** Codex has an experimental Windows sandbox
  (restricted token); whether an *approved* command stays inside it is the
  exact thing that fails today, so it needs checking on 0.172. Claude Code's
  sandbox runs on macOS, Linux and WSL2, not native Windows. OpenCode and agy
  have none. Covers at most one agent.
- **D3. Windows Sandbox or a Hyper-V VM:** not available on Windows 11 Home.
- **D4. WSL as the runner:** Linux like B, with weaker defaults (`/mnt/c`
  exposes the whole disk unless turned off per distro) and no Docker image to
  rebuild from. B is the same idea done better.

### E. No commands on the host

Host Confirm keeps reads and asked edits, but Baton itself answers **Deny** to
every command request (each CLI marks command requests apart from edits). For
commands the owner switches to a container mode.

- Closes: approved commands on the host, for all four, at once.
- Stays: Gemini's unasked edits, inside the folder; the CLI's own reads.
- Costs: in host Confirm an agent cannot run tests or builds; work folders
  lose their purpose (opening a program needs a command).
- Work: small.

## Comparison

| | Approved commands contained | Gemini edits contained | Windows-native commands | Needs Docker | Work |
|---|---|---|---|---|---|
| A. Say it louder | no | no | yes | no | tiny |
| B. Confirm in the container | **yes** (OS boundary) | **yes** | no | yes | medium |
| C. Only commands in a container | yes (commands only) | no | no | yes | large, fragile |
| D1. Separate Windows account | partly (ACLs) | partly | yes | no | large |
| D2. CLI's own sandbox | Codex only, to check | no | yes | no | small, one agent |
| E. No host commands | yes, by refusing | no | no | no | small |

## Recommendation

1. **B for repositories and the scratch folder.** Confirm runs in the agent's
   container whenever All permissions would be ready. It is the only option
   where one boundary, the container, holds for commands, child processes,
   edits and reads alike, and it reuses what is built and checked
   (GN-65, GN-67, GN-133). All permissions then means "in the container,
   without asking", Confirm means "in the container, asking".
2. **Keep a host mode, named for what it is.** "On this computer" (today's
   Confirm, label from option A), never the default for a repository. It is the
   only mode for work folders, which need Windows programs (Marco's 2026-11-29
   decision), and an explicit choice when Docker is not running.
3. **The local model harness's `run_command` in a `--network=none` container**
   with the folder mounted (the small piece of C), since Baton runs it itself.
   The owner's own tools (`~/.baton/tools`) stay on the host: they are his code.
4. Not recommended: C for the CLIs (fragile, leaves the agent on the host), D1
   (a stored password, Windows-only, untestable), E on its own (no tests or
   builds in Confirm, breaks work folders). D2 is worth a short check on Codex
   but does not replace B.

### Questions for Marco

1. Accept B (Confirm in the container) for repositories and the scratch folder?
2. When the container is not ready: refuse with the setup steps, or offer
   "On this computer" as an explicit choice? *Recommended: offer it, never
   pre-selected, with the badge.*
3. Network inside the Confirm container: open like All permissions today, or
   the provider allowlist (HU-10)? *Recommended: open first; the allowlist as a
   later task, since it also blocks `pip`/`npm`.*
4. Work folders keep host Confirm ("On this computer") as decided on
   2026-11-29? *Recommended: yes, with the label.*
5. Saved host sessions of Claude Code and Codex: resume them only "On this
   computer", or leave them as history? *Recommended: resume only on this
   computer, with the label.*

### Marco's answers (GN-144, 2026-12-08)

1. **Yes: B** for repositories and the scratch folder.
2. When the container is not ready, **offer "On this computer"**, never pre-selected, with its badge.
3. Network inside the Confirm container: **open**, like All permissions (the allowlist is a later task). *Changed 2026-12-09 (GN-193): allowlist by default, "Open web" per chat.*
4. Work folders **keep host Confirm** as "On this computer".
5. Saved host sessions of Claude Code and Codex **resume only "On this computer"**, with the label.

Build tasks: GN-178 to GN-182 (below, as mapped).

### Built: GN-178 (2026-12-08)

Confirm runs in the agent's container for **Claude Code and Codex**. Gemini and
OpenCode followed in [GN-179](#built-gn-179-2026-12-08).

- **Modes.** `MODES` is now `confirm`, `full` and `host`. `host` is "On this
  computer": today's Confirm on the host, for any agent, only when the owner
  picks it. `confirm` for Claude Code and Codex starts the same container as
  All permissions (`sandbox_agent_docker_command`: only the folder at
  `/workspace`, the agent's own sign-in volume, `--cap-drop=ALL`,
  `no-new-privileges`, no Docker socket), with the CLI's asking mode:
  - Claude Code: `--permission-mode manual --permission-prompt-tool stdio`,
    never `--dangerously-skip-permissions`; Baton still fails closed if Claude
    reports a bypass mode;
  - Codex: `sandbox: "danger-full-access"`, `approvalPolicy: "untrusted"`
    (`CodexChat._policy`). The tests' fake app-server asks only under
    `untrusted`; that **real Codex 0.172 still asks** with this pair is part of
    Marco's live check (GN-182).
- **Never a silent fallback.** When the container is not ready, Confirm is
  refused (403) with the missing steps and one line offering "On this computer"
  (answer 2). The page offers that choice (GN-180, below).
- **Stays on this computer** (`AgentChats.resolve_mode`, used at start, on a
  mode switch and by send-at-reset):
  - a work folder: Confirm becomes `host` (answer 4); the Desktop is never
    mounted;
  - a saved session that lives on this computer: resuming it becomes `host`
    (answer 5).
- **Where a session lives.** `chat_sessions` has a `place` column, `host` or
  `container`; rows from before GN-178 read as `host`. A session made in the
  container resumes in the container.
- **Same limits as All permissions:** folders with hardlinks are refused
  (`ag_confirm_hardlink`); Codex gets no plan tool from Baton in the container
  (this computer's Python is not there); files the owner attaches live in
  Baton's data folder, outside the container.
- **Tests:** `tests/test_gn178_confirm_container.py`, with a fake `docker`
  wrapper and the fake CLIs. Tests of host behaviour now ask for `host`
  explicitly.

### Built: GN-180 (2026-12-08)

- Claude Code and Codex: the mode chip has three rows, Confirm, All permissions
  and "On this computer" (`host`, warn tone, badge `ON THIS COMPUTER`). Gemini
  and OpenCode got the third row with GN-179.
- Never pre-selected: Confirm stays the default, even when the container is not
  ready; then its row shows the setup steps and the host hint, and the host row
  stays on offer.
- A work folder (`data-work-folder` on the folder option) and a saved session
  that lives on this computer (`data-place`) show only "On this computer" and
  select it. The resume list labels each session "on this computer" or "in the
  container".
- Tests: `tests/test_gn180_mode_chip.py` (what the server renders; the script
  logic is small and has no JS test harness in this repo).

### Built: GN-179 (2026-12-08)

Confirm runs in the agent's container for **Gemini and OpenCode** too, so
`CONTAINER_CONFIRM_AGENTS` now lists all four chat agents. Everything from
GN-178 applies: never a silent fallback (403 with the steps and the "On this
computer" hint), a work folder becomes `host`, folders with hardlinks are
refused, and the mode chip shows the three rows.

- **Gemini:** the same container as All permissions
  (`sandbox_agent_docker_command`, its `baton-sandbox-gemini-auth` volume), but
  `agy acp` without `--dangerously-skip-permissions`; Baton then sets agy's
  asking `default` mode, as on the host. Commands ask; edits still do not, but
  they now cannot leave the folder.
- **OpenCode:** the `baton-opencode-sandbox` container
  (`sandbox_docker_command`) with `signin_volume=True`: it also mounts
  `baton-sandbox-opencode-auth` and sets `XDG_DATA_HOME`, so OpenCode Go uses
  the sign-in from `baton sandbox-login opencode` (GN-133), never the host's.
  The inline config (`confirm_container_config`) is the host's `baton-chat`
  agent and `CONFIRM_RULES`, plus this computer's local models through
  `host.docker.internal`. All permissions keeps leaving the volume out (local
  models only).
- **Readiness** (`AgentChats.confirm_setup(agent, model)`): as All permissions,
  except that OpenCode with a cloud model (anything but `local-*`) also needs
  the sign-in inside its volume; with a local model it does not. The page sends
  the sign-in steps as `data-confirm-setup`, and the Confirm row reads them for
  cloud models.
- **Not checked live yet** (part of GN-182, and GN-136 for the sign-in): that
  `opencode acp` in the container lists the OpenCode Go models from the volume,
  and that a model the host offers but the container does not fails with
  OpenCode's "does not offer model" message at start, never on the host.
- **Tests:** `tests/test_gn179_confirm_container.py` (fake `docker` wrappers
  and the fake ACP agent). Tests of host behaviour for Gemini and OpenCode now
  ask for `host` explicitly.

### Built: GN-181 (2026-12-08)

The local model harness's approved `run_command` runs in a container, never
on this computer ([local-harness.md](local-harness.md#what-baton-enforces)).

- **How:** `CommandSandbox` in `baton/local_harness.py` builds the argv with
  `sandbox_check_docker_command(..., read_only=False)`: the named-check
  container (GN-129) with the folder writable. `--network=none`, only the
  folder at `/workspace`, no sign-in volume, the agents' image
  (`BATON_AGENTS_SANDBOX_IMAGE`). On Linux it runs as the host user so files
  keep their owner. The command goes to the container's `sh -c` as one
  argument; on the host the argv goes straight to `docker`, no `cmd.exe`.
- **Not ready** (no Docker, Docker Desktop stopped, image not built; checked
  with `sandbox_setup(..., signin=False)` before every command): the tool
  answers with the step to take and "Nothing ran on this computer". No host
  fallback, as GN-178.
- **Timeout or Stop:** the `docker` client's process tree is killed and the
  container removed with `docker rm -f`.
- **Stays on the host:** the owner's own tools (`~/.baton/tools`, his code)
  and the harness's file tools, which Baton runs itself inside the folder.
- **Work folders** (`BATON_WORK_FOLDERS`) get the same container: a command
  there sees Linux, not Windows programs. Mounting is not worktree or
  clean-up code, so the work-folder rule holds.
- **Tests:** `tests/test_gn181_harness_command_container.py` with
  `tests/fake_docker.py` (argv, no secrets, not ready, timeout, hardlinks).
  That a command really cannot reach the network is part of GN-182.

### If accepted: tasks (draft)

- Confirm in the container for Claude Code and Codex: flags above, readiness
  like All permissions, tests with a fake `docker` and the fake CLIs; check that
  Codex still asks with `danger-full-access` + `untrusted`.
- Confirm in the container for Gemini and OpenCode (OpenCode Go through the
  GN-133 volume and the `baton-chat` rules).
- Mode chip: "Confirm" and "All permissions" in the container, "On this
  computer" as the labelled host mode; work folders show only that one.
- The local harness's `run_command` in a `--network=none` container.
- (Marco) Live check on the PC per agent: the two-sibling-folders test with an
  approved command and a child process, and a junction.

## Since HX-62: not every action has to ask (2026-12-22)

The owner asked for every function of T3 Code, and this is one: "accept edits", "auto" and "allow in this conversation". What was
decided here stays the default (**each action asks**), and the place an agent works in did not change. What he can loosen, one
conversation at a time (`baton/chat_rules.py`):

| What it asks | What goes on without him | What still asks |
|---|---|---|
| Everything (default) | What he allowed from a card in this conversation: one exact command, a program of a short list with any arguments, a site, a web search, an MCP tool | All the rest |
| Everything but editing | Adding or changing files inside the folder | Deleting, files with keys, files other programs obey (`.git`, `.vscode`, `.claude`, a shell's start file, `.npmrc`…), links and second names that lead outside; every command |
| Only what is in doubt | What the agent's own reviewer lets through: Claude Code's auto mode, Codex's `auto_review` (on this computer, in its `workspace-write` sandbox) | What that reviewer leaves open |

- **Who decides.** Baton, for the first two. Each request still comes over and gets one "allow once": no rule is written in the agent,
  so nothing stays behind when the conversation ends, and an agent's own lists never grow. In doubt it asks.
- **The risk that is left** is the one this page describes: `pytest` runs what the agent wrote a minute before. With "any `pytest …`"
  or "everything but editing" on **this computer** he no longer sees that file before it runs. The card and the menu say so.
- What Claude Code's own safety checks stop is never let through by a rule.
- **The page of the web view** (HX-70): "Let the agent use it" is his answer for that page's tools (`mcp__huo_web__…`) in that
  conversation, so they do not ask one by one. Taken back, they are denied. They only open addresses of this computer and are only
  offered here, not in the container ([workbench.md](workbench.md#a-page-of-the-pc-hx-24-hx-70)).
- What was allowed in a place is forgotten in the other: a rule for the container says nothing about this computer.
- What he writes into a turn that waits for his permission is his answer to it: that action is denied and the agent reads the message.
