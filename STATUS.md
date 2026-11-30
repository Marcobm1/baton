---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Keep STATUS.md from growing: archive finished tasks and old decisions"
updated: 2026-11-30
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-11-30: GN-56: the map tells upstream from downstream, filters by group and state, and routes long arrows around cards ([how](docs/project-detail.md#three-ideas-from-kanvas-gn-56-2026-11-30)).
- 2026-11-30: CH-13: messages written while a local model works wait in a queue; with tools, Send now joins the running loop at its next round ([how](docs/local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).
- 2026-11-30: CH-12: with Loop on, the local chat shows each round as it happens: what was sent, what the model asked for, what tools gave back, tokens ([how](docs/local-harness.md#see-the-loop-ch-12-2026-11-30)).
- 2026-11-30: CH-07: a plan item or an answer can be sent to a worker, a task of the queue linked to the conversation; its result comes back as a card ([how](docs/agents-chat.md#workers-from-the-chat-ch-07-2026-11-30)).
- 2026-11-30: CH-06: an agent hands over a step only Marco can do as a card with Copy, Done and Skip; Huo never runs it ([how](docs/agents-chat.md#step-for-you-ch-06-2026-11-30)).
- Earlier work: [docs/history.md](docs/history.md).

## Next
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
- [ ] [GN-64] Keep STATUS.md from growing: archive finished tasks and old decisions
  On 2026-11-30 STATUS.md was 17.6 KB: `## Next` 9.7 KB, 5.9 KB of it finished tasks (70 done, 7 open); `## Decisions`
  4.2 KB with no cap. Log and Done recently are already capped. Rule: what only grows does not stay in the file every agent reads.
  Move finished tasks to `docs/tasks-done.md`; `(after: …)` and progress counts keep working with archived IDs (Baton reads
  the archive, agents do not). Keep only the decisions that shape daily work (Marco confirms the list); the rest go to
  `docs/decisions.md`, linked from their topic docs. Add `baton status compact` to move whatever passes the caps, warn per
  section in `baton check`, lower `MAX_BYTES` to about 10 KB, and update the rule in AGENTS.md here, in townhall and in proyectos.
  Verify: tests for compact, archived dependencies and progress; Baton's STATUS.md at 6–8 KB after one run.
  Recommended: claude-code, opus, medium
- [ ] [GN-69] Review task maps across projects (after: GN-68)
  Extend [GN-68](docs/map-upkeep.md) with a weekly or on-demand review by a cheap model. Read each tracked `STATUS.md` and
  show Marco a list of open tasks that work elsewhere finished or made obsolete, with a link to the evidence for each.
  Verify with two fake projects: list the stale task and its evidence, then write a change only after Marco accepts it.
  Recommended: claude-code, opus, medium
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
- [ ] [GN-67] All permissions: check that the agent is signed in, not only that its volume exists
  `sandbox_setup()` reports a CLI ready when its auth volume exists. On 2026-11-30 Codex's volume
  existed after an unfinished `codex login --device-auth` (no `auth.json`): Huo offered All
  permissions and the turn failed with 401. Ask the CLI itself (`codex login status`, the Claude
  and agy equivalents) in a throwaway container, cached for a few minutes; never read the files.
  Verify: an empty volume shows the login step on the page. Recommended: claude-code, claude-opus-5-5, medium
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
- [ ] [GN-66] 2026-12-03: re-check Antigravity's terms; if unchanged, lock Gemini's automated uses
  Google's FAQ and staff answers (Nov 2026) say a consumer plan may not run `agy` inside third-party
  agents or apps, nor unattended (forum thread 200697; antigravity.google/docs/faq). Detail in
  [docs/gemini-terms.md](docs/gemini-terms.md). On 2026-12-03 read them again. If unchanged, turn off
  (do not remove) Gemini in queue tasks, chat workers, Town Hall, goal auto-continue and the 5-minute
  quota poll, behind one setting; keep the interactive chat. Verify: each place says why it is off.
  Recommended: claude-code, claude-opus-5-5, high
- [ ] [GN-50] Remove leftover task worktrees and stop leaving them behind
  `~/.baton/worktrees` holds 28 folders from finished, failed and cancelled tasks (all clean on 2026-11-29).
  Find which task endings skip the cleanup, fix them with a test, and add a safe prune for existing ones
  (only clean worktrees whose task is finished).
  Recommended: codex, gpt-6.2-sol, medium
- [ ] [GN-72] Select queued tasks on /tasks and reorder them by hand
  Today each queued task has a priority (high, normal, low) changed one at a time from its own page, and `queue_key` orders by priority, then creation time. On /tasks, add a checkbox on every queued task and "Select all queued".
  For the selection: set priority, move to top, move to bottom and cancel. For one task: ↑/↓ buttons (they work on the phone) and drag and drop on desktop. Store a manual position per task (`queue_rank`) that `queue_key` uses before creation time.
  Rules: only queued tasks move; a chain task (`predecessor_runs`) never goes ahead of the run it waits for, and moving a predecessor carries its chain; changes under the runner lock; a stale page gets 409 and reloads; CSRF on every action.
  Verify: tests for reorder, bulk priority and cancel, the chain guard, a task starting while the list is reordered, and `queue_info` positions; check /tasks on desktop and at 360 px.
  Recommended: claude-code, opus, medium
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
- [ ] [GN-57] RV-C2: Remaining copy and language clean-up (after: GN-53)
  Left out of RV-C: symbols drawn by scripts (`task-map.js`, `chat-common.js`), task messages and quota
  errors stored in English, the cryptic refresh line on Quotas, the long statistics column on Ranking,
  13 help texts over 160 characters, and Town Hall session status and mode shown untranslated.
  Recommended: claude-code, opus, medium
- [ ] [GN-49] Retry: make the pages faster, with before/after timings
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
- [ ] [GN-71] Longer Telegram task reports: summary, goals met and key details
  Today `notify.format_task` sends only the first line of the report, cut at 260 characters. Build the message from the report's sections (`artifacts.py` already parses them) and keep the webhook as it is.
  Content: the full Summary; Goals met (each Checks item as ✅/❌, and whether the task's own "verify" criteria were met); main Changes (up to 5, then "+N more"); `Map:` changes (GN-68); Next (what Marco must decide or do).
  Also: agent, model and effort; duration; PR merged or waiting; the next task of the chain if one starts; a link to the task page (Tailscale address when set). Failed tasks: the error and the step where it stopped.
  Stay under Telegram's 4096 characters (trim per section, never mid-word), send with HTML parse mode and escape `<`, `>` and `&`; a "Short / Detailed" choice in Settings, Detailed by default.
  Verify: tests for done, merged, failed and chain-stopped tasks with long reports, escaping, and the 4096 limit; then a real test message from Settings to Marco's chat.
  Recommended: claude-code, opus, medium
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

## Blockers
- Confirm mode on the host runs approved commands as the host Windows user (Gemini Confirm covers commands only; Codex approved commands write even under `sandbox: "read-only"`).

## Decisions
- 2026-11-30 (Marco asked): the map is split by theme (TM, SB, AG, UI, TH, MA, CH) instead of one General group; task IDs keep their old prefix so links elsewhere still work.
- 2026-11-30: tests never depend on this computer's Docker images, volumes or logins; `tests/conftest.py` hides the host sandbox ([docs/self-update.md](docs/self-update.md#tests-that-pass-in-ci-but-fail-on-the-pc-gn-70-2026-11-30)).
- 2026-11-30 (Marco): the agent that finishes a task also ticks, with a reason, the tasks its work made done, obsolete or duplicated; it never deletes them or touches owner tasks ([docs/map-upkeep.md](docs/map-upkeep.md)).
- 2026-11-30 (Marco): Gemini's uses that Google's terms may not allow stay as they are until 2026-12-03 (no Gemini quota until then); if the terms are unchanged, they are switched off, not removed (GN-66).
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
- 2026-11-30 (claude-code): added GN-72 (Marco): select queued tasks on /tasks, bulk priority/top/bottom/cancel and manual order.
- 2026-11-30 (claude-code): added GN-71 (Marco): longer Telegram task reports with summary, goals met, changes, map changes, next steps and a link.
- 2026-11-30 (claude-code): GN-56: three Kanvas ideas in the native map: green/blue upstream/downstream, state chips and Groups as filters, long arrows bent through free gaps. Browser test added.
- 2026-11-30 (claude-code): map reorganised: the 70 General tasks moved into six themed groups, finished ones by date, open ones last by priority; `next` is GN-64.
- 2026-11-30 (claude-code): GN-70: self-update to 40a48b8 rolled back on the PC: two chat tests asked the real Docker, which now has the signed-in sandbox. `tests/conftest.py` hides it; checked on the PC (15 passed).
- 2026-11-30 (codex): GN-60: the Markdown drawer accepts leading blank lines and live map updates keep the last project during refresh failures. [Behavior and checks](docs/project-detail.md#drawer-and-live-refresh-gn-60-2026-11-30).
- 2026-11-30 (claude-code): GN-68: the end-of-task instructions and the agent rules ask to close tasks the work made done or obsolete (ticked with a reason, reported as `Map:`); added GN-69 for a later cross-project review.
- 2026-11-30 (claude-code): GN-65 checked on the PC: Claude Code and Codex in All permissions, switched from Confirm mid-conversation, recalled a word from the earlier session and wrote it to a Windows file without asking.
