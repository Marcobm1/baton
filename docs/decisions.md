# Decisions

Decisions moved out of `STATUS.md` by `baton status compact`, newest first. The
ones that still shape daily work stay in `STATUS.md`; the detail lives in the
linked topic docs.

- 2026-12-02 (claude-code): GN-96: an owner "succeeded" on an interrupted attempt skips the evidence review; the `owner` verdict is read from the host record ([docs](docs/orchestration-bridge.md#settling-an-interrupted-attempt-gn-96-2026-12-02)).
- 2026-12-02 (gemini): GN-94: check work-folder hard links on objective creation (not `GET /townhall`) and re-render `/townhall` with HTTP 400 naming the files; Check 3–5 remain ([docs](docs/orchestration-bridge.md#early-work-folder-hard-link-check-gn-94-2026-12-02)).
- 2026-12-02 (claude-code): GN-82: `static/live.js` wraps same-origin `fetch`/`EventSource` and probes `/healthz` (30 s idle, 10 s degraded, at once on return) instead of a heartbeat stream per tab ([docs](docs/live-updates.md#connection-indicator-gn-82-2026-12-02)).
- 2026-12-02 (claude-code): GN-83: inbox lists only approvals of open chats (in memory); links go through `/approvals/<chat>/<id>`, which re-checks; a second answer gets 409 "Already answered" or 404 "Expired" ([docs](docs/agents-chat.md#approvals-in-needs-attention-gn-83-2026-12-02)).
- 2026-12-02 (claude-code): GN-86: a follow-up of an open PR starts from its branch (`Task.start_from`, checked live on form, submit and run) and opens its own PR against the base ([docs](docs/task-details.md#continue-on-a-task-whose-pr-is-still-open-gn-86-2026-12-02)).
- 2026-12-02 (claude-code): GN-76: on STATUS.md-only conflicts the base branch's file wins and the task's own lines are re-applied (`baton/status_merge.py`); any other conflicting file still leaves the PR open ([docs](docs/auto-merge.md#conflicts-that-are-only-statusmd-gn-76-2026-12-02)).
- 2026-12-02 (gemini): GN-85: `Hub.pull_state` reads PR state on demand over REST (no background watcher, no cache, zero calls once merged); manual merges flip `task.merged` and clear cached open PRs ([docs](docs/task-details.md#live-pr-state-on-open-gn-85-2026-12-02)).
- 2026-12-02 (gemini): GN-87: shared `.empty-state` (plus `.is-compact`) with real next-step actions across Tasks, Projects, Chat, Town Hall and Quotas; `/chat` offers switches only to backends that can open ([docs](docs/design.md#empty-states-with-a-next-step-gn-87-2026-12-02)).
- 2026-12-02 (claude-code): GN-81: pages update by re-fetching themselves and swapping `data-live` parts (no JSON endpoint, no library); other pages keep the 300 s reload until they opt in ([docs](docs/live-updates.md)).
- 2026-12-02 (gemini): GN-87: shared `.empty-state` (plus `.is-compact`) with real next-step actions across Tasks, Projects, Chat, Town Hall and Quotas; `/chat` offers switches only to backends that can open ([docs](docs/design.md#empty-states-with-a-next-step-gn-87-2026-12-02)).
- 2026-12-02 (claude-code): GN-81: pages update by re-fetching themselves and swapping `data-live` parts (no JSON endpoint, no library); other pages keep the 300 s reload until they opt in ([docs](docs/live-updates.md)).
- 2026-12-02 (claude-code): GN-91: work outside the queue holds updates through `Runner.add_update_guard()` and starts through `queue_admission()`; Town Hall is the first user ([docs](docs/townhall.md#updates-and-restarts-wait-for-sessions-gn-91-2026-12-02)).
- 2026-12-02 (claude-code): GN-97: a follow-up of a map task inherits its map link only while the item is still open there; otherwise it runs unbound and the form says so ([docs](docs/map-upkeep.md#continue-on-a-map-task-gn-97)).
- 2026-12-02 (claude-code): HU-08: colleagues answer from the sandbox on an empty folder; quota floor 25 %, 1 %/turn; managed jobs never publish ([docs](docs/orchestration-bridge.md#containment-evidence-review-and-quota-hu-08)).
- 2026-12-02 (claude-code): HU-06: managed jobs commit only on their own local branch, never push, open a PR or merge; publishing waits for exact owner approval (HU-08) ([docs](docs/orchestration-bridge.md#approval-publication-and-restart-hu-06)).
- 2026-12-01 (claude-code): GN-80: Baton itself ticks (and archives) a map task in its project's STATUS.md when the task's PR merged in another repository, in one commit; a private source repo is not linked ([docs](docs/map-upkeep.md#a-task-that-runs-in-another-repository-gn-80)).
- 2026-12-01 (claude-code): HU-03 records every orchestration decision as the server-side owner; mandates grant exactly the plan's capabilities, and those that change files stay locked until HU-04 (`BATON_ORCHESTRATION_WRITES=1`) ([docs](docs/orchestration-interface.md)).
- 2026-12-01 (antigravity): Town Hall HU-01 reuses Huo's single `TaskStore`/`Runner`, CH-07 thread links, and hardened Docker sandbox with `tasks.policy_key`, enforcing DS-03 checks 3–6 against `host_mandates` and unconditionally disabling auto-merge ([docs](docs/orchestration-bridge.md)).
- 2026-11-30: GN-71: detailed Telegram task reports; Short / Detailed on /machines ([how](docs/machines.md#detailed-telegram-task-reports-gn-71-2026-11-30)).
- 2026-11-30: what only grows leaves `STATUS.md`: `baton status compact` moves finished tasks to `docs/tasks-done.md` (Baton still reads them), decisions past 8 to `docs/decisions.md`, older log lines to `docs/history.md` ([why](docs/status-size.md)).
- 2026-11-30 (Marco asked): the map is split by theme (TM, SB, AG, UI, TH, MA, CH) instead of one General group; task IDs keep their old prefix so links elsewhere still work.
- 2026-11-30 (Marco): Gemini's uses that Google's terms may not allow stay as they are until 2026-12-03 (no Gemini quota until then); if the terms are unchanged, they are switched off, not removed (GN-66).
- 2026-11-29 (Marco): Baton may give a terminal agent a tool of its own through MCP. The first one only shows Codex's plan; a tool that does something needs a new decision ([docs/security.md](docs/security.md)).
- 2026-11-27 (Marco): The task map lives in `STATUS.md` under `## Next` (groups, IDs, `(after: …)`, indented subtasks). No stored coordinates; progress counts top-level tasks, archived ones included.
- 2026-11-27 (Marco): Deliberation lives in `Marcobm1/townhall`, pinned by commit in `pyproject.toml`. Sessions are read-only in disposable worktrees.
- 2026-11-27 (Marco): The visible brand is **Huo**. The package, CLI, `BATON_*` variables, `~/.baton` and the scheduled task keep the Baton name.
- 2026-11-26 (Marco): The UI reference is the Claude Code desktop app, with a near-black dark theme ([docs/design.md](docs/design.md)).
- 2026-11-30: tests never depend on this computer's Docker images, volumes or logins; `tests/conftest.py` hides the host sandbox ([docs/self-update.md](docs/self-update.md#tests-that-pass-in-ci-but-fail-on-the-pc-gn-70-2026-11-30)).
- 2026-11-30 (Marco): the agent that finishes a task also ticks, with a reason, the tasks its work made done, obsolete or duplicated; it never deletes them or touches owner tasks ([docs/map-upkeep.md](docs/map-upkeep.md)).
- 2026-11-30 (Marco): the local chat's queue lives in the page; with tools, Send now joins the running loop through an inbox on the run ([how](docs/local-harness.md#messages-while-the-model-works-ch-13-2026-11-30)).
- 2026-11-30: a chat worker is an ordinary task linked to its conversation; its result reaches the chat's agent only through the composer, after a click ([how](docs/agents-chat.md#nothing-reaches-the-agent-by-itself)).
- 2026-11-30 (Marco): CLI agents hand over a step as a `step-for-you` block in their answer, not through a tool of Baton's; a local model uses a `step_for_you` tool ([how](docs/agents-chat.md#step-for-you-ch-06-2026-11-30)).
- 2026-11-29: a chat goal uses Baton's own loop for the four agents, not Codex's `thread/goal`: one cap in turns and the same ways out for all. An approval the owner answers does not stop it; an unanswered one does ([why](docs/agents-chat.md#why-not-the-agents-own-goals)).
- 2026-11-29: "Compact and continue" uses each agent's own compaction, in the same session, and only on a click. The handoff brief of the plan was not built: all four agents compact by themselves ([why](docs/agents-chat.md#compacting)).
- 2026-11-29: A note is sent to conversations only as Marco last saved it. A notes file changed outside Baton waits until he accepts it; agents can only propose ([docs/security.md](docs/security.md)).
- 2026-11-29 (Marco): agents may work outside a repository, on his whole Desktop, in chat (Confirm mode) and in tasks; he was told that nothing there can be undone and that the Desktop holds every clone and its `.env`.
- 2026-11-29 (Marco): in the chat project's tools block, Claude writes the example tools and explains them; Marco does not write them as exercises.
- 2026-11-29 (Marco): the next large project is the chat ([plan](docs/chat-plan.md)): driving long work, documents and notes, and his own tools. Memory is never written without his click.
- 2026-11-29: `STATUS.md` keeps one line per finished task, decision and log entry, and the last 8 log lines. Detail goes to the linked doc; older entries go to [docs/history.md](docs/history.md).
- 2026-11-29 (Marco): after the [general review](docs/review-2026-11-29.md), a consolidation pass (RV-A…RV-E) comes before new sections. The map is the first view of every project; Kanvas's renderer is not adopted.
- 2026-11-28: Map edits are grouped within 1.5 seconds, guarded by the blob SHA, and retried once when they merge by ID ([docs/project-detail.md](docs/project-detail.md)).
- 2026-11-27 (Marco): Town Hall takes 2–4 participants with none pre-selected; the consensus guest is optional ([docs/townhall.md](docs/townhall.md)).
- 2026-11-27 (Marco): **All permissions** in `/chat` runs each CLI in a disposable hardened container with its own auth volume. Baton never reads, stores or forwards credentials ([docs/agents-chat.md](docs/agents-chat.md)).
- 2026-11-27: Chat tool rows are saved with each turn, clipped, and never with the output of anything touching an `.env` file.
- 2026-11-26: The local tool harness is opt-in per conversation. Writes, commands and `.env` reads always need Allow or Deny ([docs/local-harness.md](docs/local-harness.md)).
- 2026-11-25: Claude Code, Codex and Gemini tasks merge without review; OpenCode and local models are reviewed first ([docs/auto-merge.md](docs/auto-merge.md), [docs/security.md](docs/security.md)).
