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

The library (LE-03) has five lists, ``LIBRARY_KINDS``. ``citations`` says which
topics and parts cite each entry, ``library_rows`` and ``Filters`` build a list page
and filter it. The filter runs here (a form without scripts) and in
``static/learn.js`` (as you type) on the same normalised text, ``search_text``.
"""

from __future__ import annotations

import os
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .learning import (LIBRARY_PRIORITIES, PAPER_KINDS, PAPER_STATUSES, Course, Entry, Part, Reference, Term, Topic,
                       load_course)

PHASES = ("theory", "reading-check", "exercises", "quiz")
# Shown when a course could not be read at all, and on top of /learn otherwise.
FIRST_PROBLEMS = 5


def usable(course: Course) -> bool:
    """``course.yml`` was read: there is something to show, even with problems elsewhere."""
    return bool(course.title or course.subjects)


_COURSE_ROOT_FILES = ("course.yml", "requirements-run.txt")
_COURSE_DIRS = ("library", "subjects")


def _scan_dir(folder: Path, found: list[tuple[str, str, int, int]]) -> None:
    """Recursively collect (folder, name, size, mtime_ns) via os.scandir, skipping hidden entries."""
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name)
    except OSError:  # silent: folder removed or unreadable while scanning; next check sees it
        return
    folder_str = str(folder)
    subdirs: list[Path] = []
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_dir(follow_symlinks=False):
                subdirs.append(Path(entry.path))
                continue
            info = entry.stat(follow_symlinks=True)
        except OSError:  # silent: a file removed while walking; the next check sees it gone
            continue
        found.append((folder_str, entry.name, info.st_size, info.st_mtime_ns))
    for sub in subdirs:
        _scan_dir(sub, found)


def _signature(root: Path) -> tuple:
    """Names, sizes and modification times of course inputs (course.yml, library/, subjects/)."""
    found: list[tuple[str, str, int, int]] = []
    root_str = str(root)
    for name in _COURSE_ROOT_FILES:
        path = root / name
        try:
            info = os.stat(path)
        except OSError:  # silent: optional file (e.g. requirements-run.txt) may not exist
            continue
        found.append((root_str, name, info.st_size, info.st_mtime_ns))
    for sub in _COURSE_DIRS:
        sub_path = root / sub
        if sub_path.is_dir():
            _scan_dir(sub_path, found)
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
                if self._loader is load_course:
                    self._course = load_course(self.folder, check_warnings=False)
                else:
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


def written_parts(topic: Topic) -> list[Part]:
    return [p for p in topic.parts if isinstance(p, Part)]


# --- the library (LE-03) --------------------------------------------------------

LIBRARY_KINDS = ("glossary", "papers", "videos", "tools", "resources")
# The kind a reference names -> the list it lives in; any other kind is a resource.
_LIST_OF = {"": "glossary", "paper": "papers", "video": "videos", "tool": "tools"}


def library_list(ref_kind: str) -> str:
    return _LIST_OF.get(ref_kind, "resources")


def library_url(ref_kind: str, entry_id: str) -> str:
    """``[[id]]`` -> /learn/library/glossary/id; ``[[book:x]]`` -> /learn/library/resources/x."""
    return f"/learn/library/{library_list(ref_kind)}/{entry_id}"


def kind_entries(course: Course, kind: str) -> list[Entry]:
    library = course.library
    return {"papers": library.papers, "videos": library.videos, "tools": library.tools,
            "resources": library.resources}.get(kind, [])


def search_text(*values: Any) -> str:
    """Lower case without accents, so "atencion" finds "atención" on a phone keyboard.

    ``static/learn.js`` folds the typed text the same way (NFD, drop the marks,
    lower case) and looks for every word in this text."""
    words = []
    for value in values:
        if isinstance(value, dict):
            words.append(search_text(*value.values()))
        elif isinstance(value, (list, tuple)):
            words.append(search_text(*value))
        elif value is not None and value != "":
            words.append(str(value))
    folded = unicodedata.normalize("NFD", " ".join(words))
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).lower().split())


def term_names(term: Term, language: str) -> tuple[str, str]:
    """The name in the course's language first, the other one second ("" when they are the same)."""
    first, second = (term.es, term.en) if language.lower().startswith("es") else (term.en, term.es)
    first = first or second or term.id
    return first, ("" if second.casefold() == first.casefold() else second)


