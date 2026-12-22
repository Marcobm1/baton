"""TL-13: a task cut by a restart goes on by itself.

When Huo starts, `Runner.recover()` marks every task whose agent was running as
"Interrupted" (GN-153). With the switch on `/machines` on (the default, Marco's
decision), Huo then queues the same "Continue from the branch" follow-up the task
page offers, for each of those tasks, as if the owner had pressed it:

  - the same agent, model, effort and priority (and so the same permissions: they
    follow from the agent), the same map item, and `start_from = "interrupted:<id>"`,
    so the run starts from the interrupted branch and its unfinished files;
  - the usual follow-up context, the "continue" reply, and one sentence more: check
    first whether the step it was on already happened (a commit, a push, a pull
    request), because a restart can land between doing something and recording it.

Never for a task Huo must not run unattended again: an inbox (untrusted) task, a
managed policy task, a work-folder task (no branch, no undo), a task the owner was
cancelling when Huo stopped, one agent-guard stopped (AO-14), an agent held by a usage
limit, or one whose worktree or local clone is gone (the follow-up would start from scratch). And at most `LIMIT`
continuations of one task in `WINDOW_S`: a task that keeps getting cut (a crash it
causes itself, a PC that keeps sleeping) stays "Interrupted" for the owner.

How the limit counts: a continuation names the run it continues in `start_from`, so
the chain is followed back from the interrupted task; each run in it that Huo queued
by itself (it carries `STEP` in its steps) within the window counts.
"""

from __future__ import annotations

import logging
import time
from typing import Callable
from uuid import uuid4

from . import db, guard_stop, quota_hold, task_plan
from .agents import is_folder_task
from .next_step import CONTINUED_STEP, can_continue, continued_as, followup_context, followup_text
from .task_queue import ordered_queue
from .task_store import INTERRUPTED_PREFIX, Task, UpdateInProgress, new_id
from .worktree import task_worktree_path

ENABLED_KEY = "restart_continue"
LIMIT = 2                 # continuations of one task Huo queues by itself...
WINDOW_S = 30 * 60        # ...within this many seconds
STEP = "Queued by Baton to continue a run a restart cut"
# Written by `Runner.cancel` on a running task: a restart before its thread saved
# "cancelled" must not bring the task back.
CANCEL_STEP = "Cancel requested by the owner"

_log = logging.getLogger(__name__)


def _text(step: str) -> str:
    """A step's text without its "HH:MM:SS " time."""
    return step.split(" ", 1)[-1]


def enabled(data_dir) -> bool:
    try:
        return db.meta_value(data_dir, ENABLED_KEY, "1") != "0"
    except Exception as exc:
        _log.warning("Could not read the restart-continue switch (%s)", type(exc).__name__)
        return True


def set_enabled(data_dir, on: bool) -> None:
    db.set_meta_value(data_dir, ENABLED_KEY, "1" if on else "0")


def auto_queued(task: Task) -> bool:
    """A run Huo queued by itself to continue an interrupted one."""
    return any(_text(s) == STEP for s in task.steps)


def recent_continuations(task: Task, records: dict[str, Task], now: float) -> int:
    """How many runs in `task`'s chain (itself and the runs it continues) Huo queued by
    itself in the last WINDOW_S seconds."""
    count, seen, current = 0, set(), task
    while current is not None and current.id not in seen:
        seen.add(current.id)
        if auto_queued(current) and now - current.created_at < WINDOW_S:
            count += 1
        if not current.start_from.startswith(INTERRUPTED_PREFIX):
            break
        current = records.get(current.start_from[len(INTERRUPTED_PREFIX):])
    return count


