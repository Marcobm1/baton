# Level with T3 Code, fourth pass (2026-12-20)

Marco asked on 2026-12-20 to study the whole T3 Code repository and bring Huo to its level:
interface and UX first, then new features, speed and reliability. The
[third pass](t3code-review-3.md) read commit `00ae0f70` (2026-12-07); this one read
`pingdotgg/t3code` at `48de72d4` (2026-12-20, about 1.4 million lines outside its vendored
folders).

## How it was done

Seven readers (Claude Sonnet), one per area, each read its part of T3 Code and the matching
part of Huo, with the three earlier passes and `docs/tasks-done.md` as the list of what is
built or was left out. They returned 69 proposals. Claude then checked the claims behind the
first tasks in Huo's code before writing them down; two claims were wrong and are listed
under [Corrections](#corrections).

| Area | T3 Code read (main parts) | Proposals |
| --- | --- | --- |
| A. Shell, navigation, visual system | `apps/web/src/index.css`, `components/ui/`, command palette, `paletteSearch.ts`, sidebar, toasts, keybindings | 12 |
| B. Chat and composer | `components/chat/` (timeline, anchoring, stream blocks), composer intake, `handoffBudget.ts`, `contextWindow.ts` | 12 |
| C. Server, sessions, reliability | `orchestration-v2/` (restart continuation, recovery, receipts), provider failure classes, migrations | 8 |
| D. Git, diffs, pull requests | `pullRequest/`, `PullRequestSyncReactor.ts`, `GitHubQuota.ts`, `vcs/`, `components/diffs/` | 10 |
| E. Phone, remote, notifications | `auth/SessionStore.ts`, agent-awareness notifications, `ThreadNotificationCoordinator.tsx` | 8 |
| F. Speed, live sync, measuring | `versionSkew.ts`, `client-runtime` supervisor, `socketHeartbeat.ts`, benchmarks, docs 15 and 16 | 11 |
| G. Automation around the agents | scheduled tasks, `t3.json` scripts, `07_server-updates.md`, diagnostics, MCP toolkits | 8 |

What the readers found already level is long (queue and steer, drafts, approvals in Telegram
with buttons, usage-limit holds, patch review on the phone, ETag partials, stream resume,
agent-guard). The gaps cluster in four places: actions and overlays that feel abrupt or
break the page, chat reading, things that fail in silence (streams, GitHub reads, restarts,
updates), and nothing that keeps past speed gains from decaying.

## First batch

TL-01 to TL-10 and GN-229 were built on 2026-12-20 (pull requests #382 to #392); TL-11 and TL-12
open the second batch. Each task is one pull request. Colours only in `static/paper-night.css`; no emoji; no
explanatory paragraphs on screen; English and Spanish in `baton/i18n.py`.

### TL-01

**A failed action stays in the app** (A1). T3 Code turns a refused or failed command into a
toast with a failure title and never leaves the page (`hooks/showThreadUndoNotice.ts`).
Huo has no exception handler (`grep exception_handler baton` finds nothing) and raises
`HTTPException` 42 times in `routes/tasks.py`, 36 in `projects.py` and 15 in `machines.py`:
a tap on Retry, Cancel or Merge that meets a 409, a 503 or "Invalid form token" replaces the
screen with `{"detail": …}`.

Work: (1) an exception handler: for a request that wants HTML, render a page with the
`notice` macro, the message, Back and Reload, and the right status code; JSON routes keep
JSON. (2) `static/forms.js`: a form marked `data-async` posts with `fetch`, then asks
`BatonLive` to refresh its region; success and failure both show a toast; a response that
redirects to another page still navigates; without scripts the form works as today. Mark
retry, resume, merge now, cancel and Later first.

Check: a test that posts with a bad form token and gets an HTML notice with status 403; a
browser test that a failed Merge now leaves the task page in place with a toast, and that
Retry still lands on the new task.

### TL-02

**Chat Markdown that keeps up with the agents** (B1). `md()` in `static/chat-common.js`
(about lines 51 to 159) ignores list indentation (nested bullets render flat), never writes
`start` on `<ol>` (a code block between "1." and "2." restarts the numbers at 1), and links
only `[text](url)`. T3 Code's code blocks have a wrap switch and a fold
(`MarkdownCodeBlock.tsx:49-70`).

Work: a list stack by indent; `start="n"` from the first number of each list; bare
`https://` links (same escaping and `rel` as today); in the code block head a Wrap switch,
and a fold past about 25 lines with "Show all". Escaping first, as today: no HTML from the
model.

Check: browser tests: "1. a", a fenced block, "2. b" shows 1 and 2; two levels of bullets
show two levels; a bare link is a link and `javascript:` is not; a 40-line block is folded.

Built 2026-12-20: `md()` keeps a stack of open lists keyed by indent (each `<li>` stays open so
a deeper list nests in it); a blank line or an indented line keeps the list going when more of
it follows, so loose lists stay one list. Links are found in one pass over the escaped text
(only `http(s)://`; trailing punctuation and an unbalanced `)` stay outside). The Wrap switch
is one choice per device (`localStorage` `baton.codeWrap`, kept in memory when storage is off)
applied to every block; "Show all" is remembered per block (language plus its first two
lines) so a streamed re-render does not fold it again. Tests: `tests/test_tl02_markdown_browser.py`.

### TL-03

**Build id and "New version, Reload"** (F1). After a self-update an open page runs old
JavaScript against the new server. T3 Code compares the build in the page with the server's
on every connect (`versionSkew.ts:49-83`) and reloads once, guarded per build, when a late
chunk fails (`lib/chunkReloadGuard.ts:5-21`).

Work: the static middleware adds `X-Huo-Build: <commit7>-<css_v>` (keep `X-Huo: 1`: two
tests assert it); `base.html` carries `<meta name="huo-build">`; the fetch wrapper in
`live.js` compares them and, on a difference, shows the existing stale pill as "New version
· Reload". Never reload by itself while a field has unsent text or `BatonLive.hold` is
active. In `review-loader.js` a failed import with a different build says "Reload to
update". A reload-once guard keyed by build in `sessionStorage`.

Check: a unit test that the meta equals the header; a browser test that a response with
another build shows the pill, typed text survives, and a second mismatch does not reload
twice.

### TL-04

**Overlays that move, phone sheets and a finish pack** (A2, A10). T3 Code: dialogs enter in
200 ms with scale .98 and opacity, and on phones as a sheet from the bottom
(`components/ui/dialog-styles.ts`, `sheet.tsx:26,98-110`, `--ease-drawer:
cubic-bezier(.32,.72,0,1)`); `text-wrap: pretty`, thin themed scrollbars,
`overscroll-behavior`, a forced-colours focus ring (`index.css`). Huo: no `@starting-style`
in any stylesheet; ten `<dialog>` elements, `#snooze-menu` and `.tab-more-sheet` appear and
vanish in one frame, and on a phone they are centred cards.

Work: one `dialog` rule with `@starting-style` and `transition-behavior: allow-discrete`
(the technique `style.css` already uses for `<details>`); under 640 px the dialog sits at the
bottom, full width, with safe-area padding, and slides 1 rem; the backdrop fades; all of it
off under reduced motion. Add `text-wrap: pretty` on prose and headings, `scrollbar-color`
from tokens, `overscroll-behavior: contain` on dialogs and menus, tabular figures on times
and counts, the forced-colours focus ring, and preload Lora only on pages that use it.

Check: tests in `tests/test_design.py` for the dialog rule and the reduced-motion rule; the
contrast tests still pass; browser screenshots at 390 px of the More sheet, Later and the
Ctrl+K dialog in Paper and Night, described in the report.

### TL-05

**GitHub reads that survive a blip** (D1). T3 Code keeps a reserve of the rate limit for
interactive reads (`GitHubQuota.ts:10-90`), backs off 30 s to 15 min without a reset time
(`SourceControlRateLimit.ts:14-15`) and doubles the wait per pull request after a failed
read (`PullRequestSyncReactor.ts:57,796`). Huo: `review_merge.wait_for_tests` polls
`github.checks()` every 15 s for up to 30 min with no `try`: one 502 ends the wait and the
task says failed with its pull request open. `map_guard.py:351-362` has the same loop.
`github.py` (about line 211) caches a 401, 403 or 404 from `open_pulls` as "no open pull
requests" for 300 s, and a rate-limit answer is a 403. Nothing reads `x-ratelimit-*` or
`Retry-After`.

Work: (a) each poll tolerates five failures in a row with 15, 30 and 60 s pauses, in
`wait_for_tests` and `map_guard`; (b) a rate-limit 403 or 429 is never cached: serve the
last good list and say "GitHub paused until 14:05"; (c) a small guard in `Hub` reads the
headers and pauses background reads under 10 % remaining, letting page opens and Merge now
through.

Check: a fake GitHub that fails twice and then passes still merges; a 403 with
`x-ratelimit-remaining: 0` pauses, caches nothing and shows the time.

### TL-06

Built on 2026-12-20 ([docs](security.md#sliding-sign-in-tl-06-2026-12-20)).

**Sliding sign-in** (E1). T3 Code keeps a device signed in while it is used and asks again
after 30 unused days (`auth/SessionStore.ts:438-445, 934-956`). Huo's cookie is made at
sign-in only and ends 30 days later whatever the use (`auth.py:36`, `routes/deps.py:148`).

Work: in the sign-in middleware, a valid cookie with less than 15 days left gets a fresh
token of the same generation (not on `/healthz`, `/static` or API-token requests). Add the
issue date to the token and refuse renewal past 180 days from the first sign-in. "Sign out
every other device" (GN-154) and a key change still end every session.
`docs/security.md`: "30 days" becomes "30 days without use, 180 at most".

Check: tests: 20 days left, no `Set-Cookie`; 10 days left, a new cookie that verifies; an
old generation is not renewed; past 180 days it is not renewed.

### TL-07

Built on 2026-12-20 ([docs](live-updates.md#one-stream-helper-tl-07-2026-12-20)).

**One stream helper with a silence watchdog** (F2, E2). T3 Code sends real frames as
heartbeats (`socketHeartbeat.ts:8-16`), probes the connection on resume and replaces a dead
socket (`client-runtime/connection/supervisor.ts:60-110`). Huo has seven hand-written
`new EventSource` consumers in six files; the chat and task streams keep alive with SSE
comments (`routes/chat.py:1079`, `routes/tasks.py:655`), which a page cannot see;
`agents-chat.js` reopens on `visibilitychange` only when it has no source, so a socket
killed by a sleeping phone looks open and the chat shows nothing new. And
`chat_notify.watched()` counts an open stream as "watching", so a hidden page may silence
the Telegram line for a finished turn.

Work: `static/stream.js`, `BatonStream(url, {onEvent, resumeParam})`: remembers the last
id, reopens with it, backs off; the servers send `event: ping` every 15 s; with no frame for
40 s, or on `visible` or `online` after 20 s of silence, it closes and reopens. A page hidden
for 20 s closes its chat stream, so only visible pages count as watching. Move
`agents-chat.js` and `task-live.js` first, then the other four.

Check: a browser test with a fake clock: silent for 45 s reopens with the right cursor;
hidden for 20 s closes and `chat.viewers` is 0; route tests that the streams send
`event: ping`.

### TL-08

**The Ctrl+K palette becomes the action layer** (A3). T3 Code: an empty query shows actions
and recent threads; `>` shows only actions; ranking is whole name, prefix, word start, rest,
with recency (`CommandPalette.logic.ts:484-770`, `packages/shared/src/paletteSearch.ts`);
matched letters are bold and rows show their shortcut (`CommandPaletteResults.tsx:298-357`).
Huo's `static/workspace-jump.js` matches by substring plus one typo, highlights nothing, and
`>` filters only the nine page names. It also hard-codes its Spanish and English strings.

Work: any button or link with `data-palette="Merge now"` on the page becomes a palette row
that clicks the real control (two-step guards and form tokens stay); global actions: New
task, switch Paper and Night, Mark all seen. `>` lists actions only; matched letters in
bold; rank by match class, then recency. Recents stay behind the existing "Remember
searches" switch. Strings move to `i18n.py`.

Check: a unit test of the ranking; a browser test that a task page with an open pull request
lists "Merge now" and that choosing it presses the real button.

### TL-09

**After a restart, finish the work instead of calling it interrupted** (C1, G3). T3 Code
commits intent first and resumes side effects by phase after a restart
(`docs/internals/01_architecture.md:30-48`, `ProviderRuntimeRecoveryService.ts:259-440`).
Huo's `Runner.recover()` (`runner.py:620-637`) marks every running task failed. A restart
during the 30-minute wait for checks (`review_merge.finish_pr`) leaves a pushed pull request
unmerged and offers "Continue from the branch", which pays for a new agent. And in
`dispatch()` (`runner.py:362-373`) a failed parent cancels the rest of its chain, so one
reboot at task 2 cancels tasks 3 to 6.

Work: (1) in `recover()`, a task with an open, unmerged pull request and its worktree is not
failed: a publish-only thread calls `finish_pr` and starts no agent ("Resumed: waiting for
checks"). Untrusted and policy tasks are left as today. (2) An interrupted parent is treated
like a usage-limit stop in the chain rule: its dependents wait instead of being cancelled.
No automatic continuation of a task whose agent was cut mid-run (that stays the owner's tap).

Check: tests with a fake runner: `recover()` on a task with `pr_url` and the step "Pull
request:" calls `finish_pr` once and starts no agent; a second `recover()` does not start it
twice; the dependent of an interrupted task stays queued.

### TL-10

**Boot check and rollback after a self-update** (G1). In T3 Code an update is not committed
until the new server proves it started; a failed trial is rolled back
(`docs/internals/07_server-updates.md`, steps 1, 3 and 4). Huo's `self_update.apply`
(`self_update.py:272-300`) pulls, runs the tests, records "validated" and restarts; nothing
checks that the new process comes up. A commit that passes the tests and fails to boot
leaves Huo down while Marco is on the phone.

Work: before the restart, a smoke step that imports `baton.web` and calls `create_app` with a
temporary data folder. After it, `python -m baton watchdog --old SHA --new SHA` (standard
library only), started by the restart helper: it polls `/healthz` for about 90 s; if the new
commit never answers, it runs `git reset --keep <old>` (only on a clean `main` whose HEAD is
the new commit), reinstalls when `pyproject.toml` changed, restarts, writes "failed to start
(rolled back)" to `updates.jsonl` and sends one Telegram line with `urllib`. The failed
target is not retried by the next check.

Check: unit tests: a `/healthz` that never answers rolls back and sends the notice; a healthy
answer changes nothing; a dirty checkout is left alone. No test depends on the PC.

Built 2026-12-20 ([docs](self-update.md#boot-check-and-rollback-after-the-restart-tl-10-2026-12-20)):
the watchdog waits 120 s rather than 90, because the old server keeps answering until it stops; it
counts only an answer whose `X-Huo-Build` (TL-03) carries the new commit. Tests:
`tests/test_tl10_boot_check.py`.

### TL-11

**Read the answer from its top; a big paste becomes a document** (B3, B4). T3 Code anchors
the owner's message at the top of the view when it is sent (`MessagesTimeline.tsx:1045-1055`,
`timelineScrollAnchoring.ts:40`) and turns a paste of 32 KiB or more into an attachment
(`useComposerAttachmentIntake.ts:654-727`). Huo follows the bottom on every send
(`agents-chat.js:1335`), so a long answer shows its end first; and a paste over
`MAX_PROMPT_CHARS = 20000` is refused by the server after Send, with no counter.

Work: a per-device option "Keep my message at the top" (on by default): on send the owner's
bubble goes to the top, following stops when the answer's top would leave the screen, and
"Jump to latest" appears. A text paste over 8,000 characters becomes a `pasted-1.txt`
document chip (the existing `chat_documents` path) with "Insert as text"; a counter
`n / 20,000` appears from 90 %.

Check: browser tests at 360 px: after a send the owner's bubble is within 24 px of the top;
a 30,000-character paste makes a chip and the agent receives the document.

Built 2026-12-20: `createScroller().sent(node, find)` in `static/chat-common.js`, used by both
chats (the agents chat on its `user` event, the local chat when its reply starts). The view
scrolls so the bubble is 8 px from the top (a bubble taller than half the screen is placed so
the answer starts mid-screen) and stays there; a spacer after the conversation
(`.chat-anchor-room`) gives the room a short answer does not fill and shrinks to nothing as the
answer grows, so the position never has to move. The existing ↓ button is "Jump to latest";
scrolling to the end by hand, once the answer is past the screen, follows again. Chosen over
"follow until the answer's top reaches the top": with the bubble already at the top that point
is the same, and the view never moves under his eyes. The option is a checkbox in the ⋯ menu,
`localStorage` `baton-chat-keep-top` (on unless `"0"`). A text paste over 8,000 characters goes
through `/api/chat-documents` as `pasted-N.txt` (same checks as a chosen file); with five
documents already it stays text, so nothing is lost. The counter (agents chat only: the local
chat's message has no such limit) shows from 18,000 of `MAX_PROMPT_CHARS`; past 20,000 it offers
"As a document", which makes the same chip. Tests: `tests/test_tl11_read_from_top_browser.py`
(fake Claude's new `long` reply).

### TL-12

**Toasts that wait for you, Undo, and tabs that say what is happening** (A7, A9). T3 Code's
toast counts down only while the page is visible and focused (`toast.tsx:552-600`); its tab
title and favicon carry the thread's state (`appInit.tsx:150-200`,
`threadNotifications.ts:42-80`). Huo's `notify.js` runs a plain `setTimeout` and drops the
previous toast; `needs-you.js:352` and `review-loader.js:12` pass the kind `"error"`, which
`notify.js` does not know, so both show as plain information; Later and Dismiss have no Undo;
the title is static.

Work: a timer that counts visible time and pauses on hover and focus; up to three toasts
stacked; `"error"` fixed to `"bad"` and a test that every `toast(` call uses a known kind;
Undo on Later, Dismiss and Mark all seen; the task page title says "Running · title" or
"Your turn · title"; `<time data-ago>` updates at the next minute.

Check: a browser test with a fake clock: a toast shown while hidden is still there when the
page becomes visible; Undo restores the row.

Built 2026-12-20: `notify.js` keeps up to three toasts in a `.notify-stack` (a fourth closes the
oldest; the same text replaces itself) and each counts only visible time: it pauses while the
page is hidden, the window has no focus, or the pointer or keyboard focus is on it. An unknown
kind falls back to `info`. `BatonNotify.undo(text, onUndo)` is used by Later and Dismiss (the
earlier snooze entry comes back) and by Mark all seen (the keys it marked count again; with
sync on, a new `unseen` mark clears `seen` on the server, but a device that already pulled the
seen mark keeps it). The task page title starts with "Running ·" or "Your turn ·" (status
changes reload the page); `needs-you.js` reads the base title each time, so its "(2)" count
stays in front. Task rows carry `<time data-ago="<age in seconds>">`; `static/ago.js` rewrites
it when its text would change (age, not a timestamp, so a wrong phone clock does not matter).
Tests: `tests/test_tl12_toasts.py`, `tests/test_tl12_toasts_browser.py`.

## Second batch

Marco approved on 2026-12-20 the four proposals this plan had left to him (C5, E8, G7, G2);
they are TL-13 to TL-17. TL-11 and TL-12 above open the batch. TL-11 to TL-22 went into `STATUS.md` in two steps (its 10 KB limit).

### TL-13

**A task cut by a restart goes on by itself** (C5; after TL-09). T3 Code continues
interrupted threads after an update, a crash or a reboot, skips those waiting for an answer,
caps the chain at 3 in 5 minutes and tells the agent to confirm that a half-done action did
not already take effect (`orchestration-v2/RestartContinuation.ts:33-36, 300-320`). In Huo a
task whose agent was cut mid-run ends as failed with `INTERRUPTED_MESSAGE`
(`runner.py`, `recover()`), and "Continue from the branch" is a tap (`next_step.py:184`).

Work: a switch on Machines, "Continue interrupted tasks after a restart" (on by default,
Marco's decision). On start, each local task interrupted mid-agent gets the existing
continue-from-the-branch follow-up, queued by Huo, with the sentence "Check first whether the
step you were on already happened". At most 2 continuations of one task in 30 minutes, then
it stays for the owner. Never for an untrusted (inbox) task, a policy task, a work-folder
task, a task the owner cancelled, or an agent under a usage-limit hold. The follow-up has
the same agent, model and permissions as the original. One Telegram line says what was
continued.

Check: tests with a fake clock: one interrupted task gives one follow-up; a third
interruption in 30 minutes gives none; the excluded kinds give none; the switch off gives
none.

Built 2026-12-20: `baton/restart_continue.py`. At start-up `web.py` calls `recover()` and then
`restart_continue.queue()`, which builds the same follow-up as the task page's button (the
shared `next_step.followup_context` plus the "continue" reply, and one more sentence: check
first whether the step already happened) with `start_from = "interrupted:<id>"`, the same
agent, model, effort, priority and map item, first in its priority. It is only queued
(`submit_batch(start=False)`): the lifespan's `dispatch()` starts it, as for any task queued
before the restart. The chain is followed back through `start_from`; runs Huo queued itself
carry a step ("Queued by Baton to continue a run a restart cut"), and two of them in the last
30 minutes stop a third. Left for the owner: inbox, policy and work-folder tasks; a run whose
cancel was pressed (`Runner.cancel` now saves a "Cancel requested by the owner" step at once,
so a restart before the thread saves "cancelled" is recognised); an agent under a usage-limit
hold; a run whose worktree or local clone is gone (the follow-up would start from scratch).
The interrupted run gets a step naming its continuation, so its page offers "Open the
continuation" instead of a second "Continue from the branch". The phone gets one line: all
continued ("▶ Continuing after a restart", warn), or which went on and which wait (bad). The
switch is a `meta` value (`restart_continue`, "1" unless turned off) on `/machines`. Tests:
`tests/test_tl13_restart_continue.py`.

### TL-14

**Approvals say when they end, and he chooses how long** (E8). A chat approval waits 600 s
and then answers Deny (`agent_chat.py:89`, `PERMISSION_TIMEOUT`); the Telegram text says
"before it times out" with no time (`notify.py:759-786`). T3 Code's approvals wait until
answered (`PendingApprovalCard.tsx`).

Work: "Valid until 14:12" in the approval and question messages and on the card in the
chat. A setting beside the notification settings: 10 minutes (default), 1 hour or 4 hours,
passed as `permission_timeout`. The command is still shown again when he presses.

Check: tests: the message carries the time for each setting; the timer uses the chosen
value; the default is unchanged.

Done (2026-12-20): `NotificationPreferences.approval_minutes` (10, 60 or 240; saved rows
without it read as 10) with `approval_seconds` and `clock()` in his quiet-hours zone. The
setting sits in the notification form on /machines; saving it calls
`AgentChats.set_permission_timeout` and `LocalHarnessManager.set_permission_timeout`, which
also update open chats and running local turns (a request already waiting keeps the end it
showed), and `web.py` applies the saved value at start. The chat card already showed
"Denied automatically at HH:MM" (GN-83); now the Telegram approval and question texts end
with "Valid until HH:MM", and the local AI's reminder carries its `expires` too. The form
shows only once a notification channel is set up, as the rest of it does.
Tests: `tests/test_tl14_approval_time.py`.

### TL-15

**Run his named checks from the task page** (G7). `named_checks.py` runs commands the owner
listed in `~/.baton/named-checks.json` (`execute`, `record`), today only for orchestration
plans (GN-129). T3 Code runs a project's actions from the thread menu (`docs/user/t3-json.md`).

Work: on a task page with an open pull request and its worktree still present, one button
per check listed for that repository ("Run unit-tests"). A press posts with the form token,
runs `named_checks.execute` in the worktree with its own time limit, inside the Docker
sandbox when it is ready and on the host otherwise (the page says which), and shows the exit
code and the end of the output. The result is kept with the task. No new source of
commands: only names from his file.

Check: tests with a fake runner: the buttons appear only with a worktree and a listed
check; a press stores the result; an unknown name is refused.

Done 2026-12-20: `baton/task_checks.py`, `POST /tasks/{id}/checks`, the "Your checks" section
of `task.html`; `tests/test_tl15_task_checks.py`. Details in
[named-checks.md](named-checks.md#from-the-task-page-tl-15-2026-12-20).

### TL-16

**Recurring tasks: templates and schedule** (G2, part 1). T3 Code's scheduled tasks count
from the slot that was due and skip a fixed-time run missed by more than 10 minutes
(`scheduledTasks/Schedule.ts:17-61, 88-96`). Huo repeats only Town Hall debates and quota
pings; tasks have `start_after` (`runner.py:396`) but nothing recurs.

Work: a table of owner-written templates (title, details, repository, agent, model, effort,
weekdays and time in his time zone, on or off) and a form under Tasks, "Recurring". One new
step in the minute tick (`web.py`, beside "map tasks") queues a normal task when a slot is
due: worktree, pull request, quota hold and review as for any task. A slot missed by more
than 10 minutes is skipped; so is a slot whose previous run is still queued or running. The
task row says "Recurring: <template>".

Check: tests with an injected clock: one task per slot; a missed slot and a still-running
predecessor give none; a template switched off gives none.

Built 2026-12-20 ([recurring-tasks.md](recurring-tasks.md)): `baton/recurring.py`
(`RecurringTasks`, table `recurring_templates`, `Task.recurring`), the "recurring tasks" step
after "map tasks", `/tasks/recurring` (`routes/recurring.py`, `recurring.html`). Saving or
switching a template on counts from that moment; repositories only, never a work folder; the
task id comes from the slot. Tests: `tests/test_tl16_recurring.py`.

### TL-17

**Recurring tasks: "only if", Run now and a weekly cap** (G2, part 2; after TL-16). T3 Code
runs an optional gate before each timed run and starts the agent only when it exits 0
(`ScheduledTaskService.ts:1289-1345`).

Work: a template may name one check from `~/.baton/named-checks.json` as its condition
(never free text, never a file from the repository): the task is queued only when the check
passes, and a skipped slot is one line in the template's history, with no notice. A "Run
now" button. A "most per week" number per template (default 7). Runs that end with no
changes fold into one line per template on Tasks.

Check: tests: a failing condition queues nothing and spends no agent; the cap stops the
eighth run of a week; Run now ignores the schedule but not the cap.

Built 2026-12-20: `baton/recurring.py` (`only_if`, `weekly_cap`, `run_now`, the table
`recurring_runs`, `fold_no_changes`), `TaskChecks.run_in_folder`, `POST
/tasks/recurring/{id}/run`. The condition runs in the repository's local clone (sandbox when
ready, else this computer) in its own thread; Run now also skips the condition (he pressed it)
but keeps the cap and one run at a time. Tests: `tests/test_tl17_recurring_conditions.py`;
details in [recurring-tasks.md](recurring-tasks.md#part-2-conditions-run-now-and-the-weekly-cap-tl-17-2026-12-20).

### TL-18

**Nothing secret leaves for Telegram** (E3). T3 Code never sends failure text through push:
it is replaced by a constant (`relay/AgentAwarenessRelay.ts:229-239`). Huo's `notify._mask`
hides only Huo's own bot token and webhook address; an approval message carries the raw
command, a chat line the first 200 characters of the answer, a task line the agent's
summary. No pattern for keys exists in `baton/` (`grep ghp_ baton/*.py` finds nothing).

Work: `baton/secret_scrub.py` (standard library): GitHub tokens (`ghp_`, `github_pat_`),
`sk-ant-` and `sk-`, AWS `AKIA…`, Slack `xox[bp]-`, Tailscale `tskey-`, JWTs, PEM blocks,
`Authorization: Bearer …`, and `NAME=value` where the name contains KEY, TOKEN, SECRET or
PASSWORD become `[hidden]`. Called once in `Notifier.send_sync` over the title, the body,
the Telegram text and the webhook body.

Check: a table test with one invented sample per pattern and plain text left unchanged; a
test through `send_sync` with a fake client.

### TL-19

**Telegram opens the exact chat, and an approval closes itself** (E4, E5). T3 Code's
notifications carry a strict link to their thread (`notificationPayload.ts:51-100`) and are
closed when the thread was visited elsewhere (`ThreadNotificationCoordinator.tsx:115-122`).
Huo's chat lines end in a bare `/chat` (`notify.py`, `format_chat`), though
`chat_approvals.thread_href` already builds the link; `_send_telegram` throws away the
`message_id`, so a message answered on the page keeps live-looking buttons.

Work: `thread_id` in the notice payloads; the link to the exact chat in the text and as an
"Open chat" button, only when `BATON_PUBLIC_URL` is https and not localhost (Telegram
refuses a bad button address and the whole message would be lost: without it, no button).
Keep `message_id` per approval; when it is answered on the page, pressed, expired or
cancelled, edit the message: no buttons, and "Answered on the page, 14:03", "Allowed once,
14:03" or "Expired".

Check: tests with a fake Telegram: the keyboard with and without a public address; an answer
on the page produces one `editMessageText` for that id; a second press says it was answered.

Done 2026-12-20: chat and approval notices carry `thread_id` and end with the exact chat
(`Notifier.chat_link`); an "Open chat" link button is added only when `Notifier.public_buttons`
(https, not localhost or 127.x). `TelegramApprovals.sent` keeps the `message_id` and text of each
approval and question; `AgentChats(on_permission_done=…)` calls `Notifier.permission_settled`,
which closes the message with `editMessageText`. Details in
[telegram-approvals.md](telegram-approvals.md#the-message-closes-itself-tl-19-2026-12-20);
tests in `tests/test_tl19_telegram_close.py`.

### TL-20

**Quota before he sends: the cold-cache chip and what is left** (B2, B12). Claude's prompt
cache lasts about an hour on a subscription; after it, the next message re-reads the whole
chat at full price. T3 Code reads the lifetime from the usage block
(`ClaudeAdapter.ts:352-359`) and offers Compact beside Send from 200,000 tokens once it has
passed (`shared/claudeCompaction.ts:46`, `contextWindow.ts:280-296`). Huo offers Compact
only at 80 % of the window (`chat_context.OFFER_AT`) and closes an idle agent after 30
minutes (`agent_chat.IDLE_SECONDS`), so a chat he returns to is usually cold. The chat shows
no quota until a turn fails.

Work: keep the time of the last answer and the cache lifetime (1 hour when the usage block
reports `ephemeral_1h_input_tokens`, else 5 minutes) in the chat's context state. With
200,000 tokens or more and the lifetime passed, a chip beside Send: "May be cold · 240k
tokens · Compact first / Keep", using the existing compact-then-send path. Never automatic.
Beside the agent and model chip, "62 % · resets 14:00" from `quotas.all_windows`, with the
reading's age when it is old and a warning style from 90 % used.

Check: tests with a fake clock and a usage fixture: the chip appears after the lifetime and
not before; Keep sends as written; the quota chip shows the window of the chat's agent.

Done 2026-12-20: `ContextState.note_cache`/`cache_answered`/`cache_state` (`chat_context.py`),
the figures on Claude's `done` event and in the new `chat_threads.cache` column, so a closed
chat still says it; `baton/chat_quota.py` and `GET /api/chat-quota`; the two chips in
`chat.html`/`agents-chat.js`. Only Claude Code reports its cache, so only it gets the chip.
Details in [chat-cold-cache.md](chat-cold-cache.md); tests in `tests/test_tl20_cold_cache.py`.

### TL-21

**"Changes so far" on a running task** (D3). T3 Code lists changed files with line counts
first and loads patches later (`contracts/src/review.ts:20-45, 97`). Huo writes `diff_stat`
only at commit time (`runner.py:1646`): during a 30-minute run the page shows steps, not
what has changed.

Work: while a task page is open on a running local task, at most every 15 s, run
`git --no-optional-locks diff --numstat HEAD` and `status --porcelain` in the task's own
worktree (the path Huo derives, never one from the page). Show "4 files · +60 −9 so far"
and a folding list of files. Skip a round when the last one took over 2 s. Nothing runs when
nobody watches.

Check: a test with a temporary repository and an edited file; a test that no git call
happens without a watcher.

### TL-22

**Commits and pull requests say what was done; a red check shows why** (D5, D6). T3 Code
writes commit and pull request text from the change (`git/GitManager.ts:1232-1280`) and
links each check to its job (`PullRequestChecksPopover.tsx:30-150`). Huo's commit body is
"Task from Baton, done by X" plus the whole prompt (`runner.py:1652`), and the pull request
repeats the prompt, though the agent's own report exists before the commit. The task page
names at most three failed checks with no link (`task.html:114`); `Hub.failed_logs` exists
and only the fix round uses it.

Work: the commit body is the agent's Summary and Changes lines (1,500 characters at most)
and the "Code +80 −10 · Tests +120" line; the pull request body is Summary, Changes, Checks,
then the prompt folded under `<details>`. Local absolute paths (`C:\Users\…`) are removed
first: several repositories are public. Each failed check links to its job, and "Show the
end of the log" loads the same masked 80 lines the fix round reads, on demand.

Check: a unit test of the text builder with a Windows path in the summary; a fragment test
of the failed checks with a fake `failed_logs`, and no call before the button is pressed.

Built 2026-12-20: `baton/commit_text.py` builds both texts from `Task.summary` (read with
`artifacts.parse_structured_report`; an unstructured report counts as the Summary).
The commit is the title, then Summary and Changes cut to 1,500 characters, the size line and
"Task from Baton, done by X."; with no report the prompt stands in, cut the same way. The
size line counts every file of `git diff --cached --numstat` by `pr_patch.changed_file_kind`
("Code +80 −10 · Tests +120 · Docs +3"; a kind with no lines is left out). The pull request is
`## Summary`, `## Changes`, `## Checks` (10,000 characters each), the size line, the prompt
(20,000 at most) in `<details>` (a `</details>` inside it is escaped) and the line about the
merge. Every piece goes through `public_text`: a path inside the task's worktree, its local
clone or Baton's data folder becomes the repository path with forward slashes
(`C:\…\wt\baton\x.py` → `baton/x.py`); any other drive, UNC, `/home/…` or `/Users/…` path
becomes `[local path]` (a backticked path may hold spaces, a bare one ends at a space and never
takes the sentence's comma); then `secret_scrub.scrub` hides key-shaped text. On the task page,
`Hub.pull_state` adds `failed_links` (each failed check run's `html_url`, a status's
`target_url`; only `https://` becomes a link), shown instead of the three bare names. "Show the
end of the log" is a `<details>`; `static/failed-logs.js` fetches
`GET /tasks/{id}/failed-logs?sha=<head>` only when it opens, and that route calls
`Hub.failed_logs` (the fix round's 80 lines of at most 3 jobs; GitHub masks the repository's
secrets, `scrub` hides the rest) and answers an escaped, `no-store` fragment. Tests:
`tests/test_tl22_commit_text.py`.

## Next batches (accepted, not yet in STATUS.md)

| ID | What | Size |
| --- | --- | --- |
| C2, C7 | Failure classes (sign-in, transient, too large) with one guidance line and one automatic retry; a silence watchdog for task runs (measure the longest real gap first) | M, S |
| C3 | Duplicate-proof posts: a request id on New task, Continue and Merge now | S |
| F4, F7, F11 | Budget tests for page weight and SQL statements; per-file asset hashes; no new `time.sleep` in tests | S, S, S |
| B5, B6 | A handoff keeps the first request; search inside chat messages | S, S |
| B9, F3 | Long chats: the newest 80 messages first, `content-visibility`, re-render only the open tail while streaming (count messages in the real database first) | M |
| A4 | Prefetch on intent and a page cross-fade (check `no-store` and that no linked GET changes state) | S |
| D7, D8, D9 | Patch view: unchanged lines between hunks, changed words marked, viewed marks that survive a push | M, S, S |
| E6, E7 | A Telegram line when a browser signs in; chat approvals in the Needs-you poll | S, S |
| C4, G5 | Agent CLI versions seen, kept per task, flagged when they change | M |
| C8, G8 | Database copy before a schema change, refusal of a newer schema, a Data card with retention | S, S |
| F5, F6, F10 | One shared change watcher for the streams; a stall recorder in `/healthz`; the real restart time | M, S, S |
| A5, A8, A11, A12 | Space, layer and motion tokens with a test; a light keyboard layer; "arm to confirm" for the last six `confirm()`; pins in the sidebar | M, M, S, S |
| B7, B8, B10, B11 | `@` file names from the chat's folder; a warning before sending what looks like a key; attachments in drafts; "Edit from here" | M, S, M, S |
| D2, D4, D10 | Worktree cleanup that ignores regenerable caches (count the kept worktrees on the PC first); local clones kept current (a switch, off by default); fewer GitHub calls per page | S, M, S |
| G4, G6 | `.baton/setup.json` run when a worktree is created; a task that ends with a question gets buttons | M, M |
| F8, F9 | "Fails before, passes after" proof for fix tasks; A/B benchmark with a noise floor | M, S |

Decided by Marco on 2026-12-20 ("I approve all of it"): recurring tasks with a condition (G2), automatic
continuation after an unplanned restart (C5), named checks run from the task page (G7) and longer
approval time-outs (E8). They are TL-13 to TL-17 above.

## Left out

Marco took back part of this list on 2026-12-21: see [the workbench](workbench.md).

Event sourcing, Effect and durable workflow scripts; per-turn checkpoints and revert (the
branch and pull request are the undo); custom themes, tooltips, skeletons, a resizable
sidebar; rich-text composer, slash menu, syntax highlighter, KaTeX, HTML renders; Web Push
(Telegram already has buttons, history and works with the page closed); pairing links,
relay, device list, widgets, offline outbox, swipe actions; an integrated terminal and web
previews (new ways in); 1Password references and secret cards (Huo never handles
credentials); managed policy; automatic CLI updates; a process list with Kill; compact wire
formats, list virtualisation in JavaScript (`content-visibility` gives most of it).

## Corrections

- A reader said `huo-remember` and `huo-sync` are never set, so recent searches and alert
  sync cannot be reached. Wrong: `daily.js` writes `"huo-" + key` from the switches under
  "My space" on Projects. The proposed "This device" page (A6) is dropped; TL-08 keeps
  recents behind that switch.
- A test that failed on this pull request is unrelated to it:
  `tests/test_gn226_quota_hold.py` expected "resumes at HH:MM", and `next_step.clock_text`
  writes "Thu HH:MM" when the time falls on another day, so the test failed in the last
  hour of every day (UTC on GitHub, Madrid on the PC, where it also stops a self-update).
  Fixed here.
- A second unrelated failure, on the Windows runner only, three runs in a row (and on `main` after
  #380): `tests/test_orchestration.py::test_live_refresh_coalesces_events_during_fetch_and_keeps_edits`
  gives Node 10 seconds, and the runner now needs more to start it. Raised to 60 here; with it red, no
  task of this batch could merge.

## Parked

GN-230 to GN-233, DS-03 and LE-19 (written the same night, from Huo's log and pages) are
parked by Marco until this push is done; their instructions stay in
[task notes](task-notes.md). GN-229 stays: [D's reader](#tl-05) found the design T3 Code
uses for it (a stored snapshot per pull request, read by tier: open and recent every sweep,
quiet every 5 minutes, merged or closed never again, doubling back-off after a failed read).
