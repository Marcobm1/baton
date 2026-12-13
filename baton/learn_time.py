"""Learn section (LE-12): study time per day, for "study time this week" on /learn.

How it is measured (docs/learning.md#study-time-le-12-2026-12-13):

- Only on study pages: a part, the reading check, the exercises, the quiz and the
  review. The overview, the subject pages and the library do not count.
- Only active time: ``static/learn-shell.js`` counts a second while the page is
  visible and he did something on it (scrolled, pressed a key, touched, moved the
  pointer) in the last ``IDLE_SECONDS``. A page left open in another tab or while
  he is away stops counting.
- Capped per page view at ``CAP_SECONDS``: a page forgotten open with the pointer
  resting on it adds at most that.

The page sends the total of its view (a random id per page load) now and then and
when it is hidden or left, so a repeat is harmless: the row keeps the highest total
it was told, never more than the cap, and never more than the wall time since the
view's first report allows. A view counts for the day it began, in his time zone.

Stored in Baton's SQLite (``learn_study_time``), never in the content folder.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import db
from .learn_progress import iso
from .learn_review import today

IDLE_SECONDS = 120               # no input for this long: he is not reading, stop counting
CAP_SECONDS = 90 * 60            # at most this much per page view
FLUSH_SECONDS = 60               # the page reports its total this often while it counts
SLACK_SECONDS = 5                # network delay allowed between two reports of a view
VIEW_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


@dataclass
class Week:
    """Monday to Sunday of the week ``today`` is in, with the active seconds of each day."""
    days: list[tuple[date, int]]
    today: date

    @property
    def total(self) -> int:
        return sum(seconds for _, seconds in self.days)

    @property
    def most(self) -> int:
        return max((seconds for _, seconds in self.days), default=0)


def minutes(seconds: int) -> int:
    """Whole minutes, rounded to the nearest (a page read for 40 s is 1 min, 20 s is 0)."""
    return int(seconds / 60 + 0.5)


class StudyTime:
    def __init__(self, data_dir: Path | str, *, clock: Callable[[], float] = time.time, zone: str = "UTC"):
        self.data_dir = Path(data_dir)
        self.clock = clock
        self.zone = zone

    def record(self, view: str, seconds: int) -> int | None:
        """Store the active seconds a page view reports; the stored total, or ``None`` for a bad id.

        ``seconds`` is the view's total so far, not an increment."""
        if not isinstance(view, str) or not VIEW_ID.fullmatch(view):
            return None
        now = self.clock()
        seconds = max(0, min(int(seconds), CAP_SECONDS))
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT seconds, started_at FROM learn_study_time WHERE view=?", (view,)).fetchone()
            if row is None:
                # The first report: the view began ``seconds`` ago at the latest.
                conn.execute("INSERT INTO learn_study_time(view, day, seconds, started_at, updated_at) "
                             "VALUES (?,?,?,?,?)",
                             (view, today(now - seconds, self.zone).isoformat(), seconds, now - seconds, now))
                return seconds
            # Active time cannot grow faster than the clock: at most the time since it began.
            allowed = int(now - row["started_at"]) + SLACK_SECONDS
            kept = max(row["seconds"], min(seconds, allowed, CAP_SECONDS))
            conn.execute("UPDATE learn_study_time SET seconds=?, updated_at=? WHERE view=?", (kept, now, view))
            return kept

    def week(self) -> Week:
        """This week, Monday first, in his time zone."""
        day = today(self.clock(), self.zone)
        monday = day - timedelta(days=day.weekday())
        days = [monday + timedelta(days=n) for n in range(7)]
        with db.connect(self.data_dir) as conn:
            rows = conn.execute("SELECT day, SUM(seconds) AS seconds FROM learn_study_time "
                                "WHERE day >= ? AND day <= ? GROUP BY day",
                                (days[0].isoformat(), days[-1].isoformat())).fetchall()
        found = {row["day"]: int(row["seconds"] or 0) for row in rows}
        return Week([(d, found.get(d.isoformat(), 0)) for d in days], day)

    def export(self) -> dict:
        """Every page view's time, for the progress export (it is his data)."""
        with db.connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM learn_study_time ORDER BY started_at").fetchall()
        return {"study_time": [{"day": r["day"], "seconds": r["seconds"], "started_at": iso(r["started_at"])}
                               for r in rows]}
