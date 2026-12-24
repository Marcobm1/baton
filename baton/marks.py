"""What he has seen and what he put off: one state for all his devices (HX-127).

It began as something each device shared if he asked it to, behind hashes, with one switch per device. An inbox that says "new"
on the phone for what he read on the PC is no inbox, so it is always shared now. The names of the marks are the ones the page
already uses (`task_card.needs_owner_key`, "chat:<id>"...), in the same database as the tasks and the conversations they name.

A mark lasts 30 days. What is older than that, or than the day before he had the inbox, counts as seen: nobody wants a month of
old news as new.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from . import db

log = logging.getLogger("baton.marks")
KEEP = 30 * 86400
BEFORE = 86400                   # what the inbox begins with: the last day, or a failure of that night would be lost
UNREAD = -1.0                    # he marked it as not read, whatever its time
SINCE = "inbox_since"            # in `meta`: when it began to count
SEEN, UNSEEN, WAKE = "seen", "unseen", "wake"
MOST = 2000


def save(data_dir: Path, changes: Iterable[tuple[str, str, int]], now: float | None = None) -> None:
    """(key, action, until in ms). "seen", "unseen", "wake", or how it was put off."""
    at = int((time.time() if now is None else now) * 1000)
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM workspace_marks WHERE changed_ms < ?", (at - KEEP * 1000,))
        for key, action, until in changes:
            if action in (SEEN, UNSEEN):
                conn.execute("INSERT INTO workspace_marks (key, seen, changed_ms) VALUES (?, ?, ?) "
                             "ON CONFLICT(key) DO UPDATE SET seen = excluded.seen, changed_ms = excluded.changed_ms", (key, int(action == SEEN), at))
            else:
                conn.execute("INSERT INTO workspace_marks (key, how, until_ms, changed_ms) VALUES (?, ?, ?, ?) "
                             "ON CONFLICT(key) DO UPDATE SET how = excluded.how, until_ms = excluded.until_ms, changed_ms = excluded.changed_ms",
                             (key, None if action == WAKE else action, min(until, at + KEEP * 1000), at))
        conn.execute("INSERT INTO meta (key, value) VALUES ('workspace_marks', '1') ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1")


def every(data_dir: Path, now: float | None = None) -> dict[str, dict[str, Any]]:
    """All of them, the last first."""
    with db.connect(data_dir) as conn:
        return _kept(conn, time.time() if now is None else now)


def _kept(conn: sqlite3.Connection, at: float) -> dict[str, dict[str, Any]]:
    rows = conn.execute("SELECT * FROM workspace_marks WHERE changed_ms >= ? ORDER BY changed_ms DESC LIMIT ?", (int((at - KEEP) * 1000), MOST))
    return {row["key"]: dict(row) for row in rows}


def _since(conn: sqlite3.Connection, at: float) -> float:
    """From when something can be new. Written down the first time it is asked."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (SINCE,)).fetchone()
    try:
        if row is not None:
            return max(float(row["value"]), at - KEEP)
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (SINCE, f"{at - BEFORE:.3f}"))
        return at - BEFORE
    except (sqlite3.OperationalError, ValueError) as exc:      # locked for a moment, or not a number: what is old is not new
        log.warning("Inbox: could not read since when it counts (%s)", type(exc).__name__)
    return at


class Seen:
    """When he last saw each thing. `at(key)` is a time, or UNREAD."""

    def __init__(self, marks: Mapping[str, Mapping[str, Any]], first: float, now: float):
        self.marks, self.first, self.now = marks, first, now

    def at(self, key: str) -> float:
        mark = self.marks.get(key)
        if mark is None or mark["seen"] is None:
            return self.first
        return max(self.first, mark["changed_ms"] / 1000) if mark["seen"] else UNREAD

    def new(self, key: str, happened: float) -> bool:
        return happened > self.at(key)

    def met(self, key: str) -> bool:
        """He has seen this very thing, whenever it was."""
        mark = self.marks.get(key)
        return bool(mark and mark["seen"])

    def away(self, key: str) -> bool:
        """He put it off and it is not back yet."""
        mark = self.marks.get(key)
        return bool(mark and mark["how"]) and not 0 < (mark["until_ms"] or 0) <= self.now * 1000


def seen(data_dir: Path, now: float | None = None) -> Seen:
    at = time.time() if now is None else now
    with db.connect(data_dir) as conn:
        return Seen(_kept(conn, at), _since(conn, at), at)
