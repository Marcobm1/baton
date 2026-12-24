"""HX-108: his helpers: an agent with a job of its own ("reviews my pull requests"), what it remembers and its conversations.

In the code one is an *aide*, because "helper" already names the subagents of a conversation (`chat_helpers.py`).

- **Its job** is a text he writes. It goes in front of the first message of each of its conversations, with what it remembers.
- **What it remembers** is a note like his others (`chat_notes.py`, scope `aide:<id>`): the agent proposes a line and only his
  click keeps it. A file that changed outside Huo is not sent until he reads it.
- **Its skills** (HX-121) are texts too, each with a name: how to do a part of the job. They are copies he read, never a file of a
  folder that can change under them, and they go whole after the job.
- **It works by itself** (HX-109) at the times he gave it, or when something is opened in its repository: those are messages of
  Scheduled (`recurring.py`, `Template.aide_id`) that begin a conversation of it. This file has nothing that starts anything.
- **It proposes** (HX-110) when he asks it to look around: `aide_looks.py`.
- **Its conversations** are ordinary ones, with a mark. How each one stands (`stands`) is worked out from what Huo knows of
  it, a turn, a question, a pull request. The agent is not asked to keep a list, so the list cannot be forgotten or invented.

After Orca's bots (github.com/stablyai/orca, MIT, Copyright (c) 2026 Lovecast Inc.), only as an idea: see docs/helpers.md.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from . import db
from .chat_notes import PROPOSAL, Note
from .prompt_links import clean_prompt

MOST = 20
MAX_NAME, MAX_JOB = 40, 4_000
MOST_SKILLS, MAX_SKILL_NAME, MAX_SKILL, MAX_SKILLS = 6, 60, 12_000, 24_000         # HX-121: of one helper; characters of a skill, and of all of them
ID = re.compile(r"[0-9a-f]{12}")
_REPO = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+")        # "_local/x" is a folder of this computer
# HX-115: its picture, one of `static/faces/<name>.webp`. The first is the one of whoever chooses none.
FACES = ("ember", "fox", "owl", "frog", "raccoon", "hedgehog", "chick", "axolotl", "cat", "rabbit", "bear", "salamander")
NEEDS, WORKING, WAITING, DONE = "needs", "working", "waiting", "done"
STANDS = (NEEDS, WORKING, WAITING, DONE)
_ASKS = {"approval": NEEDS, "question": NEEDS, "running": WORKING}
PROPOSE = ("When you learn something this job will need the next time (how he wants it done, a command that works, what turned out to be a "
           f"false alarm), propose it on a line of its own, written as `{PROPOSAL} <one sentence>`. He decides whether you keep it.")


class AideError(ValueError):
    """`key` names the message (`hp_err_<key>`)."""

    def __init__(self, key: str, status: int = 400):
        super().__init__(key)
        self.key, self.status = key, status


@dataclass(frozen=True)
class Aide:
    id: str
    name: str
    icon: str               # one of FACES
    job: str
    agent: str
    model: str
    effort: str
    folder_key: str
    asks: str               # as in a scheduled message: "full", or a level of `chat_rules`
    created_at: float
    looked_at: float = 0.0      # HX-110: when its last look ended, and what went wrong in it
    look_note: str = ""
    origin: str = ""            # HX-120: the conversation and the card it was made from, "<thread>:<hash>"
    skills: tuple[dict[str, str], ...] = ()     # HX-121: {name, text}

    @property
    def scope(self) -> str:
        """Of what it remembers, for `Notes`."""
        return scope(self.id)

    @property
    def repo(self) -> str:
        """The repository of its project on GitHub, or ""."""
        return self.folder_key if is_repo(self.folder_key) else ""

    def view(self) -> dict[str, Any]:
        return asdict(self) | {"repo": self.repo}

    def short(self) -> dict[str, str]:
        """What the chat needs to begin a conversation of it and to say whose one is."""
        return {k: getattr(self, k) for k in ("id", "name", "icon", "agent", "model", "effort", "asks")}


def is_repo(folder_key: str) -> bool:
    return bool(_REPO.fullmatch(folder_key))


def scope(aide_id: str) -> str:
    return "aide:" + aide_id


def _one(row: Any) -> Aide | None:
    if not row:
        return None
    one = Aide(**{k: row[k] for k in Aide.__dataclass_fields__} | {"skills": tuple(json.loads(row["skills"] or "[]"))})
    return one if one.icon in FACES else replace(one, icon=FACES[0])       # one of before HX-115 has the name of an icon there


def every(data_dir: Path) -> list[Aide]:
    """In the order he made them."""
    with db.connect(data_dir) as conn:
        return [_one(r) for r in conn.execute("SELECT * FROM aides ORDER BY created_at, id")]


def get(data_dir: Path, aide_id: str) -> Aide | None:
    with db.connect(data_dir) as conn:
        return _one(conn.execute("SELECT * FROM aides WHERE id = ?", (str(aide_id or ""),)).fetchone())


def of(data_dir: Path, thread_id: str) -> Aide | None:
    """The one a conversation belongs to."""
    with db.connect(data_dir) as conn:
        return _one(conn.execute("SELECT a.* FROM aides a JOIN chat_threads t ON t.aide_id = a.id WHERE t.id = ?", (str(thread_id or ""),)).fetchone())


def made(data_dir: Path, thread_id: str) -> dict[str, Aide]:
    """HX-120: the ones he created from the cards of a conversation, each under the hash of its card."""
    with db.connect(data_dir) as conn:
        rows = [_one(r) for r in conn.execute("SELECT * FROM aides WHERE origin LIKE ? || ':%'", (str(thread_id),))]
    return {a.origin.rpartition(":")[2]: a for a in rows}


def _text(value: Any, most: int, key: str, *, lines: bool = False) -> str:
    text = value.replace("\r\n", "\n").replace("\x00", "").strip() if isinstance(value, str) else ""
    text = text if lines else " ".join(text.split())
    if not text:
        raise AideError(key)
    if len(text) > most:
        raise AideError(key + "_long")
    return text


def _skills(raw: Any) -> str:
    """As they are kept. Many come from a file, so what cannot be seen in it does not stay."""
    if not isinstance(raw, list) or not all(isinstance(one, dict) for one in raw):
        raise AideError("asked")
    if len(raw) > MOST_SKILLS:
        raise AideError("skills")
    out = [{"name": _text(one.get("name"), MAX_SKILL_NAME, "skill"), "text": _text(clean_prompt(str(one.get("text") or ""), MAX_SKILL + 1), MAX_SKILL, "skill", lines=True)} for one in raw]
    if sum(len(one["text"]) for one in out) > MAX_SKILLS:
        raise AideError("skill_long")
    return json.dumps(out, ensure_ascii=False) if out else ""


def said(raw: dict[str, Any]) -> dict[str, str]:
    """The name, the picture, the job and the skills of what the page sent. Who does it, and where, is looked at by the route."""
    icon = raw.get("icon") or FACES[0]
    if icon not in FACES:
        raise AideError("asked")
    out = {"name": _text(raw.get("name"), MAX_NAME, "name"), "icon": icon, "job": _text(raw.get("job"), MAX_JOB, "job", lines=True)}
    return out | ({"skills": _skills(raw["skills"])} if "skills" in raw else {})         # without them, it keeps the ones it has


def save(data_dir: Path, fields: dict[str, str], aide_id: str = "", *, origin: str = "") -> str:
    """A new one, or the changes of one. Its open conversations keep the job they began with. `origin`: the card a new one is made from."""
    keys = ("name", "icon", "job", "agent", "model", "effort", "folder_key", "asks", *(["skills"] if "skills" in fields else []))
    values = [str(fields.get(k) or "") for k in keys]
    with db.connect(data_dir) as conn:
        names = {r["name"].casefold(): r["id"] for r in conn.execute("SELECT id, name FROM aides")}
        if names.get(fields["name"].casefold(), aide_id) != aide_id:
            raise AideError("taken", 409)
        if aide_id:
            if not conn.execute(f"UPDATE aides SET {', '.join(k + ' = ?' for k in keys)} WHERE id = ?", (*values, aide_id)).rowcount:
                raise AideError("gone", 404)
            return aide_id
        if len(names) >= MOST:
            raise AideError("many", 409)
        aide_id = secrets.token_hex(6)
        conn.execute(f"INSERT INTO aides (id, created_at, origin, {', '.join(keys)}) VALUES (?, ?, ?{', ?' * len(keys)})", (aide_id, time.time(), origin, *values))
    return aide_id


def drop(data_dir: Path, notes: Any, aide_id: str) -> None:
    """It goes, with what it remembers. Its conversations stay, as ordinary ones."""
    with db.connect(data_dir) as conn:
        if not conn.execute("DELETE FROM aides WHERE id = ?", (aide_id,)).rowcount:
            raise AideError("gone", 404)
        conn.execute("UPDATE chat_threads SET aide_id = '' WHERE aide_id = ?", (aide_id,))
        conn.execute("DELETE FROM aide_proposals WHERE aide_id = ?", (aide_id,))
        conn.execute("DELETE FROM aide_changes WHERE aide_id = ?", (aide_id,))
    notes.drop(scope(aide_id))


def opened_by(data_dir: Path, aide_id: str, repo: str, number: int) -> bool:
    """Whether one of its own conversations follows this pull request: what it opened does not begin another one of it."""
    with db.connect(data_dir) as conn:
        return conn.execute("SELECT 1 FROM pull_watches w JOIN chat_threads t ON t.id = w.thread_id WHERE t.aide_id = ? AND lower(w.repo) = lower(?) AND w.number = ?",
                            (aide_id, repo, number)).fetchone() is not None


def asked_for(data_dir: Path, aide_id: str, thread_id: str) -> bool:
    """HX-122: the same with a task: whether one of its own conversations asked for it."""
    with db.connect(data_dir) as conn:
        return bool(thread_id) and conn.execute("SELECT 1 FROM chat_threads WHERE id = ? AND aide_id = ?", (thread_id, aide_id)).fetchone() is not None


def skills_text(aide: Aide) -> str:
    return "\n\n".join(f"## {one['name']}\n\n{one['text']}" for one in aide.skills)


def block(aide: Aide, memory: Note, *, propose: bool = True) -> str:
    """What goes in front of the first message of one of its conversations. `propose`: how to propose what to remember."""
    kept = memory.usable.strip()
    parts = [f"You are \"{aide.name}\", one of the owner's helpers. He wrote this job for you, and it holds for the whole conversation:", aide.job]
    if aide.skills:
        parts.append("Your skills for this job, that he chose. Follow the one that fits what you are doing:\n\n" + skills_text(aide))
    if kept:
        parts.append("What you remember from earlier conversations. He read and accepted every line:\n" + kept)
    return "<helper>\n" + "\n\n".join([*parts, PROPOSE] if propose else parts) + "\n</helper>"


def stands(thread: dict[str, Any], now: float) -> str:
    """How one of its conversations is, from a row of the list (`_list_threads` in routes/chat.py)."""
    state = thread.get("state") or ""
    if state in _ASKS:
        return _ASKS[state]
    if thread.get("done"):
        return DONE
    if state in ("failed", "limit"):
        return NEEDS
    if state == "waiting" or float(thread.get("snoozed_until") or 0) > now or (thread.get("pull") or {}).get("state") in ("open", "draft"):
        return WAITING
    return DONE


def count(threads: Iterable[dict[str, Any]], now: float) -> dict[str, Any]:
    """How many of its conversations are in each place, the most pressing of them, and when one last moved."""
    threads = list(threads)
    n = Counter(stands(t, now) for t in threads)
    return {"n": {k: n[k] for k in STANDS}, "stands": next((k for k in STANDS if n[k]), ""), "last": max((t["updated_at"] for t in threads), default=0)}
