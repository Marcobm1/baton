# Everything T3 Code does, in Huo

For the isolated client, see the [HF-41 review of all 662 original rows](huo-fork/parity.md). The historical tables below describe the earlier app.

On 2026-12-22 Marco asked for all of T3 Code's functions in Huo. Five readers compared T3 Code (`1e3b5b8d`, MIT) with Huo
(`7deeb0d`), feature by feature: 662 rows in [composer and conversation](t3code-parity/a-composer.md),
[conversations and notices](t3code-parity/b-conversations.md), [panel, git and projects](t3code-parity/c-panel-git.md),
[usage, agents and settings](t3code-parity/d-settings.md) and [phone, remote and outside agents](t3code-parity/e-phone-remote.md).
That day 169 were whole, 150 half there, 293 missing and 50 do not apply. Some appear in two tables. The tables are a photograph of
that day: this page says what has been built since. The list of things left out in [the fourth review](t3code-review-4.md) no longer holds,
except what is below under "Stays out".

Huo keeps its own identity. The delivered work below used functional comparison.
The [fork plan](huo-fork.md) requires full visual fidelity. The [read-only pilot](huo-fork/pilot.md)
uses [the original neutral roles and optional Huo palettes](huo-fork/appearance.md).
[Shared controls](huo-fork/controls.md) now support search, filtering, model information and nested dialogs in the pilot.
The [workspace frame](huo-fork/frame.md) reuses the sidebar, project initials, breadcrumb and chat layout. Projects is the pilot home screen.
The [history pilot](huo-fork/history.md) reuses the thread layout, intent timing and shared preview. Search reads saved messages. Organisation stays in the tab.
The [command pilot](huo-fork/commands.md) reuses the palette, local ranking and focus model. Tasks and files use synthetic data.
[Adaptive details](huo-fork/details.md) reuse the card, tab strip, child header and sheet. Linked workers, pull requests and checks are read-only fixtures.
The [timeline pilot](huo-fork/timeline.md) reuses the virtual list, alignment, selection and jump control. Search, copy and local speech cover unmounted messages.
The [work log and output pilot](huo-fork/output.md) adapts the work rows, command follow logic, Markdown frame and table styles. Huo isolates diagrams and HTML. Replay is synthetic.
The [composer pilot](huo-fork/composer.md) adapts the rich editor, Markdown conversion, undo and attachment input. Draft recovery is opt-in. The offline sample accepts local turns.
The [model picker](huo-fork/models.md) adapts the provider rail, search, rows and supported reasoning and speed choices. Models and favourites stay in the tab. Catalogues are synthetic.
The [account pilot](huo-fork/accounts.md) adapts the provider list, session status, progress and quota components. It uses Huo's separate PC and container results, with synthetic data and fixed setup commands.
The [live pilot](huo-fork/live.md) reuses the connection status dot and existing timeline controls. Its Huo event reader resumes interrupted turns and coordinates visible tabs. Both transports use synthetic data.
The [decision pilot](huo-fork/decisions.md) adapts the attached banner, approval choices, question controls, plan frame and Stop button. Huo checks simulated requests on the server and keeps Stop available in covering panels.
The [turn pilot](huo-fork/turns.md) adapts the primary send control and queued message rows. Huo rehearses held queues, steering, helpers, local delivery and conversation versions against disposable data.
The [media pilot](huo-fork/media.md) adapts the voice pill, attachment identity and text decoding. Huo adds paste safeguards, explicit file delivery, a one-shot share receiver, local speech and a single-frame screenshot.
The [debate pilot](huo-fork/debates.md) uses the fork's existing composer, model picker, dialog and timeline. Huo adds bilingual debate requests, distinct participants, progress, conclusions and synthesis retry in an isolated simulation.
The [lineage pilot](huo-fork/lineage.md) reuses the details section, child header, tab strip, composer surface and sheet. Huo adds a searchable list, independent execution and report states, helper controls and version isolation.
The [integration rehearsal](huo-fork/integration.md) serves the fork from a temporary Baton application with its own login, history and rollback. It leaves the installed app on classic chat.
The [files pilot](huo-fork/files.md) ports the file pane, search field and breadcrumb logic. It reads folders on demand and supports opening, editing and saving temporary project files.
The [changes pilot](huo-fork/review.md) adapts the tree order, lazy queries, view controls and comment UI to task and turn snapshots. Annotations stay in the tab.
The [Git pilot](huo-fork/git.md) brings the branch picker into chat, with isolated copies, simulated setup and project checks, and selective commits in disposable repositories.
The [PR and issue pilot](huo-fork/pulls.md) adapts list and detail controls, links conversations and checks review and merge permissions on invented data. Live repository actions remain in the existing client.

