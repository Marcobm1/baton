"""Task data model, queue ordering, and SQLite-backed TaskStore."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sqlite3
import threading
from collections import namedtuple
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .db import connect as db_connect, db_path, migrate_legacy_tasks
from .ranking import Ranking


class LeftOpen(Exception):
    """The pull request stays open for the owner; the message says why."""


class ChecksFailed(LeftOpen):
    """GN-176: the PR stays open because its checks failed on GitHub at `sha`."""

    def __init__(self, message: str, *, sha: str, names: list[str]):
        super().__init__(message)
        self.sha = sha
        self.names = names


class Cancelled(Exception):
    """Raised inside a task's thread when the owner cancelled it."""


class UpdateInProgress(Exception):
    """Task admission is closed until the self-update finishes."""


def pr_number(url: str) -> int:
    return int(url.rstrip("/").rsplit("/", 1)[1])


def is_task_branch(name: str) -> bool:
    """A branch Baton made for a task (`baton/<task id>`): the only kind a follow-up
    may start from (GN-86), so no other ref or option ever reaches `git fetch`."""
    return bool(re.fullmatch(r"baton/[\w-]+(\.[\w-]+)*", name))


# GN-162: one path component of a pull request's head branch: letters, digits and
# `_ @ + - .`, never starting with `.` or `-` (so it cannot read as a git option).
_BRANCH_PART = r"[\w@+][\w.@+-]*"


def is_pr_branch(name: str) -> bool:
    """A branch a task may start from (GN-162): a task branch, or the head branch of an
    open pull request in the same repository, such as `dependabot/pip/httpx-0.28.1`.
    Only plain names: no `..`, `:`, `@{`, spaces or `refs/`, nothing ending in `.lock`
    or `.`, so the name is safe inside the `git fetch` refspec. Baton never deletes
    such a branch: only `baton/` ones (review_merge)."""
    if is_task_branch(name):
        return True
    return (len(name) <= 200 and ".." not in name and not name.endswith((".lock", "."))
            and not name.startswith("refs/") and name != "HEAD"
            and bool(re.fullmatch(rf"{_BRANCH_PART}(/{_BRANCH_PART})*", name, flags=re.ASCII)))


# A managed repository task that follows other tasks starts from their commits,
# kept in `start_from` as "commit:<sha>[,<sha>…]" (HU-05 pilot; the runner checks them).
PREREQUISITE_PREFIX = "commit:"


# GN-153: what a task that was running when Baton stopped (a restart, an update,
# the PC sleeping) ends with. Pages show it as "Interrupted" (task_card), so keep
# the wording: task_card, stored_text and workflow_bridge match it.
INTERRUPTED_MESSAGE = "Baton stopped while this task was running."
# A follow-up that continues such a task starts from its branch and the files its
# run left: `start_from` = "interrupted:<task id>" (the runner checks it).
INTERRUPTED_PREFIX = "interrupted:"


def prerequisite_start(commits: list[str]) -> str:
    return PREREQUISITE_PREFIX + ",".join(commits) if commits else ""


