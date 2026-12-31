# Finished tasks

Finished tasks moved out of `STATUS.md` by `baton status compact`, grouped as on
the map. Baton reads this file for progress counts and for `(after: …)` references
to these IDs; agents do not need to read it.

### Task map and STATUS.md (TM)
- [x] [GN-27] 2026-11-27 Interactive per-project task map
- [x] [GN-28] 2026-11-27 TM-1: Task map layout scaling
- [x] [GN-31] 2026-11-28 TM-2: Task map commit coalescing, 3-way conflict merge & live SSE sync
- [x] [GN-32] 2026-11-28 TM-3: Task map ergonomics (context menus, keyboard/deep-links, Kanban board view, editable STATUS.md drawer)
- [x] [GN-33] 2026-11-28 TM-4: Dependency-aware runner & safe chain execution ("Queue up to here")
- [x] [GN-44] 2026-11-28 Review the project map and Kanvas integration
- [x] [GN-30] 2026-11-29 Sync task-map instructions to Cairn
- [x] [GN-41] 2026-11-29 Sync task-map instructions to honeypot-awareness
- [x] [GN-45] 2026-11-29 (Marco) Review the Map-first plan and decide whether to prototype Kanvas (after: GN-44)
- [x] [GN-42] 2026-11-30 Sync task-map instructions to townhall
- [x] [GN-43] 2026-11-30 Sync task-map instructions to proyectos
- [x] [GN-60] 2026-11-30 Task map: accept leading blank lines in the Markdown drawer, keep the stream open (after: GN-47)
- [x] [GN-68] 2026-11-30 The agent that finishes a task also closes tasks its work made done or obsolete
- [x] [GN-56] 2026-11-30 Bring three Kanvas ideas to the native map (after: GN-52)
- [x] [GN-64] 2026-11-30 Keep STATUS.md from growing: archive finished tasks and old decisions
- [x] [GN-73] 2026-12-01 Sync the STATUS.md size rule to townhall (after: GN-64)
- [x] [GN-74] 2026-12-01 Sync the STATUS.md size rule to proyectos (after: GN-64)
- [x] [GN-69] 2026-12-01 Review task maps across projects (after: GN-68)
- [x] [GN-78] 2026-12-01 A way back to the map after launching a task from it
- [x] [GN-79] 2026-12-01 Queue a blocked task behind the running or queued tasks it waits for
- [x] [GN-80] 2026-12-01 Tick a map task in its own project when its PR merges in another repo

### Security and sandbox (SB)
- [x] [GN-01] 2026-11-25 Hardening Phases 1–3
- [x] [GN-02] 2026-11-25 Isolated Docker container for the All permissions mode
- [x] [GN-03] 2026-11-25 (Marco) Verify Phases 1–3 on Windows, enable the access key and build the sandbox image
- [x] [GN-06] 2026-11-26 Hardening Phase 4: open-source release cleanup
- [x] [GN-25] 2026-11-27 Multi-CLI Docker sandbox for All permissions in `/chat`
- [x] [GN-35] 2026-11-28 (Marco) Build the agents sandbox image and sign in the CLIs for All permissions
- [x] [GN-46] 2026-11-30 Make Chat settings editable and enable full-permission Windows workspace edits
- [x] [GN-65] 2026-11-30 (Marco) Sign in Claude Code and Codex inside the sandbox (Gemini waits for GN-66)
- [x] [GN-70] 2026-11-30 Tests no longer depend on the PC's Docker sandbox (updates were rolled back)
- [x] [GN-67] 2026-12-01 All permissions: check that the agent is signed in, not only that its volume exists

