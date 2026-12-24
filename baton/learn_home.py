"""Learn section (LE-12): what the overview (/learn) shows, as plain data for its template.

"Home, top to bottom" in docs/learn-redesign.md: the card to continue where he left
off, with the topic's four phases as a bar; today's review and this week's study
time (``learn_time``); then every subject as a card with its ring.

LE-13: a subject's ring and the subject page's path of topics take their numbers
from ``learn_mastery`` (seen and demonstrated), never from steps done.
"""

from __future__ import annotations

from dataclasses import dataclass

from .learn_mastery import SubjectScore, TopicEvidence, TopicScore, shown, subject_score
from .learn_pages import PHASES, written_parts
from .learn_progress import SKIPPED_STATUSES, Snapshot, TopicProgress, Unit
from .learn_steps import Next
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
    section: Next | None = None    # LE-21: the section of the part he goes on with, when it has several

    @property
    def phase(self) -> PhaseBar:
        return self.phases[self.phase_number - 1]

    @property
    def url(self) -> str:
        return f"{self.unit.url}#{self.section.anchor}" if self.section and self.section.anchor else self.unit.url


def phase_bars(progress: TopicProgress, titles: dict[str, str]) -> list[PhaseBar]:
    """The topic's four phases with what is done of each, in study order."""
    bars = []
    for phase in PHASES:
        units = [u for u in progress.units if UNIT_PHASE[u.kind] == phase]
        bars.append(PhaseBar(phase, titles[phase], sum(1 for u in units if u.done), len(units)))
    return bars


def continue_card(subject: Subject, topic: Topic, unit: Unit, progress: TopicProgress,
                  titles: dict[str, str], section: Next | None = None) -> ContinueCard:
    """``titles`` names the four phases in the UI language (theory, reading-check, exercises, quiz);
    ``section`` is where he goes on inside it, when the unit is a part."""
    phases = phase_bars(progress, titles)
    card = ContinueCard(topic, subject, unit, progress.started, phases, PHASES.index(UNIT_PHASE[unit.kind]) + 1)
    if unit.kind == "part":
        parts = written_parts(topic)
        number = next((i for i, p in enumerate(parts, 1) if p.id == unit.id), 0)
        card.part_number, card.parts_total = number, len(parts)
        card.minutes = parts[number - 1].minutes if number else None
        card.section = section
    return card


@dataclass
class Segment:
    """One topic of a subject card: its demonstrated share; a planned topic has no content yet."""
    title: str
    percent: float
    planned: bool


@dataclass
class SubjectRing:
    percent: int | None            # demonstrated, shown; None: the subject cannot start yet (a dash, no number)
    seen: int                      # seen, shown
    startable: bool
    with_content: int              # topics with content ...
    topics: int                    # ... of all its topics, planned ones too
    segments: list[Segment]


Scores = dict[tuple[str, str], TopicScore]


def subject_numbers(subject: Subject, scores: Scores) -> SubjectScore:
    """The subject's two numbers (``learn_mastery.subject_score``) over its topics in order."""
    return subject_score(scores.get((subject.id, t.id)) if isinstance(t, Topic) else None for t in subject.topics)


def subject_ring(subject: Subject, scores: Scores) -> SubjectRing:
    """The ring and the topic segments of a subject card (LE-13: demonstrated over seen).

    A subject that is planned or blocked, or has no topic with content, cannot start
    yet: no number and no segments (LE-12)."""
    numbers = subject_numbers(subject, scores)
    startable = subject.status not in NOT_STARTABLE and numbers.with_content > 0
    if not startable:
        return SubjectRing(None, 0, False, numbers.with_content, numbers.topics, [])
    segments = []
    for topic in subject.topics:
        score = scores.get((subject.id, topic.id)) if isinstance(topic, Topic) else None
        segments.append(Segment(topic.title, round(score.demonstrated, 1) if score else 0.0, score is None))
    return SubjectRing(shown(numbers.demonstrated), shown(numbers.seen), True, numbers.with_content,
                       numbers.topics, segments)


# --- the subject page (LE-13) ---------------------------------------------------------------

@dataclass
class PhaseRow:
    """One of the current topic's four phases, with what he did in it."""
    key: str
    title: str
    url: str                       # "" when the topic lacks it
    share: float | None            # 0..1 of its points earned; None: the topic lacks it


@dataclass
class PathTopic:
    title: str
    url: str = ""                  # "" for a planned topic
    planned: bool = False
    demonstrated: int = 0
    seen: int = 0
    complete: bool = False         # every point of it demonstrated
    current: bool = False
    due: int = 0                   # its questions due for review today
    evidence: TopicEvidence | None = None
    sent: dict[str, int] | None = None   # "reading-check" / "exercises" -> statements sent, corrected or not
    phases: list[PhaseRow] | None = None  # the current topic only


def current_topic(subject: Subject, snap: Snapshot, progress: dict[tuple[str, str], TopicProgress]) -> Topic | None:
    """The topic the path opens: the one of this subject studied last that still has a step
    open, else its first open topic (as ``learn_progress.continue_unit``, inside one subject)."""
    open_topics = [progress[(subject.id, t.id)] for t in subject.topics
                   if isinstance(t, Topic) and (subject.id, t.id) in progress]
    open_topics = [p for p in open_topics if p.topic.status not in SKIPPED_STATUSES and p.next is not None]
    if not open_topics:
        return None
    latest = max(open_topics, key=lambda p: snap.activity.get((subject.id, p.topic.id), 0.0))
    return (latest if snap.activity.get((subject.id, latest.topic.id)) else open_topics[0]).topic


def subject_path(subject: Subject, scores: Scores, evidence: dict[tuple[str, str], TopicEvidence],
                 current: Topic | None, due: dict[tuple[str, str], int], sent: set[tuple[str, str, str, str]],
                 phase_urls: dict[str, str], titles: dict[str, str]) -> list[PathTopic]:
    """The path of topics, in order. ``phase_urls`` are the current topic's phase addresses
    ("" for a phase it lacks); ``sent`` the statements with any attempt sent."""
    out = []
    for topic in subject.topics:
        if not isinstance(topic, Topic):
            out.append(PathTopic(topic.title, planned=True))
            continue
        key = (subject.id, topic.id)
        score, found = scores[key], evidence[key]
        item = PathTopic(topic.title, f"/learn/{subject.id}/{topic.id}", demonstrated=shown(score.demonstrated),
                         seen=shown(score.seen), complete=shown(score.demonstrated) == 100,
                         current=current is not None and topic.id == current.id, due=due.get(key, 0),
                         evidence=found)
        if item.current:
            item.sent = {
                "reading-check": int((subject.id, topic.id, "reading-check", "reading-check") in sent),
                "exercises": sum(1 for x in topic.exercises if (subject.id, topic.id, "exercise", x.id) in sent)}
            item.phases = [PhaseRow(p, titles[p], phase_urls.get(p, ""), score.shares[p]) for p in PHASES]
        out.append(item)
    return out
