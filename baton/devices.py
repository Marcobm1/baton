"""HX-77: the devices that are signed in, and adding a phone with a QR code instead of typing the key.

A session is still a cookie signed with the access key (`auth.py`); here is only which ones there are, so
that each has a name and can be ended by itself. One that is not known but whose signature holds is put in
the list: the list is not what lets it in. One that was ended stays ended until its cookie would have died.

Adding a phone: a signed-in page asks for a code. It works once, for five minutes, and only its hash is
kept, in memory. The code goes in the fragment of the address, which no server or proxy sees, and the phone
gives it back with a press, so that something that only opens the address (a preview) does not use it up.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import db
from .auth import SESSION_ABSOLUTE_MAX, SESSION_MAX_AGE
from .web_push import device_name

SEEN_EVERY = 600.0            # seconds between two notes of its last use on the disk
CODE_LIFE = 300.0
NAME_LIMIT = 60


class Devices:
    def __init__(self, data_dir: Path | None, *, clock: Callable[[], float] = time.time) -> None:
        self.data_dir, self.clock = data_dir, clock
        self._lock = threading.Lock()
        self._all: dict[str, dict[str, Any]] = {}
        self._code: tuple[str, float] | None = None
        self.on_end: Callable[[str], None] = lambda ident: None      # its own notices end with it
        if data_dir is not None:
            with db.connect(data_dir) as conn:
                conn.execute("DELETE FROM devices WHERE (ended > 0 AND ended < ?) OR seen < ?",
                             (clock() - SESSION_ABSOLUTE_MAX, clock() - SESSION_ABSOLUTE_MAX))
                # `kept` is the last use that is on the disk.
                self._all = {row["id"]: {**dict(row), "kept": row["seen"]} for row in conn.execute("SELECT * FROM devices")}

    # ------------------------------------------------------------- the ones there are
    def allows(self, ident: str, agent: str = "", *, issued: float = 0) -> bool:
        """Whether the session of this device goes on; on the way, note that it was used."""
        now = self.clock()
        with self._lock:
            one = self._all.get(ident)
            if one is not None and one["ended"]:
                return False
            if one is None:
                one = self._all[ident] = {"id": ident, "name": device_name(agent), "made": issued or now, "seen": now, "ended": 0.0, "kept": 0.0}
            one["seen"] = now
            if now - one["kept"] < SEEN_EVERY:
                return True
            one["kept"] = now
            row = (one["id"], one["name"], one["made"], one["seen"], one["ended"])
        self._write(row)
        return True

    def _write(self, row: tuple[Any, ...]) -> None:
        if self.data_dir is not None:
            with db.connect(self.data_dir) as conn:
                conn.execute("INSERT INTO devices (id, name, made, seen, ended) VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
                             " name = excluded.name, seen = excluded.seen, ended = max(ended, excluded.ended)", row)

    def list(self, mine: str = "") -> list[dict[str, Any]]:
        """The ones signed in, this one first and then the latest used."""
        old = self.clock() - SESSION_MAX_AGE
        with self._lock:
            rows = [{k: one[k] for k in ("id", "name", "made", "seen")} | {"mine": one["id"] == mine}
                    for one in self._all.values() if not one["ended"] and one["seen"] > old]
        return sorted(rows, key=lambda one: (not one["mine"], -one["seen"]))

    def rename(self, ident: str, name: str) -> bool:
        name = " ".join(name.split())[:NAME_LIMIT]
        with self._lock:
            one = self._all.get(ident)
            if one is None or one["ended"] or not name:
                return False
            one["name"] = name
            row = (one["id"], one["name"], one["made"], one["seen"], one["ended"])
        self._write(row)
        return True

    def end(self, ident: str) -> bool:
        """Sign one out. Its cookie is refused from its next request."""
        with self._lock:
            one = self._all.get(ident)
            if one is None or one["ended"]:
                return False
            one["ended"] = self.clock()
            row = (one["id"], one["name"], one["made"], one["seen"], one["ended"])
        self._write(row)
        self.on_end(ident)
        return True

    def end_others(self, mine: str) -> int:
        with self._lock:
            others = [one["id"] for one in self._all.values() if one["id"] != mine and not one["ended"]]
        return sum(self.end(ident) for ident in others)

    # ------------------------------------------------------------- one more
    def offer(self) -> tuple[str, float]:
        """A new code and when it ends. The one before stops working."""
        code, until = secrets.token_urlsafe(24), self.clock() + CODE_LIFE
        with self._lock:
            self._code = hashlib.sha256(code.encode()).hexdigest(), until
        return code, until

    def withdraw(self) -> None:
        with self._lock:
            self._code = None

    def take(self, code: str) -> bool:
        """Use the code up. False when it is not the one, it ended or it was used."""
        given = hashlib.sha256(str(code or "").encode("utf-8", "replace")).hexdigest()
        with self._lock:
            if self._code is None:
                return False
            kept, until = self._code
            if self.clock() > until:
                self._code = None
                return False
            if not secrets.compare_digest(given, kept):
                return False
            self._code = None
            return True


def new_id() -> str:
    return secrets.token_hex(8)
