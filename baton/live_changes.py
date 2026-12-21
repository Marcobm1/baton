"""What a running task has changed so far (TL-21).

Huo writes a task's `diff_stat` only when it commits, so during a long run the
task page showed steps, not files. While somebody watches the page of a running
local task, the page's live stream asks this module, which reads the task's own
worktree with two read-only git commands:

- `git --no-optional-locks diff --numstat -z --no-renames HEAD`: tracked files
  and their added and removed lines, staged or not;
- `git --no-optional-locks status --porcelain -z --untracked-files=all`: the new
  files git does not track yet (`??`), whose lines are counted here.

`--no-optional-locks` keeps git from refreshing the index file, so these reads
never take `index.lock` from under the agent that is working in the same folder.

Limits, so watching never slows the run down:

- one reading per task every 15 s at most, shared by every open page;
- a reading that took over 2 s makes the next round be skipped;
- nothing runs unless a page asks (the stream only runs while a page is open);
- the path is always the one Huo derives (`worktree.task_worktree_path`), never
  one from the page.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .ping import _NO_WINDOW

log = logging.getLogger(__name__)

INTERVAL = 15.0          # seconds between two readings of one task
SLOW = 2.0               # a reading slower than this skips the next round
GIT_TIMEOUT = 10.0
MAX_PATHS = 50           # files listed; the counts are always complete
MAX_NEW_BYTES = 512_000  # a new file larger than this is listed without a line count
FORGET_AFTER = 600.0     # a task nobody asked about for 10 minutes is dropped
# Baton collects and removes this folder before committing (screenshots for the report).
IGNORED_PREFIXES = (".baton-artifacts/",)

Git = Callable[[Path, list[str]], "str | None"]


def run_git(wt: Path, args: list[str]) -> str | None:
    """Run one read-only git command in `wt`; None when git failed or is missing."""
    try:
        r = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.quotepath=off", "-C", str(wt), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL, **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("Changes so far: git %s could not run (%s)", args[0], type(exc).__name__)
        return None
    if r.returncode:
        log.info("Changes so far: git %s exited with %s", args[0], r.returncode)
        return None
    return r.stdout


def _ignored(path: str) -> bool:
    return not path or path.startswith(IGNORED_PREFIXES)


def _new_file_lines(path: Path) -> tuple[int, bool]:
    """Lines of a new file, and whether it looks binary. Large files count as unknown (0)."""
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_NEW_BYTES:
            return 0, False
        data = path.read_bytes()
    except OSError:
        return 0, False
    if b"\0" in data[:8000]:
        return 0, True
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0), False


def parse(numstat: str, status: str, wt: Path | None = None, limit: int = MAX_PATHS) -> dict:
    """Combine the two outputs into "N files · +a −d" and the list of files.

    `numstat` is `diff --numstat -z --no-renames`: records `ins<TAB>del<TAB>path`
    separated by NUL. `status` is `status --porcelain -z`: `XY path` records; a
    rename or copy carries its old path as one more record, which is skipped.
    """
    files = insertions = deletions = 0
    paths: list[dict] = []

    def add(entry: dict) -> None:
        nonlocal files, insertions, deletions
        files += 1
        insertions += entry["ins"]
        deletions += entry["del"]
        if len(paths) < limit:
            paths.append(entry)

    seen: set[str] = set()
    for record in (numstat or "").split("\0"):
        parts = record.split("\t", 2)
        if len(parts) != 3:
            continue
        ins_s, del_s, path = parts
        path = path.strip("\n")
        if _ignored(path):
            continue
        binary = ins_s == "-" or del_s == "-"
        seen.add(path)
        add({"path": path, "ins": 0 if binary else int(ins_s) if ins_s.isdigit() else 0,
             "del": 0 if binary else int(del_s) if del_s.isdigit() else 0,
             "binary": binary, "new": False})

    records = (status or "").split("\0")
    i = 0
    while i < len(records):
        record = records[i]
        i += 1
        if len(record) < 4:
            continue
        code, path = record[:2], record[3:]
        if code[0] in "RC":
            i += 1          # the old path follows as its own record
        if code != "??" or _ignored(path) or path in seen:
            continue
        lines, binary = _new_file_lines(wt / path) if wt is not None else (0, False)
        add({"path": path, "ins": lines, "del": 0, "binary": binary, "new": True})

    return {"files": files, "insertions": insertions, "deletions": deletions, "paths": paths,
            "more": max(0, files - len(paths))}


def read(wt: Path, git: Git = run_git) -> dict | None:
    """The worktree's changes against HEAD, or None when git could not tell."""
    numstat = git(wt, ["diff", "--numstat", "-z", "--no-renames", "HEAD"])
    if numstat is None:
        return None
    status = git(wt, ["status", "--porcelain", "-z", "--untracked-files=all"])
    if status is None:
        return None
    return parse(numstat, status, wt)


@dataclass
class _Entry:
    due: float = 0.0        # monotonic time of the next allowed reading
    asked: float = 0.0      # last time a page asked
    result: dict | None = None
    busy: bool = False


class LiveChanges:
    """Readings shared by every page watching a task, at most one per INTERVAL."""

    def __init__(self, git: Git = run_git, clock: Callable[[], float] = time.monotonic,
                 interval: float = INTERVAL, slow: float = SLOW):
        self.git = git
        self.clock = clock
        self.interval = interval
        self.slow = slow
        self.readings = 0           # how many times git was asked (tests read it)
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}

    def get(self, task_id: str, wt: Path | None) -> dict | None:
        """The latest reading for a task, taking a new one when it is due.

        Blocking (it runs git): call it from a worker thread."""
        now = self.clock()
        with self._lock:
            for key in [k for k, e in self._entries.items() if now - e.asked > FORGET_AFTER]:
                del self._entries[key]
            entry = self._entries.setdefault(task_id, _Entry())
            entry.asked = now
            if entry.busy or now < entry.due or wt is None:
                return entry.result
            entry.busy = True
        try:
            started = self.clock()
            result = read(wt, self.git) if wt.is_dir() else None
            took = self.clock() - started
        finally:
            with self._lock:
                entry.busy = False
        with self._lock:
            self.readings += 1
            if result is not None:
                entry.result = result
            # A slow reading means a big repository or a busy disk: skip one round.
            entry.due = self.clock() + self.interval * (2 if took > self.slow else 1)
            return entry.result

    def forget(self, task_id: str) -> None:
        with self._lock:
            self._entries.pop(task_id, None)
