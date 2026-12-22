"""HX-06: the same question to two or three agents, read without names; one of the answers carries on.

He asks from a conversation (its last answer, or before one of his messages) or from a new
one. Huo then:

1. starts throwaway, read-only sessions, one per side, as "Ask aside" does (GN-164): the
   CLI saves nothing, and Huo declines whatever needs permission. Each has its own session;
2. sends all of them the same text (`prompt`): the conversation up to that point with neutral names
   ("Owner", "Agent"), his question, and nothing else. Not his notes, and not the other answers;
3. shows them as A, B and C, in an order drawn at random. `Compare.view()` has no agent, model,
   time or error text until he has chosen: the page cannot show what it was not told;
4. when he chooses, makes a new chat for that agent with the conversation, the question and the
   chosen answer. The chat it came from is left as it was, with a link. All the answers are kept
   (`chat_compares`), with whose they were and which one he chose.

Three at most (HX-92): Huo opens four agents at once, and the fourth is the one of the
conversation he asks from.

Only Claude Code and Codex: they are the ones that can be started read-only with nothing saved.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import chat_fork, chat_handover, db
from .claude_live import grown

LETTERS = ("A", "B", "C")
LEAST = 2
AGENTS = chat_fork.ASIDE_AGENTS
META = chat_fork.COMPARED_META      # the line of a chat that an answer started: the comparison's id
MAX_QUESTION = 8000
MAX_KEPT = 200_000                  # characters saved of each answer
MAX_OPEN = 6                        # comparisons held in memory; the oldest go first
ID = re.compile(r"[\w-]{8,64}\Z", re.ASCII)


def prompt(question: str, messages: list[dict[str, Any]], folder: str) -> str:
    """What each side gets, word for word the same."""
    before = chat_handover.evidence(messages, folder)
    rules = (
        "The owner is putting one question to several agents, separately. They will read every answer "
        "without knowing whose each one is, and carry on with one of them. You cannot see the other "
        "ones. You may read the files of this folder, but nothing can be changed or run here: answer "
        "in text, and say what you would do instead of doing it. Do not say which model, product or "
        "company you are."
    )
    return "\n\n".join(part for part in (before, rules, f"The question:\n{question}") if part)


@dataclass
class Side:
    agent: str
    model: str
    effort: str
    label: str = ""             # "Claude Code · Opus", shown once he has chosen
    chat: Any = None            # the read-only session, while it is open
    text: str = ""
    error: str = ""
    started: float = field(default_factory=time.time)
    seconds: float = 0.0

    def read(self) -> str:
        """What it has written so far. A tool between two texts parts them in paragraphs."""
        parts, now = [], ""
        for ev in list(getattr(self.chat, "events", None) or []):
            if ev.get("type") == "text":
                now = grown(now, ev)
            elif ev.get("type") == "tool" and now.strip():
                parts.append(now.strip())
                now = ""
            elif ev.get("type") == "error":
                self.error = str(ev.get("text") or "")[:500] or self.error
        return "\n\n".join([*parts, now.strip()]).strip()

    @property
    def state(self) -> str:
        """One of "working", "done" and "failed" (it ended with nothing to read)."""
        if self.chat is not None and self.chat.busy and self.chat.alive:
            return "working"
        return "done" if (self.text or self.read()) else "failed"


@dataclass
class Compare:
    id: str
    question: str
    sides: list[Side]           # in the order of LETTERS
    thread: str = ""            # the conversation it was asked from ("" for a new one)
    folder: str = ""
    mode: str = "confirm"
    messages: list[dict[str, Any]] = field(default_factory=list)    # what both sides were given
    title: str = ""
    at: float = field(default_factory=time.time)
    chosen: str | None = None   # None while he reads; then a letter, or "" for none
    new_thread: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)

    def settle(self, close: Callable[[str], Any]) -> None:
        """Keep the text of each side that has ended and close its session."""
        with self.lock:
            for side in self.sides:
                if side.chat is None or side.state == "working":
                    continue
                side.text = side.read()[:MAX_KEPT]
                side.seconds = max(0.0, float(getattr(side.chat, "last_active", 0) or time.time()) - side.started)
                chat, side.chat = side.chat, None
                close(chat.id)

    @property
    def state(self) -> str:
        if self.chosen is not None:
            return "chosen"
        return "working" if any(s.state == "working" for s in self.sides) else "ready"

    def view(self) -> dict[str, Any]:
        """What the page is told. Whose each answer is, only after he has chosen."""
        told = self.chosen is not None
        sides = []
        for letter, side in zip(LETTERS, self.sides, strict=False):
            one = {"letter": letter, "state": side.state, "text": side.text or side.read()}
            if told:
                one |= {"agent": side.agent, "label": side.label, "seconds": round(side.seconds), "error": side.error}
            sides.append(one)
        return {"id": self.id, "state": self.state, "question": self.question, "chosen": self.chosen,
                "thread": self.new_thread, "sides": sides}


class Compares:
    """The comparisons he has not decided yet. In memory: a restart of Huo drops them."""

    def __init__(self) -> None:
        self._open: dict[str, Compare] = {}
        self._lock = threading.Lock()

    def add(self, one: Compare) -> list[Compare]:
        """Keep it. Returns the old ones that made room, to be closed."""
        with self._lock:
            self._open[one.id] = one
            old = sorted(self._open.values(), key=lambda c: c.at)[:-MAX_OPEN]
            for each in old:
                del self._open[each.id]
        return old

    def get(self, compare_id: str) -> Compare | None:
        with self._lock:
            return self._open.get(compare_id)

    def drop(self, compare_id: str) -> Compare | None:
        with self._lock:
            return self._open.pop(compare_id, None)


def new(question: str, sides: list[Side], **known: Any) -> Compare:
    """A comparison with its sides in a random order, so the letter says nothing."""
    mixed = list(sides)
    for last in range(len(mixed) - 1, 0, -1):
        other = last - secrets.randbelow(last + 1)
        mixed[last], mixed[other] = mixed[other], mixed[last]
    return Compare(id=secrets.token_urlsafe(12), question=question, sides=mixed, **known)


# ------------------------------------------------------------------ what is kept

def save(data_dir: Path, one: Compare) -> None:
    sides = [{"letter": letter, "agent": s.agent, "model": s.model, "effort": s.effort, "label": s.label,
              "text": s.text, "error": s.error, "seconds": round(s.seconds)}
             for letter, s in zip(LETTERS, one.sides, strict=False)]
    with db.connect(data_dir) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO chat_compares (id, thread_id, at, question, sides, chosen) VALUES (?, ?, ?, ?, ?, ?)",
            (one.id, one.new_thread or one.thread or None, one.at, one.question,
             json.dumps(sides, ensure_ascii=False), one.chosen or ""))


def saved(data_dir: Path, compare_id: str) -> dict[str, Any] | None:
    """A comparison he decided: the same shape as `Compare.view()`, with everything told."""
    if not ID.match(compare_id or ""):
        return None
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT * FROM chat_compares WHERE id = ?", (compare_id,)).fetchone()
    if row is None:
        return None
    sides = [{**s, "state": "done" if s.get("text") else "failed"} for s in json.loads(row["sides"])]
    return {"id": row["id"], "state": "chosen", "question": row["question"], "chosen": row["chosen"],
            "thread": row["thread_id"] or "", "sides": sides}


def mark(thread: dict[str, Any] | None) -> str:
    """The comparison that started this chat ("" when none did)."""
    return next((str(m.get("content") or "").strip() for m in (thread or {}).get("messages") or []
                 if m.get("role") == "system" and m.get("meta") == META), "")
