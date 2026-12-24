"""Learn section (LE-01): read a course folder into plain objects and validate it.

The format and the security rules are in ``docs/learning.md``; this module is the
loader and the validator only. It has no web code, it never writes to the content
folder and it never runs git (or any other program) in it.

``load_course(root)`` always returns a ``Course``: what could be read is there and
everything wrong is in ``Course.problems``, one ``Problem`` per mistake with the
file and line, so ``baton learn check`` can print them all at once instead of
stopping at the first. ``Course.warnings`` (LE-18) are things that work but are
probably not what the author meant (options that depend on their order, an
explanation that names an option by its position); they never fail the check.

A part keeps its Markdown as source text, cut at the fenced blocks Baton
understands (``check``, ``widget``, ``python run``, ``python check``). The renderer (LE-02, markdown-it
with raw HTML off) renders each ``Markdown`` run and draws the blocks between them;
nothing here decides how anything looks.
"""

from __future__ import annotations

import ast
import hashlib
import re
from collections.abc import Hashable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import yaml
from markdown_it import MarkdownIt

ID = re.compile(r"[a-z0-9-]+")
STATUSES = ("active", "planned", "blocked", "done")
QUESTION_TYPES = ("single", "multi")
EXERCISE_KINDS = ("code", "explain")
RUBRIC_SUFFIX = ".rubric.md"
# Library files and the reference kind each one answers; any other kind
# (book, course, site...) is an entry of resources.yml with that ``kind``.
LIBRARY_FILES = {"paper": "papers.yml", "video": "videos.yml", "tool": "tools.yml"}
GLOSSARY_FILE = "glossary.yml"
RESOURCES_FILE = "resources.yml"
PAPER_KINDS = ("technical", "policy")
PAPER_STATUSES = ("read", "reading", "pending")
LIBRARY_PRIORITIES = ("high", "medium", "low")
# /learn/library/..., /learn/review and /learn/session are pages of their own; a subject
# folder with one of these names would be hidden behind them (LE-03).
RESERVED_SUBJECTS = ("library", "review", "session", "readings")

# [[target]] or [[target|shown text]]; inside a Markdown table the pipe is written \|.
# The shown text is inline Markdown and may hold single brackets, as in
# [[concatenate|`np.concatenate([x, y])`]]: it ends at the first "]]" (LE-02).
REFERENCE = re.compile(r"\[\[([^\[\]|\n\\]*)(?:\\?\|((?:[^\]\n]|\](?!\]))*))?\]\]")
_TARGET = re.compile(r"(?:([a-z0-9-]+):)?([a-z0-9-]+)")
_BACKTICKS = re.compile(r"`+")
_BLANK_LINE = re.compile(r"\n[ \t]*\n")

_COURSE_KEYS = {"title", "language", "reader", "reads_for", "subjects"}
_SUBJECT_KEYS = {"title", "goal", "status", "requires", "started", "book", "closes_when", "topics"}
_TOPIC_KEYS = {"title", "summary", "status", "parts", "reading_check", "exercises", "quiz", "resources"}
_PLANNED_KEYS = {"title", "planned"}
_PART_KEYS = {"title", "summary", "minutes"}
_EXERCISE_KEYS = {"title", "kind", "file", "deliver"}
_CHECK_KEYS = {"id", "type", "prompt", "options", "answer", "explain", "shuffle", "terms"}
_QUESTION_KEYS = _CHECK_KEYS | {"part"}
_QUIZ_KEYS = {"questions"}
_WIDGET_KEYS = {"src", "title", "height"}
_CODE_KEYS = {"id", "prompt", "start", "setup", "tests", "hints", "explain"}
_TEST_KEYS = {"call", "expect", "prints", "raises", "note"}
_WANTED = ("expect", "prints", "raises")       # a test says one of the three
_GLOSSARY_KEYS = {"es", "en", "def", "see", "note"}

# LE-18: options are shown shuffled. These look like options that only make sense in
# the written order: one that points at the others ("all of the above", "todas las
# anteriores", "both A and B", "1 y 2"), or ordered ranges ("less than 10", "10-100").
# A guess, so only a warning: ``shuffle: true`` or ``shuffle: false`` silences it.
_POINTS_AT_OTHERS = re.compile(
    r"\b(?:all|none|both|neither|any)\s+of\s+(?:the\s+)?(?:above|previous|preceding|others|these|those)\b"
    r"|\b(?:todas|todos|ninguna|ninguno|ambas|ambos|cualquiera|las\s+dos|los\s+dos)\s+(?:de\s+)?(?:las\s+|los\s+)?"
    r"(?:anteriores|de\s+arriba|dem[aá]s|otras|otros)\b"
    r"|\b(?:options?|answers?|choices?|opci[oó]n|opciones|respuestas?|alternativas)\s+\(?[a-h1-9]\)?"
    r"\s+(?:and|or|&|y|o|e|u)\s+\(?[a-h1-9]\)?(?!\w)",
    re.I)
# An option that is only other options' names: "Both A and B", "A y B", "ambas, 1 y 2".
# Bare numbers ("3 y 2") are left alone: in his course they are answers (two counts).
_CONJ = r"\s+(?:and|or|&|y|o|e|u)\s+"
_ONLY_NAMES = re.compile(
    r"\s*(?:both\s+|ambas\s+|ambos\s+)?(?:las\s+|la\s+)?\(?[a-h]\)?(?:\s*,\s*\(?[a-h]\)?)*"
    rf"{_CONJ}(?:la\s+)?\(?[a-h]\)?\s*\.?\s*"
    r"|\s*(?:both|ambas|ambos|las|las\s+opciones|options)[\s,]+\(?[1-9]\)?(?:\s*,\s*\(?[1-9]\)?)*"
    rf"{_CONJ}(?:la\s+)?\(?[1-9]\)?\s*\.?\s*", re.I)
# Ordered ranges: the option starts with one ("less than 10", "10-100", "entre 2 y 4").
_RANGE = re.compile(
    r"^\s*(?:less|fewer|more|greater|under|over|below|above|at\s+(?:least|most)|up\s+to|between"
    r"|menos|m[aá]s|hasta|al\s+menos|como\s+(?:mucho|m[ií]nimo|m[aá]ximo)|entre|por\s+(?:debajo|encima))\b"
    r"|^\s*[<>≤≥]|^\s*[\d.,]+\s*(?:-|–|—|\.\.|to\s|a\s)\s*[\d.,]+", re.I)
# An explanation that names an option by where it is ("option 2", "la opción b",
# "the second answer"): once the options are shuffled that place is no longer his.
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
             "primera": 1, "segunda": 2, "tercera": 3, "cuarta": 4, "quinta": 5, "sexta": 6}
