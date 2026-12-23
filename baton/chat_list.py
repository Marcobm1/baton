"""HX-91: how he arranges the list of conversations: groups of his own, the order of what he pinned, and
which ones are done because their pull request ended.

- **A group** holds conversations of any project. It has no row of its own when it is empty: the last one that leaves takes it away.
- **The order by hand** is of what does not move by itself: the pinned ones, the groups and the projects. The rest
  goes by date, as its headings say.
- **Done** is out of the way and not lost: at the foot of the list, found by a search, back when anybody writes in it. The
  one that comes from a pull request (`ended`) happens once for each: if he goes on talking there, it stays.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import db
from .agents import repo_key

_log = logging.getLogger(__name__)

MAX_GROUPS = 40
MAX_NAME = 60
MAX_AT_ONCE = 200               # conversations in one change
ICONS = ("", "star", "bookmark", "rocket", "flask", "wrench", "code", "book", "chart", "globe", "shield", "heart")      # names of `icons.js`; "" is the usual one
PROJECTS = "chat_projects_order"
LOOKED = 60 * 86400             # a conversation nobody has touched for longer is not asked about
LIVE = 30                       # of those that are done, how many are looked at for one that works again
_PULL = re.compile(r"([\w.-]+/[\w.-]+)#(\d+) (open|draft|merged|closed)")
MOST_BRANCHES = 20              # asked to GitHub in one look


class ListError(Exception):
    """`key` names the message (`ls_err_<key>`)."""

    def __init__(self, key: str, status: int = 400):
        super().__init__(key)
        self.key, self.status = key, status


def _ids(value: Any) -> list[str]:
    if not isinstance(value, list) or not 0 < len(value) <= MAX_AT_ONCE or not all(isinstance(v, str) and 0 < len(v) <= 80 for v in value):
        raise ListError("asked")
    return list(dict.fromkeys(value))


# ------------------------------------------------------------------ groups

def groups(data_dir: Path) -> list[dict[str, Any]]:
    """Those with somebody in them, in his order; a new one goes first. `open`: how many of its conversations are neither archived nor done."""
    with db.connect(data_dir) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT g.id, g.name, g.icon, COALESCE(SUM(t.archived_at = 0 AND t.done_at = 0), 0) AS open FROM chat_groups g"
            " JOIN chat_threads t ON t.group_id = g.id GROUP BY g.id ORDER BY g.rank, g.created_at DESC")]


def _name(value: Any) -> str:
    name = " ".join(str(value or "").split())[:MAX_NAME] if isinstance(value, str) else ""
    if not name:
        raise ListError("name")
    return name


def _icon(value: Any) -> str:
    if value not in ICONS:
        raise ListError("asked")
    return value


def _empty(conn: Any) -> None:
    conn.execute("DELETE FROM chat_groups WHERE id NOT IN (SELECT group_id FROM chat_threads)")


def make(data_dir: Path, name: Any, threads: Any, icon: Any = "") -> str:
    """A group with these conversations, or the one there is with that name."""
    name, icon, ids = _name(name), _icon(icon), _ids(threads)
    with db.connect(data_dir) as conn:
        _empty(conn)
        found = {r["name"].casefold(): r["id"] for r in conn.execute("SELECT id, name FROM chat_groups")}
        group = found.get(name.casefold())
        if group is None:
            if len(found) >= MAX_GROUPS:
                raise ListError("many", 409)
            group = secrets.token_hex(6)
            conn.execute("INSERT INTO chat_groups (id, name, icon, created_at) VALUES (?, ?, ?, ?)", (group, name, icon, time.time()))
        if not _put(conn, group, ids):
            raise ListError("gone", 404)                 # and nothing of the above is kept
    return group


def _put(conn: Any, group: str, ids: list[str]) -> int:
    done = conn.execute(f"UPDATE chat_threads SET group_id = ? WHERE id IN ({','.join('?' * len(ids))})", (group, *ids)).rowcount
    _empty(conn)
    return done


def add(data_dir: Path, group: Any, threads: Any) -> None:
    """These conversations go in a group, or out of theirs with ""."""
    ids = _ids(threads)
    with db.connect(data_dir) as conn:
        if group and conn.execute("SELECT 1 FROM chat_groups WHERE id = ?", (str(group),)).fetchone() is None:
            raise ListError("gone", 404)
        _put(conn, str(group or ""), ids)


def change(data_dir: Path, group: Any, name: Any, icon: Any) -> None:
    name, icon = _name(name), _icon(icon)
    with db.connect(data_dir) as conn:
        if any(r["name"].casefold() == name.casefold() for r in conn.execute("SELECT name FROM chat_groups WHERE id != ?", (str(group),))):
            raise ListError("taken", 409)
        if not conn.execute("UPDATE chat_groups SET name = ?, icon = ? WHERE id = ?", (name, icon, str(group))).rowcount:
            raise ListError("gone", 404)


def undo(data_dir: Path, group: Any) -> None:
    """The group goes; its conversations stay where they were."""
    with db.connect(data_dir) as conn:
        conn.execute("UPDATE chat_threads SET group_id = '' WHERE group_id = ?", (str(group),))
        _empty(conn)


def along(data_dir: Path, new: str, source: str) -> None:
    """One that comes out of another (a fork, a handover) is in its group, and of the same helper (HX-108)."""
    with db.connect(data_dir) as conn:
        was = conn.execute("SELECT group_id, aide_id FROM chat_threads WHERE id = ?", (source,)).fetchone()
        if was:
            conn.execute("UPDATE chat_threads SET group_id = ?, aide_id = ? WHERE id = ?", (was["group_id"], was["aide_id"], new))


# ------------------------------------------------------------------ the order by hand

def order(data_dir: Path, kind: Any, ids: Any) -> None:
    ids = _ids(ids)
    if kind == "projects":
        kept = [k for k in projects(data_dir) if k not in ids]
        db.set_meta_value(data_dir, PROJECTS, json.dumps([*ids, *kept][:MAX_AT_ONCE]))
        return
    table = {"pinned": "chat_threads", "groups": "chat_groups"}.get(kind) if isinstance(kind, str) else None
    if table is None:
        raise ListError("asked")
    with db.connect(data_dir) as conn:
        conn.executemany(f"UPDATE {table} SET rank = ? WHERE id = ?", [(n, one) for n, one in enumerate(ids, 1)])


def used(data_dir: Path) -> list[dict[str, Any]]:
    """[{key, label, n}] of the projects that have conversations, the last one he touched first; the copies of one are it."""
    found: dict[str, dict[str, Any]] = {}
    with db.connect(data_dir) as conn:
        for row in conn.execute("SELECT folder_key, folder_label, COUNT(*) AS n, MAX(updated_at) AS last FROM chat_threads"
                                " WHERE archived_at = 0 GROUP BY folder_key ORDER BY last DESC"):
            key = repo_key(row["folder_key"])
            one = found.setdefault(key, {"key": key, "label": row["folder_label"] if key == row["folder_key"] else key, "n": 0})
            one["n"] += row["n"]
    return list(found.values())


def projects(data_dir: Path) -> list[str]:
    """The projects in the order he gave them; [] while he has given none."""
    try:
        found = json.loads(db.meta_value(data_dir, PROJECTS) or "[]")
    except ValueError:                       # silent: by date, as before he moved one
        return []
    return [k for k in found if isinstance(k, str)] if isinstance(found, list) else []


# ------------------------------------------------------------------ done, because its pull request ended

def waiting(data_dir: Path, now: float) -> list[dict[str, Any]]:
    """[{id, folder_key, branch, said, pull_ended}] of the conversations that could have a pull request: in the list, that changed
    something in a branch (`ended` says which of them it can end): the one the last turn that changed files left its work in, as his folder can be on another since."""
    with db.connect(data_dir) as conn:
        return [dict(r) for r in conn.execute(
            """SELECT t.id, t.folder_key, t.pull_ended, c.made AS branch,
                      COALESCE((SELECT MAX(m.created_at) FROM chat_messages m WHERE m.thread_id = t.id AND m.role = 'user'), 0) AS said
               FROM chat_threads t JOIN chat_turns c ON c.id = (
                   SELECT MAX(u.id) FROM chat_turns u WHERE u.thread_id = t.id AND u.made != '')
               WHERE t.archived_at = 0 AND t.done_at = 0 AND t.updated_at > ?
               ORDER BY t.updated_at DESC""", (now - LOOKED,))]


def last_said(data_dir: Path, thread_id: str) -> float:
    """When he last wrote in it."""
    with db.connect(data_dir) as conn:
        return float(conn.execute("SELECT COALESCE(MAX(created_at), 0) FROM chat_messages WHERE thread_id = ? AND role = 'user'", (thread_id,)).fetchone()[0])


def _at(text: Any) -> float:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:                       # silent: GitHub did not say when
        return 0.0


def which_ended(pulls: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The one that ended last among those of a branch; None while one is open."""
    if any(p["state"] == "open" for p in pulls):
        return None
    return max(pulls, key=lambda p: _at(p.get("ended")), default=None)


