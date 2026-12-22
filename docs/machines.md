# Machine Monitoring & Alerts

Baton monitors **this computer** automatically and can receive read-only
health heartbeats from extra computers or servers (over Tailscale or HTTPS).

## Caught background errors (GN-141)

The named minute-tick steps in `baton/background.py` increment an in-memory
counter whenever they catch an exception. This includes repeated failures whose
duplicate log lines are suppressed. **Machines → Caught background errors**
shows the total since this server started and the latest five failures, newest
first, with their local time, step name and a single line of at most 300
characters.

Configured secrets are replaced before a summary is stored. The page never
receives a traceback; the full, cleaned traceback remains in the server log.
The counter and list intentionally reset on restart rather than storing error
text in SQLite. `tests/test_gn141_background_errors.py` covers counting, the
five-entry limit, redaction, one-line summaries and the rendered page.

### Investigate with an agent (GN-169, 2026-12-08)

Under the list, **Investigate with an agent** is a plain link to New task (the
same way "Work on this PR" and the map drafts prefill it). It opens the form for
Baton's own repository (the self-updater's `origin`, else a listed `*/baton`)
with a read-only brief: find the likely cause of each error in the code and
report it with a suggested fix, without changing files, committing or opening a
pull request. Below the brief come the listed errors, newest first, each with
its time, step, exception type and the one-line summary GN-141 already cleaned
(secrets masked); the home folder, which carries the Windows user name, becomes
`~`. Lines that would pass the form's 5,000-character limit are left out.

- **Why a link and not a button that starts a task:** the owner reads the draft,
  picks the agent and sends it, as with every other prefill. Nothing starts by
  itself from an error.
- **Why "read-only" is only in the brief:** Claude Code, Codex and Gemini run
  with full permissions (see `AGENTS.md`); the owner can pick OpenCode, whose
  `baton` agent is limited, when the brief alone is not enough.
- **Not sent:** tracebacks (they stay in the server log) and anything the page
  does not already show. Code: `investigate_href` in `baton/routes/machines.py`;
  tests in `tests/test_gn169_investigate_errors.py`.

## Keep the PC awake; "Interrupted" after a restart (GN-153, 2026-12-07)

A sleeping PC stops every agent mid-task. **Machines → Keep this PC awake**
is a switch, off by default because it overrides the owner's power plan. When
it is on, `baton/keep_awake.py` asks Windows not to idle-sleep while at least
one local task runs, and lets go 60 seconds after the last one ends (a short
gap between two queued tasks does not let the PC drop off). The card says
whether a request is held right now; `powercfg /requests` shows it too.

- **How:** `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`. The
  request belongs to the thread that makes it, so one long-lived `keep-awake`
  thread makes every call, polling the runner every 10 s; it releases on
  shutdown. Alternatives: `powercfg /change` would rewrite the owner's plan
  (and need restoring after a crash); a `PowerCreateRequest` handle does the
  same as this call with more code.
- **Not covered:** the screen still turns off (no `ES_DISPLAY_REQUIRED`), and
  closing the lid, the Start menu's Sleep, a low battery or Windows Update can
  still sleep the PC. Off Windows the card says it is unavailable.
- **After a restart** (an update, a crash, the PC sleeping anyway), tasks that
  were running are still marked failed with the stored message the pages show
  as **Interrupted**, and one Telegram line lists them all (under the usual
  failure preferences) instead of one failure each.
- **Continue from the branch** is their next step on the task page. The
  follow-up starts from the interrupted task's branch head *and* the files its
  run had changed: Baton runs `git add -A` and `git write-tree` in that dead
  worktree (ignored files such as `.env` stay out), creates the new worktree
  from the old head, and `git read-tree -u --reset` puts those files in it,
  uncommitted, so they are committed with the new run's work. No commit,
  stash or branch of the old task is changed. If the old worktree is gone or
  on another branch, the follow-up starts from the base and its log says why.
  Work-folder tasks have no branch: they keep "Retry as follow-up".

Tests: `tests/test_gn153_keep_awake.py` (fake power call and clock, the
`/settings` switch, the one-line notice, and a disposable Git repository for
the carried files).

## Disk and worktrees (GN-119)

The **Disk and worktrees** card on **Machines** previews the number of eligible
local task worktrees and the estimated total size of their regular files. The
estimate skips links and junctions. **Clean now** checks eligibility again
before removing worktrees, then shows the count actually removed. Both forms
work without JavaScript and use the same cross-site protection as other Machine
settings.

