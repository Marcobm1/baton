"""Learn section (LE-04): study progress in Baton's SQLite, and what it means for a topic.

Stored in ``<BATON_DATA_DIR>/baton.sqlite3`` (tables in ``db.py``), never in the
content folder, which Baton only reads:

- ``learn_marks``: a part marked as read at its stop, the reading check or an
  exercise marked as done, with the time.
- ``learn_answers``: every answer to a check or a quiz question: the options
  chosen (none for "I don't know"), whether it was right, when, and the quiz attempt
  it belongs to (none for a check in a part) or the session it was asked in (LE-20).
- ``learn_quiz_attempts``: one run through a topic's quiz: its question ids in the
  order asked, start, end and score.

Everything is keyed by the content's own ids (subject and topic folders, part and
exercise file names, question ids), so progress survives edits to the text. An id
the content no longer has is skipped when progress is computed, never an error;
the rows stay and the JSON export still has them (it is Marco's data).

Grading happens here, on the server: the page never has the answer or the
explanation before an answer is sent (docs/learning.md, "no solution before the
attempt").

A topic is a list of ``Unit``: each written part, the reading check, each exercise
and the quiz, in study order. A unit is done when its part is marked read, its
statement marked done, or (the quiz) one attempt was finished. "Continue" is the
first unit not done in the topic studied last, else in the first topic not done.
Nothing here blocks a page: ``missing_before`` only says what is still open.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import db
from .learning import Course, Part, Question, Topic

MARK_KINDS = ("part", "reading-check", "exercise")
# Topics "Continue" never picks: not written yet, or finished before Baton.
SKIPPED_STATUSES = ("planned", "done")


def day(timestamp: float | None) -> str:
    """A stored time as the local date, ``2026-12-13``."""
    return time.strftime("%Y-%m-%d", time.localtime(timestamp)) if timestamp else ""


def iso(timestamp: float | None) -> str | None:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(timestamp)) if timestamp else None


# --- grading ----------------------------------------------------------------------

def parse_choice(question: Question, raw: Any) -> list[int]:
    """The options sent for ``question`` as sorted 1-based numbers; ``ValueError`` when invalid.

    ``single`` takes exactly one; ``multi`` at least one. Each must be an option."""
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    chosen = set()
    for value in values:
        if isinstance(value, bool):
            raise ValueError("not an option")
        try:
            number = int(str(value).strip())
        except ValueError:
            raise ValueError("not an option") from None
        if not 1 <= number <= len(question.options):
            raise ValueError("not an option")
        chosen.add(number)
    if not chosen or (question.type == "single" and len(chosen) != 1):
        raise ValueError("wrong number of options")
    return sorted(chosen)


def grade(question: Question, chosen: list[int]) -> bool:
    """Right when the chosen options are exactly the answer (all of them, for ``multi``)."""
    return sorted(set(chosen)) == sorted(set(question.answer))


# --- what is stored ----------------------------------------------------------------

@dataclass
class Answer:
    question: str
    chosen: list[int]
    correct: bool
    at: float
    attempt: int | None = None


@dataclass
class Attempt:
    id: int
    subject: str
    topic: str
    questions: list[str]
    started_at: float
    finished_at: float | None = None
    score: int | None = None
    total: int | None = None
    answers: dict[str, Answer] = field(default_factory=dict)

    @property
    def finished(self) -> bool:
        return self.finished_at is not None

    @property
    def started_day(self) -> str:
        return day(self.started_at)

    @property
    def finished_day(self) -> str:
        return day(self.finished_at)

    def pending(self, present: set[str]) -> list[str]:
        """Questions still to answer, in order, among those the content still has."""
        return [q for q in self.questions if q in present and q not in self.answers]


@dataclass
class Snapshot:
    """Every stored row, read at once (a few hundred rows at most)."""
    marks: dict[tuple[str, str, str, str], float] = field(default_factory=dict)
    last: dict[tuple[str, str, str], Answer] = field(default_factory=dict)   # latest answer per question
    attempts: dict[tuple[str, str], list[Attempt]] = field(default_factory=dict)   # oldest first
    activity: dict[tuple[str, str], float] = field(default_factory=dict)   # latest action per topic

    def mark(self, topic: Topic, kind: str, item: str) -> float | None:
        return self.marks.get((topic.subject, topic.id, kind, item))

    def topic_attempts(self, topic: Topic) -> list[Attempt]:
        return self.attempts.get((topic.subject, topic.id), [])


def _attempt(row) -> Attempt:
    try:
        questions = [q for q in json.loads(row["questions"]) if isinstance(q, str)]
    except (TypeError, ValueError):  # silent: a damaged list means no questions; the attempt shows as empty
        questions = []
    return Attempt(row["id"], row["subject"], row["topic"], questions, row["started_at"], row["finished_at"],
                   row["score"], row["total"])


def _answer(row) -> Answer:
    try:
        chosen = [int(n) for n in json.loads(row["chosen"])]
    except (TypeError, ValueError):  # silent: a damaged row counts as no option chosen
        chosen = []
    return Answer(row["question"], chosen, bool(row["correct"]), row["answered_at"], row["attempt"])


class ProgressStore:
    def __init__(self, data_dir: Path | str, clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir)
        self.clock = clock      # LE-09: one clock for every Learn time (AppContext.learn_clock), so tests can move it

    def set_mark(self, subject: str, topic: str, kind: str, item: str, done: bool = True,
                 at: float | None = None) -> None:
        if kind not in MARK_KINDS:
            raise ValueError(f"unknown mark {kind!r}")
        with db.connect(self.data_dir) as conn:
            if done:
                conn.execute("INSERT INTO learn_marks(subject, topic, kind, item, done_at) VALUES (?,?,?,?,?) "
                             "ON CONFLICT(subject, topic, kind, item) DO NOTHING",
                             (subject, topic, kind, item, at or self.clock()))
            else:
                conn.execute("DELETE FROM learn_marks WHERE subject=? AND topic=? AND kind=? AND item=?",
                             (subject, topic, kind, item))

    def record_answer(self, subject: str, topic: str, question: str, chosen: list[int], correct: bool,
                      attempt: int | None = None, at: float | None = None, session: int | None = None) -> Answer:
        answer = Answer(question, list(chosen), correct, at or self.clock(), attempt)
        with db.connect(self.data_dir) as conn:
            conn.execute("INSERT INTO learn_answers(subject, topic, question, chosen, correct, answered_at, attempt, "
                         "session) VALUES (?,?,?,?,?,?,?,?)",
                         (subject, topic, question, json.dumps(answer.chosen), int(correct), answer.at, attempt,
                          session))
        return answer

    # the quiz ---------------------------------------------------------------------

    def start_quiz(self, subject: str, topic: str, questions: list[str]) -> Attempt:
        """A new attempt; an unfinished one of the same topic is left as it was (it shows as not finished)."""
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("INSERT INTO learn_quiz_attempts(subject, topic, questions, started_at) VALUES (?,?,?,?)",
                               (subject, topic, json.dumps(list(questions)), now))
            return Attempt(cur.lastrowid, subject, topic, list(questions), now)

    def attempt(self, subject: str, topic: str, attempt_id: int) -> Attempt | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT * FROM learn_quiz_attempts WHERE id=? AND subject=? AND topic=?",
                               (attempt_id, subject, topic)).fetchone()
            if row is None:
                return None
            found = _attempt(row)
            for a in conn.execute("SELECT * FROM learn_answers WHERE attempt=? ORDER BY answered_at, id", (found.id,)):
                found.answers.setdefault(a["question"], _answer(a))     # the first answer counts
        return found

    def open_attempt(self, subject: str, topic: str) -> Attempt | None:
        """The latest attempt of a topic that is not finished, if any."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT id FROM learn_quiz_attempts WHERE subject=? AND topic=? AND finished_at IS NULL "
                               "ORDER BY started_at DESC, id DESC LIMIT 1", (subject, topic)).fetchone()
        return self.attempt(subject, topic, row["id"]) if row else None

    def answer_quiz(self, attempt: Attempt, question: str, chosen: list[int], correct: bool,
                    present: set[str]) -> Attempt:
        """Store one answer of ``attempt``; when no question the content still has is left, finish it.

        ``present`` is the topic's quiz ids now. A question already answered keeps
        its first answer (a second submit, say from Back, changes nothing)."""
        if question not in attempt.answers and not attempt.finished:
            attempt.answers[question] = self.record_answer(attempt.subject, attempt.topic, question, chosen,
                                                           correct, attempt=attempt.id)
        return self.settle(attempt, present)

    def settle(self, attempt: Attempt, present: set[str]) -> Attempt:
        """Finish ``attempt`` when no question the content still has is left to answer.

        Also runs when the quiz page is shown, so an attempt whose last questions
        were removed from the content does not stay open for ever."""
        if not attempt.finished and not attempt.pending(present):
            counted = [a for q, a in attempt.answers.items() if q in present]
            attempt.finished_at = self.clock()
            attempt.score = sum(1 for a in counted if a.correct)
            attempt.total = len(counted)
            with db.connect(self.data_dir) as conn:
                conn.execute("UPDATE learn_quiz_attempts SET finished_at=?, score=?, total=? WHERE id=?",
                             (attempt.finished_at, attempt.score, attempt.total, attempt.id))
        return attempt

    # reading it all -------------------------------------------------------------------

    def snapshot(self) -> Snapshot:
        snap = Snapshot()

        def touch(subject: str, topic: str, at: float | None) -> None:
            if at and at > snap.activity.get((subject, topic), 0.0):
                snap.activity[(subject, topic)] = at

        with db.connect(self.data_dir) as conn:
            for row in conn.execute("SELECT * FROM learn_marks"):
                snap.marks[(row["subject"], row["topic"], row["kind"], row["item"])] = row["done_at"]
                touch(row["subject"], row["topic"], row["done_at"])
            for row in conn.execute("SELECT * FROM learn_answers ORDER BY answered_at, id"):
                snap.last[(row["subject"], row["topic"], row["question"])] = _answer(row)
                if row["session"] is None:      # LE-20: a session asks around; it does not move "Continue"
                    touch(row["subject"], row["topic"], row["answered_at"])
            for row in conn.execute("SELECT * FROM learn_quiz_attempts ORDER BY started_at, id"):
                found = _attempt(row)
                snap.attempts.setdefault((found.subject, found.topic), []).append(found)
                touch(found.subject, found.topic, found.finished_at or found.started_at)
        return snap

    def topic_snapshot(self, subject: str, topic: str) -> Snapshot:
        """Stored rows for one topic (avoids scanning every topic on part/topic pages)."""
        snap = Snapshot()

        def touch(at: float | None) -> None:
            if at and at > snap.activity.get((subject, topic), 0.0):
                snap.activity[(subject, topic)] = at

        with db.connect(self.data_dir) as conn:
            for row in conn.execute("SELECT kind, item, done_at FROM learn_marks WHERE subject=? AND topic=?",
                                    (subject, topic)):
                snap.marks[(subject, topic, row["kind"], row["item"])] = row["done_at"]
                touch(row["done_at"])
            for row in conn.execute(
                "SELECT question, chosen, correct, answered_at, attempt, session FROM learn_answers "
                "WHERE subject=? AND topic=? ORDER BY answered_at, id",
                (subject, topic),
            ):
                snap.last[(subject, topic, row["question"])] = _answer(row)
                if row["session"] is None:
                    touch(row["answered_at"])
            for row in conn.execute(
                "SELECT * FROM learn_quiz_attempts WHERE subject=? AND topic=? ORDER BY started_at, id",
                (subject, topic),
            ):
                found = _attempt(row)
                snap.attempts.setdefault((subject, topic), []).append(found)
                touch(found.finished_at or found.started_at)
        return snap

    def export(self) -> dict:
        """Every stored row as plain JSON, with readable times. Ids that left the content stay in."""
        with db.connect(self.data_dir) as conn:
            marks = [{"subject": r["subject"], "topic": r["topic"], "kind": r["kind"], "item": r["item"],
                      "done_at": iso(r["done_at"])}
                     for r in conn.execute("SELECT * FROM learn_marks ORDER BY done_at")]
            answers = [{"subject": r["subject"], "topic": r["topic"], "question": r["question"],
                        "chosen": _answer(r).chosen, "correct": bool(r["correct"]),
                        "answered_at": iso(r["answered_at"]), "attempt": r["attempt"], "session": r["session"]}
                       for r in conn.execute("SELECT * FROM learn_answers ORDER BY answered_at, id")]
            attempts = [{"id": r["id"], "subject": r["subject"], "topic": r["topic"],
                         "questions": _attempt(r).questions, "started_at": iso(r["started_at"]),
                         "finished_at": iso(r["finished_at"]), "score": r["score"], "total": r["total"]}
                        for r in conn.execute("SELECT * FROM learn_quiz_attempts ORDER BY started_at, id")]
        return {"format": "baton-learn-progress", "version": 1, "exported_at": iso(self.clock()),
                "marks": marks, "answers": answers, "quiz_attempts": attempts}


