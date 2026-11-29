---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Attach documents: text, code and PDF"
updated: 2026-11-29
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-11-29: CH-03: the agent's plan shows above the composer, folded to one line, for all four agents and local models ([how](docs/agents-chat.md#the-plan-panel-ch-03-2026-11-29)).
- 2026-11-29: CH-11: write your own tools for local models; three worked examples and a Tools page ([guide](docs/build-your-own-tool.md)).
- 2026-11-29: Tasks can run in a work folder without a repository; the task records which files changed ([how](docs/work-folders.md)).
- 2026-11-29: The chat can work in folders outside a repository, listed in `BATON_WORK_FOLDERS` ([how](docs/agents-chat.md#work-folders-a-chat-outside-any-repository-2026-11-29)).
- 2026-11-29: CH-10: the local model's tools come from a registry; one that writes or runs commands cannot be added without asking the owner ([how](docs/local-harness.md#how-a-tool-is-defined-ch-10-2026-11-29)).
- Earlier work: [docs/history.md](docs/history.md).

## Next
### Chat (CH)
- [x] [CH-01] 2026-11-29 Plan the chat improvement project
- [x] [CH-02] 2026-11-29 Message while the agent works: queue and Send now (after: CH-01)
- [x] [CH-03] 2026-11-29 Plan panel above the composer (after: CH-02)
- [ ] [CH-04] Context meter for agents and "Compact and continue" (after: CH-02)
  [Plan](docs/chat-plan.md#ch-04-context-meter-and-compact-and-continue). Verify: one continuous thread after compacting; a failure leaves the old session attached.
  Recommended: claude-code, opus, high
- [ ] [CH-05] Goal: keep going, with limits (after: CH-04)
  [Plan](docs/chat-plan.md#ch-05-goal-keep-going-with-limits). Verify: cap respected, every stop condition, counter visible, nothing sent after close.
  Recommended: claude-code, opus, high
- [ ] [CH-06] Step for you: a card for what only Marco can do (after: CH-10)
  [Plan](docs/chat-plan.md#ch-06-step-for-you). Verify: Baton never runs the step; Copy, Done and Skip are saved with the thread.
  Recommended: claude-code, opus, medium
- [ ] [CH-07] Workers from the chat, as tasks in the queue (after: CH-03)
  [Plan](docs/chat-plan.md#ch-07-workers-from-the-chat). Verify: the worker appears in Tasks linked to the thread and its summary returns to it.
  Recommended: claude-code, opus, high
- [ ] [CH-08] Attach documents: text, code and PDF (after: CH-01)
  [Plan](docs/chat-plan.md#ch-08-attach-documents). Verify: type checked by content, size and budget limits, PDF text read locally.
  Recommended: claude-code, opus, medium
- [ ] [CH-09] Notes that carry over, global and per project (after: CH-08)
  [Plan](docs/chat-plan.md#ch-09-notes-that-carry-over). Verify: nothing is written without a click; a proposed note can be accepted, edited or discarded.
  Recommended: claude-code, opus, medium
- [x] [CH-10] 2026-11-29 Tool registry for the local harness (after: CH-01)
- [x] [CH-11] 2026-11-29 Tools folder and a guided first tool (after: CH-10)
  [Plan](docs/chat-plan.md#ch-11-tools-folder-and-a-guided-first-tool). Verify: a user tool is off until enabled, gets no secrets, has a time limit and asks before writing.
  Recommended: claude-code, opus, high
- [ ] [CH-12] See the loop: each round shown as it happens (after: CH-10)
  [Plan](docs/chat-plan.md#ch-12-see-the-loop). Verify: the view matches what was sent and returned, with secrets never shown.
  Recommended: claude-code, sonnet, medium
- [ ] [CH-13] Message while a local model works (after: CH-02)
  [Plan](docs/chat-plan.md#ch-13-message-while-a-local-model-works). Verify with the fake llama server: order kept, nothing sent after Stop.
  Recommended: claude-code, opus, medium
### General (GN)
- [x] [GN-61] 2026-11-29 (Marco) Decide how chat and tasks work in a folder outside a repository
- [x] [GN-62] 2026-11-29 Chat in work folders outside a repository (after: GN-61)
- [x] [GN-63] 2026-11-29 Tasks in a work folder, without a repository (after: GN-62)
  [Idea 7](docs/ideas.md#7-work-in-a-folder-that-is-not-a-repository-chat-and-tasks), option 1: Claude Code, Codex and Gemini only,
  one at a time per folder, with a record of the files that changed. Verify with a fake agent: no git commands run, the record is right.
  Recommended: claude-code, opus, high
- [x] [GN-01] 2026-11-25 Hardening Phases 1–3
- [x] [GN-02] 2026-11-25 Isolated Docker container for the All permissions mode
- [x] [GN-03] 2026-11-25 (Marco) Verify Phases 1–3 on Windows, enable the access key and build the sandbox image
- [x] [GN-04] 2026-11-25 Agents chat for OpenCode, Claude Code and Codex, with tools
- [x] [GN-05] 2026-11-25 Monitoring for other computers and servers, and alerts
- [x] [GN-06] 2026-11-26 Hardening Phase 4: open-source release cleanup
- [x] [GN-07] 2026-11-26 UX-1: Global UI decluttering and layout fixes
- [x] [GN-08] 2026-11-26 UX-2: Remodel Projects and Tasks views with automatic git diff stats
- [x] [GN-09] 2026-11-26 UX-3: Structured agent reports, image gallery and Telegram photo
- [x] [GN-10] 2026-11-26 (Marco) Configure the Telegram bot, owner tag and chat scratch folder, and test notifications
- [x] [GN-11] 2026-11-26 Chat-1: Persistent chat history, better Markdown, sticky scroll, regenerate and edit
- [x] [GN-12] 2026-11-26 Chat-2: Tool grouping, Chat-to-Task bridge and Telegram approval alerts
- [x] [GN-13] 2026-11-26 Chat-3: Image attachments, system prompt presets and context meter
- [x] [GN-14] 2026-11-26 Local model tool-calling harness in `/chat`
- [x] [GN-15] 2026-11-26 UI-0: Fix invisible buttons and the always-visible "Convert to task" link
- [x] [GN-16] 2026-11-26 UI-1: Near-black dark theme
- [x] [GN-17] 2026-11-26 UI-2: Full-height `/chat` layout like Claude Code desktop
- [x] [GN-18] 2026-11-26 UI-3: Composer as the control centre
- [x] [GN-19] 2026-11-26 UI-4: Claude Code-style messages
- [x] [GN-20] 2026-11-27 UI-5: One chat component for local models and agents
- [x] [GN-21] 2026-11-26 Fix the flaky Windows test in `tests/test_models.py`
- [x] [GN-22] 2026-11-27 Local SearXNG running on Marco's PC, `web_search` verified
- [x] [GN-23] 2026-11-27 UI-6: `/chat` polish after review
- [x] [GN-24] 2026-11-27 UI-8: Claude Code desktop look across the whole app, sidebar rail and mobile PWA
- [x] [GN-25] 2026-11-27 Multi-CLI Docker sandbox for All permissions in `/chat`
- [x] [GN-26] 2026-11-27 Town Hall dynamic 2–4 participant picker with live provider quotas
- [x] [GN-27] 2026-11-27 Interactive per-project task map
- [x] [GN-28] 2026-11-27 TM-1: Task map layout scaling
- [x] [GN-29] 2026-11-28 UI-7: Visual smoke test for /chat (screenshots + button contrast)
- [x] [GN-33] 2026-11-28 TM-4: Dependency-aware runner & safe chain execution ("Queue up to here")
- [x] [GN-30] 2026-11-29 Sync task-map instructions to Cairn
- [x] [GN-41] 2026-11-29 Sync task-map instructions to honeypot-awareness
- [ ] [GN-42] Sync task-map instructions to townhall
  Copy the task-map bullet and the "Keep it short" bullet into
  [AGENTS.md](https://github.com/Marcobm1/townhall/blob/main/AGENTS.md) and verify groups, IDs,
  dependency suffixes and subtask indentation.
  Repo: Marcobm1/townhall
  Recommended: codex, gpt-6.2-sol, low
- [ ] [GN-43] Sync task-map instructions to proyectos
  Copy the task-map bullet and the "Keep it short" bullet into
  [AGENTS.md](https://github.com/Marcobm1/proyectos/blob/main/AGENTS.md) and verify groups, IDs,
  dependency suffixes and subtask indentation.
  Repo: Marcobm1/proyectos
  Recommended: codex, gpt-6.2-sol, low
- [ ] [GN-46] Make Chat settings editable and enable full-permission Windows workspace edits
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
- [x] [GN-47] 2026-11-29 Rescue PR #99: Town Hall audit and its follow-up tasks
- [x] [GN-58] 2026-11-29 Stop background work from failing silently (after: GN-47)
- [ ] [GN-59] Town Hall: drop finished sessions from memory and run schedules like live sessions (after: GN-47)
  [Audit, section 2](docs/townhall-audit-2026-11-28.md#2-town-hall-session-lifecycle--scheduled-sse-parity-gn-59): evict finished entries
  from `TownHallService._active`, and start due schedules through `start_session()` so they show live
  progress, count as active, can be cancelled and do not block the minute tick.
  Verify: tests in `tests/test_townhall.py` for eviction and for a scheduled run that streams and cancels.
  Recommended: codex, gpt-6.2-sol, medium
- [ ] [GN-60] Task map: accept leading blank lines in the Markdown drawer, keep the stream open (after: GN-47)
  [Audit, section 3](docs/townhall-audit-2026-11-28.md#3-task-map-tabmap-markdown-drawer--sse-stream-resilience-gn-60): strip leading blank
  lines before the strict `## Next` check, and keep the last project snapshot when a refresh fails.
  Verify: tests in `tests/test_task_map.py`.
  Recommended: codex, gpt-6.2-sol, low
- [x] [GN-48] 2026-11-29 Rescue PR #91: Town Hall resilience, guest filtering and live SSE UX
- [ ] [GN-49] Retry: make the pages faster, with before/after timings
  Two OpenCode attempts failed on 2026-11-25 (exit code 1) and nobody retried. Measure first (page load,
  `/api` response times, static asset size), fix the slowest parts, and report a before/after table.
  Recommended: claude-code, opus, medium
- [ ] [GN-50] Remove leftover task worktrees and stop leaving them behind
  `~/.baton/worktrees` holds 28 folders from finished, failed and cancelled tasks (all clean on 2026-11-29).
  Find which task endings skip the cleanup, fix them with a test, and add a safe prune for existing ones
  (only clean worktrees whose task is finished).
  Recommended: codex, gpt-6.2-sol, medium
- [x] [GN-31] 2026-11-28 TM-2: Task map commit coalescing, 3-way conflict merge & live SSE sync
- [x] [GN-32] 2026-11-28 TM-3: Task map ergonomics (context menus, keyboard/deep-links, Kanban board view, editable STATUS.md drawer)
- [x] [GN-34] 2026-11-27 (Marco) Try `web_search` from `/chat` with a local model
- [x] [GN-35] 2026-11-28 (Marco) Build the agents sandbox image and sign in the CLIs for All permissions
- [x] [GN-36] 2026-11-28 (Marco) Decide the layout of the local chat without models
- [x] [GN-37] 2026-11-28 (Marco) Install Huo as a PWA on your phone over Tailscale
- [x] [GN-38] 2026-11-28 (Marco) Live smoke check of Claude Code and Codex in `/chat` (Confirm approvals + resume)
- [x] [GN-39] 2026-11-28 (Marco) Send a first real Gemini task from Baton
- [x] [GN-40] 2026-11-28 (Marco) Live smoke checks: two queued tasks on one repo and a blocked card
- [x] [GN-44] 2026-11-28 Review the project map and Kanvas integration
- [x] [GN-45] 2026-11-29 (Marco) Review the Map-first plan and decide whether to prototype Kanvas (after: GN-44)
- [x] [GN-51] 2026-11-29 RV-A: Reliability after the general review
- [x] [GN-52] 2026-11-29 RV-B: Map as the first view of every project, with a one-row header (after: GN-51)
- [x] [GN-53] 2026-11-29 RV-C: Visual cleanup across the app (after: GN-52)
- [ ] [GN-57] RV-C2: Remaining copy and language clean-up (after: GN-53)
  Left out of RV-C: symbols drawn by scripts (`task-map.js`, `chat-common.js`), task messages and quota
  errors stored in English, the cryptic refresh line on Quotas, the long statistics column on Ranking,
  13 help texts over 160 characters, and Town Hall session status and mode shown untranslated.
  Recommended: claude-code, opus, medium
- [x] [GN-54] 2026-11-29 RV-D: Reorganise the Town Hall page (after: GN-53)
- [x] [GN-55] 2026-11-29 RV-E: Trim STATUS.md and warn about its size in `baton check` (after: GN-54)
- [ ] [GN-56] Bring three Kanvas ideas to the native map (after: GN-52)
  [Kanvas decision, point 4](docs/review-2026-11-29.md#kanvas): upstream/downstream highlighting, group and state filters, long arrows routed around cards.
  Recommended: claude-code, opus, medium

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-11-29 (Marco): Baton may give a terminal agent a tool of its own through MCP. The first one only shows Codex's plan; a tool that does something needs a new decision ([docs/security.md](docs/security.md)).
- 2026-11-29 (Marco): agents may work outside a repository, on his whole Desktop, in chat (Confirm mode) and in tasks; he was told that nothing there can be undone and that the Desktop holds every clone and its `.env`.
- 2026-11-29 (Marco): in the chat project's tools block, Claude writes the example tools and explains them; Marco does not write them as exercises.
- 2026-11-29 (Marco): the next large project is the chat ([plan](docs/chat-plan.md)): driving long work, documents and notes, and his own tools. Memory is never written without his click.
- 2026-11-29: `STATUS.md` keeps one line per finished task, decision and log entry, and the last 8 log lines. Detail goes to the linked doc; older entries go to [docs/history.md](docs/history.md).
- 2026-11-29 (Marco): after the [general review](docs/review-2026-11-29.md), a consolidation pass (RV-A…RV-E) comes before new sections. The map is the first view of every project; Kanvas's renderer is not adopted.
- 2026-11-28: Map edits are grouped within 1.5 seconds, guarded by the blob SHA, and retried once when they merge by ID ([docs/project-detail.md](docs/project-detail.md)).
- 2026-11-27 (Marco): The task map lives in `STATUS.md` under `## Next` (groups, IDs, `(after: …)`, indented subtasks). No stored coordinates; progress counts top-level tasks only.
- 2026-11-27 (Marco): Town Hall takes 2–4 participants with none pre-selected; the consensus guest is optional ([docs/townhall.md](docs/townhall.md)).
- 2026-11-27 (Marco): Deliberation lives in `Marcobm1/townhall`, pinned by commit in `pyproject.toml`. Sessions are read-only in disposable worktrees.
- 2026-11-27 (Marco): **All permissions** in `/chat` runs each CLI in a disposable hardened container with its own auth volume. Baton never reads, stores or forwards credentials ([docs/agents-chat.md](docs/agents-chat.md)).
- 2026-11-27 (Marco): The visible brand is **Huo**. The package, CLI, `BATON_*` variables, `~/.baton` and the scheduled task keep the Baton name.
- 2026-11-27: Chat tool rows are saved with each turn, clipped, and never with the output of anything touching an `.env` file.
- 2026-11-26 (Marco): The UI reference is the Claude Code desktop app, with a near-black dark theme ([docs/design.md](docs/design.md)).
- 2026-11-26: The local tool harness is opt-in per conversation. Writes, commands and `.env` reads always need Allow or Deny ([docs/local-harness.md](docs/local-harness.md)).
- 2026-11-25: Claude Code, Codex and Gemini tasks merge without review; OpenCode and local models are reviewed first ([docs/auto-merge.md](docs/auto-merge.md), [docs/security.md](docs/security.md)).

## Log
- 2026-11-29 (claude-code): Codex now shows a plan: Baton gives it an `update_plan` tool through a one-tool MCP server and reads the steps from the call Codex reports. Checked against the real app-server.
- 2026-11-29 (claude-code): CH-03 with the real agents: Claude Code's plan works; Gemini's comes as an `update_steps` tool call (now read); Codex's models have no plan tool today, so no plan appears there.
- 2026-11-29 (claude-code): CH-03: plan panel above the composer for every agent, saved with the thread. Checked on the PC: Codex's `turn/plan/updated`, and Claude Code needing `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`.
- 2026-11-29 (claude-code): The record of a folder task now works on a whole Desktop (900,000 files): `os.scandir`, one digest per directory, Unity caches left out. Found by the first real task.
- 2026-11-29 (claude-code): CH-11: the owner's own tools for local models in `~/.baton/tools`, read without running, off until turned on at `/tools`, run in their own process; three explained examples.
- 2026-11-29 (claude-code): GN-63: tasks in a work folder run in the folder itself with Claude Code, Codex or Gemini: no git, no undo, and a record of the files created, changed and deleted.
- 2026-11-29 (claude-code): Work folders (`BATON_WORK_FOLDERS`) for the chat: Confirm mode only, a notice that nothing can be undone, not offered to Town Hall. Tasks there are GN-63.
- 2026-11-29 (claude-code): Recorded Marco's request to work outside a repository (idea 7) with its options and risks; GN-61 holds the two decisions it needs.