_LAST = ("last", "última", "ultima")
_ORDINALS_EN = r"first|second|third|fourth|fifth|sixth|last"
_ORDINALS_ES = r"primera|segunda|tercera|cuarta|quinta|sexta|[uú]ltima"
_NAMES_POSITION = re.compile(
    r"\b(?P<noun>options?|choices?|answers?|opci[oó]n|opciones|respuestas?|alternativas?)\s+(?:n\.?\s*[ºo°]?\s*)?"
    r"(?:\(?(?P<num>\d+)\)?(?![\w`])|\((?P<let1>[a-h])\)|(?-i:(?P<let2>[A-H]))(?![\w`])"
    r"|(?P<let3>[a-h])(?=\s*(?:[.,;:]|$)))"
    rf"|\b(?P<ord1>{_ORDINALS_EN})\s+(?P<noun1>option|choice|answer)\b"
    rf"|\b(?P<ord2>{_ORDINALS_ES})\s+(?P<noun2>opci[oó]n|respuesta|alternativa)\b"
    rf"|\b(?P<noun3>opci[oó]n|respuesta|alternativa)\s+(?P<ord3>{_ORDINALS_ES})\b",
    re.I)


@dataclass
class Mention:
    """Where a text names an option by its position (LE-18)."""
    start: int
    end: int
    text: str
    index: int | None          # the YAML index it names (1-based), or None when it cannot be told
    spanish: bool


def option_mentions(text: str, count: int) -> list[Mention]:
    """Every place ``text`` names one of ``count`` options by its position, outside code spans.

    "la segunda opción" is option 2, "the last answer" option ``count``, "opción (c)" option 3.
    A plural ("las opciones 1 y 2") or a number past ``count`` has no ``index``."""
    out = []
    for m in _NAMES_POSITION.finditer(text):
        if text.count("`", 0, m.start()) % 2:          # inside `code`
            continue
        g = m.groupdict()
        noun = (g["noun"] or g["noun1"] or g["noun2"] or g["noun3"]).lower()
        letter = g["let1"] or g["let2"] or g["let3"]
        word = (g["ord1"] or g["ord2"] or g["ord3"] or "").lower()
        if g["num"]:
            index = int(g["num"])
        elif letter:
            index = ord(letter.lower()) - ord("a") + 1
        else:
            index = count if word in _LAST else _ORDINALS[word]
        plural = noun in ("options", "choices", "answers", "opciones", "respuestas", "alternativas")
        out.append(Mention(m.start(), m.end(), m.group(0),
                           index if not plural and 1 <= index <= count else None,
                           noun.startswith(("opci", "respuesta", "alternativa"))))
    return out


def order_dependent(options: list[str]) -> bool:
    """True when the options look as if they only make sense in the written order (LE-18)."""
    if any(_POINTS_AT_OTHERS.search(option) or _ONLY_NAMES.fullmatch(option) for option in options):
        return True
    return (all(re.search(r"\d", option) for option in options)
            and sum(1 for option in options if _RANGE.search(option)) >= 2)


# "La tercera lee `::2`...": an ordinal that stands for "the third option" with the noun
# left out. Only at the start of a sentence, where it almost always is an option ("la
# primera fila" inside a sentence is not); it cannot be told which option for sure, so
# it is only ever warned about, never rewritten.
_BARE_ORDINAL = re.compile(
    rf"(?:^|[.;:!?]\s+)((?:La|The)\s+(?:{_ORDINALS_ES}|{_ORDINALS_EN}))\b"
    r"(?!\s+(?:opci[oó]n|respuesta|alternativa|option|choice|answer)\b)")


def bare_ordinals(text: str) -> list[str]:
    """Sentences of ``text`` that start with an ordinal standing for an option ("La tercera ...")."""
    return [m.group(1) for m in _BARE_ORDINAL.finditer(text) if not text.count("`", 0, m.start(1)) % 2]


def names_position(text: str) -> str:
    """The first words in ``text`` that name an option by its position ("option 2"), or ``""`` (LE-18)."""
    found = option_mentions(text, 0)
    return found[0].text if found else ""


# --- what a course is made of -------------------------------------------------

@dataclass
class Problem:
    file: str          # relative to the course folder, with forward slashes
    line: int | None
    message: str

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}" if self.line else self.file
        return f"{where}: {self.message}"


@dataclass
class Reference:
    """``[[id]]`` (a glossary term, ``kind`` is "") or ``[[kind:id]]`` (a library entry)."""
    kind: str
    id: str
    text: str = ""     # what [[id|text]] shows instead of the entry's name
    file: str = ""
    line: int | None = None

    @property
    def target(self) -> str:
        return f"{self.kind}:{self.id}" if self.kind else self.id


@dataclass
class Markdown:
    """A run of plain Markdown between the fenced blocks, still as source."""
    text: str
    line: int


@dataclass
class Question:
    """An inline ``check`` block, or a question of ``quiz.yml`` (which adds its part)."""
    id: str
    type: str                  # single | multi
    prompt: str                # inline Markdown
    options: list[str]         # inline Markdown each
    answer: list[int]          # 1-based; one item for ``single``
    explain: str               # inline Markdown
    line: int
    part: str = ""             # quiz only: part id (file name without .md)
    terms: list[str] = field(default_factory=list)   # glossary ids; a miss brings them to review
    shuffle: bool = True       # LE-18: shown in a shuffled order unless ``shuffle: false``


@dataclass
class Widget:
    src: str                   # relative to the topic folder, checked by ``topic_file``
    title: str
    height: int | None
    line: int


@dataclass
class PythonRun:
    code: str
    line: int


@dataclass(frozen=True)
class CodeTest:
    """One test of a ``python check`` block. Only ``learn_code`` reads it: see ``PythonCheck``."""
    call: str                  # Python; the value of its last line is what is compared
    kind: str                  # expect | prints | raises
    want: str                  # Python for ``expect``, text for ``prints``, a class name for ``raises``
    note: str = ""             # inline Markdown, shown when it fails


@dataclass
class PythonCheck:
    """LE-22: code he writes in the page. ``tests`` and ``explain`` must not reach the page before he
    passes, nor ``hints`` before he asks: whoever draws or sends a part gives ``prompt`` and ``start``."""
    id: str
    prompt: str                # inline Markdown
    start: str                 # what the box has at first
    line: int
    sha: str                   # SHA-256 of the block as written: the page says which one it shows
    setup: str = field(default="", repr=False)                  # Python run before the tests
    tests: list[CodeTest] = field(default_factory=list, repr=False)
    hints: list[str] = field(default_factory=list, repr=False)  # inline Markdown, from a nudge to the line
    explain: str = field(default="", repr=False)                # inline Markdown


Block = Markdown | Question | Widget | PythonRun | PythonCheck


@dataclass
class Planned:
    """A topic or a part listed with ``{title, planned: true}``: no content yet."""
    title: str


@dataclass
class Part:
    id: str                    # file name without .md
    file: str                  # relative to the course folder
    title: str
    summary: str
    minutes: int | None
    blocks: list[Block]
    references: list[Reference]

    @property
    def checks(self) -> list[Question]:
        return [b for b in self.blocks if isinstance(b, Question)]

    @property
    def codes(self) -> list[PythonCheck]:
        return [b for b in self.blocks if isinstance(b, PythonCheck)]


@dataclass
class Exercise:
    """An exercise statement, or the topic's reading check (same shape)."""
    id: str                    # file name without .md
    file: str                  # relative to the course folder
    title: str
    kind: str                  # code | explain
    deliver_file: str          # ``file`` in the front matter: what he creates, if anything
    deliver: list[str]
    body: str                  # Markdown source
    body_line: int
    references: list[Reference]
    # The corrector's rubric. Only its path: the text is read by the correcting
    # agent (LE-08) and must never travel with the statement to the browser.
    rubric: Path | None = field(default=None, repr=False)


