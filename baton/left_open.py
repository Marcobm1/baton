"""Left-open pull requests stay mergeable, and the queue says when it waits on one (GN-175).

When Baton leaves its own PR open ("Pull request left open for you: ..."), main keeps
moving, and most often the only thing that then conflicts is STATUS.md. Every
``SYNC_EVERY`` seconds ``LeftOpenWatch.tick`` merges the base branch into each such
PR with ``review_merge.sync_with_base`` (STATUS.md and its archives only; any other
conflict is left alone, as ``sync_with_base`` raises ``LeftOpen`` for it).

A queued map run waits for its predecessor's pull request to merge. When that wait
passes ``WAIT_ALERT`` and the PR is one Baton left open, one Telegram line names it
(once per run and PR).
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .review_merge import sync_with_base
from .task_store import Cancelled, LeftOpen, Task, pr_number

_log = logging.getLogger(__name__)

SYNC_EVERY = 30 * 60
WAIT_ALERT = 30 * 60
LEFT_OPEN = "Pull request left open"
WAITING_PR = "Waiting for predecessor pull requests to merge."


class LeftOpenWatch:
    """``runner`` is the Runner; ``alert(entry)`` sends one Telegram line (set by web.py)."""

    def __init__(self, runner, *, alert: Callable[[dict], None] | None = None,
                 clock: Callable[[], float] = time.time):
        self.runner = runner
        self.alert = alert
        self.clock = clock
        self._next_sync = 0.0
        self._waiting_since: dict[str, float] = {}
        self._alerted: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ tick
    def tick(self) -> None:
        """Called once a minute: the sync runs when due, the wait check every time."""
        now = self.clock()
        self.check_waits(now)
        if now >= self._next_sync:
            self._next_sync = now + SYNC_EVERY
            self.sync_all()

    # ------------------------------------------------------------------ sync
    def left_open(self) -> list[Task]:
        return [t for t in self.runner.store.maybe_waiting_on_owner()
                if t.where == "local" and t.status == "done" and not t.merged and t.pr_url
                and t.branch.startswith("baton/") and (t.message or "").startswith(LEFT_OPEN)]

    def sync_all(self) -> list[tuple[str, str]]:
        """Try each left-open PR; returns (task id, outcome) for the tests and the log."""
        out = []
        for task in self.left_open():
            try:
                out.append((task.id, self.sync_one(task)))
            except Exception as exc:  # one PR's failure must not stop the others
                self.runner._log(task, f"!! Could not sync the left-open PR with {task.base} ({type(exc).__name__}): "
                                       f"{str(exc)[:200]}")
                out.append((task.id, "error"))
        return out

    def sync_one(self, task: Task) -> str:
        runner = self.runner
        repo_dir = runner.repos.get(task.repo)
        if repo_dir is None or not task.base:
            return "skipped"
        github = runner.github
        is_open = getattr(github, "pr_open", None)
        if callable(is_open) and not is_open(task.repo, pr_number(task.pr_url)):
            return "closed"
        wt = Path(task.worktree) if task.worktree else None
        temp = None
        if wt is None or not wt.exists():
            temp = self._temp_worktree(task, repo_dir)
            wt = temp
        steps: list[str] = []
        try:
            ident = ["-c", f"user.name={runner.git_name}", "-c", f"user.email={runner.git_email}"]
            try:
                sha = sync_with_base(runner, task, repo_dir, wt, ident, steps.append)
            except LeftOpen:
                return "left"           # a real conflict (or an unreadable file): the owner's
            except Cancelled:
                return "cancelled"
        finally:
            if temp is not None:
                self._drop_worktree(task, repo_dir, temp)
        if not sha:
            return "current"
        for text in steps:
            runner._log(task, f"== Left-open PR: {text}")
        return "synced"

    def _temp_worktree(self, task: Task, repo_dir: Path) -> Path:
        """A throwaway worktree on the PR's branch, as GitHub has it."""
        runner = self.runner
        path = runner.store.dir / "worktrees" / f"sync-{task.id}"
        if path.exists():
            self._drop_worktree(task, repo_dir, path)
        runner._write_git(task, repo_dir, "fetch", "origin", task.branch)
        runner._write_git(task, repo_dir, "worktree", "add", "-f", "-B", task.branch, str(path),
                          f"origin/{task.branch}")
        return path

    def _drop_worktree(self, task: Task, repo_dir: Path, path: Path) -> None:
        try:
            self.runner._write_git(task, repo_dir, "worktree", "remove", "--force", str(path), check=False)
        except Exception as exc:  # silent: the folder is removed below and `worktree prune` tidies Git
            _log.warning("Could not remove the sync worktree (%s)", type(exc).__name__)
        shutil.rmtree(path, ignore_errors=True)
        try:
            self.runner._write_git(task, repo_dir, "worktree", "prune", check=False)
        except Exception as exc:  # silent: harmless leftovers, pruned next time
            _log.warning("Could not prune worktrees (%s)", type(exc).__name__)

    # ----------------------------------------------------------------- waits
    def check_waits(self, now: float) -> list[dict]:
        """One alert per queued map run that has waited over ``WAIT_ALERT`` on a left-open PR."""
        records = {t.id: t for t in self.runner.store.active(parents=True)}
        sent, waiting = [], set()
        for task in records.values():
            if task.status != "queued" or not task.status_task_id or task.message != WAITING_PR:
                continue
            blocker = next((p for p in (records.get(r) for r in task.predecessor_runs)
                            if p and p.pr_url and not p.merged and p.finished
                            and (p.message or "").startswith(LEFT_OPEN)), None)
            if blocker is None:
                continue
            waiting.add(task.id)
            since = self._waiting_since.setdefault(task.id, now)
            key = (task.id, blocker.pr_url)
            with self._lock:
                if now - since < WAIT_ALERT or key in self._alerted:
                    continue
                self._alerted.add(key)
            entry = {"pid": task.status_project_id, "item": task.status_task_id, "pr_url": blocker.pr_url,
                     "minutes": int((now - since) // 60)}
            sent.append(entry)
            self._send(entry)
        for gone in set(self._waiting_since) - waiting:
            del self._waiting_since[gone]
        return sent

    def _send(self, entry: dict[str, Any]) -> None:
        if self.alert is None:
            return
        try:
            self.alert(entry)
        except Exception as exc:  # silent: the task's own message already says what it waits for
            _log.warning("Could not send the left-open wait notice (%s)", type(exc).__name__)