Automatic cleanup starts off, with a retention period of seven days. The
retention period applies to the preview and **Clean now** too. For example, with
seven days selected, a task finished six days ago keeps its worktree so a
follow-up can still use it. Tasks without a known finish time stay in place.
The retention setting and the last automatic run date live in SQLite. When
enabled, the background loop runs cleanup on its first tick each local day,
including after a restart if the date has not been claimed yet.

All three paths reuse the [CLI cleanup checks](cancelling-tasks.md#cleaning-up-leftover-worktrees).
The card and the daily run log each removed task ID in Baton's server log.
The regression tests use disposable Git repositories for the preview, POST,
retention guards, and daily runs across a restart. Opt-in browser checks use the
shared Playwright fixture at 360 and 1280 px in light and dark themes, with
English and Spanish text and JavaScript disabled.

The [review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121) drew on Orca's
separate preview and cleanup policy. Baton uses one finished-task retention
setting and keeps local branches. [Orca policy at `17768dba`](https://github.com/stablyai/orca/blob/17768dba/src/shared/workspace-cleanup/workspace-cleanup-policy.ts)

## Phase M1: Local + remote machines & push agent (2026-11-25)

- **Push architecture (read-only):** remote machines run
  `baton monitor-agent --url <BATON_URL> --token <TOKEN>` (sending JSON metrics
  every 30 s to `POST /api/machines/heartbeat`). No inbound port is opened on
  remote machines, and the agent never executes commands from Baton.
- **Per-machine tokens (`baton/machines.py`):** registering a machine on
  `/machines` generates a random 256-bit token shown **once** and stores only
  its **SHA-256 hash** in `baton.sqlite3` (`machines` table). The HTTP auth
  middleware lets `POST /api/machines/heartbeat` validate that Bearer token
  directly while keeping every other UI and API route locked behind
  `BATON_ACCESS_KEY`. A machine token can never access tasks, models, or chat.
- **Rolling samples (`machine_samples`):** both the local PC (`local`) and
  remote machines record compact 24-hour samples (CPU, RAM, disk, GPU util/temp,
  network RX/TX, active login count) in `baton.sqlite3` for Phase M2 alerting
  and anomaly baselines.
- **UI (`/machines`):** dedicated sidebar tab showing **This PC** plus any
  registered remote machines (`Online` / `Offline` after 3 min without
  heartbeats / `Waiting for agent`), refreshing live every 5 seconds via
  `/api/machines`.

## Phase M2: Alert engine & history (2026-11-25)

- **SQLite tables (`baton/db.py`):** `alerts` (active, resolved, acknowledged,
  plus `notified_at` ready for Phase M3) and `known_logins` (per-machine
  baseline of `user@host` sessions).
- **Anti-spam rules (`baton/alerts.py`):**
  - **2-strike confirmation** on metric thresholds so brief spikes never noise.
  - **Hysteresis** (separate open vs clear values: GPU temp 80/85 °C open, <75 °C
    clear; CPU temp 85/95 °C open, <80 °C clear; RAM 90/96% open, <85% clear;
    disk 92/97% open, <88% clear; unusual GPU ≥70% when no Baton model is active,
    <40% clear; sustained network spike ≥25 MiB/s and ≥5× recent median).
  - **Cooldown (5 min)** after resolution prevents rapid flapping.
  - **Immediate rules:** `offline` (auto-resolves on return) and `login_unusual`
    (seeds existing logins silently on first run, alerts immediately on any new
    `user@host`, and stays open until acknowledged).
- **UI & API (`baton/routes/machines.py`, `base.html`, `machines.html`):**
  - Sidebar badge on **Machines** showing unacknowledged active alerts across
    every page, active alerts panel with **Acknowledge** / **Acknowledge all**
    (CSRF-protected), collapsible resolved history, and `GET /api/alerts`.

## Phase M3: Telegram & Webhook notifications (2026-11-25)

- **Notifier (`baton/notify.py`):** pluggable async notification sender using
  `httpx` (zero extra dependencies), configured via `.env`:
  - **Telegram Bot:** `BATON_TELEGRAM_BOT_TOKEN` + `BATON_TELEGRAM_CHAT_ID`
    (100% free, official, no templates or inbound webhook).
  - **Generic Webhook / ntfy (optional):** `BATON_ALERT_WEBHOOK_URL` (sends JSON
    payload + `Title` header).
  - **Task completion toggle:** `BATON_NOTIFY_TASKS=1` (default) notifies on
    `done` (merged or open PR) and `failed` tasks via `runner.on_finished`,
    skipping `cancelled` tasks.
  - **One-line notices** that need a look, sent under "Failures only" too: a flaky
    test (GN-173), a broken task map (GN-174), the queue waiting on a PR left open
    (GN-175), an agent out of quota holding its queue (GN-226), and a task that opens
    subagents, with a second one past the threshold (GN-228, [docs](subagent-notices.md)).
- **Security:** all `BATON_*` notification variables are stripped from every
  agent subprocess by `agent_env()`, and bot tokens / webhook URLs are always
  masked before returning or logging any HTTP error.
- **UI:** `/settings` (Notices) shows configured channels and a CSRF-protected
  **Send test notification** button (`POST /machines/notify/test`), and
  successful alert deliveries stamp `alerts.notified_at` in `baton.sqlite3`.
  (A conversational Telegram assistant using OpenCode models is intentionally
  kept as a separate project so it stays isolated from Baton's credentials.)

## Detailed Telegram task reports (GN-71, 2026-11-30)

Before, a task notice carried only the first line of the agent's report, cut
at 260 characters. Now Telegram gets one message built from the report's
sections (`artifacts.parse_structured_report`) by `baton/notify_report.py`:

- **Summary** (whole when it fits), **Goals met** (each `Checks:` item as ✅/❌,
  plus the task's own `Verify:` line from its STATUS.md description: ✅ only
  when the task is done and every check passed, ❔ when no checks were
  reported), up to five **Changes** then `+N more`, the `Map:` lines (GN-68)
  in their own block, and **Next**.
- Agent · model · effort, duration, PR merged or waiting, the next task of the
  chain when one is running or queued after it, and a link to the task page.
  The link uses `BATON_PUBLIC_URL` (the Tailscale Serve HTTPS address) and falls
  back to `http://127.0.0.1:8787`.
- Failed tasks add the error and the step where they stopped; chain-stopped
  tasks say which task stopped the chain.

**Why HTML parse mode and not MarkdownV2:** in HTML only `<`, `>` and `&` need
escaping, so everything the agent wrote is safe after `html.escape`. MarkdownV2
needs eighteen characters escaped and one miss makes Telegram refuse the whole
message. If Telegram still refuses the markup (HTTP 400), Baton sends the short
plain notice instead, so the notice is never lost.

**The 4096 limit:** each section has its own room (`CAPS`); when the message is
too long, all rooms shrink together and text is cut at a word boundary with
`…`. As a last resort whole lines are dropped (each line is complete HTML, so
tags stay balanced); the task link is kept. A task with images still gets the
photo with the short caption, followed by the detailed message.

**Short / Detailed:** a choice in the notifications panel on `/settings`
(`POST /machines/notify/style`), saved in the `meta` table, Detailed by
default. Short sends the old one-line notice. The webhook (ntfy) always gets the
short plain notice. **Send test notification** shows a made-up detailed report
when Detailed is on, so the format can be checked on the phone.

## Plain-language reports (GN-99, 2026-12-02)

With **Plain reports** on (default), a small model rewrites each Detailed
Telegram report as three short parts: what happened, why it matters, what Marco
must do. Models are tried in a fallback queue edited on `/settings`
(`POST /machines/notify/plain`); if all fail, the Detailed report above goes
out unchanged. Details: [plain-telegram-reports.md](plain-telegram-reports.md).

## Notification preferences (GN-117)

Open **Machines → Mobile notifications** and save the preferences beside the
Telegram report style. The native form works without JavaScript.

- **All** (default) sends the existing task notices for finished tasks,
  failures and chains stopped by an upstream task. **Failures only** sends
  failed tasks. **Off** disables task notices. `BATON_NOTIFY_TASKS=0` disables
  them regardless of the choice on Machines.
- **Muted repositories** takes one GitHub `owner/repo` per line. A case-insensitive
  full-name match skips every task notice for that repository, including failures,
  on both Telegram and webhooks. Approval requests always go through their own
  delivery path, even if task notifications are off or the repository is muted.
- **Telegram quiet hours** start disabled, with `23:00–07:30` and `Europe/Madrid`
  filled in. Use an IANA zone such as `America/New_York` to change the local clock.
  The start minute is quiet and the end minute is audible. For the default window,
  23:00 and midnight are quiet, and 07:30 is audible. An enabled window needs
  distinct start and end times. `zoneinfo` uses IANA time-zone data, with the
  pinned `tzdata` package supplying it on Windows.
- **Subagents** (GN-228): a task whose agent opens subagents sends one notice with how
  many run, their models and the agent's 5-hour and weekly quota, and at most one more
  when more than this many run at once (default 3, 1–50). It is sent under "Failures
  only" too, never for a muted repository. See [subagent-notices.md](subagent-notices.md).
- **Learn** (LE-19, only where Learn is set up): once a day, at the chosen time in the same zone, what today's
  session has, unless it is done or there is nothing to ask. It waits for the end of quiet hours.
  See [learning.md](learning.md#a-reminder-a-day-le-19-2026-12-22).
- Quiet hours use Telegram's `disable_notification` at delivery time for text,
  photos and the plain-text retry of an HTML report. Approval requests stay
  audible. Failures and critical alerts stay audible by default and have a
  separate opt-in to deliver them silently. The webhook keeps its usual payload
  and delivery timing. [Telegram text and photo options](https://core.telegram.org/bots/api#sendmessage)

The form saves one JSON value in SQLite `meta` under `notify_preferences` so a
save applies the whole set together. The task filter runs before finding photos
or building a report. A delivery worker checks the clock after a potential
plain-language rewrite.

The [review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121) drew on Orca's
separate completion and input settings and per-source mute. Baton uses the task
repository as the mute key and Telegram for silent delivery. [Orca reference at `17768dba`](https://github.com/stablyai/orca/blob/17768dba/src/shared/notifications/notification-settings-types.ts)

`tests/test_notify_preferences.py` exercises filtering, persistence, the Madrid
clock in winter and summer, and the request payloads with HTTP mocks.
`tests/test_notify_preferences_browser.py` checks the native form with JavaScript
disabled in English and Spanish, at 360 and 1280 px in both themes.

## Snooze one alert for a while (GN-189, 2026-12-09)

A known, harmless condition (this PC's RAM while a big model runs, a laptop
that sleeps) should not keep buzzing the phone. Each machine-alert message on
Telegram now carries three buttons: **1 h**, **4 h** and **Until 08:00**
(the next 08:00 in the quiet-hours time zone). The same three buttons sit on
every active alert on `/machines`.

- **What a snooze covers:** one alert kind of one machine (`machine_id` +
  `kind`, e.g. `local` + `ram_high`), so this PC's disk still alerts while its
  RAM is snoozed. It is a row in SQLite (`alert_snoozes`) with its end time,
  so it survives a restart.
- **What it holds back:** only the messages. The alert is still opened,
  escalated, stored and shown on `/machines` (with "Snoozed until …");
  `AlertEngine._emit_opened` and `_emit_resolved` skip the Telegram and webhook
  hooks while it lasts. An outage whose opening was held back sends no
  "recovered" either.
- **When it ends:** at its end time, or with **Unmute** in the "Snoozed
  alerts" box of `/machines`. An alert that is still open when the snooze ends
  is not sent again (Telegram only hears about new or escalated alerts); the
  next new one is.
- **Never snoozed:** new-login alerts (`login_unusual`). An unknown session
  must always reach the owner, so they get no buttons and the route refuses
  them.

Telegram replies once, quietly, under the alert: "🔕 Snoozed until HH:MM."
and the buttons go away. The buttons reuse the poller of the Allow once /
Deny buttons ([telegram-approvals.md](telegram-approvals.md)) with the same
rules: owner's chat only, random single-use tokens (one press burns all
three), never any machine name or kind in the button. They stay valid for 12 h
and are kept in memory, so a restart makes old buttons answer "This button no
longer works"; use `/machines` then. The webhook channel never gets buttons.

Code: `baton/alert_snooze.py`, `AlertEngine.snooze/unsnooze/active_snoozes`,
`TelegramApprovals.snooze_buttons`. Tests: `tests/test_gn189_alert_snooze.py`.

## Docker Desktop down or crashed (GN-103, 2026-12-03)

On 2026-12-03 Docker Desktop 4.75 crashed at start on stale sockets
(`%LOCALAPPDATA%\Docker\run\dockerInference` and
`%LOCALAPPDATA%\docker-secrets-engine\engine.sock`: "remove ... The file cannot
be accessed by the system") and sandboxed tasks waited without a word.

**How it works (`baton/docker_watch.py`):**

- The minute tick calls `DockerWatch.tick()`, which asks the engine at most every
  3 minutes with the same `sandbox.docker_running()` the sandbox readiness check
  uses. No `docker` on the PC (`absent`) means nothing to watch.
- Two failed checks in a row (about 3 to 6 minutes) open the alert; one slow start
  is not an outage. `BATON_DOCKER_WATCH=0` turns the watch off.
- The outage is an alert of the existing engine (`kind = docker_down`, on this PC,
  severity Critical): it shows in the active alerts on `/machines`, in the
  sidebar badge, and `on_opened` sends it to Telegram. While it stays open, later
  checks only refresh its text, so **one outage is one Telegram message**, also
  across a Baton restart (the open alert lives in `baton.sqlite3`).
- When the engine answers again the alert closes and `on_resolved` sends a
  "recovered" message (`AlertEngine.set_condition`, new for conditions a watcher
  checks itself; metric alerts are unchanged).
- If Docker's log (`%LOCALAPPDATA%\Docker\log\host\com.docker.backend.exe.log`)
  has a "backend crashed" line from this outage, the alert carries the last one,
  with the user's home folder replaced by `<HOME>` and the line capped at 300
  characters, plus the known fix: quit Docker Desktop, rename the `Docker\run`
  and `docker-secrets-engine` folders, start Docker again (turning Docker AI off
  also helped). A crash line older than the last time Docker answered is ignored;
  without a crash line the alert only says Docker does not answer.
- Texts are in `baton/i18n.py` (`dock_*`, English and Spanish; the language is
  `BATON_LANG`). Telegram alerts of this kind may be up to 1,200 characters
  (others stay at 400) so the fix is not cut.

**What it never does:** it only reads the log. It never deletes, renames or
changes a Docker folder, never starts or stops Docker, and sends no secret.

**Tests (`tests/test_docker_watch.py`):** a fake engine probe and a fake log cover
up, down, crashed, recovered, one alert per outage and the Spanish texts. The
suite's `conftest.py` makes the real probe answer "no Docker here".

## Agents (HX-74)

`/settings#agents` has a row for each agent with a CLI: its version, whether there is a newer one, its models and whether it is offered.

**Versions.** `baton/agent_updates.py` runs `<cli> --version` when the file changes and asks npm's registry for the last one, with no
account, at most every 6 hours (30 minutes after no answer) and never while a page waits. OpenCode 2 is `@opencode/cli`; `opencode-ai`
is the old one, so each generation is compared with its own package. For `agy` there is no public place to ask.

**Update** runs one order written in `plan()`, after how the CLI was installed. The page only names the agent.

| How it was installed | What runs |
| --- | --- |
| Its own installer | `claude update`, `codex update`, `opencode upgrade --method curl`, `agy update` |
| npm, global | `npm install -g --prefix <its folder> <package>@latest`, by `node npm-cli.js` on Windows |
| winget | Claude Code: nothing, the command is shown (`claude update` ends well there and changes nothing). `agy`: `agy update` |
| The VS Code extension, or unknown | Nothing; the page says who updates it |

- Only when he presses it. One at a time, with none of its tasks, turns or a debate under way; he can leave it waiting, and its queue
  waits with it. Its quiet chats on this computer are closed first and go on with their next message. Chats in a container have a
  program of their own, which this does not update.
- **npm writes over the files, and Windows does not let go of a program that runs**: the update would stop half-way with the CLI
  broken. Before npm, Huo looks for a process of that installation (`held_open`: names and places, never arguments). If somebody
  else has it open it says who and stops there. It never closes a program that is not its own, and does not wait for it.
- 15 minutes at most. The end of what it said stays an hour on the page, without keys. Huo does not restart meanwhile.
- Afterwards the version and the models are read again, and an open list of models in the chat changes by itself.

**On or off, models and what is first** are in `baton/agent_prefs.py` (one value in `meta`). Pickers ask `ctx.offered(agent, *in_use)`;
checks ask `ctx.catalog_fn(agent)`, which has them all, so a hidden model still works where it is used.
