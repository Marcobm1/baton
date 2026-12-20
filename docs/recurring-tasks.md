# Recurring tasks (TL-16, 2026-12-20)

Marco approved recurring tasks on 2026-12-20 (G2 in [t3code-review-4.md](t3code-review-4.md#tl-16)).
Part 1 (TL-16) is templates and the schedule; part 2 (TL-17, below) adds an "only if" check,
Run now, a weekly cap and the fold of no-change runs on Tasks.

## What he sees

**Tasks › Recurring** (`/tasks/recurring`) lists his templates and has one form to add or edit
one: title, details, repository (only those with a local clone), agent, model, effort, the
weekdays, the time, and a switch. Each template shows its days and time, the next run, and one
line about the last slot ("queued", "skipped: the previous run was still queued or running",
"skipped: missed by more than 10 minutes", or "not queued: <reason>"). Switch off, Edit and
Delete are plain forms (no script needed).

A task a template queued says **"Recurring: <template>"** on its row on Tasks and on its page;
both link back to the template. Deleting a template leaves its tasks in the history ("deleted
template").

## How it runs

`baton/recurring.py` (`RecurringTasks`). One step in the minute tick (`web.py`, after
"map tasks"), `recurring tasks`:

1. For each template that is on, find its **newest slot**: the last chosen weekday and time,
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
digits `0` (Monday) to `6`; the time is `HH:MM`. At most 50 templates.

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

**Most per week** (default 7, 1 to 50): the tasks the template queued since Monday 00:00 in his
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