The [terminal pilot](huo-fork/terminal.md) uses upstream drawer controls, split groups and navigation with Huo's terminal lifecycle. Shells, streaming and the interactive renderer stay in the existing client.

The [browser pilot](huo-fork/browser.md) adapts the upstream address and device controls to Huo's WebViews. It isolates two Atlas pages, displays a console and selects elements in fitted or rotated viewports. General browsing remains in the existing client.

The [Projects pilot](huo-fork/projects.md) reuses the upstream pin button, table, inspector and settings groups. Huo adds a STATUS dependency graph and a rehearsal for repository defaults and generated key controls. Live repositories remain in the existing client.

The [Inbox pilot](huo-fork/inbox.md) extracts the upstream workflow list layout, keyboard selection and notification gate. Huo adds pending decisions, helper proposals, read state and one-hour snooze. The signed-in rehearsal shares one alert across tabs. Native delivery stays with the installed client.

The [task pilot](huo-fork/tasks.md) adapts the upstream issue filters, workflow feed layout, queue moves and task steps. Huo adds a paginated history, a queue shared across rehearsal tabs, output, report previews and replay. Real scheduling and execution stay in the existing client.

The [Helpers pilot](huo-fork/helpers.md) reuses the upstream subagent row, guide note markers, switch and thread inspector. Each helper has its own memory, skills and reminder settings. The reviewer shares an optional proposal with Inbox. Shift Left records an example that can be kept as a note.

The [Town Hall pilot](huo-fork/town-hall.md) adapts the upstream automation row, plan card, timeline, task list and thread details sections. It shares the chat reader for debate turns, distinguishes partial results from final recommendations and keeps team goals separate. Schedule actions use the rehearsal only.

The [scheduling pilot](huo-fork/schedules.md) uses the upstream automation row,
workflow run feed marks, header and filter controls. Scheduled tasks, chat
reminders and workflows have separate routes. A simulated webhook failure
can be retried once. Live scheduling and the HX-129 decision remain open.

The [learning pilot](huo-fork/learning.md) uses upstream radio buttons,
text areas, step marks and detail sections for Huo's lessons, reviews,
notes and reading log. The reading column stays at most 46 rem wide.
The pilot runs on examples. The live course and project links stay separate.

The [mobile rehearsal](huo-fork/mobile.md) keeps the shared sidebar,
chat pane, composer, menus and settings. Huo supplies the existing Android
bridge and web share target. Browser tests simulate the keyboard and
native replies while the original service worker handles the share.
Delivery uses opaque sample receipts. Physical acceptance remains open.

The [Windows rehearsal](huo-fork/windows.md) reuses the upstream overlay,
chat header, menu and settings layout. Huo keeps its Windows preload, tray,
native edit menu, notices and updater. The hosted Windows check uses the
same verified client as the browser tests. Local gallery images simulate
the bridge. Visual acceptance and deployment remain separate.

The [Machines pilot](huo-fork/machines.md) reuses the process tree,
diagnostic table, resource history chart, tool controls and storage details.
Huo adds a simulated worker, logs, local tool and MCP permissions, cache
cleanup and read-only update status. Every change needs fresh consent.
Live operations and full visual acceptance remain separate.

The [usage pilot](huo-fork/usage.md) adapts the upstream daily provider
chart, share bar, quota bars and tables to Huo's example reports.
Model prices and human ratings can be edited in memory. Agents' scores,
evidence and reported costs remain independent. No live usage collection,
provider billing or even-pace marker is enabled by this step.

The [settings pilot](huo-fork/settings.md) uses upstream section navigation,
search ranking and shared settings controls. Huo supplies its own routes,
translations, local shortcut map and window preferences. The signed-in
rehearsal exercises synthetic device access. Live pairing stays in Huo.

Full visual review remains open. The [inventory](huo-fork/coverage.md) assigns
the historical sections to future verification without treating them as current results.

## Pieces, in order

