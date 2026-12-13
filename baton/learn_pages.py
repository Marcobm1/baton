"""Learn section (LE-02): which course the pages show, and the order of a topic's steps.

``CourseCache`` holds the course read from ``BATON_LEARNING_DIR`` and reads it
again only when a file in the folder changed (its names, sizes and modification
times), checked at most every ``check_every`` seconds. Reading a real course
(six subjects, parts of 500 lines) takes about 0.4 s, too slow for every page,
and Marco edits the content while Huo runs, so a cache that never refreshes would
show old text. Nothing here writes to the folder.

A topic is studied as one sequence of steps (docs/learning.md): every part, then
the reading check, the exercises and the quiz. The pages walk it with
previous/next.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .learning import Course, Part, Topic, load_course

PHASES = ("theory", "reading-check", "exercises", "quiz")
# Shown when a course could not be read at all, and on top of /learn otherwise.
FIRST_PROBLEMS = 5


def usable(course: Course) -> bool:
    """``course.yml`` was read: there is something to show, even with problems elsewhere."""
    return bool(course.title or course.subjects)


def _signature(root: Path) -> tuple:
    """Names, sizes and modification times of every file, skipping hidden folders (.git)."""
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            try:
                info = os.stat(os.path.join(folder, name))
            except OSError:  # silent: a file removed while walking; the next check sees it gone
                continue
            found.append((folder, name, info.st_size, info.st_mtime_ns))
    return tuple(found)


class CourseCache:
    def __init__(self, folder: str, *, check_every: float = 2.0,
                 loader: Callable[[str], Course] = load_course):
        self.folder = (folder or "").strip()
        self.check_every = check_every
        self._loader = loader
        self._lock = threading.Lock()
        self._course: Course | None = None
        self._signature: tuple | None = None
        self._checked = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.folder)

    def in_nav(self) -> bool:
        """The "Learn" entry: the setting is set and the course loads. Cheap, runs on every page.

        Before the first read it only asks whether ``course.yml`` exists."""
        if not self.enabled:
            return False
        if self._course is not None:
            return usable(self._course)
        try:
            return (Path(self.folder) / "course.yml").is_file()
        except OSError:  # silent: an unreadable path is "not loaded"; /learn says why
            return False

    def get(self) -> Course | None:
        """The course, read again when a file changed. ``None`` when the setting is unset."""
        if not self.enabled:
            return None
        with self._lock:
            now = time.monotonic()
            if self._course is not None and now - self._checked < self.check_every:
                return self._course
            root = Path(self.folder)
            signature = _signature(root) if root.is_dir() else None
            if self._course is None or signature != self._signature:
                self._course = self._loader(self.folder)
                self._signature = signature
            self._checked = now
            return self._course


# --- where things are ---------------------------------------------------------

def topic_url(topic: Topic) -> str:
    return f"/learn/{topic.subject}/{topic.id}"


@dataclass
class Step:
    """One stop in a topic: a part, or one of the three phases after the theory."""
    phase: str              # theory | reading-check | exercises | quiz
    key: str                # the part id, or the phase name
    title: str
    url: str
    number: int = 0         # parts only: 1-based among the written parts
    part: Part | None = field(default=None, repr=False)


def steps(topic: Topic, titles: dict[str, str]) -> list[Step]:
    """Every step of a topic in study order; planned parts have no page and are skipped.

    ``titles`` names the three phases after the theory (the page's UI strings)."""
    base = topic_url(topic)
    out = [Step("theory", p.id, p.title, f"{base}/{p.id}", n, p)
           for n, p in enumerate((p for p in topic.parts if isinstance(p, Part)), 1)]
    if topic.reading_check:
        out.append(Step("reading-check", "reading-check", titles["reading-check"], f"{base}/phase/reading-check"))
    if topic.exercises:
        out.append(Step("exercises", "exercises", titles["exercises"], f"{base}/phase/exercises"))
    if topic.quiz:
        out.append(Step("quiz", "quiz", titles["quiz"], f"{base}/phase/quiz"))
    return out


def neighbours(all_steps: list[Step], key: str) -> tuple[Step | None, Step | None]:
    index = next((i for i, s in enumerate(all_steps) if s.key == key), None)
    if index is None:
        return None, None
    return (all_steps[index - 1] if index > 0 else None,
            all_steps[index + 1] if index + 1 < len(all_steps) else None)


def continue_topic(course: Course) -> Topic | None:
    """Where to continue. For now the first topic that is not planned (LE-04 adds progress)."""
    return next((t for t in course.topics() if t.status != "planned"), None)


def written_parts(topic: Topic) -> list[Part]:
    return [p for p in topic.parts if isinstance(p, Part)]