def term_language(language: str) -> tuple[str, str]:
    """The ``lang`` of the first and second name of ``term_names``."""
    return ("es", "en") if language.lower().startswith("es") else ("en", "es")


@dataclass
class Citation:
    """A topic (or a subject, for its book) that cites an entry, and where in it."""
    title: str
    url: str
    subject: str = ""                                      # the topic's subject title
    places: list[tuple[str, str]] = field(default_factory=list)   # (title, url) of parts and phases
    book_of_subject: bool = False


def citations(course: Course, titles: dict[str, str]) -> dict[tuple[str, str], list[Citation]]:
    """(reference kind, id) -> who cites it, in course order. ``titles`` names the phases (see ``steps``).

    A citation in topic.yml ``resources`` is the topic itself; one in a part, the
    reading check, the exercises or the quiz terms adds that place under the topic."""
    cache_key = ("citations", titles.get("reading-check", ""), titles.get("exercises", ""), titles.get("quiz", ""))
    cached = course._derived.get(cache_key)
    if cached is not None:
        return cached
    found: dict[tuple[str, str], dict[str, Citation]] = {}

    def cite(ref: Reference, who: Citation, place: tuple[str, str] | None = None) -> None:
        cited = found.setdefault((ref.kind, ref.id), {}).setdefault(who.url, who)
        if place and place not in cited.places:
            cited.places.append(place)

    for subject in course.subjects:
        if subject.book:
            cite(subject.book, Citation(subject.title, f"/learn/{subject.id}", book_of_subject=True))
        for topic in subject.topics:
            if not isinstance(topic, Topic):
                continue
            base = topic_url(topic)

            def who(t=topic, s=subject, base=base) -> Citation:
                return Citation(t.title, base, s.title)

            for ref in topic.resources:
                cite(ref, who())
            for part in written_parts(topic):
                for ref in part.references:
                    cite(ref, who(), (part.title, f"{base}/{part.id}"))
            if topic.reading_check:
                for ref in topic.reading_check.references:
                    cite(ref, who(), (titles["reading-check"], f"{base}/phase/reading-check"))
            for exercise in topic.exercises:
                for ref in exercise.references:
                    cite(ref, who(), (titles["exercises"], f"{base}/phase/exercises"))
            for question in topic.quiz:
                for term in question.terms:
                    cite(Reference("", term), who(), (titles["quiz"], f"{base}/phase/quiz"))
    result = {key: list(by_url.values()) for key, by_url in found.items()}
    course._derived[cache_key] = result
    return result


def topic_resources(course: Course, topic: Topic) -> list[tuple[Reference, Entry]]:
    """The library entries of a topic: topic.yml ``resources`` first, then what its text cites.

    Glossary terms are not resources (they have their popovers); each entry once."""
    cache_key = ("topic_resources", topic.subject, topic.id)
    cached = course._derived.get(cache_key)
    if cached is not None:
        return cached
    out: list[tuple[Reference, Entry]] = []
    seen: set[tuple[str, str]] = set()
    for ref in topic.references():
        if not ref.kind or (ref.kind, ref.id) in seen:
            continue
        found = course.library.find(ref.kind, ref.id)
        if isinstance(found, Entry):
            seen.add((ref.kind, ref.id))
            out.append((ref, found))
    course._derived[cache_key] = out
    return out


# Filters a list offers, by the fields its entries have. Papers: the values the format
# names; resources: their own kinds; any list with ``priority`` gets a priority filter.
# A filter with no value in the data is not shown.
FILTER_FIELDS = {
    "highlights": ("priority", "kind"),
    "papers": ("priority", "kind", "status", "challenge_day"),
    "videos": ("priority",),
    "tools": ("priority",),
    "resources": ("priority", "kind"),
}
IN_CHALLENGE = "yes"      # challenge_day: any day
_PRIORITY_RANK = {name: i for i, name in enumerate(LIBRARY_PRIORITIES)}
_HIGHLIGHT_KIND_RANK = {
    name: i for i, name in enumerate(
        ("course", "book", "paper", "tool", "video", "standard", "guide", "site", "certification",
         "community", "talk", "event", "dataset", "code", "docs", "incident", "job")
    )
}


