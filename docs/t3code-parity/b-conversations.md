# Area B: threads, sidebar, palette, shortcuts, workflows, notifications

T3 paths: `w/` = apps/web/src/components/. Huo paths are relative to baton/. Line numbers with `~` are approximate. Rows marked "not confirmed" or "not seen" were searched but not audited exhaustively. Nothing was run.

## Sidebar and thread list

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| List of conversations with title, project mark, agent and relative time | docs/user/thread-sidebar.md; w/Sidebar.tsx | YES | static/chat-common.js:720-1434 (initSidebar, dressRow) | - | - |
| Row shows state: working, waiting for approval, failed, unread | docs/user/thread-sidebar.md; w/Sidebar.tsx | YES | static/chat-common.js ~860-905; routes/chat.py `_list_threads` (state) | - | - |
| Richer row states: waiting for my answer (input), usage-limit reached, unsent draft, goal running, subagents count, connecting/offline | w/Sidebar.tsx, w/sidebar/ (thread row) | PARTLY | Only running/approval/failed/unread dots; limit, draft, goal and subagents are visible only inside the chat | M | high: tells him which chat to open |
| Projects as collapsible folders with a preview of threads and "show more" | docs/user/thread-sidebar.md | YES | static/chat-common.js ~1010 (groupSidebarThreadsByProject) | - | - |
| Status summary on each project folder header (how many working/waiting) | w/sidebar/ (ProjectFolderHeader) | NO | Folder header carries no rolled-up state | S | medium: collapsed folders hide activity |
| "New thread in this project" button on the folder header | w/sidebar/ (ProjectFolderHeader) | NO | Not found: new chat button is global, folder picked in the composer (not exhaustively checked in chat-common.js) | S | high: daily action |
| Lists by date (Today/Yesterday/Earlier) or by project, plus archived view | docs/user/thread-sidebar.md | YES | templates/chat.html ~26-75; docs/chat-list.md | - | - |
| Attention section on top (threads that need you) | docs/user/triage.md | YES | static/chat-common.js ("Needs you" and "Pinned" lifted groups) | - | - |
| Separate Active / Working / Snoozed / Settled sections | docs/user/triage.md; w/Sidebar.tsx | PARTLY | Needs you and Pinned only; no Working, Snoozed or Settled sections | M | medium: with few chats less needed |
| Filter the sidebar by one or more projects | w/sidebar/ (SidebarProjectScopeMenu) | PARTLY | Space picker and By project view; no multi-project filter (static/chat-common.js) | S | medium |
| Pin a thread | docs/user/thread-sidebar.md | YES | chat_history.py:227-245; row menu chat-common.js ~1240 | - | - |
| Pin a project to the top | w/Sidebar.tsx (Pin project) | NO | No project pin in the chat list | S | medium: few projects, one busy |
| Drag to reorder pinned/active threads or projects by hand | docs/user/thread-sidebar.md | NO | No drag handlers in static/*.js | M | low |
| Custom thread groups: create, rename, add/move thread, delete | docs/user/thread-sidebar.md; w/ThreadGroupDialog.tsx | NO | Only grouping by project/date | M | low: one owner, projects suffice |
| Multi-select threads and act in bulk (snooze, settle, mark unread, delete) | w/Sidebar.tsx | NO | Row menu acts on one chat only | M | medium: cleaning old chats |
| Right-click / menu on a row with its actions | w/threadActionMenu.logic.ts | YES | static/chat-common.js ~1220-1250 | - | - |
| Hover card with a thread's details (branch, PR, model, last activity) | w/ThreadHoverCard.tsx | NO | Rows have only title attributes; details card exists only for the open chat (static/thread-card.js) | S | low: useless on phone |
| Unsent drafts listed in the sidebar, with discard | w/sidebar/ (SidebarDraftBlock) | PARTLY | Drafts kept and restored (static/drafts.js) but neither listed nor marked in the list | S | high: typed text is easily forgotten |
| Unread marker, and mark as unread by hand | docs/user/thread-sidebar.md | YES | static/thread-list.js (row menu "Mark unread"), baton/marks.py: the same on every device since HX-127 | - | - |
| Fold/hide the sidebar, drawer on a phone | docs/user/keyboard-focus.md; w/sidebar/ | YES | static/chat-common.js initSidebar (drawer, fold, Android back) | - | - |
| Resize the sidebar by dragging | w/sidebar (ui) | NO | No resize handle seen | S | low |
| Back / forward buttons between visited views | w/sidebar/ (SidebarChrome); keybindings.ts | PARTLY | Browser/Android back (routes are real URLs); no own buttons in the installed app | S | low |
| Choose which navigation links the sidebar shows | w/settings/SidebarNavigationSettings.tsx | NO | Nav is fixed in templates/base.html:210-320 | S | low |
| Drop a folder on the sidebar to add it as project | w/sidebar/ (SidebarFolderDrop) | N/A | A web page cannot give the server a PC path from a drop; folders are listed from the PC (routes/chat.py:1063-1077) | - | - |
| Drop files on a thread or the composer to attach them | w/sidebar/ (SidebarFolderDrop), chat composer | NO | No dragover/drop handlers in static/*.js; attaching is picker and paste | S | high: common on the PC |
| Warning when the machine is overloaded, naming the agents using it, with force stop and dismiss | w/sidebar/ (SidebarHostPressureWarning, ThreadHostPressure) | NO | Machines alerts cover other things; no CPU/RAM pressure notice tied to chats (not checked exhaustively in machines.py) | M | medium: one PC runs all agents and a local model |

## Thread actions

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Rename a thread | w/threadActionMenu.logic.ts:469 | YES | chat_history.py:468; routes/chat.py:925 | - | - |
| Automatic title, and "Regenerate title" | w/threadActionMenu.logic.ts:476 | PARTLY | Title is the first line of the first message (chat_history.py ~440); no model-written title or regenerate | S | high: long list is hard to scan |
| Delete with confirmation or undo | w/threadActionMenu.logic.ts:524 | YES | static/chat-common.js deleteWithUndo; routes/chat.py:948 | - | - |
| Archive a thread | w/threadActionMenu.logic.ts:519 | YES | static/chat-common.js:1005; chat_history.py:227-245 | - | - |
| Archived list with search, unarchive and delete | w/settings/ArchivedThreadsPanel.tsx | YES | History view "Archived" + search (templates/chat.html); row menu "Back to history" | - | - |
| Copy submenu: project path, branch, thread ID | w/threadActionMenu.logic.ts:68-77,300 | NO | No copy entry in the chat menus (no data-copy-text in chat) | S | medium |
| Copy a link to the thread | w/threadActionMenu.logic.ts:510 | PARTLY | URL /chat?agent=&thread= works as a link; no menu entry, and an installed app hides the address bar | S | medium: phone to PC handover |
| Copy a prompt link (new chat prefilled with repo and model) | w/CommandPalette*; docs/user/thread-sidebar.md | PARTLY | Prompt links are accepted (static/agents-chat.js GN-168, prompt_links.py, docs/user/prompt-links.md); no in-chat "copy as link" found | S | low |
| Move a thread to another project | w/threadActionMenu.logic.ts:434 | NO | The folder is chosen when the chat starts; only HX-39 copy handling changes it | M | low: agent sessions are tied to folders |
| Turn a no-project thread into a project | w/threadActionMenu.logic.ts:443 | NO | No such action | M | low |
| Hand a thread off to another agent/model | w/threadActionMenu.logic.ts:505 | YES | chat_continue.py; routes/chat.py:691-790 | - | - |
| Continue a thread on another machine | w/threadActionMenu.logic.ts:454 | N/A | One PC only | - | - |
| Share a thread with a guest | w/threadActionMenu.logic.ts:462 | N/A | One owner, no other users | - | - |
| Pop a thread out into its own window | w/ThreadPopoutHost.tsx; threadActionMenu.logic.ts:496 | PARTLY | A chat URL can be opened in a new tab (shift + right-click gives the browser menu); no pop-out action | S | low |
| Find text in the conversation | w/threadActionMenu.logic.ts:552 | YES | static/chat-find.js (user and agent text, not tool steps) | - | - |
| Start a new thread on the same branch/worktree | w/threadActionMenu.logic.ts:566 | PARTLY | New chat remembers last folder (agents-chat.js savePrefs), copies per chat (chat_copies.py); no "new chat in this same copy" entry seen | S | medium |
| Organize submenu / discard draft / project settings from the thread menu | w/threadActionMenu.logic.ts:88,95,486 | PARTLY | Project page exists (templates/project.html) and draft Discard in composer; neither is in the thread menu | S | low |
| Attach a pull request to a thread by hand | w/CommandPalette* (link PR) | NO | Only PRs of the chat's own work are shown (chat_work.py:83) | S | low |

## Snooze, settle and triage

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Snooze a thread until a preset time; it hides and comes back | docs/user/triage.md; w/threadActionMenu.logic.ts:283-396 | NO | Snooze exists only for Needs-you items (static/needs-you.js), not for chats | M | medium: park a chat until quota or tomorrow |
| Custom snooze date and time | w/CustomSnoozeDialog.tsx | NO | needs-you.js offers hour / tonight / tomorrow / until change only | S | low |
| Edit the snooze presets | w/settings/SnoozePresetsSettings.tsx | NO | Presets are fixed in static/needs-you.js | S | low |
| "Woke from snooze" badge that can be dismissed | w/sidebar/ | NO | Depends on chat snooze | S | low |
| Snooze or dismiss attention items, with folded "Snoozed (n)" and undo | docs/user/triage.md | YES | static/needs-you.js, baton/marks.py: the same on every device since HX-127 | - | - |
| Settle / un-settle a thread (done, out of the way but not archived) | docs/user/triage.md; w/threadActionMenu.logic.ts:406-411 | PARTLY | Archive covers it; no settled state or section | M | medium |
| Threads settle automatically when the PR is merged/closed or after inactivity | docs/user/triage.md | NO | left_open.py settles tasks only; no auto-archive of chats | S | high: keeps the list clean with no effort |
| Mark all as seen | w/Sidebar.tsx | YES | static/needs-you.js and palette "Mark all seen" (static/workspace-jump.js) | - | - |
| Undo the last settle/snooze/archive (Ctrl+Z) | docs/user/keybindings.md | PARTLY | Undo bar on archive and delete (chat-common.js); no keyboard undo | S | low |

## Activity log and reading a thread

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Tool steps folded per turn with counts, time and failures | docs/user/activity-log.md | YES | static/chat-common.js:2657-2760 (stepsMode, createTurnFold, createToolsView) | - | - |
| Choose how much activity is shown (all / fold / only problems) | docs/user/activity-log.md | YES | templates/chat.html ⋯ menu; chat-common.js:2657 | - | - |
| Jump between your own messages in a long thread | w/ chat timeline | YES | static/chat-marks.js (HX-46; mouse only, from 4 messages) | - | - |
| Quote, ask aside or read aloud a selection | (chat extras) | YES | static/chat-hands.js; chat-common.js:2547 | - | - |

## Search and command palette

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Command palette with pages and actions | docs/user/keybindings.md; w/CommandPalette* | YES | static/workspace-jump.js (Ctrl/Cmd+K, ">" actions) | - | - |
| Palette finds threads by title and message text | w/CommandPalette* | YES | routes/api.py:55-73 (/api/workspace-search); chat_history.py:154 | - | - |
| Sidebar search with highlighted message matches that jumps to the hit | w/Sidebar.tsx | YES | chat_history.py:154 (HX-36); static/chat-common.js (#find=) | - | - |
| Recent searches, with clear history | w/Sidebar.tsx | PARTLY | Palette can remember searches (opt-in, workspace-jump.js); sidebar search has none | S | low |
| Recent commands and starred entries | w/CommandPalette* | YES | static/workspace-jump.js (stars Alt+F, recents) | - | - |
| New thread in a chosen project (or none) from the palette | w/CommandPalette* | PARTLY | "New chat"-type actions only; no per-project entry (workspace-jump.js) | S | high: fastest way to start |
| Add a project from the palette: local folder, new git repo, clone from URL/GitHub | w/CommandPalette*; docs/user/thread-migration.md | NO | Chat folders are those Huo already knows; no clone/init action found in routes | M | medium: needed now and then, today by hand |
| Thread actions from the palette (settle, snooze, pin, rename, unarchive) | w/CommandPalette* | PARTLY | HuoKeys commands are listed; no pin/archive/unarchive entries seen | S | medium |
| Settings entries searchable in the palette | w/CommandPalette* | NO | Only pages, not individual settings | S | low |
| Change theme/appearance from the palette | w/CommandPalette* | YES | workspace-jump.js (Paper/Night, mono look) | - | - |
| Theme editor with custom colours | w/CommandPalette* (theme editor) | NO | static/theme.js: light/dark/auto and mono only | M | low |
| Fuzzy open a file of the project (Ctrl+P) | docs/user/keybindings.md | YES | workbench.py:468; static/chat-keys.js (Ctrl+P) | - | - |
| Search file contents across the project (case, whole word, regex) | w/search/ProjectContentSearchDialog.tsx | NO | /api/workbench/search matches names only (workbench.py:468) | M | medium: agents can do it, he sometimes wants to |

## Keyboard shortcuts and focus

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Shortcuts for new chat, previous/next thread, sidebar, model, mode, terminal, side panel, diff, open editor, stop | docs/user/keybindings.md; packages/shared/src/keybindings.ts:63 | YES | static/chat-keys.js | - | - |
| Jump to thread 1-9 with Ctrl+number | packages/shared/src/keybindings.ts:63-200 | NO | Not in chat-keys.js (browsers keep Ctrl+1-9 for tabs; needs another chord or the installed app) | S | low |
| Recent-thread switcher while holding Ctrl (Ctrl+Tab) | w/recentThreads/RecentThreadSwitcher.tsx | NO | Only Alt+Up/Down by list order; Ctrl+Tab is the browser's | S | medium |
| Shortcuts for pin, settle, copy reference, effort up/down, project search, usage | packages/shared/src/keybindings.ts | NO | Absent from chat-keys.js | S | low |
| Move focus between areas with F6 / Shift+F6 | docs/user/keyboard-focus.md | NO | No F6 handling | S | low |
| Escape returns/closes, arrows move in menus and lists, focus restored after dialogs | docs/user/keyboard-focus.md | PARTLY | Esc stops/closes and native dialogs/menus; full focus map not audited | M | low |
| Cheat sheet of shortcuts | docs/user/keybindings.md | YES | Ctrl+/ or ? dialog (static/chat-keys.js:69) | - | - |
| Rebind shortcuts: record keys, detect conflicts, unassign, reset | w/settings/KeybindingsSettings.tsx | NO | Fixed in static/chat-keys.js | M | low |
| "when" conditions and a keybindings.json file | docs/user/keybindings.md | NO | None | M | low |
| Choose what Enter does / send with modifier; queue versus steer | docs/user/keybindings.md | PARTLY | Queue and send-now exist (chat_queue.py); keys fixed (chat-common.js ~2503) | S | low |
| Reopen the last closed panel/view (Ctrl+Shift+T) | w/ReopenClosedViewShortcut | N/A | The browser owns that chord and Huo has no tabbed panels to reopen | - | - |
| Dictation shortcut | docs/user/keybindings.md | N/A | Voice input belongs to another area; phone keyboard dictates (not checked here) | - | - |

## Notifications

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Notify when a turn finishes, fails, needs approval or input, or hits the limit | docs/user/mobile-notifications.md; w/ThreadNotificationCoordinator.tsx | PARTLY | Telegram/ntfy: long turns (>=120 s, unwatched), goals, limit (chat_notify.py); approvals and questions only as a reminder after the configured wait (notify_preferences, approval_minutes; telegram_approvals.py); short turns are silent | S | medium: waiting reminders may come late |
| Approve or deny from the notification | docs/user/mobile-notifications.md | YES | Telegram Allow once/Deny (telegram_approvals.py) | - | - |
| System notification from the app itself (desktop/PWA), click opens the thread | w/ThreadNotificationCoordinator.tsx; settings/NotificationSettings.tsx | NO | No Notification API or Web Push in static/; Telegram/ntfy only | M | high: on the PC nothing pops unless Telegram is open |
| Sound on completion/attention | w/ThreadNotificationCoordinator.tsx:196-217 | NO | No audio in static/ | S | medium |
| Unread badge on the app icon | w/ThreadNotificationCoordinator.tsx:76 | NO | No setAppBadge; count only in title and nav badges (needs-you.js) | S | medium: cheap on an installed PWA |
| In-app toast when another thread changes state | w/ThreadNotificationCoordinator.tsx | PARTLY | static/needs-you.js toasts new attention items; not a plain finished turn | S | medium |
| Notification settings: choose what alerts, per device, only when needed | w/settings/NotificationSettings.tsx | YES | templates/machines.html 325-380; notify_preferences.py (modes, mutes, quiet hours, test); server-wide rather than per device | - | - |
| Live activity / lock screen status on the phone | docs/user/mobile-notifications.md | N/A | Needs a native app | - | - |

## Workflows and scheduled tasks

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Scheduled tasks with run now, pause, history, agent/model/effort | w/settings/ScheduledTasksSettings.tsx | YES | recurring.py; routes/recurring.py; templates/recurring.html | - | - |
| Flexible schedules: every N minutes/hours, several times a day | w/settings/ScheduledTasksSettings.tsx | PARTLY | Weekdays + one time only; Town Hall schedules have intervals (townhall_bridge.py:614-705) for debates | S | medium |
| Webhook trigger with URL, secret rotation, filters and delivery log | w/settings/ScheduledTasksSettings.tsx | NO | No inbound trigger; only GitHub issue label (task_inbox.py) | M | low: PC is only on Tailscale, GitHub cannot reach it |
| Prompt templates filled from the webhook body, with debounce | w/settings/ScheduledTasksSettings.tsx | NO | Depends on webhooks | S | low |
| Scheduled run continues one chat thread (or a new one each time) | w/settings/ScheduledTasksSettings.tsx | NO | Recurring creates tasks, never a chat turn | M | medium: "every morning, ask this chat" |
| Choose workspace for a scheduled run (new worktree, checkout) | w/settings/ScheduledTasksSettings.tsx | YES | Task pipeline runs in its own clone/branch by repo (recurring.py); no choice needed | - | - |
| Ready-made scheduled task examples | w/settings/ScheduledTasksSettings.tsx | NO | Empty form in templates/recurring.html | S | low |
| Agent can create scheduled tasks from a conversation | docs/user/workflows.md | NO | Not found; uncertain for worker/MCP tools | M | low |
| Scripted multi-step workflows defined by the user, with editor and validation | docs/user/workflows.md; w/workflows/ | PARTLY | Fixed staged runs: orchestration.py, teams.py, Town Hall objectives; no user-written definitions | L | low: large, one user |
| Workflow runs inbox: questions waiting, step progress, resume/cancel, watch agents | w/workflows/ | PARTLY | Needs you + orchestration_live.html cover Huo's own runs | M | low |

## Issues and pull request lists

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Issues page across projects with filters, sort and search | w/issue/; docs/user (issues) | NO | Only labelled issues become tasks (task_inbox.py, github.py:982); no browser page | M | medium: saves trips to GitHub from the phone |
| Issue detail: edit, labels, assignees, comment, close/reopen, linked PRs | w/issue/ | NO | github.py:708 creates issues only | M | low: GitHub's site does it |
| Start a thread from an issue / link an issue to a thread | w/issue/; CommandPalette* (triage an issue) | PARTLY | Label + Telegram approval makes a task (task_inbox.py); no "open in chat" | S | medium |
| Connect Linear or Jira trackers | w/settings/IssueTrackerSettings.tsx | N/A | A company tracker; he uses GitHub only | - | - |
| Saved views: keep a search/filter/sort, rename, update, delete | w/SavedViewsMenu.tsx | NO | Filters are not saved as named views | S | low |

## Onboarding, migration, triage and help

| Feature | T3 Code | Huo | Evidence / missing | Size | Worth |
|---|---|---|---|---|---|
| Import or resume conversations made in Claude Code / Codex outside the app | docs/user/thread-migration.md; w/onboarding/ | PARTLY | Resume of CLI sessions (GET /api/agents/sessions, routes/chat.py:967; data-oc-resume); no bulk import of history into the list, Codex coverage not confirmed | M | medium: PC terminal work shows up on phone |
| Welcome wizard: install and sign in each agent | docs/user/welcome-page.md; w/onboarding/ | PARTLY | Unavailable agents are marked and sandbox setup lists what is missing; no wizard, no in-app sign-in | M | low: already set up |
| Import projects found on the machine | docs/user/welcome-page.md | YES | Folders/repos listed automatically in the chat folder picker (routes/chat.py:1063-1077) | - | - |
| QR code to open the app on the phone | docs/user/welcome-page.md | NO | No QR found (not exhaustively searched outside templates) | S | low: already paired |
| Usage-statistics opt-in | docs/user/welcome-page.md | N/A | No company collects anything | - | - |
| "Triage": ask an agent to investigate a problem in the app itself, with its logs | docs/user/faq.md; w/onboarding/ | NO | No action found in routes/templates | S | medium: Huo has its repo, so one button could open a chat with logs |
| Restart a stuck agent session by hand | w/CommandPalette* (restart agent session) | PARTLY | Stop, and new session on mode change; no explicit restart entry seen | S | medium |
| Forward a port / open a PC localhost page from another device | w/CommandPalette* (port forwarding) | YES | workbench-web.js (HX-24) | - | - |

## Missing, in the order I would build them

1. System notifications, sound, app badge. T3: w/ThreadNotificationCoordinator.tsx watches thread state changes, then notifies/toasts. Huo: static/needs-you.js + new static/chat-alerts.js (Notification, setAppBadge, a short sound, settings); Web Push for a closed app would add pwa.py + notify.py. Also let approvals/questions alert at once (chat_approvals.py, notify.py).
2. Drop files on the composer. T3: drop target over sidebar/composer. Huo: static/chat-common.js, reuse the paste upload path.
3. Auto-archive (settle) idle chats and merged ones, with undo. T3: a derived "settled" rule from PR state and age (docs/user/triage.md). Huo: chat_history.py + setting; reuse left_open.py for PR state.
4. Better titles + Regenerate. T3: model writes a short title after the first turn. Huo: chat_history.py, the local model, row menu in chat-common.js.
5. New chat in a project: folder header button and palette entries. Huo: chat-common.js, workspace-jump.js, agents-chat.js (preset folder).
6. Row states: unsent draft, limit reached, question waiting, folder rollup. T3: one status resolver per row (Sidebar.logic). Huo: routes/chat.py `_list_threads`, chat-common.js, drafts.js.
7. Thread menu extras: copy link / branch / path / id; pin, archive, unarchive in the palette. T3: w/threadActionMenu.logic.ts. Huo: chat-common.js, workspace-jump.js.
8. Snooze a chat (with custom time). T3: snoozedUntil on the thread, hidden until due, "woke" badge. Huo: chat_history.py column (like archived_at), chat-common.js; reuse needs-you.js presets.
9. Multi-select in the list. T3: selection set in Sidebar.tsx with a bulk menu. Huo: chat-common.js.
10. Recent-chat switcher. T3: w/recentThreads/ (visit store + overlay). Huo: chat-keys.js, with a chord the browser leaves free.
11. Scheduled prompts into a chat thread, and interval schedules. T3: task "thread continuity" option. Huo: recurring.py, chat_queue.py, templates/recurring.html.
12. Search file contents. T3: w/search/ProjectContentSearchDialog.tsx. Huo: workbench.py (git grep), routes/workbench.py, workbench-web.js.
13. Clone / new repo from the app. T3: palette "Add project". Huo: new small route beside chat_copies.py, palette entry.
14. Issues list with "open in chat". T3: w/issue/. Huo: github.py + a route and template.
15. CLI history import into the list; triage button; overload warning. Huo: agents sessions route, chat composer prefill, machines.py.