def which_shown(pulls: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The one the row of the conversation shows: the newest of those that are open, or the one that ended last."""
    return max((p for p in pulls if p["state"] == "open"), key=lambda p: p["number"], default=None) or which_ended(pulls)


def saw(data_dir: Path, thread_id: str, repo: str, number: int, state: str) -> bool:
    """Keep what is known of its pull request, for its row. True when it changed."""
    text = f"{repo}#{number} {state}"
    with db.connect(data_dir) as conn:
        return conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ? AND pull != ?", (text, thread_id, text)).rowcount > 0


def pull_of(text: str) -> dict[str, Any] | None:
    found = _PULL.fullmatch(text or "")
    return {"repo": found[1], "number": int(found[2]), "state": found[3]} if found else None


def ended(data_dir: Path, thread_id: str, repo: str, pull: dict[str, Any], said: float) -> bool:
    """Its pull request was merged or closed. Once for each: noted either way, and it is only done if he has not
    written since it ended."""
    mark = f"{repo}#{pull['number']}"
    over = _at(pull.get("ended"))
    done = said <= over if over else True
    with db.connect(data_dir) as conn:
        return bool(conn.execute(
            f"""UPDATE chat_threads SET pull_ended = ?{", done_at = ?, done_by = 'pull'" if done else ""}
                WHERE id = ? AND pull_ended != ? AND archived_at = 0 AND done_at = 0 AND pinned_at = 0 AND snoozed_until = 0 AND stays = 0""",
            (mark, *([time.time()] if done else []), thread_id, mark)).rowcount) and done
