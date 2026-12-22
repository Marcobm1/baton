"""HX-90: the old logs, and the files sent to conversations that are no longer there.

They go when he presses the button of the storage page, which says first how much they are; the logs also by
themselves, once a day, if he chose how long they are kept (`logs_keep`, "always" until he does). What stays:

- the log of a task that has not ended, and the one Huo is writing now;
- a file that a message of any conversation still shows, that a kept message or one that waits to be sent carries, or
  that belongs to a chat that is open; and any of the last day.

Only names that Huo itself gives are looked at, and a link is never followed.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import chat_copies, chat_files, chat_stash, db, own_settings
from .copy_rules import DAY, first_today
from .diagnostics import LOG, _weigh

_log = logging.getLogger(__name__)
DAYS = 30                        # what is old for the button, unless he chose another number
DAY_RAN = "logs_last_day"
_CHAT = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_HELD = re.compile(r"[a-f0-9]{16}\Z")
_NAMED = re.compile(r"[\w.-]+\.log\Z")


def days(data_dir: Path) -> int:
    chosen = own_settings.get(data_dir, "logs_keep")
    return DAYS if chosen == "always" else int(chosen)


def _inside(folder: Path) -> list[Path]:
    try:
        return [] if chat_copies.is_link(folder) else [p for p in folder.iterdir() if not chat_copies.is_link(p)]
    except OSError:                          # silent: there is none
        return []


def _touched(path: Path) -> float:
    """When it, or the newest thing in it, was written."""
    try:
        return max([path.stat().st_mtime, *(p.stat().st_mtime for p in (path.iterdir() if path.is_dir() else ()))])
    except OSError:                          # silent: it cannot be told, so it is not old
        return time.time()


def logs(data_dir: Path, unfinished: set[str], now: float) -> list[Path]:
    data_dir, before = Path(data_dir), now - days(data_dir) * DAY
    some = [data_dir / (LOG + ".1"), data_dir / "update-restart.log", *(p for p in _inside(data_dir / "models") if _NAMED.match(p.name)),
            *(p for p in _inside(data_dir / "tasks") if _NAMED.match(p.name) and p.stem not in unfinished)]
    return [p for p in some if p.is_file() and not chat_copies.is_link(p) and _touched(p) < before]


def files(data_dir: Path, open_chats: set[str], now: float) -> list[Path]:
    root = Path(data_dir) / chat_files.FOLDER
    waits = chat_stash.tokens(data_dir)
    with db.connect(data_dir) as conn:
        said = "\n".join([r[0] for r in conn.execute("SELECT state FROM chat_midway")] + [r[0] for r in conn.execute("SELECT text FROM chat_resends")])
        used = {f["at"].split("/")[0] for r in conn.execute("SELECT files FROM chat_messages WHERE files != ''") for f in chat_files.from_db(r["files"])}
    out = [p for p in _inside(root / chat_files.HELD) if _HELD.match(p.name) and p.name not in waits and p.name not in said]
    out += [p for p in _inside(root) if _CHAT.match(p.name) and p.name != chat_files.HELD and p.name not in open_chats and p.name not in used and p.name not in said]
    return [p for p in out if p.is_dir() and _touched(p) < now - DAY]


def look(data_dir: Path, unfinished: set[str], open_chats: set[str], now: float | None = None) -> dict[str, Any]:
    """{days, logs: {n, bytes}, files: {n, bytes}} of what would go."""
    now, until = time.time() if now is None else now, time.monotonic() + 5
    found = {"logs": logs(data_dir, unfinished, now), "files": files(data_dir, open_chats, now)}
    return {"days": days(data_dir), **{key: {"n": len(some), "bytes": sum(_size(p, until) for p in some)} for key, some in found.items()}}


def _size(path: Path, until: float) -> int:
    return _weigh(path, until)[0]


def _drop(some: Iterable[Path]) -> tuple[int, int]:
    """(bytes gone, how many stayed because a program has them open)."""
    freed = left = 0
    for path in some:
        size = _size(path, time.monotonic() + 5)
        try:
            if path.is_dir():
                gone = chat_copies.erase(path)
            else:
                path.unlink()
                gone = True
        except OSError as exc:
            _log.info("An old file stays (%s)", type(exc).__name__)
            gone = False
        freed, left = (freed + size, left) if gone else (freed, left + 1)
    return freed, left


def clear(data_dir: Path, what: Iterable[str], unfinished: set[str], open_chats: set[str], now: float | None = None) -> dict[str, int]:
    """Looked for again now: what he saw a moment ago can be in use."""
    now, freed, left = time.time() if now is None else now, 0, 0
    for some in ([logs(data_dir, unfinished, now)] if "logs" in what else []) + ([files(data_dir, open_chats, now)] if "files" in what else []):
        one = _drop(some)
        freed, left = freed + one[0], left + one[1]
    return {"bytes": freed, "left": left}


def tick(data_dir: Path, unfinished: set[str], now: float | None = None) -> None:
    """The logs alone, once a day, and only when he said how long they are kept."""
    now = time.time() if now is None else now
    if own_settings.get(data_dir, "logs_keep") != "always" and first_today(data_dir, DAY_RAN, now):
        done = clear(data_dir, ("logs",), unfinished, set(), now)
        if done["bytes"]:
            _log.info("Deleted %d bytes of old logs", done["bytes"])