# --- what it means for a topic ---------------------------------------------------------

@dataclass
class Unit:
    """One thing to finish in a topic, in study order."""
    kind: str              # part | reading-check | exercise | quiz
    id: str                # part or exercise id; "reading-check"; "quiz"
    title: str
    url: str
    page: str              # the step key of the page it is on (part id, reading-check, exercises, quiz)
    done_at: float | None = None

    @property
    def done(self) -> bool:
        return self.done_at is not None

    @property
    def done_day(self) -> str:
        return day(self.done_at)


@dataclass
class TopicProgress:
    topic: Topic
    units: list[Unit]
    attempts: list[Attempt]            # this topic's quiz attempts, oldest first

    @property
    def done(self) -> int:
        return sum(1 for u in self.units if u.done)

    @property
    def total(self) -> int:
        return len(self.units)

    @property
    def started(self) -> bool:
        return self.done > 0 or bool(self.attempts)

    @property
    def complete(self) -> bool:
        return bool(self.units) and self.done == self.total

    @property
    def next(self) -> Unit | None:
        return next((u for u in self.units if not u.done), None)

    def of_kind(self, kind: str) -> list[Unit]:
        return [u for u in self.units if u.kind == kind]

    def unit(self, kind: str, item: str) -> Unit | None:
        return next((u for u in self.units if u.kind == kind and u.id == item), None)

    def missing_before(self, page: str) -> list[Unit]:
        """Units before the first one on ``page`` that are not done: the soft gate's list."""
        index = next((i for i, u in enumerate(self.units) if u.page == page), None)
        return [u for u in self.units[:index] if not u.done] if index else []

    @property
    def finished_attempts(self) -> list[Attempt]:
        return [a for a in self.attempts if a.finished]

    @property
    def best(self) -> Attempt | None:
        scored = [a for a in self.finished_attempts if a.total]
        return max(scored, key=lambda a: (a.score / a.total, a.finished_at or 0), default=None)


