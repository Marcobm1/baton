"""HX-95: where Huo's own update stands, for the round button of the list, the apps and his notices.

`self_update.py` does the work and knows the detail (/settings shows it). This is what he needs to
see at a glance: whether there is a new version, how long its checks have been running, whether it
failed, and what it brings, which is the titles of its pull requests.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import db, diagnostics

NOTES = 8                          # titles shown of what a version brings
TOLD = "update_told"               # the last one he had a notice of, so that a restart does not say it again

_log = logging.getLogger(__name__)


class UpdateView:
    def __init__(self, updater: Any, *, clock: Callable[[], float] = time.time):
        self.updater, self.clock = updater, clock
        self._lock = threading.Lock()
        self._notes: tuple[str, list[dict[str, Any]]] = ("", [])

    def _brings(self, old: str, new: str) -> list[dict[str, Any]]:
        """The pull requests between two versions. Asked of git once for each pair."""
        span = f"{old}..{new}" if old and new else ""
        with self._lock:
            if span and self._notes[0] != span:
                self._notes = (span, diagnostics.brought(self.updater, NOTES, span))
            return list(self._notes[1]) if span else []

    def state(self, *, notes: bool = True) -> dict[str, Any]:
        """`state`: off, current, available, testing, restarting or failed. `why`: what an available one waits for.
        `fresh`: this version took the place of another. Without `notes` it asks nothing of git."""
        u, now = self.updater, self.clock()
        out: dict[str, Any] = {"state": "current", "version": u.running[:7], "to": "", "why": "", "since": 0, "ago": 0,
                               "about": round(u.took), "error": "", "fresh": bool(u.before), "notes": []}
        brings = self._brings if notes else lambda old, new: []
        if not u.enabled:
            return out | {"state": "off"}
        if u.restarting or u.reason == "moving":
            return out | {"state": "restarting", "to": (u.pending or u.running)[:7]}
        if u.reason == "testing":
            out |= {"state": "testing", "since": round(u.since), "ago": max(0, round(now - u.since))}
        elif u.pending and u.pending == u.failed_target:
            out |= {"state": "failed", "error": u.error[:300]}
        elif u.pending:
            out |= {"state": "available", "why": u.reason}
        else:
            return out | {"notes": brings(u.before, u.running)}
        return out | {"to": u.pending[:7], "notes": brings(u.running, u.pending)}


def titles(notes: list[dict[str, Any]], more: str, limit: int = 4) -> str:
    """The titles of what a version brings, a line each."""
    lines = [one["title"] for one in notes[:limit]]
    if len(notes) > limit:
        lines.append(more.format(n=len(notes) - limit))
    return "\n".join(lines)


def tell(view: UpdateView, kind: str, data_dir: Path, t: Any, send: Callable[..., None]) -> bool:
    """One notice for each version and what happened to it: `available`, `failed` or `updated`."""
    now = view.state()
    mark = f"{kind}:{now['version'] if kind == 'updated' else now['to']}"
    if db.meta_value(data_dir, TOLD) == mark:
        return False
    db.set_meta_value(data_dir, TOLD, mark)
    body = titles(now["notes"], t["upd_more"]) or t["upd_no_notes"]
    send({"title": t["upd_note_" + kind], "body": t["upd_note_failed_body"] if kind == "failed" else body,
          "link": "/settings#updates", "tag": "update"}, severity="warn" if kind == "failed" else "info")
    return True
