# Recurring tasks (TL-16, 2026-12-20)

Marco approved recurring tasks on 2026-12-20 (G2 in [t3code-review-4.md](t3code-review-4.md#tl-16)).
This is part 1: templates and the schedule. Part 2 (TL-17) adds an "only if" check, Run now
and a weekly cap.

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

## Tests

`tests/test_tl16_recurring.py`, all with an injected clock: one task per slot (and its fields);
10 minutes late still runs, 11 minutes does not; a queued or running predecessor gives none and
another template's run does not block; a template switched off gives none, and switching it on
after the slot waits for the next; only the chosen weekdays; a self-update retries; an
unavailable agent leaves one line; summer time keeps 09:00 on his wall clock; the page saves,
refuses bad input and a wrong token, names the template on rows, switches and deletes; the
minute tick calls the step.
