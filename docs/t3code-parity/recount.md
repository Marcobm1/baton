# T3 Code parity recount, 2026-12-22

Rows marked NO or PARTLY in the morning tables, judged against `/home/claude/w116` as it is now. Reading and grep only: nothing was run, so "done" means the code is there, not that it was tried.

## Counts

| table | done | out | missing | half | building | total |
|---|---|---|---|---|---|---|
| a-composer | 52 | 10 | 17 | 26 | 0 | 105 |
| b-conversations | 46 | 3 | 9 | 10 | 2 | 70 |
| c-panel-git | 74 | 24 | 22 | 15 | 0 | 135 |
| d-settings | 42 | 10 | 22 | 11 | 0 | 85 |
| e-phone-remote | 24 | 8 | 13 | 3 | 0 | 48 |
| **all** | 238 | 55 | 83 | 65 | 2 | 443 |

## Closed since

The tables below are kept as they were counted. What was built after:

- HX-88: c117, a53, b18 and the other rows of answers, in [the handoff](../huo-2-handoff.md).
- HX-89: c13, c15, c16, c17, c18, c31, c32, c38, c39, c41, c43 (without saving a token), c53, c69, d58. Left out with the reason in the handoff: c42, c44, c45, c65.
- HX-90: a71, a102, a104, c69, c73, c74, c75, c76, c77, c80, c86, c87, c88, c89, c90, c91, c99, d47, d75, d77, d78, d79. What was left out of each is in the handoff.
- HX-91: b4, b5, b7, b8, b13, b16, b21, b22, b29, b31, b32, b34. Left out with the reason in the handoff: b14, b66.
- HX-92: a1, a2, a4, a10, a17, a19, a25, a27, a30, a33, a62, a63, a65, a69, a86, a88, a95, c20, c30, d20, e5. Left out with the reason in the handoff: a39, and parts of a86 and e5.
- HX-93: a72, d50, d55 (contrast), d83, d84, e14, e24, e36, e37, e41. Left out with the reason in the handoff: b69, b47, d51, d52, d53, the transparency of d55, e23.
- HX-94: a98 and d40 (the mark of a new model; one that is gone is not in the list at all).

Rows that HX-88 to HX-93 also closed without naming them above: a21, a43, a49, a54, a56, a58, a60, a61, a77, d21, d72, e26; a57 was left out in HX-88.

