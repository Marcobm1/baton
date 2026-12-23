"""HX-95: the notices of the desktop and Android apps, which come and ask for them (docs/apps.md).

Web Push needs a browser with its maker's service behind it, and neither Electron nor an Android
WebView has one. So what `WebPush` sends to a browser is also kept here for a day, and an app that
is signed in reads it with a long poll. Nothing leaves this computer by itself.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import db
from .sse import Bell

KEEP = 24 * 3600
MOST = 200
ALIVE = 24 * 3600                 # an app that asked in this time is one there is
SEEN = "app_feed_seen"
SEEN_EVERY = 600


class AppFeed:
    def __init__(self, data_dir: Path, *, clock: Callable[[], float] = time.time):
        self.data_dir, self.clock = Path(data_dir), clock
        self.bell = Bell()
        self._lock = threading.Lock()
        self._seen: float | None = None

    def asked(self) -> None:
        """An app is here. Written at most every ten minutes."""
        now = self.clock()
        with self._lock:
            if self._last() > now - SEEN_EVERY:
                return
            self._seen = now
        db.set_meta_value(self.data_dir, SEEN, str(round(now)))

    def _last(self) -> float:
        if self._seen is None:
            kept = db.meta_value(self.data_dir, SEEN) or ""
            self._seen = float(kept) if kept.isdigit() else 0.0
        return self._seen

    def any(self) -> bool:
        with self._lock:
            return self._last() > self.clock() - ALIVE

    def send(self, title: str, body: str, *, link: str = "/", tag: str = "", urgent: bool = False, silent: bool = False,
             again: bool = False, short: bool = False, ttl: int = KEEP, **_: Any) -> tuple[bool, str]:
        """The same words `WebPush.send` takes. Kept for whoever asks next."""
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.execute("INSERT INTO app_notices (at, until, title, body, link, tag, asks, silent, again, short) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (now, now + max(0, min(KEEP, int(ttl))), title[:120], body[:600],
                          link if link.startswith("/") and not link.startswith(("//", "/\\")) else "/", tag[:80], urgent, silent, again, short))
            conn.execute("DELETE FROM app_notices WHERE until < ? OR id <= (SELECT MAX(id) FROM app_notices) - ?", (now, MOST))
        self.bell.ring()
        return True, "apps: ok"

    def since(self, after: str) -> tuple[str, list[dict[str, Any]]]:
        """Where the list is now, and what came after `after`; nothing for one that has no place in it yet."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'app_notices'").fetchone()
            last = int(row["seq"]) if row else 0
            if not after.isascii() or not after.isdigit() or len(after) > 18 or int(after) >= last:
                return str(last), []
            rows = conn.execute("SELECT * FROM app_notices WHERE id > ? AND until >= ? ORDER BY id", (int(after), self.clock())).fetchall()
        return str(last), [{"id": r["id"], "at": round(r["at"], 1), "title": r["title"], "body": r["body"], "link": r["link"], "tag": r["tag"],
                            **{key: bool(r[key]) for key in ("asks", "short", "silent", "again")}} for r in rows]
