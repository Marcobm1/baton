"""HX-08: tasks of a project that look like the same one. A suggestion, never a merge.

Two titles are compared by their words, without accents or endings, in English and Spanish. A
word that many tasks of the project share ("live", "check") says little, and one that only two
share says a lot, so each word weighs by how rare it is there. Nothing is sent anywhere.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import db

ENOUGH = .62            # how alike two titles have to be
MIN_SHARED = 2          # words in common, however rare
MAX_PAIRS = 12
_STEM = 6               # "conversations", "conversation" and "conversaciones" start the same
_STOP = frozenset(
    "the and for with from into onto that this its are was not but can has have had all any one two use uses using when "
    "what where which who how why per via out off own new add adds make makes set get "
    "los las del que con por para una uno unos unas sin sus como mas más muy hay son ser fue esta este esto eso esa ese "
    "cada todo toda todos todas entre sobre desde hasta donde cuando quien nuevo nueva añadir poner hacer usar".split())


@dataclass(frozen=True)
class Known:
    """A task to compare with: its id in the map ("" for one of the queue), title, state and page."""
    ref: str
    title: str
    done: bool = False
    url: str = ""


_FINISHED = re.compile(r"^- \[x\]\s+(?:\[([\w-]+)\]\s+)?(?:\d{4}-\d\d-\d\d\s+)?(.+)$", re.I | re.M)


def finished(archive: str) -> list[Known]:
    """The finished tasks of docs/tasks-done.md, which the map no longer has."""
    return [Known(ref or "", re.sub(r"\s*\(\[.*$", "", title).strip()[:200], True) for ref, title in _FINISHED.findall(archive or "")]


def words(text: str) -> frozenset[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", (text or "").casefold()) if not unicodedata.combining(c))
    return frozenset((w[:-1] if len(w) > 3 and w.endswith("s") else w)[:_STEM] for w in re.findall(r"[a-z0-9]+", plain)
                     if (len(w) > 2 or w.isdigit()) and w not in _STOP)


def _weights(all_words: Iterable[frozenset[str]]) -> dict[str, float]:
    held = list(all_words)
    seen = Counter(w for one in held for w in one)
    return {w: math.log(1 + len(held) / n) for w, n in seen.items()}


def alike(a: frozenset[str], b: frozenset[str], weight: dict[str, float]) -> float:
    """0 to 1: the weight of what both say, against all that each says."""
    shared = a & b
    if len(shared) < min(MIN_SHARED, len(a), len(b)) or not shared:
        return 0.0
    total = sum(weight.get(w, 1.0) for w in a) + sum(weight.get(w, 1.0) for w in b)
    return 2 * sum(weight.get(w, 1.0) for w in shared) / total if total else 0.0


def like(title: str, known: list[Known], limit: int = 3) -> list[Known]:
    """The known tasks that a new title looks like, the closest first."""
    mine = words(title)
    if len(mine) < MIN_SHARED:
        return []
    others = [words(one.title) for one in known]
    weight = _weights([*others, mine])
    scored = sorted(((alike(mine, theirs, weight), -n, one) for n, (one, theirs) in enumerate(zip(known, others, strict=True))),
                    key=lambda row: row[:2], reverse=True)
    return [one for score, _, one in scored[:limit] if score >= ENOUGH]


def pairs(tasks: list[Any], apart: set[tuple[str, str]] = frozenset()) -> list[tuple[str, str]]:
    """Pairs of the map that look like the same task, with at least one still to do. Tasks where
    one waits for the other are steps of one thing, not copies, and `apart` are the ones he said
    are not the same."""
    said = [words(t.title) for t in tasks]
    weight = _weights(said)
    found = []
    for i, one in enumerate(tasks):
        for j in range(i + 1, len(tasks)):
            other = tasks[j]
            if (one.done and other.done) or one.id in other.deps or other.id in one.deps or key(one.id, other.id) in apart:
                continue
            score = alike(said[i], said[j], weight)
            if score >= ENOUGH:
                found.append((score, one.id, other.id))
    found.sort(key=lambda row: -row[0])
    return [(a, b) for _, a, b in found[:MAX_PAIRS]]


def key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def set_apart(data_dir: Path, project: str, a: str, b: str) -> None:
    """He says these two are not the same: they are not suggested again."""
    with db.connect(data_dir) as conn:
        conn.execute("INSERT OR IGNORE INTO tasks_apart (project_id, a, b) VALUES (?, ?, ?)", (project, *key(a, b)))


def apart(data_dir: Path, project: str) -> set[tuple[str, str]]:
    with db.connect(data_dir) as conn:
        return {(row["a"], row["b"]) for row in conn.execute("SELECT a, b FROM tasks_apart WHERE project_id = ?", (project,))}
