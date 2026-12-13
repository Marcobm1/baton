"""Learn section (LE-12): what the overview (/learn) shows, as plain data for its template.

"Home, top to bottom" in docs/learn-redesign.md: the card to continue where he left
off, with the topic's four phases as a bar; today's review and this week's study
time (``learn_time``); then every subject as a card with its ring.

``subject_ring`` is the one place that decides a subject's number. Until LE-13 it
is the number /learn showed before (steps done over steps in all, over the topics
with content); LE-13 replaces that function with "demonstrated" and "seen".
"""

from __future__ import annotations

from dataclasses import dataclass

from .learn_pages import PHASES, written_parts
from .learn_progress import TopicProgress, Unit
from .learning import Subject, Topic

# A unit's kind -> the phase it belongs to.
UNIT_PHASE = {"part": "theory", "reading-check": "reading-check", "exercise": "exercises", "quiz": "quiz"}
# Subjects that cannot be started yet, whatever their topics hold.
NOT_STARTABLE = ("planned", "blocked")


@dataclass
class PhaseBar:
    """One of the four segments: how much of a phase is done. ``total`` 0: the topic has none."""
    key: str
    title: str
    done: int
    total: int

    @property
    def percent(self) -> float:
        return round(100 * self.done / self.total, 1) if self.total else 0.0


@dataclass
class ContinueCard:
    topic: Topic
    subject: Subject
    unit: Unit
    started: bool                  # the topic was started: "continue", not "start"
    phases: list[PhaseBar]
    phase_number: int              # 1..4, the phase the unit is in
    part_number: int = 0           # for a part: n of m, and its minutes
    parts_total: int = 0
    minutes: int | None = None

    @property
    def phase(self) -> PhaseBar:
        return self.phases[self.phase_number - 1]


def phase_bars(progress: TopicProgress, titles: dict[str, str]) -> list[PhaseBar]:
    """The topic's four phases with what is done of each, in study order."""
    bars = []
    for phase in PHASES:
        units = [u for u in progress.units if UNIT_PHASE[u.kind] == phase]
        bars.append(PhaseBar(phase, titles[phase], sum(1 for u in units if u.done), len(units)))
    return bars


def continue_card(subject: Subject, topic: Topic, unit: Unit, progress: TopicProgress,
                  titles: dict[str, str]) -> ContinueCard:
    """``titles`` names the four phases in the UI language (theory, reading-check, exercises, quiz)."""
    phases = phase_bars(progress, titles)
    card = ContinueCard(topic, subject, unit, progress.started, phases, PHASES.index(UNIT_PHASE[unit.kind]) + 1)
    if unit.kind == "part":
        parts = written_parts(topic)
        number = next((i for i, p in enumerate(parts, 1) if p.id == unit.id), 0)
        card.part_number, card.parts_total = number, len(parts)
        card.minutes = parts[number - 1].minutes if number else None
    return card


@dataclass
class Segment:
    """One topic of a subject card: how much of it is done; a planned topic has no content yet."""
    title: str
    percent: float
    planned: bool


@dataclass
class SubjectRing:
    percent: int | None            # None: the subject cannot start yet (a dash, no number)
    startable: bool
    with_content: int              # topics with content ...
    topics: int                    # ... of all its topics, planned ones too
    segments: list[Segment]


def subject_ring(subject: Subject, progress: dict[tuple[str, str], TopicProgress]) -> SubjectRing:
    """The ring and the topic segments of a subject card.

    The number, until LE-13: steps done over steps in all, over the topics with
    content (``learn_progress``). A subject that is planned or blocked, or has no
    topic with content, cannot start yet: no number and no segments."""
    written = [t for t in subject.topics if isinstance(t, Topic)]
    found = [progress[(subject.id, t.id)] for t in written if (subject.id, t.id) in progress]
    done, total = sum(p.done for p in found), sum(p.total for p in found)
    startable = subject.status not in NOT_STARTABLE and bool(written)
    if not startable:
        return SubjectRing(None, False, len(written), len(subject.topics), [])
    segments = []
    for topic in subject.topics:
        if isinstance(topic, Topic):
            p = progress.get((subject.id, topic.id))
            share = round(100 * p.done / p.total, 1) if p and p.total else 0.0
            segments.append(Segment(topic.title, share, False))
        else:
            segments.append(Segment(topic.title, 0.0, True))
    percent = round(100 * done / total) if total else 0
    return SubjectRing(percent, True, len(written), len(subject.topics), segments)