**Still open** (HX-94), none of them asked for by Marco yet: a55 and a74 (a card from the agent: a template, a link to open), a59 (pictures and searches in the output of a
tool), a73 (what an agent says in the middle of its work, apart), a81 (a subagent with a box of its own), c1 and c3 (letters in the launcher, order of the panel's tabs), c127
(settings with a default for every project), d1 and d4 (more places to read a quota), d30 and d31 (variables and launch options of each agent), d44 and d45 (Codex extras, OpenCode's own agents), d62 (12 or 24 hours), d73 and d74 (less work in the background on battery or locked), d81 (which chats an update
stops), e4, e12, e28, e39 and e40 (the last three chats on the icon, what each device shows, a port of the PC on the phone, the command on PATH, devices from the terminal).

## Missing and half, most useful for Marco first

The order is my judgment. Row ids are table letter + position among that table's NO/PARTLY rows. T3 paths are from the T3 clone; the line is the first keyword match, a pointer rather than a verified anchor (no line = not located). Huo paths are relative to `baton/`. S under an hour, M half a day, L more.

| # | row | state | feature | what exactly is lacking | T3 file:line | where in Huo | effort |
|---|---|---|---|---|---|---|---|
| 1 | c117 | half | Terminal and chat links open in the preview | localhost links inside chat answers do not open in the web view (terminal links do) | docs/user/browser.md:11 | static/chat-common.js answer links -> huo:web (workbench-screen.js:47) | S |
| 2 | a53 | missing | Link menu: built-in browser, system browser, copy link | no link menu: open in web view / in the browser / copy link | apps/web/src/components/chat/externalLinkContextMenu.ts | static/chat-common.js | S |
| 3 | b18 | half | Copy submenu: project path, branch, thread ID | copy submenu has link, branch, markdown, id; no project folder path | apps/web/src/components/threadActionMenu.logic.ts:33 | static/chat-common.js:1532 | S |
| 4 | d79 | half | Delete old logs and browser artifacts now | storage view shows sizes; no button to delete old logs and uploads | apps/web/src/components/settings/StorageSettings.tsx:345 | routes/settings.py, storage view | S |
| 5 | c74 | half | Automatic cleanup after N days | chat copies are never cleaned by age (only task worktrees) | docs/user/project-settings.md:35 | chat_copies.py, worktree_cleanup.py | M |
| 6 | c88 | half | Run on new copy | the on_copy commands run for chat copies only, not for task worktrees | docs/user/t3-json.md:3 | runner.py / worktree.py | S |
| 7 | a30 | half | Goals with pause, resume, show, clear and a criterion | goal can only be ended: no pause, resume or show | docs/user/composer.md:124 | chat_goal.py, chat.html | M |
| 8 | a62 | half | History is carried over on provider switch, restart or fork, within a budget, favouring first request, recent turns and command results | older messages are dropped; first request not kept first; tool output not carried | docs/user/portable-handoffs.md:3 | chat_handover.py | M |
| 9 | a63 | half | Omitted history can be fetched by the new agent on demand | the new agent is not told how to read what was left out (only the outside MCP can) | docs/user/portable-handoffs.md:12 | chat_handover.py, chats_mcp.py | M |
| 10 | d21 | half | Per-provider banner: not installed, not signed in, broken, unsupported version, with Refresh and Dismiss | no banner when a CLI is missing, signed out or broken (only outages and a version line) | apps/web/src/components/chat/ProviderStatusBanner.tsx:112 | provider_status.py, chat.html | M |
| 11 | a72 | half | Provider status banner with refresh and setup link | same banner: no refresh button or setup link | apps/web/src/components/chat/ProviderStatusBanner.tsx:170 | chat.html, provider_status.py | M |
| 12 | d75 | half | Keep the PC awake while agents work, including while watching PRs | PC is kept awake for tasks and chats, not while only a followed PR is being watched | apps/web/src/components/settings/SettingsPanels.tsx:634 | web.py:481 | S |
| 13 | b32 | half | Threads settle automatically when the PR is merged/closed or after inactivity | conversations are put away only by inactivity, not when their PR is merged or closed | docs/user/triage.md | pull_watch.py, chat_history.py | S |
| 14 | b31 | half | Settle / un-settle a thread (done, out of the way but not archived) | no 'settled' state between open and archived | docs/user/triage.md | chat_history.py, chat-common.js | M |
| 15 | b4 | half | Separate Active / Working / Snoozed / Settled sections | no Active / Working / Snoozed / Settled sections | apps/web/src/components/Sidebar.tsx:33 | static/chat-common.js list | M |
| 16 | c31 | half | Draft PR / edit PR title and body before creating | no draft / title / body before creating the PR (editable only afterwards) | apps/web/src/components/GitActionsControl.tsx:188 | git_actions.py, workbench-git.js | M |
| 17 | c39 | missing | Follow the repo's PR template | the repository's PR template is ignored | docs/user/source-control.md | commit_writer.py, git_actions.py | M |
| 18 | c38 | missing | Custom commit/PR instructions, Conventional Commits | no custom commit/PR instructions or Conventional Commits switch | docs/user/source-control.md | commit_writer.py, settings | M |
| 19 | c41 | missing | Remove agent credits from commits on merge | agent credit lines are not stripped on merge | docs/user/source-control.md:65 | review_merge.py / pulls.py | S |
| 20 | c32 | missing | Cancel a running push / commit&push | a running push cannot be cancelled | docs/user/source-control.md:41 | git_actions.py, workbench-git.js | S |
| 21 | e5 | half | Attach a photo straight from the camera, scan a QR | no 'take a photo' button (capture=); only Android's chooser | apps/mobile/src/features/threads/ComposerCamera.tsx:22 | chat.html file input | S |
| 22 | a2 | missing | A shortcut pastes a long text inline instead (Ctrl+Shift+V) | no Ctrl+Shift+V to paste a long text inline ('Insert as text' on the chip exists) | docs/user/composer.md:8 | static/chat-common.js paste | S |
| 23 | a10 | half | Upload starts on attach, with progress, retry and "attach again" | upload has progress but no retry | apps/web/src/components/chat/ComposerAttachmentStrip.tsx:370 | static/chat-files.js | S |
| 24 | a49 | missing | Task lists you can tick | task lists cannot be ticked | apps/web/src/components/ChatMarkdown.tsx:1567 | static/chat-read.js / answer renderer | S |
| 25 | a54 | missing | Toggle an answer between rendered and Markdown source | no rendered/source switch for an answer | apps/web/src/components/ChatMarkdown.tsx:25 | static/chat-common.js message menu | S |
| 26 | a56 | half | Cite a selection, comment on the chip, jump to the source | quoting exists; no chip with comment or jump back to the source | docs/user/composer.md:77 | static/chat-marks.js | M |
| 27 | a57 | half | Older turns load on demand | all turns load at once (slow on the phone) | apps/web/src/components/chat/MessagesTimeline.tsx:378 | routes/chat.py, chat-common.js | M |
| 28 | a58 | half | "Sending…" state on a message | no 'Sending...' state on a message | apps/web/src/components/chat/TimelineUserMessageRow.tsx:205 | static/chat-common.js | S |
| 29 | a21 | half | Steer into the running turn, with a "waiting to be read" badge | no 'waiting to be read' badge on a steered message | apps/web/src/components/chat/TimelineUserMessageRow.tsx:1423 | static/chat-common.js, chat_queue.py | S |
| 30 | a60 | half | Markers for "context compacted" and "cut off by a steer" | no 'cut off by a steer' marker (restart cut only) | apps/web/src/components/chat/MessagesTimeline.tsx:677 | static/chat-common.js | S |
| 31 | a59 | half | Tool calls with status, output and diffs | tool calls: no image or search-result viewer, no 'load full output' | apps/web/src/components/chat/V2ItemInspector.tsx:18 | static/chat-common.js tool cards | M |
| 32 | a69 | half | Typing while an approval waits declines it with that feedback | deny-with-a-note works for Claude only | docs/user/permission-modes.md:26 | chat_approvals.py, chat_codex.py | M |
| 33 | a73 | missing | Messages the agent sends to the user mid-work, shown apart | messages the agent sends mid-work are not shown apart | apps/web/src/components/chat/TimelineAssistantRows.tsx:38 | chat_steps.py, chat-common.js | M |
| 34 | a77 | missing | A git push hook's questions reach the user | a push hook's questions do not reach you | docs/user/permission-modes.md:22 | git_actions.py, git_hooks/ | M |
| 35 | a71 | half | Card showing own-copy (worktree) setup, with cancel and "work locally" | no setup progress card for the own copy, with cancel / work locally | apps/web/src/components/chat/WorktreeSetupCard.tsx:31 | chat_copies.py, chat.html | M |
| 36 | c73 | half | Setup progress card: ready/failed, open terminal, retry | no ready/failed setup card with retry and open terminal | docs/user/project-settings.md:69 | chat_copies.py, project_commands.py | M |
| 37 | c89 | missing | Wait for setup before the agent starts (async) | no choice between waiting for setup or starting the agent meanwhile | docs/user/t3-json.md:32 | chat_copies.py | M |
| 38 | c99 | half | Resizable output panel of an agent's commands | agent command output panel cannot be resized | apps/web/src/components/chat/CommandOutputPanel.tsx:43 | static/chat.css | S |
| 39 | c17 | half | Find in the diff (mod+f, next/previous) | no find inside a diff | docs/user/diffs.md:16 | workbench-git.js / workbench-find.js | S |
| 40 | c18 | half | Open the diff by itself when a turn ends | diff does not open by itself when a turn ends | docs/user/diffs.md:16 | workbench-git.js, settings | S |
| 41 | c16 | half | Hide test files / code only | 'code only' exists on task PR files, not on chat Changes | apps/web/src/components/DiffPanel.tsx:314 | workbench-git.js | S |
| 42 | c15 | missing | File tree beside the diff | no file tree beside the diff | apps/web/src/components/DiffPanel.tsx:24 | workbench-git.js | M |
| 43 | c20 | missing | Drag a file from the tree to mention it | cannot drag a file from the tree to mention it | apps/web/src/components/files/fileTreeDragMention.ts:2 | workbench-views.js | S |
| 44 | a19 | missing | A file outside the project can be opened read-only | a file outside the project cannot be opened read-only | docs/user/composer.md:48 | file_views.py, routes/workbench.py | M |
| 45 | c30 | missing | Files outside the workspace, read only | files outside the workspace are not viewable | docs/user/diffs.md:23 | file_views.py | M |
| 46 | a17 | half | Preview an attached file (rendered Markdown/HTML/CSV, audio, zip browsing, password) | no in-app preview of an attached document or HTML (plain text or download) | docs/user/composer.md:36 | routes/chat.py, static/viewer.js | M |
| 47 | a1 | half | Long messages are accepted, up to 120,000 characters | limit is 20,000 characters against 120,000 | docs/user/composer.md:7 | agent_chat.py:97 MAX_PROMPT_CHARS | S |
| 48 | a65 | missing | The handoff size cap is configurable | handover size cap not configurable | docs/user/portable-handoffs.md:14 | chat_handover.py, settings | S |
| 49 | a27 | half | ":skill-name" expands a skill inside a sentence; option to list skills under "/" | no ':skill' expansion inside a sentence | docs/user/composer.md:170 | static/composer-menu.js | S |
| 50 | a33 | half | "@" a model to have part of the work delegated to it | no '@model' to delegate part of the work from the box | docs/user/subagents.md:12 | static/composer-menu.js, delegate.py | M |
| 51 | a81 | half | App-delegated subagents with another model, own composer and worktree | no live delegated chat with its own composer from a conversation | docs/user/subagents.md:1 | chat_helpers.py, delegate.py | L |
| 52 | a25 | half | Send one prompt to several models at once | Compare takes two agents only | docs/user/composer.md:143 | chat_compare.py, compare.html | M |
| 53 | a43 | half | "Copy prompt link" from the palette or a sent message | 'copy prompt link' only from the send menu, not from a sent message or the palette | docs/user/prompt-links.md:9 | static/chat-common.js, workspace-jump.js | S |
| 54 | b69 | half | "Triage": ask an agent to investigate a problem in the app itself, with its logs | only background errors can be 'investigated'; no general button that hands logs to an agent | docs/user/faq.md | diagnostics.py | M |
| 55 | e42 | half | `t3 trace`, `t3 triage`, `t3 feedback`: diagnose and report a bug of the app with an agent | same, from anywhere (diagnose a bug of Huo itself) | docs/user/cli.md:53 | diagnostics.py, thread_cli.py | M |
| 56 | d84 | half | A doctor command that checks the installation | no doctor command that checks the installation | docs/user/background-service.md:99 | __main__.py, diagnostics.py | M |
| 57 | e41 | missing | `t3 doctor`: database size and reclaim space | no command for database size and reclaim (the page does VACUUM) | docs/user/cli.md:49 | __main__.py | S |
| 58 | d83 | missing | Run as a background service that starts with the PC (install, status, uninstall) | no install / status / uninstall of Huo as a Windows logon service | docs/user/background-service.md:3 | __main__.py, scripts/ | M |
| 59 | e36 | missing | One command that installs it to run in the background at logon (status, restart, uninstall) | same command, from the CLI | docs/user/cli.md:3 | __main__.py, scripts/ | M |
| 60 | d72 | half | The warning names the agents using most and lets you force-stop them; disk-IO warning | load warning does not name the agents or offer force stop; no disk IO | docs/user/background-service.md:66 | web.py warning, usage page | M |
| 61 | b16 | half | Warning when the machine is overloaded, naming the agents using it, with force stop and dismiss | no CPU/RAM pressure notice tied to the chats | apps/web/src/components/sidebar/SidebarHostPressureWarning.tsx:250 | chat list, programs page | M |
| 62 | e26 | half | See host pressure (CPU/memory) next to threads | no host load shown beside the chat list | apps/mobile/src/features/home/HostPressurePill.tsx:11 | chat list | S |
| 63 | a39 | half | Setting for context window size / usage shown | context window size cannot be chosen | docs/user/composer.md:1 | chat_settings.py, chat.html | S |
| 64 | d20 | half | Context window meter: used of maximum, with input/cached/output | meter has no input / cached / output split | apps/web/src/components/chat/ThreadDetailsUsage.tsx:356 | chat-common.js context meter | S |
| 65 | a104 | half | Keys for pin, settle, popout, regenerate title, copy reference, undo, branch, workspace, worktree | no keys for popout, regenerate title, workspace / worktree | apps/web/src/components/settings/KeybindingsSettings.tsx | static/keys.js | S |
| 66 | a95 | half | Favourite models and number keys to pick | favourites exist; no number keys to pick | apps/web/src/components/chat/ModelPickerSidebar.tsx:62 | static/chat-common.js picker | S |
| 67 | c69 | half | Copy PR link / number by key | no key to copy the PR link | keybindings.ts | static/keys.js | S |
| 68 | c1 | half | "Open a surface" launcher listing what can be opened | launcher has no single-letter keys or reasons for disabled items | apps/web/src/components/RightPanelTabs.tsx:558 | workbench.js | S |
| 69 | c3 | missing | Drag to reorder tabs | panel tabs cannot be reordered | apps/web/src/components/RightPanelTabs.tsx:33 | workbench.js | S |
| 70 | b5 | half | Filter the sidebar by one or more projects | sidebar filters one project at a time | apps/web/src/components/sidebar/SidebarProjectScopeMenu.tsx:43 | chat-common.js | S |
| 71 | b34 | half | Recent searches, with clear history | no recent searches in the sidebar | apps/web/src/components/Sidebar.tsx:3819 | chat-common.js search | S |
| 72 | b29 | missing | Edit the snooze presets | snooze presets are fixed | apps/web/src/components/settings/SnoozePresetsSettings.tsx:3 | settings.html, chat_history.py | S |
| 73 | b21 | missing | Move a thread to another project | a conversation cannot be moved to another project | apps/web/src/components/threadActionMenu.logic.ts:30 | chat_history.py, routes/chat.py | M |
| 74 | b22 | missing | Turn a no-project thread into a project | a no-project conversation cannot become a project | apps/web/src/components/threadActionMenu.logic.ts:11 | chat_projects.py | M |
| 75 | b66 | half | Import or resume conversations made in Claude Code / Codex outside the app | resumes the last 15 CLI sessions; no bulk import | docs/user/thread-migration.md | routes/chat.py:1197, agent_chat.py:1030 | M |
| 76 | b7 | missing | Drag to reorder pinned/active threads or projects by hand | no hand-ordering of pinned chats or projects | docs/user/thread-sidebar.md:42 | chat-common.js, chat_history.py | M |
| 77 | b8 | missing | Custom thread groups: create, rename, add/move thread, delete | no custom thread groups | docs/user/thread-sidebar.md:50 | chat_history.py, chat-common.js | L |
| 78 | b13 | missing | Back / forward buttons between visited views | no back / forward buttons (the browser's only) | apps/web/src/keybindings.ts:79 | templates/base.html | S |
| 79 | a61 | half | Two-finger swipe goes back/forward | Back does not step between chats; no swipe for it | apps/web/src/components/HistorySwipeNavigation.tsx:7 | static/back.js, chat-swipe.js | S |
| 80 | c43 | half | Provider status page: detected, signed in, rescan, save token | no page showing whether GitHub is signed in, with rescan / token | docs/user/source-control.md:7 | settings.html, github.py | M |
| 81 | c44 | missing | GitHub sign-in by device code from the app | no device-code sign-in from the app (use gh auth login) | docs/user/source-control.md:61 | github.py | M |
| 82 | c45 | missing | Several GitHub accounts, per owner or repo | one GitHub account only | docs/user/source-control.md:20 | github.py | M |
| 83 | c53 | half | Rerun or approve fork workflows from the page | can rerun failed checks; cannot approve fork workflows | docs/user/source-control.md:67 | pulls.py, pulls.html | S |
| 84 | c65 | missing | Agents read/open/update/merge PRs through app tools | agents have no app tools to read/open/merge PRs (they use gh) | docs/user/source-control.md:24 | chats_mcp.py, pulls.py | M |
| 85 | c75 | half | Cleanup rules: on settle, merged PR, no commits, keep local changes modes | cleanup is by age only: no merged-PR / no-commits / on-settle rules | docs/user/project-settings.md:42 | worktree_cleanup.py | M |
| 86 | d78 | half | Separate cleanup rules for deleted, merged, inactive and settled threads, with a last-run report | one age rule, no last-run report | apps/web/src/components/settings/StorageSettings.tsx:762 | worktree_cleanup.py | M |
| 87 | c76 | missing | Capture and log retention setting | log retention not configurable | docs/user/project-settings.md:47 | settings, config.py | S |
| 88 | c77 | missing | Choose where worktrees live | worktree location cannot be chosen | docs/user/project-settings.md:9 | config.py, worktree.py | S |
| 89 | d77 | missing | Choose where worktrees are created | same, as a setting | apps/web/src/components/settings/StorageSettings.tsx:76 | config.py, settings.html | S |
| 90 | c127 | half | Settings for the whole machine with per-project overrides, inheritance, reset | no machine-wide settings with per-project inheritance (project overrides exist) | docs/user/project-settings.md:5 | own_settings.py | M |
| 91 | c90 | missing | Stop when the thread settles / run on settle | no stop or run when a conversation settles | docs/user/t3-json.md:40 | project_commands.py | M |
| 92 | c91 | missing | Preview URL per action, open preview automatically | no preview URL per project command | docs/user/t3-json.md:38 | project_commands.py, web_view.py | S |
| 93 | c87 | missing | Keybinding per script | no key per project command | apps/web/src/components/ProjectScriptsControl.tsx:107 | project_commands.py, keys.js | S |
| 94 | c86 | missing | Icon per action, one primary button | no icon per command or primary button | apps/web/src/components/ProjectScriptsControl.tsx:29 | project.html | S |
| 95 | c80 | missing | Sparse checkout patterns | no sparse checkout patterns | docs/user/t3-json.md:24 | worktree.py | S |
| 96 | d81 | half | Confirmation listing which active threads will pause and resume | update confirmation does not list the chats that will pause | docs/user/updating.md:12 | self_update.py, settings.html | S |
| 97 | a102 | missing | Branch names written by a model | branch names are slugs, not written by a model | docs/user/text-generation.md:3 | chat_copies.py:89 | S |
| 98 | d47 | half | Same generator for thread titles and branch names | same generator not used for branch names | docs/user/text-generation.md:3 | chat_titles.py, chat_copies.py | S |
| 99 | a98 | missing | "New" and "unavailable" markers on models | no 'new' / 'unavailable' markers on models | apps/web/src/components/chat/ModelListRow.tsx:34 | model_lists, chat-common.js picker | S |
| 100 | d40 | missing | "New model" badge | no 'new model' badge | apps/web/src/components/chat/ModelListRow.tsx:95 | same picker | S |
| 101 | d31 | half | Extra launch arguments and a custom binary path per provider | custom binary only by BATON_*_BIN; no launch arguments in the app | docs/user/providers-claude.md:26 | agents.py, settings.html | M |
| 102 | d30 | missing | Per-provider environment variables, marked sensitive | no per-provider environment variables | apps/web/src/components/settings/ProviderInstanceCard.tsx:26 | agent_prefs.py, settings.html | M |
| 103 | d45 | missing | Personas/agent presets selector for a session | no selector for OpenCode custom agents | docs/user/providers-opencode.md | chat_settings.py | M |
| 104 | d44 | missing | Persistent reasoning and similar Codex extras (image generation, cyber access option) | Codex extras (persistent reasoning, image generation) not offered | docs/user/providers-codex.md:50 | chat_codex.py | S |
| 105 | d23 | missing | Install a missing CLI from the app | a missing CLI cannot be installed from the app | apps/web/src/components/settings/ProviderSetupSection.tsx:57 | agent_updates.py, settings.html | M |
| 106 | d35 | half | Use Antigravity as a managed runtime (install, update, remove) | agy can be updated, not installed or removed | docs/user/providers-antigravity.md:3 | agent_updates.py | M |
| 107 | e4 | missing | The same menu lists the 3 last threads | app icon shortcuts are fixed; no last 3 conversations | apps/mobile-nitro/src/features/shortcuts/appShortcuts.ts:13 | routes/api.py manifest, pwa.py | S |
| 108 | a8 | missing | HEIC photos are converted | HEIC photos are not converted | docs/user/composer.md:23 | chat_files.py | M |
| 109 | a13 | missing | Pictures show as thumbnails and can be placed as inline chips within the text | pictures cannot be placed as chips inside the text | docs/user/composer.md:8 | static/chat-files.js | M |
| 110 | a36 | missing | Context shows as inline chips placed within the sentence | context is not shown as inline chips in the sentence | apps/web/src/components/ContextChip.tsx:8 | static/chat-editor.js | L |
| 111 | a3 | missing | Markdown is formatted live in the box (lists, quotes, headings, code with language, Tab indent) | no live Markdown formatting in the box | apps/web/src/components/ComposerPromptEditorTiptap.tsx:100 | static/chat-editor.js | L |
| 112 | a86 | half | Language choice, translation, personal and project dictionaries, silence and filler removal | dictation: no translation and no per-project dictionary | docs/user/voice-input.md:20 | voice.py, settings | M |
| 113 | a88 | half | Send while still recording; pick microphone; test mic and model | no microphone picker or test | docs/user/voice-input.md:19 | static/voice.js | S |
| 114 | c13 | missing | Colour-blind diff palette | no colour-blind diff palette | docs/user/diffs.md:35 | style.css | S |
| 115 | d58 | missing | Diff colour choice (e.g. colour-blind friendly) | same, as a setting | apps/web/src/components/settings/SettingsPanels.tsx:502 | settings.html, style.css | S |
| 116 | d62 | missing | Timestamp format setting (12/24 h, locale) | no 12/24 h choice | apps/web/src/components/settings/SettingsPanels.tsx:168 | settings.html | S |
| 117 | e14 | missing | Change the interface language on each device | language is server-wide, not per device | apps/mobile/src/features/settings/SettingsLanguageRouteScreen.tsx:17 | i18n.py | M |
| 118 | e12 | missing | Choose per device what thread rows show and which navigation tabs appear | no per-device choice of row contents and tabs | apps/mobile/src/features/settings/ThreadRowLayoutLanes.tsx:2 | static/chat-common.js, base.html | M |
| 119 | b14 | missing | Choose which navigation links the sidebar shows | navigation links are fixed | apps/web/src/components/settings/SidebarNavigationSettings.tsx:25 | templates/base.html:290 | S |
| 120 | e23 | missing | Approve each new device with a short code | a new device is not approved with a short code | docs/user/remote-access.md:15 | devices.py | M |
| 121 | e24 | missing | Give a paired client limited permissions | no limited-permission paired device | docs/user/remote-access.md:145 | devices.py, auth.py | M |
| 122 | e40 | missing | Manage devices, sessions and tokens from the command line | devices and tokens cannot be managed from the command line | docs/user/cli.md:36 | __main__.py, devices.py | S |
| 123 | e37 | missing | `t3 status` / `t3 pair`: print how devices can reach the host, with QR | no status/pair command printing the address and QR | docs/user/cli.md:17 | __main__.py, reach.py | S |
| 124 | e39 | missing | Install the command on PATH from Settings | no 'put the command on PATH' button | apps/web/src/components/settings/CliCommandSettingsRow.tsx:20 | settings.html | S |
| 125 | e28 | missing | "Open on this device": forward the PC's port so it opens locally | no 'open this PC port on this device' | docs/user/remote-access.md:82 | web_view.py | L |
| 126 | d73 | missing | Activity profile (Balanced, Performance, Battery saver) and advanced intervals | no activity profile | apps/web/src/components/settings/BackgroundActivitySettings.tsx:43 | background.py | M |
| 127 | d74 | missing | Pause background work when locked or on battery | background work does not pause on battery or lock | docs/user/diagnostics.md:9 | background.py | M |
| 128 | c27 | missing | Password-protected documents | password-protected documents | docs/user/diffs.md | static/viewer.js | S |
| 129 | a4 | missing | Text direction follows right-to-left writing | no dir=auto for right-to-left text | apps/web/src/components/ComposerPromptEditorTiptap.tsx:82 | chat.html | S |
| 130 | a55 | missing | "Use template" / "Open app" on agent artifacts | no 'use template / open app' on agent artifacts | apps/web/src/components/ChatMarkdown.tsx:379 | chat-common.js | S |
| 131 | a74 | missing | Ask the user to open a link | no card asking you to open a link | apps/web/src/components/chat/LinkRequestCard.tsx:107 | chat_asks / chat-asks.js | S |
| 132 | c42 | missing | GitLab, Gitea/Forgejo, Bitbucket, Azure, etc. | GitHub only (no GitLab, Gitea, Bitbucket, Azure) | docs/user/source-control.md:3 | github.py | L |
| 133 | d1 | missing | Limits from a provider's passive or official sources (Claude, Codex, OpenCode Go, Gemini/Antigravity) | fewer provider limit sources than T3 | docs/user/usage.md:29 | quotas.py | M |
| 134 | d4 | missing | Add a custom HTTP quota source (URL returning accounts and windows, optional token) | no custom HTTP quota source | docs/user/usage.md:16 | quotas.py | M |
| 135 | d33 | missing | Connect to an external OpenCode server with URL and password | cannot connect to an external OpenCode server | docs/user/providers-opencode.md:13 | chat_settings.py, agents.py | M |
| 136 | d34 | missing | Add other agents through the ACP Registry or a local ACP command, with updates and sign-in | no other agents through ACP | docs/user/providers-acp.md:3 | agents.py | L |
| 137 | d36 | missing | Drive Grok, Cursor, Kiro, Muse, Pi or fx agents | no Grok, Cursor, Kiro, Muse, Pi, fx | docs/user/providers-grok.md:1 | agents.py | L |
| 138 | b39 | missing | Theme editor with custom colours | no theme editor | apps/web/src/components/settings/ThemeEditorPanel.tsx:14 | style.css, settings | L |
| 139 | d50 | missing | Choose among several themes, different ones for light and dark | no several themes per light and dark | docs/user/appearance.md:3 | theme.js | M |
| 140 | d51 | missing | Create, edit, inspect, filter colours; import T3/VS Code themes; export JSON | no theme create / import / export | apps/web/src/components/settings/ThemeEditorPanel.tsx:423 | theme.js | L |
| 141 | d52 | missing | Custom CSS and restyling by the agent | no custom CSS | docs/user/appearance.md:3 | settings.html | S |
| 142 | d53 | missing | Background image | no background image | docs/user/appearance.md:41 | settings.html | S |
| 143 | d55 | missing | Contrast and glass/translucency sliders | no contrast or translucency sliders | apps/web/src/components/settings/AppearanceSettingsPanel.tsx:11 | settings.html | S |
| 144 | d61 | missing | Effort display style and composer context toggle | no effort display style or context toggle | apps/web/src/components/settings/AppearanceSettingsPanel.tsx:9 | settings.html | S |
| 145 | b47 | half | "when" conditions and a keybindings.json file | no keybindings file and no 'when' conditions | docs/user/keybindings.md:31 | keys.js, keys.py | M |
| 146 | b67 | missing | Welcome wizard: install and sign in each agent | no welcome wizard (sign-in part is out anyway) | docs/user/welcome-page.md:3 | new page | L |
| 147 | e46 | missing | Welcome page that installs and signs in each agent with buttons | same, seen from the phone table | apps/web/src/components/onboarding/WelcomePage.tsx:433 | new page | L |
| 148 | e48 | missing | Labs page to switch experimental features on and off | no Labs switches for experimental features | apps/web/src/components/settings/LabsSettingsPanel.tsx:45 | settings.html | S |

## Not worth building

- **More providers and agents** (d34, d36, d33, d23, d35): he uses four CLIs, all present and installed already.
- **Theming** (b39, d51-d53, d61): much surface to maintain for one owner; four sets of colours, by day and by night, are enough (HX-93).
- **GitLab, Bitbucket, Azure** (c42), **several GitHub accounts** (c45), **device-code sign-in** (c44): his repositories are on GitHub with one account and `gh`.
- **Right-to-left, HEIC, password documents** (a4, a8, c27): he writes in Spanish on Windows and Android.
- **Live Markdown composer and inline chips** (a3, a36, a13): L effort, a rewrite of the box for looks.
- **Approval codes** (e23): a single owner behind Tailscale. A device that only looks (e24) is there since HX-93.
- **Welcome wizard and Labs** (b67, e46, e48): he is already set up.
- **Thread groups and hand ordering** (b7, b8): folders, pins and search already cover it.

## Said done but not found

- **HX-58, "copy link, branch or path"** (handoff and parity summary): the copy submenu (`baton/static/chat-common.js` around line 1532) has link, branch, Markdown and id. I found no project folder path (row b18). This is the only one I found.
- `docs/t3code-parity.md` still lists HX-80 with no state, as expected while it is being built.

## Out (left out on purpose)

Rows: a37, a38, a68, a70, a85, a87, a90, a91, a93, a94, b59, b63, b65, c7, c46, c54, c58, c60, c63, c64, c79, c82, c83, c84, c85, c92, c101, c110, c111, c113, c114, c115, c116, c119, c120, c123, c129, d3, d8, d14, d25, d28, d29, d32, d48, d68, d69, e2, e18, e29, e31, e33, e34, e35, e45. Reasons are in "Stays out, and why" of `docs/t3code-parity.md` or in the "Left out" part of the handoff section of the piece that touched them.

## Building (HX-80)

Rows: b60, b61.

## Done

Rows: a5, a6, a7, a9, a11, a12, a14, a15, a16, a18, a20, a22, a23, a24, a26, a28, a29, a31, a32, a34, a35, a40, a41, a42, a44, a45, a46, a47, a48, a50, a51, a52, a64, a66, a67, a75, a76, a78, a79, a80, a82, a83, a84, a89, a92, a96, a97, a99, a100, a101, a103, a105, b1, b2, b3, b6, b9, b10, b11, b12, b15, b17, b19, b20, b23, b24, b25, b26, b27, b28, b30, b33, b35, b36, b37, b38, b40, b41, b42, b43, b44, b45, b46, b48, b49, b50, b51, b52, b53, b54, b55, b56, b57, b58, b62, b64, b68, b70, c2, c4, c5, c6, c8, c9, c10, c11, c12, c14, c19, c21, c22, c23, c24, c25, c26, c28, c29, c33, c34, c35, c36, c37, c40, c47, c48, c49, c50, c51, c52, c55, c56, c57, c59, c61, c62, c66, c67, c68, c70, c71, c72, c78, c81, c93, c94, c95, c96, c97, c98, c100, c102, c103, c104, c105, c106, c107, c108, c109, c112, c118, c121, c122, c124, c125, c126, c128, c130, c131, c132, c133, c134, c135, d2, d5, d6, d7, d9, d10, d11, d12, d13, d15, d16, d17, d18, d19, d22, d24, d26, d27, d37, d38, d39, d41, d42, d43, d46, d49, d54, d56, d57, d59, d60, d63, d64, d65, d66, d67, d70, d71, d76, d80, d82, d85, e1, e3, e6, e7, e8, e9, e10, e11, e13, e15, e16, e17, e19, e20, e21, e22, e25, e27, e30, e32, e38, e43, e44, e47.
