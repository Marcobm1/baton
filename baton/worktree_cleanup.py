"""Saved retention and daily maintenance for Baton's finished-task worktrees."""

import datetime as dt
import json
import logging
import os
import stat
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import copy_rules, db
from .task_store import Task, TaskStore
from .worktree import REASONS, LocalRepos, prune_task_worktrees

DEFAULT_DAYS = 7
MAX_DAYS = 3650
DAY_SECONDS = 86400
PREFERENCES_KEY = "worktree_cleanup_preferences"
LAST_RUN_KEY = "worktree_cleanup_last_day"
_log = logging.getLogger(__name__)


def _directory_size(path: Path) -> int:
    """Sum regular-file sizes without following symlinks or Windows junctions."""
    total = 0
    pending = [path]
    while pending:
        directory = pending.pop()
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            continue
        with os.scandir(directory) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(Path(entry.path))
    return total


PREVIEW_TTL = 60.0


class WorktreeCleanup:
    def __init__(self, store: TaskStore, repos: LocalRepos, work_folders: list[Path]):
        self.store = store
        self.repos = repos
        self.work_folders = work_folders
        self.in_use: Callable[[Task, Path], str] = lambda task, wt: ""       # HX-90: a chat or a terminal in it
        self._lock = threading.Lock()
        self._preview_cache: tuple[float, int, str, tuple[int, int | None]] | None = None

    def invalidate_preview(self) -> None:
        with self._lock:
            self._preview_cache = None

    def preferences(self) -> tuple[bool, int]:
        value = db.meta_value(self.store.dir, PREFERENCES_KEY)
        if not value:
            return False, DEFAULT_DAYS
        try:
            enabled, days = json.loads(value)
        except (ValueError, TypeError):
            _log.warning("Invalid saved worktree cleanup preference")
            return False, DEFAULT_DAYS
        if type(enabled) is not bool or type(days) is not int or not 1 <= days <= MAX_DAYS:
            _log.warning("Invalid saved worktree cleanup preference")
            return False, DEFAULT_DAYS
        return enabled, days

    def set_preferences(self, enabled: bool, days: int) -> None:
        if not 1 <= days <= MAX_DAYS:
            raise ValueError("Invalid worktree retention")
        with self._lock:
            db.set_meta_value(self.store.dir, PREFERENCES_KEY, json.dumps([enabled, days]))
            self._preview_cache = None

    def preview(self, days: int) -> tuple[int, int | None]:
        rev = db.meta_value(self.store.dir, "workspace_tasks", "")
        now = time.monotonic()
        with self._lock:
            cached = self._preview_cache
            if cached is not None and now - cached[0] < PREVIEW_TTL and cached[1] == days and cached[2] == rev:
                return cached[3]
        size = 0
        size_known = True

        def measure(path: Path) -> None:
            nonlocal size, size_known
            try:
                size += _directory_size(path)
            except OSError as exc:
                size_known = False
                _log.warning("Worktree size could not be estimated (%s)", type(exc).__name__)

        count = sum(result == "Would remove" for _, result in prune_task_worktrees(
            self.store, self.repos, apply=False, finished_before=time.time() - days * DAY_SECONDS,
            work_folders=self.work_folders, on_candidate=measure, in_use=self.in_use,
        ))
        result = (count, size if size_known else None)
        with self._lock:
            self._preview_cache = (time.monotonic(), days, rev, result)
        return result

    def _clean(self, days: int, now: float, source: str) -> int:
        count = 0
        report: dict = {"at": now, "by": "self" if source == "daily" else "hand", "gone": [], "kept": []}
        for task_id, result in prune_task_worktrees(
            self.store, self.repos, apply=True, finished_before=now - days * DAY_SECONDS,
            work_folders=self.work_folders, in_use=self.in_use,
        ):
            task = self.store.get(task_id)
            one = {"id": task_id, "repo": task.repo if task else "", "branch": task.branch if task else "", "words": {}}
            if result == "Removed":
                report["gone"].append({**one, "why": "old", "size": 0})
            else:
                report["kept"].append({**one, "why": REASONS.get(result.removeprefix("Kept: "), "unread")})
            if result == "Removed":
                count += 1
                _log.info("Removed worktree for task %s (%s cleanup)", task_id, source)
            elif result.startswith("Kept ("):
                _log.warning("Worktree cleanup for task %s: %s", task_id, result)
        copy_rules.keep_report(self.store.dir, report, "tasks")
        return count

    def clean_now(self) -> int:
        with self._lock:
            _, days = self.preferences()
            self._preview_cache = None
            return self._clean(days, time.time(), "manual")

    def tick(self, *, now: float | None = None) -> None:
        """Claim at most one automatic run per local date, including across restarts."""
        with self._lock:
            enabled, days = self.preferences()
            if not enabled:
                return
            now = time.time() if now is None else now
            today = dt.date.fromtimestamp(now).isoformat()
            with db.connect(self.store.dir) as conn:
                claimed = conn.execute(
                    "INSERT INTO meta(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value WHERE meta.value < excluded.value",
                    (LAST_RUN_KEY, today),
                ).rowcount
            if claimed:
                self._preview_cache = None
                self._clean(days, now, "daily")