def topic_progress(topic: Topic, snap: Snapshot, titles: dict[str, str]) -> TopicProgress:
    """``titles`` names the reading check and the quiz (the page's UI strings, as for ``learn_pages.steps``)."""
    base = f"/learn/{topic.subject}/{topic.id}"
    units = [Unit("part", p.id, p.title, f"{base}/{p.id}", p.id, snap.mark(topic, "part", p.id))
             for p in topic.parts if isinstance(p, Part)]
    if topic.reading_check:
        units.append(Unit("reading-check", "reading-check", titles["reading-check"], f"{base}/phase/reading-check",
                          "reading-check", snap.mark(topic, "reading-check", "reading-check")))
    for exercise in topic.exercises:
        units.append(Unit("exercise", exercise.id, exercise.title, f"{base}/phase/exercises#{exercise.id}",
                          "exercises", snap.mark(topic, "exercise", exercise.id)))
    attempts = snap.topic_attempts(topic)
    if topic.quiz:
        finished = [a.finished_at for a in attempts if a.finished]
        units.append(Unit("quiz", "quiz", titles["quiz"], f"{base}/phase/quiz", "quiz",
                          min(finished) if finished else None))
    return TopicProgress(topic, units, attempts)


def course_progress(course: Course, snap: Snapshot, titles: dict[str, str]) -> dict[tuple[str, str], TopicProgress]:
    return {(t.subject, t.id): topic_progress(t, snap, titles) for t in course.topics()}


def continue_unit(course: Course, snap: Snapshot,
                  progress: dict[tuple[str, str], TopicProgress]) -> tuple[Topic, Unit] | None:
    """Where to go on: the next unit of the topic studied last, if it has one left;
    else of the first topic, in course order, that is not finished. Topics marked
    ``planned`` or ``done`` in the content are skipped."""
    open_topics = [p for p in (progress[(t.subject, t.id)] for t in course.topics())
                   if p.topic.status not in SKIPPED_STATUSES and p.next is not None]
    if not open_topics:
        return None
    latest = max(open_topics, key=lambda p: snap.activity.get((p.topic.subject, p.topic.id), 0.0))
    chosen = latest if snap.activity.get((latest.topic.subject, latest.topic.id)) else open_topics[0]
    return chosen.topic, chosen.next
