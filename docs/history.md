# Baton — Archived History

Completed milestones, earlier decisions, and log entries archived from `STATUS.md`
(Phase 3C, 2026-11-25) to keep `STATUS.md` concise as a live dashboard.

## Archived completed items
- [x] 2026-11-25 Group local models by family and put the model in use first
- [x] 2026-11-25 Stop local models and active tasks above 85 °C
- [x] 2026-11-25 Serialize task and updater Git writes in the same clone
- [x] 2026-11-25 Separate Go and pay-as-you-go models in the OpenCode chat picker
- [x] 2026-11-25 Gemini models (Antigravity CLI) and full permissions for Claude Code, Codex and Gemini
  New `gemini` agent (`agy -p … --output-format stream-json --dangerously-skip-permissions`,
  `--model`/`--effort` from `agy models`), Claude/Codex tasks with full permissions,
  merge without review except OpenCode/local AI (Claude Code, Opus medium), Gemini
  quota from `agy /usage` and tokens per day/week/model, Gemini in the Agents chat
  ([auto-merge](docs/auto-merge.md), [chat](docs/agents-chat.md)).
- [x] (Marco) Check the Agents chat from the phone
  Through Tailscale open Chat, pick Agent: OpenCode, model
  `local-inkling/inkling-2-mini` (start Inkling on Models first) and folder
  `C:\IA\pruebas-opencode (pruebas)`. Ask it to read `baton-fase1/nota.txt`
  (no question asked), then to create a file twice: allow once, deny once.
- [x] 2026-11-25 Agents chat, phase 1: OpenCode over ACP with Confirm mode
  [Design and limits](docs/agents-chat.md). Verified on this PC with OpenCode
  2.4.1 and local Inkling (read without asking, write allowed and denied,
  outside-folder read asked first); phone check pending (above).
- [x] 2026-11-25 Check existing chat runner isolation and CLI transports
- [x] 2026-11-25 Tell included OpenCode Go models apart from pay-as-you-go ones
  Asked by Marco on 2026-11-25. In the New task form (and the Agents chat later), OpenCode lists `opencode-go/...` models (covered by the OpenCode Go plan) next to `opencode/...` models (pay-as-you-go, billed to OpenCode Models credits). Two tasks with `opencode/gemini-4-neon` failed at once with "Insufficient balance ... OpenCode Go covers only requests to the OpenCode Go provider".
  - Group the OpenCode model list by provider and label each group: "Included in OpenCode Go" for `opencode-go/`, "Pay as you go (credits)" for `opencode/`, and the provider name for the rest (local `local-*`, etc.).
  - When a pay-as-you-go model is chosen, show a warning under the selector before launching.
  - When a task fails with that error, show a clear message on the task page ("This model is not included in OpenCode Go; pick an opencode-go/ model or add credits") instead of only "exit code 1", and suggest the closest included model (e.g. `opencode-go/gemini-4-argon` for `opencode/gemini-4-neon`).
  - en/es strings, tests for the grouping and the error detection (use the real error line above as a fixture), README note.
  Done when the form shows both groups labelled, the warning appears for `opencode/...`, and a fake failed task with that log shows the clear message; suite passes on Windows.
  Recommended: opencode, opencode-go/gemini-4-argon
- [x] 2026-11-24 Check a model survives a Baton restart
  With a model started from Baton's Models page, restart Baton (scheduled task
  or a self-update) and check the model is still running, still shown as
  started by Baton (not "outside Baton"), and Stop still works. Record the
  result in the Log.
  Recommended: claude-code, opus, medium