@dataclass
class Topic:
    id: str
    subject: str
    dir: Path
    title: str
    summary: str
    status: str
    parts: list[Part | Planned]
    reading_check: Exercise | None
    exercises: list[Exercise]
    quiz: list[Question]
    resources: list[Reference]
    quiz_file: str = ""         # relative to the course folder, when there is a quiz

    def references(self) -> Iterator[Reference]:
        """Every library entry and glossary term this topic cites."""
        yield from self.resources
        for part in self.parts:
            if isinstance(part, Part):
                yield from part.references
        for exercise in ([self.reading_check] if self.reading_check else []) + self.exercises:
            yield from exercise.references
        for question in self.quiz:
            for term in question.terms:
                yield Reference("", term)

    def part(self, part_id: str) -> Part | None:
        return next((p for p in self.parts if isinstance(p, Part) and p.id == part_id), None)


@dataclass
class Subject:
    id: str
    dir: Path
    title: str
    goal: str
    status: str
    requires: list[str]
    started: str
    book: Reference | None
    closes_when: str
    topics: list[Topic | Planned]

    def topic(self, topic_id: str) -> Topic | None:
        return next((t for t in self.topics if isinstance(t, Topic) and t.id == topic_id), None)


@dataclass
class Entry:
    """A library entry. ``fields`` holds the whole entry as written, unknown fields too."""
    kind: str                  # paper | video | tool | the resource's own kind (book...)
    id: str
    title: str
    url: str
    fields: dict[str, Any]


@dataclass
class Term:
    id: str
    es: str
    en: str
    definition: str
    see: list[str]
    note: str
    fields: dict[str, Any]


@dataclass
class Library:
    glossary: dict[str, Term] = field(default_factory=dict)
    papers: list[Entry] = field(default_factory=list)
    videos: list[Entry] = field(default_factory=list)
    tools: list[Entry] = field(default_factory=list)
    resources: list[Entry] = field(default_factory=list)
    _index_sig: tuple[int, int, int, int] = field(default=(-1, -1, -1, -1), init=False, repr=False, compare=False)
    _index: dict[tuple[str, str], Entry] = field(default_factory=dict, init=False, repr=False, compare=False)

    def entries(self) -> Iterator[Entry]:
        yield from self.papers
        yield from self.videos
        yield from self.tools
        yield from self.resources

    def has_highlights(self) -> bool:
        """True when at least one library entry is marked high or medium priority."""
        return any(e.fields.get("priority") in ("high", "medium") for e in self.entries())

    def find(self, kind: str, entry_id: str) -> Entry | Term | None:
        if not kind:
            return self.glossary.get(entry_id)
        sig = (len(self.papers), len(self.videos), len(self.tools), len(self.resources))
        if sig != self._index_sig:
            idx: dict[tuple[str, str], Entry] = {}
            for e in self.entries():
                idx.setdefault((e.kind, e.id), e)
            self._index = idx
            self._index_sig = sig
        return self._index.get((kind, entry_id))


@dataclass
class Course:
    root: Path
    title: str = ""
    language: str = ""
    reader: str = ""          # LE-24: who studies, in a sentence or two, for the helper; "" when not said
    reads_for: str = ""       # LE-26: what he reads papers and posts for, for the readings; "" when not said
    subjects: list[Subject] = field(default_factory=list)
    library: Library = field(default_factory=Library)
    problems: list[Problem] = field(default_factory=list)
    warnings: list[Problem] = field(default_factory=list)   # LE-18: never fail ``baton learn check``
    _derived: dict[Any, Any] = field(default_factory=dict, init=False, repr=False, compare=False)

    def subject(self, subject_id: str) -> Subject | None:
        return next((s for s in self.subjects if s.id == subject_id), None)

    def topics(self) -> Iterator[Topic]:
        for subject in self.subjects:
            for topic in subject.topics:
                if isinstance(topic, Topic):
                    yield topic


# --- paths --------------------------------------------------------------------

def topic_file(topic_dir: Path, rel: str) -> Path:
    """The real path of ``rel`` inside ``topic_dir``, or ``ValueError`` saying why not.

    The one gate for every file a topic names (parts, exercises, widgets). It
    refuses absolute paths, drive letters and backslashes, then resolves ``..``
    and symlinks (junctions too, on Windows) and refuses anything whose real
    location is outside the topic folder. LE-05 serves widgets through it."""
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError("empty path")
    if "\\" in rel:
        raise ValueError(f"{rel!r}: use forward slashes")
    if PurePosixPath(rel).is_absolute() or PureWindowsPath(rel).drive or PureWindowsPath(rel).is_absolute():
        raise ValueError(f"{rel!r} is an absolute path; give it relative to the topic folder")
    root = topic_dir.resolve()
    target = (root / rel).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"{rel!r} leads outside the topic folder")
    return target


def is_rubric(name: str) -> bool:
    return name.lower().endswith(RUBRIC_SUFFIX)


# --- YAML ---------------------------------------------------------------------

_BASE_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class _Loader(_BASE_YAML_LOADER):
    """SafeLoader (C-accelerated when available) that refuses a key written twice."""


def _mapping_without_duplicates(loader: _Loader, node: yaml.MappingNode) -> dict:
    loader.flatten_mapping(node)
    mapping: dict = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, Hashable):
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark, "found an unhashable key", key_node.start_mark)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark, f"found duplicate key {key!r}",
                key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping_without_duplicates)


def _yaml_error(exc: yaml.YAMLError, first_line: int) -> tuple[int, str]:
    mark = getattr(exc, "problem_mark", None)
    line = first_line + mark.line if mark is not None else first_line
    what = getattr(exc, "problem", None) or str(exc).splitlines()[0]
    return line, f"YAML does not load: {what}"


# --- the reader ---------------------------------------------------------------

_REF_SCAN = re.compile(r"\\.|`+|\[\[", re.S)


def find_references(text: str, first_line: int = 1, file: str = "") -> tuple[list[Reference], list[tuple[int, str]]]:
    """``[[...]]`` in Markdown source, skipping code spans; and the malformed ones.

    Fenced and indented code must be blanked out by the caller (``_scan_markdown``
    does it): ``arr[[0, 2]]`` in a code block is NumPy, not a reference."""
    if "[[" not in text:
        return [], []
    refs: list[Reference] = []
    bad: list[tuple[int, str]] = []
    n = len(text)
    skip_until = 0
    last_pos = 0
    line = first_line
    for tok in _REF_SCAN.finditer(text):
        pos = tok.start()
        if pos < skip_until:
            continue
        val = tok.group()
        if val[0] == "\\":
            skip_until = pos + 2
            continue
        if val[0] == "`":
            blank = _BLANK_LINE.search(text, pos)
            end = blank.start() if blank else n
            close = next((m for m in _BACKTICKS.finditer(text, pos + len(val), end) if m.group() == val), None)
            skip_until = close.end() if close else pos + len(val)
            continue
        m = REFERENCE.match(text, pos)
        if m:
            line += text.count("\n", last_pos, pos)
            last_pos = pos
            target = _TARGET.fullmatch(m.group(1).strip())
            if target:
                refs.append(Reference(target.group(1) or "", target.group(2), (m.group(2) or "").strip(),
                                      file, line))
            else:
                bad.append((line, f"[[{m.group(1)}]] is not a reference: use [[id]] or [[kind:id]] "
                                  "with lower-case letters, digits and dashes"))
            skip_until = m.end()
    return refs, bad


