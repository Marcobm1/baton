"""The work that came out of a conversation (HX-04).

A chat can end in a task, a worker, a Town Hall debate or an orchestrated objective, and each
of those lives in its own store. This only remembers which conversation each one came from:

- a task carries it itself (`Task.chat_thread_id`), like the workers of CH-07, and so do its
  follow-ups, retries and automatic fix rounds;
- a debate or an objective has a row in `chat_links`, because their records are not Huo's to
  extend. Deleting the conversation deletes its rows and nothing else.

Links never start work. A separate, explicit chat command can now start a debate (HX-143).
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from . import chat_workers, db
from .agents import repo_key
from .chat_history import ChatHistory, thread_task_draft
from .task_store import INTERRUPTED_PREFIX, Task, TaskStore

DEBATE, OBJECTIVE = "debate", "objective"
MAX_ITEMS = 60
GOAL_CHARS = 1500       # what a goal starts with; the form takes 2000
COPY_PLAN = "debate-copy"


def pending_copy(thread: dict | None) -> str:
    """A chat first saved for a debate still needs the copy chosen for its first message."""
    if not thread or thread.get("agent") == "local" or thread.get("session_id"):
        return ""
    folder = str(thread.get("folder_key") or "")
    if not folder or repo_key(folder) != folder:
        return ""
    messages = thread.get("messages") or []
    if not messages or messages[0].get("meta") != COPY_PLAN or messages[0].get("role") != "system":
        return ""
    return "" if any(m["role"] == "user" for m in messages) else messages[0]["content"]


def link(data_dir: Path, thread_id: str, kind: str, ref: str) -> bool:
    """Remember that `ref` came out of the conversation. False when there is no such chat."""
    if kind not in (DEBATE, OBJECTIVE) or not thread_id or not ref:
        return False
    try:
        with db.connect(data_dir) as conn:
            conn.execute("INSERT OR IGNORE INTO chat_links (kind, ref, thread_id, created_at) VALUES (?, ?, ?, ?)",
                         (kind, ref, thread_id, time.time()))
    except sqlite3.IntegrityError:      # the conversation was deleted while the form was open
        return False
    return True


def linked(data_dir: Path, thread_id: str) -> dict[str, list[str]]:
    with db.connect(data_dir) as conn:
        rows = conn.execute("SELECT kind, ref FROM chat_links WHERE thread_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                            (thread_id, MAX_ITEMS)).fetchall()
    out: dict[str, list[str]] = {DEBATE: [], OBJECTIVE: []}
    for row in rows:
        out[row["kind"]].append(row["ref"])
    return out


def origin(data_dir: Path, kind: str, ref: str) -> dict[str, Any] | None:
    """The conversation a debate or an objective came from: its id, agent and title."""
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT t.id, t.agent, t.title FROM chat_links l JOIN chat_threads t ON t.id = l.thread_id"
                           " WHERE l.kind = ? AND l.ref = ?", (kind, ref)).fetchone()
    return dict(row) if row else None


def adopt(history: ChatHistory, task: Task) -> None:
    """A task sent from the chat's form: its card in the conversation, like a worker's."""
    if task.chat_thread_id and not history.has_meta(task.chat_thread_id, chat_workers.launch_meta(task.id)):
        history.append_message(task.chat_thread_id, "system", task.title, meta=chat_workers.launch_meta(task.id))


def draft(thread: dict[str, Any], lang: str) -> dict[str, str]:
    """What the forms of a debate and of an objective start with. The owner edits it there."""
    base = thread_task_draft(thread, lang=lang)
    asked = [str(m.get("content") or "").strip() for m in thread.get("messages") or [] if m.get("role") == "user"]
    last = next((text for text in reversed(asked) if text), "")
    goal = base["title"] if not last or last.startswith(base["title"]) else f"{base['title']}\n\n{last}"
    return {"topic": f"{base['title']}\n\n{base['details']}", "goal": goal[:GOAL_CHARS],
            "folder": repo_key(str(thread.get("folder_key") or ""))}


def _task(task: Task, t: dict[str, str], before: dict[str, str]) -> dict[str, Any]:
    view = chat_workers.view(task, t)
    return {"kind": "task", "id": task.id, "title": task.title, "agent": task.agent, "who": view["who"],
            "status": task.status, "status_label": view["status_label"], "finished": task.finished,
            "url": view["url"], "pr_url": task.pr_url, "merged": task.merged, "at": task.created_at,
            "continues": before.get(task.id, "")}


def continues(tasks: list[Task]) -> dict[str, str]:
    """Which earlier task each one goes on from, among the tasks of the conversation."""
    ids = {task.id for task in tasks}
    out: dict[str, str] = {}
    for task in tasks:
        retry = str((task.limit_stop or {}).get("retry") or "") if isinstance(task.limit_stop, dict) else ""
        if retry in ids:
            out[retry] = task.id
        before = task.fix_of or task.resumed_from or ""
        if not before:          # "interrupted:<id>", or the branch of the run it was asked to go on from
            before = task.start_from.removeprefix(INTERRUPTED_PREFIX).removeprefix("baton/")
        if before in ids:
            out[task.id] = before
    return out


def of_thread(data_dir: Path, store: TaskStore, thread_id: str, t: dict[str, str], *,
              debates: Any = None, orchestration: Any = None) -> list[dict[str, Any]]:
    """Everything that came out of a conversation, newest first. Reads each store; writes none."""
    tasks = store.for_thread(thread_id)
    before = continues(tasks)
    items = [_task(task, t, before) for task in tasks]
    refs = linked(data_dir, thread_id)
    for ref in refs[DEBATE] if debates is not None else ():
        rec = debates.get(ref)
        if rec:
            items.append({"kind": DEBATE, "id": ref, "title": _line(rec.topic), "status": rec.status,
                          "status_label": t.get(f"th_st_{rec.status}", rec.status),
                          "finished": rec.status != "running", "url": f"/townhall/{ref}", "at": rec.started_at or 0.0})
    for brief in orchestration.briefs(refs[OBJECTIVE]) if orchestration is not None and refs[OBJECTIVE] else ():
        items.append({"kind": OBJECTIVE, "id": brief["id"], "title": _line(brief["goal"]), "status": brief["state"],
                      "status_label": t.get(f"or_st_{brief['state']}", brief["state"]),
                      "finished": brief["state"] in ("completed", "cancelled", "failed"),
                      "url": f"/townhall/orchestrations/{brief['id']}", "at": brief["created_at"]})
    return sorted(items, key=lambda item: item["at"], reverse=True)[:MAX_ITEMS]


def _line(text: Any) -> str:
    return next((line.strip() for line in str(text or "").splitlines() if line.strip()), "")[:200]

