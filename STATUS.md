---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Make Chat settings editable and enable full-permission Windows workspace edits"
updated: 2026-11-30
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-11-30: CH-13: messages written while a local model works wait in a queue; with tools, Send now joins the running loop at its next round ([how](docs/local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).
- 2026-11-30: CH-12: with Loop on, the local chat shows each round as it happens: what was sent, what the model asked for, what tools gave back, tokens ([how](docs/local-harness.md#see-the-loop-ch-12-2026-11-30)).
- 2026-11-30: CH-07: a plan item or an answer can be sent to a worker, a task of the queue linked to the conversation; its result comes back as a card ([how](docs/agents-chat.md#workers-from-the-chat-ch-07-2026-11-30)).
- 2026-11-30: CH-06: an agent hands over a step only Marco can do as a card with Copy, Done and Skip; Huo never runs it ([how](docs/agents-chat.md#step-for-you-ch-06-2026-11-30)).
- 2026-11-29: CH-05: a chat message can be a goal: the agent is told to continue up to a cap, with every way out listed ([how](docs/agents-chat.md#a-goal-keep-going-with-limits-ch-05-2026-11-29)).
- Earlier work: [docs/history.md](docs/history.md).

## Next
### Chat (CH)
- [x] [CH-01] 2026-11-29 Plan the chat improvement project
- [x] [CH-02] 2026-11-29 Message while the agent works: queue and Send now (after: CH-01)
- [x] [CH-03] 2026-11-29 Plan panel above the composer (after: CH-02)
- [x] [CH-04] 2026-11-29 Context meter for agents and "Compact and continue" (after: CH-02)
- [x] [CH-05] 2026-11-29 Goal: keep going, with limits (after: CH-04)
- [x] [CH-06] 2026-11-30 Step for you: a card for what only Marco can do (after: CH-10)
- [x] [CH-07] 2026-11-30 Workers from the chat, as tasks in the queue (after: CH-03)
- [x] [CH-08] 2026-11-29 Attach documents: text, code and PDF (after: CH-01)
- [x] [CH-09] 2026-11-29 Notes that carry over, global and per project (after: CH-08)
- [x] [CH-10] 2026-11-29 Tool registry for the local harness (after: CH-01)
- [x] [CH-11] 2026-11-29 Tools folder and a guided first tool (after: CH-10)
- [x] [CH-12] 2026-11-30 See the loop: each round shown as it happens (after: CH-10)
- [x] [CH-13] 2026-11-30 Message while a local model works (after: CH-02)
- [x] [CH-14] 2026-11-30 Check CH-07, CH-12 and CH-13 with the real agents and a local model (after: CH-13)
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
- [x] [GN-42] 2026-11-30 Sync task-map instructions to townhall
- [x] [GN-43] 2026-11-30 Sync task-map instructions to proyectos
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
- [ ] [GN-65] (Marco) Sign in Claude Code, Codex and Gemini inside the sandbox
  The image `baton-agents-sandbox:latest` was built on the PC on 2026-11-30, but no CLI has an auth
  volume yet (GN-35 was ticked without them). Run `baton sandbox-login claude-code`, then `codex`
  and `gemini`, from the Baton folder. Verify: All permissions is enabled for that agent in `/chat`.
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
- [ ] [GN-64] Keep STATUS.md from growing: archive finished tasks and old decisions
  On 2026-11-30 STATUS.md was 17.6 KB: `## Next` 9.7 KB, 5.9 KB of it finished tasks (70 done, 7 open); `## Decisions`
  4.2 KB with no cap. Log and Done recently are already capped. Rule: what only grows does not stay in the file every agent reads.
  Move finished tasks to `docs/tasks-done.md`; `(after: …)` and progress counts keep working with archived IDs (Baton reads
  the archive, agents do not). Keep only the decisions that shape daily work (Marco confirms the list); the rest go to
  `docs/decisions.md`, linked from their topic docs. Add `baton status compact` to move whatever passes the caps, warn per
  section in `baton check`, lower `MAX_BYTES` to about 10 KB, and update the rule in AGENTS.md here, in townhall and in proyectos.
  Verify: tests for compact, archived dependencies and progress; Baton's STATUS.md at 6–8 KB after one run.
  Recommended: claude-code, opus, medium

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-11-30 (Marco): the local chat's queue lives in the page; with tools, Send now joins the running loop through an inbox on the run ([how](docs/local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).
- 2026-11-30: a chat worker is an ordinary task linked to its conversation; its result reaches the chat's agent only through the composer, after a click ([how](docs/agents-chat.md#nothing-reaches-the-agent-by-itself)).
- 2026-11-30 (Marco): CLI agents hand over a step as a `step-for-you` block in their answer, not through a tool of Baton's; a local model uses a `step_for_you` tool ([how](docs/agents-chat.md#step-for-you-ch-06-2026-11-30)).
- 2026-11-29: a chat goal uses Baton's own loop for the four agents, not Codex's `thread/goal`: one cap in turns and the same ways out for all. An approval the owner answers does not stop it; an unanswered one does ([why](docs/agents-chat.md#why-not-the-agents-own-goals)).
- 2026-11-29: "Compact and continue" uses each agent's own compaction, in the same session, and only on a click. The handoff brief of the plan was not built: all four agents compact by themselves ([why](docs/agents-chat.md#compacting)).
- 2026-11-29: A note is sent to conversations only as Marco last saved it. A notes file changed outside Baton waits until he accepts it; agents can only propose ([docs/security.md](docs/security.md)).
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
- 2026-11-30 (claude-code): GN-46: Docker runs again on the PC; agents image built; a container edits Windows files, and git now works in a mounted repo (`safe.directory` for `/workspace` only). Added GN-65 (Marco): sign in the CLIs in the sandbox.
- 2026-11-30 (claude-code): GN-46, part 1: model and effort change between turns in the agents chat, marked by a line that survives a reload; All permissions says what is missing. Mode switch to do ([docs](docs/agents-chat.md)).
- 2026-11-30 (claude-code): Added GN-64: a plan to keep STATUS.md from growing (archive finished tasks and old decisions, `baton status compact`).
- 2026-11-30 (claude-code): GN-43: the proyectos hub's AGENTS.md has Baton's task-map and keep-it-short rules, in Spanish (Marcobm1/proyectos#5).
- 2026-11-30 (claude-code): GN-42: townhall's AGENTS.md has Baton's task-map and keep-it-short rules; its STATUS.md now passes `baton check` with no long lines (Marcobm1/townhall#5).
- 2026-11-30 (claude-code): CH-14: checked on the PC with Codex and Inkling 2 Mini: a worker from the chat and its result given to the agent, the loop with real tokens and cache, Send now with and without tools. Loop speeds use the page's decimal comma.
- 2026-11-30 (claude-code): CH-13: a queue in the local chat (sent when the answer ends, held after Stop or an error) and Send now: steered into the harness loop with tools, stop-and-send without. Locked coloured chips keep readable contrast. The chat plan is complete.
- 2026-11-30 (claude-code): CH-12: a Loop chip in the local chat streams each harness round (sent, answered, returned, tokens), built from what is really sent; not saved. `secret_values` now includes the GitHub token, which `gh auth token` can supply.