def _code_lines(tokens) -> set[int]:
    lines: set[int] = set()
    for tok in tokens:
        if tok.type in ("fence", "code_block") and tok.map:
            lines.update(range(*tok.map))
    return lines


def _special_fence(tok) -> str:
    words = tok.info.split()
    if words == ["check"]:
        return "check"
    if words == ["widget"]:
        return "widget"
    if words == ["python", "run"]:
        return "python run"
    if words == ["python", "check"]:
        return "python check"
    return ""


class _Reader:
    def __init__(self, root: Path, *, check_warnings: bool = True):
        self.root = root
        self.check_warnings = check_warnings
        self.problems: list[Problem] = []
        self.warnings: list[Problem] = []
        self.references: list[Reference] = []
        # Block parsing only: _Reader only inspects top-level fences and indented code blocks.
        self._md = MarkdownIt("commonmark").enable("table")
        self._md.core.ruler.disable(["inline"])

    # helpers ----------------------------------------------------------------

    def rel(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return path.as_posix()

    def problem(self, file: str, line: int | None, message: str) -> None:
        self.problems.append(Problem(file, line, message))

    def warn(self, file: str, line: int | None, message: str) -> None:
        self.warnings.append(Problem(file, line, message))

    def read_text(self, path: Path, file: str) -> str | None:
        try:
            return path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            self.problem(file, None, "file not found")
        except (OSError, UnicodeDecodeError) as exc:
            self.problem(file, None, f"cannot read it ({type(exc).__name__})")
        return None

    def load_yaml(self, text: str, file: str, first_line: int = 1) -> tuple[bool, Any]:
        try:
            return True, yaml.load(text, Loader=_Loader)
        except yaml.YAMLError as exc:
            line, message = _yaml_error(exc, first_line)
            self.problem(file, line, message)
            return False, None

    def yaml_file(self, path: Path, file: str, *, missing_ok: bool = False) -> tuple[bool, Any]:
        ok, data, _ = self._yaml_file_with_text(path, file, missing_ok=missing_ok)
        return ok, data

    def _yaml_file_with_text(self, path: Path, file: str, *, missing_ok: bool = False) -> tuple[bool, Any, str]:
        if missing_ok and not path.exists():
            return True, None, ""
        text = self.read_text(path, file)
        if text is None:
            return False, None, ""
        ok, data = self.load_yaml(text, file)
        return ok, data, text

    def mapping(self, data: Any, file: str, line: int | None, what: str, keys: set[str] | None) -> dict | None:
        if data is None:
            data = {}
        if not isinstance(data, dict):
            self.problem(file, line, f"{what} must be a mapping of fields")
            return None
        if keys is not None:
            for key in data:
                if key not in keys:
                    self.problem(file, line, f"{what}: unknown field {key!r} (known: {', '.join(sorted(keys))})")
        return data

    def text(self, data: dict, key: str, file: str, line: int | None, *, required: bool = True) -> str:
        value = data.get(key)
        if value is None:
            if required:
                self.problem(file, line, f"{key!r} is missing")
            return ""
        if not isinstance(value, str):
            self.problem(file, line, f"{key!r} must be text (put quotes around numbers, dates and yes/no)")
            return ""
        if required and not value.strip():
            self.problem(file, line, f"{key!r} is empty")
            return ""
        return value

    def choice(self, data: dict, key: str, allowed: tuple[str, ...], file: str, line: int | None,
               *, required: bool = True) -> str:
        value = data.get(key)
        if value is None and not required:
            return ""
        if value not in allowed:
            self.problem(file, line, f"{key!r} must be one of {', '.join(allowed)} (found {value!r})")
            return ""
        return value

    def id_list(self, data: dict, key: str, file: str, line: int | None) -> list[str]:
        value = data.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            self.problem(file, line, f"{key!r} must be a list")
            return []
        out = []
        for item in value:
            if self.check_id(item, file, line, f"{key!r} item"):
                out.append(item)
        return out

    def check_id(self, value: Any, file: str, line: int | None, what: str) -> bool:
        if isinstance(value, str) and ID.fullmatch(value):
            return True
        self.problem(file, line, f"{what} {value!r} is not an id: use lower-case letters, digits and dashes")
        return False

    def reference(self, value: Any, file: str, line: int | None, what: str) -> Reference | None:
        target = _TARGET.fullmatch(value) if isinstance(value, str) else None
        if not target or not target.group(1):
            self.problem(file, line, f"{what} {value!r} must be kind:id, e.g. book:some-book")
            return None
        ref = Reference(target.group(1), target.group(2), "", file, line)
        self.references.append(ref)
        return ref

    def planned(self, item: dict, file: str, what: str) -> Planned | None:
        data = self.mapping(item, file, None, what, _PLANNED_KEYS)
        if data is None:
            return None
        if data.get("planned") is not True:
            self.problem(file, None, f"{what} without a file must be {{title, planned: true}}")
            return None
        return Planned(self.text(data, "title", file, None))

    # Markdown -----------------------------------------------------------------

    def front_matter(self, text: str, file: str, keys: set[str]) -> tuple[dict | None, list[str], int]:
        """(front matter, body lines, file line of the first body line)."""
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            self.problem(file, 1, "front matter missing: start the file with --- and its fields")
            return None, lines, 1
        end = next((i for i in range(1, len(lines)) if lines[i].strip() in ("---", "...")), None)
        if end is None:
            self.problem(file, 1, "front matter is not closed with ---")
            return None, [], 1
        ok, data = self.load_yaml("\n".join(lines[1:end]), file, 2)
        data = self.mapping(data, file, 1, "front matter", keys) if ok else None
        return data, lines[end + 1:], end + 2

    def scan_markdown(self, lines: list[str], first_line: int, file: str, code: set[int]) -> list[Reference]:
        """References in body lines, with code blocks blanked so their [[...]] never count."""
        text = "\n".join("" if i in code else line for i, line in enumerate(lines))
        refs, bad = find_references(text, first_line, file)
        for line, message in bad:
            self.problem(file, line, message)
        self.references.extend(refs)
        return refs

    def inline_refs(self, values: list[str], file: str, line: int) -> None:
        """References inside a question's prompt, options and explanation."""
        for value in values:
            refs, bad = find_references(value, line, file)
            for ref in refs:
                ref.line = line
            for _, message in bad:
                self.problem(file, line, message)
            self.references.extend(refs)

    def question(self, raw: Any, file: str, line: int, *, quiz: bool) -> Question | None:
        what = "quiz question" if quiz else "check block"
        data = self.mapping(raw, file, line, what, _QUESTION_KEYS if quiz else _CHECK_KEYS)
        if data is None:
            return None
        count = len(self.problems)
        qid = data.get("id")
        if qid is None:
            self.problem(file, line, f"{what}: 'id' is missing")
        else:
            self.check_id(qid, file, line, f"{what} id")
        qtype = self.choice(data, "type", QUESTION_TYPES, file, line)
        prompt = self.text(data, "prompt", file, line)
        explain = self.text(data, "explain", file, line)
        options = data.get("options")
        if not isinstance(options, list) or len(options) < 2:
            self.problem(file, line, f"{what}: 'options' must be a list of at least two")
            options = []
        elif not all(isinstance(o, str) and o.strip() for o in options):
            self.problem(file, line, f"{what}: every option must be text (put quotes around numbers)")
            options = []
        answer = self.answer(data.get("answer"), qtype, len(options), file, line, what)
        shuffle = data.get("shuffle")
        if shuffle is not None and not isinstance(shuffle, bool):
            self.problem(file, line, f"{what}: 'shuffle' must be true or false (found {shuffle!r})")
        part = ""
        if quiz:
            part = data.get("part") or ""
            if part:
                self.check_id(part, file, line, "quiz 'part'")
            else:
                self.problem(file, line, "quiz question: 'part' is missing (the part file name without .md)")
        terms = self.id_list(data, "terms", file, line)
        for term in terms:
            self.references.append(Reference("", term, "", file, line))
        if len(self.problems) > count:
            return None
        self.inline_refs([prompt, explain, *options], file, line)
        if self.check_warnings:
            self.order_warnings(qid, options, explain, shuffle, file, line, what)
        return Question(qid, qtype, prompt, options, answer, explain, line, part, terms, shuffle is not False)

    def order_warnings(self, qid: str, options: list[str], explain: str, shuffle: bool | None, file: str,
                       line: int, what: str) -> None:
        """LE-18: options shown shuffled that seem to need their order, and an explanation
        that names an option by its place. Warnings, not problems: both are guesses."""
        if shuffle is None and order_dependent(options):
            self.warn(file, line, f"{what} {qid!r}: the options seem to depend on their order (\"all of the "
                                  "above\", \"both A and B\", ranges); add 'shuffle: false' to keep them as "
                                  "written, or 'shuffle: true' if they do not")
        if shuffle is False:
            return
        mentions = option_mentions(explain, len(options))
        unclear = [m.text for m in mentions if m.index is None] + bare_ordinals(explain)
        if unclear:
            self.warn(file, line, f"{what} {qid!r}: 'explain' names an option by its position ({unclear[0]!r}), "
                                  "but the options are shown shuffled and the page cannot tell which one it is; "
                                  "name the option by its text, or add 'shuffle: false'")
        elif mentions:
            self.warn(file, line, f"{what} {qid!r}: 'explain' names an option by its position "
                                  f"({mentions[0].text!r}); the options are shown shuffled, so the page shows "
                                  "that option's text there instead. Better: name the option by its text")

    def answer(self, value: Any, qtype: str, options: int, file: str, line: int, what: str) -> list[int]:
        def number(v: Any) -> bool:
            return isinstance(v, int) and not isinstance(v, bool)

        if qtype == "single":
            if not number(value):
                self.problem(file, line, f"{what}: 'answer' must be one option number (1-based)")
                return []
            values = [value]
        elif qtype == "multi":
            if not isinstance(value, list) or not value or not all(number(v) for v in value):
                self.problem(file, line, f"{what}: 'answer' must be a list of option numbers (1-based)")
                return []
            if len(set(value)) != len(value):
                self.problem(file, line, f"{what}: 'answer' repeats an option")
                return []
            values = list(value)
        else:
            return []
        if options:
            for v in values:
                if not 1 <= v <= options:
                    self.problem(file, line, f"{what}: answer {v} is out of range: options are numbered "
                                             f"1 to {options}")
                    return []
        return values

    def widget(self, raw: Any, file: str, line: int, topic_dir: Path) -> Widget | None:
        data = self.mapping(raw, file, line, "widget block", _WIDGET_KEYS)
        if data is None:
            return None
        count = len(self.problems)
        src = self.text(data, "src", file, line)
        title = self.text(data, "title", file, line)
        height = data.get("height")
        if height is not None and (not isinstance(height, int) or isinstance(height, bool) or height <= 0):
            self.problem(file, line, "widget block: 'height' must be a whole number of pixels")
        if src:
            try:
                path = topic_file(topic_dir, src)
            except ValueError as exc:
                self.problem(file, line, f"widget src {exc}")
            else:
                if is_rubric(src):
                    self.problem(file, line, "widget src names a rubric: rubrics are for the corrector only")
                elif path.suffix.lower() != ".html":
                    self.problem(file, line, f"widget src {src!r} must be an .html file")
                elif not path.is_file():
                    self.problem(file, line, f"widget src {src!r}: file not found")
        if len(self.problems) > count:
            return None
        return Widget(src, title, height, line)

    def python_check(self, raw: Any, file: str, line: int, source: str) -> PythonCheck | None:
        what = "python check block"
        data = self.mapping(raw, file, line, what, _CODE_KEYS)
        if data is None:
            return None
        count = len(self.problems)
        if data.get("id") is None:
            self.problem(file, line, f"{what}: 'id' is missing")
        else:
            self.check_id(data["id"], file, line, f"{what} id")
        prompt = self.text(data, "prompt", file, line)
        start = self.text(data, "start", file, line)
        setup = self.text(data, "setup", file, line, required=False)
        explain = self.text(data, "explain", file, line, required=False)
        self.python(setup, file, line, f"{what}: 'setup'")
        hints = data.get("hints") or []
        if not isinstance(hints, list) or not all(isinstance(h, str) and h.strip() for h in hints):
            self.problem(file, line, f"{what}: 'hints' must be a list of text")
            hints = []
        tests = []
        raw_tests = data.get("tests")
        if not isinstance(raw_tests, list) or not raw_tests:
            self.problem(file, line, f"{what}: 'tests' must be a list of at least one")
            raw_tests = []
        for n, item in enumerate(raw_tests, 1):
            test = self.code_test(item, file, line, f"{what}: test {n}")
            if test is not None:
                tests.append(test)
        if len(self.problems) > count:
            return None
        self.inline_refs([prompt, explain, *hints, *(t.note for t in tests)], file, line)
        return PythonCheck(data["id"], prompt, start.rstrip() + "\n", line,
                           hashlib.sha256(source.encode("utf-8")).hexdigest(), setup, tests, hints, explain)

    def code_test(self, raw: Any, file: str, line: int, what: str) -> CodeTest | None:
        data = self.mapping(raw, file, line, what, _TEST_KEYS)
        if data is None:
            return None
        count = len(self.problems)
        for key, value in data.items():
            if key in _TEST_KEYS and not isinstance(value, str):
                self.problem(file, line, f"{what}: {key!r} must be text (put quotes around it: \"3\", \"[1, 2]\")")
        given = [key for key in _WANTED if key in data]
        if len(given) != 1:
            self.problem(file, line, f"{what} must have one of 'expect', 'prints' or 'raises'")
        if not data.get("call") and given != ["prints"]:
            self.problem(file, line, f"{what}: 'call' is missing (only 'prints' may go without it: what the code itself prints)")
        if len(self.problems) > count:
            return None
        call, kind = data.get("call") or "", given[0]
        self.python(call, file, line, f"{what}: 'call'", value=kind == "expect")
        if kind == "expect":
            self.python(data[kind], file, line, f"{what}: 'expect'", value=True)
        elif kind == "raises" and not data[kind].isidentifier():
            self.problem(file, line, f"{what}: 'raises' must be the name of an exception, e.g. ValueError")
        return CodeTest(call, kind, data[kind], data.get("note") or "") if len(self.problems) == count else None

    def python(self, source: str, file: str, line: int, what: str, *, value: bool = False) -> None:
        """``source`` reads as Python (it is never run here); with ``value``, its last line is an expression."""
        try:
            body = ast.parse(source).body
        except (SyntaxError, ValueError) as exc:
            self.problem(file, line, f"{what} is not Python ({getattr(exc, 'msg', exc)})")
            return
        if value and not (body and isinstance(body[-1], ast.Expr)):
            self.problem(file, line, f"{what} must end in an expression: its value is what is compared")

    def part(self, topic_dir: Path, name: str) -> Part | None:
        path = topic_dir / name
        file = self.rel(path)
        text = self.read_text(path, file)
        if text is None:
            return None
        front, lines, body_line = self.front_matter(text, file, _PART_KEYS)
        tokens = self._md.parse("\n".join(lines))
        code = _code_lines(tokens)
        blocks: list[Block] = []
        cursor = 0

        def plain(upto: int) -> None:
            chunk = lines[cursor:upto]
            skip = next((i for i, line in enumerate(chunk) if line.strip()), None)
            if skip is not None:
                blocks.append(Markdown("\n".join(chunk[skip:]).rstrip(), body_line + cursor + skip))

        for tok in tokens:
            kind = _special_fence(tok) if tok.type == "fence" else ""
            if not kind or not tok.map:
                continue
            start, end = tok.map
            line = body_line + start
            if tok.level != 0:
                self.problem(file, line, f"a {kind} block must stand on its own, not inside a list or quote")
                continue
            plain(start)
            cursor = end
            if kind == "python run":
                if tok.content.strip():
                    blocks.append(PythonRun(tok.content, line))
                else:
                    self.problem(file, line, "python run block is empty")
                continue
            ok, data = self.load_yaml(tok.content, file, line + 1)
            if not ok:
                continue
            block = (self.question(data, file, line, quiz=False) if kind == "check"
                     else self.python_check(data, file, line, tok.content) if kind == "python check"
                     else self.widget(data, file, line, topic_dir))
            if block is not None:
                blocks.append(block)
        plain(len(lines))
        references = self.scan_markdown(lines, body_line, file, code)
        if front is None:
            return None
        title = self.text(front, "title", file, 1)
        summary = self.text(front, "summary", file, 1)
        minutes = front.get("minutes")
        if minutes is not None and (not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0):
            self.problem(file, 1, "'minutes' must be a whole number")
            minutes = None
        return Part(Path(name).stem, file, title, summary, minutes, blocks, references)

    def exercise(self, topic_dir: Path, name: str) -> Exercise | None:
        path = topic_dir / name
        file = self.rel(path)
        text = self.read_text(path, file)
        if text is None:
            return None
        front, lines, body_line = self.front_matter(text, file, _EXERCISE_KEYS)
        references = self.scan_markdown(lines, body_line, file, _code_lines(self._md.parse("\n".join(lines))))
        if front is None:
            return None
        title = self.text(front, "title", file, 1)
        kind = self.choice(front, "kind", EXERCISE_KINDS, file, 1)
        deliver_file = self.text(front, "file", file, 1, required=False)
        deliver = front.get("deliver") or []
        if not isinstance(deliver, list) or not all(isinstance(d, str) for d in deliver):
            self.problem(file, 1, "'deliver' must be a list of text")
            deliver = []
        rubric_name = name[: -len(".md")] + RUBRIC_SUFFIX
        rubric = None
        try:
            candidate = topic_file(topic_dir, rubric_name)
        except ValueError as exc:
            self.problem(self.rel(topic_dir / rubric_name), None, f"rubric {exc}")
        else:
            rubric = candidate if candidate.is_file() else None
        return Exercise(Path(name).stem, file, title, kind, deliver_file, deliver, "\n".join(lines), body_line,
                        references, rubric)

    def topic_path(self, topic_dir: Path, name: Any, file: str, what: str) -> bool:
        """A file named by topic.yml: relative, inside the topic folder, a .md id, not a rubric."""
        if not isinstance(name, str) or not name.strip():
            self.problem(file, None, f"{what} must be a file name")
            return False
        if is_rubric(name):
            self.problem(file, None, f"{what} {name!r} is a rubric: rubrics are for the corrector only "
                                     "and are found next to their statement")
            return False
        try:
            path = topic_file(topic_dir, name)
        except ValueError as exc:
            self.problem(file, None, f"{what} {exc}")
            return False
        if not name.endswith(".md") or not ID.fullmatch(PurePosixPath(name).stem):
            self.problem(file, None, f"{what} {name!r} must be a .md file named with an id "
                                     "(lower-case letters, digits and dashes)")
            return False
        if not path.is_file():
            self.problem(file, None, f"{what} {name!r}: file not found")
            return False
        return True

    def quiz(self, topic_dir: Path, name: Any, file: str) -> list[Question]:
        if not isinstance(name, str) or not name.endswith((".yml", ".yaml")):
            self.problem(file, None, "'quiz' must be a .yml file name")
            return []
        try:
            path = topic_file(topic_dir, name)
        except ValueError as exc:
            self.problem(file, None, f"quiz {exc}")
            return []
        quiz_file = self.rel(topic_dir / name)
        if not path.is_file():
            self.problem(file, None, f"quiz {name!r}: file not found")
            return []
        ok, data, text = self._yaml_file_with_text(path, quiz_file)
        data = self.mapping(data, quiz_file, None, "quiz.yml", _QUIZ_KEYS) if ok else None
        if data is None:
            return []
        raw = data.get("questions")
        if not isinstance(raw, list):
            self.problem(quiz_file, None, "'questions' must be a list")
            return []
        id_lines = _id_lines(text)
        out = []
        for item in raw:
            qid = item.get("id") if isinstance(item, dict) else None
            line = id_lines.get(qid) if isinstance(qid, str) else None
            if line is None and isinstance(qid, str):
                line = _line_of_id(text, qid)
            question = self.question(item, quiz_file, line or 1, quiz=True)
            if question:
                out.append(question)
        return out

    def topic(self, subject: str, subject_dir: Path, topic_id: str) -> Topic | None:
        topic_dir = subject_dir / topic_id
        file = self.rel(topic_dir / "topic.yml")
        if not (topic_dir / "topic.yml").is_file():
            self.problem(file, None, "file not found (named in subject.yml)")
            return None
        ok, raw = self.yaml_file(topic_dir / "topic.yml", file)
        data = self.mapping(raw, file, None, "topic.yml", _TOPIC_KEYS) if ok else None
        if data is None:
            return None
        title = self.text(data, "title", file, None)
        summary = self.text(data, "summary", file, None)
        status = self.choice(data, "status", STATUSES, file, None)
        parts: list[Part | Planned] = []
        raw_parts = data.get("parts")
        if not isinstance(raw_parts, list):
            self.problem(file, None, "'parts' must be a list of part files or {title, planned: true}")
            raw_parts = []
        seen: set[str] = set()
        for item in raw_parts:
            if isinstance(item, dict):
                planned = self.planned(item, file, "part")
                if planned:
                    parts.append(planned)
            elif self.topic_path(topic_dir, item, file, "part"):
                if item in seen:
                    self.problem(file, None, f"part {item!r} is listed twice")
                    continue
                seen.add(item)
                part = self.part(topic_dir, item)
                if part:
                    parts.append(part)
        reading_check = None
        if data.get("reading_check") is not None:
            name = data["reading_check"]
            if self.topic_path(topic_dir, name, file, "reading_check"):
                reading_check = self.exercise(topic_dir, name)
        exercises = []
        raw_exercises = data.get("exercises") or []
        if not isinstance(raw_exercises, list):
            self.problem(file, None, "'exercises' must be a list of files")
            raw_exercises = []
        for name in raw_exercises:
            if self.topic_path(topic_dir, name, file, "exercise"):
                exercise = self.exercise(topic_dir, name)
                if exercise:
                    exercises.append(exercise)
        quiz, quiz_file = [], ""
        if data.get("quiz") is not None:
            quiz = self.quiz(topic_dir, data["quiz"], file)
            quiz_file = self.rel(topic_dir / str(data["quiz"]))
        resources = []
        raw_resources = data.get("resources") or []
        if not isinstance(raw_resources, list):
            self.problem(file, None, "'resources' must be a list of kind:id")
            raw_resources = []
        for item in raw_resources:
            ref = self.reference(item, file, None, "resource")
            if ref:
                resources.append(ref)
        topic = Topic(topic_id, subject, topic_dir, title, summary, status, parts, reading_check, exercises,
                      quiz, resources, quiz_file)
        self.topic_rules(topic, file)
        return topic

    def topic_rules(self, topic: Topic, file: str) -> None:
        """Rules across the files of one topic: ids unique, quiz parts exist, rubrics belong."""
        seen: dict[str, str] = {}
        questions = [(q, p.file) for p in topic.parts if isinstance(p, Part) for q in p.checks]
        questions += [(q, topic.quiz_file) for q in topic.quiz]
        for question, where in questions:
            if question.id in seen:
                self.problem(where, question.line, f"question id {question.id!r} is used twice in this topic "
                                                   f"(also in {seen[question.id]})")
            else:
                seen[question.id] = where
        for part in topic.parts:
            for code in part.codes if isinstance(part, Part) else ():
                if code.id in seen:
                    self.problem(part.file, code.line, f"python check id {code.id!r} is used twice in this topic "
                                                       f"(also in {seen[code.id]})")
                seen.setdefault(code.id, part.file)
        part_ids = {p.id for p in topic.parts if isinstance(p, Part)}
        for question in topic.quiz:
            if question.part and question.part not in part_ids:
                self.problem(topic.quiz_file, question.line,
                             f"quiz question {question.id!r}: part {question.part!r} is not a part of this topic")
        statements = {e.file for e in ([topic.reading_check] if topic.reading_check else []) + topic.exercises}
        if not topic.dir.is_dir():
            return
        for rubric in sorted(topic.dir.rglob(f"*{RUBRIC_SUFFIX}")):
            statement = self.rel(rubric)[: -len(RUBRIC_SUFFIX)] + ".md"
            if statement not in statements:
                self.problem(self.rel(rubric), None, "rubric without a statement: topic.yml lists no exercise "
                                                     f"or reading check {statement.rsplit('/', 1)[-1]!r}")

    def subject(self, subject_id: str, course_ids: list[str]) -> Subject | None:
        subject_dir = self.root / "subjects" / subject_id
        file = self.rel(subject_dir / "subject.yml")
        if not (subject_dir / "subject.yml").is_file():
            self.problem(file, None, "file not found (named in course.yml)")
            return None
        ok, raw = self.yaml_file(subject_dir / "subject.yml", file)
        data = self.mapping(raw, file, None, "subject.yml", _SUBJECT_KEYS) if ok else None
        if data is None:
            return None
        title = self.text(data, "title", file, None)
        goal = self.text(data, "goal", file, None)
        status = self.choice(data, "status", STATUSES, file, None)
        requires = self.id_list(data, "requires", file, None)
        for other in requires:
            if other == subject_id or other not in course_ids:
                self.problem(file, None, f"requires {other!r}, which is not another subject of course.yml")
        started = data.get("started")
        started = "" if started is None else str(started)
        book = self.reference(data["book"], file, None, "book") if data.get("book") is not None else None
        closes_when = self.text(data, "closes_when", file, None, required=False)
        topics: list[Topic | Planned] = []
        raw_topics = data.get("topics")
        if not isinstance(raw_topics, list):
            self.problem(file, None, "'topics' must be a list of topic folders or {title, planned: true}")
            raw_topics = []
        seen: set[str] = set()
        for item in raw_topics:
            if isinstance(item, dict):
                planned = self.planned(item, file, "topic")
                if planned:
                    topics.append(planned)
            elif self.check_id(item, file, None, "topic folder"):
                if item in seen:
                    self.problem(file, None, f"topic {item!r} is listed twice")
                    continue
                seen.add(item)
                topic = self.topic(subject_id, subject_dir, item)
                if topic:
                    topics.append(topic)
        return Subject(subject_id, subject_dir, title, goal, status, requires, started, book, closes_when, topics)

    # library --------------------------------------------------------------------

    def glossary(self, library: Library) -> None:
        file = f"library/{GLOSSARY_FILE}"
        path = self.root / "library" / GLOSSARY_FILE
        ok, data, text = self._yaml_file_with_text(path, file, missing_ok=True)
        if not ok or data is None:
            return
        if not isinstance(data, dict):
            self.problem(file, None, "the glossary must be a mapping: id -> {es, en, def}")
            return
        key_lines = _key_lines(text)
        for term_id, raw in data.items():
            line = key_lines.get(term_id) if isinstance(term_id, str) else None
            if line is None:
                line = _line_of(text, f"{term_id}:", start=True)
            if not self.check_id(term_id, file, line, "glossary id"):
                continue
            entry = self.mapping(raw, file, line, f"glossary term {term_id!r}", None)
            if entry is None:
                continue
            count = len(self.problems)
            es = self.text(entry, "es", file, line)
            en = self.text(entry, "en", file, line)
            definition = self.text(entry, "def", file, line)
            note = self.text(entry, "note", file, line, required=False)
            see = self.id_list(entry, "see", file, line)
            for other in see:
                self.references.append(Reference("", other, "", file, line))
            if len(self.problems) == count:
                library.glossary[term_id] = Term(term_id, es, en, definition, see, note, entry)

    def entries(self, name: str, kind: str | None) -> list[Entry]:
        """One list file; ``kind`` None means resources.yml, where each entry says its kind."""
        file = f"library/{name}"
        path = self.root / "library" / name
        ok, data, text = self._yaml_file_with_text(path, file, missing_ok=True)
        if not ok or data is None:
            return []
        if not isinstance(data, list):
            self.problem(file, None, "must be a list of entries (- id: ...)")
            return []
        id_lines = _id_lines(text)
        out: list[Entry] = []
        seen: set[tuple[str, str]] = set()
        for raw in data:
            eid = raw.get("id") if isinstance(raw, dict) else None
            line = id_lines.get(eid) if isinstance(eid, str) else None
            if line is None and isinstance(eid, str):
                line = _line_of_id(text, eid)
            entry = self.mapping(raw, file, line, "library entry", None)
            if entry is None:
                continue
            count = len(self.problems)
            if eid is None:
                self.problem(file, line, "library entry: 'id' is missing")
            else:
                self.check_id(eid, file, line, "library entry id")
            title = self.text(entry, "title", file, line)
            url = self.text(entry, "url", file, line, required=False)
            if url and not re.match(r"https?://", url, re.I):
                self.problem(file, line, f"url {url!r} must start with https:// or http://")
            entry_kind = kind
            if kind is None:
                entry_kind = entry.get("kind")
                if not self.check_id(entry_kind, file, line, "resource 'kind'"):
                    entry_kind = None
                elif entry_kind in LIBRARY_FILES:
                    self.problem(file, line, f"resource kind {entry_kind!r} belongs in {LIBRARY_FILES[entry_kind]}")
            elif kind == "paper":
                self.choice(entry, "kind", PAPER_KINDS, file, line, required=False)
                self.choice(entry, "status", PAPER_STATUSES, file, line, required=False)
                self.inline_refs([self.text(entry, "record", file, line, required=False)], file, line or 1)
            self.choice(entry, "priority", LIBRARY_PRIORITIES, file, line, required=False)
            if len(self.problems) > count or entry_kind is None:
                continue
            if (entry_kind, eid) in seen:
                self.problem(file, line, f"{entry_kind}:{eid} is listed twice")
                continue
            seen.add((entry_kind, eid))
            out.append(Entry(entry_kind, eid, title, url, entry))
        return out

    def library(self) -> Library:
        library = Library()
        self.glossary(library)
        library.papers = self.entries(LIBRARY_FILES["paper"], "paper")
        library.videos = self.entries(LIBRARY_FILES["video"], "video")
        library.tools = self.entries(LIBRARY_FILES["tool"], "tool")
        library.resources = self.entries(RESOURCES_FILE, None)
        return library


_ID_LINE_RE = re.compile(r"^\s*(?:-\s+)?id:\s*['\"]?([^'\"#\r\n]+?)['\"]?\s*(?:#.*)?$")


def _id_lines(text: str) -> dict[str, int]:
    """Single-pass map of ``id: value`` -> first 1-based line number."""
    out: dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        if "id:" in line:
            m = _ID_LINE_RE.match(line)
            if m:
                out.setdefault(m.group(1).strip(), n)
    return out


def _key_lines(text: str) -> dict[str, int]:
    """Single-pass map of top-level ``key:`` -> first 1-based line number."""
    out: dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        if line and not line[0].isspace():
            key, sep, _ = line.partition(":")
            if sep:
                out.setdefault(key, n)
    return out


def _line_of_id(text: str, value: Any) -> int | None:
    """The line of ``id: value`` in a YAML list, for the problem messages."""
    if not isinstance(value, str):
        return None
    pattern = re.compile(rf"^\s*(?:-\s+)?id:\s*['\"]?{re.escape(value)}['\"]?\s*(?:#.*)?$")
    return next((n for n, line in enumerate(text.splitlines(), 1) if pattern.match(line)), None)


def _line_of(text: str, needle: str, *, start: bool = False) -> int | None:
    """The first line containing ``needle`` (at the start of the line with ``start``)."""
    for number, line in enumerate(text.splitlines(), 1):
        if (line.startswith(needle) if start else needle in line):
            return number
    return None


# --- entry points -------------------------------------------------------------

def load_course(root: Path | str, *, check_warnings: bool = True) -> Course:
    """Read a course folder. Never raises for bad content: see ``Course.problems``."""
    root = Path(root)
    reader = _Reader(root, check_warnings=check_warnings)
    course = Course(root)
    if not root.is_dir():
        reader.problem(root.as_posix(), None, "not a folder")
        course.problems = reader.problems
        return course
    ok, raw = reader.yaml_file(root / "course.yml", "course.yml")
    data = reader.mapping(raw, "course.yml", None, "course.yml", _COURSE_KEYS) if ok else None
    if data is not None:
        course.title = reader.text(data, "title", "course.yml", None)
        course.language = reader.text(data, "language", "course.yml", None)
        course.reader = reader.text(data, "reader", "course.yml", None, required=False)
        course.reads_for = reader.text(data, "reads_for", "course.yml", None, required=False)
        subject_ids = data.get("subjects")
        if not isinstance(subject_ids, list):
            reader.problem("course.yml", None, "'subjects' must be a list of subject folders")
            subject_ids = []
        valid = [s for s in subject_ids if reader.check_id(s, "course.yml", None, "subject folder")]
        seen: set[str] = set()
        for subject_id in valid:
            if subject_id in seen:
                reader.problem("course.yml", None, f"subject {subject_id!r} is listed twice")
                continue
            seen.add(subject_id)
            if subject_id in RESERVED_SUBJECTS:
                reader.problem("course.yml", None, f"subject folder {subject_id!r} is a name the Learn pages use; "
                                                   "rename the folder")
            subject = reader.subject(subject_id, valid)
            if subject:
                course.subjects.append(subject)
    course.library = reader.library()
    for ref in reader.references:
        if course.library.find(ref.kind, ref.id) is None:
            what = "glossary term" if not ref.kind else "library entry"
            quoted = f"[[{ref.target}]]: " if ref.file.endswith(".md") else ""
            reader.problem(ref.file, ref.line, f"{quoted}no {what} {ref.target!r} in the library")
    course.problems = sorted(reader.problems, key=lambda p: (p.file, p.line or 0))
    course.warnings = sorted(reader.warnings, key=lambda p: (p.file, p.line or 0))
    return course


def check_course(root: Path | str) -> list[Problem]:
    return load_course(root).problems


def read_part(course_root: Path | str, topic_dir: Path, name: str) -> Part | None:
    """One part read again from disk, now (LE-07).

    A ``python run`` request runs the code that is on disk at that moment, not what
    the cached course or the page holds. ``name`` is a part's file name (an id and
    ``.md``, nothing else) and goes through ``topic_file`` like every file a topic
    names; ``None`` when it is refused or cannot be read."""
    if not isinstance(name, str) or not name.endswith(".md") or not ID.fullmatch(name[:-3]):
        return None
    try:
        path = topic_file(topic_dir, name)
    except ValueError:
        return None
    if path.suffix.lower() != ".md" or is_rubric(name) or not path.is_file():
        return None
    return _Reader(Path(course_root)).part(topic_dir, name)
