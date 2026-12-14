"""Learn section (LE-18): the options of a question in a shuffled order that never changes.

A review of Marco's course (2026-12-14) found 69 % of the right answers in option 2, so
the options of every ``check`` and ``quiz.yml`` question are shown shuffled, unless the
question says ``shuffle: false`` (options such as "all of the above" that need their
written order).

The order is **stable**: the same question shows the same order on every load, on any
page (the part, the quiz, the review queue). It comes from a keyed hash: each option's
place is ``HMAC-SHA256(salt, "subject/topic/question/n")`` and the options are sorted by
it. ``salt`` is a random value made once per install and kept in the ``meta`` table of
Baton's own database (never in the content folder, never sent to the page), so nothing
the page sends can choose or predict the order, and another install has another one.

**What the page sends** is the position he saw (``1`` is the option drawn first), not the
YAML index: an index in the page would tell the written order, and with it, for a course
like his, where the answer probably is. ``original`` maps the positions back to YAML
indices with the same order, so grading, ``learn_answers``, the review queue (LE-09) and
the progress export keep the YAML meaning, and answers stored before LE-18 read as they
always did.

Edit the content and the order follows the option numbers: the option written ``n``-th
keeps its key, so fixing a typo changes nothing, while adding or removing an option moves
the ones after it (as it already moved their YAML index).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
from pathlib import Path

from . import db
from .learning import Question

SALT_KEY = "learn_option_salt"


def install_salt(data_dir: Path) -> str:
    """This install's salt, made the first time it is asked for.

    ``INSERT OR IGNORE`` and then a read, in one transaction: two first requests at once
    both end up with the one value that was stored."""
    with db.connect(data_dir) as conn:
        conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)", (SALT_KEY, secrets.token_hex(32)))
        return conn.execute("SELECT value FROM meta WHERE key = ?", (SALT_KEY,)).fetchone()[0]


class OptionOrder:
    """Shown order of a question's options, and the way back from what the page sends.

    Give ``salt`` (tests) or ``data_dir`` (the app: the salt is read once, on first use)."""

    def __init__(self, data_dir: Path | None = None, *, salt: str | None = None):
        if salt is None and data_dir is None:
            raise ValueError("OptionOrder needs a data folder or a salt")
        self._data_dir = data_dir
        self._salt = salt.encode("utf-8") if salt is not None else None
        self._lock = threading.Lock()

    def _key(self) -> bytes:
        if self._salt is None:
            with self._lock:
                if self._salt is None:
                    try:
                        self._salt = install_salt(self._data_dir).encode("utf-8")
                    except sqlite3.Error as exc:
                        # Without the salt there is no secret order: refuse rather than fall back to YAML order.
                        raise RuntimeError(f"cannot read the option order key ({type(exc).__name__})") from exc
        return self._salt

    def order(self, subject: str, topic: str, question: Question) -> list[int]:
        """The YAML indices (1-based) of ``question``'s options, in the order they are shown."""
        numbers = list(range(1, len(question.options) + 1))
        if not question.shuffle:
            return numbers
        key, where = self._key(), f"{subject}/{topic}/{question.id}/"
        return sorted(numbers, key=lambda n: hmac.new(key, f"{where}{n}".encode("utf-8"), hashlib.sha256).digest())

    def original(self, subject: str, topic: str, question: Question, shown: list[int]) -> list[int]:
        """Positions he picked (1 = drawn first, already checked by ``parse_choice``) as sorted YAML indices."""
        order = self.order(subject, topic, question)
        return sorted(order[n - 1] for n in shown)
