# Scheduled: tasks and messages that run by themselves (TL-16, 2026-12-20; HX-79, 2026-12-22)

Since HX-79 the page is called **Scheduled** (`/tasks/recurring`, the same address). Each template does one of three things,
queue a task, send a message to a conversation or begin one of his [workflows](workflows.md) (HX-80), and says when. The first half of this page is HX-79; the rules of the
two older parts, further down, still hold.

## What it does, and when (HX-79)

| | |
|---|---|
| **A task** | As before: a normal local task, with its own worktree and pull request. |
| **A message to a conversation** | One he picks, which goes on each time, or a new one each time in a project, with its agent, model and how much it asks him. |
| **At a time** | Weekdays, and one or several times of the day. |
| **Every so often** | Every 15 minutes at least, on those weekdays, all day or between two hours. It counts from the first hour (or midnight), not from the last run, so the page can say when. |
| **Once** | A date and time. "Send later" of a conversation makes one of these. |
| **When it is called** | Somebody calls its own address. See [below](#called-from-outside). |
| **When something is opened on GitHub** | An issue or a pull request, in one repository. Only a workflow ([there](workflows.md#what-begins-one)) or a [helper](helpers.md#by-itself-hx-109), which also wakes when one is merged, when the checks of the main branch fail or when a task ends. |

A message can be of one of his [helpers](helpers.md): it is written on the page of that helper, and here it has its switch, its history and the way there. It can also be a look around, which begins no conversation ([proposals](helpers.md#what-it-proposes-hx-110)).

The form keeps count of how many times a week that is, and proposes it as "Most per week" (up to 50 for a task, 700 for a
message). Four examples fill the empty form.

**From a conversation:** its menu has "Repeat a message…", which opens the form with that conversation and his last message.
"Send later" is in the menu of the send button. A line over the message box says what is on its way, and a message that goes
once can be taken back there: its text returns to the box.

### The message

It goes the way of one he writes (`open_chat()` and `say()` of `routes/chat.py`): it opens the conversation when its agent is
closed, and waits in its queue when the agent is at work. It is saved with who sent it (`timer:<id>:<title>`), the page
shows it with a clock and a link, and for any other agent it is still the owner's.

| What is found | What happens |
|---|---|
| He stopped the conversation, or put it away, or messages of his wait in it | Nothing is sent, and the history says why. Writing in it again is what lifts a Stop. |
| Its agent has no quota left, or the last run ended in a limit | Nothing until the reset. |
| A goal, a usage limit or a restart is in the middle; two others are at work; Docker is still starting | It waits, up to two hours. |
| Its last message is still waiting or being answered | Skipped: never two. |
| The conversation was deleted | It is switched off and he is told. What was for once goes with it. |

A conversation it starts asks him about everything unless he chose otherwise, always in its container: a work folder of his
is not offered. What a clock started cannot start others through `baton mcp`.

### What holds it

- **Missed while the computer slept:** once at most, and only if it is not 10 minutes late. What he sends once still goes, up to a
  day late: he wrote it, and there is no next one.
- **Three failures in a row** (an answer that ends in an error, an agent that is not there, a task that fails) switch it off, with a
  notice. What he did himself, like a Stop, is not a failure. The same line repeated is one line with a number.
- The slot is marked before anything is sent: if Huo stops in the middle, one run is lost and none is made twice.
- Conversations something writes in are not put away for being old (HX-58).

### Called from outside

Off until he presses "Make its secret". Then `POST /api/hooks/<id>` starts it, for a program that:

- sends `Authorization: Bearer <secret>`, or
- signs the body with it in `X-Hub-Signature-256`, as GitHub, Gitea and Forgejo do.

```
curl -X POST https://<this computer>/api/hooks/a1b2c3d4 -H "Authorization: Bearer $SECRET" -H "Content-Type: application/json" -d '{"message": "the backup failed"}'
```

**It works only from his own network**: Huo listens on this computer and on his Tailscale. A site on the internet, GitHub included, cannot reach it.

- **The secret** is shown once and kept as its SHA-256; another one, or none, stops it at once. The access key of Huo lets by only that exact
  address with POST (`web.require_auth`), and `routes/hooks.py` asks for the secret. An id that does not exist answers the same as a wrong secret.
- **A limit of keeping only the hash:** to check a signature one needs what the sender signed with. The secret is longer than a block of
  SHA-256, and for such a key HMAC uses its SHA-256 (RFC 2104), so the hash is enough. It is also enough to sign: whoever can read Huo's
  database could call the address.
- **What came goes in only where he wrote a placeholder**: `{{body}}`, `{{body.a.0.b}}` (JSON or a form), `{{header.x-github-event}}`. Headers that
  carry keys are never put in. Each value goes to the agent inside a mark with a number nobody outside knows, with a line that says it is data
  the owner has not read; `@`, `$` and `/word` in it are broken so that no agent takes them as an order. The message is saved as the call's, not as his.
- **Conditions**, one per line: `body.action = opened, reopened`. All have to be true.
- **How free:** a call writes in a conversation only if that one asks him at least as much as the template says, never in one that works on this
  computer itself or with the open web. A task is always Claude Code's, `untrusted` like those of the [inbox](task-inbox.md): in its container,
  and its pull request waits for him.
- **How many:** 256 KB each; 60 requests a minute; 30 an hour that start something; three runs open at once; and the weekly cap. A delivery
  that comes again with the same `X-GitHub-Delivery` (or `Idempotency-Key`, `webhook-id`…) within seven days does nothing.
- **Calls**, in the row, says what was done with the last ten and why. What came in them is not kept.

| Answer | |
|---|---|
| 202 `accepted` | It starts now; opening a conversation goes on after the answer. |
| 200 `again`, `filtered` | Known already; a condition was not met. |
| 401, 413, 429 | No secret or signature; too big; too many. |
| 409, 503 | Off, or that conversation cannot take it; busy, try later. |

### Left out, on purpose

Joining several calls in one, a secret of the sender's own, other signatures than HMAC-SHA256, a fresh session in the same conversation, sending into
the turn that runs, files in a message for later, and an agent that makes its own schedules.

### In the code

`recurring_when.py` (slots), `recurring.py` (the minute, the history, how runs ended), `hooks.py` (secret, placeholders, conditions, log),
`routes/recurring_chat.py` (before, sending, after), `routes/hooks.py` (the address), `routes/recurring.py` (the page and "later"),
`static/recurring.js` and `.css`, `static/chat-later.js`. Tests: `tests/test_hx79_scheduled.py`.

# The first two parts: recurring tasks (TL-16)

Marco approved recurring tasks on 2026-12-20 (G2 in [t3code-review-4.md](t3code-review-4.md#tl-16)).
Part 1 (TL-16) is templates and the schedule; part 2 (TL-17, below) adds an "only if" check,
Run now, a weekly cap and the fold of no-change runs on Tasks.

## What he sees

**Tasks › Scheduled** (`/tasks/recurring`) lists his templates, one row each: what it does, when, the next run and one line about
the last one. The form opens with "New", "Edit", an example or from a conversation. The switch, Edit and Delete are plain forms,
so all but the live count of runs works without scripts.

A task a template queued says **"Recurring: <template>"** on its row on Tasks and on its page;
both link back to the template. Deleting a template leaves its tasks in the history ("deleted
template").

## How it runs

`baton/recurring.py` (`RecurringTasks`). One step in the minute tick (`web.py`, after
"map tasks"), `recurring tasks`:

1. For each template that is on, find its **newest slot** (`recurring_when.latest_slot`): the last chosen weekday and time,
   in his time zone (the one in Machines › Mobile notifications, `notify_preferences.quiet_zone`),
   at or before now.
2. Nothing to do if that slot is not after `armed_at` (the template was saved or switched on
   after it) or was already handled (`last_slot`).
3. **Missed by more than 10 minutes** (`MISSED_AFTER`): marked `missed`, no task. After a night
   with Huo off, Monday's 09:00 does not start at 14:00, and old slots never pile up.
4. **Previous run still queued or running** (a task with the same `recurring` id): marked `busy`,
   no task. One run of a template at a time.
5. Otherwise a normal local task is queued with `Runner.submit`: its own worktree and branch
   `baton/<id>`, pull request, quota hold, review and merge rules, exactly like the form's.
   `Task.recurring` keeps the template id.

A self-update in progress (`UpdateInProgress`) leaves the slot unmarked, so the next tick tries
again while it is still within the 10 minutes. An agent that is not installed or a repository
without a clone leaves a `refused` line instead of a task, once per slot.

### Why these rules

- **Count from the slot, skip what was missed** comes from T3 Code
  (`scheduledTasks/Schedule.ts`): catching up after downtime would start several runs at
  once, at a time he did not choose.
- **Saving or switching on counts from that moment**: otherwise a template written at 09:05 for
  09:00 would start immediately, which surprises more than it helps.
- **The task id comes from the slot** (`<slot time>-<title>-<template id>`), not the clock:
  each slot is handled once per template, so two runs never share an id (the store's upsert
  would merge them into one row).
- **Repositories only**: a work folder has no git and no undo (`docs/work-folders.md`); a task
  that starts while he is away should always end in a pull request he can close.
- The base branch is the project's branch, read when the template is saved, so the tick makes
  no GitHub call.

## Storage

The SQLite table `recurring_templates` (`db.py`) and the column `tasks.recurring`. Weekdays are
digits `0` (Monday) to `6`; the time is `HH:MM`, or several with commas. At most 50 templates. HX-79 added the columns of the
other schedules and of the messages, how each run ended, and the table `recurring_calls`. Rows from before keep working as they were.

## Part 2: conditions, Run now and the weekly cap (TL-17, 2026-12-20)

**Only if.** A template may name one check from his `named-checks.json` (Baton's data folder,
the same file as the task page's checks, `docs/named-checks.md`) for its repository. The form
offers only the names listed there for that repository, and the save refuses any other; never
free text and never a file from the repository. At each slot, after the missed, busy and cap
rules, Huo reads the file again, finds the check and runs it in the repository's **local
clone** with `TaskChecks.run_in_folder`: the Docker sandbox when it is ready (read-only mount,
no network), otherwise this computer, never through a shell, with the check's own time limit.
Exit 0 queues the task; anything else (a failure, a time-out, a check that could not start) is
one `skipped` line in the template's history ("has-work failed (exit 1, this computer)"), with
no notice and no agent. A name that is no longer listed, or a broken file, is a `refused` line.

The check runs in a **thread of its own**, so the minute tick never waits for it (a check may
take up to an hour). While it runs the slot is marked `checking` and the template counts as
busy: the next slot and Run now wait. A restart in the middle loses that slot (it stays
"checking" on the page until the next one).

**Most per week** (default 7, 1 to 50 for a task): the tasks the template queued since Monday 00:00 in his
zone, scheduled or by Run now. When it is reached, the next slot is a `capped` line and Run now
is refused. A skipped or capped slot is not a run.

**Run now** (a button per template) queues the task at once. It ignores the days, the time,
the switch and the condition: he is there and pressed it, and a check he wants first is one
press away on the task page. It keeps the weekly cap and "one run at a time". Its task id ends
in `-now`, so it never meets a scheduled slot's id, and it leaves the schedule alone (the next
slot still runs).

**History.** Every handled slot and every Run now leaves one line in `recurring_runs` (queued,
busy, missed, capped, skipped or refused, with the reason). The page shows the newest one under
the template and the last 10 under "History"; lines older than 35 days are dropped, and
deleting a template deletes its lines. The weekly cap counts the `queued` lines.

**No-change runs fold on Tasks.** On a page of the history, the runs of one template that ended
with no changes show as one row, the newest, with "+N earlier with no changes" beside its
"Recurring" chip (`recurring.fold_no_changes`). The fold is per page; the status chips still
count every task.

### Why these choices

- **The local clone, not a new worktree**: the condition decides whether to spend an agent, so
  it must be cheap; a worktree would cost a fetch and a checkout per slot. In the sandbox the
  clone is mounted read-only.
- **The same place rule as the task page's checks** (sandbox when ready, else this computer):
  one rule for every named check. A condition that needs the network works only on this
  computer; the history line says where it ran.
- **The cap counts runs, not slots**: it is there to limit what the template spends.

## Tests

`tests/test_tl17_recurring_conditions.py` (TL-17), with an injected clock and a fake check
runner: a failing condition queues nothing and runs no agent, once per slot; a passing one
queues; an unlisted check, a broken file and a check that cannot run queue nothing; the check
runs beside the tick and blocks Run now meanwhile; the cap stops the eighth run of a week and a
new week has room; a capped slot runs no check; Run now ignores the days, time, switch and
condition but not the cap or a run still queued; the history is pruned and deleted with its
template; an older database gains the new columns; `run_in_folder` picks the sandbox or this
computer; no-change runs fold; the page saves a condition and a cap, refuses bad ones, and Run
now queues.

`tests/test_tl16_recurring.py`, all with an injected clock: one task per slot (and its fields);
10 minutes late still runs, 11 minutes does not; a queued or running predecessor gives none and
another template's run does not block; a template switched off gives none, and switching it on
after the slot waits for the next; only the chosen weekdays; a self-update retries; an
unavailable agent leaves one line; summer time keeps 09:00 on his wall clock; the page saves,
refuses bad input and a wrong token, names the template on rows, switches and deletes; the
minute tick calls the step.
