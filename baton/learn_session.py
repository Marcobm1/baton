"""Learn section (LE-20): today's session, a few questions with an end (docs/learning.md#todays-session-le-20-2026-12-22).

``/learn`` offers one button that opens ``SIZE`` questions, about five minutes, and
then stops. Nothing has to be read first and nothing is lost by missing a day:

- **What it asks** (``pick``): up to ``REVIEWS`` cards due today (``learn_review``;
  questions before terms, but a term gets a place), then checks he has never
  answered, from where "Continue" is. Those questions come before the text that
  answers them on purpose: trying first makes the answer stick better, and each one
  links to its section. A quiz question is never asked here before its quiz. With
  more than ``BEHIND`` cards due it takes one more review and still leaves a new one.
- **It is fixed when it starts**: the list is stored, so a reload, another device or
  "Back" shows the same questions. An item the content no longer has is skipped.
- **"I don't know"** is an answer: stored as a miss with no option chosen, so nobody
  has to guess to go on.
- **Where answers go**: a review counts as a review (its box moves); a new check goes
  to ``learn_answers`` like in its part, with the session's id. That id keeps it out
  of "studied last" (``ProgressStore.snapshot``), so a session never moves "Continue".
- **No streak.** The page counts the days with a session this week. A session left
  halfway stays as it is; the next day starts a new one.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from . import db
from .learn_progress import SKIPPED_STATUSES, Snapshot, iso
from .learn_render import PartRenderer
from .learn_review import Queue, questions, today
from .learning import Course, Part, Question, Topic

SIZE = 5               # questions in a session
REVIEWS = 3            # at most this many are reviews while there is something new to ask
BEHIND = 10            # with more cards than this due, one more of them is a review
# Interface strings for a drawing nobody sees (only its headings and text length are read).
_NO_STRINGS: dict[str, str] = defaultdict(str)


@dataclass
class Item:
    kind: str                       # question | term
    subject: str                    # "" for a term
    topic: str                      # "" for a term
    item: str                       # question id or term id
    why: str                        # review | new
    chosen: list[int] | None = None  # YAML indices; [] for "I don't know"; None for a term
    correct: bool | None = None     # None until it is answered
    at: float | None = None

    @property
    def answered(self) -> bool:
        return self.at is not None

    def present(self, course: Course) -> bool:
        """Whether the content still has it."""
        if self.kind == "term":
            return self.item in course.library.glossary
        return (self.subject, self.topic, self.item) in questions(course)


@dataclass
class Session:
    id: int
    day: str                        # the day it began, in his time zone
    items: list[Item]
    started_at: float
    finished_at: float | None = None

    @property
    def finished(self) -> bool:
        return self.finished_at is not None

    def shown(self, course: Course) -> list[tuple[int, Item]]:
        """``(place in the stored list, item)`` for what the content still has."""
        return [(n, item) for n, item in enumerate(self.items) if item.present(course)]

    def pending(self, course: Course) -> tuple[int, Item] | None:
        return next(((n, item) for n, item in self.shown(course) if not item.answered), None)


# --- what to ask --------------------------------------------------------------------------

def _new_checks(course: Course, snap: Snapshot, start: Topic | None) -> Iterator[Item]:
    """Checks never answered: the topic of "Continue" first, then what follows it in its subject,
    then the rest of the course. Skips the topics "Continue" skips."""
    topics = [t for t in course.topics() if t.status not in SKIPPED_STATUSES]
    if start in topics:
        after = topics[topics.index(start):]
        follow = [t for t in after if t.subject == start.subject]
        topics = follow + [t for t in topics if t not in follow]
    for topic in topics:
        for part in topic.parts:
            for question in part.checks if isinstance(part, Part) else ():
                if (topic.subject, topic.id, question.id) not in snap.last:
                    yield Item("question", topic.subject, topic.id, question.id, "new")


def pick(course: Course, snap: Snapshot, queue: Queue, start: Topic | None, size: int = SIZE) -> list[Item]:
    """The items of a session that starts now; ``[]`` when there is nothing to ask.

    ``start`` is the topic "Continue" points at. Reviews come first, new checks last,
    so the session ends next to what he reads next."""
    asked = [Item("question", d.card.subject, d.card.topic, d.card.item, "review") for d in queue.questions]
    terms = [Item("term", "", "", d.card.item, "review") for d in queue.terms]
    due = asked[:REVIEWS - 1] + terms[:1] + asked[REVIEWS - 1:] + terms[1:]
    most = REVIEWS + 1 if queue.due > BEHIND else REVIEWS
    new = []
    fresh = _new_checks(course, snap, start)
    while len(new) < size - min(most, len(due)):
        item = next(fresh, None)
        if item is None:
            break
        new.append(item)
    return due[:size - len(new)] + new


# --- the section that answers a question ------------------------------------------------------

@dataclass(frozen=True)
class Section:
    title: str
    url: str
    minutes: int | None             # its share of the part's minutes; None when the part gives none


def answer_section(course: Course, topic: Topic, part: Part, question: Question) -> Section:
    """The section of ``part`` a check closes (its ``##`` above it), or the part itself.

    The ids are the ones the part's page gives, so it is drawn once with the same
    renderer; the result is kept with the loaded course."""
    cached = course._derived.setdefault("check_sections", {})
    found = cached.get(part.file)
    if found is None:
        found = cached[part.file] = _sections(course, topic, part)
    return found.get(question.id) or Section(part.title, f"/learn/{topic.subject}/{topic.id}/{part.id}", part.minutes)


def _sections(course: Course, topic: Topic, part: Part) -> dict[str, Section]:
    titles, sizes, where = PartRenderer(course, _NO_STRINGS, topic=topic).outline(part)
    total = sum(sizes.values()) or 1
    base = f"/learn/{topic.subject}/{topic.id}/{part.id}"
    return {check: Section(titles[section], f"{base}#{section}",
                           max(1, round(part.minutes * sizes[section] / total)) if part.minutes else None)
            for check, section in where.items() if section}


# --- what is stored -----------------------------------------------------------------------------

def _session(row) -> Session:
    try:
        items = [Item(**item) for item in json.loads(row["items"])]
    except (TypeError, ValueError):  # silent: a damaged list means no items; that session is not offered
        items = []
    return Session(row["id"], row["day"], items, row["started_at"], row["finished_at"])


def _dump(items: list[Item]) -> str:
    return json.dumps([asdict(item) for item in items], ensure_ascii=False)


class SessionStore:
    def __init__(self, data_dir: Path | str, *, clock: Callable[[], float] = time.time, zone: str = "UTC"):
        self.data_dir = Path(data_dir)
        self.clock = clock
        self.zone = zone

    def today(self) -> date:
        return today(self.clock(), self.zone)

    def get(self, session_id: int) -> Session | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT * FROM learn_sessions WHERE id=?", (session_id,)).fetchone()
        return _session(row) if row else None

    def current(self, course: Course) -> Session | None:
        """Today's latest session, if the content still has something of it."""
        with db.connect(self.data_dir) as conn:
            return self._current(conn, course)

    def _current(self, conn, course: Course) -> Session | None:
        row = conn.execute("SELECT * FROM learn_sessions WHERE day=? ORDER BY id DESC LIMIT 1",
                           (self.today().isoformat(),)).fetchone()
        found = _session(row) if row else None
        return found if found is not None and found.shown(course) else None

    def start(self, course: Course, items: list[Item]) -> Session | None:
        """Today's open session, else a new one with ``items``; ``None`` when there are none.

        In one write transaction: two presses of the button start one session."""
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            found = self._current(conn, course)
            if found is not None and not found.finished and found.pending(course):
                return found
            if not items:
                return None
            day = self.today().isoformat()
            cur = conn.execute("INSERT INTO learn_sessions(day, items, started_at) VALUES (?,?,?)",
                               (day, _dump(items), now))
            return Session(cur.lastrowid, day, items, now)

    def answer(self, course: Course, session_id: int, n: int, chosen: list[int] | None, correct: bool) -> bool:
        """Store the answer to item ``n``; ``False`` when it already has one (a second submit, Back).

        The session ends when nothing the content still has is left to answer."""
        at = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM learn_sessions WHERE id=?", (session_id,)).fetchone()
            session = _session(row) if row else None
            if session is None or not 0 <= n < len(session.items) or session.items[n].answered:
                return False
            item = session.items[n]
            item.chosen, item.correct, item.at = chosen, correct, at
            conn.execute("UPDATE learn_sessions SET items=?, finished_at=? WHERE id=?",
                         (_dump(session.items), None if session.pending(course) else at, session_id))
        return True

    def week(self) -> list[tuple[date, bool]]:
        """Monday to Sunday of this week, and whether he answered something in a session that day."""
        day = self.today()
        monday = day - timedelta(days=day.weekday())
        days = [monday + timedelta(days=n) for n in range(7)]
        with db.connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM learn_sessions WHERE day >= ? AND day <= ?",
                                (days[0].isoformat(), days[-1].isoformat())).fetchall()
        done = {s.day for s in map(_session, rows) if any(item.answered for item in s.items)}
        return [(d, d.isoformat() in done) for d in days]

    def export(self) -> dict:
        """Every session, for /learn/progress.json (it is his data)."""
        with db.connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM learn_sessions ORDER BY started_at, id").fetchall()
        return {"sessions": [{"id": s.id, "day": s.day, "started_at": iso(s.started_at),
                              "finished_at": iso(s.finished_at),
                              "items": [{**asdict(item), "at": iso(item.at)} for item in s.items]}
                             for s in map(_session, rows)]}
