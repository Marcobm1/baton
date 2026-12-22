# Area C: right panel, source control, worktrees, terminal, browser preview, project settings

T3 Code at 1e3b5b8d; Huo (wmain) main at 7deeb0d. Read-only survey: nothing was run.
T3 refs are docs/user/*.md unless they are component or package files. Huo paths are under `baton/`.
"not seen" = searched and not found, without running the app.

## Right panel

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Side panel with tabs beside the chat, show/hide, maximise | RightPanelTabs.tsx; keybindings.ts:67-93 | YES | static/workbench.js:73-155; Ctrl+Alt+B | – | – |
| "Open a surface" launcher listing what can be opened | RightPanelTabs.tsx ~395-520 | PARTLY | workbench.js:227 list and "+"; no single-letter keys, no disabled-with-reason | S | low: cosmetic |
| Tab menu: rename, duplicate, copy path, close others / to the right / all | RightPanelTabs.tsx ~259 | NO | only × / middle click / Delete | S | low |
| Drag to reorder tabs | RightPanelTabs.tsx | NO | not seen in workbench.js | S | low |
| Reopen the last closed tab | keybindings.ts (mod+shift+t) | NO | not seen | S | low |
| Tabs and width survive a reload | rightPanelStore.ts | YES | workbench.js:36-39 | – | – |
| Full-screen sheet on the phone | apps/web | YES | workbench.js:79,104 | – | – |
| Keys for tabs (close with mod+w, new, next) | keybindings.ts:67-93 | PARTLY | arrows between tabs, Delete closes; Ctrl+D / Ctrl+P open Changes / Files (chat-keys.js) | S | low |
| Subagents view in the panel | rightPanelStore.ts:30-48 | PARTLY | Work tab shows tasks, teams, debates (workbench.js:459); not seen for a CLI's own subagents there | M | medium: see what helpers do |
| Side chat as a panel tab | RightPanelTabs.tsx | PARTLY | "ask aside" menu (templates/chat.html, data-ask-aside); not a tab (docs/workbench.md) | M | low |
| Linked PR / issue tabs in the panel | rightPanelStore.ts:30-48 | NO | PR only on /tasks/{id} and a link in the Git bar | M | medium |

## Diffs and files

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Uncommitted changes | diffs.md | YES | workbench.py:229 scope working | – | – |
| Branch against its base | diffs.md | YES | scope branch, workbench.py:215 | – | – |
| Changes of one turn, any earlier turn | diffs.md | PARTLY | latest turn only (routes/workbench.py:62-72); inline cards show each edit | S | medium |
| Single commits (last 100) and their diffs | diffs.md, source-control.md | NO | no log view anywhere in workbench.py | M | medium: review what agents committed |
| Choose what to compare with (other base branch) | DiffPanel* | NO | base is always the main branch (workbench.py:206) | S | low |
| Stacked / side by side | diffs.md | YES | workbench.js:510 (wide screens) | – | – |
| Word wrap | DiffPanel* | YES | workbench.js:512 | – | – |
| Hide whitespace changes | diffs.md | NO | patch() has no -w (workbench.py:266) | S | medium: reformat noise |
| Colour-blind diff palette | diffs.md | NO | no setting | S | low |
| Syntax colours in diffs and file view | diffs.md | NO | code-colour.js is loaded only by chat.html and townhall_detail.html and not used by workbench.js | S | medium: readability, code exists |
| Expand / collapse all files, +/- totals | DiffPanel* | YES | workbench.js:504 (first 40) | – | – |
| File tree beside the diff | DiffPanel* | NO | flat list | M | low |
| Hide test files / code only | DiffPanel* | PARTLY | "Code only" on the task's PR files (_pr_files.html); not in chat Changes | S | low |
| Find in the diff (mod+f, next/previous) | diffs.md | PARTLY | browser find over opened files only | M | low |
| Open the diff by itself when a turn ends | diffs.md | PARTLY | inline diff card opens once (chat-common.js:2813); panel does not; no setting | S | low |
| Comment on a diff or file line, sent with the next message | diffs.md | YES | workbench.js:276 | – | – |
| Comment on a range of lines, or a selection ("quote") | diffs.md, FileSelectionToolbar | PARTLY | one line per comment | S | medium |
| Lazy file tree, ignored files dimmed | files/ | YES | workbench.py:395; workbench.js:569-622 | – | – |
| Search files by name | project file picker | YES | workbench.py:468; Ctrl+P | – | – |
| Drag a file from the tree to mention it | fileTreeDragMention.ts | PARTLY | "mention @" button and @ search; no drag | S | low |
| Open a file the agent named in its reply with one click | diffs.md | NO | no link from chat text to the panel found in chat-common.js (not sure) | S | high: daily friction |
| Edit a file and save, with conflict handling | diffs.md | NO | read only (docs/workbench.md); only "open in editor" on the PC | L | medium: quick fixes from phone |
| Open in the local editor | files/ | YES | routes/workbench.py:75; workbench.js:651 (only on the PC) | – | – |
| Copy contents / path | files/ | YES | workbench.js fileView | – | – |
| Images | files/ | YES | workbench.py:52 (png/jpg/gif/webp, no svg) | – | – |
| Rendered Markdown (and Mermaid) | diffs.md | NO | shown as source in the panel | S | high: he reads docs and plans |
| Rendered HTML, CSV/TSV table | diffs.md | NO | text only | M | medium |
| PDF preview | diffs.md | NO | "binary" note | S | medium: phone reading |
| Office, EPUB, notebook, audio/video, fonts, ZIP browsing | diffs.md, files/ | NO | binary note | L | low |
| Password-protected documents | files/ | NO | no document viewers | M | low |
| Large file "Load anyway" | diffs.md | NO | cut at 400k chars / 3000 rows (workbench.py:45) | S | low |
| Download a file to the device | useFileDownload | NO | no endpoint | S | medium: get files onto the phone |
| Files outside the workspace, read only | diffs.md | NO | inside() confines to the folder; deliberate | S | low |
| Secret files never shown | (none in T3 docs) | YES | workbench.py secret(); Huo extra | – | – |

## Git actions and source control

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Current branch, ahead/behind, PR link | GitActionsControl* | YES | git_actions.py:67; workbench-git.js:9-43 | – | – |
| Commit choosing files, message written by AI if empty | source-control.md | YES | git_actions.py:218; commit_writer.py | – | – |
| Push, commit & push, create PR, commit-push-PR | source-control.md | YES | git_actions.py ACTIONS; routes/workbench.py:185 | – | – |
| Draft PR / edit PR title and body before creating | GitActionsControl* | NO | the button opens a ready PR with AI text | S | medium |
| Pull (fast-forward) | GitActionsControl* | YES | git_actions.py:256 | – | – |
| Confirm on main, or move to a new branch | GitActionsControl* | YES | workbench-git.js:152-177 | – | – |
| Cancel a running push / commit&push | source-control.md | NO | no cancel; NETWORK_TIMEOUT 300 s | S | low |
| Hide the Git actions row (setting) | source-control.md | N/A | Huo's button lives inside Changes, nothing to hide | – | – |
| Switch to another branch / create one by hand | BranchPicker, mod+shift+g | NO | only the automatic feature/ branch (git_actions.py:272) | M | high: cannot change branch from phone |
| git init a folder | GitActionsControl* | NO | not seen | S | low |
| Publish a local folder as a new GitHub repo | source-control.md | NO | not seen | M | medium: new side projects |
| Clone a repository from URL or host | source-control.md | NO | he clones by hand into BATON_LOCAL_ROOT | M | medium |
| New project from the app (folder, git, README, repo) | source-control.md | NO | not seen | M | medium |
| Commit and PR style follows the repo | source-control.md | YES | commit_writer.py:64 last subjects | – | – |
| Custom commit/PR instructions, Conventional Commits | source-control.md | NO | no setting seen | S | low |
| Follow the repo's PR template | source-control.md | NO | no "template" in commit_writer.py | S | low |
| Choose writer model and fallback | source-control.md | NO | not seen as a setting | S | low |
| Remove agent credits from commits on merge | source-control.md | NO | not seen | S | low |
| GitLab, Gitea/Forgejo, Bitbucket, Azure, etc. | source-control.md | NO | GitHub only (github.py) | L | low: he uses GitHub |
| Provider status page: detected, signed in, rescan, save token | source-control.md | PARTLY | token from .env or gh (config.py); no UI for it | M | low |
| GitHub sign-in by device code from the app | SourceControl* | NO | gh / .env | M | low |
| Several GitHub accounts, per owner or repo | source-control.md | NO | one token | M | low |
| Linear and Jira | source-control.md | NO | not seen | L | low: he does not use a tracker there as far as known |

## Pull requests and issues

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| A page listing PRs across repos, with filters, search, saved views | source-control.md | PARTLY | open PRs per project on /p/{id} (project.html); no cross-repo list or filters | M | high: one place to review from phone |
| PR's changed files and patches | source-control.md | PARTLY | only for PRs of Huo tasks (routes/tasks.py pr-files) | S | high: reuse for any PR |
| Mark files viewed | source-control.md | YES | static/pr-patch.js | – | – |
| Line notes kept local until sent | source-control.md | PARTLY | pr-patch.js; they become a follow-up task, never a GitHub review | S | medium |
| Submit a GitHub review (comment, approve, request changes) | source-control.md | NO | not in github.py | M | medium |
| Read and reply to comments and threads, resolve, react | pullRequest/ | NO | github.comment() only posts from automation | L | medium |
| Edit title, description, labels, reviewers, base | pullRequest/ | NO | not seen | M | low |
| Checks state, failing check links and logs | source-control.md | YES | task.html pr-state; /tasks/{id}/failed-logs | – | – |
| Rerun or approve fork workflows from the page | source-control.md | NO | rerun_failed_jobs exists only for automation (github.py:910) | S | medium |
| CI artifacts list / download | pullRequest/ (Artifacts tab) | NO | task artifacts are the agent's screenshots, not CI's | S | low |
| Commits and timeline of a PR, "new commits, load" | source-control.md | PARTLY | "pushed, reload" notice (_pr_files.html); no commit list | M | low |
| Merge a PR | source-control.md | PARTLY | "Merge now" for task PRs, merge commit only (routes/tasks.py:924, github.py:1013) | S | medium |
| Choose merge method, default method | source-control.md | NO | fixed "merge" (github.py:1017) | S | low |
| Auto-merge | source-control.md | PARTLY | Huo's own merge-when-checks-pass for tasks (review_merge.py); not per PR | S | low |
| Close, reopen, draft/ready, update branch, delete branch, revert | pullRequest/ | NO | close_pull only internal (github.py:975) | M | medium: tidying from phone |
| Merge queue state | source-control.md | N/A | needs an organisation repo's merge queue; one-owner personal repos cannot enable it | – | – |
| Stacked PRs: positions, merge/rebase stack | source-control.md | NO | not seen | L | low |
| "Work on PR": a thread/task on its branch | source-control.md | PARTLY | task from a PR (project.html work-pr, routes/tasks.py:211); not from chat, forks excluded | S | medium |
| Check out a PR by pasting URL or #number into the chat's folder | PullRequestThreadDialog | NO | copies start from his current commit only | M | medium |
| Fix failing checks / resolve conflicts in an agent | source-control.md | YES | next_step.py:224-235 prefilled follow-up | – | – |
| Review guide (AI walks through the PR, ask about each stop) | source-control.md | NO | AI review verdict exists for merging only | L | medium |
| Link several PRs to a thread, auto-link on create | source-control.md | PARTLY | Git bar shows the branch's PR; task stores one pr_url | M | low |
| Agents read/open/update/merge PRs through app tools | source-control.md | PARTLY | agents use gh in their shell; no app tools | M | low |
| Watch a PR and wake the agent on checks, comments, conflicts | source-control.md | PARTLY | task pipeline waits for CI and runs a fix round (review_merge.py, fix_round.py); no watch for a chat or for comments | M | high: unattended work |
| Issues page: browse, filter, comment, edit, transition | source-control.md | NO | only the labelled-issue inbox (task_inbox.py) | L | low |
| Link an issue to a thread / start work from it | source-control.md | PARTLY | inbox turns labelled issues into tasks after Allow | S | low |
| Copy PR link / number by key | keybindings.ts | NO | link only | S | low |

## Worktrees, copies and multi-repo

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Thread in the current folder or in its own copy | t3-json.md, BranchToolbar* | YES | chat_copies.py:1-25; chat.html copy-choice | – | – |
| Default workspace mode as a setting, per project too | project-settings.md | NO | chosen in each empty chat; no default seen | S | medium |
| Start the copy from a chosen branch or from the remote | BranchPicker, project-settings.md | NO | chats start from the folder's commit (chat_copies.py:9) | S | medium |
| Reuse the previous copy for a new thread | keybindings.ts (mod+shift+l) | PARTLY | copies are selectable folders (routes/deps.py:371); no shortcut | S | low |
| Setup progress card: ready/failed, open terminal, retry | Worktree* | PARTLY | copy errors are said; on_copy commands run in terminals (routes/copies.py:75-95) | S | low |
| Delete a copy, warned of work that exists nowhere else | project-settings.md | YES | chat_copies.py:17; routes/copies.py:95 | – | – |
| Automatic cleanup after N days | project-settings.md | PARTLY | task worktrees only, /machines (worktree_cleanup.py, machines.html:171-195); not chat copies | S | medium: disk fills |
| Cleanup rules: on settle, merged PR, no commits, keep local changes modes | project-settings.md | PARTLY | only age; anything dirty is kept (worktree.py remove_clean_worktree) | M | low |
| "Delete now" with size and report | project-settings.md | YES | machines.html:173-186 | – | – |
| Capture and log retention setting | project-settings.md | NO | not seen (not sure) | S | low |
| Choose where worktrees live | project-settings.md | NO | <data>/copies and <data>/worktrees fixed | S | low |
| Branch naming: prefix, feat/fix, instructions | project-settings.md | NO | fixed huo/, baton/<id>, feature/ (chat_copies.py:81, git_actions.py:272) | S | low |
| Submodules in new worktrees | t3-json.md | NO | copies do not recurse; not seen for tasks | S | low |
| Sparse checkout patterns | t3-json.md | NO | not seen | S | low: small repos |
| Fast worktree checkout on macOS | project-settings.md | N/A | macOS only; his PC is Windows | – | – |
| Pull the default branch automatically | project-settings.md | NO | fetch only; Pull is a button | S | medium: stale folders |
| One project spanning several repos (discovery, add folders, .code-workspace) | multi-repo-projects.md | NO | a STATUS item may name another repo, but a chat/diff is one repo; a work folder holding repos shows no git | L | medium |
| Diffs and git actions per repo, choose repos per worktree, ignore list | multi-repo-projects.md | NO | depends on the above | L | low |
| Own worktree layout scripts with approval | multi-repo-projects.md, t3-json.md | NO | not seen | M | low |

## Scripts and t3.json

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Saved run commands per project: add, edit, delete, run | ProjectScriptsControl | YES | project_commands.py; routes/terminals.py:131-167 | – | – |
| Suggestions imported from the repo's files | t3-json.md | YES | project_commands suggested(): package.json, Makefile, Django | – | – |
| Committed repo file (t3.json) for shared scripts and settings | t3-json.md | NO | commands live in Huo's database | M | low: one owner |
| Icon per action, one primary button | ProjectScriptsControl | PARTLY | one Run menu, no icons | S | low |
| Keybinding per script | ProjectScriptsControl | NO | none; whether Ctrl+K lists each command: not seen | S | low |
| Run on new copy | t3-json.md | PARTLY | on_copy for chat copies; not for task worktrees | S | medium: tasks start without deps |
| Wait for setup before the agent starts (async) | t3-json.md | NO | setup runs beside | S | low |
| Stop when the thread settles / run on settle | t3-json.md | NO | not seen | S | low |
| Preview URL per action, open preview automatically | t3-json.md | PARTLY | web view lists listening servers (web_view.py:544); no per-command URL | S | low |

## Terminal

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Real terminal in the thread's folder, several tabs, drawer (Ctrl+J) | terminal.md, ThreadTerminalDrawer | YES | terminals.py; workbench-terminal.js (8 max) | – | – |
| Keeps running and replays after reconnect | terminal.md | PARTLY | survives page close, 1 MB replay (terminals.py MAX_KEPT); ends when Huo stops; T3 also persists scrollback | M | low |
| Split side by side / stacked | keybindings.ts:67-93 | NO | tabs only | M | low |
| Keys: new, close, next/previous terminal | terminal.md | NO | buttons only | S | low |
| Scroll and select-all keys, paste | terminal.md | PARTLY | xterm defaults, Ctrl+C copies a selection; Ctrl+Shift+A not seen | S | low |
| Find in terminal, jump to latest | ThreadTerminalDrawer | NO | no search addon | S | medium: long logs |
| Clickable web links | terminal.md | YES | xterm web-links; localhost opens the web view | – | – |
| Clickable file paths open the file | ThreadTerminalDrawer | NO | web links only | S | low |
| Send selected output to the chat | ThreadTerminalDrawer | YES | workbench-terminal.js selection button | – | – |
| Choose the shell | terminal.md (T3CODE_TERMINAL_SHELL) | NO | pwsh, powershell, cmd in fixed order (terminals.py:51) | S | low |
| Links opened by commands go to the built-in browser | terminal.md | N/A | Linux-only in T3; his PC is Windows | – | – |
| Phone keys row and paste | terminal.md | YES | Esc Tab Ctrl arrows row | – | – |
| Resizable output panel of an agent's commands | terminal/ | PARTLY | tool cards show output inline, not a resizable panel (not checked in depth) | S | low |

## Browser preview

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| See a local page inside the app, also from the phone | browser.md | YES | web_view.py; workbench-web.js (streamed) | – | – |
| List of running dev servers | browser.md | YES | web_view.py:544 | – | – |
| Address bar, back, forward, reload | browser.md | PARTLY | backend has forward (web_view.py:429); the page shows back and reload only | S | low |
| Recent addresses, search from the address bar, search engine setting | browser.md | NO | not seen | S | low |
| Error page that diagnoses an unreachable server | preview/ | PARTLY | error text only (not checked in depth) | S | low |
| Find on page | browser.md | NO | | S | low |
| Phone/tablet/desktop sizes | browser.md | YES | workbench-web.js sizes | – | – |
| Device presets, rotate, default viewport and zoom | browser.md | PARTLY | three sizes; no rotate, no zoom | S | low |
| Light/dark appearance of the previewed page | browser.md | NO | | S | low |
| Hard reload, clear cache / cookies | preview/ | PARTLY | profile is empty each launch; no buttons | S | low |
| DevTools / console and network | preview/ | NO | | M | medium: debug from phone |
| Open in the system browser | preview/ | NO | no button seen | S | low |
| Screenshot attached to the message | preview/ | YES | workbench-web.js camera | – | – |
| Point at an element or draw a region to comment on it | browser.md | NO | docs/workbench.md says no | M | high: fastest way to ask for UI fixes |
| Screen recording with key/click overlay | browser.md | NO | | M | low |
| Agent drives the preview (open, click, type, snapshot) | browser.md | NO | the view is only his; agents use their own tools if any | L | medium |
| Take / release control from the agent | browser.md | NO | follows from the row above | S | low |
| Floating mini player, pop-out window | browser.md | NO | | M | low |
| Several preview tabs, mute | preview/ | NO | one web surface | M | low |
| Browser profiles with persistent logins | browser.md | NO | ephemeral profile | M | low |
| Import cookies from Chrome, Firefox, Safari… | browser-import.md | NO | | L | low: security cost |
| Terminal and chat links open in the preview | browser.md | PARTLY | localhost links from other devices open the web view (huo:web); no setting | S | low |
| Set the app as the system's default web browser | default-browser.md | N/A | macOS desktop-app feature; Huo is a web app on Windows | – | – |

## Tools and MCP

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Add/edit/remove MCP servers once for all agents | tools.md, McpServerDialog | NO | Claude chat runs with --strict-mcp-config (chat_claude.py:114); only Huo's own plan server is given to Codex (chat_codex.py:232) | L | high: agents in Huo lack his connectors |
| Secrets for servers in a secret store; agent asks for a key in a private card | tools.md | NO | | M | medium |
| Sign in / out of OAuth MCP servers, from phone too | tools.md | NO | | L | medium |
| Import servers found in each agent's own config | tools.md | NO | (Codex/OpenCode may read their own config; not verified) | M | medium |
| Enable/disable per server and per project, lazy gateway | tools.md | NO | | M | low |
| Hide skills globally or per project | tools.md | NO | skills are listed in "/" (chat_codex.py:289); no switch | S | low |
| Add own tools and switch them on | (T3: via MCP) | PARTLY | /tools page, local model only (routes/tools.py) | – | low |

## Projects and project settings

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Add a local folder as a project from the UI, browsing | CommandPaletteAddProject | NO | BATON_LOCAL_ROOT scan and BATON_WORK_FOLDERS in .env (config.py, worktree.py LocalRepos) | M | medium |
| Remove a project or checkout from the list | project-settings.md | NO | BATON_EXCLUDE in .env (config.py) | S | low |
| Settings for the whole machine with per-project overrides, inheritance, reset | project-settings.md | NO | global .env and a few pages | L | low |
| Default agent, model, effort, permissions per project | project-settings.md | NO | last used, global (task_defaults.py) or the STATUS recommendation | M | medium |
| Enable/disable providers per project | project-settings.md | NO | | S | low |
| Pin projects | project-settings.md (mod+shift+p) | PARTLY | priority ordering and Ctrl+K stars | S | medium |
| Archive projects | project-settings.md | PARTLY | STATUS status paused/done with filter chips | – | low |
| Project icon: emoji, monogram colour, image from repo | ProjectFavicon*, t3-json.md iconPath | PARTLY | initial-letter avatar only (projects.html) | S | low |
| Rename a project | project-settings.md | PARTLY | edit name in STATUS.md | S | low |
| Group checkouts of one repo / add to another machine | project-settings.md | N/A | one PC | – | – |
| Project's port forwarding entries in the palette | CommandPalettePortForwardItems | N/A | the web view shows the PC's localhost, nothing to forward | – | – |
| Recurring scheduled tasks: weekdays/time, edit, pause, run now, history | project-settings.md | YES | recurring.py (also a condition check and weekly cap) | – | – |
| One-off task at a later time | project-settings.md | YES | queue start_after (task.html start-after) | – | – |
| Schedule a message into an existing thread; queue or steer; quiet runs | project-settings.md | NO | recurring creates tasks only | M | medium |
| Webhooks with placeholders, signatures, filters, dedupe | project-settings.md | NO | GitHub-issue inbox is the only external trigger (task_inbox.py) | L | low |

## Missing, in the order I would build them

1. File paths in replies and terminal open in the panel. T3: chat markdown file links → files surface (diffs.md). Huo: static/chat-common.js → HuoPanel.open("file:…").
2. Rendered Markdown, syntax colours, PDF in the file view. T3: files/ viewers per type. Huo: static/workbench.js fileView (reuse chat Markdown and code-colour.js); workbench.py.
3. Branch picker: list, switch, create; choose start branch for a copy. T3: BranchPicker, BranchToolbar*. Huo: git_actions.py, routes/workbench.py, workbench-git.js, chat_copies.py; keep git_actions.check().
4. Cross-repo Pull requests page with diffs for any PR. T3: pullRequest/, source-control.md. Huo: new route + template reusing github.py pull_files, _pr_files.html, pr-patch.js.
5. PR actions there: merge (method), ready/draft, close, update branch, rerun checks, review submit. Huo: github.py, routes, two-step buttons as task.html has.
6. Watch a PR from a chat: poll, send the agent a message on failed checks/comments/conflicts, stop limits. T3: source-control.md "watch". Huo: github.py, chat_queue.py, review_merge.py's waiting.
7. MCP servers: one list in Huo, passed to each agent at session start; secrets outside the DB; per-server switch. T3: tools.md, McpServerDialog. Huo: new module + chat_claude.py, chat_codex.py, agent_chat.py; agent-guard review needed.
8. Element/region picker in the web view → comment with screenshot. T3: preview/ annotate. Huo: web_view.py (CDP element box), workbench-web.js.
9. Download a file; "hide whitespace"; commit list with per-commit diff. Huo: workbench.py, routes/workbench.py, workbench.js.
10. Turn picker for any earlier turn. Huo: checkpoints.py already keeps them; routes/workbench.py _scope.
11. Edit and save a file with a changed-on-disk check. T3: files/ editor. Huo: routes/workbench.py (POST with hash), workbench.js.
12. Range comments on diff lines. Huo: workbench.js:276.
13. Draft/editable PR text before creating. Huo: workbench-git.js dialog, git_actions.py.
14. Run "on new copy" commands in task worktrees too; automatic cleanup of chat copies. Huo: runner.py, worktree_cleanup.py, chat_copies.py.
15. Default workspace and agent/model per project; pin projects. Huo: task_defaults.py, routes/projects.py, chat.html.
16. Add/clone/create a project from the UI, publish to GitHub. T3: CommandPaletteAddProject, source-control.md. Huo: new route, worktree.py LocalRepos rescan.
17. Auto fast-forward clean default branches. Huo: git_actions.pull on a timer (web.py steps).
18. Find in terminal; forward button and console in web view. Huo: workbench-terminal.js (xterm search addon), workbench-web.js.
19. Messages scheduled into a chat. Huo: recurring.py + chat_queue.py.
20. Agent control of the web view through an MCP server (after 7). Huo: web_view.py.
