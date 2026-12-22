"""Left-open pull requests stay mergeable, and the queue says when it waits on one (GN-175).

When Baton leaves its own PR open ("Pull request left open for you: ..."), main keeps
moving, and most often the only thing that then conflicts is STATUS.md. Every
``SYNC_EVERY`` seconds ``LeftOpenWatch.tick`` merges the base branch into each such
PR with ``review_merge.sync_with_base`` (STATUS.md and its archives only; any other
conflict is left alone, as ``sync_with_base`` raises ``LeftOpen`` for it).

A queued map run waits for its predecessor's pull request to merge. When that wait
passes ``WAIT_ALERT`` and the PR is one Baton left open, one Telegram line names it
(once per run and PR).

Every tick also settles finished tasks' pull requests (GN-229): ``settle_pulls`` reads,
oldest first and at most ``PR_BATCH`` a round, what GitHub says of each pull request
Baton still thinks open. Merged sets ``merged``; closed without merging sets
``pr_closed``; neither waits on the owner any more ("Needs you", Projects, the "PR open"
filter) and neither is read again. An open one is read again after ``OPEN_EVERY``. A
failed read changes nothing, is logged, and pauses that task (``FAIL_PAUSE`` doubling up
to ``FAIL_PAUSE_MAX``); a rate limit pauses the whole step until GitHub's time.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .github import GitHubError, parse_pr_url
from .review_merge import sync_with_base
from .task_store import Cancelled, LeftOpen, Task, pr_number

_log = logging.getLogger(__name__)

SYNC_EVERY = 30 * 60
WAIT_ALERT = 30 * 60
LEFT_OPEN = "Pull request left open"
WAITING_PR = "Waiting for predecessor pull requests to merge."
PR_BATCH = 5                 # GN-229: pull requests read per round (one round a minute)
OPEN_EVERY = 5 * 60          # an open one is read again after this many seconds
FAIL_PAUSE = 60              # a failed read waits this long, doubling each time ...
FAIL_PAUSE_MAX = 15 * 60     # ... up to this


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
        # GN-229, in memory (a restart reads each unsettled PR once more, PR_BATCH a round):
        self._pr_read: dict[str, float] = {}               # task id -> when GitHub last answered
        self._pr_fail: dict[str, tuple[int, float]] = {}   # task id -> (failures in a row, retry at)
        self._pr_paused_until = 0.0                        # a rate limit: no read before then

    # ------------------------------------------------------------------ tick
    def tick(self) -> None:
        """Called once a minute: PRs settle and the wait check runs every time, the sync when due."""
        now = self.clock()
        try:
            self.settle_pulls(now)
        except Exception as exc:  # the wait check and the sync must still run
            _log.warning("Could not settle finished tasks' pull requests (%s)", type(exc).__name__)
        self.check_waits(now)
        if now >= self._next_sync:
            self._next_sync = now + SYNC_EVERY
            self.sync_all()

    # ------------------------------------------------------------------ sync
    def left_open(self) -> list[Task]:
        return [t for t in self.runner.store.all()
                if t.where == "local" and t.status == "done" and not t.merged and not t.pr_closed and t.pr_url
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
        settle = getattr(github, "pr_settle_state", None)
        is_open = getattr(github, "pr_open", None)
        if callable(settle):
            state = settle(task.repo, pr_number(task.pr_url))
            if state in ("merged", "closed"):
                self._settled(task, state)   # GN-229: it used to learn "closed" and forget it
                return state
        elif callable(is_open) and not is_open(task.repo, pr_number(task.pr_url)):
            return "closed"
        runner._check_git_lines(repo_dir)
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

    # ----------------------------------------------------------------- settle
    def settle_pulls(self, now: float) -> list[tuple[str, str]]:
        """GN-229: read up to PR_BATCH unsettled pull requests; (task id, outcome) for each.

        Outcome: "merged", "closed", "open", "error" or "paused" (a rate limit; the round stops)."""
        github = self.runner.github
        read = getattr(github, "pr_settle_state", None)
        settings = getattr(github, "settings", None)
        if not callable(read) or (settings is not None and not getattr(settings, "github_token", "")):
            return []
        if now < self._pr_paused_until:
            return []
        tasks = [t for t in self.runner.store.unsettled_pulls() if parse_pr_url(t.pr_url)]
        alive = {t.id for t in tasks}
        for memo in (self._pr_read, self._pr_fail):
            for gone in set(memo) - alive:
                del memo[gone]
        due = [t for t in tasks if self._pr_fail.get(t.id, (0, 0.0))[1] <= now
               and now - self._pr_read.get(t.id, float("-inf")) >= OPEN_EVERY]
        due.sort(key=lambda t: self._pr_read.get(t.id, float("-inf")))   # never read first, then oldest read
        out: list[tuple[str, str]] = []
        for task in due[:PR_BATCH]:
            repo, number = parse_pr_url(task.pr_url)
            try:
                state = read(repo, number)
            except GitHubError as exc:
                if exc.retry_at or exc.status == 429:
                    self._pr_paused_until = max(exc.retry_at, now + FAIL_PAUSE)
                    _log.warning("GitHub is rate-limiting; pull requests settle again after %s",
                                 time.strftime("%H:%M", time.localtime(self._pr_paused_until)))
                    out.append((task.id, "paused"))
                    break
                out.append((task.id, self._failed(task, now, f"{exc} (HTTP {exc.status})")))
                continue
            except Exception as exc:  # a network error: this task waits, the others go on
                out.append((task.id, self._failed(task, now, type(exc).__name__)))
                continue
            self._pr_read[task.id] = now
            self._pr_fail.pop(task.id, None)
            if state in ("merged", "closed"):
                self._settled(task, state)
            out.append((task.id, state if state in ("merged", "closed") else "open"))
        return out

    def _failed(self, task: Task, now: float, why: str) -> str:
        fails = self._pr_fail.get(task.id, (0, 0.0))[0] + 1
        pause = min(FAIL_PAUSE * 2 ** (fails - 1), FAIL_PAUSE_MAX)
        self._pr_fail[task.id] = (fails, now + pause)
        _log.warning("Could not read the pull request of task %s: %s; next try in %d s", task.id, why, pause)
        return "error"

    def _settled(self, task: Task, state: str) -> None:
        """Record "merged" or "closed" once; the task's log says what GitHub said."""
        runner = self.runner
        if not runner.store.settle_pull(task.id, state):
            return
        self._pr_read.pop(task.id, None)
        invalidate = getattr(runner.github, "invalidate_pulls", None)
        if callable(invalidate):
            invalidate(task.repo)
        word = "merged" if state == "merged" else "closed without merging"
        try:
            runner._log(task, f"== GitHub says the pull request {task.pr_url} was {word}.")
        except OSError as exc:  # silent: the record is saved; only the log line is missing
            _log.warning("Could not write the task log (%s)", type(exc).__name__)

    # ----------------------------------------------------------------- waits
    def check_waits(self, now: float) -> list[dict]:
        """One alert per queued map run that has waited over ``WAIT_ALERT`` on a left-open PR."""
        records = {t.id: t for t in self.runner.store.all()}
        sent, waiting = [], set()
        for task in records.values():
            if task.status != "queued" or not task.status_task_id or task.message != WAITING_PR:
                continue
            blocker = next((p for p in (records.get(r) for r in task.predecessor_runs)
                            if p and p.pr_url and not p.merged and not p.pr_closed and p.finished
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
