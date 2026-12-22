"""Learn section (LE-19): one message a day about today's session (docs/learning.md#a-reminder-a-day-le-19-2026-12-22).

The minute tick asks once a day, at the time he chose in the notification settings
(``NotificationPreferences.learn_at``, in his time zone). It speaks when there is
something to ask and today's session is not done, and says nothing otherwise:

- **One decision a day**, kept in ``meta``, so a restart does not repeat it. A
  computer that was off at that time decides when it comes back, the same day.
- **Never in quiet hours**: it waits until they end.
- **A message that could not be sent** is tried again every ten minutes, that day.
- It says what waits (reviews, new questions, about how long) and links to the
  session. It never mentions days without one.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import db
from .i18n import strings
from .notify import LOCAL_URL, Notifier

META_KEY = "learn_reminder_day"     # the last day it decided, YYYY-MM-DD in his time zone
RETRY = 600.0                       # seconds between tries of a message that could not be sent
PAGE = "/learn/session"


@dataclass(frozen=True)
class Waiting:
    """What today's session has for him: a new one, or one he left halfway today."""
    reviews: int = 0
    new: int = 0
    place: int = 0                  # the question he is on, in a session already begun; 0 = not begun
    total: int = 0


def message(waiting: Waiting, lang: str, app_name: str) -> tuple[str, str]:
    """Title and text, in the words of the card on ``/learn``."""
    t = strings(lang, app_name)
    title = f"📚 {app_name} · {t['learn_session']}"
    if waiting.place:
        return title, t["learn_session_at"] % (waiting.place, waiting.total)
    size = waiting.reviews + waiting.new
    lines = [t["learn_session_size_one"] if size == 1 else t["learn_session_size"] % (size, size)]
    parts = [t["learn_session_due"] % waiting.reviews] if waiting.reviews else []
    if waiting.new:
        parts.append(t["learn_reminder_new"] % waiting.new)
    return title, "\n".join([*lines, " · ".join(parts)])


class LearnReminder:
    """``waiting`` says what there is to do today, ``None`` for nothing (or a session already done)."""

    def __init__(self, notifier: Notifier, data_dir: Path | str, waiting: Callable[[], Waiting | None], *,
                 clock: Callable[[], float] = time.time):
        self.notifier = notifier
        self.data_dir = Path(data_dir)
        self.waiting = waiting
        self.clock = clock
        self._retry_at = 0.0

    def tick(self) -> bool:
        """Once a minute. True when a message went out."""
        prefs = self.notifier.preferences
        if not prefs.learn or not self.notifier.configured:
            return False
        now = self.clock()
        local = datetime.fromtimestamp(now, ZoneInfo(prefs.quiet_zone))
        if local.strftime("%H:%M") < prefs.learn_at or prefs.is_quiet(local) or now < self._retry_at:
            return False
        day = local.date().isoformat()
        if db.meta_value(self.data_dir, META_KEY) == day:
            return False
        waiting = self.waiting()
        if waiting is not None and not self._send(waiting):
            self._retry_at = now + RETRY
            return False
        db.set_meta_value(self.data_dir, META_KEY, day)
        return waiting is not None

    def _send(self, waiting: Waiting) -> bool:
        notifier = self.notifier
        title, body = message(waiting, notifier.lang, notifier.app_name)
        link = (notifier.public_url or LOCAL_URL) + PAGE
        markup = None
        if notifier.public_buttons:
            label = strings(notifier.lang, notifier.app_name)["learn_session"]
            markup = {"inline_keyboard": [[{"text": label, "url": link}]]}
        ok, _ = notifier.send_sync(title, body if markup else f"{body}\n{link}", reply_markup=markup,
                                   own={"body": body, "link": PAGE, "tag": "learn-session"})
        return ok