@dataclass
class Task:
    id: str
    repo: str
    title: str
    details: str
    agent: str
    where: str                      # "local" | "cloud"
    created_at: float
    status: str = "queued"          # queued | running | done | no-changes | failed | cancelled
    branch: str = ""
    base: str = ""
    worktree: str = ""
    pr_url: str = ""
    issue_url: str = ""
    message: str = ""
    finished_at: float | None = None
    open_pr: bool = True            # always True for new tasks; False only in old records
    model: str = ""
    steps: list[str] = field(default_factory=list)
    effort: str = ""
    summary: str = ""
    issue_number: int | None = None
    reviewer: str = ""              # agent that reviewed the work before merging
    review: str = ""                # its report
    reviewer_model: str = ""        # model the reviewer ran ("" = the CLI's default)
    reviewer_effort: str = ""       # its reasoning effort, if any
    merged: bool = False
    priority: str = "normal"        # high | normal | low: order in the queue
    started_at: float | None = None  # when it left the queue
    review_rating: dict | None = None
    diff_stat: dict | None = None
    artifacts: list[dict] = field(default_factory=list)

    status_project_id: str = ""
    status_task_id: str = ""
    predecessor_runs: list[str] = field(default_factory=list)
    # The chat conversation that launched it as a worker (CH-07); "" for other tasks.
    chat_thread_id: str = ""
    # Durable AttemptKey link when submitted through the policy execution bridge (HU-01).
    policy_key: str = ""
    queue_rank: int | None = None
    # GN-86: a follow-up of a task whose PR was still open starts from that PR's
    # branch (a `baton/...` name) instead of `origin/<base>`; "" = start from the base.
    start_from: str = ""
    # GN-176: the task whose failed CI this automatic fix round follows up ("" for
    # other tasks). A task with it never gets a fix round of its own.
    fix_of: str = ""
    # GN-161: a queued task that must not start before this unix time ("Run again at
    # reset"). None = start as soon as a slot is free. It never blocks other tasks.
    start_after: float | None = None
    # GN-202: the task came from outside (a GitHub issue in the task inbox). Its PR is
    # always left open for the owner: never merged by Baton, whatever BATON_AUTO_MERGE says.
    untrusted: bool = False

    @property
    def finished(self) -> bool:
        return self.status in ("done", "no-changes", "failed", "cancelled") or (
            self.status == "sent" and bool(self.summary))


# Manual ranks sort before unranked arrivals within a priority. Creation time
# and id keep untouched queues deterministic, including records from older databases.
PRIORITIES = ("high", "normal", "low")


def queue_key(task: Task) -> tuple:
    rank = PRIORITIES.index(task.priority) if task.priority in PRIORITIES else 1
    return (rank, task.queue_rank if task.queue_rank is not None else float("inf"), task.created_at, task.id)


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:30] or "task"


def new_id(title: str) -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + _slug(title)


def _task_from_row(row: sqlite3.Row) -> Task:
    try:
        steps = json.loads(row["steps"]) if row["steps"] else []
    except ValueError:
        steps = []
    try:
        rating = json.loads(row["review_rating"]) if row["review_rating"] else None
    except ValueError:
        rating = None
    raw_diff = row["diff_stat"] if "diff_stat" in row.keys() else None
    try:
        diff_stat = json.loads(raw_diff) if raw_diff else None
    except ValueError:
        diff_stat = None
    raw_art = row["artifacts"] if "artifacts" in row.keys() else None
    try:
        artifacts = json.loads(raw_art) if raw_art else []
    except ValueError:
        artifacts = []
    return Task(
        id=row["id"],
        repo=row["repo"],
        title=row["title"],
        details=row["details"],
        agent=row["agent"],
        where=row["where_kind"],
        created_at=row["created_at"],
        status=row["status"],
        branch=row["branch"],
        base=row["base"],
        worktree=row["worktree"],
        pr_url=row["pr_url"],
        issue_url=row["issue_url"],
        message=row["message"],
        finished_at=row["finished_at"],
        open_pr=bool(row["open_pr"]),
        model=row["model"],
        steps=steps if isinstance(steps, list) else [],
        effort=row["effort"],
        summary=row["summary"],
        issue_number=row["issue_number"],
        reviewer=row["reviewer"],
        review=row["review"],
        reviewer_model=row["reviewer_model"],
        reviewer_effort=row["reviewer_effort"],
        merged=bool(row["merged"]),
        priority=row["priority"],
        queue_rank=row["queue_rank"],
        started_at=row["started_at"],
        review_rating=rating if isinstance(rating, dict) else None,
        diff_stat=diff_stat if isinstance(diff_stat, dict) else None,
        status_project_id=row["status_project_id"] or "",
        status_task_id=row["status_task_id"] or "",
        predecessor_runs=json.loads(row["predecessor_runs"] or "[]"),
        artifacts=artifacts if isinstance(artifacts, list) else [],
        chat_thread_id=(row["chat_thread_id"] if "chat_thread_id" in row.keys() else "") or "",
        policy_key=(row["policy_key"] if "policy_key" in row.keys() else "") or "",
        start_from=(row["start_from"] if "start_from" in row.keys() else "") or "",
        fix_of=(row["fix_of"] if "fix_of" in row.keys() else "") or "",
        start_after=row["start_after"] if "start_after" in row.keys() else None,
        untrusted=bool(row["untrusted"]) if "untrusted" in row.keys() else False,
    )