### Tasks, agents and providers (AG)
- [x] [GN-21] 2026-11-26 Fix the flaky Windows test in `tests/test_models.py`
- [x] [GN-39] 2026-11-28 (Marco) Send a first real Gemini task from Baton
- [x] [GN-40] 2026-11-28 (Marco) Live smoke checks: two queued tasks on one repo and a blocked card
- [x] [GN-61] 2026-11-29 (Marco) Decide how chat and tasks work in a folder outside a repository
- [x] [GN-62] 2026-11-29 Chat in work folders outside a repository (after: GN-61)
- [x] [GN-63] 2026-11-29 Tasks in a work folder, without a repository (after: GN-62)
  [Idea 7](docs/ideas.md#7-work-in-a-folder-that-is-not-a-repository-chat-and-tasks), option 1: Claude Code, Codex and Gemini only,
  one at a time per folder, with a record of the files that changed. Verify with a fake agent: no git commands run, the record is right.
  Recommended: claude-code, opus, high
- [x] [GN-50] 2026-11-30 Remove leftover task worktrees and stop leaving them behind
- [x] [GN-72] 2026-12-01 Select queued tasks on /tasks and reorder them by hand
- [x] [GN-97] 2026-12-02 "Continue" on a map task keeps its map link
- [x] [GN-91] 2026-12-02 Self-update waits for Town Hall sessions; a restart marks cut sessions interrupted
  `reserve_update()` counts only queue tasks; a restart killed `b185da689e40` ([#11](docs/orca-t3code-review.md)). Verify: tests.
  Recommended: claude-code, opus, high
- [x] [GN-92] 2026-12-02 Town Hall turn time limit on the form (120 s timed out DeepSeek and GLM every round)
- [x] [GN-76] 2026-12-02 Resolve STATUS.md-only merge conflicts instead of leaving the PR open
  On 2026-11-30 GN-50 and GN-71 stopped at "405: merge conflicts": STATUS.md and the archives changed on main while they ran.
  When the only conflicts are STATUS.md and its archives, merge main into the branch, keep main's file, re-apply the task's own
  lines (its tick, new tasks, decision, log), run `baton status compact`, push, wait for green CI, merge. Other conflicts: as today.
  A new task ID that already exists on main gets the next free one (GN-71's GN-72 clashed). Verify with fake repos for each case.
  Recommended: claude-code, opus, high
- [x] [GN-98] 2026-12-02 `test_claude_code_and_codex_follow_the_same_loop[codex-gpt-6.2-sol]` fails on Marco's PC, also on clean main
- [x] [GN-94] 2026-12-02 Say at once when an orchestration work folder can't be mounted (hard links)
- [x] [GN-96] 2026-12-02 Let the owner settle an "unresolved" Huo attempt
- [x] [GN-77] 2026-12-02 Flaky on Windows: after an approval times out, the goal sometimes sends one more turn
- [x] [GN-96] 2026-12-02 Let the owner settle an "unresolved" Huo attempt ([#204](https://github.com/Marcobm1/baton/pull/204))
- [x] [HU-12] 2026-12-03 Connect OpenCode quota to Huo pilot admission ([Town Hall](https://github.com/Marcobm1/townhall/blob/main/STATUS.md#huo-execution-repo-and-non-repo-hu)).
- [x] [GN-102] 2026-12-03 Attach the map review's input to OpenCode by absolute path
  `map_review.ask_model` passes `--file review.txt` with the temp folder as cwd; OpenCode answers "File not found"
  (seen in GN-99 with the same call). Pass `str(Path(folder) / "review.txt")`. Verify: a test asserting the absolute path.
  Recommended: claude-code, sonnet, low
- [x] [HU-14] 2026-12-03 Refuse stale quota readings in pilot admission ([HU-13](https://github.com/Marcobm1/townhall/pull/34)).
- [x] [GN-100] 2026-12-03 (Marco) Start Docker Desktop, run `baton egress-check claude-code` and `baton egress-check opencode`, confirm the HU-10 pilot profile (done by claude-code with Marco's permission: both PASS, evidence in `<data>/egress-checks/`)
- [x] [GN-66] 2026-12-03 Obsolete: the Antigravity terms changed on 2026-12-01 and now permit Huo's uses (unmodified `agy` as a subagent, headless or over ACP); nothing switched off ([docs](docs/gemini-terms.md#new-terms-2026-12-01-gn-66))
- [x] [GN-101] 2026-12-03 Count Codex turns on the host so Codex can work and review in orchestration
- [x] [GN-138] 2026-12-07 Confirm mode on the host: propose how approved commands stop running as the host Windows user (docs only, Marco decides)
- [x] [GN-140] 2026-12-07 "Send at reset" survives a Huo restart
- [x] [GN-143] 2026-12-07 Tasks page: drag to reorder only; remove the checkboxes, the up/down arrows and the bulk bar
- [x] [GN-144] 2026-12-08 (Marco) Decide how Confirm leaves the host (after: GN-138)
  Marco: B, as recommended ([answers](docs/confirm-on-host.md#marcos-answers-gn-144-2026-12-08)); build tasks GN-178 to GN-182.
- [x] [GN-178] 2026-12-08 Confirm runs in the agent's container for Claude Code and Codex (after: GN-144)
- [x] [GN-180] 2026-12-08 Mode chip: "Confirm" and "All permissions" in the container, "On this computer" labelled on the host (after: GN-178)
- [x] [GN-179] 2026-12-08 Confirm in the container for Gemini and OpenCode (after: GN-178)
- [x] [GN-181] 2026-12-08 The local harness's `run_command` runs in a `--network=none` container with the folder mounted (after: GN-144)
  In `baton/local_harness.py`, run approved commands through a hardened `docker run` like `sandbox_check_docker_command` (folder writable at `/workspace`, no sign-in volume); owner tools in `~/.baton/tools` stay on the host.
  Check: `pytest -q` with a new `tests/test_gn181_*.py` and a fake `docker` (argv has `--network=none`, only the folder mounted; not ready refuses).
  Recommended: claude-code, opus, medium
- [x] [GN-202] 2026-12-09 Task inbox: GitHub issues from Muse and dots, launched only after Telegram approval (hub MD-02)
- [x] [GN-206] 2026-12-09 Task inbox: allow Claude Code (Opus) in restricted mode for inbox tasks
- [x] [GN-203] 2026-12-09 Task inbox open: label, `.env` (Claude Code, Opus, restricted) and Huo restarted; issues from Muse and dots reached Telegram and Deny worked twice. The first Allow is still untried.
- [x] [GN-205] 2026-12-10 Read-only API token for the Telegram assistant: GET-only access to the status endpoints
- [x] [GN-208] 2026-12-10 Task inbox: say who sent each issue (Muse, dots or Marco) on Telegram and in the task
- [x] [GN-209] 2026-12-10 Read-only API: GET /api/tasks for the Telegram assistant, and a "— Telegram" inbox signature
- [x] [GN-210] 2026-12-10 Read-only API: owner actions in /api/projects and GET /api/needs for the Telegram assistant
- [x] [GN-212] 2026-12-13 Self-update hangs: a browser test never returns and CI skips browser tests
- [x] [GN-226] 2026-12-14 Pause the queue when an agent runs out of quota
- [x] [GN-227] 2026-12-14 (Marco) Live check: a real usage limit held the queue (task 20261214-161120-mi-20 stopped 17:22, resumed by itself 21:00)
- [x] [GN-228] 2026-12-14 Telegram notice when a task opens subagents

### Interface (UI)
- [x] [GN-07] 2026-11-26 UX-1: Global UI decluttering and layout fixes
- [x] [GN-08] 2026-11-26 UX-2: Remodel Projects and Tasks views with automatic git diff stats
- [x] [GN-09] 2026-11-26 UX-3: Structured agent reports, image gallery and Telegram photo
- [x] [GN-15] 2026-11-26 UI-0: Fix invisible buttons and the always-visible "Convert to task" link
- [x] [GN-16] 2026-11-26 UI-1: Near-black dark theme
- [x] [GN-24] 2026-11-27 UI-8: Claude Code desktop look across the whole app, sidebar rail and mobile PWA
- [x] [GN-37] 2026-11-28 (Marco) Install Huo as a PWA on your phone over Tailscale
- [x] [GN-51] 2026-11-29 RV-A: Reliability after the general review
- [x] [GN-52] 2026-11-29 RV-B: Map as the first view of every project, with a one-row header (after: GN-51)
- [x] [GN-53] 2026-11-29 RV-C: Visual cleanup across the app (after: GN-52)
- [x] [GN-54] 2026-11-29 RV-D: Reorganise the Town Hall page (after: GN-53)
- [x] [GN-55] 2026-11-29 RV-E: Trim STATUS.md and warn about its size in `baton check` (after: GN-54)
- [x] [GN-57] 2026-12-01 RV-C2: Remaining copy and language clean-up (after: GN-53)
- [x] [GN-49] 2026-12-01 Retry: make the pages faster, with before/after timings
  Two OpenCode attempts failed on 2026-11-25 (exit code 1) and nobody retried. Measure first (page load,
  `/api` response times, static asset size), fix the slowest parts, and report a before/after table.
  Recommended: claude-code, opus, medium

### Town Hall (TH)
- [x] [GN-26] 2026-11-27 Town Hall dynamic 2–4 participant picker with live provider quotas
- [x] [GN-47] 2026-11-29 Rescue PR #99: Town Hall audit and its follow-up tasks
- [x] [GN-48] 2026-11-29 Rescue PR #91: Town Hall resilience, guest filtering and live SSE UX
- [x] [GN-58] 2026-11-29 Stop background work from failing silently (after: GN-47)
- [x] [GN-59] 2026-11-30 Town Hall: drop finished sessions from memory and run schedules like live sessions (after: GN-47)

### Machines and alerts (MA)
- [x] [GN-05] 2026-11-25 Monitoring for other computers and servers, and alerts
- [x] [GN-10] 2026-11-26 (Marco) Configure the Telegram bot, owner tag and chat scratch folder, and test notifications
- [x] [GN-71] 2026-11-30 Longer Telegram task reports: summary, goals met and key details
- [x] [GN-99] 2026-12-02 Telegram reports rewritten in plain language by a small model, with a fallback queue
- [x] [GN-105] 2026-12-03 Ignore `.env` backups in Git
- [x] [GN-104] 2026-12-03 Self-update: rerun the failing tests once before rolling back
- [x] [GN-103] 2026-12-03 Say on /machines and Telegram when Docker Desktop is down or crashed, with the known fix
- [x] [GN-122] 2026-12-04 Make the test suite fast enough for the self-update
- [x] [GN-139] 2026-12-07 Approve chat permissions from Telegram: Allow once / Deny
- [x] [GN-141] 2026-12-07 A counter of caught background errors on /machines
  Idea 6 of [ideas.md](docs/ideas.md): count the errors GN-58 now catches and logs, with the last few (time, where, one line), so silent failures show.
  Check: tests that a caught error raises the count and shows on the page; no secrets or full tracebacks in the page.
  Recommended: claude-code, sonnet, medium
- [x] [GN-145] 2026-12-07 Local-model approval reminders reach Telegram
- [x] [GN-75] 2026-12-08 (Marco) Set BATON_PUBLIC_URL and send a test message from /machines (after: GN-78, GN-71)
  Done by Claude at Marco's request: `BATON_PUBLIC_URL` set to the Tailscale Serve address, Huo restarted, test sent (Telegram: ok).

### Chat (CH)
- [x] [GN-04] 2026-11-25 Agents chat for OpenCode, Claude Code and Codex, with tools
- [x] [GN-11] 2026-11-26 Chat-1: Persistent chat history, better Markdown, sticky scroll, regenerate and edit
- [x] [GN-12] 2026-11-26 Chat-2: Tool grouping, Chat-to-Task bridge and Telegram approval alerts
- [x] [GN-13] 2026-11-26 Chat-3: Image attachments, system prompt presets and context meter
- [x] [GN-14] 2026-11-26 Local model tool-calling harness in `/chat`
- [x] [GN-17] 2026-11-26 UI-2: Full-height `/chat` layout like Claude Code desktop
- [x] [GN-18] 2026-11-26 UI-3: Composer as the control centre
- [x] [GN-19] 2026-11-26 UI-4: Claude Code-style messages
- [x] [GN-20] 2026-11-27 UI-5: One chat component for local models and agents
- [x] [GN-22] 2026-11-27 Local SearXNG running on Marco's PC, `web_search` verified
- [x] [GN-23] 2026-11-27 UI-6: `/chat` polish after review
- [x] [GN-34] 2026-11-27 (Marco) Try `web_search` from `/chat` with a local model
- [x] [GN-29] 2026-11-28 UI-7: Visual smoke test for /chat (screenshots + button contrast)
- [x] [GN-36] 2026-11-28 (Marco) Decide the layout of the local chat without models
- [x] [GN-38] 2026-11-28 (Marco) Live smoke check of Claude Code and Codex in `/chat` (Confirm approvals + resume)
- [x] [CH-01] 2026-11-29 Plan the chat improvement project
- [x] [CH-02] 2026-11-29 Message while the agent works: queue and Send now (after: CH-01)
- [x] [CH-03] 2026-11-29 Plan panel above the composer (after: CH-02)
- [x] [CH-04] 2026-11-29 Context meter for agents and "Compact and continue" (after: CH-02)
- [x] [CH-05] 2026-11-29 Goal: keep going, with limits (after: CH-04)
- [x] [CH-08] 2026-11-29 Attach documents: text, code and PDF (after: CH-01)
- [x] [CH-09] 2026-11-29 Notes that carry over, global and per project (after: CH-08)
- [x] [CH-10] 2026-11-29 Tool registry for the local harness (after: CH-01)
- [x] [CH-11] 2026-11-29 Tools folder and a guided first tool (after: CH-10)
- [x] [CH-06] 2026-11-30 Step for you: a card for what only Marco can do (after: CH-10)
- [x] [CH-07] 2026-11-30 Workers from the chat, as tasks in the queue (after: CH-03)
- [x] [CH-12] 2026-11-30 See the loop: each round shown as it happens (after: CH-10)
- [x] [CH-13] 2026-11-30 Message while a local model works (after: CH-02)
- [x] [CH-14] 2026-11-30 Check CH-07, CH-12 and CH-13 with the real agents and a local model (after: CH-13)

### Ideas from Orca and T3 Code (OR)
- [x] [GN-81] 2026-12-02 Update the task list and the project inbox in place instead of reloading the page
- [x] [GN-89] 2026-12-02 Home-screen shortcuts in the manifest: New task, Chat, Quotas (#9)
- [x] [GN-87] 2026-12-02 Empty states with a next step on Tasks, Projects, Chat, Town Hall and Quotas (#7)
- [x] [GN-85] 2026-12-02 Read the PR's state when a task page opens
- [x] [GN-86] 2026-12-02 "Continue" on a task whose PR is still open starts from the PR's head
- [x] [GN-90] 2026-12-02 Section title and Project › Task in the phone's top bar (#10)
- [x] [GN-83] 2026-12-02 Pending chat approvals in "Needs attention"
- [x] [GN-82] 2026-12-02 Show when the phone has lost Huo (after: GN-81)
- [x] [GN-84] 2026-12-02 Read-only patch view on a task with a PR
- [x] [GN-88] 2026-12-02 Accessible script-built menus and dialogs (keyboard, focus, 44 px targets)
- [x] [GN-93] 2026-12-03 (Marco) Add `Analisis=C:\IA\pruebas-opencode\analisis-orca-t3code` to BATON_WORK_FOLDERS, restart (done by claude-code with Marco's permission; `Piloto` folder for HU-05 added too)
- [x] [GN-142] 2026-12-07 Third review of T3 Code only: new features and UI/UX for Huo, with 4-5 Sonnet subagents

### Phone and everyday UX, from Orca and T3 Code (UX)
- [x] [GN-107] 2026-12-03 Drafts survive in the task form, chat and Town Hall
- [x] [GN-110] 2026-12-03 Task rows as three-line cards, with running/last-step/took times
- [x] [GN-117] 2026-12-03 Notification control: failures only, quiet hours, per-repo mute
- [x] [GN-108] 2026-12-03 Typing in chat on the phone: Enter adds a line, composer stays above the keyboard
- [x] [GN-111] 2026-12-03 One primary next step on the task page (retry, run again with another agent on quota, fix checks)
- [x] [GN-109] 2026-12-03 Search and filters on /tasks, with a search bar above the phone tab bar (after: GN-110)
- [x] [GN-119] 2026-12-03 Worktree cleanup card on /machines (preview, Clean now, optional daily run)
- [x] [GN-112] 2026-12-04 "Needs you" badge on Tasks with seen state and "Mark all seen"
- [x] [GN-113] 2026-12-04 Task log watch mode (follow, jump to error, copy) and a lighter live stream (after: GN-111)
- [x] [GN-115] 2026-12-04 Chat polish: undo delete, rename in place, fold long messages, clearer send button, Quote (after: GN-108)
- [x] [GN-114] 2026-12-04 Chat list shows time and running/approval/failed state (after: GN-115)
- [x] [GN-116] 2026-12-04 Usage-limit card in chat with the reset time and "send at reset" (after: GN-114)
- [x] [GN-118] 2026-12-04 "Can't reach Huo" offline page and an Android share target into New task
- [x] [GN-120] 2026-12-04 Patch view on the phone: sticky file header, viewed marks, no nested scroller
- [x] [GN-121] 2026-12-04 Faster New task: remember repo and priority, reuse a recent task

### Orchestration fixes from the HU-05 pilot (HP)
- [x] [GN-129] 2026-12-04 Run a plan's named checks on the host and give their output to the reviewer as evidence
- [x] [GN-124] 2026-12-04 When the lead's plan fails validation, give it the error and ask once more
- [x] [GN-126] 2026-12-04 Say "stale" and offer "Refresh now" when a quota reading is too old
  Detail: [docs/hu-05-followups.md](docs/hu-05-followups.md#gn-126-say-stale-and-offer-refresh-now-when-a-quota-reading-is-too-old)
  Recommended: claude-code, sonnet, high
- [x] [GN-125] 2026-12-04 Let the owner ask for a new plan after a mandate is refused
- [x] [GN-127] 2026-12-04 Plan view: list each capability once, one per line
- [x] [GN-128] 2026-12-04 Propose how OpenCode can work in orchestration (docs only, Marco decides)
- [x] [GN-130] 2026-12-07 (Marco) Set up `~/.baton/named-checks.json` and re-run HU-05 objective A (after: GN-129)
  Done by Claude at Marco's request: the file holds `unit-tests` for `Marcobm1/pilot-sandbox` and the agents image has pytest 7.2.1.
  The re-run is Town Hall HU-17: it needs a reviewer from another provider (Codex's week is spent until 2026-12-10; OpenCode after GN-137).
- [x] [GN-131] 2026-12-07 (Marco) Choose how OpenCode works in orchestration: (a) Go auth volume, (b) local models, (c) off (after: GN-128)
  Marco: (a), and OpenCode works like the other families: lead, colleague and worker, volume mounted as Claude Code's and Codex's ([decision](docs/opencode-orchestration.md#marcos-decision-gn-131-2026-12-07)).
- [x] [GN-132] 2026-12-07 Map the build tasks for the OpenCode option Marco chooses (after: GN-131, GN-130)
  Mapped by Claude: GN-133 to GN-137.
- [x] [GN-133] 2026-12-07 OpenCode sandbox sign-in: an auth volume like Claude Code and Codex
- [x] [GN-134] 2026-12-07 OpenCode admission: only `opencode-go/*` models, and Go's week and month windows count too (after: GN-133)
  Merged in #264. Its run deleted this line instead of ticking it, so GN-135's `after: GN-134` pointed at an unknown ID and held the queue; restored here by Claude.
- [x] [GN-135] 2026-12-07 Turn OpenCode on in orchestration as lead, colleague and worker (after: GN-133, GN-134)


- [x] [GN-167] 2026-12-07 Chat: deny with a note; shrink phone photos and say when one is refused
- [x] [GN-136] 2026-12-09 Rebuild `baton-opencode-sandbox` and sign in OpenCode Go (done with Marco)
### Ideas from T3 Code, third pass (T3)
- [x] [GN-146] 2026-12-07 Notices and Copy: one notice macro and toast, errors in red, long errors fold, Copy that reports failure
- [x] [GN-147] 2026-12-07 Touch and polish: 16 px fields, press effect, hit areas, one chevron, theme-color follows the theme
  On coarse pointers: fields at 16 px (no zoom on focus), a `:active` press effect (off under reduced motion), invisible 44 px hit areas.
  One rotating chevron for every `<details>`; `theme-color` follows Huo's own theme choice; pulses pause while the tab is hidden.
  Check: `pytest -q` (incl. `tests/test_design.py`); details in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Recommended: claude-code, sonnet, medium
- [x] [GN-148] 2026-12-07 Task rows: status by shape, monochrome agent mark, PR checks chip
- [x] [GN-152] 2026-12-07 Phone: Back closes overlays; run bar with inline Stop on a running task
- [x] [GN-153] 2026-12-07 Keep the PC awake while tasks run; "Interrupted" after a restart
- [x] [GN-150] 2026-12-07 Live refresh keeps still under the thumb and tints changed rows (after: GN-148)
- [x] [GN-154] 2026-12-07 Sign out all devices from /machines
- [x] [GN-160] 2026-12-07 "Merge now" on the task page with the head-SHA guard (after: GN-152)
- [x] [GN-149] 2026-12-07 Font-size and radius tokens, checked by `test_design.py` (after: GN-147)
- [x] [GN-151] 2026-12-07 A slow link says so: tap feedback, grace, "Why can't I reach Huo?", slower refresh (after: GN-150)
- [x] [GN-155] 2026-12-07 Needs you: "Later" (snooze) and "Next for you" (after: GN-150)
- [x] [GN-156] 2026-12-07 Needs-you count and title on every page, toast for new items (after: GN-155)
- [x] [GN-158] 2026-12-08 Telegram when a long chat turn or goal ends; mute a repo for 2 h
  One Telegram line when a chat turn of 2+ minutes ends with no page watching it, a goal is met or blocked, or the usage limit hits, under the GN-117 settings plus a "Chats" switch; "Mute this repo for 2 h / until tomorrow" next to the permanent mute.
  Spec: the GN-158 row in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Check: `pytest -q` with a new `tests/test_gn158_*.py` (a long turn sends one line, a short one none, a timed mute silences and then lapses).
  Recommended: claude-code, opus, medium
- [x] [GN-159] 2026-12-08 Patch review: line notes sent as a follow-up, "Code only" and change breakdown
  Tap a line number to add a note (per task and commit); "N notes · Ask the agent to fix these" opens a prefilled follow-up, never auto-sent; new-side line numbers; "All / Code only" and a breakdown. Spec: GN-159 row of [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169).
  Check: `pytest -q` with a new `tests/test_gn159_*.py`, `ruff check baton tests`, `baton check STATUS.md`.
  Recommended: claude-code, opus, medium
- [x] [GN-161] 2026-12-08 Quota left on New task; "Run again at reset" for quota failures (after: GN-160)
- [x] [GN-162] 2026-12-08 "Work on this PR" for any open PR on the project page
- [x] [GN-169] 2026-12-08 "Investigate with an agent" for caught errors on /machines
- [x] [GN-163] 2026-12-08 Chat: the agent can ask questions with tappable options
- [x] [GN-165] 2026-12-08 Chat: fold finished turns into "Worked 4m · 14 steps" (after: GN-163)
  When a turn ends, fold its tool rows under "Worked 4m 12s · 14 steps · 3 files +42 −7" (time from the turn's events, steps = tool rows, files and lines from the diffs).
  A failed step opens the fold; a per-device option "Steps: all / fold finished / only problems". Live and in reopened chats; question cards (GN-163) and approvals stay outside.
  Spec: the GN-165 row in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169). Check: `pytest -q` with a new `tests/test_gn165_*.py`, `ruff check baton tests`, `baton check STATUS.md`.
  Recommended: claude-code, opus, high
- [x] [GN-166] 2026-12-08 Chat: "Continue in…" another agent with a handoff; "Compact first, then send"
- [x] [GN-164] 2026-12-08 Chat: "Fork from here" and "Ask aside" (after: GN-166)
  "Fork from here" under an answer starts a new chat from that point (Claude `--fork-session`, Codex fork).
  "Ask aside": a sheet with a read-only fork for a quick question while a turn runs; "Add to chat" (as a quote), "Close" deletes it.
  Find out first what each CLI offers for forking; reuse GN-166's linked threads (`chat_continue.py`) for the link back.
  Spec: the GN-164 row in [t3code-review-3.md](docs/t3code-review-3.md#accepted-gn-146-to-gn-169). Check: `pytest -q` with a new `tests/test_gn164_*.py`, `ruff check baton tests`, `baton check STATUS.md`.
  Recommended: claude-code, opus, high
- [x] [GN-157] 2026-12-08 Chat list: "New reply" dot and Mark unread
- [x] [GN-168] 2026-12-08 Prompt links into chat and "Ask in chat" from Telegram and share
- [x] [GN-188] 2026-12-09 Browser check for prompt links (after: GN-168)

### Merge reliability (MR)
- [x] [GN-177] 2026-12-07 Never merge untested when the repo runs CI on pull requests (#289)
- [x] [GN-171] 2026-12-07 `baton check` validates the task map exactly as the queue does
- [x] [GN-172] 2026-12-07 Preflight before push: quick repo checks in the worktree, fixed by the same agent (after: GN-171)
- [x] [GN-170] 2026-12-07 Fix the flaky tests seen on 2026-12-07
- [x] [GN-173] 2026-12-07 Re-run failed CI jobs once; record flaky tests (after: GN-170)
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-173).
  Recommended: claude-code, opus, medium
- [x] [GN-176] 2026-12-07 One automatic fix round for a real CI failure (after: GN-172, GN-173)
- [x] [GN-174] 2026-12-07 Map guard: check every project map after each merge, repair the known shapes, alert otherwise (after: GN-171)
- [x] [GN-175] 2026-12-07 Left-open PRs stay mergeable; say when the queue waits on one (after: GN-174)
- [x] [GN-185] 2026-12-08 Preflight checks for Cairn
  Repo: Marcobm1/Cairn
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [x] [GN-184] 2026-12-08 Preflight checks for Town Hall ([Marcobm1/townhall#42](https://github.com/Marcobm1/townhall/pull/42))
  Repo: Marcobm1/townhall
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [x] [GN-186] 2026-12-08 Preflight checks for Honeypot Awareness
  Repo: Marcobm1/honeypot-awareness
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [x] [GN-187] 2026-12-08 Preflight checks for the personal website ([Marcobm1/marcobm1.github.io#2](https://github.com/Marcobm1/marcobm1.github.io/pull/2))
  Repo: Marcobm1/marcobm1.github.io
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-184-to-gn-187-preflight-in-the-other-repositories).
  Recommended: claude-code, sonnet, medium
- [x] [GN-183] 2026-12-08 Fix the flaky send-at-reset test seen on main's Windows run
  Spec and check: [merge-reliability.md](docs/merge-reliability.md#gn-183).
  Recommended: claude-code, sonnet, medium
- [x] [GN-196] 2026-12-09 Tests keep the host's global git hooks out of their temporary repos

### Agent security (SE)
- [x] [GN-191] 2026-12-09 Pre-push guard: pushes only to approved remotes, `baton guard` ([docs](docs/agent-guard.md))
- [x] [GN-192] 2026-12-09 Agent hooks and rules against the gitcopies.com lure: web content is data ([docs](docs/agent-guard.md#layer-2-the-agents-own-hooks-and-rules-gn-192))
- [x] [GN-194] 2026-12-09 Huo watches agent-guard: Telegram alert and `/machines` card (after: GN-191)
- [x] [GN-193] 2026-12-09 agent-guard inside the Docker sandboxes; Confirm leaves the open network
- [x] [GN-199] 2026-12-09 agent-guard lets `git config` reads and mere mentions of its paths through ([docs](docs/agent-guard.md#tuning-after-the-first-batch-gn-199-2026-12-09))
- [x] [GN-197] 2026-12-09 Rebuild both sandbox images and live-check GN-193 (after: GN-193) ([result](docs/agent-guard.md#live-check-gn-197-2026-12-09))
- [x] [GN-198] 2026-12-09 Decide whether All permissions also leaves the open network (after: GN-193): yes, as Confirm (GN-200)
- [x] [GN-200] 2026-12-09 All permissions leaves the open network: egress route plus the per-chat Open web switch (after: GN-198)
- [x] [GN-201] 2026-12-09 Live check GN-200 in an All permissions chat (after: GN-200)
- [x] [GN-195] 2026-12-09 Codex trusts the agent-guard hook (`/hooks`, done with Marco)
- [x] [GN-207] 2026-12-10 Run inbox Claude Code tasks in the Docker sandbox with the closed egress route

### Monitoring and alerts (MO)
- [x] [GN-189] 2026-12-09 Snooze a machine alert for a while from Telegram and `/machines`
- [x] [GN-190] 2026-12-09 Count a local model started outside Huo as known GPU use (after: GN-189)

### Workspace improvements (WS)
- [x] [WS-01] 2026-12-12 Page task history in SQLite and limit overview reads
- [x] [WS-02] 2026-12-12 Show all attention rows, timed requests and workspace search
- [x] [WS-03] 2026-12-12 Return only live fragments, revalidate unchanged views and slow idle local model checks
- [x] [WS-04] 2026-12-12 Measure live refresh traffic and add change notifications (after: WS-03)
- [x] [WS-05] 2026-12-12 Add a since-last-visit digest and project focus (after: WS-02)
- [x] [WS-06] 2026-12-12 Add chat review, handoff drafts, templates and queue previews (after: WS-05)
- [x] [WS-07] Evaluate agent recommendations on historical tasks (after: WS-06)
  Follow [phase 5](docs/huo-roadmap.md). Compare recommendations with a simple baseline on held-out tasks.
  Check sample size, uncertainty, quota freshness and permission constraints. Do not start agents.
  Recommended: codex, gpt-5.5, high
- [x] [WS-08] Show task execution history and evidence gaps (after: WS-07)
  Start phase 6 with recorded times, checks, review evidence and explicit gaps. Keep it read-only.
- [x] [WS-09] Validate execution signals against labelled examples (after: WS-08)
  Measure false positives and missed loops on labelled traces. Keep warnings advisory.
- [x] [WS-11] 2026-12-16 Give Chat a standalone page with collapsible history ([design](docs/design.md#standalone-chat)).

### Learn section (LE)
- [x] [LE-01] 2026-12-13 Load and validate course content
- [x] [LE-02] 2026-12-13 Learn pages: overview, subject, topic and parts (after: LE-01)
- [x] [LE-03] 2026-12-13 Glossary popovers and library pages (after: LE-02)
- [x] [LE-04] 2026-12-13 Inline checks, topic quiz and progress (after: LE-02)
- [x] [LE-05] 2026-12-13 Widgets in sandboxed frames (after: LE-02)
- [x] [LE-08] 2026-12-13 Reading checks and exercises corrected in the chat (after: LE-04)
- [x] [LE-09] 2026-12-13 Review queue with spaced repetition (after: LE-04)
- [x] [LE-12] 2026-12-13 Learn as its own place: Paper and Night tokens, fonts, shell and home
- [x] [LE-14] 2026-12-13 Reading mode on phone and PC
- [x] [LE-13] 2026-12-13 Seen and demonstrated progress, and the subject page (after: LE-12)
- [x] [LE-15] 2026-12-13 Quick search with Ctrl+K and short notices (after: LE-12)
  They replace LE-14's inline "Guardadas" (notes) and "Añadido al repaso" (term card).
  Recommended: claude-code, opus, medium
- [x] [LE-06] 2026-12-13 (Marco) Decide where `python run` code executes: option A, Docker sandbox on this PC ([why](docs/learning.md#where-python-run-code-executes-le-06-decided-2026-12-13))
- [x] [LE-07] 2026-12-13 Runnable Python blocks, in the Docker sandbox ([design](docs/learning.md#runnable-python-blocks-le-07-2026-12-13))
- [x] [LE-18] 2026-12-14 Shuffle the options of checks and topic tests in Learn
- [x] [LE-11] 2026-12-23 Let a check name its glossary terms (after: LE-09)
- [x] [LE-28] 2026-12-23 Readings: what is ready to read under the box, what he has read in a column beside it (after: LE-26)
- [x] [LE-29] 2026-12-23 Readings: the helper beside each one, and no section on what it changes for his own work (after: LE-28)
- [x] [LE-21] 2026-12-24 Read a part by sections, each a step (after: LE-20)
- [x] [LE-30] 2026-12-24 Readings: what just ended is shown as it ended ([why](learning.md#readings-le-26-2026-12-22)) (after: LE-29)
- [x] [LE-22] 2026-12-24 Python he writes, checked by tests he does not see ([how](learning.md#python-he-writes-le-22-2026-12-24)) (after: LE-07)
- [x] [LE-17] 2026-12-24 Live check: run his course's blocks in the sandbox with Docker up (after: LE-07)
- [x] [LE-31] 2026-12-24 Write the first python check blocks of his course (after: LE-22)

### Design system (DS)
- [x] [DS-01] 2026-12-13 (Marco) Graphite (#344) is dropped in favour of Paper and Night
- [x] [DS-02] 2026-12-13 Paper and Night on every page of Huo

### Team collaboration (TC)
- [x] [TC-01] 2026-12-15 Reconcile active objectives beyond the history limit
- [x] [TC-02] 2026-12-15 Serialize live refreshes and keep the latest state
- [x] [TC-03] 2026-12-15 Retry partial synthesis
- [x] [TC-04] 2026-12-15 Recover after restart
- [x] [TC-05] 2026-12-15 Save before notifying
- [x] [TC-06] 2026-12-15 Paginate and time history
- [x] [TC-07] 2026-12-15 Share idle streams
- [x] [TC-08] 2026-12-15 Append turns in place
- [x] [TC-09] 2026-12-15 Refresh status and models
- [x] [TC-10] 2026-12-15 Separate team navigation
- [x] [TC-11] 2026-12-15 Build council wizard
- [x] [TC-12] 2026-12-15 Explain team selection

### Level with T3 Code (TL)
- [x] [TL-01] 2026-12-20 A failed action stays in the app
  [Plan](docs/t3code-review-4.md#tl-01)
  Recommended: claude-code, opus, high
- [x] [TL-02] 2026-12-20 Chat Markdown that keeps up
  [Plan](docs/t3code-review-4.md#tl-02)
- [x] [TL-04] 2026-12-20 Overlays that move and phone sheets
  [Plan](docs/t3code-review-4.md#tl-04)
  Recommended: claude-code, opus, high
- [x] [TL-03] 2026-12-20 Build id and "New version, Reload"
- [x] [TL-08] 2026-12-20 The Ctrl+K palette becomes the action layer
- [x] [TL-05] 2026-12-20 GitHub reads that survive a blip
- [x] [TL-07] 2026-12-20 One stream helper with a silence watchdog
- [x] [TL-06] 2026-12-20 Sliding sign-in
- [x] [GN-229] 2026-12-20 Needs-you counts only pull requests still open
- [x] [TL-09] 2026-12-20 After a restart, finish the work
- [x] [TL-10] 2026-12-20 Boot check and rollback after a self-update
- [x] [TL-11] 2026-12-20 Read answers from the top; big pastes as documents
  [Plan](docs/t3code-review-4.md#tl-11)
  Recommended: claude-code, opus, high
- [x] [TL-12] 2026-12-20 Toasts that wait, Undo, tab state
- [x] [TL-13] 2026-12-20 A task cut by a restart goes on alone
- [x] [TL-14] 2026-12-20 Approvals say when they end; he sets how long
- [x] [TL-15] 2026-12-20 Named checks from the task page
- [x] [TL-16] 2026-12-20 Recurring tasks: templates, schedule
- [x] [TL-17] 2026-12-20 Recurring tasks: conditions and Run now (after: TL-16)
- [x] [TL-18] 2026-12-20 Nothing secret leaves for Telegram
  [Docs](docs/secret-scrub.md)
- [x] [TL-19] 2026-12-20 Telegram opens the exact chat; approvals close
- [x] [TL-20] 2026-12-20 Cold-cache chip and quota left in chat
  [Docs](docs/chat-cold-cache.md)
- [x] [TL-21] 2026-12-20 "Changes so far" on a running task
  [Docs](docs/live-changes.md)
- [x] [TL-22] 2026-12-20 Commits and PRs say what was done; red checks show why
  Commit body: the agent's Summary and Changes lines (1,500 characters at most) plus "Code +80 −10 · Tests +120"; PR body: Summary, Changes, Checks, then the prompt under `<details>`. Remove local absolute paths (`C:\Users\…`) first.
  Each failed check on the task page links to its job; "Show the end of the log" loads the masked 80 lines of `Hub.failed_logs` on demand.
  Check: a unit test of the text builder with a Windows path in the summary; a fragment test with a fake `failed_logs` and no call before the button is pressed.
  [Plan](docs/t3code-review-4.md#tl-22)
  Recommended: claude-code, opus, high

### Agents and orchestrator (AO)
- [x] [AO-01] 2026-12-20 A retry is told what the reviewer found
- [x] [AO-03] 2026-12-20 A running task reports progress and decisions
  [Plan](docs/agents-plan.md#ao-03)
- [x] [AO-04] 2026-12-20 A task asks him a question while it runs
  [Plan](docs/agents-plan.md#ao-04)
- [x] [AO-02] 2026-12-20 A follow-up resumes the agent's own session
  [Plan](docs/agents-plan.md#ao-02)
- [x] [AO-05] 2026-12-20 What each task cost
- [x] [AO-06] 2026-12-20 Who delivers working code (after: AO-05)
  [Plan](docs/agents-plan.md#ao-06)
- [x] [AO-24] 2026-12-20 Huo's STATUS.md merge never leaves a line without its task
  [Plan](docs/agents-plan.md#ao-24)
  Recommended: claude-code, opus, high
- [x] [AO-07] 2026-12-20 Plan first, approve on the phone (after: AO-02)
  [Plan](docs/agents-plan.md#ao-07)
- [x] [AO-09] 2026-12-20 Places per agent or model
  [Plan](docs/agents-plan.md#ao-09)
- [x] [AO-08] 2026-12-20 An agent asks for a worker; he approves
  A fenced `worker-request` block in a chat answer draws an Approve / Change / Deny card (chat, Needs you, Telegram) with the worker's real permissions; Approve creates the existing worker task.
  Check: a fake answer gives one card; a repeated id gives one task; the block in a worker's output does nothing; Stop with two workers cancels two.
  [Plan](docs/agents-plan.md#ao-08)
  Recommended: claude-code, opus, high
- [x] [AO-11] 2026-12-20 Send now without cutting the turn (Claude chats)
- [x] [AO-10] 2026-12-20 What it was allowed, and what it did
- [x] [AO-26] 2026-12-20 Huo makes the map fit before it opens the PR
  [Plan](docs/agents-plan.md#ao-26)
- [x] [AO-12] 2026-12-21 The lead may amend the plan, for real
- [x] [AO-14] 2026-12-21 An agent that keeps being refused is stopped
- [x] [AO-13] 2026-12-21 A goal ends on a check, not on the agent's word
- [x] [AO-23] 2026-12-27 Keep stacked notifications still under the pointer

### Shift left (SL)
- [x] [SL-01] 2026-12-20 Shift left in Huo: button, cards and log

### Huo 2.0 (HX)
- [x] [HX-01] 2026-12-21 Simplify chat controls and prompt ideas
- [x] [HX-02] 2026-12-21 Group navigation into four spaces (after: HX-01)
- [x] [HX-03] 2026-12-21 Group chat threads by project (after: HX-02)
- [x] [HX-09] 2026-12-21 Add reviewed handoff between agents (after: HX-03)
- [x] [HX-10] 2026-12-21 Pin and archive conversations
- [x] [HX-13] 2026-12-21 One-row phone composer, quieter answers
- [x] [HX-12] 2026-12-21 Chat approvals in Needs you
- [x] [HX-15] 2026-12-21 A new chat says where it will run
- [x] [HX-16] 2026-12-21 Long chats: no redraw of what did not change
- [x] [HX-22] 2026-12-21 Go back to before a message
  Recommended: claude-code, opus, high
- [x] [HX-21] Commit, push and PR from the panel
  [The workbench](docs/workbench.md).
- [x] [HX-23] A terminal in the folder
- [x] [HX-04] 2026-12-22 One conversation through delivery
- [x] [HX-05] 2026-12-22 Team controls beside the conversation
- [x] [HX-06] 2026-12-22 Context and comparison of answers
- [x] [HX-07] 2026-12-22 Supervision: replay of a run, findings with their events, an optional observer
- [x] [HX-08] 2026-12-22 Other spaces and performance
- [x] [HX-35] 2026-12-22 A chat opens at its very end
- [x] [AO-15] 2026-12-22 Race between agents, with a judge
- [x] [GN-214] 2026-12-22 Forbid other sites from framing Huo
- [x] [TC-13] 2026-12-22 Show live conversation
- [x] [HX-36] 2026-12-22 Find what was said, in a conversation and in all of them
- [x] [HX-37] 2026-12-22 The chat from the keyboard, with the list of its keys
- [x] [HX-38] 2026-12-22 The commands of a project, one press away in the chat
- [x] [HX-39] 2026-12-22 A chat in its own copy of the repository
- [x] [HX-40] 2026-12-22 The chat's folder and files in his editor
- [x] [HX-41] 2026-12-22 The chat's menu in groups, and notices that do not cover the message box
- [x] [HX-42] 2026-12-22 The diagrams of an answer, drawn
- [x] [HX-43] 2026-12-22 The queue on a phone takes half the room
- [x] [HX-44] 2026-12-22 A project command that prepares each new copy
- [x] [HX-45] 2026-12-22 Selecting, typing anywhere, earlier messages and reading aloud in the chat
- [x] [HX-46] 2026-12-22 A mark for each of his messages at the edge of a long conversation
- [x] [GN-234] 2026-12-22 Reading an agent's folder runs nothing of its git config
- [x] [GN-235] 2026-12-22 What is new in a repository and would make git run a program
- [x] [HX-47] 2026-12-22 A task in two lines
- [x] [HX-48] 2026-12-22 The machines page in rows
- [x] [HX-49] 2026-12-22 A task's page is the page
- [x] [HX-50] 2026-12-22 A new task is written as a message
- [x] [GN-236] 2026-12-22 Hooks named in the config, and what only looks like Git LFS
- [x] [GN-237] 2026-12-22 CI runs the rendered checks
- [x] [HX-51] 2026-12-22 A project's page is the page
- [x] [TC-17] 2026-12-22 Search team history (after: TC-10)
- [x] [TC-14] 2026-12-22 Explain time limits (after: TC-11)
- [x] [HX-52] 2026-12-22 Recurring tasks as rows with a switch
- [x] [LE-16] 2026-12-22 The continue card names the section he was in (after: LE-14)
- [x] [GN-238] 2026-12-22 A form sent twice makes one thing
- [x] [HX-53] 2026-12-22 A message brings other conversations, folders, pull requests and dropped files
- [x] [HX-54] 2026-12-22 Pictures and files stay with their message, open in a viewer and can be marked
- [x] [HX-55] 2026-12-22 What an answer names can be used
- [x] [HX-56] 2026-12-22 The panel shows, edits and gives away files
- [x] [HX-57] 2026-12-22 A model names each conversation
- [x] [HX-58] 2026-12-22 The list of conversations does what T3 Code's does
- [x] [HX-59] 2026-12-22 Huo's own notices, on each device
- [x] [HX-72] 2026-12-22 Search inside the files of a project
- [x] [HX-71] 2026-12-22 Terminal: search, split, keys, shell
- [x] [HX-73] 2026-12-22 Usage by period, with its own history and what it would cost by API
- [x] [HX-60] 2026-12-22 Writing: kept for later, into the turn, another at once, suggested, and a key noticed
- [x] [HX-74] 2026-12-22 Agents: version, update, on or off, models, what is first, speed
- [x] [HX-61] 2026-12-22 Subagents, each apart
- [x] [HX-66] 2026-12-22 Pull requests and issues of every repository
- [x] [HX-67] 2026-12-22 Watch a pull request from a chat; open one in its own copy
- [x] [HX-86] 2026-12-22 What he attaches reaches an agent in its container
- [x] [HX-62] 2026-12-22 What a conversation asks him
- [x] [HX-65] 2026-12-22 Branches, commits, any earlier turn and another base
- [x] [HX-76] 2026-12-22 A chat goes on after a restart, after a usage limit, and compacts by itself
- [x] [HX-70] 2026-12-22 Web view: point at an element, forward, console, sizes, light and dark, recent; an agent can drive it
- [x] [HX-63] 2026-12-22 Visuals an agent draws, in a closed frame; formulas
- [x] [HX-75] 2026-12-22 One settings page with search: language, type and widths, logs, processes, charts, storage
- [x] [HX-81] 2026-12-22 Change the shortcuts; F6 between areas; the missing keys
- [x] [HX-77] 2026-12-22 Phones: pair with a QR, list and close sessions, how to reach this computer
- [x] [HX-68] 2026-12-22 Projects from the page: add, clone, create, publish; what each one starts with; kept current
- [x] [HX-78] 2026-12-22 Other agents and the terminal in Huo's conversations
- [x] [LE-20] 2026-12-22 Today's session: a few questions with an end (after: LE-09)
  ([what it asks and why](learning.md#todays-session-le-20-2026-12-22)).
- [x] [HX-83] 2026-12-22 Reading aloud with a bar, starting over in a conversation, answers as files
- [x] [LE-19] 2026-12-22 One message a day when today's session is waiting (after: LE-09, LE-20)
  ([when it speaks](learning.md#a-reminder-a-day-le-19-2026-12-22)).
- [x] [LE-23] 2026-12-22 Review boxes of 90 and 180 days, and the cards that had left come back (after: LE-09)
  ([why](learning.md#review-queue-le-09-2026-12-13)).
- [x] [HX-82] 2026-12-22 On the phone: messages that wait for the connection, rows moved with a finger, screen and vibration
- [x] [HX-79] 2026-12-22 Scheduled: messages to a conversation, every so often, once, and when another program calls
- [x] [HX-80] 2026-12-22 Workflows he writes
- [x] [HX-69] 2026-12-22 One list of MCP servers for every agent
- [x] [HX-85] 2026-12-22 Share files and pictures from another app to a chat or a task
- [x] [LE-24] 2026-12-22 A helper on each part: explains with the text, hints at what is pending (after: LE-14, LE-08)
  ([what it knows and what is checked](learning.md#the-helper-le-24-2026-12-22)).
- [x] [LE-26] 2026-12-22 Readings: a paper or a post is explained, checked against its text and kept in a log (after: LE-24)
  ([what it does and what is checked](learning.md#readings-le-26-2026-12-22)).
- [x] [HX-64] 2026-12-22 Dictation, with the voice turned into text on this computer
- [x] [HX-84] 2026-12-22 A window or the screen in the message, with /capture
- [x] [HX-87] 2026-12-22 OpenCode opens without the plugins and servers of the folder
- [x] [HX-88] 2026-12-22 What he does with an answer, and how each message is
- [x] [HX-89] 2026-12-22 Git and pull requests: written before, stopped, read at ease
- [x] [HX-90] 2026-12-22 Copies: seen while they are prepared, and rules that clean them without losing anything
- [x] [HX-91] 2026-12-22 The list in his hands: done, groups, order, projects, moments and the weight
- [x] [HX-92] 2026-12-22 The message box: goals that wait, a whole handover, skills and models by name, files from outside
- [x] [HX-93] 2026-12-22 Agents, devices and look: what is wrong and how to put it right, the terminal, one that only looks, language, colours
- [x] [HX-95] 2026-12-23 An update that is told, and a page ready for its apps
- [x] [HX-98] 2026-12-23 Make the pages lighter to open
- [x] [HX-94] 2026-12-23 What is still open of the comparison with T3 Code
- [x] [HX-96] 2026-12-23 A desktop app for Windows with its own updates
- [x] [HX-97] 2026-12-23 An Android app with its own updates
- [x] [HX-105] 2026-12-23 What the window of the desktop app still lacks
- [x] [HX-106] 2026-12-23 Several versions of a simpler logo, for Marco to choose
- [x] [HX-109] 2026-12-23 Helpers that work by themselves
- [x] [HX-110] 2026-12-23 Helpers that propose, and he starts or dismisses (after: HX-109)
- [x] [HX-111] 2026-12-23 Six helpers to begin from (after: HX-110)
- [x] [HX-114] 2026-12-23 Run the tests with the clock ahead
- [x] [HX-116] 2026-12-23 Tell him when a helper has proposed something by itself
- [x] [HX-99] 2026-12-23 Test each update in a copy apart (Marco said yes)
- [x] [HX-125] 2026-12-24 One word and one colour for "it works", and three small defects
- [x] [HX-126] 2026-12-24 One frame for every page: the strip of his places and the list of his conversations
- [x] [HX-127] 2026-12-24 One inbox: what finished, what waits, what the helpers found (after: HX-126)
- [x] [HX-131] 2026-12-24 What his own log said: streams end with the server, a refusal of git is an answer, the watch of the remotes goes on ([handoff](huo-2-handoff.md))
- [x] [HX-136] 2026-12-24 While Huo serves, its connections to the database are used again ([numbers](performance.md#the-same-connection-again-hx-136-2026-12-24))
- [x] [HX-135] 2026-12-24 The words of a page: found by halves, once for each language ([numbers](performance.md#the-words-of-a-page-hx-135-2026-12-24))
- [x] [HX-134] 2026-12-24 A helper that is there is changed from the chat, on a card with an undo (after: HX-123)
- [x] [HX-133] 2026-12-24 Where he is: the name of a long page goes up to the bar, and on a phone every page has one ([why](design.md#where-he-is-hx-133-2026-12-24))
- [x] [HX-128] 2026-12-24 Write from Telegram to a chat or a helper (after: HX-127)
- [x] [HX-138] 2026-12-24 How a repository stands is asked with fewer git programs ([numbers](performance.md#how-a-repository-stands-hx-138-2026-12-24))
- [x] [HX-137] 2026-12-24 The tests of an update take half the time or less ([numbers](testing.md#what-each-test-begins-with-hx-137-2026-12-24)) (after: HX-99)
- [x] [HX-139] 2026-12-24 Projects has only the projects; what repeated the inbox is gone ([what went where](inbox.md#projects-has-only-the-projects-hx-139-2026-12-24))
- [x] [HX-132] 2026-12-24 A voice message to the bot is written down here, and goes when he presses ([how](telegram-write.md#with-his-voice-hx-132-2026-12-24)) (after: HX-128)
- [x] [HX-140] 2026-12-24 Secrets of a project, kept by Windows and given to its tasks
- [x] [HX-141] 2026-12-24 An update runs again one by one the tests that failed
- [x] [HX-142] 2026-12-26 Refine the shared conversation list, composer, project marks and mobile controls
- [x] [HX-143] 2026-12-26 Start model debates in chat and read the conclusion there
- [x] [HX-144] 2026-12-27 Compact the shared workspace and load conversation details on demand
- [x] [HX-145] 2026-12-27 Browse models and connect accounts from a wider workspace
- [x] [HX-146] 2026-12-31 Let [long debates](townhall.md#long-debates-hx-146-2026-12-31) run whole and move to the current Town Hall
- [x] [HX-147] 2026-12-31 Verified a [two-round debate](townhall.md#hx-147-live-check) with Codex and OpenCode (after: HX-146)

### Workspace experience (UX)
- [x] [UX-01] 2026-12-27 Keep drafts when switching providers
- [x] [UX-02] 2026-12-27 Compare PC and sandbox sessions
- [x] [UX-03] 2026-12-27 Unify task and debate pickers
- [x] [UX-04] 2026-12-27 Refine chat tools and diffs
- [x] [UX-05] 2026-12-27 Align mobile and keyboard controls
- [x] [UX-06] 2026-12-27 Check layout and latency

### Client pilot (HF)
- [x] [HF-01] 2026-12-27 [Verify the public fork's ancestry and disable inherited workflows](huo-fork/pilot.md)
- [x] [HF-02] 2026-12-27 [Measure the existing client in six browser configurations](huo-fork/baseline.md)
- [x] [HF-03] 2026-12-27 [Build the isolated web sample and verify the original controls](huo-fork/pilot.md)
- [x] [HF-04] 2026-12-27 [Switch saved conversations without losing local drafts or position](huo-fork/pilot.md)
- [x] [HF-05] 2026-12-27 [Match neutral colour and type roles and add Huo palettes](huo-fork/appearance.md)
- [x] [HF-06] 2026-12-27 Port shared controls and compare visual states (after: HF-05)
- [x] [HF-07] 2026-12-27 Build the [single workspace frame](huo-fork/frame.md) in the read-only pilot (after: HF-06)
- [x] [HF-08] 2026-12-27 Port history rows and previews in the [read-only pilot](huo-fork/history.md) (after: HF-07)
- [x] [HF-09] 2026-12-27 Port workspace commands and routes (after: HF-07)
- [x] [HF-10] 2026-12-27 Port adaptive details and child views (after: HF-08, HF-09)
- [x] [HF-11] 2026-12-27 Port the conversation timeline (after: HF-10)
- [x] [HF-12] 2026-12-27 Port the work log and rich output (after: HF-11)
- [x] [HF-13] 2026-12-28 Port the composer and drafts (after: HF-10)
- [x] [HF-14] 2026-12-28 Port models and reasoning (after: HF-13)
- [x] [HF-15] 2026-12-28 Port account readiness (after: HF-14)
- [x] [HF-16] 2026-12-28 Port live reads and recovery (after: HF-12, HF-13, HF-15)
- [x] [HF-17] 2026-12-28 [Review requests and stop replies in the pilot](huo-fork/decisions.md) (after: HF-16)
- [x] [HF-18] 2026-12-28 [Send, queue and resume](huo-fork/turns.md) in the isolated client (after: HF-17)
- [x] [HF-19] 2026-12-29 [Files, voice and sharing](huo-fork/media.md) in the client pilot (after: HF-18)
- [x] [HF-20] 2026-12-29 [Start a debate from chat in the pilot](huo-fork/debates.md)
- [x] [HF-21] 2026-12-29 Connect [workers and lineage](huo-fork/lineage.md) in the pilot
- [x] [HF-22] 2026-12-29 Rehearse [signed-in chat and rollback](huo-fork/integration.md) in a disposable copy
- [x] [HF-23] 2026-12-29 Bring [files and search](huo-fork/files.md) to the pilot
- [x] [HF-24] 2026-12-29 Bring [changes and review](huo-fork/review.md) to the pilot
- [x] [HF-25] 2026-12-29 Bring [Git and worktrees](huo-fork/git.md) to the pilot
- [x] [HF-26] 2026-12-29 Bring [pull requests and issues](huo-fork/pulls.md) to the pilot
- [x] [HF-27] 2026-12-29 Bring the [terminal drawer](huo-fork/terminal.md) to the pilot
- [x] [HF-28] 2026-12-29 Bring [browser previews](huo-fork/browser.md) to the pilot
- [x] [HF-29] 2026-12-29 [Project home, task maps, repository defaults and key controls](huo-fork/projects.md)
- [x] [HF-30] 2026-12-29 [Inbox, shared decisions and notification links](huo-fork/inbox.md)
- [x] [HF-31] 2026-12-29 [Task history, queue ordering and replay](huo-fork/tasks.md)
- [x] [HF-32] 2026-12-29 Bring [helpers and notes](huo-fork/helpers.md) to the pilot (after: HF-30, HF-31)
- [x] [HF-33] 2026-12-29 Bring [debate history and teams](huo-fork/town-hall.md) to the pilot (after: HF-20, HF-31)
- [x] [HF-34] 2026-12-30 Bring [schedules and workflows](huo-fork/schedules.md) to the pilot (after: HF-31)
- [x] [HF-35] 2026-12-30 [Bring Learn and Readings to the pilot](huo-fork/learning.md) (after: HF-29)
- [x] [HF-36] 2026-12-31 [Bring settings and access to the pilot](huo-fork/settings.md) (after: HF-22)
- [x] [HF-37] 2026-12-31 [Bring usage, models and ranking to the pilot](huo-fork/usage.md) (after: HF-36)
- [x] [HF-38] 2026-12-31 [Bring machines and tools to the pilot](huo-fork/machines.md) (after: HF-36)
- [x] [HF-39] 2026-12-31 Integrate the pilot with the [Windows wrapper](huo-fork/windows.md) (after: HF-22, HF-36)
- [x] [HF-40] 2026-12-31 [Rehearse Android and PWA integration](huo-fork/mobile.md) (after: HF-22, HF-36)
- [x] [HF-41] 2026-12-31 [Audit the pilot against the feature inventory](huo-fork/parity.md) (after: HF-25, HF-26, HF-27, HF-28, HF-32, HF-33, HF-34, HF-35, HF-37, HF-38)
- [x] [HF-42] 2026-12-31 [Rehearse a reversible pilot release candidate](huo-fork/release.md) (after: HF-39, HF-40, HF-41)
- [x] [HF-43] 2026-12-31 [Prepare an opt-in pilot for owner review](huo-fork/owner.md) (after: HF-42)
