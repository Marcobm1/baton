# Baton

**A shared project hub for you and your AI agents.**

If you work on several projects with more than one AI (Claude Code, Codex,
ChatGPT…), the state of each project tends to live in chat histories. Baton
moves it into the repositories themselves, so any agent can pick up the baton
where the previous one left it:

- every tracked repository keeps a small **`STATUS.md`** (what it is, where it
  stands, the next step);
- an **`AGENTS.md`** block tells every agent to read `STATUS.md` before working
  and to update it at the end of each session;
- **Baton's pages**: **Projects** finds every `STATUS.md` in your GitHub
  account and shows them together (next task, progress, out-of-date warnings);
  **Tasks** sends work to an AI agent with one form; **Quotas** shows your
  Claude, Codex, Gemini and OpenCode Go windows, so you can see what is left to
  spend before it resets. **Ranking** compares models across OpenCode delegations and
  finished Baton tasks. Switch between agent scores, your scores and their paired
  average, or filter by origin. Its "What tasks cost" table and one line on each
  finished task's page say how long a local task took, how many tool calls it made
  and how much of the 5-hour window it used ([AO-05](docs/agents-plan.md#ao-05)).

```
 repo A ── STATUS.md ─┐
 repo B ── STATUS.md ─┼──► GitHub API ──► Baton page (projects + quotas)
 hub ── projects/*/   ┘                    └─► INDEX.md for agents (baton index)
        STATUS.md
        ▲
        └── agents update STATUS.md as part of their work (AGENTS.md rule)
```

Baton runs on your own computer. It only talks to the GitHub API with your
configured token for project data and task actions, and reads quota data from local files.

Choose **Paper** or **Night** in the sidebar or let **Auto** follow your system.
Each browser remembers your choice. On a phone the theme button is at the top
right and the section tabs are at the bottom. See [`docs/design.md`](docs/design.md).

In **Chat**, type `/debate What should we improve first?` to pick two to four models.
You can read the conclusion in the conversation or [open the full debate](docs/townhall.md#start-a-debate-in-chat-hx-143).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/hx-143/card-1440-dark.png">
  <img src="docs/screenshots/hx-143/card-1440-light.png" alt="A chat with the model debate, its conclusion and a link to the discussion.">
</picture>

## Quick start (Docker)

```bash
git clone https://github.com/Marcobm1/baton.git
cd baton
cp .env.example .env      # then edit .env (see below)
docker compose up -d --build
```

Open <http://127.0.0.1:8787>. If the native service already uses port 8787,
set `BATON_PORT=8788` in `.env` before starting Compose. The Docker quota
page will then be at <http://127.0.0.1:8788/quotas>. After a key change,
run `docker compose up -d` to reload the container environment.

In `.env`, set at least `GITHUB_TOKEN` (a
[fine-grained token](https://github.com/settings/personal-access-tokens/new)
with **Contents: Read-only** and **Metadata: Read-only** on the repos you want
to see; with auto-merge, **Actions: Read and write** lets Baton re-run a failed CI
job once; to act on pull requests and issues from the page, see
[pull-requests.md](docs/pull-requests.md)). For the quota panel, point `BATON_HOST_CODEX_DIR` at your `~/.codex`
folder and `BATON_HOST_DATA_DIR` at `~/.baton` (see [Quotas](#quota-panel)).

Keep any backup of `.env` outside the repository, for example in
`<data>/env-backups` (under `BATON_HOST_DATA_DIR`). `.gitignore` also ignores
`.env.*` (such as `.env.bak-20261203`) so a backup cannot be committed by
accident; only `.env.example` stays tracked.

## Quick start (without Docker)

Python 3.11+:

```bash
git clone https://github.com/Marcobm1/baton.git
cd baton
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"  # editable checkout and pytest for update validation
baton serve            # http://127.0.0.1:8787
```

Without Docker, if `GITHUB_TOKEN` is empty Baton uses your GitHub CLI login
(`gh auth token`) when `gh` is installed. Settings can go in a `.env` file in
the folder where you run it.

### Keeping the native service up to date

Open **Machines → Baton updates** to see the running commit, when Baton last
checked, any pending commit, the reason it is waiting, the last error and
which tests passed on retry.
**Update now** requests the same check that runs at startup, every five
minutes and after a local Baton task merges. Work already running or queued
finishes first, including review and merge.

Baton updates a clean checkout of `main` with `git pull --ff-only origin main`.
It reinstalls the development dependencies in its virtual environment if
`pyproject.toml` changed and runs `pytest -q` before restarting. Baton gives
failed tests one retry. If validation still fails, Baton restores the previous
revision and leaves the server running.
On Windows the service must be the scheduled task **Baton**: `baton service install`
makes it ([command line](docs/command-line.md)).
An existing installation needs one manual pull and restart to load the updater.

Set `BATON_SELF_UPDATE=0` to disable this feature. A deployment without a
Git checkout, such as the Docker image, disables it automatically. The file
`BATON_DATA_DIR/updates.jsonl` records update attempts and confirmed starts.
See [self-update and recovery](docs/self-update.md) for the handoff details.

## Tracking a project

1. Add a `STATUS.md` at the root of the repository (or create one with
   `baton new "My project"`):

   ```markdown
   ---
   name: My project
   status: active        # active | planned | paused | done
   priority: high        # high | medium | low
   summary: One line about what this is.
   next: The very next concrete step.
   updated: 2026-11-23
   updated_by: claude-code
   open_source: false
   ---

   ## Done recently
   - ...

   ## Next
   - [ ] Add a CSV export
     Include the filtered rows and column names.
     Check the result against the sample report.

   ## Blockers
   ## Decisions
   ## Log
   - 2026-11-23 (claude-code): what changed
   ```

2. Add the agent block from [`docs/AGENT_INSTRUCTIONS.md`](docs/AGENT_INSTRUCTIONS.md)
   to the repository's `AGENTS.md`. Claude Code reads `AGENTS.md` only when the
   repository has no `CLAUDE.md`; if it has one, add `@AGENTS.md` to it (or
   paste the block there too).

3. Check the file with `baton check STATUS.md`. A task map (`## Next` with task
   IDs) is checked with the queue's own strict parser, so a map the queue would
   refuse fails here first; `--base origin/main` also reports an unchecked task
   that was deleted instead of ticked ([why](docs/merge-reliability.md#gn-171)).
   It also warns, without failing,
   when the file passes 10 KB, a section passes its cap, or a line passes 300
   characters: every agent reads `STATUS.md` before it starts. Then
   `baton status compact` moves finished tasks, older decisions and older log
   lines to archives in `docs/` ([why and how](docs/status-size.md)).

That's all: the next time the page refreshes (every 5 minutes, or with the
*Refresh* button) the project appears.

Prefix an owner-only checklist title with `(Owner)` (configurable via
`BATON_OWNER_TAG`), for example `- [ ] (Owner) Rate the latest deliveries`.
The project card links to **Your turn**. Open it and choose **Done** to commit
the checked box to the project's STATUS.md. This requires **Contents: write**
and permission to update the default branch. If the file changes, reload before
trying again.

On a finished task, **Continue** opens an editable follow-up with the previous
destination and available model settings. The draft includes the assignment,
agent report, recorded PR link and space for your reply. Submit it to start
a new task.

Open a project's name to see its current queue, open PRs and test results,
upcoming tasks, completed work, blockers, decisions and recent log entries.
Use **Launch next task** (on the card or the project page) to review the first
pending agent item's title and description, or **Launch as task** to choose another
item. At completion, Baton asks the agent to prepare the next draft in the
project's STATUS.md, including which agent, model and reasoning effort it
recommends for it:

```markdown
- [ ] Add a CSV export
  Include the filtered rows and column names.
  Recommended: codex, gpt-6.2-astra, high
```

If a task must be done in another repository (for example, a workflow for
the hub listed in Baton's STATUS.md), add `Repo: <owner/repo>` to its
description: the launch buttons open the form on that repository, and the
finished task offers to tick the item in the original project.

If a task turns out to be already done (for example, it ended with no
changes), use **Mark as done** on its task page or next to the item on the
project page: Baton ticks it in STATUS.md with today's date and moves `next`.

The New task form starts with that recommendation. Without one, it starts with
the agent, model and effort of your last local task. Sections can be written in
English or Spanish (`## Next` / `## Siguiente`, `## Blockers` / `## Bloqueos`...).
See [task defaults](docs/task-defaults.md).
The full file is available at the bottom. See the [project detail guide](docs/project-detail.md).

### Projects without a repository: the hub repo

Ideas and projects that don't have a repository yet can live in a "hub"
repository as `projects/<name>/STATUS.md`; Baton shows each folder as a
project. The hub is also a good home for an **`INDEX.md`** that lists every
project, so an agent that can only open one repository (for example a Codex
cloud task) still sees the whole picture:

```bash
baton index -o INDEX.md          # or --lang es
```

[`docs/hub-index-workflow.yml`](docs/hub-index-workflow.yml) is a GitHub
Actions workflow that regenerates `INDEX.md` every day.

### Dependencies and subprojects

Two optional fields describe how projects relate:

```yaml
depends_on: [Local AI]   # blocked until these projects are done
parent: Local AI         # this is a subproject of a bigger one
```

A dependency can be written as the other project's `name`, its repository
(`owner/repo` or just `repo`) or its hub folder (`local-ai`), in any letter
case. While any dependency is missing or not `status: done`, the card turns
red with the list of what has to be finished first, and `INDEX.md` says so in
the next-step column. When the dependency is marked `done`, the warning goes
away by itself. Split a very large project into subprojects, each with its own
`STATUS.md` and `parent`, and chain them with `depends_on` when one has to
wait for another. See [docs/dependencies.md](docs/dependencies.md).

### "Out of date" warnings

A project shows ⚠ when its repository received a push on a later day than the
`updated` date in its `STATUS.md` (`BATON_STALE_DAYS`, default 1). It usually
means an agent worked on it and forgot the update.

## Quota panel

Subscription plans count usage in a rolling **5-hour window** and a **weekly
window** (OpenCode Go adds a **monthly** allowance). The panel shows, for each window, how much is used, when it resets,
and your pace compared with an even spread (the mark on the bar is where an even
spend would be). "Quota to spare" means you will probably reach the
reset with quota left over.

![Example quota windows in the dark theme. Codex will run out of its week a day before the reset. Below, the tokens of each agent by day.](docs/screenshots/quotas.png)

| Source | How | Notes |
|---|---|---|
| **Codex** (CLI, IDE, app) | Read automatically from Codex's own session logs in `~/.codex/sessions` (the `rate_limits` it records). | Updated whenever you use Codex. |
| **Claude Code** (terminal) | Set Baton as your status line command (below). Claude Code passes `rate_limits.five_hour` and `rate_limits.seven_day` to it, and Baton saves them to `~/.baton/claude-usage.json`. | Claude Code runs status line commands only in the terminal, not in the VS Code extension. Usage on claude.ai counts against the same limits. |
| **Automatic checks** | Set `BATON_PING_CLAUDE_MINUTES` (and/or `BATON_PING_CODEX_MINUTES`); **5-10 keeps the page fresh**. Every N minutes Baton runs the official CLI with a one-word prompt (`claude -p --model haiku --output-format stream-json --verbose`, `codex exec -`) and records the plan usage it reports. A check is skipped when a fresher reading already exists — you just used the CLI, so its status line or session logs already reported usage — which is why even 5-10 minute intervals cost little extra quota. Also `baton ping [claude\|codex\|all]`. | Needs Baton running natively on the computer where the CLIs are logged in (not in Docker). Each check that runs spends a little quota and opens a 5-hour window if none is open; `BATON_PING_HOURS=8-24` keeps it to your waking hours. Baton removes `ANTHROPIC_API_KEY` from the CLI's environment so the check always uses your plan. |
| **OpenCode Go** | Its documented usage endpoint, `GET https://opencode.ai/inference/go/v1/usage`, only if you set `BATON_OPENCODE_GO_KEY`. | Free to ask; Baton asks at most every 5 minutes while the server runs, so the card is fresh whenever you look (the page also reloads itself every 5 minutes). |
| **Gemini** (Antigravity CLI, Google AI plan) | `agy -p /usage --output-format json`: the CLI's own report of the "Gemini Models" 5-hour and weekly windows (percentage left and reset time). | Answered by the CLI without asking any model (0 tokens), so Baton asks at most every 5 minutes while it runs. Only the Gemini group is shown; the separate Claude/GPT allowance inside agy is not used by Baton. |

The newest reading of each window wins. Baton never reads or uses your Claude
or ChatGPT credentials: the CLIs use their own login. (Reading a subscription
token from a credentials file and calling the provider directly is what some
tools do; Anthropic's terms do not allow subscription OAuth tokens in other
tools, so Baton doesn't.) An API key would not help either: API usage is billed
separately and does not show your subscription's windows.

**The one optional exception is OpenCode Go**, whose usage is only available
from its own endpoint with your Go key. If you want that card, type the key
yourself in `.env` as `BATON_OPENCODE_GO_KEY`. Baton sends it only to
`opencode.ai` in the `Authorization` header; it never shows it, logs it or
writes it anywhere (it keeps only the percentages and reset dates). When opencode.ai refuses the key (401/403), the Quotas page
shows the reason OpenCode gives (for example, that the key's workspace has no active Go
subscription), never the key.

Claude Code status line (`~/.claude/settings.json`):

```json
{
  "statusLine": {
    "type": "command",
    "command": "python -m baton statusline"
  }
}
```

(Baton must be installed in that Python, e.g. `pip install -e .`. The script is
standard-library only, so you can also copy `baton/statusline.py` anywhere and
run `python /path/to/statusline.py`.) It prints a short line such as
`Opus · 5h 34% · 7d 12% · ctx 22%`.

## Sending tasks to agents

Every project card has a **New task** button. You write the task and choose
where it runs:

**On this computer** (while it's on; Baton itself runs here):

| Agent | How it runs | Limits |
|---|---|---|
| Claude Code | `claude -p --dangerously-skip-permissions` | **Full permissions:** any command, no questions. |
| Codex | `codex --search exec --dangerously-bypass-approvals-and-sandbox` | **Full permissions, no sandbox:** network and live web search included. |
| Gemini | `agy -p <task> --output-format stream-json --dangerously-skip-permissions [--model M --effort E]` | **Full permissions.** The [Antigravity CLI](https://antigravity.google) (`agy`, installed with winget) with your Google AI plan; only its Gemini models are offered. Baton reads the report and the tokens from agy's final `result` event. |
| OpenCode | `opencode run --auto --agent baton -m <model>` | Any model OpenCode lists (free ones, OpenCode Go, your ChatGPT plan, Ollama…). Baton's own `baton` agent starts by denying everything, then allows reading, editing and the terminal, and denies commits, pushes, branch changes, `gh`, MCP tools, Code Mode and subagents. **No OS sandbox:** its terminal runs as you and can write outside the folder (tested), so only send it tasks you wrote. |
| Local AI | `codex exec --oss --local-provider ollama -s workspace-write -m <model>` | Needs `BATON_LOCAL_MODEL` and Ollama or LM Studio. Keeps the sandbox; abliterated models never get full permissions. |

Full permissions for Claude Code, Codex and Gemini are an intentional
trade-off: they still start in the task's own worktree, but nothing stops them
from writing elsewhere or using the network, so send them only tasks you wrote
(see [`docs/auto-merge.md`](docs/auto-merge.md)).

**Plan first** (Claude Code and Codex, in a repository): the agent first plans
read-only (`claude -p --permission-mode plan`, `codex exec -s read-only`) and Baton
checks that nothing in the worktree changed. The plan waits on the task page and in
Telegram: Approve, Change (a note; it plans again in the same session) or Cancel.
Only after Approve does the same session go on with the usual permissions. After
four hours without an answer the task stops, unchanged
([docs/agents-plan.md](docs/agents-plan.md#ao-07)).

For a local Claude Code, Codex or Gemini task, choose a model and then its
reasoning effort. Both lists come from the installed CLI and are cached for ten
minutes. For Gemini, `agy models` lists one slug per model and level
(`gemini-4-neon-high`); Baton shows the model once (`gemini-4-neon`) with its
levels and passes `--model gemini-4-neon --effort high`.
Leaving the selection at its default uses the CLI configuration. The task
history records explicit choices. Docker only offers local agents installed
inside the container.

For an OpenCode task, Baton groups the model list by provider: **Included in
OpenCode Go** (`opencode-go/…`, covered by your OpenCode Go plan), **Pay as you
go (credits)** (`opencode/…`, billed to OpenCode Models credits), and any other
providers such as local servers (`local-*`). Choosing a pay-as-you-go `opencode/`
model shows a warning under the selector before launching. If a task fails with
OpenCode's insufficient-balance error because an `opencode/` model is not
covered by OpenCode Go, the task page shows a clear message and suggests the
closest included `opencode-go/` model.

Baton finds the repository's clone under `BATON_LOCAL_ROOT` (by its `origin`
remote; or `BATON_LOCAL_PATHS`), fetches, and creates a **git worktree** (a
second working folder of the same repository) on a new branch `baton/<id>`, so
the agent never touches the folder you work in. The agent is told to follow the
repository's `AGENTS.md`/`CLAUDE.md` and update `STATUS.md`, but not to commit
or push: Baton commits what changed, pushes the branch and opens a pull request.
If the repository lists quick checks in `.baton/preflight.json` (Baton's: ruff,
`node --check`, `baton check`), Baton runs them in the worktree first, and when
one fails the same agent gets its output and fixes it, up to two rounds
([preflight](docs/merge-reliability.md#gn-172)). When the task ends, Baton removes its worktree if it is clean. With
**auto-merge** (`BATON_AUTO_MERGE=1`, the
default) Baton then merges the pull request by itself:

- Claude Code, Codex and Gemini work is merged **without a review** once the
  repository's tests pass on GitHub (or at once if it runs no tests).
- OpenCode and local-AI work is first **reviewed** by Claude Code (Opus,
  medium effort by default, in its limited `auto` mode) in the same worktree.
  The reviewer fixes what it finds (Baton commits and pushes the fixes, and the
  tests run again) and ends with a verdict: `APPROVE`, `FIXED` or `BLOCK`. Its
  review is posted on the pull request and shown on the task page.
- Failing tests, a `BLOCK`, no verdict, no reviewer available or anything
  unexpected leave the pull request open for you, with the reason on the task
  page. Baton merges only the exact commit it checked.

With `BATON_AUTO_MERGE=0` the pull request is a draft for you to review (see
[`docs/auto-merge.md`](docs/auto-merge.md)). The task page shows the agent's summary before the steps
and log. It explains the outcome, approach, reasoning, checks, problems met
and what you need to know or do next, including for tasks that changed no files. Tasks use
your plans' quotas like any other use of those CLIs.

**Queue and priority.** Local tasks run one at a time per repository, and at
most `BATON_MAX_PARALLEL` (3 by default) on the whole computer. A task created
while its repository is busy (or all slots are taken) is saved as **queued**
and starts by itself when the one before it has finished *completely*, review
and merge included. Each task chooses a priority when it is created: *high*,
*normal* (the default) or *low*. The queue starts the highest priority first
and, between equal priorities, follows manual order, then creation time. On
**Tasks**, select waiting tasks to change priority, move them or cancel them.
Use the arrows or drag handle to move one task and its dependent chain.
Fetching and creating the worktree happen when a task **starts**,
not when it is created, so it begins from the `origin/<base>` that already
contains what the previous task merged. While a task is queued, the task list
and its page show its priority, its place in its repository's queue
("queued, 2nd") and the task it is waiting for; its page can change the
priority or cancel it (nothing was created yet, so it is just taken out of the
queue). Both forms use the same cross-site protection as the task form. If
Baton restarts, queued tasks keep their place and order; tasks that were
running are marked failed. See [`docs/task-queue.md`](docs/task-queue.md).

While a local task is running, its page has a **Cancel task** button. Baton
stops the agent *and every process it started* (on Windows with
`taskkill /T /F`, elsewhere by killing its process group), commits and pushes
nothing, removes the worktree and deletes the local branch, and marks the task
**cancelled** with the time. If the branch is already on GitHub (or Baton
can't check), Baton keeps the branch and only removes a clean worktree. Once Baton
has started committing the result (a matter of seconds) the task can no longer
be cancelled. The button uses the same cross-site protection as the task form.
See [`docs/cancelling-tasks.md`](docs/cancelling-tasks.md) for the details.

For leftovers from finished tasks, open **Machines → Disk and worktrees** to
preview eligible folders, clean them now, or enable daily cleanup. From a
terminal, use `baton prune-worktrees` to preview or pass `--apply` to remove
eligible folders.
See [worktree cleanup](docs/cancelling-tasks.md#cleaning-up-leftover-worktrees).

On Windows Baton calls `opencode.exe` directly, never npm's `opencode.cmd`
wrapper, so a task's text never goes through `cmd.exe`.

**In the cloud (GitHub Actions)**, an option tucked under the local choices:
Baton opens an issue that starts with `@claude`, and the
[Claude Code GitHub Action](https://github.com/anthropics/claude-code-action)
works on it on GitHub's machines (your computer can be off) and opens a pull
request. It uses your Claude plan (a token from `claude setup-token`) and
GitHub Actions minutes. To enable it on a repository, follow the comments at
the top of [`docs/claude-task-workflow.yml`](docs/claude-task-workflow.yml);
Baton's token then needs **Issues: Read and write**. Turn the option off with
`BATON_CLOUD_TASKS=0`. Reopen or refresh the task page after Claude posts its
report in the issue. Baton saves the report with the task.

The task form is protected against cross-site requests (a per-run secret in
the form and an Origin check), so another website open in your browser can't
start tasks through Baton.

For Codex, the GitHub integration documents reviews on pull requests. Baton's
cloud option launches Claude through GitHub issues. See
[Codex cloud triggers and the test plan](docs/codex-cloud-tasks.md) for ways to
start Codex work and the evidence needed before adding a Codex option.

## Subtasks for cheaper models: `baton delegate`

Your main agent (Claude Code, Codex) or you can hand a bounded subtask to any
OpenCode model and get the answer back on the terminal:

```
baton delegate --list                                  models OpenCode offers
baton delegate -m opencode-go/<model> "Summarise how auth works in this repo"
"Draft tests for parse()" | baton delegate -m <model> -        (task from stdin)
baton delegate -m <model> --web "Find the paper ..."            may read the web
baton delegate -m <model> --write "Fix the typos in docs/"      may edit
```

- **Read-only by default** (agent `baton-helper`): it may only read and search
  the folder. Edits, the terminal, MCP tools, Code Mode and subagents are
  denied (tested: it can't create a file by any route).
- `--write` uses the tasks' agent: edits and the terminal, no commits or pushes.
  The terminal isn't sandboxed (see above): use it only with instructions you
  or your agents wrote. `--web` and `--write` can't be combined, so text from a
  web page never reaches a model with a terminal.
- Passing the task on stdin (`-`) avoids shell quoting problems, especially
  in Windows PowerShell 5.
- The main agent stays responsible: it should check what comes back, never
  send secrets or personal data, and spend cheap models on cheap work.

Add `--type test-draft` (or another assignment type) to classify the work.
After checking the result, Claude Code or Codex uses the delegation ID printed
on stderr to record its three scores. Open **Ranking** and select the same job
to add your evaluation later. Use **Rate** beside any historical entry to add your scores. Finished tasks
appear automatically with their original review text. In the absence of a
scored review, Baton labels any outcome-based delivery estimate.
See [Recording and reading reviews](docs/ranking.md) for commands, scoring and storage.

## Seeing Baton from your phone without putting it on the internet

Install [Tailscale](https://tailscale.com) on the computer and the phone with
the same account and run `tailscale serve --bg 8787` on the computer. The page
is then available at `https://<computer>.<tailnet>.ts.net`, only to your own
devices permitted by your tailnet rules. On the PC, run `tailscale serve status`
to find the exact HTTPS address. On the phone, connect Tailscale and open
that address in a browser. The PC must be awake with Baton running. The same
address works over Wi-Fi or mobile data. When native Baton and Docker run
side by side, Serve on port 8787 opens the native dashboard.

## Tokens spent

The Quotas page also counts the tokens each tool spent, per model and per day or
hour, and what they would have cost by API ([usage.md](docs/usage.md)). They come
from the tools' own local logs and stay in Baton's history (a year unless you choose
otherwise) after the tools delete them: Claude Code
(`~/.claude/projects/**/*.jsonl`), Codex (`~/.codex/sessions/**/*.jsonl`) and
OpenCode (`~/.local/share/opencode/opencode.db`, opened read-only). Models
served by Ollama or LM Studio are grouped as *Local AI*. Only numbers, model
names and dates are read. Chats on claude.ai or chatgpt.com leave no log on
your computer, so they are not counted.

Gemini has no such log Baton can read, so Baton writes its own:
`~/.baton/gemini-usage.jsonl` gets one line (date, model and the input,
output, thinking and cache-read token counts, never text) at the end of each
Gemini task (agy's `result` event) and each Agents chat turn (the ACP
`session/prompt` answer). Gemini used outside Baton (the Antigravity app or
your own `agy` sessions) is not counted there, but it does show in the quota
windows above.

## Local models

The **Models** page shows this computer (CPU, RAM, disk, GPU load, VRAM,
temperature and power draw), a VRAM budget and one card per local
`llama-server` model with Start/Stop, generation and prompt speed and tokens
served. Models are grouped and badged by family (such as **Inkling** or **Qwen**)
with family filter chips, variant badges (**Abliterated**) and context size, and
the model currently in use is placed in the first position. It updates every 5
seconds. List your models in `~/.baton/models.json`; Baton only ever runs what
that file says, always bound to `127.0.0.1`.
The **Chat** page talks to them from any device (Baton relays and streams the answer;
the model stays on `127.0.0.1`). Chats stay completely **Offline** by default;
switching **Tools** to **Internet + tools** enables Baton's native tool-calling
harness (`web_search`, SSRF-guarded `fetch_url`, `get_datetime`, safe AST
`calculate`, plus optional allowlisted-folder file tools and `run_command`),
with mandatory one-shot **Allow / Deny** confirmation on writes, commands, and
`.env` reads. With **Loop** on, each round shows what was sent to the model,
what it asked for, what each tool gave back and the tokens.
Messages written while the model works wait in a queue; with tools, **Send now**
joins the running loop at its next round.
See [docs/models.md](docs/models.md) and [docs/local-harness.md](docs/local-harness.md). llama.cpp also turns what you say
into words, for the microphone of the message box: [docs/dictation.md](docs/dictation.md).

### Agents chat (OpenCode and Gemini)

On the Chat page, pick **Agent → OpenCode** to chat with OpenCode about one
folder: one of your local clones or an optional scratch folder (`BATON_CHAT_SCRATCH`,
empty by default). Any model OpenCode lists works,
including local providers. Baton talks to
OpenCode over ACP (stdin/stdout, no port) and shows every tool call with its
arguments and result. In **Confirm** mode reads inside the folder run without
asking; any write, edit, command or access outside the folder shows the exact
command or diff with **Allow / Deny** (denied after 10 minutes without an
answer). Confirm runs in OpenCode's Docker container (only the folder at
`/workspace`); OpenCode Go models there use the sandbox sign-in
(`baton sandbox-login opencode`). **All permissions** is available only for local
non-abliterated models inside the isolated Docker sandbox (`baton/sandbox.py`).
Under the composer, a meter shows how full the agent's context is, with a
**Compact** button that asks the agent to summarise the conversation and go on.
A message can be sent as a **goal**: when a turn ends without it met, the agent
is told to continue, up to a cap you choose.
When an agent needs you for a step it must not do itself (a sign-in, a command
outside its folder), it hands it over as a card with Copy, Done and Skip; Huo
never runs it.
A **helper** is an agent with a job of its own ("review my pull requests"), what it
remembers and its conversations ([docs/helpers.md](docs/helpers.md)).
A project's tasks can have its **keys** (a payment service, a database), kept
encrypted by Windows ([docs/project-keys.md](docs/project-keys.md)).
A plan item or an answer can be sent to a **worker**: a task of the queue,
linked to the conversation, whose result comes back to it as a card. It reaches
the agent only if you give it.
See [docs/agents-chat.md](docs/agents-chat.md).

**Agent → Gemini** works the same way over `agy acp`, with a model and its
thinking level (only the levels that model offers). Baton puts agy in its own
**Default** mode: every terminal command asks first, but agy edits files
inside the folder without asking, and Baton cannot add its own rules as it does
for OpenCode (checked with agy 1.5.17). In Confirm agy runs in its own Docker
container, so those edits cannot leave the folder. Use the scratch folder or a
clone whose changes you can review with `git diff`.

**Agent → Claude Code** and **Agent → Codex** run in Confirm mode over their
native interactive protocols (`claude -p --input-format stream-json --permission-prompt-tool stdio`
and `codex app-server`) with per-tool Allow/Deny and session resume persisted
in SQLite. Their Confirm runs in the agent's own Docker container, the same one
as All permissions, so an approved command reaches only the chosen folder;
"On this computer" (mode `host`) is the explicit host choice, and the only one
in a work folder ([docs/confirm-on-host.md](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
Since GN-179 the same holds for Gemini and OpenCode
([docs](docs/confirm-on-host.md#built-gn-179-2026-12-08)).

## Configuration

All settings are environment variables (or a `.env` file); see
[`.env.example`](.env.example).

| Variable | Default | Meaning |
|---|---|---|
| `GITHUB_TOKEN` | — | Read-only for browsing. Marking owner actions done requires Contents: write. Without a token only public repos are visible. |
| `BATON_OWNER` | token's user | Whose repositories to scan. |
| `BATON_OWNER_TAG` | `(Owner)` | Checklist prefix for owner-only actions in `STATUS.md` ("Your turn"). Plain names are wrapped automatically (e.g. `Alice` → `(Alice)`). |
| `BATON_REPOS` | — | Only these repos (`owner/name,...`). |
| `BATON_EXCLUDE` | — | Skip these repos. |
| `BATON_LANG` | `en` | `en` or `es`. The choice in [Settings](docs/settings.md) goes before it. |
| `BATON_CACHE_SECONDS` | `300` | Reuse GitHub answers for this long. |
| `BATON_PING_CLAUDE_MINUTES` | `0` | Minutes between automatic Claude quota checks (0 = off; 5-10 recommended). Skipped when a fresher reading exists. |
| `BATON_PING_CODEX_MINUTES` | `0` | Same for Codex. |
| `BATON_PING_HOURS` | — | Only run those checks between these local hours (e.g. `8-24`). |
| `BATON_PING_MODEL` | `haiku` | Model for the Claude check (the cheapest is enough). |
| `BATON_STALE_DAYS` | `1` | Threshold for the ⚠ warning. |
| `BATON_DATA_DIR` | `~/.baton` | Quota readings, tasks, logs and task worktrees. |
| `BATON_LOCAL_ROOT` | — | Folder that contains your clones (for local tasks). |
| `BATON_LOCAL_PATHS` | — | `owner/repo=path;...` when a clone isn't found automatically. |
| `BATON_LEARNING_DIR` | — | Course folder for the Learn section ([docs/learning.md](docs/learning.md)); Baton only reads it. Check it with `baton learn check`. Empty = no Learn section. |
| `BATON_CHAT_SCRATCH` | — | Optional scratch folder offered by the Agents chat next to your clones (empty = clones only). |
| `BATON_SANDBOX_IMAGE` | `baton-opencode-sandbox:latest` | Docker image for isolated Agents chat ("All permissions" mode with local models). |
| `BATON_SEARCH_URL` | — | Optional SearXNG-compatible JSON search URL for the local chat harness (see `docker/searxng/docker-compose.yml`). |
| `BATON_BRAVE_API_KEY`, `BATON_TAVILY_API_KEY` | — | Optional Brave Search or Tavily API key for the local chat harness (fallback if `BATON_SEARCH_URL` is empty; stripped by `agent_env()`). |
| `BATON_LOCAL_MODEL` | — | Model for the Local AI agent (e.g. an Ollama model name). |
| `BATON_TASK_TIMEOUT_MINUTES` | `60` | Stop a local task after this long. |
| `BATON_GUARD_STOP_IN_A_ROW`, `BATON_GUARD_STOP_IN_ALL` | `3`, `10` | Stop a local task's agent after this many agent-guard refusals of one rule in a row, or in all; it waits for Continue (once) or Cancel ([docs/agents-plan.md](docs/agents-plan.md#ao-14)). `0` turns that limit off. |
| `BATON_GIT_NAME` / `BATON_GIT_EMAIL` | Baton | Commit identity when the clone has none. |
| `BATON_CLOUD_TASKS` | `1` | `0` hides the GitHub Actions option. |
| `BATON_AUTO_MERGE` | `1` | Local tasks: merge the pull request when the tests pass; OpenCode and local-AI work after a review by Claude Code. `0` leaves a draft for you. |
| `BATON_REVIEW_CLAUDE_MODEL`, `BATON_REVIEW_CLAUDE_EFFORT` | `opus`, `medium` | Model and reasoning effort Claude Code reviews OpenCode and local-AI work with. Empty = the CLI's default. A value the CLI doesn't list falls back to its default. |
| `BATON_LEARN_HELP_MODEL`, `BATON_LEARN_HELP_EFFORT` | `claude-sonnet-5-6`, `low` | Model and effort of the helper on a part's page in Learn, through Claude Code ([docs](docs/learning.md#the-helper-le-24-2026-12-22)). An empty model turns it off. |
| `BATON_LEARN_READ_MODEL`, `BATON_LEARN_READ_EFFORT` | `opus`, `high` | Model and effort the readings of Learn are explained with, until others are chosen on the page ([docs](docs/learning.md#readings-le-26-2026-12-22)). An empty model turns it off. |
| `BATON_MAX_PARALLEL` | `3` | Local tasks running at the same time on this computer (always one per repository); the rest wait in the queue. |
| `BATON_SELF_UPDATE` | `1` | Automatically update a native Baton checkout. Set to `0` to disable automatic and manual update checks. |
| `BATON_SCHEDULED_TASK` | `Baton` | Windows Task Scheduler name restarted after native self-updates. |
| `CODEX_HOME` | `~/.codex` | Where Codex keeps its logs. |
| `CLAUDE_CONFIG_DIR` | `~/.claude` | Where Claude Code keeps its logs (tokens spent). |
| `BATON_OPENCODE_BIN` | found on PATH | Path to `opencode.exe` if it isn't found. |
| `BATON_AGY_BIN` | PATH or winget's folder | Path to the Antigravity CLI (`agy.exe`) for Gemini. |
| `BATON_OPENCODE_DB` | `~/.local/share/opencode/opencode.db` | OpenCode's database (tokens spent; read-only). |
| `BATON_OPENCODE_GO_KEY` | — | Optional: your OpenCode Go key, used to read quota for the dashboard and Huo admission. Type it yourself. |
| `BATON_ACCESS_KEY` | — | Optional (recommended when running local agents): locks the web UI and API behind a 30-day signed `HttpOnly` session cookie so local processes on `127.0.0.1` cannot call Baton endpoints. `/healthz` stays open. |
| `BATON_BROWSER_BIN` | Edge, Chrome or Chromium | Browser that opens a page of this computer for the chat's Web tab ([docs](docs/workbench.md#a-page-of-the-pc-hx-24)). |
| `BATON_TERMINAL` | `1` | Terminals of this computer in the chat ([docs](docs/workbench.md#the-terminal-hx-23)); they also need `BATON_ACCESS_KEY`. `0` turns them off. |
| `BATON_TELEGRAM_BOT_TOKEN`, `BATON_TELEGRAM_CHAT_ID` | — | Optional Telegram Bot credentials for machine alerts and finished/failed task notices. |
| `BATON_TELEGRAM_APPROVALS` | `1` | Allow once / Deny buttons on Telegram approval reminders, read by outbound long polling ([docs](docs/telegram-approvals.md)). `0` = reminder only. |
| `BATON_INBOX_REPO`, `BATON_INBOX_LABEL`, `BATON_INBOX_AUTHORS`, `BATON_INBOX_TARGET_REPO`, `BATON_INBOX_AGENT`, `BATON_INBOX_MODEL`, `BATON_INBOX_EFFORT` | off, `huo-task`, repo owner, inbox repo, `opencode`, first Go model, `medium` | Task inbox: labelled issues from allowed authors become limited tasks (OpenCode, local AI, or Claude Code in its restricted `auto` mode; PR left open) only after Allow on Telegram ([docs](docs/task-inbox.md)). |
| `BATON_ALERT_WEBHOOK_URL` | — | Optional generic JSON Webhook or ntfy.sh URL for alerts and task notices. |
| `BATON_NOTIFY_TASKS` | `1` | `1` enables task notices with the [preferences in Settings](docs/machines.md#notification-preferences-gn-117). `0` disables task notices across channels. |
| `BATON_DOCKER_WATCH` | `1` | `1` checks the Docker engine every few minutes and alerts on `/machines` and Telegram, once per outage, when Docker Desktop is down or crashed (with the known fix); `0` turns it off. See [docs/machines.md](docs/machines.md). |
| `BATON_PUBLIC_URL` | — | Address that opens Baton from the phone (e.g. the Tailscale Serve HTTPS URL); used for task links in Telegram notices. Empty = `http://127.0.0.1:8787`. Short or Detailed Telegram reports are chosen on `/machines`. |

## CLI

```
baton serve [--host 127.0.0.1] [--port 8787]   the page
baton status [--json]                          is it up, and the address other devices use
baton doctor [--fix] [--json]                  what of this installation is wrong and what to do (docs/command-line.md)
baton service install|status|restart|uninstall  start Huo with Windows
baton index [-o INDEX.md] [--lang es]          Markdown index of all projects
baton check STATUS.md ... [--base REF]        validate STATUS.md files (strict task map)
baton status review [--interactive]            compare open tasks with work in other projects
baton new "Name" [--path STATUS.md]            create a STATUS.md
baton quotas                                   quota windows as JSON
baton usage [--days 7] [--json]                tokens per model and their estimated cost by API
baton ping [claude|codex|all]                  refresh quota readings now (spends a little quota)
baton statusline                               Claude Code status line command
baton thread list|read|start|send|wait|stop    Huo's conversations from a terminal or a script (docs/outside-agents.md)
baton mcp                                      the same as an MCP server, for another agent
baton delegate -m MODEL [--write|--web] TASK   give a subtask to an OpenCode model
baton say progress|decision|milestone TEXT    inside a task: report to the owner (docs/agents-plan.md#ao-03)
baton ask TEXT [--option A] [--default A] [--wait 8m]  inside a task: ask the owner and wait (docs/agents-plan.md#ao-04)
```

See [cross-project task map reviews](docs/map-upkeep.md#on-demand-cross-project-review-gn-69)
for an example of reviewing and accepting a proposal.

JSON endpoints: `GET /api/projects`, `GET /api/quotas`.

## Security notes

- Docker publishes Baton on `127.0.0.1` only; keep it that way, because it can
  show private repositories.
- Set `BATON_ACCESS_KEY` in `.env` whenever you run local agents: it protects
  the web UI and API with a 30-day HMAC-signed `HttpOnly`, `SameSite=Strict`
  cookie (`Secure` automatically over HTTPS / Tailscale Serve), stopping a
  restricted local agent from reaching `http://127.0.0.1:8787` to escalate into
  a full-permission task. `/healthz` stays open. Every agent subprocess runs
  with a sanitized environment (`agent_env()`) that strips `BATON_*`,
  `GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_PAT`, `ANTHROPIC_API_KEY` and
  `OPENCODE_PERMISSION`. See [`docs/security.md`](docs/security.md).
- Limit the token to the repositories you use. Read-only contents access is sufficient for browsing.
- The project detail displays STATUS.md text and agent summaries with HTML escaping.
- Claude Code, Codex and Gemini tasks run with full permissions (no sandbox,
  no questions). Only send them tasks you wrote; their work merges without a
  review.
- OpenCode has no OS sandbox. Baton's rules stop commits, pushes and its extra
  tools, not a terminal command that writes elsewhere. Read-only is the default
  for `baton delegate`.
- In the Agents chat your approval is the boundary: an approved command runs as
  you and can reach anything you can. Read the command or diff before Allow.

## License

MIT, see [LICENSE](LICENSE).
