"""AO-14: an agent that keeps being refused by agent-guard is stopped.

agent-guard (GN-191, GN-192) refuses a call and writes one JSON line to its
`events.log` (`command_blocked` from the PreToolUse hook, `push_blocked` from the
pre-push hook). The guard itself never stops an agent: one that keeps trying the
same push or the same command only keeps being refused. While a task's agent runs
on this computer, Huo reads the lines added to that log and counts the refusals
that came from the task's own folder (the hook's `cwd`, the pre-push hook's
`repo`). At `in_a_row` refusals in a row of the same rule, or `in_all` in all, the
agent is stopped the way Cancel stops it, the worktree stays as it is, the task
waits, and one Telegram line asks Continue or Cancel:

- Continue lets the agent go on (its own session when it has one, told what was
  refused) with the count started again, once: a second stop ends the task;
- Cancel ends it as Cancel does; no answer within `WAIT_S` fails it, and what
  the agent changed stays in the worktree.

The guard refuses exactly as before; this only decides when to stop asking.
Runs inside a container write to the container's own guard home and are not
counted here (their egress has its own route, GN-207 and HU-10).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Callable

from .secret_scrub import scrub

_log = logging.getLogger(__name__)

IN_A_ROW = 3                 # refusals in a row of the same rule (0 = off)
IN_ALL = 10                  # refusals in all during one run (0 = off)
POLL = 1.0                   # seconds between looks at events.log
WAIT_S = 4 * 3600.0          # how long a stopped task waits for Continue or Cancel
WHAT_LIMIT = 200             # characters of the refused command kept and sent
KINDS = ("command_blocked", "push_blocked")
CONTINUE, CANCEL = "continue", "cancel"
ACTIONS = (CONTINUE, CANCEL)
OK, GONE, INVALID = "ok", "gone", "invalid"
STOP_STEP = "Stopped by agent-guard"
CONTINUE_STEP = "Continued after the agent-guard stop"


def _inside(path: str, root: str) -> bool:
    if not path or not root:
        return False
    p = os.path.normcase(os.path.abspath(path))
    r = os.path.normcase(os.path.abspath(root)).rstrip("\\/")
    return p == r or p.startswith(r + os.sep)


def refusal(event: dict, root: str) -> dict | None:
    """The refusal this events.log line records for a run in `root`, or None."""
    name = event.get("event")
    if name not in KINDS:
        return None
    if name == "command_blocked":
        where = str(event.get("cwd") or "")
        rule = str(event.get("rule") or "") or "?"
        what = str(event.get("command") or "")
    else:
        where = str(event.get("repo") or "")
        rule = "push"
        what = f"git push {event.get('remote') or ''} -> {event.get('url') or ''}".strip()
    if not _inside(where, root):
        return None
    what = " ".join("".join(ch if ch.isprintable() else " " for ch in scrub(what)).split())
    return {"rule": rule, "what": what[:WHAT_LIMIT]}


class Count:
    """Feeds on events.log lines; `feed` is True once, when a limit is reached."""

    def __init__(self, root: str, in_a_row: int = IN_A_ROW, in_all: int = IN_ALL) -> None:
        self.root = str(root)
        self.in_a_row = max(0, int(in_a_row))
        self.in_all = max(0, int(in_all))
        self.total = 0
        self.streak = 0
        self.rule = ""
        self.last: dict = {}
        self.reason = ""            # "in_a_row" or "in_all" once reached

    def feed(self, line: str) -> bool:
        if self.reason:
            return False
        try:
            event = json.loads(line)
        except ValueError:
            return False
        if not isinstance(event, dict):
            return False
        found = refusal(event, self.root)
        if found is None:
            return False
        self.total += 1
        self.streak = self.streak + 1 if found["rule"] == self.rule else 1
        self.rule = found["rule"]
        self.last = found
        if self.in_a_row and self.streak >= self.in_a_row:
            self.reason = "in_a_row"
        elif self.in_all and self.total >= self.in_all:
            self.reason = "in_all"
        return bool(self.reason)

    def stop(self) -> dict:
        """What the task's step, page and Telegram line say about this stop."""
        return {"reason": self.reason, "total": self.total, "streak": self.streak,
                "rule": self.rule, "what": self.last.get("what", "")}