@dataclass
class Row:
    """One line of a library list."""
    id: str
    title: str
    url: str
    search: str
    facets: dict[str, str]
    term: Term | None = None
    entry: Entry | None = None

    @property
    def key(self) -> tuple[str, str]:
        """Unique key in a list (two resources of different kinds may share an id)."""
        return (self.entry.kind if self.entry is not None else "", self.id)


@dataclass
class RowGroup:
    """One priority tier of a library list (high, medium, or low/reference)."""
    key: str
    rows: list[tuple[Row, bool]]
    total: int
    shown: int
    collapsed: bool = False


def _facet(value: Any) -> str:
    return "" if value is None or isinstance(value, (dict, list)) else str(value)


def _entry_priority(entry: Entry) -> str:
    value = entry.fields.get("priority")
    return value if value in _PRIORITY_RANK else ""


def _entry_search(entry: Entry) -> str:
    f = entry.fields
    return search_text(entry.title, entry.id, f.get("authors"), f.get("author"), f.get("tags"),
                       f.get("keywords"), f.get("what"), f.get("topics"))


def library_rows(course: Course, kind: str) -> list[Row]:
    """The rows of one list. The glossary in alphabetical order of the shown name;
    highlights by priority then study kind; the rest as written."""
    cache_key = ("library_rows", kind, course.language)
    cached = course._derived.get(cache_key)
    if cached is not None:
        return cached
    if kind == "glossary":
        rows = []
        for term in course.library.glossary.values():
            first, _ = term_names(term, course.language)
            rows.append(Row(term.id, first, library_url("", term.id), search_text(term.es, term.en, term.id),
                            {}, term=term))
        out = sorted(rows, key=lambda r: (search_text(r.title), r.id))
    elif kind == "highlights":
        entries = list(course.library.resources) + list(course.library.papers) + list(course.library.tools) + list(
            course.library.videos)
        picked = [(i, e, _entry_priority(e)) for i, e in enumerate(entries) if _entry_priority(e) in ("high", "medium")]
        picked.sort(key=lambda item: (_PRIORITY_RANK[item[2]], _HIGHLIGHT_KIND_RANK.get(item[1].kind, 99), item[0]))
        out = [
            Row(entry.id, entry.title, library_url(entry.kind, entry.id), _entry_search(entry),
                {"priority": prio, "kind": entry.kind}, entry=entry)
            for _, entry, prio in picked
        ]
    else:
        entries = kind_entries(course, kind)
        has_priority = any(_entry_priority(e) for e in entries)
        out = []
        for entry in entries:
            f = entry.fields
            facets = {name: _facet(f.get(name)) for name in FILTER_FIELDS.get(kind, ())}
            if kind == "resources":
                facets["kind"] = entry.kind
            if "priority" in facets:
                facets["priority"] = (_entry_priority(entry) or "low") if has_priority else ""
            out.append(Row(entry.id, entry.title, library_url(entry.kind, entry.id), _entry_search(entry),
                           facets, entry=entry))
    course._derived[cache_key] = out
    return out


def library_groups(kind: str, kept_rows: list[tuple[Row, bool]], *, active_filter: bool) -> list[RowGroup]:
    """Group a list by priority tier when its entries use ``priority``, else return ``[]`` (flat list).

    The reference tier (``low`` or unset) starts folded unless a filter is active so the
    important study items stay at the top and reference material stays out of the way."""
    if kind == "glossary" or not any(row.facets.get("priority") for row, _ in kept_rows):
        return []
    tiers = ("high", "medium") if kind == "highlights" else LIBRARY_PRIORITIES
    buckets: dict[str, list[tuple[Row, bool]]] = {tier: [] for tier in tiers}
    for row, keep in kept_rows:
        tier = row.facets.get("priority") or "low"
        if tier in buckets:
            buckets[tier].append((row, keep))
    groups = []
    for tier in tiers:
        items = buckets[tier]
        if not items:
            continue
        shown = sum(1 for _, keep in items if keep)
        groups.append(RowGroup(tier, items, len(items), shown, collapsed=(tier == "low" and not active_filter)))
    return groups


