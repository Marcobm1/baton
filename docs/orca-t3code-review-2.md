# Ideas from Orca and T3 Code, second pass (2026-12-03)

The [first pass](orca-t3code-review.md) (2026-12-01) became GN-81 to GN-95.
On 2026-12-03 Marco asked for a second one focused on UI/UX and quality of
life, comparing both tools with Huo.

## How it was done

Four Claude Sonnet 5.5 subagents, read-only, each on one area, with Orca
(`stablyai/orca`, commit `17768dba`) and T3 Code (`pingdotgg/t3code`, commit
`7b7ca65f`) cloned next to Baton (`73f627d`):

1. Orca's screens and states (its mobile app turned out to be the useful part).
2. T3 Code's chat and composer.
3. Quality of life in the everyday task workflow (both tools).
4. The phone experience end to end (both tools).

Each one had the list of what the first pass already did or rejected, and had
to cite the file in the reference tool and the Huo file it compared against.
They returned 28 proposals. Claude Code checked the main claims against Baton's
code before writing tasks: no saved drafts (`task-form.js`, `chat.js`,
`agents-chat.js` keep only preferences in `localStorage`), no text search in
`routes/tasks.py`, Enter sends on every device (`chat.js:996`,
`agents-chat.js:1012`), no service worker, `window.prompt`/`window.confirm` for
chat rename/delete (`chat-common.js:329, 351, 579, 598`), quota failures
detected for Claude only (`task_report.py:153`), no elapsed or duration text on
task pages, no quiet hours or per-repo mute in `notify.py`, the worktree prune
only reachable from the CLI (`__main__.py:292`), "Needs attention" only on the
Projects page, and `task-live.js` keeps streaming while the app is hidden.

Proposals that several subagents made separately were merged (drafts came up
three times; elapsed time and search twice each).

## Accepted (GN-107 to GN-121)

| Task | What | From |
| --- | --- | --- |
| GN-107 | Drafts that survive: task form, chat composers and Town Hall keep typed text per page/thread, flushed on `pagehide`; "Draft restored · Discard"; never over a prefilled form; expire after 7 days | T3 `composerDraftStore.ts`, Orca `mobile/src/drafts/durable-draft-rows.ts` |
| GN-108 | Typing on the phone: Enter adds a line on touch screens (send button sends), `enterkeyhint`, `interactive-widget=resizes-content`, tab bar hidden while the composer has focus | T3 `apps/web/index.html`, `softwareKeyboard.ts` |
| GN-109 | Search and filters on `/tasks`: `?q=` over title/repo/summary, agent and "PR open" chips, a search bar above the tab bar on the phone | Orca `BottomSearchBar.tsx` |
| GN-110 | Task rows as three-line cards (status, title + relative time; failure word / "your turn" / first summary line / last step; repo · agent · model) and time everywhere: "running 6m · last step 3m ago" (amber after 10 min), "took 4m" | Orca `MobileAgentListRows.tsx`, `agent-row-decay-state.ts`; T3 `AgentElapsed.tsx` |
| GN-111 | One primary next step on the task page with its reason: retry, "Run again with …" on a quota failure (ranked by quota left, with the reset time), "Fix N failing checks" / "Resolve conflicts" as prefilled follow-ups, "Open PR to merge" | Orca `source-control-next-step-decision.ts`; T3 `codexUsageLimits.ts` |
| GN-112 | "Needs you" badge on the Tasks tab and sidebar (approvals, failed and unseen, open PRs), seen state, "Mark all seen"; approvals clear only when answered | Orca `MobileHomeTabBar.tsx`, `agent-list-rows.ts` |
| GN-113 | Task log watch mode and a lighter stream: log outside the closed details while running, Following/Jump to latest/Copy/Jump to last error/wrap, no nested scroller on the phone; send only new lines and slow down while hidden | T3 `ThreadFeed.tsx` |
| GN-114 | Chat list shows time and state: relative time, a dot for running / waiting for approval / failed, Today / Yesterday / Earlier | T3 `Sidebar.logic.ts` |
| GN-115 | Chat polish: delete with a 5 s Undo instead of `confirm()`, rename in place instead of `prompt()`, fold very long user messages, a send button that shows whether it sends, queues or stops, a per-message "Quote" | T3 `thread-undo-notice.ts`, `CollapsibleUserMessageBody.tsx`, `composerSendPresentation.ts`, `AssistantSelectionToolbar.tsx` |
| GN-116 | Usage-limit card in chat: "Claude resets at 14:00 (in 2h 10m)", send the last message at reset, or switch agent | T3 `UsageLimitRecoveryCard.tsx` |
| GN-117 | Notification control: done tasks all / failures only / off, quiet hours (sent silently), per-repo mute; approvals and failures stay audible | Orca `notification-settings-types.ts` |
| GN-118 | "Can't reach Huo" offline page through a minimal service worker (never caches pages), and an Android share target into New task | Huo-only (neither tool has a PWA service worker) |
| GN-119 | Worktree cleanup card on `/machines`: preview ("12 worktrees can go"), Clean now, optional daily run; reuses the safe `prune_task_worktrees` | Orca `workspace-cleanup-policy.ts` |
| GN-120 | Patch view on the phone: sticky file header, "viewed" marks that fold a file, no nested scroller | T3 `PullRequestFiles.tsx` |
| GN-121 | Faster New task: remember the last repo and priority, "reuse a recent task" for the chosen repo | Huo `task_defaults.py`; T3 composer picks |

Order: tasks that touch the same pages wait for each other so every one starts
from the previous merge (task list: GN-110 → GN-109 → GN-112; task page:
GN-110 → GN-111 → GN-113; chat: GN-107 → GN-108 → GN-115 → GN-114 → GN-116).

## Left out, and why

- **Keyboard shortcut system, Cmd+J palette, timeline minimap, find bar** (Orca,
  T3): keyboard-first; the owner works mostly from a phone.
- **Voice dictation** (both): Gboard's microphone already works in Huo's text areas.
- **Swipe row actions** (both): would clash with drag-reorder rows, and a stray
  swipe could cancel a task.
- **Offline outbox for messages** (T3): too much for one user; drafts cover the loss.
- **Web Push, Live Activities, widgets**: native-only or unnecessary while
  Telegram carries deep links; revisit after GN-118 adds a service worker.
- **Slash-command menu, rich-text composer** (T3): slow to type on a phone, and a
  large dependency.
- **Stats strip, group-by menus** (Orca): decorative for one owner; `/ranking`,
  `/quotas` and the repo chips cover them.
- **Notification sound picker** (Orca): Telegram controls sound on the phone.
- **Pull-to-refresh**: Chrome already does it, and it would reload the page.
- **Checkpoint revert per turn** (T3): Huo's branches and PRs are the safer undo.
