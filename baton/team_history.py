"""The history of the team: its debates and its orchestrated objectives, searched together (TC-17).

Both live in stores that are not Huo's to extend, so this only reads them. What Huo keeps is which
task came out of which debate (`debate_tasks`, in its own database): the debate and the task may each
disappear, and the one that is left is shown without the other.

Text is looked for as in the chats (HX-36): any case, any accents, in the question, in the result and
in what each one said. An objective is searched by its goal.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from . import db
from .chat_history import MAX_TEXT_QUERY, MIN_TEXT_QUERY, around, text_pattern

PAGE = 20
MAX_PAGE = 500
MAX_SCAN = 500          # objectives read one by one for a search: each one replays its journal
KINDS = ("debate", "objective")
AGENTS = ("claude-code", "codex", "gemini", "opencode")
# What he asks for, and the states of each store behind it. Anything else counts as still open.
RESULTS = {"done": ("completed",), "cut": ("failed", "cancelled", "interrupted")}
OPEN = "open"


@dataclass(frozen=True)
class Filters:
    text: str = ""
    kind: str = ""
    project: str = ""
    agent: str = ""
    result: str = ""
    since: str = ""
    until: str = ""
    page: int = 1

    @classmethod
    def read(cls, q: Any) -> Filters:
        """From the address. A value it does not know is no filter: an old link still opens."""
        def one(key: str, allowed: tuple[str, ...]) -> str:
            value = q.get(key, "")
            return value if value in allowed else ""
        page = q.get("page", "1")
        page = int(page) if page.isascii() and page.isdecimal() and len(page) < 5 else 1
        text = " ".join(q.get("q", "").split())[:MAX_TEXT_QUERY]
        return cls(text=text if len(text) >= MIN_TEXT_QUERY else "", kind=one("kind", KINDS),
                   project=q.get("project", "")[:500], agent=one("agent", AGENTS), result=one("result", (*RESULTS, OPEN)),
                   since=_day(q.get("since", "")), until=_day(q.get("until", "")), page=min(max(page, 1), MAX_PAGE))

    @property
    def any(self) -> bool:
        return replace(self, page=1) != Filters()

    @property
    def chosen(self) -> int:
        """How many of the filters under the box are on (HX-133: a phone folds them and says how many)."""
        return sum(bool(one) for one in (self.kind, self.project, self.agent, self.result, self.since, self.until))

    def address(self, page: int) -> str:
        pairs = [("q", self.text), *((k, getattr(self, k)) for k in ("kind", "project", "agent", "result", "since", "until")),
                 ("page", page if page > 1 else "")]
        return "?" + urlencode([(k, v) for k, v in pairs if v])

    def span(self) -> tuple[float, float]:
        """The days chosen, whole and in the PC's own time."""
        start = datetime.fromisoformat(self.since).timestamp() if self.since else 0.0
        end = (datetime.fromisoformat(self.until) + timedelta(days=1)).timestamp() if self.until else float("inf")
        return start, end


def _day(text: str) -> str:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return ""
    return day.isoformat() if 1970 < day.year < 3000 else ""       # Windows' clock ends with the year 3000


def _list(raw: Any) -> list[Any]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def _agents(raw: Any) -> list[str]:
    seated = [str(p.get("provider") or "") for p in _list(raw) if isinstance(p, dict)]
    return [a for a in AGENTS if a in seated]


def _wanted(result: str, state: str) -> bool:
    if not result:
        return True
    closed = [s for states in RESULTS.values() for s in states]
    return state not in closed if result == OPEN else state in RESULTS[result]


def _found(pattern: Any, texts: list[str]) -> dict[str, Any] | None:
    """The words around the first match, or None."""
    for text in texts:
        hit = pattern.search(text or "")
        if hit:
            return around(text, hit.start(), hit.end())
    return None


def name_of(workspace: str, names: dict[str, str]) -> str:
    """How a debate's folder is called here. One that Huo no longer knows keeps its own name."""
    return names.get(workspace) or re.split(r"[\\/]", workspace.rstrip("\\/"))[-1] or workspace