| Piece | What it brings | State |
| --- | --- | --- |
| HX-53 | `@` conversations and folders, `#` pull requests, files dropped on the chat | done |
| HX-54 | Pictures and files stay with their message; viewer with zoom and marks; any file; pictures in answers | done |
| HX-55 | A file named in an answer or in the terminal opens in the panel; run a command of an answer; copy a table | done |
| HX-56 | Panel: rendered Markdown, HTML, CSV and PDF, syntax colours, download, hide spaces, comments on several lines, edit and save | done |
| HX-57 | Conversation names written by a model, and again on request | done |
| HX-58 | The list: snooze, put away by itself, drafts, limit and question states, new chat per project, several at once, copy link, branch or path, recent switcher, own window | done |
| HX-59 | Keep the PC awake for chats; badge, sound and notices of the app itself | done |
| HX-60 | Drafts kept for later, queue or steer by default, send in the background, suggested next message, warning about a pasted key | done |
| HX-61 | What each subagent does, apart, with its own list | done |
| HX-62 | Accept edits, Auto, and "allow in this conversation"; files in an answer to a question | done |
| HX-63 | Visuals an agent writes, shown in a closed frame; maths | done |
| HX-64 | Dictation, with the voice turned into text on this computer | done |
| HX-65 | Branches: list, switch, create, start a copy from one; commits; any earlier turn; another base | done |
| HX-66 | Pull requests and issues of every repository: diffs, reviews, comments, checks, merge method, close, draft | done |
| HX-67 | Watch a pull request from a chat; open one in its own copy | done |
| HX-68 | Projects from the page: add, clone, create, publish; own agent, model, mode and copy; pin, icon; keep them current | done |
| HX-69 | One list of MCP servers for every agent | done |
| HX-70 | Web view: point at an element, forward, console, sizes, light and dark, recent; an agent can drive it | done |
| HX-71 | Terminal: search, split, keys, shell | done |
| HX-72 | Search inside the files of a project | done |
| HX-73 | Usage by period with its own history, what it would cost by API, cache savings, filters | done |
| HX-74 | Agents: version, update, check again, on or off; favourite, hidden and own models; default and fallback; speed | done |
| HX-75 | One settings page with search: language, type and widths, logs, processes, charts, storage | done |
| HX-76 | Chats go on after a restart; go on by themselves after a limit; compact by themselves | done |
| HX-77 | Phones: pair with a QR, list and close sessions, how to reach this computer | done |
| HX-78 | Other agents and the terminal can start, read and answer conversations (MCP, `baton thread`) | done |
| HX-79 | A message on a schedule into a conversation, intervals, webhooks | done |
| HX-80 | Workflows he writes | done |
| HX-81 | Change the shortcuts; F6 between areas; the missing keys | done |
| HX-82 | Phone: swipe a row, send when the connection is back, screen on, vibration | done |
| HX-83 | Reading aloud with a bar; `/clear` in the same chat; plans to a file; what is left of the tables | done |
| HX-84 | A window of the PC captured into the message | done. The emulator beside the chat waits for Android tools on his computer, and the link for a guest, for him to decide: it opens his computer to the internet |
| HX-85 | Share files and pictures from another app to a chat or a task | done |
| HX-86 | What he attaches reaches an agent in its container (a mistake found on the way) | done |
| HX-87 | What a folder brings for OpenCode does not run when it opens (a mistake found on the way) | done |
| HX-88 | Answers: links to this computer in the web view, a menu on each link, tick a task list, the source of an answer, states of a message, long chats on demand | done |
| HX-89 | Git: title, text and draft before the pull request, templates and rules for commits, stop a push, find in a diff, only code, the tree beside it, GitHub's own page | done |
| HX-90 | Copies and cleaning: their commands seen and tried again, wait for them, cleaning by what happened, logs, commands with key, icon and address | done |
| HX-91 | The list: put away with its pull request, sections, order and groups of his own, move a chat to a project, how loaded the computer is | done |
| HX-92 | The message box and goals: pause a goal, long texts, camera, skills and models by name inside a sentence, what a new agent is told of an old chat | done |
| HX-93 | Agents, devices and look: what is wrong with an agent and how to put it right, `baton doctor` and `baton status`, a device with less, language of each one, themes | done |
| HX-95 | An update that is told: a round button with what it brings, a notice, by itself or when he says; the time and the pull request in each row; the page ready for its apps | done |
| HX-96 | A desktop app: its own window, notices, the system tray, its own updates ([apps](apps.md), [how it is made](../apps/desktop/README.md)) | done |
| HX-97 | An Android app: notices, what is shared to it, QR, its own updates ([apps](apps.md), [how it is made](../apps/android/README.md)) | done |
| HX-94 | What was left of the comparison: the pictures and the whole output of a step, letters and order in the side panel, what an update stops, new models marked | done |
| HX-98 | Lighter to open: a chat in half the time on a slow phone ([numbers](performance.md)) | done |
| HX-104 | What Marco likes most of that app: Working, Waiting and Done with their time ([list](chat-list.md)), the usage in lines and its limits ([usage](usage.md)), a calmer step | done |
| HX-107 | Lighter to use: a letter and a piece of an answer touch only what changes ([numbers](performance.md)) | done |
| HX-108 | Helpers: an agent with a job, a memory and its conversations. After Orca's bots, not T3 Code ([how](helpers.md)) | done |
| HX-109 | A helper begins a conversation at the times he gave it, or when a pull request or an issue is opened. After Orca's bots ([how](helpers.md#by-itself-hx-109)) | done |
| HX-110 | A helper looks around without changing anything and proposes; he starts or dismisses. After Orca's bots ([how](helpers.md#what-it-proposes-hx-110)) | done |
| HX-111 | Six helpers to begin from. After Orca's bots ([how](helpers.md#six-to-begin-from-hx-111)) | done |
| HX-112 | A helper in the side list and its home in the panel beside its conversation, laid out as Orca's ([how](helpers.md#how-it-looks-hx-112)) | done |
| HX-113 | Every page with the same bar at the top, one width, one filled button and no box inside a box ([rules](design.md)) | done |
| HX-115 | A picture for each helper, a set of twelve of Huo, as the bots of Orca have ([how](helpers.md#its-picture-hx-115)) | done |
| HX-116 | A notice when a helper that looked by itself proposes something new ([when](helpers.md)) | done |
| HX-126 | One frame: his conversations beside every page, and his places in a strip of drawings ([why](design.md#one-frame-hx-126-2026-12-24)) | done |
| HX-127 | One inbox: what waits for him, what finished and what his helpers found; read on one device is read on all. After Orca's ([how](inbox.md)) | done |
| HX-128 | Write to a conversation or a helper from Telegram, and its answer comes back there ([how](telegram-write.md)) | done |
| HX-139 | Projects has only the projects, each with what waits for him; the rest is in the inbox ([what went where](inbox.md#projects-has-only-the-projects-hx-139-2026-12-24)) | done |
| HX-142 | [Workspace](design.md#reading-and-navigating-the-workspace-hx-142-2026-12-26) with title-first conversations, keyboard search, persistent rows, quick project filtering, aligned task columns and details that follow the chat | done |
| HX-143 | [Model debates in chat](townhall.md#start-a-debate-in-chat-hx-143) use the composer, a compact result and an optional side panel. The debate engine belongs to Huo. | done |
| HX-144 | [Content first](design.md#content-first-hx-144-2026-12-27) keeps chat centred, opens Details on demand and gives history, projects and debate results more room. | done |
| HX-145 | [Model search, provider browsing and compact history](huo-workspace.md) adapted from `d8e25f39`. Connect accounts checks existing CLI sessions. Host and container use separate sign-ins. | done |
| UX-01 to UX-06 | [Persistent editor, sign-in states, shared model choices, tool output, responsive controls and history updates](huo-workspace.md#delivery-plan). Compared with `d8e25f39`. | done |
| HX-140 | Keys of a project, encrypted by Windows and given to its tasks ([how](project-keys.md)) | done |
| HX-132 | A voice message to the bot is written down on this computer, and goes when he presses ([how](telegram-write.md#with-his-voice-hx-132-2026-12-24)) | done |
| HX-138 | How a repository stands is asked with 4 to 6 git programs and not 9 to 14, in about half the time ([numbers](performance.md#how-a-repository-stands-hx-138-2026-12-24)) | done |
| HX-137 | The tests of an update take half the time or less, 10 to 14 minutes and not 28 on GitHub's Windows ([numbers](testing.md#what-each-test-begins-with-hx-137-2026-12-24)) | done |
| HX-136 | The database is not opened for each question: a chat is answered in 15 ms and not 66 ([numbers](performance.md#the-same-connection-again-hx-136-2026-12-24)) | done |
| HX-135 | The words of a page are picked by halves and not by going over all of them ([numbers](performance.md#the-words-of-a-page-hx-135-2026-12-24)) | done |
| HX-134 | He says in the chat how a helper should change, and applies it from a card, with an undo ([how](helpers.md#changed-in-the-chat-hx-134)) | done |
| HX-133 | The bar at the top says what he is looking at also when he has gone down the page ([why](design.md#where-he-is-hx-133-2026-12-24)) | done |
| HX-105 | A conversation in a window of its own with the drawn bar, and pictures copied or saved with the right button ([apps](apps.md)) | done |

On the evening of the same day somebody who had built none of it went through the rows that were not whole in the morning: of 443, 238 were done, 55 were left
out on purpose, and [148 are still missing or half there](t3code-parity/recount.md). HX-88 to HX-93 are those.

## Stays out, and why

- **AI provider accounts**: signing in from Huo, their OAuth, several accounts pooled, redeeming limit credits, an API key to write titles.
  Huo never reads, stores or sends those credentials ([security](security.md)); it says which command to run.
- **A company behind it**: relay with accounts and paid plans, managed policy, telemetry, feedback to the maker, release channels.
- **What only a native interface has**: home screen widgets, live activities, the shops. Marco asked for the two apps on 2026-12-22 (HX-96, HX-97): they are a shell around the same pages.
- **Other machines or systems**: moving a thread between computers, load balancing, SSH hosts, macOS and Linux pieces.
- **Linear and Jira**, and the merge queue of an organisation: there is no such account.
