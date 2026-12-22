"""Learn section (LE-09): the review queue, spaced repetition in Leitner boxes.

A missed check or quiz question, and the glossary terms it names, come back for
review after 1, 3, 7, 16, 35, 90 and 180 days (docs/learning.md#review-queue-le-09-2026-12-13):

- A card sits in a box; box ``n`` waits ``INTERVALS[n]`` days. A miss (in a part,
  in the quiz or in a review) puts it in box 0: back tomorrow. A right review
  moves it one box on; right in the last box, it is learned and leaves the queue
  (``LEARNED``). Only a review moves a card on: "Try again" right after a miss in
  a part does not.
- "Today" is a day in his time zone (the one saved with the notification
  settings), so a review due "tomorrow" turns due at his midnight, not the
  server's. Time comes from one clock (``AppContext.learn_clock``), so tests can
  move it.
- A question whose prompt, options, type or answer changed since he last saw it
  starts again (box 0, due today: he has not seen this version). A term whose
  names or definition changed too. One the content no longer has is skipped,
  never an error; its row stays, as LE-04's do, so it resumes if it comes back.

Misses are read from ``learn_answers`` (LE-04) by ``sync``, which also takes in
the misses from before this queue existed. Reviews are written to
``learn_review_log``, not to ``learn_answers``, so a review never changes a
topic's progress or where "Continue" goes.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import db
from .learn_progress import iso
from .learning import Course, Part, Question, Term, Topic, find_references

INTERVALS = (1, 3, 7, 16, 35, 90, 180)    # days a card waits in box 0, 1, 2...
LEARNED = len(INTERVALS)                  # the box after the last one: out of the queue
KINDS = ("question", "term")


def today(now: float, zone: str) -> date:
    """The day ``now`` falls on in ``zone`` (his time zone)."""
    return datetime.fromtimestamp(now, ZoneInfo(zone)).date()


def _later(day: date, days: int) -> str:
    return (day + timedelta(days=days)).isoformat()


def _digest(*values) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def question_print(question: Question) -> str:
    """What he is asked: the prompt, the options, the type and the answer. The
    explanation is left out: rewording it does not change the question."""
    return _digest(question.type, question.prompt, question.options, question.answer)


def term_print(term: Term) -> str:
    return _digest(term.es, term.en, term.definition)


# --- where a question is in the course ------------------------------------------------

@dataclass
class Found:
    topic: Topic
    question: Question
    part: Part | None        # the part of a check, or the part a quiz question names
    in_quiz: bool
    order: int               # position in the course, for a stable order


def _parts(topic: Topic) -> list[Part]:
    return [p for p in topic.parts if isinstance(p, Part)]


def questions(course: Course) -> dict[tuple[str, str, str], Found]:
    """Every check and quiz question of the course, by (subject, topic, question id)."""
    cached = course._derived.get("review_questions")
    if cached is not None:
        return cached
    out: dict[tuple[str, str, str], Found] = {}
    order = 0
    for topic in course.topics():
        for part in _parts(topic):
            for question in part.checks:
                out.setdefault((topic.subject, topic.id, question.id), Found(topic, question, part, False, order))
                order += 1
        for question in topic.quiz:
            part = topic.part(question.part) if question.part else None
            out.setdefault((topic.subject, topic.id, question.id), Found(topic, question, part, True, order))
            order += 1
    course._derived["review_questions"] = out
    return out


def question_terms(course: Course, question: Question) -> list[str]:
    """The glossary terms a question names: a quiz question's ``terms``, then every
    ``[[id]]`` in its prompt, options and explanation, each once, only those the
    glossary has."""
    glossary = course.library.glossary
    found = list(question.terms)
    for text in (question.prompt, *question.options, question.explain):
        found += [ref.id for ref in find_references(text)[0] if not ref.kind]
    return [term for term in dict.fromkeys(found) if term in glossary]


def _cached_question_print(course: Course, key: tuple[str, str, str], question: Question) -> str:
    prints = course._derived.setdefault("review_q_prints", {})
    digest = prints.get(key)
    if digest is None:
        digest = question_print(question)
        prints[key] = digest
    return digest


def _cached_question_terms(course: Course, key: tuple[str, str, str], question: Question) -> list[str]:
    cache = course._derived.setdefault("review_q_terms", {})
    terms = cache.get(key)
    if terms is None:
        terms = question_terms(course, question)
        cache[key] = terms
    return terms


def _cached_term_print(course: Course, term_id: str, term: Term) -> str:
    prints = course._derived.setdefault("review_t_prints", {})
    digest = prints.get(term_id)
    if digest is None:
        digest = term_print(term)
        prints[term_id] = digest
    return digest


# --- what is stored -------------------------------------------------------------------

@dataclass
class Card:
    kind: str                 # question | term
    subject: str              # "" for a term
    topic: str                # "" for a term
    item: str                 # question id or term id
    box: int                  # 0..6, or LEARNED
    due: str                  # YYYY-MM-DD in his time zone; "" once learned
    seen: str                 # fingerprint of the version he last saw
    missed_at: float          # the latest miss that put it in box 0
    reviewed_at: float | None = None

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.kind, self.subject, self.topic, self.item)

    @property
    def learned(self) -> bool:
        return self.box >= LEARNED


@dataclass
class Due:
    """One card due today, with what the page needs to show it."""
    card: Card
    found: Found | None = None     # a question
    term: Term | None = None       # a term


@dataclass
class Queue:
    questions: list[Due]           # due today (or overdue), oldest first, then in course order
    terms: list[Due]
    waiting: int                   # cards in the queue, due later
    next_day: str                  # the first day after today with something due ("" when none)
    next_count: int

    @property
    def due(self) -> int:
        return len(self.questions) + len(self.terms)

    @property
    def size(self) -> int:
        return self.due + self.waiting

    @property
    def first(self) -> Due | None:
        return (self.questions or self.terms or [None])[0]


def _card(row) -> Card:
    return Card(row["kind"], row["subject"], row["topic"], row["item"], row["box"], row["due"], row["seen"],
                row["missed_at"], row["reviewed_at"])


class ReviewStore:
    def __init__(self, data_dir: Path | str, *, clock: Callable[[], float] = time.time, zone: str = "UTC"):
        self.data_dir = Path(data_dir)
        self.clock = clock
        self.zone = zone

    def today(self) -> date:
        return today(self.clock(), self.zone)

    def _save(self, conn, card: Card) -> None:
        conn.execute("INSERT INTO learn_reviews(kind, subject, topic, item, box, due, seen, missed_at, reviewed_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(kind, subject, topic, item) DO UPDATE SET "
                     "box=excluded.box, due=excluded.due, seen=excluded.seen, missed_at=excluded.missed_at, "
                     "reviewed_at=excluded.reviewed_at",
                     (card.kind, card.subject, card.topic, card.item, card.box, card.due, card.seen, card.missed_at,
                      card.reviewed_at))

    @staticmethod
    def _miss(cards: dict, key: tuple[str, str, str, str], seen: str, at: float, due: str) -> Card | None:
        """Put a card in box 0 after a miss at ``at``; ``None`` when a later miss already did.

        A term that is already due keeps its earlier day: missing a question must not
        take its terms out of today's review."""
        card = cards.get(key)
        if card is not None and card.missed_at >= at:
            return None
        if card is not None and key[0] == "term" and not card.learned and card.due and card.due < due:
            due = card.due
        card = Card(*key, box=0, due=due, seen=seen, missed_at=at,
                    reviewed_at=card.reviewed_at if card else None)
        cards[key] = card
        return card

    def _missed(self, conn, cards: dict, course: Course, found: Found, at: float) -> None:
        """A question missed at ``at``: it and the terms it names go back to box 0, due the next day."""
        topic, question = found.topic, found.question
        q_id_key = (topic.subject, topic.id, question.id)
        q_key = ("question", topic.subject, topic.id, question.id)
        q_card = cards.get(q_key)
        terms = _cached_question_terms(course, q_id_key, question)
        # Fast path: if the question and every referenced term already recorded this miss or a newer one, skip.
        if (q_card is not None and q_card.missed_at >= at
                and all((c := cards.get(("term", "", "", term))) is not None and c.missed_at >= at for term in terms)):
            return
        due = _later(today(at, self.zone), INTERVALS[0])
        changed = [self._miss(cards, q_key, _cached_question_print(course, q_id_key, question), at, due)]
        glossary = course.library.glossary
        changed += [self._miss(cards, ("term", "", "", term), _cached_term_print(course, term, glossary[term]), at, due)
                    for term in terms]
        for card in filter(None, changed):
            self._save(conn, card)

    def sync(self, course: Course) -> dict[tuple[str, str, str, str], Card]:
        """Bring the queue up to date with the content and with ``learn_answers``.

        Misses in a part or the quiz (including those from before LE-09) put the
        question and its terms in box 0; a card whose content changed since he saw
        it starts again, due today; one that left the queue when the 35-day box was
        the last (LE-23) waits in the box that comes after it. Returns every card."""
        found = questions(course)
        glossary = course.library.glossary
        start = self.today().isoformat()
        with db.connect(self.data_dir) as conn:
            cards = {c.key: c for c in map(_card, conn.execute("SELECT * FROM learn_reviews"))}
            misses = conn.execute("SELECT subject, topic, question, MAX(answered_at) AS at FROM learn_answers "
                                  "WHERE correct = 0 GROUP BY subject, topic, question ORDER BY at").fetchall()
            for row in misses:
                where = found.get((row["subject"], row["topic"], row["question"]))
                if where is not None:
                    self._missed(conn, cards, course, where, row["at"])
            for card in list(cards.values()):
                if not card.due and not card.learned:
                    card.due = _later(today(card.reviewed_at or card.missed_at, self.zone), INTERVALS[card.box])
                    self._save(conn, card)
                now_print = self._print(course, card, found, glossary)
                if now_print and now_print != card.seen:
                    card.box, card.due, card.seen = 0, start, now_print
                    self._save(conn, card)
        return cards

    @staticmethod
    def _print(course: Course, card: Card, found: dict, glossary: dict) -> str:
        """The card's fingerprint in the content now; "" when the content no longer has it."""
        if card.kind == "question":
            q_key = (card.subject, card.topic, card.item)
            where = found.get(q_key)
            return _cached_question_print(course, q_key, where.question) if where else ""
        term = glossary.get(card.item)
        return _cached_term_print(course, card.item, term) if term else ""

    def queue(self, course: Course) -> Queue:
        """Sync, then what is due today: questions first, then terms."""
        cards = self.sync(course)
        found = questions(course)
        glossary = course.library.glossary
        order = course._derived.get("review_term_order")
        if order is None:
            order = {term: n for n, term in enumerate(glossary)}
            course._derived["review_term_order"] = order
        start = self.today().isoformat()
        due_questions, due_terms, later = [], [], []
        for card in cards.values():
            if card.learned:
                continue
            if card.kind == "question":
                where = found.get((card.subject, card.topic, card.item))
                if where is None:
                    continue
                item = Due(card, found=where)
            else:
                term = glossary.get(card.item)
                if term is None:
                    continue
                item = Due(card, term=term)
            if card.due <= start:
                (due_questions if card.kind == "question" else due_terms).append(item)
            else:
                later.append(card.due)
        due_questions.sort(key=lambda d: (d.card.due, d.found.order))
        due_terms.sort(key=lambda d: (d.card.due, order[d.card.item]))
        next_day = min(later, default="")
        return Queue(due_questions, due_terms, len(later), next_day, later.count(next_day) if next_day else 0)

    # a review ---------------------------------------------------------------------------

    def _log(self, conn, card: Card, chosen: list[int] | None, correct: bool, at: float) -> None:
        conn.execute("INSERT INTO learn_review_log(kind, subject, topic, item, box, chosen, correct, reviewed_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (card.kind, card.subject, card.topic, card.item, card.box,
                      json.dumps(chosen) if chosen is not None else "", int(correct), at))

    def _review(self, course: Course, key: tuple[str, str, str, str], correct: bool,
                chosen: list[int] | None) -> Card | None:
        """One review of a card due today; ``None`` (nothing stored) when it is not due."""
        cards = self.sync(course)
        card = cards.get(key)
        start = self.today()
        if card is None or card.learned or card.due > start.isoformat():
            return None
        at = self.clock()
        found = questions(course)
        now_print = self._print(course, card, found, course.library.glossary)
        if not now_print:
            return None
        with db.connect(self.data_dir) as conn:
            self._log(conn, card, chosen, correct, at)
            card.seen, card.reviewed_at = now_print, at
            if correct:
                card.box += 1
                card.due = "" if card.learned else _later(start, INTERVALS[card.box])
            else:
                card.box, card.due, card.missed_at = 0, _later(start, INTERVALS[0]), at
            self._save(conn, card)
            if not correct and card.kind == "question":
                # Its terms go back too (the question itself is skipped: missed_at is already ``at``).
                self._missed(conn, cards, course, found[(card.subject, card.topic, card.item)], at)
        return card

    def review_question(self, course: Course, subject: str, topic: str, question: str, chosen: list[int],
                        correct: bool) -> Card | None:
        return self._review(course, ("question", subject, topic, question), correct, chosen)

    def review_term(self, course: Course, term: str, knew: bool) -> Card | None:
        return self._review(course, ("term", "", "", term), knew, None)

    def add_term(self, course: Course, term: str) -> Card | None:
        """LE-14: "Add to review" on a term's card. ``None`` when the glossary has no such term.

        A term not in the queue (or learned) goes into box 0, due tomorrow, as after a
        miss. One already waiting keeps its box and its day: asking twice changes nothing."""
        found = course.library.glossary.get(term)
        if found is None:
            return None
        cards = self.sync(course)
        key = ("term", "", "", term)
        card = cards.get(key)
        if card is not None and not card.learned:
            return card
        card = Card(*key, box=0, due=_later(self.today(), INTERVALS[0]), seen=term_print(found),
                    missed_at=self.clock(), reviewed_at=card.reviewed_at if card else None)
        with db.connect(self.data_dir) as conn:
            self._save(conn, card)
        return card

    def card(self, kind: str, subject: str, topic: str, item: str) -> Card | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT * FROM learn_reviews WHERE kind=? AND subject=? AND topic=? AND item=?",
                               (kind, subject, topic, item)).fetchone()
        return _card(row) if row else None

    def last_review(self, kind: str, subject: str, topic: str, item: str) -> tuple[list[int], bool] | None:
        """The options chosen in the latest review of one card, and whether it was right."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT chosen, correct FROM learn_review_log WHERE kind=? AND subject=? AND topic=? "
                               "AND item=? ORDER BY reviewed_at DESC, id DESC LIMIT 1",
                               (kind, subject, topic, item)).fetchone()
        if row is None:
            return None
        try:
            chosen = [int(n) for n in json.loads(row["chosen"])] if row["chosen"] else []
        except (TypeError, ValueError):  # silent: a damaged row shows no option chosen
            chosen = []
        return chosen, bool(row["correct"])

    def export(self) -> dict:
        """Every card and every review, for /learn/progress.json (it is his data)."""
        with db.connect(self.data_dir) as conn:
            cards = [{"kind": r["kind"], "subject": r["subject"], "topic": r["topic"], "item": r["item"],
                      "box": r["box"], "due": r["due"], "missed_at": iso(r["missed_at"]),
                      "reviewed_at": iso(r["reviewed_at"])}
                     for r in conn.execute("SELECT * FROM learn_reviews ORDER BY missed_at")]
            log = [{"kind": r["kind"], "subject": r["subject"], "topic": r["topic"], "item": r["item"],
                    "box": r["box"], "chosen": json.loads(r["chosen"]) if r["chosen"] else None,
                    "correct": bool(r["correct"]), "reviewed_at": iso(r["reviewed_at"])}
                   for r in conn.execute("SELECT * FROM learn_review_log ORDER BY reviewed_at, id")]
        return {"reviews": cards, "review_log": log}