class Follower:
    """Reads the lines added to events.log after `start()` and calls `on_stop` once.

    A missing log is an empty one; a log that shrank is read from its start."""

    def __init__(self, path: Path, count: Count, on_stop: Callable[[dict], None], *,
                 interval: float = POLL) -> None:
        self._path = Path(path)
        self._count = count
        self._on_stop = on_stop
        self._interval = float(interval)
        self._pos = 0
        self._rest = b""
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="guard-stop", daemon=True)

    def _size(self) -> int:
        try:
            return self._path.stat().st_size
        except OSError:  # silent: no events.log yet means no refusal yet
            return 0

    def start(self) -> Follower:
        self._pos = self._size()       # what came before this run is not this run's
        self._thread.start()
        return self

    def finish(self) -> None:
        self._done.set()
        self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._done.wait(self._interval):
            if self.read():
                return

    def read(self) -> bool:
        """One look at the log; True when the limit was reached (and `on_stop` ran)."""
        size = self._size()
        if size < self._pos:
            self._pos, self._rest = 0, b""
        if size == self._pos:
            return False
        try:
            with open(self._path, "rb") as fh:
                fh.seek(self._pos)
                data = fh.read(size - self._pos)
        except OSError as exc:
            _log.warning("Could not read agent-guard's events.log (%s)", type(exc).__name__)
            return False
        self._pos += len(data)
        lines = (self._rest + data).split(b"\n")
        self._rest = lines.pop()           # a half-written last line waits for the next look
        for raw in lines:
            if self._count.feed(raw.decode("utf-8", errors="replace")):
                try:
                    self._on_stop(self._count.stop())
                except Exception as exc:
                    _log.warning("Stopping a run that agent-guard kept refusing failed (%s)", type(exc).__name__)
                return True
        return False


def why(stop: dict) -> str:
    """"3 refusals in a row (push)" or "10 refusals in all"."""
    if stop.get("reason") == "in_a_row":
        return f"{stop.get('streak')} refusals in a row ({stop.get('rule')})"
    return f"{stop.get('total')} refusals in all"


def step_text(stop: dict) -> str:
    """The task step that records a stop (no command: the step list is short)."""
    return f"{STOP_STEP}: {why(stop)}"


def continue_note(stop: dict) -> str:
    """What the agent is told when the owner lets it go on."""
    return (f"Baton stopped your run because agent-guard refused your calls {stop.get('total')} times "
            f"(last rule: {stop.get('rule')}). The owner let you go on once. Those actions stay refused "
            "whatever you try: do not repeat them or look for another way to do them. Finish the task "
            "without them, or say in your final report what you could not do and why.")


class Desk:
    """Tasks stopped by the guard that wait for the owner, in this process.

    The run thread opens a wait and polls `take`; the page and Telegram `decide`
    Continue. Cancel is the runner's own cancel."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: set[str] = set()
        self._decided: dict[str, str] = {}      # task id -> "page" | "telegram"

    def open(self, task_id: str) -> None:
        with self._lock:
            self._open.add(task_id)
            self._decided.pop(task_id, None)

    def close(self, task_id: str) -> None:
        with self._lock:
            self._open.discard(task_id)
            self._decided.pop(task_id, None)

    def waiting(self, task_id: str) -> bool:
        with self._lock:
            return task_id in self._open and task_id not in self._decided

    def decide(self, task_id: str, via: str = "page") -> str:
        with self._lock:
            if task_id not in self._open or task_id in self._decided:
                return GONE
            self._decided[task_id] = via if via in ("page", "telegram") else "page"
        return OK

    def take(self, task_id: str) -> str:
        """Where Continue came from, or "" while it still waits."""
        with self._lock:
            return self._decided.get(task_id, "")