def debates(path: Path, f: Filters, room: int, names: dict[str, str]) -> list[dict[str, Any]]:
    """The debates that pass, newest first, at most `room`. `names` are the known folders, by their path."""
    start, end = f.span()
    where, args = ["started_at >= ?"], [start]
    if f.until:
        where.append("started_at < ?")
        args.append(end)
    pattern = text_pattern(f.text) if f.text else None
    out: list[dict[str, Any]] = []
    with closing(sqlite3.connect(path, timeout=15)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(f"""SELECT id, topic, mode, status, workspace, participants_json, started_at, summary,
                                       conclusion, agreements_json, disagreements_json, action_items_json
                                FROM sessions WHERE {' AND '.join(where)} ORDER BY started_at DESC, id DESC""", args)
        for row in rows:
            agents, project = _agents(row["participants_json"]), name_of(row["workspace"], names)
            if ((f.agent and f.agent not in agents) or (f.project and f.project != project)
                    or not _wanted(f.result, row["status"])):
                continue
            said = None
            if pattern and not pattern.search(row["topic"]):
                lists = [str(x) for k in ("agreements_json", "disagreements_json", "action_items_json") for x in _list(row[k])]
                said = _found(pattern, [row["conclusion"], row["summary"], *lists]) or _found(
                    pattern, [r["content"] for r in conn.execute(
                        "SELECT content FROM turns WHERE session_id = ? AND phase IN ('independent', 'debate', 'open_floor')"
                        " ORDER BY id", (row["id"],))])      # a vote and a synthesis are kept as raw JSON
                if said is None:
                    continue
            out.append({"kind": "debate", "id": row["id"], "title": _line(row["topic"]), "state": row["status"],
                        "mode": row["mode"], "project": project, "agents": agents, "at": row["started_at"],
                        "said": said, "url": f"/townhall/{row['id']}"})
            if len(out) >= room:
                break
    return out


def objectives(orch: Any, f: Filters, room: int) -> list[dict[str, Any]]:
    """The objectives that pass, newest first, at most `room`."""
    start, end = f.span()
    pattern = text_pattern(f.text) if f.text else None
    out: list[dict[str, Any]] = []
    for offset in range(0, MAX_SCAN, 50):
        rows = orch.list_objectives(50, offset)
        for ob in rows:
            agents = [a for a in AGENTS if a in str(ob["lead"])]
            if (not start <= ob["created_at"] < end or (f.project and ob["workspace"] != f.project)
                    or (f.agent and f.agent not in agents) or not _wanted(f.result, ob["state"])):
                continue
            title, said = _line(ob["goal"]), None
            if pattern and not pattern.search(title):
                said = _found(pattern, [ob["goal"]])
                if said is None:
                    continue
            out.append({"kind": "objective", "id": ob["id"], "title": title, "state": ob["state"], "mode": "",
                        "project": ob["workspace"], "agents": agents, "at": ob["created_at"], "said": said,
                        "url": f"/townhall/orchestrations/{ob['id']}"})
            if len(out) >= room:
                return out
        # A page may come short because an objective could not be read; only an empty one is the end.
        if not rows:
            break
    return out


def projects(path: Path, names: dict[str, str], orch: Any) -> list[str]:
    """The folders that appear in the history, by name, to choose from."""
    with closing(sqlite3.connect(path, timeout=15)) as conn:
        found = {name_of(r[0], names) for r in conn.execute("SELECT DISTINCT workspace FROM sessions WHERE workspace != ''")}
    return sorted(found | set(orch.labels() if orch else ()), key=str.casefold)


def _line(text: Any) -> str:
    return next((line.strip() for line in str(text or "").splitlines() if line.strip()), "")[:200]


# ---------------------------------------------------------------- the tasks that came out of a debate
def link(data_dir: Path, sid: str, task_ids: list[str]) -> None:
    now = time.time()
    with db.connect(data_dir) as conn:
        conn.executemany("INSERT OR IGNORE INTO debate_tasks (task_id, sid, created_at) VALUES (?, ?, ?)",
                         [(task_id, sid, now) for task_id in task_ids])


def debate_of(data_dir: Path, task_id: str) -> str:
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT sid FROM debate_tasks WHERE task_id = ?", (task_id,)).fetchone()
    return row["sid"] if row else ""


def tasks_of(data_dir: Path, store: Any, sids: list[str]) -> dict[str, list[Any]]:
    """The tasks of each debate, oldest first. One that is no longer in the list is left out."""
    out: dict[str, list[Any]] = {}
    if not sids:
        return out
    marks = ",".join("?" for _ in sids)
    with db.connect(data_dir) as conn:
        rows = conn.execute(f"SELECT sid, task_id FROM debate_tasks WHERE sid IN ({marks}) ORDER BY created_at, task_id",
                            sids).fetchall()
    for row in rows:
        task = store.get(row["task_id"])
        if task is not None:
            out.setdefault(row["sid"], []).append(task)
    return out