def _day_order(value: str) -> tuple:
    return (0, int(value), "") if value.isdigit() else (1, 0, value)


@dataclass
class Filters:
    """What the list's form asks for: the text and one value per field (``""`` is any)."""
    text: str = ""
    chosen: dict[str, str] = field(default_factory=dict)
    _words_cache: tuple[str, list[str]] | None = field(default=None, init=False, repr=False, compare=False)

    @property
    def active(self) -> bool:
        return bool(self.words or any(self.chosen.values()))

    @property
    def words(self) -> list[str]:
        cached = self._words_cache
        if cached is not None and cached[0] == self.text:
            return cached[1]
        words = search_text(self.text).split()
        self._words_cache = (self.text, words)
        return words

    def keeps(self, row: Row) -> bool:
        words = self.words
        if words and any(word not in row.search for word in words):
            return False
        for name, wanted in self.chosen.items():
            have = row.facets.get(name, "")
            if not wanted:
                continue
            if name == "challenge_day" and wanted == IN_CHALLENGE:
                if not have:
                    return False
            elif have != wanted:
                return False
        return True

    def apply(self, rows: Iterable[Row]) -> list[Row]:
        return [r for r in rows if self.keeps(r)]


def filter_options(kind: str, rows: list[Row]) -> dict[str, list[str]]:
    """Each filter of the list with the values its entries have, in a stable order."""
    out: dict[str, list[str]] = {}
    for name in FILTER_FIELDS.get(kind, ()):
        values = {r.facets.get(name, "") for r in rows} - {""}
        if not values:
            continue
        if name == "priority":
            ordered = [v for v in LIBRARY_PRIORITIES if v in values] + sorted(values - set(LIBRARY_PRIORITIES))
        elif kind == "papers" and name == "kind":
            ordered = [v for v in PAPER_KINDS if v in values] + sorted(values - set(PAPER_KINDS))
        elif kind == "papers" and name == "status":
            ordered = [v for v in PAPER_STATUSES if v in values] + sorted(values - set(PAPER_STATUSES))
        elif name == "challenge_day":
            ordered = [IN_CHALLENGE] + sorted(values, key=_day_order)
        else:
            ordered = sorted(values)
        out[name] = ordered
    return out


# --- "Ask about this part" (LE-08) -------------------------------------------------------

def part_for_chat(course: Course, path: str, t: dict[str, str]) -> tuple[str, dict[str, str]] | None:
    """For ``/chat?learn=<subject>/<topic>/<part>``: the composer's text and the part as a
    document to attach, or ``None`` when the path names no part.

    Built from the loaded course, never from the query. The part goes as written
    (Markdown, ``[[…]]`` kept), except its checks: they are left out, so the chat
    never has an answer before he tries it. A widget is a one-line mention."""
    from .learning import PythonCheck, PythonRun, Question, Widget

    pieces = (path or "").strip("/").split("/")
    if len(pieces) != 3:
        return None
    subject = course.subject(pieces[0])
    topic = subject.topic(pieces[1]) if subject else None
    part = topic.part(pieces[2]) if topic else None
    if subject is None or topic is None or part is None:
        return None
    lines = [f"# {part.title}", "", f"{subject.title} › {topic.title}"]
    if part.summary:
        lines += ["", part.summary]
    for block in part.blocks:
        if isinstance(block, Question):
            text = t["learn_ask_check_left_out"]
        elif isinstance(block, Widget):
            text = t["learn_ask_widget"] % block.title
        elif isinstance(block, PythonRun):
            text = f"```python\n{block.code.rstrip()}\n```"
        elif isinstance(block, PythonCheck):      # LE-22: never its tests, its hints or its explanation
            text = f"{block.prompt.strip()}\n\n```python\n{block.start.rstrip()}\n```"
        else:
            text = block.text.strip("\n")
        lines += ["", text]
    doc = {"name": f"{part.id}.md", "kind": "text", "text": "\n".join(lines).strip() + "\n"}
    return t["learn_ask_prompt"] % (part.title, topic.title), doc
