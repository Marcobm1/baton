"""Learn section (LE-13): seen and demonstrated, the two numbers of every ring and bar.

The rule is docs/learn-redesign.md, "Progress: seen and demonstrated", and it lives
in one pure function per level, so every page shows the same number:

- ``topic_score``: a topic is 100 points. Theory 40, by the share of its check
  questions answered right (the latest answer to each); the reading check 20 once a
  correction came back; exercises 20, by the share with a correction; the quiz 20
  when its best finished attempt scored 80 % or more. A phase the topic lacks gives
  its points to the others in proportion to theirs. Seen is the share of its
  written parts marked as read at their stop.
- ``subject_score``: the mean of its topics. A planned topic (no content yet) counts
  as 0 while ``COUNT_PLANNED_TOPICS`` is on, so the number is honest about the whole
  subject; Marco may switch it off and take the mean of the topics with content only.

``topic_evidence`` gathers what a topic holds and what he did from the stored rows
(``learn_progress.Snapshot`` and the corrected submissions of ``learn_correct``); the
two functions above never read anything. Nothing here locks a page: the numbers
only say what is missing.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .learn_pages import PHASES, written_parts
from .learn_progress import Snapshot
from .learning import Course, Topic

# Marco may change this (docs/learn-redesign.md): True counts a planned topic as 0 in its
# subject's numbers; False takes the mean over the topics with content only.
COUNT_PLANNED_TOPICS = True

# Points of each phase in a topic with all four, in study order.
WEIGHTS = {"theory": 40, "reading-check": 20, "exercises": 20, "quiz": 20}
# The quiz counts from this share of right answers in one finished attempt (80 %).
QUIZ_PASS = (80, 100)


@dataclass(frozen=True)
class TopicEvidence:
    """What a topic has and what he produced in it. Counts only, so tests can build it by hand."""
    parts: int = 0                         # written parts
    parts_read: int = 0
    checks: int = 0                        # check questions in its written parts
    checks_right: int = 0                  # ... whose latest answer is right
    reading_check: bool = False            # the topic has one
    reading_check_corrected: bool = False  # a correction came back
    exercises: int = 0
    exercises_corrected: int = 0
    quiz: bool = False                     # the topic has one
    quiz_best: tuple[int, int] | None = None   # (right, asked) of the best finished attempt


@dataclass(frozen=True)
class TopicScore:
    demonstrated: float                    # 0..100
    seen: float                            # 0..100
    shares: dict[str, float | None]        # phase -> 0..1 of its points earned; None: the topic lacks it
    weights: dict[str, float]              # phase -> its points after the missing phases gave theirs away


@dataclass(frozen=True)
class SubjectScore:
    demonstrated: float                    # 0..100
    seen: float                            # 0..100
    with_content: int                      # topics with content ...
    topics: int                            # ... of all its topics, planned ones too


def _share(done: int, total: int) -> float:
    return min(max(done, 0), total) / total if total else 0.0


def quiz_passed(best: tuple[int, int] | None) -> bool:
    """80 % or more right in one finished attempt (compared in whole numbers: 79 % is not 80 %)."""
    if not best or best[1] <= 0:
        return False
    right, asked = best
    return right * QUIZ_PASS[1] >= QUIZ_PASS[0] * asked


def topic_score(e: TopicEvidence) -> TopicScore:
    """The rule for one topic. A phase is missing when the topic gives nothing to demonstrate in
    it: no check question (theory), no reading check, no exercise, no quiz."""
    shares: dict[str, float | None] = {
        "theory": _share(e.checks_right, e.checks) if e.checks else None,
        "reading-check": (1.0 if e.reading_check_corrected else 0.0) if e.reading_check else None,
        "exercises": _share(e.exercises_corrected, e.exercises) if e.exercises else None,
        "quiz": (1.0 if quiz_passed(e.quiz_best) else 0.0) if e.quiz else None,
    }
    present = sum(WEIGHTS[p] for p in PHASES if shares[p] is not None)
    # The missing phases' points go to the others in proportion: scale the present ones to 100.
    weights = {p: (100 * WEIGHTS[p] / present if present and shares[p] is not None else 0.0) for p in PHASES}
    demonstrated = sum(weights[p] * (shares[p] or 0.0) for p in PHASES)
    seen = 100 * _share(e.parts_read, e.parts)
    return TopicScore(round(demonstrated, 4), round(seen, 4), shares, weights)


def subject_score(topics: Iterable[TopicScore | None], count_planned: bool | None = None) -> SubjectScore:
    """The mean of a subject's topics, in its order; ``None`` stands for a planned topic.

    ``count_planned`` defaults to ``COUNT_PLANNED_TOPICS`` (read when called, so it can be changed)."""
    count = COUNT_PLANNED_TOPICS if count_planned is None else count_planned
    items = list(topics)
    written = [s for s in items if s is not None]
    counted = len(items) if count else len(written)
    if not counted:
        return SubjectScore(0.0, 0.0, len(written), len(items))
    demonstrated = sum(s.demonstrated for s in written) / counted
    seen = sum(s.seen for s in written) / counted
    return SubjectScore(round(demonstrated, 4), round(seen, 4), len(written), len(items))


def shown(value: float) -> int:
    """A share as the whole percentage shown: rounded down, so 100 % only when all is done."""
    return int(value + 1e-9)


# --- from the stored rows ------------------------------------------------------------------

def corrected_keys(submissions: Iterable) -> set[tuple[str, str, str, str]]:
    """``(subject, topic, kind, item)`` of every statement with at least one corrected attempt."""
    return {(s.subject, s.topic, s.kind, s.item) for s in submissions if s.state == "corrected"}


def topic_evidence(topic: Topic, snap: Snapshot, corrected: set[tuple[str, str, str, str]]) -> TopicEvidence:
    parts = written_parts(topic)
    checks = [q for p in parts for q in p.checks]
    right = 0
    for question in checks:
        last = snap.last.get((topic.subject, topic.id, question.id))
        if last is not None and last.correct:
            right += 1
    finished = [a for a in snap.topic_attempts(topic) if a.finished and a.total]
    best = max(finished, key=lambda a: (a.score or 0) / a.total, default=None)
    return TopicEvidence(
        parts=len(parts), parts_read=sum(1 for p in parts if snap.mark(topic, "part", p.id)),
        checks=len(checks), checks_right=right,
        reading_check=topic.reading_check is not None,
        reading_check_corrected=(topic.subject, topic.id, "reading-check", "reading-check") in corrected,
        exercises=len(topic.exercises),
        exercises_corrected=sum(1 for x in topic.exercises if (topic.subject, topic.id, "exercise", x.id) in corrected),
        quiz=bool(topic.quiz), quiz_best=(best.score or 0, best.total) if best else None)


def course_evidence(course: Course, snap: Snapshot,
                    corrected: set[tuple[str, str, str, str]]) -> dict[tuple[str, str], TopicEvidence]:
    return {(t.subject, t.id): topic_evidence(t, snap, corrected) for t in course.topics()}


def course_scores(evidence: dict[tuple[str, str], TopicEvidence]) -> dict[tuple[str, str], TopicScore]:
    return {key: topic_score(found) for key, found in evidence.items()}
