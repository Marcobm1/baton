# E. Phone, remote access, devices, outside agents, command line

Compared: T3 Code at 1e3b5b8d, Huo at 7deeb0d. Read only; nothing was run. "docs/" = T3 `docs/user/`, "m/" = `apps/mobile/src/`, "w/" = `apps/web/src/components/`, "d/" = `apps/desktop/src/`. Huo paths are from the repo root.
Web platform limits (what Android, iOS, Windows allow an installed web app) are from general knowledge, not tested on his devices.

**Read first:** `docs/t3code-review-4.md:601-607` lists things he left out on 2026-12-20 ("Web Push ... pairing links, relay, device list, widgets, offline outbox, swipe actions"), partly taken back on 12-21 (`docs/workbench.md`). The new "all of T3" request reopens them; those rows are marked (left out before).

## Installed app and phone basics

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Has an app on the phone's home screen, full screen | docs/install.md "Mobile app" | YES | `baton/routes/api.py:101-160`, `baton/templates/base.html:13-20,42` (no in-app "install me" hint) | - | - |
| Phone layout with bottom bar and tablet/desktop layout with side panel | m/features/layout | YES | `baton/templates/base.html:308-320`, `baton/static/chat-frame.css` | - | - |
| Offline page that says the PC cannot be reached and retries | m/features/connection | YES | `baton/pwa.py:49-140`, `docs/offline-and-share.md` | - | - |
| Messages written with no connection are kept and sent by themselves on reconnect (outbox), also a new task | m/state/threadOutboxDelivery.ts, thread-outbox*.ts | PARTLY (left out before) | Drafts survive (`baton/static/drafts.js`); server queue for a busy agent (`baton/chat_queue.py`). Nothing queues or resends when offline | M | medium: Tailscale drops on the move |
| Reads already-loaded threads while offline (local cache) | m/connection/environment-cache-store.ts | NO | The service worker stores nothing on purpose (`baton/pwa.py`). Keeping it so is a privacy choice | M | low: PC is normally reachable |
| Refresh by pulling down / screen updates by itself | m/state/use-pull-to-refresh.ts | YES | Live streams and in-place refresh (`baton/static/live.js`, `stream.js`) | - | - |
| Share text or a link from another app into a new prompt | app.config.ts sharing plugin; m/features/sharing | YES | `baton/routes/api.py:123`, `routes/tasks.py:122-132` (opens New task, with "Ask in chat"). Android only | - | - |
| Share photos, videos and files from another app into a prompt (up to 8), choosing the project | app.config.ts (images/movies/files); m/features/sharing/incoming-share-model.ts | NO | Manifest is GET title/text/url only. Web: `share_target` POST multipart (Android, ChromeOS, Windows; not iOS) | M | high: screenshot → agent from the phone |
| Long-press the app icon for "New task" | m/features/shortcuts/appShortcuts.ts | YES | `baton/routes/api.py:128-150` (New task, Chat, Quotas; Android and Windows, not iOS) | - | - |
| The same menu lists the 3 last threads | appShortcuts.ts (MAX 3) | NO | Manifest shortcuts are static and browsers refresh them rarely, so a web app does this poorly | S | low |
| Attach a photo straight from the camera, scan a QR | m/features/threads/ComposerCamera.tsx | PARTLY | Images can be attached (`baton/templates/chat.html:338`), Android's chooser may offer the camera; no camera button (`capture`) | S | medium: photo of an error or a sketch |
| Record and attach video | app.config.ts camera; ComposerCamera.tsx | NO | Accept list has no video; agents barely use it | S | low |
| Large phone photos are shrunk before sending | m/lib/composerImageFit | YES | `baton/static/chat-common.js:1755-1780` | - | - |
| Paste images, files or long text into the box | expo-paste-input | YES | `baton/static/chat-common.js:1860`, `chat-hands.js:156` | - | - |
| Voice dictation in the composer (on device, on the server, or cloud, with transcript cleanup) | docs/voice-input.md; m/features/voice-input | NO | Only the phone keyboard's microphone. Web: MediaRecorder + local Whisper on the PC (private), or SpeechRecognition (Chrome sends audio to Google) | M | high: long prompts on a phone |
| Read an answer aloud with a player bar that follows the text and taps to jump | m/features/read-aloud | PARTLY | Read/stop with a device voice (`baton/static/chat-hands.js:21-95`); no bar, follow or tap-to-jump | S | low |
| Haptic ticks while the answer streams and on actions | m/features/threads/threadStreamHaptics.ts; thread-swipe-actions.tsx | PARTLY | Only the queue drag vibrates (`baton/static/task-queue.js:122`). `navigator.vibrate` works on Android, not iOS | S | low |
| Swipe a thread row to settle/snooze/archive/delete | m/features/home/thread-swipe-actions.tsx | NO (left out before) | Actions are in the ⋮ menu / long-press (`baton/static/chat-common.js:1240-1258`) | M | medium: one-thumb triage |
| Long-press a thread for its actions | m/features/threads/thread-list-items.tsx | YES | `chat-common.js:1253` (contextmenu; iOS Safari does not fire it, the ⋮ remains) | - | - |
| Select several threads and act on all (settle, archive, snooze, delete, mark unread) | m/features/threads/ThreadListSelectionBar.tsx | NO | No multi-select in the chat list | M | low |
| Undo after putting a thread away | m/features/home/thread-undo-notice.ts | YES | `baton/static/notify.js` `undo`, archive/delete with Undo (`docs/huo-2-handoff.md` HX-10) | - | - |
| "New reply" mark and mark as unread | m/features/threads | YES | `chat-common.js:869-875,1246` | - | - |
| Choose per device what thread rows show and which navigation tabs appear | m/features/settings ThreadRowLayoutLanes.tsx, SettingsNavigationRouteScreen.tsx | NO | Fixed tabs (`base.html` `tab_keys`) | M | low |
| Per-device appearance (theme, text size, code size) | m/features/settings/appearance | PARTLY | Light/dark/auto and mono look (`baton/static/theme.js`); text size only in Learn | S | low |
| Change the interface language on each device | m/features/settings/SettingsLanguageRouteScreen.tsx | NO | Server-wide `BATON_LANG` (`baton/config.py:228`) | S | low |
| Hardware keyboard shortcuts and command palette on a tablet | m/features/keyboard | YES | `baton/static/chat-keys.js`, `workspace-jump.js` | - | - |
| On a touch screen Enter adds a line and the send button sends | m composer | YES | `chat-common.js:2495-2525` | - | - |
| Terminal of the PC on the phone, with helper keys | m/features/terminal | YES | `baton/static/workbench-terminal.js`, `routes/terminals.py` | - | - |
| Commit, push, pull request and diff review from the phone | m/features/review, threads/git | YES | `routes/workbench.py:84-184`, `static/workbench-git.js` (details belong to the git/PR area) | - | - |
| Screen stays on while he watches a run or dictates | m/features/voice-input (expo-keep-awake) | PARTLY | Wake lock only as a button on a task log (`baton/static/task-live.js:281-305`), not in chat | S | low |

