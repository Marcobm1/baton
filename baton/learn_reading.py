"""Learn section (LE-14): his notes on each part, and where he was inside each part.

Both live in Baton's SQLite next to the rest of his progress (tables in ``db.py``),
keyed by the content's own ids (subject, topic and part), never by file paths, so
they survive edits to the text. A part the content no longer has keeps its rows:
they are his, and the progress export has them.

- ``learn_notes``: one free text per part, his alone. Saving an empty text deletes it.
- ``learn_positions``: the section at the top of his screen when he last scrolled a
  part (the id ``learn_render`` gave its heading, ``""`` before the first heading)
  and how far into that section he was, from 0 to 1. A section id survives edits
  above it, which a pixel offset or a share of the whole part would not. The page
  offers to go back there; it never jumps by itself (docs/learn-redesign.md).
- ``learn_sections`` (LE-21): the sections whose end he reached while reading. A mark of
  place, never progress (``learn_steps``).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import db
from .learn_correct import clean
from .learn_progress import iso

MAX_NOTE = 20_000                                # characters (the textarea's maxlength too)
# What learn_render.PartRenderer.section_id makes: "s-" and a slug, or "" for the start.
SECTION_ID = re.compile(r"(?:s-[a-z0-9-]{1,100})?")
MAX_SECTIONS = 200                               # the page says are read, in one go


@dataclass
class Note:
    text: str
    updated_at: float

    @property
    def updated(self) -> str | None:
        return iso(self.updated_at)


@dataclass
class Position:
    section: str
    ratio: float
    updated_at: float


def valid_position(section, ratio) -> tuple[str, float] | None:
    """``(section, ratio)`` as stored, or ``None`` when the page sent something else."""
    if not isinstance(section, str) or not SECTION_ID.fullmatch(section):
        return None
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not 0 <= ratio <= 1:
        return None
    return section, round(float(ratio), 4)


def valid_sections(sections) -> list[str] | None:
    """The sections the page says are read, or ``None`` when it sent something else. Whether the part has
    them is for who knows the part."""
    if not isinstance(sections, list) or len(sections) > MAX_SECTIONS:
        return None
    if not all(isinstance(s, str) and s and SECTION_ID.fullmatch(s) for s in sections):
        return None
    return list(dict.fromkeys(sections))


class ReadingStore:
    def __init__(self, data_dir: Path | str, clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir)
        self.clock = clock

    # notes -------------------------------------------------------------------------

    def note(self, subject: str, topic: str, part: str) -> Note | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT text, updated_at FROM learn_notes WHERE subject=? AND topic=? AND part=?",
                               (subject, topic, part)).fetchone()
        return Note(row["text"], row["updated_at"]) if row else None

    def save_note(self, subject: str, topic: str, part: str, text: str) -> Note | None:
        """Keep ``text`` (cleaned like an answer) as the part's note; an empty one deletes it.

        ``ValueError`` when it is longer than ``MAX_NOTE``."""
        text = clean(text)
        if len(text) > MAX_NOTE:
            raise ValueError("note too long")
        with db.connect(self.data_dir) as conn:
            if not text.strip():
                conn.execute("DELETE FROM learn_notes WHERE subject=? AND topic=? AND part=?", (subject, topic, part))
                return None
            now = self.clock()
            conn.execute("INSERT INTO learn_notes(subject, topic, part, text, updated_at) VALUES (?,?,?,?,?) "
                         "ON CONFLICT(subject, topic, part) DO UPDATE SET text=excluded.text, "
                         "updated_at=excluded.updated_at", (subject, topic, part, text, now))
        return Note(text, now)

    # where he was --------------------------------------------------------------------

    def position(self, subject: str, topic: str, part: str) -> Position | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT section, ratio, updated_at FROM learn_positions "
                               "WHERE subject=? AND topic=? AND part=?", (subject, topic, part)).fetchone()
        return Position(row["section"], row["ratio"], row["updated_at"]) if row else None

    def save_position(self, subject: str, topic: str, part: str, section: str, ratio: float) -> Position:
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.execute("INSERT INTO learn_positions(subject, topic, part, section, ratio, updated_at) "
                         "VALUES (?,?,?,?,?,?) ON CONFLICT(subject, topic, part) DO UPDATE SET "
                         "section=excluded.section, ratio=excluded.ratio, updated_at=excluded.updated_at",
                         (subject, topic, part, section, ratio, now))
        return Position(section, ratio, now)

    # the sections he has read (LE-21) --------------------------------------------------

    def sections(self, subject: str, topic: str, part: str) -> set[str]:
        with db.connect(self.data_dir) as conn:
            return {r["section"] for r in conn.execute("SELECT section FROM learn_sections WHERE subject=? AND topic=? AND part=?",
                                                       (subject, topic, part))}

    def mark_sections(self, subject: str, topic: str, part: str, sections: list[str]) -> None:
        """The first time counts: a section read again keeps its date."""
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.executemany("INSERT OR IGNORE INTO learn_sections(subject, topic, part, section, at) VALUES (?,?,?,?,?)",
                             [(subject, topic, part, section, now) for section in sections])

    # the export ----------------------------------------------------------------------

    def export(self) -> dict:
        """Every note, position and section read, for the progress export. Parts the content dropped stay in."""
        with db.connect(self.data_dir) as conn:
            notes = [{"subject": r["subject"], "topic": r["topic"], "part": r["part"], "text": r["text"],
                      "updated_at": iso(r["updated_at"])}
                     for r in conn.execute("SELECT * FROM learn_notes ORDER BY subject, topic, part")]
            positions = [{"subject": r["subject"], "topic": r["topic"], "part": r["part"], "section": r["section"],
                          "ratio": r["ratio"], "updated_at": iso(r["updated_at"])}
                         for r in conn.execute("SELECT * FROM learn_positions ORDER BY subject, topic, part")]
            sections = [{"subject": r["subject"], "topic": r["topic"], "part": r["part"], "section": r["section"], "at": iso(r["at"])}
                        for r in conn.execute("SELECT * FROM learn_sections ORDER BY subject, topic, part, at, section")]
        return {"notes": notes, "positions": positions, "sections": sections}