_UPSERT_SQL = """INSERT INTO tasks(
    id, repo, title, details, agent, where_kind, created_at, status, branch, base,
    worktree, pr_url, issue_url, message, finished_at, open_pr, model, steps, effort,
    summary, issue_number, reviewer, review, reviewer_model, reviewer_effort, merged,
    priority, started_at, review_rating, diff_stat, artifacts, status_project_id, status_task_id, predecessor_runs, chat_thread_id, policy_key, queue_rank, start_from, fix_of, start_after, untrusted
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET
    repo = excluded.repo,
    title = excluded.title,
    details = excluded.details,
    agent = excluded.agent,
    where_kind = excluded.where_kind,
    created_at = excluded.created_at,
    status = excluded.status,
    branch = excluded.branch,
    base = excluded.base,
    worktree = excluded.worktree,
    pr_url = excluded.pr_url,
    issue_url = excluded.issue_url,
    message = excluded.message,
    finished_at = excluded.finished_at,
    open_pr = excluded.open_pr,
    model = excluded.model,
    steps = excluded.steps,
    effort = excluded.effort,
    summary = excluded.summary,
    issue_number = excluded.issue_number,
    reviewer = excluded.reviewer,
    review = excluded.review,
    reviewer_model = excluded.reviewer_model,
    reviewer_effort = excluded.reviewer_effort,
    merged = excluded.merged,
    priority = excluded.priority,
    started_at = excluded.started_at,
    review_rating = excluded.review_rating,
    diff_stat = excluded.diff_stat,
    artifacts = excluded.artifacts,
    status_project_id = excluded.status_project_id,
    status_task_id = excluded.status_task_id,
    predecessor_runs = excluded.predecessor_runs,
    chat_thread_id = excluded.chat_thread_id,
    policy_key = excluded.policy_key,
    queue_rank = excluded.queue_rank,
    start_from = excluded.start_from,
    fix_of = excluded.fix_of,
    start_after = excluded.start_after,
    untrusted = excluded.untrusted"""


# Lightweight records for filters. Never pass these to save() or to the runner.
_HistoryRow = namedtuple("_HistoryRow", "id repo agent where status pr_url merged")
_SearchRow = namedtuple("_SearchRow", _HistoryRow._fields + ("title", "branch", "summary"))
_MapLink = namedtuple("_MapLink", "status_project_id status_task_id")


# Keep this predicate in sync with Task.finished and the partial index in db.py.
_FINISHED = "status IN ('done','no-changes','failed','cancelled') OR (status='sent' AND summary!='')"


def _fetch_ids(conn, ids):
    """Batch reads within one snapshot, including on SQLite builds with a 999-variable cap."""
    ids = list(dict.fromkeys(ids))
    rows = {}
    for start in range(0, len(ids), 900):
        chunk = ids[start:start+900]
        placeholders = ",".join("?" for _ in chunk)
        for row in conn.execute(f"SELECT * FROM tasks WHERE id IN ({placeholders})", chunk):
            rows[row["id"]] = _task_from_row(row)
    return rows


