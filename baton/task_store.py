"""Task data model, queue ordering, and SQLite-backed TaskStore."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sqlite3
import threading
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
    # GN-226: set when the run ended because its agent hit its usage limit ("stopped by
    # quota", not a plain failure; status stays "failed"). {"agent", "line", "at" (when it
    # stopped), "resets_at" (or None), "source" ("cli" | "quotas" | ""), and later
    # "released" (unix time the hold ended), "released_by" ("time" | "quotas" | "owner"),
    # "retry" (the id of its one-click retry)}. While not released, the queue holds that
    # agent's queued tasks (`Runner.holds`).
    limit_stop: dict = field(default_factory=dict)
    # GN-228: the subagents its agent opened while it ran (`subagents.py`): {"opened",
    # "running", "peak", "models" (model -> how many opened), "notices" (Telegram notices
    # sent: 0, 1 or 2)}; {} when it opened none or its agent's output does not show them.
    subagents: dict = field(default_factory=dict)
    # GN-229: GitHub says its pull request was closed without merging. Like `merged`, it
    # no longer waits on the owner; set by `LeftOpenWatch.settle_pulls` or the task page.
    pr_closed: bool = False
    # TL-16: the id of the recurring template that queued it ("" for other tasks).
    recurring: str = ""
    # AO-03: what its agent reported with `baton say` while it ran (`outbox.py`): a list of
    # {"kind" ("progress" | "decision" | "milestone"), "text", "pct" (progress only, optional),
    # "at" (Baton's clock)}. Hostile input, already cleaned; never sent to Telegram.
    reports: list[dict] = field(default_factory=list)
    # AO-04: what its agent asked the owner with `baton ask` (`task_questions.py`): a list of
    # {"id", "text", "options", "default", "asked_at", "deadline", "state" ("pending" |
    # "answered" | "expired" | "ended"), "answer", "answered_at", "via" ("page" | "telegram")}.
    # Hostile input, already cleaned.
    questions: list[dict] = field(default_factory=list)
    # AO-02: the session id its agent's CLI printed (Claude Code, Codex), so a follow-up
    # can resume it (`agent_session.py`); "" = none. Only ever passed to that CLI.
    agent_session: str = ""
    # AO-02: the task whose session this run resumed ("" = it started from the whole prompt).
    resumed_from: str = ""
    # AO-07: "Plan first": stage one plans read-only, stage two runs once the owner approves.
    plan_first: bool = False
    # AO-07: {"state", "rounds": [{"text", "at", "note"}], "deadline", "decided_at", "via",
    # "outside"} (`task_plan.py`). The plans are the agent's words: hostile input, escaped.
    plan: dict = field(default_factory=dict)
    # AO-10: what its latest agent run was allowed: {"mode", "flags", "where", "guard",
    # "network"} (`run_trail.py`); what it did is in `journals/<id>.jsonl`.
    allowed: dict = field(default_factory=dict)
    # AO-15: the race it runs in, the same task given to two or three agents (`race.py`); "" =
    # none. Its PR is always left open: the owner picks one, and Baton closes the others.
    race_id: str = ""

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


def _json_dict(raw: str | None) -> dict:
    try:
        value = json.loads(raw) if raw else {}
    except ValueError:
        logging.getLogger(__name__).warning("A task's saved usage-limit stop is not valid JSON")
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(raw: str | None) -> list:
    try:
        value = json.loads(raw) if raw else []
    except ValueError:
        logging.getLogger(__name__).warning("A task's saved agent reports are not valid JSON")
        return []
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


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
        limit_stop=_json_dict(row["limit_stop"] if "limit_stop" in row.keys() else ""),
        subagents=_json_dict(row["subagents"] if "subagents" in row.keys() else ""),
        pr_closed=bool(row["pr_closed"]) if "pr_closed" in row.keys() else False,
        recurring=(row["recurring"] if "recurring" in row.keys() else "") or "",
        reports=_json_list(row["reports"] if "reports" in row.keys() else ""),
        questions=_json_list(row["questions"] if "questions" in row.keys() else ""),
        agent_session=(row["agent_session"] if "agent_session" in row.keys() else "") or "",
        resumed_from=(row["resumed_from"] if "resumed_from" in row.keys() else "") or "",
        plan_first=bool(row["plan_first"]) if "plan_first" in row.keys() else False,
        plan=_json_dict(row["plan"] if "plan" in row.keys() else ""),
        allowed=_json_dict(row["allowed"] if "allowed" in row.keys() else ""),
        race_id=(row["race_id"] or "") if "race_id" in row.keys() else "",
    )


_UPSERT_SQL = """INSERT INTO tasks(
    id, repo, title, details, agent, where_kind, created_at, status, branch, base,
    worktree, pr_url, issue_url, message, finished_at, open_pr, model, steps, effort,
    summary, issue_number, reviewer, review, reviewer_model, reviewer_effort, merged,
    priority, started_at, review_rating, diff_stat, artifacts, status_project_id, status_task_id, predecessor_runs, chat_thread_id, policy_key, queue_rank, start_from, fix_of, start_after, untrusted, limit_stop, subagents, pr_closed, recurring, reports, questions, agent_session, resumed_from, plan_first, plan, allowed, race_id
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
    untrusted = excluded.untrusted,
    limit_stop = excluded.limit_stop,
    subagents = excluded.subagents,
    pr_closed = excluded.pr_closed,
    recurring = excluded.recurring,
    reports = excluded.reports,
    questions = excluded.questions,
    agent_session = excluded.agent_session,
    resumed_from = excluded.resumed_from,
    plan_first = excluded.plan_first,
    plan = excluded.plan,
    allowed = excluded.allowed,
    race_id = excluded.race_id"""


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

    def project_overview(self) -> list[Task]:
        """Active tasks, latest delivery and latest actionable outcome per repository."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            conn.create_function("fold_repo", 1, str.casefold, deterministic=True)
            rows = conn.execute("""
                WITH recent AS (
                    SELECT rowid AS rid,
                           ROW_NUMBER() OVER (
                               PARTITION BY fold_repo(repo), status IN ('done','failed')
                               ORDER BY created_at DESC, rowid
                           ) AS position
                    FROM tasks
                    WHERE status IN ('done','failed','no-changes','cancelled')
                       OR (status = 'sent' AND summary != '')
                )
                SELECT * FROM tasks WHERE rowid IN (
                    SELECT rid FROM recent WHERE position = 1
                    UNION ALL SELECT rowid FROM tasks WHERE status IN ('queued','running')
                ) ORDER BY created_at DESC, rowid
            """).fetchall()
        return [_task_from_row(row) for row in rows]

    def attempt_decisions(self, task):
        """Only expose the linked attempt's approval presence and recorded resolution."""
        with db_connect(self.dir) as conn:
            row = conn.execute("""
                SELECT approval_json IS NOT NULL AS approval,
                       CASE WHEN json_valid(owner_settlement_json)
                            THEN json_extract(owner_settlement_json, '$.outcome') END AS outcome,
                       CASE WHEN json_valid(owner_settlement_json)
                            THEN json_extract(owner_settlement_json, '$.at') END AS resolved
                FROM host_attempts WHERE policy_key = ? AND queue_task_id = ?
            """, (task.policy_key, task.id)).fetchone()
        return dict(row) if row else None

    def inspection_rows(self, since, now):
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            if not conn.in_transaction:
                conn.execute("BEGIN")
            completed = conn.execute("""
                SELECT started_at, finished_at, status FROM tasks
                WHERE where_kind='local' AND status IN ('done','failed','no-changes')
                AND finished_at BETWEEN ? AND ?
            """, (since, now)).fetchall()
            active = conn.execute("""
                SELECT * FROM tasks WHERE where_kind='local' AND status='running'
                ORDER BY started_at, id
            """)
            return completed, [_task_from_row(r) for r in active]

    def evidence_history(self):
        from .evidence import history

        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            return history(conn)

    def delivery_history(self, flaky_ids=()):
        """AO-06: what became of each finished local task's work (`delivery.history`)."""
        from .delivery import history

        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            return history(conn, flaky_ids)

    def search_titles(self, query: str):
        """Return navigation metadata only, never prompts or conversation bodies."""
        words = query.casefold().split()
        if not words:
            return []
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)

            def matches(*fields):
                text = " ".join(fields).casefold()
                return all(word in text for word in words)

            conn.create_function("matches", 5, matches)
            rows = conn.execute("""
                SELECT id, title, repo, agent FROM tasks
                WHERE matches(id, title, repo, agent, coalesce(status_task_id, ''))
                ORDER BY id = ? DESC, status_task_id = ? COLLATE NOCASE DESC, created_at DESC LIMIT 8
            """, (query, query)).fetchall()
        return [dict(row) for row in rows]

    def history_page(self, **filters):
        from .task_history import read_page

        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            if not conn.in_transaction:
                conn.execute("BEGIN")
            return read_page(conn, **filters)

    def all(self) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
        return [_task_from_row(r) for r in rows]

    def for_repo(self, repo: str, *, limit: int | None = None) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            sql = "SELECT * FROM tasks WHERE repo = ? COLLATE NOCASE ORDER BY created_at DESC"
            args: tuple = (repo,)
            if limit is not None:
                sql += " LIMIT ?"
                args = (repo, int(limit))
            rows = conn.execute(sql, args).fetchall()
        return [_task_from_row(r) for r in rows]

    def ended_in(self, repo: str, since: float) -> list[Task]:
        """HX-122: the tasks of this computer that ended in a repository, the first one first. Not the ones he cancelled, nor those that
        stopped at the limit of their agent: they go on when it is over."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks WHERE repo = ? COLLATE NOCASE AND where_kind = 'local' AND status IN ('done', 'no-changes', 'failed') "
                                "AND finished_at >= ? ORDER BY finished_at", (repo, since)).fetchall()
        return [task for task in map(_task_from_row, rows) if not task.limit_stop]

    def for_project(self, pid: str, *, task_id: str = "") -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            if task_id:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE status_project_id = ? AND status_task_id = ? "
                    "ORDER BY created_at DESC",
                    (pid, task_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE status_project_id = ? ORDER BY created_at DESC",
                    (pid,),
                ).fetchall()
        return [_task_from_row(r) for r in rows]

    def active_local(self) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT * FROM tasks WHERE where_kind = 'local' AND status IN ('queued', 'running') "
                "ORDER BY created_at DESC"
            ).fetchall()
        return [_task_from_row(r) for r in rows]

    def recent(self, limit: int = 100) -> list[Task]:
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [_task_from_row(r) for r in rows]

    def ended_since(self, at: float, limit: int = 100) -> list[Task]:
        """The ones that ended well or failed since then, the last first (HX-127)."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status IN ('done', 'failed') AND finished_at >= ? ORDER BY finished_at DESC LIMIT ?", (at, int(limit))
            ).fetchall()
        return [_task_from_row(r) for r in rows]

    def api_overview(self, finished_limit: int = 10) -> list[Task]:
        """Active tasks plus the latest N finished tasks (for GET /api/tasks)."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("""
                SELECT * FROM tasks WHERE status IN ('queued', 'running', 'sent')
                UNION
                SELECT * FROM (
                    SELECT * FROM tasks
                    WHERE status IN ('done', 'no-changes', 'failed', 'cancelled')
                       OR (status = 'sent' AND summary != '')
                    ORDER BY COALESCE(finished_at, created_at) DESC
                    LIMIT ?
                )
                ORDER BY created_at DESC
            """, (int(finished_limit),)).fetchall()
        return [_task_from_row(r) for r in rows]

    def limit_stops(self) -> list[Task]:
        """GN-226: runs stopped by a usage limit (the queue holds are read from them)."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks WHERE limit_stop != '' AND status = 'failed'").fetchall()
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
        pull requests still open (not merged, not closed: GN-229), owner checkpoints and
        running tasks with a question open (AO-04) or a plan to approve (AO-07).
        `task_card.needs_owner` has the last word."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT id, repo, title, agent, where_kind, status, pr_url, merged, message, created_at, finished_at, questions, plan "
                "FROM tasks WHERE (status = 'done' AND pr_url != '' AND merged = 0 AND pr_closed = 0) "
                "OR (status = 'queued' AND message LIKE 'Waiting at an owner checkpoint%') "
                # json.dumps writes `"state": "pending"`; a quote inside a text comes escaped.
                "OR (status = 'running' AND questions LIKE '%\"state\": \"pending\"%') "
                "OR (status = 'running' AND plan LIKE '%\"state\": \"waiting\"%') "
                "ORDER BY created_at DESC").fetchall()
        return [
            Task(
                id=r["id"],
                repo=r["repo"] or "",
                title=r["title"] or "",
                details="",
                agent=r["agent"] or "",
                where=r["where_kind"] or "",
                created_at=r["created_at"] or 0.0,
                status=r["status"] or "queued",
                pr_url=r["pr_url"] or "",
                message=r["message"] or "",
                finished_at=r["finished_at"],
                merged=bool(r["merged"]),
                questions=_json_list(r["questions"]),
                plan=_json_dict(r["plan"]),
            )
            for r in rows
        ]

    def unsettled_pulls(self) -> list[Task]:
        """GN-229: finished tasks whose pull request may still be open, oldest finished first.

        Light records (id, repo, status, where, pr_url, created_at, finished_at) for
        `LeftOpenWatch.settle_pulls`; a merged or closed pull request is not among them."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute(
                "SELECT id, repo, status, where_kind, pr_url, created_at, finished_at FROM tasks "
                "WHERE status = 'done' AND pr_url != '' AND merged = 0 AND pr_closed = 0 "
                "ORDER BY COALESCE(finished_at, created_at), id").fetchall()
        return [Task(id=r["id"], repo=r["repo"] or "", title="", details="", agent="", where=r["where_kind"] or "",
                     created_at=r["created_at"] or 0.0, status=r["status"], pr_url=r["pr_url"] or "",
                     finished_at=r["finished_at"]) for r in rows]

    def settle_pull(self, task_id: str, state: str) -> bool:
        """GN-229: record what GitHub said of a task's pull request: "merged", "closed" or
        "open" (reopened: clears a recorded close). Touches only those two columns, so a
        save elsewhere in between is not undone. True when the record changed."""
        sql = {"merged": "UPDATE tasks SET merged = 1, pr_closed = 0 WHERE id = ? AND merged = 0",
               "closed": "UPDATE tasks SET pr_closed = 1 WHERE id = ? AND merged = 0 AND pr_closed = 0",
               "open": "UPDATE tasks SET pr_closed = 0 WHERE id = ? AND merged = 0 AND pr_closed = 1"}[state]
        with self.lock, db_connect(self.dir) as conn:
            return conn.execute(sql, (task_id,)).rowcount > 0

    def for_thread(self, thread_id: str) -> list[Task]:
        """The workers a chat conversation launched (CH-07), oldest first."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks WHERE chat_thread_id = ? ORDER BY created_at ASC",
                                (thread_id,)).fetchall()
        return [_task_from_row(r) for r in rows]

    def chats_with_work(self) -> list[str]:
        """HX-104: the conversations with a task of theirs in line or at work."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            return [r[0] for r in conn.execute("SELECT DISTINCT chat_thread_id FROM tasks WHERE chat_thread_id != '' AND status IN ('queued', 'running')")]

    def for_race(self, race_id: str) -> list[Task]:
        """AO-15: the runs of a race, oldest first."""
        with db_connect(self.dir) as conn:
            self._maybe_migrate(conn)
            rows = conn.execute("SELECT * FROM tasks WHERE race_id = ? AND race_id != '' ORDER BY created_at ASC, id ASC",
                                (race_id,)).fetchall()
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
            json.dumps(task.limit_stop) if task.limit_stop else "",
            json.dumps(task.subagents) if task.subagents else "",
            1 if task.pr_closed else 0,
            task.recurring,
            json.dumps(task.reports) if task.reports else "",
            json.dumps(task.questions) if task.questions else "",
            task.agent_session,
            task.resumed_from,
            1 if task.plan_first else 0,
            json.dumps(task.plan) if task.plan else "",
            json.dumps(task.allowed) if task.allowed else "",
            task.race_id,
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
            return (self.logs / f"{task_id}.log").read_text(encoding="utf-8", errors="replace")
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
        if lines <= 0:
            return ""
        path = self.logs / f"{task_id}.log"
        try:
            with path.open("rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                if size == 0:
                    return ""
                chunk_size = 65536
                pos = size
                chunks: list[bytes] = []
                nl_count = 0
                while pos > 0 and nl_count <= lines:
                    read_len = min(chunk_size, pos)
                    pos -= read_len
                    f.seek(pos)
                    data = f.read(read_len)
                    chunks.append(data)
                    nl_count += data.count(b"\n")
                raw = b"".join(reversed(chunks)).decode("utf-8", errors="replace")
        except OSError:
            return ""
        return "\n".join(raw.splitlines()[-lines:])