## Notifications and glanceable state

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Push alert on the phone when an agent finishes, fails or needs him | docs/mobile-notifications.md | YES (through Telegram) | `baton/notify.py:576,1197,1250`; not from Huo's own app | - | - |
| The app itself raises the system notification (its icon, tap opens the thread), on phone and PC | docs/mobile-notifications.md; w/ThreadNotificationCoordinator.tsx:278 | NO (left out before) | No `Notification`/`PushManager` in `baton/static`. Web push: Android, Windows, iOS 16.4+ installed | M | high: one app, works without Telegram |
| Approve or answer straight from the notification | m/features/agent-awareness | YES (Telegram) | `baton/telegram_approvals.py:219-240`. Web push actions (Android, Windows; not iOS) would repeat it | S after push | low |
| Choose what notifies; quiet when he is looking; stale notice closes itself | docs/mobile-notifications.md "Notes" | YES | `baton/notify_preferences.py`, `chat_notify.py`, `docs/telegram-approvals.md` (TL-19) | - | - |
| A sound when a thread needs him or finishes (also with the tab open) | w/ThreadNotificationCoordinator.tsx:215; settings/NotificationSettings.tsx | NO | Toast and title count only (`baton/static/needs-you.js`) | S | medium: PC in another window |
| One ongoing notification that shows live progress of running agents (Android Live Updates, iOS Live Activity) | docs/mobile-notifications.md "Live updates" | NO | A web app cannot make Live Activities; closest is a web-push notification replaced by `tag`, or editing one Telegram message | M | low |
| Count badge on the app/taskbar icon | d/ipc/methods/notificationBadge.ts:30-37 | NO | Only "(2)" in the title (`needs-you.js:348`). `setAppBadge`: Windows/macOS/iOS installed; Android shows its own dot from notifications | S | high: cheap, seen at a glance on the PC |
| Home/Lock Screen widgets: agent activity and subscription usage | m/widgets/*; docs/mobile-notifications.md | N/A | Phones do not let a web app place widgets (Windows 11 Edge can host a PWA widget, not the phone). Shortcut to Quotas exists | - | - |
| Ask an agent for a custom home-screen widget with buttons, checklists, scheduled refresh | docs/home-screen-widgets.md | N/A | Needs a native app (same reason) | - | - |

## Reaching the PC from elsewhere

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Reach the host from anywhere without opening router ports | docs/remote-access.md T3 Connect | YES | Tailscale Serve, set by hand (`README.md` "Seeing Baton from your phone") | - | - |
| Account-based relay: sign in and every machine appears; host join requests; machine limits; paid tiers | docs/remote-access.md, t3-connect-troubleshooting.md | N/A | Needs a company's cloud; Tailscale already gives the path | - | - |
| Turn network access / Tailscale HTTPS on from Settings, see the address other devices use | docs/remote-access.md "Tailscale HTTPS"; w/settings/ConnectionsSettings.tsx:892,1161 | NO | Manual commands; `BATON_PUBLIC_URL` is typed in `.env` (`baton/config.py:277`); `serve --host` only | M | medium: first set-up and checking |
| Pair a new phone by scanning a QR / one-time link instead of typing a key | docs/remote-access.md "Pair over a LAN" | NO (left out before) | Login is the access key (`baton/routes/auth.py:31-57`) | M | medium: typing a long key on a phone |
| List of signed-in devices with name, last use, and revoke one | w/settings/AuthorizedClientsSettings.tsx; `t3 auth session` | NO (left out before) | Only "sign out every other device" (`templates/machines.html:270-275`) | M | medium: lost or borrowed device |
| Approve each new device with a short code | docs/remote-access.md "Approve new devices" | NO | Key alone is enough | M | low: tailnet already limits who connects |
| Give a paired client limited permissions | docs/remote-access.md "Scoped tokens" | PARTLY | Read-only API tokens (`baton/api_tokens.py`); browsers are always full | M | low |
| Stays signed in while used, expires when idle | docs/remote-access.md "Session lifetime" | YES | 30 days idle, 180 max (`baton/auth.py`) | - | - |
| Connection state, why it fails, copy diagnostics | docs/t3-connect-troubleshooting.md "Details" | YES | `base.html:325-348`, `static/live.js:420-520` | - | - |
| Name the machine as it shows on devices | docs/remote-access.md "Name your environments" | YES | `BATON_TITLE` (`config.py:229`), used as app name; not editable on screen | - | - |
| Several ways to one host (LAN, Tailscale, SSH...) with automatic failover | docs/remote-access.md "several ways" | N/A | One PC; Tailscale already picks the direct LAN path | - | - |
| Several machines: add over SSH, load balancing, linked environments, move a thread to another machine, read a linked thread | docs/remote-access.md "Link another environment"; w/settings Linked*/LoadBalancing* | N/A | One owner, one PC. (Huo only reads other machines' metrics, `monitor-agent`.) If he adds a VPS, revisit | - | - |
| Keep the host awake while agents work | docs/diagnostics.md:10 | PARTLY | Only for queued **tasks**: `baton/web.py:462` uses `runner.running_count()`; a chat turn or goal does not keep the PC awake | S | **high: PC sleeps mid-chat while he is out** |
| See host pressure (CPU/memory) next to threads | m/features/home/HostPressurePill.tsx | PARTLY | Machines page and alert badge (`base.html`), not in the chat list | S | low |
| See and use a dev server of the PC from the phone, list of local ports, streamed browser | docs/remote-access.md "Browser on a remote environment" | YES | `baton/routes/web_view.py:42-125`, `static/workbench-web.js` | - | - |
| The agent and the owner share that browser tab, with "Take control" | same | NO (not sure: agent side belongs to the browser area) | Huo's page view is the owner's only | L | low |
| "Open on this device": forward the PC's port so it opens locally | docs/remote-access.md "Preview tunnel" | NO | Would need a port proxy; streamed view covers it | M | low |

## Guests, outside agents

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Share one live thread with a teammate by link; their messages wait for approval; stop sharing | docs/guest-links.md; w/guest/GuestPage.tsx | NO | Needs a public address (Tailscale Funnel would do) and a second, restricted route set | L | low: works alone, and it exposes the PC |
| Let Claude Code, Codex, ChatGPT or a bot list, launch, message and stop threads over MCP, with sign-in approval and per-client permission level | docs/outside-agents.md; w/auth/ApproveAgentSurface.tsx | PARTLY | Only read-only status APIs (`api_tokens.py:36` READ_ONLY_PATHS); `plan_mcp.py` is internal | L | high: other assistants and terminal agents could drive Huo |
| Bots get events (poll, stream, webhook) for turns, approvals, PRs | docs/outside-agents.md "MCP Events" | PARTLY | Outgoing webhook (`notify.py:390`) and `/api/needs` polling | M | medium |
| Script threads from the PC's terminal: start, send, wait, show, configure, list, JSON and exit codes | docs/outside-agents.md "Host scripts" | NO | No thread/task command in `baton/__main__.py:558-708` | M | medium: cheapest way to let other agents and scripts use Huo |

## Devices (phone emulators beside a thread)

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Watch and touch an Android emulator or USB phone beside the chat (start, type, Home/Back, rotate, float) | docs/devices.md; w/device/DevicePanel.tsx | NO | Nothing about adb/emulators; could reuse the streamed-view plumbing of `web_view.py` | L | low: no Android project here |
| Device tools drawer: dark mode, text size, permissions, mock location, network toggles, 3D/fold view | w/device/DeviceToolsPanel.tsx | NO | Same | L | low |
| Agents drive the device (`device_*`, agent-device) | docs/devices.md "Agents and devices" | NO | Same | L | low |
| iOS Simulators, SSH device hosts, Simlock device pools | docs/devices.md | N/A | Windows PC, one machine; simulators need macOS, pools are for teams | - | - |

## Command line, install, desktop app

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Start the server, with or without opening the browser | docs/cli.md `t3`, `serve` | YES | `baton serve` (`__main__.py:560`); never opens the browser | - | - |
| One command that installs it to run in the background at logon (status, restart, uninstall) | docs/cli.md `t3 up`, `service` | PARTLY | Relies on a scheduled task "Baton" made by hand (`README.md` "native service"); no install command | S | medium: reinstalling the PC |
| Update itself, with rollback | `t3 update` | YES | self-update and watchdog (`__main__.py:53`, `machines.html:445-470`) | - | - |
| `t3 status` / `t3 pair`: print how devices can reach the host, with QR | docs/cli.md | NO | - | S | medium |
| `t3 app <folder>`: open a folder as a new thread from any terminal | docs/install.md "t3 command" | NO | Prompt links exist (`/chat?folder=`, `prompt_links.py`), no command that opens them; folder must be listed already | S | medium |
| Install the command on PATH from Settings | w/settings/CliCommandSettingsRow.tsx | NO | `pip install -e .` puts `baton` in the venv only | S | low |
| Manage devices, sessions and tokens from the command line | `t3 auth` | NO | Web page only | S | low |
| `t3 doctor`: database size and reclaim space | docs/cli.md | NO (not sure; maintenance area) | No such command | S | low |
| `t3 trace`, `t3 triage`, `t3 feedback`: diagnose and report a bug of the app with an agent | docs/cli.md | PARTLY | Failed task → "Ask in chat"; no diagnose command | M | low |
| `t3 project add`, `t3 workflow`, `t3 browser setup`, `theme`, `policy`, `environment`, `uninstall` | docs/cli.md | N/A | Projects come from GitHub (`baton new` for STATUS.md); workflows/themes are other areas; policy is for companies; browser setup is Linux-only | - | - |
| Desktop app installed from a store/package manager, WSL mode, remote-only mode | docs/install.md | N/A | Web app installable from Edge/Chrome; one Windows PC | - | - |
| Links that open the app at a thread or a prefilled draft (`t3code://`, https links) | d/electron/ElectronApp.ts:208; m intent filters; docs/prompt-links.md | PARTLY | https links to chats and prompts work (`chat.py:295-310`); no registered protocol (`protocol_handlers`, desktop only) | S | low |
| System-wide shortcut to capture a window into the draft (SnapShot) | d/snapShot/DesktopSnapShot.ts:751,1353 | NO | A web app has no global keys; `getDisplayMedia` button could grab a window while Huo is focused (SnapShot belongs to another area if listed there) | S | medium |
| Floating / pop-out preview over the chat | d/preview, docs/devices.md "Float" | NO | Web: Document Picture-in-Picture (desktop Chrome/Edge) | M | low |
| Run your own build or live-reloading frontend inside the app and switch back | docs/custom-frontends.md | N/A | Huo is his own code, served by his own server; a second instance on another port is visible through the page panel | - | - |

## First run and Labs

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Welcome page that installs and signs in each agent with buttons | w/onboarding/WelcomePage.tsx, WelcomeAgentSetup.tsx | NO (not sure: providers area) | No first-run screen in `templates/`; CLIs are set up by hand | L | low: already set up |
| Welcome step that imports existing projects and threads | w/onboarding/WelcomePage.tsx | N/A here | Belongs to the threads area (`/api/agents/sessions` exists, `chat.py:967`) | - | - |
| Welcome/settings card with a QR to get the phone app | w/settings/MobileAppSettingsRow.tsx | NO | No "open on your phone" card with the address as QR | S | medium (same work as QR pairing) |
| Labs page to switch experimental features on and off | w/settings/LabsSettingsPanel.tsx | NO | Features are `.env` variables | S | low |

## Missing, in the order I would build them

1. Keep awake for chats. T3: keep awake while any turn runs (docs/diagnostics.md). Huo: widen `busy` in `baton/web.py:462` to chat turns and goals (`agent_chat.py`), update `ka_*` texts.
2. Icon badge. T3: `d/ipc/methods/notificationBadge.ts`. Huo: `navigator.setAppBadge(n)` in `static/needs-you.js` `paint()` (and clear at 0).
3. Web push from Huo itself. T3: relay + `m/features/agent-awareness/notificationPayload.ts` (thread link, generic text). Huo: `push` and `notificationclick` in `pwa.py`, VAPID + subscriptions table, send from `notify.py` next to Telegram (scrubbed text), per-device switch on `/machines`.
4. Share images and files into Huo. T3: `app.config.ts` sharing plugin, `m/features/sharing/incoming-share-inbox.ts` (stage, then pick destination). Huo: POST multipart `share_target` in `routes/api.py`, staged upload in `routes/tasks.py`, pick chat or task.
5. Voice dictation. T3: `m/features/voice-input` + environment transcription. Huo: mic button in `chat.html`, MediaRecorder, new route running a local Whisper on the PC.
6. MCP server for outside agents. T3: `/mcp` with OAuth and permission levels (docs/outside-agents.md). Huo: new `baton/mcp_server.py` + routes, bearer tokens like `api_tokens.py` but with read / confirm / full levels, over the chat-thread and task store.
7. `baton thread` command. T3: `t3 thread start|send --wait|show|list --json`. Huo: `__main__.py` calling the running server with a local token.
8. QR pairing and "open on your phone" card. T3: `t3 pair` one-time link. Huo: short-lived single-use token in `auth.py`, card on `templates/machines.html`.
9. Signed-in device list with revoke. T3: `w/settings/AuthorizedClientsSettings.tsx`. Huo: session id in the cookie + table (`auth.py`, `routes/machines.py`).
10. Notification sound, per device. T3: `ThreadNotificationCoordinator.tsx` `playNotificationSound`. Huo: `static/needs-you.js`.
11. Offline outbox. T3: `m/state/thread-outbox*.ts` (persist, deliver with a request id). Huo: `static/agents-chat.js` + existing once-only key (GN-238), retry on `online`.
12. Camera button. T3: `ComposerCamera.tsx`. Huo: second file input with `capture` in `chat.html`.
13. Connection card: address, Tailscale Serve state, `baton status`. T3: `ConnectionsSettings.tsx`. Huo: `routes/machines.py`, `__main__.py`.
14. Swipe actions on chat rows. T3: `m/features/home/thread-swipe-actions.tsx`. Huo: pointer handlers in `chat-common.js` reusing `openRowMenu` actions.
15. `baton service install|status|uninstall`. T3: `t3 service`. Huo: `__main__.py` with `schtasks`, task name "Baton".
16. `baton open <folder>`. T3: `t3 app`. Huo: `__main__.py` opens the `/chat?folder=` link (`prompt_links.py`).
17. Screenshot button (`getDisplayMedia`), desktop only. T3: SnapShot. Huo: `static/chat-common.js` attachments.
18. Small ones: wake lock in chat, haptic tick (Android), per-device language and text size.
19. Only if he asks: Android emulator panel (`web_view.py` pattern), guest links (Tailscale Funnel), device approval codes.