class TaskStore:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.db_path = db_path(self.dir)
        self.file = self.dir / "tasks.json"  # legacy path (migrated automatically if present)
        self.ranking = Ranking(self.dir)
        self.logs = self.dir / "tasks"
        self.lock = threading.Lock()
        self._legacy_migrated = False

    def _maybe_migrate(self, conn: sqlite3.Connection) -> None:
        if not self._legacy_migrated and self.file.is_file():
            migrate_legacy_tasks(self.dir, conn)
            self._legacy_migrated = True

    @contextmanager
    def _snapshot(self):
        # SQLite does not start a read transaction for a SELECT by default.
        # Hold one across related queries, never across network or agent calls.
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            if not conn.in_transaction:
                conn.execute("BEGIN")
            yield conn

    def active(self, *, parents=False):
        with self._snapshot() as conn:
            tasks = [_task_from_row(r) for r in conn.execute(
                "SELECT * FROM tasks WHERE status IN ('queued','running') ORDER BY created_at DESC")]
            if parents:
                seen = {t.id for t in tasks}
                ids = {p for t in tasks if t.status == "queued" for p in t.predecessor_runs} - seen
                tasks.extend(_fetch_ids(conn, ids).values())
            return tasks

    def overview(self, limit, *, decisions=False):
        """Active tasks and bounded results. Inbox also needs older failures and PRs."""
        with self._snapshot() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE status IN ('queued','running')")]
            order = "COALESCE(NULLIF(finished_at,0),created_at) DESC, created_at DESC"
            if decisions:
                ids.extend(r[0] for r in conn.execute("SELECT id FROM tasks WHERE status='failed'"))
                # Explicit partial indexes avoid a scan of all completed runs on an unanalyzed database.
                ids.extend(r[0] for r in conn.execute(
                    "SELECT id FROM tasks INDEXED BY idx_tasks_pr WHERE status='done' AND pr_url!=''"))
                condition = " AND finished_at IS NOT NULL AND finished_at != 0"
            else:
                ids.extend(r[0] for r in conn.execute("SELECT id FROM tasks WHERE status='sent' AND summary=''"))
                condition = ""
            if limit:
                ids.extend(r[0] for r in conn.execute(
                    f"SELECT id FROM tasks INDEXED BY idx_tasks_finished WHERE ({_FINISHED}){condition} "
                    f"ORDER BY {order} LIMIT ?", (limit,)))
            return sorted(_fetch_ids(conn, ids).values(), key=lambda t: t.created_at, reverse=True)

    def recovery_candidates(self):
        """Restart examines interrupted runs and outstanding ranking backfill only."""
        with self._snapshot() as conn:
            rows = conn.execute("""
                SELECT * FROM tasks t WHERE status='running' OR
                    ((status IN ('done','no-changes','failed','cancelled')
                      OR (status='sent' AND where_kind='cloud' AND summary!=''))
                     AND NOT EXISTS (SELECT 1 FROM task_jobs j WHERE j.task_id=t.id))
                ORDER BY created_at DESC""")
            return [_task_from_row(row) for row in rows]

    def for_repo(self, repo):
        with self._snapshot() as conn:
            # Preserve Unicode case folding rather than SQLite's ASCII-only NOCASE.
            key = repo.casefold()
            names = [name for name, in conn.execute("SELECT DISTINCT repo FROM tasks") if name.casefold() == key]
            if not names:
                return []
            marks = ",".join("?" for _ in names)
            return [_task_from_row(row) for row in conn.execute(
                f"SELECT * FROM tasks WHERE repo IN ({marks}) ORDER BY created_at DESC", names)]

    def form_history(self, allowed):
        """Only the newest run, newest local choice and newest allowed repository matter."""
        with self._snapshot() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM tasks ORDER BY created_at DESC, rowid LIMIT 1")]
            ids.extend(r[0] for r in conn.execute(
                "SELECT id FROM tasks WHERE where_kind='local' AND agent!='' ORDER BY created_at DESC, rowid LIMIT 1"))
            if allowed:
                for row in conn.execute("SELECT id,repo FROM tasks ORDER BY created_at DESC, rowid"):
                    if row["repo"] in allowed:
                        ids.append(row["id"])
                        break
            runs = _fetch_ids(conn, ids)
            return [runs[i] for i in dict.fromkeys(ids)]

    def recent_for_repo(self, repo):
        from .task_defaults import recent_for_repo
        with self._snapshot() as conn:
            rows = conn.execute("SELECT * FROM tasks WHERE repo=? AND where_kind='local' ORDER BY created_at DESC",
                                (repo,))
            return recent_for_repo((_task_from_row(r) for r in rows), repo, ordered=True)

    def command_rows(self):
        with self._snapshot() as conn:
            return [[title, f"/tasks/{tid}"] for tid, title in conn.execute(
                "SELECT id,title FROM tasks ORDER BY created_at DESC")]

    def listing(self, query, repo, agent, pr_on, status, page_number, board):
        """One consistent history, including filter counts, active queue and page contents."""
        from . import ranking_view, task_filter

        with self._snapshot() as conn:
            active = [_task_from_row(r) for r in conn.execute(
                "SELECT * FROM tasks WHERE status IN ('queued','running') ORDER BY created_at DESC")]
            fields = "id, repo, agent, where_kind, status, pr_url, merged"
            if query:
                fields += f", title, branch, substr(summary,1,{task_filter.SUMMARY_CHARS})"
            kind = _SearchRow if query else _HistoryRow
            history = [kind(*r) for r in conn.execute(
                f"SELECT {fields} FROM tasks WHERE status NOT IN ('running','queued') "
                "ORDER BY created_at DESC, rowid")]
            repos = task_filter.tally(history, lambda x: x.repo)
            agents = task_filter.tally(history, task_filter.agent_key)
            repo = repo if repo in repos else ""
            agent = agent if agent in agents else ""
            # Query is common to every facet. Case-fold the summary only once per row.
            matches = history
            if query:
                matches = [t for t in history if task_filter.matches_query(t, query)]
            tests = task_filter.predicates(repo=repo, agent=agent, pr=pr_on, status=status)
            facets = task_filter.facets(matches, tests)
            chosen = task_filter.apply(matches, tests)
            page = ranking_view.paginate(chosen, page_number, ranking_view.PER_PAGE_TASKS)
            rows = _fetch_ids(conn, (t.id for t in page["items"]))
            page["items"] = [rows[t.id] for t in page["items"]]
            links = []
            if board and not (agent or pr_on or status != "all"):
                links = [_MapLink(*r) for r in conn.execute(
                    "SELECT DISTINCT status_project_id,status_task_id FROM tasks WHERE status_project_id!=''")]
        return active, history, repos, agents, repo, agent, facets, page, links

    def project_cards(self):
        """Keep all active tasks plus the last result and last decision candidate per repo."""
        with self._snapshot() as conn:
            results, decisions, ids = set(), set(), []
            for tid, repo, state in conn.execute("SELECT id,repo,status FROM tasks ORDER BY created_at DESC, rowid"):
                key = repo.casefold()
                if state in ("queued", "running"):
                    ids.append(tid)
                elif state in ("done", "failed", "cancelled", "no-changes", "sent"):
                    if key not in results or (state in ("done", "failed") and key not in decisions):
                        ids.append(tid)
                    if state != "sent":
                        results.add(key)
                    if state in ("done", "failed"):
                        decisions.add(key)
            rows = _fetch_ids(conn, ids)
            return [rows[tid] for tid in ids]

    def map_runs(self, pid, item=None):
        with self._snapshot() as conn:
            sql = "SELECT * FROM tasks WHERE status_project_id=?"
            if pid:
                sql += " AND status_project_id!=''"
            params = [pid]
            if item is not None:
                sql += " AND status_task_id=?"
                params.append(item)
            return [_task_from_row(r) for r in conn.execute(sql + " ORDER BY created_at DESC", params)]

    def all(self) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
        return [_task_from_row(r) for r in rows]

    def get(self, task_id: str) -> Task | None:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _task_from_row(row) if row else None

    def active_for_repo(self, repo: str) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT * FROM tasks WHERE repo = ? COLLATE NOCASE "
                "AND status IN ('queued', 'running') ORDER BY created_at DESC", (repo,)
            ).fetchall()
        return sorted((_task_from_row(r) for r in rows), key=lambda t: (t.status == "queued", queue_key(t)))

    @staticmethod
    def latest_map_runs(history: list[Task], pid: str) -> dict[str, str]:
        latest = {}
        for task in history:  # all() returns newest first
            if task.status_project_id == pid:
                latest.setdefault(task.status_task_id, task.id)
        return latest

    def map_activity(self, pid: str, repo: str) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status IN ('queued', 'running') AND "
                "(status_project_id = ? OR (COALESCE(status_project_id, '') = '' AND repo = ? COLLATE NOCASE))",
                (pid, repo),
            ).fetchall()
        return [_task_from_row(row) for row in rows]

    def maybe_waiting_on_owner(self) -> list[Task]:
        """Tasks that may be waiting on the owner (GN-112), newest first.

        A cheap pre-filter for the "Needs you" badge drawn on every page: unmerged
        pull requests and owner checkpoints. `task_card.needs_owner` has the last word."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT * FROM tasks INDEXED BY idx_tasks_pr WHERE status='done' AND pr_url!='' AND merged=0 "
                "UNION ALL SELECT * FROM tasks WHERE status='queued' AND message LIKE 'Waiting at an owner checkpoint%' "
                "ORDER BY created_at DESC").fetchall()
        return [_task_from_row(r) for r in rows]

    def for_thread(self, thread_id: str) -> list[Task]:
        """The workers a chat conversation launched (CH-07), oldest first."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks WHERE chat_thread_id = ? ORDER BY created_at ASC",
                                (thread_id,)).fetchall()
        return [_task_from_row(r) for r in rows]

    def by_policy_key(self, policy_key: str) -> Task | None:
        """Return the queue task bound to a managed policy attempt key, if any."""
        if not policy_key:
            return None
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            row = conn.execute("SELECT * FROM tasks WHERE policy_key = ? LIMIT 1", (policy_key,)).fetchone()
        return _task_from_row(row) if row else None

    def save(self, task: Task) -> None:
        self.save_many([task])

    def clear_worktree(self, task: Task) -> None:
        """A separate maintenance process must not overwrite newer task fields."""
        if task.worktree:
            with self.lock, db_connect(self.dir) as conn:
                conn.execute("UPDATE tasks SET worktree = '' WHERE id = ? AND status = ? AND worktree = ?",
                             (task.id, task.status, task.worktree))

    def save_many(self, tasks: list[Task]) -> None:
        with self.lock, db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            for task in tasks:
                self.save_in_transaction(conn, task)

    def save_in_transaction(self, conn, task):
        params = (
            task.id, task.repo, task.title, task.details, task.agent, task.where,
            task.created_at, task.status, task.branch, task.base, task.worktree,
            task.pr_url, task.issue_url, task.message, task.finished_at,
            1 if task.open_pr else 0, task.model, json.dumps(task.steps), task.effort,
            task.summary, task.issue_number, task.reviewer, task.review,
            task.reviewer_model, task.reviewer_effort, 1 if task.merged else 0,
            task.priority, task.started_at,
            json.dumps(task.review_rating) if task.review_rating is not None else None,
            json.dumps(task.diff_stat) if task.diff_stat is not None else None,
            json.dumps(task.artifacts) if task.artifacts else None,
            task.status_project_id, task.status_task_id, json.dumps(task.predecessor_runs),
            task.chat_thread_id, task.policy_key, task.queue_rank, task.start_from, task.fix_of,
            task.start_after, 1 if task.untrusted else 0,
        )
        conn.execute(_UPSERT_SQL, params)
        try:
            conn.execute("SAVEPOINT record_task")
            self.ranking.record_task(task, conn=conn)
            conn.execute("RELEASE SAVEPOINT record_task")
        except sqlite3.Error as exc:
            conn.execute("ROLLBACK TO SAVEPOINT record_task")
            conn.execute("RELEASE SAVEPOINT record_task")
            logging.getLogger(__name__).warning("Could not index task %s: %s", task.id, exc)

    def record_task(self, task: Task):
        try:
            return self.ranking.record_task(task)
        except sqlite3.Error as exc:
            logging.getLogger(__name__).warning("Could not index task %s: %s", task.id, exc)
            return None

    def log_path(self, task_id: str) -> Path:
        self.logs.mkdir(parents=True, exist_ok=True)
        return self.logs / f"{task_id}.log"

    def read_log(self, task_id: str) -> str:
        try:
            return self.log_path(task_id).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def log_mtime(self, task_id: str) -> float | None:
        """When the task's log last grew (None without a log); cheaper than reading it."""
        stat = self.log_stat(task_id)
        return stat.st_mtime if stat else None

    def log_stat(self, task_id: str) -> os.stat_result | None:
        try:
            return (self.logs / f"{task_id}.log").stat()
        except OSError:
            return None

    def log_tail(self, task_id: str, lines: int = 200) -> str:
        return "\n".join(self.read_log(task_id).splitlines()[-lines:])