- [x] 2026-11-24 Chat page for local models (`/chat`), relayed and streamed by Baton
- [x] 2026-11-24 Fix: the Start button on model cards didn't react (covered by the card's click layer)
- [x] 2026-11-24 Start and stop a model from the live Models page (start, stop, VRAM refusal checked on Marco's PC)
- [x] 2026-11-24 Models page: this computer, VRAM budget and local models with Start/Stop
  `/models`: CPU, RAM, disk, GPU load, VRAM, temperature, power; one card per
  model in `~/.baton/models.json` with live speed and tokens served (docs/models.md).
- [x] 2026-11-24 Separate owner actions and continue finished tasks
- [x] 2026-11-24 Show the reviewer's model and effort on the task page
  Saved on the task when the review starts and shown next to "Review by"
  (for example "opus · medium"); with nothing configured the heading stays
  plain. Suite: 111 passed on Windows.
- [x] 2026-11-24 Saving a personal rating returns to the Ranking list with a confirmation toast
  The form keeps the origin filter and chart view; the message fades out and
  never repeats after a page reload. Suite: 111 passed on Windows.
- [x] 2026-11-24 Add historical delivery scores, three ranking charts and per-job rating actions
- [x] 2026-11-24 Prepare the next editable task from the project page
- [x] 2026-11-24 Recommended agent/model/effort for drafted tasks, last choice remembered, Spanish STATUS headings, project cards and page redesign
- [x] 2026-11-24 Check on the live page that "Launch next task" preselects the recommended model
  Open a project whose next item has a `Recommended:` line, press Launch next task
  and check the agent, model and effort; then open New task from Tasks and check
  it starts with the last task's choice.
  Recommended: codex, gpt-6.2-astra, low
- [x] 2026-11-24 Include OpenCode and local-AI tasks and their reviews in Ranking
- [x] 2026-11-24 Confirm the first OpenCode review and auto-merge
- [x] 2026-11-24 Verify live OpenCode reviewer scores and charts
  Find a finished OpenCode delivery in tasks.json or GitHub and compare the
  recorded review and merge outcome with Ranking. Check chart calculations
  against existing ratings and document any missing sample.
  Recommended: codex, gpt-6.2-sol, low
- [x] (Marco) Rate a real OpenCode delivery in Ranking
- [x] 2026-11-24 Organize project details and launch drafts from the Next checklist
- [x] 2026-11-24 Check the project detail on a phone
- [x] Automatic idle-only self-update with validation, rollback and status on Quotas
- [x] 2026-11-24 Confirm the first live self-update and scheduled restart on Windows
- [x] OpenCode delegation ranking with separate agent and human reviews
- [x] 2026-11-24 Visual redesign: sidebar / phone tab bar, Auto-Light-Dark theme, WCAG AA colour tokens
- [x] (Marco) Rate a real delegation from the CLI and web
- [x] 2026-11-24 Future phase for native ChatGPT and Claude model rankings
- [x] STATUS.md format and parser
- [x] Web page with projects and quota panel
- [x] Docker + README instructions
- [x] Tested on Marco's Windows PC: native (gh login) and Docker (public repos without token)
- [x] (Marco) Use Baton for a few days and give feedback
- [x] (Marco) Configure the `BATON_TOKEN` secret for the daily hub index workflow
- [x] 2026-11-24 Prepare the daily INDEX.md workflow in the hub repository
- [x] Automatic Claude/Codex quota checks via the official CLIs (`baton ping`, scheduler)
- [x] 2026-11-24 Screenshots in the README
- [x] "New task" form: GitHub issue for @claude (Claude Code GitHub Action)
- [x] Separate pages: Projects, Tasks, Quotas
- [x] Local tasks on this computer (Claude Code, Codex, local AI) in git worktrees, ending in a PR
- [x] Remote access through Tailscale Serve
- [x] 2026-11-24 Check how Codex cloud tasks can be triggered
  Recorded the [documented triggers and smoke test](docs/codex-cloud-tasks.md).
- [x] (Marco) Validate a Codex cloud implementation trigger
  Use a connected test repository and the intended Baton GitHub identity for
  the [smoke test](docs/codex-cloud-tasks.md#smoke-test). Record the task and
  delivery links, or the observed failure, before adding a form option.
- [x] OpenCode as a local agent, with any model it lists
- [x] Select model and supported reasoning effort for local Claude Code and Codex tasks
- [x] Tokens spent per day/week, per app and model (Quotas page)
- [x] OpenCode Go quota (5 h, week, month) with an optional key
- [x] 2026-11-24 Faster quota updates: 5-10 min automatic checks that skip when a newer reading exists, OpenCode Go refreshed in the background
- [x] `baton delegate`: subtasks for OpenCode models, read-only by default
- [x] State-specific task details and Claude model access, quota and other error guidance
- [x] 2026-11-24 Review a historical task and a running task in the web UI
  Open the completed task for [PR #29](https://github.com/Marcobm1/baton/pull/29)
  and a running task in Baton's Tasks page. Check the report and PR link on the
  completed task and the active step and cancel control on the running task.
  If no task is running, use the [task report fixture](tests/test_task_report.py)
  for the active step and the [web cancellation test](tests/test_runner.py)
  for the control.
  Recommended: codex, gpt-6.2-sol, low
- [x] Cancel a running task from its page
- [x] (Marco) Try cancelling a real agent task on Windows (check Task Manager afterwards)
  Use a disposable task. Cancel it from its Tasks detail page, then confirm
  the page says Cancelled and the agent and its children exit in Task Manager.
  See [cancellation behavior](docs/cancelling-tasks.md).
- [x] Show the agent's completion summary on local and cloud task pages (PRs #3 + #4 combined)
- [x] 2026-11-24 Check a live task summary from the web
  The [PR #29](https://github.com/Marcobm1/baton/pull/29) task shows a saved
  report with Summary and Checks.
- [x] Every local task (Claude Code, Codex, OpenCode, local AI) ends in a pull request; no opt-out checkbox
- [x] Auto-merge: Claude/Codex PRs merge when tests pass; OpenCode/local AI work and repos without tests get a review (with fixes) by Claude Code or Codex first
- [x] First real auto-merges without review: Codex (#10, #12) and Claude Code (#11)
- [x] Local task queue with priority (high/normal/low), one task per repository, `BATON_MAX_PARALLEL` global limit, change priority or cancel while queued
- [x] Test: "en" and "es" UI strings have the same keys and no empty text
- [x] 2026-11-24 Project dependencies (`depends_on`) and subprojects (`parent`): blocked cards turn red until the dependency is done

## Earlier decisions (2026-11-23 – 2026-11-25)
- 2026-11-25: Gemini runs through the Antigravity CLI (`agy`), offering only its Gemini models (base model + `--effort`). Its quota comes from `agy -p /usage --output-format json` (no model call, 0 tokens); its tokens are written by Baton from agy's own `result` / ACP `usage` numbers to `gemini-usage.jsonl`. In the Agents chat Gemini uses agy's "Default" mode: commands ask, but edits inside the folder don't (docs/agents-chat.md).
- 2026-11-25: local models are grouped and badged by family (e.g. Inkling, Qwen) with filter chips, variant (`Abliterated`) and context-size (`-c` / `--ctx-size`) badges, and the model currently in use is placed in the first position on `/models` and in the `/chat` model selectors (docs/models.md).
- 2026-11-25: Agents chat phase 1 talks to OpenCode over ACP on stdio (`opencode acp`, one process per conversation, no port) instead of `opencode serve`; Baton's `baton-chat` agent reads freely inside the folder and asks for every edit, command, `.env` read and outside-folder access; Allow sends "allow once" only; no answer in 10 minutes denies; All permissions is refused on the server until the container exists (docs/agents-chat.md).
- 2026-11-25: OpenCode models are grouped by provider with `opencode-go/` ("Included in OpenCode Go") first, `opencode/` ("Pay as you go (credits)") second with an inline warning when selected, and other providers (`local-*`, etc.) after; tasks failing with OpenCode's Go balance error explain the cause and suggest the closest `opencode-go/` model (docs/task-details.md).
- 2026-11-24: the chat goes through Baton (`/api/chat/<id>`, streamed) instead of opening the model's port: works from the phone, the model stays on 127.0.0.1, and only text plus reasoning effort is forwarded (docs/models.md).
- 2026-11-24: local models run as one detached `llama-server` per model from `~/.baton/models.json`, not router mode: each keeps its tuned options, a 16 GB card fits one large model anyway, and models survive Baton restarts (docs/models.md).
- 2026-11-24: a Codex cloud form option needs a live implementation task and a
  retrievable result from the intended trigger ([test plan](docs/codex-cloud-tasks.md)).
- 2026-11-24: a Next item can run in another repository with a `Repo:` line; the origin project keeps the checklist item, ticked from the finished task's page.
- 2026-11-24: an agent task can be ticked from the web when it was already done or is no longer needed; Baton commits STATUS.md like an agent would (date prefix, `next` moved, YAML-safe), refusing stale pages.
- 2026-11-24: owner checkboxes use a version-checked GitHub Contents commit. Follow-ups read the finished task by ID (docs/project-detail.md).
- 2026-11-24: the reviewer's model and effort come from settings, checked against the CLI's own list; an unknown value falls back to the CLI default so a typo can't block every merge (docs/auto-merge.md).
- 2026-11-24: every local script and stylesheet URL ends in `?v=` + a hash of all static CSS/JS, so a self-update never leaves a browser with an old file.
- 2026-11-24: the New task form starts with the draft's `Recommended:` line, else the last local task's agent/model/effort (from tasks.json, so the same on PC and phone); unavailable recommendations fall back and are named (docs/task-defaults.md).
- 2026-11-24: "blocked" is computed from `depends_on` each time projects load instead of being a status value, so it clears itself when the dependency is marked done; unknown names keep the project blocked so typos are visible (docs/dependencies.md).
- 2026-11-24: a scheduled quota check is skipped when a stored reading is fresher than the interval (the CLI just reported usage through its status line or logs), so 5-10 minute intervals cost little extra quota; OpenCode Go is asked at most every 5 minutes while the server runs, not only when the page is open (README "Quota panel").
- 2026-11-24: one design system with colour tokens for light and dark; theme Auto/Light/Dark stored per browser and applied before the first paint; phone tab bar, desktop sidebar (docs/design.md).
- 2026-11-24: project detail combines repository activity with each project's own Next checklist. Undated completions keep their source order after dated history (docs/project-detail.md).
- 2026-11-24: the updater reserves the idle queue until validation and restart finish; Windows relaunches the scheduled task after the server PID exits (docs/self-update.md).
- 2026-11-23: the page reads STATUS.md from GitHub (not local folders), so it
  works the same for every agent and every computer.
- 2026-11-23: every local task ends in a pull request (owner's request), so
  finished work is always on GitHub and visible from the phone.
- 2026-11-23: local tasks merge themselves; OpenCode/local AI work and repos
  without tests are reviewed by Claude Code or Codex first (docs/auto-merge.md).
- 2026-11-23: Claude and Codex quota readings come from local sources. OpenCode Go
  is optional and uses its configured key to query the official usage endpoint.
- 2026-11-23: Claude units: the status line sends used_percentage as 0-100 and the
  automatic check sends utilization as a 0-1 fraction; claude-usage.json stores percent.
- 2026-11-23: cancelling kills the agent's whole process tree, commits/pushes
  nothing, and deletes the worktree + local branch only if the branch is not
  on GitHub (see docs/cancelling-tasks.md).
- 2026-11-24: local tasks wait in a priority queue kept in tasks.json (one per
  repository, at most BATON_MAX_PARALLEL=3 at once); a task fetches and makes
  its worktree only when it starts; restarts keep the queue (docs/task-queue.md).

## Earlier log (2026-11-23 – 2026-11-25)
- 2026-11-25 (claude-code): Quotas → Baton updates no longer shows an old update failure as the last error once a later update has succeeded. Suite: 174 passed.
- 2026-11-25 (claude-code): Fixed the two tests that failed on GitHub's Linux runner (`find_agy` built a WindowsPath when pretending to be Windows; the two-models test had no fake GPU), added the Gemini logo and colour to Quotas and Gemini names to the ranking labels. Suite: 173 passed.
- 2026-11-25 (claude-code): Added Gemini through the Antigravity CLI (tasks, task form, Agents chat, quota windows from `agy /usage`, tokens per day/week/model), full permissions for Claude Code, Codex and Gemini tasks with merge without review, and Claude Code (Opus, medium) as the only reviewer of OpenCode/local-AI work. Checked live with agy 1.5.17 (task command, report, tokens, quota, ACP chat). Suite: 172 passed.
- 2026-11-25 (claude-code): Review of the family grouping: kept model ids without dots, and made the flat model order follow the family groups so `/models` no longer reloads every 5 s with two models in use (new regression test). Suite: 160 passed.
- 2026-11-25 (opencode): Grouped local models by family (Inkling, Qwen, etc.) with family filter chips, distinct family badges, Abliterated variant badge and context window size, and placed the model currently in use in the first position on `/models` and in `/chat` selectors (docs/models.md).
- 2026-11-25 (codex): Added [automatic GPU shutdown](docs/models.md#automatic-gpu-shutdown). Four tests covered 85/86 °C, model and reviewer shutdown, work preservation and queue recovery. Windows suite: 155 passed, three failed. Both manual cancellation cleanup failures reproduced on the base revision. The chat process-close test passed on retry.
- 2026-11-25 (codex): Serialized task and updater Git writes per clone with a 120-second wait limit and logged task retries. All six new regression cases passed. Windows suite had 152 passes and two cancellation cleanup failures, both reproduced on the unchanged base.
- 2026-11-25 (codex): Added Go, pay-as-you-go and other-provider buttons to OpenCode chat. Checked switching, the credit warning and session restoration in Edge. Windows suite: 146 passed, two known cancellation cleanup failures.
- 2026-11-25 (claude-code): Agents chat phase 1: Chat page Agent selector (Local model / OpenCode), OpenCode over ACP with model, effort and folder fixed on the server, tool calls with arguments and results, Allow/Deny with exact command or diff (CSRF, bound to one request of one conversation, 10-minute deny), All permissions disabled; fake ACP agent tests; checked live with OpenCode 2.4.1 and local Inkling and through the web API; 148 tests passed on Windows (11 new).
- 2026-11-25 (codex): Documented the folder confinement requirement, proposed ACP transport and acceptance checks for Agents chat. Implementation and phone verification are pending.
- 2026-11-25 (claude-code): review of the OpenCode Go grouping: the task page now uses the cached OpenCode model list (no `opencode models` run inside a request), kept the old log parsing for runs without an agent step; 137 tests passed on Windows.
- 2026-11-25 (opencode): grouped OpenCode models by provider ("Included in OpenCode Go" for `opencode-go/`, "Pay as you go (credits)" for `opencode/`, provider name for `local-*` and others), added a warning under the selector when an `opencode/` model is chosen, and added OpenCode Go insufficient-balance error detection on the task page with the closest included `opencode-go/` model suggestion, en/es strings, README note and tests; 137 tests passed on Windows.
- 2026-11-24 (claude-code): Chat page (nav tab) relaying /v1/chat/completions with streaming, reasoning shown apart, safe Markdown, per-model history in the browser, start a model from the chat; fixed the dead Start button; checked live with Inkling 2 Mini (~57 tok/s through Baton) at desktop and 375 px.
- 2026-11-24 (claude-code): Models page (`/models`, nav tab): this PC's CPU/RAM/disk/GPU readings, VRAM budget, Start/Stop for the llama-server models in `~/.baton/models.json`, live speed and tokens served from `--metrics`; detects servers started outside Baton; new dependency psutil 7.2.2; 130 tests passed on Windows (the two cancellation tests passed too); checked at 800 px dark and 375 px light.
- 2026-11-24 (codex): Checked the saved report and merged [PR #29](https://github.com/Marcobm1/baton/pull/29) link in Tasks. This running review showed the Codex step and the cancel button with confirmation. Windows suite: 117 passed, two known cancellation cleanup failures.
- 2026-11-24 (claude): Ranking "Reviewed scores only" toggle and rating from the list; Tasks filter by repository; project page split into Next / Done / Notes tabs with a compact header, Markdown descriptions with GitHub links; 119 tests passed; screenshots checked at 1440 and 390 px.
- 2026-11-24 (claude): Ranking redesign (summary tiles, one leaderboard with agent/you/average per model and readable names, sample counts and a few-scores warning, filter by model, 8 jobs per page with All/To rate tabs, origin chips); Tasks page keeps running and queued tasks on top and pages the history (10 per page) with status filters; 117 tests passed; checked with screenshots at 1440 and 390 px in both themes.
- 2026-11-24 (claude): after Baton merges a task it drops its 5-minute project cache, so the ticked STATUS.md item shows at once (before, a just-merged task could still look pending for up to five minutes).
- 2026-11-24 (codex): Compared official Codex triggers with Baton's Claude issue flow and documented a smoke test. Live submission is pending. Windows suite: 114 passed, two known cancellation cleanup failures.
- 2026-11-24 (codex): Added Projects and Quotas screenshots with sample data to the README. Checked both rendered image paths and inspected both PNGs. Windows suite: 114 passed, two known cancellation cleanup failures.
- 2026-11-24 (claude): `Repo: <owner/repo>` in a Next item sends its launch to that repository (badge on the project page, warning if Baton doesn't list it) and the finished task offers to tick it in the origin project; agents are told to add it. Installed the daily index workflow in Marcobm1/proyectos (skips quietly until BATON_TOKEN exists; manual run passed); 116 tests passed.
- 2026-11-24 (claude): "Mark as done" for agent tasks in STATUS.md (project page, and on a finished task whose item is still unchecked, e.g. after "no changes"); ticks with today's date and moves `next`; 115 tests passed.
- 2026-11-24 (claude): verified live: OpenCode tasks #30 and #31 were reviewed by Claude Code (opus · medium) with structured scores 9/9/10 and 10/10/10, merged after CI, and Ranking shows them (9.3 and 10.0); GLM 5.3 human average 7.4 matches the five saved human scores.
- 2026-11-24 (codex): added owner actions and editable task follow-ups. All 16 project-detail and task-default tests passed with simulated GitHub writes. Full suite: 112 passed; both Windows cancellation cleanup failures reproduced on the unchanged base.
- 2026-11-24 (opencode): the task page shows the reviewer's model and effort
  (for example "opus · medium") next to "Review by Claude Code/Codex"; both are
  saved on the task when the review starts, and nothing configured keeps the
  heading plain; 111 tests passed on Windows.
- 2026-11-24 (opencode): saving a personal rating on Ranking now returns to the
  list (origin filter and chart view kept) with a one-time "valoración guardada"
  toast that fades out and disappears from the URL; 111 tests passed on Windows.
- 2026-11-24 (codex): On live Ranking, five historical `opencode-go/glm-5.3`
  estimates averaged 6.6, with no human or combined scores for that model.
  Rate matched the model and merge result for #16 and #18. GitHub confirmed
  [CI](https://github.com/Marcobm1/baton/actions/runs/45349145376) and merge
  for #18. Local suite: 108 passed, two known Windows cancellation cleanup
  failures. A fresh structured review and Marco's rating are still pending.
- 2026-11-24 (codex): [PR #16](https://github.com/Marcobm1/baton/pull/16) logged `APPROVE` and merged `17c7bf2` after [CI passed](https://github.com/Marcobm1/baton/actions/runs/45337107945). Rate showed `opencode-go/glm-5.3`, merged, and an estimated 9/10. An isolated form save survived restart and charts matched 6.6 (agent), 8.0 (human) and 8.5 (combined). Local suite: 108 passed, two known Windows cancellation cleanup failures. Live reviewer criteria and Marco's score remain pending.
- 2026-11-24 (codex): Ranking imports finished tasks across agents, labels delivery estimates and charts agent, human and paired scores. Suite: 108 passed, two known Windows cancellation cleanup failures. Live history check pending.
- 2026-11-24 (claude): reviewer model and effort configurable (BATON_REVIEW_CLAUDE_MODEL/EFFORT, BATON_REVIEW_CODEX_MODEL/EFFORT); Marco's PC reviews with Opus 5.5 at medium effort; values the CLI doesn't list fall back to its default; 107 tests passed.
- 2026-11-24 (codex): Ranking includes finished OpenCode/local tasks, structured reviewer scores, historical reports and origin filters. Suite: 104 passed; both Windows cancellation cleanup failures also reproduced on the unchanged base. Live review check remains next.
- 2026-11-24 (codex): In live Edge, Launch next task matched the Baton recommendation and Tasks > New task matched the latest local task. Both selected Codex, gpt-6.2-astra, low.
- 2026-11-24 (claude): the self-update rolled back #22 because the new test read templates with Windows' default encoding (cp1252); it now reads UTF-8. Suite checked on Windows before merging.
- 2026-11-24 (claude): phones kept the old task-form.js after the update (only style.css and theme.js had a version in their URL), so the recommended model was not preselected there; every script and stylesheet URL now carries a version that changes with any of them; test added; 97 tests passed.
- 2026-11-24 (claude): drafted tasks carry a recommended agent/model/effort that the form preselects; the form remembers the last local choice; prompts list this computer's models; Spanish section headings parsed; cards open the project and launch the next task, project page features the next task; 96 tests passed, checked with screenshots (1440 px and 390 px, light and dark).
- 2026-11-24 (codex): Project pages open an editable next-task draft and include Done recently in history. Local and cloud prompts request the next title and description. Project detail tests passed. The Windows suite still reports two cancellation cleanup failures.
- 2026-11-24 (claude): `depends_on` and `parent` in STATUS.md; red blocked cards and detail note, blocked note in INDEX.md, en/es strings, README section and docs/dependencies.md; monitoring section added to Next; 90 tests passed.
- 2026-11-24 (opencode): quota update review: scheduled checks now skip when a fresher reading exists (5-10 minute intervals barely spend extra quota), the OpenCode Go card refreshes every 5 minutes in the background, README/.env.example recommend 5-10 minutes; 87 tests passed plus an end-to-end smoke run of the loop.
- 2026-11-24 (claude-code): visual redesign (control-panel style), sidebar on desktop and tab bar on phones, Auto/Light/Dark theme without flash, colour tokens with WCAG AA tests; checked with screenshots in both themes at 1440 px and 390 px.
- 2026-11-24 (opencode): confirmed the first live self-update on Windows: c34eb76→16a9f3a validated 05:20Z and running 05:21Z; two more updates (→551150c, →82b9604) pulled, pytest-validated and restarted themselves through the Baton scheduled task; server on 82b9604, up to date, clean checkout.
- 2026-11-24 (codex): the owner confirmed the project detail and prefilled task draft worked on mobile. The Windows self-update check is next.
- 2026-11-24 (codex): added structured project details and editable checklist drafts. All six detail tests passed, including cached GitHub failure and token-free views. Full suite: 77 passed, two known Windows cancellation cleanup failures. Phone and live PR check pending.
- 2026-11-24 (claude-code): installed #10-#12 on Windows by hand (73 tests passed there); this commit is the first one the self-updater should pull and restart on by itself.
- 2026-11-24 (codex): added native self-update, a CSRF-protected Quotas control and update history. All 11 updater tests passed; two Windows cancellation failures also reproduced on the unchanged base. Live scheduler handoff pending.
- 2026-11-24 (claude-code): task queue with priority instead of refusing a second task per repository; global limit BATON_MAX_PARALLEL; change priority / cancel while queued; queue survives restarts; en/es texts; docs/task-queue.md; tasks.json reads now take the store lock and the replace retries (Windows "Access denied" race, seen once in 3 runs); 8 new tests, 62 passing 5 runs in a row.
- 2026-11-24 (codex): added OpenCode Ranking and confirmed both reviews survived a process restart. 52 tests passed; two Windows cancellation tests also failed on the unchanged base.
- 2026-11-23 (claude-code): auto-merge of local tasks: wait for GitHub tests, review and fix by Claude Code or Codex when needed (OpenCode, local AI, repos without tests), merge the checked commit; BATON_AUTO_MERGE; docs/auto-merge.md; 7 tests.
- 2026-11-23 (opencode): test that every language has exactly the "en" keys and no
  empty UI text; "es"."ago" is empty on purpose (Spanish puts "hace" before the
  time), so the test allows that one case explicitly.
- 2026-11-23 (claude-code): Claude quota: a used-up window ("rejected" in the automatic check) now reads 100 % used instead of keeping an old reading; quota bars turn red when exhausted and orange when fast. PR #5 closed (it read status line values of 1 % or less as fractions).
- 2026-11-23 (claude-code): removed the "open a pull request" checkbox: every local task now pushes its branch and opens a PR; test for the three agents.
- 2026-11-23 (claude-code): task summary panel (combined PRs #3 and #4): the agent ends with a marked report (what, how, why, checks, problems, what you need to know); cloud tasks read it from the issue.
- 2026-11-23 (claude-code): Cancel task button (kills the process tree, no commit/push, removes worktree and branch); status cancelled/cancelada; tests.
- 2026-11-23 (codex): added collapsible task details using existing records and CLI logs. Tested legacy reports and simulated Claude access, quota and unrelated failures.
- 2026-11-23 (codex): verified private Tailscale Serve routing to native Baton and documented phone access. Replaced inline placeholder icons in quota and token cards with the bundled Anthropic, OpenAI and OpenCode images. Phone-side confirmation remains with the owner.
- 2026-11-23 (codex): verified 15 Claude Code and 10 Codex models, per-model effort selection, and 25 tests. Refreshed the task form. Checked quota backgrounds in both themes and local Anthropic, OpenAI and OpenCode logos on Windows and Docker.
- 2026-11-23 (codex): verified the live Go quota card and all three API windows on native Windows (8787) and Docker Compose (8788). Docker health check passed; 23 tests passed.
- 2026-11-23 (claude): OpenCode Go quota; baton delegate; OpenCode rules rewritten deny-first after tests; tokens section fixed.
- 2026-11-23 (claude): OpenCode agent (own permission rules, exe without shell); tokens spent per app/model.
- 2026-11-23 (claude): pages split (Projects/Tasks/Quotas); local tasks in worktrees; manual quota form removed.
- 2026-11-23 (claude): one quota card per provider; next task on project cards; New task form with CSRF protection; Claude task workflow template.
- 2026-11-23 (claude): runs at Windows logon (scheduled task, pythonw); log file when there is no console.
- 2026-11-23 (claude): automatic quota checks (claude -p stream-json unifiedWindows; codex exec).
- 2026-11-23 (claude): tested on Windows (native + Docker); fixed .env files with a BOM; Codex CLI oriented itself correctly from the hub's AGENTS.md + INDEX.md.
- 2026-11-23 (claude): v0.1.0 created.

## Archived from STATUS.md on 2026-11-29 (RV-E)

Full text of what `STATUS.md` now keeps as one line or no longer lists.

### Done recently (2026-11-26 – 2026-11-27)
- 2026-11-29: CH-05: a chat message can be a goal: the agent is told to continue up to a cap, with every way out listed ([how](docs/agents-chat.md#a-goal-keep-going-with-limits-ch-05-2026-11-29)).
- 2026-11-27: TM-1 task map layout scaling: added 3-sweep barycenter crossing reduction (**Auto** vs **Manual** card order, `M`), exact DAG transitive-edge detection (`task_map.transitive_edges()`, hidden by default and shown dashed on hover/select), automatic folding of 3+ completed tasks per lane into an expandable `"N done"` pill, **Left → Right** / **Top → Bottom** orientation (`L`), spacing slider (`[`/`]`), fit-to-screen zoom (`0`), **Display ▾** popover, and `localStorage` preference persistence (`baton/task_map.py`, `baton/routes/projects.py`, `baton/static/task-map.{css,js}`, `baton/templates/project.html`, `baton/i18n.py`, `tests/test_task_map.py`, `docs/project-detail.md`, `docs/task-map-roadmap.md`).
- 2026-11-27: Interactive per-project task map (`?tab=map`): added a Kanvas-inspired dependency graph tab inside every project page (`baton/task_map.py`, `baton/routes/projects.py`, `baton/templates/project.html`, `baton/static/task-map.{css,js}`, `baton/i18n.py`) stored directly in `STATUS.md` `## Next` (`### Group (PFX)`, `[ID]`, `(after: …)`, indented subtasks) with explicit opt-in conversion for legacy files (`POST /api/projects/{pid}/map/enable`), immediate per-edit GitHub commits guarded by optimistic blob-SHA concurrency & 409 reload recovery, strict 3-colour DFS cycle rejection, top-level-only progress counting (`baton/status.py`, `baton/project_detail.py`), live running-task matching, and `/tasks/new` launch drafts (`tests/test_task_map.py`, `tests/test_design.py`, `docs/project-detail.md`, `docs/AGENT_INSTRUCTIONS.md`).
- 2026-11-27: Town Hall dynamic 2–4 participant picker & live provider quotas: replaced the fixed 3-model form on `/townhall` (both **Start a Town Hall** and **Scheduled reviews**) with a dynamic 2–4 slot picker starting with 2 empty slots (no pre-selected models, family → model cascade, **+ Add model** up to 4, remove down to 2, live remaining quota windows next to each family from `baton/quotas.py`, dynamic moderator selector, and consensus guest kept independently optional; `baton/townhall_bridge.py`, `baton/routes/townhall.py`, `baton/templates/townhall.html`, `baton/static/townhall.{js,css}`, `tests/test_townhall.py`, `docs/townhall.md`).
- 2026-11-27: Multi-CLI Docker sandbox for **All permissions** in `/chat`: unlocked hardened Docker isolation for **Claude Code**, **Codex**, and **Gemini (`agy`)** via `docker/agents-sandbox.Dockerfile`, per-agent isolated Docker named auth volumes (`baton-sandbox-{claude,codex,gemini}-auth`), `baton sandbox-login <agent>`, `BATON_AGENTS_SANDBOX_IMAGE`, fail-closed `isolated=True` guards across `baton/chat_claude.py`, `baton/chat_codex.py`, and `baton/agent_chat.py`, hardlink & abliterated guards, and full unit/integration test coverage (`tests/test_sandbox.py`, `docs/agents-chat.md`).
- 2026-11-27: Global Claude Code desktop UI & mobile PWA: extended the Claude Code desktop aesthetic across every page (warm off-white `#faf9f5` light palette, neutral `--primary`/`--on-primary` primary buttons and active filter chips reserving blue for links/status, unified `.page-head` headers & quiet `.back-link` bars, non-wrapping card actions, horizontally scrollable mobile `.tab-bar` fixing 8-tab collisions), added a persistent collapsible global sidebar rail (`220 px` ↔ `56 px` icon rail via `localStorage` `baton-sidebar`, defaulting collapsed on `/chat`), and shipped mobile PWA support (dynamic auth-exempt `/manifest.webmanifest`, 180/192/512 PNG Huo icons, light/dark `theme-color`; `tests/test_design.py`, `docs/design.md`).
- 2026-11-27: Town Hall Phase 4: mounted the open-source [`ai-townhall`](https://github.com/Marcobm1/townhall) deliberation engine inside Huo at `/townhall` and `/townhall/{id}` (`baton/townhall_bridge.py`, `baton/routes/townhall.py`, `baton/templates/townhall*.html`, `baton/static/townhall.{css,js}`) with allowlisted workspaces, Neon/Astra/Opus + OpenCode Go defaults, live SSE progress, recurring schedules in `_quota_tick()`, Telegram completion alerts (`Notifier.notify_townhall`), **Convert to task →** (`/tasks/new?from_townhall=...`), and **Open in Chat** (`tests/test_townhall.py`, `docs/townhall.md`).
- 2026-11-27: Rebranded the visible UI and notifications/alerts to **Huo** with a custom Mr. Tail + Taoist talisman (`☲`) SVG icon & favicon (`baton/static/huo-icon.svg`): set `DEFAULT_TITLE = "Huo"`, replaced hardcoded visible `"Baton"` prose in `baton/i18n.py` with `{app}` and parameterized `Notifier` and `AlertEngine` with `app_name=settings.title` so `BATON_TITLE` updates every page, alert, and Telegram message cleanly without breaking CLI, `.env`, `~/.baton`, or scheduled tasks (`tests/test_i18n.py`, `tests/test_notify.py`, `tests/test_alerts.py`, `tests/test_design.py`, `docs/design.md`, `docs/ideas.md`).
- 2026-11-27: UI-5: unified `/chat` component for local models and ACP agents (merged the duplicated Agent/Local branches of `baton/templates/chat.html` into one root, topbar, log, composer, status bar, and `#chat-strings` payload built by `_chat_strings()`; moved assistant bubbles, copy buttons, tool rows, read-only tool groups, diffs, inline `1`/`2` approvals, and composer helpers into `baton/static/chat-common.js` so `chat.js` and `agents-chat.js` are thin transport adapters; `tests/test_design.py`, `docs/design.md`).
- 2026-11-26: UI-4: Claude Code-style messages on `/chat` (cardless assistant prose, compact one-line tool rows & read groups with status dots, line-numbered inline diffs with `+/-` stats & collapsed context hunks, inline approvals answerable with keys `1`/`2`, collapsed live `"Thinking… Ns"` → `"Thought for Ns"` timer, and unified bottom status line with context meter; `tests/test_design.py`, `docs/design.md`).
- 2026-11-26: UI-3: composer as the control centre on `/chat` (agent, readable model names via `readable_model_name()`, effort, folder, permission/tool mode, and preset/resume moved into bottom-row composer chips with upward popovers, locked-not-hidden state once started, and `Enter` / `Shift+Enter` / `Shift+Tab` / `Esc` shortcuts; `tests/test_design.py`, `docs/design.md`).
- 2026-11-26: UI-2: full-height `/chat` layout like Claude Code desktop (`body.page-chat` removes `main` max-width/padding only on `/chat`, flush full-height history column, slim topbar with title/folder/git-branch chips and `⋯` menu for Convert to task / Rename / Delete, centred `760 px` scrollable conversation, bottom-anchored composer dock, mobile drawer & tab bar preserved; `tests/test_design.py`, `docs/design.md`).
- 2026-11-26: UI-1: switched both dark token blocks in `baton/static/style.css` to neutral near-black surfaces (`#0c0c0d` / `#111113` / `#161618` / `#1e1e21`, Claude Code desktop look), updated `docs/design.md`, and verified WCAG AA contrast (`tests/test_design.py`).
- 2026-11-26: Local harness hardening & UX fixes: streaming `<tool_call>` sanitizer + Qwen3.8 XML/JSON fallback parser, explicit synthesis closing prompt (`tool_choice: "none"` with HTTP 400 retry), honest DuckDuckGo anti-bot error reporting + local SearXNG Docker setup (`docker/searxng/`) + Brave/Tavily API support, older tool-output context compaction + live per-round context meter, and collapsible `.ag-tool-group` for read/search calls (`baton/local_harness.py`, `baton/static/chat.js`, `docs/local-harness.md`).
- 2026-11-26: UI-0: fixed invisible buttons in `/chat` (suggestion chips, attach `＋`, Sign out) and the "Convert to task" link showing on an empty chat; guarded by `tests/test_design.py`.
- 2026-11-26: Local model tool-calling harness in `/chat`: opt-in **Internet + tools** mode (off by default) with OpenAI-compatible multi-round tool loop (`baton/local_harness.py`), `web_search` (DuckDuckGo HTML or optional `BATON_SEARCH_URL` SearXNG JSON), SSRF-guarded `fetch_url`, `get_datetime`, AST `calculate`, optional allowlisted-folder file/command tools, and mandatory one-shot **Allow / Deny** confirmation on writes, commands, and `.env` reads (`docs/local-harness.md`, `tests/test_local_harness.py`).
- 2026-11-26: Chat-3 overhaul: magic-byte validated raster image attachments & `Ctrl+V` paste for both local vision models and agent chats (auto-cleaned on close), selectable system prompt presets + custom system prompt, and subtle context-window usage meter in local chat (`baton/models.py`, `baton/routes/chat.py`, `tests/test_chat_vision_presets.py`).
- 2026-11-26: Chat-2 overhaul: consecutive read/search tool grouping in `/chat` (`.ag-tool-group` keeping diffs, commands, and approvals prominent), bidirectional Chat ↔ Tasks bridge (**Convert to task →** via `/tasks/new?from_thread=...` + **Open in Chat** on `/tasks/{id}`), and delayed Telegram/Webhook alerts when an agent approval waits >30 s (`baton/agent_chat.py`, `baton/notify.py`, `tests/test_chat_phase2_ux.py`).
- 2026-11-26: Chat-1 overhaul: SQLite persistent chat history (`chat_threads` + `chat_messages`), collapsible cross-device sidebar with live search/rename/delete, upgraded safe Markdown (GFM tables, code-block copy bar, blockquotes, checklists), sticky auto-scroll with `↓` jump button, copy/regenerate/edit actions, and prompt suggestion chips (`baton/chat_history.py`, `tests/test_chat_history.py`).
- 2026-11-26: UX-1/2/3 overhaul: global UI decluttering, Projects & Tasks remodel with automatic `git diff --cached --numstat`, structured agent reports, secure local `.baton-artifacts/` image gallery, and Telegram `sendPhoto` delivery.

### Finished tasks with their original detail

- [x] [GN-65] 2026-11-30 (Marco) Sign in Claude Code, Codex and Gemini inside the sandbox
  The image `baton-agents-sandbox:latest` was built on the PC on 2026-11-30, but no CLI has an auth
  volume yet (GN-35 was ticked without them). Run `baton sandbox-login claude-code`, then `codex`,
  from the Baton folder (`gemini` waits for GN-66). Verify: All permissions is enabled for that agent
  in `/chat`, and switching a running conversation to it keeps what was said (checked so far with
  OpenCode only).

- [x] [GN-59] 2026-11-30 Town Hall: drop finished sessions from memory and run schedules like live sessions (after: GN-47)
  [Audit, section 2](docs/townhall-audit-2026-11-28.md#2-town-hall-session-lifecycle--scheduled-sse-parity-gn-59): evict finished entries
  from `TownHallService._active`, and start due schedules through `start_session()` so they show live
  progress, count as active, can be cancelled and do not block the minute tick.
  Verify: tests in `tests/test_townhall.py` for eviction and for a scheduled run that streams and cancels.
  Recommended: codex, gpt-6.2-sol, medium

- [x] [GN-46] 2026-11-30 Make Chat settings editable and enable full-permission Windows workspace edits
  In `/chat`, find which providers and local models allow changing the model (and the family, where
  feasible) and the permission mode after the first message. Prefer updates between turns. Where the
  backend needs a new session, carry the context forward and make the switch visible. Verify the
  effective settings on the next turn and after reload.
  Make **All permissions** usable for editing real files in the selected Windows workspace. Diagnose why
  the option is disabled, check Docker, image and provider readiness and the writable workspace mount,
  and explain missing setup in Chat. If the container cannot do Windows-native edits, assess a separate
  opt-in host mode and document its permission boundary.
  Verify on Windows with Docker unavailable and configured, and with a temporary file whose edit is
  visible from Windows. Cover permission changes during an active turn and unsupported providers.
  Recommended: codex, gpt-6.2-sol, high
- [x] [GN-01] 2026-11-25 Hardening Phases 1–3 (security, auth, Job Objects, modularization, SQLite WAL, live task SSE, readable Gemini logs)
- [x] [GN-02] 2026-11-25 Isolated Docker container for the All permissions mode (`baton/sandbox.py`, `docker/opencode-sandbox.Dockerfile`, hardlink guard)
- [x] [GN-03] 2026-11-25 (Marco) Verify Phases 1–3 on Windows, enable BATON_ACCESS_KEY, sign in on desktop/phone, and build Docker sandbox image
- [x] [GN-04] 2026-11-25 Agents chat for OpenCode, Claude Code and Codex in Baton, with tools (`baton/chat_claude.py`, `baton/chat_codex.py`, `chat_sessions` resume)
- [x] [GN-05] 2026-11-25 Monitoring for other computers and servers, and alerts (Phases M1–M3: `/machines`, `baton monitor-agent`, `AlertEngine`, Telegram + Webhook notifications for alerts & finished/failed tasks, [docs/machines.md](docs/machines.md))
- [x] [GN-06] 2026-11-26 Hardening Phase 4: open-source release cleanup (`BATON_OWNER_TAG`, `BATON_CHAT_SCRATCH`, `BATON_SCHEDULED_TASK`, generic defaults and scrubbed docs/tests, [docs/hardening-roadmap.md](docs/hardening-roadmap.md))
- [x] [GN-07] 2026-11-26 UX-1: Global UI decluttering and layout fixes (`tests/test_ux_cleanup.py`)
- [x] [GN-08] 2026-11-26 UX-2: Remodel Projects and Tasks views with automatic git diff stats (`baton/worktree.py`, `baton/db.py`, `baton/routes/projects.py`, `tests/test_ux_projects.py`)
- [x] [GN-09] 2026-11-26 UX-3: Structured agent reports + local image artifacts gallery + Telegram photo (`baton/artifacts.py`, `baton/static/lightbox.js`, `tests/test_ux_artifacts.py`)
- [x] [GN-10] 2026-11-26 (Marco) Configure Telegram bot, `BATON_OWNER_TAG`, and `BATON_CHAT_SCRATCH` in `.env` and test notifications on `/machines`
- [x] [GN-11] 2026-11-26 Chat-1: Persistent SQLite chat history sidebar, upgraded Markdown (tables + code copy), sticky auto-scroll, and regenerate/edit actions (`baton/chat_history.py`, `tests/test_chat_history.py`)
- [x] [GN-12] 2026-11-26 Chat-2: Agent tool grouping + Chat-to-Task bridge + Telegram approval alerts (`baton/agent_chat.py`, `baton/notify.py`, `tests/test_chat_phase2_ux.py`)
- [x] [GN-13] 2026-11-26 Chat-3: Chat image attachments (vision) + local system prompt presets + context usage meter (`baton/models.py`, `baton/routes/chat.py`, `tests/test_chat_vision_presets.py`)
- [x] [GN-14] 2026-11-26 Local model tool-calling harness in `/chat`: opt-in Internet + utilities + allowlisted-folder file/command tools with mandatory Allow/Deny on writes, commands, and `.env` reads (`baton/local_harness.py`, `docs/local-harness.md`, `tests/test_local_harness.py`)
- [x] [GN-15] 2026-11-26 UI-0: Fix invisible buttons and the always-visible "Convert to task" link (global `button` rule no longer forces its colour with `!important`; `[hidden]` always wins; `tests/test_design.py`)
- [x] [GN-16] 2026-11-26 UI-1: Near-black dark theme (Claude Code desktop look — neutral charcoal/near-black tokens in `baton/static/style.css`, updated `docs/design.md`, WCAG AA verified in `tests/test_design.py`)
- [x] [GN-17] 2026-11-26 UI-2: Full-height `/chat` layout like Claude Code desktop (`body.page-chat`, flush history column, slim header with title/folder/git branch and `⋯` menu, centred `760 px` scroll viewport, bottom-anchored composer dock, mobile drawer & tab bar preserved; `tests/test_design.py`, `docs/design.md`)
- [x] [GN-18] 2026-11-26 UI-3: Composer as the control centre (bottom-row chips for agent, readable model names, effort, folder, mode, preset/resume with upward popovers, locked-not-hidden state when started, `Enter`/`Shift+Enter`/`Shift+Tab`/`Esc` shortcuts; `baton/task_models.py`, `baton/static/chat-common.js`, `tests/test_design.py`)
- [x] [GN-19] 2026-11-26 UI-4: Claude Code-style messages (cardless assistant prose, compact one-line tool rows with status dots, line-numbered inline diffs with collapsed context, inline approvals with `1`/`2` keys, live `"Thinking… Ns"` timer, unified status line with context; `baton/static/chat-common.js`, `baton/static/chat.css`, `tests/test_design.py`)
- [x] [GN-20] 2026-11-27 UI-5: One chat component for local models and agents (merged the two branches of `baton/templates/chat.html` into one composer & message shell with `_chat_strings()` and moved the shared message/tool/diff/approval renderer into `baton/static/chat-common.js`; `tests/test_design.py`, `docs/design.md`)
- [x] [GN-21] 2026-11-26 Fix flaky Windows test `tests/test_models.py::test_thermal_guard_without_page_visits[False]` (`LocalModels._state()` now retries transient Windows `PermissionError` during `os.replace`, and `_save()` uses a PID/thread-scoped temp file)
- [x] [GN-22] 2026-11-27 Local SearXNG running on Marco's PC (`baton-searxng` on `127.0.0.1:8888`), `BATON_SEARCH_URL` in `.env`, Baton restarted; `web_search` verified with Baton's own code (Docker Desktop needed stale sockets removed, see docs/local-harness.md)
- [x] [GN-23] 2026-11-27 UI-6: `/chat` polish after review (Shift+Tab only from the message box, short folder name in the header, translated tool kinds/plurals/Copy, tool rows and diffs saved in SQLite and restored on reload, search falls back when SearXNG is down, SearXNG image pinned by digest, one "new chat", round send button, neutral Deny, no keys prose, edits open, think chevron, quieter status line, cleaner empty state, mobile header and one-row chips)
- [x] [GN-24] 2026-11-27 UI-8: Claude Code desktop look across the whole app + collapsible global sidebar rail + mobile PWA (warm off-white light palette, neutral `--primary`/`--on-primary` actions, collapsible `56 px` rail defaulting collapsed on `/chat`, horizontally scrollable mobile `.tab-bar`, dynamic auth-exempt `/manifest.webmanifest` + PNG Huo icons; `tests/test_design.py`, `docs/design.md`)
- [x] [GN-25] 2026-11-27 Multi-CLI Docker sandbox for All permissions in `/chat` (Claude Code, Codex, Gemini via `docker/agents-sandbox.Dockerfile`, isolated named auth volumes, `baton sandbox-login`, fail-closed `isolated=True` guards, `tests/test_sandbox.py`, `docs/agents-chat.md`)
- [x] [GN-26] 2026-11-27 Town Hall dynamic 2–4 participant picker + live provider quotas in sessions & schedules (`baton/townhall_bridge.py`, `baton/routes/townhall.py`, `baton/templates/townhall.html`, `baton/static/townhall.{js,css}`, `tests/test_townhall.py`, `docs/townhall.md`)
- [x] [GN-27] 2026-11-27 Interactive per-project task map (`?tab=map` in `/p/{id}`: `baton/task_map.py`, `baton/static/task-map.{css,js}`, explicit opt-in enable commit, per-edit blob-SHA commits, 3-colour DFS cycle rejection, top-level-only progress, live running cards, and `/tasks/new` launch drafts; `tests/test_task_map.py`, `docs/project-detail.md`, `docs/AGENT_INSTRUCTIONS.md`)
- [x] [GN-28] 2026-11-27 TM-1: Task map layout scaling (3-sweep barycenter crossing reduction with Auto/Manual toggle `M`, `task_map.transitive_edges()` hiding redundant arrows until hover/select, 3+ done folding per lane into expandable `"N done"` pill, Left→Right / Top→Bottom orientation `L`, spacing `[`/`]`, fit-to-screen `0`, Display popover & `localStorage` prefs; `tests/test_task_map.py`, `docs/task-map-roadmap.md`)
- [x] [GN-29] 2026-11-28 UI-7: Visual smoke test for /chat (screenshots + button contrast)
  [Run the opt-in test](docs/design.md#chat-visual-smoke-test-ui-7-2026-11-28). Four Edge configurations passed and all four caught the restored global button color override.
- [x] [GN-33] 2026-11-28 TM-4: Dependency-aware runner & safe chain execution ("Queue up to here")
  Map runs wait for the source checklist. Chain preview, owner checkpoints, merge checks and
  descendant cancellation were verified locally (341 passed, 6 skipped), including Edge. See [TM-4](docs/task-map-roadmap.md#tm-4-dependency-aware-runner--safe-chain-execution).
- [x] [GN-30] 2026-11-29 Sync task-map instructions to Cairn
  Copy the task-map bullet from [Baton's agent instructions](https://github.com/Marcobm1/baton/blob/main/docs/AGENT_INSTRUCTIONS.md)
  into [Cairn's instructions](https://github.com/Marcobm1/Cairn/blob/main/AGENTS.md).
  Verify it preserves groups, IDs, dependency suffixes and two-space indented subtasks.
  Repo: Marcobm1/Cairn
  Recommended: codex, gpt-6.2-sol, low
- [x] [GN-41] 2026-11-29 Sync task-map instructions to honeypot-awareness
  Copy the same task-map bullet into [AGENTS.md](https://github.com/Marcobm1/honeypot-awareness/blob/main/AGENTS.md)
  and verify groups, IDs, dependency suffixes and subtask indentation.
  Repo: Marcobm1/honeypot-awareness
  Recommended: codex, gpt-6.2-sol, low
- [x] [GN-31] 2026-11-28 TM-2: Task map commit coalescing, 3-way conflict merge & live SSE sync
  [Save and live-update behavior](docs/project-detail.md). Verified in Edge and with pytest (335 passed, 2 skipped).
- [x] [GN-32] 2026-11-28 TM-3: Task map ergonomics (context menus, keyboard/deep-links, Kanban board view, editable STATUS.md drawer)
  [Board, shortcuts and Markdown Apply](docs/project-detail.md). Verified with pytest and desktop/mobile Playwright checks.
- [x] [GN-34] 2026-11-27 (Marco) Try `web_search` from `/chat` with a local model in **Internet + tools** mode (needs your sign-in)
- [x] [GN-35] 2026-11-28 (Marco) Build `baton-agents-sandbox:latest` (`docker build -f docker/agents-sandbox.Dockerfile -t baton-agents-sandbox:latest .`) and run `baton sandbox-login <claude-code|codex|gemini>` for the CLIs you want to use in **All permissions** mode on `/chat`
- [x] [GN-36] 2026-11-28 (Marco) Decide remaining layout question from the UI review: local chat without models showing the same composer with a setup notice instead of the old "Agent" form
- [x] [GN-37] 2026-11-28 (Marco) Install Huo as a PWA on your phone over Tailscale ("Add to Home Screen") and verify standalone launch and icon
- [x] [GN-38] 2026-11-28 (Marco) Live smoke check of Claude Code and Codex in `/chat` (Confirm approvals + resume)
  Open `/chat?agent=claude-code` and `/chat?agent=codex` in the scratch folder, verify
  Allow/Deny on a harmless command, restart Baton or start a new chat, and resume the saved session.
- [x] [GN-39] 2026-11-28 (Marco) Send a first real Gemini task from Baton
  New task → Gemini, model `gemini-3.8-flash` (low) on a small change in this
  repo; check auto-merge without review, readable log, summary, Quotas, and Telegram notice.
- [x] [GN-40] 2026-11-28 (Marco) Live smoke checks: queue two tasks on one repo and check a blocked card (hub: Cuantización → IA local)
- [x] [GN-44] 2026-11-28 Review the project map and Kanvas integration
  [Review and implementation plan](docs/project-map-kanvas-review.md). Checked both views in Edge with the same three-task fixture.
- [x] [GN-45] 2026-11-29 (Marco) Review the Map-first plan and decide whether to prototype Kanvas (after: GN-44)
  [Decision](docs/review-2026-11-29.md#kanvas): map first, native renderer stays, three Kanvas ideas adopted.
- [x] [GN-51] 2026-11-29 RV-A: Reliability after the general review
  [Findings F1–F4](docs/review-2026-11-29.md#findings). Verified with `tests/test_reliability.py` and `tests/test_visual_smoke.py`.
- [x] [GN-52] 2026-11-29 RV-B: Map as the first view of every project, with a one-row header (after: GN-51)
  [Project page layout](docs/project-detail.md#map-first-rv-b-2026-11-29). The map toolbar moved from 549 to 388 px on desktop and from 821 to 622 px at 390 px.
- [x] [GN-53] 2026-11-29 RV-C: Visual cleanup across the app (after: GN-52)
  [What changed](docs/design.md#visual-cleanup-rv-c-2026-11-29). Verified with the visual smoke test and desktop and 390 px screenshots.
- [x] [GN-54] 2026-11-29 RV-D: Reorganise the Town Hall page (after: GN-53)
  [Page layout](docs/townhall.md#page-layout-rv-d-2026-11-29). The short form and the six latest sessions share the first screen; the schedule form folds inside its list instead of a dialog, so it works without scripts.

### Decisions (2026-11-25 – 2026-11-29)
- 2026-11-29 (Marco): after the [general review](docs/review-2026-11-29.md), a consolidation pass (RV-A…RV-E) comes before new sections. The map is the first view of every project; Kanvas's renderer is not adopted.
- 2026-11-28 (TM-2): Group map edits within 1.5 seconds. Keep the blob-SHA guard and retry once when the base, local and remote maps can be merged by ID.
- 2026-11-27 (Marco): Interactive per-project task map (`?tab=map`, `baton/task_map.py`, [docs/project-detail.md](docs/project-detail.md)) stores its graph directly inside `STATUS.md` `## Next` (`### Group (PFX)`, `[ID]`, `(after: …)`, indented subtasks) so humans and agents share one source of truth. Legacy files open in read-only preview until explicitly converted via **Enable task map**; edits commit immediately with blob-SHA locking and 409 reload recovery; layout is automatic by dependency depth (no stored coordinates); progress bars count only top-level tasks so subtasks do not inflate completion.
- 2026-11-27 (Marco): Town Hall `/townhall` (both instant sessions and recurring schedules) uses a dynamic 2–4 participant picker with no pre-selected models (2 empty slots by default, family → model cascade, live remaining quota windows shown per family, dynamic moderator selector, and consensus OpenCode guest kept independently optional alongside up to 4 manual participants; [docs/townhall.md](docs/townhall.md)).
- 2026-11-27 (Marco): Multi-CLI Docker sandbox for **All permissions** in `/chat` (`docker/agents-sandbox.Dockerfile`, `baton/sandbox.py`, `baton sandbox-login`, [docs/agents-chat.md](docs/agents-chat.md)): Claude Code, Codex, and Gemini (`agy`) run inside disposable hardened containers (`--cap-drop=ALL`, `no-new-privileges`, `--pids-limit=256`, `--memory=4g`) mounting only `/workspace` plus one dedicated Docker named auth volume per CLI (`baton-sandbox-{claude,codex,gemini}-auth`). Baton never reads, stores, or forwards credentials; hardlinks and abliterated models remain refused (`403`).
- 2026-11-27 (Marco): Extended the Claude Code desktop aesthetic to the entire app + mobile PWA ([docs/design.md](docs/design.md)): warm off-white `#faf9f5` light palette, neutral primary buttons & active chips (`--primary`/`--on-primary`, blue reserved for links/focus/progress), global collapsible sidebar rail (`220 px` ↔ `56 px`, persisted in `localStorage` `baton-sidebar`, defaulting collapsed on `/chat`), scrollable mobile `.tab-bar`, and auth-exempt dynamic `/manifest.webmanifest` + PNG Huo icons.
- 2026-11-27 (Marco): Multi-agent deliberation lives in its own standalone open-source library (`Marcobm1/townhall`, pinned by exact commit SHA in `pyproject.toml`) and is mounted inside Huo at `/townhall` (`baton/townhall_bridge.py`, [docs/townhall.md](docs/townhall.md)). Workspaces are restricted to `ctx.chat_folders()`, deliberations stay read-only inside disposable git worktrees, and conclusions bridge directly into `/tasks/new?from_townhall=...`, `/chat`, Markdown export, and Telegram notices.
- 2026-11-27 (Marco): Visible UI and notification brand renamed to **Huo** (`DEFAULT_TITLE = "Huo"`, inspired by Huohuo / Mr. Tail from *Honkai: Star Rail*) with a single-source SVG brand mark & favicon (`baton/static/huo-icon.svg`) and dynamic `{app}` substitution via `BATON_TITLE`. Internal package (`baton/`), CLI, `BATON_*` env vars, `~/.baton`, and Windows scheduled task stay unchanged for compatibility.
- 2026-11-27: Chat tool rows are saved with each assistant turn (`chat_messages.tools`, JSON): only rendered fields, outputs clipped to 4,000 chars, big diffs dropped, and never the output of anything touching an `.env` file. `web_search` falls back to the next backend when local SearXNG is down. The SearXNG image is pinned by digest.
- 2026-11-26 (Marco): UI reference for `/chat` and the app is the Claude Code desktop app; the dark theme becomes near-black like Claude Code across the whole app (replaces "blue-grey, never pure black"). Plan: UI-0 … UI-5 under Next.
- 2026-11-26: Native local-model tool-calling harness (`baton/local_harness.py`, [docs/local-harness.md](docs/local-harness.md)): opt-in per conversation (Offline by default), reliable search backends (`BATON_SEARCH_URL` local SearXNG in `docker/searxng/`, `BATON_BRAVE_API_KEY`, `BATON_TAVILY_API_KEY`, or honest DuckDuckGo anti-bot error), SSRF-guarded `fetch_url` (6K default), `get_datetime`, AST `calculate`, older tool-output compaction, streaming `<tool_call>` sanitizer/fallback parser, collapsible `.ag-tool-group`, and optional allowlisted-folder file/command tools (`list_files`, `read_file`, `search_files`, `write_file`, `run_command`). Writes, commands, and `.env` reads ALWAYS require one-shot CSRF-protected Allow/Deny confirmation (never unattended, including for abliterated models).
- 2026-11-26: Three-phase Chat overhaul completed (Chat-1 SQLite history sidebar + upgraded Markdown + sticky scroll, Chat-2 tool grouping + Chat-to-Task bridge + Telegram approval pings, Chat-3 validated image attachments + system presets + context usage meter).
- 2026-11-26: Three-phase UX overhaul completed (UX-1 global decluttering, UX-2 Projects & Tasks remodel + automatic git diff stats, UX-3 structured agent reports + local `.baton-artifacts/` image gallery + optional Telegram `sendPhoto`, [docs/project-detail.md](docs/project-detail.md)).
- 2026-11-26: Hardening Phase 4 open-source cleanup: `(Owner)` is now the generic default for `BATON_OWNER_TAG` (plain names auto-wrapped), `BATON_CHAT_SCRATCH` defaults to empty on all OSes, and `BATON_SCHEDULED_TASK` defaults to `Baton` with strict allowlist validation against PowerShell injection ([docs/hardening-roadmap.md](docs/hardening-roadmap.md)).
- 2026-11-25: Machine monitoring & alerts Phases M1–M3 (`baton/machines.py`, `baton/monitor_agent.py`, `baton/alerts.py`, `baton/notify.py`): read-only push heartbeats with per-machine SHA-256 Bearer tokens, local PC self-monitoring, 24 h `machine_samples`, `AlertEngine` with 2-strike confirmation/hysteresis/cooldowns + sidebar badge, and async **Telegram** (primary) + generic **Webhook/ntfy** notifications for both machine alerts and finished/failed tasks ([docs/machines.md](docs/machines.md)).
- 2026-11-25: Agents chat Phase 2 (`baton/chat_claude.py`, `baton/chat_codex.py`): Claude Code uses bidirectional `stream-json` + `--permission-prompt-tool stdio` (`--permission-mode manual`, `--resume`); Codex uses `codex app-server` (`sandbox: "read-only"`, `approvalPolicy: "untrusted"`, `thread/resume` with `excludeTurns: true`); allow-once only, `account`/`credential_expires_at`/`planType` scrubbed, Full mode refused (403), minimal session metadata persisted in `baton.sqlite3` (`chat_sessions`) ([docs/agents-chat.md](docs/agents-chat.md)).
- 2026-11-25: Phase 1–3 hardening, isolated Docker sandbox (`baton/sandbox.py`, hardlink guard), Windows verification fixes, and auto-merge policy ([docs/security.md](docs/security.md), [docs/auto-merge.md](docs/auto-merge.md), [docs/history.md](docs/history.md)).

### Log (2026-11-25 – 2026-11-29)
- 2026-11-30 (claude-code): GN-65 checked on the PC: Claude Code and Codex in All permissions, switched from Confirm mid-conversation, recalled a word from the earlier session and wrote it to a Windows file without asking.
- 2026-11-30 (claude-code): Chat fix: with a long conversation list the page's grid row grew to the list, so the composer went off screen and the list did not scroll. One row now fills the screen.
- 2026-11-30 (claude-code): Added GN-66: Google's terms for `agy` on consumer plans; Gemini's automated uses in Huo are reviewed again on 2026-12-03 ([docs/gemini-terms.md](docs/gemini-terms.md)).
- 2026-11-30 (claude-code): GN-59: scheduled Town Hall runs start like Run now (live, Stop, counted, the tick no longer waits); finished sessions leave memory after 15 min or past 20.
- 2026-11-30 (claude-code): GN-46 done: Confirm ↔ All permissions in a running conversation (new session, given the conversation so far); checked on the PC with OpenCode and Inkling.
- 2026-11-30 (claude-code): GN-46: All permissions checked end to end on Windows: OpenCode with Inkling in its container edited a Windows file. The sandbox now passes llama-server's `--cors-origins localhost` check.
- 2026-11-30 (claude-code): GN-46: Docker runs again on the PC; agents image built; a container edits Windows files, and git now works in a mounted repo (`safe.directory` for `/workspace` only). Added GN-65 (Marco): sign in the CLIs in the sandbox.
- 2026-11-30 (claude-code): GN-46, part 1: model and effort change between turns in the agents chat, marked by a line that survives a reload; All permissions says what is missing. Mode switch to do ([docs](docs/agents-chat.md)).
- 2026-11-30 (claude-code): Added GN-64: a plan to keep STATUS.md from growing (archive finished tasks and old decisions, `baton status compact`).
- 2026-11-30 (claude-code): GN-43: the proyectos hub's AGENTS.md has Baton's task-map and keep-it-short rules, in Spanish (Marcobm1/proyectos#5).
- 2026-11-30 (claude-code): GN-42: townhall's AGENTS.md has Baton's task-map and keep-it-short rules; its STATUS.md now passes `baton check` with no long lines (Marcobm1/townhall#5).
- 2026-11-30 (claude-code): CH-14: checked on the PC with Codex and Inkling 2 Mini: a worker from the chat and its result given to the agent, the loop with real tokens and cache, Send now with and without tools. Loop speeds use the page's decimal comma.
- 2026-11-30 (claude-code): CH-13: a queue in the local chat (sent when the answer ends, held after Stop or an error) and Send now: steered into the harness loop with tools, stop-and-send without. Locked coloured chips keep readable contrast. The chat plan is complete.
- 2026-11-30 (claude-code): CH-12: a Loop chip in the local chat streams each harness round (sent, answered, returned, tokens), built from what is really sent; not saved. `secret_values` now includes the GitHub token, which `gh auth token` can supply.
- 2026-11-30 (claude-code): CH-07: workers from the agents chat (plan items, answers, menu). The task keeps `chat_thread_id`; launch and result are saved as lines of the conversation. Tested with a fake agent and in a browser; not yet with the real agents on the PC.
- 2026-11-30 (claude-code): CH-06: step-for-you cards for the four agents (a block in the answer) and for local models (a handoff tool that waits for Done or Skip). Nothing runs. Checked on the PC with Claude Code, Codex and Gemini.
- 2026-11-29 (claude-code): CH-05: a goal for agent chats. Baton sends "continue" after a turn that did not meet it, up to a cap of 1 to 10, and stops on a message, Stop, an unanswered approval, an error or low quota. Checked on the PC with Claude Code and Codex; Gemini stopped on its real quota.
- 2026-11-29 (claude-code): CH-03 with the real agents: Claude Code's plan works; Gemini's comes as an `update_steps` tool call (now read); Codex's models have no plan tool today, so no plan appears there.
- 2026-11-29 (claude-code): CH-03: plan panel above the composer for every agent, saved with the thread. Checked on the PC: Codex's `turn/plan/updated`, and Claude Code needing `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`.
- 2026-11-29 (claude-code): The record of a folder task now works on a whole Desktop (900,000 files): `os.scandir`, one digest per directory, Unity caches left out. Found by the first real task.
- 2026-11-29 (claude-code): CH-11: the owner's own tools for local models in `~/.baton/tools`, read without running, off until turned on at `/tools`, run in their own process; three explained examples.
- 2026-11-29 (claude-code): GN-63: tasks in a work folder run in the folder itself with Claude Code, Codex or Gemini: no git, no undo, and a record of the files created, changed and deleted.
- 2026-11-29 (claude-code): Work folders (`BATON_WORK_FOLDERS`) for the chat: Confirm mode only, a notice that nothing can be undone, not offered to Town Hall. Tasks there are GN-63.
- 2026-11-29 (claude-code): Recorded Marco's request to work outside a repository (idea 7) with its options and risks; GN-61 holds the two decisions it needs.
- 2026-11-29 (claude-code): CH-10: moved the nine local-harness tools into `baton/tool_registry.py` records (schema, kind, risk, confirm step, function). Schemas sent to the model are unchanged.
- 2026-11-29 (claude-code): Checked CH-02 with the real Codex, Claude Code and Gemini on the PC. Stopping Claude Code no longer shows `error_during_execution` as an error.
- 2026-11-29 (claude-code): CH-02: server-side message queue for the ACP, Claude Code and Codex chats (hold after Stop, Send now, `turn/steer` on Codex), and rejoining a running agent. Local models moved to CH-13.
- 2026-11-29 (claude-code): Planned the chat project after reading chat-on-steroids and checking what Codex, ACP and Claude Code allow. Added the Chat (CH) group.
- 2026-11-29 (claude-code): Fixed a restart that hung while a page kept an event stream open (5-second limit on shutdown). Found when the GN-58 update left Baton down for three minutes.
- 2026-11-29 (claude-code): GN-58: the minute tick runs isolated, logged steps; unknown GPU state no longer counts as idle; silent broad `except` handlers are gone and a test rejects new ones.
- 2026-11-29 (claude-code): Rescued PR #99: the 2026-11-28 Town Hall audit is in docs, checked against main (section 4 was already done by TM-4), with GN-58 to GN-60 as its tasks.
- 2026-11-29 (claude-code): Rescued PR #91 (Town Hall guest filtering, SSE resume, live status; library pinned to bc8ba08). Self-update now reinstalls a git pin whose commit moved, because pip keeps the old copy.
- 2026-11-29 (claude-code): RV-E: STATUS.md went from 45 KB to 13 KB; the full text is in docs/history.md. `baton check` warns over 20 KB or a 300-character line, and a test keeps this file within both.
- 2026-11-29 (claude-code): RV-D: Town Hall opens on the short form beside the latest sessions; advanced options, older sessions and the schedule form are folded. Idea 5 (chat ideas from chat-on-steroids) added to docs/ideas.md as a future plan.
- 2026-11-29 (claude-code): RV-C: grouped sidebar with one theme button, four phone tabs plus More, SVG icons instead of symbols in templates, sentence-case labels, shorter help texts. Left-overs in GN-57.
- 2026-11-29 (claude-code): RV-B: projects open on the map, one-row header, owner actions and running work fold into one line each, merge checks after the first paint.
- 2026-11-29 (claude-code): General review and RV-A: templates load once, restart notice, dated and rotated log, compressed and cached static files, visual smoke test for every page. Added RV-B…RV-E and GN-56.
- 2026-11-29 (claude-code): Audited unpushed work and Baton tasks: committed Codex's GN-46 (its dates said 2026-08-12), and added GN-47?GN-50 for the two conflicting PRs, the failed page-optimisation task and leftover worktrees.
- 2026-11-29 (codex): Added GN-46 to investigate live Chat settings and verify full-permission edits in a Windows workspace.
- 2026-11-28 (codex): Compared the Baton map with Kanvas v0.5.0 and documented how to make Map the project landing view and evaluate direct renderer reuse.
- 2026-11-28 (codex): Shipped TM-4 with persisted map bindings, dependency-ordered queue previews, owner checkpoints, merge verification and downstream cancellation. Split GN-30 by destination worktree.
- 2026-11-28 (codex): Added the opt-in `/chat` browser smoke test with a fake Gemini, four screenshots and a 3:1 button contrast check. Verified the skip path and the historical CSS regression.
- 2026-11-28 (codex): Checked the four target `AGENTS.md` files on GitHub for GN-30. The task-map rule still needs to be added in each repository's own worktree.
- 2026-11-28 (codex): Added the state board, mobile layout, context menus, keyboard navigation, task links and validated Markdown Apply.
- 2026-11-28 (codex): TM-2 groups rapid map edits, retries compatible concurrent writes once, and streams task status and STATUS.md revisions to open maps.
- 2026-11-27 (antigravity): Shipped TM-1 task map layout scaling: 3-sweep barycenter crossing reduction (`M`), `task_map.transitive_edges()` redundant arrow hiding, 3+ done folding per lane, Top→Bottom orientation (`L`), spacing (`[`/`]`), fit-to-screen (`0`), Display popover, and `localStorage` prefs (`baton/task_map.py`, `baton/static/task-map.{css,js}`, `baton/routes/projects.py`, `baton/templates/project.html`, `baton/i18n.py`, `tests/test_task_map.py`, `docs/project-detail.md`, `docs/task-map-roadmap.md`).
- 2026-11-27 (antigravity): Added future task-map improvement & optimization roadmap (`TM-1` – `TM-4`) in `docs/task-map-roadmap.md` and `STATUS.md`.
- 2026-11-27 (antigravity): Shipped the interactive per-project task map (`?tab=map`, `baton/task_map.py`, `baton/static/task-map.{css,js}`, `baton/routes/projects.py`, `baton/templates/project.html`, `baton/status.py`, `baton/project_detail.py`, `baton/github.py`, `baton/i18n.py`, `tests/test_task_map.py`, `tests/test_design.py`, `docs/project-detail.md`, `docs/AGENT_INSTRUCTIONS.md`).
- 2026-11-27 (antigravity): Replaced the fixed 3-model Town Hall form with a dynamic 2–4 participant picker (2 empty slots by default, family → model cascade with live quota windows from `baton/quotas.py`, dynamic moderator sync, optional consensus guest kept independent, and mirrored in Scheduled reviews; `tests/test_townhall.py`, `docs/townhall.md`).
- 2026-11-27 (antigravity): Added real Docker sandbox for **All permissions** in `/chat` for Claude Code, Codex, and Gemini (`agy`): `docker/agents-sandbox.Dockerfile`, per-agent isolated Docker named auth volumes + `baton sandbox-login`, fail-closed `isolated=True` guards across `baton/chat_claude.py`, `baton/chat_codex.py`, and `baton/agent_chat.py`, UI readiness wiring in `baton/routes/chat.py` & `baton/static/agents-chat.js`, tests in `tests/test_sandbox.py`, and docs in `docs/agents-chat.md`.
- 2026-11-27 (antigravity): Extended the Claude Code desktop UI across the entire app + mobile PWA: warm off-white light palette (`#faf9f5`), neutral `--primary`/`--on-primary` primary buttons & active chips, persistent collapsible global sidebar rail (`220 px` ↔ `56 px`, collapsed by default on `/chat`), horizontally scrollable mobile `.tab-bar`, unified page headers/back links, dynamic auth-exempt `/manifest.webmanifest` + PNG Huo icons, and regression tests (`tests/test_design.py`, `docs/design.md`).
- 2026-11-27 (antigravity): Mounted **Town Hall** Phase 4 inside Huo (`/townhall`, `/townhall/{id}`, `/api/townhall/*`): pinned `ai-townhall` commit in `pyproject.toml`, added `TownHallService`, allowlisted workspaces, live SSE progress, recurring schedules ticked in `_quota_tick()`, Telegram completion alerts (`Notifier.notify_townhall`), **Convert to task →** (`/tasks/new?from_townhall=...`), **Open in Chat**, Markdown export, `tests/test_townhall.py`, and `docs/townhall.md`.
- 2026-11-27 (codex): Recorded the proposed interactive project task map in docs/ideas.md as an unscheduled idea.
- 2026-11-27 (antigravity): Renamed the visible UI, alerts, and notifications to **Huo** (`DEFAULT_TITLE = "Huo"`, dynamic `{app}` strings in `baton/i18n.py`, `Notifier` & `AlertEngine` `app_name=settings.title`), replaced the `◆` brand mark with the fused Mr. Tail + Taoist talisman (`☲`) SVG icon & favicon (`baton/static/huo-icon.svg`), and captured future ideas in `docs/ideas.md` (`tests/test_i18n.py`, `tests/test_notify.py`, `tests/test_alerts.py`, `tests/test_design.py`, `docs/design.md`).
- 2026-11-27 (claude-code): Reviewed UI-1…UI-5 and shipped UI-6 polish (14 fixes, tool persistence + migration, search fallback, SearXNG digest pin); started SearXNG on Marco's PC and set `BATON_SEARCH_URL`.
- 2026-11-27 (gemini): Completed UI-5 unified `/chat` component for local models and ACP agents (merged the two branches of `baton/templates/chat.html` into one composer & message shell with `_chat_strings()`, extracted shared assistant bubble / tool-row / read-group / diff / `1`/`2` approval renderer into `baton/static/chat-common.js`, reduced `chat.js` and `agents-chat.js` to thin transport adapters, `tests/test_design.py`, `docs/design.md`).
- 2026-11-26 (gemini): Completed UI-4 Claude Code-style messages on `/chat` (cardless assistant prose, compact one-line tool rows with status dots, line-numbered inline diffs with collapsed context, `1`/`2` approval hotkeys, live `"Thinking… Ns"` timer, and unified bottom status line with context; `tests/test_design.py`, `docs/design.md`).
- 2026-11-26 (gemini): Completed UI-3 composer control centre on `/chat` (bottom-row chips for agent, readable model names, effort, folder, mode, preset/resume with upward popovers, locked-not-hidden session state, `Enter`/`Shift+Enter`/`Shift+Tab`/`Esc` shortcuts, `tests/test_design.py`, `docs/design.md`).
- 2026-11-26 (gemini): Completed UI-2 full-height `/chat` layout (page-scoped `body.page-chat` shell, flush left history column, slim header with title/folder/git-branch badges and `⋯` menu, centred `760 px` scroll container, bottom-anchored composer dock, `tests/test_design.py`, `docs/design.md`).
- 2026-11-26 (gemini): Completed UI-1 near-black dark theme across the whole app (`baton/static/style.css` dark token blocks, `docs/design.md`, WCAG AA verified in `tests/test_design.py`).
- 2026-11-26 (gemini): Fixed Windows NTFS sharing-violation race in `LocalModels._state()` / `_save()` (deterministic retry test in `tests/test_models.py`) and added `(Marco)` reminder to start local SearXNG in Docker.
- 2026-11-26 (gemini): Hardened local chat harness (Blocks 1–4): streaming `<tool_call>` sanitizer + Qwen3.8 XML/JSON fallback parser, explicit synthesis closing prompt, honest DDG anti-bot detection + `docker/searxng/` + Brave/Tavily support, tool-output context compaction + live timings, and `.ag-tool-group` collapsing (`tests/test_local_harness.py`).
- 2026-11-26 (claude-code): UI-0 CSS fix for invisible buttons and `[hidden]`; added UI-1…UI-5 plan (Claude Code look) and the Windows CI fix to Next.
- 2026-11-26 (gemini): Added opt-in local model tool-calling harness in `/chat` (`baton/local_harness.py`, `/api/chat/{model_id}/harness`, `/api/chat-harness/{run_id}/{permission,cancel}`, `BATON_SEARCH_URL`, `docs/local-harness.md`, `tests/test_local_harness.py`).
- 2026-11-26 (gemini): Completed Chat-3 overhaul (magic-byte validated image attachments & `Ctrl+V` paste for local vision and agent chats with auto-cleanup on close, system prompt presets + custom system prompt, context usage meter in local chat, `tests/test_chat_vision_presets.py`).
- 2026-11-26 (gemini): Completed Chat-2 overhaul (grouped read-only tool calls in `/chat`, **Convert to task →** & **Open in Chat** bridge via `from_thread`/`folder`, and delayed Telegram/Webhook alerts for unanswered chat approvals >30 s, `tests/test_chat_phase2_ux.py`).
- 2026-11-26 (gemini): Completed Chat-1 overhaul (`baton/chat_history.py`, SQLite `chat_threads`/`chat_messages`, collapsible sidebar with search/rename/delete, GFM tables + code-block copy bar, sticky auto-scroll, copy/regenerate/edit actions, `tests/test_chat_history.py`).
- 2026-11-26 (gemini): Fixed `_load_dotenv` so later duplicate keys in `.env` override earlier empty placeholders, surfaced loaded `.env` path / missing Telegram key hints on `/machines`, and added CSRF-protected manual **Restart Baton** button (`POST /machines/restart`, `SelfUpdate.restart_now`).
- 2026-11-26 (gemini): Completed UX-3 structured agent reports + secure local `.baton-artifacts/` image gallery + Telegram `sendPhoto` (`baton/artifacts.py`, `baton/static/lightbox.js`, SQLite `tasks.artifacts`, `/api/tasks/{id}/artifacts/{filename}`, `tests/test_ux_artifacts.py`).
- 2026-11-26 (gemini): Completed UX-2 Projects & Tasks remodel (status filters, "Needs attention" tray, live per-repo activity on `/`, upgraded Deliveries cards on `/p/{id}`, automatic `git diff --cached --numstat` capture + SQLite migration, `tests/test_ux_projects.py`).
- 2026-11-26 (gemini): Completed UX-1 global UI decluttering across all pages (relocated `#self-update` to `/machines`, compact VRAM strip on `/models`, unified `/tasks/{id}` action bar without duplicate summary, compact `/chat` permission pills + auto-collapsing active header, mobile tab-bar alert badge, fixed `ChecklistItem.display_title`, `tests/test_ux_cleanup.py`). Suite: 254 passed (Linux + Windows CI).
- 2026-11-26 (gemini): Completed Hardening Phase 4 open-source cleanup (`BATON_OWNER_TAG`, `BATON_CHAT_SCRATCH`, `BATON_SCHEDULED_TASK` with injection guard, generic defaults, scrubbed code/docs/tests, `tests/test_phase4.py`). Suite: 250 passed (Linux + Windows CI).
- 2026-11-25 (gemini): Completed Monitoring Phase M3 (`baton/notify.py`): async Telegram Bot + generic Webhook/ntfy notifications for machine alerts (`notified_at` stamped) and finished/failed tasks (`runner.on_finished`), token masking on errors, CSRF-protected test button on `/machines`, `.env.example`, and `tests/test_notify.py`. Suite: 245 passed.
- 2026-11-25 (gemini): Completed Monitoring Phase M2 (`baton/alerts.py`, `alerts` & `known_logins` tables, sidebar badge, Acknowledge UI). Suite: 242 passed (Linux + Windows CI).
- 2026-11-25 (gemini): Completed Monitoring Phase M1 (`/machines`, `MachineStore`, `baton monitor-agent`, per-machine SHA-256 Bearer auth). Suite: 239 passed (Linux + Windows CI).
- 2026-11-25 (gemini): Completed Agents chat Phase 2 (Claude Code + Codex + SQLite session resume). Suite: 235 passed (Linux + Windows CI).
- 2026-11-25 (gemini): Applied Windows PC verification fixes, isolated Docker sandbox, and hardening Phases 1–3C. Archive in [docs/history.md](docs/history.md).

## Archived from STATUS.md on 2026-11-30 (baton status compact)

### Done recently
- 2026-11-30: CH-12: with Loop on, the local chat shows each round as it happens: what was sent, what the model asked for, what tools gave back, tokens ([how](docs/local-harness.md#see-the-loop-ch-12-2026-11-30)).
- 2026-11-30: CH-07: a plan item or an answer can be sent to a worker, a task of the queue linked to the conversation; its result comes back as a card ([how](docs/agents-chat.md#workers-from-the-chat-ch-07-2026-11-30)).
- 2026-11-30: CH-06: an agent hands over a step only Marco can do as a card with Copy, Done and Skip; Huo never runs it ([how](docs/agents-chat.md#step-for-you-ch-06-2026-11-30)).

### Log
- 2026-11-30 (claude-code): map reorganised: the 70 General tasks moved into six themed groups, finished ones by date, open ones last by priority; `next` is GN-64.
- 2026-11-30 (claude-code): GN-70: self-update to 40a48b8 rolled back on the PC: two chat tests asked the real Docker, which now has the signed-in sandbox. `tests/conftest.py` hides it; checked on the PC (15 passed).
- 2026-11-30 (codex): GN-60: the Markdown drawer accepts leading blank lines and live map updates keep the last project during refresh failures. [Behavior and checks](docs/project-detail.md#drawer-and-live-refresh-gn-60-2026-11-30).
- 2026-11-30 (claude-code): GN-68: the end-of-task instructions and the agent rules ask to close tasks the work made done or obsolete (ticked with a reason, reported as `Map:`); added GN-69 for a later cross-project review.

## Archived from STATUS.md on 2026-12-01 (baton status compact)

### Log
- 2026-12-01 (claude-code): `/quotas`: uniform bar colour, stripes/ticks removed, `quotas.next_reset()` + `quotas.js` live countdown per provider, empty sparkline days hidden; 7 tests in `tests/test_quotas_page.py`.
- 2026-12-01 (claude-code): added GN-78 (back to the map after launching) and GN-79 (queue a blocked task behind running ones) under a new TM group.
- 2026-12-01 (codex): GN-72 added persistent manual queue order and bulk actions with chain and stale-page checks; tested desktop drag and phone arrows ([docs](docs/task-queue.md)).
- 2026-12-01 (claude-code): GN-67: `sandbox_setup()` asks each CLI in a throwaway container whether it is signed in (5 min cache for yes, 20 s for no); a new `signin_check` step when it cannot ask; 19 tests in `tests/test_sandbox_signin.py`.
- 2026-12-01 (claude-code): HU-03 second pass: the work-folder path now has its own end-to-end, auth and CSRF tests (file evidence, escaped model file names, SSE end, Stop, no `.git`); 19 orchestration tests.
- 2026-12-01 (claude-code): HU-03: `baton/orchestration.py`, `/townhall/orchestrations/*` pages, SSE and `orchestration.js` on the HU-01 bridge; `ai-townhall` pin to `a286e37` (HU-02); 17 tests incl. auth, CSRF, XSS, SSE and phone layout.
- 2026-12-01 (antigravity): HU-01 added `PolicyExecutionBridge` on Huo's queue and Docker sandbox (DS-03 checks 3–6, AttemptKey dedup, cancellation, CH-07 thread fence, no auto-merge) and bumped `ai-townhall` pin to `6d162dd`.
- 2026-12-01 (antigravity): closed GN-73 (`townhall` PR #16) and GN-74 (`proyectos` PR #9) in STATUS.md and compacted finished tasks.
- 2026-12-01 (codex): GN-69: on-demand cross-project review lists linked evidence and asks before ticking a task. Verified preview, acceptance and stale proposals with two fake projects ([usage](docs/map-upkeep.md)).
- 2026-12-01 (claude-code): GN-49 (retried after power loss): reviewed the WIP, measured every page and API (`scripts/bench_pages.py`); cached CLI lookups off the event loop, stale-while-revalidate model lists, no second nvidia-smi per poll.
- 2026-12-01 (claude-code): GN-57: `icons.js` for scripts, `stored_text.py` translates task messages and quota errors on display, readable Quotas check line, Ranking criteria folded, Town Hall status/mode translated, 15 long texts shortened.
- 2026-11-30 (claude-code): merged GN-50, GN-64 and GN-71 by hand (STATUS.md conflicts, a lint error); fixed a Town Hall test that failed near midnight; added GN-76 and GN-77.
- 2026-11-30 (claude-code): GN-71: Telegram reports built from the report sections (HTML, escaped, under 4096); webhook unchanged; added GN-75 (Marco).
- 2026-11-30 (codex): GN-50: clean worktrees are removed on task exit, and `baton prune-worktrees` previews cleanup of finished runs. [Rules and usage](docs/cancelling-tasks.md#cleaning-up-leftover-worktrees).
- 2026-11-30 (claude-code): GN-64: `baton status compact` and per-section caps; ran here, 21.6 KB -> 8 KB. GN-71/72 specs moved to their docs.
- 2026-11-30 (claude-code): added GN-72 (Marco): select queued tasks on /tasks, bulk priority/top/bottom/cancel and manual order.
- 2026-11-30 (claude-code): added GN-71 (Marco): longer Telegram task reports with summary, goals met, changes, map changes, next steps and a link.
- 2026-11-30 (claude-code): GN-56: three Kanvas ideas in the native map: green/blue upstream/downstream, state chips and Groups as filters, long arrows bent through free gaps. Browser test added.

### Done recently
- 2026-12-01: GN-78: the new-task form and the task page of a map task link "Back to map", focused on its card.
- 2026-12-01: Quotas page: one colour for every bar, no stripes or ticks, bars show what is left, and a live countdown to each provider's next reset ([docs](docs/design.md)).
- 2026-12-01: GN-67: All permissions asks the agent's CLI whether it is signed in (`codex login status`, `claude auth status`, `agy models`) in a throwaway container, cached ([docs](docs/agents-chat.md#is-the-agent-signed-in-gn-67-2026-12-01)).
- 2026-12-01: Town Hall HU-03: orchestration interface on `/townhall` (objective and workspace, lead confirmation, mandate approval, live DAG, evidence, handoffs, override, Stop) ([docs](docs/orchestration-interface.md)).
- 2026-12-01: Town Hall HU-01: policy-aware execution bridge (`PolicyExecutionBridge`) on Huo's queue and Docker sandbox enforcing DS-03 checks 3–6 ([docs](docs/orchestration-bridge.md)).
- 2026-12-01: GN-49: `/tasks/new` and `/townhall` 115 -> 9 ms, no 1.6 s wait when model lists expire, `/machines` poll 137 -> 79 ms ([table](docs/performance.md)).
- 2026-11-30: GN-64: `baton status compact` moves finished tasks, old decisions and old log lines to `docs/`; `baton check` warns per section ([how](status-size.md)).
- 2026-11-30: GN-56: the map tells upstream from downstream, filters by group and state, and routes long arrows around cards ([how](docs/project-detail.md#three-ideas-from-kanvas-gn-56-2026-11-30)).
- 2026-11-30: CH-13: messages written while a local model works wait in a queue; with tools, Send now joins the running loop at its next round ([how](docs/local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).

## Archived from STATUS.md on 2026-12-02 (baton status compact)

### Log
- 2026-12-02 (gemini): GN-88: keyboard/focus/aria-expanded/44 px/non-colour updates across `base.html`, `theme.js`, `lightbox.js`, `chat*`, `task-queue.js`, `task-map*`, `style.css`; 6 tests in `tests/test_accessibility.py` (1280 & 360 px Playwright).
- 2026-12-02 (claude-code): HU-09: `attempt_workspace.Publication`, `bridge._recover_publications`/`mark_unresolved`, `HostEvidenceReader._absent`; 13 tests in `tests/test_hu09_publication.py`.
- 2026-12-02 (claude-code): GN-82: finished Gemini's WIP (stopped by a 404): merged with GN-90's phone top bar, `conn_status` macro, `live.js` tracking, EN/ES strings; unit + real server-drop browser tests at 1280/360 px.
- 2026-12-02 (claude-code): GN-83: `baton/chat_approvals.py` (pending + state), `Permission.created`, `AgentChats.open_chats`, `/approvals/...` redirect, `approval=` notice on /chat, 409 on a second answer; 4 tests in `tests/test_chat_approvals.py`.
- 2026-12-02 (claude-code): GN-86: `followup_start` in `routes/tasks.py`, `Runner._start_ref`, `start_from` column, prompt and review notes, EN/ES form notices; 7 tests in `tests/test_followup_pr.py` with a real git origin.
- 2026-12-02 (claude-code): GN-98: autouse fixture in `tests/conftest.py` hides the host's Codex home from `quotas.codex_windows`/`ping`; regression test in `tests/test_chat_goal.py`; cause in `docs/self-update.md`.
- 2026-12-02 (claude-code): GN-84: `baton/pr_patch.py`, `Hub.pull_files` + `head_sha` in `pull_state`, `/tasks/{id}/pr-files[/patch]` fragments, `static/pr-patch.js`, EN/ES strings; 16 tests in `tests/test_pr_patch.py` (incl. 360 px browser).
- 2026-12-02 (claude-code): GN-96: `settle_unresolved`/`interruption` in the bridge, `owner_settlement_json`, `/settle` route and EN/ES card, owner verdict in `orchestration_review.py`; tests in `test_workflow_bridge.py`, `test_orchestration_settle.py`.
- 2026-12-02 (gemini): GN-94: `WorkspaceHardlinksError` + `find_hardlinks` check in `OrchestrationService.create_objective`, inline HTTP 400 error with preserved inputs on `/townhall` (EN/ES `or_hardlinks`), 3 tests in `tests/test_orchestration.py`.
- 2026-12-02 (gemini): GN-90: `.mobile-loc` section title in `base.html`/`style.css` + `mobile_loc` breadcrumbs (`Project › Task`, `Projects › Name`, etc.) across detail templates; EN/ES tests in `tests/test_design.py`.
- 2026-12-02 (claude-code): GN-86: `followup_start` in `routes/tasks.py`, `Runner._start_ref`, `start_from` column, prompt and review notes, EN/ES form notices; 7 tests in `tests/test_followup_pr.py` with a real git origin.
- 2026-12-02 (claude-code): GN-98: autouse fixture in `tests/conftest.py` hides the host's Codex home from `quotas.codex_windows`/`ping`; regression test in `tests/test_chat_goal.py`; cause in `docs/self-update.md`.
- 2026-12-02 (claude-code): GN-76: `status_merge.merge_status` + `review_merge.sync_with_base` (before the tests and on a 405, up to 3 rounds), `GitHubError.status`; 11 tests in `tests/test_status_merge.py` with fake repos; replayed GN-71/GN-50.
- 2026-12-02 (gemini): GN-85: `Hub.pull_state` + `parse_pr_url` + shared `_classify_checks`, `.pr-state` strip on `/tasks/{id}` (bilingual EN/ES), manual-merge persistence; 15 tests in `tests/test_pr_state.py`.
- 2026-12-02 (gemini): GN-89: added localized `shortcuts` (`/tasks/new`, `/chat`, `/quotas`) to `/manifest.webmanifest` in `baton/routes/api.py` and `baton/i18n.py`; expanded PWA manifest test in `tests/test_design.py`.
- 2026-12-02 (gemini): GN-92: exposed `turn_timeout_seconds` (10–600 s, default 120 s) on Town Hall session and schedule forms, wired to `SessionConfig`/`ScheduleSpec`; added form, clamping, schedule and engine tests in `tests/test_townhall.py`.
- 2026-12-02 (gemini): GN-87: shared `.empty-state` pattern and bilingual next-step CTAs across Tasks, Projects, Chat, Town Hall and Quotas; 11 tests (including Playwright contrast/interaction checks) in `tests/test_empty_states.py`.
- 2026-12-02 (claude-code): GN-81: `static/live.js` (`BatonLive.hold`/`refresh`, `baton:live` event), `task-queue.js` rebinds after updates instead of reloading; 4 tests in `tests/test_live_updates.py`, 3 browser tests in `tests/test_live_updates_browser.py`.
- 2026-12-02 (claude-code): GN-91: `TownHallService.bind_updates()` and `recover_interrupted()`, `interrupted` status on the pages; 7 tests in `tests/test_townhall_updates.py` and `tests/test_self_update.py`. Added GN-98 (a Codex goal test fails on this PC, also on main).
- 2026-12-02 (claude-code): GN-97: `task_new` copies `status_project_id`/`status_task_id` from the original (`open_map_item`); 2 tests in `tests/test_map_tick.py`.
- 2026-12-02 (claude-code): HU-08 from the `wip/hu-08-early` draft, adapted to HU-06/HU-07; 18 tests in `tests/test_hu08_containment.py`.
- 2026-12-02 (claude-code): added GN-97 ("Continue" on a map task keeps its map link), first merged as GN-96 and renumbered because HU-06 also took GN-96.
- 2026-12-02 (claude-code): HU-06, finishing Codex's partial branch: `launch_fence` re-checks only authority (no Docker/quota probes under the cancel lock); managed jobs commit locally instead of failing; 6 new tests in `tests/test_workflow_bridge.py` and `tests/test_orchestration.py`.
- 2026-12-01 (claude-code): GN-80: `Hub.tick_map_task` (one Git-data commit: tick + PR link + `compact`), `review_merge.tick_in_project` after a merge, `Runner.merged_map_run` guard + "Run again" on the form and map dialog; 9 tests in `tests/test_map_tick.py`.
- 2026-12-01 (claude-code): added GN-81 to GN-95 from a Town Hall review of Orca and T3 Code ([review](docs/orca-t3code-review.md)).
- 2026-12-01 (claude-code): whole-row drag for the task queue with Pointer Events, live preview and the server's rules shown before the drop (Marco's request).
- 2026-12-01 (claude-code): GN-79: `task_map.queue_after()` + `queue_after` in the map payload and stream; "Queue after X" on card, panel and menu reuses `/map/chain`; 3 tests in `tests/test_task_map.py`.
- 2026-12-01 (claude-code): GN-78: "Back to map" link (`/p/<project>?tab=map#<task>`) on `/tasks/new` and `/tasks/<id>` for map tasks; test in `tests/test_project_detail.py`.
- 2026-12-01 (claude-code): added GN-80 (tick a map task in its own project when its PR merges in another repo) after HU-03 ran three times.

### Done recently
- 2026-12-02: GN-77: approval timeouts and answers now record `permission_done` under `cond` before waking the agent subprocess (ACP, Claude Code, Codex), stopping goals from sending an extra turn ([docs](docs/agents-chat.md#approval-timeout-ordering-gn-77-2026-12-02)).
- 2026-12-02: GN-88: script-built menus, toggles, popovers and `<dialog>`s now keep `aria-expanded`, restore focus on Escape, add non-colour cues, and meet 44 px phone targets ([docs](docs/design.md#accessible-script-built-menus-and-dialogs-gn-88-2026-12-02)).
- 2026-12-02: HU-09: folder publication is all or nothing (journal, undo on error and restart); deletion evidence needs a readable folder or commit ([docs](docs/orchestration-bridge.md#all-or-nothing-publication-and-deletion-evidence-hu-09-2026-12-02)).
- 2026-12-02: GN-82: connection dot (`role="status"`) in the sidebar and phone top bar turns amber/red when fetches, streams or `/healthz` fail, says "Last data X min ago" and retries on `visibilitychange`/`online` ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02: GN-83: chat approvals waiting for the owner show first in "Needs attention" (agent, waiting time, link), re-checked on open and on answer ([docs](docs/agents-chat.md#approvals-in-needs-attention-gn-83-2026-12-02)).
- 2026-12-02: GN-84: a task with a PR lists the PR's changed files on demand and opens each file's patch in one column, pinned to the shown commit, with size limits and a new-push notice ([docs](docs/task-details.md#read-only-patch-view-gn-84-2026-12-02)).
- 2026-12-02: GN-96: an attempt a restart left `unresolved` shows on the objective page with what to check; Marco records succeeded (accepted on his word), failed (may retry) or cancelled ([docs](docs/orchestration-bridge.md#settling-an-interrupted-attempt-gn-96-2026-12-02)).
- 2026-12-02: GN-94: creating an orchestration objective on a work folder checks for hard links at once, refuses before a lead or attempt runs, and names the files in the form ([docs](docs/orchestration-bridge.md#early-work-folder-hard-link-check-gn-94-2026-12-02)).
- 2026-12-02: GN-90: phone top bar shows the current section title on top-level pages and a `Parent › Current` breadcrumb (including `Project › Task`) on detail pages ([docs](docs/design.md#phone-top-bar-location-gn-90-2026-12-02)).
- 2026-12-02: GN-86: "Continue" on a task whose PR is still open starts the worktree from the PR's head; the new PR still targets the base ([docs](docs/task-details.md#continue-on-a-task-whose-pr-is-still-open-gn-86-2026-12-02)).
- 2026-12-02: GN-82: connection dot (`role="status"`) in the sidebar and phone top bar turns amber/red when fetches, streams or `/healthz` fail, says "Last data X min ago" and retries on `visibilitychange`/`online` ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02: GN-83: chat approvals waiting for the owner show first in "Needs attention" (agent, waiting time, link), re-checked on open and on answer ([docs](docs/agents-chat.md#approvals-in-needs-attention-gn-83-2026-12-02)).
- 2026-12-02: GN-98: tests no longer read the owner's real Codex quota from `~/.codex`; a low Codex window stopped the Codex goal-loop test ([docs](docs/self-update.md#the-owners-real-codex-quota-gn-98-2026-12-02)).
- 2026-12-02: GN-85: task pages read live PR state (open/draft/merged/closed, checks and merge conflicts) on open without a background watcher ([docs](docs/task-details.md#live-pr-state-on-open-gn-85-2026-12-02)).
- 2026-12-02: GN-87: empty states with a concrete next step on Tasks, Projects, Chat, Town Hall and Quotas ([docs](docs/design.md#empty-states-with-a-next-step-gn-87-2026-12-02)).
- 2026-12-02: GN-89: PWA manifest adds localized home-screen shortcuts for New task (`/tasks/new`), Chat (`/chat`) and Quotas (`/quotas`).
- 2026-12-02: GN-81: `/tasks` and the project inbox update in place (`data-live` parts), wait while you type, drag or select, and say "Updated X ago · Retry" ([docs](docs/live-updates.md)).
- 2026-12-02: GN-92: Town Hall session and schedule forms expose per-turn `turn_timeout_seconds` (10–600 s, default 120 s) wired through to `TownHallEngine` ([docs](docs/townhall.md#per-turn-time-limit-gn-92-2026-12-02)).
- 2026-12-02: GN-91: self-updates and restarts wait for running Town Hall sessions; a session cut by a restart shows as interrupted ([docs](docs/townhall.md#updates-and-restarts-wait-for-sessions-gn-91-2026-12-02)).
- 2026-12-02: GN-97: "Continue" on a map task keeps its map link while the item is open, so it is ticked on merge, shown running and not queued twice ([docs](docs/map-upkeep.md#continue-on-a-map-task-gn-97)).
- 2026-12-02: HU-08 (Town Hall map): workers run on a copy of their granted files; results need checked evidence and an AI-02 review; quota keeps a floor ([docs](docs/orchestration-bridge.md#containment-evidence-review-and-quota-hu-08)).
- 2026-12-02: HU-06 (Town Hall map): approval re-checked at start and launch, atomic queue admission, Stop and restart recovery, managed jobs commit only locally ([docs](docs/orchestration-bridge.md#approval-publication-and-restart-hu-06)).
- 2026-12-01: GN-80: a map task merged in another repository is ticked (with its PR link) and archived in its own project; relaunching merged work needs "Run again" ([docs](docs/map-upkeep.md#a-task-that-runs-in-another-repository-gn-80)).
- 2026-12-01: Queue: drag any queued row (mouse, or hold on a phone); the others slide aside and refused places show why ([how](docs/task-queue.md#dragging-a-row-2026-12-01)).



- 2026-12-02: HU-10: orchestration turns reach only their provider's API hosts, Codex/Gemini are refused (no turn cap), and colleagues share the workers' quota admission ([docs](orchestration-bridge.md#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)).

## Archived from STATUS.md on 2026-12-03 (baton status compact)

### Log
- 2026-12-03 (codex): GN-119 adds a CSRF-protected cleanup card and a daily run recorded in SQLite, with disposable Git and no-JavaScript browser checks.
- 2026-12-03 (claude-code): GN-111: `baton/next_step.py` decides the step; `task_new` honours `?followup=&agent=&model=` and prefills `&step=`; `task_report._limit_failure` (Codex/OpenCode); `tests/test_next_step.py`.
- 2026-12-03 (claude-code): GN-108: `BatonChat.bindComposerKeys` (chat-common.js) replaces both Enter handlers; `html.composer-focus` hides the tab bar; viewport meta gets `interactive-widget=resizes-content`; `tests/test_chat_composer_browser.py`.
- 2026-12-03 (claude-code): self-update gives `pytest` 30 minutes (was 15; the update to cf73234 timed out and rolled back); added GN-122 to make the suite faster.
- 2026-12-03 (claude-code): GN-103: `baton/docker_watch.py` checks the engine on the minute tick (every 3 min, 2 failures) and uses the alert engine (`docker_down`, `set_condition`, `on_resolved`); `BATON_DOCKER_WATCH=0` turns it off.
- 2026-12-03 (codex): GN-104 retries failed tests once by exact ID and shows the recovered test names after restart ([docs](docs/self-update.md#retrying-failed-tests-once-gn-104-2026-12-03)).
- 2026-12-03 (claude-code): added GN-107 to GN-121 from a second Orca/T3 Code review by four Sonnet subagents ([review](orca-t3code-review-2.md)).
- 2026-12-03 (claude-code): GN-105: `.gitignore` gets `.env.*` and `!.env.example`; README `.env` section says to keep backups outside the repo; `tests/test_gitignore_env.py` uses `git check-ignore`.
- 2026-12-03 (claude-code): GN-66 closed: `docs/gemini-terms.md` records the 2026-12-01 terms (checked on antigravity.google/terms) and where each Huo use stands.
- 2026-12-03 (claude-code): GN-101: `baton/codex_turns.py` counts Codex turns; workers follow the task log, colleagues read stdout; HU-10's turn-cap list now includes Codex. Hermetic tests only (Docker down).
- 2026-12-03 (codex): GN-117 saves notification preferences in SQLite and applies Telegram quiet hours to text, photos and retries. Verified the request payloads and the EN/ES form at 360/1280 px without JavaScript.
- 2026-12-03 (claude-code): GN-110: `baton/task_card.py` builds the row lines and times (last step = newer of the step stamp and the log's mtime); `tasks.html` row macro, task page timing, `task-live.js` ticks; `tests/test_task_rows.py`, `tests/test_task_rows_browser.py` (opt-in).
- 2026-12-03 (claude-code): GN-107: `baton/static/drafts.js` keeps typed text in `localStorage` for the New task form, chat composers and Town Hall forms; `docs/drafts.md` lists the keys; `tests/test_drafts_browser.py` (opt-in).
- 2026-12-03 (claude-code): added GN-103 (Docker down alert), GN-104 (self-update reruns failing tests once) and GN-105 (ignore `.env` backups), from today's incidents.
- 2026-12-03 (claude-code): GN-66 closed: `docs/gemini-terms.md` records the 2026-12-01 terms (checked on antigravity.google/terms) and where each Huo use stands.
- 2026-12-03 (claude-code): GN-101: `baton/codex_turns.py` counts Codex turns; workers follow the task log, colleagues read stdout; HU-10's turn-cap list now includes Codex. Hermetic tests only (Docker down).
- 2026-12-03 (claude-code): GN-100: Docker Desktop 4.75 crashed at start on stale AF_UNIX sockets (`Docker\run\dockerInference`, `docker-secrets-engine\engine.sock`); with Marco's permission renamed both folders and turned `EnableDockerAI` off, then both `baton egress-check` profiles printed PASS.
- 2026-12-03 (codex): HU-14: pilot admission refuses stale or reset quota windows for workers and colleagues. Both HU-13 probes passed with writes locked ([docs](docs/orchestration-bridge.md#five-hour-reading-freshness-hu-14-2026-12-03)).
- 2026-12-03 (claude-code): GN-93: with Marco's permission, `.env` edited only in `BATON_WORK_FOLDERS` (+`Analisis`, +`Piloto` for HU-05) and `BATON_ORCHESTRATION_WRITES=0`, backup outside the repo, Huo restarted; both folders and the private `Marcobm1/pilot-sandbox` show in the task form.
- 2026-12-03 (claude-code): GN-102: `map_review.ask_model` passes `str(Path(folder) / "review.txt")` to `--file`; the test now asserts it is absolute.
- 2026-12-03 (codex): HU-12 wired the Go five-hour window into application admission and tested quota, shared reservations and independent review with writes locked.
- 2026-12-03 (claude-code): task map: help's `close` and the card menu's `toggle` (both a task late) give focus back only if it was lost; fixes the keyboard walk that failed Huo's self-update on Marco's PC (3/6 runs before, 10/10 after).
- 2026-12-02 (claude-code): map: ticked GN-96 (#204, merged before the tick landed) and removed a duplicate open GN-94 line left by a conflict merge (already done in docs/tasks-done.md).
- 2026-12-02 (claude-code): plain reports: `plain_report.task_description`, a fourth heading in `PLAIN_HEADINGS`, 2 new tests; Marco asked for the task's purpose before what happened.
- 2026-12-02 (claude-code): GN-99: `baton/plain_report.py`, `notify_report.build_plain_html`, `POST /machines/notify/plain`; 17 tests in `tests/test_plain_report.py`; real smoke run: Sonnet/Haiku 5.5 3-4 s, GPT-6-Luna 7 s, GLM 5.3 60 s.
- 2026-12-02 (claude-code): HU-10: `baton/egress.py` + `egress_proxy.py`, `baton egress-check`, `PolicyExecutionBridge.admit_colleague`/`turn_cap_denial`, colleague `--max-turns`/`steps`; 20 tests in `tests/test_hu10_limits.py`.
- 2026-12-02 (claude-code): added GN-99 (plain-language Telegram reports with a fallback model queue; Marco's idea).
- 2026-12-02 (gemini): GN-77: atomic `pending` + `permission`/`permission_done` ordering before subprocess I/O in `agent_chat.py`, `chat_claude.py`, `chat_codex.py`; regression test for all 3 transports in `tests/test_chat_goal.py` + 50 Windows runs.

- 2026-12-02: Plain Telegram reports start with what the task was for ("De qué iba la tarea"), written from its description ([docs](docs/plain-telegram-reports.md#what-the-task-was-for-2026-12-02)).

### Done recently
- 2026-12-03: GN-119: /machines previews reclaimable worktrees and offers manual or opt-in daily cleanup ([docs](docs/machines.md#disk-and-worktrees-gn-119)).
- 2026-12-03: GN-111: the task page leads with one next step and its reason (retry, run again with the agent with most quota left, fix checks, resolve conflicts, open PR); Codex/OpenCode usage limits detected ([docs](docs/task-details.md#one-primary-next-step-gn-111-2026-12-03)).
- 2026-12-03: GN-108: on touch screens Enter adds a line in both chats (the button sends), the tab bar hides while typing and the viewport resizes to the keyboard ([docs](docs/chat-typing-phone.md)).
- 2026-12-03: GN-103: a Docker Desktop outage shows on /machines and goes to Telegram once, with the crash log line and the known fix, then "recovered" ([docs](machines.md#docker-desktop-down-or-crashed-gn-103-2026-12-03)).
- 2026-12-03: GN-105: `.gitignore` ignores `.env.*` (keeping `.env.example`), so `.env` backups can't be committed; the README says to keep them in `<data>/env-backups`.
- 2026-12-03: GN-117: Machines controls task notices, muted repositories and Telegram quiet hours ([docs](docs/machines.md#notification-preferences-gn-117)).
- 2026-12-03: GN-110: task rows are three-line cards, and the task page says "running 6m · last step 3m ago" (amber after 10 min) and "took 4m" ([docs](docs/task-details.md#task-rows-and-task-times-gn-110-2026-12-03)).
- 2026-12-03: GN-107: typed text in the New task form, chat composers and Town Hall forms survives a reload ("Draft restored · Discard"; cleared on submit, never over a prefill, 7 days; [docs](docs/drafts.md)).
- 2026-12-03: GN-105: `.gitignore` ignores `.env.*` (keeping `.env.example`), so `.env` backups can't be committed; the README says to keep them in `<data>/env-backups`.
- 2026-12-03: GN-101: Codex can work and review in orchestration: Baton counts its `codex exec --json` items and stops the container at the turn cap ([docs](docs/orchestration-bridge.md#host-counted-codex-turns-gn-101-2026-12-03)).

## Archived from STATUS.md on 2026-12-04 (baton status compact)

### Log
- 2026-12-04 (claude-code): GN-116: `baton/chat_limit.py` (reset time, timer), `AgentChat._emit_error` marks `limit`, routes `/api/chat-limit` and `/api/agents/{id}/resend[/cancel]`, `createLimitCard` in `chat-common.js`; tests in `tests/test_gn116_usage_limit.py` and `test_usage_limit_browser.py`.
- 2026-12-04 (claude-code): GN-121: `task_defaults.last_repo`/`last_priority`/`recent_for_repo`, `GET /api/recent-tasks`, `loadRecent` in `task-form.js`; tests in `tests/test_gn121_*`.
- 2026-12-04 (claude-code): GN-120: sticky `.pr-file[open] > summary`, `pre.patch` unscrolled under 900 px, `initViewed`/`paintViewed` in `pr-patch.js`, `data-viewed-key` in `_pr_files.html`; tests in `tests/test_pr_patch.py`.
- 2026-12-04 (claude-code): GN-118: `baton/pwa.py` (`shared_draft`, offline page, worker text), `/sw.js`, `/share`, `share_target` in the manifest, `X-Huo` header, `static/sw-register.js`; tests in `tests/test_gn118_offline_share.py` and `test_offline_browser.py`.
- 2026-12-04 (claude-code): GN-114: `_list_threads` adds `state` to `/api/chat-threads`; `chat_threads.failed` column and `ChatHistory.set_failed`; `relTime`, `dayGroup`, `setState` in `initSidebar`; tests in `tests/test_gn114_chat_list.py` and `test_chat_list_state_browser.py`.
- 2026-12-04 (claude-code): GN-115: `deleteWithUndo`, `renameInPlace`, `foldLong`, `setSendState(mode)`, `attachQuoteButton` in `chat-common.js`; tests in `tests/test_gn115_chat_polish.py` and `test_chat_polish_browser.py`.
- 2026-12-04 (codex): GN-113: task detail watch controls and log patches with slower hidden-tab polling; route and 360 px browser tests.
- 2026-12-04 (claude-code): GN-127: `task_capability_lines` dedupes a task's capabilities for the plan view and JSON; tests in `tests/test_gn127_plan_caps.py`.
- 2026-12-04 (claude-code): GN-126: `quota_denial_text` and `quota_staleness` in the bridge, `ping.refresh()` shared with `baton ping`, quota-refresh route and card on the objective page; tests in `tests/test_gn126_refresh_stale.py`.
- 2026-12-04 (claude-code): GN-112: `task_card.needs_owner_key(s)`, `TaskStore.maybe_waiting_on_owner`, badge in `base.html`, bar and "New" marks on `/tasks`, `static/needs-you.js`; tests in `tests/test_gn112_needs_you.py`.
- 2026-12-04 (claude-code): GN-122: faster test suite: host's agy/logs hidden from test apps, compiled templates reused, pytest-xdist `-n auto` ([docs](docs/testing.md)).
- 2026-12-04 (claude-code): GN-129: named checks run on the host after the worker; their records are evidence the reviewer verifies ([docs](docs/named-checks.md)).
- 2026-12-04 (claude-code): mapped GN-129 (host-run named checks), the HU-05 pilot's open blocker.
- 2026-12-04 (claude-code): mapped GN-124–128, follow-ups from the HU-05 pilot.
- 2026-12-04 (claude-code): a managed repository task starts from its prerequisites' commits (HU-05: the verify task never saw the implement task's work).
- 2026-12-04 (claude-code): the runner discards Python caches a worker's run created before the write-scope check (HU-05 pilot paused twice on `__pycache__`).
- 2026-12-04 (claude-code): HU-05 pilot gaps: OpenCode off in orchestration (sandbox has no credentials), workers write no .pyc/pytest cache, agents image gets python + pytest (rebuild needed) ([doc](docs/orchestration-bridge.md#what-the-hu-05-pilot-found-in-the-sandbox-2026-12-04)).
- 2026-12-03 (claude-code): Town Hall pin moved to 78a923e (townhall #39): capability scopes the mandate would refuse now fail when the plan is drafted, and the prompt explains each scope.
- 2026-12-03 (claude-code): Town Hall pin moved to 758bf2c (townhall #38): the plan prompt spells out the artifact shape and that commit/open_pr are refused.
- 2026-12-03 (claude-code): Town Hall pin moved to b3e9611 (townhall #37): the lead's plan prompt now names the valid operations; the HU-05 pilot's first plan had been refused for `"read"`.
- 2026-12-03 (claude-code): OpenCode Go 403 was Cloudflare error 1010 on the `Python-urllib` User-Agent (checked without any key: default UA 403, `baton`/`curl` UA 401); `quotas.GO_USER_AGENT`, firewall refusals named as such.
- 2026-12-03 (claude-code): GN-123: `quotas._go_reason` adds OpenCode's refusal text to the 401/403 message; Marco's new key still got 403 and only the reason can say why.
- 2026-12-03 (claude-code): GN-109: `baton/task_filter.py` (q, agent, `pr=open`, faceted chip counts), `tasks_page`, `tasks.html` search bar + chip panel, `static/task-filters.js`; `tests/test_task_search.py`.

### Done recently
- 2026-12-04: GN-116: a usage limit in an agent chat shows a card with the reset time, "send my last message at reset" and "switch agent" ([docs](docs/usage-limit.md)).
- 2026-12-04: GN-121: New task starts from the last repository and priority (read from the task history) and lists five recent tasks of the repo to reuse ([docs](docs/new-task-memory.md)).
- 2026-12-04: GN-120: the PR patch view pins the open file's header, has per-device "Viewed" marks that fold a file, and no nested scroller on the phone ([docs](docs/patch-view-phone.md)).
- 2026-12-04: GN-122: `pytest -q` runs in parallel (pytest-xdist) and no test app waits for the host's `agy` or logs: 1 min 48 s on the PC, 2 min 19 s with CI's 4 workers ([docs](docs/testing.md)).
- 2026-12-04: GN-118: a service worker shows a "Can't reach Huo" page (never stores pages) and the installed app is an Android share target into New task ([docs](docs/offline-and-share.md)).
- 2026-12-04: GN-114: the chat list groups rows Today / Yesterday / Earlier, shows a relative time and a dot for running / waiting for approval / failed ([docs](docs/chat-list.md)).
- 2026-12-04: GN-115: chat delete has a 5 s Undo, rename happens in place, long messages fold, the send button says send/queue/stop, answers have Quote ([docs](docs/chat-polish.md)).
- 2026-12-04: GN-127: the plan view and its JSON list each capability once, in order ([docs](docs/hu-05-followups.md#gn-127-plan-view-list-each-capability-once-one-per-line)).
- 2026-12-04: GN-126: admission tells "stale" from "low", and the objective page has a rate-limited "Refresh now" like `baton ping` ([docs](docs/orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04)).
- 2026-12-04: GN-124: a lead plan that Town Hall's validation refuses goes back to the lead once, with the refusal quoted as data; both attempts are journaled ([docs](docs/orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04)).
- 2026-12-04: GN-129: Huo runs a plan's `run_check` from the owner's `named-checks.json` (no network, time limit) and the reviewer gets exit code and output as evidence ([docs](docs/named-checks.md)).
- 2026-12-03: The OpenCode Go card works again: Huo sends its own User-Agent (Cloudflare refused Python's default with error 1010, shown as "no Go subscription").
- 2026-12-03: GN-123: when opencode.ai refuses the Go key, Quotas shows OpenCode's reason (never the key).
- 2026-12-03: GN-109: `/tasks` history has `?q=` search (title, repo, branch, summary) plus agent and "PR open" chips; on phones a search bar sits above the tab bar with "Filters · N" ([docs](docs/task-search.md)).
- 2026-12-04: GN-112: a blue "Needs you" count on the Tasks link (sidebar, tab bar) counts the rows' "Your turn"; seen per browser in `localStorage`, "Mark all seen" on `/tasks` ([docs](docs/needs-you.md)).
- 2026-12-04 (claude-code): GN-124: `_draft_plan` asks the lead once more after a refused plan, with the refusal; tests in `tests/test_gn124_plan_retry.py`.

## Archived from STATUS.md on 2026-12-07 (baton status compact)

### Done recently
- 2026-12-07: GN-170: fixed the flaky tests: `start_goal` announces the goal before its first turn, the bridge test waits up to 90 s, the GN-139 token check no longer matches substrings ([docs](docs/merge-reliability.md#gn-170)).
- 2026-12-07: GN-172: before the commit, Baton runs the checks in the base's `.baton/preflight.json` (Baton: ruff, `node --check`, `baton check`) in the worktree; the same agent fixes a failure, up to two rounds ([docs](docs/merge-reliability.md#gn-172)).
- 2026-12-07: GN-171: `baton check` runs the queue's strict task-map parser (same owner tag, same archive rule) and `--base REF` reports unchecked tasks that were deleted; CI runs it on PRs ([docs](docs/merge-reliability.md#gn-171)).
- 2026-12-07: GN-156: `GET /api/needs` polled every 30 s while visible keeps the Tasks badge and title ("(2) Huo") right on every page and toasts once for a new item ([docs](docs/needs-you.md#needs-you-everywhere-gn-156-2026-12-07)).
- 2026-12-07: GN-155: "Later" on "Your turn"/failed rows and Needs-attention items (1 h, tonight, tomorrow 09:00, until it changes; Dismiss for failures), per device, folded under "Snoozed (N)"; "Next for you: … →" on a task page ([docs](docs/needs-you.md#later-and-next-for-you-gn-155-2026-12-07)).
- 2026-12-07: GN-151: a tap shows a 2 px bar and holds the post's button ("Still waiting for Huo…" after 8 s, never re-sent); the dot waits 15 s; "Why can't I reach Huo?" sheet; refresh slows to 60 s on a slow link ([docs](docs/live-updates.md#a-slow-link-says-so-gn-151-2026-12-07)).
- 2026-12-07: GN-160: a ready PR's next step is "Merge now" (two taps, PR and short SHA); GitHub merges only at the head the page showed; never where a review is still required ([docs](docs/task-details.md#merge-now-guarded-by-the-head-commit-gn-160-2026-12-07)).
- 2026-12-07: GN-150: live refresh waits for a lifted finger and a still page, keeps the first visible row in place after a swap and tints changed rows for 1.6 s ([docs](docs/live-updates.md#keeping-still-under-the-thumb-gn-150-2026-12-07)).
- 2026-12-07: GN-147: coarse-pointer layer (16 px fields, press effect, invisible 44 px hit areas), one border-drawn chevron for every `<details>` with animated open, `theme-color` follows Huo's theme, pulses pause in a hidden tab ([docs](docs/t3code-review-3.md)).
- 2026-12-07: GN-167: Claude Code chats can deny with a note that reaches the agent; phone photos shrink in the browser (2000 px, JPEG) and a refused file says why ([docs](docs/design.md#deny-with-a-note-and-phone-photos-gn-167-2026-12-07)).
- 2026-12-07: GN-154: "Sign out every other device" on /machines bumps a session generation signed into every cookie; same access key, this device stays in ([docs](docs/security.md#sign-out-every-other-device-gn-154-2026-12-07)).
- 2026-12-07: GN-148: task rows show status by shape (pulsing dot, dashed grey ring when queued, check, square), a monochrome agent mark and a PR checks chip from the cached `open_pulls`.
- 2026-12-07: GN-146: one `notice` macro (errors red, `role=alert`, long errors fold with Copy), one `notify.js` toast and one copy helper that says "Could not copy" ([docs](docs/design.md)).
- 2026-12-07: GN-146: one `notice` macro (errors red, `role=alert`, long errors fold with Copy), one `notify.js` toast and one copy helper that says "Could not copy" ([docs](docs/design.md)).
- 2026-12-07: GN-145: local-model approval waits now reach Telegram through the notifier's dictionary payload; a mocked end-to-end test proves one reminder is sent.
- 2026-12-07: GN-153: a /machines switch keeps the PC awake while tasks run (60 s after the last); interrupted tasks get "Continue from the branch" (carries their unfinished files) and one Telegram line ([docs](docs/machines.md#keep-the-pc-awake-interrupted-after-a-restart-gn-153-2026-12-07)).
- 2026-12-07: GN-152: Android Back closes the More sheet, chat drawer and filters (`CloseWatcher`); a phone run bar with two-step Stop, "Lost contact · Retry now" and "Keep screen on" ([docs](docs/design.md#phone-back-and-the-run-bar-gn-152-2026-12-07)).
- 2026-12-07: GN-143: /tasks reorders by drag only; checkboxes, arrows and the bulk bar are gone, `POST /tasks/queue` takes only `before`/`after` ([docs](docs/task-queue.md)).
- 2026-12-07: GN-141: /machines counts caught minute-step failures since startup and lists the latest five as cleaned one-line summaries, without tracebacks or configured secrets ([docs](docs/machines.md#caught-background-errors-gn-141)).
- 2026-12-07: GN-140: "send at reset" is saved in SQLite; after a restart the minute tick resumes a Claude Code or Codex chat and sends at the reset time, never if the owner wrote since ([docs](docs/usage-limit.md)).
- 2026-12-07: GN-139: Telegram approval reminders carry Allow once / Deny, read by outbound long polling; only the owner's chat, single-use tokens that expire with the permission ([docs](docs/telegram-approvals.md)).
- 2026-12-07: GN-138: options for Confirm on the host compared; recommends running Confirm in the agent's container, with "On this computer" kept as a labelled mode; Marco decides in GN-144 ([docs](docs/confirm-on-host.md)).
- 2026-12-07: GN-134: OpenCode admission takes only `opencode-go/*` models and needs Go's 5 h, week and month readings fresh and above the floor ([docs](docs/opencode-orchestration.md#admission-go-models-only-all-three-go-windows-gn-134-2026-12-07)).
- 2026-12-07: GN-133: OpenCode's sandbox sign-in volume, `baton sandbox-login opencode` and a sign-in check that reads `opencode auth list --format json` ([docs](docs/opencode-orchestration.md#the-sign-in-volume-gn-133-2026-12-07)).
- 2026-12-07: GN-131 and GN-132: OpenCode in orchestration: option (a), full parity with Claude Code and Codex; build tasks GN-133 to GN-137 ([docs](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- 2026-12-04: Docker Desktop starts outside the agents: every task prompt tells agents to start it only with the `Docker Desktop` scheduled task, never themselves ([docs](docs/docker-start.md)).
- 2026-12-07: GN-130: `~/.baton/named-checks.json` set up for `Marcobm1/pilot-sandbox` (`unit-tests`, validated by `named_checks.load`); re-running objective A waits in Town Hall HU-17 for a second provider.
- 2026-12-04: GN-128: OpenCode in orchestration compared three ways (Go auth volume, local models, off); recommends the Go volume, reviewer-only first; Marco decides in GN-131 ([docs](docs/opencode-orchestration.md)).
- 2026-12-04: GN-125: while a plan has no mandate the owner can "Ask the lead for a new plan" (journaled as the next revision); Huo's mandate refusal stays next to the plan ([docs](docs/orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04)).

### Log
- 2026-12-07 (claude-code): merge reliability: analysis and plan in `docs/merge-reliability.md`; AGENTS.md asks for ruff and `baton check`; the task prompt forbids deleting checklist lines; added GN-170 to GN-176; GN-177 (hotfix #289) done.
- 2026-12-07 (claude-code): GN-156: `/api/needs` route in `routes/tasks.py`, polling, title and toast in `needs-you.js`; tests in `tests/test_gn156_needs_everywhere.py`.
- 2026-12-07 (claude-code): GN-155: `task_card.snooze_key`/`next_for_you`, `owner_snooze_key` on attention items, `#snooze-menu` in `base.html`, snooze store in `needs-you.js`; tests in `tests/test_gn155_snooze.py`.
- 2026-12-07 (claude-code): GN-151: `static/pending.js` (nav bar, submit hold, 8 s toast), `live.js` grace/`ERROR_AFTER`/`pace()`/backoff and `#conn-sheet` in `base.html`; tests in `tests/test_gn151_slow_link.py`.
- 2026-12-07 (claude-code): GN-149: `--fs-*`/`--radius-xs` tokens in `style.css`, all seven stylesheets moved to them; `test_type_and_radius_use_the_tokens` in `test_design.py`.
- 2026-12-07 (claude-code): GN-160: `next_step.can_merge_now` + `merge_now` step, `pull_state` returns `merge_state`, `POST /tasks/{id}/merge` → `review_merge.merge_now`; tests in `tests/test_gn160_merge_now.py`.
- 2026-12-07 (claude-code): GN-150: `live.js` stillness wait (touch, 1 s after scroll), anchor by `data-live-key`, `.live-changed` tint ignoring `<time>`/`data-live-ignore`; keys on task rows, project cards, attention items; tests in `tests/test_gn150_live_still.py`.
- 2026-12-07 (claude-code): GN-167: `answer(..., note=)` on the three chat classes (only Claude Code sends it), `note` in `/api/agents/{id}/permission`, note box in `chat-common.js`, `shrink()`/`refuse()` for images; tests in `tests/test_chat_deny_note.py`.
- 2026-12-07 (claude-code): GN-154: `SessionGeneration` and `v2.<generation>…` tokens in `baton/auth.py` (v1 = generation 0), `/machines/sign-out-all` with a "Signed-in devices" card; tests in `tests/test_gn154_sign_out_all.py`.
- 2026-12-07 (claude-code): GN-147: style.css touch block + chevron (old ▸ / › markers removed from `chat.css`, `machines.css`, `.pr-file`); `theme.js` syncs `theme-color` and sets `data-tab-hidden`; tests in `test_design.py`.
- 2026-12-07 (claude-code): GN-148: `.st-glyph` shapes, `.agent-mark`, PR checks chip (`task_card.pr_checks_chip`, fed by cached `open_pulls`); queued rows are grey; tests in `tests/test_gn148_task_rows.py`.
- 2026-12-07 (claude-code): GN-153: `baton/keep_awake.py` (SetThreadExecutionState on its own thread), `/machines/keep-awake`, `Runner.recover()` returns interrupted tasks for `Notifier.notify_interrupted`, `interrupted:<id>` start in the runner; tests in `tests/test_gn153_keep_awake.py`.
- 2026-12-07 (claude-code): GN-152: `static/back.js` (BatonBack, CloseWatcher) wired into the More sheet, chat drawer and filters; run bar, two-step Stop/Cancel and wake lock in `task.html`/`task-live.js`; tests in `tests/test_gn152_back_and_run_bar.py`.
- 2026-12-07 (claude-code): GN-146: `notice` macro, `static/notify.js` (toast + copy helper) replace `.warn` errors, the ranking toast, `.chat-undo`, `.tm-toast` and four copy paths; tests in `tests/test_gn146_notices.py`.
- 2026-12-07 (opencode): GN-145: adapted local-harness approval callbacks to the notifier's dictionary payload; added a mocked end-to-end Telegram reminder test.
- 2026-12-07 (claude-code): GN-143: removed queue checkboxes, arrows, bulk bar, their JS/CSS/strings and the priority/cancel/top/bottom/up/down actions of `Runner.edit_queue`; tests updated.
- 2026-12-07 (claude-code): moved the T3 group's free-text pointer line into GN-146, so the task map parses again (strict parser: "expected a group, task, or indented task detail").
- 2026-12-07 (claude-code): GN-143: removed queue checkboxes, arrows, bulk bar, their JS/CSS/strings and the priority/cancel/top/bottom/up/down actions of `Runner.edit_queue`; tests updated.
- 2026-12-07 (claude-code): GN-142: `docs/t3code-review-3.md` lists every proposal with its verdict; added group T3 (GN-146 to GN-169); no code.
- 2026-12-07 (opencode): GN-141: `Steps` keeps a thread-safe since-startup count and five cleaned one-line errors; `/machines` shows them in English and Spanish; tests in `tests/test_gn141_background_errors.py`.
- 2026-12-07 (claude-code): GN-139: `baton/telegram_approvals.py` (tokens, `getUpdates` poller), `reply_markup` in `Notifier`, `BATON_TELEGRAM_APPROVALS`; tests in `tests/test_gn139_telegram_approvals.py`; added GN-145.
- 2026-12-07 (claude-code): GN-138: [docs/confirm-on-host.md](docs/confirm-on-host.md) (options A–E for Confirm on the host, recommendation B); added GN-144 (Marco decides); no code.
- 2026-12-07 (claude-code): GN-135: `_default_automation_allowed("opencode")` on; `sandbox.opencode_policy_config` (`enabled_providers: ["opencode-go"]`); `sandbox_denial_text` and page notes; tests in `tests/test_gn135_opencode_roles.py`.
- 2026-12-07 (claude-code): added GN-143 (Tasks page: drag only), Marco's request.
- 2026-12-07 (claude-code): restored GN-134 as done in `docs/tasks-done.md` (its run deleted the line, which held the queue); added GN-142.
- 2026-12-07 (claude-code): GN-134: `model_denial` and `ORCHESTRATION_MODEL_PREFIX`, `quota_window`, `web.ADMISSION_WINDOWS`; `admit_colleague(agent, model)`; tests in `tests/test_gn134_opencode_admission.py`.
- 2026-12-07 (claude-code): GN-133: `AGENT_SANDBOX_PROFILES["opencode"]`, `sandbox_setup(signin=)`, opencode image data folder, `sandbox-login opencode`; tests in `tests/test_opencode_sandbox_signin.py`.
- 2026-12-07 (claude-code): GN-130 named-checks file on the host; GN-131 decision recorded; GN-132 mapped GN-133 to GN-137; new tasks GN-138 to GN-141.
- 2026-12-04 (claude-code): `DOCKER_RULE` in `baton/agents.py`, added to the task and work-folder prompts; test `tests/test_docker_start_rule.py`; cause and fix in `docs/docker-start.md`.
- 2026-12-04 (claude-code): GN-128 follow-up: merged main; `start_goal` no longer announces a goal its first turn already ended (CI saw two "ended" events); test in `tests/test_chat_goal.py`.
- 2026-12-04 (claude-code): GN-128: proposal [docs/opencode-orchestration.md](docs/opencode-orchestration.md) (credential, egress, HU-12 admission and risks per option); no code.
- 2026-12-04 (claude-code): GN-125: `request_new_plan`, `mandate_refused` note, `new-plan` route and card on the objective page; tests in `tests/test_gn125_new_plan.py`.
- 2026-12-04 (claude-code): GN-125 follow-up: merged main, made the GN-125 tests independent of the host's named checks.
- 2026-12-04 (claude-code): GN-116 follow-up: merged main, fixed ruff errors that failed the PR's lint job.

## Archived from STATUS.md on 2026-12-08 (baton status compact)

### Log
- 2026-12-08 (claude-code): GN-169: `investigate_href` and `_baton_repo` in `routes/machines.py`, the link under the caught errors on `/machines`; tests in `tests/test_gn169_investigate_errors.py`.
- 2026-12-08 (claude-code): GN-162: `open_pulls` head/fork, `pull_state` head_ref/fork/title, `is_pr_branch`, `pr_start` and `pr` on `/tasks/new` and `/tasks`; tests in `tests/test_gn162_work_on_pr.py`.
- 2026-12-08 (claude-code): GN-161: `Task.start_after` (+ SQLite column), `Runner.dispatch_due`, `next_step.quota_lines`/`clock_text`, `?at=` on `/tasks/new`; tests in `tests/test_gn161_quota_run_at.py`.
- 2026-12-08 (claude-code): GN-159: `patch_lines` gives new-side numbers, `changed_file_kind`/`change_breakdown`/`review_notes_text` in `pr_patch.py`, `review`/`review_sha` on `/tasks/new`, notes and filter in `pr-patch.js`; tests in `tests/test_gn159_patch_review.py`.
- 2026-12-08 (claude-code): GN-158: `chat_notify.py` (events -> `Notifier.notify_chat`), `viewing` around the chat event stream, `NotificationPreferences.chats/muted_until`, `/machines/notify/mute`; tests in `tests/test_gn158_chat_notify.py`.
- 2026-12-08 (claude-code): GN-181: `CommandSandbox` in `local_harness.py`, `sandbox_check_docker_command(read_only=False)`; tests in `tests/test_gn181_harness_command_container.py`; checked live: no DNS, no route, writes reach the folder.
- 2026-12-08 (claude-code): GN-179: Gemini and OpenCode in `CONTAINER_CONFIRM_AGENTS`, `AgentChats.confirm_setup`, `confirm_container_config`, `sandbox_docker_command(signin_volume=)`; tests in `tests/test_gn179_confirm_container.py`.
- 2026-12-08 (claude-code): GN-180: host radio, `hostOnly`/`applyPlace` in `agents-chat.js`, `data-work-folder`/`data-place` on the page; tests in `tests/test_gn180_mode_chip.py`.
- 2026-12-08 (claude-code): GN-178: mode `host`, `CONTAINER_CONFIRM_AGENTS`, `AgentChats.resolve_mode`, Codex `danger-full-access` + `untrusted` in the container, `chat_sessions.place`; tests in `tests/test_gn178_confirm_container.py`.
- 2026-12-08 (claude-code): GN-183: the send-at-reset test now schedules the reset 6 s ahead, so the timer cannot fire before `scheduled` is read (30 runs green).
- 2026-12-08 (claude-code): GN-144 answers recorded; mapped GN-178 to GN-182 (Confirm in the container), GN-183 (flaky test), GN-184 to GN-187 (preflight in other repos).
- 2026-12-07 (claude-code): GN-175: `baton/left_open.py` (`LeftOpenWatch`), `Runner.left_open`, `Hub.pr_open`, `Notifier.notify_left_open_wait`, run from the minute tick; tests in `tests/test_gn175_left_open.py`.
- 2026-12-07 (claude-code): GN-174: `baton/map_guard.py` (`repair_map`, `MapGuard`), `review_merge.guard_maps`, `Hub.merge` returns the merge commit, `Hub.merge_changes`/`map_files`/`file_at`/`open_map_repair`, `Notifier.notify_map_guard`; tests in `tests/test_gn174_map_guard.py`.
- 2026-12-07 (claude-code): GN-176: `baton/fix_round.py`, `ChecksFailed`, `Runner._plan_fix_round`/`_queue_fix_round`, `Task.fix_of` column, `Hub.failed_logs`, `Notifier.format_fix_failed`; tests in `tests/test_gn176_fix_round.py`.
- 2026-12-07 (claude-code): GN-173: `baton/flaky.py`, `Hub.rerun_failed_jobs`, re-run once in `wait_for_tests`, `Notifier.notify_flaky`, /machines drawer; tests in `tests/test_gn173_flaky_rerun.py`.
- 2026-12-07 (claude-code): GN-170: `chat_goal.start_goal` emits the start before the turn; `_wait_for_task` default 90 s; tests adjusted.
- 2026-12-07 (claude-code): GN-172: `baton/preflight.py`, `Runner._preflight`/`_check_cmd`, `_run_agent(prompt=)`; `.baton/preflight.json`; tests in `tests/test_gn172_preflight.py`.

### Done recently
- 2026-12-08: GN-165: a finished turn folds its tool rows under "Worked 4m 12s · 14 steps · 3 files +42 −7"; a failed step opens it; per-device "Steps" option ([docs](docs/agents-chat.md#folded-steps-gn-165-2026-12-08)).
- 2026-12-08: GN-163: Claude Code can ask questions with tappable options (one per option, "Something else…", multi-select, "1 of 3"); never answered by itself, in Needs attention and Telegram ([docs](docs/agents-chat.md#questions-with-options-gn-163-2026-12-08)).
- 2026-12-08: GN-169: "Investigate with an agent" under the caught errors on /machines opens New task for Baton with a read-only brief and the masked errors ([docs](docs/machines.md#investigate-with-an-agent-gn-169-2026-12-08)).
- 2026-12-08: GN-162: "Work on this PR" on each open PR of the project page starts a task from its head branch (Dependabot and hand-made PRs too); forks are skipped, the PR's branch is never changed or deleted ([docs](docs/task-details.md#work-on-this-pr-for-any-open-pr-gn-162-2026-12-08)).
- 2026-12-08: GN-161: New task shows each agent's quota left, reset and reading age (warning and "Use X instead" when used up); a quota failure offers "Run again at 14:00", a queued follow-up that waits without blocking the queue and survives a restart ([docs](docs/usage-limit.md)).
- 2026-12-08: GN-159: tap a patch line number to add a note (per task and commit, in this browser); "Ask the agent to fix these" opens a prefilled follow-up; "All / Code only" and a Code/Tests/Docs breakdown ([docs](docs/patch-view-phone.md#line-notes-code-only-and-breakdown-gn-159-2026-12-08)).
- 2026-12-08: GN-158: one Telegram line when a chat turn of 2+ minutes ends with no page open, a goal ends or the usage limit hits ("Chats" switch); "Mute this repo for 2 h / until tomorrow" ([docs](docs/chat-notifications.md)).
- 2026-12-08: GN-181: the local harness's approved `run_command` runs in a `--network=none` container with only the folder mounted; not ready refuses ([docs](docs/confirm-on-host.md#built-gn-181-2026-12-08)).
- 2026-12-08: GN-180: the mode chip has a third row, "On this computer" (never pre-selected, offered even when the container is not ready); work folders and saved host sessions show only it ([docs](docs/confirm-on-host.md#built-gn-180-2026-12-08)).
- 2026-12-08: GN-178: Confirm for Claude Code and Codex runs in the agent's container and still asks; "On this computer" (mode `host`) is explicit, and the only mode for work folders and host sessions ([docs](docs/confirm-on-host.md#built-gn-178-2026-12-08)).
- 2026-12-07: GN-175: every 30 min Baton syncs its own left-open PRs whose only conflicts are STATUS.md files; one Telegram line when a queued map run waits over 30 min on one ([docs](docs/merge-reliability.md#gn-175)).
- 2026-12-07: GN-176: a PR whose checks really fail gets one automatic fix round: a follow-up by the same agent from the PR's branch with the failing jobs' log tails; if it fails too, one Telegram line ([docs](docs/merge-reliability.md#gn-176)).

## Archived from STATUS.md on 2026-12-09 (baton status compact)

### Done recently
- 2026-12-09: GN-200: All permissions leaves Docker's open network too: same egress route and per-chat "Open web" switch as Confirm, off by default ([docs](docs/agent-guard.md#all-permissions-leaves-the-open-network-too-gn-200-2026-12-09)).
- 2026-12-09: GN-193: agent-guard baked into both sandbox images as root; Confirm's container reaches only its provider, GitHub and PyPI/npm, with a per-chat "Open web" switch, off by default ([docs](docs/agent-guard.md#inside-the-docker-sandboxes-gn-193-2026-12-09)).
- 2026-12-09: GN-194: Huo audits agent-guard every 10 min; refused pushes, blocked commands and unapproved new remotes alert on Telegram and `/machines`, never snoozable ([docs](docs/agent-guard.md#huo-watches-the-guard-gn-194-2026-12-09)).
- 2026-12-09: GN-189: snooze one machine alert kind for 1 h, 4 h or until 08:00 from Telegram or `/machines`; still recorded and shown, no message sent; new logins never ([docs](docs/machines.md#snooze-one-alert-for-a-while-gn-189-2026-12-09)).
- 2026-12-09: GN-190: a configured llama-server with a models.json `-m` file counts as known GPU use even if started by hand; the unusual-GPU alert names the GPU's processes (name, PID).
- 2026-12-08: GN-157: the chat list shows a "New reply" dot when the agent answered after this device last opened the chat (per device), and a "Mark unread" button in each row.
- 2026-12-08: GN-164: "Fork from here" starts a linked chat (Claude/Codex fork their session from the last answer, else as text); "Ask aside" is a read-only, throwaway fork in a sheet ([docs](docs/agents-chat.md#fork-from-here-and-ask-aside-gn-164-2026-12-08)).

### Log
- 2026-12-09 (claude-code): GN-197 live check in a Confirm chat (Claude Code, pilot-sandbox): example.com 403, PyPI 200, GitHub reached, `git remote add` refused by the baked hook; Open web on: example.com 200.
- 2026-12-09 (claude-code): GN-199: `_CONFIG_READS`, heredoc bodies and interpreters only blocked when a write targets a guard path (`_targets_protected`); tests in `tests/test_gn199_guard_false_positives.py`.
- 2026-12-09 (claude-code): GN-196: autouse `_host_git_config_hidden` in `tests/conftest.py` (empty `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_NOSYSTEM=1`); full suite passes on the PC with agent-guard installed.
- 2026-12-09 (claude-code): GN-193: `agent_guard.image_setup` + `image-setup` command, system allowlist in pre-push, both Dockerfiles; `confirm_hosts`, proxy `--forward`, Confirm route in `AgentChats.create` (`open_web`), switch and badge in `/chat`; tests in `tests/test_gn193_sandbox_guard.py`.
- 2026-12-09 (claude-code): GN-194: `guard_watch.py` (`GuardWatch`, minute tick, every 10 min), `AlertEngine.open_event`, `guard_*` alert kinds, /machines card, `BATON_GUARD_WATCH=0`; tests in `tests/test_gn194_guard_watch.py`.
- 2026-12-09 (claude-code): GN-190: `_runs_a_known_model` in `models.py`, `parse_gpu_apps`/`apps` in `machines.py`, process names in the `gpu_unusual` message; tests in `tests/test_gn190_external_model.py`.
- 2026-12-09 (claude-code): GN-189: `alert_snooze.py`, `alert_snoozes` table, `AlertEngine.snooze/unsnooze/active_snoozes`, `TelegramApprovals.snooze_buttons`, `/machines` snooze and Unmute; tests in `tests/test_gn189_alert_snooze.py`. Added GN-196.
- 2026-12-09 (claude-code): GN-188: `tests/test_gn188_prompt_link_browser.py` (opt-in, desktop and mobile).
- 2026-12-09 (claude-code): GN-192: PreToolUse hook (`check_command`, `hook_main`), `install_agents`, Claude deny rules, Codex `agent-guard.rules`, `baton guard install --agents`; tests in `tests/test_gn192_agent_hooks.py`.
- 2026-12-09 (claude-code): GN-191: `agent_guard.py`, `git_hooks/pre-push`, `baton guard install/audit/check-remote`; tests in `tests/test_gn191_agent_guard.py`.
- 2026-12-08 (claude-code): GN-168: `prompt_links.py`, `prompt` on `/chat`, `linked_prompt` in `agents-chat.js`/`chat.js`, "Ask in chat" in `notify.py` and `/share`; tests in `tests/test_gn168_prompt_links.py`.
- 2026-12-08 (claude-code): GN-164: `chat_fork.py`, `chat_handover.forked`, `fork_flags`/`read_only` in `chat_claude.py`, `thread/fork` in `chat_codex.py`, `/fork` and `/aside` routes; `attachFork`/`openAside` in `agents-chat.js`; tests in `tests/test_gn164_*.py`.
- 2026-12-08 (claude-code): GN-165: `createTurnFold` + `stepsMode` in `chat-common.js`, `finishTurn` on done and `foldSavedTurn` in `agents-chat.js`, `ts` on chat events, "Steps" in the ⋯ menu; tests in `tests/test_gn165_fold_turn.py`.
- 2026-12-08 (claude-code): GN-163: `chat_questions.py`, `ClaudeChat._ask`/`reply`, `POST /api/agents/{id}/question`, question card in `chat-common.js`, `kind` in `chat_approvals`, `Notifier.format_question`; AskUserQuestion on, stdio in Full mode; tests in `tests/test_gn163_ask_questions.py`.

## Archived from STATUS.md on 2026-12-10 (baton status compact)

### Log
- 2026-12-09 (claude-code): GN-206: `BATON_INBOX_AGENT=claude-code` runs `--permission-mode auto` (forced by `Task.untrusted` in `build_agent_cmd`), `BATON_INBOX_EFFORT`; agent and model on Telegram; tests in `tests/test_gn206_inbox_claude.py`. Added GN-207.
- 2026-12-09 (claude-code): GN-136 and GN-195 ticked: Marco did both on 2026-12-09 afternoon.
- 2026-12-09 (claude-code): GN-205 added: read-only API token for the Telegram assistant (its TG-02).
- 2026-12-09 (claude-code): GN-201: live check of GN-200 in All permissions chats (Claude Code, Sonnet), with and without Open web, plus the chip and badge in Chromium; table in docs/agent-guard.md. Added GN-204.
- 2026-12-09 (claude-code): GN-202 (hub MD-02): `task_inbox.py`, Allow / Deny buttons in `telegram_approvals.py`, `Task.untrusted` (never merged), `BATON_INBOX_*`; tests in `tests/test_gn202_task_inbox.py`. Added GN-203.
- 2026-12-09 (claude-code): GN-200: `WEB_SWITCH_MODES` in `agent_chat.py` (route for `full` too, OpenCode local model via `--forward`), `full-web` handover place, switch for All permissions in `agents-chat.js`; tests in `tests/test_gn200_full_egress.py`. Added GN-201.

### Done recently
- 2026-12-10: GN-208: an inbox issue's optional last line `— Muse` / `— dots` shows as "From: Muse" on Telegram and in the task; plain text, never trusted ([docs](docs/task-inbox.md#who-sent-it-the-signature-line-gn-208-2026-12-10)).
- 2026-12-10: GN-205: read-only API tokens (hash only) that may only GET `/api/projects`, `/api/quotas`, `/api/machines` and `/api/alerts`; created and revoked on /machines ([docs](docs/api-tokens.md)).
- 2026-12-09: GN-206: inbox tasks may run Claude Code (Opus) in its restricted `auto` mode, never full permissions; PR still never merged ([docs](docs/task-inbox.md#claude-code-in-restricted-mode-gn-206-2026-12-09)).
- 2026-12-09: GN-201: GN-200 checked live in All permissions chats (Claude Code, pilot-sandbox): example.com 403, PyPI 200, `git remote add` refused; Open web on: example.com 200 ([docs](docs/agent-guard.md#all-permissions-gn-201-2026-12-09)).
- 2026-12-09: GN-202 (hub MD-02): task inbox: labelled GitHub issues from Muse and dots start only after Allow on Telegram, with a limited agent and the PR left open ([docs](docs/task-inbox.md)).

## Archived from STATUS.md on 2026-12-11 (baton status compact)

### Done recently
- 2026-12-10: GN-207: Claude Code inbox tasks run in the Docker sandbox (copy of the worktree, GN-193 egress route, `auto` mode); Docker down = task fails, never on the PC; verified live ([docs](docs/task-inbox.md#in-the-docker-sandbox-gn-207-2026-12-10)).

### Log
- 2026-12-10 (claude-code): GN-203 ticked (inbox open, Deny tested, Allow untried); GN-208 added: show who sent an inbox issue.

## Archived from STATUS.md on 2026-12-12 (baton status compact)

### Done recently
- 2026-12-12: SQL history, focused overview reads, conditional refresh, attention overflow, approval countdown and keyboard/mobile search ([roadmap](docs/huo-roadmap.md)).
- 2026-12-11: Compact project list, readable attention rows, task filters and chat shortcuts ([design](docs/design.md)).
- 2026-12-10: GN-210: each project in `GET /api/projects` lists its `owner_actions` (titles only), and read-only tokens may GET `/api/needs` (key, link, title) ([docs](docs/api-tokens.md#get-apineeds-and-owner_actions-gn-210-2026-12-10)).
- 2026-12-10: GN-209: read-only tokens may also GET `/api/tasks` (running, queued with place, last 10 finished; allow-listed fields, no prompt, logs or paths); `— Telegram` inbox signature ([docs](docs/api-tokens.md#get-apitasks-gn-209-2026-12-10)).

### Log
- 2026-12-10 (claude-code): GN-209: `GET /api/tasks` (`tasks_overview` in `baton/routes/api.py`), added to `READ_ONLY_PATHS` and the Machines hint; `Telegram` in `SIGNERS`; tests in `tests/test_gn209_api_tasks.py`. Renumbered the GN-207 live check to GN-210.
- 2026-12-10 (claude-code): GN-207: `baton/inbox_sandbox.py`, `Runner._run_in_inbox_sandbox`, Telegram says "en el sandbox de Docker"; tests in `tests/test_gn207_inbox_sandbox.py`; live run on Marco's PC. Added GN-210 (Marco; first numbered GN-209).
- 2026-12-10 (claude-code): GN-208: `sender()` and `SIGNERS` in `baton/task_inbox.py`, `From:` in the Telegram question and task details; tests in `tests/test_gn208_inbox_sender.py`.
- 2026-12-10 (claude-code): GN-205: `baton/api_tokens.py`, `api_tokens` table, Bearer check in `require_auth`, Read-only API tokens card on /machines; tests in `tests/test_gn205_api_tokens.py`.

## Archived from STATUS.md on 2026-12-13 (baton status compact)

### Log
- 2026-12-13 (claude-code): LE-14. `learn_part.html`, `learn_reading.py` (notes, positions), add-term, stop with go=next; Playwright 320 to 1280. Marco's course: 15 parts fit, read-only.
- 2026-12-13 (claude-code): LE-12. Paper and Night tokens and fonts, Learn's own shell, new home, study time per day, contrast tests. Marco's course: 36 pages at 320/380/1280 in both modes, no overflow or contrast miss, read-only.
- 2026-12-13 (claude): Learn redesign approved by Marco from mockups: docs/learn-redesign.md, tasks LE-12 to LE-15, DS-01 and DS-02. No code.
- 2026-12-13 (claude-code): CI fix for LE-09: the browser tests tick the "reference" option's radio, not the label's centre, where the term's button sat on Linux at 1280 px.
- 2026-12-13 (claude-code): LE-09. `learn_review.py`, `learn_reviews` and `learn_review_log` tables, `/learn/review` (questions, then term cards), count on `/learn`, `AppContext.learn_clock`, his time zone; Playwright 380/1280. Marco's course: 132 questions, 73 terms, read-only.
- 2026-12-13 (claude-code): LE-08. `learn_correct.py`, `learn_submissions` table, answer forms, Claude Code `--tools ""` corrector (prompt on stdin, nonce-fenced data), waiting/resend, polling, "Ask about this part". Marco's course: 4 rubrics, read-only.
- 2026-12-13 (claude-code): LE-05. `learn_widgets.py`, widget route, `<iframe sandbox="allow-scripts">` with `?theme=`, one message shape clamped, Playwright sandbox/CSP/message tests. Marco's 10 widgets: no errors at 380 px, read-only.
- 2026-12-13 (claude-code): LE-04. `learn_progress.py`, 3 tables in `db.py`, graded checks (JSON + no-script form), mark read/done, quiz with score and misses, soft gates, `/learn/progress.json`, Playwright 380/1280. Marco's course: 82 checks and 3 quizzes, read-only.
- 2026-12-13 (claude-code): LE-03. `[[id]]` popover/bottom sheet (`static/learn.js`), `[[kind:id]]` links, `/learn/library/...` lists and entries, topic resources include cited entries, reserved subject names. Checked on Marco's course read-only.
- 2026-12-13 (claude-code): LE-02. `/learn` pages, `learn_render.PartRenderer` with seams for LE-03/04/05/07, nav entry, rubric URL test, Playwright 380/1280. All 32 pages of Marco's course render.
- 2026-12-13 (claude-code): LE-01. `baton/learning.py`, `baton learn check`, `docs/learning-example/`, BATON_LEARNING_DIR; open points decided in docs/learning.md. Marco's course passes.
- 2026-12-13 (claude-code): GN-212. Browser proxy leaves live streams pending, 180 s limit per test, CI `browser` job with Chromium ([testing.md](docs/testing.md#browser-tests-that-hung-the-self-update-gn-212-2026-12-13)).
- 2026-12-13 (claude): Learn section designed with Marco: format and security rules in docs/learning.md, tasks LE-01 to LE-09. No code yet.
- 2026-12-12 (codex): WS-08 and WS-09. Compare saved task evidence with Git and CI when available. Diagnostics remain advisory. See tests/test_oversight.py.
- 2026-12-12 (codex): WS-07. Added read-only evidence and quota projections. No agent dispatch or changes to permissions. See tests/test_evidence.py.
- 2026-12-12 (codex): WS-04 through WS-06, including Spanish mobile checks. See [workspace guide](docs/huo-roadmap.md) and tests/test_workspace_daily.py. No changes to permission modes or owner-only work.
- 2026-12-12 (codex): WS-01 to WS-03. See [measurements and remaining work](docs/huo-roadmap.md) and scripts/benchmark_workspace.py. GN-204 and owner checks remain open.
- 2026-12-11 (codex): Updated the Huo workspace and added project disclosure keyboard and live reorder tests. Pending owner review.
- 2026-12-10 (claude-code): GN-210: `owner_actions` in `Status.to_dict`, `/api/needs` in `READ_ONLY_PATHS` and the Machines hint; tests in `tests/test_gn210_api_needs.py`. Renumbered the GN-207 live check to GN-211.

### Done recently
- 2026-12-13: Learn shows seen and demonstrated: one rule in `learn_mastery.py`, rings with both arcs, the subject page with its path of topics ([notes](docs/learn-redesign.md#built-le-13-2026-12-13)).
- 2026-12-13: Learn reading mode on phone and PC: read line, term sheet, the stop, three columns, "Aa" sizes, focus mode, notes, position ([notes](docs/learn-redesign.md#built-le-14-2026-12-13)).
- 2026-12-13: Learn is its own place in Paper and Night: own header and sections, Lora/Poppins/IBM Plex Mono served by Huo, new home with continue card, review, study time and subject rings ([notes](docs/learn-redesign.md#built-le-12-2026-12-13)).
- 2026-12-13: Learn: review queue in Leitner boxes (1, 3, 7, 16, 35 days) for missed questions and their terms, `/learn/review` with term cards, count on `/learn` ([notes](docs/learning.md#review-queue-le-09-2026-12-13)).
- 2026-12-13: Learn: answers to reading checks and exercises corrected by Claude Code with no tools, saved per attempt; "Ask about this part" opens the chat with the part attached ([notes](docs/learning.md#how-an-answer-is-corrected-le-08-2026-12-13)).
- 2026-12-13: Learn: widgets in sandboxed frames, served only from their topic folder with a CSP that blocks every request ([notes](docs/learning.md#built-le-05-2026-12-13)).
- 2026-12-13: Learn: checks graded on the server, the topic quiz one question at a time, progress in SQLite, "Continue", JSON export ([notes](docs/learning.md#built-le-04-2026-12-13)).
- 2026-12-13: Learn: glossary popovers (only the page's terms are sent) and library pages with filters and "Cited in" ([notes](docs/learning.md#built-le-03-2026-12-13)).
- 2026-12-13: Learn pages: overview, subject, topic, parts one at a time with a stop, callouts, phone first ([notes](docs/learning.md#built-le-02-2026-12-13)).
- 2026-12-13: Self-update unblocked: the hanging browser test fixed, a time limit per test, browser tests in CI (GN-212).
- 2026-12-13: Learn section: course loader, `baton learn check` and an example course ([format](docs/learning.md#built-le-01-2026-12-13)).
- 2026-12-12: Task timelines, scope checks, weekly trends and an on-demand execution health page ([guide](docs/huo-roadmap.md)).
- 2026-12-12: Permission-aware agent comparisons and chronological validation in Ranking and New task ([guide](docs/huo-roadmap.md)).
- 2026-12-12: Shared change events, activity, focus, optional alert sync, chat review, drafts and queue preview ([guide](docs/huo-roadmap.md)).

## Archived from STATUS.md on 2026-12-14 (baton status compact)

### Done recently
- 2026-12-13: Learn runs `python run` blocks in a Docker container with no network; the page names a block, never sends code ([notes](docs/learning.md#runnable-python-blocks-le-07-2026-12-13)).
- 2026-12-13: Learn quick search with Ctrl+K (search button on a phone) over topics, parts, terms and papers, and short notices for "saved" and "added to review" ([notes](docs/learn-redesign.md#built-le-15-2026-12-13)).
- 2026-12-13: Paper and Night on every page of Huo: one token file, Poppins and Lora, sentence-case labels, states apart in lightness, Auto/Paper/Night everywhere ([notes](docs/design.md#paper-and-night-on-every-page-ds-02-2026-12-13)).

### Log
- 2026-12-13 (claude-code): LE-15. `learn_search.py`, `/learn/search.json` (ETag), `learn-search.js` (hands off to Huo's Ctrl+K search), `LearnNotice`; Playwright 320/380/1280 both modes. Marco's course: 77 KB index, ~1 ms per key, read-only.
- 2026-12-13 (claude-code): DS-02. Every page in Paper and Night (class on `<html>`, tokens, fonts, radii), states by lightness, accent-text on tints, mode Auto/Paper/Night; offline page and manifest read the token file; Playwright 320/380/1280 both modes. Marco's course: 22 pages fit, read-only.
- 2026-12-13 (claude-code): LE-13. `learn_mastery.py` (the rule, `COUNT_PLANNED_TOPICS`), rings with the seen arc, subject page and path, outline numbers; Playwright 320 to 1280. Marco's course: home, 6 subjects, 3 parts fit, read-only.

## Archived log · 2026-12-15

- 2026-12-13 (claude-code): LE-06 ticked (option A); LE-07: `learn_run.py`, Run and build routes, `baton learn build-runner`, fake-sandbox tests. Pyodide wasm32 and NumPy's default integer checked; his course read-only (54 blocks).
- 2026-12-14 (claude-code): GN-226. `usage_limits.py` (one place for the patterns; the old one missed Claude's "5-hour" line), `quota_hold.py`, `Task.limit_stop`, hold in `Runner.dispatch`, resume in the minute tick, retry and Resume now routes, Tasks notice, one Telegram line; 40 tests.
- 2026-12-14 (claude-code): LE-18. `learn_order.py` (HMAC order, salt in `meta`), the page sends places and the server maps them to YAML indices; `shuffle` key, warnings in `baton learn check`, positional explanations shown with the option text. His course: 36 warnings, read-only.
- 2026-12-13 (claude): GN-226 added at Marco's request after a usage limit burned the whole queue. No code.
- 2026-12-13 (claude-code): LE-07 CI fix (Windows): `requirements-run.txt` is read with line endings normalised, so a CRLF checkout keeps the same sha; regression test.

## Archived milestones · 2026-12-15

- 2026-12-14: An agent that hits its usage limit holds only its own queue until the reset (from its message, else Quotas); the cut run is "stopped by quota", keeps its worktree and has a one-click retry ([notes](task-queue.md#usage-limit-hold-gn-226)).
- 2026-12-14: Learn shows the options of checks and topic tests shuffled, in a stable order per install; answers are still stored by YAML index ([notes](learning.md#shuffled-options-le-18-2026-12-14)).

## Archived from STATUS.md on 2026-12-16 (baton status compact)

### Log
- 2026-12-15 (chatgpt): TC-04 and TC-08 added approved recovery and incremental live transcripts ([details](docs/team-roadmap.md#session-recovery)). Pinned Town Hall #46.
- 2026-12-15 (chatgpt): TC-03 and TC-05 added partial result warnings, approved moderator retries and durable terminal events. Pinned Town Hall DV-02/03 ([notes](docs/team-roadmap.md#session-recovery)).
- 2026-12-15 (chatgpt): TC-01 and TC-02 cover older objectives and overlapping updates. Pinned Town Hall DV-01. TC-01 to TC-30 added. Moved task details to docs/task-notes.md ([plan](docs/team-roadmap.md)).
- 2026-12-14 (claude-code): GN-228. `subagents.py` (one place; Claude Code from stream-json, TODOs for Codex and Gemini), Claude task runs print stream-json read as text by `format_claude_log`, `Task.subagents`, two notices at most, threshold setting, task page line; GN-227 ticked.

## Archived from STATUS.md on 2026-12-20 (baton status compact)
- 2026-12-20: Huo's STATUS.md merge removes a finished entry whole even when its lines repeat elsewhere; a merged map the strict parser refuses is repaired (an orphan copied from a removed entry) or left open naming the line, with nothing pushed ([docs](docs/agents-plan.md#ao-24)).

### Log
- 2026-12-20 (claude-code): AO-09: `baton/places.py` (`Pool`, `full`, `parse`, `load`, `save`), `Runner.dispatch` skips a full pool, `queue_info` `pool`, `POST /machines/places`, table on Machines; `tests/test_ao09_places.py`.
- 2026-12-20 (claude-code): AO-07: `baton/task_plan.py` (`plan_cmd`, prompts, `extract`, `outside`, `Desk`, `view`), `tasks.plan_first`/`plan`, `Runner._run_plan_first`/`plan_decide`, `POST /tasks/{id}/plan`, Telegram `p:` buttons, reviewer note; `tests/test_ao07_plan_first.py`.
- 2026-12-20 (claude-code): AO-24: `status_merge._delete` removes entries whole by ID, `_cut`, `guard_map`, `MapMergeError`; `sync_with_base` stops before pushing; `tests/test_status_merge.py` `test_ao24_*`.
- 2026-12-20 (claude): AO-26, AO-12 enter the map.
- 2026-12-20 (claude-code): AO-06: `baton/delivery.py` (`first_checks`, `claims_green`, `history`, `table`), `TaskStore.delivery_history`, `/ranking/delivery`, link on Ranking; `tests/test_ao06_delivery.py`.
- 2026-12-20 (claude): AO-24 enter the map.
- 2026-12-20 (claude-code): AO-05: `baton/run_record.py` (`claude_stats`, `gemini_stats`, `Tally`, `quota_delta`, `build`, `write`, `line`, `by_agent`), `task_runs` table, runner tally, task page line, Ranking "What tasks cost"; `tests/test_ao05_run_record.py`.
- 2026-12-20 (claude-code): AO-02: `baton/agent_session.py` (`find`, `refused`, `parent_id`, `can_resume`, `instruction`), `tasks.agent_session`/`resumed_from`, `agents.build_resume_cmd`/`build_resume_prompt`, resume and fallback in `Runner._run_agent`; `tests/test_ao02_resume.py`.
- 2026-12-20 (claude): AO-09, AO-08, AO-11, AO-10 enter the map.
- 2026-12-20 (claude-code): AO-04: `baton/task_questions.py` (`ask`, `parse`, `Desk`, `answer`), `baton ask`, `tasks.questions`, Needs you, "Questions" on the task page, `POST /tasks/{id}/questions/{qid}`, Telegram option buttons; `tests/test_ao04_questions.py`.
- 2026-12-20 (claude-code): AO-03: `baton/outbox.py` (`session`, `Follower`, `write`, `clean_text`), `baton say`, `tasks.reports`, progress line and "Decisions" on the task page; `tests/test_ao03_outbox.py`.
- 2026-12-20 (claude-code): AO-01: `baton/retry_notes.py` (`notes_text`, `block`, `previous_notes`), `_build_scoped_prompt(..., reviewer_notes)`, `PolicyExecutionBridge.review_verdicts`/`_notes_for`, `host_attempts.reviewer_notes`; `tests/test_ao01_retry_notes.py`.
- 2026-12-20 (claude): AO-02, AO-07, AO-05, AO-06 enter the map.
- 2026-12-20 (claude-code): TL-22: `baton/commit_text.py` (`commit_message`, `pr_body`, `size_line`, `strip_local_paths`), `failed_links` in `Hub.pull_state`, `GET /tasks/{id}/failed-logs`, `static/failed-logs.js`; `tests/test_tl22_commit_text.py`.
- 2026-12-20 (claude-code): TL-21: `baton/live_changes.py` (`LiveChanges`, `read`, `parse`), `changes` in `/api/tasks/{id}/events`, `#task-changes` in `task.html`; `tests/test_tl21_live_changes.py`.
- 2026-12-20 (claude): agents and orchestrator plan (five readers); first AO tasks in the map.
- 2026-12-20 (claude-code): TL-20: `ContextState.note_cache`/`cache_answered`/`cache_state`, cache on Claude's `done` and in `chat_threads.cache`, `baton/chat_quota.py`, `GET /api/chat-quota`, two composer chips; `tests/test_tl20_cold_cache.py`.
- 2026-12-20 (claude-code): TL-19: `thread_id` in chat/approval notices, `Notifier.chat_link`/`open_chat_row`/`permission_settled`, `TelegramApprovals.sent`/`settle` (`editMessageText`), `AgentChats(on_permission_done=…)`; `tests/test_tl19_telegram_close.py`.
- 2026-12-20 (claude-code): TL-18: `baton/secret_scrub.py` (`scrub`), called once in `Notifier.send_sync` over title, body and Telegram HTML; `tests/test_secret_scrub.py`.
- 2026-12-20 (claude-code): TL-17: `Template.only_if`/`weekly_cap`, `RecurringTasks.run_now`, table `recurring_runs`, `fold_no_changes`, `TaskChecks.run_in_folder`, `POST /tasks/recurring/{id}/run`; `tests/test_tl17_recurring_conditions.py`.
- 2026-12-20 (claude-code): TL-16: `baton/recurring.py` (`RecurringTasks`, table `recurring_templates`, `Task.recurring`), "recurring tasks" minute step, `/tasks/recurring` (`routes/recurring.py`, `recurring.html`); `tests/test_tl16_recurring.py`.
- 2026-12-20 (claude): TL-21 and TL-22 join the second T3 Code batch.
- 2026-12-20 (claude-code): TL-15: `baton/task_checks.py` (`TaskChecks`, `task-checks/<id>.json`), `POST /tasks/{id}/checks`, "Your checks" in `task.html`; `tests/test_tl15_task_checks.py`.
- 2026-12-20 (claude-code): TL-14: `NotificationPreferences.approval_minutes`, `set_permission_timeout` on `AgentChats` and `LocalHarnessManager`, "Valid until" in `format_permission`/`format_question`; `tests/test_tl14_approval_time.py`.
- 2026-12-20 (claude-code): TL-13: `baton/restart_continue.py` (after `recover()` in `web.py`), `submit_batch(start=False)`, cancel step in `Runner.cancel`, `next_step.continued_as`, `/machines/restart-continue`, `notify_interrupted(…, continued)`; `tests/test_tl13_restart_continue.py`.
- 2026-12-20 (claude-code): TL-12: `notify.js` stack and visible-time timer, `BatonNotify.undo`, `"error"` kinds fixed to `"bad"`, `unseen` workspace mark, `static/ago.js` with `when_age`; `tests/test_tl12_toasts.py`, `tests/test_tl12_toasts_browser.py`.
- 2026-12-20 (claude-code): TL-11: `createScroller().sent()` with a spacer (`.chat-anchor-room`), `bindCharCount`, `createAttachments().addText` (paste over 8,000), `data-keep-top` in the ⋯ menu; fake Claude `long`; `tests/test_tl11_read_from_top_browser.py`.
- 2026-12-20 (claude): second T3 Code batch, TL-11 to TL-20.
- 2026-12-20 (claude-code): TL-10: `SelfUpdate.smoke()` (`SMOKE_SCRIPT`), `restart(boot_check=…)`, `start_watchdog` and `baton watchdog` (`baton/watchdog.py`, stdlib only; `stale_git_pins` moved there); `tests/test_tl10_boot_check.py`.
- 2026-12-20 (claude-code): TL-09: `Runner._resumable`/`_resume_pr` (threads started by `dispatch()`), `_merge_published` shared with `_run`, `INTERRUPTED_PARENT_WAIT` in the chain rule, `submit_batch` moves dependents to the continuation; `tests/test_tl09_resume_after_restart.py`.
- 2026-12-20 (claude-code): GN-229: `LeftOpenWatch.settle_pulls`, `Hub.pr_settle_state`, `pr_closed` column with `TaskStore.unsettled_pulls`/`settle_pull`; closed PRs leave the badge, Projects, the PR filter and the left-open sync; `tests/test_gn229_settle_pulls.py`.
- 2026-12-20 (claude-code): TL-06: `v3` session tokens carry the first sign-in; `renew_session_token` in the auth middleware (not after a route set the cookie); login hint; `tests/test_tl06_sliding_sign_in.py`.
- 2026-12-20 (claude-code): TL-07: `static/stream.js` `BatonStream`, `baton/sse.py` `PING` in the chat, task, map, orchestration and Town Hall streams; six scripts moved; `tests/test_tl07_stream.py`.
- 2026-12-20 (claude-code): TL-05: `github.through_blips` in `wait_for_tests` and `map_guard._land`, `github_rate.RateGuard` fed by `Hub` reads, `open_pulls` keeps the last good list; `tests/test_tl05_github_blips.py`.
- 2026-12-20 (claude-code): TL-08: `workspace-jump.js` gets actions (`data-palette`, `HuoTheme`, `HuoNeeds`), `>` for actions only, `rank()` by match kind then recency, bold letters, words in `i18n.py` (`jump_*`); `tests/test_tl08_palette.py`.
- 2026-12-20 (claude-code): TL-03: build id `<commit7>-<css_v>` in `X-Huo-Build` and `<meta name="huo-build">`; `live.js` shows "New version · Reload", reload-once guard per build; `review-loader.js` says "Reload to update".
- 2026-12-20 (claude-code): TL-04: one `<dialog>` rule with `@starting-style`, phone sheets under 640 px, Later fades, More slides; text-wrap, scrollbar colour, tabular figures, forced-colours focus ([docs](docs/design.md#overlays-that-move-tl-04-2026-12-20)).
- 2026-12-20 (claude-code): TL-02: chat Markdown nests lists, keeps `<ol start>`, links bare https URLs; code blocks get Wrap and fold past 25 lines ([plan](docs/t3code-review-4.md#tl-02)).
- 2026-12-20 (claude-code): TL-01: error page for browsers (`error_pages.py`, `error.html`), `forms.js` for `data-async` forms, toast width fixed on phones.
- 2026-12-20 (claude): Fourth study of T3 Code: 11 tasks in the map, the rest in [the plan](docs/t3code-review-4.md).
- 2026-12-18 (antigravity): Learn library priority tiers (`high`/`medium`/`low`), Highlights (`/learn/library`) landing view, folded Reference & archive (`<details>`) auto-opening on filter/search, blurbs and direct web links ([docs](docs/learning.md#built-le-03-2026-12-13)).
- 2026-12-16 (codex): Chat owns its viewport, with a foldable history column and a centred start screen.
- 2026-12-16 (claude): Form tokens survive restarts (a self-update made open pages' saves fail with 403, silently in the chat); the plan's Clear button restores the plan and says so when the save fails.
- 2026-12-16 (claude): Local chat plan fixed (sent to the model each turn, `update_plan` with `[]` clears it, Clear button); tools cut off by Stop saved as failed; replace_messages keeps each message's time; local AI folder with full access and an internet switch.
- 2026-12-16 (antigravity): Full-app performance pass across Learn, SQLite/tasks, quotas/usage, machines/chat, GitHub hub, middleware, and SSE startup ([benchmarks](docs/performance.md#full-app-performance-pass-2026-12-16)).
- 2026-12-15 (chatgpt): TC-10/11/12 added Team navigation, a three-step composer and opt-in provider suggestions ([details](docs/team-roadmap.md#team-composer)).

### Done recently
- 2026-12-20: Send now without cutting the turn (Claude chats): the message joins the running turn (`priority: "next"`), a shell command still running after 3 s goes to the background, an older Claude Code or a refusal falls back to the interrupt ([docs](docs/agents-plan.md#ao-11)).
- 2026-12-20: An agent asks for a worker: a `worker-request` block draws an Approve / Change / Deny card (chat, Needs you, Telegram) with Huo's suggestion and its real permissions; Stop and Delete offer to cancel the workers ([docs](docs/agents-plan.md#ao-08)).
- 2026-12-20: Places per agent or model: a table on Machines (agent, optional model pattern, places); a task whose pool is full waits ("Waiting: 1 of 1 places for gpt-6.2-astra taken") and others go ahead ([docs](docs/agents-plan.md#ao-09)).
- 2026-12-20: "Plan first" (Claude Code, Codex): a read-only plan waits on the task page and Telegram (Approve, Change, Cancel); after Approve the same session runs with the usual permissions; the reviewer and the page compare the work with the plan ([docs](docs/agents-plan.md#ao-07)).
- 2026-12-20: Ranking has "Who delivers working code": per agent and model, merged without a fix round, green first time, reviews that fixed or blocked, said green but was red; each with count and interval ([docs](docs/agents-plan.md#ao-06)).
- 2026-12-20: Each local task's cost is written once when it ends (`task_runs`): its page says "12m · 41 tool calls · about 4 % of the 5-hour window" and Ranking has a table per agent and model; unknown stays unknown ([docs](docs/agents-plan.md#ao-05)).
- 2026-12-20: A same-agent follow-up (open PR branch, CI fix round, Continue from the branch) resumes the Claude Code or Codex session with only the new instruction; a refused resume runs the whole prompt; the page says "Resumed session" ([docs](docs/agents-plan.md#ao-02)).
- 2026-12-20: A running task's agent asks with `baton ask "…" --option A --default A --wait 8m`; the question shows in Needs you, on the task page and on Telegram (one button per option), five a task, and the answer is only text for that task ([docs](docs/agents-plan.md#ao-04)).
- 2026-12-20: A running task's agent reports with `baton say progress|decision|milestone`; Huo reads its outbox as hostile input and the task page shows the progress line and "Decisions" ([docs](docs/agents-plan.md#ao-03)).
- 2026-12-20: A retried orchestration attempt gets the last reviewer's notes (summary, findings, masked end of failed checks, 2,000 characters) in one fenced untrusted block; its row says "Retried with the reviewer's notes" ([docs](docs/agents-plan.md#ao-01)).
- 2026-12-20: Commits and PRs carry the agent's Summary, Changes (and Checks in the PR) plus "Code +80 −10 · Tests +120", without local paths; the prompt folds under `<details>`. Failed checks link to their job and "Show the end of the log" loads it on demand ([docs](docs/t3code-review-4.md#tl-22)).
- 2026-12-20: A running task's page shows "4 files · +60 −9 so far" and a folding file list, read from its own worktree at most every 15 s and only while the page is in front ([docs](docs/live-changes.md)).
- 2026-12-20: Chat: "May be cold · 240k tokens · Compact first / Keep" beside Send once Claude's prompt cache has expired (also for a closed chat), and "9 % left · resets 14:00" beside the model ([docs](docs/chat-cold-cache.md)).
- 2026-12-20: Telegram notices link the exact chat ("Open chat" button with a public https address); an approval's message closes: "Answered on the page, 14:03", "Allowed once, 14:03" ([docs](docs/telegram-approvals.md#the-message-closes-itself-tl-19-2026-12-20)).
- 2026-12-20: Every Telegram and webhook notice passes `secret_scrub.scrub`: GitHub, Anthropic/OpenAI, AWS, Slack and Tailscale keys, JWTs, PEM keys, `Authorization` values and `NAME=value` secrets become `[hidden]` ([docs](docs/secret-scrub.md)).
- 2026-12-20: Tasks › Recurring: "Only if" one of his named checks (a fail is one history line, no task), "Most per week" (default 7), Run now; no-change runs fold into one row on Tasks ([docs](docs/recurring-tasks.md#part-2-conditions-run-now-and-the-weekly-cap-tl-17-2026-12-20)).
- 2026-12-20: Tasks › Recurring: templates he writes (task fields, weekdays, time in his zone, on/off) queue one normal task per slot; a slot missed by over 10 minutes or with its last run still going is skipped ([docs](docs/recurring-tasks.md)).
- 2026-12-20: A task with an open PR and its worktree has a button per check of his `named-checks.json`: Docker sandbox when ready, else this computer (the page says which); exit code and output tail kept ([docs](docs/named-checks.md#from-the-task-page-tl-15-2026-12-20)).
- 2026-12-20: Chat approvals and questions wait 10 minutes, 1 hour or 4 hours (his choice in the notification settings on Machines); the Telegram message says "Valid until HH:MM" ([docs](docs/t3code-review-4.md#tl-14)).
- 2026-12-20: A task a restart cut mid-run is continued from its branch by itself (switch on Machines, on by default; at most twice in 30 minutes; never inbox, policy, work-folder, cancelled or quota-held runs); one Telegram line says what went on ([docs](docs/t3code-review-4.md#tl-13)).
- 2026-12-20: Toasts count only visible time, pause under the pointer and stack up to three; Later, Dismiss and Mark all seen have Undo; the task tab says "Running" or "Your turn"; "5m ago" keeps up ([docs](docs/t3code-review-4.md#tl-12)).
- 2026-12-20: The owner's message goes to the top on send and the answer is read from its start (⋯ "Keep my message at the top"); a paste over 8,000 characters becomes a `pasted-N.txt` document; a counter from 90 % of 20,000 ([docs](docs/t3code-review-4.md#tl-11)).
- 2026-12-20: Boot check after a self-update: a smoke step builds the new app first; `baton watchdog` rolls back, restarts and sends one Telegram line if the new commit never answers ([docs](docs/self-update.md#boot-check-and-rollback-after-the-restart-tl-10-2026-12-20)).
- 2026-12-20: After a restart, a task waiting on its open PR goes on with checks, review and merge (no agent); an interrupted parent's chain waits for "Continue from the branch" instead of being cancelled ([docs](docs/auto-merge.md#after-a-restart-finish-the-work-tl-09-2026-12-20)).
- 2026-12-20: Needs you counts only pull requests still open: every minute up to 5 unsettled PRs are read; merged sets `merged`, closed sets `pr_closed`, neither counts or is read again ([docs](docs/auto-merge.md#pull-requests-that-settle-by-themselves-gn-229-2026-12-20)).
- 2026-12-20: Sliding sign-in: a used cookie with under 15 days left gets a fresh one (same generation and first sign-in), so a session lasts 30 days without use, 180 at most ([docs](docs/security.md#sliding-sign-in-tl-06-2026-12-20)).
- 2026-12-20: One stream helper: every page stream goes through `BatonStream` (last id, back-off, 40 s silence watchdog on `event: ping`); a chat page hidden 20 s stops counting as watching ([docs](docs/live-updates.md#one-stream-helper-tl-07-2026-12-20)).
- 2026-12-20: GitHub reads survive a blip: the checks poll retries a 502 or timeout (15, 30, 60 s), a rate limit is never cached and shows "GitHub paused until HH:MM", background reads keep a 10 % reserve ([docs](docs/auto-merge.md#github-reads-that-survive-a-blip-tl-05-2026-12-20)).
- 2026-12-20: Ctrl+K also acts: controls marked `data-palette` (Merge now, Retry, Cancel) are rows that press the real button, plus New task, Paper/Night, Mark all seen; `>` lists actions; ranked matches in bold ([docs](docs/design.md#the-ctrlk-palette-as-the-action-layer-tl-08-2026-12-20)).
- 2026-12-20: A page left open across a self-update now says "New version · Reload" (never reloads over typed text); every answer carries `X-Huo-Build` ([docs](docs/live-updates.md#new-version-reload-tl-03-2026-12-20)).
- 2026-12-20: Overlays move: every dialog fades and scales in (and out), on a phone it is a sheet from the bottom; the Later menu fades, the More sheet slides up; still under reduced motion ([docs](docs/design.md#overlays-that-move-tl-04-2026-12-20)).
- 2026-12-20: Chat Markdown keeps up: nested lists, list numbers that survive a code block, bare https links, and code blocks with Wrap and a fold past 25 lines ([plan](docs/t3code-review-4.md#tl-02)).
- 2026-12-20: A refused action stays in Huo: browsers get an error page with Back and Reload, and Merge now, Retry, Resume and Cancel post with fetch and show a toast ([docs](docs/live-updates.md#forms-that-stay-tl-01-2026-12-20)).
- 2026-12-18: Learn library priority tiers (`high`/`medium`/`low`) and Highlights (`/learn/library`) view: priority cards on top, folded Reference & archive (`<details>`) that auto-opens on filter/search, blurbs and direct web links ([docs](docs/learning.md#built-le-03-2026-12-13)).
- 2026-12-16: Local AI folder (`BATON_LOCAL_AI_FOLDER`): in the local chat, writes and commands there need no answer; "Internet in commands" per conversation. The local chat's plan goes back to the model each turn and can be cleared.
- 2026-12-16: Full-app performance pass across Learn, SQLite/tasks, quotas/usage, machines/chat, GitHub hub, middleware, and SSE startup ([benchmarks](docs/performance.md#full-app-performance-pass-2026-12-16)).

## Archived from STATUS.md on 2026-12-21 (baton status compact)

### Done recently
- 2026-12-21: HX-21: commit, push, pull and PR from the panel, with the message written if he leaves it empty ([docs](docs/workbench.md#the-git-button-hx-21)).
- 2026-12-21: HX-22: go back to before a message, with the files the agent changed if he wants ([docs](docs/workbench.md#going-back-hx-22)).
- 2026-12-21: HX-20: a side panel in the chat with the folder's changes and files, as T3 Code has ([docs](docs/workbench.md)).
- 2026-12-21: HX-16: long chats open in under half the time ([measures](docs/huo-2-handoff.md#hx-16--long-chats)).
- 2026-12-21: [Huo 2.0](docs/huo-2.md) starts with a quieter chat composer and optional prompt ideas.
- 2026-12-21: A goal ends on a check: a goal may name one of his named checks; a pass ends it as met, `GOAL-DONE` without one as "Claimed, not verified"; the same output twice or no file changed in two turns stop it ([docs](docs/agents-plan.md#ao-13)).
- 2026-12-21: An agent that keeps being refused is stopped: 3 refusals of one rule in a row or 10 in all stop the run, the worktree stays; Continue (once) or Cancel on Telegram and the page ([docs](docs/agents-plan.md#ao-14)).
- 2026-12-21: The lead may amend the plan: a failed task gets one read-only lead turn; Town Hall installs or refuses its revision; page line and one Telegram line ([docs](docs/agents-plan.md#ao-12)).
- 2026-12-20: Huo makes the map fit: a `STATUS.md` the task left over the limits is compacted in the worktree and committed with it, also after his own merge of main; a map that cannot fit gets one line on the task's page ([docs](docs/agents-plan.md#ao-26)).
- 2026-12-20: Shift left in Huo: a chip asks for it; SHIFT-LEFT lines become cards, a global rule is written only on Apply; a log on /notes flags repeats ([docs](docs/shift-left.md)).
- 2026-12-20: What it was allowed, and what it did: the task stores its run's permissions; agent-guard's hook journals one scrubbed line per allowed call; the task page sums it ([docs](docs/agents-plan.md#ao-10)).

### Log
- 2026-12-21 (claude-code): HX-16: diff ends, `content-visibility`, list signature, no redraw on reasoning; ideas of #346.
- 2026-12-21 (claude-code): HX-15: `sayWhere` in `agents-chat.js`; shorter queue help, "Trabajo" in the Spanish menu.
- 2026-12-21 (claude-code): HX-12: `chat_approvals.needs_items`, one badge per place, `HuoNeeds.viewing`; the "Later" menu fix of #343.
- 2026-12-21 (claude-code): HX-13: `.has-thread`, `also` in a composer chip, `answerAction`.
- 2026-12-21 (claude-code): a chat deleted just before leaving the page came back; the service worker now takes page loads only, and the next chat page finishes a dropped delete.
- 2026-12-21 (claude-code): HX-10, 11 and 14 in one change: one actions menu per row, `pinned_at`/`archived_at`, `total`/`archived` in the list API.
- 2026-12-21 (claude-code): HX-09b: `chat_reviewed.py`, `/api/chat-threads/{id}/handoff`, stamp and request id on Continue in, the Handoff view; a mode change before the first message keeps its handoff; plan of what is left.
- 2026-12-21 (codex): merged #434 and #435. HX-09 review draft, clipboard checks and idle test fix.
- 2026-12-21 (codex): HX-03, project history, T3 attribution, handoff and follow-ups.
- 2026-12-21 (codex): HX-02, shared space navigation and draft return tests. Keep machine places separate and scope task report assertions to main.
- 2026-12-21 (codex): HX-01, [roadmap](docs/huo-2.md), chat disclosures and browser checks.
- 2026-12-21 (claude-code): shift left of the "no emoji" rule: `tests/test_ui_no_emoji.py`, three emoji on /machines and /tasks/new replaced by the `warn` icon or a label; UI rules in `AGENTS.md`.
- 2026-12-21 (claude-code): AO-13: `baton/goal_check.py`, `chat_goal` `CHECK_NOW` and `_goal_judge`, queue runs the check between turns, `goal_check` on `/prompt`, goal popover and card, `goal_claimed` Telegram line; `tests/test_ao13_goal_check.py`.
- 2026-12-21 (claude-code): AO-14: `baton/guard_stop.py`, `Runner._run_agent` stop and wait, `guard_decide`, `Notifier.notify_guard_stop`, Telegram `g:` buttons, `/tasks/{id}/guard`, `BATON_GUARD_STOP_*`; `tests/test_ao14_guard_stop.py`.
- 2026-12-21 (claude-code): AO-12: `baton/plan_amendment.py`, `HoldingCoordinator`, `OrchestrationService._amend`, `Notifier.notify_plan_amendment`; `tests/test_ao12_plan_amendment.py`.
- 2026-12-20 (claude-code): AO-26: `baton/map_fit.py`, `Runner._fit_maps` before the commit, `sync_with_base` compacts after merging main (also a clean merge); `tests/test_ao26_map_fit.py`.
- 2026-12-20 (claude-code): SL-01: `shift_left.py`, `routes/shift_left.py`, `shift-left.js`, chat chip, /notes list, `Runner._note_shift_left`; `tests/test_sl_*.py`.
- 2026-12-20 (claude-code): AO-10: `baton/run_trail.py`, `tasks.allowed`, `agent_guard.journal_call` (`BATON_JOURNAL`), matcher + `Read`, `Runner._note_allowed`; `tests/test_ao10_run_trail.py`.
- 2026-12-20 (claude): AO-14, AO-13 enter the map.
- 2026-12-20 (claude-code): AO-11: `ClaudeChat.steer` (`priority: "next"`, `background_tasks` probe and move, `_steering` keeps the turn open until the echo), `--replay-user-messages`, Stop withdraws with `cancel_async_message`; fake Claude as 2.1.330; `tests/test_ao11_send_now_claude.py`.
- 2026-12-20 (claude-code): AO-08: `baton/worker_requests.py`, `worker_requests` table, `routes/workers.py` (`decide`, `answered`, `hand_back`, `cancel_workers`), Telegram `w:` buttons, Needs you items, chat card; `tests/test_ao08_worker_requests*.py`.

## Archived from STATUS.md on 2026-12-22 (baton status compact)

### Done recently
- 2026-12-22: HX-91: the list has Done (by itself when its pull request ends), groups, order by hand, several projects, another project for one, his moments to put off, and says when the PC is loaded
- 2026-12-22: LE-26: Readings in Learn: he gives a paper or a post, an agent explains it with quotes checked against its text, and it stays in the log
- 2026-12-22: HX-89: a pull request is read before there is one, texts follow his rules and the repository's template, a push can be stopped, and many changes have a tree, a search and only code
- 2026-12-22: HX-80: Workflows: a chain of steps (agent, saved command, question to him, condition, wait) that survives a restart, asks him, and begins by hand, at a time, when called or from a new issue or pull request
- 2026-12-22: HX-79: a message or a task can go by itself at several times a day, every so often, once ("Send later") or when a program of yours calls its address
- 2026-12-22: HX-68: projects are added, cloned, created and put on GitHub (private by default) from the page; each has its own agent, model, permissions, copy, icon and pin, and can follow GitHub
- 2026-12-22: HX-88: Links of an answer with their menu, a part of it commented in his message, its Markdown, and each message says whether it is being sent or waits to be read
- 2026-12-22: HX-87: OpenCode no longer runs the plugins and MCP servers that a folder brings; it still gets its AGENTS.md
- 2026-12-22: HX-84: `/capture` puts a picture of a window, or of the whole screen, of the computer he is at in the message
- 2026-12-22: HX-78: Claude Code, Codex or a script on this computer can list, read, start, answer, wait for and stop conversations, off until he turns it on ([docs](docs/outside-agents.md))
- 2026-12-22: HX-79: a message or a task can go by itself at several times a day, every so often, once ("Send later") or when a program of yours calls its address
- 2026-12-22: HX-68: projects are added, cloned, created and put on GitHub (private by default) from the page; each has its own agent, model, permissions, copy, icon and pin, and can follow GitHub
- 2026-12-22: HX-69: MCP servers are written once in Settings, with their agents and projects, a try-out and a way to bring in the ones an agent has; every new conversation gets them, and they ask as always
- 2026-12-22: HX-64: A microphone beside Send and in New task: what he says is written where he was writing, by this computer, with a model downloaded once from Settings.
- 2026-12-22: HX-85: Pictures, files and words shared from another app of the phone or the PC open in the message of a new conversation, and go to another one or to a task.
- 2026-12-22: HX-77: Settings → Access and security: each signed-in device with its name and last use, signed out by itself; a QR code to add a phone without the key; and the address the others use, asked to Tailscale.
- 2026-12-22: HX-68: projects are added, cloned, created and put on GitHub (private by default) from the page; each has its own agent, model, permissions, copy, icon and pin, and can follow GitHub
- 2026-12-22: HX-78: Claude Code, Codex or a script on this computer can list, read, start, answer, wait for and stop conversations, off until he turns it on ([docs](docs/outside-agents.md))
- 2026-12-22: LE-24: a helper on each part in Learn: it explains with the text at hand, gives hints for what is pending, and shows the sentence it leans on
- 2026-12-22: LE-19 and LE-23: a message a day when today's session in Learn is waiting; what he learned comes back after 90 and 180 days
- 2026-12-22: LE-20: Learn starts with today's session: five questions in about five minutes, with an end, "I don't know", and where to read each answer
- 2026-12-22: HX-81: Settings → Keyboard shortcuts: press one and then the new keys; new ones for pinning, archiving, renaming, effort, tabs and the first nine; F6 between areas; Enter can start a line.
- 2026-12-22: HX-82: A message sent with no connection goes by itself when it is back, and never twice; a conversation is archived or pinned with a swipe; the screen can stay on while an agent works; a short vibration when it ends or needs him
- 2026-12-22: HX-83: Read aloud has a bar (pause, speed, voice), colours the word it is at and goes on from a pressed one; /clear starts a new session in the same chat; an answer is saved as a file; a table goes as a picture or for a chat
- 2026-12-22: HX-70: he points at a part of a page of the PC and says it in his message; its console, sizes and errors that explain themselves; Claude Code can use it if he lets it
- 2026-12-22: HX-63: charts and mock-ups drawn inside an answer, in a frame with no network; formulas drawn in chat and Learn
- 2026-12-22: LE-19 and LE-23: a message a day when today's session in Learn is waiting; what he learned comes back after 90 and 180 days
- 2026-12-22: LE-20: Learn starts with today's session: five questions in about five minutes, with an end, "I don't know", and where to read each answer
- 2026-12-22: HX-74: each agent says its version and updates with a press, and its models are chosen, starred or added by hand
- 2026-12-22: HX-65: list, switch, create and delete branches from the chat and the panel, start a copy from any of them, read the commits, see what each turn changed and compare with another branch or commit
- 2026-12-22: HX-74: each agent says its version and updates with a press, and its models are chosen, starred or added by hand
- 2026-12-22: HX-77: Settings → Access and security: each signed-in device with its name and last use, signed out by itself; a QR code to add a phone without the key; and the address the others use, asked to Tailscale.
- 2026-12-22: HX-81: Settings → Keyboard shortcuts: press one and then the new keys; new ones for pinning, archiving, renaming, effort, tabs and the first nine; F6 between areas; Enter can start a line.
- 2026-12-22: HX-75: One page for every setting (/settings), with a search box and Ctrl+K: language at once, sizes, widths and letters of each device, the disk by parts, the log, the programs, 24-hour charts and what the last updates brought.
- 2026-12-22: HX-65: list, switch, create and delete branches from the chat and the panel, start a copy from any of them, read the commits, see what each turn changed and compare with another branch or commit
- 2026-12-22: HX-74: each agent says its version and updates with a press, and its models are chosen, starred or added by hand
- 2026-12-22: HX-60: messages kept for later on every device; what he writes goes into the turn or waits, as he chooses; send and start another; a suggested one; a word before a key goes
- 2026-12-22: HX-67: a chat follows a pull request and says when its checks end or somebody writes, with a button to ask for the fix; and one opens in a copy of its own, a fork's too
- 2026-12-22: HX-66: pull requests and issues of every repository, on a page and in the chat's panel: diffs, checks, comments, reviews and merging with the method he picks
- 2026-12-22: HX-71: the terminal: several together, find, clear, names, text size, a question before pasting several lines, and which shell opens
- 2026-12-22: HX-76: a chat cut by an update or a power cut goes on by itself; Huo no longer restarts under a chat at work
- 2026-12-22: LE-20: Learn starts with today's session: five questions in about five minutes, with an end, "I don't know", and where to read each answer
- 2026-12-22: HX-74: each agent says its version and updates with a press, and its models are chosen, starred or added by hand
- 2026-12-22: HX-76: a chat cut by an update or a power cut goes on by itself; Huo no longer restarts under a chat at work
- 2026-12-22: HX-74: each agent says its version and updates with a press, and its models are chosen, starred or added by hand
- 2026-12-22: HX-60: messages kept for later on every device; what he writes goes into the turn or waits, as he chooses; send and start another; a suggested one; a word before a key goes
- 2026-12-22: HX-74: each agent says its version and updates with a press, and its models are chosen, starred or added by hand
- 2026-12-22: HX-60: messages kept for later on every device; what he writes goes into the turn or waits, as he chooses; send and start another; a suggested one; a word before a key goes
- 2026-12-22: HX-59: Huo itself tells him, also closed: encrypted for each device; a sound, the count on the icon; the PC stays awake for chats
- 2026-12-22: HX-62: each conversation asks everything (as before), everything but editing, or only what the agent's own reviewer doubts; a card can allow a command or a program for that conversation, with a way back; pictures and files in an answer to a question
- 2026-12-22: HX-86: pictures and files attached to a chat in Confirm or All permissions reach the agent; before, it was given a path of this computer that its container does not have
- 2026-12-22: HX-71: the terminal: several together, find, clear, names, text size, a question before pasting several lines, and which shell opens
- 2026-12-22: HX-72: search the text of a project's files from the chat: case, whole word, expressions, where to look, and open or quote a line
- 2026-12-22: HX-59: Huo itself tells him, also closed: encrypted for each device; a sound, the count on the icon; the PC stays awake for chats
- 2026-12-22: HX-73: /quotas says what each agent and model spent in 24 h, 7, 30, 90 days or everything kept, with a chart, what the API would charge and what the cache saved; the history stays after the CLIs delete their logs
- 2026-12-22: HX-58: the list: put off until a time, several at once, states with words, projects that stay first, a glance, the last ones with Alt, its width
- 2026-12-22: HX-61: what each subagent of Claude or Codex says and does is apart from the conversation, with a strip, a panel tab and Stop
- 2026-12-22: HX-60: messages kept for later on every device; what he writes goes into the turn or waits, as he chooses; send and start another; a suggested one; a word before a key goes
- 2026-12-22: HX-58: the list: put off until a time, several at once, states with words, projects that stay first, a glance, the last ones with Alt, its width
- 2026-12-22: HX-57: a small model names each new conversation, and again when he asks
- 2026-12-22: HX-56: the side panel shows Markdown, pages, tables, PDF, notebooks and Office words, and edits a file
- 2026-12-22: HX-55: a file named in an answer or in the terminal opens in the panel at its line
- 2026-12-22: HX-54: pictures and files stay with their message, open in a viewer and can be marked
- 2026-12-22: HX-53: `@` brings another conversation or folder, `#` a pull request, and files can be dropped on the chat
- 2026-12-22: GN-238: a form sent twice from a phone makes one task, one debate or one objective
- 2026-12-22: LE-16: the continue card of Learn says the section he was in
- 2026-12-22: HX-52: recurring tasks as rows with a switch, and their form written as a new task
- 2026-12-22: TC-14: the debate's forms and page say how long it can really take, with its synthesis
- 2026-12-22: TC-17: search the debates and the objectives, and see which tasks came out of a debate
- 2026-12-22: HX-51: a project's page without a box around it, with the map at full width
- 2026-12-22: GN-237: CI also runs the 217 rendered checks of the pages, which nobody was running
- 2026-12-22: HX-50: a new task is written as a message in the chat, and each agent has its logo
- 2026-12-22: HX-49: a task's page without a box around it, with one main button and its long parts in rows
- 2026-12-22: HX-48: Machines in rows by groups, with switches that save when you press them
- 2026-12-22: HX-47: in Tasks, each one in two lines, and a queued one says when it starts in words
- 2026-12-22: GN-235: Huo tells you when something new in a repository would make git run a program, and you remove it or keep it
- 2026-12-22: GN-236: Huo runs no hook written in a repository's config (new in git 2.54), and a large file (Git LFS) comes back when you go back
- 2026-12-22: HX-46: on a PC, a mark at the edge of a long chat for each message you sent, to jump to it
- 2026-12-22: HX-45: in the chat, select to quote or ask aside, type anywhere, ↑ for what you sent before, and read aloud
- 2026-12-22: HX-44: a project command (npm install...) can run by itself in each new copy of the repository
- 2026-12-22: HX-43: on a phone the queue takes half the room, and only a high or low priority is written
- 2026-12-22: HX-42: the diagrams that agents write (Mermaid) are drawn in the chat and in debates
- 2026-12-22: HX-41: the chat's ⋯ menu in groups with icons, and notices that no longer cover the message box
- 2026-12-22: HX-40: on the PC, the chat's folder or a file opens in VS Code (or Cursor, Zed...) with one press or Ctrl+O
- 2026-12-22: HX-39: a conversation can work in its own copy of the repository, on its own branch, so two agents do not step on each other
- 2026-12-22: HX-38: his commands for each project (its server, its tests), run in a terminal with one press
- 2026-12-22: HX-37: the chat from the keyboard (Ctrl+/ shows the keys), and a darker page behind dialogs at night
- 2026-12-22: HX-36: a search also looks at what was said in every chat and opens at the place; Ctrl+F finds in the open one
- 2026-12-22: TC-13: a debate reads as a conversation, with Markdown, who is thinking, a filter by speaker and a brief view
- 2026-12-22: GN-214: another site can no longer show Huo in a frame
- 2026-12-22: AO-15: the same task to two or three agents, a judge that did not run and does not know whose each is, and one press merges the one he picks
- 2026-12-22: HX-35: a chat opens at its very end ([docs](docs/huo-2-handoff.md#hx-35--a-chat-opens-at-its-end)).
- 2026-12-22: HX-08 done: Quotas says when each window runs out at this pace ([docs](docs/huo-2-handoff.md#hx-08--other-spaces-and-performance)).
- 2026-12-22: HX-08, third piece: a saved chat is read without its agent, and the pages measured: quick, and silent while hidden ([docs](docs/huo-2-handoff.md#hx-08--other-spaces-and-performance)).
- 2026-12-22: HX-08, second piece: Quotas, and a chat or task that failed, say if the provider has a problem of its own ([docs](docs/huo-2-handoff.md#hx-08--other-spaces-and-performance)).
- 2026-12-22: HX-08, first piece: tasks that look like the same one, on the map and while he writes a new one ([docs](docs/huo-2-handoff.md#hx-08--other-spaces-and-performance)).
- 2026-12-22: HX-07: the replay of a run, what stands out with the events it rests on, and another agent's opinion on request ([docs](docs/huo-2-handoff.md#hx-07--supervision)).
- 2026-12-22: HX-06: the Context tab (what Huo adds to a chat, with profiles) and two answers compared without names ([docs](docs/huo-2-handoff.md#hx-06--context-and-comparison)).
- 2026-12-22: HX-05: saved teams, what a mandate could take before approving it, and a reviewed handoff when a quota runs out ([docs](docs/huo-2-handoff.md#hx-05--team-controls)).
- 2026-12-22: HX-33: the other pages have the chat's quiet frame ([docs](docs/design.md#one-quiet-frame-two-sets-of-colours-hx-30-2026-12-22)).
- 2026-12-22: HX-04: the Work tab, a timeline of a chat's work with each task's plan, changes, checks and log ([docs](docs/huo-2-handoff.md#hx-04--one-conversation-through-delivery)).
- 2026-12-22: HX-04, first piece: a chat's tasks, debates and objectives are linked to it, both ways ([docs](docs/huo-2-handoff.md#hx-04--one-conversation-through-delivery)).
- 2026-12-22: HX-30: the chat's new frame, with black and white as a second set of colours ([docs](docs/design.md#one-quiet-frame-two-sets-of-colours-hx-30-2026-12-22)).
- 2026-12-22: HX-32: long and growing answers draw only what changed ([docs](docs/huo-2-handoff.md#hx-32--drawing-only-what-is-needed)).
- 2026-12-22: HX-31: Claude Code's answers appear while they are written ([docs](docs/huo-2-handoff.md)).
- 2026-12-21: HX-24: a page of the PC (a dev server) seen and used from the phone, in the panel ([docs](docs/workbench.md#a-page-of-the-pc-hx-24)).
- 2026-12-21: HX-25: "/" for commands and skills and "@" for files in the message box ([docs](docs/workbench.md#-and--in-the-message-hx-25)).
- 2026-12-21: HX-23: terminals of the PC in the chat, also from the phone; they need the access key ([docs](docs/workbench.md#the-terminal-hx-23)).

### Log
- 2026-12-22 (claude-code): HX-89: git_actions.py (Stop), commit_writer.py, pulls.py, static/workbench-diff.js, settings Git and GitHub; tests/test_hx89_git.py, tests/test_hx89_pages.py
- 2026-12-22 (claude-code): HX-79: recurring.py, recurring_when.py, hooks.py, routes/recurring.py, routes/recurring_chat.py, routes/hooks.py, recurring.html, recurring.js, chat-later.js; tests/test_hx79_scheduled.py
- 2026-12-22 (claude-code): HX-68: baton/projects.py, project_sources.py, routes/chat_projects.py, static/projects.js; docs/chat-projects.md
- 2026-12-22 (claude-code): HX-77: HX-77: signed-in devices one by one, a QR code to add a phone, and the address they use.
- 2026-12-22 (claude-code): HX-81: HX-81: shortcuts that can be changed, new keys, F6 between areas, Enter can start a line.
- 2026-12-22 (claude-code): HX-75: HX-75: one settings page with search; language at once; sizes and widths of each device; log, programs, disk and charts.
- 2026-12-22 (claude-code): HX-80: flows.py, flow_runs.py, routes/flow_steps.py, routes/flows.py, the page and its editor, kind flow and timing opened in Scheduled, docs/workflows.md, tests/test_hx80_flows.py
- 2026-12-22 (claude-code): HX-88: `static/chat-answers.js`; `chat_queue.py`, `chat-common.js`, `agents-chat.js`; `tests/test_hx88_answers.py`
- 2026-12-22 (claude-code): HX-87: `agents.OPENCODE_ENV`, `chat_given.folder_piece`; `tests/test_hx87_opencode_folder.py`
- 2026-12-22 (claude-code): HX-84: `static/capture.js`, `composer-menu.js`; `tests/test_hx84_capture.py`
- 2026-12-22 (claude-code): HX-81: HX-81: shortcuts that can be changed, new keys, F6 between areas, Enter can start a line.
- 2026-12-22 (claude-code): HX-75: HX-75: one settings page with search; language at once; sizes and widths of each device; log, programs, disk and charts.
- 2026-12-22 (claude-code): HX-65: `branches.py`, `static/branches.js`, `workbench-history.js`; `/api/workbench/branches`, `/commits`, `/turns`
- 2026-12-22 (claude-code): HX-69: baton/mcp_servers.py, mcp_try.py, mcp_read.py, mcp_start.py, routes/mcp.py, static/mcp-servers.js; docs/mcp-servers.md
- 2026-12-22 (claude-code): HX-64: HX-64: voice.py, routes/voice.py, static/voice.js, voice-models.js, docs/dictation.md; a section Dictation in Settings
- 2026-12-22 (claude-code): HX-85: HX-85: pwa.py (the worker takes the share), static/chat-shared.js, POST /api/shared-words, docs/offline-and-share.md; a prompt link is no longer lost
- 2026-12-22 (claude-code): HX-75: HX-75: one settings page with search; language at once; sizes and widths of each device; log, programs, disk and charts.
- 2026-12-22 (claude-code): HX-65: `branches.py`, `static/branches.js`, `workbench-history.js`; `/api/workbench/branches`, `/commits`, `/turns`
- 2026-12-22 (claude-code): HX-74: agent_updates.py, agent_prefs.py, routes/agent_tools.py, agent-tools.js; the chat's list of models tells of a new version
- 2026-12-22 (claude-code): HX-78: `baton thread`, `baton mcp`, `outside.py`, `routes/outside.py`, tokens with a scope of their own, limits and the section in Settings
- 2026-12-22 (claude-code): HX-82: chat-outbox.js, chat-swipe.js, phone.js, routes/once.py, docs/on-the-phone.md
- 2026-12-22 (claude-code): HX-83: chat_fresh.py, chat-read.js, chat-fresh.js, chat-save.js, docs/reading-aloud.md; Gemini and OpenCode remember a conversation that is taken up again
- 2026-12-22 (claude-code): HX-60: `chat_stash.py`, `composer-more.js`, `queue_steer`, `Namer.suggest`, `prompt_links.hidden_marks`
- 2026-12-22 (claude-code): HX-70: baton/web_view.py, web_log.py, web_agent.py, static/web-inside.js, static/workbench-web*.js
- 2026-12-22 (claude-code): HX-63: `chat_visuals.py`, `maths.py`, `static/visuals.js`, `static/frame.js`, `static/maths.js`, KaTeX 0.19.1, `docs/visuals.md`
- 2026-12-22 (claude-code): HX-65: `branches.py`, `static/branches.js`, `workbench-history.js`; `/api/workbench/branches`, `/commits`, `/turns`
- 2026-12-22 (claude-code): HX-74: agent_updates.py, agent_prefs.py, routes/agent_tools.py, agent-tools.js; the chat's list of models tells of a new version
- 2026-12-22 (claude-code): LE-24: `learn_help.py`, `learn-help.js`, table `learn_help`, `BATON_LEARN_HELP_MODEL` and `_EFFORT`, optional `reader` in `course.yml`
- 2026-12-22 (claude-code): tests: since #514 a PC that may not make links skipped every test, before each self-update too; now only those about links (`_skipping_symlink`)
- 2026-12-22 (claude-code): LE-19, LE-23: `learn_reminder.py`, `learn` and `learn_at` in the notification preferences, `INTERVALS` up to 180 days
- 2026-12-22 (claude-code): LE-20: `learn_session.py`, `routes/learn_session.py`, table `learn_sessions`, column `learn_answers.session`; tasks LE-21 to LE-23
- 2026-12-22 (claude-code): HX-60: `chat_stash.py`, `composer-more.js`, `queue_steer`, `Namer.suggest`, `prompt_links.hidden_marks`
- 2026-12-22 (claude-code): HX-78: `baton thread`, `baton mcp`, `outside.py`, `routes/outside.py`, tokens with a scope of their own, limits and the section in Settings
- 2026-12-22 (claude-code): HX-82: chat-outbox.js, chat-swipe.js, phone.js, routes/once.py, docs/on-the-phone.md
- 2026-12-22 (claude-code): HX-83: chat_fresh.py, chat-read.js, chat-fresh.js, chat-save.js, docs/reading-aloud.md; Gemini and OpenCode remember a conversation that is taken up again
- 2026-12-22 (claude-code): HX-70: baton/web_view.py, web_log.py, web_agent.py, static/web-inside.js, static/workbench-web*.js
- 2026-12-22 (claude-code): HX-63: `chat_visuals.py`, `maths.py`, `static/visuals.js`, `static/frame.js`, `static/maths.js`, KaTeX 0.19.1, `docs/visuals.md`
- 2026-12-22 (claude-code): HX-65: `branches.py`, `static/branches.js`, `workbench-history.js`; `/api/workbench/branches`, `/commits`, `/turns`
- 2026-12-22 (claude-code): HX-59: `web_push.py`, `routes/push.py`, `static/notices.js`, `docs/own-notices.md`; new package `cryptography`
- 2026-12-22 (claude-code): HX-58: `chat-common.js`, `menu.js`, new `chat-recent.js`, `snoozed_until` in `chat_history.py`
- 2026-12-22 (claude-code): HX-77: HX-77: signed-in devices one by one, a QR code to add a phone, and the address they use.
- 2026-12-22 (claude-code): HX-81: HX-81: shortcuts that can be changed, new keys, F6 between areas, Enter can start a line.
- 2026-12-22 (claude-code): HX-75: HX-75: one settings page with search; language at once; sizes and widths of each device; log, programs, disk and charts.
- 2026-12-22 (claude-code): HX-57: `chat_titles.py`, `own_settings.py`, the `chats` topic of the shared stream
- 2026-12-22 (claude-code): HX-67: baton/pull_watch.py, routes/pull_watch.py, static/chat-pulls.js, table pull_watches; chat_copies.py takes a pull request
- 2026-12-22 (claude-code): HX-66: baton/pulls.py, routes/pulls.py, static/pulls.js, a tab of the chat's panel; docs/pull-requests.md
- 2026-12-22 (claude-code): HX-71: workbench-screen.js, workbench-terminal.js, terminals.py, one stream for all, addon-search 0.16.0
- 2026-12-22 (claude-code): HX-72: text_search.py, text_grep.py, GET /api/workbench/find, workbench-find.js, Ctrl+Shift+F
- 2026-12-22 (claude-code): HX-76: chat_kept.py keeps what each chat is in the middle of; chat_revive.py opens one again; settings to go on after a limit and to compact.
- 2026-12-22 (claude-code): HX-56: `file_views.py`, `workbench-views.js`, `frame.js`
- 2026-12-22 (claude-code): HX-62: What each conversation asks him (HX-62)
- 2026-12-22 (claude-code): HX-86: Attached files reach an agent in its container (HX-86)
- 2026-12-22 (claude-code): HX-73: usage.py, usage_history.py, usage_prices.py, usage_page.py, _usage.html, usage.js; docs/usage.md
- 2026-12-22 (claude-code): HX-61: Subagents each apart in the chat (HX-61)
- 2026-12-22 (claude-code): HX-55: `chat-files.js`, `menu.js`, `Names.said`
- 2026-12-22 (claude-code): HX-54: `chat_files.py`, `viewer.js`; [all of T3 Code](docs/t3code-parity.md) as a list of pieces
- 2026-12-22 (claude-code): HX-53: `chat_mentions.py`, menus `@` and `#`, drop and paste in `chat-common.js`
- 2026-12-22 (claude-code): GN-238: `routes/once.py`, table `sent_forms`
- 2026-12-22 (claude-code): LE-16: `ContinueCard.section`
- 2026-12-22 (claude-code): HX-52: `recurring.html`, `.rt-switch`
- 2026-12-22 (claude-code): TC-14: `total_seconds`, `[data-th-limits]`
- 2026-12-22 (claude-code): TC-17: `/townhall/history`, `team_history.py`, table `debate_tasks`
- 2026-12-22 (claude-code): HX-51: `.project-detail` in `pages-frame.css`
- 2026-12-22 (claude-code): GN-237: `ci.yml` (`BATON_VISUAL_SMOKE`), six tests brought up to the page
- 2026-12-22 (claude-code): HX-50: `task_new.html`, `.task-compose` in `pages-frame.css`
- 2026-12-22 (claude-code): HX-49: `task.html` (`.task-top`), `pages-frame.css`
- 2026-12-22 (claude-code): HX-48: `machines.html`, `.set-row` in `machines.css`
- 2026-12-22 (claude-code): HX-47: `pages-frame.css` (`#tasks-live`), `next_step.soon`
- 2026-12-22 (claude-code): GN-234 and GN-235: reading a folder where a confined agent works no longer runs what it wrote in the git config, and what is new there is shown, alerted and stops new tasks until he answers; HX-39 to HX-46 merged with the corrections of an independent review
- 2026-12-22 (claude-code): GN-236: `workbench.EVENTS`, `checkpoints._keep`, `planted()`
- 2026-12-22 (claude-code): HX-46: `static/chat-marks.js`
- 2026-12-22 (claude-code): HX-45: `static/chat-hands.js`
- 2026-12-22 (claude-code): HX-44: `project_commands.on_copy`, `routes/copies.py`
- 2026-12-22 (claude-code): HX-43: `style.css` (`.queue-moves`), `task.html`
- 2026-12-22 (claude-code): HX-42: `static/diagram.js`, `/diagram-frame`, Mermaid 13.0.0
- 2026-12-22 (claude-code): HX-41: menu markup in `chat.html`, styles in `chat-frame.css`
- 2026-12-22 (claude-code): HX-40: `same_computer.py`, `static/chat-editor.js`
- 2026-12-22 (claude-code): HX-39: `chat_copies.py`, `static/chat-copy.js`; #471: a cold browser has a minute to answer
- 2026-12-22 (claude-code): HX-38: `project_commands.py`, `static/chat-run.js`
- 2026-12-22 (claude-code): HX-37: `static/chat-keys.js`, `--scrim`
- 2026-12-22 (claude-code): HX-36: `ChatHistory._said`, `static/chat-find.js`
- 2026-12-22 (claude-code): TC-13: `static/debate.js`, `static/answer.css` shared with the chat
- 2026-12-22 (claude-code): GN-214: `frame-ancestors 'self'` and `X-Frame-Options` on every page; a Learn widget keeps its own policy
- 2026-12-22 (claude-code): AO-15: `baton/race.py`, `routes/race.py`, table `races`; merges stay his
- 2026-12-22 (claude-code): HX-35: `createScroller` keeps the end while late cards arrive.
- 2026-12-22 (claude-code): HX-08 done: `evidence.ahead`. Huo 2.0 has no open task but the live check (HX-34, Marco).
- 2026-12-22 (claude-code): HX-08: `chat-saved.js`, timings with 500 chats and 3,000 tasks, `test_hx08_hidden_pages.py`.
- 2026-12-22 (claude-code): HX-08: `provider_status.py`, `/api/providers/status`.
- 2026-12-22 (claude-code): HX-08: `similar.py`, `/api/similar-tasks`, `tasks_apart`.
- 2026-12-22 (claude-code): HX-07: `replay.py`, the Replay tab and the task page section, `run_opinions`. Next: HX-08.
- 2026-12-22 (claude-code): HX-06 done: `chat_compare.py`, one question to two read-only sessions, names after the choice. Next: HX-07.
- 2026-12-22 (claude-code): HX-06: `chat_given.py`, the Context tab, profiles in Notes. Next: two answers compared without names.
- 2026-12-22 (claude-code): HX-05: `teams.py`, `saved_teams`, `/preview` on the mandate form, `limit_review`.
- 2026-12-22 (claude-code): HX-33: `pages-frame.css`, the last sheet of every page but the chat and Learn.
- 2026-12-22 (claude-code): HX-04: `routes/work.py`, `workbench-work.js`, `fileCard` shared; read-only by design.
- 2026-12-22 (claude-code): HX-04: `chat_work.py`, `chat_links`, `/work`, the three forms from a chat, `#work-<id>`.
- 2026-12-22 (claude-code): HX-30: Marco chose the look; `chat-frame.css`, Inter, Lucide's icons, `code-colour.js`, `thread-card.js`.
- 2026-12-22 (claude-code): HX-32: `drawMd`, steps filled when seen, old answers in free time, a costly `:has()` out.
- 2026-12-22 (claude-code): HX-31: `claude_live.py`; a finished turn's notice has the whole last answer.
- 2026-12-21 (claude-code): HX-24: `web_view.py` drives Edge through pipes, its routes and `workbench-web.js`. HX-20 to HX-25 done.
- 2026-12-21 (claude-code): HX-25: `chat_commands.py`, `composer-menu.js`; two tests with tight waits no longer fail on a slow computer.
- 2026-12-21 (claude-code): HX-23: `terminals.py`, its routes and page, xterm.js 6.0.0 and pywinpty.
- 2026-12-21 (claude-code): HX-21: `git_actions.py`, `commit_writer.py`, `workbench-git.js`; the small-model runner takes other instructions.
- 2026-12-21 (claude-code): HX-22: `checkpoints.py`, table `chat_turns`, `rewind` routes, "Latest turn" in Changes.
- 2026-12-21 (claude-code): HX-20: `workbench.py`, its routes and page. Closed #343, #345 and #346 with Marco's OK; he wants the chat as close to T3 Code as it can be.

## Archived from STATUS.md on 2026-12-23 (baton status compact)

### Done recently
- 2026-12-23: LE-29: the helper beside a reading, and an explanation is only about the document ([how](docs/learning.md#readings-le-26-2026-12-22))
- 2026-12-23: LE-28: Readings in two columns: the box and what is ready to read, and what he has read beside it, quiet ([how](docs/learning.md#readings-le-26-2026-12-22))
- 2026-12-23: HX-122: a helper also wakes when a pull request is merged, the main branch fails or a task ends ([how](docs/helpers.md))
- 2026-12-23: HX-121: a helper has its skills, written by him or copied from his; the cards of the chat bring them ([how](docs/helpers.md))
- 2026-12-23: HX-120: he asks for helpers in the chat and creates the ones he likes from their cards ([how](docs/helpers.md))
- 2026-12-23: HX-119: the web view always deletes the data of the visit, also after Huo was ended at once ([what was left](docs/workbench.md))
- 2026-12-23: HX-118: a late answer no longer wipes what he writes in another chat, nor brings back a sent message ([how](docs/agents-chat.md))
- 2026-12-23: LE-11: a check of a part may name its glossary terms, and a miss brings them to the review ([format](docs/learning.md))
- 2026-12-23: HX-117: an old process of Huo that does not end no longer spoils an update ([what happened](docs/self-update.md))
- 2026-12-23: HX-116: a notice when a helper that looked by itself proposes something new ([when](docs/helpers.md))
- 2026-12-23: HX-114: once a month the tests run with the clock 40 days ahead; none expires, as was thought ([why](docs/testing.md))
- 2026-12-23: HX-115: each helper has a picture of its own, twelve animals drawn for Huo ([how](docs/helpers.md#its-picture-hx-115))
- 2026-12-23: HX-113: one frame for every page: the same bar at the top, one width, one filled button, no box inside a box ([rules](docs/design.md))
- 2026-12-23: HX-112: the helpers with the layout of Orca: how each stands in the side list, and its home beside its conversation ([how](docs/helpers.md#how-it-looks-hx-112))
- 2026-12-23: HX-111: six helpers to begin from, each with its job written; choosing one saves nothing ([how](docs/helpers.md#six-to-begin-from-hx-111))
- 2026-12-23: HX-110: a helper looks around without changing anything and proposes; he starts or dismisses ([how](docs/helpers.md#what-it-proposes-hx-110))
- 2026-12-23: HX-109: a helper works by itself, at his times or when a pull request or an issue is opened ([how](docs/helpers.md#by-itself-hx-109))
- 2026-12-23: HX-108: helpers, agents with a job, a memory and their conversations by how they stand ([how](docs/helpers.md))
- 2026-12-23: HX-107: writing in a chat costs the page a fifth, an answer less than half, and Huo at rest 3 s every ten minutes, not a minute ([numbers](docs/performance.md))
- 2026-12-23: HX-106: the logo Marco chose, a flame that talks, in the page, the phone and the two apps, all from one drawing ([design](docs/design.md))
- 2026-12-23: HX-105: a conversation in a window of its own has the drawn bar too; pictures are copied and saved from the desktop app ([apps](docs/apps.md))
- 2026-12-23: HX-104: in the list Working, Waiting and Done with their time; the usage in lines, by model or day, with the mark of an even spend ([list](docs/chat-list.md), [usage](docs/usage.md))
- 2026-12-23: HX-103: the pages once they have data (Ranking on a phone, objectives), and 139 checks that could not fail ([how](docs/testing.md))
- 2026-12-23: HX-102: no page waits for the agents after a start (8 s to under 1, [why](docs/performance.md)); Settings says where the apps are; a look at every page
- 2026-12-23: HX-100: no test starts a program of his PC ([why](docs/testing.md)); Ctrl+C in a terminal, "Send now" at the start of an answer, a drawing that hangs
- 2026-12-23: HX-97: Huo for Android ([its README](apps/android/README.md)): notices with nothing open, "share to Huo", the QR code and its own updates
- 2026-12-23: HX-96: Huo for Windows ([its README](apps/desktop/README.md)): a window of its own, notices with no browser, the system tray and its own updates
- 2026-12-23: HX-94: the comparison with T3 Code is closed: pictures and whole outputs in the steps, letters and order in the side panel, what an update stops
- 2026-12-23: HX-98: a chat opens in half the time on a slow phone
- 2026-12-23: HX-95: an update is told (a round button with what it brings, a notice, by itself or when he says), each row counts its turn and shows its pull request, and the page is ready for its apps
- 2026-12-22: HX-93: what is wrong with an agent and its order, `baton doctor`, `status` and `service`, a device that only looks, more colours and contrast
- 2026-12-22: HX-90: a copy is seen while it is prepared, rules (all off) clean the copies without losing what is only there, and a saved command has icon, key and address
- 2026-12-22: HX-92: a goal waits and goes on, a new agent gets the first request and where the rest is, :skill and @model:agent inside a sentence, three models compared, and files from outside the project to read

### Log
- 2026-12-23 (claude-code): HX-121: `skills` in aides.py, aide_cards.py, aide_starts.py and chat_given.py, static/aide-skills.js; tests/test_hx121_skills.py
- 2026-12-23 (claude-code): HX-120: aide_cards.py, routes/aide_cards.py, static/aide-cards.js, `say` in routes/chat.py; tests/test_hx120_cards.py, tests/test_hx120_pages.py
- 2026-12-23 (claude-code): HX-119: `sweep` and `Browser._listen` in web_view.py, web.py; tests/test_hx24_web_view.py
- 2026-12-23 (claude-code): HX-118: `rev` in chat_queue.py, `renderQueue` and `landed` in agents-chat.js, drafts.js; tests/test_hx118_order.py
- 2026-12-23 (claude-code): LE-11: `terms` on a check (learning.py), docs/learning.md; tests/test_learn_review.py, tests/test_learning.py
- 2026-12-23 (claude-code): HX-117: watchdog.py (`end_old`), `LEAVE_SECONDS` in __main__.py; tests/test_tl10_boot_check.py
- 2026-12-23 (claude-code): HX-116: `Looks.on_news`, notify.py (`notify_aide`), aide_looks.py; tests/test_hx116_told.py
- 2026-12-23 (claude-code): HX-114: .github/workflows/clock.yml, tests/test_docker_watch.py
- 2026-12-23 (claude-code): HX-115: static/faces, `aides.FACES`, `HuoIcon.face`, aides.css, chat-list.js, agents-chat.js; tests/test_hx115_faces.py
- 2026-12-23 (claude-code): HX-113: `.page-head`, `.page-tabs`, `.empty-state` in pages-frame.css, `m.up`, the heads of 14 templates, `marks` of a debate; tests/test_hx113_frame.py
- 2026-12-23 (claude-code): HX-112: aide-parts.js, aide-home.js, workbench-aide.js, aides.css, chat-list.js (`dressAide`), `/api/aides?words=1`; tests/test_hx112_look.py
- 2026-12-23 (claude-code): HX-111: aide_starts.py, aides.js (`write`, the empty page), routes/aides.py (`usual`); tests/test_hx111_starts.py, test_hx111_pages.py
- 2026-12-23 (claude-code): HX-110: aide_looks.py, routes/looks.py, routes/aides.py (look, proposals), `aide_proposals`, `recurring_templates.look`, aides.js; tests/test_hx110_proposals.py, test_hx110_pages.py
- 2026-12-23 (claude-code): HX-109: `recurring_templates.aide_id`, recurring.py (`_careful`), hooks.py (`opened`, `settled`), routes/aides.py (times), aides.js; tests/test_hx109_by_themselves.py, test_hx109_pages.py
- 2026-12-23 (claude-code): HX-108: aides.py, routes/aides.py, aides.js, `chat_threads.aide_id`, note scope `aide:`; tests/test_hx108_aides.py, test_hx108_pages.py
- 2026-12-23 (claude-code): HX-107: chat.css and style.css without `:has()` on large elements, agent_guard.py (`_shared_config`), git_lines.py (`_written`), scripts/bench_use.py; tests/test_hx107_use.py
- 2026-12-23 (claude-code): HX-106: huo-icon.svg, scripts/make_logo.py, huo-mask-512.png, the Android drawables and icon.ico; tests/test_hx106_logo.py
- 2026-12-23 (claude-code): HX-105: apps/desktop (bar.js, more-windows.js, keys.js, permissions.js); test/app, test/unit
- 2026-12-23 (claude-code): HX-104: chat.py (`_going_on`, `waits`), chat-common.js (`stateMark`), usage_page.py (`smooth`), quotas.html, `--merged`; tests/test_hx104_his_favourites.py
- 2026-12-23 (claude-code): HX-103: `.tok-table.rows`, the filter `here`, conftest.py (`_requests_are_watched_from_the_start`); tests/test_hx103_look.py
- 2026-12-23 (claude-code): HX-102: model_lists.py, `/api/workflows/examples`, error_pages.py (`lost`), the apps in Settings; tests/test_hx102_*.py
- 2026-12-23 (claude-code): HX-100: tests/conftest.py (`_host_programs_do_not_start`, 20 s for a page), web.py (499), terminals.py, chat.js (`steer`); tests/test_hx100_quality.py
- 2026-12-23 (claude-code): HX-97: apps/android (Kotlin), .github/workflows/android.yml, the release `android`
- 2026-12-23 (claude-code): HX-96: apps/desktop (Electron), .github/workflows/desktop.yml, the release `desktop`
- 2026-12-23 (claude-code): HX-94: step_output.py, new_models.py, workbench.js (letters, order), routes/app.py (`stops`), what was left out; tests/test_hx94_*.py
- 2026-12-23 (claude-code): HX-98: programs.py, db.meta_values and held_open, scripts/bench_open.py, docs/performance.md; tests/test_hx98_light.py
- 2026-12-23 (claude-code): HX-95: update_view.py, app_feed.py, routes/app.py, static/update.js, static/shell.js, docs/apps.md; every event of a chat has its time; tests/test_hx95_*.py
- 2026-12-22 (claude-code): The list keeps the keyboard's place when it is drawn again; the Learn reminder's test no longer fails from 23:00 to 7:30; chat-common.js, tests/test_hx81_keys_browser.py
- 2026-12-22 (claude-code): HX-93: agent_health.py, doctor.py, service.py, processes.py, tongue.py, devices.py (only looks), docs/command-line.md; tests/test_hx93_*.py
- 2026-12-22 (claude-code): HX-90: copy_rules.py, copy_setup.py, copy_place.py, old_files.py, routes/cleaning.py, static/chat-setup.js; tests/test_hx90_*.py
- 2026-12-22 (claude-code): HX-92: chat_goal.py (keep), chat_handover.py, chat_skills.py, elsewhere.py, static/chat-words.js, dictation's microphone and words; tests/test_hx92_*.py
- 2026-12-22 (claude-code): HX-91: chat_list.py, snooze.py, strain.py, routes/chat_list.py, static/chat-list.js, static/settings-moments.js, docs/chat-list.md; tests/test_hx91_list.py, tests/test_hx91_pages.py
- 2026-12-22 (claude-code): LE-26: `learn_source.py`, `learn_log.py`, `routes/learn_log.py`, `learn-log.js`, three tables, `BATON_LEARN_READ_MODEL` and `_EFFORT`, optional `reads_for` in `course.yml`

## Archived from STATUS.md on 2026-12-24 (baton status compact)

### Done recently
- 2026-12-24: LE-22: code he writes in a part, checked in the sandbox by tests he does not see, with hints ([how](docs/learning.md#python-he-writes-le-22-2026-12-24))
- 2026-12-24: LE-30: an answer about a reading that ends while its page is written is shown, not told as cut off ([why](docs/learning.md#readings-le-26-2026-12-22))
- 2026-12-24: HX-139: Projects has only the projects, each with what waits for him; what repeated the inbox is gone ([what went where](docs/inbox.md#projects-has-only-the-projects-hx-139-2026-12-24))
- 2026-12-24: HX-132: he can say it to the bot: it is written down on his computer, he sees it and presses Send ([how](docs/telegram-write.md#with-his-voice-hx-132-2026-12-24))
- 2026-12-24: HX-138: the panel of a chat knows how its repository stands in about half the time ([numbers](docs/performance.md#how-a-repository-stands-hx-138-2026-12-24))
- 2026-12-24: HX-137: the tests that Huo runs before each update take 6 minutes on his PC and not 10 ([numbers](docs/testing.md#what-each-test-begins-with-hx-137-2026-12-24))
- 2026-12-24: HX-136: the database is not opened for each question, and the server answers a chat in 15 ms and not 66 ([numbers](docs/performance.md#the-same-connection-again-hx-136-2026-12-24))
- 2026-12-24: HX-135: a page picks the words of its scripts by halves, and it was a third of its time ([numbers](docs/performance.md#the-words-of-a-page-hx-135-2026-12-24))
- 2026-12-24: HX-134: he says in the chat how a helper should change, and applies it from a card, with an undo ([how](docs/helpers.md#changed-in-the-chat-hx-134))
- 2026-12-24: HX-133: the bar says the name of a long page when it has gone up, and on a phone no page is without one ([why](docs/design.md#where-he-is-hx-133-2026-12-24))
- 2026-12-24: LE-21: a part of the course is read by its sections, each a step of a few minutes ([how](docs/learning.md#by-sections-le-21-2026-12-24))
- 2026-12-24: HX-131: what his own log said: an update waits for no open page, and git is not asked again where it refuses ([how](docs/huo-2-handoff.md))
- 2026-12-24: HX-128: he writes to a conversation or a helper from Telegram, off until he turns it on ([how](docs/telegram-write.md))
- 2026-12-24: HX-127: one inbox with what waits, what finished and what the helpers found; read on one device is read on all ([how](docs/inbox.md))
- 2026-12-24: HX-126: one frame: his conversations beside every page, and his places in a strip ([why](docs/design.md#one-frame-hx-126-2026-12-24))
- 2026-12-24: HX-125: "working" has one word and one colour everywhere, and Orca and the interface were reviewed again ([what was found](docs/huo-2-handoff.md))
- 2026-12-23: HX-99: a new version is tested in a copy apart; the folder that runs moves only when it passed, in seconds ([how](docs/self-update.md#tested-in-a-copy-apart-hx-99-2026-12-23))
- 2026-12-23: HX-123: asked for in the chat, a helper is created with its skills and its hours, up to three ([how](docs/helpers.md))

### Log
- 2026-12-24 (claude-code): HX-138: `Look`, `look`, `refs` in workbench.py, `state` in git_actions.py; tests/test_hx138_fewer_gits.py
- 2026-12-24 (claude-code): HX-137: tests/conftest.py, `TICK_AT_START` in web.py, `_Kept.clean` in db.py; docs/testing.md
- 2026-12-24 (claude-code): HX-136: `_Kept`, `_Shelf`, `held_open` and `connect` in db.py, task_store.py; tests/test_hx136_kept.py, test_hx98_light.py
- 2026-12-24 (claude-code): HX-135: `under` in tongue.py, routes/*.py, web.py; tests/test_hx135_words.py, test_le21_steps_browser.py; HX-132 is his to decide
- 2026-12-24 (claude-code): HX-134: aide_changes.py, routes/aide_changes.py, `aide_changes` in db.py, aide_cards.py, static/aide-change.js, aides.js; tests/test_hx134_changes.py and _pages.py
- 2026-12-24 (claude-code): HX-133: `back` in _macros.html, pages-frame.css, townhall_history.html, task-filters.js, ranking, evidence, delivery and inspection; tests/test_hx133_where.py
- 2026-12-24 (claude-code): LE-21: learn_steps.py, `learn_sections` in db.py, learn_reading.py, learn_home.py, learn.js and .css, learn_part.html; tests/test_le21_steps.py and _browser.py
- 2026-12-24 (claude-code): HX-131: closing.py, `_server` in __main__.py, git_lines.py, agent_guard.py, workbench.py, web.py; tests/test_hx131_closing.py
- 2026-12-24 (claude-code): HX-128: telegram_write.py, routes/telegram_write.py, telegram_approvals.py, chat_notify.py, notify.py, `telegram_messages` in db.py; tests/test_hx128_telegram_write.py
- 2026-12-24 (claude-code): HX-127: inbox.py, marks.py, routes/inbox.py, inbox.html, inbox.js and .css, needs-you.js, thread-list.js, routes/workspace.py; tests/test_hx127_inbox.py, tests/test_hx127_inbox_pages.py
- 2026-12-24 (claude-code): HX-126: _rail.html, _threads.html, thread-list.js and .css, `list_words` in routes/chat.py, base.html, style.css; tests/test_hx126_one_frame.py
- 2026-12-24 (claude-code): HX-125: `--info` for running in style.css, task-map.css and townhall.css, `quota_lines` in next_step.py, task_history.py, _execution.html, tasks.html; tests/test_workspace_speed.py, tests/test_gn161_quota_run_at.py
- 2026-12-23 (claude-code): HX-99: update_copy.py, `prove`, `apply` and `not_as_it_was` in self_update.py, `update_moving` in the routes; tests/test_hx99_copy_apart.py, tests/test_self_update.py
- 2026-12-23 (claude-code): HX-124: `PYTEST_TIMEOUT` and `SLOW_TRIES` in self_update.py; tests/test_self_update.py
- 2026-12-23 (claude-code): HX-123: `wants_hours` and `_plans` in aide_cards.py, routes/aide_cards.py, `asked_before` in chat_history.py, aide-cards.js, aides.js; tests/test_hx123_hours.py, tests/test_hx123_pages.py
- 2026-12-23 (claude-code): LE-29: `picked` in learn_log_asks, `/asked` in routes/learn_log.py, `RULES` and `ASK_RULES` in learn_log.py, _learn_log_asks.html, learn-help.js; tests/test_learn_log.py, tests/test_learn_log_browser.py
- 2026-12-23 (claude-code): LE-28: learn_readings.html, learn-log.css, `_group` in routes/learn_log.py, `plain_address` in learn_log.py; tests/test_learn_log.py, tests/test_learn_log_browser.py
- 2026-12-23 (claude-code): HX-122: `WAKES` in recurring.py, `_look` in routes/flow_steps.py, `Pulls.main`, `TaskStore.ended_in`; tests/test_hx122_wakes.py, tests/test_hx122_pages.py

## Archived from STATUS.md on 2026-12-26 (baton status compact)

### Done recently
- 2026-12-24: HX-141: an update runs again one by one the tests that failed, so a busy PC does not refuse a good version
- 2026-12-24: HX-140: the keys of a project, encrypted by Windows, given to its tasks and never in a log or a push ([how](project-keys.md))

### Log
- 2026-12-24 (claude-code): HX-139: projects.html, routes/projects.py, theme.js, needs-you.js, daily.css; daily.js and _daily.html are gone; tests/test_hx139_projects.py
- 2026-12-24 (claude-code): HX-132: `from_ogg` in voice.py, `_listen` and `_heard` in telegram_write.py, `fetch` in telegram_approvals.py; the package `av`

## Archived from STATUS.md on 2026-12-27 (baton status compact)

### Done recently
- 2026-12-26: HX-143 starts a [model debate in chat](docs/townhall.md#start-a-debate-in-chat-hx-143), asks for missing choices and keeps the result in the conversation
- 2026-12-26: HX-142 improves the [workspace](docs/design.md#reading-and-navigating-the-workspace-hx-142-2026-12-26) and keeps conversation rows in place when only the time changes
- 2026-12-24: LE-31, LE-17: the first five exercises with code in his course (NumPy), and the image that runs them, built and checked ([what was tried](docs/learning.md#where-python-run-code-executes-le-06-decided-2026-12-13))

### Log
- 2026-12-27 (codex): [HF-06](huo-fork/controls.md) brings shared controls to the isolated client. [The chat counter](design.md#reading-and-navigating-the-workspace-hx-142-2026-12-26) waits for folder restoration to avoid a duplicate read.
- 2026-12-27 (codex): [HF-05](huo-fork/appearance.md) brings original colour, type and glass rules to the pilot and verifies the storage notice while a chat loads.
- 2026-12-27 (codex): [HF-01 to HF-04](huo-fork/pilot.md) pin the isolated Huo fork, measure the existing UI, test read-only chat and fix stale focus on file links.
- 2026-12-27 (codex): UX-01 to UX-06 keep drafts on switches, check PC and container, share selectors and navigate diffs. [Browser follow-up](huo-workspace.md#local-verification) keeps streamed updates local and checks all four looks.
- 2026-12-27 (codex): HX-145 adapts the model picker, defers Docker on switches, checks local sign-ins and aligns the list layouts ([plan](huo-workspace.md))
- 2026-12-27 (codex): HX-144 combines the history controls, makes Details optional and compacts everyday lists and debate results ([captures](design.md#what-fits-on-screen))
- 2026-12-26 (codex): HX-143 adds the chat editor, an inline debate card and a shared [debate workspace](townhall.md#start-a-debate-in-chat-hx-143)
- 2026-12-26 (codex): HX-142 shares the initial list and Git counts, adds arrow-key search and updates chat details and daily pages ([checks](performance.md#conversation-list-hx-142-2026-12-26))
- 2026-12-24 (claude-code): HX-141: `ONE_BY_ONE` in self_update.py. LE-31 and LE-17 closed after adding course blocks (pull request 37, awaiting owner review) and building the image.
- 2026-12-24 (claude-code): HX-140: project_secrets.py, table `project_secrets`, `_keys` and `_check_keys` in runner.py, `SECRET_NAMES` in ping.py, `also` in secret_scrub.py
- 2026-12-24 (claude-code): LE-22: learn_code.py, learn_judge.py, `python_check` in learning.py and learn_render.py, static/learn-code.js, table `learn_code`
- 2026-12-24 (claude-code): LE-30: `get`, `all`, `asks` and `_settled` in learn_log.py, routes/learn_log.py; tests/test_le30_just_ended.py

## Archived from STATUS.md on 2026-12-28 (baton status compact)

### Log
- 2026-12-27 (codex): [HF-12](huo-fork/output.md) adds grouped reads, command playback, formatted answers, local file previews and isolated diagrams and HTML to the read-only pilot.
- 2026-12-27 (codex): [HF-11](huo-fork/timeline.md) adds a virtual timeline, older pages on demand and search, selection, copy and local read-aloud across the whole conversation in the pilot.
- 2026-12-27 (codex): [HF-10](huo-fork/details.md) adds adaptive details, pull request checks, changes and linked worker tabs to the read-only pilot. The parent keeps its draft and reading position.
- 2026-12-27 (codex): [HF-09](huo-fork/commands.md) adds command search, keyboard focus and deep links to the read-only pilot. The UX-02 test now covers disabling a queued or running account check.
- 2026-12-27 (codex): [HF-08](huo-fork/history.md) adds history, previews, search and in-tab organisation to the pilot. HX-62 and HX-69 tests now match each permission card to its pending request.
- 2026-12-27 (codex): [HF-07](huo-fork/frame.md) opens Projects with one adjustable sidebar. [AO-23](agents-plan.md#ao-23) holds stacked notices under the pointer. The terminal search test counts output independently of shell echo.

## Archived from STATUS.md on 2026-12-29 (baton status compact)

### Log
- 2026-12-29 (codex): [HF-27](huo-fork/terminal.md) adds split terminal panes, history and reconnect to the pilot. The signed-in rehearsal uses Huo's terminal with a simulated device.
- 2026-12-29 (codex): [HF-26](huo-fork/pulls.md) links pull requests and issues to chats. The pilot rehearses comments, exclusive watches, reviews and commit-bound merges with a fake GitHub transport.
- 2026-12-29 (codex): [HF-25](huo-fork/git.md) adds branches under chat, isolated worktrees, explicit setup and selected commits. Git runs in disposable repositories. Checks and setup are simulated.
- 2026-12-29 (codex): [HF-24](docs/huo-fork/review.md) compares a task or turn, loads one patch at a time and detaches local notes when the revision changes. The test profile uses invented snapshots.
- 2026-12-29 (codex): [HF-23](huo-fork/files.md) adds a lazy explorer, project search, tabs, source and Markdown previews, and guarded saves in a disposable project. The portable example keeps edits in memory.
- 2026-12-29 (codex): [HF-22](huo-fork/integration.md) packages the client and tests login, navigation, draft protection and rollback in an isolated profile. Initial transfer grew while input and conversation changes were faster.
- 2026-12-29 (codex): [HF-21](huo-fork/lineage.md) adds related agent tabs, independent execution and report states, helper controls and separate version histories. The pilot preserves the parent draft and selection.
- 2026-12-29 (codex): [HF-20](huo-fork/debates.md) adds simulated debates from chat, missing model choices, live progress, Stop, persistent results within the tab and synthesis retry. The test server checks ownership, duplicate starts and costs.
- 2026-12-29 (codex): [HF-19](huo-fork/media.md) adds attachment previews, reviewed pastes and shares, command suggestions, on-device dictation, single-frame capture and per-answer speech. The isolated server checks file delivery and exact retries.
- 2026-12-28 (codex): [HF-18](huo-fork/turns.md) rehearses text turns, held queues, local models, helpers and separate conversation versions. A lost acknowledgement preserves the request ID and newer drafts.
- 2026-12-28 (codex): [HF-17](huo-fork/decisions.md) adds simulated approvals, questions, plans, workers, goals and modes. Stop stays available in a covering panel. The test server checks each decision and rejects read-only devices.
- 2026-12-28 (codex): [HF-16](huo-fork/live.md) replays workspace and chat updates in the isolated pilot. Visible tabs share stream ownership. A recovered answer joins saved history without resending the draft. Tests check focus and draft contents across chat and editor switches.
- 2026-12-28 (codex): [HF-15](huo-fork/accounts.md) adds explicit session checks to the pilot. PC and container states, setup and PC quota use synthetic data. Confirm stays in the container.
- 2026-12-28 (codex): [HF-14](huo-fork/models.md) shares model search, favourites, reasoning and speed across the pilot. Changing a model in an existing chat asks for confirmation. Choices stay in the tab.
- 2026-12-28 (codex): [HF-13](huo-fork/composer.md) adapts the rich composer, file mentions, attachments and optional text recovery. The offline sample accepts local turns. The loopback server stays read-only.

## Archived from STATUS.md on 2026-12-30 (baton status compact)

### Log
- 2026-12-29 (codex): [HF-29](huo-fork/projects.md) adds Projects, dependency maps, guarded chat drafts and repository defaults. The pilot rehearses generated keys without exposing values.
- 2026-12-29 (codex): [HF-28](huo-fork/browser.md) adds isolated Atlas previews, selection, console and device controls in chat. The rehearsal uses Huo's web view. The offline sample has script-free frames. [Browser CI](testing.md#browser-tests-in-ci) gets 30 minutes.

## Archived from STATUS.md on 2026-12-31 (baton status compact)

### Log
- 2026-12-31 (codex): [HF-37](huo-fork/usage.md) adds daily usage, quota windows, model prices and evidence for ratings to the pilot. Sample overrides affect estimates only.
- 2026-12-31 (codex): [HF-36](huo-fork/settings.md) adds settings search, keyboard and window preferences, and simulated device access with read-only pairing, expiry and revocation.
- 2026-12-31 (codex): [HX-147](townhall.md#hx-147-live-check) passed all seven live turns and displayed the deadline. A separate simulated turn finished after 128 seconds.
- 2026-12-31 (claude-code): HX-146 moves to the current Town Hall. Debates keep every round and long prompts arrive whole, also in the sandbox. Approvals need evidence seen whole. No model calls.
- 2026-12-30 (codex): [HF-35](huo-fork/learning.md) adds Learn, review, notes and Readings to the pilot. Reading and answering have separate counters. The isolated exercise, hints and Python check use samples.
- 2026-12-30 (codex): [HF-34](huo-fork/schedules.md) adds a shared schedule form, a fixed clock and run history to separate task, reminder and workflow pages. The rehearsal simulates webhook recovery.
- 2026-12-29 (codex): [HF-33](huo-fork/town-hall.md) brings debate history, partial replies, dissent, goals and simulated schedules to Town Hall. Recommendations cannot start work.
- 2026-12-29 (codex): [HF-32](huo-fork/helpers.md) adds helper homes, separate notes and drafts, skills, optional reminders and Shift Left to the pilot. Helpers and Inbox share a proposal and its undo action.
- 2026-12-29 (codex): [HF-31](huo-fork/tasks.md) adds task history, queue ordering, new tasks, retries and replay to the pilot. Rehearsal writes check the queue revision. The HX-63 browser test waits for the redrawn chart to report its height before opening full screen.
- 2026-12-29 (codex): [HF-30](docs/huo-fork/inbox.md) brings decisions, proposals, read marks, snooze and notification links to the pilot. Tabs share a single alert in the signed-in rehearsal.