def skip_reason(task: Task, records: dict[str, Task], held: set[str], now: float, *,
                worktree_ok: bool) -> str:
    """Why Huo leaves this interrupted run for the owner ("" = continue it)."""
    if task.untrusted:
        return "an inbox task"
    if task.policy_key:
        return "a managed policy task"
    if is_folder_task(task) or task.repo.startswith("folder:"):
        return "a work-folder task"
    if any(_text(s) == CANCEL_STEP for s in task.steps):
        return "the owner cancelled it"
    if any(_text(s).startswith(guard_stop.STOP_STEP) for s in task.steps):
        return "agent-guard stopped it"          # AO-14: the owner decides, never a restart
    if task.limit_stop or task.agent in held:
        return "its agent is held by a usage limit"
    if continued_as(task):
        return "already continued"
    if not can_continue(task):
        return "no branch to continue from"
    if not worktree_ok:
        return "its worktree is gone"
    if recent_continuations(task, records, now) >= LIMIT:
        return f"continued {LIMIT} times in {WINDOW_S // 60} minutes"
    return ""


def build(original: Task, context: str, t: dict, now: float, rank: int | None) -> Task:
    """The follow-up "Continue from the branch" makes, filled in by Huo."""
    prefix, reply = followup_text("continue", original, t)
    root = original.title
    if root.startswith(prefix + ": "):
        root = root[len(prefix) + 2:]
    title = f"{prefix}: {root}"[:200]
    details = context + reply + "\n\n" + t["rc_check_first"]
    task_id = f"{new_id(title)}-{uuid4().hex[:6]}"
    return Task(id=task_id, repo=original.repo, title=title, details=details, agent=original.agent,
                where="local", created_at=now, status="queued", branch=f"baton/{task_id}",
                base=original.base, model=original.model, effort=original.effort,
                priority=original.priority, queue_rank=rank,
                status_project_id=original.status_project_id, status_task_id=original.status_task_id,
                start_from=INTERRUPTED_PREFIX + original.id, fix_of=original.fix_of,
                chat_thread_id=original.chat_thread_id,    # HX-04: the same conversation
                race_id=original.race_id,                  # AO-15: and the same race
                plan_first=task_plan.inherits(original),   # AO-07: an unapproved plan is planned again
                steps=[f"{time.strftime('%H:%M:%S', time.localtime(now))} {STEP}"])


def queue(runner, interrupted: list[Task], *, t: dict, context: Callable[[Task], str] | None = None,
          now: float | None = None) -> dict[str, Task]:
    """Queue a continuation for each interrupted run that may go on by itself.

    Returns {interrupted id: its continuation}. Nothing starts here: the server's
    start-up dispatch() starts the queue, as for every task queued before a restart."""
    if not interrupted or not enabled(runner.store.dir):
        return {}
    now = time.time() if now is None else now
    context = context or (lambda task: followup_context(task, runner.store, t))
    records = {r.id: r for r in runner.store.all()}
    held = set(quota_hold.holds(records.values()))
    out: dict[str, Task] = {}
    for old in interrupted:
        old = records.get(old.id, old)
        wt = task_worktree_path(runner.store.dir, old)
        worktree_ok = wt is not None and wt.is_dir() and runner.repos.get(old.repo) is not None
        why = skip_reason(old, records, held, now, worktree_ok=worktree_ok)
        if why:
            _log.info("Interrupted task %s stays for the owner: %s", old.id, why)
            continue
        same = [r for r in ordered_queue(records.values()) if r.status == "queued" and r.where == "local"
                and r.priority == old.priority]
        rank = min((r.queue_rank for r in same if r.queue_rank is not None), default=0) - 1
        new = build(old, context(old), t, now, rank)
        try:
            runner.submit_batch([new], start=False)
        except (ValueError, UpdateInProgress) as exc:
            _log.warning("Could not queue the continuation of %s (%s)", old.id, type(exc).__name__)
            continue
        old.steps.append(f"{time.strftime('%H:%M:%S', time.localtime(now))} {CONTINUED_STEP}{new.id}")
        runner.store.save(old)
        records[new.id] = new
        out[old.id] = new
    return out
